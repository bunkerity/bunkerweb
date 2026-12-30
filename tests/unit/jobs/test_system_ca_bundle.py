"""use_system_ca_bundle() points requests at the system CA store, so job downloads work behind a
TLS inspecting proxy whose CA was added there (issue #4337)."""

import requests
import pytest

from common_utils import use_system_ca_bundle


@pytest.fixture
def clean_ca_env(monkeypatch):
    for name in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "SSL_CERT_FILE"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_sets_requests_bundle_from_system_store(clean_ca_env, tmp_path):
    bundle = tmp_path / "system.pem"
    bundle.write_text("-----BEGIN CERTIFICATE-----\n", encoding="utf-8")
    clean_ca_env.setenv("SSL_CERT_FILE", str(bundle))

    assert use_system_ca_bundle() == str(bundle)
    assert requests.utils.os.environ["REQUESTS_CA_BUNDLE"] == str(bundle)


@pytest.mark.parametrize("variable", ["REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"])
def test_keeps_an_explicit_bundle(clean_ca_env, tmp_path, variable):
    bundle = tmp_path / "system.pem"
    bundle.write_text("-----BEGIN CERTIFICATE-----\n", encoding="utf-8")
    clean_ca_env.setenv("SSL_CERT_FILE", str(bundle))
    clean_ca_env.setenv(variable, "/custom/ca.pem")

    assert use_system_ca_bundle() is None
    assert requests.utils.os.environ[variable] == "/custom/ca.pem"
    if variable == "CURL_CA_BUNDLE":
        assert "REQUESTS_CA_BUNDLE" not in requests.utils.os.environ


def test_no_system_bundle_leaves_certifi_in_place(clean_ca_env, monkeypatch):
    monkeypatch.setattr("common_utils.get_default_verify_paths", lambda: type("Paths", (), {"cafile": None})())

    assert use_system_ca_bundle() is None
    assert "REQUESTS_CA_BUNDLE" not in requests.utils.os.environ


def test_download_verifies_against_the_system_store(url_server, clean_ca_env):
    # url_server's certificate plays the TLS inspecting proxy's CA, added to the system store only
    url_server.routes["/list.txt"] = (200, b"1.2.3.4\n", {})
    clean_ca_env.delenv("REQUESTS_CA_BUNDLE", raising=False)
    clean_ca_env.setenv("SSL_CERT_FILE", str(url_server.cert_path))

    with pytest.raises(requests.exceptions.SSLError):
        requests.get(url_server.https("/list.txt"), stream=True, timeout=10)

    use_system_ca_bundle()
    response = requests.get(url_server.https("/list.txt"), stream=True, timeout=10)
    assert response.status_code == 200
    assert response.content == b"1.2.3.4\n"
