"""A restore that fails leaves the live database as it was; one that succeeds replaces all of it."""

import runpy
import sys
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from sqlite3 import connect
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from sqlalchemy import inspect

BACKUP = Path(__file__).resolve().parents[3] / "src/common/core/backup"
sys.path.insert(0, str(BACKUP))
import backup  # noqa: E402


@pytest.fixture
def restore(db, tmp_path, monkeypatch):
    db.initialize_db("1.7.0", "Docker")
    monkeypatch.setattr(backup, "Database", lambda *_: db)
    monkeypatch.setattr(backup, "DB_LOCK_FILE", tmp_path / "lock")
    monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path / "archives")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    # Older versions extract the SQL to /var/tmp/bunkerweb.
    monkeypatch.setattr(backup, "sep", str(tmp_path))
    (tmp_path / "var/tmp/bunkerweb").mkdir(parents=True)
    monkeypatch.setattr(db, "checked_changes", Mock(wraps=db.checked_changes))

    def run(archive):
        monkeypatch.setattr(sys, "argv", ["restore.py", str(archive)])
        with pytest.raises(SystemExit) as result:
            runpy.run_path(str(BACKUP / "bwcli/restore.py"), run_name="__main__")
        return result.value.code

    return run


def _archive(tmp_path, engine, sql):
    archive = tmp_path / f"backup-{engine}-2000-01-01_00-00-00.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr(archive.with_suffix(".sql").name, sql)
    return archive


def test_failed_import_preserves_live_database(restore, db, db_engine, tmp_path):
    assert db.add_instance("sentinel", 5001, "bwapi", "manual") == ""
    before = db.get_instances()
    tables = set(inspect(db.sql_engine).get_table_names())
    archive = _archive(tmp_path, db_engine, "DROP TABLE IF EXISTS bw_instances;\nSELECT * FROM missing_table;\n")

    assert restore(archive) == 1

    assert set(inspect(db.sql_engine).get_table_names()) == tables
    assert db.get_instances() == before
    db.checked_changes.assert_not_called()


def test_empty_sqlite_dump_is_refused_and_keeps_live_database(restore, db, db_engine, tmp_path):
    if db_engine != "sqlite":
        pytest.skip("an empty dump is a SQLite-only case: the other engines' clients fail on their own")
    assert db.add_instance("sentinel", 5001, "bwapi", "manual") == ""
    before = db.get_instances()
    archive = _archive(tmp_path, db_engine, "-- nothing to restore\n")

    assert restore(archive) == 1

    assert db.get_instances() == before
    db.checked_changes.assert_not_called()


def test_restore_replaces_alembic_version_and_marks_changes(restore, db, tmp_path):
    with db.sql_engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO alembic_version VALUES ('backed-up')")
    assert db.add_instance("backed-up", 5001, "bwapi", "manual") == ""
    _, archive = backup.backup_database(datetime.now().astimezone(), db, tmp_path)
    assert db.delete_instance("backed-up") == ""
    with db.sql_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE alembic_version SET version_num = 'live'")

    assert restore(archive) == 0

    with db.sql_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").all() == [("backed-up",)]
    assert db.get_instance("backed-up")["port"] == 5001
    db.checked_changes.assert_called_once_with(plugins_changes="all", value=True)


