"""The template of a service page: which one the route selects, and what Advanced and Raw show for it (BW-2924).

The template is one choice for the whole page, the same in every mode:

* an existing service opens on its stored template (``""`` when it has none), a clone on the template of its source;
* a new service opens on ``low`` when it arrives on Easy and on no template when it is opened on ``?mode=advanced`` or
  ``?mode=raw``; ``?template=<id>`` picks one and ``?template=`` picks none;
* the config the Advanced and Raw panes render shows that template's values, except for the values the service sets itself;
* the save route hands ``new_service`` exactly the ``USE_TEMPLATE`` the form posted, with no ``low`` fallback of its own.
"""

import pytest

LOW = {"settings": {"SECURITY_MODE": "detect", "USE_GZIP": "no"}}
MEDIUM = {"settings": {"SECURITY_MODE": "block", "USE_ANTIBOT": "cookie"}}
CATALOG = {
    "SERVER_NAME": {"default": ""},
    "SECURITY_MODE": {"default": "block"},
    "USE_GZIP": {"default": "yes"},
    "USE_ANTIBOT": {"default": "no"},
    "USE_TEMPLATE": {"default": ""},
}


@pytest.fixture
def new_service(h):
    h.db.get_config.side_effect = lambda **kw: {"SERVER_NAME": {"value": "", "method": "default"}}
    h.db.get_custom_configs.return_value = {}
    h.db.get_services.return_value = []
    h.config.get_config.return_value = {"SERVER_NAME": ""}
    h.config.get_plugins_settings.return_value = {}
    h.config.check_variables.side_effect = lambda variables, *args, **kw: dict(variables)
    h.config.new_service.return_value = ("", False)
    return h


def _create(h, mode, **fields):
    form = {"csrf_token": "unit", "SERVER_NAME": "www.example.com"} | fields
    response = h.client().post(f"/services/new?mode={mode}", data=form)
    assert response.status_code == 302
    return h.config.new_service.call_args.args[0]


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_a_new_service_posted_without_a_template_reaches_new_service_without_one(new_service, mode):
    extra = {"RAW_PRESENT_SETTINGS": '["SERVER_NAME"]', "RAW_DRAFT_SETTINGS": "[]"} if mode == "raw" else {}
    assert "USE_TEMPLATE" not in _create(new_service, mode, **extra)


def test_easy_mode_passes_the_posted_template_through(new_service):
    assert _create(new_service, "easy", USE_TEMPLATE="low")["USE_TEMPLATE"] == "low"


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_a_template_posted_from_advanced_or_raw_reaches_new_service(new_service, mode):
    extra = {"RAW_PRESENT_SETTINGS": '["SERVER_NAME"]', "RAW_DRAFT_SETTINGS": "[]"} if mode == "raw" else {}
    assert _create(new_service, mode, USE_TEMPLATE="medium", **extra)["USE_TEMPLATE"] == "medium"


# --------------------------------------------------------------------------------------
# which template the page selects
# --------------------------------------------------------------------------------------
@pytest.fixture
def pages(h):
    """GET a service page and return the context handed to the template."""
    h.db.get_templates.return_value = {"low": dict(LOW), "medium": dict(MEDIUM), "ui": {"settings": {}}}
    h.db.get_custom_configs.return_value = {}
    h.config.get_config.return_value = {"SERVER_NAME": "stored.example.com tpl.example.com plain.example.com"}
    h.config.get_plugins_settings.return_value = CATALOG
    stored = {
        "stored.example.com": {"value": "medium", "method": "ui"},
        "tpl.example.com": {"value": "low", "method": "ui"},
        "plain.example.com": {"value": "", "method": "default"},
    }

    def get_config(**kw):
        service = kw.get("service")
        if not service:
            return {
                "SERVER_NAME": {"value": "", "method": "default"},
                "USE_UI": {"value": "no", "method": "default"},
                "SECURITY_MODE": {"value": "block", "method": "default"},
            }
        entry = stored.get(service, {"value": "low", "method": "ui"})
        config = {
            "SERVER_NAME": {"value": service, "method": "ui"},
            "USE_UI": {"value": "no", "method": "default"},
            "USE_TEMPLATE": entry,
            "SECURITY_MODE": {"value": "block", "method": "default"},
            "USE_GZIP": {"value": "yes", "method": "default"},
        }
        if entry["value"] == "low":
            config["SECURITY_MODE"] = {"value": "detect", "method": "default", "template": "low"}
            config["USE_GZIP"] = {"value": "no", "method": "default", "template": "low"}
        return config

    h.db.get_config.side_effect = get_config

    def get(path):
        assert h.client().get(path).status_code == 200
        return h.renders[-1][1]

    return get


