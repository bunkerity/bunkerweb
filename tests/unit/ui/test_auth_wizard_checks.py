"""Setup wizard and two-factor checks found by the 2026-11-17 live audit of the auth pages.

* the PRO license key and the admin email are refused server-side when they cannot be what they
  claim (a key with spaces, an "email" without an @), not only by the browser;
* the license key pattern the page carries is the server's own, and it stays valid when the
  browser compiles it with the `v` flag (Python accepts the same escapes);
* the DNS-check modal's link reads "here" alone (the hint sentence used to be inside the link);
* the overview names the setting its value is built from (REVERSE_PROXY_URL, not _HOST);
* a wrong two-factor code reopens the challenge with `next` kept.

Route loading follows ``test_setup_empty_hostname.py``; template rendering follows
``test_auth_shell.py``.
"""

import ast
import importlib.util
import re
import sys
from html import unescape
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask, get_flashed_messages
from flask_login import LoginManager, UserMixin, login_user
from jinja2 import ChainableUndefined, ChoiceLoader, DictLoader, Environment, FileSystemLoader
from pydantic import ValidationError

from app.api_client import ApiClient, ApiClientError  # type: ignore  (src/ui on path via the ui conftest)
from app.models.config import Config  # type: ignore

REPO = Path(__file__).resolve().parents[3]
ROUTES = REPO / "src" / "ui" / "app" / "routes"
TEMPLATES = REPO / "src" / "ui" / "app" / "templates"
SETUP_JS = REPO / "src" / "ui" / "app" / "static" / "js" / "pages" / "setup.js"


def _stub(name, **attributes):
    module = ModuleType(name)
    module.__path__ = []
    for key, value in attributes.items():
        setattr(module, key, value)
    return module


class _AdminUser(UserMixin):
    list_permissions = ("read", "write")

    def get_id(self):
        return "admin"


# ── setup route ─────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def setup_route():
    qrcode = _stub("qrcode")
    qrcode_main = _stub("qrcode.main", QRCode=Mock())
    module_name = "app.routes._setup_wizard_checks_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTES / "setup.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {
        "app.dependencies": _stub("app.dependencies", API_CLIENT=Mock(), BW_CONFIG=Mock(), DATA=Mock()),
        "qrcode": qrcode,
        "qrcode.main": qrcode_main,
        module_name: module,
    }
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
        yield module


# Everything the service branch reads, so a POST that passes the checks under test completes.
_SERVICE_FORM = {
    "theme": "light",
    "server_name": "app1.example.com",
    "ui_host": "http://app.example.com",
    "ui_url": "/",
    "lets_encrypt_staging": "no",
    "lets_encrypt_wildcard": "no",
    "email_lets_encrypt": "",
    "lets_encrypt_challenge": "http",
    "lets_encrypt_profile": "classic",
    "lets_encrypt_custom_profile": "",
    "lets_encrypt_dns_provider": "",
    "lets_encrypt_dns_propagation": "default",
}


@pytest.fixture
def wizard(setup_route):
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(setup_route.setup)
    manager = LoginManager()
    manager.init_app(app)
    manager.user_loader(lambda user_id: _AdminUser())

    def post(form, admin_exists=True):
        module = setup_route
        module.API_CLIENT.reset_mock()
        module.API_CLIENT.readonly = False
        module.API_CLIENT.get_admin_user.return_value = {"id": "admin", "username": "admin"} if admin_exists else None
        module.BW_CONFIG.reset_mock()
        module.BW_CONFIG.get_config.return_value = {"SERVER_NAME": ""}
        module.BW_CONFIG.edit_global_conf.return_value = ("", 0)
        module.BW_CONFIG.new_service.return_value = ("", "")
        module.BW_CONFIG.edit_service.return_value = ("", "")
        with app.test_request_context("/setup", method="POST", data={**_SERVICE_FORM, **form}):
            if admin_exists:
                login_user(_AdminUser())
            module.setup_page()
            return [(category, unescape(message)) for category, message in get_flashed_messages(with_categories=True)]

    return SimpleNamespace(post=post, module=setup_route)


