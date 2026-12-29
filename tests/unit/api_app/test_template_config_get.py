"""``GET /configs/{service}/{type}/{name}`` finds a template's config where the listing puts it.

Real router and real database. Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app
"""

from types import SimpleNamespace

import pytest

from test_biscuit_run_limit import _KEYPAIR  # noqa: E402,F401  (bootstrap: keypair, version, key file)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.configs as configs_mod  # noqa: E402

from fixtures.seed import add_global_value, seed_minimal  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"
DATA = 'SecAction "id:1,phase:1,pass"'


@pytest.fixture
def templated(db):
    seed_minimal(db)
    assert (
        db.create_template(
            "tpl",
            plugin_id=None,
            name="Template",
            settings={"USE_REVERSE_PROXY": "yes"},
            steps=[{"title": "t", "settings": ["USE_REVERSE_PROXY"], "configs": ["modsec/anomaly_score.conf"]}],
            configs=[{"type": "modsec", "name": "anomaly_score", "data": DATA}],
        )
        == ""
    )
    add_global_value(db, setting_id="USE_TEMPLATE", value="tpl")
    return db


@pytest.fixture
def client(templated, monkeypatch):
    monkeypatch.setattr(configs_mod, "get_db", lambda: templated)
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    app = FastAPI()
    app.include_router(configs_mod.router)
    return TestClient(app, client=("127.0.0.1", 50000), headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})


def _get(client, service):
    response = client.get(f"/configs/{service}/modsec/anomaly_score")
    config = response.json().get("config") or {}
    return response.status_code, config.get("service"), config.get("template"), config.get("data")


def test_single_site_template_config_is_served_as_global(client):
    assert _get(client, "global") == (200, "global", "tpl", DATA)
    assert _get(client, "app1.example.com")[0] == 404


def test_multisite_template_config_is_served_on_the_service(client, templated):
    add_global_value(templated, setting_id="MULTISITE", value="yes")

    assert _get(client, "app1.example.com") == (200, "app1.example.com", "tpl", DATA)
    assert _get(client, "global")[0] == 404
