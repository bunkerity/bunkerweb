"""The antibot save gate and GLOBAL provider keys the save removes, on a real database.

``PUT /global_settings/config`` carries the complete desired state: ``Database.save_config`` deletes every
editable global row the payload no longer names. The gate must therefore judge the configuration WITHOUT the
stored global rows that cleanup will delete. It used to inherit from ``get_config(global_only=True)``, which
returns the STORED global values, so a save that dropped ``ANTIBOT_HCAPTCHA_SITEKEY`` looked complete, passed,
and left a service with ``USE_ANTIBOT=hcaptcha`` that ``antibot.lua`` denies for every visitor.

These tests run the real routers against a real SQLite database. A mock of ``get_config`` returns declared
defaults only and cannot see the stored layer (the earlier edge tests could not).
"""

import pytest

import schemas  # type: ignore
import test_global_settings_validation as gs
import test_services_validation as sv
from fixtures.seed import make_core_plugin, make_general_settings, session
from model import Global_values

pytestmark = pytest.mark.slow

APP = "app.example.com"
OTHER = "other.example.com"
GLOBAL_KEYS = {"ANTIBOT_HCAPTCHA_SITEKEY": "site", "ANTIBOT_HCAPTCHA_SECRET": "secret"}


def _antibot_settings():
    def setting(name, default):
        return {"id": name.lower().replace("_", "-"), "context": "multisite", "default": default, "help": "h", "label": "L", "regex": "^.*$", "type": "text"}

    return {name: setting(name, default) for name, default in (("USE_ANTIBOT", "no"), ("ANTIBOT_HCAPTCHA_SITEKEY", ""), ("ANTIBOT_HCAPTCHA_SECRET", ""))}


def _general():
    return make_general_settings() | {
        "IS_DRAFT": {"id": "is-draft", "context": "multisite", "default": "no", "help": "h", "label": "D", "regex": "^(yes|no)$", "type": "check"},
        "USE_TEMPLATE": {
            "id": "use-template",
            "context": "multisite",
            "default": "",
            "help": "h",
            "label": "T",
            "regex": "^.*$",
            "type": "multivalue",
            "separator": " ",
        },
    }


@pytest.fixture
def seeded(db, monkeypatch):
    db.init_tables([_general(), make_core_plugin("antibot", settings=_antibot_settings())])
    db.initialize_db("1.7.0", "Docker")
    assert db.create_template("keys", name="Keys", settings=GLOBAL_KEYS, steps=[{"title": "S", "settings": list(GLOBAL_KEYS)}]) == ""
    for module in (gs.ROUTER, sv.ROUTER):
        monkeypatch.setattr(module, "get_db", lambda: db)
    return db


def _service(name, **extra):
    return {f"{name}_SERVER_NAME": name, **{f"{name}_{key}": value for key, value in extra.items()}}


def _config(*services, **globals_):
    """The complete desired state: MULTISITE, the roster, the global keys and one entry per service."""
    config = {"MULTISITE": "yes", "SERVER_NAME": " ".join(name for name, _ in services), **globals_}
    for name, extra in services:
        config.update(_service(name, **extra))
    return config


def _store(db, config, method="ui"):
    """Write ``config`` straight to the database, bypassing the routers, so a test can start from any state."""
    assert isinstance(db.save_config(config, method), set)


def _stored_globals(db):
    with session(db) as s:
        return {row.setting_id: (row.value, row.method) for row in s.query(Global_values).all()}


def _put(config, method="ui", draft_settings=None):
    return gs.ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method, draft_settings=draft_settings), gs.BASIC_ADMIN)


def _patch_global(values):
    return gs.ROUTER.update_global_settings(schemas.GlobalSettingsUpdate(values))


def _patch_service(service, variables):
    return sv.ROUTER.update_service(service, schemas.ServiceUpdateRequest(variables=variables))


def _refused(response, service=APP):
    assert response.status_code == 400, response.content
    assert service in response.content["message"] and "HCAPTCHA" in response.content["message"], response.content


def _hcaptcha_app(db, **globals_):
    _store(db, _config((APP, {"USE_ANTIBOT": "hcaptcha"}), **globals_))


# --- the defect: a save removes a stored global key the service inherits -----------------


@pytest.mark.parametrize("dropped", sorted(GLOBAL_KEYS))
def test_put_that_drops_a_stored_global_key_a_service_inherits_is_refused(seeded, dropped):
    _hcaptcha_app(seeded, **GLOBAL_KEYS)
    kept = {key: value for key, value in GLOBAL_KEYS.items() if key != dropped}

    _refused(_put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}), **kept)))


def test_a_refused_put_leaves_the_stored_key_where_it_was(seeded):
    _hcaptcha_app(seeded, **GLOBAL_KEYS)
    before = _stored_globals(seeded)

    _refused(_put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}), ANTIBOT_HCAPTCHA_SECRET="secret")))

    assert _stored_globals(seeded) == before
    assert before["ANTIBOT_HCAPTCHA_SITEKEY"][0] == "site"


