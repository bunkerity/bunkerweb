"""The reload that follows a job waits as long as 1.6's did for the same fleet, and `RELOAD_MIN_TIMEOUT` changes that wait.

1.6: the scheduler read `max(15, RELOAD_MIN_TIMEOUT, 3 * services)` seconds for every `/reload`. 1.7 moved the reloads to the worker with a
fixed `(5, 30)`, whatever the fleet or the setting. `RELOAD_MIN_TIMEOUT` set on the scheduler reaches the worker with the dispatch
(`job_env`); the debounced cache reload reads it, and the number of services, when it asks. The connect budget stays 5, and nothing waits
less than the 30 s of before.
"""

import os
from unittest.mock import Mock

import pytest

from test_coldboot_reload_deferral import runtime  # noqa: F401  (fixture)
from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_execute_job_deferral_reason import JOB, _Self
from test_reload_broadcast import _LockRedis, _apis, _with_redis

NAME = "RELOAD_MIN_TIMEOUT"


@pytest.fixture(autouse=True)
def _worker_env(monkeypatch, tmp_path):
    monkeypatch.delenv(NAME, raising=False)
    monkeypatch.delenv("SERVER_NAME", raising=False)
    monkeypatch.setitem(TASKS.cache_publication_lock.__wrapped__.__globals__, "CACHE_PATH", tmp_path)


def _reload_timeout(monkeypatch, services, forwarded=None):
    """The `timeout` the debounced cache reload sends with `POST /reload`, for a fleet of `services`."""
    monkeypatch.setattr(TASKS, "_push_service_count", lambda _logger=None: services)
    apis = _apis()
    with _with_redis(_LockRedis()), TASKS._forwarded_environment(forwarded or {}):
        TASKS._request_reload_debounced(apis, BROKER, LOGGER)
    apis.send_to_apis.assert_called_once()
    assert apis.send_to_apis.call_args.args[1].startswith("/reload")
    return apis.send_to_apis.call_args.kwargs["timeout"]


@pytest.mark.parametrize("services, read", [(1, 30), (10, 30), (20, 60), (100, 120)])
def test_the_wait_grows_with_the_fleet_when_the_setting_is_unset(monkeypatch, services, read):
    assert _reload_timeout(monkeypatch, services) == (5, read)


@pytest.mark.parametrize("services", [1, 20, 100])
def test_the_forwarded_setting_sets_the_wait(monkeypatch, services):
    assert _reload_timeout(monkeypatch, services, {NAME: "120"}) == (5, 120)


def test_the_setting_never_shortens_the_wait(monkeypatch):
    assert _reload_timeout(monkeypatch, 1, {NAME: "5"}) == (5, 30)
    assert _reload_timeout(monkeypatch, 20, {NAME: "45"}) == (5, 60)


def test_a_forwarded_value_wins_over_the_workers_own(monkeypatch):
    monkeypatch.setenv(NAME, "100")

    assert _reload_timeout(monkeypatch, 1, {NAME: "40"}) == (5, 40)


def test_the_workers_own_value_counts_when_nothing_is_forwarded(monkeypatch):
    monkeypatch.setenv(NAME, "100")

    assert _reload_timeout(monkeypatch, 1) == (5, 100)


@pytest.mark.parametrize("value", ["abc", "", "0", "-1", "30 seconds"])
def test_an_unusable_own_value_is_ignored(monkeypatch, value):
    monkeypatch.setenv(NAME, value)

    assert _reload_timeout(monkeypatch, 20) == (5, 60)


def test_an_own_value_beyond_the_bound_is_capped(monkeypatch):
    monkeypatch.setenv(NAME, "99999")

    assert _reload_timeout(monkeypatch, 1) == (5, 120)


def test_the_reload_lease_outlives_the_widest_reload():
    """A lease that expires while its holder waits for a reload lets a second worker child reload and push at once (see `test_cache_push_timeout`)."""
    from job_env import reload_timeout  # type: ignore

    widest = reload_timeout(10**6, {NAME: "99999"})[1]
    assert TASKS.RELOAD_LOCK_TTL >= 5 + 120 + 5 + widest


def test_execute_job_applies_the_setting_to_the_job_and_to_the_reload(runtime, monkeypatch):  # noqa: F811
    """The reload runs after the job's environment is restored: the value has to be back for it, like `DISABLE_CONFIGURATION_TESTING`."""
    seen = []
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: _apis())
    monkeypatch.setattr(TASKS, "_request_reload_debounced", Mock(side_effect=lambda *_a: seen.append(os.getenv(NAME))))
    TASKS.JobExecutor.return_value.run = Mock(return_value=1)

    with _with_redis(runtime.client):
        TASKS.execute_job(_Self(), {**JOB, "env": {NAME: "90"}})

    assert seen == ["90"]
    assert NAME not in os.environ


def test_an_unlisted_duration_value_cannot_reach_the_reload(runtime, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: _apis())
    monkeypatch.setattr(TASKS, "_request_reload_debounced", Mock(side_effect=lambda *_a: seen.append(os.getenv(NAME))))
    TASKS.JobExecutor.return_value.run = Mock(return_value=1)

    with _with_redis(runtime.client):
        TASKS.execute_job(_Self(), {**JOB, "env": {NAME: "abc"}})

    assert seen == [None]
