"""FIX-ROW-15: the cache round and an inspection that failed (review round 45, item 2).

A manifest that cannot be read is not an absent state: the round withdraws the host's record (or says it could not), whether the failure shows at `had_state`, at the promotion or at the
invalidation of a round with no copy of the cache.
"""

import errno
import os

from test_delivery_guarantees import LOGGER, TASKS
from test_fix_row_14_round_invalidation import UNMARKED, _logged, _round, _scope
from test_job_cache_recovery import Push, _instance, _state

import instance_state


def _manifest_unreadable(monkeypatch):
    real = _scope()["open_regular_read"]

    def read(path, **kwargs):
        if str(path).endswith("MANIFEST.json"):
            raise OSError(errno.EIO, "the read failed /home/secret/keys")
        return real(path, **kwargs)

    monkeypatch.setitem(_scope(), "open_regular_read", read)  # the copy of `instance_state` that `tasks.py` took its functions from


def _directory_not_openable(monkeypatch):
    real = _scope()["os_open"]

    def opener(path, flags, *args, **kwargs):
        if flags & os.O_DIRECTORY:
            raise OSError(errno.EMFILE, "too many open files")
        return real(path, flags, *args, **kwargs)

    monkeypatch.setitem(_scope(), "os_open", opener)


def test_a_round_with_a_cache_whose_manifest_cannot_be_read_leaves_no_eligible_record_for_the_host_and_says_so(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    _manifest_unreadable(monkeypatch)
    job.run()
    monkeypatch.undo()
    assert not instance_state.record_path(job.root, instance).exists(), "the older cache is not eligible again once reads recover: its record is withdrawn"
    assert instance_state.confirmed_set(job.root, instance) is None
    line = TASKS.take_notice()
    assert line is not None and "recovery copy of bw-1" in line and "OSError (EIO)" in line, line
    assert "cannot be put back on bw-1" in line and UNMARKED not in line
    assert "/home/secret" not in line


def test_a_round_whose_manifest_cannot_be_read_and_record_cannot_be_withdrawn_says_so(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    monkeypatch.setattr(TASKS, "withdraw", lambda *_a, **_k: False)  # the record cannot be removed
    _manifest_unreadable(monkeypatch)
    job.run()
    monkeypatch.undo()
    line = TASKS.take_notice()
    assert line is not None and UNMARKED in line and "an older cache may be put back on bw-1" in line, line
    assert "bw-1" in _logged("warning") and "out of date" in _logged("warning")


def test_a_round_with_no_copy_of_the_cache_whose_manifest_cannot_be_read_leaves_no_eligible_record_for_the_host(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance, cache="old")
    targets, responses = _round(monkeypatch, root, instance)
    _manifest_unreadable(monkeypatch)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    monkeypatch.undo()
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert record is None or record.owner is not None, "no plain record names a state: the record is withdrawn or still pending"
    assert instance_state.confirmed_set(root, instance) is None
    assert TASKS.take_notice() is not None


def test_a_round_whose_directory_cannot_be_opened_leaves_no_eligible_record_for_the_host(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance, cache="old")
    targets, responses = _round(monkeypatch, root, instance)
    _directory_not_openable(monkeypatch)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    monkeypatch.undo()
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert record is None or record.owner is not None, "no plain record names a state: the record is withdrawn or still pending"
    assert instance_state.confirmed_set(root, instance) is None


def test_a_round_for_an_instance_with_no_state_says_and_marks_nothing(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    instance_state.ensure_state_root(root)
    targets, responses = _round(monkeypatch, root, instance)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    assert TASKS.take_notice() is None
    assert not list((root / "instances").iterdir())


def test_the_helpers_the_round_reaches_are_the_ones_of_instance_state():
    assert _scope()["forget_cache"] is TASKS.forget_cache


def test_a_state_replaced_during_the_round_that_cannot_be_read_afterwards_leaves_no_eligible_record_and_is_not_called_gone(tmp_path, monkeypatch):
    """The stamp of the state changed while the round ran, and the look at what is there now FAILED: not "gone", and not to be selected again once reads recover."""
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    job.during_send = lambda: _state(job.root, instance, cache=None)  # a full push replaces the state with one that holds no cache
    real = TASKS.confirmed_set
    calls = []

    def flaky(root, host, uncertain=None, owner=None):
        calls.append(1)
        if len(calls) >= 3:  # the targets, `had_state`, then the look after the stamp changed
            uncertain.append(OSError(errno.EIO, "the read failed"))
            return None
        return real(root, host, uncertain, owner)

    monkeypatch.setattr(TASKS, "confirmed_set", flaky)
    job.run()
    assert len(calls) >= 3
    record = instance_state.read_record_checked(instance_state.record_path(job.root, instance))[0]
    assert record is None or record.owner is not None
    line = TASKS.take_notice()
    assert line is not None and "OSError (EIO)" in line and "is no longer there" not in line, line


def test_a_promotion_that_fails_with_an_unexpected_exception_still_invalidates_the_older_cache(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    state = _state(job.root, instance, cache="old")

    def broken(*_args, **_kwargs):
        raise KeyError("not an OSError or a ValueError")

    monkeypatch.setitem(_scope(), "install_set", broken)
    job.run()
    manifest = instance_state.read_manifest(state)
    assert manifest is not None and "cache" not in manifest["kinds"] and "cache" in manifest["not_held"], "the older cache is no longer what a restore sends"
    line = TASKS.take_notice()
    assert line is not None and "KeyError" in line and "cannot be put back on bw-1" in line, line
