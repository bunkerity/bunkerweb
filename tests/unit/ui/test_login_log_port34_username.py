"""Port of dev 8995600d4: a failed login never logs the submitted username as typed (credentials masked, length bounded, control characters escaped)."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask
from flask_login import LoginManager

UI = Path(__file__).resolve().parents[3] / "src" / "ui"


@pytest.fixture(scope="module")
def login_module():
    dependencies = ModuleType("app.dependencies")
    for name in ("API_CLIENT", "BW_CONFIG", "BW_INSTANCES_UTILS", "LOGGER"):
        setattr(dependencies, name, Mock())
    dependencies.DATA = {}
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main

    biscuit_module = ModuleType("app.models.biscuit")
    biscuit_module.BiscuitTokenFactory = Mock()
    biscuit_module.PrivateKey = Mock()

    stubs = {"app.dependencies": dependencies, "app.models.biscuit": biscuit_module, "qrcode": qrcode, "qrcode.main": qrcode_main}
    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("app.routes._login_log_port34_test", UI / "app" / "routes" / "login.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["app.routes._login_log_port34_test"] = module
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def app(login_module):
    application = Flask("bw_ui_login_log_port34_test")
    application.secret_key = "test"
    manager = LoginManager()
    manager.init_app(application)
    manager.user_loader(lambda user_id: None)
    application.register_blueprint(login_module.login)
    application.add_url_rule("/setup", endpoint="setup.setup_page", view_func=lambda: "")
    return application


def _logged_warnings(app, login, username):
    login.API_CLIENT.get_admin_user.return_value = {"username": "admin"}
    login.API_CLIENT.get_user_for_auth.side_effect = login.ApiClientError("not found", status_code=404)
    login.login_throttle = Mock(refusal=Mock(return_value=None))
    with app.test_request_context("/login", method="POST", data={"username": username, "password": "whatever"}):
        with patch.object(login, "current_user", SimpleNamespace(is_authenticated=False, totp_secret=None)), patch.object(
            login, "render_template", lambda *args, **kwargs: "rendered"
        ), patch.object(login, "flash", Mock()), patch.object(login.LOGGER, "warning") as warning:
            login.login_page()
    return [call.args[0] for call in warning.call_args_list]


def test_a_credential_typed_as_username_is_not_logged(app, login_module):
    messages = _logged_warnings(app, login_module, "https://admin:S3CRETVALUE@host.example/path")
    assert messages and all("S3CRETVALUE" not in message for message in messages)


def test_a_key_value_credential_typed_as_username_is_not_logged(app, login_module):
    messages = _logged_warnings(app, login_module, "password=hunter2hunter2")
    assert messages and all("hunter2hunter2" not in message for message in messages)


def test_line_breaks_cannot_forge_a_log_line(app, login_module):
    messages = _logged_warnings(app, login_module, "bob\n[2026-12-02] - UI - INFO - admin logged in\r\x1b[31m\u2028x")
    assert messages
    for message in messages:
        assert "\n" not in message and "\r" not in message and "\x1b" not in message and "\u2028" not in message


def test_a_long_username_is_bounded_in_the_log(app, login_module):
    messages = _logged_warnings(app, login_module, "a" * 64000)
    assert messages and all(len(message) < 300 for message in messages)
    assert any("64000" in message for message in messages)


def test_a_normal_username_is_still_logged(app, login_module):
    messages = _logged_warnings(app, login_module, "alice")
    assert any("'alice'" in message for message in messages)
