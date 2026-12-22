"""Every API save path refuses a challenge provider selected without the settings it needs.

The Web UI (Easy, Compose and Raw modes) saves through ``PUT /global_settings/config``; the REST API through
``POST``/``PATCH /services`` and ``PATCH /global_settings``. Left open, a service saves with ``USE_ANTIBOT=hcaptcha``
and no keys and then answers 403 to every visitor (``antibot.lua`` denies an incomplete provider).
"""

from unittest.mock import Mock

import pytest

import schemas  # type: ignore
import test_global_settings_validation as gs
import test_services_validation as sv
from antibot_gate_db import make_db as fake_db

SERVICE = "app.example.com"
KEYS = {"ANTIBOT_HCAPTCHA_SITEKEY": "site", "ANTIBOT_HCAPTCHA_SECRET": "secret"}


def make_db(stored, templates=None):
    return fake_db(stored, templates=templates)


@pytest.fixture
def services_db(monkeypatch):
    db = make_db({"SERVER_NAME": SERVICE})
    monkeypatch.setattr(sv.ROUTER, "get_db", lambda: db)
    return db


@pytest.fixture
def global_db(monkeypatch):
    db = make_db({"SERVER_NAME": SERVICE})
    monkeypatch.setattr(gs.ROUTER, "get_db", lambda: db)
    return db


def refused(response):
    assert response.status_code == 400, response.content
    assert "HCAPTCHA" in response.content["message"] and "ANTIBOT_HCAPTCHA_SITEKEY" in response.content["message"]
    assert "secret" not in response.content["message"]


# --- POST / PATCH /services -----------------------------------------------------------


def test_create_service_without_provider_keys_is_refused(services_db):
    refused(sv.ROUTER.create_service(schemas.ServiceCreateRequest(server_name="new.example.com", variables={"USE_ANTIBOT": "hcaptcha"})))
    services_db.save_config.assert_not_called()


def test_create_service_with_provider_keys_saves(services_db):
    response = sv.ROUTER.create_service(schemas.ServiceCreateRequest(server_name="new.example.com", variables={"USE_ANTIBOT": "hcaptcha", **KEYS}))
    assert response.status_code == 200


def test_create_draft_service_without_keys_saves(services_db):
    response = sv.ROUTER.create_service(schemas.ServiceCreateRequest(server_name="new.example.com", is_draft=True, variables={"USE_ANTIBOT": "hcaptcha"}))
    assert response.status_code == 200


def test_create_service_inherits_the_global_keys(services_db):
    services_db.set_stored({"SERVER_NAME": SERVICE, **KEYS})
    response = sv.ROUTER.create_service(schemas.ServiceCreateRequest(server_name="new.example.com", variables={"USE_ANTIBOT": "hcaptcha"}))
    assert response.status_code == 200


def test_create_service_with_a_template_carrying_the_keys_saves(services_db):
    services_db.get_template_settings.side_effect = lambda template: {"USE_ANTIBOT": "hcaptcha", **KEYS} if template == "captcha" else {}
    response = sv.ROUTER.create_service(schemas.ServiceCreateRequest(server_name="new.example.com", variables={"USE_TEMPLATE": "captcha"}))
    assert response.status_code == 200


def test_create_service_with_a_template_selecting_a_provider_without_keys_is_refused(services_db):
    services_db.get_template_settings.side_effect = lambda template: {"USE_ANTIBOT": "hcaptcha"} if template == "captcha" else {}
    refused(sv.ROUTER.create_service(schemas.ServiceCreateRequest(server_name="new.example.com", variables={"USE_TEMPLATE": "captcha"})))


def test_patch_service_selecting_a_provider_without_keys_is_refused(services_db):
    refused(sv.ROUTER.update_service(SERVICE, schemas.ServiceUpdateRequest(variables={"USE_ANTIBOT": "hcaptcha"})))
    services_db.save_config.assert_not_called()


