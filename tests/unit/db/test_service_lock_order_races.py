"""The three row-lock inversions the earlier lock-order pass left open, as two-connection probes.

Each probe pauses the first writer at the statement where the OLD order deadlocks on PostgreSQL,
MariaDB and MySQL, and starts the second writer there:

* ``delete_services`` against ``attach_certificate``: the delete removed the attachment rows and
  then wanted the service row the attach already held (the attach wants the attachment rows).
* ``save_config`` against ``attach_workflow``: the save wrote the flag rows and then the service
  row; the attach holds the service row and wants the flag row.
* two ``save_workflow_definition`` calls on disjoint services that reference one group: on
  MariaDB and MySQL each held the shared lock the foreign-key check takes on the ``workflows``
  plugin row and then waited for the other to let go so the flag ``UPDATE`` could take it
  exclusively.

With the single order (Services rows, then the parent rows, then the flag rows, the plugin row of
a usage writer before the group and usage rows) the second writer waits at its first lock and both
finish. SQLite has one writer slot and cannot deadlock, so there the probes check the outcome and
the order the writers wait in; the server engines are where they fail on the old order.

Run on the server engines with::

    .venv-unit/bin/pytest tests/unit/db/test_service_lock_order_races.py --db-engines=postgresql,mariadb -s

(the queue probes ``pg_stat_activity`` and ``INNODB_TRX`` are written from the engines'
documentation and have not run against a server).
"""

from itertools import count

import pytest
import test_certificate_workflow_delete_race as race_module
from fixtures.seed import seed_minimal, session
from model import Metadata, ResourceAttachments, ResourceGroupUsages, Services  # type: ignore
from sqlalchemy import event
from test_certificate_workflow_delete_race import LOCK_REFUSAL, _race
from test_location_guard_templates import SERVICE, _assert_lock_released, _dialect
from test_resource_lock_order import (  # noqa: F401  (render_for_update_on_sqlite is a fixture the probes share with the order tests)
    SA,
    SB,
    _certificate,
    _definition,
    _group_rule,
    _ok,
    _save_world,
    _stored,
    _world,
    render_for_update_on_sqlite,
)


@pytest.fixture
def waits_on(monkeypatch, render_for_update_on_sqlite):  # noqa: F811
    """Which statement is a writer's first lock: ``FOR UPDATE`` on ``table`` (SQLite also has its writer slot, and prints ``FOR UPDATE`` as a comment)."""

    def choose(table: str) -> None:
        def is_lock(dialect: str, statement: str) -> bool:
            if dialect == "sqlite" and statement == "BEGIN IMMEDIATE":
                return True
            return table in " ".join(statement.split()) and "FOR UPDATE" in statement

        monkeypatch.setattr(race_module, "_is_resource_lock", is_lock)

    return choose


def _pause_after_statement(request, db, prefix: str):
    """Pause the first writer right after the first statement that starts with ``prefix``."""

    def pause(after_preflight):
        fired = []

        def listener(_connection, _cursor, statement, _parameters, _context, _executemany):
            if not fired and " ".join(statement.split()).startswith(prefix):
                fired.append(True)
                after_preflight()

        event.listen(db.sql_engine, "after_cursor_execute", listener)
        request.addfinalizer(lambda: event.remove(db.sql_engine, "after_cursor_execute", listener))

    return pause


def _attachments(db, service_id: str) -> int:
    with session(db) as s:
        return s.query(ResourceAttachments).filter_by(service_id=service_id).count()


def _usages(db) -> int:
    with session(db) as s:
        return s.query(ResourceGroupUsages).count()


def _services(db) -> set:
    with session(db) as s:
        return {row.id for row in s.query(Services).all()}


