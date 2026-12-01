"""FIX-ROW-15: the four REQUIRED items of review round 45 (the older recovery state must never stay eligible for a put-back unless the row and the log say so).

Ported to the eligibility record of FIX-GEN-18 (no `<key>.stale` marker any more):

1. A failed installation (`install_set`: the first rename done, the second not) leaves the record of the host pending, never deletes a directory at the state path it did not verify, and
   says so for the host when the record could not be set pending. The sweep never brings an `<key>.old` back beside a pending record.
2. An inspection that failed (a manifest read error, a directory that could not be opened) is not a proven absence: the record is withdrawn and its result is what `forget_cache` returns.
3. A path that changed during a failed rewrite of `forget_cache_in` is never touched, and the host stays pending.
4. The notice of a row with ordinary and at-risk hosts puts the at-risk hosts first and they always fit.
"""

import errno
import os
import shutil
from pathlib import Path

import pytest
from test_promote_kinds_pinned import _pinned_cache, _state
from test_snapshot_all_kinds import _instance, _load

import instance_state

UNMARKED = "its older copy could not be marked as out of date"


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()
    yield
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()


@pytest.fixture
def push(tmp_path):
    module = _load(tmp_path)
    module.CONFIRMED_SET_PATH.mkdir(parents=True)
    return module


def _tree(directory: Path) -> dict:
    return {p.relative_to(directory).as_posix(): (p.read_bytes() if p.is_file() and not p.is_symlink() else None) for p in sorted(directory.rglob("*"))}


def _capture(push, instance) -> Path:
    """A capture that holds the instance's own configuration: the build of its state succeeds up to `install_set`."""
    capture = push.CONFIRMED_SET_PATH / ".capture-test"
    configuration = capture / "nginx" / instance_state.instance_key(instance["hostname"])
    configuration.mkdir(parents=True)
    (configuration / "variables.env").write_text("nginx-new\n")
    (capture / "shared").mkdir()
    return capture


def _second_rename_fails(monkeypatch):
    """`staging.replace(final)` of `install_set` fails: the first rename (the older state aside as `<key>.old`) was done."""
    real = Path.replace

    def replace(self, target):
        if self.name.endswith(".new"):
            raise OSError(errno.EIO, "the second rename failed")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)


def _sweep(push):
    with instance_state.state_lock(push.CONFIRMED_SET_PATH):
        return instance_state.sweep_root(push.CONFIRMED_SET_PATH)


def _keeps_old_aside(push, monkeypatch):
    """`rmtree` of the host push-configs cannot remove `<key>.old`."""
    real = push.rmtree
    monkeypatch.setattr(push, "rmtree", lambda path, **kwargs: None if Path(path).name.endswith(".old") else real(path, **kwargs))


def _record_cannot_be_set_pending(monkeypatch):
    """A record that cannot be written as pending (the pending write is the only one with an owner)."""
    real = instance_state._write_record

    def write(path, generation, owner=None):
        if owner is not None:
            raise OSError(errno.EROFS, "read-only")
        return real(path, generation, owner)

    monkeypatch.setattr(instance_state, "_write_record", write)


def _record_cannot_be_withdrawn(monkeypatch):
    """The plain record cannot be removed: nothing makes the older state ineligible."""
    real = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name.endswith(".gen"):
            raise OSError(errno.EROFS, "read-only")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)


def _pending(root, instance) -> bool:
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    return record is not None and record.owner is not None


# ── item 1: a failed installation ───────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_second_rename_that_fails_leaves_no_older_state_for_the_next_sweep_to_bring_back(push, monkeypatch):
    instance = _instance("bw-1")
    _state(push.CONFIRMED_SET_PATH, instance)
    _second_rename_fails(monkeypatch)
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [instance]
    monkeypatch.undo()
    _sweep(push)
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None, "the older configuration is not eligible again after the sweep"
    line = instance_state.take_notice()
    assert line is not None and UNMARKED not in line and "there is nothing to put back on bw-1" in line, line


