"""The API must not hand the stored value of a secret setting to a caller who cannot change it.

A read-only account, or a leaked read token, used to receive every credential the WAF holds through
``GET /global_settings`` and ``GET /services/{service}``. A secret setting (type ``password``, a private key typed
``file``, ``API_TOKEN``, ``DATABASE_URI*``, and the credentials inside a URL) is now masked for a caller that does not hold
the update permission of what the read returns, and a write that sends the mask back is refused so a client can never
store it over the credential.

The guard, the Biscuit verification and the routers are real; only the database is a fake. Values are placeholders.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_secret_setting_masking.py
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402  (bootstrap: keypair, version, key file)

from biscuit_auth import BiscuitBuilder, Fact  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.global_settings as global_settings_mod  # noqa: E402
import app.routers.services as services_mod  # noqa: E402
import app.utils as utils_mod  # noqa: E402

ADMIN_TOKEN = "masking-admin-token"
MASK = "********"
SERVICE = "app.example.com"
# What the stored config holds: secrets of every shape, and plain settings around them.
GLOBAL_CONF = {
    "SERVER_NAME": SERVICE,
    "REDIS_PASSWORD": "stored-redis-secret",
    "CUSTOM_SSL_KEY_DATA": "stored-private-key",
    "CROWDSEC_API_KEY": "",
    "REVERSE_PROXY_HOST_1": "http://backend",
    "BLACKLIST_IP_URLS": "https://feeds.example.com/list.txt https://user:stored-pass@feeds.example.com/private.txt",
    "DATABASE_URI": "sqlite:////data/db.sqlite3",
    "LOG_LEVEL": "info",
}
SECRET_ROWS = [
    SimpleNamespace(id="REDIS_PASSWORD", type="password"),
    SimpleNamespace(id="CROWDSEC_API_KEY", type="password"),
    SimpleNamespace(id="CUSTOM_SSL_KEY_DATA", type="file"),
    SimpleNamespace(id="CUSTOM_SSL_CERT_DATA", type="file"),
    SimpleNamespace(id="SESSIONS_SECRET", type="text"),  # free-form text named like a secret: the UI masks it, so does the API
    SimpleNamespace(id="WORKER_PROCESSES", type="text"),
]


def _biscuit(*perms: tuple[str, str, str]) -> str:
    builder = BiscuitBuilder(
        "user({user}); time({now}); client_ip({ip}); version({version});",
        {"user": "alice", "now": datetime.now(timezone.utc), "ip": "127.0.0.1", "version": VERSION},
    )
    for rtype, rid, pname in perms:
        builder.add_fact(Fact("api_perm({rtype}, {rid}, {pname})", {"rtype": rtype, "rid": rid, "pname": pname}))
    return builder.build(_KEYPAIR.private_key).to_base64()


def _bearer(*perms: tuple[str, str, str]) -> dict:
    return {"Authorization": f"Bearer {_biscuit(*perms)}"}


ADMIN = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
GLOBAL_READ = ("global_config", "*", "global_config_read")
GLOBAL_WRITE = ("global_config", "*", "global_config_update")
SERVICE_READ = ("services", "*", "service_read")
SERVICE_WRITE = ("services", SERVICE, "service_update")


@pytest.fixture
def db(monkeypatch):
    fake = Mock()
    session = MagicMock()
    session.query.return_value.filter.return_value.all.return_value = SECRET_ROWS
    fake._db_session = MagicMock()
    fake._db_session.return_value.__enter__.return_value = session
    fake.get_config.return_value = dict(GLOBAL_CONF)
    fake.get_services.return_value = [{"id": SERVICE, "method": "api"}]
    fake.get_non_default_settings.return_value = {"SERVER_NAME": SERVICE}
    fake.is_valid_setting.return_value = (True, "")
    fake.unknown_template_layers.return_value = []
    fake.save_config.return_value = set()
    for module in (global_settings_mod, services_mod):
        monkeypatch.setattr(module, "get_db", lambda: fake)
        monkeypatch.setattr(module, "LOGGER", Mock())
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    return fake


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(global_settings_mod.router)
    app.include_router(global_settings_mod.config_router)
    app.include_router(services_mod.router)
    return TestClient(app, client=("127.0.0.1", 50000))


def _read_global(client, headers, **params):
    response = client.get("/global_settings", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()["settings"]


class TestGlobalSettingsRead:
    def test_a_reader_gets_no_secret(self, client):
        settings = _read_global(client, _bearer(GLOBAL_READ), full="true")

        assert settings["REDIS_PASSWORD"] == MASK
        assert settings["CUSTOM_SSL_KEY_DATA"] == MASK
        assert "stored-redis-secret" not in str(settings) and "stored-private-key" not in str(settings)

    def test_an_unset_secret_is_masked_too_so_the_answer_does_not_say_which_are_configured(self, client):
        assert _read_global(client, _bearer(GLOBAL_READ), full="true")["CROWDSEC_API_KEY"] == MASK

    def test_the_database_uri_and_the_url_credentials_are_masked_and_the_rest_of_the_url_stays(self, client):
        settings = _read_global(client, _bearer(GLOBAL_READ), full="true")

        assert settings["DATABASE_URI"] == MASK
        assert settings["BLACKLIST_IP_URLS"] == f"https://feeds.example.com/list.txt https://{MASK}@feeds.example.com/private.txt"

    def test_a_credential_header_name_and_a_free_form_secret_are_masked_like_the_ui_does(self, client, db):
        db.get_config.return_value = {"WHITELIST_HEADER_NAME": "X-Shared-Secret", "SESSIONS_SECRET": "stored-sessions-secret", "WORKER_PROCESSES": "auto"}

        settings = _read_global(client, _bearer(GLOBAL_READ), full="true")

        assert settings == {"WHITELIST_HEADER_NAME": MASK, "SESSIONS_SECRET": MASK, "WORKER_PROCESSES": "auto"}

    def test_plain_settings_are_untouched(self, client):
        settings = _read_global(client, _bearer(GLOBAL_READ), full="true")

        assert settings["LOG_LEVEL"] == "info" and settings["REVERSE_PROXY_HOST_1"] == "http://backend"

    def test_a_multiple_suffix_and_a_service_prefix_do_not_hide_a_secret(self, client, db):
        db.get_config.return_value = {"REDIS_PASSWORD_1": "one", f"{SERVICE}_REDIS_PASSWORD": "two", f"{SERVICE}_REDIS_PASSWORD_2": "three"}

        settings = _read_global(client, _bearer(GLOBAL_READ), full="true")

        assert set(settings.values()) == {MASK}

    def test_the_methods_shape_masks_value_and_default(self, client, db):
        db.get_config.return_value = {"REDIS_PASSWORD": {"value": "stored-redis-secret", "default": "stored-default", "global": True, "method": "ui"}}

        entry = _read_global(client, _bearer(GLOBAL_READ), full="true", methods="true")["REDIS_PASSWORD"]

        assert (entry["value"], entry["default"]) == (MASK, MASK)
        assert entry["method"] == "ui"

    def test_the_non_full_read_is_masked_as_well(self, client, db):
        db.get_config.return_value = {"REDIS_PASSWORD": {"value": "stored-redis-secret", "default": "", "global": True, "method": "ui"}}

        assert _read_global(client, _bearer(GLOBAL_READ))["REDIS_PASSWORD"] == MASK

    def test_the_alias_route_is_masked_too(self, client):
        response = client.get("/global_config", headers=_bearer(GLOBAL_READ), params={"full": "true"})

        assert response.json()["settings"]["REDIS_PASSWORD"] == MASK

    @pytest.mark.parametrize("headers", [ADMIN, _bearer(GLOBAL_READ, GLOBAL_WRITE)], ids=["admin-bearer", "reader-and-writer-biscuit"])
    def test_a_caller_who_may_update_gets_the_stored_values(self, client, headers):
        settings = _read_global(client, headers, full="true")

        assert settings["REDIS_PASSWORD"] == "stored-redis-secret"
        assert settings["BLACKLIST_IP_URLS"].endswith("https://user:stored-pass@feeds.example.com/private.txt")

    def test_the_catalog_is_not_read_for_a_caller_who_may_update(self, client, db):
        _read_global(client, ADMIN, full="true")

        db._db_session.assert_not_called()


class TestServiceRead:
    @pytest.fixture(autouse=True)
    def _service_config(self, db):
        db.get_config.return_value = {
            "SERVER_NAME": {"value": SERVICE, "default": "", "global": False, "method": "api", "template": None},
            "REDIS_PASSWORD": {"value": "inherited-global-secret", "default": "inherited-global-secret", "global": True, "method": "ui", "template": None},
            "CROWDSEC_API_KEY": {"value": "own-service-secret", "default": "global-secret", "global": False, "method": "api", "template": None},
            "LOG_LEVEL": {"value": "debug", "default": "info", "global": False, "method": "api", "template": None},
        }

    def _read(self, client, headers, **params):
        response = client.get(f"/services/{SERVICE}", headers=headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()["config"]

    def test_a_reader_sees_no_secret(self, client):
        config = self._read(client, _bearer(SERVICE_READ), full="true")

        assert config["REDIS_PASSWORD"]["value"] == MASK and config["CROWDSEC_API_KEY"]["value"] == MASK
        assert config["CROWDSEC_API_KEY"]["default"] == MASK
        assert config["LOG_LEVEL"]["value"] == "debug"
        assert "own-service-secret" not in str(config) and "global-secret" not in str(config)

    def test_the_non_full_read_and_the_flat_shape_are_masked_too(self, client):
        config = self._read(client, _bearer(SERVICE_READ), methods="false")

        assert config["CROWDSEC_API_KEY"] == MASK
        assert config["LOG_LEVEL"] == "debug"

    def test_a_service_writer_keeps_its_own_secret_and_loses_the_inherited_one(self, client):
        config = self._read(client, _bearer(SERVICE_READ, SERVICE_WRITE), full="true")

        assert config["CROWDSEC_API_KEY"]["value"] == "own-service-secret"
        # The `default` of an own entry is the GLOBAL value of that setting: global data this caller cannot read elsewhere.
        assert config["CROWDSEC_API_KEY"]["default"] == MASK
        assert config["REDIS_PASSWORD"]["value"] == MASK

    @pytest.mark.parametrize("headers", [ADMIN, _bearer(SERVICE_READ, SERVICE_WRITE, GLOBAL_WRITE)], ids=["admin-bearer", "service-and-global-writer"])
    def test_a_caller_who_may_update_both_gets_everything(self, client, headers):
        config = self._read(client, headers, full="true")

        assert config["REDIS_PASSWORD"]["value"] == "inherited-global-secret"
        assert config["CROWDSEC_API_KEY"]["value"] == "own-service-secret"


class TestAMaskIsNeverStoredBack:
    def test_patch_global_settings_refuses_a_masked_secret(self, client, db):
        response = client.patch("/global_settings", headers=ADMIN, json={"REDIS_PASSWORD": MASK, "LOG_LEVEL": "debug"})

        assert response.status_code == 400
        assert "REDIS_PASSWORD" in response.json()["message"]
        db.save_config.assert_not_called()

    def test_patch_global_settings_refuses_a_masked_url_credential(self, client, db):
        response = client.patch("/global_settings", headers=ADMIN, json={"BLACKLIST_IP_URLS": f"https://{MASK}@feeds.example.com/private.txt"})

        assert response.status_code == 400
        db.save_config.assert_not_called()

    @pytest.mark.parametrize("key", ["WHITELIST_HEADER_NAME", "SESSIONS_SECRET", f"{SERVICE}_WHITELIST_HEADER_NAME", "WEBHOOK_URL"])
    def test_patch_global_settings_refuses_a_masked_header_name_or_free_form_secret(self, client, db, key):
        response = client.patch("/global_settings", headers=ADMIN, json={key: MASK})

        assert response.status_code == 400
        assert key in response.json()["message"]
        db.save_config.assert_not_called()

    def test_the_mask_is_a_legal_value_of_a_setting_that_is_no_secret(self, client, db):
        response = client.patch("/global_settings", headers=ADMIN, json={"LOG_LEVEL": MASK})

        assert response.status_code == 200, response.text
        db.save_config.assert_called_once()

    def test_put_config_refuses_a_masked_secret(self, client, db):
        response = client.put("/global_settings/config", headers=ADMIN, json={"config": {"REDIS_PASSWORD": MASK}, "method": "ui"})

        assert response.status_code == 400
        db.save_config.assert_not_called()

    def test_post_service_refuses_a_masked_secret(self, client, db):
        response = client.post("/services", headers=ADMIN, json={"server_name": "new.example.com", "variables": {"REDIS_PASSWORD": MASK}})

        assert response.status_code == 400
        assert "REDIS_PASSWORD" in response.json()["message"]
        db.save_config.assert_not_called()

    def test_patch_service_refuses_a_masked_secret_before_any_read(self, client, db):
        response = client.patch(f"/services/{SERVICE}", headers=ADMIN, json={"variables": {"CROWDSEC_API_KEY": MASK}})

        assert response.status_code == 400
        db.save_config.assert_not_called()
        db.get_non_default_settings.assert_not_called()

    def test_a_real_value_is_still_written(self, client, db):
        response = client.patch("/global_settings", headers=ADMIN, json={"REDIS_PASSWORD": "a-new-secret"})

        assert response.status_code == 200, response.text
        assert db.save_config.call_args.args[0] == {"REDIS_PASSWORD": "a-new-secret"}


class TestHelpers:
    def test_the_catalog_decides_the_secrets_and_the_extra_ids_are_added(self, db):
        ids = utils_mod.secret_setting_ids(db)

        assert {"REDIS_PASSWORD", "CUSTOM_SSL_KEY_DATA", "API_TOKEN", "DATABASE_URI", "DATABASE_URI_READONLY"} <= ids
        assert "CUSTOM_SSL_CERT_DATA" not in ids  # a `file` that is no key

    @pytest.mark.parametrize(
        "setting_id, setting_type, expected",
        [("X_PASSWORD", "password", True), ("X_SSL_KEY_DATA", "file", True), ("X_CERT", "file", False), ("X", "text", False)],
    )
    def test_is_secret_definition(self, setting_id, setting_type, expected):
        assert utils_mod.is_secret_definition(setting_id, setting_type) is expected


# A setting that is no credential can still hold one inside its value. The Web UI reader mask hides it (`support_common.mask_config`),
# so the API does too, with the same functions, in the value AND the default.
HEADER_LIST = "X-Real-IP $remote_addr;Authorization Bearer stored-bearer-token;X-Api-Key: stored-api-key;Cache-Control no-cache"
MASKED_HEADER_LIST = f"X-Real-IP $remote_addr;Authorization {MASK};X-Api-Key: {MASK};Cache-Control no-cache"
FEED_URL = "https://feeds.example.com/list.txt?token=stored-query-token&format=txt"
MASKED_FEED_URL = f"https://feeds.example.com/list.txt?token={MASK}&format=txt"
DB_LIKE = "postgresql+psycopg://bw:stored-db-password@db.example.com:5432/bw"
MASKED_DB_LIKE = f"postgresql+psycopg://{MASK}@db.example.com:5432/bw"


class TestCredentialsInsideAValue:
    @pytest.fixture(autouse=True)
    def _conf(self, db):
        db.get_config.return_value = {
            "REVERSE_PROXY_HEADERS": HEADER_LIST,
            f"{SERVICE}_REVERSE_PROXY_HEADERS_1": HEADER_LIST,
            "CUSTOM_HEADER": "Set-Cookie: session=stored-cookie",
            "BLACKLIST_IP_URLS": FEED_URL,
            "EXTERNAL_PLUGIN_URLS": DB_LIKE,
            "LOG_LEVEL": "info",
        }

    def test_a_reader_gets_no_credential_header_and_no_url_secret(self, client):
        settings = _read_global(client, _bearer(GLOBAL_READ), full="true")

        assert settings["REVERSE_PROXY_HEADERS"] == MASKED_HEADER_LIST
        assert settings[f"{SERVICE}_REVERSE_PROXY_HEADERS_1"] == MASKED_HEADER_LIST
        assert settings["CUSTOM_HEADER"] == f"Set-Cookie: {MASK}"
        assert settings["BLACKLIST_IP_URLS"] == MASKED_FEED_URL
        assert settings["EXTERNAL_PLUGIN_URLS"] == MASKED_DB_LIKE
        assert settings["LOG_LEVEL"] == "info"
        for stored in ("stored-bearer-token", "stored-api-key", "stored-query-token", "stored-db-password", "stored-cookie"):
            assert stored not in str(settings)

    def test_the_methods_shape_masks_value_and_default(self, client, db):
        db.get_config.return_value = {"REVERSE_PROXY_HEADERS": {"value": HEADER_LIST, "default": HEADER_LIST, "global": True, "method": "ui"}}

        entry = _read_global(client, _bearer(GLOBAL_READ), full="true", methods="true")["REVERSE_PROXY_HEADERS"]

        assert (entry["value"], entry["default"]) == (MASKED_HEADER_LIST, MASKED_HEADER_LIST)
        assert entry["method"] == "ui"

    def test_a_service_read_masks_value_and_default(self, client, db):
        db.get_config.return_value = {
            "REVERSE_PROXY_HEADERS": {"value": HEADER_LIST, "default": HEADER_LIST, "global": False, "method": "api", "template": None},
            "BLACKLIST_IP_URLS": {"value": FEED_URL, "default": FEED_URL, "global": True, "method": "ui", "template": None},
        }

        config = client.get(f"/services/{SERVICE}", headers=_bearer(SERVICE_READ), params={"full": "true"}).json()["config"]

        for key, masked in (("REVERSE_PROXY_HEADERS", MASKED_HEADER_LIST), ("BLACKLIST_IP_URLS", MASKED_FEED_URL)):
            assert (config[key]["value"], config[key]["default"]) == (masked, masked)

    @pytest.mark.parametrize("headers", [ADMIN, _bearer(GLOBAL_READ, GLOBAL_WRITE)], ids=["admin-bearer", "reader-and-writer-biscuit"])
    def test_a_caller_who_may_update_sees_everything(self, client, headers):
        settings = _read_global(client, headers, full="true")

        assert settings["REVERSE_PROXY_HEADERS"] == HEADER_LIST
        assert settings["BLACKLIST_IP_URLS"] == FEED_URL
        assert settings["EXTERNAL_PLUGIN_URLS"] == DB_LIKE

    def test_what_is_no_credential_is_untouched(self, client, db):
        db.get_config.return_value = {
            "REVERSE_PROXY_HEADERS": "X-Real-IP $remote_addr;Access-Control-Allow-Headers Authorization",
            "BLACKLIST_IP_URLS": "https://feeds.example.com/list.txt?format=txt&page=2",
            "LOG_LEVEL": "info",
        }

        assert _read_global(client, _bearer(GLOBAL_READ), full="true") == db.get_config.return_value

    @pytest.mark.parametrize(
        "key, value",
        [
            ("REVERSE_PROXY_HEADERS", MASKED_HEADER_LIST),
            ("REVERSE_PROXY_HEADERS_1", f"X-Real-IP $remote_addr;Authorization {MASK}"),
            (f"{SERVICE}_REVERSE_PROXY_HEADERS", f"X-Api-Key: {MASK}"),
            ("CUSTOM_HEADER", f"Set-Cookie: {MASK}"),
            ("BLACKLIST_IP_URLS", MASKED_FEED_URL),
            ("BLACKLIST_IP_URLS", f"https://feeds.example.com/list.txt https://{MASK}@feeds.example.com/p.txt"),
            ("EXTERNAL_PLUGIN_URLS", MASKED_DB_LIKE),
            ("REVERSE_PROXY_HOST_1", f"http://backend/api?access_token={MASK}"),
        ],
        ids=lambda value: value if len(value) < 40 else None,
    )
    def test_a_value_that_still_carries_a_mask_is_refused_on_write_back(self, client, db, key, value):
        response = client.patch("/global_settings", headers=ADMIN, json={key: value})

        assert response.status_code == 400, response.text
        assert key in response.json()["message"]
        db.save_config.assert_not_called()

    @pytest.mark.parametrize(
        "key, value",
        [
            ("REVERSE_PROXY_HEADERS", f"X-Real-IP {MASK};Authorization Bearer a-real-token"),  # the mask in a header that holds no credential
            ("BLACKLIST_IP_URLS", f"https://feeds.example.com/list.txt?format={MASK}"),  # a parameter that holds no credential
            ("LOG_LEVEL", MASK),
        ],
    )
    def test_the_mask_where_no_credential_goes_is_a_legal_value(self, client, db, key, value):
        response = client.patch("/global_settings", headers=ADMIN, json={key: value})

        assert response.status_code == 200, response.text
        db.save_config.assert_called_once()

    def test_a_service_write_refuses_a_masked_header_too(self, client, db):
        response = client.post("/services", headers=ADMIN, json={"server_name": "new.example.com", "variables": {"REVERSE_PROXY_HEADERS": MASKED_HEADER_LIST}})

        assert response.status_code == 400
        db.save_config.assert_not_called()
