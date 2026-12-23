"""The setup wizard keeps and checks every server name typed (dev 09888c68c).

The form accepts a space-separated list. The route compared the whole string with the existing names, so a second name already in
use was never noticed, and ``setup.js`` posted only the first name (percent-encoded). The route now checks each name, stores them
normalised, and the script posts what was typed.

Route loading follows ``test_setup_empty_hostname.py``; the script half runs the real ``setup.js`` over a ``domino`` document and
is skipped without node and domino (``BW_TEST_DOMINO``).
"""

import importlib.util
import sys
from html import unescape
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

from flask import Flask, get_flashed_messages
from flask_login import LoginManager, UserMixin, login_user

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import PAGES, needs_dom, run_chunks  # noqa: E402


class _AdminUser(UserMixin):
    list_permissions = ("read", "write")

    def get_id(self):
        return "admin"


@pytest.fixture(scope="module")
def setup_route():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.DATA = Mock()
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main

    module_name = "app.routes._setup_server_names_test"
    route_path = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "setup.py"
    spec = importlib.util.spec_from_file_location(module_name, route_path)
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def route_app(setup_route):
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(setup_route.setup)
    manager = LoginManager()
    manager.init_app(app)
    manager.user_loader(lambda user_id: _AdminUser())
    return setup_route, app


# An admin already exists, so the admin-creation block is skipped and the POST reaches the service branch.
_BASE_FORM = {
    "theme": "light",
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


def _post(module, app, server_name, config=None):
    module.API_CLIENT.readonly = False
    module.API_CLIENT.get_admin_user.return_value = {"id": "admin", "username": "admin"}
    module.BW_CONFIG.get_config.return_value = config or {"SERVER_NAME": ""}
    module.BW_CONFIG.new_service.reset_mock()
    module.BW_CONFIG.new_service.return_value = ("", "")
    module.BW_CONFIG.edit_service.reset_mock()
    module.BW_CONFIG.edit_service.return_value = ("", "")
    module.BW_CONFIG.edit_global_conf.return_value = ("", 0)

    with app.test_request_context("/setup", method="POST", data={**_BASE_FORM, "server_name": server_name}):
        login_user(_AdminUser())
        module.setup_page()
        return [(category, unescape(message)) for category, message in get_flashed_messages(with_categories=True)]


def test_the_wizard_keeps_every_server_name_typed(route_app):
    module, app = route_app

    _post(module, app, "  ui.example.com   www.ui.example.com ")

    assert module.BW_CONFIG.new_service.call_args.args[0]["SERVER_NAME"] == "ui.example.com www.ui.example.com"
    assert module.BW_CONFIG.edit_service.call_args.args[0] == "ui.example.com www.ui.example.com"


@pytest.mark.parametrize("taken", ["other.example.com", "alias.example.com"])
def test_any_server_name_already_in_use_is_refused(route_app, taken):
    module, app = route_app
    config = {"SERVER_NAME": "other.example.com", "other.example.com_SERVER_NAME": "alias.example.com"}

    messages = _post(module, app, f"ui.example.com {taken}", config)

    assert ("error", f"The hostname {taken} is already in use.") in messages
    module.BW_CONFIG.new_service.assert_not_called()


def test_a_reserved_name_anywhere_in_the_list_is_refused(route_app):
    module, app = route_app

    messages = _post(module, app, "ui.example.com default-server")

    assert messages == [("error", module.DEFAULT_SERVER_RESERVED_MESSAGE)]
    module.BW_CONFIG.new_service.assert_not_called()


SERVER_NAMES = {
    "chunks": [
        ["\n  const getServerName = ", "\n  };\n"],
        ["\n  const getServerNames = ", '.join(" ");\n'],
    ],
    "html": "",
    "pre": "const $serverNameInput = $('<input>').val(payload);",
    "call": "return { first: decodeURIComponent(getServerName()), all: getServerNames() };",
}


@needs_dom
@pytest.mark.parametrize(
    "typed,first,posted",
    [
        ("app.example.com", "app.example.com", "app.example.com"),
        ("  app.example.com   www.app.example.com ", "app.example.com", "app.example.com www.app.example.com"),
        ("app.example.com\twww.app.example.com", "app.example.com", "app.example.com www.app.example.com"),
        ("é.example.com", "é.example.com", "é.example.com"),
    ],
)
def test_the_script_names_the_first_server_and_posts_all_of_them(tmp_path, typed, first, posted):
    out = run_chunks(tmp_path, "setup.js", SERVER_NAMES, typed)
    assert out["error"] is None
    assert out["result"] == {"first": first, "all": posted}


def test_the_form_posts_every_name_not_only_the_first():
    source = (PAGES / "setup.js").read_text(encoding="utf-8")
    assert 'formData.append("server_name", getServerNames());' in source
    assert 'formData.append("server_name", server_name);' not in source
