"""The All-in-one image supports opt-in periodic CrowdSec hub updates.

By default `cscli hub update` and collection upgrades only run once on startup in
`entrypoint.sh`. Setting `CROWDSEC_HUB_AUTO_UPDATE=yes` enables the supervised
`crowdsec-hub-update` program for the embedded CrowdSec engine, which
periodically runs `cscli hub update` and `cscli hub upgrade`, reapplies
`CROWDSEC_DISABLE_PARSERS`, validates the on-disk CrowdSec configuration with
`crowdsec -t -no-api`, restarts only `crowdsec` when hub items or data files
changed, and verifies LAPI/AppSec readiness before clearing the pending-restart
marker.

These tests exercise the shipped script, supervisor unit template, entrypoint
wiring, reload behavior, and Configurator allowlist against temporary files and
stubbed binaries.
"""

import ast
import configparser
import os
from pathlib import Path
from re import DOTALL, MULTILINE, search
from select import select
from shutil import which
from signal import SIGKILL, SIGTERM
from subprocess import PIPE, STDOUT, CompletedProcess, Popen, TimeoutExpired, run
from time import monotonic, sleep as time_sleep
from typing import Dict, List, Optional, Tuple

import pytest

ROOT = Path(__file__).resolve().parents[3]
AIO_DIR = ROOT / "src" / "all-in-one"
ENTRYPOINT = AIO_DIR / "entrypoint.sh"
UPDATER = AIO_DIR / "crowdsec-hub-update.sh"
LOG_WRAPPER = AIO_DIR / "service-log-wrapper.sh"
UNIT_INI = AIO_DIR / "supervisor.d" / "crowdsec-hub-update.ini"
UNIT_TPL = AIO_DIR / "supervisor.d" / "crowdsec-hub-update.ini.tpl"
CONFIGURATOR = ROOT / "src" / "common" / "gen" / "Configurator.py"

BASE_PATH = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")

pytestmark = pytest.mark.skipif(which("bash") is None, reason="bash required")


