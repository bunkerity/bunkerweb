"""Global settings must be savable from Advanced and RAW.

The page has no template fields, yet ``plugins-settings.js`` fell back to ``low`` there and posted ``USE_TEMPLATE=low``, which the
route refuses (``USE_TEMPLATE`` is not editable on the global page), dropping the whole save.

The fields come from the real ``global_settings.html`` and its two panes rendered with the real settings catalog, the shipped save
handler runs under node on the jQuery stand-in, and what it posts goes through the real route and the real ``check_variables``.
"""

import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

import pytest
from _u2_helpers import node_runs_es_modules, run_dom
from flask import Flask
from jinja2 import Environment, FileSystemLoader

from app.html_pattern import v_safe_pattern
from app.models.config import Config
from app.raw_drafts import REDACTED_ENV_PREFIX, REDACTED_FORM_FIELD, env_setting_line
from app.utils import get_blacklisted_settings, get_filtered_settings, get_multiples, is_editable_method

pytestmark = pytest.mark.skipif(not node_runs_es_modules(), reason="node 22.7 or newer is required")

ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = ROOT / "src/ui/app/templates"
SETTINGS = json.loads((ROOT / "src/common/settings.json").read_text(encoding="utf-8"))
SERVER_NAME = "app.example.com"


def _stored_config():
    """What ``DB.get_config(global_only=True, methods=True)`` returns on an untouched instance with one service."""
    config = {name: {"value": data["default"], "method": "default", "global": True} for name, data in SETTINGS.items()}
    config["SERVER_NAME"] = {"value": SERVER_NAME, "method": "scheduler", "global": True}
    return config


def _page_html(mode):
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    env.filters["v_safe_pattern"] = v_safe_pattern
    context = {
        "config": _stored_config(),
        "raw_draft_config": _stored_config(),
        "plugins": {"general": {"id": "general", "name": "General", "description": "d", "type": "core", "page": False, "settings": SETTINGS}},
        "get_filtered_settings": get_filtered_settings,
        "get_multiples": get_multiples,
        "get_blacklisted_settings": get_blacklisted_settings,
        "blacklisted_settings": get_blacklisted_settings(True),
        "is_editable_method": is_editable_method,
        "current_endpoint": "global-settings",
        "mode": mode,
        "type": "all",
        "clone": False,
        "is_readonly": False,
        "user_readonly": False,
        "is_pro_version": False,
        "is_draft": "no",
        "service_method": "ui",
        "templates": {},
        "draft_config": None,
        "plugin_types": {"core": {"icon": "i", "text-class": "", "title-class": ""}},
        "pro_diamond_url": "/pro.svg",
        "is_plugin_active": lambda *args, **kwargs: True,
        "request": type("Request", (), {"is_secure": True})(),
        "url_for": lambda *args, **kwargs: "/x",
        "csrf_token": lambda: "csrf-proof",
        "env_setting_line": env_setting_line,
        "redacted_env_prefix": REDACTED_ENV_PREFIX,
        "redacted_form_field": REDACTED_FORM_FIELD,
    }
    # The page extends the dashboard: render its own fields (everything before the panes), then each pane.
    source = (TEMPLATES / "global_settings.html").read_text(encoding="utf-8")
    header = source[source.index("{% block content %}") + len("{% block content %}") : source.index('<div class="tab-content')]  # noqa: E203
    panes = [env.get_template(f"models/{name}.html").render(context) for name in ("plugins_settings", "plugins_settings_raw")]
    return env.from_string(header).render(context), *panes


class Page(HTMLParser):
    """The fields by id, and the named controls with what a browser would report as their value."""

    def __init__(self, html):
        super().__init__()
        self.fields = {}
        self.controls = []
        self.textarea = self.select = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = {key: value or "" for key, value in attrs}
        if tag == "input":
            if attrs.get("id"):
                self.fields[attrs["id"]] = attrs.get("value", "")
            if attrs.get("name"):
                self.controls.append({"tag": tag, "attrs": attrs, "value": attrs.get("value", ""), "checked": "checked" in attrs})
        elif tag == "textarea" and attrs.get("id"):
            self.textarea = attrs["id"]
            self.fields[self.textarea] = ""
        elif tag == "select" and attrs.get("name"):
            self.select = {"tag": tag, "attrs": attrs, "value": "", "checked": False}
            self.controls.append(self.select)
        elif tag == "option" and self.select and "selected" in attrs:
            self.select["value"] = attrs.get("value", "")

    def handle_data(self, data):
        if self.textarea:
            self.fields[self.textarea] += data

    def handle_endtag(self, tag):
        if tag == "textarea":
            self.textarea = None
        elif tag == "select":
            self.select = None


