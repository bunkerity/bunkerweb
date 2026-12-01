"""FIX-GEN-17 (review round 47): a recovery state is eligible only through a record that names its generation, withdrawn before anything is sent.

Written first, against the code of FIX-MARK-16: each test injects the fault of the reviewer and states the invariant that must hold, written so that it does not name the
mechanism (marker or record). The two-host kill tests walk the whole publication of a fleet.

Invariant of every kill test: once the instances were sent and confirmed what the publication carries, no host has an ELIGIBLE state older than that.
"""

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

NEW, OLD = "nginx-new\n", "nginx-accepted\n"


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


def _capture(push, instances) -> Path:
    capture = push.CONFIRMED_SET_PATH / ".capture-test"
    shutil.rmtree(capture, ignore_errors=True)
    for instance in instances:
        configuration = capture / "nginx" / instance_state.instance_key(instance["hostname"])
        configuration.mkdir(parents=True)
        (configuration / "variables.env").write_text(NEW)
    (capture / "shared").mkdir(exist_ok=True)
    return capture


def _sweep(push, **kwargs):
    with instance_state.state_lock(push.CONFIRMED_SET_PATH):
        return instance_state.sweep_root(push.CONFIRMED_SET_PATH, **kwargs)


def _text(state: Path, relative: str) -> str | None:
    path = state / relative
    return path.read_text() if path.is_file() else None


# ── round 47, `push-configs.py:959`: registry pruning keeps everything that belongs to a registered host, whatever its suffix ──────────────────────


def test_registry_pruning_keeps_every_recovery_directory_of_a_registered_host(push):
    one, gone = _instance("bw-1"), _instance("bw-9")
    kept_state, dropped_state = _state(push.CONFIRMED_SET_PATH, one), _state(push.CONFIRMED_SET_PATH, gone)
    for state in (kept_state, dropped_state):
        shutil.copytree(state, state.with_name(state.name + ".old"), symlinks=True)
        state.with_name(state.name + ".new").mkdir()
    instances = push.CONFIRMED_SET_PATH / "instances"
    before = sorted(p.name for p in instances.iterdir() if p.name.split(".")[0] == kept_state.name)
    assert any(name.endswith(".old") for name in before)
    push._forget_deleted_instances([one])
    after = sorted(p.name for p in instances.iterdir() if p.name.split(".")[0] == kept_state.name)
    assert after == before, "everything that belongs to a registered host stays: its state, its .old, its .new and its record"
    assert not [p for p in instances.iterdir() if p.name.split(".")[0] == dropped_state.name], "what belongs to a host that is no longer registered goes"


# ── round 47, `instance_state.py:1727` / `:1854`: a directory put at the path while the install is finishing is never eligible ─────────────────────


