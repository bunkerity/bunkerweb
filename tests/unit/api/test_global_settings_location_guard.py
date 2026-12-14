"""PATCH global settings through the router and a real database."""

import pytest

from fixtures.seed import add_global_value, add_service, add_service_setting, add_setting, seed_minimal
from test_global_settings_validation import ROUTER, schemas


@pytest.mark.parametrize("service_template", ["own", ""], ids=["own-list", "empty-list"])
@pytest.mark.parametrize("family", ["reverse proxy", "redirect"])
def test_global_template_patch_refuses_a_claim_on_an_attached_path(api_db, monkeypatch, service_template, family):
    service = "site.example.com"
    seed_minimal(api_db)
    add_global_value(api_db, setting_id="MULTISITE", value="yes")
    add_service(api_db, service)
    assert api_db.create_template("own", name="own", settings={"SECURITY_MODE": "detect"}, steps=[{"title": "Own", "settings": ["SECURITY_MODE"]}]) == ""
    add_service_setting(api_db, service_id=service, setting_id="USE_TEMPLATE", value=service_template)
    if family == "reverse proxy":
        add_setting(api_db, "REVERSE_PROXY_HOST", context="multisite", multiple="reverse-proxy")
        settings = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST_1": "http://backend:8080", "REVERSE_PROXY_URL_1": "/taken"}
    else:
        add_setting(api_db, "REDIRECT_TO", context="multisite", multiple="redirect")
        add_setting(api_db, "REDIRECT_FROM", context="multisite", multiple="redirect", default="/")
        settings = {"REDIRECT_TO_1": "https://elsewhere.example.com", "REDIRECT_FROM_1": "/taken"}
    assert api_db.create_template("global", name="global", settings=settings, steps=[{"title": "Global", "settings": list(settings)}]) == ""
    pool, error = api_db.create_upstream(name="backend", servers=[{"host": "10.0.0.1:8080"}])
    assert error == ""
    assert api_db.attach_upstream(pool, service, match_path="/taken") == ""
    monkeypatch.setattr(ROUTER, "get_db", lambda: api_db)

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_TEMPLATE": "global"}))

    assert response.status_code == 500
    assert response.content["message"] == (
        f"Cannot save these {family} settings: {service} already serves /taken through an attached resource. "
        f"Detach it from {service}, or use a different path here."
    )
    assert not api_db.get_config(methods=False)["USE_TEMPLATE"]


def test_global_template_patch_rolls_back_a_mode_change_that_activates_an_attachment(api_db, monkeypatch):
    service = "app1.example.com"
    seed_minimal(api_db)
    add_global_value(api_db, setting_id="SERVER_NAME", value=f"{service} alias.example.com")
    add_setting(api_db, "REVERSE_PROXY_HOST", context="multisite", multiple="reverse-proxy")
    settings = {"MULTISITE": "yes", "USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://backend:8080", "REVERSE_PROXY_URL": "/taken"}
    assert api_db.create_template("global", name="global", settings=settings, steps=[{"title": "Global", "settings": list(settings)}]) == ""
    pool, error = api_db.create_upstream(name="backend", servers=[{"host": "10.0.0.1:8080"}])
    assert error == ""
    assert api_db.attach_upstream(pool, service, match_path="/taken") == ""
    monkeypatch.setattr(ROUTER, "get_db", lambda: api_db)
    before = api_db.get_config(methods=True)
    assert before["MULTISITE"]["value"] == "no"

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_TEMPLATE": "global", "SECURITY_MODE": "detect"}))

    assert response.status_code == 500
    assert response.content["message"] == (
        f"Cannot save these reverse proxy settings: {service} already serves /taken through an attached resource. "
        f"Detach it from {service}, or use a different path here."
    )
    assert api_db.get_config(methods=True) == before