def test_restore_removes_objects_the_backup_does_not_have(restore, db, db_engine, tmp_path):
    """A table no model declares (a plugin extension's, a renamed one) must not outlive the restore."""
    _, archive = backup.backup_database(datetime.now().astimezone(), db, tmp_path)
    with db.sql_engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE plugin_leftover (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO plugin_leftover VALUES (1)")

    assert restore(archive) == 0

    assert "plugin_leftover" not in inspect(db.sql_engine).get_table_names()


def test_sqlite_restore_keeps_nondefault_wal_page_size(tmp_path):
    path = tmp_path / "live.sqlite3"
    with closing(connect(path)) as reader:
        reader.execute("PRAGMA page_size=8192")
        reader.execute("CREATE TABLE old (value TEXT)")
        assert reader.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        db = SimpleNamespace(database_uri=f"sqlite:///{path}", checked_changes=Mock(return_value=""))
        archive = _archive(tmp_path, "sqlite", "CREATE TABLE restored (value TEXT); INSERT INTO restored VALUES ('backup');")

        backup.restore_database(archive, db)

        assert reader.execute("SELECT value FROM restored").fetchall() == [("backup",)]
        assert reader.execute("PRAGMA page_size").fetchone() == (8192,)


class FakeSchema:
    """Stands in for `MetaData`: reflects a fixed set of live tables and records any Python-side drop."""

    dropped = []

    def __init__(self):
        self.tables = {}

    def reflect(self, **kwargs):
        self.tables = {name: SimpleNamespace(name=name, columns=[]) for name in ("bw_instances", "plugin_leftover")}

    def drop_all(self, **kwargs):
        FakeSchema.dropped.append(kwargs)


@pytest.fixture
def clients(tmp_path, monkeypatch):
    FakeSchema.dropped = []
    monkeypatch.setattr(backup, "DB_LOCK_FILE", tmp_path / "lock")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(backup, "which", lambda _: None)
    monkeypatch.setattr(backup, "MetaData", FakeSchema)
    monkeypatch.setattr(backup.Base.metadata, "drop_all", Mock(side_effect=AssertionError("dropped before the import")))


@pytest.mark.usefixtures("clients")
@pytest.mark.parametrize("engine", ["mysql", "mariadb"])
def test_failed_mysql_client_import_replays_pre_restore_dump(engine, tmp_path, monkeypatch):
    db = SimpleNamespace(database_uri=f"{engine}+pymysql://unit@localhost/unit", checked_changes=Mock(), sql_engine=Mock())
    source = _archive(tmp_path, engine, "failed import")
    safety = tmp_path / f"backup-{engine}-2000-01-02_00-00-00.zip"
    with ZipFile(safety, "w") as archive:
        archive.writestr(safety.with_suffix(".sql").name, "previous state")
    monkeypatch.setattr(backup, "backup_database", lambda *args, **kwargs: (db, safety))
    monkeypatch.setattr(backup, "acquire_db_lock", lambda: 7)
    monkeypatch.setattr(backup, "release_db_lock", lambda handle: None)
    monkeypatch.setattr(backup, "sorted_backups", lambda *args, **kwargs: [])
    monkeypatch.setattr(sys, "argv", ["restore.py", str(source)])
    client = Mock(side_effect=[CompletedProcess([], 1, b"", b"import failed"), CompletedProcess([], 0, b"", b"")])
    monkeypatch.setattr(backup, "run", client)

    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(BACKUP / "bwcli/restore.py"), run_name="__main__")

    assert result.value.code == 1
    inputs = [call.kwargs["input"] for call in client.call_args_list]
    assert [data.endswith(tail) for data, tail in zip(inputs, (b"failed import", b"previous state"))] == [True, True]
    # Each run starts by dropping what the database holds, with foreign keys off, inside the client's own input.
    assert all(data.startswith(b"SET FOREIGN_KEY_CHECKS=0;\nDROP TABLE IF EXISTS `bw_instances`, `plugin_leftover`;\n") for data in inputs)
    assert FakeSchema.dropped == []
    db.checked_changes.assert_not_called()


@pytest.mark.usefixtures("clients")
def test_mysql_failure_without_a_pre_restore_dump_still_reports_the_failure(tmp_path, monkeypatch):
    db = SimpleNamespace(database_uri="mariadb+pymysql://unit@localhost/unit", checked_changes=Mock(), sql_engine=Mock())
    monkeypatch.setattr(backup, "run", Mock(return_value=CompletedProcess([], 1, b"", b"import failed")))

    with pytest.raises(SystemExit) as result:
        backup.restore_database(_archive(tmp_path, "mariadb", "failed import"), db)

    assert result.value.code == 1
    assert backup.run.call_count == 1


@pytest.mark.usefixtures("clients")
def test_postgresql_drops_run_inside_the_single_restore_transaction(tmp_path, monkeypatch):
    db = SimpleNamespace(database_uri="postgresql+psycopg://unit:pw@localhost/unit", checked_changes=Mock(return_value=""), sql_engine=Mock())
    monkeypatch.setattr(backup, "run", Mock(return_value=CompletedProcess([], 0, b"", b"")))

    backup.restore_database(_archive(tmp_path, "postgresql", "CREATE TABLE bw_instances (id int);\n"), db)

    (call,) = backup.run.call_args_list
    assert "--single-transaction" in call.args[0] and "ON_ERROR_STOP=1" in call.args[0]
    statement = b'DROP TABLE IF EXISTS "bw_instances", "plugin_leftover";\n'
    data = call.kwargs["input"]
    # After the preamble and before the dump: all in one psql input, so one failure rolls all back.
    assert data.index(b"SET search_path") < data.index(statement) < data.index(b"CREATE TABLE bw_instances")
    assert FakeSchema.dropped == []
