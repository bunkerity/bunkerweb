"""Services › Configuration › Easy mode, design port part A, lane P-EASY (wave 29). Rows SC-2 and WZ-10 of `report-DESIGN-SYNC2-A.md`.

Decision D1 (2026-11-27): the service page offers Easy, Compose and Raw. Easy is the guided mode built from the steps of the service's
templates. For several templates the rule is the one the design implements (product-owner card BW-2615 is still open on it, so it lives in
one function, `service_easy.layer_value`): layers apply in ladder order and a later layer wins; a value the administrator set by hand on
the service always wins; a per-template picker chooses whose steps are shown; a field whose value a later layer or a manual edit replaced
carries an "Overridden" badge, and a manual edit carries "Reset to template", which removes the service override.

Four halves:

- the rule (`app/models/service_easy.py`), a pure function of the template catalog and the service;
- the markup (`models/service_easy_pane.html`, `models/mode_pills.html`), rendered for real;
- the script (`static/js/components/svc-easy.js`), the REAL file run over a ``domino`` document on the rendered markup. Skipped when node or
  ``domino`` is absent: point ``BW_TEST_DOMINO`` at a ``domino`` package. Skipped, it proves nothing: run it with the variable set;
- the route (`routes/services.py`): which mode a GET opens, and what the Easy save queues.

What an Easy edit does to the database is pinned in `test_service_easy_reset_db.py`.

``BW_EASY_UI_ROOT`` points the whole file at another copy of ``src/ui/app`` (used to run it against the unfixed files for the RED proof).
"""

import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from shutil import which
from subprocess import run
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from flask import Flask
from jinja2 import Environment, FileSystemLoader
from ui_data_fakes import MemoryUIData as _FakeData

REPO_ROOT = Path(__file__).resolve().parents[3]
APP = Path(os.environ.get("BW_EASY_UI_ROOT") or REPO_ROOT / "src" / "ui" / "app")
TEMPLATES = APP / "templates"
SCRIPT = APP / "static" / "js" / "components" / "svc-easy.js"
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or REPO_ROOT / "node_modules" / "domino")
needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

sys.path.insert(0, str(REPO_ROOT / "src" / "ui"))
from app.html_pattern import v_safe_pattern  # noqa: E402
from app.utils import is_editable_method  # noqa: E402


# ---------------------------------------------------------------------------------------------
# Fixtures: a catalog, a service, the plugin settings
# ---------------------------------------------------------------------------------------------
def _rule():
    """The module under test, loaded from APP so the RED run can point at a tree without it (each test then fails by itself)."""
    path = APP / "models" / "service_easy.py"
    spec = importlib.util.spec_from_file_location("service_easy_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CATALOG = {
    # `low` sets MODE, FLAG and LEVEL; `high` is applied after it and sets MODE and RATE again.
    "low": {
        "name": "Low",
        "dom_id": "low",
        "plugin_id": None,
        "settings": {"MODE": "detect", "FLAG": "yes", "LEVEL": "5", "RATE": "10r/s", "EXTRA": "x"},
        "steps": [
            {"title": "Protection", "subtitle": "WAF and flags", "settings": ["MODE", "FLAG"], "configs": []},
            {"title": "Limits", "subtitle": "Rates", "settings": ["RATE", "LEVEL"], "configs": ["server-http/limits.conf"]},
        ],
    },
    "high": {
        "name": "High",
        "dom_id": "high",
        "plugin_id": None,
        "settings": {"MODE": "block", "RATE": "2r/s"},
        "steps": [
            {"title": "Protection", "subtitle": "", "settings": ["MODE"], "configs": []},
            {"title": "Limits", "subtitle": "", "settings": ["RATE"], "configs": []},
        ],
    },
    "bare": {"name": "Bare", "dom_id": "bare", "plugin_id": None, "settings": {"MODE": "off"}, "steps": []},
}

SETTINGS = {
    "MODE": {
        "id": "mode",
        "label": "Mode",
        "help": "How it reacts.",
        "type": "select",
        "select": ["off", "detect", "block", "custom"],
        "default": "off",
        "regex": "^.*$",
    },
    "FLAG": {"id": "flag", "label": "Flag", "help": "", "type": "check", "default": "no", "regex": "^(yes|no)$"},
    "LEVEL": {"id": "level", "label": "Level", "help": "", "type": "number", "default": "1", "regex": r"^\d+$"},
    "RATE": {"id": "rate", "label": "Rate", "help": "Requests per second.", "type": "text", "default": "1r/s", "regex": r"^\d+r/[smhd]$"},
    "EXTRA": {"id": "extra", "label": "Extra", "help": "", "type": "text", "default": "", "regex": "^.*$"},
    "SECRET": {"id": "secret", "label": "Secret", "help": "", "type": "password", "default": "", "regex": "^.*$"},
    "BODY": {"id": "body", "label": "Body", "help": "", "type": "file", "default": "", "regex": "^[\\s\\S]*$"},
    "ITEM": {"id": "item", "label": "Item", "help": "", "type": "text", "default": "", "regex": "^.*$"},
}


def _entry(value, method="default", *, template=None, glob=False):
    return {"value": value, "method": method, "global": glob, "default": value, "template": template}


def _service(layers="low high", **own):
    """A service the way `get_service(full=True, methods=True)` returns it: layer values as `default`, own rows as `ui`."""
    config = {
        "USE_TEMPLATE": _entry(layers, "ui"),
        "MODE": _entry("block", template="high"),
        "FLAG": _entry("yes", template="low"),
        "LEVEL": _entry("5", template="low"),
        "RATE": _entry("2r/s", template="high"),
        "EXTRA": _entry("x", template="low"),
    }
    for key, value in own.items():
        config[key] = _entry(value, "ui")
    return config


def _context(config=None, catalog=None, **kwargs):
    return _rule().easy_context(config or _service(), catalog or CATALOG, SETTINGS, **kwargs)


# ---------------------------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------------------------
def test_the_last_layer_wins_a_setting_two_templates_set():
    rule = _rule()

    assert rule.layer_value(["low", "high"], CATALOG, "MODE") == ("high", "block")
    assert rule.layer_value(["high", "low"], CATALOG, "MODE") == ("low", "detect")


