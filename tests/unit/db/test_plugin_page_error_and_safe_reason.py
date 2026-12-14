"""FIX-PLUGIN-LOCK-5.

1. An error while archiving a plugin's page reaches the handler that rolls the batch back and names the plugin: the settings the earlier
   steps had pruned come back, and the answer is not a success.
2. The answer and the log line of a failed plugin carry the exception class and, for a database error, the engine's code and the
   constraint or table the driver names: never the statement, its parameters or the driver's message (a setting default can be a secret).
"""

import logging
from types import SimpleNamespace

import pytest
from db_methods import plugins_update as plugins_update_module  # type: ignore
from db_methods.plugins_update import safe_error_reason  # type: ignore
from fixtures.seed import make_external_plugin, session
from model import Global_values, Plugin_pages, Plugins, Settings  # type: ignore
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
import test_plugin_removal_lock_followups as base
from test_plugin_removal_lock_followups import PLUGIN, _plugins

plugin_dir = base.plugin_dir
world = base.world

SECRET = "S3CR3T-DEFAULT-VALUE"
SETTING = "TPLPLUG_GLOBAL"


def _save_a_value(db):
    with session(db) as s:
        s.add(Global_values(setting_id=SETTING, value="kept", suffix=0, method="ui"))


def _values(db):
    with session(db) as s:
        return set(s.scalars(select(Global_values.value).filter_by(setting_id=SETTING)))


# --- 1. the page step ------------------------------------------------------------------------------------------------------------


def test_an_archive_error_rolls_back_the_pruned_settings_and_names_the_plugin(world, plugin_dir, monkeypatch):
    (plugin_dir / "ui").mkdir()
    (plugin_dir / "ui" / "page.html").write_text("x")
    _save_a_value(world)

    def unreadable(path):
        raise OSError("Permission denied: page.html")

    monkeypatch.setattr(plugins_update_module, "create_plugin_tar_gz", unreadable)

    # A new version with no settings left: the prune of step 3 deletes the saved value, then the page step fails.
    update = make_external_plugin(PLUGIN, version="2.0", checksum="newsum")
    update["settings"] = {}
    err = world.update_external_plugins([update], _type="external", delete_missing=False)

    assert PLUGIN in err and "OSError" in err and "nothing of this batch was written" in err, err
    assert _values(world) == {"kept"}, "the prune of the same plugin must not be committed"
    with session(world) as s:
        assert s.scalar(select(Settings.id).filter_by(id=SETTING)) == SETTING
        assert s.scalar(select(Plugins.version).filter_by(id=PLUGIN)) == "1.0"
        assert s.scalar(select(Plugin_pages.plugin_id).filter_by(plugin_id=PLUGIN)) is None


def test_a_removed_ui_dir_still_drops_the_stored_page(world, plugin_dir):
    """The no-error path is unchanged: a plugin that no longer ships ``ui/`` loses its page."""
    (plugin_dir / "ui").mkdir()
    (plugin_dir / "ui" / "page.html").write_text("x")
    assert world.update_external_plugins([make_external_plugin(PLUGIN, version="1.1", checksum="s1")], _type="external", delete_missing=False) == ""
    with session(world) as s:
        assert s.scalar(select(Plugin_pages.plugin_id).filter_by(plugin_id=PLUGIN)) == PLUGIN

    (plugin_dir / "ui" / "page.html").unlink()
    (plugin_dir / "ui").rmdir()
    assert world.update_external_plugins([make_external_plugin(PLUGIN, version="1.2", checksum="s2")], _type="external", delete_missing=False) == ""
    with session(world) as s:
        assert s.scalar(select(Plugin_pages.plugin_id).filter_by(plugin_id=PLUGIN)) is None


# --- 2. the error text -----------------------------------------------------------------------------------------------------------


def test_a_uniqueness_rejection_does_not_print_the_default_it_carried(world, caplog):
    """A real engine error: a second plugin declares an existing setting id with a secret default."""
    clash = make_external_plugin("otherplug")
    clash["settings"] = {
        "OTHERPLUG_GLOBAL": {"id": "tplplug-global", "context": "global", "default": SECRET, "help": "h", "label": "L", "regex": "^.*$", "type": "text"}
    }

    with caplog.at_level(logging.DEBUG):
        err = world.update_external_plugins([clash], _type="external", delete_missing=False)

    assert 'Plugin "otherplug" could not be synchronised' in err and "IntegrityError" in err, err
    assert SECRET not in err and "INSERT" not in err and "bw_settings" not in err.split("IntegrityError", 1)[0], err
    assert SECRET not in caplog.text, "the log line must not carry it either"
    assert "otherplug" not in _plugins(world)