def test_put_that_drops_both_global_keys_and_the_provider_stays_refused(seeded):
    _hcaptcha_app(seeded, **GLOBAL_KEYS)

    _refused(_put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}))))


# --- controls: what must keep saving -----------------------------------------------------


def test_put_that_keeps_the_global_keys_saves(seeded):
    _hcaptcha_app(seeded, **GLOBAL_KEYS)

    assert _put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}), **GLOBAL_KEYS)).status_code == 200
    assert _stored_globals(seeded)["ANTIBOT_HCAPTCHA_SITEKEY"][0] == "site"


def test_put_that_moves_the_keys_to_the_service_saves(seeded):
    """The service's own keys complete the provider, so the global ones are free to go."""
    _hcaptcha_app(seeded, **GLOBAL_KEYS)
    own = {"USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY": "mine", "ANTIBOT_HCAPTCHA_SECRET": "mine-secret"}

    assert _put(_config((APP, own))).status_code == 200


def test_put_on_an_already_incomplete_configuration_saves(seeded):
    _hcaptcha_app(seeded)

    assert _put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}))).status_code == 200


def test_put_dropping_a_global_key_of_a_draft_service_saves(seeded):
    """A draft is not served, so what it lacks was never judged."""
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha", "IS_DRAFT": "yes"}), **GLOBAL_KEYS))

    assert _put(_config((APP, {"USE_ANTIBOT": "hcaptcha", "IS_DRAFT": "yes"}))).status_code == 200


def test_put_dropping_global_keys_when_a_template_supplies_them_saves(seeded):
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha", "USE_TEMPLATE": "keys"}), **GLOBAL_KEYS))

    assert _put(_config((APP, {"USE_ANTIBOT": "hcaptcha", "USE_TEMPLATE": "keys"}))).status_code == 200


def test_put_dropping_the_template_that_supplied_the_keys_is_refused(seeded):
    """The template layer goes with the save, so it cannot stand in for the keys it no longer supplies."""
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha", "USE_TEMPLATE": "keys"})))

    _refused(_put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}))))


def test_put_that_selects_a_provider_the_stored_global_keys_complete_saves(seeded):
    """A new service inherits the global keys the save keeps."""
    _store(seeded, _config((APP, {}), **GLOBAL_KEYS))

    assert _put(_config((APP, {}), (OTHER, {"USE_ANTIBOT": "hcaptcha"}), **GLOBAL_KEYS)).status_code == 200


def test_put_that_selects_a_provider_without_any_key_is_refused(seeded):
    _store(seeded, _config((APP, {})))

    _refused(_put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}))))


@pytest.mark.parametrize("owner", ["scheduler", "autoconf"])
def test_put_omitting_a_global_key_the_save_cannot_remove_saves(seeded, owner):
    """Cleanup only deletes the rows of the editable methods: another component's row stays and still completes the provider."""
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha"}), **GLOBAL_KEYS), method=owner)

    response = _put(_config((APP, {"USE_ANTIBOT": "hcaptcha"})))

    assert response.status_code == 200, response.content
    assert _stored_globals(seeded)["ANTIBOT_HCAPTCHA_SITEKEY"] == ("site", owner)


def test_put_that_keeps_a_draft_global_key_out_of_the_judgement(seeded):
    """A key the draft map marks as a draft is stored but never applied, so it does not complete the provider."""
    _hcaptcha_app(seeded, **GLOBAL_KEYS)

    _refused(_put(_config((APP, {"USE_ANTIBOT": "hcaptcha"}), **GLOBAL_KEYS), draft_settings={"ANTIBOT_HCAPTCHA_SITEKEY": True}))


# --- the other write paths ---------------------------------------------------------------


def test_patch_global_blanking_a_stored_key_a_service_inherits_is_refused(seeded):
    _hcaptcha_app(seeded, **GLOBAL_KEYS)

    _refused(_patch_global({"ANTIBOT_HCAPTCHA_SECRET": ""}))
    assert _stored_globals(seeded)["ANTIBOT_HCAPTCHA_SECRET"][0] == "secret"


def test_patch_global_rewriting_a_key_saves(seeded):
    _hcaptcha_app(seeded, **GLOBAL_KEYS)

    assert _patch_global({"ANTIBOT_HCAPTCHA_SITEKEY": "newer"}).status_code == 200


def test_patch_service_selecting_a_provider_the_stored_global_keys_complete_saves(seeded):
    _store(seeded, _config((APP, {}), (OTHER, {}), **GLOBAL_KEYS))

    assert _patch_service(OTHER, {"USE_ANTIBOT": "hcaptcha"}).status_code == 200


def test_patch_service_selecting_a_provider_without_any_key_is_refused(seeded):
    _store(seeded, _config((APP, {}), (OTHER, {})))

    _refused(_patch_service(OTHER, {"USE_ANTIBOT": "hcaptcha"}), OTHER)


