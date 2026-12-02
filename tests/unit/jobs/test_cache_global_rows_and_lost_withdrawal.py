"""Two production paths the lost-acknowledgement recovery of the job cache still missed (F9-CACHE, after F6 to F8).

Finding 1: `repair_interrupted_sets` judged only rows that carry a `service_id` and walked only service directories. Single-site `custom-cert.py` stores the default
server override with `service_id=""`, in the plugin's root cache directory, so a lost acknowledgement of its replacement kept the marker and nobody read it.

Finding 2: a withdrawal whose deletion committed but whose acknowledgement was lost returned `(False, err, [])` with files and rows gone, so `custom-cert.py` exited
`2`, which publishes nothing, and the retry found nothing to withdraw (exit `0`): the instances kept serving the refused default-server certificate for good.
The decision to push is `ret in CHANGED_CODES` in `src/worker/tasks.py`; these tests run the job script itself and ask that tuple.
"""

import runpy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID

import jobs
from jobs import cache_publication_lock, repair_interrupted_sets

from test_cache_interrupted_sets import NEW, OLD, PLUGIN, FakeDb, _job, _next_process, _push_after_repair, _rows, _seed, _shipped, _snapshot
from test_cache_repair_roots_and_markers import _layout
from test_cache_row_truth import ERROR, LossyDb, _markers, _push

ROOT = Path(__file__).resolve().parents[3]
CUSTOM_CERT = ROOT / "src" / "common" / "core" / "customcert" / "jobs" / "custom-cert.py"
CERT_CACHE, KEY_CACHE = "default-server-cert.pem", "default-server-key.pem"


def _tasks():
    """`src/worker/tasks.py`, loaded the way the worker tests load it (celery, redis and kombu are stubbed there)."""
    worker_tests = str(Path(__file__).resolve().parents[1] / "worker")
    if worker_tests not in sys.path:
        sys.path.append(worker_tests)
    from test_delivery_guarantees import TASKS

    return TASKS


def _root_files(shipped: dict) -> dict:
    """The files of the plugin's ROOT directory (no service directory) among what the push would carry."""
    return {name.split("/", 1)[1]: data for name, data in shipped.items() if name.startswith(f"{PLUGIN}/") and name.count("/") == 1}


def _global_rows(files=OLD):
    return _rows(files, service="")


# ── finding 1: sets stored without a service id ─────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("started", [False, True], ids=["push", "job-start-then-push"])
@pytest.mark.parametrize(
    "commit, raises", [(True, False), (False, False), (True, True), (False, True)], ids=["ack-lost", "rolled-back", "raised-after-commit", "raised-rolled-back"]
)
def test_a_global_pair_whose_replacement_answered_with_an_error_ends_as_the_rows_say(tmp_path, monkeypatch, commit, raises, started):
    link, real = _layout(tmp_path, "run", monkeypatch)
    db = LossyDb(_global_rows(), commit=commit, raises=raises)
    job = _job(link, db, monkeypatch)
    _seed(job, OLD, service="")

    ok, err = job.cache_files(NEW, service_id="")

    assert ok is False and err
    assert len(_markers(real)) == 2, "the model: both staged files stay, in the plugin root"
    expected = NEW if commit else OLD
    assert db.rows == _global_rows(expected)
    if started:
        # an ordinary start of another job: reconcile and restore sweep, with every marker older than the grace period
        from test_cache_row_truth import _ordinary_start

        _ordinary_start(real, tmp_path, db)
        assert len(_markers(real)) == 2, "neither the startup reconcile nor the restore sweep judged a marker"

    assert _root_files(_push(job, db)) == expected, "the pushed pair equals the rows"
    assert _markers(real) == []


def test_a_global_pair_replaced_when_the_old_one_was_committed_ships_the_old_pair_without_the_repair(tmp_path, monkeypatch):
    """The model itself: without the repair the pair that would be copied is the OLD one although the replacement is committed."""
    db = LossyDb(_global_rows(), commit=True)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job, OLD, service="")

    assert job.cache_files(NEW, service_id="")[0] is False

    assert _root_files(_shipped(job.job_path.parent)) == OLD
    assert db.rows == _global_rows(NEW)