def test_a_new_service_arriving_on_easy_starts_on_low(pages):
    context = pages("/services/new")
    assert context["current_template"] == "low" and context["stored_template"] == ""


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_a_new_service_opened_on_advanced_or_raw_starts_on_no_template(pages, mode):
    context = pages(f"/services/new?mode={mode}")
    assert context["current_template"] == "" and context["template_values"] == {}
    assert context["config"]["SECURITY_MODE"]["value"] == "block"


def test_a_template_in_the_url_of_a_new_service_keeps_working(pages):
    assert pages("/services/new?template=medium")["current_template"] == "medium"
    assert pages("/services/new?mode=advanced&template=medium")["current_template"] == "medium"


def test_an_empty_template_in_the_url_selects_no_template_even_on_easy(pages):
    assert pages("/services/new?template=")["current_template"] == ""


@pytest.mark.parametrize("unknown", ["nope", "ui"])
def test_an_unknown_template_in_the_url_is_not_selected(pages, unknown):
    assert pages(f"/services/new?template={unknown}")["current_template"] == ""


@pytest.mark.parametrize("unknown", ["nope", "ui"])
def test_an_unknown_template_in_the_url_of_an_existing_service_keeps_its_stored_template(pages, unknown):
    """BW-2924 D7: a link with a bad id previewed "No template", and a plain save then removed the stored one."""
    assert pages(f"/services/stored.example.com?template={unknown}")["current_template"] == "medium"


def test_an_empty_template_in_the_url_of_an_existing_service_still_previews_no_template(pages):
    assert pages("/services/stored.example.com?template=")["current_template"] == ""


def test_an_existing_service_opens_on_its_stored_template(pages):
    context = pages("/services/stored.example.com")
    assert (context["current_template"], context["stored_template"]) == ("medium", "medium")


def test_an_existing_service_without_template_opens_on_no_template(pages):
    context = pages("/services/plain.example.com")
    assert (context["current_template"], context["stored_template"]) == ("", "")


@pytest.mark.parametrize("mode", ["easy", "advanced", "raw"])
def test_a_clone_starts_with_the_template_of_its_source_in_every_mode(pages, mode):
    context = pages(f"/services/new?clone=stored.example.com&mode={mode}")
    assert context["current_template"] == "medium"
    assert pages(f"/services/new?clone=plain.example.com&mode={mode}")["current_template"] == ""


def test_the_stored_template_of_a_service_is_not_overridden_by_the_same_template_in_the_url(pages):
    context = pages("/services/tpl.example.com?template=low")
    assert context["current_template"] == "low" and context["config"]["SECURITY_MODE"]["template"] == "low"


# --------------------------------------------------------------------------------------
# what Advanced and Raw show
# --------------------------------------------------------------------------------------
def test_a_new_service_on_a_template_shows_the_templates_values_and_marks_them(pages):
    context = pages("/services/new?mode=advanced&template=low")
    config = context["config"]
    assert config["SECURITY_MODE"] == {"value": "detect", "method": "default", "global": False, "template": "low"}
    assert config["USE_GZIP"]["value"] == "no" and config["USE_GZIP"]["template"] == "low"
    assert "template" not in config.get("USE_ANTIBOT", {})  # a setting the template does not set shows its default
    assert context["template_values"] == LOW["settings"]
    assert context["raw_draft_config"]["SECURITY_MODE"]["value"] == "detect"


def test_a_new_service_arriving_on_easy_renders_the_other_panes_for_low_too(pages):
    context = pages("/services/new")
    assert context["config"]["SECURITY_MODE"]["value"] == "detect" and context["template_values"] == LOW["settings"]


