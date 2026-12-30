"""F2-CERTS: a certificate and its key are published as a pair, and the two exit bits of `custom-cert.py` add up.

Finding 1: `custom-cert.py` and `self-signed.py` stored the certificate and the key by two separate cache writes. A process killed between them
left the database holding the new certificate and the previous key. Both scripts now go through `Job.cache_files`, which stores the rows in one transaction.
The kill is modelled by a database fake that takes a snapshot of what it holds at the moment the key write is attempted and then raises: the snapshot is what
a killed process leaves behind.

Finding 2: the default-server result replaced the per-service one (`if status == 0`), so a changed default-server certificate next to a failed service exited 2
(nothing published) and a refused default-server override next to a changed service exited 1 (the failure hidden).
"""

import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import certificate_utils
import jobs

ROOT = Path(__file__).resolve().parents[3]
CUSTOM_CERT = ROOT / "src" / "common" / "core" / "customcert" / "jobs" / "custom-cert.py"
SELF_SIGNED = ROOT / "src" / "common" / "core" / "selfsigned" / "jobs" / "self-signed.py"
OLD = {"cert.pem": b"old certificate", "key.pem": b"old key"}


class Killed(BaseException):
    """The process died here: nothing after this point ran."""


class MemoryDb:
    """The job-cache rows of the database, in memory. `kill_on` names the file whose write kills the process."""

    def __init__(self, rows, kill_on):
        self.rows = rows
        self.kill_on = kill_on
        self.snapshot = None
        self.import_certificate = Mock(return_value=("", None))
        self.sync_managed_attachments = Mock(return_value="")

    def _die(self):
        if self.snapshot is None:  # the first death is the one that counts: a later write is the job's own rollback
            self.snapshot = dict(self.rows)
        raise Killed()

    def upsert_job_cache(self, service_id, name, data, *, job_name=None, checksum=None):
        if name == self.kill_on:
            self._die()
        self.rows[(service_id or "", name)] = data
        return ""

    def upsert_job_caches(self, entries, *, deletions=()):
        if any(entry["file_name"] == self.kill_on for entry in entries):
            self._die()
        for entry in entries:
            self.rows[(entry["service_id"] or "", entry["file_name"])] = entry["data"]
        return ""

    def delete_job_cache(self, name, *, job_name=None, service_id=None, allow_sensitive=False):
        self.rows.pop((service_id or "", name), None)
        return ""

    def get_job_cache_file(self, job_name, name, *, service_id="", **_):
        return self.rows.get((service_id or "", name))


@pytest.fixture
def job(tmp_path, monkeypatch):
    """A real `Job` whose cache directory is `tmp_path/cache`, over the in-memory rows."""
    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path)
    instance = jobs.Job.__new__(jobs.Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    instance.job_path = tmp_path / "cache"
    instance.job_path.mkdir()
    instance.job_name = "fake"
    instance.logger = Mock()
    instance.db = MemoryDb({}, kill_on="key.pem")
    return instance


def _seed(job, service):
    (job.job_path / service).mkdir(parents=True, exist_ok=True)
    for name, content in OLD.items():
        (job.job_path / service / name).write_bytes(content)
        job.db.rows[(service, name)] = content


def _disk(job, service):
    return {path.name: path.read_bytes() for path in sorted((job.job_path / service).glob("*.pem"))}


def _run(script, monkeypatch, job):
    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *args: job))
    monkeypatch.setitem(sys.modules, "logger", SimpleNamespace(getLogger=lambda *args: Mock()))
    monkeypatch.setattr(sys, "path", list(sys.path))
    with pytest.raises(BaseException) as exited:
        runpy.run_path(str(script))
    return exited.value


def _environment(monkeypatch, **extra):
    for name in ("DEFAULT_SERVER_SSL_CERT", "DEFAULT_SERVER_SSL_KEY", "DEFAULT_SERVER_SSL_CERT_DATA", "DEFAULT_SERVER_SSL_KEY_DATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MULTISITE", "yes")
    monkeypatch.setenv("SERVER_NAME", "a.example.com")
    for name, value in extra.items():
        monkeypatch.setenv(name, value)


def _assert_a_killed_run_left_a_whole_pair(job, service, new):
    """What the database held when the process died is the old pair, and the disk holds one pair or the other, never half of each."""
    assert job.db.snapshot is not None, "the key write was never attempted"
    assert {name: data for (owner, name), data in job.db.snapshot.items() if owner == service} == OLD
    assert _disk(job, service) in (OLD, new)


