"""``refuse_nul`` runs before the rate limiter and the authentication guard: it reads no body that FastAPI itself leaves unread.

FastAPI reads a body before the dependencies of a route only when the route declares one.
"""

import asyncio
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from test_biscuit_run_limit import VERSION  # noqa: F401 - import bootstrap

sys.path += [str(Path(__file__).resolve().parents[3] / "src" / "common" / d) for d in ("api", "cli", "gen")]

import app.utils as api_utils  # noqa: E402

JSON = "application/json"
FORM = "application/x-www-form-urlencoded"


@pytest.fixture(scope="module")
def api():
    db = MagicMock(readonly=False)
    db.get_config.return_value = {}
    # Importing `app.main` builds an application, and its rate limiter reads the settings.
    db.get_api_user.return_value = None
    with patch.object(api_utils, "_DB_INSTANCE", db), patch.object(api_utils, "_API_DB_INSTANCE", db):
        from app.main import create_app

        yield create_app()


def _call(api, method, path, content_type, body):
    """One unauthenticated request straight through ASGI: (status, whether the body was asked for)."""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"bwapi"), (b"content-type", content_type.encode()), (b"content-length", str(len(body)).encode())],
        "client": ("127.0.0.1", 40000),
        "server": ("bwapi", 80),
        "state": {},
    }
    reads, sent = [], []

    async def receive():
        reads.append(True)
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(api(scope, receive, send))
    return sent[0]["status"], bool(reads)


@pytest.mark.parametrize(
    "method,path,content_type,body",
    [
        ("GET", "/services", JSON, b'{"a": "b"}'),
        ("GET", "/services", JSON, b'{"a": "\\u0000"}'),
        ("GET", "/services", FORM, b"a=%00"),
        ("DELETE", "/services/app1.example.com", JSON, b'{"a": "b"}'),
        # A route with a file field: FastAPI reads a form only, never a JSON body.
        ("POST", "/configs/upload", JSON, b'{"a": "b"}'),
    ],
)
def test_an_unauthenticated_body_no_route_reads_stays_unread(api, method, path, content_type, body):
    assert _call(api, method, path, content_type, body) == (401, False)


def test_fastapi_itself_reads_a_declared_body_before_authentication(api):
    assert _call(api, "POST", "/services", JSON, b'{"server_name": "a"}') == (401, True)


@pytest.mark.parametrize(
    "path,content_type,body",
    [("/services", JSON, b'{"server_name": "a\\u0000"}'), ("/configs/upload", "application/x-www-form-urlencoded", b"type=a%00")],
)
def test_a_nul_in_a_declared_body_is_still_refused(api, path, content_type, body):
    assert _call(api, "POST", path, content_type, body)[0] == 400


def test_a_nul_in_the_path_is_still_refused(api):
    assert _call(api, "GET", "/services/a\x00b", JSON, b"")[0] == 400


@pytest.mark.parametrize("content_type,body", [(FORM, b"username=a%00&password=b"), (JSON, b'{"username": "a", "password": "b\\u0000"}')])
def test_the_login_route_reads_its_own_body_and_still_refuses_a_nul(api, content_type, body):
    assert _call(api, "POST", "/auth", content_type, body) == (400, True)
