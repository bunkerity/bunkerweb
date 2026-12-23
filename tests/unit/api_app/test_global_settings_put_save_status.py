"""``PUT /global_settings/config`` answers 400 when the save refuses what the request asks for.

A client reads a 5xx as "the API is unavailable" and retries. The sentences are the ones ``save_config`` returns.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_global_settings_put_save_status.py
"""

import pytest

from test_config_token_route import client  # noqa: E402,F401  (fixture; the import also bootstraps the guard)


@pytest.mark.parametrize(
    "message",
    [
        "Invalid setting USE_GZIP: not matching regex",
        "Cannot save these reverse proxy settings: app.example.com already serves /api through an attached resource. Detach it first.",
        "Redirect old cannot serve /api on app.example.com: that path is already served by its reverse proxy configuration.",
        "Upstream pool cannot serve / on app.example.com: that path is already served by redirect old.",
        "Service app.example.com has two stream upstreams, one and two",
        "Unknown resource group @office referenced by WHITELIST_IP",
    ],
)
def test_a_refusal_of_the_request_is_400(client, message):  # noqa: F811
    client.db.save_config.return_value = message

    response = client.put("/global_settings/config", json={"config": {"USE_GZIP": "yes"}, "method": "ui"})

    assert response.status_code == 400, response.text
    assert response.json() == {"status": "error", "message": message}


@pytest.mark.parametrize(
    "message",
    [
        "An error occurred while saving the settings of service app.example.com, nothing was written: boom",
        "(sqlite3.OperationalError) disk I/O error",
    ],
)
def test_a_failed_save_stays_500(client, message):  # noqa: F811
    client.db.save_config.return_value = message

    response = client.put("/global_settings/config", json={"config": {"USE_GZIP": "yes"}, "method": "ui"})

    assert response.status_code == 500, response.text
