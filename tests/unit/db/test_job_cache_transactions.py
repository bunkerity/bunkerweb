"""`upsert_job_caches`: a set of cache rows (a certificate and its key) is stored by one transaction, or not at all (dev 9579304a4)."""

from unittest.mock import Mock

import pytest
from sqlalchemy import event

from fixtures.seed import FIXED_DT, add_jobs_cache_row, seed_minimal, session
from model import Jobs_cache  # type: ignore

pytestmark = pytest.mark.multiengine


def _entry(name, data=b"payload", checksum="sum"):
    return {"job_name": "testjob", "service_id": None, "file_name": name, "data": data, "checksum": checksum}


def test_batch_updates_inserts_and_deletes_together(db):
    seed_minimal(db)
    add_jobs_cache_row(db, file_name="keep.txt", data=b"old")
    add_jobs_cache_row(db, file_name="remove.txt", data=b"gone")

    assert db.upsert_job_caches([_entry("keep.txt", b"new"), _entry("added.txt")], deletions=[_entry("remove.txt")]) == ""

    with session(db) as s:
        rows = {row.file_name: row for row in s.query(Jobs_cache)}
        assert set(rows) == {"keep.txt", "added.txt"}
        assert (rows["keep.txt"].data, rows["keep.txt"].checksum) == (b"new", "sum")
        assert rows["added.txt"].data == b"payload"
        assert rows["keep.txt"].last_update.replace(tzinfo=None) > FIXED_DT.replace(tzinfo=None)


def test_equal_checksum_keeps_the_data_but_refreshes_the_expiry(db):
    seed_minimal(db)
    add_jobs_cache_row(db, file_name="same.txt", data=b"old")

    assert db.upsert_job_caches([_entry("same.txt", b"ignored", "seedsum")]) == ""

    with session(db) as s:
        row = s.query(Jobs_cache).filter_by(file_name="same.txt").one()
        assert row.data == b"old"
        assert row.last_update.replace(tzinfo=None) > FIXED_DT.replace(tzinfo=None)


@pytest.mark.parametrize("deletion", [True, False])
def test_a_malformed_batch_is_refused_before_any_write(db, deletion):
    seed_minimal(db)
    bad = {"file_name": "missing-keys"}

    result = db.upsert_job_caches([_entry("new.txt")], deletions=[bad]) if deletion else db.upsert_job_caches([_entry("new.txt"), bad])

    assert result.startswith("Malformed job cache deletion" if deletion else "Malformed job cache entry")
    with session(db) as s:
        assert s.query(Jobs_cache).count() == 0


def test_a_driver_error_on_the_second_row_leaves_the_previous_pair_complete(db, monkeypatch):
    """The reason the method exists: the first row of the pair must not stay stored when the second one fails."""
    seed_minimal(db)
    add_jobs_cache_row(db, file_name="cert.pem", data=b"old certificate")
    add_jobs_cache_row(db, file_name="key.pem", data=b"old key")
    log = Mock()
    monkeypatch.setattr(db, "logger", log)

    def fail_on_the_key(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE bw_jobs_cache") and "k2" in str(parameters):
            raise RuntimeError("credential=secret payload=secret")

    event.listen(db.sql_engine, "before_cursor_execute", fail_on_the_key)
    try:
        result = db.upsert_job_caches([_entry("cert.pem", b"new certificate", "c2"), _entry("key.pem", b"new key", "k2")])
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", fail_on_the_key)

    assert result == "An error occurred while saving job caches"
    log.error.assert_called_once_with("Failed to save job caches (RuntimeError)")
    with session(db) as s:
        assert {row.file_name: row.data for row in s.query(Jobs_cache)} == {"cert.pem": b"old certificate", "key.pem": b"old key"}
    # The scoped session is usable afterwards: the failed transaction was rolled back, not carried into the next caller.
    assert db.upsert_job_caches([_entry("cert.pem", b"retry certificate", "c3"), _entry("key.pem", b"retry key", "k3")]) == ""
    assert db.get_job_cache_file("testjob", "key.pem") == b"retry key"


def test_a_read_only_database_refuses_and_keeps_the_rows(db):
    seed_minimal(db)
    add_jobs_cache_row(db, file_name="original.txt", data=b"original")
    db.readonly = True

    assert db.upsert_job_caches([_entry("new.txt")], deletions=[_entry("original.txt")]) == "The database is read-only, the changes will not be saved"

    with session(db) as s:
        assert [(row.file_name, row.data) for row in s.query(Jobs_cache)] == [("original.txt", b"original")]


def test_a_deletions_only_call_removes_the_whole_set_and_only_that_set(db):
    """`Job.del_caches` withdraws a certificate, its key and its marker with no entry to write."""
    seed_minimal(db)
    for name in ("cert.pem", "key.pem", "fingerprint", "other.pem"):
        add_jobs_cache_row(db, file_name=name, data=b"x")

    assert db.upsert_job_caches([], deletions=[_entry(name) for name in ("cert.pem", "key.pem", "fingerprint")]) == ""

    with session(db) as s:
        assert {row.file_name for row in s.query(Jobs_cache)} == {"other.pem"}
