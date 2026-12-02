"""dev 9579304a4: custom and self-signed certificates keep their previous key pair when a write fails, and one service's outcome never hides another's.

Two defects, both in the jobs that cache a certificate and its key for each service:

* the certificate and the key are cached by two calls. When the second one fails the first is already stored, so the cache holds the NEW certificate with the OLD key: the next
  cache round delivers a pair that does not match. The pair has to go back to what it was.
* the exit status was assigned per service, so the last service decided it: a service that changed followed by one that failed exited 2 (nothing published, the new certificate
  stranded), and a failure followed by a change exited 1 (the failure hidden). The bits add up instead: 1 = something changed, 2 = something failed, 3 = both.

Both scripts run whole, against an in-memory cache. `self-signed.py` runs a real `openssl` into a scratch directory.
"""

import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import certificate_utils

ROOT = Path(__file__).resolve().parents[3]
CUSTOM_CERT = ROOT / "src" / "common" / "core" / "customcert" / "jobs" / "custom-cert.py"
SELF_SIGNED = ROOT / "src" / "common" / "core" / "selfsigned" / "jobs" / "self-signed.py"
SERVICES = ("a.example.com", "b.example.com")


class FakeJob:
    """An in-memory cache keyed by (service, name). `refuse` names the (service, name) writes the database refuses, the first time unless `keep_refusing`."""

    def __init__(self, store, refuse=(), keep_refusing=False, root=None):
        self.store = store
        self.root = root
        self.refuse = set(refuse)
        self.keep_refusing = keep_refusing
        self.writes = []
        self.refuse_deletion = set()
        self.job_path = Path("/nonexistent")
        self.job_name = "fake"
        self.db = Mock()
        self.db.import_certificate.return_value = ("", None)
        self.db.sync_managed_attachments.return_value = ""

    def cache_hash(self, name, *, service_id="", **_):
        return None

    def get_cache(self, name, *, service_id="", **_):
        return self.store.get((service_id, name))

    def cache_file(self, name, content, *, service_id="", **_):
        content = content if isinstance(content, bytes) else Path(content).read_bytes()
        self.writes.append((service_id, name))
        if self.root is not None:  # the real job writes the file first, then the row
            (self.root / service_id).mkdir(parents=True, exist_ok=True)
            (self.root / service_id / name).write_bytes(content)
        if (service_id, name) in self.refuse:
            if not self.keep_refusing:
                self.refuse.discard((service_id, name))
            return False, "database refused"
        self.store[(service_id, name)] = content
        return True, "success"

    def cache_files(self, files, *, service_id="", **_):
        """The pair goes in whole or not at all, as `Job.cache_files` does: a refused name refuses the set and leaves the previous files where they were."""
        refused = [name for name in files if (service_id, name) in self.refuse]
        for name in files:
            self.writes.append((service_id, name))
        if refused:
            for name in refused:
                if not self.keep_refusing:
                    self.refuse.discard((service_id, name))
            return False, "database refused"
        for name, content in files.items():
            self.store[(service_id, name)] = content
            if self.root is not None:
                (self.root / service_id).mkdir(parents=True, exist_ok=True)
                (self.root / service_id / name).write_bytes(content)
        return True, "success"

    def del_cache(self, name, *, service_id="", **_):
        self.store.pop((service_id, name), None)
        if self.root is not None:
            (self.root / service_id / name).unlink(missing_ok=True)
        return True, "success"

    def del_caches(self, names, *, service_id="", **_):
        """A withdrawn set goes whole or not at all: the database refusing the service keeps every file where it was."""
        if service_id in self.refuse_deletion:
            return False, "database refused", []
        removed = [name for name in names if (service_id, name) in self.store]  # decided by the withdrawal itself, as the real one does
        for name in names:
            self.del_cache(name, service_id=service_id)
        return True, "", removed


def _run(script, monkeypatch, job):
    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *args: job))
    monkeypatch.setitem(sys.modules, "logger", SimpleNamespace(getLogger=lambda *args: Mock()))
    monkeypatch.setattr(sys, "path", list(sys.path))
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(script))
    return exited.value.code


