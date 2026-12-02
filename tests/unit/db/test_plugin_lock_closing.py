"""Closing items of the plugin lock lane (FIX-PLUGIN-LOCK-4).

1. The marker of a postponed removal is never accepted from a caller, whatever the casing or padding.
2. A failure at any step of one plugin's synchronisation names that plugin; a refused lock still goes out untouched.
3. A savepoint cleanup that fails discards the outer transaction: no compatibility fallback may carry on after it.
"""

import re

import pytest
from common_utils import PLUGIN_REMOVAL_PENDING_CHECKSUM  # type: ignore
from db_methods.common import (  # type: ignore
    LockRefused,
    lock_refusal_boundary,
    old_schema_error,
    savepoint_scope,
    tolerate_old_schema,
    transaction_lost,
)
from db_methods.locations import _LOCATION_LOCK_ERROR, missing_table  # type: ignore
from db_methods.plugins_update import DatabasePluginsUpdateMixin  # type: ignore
from fixtures.seed import make_external_plugin, session
from model import Plugins  # type: ignore
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from test_lock_path_review_items import _began, _failing_savepoint_rollback, _refused
from test_lock_refusal_boundary import SERVICE, _Driver, _world
import test_plugin_removal_lock_followups as base
from test_plugin_removal_lock_followups import PLAIN, PLUGIN, _clear_names, _plugins, _postpone

# The fixtures of the lane's other tests: assigned, not imported, so a test parameter does not shadow an unused import.
plugin_dir = base.plugin_dir
world = base.world

# --- 1. the reserved checksum is refused at ingestion ---------------------------------------------------------------------------


@pytest.mark.parametrize("checksum", [PLUGIN_REMOVAL_PENDING_CHECKSUM, "  Removal-Pending ", "REMOVAL-PENDING", "removal-pending\n"])
def test_a_caller_cannot_ship_the_reserved_removal_checksum(world, checksum):
    err = world.update_external_plugins([make_external_plugin("evil", checksum=checksum)], _type="external", delete_missing=False)

    assert "reserved" in err and "evil" in err, err
    assert "evil" not in _plugins(world), "nothing of a refused batch is written"


def test_a_bulk_writer_cannot_get_a_manual_plugin_deleted_through_the_empty_list_exemption(world):
    """The exploit of the review: store the marker with a normal sync, then send an empty list."""
    err = world.update_external_plugins([make_external_plugin(PLAIN, checksum=PLUGIN_REMOVAL_PENDING_CHECKSUM)], _type="external", delete_missing=False)
    assert err
    assert world.update_external_plugins([], _type="external", delete_missing=True) == ""

    assert PLAIN in _plugins(world)
    with session(world) as s:
        assert s.scalar(select(Plugins.checksum).filter_by(id=PLAIN)) != PLUGIN_REMOVAL_PENDING_CHECKSUM


def test_a_refused_batch_writes_none_of_its_plugins(world):
    err = world.update_external_plugins(
        [make_external_plugin("fine"), make_external_plugin("evil", checksum=PLUGIN_REMOVAL_PENDING_CHECKSUM)], _type="external", delete_missing=False
    )
    assert err
    assert "fine" not in _plugins(world)


def test_the_postponing_path_still_writes_the_marker(world):
    """Only the marking path writes it: a postponed removal still finishes on an empty list."""
    _postpone(world)
    with session(world) as s:
        assert s.scalar(select(Plugins.checksum).filter_by(id=PLUGIN)) == PLUGIN_REMOVAL_PENDING_CHECKSUM
    _clear_names(world)
    assert world.update_external_plugins([], _type="external", delete_missing=True) == ""
    assert _plugins(world) == {PLAIN}


# --- 2. every step of one plugin is under the naming handler -----------------------------------------------------------------


@pytest.mark.parametrize("step", ["_uep_sync_plugin_row", "_uep_prune_removed_settings", "_uep_sync_settings", "_uep_sync_jobs", "_uep_sync_plugin_page"])
def test_a_failure_of_any_step_of_an_existing_plugin_names_it(world, monkeypatch, step):
    def boom(self, *args, **kwargs):
        raise KeyError("name")

    monkeypatch.setattr(DatabasePluginsUpdateMixin, step, boom)

    err = world.update_external_plugins([make_external_plugin(PLAIN, version="2.0")], _type="external", delete_missing=False)

    assert PLAIN in err and "KeyError" in err and "nothing of this batch was written" in err, err


def test_a_failure_while_a_new_plugin_is_staged_names_it(world, monkeypatch):
    def boom(self, *args, **kwargs):
        raise KeyError("name")

    monkeypatch.setattr(DatabasePluginsUpdateMixin, "_uep_insert_plugin", boom)

    err = world.update_external_plugins([make_external_plugin("newplug")], _type="external", delete_missing=False)

    assert "newplug" in err and "nothing of this batch was written" in err, err


