#!/usr/bin/env python3
"""Shared infrastructure for the Database core class and its domain mixins.

Everything here used to live at module level in Database.py. It is imported by
Database.py *and* by every mixin module, so it must not import Database.py
(hard rule: no mixin-side import of Database.py — that would be circular).

Import-time side effects (install_as_MySQLdb, the sqlite PRAGMA listener and
the SAWarning filter) execute exactly once on first import, which Database.py
performs before creating any engine — identical timing to the previous layout.
"""

import contextlib
from contextlib import contextmanager, suppress
from functools import wraps
from inspect import CO_GENERATOR, currentframe
from logging import Logger, getLogger
from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED, Connection as SQLiteConnection
from threading import RLock
from time import sleep
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple, TypeVar
from warnings import filterwarnings

from model import (  # type: ignore
    Bw_cli_commands,
    Custom_configs,
    Jobs,
    Jobs_cache,
    Multiselects,
    Plugin_pages,
    Plugins,
    ResourceGroup_entries,
    ResourceGroups,
    ResourceAttachments,
    Selects,
    Services,
    Services_settings,
    Settings,
    Template_custom_configs,
    Template_settings,
    Template_steps,
    Templates,
)

from .blobs import blob_sweep

from common_utils import normalize_check_value, normalize_list_value, normalize_select_value, trim_scalar_value  # type: ignore
from unit_parser import normalize_unit  # type: ignore

from pymysql import install_as_MySQLdb
from sqlalchemy import delete, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, DatabaseError, OperationalError, ProgrammingError, SAWarning

install_as_MySQLdb()

LOCK = RLock()


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, _):
    if isinstance(dbapi_connection, SQLiteConnection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        # WAL lets readers and one writer coexist, but a second writer still gets an
        # immediate "database is locked" because sqlite's default busy timeout is 0.
        # The scheduler, the API and the worker all write to the same file.
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


filterwarnings("ignore", category=SAWarning, message="DELETE statement on table .* expected to delete")

T = TypeVar("T")


# Shared DATABASE_POOL_* defaults used by Database.py.
DEFAULT_POOL_SIZE = 40
DEFAULT_POOL_MAX_OVERFLOW = 20
DEFAULT_POOL_TIMEOUT = 5
DEFAULT_POOL_RECYCLE = 1800
DEFAULT_POOL_PRE_PING = True

# Methods that mean "a human edited this through a first-class interface". They overwrite one
# another freely. "wizard" belongs here: the setup wizard creates its service with that method and
# then writes the service's settings as "ui", so the two must be interchangeable or every later
# edit of that service is silently dropped -- setting edits (#3751) and draft/undraft alike.
# What makes the wizard service special is that it cannot be deleted, which is enforced separately
# (api/app/routers/services.py) and deliberately NOT by this set: the deletion-ownership gates in
# config_save.py keep spelling ("ui", "api") on purpose.
# Lives here rather than in Database.py so the mixins can import it without a circular import.
EDITABLE_METHODS = frozenset({"ui", "api", "wizard"})


def canonicalize_setting_value(
    setting_type: Optional[str],
    value: Any,
    separator: Optional[str] = " ",
    options: Optional[List[str]] = None,
    case_insensitive: bool = False,
) -> Any:
    """Return the canonical stored form for a setting value."""
    value = trim_scalar_value(setting_type, value)
    if setting_type == "check":
        return normalize_check_value(value)
    if setting_type in ("size", "duration"):
        if value == "":
            return value
        return normalize_unit(setting_type, value)
    if setting_type == "select":
        return normalize_select_value(value, options or [], case_insensitive=case_insensitive)
    if setting_type in ("multiselect", "multivalue"):
        value = normalize_list_value(value, separator or " ")
        if setting_type == "multiselect":
            return normalize_select_value(
                value,
                options or [],
                multi=True,
                separator=separator or " ",
                case_insensitive=case_insensitive,
            )
    return value


# The four retryable refusals a lock-taking writer returns. The text is the contract: the API recognises a refusal by exact equality.
# They live here, not in their domain modules, because every one of those imports this module.
LOCATION_LOCK_ERROR = "Could not lock location writes. Retry the operation."
RESOURCE_LOCK_ERROR = "Could not lock the resource. Retry the operation."
SERVICE_LOCK_ERROR = "Could not lock the services. Retry the operation."
FAILOVER_LOCK_ERROR = "Could not lock the failover state. Retry the operation."
LOCK_REFUSAL_MESSAGES = frozenset({LOCATION_LOCK_ERROR, RESOURCE_LOCK_ERROR, SERVICE_LOCK_ERROR, FAILOVER_LOCK_ERROR})
# Not a lock refusal (no lock was refused, the set above stays the four lock sentences): ``save_config`` returns it, never raises it, when the
# ``config_token`` it was given no longer matches the stored configuration. Nothing was written and the caller may reload and send it again.
STALE_CONFIG_ERROR = "The configuration was modified by another change while this one was being prepared, nothing was saved. Reload it and try again"
# How a sentence of ``save_config``'s data-loss guards starts: the request is refused and nothing was written.
SAVE_REFUSAL_PREFIX = "Refused to save, nothing was written: "


class LockRefused(Exception):
    """The engine gave up on a lock a writer asked for; the message is the retryable refusal its callers return."""


def lock_refused(error: BaseException) -> bool:
    """Whether the engine gave up waiting for a lock (or on a lock-ordering conflict), as opposed to failing for another reason.

    The one classifier every lock-taking writer shares: SQLite ``SQLITE_BUSY``/``SQLITE_LOCKED``; PostgreSQL ``55P03``
    (lock_not_available) and ``40P01`` (deadlock_detected); MariaDB/MySQL 1205 (lock wait timeout) and 1213 (deadlock).
    1020 is MariaDB's ``innodb_snapshot_isolation`` (on by default since 11.6): a statement that waited for a row lock found
    the row changed or deleted after the transaction's snapshot, and asks for a restart instead of answering "no row".
    Retrying the operation is the restart.
    """
    orig = getattr(error, "orig", None)
    if not isinstance(error, OperationalError) or orig is None:
        return False
    if (getattr(orig, "sqlite_errorcode", 0) & 0xFF) in (SQLITE_BUSY, SQLITE_LOCKED):
        return True
    return (getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)) in ("55P03", "40P01") or orig.args[:1] in ((1205,), (1213,), (1020,))


