"""Wave 29 lane DB-03: per-user display preferences (S11 editor theme, S12 country flag or code).

The route half runs ``routes/preferences.py`` against stubs, the way ``test_dashboard_comfort.py`` does. The browser half loads
``ui-preferences.js`` and ``country-flag.js`` over a ``domino`` document in node. Skipped when node or a ``domino`` package is
absent (``BW_TEST_DOMINO``); a skip is not a pass.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path
from shutil import which
from subprocess import run
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask
from flask_login import LoginManager

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src" / "ui"
STATIC_JS = UI / "app" / "static" / "js"
PREFERENCES_PY = Path(os.environ.get("BW_TEST_PREFERENCES_PY") or UI / "app" / "routes" / "preferences.py")
PREFERENCES_JS = Path(os.environ.get("BW_TEST_PREFERENCES_JS") or STATIC_JS / "components" / "ui-preferences.js")
COUNTRY_JS = Path(os.environ.get("BW_TEST_COUNTRY_JS") or STATIC_JS / "components" / "country-flag.js")
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or ROOT / "node_modules/domino")

needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")


# --------------------------------------------------------------------------------------
# The route


@pytest.fixture
def prefs():
    dependencies = ModuleType("app.dependencies")
    client = Mock()
    dependencies.API_CLIENT = client
    dependencies.LOGGER = Mock()
    dependencies.DATA = {}
    dependencies.BW_CONFIG = Mock()
    dependencies.BW_INSTANCES_UTILS = Mock()
    qrcode = ModuleType("qrcode")
    qrcode.main = ModuleType("qrcode.main")
    qrcode.main.QRCode = Mock()
    spec = importlib.util.spec_from_file_location("app.routes.preferences", PREFERENCES_PY)
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode.main, "app.routes.preferences": module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    app = Flask("bw_display_prefs_test")
    app.secret_key = "test"
    manager = LoginManager()
    manager.init_app(app)
    manager.user_loader(lambda user_id: None)
    app.register_blueprint(module.preferences)
    return SimpleNamespace(module=module, client=client, app=app, data=dependencies.DATA)


def _call(prefs, view, payload=None, method="POST"):
    """Drive the view body, past @login_required and @cors_required (pinned by source below)."""
    with prefs.app.test_request_context("/preferences/ui", method=method, json=payload):
        with patch.object(prefs.module, "current_user", SimpleNamespace(get_id=lambda: "admin")):
            return view.__wrapped__.__wrapped__()


def _json(result):
    response, status = result if isinstance(result, tuple) else (result, 200)
    return response.get_json(), status


def test_an_account_with_no_stored_choice_keeps_the_flags_and_the_page_theme(prefs):
    prefs.client.get_user_preferences.return_value = {}
    assert prefs.module.ui_display("admin") == {"country_style": "flag", "editor_theme": "auto"}


def test_a_stored_choice_is_read_back(prefs):
    prefs.client.get_user_preferences.return_value = {"country_style": "code", "editor_theme": "dark"}
    assert prefs.module.ui_display("admin") == {"country_style": "code", "editor_theme": "dark"}


@pytest.mark.parametrize("stored", [{"country_style": "emoji", "editor_theme": "solarized"}, {"country_style": None}, {"editor_theme": 3}])
def test_an_unknown_stored_value_reads_as_the_default(prefs, stored):
    prefs.client.get_user_preferences.return_value = stored
    assert prefs.module.ui_display("admin") == {"country_style": "flag", "editor_theme": "auto"}


def test_an_unreachable_api_degrades_to_the_defaults(prefs):
    prefs.client.get_user_preferences.side_effect = RuntimeError("down")
    assert prefs.module.ui_display("admin") == {"country_style": "flag", "editor_theme": "auto"}


def test_the_read_route_reports_the_state_and_asks_the_api_once_per_session(prefs):
    prefs.client.get_user_preferences.return_value = {"country_style": "code"}
    with prefs.app.test_request_context("/preferences/ui"):
        with patch.object(prefs.module, "current_user", SimpleNamespace(get_id=lambda: "admin")):
            first = prefs.module.get_ui_display.__wrapped__.__wrapped__()
            second = prefs.module.get_ui_display.__wrapped__.__wrapped__()
    assert first.get_json()["state"] == {"country_style": "code", "editor_theme": "auto"}
    assert second.get_json() == first.get_json()
    assert prefs.client.get_user_preferences.call_count == 1


def test_choosing_codes_keeps_the_editor_choice_already_stored(prefs):
    prefs.client.get_user_preferences.return_value = {"country_style": "flag", "editor_theme": "dark"}
    body, status = _json(_call(prefs, prefs.module.set_ui_display, {"name": "country_style", "value": "code"}))

    assert status == 200 and body["saved"] is True
    assert prefs.client.update_user_preferences.call_args.args == ("admin", "ui_display", {"country_style": "code", "editor_theme": "dark"})


def test_a_write_drops_the_session_copy_so_the_next_read_sees_it(prefs):
    prefs.client.get_user_preferences.return_value = {}
    with prefs.app.test_request_context("/preferences/ui", method="POST", json={"name": "editor_theme", "value": "light"}):
        from flask import session

        session[prefs.module.SESSION_KEYS["ui_display"]] = {"country_style": "flag", "editor_theme": "auto"}
        with patch.object(prefs.module, "current_user", SimpleNamespace(get_id=lambda: "admin")):
            prefs.module.set_ui_display.__wrapped__.__wrapped__()
        assert prefs.module.SESSION_KEYS["ui_display"] not in session


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "country_style", "value": "emoji"},
        {"name": "editor_theme", "value": "flag"},
        {"name": "theme_mode", "value": "dark"},
        {"name": None, "value": "code"},
        {"name": "country_style"},
    ],
)
def test_an_unknown_name_or_value_is_refused_and_stores_nothing(prefs, payload):
    _body, status = _json(_call(prefs, prefs.module.set_ui_display, payload))
    assert status == 400
    prefs.client.update_user_preferences.assert_not_called()


def test_a_read_only_database_says_so_instead_of_pretending(prefs):
    prefs.data["READONLY_MODE"] = True
    prefs.client.get_user_preferences.return_value = {}
    body, _status = _json(_call(prefs, prefs.module.set_ui_display, {"name": "country_style", "value": "code"}))

    assert body["saved"] is False
    prefs.client.update_user_preferences.assert_not_called()


def test_both_display_routes_are_login_and_cors_protected():
    source = PREFERENCES_PY.read_text(encoding="utf-8")
    for view in ("def get_ui_display(", "def set_ui_display("):
        block = source[: source.index(view)].rsplit("@preferences.route", 1)[-1]
        assert block.count("@login_required") == 1 and block.count("@cors_required") == 1, view


# --------------------------------------------------------------------------------------
# The browser

DRIVER = r"""
const fs = require("fs");
const [dominoPath, specJson] = process.argv.slice(1);
const spec = JSON.parse(specJson);
const win = require(dominoPath).createWindow(spec.html || "<!doctype html><html><body></body></html>");
const doc = win.document;
(async () => {
  let error = null, result = null;
  try {
    const sources = spec.files.map((f) => fs.readFileSync(f, "utf8")).join("\n;\n");
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    result = await new AsyncFunction("window", "document", `${spec.pre || ""}\n${sources}\n${spec.call || ""}`)(win, doc);
  } catch (e) { error = String((e && e.stack) || e); }
  process.stdout.write(JSON.stringify({ error, result }));
})();
"""

PRE = r"""
const store = Object.assign({}, __SEED__);
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const calls = [];
const answers = __ANSWERS__;
const fetch = (url, init) => { calls.push({ url, init: init || {} }); const a = answers.shift() || { ok: true, body: {} };
  return Promise.resolve({ ok: a.ok !== false, status: a.status || 200, json: () => Promise.resolve(a.body) }); };