def test_a_setting_only_one_layer_sets_comes_from_that_layer_and_one_no_layer_sets_has_none():
    rule = _rule()

    assert rule.layer_value(["low", "high"], CATALOG, "LEVEL") == ("low", "5")
    assert rule.layer_value(["low", "high"], CATALOG, "SECRET") is None
    assert rule.layers_setting(["low", "high"], CATALOG, "MODE") == [("low", "detect"), ("high", "block")]


def test_a_template_listed_twice_applies_where_it_is_listed_last():
    assert _rule().ladder("low high low", CATALOG) == ["high", "low"]


def test_a_template_the_catalog_does_not_know_is_not_a_layer():
    assert _rule().ladder("low gone high", CATALOG) == ["low", "high"]
    assert _rule().ladder("", CATALOG) == []


def test_a_service_without_a_template_is_unavailable_and_says_why():
    context = _context({"USE_TEMPLATE": _entry("", "ui")})

    assert context["available"] is False
    assert context["reason"] == "no_template"
    assert context["templates"] == []


def test_a_service_whose_templates_have_no_step_is_unavailable_and_says_why():
    context = _context(_service("bare"))

    assert context["available"] is False
    assert context["reason"] == "no_steps"


def test_the_templates_are_listed_in_ladder_order_and_only_those_with_steps():
    context = _context(_service("high bare low"))

    assert [t["id"] for t in context["templates"]] == ["high", "low"]
    assert context["initial"] == "high"
    assert [s["title"] for s in context["templates"][1]["steps"] if not s["free"]] == ["Protection", "Limits"]


def test_a_setting_two_templates_list_is_one_field_with_one_value():
    context = _context()

    mode = context["fields"]["MODE"]
    assert mode["value"] == "block"
    assert [layer["id"] for layer in mode["layers"]] == ["low", "high"]
    assert mode["winner"] == "high"
    assert mode["base"] == "block"
    assert sum(1 for t in context["templates"] for s in t["steps"] for row in s["fields"] if row["key"] == "MODE") == 2


def test_a_value_set_by_hand_wins_over_every_layer():
    field = _context(_service(MODE="custom"))["fields"]["MODE"]

    assert field["value"] == "custom"
    assert field["own"] is True and field["changed"] is True
    # What a reset goes back to is the layers' value, here the last layer's.
    assert field["base"] == "block" and field["winner"] == "high"


def test_a_value_equal_to_the_layers_is_not_overridden():
    field = _context(_service(MODE="block"))["fields"]["MODE"]

    assert field["own"] is True
    assert field["changed"] is False


def test_a_value_that_comes_from_elsewhere_is_not_the_services_to_reset():
    config = _service()
    config["RATE"] = _entry("9r/s", "ui", glob=True)

    field = _context(config)["fields"]["RATE"]

    assert field["own"] is False and field["changed"] is False
    assert field["resettable"] is False


def test_a_service_value_with_a_layer_behind_it_can_be_reset():
    assert _context(_service(RATE="9r/s"))["fields"]["RATE"]["resettable"] is True
    assert _context()["fields"]["RATE"]["resettable"] is True


@pytest.mark.parametrize(
    "template, key, kind, names",
    [
        ("low", "MODE", "later", ["High"]),  # low sets it, high is applied later and wins
        ("high", "MODE", "wins", ["Low"]),  # high sets it and wins over low
        ("low", "FLAG", "set", ["Low"]),  # only low sets it
        ("high", "RATE", "wins", ["Low"]),
        ("low", "RATE", "later", ["High"]),
    ],
)
def test_each_template_shows_where_the_value_comes_from(template, key, kind, names):
    context = _context()

    steps = next(t for t in context["templates"] if t["id"] == template)["steps"]
    tag = next(row["tag"] for step in steps for row in step["fields"] if row["key"] == key)
    assert tag == {"kind": kind, "names": names}


def test_a_setting_a_step_lists_without_the_template_setting_it_names_the_layer_that_does():
    catalog = {**CATALOG, "high": {**CATALOG["high"], "steps": [{"title": "P", "subtitle": "", "settings": ["MODE", "LEVEL"], "configs": []}]}}

    steps = next(t for t in _context(catalog=catalog)["templates"] if t["id"] == "high")["steps"]
    tag = next(row["tag"] for row in steps[0]["fields"] if row["key"] == "LEVEL")
    assert tag == {"kind": "other", "names": ["Low"]}


def test_a_setting_no_layer_sets_carries_the_default_tag_and_cannot_be_reset():
    catalog = {**CATALOG, "high": {**CATALOG["high"], "steps": [{"title": "P", "subtitle": "", "settings": ["ITEM"], "configs": []}]}}

    context = _context(catalog=catalog)

    tag = next(t for t in context["templates"] if t["id"] == "high")["steps"][0]["fields"][0]["tag"]
    assert tag["kind"] == "default"
    assert context["fields"]["ITEM"]["resettable"] is False


def test_the_settings_a_template_applies_outside_its_steps_are_one_more_step_shown_last():
    low = next(t for t in _context()["templates"] if t["id"] == "low")

    assert [s["free"] for s in low["steps"]] == [False, False, True]
    assert [row["key"] for row in low["steps"][-1]["fields"]] == ["EXTRA"]


def test_what_the_page_owns_and_what_has_no_definition_is_never_offered():
    catalog = {
        "low": {
            **CATALOG["low"],
            "settings": {"SERVER_NAME": "x", "USE_TEMPLATE": "y", "BLOCKED": "z", "UNKNOWN": "w", "MODE": "off"},
            "steps": [{"title": "S", "subtitle": "", "settings": ["SERVER_NAME", "USE_TEMPLATE", "BLOCKED", "UNKNOWN", "MODE"], "configs": []}],
        }
    }
    settings = {**SETTINGS, "BLOCKED": SETTINGS["EXTRA"], "SERVER_NAME": SETTINGS["EXTRA"], "USE_TEMPLATE": SETTINGS["EXTRA"]}

    context = _rule().easy_context(_service("low"), catalog, settings, skip={"BLOCKED"})

    assert list(context["fields"]) == ["MODE"]


