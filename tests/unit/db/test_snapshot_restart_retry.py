"""A save refused with MariaDB's 1020 runs again instead of telling the user to.

``innodb_snapshot_isolation`` (on by default since MariaDB 11.6) answers 1020, "try restarting transaction", to a statement that
touches a row another transaction committed after this one's snapshot. On the live dev stack the scheduler clearing the change
flags right after a save did that to the next UI save (``UPDATE bw_metadata ...``), and the user read "Could not lock location
writes" with no lock held. The driver error is injected as in ``test_lock_refusal_boundary.py``.
"""

import re

import pytest
from db_methods.locations import _LOCATION_LOCK_ERROR  # type: ignore
from test_lock_refusal_boundary import WRITERS, _raise_at, _world  # noqa: F401
from test_lock_refusal_boundary import render_for_update_on_sqlite  # noqa: F401
from test_lock_refusal_log import records  # noqa: F401

FLAGS = re.compile(r"^UPDATE bw_metadata")


def _save(db, monkeypatch):
    _world(db, monkeypatch)
    return WRITERS["save_config"].build(db)


@pytest.mark.parametrize("refusals", [1, 2])
def test_a_save_refused_by_a_snapshot_restart_succeeds_on_the_next_attempt(db, monkeypatch, request, records, refusals):  # noqa: F811
    call = _save(db, monkeypatch)

    fired = _raise_at(db, request, re.compile(r"^UPDATE bw_plugins"), "mariadb-1020", times=refusals)
    result = call()

    assert len(fired) == refusals
    assert not isinstance(result, str), result
    messages = [record.getMessage() for record in records]
    assert sum("snapshot restart (1020)" in message for message in messages) == refusals, messages
    assert sum("Lock refused for save_config" in message for message in messages) == refusals, messages
    assert db.sql_engine.pool.checkedout() == 0


def test_a_save_refused_three_times_is_the_retryable_answer(db, monkeypatch, request):
    call = _save(db, monkeypatch)

    fired = _raise_at(db, request, re.compile(r"^UPDATE bw_plugins"), "mariadb-1020", times=10)

    assert call() == _LOCATION_LOCK_ERROR
    assert len(fired) == 3, "the save must stop after three attempts"


@pytest.mark.parametrize("code", ["mysql-1205", "mysql-1213", "postgresql-40P01", "postgresql-55P03", "sqlite-busy"])
def test_every_other_refusal_is_not_retried(db, monkeypatch, request, code):
    """A lock wait timeout already waited; a deadlock victim is the caller's to retry: only 1020 is the restart the engine asks for."""
    call = _save(db, monkeypatch)

    fired = _raise_at(db, request, re.compile(r"^UPDATE bw_plugins"), code, times=10)

    assert call() == _LOCATION_LOCK_ERROR
    assert len(fired) == 1
