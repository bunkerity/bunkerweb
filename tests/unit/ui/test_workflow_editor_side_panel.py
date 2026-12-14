"""The workflow editor's list view keeps its rule editor in a side panel when the page is wide enough.

Design row WF2: the rule list is the default view, and the rule builder lives in a sticky panel next to the cards instead of
expanding under them. Below a width threshold the cards expand inline as before. The real ``workflow_editor.js`` runs over a
``domino`` document here, so the panel switch, the selection, the keyboard path and the resize hand-over are exercised, not
read off the source.

Skipped when node or a ``domino`` package is absent: point ``BW_TEST_DOMINO`` at one.
"""

import json
import os
import re
from pathlib import Path
from shutil import which
from subprocess import run

import pytest

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src" / "ui" / "app"
EDITOR = UI / "static" / "js" / "pages" / "workflow_editor.js"
EDITOR_CSS = (UI / "static" / "css" / "pages" / "workflow_editor.css").read_text(encoding="utf-8")
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or ROOT / "node_modules/domino")

needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

DEFINITION = {
    "schema_version": 1,
    "rules": [
        {
            "id": "r1",
            "name": "First rule",
            "enabled": True,
            "condition": {"op": "all", "nodes": [{"op": "uri", "match": "prefix", "value": "/login"}]},
            "threshold": None,
            "action": {"type": "block"},
        },
        {
            "id": "r2",
            "name": "Second rule",
            "enabled": True,
            "condition": {"op": "all", "nodes": [{"op": "method", "values": ["POST"]}]},
            "threshold": None,
            "action": {"type": "block"},
        },
    ],
}

PAGE = """<!doctype html><html lang="en"><body>
<input id="wf-readonly" value="no"><input id="wf-groups" value="{}"><input id="wf-definition" value='__DEF__'>
<input id="wf-csrf" value="x"><input id="wf-validate-url" value="/v"><input id="wf-save-url" value="/s"><input id="wf-id" value="w1">
<input id="wf-name" value="W"><input id="wf-test-url" value="/workflows/w1/test">
<div id="wf-live"></div><div id="wf-validation"></div>
<div class="wf-toolbar" id="wf-toolbar">
  <span id="wf-view-aux"></span>
  <button type="button" id="wf-filter-toggle"></button><div id="wf-filters" hidden></div>
  <button type="button" data-wf-view="canvas"></button><button type="button" data-wf-view="list" class="is-on"></button>
  <button type="button" id="wf-simplify"></button><button type="button" id="wf-height" data-wf-list-only></button>
  <button type="button" id="wf-expand-all" data-wf-list-only><i class="bx"></i><span></span></button>
  <button type="button" id="wf-add-rule"></button><button type="button" id="wf-save"></button>
</div>
<div class="wf-canvas" id="wf-rules"></div><div id="wf-empty" class="d-none"><button type="button" id="wf-empty-add"></button></div>
<div id="wf-cap"></div>
</body></html>"""

