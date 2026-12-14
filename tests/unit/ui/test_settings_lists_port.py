"""Lane P-SETTINGS-LISTS (design 2026-12-14): the global settings page lists and the raw editor.

* GS-3 the Compose / Raw view switch sits on its own row under the page head (global settings).
* GS-4 the raw editor lints live: a gutter mark and a jump link per bad line, the Problems tile says
  whether the text can be saved, a duplicate key is a problem, the search says how many matches.
* GS-8 the compose shelf gains Settings, Template (service) and per-plugin service counts (global).
  Display only: the save contract stays pinned by test_compose_shelf.py.
"""

import json
import re
import sys
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402
from test_compose_shelf import (  # noqa: E402
    PLUGIN_TYPES,
    REAL_ACTIVATION_MAP,
    REAL_PLUGINS,
    TEMPLATES,
    _config,
    parse_shelf,
    shelf_plugin_scope,
)
from test_settings_raw_and_shelf_feedback import RAW_JS, _RAW_HARNESS, _block, _node  # noqa: E402

from app.models.plugin_activation import is_plugin_active_for_service
from app.models.save_scope import control_keys
from app.utils import get_blacklisted_settings, get_filtered_settings, is_editable_method, is_plugin_active

APP = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
CSS = APP / "static" / "css" / "pages" / "settings.css"


# ------------------------------------------------------------------------------------------ GS-3


def test_the_view_switch_sits_on_its_own_row_under_the_head():
    page = (TEMPLATES / "global_settings.html").read_text(encoding="utf-8")
    assert "{% block page_head %}" in page, "the page owns its head, so dashboard.html draws no second pair of pills"
    row = page.index('class="gc-seg-row"')
    assert page.index("page_head(") < row < page.index('{% include "models/mode_pills.html" %}') < page.index('{% include "models/compose_pane.html" %}')
    assert "bw-mode-pills view-switch vs-track vs-flat" in page
    for key in ("settings_page.mode_desc_raw", "settings_page.mode_desc_compose"):
        assert key in page
    css = CSS.read_text(encoding="utf-8")
    assert ".gc-seg-row {" in css and ".bw-mode-pills.vs-track .nav-link.active" in css
    assert 'data-bs-theme="dark"] .bw-mode-pills.vs-track' in css, "the dark theme restyles the track"


def test_the_view_switch_stays_two_real_links():
    """Compose and Raw navigate (mode_pills.html explains why a tab switch is forbidden): never `data-bs-toggle="tab"`."""
    pills = (TEMPLATES / "models" / "mode_pills.html").read_text(encoding="utf-8")
    assert 'nav_links = pane_blueprint in ("services", "global_settings")' in pills


# ------------------------------------------------------------------------------------------ GS-4


def _raw(body):
    _node(_block("raw-parse") + _block("raw-line-check") + _block("raw-duplicates") + _RAW_HARNESS + body)


def test_a_repeated_key_is_a_problem_on_its_second_line_and_names_the_first():
    _raw("""
const dup = (text) => findRawDuplicateLines(parseRawSettings(text, predicates));
assert.deepEqual(dup("USE_GZIP=no\\nSERVER_NAME=a\\nUSE_GZIP=yes"), [{line: 3, reason: "duplicate", key: "USE_GZIP", first: 1}]);
assert.deepEqual(dup("USE_GZIP=no\\nSERVER_NAME=a"), []);
// the second and the third both point at the FIRST line
assert.deepEqual(dup("USE_GZIP=no\\nUSE_GZIP=no\\nUSE_GZIP=no").map(({line, first}) => [line, first]), [[2, 1], [3, 1]]);
// a multiline value never turns its own continuation lines into entries
assert.deepEqual(dup("CUSTOM_SSL_CERT_DATA=-----BEGIN-----\\nMIIB=\\n-----END-----\\nUSE_GZIP=no"), []);
""")


def test_findRawLineProblems_is_left_alone_so_the_historical_save_check_keeps_its_shape():
    _raw("""
const found = check("USE_GZIP=no\\r\\nTHIS IS NOT VALID\\r\\nUSE_GZIP=maybe\\r\\nFOO=1\\r\\n");
assert.deepEqual(found.map(({line, reason}) => [line, reason]), [[2, "not_pair"], [4, "unknown_setting"]]);
""")


