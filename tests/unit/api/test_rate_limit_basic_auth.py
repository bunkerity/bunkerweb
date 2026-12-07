"""A request carrying HTTP Basic credentials is charged against the auth limit, whatever its route.

Admin Basic credentials are checked on every guarded route, but the auth limit (`API_RATE_LIMIT_AUTH`, 10r/m) used to
apply to ``POST /auth`` only. A client inside the whitelist could therefore guess the admin password at the base rate
(100r/m) through any other route. The real limiter and the real dependency run here; only ``.config`` and ``.utils`` are
replaced (see ``test_rate_limit_once``).
"""

import pytest

pytest.importorskip("slowapi")
pytest.importorskip("httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from test_rate_limit_once import _load_rate_limit  # noqa: E402

BASIC = {"Authorization": "Basic YWRtaW46d3Jvbmc="}  # admin:wrong
BEARER = {"Authorization": "Bearer some-token"}


def _client(module, ip=None) -> TestClient:
    app = FastAPI()
    module.setup_rate_limiter(app)

    @app.get("/thing", dependencies=[module.limiter_dep_dynamic()])
    def thing():
        return {"ok": True}

    @app.get("/other", dependencies=[module.limiter_dep_dynamic()])
    def other():
        return {"ok": True}

    @app.post("/auth", dependencies=[module.limiter_dep_dynamic()])
    def auth():
        return {"ok": True}

    return TestClient(app, client=(ip, 50000)) if ip else TestClient(app)


def _statuses(call, count):
    return [call().status_code for _ in range(count)]


def test_basic_requests_stop_at_the_auth_limit_on_a_non_auth_route(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="100r/m", API_RATE_LIMIT_AUTH="3r/m")
    client = _client(module)

    assert _statuses(lambda: client.get("/thing", headers=BASIC), 5) == [200, 200, 200, 429, 429]


def test_the_budget_is_shared_across_routes_including_post_auth(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="100r/m", API_RATE_LIMIT_AUTH="3r/m")
    client = _client(module)

    assert client.get("/thing", headers=BASIC).status_code == 200
    assert client.get("/other", headers=BASIC).status_code == 200
    assert client.post("/auth", headers=BASIC).status_code == 200
    assert client.get("/thing", headers=BASIC).status_code == 429, "one bucket per client, not one per route"


def test_requests_without_basic_credentials_keep_the_base_limit(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="100r/m", API_RATE_LIMIT_AUTH="3r/m")
    client = _client(module)

    assert _statuses(lambda: client.get("/thing", headers=BEARER), 6) == [200] * 6
    assert _statuses(lambda: client.get("/thing"), 6) == [200] * 6


def test_a_bearer_client_does_not_spend_the_basic_budget(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="100r/m", API_RATE_LIMIT_AUTH="3r/m")
    client = _client(module)

    _statuses(lambda: client.get("/thing", headers=BEARER), 10)

    assert _statuses(lambda: client.get("/thing", headers=BASIC), 3) == [200, 200, 200]


def test_an_explicit_rule_does_not_lift_the_basic_limit(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="100r/m", API_RATE_LIMIT_AUTH="3r/m", API_RATE_LIMIT_RULES='[{"path": "/thing", "rate": "1000r/m"}]')
    client = _client(module)

    assert _statuses(lambda: client.get("/thing", headers=BASIC), 5) == [200, 200, 200, 429, 429]


def test_the_scheme_is_matched_case_insensitively(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="100r/m", API_RATE_LIMIT_AUTH="3r/m")
    client = _client(module)

    assert _statuses(lambda: client.get("/thing", headers={"Authorization": "bAsIc YWRtaW46d3Jvbmc="}), 4) == [200, 200, 200, 429]


def test_with_the_auth_limit_off_basic_requests_follow_the_base_limit(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="3r/m", API_RATE_LIMIT_AUTH="off")
    client = _client(module)

    assert _statuses(lambda: client.get("/thing", headers=BASIC), 5) == [200, 200, 200, 429, 429]


def test_exempt_networks_are_not_limited(monkeypatch):
    module = _load_rate_limit(monkeypatch, API_RATE_LIMIT="100r/m", API_RATE_LIMIT_AUTH="3r/m", API_RATE_LIMIT_EXEMPT_IPS="203.0.113.0/24")
    client = _client(module, ip="203.0.113.5")

    assert _statuses(lambda: client.get("/thing", headers=BASIC), 6) == [200] * 6
