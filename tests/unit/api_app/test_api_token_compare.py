"""API_TOKEN bearer on the login route and on a guarded route: non-ASCII values are refused, never a 500."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from _api_http_helpers import ADMIN_TOKEN, _KEYPAIR

import app.auth.guard as guard_mod
import app.routers.auth as login

# A token with a non-ASCII character, and one built from environment bytes that are not UTF-8.
ACCENTED_TOKEN = "c6-test-admin-tokén"
UNDECODABLE_TOKEN = "c6-test-admin-tok\udce9n"


def app_for(monkeypatch, tmp_path, api_token):
    key = tmp_path / "private.key"
    key.write_text(repr(_KEYPAIR.private_key))
    config = SimpleNamespace(API_TOKEN=api_token, API_ROOT_PATH=None)
    monkeypatch.setattr(login, "api_config", config)
    monkeypatch.setattr(guard_mod, "api_config", config)
    monkeypatch.setattr(login, "BISCUIT_PRIVATE_KEY_FILE", key)
    db = Mock()
    db.get_api_user.return_value = {"username": "alice", "admin": True}
    monkeypatch.setattr(login, "get_api_db", lambda **_: db)
    app = FastAPI()
    app.include_router(login.router)
    app.get("/guarded", dependencies=[Depends(guard_mod.BiscuitWithAdminBearer())])(lambda: {})
    return app


def statuses(app, token: bytes):
    # ASGITransport hands the header bytes over untouched; TestClient would re-encode them as UTF-8.
    async def send():
        transport = ASGITransport(app=app, raise_app_exceptions=False, client=("127.0.0.1", 50000))
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            headers = {"Authorization": b"Bearer " + token}
            return (await client.post("/auth", headers=headers)).status_code, (await client.get("/guarded", headers=headers)).status_code

    return asyncio.run(send())


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        (ADMIN_TOKEN.encode(), 200),
        (b"wrong-token", 401),
        (b"", 401),
        (b"tok\xe9n", 401),
        ("tokén".encode(), 401),
    ],
    ids=["right", "wrong", "empty", "latin1", "utf8"],
)
def test_ascii_api_token(monkeypatch, tmp_path, token, expected):
    assert statuses(app_for(monkeypatch, tmp_path, ADMIN_TOKEN), token) == (expected, expected)


# Headers are decoded as latin-1, so those are the bytes that match a non-ASCII API_TOKEN.
@pytest.mark.parametrize(("encoding", "expected"), [("latin-1", 200), ("utf-8", 401)])
def test_non_ascii_api_token(monkeypatch, tmp_path, encoding, expected):
    app = app_for(monkeypatch, tmp_path, ACCENTED_TOKEN)
    assert statuses(app, ACCENTED_TOKEN.encode(encoding)) == (expected, expected)


def test_undecodable_api_token_refuses_without_error(monkeypatch, tmp_path):
    assert statuses(app_for(monkeypatch, tmp_path, UNDECODABLE_TOKEN), b"wrong-token") == (401, 401)