def test_deleting_a_service_serializes_with_attaching_to_it(db, monkeypatch, request, waits_on):
    waits_on("bw_services")
    _world(db, monkeypatch)
    first_certificate = _certificate(db, attached=True, name="held")
    second_certificate = _certificate(db, name="late")

    delete = lambda: db.delete_services([SERVICE])  # noqa: E731
    attach = lambda: db.attach_certificate(second_certificate, SERVICE)  # noqa: E731
    results = _race(db, delete, attach, _pause_after_statement(request, db, "DELETE FROM bw_resource_attachments"))

    # The delete won: the attach finds the service gone. The old order deadlocked here on the server engines.
    assert results == ("", "Service not found")
    assert SERVICE not in _services(db)
    assert _attachments(db, SERVICE) == 0
    assert first_certificate
    _assert_lock_released(db)


def test_a_save_serializes_with_attaching_a_workflow_to_a_service_it_writes(db, monkeypatch, request, waits_on):
    waits_on("bw_services")
    _world(db, monkeypatch)
    _save_world(db)
    workflow, error = db.create_workflow(name="late")
    assert error == ""

    config = _stored(db)
    config["SERVER_NAME"] = f"{SA} {SB} c.example.com"
    config[f"{SA}_SECURITY_MODE"] = "detect"
    config["c.example.com_USE_REVERSE_PROXY"] = "yes"
    save = lambda: _ok(db.save_config(config, "api", changed=True))  # noqa: E731
    attach = lambda: db.attach_workflow(workflow, SA)  # noqa: E731
    # The pause sits right after the flag rows are written: the old order wrote the service row after this.
    results = _race(db, save, attach, _pause_after_statement(request, db, "UPDATE bw_plugins"))

    assert results == ("", "")
    assert {SA, SB, "c.example.com"} <= _services(db)
    assert _attachments(db, SA) == 2
    _assert_lock_released(db)


def _grouped_world(db, monkeypatch) -> tuple:
    """Two services and two workflows, each attached to its own service, and one group both will reference."""
    _world(db, monkeypatch)
    _save_world(db)
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    workflows = []
    for name, service in (("one", SA), ("two", SB)):
        workflow, error = db.create_workflow(name=name)
        assert error == ""
        assert db.attach_workflow(workflow, service) == ""
        workflows.append(workflow)
    return tuple(workflows)


def test_two_workflow_saves_on_disjoint_services_serialize_on_the_plugin_row(db, monkeypatch, request, waits_on):
    waits_on("bw_plugins")
    one, two = _grouped_world(db, monkeypatch)

    first = lambda: db.save_workflow_definition(one, _definition(_group_rule()))[0]  # noqa: E731
    second = lambda: db.save_workflow_definition(two, _definition(_group_rule()))[0]  # noqa: E731
    # The pause sits right after the first save registered its usage: on MariaDB and MySQL the old order held the
    # shared lock of that foreign-key check on the plugin row here, so the second save's insert shared it too.
    results = _race(db, first, second, _pause_after_statement(request, db, "INSERT INTO bw_resource_group_usages"))

    if results == ("", LOCK_REFUSAL):
        # MariaDB 11.6+ (innodb_snapshot_isolation): the plugin row the second save waited for changed after its
        # snapshot (the first save raised its flag), so the lock answers 1020, mapped to the retryable refusal.
        assert _dialect(db) == "mysql"
        assert _usages(db) == 1
        results = (results[0], second())
    assert results == ("", "")
    assert _usages(db) == 2
    _assert_lock_released(db)