def test_a_second_rename_that_fails_and_an_older_state_that_cannot_be_removed_leaves_the_record_pending(push, monkeypatch):
    instance = _instance("bw-1")
    _state(push.CONFIRMED_SET_PATH, instance)
    _second_rename_fails(monkeypatch)
    _keeps_old_aside(push, monkeypatch)
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [instance]
    assert _pending(push.CONFIRMED_SET_PATH, instance), "only `<key>.old` survives: the record is pending"
    real = push.CONFIRMED_SET_PATH / "instances"
    assert any(p.name.endswith(".old") for p in real.iterdir())
    monkeypatch.undo()
    assert _sweep(push) == [], "the sweep does not bring the older state back as current beside a pending record"
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None
    line = instance_state.take_notice()
    assert line is not None and UNMARKED not in line, "the pending record covers it: certain"


def test_a_record_that_cannot_be_set_pending_leaves_the_host_untouched_and_says_so_for_it(push, monkeypatch):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    before = _tree(state)
    _record_cannot_be_set_pending(monkeypatch)
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [instance]
    assert _tree(state) == before, "nothing was attempted on the state"
    line = instance_state.take_notice()
    assert line is not None and UNMARKED in line and "an older state may be put back on bw-1" in line, line
    assert any("bw-1" in str(call.args[0]) and "out of date" in str(call.args[0]) for call in push.LOGGER.warning.call_args_list)


def test_a_directory_at_the_state_path_that_the_cleanup_did_not_verify_is_never_deleted(push, monkeypatch, tmp_path):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)

    def replaced_then_failed(_staging, final, *_args, **_kwargs):
        final.rename(tmp_path / "moved-away")
        final.mkdir()
        (final / "bait.txt").write_text("NOT OURS")
        raise OSError(errno.EIO, "the install failed")

    monkeypatch.setattr(push, "_install_set", replaced_then_failed)
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [instance]
    assert (state / "bait.txt").read_text() == "NOT OURS", "what the cleanup did not build and did not find there before is left alone"
    assert _pending(push.CONFIRMED_SET_PATH, instance)
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None


def test_an_older_state_still_at_the_path_when_the_build_fails_is_left_under_the_pending_record(push):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    capture = push.CONFIRMED_SET_PATH / ".capture-empty"
    capture.mkdir()
    assert push._remember_confirmed_set(capture, [instance]) == [instance]
    assert state.exists(), "the cleanup is housekeeping: nothing older is removed"
    assert _pending(push.CONFIRMED_SET_PATH, instance)
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None, "and the pending record keeps it from being selected"


def test_the_sweep_does_not_bring_an_old_state_back_beside_a_pending_record(push):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    old = state.with_name(state.name + ".old")
    state.rename(old)
    assert instance_state.begin_publication(push.CONFIRMED_SET_PATH, instance, instance_state.Owner())
    assert _sweep(push) == []
    assert not state.exists() and not old.exists()
    assert _pending(push.CONFIRMED_SET_PATH, instance)
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None


def test_the_sweep_still_brings_an_interrupted_swap_back_when_the_record_is_plain_and_names_it(push):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    state.rename(state.with_name(state.name + ".old"))
    assert _sweep(push) == [state.name]
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) == state


# the round: `promote_cache` -> `install_set`


def _promote(root, instance):
    tree, pinned = _pinned_cache(root)
    unmarked, failure = [], []
    try:
        return instance_state.promote_cache(root, instance, pinned, failure=failure, unmarked=unmarked), unmarked
    finally:
        tree.close()


def test_the_round_whose_second_rename_fails_leaves_no_older_state_for_the_sweep(push, monkeypatch):
    instance = _instance("bw-1")
    root = push.CONFIRMED_SET_PATH
    _state(root, instance)
    _second_rename_fails(monkeypatch)
    done, unmarked = _promote(root, instance)
    monkeypatch.undo()
    assert done is False and unmarked == []
    _sweep(push)
    assert instance_state.confirmed_set(root, instance) is None


# ── item 2: an inspection that failed is not a proven absence ──────────────────────────────────────────────────────────────────────────────────


