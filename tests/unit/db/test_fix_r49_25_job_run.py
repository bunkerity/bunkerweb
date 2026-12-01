"""FIX-R49-25 item 4: `update_job_run_error(..., success=False)` reaches the FAILED row of a job whose cache round came after it (an exit-3 job); the default still reaches successful rows only."""

from test_job_run_reason import LINE, _history, _write_run, jdb  # noqa: F401


def test_a_failed_row_can_be_named_and_updated(jdb):  # noqa: F811
    run = _write_run(jdb, success=False, error="Job exited with code 3 (changed material, run failed)")
    assert jdb.update_job_run_error(run, "reason. notice", success=False) == ""
    row = _history(jdb)[0]
    assert row["success"] is False and row["error"] == "reason. notice"


def test_naming_a_failed_row_never_touches_a_successful_one(jdb):  # noqa: F811
    run = _write_run(jdb)
    assert jdb.update_job_run_error(run, LINE, success=False) != ""
    assert _history(jdb)[0]["error"] is None


def test_the_default_still_refuses_a_failed_row(jdb):  # noqa: F811
    run = _write_run(jdb, success=False, error="Job crashed: boom")
    assert jdb.update_job_run_error(run, LINE) != ""
    assert _history(jdb)[0]["error"] == "Job crashed: boom"
