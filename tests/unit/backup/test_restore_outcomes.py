"""bwcli restore preserves the live schema on failure and publishes a successful restore."""

import os
import runpy
import shlex
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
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


def test_failed_import_preserves_live_database(restore, db, db_engine, tmp_path):
    assert db.add_instance("sentinel", 5001, "bwapi", "manual") == ""
    before = db.get_instances()
    tables = set(inspect(db.sql_engine).get_table_names())
    archive = tmp_path / f"backup-{db_engine}-2000-01-01_00-00-00.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr(archive.with_suffix(".sql").name, "DROP TABLE IF EXISTS bw_instances;\nSELECT * FROM missing_table;\n")

    assert restore(archive) == 1

    assert set(inspect(db.sql_engine).get_table_names()) == tables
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


@pytest.fixture
def sqlite_without_stdin_after_cmd(tmp_path, monkeypatch):
    """A `sqlite3` that, like 3.53.x, reads no stdin when -bail and -cmd are both given, and exits 0."""
    real = shutil.which("sqlite3")
    if not real:
        pytest.skip("sqlite3 CLI not installed")
    shim = tmp_path / "bin/sqlite3"
    shim.parent.mkdir()
    shim.write_text(f"""#!/bin/sh
case " $* " in
    *" -bail "*) case " $* " in *" -cmd "*) exit 0 ;; esac ;;
esac
exec {shlex.quote(real)} "$@"
""")
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim.parent}:{os.environ['PATH']}")


def test_sqlite_restore_of_a_full_dump_reads_it_from_stdin(restore, db, db_engine, tmp_path, sqlite_without_stdin_after_cmd):
    if db_engine != "sqlite":
        pytest.skip("SQLite restore path")
    assert db.add_instance("backed-up", 5001, "bwapi", "manual") == ""
    saved = backup.backup_database(datetime.now().astimezone(), db, tmp_path)
    assert isinstance(saved, tuple)
    _, archive = saved
    assert db.delete_instance("backed-up") == ""

    assert restore(archive) == 0

    assert db.get_instance("backed-up")["port"] == 5001


@pytest.mark.parametrize(
    "sql, error",
    [
        ("PRAGMA foreign_keys=OFF;\nBEGIN TRANSACTION;\nCOMMIT;\n", "Refusing to restore an empty SQLite dump"),
        ("CREATE TABLE partial (id INTEGER);\nSELECT * FROM missing_table;\n", "missing_table"),
    ],
    ids=["no-tables", "invalid-sql"],
)
def test_sqlite_restore_rejects_empty_or_invalid_dumps(restore, db, db_engine, tmp_path, sqlite_without_stdin_after_cmd, caplog, sql, error):
    if db_engine != "sqlite":
        pytest.skip("SQLite restore path")
    assert db.add_instance("sentinel", 5001, "bwapi", "manual") == ""
    before = db.get_instances()
    archive = tmp_path / f"backup-{db_engine}-2000-01-01_00-00-00.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr(archive.with_suffix(".sql").name, sql)

    assert restore(archive) == 1

    assert error in caplog.text
    assert db.get_instances() == before
    db.checked_changes.assert_not_called()


def test_sqlite_restore_keeps_nondefault_wal_page_size(tmp_path, sqlite_without_stdin_after_cmd):
    from sqlite3 import connect
    from types import SimpleNamespace
    from contextlib import closing

    path = tmp_path / "live.sqlite3"
    with closing(connect(path)) as reader:
        reader.execute("PRAGMA page_size=8192")
        reader.execute("CREATE TABLE old (value TEXT)")
        assert reader.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        db = SimpleNamespace(database_uri=f"sqlite:///{path}", checked_changes=Mock(return_value=""))
        archive = tmp_path / "backup-sqlite-2000-01-01_00-00-00.zip"
        with ZipFile(archive, "w") as zipped:
            zipped.writestr(archive.with_suffix(".sql").name, "CREATE TABLE restored (value TEXT); INSERT INTO restored VALUES ('backup');")

        backup.restore_database(archive, db)

        assert reader.execute("SELECT value FROM restored").fetchall() == [("backup",)]
        assert reader.execute("PRAGMA page_size").fetchone() == (8192,)
        assert reader.execute("PRAGMA journal_mode").fetchone() == ("wal",)


@pytest.mark.parametrize("engine", ["mysql", "mariadb"])
def test_failed_mysql_client_import_replays_pre_restore_dump(engine, tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    from types import SimpleNamespace

    db = SimpleNamespace(database_uri=f"{engine}+pymysql://unit@localhost/unit", checked_changes=Mock(), sql_engine=Mock())
    source = tmp_path / f"backup-{engine}-2000-01-01_00-00-00.zip"
    safety = tmp_path / f"backup-{engine}-2000-01-02_00-00-00.zip"
    for path, content in ((source, "failed import"), (safety, "previous state")):
        with ZipFile(path, "w") as archive:
            archive.writestr(path.with_suffix(".sql").name, content)
    monkeypatch.setattr(backup, "DB_LOCK_FILE", tmp_path / "lock")
    monkeypatch.setattr(backup, "backup_database", lambda *args, **kwargs: (db, safety))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(backup, "which", lambda _: None)
    monkeypatch.setattr(backup.Base.metadata, "drop_all", Mock())
    monkeypatch.setattr(sys, "argv", ["restore.py", str(source)])
    client = Mock(side_effect=[CompletedProcess([], 1, b"", b"import failed"), CompletedProcess([], 0, b"", b"")])
    monkeypatch.setattr(backup, "run", client)

    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(BACKUP / "bwcli/restore.py"), run_name="__main__")

    assert result.value.code == 1
    assert [call.kwargs["input"] for call in client.call_args_list] == [b"failed import", b"previous state"]
    db.checked_changes.assert_not_called()
