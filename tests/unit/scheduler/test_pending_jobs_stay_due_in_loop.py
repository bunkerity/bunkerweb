"""A periodic plugin job that cannot be dispatched now stays due, in the loop as ``main.py`` runs it.

The polling loop calls two things in a row: the ``schedule`` library's module-level ``run_pending()``
(scheduler housekeeping such as the healthcheck) and ``SCHEDULER.run_pending()`` (the plugin jobs, behind
the read-only guard). While plugin jobs were registered on the default ``schedule`` scheduler, the first
call ran every due plugin job and rescheduled it, ahead of the guard: a daily job whose dispatch had to
wait for the API got its next attempt 24 hours later. ``test_readonly_probe_unknown_scheduler.py`` calls
the guarded method alone, so it could not see that.
"""

import logging
import os
from datetime import datetime, timedelta

import pytest
import schedule

from JobScheduler import JobScheduler  # type: ignore

UNKNOWN = None
LOGGER = logging.getLogger("pending-stay-due")
LOGGER.addHandler(logging.NullHandler())
LOGGER.setLevel(logging.CRITICAL)

PLUGIN_JOBS = {
    "misc": [
        {"name": "daily-job", "file": "daily.py", "every": "day", "reload": False, "async": False, "path": "/x"},
        {"name": "hourly-job", "file": "hourly.py", "every": "hour", "reload": False, "async": False, "path": "/x"},
        {"name": "once-job", "file": "once.py", "every": "once", "reload": False, "async": False, "path": "/x"},
    ]
}


class _Api:
    def __init__(self, state):
        self.state = state
        self.dispatched = []

    def wait_readonly_state(self, *args, **kwargs):
        return self.state

    def dispatch_jobs(self, items):
        self.dispatched.extend(item["name"] for item in items)
        return True, []


@pytest.fixture
def js():
    # reload() sets the environment, and the first set rebinds ``os.environ`` to a plain dict for good:
    # every module that later does ``from os import environ`` (certificate_utils, metadata) then holds a
    # dict ``monkeypatch.setenv`` no longer writes to.
    original_environ = os.environ
    schedule.clear()
    scheduler = JobScheduler(LOGGER)
    scheduler._JobScheduler__jobs = {plugin: [dict(job) for job in jobs] for plugin, jobs in PLUGIN_JOBS.items()}
    yield scheduler
    scheduler.clear()
    schedule.clear()
    os.environ = original_environ


def _plugin_jobs(scheduler):
    return scheduler._schedule.jobs


def _make_due(jobs):
    for job in jobs:
        job.next_run = datetime.now() - timedelta(seconds=5)


def _loop_tick(scheduler):
    """The two calls of the main loop body, in its order."""
    schedule.run_pending()
    scheduler.run_pending()


def _housekeeping():
    ran = []
    schedule.every(30).seconds.do(lambda: ran.append(1))
    _make_due(schedule.jobs)
    return ran


@pytest.mark.parametrize("state", [UNKNOWN, True], ids=["unknown", "read-only"])
def test_a_due_plugin_job_is_not_consumed_while_the_database_state_blocks_dispatch(js, state):
    js.api_client = _Api(state)
    js.setup()
    _make_due(_plugin_jobs(js))
    housekeeping = _housekeeping()

    _loop_tick(js)

    assert js.api_client.dispatched == []
    assert [job.should_run for job in _plugin_jobs(js)] == [True, True], "a due job was consumed: its next attempt is a full period away"
    assert housekeeping == [1], "the scheduler's own housekeeping must keep running"


def test_the_job_is_dispatched_on_a_later_tick_once_the_database_is_writable(js):
    js.api_client = _Api(UNKNOWN)
    js.setup()
    _make_due(_plugin_jobs(js))

    _loop_tick(js)
    js.api_client.state = False
    _loop_tick(js)

    assert sorted(js.api_client.dispatched) == ["daily-job", "hourly-job"]
    assert not any(job.should_run for job in _plugin_jobs(js))


def test_a_writable_database_dispatches_each_due_job_exactly_once(js):
    js.api_client = _Api(False)
    js.setup()
    _make_due(_plugin_jobs(js))
    housekeeping = _housekeeping()

    _loop_tick(js)
    _loop_tick(js)

    assert sorted(js.api_client.dispatched) == ["daily-job", "hourly-job"]
    assert housekeeping == [1]


def test_reload_leaves_exactly_one_registration_per_job_and_keeps_the_housekeeping(js, monkeypatch):
    js.api_client = _Api(False)
    monkeypatch.setattr(js, "update_jobs", lambda *a, **k: None)
    monkeypatch.setattr(js, "run_once", lambda *a, **k: True)
    housekeeping = _housekeeping()
    js.setup()
    assert len(_plugin_jobs(js)) == 2

    assert js.reload({}) is True
    assert js.reload({}) is True

    assert len(_plugin_jobs(js)) == 2
    assert len(schedule.jobs) == 1, "reload() must neither add nor drop the housekeeping jobs"
    _make_due(schedule.jobs)
    schedule.run_pending()
    assert housekeeping == [1]