def _environment(monkeypatch, **extra):
    for name in ("DEFAULT_SERVER_SSL_CERT", "DEFAULT_SERVER_SSL_KEY", "DEFAULT_SERVER_SSL_CERT_DATA", "DEFAULT_SERVER_SSL_KEY_DATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MULTISITE", "yes")
    monkeypatch.setenv("SERVER_NAME", " ".join(SERVICES))
    for name, value in extra.items():
        monkeypatch.setenv(name, value)


# --- custom-cert.py ---------------------------------------------------------------------------------------------------------------------


def _custom_environment(monkeypatch, pairs):
    """`pairs` maps a service to the (certificate, key) it is configured with, or None to leave it with a refused setting."""
    _environment(monkeypatch)
    for service, pair in pairs.items():
        monkeypatch.setenv(f"{service}_USE_CUSTOM_SSL", "yes")
        monkeypatch.setenv(f"{service}_CUSTOM_SSL_CERT_PRIORITY", "data")
        cert, key = pair if pair else (b"invalid", b"invalid")
        monkeypatch.setenv(f"{service}_CUSTOM_SSL_CERT_DATA", cert.decode() if isinstance(cert, bytes) else cert)
        monkeypatch.setenv(f"{service}_CUSTOM_SSL_KEY_DATA", key.decode() if isinstance(key, bytes) else key)


def _pair(name):
    return certificate_utils.generate_self_signed(name, [])


@pytest.mark.parametrize(
    ("refused", "expected"),
    [
        ((), 1),
        ((("b.example.com", "cert.pem"),), 3),  # a changed, b refused: a must still be delivered
        ((("a.example.com", "cert.pem"),), 3),  # a refused, b changed: the failure must stay on the run
    ],
    ids=["both-change", "second-refused", "first-refused"],
)
def test_custom_cert_status_adds_up_across_services(monkeypatch, refused, expected):
    pairs = {service: _pair(service) for service in SERVICES}
    _custom_environment(monkeypatch, pairs)
    job = FakeJob({}, refuse=refused, keep_refusing=True)

    assert _run(CUSTOM_CERT, monkeypatch, job) == expected


def test_custom_cert_a_setting_refused_after_a_change_keeps_the_change_bit(monkeypatch):
    pairs = {"a.example.com": _pair("a.example.com"), "b.example.com": None}
    _custom_environment(monkeypatch, pairs)

    assert _run(CUSTOM_CERT, monkeypatch, FakeJob({})) == 3


@pytest.mark.parametrize("had_previous", [True, False], ids=["replacement", "first-issue"])
def test_custom_cert_a_refused_key_puts_the_previous_pair_back(monkeypatch, had_previous):
    old_cert, old_key = _pair("a.example.com")
    new_cert, new_key = _pair("a.example.com")
    store = {("a.example.com", "cert.pem"): old_cert, ("a.example.com", "key.pem"): old_key} if had_previous else {}
    monkeypatch.setenv("SERVER_NAME", "a.example.com")
    _custom_environment(monkeypatch, {"a.example.com": (new_cert, new_key)})
    monkeypatch.setenv("SERVER_NAME", "a.example.com")
    job = FakeJob(store, refuse=[("a.example.com", "key.pem")])

    code = _run(CUSTOM_CERT, monkeypatch, job)

    assert code == 2
    assert store == ({("a.example.com", "cert.pem"): old_cert, ("a.example.com", "key.pem"): old_key} if had_previous else {})


def test_custom_cert_a_retry_after_a_refused_write_delivers(monkeypatch):
    new_cert, new_key = _pair("a.example.com")
    store = {}
    _custom_environment(monkeypatch, {"a.example.com": (new_cert, new_key)})
    monkeypatch.setenv("SERVER_NAME", "a.example.com")
    job = FakeJob(store, refuse=[("a.example.com", "key.pem")])

    assert _run(CUSTOM_CERT, monkeypatch, job) == 2
    assert _run(CUSTOM_CERT, monkeypatch, job) == 1
    assert store == {("a.example.com", "cert.pem"): new_cert, ("a.example.com", "key.pem"): new_key}


