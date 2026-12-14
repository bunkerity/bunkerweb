"""Every writer of a certificate or a workflow takes its locks in one order.

``Services`` rows (in id order), then the parent ``bw_resources`` row, then the child rows
(``bw_workflows``, ``bw_certificates``, attachments, group usages), then the ``bw_metadata`` /
``bw_plugins`` flag row. The one exception is the ``workflows`` plugin row of a writer that registers a
group usage: it takes that row before the first usage or group row it writes (the foreign-key check
shares it, and the flag ``UPDATE`` would otherwise upgrade the shared lock). A writer that takes the parent after a child waits for a row a ``delete_*`` already holds
while that delete waits for the child: on PostgreSQL, MariaDB and MySQL a deadlock.

SQLite has one writer at a time and cannot show it, so these tests pin the order itself: they
record the statements a writer sends (SQLite does not render ``FOR UPDATE``, so the recorder
makes its compiler print the clause as a comment, which keeps the lock statements visible) and
check where the lock and the first write to each table fall. Run with ``-s`` to print every
statement of every writer. The two-connection races at the end run on every selected engine.
"""

import re
from base64 import b64encode
from contextlib import contextmanager
from typing import Callable, NamedTuple

import pytest
from certificate_utils import generate_self_signed  # type: ignore
from fixtures.seed import add_setting, seed_minimal, session
from model import Plugins, ResourceGroupUsages, Resources  # type: ignore
from sqlalchemy import event
from sqlalchemy.dialects.sqlite.base import SQLiteCompiler
from test_certificate_workflow_delete_race import LOCK_REFUSAL, _race
from test_location_guard_templates import SERVICE, _assert_lock_released, _dialect, _pause_before_delete

SERVICES = "bw_services"
RESOURCES = "bw_resources"
ATTACHMENTS = "bw_resource_attachments"
CHILDREN = {"bw_workflows", "bw_certificates", ATTACHMENTS, "bw_resource_group_usages"}
FLAGS = {"bw_metadata", "bw_plugins"}

_WRITE = re.compile(r"^(INSERT INTO|UPDATE|DELETE FROM) (\w+)")
_FROM = re.compile(r" FROM (\w+)")


class Capture:
    """The statements one call sends, split per transaction, with the lock and write events classified."""

    def __init__(self):
        self.sql = [[]]
        self.events = [[]]
        self.locked_services = set()  # the ids a ``Services`` locking read named
        self.written_services = set()  # the stored service ids an ``UPDATE bw_services`` named

    def statement(self, _connection, _cursor, statement, *rest):
        flat = " ".join(statement.split())
        self.sql[-1].append(flat)
        parameters = rest[0] if rest else ()
        values = tuple(parameters.values()) if isinstance(parameters, dict) else tuple(parameters or ())
        if flat.startswith("SELECT") and "FOR UPDATE" in flat and " FROM bw_services" in flat:
            self.locked_services.update(value for value in values if isinstance(value, str))
        elif flat.startswith("UPDATE bw_services "):
            self.written_services.update(value for value in values if value in SERVICE_IDS)
        if flat == "BEGIN IMMEDIATE":
            self.events[-1].append(("begin", ""))
        elif match := _WRITE.match(flat):
            self.events[-1].append(("write", match[2]))
        elif flat.startswith("SELECT") and "FOR UPDATE" in flat and (match := _FROM.search(flat)):
            self.events[-1].append(("lock", match[1]))

    def end_transaction(self, _connection):
        self.sql.append([])
        self.events.append([])

    @property
    def transactions(self):
        return [events for events in self.events if events]

    def render(self, title: str) -> str:
        lines = [f"== {title}"]
        for number, statements in enumerate(sql for sql in self.sql if sql):
            lines.append(f"  transaction {number + 1}")
            lines.extend(f"    {index + 1:>2}. {statement[:230]}" for index, statement in enumerate(statements))
        return "\n".join(lines)


