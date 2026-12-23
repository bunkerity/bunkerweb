"""What a services export writes, its import must read back: multi-line ``file`` values and service names holding ``_``."""

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_service_easy_mode import MODULE  # noqa: E402

PEM = "-----BEGIN CERTIFICATE-----\nMIIBszCCAVmgAwIBAgIUQ0Fk\nxv+9Zg==\n-----END CERTIFICATE-----\n"


def _export(services):
    """The lines `services_service_export` writes, service by service."""
    lines = []
    for service, settings in services.items():
        lines.append(f"# Configuration for {service}\n")
        lines.extend(MODULE.env_setting_line(f"{service}_{key}", value) + "\n" for key, value in settings.items())
        lines.append("\n")
    return "".join(lines)


@pytest.mark.parametrize("pem", [PEM, PEM.rstrip("\n"), PEM.replace("\n", "\r\n")], ids=["lf", "no-final-newline", "crlf"])
def test_a_pem_and_an_underscored_service_survive_the_round_trip(pem):
    services = {
        name: {"SERVER_NAME": f"{name} www.{name}", "CUSTOM_SSL_CERT_DATA": pem, "USE_GZIP": "yes", "CUSTOM_SSL_KEY_DATA": pem}
        for name in ("my_app.example.com", "my", "app.example.com")
    }

    imported, errors = MODULE.parse_services_export(_export(services), {"CUSTOM_SSL_CERT_DATA", "CUSTOM_SSL_KEY_DATA"})

    assert errors == []
    assert list(imported) == list(services)
    for name, settings in imported.items():
        assert settings["SERVER_NAME"] == f"{name} www.{name}"
        assert settings["USE_GZIP"] == "yes"
        for key in ("CUSTOM_SSL_CERT_DATA", "CUSTOM_SSL_KEY_DATA"):
            assert settings[key].rstrip("\n") == PEM.rstrip("\n")


def test_a_hand_written_file_without_a_server_name_line_is_still_split_at_the_first_underscore():
    imported, errors = MODULE.parse_services_export("app.example.com_USE_GZIP=yes\nstray line\n", {"CUSTOM_SSL_CERT_DATA"})

    assert imported == {"app.example.com": {"USE_GZIP": "yes"}}
    assert len(errors) == 1


@pytest.mark.parametrize("selected", [["my"], ["my_app.example.com"], ["my", "my_app.example.com"]], ids=["prefix", "longer", "both"])
def test_the_export_holds_the_selected_services_only(monkeypatch, selected):
    """``my_app.example.com_USE_GZIP`` starts with ``my_``: it belongs to the longer name."""
    names = ["my", "my_app.example.com"]
    config = {"SERVER_NAME": " ".join(names)} | {f"{name}_{key}": value for name in names for key, value in (("SERVER_NAME", name), ("USE_GZIP", "yes"))}
    monkeypatch.setattr(MODULE, "BW_CONFIG", Mock(get_config=Mock(return_value=config)))
    monkeypatch.setattr(MODULE, "mask_secrets", lambda settings, **_: settings)

    with Flask(__name__).test_request_context(f"/services/export?services={','.join(selected)}"):
        response = MODULE.services_service_export.__wrapped__()
        response.direct_passthrough = False
        imported, errors = MODULE.parse_services_export(response.get_data(as_text=True))

    assert errors == []
    assert imported == {name: {"SERVER_NAME": name, "USE_GZIP": "yes"} for name in selected}
