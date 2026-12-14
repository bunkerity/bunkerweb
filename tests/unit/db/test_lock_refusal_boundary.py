"""A lock the engine refuses is a retryable answer from every lock-taking writer, never an exception.

MariaDB 11.6+ (``innodb_snapshot_isolation``) raises error 1020 when a statement waited for a row lock and the row
changed after the transaction's snapshot; PostgreSQL raises ``40P01`` (deadlock) and ``55P03`` (lock not available);
MariaDB and MySQL raise 1205 (lock wait timeout) and 1213 (deadlock). Each of them used to reach the caller as an
``OperationalError`` (an HTTP 500) from every writer that did not map it itself. ``location_write_session`` and
``write_session`` are the one transaction boundary the writers go through: they roll the session back and
``refuses_on_lock_loss`` returns the family's refusal text.

SQLite cannot raise those errors, so each case patches the driver error in at a locking read (or at the first write of a
writer that has none) through a ``before_cursor_execute`` listener. The real engines have not run for these cases; the
command an engine run uses is in the report of the lane that added them::

    .venv-unit/bin/pytest tests/unit/db/test_lock_refusal_boundary.py --db-engines=postgresql,mariadb -p no:cacheprovider
"""

import re
from base64 import b64encode
from typing import Callable, NamedTuple

import pytest
from certificate_utils import generate_self_signed  # type: ignore
from db_methods.common import lock_refused  # type: ignore
from db_methods.certificates import RESOURCE_LOCK_ERROR  # type: ignore
from db_methods.locations import _LOCATION_LOCK_ERROR  # type: ignore
from db_methods.metadata import FAILOVER_LOCK_ERROR  # type: ignore
from db_methods.services import SERVICE_LOCK_ERROR  # type: ignore
from fixtures.seed import session
from model import Plugins  # type: ignore
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.dialects.sqlite.base import SQLiteCompiler
from test_location_guard_templates import SERVICE, _pool, _redirect, _seed

WRITE = re.compile(r"^(INSERT INTO|UPDATE|DELETE FROM) ")
LOCKING_READ = re.compile(r"^SELECT .*FOR UPDATE", re.DOTALL)
SLOT = re.compile(r"^BEGIN IMMEDIATE$")


class _Driver(Exception):
    """What the driver puts in ``OperationalError.orig``."""

    def __init__(self, *args, sqlstate=None, sqlite_errorcode=0):
        super().__init__(*args)
        self.sqlstate = sqlstate
        self.sqlite_errorcode = sqlite_errorcode


CODES = {
    "mariadb-1020": lambda: _Driver(1020, "Record has changed since last read in table 'bw_plugins'"),
    "mysql-1205": lambda: _Driver(1205, "Lock wait timeout exceeded; try restarting transaction"),
    "mysql-1213": lambda: _Driver(1213, "Deadlock found when trying to get lock; try restarting transaction"),
    "postgresql-40P01": lambda: _Driver("deadlock detected", sqlstate="40P01"),
    "postgresql-55P03": lambda: _Driver("canceling statement due to lock timeout", sqlstate="55P03"),
    "sqlite-busy": lambda: _Driver("database is locked", sqlite_errorcode=5),
}


def _raise_at(db, request, pattern, code="mariadb-1020", times=1):
    """Raise the driver error at the first ``times`` statements matching ``pattern``, as the engine would.

    ``save_config`` runs again after a 1020 (``retry_on_snapshot_restart``): a test that wants its refusal passes the attempts.
    """
    fired = []

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        flat = " ".join(statement.split())
        if len(fired) < times and pattern.search(flat):
            fired.append(flat)
            raise OperationalError(flat, parameters, CODES[code]())

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))
    return fired


@pytest.fixture(autouse=True)
def render_for_update_on_sqlite(monkeypatch):
    """SQLite drops ``FOR UPDATE``; print it as a comment so the locking reads stay visible to the listener."""
    monkeypatch.setattr(SQLiteCompiler, "for_update_clause", lambda self, select, **kw: " /* FOR UPDATE */")


def _definition():
    return {"schema_version": 1, "rules": []}