def clean_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Return a minimal hermetic environment isolated from the developer shell."""
    env = {"PATH": BASE_PATH, "LC_ALL": "C"}
    if extra:
        env.update(extra)
    return env


def shipped_entrypoint_function(name: str) -> str:
    match = search(rf"^function {name}\(\) \{{\n.*?^\}}\n", ENTRYPOINT.read_text(encoding="utf-8"), DOTALL | MULTILINE)
    assert match, f"entrypoint.sh no longer defines {name}"
    return match.group(0)


def shipped_entrypoint_crowdsec_block() -> str:
    content = ENTRYPOINT.read_text(encoding="utf-8")
    match = search(
        r'^if \[ "\$\{USE_CROWDSEC\}" = "yes" \] && \[\[ "\$\{CROWDSEC_API:-http://127\.0\.0\.1:8000\}".*?^else\n.*?^fi\n',
        content,
        DOTALL | MULTILINE,
    )
    assert match, "entrypoint.sh no longer defines the CrowdSec local-engine if/else block"
    return match.group(0)


def run_entrypoint_crowdsec_gate(
    tmp_path: Path,
    use_crowdsec: str,
    crowdsec_api: Optional[str] = None,
    hub_auto_update: Optional[str] = None,
    hub_interval: Optional[str] = None,
    preexisting_ini: bool = False,
    preexisting_pending: bool = False,
    leaked_effective_flag: Optional[str] = None,
    include_template: bool = True,
) -> CompletedProcess:
    """Execute the actual CrowdSec local-engine if/else block from entrypoint.sh."""
    sup_dir = tmp_path / "supervisor.d"
    sup_dir.mkdir()
    crowdsec_ini = sup_dir / "crowdsec.ini"
    crowdsec_ini.write_text("[program:crowdsec]\nautostart=true\nautorestart=false\n", encoding="utf-8")
    updater_ini = sup_dir / "crowdsec-hub-update.ini"
    updater_tpl = sup_dir / "crowdsec-hub-update.ini.tpl"
    if include_template and UNIT_TPL.exists():
        updater_tpl.write_text(UNIT_TPL.read_text(encoding="utf-8"), encoding="utf-8")
    if preexisting_ini:
        updater_ini.write_text("[program:crowdsec-hub-update]\nautostart=true\n", encoding="utf-8")
    pending_file = tmp_path / "crowdsec-hub-restart-pending"
    if preexisting_pending:
        pending_file.write_text("", encoding="utf-8")
    crowdsec_var = tmp_path / "var-crowdsec"
    crowdsec_var.mkdir()
    (crowdsec_var / "online_api_credentials.yaml").write_text("login: test\n", encoding="utf-8")
    (crowdsec_var / "local_api_credentials.yaml").write_text("login: test\n", encoding="utf-8")
    (crowdsec_var / "bunkerweb.key").write_text("dummy-key\n", encoding="utf-8")
    crowdsec_link = tmp_path / "var-crowdsec-link"
    crowdsec_link.symlink_to(crowdsec_var)

    block = shipped_entrypoint_crowdsec_block()
    # Redirect hardcoded container paths inside the extracted entrypoint block to tmp_path.
    block = block.replace("/etc/supervisor.d/crowdsec.ini", str(crowdsec_ini))
    block = block.replace("/etc/supervisor.d/crowdsec-hub-update.ini", str(updater_ini))
    block = block.replace("/var/lib/crowdsec", str(crowdsec_link))
    block = block.replace("/data/crowdsec", str(crowdsec_var))
    block = block.replace("/etc/crowdsec/config.yaml", str(tmp_path / "config.yaml"))

    script = (
        'log() { echo "$2 $3"; }\n'
        "cscli() { return 0; }\n"
        "set_appsec_acquisition() { return 0; }\n"
        "is_local_appsec_url() { return 0; }\n"
        "install_or_upgrade_collection() { return 0; }\n"
        "uninstall_collection() { return 0; }\n"
        "install_or_upgrade_parser() { return 0; }\n"
        f'{shipped_entrypoint_function("is_crowdsec_hub_auto_update_enabled")}\n'
        f'{shipped_entrypoint_function("configure_crowdsec_hub_updater")}\n'
        f"{block}\n"
        'printf "EFFECTIVE=%s\\n" "${_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE-<unset>}"\n'
        'printf "INTERVAL=%s\\n" "${CROWDSEC_HUB_UPDATE_INTERVAL-<unset>}"\n'
    )
    env = clean_env(
        {
            "USE_CROWDSEC": use_crowdsec,
            "CROWDSEC_HUB_PENDING_RESTART_FILE": str(pending_file),
            "DISABLE_ONLINE_API": "false",
            "CROWDSEC_DISABLE_PARSERS": "",
            "CROWDSEC_EXTRA_COLLECTIONS": "",
            "CROWDSEC_API_KEY": "",
        }
    )
    if crowdsec_api is not None:
        env["CROWDSEC_API"] = crowdsec_api
    if hub_auto_update is not None:
        env["CROWDSEC_HUB_AUTO_UPDATE"] = hub_auto_update
    if hub_interval is not None:
        env["CROWDSEC_HUB_UPDATE_INTERVAL"] = hub_interval
    if leaked_effective_flag is not None:
        env["_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE"] = leaked_effective_flag
    return run(["bash", "-c", script], env=env, stdout=PIPE, stderr=STDOUT, text=True)


def run_updater_function(tmp_path: Path, prelude: str, invocation: str, extra_env: Optional[Dict[str, str]] = None) -> CompletedProcess:
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    env = clean_env({"CROWDSEC_DATA_DIR": str(data_dir)})
    if extra_env:
        env.update(extra_env)
    script = f'source "{UPDATER}"\n{prelude}\n{invocation}\n'
    return run(["bash", "-c", script], env=env, stdout=PIPE, stderr=STDOUT, text=True)


def wait_for_output_line(proc: Popen, needle: str, timeout: float = 5.0) -> str:
    """Read lines from proc.stdout until `needle` appears or timeout expires."""
    assert proc.stdout is not None
    deadline = monotonic() + timeout
    captured = []
    while monotonic() < deadline:
        remaining = max(0.0, deadline - monotonic())
        ready, _, _ = select([proc.stdout], [], [], remaining)
        if not ready:
            break
        line = proc.stdout.readline()
        if not line:
            break
        captured.append(line)
        if needle in line:
            return "".join(captured)
    raise AssertionError(f"Timed out after {timeout}s waiting for {needle!r}; got: {''.join(captured)!r}")


# --- Packaging, Supervisor Template & Configurator ---


def test_supervisor_unit_template_is_not_auto_included_and_uses_log_wrapper():
    assert not UNIT_INI.exists(), "crowdsec-hub-update.ini must not be shipped inside /etc/supervisor.d/*.ini"
    assert UNIT_TPL.exists(), "crowdsec-hub-update.ini.tpl template is missing"

    parser = configparser.ConfigParser()
    parser.read(UNIT_TPL, encoding="utf-8")
    section = "program:crowdsec-hub-update"
    assert parser.has_section(section)
    assert parser.get(section, "user") == "nginx"
    assert parser.get(section, "group") == "nginx"
    assert parser.getboolean(section, "autostart") is True
    assert parser.getboolean(section, "autorestart") is True
    assert parser.get(section, "stopsignal") == "TERM"
    assert parser.getboolean(section, "killasgroup") is True
    assert parser.getboolean(section, "stopasgroup") is True
    assert parser.get(section, "command") == (
        "/usr/share/bunkerweb/all-in-one/service-log-wrapper.sh crowdsec " '"[CROWDSEC-HUB] " /usr/share/bunkerweb/all-in-one/crowdsec-hub-update.sh'
    )


def test_configurator_allows_hub_update_env_vars_and_ignores_internal_flag():
    tree = ast.parse(CONFIGURATOR.read_text(encoding="utf-8"))
    excluded_vars = None
    excluded_prefixes = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == "__excluded_vars":
                    assert isinstance(node.value, ast.Call) and len(node.value.args) == 1
                    excluded_vars = ast.literal_eval(node.value.args[0])
                elif isinstance(target, ast.Attribute) and target.attr == "__excluded_prefixes":
                    excluded_prefixes = ast.literal_eval(node.value)

    assert isinstance(excluded_vars, set), "Could not locate Configurator.__excluded_vars"
    assert "CROWDSEC_HUB_AUTO_UPDATE" in excluded_vars
    assert "CROWDSEC_HUB_UPDATE_INTERVAL" in excluded_vars
    assert isinstance(excluded_prefixes, tuple), "Could not locate Configurator.__excluded_prefixes"
    assert "_" in excluded_prefixes


# --- Entrypoint Wiring (disabled, remote API, opted-in, reload) ---


@pytest.mark.parametrize("flag", ["yes", "YES", "true", "True"])
@pytest.mark.parametrize("api_url", [None, "http://127.0.0.1:8000", "http://localhost:8000"])
def test_entrypoint_wired_local_opted_in_installs_unit_exports_flag_and_clears_stale_marker(tmp_path, flag, api_url):
    result = run_entrypoint_crowdsec_gate(
        tmp_path,
        use_crowdsec="yes",
        crowdsec_api=api_url,
        hub_auto_update=flag,
        hub_interval="21600",
        preexisting_pending=True,
    )
    assert result.returncode == 0, result.stdout
    installed_ini = tmp_path / "supervisor.d" / "crowdsec-hub-update.ini"
    assert installed_ini.exists()
    assert installed_ini.read_text(encoding="utf-8") == UNIT_TPL.read_text(encoding="utf-8")
    assert not (tmp_path / "crowdsec-hub-restart-pending").exists()
    assert "EFFECTIVE=yes" in result.stdout.splitlines()
    assert "INTERVAL=21600" in result.stdout.splitlines()
    assert "✅" in result.stdout


@pytest.mark.parametrize("flag", ["no", "false", "", "anything-else"])
def test_entrypoint_wired_local_disabled_removes_unit_and_overrides_leaked_flag(tmp_path, flag):
    result = run_entrypoint_crowdsec_gate(
        tmp_path,
        use_crowdsec="yes",
        crowdsec_api="http://127.0.0.1:8000",
        hub_auto_update=flag,
        preexisting_ini=True,
        preexisting_pending=True,
        leaked_effective_flag="yes",
    )
    assert result.returncode == 0, result.stdout
    assert not (tmp_path / "supervisor.d" / "crowdsec-hub-update.ini").exists()
    assert (tmp_path / "supervisor.d" / "crowdsec-hub-update.ini.tpl").exists()
    assert not (tmp_path / "crowdsec-hub-restart-pending").exists()
    assert "EFFECTIVE=no" in result.stdout.splitlines()


@pytest.mark.parametrize(
    "use_crowdsec, api_url",
    [
        ("no", "http://127.0.0.1:8000"),
        ("yes", "http://crowdsec.remote:8000"),
        ("yes", "https://127.0.0.1:8000"),
    ],
)
def test_entrypoint_wired_disabled_or_remote_crowdsec_never_enables_updater(tmp_path, use_crowdsec, api_url):
    result = run_entrypoint_crowdsec_gate(
        tmp_path,
        use_crowdsec=use_crowdsec,
        crowdsec_api=api_url,
        hub_auto_update="yes",
        preexisting_ini=True,
        preexisting_pending=True,
        leaked_effective_flag="yes",
    )
    assert result.returncode == 0, result.stdout
    assert not (tmp_path / "supervisor.d" / "crowdsec-hub-update.ini").exists()
    assert not (tmp_path / "crowdsec-hub-restart-pending").exists()
    assert "EFFECTIVE=no" in result.stdout.splitlines()


@pytest.mark.parametrize(
    "raw_interval, expected_interval, expect_warn",
    [
        ("3600", "3600", False),
        ("21600", "21600", False),
        ("1", "3600", True),
        ("60", "3600", True),
        ("3599", "3600", True),
        ("0", "86400", True),
        ("-10", "86400", True),
        ("abc", "86400", True),
        ("6h", "86400", True),
    ],
)
def test_entrypoint_validates_and_clamps_interval(tmp_path, raw_interval, expected_interval, expect_warn):
    result = run_entrypoint_crowdsec_gate(
        tmp_path,
        use_crowdsec="yes",
        crowdsec_api="http://127.0.0.1:8000",
        hub_auto_update="yes",
        hub_interval=raw_interval,
    )
    assert result.returncode == 0, result.stdout
    assert f"INTERVAL={expected_interval}" in result.stdout.splitlines()
    assert ("⚠️" in result.stdout) is expect_warn


def test_entrypoint_missing_template_disables_updater_cleanly(tmp_path):
    result = run_entrypoint_crowdsec_gate(
        tmp_path,
        use_crowdsec="yes",
        crowdsec_api="http://127.0.0.1:8000",
        hub_auto_update="yes",
        preexisting_ini=True,
        include_template=False,
    )
    assert result.returncode == 0, result.stdout
    assert not (tmp_path / "supervisor.d" / "crowdsec-hub-update.ini").exists()
    assert "EFFECTIVE=no" in result.stdout.splitlines()
    assert "❌" in result.stdout


def test_entrypoint_wired_localhost_prefix_remote_subdomain_disables_hub_updater(tmp_path):
    result = run_entrypoint_crowdsec_gate(
        tmp_path,
        use_crowdsec="yes",
        crowdsec_api="http://localhost.example.com:8000",
        hub_auto_update="yes",
        preexisting_ini=True,
    )
    assert result.returncode == 0, result.stdout
    assert not (tmp_path / "supervisor.d" / "crowdsec-hub-update.ini").exists()
    assert "EFFECTIVE=no" in result.stdout.splitlines()


def test_entrypoint_stop_services_between_installs_propagates_stop_failure(tmp_path):
    lock_file = tmp_path / "generating"
    lock_file.write_text("", encoding="utf-8")
    stop_fn = shipped_entrypoint_function("stop_services_between_installs")
    stop_fn = stop_fn.replace("/var/tmp/bunkerweb/generating", str(lock_file))
    script = 'supervisorctl() { if [ "$1" = "stop" ]; then return 1; fi; return 0; }\n' f"{stop_fn}\n" "stop_services_between_installs\n"
    result = run(["bash", "-c", script], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True)
    assert result.returncode == 4, result.stdout


def test_entrypoint_trap_reload_clears_stale_pending_marker_after_start_and_readiness(tmp_path):
    pending_file = tmp_path / "crowdsec-hub-restart-pending"
    pending_file.write_text("", encoding="utf-8")
    calls_log = tmp_path / "reload.log"

    clear_fn = shipped_entrypoint_function("clear_stale_crowdsec_hub_pending_marker")
    trap_fn = shipped_entrypoint_function("trap_reload")
    script = (
        'export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="yes"\n'
        f'export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"\n'
        f'export CROWDSEC_APPSEC_ACQUIS_FILE="{tmp_path / "missing-appsec.yaml"}"\n'
        'export CROWDSEC_HUB_READY_TIMEOUT="2"\n'
        'log() { echo "$2 $3"; }\n'
        "pgrep() { return 0; }\n"
        f'stop_services_between_installs() {{ echo "stop" >> "{calls_log}"; return 0; }}\n'
        f"supervisorctl() {{\n"
        f'    echo "supervisorctl $*" >> "{calls_log}"\n'
        f'    if [ "$1" = "status" ]; then printf "crowdsec RUNNING pid 42\\n"; fi\n'
        f"    return 0\n"
        f"}}\n"
        f'curl() {{ echo "curl $*" >> "{calls_log}"; return 0; }}\n'
        f"{clear_fn}\n"
        f"{trap_fn}\n"
        "trap_reload\n"
    )
    result = run(["bash", "-c", script], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True)
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert calls[:3] == ["stop", "supervisorctl start all", "supervisorctl status crowdsec"]
    assert any("127.0.0.1:8000/health" in c for c in calls[3:])


@pytest.mark.parametrize(
    "scenario",
    ["stop_failed", "start_failed", "crowdsec_fatal", "marker_replaced_during_reload"],
)
def test_entrypoint_trap_reload_retains_pending_marker_when_not_safely_restarted(tmp_path, scenario):
    pending_file = tmp_path / "crowdsec-hub-restart-pending"
    pending_file.write_text("", encoding="utf-8")
    calls_log = tmp_path / "reload.log"

    stop_rc = 4 if scenario == "stop_failed" else 0
    start_rc = 1 if scenario == "start_failed" else 0
    status_line = "crowdsec FATAL Exited too quickly" if scenario == "crowdsec_fatal" else "crowdsec RUNNING pid 42"
    replace_hook = (
        f'if [ "$1" = "start" ]; then rm -f "{pending_file}" && touch -d "@2000000000" "{pending_file}"; fi'
        if scenario == "marker_replaced_during_reload"
        else ""
    )

    clear_fn = shipped_entrypoint_function("clear_stale_crowdsec_hub_pending_marker")
    trap_fn = shipped_entrypoint_function("trap_reload")
    script = (
        'export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="yes"\n'
        f'export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"\n'
        f'export CROWDSEC_APPSEC_ACQUIS_FILE="{tmp_path / "missing-appsec.yaml"}"\n'
        'export CROWDSEC_HUB_READY_TIMEOUT="2"\n'
        'log() { echo "$2 $3"; }\n'
        "pgrep() { return 0; }\n"
        f'stop_services_between_installs() {{ echo "stop" >> "{calls_log}"; return {stop_rc}; }}\n'
        f"supervisorctl() {{\n"
        f'    echo "supervisorctl $*" >> "{calls_log}"\n'
        f"    {replace_hook}\n"
        f'    if [ "$1" = "start" ]; then return {start_rc}; fi\n'
        f'    if [ "$1" = "status" ]; then printf "{status_line}\\n"; fi\n'
        f"    return 0\n"
        f"}}\n"
        f'curl() {{ echo "curl $*" >> "{calls_log}"; return 0; }}\n'
        f"{clear_fn}\n"
        f"{trap_fn}\n"
        "trap_reload\n"
    )
    result = run(["bash", "-c", script], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True)
    assert result.returncode == 0, result.stdout
    assert pending_file.exists(), f"marker was unexpectedly cleared in scenario={scenario}"
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    if scenario == "stop_failed":
        assert "supervisorctl start all" in calls


def test_reload_marker_clear_serialized_with_concurrent_updater_marker_write(tmp_path):
    """An updater marker write raced between stat and rm in reload cleanup must survive."""
    pending_file = tmp_path / "crowdsec-hub-restart-pending"
    pending_file.write_text("stale-marker\n", encoding="utf-8")
    done_flag = tmp_path / "bg.done"
    raced_flag = tmp_path / "raced"

    clear_fn = shipped_entrypoint_function("clear_stale_crowdsec_hub_pending_marker")
    script = (
        "set -euo pipefail\n"
        'export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="no"\n'
        f'pending_file="{pending_file}"\n'
        'pending_before="$(command stat -c \'%i:%y\' "$pending_file")|$(cat "$pending_file")"\n'
        "log() { :; }\n"
        "stat() {\n"
        "    local out\n"
        '    out="$(command stat "$@")"\n'
        f'    if [ ! -e "{raced_flag}" ]; then\n'
        f'        : > "{raced_flag}"\n'
        f'        bash -c \'source "{UPDATER}"; mark_restart_pending "{pending_file}" && : > "{done_flag}"\' </dev/null >/dev/null 2>&1 9<&- &\n'
        "        sleep 0.3\n"
        "    fi\n"
        "    printf '%s\\n' \"$out\"\n"
        "}\n"
        f"{clear_fn}\n"
        'clear_stale_crowdsec_hub_pending_marker "$pending_file" "$pending_before"\n'
        "waited=0\n"
        f'while [ ! -e "{done_flag}" ] && [ "$waited" -lt 50 ]; do\n'
        "    sleep 0.05\n"
        "    waited=$((waited + 1))\n"
        "done\n"
        f'test -e "{done_flag}"\n'
    )
    result = run(["bash", "-c", script], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True, timeout=10)
    assert result.returncode == 0, result.stdout
    assert raced_flag.exists()
    assert done_flag.exists()
    assert pending_file.exists(), "concurrent updater marker write was deleted by reload cleanup"
    content = pending_file.read_text(encoding="utf-8").strip()
    assert content and content != "stale-marker"


# --- Script Guard, Interval Floor & Persisted Timer ---


@pytest.mark.parametrize(
    "extra_env",
    [
        {},
        {"_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE": "no"},
        {"_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE": ""},
        {
            "CROWDSEC_HUB_AUTO_UPDATE": "yes",
            "USE_CROWDSEC": "yes",
            "CROWDSEC_API": "http://remote.crowdsec:8000",
            "_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE": "no",
        },
    ],
)
def test_main_exits_immediately_when_effective_flag_is_not_yes(tmp_path, extra_env):
    calls_log = tmp_path / "calls.log"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("cscli", "supervisorctl", "crowdsec"):
        stub = bin_dir / tool
        stub.write_text(f'#!/bin/sh\nprintf "%s %s\\n" "{tool}" "$*" >> "{calls_log}"\n', encoding="utf-8")
        stub.chmod(0o755)

    env = clean_env({"PATH": f"{bin_dir}:{BASE_PATH}", **extra_env})
    result = run(["bash", str(UPDATER)], env=env, stdout=PIPE, stderr=STDOUT, text=True, timeout=5)
    assert result.returncode == 0, result.stdout
    assert "disabled" in result.stdout.lower()
    assert not calls_log.exists()


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", "86400"),
        ("3600", "3600"),
        ("21600", "21600"),
        ("86400", "86400"),
        ("1", "3600"),
        ("59", "3600"),
        ("3599", "3600"),
        ("0", "86400"),
        ("-5", "86400"),
        ("6h", "86400"),
        ("99999999999999999999999", "99999999999999999999999"),
    ],
)
def test_resolve_hub_update_interval(tmp_path, raw, expected):
    result = run_updater_function(tmp_path, "", f'resolve_hub_update_interval "{raw}"')
    assert result.returncode == 0, result.stdout
    assert result.stdout.splitlines()[-1] == expected


@pytest.mark.parametrize(
    "stamp_content, now, expected_sleep",
    [
        (None, "100000", "86400"),
        ("96400", "100000", "82800"),
        ("13600", "100000", "0"),
        ("10000", "100000", "0"),
        ("0008", "1000", "85408"),
        ("0000", "1000", "85400"),
        ("100500", "100000", "86400"),
        ("corrupt-value", "100000", "86400"),
    ],
)
def test_compute_initial_sleep_across_restarts(tmp_path, stamp_content, now, expected_sleep):
    stamp_file = tmp_path / "last-run"
    if stamp_content is not None:
        stamp_file.write_text(f"{stamp_content}\n", encoding="utf-8")

    result = run_updater_function(tmp_path, "", f'compute_initial_sleep "86400" "{stamp_file}" "{now}"')
    assert result.returncode == 0, result.stdout
    assert result.stdout.splitlines()[-1] == expected_sleep


def test_record_last_run_fails_when_target_is_directory(tmp_path):
    target_dir = tmp_path / "last-run-dir"
    target_dir.mkdir()
    result = run_updater_function(tmp_path, "", f'record_last_run "{target_dir}" "100000"')
    assert result.returncode != 0
    assert list(target_dir.iterdir()) == []


def test_main_seeds_baseline_timestamp_so_reloads_do_not_postpone_first_update(tmp_path):
    stamp_file = tmp_path / "last-run"
    sleeps_1 = tmp_path / "sleeps1.log"
    sleeps_2 = tmp_path / "sleeps2.log"

    prelude_1 = f"""
