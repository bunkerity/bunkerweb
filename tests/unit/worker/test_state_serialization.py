"""The two writers of the recovery state (a full push and a job-driven cache round) never destroy each other's work.

`push-configs` and the worker's cache push both write under the same state root, in different processes. A full push that started
while a round was between its capture and its promotion deleted the round's `.capture-cache-*` directory, and both built in the same
`<key>.new`. Everything that changes the root now happens under one lock (`instance_state.state_lock`, an `flock` on
`<root>.lock`), taken for one short step at a time, and a capture is protected from the sweep for as long as its writer holds the
lock of its own. These make the interleavings happen deterministically (a hook at the point between capture and promotion, an event
barrier inside the promotion), never by sleeping and hoping.
"""

import importlib.util
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

import pytest

import instance_state
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import OK, Push, _write

SNAPSHOT_TESTS = Path(__file__).resolve().parents[1] / "push_configs" / "test_snapshot_all_kinds.py"
_spec = importlib.util.spec_from_file_location("bw_snapshot_helpers", SNAPSHOT_TESTS)
SNAP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SNAP)


def _full_push(tmp_path, root):
    """The shipped `push-configs` functions, working on the same state root as the round under test."""
    push = SNAP._load(tmp_path)
    push.CONFIRMED_SET_PATH = root
    return push


def _patch_wait(monkeypatch, push, seconds):
    """Bound the lock wait of both writers: the module the worker uses and the one the full push uses may be different objects."""
    for namespace in (TASKS.state_lock.__wrapped__.__globals__, push.instance_state.__dict__):
        monkeypatch.setitem(namespace, "STATE_LOCK_WAIT", seconds)


def _setup(tmp_path, monkeypatch, *, confirm="old"):
    instance = SNAP._instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    push = _full_push(tmp_path, job.root)
    fleet = SNAP.Fleet(push, ["bw-1"])
    if confirm:
        SNAP._push_and_confirm(push, tmp_path, fleet, [instance], confirm)
    return instance, job, push, fleet


# ── the lock itself ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_lock_is_exclusive_bounded_and_released_with_its_holder(tmp_path):
    root = tmp_path / "accepted"
    with instance_state.state_lock(root):
        with pytest.raises(instance_state.StateLockError, match="still held"):
            with instance_state.state_lock(root, timeout=0.2):
                pytest.fail("two holders at once")
    with instance_state.state_lock(root, timeout=0.2):
        pass  # released on exit, also when the body raised
    with pytest.raises(ValueError):
        with instance_state.state_lock(root):
            raise ValueError("body failed")
    with instance_state.state_lock(root, timeout=0.2):
        pass


def test_the_lock_file_lives_beside_the_root_where_no_sweep_of_the_root_can_delete_it(tmp_path):
    root = tmp_path / "accepted"
    with instance_state.state_lock(root):
        pass
    assert instance_state.lock_path(root) == tmp_path / "accepted.lock"
    assert instance_state.lock_path(root).stat().st_mode & 0o077 == 0
    instance_state.ensure_state_root(root)
    instance_state.sweep_root(root)
    assert instance_state.lock_path(root).exists()


def _holder(code_body, *args):
    utils = Path(instance_state.__file__).parent
    code = f"import sys, time\nsys.path.insert(0, {str(utils)!r})\nimport instance_state\nfrom pathlib import Path\n{code_body}\nprint('ready', flush=True)\ntime.sleep(60)\n"
    process = subprocess.Popen([sys.executable, "-I", "-c", code, *args], stdout=subprocess.PIPE, text=True)
    assert process.stdout.readline().strip() == "ready"
    return process


def test_a_lock_held_by_a_process_that_is_killed_is_free_again_with_nothing_to_clean_up(tmp_path):
    root = tmp_path / "accepted"
    holder = _holder(f"cm = instance_state.state_lock(Path({str(root)!r}))\ncm.__enter__()")
    try:
        with pytest.raises(instance_state.StateLockError):
            with instance_state.state_lock(root, timeout=0.2):
                pass
    finally:
        holder.kill()
        holder.wait()
    with instance_state.state_lock(root, timeout=2):
        pass


