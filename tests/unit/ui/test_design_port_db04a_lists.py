"""Wave 29 lane DB-04A, lists part 1: bans (B1 Unban all, B3 scope menu, B4 axis caption) and the services list (SV1).

* B1 renames the page-head "Clear all" to "Unban all" (the typed confirmation stays, its phrase follows the label).
* B3 adds a Scope menu (All / Global / Services) to the bans toolbar. The table is ``serverSide`` and its Scope search pane is
  already honoured by ``/bans/fetch``, so the menu asks the server through that same ``searchPanes[scope]`` parameter: the
  filtered actions and the exports read the request back, so they follow the menu with no further wiring.
* B4 writes a caption above the y axis of the "Active bans per interval" chart. The design's chart has a second axis (new bans),
  which the shipped chart deliberately does not have (see the note under it), so only the left caption is built.
* SV1: the Online/Draft and Block/Detect badges were already shipped; the Upstream and Certificate cells are new and are
  built from one page-level read of the two resource families (never per table draw).

The DOM tests run the real page scripts over ``domino`` and are skipped without it (``BW_TEST_DOMINO``), which is not a pass.
"""

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import PAGES, needs_dom, run_chunks  # noqa: E402
from test_row_actions import _render_dashboard_page, _services_context  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / "src/ui/app"
TEMPLATES = APP / "templates"
STATIC = APP / "static"
BANS_TEMPLATE = (TEMPLATES / "bans.html").read_text(encoding="utf-8")
SERVICES_TEMPLATE = (TEMPLATES / "services.html").read_text(encoding="utf-8")
BANS_JS = (PAGES / "bans.js").read_text(encoding="utf-8")
SERIES_JS = (PAGES / "bans-timeseries.js").read_text(encoding="utf-8")
SERVICES_JS = (PAGES / "services.js").read_text(encoding="utf-8")
BANS_CSS = STATIC / "css/pages/bans.css"
SERVICES_CSS = STATIC / "css/pages/services.css"
LOCALES = STATIC / "locales"

NEW_KEYS = (
    "bans.page.unban_all",
    "bans.unban_all.title",
    "bans.unban_all.message",
    "bans.unban_all.phrase",
    "bans.unban_all.confirm",
    "bans.scope_menu.all",
    "bans.scope_menu.global",
    "bans.scope_menu.services",
    "bans.scope_menu.hint_all",
    "bans.scope_menu.hint_global",
    "bans.scope_menu.hint_services",
    "bans.scope_menu.aria",
    "bans.scope_menu.showing",
    "table.header.upstream",
    "table.header.certificate",
    "tooltip.table.services.upstream",
    "tooltip.table.services.certificate",
    "services.link.open_upstream",
    "services.link.open_certificate",
)

PAYLOADS = [
    "a<img src=x onerror=window.pwned=1>b",
    'a"><script>window.vfprobe=1;</script>',
]


def _flat(path):
    out = {}

    def walk(node, prefix):
        for key, value in node.items():
            name = f"{prefix}{key}"
            if isinstance(value, dict):
                walk(value, name + ".")
            else:
                out[name] = value

    walk(json.loads(path.read_text(encoding="utf-8")), "")
    return out


# --------------------------------------------------------------------------------------------------------------- locale keys


@pytest.mark.parametrize("key", NEW_KEYS)
def test_every_new_key_is_in_the_english_catalog(key):
    assert key in _flat(LOCALES / "en.json")


def test_every_new_key_reaches_every_locale_file():
    for path in sorted(LOCALES.glob("*.json")):
        flat = _flat(path)
        assert not [key for key in NEW_KEYS if key not in flat], path.name


# ------------------------------------------------------------------------------------------------------------ B1 Unban all


def test_the_page_head_button_says_unban_all_with_the_open_lock_icon():
    button = re.search(r'<button type="button"\s+id="bans-clear-all-btn".*?</button>', BANS_TEMPLATE, re.DOTALL).group(0)
    assert '_("bans.page.unban_all")' in button
    assert "bx-lock-open-alt" in button
    assert "clear_all" not in button


def test_the_typed_confirmation_is_kept_and_its_phrase_follows_the_label():
    block = BANS_JS[BANS_JS.index('$("#bans-clear-all-btn").on("click"') :]
    block = block[: block.index("postForm(")]
    assert "BWTypedConfirm.open" in block, "the typed confirmation is the guard of the destructive action"
    for key, fallback in (
        ("bans.unban_all.title", "Unban all clients"),
        ("bans.unban_all.phrase", "unban all"),
        ("bans.unban_all.confirm", "Unban all"),
    ):
        assert f't("{key}", "{fallback}")' in block
    assert "bans.clear_all" not in block


