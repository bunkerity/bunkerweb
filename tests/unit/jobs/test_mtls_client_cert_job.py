"""What the mTLS ``client-cert`` job publishes, keeps and purges, and the exit code it tells the worker.

The job cache reaches the instances only on exit 1 or 3, and ``plugin.json`` must ask for a re-render because the
templates read the cache. All PKI is generated in memory.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from _mtls_job_helpers import make_job, run_client_cert

SERVICE = "app.example"
NOW = datetime.now(timezone.utc)
PLUGIN = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "mtls"


def make_ca(common_name):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(NOW - timedelta(days=1))
        .not_valid_after(NOW + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    return cert, key


def pem(*certs):
    return b"".join(cert.public_bytes(serialization.Encoding.PEM) for cert in certs)


def make_crl(cert, key):
    builder = x509.CertificateRevocationListBuilder().issuer_name(cert.subject).last_update(NOW - timedelta(days=1)).next_update(NOW + timedelta(days=30))
    return builder.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)


CA = make_ca("job-root")
OTHER = make_ca("job-other-root")
CA_PEM = pem(CA[0])
CRL = make_crl(*CA)


@pytest.fixture
def job(tmp_path):
    return make_job(tmp_path)


def env(ca=CA_PEM, crl=None, **extra):
    values = {"USE_MTLS": "yes", "MTLS_CA_CERTIFICATE_DATA": ca.decode(), **extra}
    if crl is not None:
        values["MTLS_CRL_DATA"] = crl.decode()
    return values


def published(job, service=SERVICE):
    directory = job.job_path / service
    return {path.name: path.read_bytes() for path in directory.iterdir()} if directory.is_dir() else {}


def rows(job):
    return {(service, name): data for (service, name), data in job.db.rows.items()}


def test_a_new_pair_is_published_and_an_unchanged_one_is_not(job, monkeypatch):
    assert run_client_cert(monkeypatch, job, env(crl=CRL)) == 1
    assert published(job) == {"ca.pem": CA_PEM, "crl.pem": CRL}
    assert rows(job) == {(SERVICE, "ca.pem"): CA_PEM, (SERVICE, "crl.pem"): CRL}
    assert run_client_cert(monkeypatch, job, env(crl=CRL)) == 0


def test_base64_data_and_a_file_path_work_too(job, monkeypatch, tmp_path):
    import base64

    assert run_client_cert(monkeypatch, job, env(ca=base64.b64encode(CA_PEM))) == 1
    assert published(job) == {"ca.pem": CA_PEM}
    bundle = tmp_path / "ca-bundle.pem"
    bundle.write_bytes(pem(OTHER[0]))
    assert run_client_cert(monkeypatch, job, {"USE_MTLS": "yes", "MTLS_CA_CERTIFICATE": str(bundle)}) == 1
    assert published(job) == {"ca.pem": pem(OTHER[0])}


def test_the_priority_picks_the_data_over_the_path(job, monkeypatch, tmp_path):
    bundle = tmp_path / "ca-bundle.pem"
    bundle.write_bytes(pem(OTHER[0]))
    assert run_client_cert(monkeypatch, job, env(MTLS_CA_CERTIFICATE=str(bundle), MTLS_CA_CERTIFICATE_PRIORITY="data")) == 1
    assert published(job) == {"ca.pem": CA_PEM}


BROKEN_SECOND = CA_PEM + b"-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"


@pytest.mark.parametrize(
    "bad",
    [
        {"MTLS_CA_CERTIFICATE_DATA": "not a certificate"},
        {"MTLS_CA_CERTIFICATE_DATA": BROKEN_SECOND.decode()},
        {"MTLS_CA_CERTIFICATE_DATA": "", "MTLS_CA_CERTIFICATE": "/nonexistent/ca.pem"},
        {"MTLS_CRL_DATA": "-----BEGIN X509 CRL-----\nAAAA\n-----END X509 CRL-----\n"},
        {"MTLS_CRL": "/nonexistent/crl.pem"},
        # the same issuer name, signed by a key that is not in the bundle
        {"MTLS_CRL_DATA": make_crl(make_ca("job-root")[0], make_ca("job-root")[1]).decode()},
    ],
    ids=["ca garbage", "ca broken second block", "ca path gone", "crl garbage", "crl path gone", "crl bad signature"],
)
def test_an_invalid_replacement_keeps_the_last_good_material(job, monkeypatch, bad):
    assert run_client_cert(monkeypatch, job, env(crl=CRL)) == 1
    assert run_client_cert(monkeypatch, job, env(crl=CRL) | bad) == 2
    assert published(job) == {"ca.pem": CA_PEM, "crl.pem": CRL}


@pytest.mark.parametrize("bad", [{"MTLS_CA_CERTIFICATE_DATA": "garbage"}, {"MTLS_CRL_DATA": "garbage"}], ids=["ca", "crl"])
def test_nothing_is_published_when_the_first_material_is_invalid(job, monkeypatch, bad):
    assert run_client_cert(monkeypatch, job, env() | bad) == 2
    assert published(job) == {} and rows(job) == {}


def test_a_removed_crl_setting_removes_the_published_crl(job, monkeypatch):
    run_client_cert(monkeypatch, job, env(crl=CRL))
    assert run_client_cert(monkeypatch, job, env()) == 1
    assert published(job) == {"ca.pem": CA_PEM}
    assert rows(job) == {(SERVICE, "ca.pem"): CA_PEM}


def test_disabling_mtls_purges_the_pair(job, monkeypatch):
    run_client_cert(monkeypatch, job, env(crl=CRL))
    assert run_client_cert(monkeypatch, job, {"USE_MTLS": "no"}) == 1
    assert published(job) == {} and rows(job) == {}
    assert run_client_cert(monkeypatch, job, {"USE_MTLS": "no"}) == 0


def test_removing_the_ca_setting_purges_and_reports_the_missing_bundle(job, monkeypatch):
    run_client_cert(monkeypatch, job, env())
    # changed material and a failed run: the worker publishes on 3, never on 2
    assert run_client_cert(monkeypatch, job, {"USE_MTLS": "yes"}) == 3
    assert published(job) == {} and rows(job) == {}


def test_optional_no_ca_without_a_bundle_is_not_a_failure(job, monkeypatch):
    assert run_client_cert(monkeypatch, job, {"USE_MTLS": "yes", "MTLS_VERIFY_CLIENT": "optional_no_ca"}) == 0


def test_a_removed_service_is_purged_and_an_empty_server_list_purges_nothing(job, monkeypatch):
    run_client_cert(monkeypatch, job, env())
    assert run_client_cert(monkeypatch, job, {"SERVER_NAME": "", "USE_MTLS": "no"}) == 0
    assert published(job) == {"ca.pem": CA_PEM}
    assert run_client_cert(monkeypatch, job, {"SERVER_NAME": "new.example", "USE_MTLS": "no"}) == 1
    assert published(job) == {} and rows(job) == {}


def test_one_failing_service_does_not_hold_back_another(job, monkeypatch):
    values = {
        "MULTISITE": "yes",
        "SERVER_NAME": "good.example bad.example default-server",
        "USE_MTLS": "yes",
        "good.example_USE_MTLS": "yes",
        "good.example_MTLS_CA_CERTIFICATE_DATA": CA_PEM.decode(),
        "bad.example_USE_MTLS": "yes",
        "bad.example_MTLS_CA_CERTIFICATE_DATA": "garbage",
    }
    assert run_client_cert(monkeypatch, job, values) == 3
    assert published(job, "good.example") == {"ca.pem": CA_PEM}
    assert published(job, "bad.example") == {}
    # the default server never renders mTLS directives: nothing to fetch, nothing to report
    assert published(job, "default-server") == {}


def test_a_refused_database_write_fails_and_keeps_the_previous_pair(job, monkeypatch):
    run_client_cert(monkeypatch, job, env())
    job.db.error = "An error occurred while saving job caches"
    assert run_client_cert(monkeypatch, job, env(ca=pem(OTHER[0]))) == 2
    assert published(job)["ca.pem"] == CA_PEM


def test_a_failed_cache_restore_replaces_nothing(job, monkeypatch):
    job.restore_ok = False
    assert run_client_cert(monkeypatch, job, env()) == 2
    assert published(job) == {} and rows(job) == {}


def test_the_job_is_declared_so_its_output_reaches_the_templates():
    (declared,) = json.loads((PLUGIN / "plugin.json").read_text())["jobs"]
    assert declared == {"name": "client-cert", "file": "client-cert.py", "every": "hour", "reload": True, "async": False, "regenerate": True}


def test_the_placeholder_ca_is_a_ca_and_ships_without_a_key():
    data = (PLUGIN / "misc" / "placeholder-ca.pem").read_bytes()
    assert b"PRIVATE KEY" not in data
    (certificate,) = x509.load_pem_x509_certificates(data)
    assert certificate.not_valid_after_utc > NOW + timedelta(days=3650)


def test_a_bundle_holding_a_private_key_is_never_stored(job, monkeypatch):
    """The bundle is cached, shipped to every instance and readable in the cache view: a CA key must not travel with it."""
    key = CA[1].private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    assert run_client_cert(monkeypatch, job, env(ca=CA_PEM + key)) == 2
    assert published(job) == {} and rows(job) == {}
    assert run_client_cert(monkeypatch, job, env(crl=CRL + key)) == 2
    assert published(job) == {} and rows(job) == {}
