"""The All-in-one image supports opt-in periodic CrowdSec hub updates.

By default `cscli hub update` and collection upgrades only run once on startup in
`entrypoint.sh`. Setting `CROWDSEC_HUB_AUTO_UPDATE=yes` enables the supervised
`crowdsec-hub-update` program, which periodically runs `cscli hub update` and
`cscli hub upgrade` and restarts only `crowdsec` when installed hub items changed.

These tests exercise the shipped script, supervisor unit, entrypoint helper, and
Configurator allowlist against temporary files and stubbed binaries.
"""

from pathlib import Path
from re import DOTALL, MULTILINE, search
from shutil import which
from signal import SIGTERM
from subprocess import PIPE, STDOUT, CompletedProcess, Popen, run
from time import monotonic, sleep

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


def run_updater_function(prelude: str, invocation: str) -> CompletedProcess:
    script = f'source "{UPDATER}"\n{prelude}\n{invocation}\n'
    return run(["bash", "-c", script], stdout=PIPE, stderr=STDOUT, text=True)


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
    state_file.write_text("before", encoding="utf-8")

    prelude = f"""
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
    assert calls_log.read_text(encoding="utf-8").splitlines() == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli hub list -o raw",
        "supervisorctl restart crowdsec",
    ]


def test_run_hub_update_skips_restart_when_already_up_to_date(tmp_path):
    calls_log = tmp_path / "calls.log"

    prelude = f"""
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
    assert calls_log.read_text(encoding="utf-8").splitlines() == [
        "cscli hub update",
        "cscli hub list -o raw",
        "cscli hub upgrade",
        "cscli hub list -o raw",
    ]


def test_run_hub_update_does_not_restart_when_cscli_fails(tmp_path):
    calls_log = tmp_path / "calls.log"

    prelude = f"""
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
        sleep(0.3)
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
