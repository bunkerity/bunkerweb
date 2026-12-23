"""A periodic dispatch that fails is tried again within minutes, a bounded number of times.

``schedule`` reschedules a job a full period after its callback returns, so a daily job whose dispatch hit a broker restart was
next attempted 24 hours later.
"""

import logging
import os
from datetime import datetime, timedelta

import pytest

from JobScheduler import JobScheduler  # type: ignore

PLUGIN_JOBS = {
    "misc": [
        {"name": "daily-job", "file": "daily.py", "every": "day", "reload": False, "async": False, "path": "/x"},
        {"name": "hourly-job", "file": "hourly.py", "every": "hour", "reload": False, "async": False, "path": "/x"},
    ]
}


class _Api:
    def __init__(self, failing=()):
        self.failing = set(failing)
        self.dispatched = []

    def wait_readonly_state(self, *args, **kwargs):
        return False

    def dispatch_jobs(self, items):
        names = [item["name"] for item in items]
        self.dispatched.extend(names)
        return not self.failing.intersection(names), []


@pytest.fixture
def js():
    # reload() rebinds ``os.environ`` to a plain dict for good, which would leak into later test modules.
    original_environ = os.environ
    logger = logging.getLogger("dispatch-retry")
    logger.setLevel(logging.INFO)
    scheduler = JobScheduler(logger)
    scheduler._JobScheduler__jobs = {plugin: [dict(job) for job in jobs] for plugin, jobs in PLUGIN_JOBS.items()}
    yield scheduler
    scheduler.clear()
    os.environ = original_environ


def _registered(scheduler):
    return sorted(job.job_func.args[0]["name"] for job in scheduler._schedule.jobs)


def _fire(scheduler, name):
    """Make every registration of ``name`` due, then run the tick."""
    for job in scheduler._schedule.jobs:
        if job.job_func.args[0]["name"] == name:
            job.next_run = datetime.now() - timedelta(seconds=5)
    assert scheduler.run_pending() is True


def _retry(scheduler, name):
    """The registration added on top of the periodic one, or None."""
    jobs = [job for job in scheduler._schedule.jobs if job.job_func.args[0]["name"] == name]
    return jobs[1] if len(jobs) > 1 else None


def _start(scheduler, failing):
    scheduler.api_client = _Api(failing)
    scheduler.setup()
    return scheduler.api_client


@pytest.mark.parametrize("name", ["daily-job", "hourly-job"])
def test_a_failed_dispatch_is_tried_again_within_minutes(js, name):
    _start(js, [name])

    _fire(js, name)

    retry = _retry(js, name)
    assert retry is not None, "the next attempt is a full period away"
    assert retry.next_run - datetime.now() <= timedelta(minutes=5)
    assert not retry.should_run, "a retry must not be hammered on the very next tick"


def test_a_retry_that_succeeds_is_the_last_one_of_the_period(js):
    api = _start(js, ["daily-job"])
    _fire(js, "daily-job")
    api.failing.clear()
    periodic = js._schedule.jobs[0].next_run
    retry = _retry(js, "daily-job")
    retry.next_run = datetime.now() - timedelta(seconds=5)

    assert js.run_pending() is True

    assert api.dispatched == ["daily-job", "daily-job"]
    assert _registered(js) == ["daily-job", "hourly-job"]
    assert js._schedule.jobs[0].next_run == periodic


def test_the_retries_are_bounded_and_end_with_one_line(js, caplog):
    api = _start(js, ["daily-job"])
    delays = []
    _fire(js, "daily-job")

    with caplog.at_level(logging.INFO, logger="dispatch-retry"):
        while (retry := _retry(js, "daily-job")) is not None:
            assert len(delays) < 10, "retries never stop"
            delays.append(retry.next_run - datetime.now())
            retry.next_run = datetime.now() - timedelta(seconds=5)
            assert js.run_pending() is True

    assert api.dispatched == ["daily-job"] * 4
    assert delays == sorted(delays), "a broker that stays down is asked less and less often"
    assert _registered(js) == ["daily-job", "hourly-job"]
    assert len([record for record in caplog.records if "next scheduled run" in record.getMessage()]) == 1


def test_a_minute_job_is_not_retried(js):
    js._JobScheduler__jobs = {"misc": [{"name": "minute-job", "file": "m.py", "every": "minute", "reload": False, "async": False, "path": "/x"}]}
    _start(js, ["minute-job"])

    _fire(js, "minute-job")

    assert _registered(js) == ["minute-job"]


def test_a_periodic_run_and_a_retry_due_on_the_same_tick_dispatch_once(js):
    api = _start(js, ["hourly-job"])
    _fire(js, "hourly-job")
    api.failing.clear()
    api.dispatched.clear()

    _fire(js, "hourly-job")

    assert api.dispatched == ["hourly-job"]
    assert _registered(js) == ["daily-job", "hourly-job"]


def test_a_single_dispatch_that_succeeds_drops_the_pending_retry(js):
    api = _start(js, ["hourly-job"])
    _fire(js, "hourly-job")
    api.failing.clear()

    assert js.run_single("hourly-job") is True

    assert _registered(js) == ["daily-job", "hourly-job"]


def test_a_failed_job_does_not_hold_back_the_others_of_the_tick(js):
    api = _start(js, ["daily-job"])
    for job in js._schedule.jobs:
        job.next_run = datetime.now() - timedelta(seconds=5)

    assert js.run_pending() is True

    assert api.dispatched == ["daily-job", "hourly-job"]
    assert _retry(js, "hourly-job") is None


def test_a_reload_leaves_no_retry_behind(js, monkeypatch):
    _start(js, ["daily-job"])
    _fire(js, "daily-job")
    monkeypatch.setattr(js, "update_jobs", lambda *a, **k: None)
    monkeypatch.setattr(js, "run_once", lambda *a, **k: True)

    assert js.reload({}) is True

    assert _registered(js) == ["daily-job", "hourly-job"]
