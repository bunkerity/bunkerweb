"""The API stores only the setting values the UI and the configurator accept.

`PATCH /global_settings` and `POST /services` handed the request straight to `save_config`, which checks nothing
(only `PATCH /services/{service}` called `Database.is_valid_setting`). `API_HTTP_PORT=5000x` was answered 200, and the
scheduler then died copying it into the instance rows. The regex of that setting (`^\\d+$`) also accepts `70000`, so the
helper adds the range of a port.

Real `Database` seeded from the shipped `settings.json` and core `plugin.json`, real guard.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_setting_value_validation.py
"""

import json
from pathlib import Path

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from _api_http_helpers import ADMIN_HEADERS, router_client
from fixtures.seed import add_global_value

import app.routers.global_settings as global_settings
import app.routers.services as services
import app.utils as api_utils

COMMON = Path(__file__).resolve().parents[3] / "src" / "common"


def catalog():
    """What `save_config.py` hands `init_tables`: the general settings, then every core plugin."""
    return [json.loads((COMMON / "settings.json").read_text()), *(json.loads(path.read_text()) for path in sorted((COMMON / "core").glob("*/plugin.json")))]


@pytest.fixture
def real_db(db):
    db.init_tables(catalog())
    db.initialize_db("1.7.0", "Docker")
    add_global_value(db, setting_id="MULTISITE", value="yes", method="api")
    add_global_value(db, setting_id="SERVER_NAME", value="app.example.com", method="api")
    return db


@pytest.fixture
def client(monkeypatch, real_db):
    router_client(monkeypatch, global_settings, real_db)
    monkeypatch.setattr(services, "get_db", lambda **_: real_db)
    application = FastAPI()
    for router in (global_settings.router, global_settings.config_router, services.router):
        application.include_router(router)
    return TestClient(application, client=("127.0.0.1", 50000))


def stored(db, key):
    return db.get_config(global_only=True, methods=False).get(key)


def refused(response, key, forbidden=()):
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["status"] == "error"
    assert key in body["message"]
    for value in forbidden:
        assert value not in response.text
    return body["message"]


