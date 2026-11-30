"""The reason of a job run can be added to the row afterwards, by the id of that row.

A job that exits 1 has its run row written as a success BEFORE the worker's cache round runs. When the round is refused, the reason has to land on that very
row, found by its primary key: "the latest run of that job" can be a newer, overlapping dispatch. `add_job_run` hands the id of the row it wrote back through
an optional out-parameter (its return value, an error string, is unchanged for every caller); `update_job_run_error` writes the reason by that id. No schema
change: it is the existing `Jobs_runs.error` column.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from db_methods.jobs import JOB_RUN_ERROR_MAX_LENGTH  # type: ignore
from fixtures.seed import seed_minimal, session
from model import Jobs, Jobs_runs  # type: ignore

DT = datetime(2024, 1, 1, tzinfo=timezone.utc)
LINE = "deferred: Not pushing the cache: /var/lib/bunkerweb/accepted is a symlink. Nothing was sent; recording the cache push as owed"


@pytest.fixture
def jdb(db):
    seed_minimal(db)
    with session(db) as s:
        s.add(Jobs(name="otherjob", plugin_id="general", file_name="otherjob.py", every="hour"))
    return db


def _history(db, job="testjob"):
    return db.get_jobs()[job]["history"]


def _write_run(db, success=True, start=DT, error=None, job="testjob", end=None):
    """Writes a run and returns whatever `add_job_run` hands out for finding it again (opaque to the test)."""
    ids = []
    assert db.add_job_run(job, success, start, end or start, error=error, run_id_out=ids) == ""
    assert len(ids) == 1
    return ids[0]


def _row_ids(db):
    with session(db) as s:
        return sorted(s.query(Jobs_runs.id).all())


def _forget_every_run(db):
    """The run history as the plugin update (or the excess-runs cleanup) empties it while a cache round waits."""
    assert db.cleanup_jobs_runs_excess(0).startswith("Removed")
    assert _row_ids(db) == []


def test_add_job_run_hands_back_the_id_of_the_row_it_wrote(jdb):
    first, second = _write_run(jdb), _write_run(jdb)
    assert first != second
    assert len(_history(jdb)) == 2


def test_the_return_value_of_add_job_run_is_unchanged_without_the_out_parameter(jdb):
    assert jdb.add_job_run("testjob", True, DT) == ""


def test_a_row_that_was_not_written_hands_back_no_id(jdb):
    ids = []
    jdb.readonly = True
    try:
        assert jdb.add_job_run("testjob", True, DT, run_id_out=ids) != ""
    finally:
        jdb.readonly = False
    assert ids == []
    assert _history(jdb) == []


def test_the_reason_lands_on_the_row_with_that_id_and_the_run_stays_a_success(jdb):
    run = _write_run(jdb)
    assert jdb.update_job_run_error(run, LINE) == ""
    (row,) = _history(jdb)
    assert row["success"] is True and row["error"] == LINE
    last = jdb.get_last_job_run("testjob")
    assert last["success"] is True and last["error"] == LINE, "the API reads the same row"


def test_a_newer_row_of_the_same_job_is_left_alone(jdb):
    """The reviewer's condition: update the originating run, never 'the latest run of that job name'."""
    older = _write_run(jdb, start=DT)
    newer = _write_run(jdb, start=DT + timedelta(minutes=1))
    assert newer != older
    assert jdb.update_job_run_error(older, LINE) == ""
    errors = sorted((str(row["start_date"]), row["error"]) for row in _history(jdb))
    assert [error for _start, error in errors] == [LINE, None], errors
    assert jdb.get_last_job_run("testjob")["error"] is None, "the newest run (the other dispatch) did not inherit the line"


def test_a_failed_row_is_never_rewritten(jdb):
    run = _write_run(jdb, success=False, error="Job crashed: boom")
    assert jdb.update_job_run_error(run, LINE) != ""
    assert _history(jdb)[0]["error"] == "Job crashed: boom"


def test_a_row_that_no_longer_exists_is_reported_not_raised(jdb):
    ref = _write_run(jdb)
    _forget_every_run(jdb)
    assert jdb.update_job_run_error(ref, LINE) != ""


