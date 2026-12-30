"""The settings the scheduler forwards with a dispatch reach `push-configs` and the reload in the worker.

`DISABLE_CONFIGURATION_TESTING` and `IGNORE_FAIL_SENDING_CONFIG` are documented for the scheduler container, and read in the worker
(`push-configs.py`, and `_request_reload_debounced` for the cache reload). The dispatch carries them in `env`; `execute_job` applies
the recognised ones over the worker's own environment for the run, and drops every other name and every value that is not yes/no.
"""

import os
import sys
from types import ModuleType
from unittest.mock import Mock

import pytest

from test_coldboot_reload_deferral import runtime  # noqa: F401  (fixture)
from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_execute_job_deferral_reason import JOB, _Self
from test_reload_broadcast import _LockRedis, _apis, _with_redis

NAMES = ("DISABLE_CONFIGURATION_TESTING", "IGNORE_FAIL_SENDING_CONFIG")


@pytest.fixture(autouse=True)
def _worker_env(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def _job_sees(monkeypatch, job_data, worker_env=None):
    """What `os.environ` holds when the job runs, and after the run."""
    logger_module = ModuleType("logger")
    logger_module.setup_logger = Mock(return_value=LOGGER)
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setattr(TASKS, "_load_job_config_env", lambda db, logger, *, global_only: {})
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: Mock(add_job_run=Mock(return_value=None)))
    monkeypatch.setattr(TASKS, "_delivery_attempt", lambda *_args: 1)
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: None)
    monkeypatch.setenv("CELERY_BROKER_URL", BROKER)
    for name, value in (worker_env or {}).items():
        monkeypatch.setenv(name, value)

    seen = {}

    def run(_data):
        seen.update({name: os.environ.get(name) for name in (*NAMES, "PATH", "LD_PRELOAD", "DATABASE_URI")})
        return 0

    monkeypatch.setattr(TASKS, "JobExecutor", Mock(return_value=Mock(run=run)))
    path_before = os.environ.get("PATH")
    with _with_redis(_LockRedis()):
        TASKS.execute_job(_Self(), job_data)
    assert os.environ.get("PATH") == path_before
    return seen


@pytest.mark.parametrize("name", NAMES)
def test_a_forwarded_setting_is_what_the_job_reads(monkeypatch, name):
    seen = _job_sees(monkeypatch, {**JOB, "env": {name: "yes"}})

    assert seen[name] == "yes"


@pytest.mark.parametrize("name", NAMES)
def test_a_forwarded_value_wins_over_the_workers_own(monkeypatch, name):
    seen = _job_sees(monkeypatch, {**JOB, "env": {name: "no"}}, worker_env={name: "yes"})

    assert seen[name] == "no"


@pytest.mark.parametrize("name", NAMES)
def test_without_a_forwarded_value_the_workers_own_stays(monkeypatch, name):
    """All-in-one, or an operator who already moved the setting to the worker: the scheduler forwarded nothing."""
    seen = _job_sees(monkeypatch, dict(JOB), worker_env={name: "yes"})

    assert seen[name] == "yes"


def test_the_setting_does_not_outlive_the_run(monkeypatch):
    _job_sees(monkeypatch, {**JOB, "env": {"DISABLE_CONFIGURATION_TESTING": "yes"}})

    assert "DISABLE_CONFIGURATION_TESTING" not in os.environ


def test_no_other_variable_can_be_set_through_the_dispatch(monkeypatch):
    monkeypatch.delenv("LD_PRELOAD", raising=False)
    monkeypatch.setenv("DATABASE_URI", "sqlite:////var/lib/bunkerweb/db.sqlite3")
    env = {"DISABLE_CONFIGURATION_TESTING": "yes", "PATH": "/evil", "LD_PRELOAD": "/x.so", "DATABASE_URI": "sqlite:////tmp/other.db"}

    seen = _job_sees(monkeypatch, {**JOB, "env": env})

    assert seen["DISABLE_CONFIGURATION_TESTING"] == "yes"
    assert seen["PATH"] != "/evil"
    assert seen["LD_PRELOAD"] is None
    assert seen["DATABASE_URI"] == "sqlite:////var/lib/bunkerweb/db.sqlite3"


