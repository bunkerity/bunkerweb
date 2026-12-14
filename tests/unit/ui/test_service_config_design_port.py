"""Services › Configuration, design port part A, lane P-SVC-CONFIG (wave 29).

Rows of `.cache/wave29-2026-12-14/report-DESIGN-SYNC2-A.md`:

- SC-1   Security mode switch in the header, saved through the compose form
- SC-5   details panel of a template layer
- SC-6   drag and drop on both ladders (the up and down buttons stay)
- SC-8a  attachments: the All view
- SC-8b  attachments: the Plugins view (enabled = attached, Detach = disable through the shelf)
- SC-9   redirects past eight rows: search, status filter, selection, bulk Detach, pager
- SC-10  upstream rows: the servers chip opens the pool's servers
- SC-14  Import and New service in the page head
- SC-15  the service mode row is compact inside the header card
- SC-16  searchable service picker with a Draft mark

The Jinja half renders the real partials. The DOM half runs the REAL `service-resources.js` over a ``domino`` document with the
vendored jQuery, on markup the real partials rendered, and reads the DOM back. It is skipped when node or ``domino`` is absent: point
``BW_TEST_DOMINO`` at a ``domino`` package. Skipped, it proves nothing: run it with the variable set.

``BW_SVC_UI_ROOT`` points the whole file at another copy of ``src/ui/app`` (used to run it against the unfixed files for the RED proof).
"""

import json
import os
import re
import sys
from pathlib import Path
from shutil import which
from subprocess import run

import pytest
from jinja2 import Environment, FileSystemLoader

REPO_ROOT = Path(__file__).resolve().parents[3]
APP = Path(os.environ.get("BW_SVC_UI_ROOT") or REPO_ROOT / "src" / "ui" / "app")
TEMPLATES = APP / "templates"
SCRIPT = APP / "static" / "js" / "pages" / "service-resources.js"
JQUERY = REPO_ROOT / "src" / "ui" / "app" / "static" / "libs" / "jquery" / "jquery.min.js"
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or REPO_ROOT / "node_modules" / "domino")
needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

sys.path.insert(0, str(REPO_ROOT / "src" / "ui"))
from app.utils import is_editable_method  # noqa: E402


# ---------------------------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------------------------
def _env():
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals["csrf_token"] = lambda: "test-csrf-token"
    env.globals["url_for"] = lambda endpoint, **kwargs: f"/{endpoint}/{kwargs.get('service', '')}".rstrip("/")
    env.globals["is_editable_method"] = is_editable_method
    env.globals["plugin_text"] = lambda plugin_id, key, fallback="": fallback
    env.globals["_"] = lambda key, **variables: _english(key, **variables)
    return env


_EN = None


def _english(key, **variables):
    global _EN
    if _EN is None:
        _EN = json.loads((REPO_ROOT / "src" / "ui" / "app" / "static" / "locales" / "en.json").read_text(encoding="utf-8"))
    node = _EN
    for part in key.split("."):
        node = node[part]
    return re.sub(r"{{(\w+)}}", lambda match: str(variables.get(match.group(1), "")), node)


FAMILIES = ("upstream", "certificate", "redirect", "workflow")


def _attachments(**items):
    return {family: {"items": items.get(family, []), "error": None} for family in FAMILIES}


def _band(part="attachments", attachments=None, **context):
    base = {
        "service_id": "app.example.com",
        "attachments": attachments or _attachments(),
        "attach_candidates": {},
        "templates": {
            "low": {"name": "Low", "settings": {"A": 1, "B": 2}},
            "high": {"name": "High", "settings": {"A": 1}},
            "api": {"name": "Api", "settings": {}},
        },
        "config": {"USE_TEMPLATE": {"value": "low high", "method": "ui"}},
        "band_part": part,
        "is_readonly": False,
    }
    base.update(context)
    return _env().get_template("models/service_resources_band.html").render(**base)


def _secmode(part, **context):
    base = {
        "service_id": "app.example.com",
        "plugins": {"general": {}},
        "is_readonly": False,
        "default_server": False,
        "service_header": {"security_mode": "block"},
        "config": {"SECURITY_MODE": {"value": "block", "method": "ui"}},
        "secmode_part": part,
    }
    base.update(context)
    return _env().get_template("models/service_secmode.html").render(**base)


# ---------------------------------------------------------------------------------------------
# SC-1: the Security mode switch
# ---------------------------------------------------------------------------------------------
def test_the_header_offers_detect_mode_to_a_service_that_blocks():
    button = _secmode("button")

    assert 'data-svcc-secmode="detect"' in button
    assert "Detect mode" in button
    assert 'data-bs-target="#modal-svcc-secmode"' in button
    assert "disabled" not in button


def test_the_header_offers_block_mode_to_a_service_in_detect():
    button = _secmode("button", service_header={"security_mode": "detect"}, config={"SECURITY_MODE": {"value": "detect", "method": "ui"}})

    assert 'data-svcc-secmode="block"' in button
    assert "Block mode" in button


def test_the_confirm_button_saves_through_the_compose_form_and_posts_this_service_only():
    modal = _secmode("modal")

    confirm = re.search(r"<button[^>]*\bid=\"svcc-secmode-confirm\"[^>]*>", modal).group(0)
    assert 'type="submit"' in confirm
    # A submit button's own name and value join the payload only when it is the submitter, so nothing stale can ride a later save.
    assert 'form="compose-form"' in confirm
    assert 'name="SECURITY_MODE"' in confirm and 'value="detect"' in confirm
    # No form, no input, no route of its own: the compose form's save path is the only one.
    assert "<form" not in modal
    assert 'type="hidden"' not in modal
    assert "for this service only" in modal


def test_the_modal_says_what_detect_does_and_that_the_page_is_saved_with_it():
    modal = _secmode("modal")

    assert "nothing is denied" in modal
    assert "Attacks are not stopped" in modal
    assert "any other unsaved change on it is saved too" in modal


