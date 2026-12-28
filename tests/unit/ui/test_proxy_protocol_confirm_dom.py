"""Switching USE_PROXY_PROTOCOL on from Global Settings asks for confirmation first (port of dev #3596).

PROXY protocol makes NGINX refuse every connection without a PROXY header, the web UI included. Two
panes of Global Settings can write the setting: the raw editor (``js/pages/settings-raw.js``) and the
``realip`` plugin page (a native form). Compose cannot: its ``realip`` switch owns only USE_REAL_IP.

The browser half runs the real scripts with the shipped jQuery over a ``domino`` document in node: the
raw editor's own save handler, the house dialog (``typed-confirm.js``) and the guard. It is skipped when
node or ``domino`` is absent (``BW_TEST_DOMINO``); a skip is not a pass. The Bootstrap double ignores
``hide()`` until the modal is shown, as Bootstrap does during the fade-in; it does not reproduce timing.

The question is compared with what applies now, asked from the server at save time.
"""

import json
import os
from pathlib import Path
from shutil import which
from subprocess import run

import pytest
from app.lang_config import SUPPORTED_LANGUAGES
from app.utils import get_blacklisted_settings, get_filtered_settings
from flask import Flask
from jinja2 import ChainableUndefined, ChoiceLoader, DictLoader, Environment, FileSystemLoader
from _ui_js_port34_driver import run_chunks
from test_global_settings_propagation import _import_route_module

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src" / "ui"
TEMPLATES = UI / "app" / "templates"
STATIC = UI / "app" / "static"
JS = Path(os.environ.get("BW_TEST_UI_JS") or STATIC / "js")
JQUERY = STATIC / "libs" / "jquery" / "jquery.min.js"
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or ROOT / "node_modules/domino")

needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