@pytest.mark.parametrize("key", ["bad key with spaces;{}", 'a"b', "key;", "<script>"])
def test_a_license_key_that_cannot_be_a_bearer_token_is_refused_and_not_saved(wizard, key):
    messages = wizard.post({"pro_license_key": key})

    assert messages == [("error", "The PRO license key is not valid.")]
    wizard.module.BW_CONFIG.edit_global_conf.assert_not_called()


def test_a_well_formed_license_key_is_saved_trimmed(wizard):
    wizard.post({"pro_license_key": "  ABCD-1234_efgh.5678+/==  "})

    saved = wizard.module.BW_CONFIG.edit_global_conf.call_args_list[0].args[0]
    assert saved["PRO_LICENSE_KEY"] == "ABCD-1234_efgh.5678+/=="


class _Api(ApiClient):
    """The real client: every save it sends is judged by the API's own request class."""

    def __init__(self, multisite, refusal=None):
        self.multisite, self.refusal, self.sent = multisite, refusal, []

    def get_global_settings(self, full=False, methods=False, **_kwargs):
        config = {"SERVER_NAME": "", "MULTISITE": self.multisite}
        return {key: {"value": value, "method": "scheduler", "global": True} for key, value in config.items()} if methods else config

    def get_config_token(self):
        return "token"

    def _put(self, path, **kwargs):
        try:
            self.sent.append(_save_config_request()(**kwargs["json"]).config)
        except ValidationError as error:
            raise ApiClientError(str(error), status_code=422)
        if self.refusal:
            raise ApiClientError(self.refusal, status_code=409)
        return {}


def _save_config_request():
    """`SaveConfigRequest` as shipped. Cut out of the source: the API's `app` package and the UI's cannot both be imported."""
    source = (REPO / "src" / "api" / "app" / "schemas.py").read_text(encoding="utf-8")
    node = next(node for node in ast.parse(source).body if getattr(node, "name", "") == "SaveConfigRequest")
    namespace = {"_validate_bulk_method": lambda value: value}
    exec("from typing import *\nfrom pydantic import BaseModel, Field, StrictBool, field_validator\n" + ast.unparse(node), namespace)  # nosec B102
    return namespace["SaveConfigRequest"]


def _post_wizard_over_the_real_config(monkeypatch, setup_route, api):
    config = Config.__new__(Config)  # skip __init__ (avoids the image-only settings.json read)
    config._Config__api_client = api
    config.get_plugins_settings = lambda: {}
    config.new_service = Mock(return_value=("", 0))
    config.edit_service = Mock(return_value=("", 0))
    monkeypatch.delenv("PRO_LICENSE_KEY", raising=False)
    monkeypatch.setattr(setup_route, "BW_CONFIG", config)
    setup_route.API_CLIENT.readonly = False
    setup_route.API_CLIENT.get_admin_user.return_value = {"id": "admin", "username": "admin"}
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(setup_route.setup)
    manager = LoginManager()
    manager.init_app(app)
    manager.user_loader(lambda user_id: _AdminUser())
    with app.test_request_context("/setup", method="POST", data={**_SERVICE_FORM, "pro_license_key": "ABCD1234"}):
        login_user(_AdminUser())
        setup_route.setup_page()
        return config, get_flashed_messages(with_categories=True)


def test_the_wizard_license_key_and_multisite_saves_are_accepted_by_the_api(monkeypatch, setup_route):
    api = _Api("no")

    config, messages = _post_wizard_over_the_real_config(monkeypatch, setup_route, api)

    assert [sent.get("PRO_LICENSE_KEY") for sent in api.sent] == ["ABCD1234", None], messages
    assert api.sent[1]["MULTISITE"] == "yes"
    assert config.new_service.called and messages == []


def test_the_wizard_does_not_save_multisite_when_it_is_already_on(monkeypatch, setup_route):
    api = _Api("yes")

    _post_wizard_over_the_real_config(monkeypatch, setup_route, api)

    assert len(api.sent) == 1


def test_a_refused_license_key_save_stops_the_wizard_and_says_so(monkeypatch, setup_route):
    config, messages = _post_wizard_over_the_real_config(monkeypatch, setup_route, _Api("yes", refusal="configuration changed"))

    assert messages == [("error", "The PRO license key was not updated: the value was refused.")]
    config.new_service.assert_not_called()


_ADMIN_FORM = {"admin_username": "admin", "admin_password": "Passw0rd!x", "admin_password_check": "Passw0rd!x"}


