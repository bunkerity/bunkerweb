"""No exception text on a FAILED run row, and the two text gaps a live lane found (FIX-ROW-11, BW-2731, BW-2742).

The worker log keeps the raw exception. The row of a run (`error`, shown by the UI and the API) is built from fixed sentences, hostnames, a closed list of causes and, for anything
else, the type name and the `errno` name (`instance_state.row_cause`). That holds for a failed row as it already did for a refusal, a notice and a deferral:

1. a job that crashed stores `Job crashed: <row_cause>`;
2. the reason the executor kept (`executor.last_error`) holds no exception message and no absolute path, and a failed row is never left without one;
3. a round that cannot update the recovery copy says why (the member names of a capture that held links), and logs a warning.
"""

import errno
import importlib.util
import logging
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER as ROUND_LOGGER, TASKS
from test_execute_job_deferral_reason import JOB, LOGGER as RUN_LOGGER, TASKS as RUN_TASKS, _Self, stub_runtime  # noqa: F401
from test_job_cache_recovery import Push, _instance, _state
from test_refused_round_reason import FakeDb

NASTY = "password=hunter2 token=abc /home/secret/keys/tls.key"
EXECUTOR = Path(__file__).resolve().parents[3] / "src" / "worker" / "executor.py"


def _logged(logger, level):
    return "\n".join(str(call.args[0]) for call in getattr(logger, level).call_args_list)


def _crash(monkeypatch, stub_runtime, exc):  # noqa: F811
    stub_runtime.run = Mock(side_effect=exc)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_LOGGER.reset_mock()
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    (row,) = db.rows
    return row


# ── 1. a crashed job ──────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "exc, cause",
    [
        (RuntimeError(NASTY), "RuntimeError"),
        (OSError(errno.EACCES, NASTY, "/home/secret/keys/tls.key"), "PermissionError (EACCES)"),
        (KeyError("/home/secret/keys/tls.key"), "KeyError"),
    ],
)
def test_a_crash_stores_the_type_and_errno_name_and_the_log_keeps_the_message_and_the_traceback(stub_runtime, monkeypatch, exc, cause):  # noqa: F811
    row = _crash(monkeypatch, stub_runtime, exc)
    assert row["success"] is False
    assert row["error"] == f"Job crashed: {cause}"
    for bad in ("hunter2", "token=abc", "/home/secret", "tls.key"):
        assert bad not in row["error"]
    logged = _logged(RUN_LOGGER, "error")
    assert "secret/keys/tls.key" in logged, "the worker log keeps the raw exception"
    assert "Traceback (most recent call last)" in logged, "and its traceback"


def test_the_class_name_of_a_crash_is_bounded_and_one_line(stub_runtime, monkeypatch):  # noqa: F811
    row = _crash(monkeypatch, stub_runtime, type("Weird\nName" + "x" * 200, (Exception,), {})("boom"))
    assert row["error"].startswith("Job crashed: WeirdName") and "\n" not in row["error"] and len(row["error"]) <= len("Job crashed: ") + 60


# ── 2. the reason the executor kept ───────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def executor_module(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("bw_worker_executor_row", EXECUTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ALLOWED_ROOTS", (tmp_path,))
    return module


def _plugin(tmp_path, files):
    jobs = tmp_path / "secret-plugin-dir" / "jobs"
    jobs.mkdir(parents=True)
    for name, body in files.items():
        (jobs / name).write_text(body)
    return tmp_path / "secret-plugin-dir"


def _executor(module, caplog):
    caplog.set_level(logging.ERROR)
    return module.JobExecutor(logging.getLogger("row-executor"))


def _clean_row(text, tmp_path):
    assert text, "a failed run is never left without a reason"
    for bad in (str(tmp_path), "secret-plugin-dir", "hunter2", "/home/secret", "marker-job"):
        assert bad not in text, (bad, text)
    assert "/" not in text and "\n" not in text


def test_a_job_file_outside_the_jobs_directory_stores_no_path(tmp_path, executor_module, caplog):
    plugin = _plugin(tmp_path, {"run.py": "x = 1\n"})
    ex = _executor(executor_module, caplog)
    assert ex.run({"name": "marker-job", "path": str(plugin), "file": "../marker-job-escape.py"}) == 2
    _clean_row(ex.last_error, tmp_path)
    assert "jobs directory" in ex.last_error
    assert "marker-job-escape.py" in caplog.text and str(plugin) in caplog.text, "the log keeps the path"


def test_a_job_path_outside_the_allowed_roots_stores_no_path(tmp_path, executor_module, caplog, monkeypatch):
    plugin = _plugin(tmp_path, {"marker-job.py": "x = 1\n"})
    monkeypatch.setattr(executor_module, "ALLOWED_ROOTS", (tmp_path / "elsewhere",))
    ex = _executor(executor_module, caplog)
    assert ex.run({"name": "marker-job", "path": str(plugin), "file": "marker-job.py"}) == 2
    _clean_row(ex.last_error, tmp_path)
    assert "outside allowed job directories" in ex.last_error
    assert str(plugin) in caplog.text


def test_a_missing_job_file_stores_no_path(tmp_path, executor_module, caplog):
    plugin = _plugin(tmp_path, {})
    ex = _executor(executor_module, caplog)
    assert ex.run({"name": "marker-job", "path": str(plugin), "file": "marker-job.py"}) == 2
    _clean_row(ex.last_error, tmp_path)
    assert "not found" in ex.last_error
    assert "marker-job.py" in caplog.text and str(plugin) in caplog.text


