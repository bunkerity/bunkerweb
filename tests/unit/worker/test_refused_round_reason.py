"""A job-driven cache round that is refused says so on the run row of the job that asked for it (BW-2629, case A).

A job that exits 1 has its run row written as a success BEFORE the round (`_request_reload_debounced`) runs. When the round refuses to go ahead (a linked state
root, a publication that still owns the instances) it logs why and leaves the push owed, and the API and the web UI used to show a plain `Success`. The round now
hands the line it logged to `execute_job` through the channel the full push already uses (`instance_state.note_refusal`), and `execute_job` writes it onto the
ORIGINATING row, found by the id `add_job_run` handed back, in the form of a deferral (`deferred: <line>`): the push stays owed and is retried, which is what the
existing "Deferred" pill says. The row stays a success; a newer row of the same job is never touched.
"""

import pytest
from test_execute_job_deferral_reason import JOB, LOGGER as RUN_LOGGER, TASKS as RUN_TASKS, _Self, stub_runtime  # noqa: F401
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import Push, _instance, _state
from unittest.mock import Mock

from jobs import JOB_DEFERRAL_PREFIX, note_deferral

LINE = (
    "Not pushing the cache: /var/lib/bunkerweb/accepted is a symlink: this worker does not use it as its recovery state directory and nothing behind it was "
    "read or changed. Replace the link with a real directory, or remove it, to keep recovery copies. Nothing was sent; recording the cache push as owed"
)
READ_ONLY = "The database is read-only, the changes will not be saved"


def _note(line):
    return RUN_TASKS.take_refusal.__globals__["note_refusal"](line)


def _owed():
    """What the real round does once the broker holds the debt of its push (`instance_state.note_owed`): only then may the row say `deferred: `."""
    return RUN_TASKS.take_refusal.__globals__["note_owed"]()


@pytest.fixture(autouse=True)
def _clean():
    for tasks in (RUN_TASKS, TASKS):
        tasks.take_refusal()
    yield
    for tasks in (RUN_TASKS, TASKS):
        tasks.take_refusal()


class FakeDb:
    """The run table as the worker sees it: ids, a success flag, a reason, and the one update the worker may ask for."""

    def __init__(self, readonly=False):
        self.rows = []
        self.updates = []
        self.readonly = readonly
        self.update_raises: Exception | None = None

    def add_job_run(self, name, success, start, end, error=None, run_id_out=None):
        if self.readonly:
            return READ_ONLY
        row = {"id": len(self.rows) + 1, "name": name, "success": success, "error": error}
        self.rows.append(row)
        if run_id_out is not None:
            run_id_out.append(row["id"])
        return ""

    def update_job_run_error(self, run_id, error):
        self.updates.append((run_id, error))
        if self.update_raises is not None:
            raise self.update_raises
        if self.readonly:
            return READ_ONLY
        for row in self.rows:
            if row["id"] == run_id and row["success"]:
                row["error"] = error
                return ""
        return "no such run"


def _drive(monkeypatch, db, round_):
    """One `execute_job` whose job exits `ret` and whose cache round is `round_`."""
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    monkeypatch.setattr(RUN_TASKS, "_get_apis", lambda *_args: Mock())
    monkeypatch.setattr(RUN_TASKS, "_request_reload_debounced", round_)
    return RUN_TASKS.execute_job(_Self(), dict(JOB, name="bunkernet-cleanup-stats"))


def _refusing_round(line=LINE):
    def round_(apis, broker_url, logger):
        _note(line)
        _owed()

    return round_