const observers = [];
class MutationObserver { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} }
const requestAnimationFrame = (fn) => fn();
const CustomEvent = window.CustomEvent || class { constructor(type, init) { this.type = type; this.detail = init && init.detail; } };
const events = [];
document.addEventListener("bw:ui-preference", (e) => events.push([e.detail.name, e.detail.value]));
const warn = [];
const console = { warn: (...a) => warn.push(a.join(" ")), log() {}, error() {} };
const tick = () => new Promise((r) => setTimeout(r, 0));
"""


def run_js(files, call, *, html=None, seed=None, answers=None, pre=""):
    spec = {
        "files": [str(f) for f in files],
        "html": html,
        "call": call,
        "pre": PRE.replace("__SEED__", json.dumps(seed or {})).replace("__ANSWERS__", json.dumps(answers or [])) + pre,
    }
    done = run(["node", "-e", DRIVER, str(DOMINO), json.dumps(spec)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["error"] is None, out["error"]
    return out["result"]


PAGE = '<!doctype html><html><body data-app-root="/ui" data-authenticated="true"><input id="csrf_token" value="tok"></body></html>'


@needs_dom
def test_the_page_starts_from_the_copy_the_browser_kept():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); const r = document.documentElement; return [r.getAttribute('data-cc-style'), r.getAttribute('data-editor')];",
        html=PAGE,
        seed={"bw-cc-style": "code", "bw-editor-theme": "dark"},
        answers=[{"ok": False, "status": 500}],
    )
    assert result == ["code", "dark"]


@needs_dom
def test_nothing_stored_means_flags_and_the_page_theme():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); const r = document.documentElement; return [r.getAttribute('data-cc-style'), r.getAttribute('data-editor')];",
        html=PAGE,
        answers=[{"ok": False, "status": 500}],
    )
    assert result == ["flag", "light"]


@needs_dom
def test_the_account_value_wins_over_the_browser_copy_and_replaces_it():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); await tick(); const r = document.documentElement; return {style: r.getAttribute('data-cc-style'), editor: r.getAttribute('data-editor'), url: calls[0].url, store, events};",
        html=PAGE,
        seed={"bw-cc-style": "code"},
        answers=[{"body": {"status": "success", "state": {"country_style": "flag", "editor_theme": "dark"}}}],
    )
    assert result["url"] == "/ui/preferences/ui"
    assert result["style"] == "flag" and result["editor"] == "dark"
    assert result["store"] == {"bw-cc-style": "flag", "bw-editor-theme": "dark"}
    assert ["country_style", "flag"] in result["events"]


@needs_dom
def test_a_signed_out_page_asks_nothing():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); return calls.length;",
        html='<!doctype html><html><body data-authenticated="false"></body></html>',
    )
    assert result == 0


@needs_dom
def test_auto_follows_the_page_theme_when_it_flips():
    result = run_js(
        [PREFERENCES_JS],
        "const r = document.documentElement; const before = r.getAttribute('data-editor'); r.setAttribute('data-bs-theme', 'dark');"
        " observers.find((o) => String(o.cb).includes('reflect')).cb(); return [before, r.getAttribute('data-editor')];",
        html=PAGE,
        answers=[{"body": {"status": "success", "state": {"country_style": "flag", "editor_theme": "auto"}}}],
    )
    assert result == ["light", "dark"]


@needs_dom
def test_choosing_codes_shows_at_once_and_posts_the_choice():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); const ok = await window.bwUiDisplay.set('country_style', 'code'); const post = calls[calls.length - 1];"
        " return {ok, style: document.documentElement.getAttribute('data-cc-style'), url: post.url, method: post.init.method, body: JSON.parse(post.init.body), csrf: post.init.headers['X-CSRFToken']};",
        html=PAGE,
        answers=[{"body": {"status": "success", "state": {}}}, {"body": {"status": "success", "saved": True}}],
    )
    assert result["ok"] is True and result["style"] == "code"
    assert (result["url"], result["method"]) == ("/ui/preferences/ui", "POST")
    assert result["body"] == {"name": "country_style", "value": "code"}
    assert result["csrf"] == "tok"


@needs_dom
@pytest.mark.parametrize("answer", [{"ok": False, "status": 502}, {"body": {"status": "success", "saved": False, "message": "read-only"}}])
def test_a_choice_the_server_did_not_keep_is_taken_back(answer):
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); const ok = await window.bwUiDisplay.set('country_style', 'code');"
        " return {ok, style: document.documentElement.getAttribute('data-cc-style'), stored: store['bw-cc-style'], warn};",
        html=PAGE,
        answers=[{"body": {"status": "success", "state": {}}}, answer],
    )
    assert result["ok"] is False and result["style"] == "flag" and result["stored"] == "flag"
    assert result["warn"], "a refusal must leave a trace in the console"


@needs_dom
def test_an_unknown_value_is_ignored_in_the_browser_too():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); const ok = await window.bwUiDisplay.set('country_style', 'emoji'); return [ok, calls.length, window.bwUiDisplay.get('country_style')];",
        html=PAGE,
        answers=[{"body": {"status": "success", "state": {}}}],
    )
    assert result == [True, 1, "flag"]


ACE_PRE = r"""
const makeEditor = (theme) => { let t = theme; const set = []; return { getTheme: () => t, setTheme: (id) => { t = id; set.push(id); }, set }; };
const editor = makeEditor("ace/theme/cloud9_day");
const el = document.createElement("div"); el.className = "ace_editor"; el.env = { editor }; document.body.appendChild(el);
const loaded = new Set(["ace/theme/cloud9_day"]);
window.ace = { require: (id) => { if (!loaded.has(id)) throw new Error("not loaded " + id); return {}; } };
const aceTag = document.createElement("script"); aceTag.setAttribute("src", "http://bw.test/static/libs/ace/src-min/ace.js"); aceTag.setAttribute("nonce", "n0nce"); document.head.appendChild(aceTag);
const appended = [];
const realAppend = document.head.appendChild.bind(document.head);
const head = document.head; Object.defineProperty(head, "appendChild", { configurable: true, value: (node) => { if (node.src && node.src.includes("theme-")) { appended.push({ src: node.src, nonce: node.nonce }); loaded.add("ace/theme/cloud9_night"); setTimeout(() => node.onload && node.onload(), 0); return node; } return realAppend(node); } });
"""


@needs_dom
def test_a_dark_editor_choice_loads_the_theme_the_page_did_not_preload_and_applies_it():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); await window.bwUiDisplay.set('editor_theme', 'dark'); await tick(); await tick();"
        " return {sets: editor.set, appended, warn, mode: document.documentElement.getAttribute('data-editor'), n: document.querySelectorAll('.ace_editor').length, env: !!document.querySelector('.ace_editor').env};",
        html=PAGE,
        answers=[{"body": {"status": "success", "state": {}}}, {"body": {"status": "success", "saved": True}}],
        pre=ACE_PRE,
    )
    assert result["mode"] == "dark"
    assert result["sets"] == ["ace/theme/cloud9_night"]
    assert len(result["appended"]) == 1
    assert result["appended"][0]["src"].endswith("/static/libs/ace/src-min/theme-cloud9_night.js")
    assert result["appended"][0]["nonce"] == "n0nce", "Ace's own loader sends no nonce, the CSP would refuse it"


@needs_dom
def test_going_back_to_auto_gives_the_editor_back_to_the_page_theme():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); await window.bwUiDisplay.set('editor_theme', 'dark'); await tick(); await tick();"
        " await window.bwUiDisplay.set('editor_theme', 'auto'); await tick(); await tick(); return {sets: editor.set, theme: editor.getTheme()};",
        html=PAGE,
        answers=[{"body": {"status": "success", "state": {}}}, {"body": {"status": "success", "saved": True}}, {"body": {"status": "success", "saved": True}}],
        pre=ACE_PRE,
    )
    assert result["theme"] == "ace/theme/cloud9_day"
    assert result["sets"] == ["ace/theme/cloud9_night", "ace/theme/cloud9_day"]


@needs_dom
def test_an_auto_choice_never_touches_an_editor_the_page_themed_itself():
    result = run_js(
        [PREFERENCES_JS],
        "await tick(); await tick(); window.dispatchEvent(new window.Event('load')); await tick(); return editor.set;",
        html=PAGE,
        answers=[{"body": {"status": "success", "state": {"country_style": "flag", "editor_theme": "auto"}}}],
        pre=ACE_PRE,
    )
    assert result == []


# --- country-flag.js ---

SHEET_PRE = r"""
const sheets = [];
class CSSStyleSheet { replaceSync(text) { this.text = text; } }
window.CSSStyleSheet = CSSStyleSheet;
document.adoptedStyleSheets = [];
const sheetsOf = () => document.adoptedStyleSheets.map((s) => s.text);
"""


@needs_dom
def test_a_country_cell_carries_both_marks_and_one_stylesheet_picks_between_them():
    result = run_js(
        [COUNTRY_JS],
        "const html = window.BWCountryFlag.html('fr'); return {html, sheets: sheetsOf()};",
        pre=SHEET_PRE + "const CSSStyleSheetGlobal = CSSStyleSheet;",
    )
    html = result["html"]
    assert 'class="bw-cc-flag ' in html and "/static/img/flags/fr.svg" in html
    assert '<span class="bw-cc-code tag-chip muted me-1">FR</span>' in html
    assert 'data-country="FR"' in html
    (rules,) = result["sheets"]
    assert 'html[data-cc-style="code"] [data-country] .bw-cc-flag{display:none}' in rules
    assert 'html:not([data-cc-style="code"]) [data-country] .bw-cc-code{display:none}' in rules


@needs_dom
def test_a_missing_country_shows_a_dash_as_its_code():
    result = run_js([COUNTRY_JS], "return window.BWCountryFlag.html('unknown');", pre=SHEET_PRE)
    assert '<span class="bw-cc-code tag-chip muted me-1">—</span>' in result
    assert 'data-country="unknown"' in result


@needs_dom
def test_a_browser_without_constructed_stylesheets_still_renders_cells():
    result = run_js([COUNTRY_JS], "return window.BWCountryFlag.html('de');", pre="document.adoptedStyleSheets = undefined;")
    assert "bw-cc-code" in result


# --- recovery-code.js: masked codes (P4) ---

JQUERY = ROOT / "src/ui/app/static/libs/jquery/jquery.min.js"
RECOVERY_JS = Path(os.environ.get("BW_TEST_RECOVERY_JS") or STATIC_JS / "components" / "recovery-code.js")

RECOVERY_HTML = """<!doctype html><html><body>
<div id="rc" data-recovery-codes>
  <div class="recovery-code is-masked" data-code="aaaa-bbbb-cccc" aria-label="hidden">••••-••••-••••</div>
  <div class="recovery-code is-masked" data-code="dddd-eeee-ffff" aria-label="hidden">••••-••••-••••</div>
