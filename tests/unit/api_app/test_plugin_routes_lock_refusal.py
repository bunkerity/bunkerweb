"""``PUT /plugins/external`` and ``DELETE /plugins/{id}`` answer a retryable 409 for a refused lock, and for a plugin whose template is named.

The synchronisation is one transaction, so a refused lock means nothing was written. ``delete_plugin`` refuses while a ``USE_TEMPLATE`` names a
template the plugin ships: a conflict the operator resolves by clearing the reference, not a missing plugin.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_plugin_routes_lock_refusal.py
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402,F401  (bootstrap: the guard loads its public key once, at import)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.plugins as plugins_mod  # noqa: E402
from db_methods.locations import _LOCATION_LOCK_ERROR  # type: ignore  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"


@pytest.fixture
def client(monkeypatch):
    fake = Mock()
    monkeypatch.setattr(plugins_mod, "get_db", lambda: fake)
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    app = FastAPI()
    app.include_router(plugins_mod.router)
    client = TestClient(app, client=("127.0.0.1", 50000), headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    client.db = fake
    return client


def _put(client):
    return client.put("/plugins/external", json={"plugins": [], "delete_missing": True})


def test_put_external_answers_409_for_a_refused_lock(client):
    client.db.update_external_plugins.return_value = _LOCATION_LOCK_ERROR
    response = _put(client)
    assert response.status_code == 409, response.text
    assert response.json() == {"status": "error", "message": _LOCATION_LOCK_ERROR}


def test_put_external_keeps_500_for_a_real_failure(client):
    client.db.update_external_plugins.return_value = "An error occurred while saving"
    assert _put(client).status_code == 500


def test_put_external_succeeds(client):
    client.db.update_external_plugins.return_value = ""
    assert _put(client).status_code == 200


def test_delete_plugin_answers_409_for_a_refused_lock(client):
    client.db.delete_plugin.return_value = _LOCATION_LOCK_ERROR
    response = client.delete("/plugins/myplugin")
    assert response.status_code == 409, response.text
    assert response.json()["message"] == _LOCATION_LOCK_ERROR


def test_delete_plugin_answers_409_while_its_template_is_named(client):
    message = "Plugin myplugin ships a template still named by a USE_TEMPLATE (flag by global); clear it first"
    client.db.delete_plugin.return_value = message
    response = client.delete("/plugins/myplugin")
    assert response.status_code == 409, response.text
    assert response.json()["message"] == message


def test_delete_plugin_keeps_404_for_a_missing_plugin(client):
    client.db.delete_plugin.return_value = "Plugin with id myplugin and method ui not found"
    assert client.delete("/plugins/myplugin").status_code == 404


@pytest.mark.parametrize("checksum", ["removal-pending", "  Removal-Pending\n", "REMOVAL-PENDING"])
def test_put_external_refuses_the_reserved_removal_checksum(client, checksum):
    """The marker of a postponed removal is internal: shipped by a bulk writer it would get a manual plugin deleted."""
    response = client.put("/plugins/external", json={"plugins": [{"id": "mine", "method": "manual", "checksum": checksum}], "delete_missing": False})
    assert response.status_code == 422, response.text
    assert "reserved" in response.json()["message"]
    client.db.update_external_plugins.assert_not_called()


def test_put_external_still_takes_a_real_checksum(client):
    client.db.update_external_plugins.return_value = ""
    response = client.put("/plugins/external", json={"plugins": [{"id": "mine", "method": "manual", "checksum": "a" * 64}], "delete_missing": False})
    assert response.status_code == 200, response.text
