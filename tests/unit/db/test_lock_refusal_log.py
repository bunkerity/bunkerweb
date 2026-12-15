"""A refusal answers the caller with one fixed sentence; the log is the only place that says what the engine refused.

``lock_refusal_boundary`` and the two refusals that never reach it (the MariaDB named lock, the PostgreSQL/SQLite writer
slot) log the original error once, at warning level: the writer and the engine code. Never the driver message (PostgreSQL's
error context carries bound values), anything read out of the SQL text (a quoted value or a comment can look like a table) or the parameters.
The driver errors are injected as in ``test_lock_refusal_boundary.py``.
"""

import hashlib
import logging
import re

import pytest
from db_methods.common import LockRefused, lock_refusal_boundary, log_lock_refusal  # type: ignore
from db_methods.locations import _LOCATION_LOCK_ERROR  # type: ignore
from sqlalchemy.exc import OperationalError
from test_lock_refusal_boundary import CODES, SLOT, WRITE, WRITERS, _Driver, _raise_at, _world  # noqa: F401
from test_lock_refusal_boundary import render_for_update_on_sqlite  # noqa: F401


@pytest.fixture
def records(db, monkeypatch):
    """The warning records the database logger receives, on a private logger no other test has configured.

    The shared ``bw-unit-test`` logger is silenced or filtered by whichever earlier test ran ``logging.config.fileConfig`` or
    ``logging.disable``; the random test order made that a flaky failure.
    """
    captured = []

    class Capture(logging.Handler):
        def emit(self, record):
            captured.append(record)

    private = logging.Logger("bw-refusal-capture", logging.WARNING)
    private.addHandler(Capture(level=logging.WARNING))
    monkeypatch.setattr(logging.root.manager, "disable", 0)
    monkeypatch.setattr(db, "logger", private)
    return captured


@pytest.mark.parametrize(
    "name, method, code, expected",
    [
        ("attach_redirect", "attach_redirect", "mariadb-1020", "1020"),
        ("create_redirect", "create_redirect", "mysql-1205", "1205"),
        ("attach_certificate", "attach_certificate", "postgresql-40P01", "40P01"),
        ("delete_services", "delete_services", "mysql-1213", "1213"),
    ],
)
def test_a_converted_refusal_is_logged_once_with_its_code_and_its_writer(db, monkeypatch, request, records, name, method, code, expected):
    writer = WRITERS[name]
    _world(db, monkeypatch)
    call = writer.build(db)

    fired = _raise_at(db, request, writer.pattern, code)
    assert call() == writer.family if writer.tuple_at < 0 else call()[writer.tuple_at] == writer.family

    assert fired
    assert len(records) == 1, [record.getMessage() for record in records]
    message = records[0].getMessage()
    assert records[0].levelno == logging.WARNING
    assert f"Lock refused for {method} " in message
    assert f"({writer.family})" in message
    assert message.endswith(f"code={expected}")
    assert "statement" not in message and "bw_" not in message  # the statement is not in the line at all
    assert str(CODES[code]().args[-1]) not in message  # the driver message is not logged


def test_the_log_never_carries_a_parameter_value(db, monkeypatch, request, records):
    writer = WRITERS["create_redirect"]
    _world(db, monkeypatch)
    call = writer.build(db)

    _raise_at(db, request, WRITE, "mariadb-1020")
    call()

    assert records
    assert "https://x.example.com" not in records[0].getMessage()


def test_the_boundary_logs_through_the_logger_it_is_given(caplog):
    logger = logging.getLogger("bw-unit-refusal")
    error = OperationalError("UPDATE bw_services SET x = %s", ("secret",), _Driver(1213, "Deadlock found"))

    class Session:
        def rollback(self):
            pass

    with caplog.at_level(logging.WARNING, logger="bw-unit-refusal"):
        with pytest.raises(LockRefused):
            with lock_refusal_boundary(Session(), "Could not lock.", logger):
                raise error

    assert [record.getMessage() for record in caplog.records] == [
        "Lock refused for test_the_boundary_logs_through_the_logger_it_is_given (Could not lock.) code=1213"
    ]


