"""``tolerate_old_schema`` tolerates a missing table or column and nothing else, and keeps the transaction usable.

It used to swallow every ``ProgrammingError`` / ``OperationalError`` that was not a refused lock, so a syntax error, a
permission error or a lost connection at a flag write was reported as success, and on PostgreSQL the swallowed error left the
transaction aborted. The real statements below fail the same way on every engine (``SELECT`` of a column or a table the
schema does not have); the savepoint proof records the statements the engine saw. On a real server the aborted-transaction
half only shows on PostgreSQL::

    .venv-unit/bin/pytest tests/unit/db/test_tolerate_old_schema.py --db-engines=sqlite,postgresql,mariadb -p no:cacheprovider
"""

from datetime import datetime
from pathlib import Path

import pytest
from db_methods.common import lock_refused, old_schema_error, tolerate_old_schema  # type: ignore
from fixtures.seed import seed_minimal, session
from model import Instances  # type: ignore
from sqlalchemy import event, select, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from test_lock_refusal_boundary import CODES, _Driver
from test_suppressed_lock_refusal import METADATA, _inject, _initialized


def _row(hostname: str) -> Instances:
    now = datetime.now().astimezone()
    return Instances(hostname=hostname, name=hostname, port=5000, server_name="bwapi", method="manual", creation_date=now, last_seen=now)


MISSING_COLUMN = "SELECT no_such_column FROM bw_metadata"
MISSING_TABLE = "SELECT 1 FROM bw_no_such_table"


def _wrap(orig, cls=ProgrammingError):
    return cls("SELECT 1", {}, orig)


@pytest.mark.parametrize(
    "error",
    [
        _wrap(_Driver(1146, "Table 'bw.bw_x' doesn't exist")),
        _wrap(_Driver(1054, "Unknown column 'x' in 'field list'"), OperationalError),
        _wrap(_Driver('relation "bw_x" does not exist', sqlstate="42P01")),
        _wrap(_Driver('column "x" does not exist', sqlstate="42703")),
        _wrap(_Driver("no such table: bw_x", sqlite_errorcode=1), OperationalError),
        _wrap(_Driver("no such column: x", sqlite_errorcode=1), OperationalError),
    ],
    ids=["mariadb-1146", "mariadb-1054", "pg-42P01", "pg-42703", "sqlite-table", "sqlite-column"],
)
def test_a_missing_table_or_column_is_an_old_schema_error(error):
    assert old_schema_error(error)
    assert not lock_refused(error)


@pytest.mark.parametrize(
    "error",
    [
        _wrap(_Driver(1064, "You have an error in your SQL syntax")),
        _wrap(_Driver(1142, "SELECT command denied to user"), ProgrammingError),
        _wrap(_Driver(2013, "Lost connection to MySQL server during query"), OperationalError),
        _wrap(_Driver("syntax error at or near", sqlstate="42601")),
        _wrap(_Driver("permission denied for table bw_metadata", sqlstate="42501")),
        _wrap(_Driver("the connection is closed", sqlstate="08003"), OperationalError),
        _wrap(_Driver("unable to open database file", sqlite_errorcode=14), OperationalError),
        _wrap(_Driver("attempt to write a readonly database", sqlite_errorcode=8), OperationalError),
        _wrap(_Driver("database is locked", sqlite_errorcode=5), OperationalError),
        _wrap(_Driver("deadlock detected", sqlstate="40P01")),
        _wrap(_Driver(1205, "Lock wait timeout exceeded"), OperationalError),
        RuntimeError("no such table: bw_x"),
    ],
)
def test_nothing_else_is_an_old_schema_error(error):
    assert not old_schema_error(error)


@pytest.mark.parametrize("statement", [MISSING_COLUMN, MISSING_TABLE], ids=["column", "table"])
def test_the_real_engine_error_for_a_missing_column_or_table_is_classified(db, statement):
    with db._db_session() as s:
        with pytest.raises((ProgrammingError, OperationalError)) as caught:
            s.execute(text(statement))
        assert old_schema_error(caught.value), f"{db.sql_engine.dialect.name}: {caught.value.orig!r}"