@contextmanager
def capture(db):
    recorder = Capture()
    event.listen(db.sql_engine, "before_cursor_execute", recorder.statement)
    event.listen(db.sql_engine, "commit", recorder.end_transaction)
    event.listen(db.sql_engine, "rollback", recorder.end_transaction)
    try:
        yield recorder
    finally:
        for name, listener in (("before_cursor_execute", recorder.statement), ("commit", recorder.end_transaction), ("rollback", recorder.end_transaction)):
            event.remove(db.sql_engine, name, listener)


def _first(events, predicate):
    return next((index for index, item in enumerate(events) if predicate(item)), None)


def assert_lock_order(
    events,
    *,
    first_lock: bool = False,
    services_first: bool = False,
    rows_first: bool = False,
    services_locked_first: bool = False,
    plugin_first: bool = False,
    flag_last: bool = True,
) -> None:
    """The order every transaction of a writer must respect."""
    services = _first(events, lambda item: item[1] == SERVICES)
    resource = _first(events, lambda item: item[1] == RESOURCES)
    child = _first(events, lambda item: item[0] == "write" and item[1] in CHILDREN)
    attachment = _first(events, lambda item: item[0] == "write" and item[1] == ATTACHMENTS)
    flag = _first(events, lambda item: item[0] == "write" and item[1] in FLAGS)

    if resource is not None and child is not None:
        assert resource < child, f"a child row is written before the parent row is locked or written: {events}"
    if attachment is not None and services_first:
        assert services is not None and services < attachment, f"attachment rows are written without the Services row locked first: {events}"
    if attachment is not None and rows_first:
        locked = _first(events, lambda item: item[0] == "lock" and item[1] == ATTACHMENTS)
        assert locked is not None and locked < attachment, f"attachment rows are changed before they are locked in id order: {events}"
    if services is not None and resource is not None:
        assert services < resource, f"the parent row is locked before the Services row: {events}"
    if flag is not None and flag_last:
        assert all(item[1] in FLAGS for item in events[flag:]), f"something is locked or written after the flag row: {events}"
    if first_lock:
        assert resource is not None and events[resource][0] == "lock", f"the first touch of the parent row is not a lock: {events}"
    if services_locked_first:
        locked = _first(events, lambda item: item == ("lock", SERVICES))
        written = _first(events, lambda item: item[0] == "write")
        assert locked is not None and (written is None or locked < written), f"something is written before the Services rows are locked: {events}"
        assert not any(
            item == ("lock", SERVICES) for item in events[flag:] if flag is not None
        ), f"a Services row is locked after a flag row is written: {events}"
        assert not any(
            item == ("lock", SERVICES) for item in events[written:] if written is not None
        ), f"a Services row is locked after the first write of the transaction: {events}"
    if plugin_first:
        locked = _first(events, lambda item: item == ("lock", "bw_plugins"))
        grouped = _first(events, lambda item: item[0] == "write" and item[1] in ("bw_resource_group_usages", "bw_resource_groups"))
        assert locked is not None and grouped is not None and locked < grouped, f"a group or usage row is written before the plugin row is locked: {events}"


def _definition(*rules):
    return {"schema_version": 1, "rules": list(rules)}


def _rule(rule_id="r1", country="FR"):
    return {
        "id": rule_id,
        "name": f"rule {rule_id}",
        "enabled": True,
        "condition": {"op": "country", "values": [country]},
        "action": {"type": "block"},
        "threshold": None,
    }


def _group_rule(group_id="office-ips"):
    return {
        "id": "g1",
        "name": "from group",
        "enabled": True,
        "condition": {"op": "group", "kind": "ip", "group_id": group_id},
        "action": {"type": "block"},
        "threshold": None,
    }


def _world(db, monkeypatch) -> None:
    seed_minimal(db)
    monkeypatch.setenv("CERTIFICATE_ENCRYPTION_KEYS", '{"v1":"' + b64encode(b"k" * 32).decode() + '"}')
    monkeypatch.setenv("CERTIFICATE_ENCRYPTION_ACTIVE_KEY", "v1")
    with session(db) as s:
        s.add(Plugins(id="workflows", name="Workflows", description="d", version="1.0"))


