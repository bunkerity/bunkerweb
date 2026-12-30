"""``PLUGIN_LOGIN.sign_in``: a session for an identity a plugin verified, with the second factor still due."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from flask import Flask, session
from flask_login import LoginManager, current_user

from app.api_client import ApiClientError, ApiUnavailableError
from app.plugin_login import PluginLogin

UI = Path(__file__).resolve().parents[3] / "src" / "ui"


def _user(**fields):
    return {"username": "jane", "password": "$2b$hash", "email": "jane@example.com", "admin": False, "roles": ["reader"], "method": "manual"} | fields


@pytest.fixture
def client():
    mock = Mock()
    mock.get_admin_user.return_value = {"username": "admin"}
    mock.get_user_for_auth.return_value = _user()
    mock.mark_user_login.return_value = 7
    return mock


@pytest.fixture
def modules(client):
    """The real login route (its session helper is what `sign_in` uses) on a stubbed `app.dependencies`."""
    dependencies = ModuleType("app.dependencies")
    for name in ("BW_CONFIG", "BW_INSTANCES_UTILS", "DATA"):
        setattr(dependencies, name, Mock())
    dependencies.API_CLIENT = client
    qrcode = ModuleType("qrcode")
    qrcode.main = ModuleType("qrcode.main")
    qrcode.main.QRCode = Mock()
    biscuit = ModuleType("app.models.biscuit")
    biscuit.BiscuitTokenFactory = Mock()
    biscuit.PrivateKey = Mock()
    stubs = {"app.dependencies": dependencies, "app.models.biscuit": biscuit, "qrcode": qrcode, "qrcode.main": qrcode.main}
    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("app.routes.login", UI / "app" / "routes" / "login.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["app.routes.login"] = module
        spec.loader.exec_module(module)
        # `from app.routes.preferences import dismissed_notices` reads the preference through its own module global
        with patch.object(module, "dismissed_notices", lambda username: {"mfa": True}):
            yield module


@pytest.fixture
def app():
    application = Flask("bw_ui_plugin_login_test")
    application.secret_key = "test"
    application.session_interface.regenerate = lambda _session: None
    manager = LoginManager()
    manager.init_app(application)
    manager.user_loader(lambda user_id: None)
    return application


def _sign_in(app, username="jane", *, language=None, **kwargs):
    with app.test_request_context("/sso/callback", headers={"User-Agent": "agent"}, environ_base={"REMOTE_ADDR": "192.0.2.1"}):
        session["planted"] = "before"
        if language:
            session["language"] = language
        result = PluginLogin().sign_in(username, **kwargs)
        return result, dict(session), current_user.is_authenticated


def test_a_known_user_gets_the_session_of_a_password_sign_in(app, modules, client):
    result, data, authenticated_now = _sign_in(app)

    assert result is True
    assert data["_user_id"] == "jane"
    assert data["mfa_validated"] is False
    assert (data["session_id"], data["ip"], data["user_agent"]) == (7, "192.0.2.1", "agent")
    assert "creation_date" in data and "planted" not in data
    # The gates of this request ran for a visitor: the user only starts at the next one
    assert authenticated_now is False
    client.mark_user_login.assert_called_once_with("jane", "192.0.2.1", "agent")
    client.update_user.assert_not_called()


def test_a_totp_user_still_owes_the_second_factor(app, modules, client):
    client.get_user_for_auth.return_value = _user(totp_secret="secret")

    result, data, authenticated_now = _sign_in(app)

    assert result is True
    assert data["mfa_validated"] is False
    assert authenticated_now is False


def test_there_is_no_way_to_skip_the_second_factor():
    assert set(PluginLogin.sign_in.__code__.co_varnames[: PluginLogin.sign_in.__code__.co_argcount]) == {"self", "username"}
    assert PluginLogin.sign_in.__code__.co_kwonlyargcount == 1


@pytest.mark.parametrize(
    "answer",
    [ApiClientError("User not found", status_code=404), ApiUnavailableError("down"), None, _user(username="Jane")],
    ids=["unknown", "api down", "empty", "other case"],
)
def test_an_unknown_or_unusable_user_gets_no_session(app, modules, client, answer):
    if isinstance(answer, Exception):
        client.get_user_for_auth.side_effect = answer
    else:
        client.get_user_for_auth.return_value = answer

    result, data, authenticated_now = _sign_in(app)

    assert result is False
    # Flask-Login adds `_fresh` to any session it looks at; nobody is in it
    assert data["planted"] == "before" and "_user_id" not in data and "creation_date" not in data
    assert authenticated_now is False
    client.mark_user_login.assert_not_called()


@pytest.mark.parametrize("username", ["", None, 5])
def test_a_username_that_is_not_one_is_refused(app, modules, client, username):
    assert _sign_in(app, username)[0] is False
    client.get_user_for_auth.assert_not_called()


def test_nothing_happens_before_the_setup(app, modules, client):
    client.get_admin_user.return_value = None

    assert _sign_in(app)[0] is False
    client.mark_user_login.assert_not_called()


@pytest.mark.parametrize("reason,status", [("locked", 429), ("unavailable", 503)])
def test_password_throttle_does_not_block_plugin_sign_in(app, modules, reason, status):
    from app import login_throttle

    with patch.object(login_throttle, "refusal", return_value=login_throttle.Refusal(reason, status)) as refusal:
        result, data, _ = _sign_in(app)
        assert result is True and data["_user_id"] == "jane"
        refusal.assert_not_called()


def test_plugin_sign_in_preserves_password_failures(app, modules):
    with patch("app.login_throttle.reset") as reset:
        assert _sign_in(app)[0] is True
        reset.assert_not_called()


def test_a_session_already_signed_in_is_left_alone(app, modules, client):
    with app.test_request_context("/sso/callback"):
        session["_user_id"] = "someone"
        with patch("app.plugin_login.current_user", Mock(is_authenticated=True)):
            assert PluginLogin().sign_in("jane") is False
        assert session["_user_id"] == "someone"
    client.get_user_for_auth.assert_not_called()


def test_a_session_that_cannot_be_opened_is_emptied(app, modules, client):
    with patch.object(modules, "login_user", return_value=False):
        result, data, _ = _sign_in(app)

    assert result is False
    assert "_user_id" not in data and "creation_date" not in data and "biscuit_token" not in data


@pytest.mark.parametrize("asked,env,expected", [(False, "no", False), (True, "no", True), (False, "yes", True)])
def test_remember_me(app, modules, monkeypatch, asked, env, expected):
    monkeypatch.setenv("ALWAYS_REMEMBER", env)
    from app.models.session_cookie import REMEMBER_ME_KEY

    assert _sign_in(app, remember_me=asked)[1][REMEMBER_ME_KEY] is expected


def test_a_language_picked_on_the_login_page_is_kept(app, modules, client):
    _sign_in(app, language="fr")

    client.update_user.assert_called_once_with("jane", password="$2b$hash", email="jane@example.com", totp_secret=None, method="manual", language="fr")


def test_a_failure_after_the_session_opened_does_not_leave_this_request_signed_in(app, modules, client):
    client.update_user.side_effect = RuntimeError("boom")

    with app.test_request_context("/sso/callback"):
        session["language"] = "fr"
        with pytest.raises(RuntimeError):
            PluginLogin().sign_in("jane")
        assert current_user.is_authenticated is False
