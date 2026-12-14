"""Template editor, design port part A (wave 29): header block, problems banner, settings sidebar and quick add,
steps tools (undo, find, Not in any step), autosave draft and the Easy-mode preview of the Review tab.

Markup contracts are read from the template and rendered once; behaviour is the real code of ``template_edit.js``, cut out
and run over a ``domino`` document with the page's own collaborators stubbed (``_ui_js_port34_driver.py``; skipped without node
and domino, ``BW_TEST_DOMINO``: a skip is not a pass).

``BW_TE_UI_ROOT`` points the tests at another copy of ``templates/``, ``static/js/pages`` and ``static/css/pages`` (the RED
proof runs them against the files as they were before the lane).
"""

import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402
from conftest import babel_globals  # noqa: E402
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader  # noqa: E402
from test_templates_gallery import _base_context  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
UI = Path(os.environ.get("BW_TE_UI_ROOT") or REPO / "src" / "ui" / "app")
TEMPLATE = UI / "templates" / "template_edit.html"
SCRIPT = UI / "static" / "js" / "pages" / "template_edit.js"
SHEET = UI / "static" / "css" / "pages" / "template-editor.css"

# The block of template_edit.js these tests run: from its first line to the end of the header helper.
BLOCK = ["// Smooth scrolling unless the person asked", "target.focus({ preventScroll: true });\n};\n"]


def _render_dashboard_page(template, **context):
    """The page over a stub dashboard shell, read from ``UI`` (so the RED proof renders the old copy)."""
    env = Environment(
        loader=ChoiceLoader([DictLoader({"dashboard.html": "{% block content %}{% endblock %}"}), FileSystemLoader(UI / "templates")]), autoescape=True
    )
    env.globals.update(
        babel_globals(),
        plugin_text=lambda plugin_id, key, fallback="": fallback,
        setting_text=lambda setting_id, field, fallback="": fallback,
        csrf_token=lambda: "test-token",
        url_for=lambda endpoint, **_kwargs: f"/{endpoint}",
    )
    return env.get_template(template).render(**context)


def _context(**overrides):
    context = _base_context(
        editor_mode="edit",
        view_mode="easy",
        template_id="my-tpl",
        template_data={"id": "my-tpl", "name": "My template", "settings": {"USE_ANTIBOT": "captcha"}, "configs": [], "steps": []},
        template_meta_serialized={"method": "ui"},
        clone_meta=None,
        can_edit_template=True,
        edit_restrictions=[],
        multisite_config_types=[],
        multisite_settings_catalog=[],
        routes={"list": "/templates", "update": "/templates/my-tpl/update", "create": "/templates/create"},
        mode="easy",
        csrf_token_value="tok",
    )
    context.update(overrides)
    return context


@pytest.fixture(scope="module")
def html():
    return _render_dashboard_page("template_edit.html", **_context())


def _pane(html, key):
    return html.split(f'id="tpe-pane-{key}"', 1)[1].split("</section>", 1)[0]


# ---------------------------------------------------------------------------------------------
# TE-1 answered: the header block
# ---------------------------------------------------------------------------------------------
def test_id_and_name_sit_in_a_header_block_above_the_tabs(html):
    head, tabs = html.index('id="template-header-fieldset"'), html.index('class="tpe-tabs"')
    assert head < html.index('id="template-id"') < html.index('id="template-name"') < tabs


def test_the_tabs_are_settings_configs_steps_review_and_there_is_no_general_tab(html):
    keys = re.findall(r'data-tpe-tab="([a-z]+)"', html)
    assert keys == ["settings", "configs", "steps", "review"]
    assert "tpe-pane-general" not in html
    # The first tab is the one on screen: nothing hides it.
    assert "hidden" not in html.split('id="tpe-pane-settings"', 1)[1].split(">", 1)[0]


def test_no_description_field_is_drawn_because_the_table_has_no_column_for_it(html):
    header = html.split('id="template-header-fieldset"', 1)[1].split("</fieldset>", 1)[0]
    assert "description" not in header.lower()
    assert 'name="template_name"' in header and 'name="template_id"' in header


def test_the_header_is_disabled_with_the_rest_when_the_template_cannot_be_edited():
    page = _render_dashboard_page("template_edit.html", **_context(can_edit_template=False))
    assert re.search(r'id="template-header-fieldset"[^>]*\bdisabled\b', page)
    assert 'id="tpe-autosave"' not in page, "a read-only template keeps no draft"


def test_the_review_edit_button_for_the_header_does_not_point_at_a_tab(html):
    assert "data-tpe-goto-header" in html
    assert 'data-tpe-goto="general"' not in html


def test_the_page_styles_come_from_a_page_stylesheet_not_an_inline_block():
    source = TEMPLATE.read_text(encoding="utf-8")
    assert "css/pages/template-editor.css" in source
    assert "<style" not in source.split("{% block content %}", 1)[0]


# ---------------------------------------------------------------------------------------------
# Markup the page script reads
# ---------------------------------------------------------------------------------------------
def test_the_settings_tab_has_a_plugin_sidebar_and_a_quick_add_combobox(html):
    pane = _pane(html, "settings")
    assert 'id="settings-plugin-nav"' in pane and 'id="settings-list"' in pane
    box = re.search(r'<input[^>]*id="tpe-quick-in"[^>]*>', pane).group(0)
    assert 'role="combobox"' in box and 'aria-controls="tpe-quick-list"' in box and 'aria-autocomplete="list"' in box
    assert re.search(r'<ul[^>]*id="tpe-quick-list"[^>]*role="listbox"', pane)
    assert 'id="tpe-remove-defaults"' in pane and 'id="tpe-reset-all"' in pane


def test_the_steps_tab_has_find_undo_and_the_not_in_any_step_block(html):
    pane = _pane(html, "steps")
    for needle in ('id="steps-find"', 'id="steps-undo"', 'id="steps-unassigned"', 'id="steps-unassigned-target"', 'id="steps-unassigned-assign"'):
        assert needle in pane, needle
    # the find count is announced
    assert re.search(r'id="steps-find-count"[^>]*aria-live="polite"', pane)


