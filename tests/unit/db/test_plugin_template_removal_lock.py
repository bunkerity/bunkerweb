"""Plugin synchronisation removes a template under the location lock, and never one a ``USE_TEMPLATE`` still names.

A settings save checks that the templates it names exist, under the location lock, and commits. The synchronisation used to delete a
template (a plugin that goes away, a template file the plugin no longer ships) with no lock and no reference check, so a save that
had just seen the template left a dangling ``USE_TEMPLATE``. Decision, the one ``delete_template`` takes: a referenced template is
**refused**: it stays, with its plugin when the plugin itself is going, and the next synchronisation removes it once nothing names
it. The lock has to be taken before the first write (SQLite: ``BEGIN IMMEDIATE`` opens the transaction), so the synchronisation
starts without it and runs again, as one transaction under the lock, at the first removal it meets.
"""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from json import dumps
from threading import Event, get_ident
from time import sleep

import pytest
from fixtures.seed import make_external_plugin, seed_minimal, session
from model import Global_values, Plugins, Services_settings, Templates  # type: ignore
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from test_location_guard_templates import _dialect

from db_methods.config_save import DatabaseConfigSaveMixin  # type: ignore
from db_methods.plugins_update import DatabasePluginsUpdateMixin  # type: ignore

PLUGIN = "tplplug"
LOCK_TEXT = "Could not lock location writes. Retry the operation."


@pytest.fixture
def plugin_dir(tmp_path, monkeypatch):
    # Only the plugin under test ships templates: any other plugin has no directory.
    monkeypatch.setattr(
        DatabasePluginsUpdateMixin, "_uep_resolve_plugin_dir", lambda self, plugin_id, _type: tmp_path if plugin_id == PLUGIN else tmp_path / "none"
    )
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "flag.json").write_text(dumps({"name": "Flag", "settings": {}, "steps": []}))
    return tmp_path


@pytest.fixture
def world(db, plugin_dir):
    seed_minimal(db)
    assert db.update_external_plugins([make_external_plugin(PLUGIN)], _type="external", delete_missing=False) == ""
    assert _templates(db) == {"flag"}
    return db


def _templates(db) -> set:
    with session(db) as s:
        return set(s.scalars(select(Templates.id)))


def _plugins(db) -> set:
    with session(db) as s:
        return set(s.scalars(select(Plugins.id).filter_by(type="external")))


def _sync(db, **kwargs):
    return db.update_external_plugins([make_external_plugin(PLUGIN)], _type="external", delete_missing=False, **kwargs)


def _sync_others_only(db):
    """Another plugin is listed, this one is not: it is a missing plugin the synchronisation removes."""
    return db.update_external_plugins([make_external_plugin("other")], _type="external", delete_missing=True)


def _drop_template_file(plugin_dir, *, directory: bool) -> None:
    (plugin_dir / "templates" / "flag.json").unlink()
    if directory:
        (plugin_dir / "templates").rmdir()


def _name_globally(db, value="flag") -> None:
    with session(db) as s:
        s.add(Global_values(setting_id="USE_TEMPLATE", value=value, suffix=0, method="ui"))


def _name_in_a_service(db, value="low flag") -> None:
    with session(db) as s:
        s.add(Services_settings(service_id="app1.example.com", setting_id="USE_TEMPLATE", value=value, suffix=0, method="ui"))


def _clear_names(db) -> None:
    with session(db) as s:
        for row in [
            *s.scalars(select(Global_values).filter_by(setting_id="USE_TEMPLATE")),
            *s.scalars(select(Services_settings).filter_by(setting_id="USE_TEMPLATE")),
        ]:
            s.delete(row)


# --- the decision: a referenced template stays -------------------------------------------------


@pytest.mark.parametrize("directory", [False, True], ids=["file removed", "templates directory removed"])
def test_an_unreferenced_template_the_plugin_stops_shipping_is_removed(world, plugin_dir, directory):
    _drop_template_file(plugin_dir, directory=directory)
    assert _sync(world) == ""
    assert _templates(world) == set()