def test_a_numbered_setting_is_read_through_its_base_definition():
    catalog = {"low": {**CATALOG["low"], "settings": {"ITEM_1": "a"}, "steps": [{"title": "S", "subtitle": "", "settings": ["ITEM_1"], "configs": []}]}}
    config = {"USE_TEMPLATE": _entry("low", "ui"), "ITEM_1": _entry("a", template="low")}

    field = _rule().easy_context(config, catalog, SETTINGS)["fields"]["ITEM_1"]

    assert field["label"] == "Item" and field["value"] == "a"


def test_a_step_that_only_carries_custom_configs_is_kept_and_an_empty_one_is_dropped():
    catalog = {
        "low": {
            **CATALOG["low"],
            "steps": [
                {"title": "Configs", "subtitle": "", "settings": [], "configs": ["server-http/a.conf"]},
                {"title": "Empty", "subtitle": "", "settings": [], "configs": []},
                {"title": "Real", "subtitle": "", "settings": ["MODE"], "configs": []},
            ],
            "settings": {"MODE": "off"},
        }
    }

    steps = _context(_service("low"), catalog)["templates"][0]["steps"]

    assert [s["title"] for s in steps] == ["Configs", "Real"]
    assert steps[0]["configs"] == ["server-http/a.conf"]


def test_a_file_setting_is_flagged_and_a_method_the_ui_cannot_edit_locks_the_field():
    catalog = {
        **CATALOG,
        "low": {
            **CATALOG["low"],
            "settings": {"BODY": "", "MODE": "off"},
            "steps": [{"title": "S", "subtitle": "", "settings": ["BODY", "MODE"], "configs": []}],
        },
    }
    config = {"USE_TEMPLATE": _entry("low", "ui"), "BODY": _entry("", template="low"), "MODE": _entry("detect", "autoconf")}

    fields = _rule().easy_context(config, catalog, SETTINGS)["fields"]

    assert fields["BODY"]["file"] is True
    assert fields["MODE"]["locked"] is True and fields["MODE"]["method"] == "autoconf"
    assert fields["BODY"]["locked"] is False


def test_a_read_only_session_locks_every_field():
    context = _context(read_only=True)

    assert all(field["locked"] for field in context["fields"].values())
    assert context["read_only"] is True


# ---------------------------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------------------------
_EN = None


def _english(key, **variables):
    global _EN
    if _EN is None:
        _EN = json.loads((REPO_ROOT / "src" / "ui" / "app" / "static" / "locales" / "en.json").read_text(encoding="utf-8"))
    node = _EN
    for part in key.split("."):
        node = node[part]
    return re.sub(r"{{(\w+)}}", lambda match: str(variables.get(match.group(1), "")), node)


class _Args(dict):
    def to_dict(self):
        return dict(self)


class _Request:
    def __init__(self, args=None, blueprint="services"):
        self.args = _Args(args or {})
        self.blueprint = blueprint


def _env():
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.filters["v_safe_pattern"] = v_safe_pattern
    env.globals.update(
        csrf_token=lambda: "csrf-value",
        url_for=lambda endpoint, **kwargs: "/" + endpoint,
        plugin_text=lambda plugin_id, key, fallback="": fallback,
        setting_text=lambda setting_id, field, fallback="": fallback,
        is_editable_method=is_editable_method,
    )
    env.globals["_"] = lambda key, **variables: _english(key, **variables)
    return env


def _pane(config=None, *, args=None, is_readonly=False, catalog=None, is_draft="no", **kwargs):
    easy = _context(config, catalog, read_only=is_readonly, **kwargs)
    return (
        _env()
        .get_template("models/service_easy_pane.html")
        .render(
            easy=easy,
            request=_Request(args),
            service_id="app.example.com",
            is_draft=is_draft,
            is_readonly=is_readonly,
            user_readonly=False,
        )
    )


def _pills(mode="compose", *, easy=None, blueprint="services", args=None):
    return (
        _env()
        .get_template("models/mode_pills.html")
        .render(
            request=_Request(args, blueprint=blueprint),
            pane_blueprint=blueprint,
            mode=mode,
            easy=easy,
            pill_ul_class="bw-mode-pills",
            pill_first_li_class="nav-item",
            pill_icon_size="bx-xs",
            pill_label_class="",
        )
    )


def _tag(html, pattern):
    return re.search(pattern, html, re.S)


def test_the_pane_is_one_form_posting_to_the_easy_branch_of_the_page_save():
    html = _pane(args={"type": "all"})

    form = _tag(html, r"<form[^>]*>").group(0)
    assert 'id="svce-form"' in form and 'method="POST"' in form
    assert 'action="?type=all&amp;mode=easy"' in form
    assert 'name="csrf_token" value="csrf-value"' in html
    # Left out, the save publishes a draft (`variables.pop("IS_DRAFT", "no")`).
    assert 'name="IS_DRAFT" value="no"' in html


def test_the_pane_keeps_a_draft_a_draft():
    assert 'name="IS_DRAFT" value="yes"' in _pane(is_draft="yes")


def test_no_control_carries_a_name_the_script_builds_the_payload():
    html = _pane()

    named = re.findall(r"<(?:input|select|textarea)\b[^>]*\bname=\"([^\"]+)\"", html)
    assert sorted(named) == ["IS_DRAFT", "OLD_SERVER_NAME", "csrf_token"], named


def test_several_templates_get_a_picker_and_one_template_a_static_name():
    several = _pane()
    one = _pane(_service("low"))

    assert "data-svce-picker" in several
    assert re.findall(r"<option[^>]*>\s*(\w+)\s*</option>", several)[:2] == ["Low", "High"]
    assert "data-svce-picker" not in one
    assert "svce-picker-static" in one