def test_review_has_a_summary_and_an_easy_mode_view_that_start_on_the_summary(html):
    pane = _pane(html, "review")
    tabs = re.findall(r'<button[^>]*data-tpe-rv="([a-z]+)"[^>]*>', pane)
    assert tabs == ["summary", "easy"]
    assert re.search(r'id="tpe-rv-tab-summary"[^>]*aria-selected="true"', pane)
    assert re.search(r'id="tpe-easy-preview"[^>]*\bhidden\b', pane)


def test_the_draft_modal_offers_restore_and_discard_and_the_confirm_modal_exists(html):
    for needle in ('id="template-draft-modal"', 'id="template-draft-restore"', 'id="template-draft-discard"', 'id="tpe-confirm-modal"', 'id="tpe-confirm-ok"'):
        assert needle in html, needle


# ---------------------------------------------------------------------------------------------
# Stylesheet: logical properties only, so the right-to-left locales mirror it
# ---------------------------------------------------------------------------------------------
def test_the_stylesheet_uses_logical_properties_only_and_honours_reduced_motion_and_forced_colors():
    css = SHEET.read_text(encoding="utf-8")
    physical = re.findall(
        r"(?<![\w-])(margin-(?:left|right)|padding-(?:left|right)|border-(?:left|right)|(?:left|right)\s*:|text-align:\s*(?:left|right))", css
    )
    assert not physical, physical
    assert "prefers-reduced-motion" in css and "forced-colors" in css
    assert '[dir="rtl"] .tpe-ez-pn .bx-chevron-left' in css, "the preview's chevrons flip where the reading order is reversed"
    # a state is never carried by colour alone: the active tab of a list wears a border, not just a tint
    assert re.search(r'\.tpe-psb-item\[aria-current="true"\]\s*{[^}]*border-color', css)


