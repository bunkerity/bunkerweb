"""Design port part B, lane DB-04B (lists 2): logs, cache, web cache, timings, threat map, reports offenders.

Rows LG1 (logs order toggle), CA1 (cache Global scope badge), WC2 (web cache instances filters), TM1 (timings share bar,
per-request column, filters), T3 (threat map country layer out of the Tab order) and the offenders country cell that has to follow
the flag-or-code preference (``BWCountryFlag.html()``).

The files are read from ``BW_TEST_DB04B_APP`` when set (a copy of ``src/ui/app`` as it stood before this lane), which is how the RED
run is made: the same tests, against the code they were written to fail on.

Skipped when node or ``domino`` is absent: point ``BW_TEST_DOMINO`` at a ``domino`` package.
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402
from conftest import english  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
APP = Path(os.environ.get("BW_TEST_DB04B_APP") or ROOT / "src/ui/app")
TEMPLATES = APP / "templates"
PAGES = APP / "static/js/pages"
COMPONENTS = APP / "static/js/components"


def _env():
    env = Environment(
        loader=ChoiceLoader(
            [DictLoader({"dashboard.html": "{% block page_head %}{% endblock %}{% block content %}{% endblock %}"}), FileSystemLoader(TEMPLATES)]
        ),
        autoescape=True,
    )
    env.globals.update(
        csrf_token=lambda: "t",
        url_for=lambda endpoint, **_kwargs: f"/{endpoint}",
        rtl_sheet=lambda path: path,
        request=SimpleNamespace(is_secure=True),
    )
    env.filters["to_iso"] = lambda value: str(value)
    return env


def _route(name, stubs):
    module_name = f"app.routes._db04b_{name}"
    spec = importlib.util.spec_from_file_location(module_name, APP / "routes" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**stubs, module_name: module}):
        spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def timings_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    app_utils = ModuleType("app.utils")
    app_utils.flash = Mock()
    return _route("timings", {"app.dependencies": dependencies, "app.utils": app_utils})


# ---------------------------------------------------------------- LG1: logs order toggle ------------------------------------------------


def _logs_live_html():
    return (
        _env()
        .get_template("logs.html")
        .render(
            files={"main": ["a.log", "b.log"], "letsencrypt": []},
            current_file="",
            logs="",
            page_num=1,
            current_page=1,
            script_nonce="n",
            style_nonce="n",
            is_readonly=False,
        )
    )


def test_live_logs_toolbar_carries_an_order_toggle_that_reports_its_state():
    html = _logs_live_html()
    button = re.search(r'<button[^>]*id="log-order"[^>]*>.*?</button>', html, re.S)

    assert button, "the live toolbar has an order toggle"
    tag = button.group(0)
    assert 'aria-pressed="false"' in tag, "off = the order the page always had (oldest first, follow the bottom)"
    assert 'type="button"' in tag
    assert english("logs.order_oldest") in tag, "the label names the order shown now"
    assert 'aria-label="' + english("logs.order_tip_newest") in tag or english("logs.order_tip_newest") in tag, "the accessible name says what a click does"


LOG_EXTRA = r"""
const stored = {};
window.sessionStorage = { getItem: k => (k in stored ? stored[k] : null), setItem: (k, v) => { stored[k] = String(v); } };
Element.prototype.setAttribute = function (k, v) { (this.attrs ||= {})[k] = String(v); };
Element.prototype.getAttribute = function (k) { return this.attrs ? this.attrs[k] : null; };
let classes = new Set();
elements['log-order'] = new Element();
elements['log-order'].classList = { toggle(name, on) { on ? classes.add(name) : classes.delete(name); } };
elements['log-order'].replaceChildren = function (...items) { this.children = items; };
elements['log-order'].textContent = '';
const order = () => stream.children.map(c => c.textContent);
"""


def _logs_run(body, extra=LOG_EXTRA):
    from test_logs_live_bounded import HARNESS  # the instrumented DOM the bounded-render tests already use

    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed to exercise the log renderer")
    classifier = (PAGES / "logs-classify.js").read_text().replace("export ", "")
    page = (PAGES / "logs-live.js").read_text().split('from "./logs-classify.js";', 1)[1]
    result = subprocess.run([node, "-e", HARNESS + extra + classifier + page + body], capture_output=True, text=True, timeout=30)
    print(result.stdout)
    assert result.returncode == 0, result.stdout + result.stderr


LOG_SEED = r"""
const es = boot();
send(es, 'refresh', '[2026-12-14 10:00:01 +0000] [INFO] first\n[2026-12-14 10:00:02 +0000] [INFO] second\n[2026-12-14 10:00:03 +0000] [INFO] third\n', 'source0.log');
for (let i = 1; i < 8; i++) send(es, 'refresh', '', `source${i}.log`);
advance();
const tail = () => order().map(s => s.replace(/^.*\] /, ''));
"""


def test_logs_default_order_is_unchanged_and_the_toggle_reverses_it_both_ways():
    _logs_run(LOG_SEED + r"""
