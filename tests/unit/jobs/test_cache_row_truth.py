"""Inside the publication lock the committed rows are the truth; the disk and a returned error string are not (F8-CACHE, after F6 and F7).

Finding 1: the conditional withdrawal (`del_caches(expected=)`) compared the file on disk, which is the refused certificate while the rows already hold the valid
replacement whose first rename failed. Finding 2: an error string from the batch write says "outcome unknown", not "rolled back": the database may have committed
and lost the acknowledgement. Staged files stay (`cache_files`), and a withdrawal does not put a file back whose row may be gone (`del_caches`, `del_cache`).
"""

import os
import time
from unittest.mock import Mock

import pytest

import jobs
from common_utils import bytes_hash
from jobs import Job, cache_publication_lock, repair_interrupted_sets

from test_cache_interrupted_sets import NEW, OLD, PLUGIN, SERVICE, FakeDb, _job, _rows, _seed, _shipped, _snapshot, _whole
from test_cache_repair_roots_and_markers import RestoringDb, _layout

ERROR = "An error occurred while saving job caches"


class LossyDb(RestoringDb):
    """The batch write that answers with an error. `commit=True`: the transaction really committed and the acknowledgement was lost; `commit=False`: it rolled back.
    `raises`: the call raises instead of returning the string."""

    def __init__(self, rows, *, commit, raises=False):
        super().__init__(rows)
        self.commit, self.raises = commit, raises

    def upsert_job_caches(self, entries, *, deletions=()):
        if self.commit:
            super().upsert_job_caches(entries, deletions=deletions)
        if self.raises:
            raise RuntimeError("connection lost")
        return ERROR

    def delete_job_cache(self, name, *, job_name="", service_id="", allow_sensitive=False):
        if self.commit:
            self.rows.pop((service_id or "", name), None)
        if self.raises:
            raise RuntimeError("connection lost")
        return ERROR


def _markers(root):
    return sorted(path.name for path in root.rglob("*") if path.is_file() and path.name.endswith(".bw-tmp"))


def _push(job, db):
    """What both push paths do: take the lock, repair, then copy (the real `send_files` builds the archive)."""
    with cache_publication_lock():
        repair_interrupted_sets(db, job.logger)
        return _shipped(job.job_path.parent)


def _ordinary_start(real, tmp_path, db):
    """A job that starts for any other reason: the real `Job.__init__` (reconcile, restore, sweep), with every marker older than the grace period."""
    old = time.time() - 2 * 3600
    for marker in real.rglob("*.bw-tmp"):
        os.utime(marker, (old, old))
    script = tmp_path / PLUGIN / "jobs" / "other-job.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("")
    return Job(Mock(), script, db=db)


# ── finding 1: the expectation is judged against the committed row ──────────────────────────────────────────────────────


def test_a_withdrawal_expecting_the_refused_pair_removes_nothing_while_the_replacement_waits_in_an_unresolved_marker(tmp_path, monkeypatch):
    """Refused pair on disk, valid replacement in the rows: the replacement's first rename failed, so its staged file is the unresolved marker. The disk still
    hashes as the refused certificate, the row as the replacement."""
    db = RestoringDb(_rows())
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    with monkeypatch.context() as patched:
        patched.setattr(jobs, "os_replace", Mock(side_effect=OSError("disk gone")))
        patched.setattr(jobs, "_write_atomic", Mock(side_effect=OSError("disk gone")))
        assert job.cache_files(NEW, service_id=SERVICE)[0] is False
    assert db.rows == _rows(NEW) and _markers(tmp_path), "the model: the rows hold the replacement, the disk the refused pair, a marker is unresolved"
    assert (job.job_path / SERVICE / "cert.pem").read_bytes() == OLD["cert.pem"]

    result = job.del_caches(tuple(OLD), service_id=SERVICE, expected={"cert.pem": bytes_hash(OLD["cert.pem"])})

    assert result == (True, "", []), "the row no longer holds what the caller looked at: nothing is removed"
    assert db.rows == _rows(NEW), "the replacement's rows are still there"
    assert _whole(_push(job, db), NEW), "the next push ships the replacement whole"
    assert _markers(tmp_path) == []


