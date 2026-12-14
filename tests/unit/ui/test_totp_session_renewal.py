"""The session id minted at the password step must not survive the second factor (session fixation).

A user who passed the password and still owes TOTP or a security key holds a half-authenticated
session. Completing the second factor is a privilege change, so the id the browser carries has to be
renewed and the old store entry dropped: otherwise an id planted or sniffed before the second factor
is a fully authenticated session afterwards (OWASP session management, renewal after privilege change).

The route runs on flask-session's real cachelib interface, because the cookie session of a plain
Flask app has no store id to rotate and would pass without the fix.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from cachelib import SimpleCache
from flask import Blueprint, Flask
from flask_session.cachelib import CacheLibSessionInterface

ROUTE_PATH = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "totp.py"
COOKIE = "session"


class ApiClientError(Exception):
    def __init__(self, message="boom", status_code=None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class ApiUnavailableError(Exception):
    def __init__(self, message="API unavailable"):
        super().__init__(message)
        self.message = message


def _stub(name, **attributes):
    module = ModuleType(name)
    module.__path__ = []
    for key, value in attributes.items():
        setattr(module, key, value)
    return module


class FakeApiClient:
    def use_recovery_code(self, username, code):
        return {"status": "success"}

    def update_user_webauthn_credential(self, *args, **kwargs):
        return {}


@pytest.fixture(scope="module")
def route_module():
    stubs = {
        "app.api_client": _stub("app.api_client", ApiClientError=ApiClientError, ApiUnavailableError=ApiUnavailableError),
        "app.dependencies": _stub("app.dependencies", API_CLIENT=FakeApiClient(), DATA={}, BW_CONFIG=Mock(), BW_INSTANCES_UTILS=Mock(), LOGGER=Mock()),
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
    module_name = "app.routes._totp_renewal_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**stubs, module_name: module}):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def harness(route_module, monkeypatch):
    module = route_module
    totp_ok = SimpleNamespace(value=True)
    monkeypatch.setattr(module, "TOTP", SimpleNamespace(verify_totp=lambda token, **kw: totp_ok.value, verify_recovery_code=lambda token, user=None: None))
    monkeypatch.setattr(module, "current_user", SimpleNamespace(get_id=lambda: "alice", totp_secret="S", list_recovery_codes=[], webauthn_credentials_count=1))
    monkeypatch.setattr(module, "verify_data_in_form", lambda **kwargs: True)
    monkeypatch.setattr(module, "handle_error", lambda message, *args, **kwargs: "refused")
    monkeypatch.setattr(module, "flash", lambda *args, **kwargs: None)
    monkeypatch.setattr(module, "_user_credentials", lambda: [{"credential_id": "cred"}])
    monkeypatch.setattr(module, "login_throttle", SimpleNamespace(refusal=lambda *a: None, reset=lambda *a: None, record_failure=lambda *a: None))
    monkeypatch.setattr(
        module,
        "WEBAUTHN",
        SimpleNamespace(
            enabled=True,
            credential_id_from_response=lambda credential: "cred",
            verify_authentication=lambda *a, **kw: 1,
        ),
    )

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test", LOGIN_DISABLED=True, TESTING=True)
    interface = CacheLibSessionInterface(app, client=SimpleCache(), key_prefix="t:", permanent=True, sid_length=64)
    app.session_interface = interface
    app.register_blueprint(module.totp)
    home = Blueprint("home", __name__)
    home.add_url_rule("/home", "home_page", lambda: "home")
    app.register_blueprint(home)
    app.add_url_rule("/loading", "loading", lambda: "loading")

    client = app.test_client()
    with client.session_transaction() as sess:
        sess["_user_id"] = "alice"
        sess["mfa_validated"] = False
    old_sid = client.get_cookie(COOKIE).value
    assert interface._retrieve_session_data(interface._get_store_id(old_sid))["mfa_validated"] is False

    def stored(sid):
        return interface._retrieve_session_data(interface._get_store_id(sid))

    return SimpleNamespace(client=client, old_sid=old_sid, stored=stored, totp_ok=totp_ok)


def _assert_renewed(h):
    new_sid = h.client.get_cookie(COOKIE).value
    assert new_sid != h.old_sid, "the browser still holds the id minted before the second factor"
    assert h.stored(h.old_sid) is None, "the old id still loads a session"
    renewed = h.stored(new_sid)
    assert renewed["mfa_validated"] is True and renewed["_user_id"] == "alice"


def test_the_session_id_is_renewed_once_the_totp_code_passes(harness):
    response = harness.client.post("/totp", data={"totp_token": "123456"})

    assert response.status_code == 302
    _assert_renewed(harness)


def test_the_session_id_is_renewed_once_a_security_key_passes(harness):
    response = harness.client.post("/totp/webauthn/verify", json={"id": "x"}, headers={"X-Requested-With": "XMLHttpRequest"})

    assert response.status_code == 200
    _assert_renewed(harness)


def test_the_session_id_is_kept_when_the_code_is_refused(harness):
    harness.totp_ok.value = False

    harness.client.post("/totp", data={"totp_token": "000000"})

    assert harness.client.get_cookie(COOKIE).value == harness.old_sid
    assert harness.stored(harness.old_sid)["mfa_validated"] is False
