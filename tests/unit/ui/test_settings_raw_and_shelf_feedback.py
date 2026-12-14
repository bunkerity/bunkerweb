"""Two silent failures on the settings pages.

* The raw editor (`js/pages/settings-raw.js`, service and global settings) dropped every line that was not
  `KEY=value` of a known setting, then reported "no values were changed". The save is now refused before it
  is posted, naming the lines.
* The compose shelf's "Changed" filter (`js/components/compose-shelf.js`) read a server-rendered flag only, so a
  plugin toggled on the page was never listed. It now compares each control with the value it was rendered with.

Both scripts run in Node against the smallest DOM they touch: there is no jsdom in this toolchain.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "static" / "js"
RAW_JS = JS / "pages" / "settings-raw.js"
SHELF_JS = JS / "components" / "compose-shelf.js"


def _node(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed to execute the UI regression")
    result = subprocess.run([node, "-e", "const assert = require('node:assert/strict');\n" + script], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def _block(name):
    source = RAW_JS.read_text(encoding="utf-8")
    begin, end = f"// BEGIN {name}\n", f"  // END {name}\n"
    assert begin in source and end in source, f"settings-raw.js has no `{name}` block"
    return source.split(begin, 1)[1].split(end, 1)[0]


# ------------------------------------------------------------------------------------ raw editor

_RAW_HARNESS = """
const known = new Set(["USE_GZIP", "SERVER_NAME", "IS_DRAFT", "CUSTOM_SSL_CERT_DATA"]);
const predicates = {isKnownSettingKey: (key) => known.has(key), isMultilineKey: (key) => key === "CUSTOM_SSL_CERT_DATA"};
const check = (text) => findRawLineProblems(text, parseRawSettings(text, predicates));
"""


def _raw(body):
    _node(_block("raw-parse") + _block("raw-line-check") + _RAW_HARNESS + body)


def test_a_clean_config_has_no_problem_and_comments_and_blanks_stay_accepted():
    _raw("""
assert.deepEqual(check(""), []);
assert.deepEqual(check("SERVER_NAME=a.example.com\\nUSE_GZIP=no\\nIS_DRAFT=no"), []);
assert.deepEqual(check("# a comment\\n\\n   \\nUSE_GZIP=no\\n  # indented comment\\n#USE_X=yes"), []);
""")


def test_a_line_that_is_not_key_value_is_named_by_its_number():
    _raw("""
assert.deepEqual(check("SERVER_NAME=a.example.com\\nTHIS IS NOT VALID\\nUSE_GZIP=no"), [{line: 2, reason: "not_pair", key: ""}]);
assert.deepEqual(check("=value"), [{line: 1, reason: "not_pair", key: ""}], "an empty key is not a pair");
""")


def test_an_unknown_setting_is_named_with_its_key():
    _raw("""
assert.deepEqual(check("USE_GZIP=no\\nUSE_GZIPP=yes\\n NOT_A_SETTING = 1"), [
  {line: 2, reason: "unknown_setting", key: "USE_GZIPP"},
  {line: 3, reason: "unknown_setting", key: "NOT_A_SETTING"},
]);
""")


def test_both_kinds_are_reported_together_in_order_with_crlf_line_numbers():
    _raw("""
const found = check("USE_GZIP=no\\r\\nTHIS IS NOT VALID\\r\\nUSE_GZIP=maybe\\r\\nFOO=1\\r\\n");
assert.deepEqual(found.map(({line, reason}) => [line, reason]), [[2, "not_pair"], [4, "unknown_setting"]]);
""")


def test_the_lines_of_a_multiline_value_are_never_reported():
    _raw("""
const pem = "CUSTOM_SSL_CERT_DATA=-----BEGIN CERTIFICATE-----\\nMIIB+TCCAZ+gAwIBAgIUa/b=\\nnot a pair at all\\n-----END CERTIFICATE-----\\nUSE_GZIP=no";
assert.deepEqual(check(pem), []);
// ...but a single-line setting absorbs nothing: a stray line under it is a problem.
assert.deepEqual(check("USE_GZIP=no\\nstray"), [{line: 2, reason: "not_pair", key: ""}]);
""")


def test_the_save_handler_refuses_before_it_builds_or_posts_the_form():
    source = RAW_JS.read_text(encoding="utf-8")
    handler = source.split('$(".save-settings").on("click"', 1)[1].split('$(".toggle-draft")', 1)[0]
    assert "findRawLineProblems(" in handler
    check, build, submit = (handler.index(marker) for marker in ("findRawLineProblems(", "const form = buildRawForm()", "form.appendTo"))
    assert check < build < submit, "the lines must be checked before the form is built and posted"
    refusal = handler[check:build]
    assert "alert(" in refusal and "return;" in refusal, "a refused save has to say why and stop"
    for key in ("raw.invalid_lines.title", "raw.invalid_lines.not_pair", "raw.invalid_lines.unknown_setting", "raw.invalid_lines.more"):
        assert f'"{key}"' in refusal, key


# --------------------------------------------------------------------------------------- shelf

_SHELF_HARNESS = """
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync(__SHELF_JS__, 'utf8');
const on = (target, type, fn) => { (target.listeners[type] ||= []).push(fn); };
const fire = (target, type, event) => (target.listeners[type] || []).forEach((fn) => fn(event));