export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="yes"
export CROWDSEC_HUB_UPDATE_INTERVAL="3600"
export CROWDSEC_HUB_LAST_RUN_FILE="{stamp_file}"
date() {{ printf '100000\\n'; }}
sleep() {{
    printf '%s\\n' "$1" >> "{sleeps_1}"
    kill -TERM "$$"
}}
"""
    r1 = run_updater_function(tmp_path, prelude_1, "main")
    assert r1.returncode == 0, r1.stdout
    assert sleeps_1.read_text(encoding="utf-8").splitlines() == ["3600"]
    assert stamp_file.read_text(encoding="utf-8").strip() == "100000"

    # Simulated reload 1800s later must resume the remaining 1800s rather than resetting to 3600s.
    prelude_2 = f"""
export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="yes"
export CROWDSEC_HUB_UPDATE_INTERVAL="3600"
export CROWDSEC_HUB_LAST_RUN_FILE="{stamp_file}"
date() {{ printf '101800\\n'; }}
sleep() {{
    printf '%s\\n' "$1" >> "{sleeps_2}"
    kill -TERM "$$"
}}
"""
    r2 = run_updater_function(tmp_path, prelude_2, "main")
    assert r2.returncode == 0, r2.stdout
    assert sleeps_2.read_text(encoding="utf-8").splitlines() == ["1800"]


def test_main_overdue_stamp_runs_immediately_records_on_success_and_never_tight_loops_on_failure(tmp_path):
    # Case 1: overdue + failing run -> runs immediately, does NOT update stamp, sleeps full interval before next try.
    stamp_fail = tmp_path / "last-run-fail"
    stamp_fail.write_text("1000\n", encoding="utf-8")
    sleeps_fail = tmp_path / "sleeps-fail.log"
    runs_fail = tmp_path / "runs-fail.log"

    prelude_fail = f"""
