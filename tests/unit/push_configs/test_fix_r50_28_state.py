"""FIX-R50-28 item 4: the uncertainty of an enumeration is kept apart from the status of the one record that was found.

A destination whose records could not be listed (`registered_names(..., uncertain)`) may be filed under names that were never inspected (`BW-1.gen` for the fallback host `bw-1`). Arming the one
record that WAS found (`bw-1`) settles that name only: the host stays unsettled until an enumeration of it succeeds.
"""

import errno

import pytest
from test_snapshot_all_kinds import _instance, _load


@pytest.fixture
def push(tmp_path):
    module = _load(tmp_path)
    module.CONFIRMED_SET_PATH.mkdir(parents=True)
    yield module


def _plain_record(push, instance):
    state = push.instance_state
    state.ensure_state_root(push.CONFIRMED_SET_PATH)
    state.record_path(push.CONFIRMED_SET_PATH, instance).write_text('{"generation": "g"}')


def test_arming_the_one_record_found_does_not_settle_a_host_whose_names_could_not_be_listed(push):
    state = push.instance_state
    instance = _instance("bw-1")
    _plain_record(push, instance)
    owner = state.Owner()
    state.note_unenumerated(owner, "bw-1")
    assert state.begin_publication(push.CONFIRMED_SET_PATH, instance, owner) is True
    assert state.unsettled_hosts(owner) == ["bw-1"], "BW-1.gen was never inspected"
    assert "bw-1" not in owner.unarmed, "the record that was found was armed"


def test_a_successful_enumeration_settles_it(push):
    state = push.instance_state
    owner = state.Owner()
    state.note_unenumerated(owner, "bw-1")
    state.note_enumerated(owner, "bw-1")
    assert state.unsettled_hosts(owner) == []


def test_a_host_that_is_both_unarmed_and_unenumerated_is_named_once(push):
    state = push.instance_state
    owner = state.Owner()
    owner.unarmed.append("bw-1")
    state.note_unenumerated(owner, "bw-1")
    assert state.unsettled_hosts(owner) == ["bw-1"]
    state.note_enumerated(owner, "bw-1")
    assert state.unsettled_hosts(owner) == ["bw-1"], "its record is still unarmed"


def test_the_settling_of_a_record_never_clears_the_enumeration_of_another_host(push):
    state = push.instance_state
    owner = state.Owner()
    state.note_unenumerated(owner, "bw-1")
    state._settle(owner, _instance("bw-2"))
    assert state.unsettled_hosts(owner) == ["bw-1"]


def test_an_owner_that_is_a_plain_string_is_tolerated(push):
    state = push.instance_state
    state.note_unenumerated("token", "bw-1")
    state.note_enumerated("token", "bw-1")
    assert state.unsettled_hosts("token") == []


def test_the_listing_failure_itself_is_still_reported(push, monkeypatch):
    state = push.instance_state
    monkeypatch.setattr(state.os, "listdir", lambda *a, **k: (_ for _ in ()).throw(OSError(errno.EIO, "injected")))
    uncertain = []
    state.registered_names(push.CONFIRMED_SET_PATH, "bw-1", uncertain)
    assert len(uncertain) == 1
