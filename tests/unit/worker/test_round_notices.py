"""What the run row says when a cache round kept no recovery copy, or failed after it started (BW-2719, BW-2720 item 2e).

A recovery copy that could not be kept is not a failure (the cache was applied) and nothing is owed, so the row stays a success and carries the line under its own
prefix (`instance_state.NOTICE_PREFIX`), not the `deferred: ` one the web UI renders as `Delivery deferred: <reason>`. A round that FAILS after it started (a send that
returned False, a reload that was refused or not confirmed) leaves the push owed, and its line takes the form of a deferral on the originating row, as the refused
round of BW-2629 does.
"""

from contextlib import contextmanager
from pathlib import Path

import pytest
from test_execute_job_deferral_reason import JOB, TASKS as RUN_TASKS, _Self, stub_runtime  # noqa: F401
from test_delivery_guarantees import TASKS
from test_job_cache_recovery import Push, _instance, _state
from test_refused_round_reason import FakeDb, _drive, _note
from unittest.mock import Mock

import instance_state
from jobs import JOB_DEFERRAL_PREFIX, note_deferral

PREFIX = getattr(instance_state, "NOTICE_PREFIX", "notice: ")
LINE = (
    "The cache was applied, but the recovery copy of bw-1 could not be updated with it (the copy of the cache could not be built). "
    "If a later reload is refused, the cache cannot be put back on bw-1 until the next successful push"
)
FAILED = "Failed to send /var/cache/bunkerweb to BunkerWeb instances"


def _notice(line):
    return RUN_TASKS.take_notice.__globals__["note_notice"](line)


def _owed():
    getattr(RUN_TASKS, "note_owed", lambda: None)()


def _taken():
    return getattr(RUN_TASKS, "take_notice", lambda: None)()


@pytest.fixture(autouse=True)
def _clean():
    RUN_TASKS.take_refusal()
    _taken()
    yield
    RUN_TASKS.take_refusal()
    _taken()


# ── item 1, full push: the notice becomes the reason of the success row ───────────────────────────────────────────────