DRIVER = r"""
const fs = require("fs");
const [editorPath, dominoPath, specJson] = process.argv.slice(2);
const spec = JSON.parse(specJson);
const domino = require(dominoPath);
const win = domino.createWindow(spec.html);
const doc = win.document;
// domino has no dataset: read it off the data-* attributes, the way a browser does.
if (!("dataset" in win.HTMLElement.prototype)) {
  Object.defineProperty(win.HTMLElement.prototype, "dataset", {
    get() {
      const el = this;
      const attr = (k) => "data-" + String(k).replace(/[A-Z]/g, (m) => "-" + m.toLowerCase());
      return new Proxy({}, {
        get: (_, k) => (typeof k === "string" && el.hasAttribute(attr(k)) ? el.getAttribute(attr(k)) : undefined),
        set: (_, k, v) => { el.setAttribute(attr(k), v); return true; },
        has: (_, k) => el.hasAttribute(attr(k)),
      });
    },
  });
}
// domino does not track focus: record the last element that asked for it, and drop it once it leaves the page.
let focused = null;
// HTMLElement.prototype.focus is non-writable in domino, so shadow it on each element class the page uses.
for (const tag of ["button", "input", "select", "a", "textarea"]) {
  const proto = Object.getPrototypeOf(doc.createElement(tag));
  if (proto !== win.HTMLElement.prototype) Object.defineProperty(proto, "focus", { value: function () { focused = this; }, configurable: true, writable: true });
}
Object.defineProperty(doc, "activeElement", { get: () => (focused && doc.documentElement.contains(focused) ? focused : doc.body), configurable: true });
const ladder = doc.getElementById("wf-rules");
let width = spec.width;
Object.defineProperty(ladder, "clientWidth", { get: () => width });
Object.defineProperty(ladder, "offsetWidth", { get: () => width });
win.innerWidth = width;
for (const name of ["setTimeout", "clearTimeout", "setInterval", "clearInterval"]) win[name] = win[name] || globalThis[name];
win.matchMedia = () => ({ matches: spec.reducedMotion === true, addEventListener() {}, addListener() {} });
const store = {};
win.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } };
win.fetch = () => Promise.resolve({ json: () => Promise.resolve({ status: "success", valid: true, summaries: [], warnings: [] }) });
win.crypto = { randomUUID: () => "00000000-0000-4000-8000-" + String(++win.__id).padStart(12, "0") };
win.__id = 0;
const cssEscape = (s) => String(s).replace(/[^\w-]/g, (c) => "\\" + c);
const tFn = (key, fallback, options) => {
  const settings = typeof fallback === "string" ? Object.assign({ defaultValue: fallback }, options || {}) : fallback || {};
  return String(settings.defaultValue !== undefined ? settings.defaultValue : key).replace(/{{\s*([\w.]+)\s*}}/g, (p, n) => (settings[n] === undefined ? p : String(settings[n])));
};
const errors = [];
win.onerror = (m) => { errors.push(String(m)); };
const source = fs.readFileSync(editorPath, "utf8");
new Function("window", "document", "CSS", "fetch", "t", "localStorage", "navigator", source)(win, doc, { escape: cssEscape }, win.fetch, tFn, win.localStorage, { userAgent: "node" });

const q = (sel) => doc.querySelector(sel);
const qa = (sel) => Array.from(doc.querySelectorAll(sel));
function snapshot(label) {
  const active = doc.activeElement;
  const side = q(".wf-lside");
  return {
    label,
    panel: ladder.classList.contains("is-lpanel"),
    selected: qa(".bw-flow-rule.is-lp-sel").map((el) => el.getAttribute("data-wf-rule")),
    sideEditor: side ? side.querySelectorAll(".wf-drawer [data-wf-node]").length : 0,
    sideRule: side && side.querySelector(".wf-drawer") ? side.querySelector(".wf-drawer").getAttribute("data-wf-rule") : null,
    sideEmpty: !!(side && side.querySelector(".wf-lside-empty")),
    inlineBodies: qa(".wf-lp-list .bw-flow-body, .bw-flow > .bw-flow-item .bw-flow-body").length,
    openCards: qa(".bw-flow-rule.is-open").map((el) => el.getAttribute("data-wf-rule")),
    pressed: qa("[data-wf-toggleopen]").map((el) => el.getAttribute("aria-expanded")),
    expandAllHidden: q("#wf-expand-all").hidden,
    heightHidden: q("#wf-height").hidden,
    rules: qa("[data-wf-item]").length,
    active: active ? { tag: active.tagName, id: active.id || null, wfName: active.getAttribute && active.getAttribute("data-wf-name"), inSide: !!(active.closest && active.closest(".wf-lside")) } : null,
    live: q("#wf-live").textContent,
  };
}
// domino ignores the init dictionary of MouseEvent/KeyboardEvent, so build plain bubbling events by hand.
function fire(el, type, extra) {
  const event = doc.createEvent("Event");
  event.initEvent(type, true, true);
  Object.assign(event, extra || {});
  el.dispatchEvent(event);
}
function click(el) {
  fire(el, "click");
}
function key(el, k) {
  fire(el, "keydown", { key: k });
}
(async () => {
  doc.dispatchEvent(new win.Event("DOMContentLoaded"));
  const out = [snapshot("boot")];
  for (const step of spec.steps) {
    if (step.op === "click") {
      const el = q(step.sel);
      if (!el) throw new Error("no element for " + step.sel);
      click(el);
    } else if (step.op === "key") {
      const el = q(step.sel);
      if (!el) throw new Error("no element for " + step.sel);
      el.focus && el.focus();
      key(el, step.key);
    } else if (step.op === "width") {
      width = step.value;
      win.innerWidth = width;
      win.dispatchEvent(new win.Event("resize"));
      await new Promise((resolve) => setTimeout(resolve, 150));
    } else if (step.op === "type") {
      const el = q(step.sel);
      el.value = step.value;
      fire(el, "input");
    } else if (step.op === "focus") {
      q(step.sel).focus();
    } else if (step.op === "confirm") {
      win.confirm = () => step.value;
    } else if (step.op === "wait") {
      await new Promise((resolve) => setTimeout(resolve, step.ms));
    }
    out.push(snapshot(step.label || step.op + " " + (step.sel || step.value || "")));
  }
  if (errors.length) throw new Error("page errors: " + errors.join(" | "));
  process.stdout.write(JSON.stringify(out));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""


def _run(tmp_path, html, width, steps):
    driver = tmp_path / "driver.js"
    driver.write_text(DRIVER, encoding="utf-8")
    spec = {"html": html, "width": width, "steps": steps}
    done = run([which("node") or "node", str(driver), str(EDITOR), str(DOMINO), json.dumps(spec)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _drive(tmp_path, width, steps, readonly=False):
    html = PAGE.replace("__DEF__", json.dumps(DEFINITION).replace("'", "&#39;"))
    if readonly:
        html = html.replace('id="wf-readonly" value="no"', 'id="wf-readonly" value="yes"')
    return _run(tmp_path, html, width, steps)


WIDE = 1500
NARROW = 700


@needs_dom
def test_a_wide_list_shows_a_side_panel_with_no_rule_open_inline(tmp_path):
    boot = _drive(tmp_path, WIDE, [])[0]
    assert boot["panel"] is True
    assert boot["rules"] == 2
    assert boot["sideEmpty"] is True and boot["sideEditor"] == 0
    assert boot["inlineBodies"] == 0


@needs_dom
def test_a_narrow_list_keeps_the_inline_expansion(tmp_path):
    steps = [{"op": "click", "sel": '[data-wf-toggleopen="r1"]'}]
    boot, opened = _drive(tmp_path, NARROW, steps)
    assert boot["panel"] is False and boot["sideEmpty"] is False
    assert opened["panel"] is False
    assert opened["openCards"] == ["r1"] and opened["inlineBodies"] == 1


@needs_dom
def test_a_card_opens_its_rule_in_the_panel_and_a_second_click_closes_it(tmp_path):
    steps = [
        {"op": "click", "sel": '[data-wf-toggleopen="r1"]'},
        {"op": "click", "sel": '[data-wf-toggleopen="r2"]'},
        {"op": "click", "sel": '[data-wf-toggleopen="r2"]'},
    ]
    _, first, second, closed = _drive(tmp_path, WIDE, steps)
    assert first["selected"] == ["r1"] and first["sideRule"] == "r1" and first["sideEditor"] > 0
    assert first["inlineBodies"] == 0 and first["openCards"] == []
    assert first["pressed"] == ["true", "false"]
    assert second["selected"] == ["r2"] and second["sideRule"] == "r2"
    assert closed["selected"] == [] and closed["sideEmpty"] is True
    assert closed["active"]["id"] is None and closed["active"]["tag"] == "BUTTON"


@needs_dom
def test_clicking_the_card_head_selects_the_rule(tmp_path):
    steps = [{"op": "click", "sel": '[data-wf-item="r2"] .bw-flow-head-sum'}]
    _, picked = _drive(tmp_path, WIDE, steps)
    assert picked["selected"] == ["r2"] and picked["sideRule"] == "r2"


@needs_dom
def test_the_panel_hides_the_controls_that_only_make_sense_inline(tmp_path):
    boot = _drive(tmp_path, WIDE, [])[0]
    assert boot["expandAllHidden"] is True and boot["heightHidden"] is True
    narrow = _drive(tmp_path, NARROW, [])[0]
    assert narrow["expandAllHidden"] is False and narrow["heightHidden"] is False


@needs_dom
def test_escape_in_the_panel_closes_it_and_hands_focus_back_to_the_card(tmp_path):
    steps = [
        {"op": "click", "sel": '[data-wf-toggleopen="r1"]'},
        {"op": "key", "sel": ".wf-lside .wf-drawer select, .wf-lside .wf-drawer input, .wf-lside .wf-drawer button", "key": "Escape"},
    ]
    _, opened, closed = _drive(tmp_path, WIDE, steps)
    assert opened["active"]["inSide"] is True
    assert closed["selected"] == [] and closed["sideEmpty"] is True
    assert closed["active"]["tag"] == "BUTTON"


@needs_dom
def test_adding_a_rule_by_keyboard_selects_it_and_lands_on_its_name(tmp_path):
    steps = [
        {"op": "focus", "sel": "#wf-add-rule"},
        {"op": "key", "sel": "#wf-add-rule", "key": "Enter"},
        {"op": "click", "sel": "#wf-add-rule"},
    ]
    *_, added = _drive(tmp_path, WIDE, steps)
    assert added["rules"] == 3
    assert added["selected"] and added["sideRule"] == added["selected"][0]
    assert added["active"]["wfName"] == added["selected"][0]
    assert "Rule added" in added["live"]


@needs_dom
def test_enter_in_the_name_field_moves_focus_into_the_panel(tmp_path):
    steps = [
        {"op": "click", "sel": '[data-wf-toggleopen="r1"]'},
        {"op": "key", "sel": '[data-wf-name="r1"]', "key": "Enter"},
    ]
    _, _, entered = _drive(tmp_path, WIDE, steps)
    assert entered["active"]["inSide"] is True


@needs_dom
def test_crossing_the_width_threshold_carries_the_open_rule_across(tmp_path):
    steps = [
        {"op": "click", "sel": '[data-wf-toggleopen="r2"]'},
        {"op": "width", "value": NARROW},
        {"op": "width", "value": WIDE},
    ]
    _, panel, inline, back = _drive(tmp_path, WIDE, steps)
    assert panel["selected"] == ["r2"]
    assert inline["panel"] is False and inline["openCards"] == ["r2"] and inline["inlineBodies"] == 1
    assert back["panel"] is True and back["selected"] == ["r2"] and back["sideRule"] == "r2" and back["openCards"] == []


@needs_dom
def test_deleting_the_open_rule_empties_the_panel(tmp_path):
    steps = [
        {"op": "click", "sel": '[data-wf-toggleopen="r1"]'},
        {"op": "confirm", "value": True},
        {"op": "click", "sel": '[data-wf-act="delete"][data-wf-rule-id="r1"]'},
    ]
    *_, after = _drive(tmp_path, WIDE, steps)
    assert after["rules"] == 1 and after["selected"] == [] and after["sideEmpty"] is True


@needs_dom
def test_the_canvas_view_never_uses_the_list_panel(tmp_path):
    steps = [{"op": "click", "sel": '[data-wf-view="canvas"]'}, {"op": "click", "sel": '[data-wf-view="list"]'}]
    _, canvas, listed = _drive(tmp_path, WIDE, steps)
    assert canvas["panel"] is False and canvas["sideEmpty"] is False
    assert listed["panel"] is True


@needs_dom
def test_a_read_only_page_still_shows_the_rule_in_the_panel(tmp_path):
    _, opened = _drive(tmp_path, WIDE, [{"op": "click", "sel": '[data-wf-toggleopen="r1"]'}], readonly=True)
    assert opened["selected"] == ["r1"] and opened["sideRule"] == "r1"


def test_panel_css_is_logical_only_and_honours_reduced_motion_and_contrast():
    block = EDITOR_CSS[EDITOR_CSS.index("/* ---------- list view side panel") :]
    assert block.strip()
    physical = re.findall(
        r"(?<![-\w])(?:left|right|margin-left|margin-right|padding-left|padding-right|border-left|border-right|text-align:\s*(?:left|right))\s*:", block
    )
    assert physical == [], physical
    assert "is-lpanel" in block and "position: sticky" in block
    assert "--wf-lp-top" in block
    assert "prefers-reduced-motion" in block
    assert "forced-colors" in block
