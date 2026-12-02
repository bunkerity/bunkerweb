"""Dev b35a3368e on 1.7: the admin / user e-mail survives a 2FA disable and an admin override at start.

Dev's UI wrote to the database itself and passed no e-mail, so `update_ui_user` blanked it. On 1.7 the UI only
PATCHes `/users/<name>` and the users API keeps the stored e-mail when the field is absent: the e-mail halves
are `already` (pinned below). The other half is still live: after a TOTP encryption-key change the admin's
secret is dropped, and the credential override that follows PATCHed the *old* secret straight back.
"""

import ast
import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[3]
PROFILE = ROOT / "src" / "ui" / "app" / "routes" / "profile.py"
GUNICORN = ROOT / "src" / "ui" / "utils" / "gunicorn.conf.py"
USERS_ROUTER = ROOT / "src" / "api" / "app" / "routers" / "users.py"


def _stub(name, **attributes):
    module = ModuleType(name)
    module.__path__ = []
    for key, value in attributes.items():
        setattr(module, key, value)
    return module


# ── /profile/totp-disable ──────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def profile_module():
    client = Mock()
    totp = Mock()
    stubs = {
        "app.dependencies": _stub("app.dependencies", API_CLIENT=client, DATA={}, BW_CONFIG=Mock(), BW_INSTANCES_UTILS=Mock(), LOGGER=Mock()),
        "user_agents": _stub("user_agents", parse=Mock()),
        "qrcode": _stub("qrcode", make=Mock()),
        "qrcode.main": _stub("qrcode.main", QRCode=Mock()),
        "qrcode.image": _stub("qrcode.image"),
        "qrcode.image.pil": _stub("qrcode.image.pil", PilImage=Mock()),
        "app.models.totp": _stub("app.models.totp", totp=totp),
        "app.models.webauthn": _stub(
            "app.models.webauthn",
            webauthn=Mock(),
            WebauthnCeremonyError=type("WebauthnCeremonyError", (Exception,), {}),
            WebauthnDisabledError=type("WebauthnDisabledError", (Exception,), {}),
        ),
    }
    name = "app.routes._port34_profile_totp_test"
    spec = importlib.util.spec_from_file_location(name, PROFILE)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**stubs, name: module}):
        spec.loader.exec_module(module)
        yield module, client


def test_disabling_2fa_sends_no_email_field_so_the_api_keeps_the_stored_one(profile_module, monkeypatch):
    module, client = profile_module
    client.reset_mock(return_value=True, side_effect=True)
    client.readonly = False
    monkeypatch.setattr(module, "flash", lambda *a, **k: None)
    monkeypatch.setattr(module, "_current_password_error", lambda password: None)
    monkeypatch.setattr(module.TOTP, "verify_totp", lambda *a, **k: True, raising=False)
    monkeypatch.setattr(
        module,
        "current_user",
        SimpleNamespace(get_id=lambda: "alice", email="alice@example.com", totp_secret="S", method="ui", theme="light", language="en", password="x"),
    )
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(module.profile)

    with app.test_request_context("/profile/totp-disable", method="POST", data={"password": "right", "totp_token": "123456"}):
        module.totp_disable.__wrapped__()

    kwargs = client.update_user.call_args.kwargs
    assert kwargs["totp_secret"] is None
    # an explicit e-mail would be a second source of truth; an absent one is what the API reads as "keep"
    assert kwargs.get("email") in (None, "alice@example.com")


