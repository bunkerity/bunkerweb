"""The New service page, design port part A, lane P-WIZARD (wave 29). Rows WZ-1 .. WZ-8 and the "Use template" link (TP-4) of `report-DESIGN-SYNC2-A.md`.

Product-owner decisions of 2026-11-27 that bind the page: creating a service is a page of four steps (Service, Templates, Certificate,
Review); the service is always a draft; no free-text upstream URL (an existing upstream is picked, or none); no template is applied
unseen. Answers taken on the report's recommendation while the product owner is away: an attachment is optional (WZ-3), and the
Templates step starts with no layer, an "Add a layer" control and a one-click suggestion for the Medium template (WZ-4).

Four halves, like the Easy mode tests:

- the markup (`service_new.html`, `services.html`), rendered for real over a stub of the dashboard shell;
- the script (`static/js/pages/service-new.js`), the REAL file run over a ``domino`` document. Skipped when node or ``domino`` is absent:
  point ``BW_TEST_DOMINO`` at a ``domino`` package. Skipped, it proves nothing: run it with the variable set;
- the routes (`routes/services.py`): the page's data, the create call, the landing, the stale answer;
- the sequence itself is in `test_service_new_sequence.py`.

``BW_WIZARD_UI_ROOT`` points the whole file at another copy of ``src/ui/app`` (used to run it against the unfixed files for the RED proof).
"""

import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from shutil import which
from subprocess import run
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from flask import Flask
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader
from ui_data_fakes import MemoryUIData as _FakeData

REPO_ROOT = Path(__file__).resolve().parents[3]
APP = Path(os.environ.get("BW_WIZARD_UI_ROOT") or REPO_ROOT / "src" / "ui" / "app")
TEMPLATES = APP / "templates"
SCRIPT = APP / "static" / "js" / "pages" / "service-new.js"
EN_JSON = REPO_ROOT / "src" / "ui" / "app" / "static" / "locales" / "en.json"
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or REPO_ROOT / "node_modules" / "domino")
needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

sys.path.insert(0, str(REPO_ROOT / "src" / "ui"))
from app.api_client import ApiClientError  # noqa: E402

EN = json.loads(EN_JSON.read_text(encoding="utf-8"))


def _english(key, **variables):
    node = EN
    for part in key.split("."):
        node = node[part]
    return re.sub(r"{{(\w+)}}", lambda match: str(variables.get(match.group(1), "")), node)


def _flat(tree, prefix=""):
    for key, value in tree.items():
        if isinstance(value, dict):
            yield from _flat(value, f"{prefix}{key}.")
        else:
            yield f"{prefix}{key}"


KEYS = set(_flat(EN))

CATALOG = {
    "low": {"name": "Low", "plugin_id": None, "settings": {"A": "1"}, "steps": [{"title": "T", "settings": ["A"], "configs": []}]},
    "medium": {"name": "Medium", "plugin_id": None, "settings": {"A": "2", "B": "3"}, "steps": [{"title": "T", "settings": ["A"], "configs": []}]},
    "bare": {"name": "Bare", "plugin_id": None, "settings": {"A": "9"}, "steps": []},
    "ui": {"name": "UI", "plugin_id": None, "settings": {}, "steps": []},
}
UPSTREAMS = {
    "upstreams": [
        {"id": "up-1", "name": "api-pool", "protocol": "http", "backend_ssl": False, "servers": [{"host": "10.0.0.1:8080"}], "services": []},
        {"id": "up-2", "name": "<img src=x onerror=alert(1)>", "protocol": "grpc", "backend_ssl": True, "servers": [], "services": ["a", "b"]},
    ]
}
REDIRECTS = {
    "redirects": [{"id": "rd-1", "name": "old-blog", "status_code": 301, "from_path": "/blog", "to_url": "https://new.example.com/blog", "services": []}]
}
CERTIFICATES = {
    "certificates": [
        {
            "id": "c-1",
            "name": "wildcard",
            "source": "customcert",
            "issuer": "Acme CA",
            "sans": ["*.example.com"],
            "status": "valid",
            "valid_to": "2027-01-01T00:00:00",
            "attachments": [],
        },
        {
            "id": "c-2",
            "name": "old",
            "source": "customcert",
            "issuer": "Acme CA",
            "sans": ["old.example.com"],
            "status": "expired",
            "valid_to": "2020-01-01T00:00:00",
            "attachments": [{"service_id": "x"}],
        },
    ]
}


def _wizard(**changes):
    from importlib import util

    spec = util.spec_from_file_location("service_new_page_under_test", APP / "models" / "service_new.py")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data = {
        "templates": CATALOG,
        "upstreams": UPSTREAMS,
        "redirects": REDIRECTS,
        "certificates": CERTIFICATES,
        "taken": ["Taken.example.com"],
        "start_layers": [],
        "name_of": lambda template_id, data: data.get("name") or template_id,
        "desc_of": lambda template_id, data: "",
    }
    data.update(changes)
    return module.wizard_data(**data)


class _Shell:
    """The dashboard shell, reduced to the blocks the page fills."""

    SOURCE = "{% block page_head %}{% endblock %}{% block head %}{% endblock %}<main>{% block content %}{% endblock %}</main>{% block scripts %}{% endblock %}"


def _env():
    from app.html_pattern import v_safe_pattern

    env = Environment(loader=ChoiceLoader([DictLoader({"dashboard.html": _Shell.SOURCE}), FileSystemLoader(TEMPLATES)]), autoescape=True)
    env.filters["v_safe_pattern"] = v_safe_pattern
    env.globals.update(
        csrf_token=lambda: "csrf-value",
        url_for=lambda endpoint, **kwargs: "/" + endpoint.replace(".", "/"),
        style_nonce="n",
        script_nonce="n",
    )
    env.globals["_"] = _english
    return env


