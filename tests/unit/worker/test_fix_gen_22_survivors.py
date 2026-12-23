"""FIX-GEN-22: tests added for the mutants of rounds 19 to 21 that survived (a directory `fsync` failure, and the two call sites that put a cache back with no reload requested).

What a directory `fsync` failure leads to, per caller (`instance_state._sync_directory`): `begin_publication` -> unarmed, `install_set` -> `NotInService`, `restore_eligible` -> False,
`withdraw` -> False. A put-back after a round that requested no reload (a failed send, a lease lost before `/reload`) leaves the record pending: a manual reload through the API
or the UI may have loaded what was sent (BW-2829).
"""

import errno
import os
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_fix_gen_20_round import _armed_round, _owner_of
from test_job_cache_recovery import Push, _instance, _state
from test_round_state_read_validation import put_back  # noqa: F401

import instance_state


def _eio(*_args, **_kwargs):
    raise OSError(errno.EIO, "injected")


def test_sync_directory_does_not_swallow_a_failing_fsync(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "fsync", _eio)
    with pytest.raises(OSError):
        instance_state._sync_directory(tmp_path)


def test_a_pending_record_whose_directory_cannot_be_synced_leaves_the_host_unarmed(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    _state(tmp_path / "accepted", instance)
    monkeypatch.setattr(instance_state, "_sync_directory", _eio)
    owner = instance_state.Owner()
    assert instance_state.begin_publication(tmp_path / "accepted", instance, owner) is False
    assert owner.unarmed == ["bw-1"] and instance_state.unsettled_hosts(owner) == ["bw-1"]


def test_the_record_of_a_new_generation_whose_directory_cannot_be_synced_is_not_in_service(tmp_path, monkeypatch):
    monkeypatch.setattr(instance_state, "_sync_directory", _eio)
    with pytest.raises(instance_state.NotInService):
        _state(tmp_path / "accepted", _instance("bw-1"))


def test_a_release_whose_directory_cannot_be_synced_is_not_claimed(tmp_path, monkeypatch):
    root, instance, owner = tmp_path / "accepted", _instance("bw-1"), instance_state.Owner()
    _state(root, instance)
    assert instance_state.begin_publication(root, instance, owner) is True
    monkeypatch.setattr(instance_state, "_sync_directory", _eio)
    assert instance_state.restore_eligible(root, instance, owner) is False


def test_a_withdrawal_whose_directory_cannot_be_synced_is_not_claimed(tmp_path, monkeypatch):
    root, instance = tmp_path / "accepted", _instance("bw-1")
    _state(root, instance)
    monkeypatch.setattr(instance_state, "_sync_directory", _eio)
    assert instance_state.withdraw(root, instance, instance_state.Owner()) is False


def test_a_stand_down_after_the_lease_was_lost_puts_the_cache_back_and_keeps_the_record_pending(put_back):  # noqa: F811
    root, instance, sent, owner, api = _armed_round(put_back)
    TASKS._stand_down_after_send(TASKS.ReloadLeaseLost("not mine"), Mock(apis=[api]), [(instance, api)], None, None, LOGGER, {}, owner)
    assert sent and _owner_of(root, instance) == str(owner), "a manual reload may have loaded the cache: the disk is repaired, the record stays pending"


def test_a_round_whose_send_failed_keeps_the_record_it_put_back_pending(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *a, **k: False)
    monkeypatch.setattr(TASKS, "_caller_for", lambda api: Mock(send_files=lambda *a, **k: True))
    push.apis.send_files = lambda *a, **k: False
    with pytest.raises(RuntimeError):
        push.run()
    assert push.record_pending(instance), "what arrived may have been loaded by a manual reload: the put-back alone proves nothing"
    assert push.state(instance) is None and push.cache_on_disk(instance) == {"job.txt": "old"}