def test_patch_service_clearing_a_key_is_refused(services_db):
    services_db.set_stored(
        {
            "SERVER_NAME": SERVICE,
            f"{SERVICE}_USE_ANTIBOT": "hcaptcha",
            **{f"{SERVICE}_{k}": v for k, v in KEYS.items()},
        }
    )
    refused(sv.ROUTER.update_service(SERVICE, schemas.ServiceUpdateRequest(variables={"ANTIBOT_HCAPTCHA_SITEKEY": ""})))


def test_patch_of_an_already_incomplete_service_that_leaves_antibot_alone_saves(services_db):
    """An existing configuration must keep saving (settings compatibility)."""
    services_db.set_stored({"SERVER_NAME": SERVICE, f"{SERVICE}_USE_ANTIBOT": "hcaptcha"})
    response = sv.ROUTER.update_service(SERVICE, schemas.ServiceUpdateRequest(variables={"USE_GZIP": "no"}))
    assert response.status_code == 200


def test_convert_incomplete_draft_online_is_refused_and_complete_one_is_not(services_db):
    stored = {"SERVER_NAME": SERVICE, f"{SERVICE}_IS_DRAFT": "yes", f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}
    services_db.set_stored(stored)
    refused(sv.ROUTER.convert_service(SERVICE, convert_to="online"))
    services_db.save_config.assert_not_called()

    services_db.set_stored({**stored, **{f"{SERVICE}_{k}": v for k, v in KEYS.items()}})
    assert sv.ROUTER.convert_service(SERVICE, convert_to="online").status_code == 200


# --- PUT /global_settings/config (Web UI: Easy, Compose, Raw; autoconf) -----------------


def put(db, config, request=None, method="ui"):
    return gs.ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method), request or gs.BASIC_ADMIN)


def test_put_config_with_an_incomplete_service_is_refused(global_db):
    refused(put(global_db, {"SERVER_NAME": SERVICE, f"{SERVICE}_SERVER_NAME": SERVICE, f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}))
    global_db.save_config.assert_not_called()


def test_put_config_with_a_global_provider_and_no_keys_is_refused(global_db):
    refused(put(global_db, {"SERVER_NAME": SERVICE, "USE_ANTIBOT": "hcaptcha"}))


def test_put_config_with_a_complete_provider_saves(global_db):
    config = {"SERVER_NAME": SERVICE, f"{SERVICE}_USE_ANTIBOT": "hcaptcha", **{f"{SERVICE}_{k}": v for k, v in KEYS.items()}}
    assert put(global_db, config).status_code == 200


def test_put_config_keeps_saving_an_unchanged_incomplete_service(global_db):
    stored = {"SERVER_NAME": SERVICE, f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}
    global_db.set_stored(stored)
    assert put(global_db, {**stored, f"{SERVICE}_USE_GZIP": "no"}).status_code == 200


def test_put_config_incomplete_draft_service_saves(global_db):
    config = {"SERVER_NAME": SERVICE, f"{SERVICE}_IS_DRAFT": "yes", f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}
    assert put(global_db, config).status_code == 200


def test_put_config_from_autoconf_is_logged_and_saved(global_db, monkeypatch):
    logger = Mock()
    monkeypatch.setattr(gs.ROUTER, "LOGGER", logger)
    response = put(global_db, {"SERVER_NAME": SERVICE, f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}, gs.SHARED_BEARER, "autoconf")
    assert response.status_code == 200
    assert any("HCAPTCHA" in str(call) for call in logger.error.call_args_list)


# --- PATCH /global_settings ------------------------------------------------------------


def test_patch_global_provider_without_keys_is_refused(global_db):
    refused(gs.ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "hcaptcha"})))
    global_db.save_config.assert_not_called()


def test_patch_global_provider_with_keys_saves(global_db):
    assert gs.ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "hcaptcha", **KEYS})).status_code == 200


def test_put_config_ignores_a_setting_kept_as_a_draft(global_db):
    config = {"SERVER_NAME": SERVICE, f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}
    request = schemas.SaveConfigRequest(config=config, method="ui", draft_settings={f"{SERVICE}_USE_ANTIBOT": True})
    assert gs.ROUTER.save_config(request, gs.BASIC_ADMIN).status_code == 200