@pytest.mark.parametrize(
    "context",
    [
        {"is_readonly": True},
        {"default_server": True},
        {"plugins": {}},
        {"service_id": ""},
    ],
    ids=["read-only", "reserved default server", "no compose form", "new service"],
)
def test_the_switch_is_not_offered_where_it_cannot_work(context):
    assert "svcc-secmode" not in _secmode("button", **context)
    assert "modal-svcc-secmode" not in _secmode("modal", **context)


def test_a_security_mode_owned_by_another_method_gets_a_disabled_button_that_says_why():
    button = _secmode("button", config={"SECURITY_MODE": {"value": "block", "method": "scheduler"}})

    assert "disabled" in button and "set by another method" in button
    assert "data-bs-toggle" not in button
    assert "modal-svcc-secmode" not in _secmode("modal", config={"SECURITY_MODE": {"value": "block", "method": "scheduler"}})


def test_a_security_mode_the_service_only_inherits_can_still_be_overridden():
    button = _secmode("button", config={"SECURITY_MODE": {"value": "block", "method": "scheduler", "global": True}})

    assert "data-bs-toggle" in button


def test_the_posted_security_mode_survives_the_scope_restore_and_nothing_else_moves():
    """The compose form owns the shelf keys only: a SECURITY_MODE it posts stays, every other stored value is restored."""
    from app.models.save_scope import restore_unowned_settings

    stored = {
        "SECURITY_MODE": {"value": "block", "method": "ui"},
        "USE_ANTIBOT": {"value": "yes", "method": "ui"},
        "SERVER_NAME": {"value": "app.example.com", "method": "ui"},
        "USE_GZIP": {"value": "yes", "method": "ui"},
    }
    posted = {"SECURITY_MODE": "detect", "SERVER_NAME": "app.example.com", "USE_ANTIBOT": "yes"}

    restored = restore_unowned_settings(posted, stored, scope={"USE_ANTIBOT"}, restore_skip={"SERVER_NAME"})

    assert restored["SECURITY_MODE"] == "detect"
    assert restored["USE_GZIP"] == "yes"
    assert restored["USE_ANTIBOT"] == "yes"


# ---------------------------------------------------------------------------------------------
# SC-16: the picker
# ---------------------------------------------------------------------------------------------
def _picker(**context):
    base = {"service_id": "b.example.com", "service_names": ["a.example.com", "b.example.com", "default-server"], "service_draft_names": ["a.example.com"]}
    base.update(context)
    return _env().get_template("models/service_picker.html").render(**base)


def test_the_picker_is_the_searchable_select_and_navigates_without_posting():
    html = _picker()

    assert "data-bw-select" in html and "data-select-option" in html
    assert 'id="svcc-pick-search"' in html, "no live search over a long list of services"
    value_input = re.search(r"<input[^>]*data-select-value[^>]*>", html).group(0)
    assert 'id="svcc-pick"' in value_input
    assert "name=" not in value_input, "a navigation control must not be a posted field"
    assert 'value="/services.services_service_page/b.example.com"' in value_input


def test_a_draft_service_is_marked_in_the_picker_and_an_online_one_is_not():
    html = _picker()

    a = re.search(r'data-value="/services.services_service_page/a.example.com".*?</button>', html, re.S).group(0)
    b = re.search(r'data-value="/services.services_service_page/b.example.com".*?</button>', html, re.S).group(0)
    assert "Draft" in a
    assert "Draft" not in b


# ---------------------------------------------------------------------------------------------
# SC-14 and SC-15: page head and service mode row (source level: the page extends dashboard.html)
# ---------------------------------------------------------------------------------------------
PAGE = (TEMPLATES / "service_settings.html").read_text(encoding="utf-8")


def test_the_page_head_links_to_the_import_dialog_and_the_create_flow():
    head = PAGE[PAGE.index("{% block page_head %}") : PAGE.index("{% endblock %}", PAGE.index("{% block page_head %}"))]

    assert "{{ url_for('services.services_page') }}?import=1" in head
    assert "url_for('services.services_service_page', service='new')" in head
    assert "not is_readonly" in head, "a read-only session cannot import or create"


def test_the_service_mode_row_is_one_compact_line_with_its_explanation_folded():
    card = PAGE[PAGE.index('id="service-mode-card"') :]
    card = card[: card.index("</details>", card.index("svcc-head-mode-help")) + 10]

    assert 'class="svcc-head-mode-row"' in card
    assert card.index("service-mode-btn") < card.index("<details"), "the action sits on the row, the explanation under it"
    assert "<details" in card and "service.config.mode_help" in card
    # Open only once the service is no longer standard.
    assert "{% if is_redirect_only %} open{% endif %}" in card


# ---------------------------------------------------------------------------------------------
# SC-8a and SC-8b: the All and Plugins views
# ---------------------------------------------------------------------------------------------
ATTACHED = _attachments(
    upstream=[
        {
            "id": "u1",
            "name": "pool-a",
            "protocol": "http",
            "servers": [{"host": "10.0.0.1:80", "weight": 3, "backup": False, "down": False}],
            "services": [{"service_id": "app.example.com", "match_path": "/api"}],
        }
    ],
    redirect=[{"id": "r1", "name": "old-site", "status_code": 301, "from_path": "/old", "to_url": "https://new.example.com/"}],
    certificate=[
        {
            "id": "c1",
            "name": "wild",
            "source": "letsencrypt",
            "valid_to": "2027-01-01T00:00:00",
            "status": "valid",
            "attachments": [{"service_id": "app.example.com", "is_primary": True}],
        }
    ],
    workflow=[{"id": "w1", "name": "flow", "rules_count": 4}],
)


def test_the_attachments_open_on_all_and_count_every_family():
    html = _band(attachments=ATTACHED)

    views = re.findall(r'data-svcc-att="(\w+)"', html)
    assert views == ["all", "upstream", "redirect", "certificate", "workflow", "plugin"]
    assert re.search(r'id="svcc-att-t-all"[^>]*>', html).group(0).count('aria-selected="true"') == 1
    assert '<span class="svcc-att-n" data-svcc-count="all">4</span>' in html


