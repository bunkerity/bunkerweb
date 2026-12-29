"""The error that ends a savepoint reaches the caller, not the failed ``ROLLBACK TO SAVEPOINT`` raised over it.

MariaDB ends the whole transaction on a snapshot restart (1020) or a deadlock (1213). SQLAlchemy's failed flush then rolls the
savepoint back itself and that answers 1305 ("SAVEPOINT ... does not exist"): a custom config saved while another writer touched
``bw_metadata`` answered 500 with the wrong error, and no retry could recognise it.

MariaDB raises both errors itself here (a second connection commits on the row just before the writer's ``UPDATE``). The other
engines cannot, so the two driver errors are injected::

    BW_TEST_MARIA_URI=... .venv-unit/bin/pytest tests/unit/db/test_savepoint_first_error.py --db-engines=sqlite,mariadb
"""

import pytest
from db_methods.common import RESOURCE_LOCK_ERROR, lock_refused, savepoint_scope, tolerate_old_schema, transaction_lost  # type: ignore
from fixtures.seed import seed_minimal, session
from model import Custom_configs, Metadata  # type: ignore
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool


@pytest.fixture
def race(db, request):
    """``race(times)``: the next ``times`` writes of ``bw_metadata`` meet a change committed after their snapshot (-1: all)."""
    seed_minimal(db)

    def arm(times: int = 1) -> list:
        fired: list = []
        real = db.sql_engine.dialect.name == "mariadb"
        other = create_engine(db.sql_engine.url, poolclass=NullPool) if real else None

        def listener(_connection, _cursor, statement, parameters, _context, _executemany):
            if statement.startswith("UPDATE bw_metadata") and len(fired) != times:
                fired.append(statement)
                if other is None:
                    raise OperationalError(statement, parameters, Exception(1020, "Record has changed since last read"))
                with other.begin() as connection:
                    connection.execute(text(f"UPDATE bw_metadata SET last_instances_change = UTC_TIMESTAMP() + INTERVAL {len(fired)} DAY"))
            elif statement.startswith("ROLLBACK TO SAVEPOINT") and fired and other is None:
                raise OperationalError(statement, parameters, Exception(1305, "SAVEPOINT does not exist"))

        event.listen(db.sql_engine, "before_cursor_execute", listener)
        request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))
        if other is not None:
            request.addfinalizer(other.dispose)
        return fired

    return arm


def _save(db) -> str:
    return db.upsert_custom_config("http", "snip", {"type": "http", "name": "snip", "data": "# x", "method": "api"}, new=True)


def test_a_save_refused_once_runs_again(db, race):
    fired = race(1)
    assert _save(db) == ""
    assert fired
    assert db.get_custom_config("http", "snip")["data"] == b"# x"


@pytest.mark.parametrize(
    "concurrent,answer,data,draft",
    [({}, "", b"# x", True), ({"data": b"# theirs", "checksum": "theirs"}, RESOURCE_LOCK_ERROR, b"# theirs", False)],
    ids=["same-row", "row-edited-meanwhile"],
)
def test_an_update_that_runs_again_never_undoes_a_newer_edit(db, race, monkeypatch, concurrent, answer, data, draft):
    """A draft-only change sends the content its caller read earlier."""
    assert _save(db) == ""

    def between_attempts(_delay):
        if concurrent:
            with session(db) as s:
                s.query(Custom_configs).filter_by(type="http", name="snip").update(concurrent)
                s.commit()

    monkeypatch.setattr("db_methods.common.sleep", between_attempts)
    fired = race(1)
    assert db.upsert_custom_config("http", "snip", {"type": "http", "name": "snip", "data": "# x", "method": "api", "is_draft": True}) == answer
    assert fired
    saved = db.get_custom_config("http", "snip")
    assert (saved["data"], bool(saved["is_draft"])) == (data, draft)


def test_a_save_refused_every_time_says_so_and_writes_nothing(db, race):
    fired = race(-1)
    assert _save(db) == RESOURCE_LOCK_ERROR
    assert len(fired) == 3
    assert not db.get_custom_config("http", "snip")


@pytest.mark.parametrize("helper", [tolerate_old_schema, savepoint_scope])
def test_the_first_error_comes_out_of_the_savepoint(db, race, helper):
    race(-1)
    with pytest.raises(OperationalError) as caught:
        with db._db_session() as s:
            with helper(s):
                s.get(Metadata, 1).custom_configs_changed = True
    assert caught.value.orig.args[0] == 1020
    assert lock_refused(caught.value) and transaction_lost(caught.value)
    with session(db) as s:
        assert not s.get(Metadata, 1).custom_configs_changed
