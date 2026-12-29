"""A flag write that tolerates an old schema must never swallow a refused row lock.

The writers flag ``bw_metadata`` / ``bw_plugins`` ("something changed") inside ``suppress(ProgrammingError, OperationalError)``
so that a database still on an older schema keeps working. The same block also swallowed a refused lock (PostgreSQL ``40P01`` /
``55P03``, MariaDB 1020 / 1205 / 1213, SQLite busy): on PostgreSQL the transaction is then aborted, so the commit that follows
either answers with raw driver text or reports success on a write that never happened. ``tolerate_old_schema`` is the
replacement: it keeps the old-schema tolerance and lets a refused lock out.

SQLite cannot raise those errors, so each case injects the driver error at the swallowed statement through a
``before_cursor_execute`` listener (the style of ``test_lock_refusal_boundary.py``). The three writers behind the refusal
boundary are in that file's ``WRITERS`` table; the writers below are not behind it, so the refusal reaches the caller as the
``OperationalError`` any other refused statement of theirs already is (or, inside a handler that returns the error text, as
that text). The real engines have not run for these cases::

    .venv-unit/bin/pytest tests/unit/db/test_suppressed_lock_refusal.py --db-engines=postgresql,mariadb -p no:cacheprovider
"""

import base64
import json
import re
from typing import Any, Callable, NamedTuple, Optional

import pytest
from db_methods.common import lock_refused  # type: ignore
from db_methods.instances import ENROLLMENT_REJECTED  # type: ignore
from fixtures.seed import add_plugin, make_external_plugin, seed_minimal, session
from model import Instances, Metadata, Plugins  # type: ignore
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from test_location_guard_templates import _seed
from test_lock_refusal_boundary import CODES, WRITERS, _Driver, _refused, _rows, _world, render_for_update_on_sqlite  # noqa: F401

METADATA = re.compile(r"^SELECT bw_metadata\.id, .* FROM bw_metadata")
METADATA_WRITE = re.compile(r"^UPDATE bw_metadata")
PLUGINS_WRITE = re.compile(r"^UPDATE bw_plugins")

_KEY_ID = "test-key-1"
_KEYRING = json.dumps({_KEY_ID: base64.b64encode(b"\x00" * 32).decode()})

LOCK_CODES = ["postgresql-40P01", "mariadb-1020"]


def _inject(db, request, pattern: re.Pattern, error: Callable[[], Exception], after: int = 0) -> list:
    """Raise ``error()`` at the ``after``-th (0-based) statement matching ``pattern``, once."""
    seen: list = []
    fired: list = []

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        flat = " ".join(statement.split())
        if not fired and pattern.search(flat):
            seen.append(flat)
            if len(seen) > after:
                fired.append(flat)
                raise OperationalError(flat, parameters, error())

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))
    return fired


class Site(NamedTuple):
    build: Callable  # prepares the world, returns the call to run
    pattern: re.Pattern  # the swallowed statement
    after: int = 0  # matching statements that run before it (a keyring read, say)
    # What the unfixed code reported: success. The fixed code raises, or answers an error text, or (a redemption) rejects.
    answer: str = "raises"  # "raises" | "text" | "rejected"
    ok: Callable[[Any], bool] = lambda result: result == ""  # the result when the old-schema error is tolerated
    probe: Optional[Callable] = None  # what the refused call must leave untouched
    atomic: bool = True  # False: the writer commits per plugin, before its flag write, so the refusal arrives after those rows landed


def _plugin_probe(db):
    with session(db) as s:
        return sorted((p.id, p.enabled) for p in s.scalars(select(Plugins)).all())


def _instances_probe(db):
    with session(db) as s:
        return sorted(
            (i.hostname, i.name, i.status, bool(i.credential_ciphertext), i.credential_revoked_at is None) for i in s.scalars(select(Instances)).all()
        )


def _flags(db):
    with session(db) as s:
        row = s.get(Metadata, 1)
        return None if row is None else (row.custom_configs_changed, row.external_plugins_changed, row.instances_changed)