def test_killed_after_the_first_unlink_of_a_global_withdrawal_the_next_push_ships_the_whole_pair(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb(_global_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job, OLD, service="")
    real_take_out, calls = jobs._take_out, []

    def take_out(path):
        kept = real_take_out(path)
        calls.append(path.name)
        if len(calls) == 1:
            killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))
        return kept

    monkeypatch.setattr(jobs, "_take_out", take_out)
    job.del_caches(tuple(OLD), service_id="")

    assert sorted(path.name for path in killed["tree"]) == ["key.pem"], "the model: cert.pem is gone, key.pem is still there"
    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert _root_files(_shipped(after.job_path.parent)) != OLD, "without the repair the half pair is what would be shipped"
    assert _root_files(_push_after_repair(after, db_after)) == OLD


def test_killed_after_the_commit_of_a_global_withdrawal_nothing_of_the_pair_is_shipped(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb(_global_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job, OLD, service="")
    db.after_commit = lambda: killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))
    job.del_caches(tuple(OLD), service_id="")

    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert _root_files(_push_after_repair(after, db_after)) == {}


def test_the_repair_leaves_a_rowless_file_and_a_folder_row_of_the_plugin_root_alone(tmp_path, monkeypatch):
    """A file at the root without a row is a legitimate job file: never deleted. A `folder:` or `.tgz` row is an archive, not a file the repair rewrites. A
    marker that is not a staged set (`.x.<8>.bw-tmp`, a plain write) is not the repair's either."""
    rows = {
        ("", "tracked.list"): b"tracked",
        ("", "folder:/var/cache/bunkerweb/customcert/dir.tgz"): b"archive",
        ("", "bundle.tgz"): b"archive",
    }
    db = FakeDb(rows)
    job = _job(tmp_path, db, monkeypatch)
    (job.job_path / "rowless.txt").write_bytes(b"mine")
    plain_temporary = job.job_path / ".other.abcdefgh.bw-tmp"
    plain_temporary.write_bytes(b"in progress")

    with cache_publication_lock():
        repaired = repair_interrupted_sets(db, job.logger)

    assert repaired == ["customcert/tracked.list"], "the missing file of a plain row is rewritten from its row, nothing else"
    assert (job.job_path / "rowless.txt").read_bytes() == b"mine"
    assert plain_temporary.exists()
    assert not (job.job_path / "bundle.tgz").exists()
    assert not [path for path in job.job_path.rglob("*") if path.name.startswith("folder:") or path.name == "dir.tgz"]


def test_a_staged_set_marker_of_the_plugin_root_without_a_row_goes(tmp_path, monkeypatch):
    """A first global set killed before its commit: the staged files have no row, there is no target."""
    db = LossyDb({}, commit=False)
    job = _job(tmp_path, db, monkeypatch)

    assert job.cache_files(NEW, service_id="")[0] is False

    assert len(_markers(tmp_path)) == 2
    assert _push(job, db) == {}
    assert _markers(tmp_path) == []


# ── finding 2: a committed withdrawal whose acknowledgement was lost ───────────────────────────────────────────────────


def _pair(common_name):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(common_name)]), critical=False)
        .sign(key, hashes.SHA256())
    )
    return certificate.public_bytes(Encoding.PEM), key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())


REFUSED = _pair("www.example.com")  # covers the configured service: refused by the coalescence rule
PAIR = {CERT_CACHE: REFUSED[0], KEY_CACHE: REFUSED[1]}


class JobDb(LossyDb):
    """What the script asks of the database besides the cache. Only the FIRST batch write is lossy: the script's later no-op withdrawal (the skipped service) goes
    through, so the exit code is the one of the default-server withdrawal alone."""

    writes = 0

    def upsert_job_caches(self, entries, *, deletions=()):
        self.writes += 1
        if self.writes > 1:
            return FakeDb.upsert_job_caches(self, entries, deletions=deletions)
        return super().upsert_job_caches(entries, deletions=deletions)

    def sync_managed_attachments(self, *args, **kwargs):
        return ""

    def import_certificate(self, **kwargs):
        return "", None