_TRANSACTION_LOST = "bw_transaction_lost"


def mark_transaction_lost(error: BaseException) -> BaseException:
    """Mark ``error`` as one that ended the writer's transaction: a savepoint cleanup failed and the outer transaction was discarded.

    The error stays what it was (a refused lock is still one), but no compatibility fallback may swallow it: the writes the writer
    made before it are gone, so carrying on and reporting success would report a save that never happened.
    """
    with suppress(AttributeError):
        setattr(error, _TRANSACTION_LOST, True)
    return error


def transaction_lost(error: BaseException) -> bool:
    """Whether :func:`mark_transaction_lost` marked ``error``: a handler that tolerates an error must let this one out."""
    return getattr(error, _TRANSACTION_LOST, False) is True


def old_schema_error(error: BaseException) -> bool:
    """Whether the engine says a table or a column does not exist, which is what a database on an older schema answers.

    SQLite ``no such table`` / ``no such column``; PostgreSQL ``42P01`` (undefined_table) / ``42703`` (undefined_column);
    MariaDB/MySQL 1146 (no such table) / 1054 (unknown column). Anything else is a real failure.
    """
    orig = getattr(error, "orig", None)
    if not isinstance(error, (ProgrammingError, OperationalError)) or orig is None or transaction_lost(error):
        return False
    if (getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)) in ("42P01", "42703") or orig.args[:1] in ((1146,), (1054,)):
        return True
    return isinstance(getattr(orig, "sqlite_errorcode", None), int) and str(orig).startswith(("no such table", "no such column"))