# ---------------------------------------------------------------------------------------------
# Behaviour: the real block of template_edit.js over a domino document
# ---------------------------------------------------------------------------------------------
PRE = r"""
// domino lacks a few things every browser has: dataset, ParentNode.append and scrollIntoView.
const kebab = (name) => "data-" + String(name).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
const camel = (attr) => attr.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
if (!("dataset" in window.Element.prototype)) {
  Object.defineProperty(window.Element.prototype, "dataset", {
    get() {
      const el = this;
      return new Proxy({}, {
        get: (_, key) => (el.hasAttribute(kebab(key)) ? el.getAttribute(kebab(key)) : undefined),
        set: (_, key, value) => { el.setAttribute(kebab(key), String(value)); return true; },
        deleteProperty: (_, key) => { el.removeAttribute(kebab(key)); return true; },
        has: (_, key) => el.hasAttribute(kebab(key)),
        ownKeys: () => Array.from(el.attributes).filter((a) => a.name.startsWith("data-")).map((a) => camel(a.name)),
        getOwnPropertyDescriptor: (_, key) => (el.hasAttribute(kebab(key)) ? { enumerable: true, configurable: true, value: el.getAttribute(kebab(key)) } : undefined),
      });
    },
  });
}
if (!window.Element.prototype.append) {
  window.Element.prototype.append = function (...nodes) {
    nodes.forEach((node) => this.appendChild(typeof node === "string" ? document.createTextNode(node) : node));
  };
}
if (!("isConnected" in window.Element.prototype)) {
  Object.defineProperty(window.Element.prototype, "isConnected", { get() { return document.documentElement.contains(this); } });
}
const press = (el, key) => {
  const event = new window.Event("keydown", { bubbles: true, cancelable: true });
  event.key = key;
  el.dispatchEvent(event);
  return event;
};
let focusedId = null;
const trackFocus = (...els) => els.forEach((el) => Object.defineProperty(el, "focus", { configurable: true, value: () => { focusedId = el.id; } }));
window.HTMLElement.prototype.scrollIntoView = function () { this.scrolled = (this.scrolled || 0) + 1; };
const store = {};
window.localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};
const $id = (id) => document.getElementById(id);
const ctx = { editorMode: "edit", templateId: "my-tpl", canEdit: true, template: { settings: {}, configs: [] } };
const dom = {
  feedback: $id("template-form-feedback"), settingsList: $id("settings-list"), stepsList: $id("steps-list"),
  configsList: $id("configs-list"), templateIdInput: $id("template-id"), templateNameInput: $id("template-name"),
  autosave: $id("tpe-autosave"), pluginNav: $id("settings-plugin-nav"), settingsSplit: $id("tpe-settings-split"),
  quickInput: $id("tpe-quick-in"), quickList: $id("tpe-quick-list"),
  removeDefaultsBtn: $id("tpe-remove-defaults"), removeDefaultsCount: $id("tpe-remove-defaults-n"), resetAllBtn: $id("tpe-reset-all"),
  confirmModal: $id("tpe-confirm-modal"), confirmBody: $id("tpe-confirm-body"), confirmList: $id("tpe-confirm-list"), confirmOk: $id("tpe-confirm-ok"),
  stepsTools: $id("steps-tools"), stepsFind: $id("steps-find"), stepsFindCount: $id("steps-find-count"), stepsUndo: $id("steps-undo"),
  unassigned: $id("steps-unassigned"), unassignedList: $id("steps-unassigned-list"), unassignedCount: $id("steps-unassigned-count"),
  unassignedTarget: $id("steps-unassigned-target"), unassignedAssign: $id("steps-unassigned-assign"),
  easyPreview: $id("tpe-easy-preview"), reviewSummary: $id("tpe-rv-summary"),
  draftModal: null, draftKv: null, draftRestore: null, draftDiscard: null,
};
const ui = { plugin: "", reviewView: "summary", easyStep: 0, picked: new Set(), confirm: null };
const stepHistory = { stack: [], enabled: true };
const STEP_HISTORY_LIMIT = 30;
const state = { isSaving: false, viewMode: "easy", stepCounter: 0 };
const translate = (key, fallback, options = {}) =>
  String(fallback ?? key).replace(/{{(\w+)}}/g, (_, name) => options[name]);
const runTranslations = () => {};
const catalog = [
  { key: "USE_ANTIBOT", keyUpper: "USE_ANTIBOT", keyLower: "use_antibot", label: "Antibot", labelLower: "antibot", pluginId: "antibot", pluginName: "Antibot", pluginNameLower: "antibot", pluginOrder: 2, descriptionLower: "", description: "Challenge a client", tagTokens: [], defaultValue: "no", popularity: 5, typeLower: "select", type: "select" },
  { key: "ANTIBOT_URI", keyUpper: "ANTIBOT_URI", keyLower: "antibot_uri", label: "Challenge URI", labelLower: "challenge uri", pluginId: "antibot", pluginName: "Antibot", pluginNameLower: "antibot", pluginOrder: 2, descriptionLower: "", description: "", tagTokens: [], defaultValue: "/challenge", popularity: 4, typeLower: "text", type: "text" },
  { key: "SECURITY_MODE", keyUpper: "SECURITY_MODE", keyLower: "security_mode", label: "Security mode", labelLower: "security mode", pluginId: "general", pluginName: "General", pluginNameLower: "general", pluginOrder: 1, descriptionLower: "", description: "", tagTokens: [], defaultValue: "block", popularity: 9, typeLower: "select", type: "select" },
  { key: "AUTH_BASIC_PASSWORD", keyUpper: "AUTH_BASIC_PASSWORD", keyLower: "auth_basic_password", label: "Password", labelLower: "password", pluginId: "authbasic", pluginName: "Auth basic", pluginNameLower: "auth basic", pluginOrder: 3, descriptionLower: "", description: "", tagTokens: [], defaultValue: "changeme", popularity: 1, typeLower: "password", type: "password" },
];
const settingsCatalog = catalog;
const getCatalogEntry = (key) => catalog.find((entry) => entry.keyUpper === String(key).trim().toUpperCase());
const settingSelectorMatchesQuery = (entry, tokens) => {
  const hay = `${entry.keyLower} ${entry.labelLower} ${entry.pluginNameLower}`;
  return tokens.every((token) => hay.includes(token)) ? { matched: true, score: entry.popularity } : { matched: false, score: 0 };
};
const added = [];
const addSettingFromCatalog = (entry) => { added.push(entry.key); return true; };
const getUsedSettingKeySet = () => new Set(Array.from(dom.settingsList.querySelectorAll(".setting-key")).map((i) => i.value.trim().toUpperCase()));
const getSettingKeys = () => Array.from(dom.settingsList.querySelectorAll(".setting-key")).map((i) => i.value.trim()).filter(Boolean);
const settingAssignments = new Map();
const configAssignments = new Map();
const getStepSettings = (card) => Array.from(card.querySelectorAll(".step-settings-list .step-item")).map((i) => i.dataset.key);
const getStepConfigs = (card) => Array.from(card.querySelectorAll(".step-configs-list .step-item")).map((i) => i.dataset.ref);
const findStepCardById = (id) => dom.stepsList.querySelector(`.step-card[data-step-id="${id}"]`);
const normalizeConfigType = (v) => String(v || "").trim().toLowerCase();
const normalizeConfigName = (v) => String(v || "").trim();
const getConfigDescriptors = () => Array.from(dom.configsList.querySelectorAll(".config-row")).map((row) => {
  const type = row.querySelector(".config-type").value, name = row.querySelector(".config-name").value;
  return { ref: `${type}/${name}.conf`, display: `${type} / ${name}` };
});
const calls = [];
const selectEditorTab = (key) => calls.push(["tab", key]);
const refreshStepOptions = () => { refreshStepChoices(); };
const updateSummary = () => { refreshPluginNav(); refreshDefaultsCount(); };
const reindexSteps = () => { applyStepsFind(); refreshStepsToolbar(); };
const removeSettingRow = (row) => { calls.push(["remove", row.dataset.settingKey]); row.remove(); };
const removeSettingFromStep = (card, key) => { card.querySelector(`.step-item[data-key="${key}"]`)?.remove(); settingAssignments.delete(key); refreshStepOptions(); };
const assignSettingToStep = (card, key) => {
  const item = document.createElement("div"); item.className = "step-item"; item.dataset.key = key;
  card.querySelector(".step-settings-list").append(item); settingAssignments.set(key, card.dataset.stepId); return true;
};
const assignConfigToStep = (card, ref) => {
  const item = document.createElement("div"); item.className = "step-item"; item.dataset.ref = ref;
  card.querySelector(".step-configs-list").append(item); configAssignments.set(ref, card.dataset.stepId); return true;
};
const createStepCard = ({ title = "", subtitle = "", settings = [], configs = [] } = {}) => {
  state.stepCounter += 1;
  const card = document.createElement("article");
  card.className = "step-card"; card.dataset.stepId = `step-${state.stepCounter}`;
  card.innerHTML = '<input class="step-title"><input class="step-subtitle"><div class="step-settings-list"></div><div class="step-configs-list"></div>';
  card.querySelector(".step-title").value = title; card.querySelector(".step-subtitle").value = subtitle;
  dom.stepsList.append(card);
  settings.forEach((key) => assignSettingToStep(card, key));
  configs.forEach((ref) => assignConfigToStep(card, ref));
};
const getSettingControlValue = (control) => control.value;
const getSettingControlPrimary = (control) => control.primary;
const updateSettingControl = (control, { value }) => { control.value = value; };
const createSettingControl = ({ entry, value, settingId }) => {
  const root = document.createElement("div");
  const input = document.createElement("input");
  input.id = `${settingId}-value`; input.value = value; input.dataset.type = entry ? entry.type : "text";
  root.append(input);
  return { root, primary: input, value };
};
const confirmShown = [];
bootstrap.Modal = { getOrCreateInstance: () => ({ show: () => confirmShown.push("show"), hide: () => confirmShown.push("hide") }) };
const feedback = [];
const showFeedback = (type, message) => feedback.push([type, message]);
let loaded = null;
const loadTemplateIntoEditor = (template) => { loaded = template; };
const setRows = (rows) => {
  dom.settingsList.textContent = "";
  rows.forEach(({ key, value, invalid }) => {
    const row = document.createElement("article");
    row.className = "setting-row"; row.dataset.settingKey = key;
    row.innerHTML = `<input class="setting-key${invalid ? " is-invalid" : ""}"><div class="setting-step"><select class="setting-step-select"></select></div>`;
    row.querySelector(".setting-key").value = key;
    row.settingControl = { value, primary: null };
    dom.settingsList.append(row);
  });
};
"""

