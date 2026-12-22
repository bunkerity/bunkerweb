"""A service cannot take an id whose settings prefix collides with another service's, whatever the path.

Multisite settings are stored as ``<service>_<SETTING>``: with services ``app`` and ``app_api`` the keys of one read as keys of
the other, so each would run with the other's security settings and no error. ``POST /services`` refused such an id; the
rename branch of ``PATCH /services/{id}`` and the whole-roster ``PUT /global_settings/config`` (what the Web UI rename and
autoconf save through) did not.
"""

from unittest.mock import Mock

import pytest

import schemas  # type: ignore
import test_global_settings_validation as gs
import test_services_validation as sv

OTHER = "other.example.com"


def make_db(roster):
    db = Mock()
    live = {"SERVER_NAME": " ".join(roster), **{f"{name}_SERVER_NAME": name for name in roster}}
    db.get_non_default_settings.side_effect = lambda methods=False, **_kwargs: (
        {key: {"value": value} for key, value in live.items()} if methods else dict(live)
    )
    db.get_config.return_value = {}
    db.get_template_settings.return_value = {}
    db.save_config.return_value = set()
    db.unknown_template_layers.return_value = []
    db.is_valid_setting.return_value = (True, "")
    db.get_config_token.return_value = "t"
    db.get_services.return_value = []
    db._methods_are_compatible = lambda *_a: True
    return db


@pytest.fixture
def install(monkeypatch):
    def _install(*roster):
        db = make_db(roster)
        monkeypatch.setattr(sv.ROUTER, "get_db", lambda: db)
        monkeypatch.setattr(gs.ROUTER, "get_db", lambda: db)
        return db

    return _install


def patch_rename(service, new_name):
    return sv.ROUTER.update_service(service, schemas.ServiceUpdateRequest(server_name=new_name))


def put_roster(roster, request=gs.BASIC_ADMIN, method="ui"):
    config = {"SERVER_NAME": " ".join(roster), **{f"{name}_SERVER_NAME": name for name in roster}}
    return gs.ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method), request)


def refused(response, name, other):
    assert response.status_code == 400, response.content
    assert response.content["message"] == f"Service IDs {name} and {other} share a settings prefix"


# --- PATCH /services/{id}: the rename branch --------------------------------------------------------


def test_patch_rename_onto_an_id_that_extends_an_existing_one_is_refused(install):
    db = install("pre", OTHER)
    refused(patch_rename(OTHER, "pre_api"), "pre_api", "pre")
    db.save_config.assert_not_called()


def test_patch_rename_onto_an_id_that_an_existing_one_extends_is_refused(install):
    db = install("pre_api", OTHER)
    refused(patch_rename(OTHER, "pre"), "pre", "pre_api")
    db.save_config.assert_not_called()


def test_patch_rename_gives_the_refusal_post_gives(install):
    install("pre", OTHER)
    post = sv.ROUTER.create_service(schemas.ServiceCreateRequest(server_name="pre_api"))
    assert patch_rename(OTHER, "pre_api").content == post.content


def test_patch_rename_to_an_unrelated_id_saves(install):
    db = install("pre", OTHER)
    assert patch_rename(OTHER, "fresh.example.com").status_code == 200
    db.save_config.assert_called_once()


def test_patch_rename_may_extend_its_own_old_id(install):
    """The renamed service leaves under its old id: it cannot collide with itself."""
    install("pre", OTHER)
    assert patch_rename("pre", "pre_api").status_code == 200


def test_patch_rename_is_not_blocked_by_a_pair_that_already_clashes(install):
    """Only the new id is judged: two legacy siblings must not block an unrelated rename."""
    install("pre", "pre_api", OTHER)
    assert patch_rename(OTHER, "fresh.example.com").status_code == 200
    assert patch_rename("pre_api", "fresh.example.com").status_code == 200


def test_patch_rename_onto_the_reserved_id_keeps_its_own_refusal(install):
    install("pre", OTHER)
    assert patch_rename(OTHER, "default-server").status_code == 403


# --- PUT /global_settings/config: the Web UI rename and the config save -----------------------------


def test_put_rename_onto_an_id_that_extends_an_existing_one_is_refused(install):
    db = install("pre", OTHER)
    refused(put_roster(["pre", "pre_api"]), "pre_api", "pre")
    db.save_config.assert_not_called()


def test_put_rename_onto_an_id_that_an_existing_one_extends_is_refused(install):
    db = install("pre_api", OTHER)
    refused(put_roster(["pre_api", "pre"]), "pre", "pre_api")
    db.save_config.assert_not_called()


def test_put_new_service_next_to_one_it_shares_a_prefix_with_is_refused(install):
    install("pre")
    refused(put_roster(["pre", "pre_api"]), "pre_api", "pre")


def test_put_rename_to_an_unrelated_id_saves(install):
    install("pre", OTHER)
    assert put_roster(["pre", "fresh.example.com"]).status_code == 200


def test_put_saving_a_pair_that_already_clashes_is_not_refused(install):
    """The roster is judged for ids it adds: an unrelated save of a legacy pair keeps working."""
    install("pre", "pre_api")
    assert put_roster(["pre", "pre_api"]).status_code == 200


def test_put_from_autoconf_logs_the_clash_and_saves(install, monkeypatch):
    """Same split as the http-01 and antibot gates: autoconf's payload is the whole fleet, one bad label must not refuse it."""
    db = install("pre")
    logger = Mock()
    monkeypatch.setattr(gs.ROUTER, "LOGGER", logger)
    assert put_roster(["pre", "pre_api"], gs.SHARED_BEARER, "autoconf").status_code == 200
    assert "share a settings prefix" in logger.error.call_args.args[0]
    db.save_config.assert_called_once()


def test_put_from_a_delegated_caller_naming_autoconf_is_refused(install):
    install("pre")
    refused(put_roster(["pre", "pre_api"], gs.BASIC_ADMIN, "autoconf"), "pre_api", "pre")


def test_put_of_two_new_clashing_services_names_the_pair_once(install):
    install(OTHER)
    response = put_roster(["pre", "pre_api"])
    assert response.status_code == 400
    assert response.content["message"].count("share a settings prefix") == 1


def test_the_shared_guard_judges_both_orders_and_only_added_ids():
    from service_prefix import new_service_prefix_conflicts, service_prefix_conflict  # type: ignore

    assert service_prefix_conflict("app_api", ["app"]) == "app"
    assert service_prefix_conflict("app", ["app_api"]) == "app_api"
    assert service_prefix_conflict("app", ["app", "application"]) is None
    assert new_service_prefix_conflicts(["app", "app_api"], ["app", "app_api"]) == {}
    assert new_service_prefix_conflicts(["app"], ["app", "app_api"]) == {"app_api": "app"}
