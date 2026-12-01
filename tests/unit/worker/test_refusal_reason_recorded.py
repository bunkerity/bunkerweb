"""The worker half of the refusal reasons: a run that refused to push records WHY, and a put-back names a directory it did not send.

`push-configs` hands the line it logged for a refusal (`instance_state.note_refusal`, right before it exits 2) and `execute_job` stores it as the reason of the
failed run, instead of `Job exited with code 2`. It uses the existing `Jobs_runs.error` column: no model change, no migration. A success stores none.
Loaded like `test_execute_job_deferral_reason.py` (celery and redis are not in the unit venv).
"""

import pytest
from test_execute_job_deferral_reason import JOB, TASKS as RUN_TASKS, _run, stub_runtime  # noqa: F401
from test_job_cache_recovery import _state
from test_round_state_read_validation import _errors, put_back  # noqa: F401
from test_delivery_guarantees import LOGGER, TASKS

import instance_state

LINE = (
    "Not pushing: /var/lib/bunkerweb/accepted is a symlink: this worker does not use it as its recovery state directory and nothing behind it was read or "
    "changed. Replace the link with a real directory, or remove it, to keep recovery copies. Nothing was sent; the next dispatch pushes again"
)


def _note(line):
    # The module `tasks` drains is the one it imported, which the suite's loaders may not share with this file's import.
    return RUN_TASKS.take_refusal.__globals__["note_refusal"](line)


@pytest.fixture(autouse=True)
def _clean():
    getattr(RUN_TASKS, "take_refusal", lambda: None)()
    yield
    getattr(RUN_TASKS, "take_refusal", lambda: None)()


def _refuse_then_exit(code=2, line=LINE):
    def run(_data):
        _note(line)
        raise SystemExit(code)

    return run


# ── B: the run row carries the reason ────────────────────────────────────────────────────────────────────────────────


def test_a_refusal_is_stored_as_the_reason_of_the_failed_run(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run.side_effect = _refuse_then_exit()
    call = _run(monkeypatch)
    assert call.args[1] is False
    assert call.kwargs["error"] == LINE


def test_a_failure_without_a_refusal_keeps_the_exit_code_reason(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        raise SystemExit(2)

    stub_runtime.run.side_effect = run
    call = _run(monkeypatch)
    assert call.args[1] is False and call.kwargs["error"] == "Job exited with code 2"


def test_a_successful_run_stores_no_reason_even_if_a_line_was_left(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        _note(LINE)
        return 0

    stub_runtime.run.side_effect = run
    call = _run(monkeypatch)
    assert call.args[1] is True and call.kwargs["error"] is None


def test_a_line_left_by_one_run_never_attaches_to_the_next(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run.side_effect = _refuse_then_exit()
    _run(monkeypatch)

    def run(_data):
        raise SystemExit(2)

    stub_runtime.run.side_effect = run
    call = _run(monkeypatch)
    assert call.kwargs["error"] == "Job exited with code 2"


def test_a_crash_after_a_line_was_noted_keeps_the_crash_reason(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        _note(LINE)
        raise RuntimeError("boom")

    stub_runtime.run.side_effect = run
    call = _run(monkeypatch)
    assert call.kwargs["error"] == "Job crashed: RuntimeError"


def test_the_stored_line_is_bounded(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run.side_effect = _refuse_then_exit(line="Not pushing: " + "x" * 5000)
    call = _run(monkeypatch)
    assert call.kwargs["error"].startswith("Not pushing: ") and len(call.kwargs["error"]) <= instance_state.REFUSAL_MAX_LENGTH


# ── A3: the put-back of the worker names a directory the manifest does not list, once ────────────────────────────────


def _warnings():
    return [str(call.args[0]) for call in LOGGER.warning.call_args_list if "does not list" in str(call.args[0])]


def test_an_unlisted_directory_in_the_state_is_named_once_by_a_put_back(put_back, monkeypatch):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    (state / "planted").mkdir()
    (state / "other").mkdir()
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is True
    (line,) = _warnings()
    assert "planted" in line and "other" in line and "bw-1" in line and "not sent" in line


def test_a_clean_state_logs_no_such_warning_on_a_put_back(put_back, monkeypatch):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is True
    assert _warnings() == []
    assert not _errors()