def test_a_capture_whose_writer_was_killed_is_swept_and_one_whose_writer_runs_is_not(tmp_path):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    live = instance_state.open_capture(root, "cache")
    _write(live.path / "cache", "job.txt", "secret")
    killed = _holder(f"c = instance_state.open_capture(Path({str(root)!r}), 'cache')\n(c.path / 'cache').mkdir()\n(c.path / 'cache' / 'f').write_text('x')")
    killed.kill()
    killed.wait()
    dead = [p for p in root.iterdir() if p.name.startswith(".capture-cache-") and p != live.path]
    assert len(dead) == 1 and dead[0].is_dir()
    instance_state.sweep_root(root)
    assert live.path.is_dir() and (live.path / "cache" / "job.txt").read_text() == "secret", "a running writer's capture stays"
    assert not dead[0].exists(), "a dead writer's capture goes"
    live.release()
    assert not live.path.exists()
    live.release()  # twice is fine


# ── (p) a full push starts during a job-driven round, both orders ───────────────────────────────────────────────────


def test_a_full_push_that_starts_between_the_capture_and_the_promotion_of_a_round_leaves_the_round_alone(tmp_path, monkeypatch):
    instance, job, push, _fleet = _setup(tmp_path, monkeypatch)
    seen = []

    def full_push_starts():
        push._forget_legacy_state()
        seen.append(sorted(p.name for p in job.root.iterdir() if p.name.startswith(".capture")))

    job.during_send = full_push_starts
    job.run()
    assert len(seen[0]) == 1, "the round's capture is still there after the full push cleaned the root"
    assert job.cache_of(instance) == {"job.txt": "new"}, "and the round promoted from it"
    assert job.leftovers() == []


def test_a_full_push_that_cleaned_the_root_just_before_a_round_changes_nothing_for_it(tmp_path, monkeypatch):
    instance, job, push, _fleet = _setup(tmp_path, monkeypatch)
    _write(job.root / ".capture-dead" / "shared" / "cache", "secret", "x")
    push._forget_legacy_state()
    assert not (job.root / ".capture-dead").exists()
    job.run()
    assert job.cache_of(instance) == {"job.txt": "new"}
    assert job.leftovers() == []


def test_a_full_push_promotion_in_progress_holds_a_round_promotion_back_until_it_is_done(tmp_path, monkeypatch):
    """Both used to build in the same `<key>.new`: now the second waits for the first and sees what it wrote."""
    instance, job, push, fleet = _setup(tmp_path, monkeypatch)
    events, inside, release = [], threading.Event(), threading.Event()
    real_install, real_stamp = push.instance_state.install_set, TASKS.state_stamp

    def slow_install(*args, **kwargs):
        events.append("full-in-lock")
        inside.set()
        assert release.wait(10)
        real_install(*args, **kwargs)
        events.append("full-done")

    monkeypatch.setattr(push.instance_state, "install_set", slow_install)
    monkeypatch.setattr(TASKS, "state_stamp", lambda *args: (events.append("job-in-lock"), real_stamp(*args))[1])
    capture = instance_state.open_capture(job.root, "cache")
    capture.stamps = {"bw-1": real_stamp(job.root, instance)}
    _write(capture.path / "cache", "job.txt", "from-the-round")
    SNAP._live(push, "new")
    full_capture = push._new_capture()
    assert push._push_captured(fleet._caller([instance]), [instance], SNAP._rendered(tmp_path, "new"), full_capture)
    api = Mock(endpoint="http://bw-1:5000")
    full = threading.Thread(target=lambda: push._remember_confirmed_set(full_capture, [instance]))
    round_ = threading.Thread(target=lambda: TASKS._keep_cache_recovery([(instance, api)], capture, capture.path / "cache", {"bw-1": OK}, LOGGER))
    full.start()
    assert inside.wait(10)
    round_.start()
    round_.join(0.5)
    assert round_.is_alive() and events == ["full-in-lock"], "the round waits: it is not inside its own step while the promotion runs"
    release.set()
    full.join(10)
    round_.join(10)
    capture.release()
    assert events == ["full-in-lock", "full-done", "job-in-lock"]
    state = push._confirmed_set(instance)
    assert (state / "cache" / "cache.txt").read_text() == "cache-new", "the full push confirmed a newer generation: the round does not write over it"
    assert not (state.with_name(state.name + ".new")).exists()