def test_only_the_first_step_of_the_first_template_is_visible():
    html = _pane()

    visible = [m.group(1) for m in re.finditer(r'<section[^>]*data-svce-pane="([\d:]+)"(?![^>]*\bhidden)[^>]*>', html)]
    panes = re.findall(r'data-svce-pane="([\d:]+)"', html)
    assert panes == ["0:0", "0:1", "0:2", "1:0", "1:1"]
    assert visible == ["0:0"]
    assert html.count("data-svce-nav=") == 2


def test_a_value_set_by_hand_shows_the_overridden_badge_and_the_reset_action_and_the_others_show_where_they_come_from():
    html = _pane(_service(MODE="custom"))

    mode = re.search(r'data-svce-key="MODE".*?data-svce-field|data-svce-key="MODE".*', html, re.S).group(0)
    assert re.search(r'data-svce-tag-own\s+tabindex="0"\s+title', mode) and "hidden" not in re.search(r"<span[^>]*data-svce-tag-own[^>]*>", mode).group(0)
    assert "hidden" in re.search(r"<span[^>]*data-svce-tag-tpl[^>]*>", mode).group(0)
    assert "hidden" not in re.search(r"<button[^>]*data-svce-reset[^>]*>", mode).group(0)
    assert "Overridden" in mode and "Reset to template" in mode
    assert 'data-svce-base="block"' in mode and 'data-svce-orig="custom"' in mode


def test_an_untouched_field_shows_its_provenance_and_hides_the_override_badge_and_reset():
    html = _pane()

    flag = html[html.index('data-svce-key="FLAG"') :]
    assert "Set by Low" in flag.split("data-svce-field")[0]
    assert "hidden" in re.search(r"<span[^>]*data-svce-tag-own[^>]*>", flag).group(0)
    assert "hidden" in re.search(r"<button[^>]*data-svce-reset[^>]*>", flag).group(0)
    # In `low`'s view MODE is overridden by the later layer; in `high`'s view it overrides.
    assert "Overridden by High" in html and "Overrides Low" in html


def test_the_template_value_is_text_on_the_page_when_a_field_is_overridden_not_only_a_tooltip():
    html = _pane(_service(MODE="custom"))

    mode = html[html.index('data-svce-key="MODE"') :]
    was = re.search(r"<p[^>]*data-svce-was[^>]*>(.*?)</p>", mode, re.S)
    assert "hidden" not in was.group(0).split(">")[0]
    assert "The templates give block" in was.group(1)
    flag = html[html.index('data-svce-key="FLAG"') :]
    assert "hidden" in re.search(r"<p[^>]*data-svce-was[^>]*>", flag).group(0)


def test_an_empty_template_value_is_said_in_words():
    catalog = {"low": {**CATALOG["low"], "settings": {"EXTRA": ""}, "steps": [{"title": "S", "subtitle": "", "settings": ["EXTRA"], "configs": []}]}}
    config = {"USE_TEMPLATE": _entry("low", "ui"), "EXTRA": _entry("kept", "ui")}

    assert "The templates give an empty value" in _pane(config, catalog=catalog)


def test_every_setting_type_gets_its_control():
    html = _pane()

    assert re.search(r'<input[^>]*type="checkbox"[^>]*role="switch"[^>]*checked', html), "FLAG is yes"
    assert re.search(r'<select[^>]*data-svce-input[^>]*>\s*<option value="off"', html)
    assert re.search(r'<option value="block"\s+selected>', html)
    assert re.search(r'<input[^>]*type="text"[^>]*value="2r/s"[^>]*pattern="[^"]+"', html)
    assert re.search(r'<input[^>]*inputmode="numeric"', html)


def test_a_select_whose_value_is_not_an_option_still_shows_it():
    html = _pane(_service(MODE="legacy"))

    assert re.search(r'<option value="legacy" selected>legacy</option>', html)


def test_a_file_setting_is_a_note_not_a_control_and_a_step_with_configs_links_to_the_configs_page():
    catalog = {
        "low": {**CATALOG["low"], "settings": {"BODY": ""}, "steps": [{"title": "S", "subtitle": "", "settings": ["BODY"], "configs": ["server-http/a.conf"]}]}
    }
    config = {"USE_TEMPLATE": _entry("low", "ui"), "BODY": _entry("", template="low")}

    html = _pane(config, catalog=catalog)

    assert "Edit it in Compose or Raw" in html
    assert not re.search(r'id="svce-f-0-0-1"', html)
    assert 'href="/configs.configs_page"' in html and "Open the Configs page" in html


def test_a_field_the_ui_cannot_edit_is_disabled_with_the_method_that_manages_it():
    config = _service(MODE="custom")
    config["MODE"]["method"] = "autoconf"

    html = _pane(config)

    mode = html[html.index('data-svce-key="MODE"') :].split("</div>")[0:12]
    block = "".join(mode)
    assert re.search(r"<select[^>]*disabled", block)
    assert "Managed via method &#39;autoconf&#39;" in block


def test_a_read_only_session_cannot_save_and_every_control_is_disabled():
    html = _pane(is_readonly=True)

    assert re.search(r"<button[^>]*data-svce-save[^>]*disabled", html)
    assert all("disabled" in tag for tag in re.findall(r"<(?:input|select)\b[^>]*data-svce-input[^>]*>", html))


def test_every_catalog_key_the_pane_and_the_pills_use_exists():
    sources = [
        TEMPLATES / "models" / "service_easy_pane.html",
        TEMPLATES / "models" / "mode_pills.html",
        TEMPLATES / "service_settings.html",
        SCRIPT,
    ]
    keys = set()
    for path in sources:
        keys |= set(re.findall(r'["\'](service\.(?:easy|config\.mode_desc_easy)[a-z_.]*)["\']', path.read_text(encoding="utf-8")))
    # `unavailable_<reason>` is built at render time: the two reasons `easy_context` can give are listed here.
    keys = {key for key in keys if not key.endswith("_")} | {"service.easy.unavailable_no_template", "service.easy.unavailable_no_steps"}
    en = json.loads((REPO_ROOT / "src" / "ui" / "app" / "static" / "locales" / "en.json").read_text(encoding="utf-8"))

    for key in keys:
        node = en
        for part in key.split("."):
            node = node[part]
        assert isinstance(node, str) and node, key