@pytest.mark.parametrize("directory", [False, True], ids=["file removed", "templates directory removed"])
@pytest.mark.parametrize("reference", ["global", "service"])
def test_a_referenced_template_the_plugin_stops_shipping_stays(world, plugin_dir, directory, reference):
    (_name_globally if reference == "global" else _name_in_a_service)(world)
    _drop_template_file(plugin_dir, directory=directory)

    assert _sync(world) == ""
    assert _templates(world) == {"flag"}, "a template a USE_TEMPLATE still names is kept, as delete_template refuses it"

    _clear_names(world)
    assert _sync(world) == ""
    assert _templates(world) == set(), "the next synchronisation removes it once nothing names it"


def test_the_template_of_a_removed_plugin_follows_it_when_nothing_names_it(world):
    assert _sync_others_only(world) == ""
    assert _plugins(world) == {"other"}
    assert _templates(world) == set()


@pytest.mark.parametrize("reference", ["global", "service"])
def test_a_plugin_whose_template_is_named_is_kept_with_it(world, reference):
    (_name_globally if reference == "global" else _name_in_a_service)(world)

    assert _sync_others_only(world) == ""
    assert _plugins(world) == {PLUGIN, "other"}
    assert _templates(world) == {"flag"}

    _clear_names(world)
    assert _sync_others_only(world) == ""
    assert _plugins(world) == {"other"}
    assert _templates(world) == set()


def test_a_name_that_is_only_a_substring_does_not_keep_the_template(world, plugin_dir):
    _name_globally(world, "flagship flags")
    _drop_template_file(plugin_dir, directory=False)
    assert _sync(world) == ""
    assert _templates(world) == set()


# --- the lock -------------------------------------------------------------------------------------


class _Statements:
    def __init__(self, db):
        self.db = db
        self.sql = []

    def __enter__(self):
        event.listen(self.db.sql_engine, "before_cursor_execute", self._record)
        return self

    def __exit__(self, *_):
        event.remove(self.db.sql_engine, "before_cursor_execute", self._record)

    def _record(self, _connection, _cursor, statement, *_rest):
        self.sql.append(" ".join(statement.split()))

    @property
    def lock_statements(self):
        return [i for i, statement in enumerate(self.sql) if statement == "BEGIN IMMEDIATE"]


@pytest.mark.parametrize("per_plugin_commit", [True, False])
def test_a_removal_runs_under_the_location_lock_taken_before_the_first_write(world, plugin_dir, per_plugin_commit):
    if _dialect(world) != "sqlite":
        pytest.skip("the statement that takes the lock is read on SQLite only")
    _drop_template_file(plugin_dir, directory=False)
    with _Statements(world) as recorded:
        assert _sync(world, per_plugin_commit=per_plugin_commit) == ""

    assert _templates(world) == set()
    # The first attempt runs without the lock and is rolled back at the removal; the one that commits starts with it.
    (lock,) = recorded.lock_statements
    assert any(statement.startswith("DELETE FROM bw_templates") for statement in recorded.sql[lock:]), recorded.sql
    assert not any(statement.startswith("DELETE FROM bw_templates") for statement in recorded.sql[:lock]), recorded.sql


def test_a_synchronisation_that_removes_no_template_never_takes_the_lock(world):
    with _Statements(world) as recorded:
        assert _sync(world) == ""
    assert recorded.lock_statements == []


class _Busy(sqlite3.OperationalError):
    sqlite_errorcode = sqlite3.SQLITE_BUSY


