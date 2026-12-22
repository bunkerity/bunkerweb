"""Two edges of the antibot save gate: a rename, and setting-level (RAW editor) drafts.

The gate refuses a save only when the service's effective antibot settings DIFFER from the stored ones, and
it judges what the save will actually APPLY. So:

* renaming a service never refuses it for a setting it did not touch (the UI saves a rename through
  ``PUT /global_settings/config`` with the new name only; ``PATCH /services/{id}`` carries both names);
* a value written to a row kept as a setting draft is not applied (``save_config`` skips a drafted row a
  save does not address), so it neither completes a provider nor breaks one.
"""

import pytest

import schemas  # type: ignore
import test_global_settings_validation as gs
import test_services_validation as sv
from antibot_gate_db import make_db as fake_db

OLD = "old.example.com"
NEW = "new.example.com"
KEYS = {"ANTIBOT_HCAPTCHA_SITEKEY": "site", "ANTIBOT_HCAPTCHA_SECRET": "secret"}


def prefixed(service, values):
    return {f"{service}_{key}": value for key, value in values.items()}


def make_db(live, drafted=None):
    return fake_db(live, drafted=drafted)


@pytest.fixture
def install(monkeypatch):
    def _install(live, drafted=None):
        db = make_db(live, drafted)
        monkeypatch.setattr(sv.ROUTER, "get_db", lambda: db)
        monkeypatch.setattr(gs.ROUTER, "get_db", lambda: db)
        return db

    return _install


def refused(response, *services):
    assert response.status_code == 400, response.content
    assert "HCAPTCHA" in response.content["message"]
    for service in services:
        assert service in response.content["message"]


def update(service, **kwargs):
    return sv.ROUTER.update_service(service, schemas.ServiceUpdateRequest(**kwargs))


def put(config, draft_settings=None):
    return gs.ROUTER.save_config(schemas.SaveConfigRequest(config=config, method="ui", draft_settings=draft_settings), gs.BASIC_ADMIN)


INCOMPLETE = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha"})}
COMPLETE = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", **KEYS})}


def renamed(stored):
    """What the UI posts for a rename: the roster and every prefixed key under the NEW name, the old name gone."""
    return {
        "SERVER_NAME": NEW,
        **{(NEW + key[len(OLD) :] if key.startswith(OLD + "_") else key): value for key, value in stored.items() if key != "SERVER_NAME"},
    }


# --- rename: PATCH /services/{id} -------------------------------------------------------


def test_patch_rename_of_an_already_incomplete_service_saves(install):
    install(INCOMPLETE)
    assert update(OLD, server_name=NEW).status_code == 200


def test_patch_rename_of_a_complete_service_saves(install):
    install(COMPLETE)
    assert update(OLD, server_name=NEW).status_code == 200


def test_patch_rename_that_clears_a_key_is_refused(install):
    install(COMPLETE)
    refused(update(OLD, server_name=NEW, variables={"ANTIBOT_HCAPTCHA_SITEKEY": ""}), NEW)


def test_patch_rename_that_selects_a_provider_without_keys_is_refused(install):
    install({"SERVER_NAME": OLD})
    refused(update(OLD, server_name=NEW, variables={"USE_ANTIBOT": "hcaptcha"}), NEW)


def test_patch_rename_that_changes_the_provider_of_an_incomplete_service_is_refused(install):
    install(INCOMPLETE)
    response = update(OLD, server_name=NEW, variables={"USE_ANTIBOT": "turnstile"})
    assert response.status_code == 400 and "TURNSTILE" in response.content["message"]


# --- rename: PUT /global_settings/config (the Web UI) -----------------------------------


def test_put_rename_of_an_already_incomplete_service_saves(install):
    install(INCOMPLETE)
    assert put(renamed(INCOMPLETE)).status_code == 200


def test_put_rename_of_a_complete_service_saves(install):
    install(COMPLETE)
    assert put(renamed(COMPLETE)).status_code == 200


def test_put_rename_that_clears_a_key_is_refused(install):
    install(COMPLETE)
    config = renamed(COMPLETE)
    del config[f"{NEW}_ANTIBOT_HCAPTCHA_SITEKEY"]
    refused(put(config), NEW)


def test_put_rename_that_changes_the_provider_of_an_incomplete_service_is_refused(install):
    install(INCOMPLETE)
    config = renamed(INCOMPLETE)
    config[f"{NEW}_USE_ANTIBOT"] = "turnstile"
    response = put(config)
    assert response.status_code == 400 and "TURNSTILE" in response.content["message"]


def test_put_new_incomplete_service_next_to_the_old_one_is_not_a_rename(install):
    """The old service is still in the roster: this is a creation, judged as new."""
    install(INCOMPLETE)
    config = {**INCOMPLETE, "SERVER_NAME": f"{OLD} {NEW}", **prefixed(NEW, {"SERVER_NAME": NEW, "USE_ANTIBOT": "hcaptcha"})}
    refused(put(config), NEW)


def test_put_rename_when_a_global_key_changed_with_it_is_judged_on_the_new_effective_settings(install):
    """A global provider key removed in the same save breaks the inherited configuration: refused."""
    stored = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha"}), **KEYS}
    install(stored)
    config = renamed(stored)
    del config["ANTIBOT_HCAPTCHA_SITEKEY"]
    refused(put(config), NEW)