@pytest.mark.parametrize("email", ["not-an-email", "a b@c", "a@b@c"])
def test_an_admin_email_that_is_not_an_address_is_refused_before_the_user_exists(wizard, email):
    messages = wizard.post({**_ADMIN_FORM, "admin_email": email}, admin_exists=False)

    assert ("error", "The admin email is not a valid email address.") in messages
    wizard.module.API_CLIENT.create_user.assert_not_called()


@pytest.mark.parametrize("email", ["", "admin@example.com"])
def test_an_empty_or_real_admin_email_still_creates_the_admin(wizard, email):
    wizard.post({**_ADMIN_FORM, "admin_email": email}, admin_exists=False)

    wizard.module.API_CLIENT.create_user.assert_called_once()


def test_the_license_pattern_is_valid_with_the_escapes_the_browser_v_flag_needs(setup_route):
    """`pattern=` is compiled with the `v` flag, where `/` and `-` must be escaped inside a class.
    The same text must still behave in Python, which validates the POST."""
    pattern = setup_route.LICENSE_KEY_PATTERN

    assert "\\/" in pattern and "\\-" in pattern
    assert re.match(pattern, "ABCD-1234/ef+gh==")
    assert not re.match(pattern, "two words")


# ── templates ───────────────────────────────────────────────────────


def _render(template, **context):
    env = Environment(
        loader=ChoiceLoader(
            [
                DictLoader(
                    {
                        "base.html": "{% block head %}{% endblock %}{% block page %}{% endblock %}{% block scripts %}{% endblock %}",
                        "language-selector.html": "",
                        "sidebar-news.html": "",
                    }
                ),
                FileSystemLoader(TEMPLATES),
            ]
        ),
        autoescape=True,
        undefined=ChainableUndefined,
    )
    env.filters["v_safe_pattern"] = lambda value, setting_type="": value
    env.globals.update(
        _=lambda key, **kwargs: f"[{key}]",
        csrf_token=lambda: "test-token",
        url_for=lambda endpoint, **kwargs: "/" + "/".join([endpoint, *map(str, kwargs.values())]),
        current_user=type("_User", (), {"is_authenticated": False, "username": "admin"})(),
        request=type("_Request", (), {"values": {}, "args": {}, "path": "/"})(),
        rtl_sheet=lambda path: path,
        docs_url=lambda *args, **kwargs: "#",
    )
    base = {"theme": "light", "style_nonce": "n", "script_nonce": "n", "plugins_settings": {}}
    base.update(context)
    return env.get_template(template).render(**base)


def test_the_dns_check_link_text_is_only_here(setup_route):
    html = _render("setup.html", setup_license_key_pattern=setup_route.LICENSE_KEY_PATTERN)
    link = re.search(r'<a id="check-url".*?>(.*?)</a>', html, re.S)

    assert link and link.group(1).strip() == "[link.here]"
    # The sentence that used to be glued to it is its own line, tied to the link for screen readers.
    assert 'aria-describedby="check-url-hint"' in html
    assert re.search(r'<p id="check-url-hint"[^>]*>\[tooltip\.dns_check_url\]</p>', html)


def test_the_overview_url_names_the_setting_its_value_comes_from(setup_route):
    html = _render("setup.html", setup_license_key_pattern=setup_route.LICENSE_KEY_PATTERN)

    assert "SERVER_NAME + REVERSE_PROXY_URL" in html
    assert "SERVER_NAME + REVERSE_PROXY_HOST" not in html


def test_the_license_input_carries_the_server_pattern(setup_route):
    html = _render("setup.html", setup_license_key_pattern=setup_route.LICENSE_KEY_PATTERN)
    field = re.search(r'<input id="PRO_LICENSE_KEY"[^>]*>', html, re.S).group(0)

    assert f'pattern="{setup_route.LICENSE_KEY_PATTERN}"' in field
    assert 'pattern="^.*$"' not in field


