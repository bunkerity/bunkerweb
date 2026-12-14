"""Wave 29 lane DB-02, the JS half: select keyboard (S8), charts animate once and panels rise on reveal (S5), 12 px text floor (S9).

``select.js`` is loaded whole over a ``domino`` document. ``main.js`` is a bootstrap for the sidebar and a dozen widgets that needs
the vendored Menu and Helpers, so only the block between the ``bw-shell-tokens:begin`` and ``:end`` markers is cut out and run, the way
``_ui_js_port34_driver`` cuts a page script. Skipped when node or a ``domino`` package is absent (``BW_TEST_DOMINO``); a skip is not a pass.
"""

import json
import os
from pathlib import Path
from shutil import which
from subprocess import run

import pytest

ROOT = Path(__file__).resolve().parents[3]
STATIC_JS = ROOT / "src/ui/app/static/js"
JQUERY = ROOT / "src/ui/app/static/libs/jquery/jquery.min.js"
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or ROOT / "node_modules/domino")

needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

DRIVER = r"""
const fs = require("fs");
const [dominoPath, jqueryPath, specJson] = process.argv.slice(1);
const spec = JSON.parse(specJson);
const win = require(dominoPath).createWindow("<!doctype html><html><body></body></html>");
const doc = win.document;
doc.body.innerHTML = spec.html || "";
const mod = { exports: {} };
new Function("module", "exports", "window", "document", fs.readFileSync(jqueryPath, "utf8"))(mod, mod.exports, win, doc);
const $ = mod.exports.fn ? mod.exports : mod.exports(win);
const timers = [];
const focused = [];
win.matchMedia = () => ({ matches: !!spec.reduced });
if (spec.CSSStyleSheet) win.CSSStyleSheet = new Function(`return ${spec.CSSStyleSheet}`)();
const keyboard = (target, key, extra) => {
  const e = new win.Event("keydown", { bubbles: true, cancelable: true });
  Object.assign(e, { key }, extra || {});
  target.dispatchEvent(e);
  return e;
};
for (const el of doc.querySelectorAll("button, input, a")) Object.defineProperty(el, "focus", { value: function () { focused.push(this.getAttribute("data-value") || this.id); }, configurable: true });
let source = fs.readFileSync(spec.file, "utf8");
if (spec.cut) {
  const a = source.indexOf(spec.cut[0]), b = source.indexOf(spec.cut[1]);
  if (a < 0 || b < a) throw new Error("markers not found: " + spec.cut.join(" .. "));
  source = source.slice(a, b);
}
(async () => {
  let error = null, result = null;
  try {
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    result = await new AsyncFunction("window", "document", "$", "setTimeout", "clearTimeout", "focused", "keyboard", "timers",
      `${spec.pre || ""}\n${source}\n${spec.call || ""}`)(win, doc, $, (fn, ms) => timers.push({ fn, ms }), () => {}, focused, keyboard, timers);
  } catch (e) { error = String((e && e.stack) || e); }
  process.stdout.write(JSON.stringify({ error, result }));
})();
"""


