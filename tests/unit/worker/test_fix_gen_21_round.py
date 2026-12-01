"""FIX-GEN-21 (review round 48, Rule B in the cache round): every actual destination is armed, and a host that could not be armed and that nothing settled is said on the row.

Item 1: the `BUNKERWEB_INSTANCES` fallback (no `bw_instances`) is a destination like any other: a record it has goes pending before the first byte. It is armed, never promoted or put back
(its identity is not validated), so it stays pending after a confirmed reload.
Item 6: a host whose record could not be set pending (`owner.unarmed`) and that no promotion, withdrawal or release on evidence settled is said on the stored row with the at-risk sentence,
whether the run row is a success or a failure.
"""

import errno
import shutil
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import OK, REFUSED, Push, _instance, _state

import instance_state


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for slot in (TASKS.take_refusal, TASKS.take_notice):
        slot()
    yield
    for slot in (TASKS.take_refusal, TASKS.take_notice):
        slot()


def _fail_arming(monkeypatch, *, times=None):
    """A pending record cannot be written (the first `times` writes when given, else every one); a plain record still can."""
    core = TASKS.begin_publication.__globals__  # the module the worker was loaded with, whichever object `import instance_state` gives this test
    real = core["_write_record"]
    failures = []

    def write(path, generation, owner=None):
        if owner is not None and (times is None or len(failures) < times):
            failures.append(path)
            raise OSError(errno.EIO, "injected")
        return real(path, generation, owner)

    monkeypatch.setitem(core, "_write_record", write)


# ── item 1: every destination is armed ────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_fallback_destination_is_armed_before_the_first_byte_and_never_promoted(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    del push.apis.bw_instances  # the BUNKERWEB_INSTANCES fallback: the caller carries no instance rows
    _state(push.root, instance, cache="old")
    seen = []
    push.during_send = lambda: seen.append(push.record_pending(instance))
    push.run()
    assert seen == [True], "the record was pending when the cache was sent"
    assert push.record_pending(instance), "armed, and not promoted: its identity is not validated, so nothing of it is put in service"
    assert push.state(instance) is None
    assert TASKS.take_notice() is None


def test_a_destination_of_the_database_list_that_has_only_a_record_is_armed_too(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    final = _state(push.root, instance, cache="old")
    shutil.rmtree(final)  # no state any more (`_may_hold_state` is False), and its record is still there
    seen = []
    push.during_send = lambda: seen.append(push.record_pending(instance))
    push.run()
    assert seen == [True]


# ── item 6: an unsettled host is said on the row ───────────────────────────────────────────────────────────────────────────────────────────────


def test_a_refused_host_that_could_not_be_armed_and_was_not_put_back_is_said_on_the_row(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    _fail_arming(monkeypatch)
    monkeypatch.setattr(TASKS, "_put_back_accepted_cache", lambda *a, **k: False)
    push.responses["bw-1"] = REFUSED
    with pytest.raises(RuntimeError):
        push.run()
    notice = TASKS.take_notice()
    assert notice and instance_state.OLDER_COPY_UNMARKED in notice and "bw-1" in notice, notice


def test_a_fallback_host_that_could_not_be_armed_is_said_on_the_row(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    del push.apis.bw_instances
    _state(push.root, instance, cache="old")
    _fail_arming(monkeypatch)
    push.run()
    notice = TASKS.take_notice()
    assert notice and instance_state.OLDER_COPY_UNMARKED in notice and "bw-1" in notice, notice


def test_a_failed_round_row_carries_the_notice_of_an_unsettled_host():
    notice = TASKS.unmarked_cause("")
    row = TASKS._row_reason(None, "Cache/reload failed: RoundFailure", notice)
    assert instance_state.OLDER_COPY_UNMARKED in row and row.startswith(TASKS.JOB_DEFERRAL_PREFIX)


def test_a_host_armed_late_by_its_promotion_is_settled_and_says_nothing(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    _fail_arming(monkeypatch, times=1)  # the arming before the send fails, the one of the promotion works
    push.run()
    assert push.cache_of(instance) == {"job.txt": "new"}
    assert TASKS.take_notice() is None, "a row of a run in which every host ended armed and settled is the row it always was"


def test_a_run_in_which_every_host_was_armed_stores_the_rows_it_always_stored(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    push = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    push.responses["bw-2"] = REFUSED
    with pytest.raises(RuntimeError):
        push.run()
    assert TASKS.take_notice() is None
    assert TASKS.take_refusal() is None


def test_a_round_the_lease_refused_settles_the_hosts_it_could_not_arm(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    root = tmp_path / "accepted"
    monkeypatch.setattr(TASKS, "STATE_ROOT", root)
    _state(root, instance, cache="old")
    owner = TASKS.Owner()
    api = Mock(endpoint="http://bw-1:5000")
    _fail_arming(monkeypatch)
    TASKS._begin_round([(instance, api)], owner, LOGGER)
    assert TASKS.unsettled_hosts(owner) == ["bw-1"]
    TASKS._release_round([(instance, api)], owner, LOGGER)  # nothing reached an instance: evidence (i)
    assert TASKS.unsettled_hosts(owner) == []


# ── the withdrawals settle ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_an_unreadable_state_withdraws_the_record_of_a_host_and_settles_it(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    root = tmp_path / "accepted"
    monkeypatch.setattr(TASKS, "STATE_ROOT", root)
    _state(root, instance, cache="old")
    owner = TASKS.Owner()
    _fail_arming(monkeypatch)
    TASKS._begin_round([(instance, Mock(endpoint="http://bw-1:5000"))], owner, LOGGER)
    assert TASKS.unsettled_hosts(owner) == ["bw-1"]
    TASKS._unreadable_state_cause(instance, OSError(errno.EIO, "x"), LOGGER, owner)
    assert TASKS.unsettled_hosts(owner) == []


def test_a_state_lock_that_cannot_be_taken_withdraws_the_records_and_settles_the_hosts(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    root = tmp_path / "accepted"
    monkeypatch.setattr(TASKS, "STATE_ROOT", root)
    _state(root, instance, cache="old")
    owner = TASKS.Owner()
    api = Mock(endpoint="http://bw-1:5000")
    _fail_arming(monkeypatch)
    TASKS._begin_round([(instance, api)], owner, LOGGER)

    def timed_out(_root):
        raise TASKS.StateLockError("timed out")

    monkeypatch.setattr(TASKS, "state_lock", timed_out)
    TASKS._keep_cache_recovery([(instance, api)], None, None, {"bw-1": OK}, LOGGER, None, {}, owner)
    assert TASKS.unsettled_hosts(owner) == []
    assert TASKS.take_notice() is not None, "the withdrawal made the cache unkept for that host, as it always did"