def _users_router():
    import password_utils  # type: ignore

    class _Router:
        def __init__(self, **_kwargs):
            pass

        def get(self, *_args, **_kwargs):
            return lambda function: function

        post = patch = delete = put = get

    class _Response:
        def __init__(self, *, status_code, content):
            self.status_code = status_code
            self.content = content

    db = Mock()
    names = {
        "fastapi": ModuleType("fastapi"),
        "fastapi.responses": ModuleType("fastapi.responses"),
        "bw_users": _stub("bw_users"),
        "bw_users.routers": _stub("bw_users.routers"),
        "bw_users.auth": _stub("bw_users.auth"),
        "bw_users.auth.guard": _stub("bw_users.auth.guard", guard=object()),
        "bw_users.utils": _stub("bw_users.utils", get_db=lambda: db),
    }
    names["fastapi"].APIRouter = _Router
    names["fastapi"].Depends = lambda dependency: dependency
    names["fastapi.responses"].JSONResponse = _Response
    for attribute in ("USER_PASSWORD_RX", "gen_password_hash", "is_bcrypt_hash", "password_exceeds_bcrypt_limit"):
        setattr(names["bw_users.utils"], attribute, getattr(password_utils, attribute))
    with patch.dict(sys.modules, names):
        spec = importlib.util.spec_from_file_location("bw_users.routers.users_port34", USERS_ROUTER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module, db


def test_the_users_api_keeps_the_stored_email_when_a_patch_carries_none():
    router, db = _users_router()
    db.get_ui_user.return_value = {"password": b"h", "totp_secret": "S", "theme": "light", "email": "ops@example.com", "method": "manual", "language": "en"}
    db.update_ui_user.return_value = ""

    router.update_user("admin", router.UpdateUserRequest.model_validate({"totp_secret": None}))

    assert db.update_ui_user.call_args.kwargs["email"] == "ops@example.com"
    assert db.update_ui_user.call_args.kwargs["totp_secret"] is None


# ── gunicorn on_starting: admin block ──────────────────────────────────────────


def _admin_block():
    tree = ast.parse(GUNICORN.read_text())
    on_starting = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "on_starting")
    for node in ast.walk(on_starting):
        if isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "ADMIN_USER" and node.orelse:
            return ast.Module(body=[node], type_ignores=[])
    raise AssertionError("the `if ADMIN_USER:` block of on_starting moved")


class _ApiError(Exception):
    pass


def _run_admin_block(*, admin, invalid_keys, env):
    client = MagicMock()
    namespace = {
        "api_client": client,
        "ADMIN_USER": admin,
        "invalid_totp_encryption_keys": invalid_keys,
        "env_admin_username": env.get("ADMIN_USERNAME", ""),
        "env_admin_password": env.get("ADMIN_PASSWORD", ""),
        "getenv": lambda key, default=None: env.get(key, default),
        "LOGGER": MagicMock(),
        "ApiClientError": _ApiError,
        "ApiUnavailableError": type("ApiUnavailableError", (Exception,), {}),
        "is_bcrypt_hash": lambda value: False,
        "bcrypt_cost": lambda value: 12,
        "MIN_BCRYPT_COST": 4,
        "RECOMMENDED_BCRYPT_COST": 12,
        "check_password": lambda password, hashed: False,
        "gen_password_hash": lambda password: b"NEWHASH",
        "password_exceeds_bcrypt_limit": lambda value: False,
        "MAX_PASSWORD_BYTES": 72,
        "USER_PASSWORD_RX": SimpleNamespace(match=lambda value: True),
        "DEBUG": True,
        "ERROR_FILE": MagicMock(),
        "exit": Mock(side_effect=SystemExit),
    }
    exec(compile(_admin_block(), str(GUNICORN), "exec"), namespace)  # noqa: S102
    return client


def _admin(**overrides):
    return {
        "username": "admin",
        "password": b"HASH",
        "method": "manual",
        "theme": "light",
        "language": "en",
        "email": "ops@example.com",
        "totp_secret": "OLD",
        **overrides,
    }


def test_a_totp_key_change_clears_the_admin_secret():
    client = _run_admin_block(admin=_admin(), invalid_keys=True, env={})

    (call,) = client._patch.call_args_list
    assert call.args == ("/users/admin",)
    assert call.kwargs["json"]["totp_secret"] is None
    assert "email" not in call.kwargs["json"] or call.kwargs["json"]["email"] == "ops@example.com"


def test_a_totp_key_change_with_an_admin_override_does_not_bring_the_old_secret_back():
    client = _run_admin_block(admin=_admin(), invalid_keys=True, env={"ADMIN_USERNAME": "root2"})

    last = client._patch.call_args_list[-1]
    assert last.args == ("/users/admin",)
    assert last.kwargs["json"]["username"] == "root2"
    assert last.kwargs["json"]["totp_secret"] is None


def test_an_admin_override_without_a_key_change_keeps_the_stored_secret():
    client = _run_admin_block(admin=_admin(), invalid_keys=False, env={"ADMIN_USERNAME": "root2"})

    (call,) = client._patch.call_args_list
    assert call.kwargs["json"]["totp_secret"] == "OLD"
