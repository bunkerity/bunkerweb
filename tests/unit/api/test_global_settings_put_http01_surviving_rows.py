"""``PUT /global_settings/config`` judges http-01 on the rows that survive the save, not on the payload alone.

A full-replace save cannot remove another component's row. With ``AUTO_LETS_ENCRYPT=yes`` owned by the scheduler, a ``ui``
save that omits it and moves a service's ``HTTP_PORT`` leaves that service unable to answer the challenge.
"""

import pytest
import schemas  # type: ignore
from fixtures.seed import add_global_value, add_service, add_setting, seed_minimal

from test_global_settings_validation import ROUTER, SHARED_BEARER

SERVICE = "a.example.com"


@pytest.fixture
def real_db(db, monkeypatch):
    seed_minimal(db)
    add_setting(db, "AUTO_LETS_ENCRYPT", context="multisite", default="no")
    add_setting(db, "HTTP_PORT", context="multisite", default="8080", multiple="listen-http")
    add_service(db, SERVICE, method="ui")
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    return db


def _put(config):
    return ROUTER.save_config(schemas.SaveConfigRequest(config={"MULTISITE": "yes", "SERVER_NAME": SERVICE, **config}, method="ui"), SHARED_BEARER)


def test_a_surviving_scheduler_row_is_judged(real_db):
    add_global_value(real_db, setting_id="AUTO_LETS_ENCRYPT", value="yes", method="scheduler")

    response = _put({f"{SERVICE}_HTTP_PORT": "9000"})

    assert response.status_code == 400, response.content
    assert "http cannot work" in response.content["message"]


def test_a_row_the_save_removes_is_not_judged(real_db):
    add_global_value(real_db, setting_id="AUTO_LETS_ENCRYPT", value="yes", method="ui")

    response = _put({f"{SERVICE}_HTTP_PORT": "9000"})

    assert response.status_code == 200, response.content
