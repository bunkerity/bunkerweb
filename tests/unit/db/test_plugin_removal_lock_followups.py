"""Plugin removal keeps its lock, its references and its own changes (review items of the plugin lock lane).

1. A plugin that ships no template is removed under the location lock too: a template added and named after the lookup would otherwise be
   cascade-deleted with it.
2. ``delete_plugin`` (the web UI's removal) takes the lock and refuses while a ``USE_TEMPLATE`` names a template the plugin ships.
3. The synchronisation is one transaction: a refused lock leaves the changes of the plugins synchronised before the removal unwritten.
4. The template scan's restart rolls back to a savepoint, never the caller's transaction.
5. A plugin kept because its template is named drops its archive and checksum, so the files are not materialised again and the removal
   can finish once nothing names the template.
6. A lock the engine refuses in the first, unlocked pass answers the retryable text, never raw contention text.
7. The caller's manifest is never mutated, at any depth, so a run again after a stale scan starts from the original.
8. A removal postponed for a named template finishes on an empty list (the scan has nothing else to send); an empty list still wipes nothing else.
"""

import copy
import logging

import sqlite3
from json import dumps

import pytest
from common_utils import PLUGIN_REMOVAL_PENDING_CHECKSUM  # type: ignore
from fixtures.seed import make_external_plugin, seed_minimal, session
from model import Global_values, Metadata, Plugins, Services_settings, Templates  # type: ignore
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm.exc import StaleDataError
from test_location_guard_templates import _dialect

from db_methods.plugins_update import DatabasePluginsUpdateMixin  # type: ignore

PLUGIN = "tplplug"
PLAIN = "plainplug"
LOCK_TEXT = "Could not lock location writes. Retry the operation."


@pytest.fixture
def plugin_dir(tmp_path, monkeypatch):
    # Only PLUGIN ships a template: every other plugin has no directory.
    monkeypatch.setattr(
        DatabasePluginsUpdateMixin, "_uep_resolve_plugin_dir", lambda self, plugin_id, _type: tmp_path if plugin_id == PLUGIN else tmp_path / "none"
    )
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "flag.json").write_text(dumps({"name": "Flag", "settings": {}, "steps": []}))
    return tmp_path


@pytest.fixture
def world(db, plugin_dir):
    seed_minimal(db)
    assert db.update_external_plugins([make_external_plugin(PLUGIN), make_external_plugin(PLAIN)], _type="external", delete_missing=False) == ""
    return db


def _plugins(db) -> set:
    with session(db) as s:
        return set(s.scalars(select(Plugins.id).filter_by(type="external")))


def _templates(db) -> set:
    with session(db) as s:
        return set(s.scalars(select(Templates.id)))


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


class _Busy(sqlite3.OperationalError):
    sqlite_errorcode = sqlite3.SQLITE_BUSY


# --- 1. a plugin without a template is removed under the lock --------------------------------------


def test_removing_a_plugin_that_ships_no_template_takes_the_location_lock_before_deleting_it(world):
    if _dialect(world) != "sqlite":
        pytest.skip("the statement that takes the lock is read on SQLite only")
    with _Statements(world) as recorded:
        # PLAIN is missing from the list, and it owns no template: the lookup of the templates to remove is empty.
        assert world.update_external_plugins([make_external_plugin(PLUGIN)], _type="external", delete_missing=True) == ""

    assert PLAIN not in _plugins(world)
    (lock,) = recorded.lock_statements
    assert any(statement.startswith("DELETE FROM bw_plugins") for statement in recorded.sql[lock:]), recorded.sql
    assert not any(statement.startswith("DELETE FROM bw_plugins") for statement in recorded.sql[:lock]), recorded.sql


# --- 2. delete_plugin -----------------------------------------------------------------------------