PAGE_HTML = """
<div id="template-form-feedback" class="alert d-none"></div>
<input id="template-id" value="my-tpl"><input id="template-name" value="My template">
<p id="tpe-autosave"></p>
<div id="tpe-settings-split"><nav id="settings-plugin-nav" hidden></nav><div id="settings-list"></div></div>
<input id="tpe-quick-in"><ul id="tpe-quick-list" hidden></ul>
<button id="tpe-remove-defaults"></button><span id="tpe-remove-defaults-n">0</span><button id="tpe-reset-all"></button>
<div id="tpe-confirm-modal"><p id="tpe-confirm-body"></p><ul id="tpe-confirm-list"></ul><button id="tpe-confirm-ok"></button></div>
<div id="steps-tools" hidden><input id="steps-find"><span id="steps-find-count"></span><button id="steps-undo" disabled></button></div>
<div id="steps-list"></div>
<section id="steps-unassigned" hidden><span id="steps-unassigned-count"></span><ul id="steps-unassigned-list"></ul>
<select id="steps-unassigned-target"></select><button id="steps-unassigned-assign" disabled></button></section>
<div id="configs-list"></div>
<div id="tpe-rv-summary"></div><div id="tpe-easy-preview" hidden></div>
<div data-tpe-pane="steps"><input id="in-steps"></div>
"""


def run(tmp_path, call, *, html=PAGE_HTML):
    spec = {"chunks": [BLOCK], "pre": PRE, "html": html, "call": call}
    out = run_chunks(tmp_path, str(SCRIPT), spec)
    assert out["error"] is None, out["error"]
    return out


# ---- TE-9: the problems banner -----------------------------------------------------------------
@needs_dom
def test_problems_banner_counts_the_problems_and_links_each_one_to_its_field(tmp_path):
    out = run(
        tmp_path,
        """
        const target = document.getElementById("in-steps");
        showProblems([{ message: "Each setting must have a key.", target }, { message: "ID is required.", target: null }]);
        const box = dom.feedback;
        return { cls: box.className, title: box.querySelector("strong").textContent,
                 links: Array.from(box.querySelectorAll("button.tpe-err-go")).map((b) => b.textContent),
                 items: box.querySelectorAll("li").length, role: box.getAttribute("role") };
        """,
    )["result"]
    assert "alert-danger" in out["cls"] and "d-none" not in out["cls"]
    assert out["title"] == "2 problems to fix before saving"
    assert out["links"] == ["Each setting must have a key."], "only a problem that points at a field is a link"
    assert out["items"] == 2


@needs_dom
def test_one_problem_is_said_in_the_singular_and_a_message_is_never_read_as_markup(tmp_path):
    out = run(
        tmp_path,
        """
        showProblems([{ message: '<img src=x onerror="1">', target: null }]);
        return { title: dom.feedback.querySelector("strong").textContent, imgs: dom.feedback.querySelectorAll("img").length,
                 text: dom.feedback.textContent };
        """,
    )
    assert out["result"]["title"] == "1 problem to fix before saving"
    assert out["result"]["imgs"] == 0 and out["injected"] == 0
    assert "onerror" in out["result"]["text"]


@needs_dom
def test_a_problem_link_opens_the_tab_of_its_field_and_puts_the_keyboard_on_it(tmp_path):
    out = run(
        tmp_path,
        """
        const target = document.getElementById("in-steps");
        trackFocus(target);
        showProblems([{ message: "Fix me", target }]);
        dom.feedback.querySelector("button").click();
        return { calls, focused: focusedId, scrolled: target.scrolled };
        """,
    )["result"]
    assert out["calls"] == [["tab", "steps"]]
    assert out["focused"] == "in-steps"
    assert out["scrolled"] == 1


@needs_dom
def test_a_problem_in_the_header_has_no_pane_so_no_tab_is_switched(tmp_path):
    out = run(
        tmp_path,
        """
        trackFocus(dom.templateIdInput);
        showProblems([{ message: "ID is required.", target: dom.templateIdInput }]);
        dom.feedback.querySelector("button").click();
        return { calls, focused: focusedId };
        """,
    )["result"]
    assert out["calls"] == [] and out["focused"] == "template-id"


# ---- TE-5: plugin sidebar --------------------------------------------------------------------
@needs_dom
def test_the_plugin_sidebar_counts_per_plugin_marks_invalid_ones_and_filters_the_rows(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "SECURITY_MODE", value: "block" }, { key: "USE_ANTIBOT", value: "no", invalid: true }, { key: "ANTIBOT_URI", value: "/c" }, { key: "MY_OWN", value: "1" }]);
        initPluginNav();
        refreshPluginNav();
        const items = () => Array.from(dom.pluginNav.querySelectorAll(".tpe-psb-item")).map((b) => ({
          id: b.dataset.tpePlugin, label: b.querySelector(".tpe-psb-label").textContent, n: b.querySelector(".tpe-psb-n").textContent,
          bad: Boolean(b.querySelector(".tpe-psb-err")), current: b.getAttribute("aria-current") }));
        const before = items();
        dom.pluginNav.querySelector('[data-tpe-plugin="antibot"]').click();
        const hidden = Array.from(dom.settingsList.querySelectorAll(".setting-row")).map((r) => [r.dataset.settingKey, r.hidden]);
        const after = items().map((i) => i.current);
        return { before, hidden, after, nav: dom.pluginNav.hidden, split: dom.settingsSplit.className };
        """,
        html=PAGE_HTML.replace('<nav id="settings-plugin-nav" hidden></nav>', '<nav id="settings-plugin-nav" hidden></nav><script></script>'),
    )["result"]
    labels = [(i["label"], i["n"], i["bad"]) for i in out["before"]]
    # All first, then the plugins in the catalogue's own order, the unknown key last under Other
    assert labels == [("All settings", "4", True), ("General", "1", False), ("Antibot", "2", True), ("Other", "1", False)]
    assert out["nav"] is False and "has-nav" in out["split"]
    assert dict(out["hidden"]) == {"SECURITY_MODE": True, "USE_ANTIBOT": False, "ANTIBOT_URI": False, "MY_OWN": True}
    assert out["after"] == ["false", "false", "true", "false"]


@needs_dom
def test_the_sidebar_is_not_drawn_for_one_plugin_and_a_filter_on_a_gone_plugin_resets(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "USE_ANTIBOT", value: "no" }, { key: "ANTIBOT_URI", value: "/c" }]);
        ui.plugin = "gone";
        refreshPluginNav();
        return { hidden: dom.pluginNav.hidden, plugin: ui.plugin, rowsHidden: Array.from(dom.settingsList.querySelectorAll(".setting-row")).map((r) => r.hidden) };
        """,
    )["result"]
    assert out == {"hidden": True, "plugin": "", "rowsHidden": [False, False]}


