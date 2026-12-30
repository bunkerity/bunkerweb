"""``Job.del_cache(db_first=True)``: the row goes first, and a database failure puts the file back (dev 8026347f4)."""

from unittest.mock import Mock

import pytest

import jobs
from jobs import Job


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path)
    instance = Job.__new__(Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    instance.job_path = tmp_path / "feeds"
    instance.job_path.mkdir()
    instance.job_name = "feed-download"
    instance.logger = Mock()
    instance.db = Mock()
    instance.db.delete_job_cache.return_value = ""
    return instance


def _seed(job, service_id=""):
    target = job.job_path / service_id / "list.list"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"192.0.2.1\n")
    return target


@pytest.mark.parametrize("failure", ["row refused", RuntimeError("db down")])
def test_database_failure_keeps_the_file(job, failure):
    target = _seed(job, "svc.example")
    if isinstance(failure, Exception):
        job.db.delete_job_cache.side_effect = failure
    else:
        job.db.delete_job_cache.return_value = failure

    ok, err = job.del_cache("list.list", service_id="svc.example", db_first=True)

    assert not ok and err
    assert target.read_bytes() == b"192.0.2.1\n"
    assert not list(target.parent.glob(".*pending-delete"))


def test_success_removes_file_row_and_empty_directory(job):
    target = _seed(job, "svc.example")
    assert job.del_cache("list.list", service_id="svc.example", db_first=True) == (True, "")
    assert not target.exists() and not target.parent.exists()
    job.db.delete_job_cache.assert_called_once_with("list.list", job_name="feed-download", service_id="svc.example", allow_sensitive=True)


def test_missing_file_still_deletes_the_row(job):
    assert job.del_cache("gone.list", db_first=True) == (True, "")
    job.db.delete_job_cache.assert_called_once()


def test_default_order_is_unchanged(job):
    """Without db_first the file goes first, as every other caller expects."""
    target = _seed(job)
    job.db.delete_job_cache.side_effect = lambda *a, **k: "" if not target.exists() else "file still there"
    assert job.del_cache("list.list") == (True, "")
