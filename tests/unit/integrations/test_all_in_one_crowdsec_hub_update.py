"""The All-in-one image supports opt-in periodic CrowdSec hub updates.

By default `cscli hub update` and collection upgrades only run once on startup in
`entrypoint.sh`. Setting `CROWDSEC_HUB_AUTO_UPDATE=yes` enables the supervised
`crowdsec-hub-update` program, which periodically runs `cscli hub update` and
`cscli hub upgrade`, reapplies `CROWDSEC_DISABLE_PARSERS`, and restarts only
`crowdsec` when hub items or data files changed (retaining pending restarts across
cycles until a restart succeeds).

These tests exercise the shipped script, supervisor unit, entrypoint helper, and
Configurator allowlist against temporary files and stubbed binaries.
"""

from pathlib import Path
from re import DOTALL, MULTILINE, search
from select import select
from shutil import which
from signal import SIGTERM
from subprocess import PIPE, STDOUT, CompletedProcess, Popen, run
from time import monotonic

import pytest

ROOT = Path(__file__).resolve().parents[3]
AIO_DIR = ROOT / "src" / "all-in-one"
ENTRYPOINT = AIO_DIR / "entrypoint.sh"
UPDATER = AIO_DIR / "crowdsec-hub-update.sh"
UNIT_INI = AIO_DIR / "supervisor.d" / "crowdsec-hub-update.ini"
CONFIGURATOR = ROOT / "src" / "common" / "gen" / "Configurator.py"

pytestmark = pytest.mark.skipif(which("bash") is None, reason="bash required")


def shipped_entrypoint_function(name: str) -> str:
    match = search(rf"^function {name}\(\) \{{\n.*?^\}}\n", ENTRYPOINT.read_text(encoding="utf-8"), DOTALL | MULTILINE)
    assert match, f"entrypoint.sh no longer defines {name}"
    return match.group(0)


def call_configure(enabled: str, ini_file: Path, interval: str = "86400") -> CompletedProcess:
    script = (
        'log() { echo "$2 $3"; }\n'
        f'{shipped_entrypoint_function("is_crowdsec_hub_auto_update_enabled")}\n'
        f'{shipped_entrypoint_function("configure_crowdsec_hub_updater")}\n'
        'configure_crowdsec_hub_updater "$1" "$2" "$3"\n'
    )
    return run(["bash", "-c", script, "bash", enabled, str(ini_file), interval], stdout=PIPE, stderr=STDOUT, text=True)


def run_updater_function(prelude: str, invocation: str, env: dict = None) -> CompletedProcess:
    script = f'export CROWDSEC_DATA_DIR="/nonexistent-crowdsec-data-dir"\nsource "{UPDATER}"\n{prelude}\n{invocation}\n'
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


def test_supervisor_unit_is_disabled_by_default_and_uses_log_wrapper():
    content = UNIT_INI.read_text(encoding="utf-8")
    assert "autostart=false" in content
    assert "autorestart=false" in content
    assert "user=nginx" in content
    assert "service-log-wrapper.sh crowdsec" in content
    assert "/usr/share/bunkerweb/all-in-one/crowdsec-hub-update.sh" in content


def test_configurator_allows_hub_update_env_vars():
    content = CONFIGURATOR.read_text(encoding="utf-8")
    assert '"CROWDSEC_HUB_AUTO_UPDATE"' in content
    assert '"CROWDSEC_HUB_UPDATE_INTERVAL"' in content


@pytest.mark.parametrize("flag", ["yes", "YES", "true", "True"])
def test_entrypoint_enables_unit_when_opted_in(tmp_path, flag):
    ini_file = tmp_path / "crowdsec-hub-update.ini"
    ini_file.write_text(UNIT_INI.read_text(encoding="utf-8"), encoding="utf-8")

    result = call_configure(flag, ini_file, "21600")
    assert result.returncode == 0, result.stdout
    content = ini_file.read_text(encoding="utf-8")
    assert "autostart=true" in content
    assert "autorestart=true" in content
    assert "✅" in result.stdout
    assert "21600s" in result.stdout


@pytest.mark.parametrize("flag", ["no", "false", "", "anything-else"])
def test_entrypoint_disables_unit_and_resets_across_restarts(tmp_path, flag):
    ini_file = tmp_path / "crowdsec-hub-update.ini"
    ini_file.write_text(UNIT_INI.read_text(encoding="utf-8"), encoding="utf-8")

    assert call_configure("yes", ini_file, "3600").returncode == 0
    assert "autostart=true" in ini_file.read_text(encoding="utf-8")

    result = call_configure(flag, ini_file, "3600")
    assert result.returncode == 0, result.stdout
    content = ini_file.read_text(encoding="utf-8")
    assert "autostart=false" in content
    assert "autorestart=false" in content