@pytest.mark.parametrize("statement", [MISSING_COLUMN, MISSING_TABLE], ids=["column", "table"])
def test_the_session_commits_its_earlier_writes_after_a_tolerated_old_schema_error(db, monkeypatch, statement):
    _initialized(db, monkeypatch)
    statements = []
    event.listen(db.sql_engine, "before_cursor_execute", lambda _c, _cur, stmt, *_: statements.append(" ".join(stmt.split())))
    savepoints = []
    for name in ("savepoint", "rollback_savepoint", "release_savepoint"):
        event.listen(db.sql_engine, name, lambda *_a, _name=name, **_k: savepoints.append(_name))

    with db._db_session() as s:
        s.add(_row("bw-sp"))
        with tolerate_old_schema(s):
            s.execute(text(statement))
        # The transaction survived on every engine: this is the statement PostgreSQL refuses after an aborted one.
        assert s.scalar(select(1)) == 1
        s.commit()

    assert savepoints == ["savepoint", "rollback_savepoint"]
    # The pending write went out before the savepoint opened, so the savepoint held the optional statement only.
    insert = next(i for i, stmt in enumerate(statements) if stmt.startswith("INSERT INTO bw_instances"))
    optional = next(i for i, stmt in enumerate(statements) if stmt == statement)
    assert insert < optional
    with session(db) as s:
        assert s.get(Instances, "bw-sp") is not None


def test_a_clean_block_releases_its_savepoint_and_keeps_the_statement(db, monkeypatch):
    _initialized(db, monkeypatch)
    with db._db_session() as s:
        with tolerate_old_schema(s):
            assert s.scalar(select(1)) == 1
        s.commit()


def test_a_non_schema_error_is_reraised_with_a_session(db):
    with db._db_session() as s:
        with pytest.raises((ProgrammingError, OperationalError)):
            with tolerate_old_schema(s):
                s.execute(text("SELEC 1"))


def test_a_non_schema_error_is_reraised_without_a_session(db):
    with db._db_session() as s:
        with pytest.raises((ProgrammingError, OperationalError)):
            with tolerate_old_schema():
                s.execute(text("SELEC 1"))


def test_a_failing_business_write_before_the_block_is_not_tolerated(db, monkeypatch):
    """The flush runs outside the tolerance: an error in a pending write says nothing about the schema."""
    _initialized(db, monkeypatch)
    with db._db_session() as s:
        s.add(_row("dup"))
        s.add(_row("dup"))
        with pytest.raises(Exception) as caught:
            with tolerate_old_schema(s):
                pytest.fail("the block must not run: the pending write is refused first")
        assert not old_schema_error(caught.value)


@pytest.mark.parametrize("code", ["mariadb-1064", "postgresql-42601", "mariadb-2013"])
def test_a_writer_does_not_report_success_on_a_non_schema_error_at_its_flag_write(db, monkeypatch, request, code):
    errors = {
        "mariadb-1064": lambda: _Driver(1064, "You have an error in your SQL syntax"),
        "postgresql-42601": lambda: _Driver("syntax error at or near", sqlstate="42601"),
        "mariadb-2013": lambda: _Driver(2013, "Lost connection to MySQL server during query"),
    }
    _initialized(db, monkeypatch)
    fired = _inject(db, request, METADATA, errors[code])

    with pytest.raises(OperationalError):
        db.add_instance("bw-9", 5000, "bwapi", "manual", changed=True)

    assert fired
    with session(db) as s:
        assert s.get(Instances, "bw-9") is None
    assert code not in CODES


# --- _db_session: a refused lock is not a lost connection --------------------------------------------------------------


@pytest.fixture
def replica(db, tmp_path):
    """The database with a read-only URI configured, as two SQLite files."""
    if db.sql_engine.dialect.name != "sqlite":
        pytest.skip("two SQLite files stand for the primary and the replica")
    db.database_uri_readonly = f"sqlite:///{tmp_path / 'replica.db'}"
    return db


def _lock_error():
    return OperationalError("UPDATE bw_metadata", {}, CODES["sqlite-busy"]())


def test_a_refused_lock_does_not_make_the_session_fall_back_to_the_replica(replica):
    primary = replica.sql_engine.url

    with pytest.raises(OperationalError) as refusal:
        with replica._db_session():
            raise _lock_error()

    assert lock_refused(refusal.value)
    assert replica.readonly is False
    assert replica.sql_engine.url == primary
    seed_minimal(replica)  # the next write succeeds on the primary


def test_a_lost_connection_still_falls_back_to_the_replica(replica):
    replica.logger.warning = lambda *a, **k: None
    lost = OperationalError("SELECT 1", {}, _Driver("unable to open database file", sqlite_errorcode=14))

    with pytest.raises(OperationalError):
        with replica._db_session():
            raise lost

    assert replica.readonly is True
    assert str(replica.sql_engine.url).endswith("replica.db")


def test_no_call_site_leaves_out_its_session():
    """Without the session there is no savepoint, and on PostgreSQL an old-schema error aborts the transaction."""
    methods = Path(__file__).resolve().parents[3] / "src" / "common" / "db" / "db_methods"
    bare = [
        f"{path.name}:{n}"
        for path in methods.glob("*.py")
        if path.name != "common.py"
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if "tolerate_old_schema()" in line
    ]
    assert bare == []
