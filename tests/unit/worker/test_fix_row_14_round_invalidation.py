"""FIX-ROW-14: the invalidation the cache round makes of a recovery copy (review round 44).

1. A round that sent the live cache with no copy of it invalidates the state it verified, relative to that directory: a state path swapped between the identity check and the
   rewrite never loses another state's cache.
2. An invalidation that is not certain is said, for the affected host: a warning in the worker log and, on the row, the host's `notice: ` line with a fixed cause. A later refused
   reload on that host may put back an older cache.
"""

import errno
import os
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import Push, _instance, _state

import instance_state

UNMARKED = "its older copy could not be marked as out of date"
NASTY = "/home/secret/keys/tls.key password=hunter2"


def _tree(directory: Path) -> dict:
    return {p.relative_to(directory).as_posix(): (p.read_bytes() if p.is_file() and not p.is_symlink() else None) for p in sorted(directory.rglob("*"))}


def _round(monkeypatch, root, instance):
    monkeypatch.setattr(TASKS, "STATE_ROOT", root)
    LOGGER.reset_mock()
    api = Mock(endpoint=f"http://{instance['hostname']}:5000")
    return [(instance, api)], {instance["hostname"]: {"status": "success"}}


def _logged(level):
    return "\n".join(str(call.args[0]) for call in getattr(LOGGER, level).call_args_list)


def _swap(state: Path, tmp_path: Path) -> SimpleNamespace:
    """The replacement of the state path by a complete, valid state of the same instance with a cache of its own: `.run()` makes it, `.before` is what it holds."""
    swapped_in = tmp_path / "swapped-in"
    shutil.copytree(state, swapped_in, symlinks=True)
    (swapped_in / "cache" / "job.txt").write_text("the cache of ANOTHER state")
    before = _tree(swapped_in)

    def run():
        state.rename(state.with_name("moved-away"))
        shutil.copytree(swapped_in, state, symlinks=True)

    return SimpleNamespace(run=run, before=before)


def _swap_at_the_manifest_rewrite(monkeypatch, swap):
    """The window between the check and the rewrite: the first time something is renamed over a manifest, the state path is swapped first."""
    real = os.replace
    done = []

    def replace(source, destination, *args, **kwargs):
        if not done and os.fspath(destination).endswith("MANIFEST.json"):
            done.append(True)
            swap.run()
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)
    return done


def _scope():
    return TASKS.promote_cache.__globals__


def _record_cannot_be_set_pending(monkeypatch, only=None):
    """`begin_publication` answers False (for the host named `only`, else for every host), in the round (`_begin_round`) and in the promotion alike."""
    real = _scope()["begin_publication"]

    def begin(root, instance, owner):
        return False if only in (None, instance["hostname"]) else real(root, instance, owner)

    monkeypatch.setitem(_scope(), "begin_publication", begin)
    monkeypatch.setattr(TASKS, "begin_publication", begin)


# ── item 1: the round with no copy of the cache ─────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_state_path_swapped_between_the_check_and_the_rewrite_keeps_the_replacement_byte_identical(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance, cache="old")
    swap = _swap(state, tmp_path)
    targets, responses = _round(monkeypatch, root, instance)
    done = _swap_at_the_manifest_rewrite(monkeypatch, swap)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    assert done, "the swap happened inside the rewrite"
    assert _tree(state) == swap.before, "the state that replaced the verified one was neither rewritten nor emptied of its cache"
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert (
        record is not None and record.owner is not None
    ), "the path cannot be identified any more: no record names the replacement and the old one stays pending"
    assert instance_state.confirmed_set(root, instance) is None


def test_the_round_with_no_copy_still_drops_the_cache_of_the_state_it_verified(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance, cache="old")
    targets, responses = _round(monkeypatch, root, instance)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    manifest = instance_state.read_manifest(state)
    assert "cache" not in manifest["kinds"] and "cache" in manifest["not_held"] and not (state / "cache").exists()
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert instance_state.confirmed_set(root, instance) == state and record.owner is None and record.generation == manifest["generation"]
    line = TASKS.take_notice()
    assert line is not None and "(no copy of the cache was taken for it)" in line and UNMARKED not in line
    assert "may be put back" not in line


