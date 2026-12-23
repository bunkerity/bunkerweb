"""CrowdSec settings added with the lua-cs-bouncer port (dev b64a09376): plugin.json, the rendered bouncer configuration and the client certificate.

The shipped plugin.json, template, settings table and job are loaded from disk, no copy.
"""

import base64
import importlib.util
import json
import os
import re
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "src" / "common" / "core" / "crowdsec"
SETTINGS = json.loads((PLUGIN / "plugin.json").read_text())["settings"]

NEW = {
    "CROWDSEC_API_TLS_AUTH": ("USE_TLS_AUTH", "false"),
    "CROWDSEC_STREAM_REQUEST_TIMEOUT": ("STREAM_REQUEST_TIMEOUT", "15000"),
    "CROWDSEC_SCENARIOS_CONTAINING": ("SCENARIOS_CONTAINING", ""),
    "CROWDSEC_SCENARIOS_NOT_CONTAINING": ("SCENARIOS_NOT_CONTAINING", ""),
    "CROWDSEC_APPSEC_DROP_UNREADABLE_BODY": ("APPSEC_DROP_UNREADABLE_BODY", "false"),
}


def load_conf_utils():
    # certificate_utils is imported by the job itself from the utils directory it puts on sys.path
    utils = str(ROOT / "src" / "common" / "utils")
    if utils not in sys.path:
        sys.path.append(utils)
    spec = importlib.util.spec_from_file_location("crowdsec_conf_utils_port", PLUGIN / "jobs" / "crowdsec_conf_utils.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


UTILS = load_conf_utils()


def render(env: dict, service: str = "", tls_files=None) -> dict:
    template = Environment(loader=FileSystemLoader(PLUGIN / "misc")).get_template("crowdsec.conf")
    text = template.render(**UTILS.render_variables(env.get, service, tls_files))
    return dict(line.split("=", 1) for line in text.splitlines() if line and not line.startswith("#"))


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


class TestPluginJson:
    @pytest.mark.parametrize(
        "name",
        [
            *NEW,
            "CROWDSEC_API_SSL_VERIFY",
            "CROWDSEC_API_TLS_CERT_PRIORITY",
            "CROWDSEC_API_TLS_CERT",
            "CROWDSEC_API_TLS_CERT_DATA",
            "CROWDSEC_API_TLS_KEY",
            "CROWDSEC_API_TLS_KEY_DATA",
        ],
    )
    def test_setting_is_multisite_and_its_default_matches_its_regex(self, name):
        setting = SETTINGS[name]
        assert setting["context"] == "multisite"
        assert re.fullmatch(setting["regex"], setting["default"])

    @pytest.mark.parametrize("name", NEW)
    def test_default_matches_the_job_table(self, name):
        assert UTILS.SETTINGS[name] == SETTINGS[name]["default"]

    def test_api_verification_default_matches_the_job_table_and_accepts_empty_yes_no(self):
        assert UTILS.SETTINGS["CROWDSEC_API_SSL_VERIFY"] == SETTINGS["CROWDSEC_API_SSL_VERIFY"]["default"] == ""
        regex = SETTINGS["CROWDSEC_API_SSL_VERIFY"]["regex"]
        assert [bool(re.fullmatch(regex, v)) for v in ("", "yes", "no", "true", "maybe")] == [True, True, True, False, False]

    def test_secure_defaults(self):
        assert SETTINGS["CROWDSEC_API_SSL_VERIFY"]["default"] == ""
        assert SETTINGS["CROWDSEC_API_TLS_AUTH"]["default"] == "no"
        assert SETTINGS["CROWDSEC_SCENARIOS_CONTAINING"]["default"] == SETTINGS["CROWDSEC_SCENARIOS_NOT_CONTAINING"]["default"] == ""
        assert SETTINGS["CROWDSEC_APPSEC_DROP_UNREADABLE_BODY"]["default"] == "no"

    def test_the_certificate_key_material_is_secret(self):
        assert SETTINGS["CROWDSEC_API_TLS_KEY_DATA"]["type"] in ("password", "file")

    @pytest.mark.parametrize("name", ["CROWDSEC_SCENARIOS_CONTAINING", "CROWDSEC_SCENARIOS_NOT_CONTAINING"])
    @pytest.mark.parametrize(
        "value,ok",
        [
            ("", True),
            ("ssh-bf", True),
            ("http-,wordpress", True),
            ("crowdsecurity/ssh-bf", True),
            ("a,", False),
            ("a b", False),
            ("a&b=c", False),
            ("a\nb", False),
        ],
    )
    def test_scenario_filters_cannot_carry_query_or_line_breaks(self, name, value, ok):
        assert bool(re.fullmatch(SETTINGS[name]["regex"], value)) is ok

    @pytest.mark.parametrize("value,ok", [("15s", True), ("500", True), ("1m", True), ("0", False), ("0s", False), ("fast", False)])
    def test_stream_timeout_is_positive(self, value, ok):
        assert bool(re.fullmatch(SETTINGS["CROWDSEC_STREAM_REQUEST_TIMEOUT"]["regex"], value)) is ok


class TestRendering:
    def test_defaults(self):
        rendered = render({})
        for key, expected in NEW.values():
            assert rendered[key] == expected
        assert rendered["TLS_CLIENT_CERT"] == "" and rendered["TLS_CLIENT_KEY"] == ""

    def test_values_and_service_override(self):
        env = {
            "CROWDSEC_STREAM_REQUEST_TIMEOUT": "30s",
            "a.example_CROWDSEC_STREAM_REQUEST_TIMEOUT": "2s",
            "CROWDSEC_API_SSL_VERIFY": "no",
            "CROWDSEC_SCENARIOS_NOT_CONTAINING": "ssh-bf",
        }
        assert render(env)["STREAM_REQUEST_TIMEOUT"] == "30000"
        assert render(env, "a.example")["STREAM_REQUEST_TIMEOUT"] == "2000"
        assert render(env)["API_SSL_VERIFY"] == "false" and render(env)["SCENARIOS_NOT_CONTAINING"] == "ssh-bf"

    def test_api_verification_is_not_rendered_unless_set(self):
        # Unset, the bouncer finds no API_SSL_VERIFY and the Local API follows SSL_VERIFY (CROWDSEC_APPSEC_SSL_VERIFY)
        assert "API_SSL_VERIFY" not in render({})
        assert render({"CROWDSEC_APPSEC_SSL_VERIFY": "yes"})["SSL_VERIFY"] == "true"
        assert render({})["SSL_VERIFY"] == "false"

    @pytest.mark.parametrize("value,expected", [("yes", "true"), ("no", "false")])
    @pytest.mark.parametrize("appsec", ["yes", "no"])
    def test_api_verification_overrides_the_appsec_one(self, value, expected, appsec):
        rendered = render({"CROWDSEC_API_SSL_VERIFY": value, "CROWDSEC_APPSEC_SSL_VERIFY": appsec})
        assert rendered["API_SSL_VERIFY"] == expected and rendered["SSL_VERIFY"] == ("true" if appsec == "yes" else "false")

    def test_a_line_break_in_a_filter_cannot_add_a_configuration_key(self):
        rendered = render({"CROWDSEC_SCENARIOS_CONTAINING": "x\nAPI_URL=http://evil"})
        assert rendered["SCENARIOS_CONTAINING"] == "" and rendered["API_URL"] == "http://crowdsec:8080"

    def test_certificate_paths_are_rendered_only_when_given(self):
        rendered = render({"CROWDSEC_API_TLS_AUTH": "yes"}, tls_files=("/c/client.crt", "/c/client.key"))
        assert (rendered["USE_TLS_AUTH"], rendered["TLS_CLIENT_CERT"], rendered["TLS_CLIENT_KEY"]) == ("true", "/c/client.crt", "/c/client.key")
        refused = render({"CROWDSEC_API_TLS_AUTH": "yes"})
        assert (refused["USE_TLS_AUTH"], refused["TLS_CLIENT_CERT"]) == ("true", "")


class TestClientCertificate:
    def test_disabled_is_not_an_error(self):
        assert UTILS.resolve_tls_client({"CROWDSEC_API_TLS_CERT_DATA": "x"}.get) == (None, "")

    def test_data_priority_accepts_plaintext_and_base64_pem(self):
        cert, key = pem_pair()
        env = {
            "CROWDSEC_API_TLS_AUTH": "yes",
            "CROWDSEC_API_TLS_CERT_PRIORITY": "data",
            "CROWDSEC_API_TLS_CERT_DATA": cert.decode(),
            "CROWDSEC_API_TLS_KEY_DATA": base64.b64encode(key).decode(),
        }
        material, error = UTILS.resolve_tls_client(env.get)
        assert error == "" and material["cert"].strip() == cert.strip() and material["key"].strip() == key.strip()

    def test_file_priority_reads_the_scheduler_files_and_service_prefix_wins(self, tmp_path):
        cert, key = pem_pair()
        (tmp_path / "c.pem").write_bytes(cert)
        (tmp_path / "k.pem").write_bytes(key)
        env = {
            "CROWDSEC_API_TLS_AUTH": "no",
            "a.example_CROWDSEC_API_TLS_AUTH": "yes",
            "a.example_CROWDSEC_API_TLS_CERT": str(tmp_path / "c.pem"),
            "a.example_CROWDSEC_API_TLS_KEY": str(tmp_path / "k.pem"),
        }
        assert UTILS.resolve_tls_client(env.get) == (None, "")
        material, error = UTILS.resolve_tls_client(env.get, "a.example")
        assert error == "" and material["cert"] == cert

    @pytest.mark.parametrize(
        "env,reason",
        [
            ({}, "must both be set"),
            ({"CROWDSEC_API_TLS_CERT": "/nonexistent/c.pem", "CROWDSEC_API_TLS_KEY": "/nonexistent/k.pem"}, "is not a valid file"),
            (
                {"CROWDSEC_API_TLS_CERT_PRIORITY": "data", "CROWDSEC_API_TLS_CERT_DATA": "not pem", "CROWDSEC_API_TLS_KEY_DATA": "not pem"},
                "Invalid client certificate",
            ),
        ],
    )
    def test_unusable_material_is_reported(self, env, reason):
        material, error = UTILS.resolve_tls_client({"CROWDSEC_API_TLS_AUTH": "yes", **env}.get)
        assert material is None and reason in error

    def test_a_key_that_does_not_belong_to_the_certificate_is_refused(self):
        cert, _ = pem_pair()
        _, other_key = pem_pair("other")
        env = {
            "CROWDSEC_API_TLS_AUTH": "yes",
            "CROWDSEC_API_TLS_CERT_PRIORITY": "data",
            "CROWDSEC_API_TLS_CERT_DATA": cert.decode(),
            "CROWDSEC_API_TLS_KEY_DATA": other_key.decode(),
        }
        material, error = UTILS.resolve_tls_client(env.get)
        assert material is None and error


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
class TestJobRun:
    """The job renders the certificate paths only for material it cached, and follows the exit-code protocol."""

    @staticmethod
    def run_job(monkeypatch, tmp_path, env, cached=None):
        cache = tmp_path / "cache"
        cache.mkdir(exist_ok=True)
        written, logged, hashes = {}, [], dict(cached or {})

        class FakeJob:
            job_path = cache

            def __init__(self, *args):
                pass

            def cache_hash(self, name, service_id=""):
                return hashes.get((service_id, name))

            def cache_file(self, name, blob, service_id="", checksum=None):
                written[(service_id, name)] = blob
                (cache / service_id).mkdir(exist_ok=True)
                (cache / service_id / name).write_bytes(blob)
                return True, ""

            def cache_files(self, files, *, service_id="", **_kwargs):
                for name, blob in files.items():
                    self.cache_file(name, blob, service_id=service_id)
                return True, ""

            def del_caches(self, names, *, service_id="", **_kwargs):
                removed = [name for name in names if (cache / service_id / name).is_file()]
                for name in removed:
                    (cache / service_id / name).unlink()
                return True, "", removed

        logger = types.SimpleNamespace(error=logged.append, warning=logged.append, info=lambda *a: None, debug=lambda *a: None)
        monkeypatch.setitem(sys.modules, "logger", types.SimpleNamespace(getLogger=lambda name: logger))
        monkeypatch.setitem(sys.modules, "jobs", types.SimpleNamespace(Job=FakeJob))
        monkeypatch.delitem(sys.modules, "crowdsec_conf_utils", raising=False)
        monkeypatch.syspath_prepend(str(PLUGIN / "jobs"))
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        source = (
            (PLUGIN / "jobs" / "crowdsec-conf.py")
            .read_text()
            .replace('Path(sep, "usr", "share", "bunkerweb", "core", "crowdsec")', repr(str(PLUGIN)).join(["Path(", ")"]))
        )
        with pytest.raises(SystemExit) as exit_info:
            exec(compile(source, "crowdsec-conf.py", "exec"), {"__name__": "__main__", "__file__": str(PLUGIN / "jobs" / "crowdsec-conf.py")})
        return exit_info.value.code, written, logged

    @staticmethod
    def conf(written, service=""):
        text = written[(service, "crowdsec.conf")].decode()
        return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))

    def test_a_cached_certificate_is_announced_to_the_bouncer_and_shipped(self, monkeypatch, tmp_path):
        cert, key = pem_pair()
        (tmp_path / "c.pem").write_bytes(cert)
        (tmp_path / "k.pem").write_bytes(key)
        env = {
            "USE_CROWDSEC": "yes",
            "CROWDSEC_API_TLS_AUTH": "yes",
            "CROWDSEC_API_TLS_CERT": str(tmp_path / "c.pem"),
            "CROWDSEC_API_TLS_KEY": str(tmp_path / "k.pem"),
        }
        code, written, _ = self.run_job(monkeypatch, tmp_path, env)
        conf = self.conf(written)
        assert code == 1 and written[("", "client.crt")] == cert and written[("", "client.key")] == key
        assert (conf["USE_TLS_AUTH"], conf["TLS_CLIENT_CERT"].endswith("/crowdsec/client.crt"), conf["TLS_CLIENT_KEY"].endswith("/crowdsec/client.key")) == (
            "true",
            True,
            True,
        )

    def test_unusable_material_renders_no_path_and_fails_the_run(self, monkeypatch, tmp_path):
        env = {"USE_CROWDSEC": "yes", "CROWDSEC_API_TLS_AUTH": "yes"}
        code, written, logged = self.run_job(monkeypatch, tmp_path, env)
        conf = self.conf(written)
        assert code == 2 and (conf["USE_TLS_AUTH"], conf["TLS_CLIENT_CERT"], conf["TLS_CLIENT_KEY"]) == ("true", "", "")
        assert ("", "client.key") not in written and any("unusable" in message for message in logged)

    def test_a_service_that_stopped_using_the_certificate_loses_the_key(self, monkeypatch, tmp_path):
        (tmp_path / "cache").mkdir()
        (tmp_path / "cache" / "client.key").write_bytes(b"old key")
        code, written, _ = self.run_job(monkeypatch, tmp_path, {"USE_CROWDSEC": "yes"})
        assert code == 1 and not (tmp_path / "cache" / "client.key").exists()

    def test_an_unchanged_certificate_alone_does_not_force_a_reload(self, monkeypatch, tmp_path):
        from common_utils import bytes_hash  # type: ignore

        cert, key = pem_pair()
        env = {"USE_CROWDSEC": "yes", "CROWDSEC_API_TLS_AUTH": "yes", "CROWDSEC_API_TLS_CERT_PRIORITY": "data"}
        env.update({"CROWDSEC_API_TLS_CERT_DATA": cert.decode(), "CROWDSEC_API_TLS_KEY_DATA": key.decode()})
        _, first, _ = self.run_job(monkeypatch, tmp_path, env)
        hashes = {name: bytes_hash(blob) for name, blob in first.items()}
        code, written, _ = self.run_job(monkeypatch, tmp_path, env, cached=hashes)
        assert code == 0 and ("", "client.crt") not in written

    def test_a_rotated_certificate_reloads_even_when_crowdsec_conf_is_unchanged(self, monkeypatch, tmp_path):
        from common_utils import bytes_hash  # type: ignore

        cert, key = pem_pair()
        env = {"USE_CROWDSEC": "yes", "CROWDSEC_API_TLS_AUTH": "yes", "CROWDSEC_API_TLS_CERT_PRIORITY": "data"}
        env.update({"CROWDSEC_API_TLS_CERT_DATA": cert.decode(), "CROWDSEC_API_TLS_KEY_DATA": key.decode()})
        _, first, _ = self.run_job(monkeypatch, tmp_path, env)
        hashes = {name: bytes_hash(blob) for name, blob in first.items()}
        hashes[("", "client.crt")] = "stale"
        code, written, _ = self.run_job(monkeypatch, tmp_path, env, cached=hashes)
        assert code == 1 and ("", "client.crt") in written
