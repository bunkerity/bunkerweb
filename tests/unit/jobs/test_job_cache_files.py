"""`Job.cache_files`: a certificate and its key are published as a pair (dev 9579304a4, F2-CERTS).

The rows reach the database in one call (one transaction there), and on disk the files are written to temporary names first and renamed back to back. An
interruption, or a refusal of the rows, leaves the previous pair, complete.
"""

from unittest.mock import Mock

import pytest

import jobs
from jobs import Job

OLD = {"cert.pem": b"old certificate", "key.pem": b"old key"}
NEW = {"cert.pem": b"new certificate", "key.pem": b"new key"}


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path)
    instance = Job.__new__(Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    instance.job_path = tmp_path / "customcert"
    instance.job_path.mkdir()
    instance.job_name = "custom-cert"
    instance.logger = Mock()
    instance.db = Mock()
    instance.db.upsert_job_caches.return_value = ""
    return instance


def _seed(job, service="svc.example"):
    (job.job_path / service).mkdir(parents=True, exist_ok=True)
    for name, content in OLD.items():
        (job.job_path / service / name).write_bytes(content)


def _disk(job, service="svc.example"):
    return {path.name: path.read_bytes() for path in sorted((job.job_path / service).iterdir())}


def test_the_pair_is_sent_to_the_database_in_one_call(job):
    assert job.cache_files(NEW, service_id="svc.example") == (True, "success")

    job.db.upsert_job_caches.assert_called_once()
    entries = job.db.upsert_job_caches.call_args.args[0]
    assert {(entry["service_id"], entry["file_name"], entry["data"]) for entry in entries} == {("svc.example", name, data) for name, data in NEW.items()}
    assert all(entry["job_name"] == "custom-cert" and entry["checksum"] for entry in entries)
    assert _disk(job) == NEW


def test_a_replace_that_fails_after_the_commit_is_finished_from_the_row(job, monkeypatch):
    """The rows are committed first: a rename that fails afterwards is made good from them, so the disk never keeps one half of the new set."""
    _seed(job)
    real_replace = jobs.os_replace
    calls = []

    def second_replace_fails(source, target):
        calls.append(target.name)
        if len(calls) == 2:
            raise OSError("interrupted between the two writes")
        real_replace(source, target)

    monkeypatch.setattr(jobs, "os_replace", second_replace_fails)

    assert job.cache_files(NEW, service_id="svc.example") == (True, "success")

    assert calls == ["cert.pem", "key.pem"], "the first file was replaced before the second failed"
    assert _disk(job) == NEW, "the second file was written again from the row: the pair is whole and no temporary file is left"
    job.db.upsert_job_caches.assert_called_once()


def test_a_replace_and_a_rewrite_that_both_fail_report_the_set_failed_and_keep_the_staged_files_as_evidence(job, monkeypatch):
    """The rows committed, the targets are still the previous set: the staged files are what tells the next repair so, and it settles the set from the rows."""
    _seed(job)
    monkeypatch.setattr(jobs, "os_replace", Mock(side_effect=OSError("disk gone")))
    monkeypatch.setattr(jobs, "_write_atomic", Mock(side_effect=OSError("disk gone")))

    ok, err = job.cache_files(NEW, service_id="svc.example")

    assert ok is False and "disk gone" in err
    on_disk = _disk(job)
    assert {name: data for name, data in on_disk.items() if not name.startswith(".")} == OLD, "no target was touched"
    assert sorted(name.split(".set.")[0] for name in on_disk if name.endswith(".bw-tmp")) == [".cert.pem", ".key.pem"], "both staged files stay"

    monkeypatch.undo()
    monkeypatch.setattr(jobs, "CACHE_PATH", job.job_path.parent)
    rows = {("svc.example", name): data for name, data in NEW.items()}
    job.db.get_jobs_cache_files.return_value = [
        {"job_name": "custom-cert", "service_id": svc, "file_name": name, "plugin_id": "customcert", "checksum": "x"} for (svc, name) in rows
    ]
    job.db.get_job_cache_file.side_effect = lambda _job, name, **kwargs: rows[(kwargs["service_id"], name)]
    with jobs.cache_publication_lock():
        jobs.repair_interrupted_sets(job.db, job.logger)
    assert _disk(job) == NEW, "settled from the rows, no temporary left"


def test_a_refused_database_write_leaves_the_previous_pair_and_keeps_the_staged_files(job):
    """An error is "outcome unknown" (the rows may have committed): no rename happened, and the staged files stay for the repair to judge against the rows."""
    _seed(job)
    job.db.upsert_job_caches.return_value = "An error occurred while saving job caches"

    assert job.cache_files(NEW, service_id="svc.example") == (False, "An error occurred while saving job caches")

    on_disk = _disk(job)
    assert {name: data for name, data in on_disk.items() if not name.startswith(".")} == OLD, "no rename happened: the previous pair was never touched"
    assert sorted(name.split(".set.")[0] for name in on_disk if name.endswith(".bw-tmp")) == [".cert.pem", ".key.pem"]


def test_a_first_issue_that_fails_leaves_no_file_at_all(job):
    job.db.upsert_job_caches.side_effect = RuntimeError("database down")

    ok, err = job.cache_files(NEW, service_id="svc.example")

    assert ok is False and "database down" in err
    on_disk = _disk(job)
    assert {name for name in on_disk if not name.startswith(".")} == set(), "no target was written"
    assert (
        len([name for name in on_disk if name.endswith(".bw-tmp")]) == 2
    ), "the staged files stay: the call may have committed (the repair removes them if it did not)"


def test_the_mode_of_the_replaced_files_is_kept(job):
    _seed(job)
    (job.job_path / "svc.example" / "key.pem").chmod(0o640)

    assert job.cache_files(NEW, service_id="svc.example")[0]

    assert (job.job_path / "svc.example" / "key.pem").stat().st_mode & 0o777 == 0o640


def test_a_name_outside_the_plugin_directory_is_refused_before_anything_is_written(job):
    ok, err = job.cache_files({"cert.pem": b"x", "../escape.pem": b"y"}, service_id="svc.example")

    assert ok is False and err
    assert not (job.job_path / "svc.example").exists()
    job.db.upsert_job_caches.assert_not_called()