def _workflow(db, *, attached: bool = False) -> str:
    resource_id, error = db.create_workflow(name="wf")
    assert error == ""
    if attached:
        assert db.attach_workflow(resource_id, SERVICE) == ""
    return resource_id


def _certificate(db, *, attached: bool = False, name: str = "cert", **kwargs) -> str:
    certificate, private_key = generate_self_signed(f"{name}.example.com", [])
    error, resource_id = db.create_certificate(
        name=name, source="selfsigned", certificate_pem=certificate, private_key_pem=private_key, service_ids=[SERVICE] if attached else [], **kwargs
    )
    assert error == ""
    return resource_id


class Writer(NamedTuple):
    build: Callable
    first_lock: bool = False  # an existing parent row: its lock is the first touch of it (SQLite: BEGIN IMMEDIATE first)
    creates: bool = False  # a new parent row nobody else can hold: no lock
    services_first: bool = False  # the Services row is locked before any attachment row is written
    rows_first: bool = False  # the attachment rows it updates or deletes are locked, in id order, first
    services_locked_first: bool = False  # every Services row it writes is locked, in id order, before its first write
    plugin_first: bool = False  # the workflows plugin row is locked before the first usage or group row it writes
    single_lock: bool = False  # one locking statement on Services for the whole save: nothing the save writes was missed by the first lock
    flag_last: bool = True  # save_config writes flag rows in the middle of a save: for it only "locked before written" holds


def _save_unattached(db):
    resource = _workflow(db)
    return lambda: db.save_workflow_definition(resource, _definition(_rule()))[0]


def _save_attached(db):
    resource = _workflow(db, attached=True)
    return lambda: db.save_workflow_definition(resource, _definition(_rule()))[0]


def _save_with_group(db):
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    resource = _workflow(db, attached=True)
    return lambda: db.save_workflow_definition(resource, _definition(_group_rule()))[0]


def _update_workflow(db):
    resource = _workflow(db)
    return lambda: db.update_workflow(resource, name="renamed", description="d")


def _delete_workflow(db):
    resource = _workflow(db)
    return lambda: db.delete_workflow(resource)


def _attach_workflow(db):
    resource = _workflow(db)
    return lambda: db.attach_workflow(resource, SERVICE)


def _detach_workflow(db):
    resource = _workflow(db, attached=True)
    return lambda: db.detach_workflow(resource, SERVICE)


def _create_workflow(db):
    return lambda: db.create_workflow(name="fresh")[1]


def _clone_workflow(db):
    resource = _workflow(db)
    return lambda: db.clone_workflow(resource, name="copy")[1]


def _create_certificate(db):
    certificate, private_key = generate_self_signed("fresh.example.com", [])
    return lambda: db.create_certificate(name="fresh", source="selfsigned", certificate_pem=certificate, private_key_pem=private_key, service_ids=[SERVICE])[0]


def _import_refresh(db):
    _certificate(db, name="imported")
    certificate, private_key = generate_self_signed("imported.example.com", [])
    return lambda: db.import_certificate(name="imported", source="selfsigned", certificate_pem=certificate, private_key_pem=private_key, service_ids=[SERVICE])[
        0
    ]


def _update_certificate(db):
    resource = _certificate(db)
    return lambda: db.update_certificate(resource, name="renamed", description="d", renewal_metadata={"a": 1}, last_error="e")


def _revoke_certificate(db):
    resource = _certificate(db)
    return lambda: db.revoke_certificate(resource)


def _renew_certificate(db):
    resource = _certificate(db)
    return lambda: db.renew_self_signed_certificate(resource)


def _delete_certificate(db):
    resource = _certificate(db)
    return lambda: db.delete_certificate(resource)


def _attach_certificate(db):
    resource = _certificate(db)
    return lambda: db.attach_certificate(resource, SERVICE)