def test_the_english_texts_are_the_design_wording():
    en = _flat(LOCALES / "en.json")
    assert en["bans.page.unban_all"] == "Unban all"
    assert en["bans.unban_all.phrase"] == "unban all"
    assert en["bans.unban_all.confirm"] == "Unban all"


# ---------------------------------------------------------------------------------------------------------- B3 scope menu

SCOPE_HTML = (
    '<div id="bans-live-status"></div><button class="bans-scope-btn"><i class="bx bx-layer"></i><span class="bans-scope-label">All scopes</span></button>'
)
# the page's `t` is i18next's, which interpolates; the driver's does not
T_WITH_INTERPOLATION = "t = (key, fallback, options) => { let text = fallback || key; for (const name in options || {}) text = text.replace('{{' + name + '}}', options[name]); return text; };"


def _scope_spec(call, html=SCOPE_HTML):
    return {
        "chunks": [
            ["\n  const BAN_SCOPES = ", "\n  };\n"],
            ["\n  const banScopeLabel = ", "\n  // Runs on `preXhr`"],
            ["\n  const banScopeRequest = ", "\n  };\n"],
            ["\n  const syncBanScopeButton = ", "\n  };\n"],
        ],
        "html": html,
        "pre": "let banScope = 'all'; " + T_WITH_INTERPOLATION,
        "call": call,
        "root": "body",
    }


@needs_dom
def test_all_scopes_leaves_the_request_alone(tmp_path):
    out = run_chunks(
        tmp_path,
        "bans.js",
        _scope_spec("const d = { start: 0, searchPanes: { country: { 0: 'FR' } } }; banScopeRequest(d); return JSON.stringify(d);"),
    )
    assert out["error"] is None
    assert json.loads(out["result"]) == {"start": 0, "searchPanes": {"country": {"0": "FR"}}}


@needs_dom
@pytest.mark.parametrize(("scope", "pane"), [("global", "global"), ("services", "service")])
def test_a_scope_asks_the_server_through_the_scope_search_pane(tmp_path, scope, pane):
    # the server's pane value for service bans is "service", not "services" (routes/bans.py filter_by_search_panes)
    out = run_chunks(
        tmp_path,
        "bans.js",
        _scope_spec(f"banScope = '{scope}'; const d = {{}}; banScopeRequest(d); return JSON.stringify(d);"),
    )
    assert out["error"] is None
    assert json.loads(out["result"]) == {"searchPanes": {"scope": {"0": pane}}}


@needs_dom
def test_the_menu_wins_over_a_scope_pane_selection_but_keeps_the_other_panes(tmp_path):
    out = run_chunks(
        tmp_path,
        "bans.js",
        _scope_spec(
            "banScope = 'services'; const d = { searchPanes: { scope: { 0: 'global', 1: 'service' }, country: { 0: 'FR' } } };"
            " banScopeRequest(d); return JSON.stringify(d);"
        ),
    )
    assert out["error"] is None
    assert json.loads(out["result"]) == {"searchPanes": {"scope": {"0": "service"}, "country": {"0": "FR"}}}


@needs_dom
def test_the_request_serialises_to_the_parameter_the_server_reads(tmp_path):
    out = run_chunks(
        tmp_path,
        "bans.js",
        _scope_spec("banScope = 'global'; const d = {}; banScopeRequest(d); return decodeURIComponent($.param(d));"),
    )
    assert out["result"] == "searchPanes[scope][0]=global"


@needs_dom
@pytest.mark.parametrize(
    ("scope", "icon", "label", "aria"),
    [
        ("all", "bx-layer", "All scopes", "Scope: all bans"),
        ("global", "bx-globe", "Global", "Scope: global bans only"),
        ("services", "bx-server", "Services", "Scope: service bans only"),
    ],
)
def test_the_toolbar_button_shows_the_scope_it_filters_by(tmp_path, scope, icon, label, aria):
    out = run_chunks(
        tmp_path,
        "bans.js",
        {
            **_scope_spec(
                f"banScope = '{scope}'; syncBanScopeButton();"
                " const b = $('.bans-scope-btn');"
                " return JSON.stringify({ icon: b.find('.bx').attr('class'), label: b.find('.bans-scope-label').text(),"
                " aria: b.attr('aria-label'), active: b.hasClass('is-active') });"
            ),
        },
    )
    assert out["error"] is None
    shown = json.loads(out["result"])
    assert icon in shown["icon"].split()
    assert shown["label"] == label
    assert shown["aria"] == aria
    assert shown["active"] is (scope != "all")