@pytest.mark.parametrize("template", ["login.html", "totp.html"])
def test_both_auth_pages_load_the_shared_success_helpers(template):
    """bwAuthDone / bwAuthPending live in login.js; TOTP must load it before its own script."""
    html = _render(template, is_totp=True, webauthn_enabled=False)
    scripts = re.findall(r'<script src="([^"]+)"', html)

    login_js = [i for i, src in enumerate(scripts) if src.endswith("js/pages/login.js")]
    assert login_js, scripts
    if template == "totp.html":
        assert login_js[0] < next(i for i, src in enumerate(scripts) if src.endswith("js/pages/totp.js"))


def test_the_password_toggle_is_a_named_button():
    html = _render("login.html")
    eye = re.search(r'<button type="button"\s+class="sw-eye[^"]*"[^>]*>', html, re.S)

    assert eye, "the show/hide control must be keyboard-reachable"
    assert 'aria-controls="password"' in eye.group(0) and "aria-label=" in eye.group(0)


def test_the_wizard_leave_prompt_waits_for_a_real_edit():
    """It fired on a wizard nobody had touched. The guard must sit before the prompt text."""
    source = SETUP_JS.read_text(encoding="utf-8")
    handler = source[source.index('$window.on("beforeunload"') :]

    assert handler.index("if (!wizardDirty) return") < handler.index("e.returnValue")
    assert "isTrusted" in source


# ── two-factor route ────────────────────────────────────────────────


@pytest.fixture(scope="module")
def totp_module():
    stubs = {
        "app.api_client": _stub("app.api_client", ApiClientError=type("E", (Exception,), {}), ApiUnavailableError=type("U", (Exception,), {})),
        "app.dependencies": _stub("app.dependencies", API_CLIENT=Mock(), DATA={}, BW_CONFIG=Mock(), BW_INSTANCES_UTILS=Mock(), LOGGER=Mock()),
        "app.models.totp": _stub("app.models.totp", totp=Mock()),
        "user_agents": _stub("user_agents", parse=Mock()),
        "qrcode": _stub("qrcode", make=Mock()),
        "qrcode.main": _stub("qrcode.main", QRCode=Mock()),
        "qrcode.image": _stub("qrcode.image"),
        "qrcode.image.pil": _stub("qrcode.image.pil", PilImage=Mock()),
        "app.models.webauthn": _stub(
            "app.models.webauthn",
            webauthn=Mock(),
            WebauthnCeremonyError=type("WebauthnCeremonyError", (Exception,), {}),
            WebauthnDisabledError=type("WebauthnDisabledError", (Exception,), {}),
        ),
    }
    module_name = "app.routes._totp_keeps_next_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTES / "totp.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**stubs, module_name: module}):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def challenge(totp_module, monkeypatch):
    flashed = []
    monkeypatch.setattr(totp_module, "flash", lambda message, *args, **kwargs: flashed.append(message))
    monkeypatch.setattr(totp_module, "verify_data_in_form", lambda **kwargs: True)
    monkeypatch.setattr(totp_module, "login_throttle", SimpleNamespace(refusal=lambda *a: None, record_failure=lambda *a: None, reset=lambda *a: None))
    monkeypatch.setattr(totp_module, "TOTP", SimpleNamespace(verify_totp=lambda *a, **k: False, verify_recovery_code=lambda *a, **k: None))
    monkeypatch.setattr(
        totp_module, "current_user", SimpleNamespace(get_id=lambda: "alice", totp_secret="S", list_recovery_codes=[], webauthn_credentials_count=0)
    )
    # The real handle_error flashes through app.routes.utils' own `flash`; only its contract matters.
    monkeypatch.setattr(totp_module, "handle_error", lambda message, *args, **kwargs: flashed.append(message) or False)
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(totp_module.totp)
    app.add_url_rule("/home", endpoint="home.home_page", view_func=lambda: "")
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "")

    def post(query=""):
        with app.test_request_context(f"/totp{query}", method="POST", data={"totp_token": "000000"}):
            return totp_module.totp_page.__wrapped__()

    return SimpleNamespace(post=post, flashed=flashed)


def test_a_wrong_code_keeps_where_the_user_was_going(challenge):
    response = challenge.post("?next=/services")

    assert response.status_code == 302
    assert response.headers["Location"] == "/totp?next=/services"
    assert challenge.flashed == ["The token is invalid."]


def test_a_wrong_code_without_a_destination_reopens_the_bare_challenge(challenge):
    response = challenge.post()

    assert response.headers["Location"] == "/totp"
