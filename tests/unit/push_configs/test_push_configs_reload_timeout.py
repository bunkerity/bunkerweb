"""The reload `push-configs` requests waits as long as 1.6's did for the same fleet, and `RELOAD_MIN_TIMEOUT` changes that wait.

Same contract as the worker's cache reload (`tests/unit/worker/test_reload_timeout_setting.py`): `max(30, RELOAD_MIN_TIMEOUT, 3 * services)`
seconds of read budget, the setting capped at 120, the connect budget 5.
"""

from unittest.mock import Mock

import pytest

from test_unconfirmed_reload import PUSH

NAME = "RELOAD_MIN_TIMEOUT"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(NAME, raising=False)
    monkeypatch.delenv("SERVER_NAME", raising=False)
    monkeypatch.setattr(PUSH, "db", None)


def _timeout(monkeypatch, services):
    db = Mock()
    db.get_services.return_value = [{"id": f"svc-{index}"} for index in range(services)]
    monkeypatch.setattr(PUSH, "db", db)
    caller = Mock()
    caller.apis = [Mock(endpoint="http://bw-1:5000")]
    caller.send_to_apis.return_value = (True, {})
    PUSH._trigger_reload(caller)
    caller.send_to_apis.assert_called_once()
    return caller.send_to_apis.call_args.kwargs["timeout"]


@pytest.mark.parametrize("services, read", [(1, 30), (10, 30), (20, 60), (100, 120)])
def test_the_wait_grows_with_the_fleet_when_the_setting_is_unset(monkeypatch, services, read):
    assert _timeout(monkeypatch, services) == (5, read)


@pytest.mark.parametrize("services", [1, 20, 100])
def test_the_setting_sets_the_wait(monkeypatch, services):
    monkeypatch.setenv(NAME, "120")

    assert _timeout(monkeypatch, services) == (5, 120)


def test_the_setting_never_shortens_the_wait(monkeypatch):
    monkeypatch.setenv(NAME, "5")

    assert _timeout(monkeypatch, 1) == (5, 30)


@pytest.mark.parametrize("value", ["abc", "", "0", "-1"])
def test_an_unusable_value_is_ignored(monkeypatch, value):
    monkeypatch.setenv(NAME, value)

    assert _timeout(monkeypatch, 20) == (5, 60)


def test_without_a_database_the_environment_sizes_it(monkeypatch):
    monkeypatch.setenv("SERVER_NAME", " ".join(f"s{index}.example.com" for index in range(20)))
    caller = Mock()
    caller.apis = [Mock(endpoint="http://bw-1:5000")]
    caller.send_to_apis.return_value = (True, {})

    PUSH._trigger_reload(caller)

    assert caller.send_to_apis.call_args.kwargs["timeout"] == (5, 60)


def test_a_database_failure_is_not_a_reload_failure(monkeypatch):
    db = Mock()
    db.get_services.side_effect = RuntimeError("database is locked")
    monkeypatch.setattr(PUSH, "db", db)
    caller = Mock()
    caller.apis = [Mock(endpoint="http://bw-1:5000")]
    answers = {"bw-1": {"status": "success", "msg": "reload successful"}}
    caller.send_to_apis.return_value = (True, answers)

    assert PUSH._trigger_reload(caller) == (True, answers)
    assert caller.send_to_apis.call_args.kwargs["timeout"] == (5, 30)


@pytest.mark.parametrize("value, asked", [(None, "&hot=yes"), ("no", ""), ("yes", "&hot=yes")])
def test_an_apply_is_asked_unless_hot_apply_is_off(monkeypatch, value, asked):
    if value is None:
        monkeypatch.delenv("HOT_APPLY", raising=False)
    else:
        monkeypatch.setenv("HOT_APPLY", value)
    caller = Mock()
    caller.apis = [Mock(endpoint="http://bw-1:5000")]
    caller.send_to_apis.return_value = (True, {"bw-1": {"status": "success", "msg": "settings applied without a reload"}})

    assert PUSH._trigger_reload(caller)[0] is True
    assert caller.send_to_apis.call_args.args[1] == f"/reload?test=yes{asked}&read_timeout=30"