def _detach_certificate(db):
    resource = _certificate(db, attached=True)
    return lambda: db.detach_certificate(resource, SERVICE)


def _sweep_stale(db):
    _certificate(db, attached=True, renewal_metadata={"managed_by": "selfsigned"})
    return lambda: db.sync_managed_attachments("selfsigned", [])


SA = "a.example.com"
SB = "b.example.com"

# The stored services of these worlds; a rename's new id has no row yet and is not one of them.
SERVICE_IDS = {SA, SB, SERVICE, "default-server"}


def _ok(result) -> str:
    """``save_config`` answers a set of changed plugins on success, an error string otherwise."""
    return result if isinstance(result, str) else ""


def _save_world(db, *, drafts: tuple = (), settle: bool = True) -> None:
    """Two services made by an api save, one of them with a certificate attached."""
    add_setting(db, "IS_DRAFT", context="multisite", type="check", regex="^(yes|no)$", default="no")
    config = {"MULTISITE": "yes", "SERVER_NAME": f"{SA} {SB}", f"{SA}_USE_REVERSE_PROXY": "yes", f"{SB}_USE_REVERSE_PROXY": "yes"}
    config.update({f"{name}_IS_DRAFT": "yes" for name in drafts})
    assert _ok(db.save_config(config, "api", changed=True)) == ""
    certificate, private_key = generate_self_signed("save.example.com", [])
    assert db.create_certificate(name="save", source="selfsigned", certificate_pem=certificate, private_key_pem=private_key, service_ids=[SA])[0] == ""
    # A save writes the rows it has never stored (a service's own SERVER_NAME row, for one), and every service it writes it locks.
    # Settle them with a first save, so the one the test captures writes only what it changes.
    if settle:
        settled = {**_stored(db), **{f"{name}_IS_DRAFT": "yes" for name in drafts}}
        assert _ok(db.save_config(settled, "api", changed=True)) == ""


def _stored(db) -> dict:
    return {k: v for k, v in db.get_non_default_settings(methods=False, with_drafts=True).items() if not k.endswith("IS_DRAFT")}


def _save_edit(db):
    """Edit both services, one of them attached to a certificate: the flag rows used to be written before the service rows."""
    _save_world(db)
    config = _stored(db)
    config[f"{SA}_SECURITY_MODE"] = "detect"
    config[f"{SB}_SECURITY_MODE"] = "detect"
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_unsettled(db):
    """Rows the save has never stored for services it did not name a change for: they are locked by a second statement, still before any flag row."""
    _save_world(db, settle=False)
    config = _stored(db)
    config[f"{SA}_SECURITY_MODE"] = "detect"
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_delete_unsettled(db):
    """A hard delete that also finds rows never stored for other services: the second lock still comes before the ``bw_metadata`` flag the delete raises."""
    _save_world(db, settle=False)
    config = _stored(db)
    config["SERVER_NAME"] = SB
    for key in [key for key in config if key.startswith(f"{SA}_")]:
        del config[key]
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_delete(db):
    _save_world(db)
    config = _stored(db)
    config["SERVER_NAME"] = SB
    for key in [key for key in config if key.startswith(f"{SA}_")]:
        del config[key]
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_undraft(db):
    """A draft that stops being one is only known once the reconcile pass ran: its row is locked before its first write."""
    _save_world(db, drafts=(SB,))
    config = _stored(db)
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_rename(db):
    """One service out, one in: a rename, the first write of the save. Its row is the one locked."""
    _save_world(db)
    config = _stored(db)
    config["SERVER_NAME"] = f"renamed.example.com {SB}"
    config = {(f"renamed.example.com_{key[len(SA) + 1:]}" if key.startswith(f"{SA}_") else key): value for key, value in config.items()}
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_create_and_edit(db):
    """A service the save creates has no row to lock; the one it edits has."""
    _save_world(db)
    config = _stored(db)
    config["SERVER_NAME"] = f"{SA} {SB} c.example.com"
    config[f"{SA}_SECURITY_MODE"] = "detect"
    config["c.example.com_USE_REVERSE_PROXY"] = "yes"
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_autoconf_draft(db):
    """Autoconf with cleanup disabled drafts a service that dropped out, and edits another."""
    add_setting(db, "IS_DRAFT", context="multisite", type="check", regex="^(yes|no)$", default="no")
    base = {"MULTISITE": "yes", "SERVER_NAME": f"{SA} {SB}", f"{SA}_USE_REVERSE_PROXY": "yes", f"{SB}_USE_REVERSE_PROXY": "yes"}
    assert _ok(db.save_config(base, "autoconf", changed=True)) == ""
    assert _ok(db.save_config(dict(base), "autoconf", changed=True)) == ""
    config = {"MULTISITE": "yes", "SERVER_NAME": SB, f"{SB}_USE_REVERSE_PROXY": "yes", f"{SB}_SECURITY_MODE": "detect"}
    return lambda: _ok(db.save_config(config, "autoconf", changed=True, disable_cleanup=True))