def _manifest_unreadable(monkeypatch, code=errno.EIO):
    real = instance_state.open_regular_read

    def read(path, **kwargs):
        if str(path).endswith("MANIFEST.json"):
            raise OSError(code, "the read failed")
        return real(path, **kwargs)

    monkeypatch.setattr(instance_state, "open_regular_read", read)


def _directory_not_openable(monkeypatch, code=errno.EMFILE):
    real = instance_state.os_open

    def opener(path, flags, *args, **kwargs):
        # The state directory is opened below its parent (`dir_fd`); the `fsync` of the record's directory (`_sync_directory`) is opened by path, and a failure THERE is its own case
        # (`test_fix_gen_19_*`: the host is then not armed), not this one.
        if flags & os.O_DIRECTORY and kwargs.get("dir_fd") is not None:
            raise OSError(code, "too many open files")
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(instance_state, "os_open", opener)


@pytest.mark.parametrize("code", [errno.EIO, errno.EMFILE, errno.EACCES])
def test_a_manifest_that_cannot_be_read_withdraws_the_record_and_is_not_taken_for_absent(tmp_path, monkeypatch, code):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    _manifest_unreadable(monkeypatch, code)
    assert instance_state.forget_cache(root, instance) is True, "the record was withdrawn: certain"
    monkeypatch.undo()
    assert not instance_state.record_path(root, instance).exists()
    assert instance_state.confirmed_set(root, instance) is None, "the older cache is not eligible again once reads recover"