def run_js(spec):
    done = run(["node", "-e", DRIVER, str(DOMINO), str(JQUERY), json.dumps(spec)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["error"] is None, out["error"]
    return out["result"]


# --------------------------------------------------------------------------------------
# S8: select.js keyboard

SELECT = """
<div class="dropdown bw-select" data-bw-select>
  <button type="button" id="pick-trigger" data-bs-toggle="dropdown"><span data-select-trigger-label>Beta</span></button>
  <ul class="dropdown-menu bw-select-list" role="listbox">
    <li><input class="bw-select-search" id="pick-search"></li>
    <li><button type="button" class="dropdown-item" role="option" data-select-option data-value="alpha" data-label="Alpha">Alpha</button></li>
    <li><button type="button" class="dropdown-item" role="option" data-select-option data-value="beta" data-label="Beta">Beta</button></li>
    <li><button type="button" class="dropdown-item" role="option" data-select-option data-value="bravo" data-label="Bravo" disabled>Bravo</button></li>
    <li><button type="button" class="dropdown-item" role="option" data-select-option data-value="charlie" data-label="Charlie">Charlie</button></li>
    <li class="d-none"><button type="button" class="dropdown-item" role="option" data-select-option data-value="cobalt" data-label="Cobalt">Cobalt</button></li>
    <li><button type="button" class="dropdown-item" role="option" data-select-option data-value="delta" data-label="Delta">Delta</button></li>
  </ul>
  <input type="hidden" id="pick" data-select-value value="beta">
</div>
"""


def select_keys(*steps):
    """Dispatch each (selector, key, extra event fields) in turn and return the order elements were focused."""
    calls = ";".join(f"keyboard(document.querySelector({json.dumps(sel)}), {json.dumps(key)}, {json.dumps(extra)})" for sel, key, extra in steps)
    return run_js({"file": str(STATIC_JS / "components/select.js"), "html": SELECT, "call": f"{calls}; return focused.slice();"})


def opt(value):
    return f'[data-value="{value}"]'


@needs_dom
def test_home_and_end_jump_to_the_first_and_last_enabled_visible_option():
    assert select_keys((opt("charlie"), "Home", {}), (opt("charlie"), "End", {})) == ["alpha", "delta"]


@needs_dom
def test_a_letter_jumps_to_the_next_option_starting_with_it_skipping_disabled_and_filtered_ones():
    # From Alpha: "b" -> Beta (Bravo is disabled); from Beta: "c" -> Charlie (Cobalt is filtered out); from Delta: "a" wraps to Alpha.
    got = select_keys((opt("alpha"), "b", {}), (opt("beta"), "c", {}), (opt("delta"), "a", {}))
    assert got == ["beta", "charlie", "alpha"]


@needs_dom
def test_a_letter_typed_in_the_search_box_stays_in_the_search_box():
    assert select_keys(("#pick-search", "c", {}), ("#pick-search", "End", {})) == []


@needs_dom
def test_a_modified_letter_is_not_type_ahead():
    assert select_keys((opt("alpha"), "b", {"ctrlKey": True}), (opt("alpha"), "b", {"altKey": True})) == []


@needs_dom
def test_arrow_up_from_the_first_option_returns_to_the_search_box_and_only_from_there():
    assert select_keys((opt("alpha"), "ArrowUp", {}), (opt("beta"), "ArrowUp", {})) == ["pick-search"]


# --------------------------------------------------------------------------------------
# S5 + S9: the shell-tokens block of main.js

MAIN = {"file": str(STATIC_JS / "main.js"), "cut": ["/* bw-shell-tokens:begin */", "/* bw-shell-tokens:end */"]}

APEX = """
class FakeApex {
  constructor(el, opts) { this.el = el; this.opts = opts; this.w = { config: { chart: { animations: { enabled: true } } } }; }
  render() {}
  updateOptions(o) { this.updated = o; }
}
"""


def host_js(id_js, visible=True):
    """JS that appends a host div whose id is the JS expression `id_js`."""
    return (
        f"const host = document.createElement('div'); host.id = {id_js}; document.body.appendChild(host);"
        f"host.getClientRects = () => ({'[1]' if visible else '[]'}); Object.defineProperty(host, 'clientWidth', {{ value: {300 if visible else 0} }});"
    )


def chart_enabled(*ids, reduced=False, visible=True):
    """Build a chart for each host id; return the animations.enabled each one was constructed with."""
    body = (
        "window.ApexCharts = FakeApex; const out = [];"
        f"for (const id of {json.dumps(list(ids))}) {{"
        f"  {host_js('id', visible)}"
        "  const opts = { chart: { type: 'line', animations: { enabled: true, speed: 520 } } };"
        "  new window.ApexCharts(host, opts); out.push(opts.chart.animations.enabled); host.remove();"
        "}"
        "return out;"
    )
    return run_js({**MAIN, "pre": APEX, "reduced": reduced, "call": body})


@needs_dom
def test_a_chart_animates_on_its_first_draw_and_stays_still_when_its_host_is_drawn_again():
    assert chart_enabled("trend", "trend", "other", "trend") == [True, False, True, False]


@needs_dom
def test_no_chart_animates_under_reduced_motion():
    assert chart_enabled("trend", "other", reduced=True) == [False, False]


@needs_dom
def test_a_chart_drawn_in_a_hidden_panel_does_not_spend_its_entrance_while_hidden():
    assert chart_enabled("hidden-chart", visible=False) == [False]


@needs_dom
def test_a_chart_that_has_played_is_frozen_after_the_entrance():
    spec = {
        **MAIN,
        "pre": APEX,
        "call": (
            f"window.ApexCharts = FakeApex; {host_js(chr(34) + 'x' + chr(34))}"
            "const c = new window.ApexCharts(host, { chart: { animations: { enabled: true } } });"
            "const before = c.w.config.chart.animations.enabled; timers.forEach(t => t.fn());"
            "return [before, c.w.config.chart.animations.enabled];"
        ),
    }
    assert run_js(spec) == [True, False]


@needs_dom
def test_the_chart_statics_and_identity_survive_the_wrapper():
    spec = {
        **MAIN,
        "pre": APEX + "FakeApex.exec = () => 'ok';",
        "call": "window.ApexCharts = FakeApex; return [typeof window.ApexCharts.exec, window.ApexCharts.exec(), new window.ApexCharts(document.body, {}) instanceof FakeApex];",
    }
    assert run_js(spec) == ["function", "ok", True]


PANEL = "const el = document.createElement('div'); document.body.appendChild(el); Object.defineProperty(el, 'isConnected', { value: true });"


@needs_dom
def test_a_revealed_panel_gets_the_enter_class_once_and_loses_it_again():
    spec = {
        **MAIN,
        "call": f"{PANEL} window.bwPanelEnter(el); const during = el.classList.contains('bw-panel-enter'); window.bwPanelEnter(el);"
        "const queued = timers.length; timers.forEach(t => t.fn()); return [during, el.classList.contains('bw-panel-enter'), queued > 0];",
    }
    assert run_js(spec) == [True, False, True]


@needs_dom
def test_a_revealed_panel_stays_still_under_reduced_motion():
    spec = {**MAIN, "reduced": True, "call": f"{PANEL} window.bwPanelEnter(el); return el.classList.contains('bw-panel-enter');"}
    assert run_js(spec) is False


SHEETS = r"""
const rule = (selectorText, fs, prio) => ({ type: 1, selectorText, style: { getPropertyValue: p => (p === 'font-size' ? fs : ''), getPropertyPriority: () => prio || '' } });
const group = (head, rules) => ({ type: 4, cssText: head + ' { }', cssRules: rules });
const sheet = rules => ({ cssRules: rules });
"""
FAKE_SHEET = "class { constructor() { this.text = ''; } replaceSync(t) { this.text = t; } }"


def floor(sheets_js, attr="12"):
    spec = {
        **MAIN,
        "CSSStyleSheet": FAKE_SHEET,
        "pre": SHEETS,
        "call": (
            f"document.documentElement.setAttribute('data-min-text', {json.dumps(attr)}); document.adoptedStyleSheets = [];"
            f"Object.defineProperty(document, 'styleSheets', {{ value: [{sheets_js}], configurable: true }});"
            "window.bwRaiseMinText(); window.bwRaiseMinText();"
            "return document.adoptedStyleSheets.map(s => s.text).join('');"
        ),
    }
    return run_js(spec)


@needs_dom
def test_font_sizes_under_12px_are_raised_and_larger_or_relative_ones_are_left_alone():
    css = floor(
        "sheet([rule('.tiny', '11px'), rule('.rem', '0.6875rem'), rule('.pt', '8pt'), rule('.ok', '12px'), rule('.big', '0.875rem'),"
        " rule('.em', '0.8em'), rule('.kw', 'small'), rule('.imp', '10px', 'important')])"
    )
    assert ".tiny{font-size:12px}" in css
    assert ".rem{font-size:12px}" in css
    assert ".pt{font-size:12px}" in css
    assert ".imp{font-size:12px!important}" in css
    for left in (".ok", ".big", ".em", ".kw"):
        assert left + "{" not in css


@needs_dom
def test_a_small_size_inside_a_media_query_keeps_its_wrapper_and_a_second_run_adds_nothing():
    css = floor("sheet([group('@media (max-width: 600px)', [rule('.m', '10px')])])")
    assert css == "@media (max-width: 600px){.m{font-size:12px}}"


@needs_dom
def test_a_sheet_the_page_may_not_read_is_skipped():
    css = floor("{ get cssRules() { throw new Error('SecurityError'); } }, sheet([rule('.a', '9px')])")
    assert css == ".a{font-size:12px}"


@needs_dom
def test_the_floor_is_off_when_the_page_does_not_ask_for_it():
    assert floor("sheet([rule('.a', '9px')])", attr="design") == ""
