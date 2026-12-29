"""``GET /services/{id}`` handed service-level and inherited secrets to a caller holding only ``service_read`` (S21 follow-up).

Rules under test:

- a caller who may not write that service (``service_update`` on its id or on ``*``; an admin always may) gets every secret
  masked, in `full`/`methods` mode or not;
- a service writer who may not write the global configuration keeps the secrets it set on its own service, and loses the
  ones it inherits (a global value, a template value, a plugin default), because those are global data it cannot read
  through ``/global_settings``; the `default` field of an entry can carry the global value, so it is masked too;
- the write routes refuse the placeholder before anything is read or written.

Real ``Database``, real Biscuit tokens and the real guard.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_service_secret_redaction.py
"""

import json
from datetime import datetime, timezone

import pytest

from _api_http_helpers import ADMIN_HEADERS, router_client
from fixtures.seed import add_global_value, add_service, add_service_setting, make_core_plugin, make_general_settings, session
from model import Template_settings, Templates
from test_configs_move_authz import _token

import app.routers.services as services
import app.utils as api_utils

PLACEHOLDER = api_utils.SECRET_PLACEHOLDER
SERVICE = "www.example.com"
OTHER = "other.example.com"
GLOBAL_SECRET = "GLOBAL-SECRET-value"
GLOBAL_ONLY_SECRET = "GLOBAL-ONLY-SECRET-value"
SERVICE_SECRET = "SERVICE-SECRET-value"
OTHER_SECRET = "OTHER-SECRET-value"
TEMPLATE_SECRET = "TEMPLATE-SECRET-value"
API_TOKEN_VALUE = "API-TOKEN-value"
URL_PASSWORD = "hunter2-url-password"
GLOBAL_URL = f"https://alice:{URL_PASSWORD}@lists.example.com/a.txt"
LEAKS = (GLOBAL_SECRET, GLOBAL_ONLY_SECRET, SERVICE_SECRET, OTHER_SECRET, TEMPLATE_SECRET, API_TOKEN_VALUE, URL_PASSWORD)

READ_ALL = ("services", "*", "service_read")
READER = _token(READ_ALL)
SCOPED_WRITER = _token(READ_ALL, ("services", SERVICE, "service_update"))
STAR_WRITER = _token(READ_ALL, ("services", "*", "service_update"))
GLOBAL_AND_SERVICE_WRITER = _token(READ_ALL, ("services", "*", "service_update"), ("global_config", "*", "global_config_update"))
BISCUIT_ADMIN = _token(admin=True)

# `get_service` defaults: methods=True, full=False.
MODES = [{}, {"full": True}, {"methods": False}, {"methods": False, "full": True}]
IDS = ["methods", "methods-full", "bare", "bare-full"]


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _setting(key, default="", ctx="multisite", **extra):
    return {"id": key.lower().replace("_", "-"), "context": ctx, "default": default, "help": "h", "label": "L", "regex": "^.*$", "type": "text", **extra}


