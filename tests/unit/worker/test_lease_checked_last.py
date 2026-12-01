"""The reload lease is verified immediately before the bytes leave, after everything slow (Q3).

Round 21 of the review: the check ran, then the worker asked the database how many services the push covers and `send_files` compressed
the archive, and only then did the request go out. A lease that changed hands in that gap did not stop the send; with one instance and
no recovery copy the candidate cache landed on a disk nothing could put it back on. Now the sizing is done first and `send_files` runs
the check (`before_send`) after it built the archive, so ownership that changes during the preparation means zero uploads.

The doubles come from `test_unknown_is_not_safe.py`: `Round` keeps what is on each instance's disk, its `send_files` runs `before_send`
the way `ApiCaller.send_files` does (after the archive, before anything leaves), and `Broker` is the lock broker.
"""

import pytest

from test_job_cache_recovery import REFUSED, _instance, _state
from test_unknown_is_not_safe import LOCK, TASKS, _go, _publication_held, _record_reload, _round

OTHER = "second-round"


def _taken_over(push):
    push.broker.keys[LOCK] = OTHER


def _assert_nothing_left_and_owed(push, reloads):
    assert push.sent_from == [], "zero uploads"
    assert reloads == [], "and no reload"
    assert push.put_back == [] and push.disk["bw-1"] == {"job.txt": "old"}, "nothing reached the instance, so there is nothing to put back"
    assert push.broker.keys[LOCK] == OTHER, "the other round's lock is not touched"
    assert TASKS.RELOAD_OWED_KEY in push.broker.keys, "the push is owed"
    assert push.leftovers() == []
    assert _publication_held(push) is False


def test_a_lease_taken_over_during_the_service_count_sends_nothing(tmp_path, monkeypatch):
    """The reviewer's regression: the owner is replaced while the worker asks the database how many services the archive covers."""
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    reloads = _record_reload(push)
    monkeypatch.setattr(TASKS, "_push_service_count", lambda logger=None: _taken_over(push) or 1)
    with pytest.raises(TASKS.ReloadLeaseLost, match="taken over"):
        _go(push)
    _assert_nothing_left_and_owed(push, reloads)


def test_a_lease_taken_over_while_the_archive_is_built_sends_nothing(tmp_path, monkeypatch):
    """The same, during the compression: `send_files` builds the archive, THEN runs the check, THEN sends."""
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    reloads = _record_reload(push)
    real = push.apis.send_files

    def build_archive_then_send(path, endpoint, **kwargs):
        _taken_over(push)  # the archive takes long enough for the lock to change hands
        return real(path, endpoint, **kwargs)

    push.apis.send_files = build_archive_then_send
    with pytest.raises(TASKS.ReloadLeaseLost, match="taken over"):
        _go(push)
    _assert_nothing_left_and_owed(push, reloads)


def test_a_broker_that_stops_answering_during_the_preparation_sends_nothing(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    reloads = _record_reload(push)
    monkeypatch.setattr(TASKS, "_push_service_count", lambda logger=None: setattr(push.broker, "down", True) or 1)
    with pytest.raises(TASKS.ReloadLeaseUnverified):
        _go(push)
    assert push.sent_from == [] and reloads == [] and push.put_back == []
    assert TASKS.RELOAD_OWED_KEY in push.broker.keys


def test_the_check_is_the_last_thing_before_the_send_and_the_sizing_comes_first(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    real = TASKS._push_service_count
    monkeypatch.setattr(TASKS, "_push_service_count", lambda logger=None: push.events.append("sizing") or real(logger))
    _go(push)
    send = push.events.index("send")
    assert push.events[send - 1] == "verify", push.events
    assert push.events.index("sizing") < push.events.index("verify", push.events.index("copy")), "sized, then checked"


def test_the_check_runs_once_before_the_first_request_when_there_are_several_instances(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    push = _round(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    _go(push)
    first_send = push.events.index("send")
    assert push.events[:first_send].count("verify") == 1, "one check for the one `send_files` call, which fans out to every instance"
    assert push.events.count("send") == 1


def test_a_put_back_is_sized_before_its_check_and_still_made_when_the_check_fails(tmp_path, monkeypatch):
    """The put-back keeps its rule (sent with a warning even when the check fails); only the order changes: sizing, archive, check, send."""
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = REFUSED
    real_count = TASKS._push_service_count
    calls = []

    def counted(logger=None):
        calls.append(len(push.events))
        if len(calls) == 2:  # the put-back's own sizing: the broker goes away during it
            push.broker.down = True
        return real_count(logger)

    monkeypatch.setattr(TASKS, "_push_service_count", counted)
    with pytest.raises(RuntimeError):
        _go(push)
    assert push.disk["bw-1"] == {"job.txt": "old"}, "a recovery write: made although the check could not pass"
    second_lock = [i for i, event in enumerate(push.events) if event == "lock"][1]
    assert push.events[second_lock + 1] == "verify-down", "the check is the first thing the put-back's hold of the lock does after the sizing"
    assert calls[1] <= second_lock, "sized before the lock was taken (the second hold's own event is not yet in the list)"
