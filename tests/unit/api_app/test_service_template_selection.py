"""``POST`` and ``PATCH /services`` keep the template the client names, even when it is the global one.

Real router and real database. Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app
"""

from types import SimpleNamespace

import pytest

from test_biscuit_run_limit import _KEYPAIR  # noqa: E402,F401  (bootstrap: keypair, version, key file)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.services as services_mod  # noqa: E402
import app.utils as utils_mod  # noqa: E402

from fixtures.seed import add_global_value, add_setting, seed_minimal  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"


@pytest.fixture
def templated(db):
    seed_minimal(db)
    add_setting(db, "MAX_CLIENT_SIZE", context="multisite", default="10m")
    assert db.create_template("tpl", name="Template", settings={"MAX_CLIENT_SIZE": "100m"}, steps=[{"title": "t", "settings": ["MAX_CLIENT_SIZE"]}]) == ""
    add_global_value(db, setting_id="MULTISITE", value="yes")
    add_global_value(db, setting_id="USE_TEMPLATE", value="tpl")
    return db


@pytest.fixture
def client(templated, monkeypatch):
    monkeypatch.setattr(services_mod, "get_db", lambda: templated)
    monkeypatch.setattr(utils_mod, "get_db", lambda: templated)
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    app = FastAPI()
    app.include_router(services_mod.router)
    return TestClient(app, client=("127.0.0.1", 50000), headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})


@pytest.mark.parametrize("verb", ["post", "patch"])
def test_named_global_template_still_beats_a_later_global_value(client, templated, verb):
    if verb == "post":
        service = "app2.example.com"
        response = client.post("/services", json={"server_name": service, "variables": {"USE_TEMPLATE": "tpl"}})
    else:
        service = "app1.example.com"
        response = client.patch(f"/services/{service}", json={"variables": {"USE_TEMPLATE": "tpl"}})
    assert response.status_code == 200, response.text
    assert templated.save_config({"MAX_CLIENT_SIZE": "5m"}, "api", skip_service_management=True, partial=True)
    assert templated.get_config(methods=False, service=service)["MAX_CLIENT_SIZE"] == "100m"


@pytest.mark.parametrize("zero_first", [False, True], ids=["base-first", "zero-first"])
@pytest.mark.parametrize("verb", ["post", "patch"])
def test_a_posted_zero_suffixed_value_wins_over_the_base_key(client, templated, verb, zero_first):
    add_setting(templated, "PROXY_HOST", context="multisite", default="", multiple="proxy")
    posted = [("PROXY_HOST", "http://base"), ("PROXY_HOST_0", "http://zero")]
    variables = dict(reversed(posted) if zero_first else posted)
    if verb == "post":
        service = "app2.example.com"
        response = client.post("/services", json={"server_name": service, "variables": variables})
    else:
        service = "app1.example.com"
        response = client.patch(f"/services/{service}", json={"variables": {"PROXY_HOST": "http://old"}})
        assert response.status_code == 200, response.text
        response = client.patch(f"/services/{service}", json={"variables": variables})
    assert response.status_code == 200, response.text
    assert templated.get_config(methods=False, service=service)["PROXY_HOST"] == "http://zero"

    response = client.patch(f"/services/{service}", json={"variables": {"PROXY_HOST_0": "http://next"}})
    assert response.status_code == 200, response.text
    assert templated.get_config(methods=False, service=service)["PROXY_HOST"] == "http://next"
