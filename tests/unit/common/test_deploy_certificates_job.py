"""deploy-certificates — turning inventory attachments into files an instance can serve.

The job is a script: the worker runs it by importing it, so these tests do the same with its
``Job`` dependency replaced by a fake. That exercises the real control flow — fingerprint
skip, prune, renewal, exit codes — rather than asserting on its source text.
"""

import importlib.util
import sys
from pathlib import Path
from unittest.mock import Mock

import jobs as jobs_module  # type: ignore
import pytest

ROOT = Path(__file__).resolve().parents[3]
JOB_FILE = ROOT / "src" / "common" / "core" / "certificates" / "jobs" / "deploy-certificates.py"


class _FakeJob:
    """Stands in for utils/jobs.py:Job with an in-memory cache."""

    def __init__(self, db, job_path, cached=None):
        self.db = db
        self.job_path = job_path
        self.cached = dict(cached or {})
        self.written = []
        self.sets = []
        self.failing = set()
        self.deleted = []
        self.job_name = "deploy-certificates"
        self.refusing_deletion = set()
        self.deleted_one_by_one = []

    def get_cache(self, name, *, service_id="", **_kwargs):
        return self.cached.get((service_id, name))

    def cache_file(self, name, content, *, service_id="", **_kwargs):
        raise AssertionError("a certificate, its key and its fingerprint are one set: they go through cache_files")

    def cache_files(self, files, *, service_id="", **_kwargs):
        self.sets.append((service_id, list(files)))
        if service_id in self.failing:
            return False, "disk full"
        for name, content in files.items():
            self.written.append((service_id, name))
            self.cached[(service_id, name)] = content
        return True, ""

    def del_cache(self, name, *, service_id="", **_kwargs):
        self.deleted_one_by_one.append((service_id, name))
        if service_id in self.refusing_deletion:
            return False, "An error occurred while saving job caches"
        self.cached.pop((service_id, name), None)
        return True, ""

    def del_caches(self, names, *, service_id="", **_kwargs):
        self.deleted.append((service_id, tuple(names)))
        if service_id in self.refusing_deletion:
            return False, "An error occurred while saving job caches", []
        rows = {(row["service_id"], row["file_name"]) for row in self.db.get_jobs_cache_files()}
        removed = [name for name in names if (service_id, name) in self.cached or (service_id, name) in rows]
        for name in names:
            self.cached.pop((service_id, name), None)
        return True, "", removed


def _stored(service_id):
    return {(service_id, name): b"material" for name in ("cert.pem", "key.pem", "fingerprint")}


def test_an_empty_service_directory_is_not_a_withdrawal_to_publish(monkeypatch, tmp_path):
    tmp_path.joinpath("gone.example.com").mkdir()
    job = _FakeJob(_db({}), tmp_path)

    assert _run(monkeypatch, job) == 0
    assert job.deleted == [("gone.example.com", ("cert.pem", "key.pem", "fingerprint"))], "the empty directory is still cleaned up"


def _run(monkeypatch, job):
    """Import the job module the way the worker does and return its exit code."""
    monkeypatch.setattr(jobs_module, "Job", lambda _logger, _path: job)
    name = f"bw_deploy_certificates_test_{len(sys.modules)}"
    spec = importlib.util.spec_from_file_location(name, JOB_FILE)
    module = importlib.util.module_from_spec(spec)
    try:
        with pytest.raises(SystemExit) as exit_info:
            spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
    return exit_info.value.code


def _certificate(name="app", fingerprint="aa", source="selfsigned"):
    return {
        "resource_id": f"id-{name}",
        "name": name,
        "source": source,
        "fingerprint": fingerprint,
        "certificate_pem": b"-----BEGIN CERTIFICATE-----\n",
        "private_key_pem": b"-----BEGIN PRIVATE KEY-----\n",
    }