def _save_undraft_unsettled(db):
    """A draft that stops being one, in a save that also writes rows a service never had."""
    _save_world(db, drafts=(SB,), settle=False)
    config = _stored(db)
    config[f"{SA}_SECURITY_MODE"] = "detect"
    return lambda: _ok(db.save_config(config, "api", changed=True))


def _save_global_only(db):
    """A save that names no service writes no service row and locks none."""
    _save_world(db)
    config = _stored(db)
    config["SECURITY_MODE"] = "detect"
    return lambda: _ok(db.save_config(config, "api", changed=True, skip_service_management=True))


def _delete_services(db):
    _certificate(db, attached=True)
    return lambda: db.delete_services([SERVICE])


def _group_workflow(db, *, attached: bool) -> str:
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    resource = _workflow(db, attached=attached)
    assert db.save_workflow_definition(resource, _definition(_group_rule()))[0] == ""
    return resource


def _save_with_group_unattached(db):
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    resource = _workflow(db)
    return lambda: db.save_workflow_definition(resource, _definition(_group_rule()))[0]


def _create_with_group(db):
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    return lambda: db.create_workflow(name="grouped", definition=_definition(_group_rule()))[1]


def _clone_with_group(db):
    resource = _group_workflow(db, attached=False)
    return lambda: db.clone_workflow(resource, name="copy")[1]


def _edit_group(db):
    _group_workflow(db, attached=True)
    return lambda: db.update_resource_group("office-ips", entries=[{"kind": "ip", "value": "198.51.100.0/24"}])


def _delete_group(db):
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    return lambda: db.delete_resource_group("office-ips")


