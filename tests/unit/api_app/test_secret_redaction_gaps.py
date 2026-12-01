"""Gaps the second pass found in the secret masking of the global config reads (S21 follow-up).

- a `methods` entry carried the secret in `default` (a template value, or the global value under a service row);
- `caller_may_write` could only ask about resource id ``*``;
- private keys typed ``file`` and URLs that embed credentials were not masked;
- `EXTRA_SECRET_SETTINGS` could drift from the shipped settings data without a test noticing.

Real ``Database``, real Biscuit tokens and the real guard.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_secret_redaction_gaps.py
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from biscuit_auth import Biscuit
from fastapi import FastAPI
from fastapi.testclient import TestClient

from _api_http_helpers import router_client
from fixtures.seed import add_global_value, add_service, add_service_setting, make_core_plugin, make_general_settings, session
from model import Template_settings, Templates
from test_configs_move_authz import _KEYPAIR, _token

import app.routers.global_settings as global_settings
import app.utils as api_utils

PLACEHOLDER = api_utils.SECRET_PLACEHOLDER
SERVICE = "www.example.com"
TEMPLATE_SECRET = "TEMPLATE-SECRET-value"
GLOBAL_SECRET = "GLOBAL-SECRET-value"
SERVICE_SECRET = "SERVICE-SECRET-value"
KEY_PEM = "-----BEGIN PRIVATE KEY-----MIIEvQIBADANBg-----END PRIVATE KEY-----"
CERT_PEM = "-----BEGIN CERTIFICATE-----MIIDdzCCAl-----END CERTIFICATE-----"
URL_PASSWORD = "hunter2-url-password"
URLS = f"https://alice:{URL_PASSWORD}@lists.example.com/a.txt https://plain.example.org/b.txt https://token-only-user@lists.example.net/c.txt"

READER = _token(("global_config", "*", "global_config_read"))
WRITER = _token(("global_config", "*", "global_config_read"), ("global_config", "*", "global_config_update"))


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _setting(key, default="", ctx="global", **extra):
    return {"id": key.lower().replace("_", "-"), "context": ctx, "default": default, "help": "h", "label": "L", "regex": "^.*$", "type": "text", **extra}


@pytest.fixture
def env(monkeypatch, db):
    general = make_general_settings()
    general["USE_TEMPLATE"] = _setting("USE_TEMPLATE", ctx="multisite")
    plugin = make_core_plugin(
        "alpha",
        settings={
            "ALPHA_PW": _setting("ALPHA_PW", "plugin-default", ctx="multisite", type="password"),
            "ALPHA_TPL_PW": _setting("ALPHA_TPL_PW", "plugin-default", ctx="multisite", type="password"),
            "ALPHA_SSL_KEY_DATA": _setting("ALPHA_SSL_KEY_DATA", type="file"),
            "ALPHA_SSL_CERT_DATA": _setting("ALPHA_SSL_CERT_DATA", type="file"),
            "ALPHA_PRIVATE_THING": _setting("ALPHA_PRIVATE_THING", type="file"),
            "ALPHA_URLS": _setting("ALPHA_URLS", ctx="multisite"),
            "ALPHA_PLAIN": _setting("ALPHA_PLAIN", "def"),
        },
    )
    db.init_tables([general, plugin])
    db.initialize_db("1.7.0", "Docker")
    now = datetime.now(timezone.utc)
    with session(db) as s:
        s.add(Templates(id="tmpl", name="tmpl", method="manual", creation_date=now, last_update=now))
    with session(db) as s:
        s.add(Template_settings(template_id="tmpl", setting_id="ALPHA_TPL_PW", step_id=0, default=TEMPLATE_SECRET, suffix=0, order=0))
    add_global_value(db, setting_id="MULTISITE", value="yes", method="api")
    add_global_value(db, setting_id="SERVER_NAME", value=SERVICE, method="api")
    add_global_value(db, setting_id="USE_TEMPLATE", value="tmpl", method="api")
    add_global_value(db, setting_id="ALPHA_PW", value=GLOBAL_SECRET, method="api")
    add_global_value(db, setting_id="ALPHA_SSL_KEY_DATA", value=KEY_PEM, method="api")
    add_global_value(db, setting_id="ALPHA_SSL_CERT_DATA", value=CERT_PEM, method="api")
    add_global_value(db, setting_id="ALPHA_PRIVATE_THING", value=KEY_PEM, method="api")
    add_global_value(db, setting_id="ALPHA_URLS", value=URLS, method="api")
    add_global_value(db, setting_id="ALPHA_PLAIN", value="visible", method="api")
    add_service(db, SERVICE)
    add_service_setting(db, service_id=SERVICE, setting_id="ALPHA_PW", value=SERVICE_SECRET, method="api")
    router_client(monkeypatch, global_settings, db)
    application = FastAPI()
    application.include_router(global_settings.router)
    return db, TestClient(application, client=("127.0.0.1", 50000))


MODES = [{}, {"full": True}, {"methods": True}, {"methods": True, "full": True}]


@pytest.mark.parametrize("params", MODES)
def test_a_template_supplied_secret_is_masked_in_every_field(env, params):
    """F1: `default` of a template entry holds the template's value."""
    _, client = env

    response = client.get("/global_settings", params=params, headers=_bearer(READER))

    assert response.status_code == 200, response.text
    assert TEMPLATE_SECRET not in response.text
    assert GLOBAL_SECRET not in response.text
    entry = response.json()["settings"]["ALPHA_TPL_PW"]
    if isinstance(entry, dict):
        assert entry["value"] == PLACEHOLDER
        assert entry["default"] == PLACEHOLDER
    else:
        assert entry == PLACEHOLDER


