"""A restore that fails at any step says whether the database is back, and where the dump is.

The MariaDB clients are fake executables on PATH that fail, or kill their caller, at a chosen call.
"""

import logging
import os
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

BACKUP = Path(__file__).resolve().parents[3] / "src/common/core/backup"
sys.path.insert(0, str(BACKUP))
import backup  # noqa: E402

PASSWORD = "s3cret-unit-password"
URI = f"mariadb+pymysql://unit:{PASSWORD}@localhost/unit"

# $1 = state directory. Files `<client>.fail.<n>` and `<client>.kill.<n>` choose what call n does.
CLIENT = """#!/bin/sh
[ "$1" = --version ] && {{ echo "mariadb from 11.4.2-MariaDB"; exit 0; }}
echo x >> "{state}/{name}.calls"
n=$(($(wc -l < "{state}/{name}.calls")))
[ -f "{state}/{name}.kill.$n" ] && {{ kill -9 $PPID; exit 1; }}
{body}
[ -f "{state}/{name}.fail.$n" ] && {{ echo "{name} failed at call $n" >&2; exit 1; }}
exit 0
"""


class Schema:
    """Stands in for `MetaData`; `broken` names the reflections (1-based) that raise."""

    broken: set = set()
    calls = 0

    def __init__(self):
        self.tables = {}

    def reflect(self, **kwargs):
        Schema.calls += 1
        if Schema.calls in Schema.broken:
            raise OSError("server closed the connection unexpectedly")
        self.tables = {"bw_instances": SimpleNamespace(name="bw_instances", columns=[])}


@pytest.fixture
def clients(tmp_path, monkeypatch):
    state, bin_dir = tmp_path / "state", tmp_path / "bin"
    state.mkdir()
    bin_dir.mkdir()
    for name, body in (
        ("mariadb", f'cat > "{state}/mariadb.stdin.$n"'),
        ("mariadb-dump", 'echo "CREATE TABLE bw_instances (id int);"'),
    ):
        script = bin_dir / name
        script.write_text(CLIENT.format(state=state, name=name, body=body))
        script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    Schema.broken, Schema.calls = set(), 0
    monkeypatch.setattr(backup, "MetaData", Schema)
    monkeypatch.setattr(backup, "inspect", lambda engine: SimpleNamespace(get_table_names=lambda: ["bw_instances"], get_view_names=lambda: []))

    def at(action, client, *calls):
        for call in calls:
            (state / f"{client}.{action}.{call}").touch()

    def count(client):
        log = state / f"{client}.calls"
        return len(log.read_text().splitlines()) if log.is_file() else 0

    return SimpleNamespace(at=at, count=count)


def _db():
    return SimpleNamespace(database_uri=URI, checked_changes=Mock(return_value=""), sql_engine=Mock())


def _archive(path, sql):
    with ZipFile(path, "w") as zipped:
        zipped.writestr(path.with_suffix(".sql").name, sql)
    return path


@pytest.fixture
def archives(tmp_path):
    return (
        _archive(tmp_path / "backup-mariadb-2000-01-01_00-00-00.zip", "CREATE TABLE wanted (id int);\n"),
        _archive(tmp_path / "backup-mariadb-2000-01-02_00-00-00.zip", "CREATE TABLE previous (id int);\n"),
    )


def _restore(archives, caplog, rollback=True):
    wanted, previous = archives
    with caplog.at_level(logging.INFO), pytest.raises(BaseException) as failure:
        backup.restore_database(wanted, _db(), rollback_file=previous if rollback else None)
    assert PASSWORD not in caplog.text
    return failure.value


def test_a_replay_that_works_says_the_database_is_back(clients, archives, caplog):
    clients.at("fail", "mariadb", 1)

    _restore(archives, caplog)

    assert f"The database is back as it was before this restore, from {archives[1]}" in caplog.text
    assert "NOT put back" not in caplog.text


@pytest.mark.parametrize("step", ["replay-import", "replay-clear"])
def test_a_replay_that_fails_says_the_database_was_not_put_back(clients, archives, caplog, step):
    clients.at("fail", "mariadb", 1)
    if step == "replay-import":
        clients.at("fail", "mariadb", 2)
    else:
        Schema.broken = {2}

    _restore(archives, caplog)

    message = next(line for line in caplog.messages if "NOT put back" in line)
    assert str(archives[0]) in message and str(archives[1]) in message
    assert "bwcli plugin backup restore" in message


def test_a_failure_without_a_replay_dump_names_the_backup_to_restore(clients, archives, caplog):
    clients.at("fail", "mariadb", 1)

    _restore(archives, caplog, rollback=False)

    message = next(line for line in caplog.messages if "NOT put back" in line)
    assert f"bwcli plugin backup restore {archives[0]}" in message
    assert clients.count("mariadb") == 1


def test_an_interrupted_import_says_the_database_was_not_put_back(clients, archives, caplog, monkeypatch):
    monkeypatch.setattr(backup, "run", Mock(side_effect=KeyboardInterrupt))

    assert isinstance(_restore(archives, caplog), KeyboardInterrupt)

    assert any("NOT put back" in line and str(archives[1]) in line for line in caplog.messages)


def test_a_restore_killed_mid_import_has_already_said_where_the_dump_is(clients, archives):
    """A killed process says nothing more, so the way back is announced before anything is dropped."""
    clients.at("kill", "mariadb", 1)
    child = (
        "import sys; from pathlib import Path; from types import SimpleNamespace; import backup\n"
        "class Schema:\n"
        "    tables = {}\n"
        "    def reflect(self, **kwargs): pass\n"
        "backup.MetaData = Schema\n"
        f"db = SimpleNamespace(database_uri={URI!r}, sql_engine=None)\n"
        "backup.restore_database(Path(sys.argv[1]), db, rollback_file=Path(sys.argv[2]))\n"
    )

    proc = subprocess.run(
        [sys.executable, "-c", child, *map(str, archives)],
        env=os.environ | {"PYTHONPATH": os.pathsep.join(sys.path)},
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert proc.returncode == -signal.SIGKILL, proc.stderr
    assert str(archives[1]) in proc.stderr and "bwcli plugin backup restore" in proc.stderr
    assert PASSWORD not in proc.stderr