assert.deepEqual(tail(), ['first', 'second', 'third'], 'oldest first by default');
elements['log-order'].handlers.click(); advance();
assert.deepEqual(tail(), ['third', 'second', 'first'], 'newest first after one click');
assert.equal(elements['log-order'].attrs['aria-pressed'], 'true');
elements['log-order'].handlers.click(); advance();
assert.deepEqual(tail(), ['first', 'second', 'third'], 'and back');
assert.equal(elements['log-order'].attrs['aria-pressed'], 'false');
""")


def test_logs_newest_first_puts_a_live_line_on_top_and_follows_the_top():
    _logs_run(LOG_SEED + r"""
elements['log-order'].handlers.click(); advance();
assert.equal(stream.scrollTop, 0, 'switching shows the newest line, which is at the top');
send(es, 'append', '[2026-12-14 10:00:04 +0000] [INFO] fourth\n'); advance();
assert.deepEqual(tail(), ['fourth', 'third', 'second', 'first']);
assert.equal(stream.scrollTop, 0, 'the view follows the newest line');
stream.scrollTop = 500;
send(es, 'append', '[2026-12-14 10:00:05 +0000] [INFO] fifth\n'); advance();
assert.equal(stream.scrollTop, 500, 'a reader who scrolled away is not pulled back');
""")


def test_logs_oldest_first_still_follows_the_bottom_on_a_live_line():
    _logs_run(LOG_SEED + r"""
send(es, 'append', '[2026-12-14 10:00:04 +0000] [INFO] fourth\n'); advance();
assert.deepEqual(tail(), ['first', 'second', 'third', 'fourth']);
assert.equal(stream.scrollTop, stream.scrollHeight, 'unchanged behaviour: follow the bottom');
""")


def test_logs_order_choice_is_kept_for_the_session():
    _logs_run(LOG_SEED + r"""
elements['log-order'].handlers.click(); advance();
assert.equal(stored.bw_log_order, 'desc');
elements['log-order'].handlers.click(); advance();
assert.equal(stored.bw_log_order, 'asc');
""")
    _logs_run(
        LOG_SEED + r"""
