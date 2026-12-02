"""Only FastAPI's own documentation routes are public: no path may skip authentication by sharing a prefix with them.

The guard and the Biscuit guard used to skip every path that merely *started with* `docs_url` or
`redoc_url`, so `/docsX`, `/docs-admin/users`, or any route under a moved documentation URL
(`API_DOCS_URL=/services`) was reachable without a credential. Dev's final state (`fef923dd7`)
drops the exemption altogether: FastAPI mounts the documentation pages as plain routes outside the
guard dependency, so they never needed one.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app
"""

import asyncio
from types import SimpleNamespace

import pytest

from test_biscuit_run_limit import VERSION  # noqa: F401  (bootstrap: sys.path, key file, get_version)
from test_openapi_schema import app as real_app  # noqa: F401  (real application fixture)

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from starlette.requests import Request  # noqa: E402

import app.auth.biscuit as biscuit_mod  # noqa: E402
import app.auth.guard as guard_mod  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"

# (documentation URL, requested path): every pair shares a prefix with the URL and must be refused.
SIBLINGS = [
    ("/docs", "/docsX"),
    ("/docs", "/docsify"),
    ("/docs", "/docs-admin/users"),
    ("/redoc", "/redocX"),
    ("/s", "/services/example"),
    ("/", "/services/example"),
]


def request(path):
    return Request({"type": "http", "method": "GET", "path": path, "headers": [], "client": ("127.0.0.1", 1000), "scheme": "http", "server": ("localhost", 80)})


@pytest.mark.parametrize("kind", ["docs_url", "redoc_url"])
@pytest.mark.parametrize("url,path", SIBLINGS)
def test_admin_guard_needs_authentication_for_a_path_sharing_the_documentation_prefix(monkeypatch, kind, url, path):
    config = SimpleNamespace(API_ROOT_PATH=None, API_TOKEN=ADMIN_TOKEN, docs_url=None, redoc_url=None, openapi_url=None)
    setattr(config, kind, url)
    monkeypatch.setattr(guard_mod, "api_config", config)
    monkeypatch.setattr(biscuit_mod, "api_config", config)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(guard_mod.BiscuitWithAdminBearer()(request(path), None))
    assert caught.value.status_code == 401


@pytest.mark.parametrize("kind", ["docs_url", "redoc_url"])
@pytest.mark.parametrize("url,path", SIBLINGS)
def test_biscuit_guard_needs_authentication_for_a_path_sharing_the_documentation_prefix(monkeypatch, kind, url, path):
    config = SimpleNamespace(API_ROOT_PATH=None, API_TOKEN=None, docs_url=None, redoc_url=None, openapi_url=None, biscuit_ttl_seconds=60, check_private_ip=True)
    setattr(config, kind, url)
    monkeypatch.setattr(biscuit_mod, "api_config", config)
    with pytest.raises(HTTPException) as caught:
        biscuit_mod.guard(request(path))
    assert caught.value.status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_documentation_routes_stay_public(real_app, path):  # noqa: F811
    response = TestClient(real_app, raise_server_exceptions=False, client=("127.0.0.1", 50000)).get(path)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("value", ["/services", "/"])
@pytest.mark.parametrize("setting", ["API_DOCS_URL", "API_REDOC_URL", "API_OPENAPI_URL"])
def test_a_documentation_url_moved_over_a_management_route_leaves_it_guarded(real_app, monkeypatch, setting, value):  # noqa: F811
    # `real_app` first: it imports `app.main` against a throwaway database (the import itself builds an app and needs one).
    from app.config import api_config
    from app.main import create_app

    monkeypatch.setattr(api_config, "API_TOKEN", None)
    monkeypatch.setattr(api_config, setting, value)
    with TestClient(create_app(), client=("127.0.0.1", 5000), raise_server_exceptions=False) as client:
        for method, path in (("GET", "/services/example"), ("POST", "/services"), ("PATCH", "/services/example"), ("DELETE", "/services/example")):
            assert client.request(method, path, json={}).status_code == 401, f"{method} {path} skipped authentication"