@pytest.mark.parametrize("reference", ["global", "service"])
def test_delete_plugin_refuses_while_a_template_it_ships_is_named(world, reference):
    (_name_globally if reference == "global" else _name_in_a_service)(world)

    err = world.delete_plugin(PLUGIN, "manual")
    assert "still named by a USE_TEMPLATE" in err and "flag" in err, err
    assert PLUGIN in _plugins(world) and _templates(world) == {"flag"}

    _clear_names(world)
    assert world.delete_plugin(PLUGIN, "manual") == ""
    assert PLUGIN not in _plugins(world) and _templates(world) == set()


def test_delete_plugin_without_a_template_is_unaffected_by_a_reference_to_another_one(world):
    _name_globally(world, "flag")
    assert world.delete_plugin(PLAIN, "manual") == ""
    assert _plugins(world) == {PLUGIN}


def test_delete_plugin_runs_under_the_location_lock_taken_before_the_first_write(world):
    if _dialect(world) != "sqlite":
        pytest.skip("the statement that takes the lock is read on SQLite only")
    with _Statements(world) as recorded:
        assert world.delete_plugin(PLAIN, "manual") == ""
    (lock,) = recorded.lock_statements
    assert any(statement.startswith("DELETE FROM bw_plugins") for statement in recorded.sql[lock:]), recorded.sql
    assert not any(statement.startswith(("DELETE", "UPDATE", "INSERT")) for statement in recorded.sql[:lock]), recorded.sql


def test_delete_plugin_answers_the_retryable_text_when_the_lock_is_refused(world):
    if _dialect(world) != "sqlite":
        pytest.skip("the refusal is injected as an SQLite BUSY")

    def refuse(_connection, _cursor, statement, parameters, *_rest):
        if statement == "BEGIN IMMEDIATE":
            raise OperationalError(statement, parameters, _Busy("database is locked"))

    event.listen(world.sql_engine, "before_cursor_execute", refuse)
    try:
        assert world.delete_plugin(PLAIN, "manual") == LOCK_TEXT
    finally:
        event.remove(world.sql_engine, "before_cursor_execute", refuse)
    assert PLAIN in _plugins(world)


def test_delete_plugin_still_reports_a_missing_plugin(world):
    assert "not found" in world.delete_plugin("nothere", "manual")


# --- 3. the synchronisation is one transaction -----------------------------------------------------


def test_a_refused_removal_lock_leaves_the_plugins_synchronised_before_it_unwritten(world, plugin_dir):
    """PLAIN changes (version bump), then PLUGIN's template goes: the removal needs the lock, it is refused, and nothing is written."""
    if _dialect(world) != "sqlite":
        pytest.skip("the refusal is injected as an SQLite BUSY")
    (plugin_dir / "templates" / "flag.json").unlink()
    plugins = [make_external_plugin(PLAIN, version="2.0"), make_external_plugin(PLUGIN)]

    def refuse(_connection, _cursor, statement, parameters, *_rest):
        if statement == "BEGIN IMMEDIATE":
            raise OperationalError(statement, parameters, _Busy("database is locked"))

    event.listen(world.sql_engine, "before_cursor_execute", refuse)
    try:
        assert world.update_external_plugins(plugins, _type="external", delete_missing=False) == LOCK_TEXT
    finally:
        event.remove(world.sql_engine, "before_cursor_execute", refuse)

    with session(world) as s:
        assert s.scalar(select(Plugins.version).filter_by(id=PLAIN)) == "1.0", "an earlier plugin's change survived the refusal"
    assert _templates(world) == {"flag"}

    plugins = [make_external_plugin(PLAIN, version="2.0"), make_external_plugin(PLUGIN)]
    assert world.update_external_plugins(plugins, _type="external", delete_missing=False) == ""
    with session(world) as s:
        assert s.scalar(select(Plugins.version).filter_by(id=PLAIN)) == "2.0"
    assert _templates(world) == set()


# --- 4. the scan's restart must not roll back the caller's transaction ----------------------------


def _stale_scan(world, monkeypatch, times):
    original = world._it_scan_template_settings
    calls = []

    def scan(session_):
        calls.append(1)
        if len(calls) <= times:
            raise StaleDataError("a replaced row")
        return original(session_)

    monkeypatch.setattr(world, "_it_scan_template_settings", scan)
    return calls


