"""``PUT /global_settings/config`` through the real ``Database.save_config``, not a mock.

``test_global_settings_validation.py`` pins the keyword the router passes (``refuse_unknown_templates=True``) against a
``Mock`` database, so it could not notice a keyword the real method does not accept: the PUT would have raised a
``TypeError`` on every non-autoconf save. Here the router function is called directly (the module loader of that file,
no ``TestClient``) with ``get_db`` returning the unit suite's real ``Database`` on a temporary database.
"""

import pytest
import schemas  # type: ignore
from fixtures.seed import seed_minimal

from test_global_settings_validation import BASIC_ADMIN, ROUTER, SHARED_BEARER

UNKNOWN = "ghost-template"
KNOWN = "known-template"


@pytest.fixture
def real_db(db, monkeypatch):
    seed_minimal(db)
    assert db.create_template(KNOWN, name=KNOWN, settings={"USE_REVERSE_PROXY": "yes"}, steps=[{"title": "S", "settings": ["USE_REVERSE_PROXY"]}]) == ""
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    return db


def _put(method, template, request=SHARED_BEARER):
    return ROUTER.save_config(schemas.SaveConfigRequest(config={"USE_TEMPLATE": template}, method=method), request)


def _stored_template(db):
    return db.get_config(methods=False, global_only=True).get("USE_TEMPLATE", "")


@pytest.mark.parametrize("method", ["ui", "manual", "wizard"])
def test_an_unknown_template_is_a_400_and_nothing_is_stored(real_db, method):
    response = _put(method, UNKNOWN)

    assert response.status_code == 400, response.content
    assert "unknown template" in response.content["message"]
    assert _stored_template(real_db) == ""


@pytest.mark.parametrize("method", ["manual", "wizard"])
def test_the_database_refusal_alone_is_a_400_when_the_route_check_is_stubbed_out(real_db, monkeypatch, method):
    """The race the route's own check cannot see: the keyword the router passes must reach the real refusal under the lock."""
    monkeypatch.setattr(ROUTER, "_unknown_template_error", lambda *_args: None)

    response = _put(method, UNKNOWN)

    assert response.status_code == 400, response.content
    assert "unknown template" in response.content["message"]
    assert _stored_template(real_db) == ""


def test_the_shared_bearer_naming_autoconf_may_save_a_template_that_is_not_there_yet(real_db):
    response = _put("autoconf", UNKNOWN)

    assert response.status_code == 200, response.content
    assert _stored_template(real_db) == UNKNOWN


def test_a_basic_admin_naming_autoconf_gets_the_same_400(real_db):
    response = _put("autoconf", UNKNOWN, BASIC_ADMIN)

    assert response.status_code == 400, response.content
    assert _stored_template(real_db) == ""


def test_a_known_template_is_saved(real_db):
    response = _put("ui", KNOWN)

    assert response.status_code == 200, response.content
    assert _stored_template(real_db) == KNOWN


@pytest.mark.parametrize("method", ["manual", "wizard"])
def test_a_known_template_is_accepted_by_the_real_save_under_any_method(real_db, method):
    """The call with ``refuse_unknown_templates=True`` goes through for a method the database used to leave unchecked."""
    # A whole-configuration save, so it names the seeded services: without SERVER_NAME it is refused as a wipe.
    config = {"SERVER_NAME": " ".join(service["id"] for service in real_db.get_services()), "USE_TEMPLATE": KNOWN}
    response = ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method), SHARED_BEARER)

    assert response.status_code == 200, response.content
    assert _stored_template(real_db) == KNOWN
