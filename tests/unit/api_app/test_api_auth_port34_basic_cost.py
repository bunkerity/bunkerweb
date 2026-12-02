"""Basic credentials and `POST /auth` cost one bcrypt check for every username, known or not, off the event loop.

A login for an unknown (or non-admin) user returned before any hash was verified, so response time
told an attacker which usernames exist. Ported from dev's `1ade80999`.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app
"""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import Mock

from bcrypt import checkpw, gensalt, hashpw
import pytest

from test_biscuit_run_limit import VERSION  # noqa: F401  (bootstrap: sys.path, key file, get_version)

from fastapi import HTTPException  # noqa: E402
from fastapi.security import HTTPBasicCredentials  # noqa: E402
from starlette.requests import Request  # noqa: E402

import app.auth.guard as guard_module  # noqa: E402
import app.routers.auth as login_module  # noqa: E402

LOOP_THREAD = threading.get_ident()


def request(path="/services/example"):
    return Request({"type": "http", "method": "GET", "path": path, "headers": [], "client": ("127.0.0.1", 1000), "scheme": "http", "server": ("localhost", 80)})


@pytest.fixture
def spy(monkeypatch):
    """Record the thread and hash of every bcrypt check and the thread of every user lookup."""
    calls = {"check": [], "lookup": []}
    stored = hashpw(b"correct", gensalt(rounds=4))

    def check_password(password, hashed):
        calls["check"].append((threading.get_ident(), hashed))
        return hashed == stored and password == "correct"

    database = Mock()

    def get_api_user(**_kwargs):
        calls["lookup"].append(threading.get_ident())
        return database.row

    database.get_api_user.side_effect = get_api_user
    database.row = {"username": "alice", "admin": True, "password": stored}
    for module in (guard_module, login_module):
        monkeypatch.setattr(module, "check_password", check_password)
        monkeypatch.setattr(module, "get_api_db", lambda **_: database)
    monkeypatch.setattr(guard_module, "api_config", SimpleNamespace(API_ROOT_PATH=None, API_TOKEN=None, docs_url=None, redoc_url=None, openapi_url=None))
    monkeypatch.setattr(login_module, "api_config", SimpleNamespace(API_TOKEN=None))
    return calls, database, stored


def guard_call(username, password):
    guard = guard_module.BiscuitWithAdminBearer()
    return asyncio.run(guard(request(), HTTPBasicCredentials(username=username, password=password)))


def login_call(username, password):
    return asyncio.run(login_module.login(request("/auth"), HTTPBasicCredentials(username=username, password=password)))


def refused(call, username, password):
    with pytest.raises(HTTPException) as caught:
        call(username, password)
    return caught.value


@pytest.mark.parametrize("call", [guard_call, login_call])
@pytest.mark.parametrize("password", ["correct", "wrong"])
def test_bcrypt_and_user_lookup_run_off_the_event_loop(spy, call, password):
    calls, _, _ = spy
    try:
        call("alice", password)
    except HTTPException:
        pass
    assert calls["check"] and calls["lookup"]
    assert all(thread != LOOP_THREAD for thread, _ in calls["check"])
    assert all(thread != LOOP_THREAD for thread in calls["lookup"])


@pytest.mark.parametrize("call", [guard_call, login_call])
def test_an_unknown_user_spends_exactly_one_bcrypt_check_on_the_dummy_hash(spy, call):
    calls, database, _ = spy
    database.row = None
    assert refused(call, "nobody", "whatever").status_code == 401
    [(thread, hashed)] = calls["check"]
    assert thread != LOOP_THREAD
    assert hashed == guard_module.DUMMY_PASSWORD_HASH


def test_a_non_admin_user_spends_exactly_one_bcrypt_check_on_the_guard(spy):
    calls, database, _ = spy
    database.row = {"username": "bob", "admin": False, "password": b"$2b$04$notused"}
    assert refused(guard_call, "bob", "whatever").status_code == 401
    [(_, hashed)] = calls["check"]
    assert hashed == guard_module.DUMMY_PASSWORD_HASH


def test_the_login_answer_for_an_unknown_user_equals_the_one_for_a_wrong_password(spy):
    _, database, _ = spy
    wrong = refused(login_call, "alice", "wrong")
    database.row = None
    unknown = refused(login_call, "nobody", "wrong")
    assert (unknown.status_code, unknown.detail) == (wrong.status_code, wrong.detail) == (401, "Invalid credentials")


def test_dummy_hash_is_a_valid_cost_13_bcrypt_hash():
    assert guard_module.DUMMY_PASSWORD_HASH.startswith(b"$2b$13$")
    assert checkpw(b"x", guard_module.DUMMY_PASSWORD_HASH) is False


@pytest.mark.parametrize("call", [guard_call, login_call])
def test_an_empty_password_is_refused_after_one_bcrypt_check(spy, call):
    calls, _, stored = spy
    assert refused(call, "alice", "").status_code == 401
    [(thread, hashed)] = calls["check"]
    assert thread != LOOP_THREAD
    assert hashed == stored
