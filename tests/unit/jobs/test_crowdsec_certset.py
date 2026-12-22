"""The CrowdSec client certificate and its key reach the cache as one set (wave 31, L-CROWDSEC-CERTSET).

The real `crowdsec-conf.py` runs over a fake `Job` that keeps what is cached and records every publication as one event. A worker round that copies
the cache between two events sees the state after the first one: for a rotation that must never be a new certificate next to the old key.
"""

import os
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "src" / "common" / "core" / "crowdsec"
UTILS_DIR = str(ROOT / "src" / "common" / "utils")
if UTILS_DIR not in sys.path:
    sys.path.append(UTILS_DIR)

from common_utils import bytes_hash  # type: ignore  # noqa: E402

CERT, KEY = "client.crt", "client.key"


def pem_pair(cn="bouncer"):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(timezone.utc)
    cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
    cert = cert.not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30)).sign(key, hashes.SHA256())
    return (
        cert.public_bytes(serialization.Encoding.PEM),
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
    )


class Cache:
    """What the database and the cache tree hold, and what each publication looked like once it was done."""

    def __init__(self, tmp_path, files=None):
        self.dir = tmp_path / "cache"
        self.dir.mkdir()
        self.files = dict(files or {})  # (service_id, name) -> bytes
        self.events = []  # (names published together, snapshot of the tree right after)
        self.fail_on: Optional[str] = None  # a name whose publication fails (a kill between two writes)
        for (service, name), blob in self.files.items():
            (self.dir / service).mkdir(exist_ok=True)
            (self.dir / service / name).write_bytes(blob)

    def put(self, service, items):
        for name, blob in items.items():
            self.files[(service, name)] = blob
            (self.dir / service).mkdir(exist_ok=True)
            (self.dir / service / name).write_bytes(blob)
        self.events.append((tuple(items), dict(self.files)))

    def make_job(self):
        cache = self

        class FakeJob:
            job_path = cache.dir

            def __init__(self, *args):
                pass

            def cache_hash(self, name, service_id=""):
                blob = cache.files.get((service_id, name))
                return bytes_hash(blob) if blob is not None else None

            def cache_file(self, name, blob, service_id="", checksum=None):
                if name == cache.fail_on:
                    return False, "killed"
                cache.put(service_id, {name: blob})
                return True, ""

            def cache_files(self, files, *, service_id="", **_kwargs):
                # One unit, like `Job.cache_files`: when any member cannot be written none of them is
                if cache.fail_on in files:
                    return False, "killed"
                cache.put(service_id, files)
                return True, ""

            def del_cache(self, name, service_id=""):
                cache.files.pop((service_id, name), None)
                (cache.dir / service_id / name).unlink()
                return True, ""

        return FakeJob


def run_job(monkeypatch, cache, env):
    logged = []
    logger = types.SimpleNamespace(error=logged.append, warning=logged.append, info=lambda *a: None, debug=lambda *a: None)
    monkeypatch.setitem(sys.modules, "logger", types.SimpleNamespace(getLogger=lambda name: logger))
    monkeypatch.setitem(sys.modules, "jobs", types.SimpleNamespace(Job=cache.make_job()))
    monkeypatch.delitem(sys.modules, "crowdsec_conf_utils", raising=False)
    monkeypatch.syspath_prepend(str(PLUGIN / "jobs"))
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    source = (PLUGIN / "jobs" / "crowdsec-conf.py").read_text().replace('Path(sep, "usr", "share", "bunkerweb", "core", "crowdsec")', f"Path({str(PLUGIN)!r})")
    with pytest.raises(SystemExit) as exit_info:
        exec(compile(source, "crowdsec-conf.py", "exec"), {"__name__": "__main__", "__file__": str(PLUGIN / "jobs" / "crowdsec-conf.py")})
    return exit_info.value.code, logged


def env_for(cert, key):
    return {
        "USE_CROWDSEC": "yes",
        "CROWDSEC_API_TLS_AUTH": "yes",
        "CROWDSEC_API_TLS_CERT_PRIORITY": "data",
        "CROWDSEC_API_TLS_CERT_DATA": cert.decode(),
        "CROWDSEC_API_TLS_KEY_DATA": key.decode(),
    }