def test_the_save_handler_also_refuses_a_duplicate_before_it_builds_the_form():
    source = RAW_JS.read_text(encoding="utf-8")
    handler = source.split('$(".save-settings").on("click"', 1)[1].split('$(".toggle-draft")', 1)[0]
    check = handler.index("findRawDuplicateLines(")
    assert check < handler.index("const form = buildRawForm()")
    assert '"raw.invalid_lines.duplicate"' in handler


_PROBLEM_HTML = """
<div id="raw-tile-problems-wrap" class="bw-raw-tile is-green"><span id="raw-tile-problems">0</span><span id="raw-tile-problems-cap"></span></div>
<span id="raw-tile-modified"></span>
<div id="raw-config-problems" aria-live="polite"></div>
<button class="raw-config-save-btn save-settings" id="save">Save</button>
"""

_PROBLEM_PRE = r"""
const known = new Set(["USE_GZIP", "SERVER_NAME", "IS_DRAFT"]);
const makeRawKeyPredicates = () => ({isKnownSettingKey: (key) => known.has(key), isMultilineKey: () => false});
const AceRange = function (r1, c1, r2, c2) { this.start = {row: r1}; this.end = {row: r2}; };
let text = "";
const annotations = [];
const gutter = new Map();
const markers = new Map();
let markerSeq = 0;
const jumped = [];
const editor = {
  getValue: () => text,
  on: (event, fn) => { editor.change = fn; },
  focus: () => jumped.push("focus"),
  gotoLine: (line) => jumped.push(line),
  session: {
    getAnnotations: () => annotations.slice(),
    setAnnotations: (list) => { annotations.length = 0; list.forEach((a) => annotations.push(a)); },
    addMarker: (range, cls) => { markers.set(++markerSeq, cls); return markerSeq; },
    removeMarker: (id) => markers.delete(id),
    addGutterDecoration: (row, cls) => gutter.set(row, cls),
    removeGutterDecoration: (row) => gutter.delete(row),
  },
};
const type = (value) => { text = value; editor.change(); };
// the page's t() fills {{placeholders}} from its options; the harness one only returns the fallback
t = (key, fallback, options) => String(fallback).replace(/{{(\w+)}}/g, (hole, name) => (options && options[name] !== undefined ? options[name] : hole));
"""


def _problems(tmp_path, body, html=_PROBLEM_HTML):
    return run_chunks(
        tmp_path,
        "settings-raw.js",
        {
            "chunks": [
                ["// BEGIN raw-parse", "// END raw-parse"],
                ["// BEGIN raw-line-check", "// END raw-line-check"],
                ["// BEGIN raw-duplicates", "// END raw-duplicates"],
                ["// BEGIN raw-problems", "// END raw-problems"],
            ],
            "pre": _PROBLEM_PRE,
            "call": body,
            "html": html,
        },
    )


@needs_dom
def test_live_lint_marks_the_gutter_fills_the_list_and_blocks_save(tmp_path):
    out = _problems(
        tmp_path,
        """
setupRawProblems(editor);
type("SERVER_NAME=a\\nFOO=1\\nbroken\\nUSE_GZIP=no\\nUSE_GZIP=yes");
return {
  annotations: annotations.map((a) => [a.row, a.type, a.rawProblem === true]),
  tile: document.getElementById("raw-tile-problems").textContent,
  wrapRed: document.getElementById("raw-tile-problems-wrap").classList.contains("has-problems"),
  cap: document.getElementById("raw-tile-problems-cap").textContent,
  list: [...document.querySelectorAll("#raw-config-problems button")].map((b) => b.getAttribute("data-raw-line")),
  blocked: document.getElementById("save").getAttribute("aria-disabled"),
  lineMarkers: [...markers.values()].filter((c) => c === "raw-problem-line").length,
};
""",
    )
    assert out["error"] is None, out
    got = out["result"]
    assert got["annotations"] == [[1, "error", True], [2, "error", True], [4, "error", True]]
    assert got["tile"] == "3" and got["wrapRed"] is True
    assert got["list"] == ["2", "3", "5"]
    assert got["blocked"] == "true"
    assert got["lineMarkers"] == 3
    assert "Fix them before saving" in got["cap"]