def test_the_commit_and_delete_and_toggle_answers_carry_no_engine_text(world, monkeypatch):
    """Every other ``str(e)`` of the plugin methods that a commit can feed."""

    def fail(self):
        raise IntegrityError("UPDATE bw_plugins SET x=?", (SECRET,), Exception(f"duplicate {SECRET}"))

    from sqlalchemy.orm import Session

    monkeypatch.setattr(Session, "commit", fail)

    answers = [
        world.delete_plugin("plainplug", "manual"),
        world.set_plugin_enabled("plainplug", False),
        world.update_external_plugins([make_external_plugin("plainplug", version="9.0", checksum="zz")], _type="external", delete_missing=False),
    ]
    for answer in answers:
        assert answer and SECRET not in answer and "UPDATE" not in answer, answer
        assert "IntegrityError" in answer, answer


class _Orig(Exception):
    def __init__(self, *args, diag=None, **attrs):
        super().__init__(*args)
        self.diag = diag
        self.__dict__.update(attrs)


@pytest.mark.parametrize(
    ("error", "expected", "forbidden"),
    [
        (KeyError(SECRET), "KeyError", SECRET),
        (ValueError(f"bad {SECRET}"), "ValueError", SECRET),
        (IntegrityError(f"INSERT ... {SECRET}", (SECRET,), _Orig(1062, f"Duplicate entry '{SECRET}'")), "IntegrityError (code=1062)", SECRET),
        (
            IntegrityError("INSERT", (SECRET,), _Orig(diag=SimpleNamespace(constraint_name="bw_settings_pkey", table_name="bw_settings"), sqlstate="23505")),
            "IntegrityError (code=23505, constraint=bw_settings_pkey, table=bw_settings)",
            SECRET,
        ),
        (
            IntegrityError("INSERT", (SECRET,), _Orig(diag=SimpleNamespace(constraint_name=f"x'{SECRET}'; DROP", table_name=None), sqlstate="23505")),
            "IntegrityError (code=23505)",
            SECRET,
        ),
        (OperationalError("SELECT", (SECRET,), _Orig(1146, f"Table '{SECRET}' doesn't exist")), "OperationalError (code=1146)", SECRET),
    ],
)
def test_safe_error_reason(error, expected, forbidden):
    reason = safe_error_reason(error)
    assert reason == expected, reason
    assert forbidden not in reason


# --- 3. FIX-PLUGIN-LOCK-6: a NEW plugin whose page cannot be archived -------------------------------------------------------------


def test_a_new_plugin_whose_page_cannot_be_archived_writes_nothing_of_the_batch(world, tmp_path, monkeypatch):
    new_dir = tmp_path / "newplug-dir"
    (new_dir / "ui").mkdir(parents=True)
    (new_dir / "ui" / "page.html").write_text("x")
    # A second, healthy new plugin follows the failing one in the same batch.
    monkeypatch.setattr(
        plugins_update_module.DatabasePluginsUpdateMixin,
        "_uep_resolve_plugin_dir",
        lambda self, plugin_id, _type: new_dir if plugin_id == "newplug" else tmp_path / "none",
    )

    def unreadable(path):
        raise OSError("Permission denied: page.html")

    monkeypatch.setattr(plugins_update_module, "create_plugin_tar_gz", unreadable)

    broken = make_external_plugin("newplug")
    broken["page"] = True
    err = world.update_external_plugins([broken, make_external_plugin("healthyplug")], _type="external", delete_missing=False)

    assert 'Plugin "newplug" could not be synchronised, nothing of this batch was written' in err and "OSError" in err, err
    assert "Permission denied" not in err, "the answer carries the class only"
    assert {"newplug", "healthyplug"}.isdisjoint(_plugins(world))
    with session(world) as s:
        assert s.scalar(select(Plugin_pages.plugin_id).filter_by(plugin_id="newplug")) is None
        assert s.scalar(select(Settings.id).filter(Settings.plugin_id.in_(("newplug", "healthyplug")))) is None


def test_a_new_plugin_without_a_ui_dir_is_still_inserted_without_a_page(world, tmp_path, monkeypatch):
    monkeypatch.setattr(plugins_update_module.DatabasePluginsUpdateMixin, "_uep_resolve_plugin_dir", lambda self, plugin_id, _type: tmp_path / "none")
    plain = make_external_plugin("nouiplug")
    plain["page"] = True

    assert world.update_external_plugins([plain], _type="external", delete_missing=False) == ""
    assert "nouiplug" in _plugins(world)
    with session(world) as s:
        assert s.scalar(select(Plugin_pages.plugin_id).filter_by(plugin_id="nouiplug")) is None
