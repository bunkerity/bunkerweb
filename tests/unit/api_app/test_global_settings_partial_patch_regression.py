"""``PATCH /global_settings`` forwarded a partial payload to ``save_config`` as if it were the whole configuration, which deleted services.

Pins that the route saves only the patched keys, as a partial save with service management skipped.
The real-database check is ``test_global_settings_patch_keeps_other_methods``.
"""

from unittest.mock import Mock

import pytest

from _api_http_helpers import ADMIN_HEADERS, router_client

import app.routers.global_settings as global_settings


@pytest.fixture
def database():
    db = Mock()
    db.save_config.return_value = ""
    db.is_valid_setting.return_value = (True, "")
    db.get_config.return_value = {}
    return db


def test_a_partial_patch_never_manages_services(monkeypatch, database):
    client = router_client(monkeypatch, global_settings, database)

    response = client.patch("/global_settings", json={"HTTP_PORT": 8080}, headers=ADMIN_HEADERS)

    assert response.status_code == 200
    database.save_config.assert_called_once()
    saved, method = database.save_config.call_args.args[:2]
    assert (saved, method) == ({"HTTP_PORT": "8080"}, "api")
    assert database.save_config.call_args.kwargs["skip_service_management"] is True
    assert database.save_config.call_args.kwargs["partial"] is True


def test_a_patch_refused_by_a_lock_conflict_answers_409_so_the_caller_retries(monkeypatch, database):
    """The partial save takes the config write lock: a lock conflict there is a refusal to retry, not a server error."""
    database.save_config.return_value = "The configuration was being modified by another change, nothing was saved (OperationalError). Try again"
    client = router_client(monkeypatch, global_settings, database)

    response = client.patch("/global_settings", json={"HTTP_PORT": 8080}, headers=ADMIN_HEADERS)

    assert response.status_code == 409
    assert response.json()["status"] == "error"
    assert "modified by another change" in response.json()["message"]
