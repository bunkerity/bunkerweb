"""Services › Configuration: the route context and the refusals the page relies on.

- the header card (`service_header_context`) and the Execution order tab (`execution_order_context`);
- /services/new refuses a taken name before anything is queued, back on the form;
- a RAW save that sets one key twice with different values is refused and names the key;
- the header's Move to draft / Put online lands back on the service;
- the reserved default server reads as built in on the services list;
- the band partial renders one part per tab.

Harness: the loader of `test_service_new_name_feedback.py`.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from flask import Flask, get_flashed_messages
from jinja2 import Environment, FileSystemLoader
from werkzeug.datastructures import MultiDict

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = REPO_ROOT / "src" / "ui" / "app" / "templates"


def _import_services_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DATA = Mock()
    dependencies.CORE_PLUGINS_PATH = REPO_ROOT / "src" / "common" / "core"
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    module_name = "app.routes._services_test_config_page"
    spec = importlib.util.spec_from_file_location(module_name, REPO_ROOT / "src" / "ui" / "app" / "routes" / "services.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


MODULE = _import_services_module()


class _FakeData(dict):
    def load_from_file(self):
        pass


@pytest.fixture
def route_app(monkeypatch):
    api = Mock()
    api.readonly = False
    bw_config = Mock()
    bw_config.get_plugins_settings.return_value = {}
    bw_config.get_config.return_value = {"SERVER_NAME": "app.example.com www.example.com"}
    executor = Mock()
    monkeypatch.setattr(MODULE, "API_CLIENT", api)
    monkeypatch.setattr(MODULE, "BW_CONFIG", bw_config)
    monkeypatch.setattr(MODULE, "DATA", _FakeData(TO_FLASH=[]))
    monkeypatch.setattr(MODULE, "submit_config_task", executor.submit)
    monkeypatch.setattr(MODULE, "is_readonly_request", lambda api_readonly: api_readonly)
    monkeypatch.setattr(MODULE, "translated", lambda key, **variables: f"[{key}]")
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(MODULE.services)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return app, executor


# ---------------------------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("posted", ["app.example.com", "www.example.com other.example.com"])
def test_a_taken_name_is_refused_before_anything_is_queued(route_app, posted):
    app, executor = route_app

    with app.test_request_context("/services/new?mode=compose", method="POST", data={"csrf_token": "x", "SERVER_NAME": posted, "OLD_SERVER_NAME": ""}):
        response = MODULE.services_service_page.__wrapped__("new")
        messages = get_flashed_messages(with_categories=True)

    assert not executor.submit.called, "a taken name was queued, through /loading, anyway"
    assert response.status_code == 302 and response.location.endswith("/services/new")
    assert ("error", "[services.flash.service_already_exists]") in messages


def test_a_clone_refused_for_a_taken_name_keeps_its_source(route_app):
    app, executor = route_app

    with app.test_request_context(
        "/services/new?mode=compose&clone=app.example.com", method="POST", data={"csrf_token": "x", "SERVER_NAME": "www.example.com", "OLD_SERVER_NAME": ""}
    ):
        response = MODULE.services_service_page.__wrapped__("new")

    assert not executor.submit.called
    assert response.location.endswith("/services/new?clone=app.example.com")


def test_a_free_name_is_still_queued(route_app):
    app, executor = route_app

    with app.test_request_context(
        "/services/new?mode=compose", method="POST", data={"csrf_token": "x", "SERVER_NAME": "free.example.com", "OLD_SERVER_NAME": ""}
    ):
        MODULE.services_service_page.__wrapped__("new")

    assert executor.submit.called


def test_a_raw_key_set_twice_with_two_values_is_refused_and_named(route_app):
    app, executor = route_app
    data = MultiDict([("csrf_token", "x"), ("SERVER_NAME", "app.example.com"), ("USE_GZIP", "no"), ("USE_GZIP", "maybe"), ("USE_CORS", "no")])

    with app.test_request_context("/services/app.example.com?mode=raw", method="POST", data=data):
        response = MODULE.services_service_page.__wrapped__("app.example.com")
        messages = get_flashed_messages(with_categories=True)

    assert not executor.submit.called, "the second USE_GZIP line was dropped and the save went on"
    assert ("error", "[services.flash.raw_repeated_settings]") in messages
    assert response.status_code == 302 and response.location.endswith("/services/app.example.com?mode=raw")


def test_the_repeated_key_message_names_every_repeated_key(route_app, monkeypatch):
    app, _ = route_app
    monkeypatch.setattr(MODULE, "translated", lambda key, **variables: None)
    data = MultiDict([("csrf_token", "x"), ("USE_GZIP", "no"), ("USE_GZIP", "maybe"), ("USE_CORS", "yes"), ("USE_CORS", "no")])

    with app.test_request_context("/services/app.example.com?mode=raw", method="POST", data=data):
        MODULE.services_service_page.__wrapped__("app.example.com")
        messages = get_flashed_messages()

    assert any("USE_CORS, USE_GZIP" in message for message in messages), messages


def test_a_raw_key_repeated_with_the_same_value_is_not_refused(route_app):
    app, executor = route_app
    data = MultiDict([("csrf_token", "x"), ("SERVER_NAME", "app.example.com"), ("OLD_SERVER_NAME", "app.example.com"), ("USE_GZIP", "no"), ("USE_GZIP", "no")])

    with app.test_request_context("/services/app.example.com?mode=raw", method="POST", data=data):
        MODULE.services_service_page.__wrapped__("app.example.com")

    assert executor.submit.called


@pytest.mark.parametrize(
    ("form", "landing"),
    [
        ({"return_to": "service"}, "/services/app.example.com"),
        ({}, "/services"),
    ],
)
def test_the_header_status_switch_lands_back_on_the_service(route_app, form, landing):
    app, executor = route_app

    with app.test_request_context("/services/convert", method="POST", data={"csrf_token": "x", "services": "app.example.com", "convert_to": "draft"} | form):
        response = MODULE.services_convert.__wrapped__()

    assert executor.submit.called
    assert f"next={landing.replace('/', '%2F')}&" in response.location or f"next={landing}&" in response.location


def test_return_to_is_ignored_for_several_services(route_app):
    app, _ = route_app

    with app.test_request_context(
        "/services/convert",
        method="POST",
        data={"csrf_token": "x", "services": "app.example.com,www.example.com", "convert_to": "draft", "return_to": "service"},
    ):
        response = MODULE.services_convert.__wrapped__()

    assert "app.example.com" not in response.location.split("next=")[1].split("&")[0]


# ---------------------------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------------------------


def test_the_reserved_default_server_reads_as_built_in_on_the_list():
    rows = MODULE._service_rows(
        [
            {"id": "default-server", "method": "wizard"},
            {"id": "default-server-ish.example.com", "method": "wizard"},
            {"id": "app.example.com", "method": "ui"},
        ]
    )

    assert [row["method"] for row in rows] == ["default", "wizard", "ui"]


def test_the_header_context_follows_the_services_list_row():
    rows = [
        {"id": "app.example.com", "method": "ui", "is_draft": True, "security_mode": "detect", "last_update": "2026-11-17T10:00:00"},
        {"id": "sched.example.com", "method": "scheduler", "is_draft": False},
        {"id": "default-server", "method": "wizard", "is_draft": False},
    ]

    app = MODULE.service_header_context("app.example.com", rows, {})
    assert app["is_draft"] is True and app["security_mode"] == "detect" and app["method"] == "ui" and app["convertible"] is True
    assert app["last_update"].startswith("2026-11-17T")

    # Only a UI or API service can be switched from here, and never the reserved default server.
    assert MODULE.service_header_context("sched.example.com", rows, {})["convertible"] is False
    reserved = MODULE.service_header_context("default-server", rows, {})
    assert reserved["method"] == "default" and reserved["convertible"] is False

    # /services/new has no header card.
    assert MODULE.service_header_context("", rows, {}) == {}


def test_the_header_context_falls_back_to_the_settings_when_the_list_is_unreadable():
    config = {"IS_DRAFT": {"value": "yes"}, "SECURITY_MODE": {"value": "detect"}, "SERVER_NAME": {"value": "app.example.com", "method": "autoconf"}}

    header = MODULE.service_header_context("app.example.com", [], config)

    assert header["is_draft"] is True and header["security_mode"] == "detect" and header["method"] == "autoconf"
    assert header["convertible"] is False


_SETTINGS = {
    "PLUGINS_ORDER_SET": {"default": "sessions"},
    "PLUGINS_ORDER_ACCESS": {"default": "ssl whitelist"},
    "PLUGINS_ORDER_SSL_CERTIFICATE": {"default": ""},
    "PLUGINS_ORDER_HEADER": {"default": "headers"},
    "PLUGINS_ORDER_LOG": {"default": "metrics"},
    "PLUGINS_ORDER_PREREAD": {"default": "whitelist"},
    "PLUGINS_ORDER_LOG_STREAM": {"default": "metrics"},
}
_PLUGINS = {
    "ssl": {"name": "SSL", "description": "TLS."},
    "whitelist": {"name": "Whitelist"},
    "limit": {"name": "Limit"},
    "sessions": {"name": "Sessions"},
    "headers": {"name": "Headers"},
    "metrics": {"name": "Metrics"},
}


def test_the_execution_order_lists_the_setting_then_its_default_then_order_json(monkeypatch):
    monkeypatch.setattr(MODULE, "is_plugin_active_for_service", lambda plugin_id, name, config, attachments: plugin_id != "limit")
    config = {"PLUGINS_ORDER_ACCESS": {"value": "whitelist ghost", "method": "ui"}}

    phases = MODULE.execution_order_context(config, _SETTINGS, _PLUGINS, {"access": ["ssl", "whitelist", "limit"]}, {}, is_stream=False)

    assert [phase["suffix"] for phase in phases] == ["SET", "ACCESS", "SSL_CERTIFICATE", "HEADER", "LOG"]
    access = phases[1]
    assert access["key"] == "PLUGINS_ORDER_ACCESS" and access["phase"] == "access"
    assert access["value"] == ["whitelist", "ghost"] and access["default"] == ["ssl", "whitelist"]
    # Setting first, then its default, then order.json -- each id once.
    assert [candidate["id"] for candidate in access["candidates"]] == ["whitelist", "ghost", "ssl", "limit"]
    by_id = {candidate["id"]: candidate for candidate in access["candidates"]}
    # An id that names no installed plugin is still shown, never dropped, and never "running".
    assert by_id["ghost"]["installed"] is False and by_id["ghost"]["active"] is False
    assert by_id["limit"]["active"] is False and by_id["ssl"]["active"] is True
    assert by_id["ssl"]["description"] == "TLS."
    assert access["locked"] is False


def test_an_unset_phase_shows_its_default_and_a_foreign_method_locks_it(monkeypatch):
    monkeypatch.setattr(MODULE, "is_plugin_active_for_service", lambda *args: True)
    config = {
        "PLUGINS_ORDER_SET": {"value": "sessions", "method": "scheduler"},
        "PLUGINS_ORDER_HEADER": {"value": "headers", "method": "scheduler", "global": True},
    }

    phases = {phase["suffix"]: phase for phase in MODULE.execution_order_context(config, _SETTINGS, _PLUGINS, {}, {}, is_stream=False)}

    assert phases["LOG"]["value"] == ["metrics"]
    assert phases["SET"]["locked"] is True
    # A global value inherited by the service can still be overridden for it.
    assert phases["HEADER"]["locked"] is False


def test_a_stream_service_orders_its_own_phases(monkeypatch):
    monkeypatch.setattr(MODULE, "is_plugin_active_for_service", lambda *args: True)

    phases = MODULE.execution_order_context({}, _SETTINGS, _PLUGINS, {}, {}, is_stream=True)

    assert [phase["suffix"] for phase in phases] == ["PREREAD", "SSL_CERTIFICATE", "LOG_STREAM"]


# ---------------------------------------------------------------------------------------------
# The band partial, one part per tab
# ---------------------------------------------------------------------------------------------


def _render_band(band_part=None):
    from app.utils import is_editable_method  # noqa: E402 -- the ui tests put src/ui on sys.path

    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals["csrf_token"] = lambda: "test-csrf-token"
    env.globals["url_for"] = lambda endpoint, **kwargs: f"/{endpoint}"
    env.globals["is_editable_method"] = is_editable_method
    env.globals["plugin_text"] = lambda plugin_id, key, fallback="": fallback
    context = {
        "service_id": "app.example.com",
        "attachments": {family: {"items": [], "error": None} for family in ("upstream", "certificate", "redirect", "workflow")},
        "attach_candidates": {},
        "templates": {"low": {"name": "Low", "settings": {"A": 1, "B": 2}}},
        "config": {"USE_TEMPLATE": {"value": "low", "method": "ui"}},
    }
    if band_part:
        context["band_part"] = band_part
    return env.get_template("models/service_resources_band.html").render(**context)


def test_each_tab_renders_only_its_own_part():
    template = _render_band("template")
    attachments = _render_band("attachments")
    both = _render_band()

    assert 'id="service-template-layers"' in template and 'id="service-resources-band"' not in template
    assert 'id="attach-resource-modal"' not in template
    assert 'id="service-resources-band"' in attachments and 'id="service-template-layers"' not in attachments
    assert 'id="attach-resource-modal"' in attachments
    assert 'id="service-template-layers"' in both and 'id="service-resources-band"' in both


def test_the_template_save_button_submits_the_compose_form_and_posts_nothing_itself():
    html = _render_band("template")

    assert 'form="compose-form"' in html and 'data-svcc-save="template"' in html
    assert "name=" not in html.split('id="service-template-layers"')[0].split("svcc-toolbar")[-1]
    # The settings count comes from the template itself, not from a mock.
    assert 'data-count="2"' in html


def test_the_order_inputs_join_the_compose_form_only_through_the_form_attribute():
    source = (REPO_ROOT / "src" / "ui" / "app" / "static" / "js" / "pages" / "service-resources.js").read_text(encoding="utf-8")

    block = source[source.index("const syncInputs") : source.index("const node =")]
    assert 'form: "compose-form"' in block
    # Only the phases that differ from what is stored get an input.
    assert "changedPhases().forEach" in block
