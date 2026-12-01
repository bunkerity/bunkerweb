"""FIX-ROW-13, item 4: at the generic job boundaries the row gets the type name and the `errno` name only.

A job is third-party code: it can raise `CaptureHoldsLinks` itself, with any `names`. The member names of that exception are text the worker's own capture code produced
only where the worker constructs it (full push, round); the crash row and the executor's failure row never copy them.
"""

import importlib.util
import logging
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_execute_job_deferral_reason import JOB, LOGGER as RUN_LOGGER, TASKS as RUN_TASKS, _Self, stub_runtime  # noqa: F401
from test_refused_round_reason import FakeDb

import instance_state

MARKER = "marker-member-name-9f3a"
ABSOLUTE = "/home/secret/keys/tls.key"
EXECUTOR = Path(__file__).resolve().parents[3] / "src" / "worker" / "executor.py"


def _holds_links(links_class, names=(MARKER, ABSOLUTE)):
    refusal = links_class(22, f"{ABSOLUTE} holds links")
    refusal.names = tuple(names)
    return refusal


def _crash_row(monkeypatch, stub_runtime, exc):  # noqa: F811
    stub_runtime.run = Mock(side_effect=exc)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_LOGGER.reset_mock()
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    (row,) = db.rows
    return row


def test_a_job_that_raises_capture_holds_links_itself_stores_the_type_and_errno_name_only(monkeypatch, stub_runtime):  # noqa: F811
    links = RUN_TASKS.row_cause.__globals__["CaptureHoldsLinks"]  # the class of the module under test
    row = _crash_row(monkeypatch, stub_runtime, _holds_links(links))
    assert row["success"] is False
    assert row["error"] == "Job crashed: CaptureHoldsLinks (EINVAL)", row["error"]
    assert MARKER not in row["error"] and "/home" not in row["error"]


@pytest.mark.parametrize("names", [(MARKER,), (ABSOLUTE,), ("a\nb",), tuple(f"{MARKER}-{n}" for n in range(9))])
def test_no_member_name_of_a_job_raised_exception_reaches_the_crash_row(monkeypatch, stub_runtime, names):  # noqa: F811
    links = RUN_TASKS.row_cause.__globals__["CaptureHoldsLinks"]
    row = _crash_row(monkeypatch, stub_runtime, _holds_links(links, names))
    assert row["error"] == "Job crashed: CaptureHoldsLinks (EINVAL)"


@pytest.fixture
def executor_module(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("bw_worker_executor_fix_row_13", EXECUTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ALLOWED_ROOTS", (tmp_path,))
    return module


def test_a_job_module_that_raises_capture_holds_links_stores_no_member_name(tmp_path, executor_module, caplog):
    jobs = tmp_path / "plugin" / "jobs"
    jobs.mkdir(parents=True)
    (jobs / "boom.py").write_text(
        "from instance_state import CaptureHoldsLinks\n"
        "refusal = CaptureHoldsLinks(22, 'x')\n"
        f"refusal.names = ({MARKER!r}, {ABSOLUTE!r})\n"
        "raise refusal\n"
    )
    caplog.set_level(logging.ERROR)
    ex = executor_module.JobExecutor(logging.getLogger("fix-row-13"))
    assert ex.run({"name": "boom", "path": str(tmp_path / "plugin"), "file": "boom.py"}) == 2
    assert ex.last_error == "Job 'boom' failed: CaptureHoldsLinks (EINVAL)", ex.last_error
    assert MARKER not in ex.last_error and "/home" not in ex.last_error


def test_the_member_names_stay_on_the_rows_built_where_the_worker_constructs_the_exception():
    """`row_cause` keeps naming the members of the capture the worker itself refused (full push, round); only the generic boundaries stop copying them."""
    exc = _holds_links(instance_state.CaptureHoldsLinks, ("cache/evil",))
    assert instance_state.row_cause(exc).endswith(": cache/evil")


def test_the_two_generic_job_boundaries_use_row_kind_and_no_other_row_cause():
    """Which form every call site uses (the table in the report): the crash row and the executor's failure row take the type form; the sites that construct the exception keep `row_cause`."""
    import ast

    def calls_in(path, function):
        tree = ast.parse(Path(path).read_text())
        node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function)
        return {c.func.id for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}

    tasks = EXECUTOR.with_name("tasks.py")
    assert "row_kind" in calls_in(tasks, "execute_job") and "row_cause" not in calls_in(tasks, "execute_job")
    assert "row_kind" in calls_in(EXECUTOR, "run") and "row_cause" not in calls_in(EXECUTOR, "run")
    for constructs_itself in ("_round_failure_line", "_request_reload_debounced"):
        assert "row_kind" not in calls_in(tasks, constructs_itself)