@contextmanager
def _keeps_first_error(session: Any) -> Iterator[None]:
    """Raise the error that ended a savepoint when a failed ``ROLLBACK TO SAVEPOINT`` was raised over it.

    A failed flush makes SQLAlchemy roll the savepoint back itself, before any handler of ours sees the failure. MariaDB ends
    the whole transaction on a snapshot restart (1020) or a deadlock (1213), so that rollback answers 1305 and replaces the
    engine's error. The first error goes out instead, marked: the transaction, and every write made in it, is gone.
    """
    try:
        yield
    except DBAPIError as cleanup_error:
        first = cleanup_error.__context__
        # Already marked: a helper below raised the failed cleanup itself, on purpose.
        if first is None or transaction_lost(cleanup_error) or not str(cleanup_error.statement).startswith("ROLLBACK TO SAVEPOINT"):
            raise
        _discard_transaction(session)
        raise mark_transaction_lost(first)


@contextmanager
def tolerate_old_schema(session: Any = None) -> Iterator[None]:
    """Skip a statement a database on an older schema cannot run (a missing table or column); any other error goes out.

    The flag writes (``bw_metadata``, ``bw_plugins``) are best effort for such a database. ``suppress(ProgrammingError,
    OperationalError)`` also swallowed a refused lock: PostgreSQL then leaves the transaction aborted, so the commit that
    follows answers with raw driver text or reports success on a write that never happened. A refused lock, like every
    error that is not an old-schema one, goes out instead, to :func:`lock_refusal_boundary` in a writer behind it.

    Pass the writer's ``session``: the pending writes are flushed first, then the statement runs in a savepoint that is rolled
    back when the old-schema error is tolerated, so PostgreSQL's transaction survives it and the commit keeps the writes
    before the block. Without a session the block only narrows the tolerance and a PostgreSQL transaction stays aborted.
    """
    if session is None:
        try:
            yield
        except (ProgrammingError, OperationalError) as exc:
            if not old_schema_error(exc):
                raise
        return

    # Outside the try: a failing business write is not an old-schema error, whatever it says.
    session.flush()
    with _keeps_first_error(session):
        savepoint = session.begin_nested()
        try:
            yield
        except (ProgrammingError, OperationalError) as exc:
            # Any other error leaves the savepoint alone: the caller's rollback ends the whole transaction, and rolling a savepoint
            # back after a MariaDB deadlock (which already ended it) would raise a second error over the first.
            if not old_schema_error(exc):
                raise
            cleanup_error = _roll_back_savepoint(session, savepoint)
            if cleanup_error is not None:
                # Tolerating the old-schema error means carrying on with this transaction, and it is gone: the caller gets the failure
                # (not the old-schema error, which an enclosing tolerant block would swallow).
                raise mark_transaction_lost(cleanup_error) from exc
        else:
            savepoint.commit()


@contextmanager
def savepoint_scope(session: Any) -> Iterator[None]:
    """A savepoint whose cleanup can never replace the error that ended it: ``with session.begin_nested():`` without that flaw.

    Leaving ``begin_nested()`` on an exception rolls the savepoint back, and when the engine has already ended the whole
    transaction (a MariaDB deadlock, 1213) that rollback raises a second error (1305, savepoint does not exist) which replaces
    the first: the caller then classifies the wrong error and a refused lock comes back as raw driver text. Here the original
    exception is the one raised, whatever the cleanup does, so ``except (ProgrammingError, OperationalError)`` around the block
    can call :func:`lock_refused` or :func:`old_schema_error` on what actually happened.
    """
    with _keeps_first_error(session):
        savepoint = session.begin_nested()
        try:
            yield
        except BaseException as exc:
            if _roll_back_savepoint(session, savepoint) is not None:
                # The outer transaction was discarded with the savepoint: the error is still the primary one, now marked so that
                # a caller that would tolerate it (a missing table, a unique conflict) lets it out instead of carrying on.
                mark_transaction_lost(exc)
            raise
        else:
            savepoint.commit()