def test_the_reason_is_bounded_like_every_other_reason(jdb):
    run = _write_run(jdb)
    assert jdb.update_job_run_error(run, "deferred: " + "x" * 10_000) == ""
    stored = _history(jdb)[0]["error"]
    assert len(stored) == JOB_RUN_ERROR_MAX_LENGTH and stored.endswith("...")


def test_a_read_only_database_reports_and_changes_nothing(jdb):
    run = _write_run(jdb)
    jdb.readonly = True
    try:
        assert jdb.update_job_run_error(run, LINE) != ""
    finally:
        jdb.readonly = False
    assert _history(jdb)[0]["error"] is None


# ── the run that was written is the run that is updated: a deleted id can be given to another row ──────────────────────


def _reused_id(db, db_engine, make_new):
    """Writes a run, deletes the history, writes `make_new()`: returns (originating ref, the id it had, the reused id)."""
    ref = _write_run(db)
    (old,) = _row_ids(db)
    _forget_every_run(db)
    make_new()
    (new,) = _row_ids(db)
    if db_engine == "sqlite":
        assert new == old, "SQLite gives the freed id to the next row: without it this test proves nothing"
    elif new != old:
        pytest.skip(f"{db_engine} does not reuse a deleted id")
    return ref


def test_a_delayed_update_never_lands_on_another_job_that_received_the_reused_id(jdb, db_engine):
    ref = _reused_id(jdb, db_engine, lambda: _write_run(jdb, job="otherjob"))
    assert jdb.update_job_run_error(ref, LINE) != "", "nothing was recorded"
    (row,) = _history(jdb, "otherjob")
    assert row["error"] is None and row["success"] is True


@pytest.mark.parametrize("moved", ["start", "end"])
def test_a_delayed_update_never_lands_on_a_row_of_the_same_job_with_other_timestamps(jdb, db_engine, moved):
    later = DT + timedelta(minutes=5)
    new = {"start": lambda: _write_run(jdb, start=later, end=DT), "end": lambda: _write_run(jdb, start=DT, end=later)}[moved]
    ref = _reused_id(jdb, db_engine, new)
    assert jdb.update_job_run_error(ref, LINE) != ""
    (row,) = _history(jdb)
    assert row["error"] is None


def test_the_originating_row_is_still_updated_after_the_others_around_it_changed(jdb):
    """Control: the id and the timestamps are those of the row, so a deletion of OTHER rows changes nothing for it."""
    kept = _write_run(jdb, start=DT + timedelta(microseconds=123456, seconds=7))
    other = _write_run(jdb, job="otherjob")
    assert other is not None
    with session(jdb) as s:
        s.query(Jobs_runs).filter(Jobs_runs.job_name == "otherjob").delete()
    assert jdb.update_job_run_error(kept, LINE) == ""
    (row,) = _history(jdb)
    assert row["error"] == LINE and row["success"] is True


def test_a_failed_row_that_took_the_reused_id_is_not_rewritten_either(jdb, db_engine):
    ref = _reused_id(jdb, db_engine, lambda: _write_run(jdb, success=False, error="Job crashed: boom"))
    assert jdb.update_job_run_error(ref, LINE) != ""
    assert _history(jdb)[0]["error"] == "Job crashed: boom"


def test_a_second_row_of_the_same_job_with_the_same_timestamps_is_left_alone(jdb):
    """Only the id tells two otherwise identical runs apart (overlapping dispatches that started and ended in the same instant)."""
    first = _write_run(jdb)
    _write_run(jdb)
    assert jdb.update_job_run_error(first, LINE) == ""
    assert sorted(str(row["error"]) for row in _history(jdb)) == sorted([LINE, "None"])


# ── the reference is read back from the database, inside the insert transaction ────────────────────────────────────────
#
# Both production session factories use `expire_on_commit=False`: the attributes of a row that was just committed are the caller's own Python values, and
# reading them issues no statement. The reference must come from the database, and before the commit (a re-read after it reopens the id-reuse race).

FRACTION = timedelta(microseconds=123456)


