"""FIX-R49-25 (review round 49, items 1, 2 and 4 of the worker side).

Item 1: a fallback destination whose record enumeration FAILED is an arming failure (`owner.unarmed`, a warning, the cache is still sent, the host is on the row until settled).
Item 2: `_reload_refused_for_certain` (one test case per reply of `api.lua`). Since BW-2829 only the configuration test's verdict on the files proves it: the other replies given
before the signal say nothing about a manual reload of the same files.
Item 4: the failed row of a job that exits 3 (a cache round follows) keeps its primary failure and gets the at-risk notice appended.
"""

import errno
import os
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_execute_job_deferral_reason import TASKS as RUN_TASKS, stub_runtime  # noqa: F401
from test_job_cache_recovery import Push, _instance, _state
from test_refused_round_reason import FakeDb as _PlainDb, _drive

import instance_state


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for slot in (TASKS.take_refusal, TASKS.take_notice):
        slot()
    yield
    for slot in (TASKS.take_refusal, TASKS.take_notice):
        slot()


# ── item 1: a failed enumeration is an arming failure ─────────────────────────────────────────────────────────────────────────────────────────


class _OsWhoseListingFails:
    """The `os` module as `instance_state` sees it, except that listing a directory fails (the reviewer's `EIO`)."""

    def __getattr__(self, name):
        return getattr(os, name)

    @staticmethod
    def listdir(*_args, **_kwargs):
        raise OSError(errno.EIO, "injected")


def test_a_fallback_host_whose_records_cannot_be_enumerated_is_unarmed_and_still_sent_to(tmp_path, monkeypatch):
    registered = _instance("BW-1")  # filed as `BW-1`; the fallback destination is `bw-1` (`host_of` lower-cases)
    push = Push(tmp_path, monkeypatch, [registered])
    del push.apis.bw_instances
    _state(push.root, registered, cache="old")
    push.responses = {"bw-1": push.responses["BW-1"]}  # `ApiCaller` files the answer under the lower-cased host
    monkeypatch.setitem(TASKS.registered_names.__globals__, "os", _OsWhoseListingFails())
    push.run()
    assert push.sent == {"job.txt": "new"}, "the cache is still sent (product-owner decision: send anyway)"
    notice = TASKS.take_notice()
    assert notice and instance_state.OLDER_COPY_UNMARKED in notice and "bw-1" in notice, notice