def test_a_manifest_that_cannot_be_read_and_a_record_that_cannot_be_withdrawn_is_not_certain(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    _record_cannot_be_withdrawn(monkeypatch)
    _manifest_unreadable(monkeypatch)
    assert instance_state.forget_cache(root, instance) is False
    monkeypatch.undo()
    assert instance_state.confirmed_set(root, instance) is not None, "still eligible: and the caller says so"


@pytest.mark.parametrize("code", [errno.EMFILE, errno.EIO])
def test_a_directory_that_cannot_be_opened_leaves_the_record_pending_and_is_not_taken_for_absent(tmp_path, monkeypatch, code):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    _directory_not_openable(monkeypatch, code)
    assert instance_state.forget_cache(root, instance) is True, "the record was set pending before the state was opened: certain"
    monkeypatch.undo()
    assert _pending(root, instance)
    assert instance_state.confirmed_set(root, instance) is None


def test_a_directory_that_cannot_be_opened_and_a_record_that_cannot_be_set_pending_is_not_certain(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    _record_cannot_be_set_pending(monkeypatch)
    _directory_not_openable(monkeypatch)
    assert instance_state.forget_cache(root, instance) is False


def test_a_manifest_read_that_raises_past_the_helpers_withdraws_the_record_too(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    monkeypatch.setattr(instance_state, "confirmed_set", lambda *_a, **_k: (_ for _ in ()).throw(OSError(errno.EIO, "boom")))
    assert instance_state.forget_cache(root, instance) is True
    monkeypatch.undo()
    assert not instance_state.record_path(root, instance).exists()


def test_proven_absence_is_certain_and_writes_nothing(tmp_path):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    assert instance_state.forget_cache(root, _instance("bw-1")) is True
    assert not list((root / "instances").iterdir())


def test_a_state_that_names_another_instance_is_observed_not_ours_and_certain(tmp_path):
    root = tmp_path / "accepted"
    mine = _instance("bw-1")
    _state(root, mine)
    other = _instance("bw-1", created="2027-01-01")
    before = _tree(instance_state.set_path(root, mine))
    assert instance_state.forget_cache(root, other) is True
    assert instance_state.confirmed_set(root, mine) is not None, "the record of the state of the same hostname was not touched: it is not the other instance's"
    assert _tree(instance_state.set_path(root, mine)) == before


def test_a_manifest_that_is_not_json_is_observed_and_certain(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    (state / "MANIFEST.json").write_text("{not json")
    assert instance_state.forget_cache(root, instance) is True
    assert instance_state.record_path(root, instance).exists(), "an observed absence changes nothing"
    assert instance_state.confirmed_set(root, instance) is None


def test_a_link_at_the_state_path_is_observed_and_certain(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    moved = tmp_path / "moved"
    shutil.move(state, moved)
    state.symlink_to(moved)
    assert instance_state.forget_cache(root, instance) is True
    assert instance_state.confirmed_set(root, instance) is None
    assert (moved / "MANIFEST.json").is_file(), "what the link points to was not touched"


def test_promote_cache_withdraws_an_instance_whose_manifest_cannot_be_read_and_says_why(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    tree, pinned = _pinned_cache(root)
    failure, unmarked = [], []
    try:
        _manifest_unreadable(monkeypatch)
        assert instance_state.promote_cache(root, instance, pinned, failure=failure, unmarked=unmarked) is False
    finally:
        tree.close()
        monkeypatch.undo()
    assert unmarked == []
    assert len(failure) == 1 and isinstance(failure[0], OSError) and failure[0].errno == errno.EIO
    assert not instance_state.record_path(root, instance).exists()
    assert instance_state.confirmed_set(root, instance) is None


def test_promote_cache_says_so_when_the_manifest_cannot_be_read_and_no_record_can_be_withdrawn(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    _record_cannot_be_withdrawn(monkeypatch)
    tree, pinned = _pinned_cache(root)
    unmarked = []
    try:
        _manifest_unreadable(monkeypatch)
        instance_state.promote_cache(root, instance, pinned, unmarked=unmarked)
    finally:
        tree.close()
        monkeypatch.undo()
    assert unmarked == [True]


def test_promote_cache_of_an_instance_with_no_state_is_unchanged(tmp_path):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    tree, pinned = _pinned_cache(root)
    unmarked, failure = [], []
    try:
        assert instance_state.promote_cache(root, _instance("bw-1"), pinned, failure=failure, unmarked=unmarked) is False
    finally:
        tree.close()
    assert unmarked == [] and failure == []
    assert not any(p.name.endswith(".gen") for p in (root / "instances").iterdir())


# ── item 3: the identity of the path is rechecked after the unlink ──────────────────────────────────────────────────────────────────────────────


def _rewrite_fails(monkeypatch):
    real = os.replace

    def replace(source, destination, *args, **kwargs):
        if os.fspath(destination).endswith("MANIFEST.json"):
            raise OSError(errno.EIO, "the rewrite failed")
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)


def _opened(root, instance):
    return instance_state.open_state(instance_state.confirmed_set(root, instance), instance, pin=True)


def test_a_path_that_changed_during_a_failed_rewrite_is_not_touched_and_the_host_stays_pending(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    other = tmp_path / "swapped-in"
    shutil.copytree(state, other, symlinks=True)
    before = _tree(other)
    manifest = _opened(root, instance)
    assert instance_state.begin_publication(root, instance, instance_state.Owner())  # the caller's step: pending first
    real = os.replace

    def swap_and_fail(source, destination, *args, **kwargs):
        if os.fspath(destination).endswith("MANIFEST.json"):
            state.rename(state.with_name("moved-away"))
            shutil.copytree(other, state, symlinks=True)
            raise OSError(errno.EIO, "the rewrite failed")
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", swap_and_fail)
    try:
        assert instance_state.forget_cache_in(root, instance, manifest) is False
    finally:
        manifest.tree.close()
    monkeypatch.undo()
    assert _tree(state) == before, "the replacement was not touched"
    assert instance_state.confirmed_set(root, instance) is None and _pending(root, instance), "no reader but the publication's own is given a state"


# ── item 4: the at-risk hosts of a row come first and fit ───────────────────────────────────────────────────────────────────────────────────────


def _long(name: str, size: int = 80) -> str:
    return (name + "-" + "x" * size)[:size]


def test_five_ordinary_hosts_and_one_unmarked_host_keep_the_unmarked_host_and_its_consequence():
    ordinary = [(_long(f"ordinary-{n}"), "OSError (ENOSPC)") for n in range(5)]
    risky = _long("unmarked-host-with-a-long-name")
    instance_state.track_unkept_caches([], [*ordinary, (risky, instance_state.unmarked_cause("OSError (ENOSPC)"))])
    line = instance_state.take_notice()
    assert len(line) <= 500
    assert risky in line and "an older cache may be put back on " + risky in line, line
    assert UNMARKED in line
    assert line.index(risky) < line.index("ordinary-0"), "the at-risk hosts come first"


def test_the_full_push_row_puts_the_at_risk_host_first_and_whole():
    hosts = [_instance(_long(f"ordinary-{n}")) for n in range(5)] + [_instance(_long("unmarked-host"))]
    causes = {instance["hostname"]: "OSError (ENOSPC)" for instance in hosts}
    causes[hosts[-1]["hostname"]] = instance_state.unmarked_cause("OSError (ENOSPC)")
    instance_state.note_unkept_copies(hosts, causes)
    line = instance_state.take_notice()
    assert len(line) <= 500
    assert "an older state may be put back on " + hosts[-1]["hostname"] in line, line


def test_at_risk_hosts_that_exceed_the_room_themselves_say_how_many_are_not_named():
    risky = [(_long(f"unmarked-{n}", 100), instance_state.unmarked_cause("OSError (ENOSPC)")) for n in range(8)]
    instance_state.track_unkept_caches([], risky)
    line = instance_state.take_notice()
    assert len(line) <= 500
    assert "an older cache may be put back on" in line and UNMARKED in line
    assert "more" in line, "the hosts that are not named are counted"
    assert line.count(" and ") >= 1


def test_one_unmarked_host_with_the_longest_cause_and_name_still_fits_whole():
    host = "h" * 100
    cause = instance_state.unmarked_cause(
        "the capture held links that leave it or entries that are not regular files: " + ", ".join(f"cache/{'x' * 80}" for _ in range(5))
    )
    instance_state.track_unkept_caches([], [(host, cause)])
    line = instance_state.take_notice()
    assert len(line) <= 500
    assert (
        f"({cause}). If a later reload is refused, an older cache may be put back on h" in line
    ), "the summary, the cause with its sentence and the consequence are whole"
    assert UNMARKED in line


def test_a_row_with_only_ordinary_hosts_is_byte_identical():
    instance_state.track_unkept_caches([], [(f"bw-{n}", "OSError (ENOSPC)") for n in range(3)])
    assert instance_state.take_notice() == (
        "The cache was applied, but the recovery copy of bw-0, bw-1, bw-2 could not be updated with it (OSError (ENOSPC)). "
        "If a later reload is refused, the cache cannot be put back on bw-0, bw-1, bw-2 until the next successful push"
    )


def test_a_row_with_only_at_risk_hosts_that_fits_is_byte_identical_to_the_usual_sentence():
    cause = instance_state.unmarked_cause("OSError (ENOSPC)")
    instance_state.track_unkept_caches([], [("bw-1", cause)])
    assert instance_state.take_notice() == (
        f"The cache was applied, but the recovery copy of bw-1 could not be updated with it ({cause}). If a later reload is refused, an older cache may be put back on bw-1"
    )


# ── the failure points that are not an OSError ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_full_push_build_that_fails_with_an_unexpected_exception_leaves_the_older_state_ineligible(push, monkeypatch):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)

    def broken(*_args, **_kwargs):
        raise KeyError("not an OSError or a ValueError")

    monkeypatch.setattr(push, "_install_set", broken)
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [instance]
    assert state.exists() and _pending(push.CONFIRMED_SET_PATH, instance)
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None
    line = instance_state.take_notice()
    assert line is not None and "KeyError" in line, line


def test_promote_cache_that_fails_with_an_unexpected_exception_invalidates_the_older_cache(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    monkeypatch.setattr(instance_state, "install_set", lambda *_a, **_k: (_ for _ in ()).throw(KeyError("boom")))
    tree, pinned = _pinned_cache(root)
    failure = []
    try:
        assert instance_state.promote_cache(root, instance, pinned, failure=failure) is False
    finally:
        tree.close()
    assert len(failure) == 1 and isinstance(failure[0], KeyError)
    manifest = instance_state.read_manifest(state)
    assert "cache" not in manifest["kinds"] and "cache" in manifest["not_held"]