def conf_of(cache):
    text = cache.files[("", "crowdsec.conf")].decode()
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
class TestCertificateSet:
    def test_a_rotation_publishes_the_certificate_and_the_key_as_one_event(self, monkeypatch, tmp_path):
        old_cert, old_key = pem_pair("old")
        new_cert, new_key = pem_pair("new")
        cache = Cache(tmp_path, {("", CERT): old_cert, ("", KEY): old_key})
        code, _ = run_job(monkeypatch, cache, env_for(new_cert, new_key))
        tls_events = [names for names, _ in cache.events if CERT in names or KEY in names]
        assert tls_events == [(CERT, KEY)]
        assert code == 1 and (cache.files[("", CERT)], cache.files[("", KEY)]) == (new_cert, new_key)

    def test_no_observer_ever_sees_a_certificate_next_to_another_pairs_key(self, monkeypatch, tmp_path):
        old_cert, old_key = pem_pair("old")
        new_cert, new_key = pem_pair("new")
        cache = Cache(tmp_path, {("", CERT): old_cert, ("", KEY): old_key})
        run_job(monkeypatch, cache, env_for(new_cert, new_key))
        pairs = {(old_cert, old_key), (new_cert, new_key)}
        for names, snapshot in cache.events:
            assert (snapshot[("", CERT)], snapshot[("", KEY)]) in pairs, f"after publishing {names} the tree held a mismatched pair"

    def test_a_write_interrupted_after_the_first_file_leaves_the_previous_pair(self, monkeypatch, tmp_path):
        old_cert, old_key = pem_pair("old")
        new_cert, new_key = pem_pair("new")
        cache = Cache(tmp_path, {("", CERT): old_cert, ("", KEY): old_key})
        cache.fail_on = KEY
        code, logged = run_job(monkeypatch, cache, env_for(new_cert, new_key))
        assert (cache.files[("", CERT)], cache.files[("", KEY)]) == (old_cert, old_key)
        assert code == 2 and any("client.key" in message or "client.crt" in message for message in logged)

    def test_a_failed_set_renders_no_certificate_path(self, monkeypatch, tmp_path):
        cert, key = pem_pair()
        cache = Cache(tmp_path)
        cache.fail_on = KEY
        code, _ = run_job(monkeypatch, cache, env_for(cert, key))
        conf = conf_of(cache)
        assert code == 2 and (conf["USE_TLS_AUTH"], conf["TLS_CLIENT_CERT"], conf["TLS_CLIENT_KEY"]) == ("true", "", "")
        assert ("", CERT) not in cache.files and ("", KEY) not in cache.files

    def test_an_unchanged_pair_writes_nothing(self, monkeypatch, tmp_path):
        cert, key = pem_pair()
        cache = Cache(tmp_path)
        run_job(monkeypatch, cache, env_for(cert, key))
        cache.events.clear()
        code, _ = run_job(monkeypatch, cache, env_for(cert, key))
        assert code == 0 and cache.events == []

    def test_only_the_certificate_changed_still_publishes_both_as_one_set(self, monkeypatch, tmp_path):
        cert, key = pem_pair()
        cache = Cache(tmp_path)
        run_job(monkeypatch, cache, env_for(cert, key))
        cache.files[("", CERT)] = b"stale certificate"
        cache.events.clear()
        code, _ = run_job(monkeypatch, cache, env_for(cert, key))
        assert [names for names, _ in cache.events if CERT in names or KEY in names] == [(CERT, KEY)]
        assert code == 1 and cache.files[("", CERT)] == cert

    def test_the_successful_set_is_announced_to_the_bouncer(self, monkeypatch, tmp_path):
        cert, key = pem_pair()
        cache = Cache(tmp_path)
        code, _ = run_job(monkeypatch, cache, env_for(cert, key))
        conf = conf_of(cache)
        assert code == 1 and conf["TLS_CLIENT_CERT"].endswith("/crowdsec/client.crt") and conf["TLS_CLIENT_KEY"].endswith("/crowdsec/client.key")
