"""``GET /global_settings/config_token`` and the ``config_token`` of ``PUT /global_settings/config``.

The UI reaches the database only through the API, so the stale-snapshot guard of ``save_config`` has to travel over HTTP: the
UI reads the token first (the GET), builds its save, and sends the token back with the PUT. A PUT whose save the database
refused as stale answers 409, like every other retryable refusal, and nothing was written.

Real routers and the real guard; only the database is a fake.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_config_token_route.py
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402,F401  (bootstrap: the guard loads its public key once, at import)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.global_settings as global_settings_mod  # noqa: E402
from db_methods.common import STALE_CONFIG_ERROR  # type: ignore  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"


@pytest.fixture
def client(monkeypatch):
    fake = Mock()
    fake.get_config_token.return_value = "tok-1"
    fake.save_config.return_value = set()
    fake.get_non_default_settings.return_value = {}
    fake.unknown_template_layers.return_value = []
    monkeypatch.setattr(global_settings_mod, "get_db", lambda: fake)
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    app = FastAPI()
    app.include_router(global_settings_mod.router)
    client = TestClient(app, client=("127.0.0.1", 50000), headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    client.db = fake
    return client


def test_the_token_is_readable_by_a_writer(client):
    response = client.get("/global_settings/config_token")

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "success", "token": "tok-1"}


def test_the_token_is_refused_to_a_caller_who_may_not_write(client, monkeypatch):
    monkeypatch.setattr(global_settings_mod, "caller_may_write", lambda *args, **kwargs: False)

    response = client.get("/global_settings/config_token")

    assert response.status_code == 403, response.text
    client.db.get_config_token.assert_not_called()


def test_the_token_reaches_the_save(client):
    response = client.put("/global_settings/config", json={"config": {"USE_GZIP": "yes"}, "method": "ui", "config_token": "tok-1"})

    assert response.status_code == 200, response.text
    assert client.db.save_config.call_args.kwargs["config_token"] == "tok-1"


def test_a_put_with_no_token_sends_none(client):
    """The scheduler, autoconf and the RAW editor send no token: their save is a deliberate full replacement."""
    response = client.put("/global_settings/config", json={"config": {"USE_GZIP": "yes"}, "method": "ui"})

    assert response.status_code == 200, response.text
    assert "config_token" not in client.db.save_config.call_args.kwargs


def test_a_stale_save_is_a_409_with_the_retryable_text(client):
    client.db.save_config.return_value = STALE_CONFIG_ERROR

    response = client.put("/global_settings/config", json={"config": {"USE_GZIP": "yes"}, "method": "ui", "config_token": "old"})

    assert response.status_code == 409, response.text
    assert response.json() == {"status": "error", "message": STALE_CONFIG_ERROR}