# ── item 2: an invalidation that is not certain is said ─────────────────────────────────────────────────────────────────────────────────────────


def _install_set_fails(monkeypatch, exc=None):
    def broken(*_args, **_kwargs):  # noqa: ARG001
        raise exc or OSError(errno.ENOSPC, NASTY)

    monkeypatch.setitem(_scope(), "install_set", broken)


def _is_said_for(host: str):
    line = TASKS.take_notice()
    assert line is not None, "the run row has a notice"
    assert line.startswith("The cache was applied, but the recovery copy of " + host), line
    assert UNMARKED in line, line
    assert "an older cache may be put back on " + host in line, "what the operator must understand"
    assert "cannot be put back" not in line
    assert NASTY not in line and "/home" not in line and "hunter2" not in line
    warned = _logged("warning")
    assert host in warned and "out of date" in warned, "the worker log says it too"
    return line


def test_a_record_that_cannot_be_set_pending_leaves_the_state_as_it_is_and_says_so(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    state = _state(job.root, instance, cache="old")
    before = _tree(state)
    _record_cannot_be_set_pending(monkeypatch)
    job.run()
    line = _is_said_for("bw-1")
    assert "the recovery copy was not updated" in line
    assert _tree(state) == before, "nothing was attempted: the state is left exactly as it is"


def test_a_capture_that_changed_after_it_was_sent_is_said_and_the_older_cache_is_not_put_back(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    _install_set_fails(monkeypatch, _scope()["CaptureChanged"](errno.EINVAL, NASTY))
    job.run()
    line = TASKS.take_notice()
    assert line is not None and "the capture changed after it was sent" in line and UNMARKED not in line and "cannot be put back on bw-1" in line, line
    assert NASTY not in line


def test_a_round_with_no_copy_of_the_cache_and_a_record_that_cannot_be_set_pending_says_so_and_changes_nothing(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance, cache="old")
    before = _tree(state)
    targets, responses = _round(monkeypatch, root, instance)
    _record_cannot_be_set_pending(monkeypatch)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    line = _is_said_for("bw-1")
    assert "no copy of the cache was taken for it" in line
    assert _tree(state) == before


def test_a_lock_that_could_not_be_taken_and_a_record_that_could_not_be_withdrawn_say_so_for_the_host(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance, cache="old")
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name.endswith(".gen"):
            raise OSError(errno.EROFS, "read-only file system")  # the plain record cannot be removed: nothing makes the older state ineligible
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    targets, responses = _round(monkeypatch, root, instance)

    def refuse(_root):
        raise TASKS.StateLockError("held elsewhere")

    monkeypatch.setattr(TASKS, "state_lock", refuse)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    line = TASKS.take_notice()
    assert line is not None and UNMARKED in line and "an older cache may be put back on bw-1" in line, line
    assert any("Could not withdraw the recovery state of bw-1" in str(call.args[0]) for call in LOGGER.error.call_args_list)


def test_a_lock_that_could_not_be_taken_with_a_record_that_was_withdrawn_keeps_its_line(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance, cache="old")
    targets, responses = _round(monkeypatch, root, instance)

    def refuse(_root):
        raise TASKS.StateLockError("held elsewhere")

    monkeypatch.setattr(TASKS, "state_lock", refuse)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    line = TASKS.take_notice()
    assert line is not None and UNMARKED not in line and "cannot be put back on bw-1" in line, line


def test_two_hosts_one_certain_one_not_get_each_their_own_consequence(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    job = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(job.root, instance, cache="old")
    _install_set_fails(monkeypatch)
    _record_cannot_be_set_pending(monkeypatch, only="bw-2")
    job.run()
    line = TASKS.take_notice()
    assert line is not None
    assert "the cache cannot be put back on bw-1 until the next successful push" in line, line
    assert "an older cache may be put back on bw-2" in line, line
    assert "an older cache may be put back on bw-1" not in line
