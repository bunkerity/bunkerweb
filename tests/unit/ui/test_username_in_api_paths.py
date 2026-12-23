"""Every username the setup wizard accepts must reach the API's user routes: real UI client, real router, real socket."""

import asyncio
import importlib.util
import sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import ModuleType
from unittest.mock import Mock, patch
from urllib.parse import unquote

import password_utils  # type: ignore
import pytest
from fastapi import APIRouter, FastAPI

from app.api_client import ApiClient  # type: ignore

ROOT = Path(__file__).resolve().parents[3]
NAMES = ["admin", "john#1", "who?me", "50%41", "ops/admin", "a b&c=d", "éàü"]
# Names that end like a route, that hold the escape itself, or that an HTTP library rewrites.
NAMES += ["ops/sessions", "ops/permissions", "ops/preferences/lang", "a~b", "a~1", "a~0/b", "/", "a%2Fb", ".", "..", "webauthn-credentials"]

_DB = Mock()
_DB.get_ui_user.side_effect = lambda username=None, **_: {"username": username, "password": "x", "admin": True}
_DB.get_ui_user_sessions.side_effect = lambda username, *_: [{"owner": username}]


def test_every_user_route_decodes_its_name():
    routes = [route for route in _router().routes if "{username" in route.path]
    assert len(routes) == 17
    for route in routes:
        assert "{username}" in route.path, route.path
        assert route.dependant.path_params[0].field_info.metadata, route.path  # codespell:ignore


def _router() -> APIRouter:
    package = "bw_users_paths"
    names = {name: ModuleType(name) for name in (package, f"{package}.routers", f"{package}.auth", f"{package}.auth.guard", f"{package}.utils")}
    for name in (package, f"{package}.routers", f"{package}.auth"):
        names[name].__path__ = []
    names[f"{package}.auth.guard"].guard = lambda: None
    utils = names[f"{package}.utils"]
    utils.get_db = lambda *args, **kwargs: _DB
    for name in ("USER_PASSWORD_RX", "gen_password_hash", "is_bcrypt_hash", "password_exceeds_bcrypt_limit"):
        setattr(utils, name, getattr(password_utils, name))
    with patch.dict(sys.modules, names):
        spec = importlib.util.spec_from_file_location(f"{package}.routers.users", ROOT / "src/api/app/routers/users.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.router


def _asgi(app, method: str, target: str, payload: bytes):
    """One request through the app, the path percent-decoded once, as uvicorn does it (the Starlette TestClient decodes twice)."""
    path, _, query = target.partition("?")
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]
    scope = {"type": "http", "method": method, "path": unquote(path), "raw_path": path.encode(), "query_string": query.encode(), "headers": headers}
    sent = []

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return sent[0]["status"], b"".join(message.get("body", b"") for message in sent[1:])


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.include_router(_router())

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # the request line reaches the app as the UI's HTTP client wrote it
            status, body = _asgi(app, self.command, self.path, self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_PATCH = do_DELETE = do_GET

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    yield ApiClient(f"http://127.0.0.1:{server.server_address[1]}", "token")
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("username", NAMES)
def test_login_lookup_finds_the_user(client, username):
    assert client.get_user_for_auth(username)["username"] == username


@pytest.mark.parametrize("username", NAMES)
def test_sessions_are_the_users_own(client, username):
    assert client.get_user_sessions(username) == [{"owner": username}]


# Every other shape of user route: the database must be asked about this account and no other.
WRITES = {
    "delete_sessions": (lambda api, name: api.delete_user_sessions(name), "delete_ui_user_old_sessions"),
    "delete_session": (lambda api, name: api.delete_user_session(name, 7), "delete_ui_user_session"),
    "login": (lambda api, name: api.mark_user_login(name, "127.0.0.1", "test"), "mark_ui_user_login"),
    "preferences": (lambda api, name: api.update_user_preferences(name, "lang", {}), "set_ui_user_preference"),
    "recovery_codes": (lambda api, name: api.refresh_recovery_codes(name, []), "refresh_ui_user_recovery_codes"),
    "passkey": (lambda api, name: api.delete_user_webauthn_credential(name, "abc"), "delete_ui_user_webauthn_credential"),
}


@pytest.mark.parametrize("route", WRITES)
@pytest.mark.parametrize("username", NAMES)
def test_an_action_on_a_user_reaches_that_user(client, username, route):
    call, method = WRITES[route]
    asked = getattr(_DB, method)
    asked.reset_mock()
    asked.return_value = 1 if route == "login" else ""  # a login answers with the session id, a string is an error

    call(client, username)

    assert asked.call_args.args[0] == username


@pytest.mark.parametrize("username", NAMES)
def test_an_update_is_stored_under_the_name_itself(client, username):
    _DB.update_ui_user.reset_mock()
    _DB.update_ui_user.return_value = ""

    client.update_user(username, theme="dark")

    assert _DB.update_ui_user.call_args.kwargs["username"] == username