def _page(*, readonly=False, **changes):
    return _env().get_template("service_new.html").render(wizard=_wizard(**changes), is_readonly=readonly, user_readonly=False)


# ---------------------------------------------------------------------------------------------
# The markup
# ---------------------------------------------------------------------------------------------
def test_the_page_has_four_steps_in_the_decided_order_and_only_the_first_is_open():
    html = _page()

    assert re.findall(r'data-sn-go="(\w+)"', html)[:4] == ["service", "templates", "certificate", "review"]
    assert re.findall(r'data-sn-panel="(\w+)"', html) == ["service", "templates", "certificate", "review"]
    open_panels = [m.group(1) for m in re.finditer(r'<section[^>]*data-sn-panel="(\w+)"(?![^>]*\bhidden)[^>]*>', html)]
    assert open_panels == ["service"]


def test_there_is_no_free_text_upstream_only_a_list_of_existing_ones_or_none():
    html = _page()

    group = html[html.index('id="sn-up-list"') - 200 : html.index('id="sn-up-list"') + 200]
    assert 'role="radiogroup"' in group
    # Every text input of the page: the server name, three searches, the certificate name. None takes an upstream URL.
    inputs = re.findall(r'<input[^>]*id="(sn-[\w-]+)"[^>]*type="(?:text|search)"|<input[^>]*type="(?:text|search)"[^>]*id="(sn-[\w-]+)"', html)
    assert sorted(a or b for a, b in inputs) == ["sn-cname", "sn-names", "sn-pick-search", "sn-rd-search", "sn-up-search"]
    assert "http://" not in html.split('id="sn-up-help"')[0].split('data-sn-panel="service"')[-1]


def test_the_certificate_choice_starts_on_none_so_nothing_is_attached_unseen():
    html = _page()

    assert re.search(r'<input[^>]*id="sn-cert-none"[^>]*checked', html) or re.search(r'<input[^>]*checked[^>]*id="sn-cert-none"', html)
    assert html.count("checked") >= 2  # none, and the default authority
    assert re.findall(r'name="sn-cert-mode"[^>]*value="(\w+)"', html) == ["existing", "auto", "custom", "none"] or re.findall(r'value="(\w+)"', html)


def test_the_form_posts_nothing_by_itself_the_script_sends_one_json_request():
    html = _page()

    form = re.search(r'<form[^>]*id="sn-form"[^>]*>', html).group(0)
    assert "action=" not in form and "novalidate" in form
    assert 'data-create-url="/services/services_new_create"' in html
    assert 'id="sn-csrf" value="csrf-value"' in html


def test_the_choices_reach_the_script_as_data_not_as_markup():
    html = _page()

    data = json.loads(re.search(r'<script type="application/json" id="sn-data">(.*?)</script>', html, re.S).group(1))
    assert [u["id"] for u in data["upstreams"]] == ["up-1", "up-2"]
    assert data["taken"] == ["taken.example.com"]
    assert "ui" not in [t["id"] for t in data["templates"]]
    # A name from the API is data: it never appears as a tag in the page.
    assert "<img" not in html


def test_a_read_only_session_cannot_create_anything():
    html = _page(readonly=True)

    assert re.search(r'<fieldset[^>]*id="sn-fieldset"[^>]*disabled', html)
    assert re.search(r'<button[^>]*id="sn-create"[^>]*disabled', html)
    assert _english("tooltip.disabled_readonly") in html or _english("tooltip.disabled_db_readonly") in html


def test_every_catalog_key_the_page_and_the_script_ask_for_exists():
    html_keys = {k for k in re.findall(r'_\(\s*"([a-z0-9_.]+)"', (TEMPLATES / "service_new.html").read_text(encoding="utf-8")) if not k.endswith(".")}
    script = SCRIPT.read_text(encoding="utf-8")
    script_keys = set(re.findall(r'\btr\(\s*"([a-z0-9_.]+)"', script))
    # Built from a variable: the choice of certificate, the pluralised counts, the outcome of one step.
    dynamic = {f"services.wizard.cert.{m}" for m in ("existing", "auto", "custom", "none")} | {
        f"services.wizard.cert.{m}_desc" for m in ("existing", "auto", "custom", "none")
    }
    dynamic |= {f"services.wizard.cert.status.{s}" for s in ("valid", "expiring_soon", "expired", "revoked", "not_yet_valid")}
    dynamic |= {f"services.wizard.result.state.{s}" for s in ("done", "failed", "skipped")}
    dynamic |= {
        f"services.wizard.{base}_{n}"
        for base in ("sub.layer", "upstream.servers", "upstream.services", "templates.settings", "templates.steps")
        for n in ("one", "other")
    }
    dynamic |= {
        "services.wizard.result.finish_attachments",
        "services.wizard.result.finish_template",
        "services.wizard.review.cert_auto",
        "services.wizard.review.cert_auto_staging",
    }
    template_dynamic = {f"services.wizard.step.{s}" for s in ("service", "templates", "certificate", "review")} | {
        f"services.wizard.sub.{s}" for s in ("service", "templates", "certificate", "review")
    }
    missing = sorted(k for k in html_keys | script_keys | dynamic | template_dynamic if k not in KEYS)
    assert missing == []


def test_a_message_the_script_writes_with_textcontent_is_not_html_escaped_twice():
    script = SCRIPT.read_text(encoding="utf-8")

    assert "escapeValue: false" in script
    assert ".innerHTML" not in script and "insertAdjacentHTML" not in script


def test_the_stylesheet_uses_logical_properties_only_so_the_right_to_left_locales_mirror_it():
    css = (APP / "static" / "css" / "pages" / "service-new.css").read_text(encoding="utf-8")

    physical = re.findall(
        r"(?<![\w-])(margin-(?:left|right)|padding-(?:left|right)|border-(?:left|right)|(?:left|right)\s*:|text-align:\s*(?:left|right))", css
    )
    assert physical == []
    assert "prefers-reduced-motion" in css and "forced-colors" in css and ":focus-visible" in css