def test_a_refused_round_is_written_on_the_row_of_the_job_that_asked_for_it(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()
    _drive(monkeypatch, db, _refusing_round())
    (row,) = db.rows
    assert row["success"] is True, "the run stays a success: the job did its work"
    assert row["error"] == f"{JOB_DEFERRAL_PREFIX}{LINE}"
    assert db.updates == [(row["id"], f"{JOB_DEFERRAL_PREFIX}{LINE}")]


def test_a_newer_row_of_the_same_job_written_meanwhile_is_not_touched(stub_runtime, monkeypatch):  # noqa: F811
    """The reviewer's condition: by id, never 'the latest run of that job' -- a newer dispatch can exist when the round ends."""
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()

    def round_(apis, broker_url, logger):
        db.add_job_run("bunkernet-cleanup-stats", True, None, None, error=None)  # an overlapping dispatch finished first
        _note(LINE)
        _owed()

    _drive(monkeypatch, db, round_)
    older, newer = db.rows
    assert older["error"] == f"{JOB_DEFERRAL_PREFIX}{LINE}"
    assert newer["error"] is None


def test_a_confirmed_round_stores_nothing(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()
    _drive(monkeypatch, db, lambda apis, broker_url, logger: None)
    assert db.rows[0]["error"] is None and db.updates == []


def test_a_line_noted_by_the_job_itself_is_not_taken_for_a_refusal_of_the_round(stub_runtime, monkeypatch):  # noqa: F811
    """A full push's refusal is drained before the round; it never lands on a row through this path."""

    def run(_data):
        _note("Not pushing: something the job refused")
        return 1

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    _drive(monkeypatch, db, lambda apis, broker_url, logger: None)
    assert db.rows[0]["error"] is None and db.updates == []


def test_a_round_that_raises_after_refusing_still_leaves_nothing_for_the_next_run(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)

    def round_(apis, broker_url, logger):
        _note(LINE)
        raise RuntimeError("Failed to send /var/cache/bunkerweb to BunkerWeb instances")

    _drive(monkeypatch, FakeDb(), round_)
    assert RUN_TASKS.take_refusal() is None, "taken whatever the round did"


def test_a_job_deferral_and_a_refusal_are_both_kept(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        note_deferral("the job cache could not be rewritten")
        return 1

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    _drive(monkeypatch, db, _refusing_round())
    assert db.rows[0]["error"] == f"{JOB_DEFERRAL_PREFIX}the job cache could not be rewritten; {LINE}"


def test_a_failed_run_keeps_its_own_reason_when_the_round_refuses(stub_runtime, monkeypatch):  # noqa: F811
    """Exit 3 (changed material, run failed) still publishes; the failure already shows, and stays the reason."""
    stub_runtime.run = Mock(side_effect=SystemExit(3))
    db = FakeDb()
    _drive(monkeypatch, db, _refusing_round())
    (row,) = db.rows
    assert row["success"] is False and row["error"].startswith("Job exited with code 3")
    assert db.updates == []


def test_a_read_only_database_neither_crashes_nor_asks_for_an_update(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb(readonly=True)
    RUN_LOGGER.reset_mock()
    result = _drive(monkeypatch, db, _refusing_round())
    assert result["success"] is True and db.rows == [] and db.updates == [], "no row was written, so there is no id to update"
    assert any(
        "Failed to record job run" in str(call) and READ_ONLY in str(call) for call in RUN_LOGGER.error.call_args_list
    ), "the existing report of a refused insert"


def test_an_update_the_database_refuses_is_logged_and_nothing_more(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()
    original = db.update_job_run_error
    db.update_job_run_error = lambda run_id, error: (original(run_id, error), READ_ONLY)[1]
    RUN_LOGGER.reset_mock()
    result = _drive(monkeypatch, db, _refusing_round())
    assert result["success"] is True and result["return_code"] == 1
    assert any("Could not record the refusal" in str(call) and READ_ONLY in str(call) for call in RUN_LOGGER.warning.call_args_list)


def test_an_update_that_raises_never_breaks_the_run(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()
    db.update_raises = RuntimeError("db gone")
    RUN_LOGGER.reset_mock()
    result = _drive(monkeypatch, db, _refusing_round())
    assert result["success"] is True and result["return_code"] == 1
    assert any("Could not record the refusal" in str(call) and "db gone" in str(call) for call in RUN_LOGGER.warning.call_args_list)


# ── the round itself hands over the line it logged ───────────────────────────────────────────────────────────────────


def _logged(level, needle):
    return [str(call.args[0]) for call in level.call_args_list if needle in str(call.args[0])]


def test_a_linked_state_root_hands_its_logged_line_to_the_caller(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    victim = tmp_path.resolve() / "victim"
    _state(victim, instance, cache="precious")
    installed = tmp_path.resolve() / "var" / "lib" / "bunkerweb" / "accepted"
    installed.parent.mkdir(parents=True)
    installed.symlink_to(victim)
    job = Push(tmp_path, monkeypatch, [instance])
    monkeypatch.setattr(TASKS, "STATE_ROOT", installed)
    LOGGER.reset_mock()
    job.run()
    (logged,) = _logged(LOGGER.error, "Not pushing the cache")
    # The row carries the same refusal without the path of the exception (FIX-REASON-7); the log keeps the exception's own words.
    assert TASKS.take_refusal() == (
        "Not pushing the cache: the recovery state directory of this worker, or the directory of its instances, is a symbolic link. Nothing was sent"
    )
    assert "precious" not in logged and "bw-1" not in logged, "no content of the state in the line"


def test_a_publication_that_still_owns_the_instances_hands_its_logged_line_to_the_caller(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    monkeypatch.setattr(TASKS, "publication_lock", Mock(side_effect=TASKS.StateLockError("the lock is still held after 600 s")))
    LOGGER.reset_mock()
    job.run()
    (logged,) = _logged(LOGGER.warning, "Another publication still owns the instances")
    assert logged.startswith("Another publication still owns the instances (the lock is still held after 600 s)")
    assert TASKS.take_refusal() == "Another publication still owns the instances (the lock was still held when the wait ran out); nothing was sent"
    assert job.sent_from == []


def test_a_round_that_goes_ahead_hands_over_nothing(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")
    job.run()
    assert TASKS.take_refusal() is None


def test_a_round_left_to_a_running_push_hands_over_nothing(tmp_path, monkeypatch):
    """Not a refusal: a configuration push is in flight and will carry the cache itself."""
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    monkeypatch.setattr(TASKS, "_push_configs_in_flight", lambda *_args: True)
    job.run()
    assert TASKS.take_refusal() is None and job.sent_from == []


# ── case B: the line of a full push whose reload failed is the reason of the failed run ──────────────────────────────


def test_the_line_of_a_failed_reload_is_the_reason_of_the_failed_run(stub_runtime, monkeypatch):  # noqa: F811
    import instance_state

    line = instance_state.reload_refusal_line(["bw-1"], [])

    def run(_data):
        _note(line)
        raise SystemExit(2)

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    (row,) = db.rows
    assert row["success"] is False and row["error"] == line


def test_a_crash_keeps_its_own_reason_over_the_line_of_a_failed_reload(stub_runtime, monkeypatch):  # noqa: F811
    import instance_state

    def run(_data):
        _note(instance_state.reload_refusal_line(["bw-1"], []))
        raise RuntimeError("boom")

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[0]["error"] == "Job crashed: RuntimeError"


def test_a_failed_run_without_any_reason_is_not_given_one_by_the_round(stub_runtime, monkeypatch):  # noqa: F811
    """Exit 3 as a plain return value: failed, published, and `last_error` empty. The row gets the fixed sentence that sends the operator to the log, and the round does not touch it."""
    stub_runtime.run = Mock(return_value=3)
    stub_runtime.last_error = None
    db = FakeDb()
    _drive(monkeypatch, db, _refusing_round())
    (row,) = db.rows
    assert row["success"] is False and row["error"] == RUN_TASKS.JOB_FAILED_NO_REASON
    assert db.updates == []
