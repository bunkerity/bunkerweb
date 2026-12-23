"""A refusal of the request is a 400 on ``PATCH``/``POST /services``, and a failed commit is a 500 on the resource routers.

The sentences are the database layer's own (``config_save.py``, ``location_claims.py``, ``resource_group_resolver.py``).

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_save_error_status.py
"""

import pytest

from test_config_token_route import client  # noqa: E402,F401  (fixture; the import also bootstraps the guard)

import app.routers.certificates as certificates_mod  # noqa: E402
import app.routers.redirects as redirects_mod  # noqa: E402
import app.routers.services as services_mod  # noqa: E402
import app.routers.upstreams as upstreams_mod  # noqa: E402


@pytest.mark.parametrize(
    "message",
    [
        "Invalid setting a.example.com_REVERSE_PROXY_HOST: value doesn't match the regex",
        "Cannot save these reverse proxy settings: a.example.com already serves /api through an attached resource. Detach it first.",
        "Redirect old cannot serve /api on a.example.com: that path is already served by its reverse proxy configuration.",
        "Upstream pool cannot serve / on a.example.com: that path is already served by redirect old.",
        "Service a.example.com has two stream upstreams, one and two",
        "Unknown resource group @office referenced by a.example.com_WHITELIST_IP",
        "Resource group @office has no ip entries required by a.example.com_WHITELIST_IP",
    ],
)
def test_a_refused_service_save_is_a_400(client, monkeypatch, message):  # noqa: F811
    client.db.save_config.return_value = message
    monkeypatch.setattr(services_mod, "get_db", lambda: client.db)

    assert services_mod._persist_config({}).status_code == 400


def test_a_failed_service_save_stays_a_500(client, monkeypatch):  # noqa: F811
    client.db.save_config.return_value = "(sqlite3.OperationalError) disk I/O error"
    monkeypatch.setattr(services_mod, "get_db", lambda: client.db)

    assert services_mod._persist_config({}).status_code == 500


@pytest.mark.parametrize("module", [redirects_mod, upstreams_mod, certificates_mod])
def test_a_failed_commit_is_a_500(module):
    # The driver's text must not turn it into a 404 or a 409.
    response = module._error("An error occurred while updating it: key (name) already exists, row not found")

    assert response.status_code == 500
    assert module._error("An error occurred while attaching it: database is locked", 409).status_code == 500