def _initialized(db, monkeypatch, *, keyring: bool = False):
    if keyring:
        monkeypatch.setenv("CERTIFICATE_ENCRYPTION_KEYS", _KEYRING)
        monkeypatch.setenv("CERTIFICATE_ENCRYPTION_ACTIVE_KEY", _KEY_ID)
    db.initialize_db("1.7.0", "Docker")


def _instance(db, monkeypatch, *, keyring: bool = False, method: str = "ui"):
    _initialized(db, monkeypatch, keyring=keyring)
    assert db.add_instance("bw-1", 5000, "bwapi", method) == ""


def _external_plugin(db):
    seed_minimal(db)
    add_plugin(db, "extplug", type="external", method="ui")


def _config(name: str = "snippet") -> dict:
    return {"type": "http", "name": name, "data": "# hello", "method": "manual"}


# The ``build`` of every site takes ``(db, monkeypatch)``.
SITES = {
    "seed_default_server_service": Site(lambda db, mp: (_seed(db), db.seed_default_server_service)[1], PLUGINS_WRITE, probe=_flags),
    # Behind the location lock since the template reference check: the refusal is the retryable text, not the driver error.
    "delete_plugin": Site(lambda db, mp: (_external_plugin(db), lambda: db.delete_plugin("extplug", "ui"))[1], METADATA, answer="text", probe=_plugin_probe),
    "set_plugin_enabled": Site(lambda db, mp: (_external_plugin(db), lambda: db.set_plugin_enabled("extplug", False))[1], METADATA, probe=_plugin_probe),
    # Both passes of the synchronisation are behind the refusal boundary: the refusal is the retryable text, not the driver error.
    "update_external_plugins": Site(
        lambda db, mp: (seed_minimal(db), lambda: db.update_external_plugins([make_external_plugin("newplug")], _type="external"))[1],
        METADATA,
        answer="text",
    ),
    "save_custom_configs": Site(
        lambda db, mp: (seed_minimal(db), lambda: db.save_custom_configs([_config()], "manual", changed=True))[1], METADATA, probe=_flags
    ),
    "upsert_custom_config": Site(
        lambda db, mp: (seed_minimal(db), lambda: db.upsert_custom_config("http", "snippet", _config()))[1], METADATA, answer="text", probe=_flags
    ),
    "add_instance": Site(
        lambda db, mp: (_initialized(db, mp), lambda: db.add_instance("bw-9", 5000, "bwapi", "manual", changed=True))[1], METADATA, probe=_instances_probe
    ),
    "delete_instances": Site(lambda db, mp: (_instance(db, mp), lambda: db.delete_instances(["bw-1"]))[1], METADATA, probe=_instances_probe),
    "delete_instance": Site(lambda db, mp: (_instance(db, mp), lambda: db.delete_instance("bw-1"))[1], METADATA, probe=_instances_probe),
    "update_instances": Site(
        lambda db, mp: (
            _instance(db, mp, method="autoconf"),
            lambda: db.update_instances([{"hostname": "bw-2", "env": {"API_HTTP_PORT": 5000, "API_SERVER_NAME": "bwapi"}}], "autoconf"),
        )[1],
        METADATA,
        probe=_instances_probe,
    ),
    "update_instance_fields": Site(
        lambda db, mp: (_instance(db, mp), lambda: db.update_instance_fields("bw-1", name="renamed"))[1],
        METADATA_WRITE,
        answer="text",
        probe=_instances_probe,
    ),
    "set_instance_credential": Site(
        lambda db, mp: (_instance(db, mp, keyring=True), lambda: db.set_instance_credential("bw-1", "tok"))[1],
        METADATA_WRITE,
        answer="text",
        probe=_instances_probe,
    ),
    "redeem_enrollment_code": Site(
        lambda db, mp: (_instance(db, mp, keyring=True), (lambda code: lambda: db.redeem_enrollment_code("bw-1", code))(db.issue_enrollment_code("bw-1")[0]))[
            1
        ],
        METADATA_WRITE,
        answer="rejected",
        ok=lambda result: result[1] == "",
        probe=_instances_probe,
    ),
    "revoke_instance_enrollment": Site(
        lambda db, mp: (_instance(db, mp, keyring=True), lambda: db.revoke_instance_enrollment("bw-1"))[1],
        METADATA_WRITE,
        answer="text",
        probe=_instances_probe,
    ),
}


