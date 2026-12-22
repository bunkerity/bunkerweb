"""`POST /jobs/dispatch` passes `RELOAD_MIN_TIMEOUT` on as a bounded duration, like the two yes/no settings."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_jobs_dispatch_env import _item, _payload  # noqa: E402,F401
from test_jobs_last_run import ROUTER  # noqa: E402


@pytest.fixture
def celery(monkeypatch):
    celery = Mock()
    monkeypatch.setattr(ROUTER, "get_celery_app", lambda: celery)
    return celery


def test_a_valid_duration_reaches_the_task(celery):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item(env={"RELOAD_MIN_TIMEOUT": "90"})]))

    assert _payload(celery)["env"] == {"RELOAD_MIN_TIMEOUT": "90"}


def test_a_duration_with_a_unit_is_passed_on_in_seconds(celery):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item(env={"RELOAD_MIN_TIMEOUT": "2m"})]))

    assert _payload(celery)["env"] == {"RELOAD_MIN_TIMEOUT": "120"}


def test_a_longer_wait_than_the_bound_is_capped(celery):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item(env={"RELOAD_MIN_TIMEOUT": "86400"})]))

    assert _payload(celery)["env"] == {"RELOAD_MIN_TIMEOUT": "120"}


@pytest.mark.parametrize("value", ["abc", "", "0", "-1", "x" * 5000, "9" * 400])
def test_anything_else_is_not_passed_on(celery, value):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item(env={"RELOAD_MIN_TIMEOUT": value})]))

    assert "env" not in _payload(celery)
