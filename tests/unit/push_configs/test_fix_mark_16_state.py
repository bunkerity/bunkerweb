"""FIX-MARK-16 (review round 46), ported to the eligibility record of FIX-GEN-17: pending BEFORE updating a state, the record of the new generation LAST.

The rule the whole module pins: once a worker starts to change the recovery state of a host (a full push's install, a round's promotion, a `forget_cache`), the record of the host is
pending (`begin_publication`), and it is replaced by a plain record naming the new generation only as the very last step of an update that succeeded and was verified whole. Whatever
happens in between (any exception type, a failed read, a failed rename, a path swap, a kill) leaves the record pending, so no OLDER state is eligible for a put-back, and no cleanup has to
succeed for that to hold. The `<key>.stale` marker of that design is gone; the tests of what only a marker did (a marker that cannot be written or removed, a marker read before the
manifest) were ported to the record or deleted: see `proofs/FIX-GEN-18/progress.md`.
"""

import json
import errno
import gc
import resource
import shutil
import sys
from pathlib import Path

import pytest
from test_promote_kinds_pinned import _pinned_cache, _state
from test_snapshot_all_kinds import _instance, _load

import instance_state


def _raise_descriptor_limit() -> None:
    """A kill at a `close` skips that close, as a real kill would: every such run leaves one descriptor open until the interpreter ends. Over a whole directory that passes the soft limit of a container
    (1024), and `_open_below_trusted_parent` then answers None for an `EMFILE`. The soft limit goes up to what the container allows, for this process."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    wanted = 65536 if hard == resource.RLIM_INFINITY else min(hard, 65536)
    if soft != resource.RLIM_INFINITY and soft < wanted:
        resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, hard))


_raise_descriptor_limit()

UNMARKED = "its older copy could not be marked as out of date"
NOT_IN_SERVICE = "its new copy could not be put in service"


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


def _capture(push, instance) -> Path:
    """A capture that holds the instance's own configuration: the build of its state succeeds up to `install_set`."""
    capture = push.CONFIRMED_SET_PATH / ".capture-test"
    configuration = capture / "nginx" / instance_state.instance_key(instance["hostname"])
    configuration.mkdir(parents=True)
    (configuration / "variables.env").write_text("nginx-new\n")
    (capture / "shared").mkdir()
    return capture


def _sweep(push, **kwargs):
    with instance_state.state_lock(push.CONFIRMED_SET_PATH):
        return instance_state.sweep_root(push.CONFIRMED_SET_PATH, **kwargs)


def _pending(record: Path) -> bool:
    """Whether the record at `record` exists and is pending (names an owner). Reads the file by hand: it runs inside the profile hook of `_Killed`."""
    try:
        return bool(json.loads(record.read_text()).get("owner"))
    except (OSError, ValueError):
        return False


def _owner_of(root, instance):
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    return None if record is None else record.owner


def _manifest_unreadable(monkeypatch, suffix: str, times: int | None = None):
    """A manifest whose name ends with `suffix` cannot be read (`EIO`), for the first `times` reads (every read when None)."""
    real = instance_state.open_regular_read
    seen = []

    def read(path, **kwargs):
        if str(path).endswith(suffix) and (times is None or len(seen) < times):
            seen.append(path)
            raise OSError(errno.EIO, "the read failed")
        return real(path, **kwargs)

    monkeypatch.setattr(instance_state, "open_regular_read", read)
    return seen


# ── round 46, item at `push-configs.py:1022`: the cleanup carries no safety, and an error in it never stops the loop ─────────────────────────────────


def test_an_error_while_cleaning_up_one_host_never_stops_the_loop_over_the_others(push, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    _state(push.CONFIRMED_SET_PATH, one)
    _state(push.CONFIRMED_SET_PATH, two)
    capture = push.CONFIRMED_SET_PATH / ".capture-test"
    for instance in (one, two):
        configuration = capture / "nginx" / instance_state.instance_key(instance["hostname"])
        configuration.mkdir(parents=True)
        (configuration / "variables.env").write_text("nginx-new\n")
    (capture / "shared").mkdir()
    real_install = push._install_set

    def install(staging, final, instance, *args, **kwargs):
        if instance["hostname"] == "bw-1":
            raise OSError(errno.EIO, "the install failed")
        return real_install(staging, final, instance, *args, **kwargs)

    monkeypatch.setattr(push, "_install_set", install)
    real_exists = Path.exists
    monkeypatch.setattr(
        Path, "exists", lambda self, **kw: (_ for _ in ()).throw(OSError(errno.EIO, "EIO")) if self.name.endswith(".old") else real_exists(self, **kw)
    )
    assert push._remember_confirmed_set(capture, [one, two]) == [one]
    monkeypatch.undo()
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, one) is None, "the host whose installation failed is not eligible"
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, two) is not None, "the next host was still promoted"