def _discard_transaction(session: Any) -> None:
    """Roll the whole transaction back, or invalidate the session when even that fails (a connection that is gone)."""
    try:
        session.rollback()
    except Exception:
        # A ``scoped_session`` does not proxy ``invalidate``: reach the session it holds.
        with suppress(Exception):
            (session.registry() if hasattr(session, "registry") else session).invalidate()


def _roll_back_savepoint(session: Any, savepoint: Any) -> Optional[Exception]:
    """Roll ``savepoint`` back; when that fails, drop the outer transaction too and return the failure (``None`` when it worked).

    The failure is never raised here: the caller is already raising (or has just tolerated) an error it must not lose. But a cleanup
    that fails (a disconnect, an engine that ended the transaction) leaves the outer transaction in a state nobody knows, and a caller
    that goes on after the error (an old-schema fallback, a retry) would write on it. Rolling it back is what the lock boundary does
    for a refusal; the pending writes before the block are lost with it, which is what an unknown state costs.
    """
    try:
        savepoint.rollback()
    except Exception as cleanup_error:
        _discard_transaction(session)
        return cleanup_error
    return None


def _refusal_code(orig: Any) -> str:
    """The engine's own code for a refused lock: the MariaDB/MySQL error number, the PostgreSQL SQLSTATE, or the SQLite result code.

    MariaDB also sets an SQLSTATE (``HY000`` for 1020), which names a class of errors rather than the refusal, so it comes second.
    """
    if getattr(orig, "args", None) and isinstance(orig.args[0], int):
        return str(orig.args[0])
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code:
        return str(code)
    return f"sqlite:{orig.sqlite_errorcode}" if getattr(orig, "sqlite_errorcode", None) else "unknown"


def _writer_of(error: BaseException) -> str:
    """Name the writer a refusal came from: the first plain function in the traceback below the session helpers (generators)."""
    tb = error.__traceback__
    while tb is not None:
        code = tb.tb_frame.f_code
        if not code.co_flags & CO_GENERATOR:
            return code.co_name
        tb = tb.tb_next
    return "unknown"


def writer_on_stack() -> str:
    """Name the writer that is entering a session helper, for a refusal that has no traceback yet: the first caller that is not a helper."""
    frame = currentframe()
    while frame is not None:
        code = frame.f_code
        if not code.co_flags & CO_GENERATOR and code.co_filename not in (__file__, contextlib.__file__):
            return code.co_name
        frame = frame.f_back
    return "unknown"


def log_lock_refusal(logger: Optional[Logger], message: str, error: Optional[BaseException] = None, *, detail: str = "", writer: Optional[str] = None) -> None:
    """Log, once and at warning level, why a writer answers the retryable refusal ``message`` (the answer itself says nothing of the cause).

    ``error`` is the engine's :class:`OperationalError`. The line carries the writer and the engine's own code, nothing else:
    the driver message, the statement text and the parameters can all hold a secret (a quoted value, a comment), and any text
    read back out of the statement string, a table name included, can copy one. A refusal that never reached an exception (``GET_LOCK`` answered something other than 1) passes
    ``detail`` (a fixed text of the caller's) and its ``writer`` instead.
    """
    logger = logger or getLogger("BunkerWeb")
    if error is None:
        logger.warning(f"Lock refused for {writer or 'unknown'} ({message}): {detail}")
        return
    logger.warning(f"Lock refused for {writer or _writer_of(error)} ({message}) code={_refusal_code(getattr(error, 'orig', None))}")


@contextmanager
def lock_refusal_boundary(session: Any, message: str, logger: Optional[Logger] = None) -> Iterator[None]:
    """The transaction boundary of a lock-taking writer: a refused lock rolls the session back and becomes :class:`LockRefused`.

    Wrap the body of the writer's session in it (``location_write_session`` and ``resource_write_session`` both do), so the
    error is converted before ``_db_session`` sees an ``OperationalError`` and takes it for a lost connection. The method
    returns the refusal through :func:`refuses_on_lock_loss`. The conversion logs the original error once
    (:func:`log_lock_refusal`): the sentence the caller gets does not say what the engine refused.
    """
    try:
        yield
    except Exception as exc:
        # A refused lock, or an error that took the transaction with it (a failed savepoint cleanup): the writer's work is gone either
        # way and the operation is safe to run again, so both are the retryable refusal.
        if not (isinstance(exc, OperationalError) and lock_refused(exc)) and not transaction_lost(exc):
            raise
        log_lock_refusal(logger, message, exc)
        with suppress(Exception):
            session.rollback()
        raise LockRefused(message) from exc


