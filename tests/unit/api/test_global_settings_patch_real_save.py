"""``PATCH /global_settings`` through the real ``Database.save_config``, not a mock.

Three defects of the write, each invisible to a ``Mock`` database:

- the payload was merged with the rows the API owns and handed over as the whole configuration, so the save read every
  global row the Web UI or the setup wizard had written as removed and deleted it;
- every key of the payload was judged, so a client that read a value stored under an older, looser rule and wrote it back
  unchanged was refused;
- the port settings the scheduler copies into the instance rows (``API_HTTP_PORT``, ``API_HTTPS_PORT``) only had to match
  ``^\\d+$``, so ``70000`` was stored and made ``API.from_instance`` raise on every instance round.

The router function is called directly (the module loader of ``test_global_settings_validation.py``) with ``get_db``
returning the unit suite's real ``Database`` on a temporary database.
"""

import pytest
import schemas  # type: ignore
from fixtures.seed import add_global_value, add_setting, seed_minimal, session
from model import Global_values  # type: ignore
from sqlalchemy import select

from test_global_settings_validation import ROUTER


@pytest.fixture
def real_db(db, monkeypatch):
    seed_minimal(db)
    for setting_id in ("TEXT_A", "TEXT_B"):
        add_setting(db, setting_id, context="global", default="")
    add_setting(db, "WORD_ONLY", context="global", regex="^[a-z]*$", default="")
    add_setting(db, "API_HTTP_PORT", context="global", type="number", regex="^\\d+$", default="5000")
    add_setting(db, "API_HTTPS_PORT", context="global", type="number", regex="^\\d+$", default="5443")
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    return db


def _patch(**settings):
    return ROUTER.update_global_settings(schemas.GlobalSettingsUpdate(settings))


def _rows(db):
    with session(db) as s:
        return {row.setting_id: (row.value, row.method) for row in s.scalars(select(Global_values))}


@pytest.mark.parametrize("owner", ["ui", "wizard"])
def test_a_patch_keeps_the_global_rows_saved_from_the_web_ui_and_the_wizard(real_db, owner):
    add_global_value(real_db, setting_id="TEXT_A", value="saved-elsewhere", method=owner)

    response = _patch(TEXT_B="patched")

    assert response.status_code == 200, response.content
    assert _rows(real_db) == {"TEXT_A": ("saved-elsewhere", owner), "TEXT_B": ("patched", "api")}


def test_a_patch_keeps_the_rows_the_api_wrote_before(real_db):
    assert _patch(TEXT_A="first").status_code == 200

    assert _patch(TEXT_B="second").status_code == 200

    assert _rows(real_db) == {"TEXT_A": ("first", "api"), "TEXT_B": ("second", "api")}


def test_a_patch_resets_only_the_key_it_names(real_db):
    add_global_value(real_db, setting_id="TEXT_A", value="to-reset", method="ui")
    add_global_value(real_db, setting_id="TEXT_B", value="neighbour", method="wizard")

    assert _patch(TEXT_A="").status_code == 200

    assert _rows(real_db) == {"TEXT_B": ("neighbour", "wizard")}


class TestOnlyWhatChangesIsJudged:
    def test_a_stored_value_that_fails_its_rule_and_is_sent_back_as_read_is_not_refused(self, real_db):
        add_global_value(real_db, setting_id="WORD_ONLY", value="Stored-Under-An-Older-Rule", method="ui")

        response = _patch(WORD_ONLY="Stored-Under-An-Older-Rule", TEXT_B="patched")

        assert response.status_code == 200, response.content
        assert _rows(real_db)["TEXT_B"] == ("patched", "api")

    def test_a_changed_value_that_fails_its_rule_is_refused_with_the_key_named(self, real_db):
        add_global_value(real_db, setting_id="WORD_ONLY", value="Stored-Under-An-Older-Rule", method="ui")

        response = _patch(WORD_ONLY="STILL-NOT-A-WORD")

        assert response.status_code == 400
        assert "WORD_ONLY" in response.content["message"]
        assert _rows(real_db)["WORD_ONLY"][0] == "Stored-Under-An-Older-Rule"


class TestTheApiPortsAreRanges:
    @pytest.mark.parametrize("setting", ["API_HTTP_PORT", "API_HTTPS_PORT"])
    @pytest.mark.parametrize("value", ["70000", "65536", "0", "00"])
    def test_a_port_outside_1_65535_is_refused_and_nothing_is_stored(self, real_db, setting, value):
        response = _patch(**{setting: value})

        assert response.status_code == 400
        assert setting in response.content["message"]
        assert setting not in _rows(real_db)

    @pytest.mark.parametrize("value", ["1", "8080", "65535"])
    def test_a_port_in_range_is_stored(self, real_db, value):
        assert _patch(API_HTTP_PORT=value).status_code == 200

        assert _rows(real_db)["API_HTTP_PORT"] == (value, "api")

    def test_a_stored_out_of_range_port_sent_back_unchanged_is_not_refused(self, real_db):
        add_global_value(real_db, setting_id="API_HTTP_PORT", value="70000", method="ui")

        assert _patch(API_HTTP_PORT="70000", TEXT_B="patched").status_code == 200

    def test_the_message_never_holds_the_value(self, real_db):
        response = _patch(API_HTTP_PORT="70000")

        assert "70000" not in response.content["message"]
