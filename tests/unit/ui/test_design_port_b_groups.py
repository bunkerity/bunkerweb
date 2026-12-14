"""Groups page, design port DB-08 (row G1): the editor is a Kinds and values editor.

The design keeps the detail in a modal (no expanding rows) and edits a group as one card per kind: a kind picker, a values
field that takes comma- or newline-separated input (Enter or the plus button) and a chip per value, with an "Add kind"
button in the section head. The API keeps one flat ``entries`` list (``kind``, ``value``, ``comment``, ``order``), so the
page script groups the entries into cards on the way in and flattens the cards on the way out; a per-entry comment (the API
has it, the design's mock-up does not) rides on its chip and survives an edit.

The DOM tests render the real ``groups.html`` and run the real ``groups.js`` over a ``domino`` document (skipped without
node and a domino package, see ``_ui_js_port34_driver.py``).
"""

import json
import re
import sys
from pathlib import Path
from subprocess import run

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import DOMINO, needs_dom  # noqa: E402
from test_groups_kind_i18n import RESOURCE_KINDS, _render  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / "src/ui/app"
TEMPLATE = (APP / "templates/groups.html").read_text(encoding="utf-8")
SCRIPT = APP / "static/js/pages/groups.js"
STYLE = (APP / "static/css/pages/groups.css").read_text(encoding="utf-8")

GROUP = {
    "id": "g1",
    "name": "office",
    "description": "Trusted networks",
    "method": "ui",
    "usage_count": 0,
    "entries": [
        {"kind": "ip", "value": "203.0.113.5", "comment": "HQ"},
        {"kind": "country", "value": "FR", "comment": ""},
        {"kind": "ip", "value": "198.51.100.0/24", "comment": ""},
    ],
}

DRIVER = r"""
const fs = require("fs");
const [dominoPath, scriptPath, htmlPath, scenarioPath] = process.argv.slice(2);
const domino = require(dominoPath);
const win = domino.createWindow(fs.readFileSync(htmlPath, "utf8"));
const document = win.document;
// domino has no `dataset`: a Proxy over the data-* attributes is enough for the page script.
const kebab = (key) => key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
Object.defineProperty(win.Element.prototype, "dataset", {
  get() {
    const el = this;
    return new Proxy({}, {
      get: (_, key) => (typeof key === "string" && el.hasAttribute(`data-${kebab(key)}`) ? el.getAttribute(`data-${kebab(key)}`) : undefined),
      set: (_, key, value) => { el.setAttribute(`data-${kebab(key)}`, String(value)); return true; },
    });
  },
});
// domino's element.querySelectorAll and children return array-likes (a different prototype per query kind) without
// forEach: a non-enumerable Object.prototype.forEach that only acts on array-likes covers every one of them.
if (!Object.prototype.forEach) {
  Object.defineProperty(Object.prototype, "forEach", {
    configurable: true,
    value(callback, thisArg) { if (typeof this.length === "number") Array.prototype.forEach.call(this, callback, thisArg); },
  });
}
const adopt = (el, node) => (typeof node === "string" ? el.ownerDocument.createTextNode(node) : node);
if (!win.Element.prototype.append) {
  win.Element.prototype.append = function (...nodes) { nodes.forEach((node) => this.appendChild(adopt(this, node))); };
}
if (!win.Element.prototype.replaceChildren) {
  win.Element.prototype.replaceChildren = function (...nodes) {
    while (this.firstChild) this.removeChild(this.firstChild);
    nodes.forEach((node) => this.appendChild(adopt(this, node)));
  };
}
// domino's template fragment has no firstElementChild.
const fragmentProto = Object.getPrototypeOf(document.createElement("template").content);
if (!("firstElementChild" in fragmentProto)) {
  Object.defineProperty(fragmentProto, "firstElementChild", {
    get() { return Array.from(this.childNodes).find((node) => node.nodeType === 1) || null; },
  });
}
// domino does not track focus: remember the last element focus() was called on.
let focused = null;
// (HTMLElement.prototype.focus is not writable, so every concrete element class gets its own.)
for (const name of ["HTMLSelectElement", "HTMLInputElement", "HTMLButtonElement", "HTMLTextAreaElement", "HTMLAnchorElement"]) {
  Object.defineProperty(win[name].prototype, "focus", { configurable: true, value() { focused = this; } });
}
Object.defineProperty(document, "activeElement", { get: () => focused });
const shown = [];
const bootstrap = { Modal: { getOrCreateInstance: (el) => ({ show: () => shown.push(el.id), hide: () => {} }) } };
const localStorage = { getItem: () => null, setItem: () => {} };
const names = ["window", "document", "bootstrap", "localStorage", "HTMLElement", "navigator", "setTimeout"];
new Function(...names, fs.readFileSync(scriptPath, "utf8"))(
  win, document, bootstrap, localStorage, win.HTMLElement, { clipboard: null }, setTimeout,
);
document.dispatchEvent(new win.Event("DOMContentLoaded"));
const fire = (el, type, extra = {}) => {
  const event = Object.assign(new win.Event(type, { bubbles: true, cancelable: true }), extra);
  el.dispatchEvent(event);
  return event;
};
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const scenario = fs.readFileSync(scenarioPath, "utf8");
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
(async () => {
  let error = null;
  let result = null;
  try {
    result = await new AsyncFunction("win", "document", "fire", "$", "$$", "shown", scenario)(win, document, fire, $, $$, shown);
  } catch (e) {
    error = String((e && e.stack) || e);
  }
  process.stdout.write(JSON.stringify({ error, result }));
})();
"""


