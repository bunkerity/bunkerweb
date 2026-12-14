"""Deleting a certificate or a workflow must not race with attaching it to a service.

``delete_certificate`` and ``delete_workflow`` check "is it attached", then delete. An attach
that commits between the check and the delete used to leave a service that had just been given
a certificate (or a workflow) without it, and both calls reported success. Each test runs the
two writers on two real connections, in both orders, and pauses the first one at the point the
race needs: after its delete passed the attachment check, or after its attach passed its checks
and before it inserts the attachment.

Run on the server engines with ``--db-engines=postgresql,mariadb``; the queue-state probes for
those engines are written from the engines' documentation.
"""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event, get_ident
from time import monotonic, sleep

import pytest
from certificate_utils import generate_self_signed  # type: ignore
from fixtures.seed import seed_minimal, session
from model import Plugins, ResourceAttachments, Resources  # type: ignore
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_location_guard_templates import SERVICE, _assert_lock_released, _dialect, _pause_before_delete, _scalar

LOCK_REFUSAL = "Could not lock the resource. Retry the operation."


def _certificate(db, monkeypatch) -> str:
    monkeypatch.setenv("CERTIFICATE_ENCRYPTION_KEYS", '{"v1":"' + b64encode(b"k" * 32).decode() + '"}')
    monkeypatch.setenv("CERTIFICATE_ENCRYPTION_ACTIVE_KEY", "v1")
    certificate, private_key = generate_self_signed("race.example.com", [])
    error, resource_id = db.create_certificate(name="race", source="selfsigned", certificate_pem=certificate, private_key_pem=private_key)
    assert error == ""
    return resource_id


def _workflow(db) -> str:
    resource_id, error = db.create_workflow(name="race")
    assert error == ""
    return resource_id


class Kind:
    """What differs between the two resources: the calls and their answers."""

    def __init__(self, db, monkeypatch, name: str):
        seed_minimal(db)
        self.db, self.name = db, name
        if name == "certificate":
            self.noun, self.resource = "Certificate", _certificate(db, monkeypatch)
        else:
            with session(db) as s:
                s.add(Plugins(id="workflows", name="Workflows", description="d", version="1.0"))
            self.noun, self.resource = "Workflow", _workflow(db)

    def delete(self) -> str:
        return self.db.delete_certificate(self.resource) if self.name == "certificate" else self.db.delete_workflow(self.resource)

    def attach(self) -> str:
        if self.name == "certificate":
            # Not primary: a primary attach issues an UPDATE first, and the pause below must sit before any write.
            return self.db.attach_certificate(self.resource, SERVICE, primary=False)
        return self.db.attach_workflow(self.resource, SERVICE)

    def attachments(self) -> list:
        with session(self.db) as s:
            return list(s.scalars(select(ResourceAttachments.resource_id)).all())

    def exists(self) -> bool:
        with session(self.db) as s:
            return s.get(Resources, self.resource) is not None

    def after_the_race(self) -> None:
        """Nothing stays locked, and an ordinary write on a pooled connection still works."""
        _assert_lock_released(self.db)
        if self.name == "certificate":
            other = _certificate_named(self.db, "after")
            assert self.db.attach_certificate(other, SERVICE) == ""
        else:
            other, error = self.db.create_workflow(name="after")
            assert error == ""
            assert self.db.attach_workflow(other, SERVICE) == ""
        _assert_lock_released(self.db)


def _certificate_named(db, name: str) -> str:
    certificate, private_key = generate_self_signed(f"{name}.example.com", [])
    error, resource_id = db.create_certificate(name=name, source="selfsigned", certificate_pem=certificate, private_key_pem=private_key)
    assert error == ""
    return resource_id


def _is_resource_lock(dialect: str, statement: str) -> bool:
    """The first statement a writer sends to take its hold on the resource."""
    if dialect == "sqlite":
        return statement == "BEGIN IMMEDIATE"
    flat = " ".join(statement.split())
    return "bw_resources" in flat and "FOR UPDATE" in flat


def _queued_behind_a_row_lock(db, dialect: str) -> bool:
    """Whether a session waits for a row lock on the server itself (documentation-based on the server engines)."""
    if dialect == "postgresql":
        return _scalar(db, "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'") >= 1
    if dialect == "mysql":
        return _scalar(db, "SELECT count(*) FROM information_schema.INNODB_TRX WHERE trx_state = 'LOCK WAIT'") >= 1
    return True


def _pause_before_attachment_insert(monkeypatch):
    """An attach reaches ``Session.add(ResourceAttachments)`` once every check passed, before its first write."""
    original = Session.add

    def pause(after_preflight):
        def add(self, instance, *args, **kwargs):
            if isinstance(instance, ResourceAttachments):
                after_preflight()
            return original(self, instance, *args, **kwargs)

        monkeypatch.setattr(Session, "add", add)

    return pause


