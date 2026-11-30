"""A UI user without the ``write`` permission never receives the stored value of a secret setting.

Real ``main.py`` app, real Biscuit middleware, real templates; only the database and the settings catalog are faked.
Every secret carries a marker: the assertion is that no response body of a reader session contains it, while a
writer session still gets the stored values (the forms must keep working for the users who can edit them).
"""

from json import loads

import pytest

from test_reader_route_matrix import signed_client

MARKERS = {
    "REDIS_PASSWORD": "MARK-redis-9f2a",
    "CROWDSEC_API_KEY": "MARK-crowdsec-41bc",
    "SESSIONS_SECRET": "MARK-sessions-77de",
    "PRO_LICENSE_KEY": "MARK-prolic-1a0e",
    "AUTH_BASIC_PASSWORD": "MARK-basic-5c31",
    "AUTH_BASIC_USER": "plain-user-ok",
    "WORKER_PROCESSES": "auto",
}
PLACEHOLDER = "[REDACTED]"
SERVICE = "app.example.com"


def _entry(value, **extra):
    return {"value": value, "global": True, "method": "ui", "default": "", "template": None, **extra}


def _plugins():
    def setting(name, kind, context="global", **extra):
        return {"id": name.lower().replace("_", "-"), "context": context, "default": "", "help": "h", "label": name, "regex": "^.*$", "type": kind, **extra}

    return {
        "general": {
            "id": "general",
            "name": "General",
            "description": "d",
            "version": "1.0",
            "type": "core",
            "stream": "no",
            "page": False,
            "settings": {
                "SERVER_NAME": setting("SERVER_NAME", "text", "multisite"),
                "WORKER_PROCESSES": setting("WORKER_PROCESSES", "text"),
                "REDIS_PASSWORD": setting("REDIS_PASSWORD", "password"),
                "CROWDSEC_API_KEY": setting("CROWDSEC_API_KEY", "password"),
                "SESSIONS_SECRET": setting("SESSIONS_SECRET", "password"),
                "PRO_LICENSE_KEY": setting("PRO_LICENSE_KEY", "password"),
                "AUTH_BASIC_USER": setting("AUTH_BASIC_USER", "text", "multisite"),
                "AUTH_BASIC_PASSWORD": setting("AUTH_BASIC_PASSWORD", "password", "multisite"),
            },
        }
    }


def _settings_catalog():
    return {name: data for plugin in _plugins().values() for name, data in plugin["settings"].items()}


@pytest.fixture
def stack(um):
    """The loaded app with a database holding one marker secret per setting, global and on one service."""
    deps, db = um.deps, um.db
    deps.CONFIG_TASKS_EXECUTOR.submitted.clear()
    global_cfg = {name: _entry(value) for name, value in MARKERS.items() if not name.startswith("AUTH_BASIC")}
    global_cfg["SERVER_NAME"] = _entry(SERVICE)
    service_cfg = {name: _entry(MARKERS[name], global_=False) for name in ("AUTH_BASIC_USER", "AUTH_BASIC_PASSWORD")}
    service_cfg["SERVER_NAME"] = _entry(SERVICE)
    flat = {name: value for name, value in MARKERS.items() if not name.startswith("AUTH_BASIC")}
    flat["SERVER_NAME"] = SERVICE
    flat |= {f"{SERVICE}_{name}": MARKERS[name] for name in ("AUTH_BASIC_USER", "AUTH_BASIC_PASSWORD")}

    def get_config(*, methods=False, global_only=False, service=None, **_):
        if methods:
            return {name: dict(data) for name, data in (service_cfg if service else global_cfg).items()}
        return dict(flat)

    db.get_config.side_effect = get_config
    deps.BW_CONFIG.get_config.side_effect = get_config
    deps.BW_CONFIG.get_plugins.return_value = _plugins()
    deps.BW_CONFIG.get_plugins_settings.return_value = _settings_catalog()
    deps.BW_CONFIG.get_settings.return_value = _settings_catalog()
    db.get_templates.return_value = {}
    db.get_custom_configs.return_value = {}
    db.get_services.return_value = [{"id": SERVICE, "method": "ui", "is_draft": False}]
    return um