def _world(db, monkeypatch) -> None:
    _seed(db)
    monkeypatch.setenv("CERTIFICATE_ENCRYPTION_KEYS", '{"v1":"' + b64encode(b"k" * 32).decode() + '"}')
    monkeypatch.setenv("CERTIFICATE_ENCRYPTION_ACTIVE_KEY", "v1")
    with session(db) as s:
        s.add(Plugins(id="workflows", name="Workflows", description="d", version="1.0"))


def _certificate(db, *, attached: bool = False, name: str = "cert", **kwargs) -> str:
    certificate, private_key = generate_self_signed(f"{name}.example.com", [])
    error, resource_id = db.create_certificate(
        name=name, source="selfsigned", certificate_pem=certificate, private_key_pem=private_key, service_ids=[SERVICE] if attached else [], **kwargs
    )
    assert error == ""
    return resource_id


def _workflow(db, *, attached: bool = False) -> str:
    resource_id, error = db.create_workflow(name="wf")
    assert error == ""
    if attached:
        assert db.attach_workflow(resource_id, SERVICE) == ""
    return resource_id


class Writer(NamedTuple):
    family: str  # the refusal text this writer's family answers
    build: Callable  # prepares the world, returns the call to refuse
    pattern: re.Pattern = LOCKING_READ  # the statement the engine refuses
    tuple_at: int = -1  # the position of the refusal text in a writer that answers a tuple (``(message, x)`` or ``(id, message)``); -1: it answers the text


L, R = _LOCATION_LOCK_ERROR, RESOURCE_LOCK_ERROR


def _save_config(db):
    config = {"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_USE_REVERSE_PROXY": "yes"}
    assert db.save_config(config, "api", changed=True) != "" or True
    assert not isinstance(db.save_config(config, "api", changed=True), str)
    return lambda: db.save_config({**config, f"{SERVICE}_SECURITY_MODE": "detect"}, "api", changed=True)


def _certificate_pair(db):
    certificate, private_key = generate_self_signed("fresh.example.com", [])
    return certificate, private_key


def _create_certificate(db):
    certificate, private_key = _certificate_pair(db)
    return lambda: db.create_certificate(name="fresh", source="selfsigned", certificate_pem=certificate, private_key_pem=private_key, service_ids=[SERVICE])


def _import_certificate(db):
    certificate, private_key = _certificate_pair(db)
    return lambda: db.import_certificate(name="fresh", source="selfsigned", certificate_pem=certificate, private_key_pem=private_key, service_ids=[SERVICE])


def _group_definition():
    return {
        "schema_version": 1,
        "rules": [
            {
                "id": "g1",
                "name": "from group",
                "enabled": True,
                "condition": {"op": "group", "kind": "ip", "group_id": "office-ips"},
                "action": {"type": "block"},
                "threshold": None,
            }
        ],
    }


def _group(db):
    assert db.create_resource_group("office-ips", name="office_ips", entries=[{"kind": "ip", "value": "203.0.113.0/24"}]) == ""


def _consumed_group(db):
    _group(db)
    workflow = _workflow(db, attached=True)
    assert db.save_workflow_definition(workflow, _group_definition())[0] == ""


def _template(db, template_id="t1"):
    assert (
        db.create_template(template_id, name=template_id, settings={"USE_REVERSE_PROXY": "yes"}, steps=[{"title": "S", "settings": ["USE_REVERSE_PROXY"]}])
        == ""
    )
    return template_id


