"""`POST /jobs/dispatch` hands the forwarded scheduler settings to the worker, and only those.

The scheduler puts `DISABLE_CONFIGURATION_TESTING` / `IGNORE_FAIL_SENDING_CONFIG` in the item (`env`) because the worker, another
container, is where `push-configs` reads them. The endpoint is authenticated (API token, an admin API user), but it must still not
become a way to set an arbitrary variable in a job: a name outside the list and a value that is not yes/no are dropped here.
"""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_jobs_last_run import ROUTER  # noqa: E402  (the router loaded with its framework imports stubbed)


def _item(**fields):
    base = dict(
        name="push-configs",
        plugin_id="jobs",
        file="push-configs.py",
        path="/usr/share/bunkerweb/core/jobs",
        every="once",
        reload=False,
        run_async=False,
        regenerate=False,
        env=None,
    )
    base.update(fields)
    return SimpleNamespace(**base)


@pytest.fixture
def celery(monkeypatch):
    celery = Mock()
    monkeypatch.setattr(ROUTER, "get_celery_app", lambda: celery)
    return celery


def _payload(celery):
    celery.send_task.assert_called_once()
    return celery.send_task.call_args.kwargs["args"][0]


def test_the_forwarded_settings_reach_the_task(celery):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item(env={"DISABLE_CONFIGURATION_TESTING": "yes", "IGNORE_FAIL_SENDING_CONFIG": "no"})]))

    assert _payload(celery)["env"] == {"DISABLE_CONFIGURATION_TESTING": "yes", "IGNORE_FAIL_SENDING_CONFIG": "no"}


def test_an_item_without_env_keeps_the_payload_it_had(celery):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item()]))

    assert "env" not in _payload(celery)


def test_a_name_outside_the_list_is_not_passed_on(celery):
    ROUTER.dispatch_jobs(
        SimpleNamespace(jobs=[_item(env={"DISABLE_CONFIGURATION_TESTING": "yes", "PATH": "/evil", "DATABASE_URI": "sqlite:////tmp/x", "LD_PRELOAD": "/x.so"})])
    )

    assert _payload(celery)["env"] == {"DISABLE_CONFIGURATION_TESTING": "yes"}


@pytest.mark.parametrize("value", ["true", "1", "", "yes; rm -rf /", "x" * 5000])
def test_a_value_that_is_not_yes_or_no_is_not_passed_on(celery, value):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item(env={"IGNORE_FAIL_SENDING_CONFIG": value})]))

    assert "env" not in _payload(celery)


def test_the_value_is_normalized(celery):
    ROUTER.dispatch_jobs(SimpleNamespace(jobs=[_item(env={"IGNORE_FAIL_SENDING_CONFIG": " Yes "})]))

    assert _payload(celery)["env"] == {"IGNORE_FAIL_SENDING_CONFIG": "yes"}


class TestTheRequestModel:
    """The real `DispatchJobItem`, not the stand-in the router tests above use."""

    @pytest.fixture
    def model(self):
        pytest.importorskip("pydantic")
        from schemas import DispatchJobsRequest  # type: ignore

        return DispatchJobsRequest

    ITEM = {"name": "push-configs", "plugin_id": "jobs", "file": "push-configs.py", "path": "/x", "every": "once"}

    def test_an_item_without_env_is_valid_and_has_none(self, model):
        assert model(jobs=[self.ITEM]).jobs[0].env is None

    def test_env_is_kept_as_sent_for_the_router_to_filter(self, model):
        item = model(jobs=[{**self.ITEM, "env": {"IGNORE_FAIL_SENDING_CONFIG": "yes", "PATH": "/evil"}}]).jobs[0]

        assert item.env == {"IGNORE_FAIL_SENDING_CONFIG": "yes", "PATH": "/evil"}

    def test_a_large_mapping_is_refused(self, model):
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            model(jobs=[{**self.ITEM, "env": {f"VAR_{index}": "yes" for index in range(17)}}])