def test_a_stale_template_scan_runs_the_whole_synchronisation_again_and_loses_nothing(world, monkeypatch):
    """The scan's own restart used to roll back the synchronisation's staged changes, then report success without them."""
    calls = _stale_scan(world, monkeypatch, times=1)

    plugins = [make_external_plugin(PLAIN, version="2.0"), make_external_plugin(PLUGIN), make_external_plugin("added")]
    assert world.update_external_plugins(plugins, _type="external", delete_missing=False) == ""

    assert len(calls) == 2, "the scan was not run again"
    assert "added" in _plugins(world), "a plugin the synchronisation staged was lost"
    with session(world) as s:
        assert s.scalar(select(Plugins.version).filter_by(id=PLAIN)) == "2.0", "an update the synchronisation staged was lost"


def test_a_scan_stale_twice_is_reported_and_writes_nothing(world, monkeypatch):
    _stale_scan(world, monkeypatch, times=2)

    err = world.update_external_plugins([make_external_plugin(PLAIN, version="2.0")], _type="external", delete_missing=False)

    assert err, "a failed synchronisation answered success"
    with session(world) as s:
        assert s.scalar(select(Plugins.version).filter_by(id=PLAIN)) == "1.0"


# --- 5. a kept plugin stays uninstalled ----------------------------------------------------------


def _row(db, plugin_id):
    with session(db) as s:
        return s.execute(select(Plugins.data, Plugins.checksum).filter_by(id=plugin_id)).first()


def test_a_plugin_kept_for_its_named_template_drops_its_archive_and_finishes_going_once_nothing_names_it(world):
    _name_globally(world)
    assert _row(world, PLUGIN).checksum == "extsum"

    # PLUGIN is missing from the list, PLAIN is listed: the removal is postponed, the archive is not restored later.
    assert world.update_external_plugins([make_external_plugin(PLAIN)], _type="external", delete_missing=True) == ""
    assert PLUGIN in _plugins(world) and _templates(world) == {"flag"}
    row = _row(world, PLUGIN)
    assert row.checksum == PLUGIN_REMOVAL_PENDING_CHECKSUM and not row.data, "the kept plugin would be materialised again and read as installed"
    assert [p["data"] for p in world.get_plugins(_type="external", with_data=True) if p["id"] == PLUGIN] == [None]

    _clear_names(world)
    assert world.update_external_plugins([make_external_plugin(PLAIN)], _type="external", delete_missing=True) == ""
    assert _plugins(world) == {PLAIN}
    assert _templates(world) == set()


def test_a_plugin_kept_twice_does_not_flag_a_change_again(world):
    _name_globally(world)
    assert world.update_external_plugins([make_external_plugin(PLAIN)], _type="external", delete_missing=True) == ""
    with world._db_session() as s:
        metadata = s.get(Metadata, 1)
        metadata.external_plugins_changed = False
        s.commit()

    assert world.update_external_plugins([make_external_plugin(PLAIN)], _type="external", delete_missing=True) == ""
    with session(world) as s:
        assert s.get(Metadata, 1).external_plugins_changed is False


# --- 6. the first, unlocked pass is behind the refusal boundary too -------------------------------


@pytest.mark.parametrize("statement_start", ["UPDATE bw_plugins", "UPDATE bw_metadata"])
def test_a_lock_refused_in_the_unlocked_first_pass_answers_the_retryable_text(world, statement_start):
    if _dialect(world) != "sqlite":
        pytest.skip("the refusal is injected as an SQLite BUSY")

    def refuse(_connection, _cursor, statement, parameters, *_rest):
        if statement.startswith(statement_start):
            raise OperationalError(statement, parameters, _Busy("database is locked"))

    event.listen(world.sql_engine, "before_cursor_execute", refuse)
    try:
        # Nothing is removed, so the pass never takes the location lock: the refusal comes from the plain session.
        assert (
            world.update_external_plugins([make_external_plugin(PLAIN, version="2.0"), make_external_plugin(PLUGIN)], _type="external", delete_missing=False)
            == LOCK_TEXT
        )
    finally:
        event.remove(world.sql_engine, "before_cursor_execute", refuse)

    with session(world) as s:
        assert s.scalar(select(Plugins.version).filter_by(id=PLAIN)) == "1.0"