# ---------------------------------------------------------------------------------------------
# The mode pills
# ---------------------------------------------------------------------------------------------
def test_the_service_page_offers_easy_compose_and_raw_in_that_order():
    html = _pills(easy=_context())

    labels = re.findall(r"<span class=\"\">([A-Za-z]+)</span>", html)
    assert labels == ["Easy", "Compose", "Raw"]
    assert re.search(r'<a[^>]*id="svce-pill"[^>]*href="\?mode=easy"', html)


def test_the_easy_pill_keeps_the_other_query_arguments():
    html = _pills(easy=_context(), args={"type": "all"})

    assert 'href="?type=all&amp;mode=easy"' in html


def test_in_easy_mode_the_easy_pill_is_the_current_one_and_compose_is_not():
    html = _pills("easy", easy=_context())

    easy = re.search(r"<a[^>]*id=\"svce-pill\"[^>]*>", html).group(0)
    assert "active" in easy and 'aria-current="page"' in easy
    compose = re.search(r'<a[^>]*href="\?"[^>]*>', html).group(0)
    assert "active" not in compose and "aria-current" not in compose


def test_in_compose_mode_compose_is_current_and_easy_is_not():
    html = _pills("compose", easy=_context())

    assert "active" not in re.search(r"<a[^>]*id=\"svce-pill\"[^>]*>", html).group(0)
    assert re.search(r'<a[^>]*href="\?"[^>]*aria-current="page"', html)


@pytest.mark.parametrize("config, reason", [({"USE_TEMPLATE": _entry("", "ui")}, "no_template"), (_service("bare"), "no_steps")])
def test_without_a_template_step_easy_is_unavailable_with_the_reason_and_is_not_a_link(config, reason):
    easy = _context(config)
    html = _pills(easy=easy)

    pill = re.search(r"<span[^>]*id=\"svce-pill\"[^>]*>", html).group(0)
    assert "disabled" in pill and 'aria-disabled="true"' in pill and 'tabindex="0"' in pill
    assert _english(f"service.easy.unavailable_{reason}") in pill
    assert 'aria-describedby="svce-reason"' in pill
    assert not re.search(r"<a[^>]*id=\"svce-pill\"", html)
    assert easy["reason"] == reason


@pytest.mark.parametrize("kwargs", [{"blueprint": "global_settings", "easy": None}, {"blueprint": "services", "easy": None}])
def test_the_pill_is_not_offered_on_the_global_page_or_where_the_page_has_no_easy_context(kwargs):
    html = _pills(**kwargs)

    assert "svce-pill" not in html
    assert "Compose" in html and "Raw" in html


def test_the_template_editor_keeps_its_own_easy_tab():
    html = _pills("easy", blueprint="templates", easy=_context())

    assert 'data-bs-target="#navs-modes-easy"' in html
    assert "svce-pill" not in html


# ---------------------------------------------------------------------------------------------
# The page and the stylesheet
# ---------------------------------------------------------------------------------------------
PAGE = (TEMPLATES / "service_settings.html").read_text(encoding="utf-8")


def test_the_page_mounts_the_pane_only_when_easy_is_the_mode_on_screen_and_loads_its_script_and_style_with_it():
    assert re.search(r'{% if mode == "easy" and easy and easy\.available %}\s*<div class="tab-pane fade show active"\s+id="navs-modes-easy"', PAGE)
    assert "models/service_easy_pane.html" in PAGE
    assert PAGE.count("svc-easy.js") == 1 and "css/pages/service-easy.css" in PAGE
    assert re.search(
        r"{% if mode == \"easy\" and easy and easy\.available %}\s*<script src=\"\{\{ url_for\('static', filename='js/components/svc-easy\.js'\)", PAGE
    )


def test_compose_is_not_the_active_pane_in_easy_mode():
    assert "mode not in ('raw', 'easy')" in PAGE


def test_the_unavailable_reason_is_visible_on_the_page_and_the_pill_points_at_it():
    assert re.search(r'{% if easy and not easy\.available %}\s*<p class="svce-reason" id="svce-reason">', PAGE)


def test_the_stylesheet_uses_logical_properties_only_so_the_right_to_left_locales_mirror_it():
    css = (APP / "static" / "css" / "pages" / "service-easy.css").read_text(encoding="utf-8")

    physical = re.findall(
        r"(?<![\w-])(margin-(?:left|right)|padding-(?:left|right)|border-(?:left|right)|(?:left|right)\s*:|text-align:\s*(?:left|right))", css
    )
    assert physical == []
    assert "prefers-reduced-motion" in css and "forced-colors" in css


# ---------------------------------------------------------------------------------------------
# The script: the real svc-easy.js over domino
# ---------------------------------------------------------------------------------------------
DRIVER = r"""
const fs = require("fs");
const [scriptPath, dominoPath, specPath] = process.argv.slice(2);
const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
const domino = require(dominoPath);
const win = domino.createWindow("<!doctype html><html><body>" + spec.html + "</body></html>");
// domino's <select> has no `value`: the part of it a browser gives the script, over the `selected` attribute.
const optionsOf = (select) => Array.from(select.querySelectorAll("option"));
const optionValue = (option) => (option.hasAttribute("value") ? option.getAttribute("value") : option.textContent);
Object.defineProperty(win.HTMLSelectElement.prototype, "value", {
  get() { const all = optionsOf(this); const chosen = all.find((o) => o.hasAttribute("selected")) || all[0]; return chosen ? optionValue(chosen) : ""; },
  set(v) { optionsOf(this).forEach((o) => { if (optionValue(o) === String(v)) o.setAttribute("selected", ""); else o.removeAttribute("selected"); }); },
});
const guards = [];
win.BWLeaveGuard = { create: (options) => { guards.push(options); return {}; } };
(async () => {
  try {
    new Function("window", "document", fs.readFileSync(scriptPath, "utf8"))(win, win.document);
    const fire = (el, type, init) => {
      const event = new win.Event(type, Object.assign({ bubbles: true, cancelable: true }, init || {}));
      el.dispatchEvent(event);
      return event;
    };
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    const result = await new AsyncFunction("win", "document", "fire", "guards", spec.steps)(win, win.document, fire, guards);
    process.stdout.write(JSON.stringify({ error: null, result }));
  } catch (e) {
    process.stdout.write(JSON.stringify({ error: String((e && e.stack) || e) }));
  }
})();
"""