DRIVER = r"""
Jq.prototype.has = function () { return this; };
for (const [id, value] of Object.entries(scenario.fields)) registry[`#${id}`] = [el({ value, dataset: {} })];
const controls = scenario.controls.map(({ tag, attrs, value, checked }) =>
  el({ tag, attrs, value, props: { checked }, data: { original: attrs['data-original'], default: attrs['data-default'] } }));
registry["div[id^='navs-plugins-']"] = [el({ attrs: { id: 'navs-plugins-general' }, finds: { 'input, select': controls, '.plugin-setting': controls } })];
window.location.pathname = '/en/global-settings';
window.location.href = 'http://localhost/en/global-settings';
await import(pathToFileURL(process.argv[2] + '/plugins-settings.js').href);
const save = handlers.find((h) => h.selector === '.save-settings' && h.event === 'click');
if (!save) throw new Error('missing save handler');
await save.fn.call(el({}));
console.log(JSON.stringify({ fields: globalThis.submitted?.children.map((e) => [e.attrs.name, e.value]) || [] }));
process.exit(0);
"""


def _posted(tmp_path, mode):
    """The fields the save button posts after the user set LOG_LEVEL to ``info``."""
    header, advanced, raw = _page_html(mode)
    page = Page(header + advanced + raw)
    # Only the Advanced pane is collected from the controls: the RAW pane is its text.
    controls = Page(advanced).controls
    if mode == "raw":
        page.fields["raw-config"] += "\r\nLOG_LEVEL=info"
    else:
        next(control for control in controls if control["attrs"]["name"] == "LOG_LEVEL")["value"] = "info"
    return dict(run_dom(tmp_path, DRIVER, {"fields": page.fields, "controls": controls})["fields"])


def _post_to_route(monkeypatch, tmp_path, mode, fields):
    """Run the real POST handler on ``fields``; return what reached the save and the flashed messages."""
    stored = _stored_config()
    db = MagicMock(readonly=False)
    db.get_config.side_effect = lambda **_: {key: dict(value) for key, value in stored.items()}
    data = type("Data", (dict,), {"load_from_file": lambda self: None, "file_path": tmp_path / "ui_data.json"})(TO_FLASH=[])
    bw_config = Config.__new__(Config)
    bw_config._Config__data = data
    bw_config._Config__ignore_regex_check = False
    bw_config.get_plugins_settings = lambda: SETTINGS
    bw_config.edit_global_conf = MagicMock(return_value=("", 0))

    deps = ModuleType("app.dependencies")  # the real one would build a database at import time
    deps.__getattr__ = lambda name: MagicMock()
    deps.DB, deps.DATA, deps.BW_CONFIG = db, data, bw_config
    monkeypatch.setitem(sys.modules, "app.dependencies", deps)
    for name in [name for name in sys.modules if name.startswith("app.routes")]:
        monkeypatch.delitem(sys.modules, name)
    from app.routes import global_settings as route

    monkeypatch.setattr(route, "submit_config_task", lambda task, *args: task(*args))
    monkeypatch.setattr(route, "wait_applying", lambda: None)
    monkeypatch.setattr(route, "url_for", lambda *args, **kwargs: "/x")
    with Flask(__name__).test_request_context(f"/global-settings?mode={mode}", method="POST", data=fields):
        route.global_settings_page.__wrapped__()
    return bw_config.edit_global_conf.call_args, data["TO_FLASH"]


@pytest.mark.parametrize("mode", ["raw", "advanced"])
def test_global_settings_save_posts_no_template_and_is_accepted(tmp_path, monkeypatch, mode):
    fields = _posted(tmp_path, mode)
    assert fields["LOG_LEVEL"] == "info"

    saved, flashed = _post_to_route(monkeypatch, tmp_path, mode, fields)
    assert [message for message in flashed if message["type"] == "error"] == []
    assert "USE_TEMPLATE" not in fields
    assert saved is not None and saved.args[0]["LOG_LEVEL"] == "info"
    assert {"content": "Global settings successfully saved.", "type": "success"} in flashed