@needs_dom
def test_a_clean_text_says_ready_and_unblocks_save(tmp_path):
    out = _problems(
        tmp_path,
        """
setupRawProblems(editor);
type("FOO=1");
type("SERVER_NAME=a\\n# note\\n\\nUSE_GZIP=no");
return {
  tile: document.getElementById("raw-tile-problems").textContent,
  wrapRed: document.getElementById("raw-tile-problems-wrap").classList.contains("has-problems"),
  cap: document.getElementById("raw-tile-problems-cap").textContent,
  list: document.getElementById("raw-config-problems").children.length,
  blocked: document.getElementById("save").getAttribute("aria-disabled"),
  annotations: annotations.length,
  markers: markers.size,
};
""",
    )
    assert out["error"] is None, out
    got = out["result"]
    assert got == {"tile": "0", "wrapRed": False, "cap": "Ready to save", "list": 0, "blocked": "false", "annotations": 0, "markers": 0}


@needs_dom
def test_other_annotations_survive_and_the_list_text_is_never_markup(tmp_path):
    out = _problems(
        tmp_path,
        """
annotations.push({row: 9, type: "info", rawDisabled: true, text: "Locked"});
setupRawProblems(editor);
type("<img src=x onerror=window.pwned=1>=1");
return {
  kept: annotations.some((a) => a.rawDisabled === true),
  images: document.querySelectorAll("#raw-config-problems img").length,
  text: document.getElementById("raw-config-problems").textContent,
};
""",
    )
    assert out["error"] is None, out
    assert out["result"]["kept"] is True
    assert out["result"]["images"] == 0
    assert "<img" in out["result"]["text"]


@needs_dom
def test_a_jump_link_moves_the_cursor_to_its_line(tmp_path):
    out = _problems(
        tmp_path,
        """
setupRawProblems(editor);
type("SERVER_NAME=a\\nFOO=1");
document.querySelector("#raw-config-problems button").click();
return jumped;
""",
    )
    assert out["error"] is None, out
    assert out["result"] == [2, "focus"]


@needs_dom
def test_a_long_list_is_cut_after_six_with_the_rest_counted(tmp_path):
    out = _problems(
        tmp_path,
        """
setupRawProblems(editor);
type(Array.from({length: 9}, (_, i) => "BAD" + i + "=1").join("\\n"));
return {buttons: document.querySelectorAll("#raw-config-problems button").length, tile: document.getElementById("raw-tile-problems").textContent};
""",
    )
    assert out["error"] is None, out
    assert out["result"] == {"buttons": 6, "tile": "9"}


def test_the_raw_pane_carries_the_new_anchors():
    page = (TEMPLATES / "models" / "plugins_settings_raw.html").read_text(encoding="utf-8")
    for anchor in ('id="raw-tile-problems-cap"', 'id="raw-config-problems"', 'id="raw-config-hitn"'):
        assert anchor in page, anchor
    # nothing the pane posts moved: the same hidden inputs and the same Save button
    for kept in ('id="raw-entire-config"', 'id="raw-config-defaults"', "raw-config-save-btn save-settings"):
        assert kept in page


def test_the_save_button_blocked_by_problems_keeps_its_click_so_the_refusal_still_explains():
    source = RAW_JS.read_text(encoding="utf-8")
    block = _block("raw-problems")
    assert 'setAttribute("aria-disabled"' in block
    assert ".disabled" not in block.replace("rawDisabled", ""), "Ctrl+S looks for `.raw-config-save-btn:not(.disabled)`: use aria-disabled only"
    assert "setupRawProblems(editor)" in source.split('$(".ace-editor").each', 1)[1]