def test_a_job_module_that_cannot_be_specified_stores_no_path(tmp_path, executor_module, caplog):
    plugin = _plugin(tmp_path, {"marker-job.txt": "x = 1\n"})
    ex = _executor(executor_module, caplog)
    assert ex.run({"name": "marker-job", "path": str(plugin), "file": "marker-job.txt"}) == 2
    _clean_row(ex.last_error, tmp_path)
    assert "Cannot create module spec" in caplog.text and str(plugin) in caplog.text


@pytest.mark.parametrize(
    "raising, cause",
    [(f"raise RuntimeError({NASTY!r})", "RuntimeError"), (f"raise OSError(13, {NASTY!r}, '/home/secret/keys/tls.key')", "PermissionError (EACCES)")],
)
def test_a_job_that_raises_stores_its_type_and_errno_name_and_the_log_keeps_the_message(tmp_path, executor_module, caplog, raising, cause):
    plugin = _plugin(tmp_path, {"boom.py": raising + "\n"})
    ex = _executor(executor_module, caplog)
    assert ex.run({"name": "boom", "path": str(plugin), "file": "boom.py"}) == 2
    assert ex.last_error == f"Job 'boom' failed: {cause}"
    assert "hunter2" in caplog.text, "the worker log keeps the raw exception"
    assert "Traceback (most recent call last)" in caplog.text
    assert str(plugin / "jobs" / "boom.py") in caplog.text


def test_every_site_that_sets_last_error_is_covered_here():
    """If a site is added to the executor, this test names it: it needs a case above and a fixed sentence."""
    source = EXECUTOR.read_text()
    assert source.count("self._fail(") == 5, "a new `_fail` site needs its own row sentence and a test in this file"
    assert source.count("self.last_error = ") == 3  # __init__, run(), _fail()


@pytest.mark.parametrize("last_error", [None, "", Mock()])
def test_a_failed_run_is_never_left_without_a_reason(stub_runtime, monkeypatch, last_error):  # noqa: F811
    stub_runtime.run = Mock(return_value=2)
    stub_runtime.last_error = last_error
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    (row,) = db.rows
    assert row["success"] is False
    assert isinstance(row["error"], str) and row["error"], row
    assert "worker log" in row["error"], "it sends the operator to the log"


def test_a_reason_the_executor_kept_still_reaches_the_row_as_it_is(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=2)
    stub_runtime.last_error = "Job file not found"
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[0]["error"] == "Job file not found"


def test_a_successful_run_still_has_no_reason(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=0)
    stub_runtime.last_error = None
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[0]["error"] is None


# ── 3. a round that cannot update the recovery copy ───────────────────────────────────────────────────────────────────


def test_a_round_that_cannot_update_the_copy_names_the_members_and_logs_a_warning(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    job = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(job.root, instance, cache="old")
    victim = tmp_path / "victim"
    victim.mkdir()
    job.during_send = lambda: (Path(job.sent_from[-1]) / "evil").symlink_to(victim)
    ROUND_LOGGER.reset_mock()
    job.run()
    line = TASKS.take_notice()
    assert line is not None
    assert "recovery copy of bw-1, bw-2 could not be updated with it (the capture held links that leave it or entries that are not regular files: " in line
    assert "regular files: cache/evil)" in line, line
    assert "the copy of the cache could not be built" not in line
    assert "victim" not in line and str(tmp_path) not in line
    warned = _logged(ROUND_LOGGER, "warning")
    assert "bw-1" in warned and "cache/evil" in warned, "the worker log says which copy and why"


def test_a_copy_that_cannot_be_built_for_another_reason_says_the_type_and_errno_name(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    scope = TASKS.promote_cache.__globals__
    real = scope["install_set"]

    def broken(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device: /var/lib/bunkerweb/accepted/instances/x")

    monkeypatch.setitem(scope, "install_set", broken)
    ROUND_LOGGER.reset_mock()
    job.run()
    monkeypatch.setitem(scope, "install_set", real)
    line = TASKS.take_notice()
    assert line is not None and "could not be updated with it (OSError (ENOSPC))" in line, line
    assert "/var/lib" not in line
    assert "No space left" in _logged(ROUND_LOGGER, "warning"), "the log keeps the raw exception"


def test_promote_cache_keeps_its_meaning_for_a_caller_that_asks_for_no_cause(tmp_path):
    import instance_state

    assert instance_state.promote_cache(tmp_path / "root", _instance("bw-1"), tmp_path) is False


# ── a job that exits with text, or with nothing ───────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code, success", [("download failed: token=abc", False), (None, True)])
def test_sys_exit_with_text_is_a_failure_and_a_bare_sys_exit_changes_nothing(stub_runtime, monkeypatch, code, success):  # noqa: F811
    publish = Mock()
    monkeypatch.setattr(RUN_TASKS, "_request_reload_debounced", publish)
    monkeypatch.setattr(RUN_TASKS, "_get_apis", Mock(return_value=Mock()))  # there is a fleet to publish to
    row = _crash(monkeypatch, stub_runtime, SystemExit(code))

    assert row["success"] is success
    publish.assert_not_called()
    assert "token=abc" not in str(row["error"])
    if code:
        assert "token=abc" in _logged(RUN_LOGGER, "error"), "the worker log keeps the text"