# --- self-signed.py ---------------------------------------------------------------------------------------------------------------------


def _self_signed(monkeypatch, tmp_path, job, **extra):
    """Run `self-signed.py` with its two `/var` directories moved under `tmp_path`."""
    source = SELF_SIGNED.read_text(encoding="utf-8")
    for old, new in (
        ('Path(sep, "var", "tmp", "bunkerweb")', f"Path({str(tmp_path / 'tmp')!r})"),
        ('Path(sep, "var", "cache", "bunkerweb", "selfsigned")', f"Path({str(tmp_path / 'cache')!r})"),
    ):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    script = tmp_path / "self-signed.py"
    script.write_text(source, encoding="utf-8")
    _environment(monkeypatch, **extra)
    for service in SERVICES:
        monkeypatch.setenv(f"{service}_GENERATE_SELF_SIGNED_SSL", "yes")
    return _run(script, monkeypatch, job)


BROKEN = {"b.example.com_SELF_SIGNED_SSL_ALGORITHM": "ec-no-such-curve"}  # openssl refuses the curve


@pytest.mark.parametrize("broken", ["b.example.com", "a.example.com"], ids=["second-fails", "first-fails"])
def test_self_signed_status_adds_up_across_services(monkeypatch, tmp_path, broken):
    job = FakeJob({}, root=tmp_path / "cache")

    code = _self_signed(monkeypatch, tmp_path, job, **{f"{broken}_SELF_SIGNED_SSL_ALGORITHM": "ec-no-such-curve"})

    assert code == 3
    other = "a.example.com" if broken == "b.example.com" else "b.example.com"
    assert {(other, "cert.pem"), (other, "key.pem")} <= set(job.store)


def _seed(tmp_path, job, service, cert=b"old certificate", key=b"old key"):
    (tmp_path / "cache" / service).mkdir(parents=True)
    for name, content in (("cert.pem", cert), ("key.pem", key)):
        (tmp_path / "cache" / service / name).write_bytes(content)
        job.store[(service, name)] = content


def test_self_signed_a_failed_generation_keeps_the_previous_pair(monkeypatch, tmp_path):
    job = FakeJob({}, root=tmp_path / "cache")
    _seed(tmp_path, job, "b.example.com")
    old = dict(job.store)

    _self_signed(monkeypatch, tmp_path, job, **BROKEN)

    assert {k: v for k, v in job.store.items() if k[0] == "b.example.com"} == old


def test_self_signed_a_refused_key_puts_the_previous_pair_back(monkeypatch, tmp_path):
    job = FakeJob({}, refuse=[("b.example.com", "key.pem")], root=tmp_path / "cache")
    _seed(tmp_path, job, "b.example.com")
    old = {k: v for k, v in job.store.items()}

    code = _self_signed(monkeypatch, tmp_path, job)

    assert code == 3  # a was generated, b was not
    assert {k: v for k, v in job.store.items() if k[0] == "b.example.com"} == old
    assert {name: (tmp_path / "cache" / "b.example.com" / name).read_bytes() for name in ("cert.pem", "key.pem")} == {
        "cert.pem": b"old certificate",
        "key.pem": b"old key",
    }
    assert {("a.example.com", "cert.pem"), ("a.example.com", "key.pem")} <= set(job.store)


@pytest.mark.parametrize("script", [CUSTOM_CERT, SELF_SIGNED], ids=["custom-cert", "self-signed"])
def test_a_refused_withdrawal_of_a_service_that_left_the_provider_fails_the_run(monkeypatch, script):
    """A service whose setting was switched off still has its stored pair when the database refuses the deletion: success would hide it."""
    _environment(monkeypatch)
    job = FakeJob({("a.example.com", "cert.pem"): b"old", ("a.example.com", "key.pem"): b"old"})
    job.refuse_deletion = {"a.example.com"}

    assert _run(script, monkeypatch, job) == 2
    assert job.store == {("a.example.com", "cert.pem"): b"old", ("a.example.com", "key.pem"): b"old"}