@needs_dom
def test_the_search_counter_reads_current_over_total_and_no_match(tmp_path):
    out = run_chunks(
        tmp_path,
        "settings-raw.js",
        {
            "chunks": [["// BEGIN raw-search-count", "// END raw-search-count"]],
            "pre": "",
            "call": """
const text = "USE_GZIP=no\\nGZIP_COMP_LEVEL=5\\nUSE_BROTLI=no";
const at = (needle, index) => rawSearchCount(text, needle, index);
return [at("", 0), at("zip", 0), at("zip", 5), at("zip", 17), at("zip", 999), at("nothing", 0), at("USE", 0)];
""",
            "html": "",
        },
    )
    assert out["error"] is None, out
    assert out["result"] == [
        {"total": 0, "current": 0},
        {"total": 2, "current": 1},  # cursor at 0: the first match is the next one
        {"total": 2, "current": 1},
        {"total": 2, "current": 2},
        {"total": 2, "current": 2},
        {"total": 0, "current": 0},
        {"total": 2, "current": 1},
    ]


def test_every_raw_string_is_a_catalog_key():
    english = json.loads((APP / "static" / "locales" / "en.json").read_text(encoding="utf-8"))

    def has(dotted):
        node = english
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        return True

    source = RAW_JS.read_text(encoding="utf-8")
    for key in re.findall(r'"((?:raw_page|raw\.invalid_lines)\.[a-z_]+)"', source):
        assert has(key) or has(key + "_one") or has(key.rsplit(".", 1)[0] + "." + key.rsplit(".", 1)[1]), key


# ------------------------------------------------------------------------------------------ GS-8


def _render(config=None, *, global_page=False, templates=None, stats=None, plugins=None):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals.update(
        plugin_text=lambda plugin_id, key, fallback="": fallback,
        setting_text=lambda setting_id, field, fallback="": fallback,
        url_for=lambda endpoint, **kwargs: "/" + endpoint,
        get_filtered_settings=get_filtered_settings,
        is_plugin_active=is_plugin_active,
        is_plugin_active_for_service=is_plugin_active_for_service,
        is_editable_method=is_editable_method,
        plugin_types=PLUGIN_TYPES,
    )
    extra = {}
    if templates is not None:
        extra["templates"] = templates
    if stats is not None:
        extra["shelf_service_stats"] = stats
    return env.get_template("models/compose_shelf.html").render(
        plugins=plugins or REAL_PLUGINS,
        config=_config(config, global_page),
        activation_map=REAL_ACTIVATION_MAP,
        shelf_plugin_scope=shelf_plugin_scope,
        control_keys=control_keys,
        blacklisted_settings=get_blacklisted_settings(global_page),
        global_page=global_page,
        is_pro_version=False,
        is_readonly=False,
        service_id="" if global_page else "app.example.com",
        attachments={},
        **extra,
    )


def _head(html):
    block = html.split('class="shelf-head d-none', 1)[1].split("</div>", 1)[0]
    return re.findall(r">\s*([^<>\s][^<>]*?)\s*<", block)


def _cell(html, plugin, name):
    row = html.split(f'id="shelf-row-{plugin}"', 1)[1].split('id="shelf-row-', 1)[0]
    found = re.search(rf'<span class="[^"]*\b{name}\b[^"]*"[^>]*>(.*?)</span>\s*(?=<(?:span|a)\b[^>]*class="[^"]*\bshelf-|<a href)', row, re.S)
    return row if found is None else found.group(0)


def test_the_service_header_lists_settings_and_template_after_the_state():
    head = _head(_render())
    assert head == ["Type", "Plugin", "Status", "Settings", "Value", "Template", "Origin"], head


def test_the_global_header_lists_settings_and_the_service_counts():
    head = _head(_render(global_page=True))
    assert head[:4] == ["Type", "Plugin", "Status", "Settings"]
    assert "Services" in head and "Template" not in head
    assert head.index("Value") < head.index("Services") < head.index("Origin")


def test_the_settings_cell_counts_what_the_row_can_edit_here():
    html = _render()
    for plugin in ("antibot", "limit"):
        expected = len(get_filtered_settings(REAL_PLUGINS[plugin]["settings"], False))
        cell = re.search(rf'id="shelf-row-{plugin}".*?data-shelf-settings-count="(\d+)"', html, re.S)
        assert cell and int(cell.group(1)) == expected, plugin
    expected_global = len(get_filtered_settings(REAL_PLUGINS["antibot"]["settings"], True))
    assert f'data-shelf-settings-count="{expected_global}"' in _render(global_page=True)