HELPERS = r"""
const q = (s, r) => (r || document).querySelector(s);
const qa = (s, r) => [...(r || document).querySelectorAll(s)];
const field = (key, ti) => qa(`[data-svce-key="${key}"]`).filter((f) => ti === undefined || f.closest("[data-svce-pane]").getAttribute("data-svce-pane").startsWith(ti + ":"))[0];
const hidden = (el) => el.hasAttribute("hidden");
const input = (key, ti) => q("[data-svce-input]", field(key, ti));
const type = (el, value) => { el.value = value; fire(el, "input"); };
const flip = (el) => { el.checked = !el.checked; fire(el, "change"); };
const visiblePanes = () => qa("[data-svce-pane]").filter((p) => !hidden(p)).map((p) => p.getAttribute("data-svce-pane"));
const posted = () => qa("[data-svce-post]").map((i) => [i.getAttribute("name"), i.getAttribute("value")]);
const submit = () => { const e = fire(q("#svce-form"), "submit"); return e.defaultPrevented; };
"""


def _run(tmp_path, html, steps):
    driver = tmp_path / "driver.cjs"
    driver.write_text(DRIVER, encoding="utf-8")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"html": html, "steps": HELPERS + steps}), encoding="utf-8")
    done = run(["node", str(driver), str(SCRIPT), str(DOMINO), str(spec)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["error"] is None, out["error"]
    return out["result"]


@needs_dom
def test_typing_a_value_the_layers_do_not_give_shows_the_overridden_badge_and_the_reset_action(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        const before = { own: hidden(q("[data-svce-tag-own]", field("RATE", 1))), reset: hidden(q("[data-svce-reset]", field("RATE", 1))) };
        type(input("RATE", 1), "9r/s");
        const f = field("RATE", 1);
        return { before, own: hidden(q("[data-svce-tag-own]", f)), tpl: hidden(q("[data-svce-tag-tpl]", f)), reset: hidden(q("[data-svce-reset]", f)),
                 cls: f.className, chip: q('[data-svce-nav="1"] [data-svce-step="1"] [data-svce-chg]').textContent };
        """,
    )

    assert result["before"] == {"own": True, "reset": True}
    assert (result["own"], result["tpl"], result["reset"]) == (False, True, False)
    assert "is-own" in result["cls"]
    assert result["chip"] == "1 changed"


@needs_dom
def test_a_list_is_tidied_as_the_server_does_before_it_is_checked(tmp_path, monkeypatch):
    monkeypatch.setitem(SETTINGS, "RATE", {**SETTINGS["RATE"], "type": "multivalue", "separator": "|", "regex": r"^[A-Z]+(\|[A-Z]+)*$"})

    result = _run(
        tmp_path,
        _pane(),
        """
        const el = input("RATE", 1);
        el.value = " GET || POST ";
        fire(el, "change");
        return el.value;
        """,
    )

    assert result == "GET|POST"


@needs_dom
def test_the_template_value_line_follows_the_badge(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        const was = () => hidden(q("[data-svce-was]", field("RATE", 1)));
        const out = { before: was() };
        type(input("RATE", 1), "9r/s");
        out.edited = was();
        fire(q("[data-svce-reset]", field("RATE", 1)), "click");
        out.reset = was();
        return out;
        """,
    )

    assert result == {"before": True, "edited": False, "reset": True}


@needs_dom
def test_reset_to_template_puts_the_layers_value_back_and_clears_the_badge(tmp_path):
    result = _run(
        tmp_path,
        _pane(_service(RATE="9r/s")),
        """
        const f = field("RATE", 1);
        const start = { own: hidden(q("[data-svce-tag-own]", f)), value: input("RATE", 1).value };
        fire(q("[data-svce-reset]", f), "click");
        return { start, value: input("RATE", 1).value, own: hidden(q("[data-svce-tag-own]", f)), reset: hidden(q("[data-svce-reset]", f)),
                 live: q("[data-svce-live]").textContent, chip: hidden(q('[data-svce-nav="1"] [data-svce-step="1"] [data-svce-chg]')) };
        """,
    )

    assert result["start"] == {"own": False, "value": "9r/s"}
    # The value the layers give: `high` is applied last and says 2r/s.
    assert result["value"] == "2r/s"
    assert result["own"] is True and result["reset"] is True and result["chip"] is True
    assert result["live"] == "RATE is back to the template value."


@needs_dom
def test_typing_the_layers_value_back_is_the_same_as_a_reset(tmp_path):
    result = _run(
        tmp_path,
        _pane(_service(RATE="9r/s")),
        """
        type(input("RATE", 1), "2r/s");
        return { own: hidden(q("[data-svce-tag-own]", field("RATE", 1))) };
        """,
    )

    assert result["own"] is True


@needs_dom
def test_a_setting_two_templates_list_stays_equal_in_both_views(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        type(input("MODE", 0), "custom");
        return { other: input("MODE", 1).value, otherOwn: hidden(q("[data-svce-tag-own]", field("MODE", 1))) };
        """,
    )

    assert result["other"] == "custom"
    assert result["otherOwn"] is False


@needs_dom
def test_a_switch_is_posted_as_yes_or_no(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        flip(input("FLAG", 0));
        const prevented = submit();
        return { prevented, posted: posted() };
        """,
    )

    assert result == {"prevented": False, "posted": [["FLAG", "no"]]}


@needs_dom
def test_the_save_posts_only_what_moved_and_once_each(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        type(input("MODE", 0), "custom");
        type(input("RATE", 1), "9r/s");
        submit();
        return { posted: posted(), unmoved: posted().some(([name]) => name === "LEVEL") };
        """,
    )

    assert sorted(result["posted"]) == [["MODE", "custom"], ["RATE", "9r/s"]]
    assert result["unmoved"] is False


@needs_dom
def test_the_save_of_a_reset_posts_the_layers_value_so_the_override_is_not_stored(tmp_path):
    result = _run(
        tmp_path,
        _pane(_service(MODE="custom")),
        """
        fire(q("[data-svce-reset]", field("MODE", 0)), "click");
        submit();
        return { posted: posted() };
        """,
    )

    assert result["posted"] == [["MODE", "block"]]


@needs_dom
def test_a_save_with_nothing_moved_posts_no_setting(tmp_path):
    assert _run(tmp_path, _pane(), "submit(); return posted();") == []


@needs_dom
def test_a_refused_value_stops_the_save_and_brings_its_step_on_screen(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        const rate = input("RATE", 1);
        rate.checkValidity = () => rate.value !== "bad";
        rate.reportValidity = () => {};
        type(rate, "bad");
        // The user is looking at another template's step when they save.
        const picker = q("[data-svce-picker]"); picker.value = "0"; fire(picker, "change");
        const prevented = submit();
        return { prevented, panes: visiblePanes(), invalid: rate.getAttribute("aria-invalid"), posted: posted(), live: q("[data-svce-live]").textContent };
        """,
    )

    assert result["prevented"] is True
    assert result["panes"] == ["1:1"]
    assert result["invalid"] == "true" and result["posted"] == []
    assert result["live"] == "RATE has a value the setting does not accept."


@needs_dom
def test_the_picker_shows_the_steps_of_the_chosen_template(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        const start = { panes: visiblePanes(), navs: qa("[data-svce-nav]").map((n) => hidden(n)) };
        const picker = q("[data-svce-picker]"); picker.value = "1"; fire(picker, "change");
        return { start, panes: visiblePanes(), navs: qa("[data-svce-nav]").map((n) => hidden(n)), live: q("[data-svce-live]").textContent };
        """,
    )

    assert result["start"] == {"panes": ["0:0"], "navs": [False, True]}
    assert result["panes"] == ["1:0"] and result["navs"] == [True, False]
    assert result["live"] == "Step 1 of 2: Protection"


@needs_dom
def test_the_step_list_and_the_next_and_previous_buttons_move_between_steps(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        const out = [];
        fire(q('[data-svce-pane="0:0"] [data-svce-go="1"]'), "click");
        out.push(visiblePanes());
        out.push(q('[data-svce-nav="0"] [data-svce-step="1"]').getAttribute("aria-current"));
        out.push(q('[data-svce-nav="0"] [data-svce-step="0"]').getAttribute("aria-current"));
        fire(q('[data-svce-nav="0"] [data-svce-step="2"]'), "click");
        out.push(visiblePanes());
        fire(q('[data-svce-pane="0:2"] [data-svce-go="1"]'), "click");
        out.push(visiblePanes());
        out.push(q("[data-svce-live]").textContent);
        return out;
        """,
    )

    assert result == [["0:1"], "step", None, ["0:2"], ["0:1"], "Step 2 of 3: Limits"]


@needs_dom
def test_the_page_warns_about_unsaved_edits_until_it_is_saved(tmp_path):
    result = _run(
        tmp_path,
        _pane(),
        """
        const badge = q("[data-svce-dirty]");
        const out = { clean: guards[0].isDirty(), badge: badge.classList.contains("d-none") };
        type(input("RATE", 1), "9r/s");
        out.edited = guards[0].isDirty(); out.badgeEdited = badge.classList.contains("d-none");
        type(input("RATE", 1), "2r/s");
        out.back = guards[0].isDirty();
        type(input("RATE", 1), "9r/s");
        submit();
        out.saving = guards[0].isDirty();
        return out;
        """,
    )

    assert result == {"clean": False, "badge": True, "edited": True, "badgeEdited": False, "back": False, "saving": False}


@needs_dom
def test_a_value_that_comes_from_elsewhere_never_shows_the_override_badge(tmp_path):
    config = _service()
    config["RATE"] = _entry("9r/s", "ui", glob=True)

    result = _run(tmp_path, _pane(config), 'return { own: hidden(q("[data-svce-tag-own]", field("RATE", 1))), moved: posted().length };')

    assert result == {"own": True, "moved": 0}


@needs_dom
def test_the_script_is_valid_javascript_and_runs_without_a_page_to_bind(tmp_path):
    assert _run(tmp_path, "<p>no pane</p>", "return 1;") == 1


# ---------------------------------------------------------------------------------------------
# The route
# ---------------------------------------------------------------------------------------------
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
    module_name = "app.routes._services_test_service_easy"
    spec = importlib.util.spec_from_file_location(module_name, APP / "routes" / "services.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


MODULE = _import_services_module()


@pytest.fixture
def page(monkeypatch):
    """The real `services_service_page`, its collaborators faked, `render_template` captured."""
    api = Mock()
    api.readonly = False
    api.get_templates.return_value = json.loads(json.dumps(CATALOG))
    api.get_configs.return_value = []
    api.get_services.return_value = []
    api.get_config_token.return_value = "v1"
    bw_config = Mock()
    bw_config.get_plugins_settings.return_value = SETTINGS
    bw_config.get_config.return_value = {"SERVER_NAME": "app.example.com"}
    rendered = {}

    def render(template, **context):
        rendered["template"] = template
        rendered.update(context)
        return "ok"

    queued = Mock()
    for name, value in {
        "API_CLIENT": api,
        "BW_CONFIG": bw_config,
        "DATA": _FakeData(TO_FLASH=[]),
        "render_template": render,
        "submit_config_task": queued.submit,
        "is_readonly_request": lambda api_readonly: api_readonly,
        "translated": lambda key, **variables: f"[{key}]",
        "build_service_attachments": lambda service: {},
        "attached_ids": lambda attachments, family: set(),
        "failed_families": lambda attachments: [],
        "execution_order_context": lambda *args, **kwargs: [],
        "core_plugin_order": lambda: {},
        "resource_conflict_context": lambda *args, **kwargs: {},
        "template_overlap_context": lambda templates: {},
        "service_header_context": lambda *args, **kwargs: {},
        "get_activation_map": lambda: {},
        "get_blacklisted_settings": lambda *args, **kwargs: set(),
        "drafted_settings": lambda config: {},
        "_service_mode_context": lambda *args, **kwargs: {},
        "_reserved_default_server": lambda service: False,
    }.items():
        monkeypatch.setattr(MODULE, name, value)
    api.get_service.return_value = _service()
    api.get_upstreams.return_value = {"upstreams": []}
    api.get_certificates.return_value = {"certificates": []}
    api.get_redirects.return_value = {"redirects": []}
    api.get_workflows.return_value = {"workflows": []}

    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(MODULE.services)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return app, api, rendered, queued


def _get(page, url, service="app.example.com"):
    app, api, rendered, queued = page
    api.get_services.return_value = []
    with app.test_request_context(url):
        MODULE.services_service_page.__wrapped__(service)
    return rendered


def test_the_easy_url_of_a_service_with_steps_opens_easy(page):
    rendered = _get(page, "/services/app.example.com?mode=easy")

    assert rendered["mode"] == "easy"
    assert rendered["easy"]["available"] is True
    assert [t["id"] for t in rendered["easy"]["templates"]] == ["low", "high"]


def test_the_compose_page_still_carries_easy_so_the_pill_can_say_whether_it_is_available(page):
    rendered = _get(page, "/services/app.example.com")

    assert rendered["mode"] == "compose"
    assert rendered["easy"]["available"] is True


def test_the_easy_url_of_a_service_without_a_template_step_opens_compose_with_the_reason(page):
    app, api, rendered, queued = page
    api.get_service.return_value = _service("bare")

    _get(page, "/services/app.example.com?mode=easy")

    assert rendered["mode"] == "compose"
    assert rendered["easy"]["available"] is False and rendered["easy"]["reason"] == "no_steps"


def test_the_easy_url_of_a_service_without_a_template_opens_compose(page):
    app, api, rendered, queued = page
    api.get_service.return_value = {"USE_TEMPLATE": _entry("", "ui")}

    _get(page, "/services/app.example.com?mode=easy")

    assert rendered["mode"] == "compose" and rendered["easy"]["reason"] == "no_template"


def test_a_new_service_has_no_easy_mode(page):
    app, api, rendered, queued = page
    api.get_global_settings.return_value = {"USE_TEMPLATE": _entry("", "ui")}

    _get(page, "/services/new?mode=easy&clone=app.example.com", "new")

    assert rendered["mode"] == "compose" and rendered["easy"] is None


def test_the_default_server_has_no_easy_mode(page, monkeypatch):
    monkeypatch.setattr(MODULE, "_reserved_default_server", lambda service: True)

    rendered = _get(page, "/services/app.example.com?mode=easy")

    assert rendered["mode"] == "compose" and rendered["easy"] is None


def test_the_easy_context_never_carries_a_stored_secret(page):
    app, api, rendered, queued = page
    config = _service()
    config["SECRET"] = _entry("hunter2", "ui")
    catalog = json.loads(json.dumps(CATALOG))
    catalog["low"]["steps"][0]["settings"].append("SECRET")
    api.get_templates.return_value = catalog
    api.get_service.return_value = config
    with patch.object(MODULE, "secret_setting_names", lambda settings: {"SECRET"}):
        _get(page, "/services/app.example.com?mode=easy")

    assert "hunter2" not in json.dumps(rendered["easy"])


def test_an_easy_save_is_queued_through_the_ordinary_save_with_the_easy_mode_and_lands_back_on_easy(page):
    app, api, rendered, queued = page
    data = {"csrf_token": "x", "IS_DRAFT": "no", "RATE": "9r/s", "OLD_SERVER_NAME": "app.example.com"}

    with app.test_request_context("/services/app.example.com?mode=easy", method="POST", data=data):
        response = MODULE.services_service_page.__wrapped__("app.example.com")

    assert queued.submit.called
    args, kwargs = queued.submit.call_args
    assert args[0] is MODULE.update_service
    assert args[1] == "app.example.com" and args[2] == {"RATE": "9r/s", "OLD_SERVER_NAME": "app.example.com"}
    assert args[4] == "easy"
    assert kwargs["config_token"] == "v1"
    assert response.status_code == 302
    assert "mode%3Deasy" in response.location or "mode=easy" in response.location


def test_the_easy_mode_is_a_save_mode_and_an_unknown_one_still_falls_back_to_the_preserving_branch():
    assert MODULE.resolve_save_mode("easy", "compose") == "easy"
    assert MODULE.resolve_save_mode("nonsense", "easy") == "easy"


def test_an_easy_save_keeps_every_stored_value_the_payload_omits(monkeypatch):
    """Only what moved is posted, so the branch has to give every other stored setting back, or the save would delete it."""
    api = Mock()
    api.get_service.return_value = _service(MODE="custom") | {"SERVER_NAME": _entry("app.example.com", "ui")}
    api.get_configs.return_value = []
    api.get_templates.return_value = json.loads(json.dumps(CATALOG))
    bw_config = Mock()
    bw_config._Config__ignore_regex_check = True
    bw_config.get_plugins_settings.return_value = SETTINGS
    bw_config.check_variables.side_effect = lambda variables, *args, **kwargs: variables
    bw_config.edit_service.return_value = ("", 0)
    monkeypatch.setattr(MODULE, "API_CLIENT", api)
    monkeypatch.setattr(MODULE, "BW_CONFIG", bw_config)
    monkeypatch.setattr(MODULE, "DATA", _FakeData(TO_FLASH=[]))
    monkeypatch.setattr(MODULE, "wait_applying", lambda: None)

    # The reset of MODE posts the layers' value, `block`; nothing else was posted.
    MODULE.update_service("app.example.com", {"MODE": "block"}, False, "easy", "", {})

    saved = bw_config.edit_service.call_args.args[1]
    assert saved["MODE"] == "block"
    assert saved["RATE"] == "2r/s" and saved["FLAG"] == "yes" and saved["USE_TEMPLATE"] == "low high"
    assert saved["SERVER_NAME"] == "app.example.com"