DRIVER = r"""
"use strict";
const fs = require("fs");
const vm = require("vm");
const [, , dominoDir, jqueryPath, jsDir, scenarioJson] = process.argv;
const scenario = JSON.parse(scenarioJson);
const domino = require(dominoDir);

const marker = scenario.marker === false ? "" :
  '<div id="proxy-protocol-guard" data-state-url="/global-settings?proxy_protocol_state=true" data-title="T" data-message="M" data-confirm-label="C"></div>';
const page = scenario.page === "plugin"
  ? `${marker}<form id="plugin-settings-form" data-plugin-settings-form>
       <input type="checkbox" class="plugin-setting" name="USE_PROXY_PROTOCOL"></form>
     <button type="submit" id="save" form="plugin-settings-form">save</button>`
  : `${marker}<input id="csrf_token" value="csrf"><input id="raw-known-keys"><input id="raw-draft-settings">
     <textarea id="raw-config"></textarea><textarea id="raw-entire-config"></textarea><textarea id="raw-config-defaults"></textarea>
     <input id="override-non-global-settings">
     <div id="modal-apply-all-services"><button id="confirm-apply-all-services"></button></div>
     <button class="save-settings"></button>`;

const window = domino.createWindow(`<!doctype html><html><body>${page}</body></html>`, "http://ui.test/global-settings?mode=raw");
const { document } = window;
Object.assign(globalThis, { window, document });
document.body.append = (node) => document.body.appendChild(node); // domino has no ParentNode.append
window.alert = globalThis.alert = (text) => { throw new Error("alert: " + text); };
globalThis.ace = { require: () => ({ Range: function Range() {} }), edit: () => ({}) };
const $ = require(jqueryPath);
window.jQuery = window.$ = globalThis.$ = globalThis.jQuery = $;

const fire = (target, type) => {
  const event = document.createEvent("Event");
  event.initEvent(type, true, true);
  return target.dispatchEvent(event);
};

// Bootstrap double: hide() does nothing while the modal is still fading in.
const opened = [];
const answers = {};
const act = (modal) => {
  const proxy = !!modal.el.querySelector(".bw-confirm-submit");
  const name = proxy ? "proxy" : "apply";
  opened.push(name);
  const button = modal.el.querySelector(proxy ? ".bw-confirm-submit" : "#confirm-apply-all-services");
  const answer = typeof scenario.confirm === "object" ? scenario.confirm[name] : scenario.confirm;
  if (scenario.early_click === name) fire(button, "click");
  modal.shown = true;
  $(modal.el).trigger("shown.bs.modal");
  fire(modal.el, "shown.bs.modal");
  if (answer) {
    fire(button, "click");
    if (scenario.repeat_click) fire(button, "click");
  } else {
    modal.hide(); // Cancel, Escape and the backdrop all end here
  }
};
class Modal {
  constructor(el) { this.el = el; el._modal = this; }
  static getOrCreateInstance(el) { return el._modal || new Modal(el); }
  show() { this.shown = false; setTimeout(() => act(this), 0); }
  hide() {
    if (!this.shown) return;
    this.shown = false;
    setTimeout(() => { $(this.el).trigger("hidden.bs.modal"); fire(this.el, "hidden.bs.modal"); }, 0);
  }
  dispose() {}
}
globalThis.bootstrap = window.bootstrap = { Modal };

const fetched = [];
globalThis.fetch = window.fetch = async (url) => {
  fetched.push(url);
  if (scenario.fetch_fails) throw new Error("offline");
  return { ok: true, json: async () => ({ applied: scenario.applied || "no", drafted: !!scenario.drafted }) };
};

const load = (file) => vm.runInThisContext(fs.readFileSync(`${jsDir}/${file}`, "utf8"), { filename: file });
const posted = [];
const result = { reached: 0 };

(async () => {
  const form = document.querySelector("form#plugin-settings-form");
  load("components/typed-confirm.js");
  if (fs.existsSync(`${jsDir}/components/proxy-protocol-guard.js`)) load("components/proxy-protocol-guard.js");
  // Every double answers on a timer of 0 ms: count rounds instead of waiting a fixed time, which a busy host can miss.
  const settle = async () => { for (let i = 0; i < 25; i++) await new Promise((resolve) => setTimeout(resolve, 0)); };

  if (scenario.page === "plugin") {
    const box = form.querySelector("input");
    box.checked = scenario.value !== "no";
    if (scenario.disabled) box.setAttribute("disabled", "");
    const save = document.getElementById("save");
    // Stands for settings-widgets.js and plugin-settings-nav.js, which must not see a held submit.
    form.addEventListener("submit", () => { result.reached++; });
    const submit = () => {
      const event = document.createEvent("Event");
      event.initEvent("submit", true, true);
      event.submitter = save;
      if (form.dispatchEvent(event)) posted.push([["USE_PROXY_PROTOCOL", box.checked ? "yes" : "no"]]);
    };
    form.requestSubmit = submit;
    submit();
    if (scenario.double_save) submit();
    await settle();
    result.box = box.checked;
  } else {
    const set = (id, value) => { document.getElementById(id).value = value; };
    set("raw-known-keys", JSON.stringify({ keys: ["USE_PROXY_PROTOCOL", "USE_GZIP"] }));
    set("raw-config", scenario.raw);
    set("raw-entire-config", scenario.entire || "");
    set("raw-config-defaults", "USE_PROXY_PROTOCOL=no\nUSE_GZIP=no");
    set("raw-draft-settings", JSON.stringify(scenario.editor_drafts || []));
    set("override-non-global-settings", scenario.override ? "yes" : "no");
    Object.defineProperty(Object.getPrototypeOf(document.createElement("form")), "submit", {
      configurable: true,
      value() { posted.push(Array.from(this.querySelectorAll("input, textarea")).map((e) => [e.getAttribute("name"), e.value])); },
    });
    load("pages/settings-raw.js");
    fire(document, "DOMContentLoaded"); // domino never fires it on its own
    await settle(); // $(document).ready
    $(".save-settings").trigger("click");
    if (scenario.double_save) $(".save-settings").trigger("click");
    await settle();
    result.raw = document.getElementById("raw-config").value;
  }
  console.log(JSON.stringify({ ...result, opened, fetched: fetched.length, posted: posted.map((fields) => Object.fromEntries(fields)) }));
  process.exit(0);
})().catch((error) => { console.error(error); process.exit(1); });
"""