def test_a_template_owned_plugin_shows_the_template_that_won():
    config = {
        "USE_TEMPLATE": {"value": "low medium", "method": "ui"},
        "USE_ANTIBOT": {"value": "captcha", "method": "default", "template": "low", "global": False},
        "ANTIBOT_URI": {"value": "/ch", "method": "default", "template": "medium", "global": False},
    }
    html = _render(config, templates={"low": {"name": "Low"}, "medium": {"name": "Medium"}})
    row = html.split('id="shelf-row-antibot"', 1)[1].split('id="shelf-row-', 1)[0]
    assert 'data-shelf-template="medium"' in row, "the last layer of USE_TEMPLATE wins"
    assert "Medium" in row and "+1" in row
    assert "Low" in row, "the other layer is named in the tooltip"


def test_a_plugin_no_template_touches_says_so_and_a_template_never_posts():
    html = _render({"USE_TEMPLATE": {"value": "low", "method": "ui"}}, templates={"low": {"name": "Low"}})
    row = html.split('id="shelf-row-limit"', 1)[1].split('id="shelf-row-', 1)[0]
    assert "data-shelf-template=" not in row
    parser = parse_shelf(html)
    for data in parser.rows.values():
        assert not [name for name in data["names"] if name.startswith("data-shelf-template")]


def test_the_template_cell_falls_back_to_the_id_when_the_catalog_is_missing():
    config = {"USE_ANTIBOT": {"value": "captcha", "method": "default", "template": "mine", "global": False}}
    row = _render(config).split('id="shelf-row-antibot"', 1)[1].split('id="shelf-row-', 1)[0]
    assert 'data-shelf-template="mine"' in row


def test_the_global_page_shows_the_service_counts_per_plugin():
    stats = {"antibot": {"multisite": True, "active": 3, "overridden": 2, "inherit": 5, "total": 7}, "general": {"multisite": False}}
    html = _render(global_page=True, stats=stats)
    row = html.split('id="shelf-row-antibot"', 1)[1].split('id="shelf-row-', 1)[0]
    for needle in ('data-shelf-svc="active"', 'data-shelf-svc="overridden"', 'data-shelf-svc="inherit"'):
        assert needle in row, needle
    counts = re.findall(r'data-shelf-svc="(?:active|overridden|inherit)"[^>]*>\s*(?:<[^>]+>\s*)*(\d+)', row)
    assert counts == ["3", "2", "5"]
    general = html.split('id="shelf-row-general"', 1)[1].split('id="shelf-row-', 1)[0]
    assert 'data-shelf-svc="active"' not in general
    assert "Global only" in general


def test_no_service_counts_without_stats_and_none_on_a_service_page():
    assert "data-shelf-svc=" not in _render(global_page=True)
    assert "data-shelf-svc=" not in _render(stats={"antibot": {"multisite": True, "active": 1, "overridden": 0, "inherit": 1, "total": 1}})


def test_the_new_cells_post_nothing():
    stats = {"antibot": {"multisite": True, "active": 3, "overridden": 2, "inherit": 5, "total": 7}}
    for html in (_render(stats=stats, templates={"low": {"name": "Low"}}), _render(global_page=True, stats=stats)):
        for tag in re.findall(r"<(?:input|select|textarea)\b[^>]*>", html):
            if re.search(r"data-shelf-(?:svc|template|settings-count)", tag):
                pytest.fail(tag)


def test_the_shelf_style_has_logical_columns_for_the_new_cells():
    css = CSS.read_text(encoding="utf-8")
    for selector in ("#compose-shelf .shelf-settings", "#compose-shelf .shelf-template", "#compose-shelf .shelf-svc"):
        assert selector in css, selector
    shelf_css = css[css.index("/* ---- Compose shelf columns (GS-8") :]
    assert not re.search(r"(?<![a-z-])(?:left|right|margin-left|margin-right|padding-left|padding-right)\s*:", shelf_css)


# ---------------------------------------------------------------------------- the stats helper


def _stats_config(services, extra):
    config = {"SERVER_NAME": {"value": " ".join(services), "global": True, "method": "scheduler"}}
    config.update(extra)
    return config


def _plugin(setting_names, context="multisite"):
    return {"id": "x", "name": "X", "settings": {name: {"context": context, "default": "no"} for name in setting_names}}


