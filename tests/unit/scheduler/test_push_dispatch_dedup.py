"""One save must dispatch push-configs once, not once from the healthcheck and once from the polling loop.

``healthcheck_job`` runs inline in the polling loop (``schedule.run_pending()`` at the top of every tick,
before the metadata read), so a save that lands just before a healthcheck pass is seen by the healthcheck
first: with every instance up and the change flags raised it re-dispatched push-configs, and 140 ms later
the polling loop dispatched the same change. The heavy queue runs one job at a time, so the second push
rendered, pushed and reloaded everything again and the visitor waited for both (E-01, 25 to 54 s saves).

The re-dispatch exists for a push that never landed (deferred, dispatch refused, worker killed). It must
keep covering those, within a bounded delay, and stay quiet while a push dispatched for the same flags is
still queued or running.
"""

from datetime import datetime, timedelta

import pytest

# the scheduler import sandbox, the fake client/scheduler and the change dicts live with the healthcheck loading tests
from test_healthcheck_loading import FakeApiClient, NO_PENDING_CHANGES, PENDING_CHANGES, harness, scheduler_import, scheduler_main  # noqa: F401

UP = [{"hostname": "bw", "status": "up"}]
OK = {"bw": "ok"}


class RunRecordingClient(FakeApiClient):
    """FakeApiClient that also answers the push-configs job-run lookup."""

    last_run = None
    run_lookup_error = None

    def get_last_job_run(self, name):
        assert name == "push-configs"
        if self.run_lookup_error is not None:
            raise self.run_lookup_error
        return self.last_run


@pytest.fixture(autouse=True)
def _fresh(scheduler_main, monkeypatch):  # noqa: F811
    scheduler_main.FAILED_PUSH_FINGERPRINT = None
    scheduler_main.FAILED_PUSH_AT = None
    scheduler_main.PENDING_REDISPATCH_PASSES = 0
    # raising=False: the names do not exist on the unfixed module, and the tests must fail on behaviour there
    monkeypatch.setattr(scheduler_main, "LAST_PUSH_DISPATCH", None, raising=False)
    monkeypatch.setattr(scheduler_main, "old_changes", None, raising=False)


def _install(harness, scheduler_main, monkeypatch, metadata=PENDING_CHANGES):  # noqa: F811
    api, scheduler = harness(UP, OK, metadata=metadata)
    api.__class__ = RunRecordingClient
    return api, scheduler


def _pass(scheduler_main):  # noqa: F811
    scheduler_main.HEALTHCHECK_EVENT.clear()
    scheduler_main.healthcheck_job()


def _dispatched(scheduler_main, monkeypatch, seconds_ago, fingerprint_of=PENDING_CHANGES):  # noqa: F811
    at = datetime.now().astimezone() - timedelta(seconds=seconds_ago)
    monkeypatch.setattr(scheduler_main, "LAST_PUSH_DISPATCH", (at, scheduler_main.push_fingerprint(fingerprint_of)), raising=False)


def test_a_save_seen_by_the_healthcheck_before_the_polling_loop_is_left_to_the_polling_loop(harness, scheduler_main, monkeypatch):  # noqa: F811
    """The 140 ms case: the baseline the polling loop holds predates the save, so it dispatches in this very tick."""
    _api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", NO_PENDING_CHANGES, raising=False)

    _pass(scheduler_main)

    assert scheduler.dispatched == []
    assert scheduler_main.PENDING_REDISPATCH_PASSES == 0, "a skipped pass is not an observation of a lost push"


def test_a_save_followed_by_a_healthcheck_pass_dispatches_once(harness, scheduler_main, monkeypatch):  # noqa: F811
    """Whole sequence: healthcheck pass, polling loop dispatch, healthcheck pass a second later."""
    api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", NO_PENDING_CHANGES, raising=False)

    _pass(scheduler_main)  # the healthcheck gets there first
    scheduler.run_single("push-configs")  # the polling loop dispatches, as main.py does...
    _dispatched(scheduler_main, monkeypatch, 0)  # ...and records it (note_push_dispatch)
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)  # ...and adopts the flags
    _pass(scheduler_main)  # a pass a second later

    assert scheduler.dispatched == ["push-configs"]


def test_a_push_still_running_is_not_dispatched_again(harness, scheduler_main, monkeypatch):  # noqa: F811
    """13:39:51: 31 s into a push dispatched at 13:39:20 the flags are still raised."""
    _api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)
    _dispatched(scheduler_main, monkeypatch, 31)

    for _ in range(3):
        _pass(scheduler_main)

    assert scheduler.dispatched == []