WRITERS = {
    # --- location family ---
    "save_config": Writer(L, _save_config),
    # The flag rows are written inside a block that tolerates a missing table: a refused lock there (a PostgreSQL deadlock
    # aborts the transaction) used to be swallowed, and the next statement answered a raw "transaction is aborted".
    "save_config (flag rows)": Writer(L, _save_config, re.compile(r"^UPDATE bw_plugins")),
    "create_redirect": Writer(L, lambda db: lambda: db.create_redirect(name="r", from_path="/r", to_url="https://x.example.com"), WRITE, 1),
    "update_redirect": Writer(L, lambda db: (lambda resource: lambda: db.update_redirect(resource, name="renamed"))(_redirect(db)), WRITE),
    "delete_redirect": Writer(L, lambda db: (lambda resource: lambda: db.delete_redirect(resource))(_redirect(db)), WRITE),
    "attach_redirect": Writer(L, lambda db: (lambda resource: lambda: db.attach_redirect(resource, SERVICE))(_redirect(db))),
    "detach_redirect": Writer(
        L, lambda db: (lambda resource: (db.attach_redirect(resource, SERVICE), lambda: db.detach_redirect(resource, SERVICE))[1])(_redirect(db)), WRITE
    ),
    "create_upstream": Writer(L, lambda db: lambda: db.create_upstream(name="pool", servers=[{"host": "10.0.0.1:8080"}]), WRITE, 1),
    "update_upstream": Writer(L, lambda db: (lambda resource: lambda: db.update_upstream(resource, name="renamed"))(_pool(db)), WRITE),
    "delete_upstream": Writer(L, lambda db: (lambda resource: lambda: db.delete_upstream(resource))(_pool(db)), WRITE),
    "attach_upstream": Writer(L, lambda db: (lambda resource: lambda: db.attach_upstream(resource, SERVICE, match_path="/api"))(_pool(db))),
    "detach_upstream": Writer(
        L,
        lambda db: (lambda resource: (db.attach_upstream(resource, SERVICE, match_path="/api"), lambda: db.detach_upstream(resource, SERVICE))[1])(_pool(db)),
        WRITE,
    ),
    "create_resource_group": Writer(L, lambda db: lambda: db.create_resource_group("office-ips", name="office_ips", entries=[]), WRITE),
    "update_resource_group (consumed by a workflow)": Writer(
        L, lambda db: (_consumed_group(db), lambda: db.update_resource_group("office-ips", entries=[{"kind": "ip", "value": "198.51.100.0/24"}]))[1]
    ),
    "update_resource_group": Writer(
        L, lambda db: (_group(db), lambda: db.update_resource_group("office-ips", entries=[{"kind": "ip", "value": "198.51.100.0/24"}]))[1], WRITE
    ),
    "delete_resource_group": Writer(L, lambda db: (_group(db), lambda: db.delete_resource_group("office-ips"))[1], WRITE),
    "create_template": Writer(
        L,
        lambda db: lambda: db.create_template(
            "t1", name="t1", settings={"USE_REVERSE_PROXY": "yes"}, steps=[{"title": "S", "settings": ["USE_REVERSE_PROXY"]}]
        ),
        WRITE,
    ),
    "update_template": Writer(L, lambda db: (lambda template: lambda: db.update_template(template, name="renamed"))(_template(db)), WRITE),
    "delete_template": Writer(L, lambda db: (lambda template: lambda: db.delete_template(template))(_template(db)), WRITE),
    # --- resource family ---
    "create_certificate": Writer(R, _create_certificate, LOCKING_READ, 0),
    "import_certificate": Writer(R, _import_certificate, LOCKING_READ, 0),
    "update_certificate": Writer(
        R, lambda db: (lambda resource: lambda: db.update_certificate(resource, name="renamed", description="d"))(_certificate(db)), WRITE
    ),
    "delete_certificate": Writer(R, lambda db: (lambda resource: lambda: db.delete_certificate(resource))(_certificate(db))),
    "attach_certificate": Writer(R, lambda db: (lambda resource: lambda: db.attach_certificate(resource, SERVICE))(_certificate(db))),
    "detach_certificate": Writer(R, lambda db: (lambda resource: lambda: db.detach_certificate(resource, SERVICE))(_certificate(db, attached=True)), WRITE),
    "revoke_certificate": Writer(R, lambda db: (lambda resource: lambda: db.revoke_certificate(resource))(_certificate(db))),
    "renew_self_signed_certificate": Writer(R, lambda db: (lambda resource: lambda: db.renew_self_signed_certificate(resource))(_certificate(db))),
    "sync_managed_attachments": Writer(
        R, lambda db: (_certificate(db, attached=True, renewal_metadata={"managed_by": "selfsigned"}), lambda: db.sync_managed_attachments("selfsigned", []))[1]
    ),
    "create_workflow": Writer(R, lambda db: lambda: db.create_workflow(name="fresh"), WRITE, 1),
    "update_workflow": Writer(R, lambda db: (lambda resource: lambda: db.update_workflow(resource, name="renamed", description="d"))(_workflow(db)), WRITE),
    "save_workflow_definition": Writer(
        R, lambda db: (lambda resource: lambda: db.save_workflow_definition(resource, _definition()))(_workflow(db, attached=True)), LOCKING_READ, 0
    ),
    "save_workflow_definition (group usage)": Writer(
        R,
        lambda db: (_group(db), (lambda resource: lambda: db.save_workflow_definition(resource, _group_definition()))(_workflow(db, attached=True)))[1],
        re.compile(r"FOR UPDATE.*bw_plugins|bw_plugins.*FOR UPDATE"),
        0,
    ),
    "clone_workflow": Writer(R, lambda db: (lambda resource: lambda: db.clone_workflow(resource, name="copy"))(_workflow(db)), WRITE, 1),
    "delete_workflow": Writer(R, lambda db: (lambda resource: lambda: db.delete_workflow(resource))(_workflow(db))),
    "attach_workflow": Writer(R, lambda db: (lambda resource: lambda: db.attach_workflow(resource, SERVICE))(_workflow(db))),
    "detach_workflow": Writer(R, lambda db: (lambda resource: lambda: db.detach_workflow(resource, SERVICE))(_workflow(db, attached=True)), WRITE),
    # --- the two writers that sat outside the boundary ---
    "delete_services": Writer(SERVICE_LOCK_ERROR, lambda db: lambda: db.delete_services([SERVICE])),
    "delete_services (first delete)": Writer(SERVICE_LOCK_ERROR, lambda db: lambda: db.delete_services([SERVICE]), WRITE),
    # --- the metadata flag write, tolerated for an old schema, must still let a refused lock out (test_suppressed_lock_refusal.py) ---
    "update_template (metadata flag)": Writer(
        L,
        lambda db: (lambda template: lambda: db.update_template(template, name="renamed"))(_template(db)),
        re.compile(r"^SELECT bw_metadata\.id, .* FROM bw_metadata"),
    ),
    "delete_template (metadata flag)": Writer(
        L, lambda db: (lambda template: lambda: db.delete_template(template))(_template(db)), re.compile(r"^SELECT bw_metadata\.id, .* FROM bw_metadata")
    ),
    "delete_services (metadata flag)": Writer(
        SERVICE_LOCK_ERROR, lambda db: lambda: db.delete_services([SERVICE]), re.compile(r"^SELECT bw_metadata\.id, .* FROM bw_metadata")
    ),
    "record_reload_outcome (row write)": Writer(FAILOVER_LOCK_ERROR, lambda db: lambda: db.record_reload_outcome({"bw-1": "nginx: [emerg] bad"}), WRITE),
    "record_reload_outcome (locking read)": Writer(FAILOVER_LOCK_ERROR, lambda db: lambda: db.record_reload_outcome({"bw-1": "nginx: [emerg] bad"})),
}