@pytest.mark.parametrize("reportable", [True, False], ids=["without-full", "full"])
def test_a_service_override_of_a_global_secret_leaks_neither_value(env, reportable):
    """F1: a service row's `default` is the GLOBAL value of the same setting."""
    db, _ = env
    secrets = api_utils.secret_setting_ids(db)
    conf = db.get_config(methods=True, service=SERVICE)
    if reportable:
        conf = api_utils.reportable_config(conf, methods=True)

    masked = api_utils.redact_secret_settings(conf, secrets)

    text = json.dumps(masked)
    for leaked in (GLOBAL_SECRET, SERVICE_SECRET, TEMPLATE_SECRET):
        assert leaked not in text
    assert masked["ALPHA_PW"]["value"] == PLACEHOLDER
    assert masked["ALPHA_PW"]["default"] == PLACEHOLDER
    assert masked["ALPHA_PW"]["method"] == "api"  # fields that hold no value are left alone


def _request(token):
    return SimpleNamespace(state=SimpleNamespace(biscuit_token=Biscuit.from_base64(token, _KEYPAIR.public_key)))


def test_caller_may_write_asks_about_one_resource_id():
    """F2: a grant on one service is a writer for that service and a reader for another."""
    scoped = _request(_token(("services", SERVICE, "service_update")))
    everywhere = _request(_token(("services", "*", "service_update")))

    assert api_utils.caller_may_write(scoped, "services", "service_update", SERVICE) is True
    assert api_utils.caller_may_write(scoped, "services", "service_update", "other.example.com") is False
    assert api_utils.caller_may_write(scoped, "services", "service_update") is False  # the default stays "*"
    assert api_utils.caller_may_write(everywhere, "services", "service_update", SERVICE) is True
    assert api_utils.caller_may_write(everywhere, "services", "service_update") is True
    assert api_utils.caller_may_write(_request(_token(admin=True)), "services", "service_update", SERVICE) is True


@pytest.mark.parametrize("params", MODES)
def test_a_private_key_typed_file_is_masked_and_a_certificate_is_not(env, params):
    """F3: the key is derived from the setting data (`file` type, KEY or PRIVATE in the id), no hand list."""
    _, client = env

    response = client.get("/global_settings", params=params, headers=_bearer(READER))

    assert response.status_code == 200, response.text
    assert "PRIVATE KEY" not in response.text
    settings = response.json()["settings"]
    for key in ("ALPHA_SSL_KEY_DATA", "ALPHA_PRIVATE_THING"):
        entry = settings[key]
        assert (entry["value"] if isinstance(entry, dict) else entry) == PLACEHOLDER, key
    cert = settings["ALPHA_SSL_CERT_DATA"]
    assert (cert["value"] if isinstance(cert, dict) else cert) == CERT_PEM