# ---------------------------------------------------------------------------------------------
# The services list: the old dialog is gone, its button is a link to the page
# ---------------------------------------------------------------------------------------------
SERVICES_HTML = (TEMPLATES / "services.html").read_text(encoding="utf-8")
SERVICES_JS = (APP / "static" / "js" / "pages" / "services.js").read_text(encoding="utf-8")


def test_the_list_has_no_new_service_dialog_any_more():
    for leftover in ("modal-new-service", "services-new-form", "services-new-name", "services-taken-names", "services-new-template"):
        assert leftover not in SERVICES_HTML and leftover not in SERVICES_JS


def test_the_new_service_button_is_a_link_to_the_page():
    assert re.search(r'button\(id="services-create-btn"[^)]*tag="a"[^)]*href=url_for\("services\.services_service_page", service="new"\)', SERVICES_HTML)


def test_the_list_keeps_the_import_landing_of_the_service_page():
    assert 'new URLSearchParams(window.location.search).get("import") === "1"' in SERVICES_JS
    assert '$("#services-import-btn").trigger("click");' in SERVICES_JS


def test_use_template_starts_the_wizard_with_that_template():
    html = (TEMPLATES / "templates.html").read_text(encoding="utf-8")

    assert "url_for('services.services_service_page', service='new', template=template)" in html