def test_custom_cert_a_killed_run_leaves_the_stored_pair_whole(job, monkeypatch):
    cert, key = certificate_utils.generate_self_signed("a.example.com", [])
    _seed(job, "a.example.com")
    _environment(monkeypatch, **{"a.example.com_USE_CUSTOM_SSL": "yes", "a.example.com_CUSTOM_SSL_CERT_PRIORITY": "data"})
    monkeypatch.setenv("a.example.com_CUSTOM_SSL_CERT_DATA", cert.decode())
    monkeypatch.setenv("a.example.com_CUSTOM_SSL_KEY_DATA", key.decode())

    _run(CUSTOM_CERT, monkeypatch, job)

    _assert_a_killed_run_left_a_whole_pair(job, "a.example.com", {"cert.pem": cert, "key.pem": key})


def test_self_signed_a_killed_run_leaves_the_stored_pair_whole(job, monkeypatch, tmp_path):
    _seed(job, "a.example.com")
    source = SELF_SIGNED.read_text(encoding="utf-8")
    for old, new in (
        ('Path(sep, "var", "tmp", "bunkerweb")', f"Path({str(tmp_path / 'tmp')!r})"),
        ('Path(sep, "var", "cache", "bunkerweb", "selfsigned")', f"Path({str(job.job_path)!r})"),
    ):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    script = tmp_path / "self-signed.py"
    script.write_text(source, encoding="utf-8")
    _environment(monkeypatch, **{"a.example.com_GENERATE_SELF_SIGNED_SSL": "yes"})

    _run(script, monkeypatch, job)

    assert job.db.snapshot is not None, "the key write was never attempted"
    assert {name: data for (owner, name), data in job.db.snapshot.items() if owner == "a.example.com"} == OLD
    disk = _disk(job, "a.example.com")
    assert disk == OLD or (disk["cert.pem"] != OLD["cert.pem"] and disk["key.pem"] != OLD["key.pem"]), "the disk holds half of each pair"


# --- finding 2: the exit bits ---------------------------------------------------------------------------------------------------------------


def _fake_job():
    job = Mock()
    job.cache_hash.return_value = None
    job.cache_file.return_value = (True, "")
    job.cache_files.return_value = (True, "")
    job.del_cache.return_value = (True, "")
    job.del_caches.return_value = (True, "", [])
    job.db.import_certificate.return_value = ("", None)
    job.db.sync_managed_attachments.return_value = ""
    return job


DEFAULT = {"unchanged": 0, "changed": 1, "refused": 2}
SERVICES = {"none": 0, "changed": 1, "failed": 2, "changed-and-failed": 3}


@pytest.mark.parametrize("services", SERVICES)
@pytest.mark.parametrize("default", DEFAULT)
def test_custom_cert_the_default_server_and_the_services_add_up(monkeypatch, default, services):
    _environment(monkeypatch, SERVER_NAME="a.example.com b.example.com")
    if default == "changed":
        cert, key = certificate_utils.generate_self_signed("unknown.test", [])
        monkeypatch.setenv("DEFAULT_SERVER_SSL_CERT_DATA", cert.decode())
        monkeypatch.setenv("DEFAULT_SERVER_SSL_KEY_DATA", key.decode())
    elif default == "refused":
        monkeypatch.setenv("DEFAULT_SERVER_SSL_CERT_DATA", "not a certificate")
        monkeypatch.setenv("DEFAULT_SERVER_SSL_KEY_DATA", "not a key")
    if services in ("changed", "changed-and-failed"):
        cert, key = certificate_utils.generate_self_signed("a.example.com", [])
        monkeypatch.setenv("a.example.com_USE_CUSTOM_SSL", "yes")
        monkeypatch.setenv("a.example.com_CUSTOM_SSL_CERT_PRIORITY", "data")
        monkeypatch.setenv("a.example.com_CUSTOM_SSL_CERT_DATA", cert.decode())
        monkeypatch.setenv("a.example.com_CUSTOM_SSL_KEY_DATA", key.decode())
    if services in ("failed", "changed-and-failed"):
        monkeypatch.setenv("b.example.com_USE_CUSTOM_SSL", "yes")
        monkeypatch.setenv("b.example.com_CUSTOM_SSL_CERT_PRIORITY", "data")
        monkeypatch.setenv("b.example.com_CUSTOM_SSL_CERT_DATA", "not a certificate")
        monkeypatch.setenv("b.example.com_CUSTOM_SSL_KEY_DATA", "not a key")

    exited = _run(CUSTOM_CERT, monkeypatch, _fake_job())

    assert isinstance(exited, SystemExit)
    assert exited.code == DEFAULT[default] | SERVICES[services]