def test_the_scope_menu_is_a_toolbar_collection_that_reloads_the_table_from_the_first_page():
    block = BANS_JS[BANS_JS.index("let banScope = ") :]
    assert "bans-scope-btn" in block
    # after init, so SearchPanes' own preXhr handler (registered at init) has already written its panes
    assert re.search(r'const dt = initializeDataTable\(bans_config\);\s*dt\.on\("preXhr\.dt", \(e, settings, data\) => banScopeRequest\(data\)\);', block)
    # a user change reloads (resetting paging) and tells the live region, never the auto-refresh flash
    assert "dt.ajax.reload();" in block
    assert "bans.scope_menu.showing" in block


def test_the_scope_menu_sits_in_the_toolbar_before_the_selection_actions():
    toolbar = BANS_JS[BANS_JS.index("layout.topStart.buttons = [") :]
    order = [
        toolbar.index(marker) for marker in ('extend: "auto_refresh"', "bans-scope-btn", 'className: "btn btn-sm btn-outline-primary action-button disabled"')
    ]
    assert order == sorted(order)


# ----------------------------------------------------------------------------------------------------------- B4 axis caption


@needs_dom
def test_the_caption_sits_above_the_top_label_of_the_axis(tmp_path):
    html = (
        '<div id="wrap"><div id="bans-timeseries-chart"><svg><g class="apexcharts-yaxis">'
        '<text class="apexcharts-yaxis-label" id="top"></text><text class="apexcharts-yaxis-label" id="low"></text></g></svg></div></div>'
    )
    out = run_chunks(
        tmp_path,
        "bans-timeseries.js",
        {
            "chunks": [["  function placeAxisCaption(", "\n  }\n"]],
            "html": html,
            "call": (
                "const rect = (l, t, w) => ({ left: l, top: t, width: w, height: 12, right: l + w, bottom: t + 12 });"
                " document.getElementById('wrap').getBoundingClientRect = () => rect(10, 100, 600);"
                " document.getElementById('top').getBoundingClientRect = () => rect(30, 140, 18);"
                " document.getElementById('low').getBoundingClientRect = () => rect(30, 220, 18);"
                " const host = document.getElementById('bans-timeseries-chart');"
                " placeAxisCaption(host, 'Active bans'); placeAxisCaption(host, 'Active bans');"
                " const caps = Array.from(document.querySelectorAll('#wrap > .ts-axis-cap'));"
                " return JSON.stringify(caps.map((c) => ({ text: c.textContent, top: c.style.top, left: c.style.left,"
                " hidden: c.getAttribute('aria-hidden') })));"
            ),
            "root": "body",
        },
    )
    assert out["error"] is None
    # one caption however often the chart repaints; top = 140 - 100 - 20, left = 30 - 10
    assert json.loads(out["result"]) == [{"text": "Active bans", "top": "20px", "left": "20px", "hidden": "true"}]


@needs_dom
def test_no_caption_is_written_while_the_axis_has_no_label(tmp_path):
    out = run_chunks(
        tmp_path,
        "bans-timeseries.js",
        {
            "chunks": [["  function placeAxisCaption(", "\n  }\n"]],
            "html": '<div id="wrap"><div id="bans-timeseries-chart"><svg><g class="apexcharts-yaxis"></g></svg></div></div>',
            "call": "placeAxisCaption(document.getElementById('bans-timeseries-chart'), 'Active bans'); return document.querySelectorAll('.ts-axis-cap').length;",
            "root": "body",
        },
    )
    assert out["error"] is None
    assert out["result"] == 0


def test_the_chart_places_its_caption_after_every_paint_and_leaves_room_for_it():
    assert 'placeAxisCaption(host, t("bans.chart.timeseries.series", "Active bans"))' in SERIES_JS
    assert re.search(r"events:\s*\{[^}]*mounted[^}]*updated", SERIES_JS, re.DOTALL)
    assert re.search(r"padding:\s*\{[^}]*top:", SERIES_JS)


