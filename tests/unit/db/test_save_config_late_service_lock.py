"""A save never locks a ``Services`` row after its first write: a row its write pass turns out to need rolls the save back and runs it again.

The one statement that locks the services of a save is built from a dry run of the settings pass, on the state stored when it
ran. If that state changes between the dry run and the write pass (a plugin template default, a row another writer commits), the
write pass can write a service row the lock did not cover. Locking it then takes the rows out of id order, against
``create_certificate`` and the other writers that take a service first. The save rolls back and starts again from the dry run,
twice at most, then answers the retryable refusal. SQLite cannot show the deadlock, so the tests force the divergence in the
save's own transaction and read the captured statements: a stored row of service A disappears after the dry run, so the write pass
has to write it back (``Services.last_update`` of A included) although the dry run never named A.
"""

import pytest
from fixtures.seed import session
from model import Services_settings  # type: ignore
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite.base import SQLiteCompiler
from test_resource_lock_order import SA, SB, _ok, _save_world, _stored, _world, assert_lock_order, capture

from db_methods.config_save import DatabaseConfigSaveMixin  # type: ignore
from db_methods.services import SERVICE_LOCK_ERROR  # type: ignore


@pytest.fixture(autouse=True)
def render_for_update_on_sqlite(monkeypatch):
    """SQLite drops ``FOR UPDATE``; print it as a comment so the lock statements stay visible in the capture."""
    monkeypatch.setattr(SQLiteCompiler, "for_update_clause", lambda self, select, **kw: " /* FOR UPDATE */")


@pytest.fixture
def world(db, monkeypatch):
    _world(db, monkeypatch)
    _save_world(db)
    return db


def _diverge(monkeypatch, attempts):
    """After the dry run of each of the first ``attempts`` saves, remove A's own SERVER_NAME row in the save's transaction."""
    original = DatabaseConfigSaveMixin._sc_predict_service_writes
    calls = []

    def predict(self, session, ctx, stored_services, removable):
        predicted = original(self, session, ctx, stored_services, removable)
        calls.append(sorted(predicted))
        if len(calls) <= attempts:
            session.execute(delete(Services_settings).filter_by(service_id=SA, setting_id="SERVER_NAME"))
        return predicted

    monkeypatch.setattr(DatabaseConfigSaveMixin, "_sc_predict_service_writes", predict)
    return calls


def _edit(db):
    config = _stored(db)
    assert config[f"{SA}_SERVER_NAME"] == SA
    config[f"{SB}_SECURITY_MODE"] = "detect"
    return config


def _service_locks(events):
    return sum(1 for item in events if item == ("lock", "bw_services"))


def test_a_row_the_write_pass_needs_but_the_dry_run_missed_is_retried_not_locked_late(world, monkeypatch):
    calls = _diverge(monkeypatch, attempts=1)
    config = _edit(world)
    with capture(world) as recorder:
        assert _ok(world.save_config(config, "api", changed=True)) == ""

    assert len(calls) == 2, f"the save runs the dry run again after the rollback: {calls}"
    committed = recorder.transactions[-1]
    assert_lock_order(committed, services_locked_first=True, flag_last=False)
    assert _service_locks(committed) == 1, f"a Services row is locked after the first one: {committed}"
    assert recorder.locked_services >= recorder.written_services, (recorder.locked_services, recorder.written_services)


def test_no_transaction_locks_the_services_twice(world, monkeypatch):
    _diverge(monkeypatch, attempts=1)
    with capture(world) as recorder:
        assert _ok(world.save_config(_edit(world), "api", changed=True)) == ""
    for events in recorder.transactions:
        assert _service_locks(events) <= 1, f"a transaction locks the services twice: {events}"


def test_a_divergence_on_every_attempt_answers_the_refusal_and_commits_nothing(world, monkeypatch):
    calls = _diverge(monkeypatch, attempts=99)
    config = _edit(world)
    before = _stored(world)
    with capture(world) as recorder:
        assert world.save_config(config, "api", changed=True) == SERVICE_LOCK_ERROR

    assert len(calls) == 3, f"one attempt and two retries: {calls}"
    assert _stored(world) == before
    with session(world) as s:
        assert s.scalar(select(Services_settings.value).filter_by(service_id=SA, setting_id="SERVER_NAME")) == SA
        assert s.scalar(select(Services_settings.value).filter_by(service_id=SB, setting_id="SECURITY_MODE")) is None
    assert all(_service_locks(events) <= 1 for events in recorder.transactions)


def test_the_database_is_usable_after_the_refusal(world, monkeypatch):
    _diverge(monkeypatch, attempts=99)
    assert world.save_config(_edit(world), "api", changed=True) == SERVICE_LOCK_ERROR
    monkeypatch.undo()
    assert _ok(world.save_config(_edit(world), "api", changed=True)) == ""
    assert _stored(world)[f"{SB}_SECURITY_MODE"] == "detect"


def test_an_undiverged_save_runs_the_dry_run_once(world, monkeypatch):
    calls = _diverge(monkeypatch, attempts=0)
    assert _ok(world.save_config(_edit(world), "api", changed=True)) == ""
    assert len(calls) == 1


def test_a_retry_that_predicts_the_row_locks_it_in_the_one_statement(world, monkeypatch):
    """The state that makes A write persists (its row is gone for good): only the first dry run missed it, the retry's names it."""
    with session(world) as s:
        s.execute(delete(Services_settings).filter_by(service_id=SA, setting_id="SERVER_NAME"))
    original = DatabaseConfigSaveMixin._sc_predict_service_writes
    calls = []

    def predict(self, session, ctx, stored_services, removable):
        predicted = original(self, session, ctx, stored_services, removable)
        calls.append(sorted(predicted))
        return predicted - {SA} if len(calls) == 1 else predicted

    monkeypatch.setattr(DatabaseConfigSaveMixin, "_sc_predict_service_writes", predict)
    config = {key: value for key, value in _edit(world).items() if key != f"{SA}_SERVER_NAME"} | {f"{SA}_SERVER_NAME": SA}
    with capture(world) as recorder:
        assert _ok(world.save_config(config, "api", changed=True)) == ""

    assert len(calls) == 2 and SA in calls[1], calls
    committed = recorder.transactions[-1]
    assert_lock_order(committed, services_locked_first=True, flag_last=False)
    assert _service_locks(committed) == 1, committed
    assert SA in recorder.locked_services and SA in recorder.written_services
    assert all(_service_locks(events) <= 1 for events in recorder.transactions)