def _db(deployable=None, due=(), certificates_changed=False, rows=(), attached=()):
    db = Mock()
    # The cache rows the database still holds for this job (service ids), and the services a non-revoked attachment names.
    db.get_jobs_cache_files.return_value = [{"service_id": service_id, "file_name": "cert.pem"} for service_id in rows]
    db.get_certificates.return_value = {
        "total": len(attached),
        "items": [{"revoked": False, "attachments": [{"service_id": service_id}]} for service_id in attached],
    }
    db.get_deployable_certificates.return_value = deployable or {}
    db.get_self_signed_certificates_due_for_renewal.return_value = list(due)
    db.renew_self_signed_certificate.return_value = ""
    # A real snapshot, not a Mock: the job reads `certificates_changed` to decide whether a run
    # that wrote nothing still owes the instances a push, and a bare Mock attribute is truthy —
    # which would make every test here take that branch by accident.
    db.get_metadata.return_value = {"certificates_changed": certificates_changed, "last_certificates_change": None}
    db.clear_applied_changes.return_value = ""
    return db


def test_writes_material_and_requests_a_reload(monkeypatch, tmp_path):
    job = _FakeJob(_db({"app.example.com": _certificate()}), tmp_path)

    assert _run(monkeypatch, job) == 1

    assert job.written == [("app.example.com", "cert.pem"), ("app.example.com", "key.pem"), ("app.example.com", "fingerprint")]


def test_unchanged_fingerprint_is_not_redeployed(monkeypatch, tmp_path):
    """Without this the hourly run would push and reload on every single tick."""
    cached = {("app.example.com", "fingerprint"): b"aa"}
    job = _FakeJob(_db({"app.example.com": _certificate(fingerprint="aa")}), tmp_path, cached=cached)

    assert _run(monkeypatch, job) == 0
    assert job.written == []


def test_rotated_fingerprint_is_redeployed(monkeypatch, tmp_path):
    cached = {("app.example.com", "fingerprint"): b"old"}
    job = _FakeJob(_db({"app.example.com": _certificate(fingerprint="new")}), tmp_path, cached=cached)

    assert _run(monkeypatch, job) == 1
    assert ("app.example.com", "cert.pem") in job.written


def test_detached_service_material_is_pruned(monkeypatch, tmp_path):
    """A detached, deleted or revoked certificate must stop being served."""
    tmp_path.joinpath("gone.example.com").mkdir()
    job = _FakeJob(_db({}), tmp_path, cached=_stored("gone.example.com"))

    assert _run(monkeypatch, job) == 1
    assert job.deleted == [("gone.example.com", ("cert.pem", "key.pem", "fingerprint"))]
    assert job.deleted_one_by_one == [], "three deletions with three outcomes can leave the key behind"


def test_still_attached_service_is_not_pruned(monkeypatch, tmp_path):
    tmp_path.joinpath("app.example.com").mkdir()
    cached = {("app.example.com", "fingerprint"): b"aa"}
    job = _FakeJob(_db({"app.example.com": _certificate(fingerprint="aa")}), tmp_path, cached=cached)

    assert _run(monkeypatch, job) == 0
    assert job.deleted == []


def test_due_self_signed_certificates_are_renewed_before_deploying(monkeypatch, tmp_path):
    db = _db({}, due=["id-1", "id-2"])
    job = _FakeJob(db, tmp_path)

    _run(monkeypatch, job)

    assert [call.args[0] for call in db.renew_self_signed_certificate.call_args_list] == ["id-1", "id-2"]


def test_a_failing_renewal_does_not_stop_the_deployment(monkeypatch, tmp_path):
    db = _db({"app.example.com": _certificate()}, due=["id-1"])
    db.renew_self_signed_certificate.return_value = "InvalidTag"
    job = _FakeJob(db, tmp_path)

    assert _run(monkeypatch, job) == 1
    assert ("app.example.com", "cert.pem") in job.written


def test_a_cache_write_failure_reports_an_error(monkeypatch, tmp_path):
    job = _FakeJob(_db({"app.example.com": _certificate()}), tmp_path)
    job.failing = {"app.example.com"}

    assert _run(monkeypatch, job) == 2