export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="yes"
export CROWDSEC_HUB_UPDATE_INTERVAL="3600"
export CROWDSEC_HUB_LAST_RUN_FILE="{stamp_fail}"
sleep() {{
    printf '%s\\n' "$1" >> "{sleeps_fail}"
    kill -TERM "$$"
}}
run_hub_update() {{
    printf 'run\\n' >> "{runs_fail}"
    return 1
}}
"""
    res_fail = run_updater_function(tmp_path, prelude_fail, "main")
    assert res_fail.returncode == 0, res_fail.stdout
    assert runs_fail.read_text(encoding="utf-8").splitlines() == ["run"]
    assert sleeps_fail.read_text(encoding="utf-8").splitlines() == ["3600"]
    assert stamp_fail.read_text(encoding="utf-8").strip() == "1000"

    # Case 2: overdue + succeeding run -> runs immediately, updates stamp, then sleeps full interval.
    stamp_ok = tmp_path / "last-run-ok"
    stamp_ok.write_text("1000\n", encoding="utf-8")
    sleeps_ok = tmp_path / "sleeps-ok.log"
    runs_ok = tmp_path / "runs-ok.log"

    prelude_ok = f"""
export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="yes"
export CROWDSEC_HUB_UPDATE_INTERVAL="3600"
export CROWDSEC_HUB_LAST_RUN_FILE="{stamp_ok}"
sleep() {{
    printf '%s\\n' "$1" >> "{sleeps_ok}"
    kill -TERM "$$"
}}
run_hub_update() {{
    printf 'run\\n' >> "{runs_ok}"
    return 0
}}
"""
    res_ok = run_updater_function(tmp_path, prelude_ok, "main")
    assert res_ok.returncode == 0, res_ok.stdout
    assert runs_ok.read_text(encoding="utf-8").splitlines() == ["run"]
    assert sleeps_ok.read_text(encoding="utf-8").splitlines() == ["3600"]
    assert int(stamp_ok.read_text(encoding="utf-8").strip()) > 1000


# --- Reconciliation, Validation, Restart & Readiness Probe ---


def make_common_stubs(
    tmp_path: Path,
    calls_log: Path,
    pending_file: Path,
    appsec_acquis: Optional[Path] = None,
    crowdsec_body: str = "printf 'level=info msg=\"Configuration test done\"\\n'\nreturn 0",
    curl_body: str = "return 0",
    supervisor_body: str = 'if [ "$1" = "status" ]; then printf "crowdsec RUNNING pid 10\\n"; fi\nreturn 0',
) -> str:
    appsec_path = appsec_acquis if appsec_acquis is not None else (tmp_path / "no-appsec.yaml")
    return f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
export CROWDSEC_CONFIG_FILE="/etc/crowdsec/config.yaml"
export CROWDSEC_APPSEC_ACQUIS_FILE="{appsec_path}"
export CROWDSEC_HUB_READY_TIMEOUT="2"
crowdsec() {{
    printf 'crowdsec %s\\n' "$*" >> "{calls_log}"
    {crowdsec_body}
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
    {supervisor_body}
}}
curl() {{
    printf 'curl %s\\n' "$*" >> "{calls_log}"
    {curl_body}
}}
"""