# --- 7. the caller's manifest is immutable --------------------------------------------------------


def _manifest_with_a_new_plugin():
    added = make_external_plugin("added")
    added["jobs"] = [{"name": "added-job", "file": "added.py", "every": "hour", "reload": False, "async": False}]
    return [make_external_plugin(PLAIN, version="2.0"), added]


def test_the_caller_manifest_is_not_mutated_and_a_stale_scan_reruns_from_the_original(world, monkeypatch):
    """The first pass popped ``file`` and ``async`` out of the shared nested job dict: the rerun died with ``KeyError('file')``."""
    calls = _stale_scan(world, monkeypatch, times=1)
    manifest = _manifest_with_a_new_plugin()
    snapshot = copy.deepcopy(manifest)

    assert world.update_external_plugins(manifest, _type="external", delete_missing=False) == ""

    assert len(calls) == 2, "the scan was not run again"
    assert manifest == snapshot, "the caller's nested manifest data was changed"
    assert "added" in _plugins(world)


def test_the_caller_manifest_is_not_mutated_when_the_run_goes_again_under_the_lock(world):
    manifest = _manifest_with_a_new_plugin()
    snapshot = copy.deepcopy(manifest)

    # PLUGIN is missing: the removal reruns the whole pass under the lock.
    assert world.update_external_plugins([*manifest], _type="external", delete_missing=True) == ""

    assert manifest == snapshot
    assert _plugins(world) == {PLAIN, "added"}


# --- 8. a postponed removal finishes on an empty list ---------------------------------------------


def _postpone(world) -> None:
    _name_globally(world)
    assert world.update_external_plugins([make_external_plugin(PLAIN)], _type="external", delete_missing=True) == ""
    assert _row(world, PLUGIN).checksum == PLUGIN_REMOVAL_PENDING_CHECKSUM


def test_a_postponed_removal_finishes_on_an_empty_list_once_nothing_names_the_template(world):
    _postpone(world)
    _clear_names(world)

    assert world.update_external_plugins([], _type="external", delete_missing=True, preserve_ids={PLAIN}) == ""

    assert _plugins(world) == {PLAIN}
    assert _templates(world) == set()


def test_a_postponed_removal_on_an_empty_list_changes_nothing_and_says_nothing_while_the_template_is_named(world, caplog):
    _postpone(world)
    with world._db_session() as s:
        s.get(Metadata, 1).external_plugins_changed = False
        s.commit()

    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        assert world.update_external_plugins([], _type="external", delete_missing=True, preserve_ids={PLAIN}) == ""

    assert PLUGIN in _plugins(world) and _templates(world) == {"flag"}
    with session(world) as s:
        assert s.get(Metadata, 1).external_plugins_changed is False
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_an_empty_list_still_wipes_nothing_that_was_not_marked_for_removal(world):
    """The data-loss guard is intact: PLAIN is missing and was never marked, so it stays, whether or not a marked plugin goes."""
    _postpone(world)
    _clear_names(world)

    assert world.update_external_plugins([], _type="external", delete_missing=True) == ""

    assert _plugins(world) == {PLAIN}, "the marked plugin goes, the unmarked one is refused"
    assert world.update_external_plugins([], _type="external", delete_missing=True) == ""
    assert _plugins(world) == {PLAIN}


# --- 9. only the postponing path marks a removal --------------------------------------------------


def _null_both(db, plugin_id) -> None:
    with session(db) as s:
        s.execute(Plugins.__table__.update().where(Plugins.id == plugin_id).values(data=None, checksum=None))