assert.deepEqual(tail(), ['third', 'second', 'first'], 'a reload in the same tab keeps the order');
assert.equal(elements['log-order'].attrs['aria-pressed'], 'true');
""",
        extra=LOG_EXTRA.replace("const stored = {};", "const stored = { bw_log_order: 'desc' };"),
    )


# ---------------------------------------------------------------- CA1: cache Global scope badge ------------------------------------------


def _cache_html():
    caches = [
        {"service": "global", "plugin": "p", "job_name": "j", "file_name": "a.json", "last_update": "Never", "checksum": "x"},
        {"service": "www.example.com", "plugin": "p", "job_name": "j", "file_name": "b.json", "last_update": "Never", "checksum": "y"},
    ]
    return (
        _env()
        .get_template("cache.html")
        .render(
            caches=caches,
            services="",
            cache_service="",
            cache_plugin="",
            cache_job_name="",
            columns_preferences_defaults={"cache": {}},
            columns_preferences={},
            is_readonly=False,
            script_nonce="n",
            style_nonce="n",
        )
    )


def test_cache_global_badge_says_it_is_cached_for_every_service():
    html = _cache_html()
    badge = re.search(r"<span[^>]*cache-scope-global[^>]*>.*?</span>", html, re.S)

    assert badge, "the Global badge is still there"
    tag = badge.group(0)
    assert f'data-ftip="{english("cache.scope_global_tip")}"' in tag, "the hover and focus tip of the design"
    assert 'tabindex="0"' in tag, "reachable by keyboard so the tip shows on focus"
    assert 'data-scope="global"' in tag, "the scope the delete form posts, independent of the translated label"
    assert english("scope.global") in tag
    service = re.search(r"<a[^>]*cache-scope-service[^>]*>", html)
    assert service and "data-scope" not in service.group(0)


@needs_dom
def test_deleting_a_global_file_posts_the_literal_global_not_its_translated_label(tmp_path):
    badge = re.search(r"<span[^>]*cache-scope-global[^>]*>.*?</span>", _cache_html(), re.S).group(0)
    # The label is whatever language the page was rendered in: the scope must not be read from it.
    badge = badge.replace(f">{english('scope.global')}<", ">Globaal<")
    spec = {
        "chunks": [["  const cacheFileFromRowData", "\n  };"]],
        "call": "return cacheFileFromRowData([null, null, '<a>a.json</a>', 'j', 'p', " + json.dumps(badge) + "]).service;",
    }

    out = run_chunks(tmp_path, "cache.js", spec) if APP == ROOT / "src/ui/app" else _run_chunks_at(tmp_path, "cache.js", spec)

    assert out["error"] is None
    assert out["result"] == "global"


def _run_chunks_at(tmp_path, page, spec, payload=""):
    """``run_chunks`` reads from the repository; the RED run points it at the pre-change copy instead."""
    import _ui_js_port34_driver as driver

    with patch.object(driver, "PAGES", PAGES):
        return driver.run_chunks(tmp_path, page, spec, payload)


# ---------------------------------------------------------------- WC2: web cache instances filters --------------------------------------


@pytest.fixture(scope="module")
def web_cache_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    return _route("web_cache", {"app.dependencies": dependencies})


def test_web_cache_instances_carry_their_deployment_type(web_cache_module):
    module = web_cache_module
    client = module.API_CLIENT
    client.reset_mock(return_value=True, side_effect=True)
    client.get_web_cache_status.return_value = {"status": "success", "instances": {"node": {"data": {"enabled": True}}}}
    client.get_web_cache_metrics.return_value = {"status": "success", "instances": {}}
    client.get_instances.return_value = [{"hostname": "node", "name": "Node A", "type": "pod"}, {"hostname": "n2", "name": "N2"}]
    render = Mock(return_value="rendered")

    with patch.object(module, "render_template", render):
        from flask import Flask

        app = Flask(__name__)
        app.secret_key = "t"
        with app.test_request_context("/web-cache"):
            module.web_cache_page.__wrapped__()

    types = [row.get("type", "MISSING") for row in render.call_args.kwargs["instances_data"]]
    assert types == ["pod", None], "the type of each instance reaches the template, None when the API has none"


def _web_cache_html():
    def instance(host, kind, **extra):
        base = {
            "hostname": host,
            "name": host,
            "type": kind,
            "reachable": True,
            "response_error": False,
            "enabled": True,
            "file_count": 1,
            "size_bytes": 1,
            "path": "/cache",
            "counters": {},
            "total_requests": 0,
        }
        base.update(extra)
        return base

    return (
        _env()
        .get_template("web_cache.html")
        .render(
            instances_data=[instance("a", "container"), instance("b", "pod"), instance("c", None, reachable=False)],
            cache_statuses=("HIT", "MISS"),
            status_totals={"HIT": 0, "MISS": 0},
            summary={
                "total_instances": 3,
                "reporting_count": 2,
                "total_services": 0,
                "active_services": 0,
                "enabled_services": 0,
                "total_files": 0,
                "total_size_bytes": 0,
                "total_requests": 0,
                "hit_rate": None,
            },
            services_data=[],
            is_readonly=False,
            script_nonce="n",
            style_nonce="n",
        )
    )


def test_web_cache_instances_card_has_a_type_column_and_a_filters_panel():
    html = _web_cache_html()
    card = html[html.index('id="web-cache-instances"') :]
    card = card[: card.index("web-cache-instances-none")]

    assert f">{english('web_cache.type')}</th>" in card
    assert re.findall(r'data-wc-type="([^"]*)"', card) == ["container", "pod", ""]
    toggle = re.search(r'<button[^>]*aria-controls="web-cache-filters"[^>]*>', card)
    assert toggle and 'aria-expanded="false"' in toggle.group(0), "a Filters button opens the panel"
    panel = re.search(r'<div[^>]*id="web-cache-filters"[^>]*>', card)
    assert panel and "adv-filters" in panel.group(0) and " hidden" in panel.group(0)
    assert 'id="web-cache-instance-state"' in card[card.index("web-cache-filters") :], "the cache state select lives in the panel"
    types = re.search(r'<select[^>]*id="web-cache-instance-type".*?</select>', card, re.S).group(0)
    assert [v for v in re.findall(r'<option value="([^"]*)"', types)] == ["", "container", "pod", "static"]


# domino has no `dataset` and does not reflect `hidden`: both are what the page scripts read and write.
DOM_SHIMS = (
    "const E = window.Element.prototype;"
    "Object.defineProperty(E, 'dataset', { get() { const el = this; return new Proxy({}, { get: (_, k) => { const v = el.getAttribute('data-' + String(k).replace(/[A-Z]/g, (m) => '-' + m.toLowerCase())); return v === null ? undefined : v; } }); } });"
    "Object.defineProperty(E, 'hidden', { get() { return this.hasAttribute('hidden'); }, set(v) { v ? this.setAttribute('hidden', '') : this.removeAttribute('hidden'); } });"
)
WC_EVENTS = DOM_SHIMS + (
    "const fire = (el, name) => { const e = document.createEvent('Event'); e.initEvent(name, true, true); el.dispatchEvent(e); };"
    "const shown = () => [...document.querySelectorAll('#web-cache-instances tr[data-wc-state]')].filter((r) => !r.hidden).map((r) => r.getAttribute('data-wc-state') + '/' + r.getAttribute('data-wc-type'));"
)


def _web_cache_fragment():
    html = _web_cache_html()
    start = html.index('id="web-cache-instances"')
    start = html.rindex("<div", 0, start)
    return html[start : html.index("</tbody>", start) + 8] + "</table></div>" + '<p id="web-cache-instances-none" hidden></p>'


@needs_dom
def test_web_cache_type_and_state_filters_combine_with_the_search(tmp_path):
    spec = {
        "chunks": [["// Instances card:", "      filter();\n    });\n  }\n"]],
        "html": _web_cache_fragment(),
        "pre": WC_EVENTS,
        "call": (
            "const typeSel = document.getElementById('web-cache-instance-type');"
            "const stateSel = document.getElementById('web-cache-instance-state');"
            "const out = { all: shown() };"
            "typeSel.value = 'pod'; fire(typeSel, 'change'); out.pod = shown();"
            "typeSel.value = 'container'; stateSel.value = 'down'; fire(stateSel, 'change'); out.none = shown();"
            "stateSel.value = ''; fire(stateSel, 'change'); out.container = shown();"
            "return out;"
        ),
    }

    done = run_chunks(tmp_path, "web-cache.js", spec) if APP == ROOT / "src/ui/app" else _run_chunks_at(tmp_path, "web-cache.js", spec)
    assert done["error"] is None, done["error"]
    out = done["result"]

    assert out["all"] == ["available/container", "available/pod", "down/"]
    assert out["pod"] == ["available/pod"]
    assert out["none"] == []
    assert out["container"] == ["available/container"]


# ---------------------------------------------------------------- TM1: timings -----------------------------------------------------------

TIMINGS_PAYLOAD = {
    "metrics": {"request": {"count": 1000, "sum": 12.0, "max": 0.9, "mean": 0.012}},
    "antibot": {"access": {"count": 1000, "sum": 0.6, "max": 0.004, "mean": 0.0006}},
    "blacklist": {"access": {"count": 1000, "sum": 0.09, "max": 0.0009, "mean": 0.00009}},
    "jobs": {"init_worker": {"count": 4, "sum": 2.5, "max": 0.8, "mean": 0.625}},
}


def test_timings_rows_carry_what_each_plugin_costs_one_request(timings_module):
    rows, _total = timings_module._rows(TIMINGS_PAYLOAD)
    by_plugin = {row["plugin"]: row for row in rows}

    assert by_plugin["antibot"]["per_request"] == pytest.approx(0.0006), "total / requests measured"
    assert by_plugin["blacklist"]["per_request"] == pytest.approx(0.00009)
    assert by_plugin["jobs"]["per_request"] is None, "worker startup does not run inside a request"


def test_timings_per_request_is_none_when_no_request_was_measured(timings_module):
    rows, _total = timings_module._rows({"antibot": {"access": {"count": 5, "sum": 1.0}}})

    assert rows[0]["per_request"] is None


def _timings_html(timings_module):
    rows, request_total = timings_module._rows(TIMINGS_PAYLOAD)
    return (
        _env()
        .get_template("timings.html")
        .render(
            rows=rows,
            request_total=request_total,
            duration=timings_module.duration,
            reporting_count=1,
            reporting_names=["bw-1"],
            total_instances=1,
            partial=False,
            unreachable=False,
            collecting=True,
            slowest_plugins=[],
            script_nonce="n",
            style_nonce="n",
        )
    )


def test_timings_table_has_a_per_request_column_beside_the_share(timings_module):
    html = _timings_html(timings_module)
    head = html[html.index("<thead>") : html.index("</thead>")]

    assert [h for h in re.findall(r'data-sort="(\w+)"', head)] == ["plugin", "phase", "calls", "mean", "max", "total", "per_request", "share"]
    antibot = re.search(r'<tr data-plugin="antibot".*?</tr>', html, re.S).group(0)
    assert 'data-per-request="0.0006"' in antibot
    assert 'data-col="per_request"' in antibot and "600 µs" in antibot.split('data-col="per_request"', 1)[1].split("</td>", 1)[0]
    jobs = re.search(r'<tr data-plugin="jobs".*?</tr>', html, re.S).group(0)
    assert 'data-per-request=""' in jobs, "no per-request figure for a phase outside requests"


def test_timings_share_bar_is_on_an_absolute_scale_and_named_for_assistive_technology(timings_module):
    html = _timings_html(timings_module)
    antibot = re.search(r'<tr data-plugin="antibot".*?</tr>', html, re.S).group(0)
    bar = re.search(r'<div class="bar"\s+role="progressbar"([^>]*)>\s*<i style="width: ([\d.]+)%', antibot)

    assert bar, "the share bar is a progressbar"
    assert 'aria-valuenow="5.0"' in bar.group(1) and 'aria-valuemin="0"' in bar.group(1) and 'aria-valuemax="100"' in bar.group(1)
    assert float(bar.group(2)) == pytest.approx(5.0), "5 % of the request is a bar 5 % wide, not scaled to the biggest row"
    blacklist = re.search(r'<tr data-plugin="blacklist".*?</tr>', html, re.S).group(0)
    assert float(re.search(r'<i style="width: ([\d.]+)%', blacklist).group(1)) >= 1.5, "a small share stays visible"


def test_timings_filter_panel_has_the_runs_filter_and_the_per_request_column_can_be_hidden(timings_module):
    html = _timings_html(timings_module)
    runs = re.search(r'<select[^>]*id="timings-runs".*?</select>', html, re.S).group(0)

    assert re.findall(r'<option value="([^"]*)"', runs) == ["", "request", "other"]
    assert 'data-col="per_request"' in html[html.index('id="timings-columns"') : html.index("timings-export")]


TIMINGS_RUN = DOM_SHIMS + (
    "const fire = (el, name) => { const e = document.createEvent('Event'); e.initEvent(name, true, true); el.dispatchEvent(e); };"
    "const shown = () => [...document.querySelectorAll('#timings-body tr[data-plugin]')].filter((r) => !r.hidden).map((r) => r.dataset.plugin);"
)


def _timings_dom(timings_module, tmp_path, call):
    html = _timings_html(timings_module)
    start = html.index('<div class="bw-timings-toolbar"')
    fragment = '<span id="timings-count"></span>' + html[start : html.index("</table>", start) + 8]
    source = (PAGES / "timings.js").read_text()
    spec = {"chunks": [["(function () {", "})();"]], "html": fragment, "pre": TIMINGS_RUN, "call": call}
    return (run_chunks(tmp_path, "timings.js", spec) if APP == ROOT / "src/ui/app" else _run_chunks_at(tmp_path, "timings.js", spec)), source


@needs_dom
def test_timings_runs_filter_splits_request_phases_from_startup_ones(timings_module, tmp_path):
    out, _ = _timings_dom(
        timings_module,
        tmp_path,
        "const runs = document.getElementById('timings-runs');"
        "const out = { all: shown() };"
        "runs.value = 'request'; fire(runs, 'input'); out.request = shown();"
        "runs.value = 'other'; fire(runs, 'input'); out.other = shown();"
        "return out;",
    )

    assert out["error"] is None, out["error"]
    assert sorted(out["result"]["all"]) == ["antibot", "blacklist", "jobs"]
    assert sorted(out["result"]["request"]) == ["antibot", "blacklist"]
    assert out["result"]["other"] == ["jobs"]


@needs_dom
def test_timings_sort_by_per_request_puts_the_phases_outside_requests_last(timings_module, tmp_path):
    out, _ = _timings_dom(
        timings_module,
        tmp_path,
        "const th = document.querySelector('th[data-sort=per_request]'); fire(th, 'click');"
        "return [...document.querySelectorAll('#timings-body tr[data-plugin]')].map((r) => r.dataset.plugin);",
    )

    assert out["error"] is None, out["error"]
    assert out["result"] == ["antibot", "blacklist", "jobs"]


def test_timings_csv_has_the_per_request_column():
    source = (PAGES / "timings.js").read_text()

    assert '"per_request_s"' in source and "d.perRequest" in source


# ---------------------------------------------------------------- T3: threat map ---------------------------------------------------------


def _threatmap_function(name):
    source = (PAGES / "threatmap.js").read_text()
    match = re.search(rf"  function {name}\(.*?\n  \}}\n", source, re.S)
    assert match, f"{name} not found in threatmap.js"
    return source, match.group(0)


def test_threatmap_country_layer_leaves_the_tab_order_but_keeps_its_hover():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed")
    source, function = _threatmap_function("keepOutOfTabOrder")
    script = function + r"""