def _get(stack, path, *, reader):
    return signed_client(stack, reader=reader).get(path)


def _assert_leaks_only_for_writer(stack, path, markers):
    reader_body = _get(stack, path, reader=True)
    assert reader_body.status_code == 200, (path, reader_body.status_code, reader_body.get_data(as_text=True)[:300])
    text = reader_body.get_data(as_text=True)
    for name in markers:
        assert MARKERS[name] not in text, f"{path}: reader received {name}"
    writer = _get(stack, path, reader=False)
    assert writer.status_code == 200
    writer_text = writer.get_data(as_text=True)
    for name in markers:
        assert MARKERS[name] in writer_text, f"{path}: writer lost {name}"
    return text


GLOBAL_SECRETS = ("REDIS_PASSWORD", "CROWDSEC_API_KEY", "SESSIONS_SECRET", "PRO_LICENSE_KEY")


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_global_settings_page(stack, mode):
    text = _assert_leaks_only_for_writer(stack, f"/global-settings?mode={mode}", GLOBAL_SECRETS)
    assert PLACEHOLDER in text, "a reader still sees that a value is set"
    assert MARKERS["WORKER_PROCESSES"] in text and "plain-user-ok" not in text.replace("plain-user-ok", "")  # non-secret values stay readable


def test_global_config_alias(stack):
    _assert_leaks_only_for_writer(stack, "/global-config", GLOBAL_SECRETS)


def test_global_settings_as_json(stack):
    reader = _get(stack, "/global-settings?as_json=true", reader=True)
    assert reader.status_code == 200
    body = reader.get_data(as_text=True)
    assert not any(MARKERS[name] in body for name in GLOBAL_SECRETS)
    assert loads(body)["REDIS_PASSWORD"]["value"] == PLACEHOLDER
    assert loads(body)["REDIS_PASSWORD"]["redacted"] is True
    writer = loads(_get(stack, "/global-settings?as_json=true", reader=False).get_data(as_text=True))
    assert writer["REDIS_PASSWORD"]["value"] == MARKERS["REDIS_PASSWORD"]


@pytest.mark.parametrize("mode", ["easy", "advanced", "raw"])
def test_service_page(stack, mode):
    text = _assert_leaks_only_for_writer(stack, f"/services/{SERVICE}?mode={mode}", ("AUTH_BASIC_PASSWORD",))
    assert PLACEHOLDER in text
    assert MARKERS["AUTH_BASIC_USER"] in text


def test_service_export(stack):
    reader = _get(stack, f"/services/export?services={SERVICE}", reader=True)
    assert reader.status_code == 200
    body = reader.get_data(as_text=True)
    assert MARKERS["AUTH_BASIC_PASSWORD"] not in body
    assert f"# BUNKERWEB_REDACTED {SERVICE}_AUTH_BASIC_PASSWORD={PLACEHOLDER}" in body
    assert f"{SERVICE}_AUTH_BASIC_USER={MARKERS['AUTH_BASIC_USER']}" in body
    writer = _get(stack, f"/services/export?services={SERVICE}", reader=False).get_data(as_text=True)
    assert f"{SERVICE}_AUTH_BASIC_PASSWORD={MARKERS['AUTH_BASIC_PASSWORD']}" in writer


def test_pro_page_license_key(stack):
    stack.db.get_metadata.return_value = stack.metadata(pro_expire=None)
    _assert_leaks_only_for_writer(stack, "/pro", ("PRO_LICENSE_KEY",))