def test_the_log_carries_neither_a_driver_value_nor_a_sql_literal(caplog):
    """PostgreSQL's error context (``CONTEXT: ... parameters $1 = 'hunter2'``) lands in psycopg's exception text; literals sit in the SQL."""
    logger = logging.getLogger("bw-unit-refusal-secret")
    driver = _Driver("deadlock detected\nDETAIL: Process 12 waits for ShareLock\nCONTEXT: while updating tuple, parameters $1 = 'hunter2'", sqlstate="40P01")
    error = OperationalError("UPDATE bw_instances SET enroll_token_hash = 'sha512-literal' WHERE hostname = 'secret-host.example.com'", ("hunter2",), driver)

    class Session:
        def rollback(self):
            pass

    with caplog.at_level(logging.WARNING, logger="bw-unit-refusal-secret"):
        with pytest.raises(LockRefused):
            with lock_refusal_boundary(Session(), "Could not lock.", logger):
                raise error

    (message,) = [record.getMessage() for record in caplog.records]
    assert message == "Lock refused for test_the_log_carries_neither_a_driver_value_nor_a_sql_literal (Could not lock.) code=40P01"
    for value in ("hunter2", "sha512-literal", "secret-host", "ShareLock", "deadlock detected"):
        assert value not in message


def test_a_named_lock_that_was_not_granted_is_logged(db, monkeypatch, records):
    """MariaDB's ``GET_LOCK`` answers 0 after its 5 s wait: no exception, so the boundary never sees it."""
    if db.sql_engine.dialect.name not in ("mysql", "mariadb"):
        pytest.skip("the named lock is MariaDB's")
    _world(db, monkeypatch)
    # attach_redirect claims a location, so it takes the named lock; create_redirect does not and ignores a held one.
    attach = WRITERS["attach_redirect"].build(db)
    holder = db.sql_engine.connect()
    try:
        holder.exec_driver_sql("SELECT GET_LOCK(%s, 0)", ("bunkerweb:locations:" + hashlib.md5(db.sql_engine.url.database.lower().encode()).hexdigest(),))
        assert attach() == _LOCATION_LOCK_ERROR
    finally:
        holder.close()
    assert len(records) == 1
    assert re.search(r"Lock refused for attach_redirect .*GET_LOCK returned 0 after waiting 5s", records[0].getMessage())


def test_the_writer_slot_refusal_is_logged(db, monkeypatch, request, records):
    """SQLite's ``BEGIN IMMEDIATE`` is refused before the boundary opens."""
    if db.sql_engine.dialect.name != "sqlite":
        pytest.skip("the writer slot is SQLite's")
    writer = WRITERS["save_config"]
    _world(db, monkeypatch)
    call = writer.build(db)

    fired = _raise_at(db, request, SLOT, "sqlite-busy")
    assert call() == _LOCATION_LOCK_ERROR

    assert fired
    assert len(records) == 1
    assert re.search(r"Lock refused for save_config .*code=sqlite:5$", records[0].getMessage())


def test_a_refusal_without_a_logger_still_reaches_a_log(caplog):
    with caplog.at_level(logging.WARNING, logger="BunkerWeb"):
        log_lock_refusal(None, "Could not lock.", detail="no answer", writer="somewhere")
    assert [record.getMessage() for record in caplog.records] == ["Lock refused for somewhere (Could not lock.): no answer"]


def test_a_table_like_word_in_a_quoted_value_or_a_comment_never_reaches_the_log(caplog):
    """The statement text used to be read for ``FROM|INTO|UPDATE|JOIN bw_...``, which a value or a comment can imitate."""
    logger = logging.getLogger("bw-unit-refusal-quoted")
    statement = "UPDATE bw_services SET note = 'copied from bw_hunter2_secret' WHERE x = 1 /* join bw_comment_secret */ -- update bw_line_secret"
    error = OperationalError(statement, (), _Driver(1213, "Deadlock found"))

    class Session:
        def rollback(self):
            pass

    with caplog.at_level(logging.WARNING, logger="bw-unit-refusal-quoted"):
        with pytest.raises(LockRefused):
            with lock_refusal_boundary(Session(), "Could not lock.", logger):
                raise error

    (message,) = [record.getMessage() for record in caplog.records]
    assert message == "Lock refused for test_a_table_like_word_in_a_quoted_value_or_a_comment_never_reaches_the_log (Could not lock.) code=1213"
    for value in ("hunter2", "comment_secret", "line_secret", "bw_", "UPDATE"):
        assert value not in message
