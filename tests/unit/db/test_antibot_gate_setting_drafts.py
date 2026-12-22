"""The antibot save gate and RAW-editor setting drafts, on a real database.

The gate must judge what ``save_config`` will apply. These tests pin the three facts it relies on:
the snapshots the write paths read hold no setting draft, a value posted for a drafted row the save does not
name is not written, and the gate (``antibot_refusals_for``) reaches the same verdict as the stored result.
"""

import pytest

import antibot_settings  # type: ignore
from antibot_settings import antibot_refusals_for, drafted_antibot_keys, own_stored_config  # type: ignore
from fixtures.seed import make_core_plugin, make_general_settings, session
from model import Services_settings

pytestmark = pytest.mark.slow

SERVICE = "app.example.com"


def _antibot_settings():
    def setting(name, default):
        return {"id": name.lower().replace("_", "-"), "context": "multisite", "default": default, "help": "h", "label": "L", "regex": "^.*$", "type": "text"}

    return {name: setting(name, default) for name, default in (("USE_ANTIBOT", "no"), ("ANTIBOT_HCAPTCHA_SITEKEY", ""), ("ANTIBOT_HCAPTCHA_SECRET", ""))}


@pytest.fixture
def seeded(db):
    db.init_tables([make_general_settings(), make_core_plugin("antibot", settings=_antibot_settings())])
    db.initialize_db("1.7.0", "Docker")
    return db


def _config(extra=None):
    return {"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_SERVER_NAME": SERVICE} | (extra or {})


def _save(db, config, **kwargs):
    result = db.save_config(config, "ui", **kwargs)
    assert isinstance(result, set), result


def _stored(db):
    return db.get_non_default_settings(methods=False, with_drafts=True)


def test_the_gate_snapshot_holds_no_setting_draft(seeded):
    _save(seeded, _config({f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}), draft_settings={f"{SERVICE}_USE_ANTIBOT": True})

    assert f"{SERVICE}_USE_ANTIBOT" not in _stored(seeded)
    assert drafted_antibot_keys(seeded) == {f"{SERVICE}_USE_ANTIBOT"}


def test_a_value_posted_for_an_unaddressed_drafted_row_is_not_written(seeded):
    _save(seeded, _config({f"{SERVICE}_USE_ANTIBOT": "no"}), draft_settings={f"{SERVICE}_USE_ANTIBOT": True})
    config = _config({f"{SERVICE}_USE_ANTIBOT": "hcaptcha"})

    assert antibot_refusals_for(seeded, config, [SERVICE], _stored(seeded)) == {}
    _save(seeded, config)

    with session(seeded) as s:
        row = s.query(Services_settings).filter_by(service_id=SERVICE, setting_id="USE_ANTIBOT").one()
        assert (row.value, bool(row.is_draft)) == ("no", True)
    assert seeded.get_config()[f"{SERVICE}_USE_ANTIBOT"] == "no"


def test_activating_the_draft_is_judged_as_the_change_it_is(seeded):
    _save(seeded, _config({f"{SERVICE}_USE_ANTIBOT": "hcaptcha"}), draft_settings={f"{SERVICE}_USE_ANTIBOT": True})
    config = _config({f"{SERVICE}_USE_ANTIBOT": "hcaptcha"})

    refusals = antibot_refusals_for(seeded, config, [SERVICE], _stored(seeded), {f"{SERVICE}_USE_ANTIBOT": False})
    assert list(refusals) == [SERVICE] and "ANTIBOT_HCAPTCHA_SITEKEY" in refusals[SERVICE]


# --- the layers the gate keeps apart: declared, stored, and the copies a multisite read makes -----


def test_declared_defaults_carry_no_stored_row(seeded):
    """``get_config(global_only=True)`` answers the STORED value; the gate needs the declared one."""
    _save(seeded, _config({"ANTIBOT_HCAPTCHA_SITEKEY": "stored-key"}))

    assert seeded.get_config(global_only=True)["ANTIBOT_HCAPTCHA_SITEKEY"] == "stored-key"
    assert seeded.get_setting_defaults(["ANTIBOT_HCAPTCHA_SITEKEY", "USE_ANTIBOT", "NOT_A_SETTING"]) == {"ANTIBOT_HCAPTCHA_SITEKEY": "", "USE_ANTIBOT": "no"}


def test_own_stored_config_drops_the_inherited_copies_only(seeded):
    """The non-default snapshot repeats a stored global value under every service prefix: a blanked global must not be shadowed by it."""
    _save(seeded, _config({"ANTIBOT_HCAPTCHA_SITEKEY": "global-key", f"{SERVICE}_ANTIBOT_HCAPTCHA_SECRET": "own-secret"}))

    assert _stored(seeded)[f"{SERVICE}_ANTIBOT_HCAPTCHA_SITEKEY"] == "global-key"
    own = own_stored_config(seeded)
    assert f"{SERVICE}_ANTIBOT_HCAPTCHA_SITEKEY" not in own
    assert own["ANTIBOT_HCAPTCHA_SITEKEY"] == "global-key"
    assert own[f"{SERVICE}_ANTIBOT_HCAPTCHA_SECRET"] == "own-secret"
    assert SERVICE in own["SERVER_NAME"].split()


def test_the_editable_methods_the_gate_assumes_are_the_ones_cleanup_uses():
    from db_methods.common import EDITABLE_METHODS

    assert antibot_settings._EDITABLE_METHODS == EDITABLE_METHODS
