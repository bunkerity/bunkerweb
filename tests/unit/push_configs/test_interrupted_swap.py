"""A swap of a recovery state that stopped between its two renames loses nothing.

`install_set` moves the old state aside as `<key>.old`, then moves the new one into place. A worker that stops between the two
leaves the last complete state in `.old` and no `<key>`; the next full push used to delete it during its cleanup, before it looked
for a confirmed state, and the instance was left with no recovery copy it had had a moment before. The sweep now puts a whole
`.old` back first.
"""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

import instance_state
from test_snapshot_all_kinds import Fleet, _instance, _load, _push_and_confirm, _write


def _interrupted_swap(push, tmp_path, monkeypatch, instance, fleet):
    """The real swap, stopped (the worker dies) right after the old state was moved aside and before the new one took its place."""
    real = Path.replace

    def replace(self, target):
        if self.name.endswith(".new") and not str(target).endswith(".old"):
            raise SystemExit("the worker stopped between the two renames")
        return real(self, target)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "replace", replace)
        with pytest.raises(SystemExit):
            _push_and_confirm(push, tmp_path, fleet, [instance], "new")


def _setup(tmp_path, monkeypatch):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, [instance], "old")
    _interrupted_swap(push, tmp_path, monkeypatch, instance, fleet)
    # The publication set the record of the host pending before it sent anything, so a stop between the renames leaves it pending and the sweep does not bring the older state back (see
    # `test_fix_gen_17_state.py` and the last test below). What these tests pin is the sweep of a swap whose record is PLAIN and names the generation of the `.old` (a host whose record could not be
    # set pending, Option A of `begin_publication`): the record is made plain again here.
    path = instance_state.record_path(push.CONFIRMED_SET_PATH, instance)
    instance_state._write_record(path, instance_state.read_record_checked(path)[0].generation)
    final = push._set_path(instance)
    return push, instance, final, final.with_name(final.name + ".old")


def test_the_swap_really_stops_with_the_last_complete_state_aside_and_no_state_in_place(tmp_path, monkeypatch):
    push, instance, final, old = _setup(tmp_path, monkeypatch)
    assert not final.exists() and old.is_dir(), "the sequence under test: the old state moved aside, the new one not yet in place"
    assert push._confirmed_set(instance) is None


def test_the_next_full_push_puts_the_aside_state_back_before_it_removes_anything(tmp_path, monkeypatch):
    push, instance, final, old = _setup(tmp_path, monkeypatch)
    push._forget_legacy_state()
    state = push._confirmed_set(instance)
    assert state is not None, "the instance still has the recovery copy it had before the swap"
    assert (state / "cache" / "cache.txt").read_text() == "cache-old" and (state / "nginx" / "variables.env").read_text().startswith("nginx-old")
    assert not old.exists() and not final.with_name(final.name + ".new").exists()
    assert any("Put the last confirmed recovery state" in str(call) for call in push.LOGGER.warning.call_args_list)


def test_a_restore_from_a_state_that_is_not_there_is_a_failure_not_an_empty_success(tmp_path, monkeypatch):
    """A restore that read its path before the swap, and runs while the state is aside, must not push nothing and call it done."""
    push, instance, final, old = _setup(tmp_path, monkeypatch)
    push._build_api_caller = Mock(side_effect=AssertionError("nothing may be pushed from a state that is not there"))
    assert push._restore_accepted_files(final, instance) is False
    assert any("not readable" in str(call) for call in push.LOGGER.error.call_args_list)


def test_an_aside_state_beside_a_whole_state_is_removed_as_before(tmp_path, monkeypatch):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "new")
    final = push._set_path(instance)
    _write(final.with_name(final.name + ".old") / "nginx", "variables.env", "older still")
    (final.with_name(final.name + ".old") / "MANIFEST.json").write_text(json.dumps({"kinds": ["nginx"], "identity": push._instance_identity(instance)}))
    push._forget_legacy_state()
    assert not final.with_name(final.name + ".old").exists()
    assert (push._confirmed_set(instance) / "cache" / "cache.txt").read_text() == "cache-new", "the state in place is untouched"


def test_an_incomplete_state_in_place_is_replaced_by_a_whole_aside_one(tmp_path, monkeypatch):
    push, instance, final, old = _setup(tmp_path, monkeypatch)
    _write(final / "nginx", "variables.env", "half a state")  # a final directory with no manifest
    push._forget_legacy_state()
    state = push._confirmed_set(instance)
    assert state is not None and (state / "cache" / "cache.txt").read_text() == "cache-old"


@pytest.mark.parametrize(
    "damage",
    [
        lambda old: (old / "MANIFEST.json").unlink(),
        lambda old: (old / "cache").rename(old / "cache-gone"),
        lambda old: (old / "nginx" / "variables.env").unlink(),
        lambda old: (old / "MANIFEST.json").write_text(json.dumps({"kinds": ["nginx"], "identity": "bw-2|2026-01-01"})),
    ],
    ids=["no manifest", "a listed kind is missing", "no own configuration", "another instance's identity"],
)
def test_an_aside_state_that_is_not_whole_or_not_this_instances_is_never_put_back(tmp_path, monkeypatch, damage):
    push, instance, final, old = _setup(tmp_path, monkeypatch)
    damage(old)
    push._forget_legacy_state()
    assert push._confirmed_set(instance) is None
    assert not final.exists() and not old.exists(), "what is not a whole state of this instance is removed, never given to it"


def test_the_creation_date_of_the_identity_is_still_checked_when_the_state_is_read(tmp_path, monkeypatch):
    """The sweep checks the hostname the directory is for; the registry row's creation date is checked by the reader, as always."""
    push, instance, final, old = _setup(tmp_path, monkeypatch)
    push._forget_legacy_state()
    assert push._confirmed_set(instance) is not None
    assert push._confirmed_set(_instance("bw-1", created="2027-01-01")) is None, "a hostname registered again does not inherit it"


def test_the_sweep_recovers_every_interrupted_swap_not_only_the_first(tmp_path, monkeypatch):
    push = _load(tmp_path)
    instances = [_instance("bw-1"), _instance("bw-2")]
    fleet = Fleet(push, ["bw-1", "bw-2"])
    _push_and_confirm(push, tmp_path, fleet, instances, "old")
    for instance in instances:  # both were moved aside, neither came back
        final = push._set_path(instance)
        final.replace(final.with_name(final.name + ".old"))
    assert instance_state.sweep_root(push.CONFIRMED_SET_PATH) == [push._instance_key("bw-1"), push._instance_key("bw-2")]
    assert all(push._confirmed_set(instance) is not None for instance in instances)


def test_a_swap_that_stopped_while_the_record_was_pending_is_never_put_back(tmp_path, monkeypatch):
    """The record is pending (a publication was in progress when the worker stopped): the older state is not what the instance runs any more, so the sweep restores nothing."""
    push = _load(tmp_path)
    instance = _instance("bw-1")
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, [instance], "old")
    _interrupted_swap(push, tmp_path, monkeypatch, instance, fleet)
    final = push._set_path(instance)
    record = instance_state.read_record_checked(instance_state.record_path(push.CONFIRMED_SET_PATH, instance))[0]
    assert record is not None and record.owner is not None
    assert not final.exists() and final.with_name(final.name + ".old").is_dir()
    assert instance_state.sweep_root(push.CONFIRMED_SET_PATH) == []
    assert not final.exists() and not final.with_name(final.name + ".old").exists()
    assert push._confirmed_set(instance) is None