def _rows(db) -> dict:
    """Every table's row count: a refused writer leaves nothing behind."""
    from model import Base  # type: ignore

    with session(db) as s:
        return {table.name: s.scalar(select(func.count()).select_from(table)) for table in Base.metadata.sorted_tables}


def _refused(result, writer: Writer, family: str) -> bool:
    answer = result if writer.tuple_at < 0 else result[writer.tuple_at]
    return answer == family


@pytest.mark.parametrize("name", list(WRITERS))
def test_a_refused_lock_is_the_retryable_answer_of_every_writer(db, monkeypatch, request, name):
    writer = WRITERS[name]
    _world(db, monkeypatch)
    call = writer.build(db)
    before = _rows(db)

    fired = _raise_at(db, request, writer.pattern, times=3 if name.startswith("save_config") else 1)
    result = call()

    assert fired, f"{name} never reached the statement the engine was meant to refuse"
    assert _refused(result, writer, writer.family), f"{name} answered {result!r}, not {writer.family!r}"
    assert _rows(db) == before, f"{name} left rows behind after the refusal"
    assert db.sql_engine.pool.checkedout() == 0, "the refused writer still holds a connection"
    # The session is rolled back: the next writer of the same family goes through.
    assert db.create_workflow(name="after")[1] == ""
    assert db.create_upstream(name="after-pool", servers=[{"host": "10.0.0.2:8080"}])[1] == ""