const els = [{ attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } }, null, { attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } }];
const layers = els.map((el) => ({ getElement: () => el }));
keepOutOfTabOrder({ eachLayer: (fn) => layers.forEach(fn) });
console.log(JSON.stringify([els[0].attrs, els[2].attrs]));
"""
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)

    assert out.returncode == 0, out.stderr
    for attrs in json.loads(out.stdout):
        assert attrs == {"tabindex": "-1", "aria-hidden": "true", "focusable": "false"}
    assert "keepOutOfTabOrder(geoLayer)" in source, "applied to the country layer once it is on the map"
    assert "bindTooltip" in source, "the hover tooltip is still there"


# ---------------------------------------------------------------- reports offenders country cell -------------------------------------------


@needs_dom
@pytest.mark.parametrize(
    ("code", "country", "chip"),
    [("fr", "FR", "FR"), ("unknown", "unknown", "—"), ("ZZ", "unknown", "—")],
)
def test_offenders_country_cell_is_the_shared_cell_so_the_preference_reaches_it(tmp_path, code, country, chip):
    spec = {
        "chunks": [["  function countryCell(code) {", "\n  }\n"]],
        "scripts": [str(COMPONENTS / "country-flag.js")],
        "pre": 'const flagBase = "/static/img/flags";',
        "call": "const el = countryCell(" + json.dumps(code) + ")[0]; const c = el.matches('[data-country]') ? el : el.querySelector('[data-country]');"
        " const flag = c ? c.querySelector('img.bw-cc-flag') : null; const chip = c ? c.querySelector('.bw-cc-code') : null;"
        " return { country: c ? c.getAttribute('data-country') : null, flag: flag ? flag.getAttribute('src') : null, chip: chip ? chip.textContent : null };",
    }

    out = run_chunks(tmp_path, "reports-offenders.js", spec) if APP == ROOT / "src/ui/app" else _run_chunks_at(tmp_path, "reports-offenders.js", spec)

    assert out["error"] is None, out["error"]
    result = out["result"]
    assert result["country"] == country
    assert result["chip"] == chip, "both marks are rendered; the Countries preference hides one of them"
    assert result["flag"] == ("/static/img/flags/" + ("fr" if code == "fr" else "zz") + ".svg")