def test_a_pending_change_with_nothing_to_write_still_asks_for_a_push(monkeypatch, tmp_path):
    """The retry case, through the real control flow.

    An earlier run wrote this material and exited 1; its push failed, so the change flag is still
    raised and the scheduler re-dispatched the job. The fingerprint now matches, so nothing is
    written — and exiting 0 here would clear the flag for material the instances never received,
    with no periodic re-push to recover it. Ask for the push instead.
    """
    cached = {("app.example.com", "fingerprint"): b"aa"}
    db = _db({"app.example.com": _certificate(fingerprint="aa")}, certificates_changed=True)
    job = _FakeJob(db, tmp_path, cached=cached)

    assert _run(monkeypatch, job) == 1
    assert job.written == [], "the material was already on disk; this run only owes a push"
    db.clear_applied_changes.assert_not_called()


def test_the_three_files_of_one_certificate_are_stored_as_one_set_fingerprint_last(monkeypatch, tmp_path):
    """A kill between three separate writes would leave a mixed set; the fingerprint is the marker, so it goes last."""
    job = _FakeJob(_db({"app.example.com": _certificate()}), tmp_path)

    assert _run(monkeypatch, job) == 1
    assert job.sets == [("app.example.com", ["cert.pem", "key.pem", "fingerprint"])]


@pytest.fixture
def acknowledgements(monkeypatch):
    """Record the deferred acknowledgements instead of queueing them."""
    deferred = Mock(return_value="")
    monkeypatch.setattr(jobs_module, "defer_change_acknowledgement", deferred)
    return deferred


# One service already deployed (its fingerprint matches, nothing to write), one that deploys,
# one whose write fails. "changed" = the deploying one is present, "failed" = the failing one is.


def _matrix_job(tmp_path, *, changed, failed):
    deployable = {"kept.example.com": _certificate(fingerprint="aa")}
    cached = {("kept.example.com", "fingerprint"): b"aa"}
    if changed:
        deployable["new.example.com"] = _certificate(fingerprint="bb")
    if failed:
        deployable["bad.example.com"] = _certificate(fingerprint="cc")
    job = _FakeJob(_db(deployable), tmp_path, cached=cached)
    job.failing = {"bad.example.com"}
    return job


@pytest.mark.parametrize(
    "changed, failed, code, deferred, cleared",
    [
        (False, False, 0, False, True),  # nothing to do: the flag is already satisfied
        (True, False, 1, True, False),  # delivered by the push that follows: cleared only once it reached the instances
        (False, True, 2, False, False),  # nothing to publish, the failed service is still owed
        (True, True, 3, False, False),  # the deployed one is published, the flag stays up for the failed one
    ],
)
def test_exit_bits_and_flag_handling_for_every_changed_failed_cell(monkeypatch, tmp_path, acknowledgements, changed, failed, code, deferred, cleared):
    job = _matrix_job(tmp_path, changed=changed, failed=failed)

    assert _run(monkeypatch, job) == code

    assert acknowledgements.called is deferred
    assert job.db.clear_applied_changes.called is cleared
    assert ("new.example.com", "cert.pem") in job.written if changed else ("new.example.com", "cert.pem") not in job.written
    assert ("bad.example.com", "cert.pem") not in job.written


def test_a_prune_next_to_a_failed_service_is_still_published(monkeypatch, tmp_path, acknowledgements):
    tmp_path.joinpath("gone.example.com").mkdir()
    job = _FakeJob(_db({"bad.example.com": _certificate(fingerprint="cc")}), tmp_path, cached=_stored("gone.example.com"))
    job.failing = {"bad.example.com"}

    assert _run(monkeypatch, job) == 3
    assert job.deleted
    acknowledgements.assert_not_called()


def test_an_exception_after_a_deployment_still_publishes_it(monkeypatch, tmp_path, acknowledgements):
    """The loop deployed one service, then the prune step blew up: the written material must still ship."""
    job = _FakeJob(_db({"app.example.com": _certificate()}), tmp_path)

    class _BrokenPath:
        def is_dir(self):
            raise RuntimeError("disk gone")

    job.job_path = _BrokenPath()

    assert _run(monkeypatch, job) == 3
    acknowledgements.assert_not_called()