# ---- TE-5: quick add --------------------------------------------------------------------------
@needs_dom
def test_quick_add_lists_unused_matches_best_first_and_adds_the_chosen_one_on_enter(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "USE_ANTIBOT", value: "no" }]);
        initQuickAdd();
        dom.quickInput.value = "anti";
        dom.quickInput.dispatchEvent(new window.Event("input"));
        const listed = Array.from(dom.quickList.querySelectorAll("[role=option] .tpe-quick-key")).map((n) => n.textContent);
        const expanded = dom.quickInput.getAttribute("aria-expanded");
        press(dom.quickInput, "Enter");
        return { listed, expanded, added, value: dom.quickInput.value, open: !dom.quickList.hidden };
        """,
    )["result"]
    assert out["listed"] == ["ANTIBOT_URI"], "USE_ANTIBOT is already in the template"
    assert out["expanded"] == "true"
    assert out["added"] == ["ANTIBOT_URI"] and out["value"] == "" and out["open"] is False


@needs_dom
def test_quick_add_arrow_keys_move_the_active_option_and_escape_closes_the_list(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([]);
        initQuickAdd();
        dom.quickInput.value = "antibot";
        dom.quickInput.dispatchEvent(new window.Event("input"));
        const key = (k) => press(dom.quickInput, k);
        const active = () => dom.quickInput.getAttribute("aria-activedescendant");
        const first = active();
        key("ArrowDown");
        const second = active();
        key("ArrowDown");
        const wrapped = active();
        key("Escape");
        return { first, second, wrapped, open: !dom.quickList.hidden, expanded: dom.quickInput.getAttribute("aria-expanded") };
        """,
    )["result"]
    assert (out["first"], out["second"], out["wrapped"]) == ("tpe-quick-opt-0", "tpe-quick-opt-1", "tpe-quick-opt-0")
    assert out["open"] is False and out["expanded"] == "false"


# ---- TE-5: Remove defaults, Reset all ---------------------------------------------------------
@needs_dom
def test_remove_defaults_lists_the_settings_at_their_default_and_removes_only_those(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "SECURITY_MODE", value: "block" }, { key: "USE_ANTIBOT", value: "captcha" }, { key: "MY_OWN", value: "x" }]);
        initBulkSettingActions();
        refreshDefaultsCount();
        const count = dom.removeDefaultsCount.textContent;
        dom.removeDefaultsBtn.click();
        const listed = Array.from(dom.confirmList.querySelectorAll("li")).map((li) => li.textContent);
        const removedBefore = calls.filter((c) => c[0] === "remove").length;
        dom.confirmOk.click();
        return { count, listed, removedBefore, removed: calls.filter((c) => c[0] === "remove").map((c) => c[1]), shown: confirmShown };
        """,
    )["result"]
    assert out["count"] == "1" and out["listed"] == ["SECURITY_MODE"] and out["removedBefore"] == 0
    assert out["removed"] == ["SECURITY_MODE"]
    assert out["shown"] == ["show", "hide"]


@needs_dom
def test_reset_all_puts_every_known_setting_back_to_its_default_after_a_confirmation(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "SECURITY_MODE", value: "detect" }, { key: "USE_ANTIBOT", value: "captcha" }, { key: "MY_OWN", value: "x" }]);
        initBulkSettingActions();
        dom.resetAllBtn.click();
        const unchanged = Array.from(dom.settingsList.querySelectorAll(".setting-row")).map((r) => r.settingControl.value);
        const listed = Array.from(dom.confirmList.querySelectorAll("li")).map((li) => li.textContent);
        dom.confirmOk.click();
        return { unchanged, listed, values: Array.from(dom.settingsList.querySelectorAll(".setting-row")).map((r) => r.settingControl.value) };
        """,
    )["result"]
    assert out["unchanged"] == ["detect", "captcha", "x"], "nothing changes before the confirmation"
    assert out["listed"] == ["SECURITY_MODE", "USE_ANTIBOT"]
    assert out["values"] == ["block", "no", "x"], "a setting the catalogue does not know keeps its value"


# ---- TE-4: steps ------------------------------------------------------------------------------
STEPS_CALL = """
setRows([{ key: "SECURITY_MODE", value: "block" }, { key: "USE_ANTIBOT", value: "no" }, { key: "ANTIBOT_URI", value: "/c" }]);
createStepCard({ title: "Basics", settings: ["SECURITY_MODE"] });
createStepCard({ title: "Bots", subtitle: "Challenge", settings: ["USE_ANTIBOT"] });
"""


@needs_dom
def test_undo_puts_the_steps_back_as_they_were_before_the_last_change(tmp_path):
    out = run(
        tmp_path,
        STEPS_CALL + """
        const snap = () => captureSteps().map((s) => [s.title, s.settings.join(",")]);
        const start = snap();
        pushStepHistory();
        removeSettingFromStep(findStepCardById("step-1"), "SECURITY_MODE");
        pushStepHistory();
        dom.stepsList.firstElementChild.remove();
        const changed = snap();
        const enabledBefore = dom.stepsUndo.disabled;
        undoStepChange();
        const afterOne = snap();
        undoStepChange();
        return { start, changed, afterOne, afterTwo: snap(), enabledBefore, disabledAtEnd: dom.stepsUndo.disabled, said: dom.stepsFindCount.textContent };
        """,
    )["result"]
    assert out["start"] == [["Basics", "SECURITY_MODE"], ["Bots", "USE_ANTIBOT"]]
    assert out["changed"] == [["Bots", "USE_ANTIBOT"]]
    assert out["afterOne"] == [["Basics", ""], ["Bots", "USE_ANTIBOT"]]
    assert out["afterTwo"] == out["start"]
    assert out["enabledBefore"] is False and out["disabledAtEnd"] is True
    assert out["said"] == "Step change undone."