def test_the_chart_host_has_a_positioned_wrapper_for_the_caption():
    chart = re.search(r'<div class="bans-chart-wrap">\s*<div id="bans-timeseries-chart"', BANS_TEMPLATE)
    assert chart, "the caption is positioned against the wrapper, which the table-free card body is not"


# ------------------------------------------------------------------------------------------------------------- page sheets


def test_the_bans_sheet_exists_is_linked_and_uses_logical_properties_only():
    css = BANS_CSS.read_text(encoding="utf-8")
    assert "css/pages/bans.css" in BANS_TEMPLATE
    code = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    assert not re.search(r"(?<![-\w])(left|right|margin-left|margin-right|padding-left|padding-right|border-left|border-right)\s*:", code)
    assert not re.search(r"text-align\s*:\s*(left|right)", code)
    rule = re.search(r"\.ts-axis-cap\s*\{([^}]*)\}", code).group(1)
    for declaration in ("position: absolute", "pointer-events: none", "white-space: nowrap", "font-size: 12px"):
        assert declaration in rule
    assert "var(--bw-fg-2" in rule
    assert re.search(r"\.bans-chart-wrap\s*\{[^}]*position:\s*relative", code)


def test_the_scope_button_has_an_active_state_that_is_not_colour_alone():
    code = re.sub(r"/\*.*?\*/", "", BANS_CSS.read_text(encoding="utf-8"), flags=re.DOTALL)
    assert re.search(r"\.bans-scope-btn\.is-active[^{]*\{[^}]*(font-weight|box-shadow|border)", code)


# ---------------------------------------------------------------------------------------------------------- SV1 route side