def test_a_directory_swapped_in_at_the_state_path_during_a_failed_install_is_never_deleted_and_the_host_is_not_eligible(push, monkeypatch, tmp_path):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)

    def replaced_then_failed(_staging, final, *_args, **_kwargs):
        final.rename(tmp_path / "moved-away")
        final.mkdir()
        (final / "bait.txt").write_text("NOT OURS")
        raise OSError(errno.EIO, "the install failed")

    monkeypatch.setattr(push, "_install_set", replaced_then_failed)
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [instance]
    assert (state / "bait.txt").read_text() == "NOT OURS"
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None


# ── round 46, `instance_state.py:1145`: ONE checked read gives the manifest and the error ────────────────────────────────────────────────────────────


def test_the_read_that_failed_is_the_read_that_is_reported(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    seen = _manifest_unreadable(monkeypatch, "MANIFEST.json", times=1)  # the first read fails, the next one would succeed
    uncertain = []
    assert instance_state.confirmed_set(root, instance, uncertain) is None
    assert len(seen) == 1 and uncertain and uncertain[0].errno == errno.EIO, "a failed read is reported from the same read, never from a second look"


def test_a_failed_read_followed_by_a_good_one_still_leaves_the_host_ineligible_after_forget_cache(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    _manifest_unreadable(monkeypatch, "MANIFEST.json", times=1)
    instance_state.forget_cache(root, instance)
    monkeypatch.undo()
    assert not instance_state.holds_cache(root, instance), "once reads recover, the older cache is not what a restore would send"


# ── round 46, `instance_state.py:1592`: an unreadable final manifest never costs a valid state ─────────────────────────────────────────────────────


def test_the_sweep_keeps_both_directories_when_the_manifest_of_the_final_state_cannot_be_read(push, monkeypatch):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    old = state.with_name(state.name + ".old")
    shutil.copytree(state, old, symlinks=True)
    _manifest_unreadable(monkeypatch, f"{state.name}/MANIFEST.json")
    _sweep(push)
    monkeypatch.undo()
    assert state.is_dir() and old.is_dir(), "an inspection that failed proves nothing: neither directory is deleted or restored over the other"
    assert (state / "MANIFEST.json").is_file() and (old / "MANIFEST.json").is_file()


def test_the_sweep_reports_the_host_whose_manifest_it_could_not_read(push, monkeypatch):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    shutil.copytree(state, state.with_name(state.name + ".old"), symlinks=True)
    _manifest_unreadable(monkeypatch, f"{state.name}/MANIFEST.json")
    unreadable = []
    _sweep(push, unreadable=unreadable)
    assert unreadable == [state.name]


# ── a reader selects a state only through the record that names its generation ────────────────────────────────────────────────────────────────────────


def test_a_record_that_cannot_be_read_is_reported_and_selects_nothing(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    seen = _manifest_unreadable(monkeypatch, ".gen")
    uncertain = []
    assert instance_state.confirmed_set(root, instance, uncertain) is None
    assert seen and uncertain and uncertain[0].errno == errno.EIO, "an inspection that failed is reported, never read as an observed absence"
    monkeypatch.undo()
    assert instance_state.confirmed_set(root, instance) is not None, "once reads recover the record still names the state"


def test_open_state_gives_no_state_whose_record_is_pending_for_another_run_and_the_owner_gets_it(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    owner = instance_state.Owner()
    assert instance_state.begin_publication(root, instance, owner)
    assert instance_state.open_state(state, instance) is None
    assert instance_state.open_state(state, instance, owner=instance_state.Owner()) is None
    assert instance_state.open_state(state, instance, pin=True) is None
    assert instance_state.open_state(state, instance, owner=owner) is not None
    pinned = instance_state.open_state(state, instance, pin=True, owner=owner)
    assert pinned is not None
    pinned.tree.close()


def test_a_state_without_a_record_is_no_state_for_any_reader(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    assert instance_state.withdraw(root, instance)
    assert instance_state.confirmed_set(root, instance) is None
    assert instance_state.open_state(state, instance) is None and instance_state.open_state(state, instance, pin=True) is None
    assert not instance_state.holds_cache(root, instance)


# ── the step-kill proof: a kill at ANY step between the pending record and the plain one leaves no state selected ──────────────────────────────────────────────────

_MUTATING = frozenset({"replace", "rename", "unlink", "mkdir", "rmdir", "open", "write", "symlink", "link", "chmod", "utime", "mkfifo", "remove", "close"})


class _Killed:
    """Raises `exception` at the `step`-th mutating system call made while the record at `marker` is pending (a kill between the pending record and the plain one of the new generation), and counts them.

    A call whose position is in `exempt` is counted in `seen` but is not a kill point (`points` counts the others): it is a call a kill of it was swallowed at, see `run`.
    """

    def __init__(self, step: int, exception, marker: Path, exempt=frozenset()):
        self.step, self.exception, self.marker, self.exempt = step, exception, marker, exempt
        self.seen = self.points = 0
        self.killed = False
        self.killed_seen = None

    def __call__(self, _frame, event, arg):
        if event == "c_call" and getattr(arg, "__name__", "") in _MUTATING and _pending(self.marker):
            self.seen += 1
            if self.seen in self.exempt:
                return
            self.points += 1
            if self.points == self.step:
                self.killed, self.killed_seen = True, self.seen
                raise self.exception()

    def run(self, update) -> bool:
        """Run `update` under the kill; False when the kill was raised but never reached the caller: a finalizer (`StateTree.__del__` closing the descriptors of a tree an earlier
        kill left open) ran at that call, and Python reports an exception raised there as unraisable and goes on. A kill that never reached the code under test is not a kill.
        The collector stays off while `update` runs, so a finalizer of garbage that an earlier step left behind cannot run inside it; the garbage is collected before.
        """
        gc.collect()
        collector_was_on = gc.isenabled()
        gc.disable()
        swallowed = sys.unraisablehook
        sys.unraisablehook = lambda _unraisable: None
        sys.setprofile(self)
        try:
            update()
        finally:
            sys.setprofile(None)
            sys.unraisablehook = swallowed
            if collector_was_on:
                gc.enable()
        return not self.killed


def _every_step(update, marker: Path, exception):
    """Kill `update()` at step 1, 2, ... until one run gets through; the number of steps and, for each kill, a callable to inspect the aftermath."""
    gc.collect()
    gc.freeze()  # what exists now is never scanned again: the per-step collection only has to look at what a step left behind
    try:
        step, exempt = 1, frozenset()
        while step < 3000:
            killer = _Killed(step, exception, marker, exempt)
            try:
                reached = killer.run(update(step))
            except BaseException as exc:
                if not killer.killed or not isinstance(exc, exception):
                    raise
                yield step
                step += 1
                exempt = frozenset()
                continue
            if not reached:
                # the kill was swallowed in a finalizer: that call is not a kill point, run this step again with the next one
                exempt |= {killer.killed_seen}
                assert len(exempt) < 50, "kills keep being swallowed: " + repr(sorted(exempt))
                continue
            assert killer.points == step - 1, "the update ran to its end"
            return
        raise AssertionError("an update with more than 3000 steps")
    finally:
        gc.unfreeze()


KILLS = [KeyboardInterrupt, SystemExit]


@pytest.mark.parametrize("exception", KILLS)
def test_a_kill_at_any_step_of_a_full_push_install_leaves_no_state_selected_and_the_next_push_rebuilds_it(push, exception):
    instance = _instance("bw-1")
    root = push.CONFIRMED_SET_PATH
    marker = instance_state.record_path(root, instance)
    killed_at = []

    def fresh(step):
        shutil.rmtree(root)
        root.mkdir(parents=True)
        _state(root, instance)
        capture = _capture(push, instance)
        return lambda: push._remember_confirmed_set(capture, [instance])

    for step in _every_step(fresh, marker, exception):
        killed_at.append(step)
        assert instance_state.confirmed_set(root, instance) is None, f"step {step}: an older or a half-built state is selected"
        _sweep(push)
        assert instance_state.confirmed_set(root, instance) is None, f"step {step}: the sweep brought a state back"
        assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [], f"step {step}: the next full push did not rebuild"
        selected = instance_state.confirmed_set(root, instance)
        assert selected is not None and not _pending(marker), f"step {step}: the rebuilt state is not in service"
    assert len(killed_at) >= 5, "the record was pending while the state was being changed (the update has steps between its pending record and its last one)"


@pytest.mark.parametrize("exception", KILLS)
def test_a_kill_at_any_step_of_a_round_promotion_leaves_no_state_selected_and_the_next_push_rebuilds_it(push, exception):
    instance = _instance("bw-1")
    root = push.CONFIRMED_SET_PATH
    marker = instance_state.record_path(root, instance)
    killed_at = []

    def fresh(step):
        shutil.rmtree(root)
        root.mkdir(parents=True)
        _state(root, instance)
        tree, cache = _pinned_cache(root)
        return lambda: (instance_state.promote_cache(root, instance, cache), tree.close())

    for step in _every_step(fresh, marker, exception):
        killed_at.append(step)
        assert instance_state.confirmed_set(root, instance) is None, f"step {step}: an older or a half-built state is selected"
        _sweep(push)
        assert instance_state.confirmed_set(root, instance) is None, f"step {step}: the sweep brought a state back"
        assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [], f"step {step}: the next full push did not rebuild"
        assert instance_state.confirmed_set(root, instance) is not None and not _pending(marker)
    assert len(killed_at) >= 5, "the record was pending while the state was being changed"


@pytest.mark.parametrize("exception", KILLS)
def test_a_kill_at_any_step_of_forget_cache_leaves_no_state_selected(tmp_path, exception):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    marker = instance_state.record_path(root, instance)
    killed_at = []

    def fresh(step):
        shutil.rmtree(root, ignore_errors=True)
        _state(root, instance)
        return lambda: instance_state.forget_cache(root, instance)

    for step in _every_step(fresh, marker, exception):
        killed_at.append(step)
        selected = instance_state.confirmed_set(root, instance)
        assert selected is None, f"step {step}: a state is selected while the update was interrupted"
    assert len(killed_at) >= 2


# ── a record that cannot be set pending: the host is not touched, and the row says what is true ─────────────────────────────────────────────────────────


def test_a_host_whose_record_cannot_be_set_pending_is_left_untouched_and_the_next_host_is_still_promoted(push, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    state = _state(push.CONFIRMED_SET_PATH, one)
    _state(push.CONFIRMED_SET_PATH, two)
    before = {p.relative_to(state).as_posix(): p.read_bytes() for p in sorted(state.rglob("*")) if p.is_file() and not p.is_symlink()}
    capture = push.CONFIRMED_SET_PATH / ".capture-test"
    for instance in (one, two):
        configuration = capture / "nginx" / instance_state.instance_key(instance["hostname"])
        configuration.mkdir(parents=True)
        (configuration / "variables.env").write_text("nginx-new\n")
    (capture / "shared").mkdir()
    real = instance_state.begin_publication
    monkeypatch.setattr(
        instance_state, "begin_publication", lambda root, instance, owner: False if instance["hostname"] == "bw-1" else real(root, instance, owner)
    )
    assert push._remember_confirmed_set(capture, [one, two]) == [one]
    after = {p.relative_to(state).as_posix(): p.read_bytes() for p in sorted(state.rglob("*")) if p.is_file() and not p.is_symlink()}
    assert after == before, "the state of the host that could not be set pending is exactly as it was"
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, two) is not None
    line = instance_state.take_notice()
    assert line is not None and f"({UNMARKED})" in line and "an older state may be put back on bw-1" in line, line
    assert any("bw-1" in str(call.args[0]) and "out of date" in str(call.args[0]) for call in push.LOGGER.warning.call_args_list)


# ── a record that cannot be written after a good install: the new copy is whole and not eligible ─────────────────────────────────────────────────────


def _record_cannot_be_written(monkeypatch):
    """The plain record of the new generation (the last step of an install) cannot be written; the pending one (a publication's first step) can."""
    real = instance_state._write_record

    def write(path, generation, owner=None):
        if owner is None:
            raise OSError(errno.EACCES, "no")
        return real(path, generation, owner)

    monkeypatch.setattr(instance_state, "_write_record", write)


def test_a_record_that_cannot_be_written_leaves_a_whole_new_copy_that_is_not_in_service_and_says_so(push, monkeypatch):
    instance = _instance("bw-1")
    _state(push.CONFIRMED_SET_PATH, instance)
    _record_cannot_be_written(monkeypatch)
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == [instance]
    monkeypatch.undo()
    final = instance_state.set_path(push.CONFIRMED_SET_PATH, instance)
    assert (final / "nginx" / "variables.env").read_text() == "nginx-new\n", "the new copy is in place and whole"
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None, "and not eligible"
    line = instance_state.take_notice()
    assert line is not None and f"({NOT_IN_SERVICE})" in line and "there is nothing to put back on bw-1 until the next successful push" in line, line
    assert UNMARKED not in line
    shutil.rmtree(push.CONFIRMED_SET_PATH / ".capture-test")
    assert push._remember_confirmed_set(_capture(push, instance), [instance]) == []
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is not None, "the next successful push puts it in service"


def test_a_round_promotion_whose_record_cannot_be_written_reports_the_new_copy_and_keeps_the_cache_it_built(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    tree, cache = _pinned_cache(root)
    failure = []
    _record_cannot_be_written(monkeypatch)
    try:
        assert instance_state.promote_cache(root, instance, cache, failure=failure) is False
    finally:
        tree.close()
    monkeypatch.undo()
    assert len(failure) == 1 and isinstance(failure[0], instance_state.NotInService)
    assert instance_state.row_cause(failure[0]) == NOT_IN_SERVICE
    assert (state / "cache" / "job.txt").read_text() == "new-cache", "the new copy was not rewritten as if it had failed"
    assert instance_state.confirmed_set(root, instance) is None


def test_the_record_of_the_new_generation_is_written_only_once_what_is_in_place_is_what_was_written(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    older = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    owner = instance_state.Owner()
    assert instance_state.begin_publication(root, instance, owner)
    final = instance_state.set_path(root, instance)
    staging = final.with_name(final.name + ".new")
    (staging / "nginx").mkdir(parents=True)
    (staging / "nginx" / "variables.env").write_text("x")
    monkeypatch.setattr(instance_state, "read_manifest", lambda _directory: {"some": "other manifest"})
    with pytest.raises(OSError):
        instance_state.install_set(staging, final, instance, ["nginx"], "confirmed reload")
    assert instance_state.read_record_checked(instance_state.record_path(root, instance))[0] == instance_state.Record(
        older.generation, str(owner)
    ), "an install that cannot be verified leaves the record pending and naming the older generation"


def test_a_pending_record_is_replaced_by_a_plain_one_naming_the_new_generation_by_a_good_install(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    assert instance_state.begin_publication(root, instance, instance_state.Owner())
    assert _owner_of(root, instance) is not None and instance_state.confirmed_set(root, instance) is None
    state = _state(root, instance)
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert record.owner is None and record.generation == instance_state.read_manifest(state)["generation"]
    assert instance_state.confirmed_set(root, instance) is not None


# ── the stamp of a state: a read that failed raises, it is never "none" ─────────────────────────────────────────────────────────────────────────────


def test_a_stamp_is_none_for_no_state_the_time_for_a_state_and_an_error_for_a_read_that_failed(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    instance_state.ensure_state_root(root)
    assert instance_state.state_stamp(root, instance) is None
    state = _state(root, instance)
    assert instance_state.state_stamp(root, instance) == instance_state.read_manifest(state)["at"]
    _manifest_unreadable(monkeypatch, "MANIFEST.json")
    with pytest.raises(OSError):
        instance_state.state_stamp(root, instance)


# ── the full push logs a host whose manifest the sweep could not read ───────────────────────────────────────────────────────────────────────────────


def test_the_full_push_names_the_host_whose_directories_the_sweep_kept(push, monkeypatch):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    shutil.copytree(state, state.with_name(state.name + ".old"), symlinks=True)
    _manifest_unreadable(monkeypatch, f"{state.name}/MANIFEST.json")
    push._forget_legacy_state()
    monkeypatch.undo()
    assert any("bw-1" in str(call.args[0]) and "kept" in str(call.args[0]) for call in push.LOGGER.warning.call_args_list)
    assert state.is_dir() and state.with_name(state.name + ".old").is_dir()


def test_promote_cache_that_cannot_set_the_host_pending_attempts_nothing_and_hands_that_back(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    before = {p.relative_to(state).as_posix(): p.read_bytes() for p in sorted(state.rglob("*")) if p.is_file() and not p.is_symlink()}
    tree, cache = _pinned_cache(root)
    monkeypatch.setattr(instance_state, "begin_publication", lambda *_args, **_kwargs: False)
    unmarked, failure = [], []
    try:
        assert instance_state.promote_cache(root, instance, cache, failure=failure, unmarked=unmarked) is False
    finally:
        tree.close()
    after = {p.relative_to(state).as_posix(): p.read_bytes() for p in sorted(state.rglob("*")) if p.is_file() and not p.is_symlink()}
    assert unmarked == [True] and failure == []
    assert after == before, "the state is exactly as it was: nothing was attempted"