class TestGlobalSettings:
    @pytest.mark.parametrize("path", ["/global_settings", "/global_config"])
    @pytest.mark.parametrize("setting", ["API_HTTP_PORT", "API_HTTPS_PORT"])
    @pytest.mark.parametrize("value", ["5000x", "70000", "0", "65536", "99999999999999999999", "٧٠٠٠٠", ""])
    def test_a_value_that_is_not_a_port_is_refused_and_not_stored(self, client, real_db, path, setting, value):
        before = stored(real_db, setting)

        response = client.patch(path, json={setting: value}, headers=ADMIN_HEADERS)

        refused(response, setting, forbidden=[value] if value else [])
        assert stored(real_db, setting) == before

    @pytest.mark.parametrize("setting,value", [("MAX_CLIENT_SIZE", "banana"), ("USE_REVERSE_PROXY", "maybe"), ("USE_GZIP", "1"), ("LOG_LEVEL", "loud")])
    def test_a_value_the_setting_regex_refuses_is_refused(self, client, real_db, setting, value):
        response = client.patch("/global_settings", json={setting: value}, headers=ADMIN_HEADERS)

        refused(response, setting, forbidden=[value])

    def test_the_reason_is_in_the_message_and_the_value_is_not(self, client):
        message = refused(client.patch("/global_settings", json={"API_HTTP_PORT": "5000x"}, headers=ADMIN_HEADERS), "API_HTTP_PORT", ["5000x"])

        assert "regex" in message

        message = refused(client.patch("/global_settings", json={"API_HTTP_PORT": "70000"}, headers=ADMIN_HEADERS), "API_HTTP_PORT", ["70000"])

        assert "1 and 65535" in message

    def test_one_bad_value_stores_nothing_from_the_same_request(self, client, real_db):
        before = stored(real_db, "MAX_CLIENT_SIZE")

        response = client.patch("/global_settings", json={"MAX_CLIENT_SIZE": "20m", "API_HTTP_PORT": "5000x"}, headers=ADMIN_HEADERS)

        refused(response, "API_HTTP_PORT")
        assert stored(real_db, "MAX_CLIENT_SIZE") == before

    def test_every_bad_key_is_named(self, client):
        message = refused(
            client.patch("/global_settings", json={"MAX_CLIENT_SIZE": "banana", "API_HTTP_PORT": "70000"}, headers=ADMIN_HEADERS), "API_HTTP_PORT"
        )

        assert "MAX_CLIENT_SIZE" in message

    @pytest.mark.parametrize("value", ["1", "5000", "65535", 8080, "08080"])
    def test_a_port_in_range_is_stored(self, client, real_db, value):
        response = client.patch("/global_settings", json={"API_HTTP_PORT": value}, headers=ADMIN_HEADERS)

        assert response.status_code == 200, response.text
        assert str(stored(real_db, "API_HTTP_PORT")) == str(value)

    def test_a_service_prefixed_key_and_a_multiple_key_are_validated_like_the_ui(self, client, real_db):
        client.post("/services", json={"server_name": "svc.example.com"}, headers=ADMIN_HEADERS)

        assert (
            client.patch("/global_settings", json={"svc.example.com_USE_GZIP": "no", "REVERSE_PROXY_URL_1": "/api"}, headers=ADMIN_HEADERS).status_code == 200
        )
        refused(client.patch("/global_settings", json={"svc.example.com_USE_GZIP": "maybe"}, headers=ADMIN_HEADERS), "svc.example.com_USE_GZIP", ["maybe"])
        refused(client.patch("/global_settings", json={"REVERSE_PROXY_URL_1": "a\nb"}, headers=ADMIN_HEADERS), "REVERSE_PROXY_URL_1")

    @pytest.mark.parametrize("key", ["NOT_A_SETTING", "svc.example.com_API_HTTP_PORT", "other.example.com_USE_GZIP"])
    def test_a_key_that_names_no_setting_gets_the_answer_it_always_got(self, client, real_db, key):
        """`save_config` ignores such a key. Refusing it would break a client that round-trips more than it needs (Q4)."""
        client.post("/services", json={"server_name": "svc.example.com"}, headers=ADMIN_HEADERS)
        before = real_db.get_non_default_settings(methods=False, with_drafts=True)

        response = client.patch("/global_settings", json={key: "70000"}, headers=ADMIN_HEADERS)

        assert response.status_code == 200, response.text
        assert real_db.get_non_default_settings(methods=False, with_drafts=True) == before

    @pytest.mark.parametrize(
        "key,value", [("USE_GZIP_1", "70000"), ("API_HTTP_PORT_1", "5000x"), ("API_HTTP_PORT_2", "70000"), ("MAX_CLIENT_SIZE_1", "banana")]
    )
    def test_a_numeric_suffix_does_not_bypass_the_check_of_the_setting(self, client, real_db, key, value):
        """`save_config` stores `<SETTING>_1` of a setting that is not multiple on the setting itself."""
        before = real_db.get_non_default_settings(methods=False, with_drafts=True)

        refused(client.patch("/global_settings", json={key: value}, headers=ADMIN_HEADERS), key, [value])
        assert real_db.get_non_default_settings(methods=False, with_drafts=True) == before

    def test_a_valid_value_under_a_numeric_suffix_is_answered_as_before(self, client):
        assert client.patch("/global_settings", json={"USE_GZIP_1": "no"}, headers=ADMIN_HEADERS).status_code == 200


