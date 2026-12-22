"""`RELOAD_MIN_TIMEOUT`, set on the scheduler as the documentation says, goes with every dispatch to the worker that makes the reloads."""

import logging

import pytest

from JobScheduler import JobScheduler  # type: ignore  (src/scheduler on path; needs `schedule`)

LOGGER = logging.getLogger("reload-min-timeout-forwarding")
LOGGER.addHandler(logging.NullHandler())
LOGGER.setLevel(logging.CRITICAL)

JOB = {"name": "push-configs", "file": "push-configs.py", "path": "/usr/share/bunkerweb/core/jobs", "every": "once", "reload": False, "async": False}


@pytest.fixture
def scheduler(monkeypatch):
    monkeypatch.delenv("RELOAD_MIN_TIMEOUT", raising=False)
    return JobScheduler(LOGGER)


def test_the_setting_travels_with_the_dispatch(scheduler, monkeypatch):
    monkeypatch.setenv("RELOAD_MIN_TIMEOUT", "120")

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {"RELOAD_MIN_TIMEOUT": "120"}


def test_a_suffixed_duration_is_sent_in_seconds(scheduler, monkeypatch):
    monkeypatch.setenv("RELOAD_MIN_TIMEOUT", "2m")

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {"RELOAD_MIN_TIMEOUT": "120"}


def test_it_goes_next_to_the_yes_no_settings(scheduler, monkeypatch):
    monkeypatch.setenv("RELOAD_MIN_TIMEOUT", "60")
    monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", "yes")
    monkeypatch.delenv("IGNORE_FAIL_SENDING_CONFIG", raising=False)

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {"RELOAD_MIN_TIMEOUT": "60", "DISABLE_CONFIGURATION_TESTING": "yes"}


@pytest.mark.parametrize("value", ["", "abc", "0", "-3"])
def test_an_unusable_value_is_not_forwarded(scheduler, monkeypatch, value):
    monkeypatch.setenv("RELOAD_MIN_TIMEOUT", value)

    assert "env" not in scheduler._build_dispatch_item(JOB, "jobs")


def test_a_value_beyond_the_bound_is_sent_capped(scheduler, monkeypatch):
    monkeypatch.setenv("RELOAD_MIN_TIMEOUT", "3600")

    assert scheduler._build_dispatch_item(JOB, "jobs")["env"] == {"RELOAD_MIN_TIMEOUT": "120"}