def test_an_isolated_failure_rolls_the_whole_batch_back(world, monkeypatch):
    def boom(self, session_, plugin, *args, **kwargs):
        if plugin["id"] == "badplug":
            raise KeyError("name")
        return original(self, session_, plugin, *args, **kwargs)

    original = DatabasePluginsUpdateMixin._uep_insert_plugin
    monkeypatch.setattr(DatabasePluginsUpdateMixin, "_uep_insert_plugin", boom)

    err = world.update_external_plugins([make_external_plugin("goodplug"), make_external_plugin("badplug")], _type="external", delete_missing=False)

    assert "badplug" in err and "goodplug" not in err, err
    assert {"goodplug", "badplug"}.isdisjoint(_plugins(world))


def test_a_refused_lock_in_any_step_is_the_retryable_text_not_the_named_error(world, monkeypatch):
    """The refusal goes to the boundary untouched, whichever step of the plugin met it."""

    def refuse(self, *args, **kwargs):
        raise OperationalError("UPDATE bw_plugins", {}, _Driver(1213, "Deadlock found when trying to get lock; try restarting transaction"))

    monkeypatch.setattr(DatabasePluginsUpdateMixin, "_uep_sync_jobs", refuse)

    err = world.update_external_plugins([make_external_plugin(PLAIN, version="2.0")], _type="external", delete_missing=False)

    assert err == _LOCATION_LOCK_ERROR, err


def test_a_plugin_without_an_id_does_not_break_the_error_that_names_it(world):
    err = world.update_external_plugins([{"name": "x", "method": "manual"}], _type="external", delete_missing=False)

    assert err and "could not be synchronised" in err, err


# --- 3. a lost transaction is fatal ------------------------------------------------------------------------------------------


def test_a_savepoint_cleanup_that_fails_marks_the_primary_error(db, request):
    _failing_savepoint_rollback(db, request)
    with db._db_session() as s:
        _began(s)
        with pytest.raises(OperationalError) as caught:
            with savepoint_scope(s):
                raise _refused(s)
    assert transaction_lost(caught.value)


def test_a_savepoint_cleanup_that_works_marks_nothing(db):
    with db._db_session() as s:
        _began(s)
        with pytest.raises(ValueError) as caught:
            with savepoint_scope(s):
                raise ValueError("body")
    assert not transaction_lost(caught.value)


def test_a_lost_transaction_is_never_an_old_schema_error(db, request):
    """The error says 'no such table': tolerated, the writer would go on with a transaction that is gone."""
    _failing_savepoint_rollback(db, request)
    missing = ProgrammingError("SELECT 1", (), _Driver(1146, "Table 'bw.bw_resource_groups' doesn't exist"))
    assert old_schema_error(missing) and missing_table(missing), "the fixture must be an old-schema error"
    with db._db_session() as s:
        _began(s)
        with pytest.raises(ProgrammingError) as caught:
            with savepoint_scope(s):
                s.execute(text("SELECT 2"))
                raise missing
    assert not old_schema_error(caught.value)
    assert not missing_table(caught.value)


def test_the_tolerance_block_marks_the_cleanup_error_it_raises(db, request):
    _failing_savepoint_rollback(db, request)
    with db._db_session() as s:
        _began(s)
        with pytest.raises(OperationalError) as caught:
            with tolerate_old_schema(s):
                s.execute(text("SELECT 2"))
                raise ProgrammingError("SELECT 1", (), _Driver(1146, "Table 'bw.bw_missing' doesn't exist"))
    assert transaction_lost(caught.value) and not old_schema_error(caught.value)


def test_the_boundary_answers_the_retryable_refusal_for_a_lost_transaction(db, request):
    """A lost transaction is the writer's to retry, like a refused lock: the boundary rolls back and answers the refusal."""
    _failing_savepoint_rollback(db, request)
    with db._db_session() as s:
        _began(s)
        with pytest.raises(LockRefused) as caught:
            with lock_refusal_boundary(s, _LOCATION_LOCK_ERROR, db.logger):
                with savepoint_scope(s):
                    s.execute(text("SELECT 2"))
                    raise ProgrammingError("SELECT 1", (), _Driver(1146, "Table 'bw.bw_resource_groups' doesn't exist"))
    assert str(caught.value) == _LOCATION_LOCK_ERROR


def test_the_boundary_still_lets_an_ordinary_error_out(db):
    with db._db_session() as s:
        with pytest.raises(ValueError):
            with lock_refusal_boundary(s, _LOCATION_LOCK_ERROR, db.logger):
                raise ValueError("not a refusal")