@pytest.mark.parametrize("params", MODES)
def test_a_url_with_credentials_loses_them_and_keeps_the_rest(env, params):
    """F3: whatever the setting id, `scheme://user:password@host` is masked per URL; other URLs of the value stay readable."""
    _, client = env

    response = client.get("/global_settings", params=params, headers=_bearer(READER))

    assert response.status_code == 200, response.text
    assert URL_PASSWORD not in response.text
    assert "alice" not in response.text
    assert "token-only-user" not in response.text
    entry = response.json()["settings"]["ALPHA_URLS"]
    value = entry["value"] if isinstance(entry, dict) else entry
    assert value == f"https://{PLACEHOLDER}@lists.example.com/a.txt https://plain.example.org/b.txt https://{PLACEHOLDER}@lists.example.net/c.txt"


def test_a_url_without_credentials_is_untouched(env):
    db, _ = env
    conf = {"ALPHA_URLS": "https://plain.example.org/b.txt?x=a@b http://h:8080/p", "ALPHA_PLAIN": "visible"}

    assert api_utils.redact_secret_settings(conf, api_utils.secret_setting_ids(db)) == conf


def test_a_writer_keeps_the_real_urls_and_keys(env):
    _, client = env

    settings = client.get("/global_settings", headers=_bearer(WRITER)).json()["settings"]

    assert settings["ALPHA_URLS"] == URLS
    assert settings["ALPHA_SSL_KEY_DATA"] == KEY_PEM


@pytest.mark.parametrize(
    "payload",
    [
        {"ALPHA_URLS": f"https://{PLACEHOLDER}@lists.example.com/a.txt"},
        {"ALPHA_URLS": f"https://plain.example.org/b.txt https://{PLACEHOLDER}@lists.example.com/a.txt"},
        {"ALPHA_SSL_KEY_DATA": PLACEHOLDER},
        {"ALPHA_PW": PLACEHOLDER},
    ],
    ids=["masked-url", "half-masked-url-list", "masked-key", "masked-password"],
)
def test_a_writer_cannot_store_what_the_mask_produced(env, payload):
    """The write path refuses every masked form, from one rule."""
    db, client = env
    before = db.get_config(global_only=True)

    response = client.patch("/global_settings", json=payload, headers=_bearer(WRITER))

    assert response.status_code == 400, response.text
    assert db.get_config(global_only=True) == before


def test_a_writer_can_still_store_a_url_with_credentials_or_a_plain_one(env):
    _, client = env

    new_urls = "https://bob:newpass@lists.example.com/z.txt https://plain.example.org/y.txt"
    assert client.patch("/global_settings", json={"ALPHA_URLS": new_urls}, headers=_bearer(WRITER)).status_code == 200
    assert client.get("/global_settings", headers=_bearer(WRITER)).json()["settings"]["ALPHA_URLS"] == new_urls


ROOT = Path(__file__).resolve().parents[3]


def _shipped_settings():
    """(setting id, type) of every setting in the shipped settings.json and core plugin.json files."""
    files = [ROOT / "src" / "common" / "settings.json", *sorted((ROOT / "src" / "common" / "core").glob("*/plugin.json"))]
    shipped = {}
    for file in files:
        data = json.loads(file.read_text())
        for setting_id, setting in (data if file.name == "settings.json" else data.get("settings", {})).items():
            shipped[setting_id] = setting["type"]
    return shipped


def test_every_hand_listed_secret_exists_in_the_shipped_settings():
    """F4: a renamed setting must not silently drop out of EXTRA_SECRET_SETTINGS."""
    shipped = _shipped_settings()

    missing = sorted(sid for sid in api_utils.EXTRA_SECRET_SETTINGS if sid not in shipped)

    assert missing == []


def test_the_hand_list_holds_only_what_no_rule_covers():
    """F3: the rule covers every core private key typed `file`, and the hand list is not allowed to repeat them."""
    shipped = _shipped_settings()
    derived = {sid for sid, kind in shipped.items() if api_utils.is_secret_typed(sid, kind)}

    assert {"CUSTOM_SSL_KEY_DATA", "GRPC_SSL_KEY_DATA", "REVERSE_PROXY_SSL_KEY_DATA"} <= derived
    assert not derived & api_utils.EXTRA_SECRET_SETTINGS
    assert not {sid for sid in derived if "CERT" in sid or sid.endswith("_CRL_DATA")}
    assert not any(kind == "password" and sid not in derived for sid, kind in shipped.items())
