"""FIX-GEN-18: what a cache round does to the eligibility record of its hosts (`_begin_round`, `_put_back_accepted_cache`, `_release_round`)."""

from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import Push, _instance, _state
from test_round_state_read_validation import put_back  # noqa: F401

import instance_state


def _owner_of(root, instance):
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    return None if record is None else record.owner


def test_a_put_back_that_was_made_returns_the_record_of_its_round_to_plain_and_a_second_round_can_put_it_back_again(put_back):  # noqa: F811
    root, instance, sent, _victim, _run = put_back
    _state(root, instance, cache="accepted")
    owner = instance_state.Owner()
    TASKS._begin_round([(instance, Mock())], owner, LOGGER)
    assert _owner_of(root, instance) == str(owner)
    assert TASKS._put_back_accepted_cache(instance, Mock(endpoint="http://bw-1:5000"), LOGGER, owner=owner, refused=True) is True
    assert sent, "the cache of the state was sent"
    assert _owner_of(root, instance) is None
    assert instance_state.confirmed_set(root, instance) is not None
    sent.clear()
    again = instance_state.Owner()
    TASKS._begin_round([(instance, Mock())], again, LOGGER)
    assert TASKS._put_back_accepted_cache(instance, Mock(endpoint="http://bw-1:5000"), LOGGER, owner=again, refused=True) is True and sent


def test_a_put_back_that_could_not_be_made_leaves_the_record_pending(put_back, monkeypatch):  # noqa: F811
    root, instance, sent, _victim, _run = put_back
    _state(root, instance, cache="accepted")
    owner = instance_state.Owner()
    TASKS._begin_round([(instance, Mock())], owner, LOGGER)
    monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *a, **k: True)  # the instance reads this worker's own cache directory: nothing is put back
    assert TASKS._put_back_accepted_cache(instance, Mock(endpoint="http://bw-1:5000"), LOGGER, owner=owner) is False
    assert sent == {} and _owner_of(root, instance) == str(owner)
    assert instance_state.confirmed_set(root, instance) is None


def test_a_round_that_does_not_own_the_pending_record_puts_nothing_back_and_says_so(put_back):  # noqa: F811
    root, instance, sent, _victim, _run = put_back
    _state(root, instance, cache="accepted")
    TASKS._begin_round([(instance, Mock())], instance_state.Owner(), LOGGER)  # a round that died
    assert TASKS._put_back_accepted_cache(instance, Mock(endpoint="http://bw-1:5000"), LOGGER, owner=instance_state.Owner()) is False
    assert sent == {} and any("holds no recovery copy of it" in str(call) for call in LOGGER.error.call_args_list)


def test_a_round_whose_lease_refuses_before_the_first_request_releases_its_records_and_keeps_every_older_copy(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    job = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(job.root, instance, cache="old")
    seen = {}

    def refuse(path, endpoint, **kwargs):  # what `send_files` does when the lease check (`before_send`) raises: before the first byte
        seen["pending"] = [_owner_of(job.root, instance) is not None for instance in (one, two)]
        raise TASKS.ReloadLeaseLost("the lock is not ours")

    job.apis.send_files = refuse
    with pytest.raises(TASKS.ReloadLeaseLost):
        job.run()
    assert seen["pending"] == [True, True], "both records were pending BEFORE the send"
    assert [_owner_of(job.root, instance) for instance in (one, two)] == [None, None], "nothing reached an instance: the records are plain again"
    assert job.cache_of(one) == {"job.txt": "old"} and job.cache_of(two) == {"job.txt": "old"}


def test_release_round_returns_only_the_records_that_are_pending_for_that_round(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    job = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(job.root, instance, cache="old")
    mine, theirs = instance_state.Owner(), instance_state.Owner()
    TASKS._begin_round([(one, Mock())], mine, LOGGER)
    TASKS._begin_round([(two, Mock())], theirs, LOGGER)
    TASKS._release_round([(one, Mock()), (two, Mock())], mine, LOGGER)
    assert _owner_of(job.root, one) is None and _owner_of(job.root, two) == str(theirs)


def test_a_host_whose_record_cannot_be_set_pending_before_the_send_is_warned_about_and_still_sent_to(tmp_path, monkeypatch):
    """Option A of the product-owner question: what is sent does not change, the warning names the host."""
    one = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [one])
    _state(job.root, one, cache="old")
    monkeypatch.setattr(TASKS, "begin_publication", lambda *a, **k: False)
    job.run()
    assert job.sent_from, "the cache was sent all the same"
    assert any("bw-1" in str(call) and "out of date before the cache push" in str(call) for call in LOGGER.warning.call_args_list)