@pytest.mark.parametrize("bad_interval", ["0", "-10", "abc", "6h"])
def test_entrypoint_warns_and_falls_back_on_invalid_interval(tmp_path, bad_interval):
    ini_file = tmp_path / "crowdsec-hub-update.ini"
    ini_file.write_text(UNIT_INI.read_text(encoding="utf-8"), encoding="utf-8")

    result = call_configure("yes", ini_file, bad_interval)
    assert result.returncode == 0, result.stdout
    assert "⚠️" in result.stdout
    assert "86400s" in result.stdout


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", "86400"),
        ("21600", "21600"),
        ("3600", "3600"),
        ("0", "86400"),
        ("-5", "86400"),
        ("6h", "86400"),
    ],
)
def test_resolve_hub_update_interval(raw, expected):
    result = run_updater_function("", f'resolve_hub_update_interval "{raw}"')
    assert result.returncode == 0, result.stdout
    assert result.stdout.splitlines()[-1] == expected


def test_run_hub_update_restarts_crowdsec_when_items_change(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    state_file.write_text("before", encoding="utf-8")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list")
            cat "{state_file}"
            ;;
        "hub upgrade")
            printf 'after\\n' > "{state_file}"
            ;;
    esac
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    result = run_updater_function(prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    assert calls_log.read_text(encoding="utf-8").splitlines() == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli hub list -o raw",
        "supervisorctl restart crowdsec",
    ]


def test_run_hub_update_skips_restart_when_already_up_to_date(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    if [ "$1 $2" = "hub list" ]; then
        printf 'same-state\\n'
    fi
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    result = run_updater_function(prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    assert calls_log.read_text(encoding="utf-8").splitlines() == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli hub list -o raw",
    ]


def test_run_hub_update_restarts_on_data_file_change_without_reload_message(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    mmdb = data_dir / "GeoLite2-City.mmdb"
    mmdb.write_bytes(b"mmdb-v1")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
export CROWDSEC_DATA_DIR="{data_dir}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list")
            printf 'same-state\\n'
            ;;
        "hub upgrade")
            # Docker cscli does not emit a systemd reload message; only the data file changes.
            printf 'Action plan:\\ncheck & update data files\\n'
            printf 'mmdb-v2' > "{mmdb}"
            ;;
    esac
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    result = run_updater_function(prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    assert calls_log.read_text(encoding="utf-8").splitlines() == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli hub list -o raw",
        "supervisorctl restart crowdsec",
    ]


def test_run_hub_update_ignores_sqlite_db_changes_in_data_dir(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "GeoLite2-City.mmdb").write_bytes(b"mmdb-v1")
    db_file = data_dir / "crowdsec.db"
    wal_file = data_dir / "crowdsec.db-wal"
    db_file.write_bytes(b"db-1")
    wal_file.write_bytes(b"wal-1")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
