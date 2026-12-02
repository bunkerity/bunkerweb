"""`save_config(partial=True)`: a save that names only what it changes.

`PATCH /global_settings` used to hand `save_config` the global rows the API owns plus the payload. The cleanup pass
reads every key a save omits as removed, for every row an editable method owns (`ui`, `api`, `wizard`), so each PATCH
deleted the globals saved from the Web UI or the setup wizard. A partial save writes the posted keys only, keeps every
row it does not post, still decides each posted key with the stored configuration around it (the active template), and
saves nothing for an empty payload.
"""

import pytest

from sqlalchemy import select

from fixtures.seed import add_global_value, add_setting, make_core_plugin, make_general_settings, session
from model import Global_values

pytestmark = pytest.mark.multiengine

TEMPLATE = "partial-template"


@pytest.fixture
def seeded(db):
    db.init_tables([make_general_settings(), make_core_plugin("alpha"), make_core_plugin("beta")])
    db.initialize_db("1.7.0", "Docker")
    return db


def _rows(db):
    with session(db) as s:
        return {(row.setting_id if not row.suffix else f"{row.setting_id}_{row.suffix}"): (row.value, row.method) for row in s.scalars(select(Global_values))}


def _partial(db, config, method="api", **kwargs):
    return db.save_config(config, method, changed=True, skip_service_management=True, partial=True, **kwargs)


class TestRowsThatAreNotPosted:
    @pytest.mark.parametrize("owner", ["ui", "wizard", "api", "scheduler", "autoconf"])
    def test_a_row_of_any_owner_survives_a_partial_save_of_another_key(self, seeded, owner):
        add_global_value(seeded, setting_id="ALPHA_GLOBAL", value="kept-value", method=owner)

        assert isinstance(_partial(seeded, {"BETA_GLOBAL": "posted"}), set)

        rows = _rows(seeded)
        assert rows["ALPHA_GLOBAL"] == ("kept-value", owner), f"a partial save of another key touched a {owner}-owned row"
        assert rows["BETA_GLOBAL"] == ("posted", "api")

    @pytest.mark.parametrize("owner", ["ui", "wizard"])
    def test_the_whole_config_save_still_clears_an_editable_row_it_omits(self, seeded, owner):
        """Control: `partial` is what changes the behaviour, the cleanup of a whole-config save is untouched."""
        add_global_value(seeded, setting_id="ALPHA_GLOBAL", value="stale", method=owner)

        seeded.save_config({"BETA_GLOBAL": "posted"}, "api", skip_service_management=True)

        assert "ALPHA_GLOBAL" not in _rows(seeded)

    def test_a_partial_save_of_a_key_equal_to_its_default_removes_only_that_row(self, seeded):
        add_global_value(seeded, setting_id="ALPHA_GLOBAL", value="to-reset", method="ui")
        add_global_value(seeded, setting_id="BETA_GLOBAL", value="neighbour", method="wizard")

        _partial(seeded, {"ALPHA_GLOBAL": "def"})

        assert _rows(seeded) == {"BETA_GLOBAL": ("neighbour", "wizard")}

    def test_a_posted_row_owned_by_a_sibling_editable_method_is_updated(self, seeded):
        add_global_value(seeded, setting_id="ALPHA_GLOBAL", value="old", method="ui")

        _partial(seeded, {"ALPHA_GLOBAL": "new"})

        assert _rows(seeded)["ALPHA_GLOBAL"][0] == "new"

    def test_a_posted_row_of_a_config_as_code_owner_is_refused_and_the_others_are_kept(self, seeded):
        add_global_value(seeded, setting_id="ALPHA_GLOBAL", value="declared", method="scheduler")
        add_global_value(seeded, setting_id="BETA_GLOBAL", value="from-ui", method="ui")

        _partial(seeded, {"ALPHA_GLOBAL": "overwrite"})

        assert _rows(seeded) == {"ALPHA_GLOBAL": ("declared", "scheduler"), "BETA_GLOBAL": ("from-ui", "ui")}


class TestAnEmptyPartialSave:
    def test_saves_nothing_and_flags_no_plugin(self, seeded):
        add_global_value(seeded, setting_id="ALPHA_GLOBAL", value="kept-value", method="ui")

        assert _partial(seeded, {}) == set()

        assert _rows(seeded) == {"ALPHA_GLOBAL": ("kept-value", "ui")}


class TestTheStoredConfigurationIsTheContext:
    @pytest.fixture
    def templated(self, seeded):
        add_setting(seeded, "USE_TEMPLATE", context="multisite", default="")
        assert (
            seeded.create_template(TEMPLATE, name=TEMPLATE, settings={"ALPHA_GLOBAL": "from-template"}, steps=[{"title": "S", "settings": ["ALPHA_GLOBAL"]}])
            == ""
        )
        add_global_value(seeded, setting_id="USE_TEMPLATE", value=TEMPLATE, method="ui")
        return seeded

    def test_a_posted_value_equal_to_the_default_the_stored_template_sets_writes_no_row(self, templated):
        _partial(templated, {"ALPHA_GLOBAL": "from-template"})

        assert "ALPHA_GLOBAL" not in _rows(templated), "the stored USE_TEMPLATE was not part of the decision"
        assert _rows(templated)["USE_TEMPLATE"] == (TEMPLATE, "ui")

    def test_the_same_value_is_a_row_when_no_template_is_active(self, seeded):
        """Control: without the stored template the value differs from the plugin default and is written."""
        _partial(seeded, {"ALPHA_GLOBAL": "from-template"})

        assert _rows(seeded)["ALPHA_GLOBAL"] == ("from-template", "api")

    def test_a_posted_template_is_the_one_that_decides(self, templated):
        _partial(templated, {"USE_TEMPLATE": "", "ALPHA_GLOBAL": "from-template"})

        assert _rows(templated)["ALPHA_GLOBAL"] == ("from-template", "api")