def test_a_round_that_finds_its_state_replaced_by_a_full_push_keeps_the_newer_state(tmp_path, monkeypatch):
    instance, job, push, fleet = _setup(tmp_path, monkeypatch)

    def full_push_confirms_meanwhile():
        SNAP._push_and_confirm(push, tmp_path, fleet, [instance], "newer")

    job.during_send = full_push_confirms_meanwhile
    job.run()
    state = push._confirmed_set(instance)
    assert (state / "cache" / "cache.txt").read_text() == "cache-newer" and not (state / "cache" / "job.txt").exists()


def test_a_round_that_ran_before_a_full_push_is_replaced_by_it(tmp_path, monkeypatch):
    instance, job, push, fleet = _setup(tmp_path, monkeypatch)
    job.run()
    assert job.cache_of(instance) == {"job.txt": "new"}
    SNAP._push_and_confirm(push, tmp_path, fleet, [instance], "newer")
    assert job.cache_of(instance) == {"cache.txt": "cache-newer"}
    assert job.leftovers() == []


# ── the state lock never nests with the cache publication lock ───────────────────────────────────────────────────────


def test_the_round_never_holds_the_state_lock_while_it_takes_or_holds_the_cache_publication_lock(tmp_path, monkeypatch):
    instance, job, push, _fleet = _setup(tmp_path, monkeypatch)
    real = TASKS.state_lock

    @contextmanager
    def recording(*args, **kwargs):
        job.events.append("state-in")
        with real(*args, **kwargs):
            yield
        job.events.append("state-out")

    monkeypatch.setattr(TASKS, "state_lock", recording)
    job.responses["bw-1"] = {"status": "error", "msg": "config check failed"}
    with pytest.raises(RuntimeError):
        job.run()
    depth_cache = depth_state = 0
    for event in job.events:
        if event == "lock":
            assert depth_state == 0, f"the cache lock was taken inside the state lock: {job.events}"
            depth_cache += 1
        elif event == "unlock":
            depth_cache -= 1
        elif event == "state-in":
            assert depth_cache == 0, f"the state lock was taken inside the cache lock: {job.events}"
            depth_state += 1
        elif event == "state-out":
            depth_state -= 1
    assert "state-in" in job.events and "lock" in job.events


# ── a waiter is bounded and does the safe thing ──────────────────────────────────────────────────────────────────────


def test_a_full_push_promotion_that_cannot_take_the_lock_promotes_nothing_and_leaves_no_eligible_state(tmp_path, monkeypatch):
    instance, job, push, fleet = _setup(tmp_path, monkeypatch)
    _patch_wait(monkeypatch, push, 0.1)
    SNAP._live(push, "newer")
    capture = push._new_capture()
    assert push._push_captured(fleet._caller([instance]), [instance], SNAP._rendered(tmp_path, "newer"), capture)
    with instance_state.state_lock(job.root):
        failed = push._remember_confirmed_set(capture, [instance])
    assert failed == [instance]
    assert push._confirmed_set(instance) is None, "an older state is never restored as if it were what the instance runs"
    assert any("Nothing was promoted" in str(call) for call in push.LOGGER.warning.call_args_list)
    SNAP._push_and_confirm(push, tmp_path, fleet, [instance], "later")
    assert (push._confirmed_set(instance) / "cache" / "cache.txt").read_text() == "cache-later", "the next confirmed push replaces the state and its record"
    record = instance_state.read_record_checked(instance_state.record_path(job.root, instance))[0]
    assert record is not None and record.owner is None, "the record of the new generation is plain: nothing is pending"


