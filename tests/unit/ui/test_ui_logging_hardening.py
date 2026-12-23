"""What the UI writes to its log and streams from log files (dev b348ed8db).

A DEBUG line never carries form values (passwords, TOTP tokens, private keys, DNS credentials), the login
log cannot be used to forge a log line through the username, and a log-stream resume far behind the end of
the file reads at most the tail cap instead of the whole file.

Each route module is loaded on its own with `app.dependencies` stubbed, as the neighbouring route tests do.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin, login_user

ROUTES = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes"
SECRETS = ("S3cret-Passw0rd!", "123456-totp", "PRIVATE-KEY-DATA", "dns-credential-token", "zerossl-key")


def _stubs():
    dependencies = ModuleType("app.dependencies")
    for name in ("API_CLIENT", "BW_CONFIG", "BW_INSTANCES_UTILS"):
        setattr(dependencies, name, Mock())
    dependencies.DATA = {"TO_FLASH": []}
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    biscuit = ModuleType("app.models.biscuit")
    biscuit.BiscuitTokenFactory = Mock()
    biscuit.PrivateKey = Mock()
    return {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, "app.models.biscuit": biscuit}


def _load(filename, alias):
    name = f"app.routes._{alias}_logging_hardening_test"
    spec = importlib.util.spec_from_file_location(name, ROUTES / filename)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**_stubs(), name: module}):
        spec.loader.exec_module(module)
    module.LOGGER = Mock()
    return module


def _logged(module):
    """Every message the module logged, at any level, as one string."""
    logger = module.LOGGER
    calls = [c for level in ("debug", "info", "warning", "error", "exception") for c in getattr(logger, level).call_args_list]
    return "\n".join(str(c.args[0]) for c in calls if c.args)


# --------------------------------------------------------------------------- verify_data_in_form


def test_verify_data_in_form_logs_key_names_only():
    utils = _load("utils.py", "utils")
    app = Flask(__name__)
    app.secret_key = "test"

    with app.test_request_context("/x", method="POST", data={"password": SECRETS[0], "totp_token": SECRETS[1]}):
        assert utils.verify_data_in_form(data={"password": (), "totp_token": ()}, redirect_url="login") is True

    text = _logged(utils)
    assert "password" in text and "totp_token" in text, "the DEBUG line never ran"
    for secret in SECRETS:
        assert secret not in text


# --------------------------------------------------------------------------- setup wizard


class _Admin(UserMixin):
    list_permissions = ("read", "write")

    def get_id(self):
        return "admin"


def test_setup_debug_log_carries_no_form_value():
    setup = _load("setup.py", "setup")
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(setup.setup)
    manager = LoginManager()
    manager.init_app(app)
    manager.user_loader(lambda user_id: _Admin())
    setup.API_CLIENT.readonly = False
    setup.API_CLIENT.get_admin_user.return_value = {"id": "admin", "username": "admin"}
    setup.BW_CONFIG.get_config.return_value = {"SERVER_NAME": ""}
    setup.BW_CONFIG.new_service.return_value = ("", "")
    setup.BW_CONFIG.edit_service.return_value = ("", "")
    setup.BW_CONFIG.edit_global_conf.return_value = ("", 0)
    form = {
        "theme": "light",
        "server_name": "www.example.com",
        "ui_host": "http://app.example.com",
        "ui_url": "/",
        "auto_lets_encrypt": "no",
        "lets_encrypt_staging": "no",
        "lets_encrypt_wildcard": "no",
        "email_lets_encrypt": "",
        "lets_encrypt_zerossl_api_key": SECRETS[4],
        "lets_encrypt_challenge": "http",
        "lets_encrypt_profile": "classic",
        "lets_encrypt_custom_profile": "",
        "lets_encrypt_dns_provider": "",
        "lets_encrypt_dns_propagation": "default",
        "lets_encrypt_dns_credential_items": SECRETS[3],
        "use_custom_ssl": "yes",
        "custom_ssl_cert_priority": "data",
        "custom_ssl_cert_data": "CERT-DATA",
        "custom_ssl_key_data": SECRETS[2],
    }

    with app.test_request_context("/setup", method="POST", data=form):
        login_user(_Admin())
        setup.setup_page()

    text = _logged(setup)
    assert "Creating new service" in text, "the setup DEBUG line never ran"
    for secret in SECRETS:
        assert secret not in text


# --------------------------------------------------------------------------- login


def test_login_log_escapes_control_characters_in_the_username():
    login = _load("login.py", "login")
    app = Flask("bw_ui_login_logging_hardening_test")
    app.secret_key = "test"
    manager = LoginManager()
    manager.init_app(app)
    manager.user_loader(lambda user_id: None)
    app.register_blueprint(login.login)
    app.add_url_rule("/setup", endpoint="setup.setup_page", view_func=lambda: "")
    login.API_CLIENT.get_admin_user.return_value = {"username": "admin"}
    login.API_CLIENT.get_user_for_auth.side_effect = login.ApiClientError("not found", status_code=404)
    forged = 'bob"\n2026-01-01 00:00:00 | ERROR | UI | forged record\rX'

    with app.test_request_context("/login", method="POST", data={"username": forged, "password": "x"}):
        with patch.object(login, "current_user", SimpleNamespace(is_authenticated=False, totp_secret=None)), patch.object(
            login, "render_template", Mock(return_value="rendered")
        ), patch.object(login, "flash", Mock()):
            login.login_page()

    lines = [c.args[0] for c in login.LOGGER.warning.call_args_list if c.args and "Login attempt" in c.args[0]]
    assert len(lines) == 1
    assert "\n" not in lines[0] and "\r" not in lines[0]
    assert "forged record" in lines[0]


# --------------------------------------------------------------------------- log stream resume


@pytest.fixture
def logs(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("logs_route_logging_hardening_test", ROUTES / "logs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "LOGS_PATH", tmp_path)
    monkeypatch.setattr(module, "STREAM_MAX_SECONDS", -1)
    monkeypatch.setattr(module, "_active_streams", 0)
    monkeypatch.setattr(module, "REFRESH_TAIL_BYTES", 1024)
    # The log routes are administrator-only (test_reader_log_access.py): these tests drive them as one
    monkeypatch.setattr(module, "current_user", SimpleNamespace(admin=True), raising=False)
    (tmp_path / "access.log").write_text("".join(f"line {i:05d} {'x' * 40}\n" for i in range(2000)), encoding="utf-8")
    return module


def _first_frame(module, last_event_id):
    app = Flask(__name__)
    app.secret_key = "test"
    with app.test_request_context("/logs/stream?file=access.log", headers={"Last-Event-ID": last_event_id}):
        response = module.stream_logs.__wrapped__()
    frames = [json.loads(line.removeprefix("data: ")) for line in "".join(response.response).split("\n") if line.startswith("data: ")]
    return frames[0]


def test_a_resume_far_behind_the_end_reads_at_most_the_tail_cap(logs):
    frame = _first_frame(logs, "0")

    assert frame["type"] == "refresh"
    assert len(frame["content"].encode()) <= 1024


def test_a_resume_within_the_tail_cap_still_appends(logs):
    size = (logs.LOGS_PATH / "access.log").stat().st_size
    frame = _first_frame(logs, str(size - 100))

    assert frame["type"] == "append"
    assert len(frame["content"].encode()) == 100