def test_the_all_view_lists_type_resource_details_and_detaches_through_the_family_handler():
    html = _band(attachments=ATTACHED)
    all_view = html[html.index('data-svcc-att-panel="all"') : html.index('resource-family" data-family="upstream"')]

    for kind in ("Upstream", "Redirect", "Certificate", "Workflow"):
        assert f"</i>{kind}</span>" in all_view
    assert "<code>/api</code>" in all_view
    assert "301 · /old → https://new.example.com/" in all_view
    assert "letsencrypt · expires 2027-01-01" in all_view
    assert "#1 · 4 rules" in all_view
    detach = re.findall(r"<button[^>]*detach-resource[^>]*>", all_view)
    assert len(detach) == 4
    assert 'data-family="upstream"' in detach[0] and 'data-resource-id="u1"' in detach[0]
    # The path of an upstream rides on the row, so the handler detaches that one path only.
    assert 'data-match-path="/api"' in all_view


def test_a_read_only_page_shows_the_all_view_without_a_detach_button():
    html = _band(attachments=ATTACHED, is_readonly=True)

    assert "detach-resource" not in html
    assert "pool-a" in html


def test_a_family_that_could_not_be_read_adds_nothing_to_all():
    attached = _attachments(redirect=[{"id": "r1", "name": "old-site", "status_code": 301}])
    attached["upstream"]["error"] = "boom"

    html = _band(attachments=attached)

    assert '<span class="svcc-att-n" data-svcc-count="all">1</span>' in html


def test_the_plugins_view_is_an_empty_shell_filled_from_the_shelf():
    html = _band(attachments=ATTACHED)
    view = html[html.index('data-svcc-att-panel="plugin"') : html.index('id="svcc-servers-modal"')]

    assert "data-svcc-plugin-body" in view and "data-svcc-plugin-unavailable" in view
    assert "attach-resource" not in view, "a plugin is enabled from its settings, not attached through the resource dialog"


# ---------------------------------------------------------------------------------------------
# SC-10, SC-9: servers chip and the redirects tools (markup)
# ---------------------------------------------------------------------------------------------
def test_the_servers_chip_carries_the_pool_servers_as_parseable_json():
    from html.parser import HTMLParser

    html = _band(attachments=ATTACHED)
    found = []

    class _P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if "svcc-servers-chip" in (attrs.get("class") or ""):
                found.append(attrs)

    _P().feed(html)

    assert len(found) == 1
    assert json.loads(found[0]["data-svcc-servers"]) == [{"host": "10.0.0.1:80", "weight": 3, "backup": False, "down": False}]
    assert found[0]["data-svcc-pool"] == "pool-a"


def test_a_pool_name_cannot_break_out_of_the_servers_attribute():
    attached = _attachments(
        upstream=[
            {
                "id": "u1",
                "name": "x",
                "servers": [{"host": "a'><script>alert(1)</script>", "weight": 1}],
                "services": [{"service_id": "app.example.com", "match_path": "/"}],
            }
        ]
    )

    html = _band(attachments=attached)

    assert "<script>alert(1)</script>" not in html


def _redirects(n):
    return _attachments(
        redirect=[
            {"id": f"r{i}", "name": f"redir-{i}", "status_code": 301 if i % 2 else 302, "from_path": f"/p{i}", "to_url": f"https://t.example.com/{i}"}
            for i in range(n)
        ]
    )


def test_eight_redirects_keep_the_plain_table_and_nine_get_the_tools():
    assert "data-svcc-rd-tools" not in _band(attachments=_redirects(8))
    nine = _band(attachments=_redirects(9))
    assert "data-svcc-rd-tools" in nine and "data-svcc-rd-q" in nine and "data-svcc-rd-pager" in nine
    assert nine.count("data-svcc-rd-sel=") == 9
    assert re.search(r'<option value="301">301</option>', nine) and re.search(r'<option value="302">302</option>', nine)


def test_the_redirect_selection_and_bulk_detach_are_not_offered_read_only():
    html = _band(attachments=_redirects(12), is_readonly=True)

    assert "data-svcc-rd-q" in html, "search still helps a reader"
    assert "data-svcc-rd-sel" not in html and "data-svcc-rd-bulk" not in html and "data-svcc-rd-all" not in html


# ---------------------------------------------------------------------------------------------
# SC-5 and SC-6: the template ladder markup
# ---------------------------------------------------------------------------------------------
def test_each_layer_row_has_a_grip_and_a_details_button_and_the_panel_sits_beside_the_ladder():
    html = _band("template")

    assert html.count("data-svcc-grip") == 2
    assert html.count("layer-details") == 2
    assert 'id="svcc-template-canvas"' in html and 'id="svcc-template-drawer"' in html
    assert html.index('id="service-template-layers"') < html.index('id="svcc-template-drawer"')
    drawer = re.search(r"<aside[^>]*svcc-template-drawer[^>]*>", html).group(0)
    assert "hidden" in drawer and 'role="region"' in drawer