@pytest.fixture
def env(monkeypatch, db):
    general = make_general_settings()
    general["USE_TEMPLATE"] = _setting("USE_TEMPLATE")
    general["API_TOKEN"] = _setting("API_TOKEN", ctx="global")
    plugin = make_core_plugin(
        "alpha",
        settings={
            "ALPHA_PW": _setting("ALPHA_PW", "plugin-default", type="password"),
            "ALPHA_TPL_PW": _setting("ALPHA_TPL_PW", "plugin-default", type="password"),
            "ALPHA_GLOBAL_ONLY_PW": _setting("ALPHA_GLOBAL_ONLY_PW", type="password"),
            "ALPHA_URLS": _setting("ALPHA_URLS"),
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
    add_global_value(db, setting_id="SERVER_NAME", value=f"{SERVICE} {OTHER}", method="api")
    add_global_value(db, setting_id="USE_TEMPLATE", value="tmpl", method="api")
    add_global_value(db, setting_id="API_TOKEN", value=API_TOKEN_VALUE, method="api")
    add_global_value(db, setting_id="ALPHA_PW", value=GLOBAL_SECRET, method="api")
    add_global_value(db, setting_id="ALPHA_GLOBAL_ONLY_PW", value=GLOBAL_ONLY_SECRET, method="api")
    add_global_value(db, setting_id="ALPHA_URLS", value=GLOBAL_URL, method="api")
    add_global_value(db, setting_id="ALPHA_PLAIN", value="visible", method="api")
    add_service(db, SERVICE)
    add_service(db, OTHER)
    add_service_setting(db, service_id=SERVICE, setting_id="ALPHA_PW", value=SERVICE_SECRET, method="api")
    add_service_setting(db, service_id=OTHER, setting_id="ALPHA_PW", value=OTHER_SECRET, method="api")
    return db, router_client(monkeypatch, services, db)


def _entry(response, key):
    entry = response.json()["config"][key]
    return entry if isinstance(entry, dict) else {"value": entry}


def _get(client, token, service=SERVICE, **params):
    headers = token if isinstance(token, dict) else _bearer(token)
    return client.get(f"/services/{service}", params=params, headers=headers)


@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_a_reader_gets_no_secret_in_any_mode(env, params):
    _, client = env

    response = _get(client, READER, **params)

    assert response.status_code == 200, response.text
    for leaked in LEAKS:
        assert leaked not in response.text, leaked
    for key in ("ALPHA_PW", "ALPHA_TPL_PW", "ALPHA_GLOBAL_ONLY_PW"):
        assert _entry(response, key)["value"] == PLACEHOLDER, key
    assert _entry(response, "ALPHA_PLAIN")["value"] == "visible"


@pytest.mark.parametrize("params", [{}, {"full": True}], ids=["methods", "methods-full"])
def test_a_reader_gets_no_secret_in_the_default_field(env, params):
    """A service row's `default` is the GLOBAL value; a template entry's `default` is the template's value."""
    _, client = env

    response = _get(client, READER, **params)

    for key in ("ALPHA_PW", "ALPHA_TPL_PW", "ALPHA_GLOBAL_ONLY_PW"):
        assert _entry(response, key)["default"] == PLACEHOLDER, key
    assert _entry(response, "ALPHA_PW")["method"] == "api"  # the fields that hold no value stay


@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_a_global_context_secret_is_not_in_a_service_read(env, params):
    """A service read carries no global-context setting at all, so `API_TOKEN` cannot come through it."""
    _, client = env

    for token in (READER, STAR_WRITER, SCOPED_WRITER):
        response = _get(client, token, **params)
        assert API_TOKEN_VALUE not in response.text
        assert "API_TOKEN" not in response.json()["config"]


@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_a_scoped_writer_keeps_its_own_secret_and_loses_the_inherited_ones(env, params):
    _, client = env

    response = _get(client, SCOPED_WRITER, **params)

    assert response.status_code == 200, response.text
    assert _entry(response, "ALPHA_PW")["value"] == SERVICE_SECRET
    for inherited in (GLOBAL_SECRET, GLOBAL_ONLY_SECRET, TEMPLATE_SECRET, API_TOKEN_VALUE, URL_PASSWORD):
        assert inherited not in response.text, inherited
    assert _entry(response, "ALPHA_GLOBAL_ONLY_PW")["value"] == PLACEHOLDER
    assert _entry(response, "ALPHA_TPL_PW")["value"] == PLACEHOLDER
    assert _entry(response, "ALPHA_PLAIN")["value"] == "visible"


@pytest.mark.parametrize("params", [{}, {"full": True}], ids=["methods", "methods-full"])
def test_a_scoped_writer_does_not_read_the_global_value_through_default(env, params):
    _, client = env

    response = _get(client, SCOPED_WRITER, **params)

    own = _entry(response, "ALPHA_PW")
    assert own["value"] == SERVICE_SECRET
    assert own["default"] == PLACEHOLDER  # the global value of the same setting
    assert _entry(response, "ALPHA_TPL_PW")["default"] == PLACEHOLDER
    assert _entry(response, "ALPHA_GLOBAL_ONLY_PW")["default"] == PLACEHOLDER


@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_a_writer_of_one_service_reads_another_service_masked(env, params):
    _, client = env
    token = _token(READ_ALL, ("services", SERVICE, "service_update"), ("services", OTHER, "service_read"))

    response = _get(client, token, service=OTHER, **params)

    assert response.status_code == 200, response.text
    for leaked in LEAKS:
        assert leaked not in response.text, leaked
    assert _entry(response, "ALPHA_PW")["value"] == PLACEHOLDER


@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_a_writer_on_every_service_is_not_a_global_reader(env, params):
    """`service_update` on `*` keeps the service's own secrets and still loses the global ones."""
    _, client = env

    response = _get(client, STAR_WRITER, **params)

    assert _entry(response, "ALPHA_PW")["value"] == SERVICE_SECRET
    assert GLOBAL_ONLY_SECRET not in response.text
    assert TEMPLATE_SECRET not in response.text
    assert GLOBAL_SECRET not in response.text


@pytest.mark.parametrize("who", ["global-writer", "biscuit-admin", "token-admin"])
@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_who_may_write_everything_keeps_the_current_response(env, who, params):
    _, client = env
    token = {"global-writer": GLOBAL_AND_SERVICE_WRITER, "biscuit-admin": BISCUIT_ADMIN, "token-admin": ADMIN_HEADERS}[who]

    response = _get(client, token, **params)

    assert response.status_code == 200, response.text
    assert _entry(response, "ALPHA_PW")["value"] == SERVICE_SECRET
    assert _entry(response, "ALPHA_GLOBAL_ONLY_PW")["value"] == GLOBAL_ONLY_SECRET
    assert _entry(response, "ALPHA_TPL_PW")["value"] == TEMPLATE_SECRET
    assert _entry(response, "ALPHA_URLS")["value"] == GLOBAL_URL


@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_a_url_credential_inherited_from_the_global_config_is_masked_for_a_service_writer(env, params):
    _, client = env

    response = _get(client, SCOPED_WRITER, **params)

    assert URL_PASSWORD not in response.text
    assert _entry(response, "ALPHA_URLS")["value"] == f"https://{PLACEHOLDER}@lists.example.com/a.txt"


@pytest.mark.parametrize("params", MODES, ids=IDS)
def test_an_own_url_credential_stays_readable_to_the_service_writer(env, params):
    db, client = env
    own_url = "https://bob:own-pass@lists.example.com/own.txt"
    add_service_setting(db, service_id=SERVICE, setting_id="ALPHA_URLS", value=own_url, method="api")

    assert _entry(_get(client, SCOPED_WRITER, **params), "ALPHA_URLS")["value"] == own_url
    assert "own-pass" not in _get(client, READER, **params).text


def _count_snapshots(monkeypatch):
    calls = []
    original = services._full_config_snapshot

    def counted():
        calls.append(1)
        return original()

    monkeypatch.setattr(services, "_full_config_snapshot", counted)
    return calls


@pytest.mark.parametrize(
    "variables",
    [
        {"ALPHA_PW": PLACEHOLDER},
        {"ALPHA_PLAIN": "ok", "ALPHA_GLOBAL_ONLY_PW": PLACEHOLDER},
        {"ALPHA_URLS": f"https://{PLACEHOLDER}@lists.example.com/a.txt"},
    ],
    ids=["secret", "secret-among-others", "masked-url"],
)
def test_create_refuses_a_masked_placeholder_before_anything_runs(env, monkeypatch, variables):
    db, client = env
    calls = _count_snapshots(monkeypatch)
    before = db.get_config()

    response = client.post("/services", json={"server_name": "new.example.com", "variables": variables}, headers=ADMIN_HEADERS)

    assert response.status_code == 400, response.text
    assert PLACEHOLDER in response.json()["message"]
    for key in variables:
        if PLACEHOLDER in variables[key]:
            assert key in response.json()["message"]
    assert calls == [], "the check must run once, before the stale-save retry loop reads a snapshot"
    assert db.get_config() == before


@pytest.mark.parametrize(
    "variables",
    [{"ALPHA_PW": PLACEHOLDER}, {"ALPHA_URLS": f"https://{PLACEHOLDER}@lists.example.com/a.txt"}],
    ids=["secret", "masked-url"],
)
def test_update_refuses_a_masked_placeholder_before_anything_runs(env, monkeypatch, variables):
    db, client = env
    calls = _count_snapshots(monkeypatch)
    before = db.get_config(service=SERVICE, methods=True)

    response = client.patch(f"/services/{SERVICE}", json={"variables": variables}, headers=ADMIN_HEADERS)

    assert response.status_code == 400, response.text
    assert next(iter(variables)) in response.json()["message"]
    assert calls == []
    assert db.get_config(service=SERVICE, methods=True) == before
    assert SERVICE_SECRET in json.dumps(before)


def test_a_real_secret_is_still_accepted_by_create_and_update(env):
    db, client = env

    created = client.post("/services", json={"server_name": "new.example.com", "variables": {"ALPHA_PW": "new-secret"}}, headers=ADMIN_HEADERS)
    updated = client.patch(f"/services/{SERVICE}", json={"variables": {"ALPHA_PW": "rotated-secret"}}, headers=ADMIN_HEADERS)

    assert created.status_code == 200, created.text
    assert updated.status_code == 200, updated.text
    assert db.get_config(service=SERVICE)["ALPHA_PW"] == "rotated-secret"
    assert db.get_config(service="new.example.com")["ALPHA_PW"] == "new-secret"


def test_a_write_response_carries_no_setting_value(env):
    """create, update, convert and delete answer with a status and plugin ids only."""
    _, client = env

    responses = [
        client.post("/services", json={"server_name": "new.example.com", "variables": {"ALPHA_PW": "new-secret"}}, headers=ADMIN_HEADERS),
        client.patch(f"/services/{SERVICE}", json={"variables": {"ALPHA_PW": "rotated-secret"}}, headers=ADMIN_HEADERS),
        client.post(f"/services/{SERVICE}/convert", params={"convert_to": "draft"}, headers=ADMIN_HEADERS),
        client.delete("/services/new.example.com", headers=ADMIN_HEADERS),
    ]

    for response in responses:
        assert response.status_code == 200, response.text
        assert set(response.json()) == {"status", "changed_plugins"}
        for leaked in (*LEAKS, "new-secret", "rotated-secret"):
            assert leaked not in response.text
