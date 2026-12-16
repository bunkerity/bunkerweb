"""``GET /global_settings`` handed every secret setting to a caller who only holds ``global_config_read``.

`API_TOKEN` is accepted by the guard as an admin Bearer, so reading it with a read-only grant was a
privilege escalation to full API control. Secrets (the settings of type ``password``, plus the
credentials typed ``text``/``file`` in `EXTRA_SECRET_SETTINGS`) are masked for a caller without
``global_config_update``; an admin or a writer keeps the real values. Real ``Database``, real Biscuit
tokens and the real guard.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_global_settings_secret_redaction.py
"""

import json

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from _api_http_helpers import ADMIN_HEADERS, router_client
from fixtures.seed import add_global_value
from test_configs_move_authz import _token

import app.routers.global_settings as global_settings
import app.utils as api_utils

SECRET = "s3cr3t-value-that-must-not-leak"
PLACEHOLDER = api_utils.SECRET_PLACEHOLDER
KEYS = {"API_TOKEN": "tok-" + SECRET, "ALPHA_PASSWORD": "pw-" + SECRET, "ALPHA_KEY": "key-" + SECRET}


def _setting(key, default="", **extra):
    return {"id": key.lower().replace("_", "-"), "context": "global", "default": default, "help": "h", "label": "L", "regex": "^.*$", "type": "text", **extra}


READER = _token(("global_config", "*", "global_config_read"))
WRITER = _token(("global_config", "*", "global_config_read"), ("global_config", "*", "global_config_update"))
UPDATE_ONLY = _token(("global_config", "*", "global_config_update"))
BISCUIT_ADMIN = _token(admin=True)


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(monkeypatch, db):
    from fixtures.seed import make_core_plugin, make_general_settings

    general = make_general_settings()
    general["API_TOKEN"] = _setting("API_TOKEN")
    plugin = make_core_plugin(
        "alpha",
        settings={
            "ALPHA_PLAIN": _setting("ALPHA_PLAIN", "def"),
            "ALPHA_PASSWORD": _setting("ALPHA_PASSWORD", type="password"),
            "ALPHA_KEY": _setting("ALPHA_KEY", type="password", multiple="alpha"),
            "ALPHA_UNSET": _setting("ALPHA_UNSET", type="password"),
        },
    )
    db.init_tables([general, plugin])
    db.initialize_db("1.7.0", "Docker")
    add_global_value(db, setting_id="ALPHA_PLAIN", value="visible", method="api")
    add_global_value(db, setting_id="API_TOKEN", value=KEYS["API_TOKEN"], method="api")
    add_global_value(db, setting_id="ALPHA_PASSWORD", value=KEYS["ALPHA_PASSWORD"], method="api")
    add_global_value(db, setting_id="ALPHA_KEY", value=KEYS["ALPHA_KEY"], method="api", suffix=1)
    add_global_value(db, setting_id="SERVER_NAME", value="app.example.com", method="api")
    router_client(monkeypatch, global_settings, db)  # stubs get_db and the admin token
    application = FastAPI()
    application.include_router(global_settings.router)
    application.include_router(global_settings.config_router)
    return TestClient(application, client=("127.0.0.1", 50000))


MODES = [{}, {"full": True}, {"methods": True}, {"full": True, "methods": True}]


@pytest.mark.parametrize("path", ["/global_settings", "/global_config"])
@pytest.mark.parametrize("params", MODES)
def test_a_read_only_caller_never_receives_a_secret_value(client, path, params):
    response = client.get(path, params=params, headers=_bearer(READER))

    assert response.status_code == 200, response.text
    assert SECRET not in response.text
    settings = response.json()["settings"]
    assert "visible" in json.dumps(settings)
    for key in ("API_TOKEN", "ALPHA_PASSWORD", "ALPHA_KEY_1"):
        entry = settings[key]
        assert (entry["value"] if isinstance(entry, dict) else entry) == PLACEHOLDER, key


@pytest.mark.parametrize("params", MODES)
def test_a_caller_who_can_write_the_global_config_keeps_the_real_values(client, params):
    response = client.get("/global_settings", params=params, headers=_bearer(WRITER))

    assert response.status_code == 200, response.text
    for key, value in (("API_TOKEN", KEYS["API_TOKEN"]), ("ALPHA_PASSWORD", KEYS["ALPHA_PASSWORD"]), ("ALPHA_KEY_1", KEYS["ALPHA_KEY"])):
        entry = response.json()["settings"][key]
        assert (entry["value"] if isinstance(entry, dict) else entry) == value


@pytest.mark.parametrize("headers", [ADMIN_HEADERS, _bearer(BISCUIT_ADMIN)], ids=["admin-bearer", "biscuit-admin"])
def test_an_admin_keeps_the_real_values(client, headers):
    response = client.get("/global_settings", params={"full": True}, headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["settings"]["API_TOKEN"] == KEYS["API_TOKEN"]


def test_a_secret_that_is_not_set_is_masked_too(client):
    """Masking depends on the setting, never on whether it holds a value, so the response does not say which secrets are configured."""
    settings = client.get("/global_settings", params={"full": True}, headers=_bearer(READER)).json()["settings"]

    assert settings["ALPHA_UNSET"] == PLACEHOLDER


def test_the_placeholder_is_refused_as_a_new_secret_value(client):
    """A read-modify-write client must not store the mask as the credential."""
    response = client.patch("/global_settings", json={"ALPHA_PASSWORD": PLACEHOLDER}, headers=_bearer(WRITER))

    assert response.status_code == 400, response.text
    assert "placeholder" in response.json()["message"].lower()
    stored = client.get("/global_settings", headers=_bearer(WRITER)).json()["settings"]
    assert stored["ALPHA_PASSWORD"] == KEYS["ALPHA_PASSWORD"]


def test_the_placeholder_is_still_a_valid_value_for_a_setting_that_is_not_secret(client):
    response = client.patch("/global_settings", json={"ALPHA_PLAIN": PLACEHOLDER}, headers=_bearer(WRITER))

    assert response.status_code == 200, response.text


def test_a_read_only_caller_still_cannot_write(client):
    assert client.patch("/global_settings", json={"ALPHA_PLAIN": "x"}, headers=_bearer(READER)).status_code == 403


def test_an_update_only_caller_cannot_read_at_all(client):
    assert client.get("/global_settings", headers=_bearer(UPDATE_ONLY)).status_code == 403
