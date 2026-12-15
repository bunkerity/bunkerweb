"""The Easy pane and the scoped saves of the redesigned admin UI (wave 30, lane L-UI-EASY-SAVE).

Four defects, each pinned here against the code path that has it:

1. A reader got the template credentials and the URL userinfo of the service in the Easy context: the render hook that masks a
   reader's page (`mask_render_context`) knows the `config` and `templates` variables, not `easy`, which is built from them.
2. The Easy form did not post `OLD_SERVER_NAME`, so every Easy save reached `Config.edit_service` with an empty original name and
   raised `IndexError`.
3. The global settings pages saved from a snapshot and let `Config.edit_global_conf` read a NEWER configuration token afterwards:
   a change that landed in between was overwritten instead of refused.
4. The plugin and template pages of a service did the same through `update_service`.

The race tests share one fake of the API's token (`_World`): a "rival" save lands on the first configuration read after the route
has captured its token, which is exactly what the stale-save guard must refuse.
"""

import json
import sys
from concurrent.futures import Future
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Optional
from unittest.mock import Mock, patch

import pytest
from flask import Flask, get_flashed_messages

from app.api_client import ApiClientError  # type: ignore  (src/ui on path via the ui conftest)
from app.models.config import Config  # type: ignore

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_global_settings_propagation import _MODULE as GLOBAL_MODULE  # noqa: E402
from test_service_easy_mode import CATALOG, MODULE, SETTINGS, _entry, _get, _pane, _service, page  # noqa: E402,F401  (`page` is a fixture)
from ui_data_fakes import MemoryUIData as _FakeData  # noqa: E402

STALE = "The configuration was modified by another change while this one was being prepared, nothing was saved. Reload it and try again"
READER = SimpleNamespace(admin=False, list_permissions={"read"}, is_authenticated=True)
WRITER = SimpleNamespace(admin=False, list_permissions={"read", "write"}, is_authenticated=True)

# ----------------------------------------------------------------------------------------------------------- defect 1
TEMPLATE_SECRET = "MARK-template-secret-31ac"
OWN_USERINFO = "MARK-userinfo-93de"


def _credentialed(page_fixture):
    """The Easy page of a service whose template ships a credential and whose own row carries a URL userinfo."""
    _, api, _, _ = page_fixture
    catalog = json.loads(json.dumps(CATALOG))
    catalog["low"]["settings"]["SECRET"] = TEMPLATE_SECRET
    catalog["low"]["settings"]["PROXY"] = "https://svc:" + TEMPLATE_SECRET + "@backend.internal"
    catalog["low"]["steps"][0]["settings"] += ["SECRET", "PROXY"]
    api.get_templates.return_value = catalog
    config = _service()
    config["PROXY"] = _entry(f"https://bob:{OWN_USERINFO}@backend.internal:8443", "ui")
    api.get_service.return_value = config
    MODULE.BW_CONFIG.get_plugins_settings.return_value = SETTINGS | {"PROXY": {"id": "proxy", "label": "Proxy", "help": "", "type": "text", "default": ""}}
    return _get(page_fixture, "/services/app.example.com?mode=easy")


def test_a_reader_never_receives_a_template_credential_or_a_url_userinfo_in_the_easy_context(page, monkeypatch):  # noqa: F811
    monkeypatch.setitem(MODULE.mask_secrets.__globals__, "current_user", READER)

    rendered = _credentialed(page)

    dumped = json.dumps(rendered["easy"])
    assert rendered["easy"]["available"] is True
    assert TEMPLATE_SECRET not in dumped and OWN_USERINFO not in dumped


def test_a_writer_still_sees_the_template_values_in_the_easy_context(page, monkeypatch):  # noqa: F811
    monkeypatch.setitem(MODULE.mask_secrets.__globals__, "current_user", WRITER)

    rendered = _credentialed(page)

    assert TEMPLATE_SECRET in json.dumps(rendered["easy"])


