"""A withdrawal that failed while it was still being prepared never reports success (F10-CACHE, finding 2).

`Job.del_caches` takes each file out of the cache directory and looks up its row before it asks the database to delete anything. A first file without a row can be
taken out and the row lookup of the second name can then fail: nothing was deleted, yet the read-back that follows an error from the deletion found no row to
confirm gone and, as `all()` over an empty list is true, answered `(True, "", [...])` with the second file still in place. A preparation failure is its own path:
every file already taken out goes back, the call fails with nothing removed, and no read-back runs. The read-back applies only once the batch deletion was attempted.
"""

from unittest.mock import Mock

import pytest

import jobs
from jobs import Job

from test_cache_interrupted_sets import OLD, SERVICE, _job, _rows, _seed
from test_cache_row_truth import ERROR, LossyDb

NAMES = tuple(OLD)  # ("cert.pem", "key.pem"): the first is looked up and taken out before the second


def _db_without_the_first_row(commit=True):
    """A database that holds the row of the SECOND name only, so the first file is taken out as a file with no row."""
    rows = {key: data for key, data in _rows().items() if key != (SERVICE, NAMES[0])}
    assert set(rows) == {(SERVICE, NAMES[1])}, "the second row is present, the first is not"
    return LossyDb(rows, commit=commit)


def _fail_the_lookup_of(db, failing):
    real = db.get_job_cache_file

    def lookup(job_name, file_name, **kwargs):
        if file_name == failing:
            raise RuntimeError("connection lost")
        return real(job_name, file_name, **kwargs)

    db.get_job_cache_file = lookup


def _spy_on_the_deletion(db):
    db.upsert_job_caches = Mock(side_effect=db.upsert_job_caches)
    db.delete_job_cache = Mock(side_effect=db.delete_job_cache)


def test_a_row_lookup_that_fails_after_a_file_was_taken_out_is_a_failure_that_removed_nothing(tmp_path, monkeypatch):
    db = _db_without_the_first_row()
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    _fail_the_lookup_of(db, NAMES[1])
    _spy_on_the_deletion(db)
    rows_before = dict(db.rows)

    ok, err, removed = job.del_caches(NAMES, service_id=SERVICE)

    assert ok is False and err, "the call must not report a withdrawal it never attempted"
    assert removed == [], "nothing left the cache"
    for name, data in OLD.items():
        assert (job.job_path / SERVICE / name).read_bytes() == data, f"{name} is back where it was"
    db.upsert_job_caches.assert_not_called()
    assert db.rows == rows_before, "the rows were not touched"


def test_a_file_that_cannot_be_taken_out_after_another_was_puts_the_other_back(tmp_path, monkeypatch):
    db = _db_without_the_first_row()
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    _spy_on_the_deletion(db)
    real = jobs._take_out

    def take_out(path):
        if path.name == NAMES[1]:
            raise PermissionError("read-only")
        return real(path)

    monkeypatch.setattr(jobs, "_take_out", take_out)

    ok, err, removed = job.del_caches(NAMES, service_id=SERVICE)

    assert ok is False and err and removed == []
    assert (job.job_path / SERVICE / NAMES[0]).read_bytes() == OLD[NAMES[0]]
    db.upsert_job_caches.assert_not_called()


def test_a_put_back_that_fails_after_a_preparation_failure_names_the_file_that_stayed_out(tmp_path, monkeypatch):
    db = _db_without_the_first_row()
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    _fail_the_lookup_of(db, NAMES[1])
    monkeypatch.setattr(jobs, "_put_back", Mock(side_effect=OSError("disk full")))

    ok, err, removed = job.del_caches(NAMES, service_id=SERVICE)

    assert ok is False and err
    assert removed == [NAMES[0]], "the cache directory did change although the call failed: the caller publishes it"


def test_a_withdrawal_whose_files_have_no_row_and_whose_deletion_errored_is_done(tmp_path, monkeypatch):
    """Control: the deletion WAS attempted and no row existed to confirm gone, files and rows agree (nothing stored): done, as F9 decided."""
    db = LossyDb({}, commit=False)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    _spy_on_the_deletion(db)

    assert job.del_caches(NAMES, service_id=SERVICE) == (True, "", list(NAMES))
    db.upsert_job_caches.assert_called_once()


@pytest.mark.parametrize("commit", [True, False], ids=["committed", "rolled-back"])
def test_a_lookup_failure_after_a_file_with_a_row_was_taken_out_puts_it_back(tmp_path, monkeypatch, commit):
    """The first file HAS a row: no deletion was attempted either, so the file goes back whatever a later read-back would say."""
    db = LossyDb(_rows(), commit=commit)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    _fail_the_lookup_of(db, NAMES[1])
    _spy_on_the_deletion(db)

    ok, err, removed = job.del_caches(NAMES, service_id=SERVICE)

    assert ok is False and err and removed == []
    assert (job.job_path / SERVICE / NAMES[0]).read_bytes() == OLD[NAMES[0]]
    db.upsert_job_caches.assert_not_called()
    assert db.rows == _rows()


def test_the_signature_and_return_shape_of_the_three_calls_are_unchanged():
    import inspect

    assert list(inspect.signature(Job.del_caches).parameters) == ["self", "names", "job_name", "service_id", "expected"]
    assert list(inspect.signature(Job.del_cache).parameters) == ["self", "name", "job_name", "service_id", "db_first"]
    assert list(inspect.signature(Job.cache_files).parameters) == ["self", "files", "job_name", "service_id"]
    assert ERROR  # imported for the shared fakes