def test_a_round_promotion_that_cannot_take_the_lock_promotes_nothing_and_leaves_no_eligible_state(tmp_path, monkeypatch):
    instance, job, push, _fleet = _setup(tmp_path, monkeypatch)
    capture = instance_state.open_capture(job.root, "cache")
    capture.stamps = {"bw-1": instance_state.state_stamp(job.root, instance)}
    _write(capture.path / "cache", "job.txt", "from-the-round")
    _patch_wait(monkeypatch, push, 0.1)
    logger = Mock()
    with instance_state.state_lock(job.root):
        TASKS._keep_cache_recovery([(instance, Mock(endpoint="http://bw-1:5000"))], capture, capture.path / "cache", {"bw-1": OK}, logger)
    capture.release()
    assert instance_state.confirmed_set(job.root, instance) is None
    assert any("Nothing was promoted" in str(call) for call in logger.warning.call_args_list)


def test_a_round_that_cannot_take_the_lock_sends_the_cache_as_it_is_and_the_state_no_longer_claims_to_hold_it(tmp_path, monkeypatch):
    instance, job, push, _fleet = _setup(tmp_path, monkeypatch)
    _patch_wait(monkeypatch, push, 0.1)
    with instance_state.state_lock(job.root):
        job.run()
    assert job.sent_from == [str(job.live)], "nothing was captured: the live tree is sent"
    assert instance_state.confirmed_set(job.root, instance) is None, "the older cache is not kept as if it were current"
    assert job.leftovers() == []


def test_a_full_push_that_cannot_take_the_lock_touches_nothing_in_the_state_root(tmp_path, monkeypatch):
    instance, job, push, _fleet = _setup(tmp_path, monkeypatch)
    _write(job.root / ".capture-dead" / "shared" / "cache", "secret", "x")
    _patch_wait(monkeypatch, push, 0.1)
    with instance_state.state_lock(job.root):
        push._forget_legacy_state()
    assert (job.root / ".capture-dead").exists() and push._confirmed_set(instance) is not None
    assert any("Not cleaning" in str(call) for call in push.LOGGER.error.call_args_list)


# ── (q) the worker stops between the two renames, then a full push, then a job-driven push ─────────────────────────


def test_a_stop_between_the_two_renames_then_a_full_push_then_a_job_round_finds_no_eligible_copy(tmp_path, monkeypatch):
    instance, job, push, fleet = _setup(tmp_path, monkeypatch)
    real = Path.replace

    def replace(self, target):
        if self.name.endswith(".new") and not str(target).endswith(".old"):
            raise SystemExit("the worker stopped")
        return real(self, target)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "replace", replace)
        with pytest.raises(SystemExit):
            SNAP._push_and_confirm(push, tmp_path, fleet, [instance], "new")
    final = push._set_path(instance)
    assert not final.exists() and final.with_name(final.name + ".old").is_dir()
    # The publication set the record pending before it sent anything, and the stop came before the install's last step: no state is eligible, the `.old` included.
    pending = instance_state.read_record_checked(instance_state.record_path(push.CONFIRMED_SET_PATH, instance))[0]
    assert pending is not None and pending.owner is not None
    push._forget_legacy_state()  # the next full push starts
    assert push._recovery_states([instance]) == {}, "an older copy is not put back over what the instance may already run"
    assert not final.with_name(final.name + ".old").exists(), "the sweep settled the leftover without making it current"
    job.run()  # and a job-driven push after it
    assert job.state(instance) is None
    assert job.sent_from == [str(job.live)], "no copy to keep: the live tree is sent as before"
    assert job.leftovers() == []