def test_a_replacement_put_at_the_state_path_while_the_old_directory_is_removed_is_not_eligible(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    older = tmp_path / "older"
    shutil.copytree(final, older, symlinks=True)
    staging = final.with_name(final.name + ".new")
    (staging / "nginx").mkdir(parents=True)
    (staging / "nginx" / "variables.env").write_text(NEW)
    real = instance_state.rmtree

    def swap(path, *args, **kwargs):
        if str(path).endswith(".old") and Path(path).exists():
            final.rename(tmp_path / "moved-away")
            shutil.copytree(older, final, symlinks=True)  # a complete older state of the same instance, put at the path
        return real(path, *args, **kwargs)

    monkeypatch.setattr(instance_state, "rmtree", swap)
    try:
        instance_state.install_set(staging, final, instance, ["nginx"], "confirmed reload")
    except OSError:
        pass
    monkeypatch.undo()
    selected = instance_state.confirmed_set(root, instance)
    assert selected is None or _text(selected, "nginx/variables.env") == NEW, "a replacement is never eligible"


def test_a_state_put_at_the_path_while_the_cache_is_dropped_is_not_eligible(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    older = tmp_path / "older"
    shutil.copytree(final, older, symlinks=True)
    real = instance_state._names_directory

    def names(path, descriptor):
        answer = real(path, descriptor)
        final.rename(tmp_path / "moved-away")  # right after the path was shown to name the rewritten directory
        shutil.copytree(older, final, symlinks=True)
        return answer

    monkeypatch.setattr(instance_state, "_names_directory", names)
    instance_state.forget_cache(root, instance)
    monkeypatch.undo()
    assert not instance_state.holds_cache(root, instance), "the replacement still holds the older cache and must not be eligible"


# ── round 47, `instance_state.py:1726`: a completed install whose `.old` could not be removed is told apart from an interrupted swap ─────────────


def test_a_superseded_old_directory_left_by_a_completed_install_is_never_restored(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    staging = final.with_name(final.name + ".new")
    (staging / "nginx").mkdir(parents=True)
    (staging / "nginx" / "variables.env").write_text(NEW)
    real = instance_state.rmtree
    monkeypatch.setattr(instance_state, "rmtree", lambda path, *a, **k: None if str(path).endswith(".old") else real(path, *a, **k))
    instance_state.install_set(staging, final, instance, ["nginx"], "confirmed reload")
    monkeypatch.undo()
    old = final.with_name(final.name + ".old")
    assert old.is_dir(), "the cleanup failed: the superseded generation is still beside the new one"
    shutil.rmtree(final)  # the new state is lost afterwards
    with instance_state.state_lock(root):
        instance_state.sweep_root(root)
    selected = instance_state.confirmed_set(root, instance)
    assert selected is None, "the sweep put a superseded generation back"


# ── round 47, `push-configs.py:1048`: the whole fleet, kill at every mutating call ─────────────────────────────────────────────────────────────────

_MUTATING = frozenset(
    {"replace", "rename", "unlink", "mkdir", "rmdir", "open", "write", "symlink", "link", "chmod", "utime", "mkfifo", "remove", "close", "fsync"}
)


class _Killer:
    """Raises `exception` at the `step`-th mutating system call made while `armed`, and counts them.

    A call whose position is in `exempt` is counted in `seen` but is not a kill point (`points` counts the others): it is a call a kill of it was swallowed at, see `_every_step`.
    """

    def __init__(self, step: int, exception, exempt=frozenset()):
        self.step, self.exception, self.exempt = step, exception, exempt
        self.seen = self.points = 0
        self.killed, self.killed_seen, self.armed = False, None, False

    def __call__(self, frame, event, arg):
        # The calls of the lock helpers are not kill points: a real kill releases a `flock` with the process, a raise here would leak the descriptor of a live one.
        if (
            self.armed
            and event == "c_call"
            and getattr(arg, "__name__", "") in _MUTATING
            and frame.f_code.co_name not in ("_exclusive", "state_lock", "publication_lock")
        ):
            self.seen += 1
            if self.seen in self.exempt:
                return
            self.points += 1
            if self.points == self.step:
                self.killed, self.killed_seen = True, self.seen
                raise self.exception()


def _every_step(sequence, exception):
    """Kill `sequence(killer)` at step 1, 2, ... until one run gets through; yields `(step, info)` after each kill, `info` being what the sequence recorded.

    A kill raised inside a finalizer (`StateTree.__del__` closing the descriptors of a tree an earlier kill left open) never reaches the caller: Python reports it as unraisable and
    goes on. A kill that never reached the code under test is not a kill, so that call is exempted and the step runs again. The collector stays off while the sequence runs, so the
    garbage an earlier step left behind is finalized before it (`gc.collect()`), not in the middle of it."""
    gc.collect()
    gc.freeze()  # what exists now is never scanned again: the per-step collection only has to look at what a step left behind
    try:
        step, exempt = 1, frozenset()
        while step < 4000:
            killer, info = _Killer(step, exception, exempt), {"sent": False}
            run = sequence(killer, info)
            gc.collect()
            collector_was_on = gc.isenabled()
            gc.disable()
            swallowed = sys.unraisablehook
            sys.unraisablehook = lambda _unraisable: None
            sys.setprofile(killer)
            try:
                run()
            except BaseException as exc:
                sys.setprofile(None)
                if not killer.killed or not isinstance(exc, exception):
                    raise
                sys.unraisablehook = swallowed
                if collector_was_on:
                    gc.enable()
                yield step, info
                step += 1
                exempt = frozenset()
                continue
            finally:
                sys.setprofile(None)
                sys.unraisablehook = swallowed
                if collector_was_on:
                    gc.enable()
            if killer.killed:
                exempt |= {killer.killed_seen}
                assert len(exempt) < 50, "kills keep being swallowed: " + repr(sorted(exempt))
                continue
            assert killer.points == step - 1, "the publication ran to its end"
            return
        raise AssertionError("a publication with more than 4000 steps")
    finally:
        gc.unfreeze()


KILLS = [KeyboardInterrupt, SystemExit]


def _assert_none_older(root, instances, new_text, where: str, describe) -> None:
    for instance in instances:
        selected = instance_state.confirmed_set(root, instance)
        assert selected is None or describe(selected) == new_text, f"{where}: {instance['hostname']} has an eligible state older than what it confirmed"


@pytest.mark.parametrize("exception", KILLS)
def test_a_kill_at_any_step_of_a_two_host_full_push_leaves_no_host_with_an_older_eligible_state(push, exception):
    one, two = _instance("bw-1"), _instance("bw-2")
    instances = [one, two]
    root = push.CONFIRMED_SET_PATH

    def describe(state):
        return _text(state, "nginx/variables.env")

    def publication(owner):
        begin = getattr(push, "_begin_publications", None)
        kwargs = {"owner": owner} if begin else {}

        def run(killer, info):
            for instance in instances:
                shutil.rmtree(root, ignore_errors=True)
            root.mkdir(parents=True)
            for instance in instances:
                _state(root, instance)
            capture = _capture(push, instances)
            push._recovery_states(instances)

            def go():
                killer.armed = True
                if begin:
                    begin(instances, owner)
                info["sent"] = True  # the instances are sent the candidate and confirm its reload from here on
                push._remember_confirmed_set(capture, instances, **kwargs)

            return go

        return run

    kills = 0
    for step, info in _every_step(publication("owner-1"), exception):
        kills += 1
        if info["sent"]:
            _assert_none_older(root, instances, NEW, f"step {step}", describe)
            _sweep(push)
            _assert_none_older(root, instances, NEW, f"step {step} after a sweep", describe)
        # the next full push makes every host eligible again
        begin = getattr(push, "_begin_publications", None)
        capture = _capture(push, instances)
        if begin:
            begin(instances, "owner-2")
        assert (
            push._remember_confirmed_set(capture, instances, **({"owner": "owner-2"} if begin else {})) == []
        ), f"step {step}: the next full push did not rebuild"
        for instance in instances:
            selected = instance_state.confirmed_set(root, instance)
            assert selected is not None and describe(selected) == NEW, f"step {step}: {instance['hostname']} is not eligible after the next full push"
    assert kills >= 10, "there are steps to kill between the first pending record and the last record"


@pytest.mark.parametrize("exception", KILLS)
def test_a_kill_at_any_step_of_a_two_host_round_leaves_no_host_with_an_older_eligible_state(push, exception):
    one, two = _instance("bw-1"), _instance("bw-2")
    instances = [one, two]
    root = push.CONFIRMED_SET_PATH

    def describe(state):
        return _text(state, "cache/job.txt")

    def publication(owner):
        begin = getattr(instance_state, "begin_publication", None)
        kwargs = {"owner": owner} if begin else {}

        def run(killer, info):
            shutil.rmtree(root, ignore_errors=True)
            root.mkdir(parents=True)
            for instance in instances:
                _state(root, instance)
            tree, cache = _pinned_cache(root)

            def go():
                try:
                    killer.armed = True
                    if begin:
                        for instance in instances:
                            begin(root, instance, owner)
                    info["sent"] = True
                    for instance in instances:
                        instance_state.promote_cache(root, instance, cache, **kwargs)
                finally:
                    tree.close()

            return go

        return run

    kills = 0
    for step, info in _every_step(publication("owner-1"), exception):
        kills += 1
        if info["sent"]:
            _assert_none_older(root, instances, "new-cache", f"step {step}", describe)
            _sweep(push)
            _assert_none_older(root, instances, "new-cache", f"step {step} after a sweep", describe)
        begin = getattr(push, "_begin_publications", None)
        capture = _capture(push, instances)
        if begin:
            begin(instances, "owner-2")
        assert (
            push._remember_confirmed_set(capture, instances, **({"owner": "owner-2"} if begin else {})) == []
        ), f"step {step}: the next full push did not rebuild"
        for instance in instances:
            assert instance_state.confirmed_set(root, instance) is not None, f"step {step}: {instance['hostname']} is not eligible after the next full push"
    assert kills >= 10
