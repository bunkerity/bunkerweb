"""Each spec starts on its own database: build.sh drops the volumes the previous one left, a restart inside a spec keeps them.

start.sh creates the volume outside compose, and Docker Compose 5 refuses to delete a volume it did not create
("Volume bw-storage Skipped Volume was not created by Docker Compose"), so no `down -v` removes it any more. Run back to back
on one host, `antibot` and `blacklist` booted on the bans the previous spec had left and went red.
`bw-data` holds the database of the specs that run a database server. Compose deletes it at the end of a run, but a killed
run leaves it, and the next spec booted on that run's settings (`SERVER_NAME` owned by `autoconf`, no setup wizard).
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "tests/scripts"

# A volume is the file of its name, a container still mounting it the `in-use` file; every call is recorded.
DOCKER = """#!/bin/sh
echo "$@" >> "{tmp}/docker.args"
case "$1 $2" in
    "volume inspect") [ -f "{tmp}/$3" ] ;;
    "volume rm") if [ -f "{tmp}/in-use" ] ; then echo "remove $3: volume is in use" >&2 ; exit 1 ; fi ; rm -f "{tmp}/$3" ;;
esac
"""


def _run(tmp_path, integration, *state, command="drop_storage_volume"):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(DOCKER.format(tmp=tmp_path), encoding="utf-8")
    (bin_dir / "docker").chmod(0o755)
    for name in state:
        (tmp_path / name).touch()
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    # `trap - EXIT`: utils.sh arms the stack teardown on source, which is not under test here
    result = subprocess.run(
        ["bash", "-c", f"source tests/scripts/utils.sh; trap - EXIT; {command}", "test", integration, "core"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    calls = tmp_path / "docker.args"
    return result, calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


@pytest.mark.parametrize("integration", ["docker", "autoconf"])
def test_the_volume_of_a_previous_spec_is_removed(tmp_path, integration):
    result, calls = _run(tmp_path, integration, "bw-storage")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "volume rm bw-storage" in calls and not (tmp_path / "bw-storage").exists()


def test_a_clean_host_passes(tmp_path):
    result, calls = _run(tmp_path, "docker")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "volume rm bw-storage" not in calls


def test_a_volume_that_cannot_be_removed_stops_the_run(tmp_path):
    result, _ = _run(tmp_path, "docker", "bw-storage", "in-use")
    assert result.returncode == 1
    assert "bw-storage" in result.stdout


@pytest.mark.parametrize("integration", ["linux", "kubernetes", "all-in-one"])
def test_other_integrations_are_left_alone(tmp_path, integration):
    result, calls = _run(tmp_path, integration, "bw-storage")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not calls


def _function(script, name):
    body = (SCRIPTS / script).read_text(encoding="utf-8").split(f"function {name} () {{", 1)[1]
    return body.split("\n}\n", 1)[0]


def test_a_new_spec_drops_both_databases_before_anything_starts(tmp_path):
    build = (SCRIPTS / "build.sh").read_text(encoding="utf-8")
    drop = next(line for line in build.splitlines() if line.startswith("drop_storage_volume"))
    assert drop.endswith("|| exit 1")
    assert build.index(drop) < build.index("docker compose -f tests/misc/docker/redis.yml up -d")
    result, _ = _run(tmp_path, "docker", "bw-storage", "bw-data", command=drop)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "bw-storage").exists() and not (tmp_path / "bw-data").exists()


def test_a_full_teardown_leaves_the_database_server_volume_to_compose(tmp_path):
    # cleanup_stack runs the helper while the database container is still up: asking for `bw-data` there would fail the teardown
    result, calls = _run(tmp_path, "docker", "bw-storage", "bw-data")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "bw-data").exists() and not [call for call in calls if "bw-data" in call]


def test_a_full_teardown_drops_it_once_the_scheduler_is_down():
    # A `full_clean` action relies on it: the next action expects an empty database, its own admin account included
    cleanup = _function("utils.sh", "cleanup_stack")
    scheduler_down = cleanup.index("docker compose -f tests/docker/docker-compose.scheduler.yml down -v")
    assert "drop_storage_volume || return 1" in cleanup[scheduler_down:]


def test_a_restart_inside_a_spec_keeps_it():
    # Ban persistence is a feature: nothing that only restarts the stack may drop the database
    assert "drop_storage_volume" not in _function("utils.sh", "restart_stack")
    for name in ("start.sh", "restart.sh", "run.sh", "stop.sh"):
        assert "drop_storage_volume" not in (SCRIPTS / name).read_text(encoding="utf-8"), name