@needs_dom
def test_undo_does_not_bring_back_a_setting_that_was_deleted_in_between(tmp_path):
    out = run(
        tmp_path,
        STEPS_CALL + """
        pushStepHistory();
        removeSettingFromStep(findStepCardById("step-2"), "USE_ANTIBOT");
        dom.settingsList.querySelector('[data-setting-key="USE_ANTIBOT"]').remove();
        undoStepChange();
        return captureSteps().map((s) => s.settings);
        """,
    )["result"]
    assert out == [["SECURITY_MODE"], []]


@needs_dom
def test_history_keeps_one_snapshot_for_a_repeated_state_and_forgets_the_oldest_past_the_limit(tmp_path):
    out = run(
        tmp_path,
        STEPS_CALL + """
        pushStepHistory(); pushStepHistory();
        const once = stepHistory.stack.length;
        for (let i = 0; i < 40; i += 1) {
          dom.stepsList.querySelector(".step-title").value = `t${i}`;
          pushStepHistory();
        }
        stepHistory.enabled = false;
        dom.stepsList.querySelector(".step-title").value = "silent";
        pushStepHistory();
        return { once, size: stepHistory.stack.length, last: JSON.parse(stepHistory.stack[stepHistory.stack.length - 1])[0].title };
        """,
    )["result"]
    assert out == {"once": 1, "size": 30, "last": "t39"}


@needs_dom
def test_find_in_steps_hides_the_steps_that_hold_neither_text_nor_key(tmp_path):
    out = run(
        tmp_path,
        STEPS_CALL + """
        const find = (q) => { dom.stepsFind.value = q; applyStepsFind();
          return [Array.from(dom.stepsList.children).map((c) => c.classList.contains("tpe-step-miss")), dom.stepsFindCount.textContent]; };
        return { none: find(""), key: find("antibot"), title: find("basics"), nothing: find("zzz") };
        """,
    )["result"]
    assert out["none"] == [[False, False], ""]
    assert out["key"] == [[True, False], "1 of 2 steps match"]
    assert out["title"] == [[False, True], "1 of 2 steps match"]
    assert out["nothing"] == [[True, True], "0 of 2 steps match"]


@needs_dom
def test_not_in_any_step_lists_what_no_step_holds_and_moves_the_ticked_ones_in_one_undo_step(tmp_path):
    out = run(
        tmp_path,
        STEPS_CALL + """
        initStepsTools();
        dom.configsList.innerHTML = '<div class="config-row"><input class="config-type" value="server-http"><input class="config-name" value="mine"></div>';
        refreshStepChoices();
        const listed = Array.from(dom.unassignedList.querySelectorAll("label span")).map((s) => s.textContent);
        const shown = !dom.unassigned.hidden;
        const boxes = Array.from(dom.unassignedList.querySelectorAll("input"));
        boxes.forEach((b) => { b.checked = true; b.dispatchEvent(new window.Event("change", { bubbles: true })); });
        const noTarget = dom.unassignedAssign.disabled;
        dom.unassignedTarget.value = "step-2";
        dom.unassignedTarget.dispatchEvent(new window.Event("change"));
        const ready = !dom.unassignedAssign.disabled;
        dom.unassignedAssign.click();
        return { listed, shown, noTarget, ready, step2: getStepSettings(findStepCardById("step-2")), cfg: getStepConfigs(findStepCardById("step-2")),
                 left: dom.unassignedCount.textContent, hidden: dom.unassigned.hidden, undoSteps: stepHistory.stack.length };
        """,
    )["result"]
    assert out["listed"] == ["ANTIBOT_URI", "server-http / mine"]
    assert out["shown"] is True and out["noTarget"] is True and out["ready"] is True
    assert out["step2"] == ["USE_ANTIBOT", "ANTIBOT_URI"] and out["cfg"] == ["server-http/mine.conf"]
    assert out["left"] == "0" and out["hidden"] is True
    assert out["undoSteps"] == 1


@needs_dom
def test_not_in_any_step_is_not_offered_when_there_is_no_step_to_move_into(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "SECURITY_MODE", value: "block" }]);
        refreshStepChoices();
        return { hidden: dom.unassigned.hidden, stepWrapHidden: dom.settingsList.querySelector(".setting-step").hidden };
        """,
    )["result"]
    assert out == {"hidden": True, "stepWrapHidden": True}


@needs_dom
def test_a_setting_row_step_select_moves_the_setting_between_steps(tmp_path):
    out = run(
        tmp_path,
        STEPS_CALL + """
        refreshStepChoices();
        const select = dom.settingsList.querySelector('[data-setting-key="SECURITY_MODE"] .setting-step-select');
        const options = Array.from(select.options).map((o) => o.textContent);
        const at = select.value;
        moveSettingToStep(dom.settingsList.querySelector('[data-setting-key="SECURITY_MODE"]'), "step-2");
        const a = captureSteps().map((s) => s.settings);
        moveSettingToStep(dom.settingsList.querySelector('[data-setting-key="SECURITY_MODE"]'), "");
        return { options, at, a, b: captureSteps().map((s) => s.settings) };
        """,
    )["result"]
    assert out["options"] == ["Not in a step", "1. Basics", "2. Bots"] and out["at"] == "step-1"
    assert out["a"] == [[], ["USE_ANTIBOT", "SECURITY_MODE"]]
    assert out["b"] == [[], ["USE_ANTIBOT"]]


# ---- TE-3: autosave draft ---------------------------------------------------------------------
@needs_dom
def test_a_draft_holds_the_structure_and_never_a_config_body_or_a_password_value(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "SECURITY_MODE", value: "detect" }, { key: "AUTH_BASIC_PASSWORD", value: "hunter2-secret" }, { key: "MY_API_TOKEN", value: "tok-123456" }]);
        dom.configsList.innerHTML = '<div class="config-row"><input class="config-type" value="server-http"><input class="config-name" value="mine"><textarea class="config-data">location /secret { return 200 "BODY-OF-THE-CONFIG"; }</textarea></div>';
        createStepCard({ title: "Basics", settings: ["SECURITY_MODE"] });
        draft.baseline = "";
        autosaveTick();
        const raw = window.localStorage.getItem("bw_tpl_draft:my-tpl");
        return { raw, status: dom.autosave.textContent };
        """,
    )["result"]
    stored = out["raw"]
    assert stored is not None
    for forbidden in ("hunter2-secret", "tok-123456", "BODY-OF-THE-CONFIG", "location /secret"):
        assert forbidden not in stored, forbidden
    assert '"SECURITY_MODE":"detect"' in stored
    assert '"redacted":["AUTH_BASIC_PASSWORD","MY_API_TOKEN"]' in stored
    assert '"configs":[{"type":"server-http","name":"mine"}]' in stored
    assert out["status"].startswith("Autosaved every 10 s · last save ")