@contextmanager
def write_session(db: Any, message: str) -> Iterator[Any]:
    """``db._db_session()`` for a writer that takes row locks, behind :func:`lock_refusal_boundary`.

    The session helper of the certificate, workflow and attachable-resource writers; ``location_write_session``
    is the same boundary behind the location lock. One shared function, so one rule for both.
    """
    with db._db_session() as session:
        with lock_refusal_boundary(session, message, db.logger):
            yield session


# A save refused with a snapshot restart (1020) three times in a row is refused: three attempts, the first included, a few milliseconds apart.
_SNAPSHOT_RESTART_ATTEMPTS = 3
_SNAPSHOT_RESTART_DELAY = 0.05


def snapshot_restart(refusal: BaseException) -> bool:
    """Whether a :class:`LockRefused` came from MariaDB's error 1020: a row changed after the transaction's snapshot, so only a restart can succeed."""
    orig = getattr(refusal.__cause__, "orig", None)
    return getattr(orig, "args", ())[:1] == (1020,)


def retry_on_snapshot_restart(save: Callable[..., T]) -> Callable[..., T]:
    """Run a writer again from its start when its transaction was refused with MariaDB's 1020; every other refusal goes out at once.

    ``innodb_snapshot_isolation`` (on by default since MariaDB 11.6) refuses a statement that touches a row another transaction
    committed after this one's snapshot, however short that transaction was, and answers "try restarting transaction". The
    scheduler clearing the change flags right after a save does exactly that to the next save, so a user saving twice in a row met
    "Could not lock ..." with no lock involved. The boundary has rolled the session back and released the named lock by the time
    the refusal gets here, so the retry is a fresh transaction. Wrap the writer inside :func:`refuses_on_lock_loss`; it must be
    safe to run again.
    """

    @wraps(save)
    def wrapper(self, *args, **kwargs):
        for attempt in range(1, _SNAPSHOT_RESTART_ATTEMPTS + 1):
            try:
                return save(self, *args, **kwargs)
            except LockRefused as refusal:
                if attempt == _SNAPSHOT_RESTART_ATTEMPTS or not snapshot_restart(refusal):
                    raise
                self.logger.warning(f"{save.__name__}: snapshot restart (1020), attempt {attempt}/{_SNAPSHOT_RESTART_ATTEMPTS} runs again")
                sleep(_SNAPSHOT_RESTART_DELAY * attempt)

    return wrapper


