"""FIX-GEN-17 (review round 47): the worker side of "a recovery state is eligible only through a record that names its generation".

- `tasks.py:916`: the sweep lock failed once, the update lock was taken later: a host with only `<key>.old` has nothing to promote or invalidate, and the next sweep restored the older cache;
- `tasks.py:1750`: a failed full push whose at-risk notice has no refusal beside it still says it.
"""

from test_delivery_guarantees import TASKS
from test_execute_job_deferral_reason import TASKS as RUN_TASKS, _run, stub_runtime  # noqa: F401
from test_fix_row_14_round_invalidation import UNMARKED
from test_job_cache_recovery import Push, _instance, _state

import instance_state


def test_a_host_with_only_its_old_directory_is_settled_under_the_update_lock_when_the_sweep_lock_failed_once(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    state = _state(job.root, instance, cache="old")
    state.rename(state.with_name(state.name + ".old"))  # an interrupted swap: no `<key>`, only `<key>.old`
    real = TASKS.state_lock
    calls = []

    def lock(root, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:  # the sweep before the targets
            raise TASKS.StateLockError("held elsewhere")
        return real(root, *args, **kwargs)

    monkeypatch.setattr(TASKS, "state_lock", lock)
    job.run()
    monkeypatch.undo()
    line = TASKS.take_notice()
    with instance_state.state_lock(job.root):
        instance_state.sweep_root(job.root)
    assert job.cache_of(instance) in (None, {"job.txt": "new"}), "the next sweep brought the older cache back over what the instance now runs"
    assert line is not None and "bw-1" in line, "the row says that the copy of this host is not usable"


def test_a_failed_full_push_with_an_at_risk_notice_and_no_refusal_says_it(stub_runtime, monkeypatch):  # noqa: F811
    at_risk = instance_state.recovery_copy_notice(["bw-1"], instance_state.unmarked_cause("OSError (EIO)"))

    def run(_data):
        RUN_TASKS.take_refusal.__globals__["note_notice"](at_risk)
        raise SystemExit(2)  # the mixed-push path: exit 2, an at-risk notice, no refusal

    stub_runtime.run.side_effect = run
    error = _run(monkeypatch).kwargs["error"]
    assert error.startswith("Job exited with code 2") and UNMARKED in error and "an older state may be put back on bw-1" in error, error