def test_service_plugin_stats_counts_active_overridden_and_inherited():
    from app.models.shelf_stats import service_plugin_stats

    plugins = {"antibot": _plugin(["USE_ANTIBOT", "ANTIBOT_URI"]), "gzip": _plugin(["USE_GZIP"])}
    config = _stats_config(
        ["a.example.com", "b.example.com", "default-server"],
        {
            "USE_ANTIBOT": {"value": "no", "global": True, "method": "default"},
            "USE_GZIP": {"value": "yes", "global": True, "method": "ui"},
            "ANTIBOT_URI": {"value": "/c", "global": True, "method": "default"},
            "a.example.com_USE_ANTIBOT": {"value": "captcha", "global": False, "method": "ui", "template": None},
            "b.example.com_USE_GZIP": {"value": "no", "global": False, "method": "ui", "template": None},
            "b.example.com_ANTIBOT_URI": {"value": "/c", "global": False, "method": "default", "template": "low"},
        },
    )

    def active(plugin_id, name, cfg):
        key = {"antibot": "USE_ANTIBOT", "gzip": "USE_GZIP"}[plugin_id]
        return cfg.get(key, {"value": "no"})["value"] != "no"

    got = service_plugin_stats(config, plugins, is_active=active)
    assert got["antibot"] == {"multisite": True, "total": 2, "active": 1, "overridden": 1, "inherit": 1}
    assert got["gzip"] == {"multisite": True, "total": 2, "active": 1, "overridden": 1, "inherit": 1}


def test_a_template_overlay_is_not_an_override_and_the_default_server_is_not_a_service():
    from app.models.shelf_stats import service_plugin_stats

    config = _stats_config(
        ["a.example.com", "default-server"],
        {"a.example.com_USE_GZIP": {"value": "yes", "global": False, "method": "default", "template": "low"}},
    )
    got = service_plugin_stats(config, {"gzip": _plugin(["USE_GZIP"])}, is_active=lambda *_: True)
    assert got["gzip"]["total"] == 1 and got["gzip"]["overridden"] == 0 and got["gzip"]["inherit"] == 1


def test_a_numbered_own_row_overrides_its_plugin_and_a_global_only_plugin_has_no_counts():
    from app.models.shelf_stats import service_plugin_stats

    config = _stats_config(["a.example.com"], {"a.example.com_REVERSE_PROXY_HOST_3": {"value": "http://x", "global": False, "method": "ui", "template": None}})
    plugins = {"reverseproxy": _plugin(["REVERSE_PROXY_HOST", "USE_REVERSE_PROXY"]), "general": _plugin(["WORKERS"], context="global")}
    got = service_plugin_stats(config, plugins, is_active=lambda *_: False)
    assert got["reverseproxy"]["overridden"] == 1
    assert got["general"] == {"multisite": False}


def test_a_service_name_with_an_underscore_still_owns_its_rows():
    from app.models.shelf_stats import service_plugin_stats

    config = _stats_config(["my_app.example.com"], {"my_app.example.com_USE_GZIP": {"value": "yes", "global": False, "method": "ui", "template": None}})
    got = service_plugin_stats(config, {"gzip": _plugin(["USE_GZIP"])}, is_active=lambda *_: True)
    assert got["gzip"]["overridden"] == 1


def test_no_services_means_zero_everywhere():
    from app.models.shelf_stats import service_plugin_stats

    got = service_plugin_stats(_stats_config([], {}), {"gzip": _plugin(["USE_GZIP"])}, is_active=lambda *_: True)
    assert got["gzip"] == {"multisite": True, "total": 0, "active": 0, "overridden": 0, "inherit": 0}


def test_the_global_route_hands_the_stats_to_the_shelf_and_survives_an_api_failure():
    source = (APP / "routes" / "global_settings.py").read_text(encoding="utf-8")
    page = source.split("def global_settings_page", 1)[1].split("def global_settings_plugin_page", 1)[0]
    assert "shelf_service_stats=" in page
    assert "service_plugin_stats(" in source
    assert (
        "except (ApiClientError, ApiUnavailableError)" in source.split("service_plugin_stats(", 1)[1][:1200]
        or "except Exception" in source.split("service_plugin_stats(", 1)[1][:1200]
    )