def save(tmp_path, **scenario):
    scenario = {"page": "raw", "confirm": False, "raw": "USE_PROXY_PROTOCOL=yes", **scenario}
    driver = tmp_path / "driver.js"
    driver.write_text(DRIVER, encoding="utf-8")
    done = run([which("node"), str(driver), str(DOMINO), str(JQUERY), str(JS), json.dumps(scenario)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


PAGES = ["raw", "plugin"]


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_cancel_saves_nothing_and_leaves_the_form_as_it_was(tmp_path, page):
    out = save(tmp_path, page=page)
    assert out["opened"] == ["proxy"]
    assert out["posted"] == []
    if page == "raw":
        assert out["raw"] == "USE_PROXY_PROTOCOL=yes"
    else:
        assert out["box"] is True and out["reached"] == 0


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_confirming_saves_once(tmp_path, page):
    out = save(tmp_path, page=page, confirm=True)
    assert out["opened"] == ["proxy"]
    assert [fields["USE_PROXY_PROTOCOL"] for fields in out["posted"]] == ["yes"]


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_no_question_when_it_already_applies(tmp_path, page):
    out = save(tmp_path, page=page, applied="yes")
    assert out["opened"] == []
    assert len(out["posted"]) == 1


@needs_dom
@pytest.mark.parametrize(("page", "off"), [("raw", {"raw": "USE_PROXY_PROTOCOL=no"}), ("plugin", {"value": "no"})])
def test_no_question_and_no_request_when_it_is_saved_off(tmp_path, page, off):
    out = save(tmp_path, page=page, applied="yes", **off)
    assert (out["opened"], out["fetched"], len(out["posted"])) == ([], 0, 1)


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_an_unreadable_current_value_asks(tmp_path, page):
    out = save(tmp_path, page=page, fetch_fails=True)
    assert out["opened"] == ["proxy"]
    assert out["posted"] == []


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_a_confirm_click_during_the_fade_in_does_nothing(tmp_path, page):
    out = save(tmp_path, page=page, early_click="proxy")
    assert out["opened"] == ["proxy"]
    assert out["posted"] == []


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_a_repeated_confirm_saves_once(tmp_path, page):
    out = save(tmp_path, page=page, confirm=True, repeat_click=True)
    assert len(out["posted"]) == 1


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_a_second_save_while_the_question_is_open_saves_nothing_more(tmp_path, page):
    out = save(tmp_path, page=page, confirm=True, double_save=True)
    assert out["opened"] == ["proxy"]
    assert len(out["posted"]) == 1


@needs_dom
@pytest.mark.parametrize("page", PAGES)
def test_a_page_without_the_guard_saves_as_before(tmp_path, page):
    out = save(tmp_path, page=page, marker=False)
    assert (out["opened"], out["fetched"], len(out["posted"])) == ([], 0, 1)


@needs_dom
def test_activating_a_saved_draft_in_the_raw_editor_asks(tmp_path):
    # The page shows the drafted "yes"; what applies is still "no", and the editor no longer drafts the line.
    out = save(tmp_path, entire="USE_PROXY_PROTOCOL=yes", editor_drafts=[])
    assert out["opened"] == ["proxy"]
    assert out["posted"] == []


@needs_dom
def test_keeping_it_a_draft_in_the_raw_editor_does_not_ask(tmp_path):
    out = save(tmp_path, editor_drafts=["USE_PROXY_PROTOCOL"])
    assert out["opened"] == []
    assert len(out["posted"]) == 1


@needs_dom
def test_the_plugin_page_does_not_ask_for_a_drafted_setting_it_cannot_apply(tmp_path):
    out = save(tmp_path, page="plugin", drafted=True)
    assert out["opened"] == []
    assert len(out["posted"]) == 1


@needs_dom
def test_a_locked_field_does_not_ask(tmp_path):
    out = save(tmp_path, page="plugin", disabled=True)
    assert (out["opened"], out["fetched"]) == ([], 0)


@needs_dom
@pytest.mark.parametrize(
    ("answers", "opened", "saved"),
    [
        ({"proxy": True, "apply": True}, ["proxy", "apply"], 1),
        ({"proxy": True, "apply": False}, ["proxy", "apply"], 0),
        ({"proxy": False, "apply": True}, ["proxy"], 0),
    ],
)
def test_apply_to_all_services_is_asked_after_proxy_protocol(tmp_path, answers, opened, saved):
    out = save(tmp_path, override=True, confirm=answers, raw="USE_PROXY_PROTOCOL=yes\nUSE_GZIP=yes")
    assert out["opened"] == opened
    assert len(out["posted"]) == saved


@needs_dom
def test_a_confirm_click_during_the_fade_in_does_not_apply_to_all_services(tmp_path):
    out = save(tmp_path, override=True, applied="yes", early_click="apply")
    assert out["opened"] == ["apply"]
    assert out["posted"] == []


# ------------------------------------------------------------------------------------ templates


class _Anything(ChainableUndefined):
    """Whatever the layout asks the app for: the pages render through base.html and dashboard.html as they ship."""

    def __call__(self, *args, **kwargs):
        return _Anything()


def _render_page(template, **context):
    """The page through its real inheritance chain; only the navigation around it is emptied."""
    navigation = ("breadcrumb.html", "flash.html", "footer.html", "menu.html", "navbar.html", "sidebar-news.html", "sidebar-notifications.html")
    env = Environment(
        loader=ChoiceLoader([DictLoader(dict.fromkeys(navigation, "")), FileSystemLoader(TEMPLATES)]),
        autoescape=True,
        undefined=_Anything,
        extensions=["jinja2.ext.do"],
    )
    env.globals.update(
        url_for=lambda endpoint, **values: f"/{values.get('filename', endpoint)}",
        _=lambda key, **_kwargs: key,
        get_blacklisted_settings=get_blacklisted_settings,
        get_filtered_settings=get_filtered_settings,
    )
    env.filters["decimalformat"] = lambda value, *_args: value
    return env.get_template(template).render(config={}, **context)


def _render_plugin_page(plugin, service_id=""):
    declared = json.loads((ROOT / "src/common/core" / plugin / "plugin.json").read_text(encoding="utf-8"))
    return _render_page(
        "plugin_settings_page.html",
        plugin=plugin,
        plugin_data=declared | {"type": "core"},
        service_id=service_id,
    )


GUARD = 'id="proxy-protocol-guard"'
GUARD_SCRIPT = "js/components/proxy-protocol-guard.js"


def test_the_global_realip_page_includes_the_guard():
    html = _render_plugin_page("realip")
    assert GUARD in html and GUARD_SCRIPT in html


@pytest.mark.parametrize(("plugin", "service_id"), [("antibot", ""), ("realip", "app.example.com")], ids=["another-plugin", "service-page"])
def test_a_plugin_page_that_cannot_switch_it_on_has_no_guard(plugin, service_id):
    html = _render_plugin_page(plugin, service_id)
    assert "plugin-settings-form" in html, "the page itself did not render"
    assert GUARD not in html and GUARD_SCRIPT not in html


def test_the_global_settings_page_includes_the_guard():
    html = _render_page("global_settings.html", mode="raw")
    assert GUARD in html and GUARD_SCRIPT in html


def test_the_setup_wizard_includes_the_guard():
    html = _render_page("setup.html", supported_languages=SUPPORTED_LANGUAGES, ui_locale_code="en", plugins_settings={}, pro_loading=False)
    assert 'id="USE_PROXY_PROTOCOL"' in html, "the wizard no longer offers the setting"
    assert GUARD in html and GUARD_SCRIPT in html


# The wizard posts with `fetch`, not with the form the guard listens to: its own save handler has to ask.
WIZARD_SAVE = {
    "chunks": [["\n  $saveSettingsButton.on(", "\n  // Next and Previous Step Buttons Click"]],
    "html": '<div id="proxy-protocol-guard" data-state-url="/global-settings?proxy_protocol_state=true" data-title="T" data-message="M"></div>'
    '<button id="save"></button><input id="REVERSE_PROXY_URL" value="/"><textarea id="LETS_ENCRYPT_DNS_CREDENTIAL_ITEMS"></textarea>',
    "scripts": [str(STATIC / "js" / "components" / "proxy-protocol-guard.js")],
}


def _wizard_save(tmp_path, box, answer=True, switch_on=False):
    spec = {
        **WIZARD_SAVE,
        "html": WIZARD_SAVE["html"] + box,
        "pre": f"""
const asked = []; const posted = [];
window.BWConfirm = {{ open: async (options) => {{ asked.push(options.title); return {json.dumps(answer)}; }} }};
const $saveSettingsButton = $("#save"); const currentStep = 4; const uiUser = true; const uiReverseProxy = false; let toastNum = 0;
const $csrfTokenInput = $("#csrf"); const $window = $(window);
const getServerName = () => "x.example.com"; const getServerNames = () => "x.example.com";
$.fn.modal = function () {{ return this; }};
globalThis.FormData = class {{ constructor() {{ this.fields = {{}}; }} append(key, value) {{ this.fields[key] = value; }} }};
globalThis.fetch = async (url, options) => {{
  if (!options || options.method !== "POST") return {{ ok: true, json: async () => ({{ applied: "no", drafted: false }}) }};
  posted.push(options.body.fields.use_proxy_protocol);
  return {{ ok: false, status: 403 }};
}};
const setTimeout = () => 0; const location = {{ reload: () => {{}} }};
""",
        # Switched on by hand: checked, while `defaultChecked` still says what the server rendered. domino ties the two, a browser does not.
        "call": ('Object.defineProperty(document.getElementById("USE_PROXY_PROTOCOL"), "checked", { get: () => true });\n' if switch_on else "")
        + """
$saveSettingsButton.trigger("click");
for (let i = 0; i < 5; i++) await new Promise((resolve) => setImmediate(resolve));
return { asked: asked.length, posted };
""",
    }
    out = run_chunks(tmp_path, "setup.js", spec)
    assert out["error"] is None, out["error"]
    return out["result"]


@needs_dom
@pytest.mark.parametrize(("answer", "posted"), [(False, []), (True, ["yes"])], ids=["cancel", "confirm"])
def test_the_wizard_asks_before_switching_it_on(tmp_path, answer, posted):
    out = _wizard_save(tmp_path, '<input id="USE_PROXY_PROTOCOL" type="checkbox">', answer, switch_on=True)
    assert out == {"asked": 1, "posted": posted}


@needs_dom
def test_the_wizard_does_not_ask_again_about_a_value_that_already_applies(tmp_path):
    # `checked` in the markup is what the server rendered.
    assert _wizard_save(tmp_path, '<input id="USE_PROXY_PROTOCOL" type="checkbox" checked>') == {"asked": 0, "posted": ["yes"]}


@needs_dom
def test_the_wizard_does_not_ask_when_it_stays_off(tmp_path):
    assert _wizard_save(tmp_path, '<input id="USE_PROXY_PROTOCOL" type="checkbox">') == {"asked": 0, "posted": ["no"]}


def test_the_guard_partial_carries_the_address_and_the_translated_texts():
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals.update(_=lambda key, **_kwargs: f"tr:{key}", url_for=lambda endpoint, **kwargs: f"/{endpoint}?{'&'.join(kwargs)}", script_nonce="n")
    html = env.get_template("models/proxy_protocol_guard.html").render()
    assert 'data-state-url="/global_settings.global_settings_page?proxy_protocol_state"' in html
    for key in ("modal.title.enable_proxy_protocol", "modal.body.enable_proxy_protocol", "modal.body.enable_proxy_protocol_hint", "button.enable_and_save"):
        assert f"tr:{key}" in html
    assert "js/components/proxy-protocol-guard.js" in (TEMPLATES / "models" / "proxy_protocol_guard.html").read_text(encoding="utf-8")


def test_the_compose_shelf_never_posts_proxy_protocol():
    # If the realip row ever owns USE_PROXY_PROTOCOL, the compose pane needs the guard too.
    manifest = json.loads((ROOT / "src" / "common" / "core" / "realip" / "plugin.json").read_text(encoding="utf-8"))
    activation = manifest.get("extensions", {}).get("activation", {})
    assert "USE_PROXY_PROTOCOL" not in activation
    assert "USE_REAL_IP" in manifest["settings"]


# ------------------------------------------------------------------------------------ the route


@pytest.mark.parametrize(
    ("applied", "draft_entry", "expected"),
    [
        ("no", {"value": "yes", "is_draft": True}, {"applied": "no", "drafted": True}),
        ("yes", {"value": "yes"}, {"applied": "yes", "drafted": False}),
    ],
)
def test_the_state_answer_is_what_applies_and_whether_it_is_drafted(applied, draft_entry, expected):
    module = _import_route_module()
    module.API_CLIENT.get_global_settings.side_effect = lambda **kwargs: (
        {"USE_PROXY_PROTOCOL": draft_entry} if kwargs.get("with_setting_drafts") else {"USE_PROXY_PROTOCOL": {"value": applied}}
    )
    app = Flask("bw_proxy_protocol_state_test")
    with app.test_request_context("/global-settings?proxy_protocol_state=true"):
        assert module.global_settings_page.__wrapped__() == expected


def test_an_unreadable_state_is_an_error_not_an_answer():
    module = _import_route_module()

    def read(**kwargs):
        if kwargs.get("with_setting_drafts"):
            raise module.ApiUnavailableError("down")
        return {}

    module.API_CLIENT.get_global_settings.side_effect = read
    app = Flask("bw_proxy_protocol_state_test")
    with app.test_request_context("/global-settings?proxy_protocol_state=true"):
        _body, status = module.global_settings_page.__wrapped__()
    assert status == 503