WRITERS = {
    "save_workflow_definition (unattached)": Writer(_save_unattached, first_lock=True),
    "save_workflow_definition (attached)": Writer(_save_attached, first_lock=True),
    "save_workflow_definition (group reference)": Writer(_save_with_group, first_lock=True, plugin_first=True),
    "save_workflow_definition (group reference, unattached)": Writer(_save_with_group_unattached, first_lock=True, plugin_first=True),
    "update_workflow": Writer(_update_workflow),
    "delete_workflow": Writer(_delete_workflow, first_lock=True),
    "attach_workflow": Writer(_attach_workflow, first_lock=True, services_first=True),
    "detach_workflow": Writer(_detach_workflow),
    "create_workflow": Writer(_create_workflow, creates=True),
    "clone_workflow": Writer(_clone_workflow, creates=True),
    "create_workflow (group reference)": Writer(_create_with_group, creates=True, plugin_first=True),
    "clone_workflow (group reference)": Writer(_clone_with_group, creates=True, plugin_first=True),
    "update_resource_group (consumed by a workflow)": Writer(_edit_group, plugin_first=True),
    "delete_resource_group": Writer(_delete_group),
    "delete_services (attached)": Writer(_delete_services, services_locked_first=True, services_first=True),
    "save_config (edit attached services)": Writer(_save_edit, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (rows never stored for other services)": Writer(_save_unsettled, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (hard delete, rows never stored)": Writer(_save_delete_unsettled, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (rename)": Writer(_save_rename, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (new service and an edit)": Writer(_save_create_and_edit, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (autoconf drafts a removed service)": Writer(_save_autoconf_draft, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (draft ends, rows never stored)": Writer(_save_undraft_unsettled, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (hard delete attached service)": Writer(_save_delete, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (draft ends)": Writer(_save_undraft, services_locked_first=True, single_lock=True, flag_last=False),
    "save_config (global only)": Writer(_save_global_only, flag_last=False),
    "create_certificate": Writer(_create_certificate, creates=True, services_first=True, rows_first=True),
    "import_certificate (refresh)": Writer(_import_refresh, services_first=True, rows_first=True),
    "update_certificate": Writer(_update_certificate),
    "revoke_certificate": Writer(_revoke_certificate, first_lock=True),
    "renew_self_signed_certificate": Writer(_renew_certificate, first_lock=True),
    "delete_certificate": Writer(_delete_certificate, first_lock=True),
    "attach_certificate": Writer(_attach_certificate, first_lock=True, services_first=True, rows_first=True),
    "detach_certificate": Writer(_detach_certificate),
    "sync_managed_attachments (stale sweep)": Writer(_sweep_stale, rows_first=True),
}


@pytest.fixture
def render_for_update_on_sqlite(monkeypatch):
    """SQLite drops ``FOR UPDATE``; print it as a comment so the lock statements stay visible in the capture."""
    monkeypatch.setattr(SQLiteCompiler, "for_update_clause", lambda self, select, **kw: " /* FOR UPDATE */")


@pytest.mark.parametrize("writer", list(WRITERS))
def test_a_writer_takes_its_locks_in_the_one_order(db, monkeypatch, render_for_update_on_sqlite, writer):
    spec = WRITERS[writer]
    _world(db, monkeypatch)
    call = spec.build(db)

    with capture(db) as recorded:
        result = call()
    print("\n" + recorded.render(writer))
    assert result == "" or (spec.creates and result), f"{writer} failed: {result!r}"

    transactions = recorded.transactions
    for events in transactions:
        assert_lock_order(events, services_first=spec.services_first, rows_first=spec.rows_first, flag_last=spec.flag_last)
    assert_lock_order(
        transactions[0],
        services_locked_first=spec.services_locked_first,
        plugin_first=spec.plugin_first,
        services_first=spec.services_first,
        flag_last=spec.flag_last,
    )
    if spec.services_locked_first:
        # MariaDB sends its named location lock in a transaction of its own; the writes are in the next one.
        written = next(statements for statements, events in zip(recorded.sql, recorded.events) if events)
        locks = [sql for sql in written if "FOR UPDATE" in sql and " FROM bw_services" in sql]
        assert locks and all("ORDER BY bw_services.id" in sql for sql in locks), f"the Services rows are not locked in id order: {locks}"
        assert len(locks) == 1 or not spec.single_lock, f"the save locked Services rows more than once: {locks}"
    if spec.services_locked_first:
        # Whatever the save rewrote it had locked: the prediction made before the first write was complete, so no top-up ran.
        assert (
            recorded.written_services <= recorded.locked_services
        ), f"services written but never locked: {sorted(recorded.written_services - recorded.locked_services)}"
    if spec.first_lock:
        assert len(transactions) == 1, transactions
        assert_lock_order(transactions[0], first_lock=True)
        if _dialect(db) == "sqlite":
            assert transactions[0][0] == ("begin", ""), "SQLite must take the writer slot before it reads"
    if spec.creates:
        assert not any(
            item[0] == "lock" and item[1] == RESOURCES for events in transactions for item in events
        ), "a create needs no lock on a row nobody can hold"


# --- two connections: a save or a revoke against a delete, in both orders ---------------------------------------------
# Run on every selected engine. On the server engines these are the deadlock probes: before the fix the save (or the
# revoke) wrote the child row, then waited for the parent row the delete held while the delete waited for the child.


def _pause_after_child_write(request, db, table: str):
    """Pause the writer that just sent its first ``UPDATE`` of ``table``: the point where the old order deadlocks.

    Before the fix a save (or a revoke) has written the child row here and still has to reach the parent row
    that a concurrent ``delete_*`` already holds while it waits for that child row.
    """

    def pause(after_preflight):
        fired = []

        def listener(_connection, _cursor, statement, _parameters, _context, _executemany):
            if not fired and statement.lstrip().startswith(f"UPDATE {table} "):
                fired.append(True)
                after_preflight()

        event.listen(db.sql_engine, "after_cursor_execute", listener)
        request.addfinalizer(lambda: event.remove(db.sql_engine, "after_cursor_execute", listener))

    return pause


def _usages(db, resource_id: str) -> int:
    with session(db) as s:
        return s.query(ResourceGroupUsages).filter_by(consumer_id=resource_id).count()


def _exists(db, resource_id: str) -> bool:
    with session(db) as s:
        return s.get(Resources, resource_id) is not None


@pytest.mark.parametrize("first", ["delete", "save"])
def test_saving_a_workflow_serializes_with_deleting_it(db, monkeypatch, request, first):
    _world(db, monkeypatch)
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    resource = _workflow(db)
    save = lambda: db.save_workflow_definition(resource, _definition(_group_rule()))[0]  # noqa: E731
    delete = lambda: db.delete_workflow(resource)  # noqa: E731

    if first == "delete":
        pause = _pause_before_delete(monkeypatch)
        results = _race(db, delete, save, lambda after: pause(after))
        # The delete won: the save must find the workflow gone and register no group usage for it.
        if _dialect(db) == "mysql" and results == ("", LOCK_REFUSAL):
            # The save read the workflow before it locked it, so on MariaDB 11.6+ (innodb_snapshot_isolation) its
            # snapshot predates the delete's commit and the locking read answers 1020 instead of "no row".
            results = ("", "Workflow not found")
        assert results == ("", "Workflow not found")
        assert not _exists(db, resource)
    else:
        results = _race(db, save, delete, _pause_after_child_write(request, db, "bw_workflows"))
        # The save won, then the delete ran on what it committed: both happened one after the other, nothing is left over.
        assert results == ("", "")
        assert not _exists(db, resource)
    assert _usages(db, resource) == 0
    _assert_lock_released(db)
    assert db.create_workflow(name="after")[1] == ""


def test_saving_an_attached_workflow_makes_a_concurrent_delete_refuse(db, monkeypatch, request):
    _world(db, monkeypatch)
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""
    resource = _workflow(db, attached=True)
    save = lambda: db.save_workflow_definition(resource, _definition(_group_rule()))[0]  # noqa: E731
    results = _race(db, save, lambda: db.delete_workflow(resource), _pause_after_child_write(request, db, "bw_workflows"))
    assert results == ("", "Workflow is attached to a service")
    assert _exists(db, resource)
    assert _usages(db, resource) == 1
    _assert_lock_released(db)
    assert db.create_workflow(name="after")[1] == ""


@pytest.mark.parametrize("first", ["delete", "revoke"])
def test_revoking_a_certificate_serializes_with_deleting_it(db, monkeypatch, request, first):
    _world(db, monkeypatch)
    resource = _certificate(db)
    revoke = lambda: db.revoke_certificate(resource)  # noqa: E731
    delete = lambda: db.delete_certificate(resource)  # noqa: E731

    if first == "delete":
        pause = _pause_before_delete(monkeypatch)
        results = _race(db, delete, revoke, lambda after: pause(after))
        # The delete won: the revoke must find the certificate gone, not fail on a stale update.
        assert results == ("", "Certificate not found")
    else:
        results = _race(db, revoke, delete, _pause_after_child_write(request, db, "bw_certificates"))
        assert results == ("", "")
    assert not _exists(db, resource)
    _assert_lock_released(db)
    assert _certificate(db, name="after")