def _run_custom_cert(job, monkeypatch, *, override=True):
    """The job script itself, over `job`, single-site, with a default-server override that covers the configured service (refused, and withdrawn when cached)."""
    monkeypatch.setattr(jobs, "Job", lambda *args, **kwargs: job)
    for name in (
        "MULTISITE",
        "USE_CUSTOM_SSL",
        "DEFAULT_SERVER_SSL_CERT",
        "DEFAULT_SERVER_SSL_KEY",
        "DEFAULT_SERVER_SSL_CERT_DATA",
        "DEFAULT_SERVER_SSL_KEY_DATA",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SERVER_NAME", "www.example.com")
    monkeypatch.setenv("MULTISITE", "no")
    monkeypatch.setenv("USE_CUSTOM_SSL", "no")
    if override:
        monkeypatch.setenv("DEFAULT_SERVER_SSL_CERT_DATA", REFUSED[0].decode())
        monkeypatch.setenv("DEFAULT_SERVER_SSL_KEY_DATA", REFUSED[1].decode())
    with pytest.raises(SystemExit) as raised:
        runpy.run_path(str(CUSTOM_CERT), run_name="__main__")
    return raised.value.code


def _stored_pair_job(tmp_path, monkeypatch, db):
    job = _job(tmp_path, db, monkeypatch)
    _seed(job, PAIR, service="")
    return job


@pytest.mark.parametrize("raises", [False, True], ids=["string", "raise"])
def test_a_withdrawal_whose_acknowledgement_was_lost_is_published_by_the_job(tmp_path, monkeypatch, raises):
    tasks = _tasks()
    db = JobDb(_global_rows(PAIR), commit=True, raises=raises)
    job = _stored_pair_job(tmp_path, monkeypatch, db)

    code = _run_custom_cert(job, monkeypatch)

    assert db.rows == {}, "the model: the deletion committed"
    assert code in tasks.CHANGED_CODES, "the worker pushes: the instances still serve the refused certificate"
    assert code in tasks.SUCCESS_CODES, "the withdrawal happened: it is not a failed run"
    assert _root_files(_push(job, db)) == {}, "what is pushed has no default-server pair"


@pytest.mark.parametrize("raises", [False, True], ids=["string", "raise"])
def test_the_retry_of_a_published_withdrawal_changes_nothing(tmp_path, monkeypatch, raises):
    db = JobDb(_global_rows(PAIR), commit=True, raises=raises)
    job = _stored_pair_job(tmp_path, monkeypatch, db)
    _run_custom_cert(job, monkeypatch)

    retry = JobDb({}, commit=True)
    job.db = retry
    assert _run_custom_cert(job, monkeypatch) == 2, "the refused material is still configured and nothing is cached: refused, as on any first run"


@pytest.mark.parametrize("raises", [False, True], ids=["string", "raise"])
def test_a_withdrawal_that_was_rolled_back_is_not_published_and_keeps_the_pair(tmp_path, monkeypatch, raises):
    tasks = _tasks()
    db = JobDb(_global_rows(PAIR), commit=False, raises=raises)
    job = _stored_pair_job(tmp_path, monkeypatch, db)

    code = _run_custom_cert(job, monkeypatch)

    assert code == 2 and code not in tasks.CHANGED_CODES, "nothing changed on disk: the failure bit keeps the retry"
    assert db.rows == _global_rows(PAIR)
    assert {name: (job.job_path / name).read_bytes() for name in PAIR} == PAIR


@pytest.mark.parametrize("commit", [True, False], ids=["committed", "rolled-back"])
def test_a_withdrawal_whose_rows_cannot_be_read_is_failed_and_published_by_the_job(tmp_path, monkeypatch, commit):
    """Neither answer is known and the files are out of the cache: the run fails (bit 2) and ships (bit 1), so the push settles disk against the rows under the
    lock: rows gone ship nothing, rows kept are rewritten by the repair first."""
    tasks = _tasks()
    db = JobDb(_global_rows(PAIR), commit=commit)
    job = _stored_pair_job(tmp_path, monkeypatch, db)
    real_get, state = db.get_job_cache_file, {"after": False}
    real_upsert = db.upsert_job_caches

    def get(*args, **kwargs):
        if state["after"]:
            raise RuntimeError("connection lost")
        return real_get(*args, **kwargs)

    def upsert(*args, **kwargs):
        try:
            return real_upsert(*args, **kwargs)
        finally:
            state["after"] = True

    db.get_job_cache_file, db.upsert_job_caches = get, upsert
    real_del_caches = job.del_caches

    def del_caches(*args, **kwargs):
        # the database is unreachable only for the readback of this one withdrawal
        try:
            return real_del_caches(*args, **kwargs)
        finally:
            state["after"] = False

    job.del_caches = del_caches

    code = _run_custom_cert(job, monkeypatch)

    assert code == 3 and code in tasks.CHANGED_CODES and code not in tasks.SUCCESS_CODES
    assert _root_files(_push(job, db)) == ({} if commit else PAIR)


@pytest.mark.parametrize("commit", [True, False], ids=["committed", "rolled-back"])
def test_a_cleared_override_whose_withdrawal_cannot_be_read_back_is_failed_and_published(tmp_path, monkeypatch, commit):
    """The other withdrawal of `process_default_server`: the operator removed the override, the deletion's outcome is unknown and the files are out."""
    tasks = _tasks()
    db = JobDb(_global_rows(PAIR), commit=commit)
    job = _stored_pair_job(tmp_path, monkeypatch, db)
    state = {"after": False}
    real_get, real_upsert, real_del_caches = db.get_job_cache_file, db.upsert_job_caches, job.del_caches

    def get(*args, **kwargs):
        if state["after"]:
            raise RuntimeError("connection lost")
        return real_get(*args, **kwargs)

    def upsert(*args, **kwargs):
        try:
            return real_upsert(*args, **kwargs)
        finally:
            state["after"] = True

    def del_caches(*args, **kwargs):
        try:
            return real_del_caches(*args, **kwargs)
        finally:
            state["after"] = False

    db.get_job_cache_file, db.upsert_job_caches, job.del_caches = get, upsert, del_caches

    code = _run_custom_cert(job, monkeypatch, override=False)

    assert code == 3 and code in tasks.CHANGED_CODES and code not in tasks.SUCCESS_CODES
    assert _root_files(_push(job, db)) == ({} if commit else PAIR)


def test_a_withdrawal_that_changed_nothing_stays_a_failed_run_that_publishes_nothing(tmp_path, monkeypatch):
    """The database refuses and the rows are still there: the files go back, nothing left the cache (exit 2, as before)."""
    tasks = _tasks()
    db = JobDb(_global_rows(PAIR), commit=False)
    job = _stored_pair_job(tmp_path, monkeypatch, db)

    code = _run_custom_cert(job, monkeypatch)

    assert code not in tasks.CHANGED_CODES


# ── del_caches / del_cache(db_first): the three outcomes ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("raises", [False, True], ids=["string", "raise"])
def test_del_caches_reports_a_confirmed_commit_as_done_with_the_names_it_removed(tmp_path, monkeypatch, raises):
    db = LossyDb(_rows(), commit=True, raises=raises)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)

    assert job.del_caches(tuple(OLD), service_id="svc.example") == (True, "", list(OLD))
    assert not (job.job_path / "svc.example").exists(), "the emptied service directory goes too"


