"""``get_services`` reports the ``SERVER_TYPE`` a service is rendered with: its own, a template's, the global one.

The list showed ``http`` for a service that inherits ``stream``, so it was hidden from the stream pool page and accepted a
redirect.
"""

import pytest

from fixtures.seed import add_global_value, add_service_setting, add_setting, seed_multisite

pytestmark = pytest.mark.multiengine

APP1 = "app1.example.com"
APP2 = "app2.example.com"


@pytest.fixture
def seeded(db):
    seed_multisite(db)
    add_setting(db, "SERVER_TYPE", context="multisite", default="http")
    for template_id, server_type in (("streaming", "stream"), ("web", "http")):
        assert (
            db.create_template(template_id, name=template_id, settings={"SERVER_TYPE": server_type}, steps=[{"title": "S", "settings": ["SERVER_TYPE"]}]) == ""
        )
    return db


def _types(db):
    return {service["id"]: service["server_type"] for service in db.get_services(with_drafts=True)}


def test_the_global_value_is_inherited_and_the_own_row_wins(seeded):
    add_global_value(seeded, setting_id="SERVER_TYPE", value="stream")
    add_service_setting(seeded, service_id=APP1, setting_id="SERVER_TYPE", value="http")

    assert _types(seeded) == {APP1: "http", APP2: "stream"}


def test_a_template_of_the_service_wins_over_the_global_value(seeded):
    add_global_value(seeded, setting_id="SERVER_TYPE", value="stream")
    add_service_setting(seeded, service_id=APP1, setting_id="USE_TEMPLATE", value="web")

    assert _types(seeded) == {APP1: "http", APP2: "stream"}


def test_the_last_template_layer_wins(seeded):
    add_service_setting(seeded, service_id=APP1, setting_id="USE_TEMPLATE", value="web streaming")

    assert _types(seeded) == {APP1: "stream", APP2: "http"}


def test_a_global_template_is_inherited(seeded):
    add_global_value(seeded, setting_id="USE_TEMPLATE", value="streaming")

    types = _types(seeded)

    assert types == {APP1: "stream", APP2: "stream"}
    assert types[APP1] == seeded.get_config(service=APP1, methods=False)["SERVER_TYPE"]