@pytest.mark.parametrize("script", [CUSTOM_CERT, SELF_SIGNED], ids=["custom-cert", "self-signed"])
def test_a_withdrawal_of_a_service_that_left_the_provider_removes_the_pair_and_publishes_it(monkeypatch, script):
    """Something was stored and is now gone: the instances still hold the pair until the cache is pushed, so the run exits 1."""
    _environment(monkeypatch)
    job = FakeJob({("a.example.com", "cert.pem"): b"old", ("a.example.com", "key.pem"): b"old"})

    assert _run(script, monkeypatch, job) == 1
    assert job.store == {}


@pytest.mark.parametrize("script", [CUSTOM_CERT, SELF_SIGNED], ids=["custom-cert", "self-signed"])
def test_a_withdrawal_of_a_pair_that_was_already_absent_changes_nothing(monkeypatch, script):
    _environment(monkeypatch)

    assert _run(script, monkeypatch, FakeJob({})) == 0


@pytest.mark.parametrize("script", [CUSTOM_CERT, SELF_SIGNED], ids=["custom-cert", "self-signed"])
def test_a_removal_next_to_a_refusal_is_three(monkeypatch, script):
    _environment(monkeypatch)
    job = FakeJob({(service, name): b"old" for service in SERVICES for name in ("cert.pem", "key.pem")})
    job.refuse_deletion = {"b.example.com"}

    assert _run(script, monkeypatch, job) == 3
    assert {service for service, _ in job.store} == {"b.example.com"}


class _ConcurrentWriterJob(FakeJob):
    """Another run stores the pair of `service` in the instant between "nothing stored" and "withdraw it": the withdrawal finds it and says so."""

    def __init__(self, service):
        super().__init__({})
        self.service = service

    def del_caches(self, names, *, service_id="", **_):
        if service_id == self.service:
            for name in names:
                self.store[(service_id, name)] = b"written just now"
        return super().del_caches(names, service_id=service_id)


@pytest.mark.parametrize("script", [CUSTOM_CERT, SELF_SIGNED], ids=["custom-cert", "self-signed"])
def test_a_pair_that_appears_before_the_withdrawal_takes_its_lock_is_reported_as_a_change(monkeypatch, script):
    """The change bit comes from what the withdrawal itself removed: a separate "is it stored" call made earlier saw nothing, and the pair it then deleted was never published."""
    _environment(monkeypatch)
    job = _ConcurrentWriterJob("a.example.com")

    assert _run(script, monkeypatch, job) == 1
    assert job.store == {}


class _UnknownOutcomeJob(FakeJob):
    """The database answered the withdrawal of `service` with an error and its rows cannot be read afterwards: the files left the cache and nobody knows whether
    the rows went (F9-CACHE: the call fails and names the files that left)."""

    def __init__(self, store, service):
        super().__init__(store)
        self.service = service

    def del_caches(self, names, *, service_id="", **_):
        if service_id != self.service:
            return super().del_caches(names, service_id=service_id)
        left = [name for name in names if (service_id, name) in self.store]
        for name in left:
            self.del_cache(name, service_id=service_id)
        return False, "outcome unknown", left


@pytest.mark.parametrize("script", [CUSTOM_CERT, SELF_SIGNED], ids=["custom-cert", "self-signed"])
def test_a_withdrawal_that_took_files_out_and_could_not_say_how_it_ended_fails_and_publishes(monkeypatch, script):
    """Exit 2 would publish nothing and the retry would find an empty directory (exit 0): three fails the run and lets the push settle the cache against the rows."""
    _environment(monkeypatch)
    job = _UnknownOutcomeJob({("b.example.com", name): b"old" for name in ("cert.pem", "key.pem")}, "b.example.com")

    assert _run(script, monkeypatch, job) == 3


@pytest.mark.parametrize("script", [CUSTOM_CERT, SELF_SIGNED], ids=["custom-cert", "self-signed"])
def test_a_withdrawal_that_took_nothing_out_stays_a_plain_failure(monkeypatch, script):
    _environment(monkeypatch)
    job = _UnknownOutcomeJob({}, "b.example.com")

    assert _run(script, monkeypatch, job) == 2