# ----------------------------------------------------------------------------------------------------------- defect 2
class _Form(HTMLParser):
    """The controls a browser would submit for the form with this id, parsed from the rendered pane."""

    def __init__(self, form_id):
        super().__init__()
        self.form_id, self.inside, self.fields = form_id, False, {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.inside = attrs.get("id") == self.form_id
        elif self.inside and tag == "input" and attrs.get("name") and "disabled" not in attrs:
            self.fields[attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


def _easy_form_fields():
    parser = _Form("svce-form")
    parser.feed(_pane())
    return parser.fields


def _inline(monkeypatch, module):
    def run(task, *args, **kwargs):
        task(*args, **kwargs)
        done = Future()
        done.set_result(None)
        return done

    monkeypatch.setattr(module, "submit_config_task", run)


def _easy_save_world(monkeypatch):
    """The real route, the real `update_service` and the real `Config.edit_service`; only the API behind them is fake."""
    api = Mock()
    api.readonly = False
    api.get_service.return_value = _service(MODE="custom") | {"SERVER_NAME": _entry("app.example.com", "ui")}
    api.get_configs.return_value = []
    api.get_templates.return_value = json.loads(json.dumps(CATALOG))
    api.get_config_token.return_value = "v1"
    api.save_config.return_value = {"changed_plugins": []}
    config = Config.__new__(Config)
    config._Config__api_client = api
    config._Config__ignore_regex_check = True
    config.get_plugins_settings = lambda: SETTINGS
    config.check_variables = lambda variables, *args, **kwargs: variables
    config.get_services = lambda **kwargs: [{"SERVER_NAME": "app.example.com", "MODE": "custom"}]
    config.get_config = lambda **kwargs: {"SERVER_NAME": "app.example.com"}
    config.gen_conf = Mock(return_value=set())
    data = _FakeData(TO_FLASH=[])
    for name, value in {
        "API_CLIENT": api,
        "BW_CONFIG": config,
        "DATA": data,
        "wait_applying": lambda: None,
        "is_readonly_request": lambda api_readonly: api_readonly,
        "translated": lambda *args, **variables: "",
        "drafted_settings": lambda config: {},
        "_reserved_default_server": lambda service: False,
    }.items():
        monkeypatch.setattr(MODULE, name, value)
    _inline(monkeypatch, MODULE)
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    app.register_blueprint(MODULE.services)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return app, config, data


def test_the_easy_form_posts_the_name_of_the_service_it_edits():
    assert _easy_form_fields().get("OLD_SERVER_NAME") == "app.example.com"


def test_an_easy_save_posted_by_the_rendered_form_goes_through_the_real_save_path(monkeypatch):
    app, config, data = _easy_save_world(monkeypatch)
    posted = _easy_form_fields() | {"RATE": "9r/s"}  # what the page script adds: the one value that moved

    with app.test_request_context("/services/app.example.com?mode=easy", method="POST", data=posted):
        response = MODULE.services_service_page.__wrapped__("app.example.com")

    assert config.gen_conf.called, [entry["content"] for entry in data["TO_FLASH"]]
    saved_services = config.gen_conf.call_args.args[1]
    assert any(service["SERVER_NAME"] == "app.example.com" and service["RATE"] == "9r/s" for service in saved_services)
    assert [entry["type"] for entry in data["TO_FLASH"] if entry["type"] == "error"] == []
    # Still the service's own page, in Easy: a save that posts no SERVER_NAME is not a rename.
    assert response.status_code == 302 and "app.example.com" in response.location and "mode%3Deasy" in response.location


def test_an_easy_post_without_the_original_name_is_refused_cleanly_and_saves_nothing(monkeypatch):
    app, config, data = _easy_save_world(monkeypatch)
    posted = {key: value for key, value in _easy_form_fields().items() if key != "OLD_SERVER_NAME"} | {"RATE": "9r/s"}

    with app.test_request_context("/services/app.example.com?mode=easy", method="POST", data=posted):
        MODULE.services_service_page.__wrapped__("app.example.com")
        refusals = get_flashed_messages(category_filter=["error"])

    # Refused by the route itself, before a task is queued (tests/unit/ui/test_refused_service_save_writes_nothing.py).
    assert not config.gen_conf.called
    assert data["TO_FLASH"] == []
    assert len(refusals) == 1 and "original name" in refusals[0]


@pytest.mark.parametrize("old_name", ["", "   "])
def test_edit_service_refuses_an_empty_original_name_instead_of_indexing_it(old_name):
    config = Config.__new__(Config)
    config._Config__api_client = Mock()
    config.get_services = lambda **kwargs: [{"SERVER_NAME": "app.example.com"}]

    message, error = config.edit_service(old_name, {"SERVER_NAME": "app.example.com"}, config_token="v1")

    assert error == 1 and message
    config._Config__api_client.save_config.assert_not_called()


# ------------------------------------------------------------------------------------------------- defects 3 and 4
class _World:
    """The API's configuration token and the one save it guards; ``rival`` lands on the first configuration read."""

    def __init__(self):
        self.version, self.saved = 1, []
        self.rival: Optional[Callable] = None

    def token(self):
        return f"v{self.version}"

    def read(self):
        if self.rival is not None:
            rival, self.rival = self.rival, None
            rival(self)

    def save(self, conf, method, changed=False, draft_settings=None, config_token=None):
        if config_token is not None and config_token != self.token():
            raise ApiClientError(STALE, 409)
        self.saved.append(conf)
        self.version += 1
        return {"changed_plugins": []}


def _another_save_lands(world):
    world.version += 1


MULTISITE = {"context": "multisite", "type": "text", "regex": "^.*$", "default": "", "id": "x", "label": "X", "help": ""}
PLUGIN_SETTINGS = {
    "SERVER_NAME": MULTISITE,
    "IS_DRAFT": MULTISITE | {"type": "check", "regex": "^(yes|no)$", "default": "no"},
    "USE_X": MULTISITE | {"type": "check", "regex": "^(yes|no)$", "default": "no"},
    "SSL_PROTOCOLS": {**MULTISITE, "context": "global"},
}
STORED = {
    "SERVER_NAME": {"value": "svc.test", "method": "ui", "global": False, "default": ""},
    "IS_DRAFT": {"value": "no", "method": "ui", "global": False, "default": "no"},
    "USE_X": {"value": "no", "method": "ui", "global": False, "default": "no"},
}


def _world_config(world, api, stored):
    """A real `Config` whose reads go through ``world.read()`` and whose save is the API's guarded one."""
    config = Config.__new__(Config)
    config._Config__api_client = api
    config._Config__ignore_regex_check = True
    config.get_plugins_settings = lambda: PLUGIN_SETTINGS
    config.check_variables = lambda variables, *args, **kwargs: variables

    def read(**kwargs):
        world.read()
        return deepcopy(stored)

    config.get_config = read
    config.get_services = lambda **kwargs: (world.read(), [{"SERVER_NAME": "svc.test", "USE_X": "no"}])[1]
    return config


def _world_api(world, stored):
    api = Mock()
    api.readonly = False
    api.get_config_token.side_effect = world.token
    api.save_config.side_effect = world.save
    api.get_metadata.return_value = {"is_pro": False}
    api.get_configs.return_value = []
    api.get_service.side_effect = lambda *args, **kwargs: (world.read(), deepcopy(stored))[1]
    api.get_global_settings.side_effect = lambda **kwargs: (world.read(), deepcopy(stored))[1]
    return api


def _flashed(data):
    return [entry["content"] for entry in data["TO_FLASH"]]


def _scoped_service_world(monkeypatch):
    world = _World()
    world.rival = _another_save_lands
    api = _world_api(world, STORED)
    config = _world_config(world, api, STORED)
    config.get_plugins = lambda **kwargs: {"general": {"name": "General", "settings": {"USE_X": PLUGIN_SETTINGS["USE_X"]}}}
    data = _FakeData(TO_FLASH=[])
    template = {"name": "Tpl", "settings": {}, "steps": [{"title": "One", "settings": ["USE_X"], "configs": []}]}
    api.get_templates.side_effect = lambda *args, **kwargs: (world.read(), {"tpl": template})[1]
    for name, value in {
        "API_CLIENT": api,
        "BW_CONFIG": config,
        "DATA": data,
        "wait_applying": lambda: None,
        "is_readonly_request": lambda api_readonly: api_readonly,
        "translated": lambda key, **variables: "",
        "get_blacklisted_settings": lambda *args, **kwargs: set(),
        "_reserved_default_server": lambda service: False,
    }.items():
        monkeypatch.setattr(MODULE, name, value)
    _inline(monkeypatch, MODULE)
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    app.register_blueprint(MODULE.services)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return app, world, data


FORM = {"csrf_token": "x", "SERVER_NAME": "svc.test", "OLD_SERVER_NAME": "svc.test", "IS_DRAFT": "no", "USE_X": "yes"}


@pytest.mark.parametrize(
    ("url", "view", "arguments"),
    [
        ("/services/svc.test/plugins/general", "services_plugin_page", ("svc.test", "general")),
        ("/services/svc.test/templates/tpl", "services_template_page", ("svc.test", "tpl")),
    ],
    ids=["plugin-page", "template-page"],
)
def test_a_service_plugin_or_template_save_overtaken_by_another_change_is_refused(monkeypatch, url, view, arguments):
    app, world, data = _scoped_service_world(monkeypatch)

    with app.test_request_context(url, method="POST", data=FORM), patch("app.utils.current_user", WRITER):
        getattr(MODULE, view).__wrapped__(*arguments)

    assert world.saved == [], "the save went through over the change another session made"
    assert any("modified by another change" in message for message in _flashed(data)), _flashed(data)


@pytest.mark.parametrize(
    ("url", "view", "arguments"),
    [
        ("/services/svc.test/plugins/general", "services_plugin_page", ("svc.test", "general")),
        ("/services/svc.test/templates/tpl", "services_template_page", ("svc.test", "tpl")),
    ],
    ids=["plugin-page", "template-page"],
)
def test_a_service_plugin_or_template_save_nobody_overtook_goes_through_with_the_token_read_first(monkeypatch, url, view, arguments):
    app, world, data = _scoped_service_world(monkeypatch)
    world.rival = None
    order = []
    api = MODULE.API_CLIENT
    api.get_config_token.side_effect = lambda: (order.append("token"), world.token())[1]
    real_get_service = api.get_service.side_effect
    api.get_service.side_effect = lambda *args, **kwargs: (order.append("read"), real_get_service(*args, **kwargs))[1]

    with app.test_request_context(url, method="POST", data=FORM), patch("app.utils.current_user", WRITER):
        getattr(MODULE, view).__wrapped__(*arguments)

    assert len(world.saved) == 1, _flashed(data)
    assert order.index("token") < order.index("read")


def _global_world(monkeypatch):
    world = _World()
    world.rival = _another_save_lands
    stored = {
        "SERVER_NAME": {"value": "svc.test", "method": "ui", "global": True, "default": ""},
        "SSL_PROTOCOLS": {"value": "TLSv1.2 TLSv1.3", "method": "ui", "global": True, "default": ""},
    }
    api = _world_api(world, stored)
    config = _world_config(world, api, stored)
    config.get_plugins = lambda **kwargs: {"general": {"name": "General", "settings": {"SSL_PROTOCOLS": PLUGIN_SETTINGS["SSL_PROTOCOLS"]}}}
    data = _FakeData(TO_FLASH=[])
    for name, value in {
        "API_CLIENT": api,
        "BW_CONFIG": config,
        "DATA": data,
        "wait_applying": lambda: None,
        "translated": lambda key, **variables: "",
        "get_blacklisted_settings": lambda *args, **kwargs: set(),
    }.items():
        monkeypatch.setattr(GLOBAL_MODULE, name, value)
    _inline(monkeypatch, GLOBAL_MODULE)
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    app.register_blueprint(GLOBAL_MODULE.global_settings)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return app, world, data


@pytest.mark.parametrize(
    ("url", "view", "arguments"),
    [("/global-settings", "global_settings_page", ()), ("/global-settings/plugins/general", "global_settings_plugin_page", ("general",))],
    ids=["global-page", "global-plugin-page"],
)
def test_a_global_save_overtaken_by_another_change_is_refused(monkeypatch, url, view, arguments):
    app, world, data = _global_world(monkeypatch)

    with app.test_request_context(url, method="POST", data={"csrf_token": "x", "SSL_PROTOCOLS": "TLSv1.3"}), patch("app.utils.current_user", WRITER):
        getattr(GLOBAL_MODULE, view).__wrapped__(*arguments)

    assert world.saved == [], "the save went through over the change another session made"
    assert any("modified by another change" in message for message in _flashed(data)), _flashed(data)


def test_a_global_save_nobody_overtook_goes_through_with_the_token_read_first(monkeypatch):
    app, world, data = _global_world(monkeypatch)
    world.rival = None
    order = []
    api = GLOBAL_MODULE.API_CLIENT
    api.get_config_token.side_effect = lambda: (order.append("token"), world.token())[1]
    real_read = api.get_global_settings.side_effect
    api.get_global_settings.side_effect = lambda **kwargs: (order.append("read"), real_read(**kwargs))[1]

    with app.test_request_context("/global-settings", method="POST", data={"csrf_token": "x", "SSL_PROTOCOLS": "TLSv1.3"}), patch(
        "app.utils.current_user", WRITER
    ):
        GLOBAL_MODULE.global_settings_page.__wrapped__()

    assert len(world.saved) == 1, _flashed(data)
    assert order.index("token") < order.index("read")


def test_a_global_save_is_not_queued_when_the_token_cannot_be_read(monkeypatch):
    app, world, data = _global_world(monkeypatch)
    GLOBAL_MODULE.API_CLIENT.get_config_token.side_effect = ApiClientError("boom", 500)
    queued = Mock()
    monkeypatch.setattr(GLOBAL_MODULE, "submit_config_task", queued)
    monkeypatch.setattr(GLOBAL_MODULE, "handle_error", lambda message, *_args, **_kwargs: (message, 400))

    with app.test_request_context("/global-settings", method="POST", data={"csrf_token": "x", "SSL_PROTOCOLS": "TLSv1.3"}), patch(
        "app.utils.current_user", WRITER
    ):
        GLOBAL_MODULE.global_settings_page.__wrapped__()

    assert not queued.called
