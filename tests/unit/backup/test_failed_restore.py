"""A restore or a downgrade that fails at any step says whether the database is back, and where the dump is.

The MariaDB clients are fake executables on PATH that fail, or kill their caller, at a chosen call.
"""

import logging
import os
import signal
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

BACKUP = Path(__file__).resolve().parents[3] / "src/common/core/backup"
sys.path.insert(0, str(BACKUP))
import backup  # noqa: E402
import downgrade  # noqa: E402

PASSWORD = "s3cret-unit-password"
URI = f"mariadb+pymysql://unit:{PASSWORD}@localhost/unit"
TARGET = "1.6.14"
HEAD = "a94dab85c4e3"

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


@pytest.fixture
def downgrading(clients, tmp_path, monkeypatch, caplog):
    """`execute_downgrade` with its gates open, running the real dump and restore against the fake clients."""
    caplog.set_level(logging.INFO)
    state = {"stamp": HEAD, "version": "1.7.0~alpha", "log_before_migration": ""}
    backups = tmp_path / "backups"
    backups.mkdir()
    monkeypatch.setattr(downgrade, "hold_status", lambda client: {"target": TARGET})
    monkeypatch.setattr(downgrade, "open_read_only", lambda **kwargs: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(
        downgrade,
        "preflight",
        lambda target, **kwargs: {
            "verdict": downgrade.IN_PLACE,
            "installed": "1.7.0~alpha",
            "engine": "mariadb",
            "manifest_row": {"mode": "in_place_tested", "alembic": {"to_revision": "a526ccfe44b4"}},
        },
    )
    monkeypatch.setattr(downgrade, "table_counts", lambda db, tables: {})
    monkeypatch.setattr(downgrade, "read_alembic_revision", lambda db: state["stamp"])
    monkeypatch.setattr(downgrade, "read_metadata_version", lambda db: state["version"])
    monkeypatch.setattr(downgrade, "mkdtemp", lambda prefix: tempfile.mkdtemp(prefix=prefix, dir=tmp_path))

    def alembic(engine, uri, revision, **kwargs):
        state["log_before_migration"] = caplog.text
        state["version"] = TARGET  # the first statement of the migration, committed before the DDL that fails
        return 1, "boom"

    monkeypatch.setattr(downgrade, "run_alembic_downgrade", alembic)

    def run():
        return downgrade.execute_downgrade(TARGET, confirmed=True, client=object(), db=_db(), backup_dir=backups, now=datetime.now().astimezone())

    return SimpleNamespace(run=run, state=state)


def test_a_first_dump_that_fails_mutates_nothing(clients, downgrading, caplog):
    clients.at("fail", "mariadb-dump", 1)

    result = downgrading.run()

    assert result["end_state"] == downgrade.REFUSED
    assert clients.count("mariadb") == 0
    assert downgrading.state["version"] == "1.7.0~alpha"


def test_the_way_back_and_the_second_dump_are_announced_before_the_migration(downgrading, caplog):
    result = downgrading.run()

    before = downgrading.state["log_before_migration"]
    assert f"bwcli plugin backup restore {result['safety_backup']}" in before
    assert "as much free space again" in before


@pytest.mark.parametrize("fail", [(1,), (1, 2)], ids=["import", "import-and-replay"])
def test_a_fallback_whose_import_fails_is_a_manual_recovery(clients, downgrading, caplog, fail):
    clients.at("fail", "mariadb", *fail)

    result = downgrading.run()

    assert result["end_state"] == downgrade.MANUAL
    detail = result["steps"][-1]["detail"]
    assert f"bwcli plugin backup restore {result['safety_backup']}" in detail
    assert ("back as it was before this restore" in caplog.text) == (fail == (1,))
    assert ("NOT put back" in caplog.text) == (fail == (1, 2))
    assert PASSWORD not in caplog.text and PASSWORD not in str(result)


def test_a_replay_dump_that_fails_leaves_no_partial_copy_and_still_restores(clients, downgrading, caplog, tmp_path):
    clients.at("fail", "mariadb-dump", 2)

    downgrading.run()

    assert clients.count("mariadb") == 1, "the safety backup is restored without a replay dump"
    assert not list(tmp_path.glob("bunkerweb-downgrade-rollback-*"))