// One shelf row: a `[data-shelf-row]` with its postable inputs, as rendered (the *default* fields).
const makeRow = ({changed = "false", on: isOn = "true", inputs}) => {
  const row = {dataset: {shelfChanged: changed, shelfOn: isOn, shelfType: "core"}, style: {}, listeners: {},
    hasAttribute: () => false,
    querySelectorAll(selector) { return selector === "[data-shelf-post]" ? inputs : []; },
    closest(selector) { return selector === "[data-shelf-row]" ? row : null; }};
  inputs.forEach((input) => { input.closest = (selector) => (selector === "[data-shelf-row]" ? row : null); });
  return row;
};
const makeSwitch = (rendered) => ({type: "checkbox", tagName: "INPUT", checked: rendered, defaultChecked: rendered,
  classList: {contains: (name) => name === "shelf-switch"}});
const makeHidden = (value) => ({type: "hidden", tagName: "INPUT", value, defaultValue: value, classList: {contains: () => false}});
const makeButton = (name) => ({dataset: {shelfFilter: name}, listeners: {}, classList: {toggle() {}},
  addEventListener(type, fn) { on(this, type, fn); }});

const build = (rows) => {
  const buttons = ["on", "all", "changed"].map(makeButton);
  const shelf = {listeners: {}, addEventListener(type, fn) { on(this, type, fn); },
    querySelectorAll(selector) {
      if (selector === "[data-shelf-row]") return rows;
      if (selector === "[data-shelf-filter]") return buttons;
      return [];
    }};
  const document = {getElementById: (id) => (id === "compose-shelf" ? shelf : null)};
  vm.runInNewContext(source, {document, location: {hash: ""}, window: {}});
  const click = (name) => fire(buttons.find((button) => button.dataset.shelfFilter === name), "click", {});
  const toggle = (input) => { input.checked = !input.checked; fire(shelf, "change", {target: input}); };
  return {click, toggle, visible: (row) => row.style.display === ""};
};
"""


def _shelf(body):
    _node(_SHELF_HARNESS.replace("__SHELF_JS__", json.dumps(str(SHELF_JS))) + body)


def test_a_plugin_toggled_on_the_page_is_listed_under_changed_and_leaves_when_toggled_back():
    _shelf("""
const box = makeSwitch(false);
const toggled = makeRow({inputs: [box, makeHidden("no")]});
const untouched = makeRow({inputs: [makeSwitch(true), makeHidden("no")]});
const { click, toggle, visible } = build([toggled, untouched]);

click("changed");
assert.equal(visible(toggled), false, "nothing was edited yet");
assert.equal(visible(untouched), false);

toggle(box);
assert.equal(toggled.dataset.shelfChanged, "true");
assert.equal(visible(toggled), true, "a just-toggled row is listed at once, without clicking the filter again");
assert.equal(visible(untouched), false);

toggle(box);
assert.equal(toggled.dataset.shelfChanged, "false");
assert.equal(visible(toggled), false, "toggled back: it leaves the list");
""")


def test_a_row_the_server_already_marks_changed_stays_listed_after_a_toggle_back():
    _shelf("""
const box = makeSwitch(true);
const overridden = makeRow({changed: "true", inputs: [box]});
const { click, toggle, visible } = build([overridden]);

click("changed");
assert.equal(visible(overridden), true);
toggle(box);
toggle(box);
assert.equal(overridden.dataset.shelfChanged, "true");
assert.equal(visible(overridden), true);
""")


def test_a_multi_key_sibling_or_a_picker_edit_counts_as_changed():
    _shelf("""
const sibling = makeHidden("yes");
const picker = {type: "select-one", tagName: "SELECT", classList: {contains: () => false},
  options: [{selected: true, defaultSelected: true}, {selected: false, defaultSelected: false}]};
const multi = makeRow({inputs: [makeSwitch(true), sibling]});
const pick = makeRow({inputs: [picker]});
const { click, visible } = build([multi, pick]);

sibling.value = "no";
click("changed");
assert.equal(visible(multi), true, "the filter re-reads every row, so an edit the browser restored is found too");

picker.options[0].selected = false;
picker.options[1].selected = true;
click("all");
click("changed");
assert.equal(visible(pick), true);
""")