# --- unchanged incomplete service keeps saving, on every path ---------------------------


def test_patch_global_rewriting_the_stored_value_of_an_incomplete_service_saves(install):
    install({"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY": "site"})
    assert gs.ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"ANTIBOT_HCAPTCHA_SITEKEY": "site"})).status_code == 200


def test_patch_global_that_removes_a_key_from_a_complete_service_is_refused(install):
    install({"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", **KEYS})
    refused(gs.ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"ANTIBOT_HCAPTCHA_SECRET": ""})), OLD)


# --- setting-level drafts ---------------------------------------------------------------


def test_a_retained_draft_is_not_part_of_the_stored_side_of_the_comparison(install):
    """The stored snapshot never holds setting drafts, so activating one is a change and is judged."""
    install({"SERVER_NAME": OLD}, drafted={f"{OLD}_USE_ANTIBOT": "hcaptcha"})
    config = {"SERVER_NAME": OLD, f"{OLD}_SERVER_NAME": OLD, f"{OLD}_USE_ANTIBOT": "hcaptcha"}
    refused(put(config, {f"{OLD}_USE_ANTIBOT": False}), OLD)


def test_put_value_for_an_unaddressed_drafted_row_is_not_applied(install):
    """``save_config`` skips a drafted row the draft map does not name: the payload value never goes live."""
    install({"SERVER_NAME": OLD}, drafted={f"{OLD}_USE_ANTIBOT": "no"})
    config = {"SERVER_NAME": OLD, f"{OLD}_SERVER_NAME": OLD, f"{OLD}_USE_ANTIBOT": "hcaptcha"}
    assert put(config).status_code == 200


def test_put_drafted_key_that_would_complete_a_provider_does_not_hide_the_gap(install):
    install({"SERVER_NAME": OLD}, drafted={f"{OLD}_ANTIBOT_HCAPTCHA_SECRET": "old-secret"})
    config = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", **KEYS})}
    refused(put(config), OLD)


def test_put_key_marked_as_a_draft_is_not_applied(install):
    install({"SERVER_NAME": OLD})
    config = {"SERVER_NAME": OLD, f"{OLD}_USE_ANTIBOT": "hcaptcha"}
    assert put(config, {f"{OLD}_USE_ANTIBOT": True}).status_code == 200


def test_put_marking_a_live_key_as_a_draft_is_a_change(install):
    install(COMPLETE)
    config = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", **KEYS})}
    refused(put(config, {f"{OLD}_ANTIBOT_HCAPTCHA_SECRET": True}), OLD)


def test_put_activating_a_draft_applies_its_value(install):
    install(
        {"SERVER_NAME": OLD, **prefixed(OLD, {"USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY": "site"})}, drafted={f"{OLD}_ANTIBOT_HCAPTCHA_SECRET": "s"}
    )
    config = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", **KEYS})}
    assert put(config, {f"{OLD}_ANTIBOT_HCAPTCHA_SECRET": False}).status_code == 200


def test_put_null_draft_state_on_a_live_row_keeps_the_stored_value(install):
    """``null`` on a live row is "leave it alone": the posted value is not written, the live one stays."""
    install(COMPLETE)
    config = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", **KEYS, "ANTIBOT_HCAPTCHA_SITEKEY": ""})}
    assert put(config, {f"{OLD}_ANTIBOT_HCAPTCHA_SITEKEY": None}).status_code == 200


def test_put_live_row_named_in_the_draft_map_but_absent_from_the_payload_is_kept(install):
    """Cleanup never deletes a row the draft map names, so it stays applied."""
    install(COMPLETE)
    config = {"SERVER_NAME": OLD, **prefixed(OLD, {"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SECRET": "secret"})}
    assert put(config, {f"{OLD}_ANTIBOT_HCAPTCHA_SITEKEY": None}).status_code == 200


def test_patch_service_variable_for_a_drafted_row_is_not_applied(install):
    install({"SERVER_NAME": OLD}, drafted={f"{OLD}_USE_ANTIBOT": "no"})
    assert update(OLD, variables={"USE_ANTIBOT": "hcaptcha"}).status_code == 200


def test_patch_service_drafted_key_does_not_complete_a_provider(install):
    install({"SERVER_NAME": OLD}, drafted={f"{OLD}_ANTIBOT_HCAPTCHA_SECRET": "old-secret"})
    refused(update(OLD, variables={"USE_ANTIBOT": "hcaptcha", **KEYS}), OLD)


def test_patch_global_value_for_a_drafted_row_is_not_applied(install):
    install({"SERVER_NAME": OLD}, drafted={"USE_ANTIBOT": "no"})
    assert gs.ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "hcaptcha"})).status_code == 200


def test_patch_global_drafted_key_does_not_complete_a_provider(install):
    install({"SERVER_NAME": OLD, "USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY": "site"}, drafted={"ANTIBOT_HCAPTCHA_SECRET": "old"})
    # The save writes nothing for the drafted secret, so the provider keeps lacking it: nothing changed, it keeps saving.
    assert gs.ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"ANTIBOT_HCAPTCHA_SECRET": "secret"})).status_code == 200