def test_run_hub_update_validates_restarts_and_probes_lapi_and_appsec(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    appsec_acquis = tmp_path / "appsec.yaml"
    state_file.write_text("before\n", encoding="utf-8")
    appsec_acquis.write_text("listen_addr: 127.0.0.1:7422\nsource: appsec\n", encoding="utf-8")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file, appsec_acquis=appsec_acquis) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list")
            printf 'Loaded: 10 parsers\\n' >&2
            cat "{state_file}"
            ;;
        "hub upgrade")
            printf 'after\\n' > "{state_file}"
            ;;
    esac
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    assert "Loaded: 10 parsers" not in result.stdout

    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert calls[:6] == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli hub list -o raw",
        "crowdsec -t -no-api -c /etc/crowdsec/config.yaml",
        "supervisorctl restart crowdsec",
    ]
    assert any("127.0.0.1:8000/health" in c for c in calls[6:])
    assert any("127.0.0.1:7422/" in c for c in calls[6:])


def test_run_hub_update_skips_appsec_probe_when_appsec_acquisition_is_absent(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    state_file.write_text("before\n", encoding="utf-8")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file, appsec_acquis=tmp_path / "missing-appsec.yaml") + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list") cat "{state_file}" ;;
        "hub upgrade") printf 'after\\n' > "{state_file}" ;;
    esac
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert any("127.0.0.1:8000/health" in c for c in calls)
    assert not any("7422" in c for c in calls)


def test_run_hub_update_skips_validation_and_restart_when_already_up_to_date(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    if [ "$1 $2" = "hub list" ]; then
        printf 'same-state\\n'
    fi
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    assert calls_log.read_text(encoding="utf-8").splitlines() == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli hub list -o raw",
    ]