class TestServices:
    def test_a_service_created_with_an_invalid_value_is_refused_and_not_stored(self, client, real_db):
        response = client.post("/services", json={"server_name": "bad.example.com", "variables": {"USE_REVERSE_PROXY": "maybe"}}, headers=ADMIN_HEADERS)

        refused(response, "USE_REVERSE_PROXY", ["maybe"])
        assert "bad.example.com" not in (stored(real_db, "SERVER_NAME") or "")
        assert all(service["id"] != "bad.example.com" for service in real_db.get_services(with_drafts=True))

    def test_a_valid_service_is_still_created_with_a_multiple_setting(self, client, real_db):
        response = client.post(
            "/services",
            json={
                "server_name": "ok.example.com",
                "variables": {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_URL_1": "/api", "REVERSE_PROXY_HOST_1": "http://b:8080"},
            },
            headers=ADMIN_HEADERS,
        )

        assert response.status_code == 200, response.text
        config = real_db.get_config(methods=False, service="ok.example.com")
        assert config["USE_REVERSE_PROXY"] == "yes" and config["REVERSE_PROXY_URL_1"] == "/api"

    def test_a_global_only_setting_in_a_service_never_reaches_the_global_value(self, client, real_db):
        """It is not judged (as before), and the scheduler reads the global row, which this write does not touch."""
        client.post("/services", json={"server_name": "ok.example.com", "variables": {"API_HTTP_PORT": "70000"}}, headers=ADMIN_HEADERS)

        assert real_db.get_config(global_only=True, methods=False)["API_HTTP_PORT"] == "5000"
        assert real_db.get_config(methods=False)["API_HTTP_PORT"] == "5000"

    def test_updating_a_service_with_an_invalid_value_still_stores_nothing(self, client, real_db):
        client.post("/services", json={"server_name": "svc.example.com"}, headers=ADMIN_HEADERS)

        response = client.patch("/services/svc.example.com", json={"variables": {"USE_REVERSE_PROXY": "maybe"}}, headers=ADMIN_HEADERS)

        assert response.status_code in (400, 422) and "USE_REVERSE_PROXY" in response.json()["message"] and "maybe" not in response.text
        assert real_db.get_config(methods=False, service="svc.example.com")["USE_REVERSE_PROXY"] == "no"


class TestShippedSettingsStillValidate:
    """Q4 (settings compatibility): the helper refuses nothing a shipped setting legitimately takes.

    Every default of `settings.json` and of each core `plugin.json`, in the forms the API receives: plain, with the
    `_1` suffix of a multiple setting, and prefixed by a service. The expectations are the declared contexts, not the
    helper's answer: a default that stops validating, or a context that stops being accepted, fails here.
    """

    @staticmethod
    def declared():
        settings = {}
        for plugin in catalog():
            settings.update(plugin.get("settings", plugin))
        return settings

    def test_the_catalog_is_the_shipped_one(self):
        assert len(self.declared()) > 500

    def test_every_default_validates_in_every_form_the_api_receives(self, real_db):
        problems = []
        checked = 0
        service = "svc.example.com"
        add_service_rows(real_db, service)
        for key, setting in self.declared().items():
            default = setting["default"]
            forms = [(key, False)]
            if "multiple" in setting:
                forms.append((f"{key}_1", False))
            if setting["context"] == "multisite":
                forms += [(f"{service}_{key}", False), (key, True)]
                if "multiple" in setting:
                    forms += [(f"{service}_{key}_1", False), (f"{key}_1", True)]
            for form, multisite in forms:
                checked += 1
                invalid = api_utils.invalid_setting_values(real_db, {form: default}, multisite=multisite)
                if invalid:
                    problems.append((form, multisite, default, invalid))
        assert problems == [], problems
        assert checked > 1500  # the sweep really walked the catalog

    @pytest.mark.parametrize("value", ["1", "65535", "5000", "8080"])
    def test_the_two_api_port_settings_accept_every_port(self, real_db, value):
        assert api_utils.invalid_setting_values(real_db, {"API_HTTP_PORT": value, "API_HTTPS_PORT": value}) == {}

    def test_no_other_setting_gets_the_port_range(self, real_db):
        """The range belongs to the two settings the scheduler turns into instance rows, not to every number."""
        assert api_utils.invalid_setting_values(real_db, {"HTTP_PORT": "80000", "LISTEN_STREAM_PORT": "70000"}) == {}


def add_service_rows(db, service):
    from fixtures.seed import add_service

    add_service(db, service)


class TestOnlyChangedValuesAreChecked:
    """The UI checks what changes (`routes/global_settings.py` and `routes/services.py` drop the posted values equal to the
    stored ones before `check_variables`). A client that reads the stored configuration and writes it back must not be
    locked out by a value stored under an older or looser rule."""

    def test_an_unchanged_stored_value_that_fails_its_regex_does_not_block_a_global_patch(self, client, real_db):
        add_global_value(real_db, setting_id="MAX_CLIENT_SIZE", value="banana", method="api")

        response = client.patch("/global_settings", json={"MAX_CLIENT_SIZE": "banana", "USE_GZIP": "yes"}, headers=ADMIN_HEADERS)

        assert response.status_code == 200, response.text
        assert stored(real_db, "USE_GZIP") == "yes"
        assert stored(real_db, "MAX_CLIENT_SIZE") == "banana"

    def test_a_stored_value_that_is_changed_to_another_bad_value_is_refused(self, client, real_db):
        add_global_value(real_db, setting_id="MAX_CLIENT_SIZE", value="banana", method="api")

        refused(client.patch("/global_settings", json={"MAX_CLIENT_SIZE": "apple"}, headers=ADMIN_HEADERS), "MAX_CLIENT_SIZE", ["apple"])
        assert stored(real_db, "MAX_CLIENT_SIZE") == "banana"

    def test_a_stored_port_out_of_range_is_not_rechecked_but_a_new_one_is(self, client, real_db):
        add_global_value(real_db, setting_id="API_HTTP_PORT", value="70000", method="api")

        assert client.patch("/global_settings", json={"API_HTTP_PORT": "70000", "USE_GZIP": "yes"}, headers=ADMIN_HEADERS).status_code == 200
        refused(client.patch("/global_settings", json={"API_HTTP_PORT": "70001"}, headers=ADMIN_HEADERS), "API_HTTP_PORT", ["70001"])
        assert stored(real_db, "API_HTTP_PORT") == "70000"

    def test_a_full_read_written_back_is_accepted(self, client, real_db):
        add_global_value(real_db, setting_id="MAX_CLIENT_SIZE", value="banana", method="api")
        full = client.get("/global_settings?full=true", headers=ADMIN_HEADERS).json()["settings"]

        response = client.patch("/global_settings", json={**full, "USE_GZIP": "no"}, headers=ADMIN_HEADERS)

        assert response.status_code == 200, response.text

    def test_a_value_a_new_service_inherits_unchanged_from_the_global_value_is_not_rechecked(self, client, real_db):
        add_global_value(real_db, setting_id="MAX_CLIENT_SIZE", value="banana", method="api")

        response = client.post("/services", json={"server_name": "new.example.com", "variables": {"MAX_CLIENT_SIZE": "banana"}}, headers=ADMIN_HEADERS)

        assert response.status_code == 200, response.text

    def test_a_new_service_with_a_new_bad_value_is_still_refused(self, client, real_db):
        refused(
            client.post("/services", json={"server_name": "new.example.com", "variables": {"MAX_CLIENT_SIZE": "banana"}}, headers=ADMIN_HEADERS),
            "MAX_CLIENT_SIZE",
        )

    def test_an_unchanged_stored_service_value_does_not_block_a_service_patch(self, client, real_db):
        from fixtures.seed import add_service_setting

        client.post("/services", json={"server_name": "svc.example.com"}, headers=ADMIN_HEADERS)
        add_service_setting(real_db, service_id="svc.example.com", setting_id="MAX_CLIENT_SIZE", value="banana", method="api")

        response = client.patch("/services/svc.example.com", json={"variables": {"MAX_CLIENT_SIZE": "banana", "USE_GZIP": "no"}}, headers=ADMIN_HEADERS)

        assert response.status_code == 200, response.text
        assert real_db.get_config(methods=False, service="svc.example.com")["MAX_CLIENT_SIZE"] == "banana"

    def test_a_changed_service_value_is_still_refused_with_a_422(self, client, real_db):
        client.post("/services", json={"server_name": "svc.example.com"}, headers=ADMIN_HEADERS)

        response = client.patch("/services/svc.example.com", json={"variables": {"MAX_CLIENT_SIZE": "banana"}}, headers=ADMIN_HEADERS)

        assert response.status_code == 422 and "MAX_CLIENT_SIZE" in response.json()["message"] and "banana" not in response.text


@pytest.mark.parametrize("existing,requested", [("app", "app_api"), ("app_api", "app")])
def test_create_refuses_overlapping_service_ids(client, real_db, existing, requested):
    response = client.post("/services", json={"server_name": existing, "variables": {"MAX_CLIENT_SIZE": "34m"}}, headers=ADMIN_HEADERS)
    assert response.status_code == 200, response.text
    before = real_db.get_non_default_settings(methods=False, with_drafts=True)
    services_before = real_db.get_services(with_drafts=True)
    assert before[f"{existing}_MAX_CLIENT_SIZE"] == "34m"

    response = client.post("/services", json={"server_name": requested, "variables": {"MAX_CLIENT_SIZE": "72m"}}, headers=ADMIN_HEADERS)

    message = refused(response, requested)
    assert existing in message and "prefix" in message
    assert real_db.get_services(with_drafts=True) == services_before
    assert real_db.get_non_default_settings(methods=False, with_drafts=True) == before