def test_an_existing_service_previewed_on_another_template_shows_that_templates_values(pages):
    config = pages("/services/tpl.example.com?mode=advanced&template=medium")["config"]
    assert config["USE_ANTIBOT"]["value"] == "cookie" and config["USE_ANTIBOT"]["template"] == "medium"
    assert config["SECURITY_MODE"]["value"] == "block"
    # the old template's value that the new one does not set goes back to the default
    assert config["USE_GZIP"]["value"] == "yes" and "template" not in config["USE_GZIP"]


def test_an_existing_service_previewed_on_no_template_shows_the_defaults(pages):
    config = pages("/services/tpl.example.com?mode=advanced&template=")["config"]
    assert config["SECURITY_MODE"]["value"] == "block" and config["USE_GZIP"]["value"] == "yes"


@pytest.fixture
def configured_global(h, pages):
    """A global config that sets the two settings ``low`` supplies to a service."""
    per_service = h.db.get_config.side_effect

    def get_config(**kw):
        if kw.get("service"):
            return per_service(**kw)
        return {
            "SERVER_NAME": {"value": "", "method": "default"},
            "SECURITY_MODE": {"value": "off", "method": "ui", "global": True},
            "USE_GZIP": {"value": "no", "method": "ui", "global": True},
        }

    h.db.get_config.side_effect = get_config
    return pages


@pytest.mark.parametrize("query", ["template=", "template=medium"])
def test_removing_a_template_previews_the_global_value_the_service_will_inherit(configured_global, query):
    """After the save the service owns no row for these settings: it inherits the global value, else the plugin default."""
    config = configured_global(f"/services/tpl.example.com?mode=advanced&{query}")["config"]
    assert config["USE_GZIP"]["value"] == "no" and "template" not in config["USE_GZIP"]  # ``low`` set it, global says no
    assert config["SECURITY_MODE"]["value"] == ("off" if query == "template=" else "block")  # ``medium`` sets its own


def test_removing_a_template_still_previews_the_default_without_a_global_value(pages):
    config = pages("/services/tpl.example.com?mode=advanced&template=")["config"]
    assert config["SECURITY_MODE"]["value"] == "block" and config["USE_GZIP"]["value"] == "yes"


@pytest.fixture
def numbered(h, pages):
    """A service on a template that supplies two numbered ``REVERSE_PROXY_URL`` slots, and a global value for slot 1 only."""
    h.config.get_plugins_settings.return_value = CATALOG | {"REVERSE_PROXY_URL": {"default": "", "multiple": "reverse-proxy"}}
    per_service = h.db.get_config.side_effect

    def get_config(**kw):
        if not kw.get("service"):
            return {
                "SERVER_NAME": {"value": "", "method": "default"},
                "REVERSE_PROXY_URL_1": {"value": "/global", "method": "scheduler", "global": True},
            }
        config = per_service(**kw)
        config["REVERSE_PROXY_URL_1"] = {"value": "/old", "method": "default", "global": False, "template": "low"}
        config["REVERSE_PROXY_URL_2"] = {"value": "/old2", "method": "default", "global": False, "template": "low"}
        return config

    h.db.get_config.side_effect = get_config
    return pages


@pytest.mark.parametrize("query", ["template=", "template=medium"])
def test_removing_a_template_previews_the_global_value_of_a_numbered_setting(numbered, query):
    """W2FIX2-SEL: ``REVERSE_PROXY_URL_1`` is a numbered slot of the catalog's ``REVERSE_PROXY_URL``; the global value shows, not the old one."""
    entry = numbered(f"/services/tpl.example.com?mode=advanced&{query}")["config"]["REVERSE_PROXY_URL_1"]
    assert entry["value"] == "/global" and "template" not in entry


@pytest.mark.parametrize("query", ["template=", "template=medium"])
def test_removing_a_template_drops_a_numbered_slot_only_the_old_template_supplied(numbered, query):
    config = numbered(f"/services/tpl.example.com?mode=advanced&{query}")["config"]
    assert "REVERSE_PROXY_URL_2" not in config


def test_removing_a_template_drops_the_numbered_slot_in_the_raw_draft_view_too(numbered):
    context = numbered("/services/tpl.example.com?mode=raw&template=")
    assert "REVERSE_PROXY_URL_2" not in context["raw_draft_config"]
    assert context["raw_draft_config"]["REVERSE_PROXY_URL_1"]["value"] == "/global"