@pytest.fixture(scope="module")
def services_route():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.CORE_PLUGINS_PATH = Path("/nonexistent")
    dependencies.DATA = {}
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    name = "app.routes._services_links_test"
    spec = importlib.util.spec_from_file_location(name, APP / "routes/services.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, name: module}):
        spec.loader.exec_module(module)
        yield module


def _pool(pid, name, *services):
    return {"id": pid, "name": name, "services": [{"service_id": s, "match_path": "/"} for s in services]}


def _cert(cid, name, *services):
    return {"id": cid, "name": name, "attachments": [{"service_id": s} for s in services]}


def test_the_links_are_grouped_by_service(services_route):
    client = services_route.API_CLIENT
    client.reset_mock()
    client.get_upstreams.return_value = {
        "upstreams": [_pool("u1", "pool-a", "a.example.com", "b.example.com"), _pool("u2", "pool-b", "a.example.com")],
        "total": 2,
    }
    client.get_certificates.return_value = {"certificates": [_cert("c1", "wild", "a.example.com")], "total": 1}
    assert services_route._service_resource_links() == {
        "a.example.com": {"upstreams": [{"id": "u1", "name": "pool-a"}, {"id": "u2", "name": "pool-b"}], "certificates": [{"id": "c1", "name": "wild"}]},
        "b.example.com": {"upstreams": [{"id": "u1", "name": "pool-a"}], "certificates": []},
    }


def test_a_resource_without_attachments_adds_nothing(services_route):
    client = services_route.API_CLIENT
    client.reset_mock()
    client.get_upstreams.return_value = {"upstreams": [_pool("u1", "idle")], "total": 1}
    client.get_certificates.return_value = {"certificates": [_cert("c1", "idle")], "total": 1}
    assert services_route._service_resource_links() == {}


def test_a_failing_family_costs_its_column_never_the_page(services_route):
    client = services_route.API_CLIENT
    client.reset_mock()
    client.get_upstreams.side_effect = RuntimeError("api down")
    client.get_certificates.return_value = {"certificates": [_cert("c1", "wild", "a.example.com")], "total": 1}
    try:
        assert services_route._service_resource_links() == {"a.example.com": {"upstreams": [], "certificates": [{"id": "c1", "name": "wild"}]}}
    finally:
        client.get_upstreams.side_effect = None


def test_the_read_pages_past_the_first_five_hundred(services_route):
    client = services_route.API_CLIENT
    client.reset_mock()
    first = [_pool(f"u{i}", f"pool-{i}") for i in range(500)]
    second = [_pool("last", "pool-last", "z.example.com")]
    client.get_upstreams.side_effect = [{"upstreams": first, "total": 501}, {"upstreams": second, "total": 501}]
    client.get_certificates.return_value = {"certificates": [], "total": 0}
    try:
        assert services_route._service_resource_links() == {"z.example.com": {"upstreams": [{"id": "last", "name": "pool-last"}], "certificates": []}}
        assert [call.kwargs["offset"] for call in client.get_upstreams.call_args_list] == [0, 500]
    finally:
        client.get_upstreams.side_effect = None


def test_the_page_route_hands_the_links_to_the_template_once_per_render():
    source = (APP / "routes/services.py").read_text(encoding="utf-8")
    page = source[source.index("def services_page()") : source.index("_SERVICE_COLUMNS = ")]
    assert "service_links=_service_resource_links()" in page
    fetch = source[source.index("def services_fetch()") : source.index("_SERVICE_EXPORT_HEADERS")]
    assert "_service_resource_links" not in fetch, "the table draws on every keystroke: the two resource reads belong to the page render"


# ------------------------------------------------------------------------------------------------------ SV1 template side


def _render_services(**extra):
    context = _services_context()
    context.update(extra)
    return _render_dashboard_page("services.html", **context)


def test_the_services_template_links_its_sheet():
    assert "css/pages/services.css" in SERVICES_TEMPLATE


def test_the_two_new_headers_come_before_the_actions_header():
    headers = re.findall(r'<th[^>]*>(?:\s*<span>\{\{ _\("([^"]+)"\) \}\}</span>)?', SERVICES_TEMPLATE)
    names = [h for h in headers if h]
    assert names[-3:] == ["table.header.upstream", "table.header.certificate", "table.header.actions"]


def test_the_links_reach_the_script_as_one_escaped_json_attribute():
    links = {"a.example.com": {"upstreams": [{"id": "u1", "name": "it's <b>"}], "certificates": []}}
    html = _render_services(service_links=links)
    match = re.search(r"""<input type="hidden"\s+id="service_links"\s+value='([^']*)'""", html)
    assert match, "the links must travel in a single-quoted attribute (tojson escapes the single quote)"
    assert "<b>" not in match.group(1)
    assert json.loads(match.group(1)) == links
    assert 'id="upstreams_url"' in html and 'id="certificates_url"' in html


def test_the_template_still_renders_without_links():
    html = _render_services()
    assert 'id="service_links"' in html
    assert "{}" in re.search(r"""id="service_links"\s+value='([^']*)'""", html).group(1)


# ------------------------------------------------------------------------------------------------------- SV1 script side

LINK_CHUNKS = [
    ["\n  const escapeAttr = ", '.replace(/\'/g, "&#39;");\n'],
    ["\n  // SV1 links begin", "\n  // SV1 links end\n"],
]
LINK_HTML = '<input id="service_links" value=\'{"a.example.com":{"upstreams":[{"id":"u1","name":"pool-a"},{"id":"u2","name":"pool-b"}],"certificates":[{"id":"c1","name":"wild"}]}}\'><input id="upstreams_url" value="/upstreams"><input id="certificates_url" value="/certificates">'


def _links_spec(call, html=LINK_HTML):
    return {
        "chunks": LINK_CHUNKS,
        "html": html,
        "pre": T_WITH_INTERPOLATION,
        "call": call,
        "root": "body",
    }


@needs_dom
def test_the_upstream_cell_links_to_the_upstreams_page_with_a_count_for_the_rest(tmp_path):
    out = run_chunks(tmp_path, "services.js", _links_spec("$('body').append(renderResourceLinks('upstreams', 'a.example.com'));"))
    assert out["error"] is None
    assert out["text"].replace(" ", "").startswith("pool-a+1") or "pool-a" in out["text"]
    out = run_chunks(
        tmp_path,
        "services.js",
        _links_spec("const h = renderResourceLinks('upstreams', 'a.example.com'); return h;"),
    )
    html = out["result"]
    assert 'href="/upstreams"' in html
    assert "pool-a" in html and "+1" in html
    assert "pool-b" in html, "every attached name is in the title, not only the first"


@needs_dom
def test_the_certificate_cell_links_to_the_certificates_page(tmp_path):
    out = run_chunks(tmp_path, "services.js", _links_spec("return renderResourceLinks('certificates', 'a.example.com');"))
    assert 'href="/certificates"' in out["result"]
    assert "wild" in out["result"]
    assert "bxs-certification" in out["result"]


@needs_dom
@pytest.mark.parametrize("kind", ["upstreams", "certificates"])
def test_a_service_without_the_resource_shows_a_dash_not_a_link(tmp_path, kind):
    out = run_chunks(tmp_path, "services.js", _links_spec(f"return renderResourceLinks('{kind}', 'unknown.example.com');"))
    assert out["error"] is None
    assert "<a " not in out["result"]
    assert "—" in out["result"]


@needs_dom
@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.parametrize("kind", ["upstreams", "certificates"])
def test_a_resource_name_is_inserted_as_text(tmp_path, kind, payload):
    spec = _links_spec(
        f"const links = JSON.parse($('#service_links').val()); links['x.example.com'] = {{ {kind}: [{{ id: 'i', name: payload }}] }};"
        " $('#service_links').val(JSON.stringify(links));"
        f" $('body').append(renderResourceLinks('{kind}', 'x.example.com'));"
    )
    # the chunk reads the links once at start-up, so rebuild them from the payload before cutting it out
    spec["html"] = (
        '<input id="service_links" value=\'' + json.dumps({"x.example.com": {kind: [{"id": "i", "name": payload}]}}).replace("'", "&#39;") + "'>"
        '<input id="upstreams_url" value="/upstreams"><input id="certificates_url" value="/certificates">'
    )
    spec["call"] = f"$('body').append(renderResourceLinks('{kind}', 'x.example.com'));"
    out = run_chunks(tmp_path, "services.js", spec, payload)
    assert out["error"] is None
    assert out["injected"] == 0, "a resource name was parsed as markup"
    assert payload in out["text"]


def test_the_table_has_the_two_cells_before_the_actions_column():
    columns = SERVICES_JS[SERVICES_JS.index('columns: [\n        { data: null, defaultContent: "", orderable: false },') :]
    columns = columns[: columns.index("],")]
    assert columns.count("orderable: false") == 5, "details, select, upstream, certificate, actions: none of them sortable"
    assert '{ data: "last_update" },' in columns


def test_the_new_cells_neither_sort_nor_enter_the_search_index():
    # `/services/fetch` filters and sorts on the server by the row's own fields: the two cells are render-only
    defs = SERVICES_JS[SERVICES_JS.index("targets: [9, 10]") - 400 : SERVICES_JS.index("targets: [9, 10]") + 400]
    assert "orderable: false" in defs
    assert 'type === "display"' in defs


def test_the_sheet_for_the_links_exists_and_is_logical():
    code = re.sub(r"/\*.*?\*/", "", SERVICES_CSS.read_text(encoding="utf-8"), flags=re.DOTALL)
    assert ".svc-resource-link" in code
    assert not re.search(r"(?<![-\w])(left|right|margin-left|margin-right|padding-left|padding-right)\s*:", code)


# ---------------------------------------------------------------------------- SV1 badges and the kept entry points (pin)


@needs_dom
@pytest.mark.parametrize(
    ("call", "expected"),
    [
        ("return renderType('online', 'a.example.com');", ["bg-label-bw-green", 'data-value="online"', "Online"]),
        ("return renderType('draft', 'a.example.com');", ["bg-label-warning", 'data-value="draft"', "Draft"]),
        ("return renderSecurityMode('block');", ["bg-label-primary", 'data-value="block"', "Block"]),
        ("return renderSecurityMode('detect');", ["bg-label-warning", 'data-value="detect"', "Detect"]),
    ],
)
def test_the_status_and_security_mode_badges_were_already_the_design_ones(tmp_path, call, expected):
    out = run_chunks(
        tmp_path,
        "services.js",
        {
            "chunks": [
                ["\n  const escapeAttr = ", '.replace(/\'/g, "&#39;");\n'],
                ["\n  const idFor = ", "\n\n"],
                ["\n  function renderType(", "\n  }\n"],
                ["\n  function renderSecurityMode(", "\n  }\n"],
            ],
            "html": "",
            "call": call,
            "root": "body",
        },
    )
    assert out["error"] is None
    for needle in expected:
        assert needle in out["result"]


def test_the_new_service_button_stays_a_link_to_the_wizard_page_and_import_stays_on_the_query():
    assert 'tag="a", href=url_for("services.services_service_page", service="new")' in SERVICES_TEMPLATE
    assert 'get("import") === "1"' in SERVICES_JS
    assert 'id="modal-import-services"' in SERVICES_TEMPLATE
