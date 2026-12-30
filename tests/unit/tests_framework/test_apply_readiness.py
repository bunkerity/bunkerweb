"""Both package waits require a completed apply before checking the worker's push record."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[2]
READY = "[notice] [INIT-WORKERS-0] BunkerWeb is ready to fool hackers !"
LIVE = "[notice] [HOTAPPLY] settings applied without a reload (generation 3)"
LOADED = "[notice] [HOTAPPLY] generation 3 loaded in 12 ms"


@pytest.mark.parametrize("freebsd", ["true", "false"])
@pytest.mark.parametrize("line,accepted", [(READY, True), (LIVE, True), ("", False), ("[error] [HOTAPPLY] apply failed", False), (LOADED, False)])
def test_package_wait(tmp_path, line, accepted, freebsd):
    scripts = tmp_path / "tests/scripts"
    scripts.mkdir(parents=True)
    (tmp_path / "tests/utils").symlink_to(TESTS / "utils")
    (tmp_path / "error.log").write_text(line)
    (scripts / "utils.sh").write_text("""
IS_FREEBSD=$2
redis_cli() { if [ "$1" = ping ]; then echo PONG; else echo 1; fi; }
log() { echo "$*"; }
log_port_holders() { :; }
sleep() { :; }
grep() {
    if [[ ${!#} == /var/log/bunkerweb/error.log ]]; then
        command grep "${@:1:$#-1}" error.log
    else
        command grep "$@"
    fi
}
docker() { if [[ $5 == grep ]]; then shift 4; "$@"; fi; }
config_wait_applies() { return 0; }
python3() { echo "$*"; }
""")
    result = subprocess.run(["bash", TESTS / "scripts/wait.sh", "Linux", freebsd], cwd=tmp_path, capture_output=True, text=True, timeout=5)
    assert result.returncode == (0 if accepted else 1), result
    assert ("tests/wait_config.py" in result.stdout) == accepted


def test_count_completed_pushes():
    spec = importlib.util.spec_from_file_location("logfile", TESTS / "utils/logfile.py")
    logfile = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(logfile)
    assert logfile.count_ready([LOADED, LIVE, LIVE]) == 1
    assert logfile.count_ready([READY, LOADED, LIVE]) == 2
    assert logfile.count_ready([LIVE, LIVE.replace("generation 3", "generation 4")]) == 2
    assert logfile.count_ready([READY, READY]) == 2
    assert logfile.count_ready([f"2026-12-30T08:18:20.100000000Z {LIVE}"], "2026-12-30T08:18:20.200000+00:00") == 0