def test_a_missing_state_root_is_an_observed_absence_not_an_arming_failure(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    del push.apis.bw_instances  # nothing was ever stored: the directory is not there
    push.run()
    assert TASKS.take_notice() is None


# ── item 2: the replies that prove the candidate did not take effect ───────────────────────────────────────────────────────────

# (api.lua line, the reply as the worker reads it, whether it PROVES that the candidate did not take effect, whoever asked)
REPLIES = [
    # POST /reload before `reload_locked`
    ("api.lua:818", "cannot take the swap lock: memory", False),
    ("api.lua:824", "a configuration swap is still in progress", False),
    # `reload_locked`, before the signal
    ("api.lua:688", "reload not attempted: the swap lock wait left no time for the preflight (25s budget)", False),
    ("api.lua:661", "cannot run ModSecurity audit preflight", False),
    ("api.lua:709", "Concurrent audit storage is not valid: free text of the preflight script", False),
    ("api.lua:725", "config check failed: nginx: [emerg] unknown directive", True),
    ("api.lua:734", "reload failed: can't create reload marker: Permission denied", False),
    ("api.lua:742", "reload failed: can't write reload marker: No space left on device", False),
    # the signal
    ("api.lua:775", "err = No such process", False),
    ("api.lua:775", "err = Operation not permitted", False),
    ("api.lua:773", "reload failed: the service reload did not finish inside the 25s budget", False),
    # after the signal
    ("api.lua:356", "reload failed: timed out waiting for new workers after 10s", False),
    ("api.lua:348", "reload failed: initialization did not confirm readiness", False),  # FIX-R50-28: given after the HUP (the marker read can fail)
    ("api.lua:833", "reload failed: attempt to index a nil value", False),
    # anything else
    ("unknown", "something no instance of this version says", False),
]


@pytest.mark.parametrize(("origin", "message", "proves"), REPLIES, ids=[f"{origin}-{message[:30]}" for origin, message, _ in REPLIES])
def test_only_a_verdict_on_the_files_releases_the_record(origin, message, proves):
    assert TASKS._reload_refused_for_certain({"status": "error", "msg": message}) is proves


@pytest.mark.parametrize("answer", [None, "oops", {}, {"status": "error"}, {"status": "error", "msg": "  "}, {"status": "success", "msg": "reload successful"}])
def test_no_reply_at_all_and_a_success_never_release_the_record(answer):
    assert TASKS._reload_refused_for_certain(answer) is False


# ── item 4: the failed row of an exit-3 job gets the at-risk notice ───────────────────────────────────────────────────────────────────────────

FAILED = "Job exited with code 3 (changed material, run failed)"


class FakeDb(_PlainDb):
    """The run table with the one update the worker may ask for, which now names the kind of row it means to change (`success=`, default a successful one)."""

    def update_job_run_error(self, run_id, error, success=True):
        self.updates.append((run_id, error))
        for row in self.rows:
            if row["id"] == run_id and row["success"] is success:
                row["error"] = error
                return ""
        return "no such run"


def _unsettled_round(notice):
    def round_(apis, broker_url, logger):
        if notice:  # the module copy `execute_job` runs from owns the slot it takes the notice from
            RUN_TASKS.take_notice.__globals__["track_unkept_caches"]([], [("bw-1", TASKS.unmarked_cause(""))])

    return round_


def test_the_failed_row_of_an_exit_3_job_keeps_its_failure_and_gets_the_notice(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(side_effect=SystemExit(3))
    db = FakeDb()
    _drive(monkeypatch, db, _unsettled_round(True))
    (row,) = db.rows
    assert row["success"] is False and row["error"].startswith(FAILED), row
    assert instance_state.OLDER_COPY_UNMARKED in row["error"] and "bw-1" in row["error"], row["error"]
    assert len(db.updates) == 1


def test_the_failed_row_of_an_exit_3_job_without_a_notice_is_the_row_it_always_was(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(side_effect=SystemExit(3))
    db = FakeDb()
    _drive(monkeypatch, db, _unsettled_round(False))
    (row,) = db.rows
    assert row["error"] == FAILED and db.updates == []


def test_a_failed_row_that_is_already_long_keeps_the_notice_whole_and_loses_its_own_tail():
    notice = f"bw-1: {TASKS.unmarked_cause('')}"
    db = FakeDb()
    db.add_job_run("job", False, None, None, error="x" * 480)
    TASKS._record_round_refusal(db, 1, False, "x" * 480, None, "plugin/job", "run", LOGGER, notice)
    _run, stored = db.updates[0]
    assert stored.endswith(notice) and len(stored) <= TASKS.REFUSAL_MAX_LENGTH, stored


class _Interrupted(BaseException):
    """What is no `Exception` (a worker told to stop while the round runs)."""


@pytest.mark.parametrize("ret", [1, 3])
def test_a_round_that_is_interrupted_after_it_noted_a_host_at_risk_still_leaves_the_notice_on_the_row(stub_runtime, monkeypatch, ret):  # noqa: F811
    stub_runtime.run = Mock(side_effect=SystemExit(ret)) if ret == 3 else Mock(return_value=ret)
    db = FakeDb()

    def round_(apis, broker_url, logger):
        RUN_TASKS.take_notice.__globals__["track_unkept_caches"]([], [("bw-1", TASKS.unmarked_cause(""))])
        raise _Interrupted

    with pytest.raises(_Interrupted):
        _drive(monkeypatch, db, round_)
    (row,) = db.rows
    assert instance_state.OLDER_COPY_UNMARKED in row["error"], row
