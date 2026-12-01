"""FIX-R49-25 (review round 49, items 1 and 3 of the recovery records).

Item 1: `registered_names` says when it could not list the records (`uncertain`), apart from an observed absence.
Item 3: a record counts as durably pending (or durably gone) only after a successful directory sync; `withdraw` is False, and the host stays unsettled, whenever that is not established.
"""

import errno
import os
from pathlib import Path

import pytest
from test_snapshot_all_kinds import _instance, _load
from test_snapshot_all_kinds import _state as _hand_state


@pytest.fixture
def push(tmp_path):
    module = _load(tmp_path)
    module.CONFIRMED_SET_PATH.mkdir(parents=True)
    yield module


def _eio(*_args, **_kwargs):
    raise OSError(errno.EIO, "injected")


# ── item 1 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_registered_names_reports_a_listing_that_failed(push, monkeypatch):
    state = push.instance_state
    state.ensure_state_root(push.CONFIRMED_SET_PATH)
    state.record_path(push.CONFIRMED_SET_PATH, _instance("BW-1")).write_text('{"generation": "g"}')
    monkeypatch.setattr(state.os, "listdir", _eio)
    uncertain = []
    assert state.registered_names(push.CONFIRMED_SET_PATH, "bw-1", uncertain) == ["bw-1"]
    assert len(uncertain) == 1 and uncertain[0].errno == errno.EIO


def test_registered_names_says_nothing_of_a_directory_that_is_not_there(tmp_path, push):
    uncertain = []
    assert push.instance_state.registered_names(tmp_path / "never-created", "bw-1", uncertain) == ["bw-1"]
    assert uncertain == []


def test_registered_names_still_finds_the_name_a_record_is_filed_under(push):
    state = push.instance_state
    state.ensure_state_root(push.CONFIRMED_SET_PATH)
    state.record_path(push.CONFIRMED_SET_PATH, _instance("BW-1")).write_text('{"generation": "g"}')
    uncertain = []
    assert state.registered_names(push.CONFIRMED_SET_PATH, "bw-1", uncertain) == ["bw-1", "BW-1"] and uncertain == []


# ── item 3 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def _armed_but_not_durably(push, monkeypatch):
    """The reviewer's sequence up to the withdrawal: the pending record was written, its directory sync failed (the host is unarmed), and neither the sync nor the unlink work afterwards."""
    state = push.instance_state
    instance = _instance("bw-1")
    _hand_state(push, instance)
    owner = state.Owner()
    monkeypatch.setattr(state, "_sync_directory", _eio)
    assert state.begin_publication(push.CONFIRMED_SET_PATH, instance, owner) is False
    assert state.unsettled_hosts(owner) == ["bw-1"]
    real = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name.endswith(".gen"):
            raise OSError(errno.EIO, "injected")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    return instance, owner


def test_a_pending_record_that_was_never_synced_is_not_a_withdrawal(push, monkeypatch):
    instance, owner = _armed_but_not_durably(push, monkeypatch)
    state = push.instance_state
    assert state.withdraw(push.CONFIRMED_SET_PATH, instance, owner) is False
    assert state.unsettled_hosts(owner) == ["bw-1"], "the host stays unsettled"


def test_a_pending_record_whose_directory_can_be_synced_now_is_a_withdrawal(push, monkeypatch):
    instance, owner = _armed_but_not_durably(push, monkeypatch)
    state = push.instance_state
    monkeypatch.setattr(state, "_sync_directory", lambda directory: None)  # the sync that vouches for the pending record works this time
    assert state.withdraw(push.CONFIRMED_SET_PATH, instance, owner) is True
    assert state.unsettled_hosts(owner) == []


def test_a_plain_record_that_cannot_be_unlinked_is_still_not_a_withdrawal(push, monkeypatch):
    state = push.instance_state
    instance = _instance("bw-1")
    _hand_state(push, instance)
    real = Path.unlink
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: _eio() if self.name.endswith(".gen") else real(self, *a, **k))
    assert state.withdraw(push.CONFIRMED_SET_PATH, instance, state.Owner()) is False


def test_a_record_that_was_removed_and_synced_is_a_withdrawal(push):
    state = push.instance_state
    instance = _instance("bw-1")
    _hand_state(push, instance)
    owner = state.Owner()
    assert state.withdraw(push.CONFIRMED_SET_PATH, instance, owner) is True
    assert not state.record_path(push.CONFIRMED_SET_PATH, instance).exists() and os.path.isdir(push.CONFIRMED_SET_PATH)