def test_an_expectation_that_the_row_still_holds_lets_the_withdrawal_go_through(tmp_path, monkeypatch):
    db = FakeDb(_rows())
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)

    assert job.del_caches(tuple(OLD), service_id=SERVICE, expected={"cert.pem": bytes_hash(OLD["cert.pem"])}) == (True, "", list(OLD))
    assert db.rows == {}


def test_a_row_that_cannot_be_read_is_a_failed_withdrawal_that_removes_nothing(tmp_path, monkeypatch):
    db = FakeDb(_rows())
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    db.get_job_cache_file = Mock(side_effect=RuntimeError("connection lost"))

    ok, err, removed = job.del_caches(tuple(OLD), service_id=SERVICE, expected={"cert.pem": bytes_hash(OLD["cert.pem"])})

    assert ok is False and "connection lost" in err and removed == []
    assert db.rows == _rows() and {p.name for p in (job.job_path / SERVICE).iterdir()} == set(OLD)


# ── finding 2: an error from the batch write is "outcome unknown" ───────────────────────────────────────────────────────

CASES = [
    pytest.param(True, False, id="ack-lost-after-commit"),
    pytest.param(False, False, id="refused-rolled-back"),
    pytest.param(True, True, id="raised-after-commit"),
    pytest.param(False, True, id="raised-rolled-back"),
]


@pytest.mark.parametrize("started", [False, True], ids=["push", "job-start-then-push"])
@pytest.mark.parametrize("commit, raises", CASES)
def test_a_set_whose_write_answered_with_an_error_ends_as_the_rows_say(tmp_path, monkeypatch, commit, raises, started):
    link, real = _layout(tmp_path, "run", monkeypatch)
    db = LossyDb(_rows(), commit=commit, raises=raises)
    job = _job(link, db, monkeypatch)
    _seed(job)

    ok, err = job.cache_files(NEW, service_id=SERVICE)

    assert ok is False and err, "the caller is told the write failed, as before"
    assert len(_markers(real)) == 2, "the staged files stay: whether the rows committed is not known"
    expected = NEW if commit else OLD
    assert db.rows == _rows(expected)
    if started:
        job = _ordinary_start(real, tmp_path, db)
        assert len(_markers(real)) == 2, "neither the startup reconcile nor the restore sweep judged a marker"

    assert _whole(_push(job, db), expected), "the pushed set equals the rows"
    assert _markers(real) == [], "no marker is left"


def test_a_first_set_whose_write_answered_with_an_error_after_a_commit_is_whole_after_the_push(tmp_path, monkeypatch):
    db = LossyDb({}, commit=True)
    job = _job(tmp_path, db, monkeypatch)

    assert job.cache_files(NEW, service_id=SERVICE)[0] is False

    assert not [p for p in _snapshot(tmp_path) if not p.name.startswith(".")], "the model: no target was written"
    assert _whole(_push(job, db), NEW)
    assert _markers(tmp_path) == []


def test_a_first_set_whose_write_was_rolled_back_leaves_nothing_after_the_push(tmp_path, monkeypatch):
    db = LossyDb({}, commit=False)
    job = _job(tmp_path, db, monkeypatch)

    assert job.cache_files(NEW, service_id=SERVICE)[0] is False

    assert _push(job, db) == {}
    assert _markers(tmp_path) == []


def test_a_staging_failure_before_the_write_leaves_no_marker(tmp_path, monkeypatch):
    """Nothing was sent to the database: there is no unknown outcome to keep evidence for."""
    db = FakeDb(_rows())
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    real_stage, calls = jobs._stage_file, []

    def stage(path, data):
        calls.append(path.name)
        if len(calls) == 2:
            raise OSError("disk full")
        return real_stage(path, data)

    monkeypatch.setattr(jobs, "_stage_file", stage)

    assert job.cache_files(NEW, service_id=SERVICE)[0] is False
    assert _markers(tmp_path) == [] and db.rows == _rows()


