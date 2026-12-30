"""``PUT /plugins/external`` writes ``pro`` rows for an admin only.

The API loads the extensions of a ``pro`` plugin without ``PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL``, and the checksum it verifies
comes in the same request: a caller holding ``plugin_create`` alone must not choose that label.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_plugin_pro_type_authz.py
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402  (bootstrap: the guard loads its public key once, at import)

from biscuit_auth import BiscuitBuilder, Fact  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.plugins as plugins_mod  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"


@pytest.fixture
def client(monkeypatch):
    fake = Mock()
    fake.update_external_plugins.return_value = ""
    monkeypatch.setattr(plugins_mod, "get_db", lambda: fake)
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    app = FastAPI()
    app.include_router(plugins_mod.router)
    client = TestClient(app, client=("127.0.0.1", 50000))
    client.db = fake
    return client


def _plugin_create_biscuit() -> str:
    builder = BiscuitBuilder(
        "user({u}); time({n}); client_ip({i}); version({v});", {"u": "alice", "n": datetime.now(timezone.utc), "i": "127.0.0.1", "v": VERSION}
    )
    builder.add_fact(Fact("api_perm({a},{b},{c})", {"a": "plugins", "b": "*", "c": "plugin_create"}))
    return builder.build(_KEYPAIR.private_key).to_base64()


def _put(client, token, plugin_type, **body):
    return client.put("/plugins/external", headers={"Authorization": f"Bearer {token}"}, json={"plugins": [], "_type": plugin_type} | body)


@pytest.mark.parametrize(
    "body",
    [
        {"delete_missing": False},
        {"delete_missing": True},
        # Refused before the archive is decoded: bad base64 would answer 422
        {"plugins": [{"id": "mine", "data": "not base64!"}]},
    ],
)
def test_plugin_create_cannot_write_pro_plugins(client, body):
    response = _put(client, _plugin_create_biscuit(), "pro", **body)
    assert response.status_code == 403, response.text
    client.db.update_external_plugins.assert_not_called()


def test_plugin_create_still_writes_external_plugins(client):
    assert _put(client, _plugin_create_biscuit(), "external").status_code == 200
    assert client.db.update_external_plugins.call_args.kwargs["_type"] == "external"


def test_the_shared_api_token_writes_pro_plugins(client):
    """What the scheduler sends."""
    assert _put(client, ADMIN_TOKEN, "pro").status_code == 200
    assert client.db.update_external_plugins.call_args.kwargs["_type"] == "pro"