class _Statements:
    """The statement log of one engine: INSERT / SELECT / COMMIT of `bw_jobs_runs`, in the order they were issued."""

    def __init__(self, engine):
        self.engine, self.log = engine, []
        event.listen(engine, "before_cursor_execute", self._statement)
        event.listen(engine, "commit", self._commit)

    def _statement(self, _conn, _cursor, statement, *_rest):
        text = " ".join(statement.split()).upper()
        if "BW_JOBS_RUNS" in text and text.startswith(("INSERT", "SELECT", "UPDATE")):
            self.log.append(text.split()[0])

    def _commit(self, _conn):
        self.log.append("COMMIT")

    def forget(self):
        self.log.clear()

    def close(self):
        event.remove(self.engine, "before_cursor_execute", self._statement)
        event.remove(self.engine, "commit", self._commit)


@pytest.fixture
def statements(jdb):
    log = _Statements(jdb.sql_engine)
    yield log
    log.close()


def _truncate_fractions(db, db_engine):
    """Makes SQLite behave like MariaDB/MySQL `DATETIME` without fractional seconds for this table: the engine strips them as the row is inserted."""
    if db_engine != "sqlite":
        pytest.skip("the engine itself truncates the datetimes on MariaDB/MySQL: this trigger is the SQLite stand-in")
    with db.sql_engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TRIGGER bw_jobs_runs_truncate AFTER INSERT ON bw_jobs_runs BEGIN "
            "UPDATE bw_jobs_runs SET start_date = substr(start_date, 1, 19) || '.000000', end_date = substr(end_date, 1, 19) || '.000000' WHERE id = NEW.id; END"
        )


def _fail_on(engine, hook, exc):
    """Registers a listener that raises `exc` (an instance) when `hook` fires; returns the function to unregister it."""

    def raiser(*_args):
        raise exc

    event.listen(engine, hook, raiser)
    return lambda: event.remove(engine, hook, raiser)


def test_the_reference_holds_what_the_engine_stored_and_the_update_matches_exactly_one_row(jdb, db_engine):
    _truncate_fractions(jdb, db_engine)
    start = DT + FRACTION
    ref = _write_run(jdb, start=start, end=start + timedelta(seconds=1))
    _id, _job, ref_start, ref_end = ref
    assert ref_start.microsecond == 0 and ref_end.microsecond == 0, "the reference carries the caller's values, not the stored ones"
    _write_run(jdb, start=start, end=start + timedelta(seconds=1))
    assert jdb.update_job_run_error(ref, LINE) == "", "the update did not match the row the reference came from"
    assert sorted(str(row["error"]) for row in _history(jdb)) == sorted([LINE, "None"])


def test_the_reference_is_read_between_the_insert_and_the_commit(jdb, statements):
    _write_run(jdb)
    log = statements.log
    assert log.count("INSERT") == 1 and log.count("COMMIT") == 1, log
    assert "SELECT" in log, f"no read of the row was issued: {log}"
    assert log.index("INSERT") < log.index("SELECT") < log.index("COMMIT"), log


def test_without_the_out_parameter_the_statements_are_the_insert_and_the_commit_only(jdb, statements):
    assert jdb.add_job_run("testjob", True, DT) == ""
    assert statements.log == ["INSERT", "COMMIT"], statements.log


def test_a_reference_that_cannot_be_read_still_commits_the_run_and_hands_out_nothing(jdb, statements):
    def only_select(_conn, _cursor, statement, *_rest):
        if statement.lstrip().upper().startswith("SELECT") and "bw_jobs_runs" in statement:
            raise OperationalError("SELECT", {}, Exception("connection lost"))

    event.listen(jdb.sql_engine, "before_cursor_execute", only_select)
    try:
        ids = []
        assert jdb.add_job_run("testjob", True, DT, run_id_out=ids) == "", "the insert was committed, so it is not reported as failed"
    finally:
        event.remove(jdb.sql_engine, "before_cursor_execute", only_select)
    assert ids == []
    assert len(_history(jdb)) == 1, "the run is written exactly once"


def test_a_commit_that_fails_hands_out_no_reference(jdb):
    unregister = _fail_on(jdb.sql_engine, "commit", RuntimeError("commit refused"))
    try:
        ids = []
        assert jdb.add_job_run("testjob", True, DT, run_id_out=ids) != ""
    finally:
        unregister()
    assert ids == []
