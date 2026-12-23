"""``DELETE`` and ``convert`` on a service another method owns are refused: ``save_config(method="api")`` leaves that row as it is."""

import pytest

from test_services_rename_keeps_configs import OLD, ROUTER, live_db  # noqa: F401

pytestmark = pytest.mark.slow

OWNED = "owned.example.com"


@pytest.fixture(params=["scheduler", "autoconf", "manual"])
def owned_db(live_db, request):  # noqa: F811
    conf = {key: value for key, value in live_db.get_non_default_settings(methods=False, with_drafts=True).items() if not key.endswith("IS_DRAFT")}
    conf["SERVER_NAME"] = f"{conf['SERVER_NAME']} {OWNED}"
    conf[f"{OWNED}_USE_REVERSE_PROXY"] = "yes"
    explicit = {"explicit_keys": set(conf)} if request.param == "scheduler" else {}
    assert not isinstance(live_db.save_config(conf, request.param, changed=False, **explicit), str)
    return live_db


def _row(db, service):
    return next((item for item in db.get_services(with_drafts=True) if item["id"] == service), None)


def test_delete_is_refused_and_keeps_the_service(owned_db):
    response = ROUTER.delete_service(OWNED)

    assert response.status_code == 409, response.content
    assert OWNED in response.content["message"]
    assert _row(owned_db, OWNED) is not None


def test_converting_to_draft_is_refused(owned_db):
    response = ROUTER.convert_service(OWNED, convert_to="draft", mode=None)

    assert response.status_code == 409, response.content
    assert not _row(owned_db, OWNED)["is_draft"]


def test_converting_to_the_current_status_still_answers_200(owned_db):
    assert ROUTER.convert_service(OWNED, convert_to="online", mode=None).status_code == 200


def test_an_api_service_is_still_drafted_and_deleted(owned_db):
    assert ROUTER.convert_service(OLD, convert_to="draft", mode=None).status_code == 200
    assert _row(owned_db, OLD)["is_draft"]
    assert ROUTER.delete_service(OLD).status_code == 200
    assert _row(owned_db, OLD) is None
