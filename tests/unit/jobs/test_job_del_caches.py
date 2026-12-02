"""`Job.del_caches`: the files of one withdrawn certificate go in one transaction (F4-DEPLOY).

A withdrawal that deleted two of three rows, or that removed the files while the database kept the revoked key, would let the push that follows acknowledge a
withdrawal the database never recorded.
"""

from unittest.mock import Mock

import pytest

import jobs
from jobs import Job

FILES = {"cert.pem": b"certificate", "key.pem": b"key", "fingerprint": b"aa"}
NAMES = tuple(FILES)


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path)
    instance = Job.__new__(Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    instance.job_path = tmp_path / "certificates"
    instance.job_path.mkdir()
    instance.job_name = "deploy-certificates"
    instance.logger = Mock()
    instance.db = Mock()
    instance.db.upsert_job_caches.return_value = ""
    instance.db.get_job_cache_file.return_value = None  # no row unless a test says so
    return instance


def _stored(job, checksums=None):
    """The rows of the committed set: `get_job_cache_file` answers with the checksum of each name (the default is the seeded files')."""
    checksums = checksums if checksums is not None else {name: jobs.bytes_hash(content) for name, content in FILES.items()}
    job.db.get_job_cache_file.side_effect = lambda _job, name, **kwargs: {"checksum": checksums[name]} if name in checksums else None
    return checksums


def _seed(job, service="svc.example"):
    (job.job_path / service).mkdir(parents=True, exist_ok=True)
    for name, content in FILES.items():
        (job.job_path / service / name).write_bytes(content)


def _disk(job, service="svc.example"):
    directory = job.job_path / service
    return {path.name: path.read_bytes() for path in sorted(directory.iterdir())} if directory.is_dir() else None


def test_the_set_is_deleted_by_one_database_call(job):
    _seed(job)

    assert job.del_caches(NAMES, service_id="svc.example") == (True, "", list(NAMES))

    job.db.upsert_job_caches.assert_called_once()
    assert job.db.upsert_job_caches.call_args.args[0] == []
    deletions = job.db.upsert_job_caches.call_args.kwargs["deletions"]
    assert {(d["job_name"], d["service_id"], d["file_name"]) for d in deletions} == {("deploy-certificates", "svc.example", name) for name in NAMES}
    job.db.delete_job_cache.assert_not_called()
    assert _disk(job) is None, "the files and the emptied service directory are gone"


def test_a_refused_deletion_keeps_every_file_in_place(job):
    _seed(job)
    _stored(job)  # the rows are confirmed to be there: the transaction rolled back
    job.db.upsert_job_caches.return_value = "An error occurred while saving job caches"

    assert job.del_caches(NAMES, service_id="svc.example") == (False, "An error occurred while saving job caches", [])

    assert _disk(job) == FILES, "the rows are still there, so the files stay: the next run sees the service again"


def test_a_raising_database_keeps_every_file_in_place(job):
    _seed(job)
    _stored(job)
    job.db.upsert_job_caches.side_effect = RuntimeError("connection lost")

    ok, err, removed = job.del_caches(NAMES, service_id="svc.example")

    assert ok is False and "connection lost" in err and removed == []
    assert _disk(job) == FILES


def test_rows_without_files_are_still_deleted(job):
    """The local files are already gone (a wiped cache): the rows are what the retry works from."""
    job.db.get_job_cache_file.return_value = {"file_name": "x"}

    assert job.del_caches(NAMES, service_id="svc.example") == (True, "", list(NAMES))

    job.db.upsert_job_caches.assert_called_once()
    assert len(job.db.upsert_job_caches.call_args.kwargs["deletions"]) == 3


def test_a_name_outside_the_cache_is_refused_before_anything_moves(job):
    _seed(job)

    ok, err, removed = job.del_caches(("cert.pem", "../escape"), service_id="svc.example")

    assert ok is False and err and removed == []
    assert _disk(job) == FILES
    job.db.upsert_job_caches.assert_not_called()


def test_other_services_are_left_alone(job):
    _seed(job)
    _seed(job, "other.example")

    assert job.del_caches(NAMES, service_id="svc.example") == (True, "", list(NAMES))

    assert _disk(job, "other.example") == FILES


def test_nothing_stored_removes_nothing(job):
    """Already absent: the withdrawal succeeds and reports that it removed nothing, so the caller does not ask for a push."""
    assert job.del_caches(NAMES, service_id="svc.example") == (True, "", [])


def test_a_pair_created_by_a_concurrent_writer_before_the_withdrawal_is_reported_removed(job):
    """Finding 4: "was something stored" is decided by the withdrawal itself, inside the lock. A pair another run wrote just before it takes the lock is deleted and
    reported, where a check made earlier (a separate call) saw it absent and the job reported no change for a pair it had removed."""
    real_lock = jobs.cache_publication_lock

    from contextlib import contextmanager

    @contextmanager
    def writer_gets_in_first(logger=None, **kwargs):
        with real_lock(logger, **kwargs) as held:
            _seed(job)  # the concurrent writer's pair lands before this withdrawal looks, never between two calls of its own
            yield held

    jobs.cache_publication_lock, saved = writer_gets_in_first, jobs.cache_publication_lock
    try:
        assert job.del_caches(("cert.pem", "key.pem"), service_id="svc.example") == (True, "", ["cert.pem", "key.pem"])
    finally:
        jobs.cache_publication_lock = saved

    assert _disk(job) == {"fingerprint": FILES["fingerprint"]}, "only the names asked for are removed"


# ── the conditional withdrawal: compare and delete under one lock (F7-CACHE, finding 4) ──────────────────────────────────


def test_an_expectation_that_holds_lets_the_withdrawal_go_through(job):
    _seed(job)
    _stored(job)

    assert job.del_caches(NAMES, service_id="svc.example", expected={"cert.pem": jobs.bytes_hash(FILES["cert.pem"])}) == (True, "", list(NAMES))

    assert _disk(job) is None


def test_an_expectation_that_no_longer_holds_removes_nothing_and_is_no_error(job):
    _seed(job)
    _stored(job)

    assert job.del_caches(NAMES, service_id="svc.example", expected={"cert.pem": jobs.bytes_hash(b"another certificate")}) == (True, "", [])

    assert _disk(job) == FILES
    job.db.upsert_job_caches.assert_not_called()


def test_a_pair_replaced_while_the_withdrawal_waits_for_the_lock_is_not_withdrawn(job, monkeypatch):
    """The check and the deletion are one step under the lock: a writer that finishes between the caller's own look and the lock replaces the refused pair, and the
    replacement's row is what the expectation is judged against."""
    refused = jobs.bytes_hash(FILES["cert.pem"])
    _seed(job)
    checksums = _stored(job)
    real_lock = jobs.cache_publication_lock

    def lock_after_a_concurrent_writer(logger=None):
        checksums["cert.pem"] = jobs.bytes_hash(b"a valid replacement")  # committed by the writer that got in first
        (job.job_path / "svc.example" / "cert.pem").write_bytes(b"a valid replacement")
        return real_lock(logger)

    monkeypatch.setattr(jobs, "cache_publication_lock", lock_after_a_concurrent_writer)

    assert job.del_caches(NAMES, service_id="svc.example", expected={"cert.pem": refused}) == (True, "", [])

    assert _disk(job)["cert.pem"] == b"a valid replacement"


def test_the_row_is_compared_not_the_file_on_disk(job):
    """The disk still holds the refused certificate (the replacement's rename failed), the row already holds the replacement: nothing is removed."""
    refused = jobs.bytes_hash(FILES["cert.pem"])
    _seed(job)
    _stored(job, {**{name: jobs.bytes_hash(content) for name, content in FILES.items()}, "cert.pem": jobs.bytes_hash(b"the replacement")})

    assert job.del_caches(NAMES, service_id="svc.example", expected={"cert.pem": refused}) == (True, "", [])

    assert _disk(job) == FILES
    job.db.upsert_job_caches.assert_not_called()


def test_an_expectation_whose_row_cannot_be_read_is_a_failure_that_removes_nothing(job):
    _seed(job)
    job.db.get_job_cache_file.side_effect = RuntimeError("connection lost")

    ok, err, removed = job.del_caches(NAMES, service_id="svc.example", expected={"cert.pem": jobs.bytes_hash(FILES["cert.pem"])})

    assert ok is False and "connection lost" in err and removed == []
    assert _disk(job) == FILES
    job.db.upsert_job_caches.assert_not_called()


def test_a_name_with_no_stored_file_never_meets_an_expectation(job):
    job.db.get_job_cache_file.return_value = None

    assert job.del_caches(NAMES, service_id="svc.example", expected={"cert.pem": jobs.bytes_hash(b"x")}) == (True, "", [])

    job.db.upsert_job_caches.assert_not_called()