def test_a_notice_of_the_job_is_the_reason_of_its_success_row_under_its_own_prefix(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        _notice("The configuration was applied, but the recovery copy of bw-2 could not be kept (x)")
        return 0

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    result = RUN_TASKS.execute_job(_Self(), dict(JOB))
    (row,) = db.rows
    assert row["success"] is True and result["return_code"] == 0 and result["success"] is True
    assert row["error"] == f"{PREFIX}The configuration was applied, but the recovery copy of bw-2 could not be kept (x)"
    assert PREFIX != JOB_DEFERRAL_PREFIX and not row["error"].startswith(JOB_DEFERRAL_PREFIX), "nothing is owed: not a deferral"


def test_a_deferral_and_a_notice_of_one_run_are_both_kept_and_the_run_stays_deferred(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        note_deferral("custom configs were held back")
        _notice("NOTICE")
        return 0

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[0]["error"] == f"{JOB_DEFERRAL_PREFIX}custom configs were held back; NOTICE"


def test_a_failed_run_keeps_its_own_reason_and_drops_the_notice(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        _notice("NOTICE")
        raise SystemExit(2)

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    (row,) = db.rows
    assert row["success"] is False and row["error"] == "Job exited with code 2"


def test_a_run_with_no_notice_stores_none(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=0)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[0]["error"] is None


# ── item 1, round: the notice lands on the originating row ────────────────────────────────────────────────────────────


def test_a_round_that_kept_no_copy_writes_its_notice_on_the_row_of_the_job_that_asked_for_it(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()

    def round_(apis, broker_url, logger):
        _notice(LINE)

    result = _drive(monkeypatch, db, round_)
    (row,) = db.rows
    assert result["success"] is True and result["return_code"] == 1, "success and exit code unchanged"
    assert row["success"] is True and row["error"] == f"{PREFIX}{LINE}"
    assert db.updates == [(row["id"], f"{PREFIX}{LINE}")]


def test_a_round_that_kept_every_copy_stores_nothing(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()
    _drive(monkeypatch, db, lambda apis, broker_url, logger: None)
    assert db.rows[0]["error"] is None and db.updates == []


def test_a_refusal_and_a_notice_of_one_round_are_both_kept_in_front_of_the_deferral_form(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()

    def round_(apis, broker_url, logger):
        _note("Another publication still owns the instances (x)")
        _owed()
        _notice("NOTICE")

    _drive(monkeypatch, db, round_)
    assert db.rows[0]["error"] == f"{JOB_DEFERRAL_PREFIX}Another publication still owns the instances (x); NOTICE"


def test_a_notice_of_the_job_and_a_notice_of_its_round_are_both_kept(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        _notice("FROM THE JOB")
        return 1

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    _drive(monkeypatch, db, lambda apis, broker_url, logger: _notice("FROM THE ROUND"))
    assert db.rows[0]["error"] == f"{PREFIX}FROM THE JOB; FROM THE ROUND"


def test_a_failed_run_keeps_its_reason_when_the_round_has_a_notice(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(side_effect=SystemExit(3))
    db = FakeDb()
    _drive(monkeypatch, db, lambda apis, broker_url, logger: _notice("NOTICE"))
    (row,) = db.rows
    assert row["success"] is False and row["error"].startswith("Job exited with code 3") and db.updates == []


# ── item 1, round: the real promotion ─────────────────────────────────────────────────────────────────────────────────


def test_a_cache_copy_that_cannot_be_promoted_makes_the_notice_and_changes_nothing_else(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    job = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(job.root, instance, cache="old")
    real = TASKS.promote_cache

    def promote(root, instance, cache, failure=None, unmarked=None, owner=None):
        return False if instance["hostname"] == "bw-1" else real(root, instance, cache, owner=owner)

    monkeypatch.setattr(TASKS, "promote_cache", promote)
    job.run()
    line = TASKS.take_notice()
    assert line == (
        "The cache was applied, but the recovery copy of bw-1 could not be updated with it (the copy of the cache could not be built). "
        "If a later reload is refused, the cache cannot be put back on bw-1 until the next successful push"
    )
    assert job.sent == {"job.txt": "new"}, "what is sent is unchanged"
    assert job.cache_of(two) == {"job.txt": "new"}


def test_an_instance_with_no_state_is_not_a_copy_that_could_not_be_kept(tmp_path, monkeypatch):
    """`promote_cache` answers False for an instance that has no state at all (a cache alone is not a state): nothing was lost."""
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    job.run()
    assert TASKS.take_notice() is None


def test_a_cache_that_changed_after_it_was_sent_is_named(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [instance])
    _state(job.root, instance, cache="old")

    def promote(root, inst, cache, failure=None, unmarked=None, owner=None):
        # The class of the `instance_state` that `TASKS` holds: the loader of the test copy evicts its own import, so the module this file imports can be another object.
        raise TASKS.row_cause.__globals__["CaptureChanged"](
            22, "/var/lib/bunkerweb/accepted/.capture-cache-1/cache changed after it was sent, so it is not kept"
        )

    monkeypatch.setattr(TASKS, "promote_cache", promote)
    job.run()
    line = TASKS.take_notice()
    assert line is not None and "recovery copy of bw-1 could not be updated with it (the capture changed after it was sent)" in line
    assert "/var/lib" not in line


def test_a_state_lock_that_cannot_be_taken_is_named_for_the_instances_that_confirmed(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    job = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(job.root, instance, cache="old")

    def busy(root):
        raise TASKS.StateLockError("/var/lib/bunkerweb/accepted.lock is still held after 30s")

    monkeypatch.setattr(TASKS, "state_lock", busy)
    job.run()
    line = TASKS.take_notice()
    assert line is not None and "recovery copy of bw-1, bw-2 could not be updated with it (the lock was still held when the wait ran out)" in line


# ── item 2e: a round that fails after it started ──────────────────────────────────────────────────────────────────────


def _failing_round(hosts=None):
    def round_(apis, broker_url, logger):
        _owed()  # the real round records the debt in the `finally` that every failure after the lease goes through
        # The class of the module that formats the row (`_drive` runs `RUN_TASKS.execute_job`): the row recognises the worker's own types by `isinstance`, never by name.
        if hosts is None:
            raise RUN_TASKS.RoundFailure(
                FAILED, RUN_TASKS.ROUND_SEND_FAILED
            )  # the failure the worker raises itself, with its fixed reason code (`_round_failure_line`)
        raise RUN_TASKS.RoundFailure("raw message", RUN_TASKS.ROUND_RELOAD_REFUSED, hosts)

    return round_


def test_a_round_that_fails_after_it_started_stores_the_line_the_worker_logged(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()
    result = _drive(monkeypatch, db, _failing_round())
    (row,) = db.rows
    assert result["success"] is True and result["return_code"] == 1, "success and exit code unchanged"
    assert row["success"] is True
    assert row["error"] == f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: {FAILED}", "the push stays owed: the form of a deferral"
    assert db.updates == [(row["id"], row["error"])]


def test_the_line_of_a_failed_round_is_one_line_within_500_characters(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()
    _drive(monkeypatch, db, _failing_round(["first\nsecond \x1b[31m" + "x" * 900] * 6))
    error = db.rows[0]["error"]
    assert "\n" not in error and "\x1b" not in error
    assert error.startswith(
        f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: Failed to request BunkerWeb reload; the last accepted cache could not be put back on first\\nsecond "
    )
    assert len(error) <= len(JOB_DEFERRAL_PREFIX) + instance_state.REFUSAL_MAX_LENGTH and error.endswith("...")


def test_a_failed_round_after_a_refusal_keeps_the_last_word(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()

    def round_(apis, broker_url, logger):
        _note("An earlier line of the same round")
        _failing_round()(apis, broker_url, logger)

    _drive(monkeypatch, db, round_)
    assert db.rows[0]["error"] == f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: {FAILED}"


def test_a_failed_round_of_a_failed_run_changes_nothing(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(side_effect=SystemExit(3))
    db = FakeDb()
    _drive(monkeypatch, db, _failing_round())
    assert db.rows[0]["success"] is False and db.updates == []


# ── order independence: the slots are module state ────────────────────────────────────────────────────────────────────


def test_what_one_job_left_in_the_slots_never_reaches_the_next_job(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    db = FakeDb()

    def first(apis, broker_url, logger):
        _note("REFUSAL OF THE FIRST")
        _notice("NOTICE OF THE FIRST")
        _failing_round()(apis, broker_url, logger)

    _drive(monkeypatch, db, first)
    _drive(monkeypatch, db, lambda apis, broker_url, logger: None)
    first_row, second_row = db.rows
    assert (
        first_row["error"] == f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: {FAILED}; NOTICE OF THE FIRST"
    ), "the refusal is superseded by the failure, the notice kept"
    assert second_row["error"] is None, second_row
    assert len(db.updates) == 1
    assert RUN_TASKS.take_refusal() is None and _taken() is None


def test_a_job_that_notes_and_crashes_leaves_nothing_for_the_next_job(stub_runtime, monkeypatch):  # noqa: F811
    def run(_data):
        _notice("NOTICE OF THE CRASHING JOB")
        _note("REFUSAL OF THE CRASHING JOB")
        raise RuntimeError("boom")

    stub_runtime.run = Mock(side_effect=run)
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    stub_runtime.run = Mock(return_value=0)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[0]["error"] == "Job crashed: RuntimeError"
    assert db.rows[1]["error"] is None


def test_a_link_planted_in_the_cache_copy_after_the_send_is_a_copy_that_could_not_be_kept(tmp_path, monkeypatch):
    """The real promotion (no stub): the copy refuses a link that leaves it, and the round says so."""
    one, two = _instance("bw-1"), _instance("bw-2")
    job = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(job.root, instance, cache="old")
    victim = tmp_path / "victim"
    victim.mkdir()
    job.during_send = lambda: (Path(job.sent_from[-1]) / "evil").symlink_to(victim)
    job.run()
    line = TASKS.take_notice()
    assert line is not None and "recovery copy of bw-1, bw-2 could not be updated with it (" in line
    assert "victim" not in line and str(tmp_path) not in line
    assert job.cache_of(one) is None and job.cache_of(two) is None, "the older cache is not kept as if it were current (unchanged)"


def test_a_later_round_does_not_revive_a_copy_that_an_earlier_one_could_not_update_and_the_next_full_push_does(tmp_path, monkeypatch):
    """Round 1 sent the cache and could not update the copy: the host's record stays pending, so it has no eligible copy. Round 2 cannot make a state out of a cache alone, so the notice stays
    true (it is not superseded); only the next full push (`_state` stands for it) writes a record again, and then a round keeps the copy and the line goes."""
    one = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [one])
    _state(job.root, one, cache="old")
    real = TASKS.promote_cache
    monkeypatch.setattr(TASKS, "promote_cache", lambda root, instance, cache, failure=None, unmarked=None, owner=None: False)
    job.run()
    monkeypatch.setattr(TASKS, "promote_cache", real)
    job.run()
    assert TASKS.take_notice() is not None, "the copy is still not usable: the earlier notice is still true"
    assert job.cache_of(one) is None
    _state(job.root, one, cache="old")  # the next full push
    job.run()
    assert TASKS.take_notice() is None
    assert job.cache_of(one) == {"job.txt": "new"}


def test_a_state_that_is_gone_when_the_promotion_runs_is_not_a_copy_that_could_not_be_kept(tmp_path, monkeypatch):
    """`promote_cache` answers False when there is no state to promote into (a full push removed it meanwhile): nothing was lost by this round."""
    one = _instance("bw-1")
    job = Push(tmp_path, monkeypatch, [one])
    _state(job.root, one, cache="old")
    real_lock = TASKS.state_lock

    @contextmanager
    def vanishing(root):
        with real_lock(root):  # after the targets were chosen, before the promotion: the state is gone
            monkeypatch.setattr(TASKS, "confirmed_set", lambda r, i, uncertain=None, owner=None: None)
            yield

    monkeypatch.setattr(TASKS, "state_lock", vanishing)
    monkeypatch.setattr(TASKS, "promote_cache", lambda root, instance, cache, failure=None, unmarked=None, owner=None: False)
    job.run()
    assert TASKS.take_notice() is None


def test_a_line_left_in_the_slots_by_something_else_never_reaches_the_next_run(stub_runtime, monkeypatch):  # noqa: F811
    """The slots are module state: a leftover (a test, a round that never reached its `finally`) used to become the reason of the next run (the order-dependent
    `test_delivery_guarantees::test_a_non_zero_exit_records_the_code`)."""
    _note("A REFUSAL NOBODY TOOK")
    _notice("A NOTICE NOBODY TOOK")
    stub_runtime.run = Mock(side_effect=SystemExit(2))
    db = FakeDb()
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: db)
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[0]["error"] == "Job exited with code 2"
    stub_runtime.run = Mock(return_value=0)
    _note("ANOTHER REFUSAL")
    _notice("ANOTHER NOTICE")
    RUN_TASKS.execute_job(_Self(), dict(JOB))
    assert db.rows[1]["error"] is None