def _require_queue_probe(db, dialect: str) -> None:
    """Skip, before any thread starts, when the server will not let the test user see its own lock waits.

    ``information_schema.INNODB_TRX`` needs the PROCESS privilege (error 1227), which the throwaway
    MariaDB of ``misc/dev/docker-compose.test-db.yml`` does not grant to ``bw``.
    """
    if dialect != "mysql":
        return
    try:
        _queued_behind_a_row_lock(db, dialect)
    except OperationalError as e:
        if e.orig is None or e.orig.args[:1] != (1227,):
            raise
        pytest.skip("the test user needs the PROCESS privilege to read information_schema.INNODB_TRX (GRANT PROCESS ON *.* TO 'bw'@'%')")


def _race(db, first_write, second_write, pause_with):
    """Run ``first_write``; pause it after its checks and start ``second_write`` there."""
    dialect = _dialect(db)
    _require_queue_probe(db, dialect)
    entered = Event()
    owner = get_ident()
    timeline = []
    connections = {}
    contender = None

    def observe(connection, _cursor, statement, _parameters, _context, _executemany):
        if not _is_resource_lock(dialect, statement):
            return
        writer = "first" if get_ident() == owner else "second"
        connections.setdefault(writer, connection.connection.driver_connection)
        if writer == "second":
            timeline.append("second requested the resource lock")
            entered.set()

    def observe_commit(_connection):
        timeline.append(f"{'first' if get_ident() == owner else 'second'} committing")

    def run_contender():
        try:
            return second_write()
        except BaseException as e:
            timeline.append(f"second raised {e!r}")
            raise
        finally:
            entered.set()

    def after_preflight():
        nonlocal contender
        if get_ident() != owner or contender is not None:
            return
        timeline.append("first finished its checks")
        contender = executor.submit(run_contender)
        assert entered.wait(10), timeline
        if dialect != "sqlite":
            deadline = monotonic() + 4
            # information_schema.INNODB_TRX serves a cache that is refreshed only after 100 ms without a
            # read, so a probe polling faster than that keeps reading the snapshot taken before the wait began.
            while True:
                sleep(0.15)
                if _queued_behind_a_row_lock(db, dialect):
                    break
                assert monotonic() < deadline, timeline
            timeline.append("second waiting on the server")

    pause_with(after_preflight)
    event.listen(db.sql_engine, "before_cursor_execute", observe)
    event.listen(db.sql_engine, "commit", observe_commit)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first_result = first_write()
            assert contender is not None, first_result
            second_result = contender.result(timeout=10)
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", observe)
        event.remove(db.sql_engine, "commit", observe_commit)

    print(f"{dialect}: {timeline}. First result: {first_result!r}. Second result: {second_result!r}")
    expected = ["first finished its checks", "second requested the resource lock"]
    if dialect != "sqlite":
        expected.append("second waiting on the server")
    assert timeline[: len(expected) + 1] == [*expected, "first committing"], timeline
    assert "second committing" not in timeline[: len(expected) + 1], timeline
    assert connections["first"] is not connections["second"]
    return first_result, second_result


@pytest.mark.parametrize("kind", ["certificate", "workflow"])
@pytest.mark.parametrize("first", ["delete", "attach"])
def test_deleting_serializes_with_attaching(db, monkeypatch, kind, first):
    resource = Kind(db, monkeypatch, kind)

    if first == "delete":
        first_result, second_result = _race(db, resource.delete, resource.attach, _pause_before_delete(monkeypatch))
        # The delete won: the attach must find the resource gone, never attach to it and be erased.
        assert (first_result, second_result) == ("", f"{resource.noun} not found")
        assert resource.attachments() == []
        assert not resource.exists()
    else:
        first_result, second_result = _race(db, resource.attach, resource.delete, _pause_before_attachment_insert(monkeypatch))
        # The attach won: the delete must see the attachment and refuse.
        assert (first_result, second_result) == ("", f"{resource.noun} is attached to a service")
        assert resource.attachments() == [resource.resource]
        assert resource.exists()
    resource.after_the_race()


@contextmanager
def _write_lock_held_elsewhere(db):
    """Hold SQLite's single writer slot on a separate connection, as a competing writer would."""
    with db.sql_engine.connect() as holder:
        holder.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            yield
        finally:
            holder.rollback()


@pytest.mark.parametrize("kind", ["certificate", "workflow"])
@pytest.mark.parametrize("operation", ["delete", "attach"])
def test_a_busy_database_refuses_and_can_retry(db, monkeypatch, kind, operation):
    if _dialect(db) != "sqlite":
        pytest.skip("the server engines wait on the row lock until their lock wait timeout; the refusal text is mapped from their error codes")
    resource = Kind(db, monkeypatch, kind)
    call = resource.delete if operation == "delete" else resource.attach

    with _write_lock_held_elsewhere(db):
        started = monotonic()
        assert call() == LOCK_REFUSAL
        print(f"refused after {monotonic() - started:.2f}s")
    assert resource.attachments() == []
    assert resource.exists()
    _assert_lock_released(db)

    assert call() == ""
    assert resource.exists() == (operation == "attach")
    _assert_lock_released(db)