def test_a_lock_refused_inside_the_locked_run_is_the_retryable_answer_and_nothing_changes(world, plugin_dir):
    """The engine gives up on a row the locked run needs (here the first statement that removes the template's steps)."""
    if _dialect(world) != "sqlite":
        pytest.skip("the refusal is injected as an SQLite BUSY")
    _drop_template_file(plugin_dir, directory=False)
    locked = []

    def refuse(_connection, _cursor, statement, parameters, *_rest):
        if statement == "BEGIN IMMEDIATE":
            locked.append(statement)
        elif locked and statement.startswith("DELETE FROM bw_template_steps"):
            raise OperationalError(statement, parameters, _Busy("database is locked"))

    event.listen(world.sql_engine, "before_cursor_execute", refuse)
    try:
        assert _sync(world) == LOCK_TEXT
    finally:
        event.remove(world.sql_engine, "before_cursor_execute", refuse)
    assert locked, "the run never took the location lock"
    assert _templates(world) == {"flag"}
    assert _sync(world) == ""
    assert _templates(world) == set()


# --- both arrival orders --------------------------------------------------------------------------


def _interleave(db, owner_write, contender_write, pause):
    """Run ``owner_write``; pause it at ``pause(release)`` (after its checks, before its commit) and start ``contender_write`` there.

    SQLite has one writer at a time, so the contender is queued behind the owner's transaction: wait until it has sent its first
    write (or asked for the location lock), give it a moment to block, then let the owner go on.
    """
    owner = get_ident()
    asked = Event()
    started = []

    def observe(_connection, _cursor, statement, *_rest):
        if get_ident() != owner and statement.startswith(("BEGIN IMMEDIATE", "INSERT", "UPDATE", "DELETE")):
            asked.set()

    def release():
        if get_ident() != owner or started:
            return
        started.append(executor.submit(contender_write))
        assert asked.wait(10), "the contender never reached a write"
        sleep(0.3)

    event.listen(db.sql_engine, "before_cursor_execute", observe)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            pause(release)
            first = owner_write()
            second = started[0].result(timeout=30) if started else None
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", observe)
    return first, second


def test_a_save_that_checked_the_template_first_keeps_it(world, plugin_dir, monkeypatch):
    """The save has seen the template and holds the lock; the synchronisation queues behind it and finds the reference."""
    if _dialect(world) != "sqlite":
        pytest.skip("the interleaving waits on SQLite's single writer")
    _drop_template_file(plugin_dir, directory=False)

    original = DatabaseConfigSaveMixin._sc_cleanup_global_settings

    def pause(release):
        def cleanup(self, *args, **kwargs):
            release()
            return original(self, *args, **kwargs)

        monkeypatch.setattr(DatabaseConfigSaveMixin, "_sc_cleanup_global_settings", cleanup)

    saved, synced = _interleave(
        world,
        lambda: world.save_config({"USE_TEMPLATE": "flag"}, "ui", skip_service_management=True),
        lambda: _sync(world),
        pause,
    )

    assert isinstance(saved, set), saved
    assert synced == ""
    with session(world) as s:
        assert s.scalar(select(Global_values.value).filter_by(setting_id="USE_TEMPLATE")) == "flag"
    assert _templates(world) == {"flag"}, "the reference the save committed must not dangle"


def test_a_synchronisation_that_removed_the_template_first_refuses_the_save(world, plugin_dir, monkeypatch):
    """The synchronisation holds the lock and removes the template; the save queues behind it and finds nothing to name."""
    if _dialect(world) != "sqlite":
        pytest.skip("the interleaving waits on SQLite's single writer")
    _drop_template_file(plugin_dir, directory=False)

    original = DatabasePluginsUpdateMixin._uep_removable_templates

    def pause(release):
        def removable(self, *args, **kwargs):
            removed = original(self, *args, **kwargs)
            release()
            return removed

        monkeypatch.setattr(DatabasePluginsUpdateMixin, "_uep_removable_templates", removable)

    synced, saved = _interleave(
        world,
        lambda: _sync(world),
        lambda: world.save_config({"USE_TEMPLATE": "flag"}, "ui", skip_service_management=True),
        pause,
    )

    assert synced == ""
    assert isinstance(saved, str) and 'unknown template "flag"' in saved, saved
    assert _templates(world) == set()
    with session(world) as s:
        assert s.scalar(select(Global_values.value).filter_by(setting_id="USE_TEMPLATE")) is None
