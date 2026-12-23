"""An instance row whose API port is unusable is left out of a cache round, and the round never counts it as delivered (BW-2923)."""

from unittest.mock import Mock

import pytest

import ApiCaller  # type: ignore # noqa: F401  (loaded before any test stubs `logger`)
from jobs import JOB_DEFERRAL_PREFIX
from test_delivery_guarantees import BROKER, LOGGER, TASKS, stub_runtime  # noqa: F401
from test_execute_job_deferral_reason import JOB, _Self
from test_job_cache_recovery import Push, _instance, _state
from test_refused_round_reason import FakeDb
from test_reload_broadcast import _LockRedis, _with_redis


def _row(hostname, port=5000):
    return {"hostname": hostname, "port": port, "https_port": 5443, "listen_https": False, "server_name": "bwapi", "status": "up"}


def _db(monkeypatch, rows):
    db = Mock()
    db.get_instances.return_value = rows
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)


@pytest.fixture(autouse=True)
def _clean_slots():
    TASKS.take_refusal()
    TASKS.take_owed()
    yield
    TASKS.take_refusal()
    TASKS.take_owed()


def test_the_healthy_rows_are_dialled_and_the_bad_one_is_kept_apart(monkeypatch):
    _db(monkeypatch, [_row("bw-bad", "5000x"), _row("bw-1")])
    logger = Mock()

    caller = TASKS._get_apis(logger)

    assert [api.endpoint for api in caller.apis] == ["http://bw-1:5000/"]
    assert [row["hostname"] for row in caller.bw_instances] == ["bw-1"], "rows and callers stay paired"
    assert caller.bw_unusable == ["bw-bad"]
    assert any("bw-bad" in str(call) for call in logger.warning.call_args_list)


def test_when_no_row_is_usable_the_environment_fallback_is_not_used(monkeypatch):
    """The rows are the fleet: dialling a bare name from the environment would send without their port, credential or pin."""
    _db(monkeypatch, [_row("bw-bad", 70000)])
    monkeypatch.setenv("BUNKERWEB_INSTANCES", "bw-bad")

    assert TASKS._get_apis(Mock()) is None


def test_a_failed_read_of_the_rows_is_not_an_empty_fleet(monkeypatch):
    db = Mock()
    db.get_instances.side_effect = RuntimeError("database is gone")
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)
    monkeypatch.setenv("BUNKERWEB_INSTANCES", "bw-1")
    logger = Mock()

    assert TASKS._get_apis(logger) is None
    assert any("database is gone" in str(call) for call in logger.error.call_args_list)


def test_with_every_row_down_the_environment_is_not_dialled(monkeypatch):
    _db(monkeypatch, [{**_row("bw-1"), "status": "down"}])
    monkeypatch.setenv("BUNKERWEB_INSTANCES", "bw-1")

    assert TASKS._get_apis(Mock()) is None


def test_with_no_row_at_all_the_environment_is_the_fleet(monkeypatch):
    _db(monkeypatch, [])
    monkeypatch.setenv("BUNKERWEB_INSTANCES", "bw-1")

    assert [api.endpoint for api in TASKS._get_apis(Mock()).apis] == ["http://bw-1:5000/"]


def _round(tmp_path, monkeypatch, *, unusable, redis, during_send=None):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.apis.bw_unusable = unusable
    push.during_send = during_send
    acks = Mock()
    monkeypatch.setattr(TASKS, "_apply_deferred_acks", acks)
    with _with_redis(redis):
        TASKS._request_reload_debounced(push.apis, BROKER, LOGGER)
    return push, instance, acks


def test_a_round_that_left_a_row_out_serves_the_others_and_settles_nothing(tmp_path, monkeypatch):
    redis = _LockRedis(held={TASKS.RELOAD_OWED_KEY: "older-debt", TASKS.RELOAD_OWED_ATTEMPTS_KEY: 2}, pending_acks={'{"keys": []}'})

    push, instance, acks = _round(tmp_path, monkeypatch, unusable=["bw-bad"], redis=redis)

    assert push.cache_of(instance) == {"job.txt": "new"}, "the healthy instance took the cache and its state follows"
    acks.assert_not_called()
    assert TASKS.RELOAD_OWED_KEY in redis.keys, "the push is still owed to the instance that got nothing"
    assert redis.keys[TASKS.RELOAD_OWED_ATTEMPTS_KEY] == 2, "the retry backoff is kept: the debt was not settled"
    assert TASKS.RELOAD_LOCK_KEY not in redis.keys
    assert TASKS.take_owed() is True
    refusal = TASKS.take_refusal()
    assert "Not reached" in refusal and "bw-bad" in refusal


def test_a_job_that_finished_during_the_round_is_still_carried_to_the_healthy_instances(tmp_path, monkeypatch):
    redis = _LockRedis()
    sends = []

    def another_job():
        sends.append(1)
        if len(sends) == 1:
            redis.set(TASKS.RELOAD_DIRTY_KEY, "1")

    _round(tmp_path, monkeypatch, unusable=["bw-bad"], redis=redis, during_send=another_job)

    assert len(sends) == 2
    assert TASKS.RELOAD_OWED_KEY in redis.keys


def test_a_round_that_reached_every_row_still_settles_the_debt(tmp_path, monkeypatch):
    redis = _LockRedis(held={TASKS.RELOAD_OWED_KEY: "older-debt"})

    _push, _instance_row, acks = _round(tmp_path, monkeypatch, unusable=[], redis=redis)

    acks.assert_called_once()
    assert TASKS.RELOAD_OWED_KEY not in redis.keys
    assert TASKS.take_refusal() is None


def test_the_run_row_of_the_job_says_the_instance_was_not_reached(stub_runtime, tmp_path, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    push.apis.bw_unusable = ["bw-bad"]
    db = FakeDb()
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: push.apis)
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)

    with _with_redis(_LockRedis()):
        TASKS.execute_job(_Self(), dict(JOB, name="bunkernet-cleanup-stats"))

    (row,) = db.rows
    assert row["error"].startswith(JOB_DEFERRAL_PREFIX) and "bw-bad" in row["error"]
