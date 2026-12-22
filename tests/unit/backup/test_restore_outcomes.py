"""A restore that fails leaves the live database as it was; one that succeeds replaces all of it."""

import os
import runpy
import shlex
import shutil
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
from sqlalchemy import create_engine, inspect, text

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


@pytest.mark.parametrize("sql", ["", "-- nothing to restore\n", "# nothing\n/* nor this\n   either */\n;\n"], ids=["empty", "line-comment", "comments-only"])
def test_dump_without_a_statement_is_refused_and_keeps_live_database(restore, db, db_engine, tmp_path, sql):
    """Every engine: the clearing statements must never run alone against an SQL member with nothing to import."""
    assert db.add_instance("sentinel", 5001, "bwapi", "manual") == ""
    before = db.get_instances()
    tables = set(inspect(db.sql_engine).get_table_names())
    archive = _archive(tmp_path, db_engine, sql)

    assert restore(archive) == 1

    assert set(inspect(db.sql_engine).get_table_names()) == tables
    assert db.get_instances() == before
    db.checked_changes.assert_not_called()


BIG = 3 << 20  # past the 1 MiB the first version of the check read
ENGINES = ("sqlite", "postgresql", "mariadb", "mysql")
MYSQLS = ("mariadb", "mysql")

# (id, sql, engines that must accept it as holding a statement). Every other engine must refuse it.
STATEMENT_CASES = [
    ("plain", "-- header\nSELECT 1;\n", ENGINES),
    # An executable comment never counts: a server skips one gated above its version and runs nothing.
    ("mysql-executable", "/*!40101 SET @x=1 */;\n", ()),
    ("mysql-executable-version-gated", "/*!50700 SET @x=1 */;\n", ()),
    ("mysql-executable-never-reached", "/*!99999 SET @x=1 */;\n", ()),
    ("mysql-executable-no-version", "/*! SET @x=1 */;\n", ()),
    ("mariadb-executable", "/*M!100100 SET @x=1 */;\n", ()),
    ("mariadb-executable-version-gated", "/*M!999999 SET @x=1 */;\n", ()),
    ("mysql-executable-then-statement", "/*!50700 SET @x=1 */;\nSELECT 1;\n", ENGINES),
    ("mysql-executable-no-version-then-statement", "/*! SET @x=1 */;\nSELECT 1;\n", ENGINES),
    ("mariadb-executable-then-statement", "/*M!100100 SET @x=1 */;\nSELECT 1;\n", ENGINES),
    ("dump-header-then-create-table", "/*M!999999\\- enable the sandbox mode */\n/*!40101 SET NAMES utf8mb4 */;\nCREATE TABLE t (a int);\n", ENGINES),
    ("empty-executable", "/*!40101 */;\n/*!*/\n", ()),
    ("metadata-is-a-comment", "/*Metadata*/\n", ()),
    ("m-bang-lookalike", "/*Mx!1 SET @x=1 */\n", ()),
    ("hash-comment", "# nothing\n", ("sqlite", "postgresql")),
    ("hash-then-statement", "# nothing\nSELECT 1;\n", ENGINES),
    ("dash-needs-space-on-mysql", "--SELECT 1;\n", MYSQLS),
    ("dash-space-comment", "-- SELECT 1;\n", ()),
    ("dash-tab-comment", "--\tSELECT 1;\n", ()),
    ("nested-block-comment", "/* a /* b */ SELECT 1; */\n", ("sqlite", "mariadb", "mysql")),
    ("closed-nested-block-comment", "/* a /* b */ c */\n", ("sqlite", "mariadb", "mysql")),
    ("block-comment-then-statement", "/* a */ SELECT 1;\n", ENGINES),
    ("huge-block-comment", "/*" + "a" * BIG + "*/\n", ()),
    ("huge-unfinished-block-comment", "/*" + "a" * BIG + "\n", ()),
    ("huge-executable-comment", "/*!40101 " + " " * BIG + "*/\n", ()),
    ("huge-line-comments-then-statement", "-- " + "a" * BIG + "\nSELECT 1;\n", ENGINES),
    ("many-line-comments-then-statement", "-- a\n" * (BIG // 5) + "SELECT 1;\n", ENGINES),
    ("huge-block-comment-then-statement", "/*" + "a" * BIG + "*/SELECT 1;\n", ENGINES),
]


@pytest.mark.parametrize("chunk", [None, 1, 2, 3, 5])
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("case", STATEMENT_CASES, ids=[c[0] for c in STATEMENT_CASES])
def test_sql_member_is_judged_by_the_comment_syntax_of_its_engine(tmp_path, monkeypatch, case, engine, chunk):
    """Only text the engine executes counts, whatever the comment length and wherever the chunks end."""
    _, sql, engines = case
    if chunk:
        if len(sql) > 4096:
            pytest.skip("a one-byte chunk over megabytes only repeats the small cases")
        monkeypatch.setattr(backup, "SQL_CHUNK", chunk, raising=False)

    refusal = backup.check_backup_engine(_archive(tmp_path, engine, sql), engine)

    assert (refusal == "") == (engine in engines), refusal


@pytest.mark.parametrize("sql_for", ["comment", "block-comment-over-1-mib", "version-gated-executable-comment", "mariadb-executable-comment"])
def test_comment_only_dump_is_refused_and_keeps_live_tables(restore, db, db_engine, tmp_path, sql_for):
    """A comment the engine does not execute, or one longer than the old 1 MiB read, restores nothing: tables stay."""
    sql = "/*Metadata*/\n"
    if sql_for == "block-comment-over-1-mib":
        sql = "/*" + "a" * BIG + "*/\n"
    elif sql_for == "version-gated-executable-comment":
        sql = "/*!50700 SET @x=1 */;\n"
    elif sql_for == "mariadb-executable-comment":
        sql = "/*M!100100 SET @x=1 */;\n"
    assert db.add_instance("sentinel", 5001, "bwapi", "manual") == ""
    before = db.get_instances()
    tables = set(inspect(db.sql_engine).get_table_names())
    archive = _archive(tmp_path, db_engine, sql)

    assert restore(archive) == 1

    assert set(inspect(db.sql_engine).get_table_names()) == tables
    assert db.get_instances() == before
    db.checked_changes.assert_not_called()


@pytest.mark.parametrize("database", ["postgresql", "mariadb"])
def test_restore_that_leaves_the_database_empty_is_not_a_success(database, tmp_path, monkeypatch):
    """The import ran, `checked_changes` could not read the emptied database: that is a failure, not a warning."""
    engine = create_engine("sqlite://")
    monkeypatch.setattr(backup, "run", Mock(return_value=CompletedProcess([], 0, b"", b"")))
    monkeypatch.setattr(backup, "mysql_client_command", lambda _: ("mariadb", True))
    monkeypatch.setattr(backup, "mysql_client_info", lambda *_: (True, False))
    monkeypatch.setattr(backup, "MetaData", FakeSchema)
    db = SimpleNamespace(database_uri=f"{database}://unit:pw@localhost/unit", checked_changes=Mock(return_value="no such table"), sql_engine=engine)

    with pytest.raises(SystemExit) as result:
        backup.restore_database(_archive(tmp_path, database, "SELECT 1;\n"), db)

    assert result.value.code == 1
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE bw_instances (id INTEGER)")
    # With tables present a `checked_changes` error stays a warning: the restore did work.
    assert backup.restore_database(_archive(tmp_path, database, "SELECT 1;\n"), db) is db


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


def test_sqlite_restore_keeps_nondefault_wal_page_size(tmp_path, sqlite_without_stdin_after_cmd):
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
        assert reader.execute("PRAGMA journal_mode").fetchone() == ("wal",)


def test_recovery_survives_a_child_table_whose_parent_was_never_created(restore, db, db_engine, tmp_path):
    """A MariaDB/MySQL import can die after the child table exists and before its parent does."""
    if db_engine == "postgresql":
        pytest.skip("PostgreSQL refuses a foreign key to a missing table, and its restore is one transaction anyway")
    assert db.add_instance("sentinel", 5001, "bwapi", "manual") == ""
    before = db.get_instances()
    # The restore client's own session runs with foreign key checks off; SQLite never checks them here.
    child = "CREATE TABLE half_child (id INT PRIMARY KEY, parent_id INT, CONSTRAINT half_fk FOREIGN KEY (parent_id) REFERENCES half_parent (id));\n"
    archive = _archive(tmp_path, db_engine, child + "SELECT * FROM missing_table;\n")
    try:
        if db_engine == "sqlite":
            # SQLite imports into a private file and never touches the live one: prove the helper directly.
            with db.sql_engine.begin() as conn:
                conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
                conn.exec_driver_sql(child)
            assert "`half_child`" in backup.clearing_statements(db, "sqlite").decode()
            return

        assert restore(archive) == 1

        tables = set(inspect(db.sql_engine).get_table_names())
        assert "half_child" not in tables
        assert db.get_instances() == before
    finally:
        with db.sql_engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS half_child"))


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
