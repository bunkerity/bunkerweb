"""The reload lock belongs to the round that took it: renewed while that round works, released only by its token.

The lock held a bare "1" for 300 s, nothing renewed it, and the round deleted it unconditionally. A round that outlived its TTL (the
cache publication lock alone can be waited for 600 s) was joined by a second one, and the first round's release deleted the SECOND
round's lock, letting a third in. Now the value is a token, a thread renews the TTL every third of it, every step that touches an
instance first checks the lease, and the release is a compare-and-delete in one script. `_LockRedis.eval` mirrors the four scripts of
`tasks.py` line for line (the Lua itself is pinned by its text below: nothing here runs a Redis server).
"""

import time
from unittest.mock import Mock

import pytest

from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_reload_broadcast import _LockRedis, _apis, _with_redis

LOCK = TASKS.RELOAD_LOCK_KEY


def _run(client, apis, **kwargs):
    with _with_redis(client):
        TASKS._request_reload_debounced(apis, BROKER, LOGGER)


def test_the_lock_holds_a_token_not_a_bare_flag():
    client = _LockRedis()
    seen = []
    apis = _apis()
    apis.send_files = lambda *a, **k: seen.append(client.keys.get(LOCK)) or True
    _run(client, apis)
    assert seen and seen[0] not in (None, "1") and len(seen[0]) >= 16


def test_a_round_whose_lease_was_taken_over_stops_before_it_reloads_and_never_releases_the_others_lock():
    """The reviewer's sequence: the lease expires under a round that is still working and a second round takes the lock."""
    client = _LockRedis()
    apis = _apis()
    apis.send_files = lambda *a, **k: client.keys.__setitem__(LOCK, "second-round") or True
    with pytest.raises(TASKS.ReloadLeaseLost, match="taken over"):
        _run(client, apis)
    apis.send_to_apis.assert_not_called()
    assert client.keys.get(LOCK) == "second-round", "the first round's release does not delete the second round's lock"
    assert TASKS.RELOAD_OWED_KEY in client.keys, "its push is owed: the next job sends and confirms it"


def test_a_round_that_lost_its_lease_while_it_waited_sends_nothing(monkeypatch):
    """The lease can go while the round waits for the publication lock: the first thing it does to an instance is checked."""
    client = _LockRedis()
    apis = _apis()

    def targets(_apis):
        client.keys[LOCK] = "second-round"  # taken over after the lock was won, before anything is sent
        return []

    uploads = []
    checked = apis.send_files.side_effect
    # `send_files` is entered, builds its archive and runs the check; an upload is what happens after that, and it never does
    apis.send_files.side_effect = lambda *a, **k: (checked(*a, **k), uploads.append(a))[1]
    monkeypatch.setattr(TASKS, "_recovery_targets", targets)
    with pytest.raises(TASKS.ReloadLeaseLost):
        _run(client, apis)
    assert uploads == []
    apis.send_to_apis.assert_not_called()
    assert client.keys[LOCK] == "second-round"


def test_a_round_that_finds_its_lock_gone_at_the_end_reports_it_and_does_not_release_anyone_elses():
    client = _LockRedis()
    apis = _apis()
    real = apis.send_to_apis

    def reload(*args, **kwargs):  # the lease is taken over while the reload runs: the next check is the release itself
        client.keys[LOCK] = "second-round"
        return real(*args, **kwargs)

    apis.send_to_apis = reload
    logger = Mock()  # a Mock of its own: patching an attribute of the shared LOGGER mock deletes it on undo (pytest 9)
    with _with_redis(client):
        TASKS._request_reload_debounced(apis, BROKER, logger)
    assert client.keys[LOCK] == "second-round"
    assert any("no longer this round's" in str(call) for call in logger.error.call_args_list), logger.error.call_args_list
    assert TASKS.RELOAD_OWED_KEY in client.keys


def test_the_lease_is_renewed_while_the_round_works_longer_than_a_beat(monkeypatch):
    monkeypatch.setattr(TASKS, "RELOAD_LOCK_RENEW_EVERY", 0.05)
    client = _LockRedis()
    apis = _apis()
    seen = []

    def slow_send(*a, **k):
        before = len(client.extensions)
        time.sleep(0.4)
        seen.append(len(client.extensions) - before)
        return True

    apis.send_files = slow_send
    _run(client, apis)
    assert seen[0] >= 3, f"renewed {seen[0]} times in 0.4 s at a 0.05 s beat"
    time.sleep(0.15)
    settled = len(client.extensions)
    time.sleep(0.15)
    assert len(client.extensions) == settled, "the renewal stops with the round"


# (A put-back that finds the lease lost used to stop the round before the next instance; the next instance then kept the refused cache
# on its disk. It is now a recovery write fenced by the publication lock: see test_unknown_is_not_safe.py, which holds that sequence.)


def test_the_scripts_compare_the_token_before_they_act():
    """Pinned by text: the fake mirrors them, a Redis server would be needed to run them."""
    for script in (TASKS.RELEASE_IF_CLEAN, TASKS.EXTEND_IF_OWNER, TASKS.RELEASE_IF_OWNER):
        assert "if redis.call('get', KEYS[1]) ~= ARGV[1] then return" in script
    assert "return -1" in TASKS.RELEASE_IF_CLEAN.splitlines()[1]
    assert "redis.call('expire', KEYS[1], ARGV[2])" in TASKS.EXTEND_IF_OWNER
    assert TASKS.RELOAD_LOCK_RENEW_EVERY * 3 == TASKS.RELOAD_LOCK_TTL, "two beats can be missed before the lease could expire"