def test_a_refused_withdrawal_is_a_failure_and_keeps_the_retry_flag(monkeypatch, tmp_path, acknowledgements):
    """Finding 1: the database still holds the revoked certificate and key, so exiting "changed" lets the push acknowledge a withdrawal that did not happen."""
    tmp_path.joinpath("gone.example.com").mkdir()
    job = _FakeJob(_db({}), tmp_path)
    job.refusing_deletion = {"gone.example.com"}

    assert _run(monkeypatch, job) == 2
    acknowledgements.assert_not_called()
    job.db.clear_applied_changes.assert_not_called()


def test_a_withdrawal_that_took_files_out_and_could_not_say_how_it_ended_fails_and_publishes(monkeypatch, tmp_path, acknowledgements):
    """F9-CACHE: the files left the cache and the database did not say whether the rows went. The run fails (2) and publishes (1): exit 2 alone would publish
    nothing, and the retry would find no directory and no row."""
    tmp_path.joinpath("gone.example.com").mkdir()
    job = _FakeJob(_db({}), tmp_path)
    job.del_caches = lambda names, **_kwargs: (False, "outcome unknown", list(names))

    assert _run(monkeypatch, job) == 3


def test_a_refused_withdrawal_next_to_a_deployment_publishes_the_deployment(monkeypatch, tmp_path, acknowledgements):
    tmp_path.joinpath("gone.example.com").mkdir()
    job = _FakeJob(_db({"app.example.com": _certificate()}), tmp_path)
    job.refusing_deletion = {"gone.example.com"}

    assert _run(monkeypatch, job) == 3
    assert ("app.example.com", "cert.pem") in job.written
    acknowledgements.assert_not_called()


def test_a_withdrawal_is_retried_from_the_rows_when_the_local_files_are_gone(monkeypatch, tmp_path, acknowledgements):
    """The retry cannot rely on a service directory: a wiped cache leaves only the rows, and they still hold the revoked key."""
    job = _FakeJob(_db({}, rows=["gone.example.com"]), tmp_path)

    assert _run(monkeypatch, job) == 1
    assert job.deleted == [("gone.example.com", ("cert.pem", "key.pem", "fingerprint"))]


def test_a_service_whose_key_cannot_be_decrypted_is_a_failure(monkeypatch, tmp_path, acknowledgements):
    """Finding 3: attached, not deployable. Its old files stay (still attached) but the run did not deploy it, so it cannot acknowledge the change."""
    cached = {("locked.example.com", "fingerprint"): b"old"}
    job = _FakeJob(_db({}, attached=["locked.example.com"]), tmp_path, cached=cached)
    tmp_path.joinpath("locked.example.com").mkdir()

    assert _run(monkeypatch, job) == 2
    assert job.deleted == [], "the previous material of a still attached service is not withdrawn"
    acknowledgements.assert_not_called()
    job.db.clear_applied_changes.assert_not_called()


def test_an_undecryptable_service_does_not_stop_the_others(monkeypatch, tmp_path, acknowledgements):
    job = _FakeJob(_db({"app.example.com": _certificate()}, attached=["locked.example.com", "app.example.com"]), tmp_path)

    assert _run(monkeypatch, job) == 3
    assert ("app.example.com", "cert.pem") in job.written
    acknowledgements.assert_not_called()


def test_an_undecryptable_service_is_named_without_key_material(monkeypatch, tmp_path, caplog):
    job = _FakeJob(_db({}, attached=["locked.example.com"]), tmp_path)
    caplog.set_level("DEBUG")
    logged = []
    monkeypatch.setattr("logger.BWLogger.error", lambda self, message, *a, **k: logged.append(str(message)), raising=False)

    assert _run(monkeypatch, job) == 2

    text = " ".join(logged + [record.getMessage() for record in caplog.records])
    assert "locked.example.com" in text
    assert "PRIVATE KEY" not in text