def test_a_push_that_ended_without_clearing_the_flags_is_re_dispatched(harness, scheduler_main, monkeypatch):  # noqa: F811
    """Deferred (every instance down), unconfirmed reload, failed render: the run ended and the flags stayed raised."""
    api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)
    _dispatched(scheduler_main, monkeypatch, 40)
    ended = datetime.now().astimezone() - timedelta(seconds=10)
    api.last_run = {"success": True, "start_date": (ended - timedelta(seconds=5)).isoformat(), "end_date": ended.isoformat(), "error": None}

    _pass(scheduler_main)

    assert scheduler.dispatched == ["push-configs"]


def test_a_run_that_ended_before_the_dispatch_does_not_count(harness, scheduler_main, monkeypatch):  # noqa: F811
    """The newest run on record is the previous save's: this dispatch is still queued or running."""
    api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)
    _dispatched(scheduler_main, monkeypatch, 20)
    ended = datetime.now().astimezone() - timedelta(seconds=300)
    api.last_run = {"success": True, "start_date": (ended - timedelta(seconds=5)).isoformat(), "end_date": ended.isoformat(), "error": None}

    _pass(scheduler_main)

    assert scheduler.dispatched == []


def test_a_lost_push_is_re_dispatched_after_the_grace(harness, scheduler_main, monkeypatch):  # noqa: F811
    """No run ever ended (worker killed, broker lost the message): the grace bounds the wait."""
    _api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)
    grace = getattr(scheduler_main, "PUSH_INFLIGHT_GRACE", 120)

    _dispatched(scheduler_main, monkeypatch, grace - 5)
    _pass(scheduler_main)
    assert scheduler.dispatched == [], "still inside the grace"

    _dispatched(scheduler_main, monkeypatch, grace + 1)
    _pass(scheduler_main)
    assert scheduler.dispatched == ["push-configs"]
    assert scheduler_main.PENDING_REDISPATCH_PASSES == 1


def test_a_dispatch_that_was_never_recorded_is_re_dispatched(harness, scheduler_main, monkeypatch):  # noqa: F811
    """run_single returned False (or nothing was dispatched since a boot adoption): the original safety net."""
    _api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)

    _pass(scheduler_main)

    assert scheduler.dispatched == ["push-configs"]


def test_an_unreadable_run_record_falls_back_to_the_grace(harness, scheduler_main, monkeypatch):  # noqa: F811
    api, scheduler = _install(harness, scheduler_main, monkeypatch)
    api.run_lookup_error = RuntimeError("API down")
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)
    grace = getattr(scheduler_main, "PUSH_INFLIGHT_GRACE", 120)

    _dispatched(scheduler_main, monkeypatch, 10)
    _pass(scheduler_main)
    assert scheduler.dispatched == []

    _dispatched(scheduler_main, monkeypatch, grace + 1)
    _pass(scheduler_main)
    assert scheduler.dispatched == ["push-configs"]


def test_the_slow_retry_still_fires_every_twentieth_pass(harness, scheduler_main, monkeypatch):  # noqa: F811
    """A push that keeps failing before it marks anything down: the guard must not silence the every-20th retry."""
    _api, scheduler = _install(harness, scheduler_main, monkeypatch)
    monkeypatch.setattr(scheduler_main, "old_changes", PENDING_CHANGES, raising=False)
    _dispatched(scheduler_main, monkeypatch, 3600)

    for _ in range(scheduler_main.PENDING_REDISPATCH_SLOW_RETRY_EVERY):
        _pass(scheduler_main)

    # the first pass, then the 20th
    assert scheduler.dispatched == ["push-configs", "push-configs"]


def test_a_different_change_is_not_held_back_by_a_push_for_the_previous_one(harness, scheduler_main, monkeypatch):  # noqa: F811
    """A push in flight covers the flags it acted on, not whatever lands afterwards."""
    _api, scheduler = _install(harness, scheduler_main, monkeypatch)
    newer = PENDING_CHANGES | {"last_custom_configs_change": "2026-11-20T13:20:00"}
    monkeypatch.setattr(scheduler_main, "old_changes", newer, raising=False)
    _dispatched(scheduler_main, monkeypatch, 10, fingerprint_of=PENDING_CHANGES)
    scheduler_main.PENDING_REDISPATCH_PASSES = 0
    _api._metadata = newer

    _pass(scheduler_main)

    assert scheduler.dispatched == ["push-configs"]


def test_note_push_dispatch_records_the_time_and_the_flags(scheduler_main):  # noqa: F811
    before = datetime.now().astimezone()
    scheduler_main.note_push_dispatch(PENDING_CHANGES)
    at, fingerprint = scheduler_main.LAST_PUSH_DISPATCH
    assert before <= at <= datetime.now().astimezone()
    assert fingerprint == scheduler_main.push_fingerprint(PENDING_CHANGES)

    scheduler_main.note_push_dispatch({})
    assert scheduler_main.LAST_PUSH_DISPATCH[1] is None, "no known flags: never matches a later fingerprint"
