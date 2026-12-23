"""FIX-GEN-18: the eligibility record (`<key>.gen`) of FIX-GEN-17, pinned directly.

The truth table of what makes a state eligible, the atomic write of a record, what each put-back of a full push does to the record of its host (and what a run that does not own the
record sees), the sweep's rule for a `<key>.old`, and the record temporaries.
"""

import errno
import json
import os
import time
from pathlib import Path

import pytest
from test_promote_kinds_pinned import _state
from test_snapshot_all_kinds import OK, _caller, _instance, _load, _record_pushes
from test_snapshot_all_kinds import _state as _hand_state

import instance_state


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()
    yield
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()


def _record(root, instance):
    return instance_state.read_record_checked(instance_state.record_path(root, instance))[0]


# ── the truth table of `_eligible` ──────────────────────────────────────────────────────────────────────────────────────────────────────────────


def _no_record(root, instance, state):
    instance_state.withdraw(root, instance)


def _other_generation(root, instance, state):
    instance_state._write_record(instance_state.record_path(root, instance), "f" * 32)


def _pending_for_someone(root, instance, state):
    assert instance_state.begin_publication(root, instance, instance_state.Owner("a" * 32))


def _manifest_without_generation(root, instance, state):
    manifest = json.loads((state / "MANIFEST.json").read_text())
    del manifest["generation"]
    (state / "MANIFEST.json").write_text(json.dumps(manifest))


def _unparsable_record(root, instance, state):
    instance_state.record_path(root, instance).write_text("{not json")


def _record_without_a_generation(root, instance, state):
    instance_state.record_path(root, instance).write_text(json.dumps({"owner": "x"}))


@pytest.mark.parametrize(
    "damage",
    [_no_record, _other_generation, _pending_for_someone, _manifest_without_generation, _unparsable_record, _record_without_a_generation],
    ids=[
        "no record",
        "another generation",
        "pending for another run",
        "manifest without a generation",
        "record that is not json",
        "record without a generation",
    ],
)
def test_a_state_is_eligible_for_no_reader_unless_the_record_names_its_generation(tmp_path, damage):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    assert instance_state.confirmed_set(root, instance) == state, "control: the plain record the install wrote names it"
    damage(root, instance, state)
    stranger = instance_state.Owner("b" * 32)
    assert instance_state.confirmed_set(root, instance) is None
    assert instance_state.confirmed_set(root, instance, owner=stranger) is None
    assert instance_state.open_state(state, instance) is None and instance_state.open_state(state, instance, pin=True, owner=stranger) is None
    assert instance_state.state_stamp(root, instance) is None and not instance_state.holds_cache(root, instance)