def refuses_on_lock_loss(func: Optional[Callable[..., T]] = None, *, result: Callable[[str], Any] = str) -> Any:
    """Return the refusal a :func:`lock_refusal_boundary` raised, as the writer's own answer.

    ``result`` shapes it for a writer that does not answer with a bare string (``lambda message: (message, None)``).
    The default is the refusal text itself, the shape of every writer that answers ``""`` or an error.
    """

    def decorate(method: Callable[..., T]) -> Callable[..., T]:
        @wraps(method)
        def wrapper(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except LockRefused as refusal:
                return result(str(refusal))

        return wrapper

    return decorate(func) if func is not None else decorate


def lock_services(session: Any, service_ids: Any) -> None:
    """Lock ``Services`` rows for the rest of the transaction, in id order.

    The one statement shape every writer of these rows uses (attach, workflow save, service delete,
    ``save_config``): two writers that lock several services never wait on each other, and none takes a
    service after an attachment, group usage or flag row. A no-op for no ids.
    """
    if service_ids:
        session.execute(select(Services.id).where(Services.id.in_(list(service_ids))).order_by(Services.id).with_for_update())


def delete_service_rows(session: Any, service_ids: List[str], *, locked: bool = False) -> None:
    """Delete services and every dependent row, including on SQLite without FK cascades.

    The service rows are locked first (``locked=True`` when the caller already holds them): attach locks a
    service and then its attachment rows, so deleting the attachments first and the service last inverts them.
    """
    if not service_ids:
        return
    if not locked:
        lock_services(session, service_ids)
    for model in (ResourceAttachments, Services_settings, Custom_configs, Jobs_cache):
        session.execute(delete(model).where(model.service_id.in_(service_ids)), execution_options={"synchronize_session": False})
    session.execute(delete(Services).where(Services.id.in_(service_ids)), execution_options={"synchronize_session": False})
    # bw_blob_chunks has no foreign key: the deleted services' chunked job caches are swept here, once, for every caller.
    blob_sweep(session)


def bulk_add_in_fk_order(session: Any, items: List[Any]) -> None:
    """Add ORM objects to the session bucketed by type, in foreign-key dependency
    order (plugins/settings first with a flush so children resolve their FKs).

    Shared by ``init_tables`` and ``update_external_plugins`` — the two used to
    carry line-for-line copies of this bucketing logic.
    """
    if not items:
        return

    buckets = {
        "plugins": [],
        "settings": [],
        "selects": [],
        "multiselects": [],
        "templates": [],
        "template_steps": [],
        "template_settings": [],
        "template_configs": [],
        "resource_groups": [],
        "resource_group_entries": [],
        "jobs": [],
        "plugin_pages": [],
        "cli_commands": [],
        "other": [],
    }

    for item in items:
        if isinstance(item, Plugins):
            buckets["plugins"].append(item)
        elif isinstance(item, Settings):
            buckets["settings"].append(item)
        elif isinstance(item, Selects):
            buckets["selects"].append(item)
        elif isinstance(item, Multiselects):
            buckets["multiselects"].append(item)
        elif isinstance(item, Templates):
            buckets["templates"].append(item)
        elif isinstance(item, Template_steps):
            buckets["template_steps"].append(item)
        elif isinstance(item, Template_settings):
            buckets["template_settings"].append(item)
        elif isinstance(item, Template_custom_configs):
            buckets["template_configs"].append(item)
        elif isinstance(item, ResourceGroups):
            buckets["resource_groups"].append(item)
        elif isinstance(item, ResourceGroup_entries):
            buckets["resource_group_entries"].append(item)
        elif isinstance(item, Jobs):
            buckets["jobs"].append(item)
        elif isinstance(item, Plugin_pages):
            buckets["plugin_pages"].append(item)
        elif isinstance(item, Bw_cli_commands):
            buckets["cli_commands"].append(item)
        else:
            buckets["other"].append(item)

    if buckets["plugins"]:
        session.add_all(buckets["plugins"])
    if buckets["settings"]:
        session.add_all(buckets["settings"])
    if buckets["plugins"] or buckets["settings"]:
        session.flush()

    if buckets["selects"]:
        session.add_all(buckets["selects"])
    if buckets["multiselects"]:
        session.add_all(buckets["multiselects"])

    if buckets["templates"]:
        session.add_all(buckets["templates"])
    if buckets["template_steps"]:
        session.add_all(buckets["template_steps"])
    if buckets["template_settings"]:
        session.add_all(buckets["template_settings"])
    if buckets["template_configs"]:
        session.add_all(buckets["template_configs"])

    if buckets["resource_groups"]:
        session.add_all(buckets["resource_groups"])
    if buckets["resource_group_entries"]:
        session.add_all(buckets["resource_group_entries"])

    if buckets["jobs"]:
        session.add_all(buckets["jobs"])
    # One page per flush: MariaDB's INSERT ... RETURNING otherwise batches every page into one statement,
    # which defeats the packet limit that bw_blob_chunks exists to respect.
    for page in buckets["plugin_pages"]:
        session.add(page)
        session.flush()
    if buckets["cli_commands"]:
        session.add_all(buckets["cli_commands"])
    if buckets["other"]:
        session.add_all(buckets["other"])


def retry_on_transient_db_errors(func: Callable[..., T]) -> Callable[..., T]:
    @wraps(func)
    def wrapper(self: "DatabaseMixinBase", *args, **kwargs) -> T:
        attempts = max(1, getattr(self, "_request_retry_attempts", 1))
        delay = max(0.0, getattr(self, "_request_retry_delay", 0.0))

        for attempt in range(1, attempts + 1):
            try:
                return func(self, *args, **kwargs)
            except (ConnectionRefusedError, OperationalError, DatabaseError) as e:
                if attempt >= attempts or not self._is_transient_connection_error(e):
                    raise

                self.logger.warning(f"Transient database error in {func.__name__} (attempt {attempt}/{attempts}), retrying in {delay:.2f}s ...")
                if delay:
                    sleep(delay)

        raise RuntimeError("retry_on_transient_db_errors: unreachable code")

    return wrapper


class DatabaseMixinBase:
    """Annotation-only base class giving the domain mixins IDE/type-checker
    visibility on the attributes and helpers the Database core class provides.

    The declarations below have no runtime effect (bare annotations create no
    class attributes; the TYPE_CHECKING block does not exist at runtime), so
    the real implementations on Database always win in the MRO.
    """

    # attributes set by Database.__init__
    logger: Logger
    readonly: bool
    last_connection_retry: Any
    sql_engine: Any
    database_uri: str
    database_uri_readonly: str
    _session_factory: Any
    _engine_kwargs: Dict[str, Any]
    _request_retry_attempts: int
    _request_retry_delay: float
    _ignore_regex_check: bool
    _db_keyring: Optional[Dict[str, str]]

    # class constants defined on Database
    DB_STRING_RX: Any
    READONLY_ERROR: Tuple[str, ...]
    TRANSIENT_CONNECTION_ERROR_HINTS: Tuple[str, ...]
    RESTRICTED_TEMPLATE_SETTINGS: Tuple[str, ...]
    MULTISITE_CUSTOM_CONFIG_TYPES: Tuple[str, ...]
    GLOBAL_CRS_SERVICE_SCOPED_MODSEC_CRS_ERROR: str
    SUFFIX_RX: Any

    if TYPE_CHECKING:

        def _db_session(self) -> Any:
            """Implemented on Database (Database.py)."""
            ...

        def _empty_if_none(self, value: Any) -> Any:
            """Implemented on Database (Database.py)."""
            ...

        def _split_setting_key(self, key: str) -> Tuple[str, Optional[int]]:
            """Implemented on Database (Database.py)."""
            ...

        def _normalize_template_config_reference(self, reference: str) -> Optional[str]:
            """Implemented on Database (Database.py)."""
            ...

        @staticmethod
        def _methods_are_compatible(new_method: Optional[str], current_method: Optional[str], *, allow_scheduler_override: bool = False) -> bool:
            """Implemented on Database (Database.py)."""
            ...

        def _is_transient_connection_error(self, error: BaseException) -> bool:
            """Implemented on Database (Database.py)."""
            ...

        def retry_connection(self, *, readonly: bool = False, fallback: bool = False, log: bool = True, **kwargs) -> None:
            """Implemented on Database (Database.py)."""
            ...

        def is_valid_setting(self, setting: str, **kwargs: Any) -> Tuple[bool, str]:
            """Implemented in a sibling mixin."""
            ...

        def _keyring_values(self) -> Mapping[str, str]:
            """Implemented in a sibling mixin (metadata.py)."""
            ...

        def get_config(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
            """Implemented in a sibling mixin."""
            ...

        def get_non_default_settings(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
            """Implemented in a sibling mixin."""
            ...

        def get_template_details(self, template_id: str) -> Dict[str, Any]:
            """Implemented in a sibling mixin."""
            ...

        @staticmethod
        def _get_resource_group_index(session: Any, *, by: str = "name") -> Dict[str, Dict[str, List[str]]]:
            """Implemented in a sibling mixin (resource_groups.py)."""
            ...