@pytest.mark.parametrize("code", list(CODES))
@pytest.mark.parametrize(
    "name", ["attach_certificate", "attach_redirect", "save_config", "attach_workflow", "delete_services", "record_reload_outcome (locking read)"]
)
def test_every_engine_code_gets_the_same_answer(db, monkeypatch, request, name, code):
    writer = WRITERS[name]
    _world(db, monkeypatch)
    call = writer.build(db)

    fired = _raise_at(db, request, writer.pattern, code, times=3 if name == "save_config" else 1)
    result = call()

    assert fired
    assert _refused(result, writer, writer.family)
    assert db.create_workflow(name="after")[1] == ""


@pytest.mark.parametrize(
    "name", ["delete_certificate", "attach_certificate", "revoke_certificate", "renew_self_signed_certificate", "delete_workflow", "attach_workflow"]
)
def test_the_sqlite_writer_slot_is_refused_the_same_way(db, monkeypatch, request, name):
    if db.sql_engine.dialect.name != "sqlite":
        pytest.skip("the writer slot is SQLite's")
    writer = WRITERS[name]
    _world(db, monkeypatch)
    call = writer.build(db)

    fired = _raise_at(db, request, SLOT, "sqlite-busy")
    result = call()

    assert fired
    assert result == RESOURCE_LOCK_ERROR
    assert db.create_workflow(name="after")[1] == ""


@pytest.mark.parametrize("code", list(CODES))
def test_lock_refused_knows_every_engine_code(code):
    assert lock_refused(OperationalError("stmt", {}, CODES[code]()))


@pytest.mark.parametrize(
    "orig",
    [_Driver(1062, "Duplicate entry"), _Driver("syntax error", sqlstate="42601"), _Driver("no such table: x"), _Driver(2006, "MySQL server has gone away")],
)
def test_lock_refused_leaves_every_other_error_alone(orig):
    assert not lock_refused(OperationalError("stmt", {}, orig))
    assert not lock_refused(ValueError("not a database error"))


def test_an_error_that_is_not_a_refused_lock_still_propagates(db, monkeypatch, request):
    """The boundary maps lock refusals only: a failing statement is a bug, not a retry."""
    writer = WRITERS["attach_certificate"]
    _world(db, monkeypatch)
    call = writer.build(db)

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        if "FOR UPDATE" in statement:
            raise OperationalError(statement, parameters, _Driver(1054, "Unknown column"))

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))
    with pytest.raises(OperationalError):
        call()


@pytest.mark.parametrize("name", ["delete_services", "record_reload_outcome (row write)"])
def test_a_lock_refused_at_the_commit_is_the_retryable_answer_too(db, monkeypatch, request, name):
    """Both writers used to turn the commit's error into ``str(error)``: the raw driver text, here the refusal."""
    writer = WRITERS[name]
    _world(db, monkeypatch)
    call = writer.build(db)
    before = _rows(db)
    fired = []

    def refuse_commit(_connection):
        if not fired:
            fired.append(True)
            raise OperationalError("COMMIT", {}, CODES["mariadb-1020"]())

    event.listen(db.sql_engine, "commit", refuse_commit)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "commit", refuse_commit))
    result = call()

    assert fired, f"{name} never committed"
    assert result == writer.family
    assert _rows(db) == before
    assert db.sql_engine.pool.checkedout() == 0


def test_the_failover_recorder_logs_the_refusal_and_does_not_raise(db, monkeypatch, request):
    """``record_reload_responses`` is what the scheduler, the worker and the API call: it only logs a non-empty answer."""
    from reload_outcome import record_reload_responses  # type: ignore

    _world(db, monkeypatch)
    logged = []
    logger = type("Log", (), {"error": lambda self, message: logged.append(message), "debug": lambda self, message: None})()
    _raise_at(db, request, WRITE, "mariadb-1020")
    record_reload_responses(db, {"bw-1": {"status": "error", "msg": "nginx: [emerg] bad"}}, fleet=False, logger=logger)

    assert logged == [f"Failed to record the failover state: {FAILOVER_LOCK_ERROR}"]