@pytest.mark.parametrize("rel_path", ["GeoLite2-City.mmdb", "nested/subdir/patterns.txt"])
def test_run_hub_update_restarts_on_top_level_and_nested_data_file_changes(tmp_path, rel_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"
    data_file = tmp_path / "data" / rel_path
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_bytes(b"v1")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list") printf 'same-state\\n' ;;
        "hub upgrade") printf 'v2' > "{data_file}" ;;
    esac
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert "crowdsec -t -no-api -c /etc/crowdsec/config.yaml" in calls
    assert "supervisorctl restart crowdsec" in calls
    assert calls.index("crowdsec -t -no-api -c /etc/crowdsec/config.yaml") < calls.index("supervisorctl restart crowdsec")


def test_run_hub_update_ignores_sqlite_and_runtime_trace_dirs_in_data_dir(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / "GeoLite2-City.mmdb").write_bytes(b"mmdb-v1")
    (data_dir / "trace").mkdir()
    (data_dir / "fingerprint_dumps").mkdir()
    db_file = data_dir / "crowdsec.db"
    wal_file = data_dir / "crowdsec.db-wal"
    trace_file = data_dir / "trace" / "debug.json"
    dump_file = data_dir / "fingerprint_dumps" / "dump.txt"
    db_file.write_bytes(b"db-1")
    wal_file.write_bytes(b"wal-1")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list") printf 'same-state\\n' ;;
        "hub upgrade")
            printf 'db-2' > "{db_file}"
            printf 'wal-2' > "{wal_file}"
            printf 'trace-1' > "{trace_file}"
            printf 'dump-1' > "{dump_file}"
            ;;
    esac
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(
    "crowdsec_body",
    [
        "printf 'level=fatal msg=\"bad yaml\"\\n'; return 1",
        "printf 'level=error msg=\"unable to init data for file /var/lib/crowdsec/data/missing.txt\"\\n'; return 0",
        "printf 'level=fatal msg=\"failed to load appsec\"\\n'; return 0",
    ],
    ids=["nonzero-exit", "error-log-exit-0", "fatal-log-exit-0"],
)
def test_run_hub_update_aborts_restart_when_config_validation_fails(tmp_path, crowdsec_body):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    state_file.write_text("v1\n", encoding="utf-8")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file, crowdsec_body=crowdsec_body) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list") cat "{state_file}" ;;
        "hub upgrade") printf 'v2\\n' > "{state_file}" ;;
    esac
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode != 0
    assert pending_file.exists()
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert "crowdsec -t -no-api -c /etc/crowdsec/config.yaml" in calls
    assert "supervisorctl restart crowdsec" not in calls


def test_partial_upgrade_followed_by_failed_index_update_never_restarts_until_reconciled(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    update_calls = tmp_path / "update_calls"
    upgrade_calls = tmp_path / "upgrade_calls"
    state_file.write_text("v1\n", encoding="utf-8")
    update_calls.write_text("0", encoding="utf-8")
    upgrade_calls.write_text("0", encoding="utf-8")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub update")
            n=$(( $(cat "{update_calls}") + 1 ))
            printf '%s' "$n" > "{update_calls}"
            if [ "$n" -eq 2 ]; then
                return 1
            fi
            ;;
        "hub list")
            cat "{state_file}"
            ;;
        "hub upgrade")
            n=$(( $(cat "{upgrade_calls}") + 1 ))
            printf '%s' "$n" > "{upgrade_calls}"
            if [ "$n" -eq 1 ]; then
                printf 'v2-partial\\n' > "{state_file}"
                return 1
            fi
            printf 'v2-complete\\n' > "{state_file}"
            ;;
    esac
}}
"""
    # Cycle 1: partial upgrade writes on disk then fails -> pending marker set, NO validation/restart.
    c1 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c1.returncode != 0
    assert pending_file.exists()
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()
    assert "crowdsec -t -no-api -c /etc/crowdsec/config.yaml" not in calls_log.read_text(encoding="utf-8").splitlines()

    # Cycle 2: hub index refresh fails -> MUST NOT validate or restart on partial/unreconciled files!
    c2 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c2.returncode != 0
    assert pending_file.exists()
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()
    assert "crowdsec -t -no-api -c /etc/crowdsec/config.yaml" not in calls_log.read_text(encoding="utf-8").splitlines()

    # Cycle 3: hub update & upgrade succeed -> validates, restarts, probes ready, clears marker.
    c3 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c3.returncode == 0, c3.stdout
    assert not pending_file.exists()
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert calls.count("crowdsec -t -no-api -c /etc/crowdsec/config.yaml") == 1
    assert calls.count("supervisorctl restart crowdsec") == 1
    assert calls.index("crowdsec -t -no-api -c /etc/crowdsec/config.yaml") < calls.index("supervisorctl restart crowdsec")


def test_run_hub_update_retains_pending_restart_when_readiness_probe_or_restart_fails(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    restart_attempts = tmp_path / "restart_attempts"
    probe_attempts = tmp_path / "probe_attempts"
    state_file.write_text("v1\n", encoding="utf-8")
    restart_attempts.write_text("0", encoding="utf-8")
    probe_attempts.write_text("0", encoding="utf-8")

    sup_body = f"""
if [ "$1" = "restart" ]; then
    n=$(( $(cat "{restart_attempts}") + 1 ))
    printf '%s' "$n" > "{restart_attempts}"
    if [ "$n" -eq 1 ]; then
        return 1
    fi
elif [ "$1" = "status" ]; then
    printf 'crowdsec RUNNING pid 10\\n'
fi
return 0
"""
    curl_body = f"""
n=$(( $(cat "{probe_attempts}") + 1 ))
printf '%s' "$n" > "{probe_attempts}"
if [ "$(cat "{restart_attempts}")" -eq 2 ]; then
    return 7
fi
return 0
"""
    clock_file = tmp_path / "clock"
    clock_file.write_text("1000", encoding="utf-8")
    prelude = make_common_stubs(tmp_path, calls_log, pending_file, curl_body=curl_body, supervisor_body=sup_body) + f"""