def test_del_caches_reports_the_files_that_left_the_cache_when_the_outcome_is_unknown(tmp_path, monkeypatch):
    db = LossyDb(_rows(), commit=True)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    db.get_job_cache_file = Mock(side_effect=[{"checksum": "x"}, {"checksum": "x"}] + [RuntimeError("connection lost")] * 4)

    ok, err, removed = job.del_caches(tuple(OLD), service_id="svc.example")

    assert ok is False and err and removed == list(OLD), "failed, and the cache directory did change"


def test_del_caches_reports_nothing_when_the_rows_are_confirmed_present_and_the_files_are_back(tmp_path, monkeypatch):
    db = LossyDb(_rows(), commit=False)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)

    assert job.del_caches(tuple(OLD), service_id="svc.example") == (False, ERROR, [])


def test_a_single_withdrawal_whose_row_cannot_be_read_is_failed_and_the_file_stays_out(tmp_path, monkeypatch):
    db = LossyDb(_rows(), commit=True)
    job = _job(tmp_path, db, monkeypatch)
    _seed(job)
    db.get_job_cache_file = Mock(side_effect=RuntimeError("connection lost"))

    ok, err = job.del_cache("key.pem", service_id="svc.example", db_first=True)

    assert ok is False and err
    assert not (job.job_path / "svc.example" / "key.pem").exists()