def test_patch_service_blanking_its_own_key_is_refused(seeded):
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY": "mine", "ANTIBOT_HCAPTCHA_SECRET": "s"})))

    _refused(_patch_service(APP, {"ANTIBOT_HCAPTCHA_SITEKEY": ""}))


# --- a save that names no provider, while another component's row keeps one ---------------


def _scheduler_provider(db, **service_extra):
    """``app`` and its ``USE_ANTIBOT=hcaptcha`` owned by the scheduler, the global keys added from the UI."""
    app = (APP, {"USE_ANTIBOT": "hcaptcha", **service_extra})
    _store(db, _config(app), method="scheduler")
    _store(db, _config(app, **GLOBAL_KEYS))
    assert _stored_globals(db)["ANTIBOT_HCAPTCHA_SECRET"] == ("secret", "ui")


@pytest.mark.parametrize("kept", [{}, {"ANTIBOT_HCAPTCHA_SITEKEY": "site"}], ids=["drops-both", "drops-one"])
def test_put_naming_no_provider_that_drops_a_key_another_components_service_needs_is_refused(seeded, kept):
    _scheduler_provider(seeded)
    before = _stored_globals(seeded)

    _refused(_put(_config((APP, {}), **kept)))

    assert _stored_globals(seeded) == before


def test_put_that_does_not_list_the_other_components_service_is_refused_too(seeded):
    """A service the save cannot remove stays online, listed by the payload or not."""
    _scheduler_provider(seeded)
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha"}), (OTHER, {}), **GLOBAL_KEYS))

    _refused(_put(_config((OTHER, {}))))


def test_put_naming_no_provider_under_another_components_global_provider_is_refused(seeded):
    _store(seeded, _config((APP, {}), USE_ANTIBOT="hcaptcha"), method="scheduler")
    _store(seeded, _config((APP, {}), USE_ANTIBOT="hcaptcha", **GLOBAL_KEYS))

    _refused(_put(_config((APP, {}))))


def test_put_naming_no_provider_that_keeps_the_keys_saves(seeded):
    _scheduler_provider(seeded)

    assert _put(_config((APP, {}), **GLOBAL_KEYS)).status_code == 200


def test_put_naming_no_provider_saves_when_the_other_component_also_owns_the_keys(seeded):
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha"}), **GLOBAL_KEYS), method="scheduler")

    assert _put(_config((APP, {}))).status_code == 200


def test_put_naming_no_provider_saves_when_the_service_keeps_its_own_keys(seeded):
    """The service's scheduler rows survive with the provider, so the global keys are not needed."""
    _scheduler_provider(seeded, ANTIBOT_HCAPTCHA_SITEKEY="mine", ANTIBOT_HCAPTCHA_SECRET="mine-secret")

    assert _put(_config((APP, {}))).status_code == 200


def test_put_naming_no_provider_saves_when_the_provider_goes_with_the_save(seeded):
    _hcaptcha_app(seeded, **GLOBAL_KEYS)

    assert _put(_config((APP, {}))).status_code == 200


def test_put_naming_no_provider_on_an_incomplete_configuration_saves(seeded):
    _store(seeded, _config((APP, {"USE_ANTIBOT": "hcaptcha"})), method="scheduler")

    assert _put(_config((APP, {}))).status_code == 200


def test_put_naming_no_provider_for_another_components_draft_service_saves(seeded):
    _scheduler_provider(seeded, IS_DRAFT="yes")

    assert _put(_config((APP, {"IS_DRAFT": "yes"}))).status_code == 200


def test_put_that_drops_no_antibot_key_reads_nothing_more(seeded, monkeypatch):
    _store(seeded, _config((APP, {})))
    reads = []
    real = seeded.get_non_default_settings

    def counted(*args, **kwargs):
        reads.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(seeded, "get_non_default_settings", counted)
    monkeypatch.setattr(seeded, "get_setting_defaults", lambda *_a: pytest.fail("the gate read the database"))

    assert _put(_config((APP, {}))).status_code == 200
    # The one snapshot the route takes for its own checks (save_config reads with its own session).
    assert [kwargs for kwargs in reads if kwargs.get("filtered_settings")] == []


def test_put_naming_no_provider_does_not_judge_the_reserved_default_server(seeded):
    """``antibot`` is not one of the default server's plugins: its row is not a service that could answer 403."""
    _store(seeded, _config((APP, {"USE_ANTIBOT": "no"}), USE_ANTIBOT="hcaptcha"), method="scheduler")
    _store(seeded, _config((APP, {"USE_ANTIBOT": "no"}), USE_ANTIBOT="hcaptcha", **GLOBAL_KEYS))
    assert seeded.seed_default_server_service() == ""
    assert "default-server" in [service["id"] for service in seeded.get_services()]

    assert _put(_config((APP, {}))).status_code == 200