def _run(tmp_path, scenario, groups=(GROUP,), compat=None):
    page = _render(list(groups))
    if compat is not None:  # the route's kind -> plugin map and plugin labels, which `_render` does not pass
        page = page.replace('hidden readonly>{"kinds": {}, "labels": {}}</textarea>', f"hidden readonly>{json.dumps(compat)}</textarea>")
        assert json.dumps(compat) in page
    html = tmp_path / "page.html"
    html.write_text(f"<!doctype html><html><body>{page}</body></html>", encoding="utf-8")
    driver = tmp_path / "driver.cjs"
    driver.write_text(DRIVER, encoding="utf-8")
    body = tmp_path / "scenario.js"
    body.write_text(scenario, encoding="utf-8")
    done = run(["node", str(driver), str(DOMINO), str(SCRIPT), str(html), str(body)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["error"] is None, out["error"]
    return out["result"]


# Shared scenario helpers, prepended to each scenario.
HELPERS = r"""
const open = (id) => { fire($(`[data-group-id="${id}"] .resource-group-edit`), "click"); };
const cards = () => $$("[data-kind-card]");
const kindOf = (card) => $(".resource-entry-kind", card).value;
const chips = (card) => $$(".resource-value-chip", card).map((chip) => chip.dataset.value);
const type = (card, text) => {
  const input = $(".resource-kind-input", card);
  input.value = text;
  fire(input, "keydown", { key: "Enter" });
  return input;
};
const submit = () => {
  const form = $("#resource-group-form");
  const event = fire(form, "submit");
  return { prevented: event.defaultPrevented, entries: JSON.parse($("#resource-group-entries").value) };
};
"""


# ----------------------------------------------------------------------------------------------------- template


def test_the_editor_has_an_add_kind_button_and_a_card_template_and_no_entry_table():
    html = _render([GROUP])

    assert 'id="resource-group-add-kind"' in html
    assert 'id="resource-group-kind-cards"' in html
    assert 'id="resource-group-kind-template"' in html
    assert "resource-entry-editor" not in html
    assert 'id="resource-group-bulk-kind"' not in html
    assert "Kinds &amp; values" in html and "Add kind" in html


def test_the_card_kind_picker_shows_translated_labels_and_keeps_the_raw_kind_as_value():
    html = _render([])
    template = html.split('id="resource-group-kind-template"', 1)[1].split("</template>", 1)[0]

    for kind in RESOURCE_KINDS:
        assert re.search(rf'<option value="{kind}"[^>]*>[^<]*</option>', template)
    assert '<option value="ip" data-icon="bx-network-chart">IP</option>' in template
    assert '<option value="user_agent" data-icon="bx-bot">User agent</option>' in template


def test_the_card_file_input_is_hidden_and_not_a_focus_target():
    template = _render([]).split('id="resource-group-kind-template"', 1)[1].split("</template>", 1)[0]
    match = re.search(r"<input[^>]*type=\"file\"[^>]*>", template)
    assert match
    attributes = match.group(0)

    assert " hidden" in attributes and "visually-hidden" not in attributes
    assert 'accept=".txt,.csv,text/plain,text/csv"' in attributes


def test_the_card_controls_are_named_for_assistive_technology():
    template = _render([]).split('id="resource-group-kind-template"', 1)[1].split("</template>", 1)[0]

    assert "Remove this kind" in template
    assert "Add value" in template
    assert template.count("<label") == 2  # Kind and Values; the script points each at its control


# ------------------------------------------------------------------------------------------------------- styles


def test_the_card_rules_use_logical_properties_only():
    block = STYLE.split("/* Group editor: kind cards", 1)[1].split("/* ---- end of the kind cards ---- */", 1)[0]

    assert re.search(r"\.resource-kind-card\s*\{", block)
    for physical in (r"\bleft\s*:", r"\bright\s*:", r"margin-left", r"margin-right", r"padding-left", r"padding-right", r"text-align\s*:\s*(left|right)"):
        assert not re.search(physical, block), physical


def test_the_chip_flash_respects_reduced_motion():
    block = STYLE.split("/* Group editor: kind cards", 1)[1].split("/* ---- end of the kind cards ---- */", 1)[0]

    assert "@keyframes" in block
    assert re.search(r"@media \(prefers-reduced-motion: no-preference\)\s*\{[^}]*\.resource-value-chip\.is-flash", block, re.DOTALL)


def test_the_upstream_server_grid_rules_are_untouched():
    assert (
        ".upstream-server-grid {\n  display: grid;\n  grid-template-columns:\n    minmax(0, 2.4fr) minmax(0, 0.8fr) minmax(0, 0.8fr)\n    minmax(0, 1fr) minmax(0, 1.1fr) 2.5rem;"
        in STYLE
    )


# ---------------------------------------------------------------------------------------------------------- DOM


@needs_dom
def test_editing_a_group_builds_one_card_per_kind_with_a_chip_per_value(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
return {
  kinds: cards().map(kindOf),
  values: cards().map(chips),
  alias: $("#resource-group-alias").value,
  readOnly: $("#resource-group-alias").readOnly,
  title: $("#resource-group-editor-title") ? $("#resource-group-editor-title").textContent : null,
  shown: shown,
  commentOnChip: $(".resource-value-chip", cards()[0]).title,
  emptyHidden: $("#resource-group-entry-empty").hidden,
};
""",
    )

    assert out["kinds"] == ["ip", "country"]
    assert out["values"] == [["203.0.113.5", "198.51.100.0/24"], ["FR"]]
    assert out["alias"] == "office" and out["readOnly"] is True
    assert "resource-group-editor" in out["shown"]
    assert out["commentOnChip"] == "HQ"
    assert out["emptyHidden"] is True


@needs_dom
def test_saving_an_untouched_group_posts_the_same_entries_with_comments_and_a_sequential_order(tmp_path):
    out = _run(tmp_path, HELPERS + "open('g1'); return submit();")

    assert out["prevented"] is False
    assert out["entries"] == [
        {"kind": "ip", "value": "203.0.113.5", "comment": "HQ", "order": 1},
        {"kind": "ip", "value": "198.51.100.0/24", "comment": "", "order": 2},
        {"kind": "country", "value": "FR", "comment": "", "order": 3},
    ]


@needs_dom
def test_values_are_added_split_on_comma_newline_and_semicolon_and_deduplicated(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
const card = cards()[0];
const input = type(card, "192.0.2.1, 192.0.2.2;\\n203.0.113.5\\t192.0.2.1");
return { values: chips(card), input: input.value, error: $(".resource-kind-error", card).hidden };
""",
    )

    assert out["values"] == ["203.0.113.5", "198.51.100.0/24", "192.0.2.1", "192.0.2.2"]
    assert out["input"] == "" and out["error"] is True


@needs_dom
def test_an_invalid_value_is_named_left_in_the_box_and_never_becomes_a_chip(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
const card = cards()[0];
const input = type(card, "192.0.2.9, not-an-ip, 300.1.1.1");
const error = $(".resource-kind-error", card);
return { values: chips(card), input: input.value, hidden: error.hidden, text: error.textContent };
""",
    )

    assert out["values"] == ["203.0.113.5", "198.51.100.0/24", "192.0.2.9"]
    assert out["input"] == "not-an-ip\n300.1.1.1"
    assert out["hidden"] is False and "not-an-ip, 300.1.1.1" in out["text"]


@needs_dom
def test_removing_a_chip_and_a_kind_card_changes_what_is_posted(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
fire($(".resource-value-remove", cards()[0]), "click");
fire($("[data-remove-kind]", cards()[1]), "click");
return { values: cards().map(chips), posted: submit().entries };
""",
    )

    assert out["values"] == [["198.51.100.0/24"]]
    assert out["posted"] == [{"kind": "ip", "value": "198.51.100.0/24", "comment": "", "order": 1}]


@needs_dom
def test_add_kind_opens_a_card_on_the_first_unused_kind_and_a_new_group_starts_with_one_card(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
fire($("#resource-group-add-kind"), "click");
const afterAdd = cards().map(kindOf);
const focused = document.activeElement === $(".resource-entry-kind", cards()[2]);
fire($("#resource-group-new"), "click");
return { afterAdd, focused, fresh: cards().map(kindOf), alias: $("#resource-group-alias").value, readOnly: $("#resource-group-alias").readOnly };
""",
    )

    assert out["afterAdd"] == ["ip", "country", "asn"]
    assert out["focused"] is True
    assert out["fresh"] == ["ip"] and out["alias"] == "" and out["readOnly"] is False


@needs_dom
def test_changing_the_kind_of_a_card_changes_the_icon_and_the_validation(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
fire($("#resource-group-new"), "click");
const card = cards()[0];
const select = $(".resource-entry-kind", card);
select.value = "country";
fire(select, "change");
const icon = $(".resource-kind-icon", card).className;
type(card, "FR, France");
return { icon, values: chips(card), error: $(".resource-kind-error", card).textContent };
""",
    )

    assert "bx-flag" in out["icon"]
    assert out["values"] == ["FR"]
    assert "France" in out["error"]


@needs_dom
def test_a_pending_value_in_the_box_is_not_lost_on_save_and_an_invalid_one_blocks_it(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
fire($("#resource-group-new"), "click");
const card = cards()[0];
$(".resource-kind-input", card).value = "192.0.2.7";
const kept = submit();
$(".resource-kind-input", card).value = "nope";
const blocked = submit();
return { kept, blocked: { prevented: blocked.prevented }, error: $(".resource-kind-error", card).hidden };
""",
    )

    assert out["kept"]["entries"] == [{"kind": "ip", "value": "192.0.2.7", "comment": "", "order": 1}]
    assert out["blocked"]["prevented"] is True and out["error"] is False


@needs_dom
def test_a_group_with_no_value_cannot_be_saved(tmp_path):
    out = _run(
        tmp_path,
        HELPERS
        + "fire($('#resource-group-new'), 'click'); const r = submit(); return { prevented: r.prevented, error: $('#resource-group-kinds-error').hidden };",
    )

    assert out == {"prevented": True, "error": False}


@needs_dom
def test_a_refused_save_rebuilds_the_cards_from_the_posted_entries(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
const posted = [{ kind: "asn", value: "AS64500", comment: "peer" }, { kind: "uri", value: "/admin", comment: "" }, { kind: "asn", value: "AS64501", comment: "" }];
fire($("#resource-group-form"), "bw:form-retry", { detail: { fields: { group_id: "", entries: JSON.stringify(posted) } } });
return { kinds: cards().map(kindOf), values: cards().map(chips), comment: $(".resource-value-chip", cards()[0]).title, readOnly: $("#resource-group-alias").readOnly };
""",
    )

    assert out["kinds"] == ["asn", "uri"]
    assert out["values"] == [["AS64500", "AS64501"], ["/admin"]]
    assert out["comment"] == "peer" and out["readOnly"] is False


@needs_dom
def test_the_same_kind_in_two_cards_is_merged_without_duplicates_on_save(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
fire($("#resource-group-add-kind"), "click");
fire($("#resource-group-add-kind"), "click");
const third = cards()[3];
const select = $(".resource-entry-kind", third);
select.value = "ip";
fire(select, "change");
type(third, "203.0.113.5, 192.0.2.50");
return submit().entries.map((entry) => `${entry.kind}:${entry.value}`);
""",
    )

    assert out == ["ip:203.0.113.5", "ip:198.51.100.0/24", "ip:192.0.2.50", "country:FR"]


@needs_dom
def test_each_card_label_points_at_its_own_control_and_ids_never_repeat(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
fire($("#resource-group-add-kind"), "click");
const ids = $$("[data-kind-card] [id]").map((el) => el.id);
return {
  pairs: cards().map((card) => [
    $(".resource-kind-head label", card).getAttribute("for") === $(".resource-entry-kind", card).id,
    $(".resource-kind-values label", card).getAttribute("for") === $(".resource-kind-input", card).id,
  ]),
  unique: new Set(ids).size === ids.length,
  uses: $(".resource-kind-uses", cards()[0]).textContent,
};
""",
    )

    assert out["pairs"] == [[True, True]] * 3
    assert out["unique"] is True
    assert out["uses"] == ""  # no plugin map in the fixture page: nothing to claim


@needs_dom
def test_a_card_names_the_plugins_that_take_its_kind_and_follows_the_picker(tmp_path):
    out = _run(
        tmp_path,
        HELPERS + """
open("g1");
const first = $(".resource-kind-uses", cards()[0]).textContent;
const select = $(".resource-entry-kind", cards()[0]);
select.value = "country";
fire(select, "change");
return { first, after: $(".resource-kind-uses", cards()[0]).textContent };
""",
        compat={"kinds": {"ip": ["whitelist", "blacklist"], "country": ["country"]}, "labels": {"whitelist": "Whitelist", "blacklist": "Blacklist"}},
    )

    assert out["first"] == "Used by Whitelist, Blacklist"
    assert out["after"] == "Used by country"


def test_the_domino_package_is_found_or_the_dom_tests_skip():
    # A silent skip is not a pass: say so loudly in the run summary when the package is missing.
    assert DOMINO.is_dir() or pytest.skip("BW_TEST_DOMINO is not set: the DOM tests of this file did not run")