def test_a_numbered_slot_the_new_template_supplies_wins_over_the_global_value(h, numbered):
    h.db.get_templates.return_value = {"low": dict(LOW), "medium": {"settings": {"REVERSE_PROXY_URL_1": "/medium"}}, "ui": {"settings": {}}}
    entry = numbered("/services/tpl.example.com?mode=advanced&template=medium")["config"]["REVERSE_PROXY_URL_1"]
    assert entry["value"] == "/medium" and entry["template"] == "medium"


def test_the_stored_template_is_shown_as_the_database_returns_it(pages):
    config = pages("/services/tpl.example.com?mode=advanced")["config"]
    assert config["SECURITY_MODE"] == {"value": "detect", "method": "default", "template": "low"}


def test_a_value_the_service_sets_itself_keeps_winning_over_the_template(h):
    show = h.routes.services._show_template_values
    config = {"SECURITY_MODE": {"value": "off", "method": "ui"}, "USE_GZIP": {"value": "yes", "method": "default"}}
    show(config, "low", LOW["settings"], "", {"SECURITY_MODE": "block", "USE_GZIP": "yes"}, fresh=False)
    assert config["SECURITY_MODE"] == {"value": "off", "method": "ui"}
    assert config["USE_GZIP"]["value"] == "no"


def test_a_global_value_gives_way_to_the_template_and_a_new_service_owns_nothing(h):
    show = h.routes.services._show_template_values
    config = {"SECURITY_MODE": {"value": "off", "method": "ui"}}
    show(config, "low", LOW["settings"], "", {}, fresh=True)
    assert config["SECURITY_MODE"]["value"] == "detect"
    config = {"SECURITY_MODE": {"value": "off", "method": "ui", "global": True}}
    show(config, "low", LOW["settings"], "", {}, fresh=False)
    assert config["SECURITY_MODE"]["value"] == "detect"


# --------------------------------------------------------------------------------------
# saving an existing service: the posted template is the only one that reaches edit_service
# --------------------------------------------------------------------------------------
@pytest.fixture
def stored_low(h):
    effective = {
        "SERVER_NAME": {"value": "app.example.com", "method": "ui"},
        "USE_TEMPLATE": {"value": "low", "method": "ui"},
        "SECURITY_MODE": {"value": "detect", "method": "default", "template": "low"},
    }
    h.db.get_config.side_effect = lambda **kw: (
        {} if kw.get("with_setting_drafts") else effective if kw.get("service") else {"SERVER_NAME": {"value": "", "method": "default"}}
    )
    h.db.get_templates.return_value = {"low": dict(LOW), "medium": dict(MEDIUM)}
    h.db.get_custom_configs.return_value = {}
    h.db.get_services.return_value = [{"id": "app.example.com", "method": "ui", "is_draft": False}]
    h.db.save_custom_configs.return_value = ""
    h.config.get_config.return_value = {"SERVER_NAME": "app.example.com"}
    h.config.get_plugins_settings.return_value = CATALOG
    h.config.check_variables.side_effect = lambda variables, *args, **kw: dict(variables)
    h.config.edit_service.return_value = ("", False)
    return h


def _edit(h, mode, **fields):
    form = {"csrf_token": "unit", "SERVER_NAME": "app.example.com", "OLD_SERVER_NAME": "app.example.com"} | fields
    if mode == "raw":
        form |= {"RAW_PRESENT_SETTINGS": '["SERVER_NAME"]', "RAW_DRAFT_SETTINGS": "[]"}
    assert h.client().post(f"/services/app.example.com?mode={mode}", data=form).status_code == 302
    return h.config.edit_service.call_args.args[1]


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_saving_an_existing_service_without_a_posted_template_does_not_hand_one_to_edit_service(stored_low, mode):
    """The selector on "No template" posts nothing; ``edit_service`` then rebuilds the service without ``USE_TEMPLATE``."""
    assert "USE_TEMPLATE" not in _edit(stored_low, mode)


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_saving_an_existing_service_with_a_posted_template_hands_it_to_edit_service(stored_low, mode):
    assert _edit(stored_low, mode, USE_TEMPLATE="medium")["USE_TEMPLATE"] == "medium"


