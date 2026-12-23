"""``POST /instances`` answers with what was stored when storing the credential or the pin failed.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_instance_create_reports_stored.py
"""

from json import loads
from unittest.mock import Mock

import pytest

from test_config_token_route import client  # noqa: E402,F401  (the import bootstraps the guard)

import app.routers.instances as instances_mod  # noqa: E402
from app.schemas import InstanceCreateRequest  # noqa: E402

REQUEST = {"hostname": "bw-1", "port": 5000, "https_port": 5443, "server_name": "bwapi", "listen_https": True}


def _create(monkeypatch, *, credential_error="", tls_error=""):
    db = Mock()
    db.add_instance.return_value = ""
    db.set_instance_credential.return_value = credential_error
    db.update_instance_fields.return_value = tls_error
    monkeypatch.setattr(instances_mod, "get_db", lambda: db)
    response = instances_mod.create_instance(InstanceCreateRequest(**REQUEST, credential="t" * 32, tls_mode="pinned", tls_fingerprint="a" * 64))
    assert response.status_code == 201, response.body
    return loads(response.body)["instance"]


@pytest.mark.parametrize(
    "failures,credential_set,tls_mode",
    [({}, True, "pinned"), ({"credential_error": "no keyring"}, False, "pinned"), ({"tls_error": "failed commit"}, True, "off")],
)
def test_the_answer_reports_what_was_stored(monkeypatch, failures, credential_set, tls_mode):
    instance = _create(monkeypatch, **failures)

    assert (instance["credential_set"], instance["tls_mode"]) == (credential_set, tls_mode)
