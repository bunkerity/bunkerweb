"""``PUT /global_settings/config`` with ``method="api"``, the method a service created through the API carries.

The UI saves a service under the method that owns it (``routes/services.py``, ``override_method``), so editing a service
created through the API sends ``api``. The schema refused it with a 422. Here the route runs against the unit suite's real
``Database``: the value is stored, the row stays ``api``-owned, and the API can edit the service again afterwards, which is
what ``PATCH /services/{id}`` does (``Database.save_config(..., "api")``).
"""

import pytest
import schemas  # type: ignore
from fixtures.seed import add_global_value, add_service, add_service_setting, seed_minimal, session

from test_global_settings_validation import ROUTER, SHARED_BEARER

SERVICE = "api.example.com"


@pytest.fixture
def real_db(db, monkeypatch):
    seed_minimal(db)
    add_global_value(db, setting_id="MULTISITE", value="yes", method="api")
    add_service(db, SERVICE, method="api")
    add_service_setting(db, service_id=SERVICE, setting_id="SERVER_NAME", value=SERVICE, method="api")
    add_service_setting(db, service_id=SERVICE, setting_id="SECURITY_MODE", value="block", method="api")
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    return db


def _stored(db):
    from model import Services_settings  # type: ignore
    from sqlalchemy import select

    with session(db) as s:
        row = s.scalars(select(Services_settings).filter_by(service_id=SERVICE, setting_id="SECURITY_MODE")).first()
        return (row.value, row.method) if row else None


def _config(db, mode):
    # The whole desired state, as the UI sends it: every service, so nothing is cleaned up.
    config = {key: str(value) for key, value in db.get_config(methods=False, with_drafts=True).items() if not isinstance(value, (dict, list))}
    config["SERVER_NAME"] = " ".join(sorted({*config.get("SERVER_NAME", "").split(), SERVICE}))
    config[f"{SERVICE}_SECURITY_MODE"] = mode
    return config


def test_a_save_naming_api_stores_the_value_and_keeps_the_row_api_owned(real_db):
    response = ROUTER.save_config(schemas.SaveConfigRequest(config=_config(real_db, "detect"), method="api"), SHARED_BEARER)

    assert response.status_code == 200, response.content
    assert _stored(real_db) == ("detect", "api")


def test_the_service_is_still_editable_through_the_api_afterwards(real_db):
    """`PATCH /services/{id}` saves under `api`: the UI save must not leave a row it would refuse."""
    assert ROUTER.save_config(schemas.SaveConfigRequest(config=_config(real_db, "detect"), method="api"), SHARED_BEARER).status_code == 200

    result = real_db.save_config(_config(real_db, "block"), "api", changed=True)

    # `block` is the default, so the API's own edit lands as "no row": the value moved, which a refused save would not do.
    assert isinstance(result, set), result
    assert _stored(real_db) is None