# --------------------------------------------------------------------------------------
# changing the template of an existing service: the values of the old template and the bare defaults are not pinned
# --------------------------------------------------------------------------------------
@pytest.fixture
def low_with_rows(stored_low):
    """The effective config of a service on ``low``: its own rows, a template row and a bare default the new template sets."""
    effective = {
        "SERVER_NAME": {"value": "app.example.com", "method": "ui"},
        "USE_TEMPLATE": {"value": "low", "method": "ui"},
        "SECURITY_MODE": {"value": "detect", "method": "default", "template": "low"},
        "USE_ANTIBOT": {"value": "no", "method": "default"},
        "USE_GZIP": {"value": "no", "method": "ui"},
    }
    stored_low.db.get_config.side_effect = lambda **kw: (
        {} if kw.get("with_setting_drafts") else effective if kw.get("service") else {"SERVER_NAME": {"value": "", "method": "default"}}
    )
    return stored_low


@pytest.mark.parametrize("mode", ["easy", "advanced", "raw"])
def test_changing_the_template_does_not_pin_values_the_service_does_not_own(low_with_rows, mode):
    """BW-2924 D3/D4: ``medium`` sets ``USE_ANTIBOT``; a row at the bare default or from ``low`` must not override it."""
    variables = _edit(low_with_rows, mode, USE_TEMPLATE="medium")
    assert variables["USE_TEMPLATE"] == "medium"
    assert "SECURITY_MODE" not in variables, "a value of the old template is not carried over"
    assert "USE_ANTIBOT" not in variables, "a bare default does not override the new template"


def test_changing_the_template_in_easy_keeps_the_values_the_service_sets_itself(low_with_rows):
    assert _edit(low_with_rows, "easy", USE_TEMPLATE="medium")["USE_GZIP"] == "no"


# --------------------------------------------------------------------------------------
# the preview of a removed template equals the service reopened after the save, through the real database
# --------------------------------------------------------------------------------------
def test_the_preview_of_a_removed_template_equals_the_reopened_service(h, db):
    from fixtures.seed import add_global_value, seed_minimal

    seed_minimal(db)
    service = "www.example.com"
    settings = {"REVERSE_PROXY_URL_1": "/old", "REVERSE_PROXY_URL_2": "/old2", "SECURITY_MODE": "detect"}
    assert db.create_template("np", name="NP", settings=settings, steps=[{"title": "S", "settings": list(settings)}]) == ""
    add_global_value(db, setting_id="MULTISITE", value="yes")
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/global", suffix=1)

    def save(posted):
        conf = db.get_config(global_only=True, methods=False)
        for key, value in ({"SERVER_NAME": service} | posted).items():
            conf[f"{service}_{key}"] = value
        conf["SERVER_NAME"] = " ".join(filter(None, [conf.get("SERVER_NAME", ""), service]))
        assert isinstance(db.save_config(conf, "ui", changed=True), set)

    save({"USE_TEMPLATE": "np"})
    h.db.get_config.side_effect = db.get_config
    h.db.get_templates.return_value = {"np": {"settings": settings}, "ui": {"settings": {}}}
    h.db.get_custom_configs.return_value = {}
    h.config.get_config.return_value = {"SERVER_NAME": service}
    h.config.get_plugins_settings.return_value = {
        "SERVER_NAME": {"default": ""},
        "USE_TEMPLATE": {"default": ""},
        "SECURITY_MODE": {"default": "block"},
        "REVERSE_PROXY_URL": {"default": "", "multiple": "reverse-proxy"},
    }
    assert h.client().get(f"/services/{service}?mode=advanced&template=").status_code == 200
    preview = h.renders[-1][1]["config"]

    save({})
    reopened = db.get_config(methods=True, service=service)

    def values(config):
        return {key: entry["value"] for key, entry in config.items() if key.startswith(("REVERSE_PROXY_URL_", "SECURITY_MODE"))}

    assert values(preview) == values(reopened) == {"REVERSE_PROXY_URL_1": "/global", "SECURITY_MODE": "block"}
    assert not any(entry.get("template") for key, entry in preview.items() if key != "USE_TEMPLATE")