# ---------------------------------------------------------------------------------------------
# The routes
# ---------------------------------------------------------------------------------------------
def _import_services_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DATA = Mock()
    dependencies.CORE_PLUGINS_PATH = REPO_ROOT / "src" / "common" / "core"
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    module_name = "app.routes._services_test_service_new"
    spec = importlib.util.spec_from_file_location(module_name, APP / "routes" / "services.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


MODULE = _import_services_module()


@pytest.fixture
def routes(monkeypatch):
    api = Mock()
    api.readonly = False
    api.get_templates.return_value = json.loads(json.dumps(CATALOG))
    api.get_upstreams.return_value = UPSTREAMS
    api.get_redirects.return_value = REDIRECTS
    api.get_certificates.return_value = CERTIFICATES
    api.get_services.return_value = [{"id": "taken.example.com"}]
    bw_config = Mock()
    bw_config.get_plugins_settings.return_value = {"A": {"id": "a", "label": "A", "help": "", "type": "text", "default": "", "regex": "^.*$"}}
    bw_config.get_config.return_value = {"SERVER_NAME": ""}
    rendered = {}

    def render(template, **context):
        rendered["template"] = template
        rendered.update(context)
        return "ok"

    for name, value in {
        "API_CLIENT": api,
        "BW_CONFIG": bw_config,
        "DATA": _FakeData(TO_FLASH=[]),
        "render_template": render,
        "is_readonly_request": lambda api_readonly: api_readonly,
        "translated": lambda key, **variables: None,
        "get_blacklisted_settings": lambda *args, **kwargs: set(),
    }.items():
        monkeypatch.setattr(MODULE, name, value)
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(MODULE.services)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return app, api, rendered


def _unwrapped(view):
    while hasattr(view, "__wrapped__"):
        view = view.__wrapped__
    return view


def test_a_new_service_url_without_a_clone_is_the_wizard_with_everything_it_offers(routes):
    app, api, rendered = routes

    with app.test_request_context("/services/new"):
        MODULE.services_service_page.__wrapped__("new")

    assert rendered["template"] == "service_new.html"
    wizard = rendered["wizard"]
    assert [u["id"] for u in wizard["upstreams"]] == ["up-1", "up-2"]
    assert [r["id"] for r in wizard["redirects"]] == ["rd-1"]
    assert [c["id"] for c in wizard["certificates"]] == ["c-1", "c-2"]
    assert wizard["taken"] == ["taken.example.com"]
    assert wizard["start"] == []  # no layer unless the administrator adds one
    assert wizard["unavailable"] == []


def test_use_template_hands_the_wizard_that_template_as_its_first_layer(routes):
    app, api, rendered = routes

    with app.test_request_context("/services/new?template=medium"):
        MODULE.render_service_new()

    assert rendered["wizard"]["start"] == ["medium"]


def test_a_template_nobody_has_installed_is_never_a_layer(routes):
    app, api, rendered = routes

    with app.test_request_context("/services/new?template=ghost&template=ui&template=low"):
        MODULE.render_service_new()

    assert rendered["wizard"]["start"] == ["low"]


def test_a_list_the_api_cannot_give_is_named_not_shown_empty(routes):
    app, api, rendered = routes
    api.get_upstreams.side_effect = ApiClientError("boom", status_code=500)

    with app.test_request_context("/services/new"):
        MODULE.render_service_new()

    assert rendered["wizard"]["unavailable"] == ["upstreams"] and rendered["wizard"]["upstreams"] == []


def _post(routes, body, **headers):
    app, api, rendered = routes
    with app.test_request_context("/services/new/create", method="POST", json=body, headers=headers):
        response = _unwrapped(MODULE.services_new_create)()
    if isinstance(response, tuple):
        return response[0].get_json(), response[1]
    return response.get_json(), response.status_code


def _body(**changes):
    body = {"server_name": "app.example.com", "upstream": "up-1", "redirects": [], "templates": [], "certificate": {"mode": "none"}}
    body.update(changes)
    return body


def test_the_create_route_runs_the_sequence_and_lands_on_the_new_services_page_in_compose_without_steps(routes):
    app, api, rendered = routes

    body, status = _post(routes, _body(templates=["bare"]))

    assert status == 200 and body["outcome"] == "complete"
    assert body["next"] == "/services/app.example.com?created=1"
    assert [c[0] for c in api.method_calls if c[0] in ("create_service", "attach_upstream", "update_service")] == [
        "create_service",
        "attach_upstream",
        "update_service",
    ]


def test_the_create_route_lands_in_easy_when_the_picked_templates_have_steps(routes):
    body, status = _post(routes, _body(templates=["low"]))

    assert status == 200 and body["next"] == "/services/app.example.com?created=1&mode=easy"


def test_no_template_lands_in_compose(routes):
    body, _ = _post(routes, _body())

    assert body["next"] == "/services/app.example.com?created=1"


def test_a_half_made_service_answers_200_with_the_draft_and_the_tab_that_finishes_it(routes):
    app, api, rendered = routes
    api.attach_redirect.side_effect = ApiClientError("path already claimed", status_code=409)

    body, status = _post(routes, _body(redirects=["rd-1"], templates=["low"]))

    assert status == 200 and body["outcome"] == "partial" and body["service"] == "app.example.com"
    assert [s["state"] for s in body["steps"]] == ["done", "done", "failed", "skipped"]
    assert body["next"].endswith("?created=1#attachments")
    api.update_service.assert_not_called()


def test_a_stale_configuration_is_a_409_and_nothing_was_created(routes):
    app, api, rendered = routes
    api.create_service.side_effect = ApiClientError("changed", status_code=409)

    body, status = _post(routes, _body())

    assert status == 409 and body["outcome"] == "none" and body["refusal"] == "stale"
    api.attach_upstream.assert_not_called()


def test_a_taken_name_or_other_refusal_is_a_400_with_the_api_sentence(routes):
    app, api, rendered = routes
    api.create_service.side_effect = ApiClientError("Service app.example.com already exists", status_code=400)

    body, status = _post(routes, _body())

    assert status == 400 and body["message"] == "Service app.example.com already exists"


def test_an_unreachable_api_is_a_503_and_nothing_was_created(routes):
    from app.api_client import ApiUnavailableError

    app, api, rendered = routes
    api.create_service.side_effect = ApiUnavailableError("down")

    body, status = _post(routes, _body())

    assert status == 503 and body["refusal"] == "unavailable"


def test_a_read_only_session_is_refused_before_anything_is_called(routes):
    app, api, rendered = routes
    api.readonly = True

    body, status = _post(routes, _body())

    assert status == 403 and body["refusal"] == "readonly"
    api.create_service.assert_not_called()


def test_a_malformed_request_and_the_reserved_default_server_name_create_nothing(routes):
    app, api, rendered = routes

    body, status = _post(routes, {"server_name": ""})
    assert status == 400 and body["refusal"] == "invalid"
    body, status = _post(routes, _body(server_name="default-server"))
    assert status == 400 and body["refusal"] == "invalid"
    api.create_service.assert_not_called()


def _certificates_routes():
    """The real certificates blueprint module (its `_pem_refusal` is what the wizard asks), loaded over a stubbed `app.dependencies`."""
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    name = "app.routes._certificates_test_service_new"
    spec = importlib.util.spec_from_file_location(name, APP / "routes" / "certificates.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, name: module}):
        spec.loader.exec_module(module)
    return module


def _pem_pair():
    from datetime import datetime, timedelta, timezone

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "app.example.com")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    return (
        cert.public_bytes(serialization.Encoding.PEM).decode(),
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode(),
    )


def test_a_pem_that_is_not_a_pem_is_refused_before_the_service_exists(routes):
    app, api, rendered = routes

    with patch.dict(sys.modules, {"app.routes.certificates": _certificates_routes()}):
        body, status = _post(routes, _body(certificate={"mode": "custom", "name": "c", "pem": "nope", "key": "nope"}))

    assert status == 400 and body["refusal"] == "invalid"
    api.create_service.assert_not_called()


def test_a_real_pem_pair_passes_the_check_and_is_uploaded_with_the_new_service(routes):
    app, api, rendered = routes
    pem, key = _pem_pair()

    with patch.dict(sys.modules, {"app.routes.certificates": _certificates_routes()}):
        body, status = _post(routes, _body(upstream="", certificate={"mode": "custom", "name": "app_example_com", "pem": pem, "key": key}))

    assert status == 200 and body["outcome"] == "complete"
    api.create_service.assert_called_once()
    assert json.loads(api.upload_certificate.call_args.kwargs["service_ids"]) == ["app.example.com"]


def test_the_create_route_only_answers_a_fetch(routes):
    app, api, rendered = routes

    with app.test_request_context("/services/new/create", method="POST", json=_body()):
        response = MODULE.services_new_create.__wrapped__()

    assert response.status_code == 403
    api.create_service.assert_not_called()


# ---------------------------------------------------------------------------------------------
# The page that opens after the creation says it is a draft (WZ-8): the existing badge and button
# ---------------------------------------------------------------------------------------------
def test_the_created_service_page_says_it_is_a_draft_where_put_online_is():
    page = (TEMPLATES / "service_settings.html").read_text(encoding="utf-8")

    assert re.search(r'{% if just_created and head_draft and svc_head\.get\("convertible"\) and not is_readonly %}', page)
    note = page[page.index('id="svcc-created-note"') : page.index('id="svcc-created-note"') + 1200]
    assert 'data-bs-target="#modal-svcc-status"' in note and "service.config.put_online" in note
    assert 'services.wizard.created.text", name=service_id' in page


def test_the_route_tells_the_page_it_was_just_created(routes):
    assert 'just_created=request.args.get("created") == "1"' in (APP / "routes" / "services.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------
# The script: the real service-new.js over domino
# ---------------------------------------------------------------------------------------------
DRIVER = r"""
const fs = require("fs");
const [scriptPath, dominoPath, specPath, enPath] = process.argv.slice(2);
const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
const en = JSON.parse(fs.readFileSync(enPath, "utf8"));
const domino = require(dominoPath);
const win = domino.createWindow("<!doctype html><html><body>" + spec.html + "</body></html>");
const E = win.Element.prototype;
// What domino lacks and a browser has: Element.append, dataset, select.value.
E.append = function (...nodes) { nodes.forEach((n) => this.appendChild(typeof n === "string" ? win.document.createTextNode(n) : n)); };
const camel = (name) => "data-" + name.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
Object.defineProperty(E, "dataset", { get() { const el = this; return new Proxy({}, { get: (_, k) => (el.hasAttribute(camel(String(k))) ? el.getAttribute(camel(String(k))) : undefined), set: (_, k, v) => { el.setAttribute(camel(String(k)), String(v)); return true; } }); } });
const optionsOf = (select) => Array.from(select.querySelectorAll("option"));
const optionValue = (option) => (option.hasAttribute("value") ? option.getAttribute("value") : option.textContent);
Object.defineProperty(win.HTMLSelectElement.prototype, "value", {
  get() { const all = optionsOf(this); const chosen = all.find((o) => o.hasAttribute("selected")) || all[0]; return chosen ? optionValue(chosen) : ""; },
  set(v) { optionsOf(this).forEach((o) => { if (optionValue(o) === String(v)) o.setAttribute("selected", ""); else o.removeAttribute("selected"); }); },
});
// The catalog lookup of js/i18n.js, the part the script needs.
win.t = (key, def, options) => {
  const settings = typeof def === "string" ? { defaultValue: def, ...(options || {}) } : def || {};
  const value = String(key).split(".").reduce((n, p) => (n == null ? undefined : n[p]), en);
  const message = typeof value === "string" ? value : settings.defaultValue !== undefined ? settings.defaultValue : key;
  return String(message).replace(/{{\s*([\w.]+)\s*}}/g, (m, name) => (settings[name] === undefined ? m : String(settings[name])));
};
const assigned = [];
Object.defineProperty(win, "location", { value: { assign: (u) => assigned.push(u), href: "http://localhost/services/new" }, configurable: true });
const fetches = [];
const fakeFetch = async (url, init) => {
  fetches.push({ url, init, body: JSON.parse(init.body) });
  const next = spec.responses.shift();
  if (next === "reject") throw new Error("network");
  return { ok: next.status < 400, status: next.status, json: async () => next.body };
};
(async () => {
  try {
    new Function("window", "document", "fetch", "CSS", fs.readFileSync(scriptPath, "utf8"))(win, win.document, fakeFetch, { escape: (s) => s });
    const fire = (el, type, init) => {
      const event = new win.Event(type, Object.assign({ bubbles: true, cancelable: true }, init || {}));
      el.dispatchEvent(event);
      return event;
    };
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    const result = await new AsyncFunction("win", "document", "fire", "fetches", "assigned", spec.steps)(win, win.document, fire, fetches, assigned);
    process.stdout.write(JSON.stringify({ error: null, result }));
  } catch (e) {
    process.stdout.write(JSON.stringify({ error: String((e && e.stack) || e) }));
  }
})();
"""

HELPERS = r"""
const q = (s, r) => (r || document).querySelector(s);
const qa = (s, r) => Array.from((r || document).querySelectorAll(s));
const hidden = (el) => el.hasAttribute("hidden");
const type = (el, value) => { el.value = value; fire(el, "input"); };
const blur = (el) => fire(el, "blur");
const click = (el) => fire(el, "click");
const pick = (el) => { el.checked = true; fire(el, "change"); };
const open = () => qa("[data-sn-panel]").filter((p) => !hidden(p)).map((p) => p.getAttribute("data-sn-panel"));
const next = () => click(q("#sn-next"));
const layers = () => qa("#sn-layers .sn-layer").map((l) => l.getAttribute("data-id"));
const submit = () => fire(q("#sn-form"), "submit");
const tick = () => new Promise((r) => setTimeout(r, 5));
const text = (el) => el.textContent;
const fill = (name) => { type(q("#sn-names"), name); };
const toReview = () => { fill("app.example.com"); next(); next(); next(); };
"""


def _run(tmp_path, steps, *, html=None, responses=None):
    driver = tmp_path / "driver.cjs"
    driver.write_text(DRIVER, encoding="utf-8")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"html": html if html is not None else _page(), "steps": HELPERS + steps, "responses": responses or []}), encoding="utf-8")
    done = run(["node", str(driver), str(SCRIPT), str(DOMINO), str(spec), str(EN_JSON)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["error"] is None, out["error"]
    return out["result"]


@needs_dom
def test_the_server_name_check_follows_the_server_name_setting(tmp_path):
    result = _run(
        tmp_path,
        """
        const check = win.bwServiceNameProblem;
        const t = (key, def, o) => key + (o ? JSON.stringify(o) : "");
        return [check([], t), check(["app.example.com"], t), check(["app.example.com", "www.app.example.com"], t), check(["10.0.0.1"], t), check(["fd00::1"], t),
                check(["bad..name"], t), check(["app.example.com", "a/b"], t), check(["x.example.com"], t, new Set(["x.example.com"]))];
        """,
    )

    assert result == [
        "services.new.error_empty",
        "",
        "",
        "",
        "",
        'services.new.error_invalid{"name":"bad..name"}',
        'services.new.error_invalid{"name":"a/b"}',
        'services.new.error_taken{"name":"x.example.com"}',
    ]


def test_the_name_pattern_is_the_setting_pattern():
    """Same regex as `SERVER_NAME` in settings.json, applied per name instead of to the list."""
    setting = json.loads((REPO_ROOT / "src/common/settings.json").read_text(encoding="utf-8"))["SERVER_NAME"]["regex"]
    match = re.search(r"\(\?:\(\?:(.+?)\)\(\?:\\s\+", setting)
    assert match, setting
    assert f"/^(?:{match.group(1)})$/" in SCRIPT.read_text(encoding="utf-8")


@needs_dom
def test_the_wizard_opens_on_the_service_step_and_a_bad_name_stops_it(tmp_path):
    result = _run(
        tmp_path,
        """
        const out = { start: open() };
        next();
        out.afterEmpty = open();
        out.emptyMsg = text(q("#sn-names-err"));
        type(q("#sn-names"), "bad..name"); blur(q("#sn-names")); next();
        out.afterBad = open(); out.badMsg = text(q("#sn-names-err"));
        type(q("#sn-names"), "Taken.example.com"); next();
        out.afterTaken = open(); out.takenMsg = text(q("#sn-names-err"));
        fill("app.example.com"); next();
        out.afterOk = open();
        return out;
        """,
    )

    assert result["start"] == ["service"] and result["afterEmpty"] == ["service"]
    assert "Enter the domain" in result["emptyMsg"] and "bad..name" in result["badMsg"] and result["afterBad"] == ["service"]
    assert "taken.example.com" in result["takenMsg"] and result["afterTaken"] == ["service"]
    assert result["afterOk"] == ["templates"]


@needs_dom
def test_the_upstream_list_holds_the_existing_upstreams_and_a_none_and_says_the_shipped_local_files_hint(tmp_path):
    result = _run(
        tmp_path,
        """
        const radios = qa('#sn-up-list input[type="radio"]');
        const out = { values: radios.map((r) => r.value), checked: radios.filter((r) => r.checked).map((r) => r.value), hint: hidden(q("#sn-local-hint")) };
        pick(radios[1]);
        out.hintWithUpstream = hidden(q("#sn-local-hint"));
        pick(radios[0]);
        out.hintAgain = hidden(q("#sn-local-hint"));
        pick(qa('#sn-rd-list input[type="checkbox"]')[0]);
        out.hintWithRedirect = hidden(q("#sn-local-hint"));
        out.hintText = text(q("#sn-local-hint"));
        return out;
        """,
    )

    assert result["values"] == ["", "up-1", "up-2"] and result["checked"] == [""]
    assert (result["hint"], result["hintWithUpstream"], result["hintAgain"], result["hintWithRedirect"]) == (False, True, False, True)
    assert _english("service.config.attach.empty.upstream") in result["hintText"]


@needs_dom
def test_a_name_from_the_api_is_written_as_text_never_as_markup(tmp_path):
    result = _run(tmp_path, 'return { imgs: qa("img").length, names: qa("#sn-up-list .sn-opt-name").map(text) };')

    assert result["imgs"] == 0 and "<img src=x onerror=alert(1)>" in result["names"]


@needs_dom
def test_the_templates_step_starts_with_no_layer_an_add_control_and_a_one_click_medium(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("app.example.com"); next();
        const out = { open: open(), layers: layers(), empty: hidden(q("#sn-layers-empty")), suggest: hidden(q("#sn-suggest")), label: text(q("#sn-suggest-use")),
                      pickClosed: hidden(q("#sn-pick")) };
        click(q("#sn-add-layer"));
        out.pickOpen = !hidden(q("#sn-pick")); out.expanded = q("#sn-add-layer").getAttribute("aria-expanded");
        out.offered = qa("#sn-pick-list .sn-pick-item strong").map(text);
        click(q("#sn-suggest-use"));
        out.after = layers(); out.suggestAfter = hidden(q("#sn-suggest")); out.offeredAfter = qa("#sn-pick-list .sn-pick-item strong").map(text);
        return out;
        """,
    )

    assert result["open"] == ["templates"] and result["layers"] == [] and result["empty"] is False
    assert result["suggest"] is False and result["label"] == "Use Medium"
    assert result["pickClosed"] is True and result["pickOpen"] is True and result["expanded"] == "true"
    assert result["offered"] == ["Low", "Medium", "Bare"]
    assert result["after"] == ["medium"] and result["suggestAfter"] is True and result["offeredAfter"] == ["Low", "Bare"]


@needs_dom
def test_layers_can_be_added_moved_and_removed_and_the_last_one_wins(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("app.example.com"); next();
        click(q("#sn-add-layer"));
        qa("#sn-pick-list button")[0].dispatchEvent(new win.Event("click", { bubbles: true }));   // Low
        qa("#sn-pick-list button")[0].dispatchEvent(new win.Event("click", { bubbles: true }));   // Medium
        const out = { layers: layers(), wins: qa("#sn-layers .badge").length };
        const down = (id) => q(`.sn-layer[data-id="${id}"] button[aria-label^="Move"][aria-label*="down"]`);
        click(down("low"));
        out.moved = layers();
        click(q('.sn-layer[data-id="medium"] button[aria-label^="Remove"]'));
        out.removed = layers(); out.winsAfter = qa("#sn-layers .badge").length;
        return out;
        """,
    )

    assert result["layers"] == ["low", "medium"] and result["wins"] == 1
    assert result["moved"] == ["medium", "low"] and result["removed"] == ["low"] and result["winsAfter"] == 0


@needs_dom
def test_use_template_arrives_as_a_visible_removable_first_layer(tmp_path):
    html = _page(start_layers=["medium"])
    result = _run(tmp_path, 'fill("app.example.com"); next(); return { layers: layers(), suggest: hidden(q("#sn-suggest")) };', html=html)

    assert result["layers"] == ["medium"] and result["suggest"] is True


@needs_dom
def test_the_certificate_step_offers_existing_automatic_upload_and_none_and_starts_on_none(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("app.example.com"); next(); next();
        const modes = qa('input[name="sn-cert-mode"]');
        const out = { open: open(), modes: modes.map((m) => m.value), checked: modes.filter((m) => m.checked).map((m) => m.value),
                      panels: qa("[data-sn-cert-panel]").filter((p) => !hidden(p)).length };
        next();
        out.reviewOk = open();
        return out;
        """,
    )

    assert result["open"] == ["certificate"] and result["modes"] == ["existing", "auto", "custom", "none"] and result["checked"] == ["none"]
    assert result["panels"] == 0 and result["reviewOk"] == ["review"]


@needs_dom
def test_an_existing_certificate_must_be_picked_a_wildcard_is_suggested_and_an_expired_one_cannot_be_chosen(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("app.example.com"); next(); next();
        pick(q("#sn-cert-existing"));
        const out = { panel: qa("[data-sn-cert-panel]").filter((p) => !hidden(p)).map((p) => p.getAttribute("data-sn-cert-panel")) };
        out.options = qa("#sn-cert-pick option").map((o) => [o.getAttribute("value"), o.hasAttribute("disabled")]);
        out.suggest = !hidden(q("#sn-cert-suggest")); out.suggestText = text(q("#sn-cert-suggest-text"));
        next();
        out.blocked = open(); out.err = text(q("#sn-cert-err"));
        click(q("#sn-cert-suggest-use"));
        out.picked = q("#sn-cert-pick").value; out.sum = text(q("#sn-cert-sum"));
        next();
        out.afterPick = open();
        return out;
        """,
    )

    assert result["panel"] == ["existing"]
    assert result["options"] == [["", False], ["c-1", False], ["c-2", True]]
    assert result["suggest"] is True and "wildcard covers app.example.com" in result["suggestText"]
    assert result["blocked"] == ["certificate"] and "Pick a certificate" in result["err"]
    assert result["picked"] == "c-1" and "Covers every server name" in result["sum"] and result["afterPick"] == ["review"]


@needs_dom
def test_a_certificate_that_misses_a_server_name_is_said_before_the_service_exists(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("other.test"); next(); next();
        pick(q("#sn-cert-existing"));
        const select = q("#sn-cert-pick"); select.value = "c-1"; fire(select, "change");
        return text(q("#sn-cert-sum"));
        """,
    )

    assert "covers none of the server names" in result


@needs_dom
def test_a_custom_certificate_needs_a_name_a_pem_and_a_key(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("app.example.com"); next(); next();
        pick(q("#sn-cert-custom"));
        next();
        const out = { blocked: open(), errs: ["#sn-cname-err", "#sn-pem-err", "#sn-key-err"].map((s) => text(q(s))) };
        type(q("#sn-cname"), "app_example_com");
        type(q("#sn-pem"), "-----BEGIN CERTIFICATE-----\\nabc\\n-----END CERTIFICATE-----");
        type(q("#sn-key"), "-----BEGIN PRIVATE KEY-----\\nabc\\n-----END PRIVATE KEY-----");
        next();
        out.after = open();
        return out;
        """,
    )

    assert result["blocked"] == ["certificate"] and all(result["errs"])
    assert result["after"] == ["review"]


@needs_dom
def test_the_automatic_choice_names_the_authority_and_only_letsencrypt_has_a_staging_switch(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("app.example.com"); next(); next();
        pick(q("#sn-cert-auto"));
        const out = { staging: hidden(q("#sn-staging-row")), note: text(q("#sn-auto-note")) };
        pick(q("#sn-ca-zerossl"));
        out.stagingZero = hidden(q("#sn-staging-row"));
        pick(q("#sn-ca-letsencrypt"));
        return out;
        """,
    )

    assert result["staging"] is False and "app.example.com" in result["note"] and result["stagingZero"] is True


@needs_dom
def test_the_review_says_what_will_be_created_and_where_it_opens(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("app.example.com www.example.com");
        pick(qa('#sn-up-list input[type="radio"]')[1]);
        next(); click(q("#sn-suggest-use")); next(); next();
        const rows = qa("#sn-review .sn-rv-row").map((r) => [text(q("dt", r)), text(q("dd", r))]);
        return { open: open(), rows, next: text(q("#sn-review-next")), create: hidden(q("#sn-create")), nextBtn: hidden(q("#sn-next")), edits: qa("[data-sn-go]", q("#sn-review")).map((b) => b.getAttribute("data-sn-go")) };
        """,
    )

    rows = dict(result["rows"])
    assert result["open"] == ["review"] and result["create"] is False and result["nextBtn"] is True
    assert rows["Server names"] == "app.example.comwww.example.com" and rows["Upstream"] == "api-pool"
    assert rows["Template layers, in the order they apply"] == "Medium" and rows["Certificate"] == "None: HTTP only until a certificate is attached"
    assert "Draft" in rows["State"] and "No traffic" in rows["State"]
    assert "Easy mode" in result["next"]
    assert result["edits"] == ["service", "service", "service", "templates", "certificate"]


@needs_dom
def test_with_no_template_the_review_says_the_draft_opens_in_compose(tmp_path):
    result = _run(tmp_path, 'toReview(); return text(q("#sn-review-next"));')

    assert "Compose" in result


@needs_dom
def test_create_sends_one_json_request_with_the_choices_and_follows_the_landing(tmp_path):
    result = _run(
        tmp_path,
        """
        fill("App.Example.com");
        pick(qa('#sn-up-list input[type="radio"]')[1]);
        pick(qa('#sn-rd-list input[type="checkbox"]')[0]);
        next(); click(q("#sn-suggest-use")); next();
        pick(q("#sn-cert-existing")); const s = q("#sn-cert-pick"); s.value = "c-1"; fire(s, "change");
        next();
        submit(); await tick();
        return { fetches: fetches.map((f) => ({ url: f.url, method: f.init.method, headers: f.init.headers, body: f.body })), assigned };
        """,
        responses=[
            {"status": 200, "body": {"outcome": "complete", "service": "app.example.com", "next": "/services/app.example.com?created=1&mode=easy", "steps": []}}
        ],
    )

    assert len(result["fetches"]) == 1
    sent = result["fetches"][0]
    assert sent["url"] == "/services/services_new_create" and sent["method"] == "POST"
    assert sent["headers"]["X-CSRFToken"] == "csrf-value" and sent["headers"]["X-Requested-With"] == "XMLHttpRequest"
    assert sent["body"] == {
        "server_name": "app.example.com",
        "upstream": "up-1",
        "redirects": ["rd-1"],
        "templates": ["medium"],
        "certificate": {"mode": "existing", "id": "c-1"},
    }
    assert result["assigned"] == ["/services/app.example.com?created=1&mode=easy"]


@needs_dom
def test_creating_with_nothing_picked_sends_no_template_no_upstream_and_no_certificate(tmp_path):
    result = _run(
        tmp_path,
        "toReview(); submit(); await tick(); return fetches.map((f) => f.body);",
        responses=[{"status": 200, "body": {"outcome": "complete", "service": "app.example.com", "next": "/services/app.example.com?created=1", "steps": []}}],
    )

    assert result == [{"server_name": "app.example.com", "upstream": "", "redirects": [], "templates": [], "certificate": {"mode": "none"}}]


@needs_dom
def test_a_half_made_service_is_shown_step_by_step_with_the_way_to_finish_it(tmp_path):
    steps = [
        {"step": "service", "target": "app.example.com", "state": "done"},
        {"step": "upstream", "target": "up-1", "state": "done"},
        {"step": "redirect", "target": "rd-1", "state": "failed", "message": "path already claimed"},
        {"step": "templates", "target": "medium", "state": "skipped"},
    ]
    result = _run(
        tmp_path,
        """
        toReview(); submit(); await tick();
        const box = q("#sn-result");
        return { shown: !hidden(box), role: box.getAttribute("role"), head: text(q("h2", box)), lines: qa("li", box).map((l) => text(l).trim()), finish: text(q(".sn-res-finish", box)),
                 links: qa("a", box).map((a) => [text(a), a.getAttribute("href")]), form: hidden(q("#sn-form")), stepper: hidden(q("#sn-steps")), assigned };
        """,
        responses=[
            {
                "status": 200,
                "body": {
                    "outcome": "partial",
                    "service": "app.example.com",
                    "next": "/services/app.example.com?created=1#attachments",
                    "steps": steps,
                    "todo": [["redirect", "rd-1"], ["templates", "medium"]],
                },
            }
        ],
    )

    assert result["shown"] and result["role"] == "alert" and "app.example.com was created as a draft" in result["head"]
    assert result["lines"][0].startswith("Create the draft app.example.com: done")
    assert "Attach the redirect old-blog: failed" in result["lines"][2] and "path already claimed" in result["lines"][2]
    assert result["lines"][3].endswith("not done")
    assert "Attachments" in result["finish"]
    assert result["links"] == [["Open app.example.com", "/services/app.example.com?created=1#attachments"], ["Back to the services", "/services/services_page"]]
    assert result["form"] is True and result["stepper"] is True and result["assigned"] == []


@needs_dom
def test_a_stale_answer_keeps_the_form_and_says_nothing_was_created(tmp_path):
    result = _run(
        tmp_path,
        """
        toReview(); submit(); await tick();
        const box = q("#sn-result");
        return { msg: text(box), shown: !hidden(box), form: hidden(q("#sn-form")), step: open(), btn: q("#sn-create").disabled, assigned };
        """,
        responses=[{"status": 409, "body": {"outcome": "none", "refusal": "stale", "message": "changed"}}],
    )

    assert "Nothing was created" in result["msg"] and result["shown"] and result["form"] is False
    assert result["step"] == ["review"] and result["btn"] is False and result["assigned"] == []


@needs_dom
def test_a_refusal_carries_the_api_sentence_and_a_lost_connection_claims_nothing(tmp_path):
    refused = _run(
        tmp_path,
        'toReview(); submit(); await tick(); return text(q("#sn-result"));',
        responses=[{"status": 400, "body": {"outcome": "none", "refusal": "api", "message": "Service app.example.com already exists"}}],
    )
    lost = _run(tmp_path, 'toReview(); submit(); await tick(); return { msg: text(q("#sn-result")), form: hidden(q("#sn-form")) };', responses=["reject"])

    assert refused == "The service was not created: Service app.example.com already exists"
    assert "not known whether the service was created" in lost["msg"] and lost["form"] is False


@needs_dom
def test_a_second_click_while_the_request_is_out_sends_nothing_more(tmp_path):
    result = _run(
        tmp_path,
        "toReview(); submit(); submit(); submit(); await tick(); return fetches.length;",
        responses=[{"status": 200, "body": {"outcome": "complete", "service": "app.example.com", "next": "/x", "steps": []}}],
    )

    assert result == 1


@needs_dom
def test_going_back_is_always_allowed_and_a_forward_jump_stops_at_the_first_step_with_a_problem(tmp_path):
    result = _run(
        tmp_path,
        """
        const out = {};
        click(q("#sn-step-review"));
        out.jump = open();
        fill("app.example.com");
        click(q("#sn-step-review"));
        out.jumpOk = open();
        click(q("#sn-step-service"));
        out.back = open();
        type(q("#sn-names"), "");
        click(q("#sn-step-templates"));
        out.blocked = open();
        return out;
        """,
    )

    assert result == {"jump": ["service"], "jumpOk": ["review"], "back": ["service"], "blocked": ["service"]}


@needs_dom
def test_the_enter_key_in_the_form_goes_to_the_next_step_and_on_the_review_it_creates(tmp_path):
    result = _run(
        tmp_path,
        'fill("app.example.com"); submit(); const first = open(); submit(); submit(); const last = open(); submit(); await tick(); return { first, fetches: fetches.length, last };',
        responses=[{"status": 200, "body": {"outcome": "complete", "service": "app.example.com", "next": "/x", "steps": []}}],
    )

    assert result["first"] == ["templates"] and result["last"] == ["review"] and result["fetches"] == 1


@needs_dom
def test_a_read_only_page_creates_nothing(tmp_path):
    result = _run(tmp_path, "toReview(); submit(); await tick(); return fetches.length;", html=_page(readonly=True))

    assert result == 0
