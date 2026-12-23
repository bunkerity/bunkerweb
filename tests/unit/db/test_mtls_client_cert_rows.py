"""The ``mtls/client-cert`` job against a real database: publish, keep when unchanged, withdraw."""

import importlib.util
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

import jobs
from fixtures.seed import add_service, seed_minimal, session
from model import Jobs, Jobs_cache, Plugins  # type: ignore

SCRIPT = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "mtls" / "jobs" / "client-cert.py"


def ca_pem():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "rows-root")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM)


def run(monkeypatch, job, env):
    for key in list(os.environ):
        if key in ("SERVER_NAME", "MULTISITE") or "MTLS" in key:
            monkeypatch.delenv(key)
    for key, value in {"SERVER_NAME": "app.example.com", "MULTISITE": "yes", **env}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *_args, **_kwargs: job))
    spec = importlib.util.spec_from_file_location("bw_client_cert_rows", SCRIPT)
    try:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    except SystemExit as stopped:
        return stopped.code


def test_the_pair_is_stored_under_the_service_and_withdrawn(db, tmp_path, monkeypatch):
    seed_minimal(db)
    add_service(db, "app.example.com")
    with session(db) as s:
        s.add(Plugins(id="mtls", name="Mutual TLS", description="mTLS", version="1.0"))
        s.flush()
        s.add(Jobs(name="client-cert", plugin_id="mtls", file_name="client-cert.py", every="hour"))

    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path)
    job = jobs.Job.__new__(jobs.Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    job.job_path, job.job_name, job.logger, job.db, job.restore_ok = tmp_path / "mtls", "client-cert", Mock(), db, True
    job.job_path.mkdir()

    def rows():
        with session(db) as s:
            return {(row.service_id, row.file_name) for row in s.query(Jobs_cache).filter_by(job_name="client-cert")}

    env = {"app.example.com_USE_MTLS": "yes", "app.example.com_MTLS_CA_CERTIFICATE_DATA": ca_pem().decode()}
    assert run(monkeypatch, job, env) == 1
    assert rows() == {("app.example.com", "ca.pem")}
    assert run(monkeypatch, job, env) == 0
    assert run(monkeypatch, job, {"app.example.com_USE_MTLS": "no"}) == 1
    assert rows() == set() and not (job.job_path / "app.example.com").exists()
