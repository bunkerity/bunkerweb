"""A partial save that posts a value equal to the stored one leaves the row's owner alone.

An API client that writes back a value it read (an invalid one an operator set through the environment, say) must not turn the row
into an ``api`` row: the owner decides who may change it later, and an ``api`` row would outlive a fix made at the source.
The write sits behind ``should_update_value`` (``Database.save_config``, the ``setting_values.update({"value": ..., "method": method})`` lines).
"""

import pytest
from sqlalchemy import select

from fixtures.seed import add_global_value, make_core_plugin, make_general_settings, session
from Database import Database
from model import Global_values


@pytest.fixture
def seeded(db: Database):
    plugin = make_core_plugin(
        "other",
        settings={"OTHER": {"id": "other", "context": "multisite", "default": "def", "help": "h", "label": "L", "regex": "^.*$", "type": "text"}},
    )
    db.init_tables([make_general_settings(), plugin])
    db.initialize_db("1.7.0", "Docker")
    return db


def _row(db):
    with session(db) as s:
        row = s.scalars(select(Global_values).filter_by(setting_id="OTHER", suffix=0)).one()
        return row.value, row.method


@pytest.mark.parametrize("owner", ("scheduler", "autoconf", "ui"))
def test_an_equal_value_posted_by_the_api_keeps_the_owner(seeded, owner):
    add_global_value(seeded, setting_id="OTHER", value="kept", method=owner)

    assert isinstance(seeded.save_config({"OTHER": "kept"}, "api", skip_service_management=True, partial=True), set)

    assert _row(seeded) == ("kept", owner)


def test_a_different_value_posted_by_the_api_over_a_scheduler_row_is_refused_and_keeps_the_owner(seeded):
    add_global_value(seeded, setting_id="OTHER", value="kept", method="scheduler")

    seeded.save_config({"OTHER": "changed"}, "api", skip_service_management=True, partial=True)

    assert _row(seeded) == ("kept", "scheduler")


def test_a_different_value_posted_by_the_api_over_an_api_row_is_written(seeded):
    add_global_value(seeded, setting_id="OTHER", value="kept", method="api")

    seeded.save_config({"OTHER": "changed"}, "api", skip_service_management=True, partial=True)

    assert _row(seeded) == ("changed", "api")
