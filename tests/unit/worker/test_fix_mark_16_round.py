"""FIX-MARK-16: the worker side of "mark first, clear last" (review round 46).

- a failed stamp read is a failure of that host, never "replaced by a newer state" (`tasks.py:850`, `:625`);
- a host that holds only `<key>.old` is tracked by the round (`tasks.py:605`);
- a failed full push keeps its primary failure and appends the at-risk host's warning (`tasks.py:1702`).
"""

import errno

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_execute_job_deferral_reason import JOB, TASKS as RUN_TASKS, _run, stub_runtime  # noqa: F401
from test_fix_row_14_round_invalidation import UNMARKED, _logged
from test_job_cache_recovery import Push, _instance, _state

import instance_state


@pytest.fixture(autouse=True)
def own_log_lines():
    """`LOGGER` is one Mock shared by every worker test file: an earlier test's warnings are not what these tests read."""
    LOGGER.reset_mock()


def _stamp_read_fails_on_call(monkeypatch, wanted: int):
    """The `wanted`-th call of `state_stamp` reads its manifest through a read that FAILS (`EIO`); every other call is the real one."""
    real = TASKS.state_stamp
    calls = []

    def stamp(root, instance, owner=None):
        calls.append(1)
        if len(calls) != wanted:
            return real(root, instance, owner=owner)
        scope = real.__globals__
        good = scope["open_regular_read"]

        def failing(path, **kwargs):
            if str(path).endswith("MANIFEST.json"):
                raise OSError(errno.EIO, "the read failed")
            return good(path, **kwargs)

        scope["open_regular_read"] = failing
        try:
            return real(root, instance, owner=owner)
        finally:
            scope["open_regular_read"] = good

    monkeypatch.setattr(TASKS, "state_stamp", stamp)
    return calls


def test_a_stamp_read_that_failed_when_the_round_began_is_not_a_newer_state(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    _stamp_read_fails_on_call(monkeypatch, 1)
    job.run()
    assert "keeping the newer state" not in _logged("warning"), "a failed read is not two different stamps"
    line = TASKS.take_notice()
    assert line is not None and "bw-1" in line and "OSError (EIO)" in line, line


def test_a_stamp_read_that_failed_when_the_round_ended_is_not_a_newer_state(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    _stamp_read_fails_on_call(monkeypatch, 2)
    job.run()
    assert "keeping the newer state" not in _logged("warning")
    line = TASKS.take_notice()
    assert line is not None and "OSError (EIO)" in line and "is no longer there" not in line, line


def test_a_host_that_holds_only_its_old_directory_is_tracked_and_never_gets_the_older_state_back(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    state = _state(job.root, instance, cache="old")
    state.rename(state.with_name(state.name + ".old"))  # an interrupted swap: no `<key>`, only `<key>.old`
    job.run()
    with instance_state.state_lock(job.root):
        instance_state.sweep_root(job.root)
    assert job.cache_of(instance) in (None, {"job.txt": "new"}), "the older cache is not what a restore would send after the round"


def test_a_failed_full_push_keeps_its_primary_failure_and_appends_the_at_risk_warning(stub_runtime, monkeypatch):  # noqa: F811
    primary = "The reload failed on at least one instance. On bw-2 the last accepted files could not be put back. The change stays pending"
    at_risk = instance_state.recovery_copy_notice(["bw-1"], instance_state.unmarked_cause("OSError (EIO)"))

    def run(_data):
        RUN_TASKS.take_refusal.__globals__["note_refusal"](primary)
        RUN_TASKS.take_refusal.__globals__["note_notice"](at_risk)
        raise SystemExit(2)

    stub_runtime.run.side_effect = run
    call = _run(monkeypatch)
    error = call.kwargs["error"]
    assert call.args[1] is False and error.startswith(primary), error
    assert UNMARKED in error and "an older state may be put back on bw-1" in error, error
    assert len(error) <= instance_state.REFUSAL_MAX_LENGTH + 40


def test_a_failed_full_push_with_an_ordinary_notice_stores_the_refusal_only(stub_runtime, monkeypatch):  # noqa: F811
    primary = "The reload failed on at least one instance. The change stays pending"

    def run(_data):
        RUN_TASKS.take_refusal.__globals__["note_refusal"](primary)
        RUN_TASKS.take_refusal.__globals__["note_notice"](instance_state.recovery_copy_notice(["bw-1"], "OSError (EIO)"))
        raise SystemExit(2)

    stub_runtime.run.side_effect = run
    assert _run(monkeypatch).kwargs["error"] == primary


def test_a_failed_full_push_row_never_cuts_the_at_risk_text_and_cuts_the_primary_failure_first(stub_runtime, monkeypatch):  # noqa: F811
    primary = "The reload failed on at least one instance. " + "x" * 400
    at_risk = instance_state.recovery_copy_notice(["bw-1"], instance_state.unmarked_cause(""))

    def run(_data):
        RUN_TASKS.take_refusal.__globals__["note_refusal"](primary)
        RUN_TASKS.take_refusal.__globals__["note_notice"](at_risk)
        raise SystemExit(2)

    stub_runtime.run.side_effect = run
    error = _run(monkeypatch).kwargs["error"]
    assert error.endswith(at_risk), "the at-risk warning is whole, at the end"
    assert error.startswith("The reload failed on at least one instance.") and len(error) <= instance_state.REFUSAL_MAX_LENGTH, error


def test_a_failed_full_push_whose_at_risk_text_leaves_no_room_keeps_the_exit_code_reason_and_the_text_whole(stub_runtime, monkeypatch):  # noqa: F811
    at_risk = "A" * 430 + " " + UNMARKED  # 480 characters: 18 are left for the primary failure, which is too few to say anything

    def run(_data):
        RUN_TASKS.take_refusal.__globals__["note_refusal"]("The reload failed on at least one instance. The change stays pending")
        RUN_TASKS.take_refusal.__globals__["note_notice"](at_risk)
        raise SystemExit(2)

    stub_runtime.run.side_effect = run
    error = _run(monkeypatch).kwargs["error"]
    assert error.startswith("Job exited with code 2") and error.endswith(at_risk), error


def test_a_host_with_only_its_old_directory_has_its_record_withdrawn_when_the_sweep_before_the_round_cannot_run(tmp_path, monkeypatch):
    """The lock is held elsewhere: nothing is swept, nothing is promoted, and the host that holds only `<key>.old` is still a target, so its record is withdrawn and the older state is not brought back."""
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    state = _state(job.root, instance, cache="old")
    state.rename(state.with_name(state.name + ".old"))

    def refuse(_root, *_args, **_kwargs):
        raise TASKS.StateLockError("held elsewhere")

    monkeypatch.setattr(TASKS, "state_lock", refuse)
    job.run()
    monkeypatch.undo()
    assert not instance_state.record_path(job.root, instance).exists(), "the host was a target and the lock failure withdrew its record"
    with instance_state.state_lock(job.root):
        instance_state.sweep_root(job.root)
    assert job.state(instance) is None


def test_the_sweep_before_the_targets_puts_an_interrupted_swap_back_and_the_round_updates_it(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    state = _state(job.root, instance, cache="old")
    state.rename(state.with_name(state.name + ".old"))
    job.run()
    assert job.cache_of(instance) == {"job.txt": "new"}, "the older state was put back, then it received the cache this round sent"
    record = instance_state.read_record_checked(instance_state.record_path(job.root, instance))[0]
    assert (
        record is not None and record.owner is None and record.generation == instance_state.read_manifest(state)["generation"]
    ), "the record names the state the round wrote, plain"