@pytest.mark.parametrize("keep_archive", [True, False], ids=["archive-no-checksum", "no-archive-no-checksum"])
def test_a_manual_plugin_with_no_checksum_survives_an_empty_sync(world, keep_archive):
    """A manual plugin registered without a checksum (with or without its archive) was read as 'removal pending' and deleted."""
    assert world.update_external_plugins([make_external_plugin("nosum", checksum=None)], _type="external", delete_missing=False) == ""
    if not keep_archive:
        _null_both(world, "nosum")

    assert world.update_external_plugins([], _type="external", delete_missing=True, preserve_ids={PLUGIN, PLAIN}) == ""

    assert "nosum" in _plugins(world)


def test_a_manual_pro_plugin_cleared_by_a_licence_loss_survives_an_empty_sync(world):
    """``only_clear_metadata`` (pro licence loss) leaves data and checksum NULL on a manual pro plugin: not a removal decision."""
    assert world.update_external_plugins([make_external_plugin("propl")], _type="pro", delete_missing=False) == ""
    assert world.update_external_plugins([], _type="pro", only_clear_metadata=True) == ""
    row = _row(world, "propl")
    assert row.checksum is None and not row.data

    assert world.update_external_plugins([], _type="pro", delete_missing=True) == ""

    with session(world) as s:
        assert s.scalar(select(Plugins.id).filter_by(id="propl")) == "propl"


def test_a_cleared_plugin_is_not_marked_and_a_marked_one_still_goes(world):
    """The marker is a value only the postponing path writes: it still finishes the removal, and a NULL one is left alone."""
    _postpone(world)
    assert world.update_external_plugins([make_external_plugin("nosum", checksum=None)], _type="external", delete_missing=False) == ""
    _clear_names(world)

    assert world.update_external_plugins([], _type="external", delete_missing=True) == ""

    assert _plugins(world) == {PLAIN, "nosum"}


# --- 10. a hard error names the plugin ------------------------------------------------------------


def test_a_hard_error_names_the_plugin_that_caused_it_and_the_log_does_too(world, monkeypatch):
    def boom(self, session_, plugin, *args, **kwargs):
        if plugin["id"] == "badplug":
            raise ValueError("template file is not valid")
        return False

    monkeypatch.setattr(DatabasePluginsUpdateMixin, "_uep_insert_templates", boom)
    plugins = [make_external_plugin("goodplug"), make_external_plugin("badplug")]

    logged = []
    monkeypatch.setattr(world.logger, "error", lambda message, *args, **kwargs: logged.append(message))
    err = world.update_external_plugins(plugins, _type="external", delete_missing=False)

    assert "badplug" in err and "ValueError" in err and "template file is not valid" not in err, err
    assert "goodplug" not in err
    assert any("badplug" in message for message in logged), logged
    assert {"goodplug", "badplug"}.isdisjoint(_plugins(world)), "the batch is still one transaction"


def test_a_hard_error_of_an_existing_plugin_names_it_too(world, monkeypatch):
    def boom(self, *args, **kwargs):
        raise ValueError("template file is not valid")

    monkeypatch.setattr(DatabasePluginsUpdateMixin, "_uep_sync_templates", boom)

    err = world.update_external_plugins([make_external_plugin(PLAIN, version="2.0")], _type="external", delete_missing=False)

    assert PLAIN in err and "ValueError" in err and "template file is not valid" not in err, err


def test_a_row_the_engine_refuses_at_the_end_of_a_plugin_names_that_plugin(world, monkeypatch):
    """The templates of every plugin used to be flushed once at the very end, where the failing plugin was no longer known."""
    from sqlalchemy.exc import IntegrityError

    original = world._uep_insert_templates

    def boom(session_, plugin, *args, **kwargs):
        original(session_, plugin, *args, **kwargs)
        if plugin["id"] == "badplug":
            raise IntegrityError("INSERT INTO bw_templates", {}, Exception("value too long"))

    monkeypatch.setattr(world, "_uep_insert_templates", boom)

    err = world.update_external_plugins([make_external_plugin("badplug")], _type="external", delete_missing=False)

    assert "badplug" in err and "IntegrityError" in err and "value too long" not in err, err