def _run(db, monkeypatch, request, name: str, error: Callable[[], Exception]):
    site = SITES[name]
    call = site.build(db, monkeypatch)
    before = (_rows(db), site.probe(db) if site.probe else None)
    fired = _inject(db, request, site.pattern, error, site.after)
    return site, call, before, fired


@pytest.mark.parametrize("code", LOCK_CODES)
@pytest.mark.parametrize("name", list(SITES))
def test_a_refused_lock_at_the_flag_write_is_not_swallowed(db, monkeypatch, request, name, code):
    site, call, before, fired = _run(db, monkeypatch, request, name, CODES[code])

    if name == "redeem_enrollment_code" and code == "mariadb-1020":
        # A snapshot restart is the one refusal a redemption runs again (FIX-ENROLL-1020): the rerun is a fresh transaction, and the
        # refusal was injected once, so the code is redeemed.
        assert call()[1] == "" and fired
        assert db.sql_engine.pool.checkedout() == 0
        return

    if name == "upsert_custom_config" and code == "mariadb-1020":
        # The custom config save runs again on a snapshot restart too.
        assert call() == "" and fired
        assert db.sql_engine.pool.checkedout() == 0
        return

    if site.answer == "raises":
        with pytest.raises(OperationalError) as refusal:
            call()
        assert lock_refused(refusal.value)
    else:
        result = call()
        assert fired, f"{name} never reached the statement the engine was meant to refuse"
        if site.answer == "text":
            assert result != "", f"{name} reported success on a write whose flag lock was refused"
        else:
            assert result[0] is None and result[1] == ENROLLMENT_REJECTED, f"{name} answered {result!r}"

    assert fired, f"{name} never reached the statement the engine was meant to refuse"
    if site.atomic:
        assert (_rows(db), site.probe(db) if site.probe else None) == before, f"{name} left a half-written state behind the refusal"
    assert db.sql_engine.pool.checkedout() == 0, "the refused writer still holds a connection"


@pytest.mark.parametrize("name", list(SITES))
def test_an_old_schema_error_at_the_flag_write_is_still_tolerated(db, monkeypatch, request, name):
    """A column or table the schema does not have yet is not a lock: the flag write is skipped and the writer carries on."""
    site, call, before, fired = _run(db, monkeypatch, request, name, lambda: _Driver(1054, "Unknown column 'external_plugins_changed'"))

    result = call()

    assert fired, f"{name} never reached the statement the old schema was meant to fail"
    assert site.ok(result), f"{name} answered {result!r}"


@pytest.mark.parametrize("name", ["update_template (metadata flag)", "delete_template (metadata flag)", "delete_services (metadata flag)"])
@pytest.mark.parametrize("code", LOCK_CODES)
def test_a_refused_lock_at_the_flag_write_reaches_the_refusal_boundary(db, monkeypatch, request, name, code):
    """The three writers behind the boundary: the refusal is their family's retryable answer, nothing is left behind."""
    writer = WRITERS[name]
    _world(db, monkeypatch)
    call = writer.build(db)
    before = _rows(db)

    fired = _inject(db, request, writer.pattern, CODES[code])
    result = call()

    assert fired, f"{name} never reached the swallowed statement"
    assert _refused(result, writer, writer.family), f"{name} answered {result!r}, not {writer.family!r}"
    assert _rows(db) == before
    assert db.sql_engine.pool.checkedout() == 0


@pytest.mark.parametrize("name", ["update_template (metadata flag)", "delete_template (metadata flag)", "delete_services (metadata flag)"])
def test_an_old_schema_error_is_tolerated_behind_the_boundary_too(db, monkeypatch, request, name):
    writer = WRITERS[name]
    _world(db, monkeypatch)
    call = writer.build(db)

    fired = _inject(db, request, writer.pattern, lambda: _Driver(1054, "Unknown column 'custom_configs_changed'"))
    result = call()

    assert fired
    assert result == "", f"{name} answered {result!r}"