export CROWDSEC_DATA_DIR="{data_dir}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list")
            printf 'same-state\\n'
            ;;
        "hub upgrade")
            printf 'db-2' > "{db_file}"
            printf 'wal-2' > "{wal_file}"
            ;;
    esac
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    result = run_updater_function(prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    assert not pending_file.exists()
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()


def test_run_hub_update_retains_pending_restart_across_cycles_after_restart_failure(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    restart_attempts = tmp_path / "restart_attempts"
    state_file.write_text("v1", encoding="utf-8")
    restart_attempts.write_text("0", encoding="utf-8")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list")
            cat "{state_file}"
            ;;
        "hub upgrade")
            if [ "$(cat "{state_file}")" = "v1" ]; then
                printf 'v2\\n' > "{state_file}"
            fi
            ;;
    esac
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
    n=$(( $(cat "{restart_attempts}") + 1 ))
    printf '%s' "$n" > "{restart_attempts}"
    if [ "$n" -eq 1 ]; then
        return 1
    fi
    return 0
}}
"""
    # Cycle 1: upgrade changes v1 -> v2, restart fails -> pending marker remains set.
    c1 = run_updater_function(prelude, "run_hub_update")
    assert c1.returncode != 0
    assert pending_file.exists()

    # Cycle 2: no-op upgrade (v2 == v2), pending restart is retried and succeeds -> marker cleared.
    c2 = run_updater_function(prelude, "run_hub_update")
    assert c2.returncode == 0, c2.stdout
    assert not pending_file.exists()

    # Cycle 3: no-op upgrade with no pending marker -> no restart.
    c3 = run_updater_function(prelude, "run_hub_update")
    assert c3.returncode == 0, c3.stdout
    assert not pending_file.exists()

    restarts = [line for line in calls_log.read_text(encoding="utf-8").splitlines() if line == "supervisorctl restart crowdsec"]
    assert len(restarts) == 2


def test_run_hub_update_retains_pending_restart_when_post_upgrade_list_fails(tmp_path):
    calls_log = tmp_path / "calls.log"
    list_calls = tmp_path / "list_calls"
    pending_file = tmp_path / "restart.pending"
    list_calls.write_text("0", encoding="utf-8")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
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
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    c1 = run_updater_function(prelude, "run_hub_update")
    assert c1.returncode != 0
    assert pending_file.exists()

    c2 = run_updater_function(prelude, "run_hub_update")
    assert c2.returncode == 0, c2.stdout
    assert not pending_file.exists()
    assert "supervisorctl restart crowdsec" in calls_log.read_text(encoding="utf-8").splitlines()


def test_run_hub_update_reapplies_disabled_parsers_before_final_list_and_restart(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    parsers_file = tmp_path / "parsers"
    pending_file = tmp_path / "restart.pending"
    state_file.write_text("crowdsecurity/linux,enabled,0.4,desc,collections\n", encoding="utf-8")
    parsers_file.write_text("name,status,version,description\ncrowdsecurity/syslog-logs,enabled,1.0,desc\n", encoding="utf-8")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
export CROWDSEC_DISABLE_PARSERS="crowdsecurity/geoip-enrich crowdsecurity/not-installed"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list")
            cat "{state_file}"
            ;;
        "hub upgrade")
            printf 'crowdsecurity/linux,enabled,0.5,desc,collections\\ncrowdsecurity/geoip-enrich,enabled,0.5,desc,parsers\\n' > "{state_file}"
            printf 'name,status,version,description\\ncrowdsecurity/syslog-logs,enabled,1.0,desc\\ncrowdsecurity/geoip-enrich,enabled,0.5,desc\\n' > "{parsers_file}"
            ;;
        "parsers list")
            cat "{parsers_file}"
            ;;
        "parsers remove")
            grep -v "^$3," "{state_file}" > "{state_file}.tmp" && mv "{state_file}.tmp" "{state_file}"
            grep -v "^$3," "{parsers_file}" > "{parsers_file}.tmp" && mv "{parsers_file}.tmp" "{parsers_file}"
            ;;
    esac
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    result = run_updater_function(prelude, "run_hub_update")
    assert result.returncode == 0, result.stdout
    calls = calls_log.read_text(encoding="utf-8").splitlines()
    assert calls == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli parsers list -o raw",
        "cscli parsers remove crowdsecurity/geoip-enrich --force",
        "cscli hub list -o raw",
        "supervisorctl restart crowdsec",
    ]
    assert "crowdsecurity/geoip-enrich" not in state_file.read_text(encoding="utf-8")


def test_pending_restart_fallback_reapplies_disabled_parsers_before_restarting(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    parsers_file = tmp_path / "parsers"
    pending_file = tmp_path / "restart.pending"
    remove_attempts = tmp_path / "remove_attempts"
    update_attempts = tmp_path / "update_attempts"
    state_file.write_text("crowdsecurity/linux,enabled,0.4,desc,collections\n", encoding="utf-8")
    parsers_file.write_text("name,status,version,description\n", encoding="utf-8")
    remove_attempts.write_text("0", encoding="utf-8")
    update_attempts.write_text("0", encoding="utf-8")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
export CROWDSEC_DATA_DIR="{tmp_path / 'empty-data'}"
export CROWDSEC_DISABLE_PARSERS="crowdsecurity/geoip-enrich"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub update")
            n=$(( $(cat "{update_attempts}") + 1 ))
            printf '%s' "$n" > "{update_attempts}"
            if [ "$n" -ge 2 ]; then
                return 1
            fi
            ;;
        "hub list")
            cat "{state_file}"
            ;;
        "hub upgrade")
            printf 'crowdsecurity/linux,enabled,0.5,desc,collections\\ncrowdsecurity/geoip-enrich,enabled,0.5,desc,parsers\\n' > "{state_file}"
            printf 'name,status,version,description\\ncrowdsecurity/geoip-enrich,enabled,0.5,desc\\n' > "{parsers_file}"
            ;;
        "parsers list")
            cat "{parsers_file}"
            ;;
        "parsers remove")
            n=$(( $(cat "{remove_attempts}") + 1 ))
            printf '%s' "$n" > "{remove_attempts}"
            if [ "$n" -le 2 ]; then
                return 1
            fi
            grep -v "^$3," "{parsers_file}" > "{parsers_file}.tmp" && mv "{parsers_file}.tmp" "{parsers_file}"
            ;;
    esac
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    # Cycle 1: upgrade re-enables excluded parser, removal fails -> pending marker set, no restart.
    c1 = run_updater_function(prelude, "run_hub_update")
    assert c1.returncode != 0
    assert pending_file.exists()
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()

    # Cycle 2: hub update fails, fallback tries parser removal which fails again -> still no restart.
    c2 = run_updater_function(prelude, "run_hub_update")
    assert c2.returncode != 0
    assert pending_file.exists()
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()

    # Cycle 3: hub update fails, fallback removes excluded parser -> restarts crowdsec and clears marker.
    c3 = run_updater_function(prelude, "run_hub_update")
    assert c3.returncode != 0
    assert not pending_file.exists()
    assert "supervisorctl restart crowdsec" in calls_log.read_text(encoding="utf-8").splitlines()


def test_run_hub_update_retains_pending_restart_after_partial_upgrade_failure(tmp_path):
    calls_log = tmp_path / "calls.log"
    state_file = tmp_path / "state"
    pending_file = tmp_path / "restart.pending"
    upgrade_calls = tmp_path / "upgrade_calls"
    state_file.write_text("v1", encoding="utf-8")
    upgrade_calls.write_text("0", encoding="utf-8")

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    case "$1 $2" in
        "hub list")
            cat "{state_file}"
            ;;
        "hub upgrade")
            n=$(( $(cat "{upgrade_calls}") + 1 ))
            printf '%s' "$n" > "{upgrade_calls}"
            if [ "$n" -eq 1 ]; then
                printf 'v2\\n' > "{state_file}"
                return 1
            fi
            ;;
    esac
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    # Cycle 1: upgrade writes v2 on disk then fails on trailing step -> pending marker set, no restart yet.
    c1 = run_updater_function(prelude, "run_hub_update")
    assert c1.returncode != 0
    assert pending_file.exists()
    assert "supervisorctl restart crowdsec" not in calls_log.read_text(encoding="utf-8").splitlines()

    # Cycle 2: no-op upgrade succeeds -> pending restart is executed and marker cleared.
    c2 = run_updater_function(prelude, "run_hub_update")
    assert c2.returncode == 0, c2.stdout
    assert not pending_file.exists()
    assert "supervisorctl restart crowdsec" in calls_log.read_text(encoding="utf-8").splitlines()


def test_run_hub_update_does_not_restart_when_cscli_fails(tmp_path):
    calls_log = tmp_path / "calls.log"
    pending_file = tmp_path / "restart.pending"

    prelude = f"""