def test_a_state_pending_for_a_run_is_eligible_for_that_run_only(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    owner = instance_state.Owner()
    assert instance_state.begin_publication(root, instance, owner)
    assert instance_state.confirmed_set(root, instance) is None and instance_state.confirmed_set(root, instance, owner=instance_state.Owner()) is None
    assert instance_state.confirmed_set(root, instance, owner=owner) == state
    assert instance_state.state_stamp(root, instance, owner=owner) is not None and instance_state.holds_cache(root, instance, owner=owner)
    assert not instance_state.restore_eligible(root, instance, instance_state.Owner()), "only the owner returns it to plain"
    assert instance_state.restore_eligible(root, instance, owner) and instance_state.confirmed_set(root, instance) == state


def test_a_record_that_cannot_be_read_selects_nothing_and_is_told_from_an_absence(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    real = instance_state.open_regular_read

    def read(path, **kwargs):
        if str(path).endswith(".gen"):
            raise OSError(errno.EIO, "the read failed")
        return real(path, **kwargs)

    monkeypatch.setattr(instance_state, "open_regular_read", read)
    uncertain = []
    assert instance_state.confirmed_set(root, instance, uncertain) is None
    assert [exc.errno for exc in uncertain] == [errno.EIO]
    with pytest.raises(OSError):
        instance_state.state_stamp(root, instance)
    monkeypatch.undo()
    uncertain = []
    instance_state.withdraw(root, instance)
    assert instance_state.confirmed_set(root, instance, uncertain) is None and uncertain == [], "no record is an observed absence"


# ── the record is written atomically ────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_record_is_written_through_an_exclusive_temporary_synced_and_renamed_and_its_directory_synced(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    path = instance_state.record_path(root, _instance("bw-1"))
    events = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (events.append(("fsync", os.path.isdir(f"/proc/self/fd/{fd}"))), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b, *x, **k: (events.append(("replace", Path(a).name.endswith(".tmp"))), real_replace(a, b, *x, **k))[1])
    instance_state._write_record(path, "a" * 32, "owner")
    assert events == [("fsync", False), ("replace", True), ("fsync", True)], "the file is synced, then renamed, then its directory is synced"
    assert json.loads(path.read_text()) == {"generation": "a" * 32, "owner": "owner"}


def test_a_record_temporary_that_already_exists_is_never_followed_or_reused(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    path = instance_state.record_path(root, _instance("bw-1"))
    victim = tmp_path / "victim.txt"
    victim.write_text("PRECIOUS")
    monkeypatch.setattr(instance_state, "uuid4", lambda: type("U", (), {"hex": "0" * 32})())
    path.with_name(path.name + "." + "0" * 32 + ".tmp").symlink_to(victim)
    with pytest.raises(OSError):
        instance_state._write_record(path, "a" * 32)
    assert victim.read_text() == "PRECIOUS" and not path.exists()


# ── what each put-back of a full push does to the record of its host ──────────────────────────────────────────────────────────────────────────


def _armed(tmp_path, hosts=("bw-1",)):
    """A loaded `push-configs`, the hand-made states of `hosts` (plain records), this run's owner and every host set pending for it."""
    push = _load(tmp_path)
    seen = _record_pushes(push)
    instances = [_instance(host) for host in hosts]
    states = {instance["hostname"]: _hand_state(push, instance) for instance in instances}
    owner = instance_state.Owner()
    push._PUBLICATION_OWNER = owner
    push._begin_publications(instances, owner)
    for instance in instances:
        assert _record(push.CONFIRMED_SET_PATH, instance).owner == str(owner), "pending before anything is sent"
    return push, instances, states, owner, seen


def _owner_of(push, instance):
    return _record(push.CONFIRMED_SET_PATH, instance).owner


def test_a_refused_reload_whose_put_back_was_confirmed_returns_the_record_to_plain(tmp_path):
    push, [instance], states, _owner, _seen = _armed(tmp_path)
    push._trigger_reload = lambda caller: (True, {"bw-1": OK})
    assert push._restore_from_snapshots(states, [instance]) == []
    assert (
        _owner_of(push, instance) is None and push._confirmed_set(instance) is not None
    ), "the put-back state is again the last working one: a second refused reload puts it back again"


def test_a_put_back_whose_reload_was_not_confirmed_leaves_the_record_pending(tmp_path):
    push, [instance], states, _owner, _seen = _armed(tmp_path)
    push._trigger_reload = lambda caller: (False, {"bw-1": {"status": "error", "msg": "config check failed"}})
    assert push._restore_from_snapshots(states, [instance]) == [instance]
    assert _owner_of(push, instance) is not None and push._confirmed_set(instance) is None


def test_a_put_back_that_was_not_made_leaves_the_record_pending_for_every_path(tmp_path):
    push, instances, states, _owner, _seen = _armed(tmp_path, ("bw-1", "bw-2"))
    push._push_configs = lambda hosts, source: False  # nothing can be put back
    caller = _caller(["bw-1", "bw-2"])
    deferred = {"bw-1": {"status": "error", "msg": "reload not attempted: nginx -t did not finish inside the 25s budget"}}
    deferred["bw-2"] = deferred["bw-1"]
    push._trigger_reload = lambda c: (True, {"bw-1": OK, "bw-2": OK})
    assert push._restore_from_snapshots(states, instances) == instances
    assert push._restore_deferred_hosts(states, caller, instances, deferred) is False
    assert push._undo_partial_push(states, instances) == instances
    assert [_owner_of(push, instance) is not None for instance in instances] == [True, True]


def test_a_deferred_put_back_keeps_the_record_pending_and_an_undo_with_nothing_uploaded_releases_it(tmp_path):
    push, instances, states, _owner, _seen = _armed(tmp_path, ("bw-1", "bw-2"))
    caller = _caller(["bw-1", "bw-2"])
    deferred = {"bw-1": {"status": "error", "msg": "reload not attempted: nginx -t did not finish inside the 25s budget"}, "bw-2": OK}
    assert push._restore_deferred_hosts(states, caller, instances, deferred) is True
    assert _owner_of(push, instances[0]) is not None, "bw-1 did not run this reload, but a manual one may have loaded the candidate"
    assert _owner_of(push, instances[1]) is not None, "bw-2 reloaded the candidate: its old generation is not what it runs, the record stays pending"
    assert push._undo_partial_push(states, [instances[1]]) == []
    assert _owner_of(push, instances[1]) is None, "nothing was uploaded in this run: the put-back state is what bw-2 runs"


def test_a_second_unrelated_run_that_meets_a_pending_record_puts_nothing_back_and_says_so(tmp_path):
    push, [instance], _states, _owner, seen = _armed(tmp_path)
    push._PUBLICATION_OWNER = instance_state.Owner()  # another run
    push.LOGGER.reset_mock()
    states = push._recovery_states([instance])
    assert states == {}, "no state for a run that does not own the record"
    assert any("holds no recovery copy of bw-1" in str(call) for call in push.LOGGER.warning.call_args_list)
    push._trigger_reload = lambda caller: (True, {"bw-1": OK})
    push.LOGGER.reset_mock()
    assert push._restore_from_snapshots(states, [instance]) == [instance]
    assert any("bw-1 refused the reload and this worker holds no recovery copy" in str(call) for call in push.LOGGER.error.call_args_list)
    assert seen == [], "nothing was sent"
    assert _owner_of(push, instance) is not None, "the record of the dead run is not touched by a run that does not own it"


def test_a_host_whose_record_cannot_be_set_pending_is_warned_about_and_the_others_still_are(tmp_path, monkeypatch):
    push = _load(tmp_path)
    instances = [_instance("bw-1"), _instance("bw-2")]
    for instance in instances:
        _hand_state(push, instance)
    real = instance_state.begin_publication
    monkeypatch.setattr(
        instance_state, "begin_publication", lambda root, instance, owner: False if instance["hostname"] == "bw-1" else real(root, instance, owner)
    )
    push._begin_publications(instances, instance_state.Owner())
    assert any("bw-1" in str(call) and "out of date before the push" in str(call) for call in push.LOGGER.warning.call_args_list)
    assert _owner_of(push, instances[0]) is None and _owner_of(push, instances[1]) is not None


# ── the sweep decides a `<key>.old` by the record ───────────────────────────────────────────────────────────────────────────────────────────────


def _aside(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    old = state.with_name(state.name + ".old")
    state.rename(old)
    return root, instance, state, old


def test_the_sweep_restores_an_old_directory_only_when_a_plain_record_names_its_generation(tmp_path):
    root, instance, state, old = _aside(tmp_path)
    assert instance_state.sweep_root(root) == [state.name] and instance_state.confirmed_set(root, instance) == state


@pytest.mark.parametrize("record", ["none", "other generation", "pending"])
def test_the_sweep_restores_nothing_and_removes_the_old_directory_when_the_record_does_not_name_it(tmp_path, record):
    root, instance, state, old = _aside(tmp_path)
    path = instance_state.record_path(root, instance)
    if record == "none":
        path.unlink()
    elif record == "other generation":
        instance_state._write_record(path, "e" * 32)
    else:
        assert instance_state.begin_publication(root, instance, instance_state.Owner())
    assert instance_state.sweep_root(root) == []
    assert not state.exists() and not old.exists() and instance_state.confirmed_set(root, instance) is None
    assert (record == "none") != path.exists(), "the record is never removed by the sweep"


def test_the_sweep_keeps_both_directories_and_names_the_host_when_its_record_cannot_be_read(tmp_path, monkeypatch):
    root, instance, state, old = _aside(tmp_path)
    real = instance_state.open_regular_read
    monkeypatch.setattr(
        instance_state, "open_regular_read", lambda path, **k: (_ for _ in ()).throw(OSError(errno.EIO, "x")) if str(path).endswith(".gen") else real(path, **k)
    )
    unreadable = []
    assert instance_state.sweep_root(root, unreadable) == []
    assert old.is_dir() and unreadable == [state.name]


def test_a_record_temporary_younger_than_an_hour_is_kept_by_the_sweep_and_an_older_one_goes(tmp_path):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    young = root / "instances" / ("bw-1.gen." + "1" * 32 + ".tmp")
    old = root / "instances" / ("bw-2.gen." + "2" * 32 + ".tmp")
    for path in (young, old):
        path.write_text("{}")
    past = time.time() - 2 * 3600
    os.utime(old, (past, past))
    other = root / "instances" / "stray.tmp"
    other.write_text("x")
    instance_state.sweep_root(root)
    assert young.exists() and not old.exists() and not other.exists()
