"""The autoconf exceptions of ``PUT /global_settings/config`` belong to the verified shared bearer.

``method`` is a body field, so the route only grants the two autoconf exceptions (an unknown template and an
http-01 stranding are saved instead of refused) to the credential autoconf really uses: the ``API_TOKEN``
bearer. HTTP Basic copies the caller-chosen username into ``request.state.auth_subject``, so a Basic admin
named ``api-token`` used to look like the bearer. The real guard now records the credential type.

Real guard, real router, real Biscuit; only the database and the API user lookup are fakes.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_global_settings_credential_guard.py
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402  (bootstrap: keypair, version, key file)

from biscuit_auth import BiscuitBuilder, Fact  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.global_settings as global_settings_mod  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"
SECRET = "pw"


def _biscuit(*perms: tuple[str, str, str]) -> str:
    builder = BiscuitBuilder(
        "user({user}); time({now}); client_ip({ip}); version({version});",
        {"user": "alice", "now": datetime.now(timezone.utc), "ip": "127.0.0.1", "version": VERSION},
    )
    for rtype, rid, pname in perms:
        builder.add_fact(Fact("api_perm({rtype}, {rid}, {pname})", {"rtype": rtype, "rid": rid, "pname": pname}))
    return builder.build(_KEYPAIR.private_key).to_base64()


@pytest.fixture
def db(monkeypatch):
    fake = Mock()
    fake.get_non_default_settings.return_value = {}
    fake.unknown_template_layers.side_effect = lambda value: [(i, layer) for i, layer in enumerate(value.split(), start=1) if layer == "ghost"]
    fake.save_config.return_value = set()
    monkeypatch.setattr(global_settings_mod, "get_db", lambda: fake)
    monkeypatch.setattr(global_settings_mod, "LOGGER", Mock())
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    # A Basic admin literally named like the bearer's `auth_subject` label.
    monkeypatch.setattr(guard_mod, "get_api_db", lambda log=False: SimpleNamespace(get_api_user=lambda username, as_dict: {"admin": True, "password": b"hash"}))
    monkeypatch.setattr(guard_mod, "check_password", lambda password, _hash: password == SECRET)
    monkeypatch.setattr(guard_mod.guard, "_admin_cache", {})
    return fake


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(global_settings_mod.router)
    return TestClient(app, client=("127.0.0.1", 50000))


def _put(client, method="autoconf", **kwargs):
    return client.put("/global_settings/config", json={"config": {"USE_TEMPLATE": "low ghost"}, "method": method}, **kwargs)


def _stranding(client, **kwargs):
    config = {"SERVER_NAME": "moved.example.com", "MULTISITE": "yes", "HTTP_PORT": "8080", "moved.example.com_HTTP_PORT": "9080", "AUTO_LETS_ENCRYPT": "yes"}
    return client.put("/global_settings/config", json={"config": config, "method": "autoconf"}, **kwargs)


class TestTheGuardRecordsTheCredentialType:
    def test_the_shared_bearer_keeps_both_autoconf_exceptions(self, client, db):
        headers = {"Authorization": f"Bearer {ADMIN_TOKEN}"}

        assert _put(client, headers=headers).status_code == 200
        assert _stranding(client, headers=headers).status_code == 200
        assert db.save_config.call_count == 2

    @pytest.mark.parametrize("username", ("api-token", "alice"))
    def test_a_basic_admin_gets_the_template_refusal_whatever_its_username(self, client, db, username):
        response = _put(client, auth=(username, SECRET))

        assert response.status_code == 400, response.text
        assert 'unknown template "ghost"' in response.json()["message"]
        db.save_config.assert_not_called()

    @pytest.mark.parametrize("username", ("api-token", "alice"))
    def test_a_basic_admin_gets_the_http01_refusal_whatever_its_username(self, client, db, username):
        response = _stranding(client, auth=(username, SECRET))

        assert response.status_code == 400, response.text
        assert "moved.example.com" in response.json()["message"]
        db.save_config.assert_not_called()

    def test_a_biscuit_stays_refused_on_both(self, client, db):
        headers = {"Authorization": f"Bearer {_biscuit(('global_config', '*', 'global_config_update'))}"}

        assert _put(client, headers=headers).status_code == 400
        assert _stranding(client, headers=headers).status_code == 400
        db.save_config.assert_not_called()