def test_a_group_edit_serializes_with_a_workflow_save_that_registers_a_usage(db, monkeypatch, request, waits_on):
    """No new inversion: the editor takes the plugin row before the group row, as the save does."""
    waits_on("bw_plugins")
    one, two = _grouped_world(db, monkeypatch)
    assert db.save_workflow_definition(one, _definition(_group_rule()))[0] == ""

    edit = lambda: db.update_resource_group("office-ips", entries=[{"kind": "ip", "value": "198.51.100.0/24"}])  # noqa: E731
    save = lambda: db.save_workflow_definition(two, _definition(_group_rule()))[0]  # noqa: E731
    results = _race(db, edit, save, _pause_after_statement(request, db, "UPDATE bw_resource_groups"))

    if results == ("", LOCK_REFUSAL):
        # MariaDB 11.6+ (innodb_snapshot_isolation): the plugin row the save waited for was changed by the editor after
        # the save's snapshot, so the lock answers 1020, mapped to the retryable refusal.
        assert _dialect(db) == "mysql"
        results = (results[0], save())
    assert results == ("", "")
    assert _usages(db) == 2
    _assert_lock_released(db)


# --- what a save that touches one service among fifty costs -------------------------------------------------------------


def test_a_save_touching_one_service_among_fifty_gains_one_locking_statement(db, render_for_update_on_sqlite):  # noqa: F811
    seed_minimal(db)
    names = [f"svc{number:02d}.example.com" for number in range(50)]
    creation = {"MULTISITE": "yes", "SERVER_NAME": " ".join(names), **{f"{name}_USE_REVERSE_PROXY": "yes" for name in names}}
    assert _ok(db.save_config(creation, "api", changed=True)) == ""
    assert len(_services(db)) >= 50
    config = _stored(db)
    config["SERVER_NAME"] = " ".join(names)
    # A first save settles the rows a save materialises on its own, so the measured one writes only its edit.
    assert _ok(db.save_config(config, "api", changed=True)) == ""
    config = {**_stored(db), "SERVER_NAME": " ".join(names), f"{names[7]}_SECURITY_MODE": "detect"}

    statements, locks = [], []
    counter = count()

    def record(_connection, _cursor, statement, parameters, *_rest):
        flat = " ".join(statement.split())
        statements.append(flat)
        if flat.startswith("SELECT") and "FOR UPDATE" in flat and " FROM bw_services" in flat:
            # the PostgreSQL driver hands over a dict of named parameters, the other drivers a sequence
            locks.append((next(counter), tuple(parameters.values()) if isinstance(parameters, dict) else tuple(parameters)))

    event.listen(db.sql_engine, "before_cursor_execute", record)
    try:
        assert _ok(db.save_config(config, "api", changed=True)) == ""
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", record)

    writes = [statement[:150] for statement in statements if statement.startswith(("UPDATE bw_services ", "INSERT INTO bw_services_settings"))]
    print(f"\nwrites of services: {len(writes)}: {writes[:6]}")
    print(f"\n50 services, 1 touched: {len(statements)} statements, {len(locks)} service lock statement(s): {locks}")
    # One statement, locking the one service the save writes (not the other forty-nine).
    assert [parameters for _, parameters in locks] == [(names[7],)]


# --- the flag the structural steps of a save raise is still raised, once, after the last Services row is held ------------


def _custom_configs_changed(db) -> bool:
    with session(db) as s:
        return bool(s.get(Metadata, 1).custom_configs_changed)


def _clear_custom_configs_changed(db) -> None:
    with session(db) as s:
        s.get(Metadata, 1).custom_configs_changed = False


@pytest.mark.parametrize("step", ["delete", "rename"])
def test_a_save_that_deletes_or_renames_a_service_still_flags_the_custom_configs(db, monkeypatch, step):
    _world(db, monkeypatch)
    _save_world(db)
    config = _stored(db)
    if step == "delete":
        config["SERVER_NAME"] = SB
        config = {key: value for key, value in config.items() if not key.startswith(f"{SA}_")}
    else:
        config["SERVER_NAME"] = f"renamed.example.com {SB}"
        config = {(f"renamed.example.com_{key[len(SA) + 1:]}" if key.startswith(f"{SA}_") else key): value for key, value in config.items()}
    _clear_custom_configs_changed(db)

    assert _ok(db.save_config(config, "api", changed=True)) == ""

    assert (SA in _services(db)) is False
    assert _custom_configs_changed(db) is True