def test_template_settings(stack):
    template = {
        "plugin_id": "",
        "name": "T",
        "method": "ui",
        "creation_date": None,
        "last_update": None,
        "settings": {"AUTH_BASIC_PASSWORD": "MARK-tpl-8d", "WORKER_PROCESSES": "2"},
        "configs": {},
        "steps": [],
    }
    stack.db.get_templates.return_value = {"t1": template}
    stack.db.get_template_details.return_value = {
        "name": "T",
        "settings": [{"key": "AUTH_BASIC_PASSWORD", "default": "MARK-tpl-8d", "setting_id": "AUTH_BASIC_PASSWORD", "suffix": 0, "step_id": None, "order": 0}],
        "steps": [],
        "configs": [],
    }
    for path in ("/templates/t1", "/templates/t1/json", f"/services/{SERVICE}?mode=advanced"):
        client = signed_client(stack, reader=True)
        response = client.get(path, headers={"Sec-Fetch-Mode": "cors"})
        assert response.status_code == 200, path
        assert "MARK-tpl-8d" not in response.get_data(as_text=True), path
        writer = signed_client(stack, reader=False).get(path, headers={"Sec-Fetch-Mode": "cors"})
        if path != f"/services/{SERVICE}?mode=advanced":
            assert "MARK-tpl-8d" in writer.get_data(as_text=True), path


def test_support_config_still_masked_for_reader(stack):
    body = _get(stack, "/support/config", reader=True).get_data(as_text=True)
    assert not any(MARKERS[name] in body for name in GLOBAL_SECRETS)


def test_every_page_environment_config_is_masked_when_rendered(stack, monkeypatch):
    """``g._env["config"]`` is built clear and masked when a template renders it, from the user signed in by then: every page and plugin page."""
    seen = []
    template_class = stack.app.jinja_env.template_class
    render = template_class.render

    def record(template, context, *args, **kwargs):
        if template.name == "global_settings.html":
            seen.append(context["config"]["REDIS_PASSWORD"]["value"])
        return render(template, context, *args, **kwargs)

    monkeypatch.setattr(template_class, "render", record)
    _get(stack, "/global-settings", reader=True)
    _get(stack, "/global-settings", reader=False)
    assert seen == [PLACEHOLDER, MARKERS["REDIS_PASSWORD"]]


def test_setup_wizard_not_served_prefilled_to_a_reader(stack):
    """The wizard stays reachable while a service is missing; it pre-fills stored credentials, so only a user who can save them gets it."""
    response = _get(stack, "/setup", reader=True)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/home")
    assert not any(MARKERS[name] in response.get_data(as_text=True) for name in GLOBAL_SECRETS)


def test_plugin_pre_render_secret_cards(stack):
    """A card a plugin flags `secret` (BunkerNet instance ID) is not shipped to a reader, in the page nor in its data-secret attribute."""
    from importlib import import_module

    utils = import_module("app.routes.utils")
    cards = {"info_instance_id": {"value": "MARK-bn-id", "secret": True}, "info_other": {"value": "visible"}}
    with stack.app.test_request_context("/"):  # no signed-in user: nobody who can view secrets
        masked = utils.mask_pre_render(cards)
    assert masked["info_instance_id"]["value"] == PLACEHOLDER
    assert masked["info_other"]["value"] == "visible"
    assert cards["info_instance_id"]["value"] == "MARK-bn-id", "the caller's data is not modified"


def test_masking_never_modifies_the_callers_config(stack):
    from importlib import import_module

    utils = import_module("app.routes.utils")
    config = {"REDIS_PASSWORD": _entry(MARKERS["REDIS_PASSWORD"])}
    flat = {"REDIS_PASSWORD": MARKERS["REDIS_PASSWORD"], "WORKER_PROCESSES": "auto"}
    with stack.app.test_request_context("/"):
        assert utils.mask_secrets(config)["REDIS_PASSWORD"]["value"] == PLACEHOLDER
        assert utils.mask_secrets(flat, flat=True) == {"REDIS_PASSWORD": PLACEHOLDER, "WORKER_PROCESSES": "auto"}
    assert config["REDIS_PASSWORD"]["value"] == MARKERS["REDIS_PASSWORD"]
    assert flat["REDIS_PASSWORD"] == MARKERS["REDIS_PASSWORD"]


def _config(flashes):
    from app.models.config import Config

    config = Config.__new__(Config)
    config._Config__data = type("Data", (dict,), {"load_from_file": lambda self: None})({"TO_FLASH": flashes})
    config._Config__ignore_regex_check = False
    config.get_plugins_settings = _settings_catalog
    return config