date() {{ cat "{clock_file}"; }}
sleep() {{
    now=$(( $(cat "{clock_file}") + $1 ))
    printf '%s' "$now" > "{clock_file}"
    return 0
}}
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list") cat "{state_file}" ;;
        "hub upgrade")
            if [ "$(cat "{state_file}")" = "v1" ]; then
                printf 'v2\\n' > "{state_file}"
            fi
            ;;
    esac
}}
"""
    # Cycle 1: restart itself fails -> marker kept.
    c1 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c1.returncode != 0
    assert pending_file.exists()

    # Cycle 2: restart exits 0, but LAPI readiness probe fails -> marker STILL kept.
    c2 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c2.returncode != 0
    assert pending_file.exists()

    # Cycle 3: restart + readiness probe succeed -> marker cleared.
    c3 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c3.returncode == 0, c3.stdout
    assert not pending_file.exists()

    # Cycle 4: no-op upgrade with no marker -> no restart.
    c4 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c4.returncode == 0, c4.stdout
    restarts = [line for line in calls_log.read_text(encoding="utf-8").splitlines() if line == "supervisorctl restart crowdsec"]
    assert len(restarts) == 3


def test_run_hub_update_retains_pending_restart_when_post_upgrade_list_fails(tmp_path):
    calls_log = tmp_path / "calls.log"
    list_calls = tmp_path / "list_calls"
    pending_file = tmp_path / "restart.pending"
    list_calls.write_text("0", encoding="utf-8")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    if [ "$1 $2" = "hub list" ]; then
        n=$(( $(cat "{list_calls}") + 1 ))
        printf '%s' "$n" > "{list_calls}"
        if [ "$n" -eq 2 ]; then
            return 1
        fi
        printf 'same-state\\n'
    fi
}}
"""
    c1 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c1.returncode != 0
    assert pending_file.exists()

    c2 = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert c2.returncode == 0, c2.stdout
    assert not pending_file.exists()
    assert "supervisorctl restart crowdsec" in calls_log.read_text(encoding="utf-8").splitlines()


def test_run_hub_update_reapplies_disabled_parsers_and_ignores_csv_header(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    parsers_file = tmp_path / "parsers"
    pending_file = tmp_path / "restart.pending"
    state_file.write_text("crowdsecurity/linux,enabled,0.4,desc,collections\n", encoding="utf-8")
    parsers_file.write_text("name,status,version,description\ncrowdsecurity/syslog-logs,enabled,1.0,desc\n", encoding="utf-8")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
export CROWDSEC_DISABLE_PARSERS="name crowdsecurity/geoip-enrich crowdsecurity/not-installed"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list") cat "{state_file}" ;;
        "hub upgrade")
            printf 'crowdsecurity/linux,enabled,0.5,desc,collections\\ncrowdsecurity/geoip-enrich,enabled,0.5,desc,parsers\\n' > "{state_file}"
            printf 'name,status,version,description\\ncrowdsecurity/syslog-logs,enabled,1.0,desc\\ncrowdsecurity/geoip-enrich,enabled,0.5,desc\\n' > "{parsers_file}"
            ;;
        "parsers list") cat "{parsers_file}" ;;
        "parsers remove")
            grep -v "^$3," "{state_file}" > "{state_file}.tmp" && mv "{state_file}.tmp" "{state_file}"
            grep -v "^$3," "{parsers_file}" > "{parsers_file}.tmp" && mv "{parsers_file}.tmp" "{parsers_file}"
            ;;
    esac
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert calls[:8] == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli parsers list -o raw",
        "cscli parsers remove crowdsecurity/geoip-enrich --force",
        "cscli hub list -o raw",
        "crowdsec -t -no-api -c /etc/crowdsec/config.yaml",
        "supervisorctl restart crowdsec",
    ]
    assert "crowdsecurity/geoip-enrich" not in state_file.read_text(encoding="utf-8")


def test_reapply_disabled_parsers_fails_fast_when_parsers_list_fails(tmp_path):
    calls_log = tmp_path / "calls.log"
    prelude = f"""
export CROWDSEC_DISABLE_PARSERS="crowdsecurity/geoip-enrich crowdsecurity/not-installed"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    if [ "$1 $2" = "parsers list" ]; then
        return 1
    fi
}}
"""
    result = run_updater_function(tmp_path, prelude, "reapply_disabled_parsers")
    assert result.returncode != 0
    assert calls_log.read_text(encoding="utf-8").splitlines() == ["cscli parsers list -o raw"]


def test_run_hub_update_aborts_before_restart_when_stop_signal_received_mid_upgrade(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    state_file.write_text("v1\n", encoding="utf-8")

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
stop=0
trap 'stop=1' TERM
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list") cat "{state_file}" ;;
        "hub upgrade")
            printf 'v2\\n' > "{state_file}"
            kill -TERM "$$"
            ;;
    esac
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode != 0
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert "crowdsec -t -no-api -c /etc/crowdsec/config.yaml" not in calls
    assert "supervisorctl restart crowdsec" not in calls


def test_run_hub_update_fails_when_data_dir_is_missing_or_unreadable(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"
    missing_dir = tmp_path / "does-not-exist"

    prelude = make_common_stubs(tmp_path, calls_log, pending_file) + f"""
export CROWDSEC_DATA_DIR="{missing_dir}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    if [ "$1 $2" = "hub list" ]; then
        printf 'same-state\\n'
    fi
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode != 0
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()


def test_run_hub_update_aborts_before_mutation_when_pending_marker_unwritable(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_dir = tmp_path / "restart.pending"
    pending_dir.mkdir()

    prelude = make_common_stubs(tmp_path, calls_log, pending_dir) + f"""
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    if [ "$1 $2" = "hub list" ]; then
        printf 'same-state\\n'
    fi
}}
"""
    result = run_updater_function(tmp_path, prelude, "run_hub_update")
    assert result.returncode != 0
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert "cscli hub upgrade" not in calls
    assert "supervisorctl restart crowdsec" not in calls


def test_wait_for_crowdsec_ready_enforces_wall_clock_deadline(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"
    prelude = (
        make_common_stubs(
            tmp_path,
            calls_log,
            pending_file,
            curl_body="command sleep 1; return 7",
        )
        + """
export CROWDSEC_HUB_READY_TIMEOUT="2"
"""
    )
    started = monotonic()
    result = run_updater_function(tmp_path, prelude, "wait_for_crowdsec_ready")
    elapsed = monotonic() - started
    assert result.returncode != 0
    assert "Timed out after 2s" in result.stdout
    assert elapsed < 4.5, f"readiness wait exceeded wall-clock deadline: {elapsed:.2f}s"


def test_wait_for_crowdsec_ready_fails_fast_when_crowdsec_is_fatal(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"
    prelude = (
        make_common_stubs(
            tmp_path,
            calls_log,
            pending_file,
            supervisor_body='printf "crowdsec FATAL Exited too quickly\\n"; return 0',
            curl_body="return 7",
        )
        + """
