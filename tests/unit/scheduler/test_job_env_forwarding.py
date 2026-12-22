"""Settings documented for the scheduler container reach the job that reads them in the worker.

`docs/integrations.md` ("Scheduler container settings") tells the operator to put `DISABLE_CONFIGURATION_TESTING` and
`IGNORE_FAIL_SENDING_CONFIG` on the scheduler. `push-configs` and the cache reload run in the worker, another container on Docker,
Swarm and Kubernetes, so the value never arrived. The scheduler now puts the listed values in the dispatch item (`env`).
"""

import logging

import pytest

from job_env import FORWARDED_JOB_ENV, accepted_job_env, forwarded_job_env  # type: ignore
from JobScheduler import JobScheduler  # type: ignore  (src/scheduler on path; needs `schedule`)

LOGGER = logging.getLogger("job-env-forwarding")
LOGGER.addHandler(logging.NullHandler())
LOGGER.setLevel(logging.CRITICAL)

JOB = {"name": "push-configs", "file": "push-configs.py", "path": "/usr/share/bunkerweb/core/jobs", "every": "once", "reload": False, "async": False}
LISTED = ("DISABLE_CONFIGURATION_TESTING", "IGNORE_FAIL_SENDING_CONFIG")


@pytest.fixture
def scheduler(monkeypatch):
    for name in LISTED:
        monkeypatch.delenv(name, raising=False)
    return JobScheduler(LOGGER)


@pytest.mark.parametrize("name", LISTED)
def test_a_listed_setting_on_the_scheduler_travels_with_the_dispatch(scheduler, monkeypatch, name):
    monkeypatch.setenv(name, "yes")

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {name: "yes"}


def test_the_value_is_normalized_like_the_readers_compare_it(scheduler, monkeypatch):
    monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", " YES ")

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {"DISABLE_CONFIGURATION_TESTING": "yes"}


def test_an_explicit_no_is_forwarded_so_it_wins_over_the_workers_own_value(scheduler, monkeypatch):
    monkeypatch.setenv("IGNORE_FAIL_SENDING_CONFIG", "no")

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {"IGNORE_FAIL_SENDING_CONFIG": "no"}


def test_nothing_set_means_nothing_forwarded(scheduler):
    """The item keeps its shape: the worker then keeps whatever it holds itself (all-in-one, a value moved there already)."""
    assert "env" not in scheduler._build_dispatch_item(JOB, "jobs")


@pytest.mark.parametrize("value", ["", "  ", "true", "1", "maybe", "yes please"])
def test_a_value_that_is_not_yes_or_no_is_not_forwarded(scheduler, monkeypatch, value):
    monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", value)

    assert "env" not in scheduler._build_dispatch_item(JOB, "jobs")


def test_only_the_listed_names_travel(scheduler, monkeypatch):
    """Other variables of the scheduler container (credentials included) never go into a dispatch."""
    monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", "yes")
    monkeypatch.setenv("DATABASE_URI", "mysql://user:secret@db/bw")
    monkeypatch.setenv("API_TOKEN", "secret")
    monkeypatch.setenv("PATH", "/evil")

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {"DISABLE_CONFIGURATION_TESTING": "yes"}


def test_every_dispatch_path_carries_it(scheduler, monkeypatch):
    """`dispatch_job` (single run) and the once-batch both build their items through the same helper."""
    monkeypatch.setenv("IGNORE_FAIL_SENDING_CONFIG", "yes")
    sent = []

    class _Api:
        def dispatch_jobs(self, items):
            sent.extend(items)
            return True, []

    scheduler.api_client = _Api()
    scheduler.dispatch_job(JOB, "jobs")

    assert sent and all(item["env"] == {"IGNORE_FAIL_SENDING_CONFIG": "yes"} for item in sent)


class TestTheSharedFilter:
    """`job_env` is applied at every hop (scheduler, API, worker): one list, one value format."""

    def test_the_list_is_the_documented_settings(self):
        """The two yes/no settings, and the reload duration (`test_reload_min_timeout_forwarding.py`)."""
        assert set(FORWARDED_JOB_ENV) == {*LISTED, "RELOAD_MIN_TIMEOUT"}

    def test_the_filter_warns_about_what_it_drops(self):
        warnings = []
        logger = type("L", (), {"warning": staticmethod(warnings.append)})

        assert accepted_job_env({"PATH": "/evil", "IGNORE_FAIL_SENDING_CONFIG": "maybe", "DISABLE_CONFIGURATION_TESTING": "yes"}, logger) == {
            "DISABLE_CONFIGURATION_TESTING": "yes"
        }
        assert len(warnings) == 2 and "PATH" in warnings[0] and "IGNORE_FAIL_SENDING_CONFIG" in warnings[1]

    def test_a_name_that_is_not_a_string_is_dropped_not_raised(self):
        assert accepted_job_env({1: "yes", None: "yes", ("a",): "yes"}) == {}

    def test_the_scheduler_side_reads_only_what_is_set(self):
        assert forwarded_job_env({"IGNORE_FAIL_SENDING_CONFIG": "", "DISABLE_CONFIGURATION_TESTING": "yes", "API_TOKEN": "x"}) == {
            "DISABLE_CONFIGURATION_TESTING": "yes"
        }

    def test_an_invalid_value_in_the_scheduler_is_reported_once_per_value(self, scheduler, monkeypatch):
        seen = []
        scheduler._JobScheduler__logger = type("L", (), {"warning": staticmethod(seen.append)})
        monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", "true")

        for _ in range(3):
            scheduler._build_dispatch_item(JOB, "jobs")
        assert len(seen) == 1 and "DISABLE_CONFIGURATION_TESTING" in seen[0]

        monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", "1")
        scheduler._build_dispatch_item(JOB, "jobs")
        assert len(seen) == 2