# ---------------------------------------------------------------------------------------------
# The route: bulk detach and the draft names
# ---------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def services_route():
    import importlib.util
    from types import ModuleType
    from unittest.mock import Mock, patch

    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DATA = Mock()
    dependencies.CORE_PLUGINS_PATH = REPO_ROOT / "src" / "common" / "core"
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    name = "app.routes._services_test_svc_config"
    spec = importlib.util.spec_from_file_location(name, APP / "routes" / "services.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, name: module}):
        spec.loader.exec_module(module)
        yield module


def test_the_draft_names_are_the_services_the_list_reports_as_drafts(services_route):
    rows = [{"id": "b", "is_draft": True}, {"id": "a", "is_draft": True}, {"id": "c", "is_draft": False}, "junk", {"is_draft": True}]

    assert services_route.draft_service_names(rows) == ["a", "b"]
    assert services_route.draft_service_names(None) == []


def test_a_bulk_detach_detaches_every_selected_redirect_and_stops_at_the_first_refusal(services_route, monkeypatch):
    from unittest.mock import Mock

    from flask import Flask

    client = Mock()
    client.readonly = False
    monkeypatch.setattr(services_route, "API_CLIENT", client)
    monkeypatch.setattr(services_route, "is_readonly_request", lambda api_readonly: api_readonly)
    monkeypatch.setattr(services_route, "translated", lambda key, **variables: f"[{key}]")
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    app.add_url_rule("/services/<string:service>", view_func=lambda service: service, endpoint="services.services_service_page")
    app.add_url_rule("/services/<string:service>/resources/detach", view_func=services_route.services_resource_detach.__wrapped__, methods=["POST"])

    with app.test_client() as web:
        response = web.post("/services/app.example.com/resources/detach", data={"family": "redirect", "resource_id": ["r1", "r2", "r3"]})

    assert response.status_code == 302
    assert [call.args for call in client.detach_redirect.call_args_list] == [("r1", "app.example.com"), ("r2", "app.example.com"), ("r3", "app.example.com")]


def test_a_single_detach_still_posts_one_resource(services_route, monkeypatch):
    from unittest.mock import Mock

    from flask import Flask

    client = Mock()
    client.readonly = False
    monkeypatch.setattr(services_route, "API_CLIENT", client)
    monkeypatch.setattr(services_route, "is_readonly_request", lambda api_readonly: api_readonly)
    monkeypatch.setattr(services_route, "translated", lambda key, **variables: None)
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    app.add_url_rule("/services/<string:service>", view_func=lambda service: service, endpoint="services.services_service_page")
    app.add_url_rule("/services/<string:service>/resources/detach", view_func=services_route.services_resource_detach.__wrapped__, methods=["POST"])

    with app.test_client() as web:
        web.post("/services/app.example.com/resources/detach", data={"family": "upstream", "resource_id": "u1", "match_path": "/api"})

    client.detach_upstream.assert_called_once_with("u1", "app.example.com", match_path="/api")


# ---------------------------------------------------------------------------------------------
# The DOM half: the real service-resources.js over domino
# ---------------------------------------------------------------------------------------------
DRIVER = r"""
const fs = require("fs");
const [scriptPath, jqueryPath, dominoPath, specPath] = process.argv.slice(2);
const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
const domino = require(dominoPath);
const win = domino.createWindow("<!doctype html><html><body>" + spec.html + "</body></html>");
const mod = { exports: {} };
new Function("module", "exports", "window", "document", fs.readFileSync(jqueryPath, "utf8"))(mod, mod.exports, win, win.document);
const $ = mod.exports.fn ? mod.exports : mod.exports(win);
const modals = [];
const bootstrap = { Modal: function (el) { this.show = () => modals.push(el.id); } };
const confirms = [];
win.confirm = (message) => { confirms.push(message); return spec.confirm !== false; };
const submitted = [];
// jQuery's trigger("submit") reaches the native submit(): record the form instead.
win.HTMLFormElement.prototype.requestSubmit = function () { submitted.push(this); };
$(win.document).on("submit", "form", function (event) { submitted.push(this); event.preventDefault(); });
const errors = [];
(async () => {
  try {
    new Function("window", "document", "$", "jQuery", "bootstrap", fs.readFileSync(scriptPath, "utf8"))(win, win.document, $, $, bootstrap);
    await new Promise((resolve) => setTimeout(resolve, 5));
    $.ready();
    await new Promise((resolve) => setTimeout(resolve, 5));
    const fire = (el, type, init) => {
      const event = new win.Event(type, Object.assign({ bubbles: true, cancelable: true }, init || {}));
      Object.assign(event, (init && init.props) || {});
      el.dispatchEvent(event);
      return event;
    };
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    const result = await new AsyncFunction("$", "win", "document", "fire", "modals", "confirms", "submitted", spec.steps)($, win, win.document, fire, modals, confirms, submitted);
    process.stdout.write(JSON.stringify({ error: null, result }));
  } catch (e) {
    process.stdout.write(JSON.stringify({ error: String((e && e.stack) || e) }));
  }
})();
"""


def _run(tmp_path, html, steps, confirm=True):
    driver = tmp_path / "driver.cjs"
    driver.write_text(DRIVER, encoding="utf-8")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"html": html, "steps": steps, "confirm": confirm}), encoding="utf-8")
    done = run(["node", str(driver), str(SCRIPT), str(JQUERY), str(DOMINO), str(spec)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["error"] is None, out["error"]
    return out["result"]


def _template_page(templates="low high api"):
    """The real template part, with the single USE_TEMPLATE input the compose shelf emits."""
    config = {"USE_TEMPLATE": {"value": templates, "method": "ui"}}
    overlaps = {"low": {"high": 2, "api": 1}, "high": {"low": 2, "api": 3}, "api": {"low": 1, "high": 3}}
    html = _band("template", config=config, template_overlaps=overlaps)
    return '<form id="compose-form"><input type="hidden" name="USE_TEMPLATE" value="' + templates + '"></form>' + html


def _stub_rects():
    """domino has no layout: every item reports a 100px box stacked from the top, so the pointer's half is decided by clientY."""
    return """
      const rects = (root, selector) => [...root.querySelectorAll(selector)].forEach((el, i) => {
        el.getBoundingClientRect = () => ({ top: i * 100, height: 100, left: 0, width: 100 });
      });
    """


def _drag(select_item, grip_of, target_index, lower):
    """Steps that drag one row onto another through the real event sequence of a browser."""
    return f"""
      {_stub_rects()}
      const items = () => [...document.querySelectorAll({json.dumps(select_item)})];
      const grip = items()[{grip_of}].querySelector('[data-svcc-grip]');
      fire(grip, 'pointerdown');
      const armed = items()[{grip_of}].getAttribute('draggable');
      const dt = {{ setData() {{}}, effectAllowed: '' }};
      fire(items()[{grip_of}], 'dragstart', {{ props: {{ dataTransfer: dt }} }});
      rects(document, {json.dumps(select_item)});
      fire(items()[{target_index}], 'dragover', {{ props: {{ clientY: {target_index} * 100 + {80 if lower else 20} }} }});
      fire(items()[{target_index}], 'drop', {{ props: {{ dataTransfer: dt }} }});
      fire(items()[0], 'dragend');
    """


@needs_dom
def test_dragging_a_layer_by_its_grip_reorders_the_layers_and_writes_the_list_once(tmp_path):
    steps = _drag("#service-template-layer-list > li", 0, 2, True) + """
      return { armed, value: document.querySelector('[name="USE_TEMPLATE"]').value,
               ids: [...document.querySelectorAll('#service-template-layer-list > li')].map((li) => li.getAttribute('data-id')),
               dirty: !document.getElementById('service-template-pending').classList.contains('d-none'),
               leftover: document.querySelectorAll('[draggable], .is-dropafter, .is-dropbefore, .is-dragging').length };
    """

    out = _run(tmp_path, _template_page(), steps)

    assert out["armed"] == "true"
    assert out["ids"] == ["high", "api", "low"] and out["value"] == "high api low"
    assert out["dirty"] is True
    assert out["leftover"] == 0, "the drag marks must not outlive the drop"


@needs_dom
def test_dropping_on_the_upper_half_puts_the_layer_before_the_target(tmp_path):
    steps = _drag("#service-template-layer-list > li", 2, 0, False) + """
      return { value: document.querySelector('[name="USE_TEMPLATE"]').value };
    """

    assert _run(tmp_path, _template_page(), steps)["value"] == "api low high"


@needs_dom
def test_a_press_that_is_not_on_the_grip_never_arms_a_drag(tmp_path):
    steps = """
      const li = document.querySelector('#service-template-layer-list > li');
      fire(li.querySelector('.svcc-node-name'), 'pointerdown');
      fire(li.querySelector('.layer-up'), 'pointerdown');
      const dt = { setData() {} };
      fire(li, 'dragstart', { props: { dataTransfer: dt } });
      fire(document.querySelectorAll('#service-template-layer-list > li')[1], 'drop', { props: { dataTransfer: dt } });
      return { draggable: li.getAttribute('draggable'), value: document.querySelector('[name="USE_TEMPLATE"]').value };
    """

    out = _run(tmp_path, _template_page(), steps)

    assert out["draggable"] is None and out["value"] == "low high api"


@needs_dom
def test_the_up_and_down_buttons_still_work_beside_the_grip(tmp_path):
    steps = """
      document.querySelectorAll('#service-template-layer-list > li')[1].querySelector('.layer-down').click();
      return { value: document.querySelector('[name="USE_TEMPLATE"]').value };
    """

    assert _run(tmp_path, _template_page(), steps)["value"] == "low api high"


@needs_dom
def test_the_details_button_opens_the_panel_of_that_layer_with_its_overlaps(tmp_path):
    steps = """
      const rows = () => [...document.querySelectorAll('#service-template-layer-list > li')];
      rows()[0].querySelector('.layer-details').click();
      const drawer = document.getElementById('svcc-template-drawer');
      const text = drawer.textContent.replace(/\\s+/g, ' ');
      return { hidden: drawer.hidden, open: document.getElementById('svcc-template-canvas').classList.contains('is-open'),
               expanded: rows()[0].querySelector('.layer-details').getAttribute('aria-expanded'),
               selected: rows().map((li) => li.classList.contains('is-selected')), text,
               rows: [...drawer.querySelectorAll('.svcc-ov-table tbody tr')].map((tr) => Array.prototype.slice.call(tr.children).map((td) => td.textContent.replace(/\\s+/g, ' ').trim()).join('|')) };
    """

    out = _run(tmp_path, _template_page(), steps)

    assert out["hidden"] is False and out["open"] is True and out["expanded"] == "true"
    assert out["selected"] == [True, False, False]
    assert "1 of 3" in out["text"] and "First, right after the plugin defaults" in out["text"]
    # `low` shares 2 settings with `high` and 1 with `api`, and both are later layers: both win over it.
    assert "set again by High security, API" in out["text"]
    assert out["rows"] == ["2 High security|2|High security", "3 API|1|API"]
    assert "Shares no setting with an earlier layer" in out["text"]


@needs_dom
def test_the_last_layer_wins_over_the_ones_it_shares_settings_with(tmp_path):
    steps = """
      const rows = [...document.querySelectorAll('#service-template-layer-list > li')];
      rows[2].querySelector('.layer-details').click();
      const text = document.getElementById('svcc-template-drawer').textContent.replace(/\\s+/g, ' ');
      return { text, rows: [...document.querySelectorAll('#svcc-template-drawer .svcc-ov-table tbody tr')].map((tr) => Array.prototype.slice.call(tr.children).map((td) => td.textContent.replace(/\\s+/g, ' ').trim()).join('|')) };
    """

    out = _run(tmp_path, _template_page(), steps)

    assert "After High security" in out["text"] and "Nothing: no later layer sets the same settings" in out["text"]
    assert "Low security, High security, on the settings they share" in out["text"]
    assert out["rows"] == ["1 Low security|1|This layer", "2 High security|3|This layer"]


@needs_dom
def test_the_panel_follows_its_layer_when_it_moves_and_closes_with_it_and_by_the_close_button_or_escape(tmp_path):
    steps = """
      const rows = () => [...document.querySelectorAll('#service-template-layer-list > li')];
      const drawer = document.getElementById('svcc-template-drawer');
      rows()[1].querySelector('.layer-details').click();
      rows()[1].querySelector('.layer-up').click();
      const afterMove = rows().map((li) => li.classList.contains('is-selected'));
      const heading = drawer.querySelector('.svcc-drawer-title').textContent;
      drawer.querySelector('.layer-close').click();
      const afterClose = { hidden: drawer.hidden, focus: document.activeElement === rows()[0].querySelector('.layer-details') };
      rows()[2].querySelector('.layer-details').click();
      rows()[2].querySelector('.layer-remove').click();
      const afterRemove = { hidden: drawer.hidden, open: document.getElementById('svcc-template-canvas').classList.contains('is-open') };
      rows()[0].querySelector('.layer-details').click();
      fire(drawer, 'keydown', { props: { key: 'Escape' } });
      return { afterMove, heading, afterClose, afterRemove, afterEscape: drawer.hidden };
    """

    out = _run(tmp_path, _template_page(), steps)

    assert out["afterMove"] == [True, False, False] and out["heading"] == "High security"
    assert out["afterClose"]["hidden"] is True
    assert out["afterRemove"] == {"hidden": True, "open": False}
    assert out["afterEscape"] is True


@needs_dom
def test_dragging_the_open_layer_keeps_the_panel_on_it(tmp_path):
    steps = (
        """
      const rowsNow = () => [...document.querySelectorAll('#service-template-layer-list > li')];
      rowsNow()[0].querySelector('.layer-details').click();
    """
        + _drag("#service-template-layer-list > li", 0, 2, True)
        + """
      return { selected: rowsNow().map((li) => li.classList.contains('is-selected')), heading: document.querySelector('#svcc-template-drawer .svcc-drawer-title').textContent };
    """
    )

    out = _run(tmp_path, _template_page(), steps)

    assert out["selected"] == [False, False, True] and out["heading"] == "Low security"


@needs_dom
def test_a_repeated_layer_is_told_apart_by_position_in_the_panel(tmp_path):
    steps = """
      const rows = [...document.querySelectorAll('#service-template-layer-list > li')];
      rows[1].querySelector('.layer-details').click();
      return { selected: [...document.querySelectorAll('#service-template-layer-list > li')].map((li) => li.classList.contains('is-selected')) };
    """

    assert _run(tmp_path, _template_page("low low high"), steps)["selected"] == [False, True, False]


ORDER_PAGE = """
<form id="compose-form"></form>
<div id="svcc-order" data-readonly="no">
  <select id="svcc-order-phase"><option value="PLUGINS_ORDER_ACCESS" data-sub="x">Access</option></select>
  <button id="svcc-order-default" type="button"></button>
  <button data-svcc-undo="order" type="button" disabled></button><button data-svcc-reset="order" type="button" disabled></button>
  <button data-svcc-save="order" type="submit" disabled></button>
  <span id="svcc-order-pending" class="d-none"></span><span data-svcc-dirty="order" class="d-none"></span>
  <code id="svcc-order-key"></code><span id="svcc-order-source"></span><small id="svcc-order-sub"></small>
  <div id="svcc-order-locked" class="d-none"></div>
  <ul id="svcc-order-ladder"></ul><div id="svcc-order-inputs"></div>
  <script type="application/json" id="svcc-order-data">__DATA__</script>
</div>
"""


def _order_page(value, default, locked=False):
    candidates = [{"id": name, "name": name.title(), "description": "", "active": True} for name in ("alpha", "beta", "gamma", "delta")]
    data = [{"key": "PLUGINS_ORDER_ACCESS", "phase": "access", "value": value, "default": default, "locked": locked, "candidates": candidates}]
    return ORDER_PAGE.replace("__DATA__", json.dumps(data))


@needs_dom
def test_dragging_a_plugin_in_the_execution_order_changes_the_order_like_the_buttons_do(tmp_path):
    steps = _drag("#svcc-order-ladder > li.svcc-node:not(.is-unordered)", 0, 2, True) + """
      const input = document.querySelector('#svcc-order-inputs input');
      return { name: input && input.name, value: input && input.value, form: input && input.getAttribute('form'),
               unorderedGrips: document.querySelectorAll('#svcc-order-ladder li.is-unordered [data-svcc-grip]').length,
               orderedGrips: document.querySelectorAll('#svcc-order-ladder li.svcc-node:not(.is-unordered) [data-svcc-grip]').length,
               undo: !document.querySelector('[data-svcc-undo="order"]').disabled };
    """

    out = _run(tmp_path, _order_page(["alpha", "beta", "gamma"], ["alpha", "beta", "gamma"]), steps)

    assert out["name"] == "PLUGINS_ORDER_ACCESS" and out["value"] == "beta gamma alpha" and out["form"] == "compose-form"
    assert out["unorderedGrips"] == 0, "a plugin that holds no place in the setting is not draggable"
    assert out["orderedGrips"] == 3
    assert out["undo"] is True


@needs_dom
def test_a_locked_execution_order_has_no_grip(tmp_path):
    steps = "return { grips: document.querySelectorAll('#svcc-order-ladder [data-svcc-grip]').length };"

    assert _run(tmp_path, _order_page(["alpha", "beta"], ["alpha", "beta"], locked=True), steps)["grips"] == 0


# --- plugins as attachments -------------------------------------------------------------------
def _shelf(*rows):
    out = ['<form id="compose-form"><div id="compose-shelf">']
    for plugin, name, kind, checked in rows:
        switch = (
            f'<input type="checkbox" class="shelf-switch" name="USE_{plugin.upper()}" value="yes"{" checked" if checked else ""}>' if kind == "switch" else ""
        )
        out.append(
            f'<div data-shelf-row data-plugin="{plugin}" data-shelf-kind="{kind}" data-shelf-on="{"true" if checked or kind == "always" else "false"}">'
            f'<span class="shelf-glyph"><i class="bx bx-diamond"></i></span><span class="shelf-name">{name}</span>{switch}'
            f'<a class="shelf-chevron" href="/services/app.example.com/plugins/{plugin}"></a></div>'
        )
    out.append("</div></form>")
    return "".join(out)


SHELF = _shelf(
    ("antibot", "Antibot", "switch", True),
    ("badbehavior", "Bad behavior", "switch", False),
    ("general", "General", "always", False),
    ("limit", "Limit", "switch", True),
)


@needs_dom
def test_the_plugins_view_lists_the_plugins_enabled_on_the_service_with_a_link_and_a_detach(tmp_path):
    steps = """
      const rows = [...document.querySelectorAll('[data-svcc-plugin-body] tr')];
      return { names: rows.map((tr) => tr.children[1].textContent),
               states: rows.map((tr) => tr.children[2].textContent),
               hrefs: rows.map((tr) => (tr.querySelector('a') || {}).href || null),
               detach: rows.map((tr) => !!tr.querySelector('[data-svcc-plugin]')),
               count: document.querySelector('[data-svcc-count="plugin"]').textContent,
               tableHidden: document.querySelector('[data-svcc-plugin-table]').classList.contains('d-none'),
               emptyHidden: document.querySelector('[data-svcc-plugin-empty]').classList.contains('d-none') };
    """

    out = _run(tmp_path, SHELF + _band(attachments=ATTACHED), steps)

    assert out["names"] == ["Antibot", "General", "Limit"], "a plugin that is off is not attached"
    assert out["states"] == ["Enabled", "Enabled", "Enabled"]
    assert out["hrefs"][0].endswith("/services/app.example.com/plugins/antibot")
    assert out["detach"] == [True, False, True], "an always-on plugin has a settings link and no Detach"
    assert out["count"] == "3" and out["tableHidden"] is False and out["emptyHidden"] is True


@needs_dom
def test_the_all_view_gets_the_enabled_plugins_as_rows_and_a_total(tmp_path):
    steps = """
      return { types: [...document.querySelectorAll('[data-svcc-all-body] tr')].map((tr) => tr.children[0].textContent.trim()),
               total: document.querySelector('[data-svcc-count="all"]').textContent };
    """

    out = _run(tmp_path, SHELF + _band(attachments=ATTACHED), steps)

    assert out["types"] == ["Upstream", "Redirect", "Certificate", "Workflow", "Plugin", "Plugin", "Plugin"]
    assert out["total"] == "7"


@needs_dom
def test_a_plugin_switched_off_on_the_shelf_but_not_saved_leaves_the_view_when_it_is_read_again(tmp_path):
    steps = """
      const box = document.querySelector('[data-plugin="antibot"] .shelf-switch');
      box.checked = false;
      document.getElementById('svcc-att-t-plugin').click();
      return { names: [...document.querySelectorAll('[data-svcc-plugin-body] tr')].map((tr) => tr.children[1].textContent) };
    """

    assert _run(tmp_path, SHELF + _band(), steps)["names"] == ["General", "Limit"]


@needs_dom
def test_detaching_a_plugin_unticks_its_shelf_switch_and_submits_the_compose_form_after_a_confirmation(tmp_path):
    steps = """
      document.getElementById('svcc-att-t-plugin').click();
      let changed = 0;
      const box = document.querySelector('[data-plugin="limit"] .shelf-switch');
      box.addEventListener('change', () => { changed += 1; });
      document.querySelector('[data-svcc-plugin="limit"]').click();
      return { checked: box.checked, changed, confirms, submitted: submitted.map((f) => f.id) };
    """

    out = _run(tmp_path, SHELF + _band(), steps)

    assert out["checked"] is False and out["changed"] == 1
    assert out["submitted"] == ["compose-form"]
    assert out["confirms"] == ["Disable Limit on app.example.com? The page is saved with it, with any other unsaved change."]


@needs_dom
def test_a_refused_confirmation_changes_nothing(tmp_path):
    steps = """
      document.querySelector('[data-svcc-plugin="limit"]').click();
      return { checked: document.querySelector('[data-plugin="limit"] .shelf-switch').checked, submitted: submitted.length };
    """

    out = _run(tmp_path, SHELF + _band(), steps, confirm=False)

    assert out == {"checked": True, "submitted": 0}


@needs_dom
def test_without_a_compose_form_the_plugins_view_says_so_and_the_page_still_works(tmp_path):
    steps = """
      return { unavailable: !document.querySelector('[data-svcc-plugin-unavailable]').classList.contains('d-none'),
               all: document.querySelector('[data-svcc-count="all"]').textContent };
    """

    out = _run(tmp_path, _band(attachments=ATTACHED), steps)

    assert out == {"unavailable": True, "all": "4"}


# --- servers chip ------------------------------------------------------------------------------
@needs_dom
def test_the_servers_chip_fills_the_dialog_with_host_weight_and_role_as_text(tmp_path):
    attached = _attachments(
        upstream=[
            {
                "id": "u1",
                "name": "pool-a",
                "servers": [
                    {"host": "10.0.0.1:80", "weight": 3, "backup": False, "down": False},
                    {"host": "<img src=x onerror=1>", "weight": 1, "backup": True, "down": False},
                    {"host": "10.0.0.3:80", "weight": 1, "backup": False, "down": True},
                ],
                "services": [{"service_id": "app.example.com", "match_path": "/"}],
            }
        ]
    )
    steps = """
      document.querySelector('.svcc-servers-chip').click();
      return { modals, title: document.getElementById('svcc-servers-title').textContent,
               rows: [...document.querySelectorAll('#svcc-servers-body tr')].map((tr) => Array.prototype.slice.call(tr.children).map((td) => td.textContent)),
               injected: document.querySelectorAll('#svcc-servers-body img').length };
    """

    out = _run(tmp_path, _band(attachments=attached), steps)

    assert out["modals"] == ["svcc-servers-modal"] and out["title"] == "Servers of pool-a"
    assert out["rows"] == [["10.0.0.1:80", "3", "Active"], ["<img src=x onerror=1>", "1", "Backup"], ["10.0.0.3:80", "1", "Down"]]
    assert out["injected"] == 0


# --- redirects ---------------------------------------------------------------------------------
@needs_dom
def test_the_redirect_search_the_filter_and_the_pager_show_some_rows(tmp_path):
    steps = """
      const panel = document.querySelector('[data-svcc-att-panel="redirect"]');
      const visible = () => [...panel.querySelectorAll('tbody tr')].filter((tr) => !tr.hidden).map((tr) => tr.getAttribute('data-resource-id'));
      const first = visible();
      const pager = () => panel.querySelector('[data-svcc-rd-pager]');
      const pagerText = pager().textContent.replace(/\\s+/g, ' ').trim();
      panel.querySelector('[data-svcc-rd-page="2"]').click();
      const second = visible();
      const q = panel.querySelector('[data-svcc-rd-q]');
      q.value = 'REDIR-1'; fire(q, 'input');
      const searched = visible();
      q.value = ''; fire(q, 'input');
      const code = panel.querySelector('[data-svcc-rd-code]');
      code.value = '302'; fire(code, 'change');
      const filtered = visible();
      q.value = 'nothing like it'; fire(q, 'input');
      return { first, pagerText, second, searched, filtered, none: !panel.querySelector('[data-svcc-rd-none]').classList.contains('d-none'),
               tableHidden: panel.querySelector('.table-responsive').classList.contains('d-none'), pagerHidden: pager().classList.contains('d-none') };
    """

    out = _run(tmp_path, _band(attachments=_redirects(14)), steps)

    assert out["first"] == [f"r{i}" for i in range(10)]
    assert out["pagerText"] == "Page 1 of 2"
    assert out["second"] == [f"r{i}" for i in range(10, 14)]
    assert out["searched"] == ["r1", "r10", "r11", "r12", "r13"]
    assert out["filtered"] == ["r0", "r2", "r4", "r6", "r8", "r10", "r12"]
    assert out["none"] is True and out["tableHidden"] is True and out["pagerHidden"] is True


@needs_dom
def test_the_selection_counts_the_bulk_button_and_select_all_takes_only_what_the_filter_shows(tmp_path):
    steps = """
      const panel = document.querySelector('[data-svcc-att-panel="redirect"]');
      const bulk = panel.querySelector('[data-svcc-rd-bulk]');
      const initial = { disabled: bulk.disabled, label: bulk.textContent.trim() };
      const code = panel.querySelector('[data-svcc-rd-code]');
      code.value = '301'; fire(code, 'change');
      const all = panel.querySelector('[data-svcc-rd-all]');
      all.checked = true; fire(all, 'change');
      const withAll = { disabled: bulk.disabled, label: bulk.textContent.trim(),
                         checked: [...panel.querySelectorAll('[data-svcc-rd-sel]')].filter((x) => x.checked).map((x) => x.getAttribute('data-svcc-rd-sel')) };
      all.checked = false; fire(all, 'change');
      return { initial, withAll, cleared: bulk.disabled };
    """

    out = _run(tmp_path, _band(attachments=_redirects(12)), steps)

    assert out["initial"] == {"disabled": True, "label": "Detach selected (0)"}
    assert out["withAll"]["label"] == "Detach selected (6)"
    assert out["withAll"]["checked"] == ["r1", "r3", "r5", "r7", "r9", "r11"], "rows hidden by the status filter are not selected"
    assert out["cleared"] is True


@needs_dom
def test_bulk_detach_posts_one_form_with_every_selected_id_after_a_confirmation(tmp_path):
    steps = """
      const panel = document.querySelector('[data-svcc-att-panel="redirect"]');
      for (const id of ['r2', 'r4']) { const box = panel.querySelector('[data-svcc-rd-sel="' + id + '"]'); box.checked = true; fire(box, 'change'); }
      panel.querySelector('[data-svcc-rd-bulk]').click();
      const form = submitted[0];
      return { confirms, count: submitted.length,
               fields: form ? Array.prototype.slice.call(form.querySelectorAll('input')).map((i) => [i.name, i.value]) : null };
    """

    out = _run(tmp_path, _band(attachments=_redirects(12)) + '<input id="csrf_token" value="tok">', steps)

    assert out["confirms"] == ["Detach the selected redirects (2) from app.example.com?"]
    assert out["count"] == 1
    assert out["fields"] == [["csrf_token", "tok"], ["family", "redirect"], ["resource_id", "r2"], ["resource_id", "r4"]]


@needs_dom
def test_eight_redirects_get_no_tools_and_every_row_stays_visible(tmp_path):
    steps = """
      return { tools: document.querySelectorAll('[data-svcc-rd-tools]').length,
               hidden: [...document.querySelectorAll('[data-svcc-att-panel="redirect"] tbody tr')].filter((tr) => tr.hidden).length };
    """

    assert _run(tmp_path, _band(attachments=_redirects(8)), steps) == {"tools": 0, "hidden": 0}


@needs_dom
def test_the_view_switch_opens_on_all_and_moves_with_the_arrow_keys(tmp_path):
    steps = """
      const active = () => [...document.querySelectorAll('[data-svcc-att]')].filter((b) => b.getAttribute('aria-selected') === 'true').map((b) => b.getAttribute('data-svcc-att'));
      const panels = () => [...document.querySelectorAll('[data-svcc-att-panel]')].filter((p) => !p.hidden).map((p) => p.getAttribute('data-svcc-att-panel'));
      const start = [active(), panels()];
      fire(document.getElementById('svcc-att-t-all'), 'keydown', { props: { key: 'ArrowRight' } });
      const next = [active(), panels()];
      fire(document.getElementById('svcc-att-t-upstream'), 'keydown', { props: { key: 'ArrowLeft' } });
      return { start, next, back: active() };
    """

    out = _run(tmp_path, _band(attachments=ATTACHED), steps)

    assert out["start"] == [["all"], ["all"]]
    assert out["next"] == [["upstream"], ["upstream"]]
    assert out["back"] == ["all"]


# --- services.js: Import lands on the list with its dialog open ---------------------------------
@needs_dom
def test_the_services_list_opens_its_import_dialog_when_it_is_reached_with_import_1(tmp_path):
    source = (APP / "static" / "js" / "pages" / "services.js").read_text(encoding="utf-8")
    chunk = source[source.index("// A service page's Import button lands here") : source.index("$.fn.dataTable.ext.buttons.convert_services")]

    assert 'new URLSearchParams(window.location.search).get("import") === "1"' in chunk
    assert '$("#services-import-btn").trigger("click")' in chunk


def test_the_page_scripts_pass_the_syntax_check():
    if which("node") is None:
        pytest.skip("node is required")
    for path in (SCRIPT, APP / "static" / "js" / "pages" / "services.js"):
        done = run(["node", "--check", str(path)], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
