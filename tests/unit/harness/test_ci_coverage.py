"""A failed coverage part must survive the other parts finishing successfully."""

import os
import queue
import re
import signal
import subprocess
import threading
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("failure", ["", "sqlite-db", "sqlite-scheduler", "sqlite-rest"])
def test_coverage_step_waits_for_every_part(tmp_path, failure):
    workflow = yaml.safe_load((ROOT / ".github/workflows/unit-tests.yml").read_text())
    steps = workflow["jobs"]["coverage"]["steps"]
    script = next(step["run"] for step in steps if step["name"] == "Measure unit tests (SQLite and legacy subprocesses)")
    (tmp_path / ".cache/unit-coverage").mkdir(parents=True)
    timeout = tmp_path / "timeout"
    timeout.write_text('#!/bin/sh\necho "measured $COVERAGE_FILE"\n[ "${COVERAGE_FILE##*/}" != "$FAIL_PART" ]\n')
    timeout.chmod(0o755)
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        cwd=tmp_path,
        env=os.environ | {"PATH": f"{tmp_path}:{os.environ['PATH']}", "FAIL_PART": failure},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert (result.returncode != 0) == bool(failure), result.stdout + result.stderr
    for part in ("db", "scheduler", "rest"):
        assert f"measured .cache/unit-coverage/sqlite-{part}" in result.stdout


def sqlite_step():
    workflow = yaml.safe_load((ROOT / ".github/workflows/unit-tests.yml").read_text())
    steps = workflow["jobs"]["sqlite"]["steps"]
    return next(step["run"] for step in steps if step["name"] == "Run unit tests (SQLite, full suite incl. slow tier)")


def fake_python(directory, body):
    python = directory / "python"
    python.write_text(f"#!/bin/sh\n{body}")
    python.chmod(0o755)
    return os.environ | {"PATH": f"{directory}:{os.environ['PATH']}"}


@pytest.mark.parametrize("failure,code", [("", 0), *((part, code) for part in ("db", "scheduler", "rest") for code in (1, 124, 137))])
def test_sqlite_step_runs_every_test_file_once_and_keeps_every_exit_code(tmp_path, failure, code):
    # Each group waits for all three to start, so groups run one after another exit 99.
    env = fake_python(
        tmp_path,
        """echo "ran $*"
: > "started-$$"
tries=0
while [ "$(ls started-* | wc -l)" -lt 3 ]; do
  tries=$((tries + 1))
  [ "$tries" -lt 600 ] || exit 99
  sleep 0.1
done
case "$*" in *"/cache-$FAIL_PART") exit "$FAIL_CODE" ;; esac
""",
    )
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", sqlite_step()],
        cwd=tmp_path,
        env=env | {"FAIL_PART": failure or "none", "FAIL_CODE": str(code)},
        capture_output=True,
        text=True,
        timeout=240,
    )
    assert result.returncode == code, result.stdout + result.stderr

    # Read the grouped copy only: it must be complete, whatever the live view showed.
    grouped = re.findall(r"^::group::.*?^::endgroup::$", result.stdout, re.M | re.S)
    runs = [line.split() for group in grouped for line in group.splitlines() if line.startswith("ran ")]
    assert len(runs) == 3, result.stdout
    command = "tests/unit/lua_coverage.py run .cache/lua-coverage -- timeout -k 30 1500 python -u -m pytest".split()
    groups, cache_dirs = [], set()
    for args in runs:
        end = len(command) + 1
        assert args[1:end] == command
        selection = args[end:]
        paths = [Path(arg) for arg in selection if arg.startswith("tests/")]
        ignored = [Path(arg.removeprefix("--ignore=")) for arg in selection if arg.startswith("--ignore=")]
        # Anything else could deselect tests behind this check's back.
        options = [arg for arg in selection if not arg.startswith(("tests/", "--ignore="))]
        assert options[:-1] == ["-o", "faulthandler_timeout=120", "-o"] and options[-1].startswith("cache_dir="), options
        cache_dirs.add(options[-1])
        groups.append((paths, ignored))
    assert len(cache_dirs) == 3, cache_dirs
    files = [path.relative_to(ROOT) for pattern in ("test_*.py", "*_test.py") for path in (ROOT / "tests/unit").rglob(pattern)]
    for file in files:
        if any(part.startswith(".") for part in file.parts):  # a local virtualenv
            continue
        owners = [paths for paths, ignored in groups if any(map(file.is_relative_to, paths)) and not any(map(file.is_relative_to, ignored))]
        assert len(owners) == 1, f"{file} is run by {len(owners)} groups"


def test_sqlite_step_shows_live_output_and_ends_when_an_orphan_holds_stdout(tmp_path):
    # The db group prints, leaves an orphan on its stdout, then dies as a `timeout -k` kill does.
    env = fake_python(
        tmp_path,
        """case "$*" in *"/cache-db") ;; *) exit 0 ;; esac
sleep 600 &
echo $! > orphan.pid
echo "db is running"
while [ ! -e release ]; do sleep 0.1; done
kill -KILL $$
""",
    )
    process = subprocess.Popen(
        ["bash", "-eo", "pipefail", "-c", sqlite_step()],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    lines = queue.Queue()

    def read():
        assert process.stdout is not None
        for line in process.stdout:
            lines.put(line)
        lines.put("")  # end of file: nothing holds the step's output any more

    threading.Thread(target=read, daemon=True).start()
    try:
        seen = []
        while "db is running\n" not in seen:
            seen.append(lines.get(timeout=60))
            assert seen[-1], seen
        (tmp_path / "release").touch()
        while line := lines.get(timeout=60):
            seen.append(line)
        assert process.wait(timeout=60) == 137, seen
        assert "==> .cache/unit-sqlite/db.log <==\n" in seen  # the live view names the group
        assert "::group::SQLite tests (db)\ndb is running\n::endgroup::\n" in "".join(seen)
        os.kill(int((tmp_path / "orphan.pid").read_text()), 0)  # the step ended with the orphan still alive
    finally:
        os.killpg(process.pid, signal.SIGKILL)  # also takes the orphan down
        process.wait()