@pytest.mark.parametrize("value", ["true", "1", "", "yes; x", None, 1, ["yes"]])
def test_a_value_that_is_not_yes_or_no_is_dropped(monkeypatch, value):
    seen = _job_sees(monkeypatch, {**JOB, "env": {"IGNORE_FAIL_SENDING_CONFIG": value}}, worker_env={"IGNORE_FAIL_SENDING_CONFIG": "yes"})

    assert seen["IGNORE_FAIL_SENDING_CONFIG"] == "yes"


@pytest.mark.parametrize("env", ["DISABLE_CONFIGURATION_TESTING=yes", ["DISABLE_CONFIGURATION_TESTING"], 7])
def test_an_env_that_is_not_a_mapping_is_ignored(monkeypatch, env):
    seen = _job_sees(monkeypatch, {**JOB, "env": env})

    assert seen["DISABLE_CONFIGURATION_TESTING"] is None


def _reload_url(env=None):
    """The `test=` of the reload that follows a job, run the way `execute_job` runs it: inside `_forwarded_environment`."""
    apis = _apis()
    with _with_redis(_LockRedis()), TASKS._forwarded_environment(env or {}):
        TASKS._request_reload_debounced(apis, BROKER, LOGGER)
    apis.send_to_apis.assert_called_once()
    return apis.send_to_apis.call_args.args[1]


@pytest.fixture
def cache_root(monkeypatch, tmp_path):
    monkeypatch.setitem(TASKS.cache_publication_lock.__wrapped__.__globals__, "CACHE_PATH", tmp_path)


def test_the_cache_reload_honours_the_forwarded_setting(cache_root):
    assert _reload_url({"DISABLE_CONFIGURATION_TESTING": "yes"}).startswith("/reload?test=no")


def test_the_cache_reload_tests_the_configuration_by_default(cache_root):
    assert _reload_url({}).startswith("/reload?test=yes")


def test_a_forwarded_no_wins_over_the_workers_own_yes_for_the_cache_reload(cache_root, monkeypatch):
    monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", "yes")

    assert _reload_url({"DISABLE_CONFIGURATION_TESTING": "no"}).startswith("/reload?test=yes")


def test_the_cache_reload_keeps_the_workers_own_setting_when_nothing_is_forwarded(cache_root, monkeypatch):
    monkeypatch.setenv("DISABLE_CONFIGURATION_TESTING", "yes")

    assert _reload_url().startswith("/reload?test=no")


def test_the_forwarded_environment_is_given_back(monkeypatch):
    monkeypatch.setenv("IGNORE_FAIL_SENDING_CONFIG", "yes")

    with TASKS._forwarded_environment({"IGNORE_FAIL_SENDING_CONFIG": "no", "DISABLE_CONFIGURATION_TESTING": "yes"}):
        assert os.environ["IGNORE_FAIL_SENDING_CONFIG"] == "no"
    assert os.environ["IGNORE_FAIL_SENDING_CONFIG"] == "yes"
    assert "DISABLE_CONFIGURATION_TESTING" not in os.environ


def test_execute_job_runs_the_cache_reload_with_the_forwarded_setting(runtime, monkeypatch):  # noqa: F811
    """The reload runs after the job's environment is restored; the forwarded value has to be back for it, and only that one."""
    seen = []
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: _apis())
    monkeypatch.setattr(
        TASKS, "_request_reload_debounced", Mock(side_effect=lambda *_a: seen.append((os.getenv("DISABLE_CONFIGURATION_TESTING"), os.getenv("PATH"))))
    )
    TASKS.JobExecutor.return_value.run = Mock(return_value=1)
    path = os.environ["PATH"]

    with _with_redis(runtime.client):
        TASKS.execute_job(_Self(), {**JOB, "env": {"DISABLE_CONFIGURATION_TESTING": "yes", "PATH": "/evil"}})

    assert seen == [("yes", path)]
    assert "DISABLE_CONFIGURATION_TESTING" not in os.environ