# ── finding 2: the withdrawal with an error from the deletion ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("raises", [False, True], ids=["string", "raise"])
def test_a_withdrawal_whose_acknowledgement_was_lost_after_the_commit_ends_without_files(tmp_path, monkeypatch, raises):
    """The rows are gone: putting the files back would leave a withdrawn key on disk with no row, and nothing would ever repair it. F9-CACHE: the withdrawal
    happened, so it is reported as done with what it removed (a failure here was never published and its retry found nothing)."""
    db = LossyDb(_rows(), commit=True, raises=raises)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)

    ok, err, removed = job.del_caches(tuple(OLD), service_id=SERVICE)

    assert (ok, err, removed) == (True, "", list(OLD))
    assert db.rows == {}
    assert _push(job, db) == {}, "disk and rows agree: nothing of the withdrawn service is shipped"
    assert not (job.job_path / SERVICE / "key.pem").exists()


@pytest.mark.parametrize("raises", [False, True], ids=["string", "raise"])
def test_a_withdrawal_that_was_rolled_back_ends_with_every_file(tmp_path, monkeypatch, raises):
    db = LossyDb(_rows(), commit=False, raises=raises)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)

    ok, err, removed = job.del_caches(tuple(OLD), service_id=SERVICE)

    assert ok is False and err and removed == []
    assert db.rows == _rows()
    assert {p.name: p.read_bytes() for p in (job.job_path / SERVICE).iterdir()} == OLD, "the rows are there, so the files are back"
    assert _whole(_push(job, db), OLD)


@pytest.mark.parametrize("commit", [True, False], ids=["committed", "rolled-back"])
def test_a_withdrawal_whose_rows_cannot_be_read_afterwards_still_ends_with_disk_and_rows_agreeing(tmp_path, monkeypatch, commit):
    """Neither answer is known: the files stay out. Rows that survive are rewritten by the repair under the lock before any copy; rows that are gone leave nothing."""
    db = LossyDb(_rows(), commit=commit)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    real_get = db.get_job_cache_file
    state = {"after": False}

    def get(*args, **kwargs):
        if state["after"]:
            raise RuntimeError("connection lost")
        return real_get(*args, **kwargs)

    real_upsert = db.upsert_job_caches

    def upsert(*args, **kwargs):
        try:
            return real_upsert(*args, **kwargs)
        finally:
            state["after"] = True

    db.get_job_cache_file, db.upsert_job_caches = get, upsert

    assert job.del_caches(tuple(OLD), service_id=SERVICE)[0] is False

    state["after"] = False  # the database is back for the push
    assert _push(job, db) == ({} if commit else {f"{PLUGIN}/{SERVICE}/{name}": data for name, data in OLD.items()})


def test_a_single_withdrawal_whose_acknowledgement_was_lost_after_the_commit_does_not_put_the_file_back(tmp_path, monkeypatch):
    db = LossyDb(_rows(), commit=True)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)

    assert job.del_cache("key.pem", service_id=SERVICE, db_first=True) == (True, ""), "F9-CACHE: the row is confirmed gone, the withdrawal is done"
    assert ("svc.example", "key.pem") not in db.rows
    assert not (job.job_path / SERVICE / "key.pem").exists(), "the row is gone: a file put back would be a withdrawn key with no row"


def test_a_single_withdrawal_that_was_rolled_back_puts_the_file_back(tmp_path, monkeypatch):
    db = LossyDb(_rows(), commit=False)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)

    ok, err = job.del_cache("key.pem", service_id=SERVICE, db_first=True)

    assert ok is False and err
    assert (job.job_path / SERVICE / "key.pem").read_bytes() == OLD["key.pem"]