# SQLite and PostgreSQL compile the join as `JOIN`, MariaDB/MySQL as `INNER JOIN`
REDIRECTS = re.compile(r"FROM bw_resource_attachments (?:INNER )?JOIN bw_resources")


def _add_a_service(db):
    """A save that creates a service: its row is inserted, then the attached resources are read to check the locations."""
    config = {"MULTISITE": "yes", "SERVER_NAME": SERVICE}
    assert not isinstance(db.save_config(config, "api", changed=True), str)
    return lambda: db.save_config({**config, "SERVER_NAME": f"{SERVICE} added.example.com", "added.example.com_USE_REVERSE_PROXY": "yes"}, "api", changed=True)


def _missing_redirects_table(db, request):
    from sqlalchemy import event

    fired = []

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        flat = " ".join(statement.split())
        if REDIRECTS.search(flat):
            fired.append(flat)
            raise ProgrammingError(flat, parameters, _Driver(1146, "Table 'bw.bw_redirects' doesn't exist"))

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))
    return fired


def test_save_config_does_not_report_success_when_its_transaction_was_lost_validating_the_locations(db, monkeypatch, request):
    """An old schema (no attached resources) is tolerated; with the savepoint cleanup failed the service insert was discarded: not a success."""
    _world(db, monkeypatch)
    call = _add_a_service(db)
    fired = _missing_redirects_table(db, request)
    _failing_savepoint_rollback(db, request)

    result = call()

    assert fired, "the attached resources were never read"
    assert isinstance(result, str) and result, f"a save whose service insert was discarded answered success: {result!r}"
    assert "added.example.com" not in {service["id"] for service in db.get_services()}


def test_save_config_still_tolerates_a_missing_resources_table_when_the_cleanup_works(db, monkeypatch, request):
    _world(db, monkeypatch)
    call = _add_a_service(db)
    fired = _missing_redirects_table(db, request)

    result = call()

    assert fired
    assert not isinstance(result, str), result
    assert "added.example.com" in {service["id"] for service in db.get_services()}


def _record(ip):
    return {"ip": ip, "ban_scope": "global", "reason": "test", "date": None}


def _conflict_on_the_second_record(monkeypatch):
    """The unique conflict of the second record, raised inside its savepoint."""
    from contextlib import contextmanager

    from db_methods import bans as bans_module  # type: ignore

    real = bans_module.savepoint_scope
    calls = []

    @contextmanager
    def scope(session):
        calls.append(1)
        with real(session):
            yield
            if len(calls) == 2:
                session.execute(text("SELECT 2"))  # the SAVEPOINT is only emitted once the block runs a statement
                raise IntegrityError("INSERT INTO bw_bans", {}, _Driver("UNIQUE constraint failed: bw_bans.ip"))

    monkeypatch.setattr(bans_module, "savepoint_scope", scope)
    return calls


def test_a_ban_batch_does_not_carry_on_after_a_lost_transaction(db, request, monkeypatch):
    """A unique conflict is tolerated per record; once the savepoint cleanup lost the outer transaction the batch must fail, not report success."""
    calls = _conflict_on_the_second_record(monkeypatch)
    _failing_savepoint_rollback(db, request)

    with pytest.raises(IntegrityError) as caught:
        db.learn_bans([_record("1.2.3.4"), _record("5.6.7.8")])

    assert len(calls) == 2, "the conflict was never injected"
    assert transaction_lost(caught.value)


def test_a_ban_conflict_whose_cleanup_works_is_still_tolerated(db, monkeypatch):
    calls = _conflict_on_the_second_record(monkeypatch)

    inserted, _tombstoned = db.learn_bans([_record("1.2.3.4"), _record("5.6.7.8")])

    assert len(calls) == 2
    assert [identity["ip"] for identity in inserted] == ["1.2.3.4"]


def test_a_template_whose_group_read_lost_the_transaction_is_the_retryable_answer(db, request):
    """The template validation tolerated any error of the groups read, and went on with a transaction that was gone."""
    from sqlalchemy import event
    from test_templates import _resource_template_args, _seed_resource_group_templates

    _seed_resource_group_templates(db)
    groups = re.compile(r"^SELECT bw_resource_groups")

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        flat = " ".join(statement.split())
        if groups.search(flat):
            raise ProgrammingError(flat, parameters, _Driver("syntax error", sqlstate="42601"))

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))
    _failing_savepoint_rollback(db, request)

    result = db.create_template("valid", **_resource_template_args("BLACKLIST_IP", "@office"))

    assert result == _LOCATION_LOCK_ERROR, result
    assert "valid" not in db.get_templates()
