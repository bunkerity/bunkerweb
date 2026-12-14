"""Remember me decides whether the session cookie outlives the browser.

Every UI session is permanent on the server (a sliding store entry), so flask-session always sent the cookie with an
``Expires``: a login without "Remember me" still survived a browser restart, against what the docs say. The login now
records the choice in the session and the cookie reads it; the server-side lifetime does not change.

A session stored before the marker existed, and a PRO SSO login (which sets ``session.permanent`` and never writes it),
carry no marker and keep the cookie they always had.

The login runs on flask-session's real cachelib interface: the cookie session of a plain Flask app has no ``Expires``
rule of its own to compare against.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from cachelib import SimpleCache
from flask import Flask, session
from flask_session.cachelib import CacheLibSessionInterface

UI = Path(__file__).resolve().parents[3] / "src" / "ui"
if str(UI) not in sys.path:
    sys.path.insert(0, str(UI))

from app.models.session_cookie import REMEMBER_ME_KEY, remember_me_decides_cookie  # noqa: E402


@pytest.fixture(scope="module")
def login_module():
    dependencies = ModuleType("app.dependencies")
    for name in ("API_CLIENT", "BW_CONFIG", "BW_INSTANCES_UTILS", "LOGGER"):
        setattr(dependencies, name, Mock())
    dependencies.DATA = {}
    qrcode, qrcode_main = ModuleType("qrcode"), ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    biscuit_module = ModuleType("app.models.biscuit")
    biscuit_module.BiscuitTokenFactory = Mock()
    biscuit_module.PrivateKey = Mock()

    stubs = {"app.dependencies": dependencies, "app.models.biscuit": biscuit_module, "qrcode": qrcode, "qrcode.main": qrcode_main}
    name = "app.routes._remember_me_cookie_test"
    with patch.dict(sys.modules, {**stubs}):
        spec = importlib.util.spec_from_file_location(name, UI / "app" / "routes" / "login.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        yield module
    sys.modules.pop(name, None)


@pytest.fixture
def client(login_module, monkeypatch):
    monkeypatch.setattr(login_module, "login_user", lambda user: True)
    monkeypatch.setattr(login_module, "API_CLIENT", SimpleNamespace(mark_user_login=lambda *a: 1))
    monkeypatch.setattr(login_module, "BISCUIT_PRIVATE_KEY_FILE", SimpleNamespace(exists=lambda: False))

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test", PERMANENT_SESSION_LIFETIME=12 * 3600, SESSION_REFRESH_EACH_REQUEST=True)
    interface = CacheLibSessionInterface(app, client=SimpleCache(), key_prefix="t:", permanent=True, sid_length=64)
    remember_me_decides_cookie(interface)
    app.session_interface = interface

    @app.route("/login/<mode>")
    def log_in(mode):
        # the session a visit to the login page already holds, then the login itself
        session["_csrf_token"] = "x"
        login_module._establish_session(SimpleNamespace(username="alice"), {}, mfa_done=True, remember_me=mode == "remember")
        return "ok"

    @app.route("/touch")
    def touch():
        session["touched"] = True
        return "ok"

    @app.route("/sso")
    def sso():
        # PRO SSO: permanent session, no marker
        session.permanent = True
        session["_user_id"] = "alice"
        return "ok"

    return app.test_client()


def _cookie(response):
    [cookie] = response.headers.getlist("Set-Cookie")
    return cookie


def test_a_login_without_remember_me_gets_a_browser_session_cookie(client):
    cookie = _cookie(client.get("/login/plain"))

    assert cookie.startswith("session=")
    assert "Expires" not in cookie and "Max-Age" not in cookie


def test_a_login_with_remember_me_keeps_the_persistent_cookie(client):
    assert "Expires" in _cookie(client.get("/login/remember"))


def test_the_server_side_session_stays_permanent_either_way(client):
    client.get("/login/plain")
    with client.session_transaction() as sess:
        assert sess[REMEMBER_ME_KEY] is False and sess.permanent is True


def test_a_session_without_the_marker_keeps_its_cookie(client):
    assert "Expires" in _cookie(client.get("/sso"))


def test_a_later_write_to_a_not_remembered_session_keeps_the_browser_session_cookie(client):
    client.get("/login/plain")

    assert "Expires" not in _cookie(client.get("/touch"))


def test_main_wires_the_cookie_rule_next_to_the_per_request_cookie():
    source = (UI / "main.py").read_text(encoding="utf-8")
    assert "remember_me_decides_cookie(app.session_interface)" in source