</div>
<button id="reveal" data-recovery-reveal="rc" aria-pressed="false" data-label-hidden="hidden" data-label-show="Show" data-label-hide="Hide"><i class="bx bx-show"></i><span>Show</span></button>
<button id="dl" data-recovery-download="rc" data-recovery-filename="codes.txt"></button>
<button id="copy" data-recovery-copy-target="rc"></button>
</body></html>"""

RECOVERY_PRE = r"""
const mod = { exports: {} };
new Function("module", "exports", "window", "document", fs.readFileSync(JQUERY, "utf8"))(mod, mod.exports, window, document);
const $ = window.$ = window.jQuery = mod.exports.fn ? mod.exports : mod.exports(window);
$.fn.tooltip = function () { return this; };
const blobs = [], clicks = [], written = [];
window.Blob = function (parts, opts) { blobs.push({ text: parts.join(""), type: opts.type }); };
window.URL = { createObjectURL: () => "blob:x", revokeObjectURL() {} };
const URL = window.URL, Blob = window.Blob;
const navigator = { clipboard: { writeText: (t) => { written.push(t); return Promise.resolve(); } } };
const realCreate = document.createElement.bind(document);
document.createElement = (tag) => { const el = realCreate(tag); if (tag === "a") Object.defineProperty(el, "click", { value: () => clicks.push(el.download) }); return el; };
const texts = () => Array.from(document.querySelectorAll(".recovery-code")).map((e) => e.textContent.trim());
const click = (id) => document.getElementById(id).dispatchEvent(new window.Event("click", { bubbles: true }));
"""


def run_recovery(call):
    spec = {
        "files": [str(RECOVERY_JS)],
        "html": RECOVERY_HTML,
        "call": call,
        "pre": "const fs = require('fs'); const JQUERY = " + json.dumps(str(JQUERY)) + ";\n" + RECOVERY_PRE,
    }
    done = run(["node", "-e", DRIVER, str(DOMINO), json.dumps(spec)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["error"] is None, out["error"]
    return out["result"]


@needs_dom
def test_show_reveals_every_code_and_hide_puts_the_dots_back():
    result = run_recovery(
        "const before = texts(); click('reveal'); const shown = texts(); const label = document.querySelector('#reveal span').textContent;"
        " const pressed = document.getElementById('reveal').getAttribute('aria-pressed'); click('reveal');"
        " return {before, shown, label, pressed, after: texts(), again: document.getElementById('reveal').getAttribute('aria-pressed')};"
    )
    assert result["before"] == ["••••-••••-••••"] * 2
    assert result["shown"] == ["aaaa-bbbb-cccc", "dddd-eeee-ffff"]
    assert (result["label"], result["pressed"]) == ("Hide", "true")
    assert result["after"] == result["before"] and result["again"] == "false"


@needs_dom
def test_download_writes_the_real_codes_even_while_they_are_masked():
    result = run_recovery("click('dl'); return {blobs, clicks};")
    assert result["blobs"] == [{"text": "aaaa-bbbb-cccc\ndddd-eeee-ffff\n", "type": "text/plain"}]
    assert result["clicks"] == ["codes.txt"]


@needs_dom
def test_copy_puts_the_real_codes_on_the_clipboard_not_the_dots():
    result = run_recovery("click('copy'); await tick(); return written;".replace("await tick();", "await new Promise((r) => setTimeout(r, 0));"))
    assert result == ["aaaa-bbbb-cccc\ndddd-eeee-ffff"]