export CROWDSEC_HUB_READY_TIMEOUT="30"
"""
    )
    started = monotonic()
    result = run_updater_function(tmp_path, prelude, "wait_for_crowdsec_ready")
    elapsed = monotonic() - started
    assert result.returncode != 0
    assert "FATAL" in result.stdout
    assert elapsed < 3.0


@pytest.mark.parametrize(
    "acquis_content, expected_url",
    [
        ("listen_addr: 127.0.0.1:7422 # local\nsource: appsec\n", "http://127.0.0.1:7422/"),
        ('listen_addr: "0.0.0.0:7422"\npath: appsec\n', "http://127.0.0.1:7422/appsec"),
        ("listen_addr: :7422\n", "http://127.0.0.1:7422/"),
        ("listen_socket: /var/run/crowdsec/appsec.sock\nsource: appsec\n", ""),
    ],
)
def test_resolve_appsec_probe_url(tmp_path, acquis_content, expected_url):
    acquis = tmp_path / "appsec.yaml"
    acquis.write_text(acquis_content, encoding="utf-8")
    result = run_updater_function(tmp_path, f'export CROWDSEC_APPSEC_ACQUIS_FILE="{acquis}"', "resolve_appsec_probe_url")
    assert result.returncode == 0, result.stdout
    assert result.stdout.strip() == expected_url


def live_process_group_members(pgid: int) -> List[Tuple[int, str]]:
    """Return `(pid, comm)` for non-zombie processes currently in process group `pgid`.

    In container sandboxes where PID 1 does not reap orphaned children, exited
    pipeline members remain as zombies (`Z`) in the process group and keep
    `os.killpg(pgid, 0)` succeeding even after every process has terminated.
    """
    proc_root = Path("/proc")
    if proc_root.is_dir():
        alive: List[Tuple[int, str]] = []
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                stat_text = (entry / "stat").read_text(encoding="utf-8")
            except OSError:
                continue
            lparen = stat_text.find("(")
            rparen = stat_text.rfind(")")
            if lparen == -1 or rparen == -1 or rparen <= lparen:
                continue
            comm_start = lparen + 1
            fields_start = rparen + 2
            comm = stat_text[comm_start:rparen]
            fields = stat_text[fields_start:].split()
            if len(fields) < 3:
                continue
            state, pgrp = fields[0], fields[2]
            if state not in ("Z", "X") and pgrp == str(pgid):
                alive.append((int(entry.name), comm))
        return alive
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return []
    return [(pgid, "")]


def test_main_exits_promptly_on_sigterm_under_service_log_wrapper(tmp_path):
    env = clean_env(
        {
            "_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE": "yes",
            "CROWDSEC_HUB_UPDATE_INTERVAL": "3600",
            "CROWDSEC_HUB_LAST_RUN_FILE": str(tmp_path / "last-run"),
        }
    )
    proc = Popen(
        ["bash", str(LOG_WRAPPER), "crowdsec", "[CROWDSEC-HUB] ", str(UPDATER)],
        env=env,
        stdout=PIPE,
        stderr=STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        output = wait_for_output_line(proc, "[CROWDSEC-HUB] Started periodic CrowdSec hub updater", timeout=5.0)
        assert "[CROWDSEC-HUB]" in output
        # Wait until the updater has actually spawned its background sleep child.
        if Path("/proc").is_dir():
            wait_deadline = monotonic() + 2.0
            while monotonic() < wait_deadline:
                if any(comm == "sleep" for _, comm in live_process_group_members(proc.pid)):
                    break
                time_sleep(0.05)
            else:
                pytest.fail("updater did not spawn background sleep child before SIGTERM")
        started = monotonic()
        os.killpg(proc.pid, SIGTERM)
        out, _ = proc.communicate(timeout=5)
        group_deadline = monotonic() + 3.0
        alive: List[Tuple[int, str]] = []
        while monotonic() < group_deadline:
            alive = live_process_group_members(proc.pid)
            if not alive:
                break
            time_sleep(0.05)
        else:
            pytest.fail(f"process group {proc.pid} still has live members {alive} after SIGTERM (output: {out!r})")
        elapsed = monotonic() - started
        assert elapsed < 3.0, f"SIGTERM shutdown took {elapsed:.2f}s (output: {out!r})"
    finally:
        try:
            os.killpg(proc.pid, SIGKILL)
        except ProcessLookupError:
            pass
        if proc.poll() is None:
            proc.wait(timeout=5)


@pytest.mark.skipif(which("supervisord") is None or which("supervisorctl") is None, reason="supervisor required")
def test_supervisord_reload_never_starts_disabled_updater(tmp_path):
    """Real supervisord regression: `supervisorctl update all; stop all; start all`
    must not spawn the updater when disabled (not included in supervisor.d/*.ini)."""
    sup_dir = tmp_path / "supervisor.d"
    sup_dir.mkdir()
    # Ship the template only — disabled state leaves no *.ini for crowdsec-hub-update.
    (sup_dir / "crowdsec-hub-update.ini.tpl").write_text(UNIT_TPL.read_text(encoding="utf-8"), encoding="utf-8")
    (sup_dir / "dummy.ini").write_text(
        "[program:dummy]\ncommand=/bin/sh -c 'sleep 300'\nautostart=true\nautorestart=false\nstartsecs=1\n",
        encoding="utf-8",
    )

    sock = tmp_path / "supervisor.sock"
    pidfile = tmp_path / "supervisord.pid"
    conf = tmp_path / "supervisord.conf"
    conf.write_text(
        f"[supervisord]\nnodaemon=true\nlogfile=/dev/null\npidfile={pidfile}\n"
        f"[supervisorctl]\nserverurl=unix://{sock}\n"
        f"[unix_http_server]\nfile={sock}\n"
        "[rpcinterface:supervisor]\nsupervisor.rpcinterface_factory=supervisor.rpcinterface:make_main_rpcinterface\n"
        f"[include]\nfiles={sup_dir}/*.ini\n",
        encoding="utf-8",
    )

    proc = Popen(["supervisord", "-c", str(conf)], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True)
    try:
        deadline = monotonic() + 10.0
        while not sock.exists() and monotonic() < deadline:
            time_sleep(0.1)
        assert sock.exists(), "supervisord socket did not appear"

        for args in (["update", "all"], ["stop", "all"], ["start", "all"]):
            res = run(["supervisorctl", "-c", str(conf), *args], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True)
            assert res.returncode == 0, f"supervisorctl {args} failed: {res.stdout}"

        status = run(["supervisorctl", "-c", str(conf), "status"], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True)
        assert status.returncode == 0, status.stdout
        assert "crowdsec-hub-update" not in status.stdout
        assert "FATAL" not in status.stdout
    finally:
        run(["supervisorctl", "-c", str(conf), "shutdown"], env=clean_env(), stdout=PIPE, stderr=STDOUT, text=True)
        try:
            proc.wait(timeout=5)
        except TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
