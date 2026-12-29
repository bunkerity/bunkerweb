"""A ``save_config`` data-loss refusal is a 409 on the routes that send a whole configuration.

A 500 would be wrong: the request is refused, and the autoconf client reads any 5xx as "the API is unavailable".

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_save_refusal_status.py
"""

from test_config_token_route import client  # noqa: E402,F401  (fixture; the import also bootstraps the guard)

import app.routers.configs as configs_mod  # noqa: E402
import app.routers.services as services_mod  # noqa: E402
from db_methods.common import RESOURCE_LOCK_ERROR  # type: ignore  # noqa: E402

REFUSAL = "Refused to save, nothing was written: it would delete all 3 global settings declared by the scheduler"


def test_put_config_answers_409(client):  # noqa: F811
    client.db.save_config.return_value = REFUSAL

    response = client.put("/global_settings/config", json={"config": {"USE_GZIP": "yes"}, "method": "ui"})

    assert response.status_code == 409, response.text
    assert response.json() == {"status": "error", "message": REFUSAL}


def test_the_single_service_save_answers_409(client, monkeypatch):  # noqa: F811
    client.db.save_config.return_value = REFUSAL
    monkeypatch.setattr(services_mod, "get_db", lambda: client.db)

    response = services_mod._persist_config({})

    assert response.status_code == 409, response.body


def test_a_refused_custom_config_save_answers_409(client, monkeypatch):  # noqa: F811
    client.db.upsert_custom_config.return_value = RESOURCE_LOCK_ERROR
    monkeypatch.setattr(configs_mod, "get_db", lambda: client.db)
    client.app.include_router(configs_mod.router)

    response = client.post("/configs", json={"service": "global", "type": "http", "name": "snip", "data": "# x"})

    assert response.status_code == 409, response.text