export CROWDSEC_HUB_PENDING_RESTART_FILE="{pending_file}"
cscli() {{
    printf 'cscli %s\\n' "$*" >> "{calls_log}"
    if [ "$1 $2" = "hub update" ]; then
        return 1
    fi
}}
supervisorctl() {{
    printf 'supervisorctl %s\\n' "$*" >> "{calls_log}"
}}
"""
    result = run_updater_function(prelude, "run_hub_update")
    assert result.returncode != 0
    assert not pending_file.exists()
    assert calls_log.read_text(encoding="utf-8").splitlines() == ["cscli hub update"]


def test_main_exits_promptly_on_sigterm():
    proc = Popen(
        ["bash", str(UPDATER)],
        env={"CROWDSEC_HUB_UPDATE_INTERVAL": "3600", "PATH": "/usr/bin:/bin"},
        stdout=PIPE,
        stderr=STDOUT,
        text=True,
    )
    try:
        wait_for_output_line(proc, "Started periodic CrowdSec hub updater", timeout=5.0)
        started = monotonic()
        proc.send_signal(SIGTERM)
        out, _ = proc.communicate(timeout=5)
        elapsed = monotonic() - started
        assert proc.returncode == 0, out
        assert elapsed < 3.0, f"SIGTERM shutdown took {elapsed:.2f}s"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