@needs_dom
def test_nothing_is_stored_while_the_editor_matches_the_page_as_loaded_and_a_stale_draft_is_dropped(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "SECURITY_MODE", value: "block" }]);
        draft.baseline = JSON.stringify(readEditorDraft());
        draft.last = draft.baseline;
        writeStoredDraft(readEditorDraft());
        autosaveTick();
        const sameStillThere = window.localStorage.getItem("bw_tpl_draft:my-tpl") !== null;
        dom.settingsList.querySelector(".setting-row").settingControl.value = "detect";
        autosaveTick();
        const edited = JSON.parse(window.localStorage.getItem("bw_tpl_draft:my-tpl")).draft.settings;
        dom.settingsList.querySelector(".setting-row").settingControl.value = "block";
        autosaveTick();
        return { sameStillThere, edited, afterUndo: window.localStorage.getItem("bw_tpl_draft:my-tpl") };
        """,
    )["result"]
    assert out["sameStillThere"] is True, "an unchanged editor writes nothing and removes nothing by itself"
    assert out["edited"] == {"SECURITY_MODE": "detect"}
    assert out["afterUndo"] is None, "back to the loaded page: nothing left to recover"


@needs_dom
def test_autosave_is_paused_while_a_draft_is_offered_while_saving_and_in_the_raw_view(tmp_path):
    out = run(
        tmp_path,
        """
        setRows([{ key: "SECURITY_MODE", value: "detect" }]);
        draft.baseline = "x"; draft.last = "x";
        draft.paused = true; autosaveTick();
        const paused = window.localStorage.getItem("bw_tpl_draft:my-tpl");
        draft.paused = false; state.isSaving = true; autosaveTick();
        const saving = window.localStorage.getItem("bw_tpl_draft:my-tpl");
        state.isSaving = false; state.viewMode = "raw"; autosaveTick();
        const raw = window.localStorage.getItem("bw_tpl_draft:my-tpl");
        state.viewMode = "easy"; autosaveTick();
        return { paused, saving, raw, easy: window.localStorage.getItem("bw_tpl_draft:my-tpl") !== null };
        """,
    )["result"]
    assert out == {"paused": None, "saving": None, "raw": None, "easy": True}


@needs_dom
def test_a_draft_key_is_per_template_and_a_failing_storage_is_not_an_error(tmp_path):
    out = run(
        tmp_path,
        """
        const edit = draftStorageKey();
        ctx.editorMode = "create";
        const create = draftStorageKey();
        window.localStorage.setItem = () => { throw new Error("quota"); };
        setRows([{ key: "SECURITY_MODE", value: "detect" }]);
        draft.baseline = "x"; draft.last = "x";
        autosaveTick();
        return { edit, create, status: dom.autosave.textContent };
        """,
    )["result"]
    assert out["edit"] == "bw_tpl_draft:my-tpl" and out["create"] == "bw_tpl_draft:new"
    assert out["status"] == "", "no 'saved' line when nothing could be saved"


@needs_dom
def test_restoring_refills_a_body_and_a_secret_from_the_page_as_loaded_and_says_what_it_could_not(tmp_path):
    out = run(
        tmp_path,
        """
        draft.original = { settings: { AUTH_BASIC_PASSWORD: "saved-pw" }, configs: [{ type: "server-http", name: "mine", data: "SAVED BODY" }] };
        applyDraft({ id: "ignored", name: "Draft name", settings: { SECURITY_MODE: "detect", AUTH_BASIC_PASSWORD: "", OTHER_SECRET: "" }, redacted: ["AUTH_BASIC_PASSWORD", "OTHER_SECRET"],
                     steps: [{ title: "S", subtitle: "", settings: [], configs: [] }], configs: [{ type: "server-http", name: "mine" }, { type: "modsec", name: "new" }] });
        return { loaded, feedback };
        """,
    )["result"]
    assert out["loaded"]["id"] == "my-tpl", "an existing template keeps its own id whatever the draft says"
    assert out["loaded"]["settings"] == {"SECURITY_MODE": "detect", "AUTH_BASIC_PASSWORD": "saved-pw", "OTHER_SECRET": ""}
    assert out["loaded"]["configs"] == [{"type": "server-http", "name": "mine", "data": "SAVED BODY"}, {"type": "modsec", "name": "new", "data": ""}]
    assert out["feedback"][0][0] == "info" and "never kept in a draft" in out["feedback"][0][1]


@needs_dom
def test_restoring_a_complete_draft_says_so_without_a_warning(tmp_path):
    out = run(
        tmp_path,
        """
        applyDraft({ id: "n", name: "N", settings: { SECURITY_MODE: "detect" }, redacted: [], steps: [], configs: [] });
        return feedback;
        """,
    )["result"]
    assert out == [["info", "Draft restored."]]


# ---- TE-2: Easy-mode preview ------------------------------------------------------------------
PREVIEW_CALL = """
setRows([{ key: "SECURITY_MODE", value: "detect" }, { key: "USE_ANTIBOT", value: "captcha" }, { key: "ANTIBOT_URI", value: "/c" }, { key: "MY_OWN", value: "1" }]);
dom.configsList.innerHTML = '<div class="config-row"><input class="config-type" value="server-http"><input class="config-name" value="mine"></div>';
createStepCard({ title: "Basics", subtitle: "The first things", settings: ["SECURITY_MODE"] });
createStepCard({ title: "<b>Bots</b>", settings: ["USE_ANTIBOT"], configs: ["server-http/mine.conf"] });
dom.easyPreview.hidden = false;
"""


@needs_dom
def test_the_preview_walks_the_steps_with_read_only_fields_default_and_source_and_the_last_step_for_the_rest(tmp_path):
    out = run(
        tmp_path,
        PREVIEW_CALL + """
        const model = collectPreviewModel();
        const n = renderEasyPreview(dom.easyPreview, model, 0);
        const nav = Array.from(dom.easyPreview.querySelectorAll(".tpe-ez-step")).map((b) => [b.querySelector(".tpe-ez-step-title").textContent, b.querySelector(".tpe-ez-chip").textContent, b.getAttribute("aria-current")]);
        const fs = dom.easyPreview.querySelector("fieldset");
        const field = dom.easyPreview.querySelector(".tpe-ez-f");
        return { n, nav, disabled: fs.disabled, label: field.querySelector("label").textContent, forId: field.querySelector("label").getAttribute("for"),
                 inputId: field.querySelector("input").id, value: field.querySelector("input").value, key: field.querySelector(".tpe-ez-key").textContent,
                 meta: Array.from(field.querySelector(".tpe-ez-meta").children).map((c) => c.textContent), head: dom.easyPreview.querySelector(".tpe-ez-head-title").textContent,
                 sub: dom.easyPreview.querySelector(".tpe-ez-head-sub").textContent, group: dom.easyPreview.querySelector(".tpe-ez-pn").getAttribute("aria-label"),
                 prevDisabled: dom.easyPreview.querySelector(".tpe-ez-pn button").disabled };
        """,
    )["result"]
    assert out["n"] == 3
    assert out["nav"] == [["Basics", "1 setting", "step"], ["<b>Bots</b>", "1 setting", None], ["Not in any step", "2 settings", None]]
    assert out["disabled"] is True, "the fields are shown, not editable"
    assert out["label"] == "Security mode" and out["key"] == "SECURITY_MODE" and out["value"] == "detect"
    assert out["forId"] == out["inputId"] and out["forId"]
    assert out["meta"] == ["Default block", "Set by my-tpl"]
    assert out["head"] == "Basics" and out["sub"] == "The first things"
    assert out["group"] == "Step 1 of 3" and out["prevDisabled"] is True


@needs_dom
def test_the_preview_shows_a_chosen_step_with_its_configs_and_never_reads_a_title_as_markup(tmp_path):
    out = run(
        tmp_path,
        PREVIEW_CALL + """
        renderEasyPreview(dom.easyPreview, collectPreviewModel(), 1);
        return { head: dom.easyPreview.querySelector(".tpe-ez-head-title").textContent, bolds: dom.easyPreview.querySelectorAll("b").length,
                 configs: Array.from(dom.easyPreview.querySelectorAll(".tpe-ez-configs code")).map((c) => c.textContent),
                 next: dom.easyPreview.querySelectorAll(".tpe-ez-pn button")[1].dataset.tpeEzStep };
        """,
    )
    assert out["result"]["head"] == "<b>Bots</b>" and out["result"]["bolds"] == 0
    assert out["result"]["configs"] == ["server-http / mine"]
    assert out["result"]["next"] == "2"


@needs_dom
def test_the_preview_of_the_rest_lists_settings_no_step_holds_and_a_template_without_step_says_so(tmp_path):
    out = run(
        tmp_path,
        PREVIEW_CALL + """
        renderEasyPreview(dom.easyPreview, collectPreviewModel(), 2);
        const rest = Array.from(dom.easyPreview.querySelectorAll(".tpe-ez-key")).map((k) => k.textContent);
        const nextDisabled = dom.easyPreview.querySelectorAll(".tpe-ez-pn button")[1].disabled;
        setRows([]); dom.stepsList.textContent = ""; dom.configsList.textContent = "";
        const emptyCount = renderEasyPreview(dom.easyPreview, collectPreviewModel(), 0);
        return { rest, nextDisabled, emptyCount, empty: dom.easyPreview.querySelector(".tpe-ez-empty").textContent };
        """,
    )["result"]
    assert out["rest"] == ["ANTIBOT_URI", "MY_OWN"] and out["nextDisabled"] is True
    assert out["emptyCount"] == 0 and out["empty"].startswith("No step yet.")


@needs_dom
def test_the_review_views_switch_between_the_summary_and_the_preview_and_keep_their_aria_state(tmp_path):
    out = run(
        tmp_path,
        PREVIEW_CALL + """
        const holder = document.createElement("div");
        holder.innerHTML = '<button data-tpe-rv="summary" class="active" aria-selected="true"></button><button data-tpe-rv="easy" aria-selected="false" tabindex="-1"></button>';
        document.body.append(holder);
        dom.easyPreview.hidden = true;
        initReviewViews();
        const click = (v) => document.querySelector(`[data-tpe-rv="${v}"]`).click();
        click("easy");
        const easy = { summaryHidden: dom.reviewSummary.hidden, previewHidden: dom.easyPreview.hidden, built: dom.easyPreview.querySelectorAll(".tpe-ez-step").length,
                       selected: Array.from(document.querySelectorAll("[data-tpe-rv]")).map((b) => b.getAttribute("aria-selected")) };
        dom.easyPreview.querySelectorAll(".tpe-ez-step")[1].click();
        const second = dom.easyPreview.querySelector(".tpe-ez-head-title").textContent;
        click("summary");
        return { easy, second, summaryHidden: dom.reviewSummary.hidden, previewHidden: dom.easyPreview.hidden };
        """,
    )["result"]
    assert out["easy"]["summaryHidden"] is True and out["easy"]["previewHidden"] is False and out["easy"]["built"] == 3
    assert out["easy"]["selected"] == ["false", "true"]
    assert out["second"] == "<b>Bots</b>"
    assert out["summaryHidden"] is False and out["previewHidden"] is True
