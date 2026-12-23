#!/usr/bin/env python3

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager, suppress
from copy import deepcopy
from datetime import datetime, timedelta
from functools import wraps
from hashlib import sha256
from json import JSONDecodeError, loads
from logging import Logger
from math import ceil
from os import _exit, getenv, sep
from os.path import join as os_join
from pathlib import Path
from re import DOTALL, IGNORECASE, Match, compile as re_compile, escape, error as RegexError, search
from sys import argv, path as sys_path
from threading import RLock, local
from traceback import format_exc
from typing import Any, Callable, Dict, List, Literal, Mapping, NoReturn, Optional, Sequence, Set, Tuple, TypeVar, Union
from time import sleep
from unicodedata import combining, normalize
from uuid import uuid4
from warnings import filterwarnings

from model import (
    Base,
    Blob_chunks,
    Instances,
    Plugins,
    Settings,
    Global_values,
    Services,
    Services_settings,
    Jobs,
    Plugin_pages,
    Jobs_cache,
    Jobs_runs,
    Custom_configs,
    Selects,
    Multiselects,
    Bw_cli_commands,
    Templates,
    Template_steps,
    Template_settings,
    Template_custom_configs,
    Metadata,
    Users,
    UserSessions,
)

for deps_path in [os_join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from common_utils import bytes_hash, create_plugin_tar_gz, has_embedded_newline, is_valid_host, parse_duration  # type: ignore
from reload_outcome import LEGACY_HOST, OMITTED_HOST, PSEUDO_HOSTS, normalize_host, parse_failover_message, render_failover_message  # type: ignore

from pymysql import install_as_MySQLdb
from sqlalchemy import (
    and_,
    bindparam,
    case,
    create_engine,
    event,
    false,
    MetaData as sql_metadata,
    func,
    join,
    select as db_select,
    text,
    tuple_,
    update as db_update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import (
    ArgumentError,
    DatabaseError,
    IntegrityError,
    OperationalError,
    ProgrammingError,
    SAWarning,
    SQLAlchemyError,
)
from sqlalchemy.orm import joinedload, scoped_session, sessionmaker, aliased
from sqlalchemy.pool import QueuePool
from sqlite3 import Connection as SQLiteConnection

install_as_MySQLdb()

LOCK = RLock()


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, _):
    if isinstance(dbapi_connection, SQLiteConnection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


filterwarnings("ignore", category=SAWarning, message="DELETE statement on table .* expected to delete")

T = TypeVar("T")


class _SlotLockConflict(Exception):
    """The locking read of a slot lost a lock wait, a deadlock or a MariaDB snapshot conflict: ``save_config`` recomputes once."""


class DatabaseInitError(Exception):
    """Raised instead of exiting the process by Database(exit_on_error=False)"""


# DATABASE_POOL_* env-var defaults. Exported so callers (e.g. JobScheduler.py) reuse the
# same fallback values and stay aligned if these change.
DEFAULT_POOL_SIZE = 40
DEFAULT_POOL_MAX_OVERFLOW = 20
DEFAULT_POOL_TIMEOUT = 5
DEFAULT_POOL_RECYCLE = 1800
DEFAULT_POOL_PRE_PING = True

# Driver-level timeouts, in seconds. Without them a connection whose peer vanishes without a reset blocks the caller forever.
DEFAULT_CONNECT_TIMEOUT = 10
DEFAULT_READ_TIMEOUT = 300

# A blob larger than one statement can carry on MySQL/MariaDB (max_allowed_packet, which a non-SUPER user
# cannot raise) is stored in bw_blob_chunks and its owner column holds this marker followed by the sha256.
BLOB_CHUNK_MARKER = b"\x00bw-blob-chunks\x00"
BLOB_CHUNK_MAX = 4 * 1024 * 1024

_CREATED = local()


class close_created_databases:
    """Close every Database this thread builds inside the block when the block ends, however it ends.

    The scheduler runs jobs in-process and drops their modules afterwards. Whatever a job built then lives in
    a reference cycle and is only finalised by the cyclic GC, which has already cleared the weakrefs a TLS
    socket depends on, so the COM_QUIT written by ``__del__`` fails and MariaDB logs "Aborted connection".
    A Database that was passed in, rather than built here, is never touched.

    A class, not a ``@contextmanager``: that wrapper writes ``exc.__traceback__`` on the way out, which an
    exception that rejects attribute writes (a frozen dataclass) turns into a different exception. ``__exit__``
    here never reads, writes or replaces the exception leaving the block.
    """

    def __enter__(self) -> "close_created_databases":
        if not hasattr(_CREATED, "stack"):
            _CREATED.stack = []  # one list per active scope on this thread, outermost first
        self._created: List["Database"] = []
        _CREATED.stack.append(self._created)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        # Drop this scope's own list (by identity), whatever order scopes end in.
        _CREATED.stack[:] = [scope for scope in _CREATED.stack if scope is not self._created]
        _close_all(self._created)
        return False


def _close_all(databases: List["Database"]) -> None:
    """Close and forget every Database in the list, ignoring errors."""
    while databases:
        with suppress(Exception):
            databases.pop().close()


def _exit_closing_created() -> NoReturn:
    """``_exit`` skips the ``finally`` of every close_created_databases() scope, so close what this thread built in all of them, innermost first."""
    for scope in reversed(getattr(_CREATED, "stack", [])):
        _close_all(scope)
    _exit(1)


def _collation_key(value: str) -> str:
    """Over-approximate what a database collation can treat as equal, for ``bw_settings.id`` and ``bw_settings.name``.

    MariaDB and MySQL defaults ignore case and accents and, with PAD SPACE, trailing spaces. Strings with the same key
    count as the same setting, so none of them is kept next to the other."""
    return "".join(c for c in normalize("NFKD", value) if not combining(c)).casefold().rstrip()


# Methods that mean "a human edited this through a first-class interface". They overwrite
# one another freely. "wizard" belongs here: the setup wizard creates its service with that
# method and then writes the service's settings as "ui", so the two must be interchangeable
# or every later edit of that service is silently dropped. What makes the wizard service
# special is that it cannot be deleted, which is enforced separately and deliberately not
# by this set.
EDITABLE_METHODS = frozenset({"ui", "api", "wizard"})

# Returned (never raised) by save_config when the stored configuration is no longer the one the caller read: callers match "modified by another change".
STALE_CONFIG_MESSAGE = "The configuration was modified by another change while this one was being prepared, nothing was saved. Reload it and try again"


def _lock_refusal(error: BaseException) -> str:
    """The retryable refusal a save returns when another writer holds a lock it needs (callers match "modified by another change")."""
    return f"The configuration was being modified by another change, nothing was saved ({error.__class__.__name__}). Try again"


def _refuse_lock_conflicts(save: Callable[..., T]) -> Callable[..., T]:
    """Turn a deadlock or lock wait timeout raised anywhere inside a guarded ``save_config`` into the retryable refusal.

    Guarded: a save with a ``config_token`` or ``partial=True``, both of which take the config write lock. Nothing is
    written when the engine aborts the transaction, so the caller can simply retry. Every other error, and every error of
    an unguarded save (scheduler, autoconf, bwcli), propagates untouched.
    """

    @wraps(save)
    def wrapper(self: "Database", *args, **kwargs):
        try:
            return save(self, *args, **kwargs)
        except DatabaseError as e:
            if (kwargs.get("config_token") is None and not kwargs.get("partial")) or not self._is_lock_conflict(e):
                raise
            return _lock_refusal(e)

    return wrapper


def retry_on_transient_db_errors(func: Callable[..., T]) -> Callable[..., T]:
    @wraps(func)
    def wrapper(self: "Database", *args, **kwargs) -> T:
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


# Greedy to the last "@" of the authority so an unencoded "@" inside the password is
# covered too, but stopping at "/", "?" and "#" so an "@" in the path or query does not
# drag the host into the mask. The username class is SQLAlchemy's own, "@" and whitespace
# included: this pass also runs on RAW text, where the username is not percent-encoded, and a
# username the class rejects makes the whole match fail and leaves the password in the log.
DB_URI_PASSWORD_RX = re_compile(r"(://[^:/]*:)[^\s/?#]*@")

# The same span SQLAlchemy's own parser uses: a username that stops at the first ":" and a password
# that stops at the first "@". Both classes are its classes character for character, so every DSN it
# parses is one this matches. Narrowing either of them, by whitespace or by anything else, is a DSN
# that parses, fails the round trip, then matches nothing and reaches the log in cleartext. Only
# used once make_url has confirmed there is a password, so the wide classes cannot drag a host into
# the mask the way they would on arbitrary text.
DB_URI_AUTHORITY_PASSWORD_RX = re_compile(r"(://[^:/]*:)[^@]*@")

# Several drivers take the credential in the query string instead of the authority
# (`?password=`, `?sslpassword=`, `?token=`), where render_as_string(hide_password=True) leaves
# it untouched. Matched on the parameter NAME so a driver-specific spelling is covered too, and
# the value is cut at the next separator so the rest of the DSN survives the mask.
DB_URI_QUERY_SECRET_RX = re_compile(r"([?&][^=&\s]*(?:password|passwd|pwd|secret|token|api[-_]?key)[^=&\s]*=)[^&#\s]*", IGNORECASE)


def mask_db_uri(db_string: str) -> str:
    """Return a database URI, or any text that may embed one, safe to log.

    Callers reach this on malformed input, which make_url() either rejects outright
    or, worse, parses wrongly, so the regexes have to be able to stand on their own. Driver
    exceptions are passed through here for the same reason: they quote the DSN they failed on.
    """
    if not db_string:
        return db_string
    masked = db_string
    with suppress(BaseException):
        url = make_url(db_string)
        # make_url anchors at the start and its query group stops at the first newline, so a driver
        # message that merely BEGINS with a URI parses, and rendering it back would drop the failure
        # reason the operator needs (these call sites exit right after logging). Only let it rewrite
        # a string it reproduces exactly; anything else keeps its own text and is masked by regex.
        if url.render_as_string(hide_password=False) == db_string:
            masked = url.render_as_string(hide_password=True)
        elif url.password:
            # A password carrying "/", "?" or "#" does not survive the round trip (render_as_string
            # percent-encodes it) and is outside DB_URI_PASSWORD_RX's class as well, so without
            # this neither masker fires and the credential reaches the log verbatim.
            # `openssl rand -base64` produces "/" routinely. Matched by span rather than by the
            # value of url.password, which is percent-DECODED and so does not occur in the text
            # being masked whenever the operator escaped a delimiter.
            masked = DB_URI_AUTHORITY_PASSWORD_RX.sub(r"\1***@", masked, count=1)
    # Second pass on purpose: given an unencoded "@" in the password, make_url takes only
    # the part before it for the password and hides that, leaving the rest to reach the log.
    masked = DB_URI_PASSWORD_RX.sub(r"\1***@", masked)
    return DB_URI_QUERY_SECRET_RX.sub(r"\1***", masked)


class _InheritedValue(str):
    """A global value shown under a service: not a value of that service, should a caller save the view back."""

    def __reduce__(self):  # copies and pickles as a plain string
        return str, (str(self),)


class Database:
    DB_STRING_RX = re_compile(r"^(?P<database>(mariadb|mysql)(\+pymysql)?|sqlite(\+pysqlite)?|postgresql(\+psycopg)?|oracle(\+oracledb)?):/+(?P<path>/[^\s]+)")
    READONLY_ERROR = ("readonly", "read-only", "command denied", "Access denied")
    TRANSIENT_CONNECTION_ERROR_HINTS = (
        "connection refused",
        "can't connect",
        "lost connection",
        "server has gone away",
        "connection reset",
        "connection aborted",
        "timed out",
        "timeout",
        "connection is closed",
    )
    RESTRICTED_TEMPLATE_SETTINGS = ("USE_TEMPLATE", "IS_DRAFT")
    MULTISITE_CUSTOM_CONFIG_TYPES = ("server_http", "modsec_crs", "modsec", "server_stream", "crs_plugins_before", "crs_plugins_after")
    GLOBAL_CRS_SERVICE_SCOPED_MODSEC_CRS_ERROR = (
        "Service-scoped modsec-crs configs are not supported when USE_MODSECURITY_GLOBAL_CRS is enabled. "
        "Create a global modsec-crs config and scope it with a Host rule instead."
    )
    SUFFIX_RX = re_compile(r"(?P<setting>.+)_(?P<suffix>\d+)$")
    # The multiple groups whose slots render one NGINX location each, side by side in the same server.
    LOCATION_GROUPS = ("REVERSE_PROXY", "GRPC")
    LOCATION_SETTINGS = ("USE_REVERSE_PROXY", "REVERSE_PROXY_HOST", "REVERSE_PROXY_URL", "USE_GRPC", "GRPC_HOST", "GRPC_URL")
    LOCATION_HOST_RX = re_compile(r"^(?P<prefix>(?:.+_)?)(?P<group>REVERSE_PROXY|GRPC)_HOST(?P<suffix>_\d+)?$")

    def __init__(
        self,
        logger: Logger,
        sqlalchemy_string: Optional[str] = None,
        *,
        external: bool = False,
        pool: Optional[bool] = None,
        log: bool = True,
        exit_on_error: bool = True,
        **kwargs,
    ) -> None:
        """Initialize the database. A failure exits the process, or raises DatabaseInitError without retrying a connection error when exit_on_error is False."""
        self.logger = logger
        # close() tolerates a half-built instance, so register before anything below can exit.
        if getattr(_CREATED, "stack", None):
            _CREATED.stack[-1].append(self)
        self.readonly = False
        self.last_connection_retry = None
        self.__ignore_regex_check = getenv("IGNORE_REGEX_CHECK", "no").lower() == "yes"
        self._request_retry_attempts = 2
        self._request_retry_delay = 0.25

        request_retry_attempts = getenv("DATABASE_REQUEST_RETRY_ATTEMPTS", "2")
        if request_retry_attempts.isdigit() and int(request_retry_attempts) > 0:
            self._request_retry_attempts = int(request_retry_attempts)
        else:
            self.logger.warning(f"Invalid DATABASE_REQUEST_RETRY_ATTEMPTS value: {request_retry_attempts}, using default value (2)")

        request_retry_delay = getenv("DATABASE_REQUEST_RETRY_DELAY", "0.25")
        try:
            self._request_retry_delay = max(0.0, parse_duration(request_retry_delay, "s"))
        except ValueError:
            self.logger.warning(f"Invalid DATABASE_REQUEST_RETRY_DELAY value: {request_retry_delay}, using default value (0.25)")

        if pool:
            self.logger.warning("The pool parameter is deprecated, it will be removed in the next version")

        self._session_factory = None
        self.sql_engine = None

        if not sqlalchemy_string:
            sqlalchemy_string = getenv("DATABASE_URI", "sqlite:////var/lib/bunkerweb/db.sqlite3")

        sqlalchemy_string_readonly = getenv("DATABASE_URI_READONLY", "")

        if not sqlalchemy_string:
            sqlalchemy_string = sqlalchemy_string_readonly or "sqlite:////var/lib/bunkerweb/db.sqlite3"

            if sqlalchemy_string == sqlalchemy_string_readonly:
                self.readonly = True
                if log:
                    self.logger.warning("The database connection is set to read-only, the changes will not be saved")

        def fail(message: str) -> NoReturn:
            self.logger.error(message)
            if not exit_on_error:
                raise DatabaseInitError(message)
            _exit_closing_created()

        def validate_and_update_db_string(db_string: str) -> Tuple[str, Optional[Match]]:
            """Validate and update database connection string."""
            if not db_string:
                return db_string, None

            match = self.DB_STRING_RX.search(db_string)
            if not match:
                fail(f"Invalid database string provided: {mask_db_uri(db_string)}, exiting...")

            db_type = match.group("database")
            db_path = match.group("path")

            # Handle SQLite database
            if db_type.startswith("sqlite"):
                path = Path(db_path)
                if external:
                    while not path.is_file():
                        if log:
                            self.logger.warning(f"Waiting for the database file to be created: {path}")
                        sleep(1)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                return db_string, match

            # Inject the recommended driver via SQLAlchemy's URL parser so only the drivername component is rewritten.
            recommended_driver = {
                "postgresql": "psycopg",
                "mysql": "pymysql",
                "mariadb": "pymysql",
                "oracle": "oracledb",
            }.get(db_type)
            if recommended_driver is not None:
                try:
                    url = make_url(db_string)
                except ArgumentError:
                    fail(f"Invalid database string provided: {mask_db_uri(db_string)}, exiting...")
                if "+" not in url.drivername:
                    url = url.set(drivername=f"{url.drivername}+{recommended_driver}")
                    return url.render_as_string(hide_password=False), match

            return db_string, match

        # Validate and update both connection strings
        sqlalchemy_string, main_match = validate_and_update_db_string(sqlalchemy_string)
        sqlalchemy_string_readonly, readonly_match = validate_and_update_db_string(sqlalchemy_string_readonly)

        self.database_uri = "" if sqlalchemy_string == sqlalchemy_string_readonly else sqlalchemy_string
        self.database_uri_readonly = sqlalchemy_string_readonly
        match = main_match
        if self.database_uri_readonly and not self.database_uri and readonly_match:
            match = readonly_match

        if main_match and main_match.group("database") == "oracle":
            fail("Oracle database is not supported yet")

        if readonly_match and readonly_match.group("database") == "oracle":
            fail("Oracle database is not supported yet")

        # Pool size
        pool_size = getenv("DATABASE_POOL_SIZE", str(DEFAULT_POOL_SIZE))
        if pool_size.isdigit() and int(pool_size) >= 0:
            pool_size = int(pool_size)
        else:
            self.logger.warning(f"Invalid DATABASE_POOL_SIZE value: {pool_size}, using default value ({DEFAULT_POOL_SIZE})")
            pool_size = DEFAULT_POOL_SIZE

        # Max overflow
        max_overflow = getenv("DATABASE_POOL_MAX_OVERFLOW", str(DEFAULT_POOL_MAX_OVERFLOW))
        try:
            max_overflow = int(max_overflow)
        except ValueError:
            self.logger.warning(f"Invalid DATABASE_POOL_MAX_OVERFLOW value: {max_overflow}, using default value ({DEFAULT_POOL_MAX_OVERFLOW})")
            max_overflow = DEFAULT_POOL_MAX_OVERFLOW

        # Pool timeout
        pool_timeout = getenv("DATABASE_POOL_TIMEOUT", str(DEFAULT_POOL_TIMEOUT))
        try:
            pool_timeout = parse_duration(pool_timeout, "s")
            if pool_timeout < 0:
                raise ValueError("negative")
        except ValueError:
            self.logger.warning(f"Invalid DATABASE_POOL_TIMEOUT value: {pool_timeout}, using default value ({DEFAULT_POOL_TIMEOUT})")
            pool_timeout = DEFAULT_POOL_TIMEOUT

        # Pool recycle
        pool_recycle = getenv("DATABASE_POOL_RECYCLE", str(DEFAULT_POOL_RECYCLE))
        if pool_recycle.strip() == "-1":
            pool_recycle = -1
        else:
            try:
                pool_recycle = parse_duration(pool_recycle, "s")
            except ValueError:
                self.logger.warning(f"Invalid DATABASE_POOL_RECYCLE value: {pool_recycle}, using default value ({DEFAULT_POOL_RECYCLE})")
                pool_recycle = DEFAULT_POOL_RECYCLE

        # Pool pre-ping
        pool_pre_ping = getenv("DATABASE_POOL_PRE_PING", "yes" if DEFAULT_POOL_PRE_PING else "no").lower() in ("yes", "true", "1")

        # Driver timeouts: the drivers reject a zero connect timeout, so only the read timeout can be 0 (disabled)
        driver_timeouts = {}
        for env_name, default, minimum in (
            ("DATABASE_CONNECT_TIMEOUT", DEFAULT_CONNECT_TIMEOUT, 1),
            ("DATABASE_READ_TIMEOUT", DEFAULT_READ_TIMEOUT, 0),
        ):
            value = getenv(env_name, str(default))
            try:
                driver_timeouts[env_name] = ceil(parse_duration(value, "s"))
                if driver_timeouts[env_name] < minimum:
                    raise ValueError("too low")
            except ValueError:
                self.logger.warning(f"Invalid {env_name} value: {value}, using default value ({default})")
                driver_timeouts[env_name] = default
        self._connect_timeout = driver_timeouts["DATABASE_CONNECT_TIMEOUT"]
        self._read_timeout = driver_timeouts["DATABASE_READ_TIMEOUT"]

        self.logger.debug(
            f"Database pool configuration: pool_size={pool_size}, max_overflow={max_overflow}, pool_timeout={pool_timeout}, pool_recycle={pool_recycle}, pool_pre_ping={pool_pre_ping}"
        )

        self._engine_kwargs = {
            "future": True,
            "poolclass": QueuePool,
            "pool_pre_ping": pool_pre_ping,
            "pool_recycle": pool_recycle,
            "pool_size": pool_size,
            "max_overflow": max_overflow,
            "pool_timeout": pool_timeout,
        } | kwargs

        if "pool_reset_on_return" not in kwargs:
            default_pool_reset = "rollback"
            configured_pool_reset = getenv("DATABASE_POOL_RESET_ON_RETURN", "").strip().lower() or default_pool_reset
            if configured_pool_reset in ("none", "null", "off", "false", "no"):
                self._engine_kwargs["pool_reset_on_return"] = None
            elif configured_pool_reset in ("rollback", "commit"):
                self._engine_kwargs["pool_reset_on_return"] = configured_pool_reset
            else:
                self.logger.warning(f"Invalid DATABASE_POOL_RESET_ON_RETURN value: {configured_pool_reset}, using default value ({default_pool_reset})")
                self._engine_kwargs["pool_reset_on_return"] = default_pool_reset

        try:
            self.sql_engine = self._create_engine(sqlalchemy_string)
        except ArgumentError:
            fail(f"Invalid database URI: {mask_db_uri(sqlalchemy_string)}")
        except SQLAlchemyError as e:
            fail(f"Error when trying to create the engine: {mask_db_uri(str(e))}")

        try:
            assert self.sql_engine is not None
        except AssertionError:
            fail("The database engine is not initialized")

        DATABASE_RETRY_TIMEOUT = getenv("DATABASE_RETRY_TIMEOUT", "60")
        try:
            DATABASE_RETRY_TIMEOUT = parse_duration(DATABASE_RETRY_TIMEOUT, "s")
        except ValueError:
            self.logger.warning(f"Invalid DATABASE_RETRY_TIMEOUT value: {DATABASE_RETRY_TIMEOUT}, using default value (60)")
            DATABASE_RETRY_TIMEOUT = 60

        current_time = datetime.now().astimezone()
        not_connected = True
        fallback = False
        # The retry line named neither the target nor the reason, so nothing actionable was
        # logged until DATABASE_RETRY_TIMEOUT expired, 60 seconds later by default.
        connection_target = mask_db_uri(sqlalchemy_string)
        reason_logged = False

        while not_connected:
            try:
                if self.readonly:
                    with self.sql_engine.connect() as conn:
                        conn.execute(text("SELECT 1"))
                else:
                    with self.sql_engine.connect() as conn:
                        table_name = uuid4().hex
                        conn.execute(text(f"CREATE TABLE IF NOT EXISTS test_{table_name} (id INT PRIMARY KEY)"))
                        conn.execute(text(f"DROP TABLE IF EXISTS test_{table_name}"))

                not_connected = False
            except (OperationalError, DatabaseError) as e:
                # Without exit_on_error only a first read-only error is worth waiting for: the engine is switched to read-only below
                give_up = not exit_on_error and (self.readonly or not any(error in str(e) for error in (*self.READONLY_ERROR, "Unknown table")))
                waited = f" after {DATABASE_RETRY_TIMEOUT} seconds" if exit_on_error else ""
                if give_up or (datetime.now().astimezone() - current_time).total_seconds() > DATABASE_RETRY_TIMEOUT:
                    if not fallback and self.database_uri_readonly:
                        self.logger.error(f"Can't connect to database {connection_target}{waited}. Falling back to read-only database connection")
                        self.sql_engine.dispose(close=True)
                        self.sql_engine = self._create_engine(self.database_uri_readonly)
                        self.readonly = True
                        fallback = True
                        connection_target = mask_db_uri(self.database_uri_readonly)
                        reason_logged = False
                        continue
                    fail(f"Can't connect to database {connection_target}{waited}: {mask_db_uri(str(e))}")

                if any(error in str(e) for error in self.READONLY_ERROR):
                    if log:
                        self.logger.warning("The database is read-only. Retrying in read-only mode in 5 seconds ...")
                    self.sql_engine.dispose(close=True)
                    self.sql_engine = self._create_engine(sqlalchemy_string)
                    self.readonly = True
                if "Unknown table" in str(e):
                    not_connected = False
                    continue
                elif log:
                    # Reason once, then the terse line: repeating the exception every 5 seconds is
                    # noise, but withholding it for the whole window leaves nothing to act on.
                    detail = "" if reason_logged else f" : {mask_db_uri(str(e))}"
                    reason_logged = True
                    self.logger.warning(f"Can't connect to database {connection_target}, retrying in 5 seconds ...{detail}")
                sleep(5)
            except BaseException as e:
                message = f"Error when trying to connect to the database: {mask_db_uri(str(e))}"
                self.logger.error(message)
                if not exit_on_error and isinstance(e, Exception):
                    raise DatabaseInitError(message) from e
                exit(1)

        if log:
            self.logger.info(f"✅ Database connection established{'' if not self.readonly else ' in read-only mode'}")

        self._session_factory = scoped_session(sessionmaker(bind=self.sql_engine, autoflush=True, expire_on_commit=False))

        if match.group("database").startswith("sqlite"):
            db_path = Path(match.group("path"))
            try:
                current_mode = db_path.stat().st_mode & 0o777
                if current_mode != 0o660:
                    db_path.chmod(0o660)
            except (OSError, IOError) as e:
                self.logger.warning(f"Could not set file permissions on {db_path}: {e}")

    def close(self) -> None:
        """Explicitly close all sessions and dispose the engine pool.
        Only call during controlled shutdown when no other threads are using this instance."""
        if getattr(self, "_session_factory", None):
            self._session_factory.remove()

        if getattr(self, "sql_engine", None):
            self.sql_engine.dispose(close=True)

    def __del__(self) -> None:
        """Best-effort close on GC so reloaded jobs still send COM_QUIT."""
        with suppress(Exception):
            self.close()

    def _empty_if_none(self, value: Any) -> Any:
        """Return an empty string if the value is None or convert None values in collections"""
        if value is None:
            return ""
        elif isinstance(value, dict):
            return {k: self._empty_if_none(v) for k, v in value.items()}
        elif isinstance(value, list):
            return [self._empty_if_none(item) for item in value]
        elif isinstance(value, tuple):
            return tuple(self._empty_if_none(item) for item in value)
        return value

    def _split_setting_key(self, key: str) -> Tuple[str, Optional[int]]:
        """Split a setting key into its base id and optional numeric suffix."""
        match = self.SUFFIX_RX.search(key)
        if match:
            return match.group("setting"), int(match.group("suffix"))
        return key, None

    def _normalize_template_config_reference(self, reference: str) -> Optional[str]:
        """Normalize a config reference to the canonical type/name.conf representation."""
        if not reference:
            return None
        ref = reference.strip()
        if not ref:
            return None
        if "/" not in ref:
            return None
        cfg_type_raw, cfg_name_raw = ref.split("/", 1)
        cfg_type = cfg_type_raw.strip().replace("-", "_").lower()
        if cfg_type not in self.MULTISITE_CUSTOM_CONFIG_TYPES:
            return None
        cfg_name = cfg_name_raw.strip().removesuffix(".conf")
        if not cfg_name:
            return None
        return f"{cfg_type}/{cfg_name}.conf"

    @staticmethod
    def _methods_are_compatible(new_method: Optional[str], current_method: Optional[str], *, allow_scheduler_override: bool = False) -> bool:
        """
        Compatibility rules for overwriting a setting's existing method:
        - autoconf wins over everything (and only autoconf overwrites autoconf).
        - ui, api and wizard are interchangeable (see EDITABLE_METHODS).
        - scheduler (env-var origin) overwrites those only when the caller asserts the
          setting was explicitly declared in the environment (allow_scheduler_override),
          so config-as-code stays authoritative without default-filled scheduler passes
          wiping UI/API customizations; the reverse stays blocked to protect in-session
          UI edits.
        """
        if new_method is None:
            return True
        if current_method is None:
            return True
        if new_method == "autoconf":
            return True
        if current_method == "autoconf":
            return new_method == "autoconf"
        if {new_method, current_method} <= EDITABLE_METHODS:
            return True
        if new_method == "scheduler" and current_method in EDITABLE_METHODS:
            return allow_scheduler_override
        return new_method == current_method

    def _is_transient_connection_error(self, error: BaseException) -> bool:
        """Return True if the exception looks like a temporary DB connectivity issue."""
        if isinstance(error, ConnectionRefusedError):
            return True

        if isinstance(error, OperationalError) and getattr(error, "connection_invalidated", False):
            return True

        if not isinstance(error, (OperationalError, DatabaseError)):
            return False

        error_text = str(getattr(error, "orig", error)).lower()
        if not error_text:
            error_text = str(error).lower()

        return any(hint in error_text for hint in self.TRANSIENT_CONNECTION_ERROR_HINTS)

    def _blob_chunk_size(self, session: scoped_session) -> Optional[int]:
        """Largest blob one statement can carry, or None when the backend has no practical limit."""
        if self.sql_engine.dialect.name not in ("mysql", "mariadb"):
            return None
        packet = int(session.execute(text("SELECT @@max_allowed_packet")).scalar())
        # PyMySQL >= 1.2.1 sends bytes as a hex literal, so a blob costs twice its size on the wire.
        return max(16 * 1024, min(BLOB_CHUNK_MAX, (packet - 64 * 1024) // 3))

    def _blob_store(self, session: scoped_session, owner: str, data: Optional[bytes]) -> Optional[bytes]:
        """Return what to write in the owner's data column: the data itself when it fits one statement,
        otherwise a marker, the data going to bw_blob_chunks one row per statement. Drops the owner's
        other chunk sets in the same transaction, so a reader sees the old blob or the new one."""
        size = self._blob_chunk_size(session)
        value = data
        checksum = ""
        if data is not None and size and len(data) > size:
            checksum = sha256(data).hexdigest()
            value = BLOB_CHUNK_MARKER + checksum.encode()
            if not session.query(Blob_chunks.idx).filter_by(owner=owner, checksum=checksum).first():
                for idx, start in enumerate(range(0, len(data), size)):
                    end = start + size
                    session.add(Blob_chunks(owner=owner, checksum=checksum, idx=idx, data=data[start:end]))
                    session.flush()
        self._blob_drop(session, Blob_chunks.owner == owner, Blob_chunks.checksum != checksum)
        return value

    @staticmethod
    def _blob_drop(session: scoped_session, *conditions: Any) -> None:
        """Delete chunk rows one primary key at a time, after a non-locking look for them. A ranged DELETE
        takes next-key locks and, under MariaDB's snapshot isolation, fails with 1020 as soon as a
        concurrent job has touched a neighbouring chunk row."""
        keys = [
            {"o": row.owner, "c": row.checksum, "i": row.idx}
            for row in session.query(Blob_chunks.owner, Blob_chunks.checksum, Blob_chunks.idx).filter(*conditions)
        ]
        if keys:
            table = Blob_chunks.__table__
            session.execute(
                table.delete().where(and_(table.c.owner == bindparam("o"), table.c.checksum == bindparam("c"), table.c.idx == bindparam("i"))), keys
            )

    @staticmethod
    def _blob_matches(value: Optional[bytes], data: Optional[bytes]) -> bool:
        """Compare a stored column value, marker or not, with plain data."""
        if value and value.startswith(BLOB_CHUNK_MARKER):
            return data is not None and value.removeprefix(BLOB_CHUNK_MARKER) == sha256(data).hexdigest().encode()
        return value == data

    def _blob_load(
        self, session: scoped_session, owner: str, value: Optional[bytes], reread: Optional[Callable[[], Optional[bytes]]] = None
    ) -> Optional[bytes]:
        """Resolve a data column value: plain data is returned as is, a marker is reassembled from its chunks.

        A writer may commit between the read of the marker and the read of the chunks (READ COMMITTED on
        PostgreSQL, autocommit reads on SQLite), leaving the old chunk set gone. `reread` fetches the owner's
        column again so the newer marker is followed instead."""
        for _ in range(3):
            if not value or not value.startswith(BLOB_CHUNK_MARKER):
                return value
            checksum = value.removeprefix(BLOB_CHUNK_MARKER).decode()
            data = b"".join(row.data for row in session.query(Blob_chunks.data).filter_by(owner=owner, checksum=checksum).order_by(Blob_chunks.idx))
            if sha256(data).hexdigest() == checksum:
                return data
            if reread is None:
                break
            value = reread()
        self.logger.error(f"Stored blob {owner} is incomplete, its chunks are missing or corrupted")
        return None

    def _blob_sweep(self, session: scoped_session) -> None:
        """Delete chunk sets whose owner row is gone or no longer points at them (owner rows deleted in bulk or by cascade)."""
        # Read the sets once, before the live markers: a set committed after this read is never a deletion candidate.
        sets = session.query(Blob_chunks.owner, Blob_chunks.checksum).distinct().all()
        if not sets:
            return
        owners = {owner for owner, _ in sets}
        live = set()
        for table, key, column in (
            ("bw_plugins", Plugins.id, Plugins.data),
            ("bw_plugin_pages", Plugin_pages.plugin_id, Plugin_pages.data),
            ("bw_jobs_cache", Jobs_cache.id, Jobs_cache.data),
        ):
            ids = [owner.split(":", 1)[1] for owner in owners if owner.startswith(f"{table}:")]
            if not ids:
                continue
            if key.type.python_type is int:
                ids = [int(i) for i in ids if i.isdigit()]
            for row in session.query(key, column).filter(key.in_(ids), func.length(column) == len(BLOB_CHUNK_MARKER) + 64):
                if row[1].startswith(BLOB_CHUNK_MARKER):
                    live.add((f"{table}:{row[0]}", row[1].removeprefix(BLOB_CHUNK_MARKER).decode()))
        for owner, checksum in sets:
            if (owner, checksum) not in live:
                self._blob_drop(session, Blob_chunks.owner == owner, Blob_chunks.checksum == checksum)

    def test_read(self):
        """Test the read access to the database"""
        self.logger.debug("Testing read access to the database ...")
        with self._db_session() as session:
            session.execute(text("SELECT 1"))

    def test_write(self):
        """Test the write access to the database"""
        self.logger.debug("Testing write access to the database ...")
        with self._db_session() as session:
            table_name = uuid4().hex
            session.execute(text(f"CREATE TABLE IF NOT EXISTS test_{table_name} (id INT PRIMARY KEY)"))
            session.execute(text(f"DROP TABLE IF EXISTS test_{table_name}"))
            session.commit()

    def _driver_connect_args(self, uri: str) -> Dict[str, Any]:
        """Driver timeouts for a network database, leaving out any option the URI query string already sets"""
        url = make_url(uri)
        backend = url.get_backend_name()
        if backend in ("mysql", "mariadb"):
            defaults = {"connect_timeout": self._connect_timeout, "read_timeout": self._read_timeout, "write_timeout": self._read_timeout}
        elif backend == "postgresql":
            defaults = {
                "connect_timeout": self._connect_timeout,
                "keepalives": 1,
                "keepalives_idle": 30,
                "keepalives_interval": 10,
                "keepalives_count": 3,
                "tcp_user_timeout": 60000,
            }
        else:
            return {}
        # A zero read timeout means "do not set it": the drivers reject a zero timeout and wait forever when none is set.
        return {key: value for key, value in defaults.items() if value and key not in url.query}

    def _create_engine(self, uri: str, **kwargs) -> Engine:
        """Create an engine from the shared kwargs, with driver timeout defaults a caller's own connect_args override"""
        options = self._engine_kwargs | kwargs
        options["hide_parameters"] = True
        connect_args = self._driver_connect_args(uri)
        if connect_args:
            options["connect_args"] = connect_args | options.get("connect_args", {})
        return create_engine(uri, **options)

    def retry_connection(self, *, readonly: bool = False, fallback: bool = False, log: bool = True, **kwargs) -> None:
        """Retry the connection to the database"""
        self.last_connection_retry = datetime.now().astimezone()

        if log:
            self.logger.debug(f"Retrying the connection to the database{' in read-only mode' if readonly else ''}{' with fallback' if fallback else ''} ...")

        assert self.sql_engine is not None

        if fallback and not self.database_uri_readonly:
            raise ValueError("The fallback parameter is set to True but the read-only database URI is not set")

        engine = self._create_engine(self.database_uri_readonly if fallback else self.database_uri, **kwargs)
        try:
            with engine.connect() as conn:
                if fallback or readonly:
                    conn.execute(text("SELECT 1"))
                else:
                    table_name = uuid4().hex
                    conn.execute(text(f"CREATE TABLE IF NOT EXISTS test_{table_name} (id INT PRIMARY KEY)"))
                    conn.execute(text(f"DROP TABLE IF EXISTS test_{table_name}"))
        except BaseException:
            engine.dispose()
            raise

        # Keep the working reader available until the candidate connection passes its probe.
        with LOCK:
            old_engine = self.sql_engine
            self._session_factory = scoped_session(sessionmaker(bind=engine, autoflush=True, expire_on_commit=False))
            self.sql_engine = engine
            old_engine.dispose()

    def recover_write_access(self) -> None:
        """Retry the configured primary at most once per minute after a read-only transition."""
        if not self.readonly or not self.database_uri or not LOCK.acquire(blocking=False):
            return
        try:
            if not self.readonly or (self.last_connection_retry and datetime.now().astimezone() - self.last_connection_retry < timedelta(minutes=1)):
                return
            try:
                self.retry_connection(log=False)
            except (SQLAlchemyError, OSError):
                return
            self.readonly = False
            self.logger.info("Database write access restored")
        finally:
            LOCK.release()

    @contextmanager
    def _db_session(self) -> Any:
        try:
            assert self.sql_engine is not None
        except AssertionError:
            self.logger.error("The database engine is not initialized")
            _exit_closing_created()

        session = None
        try:
            session = self._session_factory
            yield session
        except BaseException as e:
            if session:
                with suppress(Exception):
                    session.rollback()

            if any(error in str(e) for error in self.READONLY_ERROR):
                self.logger.warning("The database is read-only, retrying in read-only mode ...")
                with LOCK:
                    try:
                        self.retry_connection(readonly=True, pool_timeout=1)
                        self.retry_connection(readonly=True, log=False)
                    except (OperationalError, DatabaseError):
                        if self.database_uri_readonly:
                            self.logger.warning("Can't connect to the database in read-only mode, falling back to read-only one")
                            with suppress(OperationalError, DatabaseError):
                                self.retry_connection(fallback=True, pool_timeout=1)
                            self.retry_connection(fallback=True, log=False)
                    self.readonly = True
            elif isinstance(e, (ConnectionRefusedError, OperationalError)) and self.database_uri_readonly and not self._is_lock_conflict(e):
                self.logger.warning("Can't connect to the database, falling back to read-only one ...")
                with LOCK:
                    with suppress(OperationalError, DatabaseError):
                        self.retry_connection(fallback=True, pool_timeout=1)
                        self.retry_connection(fallback=True, log=False)
                        self.readonly = True
            raise
        finally:
            if session:
                with suppress(Exception):
                    session.remove()

    def is_valid_setting(
        self,
        setting: str,
        *,
        value: Optional[str] = None,
        multisite: bool = False,
        session: Optional[scoped_session] = None,
        extra_services: Optional[List[str]] = None,
    ) -> Tuple[bool, str]:
        """Check if the setting exists in the database, if it's valid and if the value is valid"""

        def check_setting(session: scoped_session, setting: str, value: Optional[str], multisite: bool = False) -> Tuple[bool, str]:
            try:
                multiple = False
                if self.SUFFIX_RX.search(setting):
                    setting = setting.rsplit("_", 1)[0]
                    multiple = True

                db_setting = session.query(Settings).filter_by(id=setting).first()

                if not db_setting:
                    for service in extra_services or []:
                        if setting.startswith(f"{service}_"):
                            db_setting = session.query(Settings).filter_by(id=setting.replace(f"{service}_", "")).first()
                            break

                    if not db_setting:
                        for service in session.query(Services).with_entities(Services.id):
                            if setting.startswith(f"{service.id}_"):
                                db_setting = session.query(Settings).filter_by(id=setting.replace(f"{service.id}_", "")).first()
                                multisite = True
                                break

                if not db_setting:
                    return False, "missing"

                if multisite and db_setting.context != "multisite":
                    return False, "not multisite"
                elif multiple and db_setting.multiple is None:
                    return False, "not multiple"

                if value is not None:
                    if has_embedded_newline(value, db_setting.type):
                        return False, "value contains a newline"

                    try:
                        regex_flags = DOTALL if db_setting.type == "file" else 0
                        if not self.__ignore_regex_check and search(db_setting.regex, value, regex_flags) is None:
                            return False, f"not matching regex: {db_setting.regex!r}"
                    except RegexError:
                        return False, f"invalid regex: {db_setting.regex!r}"

                return True, ""
            except (ProgrammingError, OperationalError) as e:
                return False, str(e)

        if session:
            return check_setting(session, setting, value, multisite)

        with self._db_session() as session:
            return check_setting(session, setting, value, multisite)

    def initialize_db(self, version: str, integration: str = "Unknown") -> str:
        """Initialize the database"""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            try:
                metadata = session.query(Metadata).get(1)

                if metadata:
                    metadata.version = version
                    metadata.integration = integration
                else:
                    session.add(
                        Metadata(
                            is_initialized=True,
                            first_config_saved=False,
                            scheduler_first_start=True,
                            version=version,
                            integration=integration,
                        )
                    )
                session.commit()
            except BaseException as e:
                return str(e)

        return ""

    def get_version(self) -> str:
        """Get the database version"""
        with self._db_session() as session:
            try:
                metadata = session.query(Metadata).with_entities(Metadata.version).filter_by(id=1).first()
                if metadata:
                    return metadata.version
                return "1.6.21~rc1"
            except BaseException as e:
                return f"Error: {e}"

    @retry_on_transient_db_errors
    def get_metadata(self) -> Dict[str, Any]:
        """Get the metadata from the database"""
        data = {
            "is_initialized": False,
            "is_pro": False,
            "pro_license": "",
            "pro_expire": None,
            "pro_status": "invalid",
            "pro_services": 0,
            "non_draft_services": 0,
            "pro_overlapped": False,
            "last_pro_check": None,
            "force_pro_update": False,
            "failover": False,
            "failover_message": "",
            "first_config_saved": False,
            "autoconf_loaded": False,
            "scheduler_first_start": True,
            "custom_configs_changed": False,
            "external_plugins_changed": False,
            "pro_plugins_changed": False,
            "instances_changed": False,
            "plugins_config_changed": {},
            "last_custom_configs_change": None,
            "last_external_plugins_change": None,
            "last_pro_plugins_change": None,
            "last_instances_change": None,
            "reload_ui_plugins": False,
            "integration": "unknown",
            "version": "1.6.21~rc1",
            "database_version": "Unknown",  # ? Extracted from the database
            "default": True,  # ? Extra field to know if the returned data is the default one
        }
        with self._db_session() as session:
            with suppress(BaseException):
                database = self.database_uri.split(":")[0].split("+")[0]
                if database == "sqlite":
                    sql_query = text("SELECT sqlite_version()")
                elif database == "oracle":
                    # Use PRODUCT_COMPONENT_VERSION which is more accessible than v$instance
                    sql_query = text("SELECT version FROM PRODUCT_COMPONENT_VERSION WHERE PRODUCT LIKE 'Oracle%' AND ROWNUM = 1")
                else:
                    sql_query = text("SELECT VERSION()")

                try:
                    data["database_version"] = (session.execute(sql_query).first() or ["unknown"])[0]
                except Exception:
                    data["database_version"] = "Unknown (access restricted)"
                metadata = session.query(Metadata).filter_by(id=1).first()
                if metadata:
                    for key in data.copy():
                        if hasattr(metadata, key) and key not in ("database_version", "default"):
                            data[key] = getattr(metadata, key)
                    data["default"] = False

                data["plugins_config_changed"] = {
                    plugin.id: plugin.last_config_change
                    for plugin in session.query(Plugins).with_entities(Plugins.id, Plugins.last_config_change).filter_by(config_changed=True).all()
                }

        return data

    def set_metadata(self, data: Dict[str, Any]) -> str:
        """Set the metadata values"""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            try:
                metadata = session.query(Metadata).get(1)

                if not metadata:
                    return "The metadata are not set yet, try again"

                for key, value in data.items():
                    if not hasattr(metadata, key):
                        self.logger.warning(f"Metadata key {key} does not exist")
                        continue

                    setattr(metadata, key, value)
                session.commit()
            except BaseException as e:
                return str(e)

        return ""

    def record_reload_outcome(self, results: Mapping[str, Optional[str]], *, fleet: bool = False) -> str:
        """Fold what instances answered to a reload into the failover banner, atomically.

        `results` maps each key to `None` (cleared) or its message. The banner is a per-host map kept in
        `failover_message`: a `None` drops the entry, a message sets it, and a key that is not in `results`
        (unreachable or busy host, no verdict) keeps whatever it had. Keys are instance hostnames, or the
        scheduler pseudo-host `(scheduler)` for retry state that has no single owner.

        One transaction, and its FIRST statement writes the metadata row: that takes the row lock on
        PostgreSQL/MariaDB/MySQL and SQLite's write lock before anything is read (SQLite has no
        FOR UPDATE, and a deferred transaction that reads first can only fail to upgrade). Two
        reloads finishing together therefore serialise instead of each overwriting the other's
        verdict from a stale read.

        `fleet=True` says the reload went to the whole fleet. Only then does the method also forget
        refusals of hosts that are no longer instances (nothing will ever report on them again), and
        end a legacy entry -- text from before the per-host format that could not be split into
        hosts -- once EVERY known instance accepted. A per-host success never removes it. Pseudo-host
        entries are never pruned by a fleet round: only an explicit `None` ends the scheduler entry.
        """
        if not results:
            return ""
        results = {normalize_host(host): message for host, message in results.items()}

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            try:
                session.execute(db_update(Metadata).where(Metadata.id == 1).values(failover=Metadata.failover))
                row = session.execute(db_select(Metadata.failover, Metadata.failover_message).where(Metadata.id == 1).with_for_update()).first()
                if row is None:
                    return "The metadata are not set yet, try again"

                # A message under a cleared flag is not a state (and the old overwrite never left one).
                stored = (row[1] or "") if row[0] else ""
                entries = parse_failover_message(stored)
                if entries is None:
                    entries = {LEGACY_HOST: stored}
                # The count of instances left out is rebuilt by each render, never carried as an entry.
                entries.pop(OMITTED_HOST, None)
                before = dict(entries)

                for host, message in results.items():
                    if message is None:
                        entries.pop(host, None)
                    else:
                        entries[host] = message

                if fleet:
                    known = {normalize_host(hostname) for hostname in session.scalars(db_select(Instances.hostname))}
                    if known:
                        for host in [host for host in entries if host not in PSEUDO_HOSTS and host not in known]:
                            del entries[host]
                        if known.issubset(host for host, message in results.items() if message is None):
                            entries.pop(LEGACY_HOST, None)

                # Re-rendering only when something moved keeps an untouched legacy text byte for byte.
                rendered = stored if entries == before else render_failover_message(entries)
                session.execute(db_update(Metadata).where(Metadata.id == 1).values(failover=bool(entries), failover_message=rendered))
                session.commit()
            except Exception as e:
                return str(e)

        return ""

    def checked_changes(
        self,
        changes: Optional[List[str]] = None,
        plugins_changes: Optional[Union[Literal["all"], Set[str], List[str], Tuple[str]]] = None,
        value: Optional[bool] = False,
    ) -> str:
        """Set changed bit for config, custom configs, instances and plugins.

        ``ui_plugins`` is part of the default list only when setting (``value`` true), so a restore or an
        import still asks the Web UI to reload its plugins. The flag belongs to the Web UI, which clears it
        itself with an explicit list, so a default-list acknowledgement by the scheduler must not drop it.
        """
        changes = changes or ["config", "custom_configs", "external_plugins", "pro_plugins", "instances"] + (["ui_plugins"] if value else [])
        plugins_changes = plugins_changes or set()
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            try:
                metadata = session.query(Metadata).get(1)

                if not metadata:
                    return "The metadata are not set yet, try again"

                current_time = datetime.now().astimezone()

                if "config" in changes:
                    if not metadata.first_config_saved:
                        metadata.first_config_saved = True
                if "custom_configs" in changes:
                    metadata.custom_configs_changed = value
                    metadata.last_custom_configs_change = current_time
                if "external_plugins" in changes:
                    metadata.external_plugins_changed = value
                    metadata.last_external_plugins_change = current_time
                if "pro_plugins" in changes:
                    metadata.pro_plugins_changed = value
                    metadata.last_pro_plugins_change = current_time
                if "instances" in changes:
                    metadata.instances_changed = value
                    metadata.last_instances_change = current_time
                if "ui_plugins" in changes:
                    metadata.reload_ui_plugins = value

                if plugins_changes:
                    if plugins_changes == "all":
                        session.query(Plugins).update({Plugins.config_changed: value, Plugins.last_config_change: current_time})
                    else:
                        session.query(Plugins).filter(Plugins.id.in_(plugins_changes)).update(
                            {Plugins.config_changed: value, Plugins.last_config_change: current_time}
                        )

                session.commit()
            except BaseException as e:
                return str(e)

        return ""

    def init_tables(self, default_plugins: List[dict]) -> Tuple[bool, str]:
        """Initialize the database tables and return the result"""

        if self.readonly:
            return False, "The database is read-only, the changes will not be saved"

        assert self.sql_engine is not None, "The database engine is not initialized"

        try:
            Base.metadata.create_all(self.sql_engine, checkfirst=True)
        except Exception as e:
            return False, str(e)

        # Reflecting the metadata with a timeout
        current_time = datetime.now().astimezone()
        timeout_seconds = 10
        error = True
        while error:
            try:
                meta_cls = sql_metadata()
                # Reflect only our own tables. An unfiltered reflect() walks every table in the
                # schema, so a single unreadable one -- an orphaned test_<uuid> probe whose InnoDB
                # tablespace was lost, for instance -- makes SHOW CREATE TABLE raise and takes the
                # whole init down. Nothing below reads a table outside Base.metadata anyway.
                meta_cls.reflect(self.sql_engine, only=lambda table_name, _: table_name in Base.metadata.tables)
                error = False
            except Exception as e:
                if (datetime.now().astimezone() - current_time).total_seconds() > timeout_seconds:
                    raise e
                sleep(1)

        assert isinstance(meta_cls, sql_metadata)

        # Fetch old data (skip bw_plugin_pages data column to avoid loading large binary blobs)
        old_data = {}
        with self._db_session() as session:
            for table_name in Base.metadata.tables.keys():
                if table_name == "bw_plugin_pages":
                    old_data[table_name] = session.query(Plugin_pages).with_entities(Plugin_pages.plugin_id, Plugin_pages.checksum).all()
                elif table_name == "bw_blob_chunks":
                    continue
                else:
                    old_data[table_name] = session.query(meta_cls.tables[table_name]).all()

        # Prepare structures to track changes
        to_put = []
        to_update = []
        to_delete = []

        with self._db_session() as session:
            # Convert old_data into dicts keyed by IDs or relevant unique keys.
            # For plugins:
            old_plugins = {p.id: p for p in old_data.get("bw_plugins", [])}

            # For settings:
            old_settings = {}
            for s in old_data.get("bw_settings", []):
                old_settings[(s.plugin_id, s.id)] = s

            # For selects:
            old_selects = {}
            for sel in old_data.get("bw_selects", []):
                old_selects[(sel.setting_id, self._empty_if_none(sel.value), sel.order)] = sel

            # For multiselects:
            old_multiselects = {}
            for msel in old_data.get("bw_multiselects", []):
                old_multiselects[(msel.setting_id, msel.option_id, msel.label, self._empty_if_none(msel.value), msel.order)] = msel

            # For jobs:
            old_jobs = {}
            for j in old_data.get("bw_jobs", []):
                old_jobs[(j.plugin_id, j.name)] = j

            # For plugin pages:
            old_plugin_pages = {pp.plugin_id: pp for pp in old_data.get("bw_plugin_pages", [])}

            # For CLI commands:
            old_cli_commands = {}
            for c in old_data.get("bw_cli_commands", []):
                old_cli_commands[(c.plugin_id, c.name)] = c

            # For templates:
            managed_template_ids = {t.id for t in old_data.get("bw_templates", []) if t.plugin_id}
            old_templates = {(t.plugin_id, t.id): t for t in old_data.get("bw_templates", []) if t.plugin_id}
            old_template_steps = {}
            for st in old_data.get("bw_template_steps", []):
                if st.template_id in managed_template_ids:
                    old_template_steps[(st.template_id, st.id)] = st

            old_template_settings = {}
            for ts in old_data.get("bw_template_settings", []):
                if ts.template_id in managed_template_ids:
                    old_template_settings[(ts.template_id, ts.setting_id, ts.suffix, ts.step_id, ts.order)] = ts.default

            old_template_configs = {}
            for tc in old_data.get("bw_template_custom_configs", []):
                if tc.template_id in managed_template_ids:
                    old_template_configs[(tc.template_id, tc.type, tc.name, tc.step_id, tc.order)] = tc

            # Build desired data from default_plugins
            # The following logic is similar to the original code but uses dicts/sets for comparisons.

            # Desired plugins, settings, jobs, pages, etc.
            desired_plugins = {}
            desired_settings = {}
            desired_selects = set()
            desired_multiselects = set()
            desired_jobs = {}
            desired_plugin_pages = {}
            desired_cli_commands = {}
            desired_templates = {}
            desired_template_steps = {}
            desired_template_settings = {}
            desired_template_configs = {}

            saved_settings = set()

            # Process default plugins
            for plugins in default_plugins:
                if not isinstance(plugins, list):
                    plugins = [plugins]

                for plugin in plugins:
                    if "id" not in plugin:
                        # General plugin
                        base_plugin = {
                            "id": "general",
                            "name": "General",
                            "description": "The general settings for the server",
                            "version": "0.1",
                            "stream": "partial",
                            "type": "core",
                            "method": "manual",
                            "data": None,
                            "checksum": None,
                        }
                        settings = plugin
                        jobs = []
                        commands = {}
                    else:
                        # Extract plugin details
                        settings = plugin.pop("settings", {})
                        jobs = plugin.pop("jobs", [])
                        plugin.pop("page", False)
                        commands = plugin.pop("bwcli", {})
                        if not isinstance(commands, dict):
                            commands = {}

                        base_plugin = {
                            "id": plugin["id"],
                            "name": plugin["name"],
                            "description": plugin["description"],
                            "version": plugin["version"],
                            "stream": plugin["stream"],
                            "type": plugin.get("type", "core"),
                            "method": plugin.get("method", "manual"),
                            "data": plugin.get("data"),
                            "checksum": plugin.get("checksum"),
                        }

                    # Skip unsupported plugin
                    if base_plugin["id"] == "letsencrypt_dns":
                        self.logger.warning(f'Plugin {base_plugin["id"]} is no longer supported, skipping it')
                        continue

                    # Track desired plugin
                    desired_plugins[base_plugin["id"]] = base_plugin

                    # Identify if this plugin existed before
                    plugin_found = base_plugin["id"] in old_plugins
                    if not plugin_found and old_plugins:
                        self.logger.warning(f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}" does not exist, creating it')

                    # SETTINGS
                    order = 0
                    plugin_saved_settings = set()
                    for setting_key, value in settings.items():
                        # setting_key is e.g. "my_setting"
                        # value should contain "id", "select", "multiselect", etc.
                        select_values = value.pop("select", [])
                        multiselect_values = value.pop("multiselect", [])
                        # The main setting id:
                        setting_id = setting_key
                        # Ensure plugin_id and name in the value
                        value["plugin_id"] = base_plugin["id"]
                        value["name"] = value["id"]
                        value["id"] = setting_id
                        value["order"] = order

                        desired_settings[(base_plugin["id"], setting_id)] = value
                        desired_selects.update(
                            (setting_id, self._empty_if_none(sel_val), sel_order) for sel_order, sel_val in enumerate(select_values, start=1)
                        )
                        desired_multiselects.update(
                            (setting_id, msel_val.get("id", ""), msel_val.get("label", ""), self._empty_if_none(msel_val.get("value", "")), msel_order)
                            for msel_order, msel_val in enumerate(multiselect_values, start=1)
                            if isinstance(msel_val, dict)
                        )
                        plugin_saved_settings.add(setting_id)
                        order += 1

                    saved_settings |= plugin_saved_settings

                    # JOBS
                    for job in jobs:
                        job["file_name"] = job.pop("file")
                        job["reload"] = job.get("reload", False)
                        job["run_async"] = job.pop("async", False)
                        desired_jobs[(base_plugin["id"], job["name"])] = job

                    # COMMANDS
                    for command, file_name in commands.items():
                        desired_cli_commands[(base_plugin["id"], command)] = file_name

                    # PAGES
                    plugin_path = (
                        Path("/", "usr", "share", "bunkerweb", "core", base_plugin["id"])
                        if base_plugin.get("type", "core") == "core"
                        else (
                            Path("/", "etc", "bunkerweb", "plugins", base_plugin["id"])
                            if base_plugin.get("type", "core") == "external"
                            else Path("/", "etc", "bunkerweb", "pro", "plugins", base_plugin["id"])
                        )
                    )
                    path_ui = plugin_path.joinpath("ui")
                    if path_ui.is_dir():
                        try:
                            plugin_page_content = create_plugin_tar_gz(path_ui)
                            checksum = bytes_hash(plugin_page_content, algorithm="sha256")
                            desired_plugin_pages[base_plugin["id"]] = {
                                "data": plugin_page_content.getvalue(),
                                "checksum": checksum,
                            }
                        except (FileNotFoundError, OSError) as e:
                            self.logger.warning(f"Some files in {path_ui} could not be archived: {e}")

            for plugins in default_plugins:
                if not isinstance(plugins, list):
                    plugins = [plugins]

                for plugin in plugins:
                    if "id" not in plugin:
                        # General plugin
                        base_plugin = {"id": "general", "type": "core"}
                    else:
                        base_plugin = {"id": plugin["id"], "type": plugin.get("type", "core")}

                    # Skip unsupported plugin
                    if base_plugin["id"] == "letsencrypt_dns":
                        continue

                    # TEMPLATES
                    plugin_path = (
                        Path("/", "usr", "share", "bunkerweb", "core", base_plugin["id"])
                        if base_plugin.get("type", "core") == "core"
                        else (
                            Path("/", "etc", "bunkerweb", "plugins", base_plugin["id"])
                            if base_plugin.get("type", "core") == "external"
                            else Path("/", "etc", "bunkerweb", "pro", "plugins", base_plugin["id"])
                        )
                    )
                    templates_path = plugin_path.joinpath("templates")
                    if templates_path.is_dir():
                        for template_file in templates_path.iterdir():
                            if template_file.is_dir():
                                continue
                            try:
                                template_data = loads(template_file.read_text())
                            except JSONDecodeError:
                                self.logger.error(
                                    f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template file "{template_file}" is not valid JSON'
                                )
                                continue

                            template_id = template_file.stem
                            desired_templates[(base_plugin["id"], template_id)] = {
                                "name": template_data.get("name", template_id),
                                "method": plugin.get("method", "manual"),
                            }

                            # Steps
                            found_steps = set()
                            steps_settings = {}
                            steps_configs = {}
                            for step_id, step in enumerate(template_data.get("steps", []), start=1):
                                desired_template_steps[(template_id, step_id)] = {"title": step["title"], "subtitle": step["subtitle"]}
                                found_steps.add(step_id)
                                for sett in step.get("settings", []):
                                    if step_id not in steps_settings:
                                        steps_settings[step_id] = []
                                    steps_settings[step_id].append(sett)
                                for conf in step.get("configs", []):
                                    if step_id not in steps_configs:
                                        steps_configs[step_id] = []
                                    steps_configs[step_id].append(conf)

                            # Template-level settings
                            order = 0
                            for setting, default in template_data.get("settings", {}).items():
                                # Check restrictions and existence
                                if setting in getattr(self, "RESTRICTED_TEMPLATE_SETTINGS", []):
                                    self.logger.error(
                                        f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template {template_id} has restricted setting "{setting}", skipping'
                                    )
                                    continue
                                # Check if setting exists globally
                                setting_id = setting
                                suffix = 0
                                if self.SUFFIX_RX.search(setting):
                                    setting_id, suffix = setting.rsplit("_", 1)
                                    suffix = int(suffix)  # noqa: FURB123
                                if setting_id not in saved_settings:
                                    self.logger.error(
                                        f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template {template_id} has invalid setting "{setting}", skipping'
                                    )
                                    continue

                                # Check if belongs to a step
                                step_id = None
                                for sid, step_set_list in steps_settings.items():
                                    if setting in step_set_list:
                                        step_id = sid
                                        break

                                if not step_id:
                                    self.logger.error(
                                        f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template {template_id}`s setting "{setting}" doesn\'t belong to a step, skipping'
                                    )
                                    continue

                                desired_template_settings[(template_id, setting_id, suffix, step_id, order)] = default
                                order += 1

                            # Template-level configs
                            order = 0
                            for config in template_data.get("configs", []):
                                try:
                                    config_type, config_name = config.split("/", 1)
                                except ValueError:
                                    self.logger.error(
                                        f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template {template_id} has invalid config "{config}"'
                                    )
                                    continue
                                if config_type.replace("-", "_") not in self.MULTISITE_CUSTOM_CONFIG_TYPES:
                                    self.logger.error(
                                        f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template {template_id} has invalid config type "{config_type}"'
                                    )
                                    continue

                                config_file = templates_path.joinpath(template_id, "configs", config_type, config_name)
                                if not config_file.is_file():
                                    self.logger.error(
                                        f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template {template_id} missing config "{config}"'
                                    )
                                    continue

                                content = config_file.read_bytes()
                                config_type = config_type.strip().replace("-", "_").lower()
                                checksum = bytes_hash(content, algorithm="sha256")
                                config_name_clean = config_name.removesuffix(".conf")

                                # Check if belongs to a step
                                step_id = None
                                for sid, step_conf_list in steps_configs.items():
                                    if config in step_conf_list:
                                        step_id = sid
                                        break

                                if not step_id:
                                    self.logger.error(
                                        f'{base_plugin.get("type", "core").title()} Plugin "{base_plugin["id"]}"\'s Template {template_id}`s config "{config}" doesn\'t belong to a step, skipping'
                                    )
                                    continue

                                desired_template_configs[(template_id, config_type, config_name_clean, step_id, order)] = {
                                    "data": content,
                                    "checksum": checksum,
                                }
                                order += 1

            # Compute differences for PLUGINS
            old_plugin_ids = set(old_plugins.keys())
            new_plugin_ids = set(desired_plugins.keys())

            # Plugins to create
            for pid in new_plugin_ids - old_plugin_ids:
                p = desired_plugins[pid]
                to_put.append(Plugins(**p | {"data": self._blob_store(session, f"bw_plugins:{pid}", p.get("data"))}))

            # Plugins to update
            for pid in old_plugin_ids & new_plugin_ids:
                old_p = old_plugins[pid]
                new_p = desired_plugins[pid]
                attrs_to_check = ("name", "description", "version", "stream", "type", "method", "checksum")
                data_changed = not self._blob_matches(getattr(old_p, "data", None), new_p.get("data"))
                if (data_changed or any(getattr(old_p, attr, None) != new_p.get(attr) for attr in attrs_to_check)) and old_p.method == new_p.get(
                    "method", "manual"
                ):
                    update_data = {k: new_p[k] for k in attrs_to_check if k in new_p}
                    if "data" in new_p:
                        update_data["data"] = self._blob_store(session, f"bw_plugins:{pid}", new_p["data"])
                    to_update.append({"type": "plugin", "filter": {"id": pid}, "data": update_data})

            # Plugins to delete
            for pid in old_plugin_ids - new_plugin_ids:
                old_p = old_plugins[pid]
                if old_p.method == "manual":
                    self.logger.warning(f'{old_p.type.title()} plugin "{pid}" has been removed, deleting it')
                    to_delete.append({"type": "plugin", "filter": {"id": pid}})

            # SETTINGS
            old_setting_keys = set(old_settings.keys())
            new_setting_keys = set(desired_settings.keys())
            # A plugin that stays in the database without being listed here (a PRO plugin whose files are not on disk yet, as
            # on a fresh scheduler pod) keeps its settings: deleting them cascades to every global and service value,
            # autoconf's included, and nothing writes those values back. Setting ids and names are unique across plugins, so
            # a kept row whose id or name an incoming setting claims is not kept: the incoming setting replaces it.
            kept_plugin_ids = {pid for pid in old_plugin_ids - new_plugin_ids if old_plugins[pid].method != "manual"}
            incoming_ids = {_collation_key(sk[1]) for sk in new_setting_keys}
            incoming_names = {_collation_key(value["name"]) for value in desired_settings.values()}
            kept_setting_keys = {
                sk
                for sk in old_setting_keys - new_setting_keys
                if sk[0] in kept_plugin_ids and _collation_key(sk[1]) not in incoming_ids and _collation_key(old_settings[sk].name) not in incoming_names
            }

            for sk in new_setting_keys - old_setting_keys:
                to_put.append(Settings(**desired_settings[sk]))

            for sk in old_setting_keys & new_setting_keys:
                old_s = old_settings[sk]
                new_s = desired_settings[sk]
                # Check changes excluding order since we always set order
                changed = any(getattr(old_s, k, None) != new_s.get(k) for k in new_s.keys())
                if changed:
                    to_update.append({"type": "setting", "filter": {"plugin_id": sk[0], "id": sk[1]}, "data": new_s})

            # Settings to delete
            kept_setting_ids = {sk[1] for sk in kept_setting_keys}
            for sk in old_setting_keys - new_setting_keys:
                if sk in kept_setting_keys:
                    continue
                to_delete.append({"type": "setting", "filter": {"plugin_id": sk[0], "id": sk[1]}})
                if sk[1] == "MODSECURITY_CRS_PLUGIN_URLS":
                    self.logger.warning("MODSECURITY_CRS_PLUGIN_URLS setting has been renamed to MODSECURITY_CRS_PLUGINS, migrating data")
                    to_update.extend(
                        [
                            {
                                "type": "global_value",
                                "filter": {"setting_id": "MODSECURITY_CRS_PLUGIN_URLS"},
                                "data": {"setting_id": "MODSECURITY_CRS_PLUGINS"},
                            },
                            {
                                "type": "service_setting",
                                "filter": {"setting_id": "MODSECURITY_CRS_PLUGIN_URLS"},
                                "data": {"setting_id": "MODSECURITY_CRS_PLUGINS"},
                            },
                        ]
                    )

            # SELECTS
            old_select_keys = set(old_selects.keys())
            # desired_selects is a set of (setting_id, value, order)
            # We must correlate with known settings. If setting_id belongs to a plugin_id?
            # Original code just handled removing selects not present. We'll trust that logic:

            # First delete all selects for setting_ids that are being updated
            settings_being_updated = set()
            settings_being_updated.update({sel[0] for sel in desired_selects})

            for setting_id in settings_being_updated:
                to_delete.append({"type": "select", "filter": {"setting_id": setting_id}})

            # Now insert all new selects
            for sel in desired_selects:
                to_put.append(Selects(setting_id=sel[0], value=self._empty_if_none(sel[1]), order=sel[2]))

            # Handle multiselects similar to selects
            settings_being_updated_multiselects = set()
            settings_being_updated_multiselects.update({msel[0] for msel in desired_multiselects})

            for setting_id in settings_being_updated_multiselects:
                to_delete.append({"type": "multiselect", "filter": {"setting_id": setting_id}})

            # Now insert all new multiselects
            for msel in desired_multiselects:
                to_put.append(Multiselects(setting_id=msel[0], option_id=msel[1], label=msel[2], value=self._empty_if_none(msel[3]), order=msel[4]))

            # Delete old selects not needed (for settings not in our updated list)
            for sel in old_select_keys - desired_selects:
                if sel[0] not in settings_being_updated and sel[0] not in kept_setting_ids:  # Only delete if not already handled above
                    to_delete.append({"type": "select", "filter": {"setting_id": sel[0], "value": self._empty_if_none(sel[1]), "order": sel[2]}})

            # JOBS
            old_job_keys = set(old_jobs.keys())
            new_job_keys = set(desired_jobs.keys())

            for jk in new_job_keys - old_job_keys:
                job = desired_jobs[jk]
                to_put.append(Jobs(plugin_id=jk[0], **job))

            for jk in old_job_keys & new_job_keys:
                old_j = old_jobs[jk]
                new_j = desired_jobs[jk]
                changed = any(getattr(old_j, k, None) != new_j.get(k) for k in new_j.keys())
                if changed:
                    to_update.append({"type": "job", "filter": {"plugin_id": jk[0], "name": jk[1]}, "data": new_j})

            # A kept plugin's jobs stay with their cache and run history: the cache is state the plugin's files cannot rebuild
            # (the ACME plugin keeps its certificates there). Job names are unique across plugins, so a job whose name an
            # incoming job claims is not kept, as for settings.
            incoming_job_names = {_collation_key(jk[1]) for jk in new_job_keys}
            for jk in old_job_keys - new_job_keys:
                if jk[0] in kept_plugin_ids and _collation_key(jk[1]) not in incoming_job_names:
                    continue
                to_delete.extend(
                    (
                        {"type": "job_cache", "filter": {"job_name": jk[1]}},
                        {"type": "job_run", "filter": {"job_name": jk[1]}},
                        {"type": "job", "filter": {"plugin_id": jk[0], "name": jk[1]}},
                    )
                )

            # PLUGIN PAGES
            old_page_ids = set(old_plugin_pages.keys())
            new_page_ids = set(desired_plugin_pages.keys())

            for pid in new_page_ids - old_page_ids:
                pp = desired_plugin_pages[pid]
                to_put.append(Plugin_pages(plugin_id=pid, data=self._blob_store(session, f"bw_plugin_pages:{pid}", pp["data"]), checksum=pp["checksum"]))

            for pid in old_page_ids & new_page_ids:
                old_pp = old_plugin_pages[pid]
                new_pp = desired_plugin_pages[pid]
                if old_pp.checksum != new_pp["checksum"]:
                    data = self._blob_store(session, f"bw_plugin_pages:{pid}", new_pp["data"])
                    to_update.append({"type": "plugin_page", "filter": {"plugin_id": pid}, "data": {"data": data, "checksum": new_pp["checksum"]}})

            for pid in old_page_ids - new_page_ids:
                to_delete.append({"type": "plugin_page", "filter": {"plugin_id": pid}})

            # CLI COMMANDS
            old_command_keys = set(old_cli_commands.keys())
            new_command_keys = set(desired_cli_commands.keys())

            for ck in new_command_keys - old_command_keys:
                to_put.append(Bw_cli_commands(name=ck[1], plugin_id=ck[0], file_name=desired_cli_commands[ck]))

            for ck in old_command_keys & new_command_keys:
                old_c = old_cli_commands[ck]
                new_file = desired_cli_commands[ck]
                if old_c.file_name != new_file:
                    to_update.append({"type": "cli_command", "filter": {"plugin_id": ck[0], "name": ck[1]}, "data": {"file_name": new_file}})

            for ck in old_command_keys - new_command_keys:
                to_delete.append({"type": "cli_command", "filter": {"plugin_id": ck[0], "name": ck[1]}})

            # TEMPLATES
            old_tmpl_keys = set(old_templates.keys())
            new_tmpl_keys = set(desired_templates.keys())

            for tk in new_tmpl_keys - old_tmpl_keys:
                current_time = datetime.now().astimezone()
                to_put.append(
                    Templates(
                        id=tk[1],
                        plugin_id=tk[0],
                        name=desired_templates[tk]["name"],
                        method=desired_templates[tk]["method"],
                        creation_date=current_time,
                        last_update=current_time,
                    )
                )

            for tk in old_tmpl_keys & new_tmpl_keys:
                old_t = old_templates[tk]
                new_t = desired_templates[tk]
                if old_t.name != new_t["name"]:
                    to_update.append(
                        {
                            "type": "template",
                            "filter": {"plugin_id": tk[0], "id": tk[1]},
                            "data": {"name": new_t["name"], "method": new_t["method"], "last_update": datetime.now().astimezone()},
                        }
                    )

            for tk in old_tmpl_keys - new_tmpl_keys:
                to_delete.append({"type": "template", "filter": {"plugin_id": tk[0], "id": tk[1]}})

            # TEMPLATE STEPS
            old_step_keys = set(old_template_steps.keys())
            new_step_keys = set(desired_template_steps.keys())

            for st in new_step_keys - old_step_keys:
                to_put.append(Template_steps(id=st[1], template_id=st[0], **desired_template_steps[st]))

            for st in old_step_keys & new_step_keys:
                old_stp = old_template_steps[st]
                new_stp = desired_template_steps[st]
                if old_stp.title != new_stp["title"] or old_stp.subtitle != new_stp["subtitle"]:
                    to_update.append(
                        {
                            "type": "template_step",
                            "filter": {"template_id": st[0], "id": st[1]},
                            "data": {"title": new_stp["title"], "subtitle": new_stp["subtitle"]},
                        }
                    )

            for st in old_step_keys - new_step_keys:
                to_delete.append({"type": "template_step", "filter": {"template_id": st[0], "id": st[1]}})

            # TEMPLATE SETTINGS
            old_ts_keys = set(old_template_settings.keys())
            new_ts_keys = set(desired_template_settings.keys())

            for tsk in new_ts_keys - old_ts_keys:
                template_id, setting_id, suffix, step_id, order = tsk
                default = desired_template_settings[tsk]
                to_put.append(
                    Template_settings(
                        template_id=template_id,
                        setting_id=setting_id,
                        suffix=suffix,
                        step_id=step_id,
                        default=default,
                        order=order,
                    )
                )

            for tsk in old_ts_keys & new_ts_keys:
                old_ts_val = old_template_settings[tsk]
                new_default = desired_template_settings[tsk]
                if old_ts_val != new_default:
                    template_id, setting_id, suffix, step_id, order = tsk
                    filter_data = {"template_id": template_id, "setting_id": setting_id, "step_id": step_id}
                    if suffix is not None:
                        # Not all queries handle suffix well. If suffix is defined, add to filter:
                        filter_data["suffix"] = suffix
                    to_update.append(
                        {
                            "type": "template_setting",
                            "filter": filter_data,
                            "data": {"default": self._empty_if_none(new_default), "suffix": suffix},
                        }
                    )

            for tsk in old_ts_keys - new_ts_keys:
                template_id, setting_id, suffix, step_id, order = tsk
                filter_data = {"template_id": template_id, "setting_id": setting_id, "step_id": step_id}
                if suffix is not None:
                    filter_data["suffix"] = suffix
                to_delete.append({"type": "template_setting", "filter": filter_data})

            # TEMPLATE CONFIGS
            old_tc_keys = set(old_template_configs.keys())
            new_tc_keys = set(desired_template_configs.keys())

            for tck in new_tc_keys - old_tc_keys:
                template_id, ctype, cname, step_id, order = tck
                conf_data = desired_template_configs[tck]
                to_put.append(
                    Template_custom_configs(
                        template_id=template_id,
                        type=ctype,
                        name=cname,
                        data=conf_data["data"],
                        checksum=conf_data["checksum"],
                        step_id=step_id,
                        order=order,
                    )
                )

            for tck in old_tc_keys & new_tc_keys:
                old_tc_obj = old_template_configs[tck]
                new_tc_obj = desired_template_configs[tck]
                if old_tc_obj.checksum != new_tc_obj["checksum"]:
                    template_id, ctype, cname, step_id, order = tck
                    filter_data = {"template_id": template_id, "name": cname, "type": ctype, "step_id": step_id}
                    to_update.append(
                        {
                            "type": "template_config",
                            "filter": filter_data,
                            "data": {"data": new_tc_obj["data"], "checksum": new_tc_obj["checksum"]},
                        }
                    )

            for tck in old_tc_keys - new_tc_keys:
                template_id, ctype, cname, step_id, order = tck
                filter_data = {"template_id": template_id, "name": cname, "type": ctype, "step_id": step_id}
                to_delete.append({"type": "template_config", "filter": filter_data})

            # APPLY CHANGES
            try:
                # A renamed setting is deleted after its value rows moved to the new id: the delete cascades them on the foreign-key engines
                migrated_setting_ids = {u["filter"]["setting_id"] for u in to_update if u["type"] in ("global_value", "service_setting")}
                deferred_setting_deletes = []

                def delete_setting(setting_filter: Dict[str, Any]) -> None:
                    # Explicit, so SQLite (no enforced foreign keys) leaves no orphan values behind either
                    for model in (Selects, Multiselects, Services_settings, Global_values, Template_settings):
                        session.query(model).filter_by(setting_id=setting_filter["id"]).delete()
                    session.query(Settings).filter_by(**setting_filter).delete()

                # Apply deletes
                for delete in to_delete:
                    t = delete["type"]
                    if t == "setting":
                        if delete["filter"]["id"] in migrated_setting_ids:
                            deferred_setting_deletes.append(delete["filter"])
                        else:
                            delete_setting(delete["filter"])
                    elif t == "global_value":
                        session.query(Global_values).filter_by(**delete["filter"]).delete()
                    elif t == "service_setting":
                        session.query(Services_settings).filter_by(**delete["filter"]).delete()
                    elif t == "job":
                        session.query(Jobs).filter_by(**delete["filter"]).delete()
                    elif t == "job_cache":
                        session.query(Jobs_cache).filter_by(**delete["filter"]).delete()
                    elif t == "job_run":
                        session.query(Jobs_runs).filter_by(**delete["filter"]).delete()
                    elif t == "plugin_page":
                        session.query(Plugin_pages).filter_by(**delete["filter"]).delete()
                    elif t == "cli_command":
                        session.query(Bw_cli_commands).filter_by(**delete["filter"]).delete()
                    elif t == "template":
                        session.query(Templates).filter_by(**delete["filter"]).delete()
                    elif t == "template_step":
                        session.query(Template_steps).filter_by(**delete["filter"]).delete()
                    elif t == "template_setting":
                        session.query(Template_settings).filter_by(**delete["filter"]).delete()
                    elif t == "template_config":
                        session.query(Template_custom_configs).filter_by(**delete["filter"]).delete()
                    elif t == "select":
                        session.query(Selects).filter_by(**delete["filter"]).delete()
                    elif t == "multiselect":
                        session.query(Multiselects).filter_by(**delete["filter"]).delete()
                    elif t == "plugin":
                        session.query(Plugins).filter_by(**delete["filter"]).delete()

                # Insert parents before children to avoid FK errors on some DBs.
                to_put_by_type = {
                    "plugins": [],
                    "settings": [],
                    "selects": [],
                    "multiselects": [],
                    "templates": [],
                    "template_steps": [],
                    "template_settings": [],
                    "template_configs": [],
                    "jobs": [],
                    "plugin_pages": [],
                    "cli_commands": [],
                    "other": [],
                }

                for item in to_put:
                    if isinstance(item, Plugins):
                        to_put_by_type["plugins"].append(item)
                    elif isinstance(item, Settings):
                        to_put_by_type["settings"].append(item)
                    elif isinstance(item, Selects):
                        to_put_by_type["selects"].append(item)
                    elif isinstance(item, Multiselects):
                        to_put_by_type["multiselects"].append(item)
                    elif isinstance(item, Templates):
                        to_put_by_type["templates"].append(item)
                    elif isinstance(item, Template_steps):
                        to_put_by_type["template_steps"].append(item)
                    elif isinstance(item, Template_settings):
                        to_put_by_type["template_settings"].append(item)
                    elif isinstance(item, Template_custom_configs):
                        to_put_by_type["template_configs"].append(item)
                    elif isinstance(item, Jobs):
                        to_put_by_type["jobs"].append(item)
                    elif isinstance(item, Plugin_pages):
                        to_put_by_type["plugin_pages"].append(item)
                    elif isinstance(item, Bw_cli_commands):
                        to_put_by_type["cli_commands"].append(item)
                    else:
                        to_put_by_type["other"].append(item)

                if to_put_by_type["plugins"]:
                    session.add_all(to_put_by_type["plugins"])
                if to_put_by_type["settings"]:
                    session.add_all(to_put_by_type["settings"])
                if to_put_by_type["plugins"] or to_put_by_type["settings"]:
                    session.flush()

                if to_put_by_type["selects"]:
                    session.add_all(to_put_by_type["selects"])
                if to_put_by_type["multiselects"]:
                    session.add_all(to_put_by_type["multiselects"])

                if to_put_by_type["templates"]:
                    session.add_all(to_put_by_type["templates"])
                if to_put_by_type["template_steps"]:
                    session.add_all(to_put_by_type["template_steps"])
                if to_put_by_type["template_settings"]:
                    session.add_all(to_put_by_type["template_settings"])
                if to_put_by_type["template_configs"]:
                    session.add_all(to_put_by_type["template_configs"])

                if to_put_by_type["jobs"]:
                    session.add_all(to_put_by_type["jobs"])
                # One page per flush: MariaDB's INSERT ... RETURNING otherwise batches every page into one statement.
                for page in to_put_by_type["plugin_pages"]:
                    session.add(page)
                    session.flush()
                if to_put_by_type["cli_commands"]:
                    session.add_all(to_put_by_type["cli_commands"])
                if to_put_by_type["other"]:
                    session.add_all(to_put_by_type["other"])

                # Apply updates
                for update in to_update:
                    t = update["type"]
                    if t == "setting":
                        session.query(Settings).filter_by(**update["filter"]).update(update["data"])
                    elif t == "job":
                        session.query(Jobs).filter_by(**update["filter"]).update(update["data"])
                    elif t == "plugin_page":
                        session.query(Plugin_pages).filter_by(**update["filter"]).update(update["data"])
                    elif t == "cli_command":
                        session.query(Bw_cli_commands).filter_by(**update["filter"]).update(update["data"])
                    elif t == "template_step":
                        session.query(Template_steps).filter_by(**update["filter"]).update(update["data"])
                    elif t == "template_setting":
                        session.query(Template_settings).filter_by(**update["filter"]).update(update["data"])
                    elif t == "template_config":
                        session.query(Template_custom_configs).filter_by(**update["filter"]).update(update["data"])
                    elif t == "plugin":
                        session.query(Plugins).filter_by(**update["filter"]).update(update["data"])
                    elif t == "template":
                        session.query(Templates).filter_by(**update["filter"]).update(update["data"])
                    elif t == "global_value":
                        session.query(Global_values).filter_by(**update["filter"]).update(update["data"])
                    elif t == "service_setting":
                        session.query(Services_settings).filter_by(**update["filter"]).update(update["data"])

                for setting_filter in deferred_setting_deletes:
                    delete_setting(setting_filter)

                self._blob_sweep(session)
                session.commit()
            except SQLAlchemyError as e:
                self.logger.debug(format_exc())
                session.rollback()
                return False, str(e)

        # ? Check if all templates settings are valid
        with self._db_session() as session:
            for template_setting in session.query(Template_settings):
                success, err = self.is_valid_setting(
                    f"{template_setting.setting_id}_{template_setting.suffix}" if template_setting.suffix else template_setting.setting_id,
                    value=template_setting.default,
                    multisite=True,
                    session=session,
                )

                if not success:
                    self.logger.warning(
                        f'Template "{template_setting.template_id}"\'s Setting "{template_setting.setting_id}" isn\'t a valid template setting ({err}), deleting it'
                    )
                    session.query(Template_settings).filter_by(id=template_setting.id).delete()

            try:
                session.commit()
            except BaseException as e:
                return False, str(e)

        if not to_put and not to_update and not to_delete:
            return False, ""
        return True, ""

    @staticmethod
    def _duplicate_template_slots(slots: Dict[Any, Tuple[str, bool]]) -> set:
        """Return the slots a template adds at the location of a slot the operator declared, which NGINX would refuse.

        ``slots`` maps each slot that has a host to ``(url, from_template)``.
        """

        def location(url: str) -> Tuple[str, str]:  # as the location templates write it and NGINX compares it
            modifier, _, operand = url.partition(" ")
            if modifier not in ("~", "~*", "=", "^~"):
                modifier, operand = ("~" if url.startswith("^") or url.endswith("$") else ""), url
            if len(operand) >= 2 and operand[0] in "'\"" and operand[-1] == operand[0]:
                operand = operand[1:-1]
            return ("" if modifier == "^~" else modifier), operand

        declared = {location(url) for url, from_template in slots.values() if not from_template}
        return {slot for slot, (url, from_template) in slots.items() if from_template and location(url) in declared}

    def _warn_shared_server_names(self, config: Dict[str, Any]) -> None:
        """Warn when two services of the incoming config declare the same server name (nginx serves only the first)."""
        services = config.get("SERVER_NAME", "")
        if isinstance(services, str):
            services = services.split()
        owners: Dict[str, str] = {}
        for service in dict.fromkeys(s for s in services if s):
            names = config.get(f"{service}_SERVER_NAME") or service
            for name in dict.fromkeys(names.split() if isinstance(names, str) else names):
                owner = owners.setdefault(name, service)
                if owner != service:
                    self.logger.warning(f"Server name {name} is used by both services {owner} and {service}, nginx will only serve it for one of them")

    @staticmethod
    def _layer_over_stored_global_values(session, config: Dict[str, Any]) -> Dict[str, Any]:
        """Return ``config`` layered over the stored non-draft global rows of every method.

        A partial save sends only the keys it changes, yet each of them is decided against the whole
        global configuration: the active ``USE_TEMPLATE`` supplies the defaults, and the sibling members
        of a multiple setting decide whether a slot is anchored. Reading the rows here, in the save
        session, keeps that context current. The result is context for decisions only: ``save_config``
        writes just the posted keys, so a stored row that is not posted is never rewritten, re-owned,
        recreated or deleted by this save.
        """
        stored = {
            (f"{row.setting_id}_{row.suffix}" if row.suffix else row.setting_id): row.value
            for row in session.query(Global_values).with_entities(Global_values.setting_id, Global_values.suffix, Global_values.value).filter_by(is_draft=False)
            if row.value is not None
        }
        return stored | config

    def _read_global_rows_locked(self, session, rows: Set[Tuple[str, int]]) -> Dict[Tuple[str, int], Tuple[Optional[str], str, bool, Optional[str]]]:
        """Return ``(value, method, is_draft, file_name)`` of the given ``(setting_id, suffix)`` global rows (drafts included), locked until the transaction ends.

        What it guarantees: when this returns, no other writer can change or delete these rows before this
        transaction commits, and the rows returned are the committed ones of that moment. A slot decision
        is applied only if every input it read is unchanged under the lock: the caller compares these rows,
        the active template and its defaults, and the setting definitions with what it decided on, and
        applies nothing on a difference. Rows are locked in one statement
        ordered by key, so two saves never wait on each other in opposite order. SQLite has no row locks
        and ignores ``FOR UPDATE``: a write that matches no row takes its database-wide write lock first
        (before this read, so it also sees the latest commit).
        """
        keys = sorted(rows)
        if not keys:
            return {}
        if self.sql_engine.dialect.name == "sqlite":
            session.execute(db_update(Global_values).where(false()).values(value=Global_values.value))
        query = (
            session.query(
                Global_values.setting_id, Global_values.suffix, Global_values.value, Global_values.method, Global_values.is_draft, Global_values.file_name
            )
            .filter(tuple_(Global_values.setting_id, Global_values.suffix).in_(keys))
            .order_by(Global_values.setting_id, Global_values.suffix)
            .with_for_update()
        )
        return {(row.setting_id, row.suffix or 0): (row.value, row.method, bool(row.is_draft), row.file_name) for row in query}

    def _read_slot_context(
        self, session, template: str, lock: bool = False
    ) -> Tuple[Dict[str, Tuple[str, Optional[str]]], Dict[Tuple[str, int], Optional[str]]]:
        """Return the setting definitions (``id -> (default, multiple group)``) and the defaults ``template`` sets (``(setting_id, suffix) -> default``).

        Both feed every partial-save decision that compares a posted value with a default. ``lock`` takes row
        locks on the template's rows, so the caller can compare what it decided on with what is committed.
        """
        multiple = {s.id: (self._empty_if_none(s.default), s.multiple) for s in session.query(Settings.id, Settings.default, Settings.multiple).all()}
        defaults = {}
        if template:
            query = (
                session.query(Template_settings)
                .with_entities(Template_settings.setting_id, Template_settings.suffix, Template_settings.default)
                .filter_by(template_id=template)
                .order_by(Template_settings.setting_id, Template_settings.suffix)
            )
            for ts in query.with_for_update() if lock else query:
                defaults[(ts.setting_id, ts.suffix or 0)] = ts.default
        return multiple, defaults

    @staticmethod
    def _config_token_of(session) -> str:
        """Return a digest of every row a ui/api save may delete or rewrite: the services and the settings of the editable methods."""
        digest = sha256()
        for query in (
            session.query(Services.id, Services.method, Services.is_draft).filter(Services.method.in_(EDITABLE_METHODS)).order_by(Services.id),
            session.query(
                Services_settings.service_id,
                Services_settings.setting_id,
                Services_settings.suffix,
                Services_settings.value,
                Services_settings.file_name,
                Services_settings.method,
                Services_settings.is_draft,
            )
            .filter(Services_settings.method.in_(EDITABLE_METHODS))
            .order_by(Services_settings.service_id, Services_settings.setting_id, Services_settings.suffix),
            session.query(
                Global_values.setting_id,
                Global_values.suffix,
                Global_values.value,
                Global_values.file_name,
                Global_values.method,
                Global_values.is_draft,
            )
            .filter(Global_values.method.in_(EDITABLE_METHODS))
            .order_by(Global_values.setting_id, Global_values.suffix),
        ):
            for row in query:
                digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
            digest.update(b"\x00")
        return digest.hexdigest()

    def get_config_token(self) -> str:
        """Return the version of the configuration a ui/api caller is about to read.

        Read it BEFORE the snapshot the save is built from, and hand it to ``save_config(config_token=...)``: the
        save is refused when the stored configuration no longer matches it. A change committed between the token
        and the snapshot only makes the save refuse needlessly, never apply a stale one. The token covers the rows
        owned by ui, api and wizard (what such a save can delete or rewrite); scheduler, autoconf and manual rows,
        custom configs and the job cache do not move it.
        """
        with self._db_session() as session:
            return self._config_token_of(session)

    @staticmethod
    def _is_lock_conflict(error: BaseException) -> bool:
        """Tell a lock wait timeout or a deadlock (another writer holds the lock) from every other database error.

        MariaDB/MySQL 1205 and 1213, PostgreSQL SQLSTATE 55P03 and 40P01, SQLite "database is locked". A read-only
        primary or a lost connection is not one: those must reach ``_db_session`` to flip ``readonly`` and fall back.
        Only the driver error is read: ``str(error)`` of SQLAlchemy also holds the bound SQL values.
        """
        orig = getattr(error, "orig", None)
        args = getattr(orig, "args", None)
        return (
            (bool(args) and args[0] in (1205, 1213))
            or (getattr(orig, "pgcode", None) or getattr(orig, "sqlstate", None)) in ("55P03", "40P01")
            or (orig is not None and "database is locked" in str(orig))
        )

    def _lock_config_writes(self, session) -> bool:
        """Serialise the token check and the write of every save that carries a token or is partial, across processes and hosts.

        MariaDB, MySQL and PostgreSQL lock the metadata row until the transaction ends, and the locking read sees the
        latest commit. SQLite has no row lock: a write that matches no row takes its database-wide write lock, as
        ``_read_global_rows_locked`` does. Assumes the metadata row exists (else nothing is locked: return False) and
        that this transaction read nothing before (every ``_db_session`` block starts a fresh one).
        """
        if self.sql_engine.dialect.name == "sqlite":
            session.execute(db_update(Metadata).where(false()).values(id=Metadata.id))
            return True
        return session.query(Metadata.id).filter_by(id=1).with_for_update().first() is not None

    @_refuse_lock_conflicts
    def save_config(
        self,
        config: Dict[str, Any],
        method: str,
        changed: Optional[bool] = True,
        file_names: Optional[Dict[str, str]] = None,
        *,
        skip_service_management: bool = False,
        partial: bool = False,
        disable_cleanup: bool = False,
        explicit_keys: Optional[Set[str]] = None,
        draft_settings: Optional[Dict[str, Optional[bool]]] = None,
        retry_on_conflict: bool = True,
        rename: Optional[Tuple[str, str]] = None,
        custom_config_changes: Optional[List[Dict[str, Any]]] = None,
        config_token: Optional[str] = None,
        delete_autoconf_drafts: Optional[Set[str]] = None,
    ) -> Union[str, Set[str]]:
        """Save the config in the database.

        Args:
            delete_autoconf_drafts: Explicit draft autoconf services to remove alongside a guarded UI service deletion.
            config_token: The ``get_config_token()`` read before the snapshot ``config`` was built from. When given,
                          the save takes the write lock first and returns ``STALE_CONFIG_MESSAGE`` without writing
                          anything if the ui/api-owned rows changed since: a snapshot older than the stored
                          configuration would delete a service created in between, with its custom configs and
                          job cache, and revert what another save changed. Callers that send a deliberate
                          full replacement (scheduler, autoconf, bwcli, restores) pass none and are unaffected.
            skip_service_management: When True, the entire service-management block is
                                     skipped — service settings cleanup, the SERVER_NAME
                                     reconciliation that adds/draftifies/deletes Services
                                     rows, and the multisite per-service settings pass.
                                     Use this when the caller only intends to update
                                     global settings and must not touch any service rows.
                                     The historical name was ``global_only`` which was
                                     misleading: it does not restrict input to global
                                     settings, it only disables the service-management
                                     side-effects.
            partial: When True, ``config`` holds only the keys the caller changes, not the
                     whole configuration. The stored non-draft global rows are layered
                     under it as read-only context, so each key is decided with its template
                     and multiple-setting slot context, but only the keys in ``config`` are
                     ever written: global rows missing from it are kept, not deleted, and an
                     empty ``config`` saves nothing. Meant for global-only callers: pair it
                     with ``skip_service_management``.
                     It takes the same write lock as a save with a ``config_token``, without
                     comparing one, so it cannot interleave with such a save; a lock conflict
                     at any point returns the retryable "modified by another change" message.
            explicit_keys: Raw environment/variables keys explicitly declared by the
                           caller (e.g. Configurator.explicit_keys), service-prefixed
                           and suffixed forms included. For method "scheduler", a pass
                           may overwrite or delete-to-default a ui/api-owned row only
                           for keys in this set, and on a templated service every one
                           of them is stored. None or empty means the scheduler never
                           touches ui/api-owned rows (the incoming config is treated as
                           default-filled, not user-declared). For method "api", the
                           keys the client posted: a template named on a service is
                           selected on it, even when it equals the global one.
            draft_settings: Explicit raw-editor state changes keyed by the unprefixed
                             global setting id or the full ``<service>_<setting>`` key.
                             ``True``/``False`` updates the row state; ``None`` explicitly
                             deletes an existing draft row. A missing map preserves the
                             existing per-setting draft state.
            rename: Move a service and its dependent rows inside this save transaction.
            custom_config_changes: Optional custom config edits to apply in the same
                                   transaction as a rename.
            retry_on_conflict: Recompute and save once more when the flush hits a unique
                               violation because another writer inserted the same rows
                               between our read and our flush. Set False on the retry
                               itself so a genuine conflict cannot loop.
        """
        # The pass below pops as it goes (DATABASE_URI, then every `<service>_IS_DRAFT` marker),
        # so it drains whatever dict it is handed. Two things went wrong with that: the conflict
        # retry replayed the drained dict and published services the caller had marked as drafts,
        # and a caller that keeps its payload (autoconf hands over its long-lived config) saw it
        # come back short and read the difference as a configuration change on the next pass.
        # Drain a copy and leave the caller's dict, which is also what the retry replays. Shallow
        # on purpose: this carries every setting of every service, and only its own keys are ever
        # removed, never a value mutated in place.
        retry_config = config
        if delete_autoconf_drafts and (method != "ui" or config_token is None or partial or skip_service_management or "SERVER_NAME" not in config):
            return "Deleting drafted autoconf services requires a guarded UI service save"
        config = config.copy()
        draft_settings = {key: value for key, value in (draft_settings or {}).items() if isinstance(key, str) and (isinstance(value, bool) or value is None)}
        to_put = []
        to_update = []
        to_delete = []
        conflict = None
        changed_plugins = set()
        changed_services = False
        service_template_change = False
        nm_multiple = {}
        slot_candidates = []  # permitted deletes of a default member whose slot a sibling anchors, confirmed in the batch
        posted_values = {}  # (setting_id, suffix) -> value this save leaves active (None: a draft), where it writes the row
        seen_rows = {}  # (setting_id, suffix) -> stored row (or None) the per-key loop read, partial saves only
        decided_rows = set()  # (setting_id, suffix) rows the loop acted on: queued a delete or update, or skipped an insert as a default
        slot_reads = set()  # (group, suffix) slots whose anchor siblings a decision relied on

        db_config = {}
        if method == "autoconf":
            db_config = self.get_non_default_settings(with_drafts=True)

        normalized_file_names = {k: ("" if v is None else v.strip()) for k, v in (file_names or {}).items()}

        # A value that opens a PEM block and never closes it is a multi-line setting that lost
        # everything past its first line on the way through a variables file, never something an
        # operator declared. Saving it replaces a working certificate with its own header and
        # hands the setting to whichever method is writing, so drop those keys entirely and keep
        # what is already stored.
        truncated_pem_keys = {k for k, v in config.items() if isinstance(v, str) and "-----BEGIN" in v and "-----END" not in v}
        if truncated_pem_keys:
            self.logger.error(f"Ignoring truncated PEM value for {', '.join(sorted(truncated_pem_keys))}, keeping the stored one")
            config = {k: v for k, v in config.items() if k not in truncated_pem_keys}
            explicit_keys = {k for k in explicit_keys if k not in truncated_pem_keys} if explicit_keys else explicit_keys

        explicit_env_keys = frozenset(explicit_keys or ())
        protected_draft_setting_ids = frozenset({"SERVER_NAME", "MULTISITE", "IS_DRAFT", "USE_TEMPLATE", "DATABASE_URI"})

        def draft_state_for(full_key: str, setting_id: str) -> Optional[bool]:
            """Return an explicitly posted setting-draft state, excluding structural keys."""
            if setting_id in protected_draft_setting_ids:
                return None
            return draft_settings.get(full_key)

        def draft_state_is_posted(full_key: str, setting_id: str) -> bool:
            """Return whether a raw map explicitly addresses this non-structural key."""
            return setting_id not in protected_draft_setting_ids and full_key in draft_settings

        def scheduler_can_override(full_key: str, incoming_value: Any) -> bool:
            if full_key not in explicit_env_keys:
                return False
            # The Linux dummy variables.env ships "SERVER_NAME=" — an explicitly-declared
            # but EMPTY SERVER_NAME must not clobber a ui/api-owned service list.
            if full_key == "SERVER_NAME" and not str(incoming_value).strip():
                return False
            return True

        def get_setting_file_name(setting_type: str, original_key: str, value_changed: bool, current_file_name: str = "") -> Tuple[Optional[str], bool]:
            if setting_type != "file":
                return None, False

            if original_key in normalized_file_names:
                file_name = normalized_file_names[original_key]
                return file_name or None, file_name != current_file_name

            # If value was edited without a file name metadata, clear stale file references.
            if value_changed and current_file_name:
                return None, True

            return None, False

        def is_default_value(val: str, key: str, setting: dict, template_default: Optional[str] = None, suffix: int = 0, is_global: bool = False) -> bool:
            """
            Determines whether the provided value is considered the default value.
            This function checks the value 'val' against an expected default based on several conditions:
            1. If a 'template_default' is provided (i.e., not None), then the expected default is
                this template value, and the function returns True only if 'val' exactly matches it.
            2. If 'template_default' is None:
                - If the configuration key 'key' is not present in both 'config' and 'db_config',
                  then the expected default is defined by setting["default"].
                - Otherwise, the expected default should be one of the values associated with 'key'
                  in either 'config' or 'db_config'.
            """
            if template_default is not None:
                return val == template_default

            if (is_global and not suffix) or (key not in config and key not in db_config):
                return val == setting["default"]

            if is_global:
                return False

            # Acceptable values are the ones from either config or db_config.
            return val in (config.get(key), db_config.get(key)) if not suffix else val in (config.get(f"{key}_{suffix}"), db_config.get(f"{key}_{suffix}"))

        def check_value(key: str, value: str, setting: dict, template_default: Optional[str], suffix: int, is_global: bool = False) -> bool:
            """
            Determine if a configuration value should be considered default.

            Immediately returns False for the key "SERVER_NAME". For non-suffix values, if a template default
            is provided, the value must match it; otherwise, the value must satisfy is_default_value using the
            original key. For suffix values, if the base value (using key) is not default, the check passes;
            otherwise, the suffix value must also be default (using original_key).
            """
            if key == "SERVER_NAME":
                return False

            return is_default_value(value, key, setting, template_default, suffix, is_global)

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            if config_token is not None or partial:
                # Lock first, then compare: a save that committed while this one waited for the lock is seen. Nothing
                # is read or written before this point, so refusing here leaves no partial effect behind. A partial
                # save carries no token (it writes only the keys it posts) but takes the same lock, so a tokened save
                # that already passed its compare cannot write its older snapshot back over the keys it patches.
                try:
                    locked = self._lock_config_writes(session)
                    current_token = self._config_token_of(session) if config_token is not None and locked else None
                except DatabaseError as e:
                    if not self._is_lock_conflict(e):
                        raise  # read-only primary, lost connection ...: `_db_session` handles them as for any failed write
                    session.rollback()  # lock wait timeout or deadlock: another save holds the lock
                    return _lock_refusal(e)
                if config_token is not None:
                    if not locked:
                        session.rollback()
                        return "The configuration was being modified by another change, nothing was saved (the metadata are not set yet). Try again"
                    if current_token != config_token:
                        session.rollback()
                        return STALE_CONFIG_MESSAGE

            # Under a partial save ``config`` becomes the merged context (stored rows + posted keys):
            # it only feeds decisions (active template, anchored slots). Every write goes through
            # ``posted_keys``, so a stored row that was not posted is never read as a value to write.
            posted_keys = None
            if partial:
                if not (config or draft_settings or rename or custom_config_changes):
                    return changed_plugins
                posted_keys = frozenset(config)
                config = self._layer_over_stored_global_values(session, config)

            # ``X`` and ``X_0`` of a multiple setting name one row: collapsed here, ``_0`` wins and the rest of the save sees ``X`` alone.
            zeros = {key for mapping in (config, draft_settings, normalized_file_names) for key in mapping if key.endswith("_0")}
            if zeros:
                multiple = [setting.id for setting in session.query(Settings.id).filter(Settings.multiple.isnot(None))]
                zeros = {zero for zero in zeros if any(zero[:-2] == setting_id or zero[:-2].endswith(f"_{setting_id}") for setting_id in multiple)}
            for zero in zeros:
                base = zero[:-2]
                for mapping in (draft_settings, normalized_file_names):
                    if zero in mapping:
                        mapping[base] = mapping.pop(zero)
                if zero not in config:
                    continue
                inherited = config.get(base)
                config[base] = config.pop(zero)
                explicit_env_keys = explicit_env_keys | {base} if zero in explicit_env_keys else explicit_env_keys - {base}
                if posted_keys is not None and zero in posted_keys:
                    posted_keys = posted_keys - {zero} | {base}
                if method == "autoconf":
                    continue  # autoconf sends declarations only, never copies
                # The Configurator copied the global ``X`` to each service that declares none: those copies follow.
                for copy in (f"{server}_{base}" for server in config.get("SERVER_NAME", "").split()):
                    if inherited is not None and config.get(copy) == inherited and copy not in explicit_env_keys and f"{copy}_0" not in zeros:
                        config[copy] = config[base]

            if rename:
                try:
                    rename_error = self._rename_service_rows(session, *rename)
                except BaseException as e:
                    session.rollback()
                    return _lock_refusal(e) if (config_token is not None or partial) and self._is_lock_conflict(e) else str(e)
                if rename_error:
                    return rename_error

            if custom_config_changes:
                if not rename:
                    return "Custom config changes require a service rename"

                for change in custom_config_changes:
                    config_type = str(change["type"]).strip().replace("-", "_").lower()
                    name = str(change["name"])
                    service_id = rename[1]
                    custom_config = session.query(Custom_configs).filter_by(service_id=service_id, type=config_type, name=name).first()
                    config_data = change["config"]
                    data = config_data["data"].encode("utf-8") if isinstance(config_data["data"], str) else config_data["data"]
                    checksum = config_data.get("checksum") or bytes_hash(data, algorithm="sha256")
                    if custom_config is None:
                        session.add(
                            Custom_configs(
                                service_id=service_id,
                                type=config_type,
                                name=name,
                                data=data,
                                checksum=checksum,
                                method=config_data["method"],
                                is_draft=bool(config_data.get("is_draft", False)),
                            )
                        )
                    else:
                        custom_config.data = data
                        custom_config.checksum = checksum
                        custom_config.method = config_data["method"]
                        custom_config.is_draft = bool(config_data.get("is_draft", False))

            def aborted_save():
                # A data-loss guard below returns the changed set without committing, and the
                # session teardown rolls the flushed rename back: report that as an error instead of
                # a success-shaped result when a rename was requested.
                if rename:
                    return f"Configuration save aborted, service {rename[0]} was not renamed"
                if delete_autoconf_drafts:
                    return "Configuration save aborted, no services were deleted"
                return changed_plugins

            self.logger.debug(f"Saving config for method {method}")

            if method not in ("ui", "api") and not skip_service_management:
                self._warn_shared_server_names(config)

            # When the autoconf disable_cleanup flag is on, precompute the set of existing
            # autoconf services missing from the incoming SERVER_NAME so the services_settings
            # cleanup pass below leaves their rows in place (the service itself will be flipped
            # to is_draft=True further down instead of being deleted).
            drafted_service_ids: Set[str] = set()
            if disable_cleanup and method == "autoconf" and not skip_service_management:
                server_name_value = config.get("SERVER_NAME", "")
                if isinstance(server_name_value, str):
                    incoming_service_ids = {s for s in server_name_value.strip().split() if s}
                elif isinstance(server_name_value, list):
                    incoming_service_ids = {s for s in server_name_value if s}
                else:
                    incoming_service_ids = set()
                existing_autoconf_services = session.query(Services.id).filter_by(method="autoconf").all()
                drafted_service_ids = {row.id for row in existing_autoconf_services if row.id not in incoming_service_ids}

            # A scheduler that starts before the files of a plugin it keeps in the database are restored (a stateless pod) saves a
            # config without that plugin's keys: the Configurator drops its variables as unknown and default-fills nothing for it.
            # That is not the operator removing them, so the values the scheduler stored for those settings stay. Once the files
            # are back the keys are known again and a removed variable is pruned as usual.
            unrestored_setting_ids: Set[str] = set()
            if method == "scheduler":
                unrestored_setting_ids = {
                    setting.id for setting in session.query(Settings.id).join(Plugins, Settings.plugin_id == Plugins.id).filter(Plugins.method != "manual")
                } - set(config)

            self.logger.debug(f"Cleaning up {method} old global settings")
            # Collect global settings to delete
            global_settings_to_delete = []
            global_method_total = 0
            cleanup_methods = EDITABLE_METHODS if method in EDITABLE_METHODS else {method}
            for db_global_config in [] if partial else session.query(Global_values).filter(Global_values.method.in_(cleanup_methods)).all():
                if db_global_config.setting_id in unrestored_setting_ids:
                    continue
                key = db_global_config.setting_id
                if db_global_config.suffix:
                    key = f"{key}_{db_global_config.suffix}"

                # Draft rows are retained across normal effective-config saves. An explicit
                # state map is also a declaration that the row is being handled below, so the
                # cleanup pass must not delete it before that state update is applied.
                if db_global_config.is_draft or key in draft_settings:
                    continue
                global_method_total += 1

                try:
                    # Check if the setting should be deleted based on key presence
                    should_delete = key not in config and (db_global_config.suffix or f"{key}_0" not in config)

                    if should_delete:
                        global_settings_to_delete.append(db_global_config)
                        # Get plugin ID with safer query and null checking
                        plugin_query = session.query(Settings).with_entities(Settings.plugin_id).filter_by(id=db_global_config.setting_id).first()
                        if plugin_query:
                            plugin_id = plugin_query.plugin_id
                            if plugin_id:
                                changed_plugins.add(plugin_id)

                        # Handle special SERVER_NAME case
                        if key == "SERVER_NAME":
                            changed_services = True
                except Exception as e:
                    self.logger.warning(f"Error processing global config {db_global_config.setting_id}: {e}")
                    continue

            # Data-loss guard (mirror of the SERVER_NAME guard below): refuse the cleanup pass
            # when it would wipe every single existing global value for this method. A 100% wipe
            # is almost always a transient state issue — an empty or partially-loaded variables.env
            # at scheduler startup, a race with the plugin download jobs, or a caller that forgot
            # to include the current config in its payload — rather than a legitimate intent to
            # purge everything. Callers that really want to clear all scheduler-method globals
            # can do so explicitly by deleting individual rows or using the admin API.
            if method == "scheduler" and global_method_total > 0 and len(global_settings_to_delete) == global_method_total:
                self.logger.warning(
                    f"Refusing to delete all {global_method_total} scheduler-method global setting(s) via "
                    f"save_config — the incoming config would wipe every existing row for method {method!r}. "
                    f"This almost always indicates a transient variables.env or environment race at scheduler "
                    f"startup. Aborting save_config to prevent data loss."
                )
                return aborted_save()

            self.logger.debug(f"Cleaning up {method} old services settings")
            # Collect service settings to delete (skip entirely when skip_service_management to avoid deleting service settings)
            service_settings_to_delete = []
            # Track per-service totals so we can detect would-wipe-the-whole-service deletions below.
            service_method_total: Dict[str, int] = defaultdict(int)
            service_method_to_delete: Dict[str, int] = defaultdict(int)
            for db_service_config in (
                [] if skip_service_management else session.query(Services_settings).filter(Services_settings.method.in_(cleanup_methods)).all()
            ):
                # Preserve settings of services about to be drafted by the autoconf disable_cleanup path
                # so they can be re-published when the orchestration object returns.
                if db_service_config.service_id in drafted_service_ids or db_service_config.setting_id in unrestored_setting_ids:
                    continue
                key = f"{db_service_config.service_id}_{db_service_config.setting_id}"
                if db_service_config.suffix:
                    key = f"{key}_{db_service_config.suffix}"

                # See the global cleanup guard above: a stored setting draft must survive a
                # default-filled round-trip, while a map entry is handled explicitly later.
                if db_service_config.is_draft or key in draft_settings:
                    continue
                service_method_total[db_service_config.service_id] += 1

                try:
                    # Check if the setting should be deleted based on key presence
                    should_delete = key not in config and (db_service_config.suffix or f"{key}_0" not in config)

                    if should_delete:
                        service_settings_to_delete.append(db_service_config)
                        service_method_to_delete[db_service_config.service_id] += 1
                        # Get plugin ID with safer query and null checking
                        plugin_query = session.query(Settings).with_entities(Settings.plugin_id).filter_by(id=db_service_config.setting_id).first()
                        if plugin_query:
                            plugin_id = plugin_query.plugin_id
                            if plugin_id:
                                changed_plugins.add(plugin_id)

                        # Handle special SERVER_NAME case
                        if key in ("SERVER_NAME", f"{db_service_config.service_id}_SERVER_NAME"):
                            changed_services = True
                        elif key in ("USE_TEMPLATE", f"{db_service_config.service_id}_USE_TEMPLATE"):
                            service_template_change = True
                except Exception as e:
                    self.logger.warning(f"Error processing service config {db_service_config.setting_id}: {e}")
                    continue

            # Data-loss guard (mirror of the scheduler global guard above): refuse the cleanup
            # when a ui/api save_config would wipe every method-owned row of an existing service
            # while the service itself is still listed in SERVER_NAME. A 100% wipe with the
            # service still alive almost always means the caller submitted an incomplete config
            # (Advanced-mode form post missing keys, JS form rebuild race, plugin tab that failed
            # to render). Genuine service deletion drops the id from SERVER_NAME and flows
            # through the removal path further down, so this guard never blocks legitimate deletes.
            if method in ("ui", "api") and service_method_to_delete and not skip_service_management:
                incoming_server_name = config.get("SERVER_NAME", "")
                if isinstance(incoming_server_name, str):
                    incoming_service_ids = {s for s in incoming_server_name.strip().split() if s}
                elif isinstance(incoming_server_name, list):
                    incoming_service_ids = {s for s in incoming_server_name if s}
                else:
                    incoming_service_ids = set()

                refused_service_ids = sorted(
                    sid
                    for sid, total in service_method_total.items()
                    if total > 0 and service_method_to_delete.get(sid, 0) == total and sid in incoming_service_ids
                )
                if refused_service_ids:
                    self.logger.warning(
                        f"Refusing save_config: incoming method={method!r} payload would wipe every "
                        f"{method}-method setting row for service(s) {refused_service_ids} while the "
                        f"service(s) are still present in SERVER_NAME. This indicates the caller "
                        f"submitted an incomplete config (e.g. an Advanced-mode form post missing keys). "
                        f"Aborting save_config to prevent data loss."
                    )
                    return aborted_save()

            if config:
                config.pop("DATABASE_URI", None)

                template = config.get("USE_TEMPLATE", "")

                if not skip_service_management:
                    self.logger.debug("Checking if the services have changed")
                    db_services = session.query(Services).with_entities(Services.id, Services.method, Services.is_draft).all()
                    db_ids: Dict[str, dict] = {service.id: {"method": service.method, "is_draft": service.is_draft} for service in db_services}
                    missing_ids = []
                    services = config.get("SERVER_NAME", [])

                    if isinstance(services, str):
                        services = services.strip().split()

                    services = [service for service in services if service]  # Clean up empty strings

                    if delete_autoconf_drafts:
                        # Autoconf rows are outside the UI snapshot token. Lock their current state through deletion.
                        drafts = session.query(Services.id).filter(Services.id.in_(delete_autoconf_drafts)).filter_by(method="autoconf", is_draft=True)
                        if {row.id for row in drafts.with_for_update()} != delete_autoconf_drafts or not delete_autoconf_drafts.isdisjoint(services):
                            return STALE_CONFIG_MESSAGE

                    # Only meaningful for the autoconf method.
                    disable_cleanup = disable_cleanup and method == "autoconf"

                    if db_services:
                        # Guard: if an empty services list is received but DB has services for this method,
                        # abort the entire save_config to prevent catastrophic data loss.
                        # For autoconf: only guard when existing DB services were created by a *different*
                        # method (ui/api/manual). If every existing service was itself created by autoconf,
                        # an empty SERVER_NAME is a legitimate "all ingresses removed" signal and clearing
                        # those services is the correct behaviour. Without this relaxation, tearing down
                        # the last Ingress and re-applying a new one gets stuck with stale services in the DB.
                        # For other methods: protects against callers that omit SERVER_NAME entirely
                        # (e.g. a global-only config update that forgot to set skip_service_management=True).
                        method_services = [s for s in db_services if s.method == method or (s.method in ("ui", "api") and method in ("ui", "api"))]
                        if not services and method_services and (method == "autoconf" or "SERVER_NAME" not in config):
                            if method == "autoconf":
                                foreign_services = [s for s in db_services if s.method not in ("autoconf", "scheduler")]
                                if not foreign_services:
                                    self.logger.debug(
                                        f"Received empty SERVER_NAME for autoconf and all {len(method_services)} existing service(s) are autoconf-owned; "
                                        "proceeding with removal"
                                    )
                                    missing_ids = [service.id for service in method_services]
                                else:
                                    self.logger.warning(
                                        f"Received empty SERVER_NAME for method 'autoconf' but database has {len(foreign_services)} non-autoconf service(s), "
                                        "skipping entire config save to prevent data loss"
                                    )
                                    return aborted_save()
                            else:
                                self.logger.warning(
                                    f"Received empty SERVER_NAME for method '{method}' but database has {len(method_services)} existing service(s), "
                                    "skipping entire config save to prevent data loss"
                                )
                                return aborted_save()
                        else:
                            missing_ids = [
                                service.id
                                for service in db_services
                                if (service.method == method or (service.method in ("ui", "api") and method in ("ui", "api"))) and service.id not in services
                            ]
                            if delete_autoconf_drafts:
                                missing_ids.extend(delete_autoconf_drafts)

                        if missing_ids:
                            # When AUTOCONF_DISABLE_CLEANUP is on, convert removed autoconf services to draft
                            # instead of hard-deleting them so that settings / custom configs / job caches
                            # survive and the service can be republished by bringing the orchestration object
                            # back. Services owned by other methods (shouldn't happen when method=autoconf but
                            # kept defensively) still follow the legacy cascade-delete path.
                            draftable_ids = [sid for sid in missing_ids if db_ids.get(sid, {}).get("method") == "autoconf"] if disable_cleanup else []
                            hard_delete_ids = [sid for sid in missing_ids if sid not in draftable_ids]

                            if draftable_ids:
                                self.logger.debug(f"Converting {len(draftable_ids)} autoconf services to draft instead of deleting them")
                                session.query(Services).filter(Services.id.in_(draftable_ids)).update(
                                    {Services.is_draft: True, Services.last_update: datetime.now().astimezone()},
                                    synchronize_session=False,
                                )
                                session.query(Custom_configs).filter(Custom_configs.service_id.in_(draftable_ids)).update(
                                    {Custom_configs.is_draft: True}, synchronize_session=False
                                )
                                session.query(Metadata).filter_by(id=1).update(
                                    {Metadata.custom_configs_changed: True, Metadata.last_custom_configs_change: datetime.now().astimezone()}
                                )
                                changed_services = True
                                if any(config.get(f"{sid}_USE_TEMPLATE", "") for sid in draftable_ids):
                                    service_template_change = True

                            if hard_delete_ids:
                                self.logger.debug(f"Removing {len(hard_delete_ids)} services that are no longer in the list")
                                # Their settings are bulk-deleted below; deleting the loaded objects later can
                                # delete new rows when SQLite reuses the freed integer primary keys.
                                service_settings_to_delete = [row for row in service_settings_to_delete if row.service_id not in hard_delete_ids]
                                # Remove services that are no longer in the list
                                session.query(Services).filter(Services.id.in_(hard_delete_ids)).delete(synchronize_session=False)
                                session.query(Services_settings).filter(Services_settings.service_id.in_(hard_delete_ids)).delete(synchronize_session=False)
                                session.query(Custom_configs).filter(Custom_configs.service_id.in_(hard_delete_ids)).delete(synchronize_session=False)
                                session.query(Jobs_cache).filter(Jobs_cache.service_id.in_(hard_delete_ids)).delete(synchronize_session=False)
                                self._blob_sweep(session)
                                session.query(Metadata).filter_by(id=1).update(
                                    {Metadata.custom_configs_changed: True, Metadata.last_custom_configs_change: datetime.now().astimezone()}
                                )
                                changed_services = True
                                if any(config.get(f"{sid}_USE_TEMPLATE", "") for sid in hard_delete_ids):
                                    service_template_change = True

                    self.logger.debug("Checking if the drafts have changed")
                    drafts = {service for service in services if config.pop(f"{service}_IS_DRAFT", "no") == "yes"}
                    db_drafts = {service.id for service in db_services if service.is_draft}

                    if db_drafts:
                        missing_drafts = [
                            service.id
                            for service in db_services
                            if (service.method == method or (service.method in ("ui", "api") and method in ("ui", "api")))
                            and service.id not in drafts
                            and service.id not in missing_ids
                        ]

                        if missing_drafts:
                            self.logger.debug(f"Removing {len(missing_drafts)} drafts that are no longer in the list")
                            # Update services to remove draft status
                            session.query(Services).filter(Services.id.in_(missing_drafts)).update({Services.is_draft: False}, synchronize_session=False)
                            changed_services = True

                    for draft in drafts:
                        if draft not in db_drafts:
                            current_time = datetime.now().astimezone()
                            if draft not in db_ids:
                                self.logger.debug(f"Adding draft {draft}")
                                to_put.append(Services(id=draft, method=method, is_draft=True, creation_date=current_time, last_update=current_time))
                                db_ids[draft] = {"method": method, "is_draft": True}
                            elif db_ids[draft]["method"] == method or (db_ids[draft]["method"] in ("ui", "api") and method in ("ui", "api")):
                                self.logger.debug(f"Updating draft {draft}")
                                to_update.append({"model": Services, "filter": {"id": draft}, "values": {"is_draft": True, "last_update": current_time}})
                                changed_services = True

                if not skip_service_management and config.get("MULTISITE", "no") == "yes":
                    self.logger.debug("Checking if the multisite settings have changed")

                    service_configs = defaultdict(dict)
                    global_config = {}

                    services_set = set(services)
                    # Supplement with DB-resident, non-draft services so that
                    # multisite-prefixed keys for services created out-of-band
                    # (UI/API/autoconf) aren't mis-classified as global settings
                    # when the caller's SERVER_NAME payload hasn't yet been rebuilt
                    # to include them. Mirrors the DB-supplement done in
                    # Configurator.get_config() (with_drafts=False).
                    services_set.update(sid for sid, meta in db_ids.items() if not meta.get("is_draft"))

                    for key, value in config.items():
                        matched = False
                        underscore_pos = 0
                        while True:
                            underscore_pos = key.find("_", underscore_pos)
                            if underscore_pos == -1:
                                break
                            potential_service = key[:underscore_pos]
                            if potential_service in services_set:
                                stripped_key = key[underscore_pos + 1 :]  # noqa: E203
                                service_configs[potential_service][stripped_key] = value
                                matched = True
                                break
                            underscore_pos += 1
                        if not matched:
                            global_config[key] = value

                    # Collect necessary data before threading
                    settings_data = session.query(Settings.id, Settings.default, Settings.plugin_id, Settings.type, Settings.multiple).all()
                    settings_dict = {
                        s.id: {"default": self._empty_if_none(s.default), "plugin_id": s.plugin_id, "type": s.type, "multiple": s.multiple}
                        for s in settings_data
                    }

                    # Collect existing service settings
                    existing_service_settings = session.query(
                        Services_settings.service_id,
                        Services_settings.setting_id,
                        Services_settings.suffix,
                        Services_settings.value,
                        Services_settings.file_name,
                        Services_settings.method,
                        Services_settings.is_draft,
                    ).all()
                    existing_service_settings_dict = {
                        (s.service_id, s.setting_id, s.suffix or 0): {
                            "value": self._empty_if_none(s.value),
                            "file_name": self._empty_if_none(s.file_name),
                            "method": s.method,
                            "is_draft": bool(s.is_draft),
                        }
                        for s in existing_service_settings
                    }

                    # Collect template settings. NB: use a distinct loop variable — reusing `template` here would
                    # clobber the config's USE_TEMPLATE id (set above) with a row object, silently breaking the
                    # service-template fallback and every `templates.get(template, ...)` lookup below.
                    templates = {}
                    for template_row in (
                        session.query(Template_settings)
                        .with_entities(Template_settings.template_id, Template_settings.setting_id, Template_settings.suffix, Template_settings.default)
                        .order_by(Template_settings.order)
                    ):
                        if template_row.template_id not in templates:
                            templates[template_row.template_id] = {}
                        templates[template_row.template_id][(template_row.setting_id, template_row.suffix or 0)] = template_row.default

                    def compute_anchored_slots(cfg: Dict[str, str], cfg_template: str) -> set:
                        # A multiple-group slot (group, suffix>=1) is "anchored" when at least one of its members in
                        # the incoming config differs from its (template-or-plugin) default. get_config re-materialises
                        # EVERY member of a detected slot at its default, so the config round-trip re-ingests those
                        # default siblings; an anchored slot survives on its non-default member's row, so its default
                        # siblings are spurious material and may be dropped (persisting them locks the field in the UI).
                        # A slot with NO anchor is a user-declared all-default slot that must be kept, else it vanishes.
                        anchored = set()
                        for anchor_key, anchor_value in cfg.items():
                            anchor_suffix = 0
                            anchor_base = anchor_key
                            if self.SUFFIX_RX.search(anchor_base):
                                anchor_suffix = int(anchor_base.split("_")[-1])
                                anchor_base = anchor_base[: -len(str(anchor_suffix)) - 1]
                            if anchor_suffix == 0:
                                continue
                            anchor_setting = settings_dict.get(anchor_base)
                            if not anchor_setting or not anchor_setting.get("multiple"):
                                continue
                            anchor_default = templates.get(cfg_template, {}).get((anchor_base, anchor_suffix)) if cfg_template else None
                            if anchor_default is None:
                                anchor_default = anchor_setting["default"]
                            if anchor_value != anchor_default:
                                anchored.add((anchor_setting["multiple"], anchor_suffix))
                        return anchored

                    def compute_template_slots(cfg_template: str) -> set:
                        # A slot is ALSO kept alive by a template that defines ANY member at that suffix: get_config
                        # rebuilds such a slot from Template_settings with no row, so its default members must NOT be
                        # persisted (they would become spurious, field-locking rows). Keyed per (group, suffix) to also
                        # cover the partial-template case (a template's HOST_1 keeps its sibling TIMEOUT_1's slot alive).
                        slots = set()
                        for member_id, member_suffix in templates.get(cfg_template, {}):
                            if member_suffix and member_suffix > 0:
                                member_setting = settings_dict.get(member_id)
                                if member_setting and member_setting.get("multiple"):
                                    slots.add((member_setting["multiple"], member_suffix))
                        return slots

                    def slot_flags(setting: dict, suffix: int, value: str, template_setting_default: Optional[str], alive_slots: set) -> Tuple[bool, bool]:
                        # (is_spurious_default_sibling, is_anchorless_multiple_member) for a suffixed multiple member.
                        # alive_slots = slots kept alive by an anchor row OR a template definition.
                        #  - spurious   : a default-valued member of a KEPT-ALIVE slot -> drop it (stays editable; the
                        #                 slot survives via its anchor member or its template).
                        #  - anchorless : a member of a slot kept alive by NOTHING -> must be persisted even at its
                        #                 default, else the whole user-declared all-default slot would vanish.
                        group = setting.get("multiple")
                        if suffix <= 0 or group is None:
                            return False, False
                        slot_default = template_setting_default if template_setting_default is not None else setting["default"]
                        alive = (group, suffix) in alive_slots
                        return (value == slot_default and alive), (not alive)

                    service_rows = defaultdict(dict)
                    for (service_id, setting_id, row_suffix), row in existing_service_settings_dict.items():
                        if not row["is_draft"]:
                            service_rows[service_id][(setting_id, row_suffix)] = row
                    # A scheduler save declares the operator's keys: every other key is a copy Configurator expanded.
                    explicit_only = method == "scheduler" and explicit_keys is not None
                    removed_rows = {(row.service_id, row.setting_id, row.suffix or 0) for row in service_settings_to_delete}
                    globals_before: Dict[Tuple[str, int], str] = {}
                    globals_after: Dict[Tuple[str, int], str] = {}

                    def split_suffix(full_setting: str) -> Tuple[str, int]:
                        if not self.SUFFIX_RX.search(full_setting):
                            return full_setting, 0
                        base, suffix = full_setting.rsplit("_", 1)
                        return base, int(suffix)

                    def resolve(own: Optional[str], stored: Dict[Tuple[str, int], str], key: str, suffix: int) -> Tuple[str, bool]:
                        # What a service without a value of its own gets, by the precedence get_config reads with, and
                        # whether a template provides it. ``own`` is the template selected on the service, if any.
                        if own is not None and (key, suffix) in templates.get(own, {}):
                            return self._empty_if_none(templates[own][(key, suffix)]), True
                        if (key, suffix) in stored:
                            return stored[(key, suffix)], False
                        inherited_template = templates.get(stored.get(("USE_TEMPLATE", 0), ""), {}) if own is None else {}
                        if (key, suffix) in inherited_template:
                            return self._empty_if_none(inherited_template[(key, suffix)]), True
                        return settings_dict.get(key, {}).get("default", ""), False

                    def inherited_values(own: Optional[str], stored: Dict[Tuple[str, int], str], rows: Dict[Tuple[str, int], str]):
                        template_id = own if own is not None else stored.get(("USE_TEMPLATE", 0), "")

                        def value_of(key: str, suffix: int) -> str:
                            return rows[(key, suffix)] if (key, suffix) in rows else resolve(own, stored, key, suffix)[0]

                        slots = {}
                        for group in self.LOCATION_GROUPS:
                            host, url = f"{group}_HOST", f"{group}_URL"
                            served = value_of(f"USE_{group}", 0) == "yes"
                            for slot in {s for source in (rows, stored, templates.get(template_id, {})) for (k, s) in source if k == host}:
                                value, from_template = (rows[(host, slot)], False) if rows.get((host, slot)) else resolve(own, stored, host, slot)
                                if value and (from_template or served):
                                    slots[(group, slot)] = (value_of(url, slot), from_template)
                        dropped = {(f"{group}_HOST", slot) for group, slot in self._duplicate_template_slots(slots)}
                        return lambda key, suffix: "" if (key, suffix) in dropped else resolve(own, stored, key, suffix)[0]

                    def template_contract(server_name: str, service_config: Dict[str, str]):
                        """Return ``(inherited_value, is_default)`` for a service a template applies to, else None."""
                        stored = service_rows.get(server_name, {})

                        def locked(row: dict, full_key: str, value: str) -> bool:
                            return not self._methods_are_compatible(method, row["method"], allow_scheduler_override=scheduler_can_override(full_key, value))

                        # The template selected on the service, before and after this save (None: it inherits the global one).
                        full_key = f"{server_name}_USE_TEMPLATE"
                        row = stored.get(("USE_TEMPLATE", 0))
                        posted = service_config.get("USE_TEMPLATE")
                        own_before = row["value"] if row else None
                        if row and locked(row, full_key, posted):
                            own_after = own_before
                        elif posted is None:
                            own_after = None if (server_name, "USE_TEMPLATE", 0) in removed_rows else own_before
                        elif explicit_only:
                            own_after = posted if full_key in explicit_env_keys else None
                        # A template named by an API client, or picked in the UI over the service's stored choice, is selected on it.
                        elif posted == own_before or posted and (method == "autoconf" or full_key in explicit_env_keys or method == "ui" and row is not None):
                            own_after = posted
                        else:
                            inherited = [globals_after.get(("USE_TEMPLATE", 0), "")]
                            if method in EDITABLE_METHODS and row is None:
                                inherited.append(globals_before.get(("USE_TEMPLATE", 0), ""))
                            own_after = None if posted in inherited else posted

                        if not (own_before or own_after or globals_before.get(("USE_TEMPLATE", 0)) or globals_after.get(("USE_TEMPLATE", 0))):
                            return None

                        rows_before = {setting: row["value"] for setting, row in stored.items()}
                        rows_after = {
                            (key, suffix): row["value"]
                            for (key, suffix), row in stored.items()
                            if (server_name, key, suffix) not in removed_rows
                            and not (
                                explicit_only
                                and row["method"] == "scheduler"
                                and f"{server_name}_{key}" + (f"_{suffix}" if suffix else "") not in explicit_env_keys
                            )
                        }
                        for original_key, value in service_config.items():
                            key, suffix = split_suffix(original_key)
                            if key not in self.LOCATION_SETTINGS:
                                continue
                            full_key = f"{server_name}_{original_key}"
                            row = stored.get((key, suffix))
                            if row and locked(row, full_key, value):
                                continue
                            if explicit_only:
                                declared = full_key in explicit_env_keys
                            else:
                                declared = value != resolve(own_after, globals_after, key, suffix)[0] and not (
                                    method in ("ui", "wizard")
                                    and row is None
                                    and own_before == own_after
                                    and value == resolve(own_before, globals_before, key, suffix)[0]
                                )
                            if declared:
                                rows_after[(key, suffix)] = value
                            elif row and value != row["value"]:
                                rows_after.pop((key, suffix), None)

                        before = inherited_values(own_before, globals_before, rows_before)
                        after = inherited_values(own_after, globals_after, rows_after)

                        def is_default(full_key: str, key: str, suffix: int, value: str) -> bool:
                            if key == "SERVER_NAME":
                                return False
                            if isinstance(value, _InheritedValue):
                                return True
                            # What the operator declared (environment variable, autoconf label) stays, whatever it equals today.
                            if explicit_only:
                                return full_key not in explicit_env_keys
                            # Naming the global template on a service selects it there, where it beats the global values.
                            if method == "autoconf" or key == "USE_TEMPLATE" and value and value == own_after:
                                return False
                            if value == after(key, suffix):
                                return True
                            # The Web UI posts every service's current values: one it already had without a row is not new.
                            # On a template change its form still carries the inherited global values, but no template value.
                            return (
                                method in ("ui", "wizard")
                                and (server_name, key, suffix) not in existing_service_settings_dict
                                and value == before(key, suffix)
                                and (own_before == own_after or (key, suffix) in globals_before and not resolve(own_before, globals_before, key, suffix)[1])
                            )

                        return after, is_default

                    def process_service(server_name: str, service_config: Dict[str, str], db_ids: Dict[str, dict]):
                        local_to_put = []
                        local_to_update = []
                        local_to_delete = []
                        local_changed_plugins = set()
                        local_changed_services = False
                        local_service_template_change = False

                        service_template = service_config.get("USE_TEMPLATE", template)
                        alive_slots = compute_anchored_slots(service_config, service_template) | compute_template_slots(service_template)
                        contract = template_contract(server_name, service_config)

                        for original_key, value in service_config.items():
                            suffix = 0
                            key = deepcopy(original_key)
                            if self.SUFFIX_RX.search(key):
                                suffix = int(key.split("_")[-1])
                                key = key[: -len(str(suffix)) - 1]

                            setting = settings_dict.get(key)
                            if not setting:
                                self.logger.debug(f"Setting {key} does not exist")
                                continue

                            if server_name not in db_ids:
                                self.logger.debug(f"Adding service {server_name}")
                                current_time = datetime.now().astimezone()
                                local_to_put.append(
                                    Services(
                                        id=server_name, method=method, is_draft=server_name in drafts, creation_date=current_time, last_update=current_time
                                    )
                                )
                                db_ids[server_name] = {"method": method, "is_draft": server_name in drafts}
                                if server_name not in drafts:
                                    local_changed_services = True

                            service_setting = existing_service_settings_dict.get((server_name, key, suffix))
                            full_key = f"{server_name}_{original_key}"
                            draft_state_posted = draft_state_is_posted(full_key, key)
                            explicit_draft_state = draft_state_for(full_key, key)

                            # ``None`` is an explicit raw-editor deletion. It may remove only
                            # an already-drafted row owned by a compatible method; it must not
                            # create a row or turn an effective value into a draft.
                            if draft_state_posted and explicit_draft_state is None:
                                if (
                                    service_setting
                                    and service_setting["is_draft"]
                                    and self._methods_are_compatible(
                                        method,
                                        service_setting["method"],
                                        allow_scheduler_override=scheduler_can_override(full_key, value),
                                    )
                                ):
                                    local_to_delete.append(
                                        {"model": Services_settings, "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix}}
                                    )
                                    local_changed_plugins.add(setting["plugin_id"])
                                continue

                            # Effective-config callers receive the stored value through the
                            # normal fallback path. Keep an existing setting draft completely
                            # opaque to those callers; only the raw editor's explicit map may
                            # activate, deactivate, or rewrite it.
                            if service_setting and service_setting["is_draft"] and explicit_draft_state is None:
                                continue

                            desired_is_draft = (
                                explicit_draft_state if explicit_draft_state is not None else bool(service_setting and service_setting["is_draft"])
                            )
                            current_file_name = service_setting["file_name"] if service_setting else ""
                            value_changed = bool(service_setting and service_setting["value"] != value)
                            method_can_update = bool(
                                service_setting
                                and self._methods_are_compatible(
                                    method,
                                    service_setting["method"],
                                    allow_scheduler_override=scheduler_can_override(full_key, value),
                                )
                            )
                            should_update_value = (value_changed and method_can_update) or (
                                bool(service_setting) and method == "autoconf" and service_setting["method"] != "autoconf"
                            )
                            state_changed = bool(
                                service_setting and explicit_draft_state is not None and desired_is_draft != service_setting["is_draft"] and method_can_update
                            )
                            target_file_name, file_name_changed = get_setting_file_name(setting["type"], original_key, value_changed, current_file_name)

                            template_setting_default = None
                            if service_template:
                                template_setting_default = templates.get(service_template, {}).get((key, suffix))
                                local_service_template_change = True

                            is_spurious_default_sibling, is_anchorless_multiple_member = slot_flags(
                                setting, suffix, value, contract[0](key, suffix) if contract else template_setting_default, alive_slots
                            )
                            is_default = (
                                contract[1](full_key, key, suffix, value) if contract else check_value(key, value, setting, template_setting_default, suffix)
                            )
                            if contract and (method == "autoconf" or explicit_only and full_key in explicit_env_keys):
                                is_spurious_default_sibling = False  # declared, not round-trip material
                            # A default sibling of a kept-alive slot (anchor row or template) is spurious round-trip
                            # material: drop it (and clean any stale row) so the field stays editable; the slot survives.
                            if is_spurious_default_sibling and not desired_is_draft:
                                if service_setting and self._methods_are_compatible(
                                    method, service_setting["method"], allow_scheduler_override=scheduler_can_override(full_key, value)
                                ):
                                    self.logger.debug(f"Removing spurious default multiple-group setting {key}_{suffix} for service {server_name}")
                                    local_to_delete.append(
                                        {"model": Services_settings, "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix}}
                                    )
                                    if value_changed:
                                        local_changed_plugins.add(setting["plugin_id"])
                                continue

                            # Determine if we need to add, update, or delete
                            if not service_setting:
                                # A member of an ANCHORLESS slot must be persisted even at its default value, otherwise
                                # the entire user-declared all-default slot would never materialise (vanish).
                                if is_default and not is_anchorless_multiple_member and not desired_is_draft:
                                    continue

                                self.logger.debug(f"Adding setting {key} for service {server_name}")
                                local_changed_plugins.add(setting["plugin_id"])
                                local_to_put.append(
                                    Services_settings(
                                        service_id=server_name,
                                        setting_id=key,
                                        value=str(value) if isinstance(value, _InheritedValue) else value,  # noqa: FURB123
                                        file_name=target_file_name if setting["type"] == "file" else None,
                                        suffix=suffix,
                                        method=method,
                                        is_draft=desired_is_draft,
                                    )
                                )
                                # Update Services.last_update
                                local_to_update.append(
                                    {"model": Services, "filter": {"id": server_name}, "values": {"last_update": datetime.now().astimezone()}}
                                )
                                if key == "SERVER_NAME":
                                    local_changed_services = True
                            elif should_update_value or file_name_changed or state_changed:
                                if should_update_value:
                                    local_changed_plugins.add(setting["plugin_id"])
                                if state_changed:
                                    local_changed_plugins.add(setting["plugin_id"])

                                # Editing a value down to its default removes the row (defaults are implicit) —
                                # EXCEPT for a member of an anchorless slot, where dropping the last rows would vanish
                                # the whole user-declared slot; there we persist the default value instead.
                                if (should_update_value or state_changed) and is_default and not is_anchorless_multiple_member and not desired_is_draft:
                                    self.logger.debug(f"Removing setting {key} for service {server_name}")
                                    local_to_delete.append(
                                        {"model": Services_settings, "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix}}
                                    )
                                    local_to_update.append(
                                        {"model": Services, "filter": {"id": server_name}, "values": {"last_update": datetime.now().astimezone()}}
                                    )
                                    continue

                                self.logger.debug(f"Updating setting {key} for service {server_name}")
                                persisted_is_draft = desired_is_draft if not draft_state_posted or method_can_update else service_setting["is_draft"]
                                setting_values = {"is_draft": persisted_is_draft}
                                if should_update_value:
                                    setting_values.update({"value": self._empty_if_none(value), "method": method})
                                if setting["type"] == "file" and method_can_update and (file_name_changed or value_changed):
                                    setting_values["file_name"] = target_file_name
                                local_to_update.extend(
                                    [
                                        {
                                            "model": Services_settings,
                                            "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix},
                                            "values": setting_values,
                                        },
                                        {"model": Services, "filter": {"id": server_name}, "values": {"last_update": datetime.now().astimezone()}},
                                    ]
                                )
                                if key == "SERVER_NAME":
                                    local_changed_services = True
                            elif (
                                contract
                                and explicit_only
                                and full_key not in explicit_env_keys
                                and key != "SERVER_NAME"
                                and not suffix
                                and service_setting["method"] == "scheduler"
                                and not desired_is_draft
                            ):
                                # A copy an earlier release stored, or a value the operator no longer declares: left in
                                # place it shadows what the service inherits and locks the field for the API and the UI.
                                self.logger.debug(f"Removing inherited setting {key} for service {server_name}")
                                local_changed_plugins.add(setting["plugin_id"])
                                local_to_delete.append({"model": Services_settings, "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix}})
                                local_to_update.append(
                                    {"model": Services, "filter": {"id": server_name}, "values": {"last_update": datetime.now().astimezone()}}
                                )

                        return local_to_put, local_to_update, local_to_delete, local_changed_plugins, local_changed_services, local_service_template_change

                    def process_global_settings(global_config: Dict[str, str]):
                        local_to_put = []
                        local_to_update = []
                        local_to_delete = []
                        local_changed_plugins = set()
                        local_service_template_change = False

                        alive_slots = compute_anchored_slots(global_config, template) | compute_template_slots(template)

                        for original_key, value in global_config.items():
                            suffix = 0
                            key = deepcopy(original_key)
                            if self.SUFFIX_RX.search(key):
                                suffix = int(key.split("_")[-1])
                                key = key[: -len(str(suffix)) - 1]

                            setting = settings_dict.get(key)
                            if not setting:
                                self.logger.debug(f"Setting {key} does not exist")
                                continue

                            global_value = (
                                session.query(Global_values.value, Global_values.file_name, Global_values.method, Global_values.is_draft)
                                .filter_by(setting_id=key, suffix=suffix)
                                .first()
                            )
                            draft_state_posted = draft_state_is_posted(original_key, key)
                            explicit_draft_state = draft_state_for(original_key, key)

                            # ``None`` explicitly deletes a saved draft and never acts as a
                            # request to save the fallback value that accompanied the form post.
                            if draft_state_posted and explicit_draft_state is None:
                                if (
                                    global_value
                                    and global_value.is_draft
                                    and self._methods_are_compatible(
                                        method,
                                        global_value.method,
                                        allow_scheduler_override=scheduler_can_override(original_key, value),
                                    )
                                ):
                                    local_to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                                    local_changed_plugins.add(setting["plugin_id"])
                                continue

                            # A draft global value must not be rewritten by the effective
                            # configuration pass. It is only visible to the raw editor, which
                            # supplies an explicit state map when it intends to edit the row.
                            if global_value and global_value.is_draft and explicit_draft_state is None:
                                continue

                            desired_is_draft = explicit_draft_state if explicit_draft_state is not None else bool(global_value and global_value.is_draft)
                            current_file_name = self._empty_if_none(global_value.file_name) if global_value else ""
                            value_changed = bool(global_value and global_value.value != value)
                            method_can_update = bool(
                                global_value
                                and self._methods_are_compatible(
                                    method,
                                    global_value.method,
                                    allow_scheduler_override=scheduler_can_override(original_key, value),
                                )
                            )
                            should_update_value = (value_changed and method_can_update) or (
                                bool(global_value) and method == "autoconf" and global_value.method != "autoconf"
                            )
                            state_changed = bool(
                                global_value and explicit_draft_state is not None and desired_is_draft != bool(global_value.is_draft) and method_can_update
                            )
                            target_file_name, file_name_changed = get_setting_file_name(setting["type"], original_key, value_changed, current_file_name)

                            template_setting_default = None
                            if template:
                                template_setting_default = templates.get(template, {}).get((key, suffix))
                                local_service_template_change = True

                            is_spurious_default_sibling, is_anchorless_multiple_member = slot_flags(
                                setting, suffix, value, template_setting_default, alive_slots
                            )
                            # A default sibling of a kept-alive global multiple slot (anchor row or template) is
                            # spurious round-trip material: drop it so the field stays editable on the global page.
                            if is_spurious_default_sibling and not desired_is_draft:
                                if global_value and self._methods_are_compatible(
                                    method, global_value.method, allow_scheduler_override=scheduler_can_override(original_key, value)
                                ):
                                    self.logger.debug(f"Removing spurious default global multiple-group setting {key}_{suffix}")
                                    local_to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                                    if value_changed:
                                        local_changed_plugins.add(setting["plugin_id"])
                                continue

                            if not global_value:
                                # A member of an ANCHORLESS slot must be persisted even at its default value, otherwise
                                # the entire user-declared all-default slot would never materialise (vanish).
                                if (
                                    check_value(key, value, setting, template_setting_default, suffix, True)
                                    and not is_anchorless_multiple_member
                                    and not desired_is_draft
                                ):
                                    continue

                                self.logger.debug(f"Adding global setting {key}")
                                local_changed_plugins.add(setting["plugin_id"])
                                local_to_put.append(
                                    Global_values(
                                        setting_id=key,
                                        value=value,
                                        file_name=target_file_name if setting["type"] == "file" else None,
                                        suffix=suffix,
                                        method=method,
                                        is_draft=desired_is_draft,
                                    )
                                )
                            elif should_update_value or file_name_changed or state_changed:
                                if should_update_value:
                                    local_changed_plugins.add(setting["plugin_id"])
                                if state_changed:
                                    local_changed_plugins.add(setting["plugin_id"])

                                # Editing a value down to its default removes the row — except for a member of an
                                # anchorless slot, where that would vanish the whole user-declared slot; persist instead.
                                if (
                                    (should_update_value or state_changed)
                                    and check_value(key, value, setting, template_setting_default, suffix, True)
                                    and not is_anchorless_multiple_member
                                    and not desired_is_draft
                                ):
                                    self.logger.debug(f"Removing global setting {key}")
                                    local_to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                                    continue

                                self.logger.debug(f"Updating global setting {key}")
                                persisted_is_draft = desired_is_draft if not draft_state_posted or method_can_update else bool(global_value.is_draft)
                                setting_values = {"is_draft": persisted_is_draft}
                                if should_update_value:
                                    setting_values.update({"value": self._empty_if_none(value), "method": method})
                                if setting["type"] == "file" and method_can_update and (file_name_changed or value_changed):
                                    setting_values["file_name"] = target_file_name
                                local_to_update.append(
                                    {
                                        "model": Global_values,
                                        "filter": {"setting_id": key, "suffix": suffix},
                                        "values": setting_values,
                                    }
                                )

                        return local_to_put, local_to_update, local_to_delete, local_changed_plugins, False, local_service_template_change

                    # Global settings stay on this thread: the scoped-session registry hands a pool thread
                    # its own Session that nothing removes, left idle in transaction on bw_global_values.
                    # They go first: what a service inherits depends on what this save leaves in them.
                    results = [process_global_settings(global_config)]

                    stored_globals = {
                        (row.setting_id, row.suffix or 0): (self._empty_if_none(row.value), bool(row.is_draft))
                        for row in session.query(Global_values.setting_id, Global_values.suffix, Global_values.value, Global_values.is_draft)
                    }
                    globals_before.update({setting: value for setting, (value, is_draft) in stored_globals.items() if not is_draft})
                    global_puts, global_updates, global_deletes = results[0][:3]
                    for row in global_settings_to_delete:
                        stored_globals.pop((row.setting_id, row.suffix or 0), None)
                    for item in global_deletes:
                        stored_globals.pop((item["filter"]["setting_id"], item["filter"]["suffix"]), None)
                    for row in global_puts:
                        stored_globals[(row.setting_id, row.suffix or 0)] = (row.value, row.is_draft)
                    for item in global_updates:
                        setting_key = (item["filter"]["setting_id"], item["filter"]["suffix"])
                        value, is_draft = stored_globals[setting_key]
                        stored_globals[setting_key] = (item["values"].get("value", value), item["values"].get("is_draft", is_draft))
                    globals_after.update({setting: value for setting, (value, is_draft) in stored_globals.items() if not is_draft})

                    # Use ThreadPoolExecutor to process services in parallel
                    with ThreadPoolExecutor() as executor:
                        futures = [
                            executor.submit(process_service, service_name, service_config, db_ids) for service_name, service_config in service_configs.items()
                        ]

                        # Collect results from threads
                        for future in as_completed(futures):
                            try:
                                results.append(future.result())
                            except Exception as e:
                                self.logger.error(f"Thread raised an exception: {e}")

                    for ret_to_put, ret_to_update, ret_to_delete, ret_changed_plugins, ret_changed_services, ret_service_template_change in results:
                        to_put.extend(ret_to_put)
                        to_update.extend(ret_to_update)
                        to_delete.extend(ret_to_delete)
                        changed_plugins.update(ret_changed_plugins)
                        if not changed_services:
                            changed_services = ret_changed_services
                        if not service_template_change:
                            service_template_change = ret_service_template_change

                else:
                    # Non-multisite configuration
                    self.logger.debug("Checking if non-multisite settings have changed")

                    if not skip_service_management:
                        server_name = config.get("SERVER_NAME", None)
                        if template and server_name is None:
                            template_row = session.query(Template_settings.default).filter_by(template_id=template, setting_id="SERVER_NAME", suffix=0).first()
                            server_name = template_row.default if template_row else None

                        if server_name is None or server_name:
                            server_name = server_name or "www.example.com"
                            first_server = server_name.split(" ")[0]

                            if not session.query(Services).with_entities(Services.id).filter_by(id=first_server).first():
                                self.logger.debug(f"Adding service {first_server}")
                                current_time = datetime.now().astimezone()
                                to_put.append(
                                    Services(
                                        id=first_server,
                                        method=method,
                                        is_draft=first_server in drafts,
                                        creation_date=current_time,
                                        last_update=current_time,
                                    )
                                )
                                changed_services = True

                    # Anchor-awareness for multiple-group slots (mirrors compute_anchored_slots in the multisite
                    # branch): a slot whose members are ALL at their default has no "anchor" row, so its default
                    # members must still be persisted here, otherwise the whole user-declared slot would vanish.
                    # Assumes multiple-setting defaults are non-NULL strings (true for all core plugins); a NULL
                    # default would need _empty_if_none normalization to match the per-key check below.
                    nm_multiple, nm_template_defaults = self._read_slot_context(session, template)
                    # (group, suffix) kept alive by the template -> must not be persisted
                    nm_template_slots = {
                        (nm_multiple[ts_id][1], ts_suffix)
                        for (ts_id, ts_suffix) in nm_template_defaults
                        if ts_suffix > 0 and ts_id in nm_multiple and nm_multiple[ts_id][1]
                    }
                    nm_anchored_slots = set()
                    nm_posted_default_slots = set()  # partial: slots where a posted member sits at its default
                    for anchor_key, anchor_value in config.items():
                        anchor_suffix = 0
                        anchor_base = anchor_key
                        if self.SUFFIX_RX.search(anchor_base):
                            anchor_suffix = int(anchor_base.split("_")[-1])
                            anchor_base = anchor_base[: -len(str(anchor_suffix)) - 1]
                        if anchor_suffix == 0 or anchor_base not in nm_multiple or not nm_multiple[anchor_base][1]:
                            continue
                        anchor_default = nm_template_defaults.get((anchor_base, anchor_suffix), nm_multiple[anchor_base][0])
                        if anchor_value != anchor_default:
                            nm_anchored_slots.add((nm_multiple[anchor_base][1], anchor_suffix))
                        elif posted_keys is not None and anchor_key in posted_keys:
                            nm_posted_default_slots.add((nm_multiple[anchor_base][1], anchor_suffix))

                    # A posted default member is deleted when a sibling anchors its slot, and that sibling was read as context
                    # before this transaction wrote anything. Each such permitted delete is only a candidate here: the batch
                    # below locks the slots after the plugin rows (the order of every other save) and decides it on fresh rows.
                    nm_revalidated_slots = (nm_posted_default_slots & nm_anchored_slots) - nm_template_slots

                    for original_key, value in config.items():
                        if posted_keys is not None and original_key not in posted_keys:
                            continue  # stored context only, never written

                        key = deepcopy(original_key)
                        suffix = 0
                        if self.SUFFIX_RX.search(key):
                            suffix = int(key.split("_")[-1])
                            key = key[: -len(str(suffix)) - 1]

                        setting = session.query(Settings).with_entities(Settings.default, Settings.plugin_id, Settings.type).filter_by(id=key).first()

                        if not setting:
                            continue

                        global_value = (
                            session.query(Global_values)
                            .with_entities(Global_values.value, Global_values.file_name, Global_values.method, Global_values.is_draft)
                            .filter_by(setting_id=key, suffix=suffix)
                            .first()
                        )
                        if posted_keys is not None:
                            seen_rows[(key, suffix)] = global_value
                        draft_state_posted = draft_state_is_posted(original_key, key)
                        explicit_draft_state = draft_state_for(original_key, key)
                        if draft_state_posted and explicit_draft_state is None:
                            if (
                                global_value
                                and global_value.is_draft
                                and self._methods_are_compatible(
                                    method,
                                    global_value.method,
                                    allow_scheduler_override=scheduler_can_override(original_key, value),
                                )
                            ):
                                to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                                decided_rows.add((key, suffix))
                                changed_plugins.add(setting.plugin_id)
                            continue

                        if global_value and global_value.is_draft and explicit_draft_state is None:
                            continue

                        desired_is_draft = explicit_draft_state if explicit_draft_state is not None else bool(global_value and global_value.is_draft)
                        current_file_name = self._empty_if_none(global_value.file_name) if global_value else ""
                        value_changed = bool(global_value and global_value.value != value)
                        method_can_update = bool(
                            global_value
                            and self._methods_are_compatible(
                                method,
                                global_value.method,
                                allow_scheduler_override=scheduler_can_override(original_key, value),
                            )
                        )
                        should_update_value = bool(global_value and method_can_update and value_changed)
                        state_changed = bool(
                            global_value and explicit_draft_state is not None and desired_is_draft != bool(global_value.is_draft) and method_can_update
                        )
                        target_file_name, file_name_changed = get_setting_file_name(setting.type, original_key, value_changed, current_file_name)
                        if suffix and (not global_value or should_update_value or state_changed):  # only where this save queues a write
                            posted_values[(key, suffix)] = None if desired_is_draft else value

                        template_setting = None
                        if template:
                            template_setting = (
                                session.query(Template_settings)
                                .with_entities(Template_settings.default)
                                .filter_by(template_id=template, setting_id=key, suffix=suffix)
                                .first()
                            )
                            # A partial save raises the signal only where a row is persisted (below): an unchanged key must not re-arm it.
                            if not partial:
                                service_template_change = True

                        nm_mult = nm_multiple.get(key, (None, None))[1]
                        nm_is_anchorless = (
                            suffix > 0 and nm_mult is not None and (nm_mult, suffix) not in nm_anchored_slots and (nm_mult, suffix) not in nm_template_slots
                        )
                        nm_default = template_setting.default if template_setting is not None else setting.default

                        if not global_value:
                            # An anchorless slot's default member must be persisted, else the whole slot vanishes.
                            if value == nm_default and not nm_is_anchorless and not desired_is_draft:
                                decided_rows.add((key, suffix))  # skipped as a default: the row must still be absent, the default still the same
                                if (nm_mult, suffix) in nm_anchored_slots:
                                    slot_reads.add((nm_mult, suffix))
                                continue

                            self.logger.debug(f"Adding global setting {key}")
                            changed_plugins.add(setting.plugin_id)
                            service_template_change = service_template_change or bool(template)
                            to_put.append(
                                Global_values(
                                    setting_id=key,
                                    value=value,
                                    file_name=target_file_name if setting.type == "file" else None,
                                    suffix=suffix,
                                    method=method,
                                    is_draft=desired_is_draft,
                                )
                            )
                        elif should_update_value or file_name_changed or state_changed:
                            # Only a permitted change writes the row: a refused one (``method_can_update`` false) rewrites nothing.
                            service_template_change = service_template_change or (
                                bool(template) and (should_update_value or state_changed or (file_name_changed and method_can_update))
                            )
                            if should_update_value:
                                changed_plugins.add(setting.plugin_id)
                            if state_changed:
                                changed_plugins.add(setting.plugin_id)

                            delete_row = (should_update_value or state_changed) and value == nm_default and not nm_is_anchorless and not desired_is_draft
                            delete_item = {"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}}
                            if delete_row and (nm_mult, suffix) not in nm_revalidated_slots:
                                self.logger.debug(f"Removing global setting {key}")
                                to_delete.append(delete_item)
                                decided_rows.add((key, suffix))
                                continue

                            self.logger.debug(f"Updating global setting {key}")
                            persisted_is_draft = desired_is_draft if not draft_state_posted or method_can_update else bool(global_value.is_draft)
                            setting_values = {"is_draft": persisted_is_draft}
                            if should_update_value:
                                setting_values.update({"value": self._empty_if_none(value), "method": method})
                            if setting.type == "file" and method_can_update and (file_name_changed or value_changed):
                                setting_values["file_name"] = target_file_name
                            update_item = {"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}, "values": setting_values}
                            decided_rows.add((key, suffix))
                            if delete_row:
                                slot_candidates.append((nm_mult, suffix, key, delete_item, update_item))
                                slot_reads.add((nm_mult, suffix))
                            else:
                                to_update.append(update_item)

            # A removed RAW line is represented by ``None`` and may not be present in the
            # effective payload. Resolve only those explicit deletions here; True/False states
            # are handled alongside their unchanged posted values in the save branches above.
            draft_deletion_keys = {key for key, state in draft_settings.items() if state is None}
            if draft_deletion_keys:
                for target_row in session.query(Global_values).filter(Global_values.is_draft == True):  # noqa: E712
                    row_key = target_row.setting_id + (f"_{target_row.suffix}" if target_row.suffix else "")
                    if row_key not in draft_deletion_keys or target_row.setting_id in protected_draft_setting_ids:
                        continue
                    if not self._methods_are_compatible(
                        method,
                        target_row.method,
                        allow_scheduler_override=scheduler_can_override(row_key, target_row.value),
                    ):
                        continue
                    to_delete.append({"model": Global_values, "filter": {"setting_id": target_row.setting_id, "suffix": target_row.suffix}})
                    changed_plugins.add(session.query(Settings.plugin_id).filter_by(id=target_row.setting_id).scalar())

                for target_row in session.query(Services_settings).filter(Services_settings.is_draft == True):  # noqa: E712
                    row_key = f"{target_row.service_id}_{target_row.setting_id}"
                    if target_row.suffix:
                        row_key = f"{row_key}_{target_row.suffix}"
                    if row_key not in draft_deletion_keys or target_row.setting_id in protected_draft_setting_ids:
                        continue
                    if not self._methods_are_compatible(
                        method,
                        target_row.method,
                        allow_scheduler_override=scheduler_can_override(row_key, target_row.value),
                    ):
                        continue
                    to_delete.append(
                        {
                            "model": Services_settings,
                            "filter": {"service_id": target_row.service_id, "setting_id": target_row.setting_id, "suffix": target_row.suffix},
                        }
                    )
                    changed_plugins.add(session.query(Settings.plugin_id).filter_by(id=target_row.setting_id).scalar())

            if changed_services:
                changed_plugins = set(plugin.id for plugin in session.query(Plugins).with_entities(Plugins.id).all())

            if changed:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        if not metadata.first_config_saved:
                            metadata.first_config_saved = True
                        if service_template_change:
                            metadata.custom_configs_changed = True
                            metadata.last_custom_configs_change = datetime.now().astimezone()

                    if changed_plugins:
                        session.query(Plugins).filter(Plugins.id.in_(changed_plugins)).update({Plugins.config_changed: True}, synchronize_session=False)

            try:
                if posted_keys is not None and (decided_rows or slot_reads):
                    # A slot decision is applied only if every input it read is unchanged under the lock. Inputs: the rows it acted on,
                    # the sibling rows of the slots it relied on, the active template, the template's defaults and the setting definitions.
                    # Lock the rows after the plugin rows (the order of every other save), compare, and recompute the whole save on a difference.
                    locked_rows = {}

                    def locked_input(member_id, slot_suffix):  # what a sibling contributes to the slot: its active stored value
                        locked = locked_rows.get((member_id, slot_suffix))
                        return None if locked is None or locked[2] else locked[0]

                    try:
                        locked_rows = self._read_global_rows_locked(
                            session,
                            decided_rows
                            | {
                                (member_id, slot_suffix)
                                for slot_group, slot_suffix in slot_reads
                                for member_id, (_, group) in nm_multiple.items()
                                if group == slot_group
                            }
                            | {("USE_TEMPLATE", 0)},
                        )
                        locked_template = template if "USE_TEMPLATE" in posted_keys else (locked_input("USE_TEMPLATE", 0) or "")
                        locked_multiple, locked_template_defaults = self._read_slot_context(session, locked_template, lock=True)
                    except DatabaseError as e:  # lock wait, deadlock or MariaDB snapshot isolation (1020)
                        raise _SlotLockConflict(str(e)) from e

                    if (locked_template, locked_multiple, locked_template_defaults) != (template, nm_multiple, nm_template_defaults):
                        raise _SlotLockConflict("the active template, its defaults or the setting definitions changed after they were read")
                    for row_id in decided_rows:
                        row = seen_rows[row_id]
                        if locked_rows.get(row_id) != (None if row is None else (row.value, row.method, bool(row.is_draft), row.file_name)):
                            raise _SlotLockConflict(f"{row_id[0]}_{row_id[1]} changed after it was read")
                    for slot_group, slot_suffix in slot_reads:
                        for member_id, (_, group) in nm_multiple.items():
                            if group != slot_group:
                                continue
                            if (member_id, slot_suffix) in seen_rows:  # posted: the row the loop read (owner, draft state, file), not the payload
                                row = seen_rows[(member_id, slot_suffix)]
                                seen = None if row is None else (row.value, row.method, bool(row.is_draft), row.file_name)
                                if locked_rows.get((member_id, slot_suffix)) != seen:
                                    raise _SlotLockConflict(f"{member_id}_{slot_suffix} changed after it was read")
                            elif config.get(f"{member_id}_{slot_suffix}") != locked_input(member_id, slot_suffix):  # not posted: the stored context
                                raise _SlotLockConflict(f"{member_id}_{slot_suffix} changed after it was read")
                if slot_candidates:
                    for slot_group, slot_suffix, member_key, delete_item, update_item in slot_candidates:
                        still_anchored = any(
                            posted_values.get((member_id, slot_suffix), locked_input(member_id, slot_suffix)) not in (None, member_default)
                            for member_id, (member_default, group) in nm_multiple.items()
                            if group == slot_group and member_id != member_key
                        )
                        if still_anchored:
                            self.logger.debug(f"Removing global setting {member_key}")
                            to_delete.append(delete_item)
                        else:
                            to_update.append(update_item)

                # Apply collected deletions
                for delete_item in to_delete:
                    session.query(delete_item["model"]).filter_by(**delete_item["filter"]).delete(synchronize_session=False)

                # Apply collected updates
                for update_item in to_update:
                    session.query(update_item["model"]).filter_by(**update_item["filter"]).update(update_item["values"], synchronize_session=False)

                # Add new objects
                session.add_all(to_put)

                # Delete old global settings
                for global_setting in global_settings_to_delete:
                    session.delete(global_setting)

                # Delete old service settings
                for service_setting in service_settings_to_delete:
                    session.delete(service_setting)

                session.commit()
            except (IntegrityError, _SlotLockConflict) as e:
                session.rollback()
                if not retry_on_conflict:
                    cause = e.__cause__
                    if (config_token is not None or partial) and isinstance(e, _SlotLockConflict) and cause is not None and self._is_lock_conflict(cause):
                        return _lock_refusal(cause)
                    return str(e)
                conflict = str(e)
            except BaseException as e:
                session.rollback()
                return _lock_refusal(e) if (config_token is not None or partial) and self._is_lock_conflict(e) else str(e)

        if conflict is not None:
            # Another writer inserted rows we had read as missing, between our read and our flush —
            # the scheduler's first-run save against autoconf applying its initial configuration on
            # a fresh database is the common one. Dropping the batch loses every setting the other
            # writer does not send: they stay at their defaults, and the per-service rows a later
            # save materialises from them then shadow the globals. Recompute against the committed
            # state instead. Outside the session block: retrying inside it would nest one scoped
            # session in another.
            self.logger.debug(f"Concurrent write while saving the config ({conflict}), recomputing and retrying once ...")
            return self.save_config(
                retry_config,
                method,
                changed,
                file_names,
                skip_service_management=skip_service_management,
                partial=partial,
                disable_cleanup=disable_cleanup,
                explicit_keys=explicit_keys,
                draft_settings=draft_settings,
                retry_on_conflict=False,
                rename=rename,
                custom_config_changes=custom_config_changes,
                config_token=config_token,
                delete_autoconf_drafts=delete_autoconf_drafts,
            )

        return changed_plugins

    def delete_custom_configs(
        self, keys: Set[Tuple[Optional[str], str, str]]
    ) -> Tuple[str, Set[Tuple[Optional[str], str, str]], Set[Tuple[Optional[str], str, str]]]:
        """Delete exact UI/API custom config keys."""
        for key in keys:
            if not isinstance(key, tuple) or len(key) != 3:
                return "Invalid custom config key: expected (service, type, name)", set(), set()
            service_id, config_type, name = key
            if (
                (service_id is not None and not isinstance(service_id, str))
                or not isinstance(config_type, str)
                or not config_type
                or not isinstance(name, str)
                or not name
            ):
                return "Invalid custom config key: service must be a string or None; type and name must be non-empty strings", set(), set()

        normalized_keys = {
            (None if service_id in (None, "", "global") else service_id, config_type.strip().replace("-", "_").lower(), name)
            for service_id, config_type, name in keys
        }
        deleted_keys: Set[Tuple[Optional[str], str, str]] = set()
        protected_keys: Set[Tuple[Optional[str], str, str]] = set()

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved", deleted_keys, protected_keys

            try:
                for key in normalized_keys:
                    service_id, config_type, name = key
                    filters = {"service_id": service_id, "type": config_type, "name": name}
                    deleted = (
                        session.query(Custom_configs).filter_by(**filters).filter(Custom_configs.method.in_(("ui", "api"))).delete(synchronize_session=False)
                    )
                    if deleted:
                        deleted_keys.add(key)
                    elif session.query(Custom_configs.id).filter_by(**filters).first():
                        protected_keys.add(key)

                if deleted_keys:
                    metadata = session.get(Metadata, 1)
                    if metadata is not None:
                        metadata.custom_configs_changed = True
                        metadata.last_custom_configs_change = datetime.now().astimezone()

                session.commit()
            except BaseException as e:
                session.rollback()
                return str(e), set(), set()

        return "", deleted_keys, protected_keys

    def save_custom_configs(
        self,
        custom_configs: List[
            Dict[
                Literal[
                    "service_id",
                    "type",
                    "name",
                    "data",
                    "value",
                    "checksum",
                    "method",
                    "exploded",
                ],
                Union[str, bytes, List[str]],
            ]
        ],
        method: str,
        changed: Optional[bool] = True,
        *,
        disable_cleanup: bool = False,
        allow_empty_manual: bool = False,
    ) -> str:
        """Save the custom configs in the database"""
        message = ""
        # Materialize once: callers may pass dict_values or a generator, and the
        # data-loss guard below needs to count items before the for-loop consumes them.
        custom_configs = [*custom_configs]
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            # Only meaningful for the autoconf method.
            disable_cleanup = disable_cleanup and method == "autoconf"

            if not disable_cleanup:
                # Data-loss guard (mirror of the save_config guards above): refuse the
                # cleanup when a ui/api/manual save_custom_configs call would wipe every
                # method-owned custom config row while supplying nothing to replace
                # them. An empty incoming list with existing rows almost always means
                # the caller built an incomplete payload (route exception, form rebuild
                # race, missing in-memory state) or, for the manual method, a configs
                # folder that is missing or unreadable at scan time. Only a complete scan
                # of a marked manual folder may explicitly authorize an empty payload.
                # Genuine "remove all" actions delete rows individually through the UI/API, so
                # by the time an empty payload reaches save_custom_configs there is
                # nothing left to wipe and this guard is a no-op.
                if method in ("ui", "api", "manual") and not custom_configs and not (method == "manual" and allow_empty_manual):
                    existing_count = session.query(Custom_configs).filter(Custom_configs.method == method).count()
                    if existing_count > 0:
                        self.logger.warning(
                            f"Refusing save_custom_configs: incoming method={method!r} payload is empty while {existing_count} "
                            f"{method}-method custom config row(s) exist in the database. This indicates the caller submitted "
                            f"an incomplete payload (e.g. a service edit that lost its in-memory custom-config map, or an "
                            f"unreadable custom configs folder for the manual method). Aborting "
                            f"save_custom_configs to prevent data loss."
                        )
                        return (
                            f"Refusing to save custom configs: the {method} payload is empty while {existing_count} "
                            f"{method} custom config(s) exist. Nothing was changed."
                        )
                # Delete all the old config
                session.query(Custom_configs).filter(Custom_configs.method == method).delete()

            expected_keys: Set[Tuple[str, str, Optional[str]]] = set()

            to_put = []
            endl = "\n"
            for custom_config in custom_configs:
                if "exploded" in custom_config:
                    config = {"data": custom_config["value"], "method": method, "is_draft": bool(custom_config.get("is_draft", False))}

                    if custom_config["exploded"][0]:
                        if not session.query(Services).with_entities(Services.id).filter_by(id=custom_config["exploded"][0]).first():
                            message += f"{endl if message else ''}Service {custom_config['exploded'][0]} not found, please check your config"

                        config.update(
                            {
                                "service_id": custom_config["exploded"][0],
                                "type": custom_config["exploded"][1],
                                "name": custom_config["exploded"][2],
                            }
                        )
                    else:
                        config.update(
                            {
                                "type": custom_config["exploded"][1],
                                "name": custom_config["exploded"][2],
                            }
                        )

                    custom_config = config

                custom_config["type"] = custom_config["type"].strip().replace("-", "_").lower()  # type: ignore
                custom_config["is_draft"] = bool(custom_config.get("is_draft", False))
                custom_config["data"] = custom_config["data"].encode("utf-8") if isinstance(custom_config["data"], str) else custom_config["data"]
                custom_config["checksum"] = custom_config.get("checksum") or bytes_hash(custom_config["data"], algorithm="sha256")  # type: ignore

                service_id = custom_config.get("service_id") or None
                filters = {
                    "type": custom_config["type"],
                    "name": custom_config["name"],
                    "service_id": service_id,
                }
                expected_keys.add((custom_config["type"], custom_config["name"], service_id))

                custom_conf = session.query(Custom_configs).filter_by(**filters).first()

                if not custom_conf:
                    to_put.append(Custom_configs(**custom_config))
                elif method == "manual" and custom_conf.method in {"manual", "ui", "api"}:
                    should_update_data = custom_config["checksum"] != custom_conf.checksum
                    if should_update_data:
                        custom_conf.data = custom_config["data"]
                        custom_conf.checksum = custom_config["checksum"]
                    if custom_conf.is_draft != custom_config["is_draft"] or should_update_data:
                        custom_conf.is_draft = custom_config["is_draft"]
                # Scheduler-method custom configs only ever originate from explicit
                # CUSTOM_CONF_* environment variables, so the scheduler override is
                # legitimate here (no default-filled pass exists for custom configs).
                elif self._methods_are_compatible(method, custom_conf.method, allow_scheduler_override=True):
                    should_update_data = custom_config["checksum"] != custom_conf.checksum
                    if should_update_data:
                        custom_conf.data = custom_config["data"]
                        custom_conf.checksum = custom_config["checksum"]
                    if custom_conf.is_draft != custom_config["is_draft"] or should_update_data:
                        custom_conf.is_draft = custom_config["is_draft"]
                        custom_conf.method = method
                    custom_conf.is_draft = custom_config["is_draft"]

                elif custom_config["checksum"] != custom_conf.checksum:
                    # Repeated, unchanged projections stay silent; changed content must explain the refusal.
                    self.logger.warning(
                        f"Custom config {custom_config['type']}/{f'{service_id}/' if service_id else ''}{custom_config['name']} was submitted by "
                        f"method {method!r} but the stored one is owned by method {custom_conf.method!r}: the submitted content is DROPPED "
                        f"(submitted sha256={str(custom_config['checksum'])[:12]}, stored sha256={str(custom_conf.checksum)[:12]}). "
                        f"Change it at its source (the CUSTOM_CONF_* variable or the orchestrator label)."
                    )

            if disable_cleanup:
                # Mark autoconf custom configs that are no longer emitted by the orchestrator as draft
                # so they survive the removal and follow the service they belong to.
                orphan_configs = session.query(Custom_configs).filter(Custom_configs.method == "autoconf", Custom_configs.is_draft.is_(False)).all()
                for orphan in orphan_configs:
                    if (orphan.type, orphan.name, orphan.service_id) not in expected_keys:
                        orphan.is_draft = True

            if changed:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        metadata.custom_configs_changed = True
                        metadata.last_custom_configs_change = datetime.now().astimezone()

            try:
                session.add_all(to_put)
                session.commit()
            except BaseException as e:
                reason = str(e) or type(e).__name__
                return f"{f'{message}{endl}' if message else ''}{reason}"

        return message

    @retry_on_transient_db_errors
    def get_non_default_settings(
        self,
        global_only: bool = False,
        methods: bool = False,
        with_drafts: bool = False,
        filtered_settings: Optional[Union[List[str], Set[str], Tuple[str]]] = None,
        *,
        service: Optional[str] = None,
        original_config: Optional[Dict[str, Any]] = None,
        original_multisite: Optional[Set[str]] = None,
        with_setting_drafts: bool = False,
    ) -> Dict[str, Any]:
        """Get the config from the database"""
        filtered_settings = set(filtered_settings or [])

        if filtered_settings and not global_only:
            filtered_settings.update(("SERVER_NAME", "MULTISITE"))

        with self._db_session() as session:
            config = original_config or {}
            multisite = original_multisite or set()
            global_copies = {}
            # Keep a separate effective global map while optionally exposing draft rows in
            # ``config``. Service fallback values must never inherit a global setting draft.
            effective_global_config = {key: value for key, value in config.items() if isinstance(value, dict) and value.get("global", True)}

            # Define the join operation
            j = join(Settings, Global_values, Settings.id == Global_values.setting_id)

            # Define the select statement
            stmt = (
                db_select(
                    Settings.id.label("setting_id"),
                    Settings.context,
                    Settings.type,
                    Settings.default,
                    Settings.multiple,
                    Global_values.value,
                    Global_values.file_name,
                    Global_values.suffix,
                    Global_values.method,
                    Global_values.is_draft,
                )
                .select_from(j)
                .order_by(Settings.order)
            )

            if filtered_settings:
                stmt = stmt.where(Settings.id.in_(filtered_settings))
            if not with_setting_drafts:
                stmt = stmt.where(Global_values.is_draft == False)  # noqa: E712

            # Execute the query and fetch all results
            results = session.execute(stmt).fetchall()

            for global_value in results:
                setting_id = global_value.setting_id + (f"_{global_value.suffix}" if global_value.multiple and global_value.suffix > 0 else "")
                config[setting_id] = {
                    "value": self._empty_if_none(global_value.value),
                    "file_name": self._empty_if_none(global_value.file_name) if global_value.type == "file" else "",
                    "global": True,
                    "method": global_value.method,
                    "default": self._empty_if_none(global_value.default),
                    "template": None,
                    "is_draft": bool(global_value.is_draft),
                }

                if not global_value.is_draft:
                    effective_global_config[setting_id] = config[setting_id]

                if global_value.context == "multisite":
                    multisite.add(setting_id)

            is_multisite = config.get("MULTISITE", {"value": "no"})["value"] == "yes"

            services = session.query(Services).with_entities(Services.id, Services.is_draft)

            if not with_drafts:
                services = services.filter_by(is_draft=False)

            if not global_only and is_multisite:
                # Build list of service IDs and their draft status efficiently
                service_list = []
                is_draft_default = self._empty_if_none(config.get("IS_DRAFT", {"value": "no"})["value"])
                for db_service in services:
                    if service and db_service.id != service:
                        continue
                    service_list.append((db_service.id, db_service.is_draft))
                    config[f"{db_service.id}_IS_DRAFT"] = {
                        "value": "yes" if db_service.is_draft else "no",
                        "global": False,
                        "method": "default",
                        "default": is_draft_default,
                        "template": None,
                    }

                servers = " ".join(s[0] for s in service_list)

                # Pre-build multisite defaults mapping for efficient lookup
                # Share the same dictionary objects instead of creating copies
                # Use the effective global map, rather than the optionally raw-visible
                # config, so a global draft's stored value is never inherited by services
                # while the setting still receives its ordinary global/default fallback.
                multisite_defaults = {
                    key: (
                        effective_global_config[key] | {"is_draft": False}
                        if with_setting_drafts and isinstance(effective_global_config[key], dict)
                        else effective_global_config[key]
                    )
                    for key in multisite
                    if key in effective_global_config
                }

                # Populate service-specific entries using shared references
                # This is still O(services * multisite_settings) but avoids deepcopy overhead
                for service_id, _ in service_list:
                    for key, value in multisite_defaults.items():
                        # Keep already-materialized service values (notably *_IS_DRAFT from bw_services).
                        copy = config.setdefault(f"{service_id}_{key}", value)
                        if original_config is None:
                            global_copies[f"{service_id}_{key}"] = copy
                    # A service without its own SERVER_NAME row is named by its id. Inheriting the global
                    # list instead renders "server_name ;" when that list is empty (the Linux variables.env
                    # ships "SERVER_NAME="), and nginx then rejects the whole configuration.
                    config[f"{service_id}_SERVER_NAME"] = {
                        "value": service_id,
                        "file_name": "",
                        "global": False,
                        "method": "default",
                        "default": service_id,
                        "template": None,
                        "is_draft": False,
                    }

                # Define the join operation
                j = join(Services, Services_settings, Services.id == Services_settings.service_id)
                j = j.join(Settings, Settings.id == Services_settings.setting_id)

                # Define the select statement
                stmt = (
                    db_select(
                        Services.id.label("service_id"),
                        Settings.id.label("setting_id"),
                        Settings.type,
                        Settings.default,
                        Settings.multiple,
                        Services_settings.value,
                        Services_settings.file_name,
                        Services_settings.suffix,
                        Services_settings.method,
                        Services_settings.is_draft,
                    )
                    .select_from(j)
                    .order_by(Services.id, Settings.order)
                )

                if not with_drafts:
                    stmt = stmt.where(Services.is_draft == False)  # noqa: E712
                if not with_setting_drafts:
                    stmt = stmt.where(Services_settings.is_draft == False)  # noqa: E712

                if filtered_settings:
                    stmt = stmt.where(Settings.id.in_(filtered_settings))

                # Execute the query and fetch all results
                results = session.execute(stmt).fetchall()

                for result in results:
                    if service and result.service_id != service:
                        continue
                    value = self._empty_if_none(result.value)

                    if result.setting_id == "SERVER_NAME" and search(r"^" + escape(result.service_id) + r"( |$)", value) is None:
                        split = set(value.split())
                        split.discard(result.service_id)
                        value = result.service_id + " " + " ".join(split)

                    config[f"{result.service_id}_{result.setting_id}" + (f"_{result.suffix}" if result.multiple and result.suffix else "")] = {
                        "value": self._empty_if_none(value),
                        "file_name": self._empty_if_none(result.file_name) if result.type == "file" else "",
                        "global": False,
                        "method": result.method,
                        "default": self._empty_if_none(effective_global_config.get(result.setting_id, {"value": self._empty_if_none(result.default)})["value"]),
                        "template": None,
                        "is_draft": bool(result.is_draft),
                    }

            else:
                servers = " ".join(db_service.id for db_service in services)
                if servers:

                    def stored_global(setting_id: str) -> Optional[str]:
                        # The caller's filter may have left the setting out, so fall back to the stored, non-draft row.
                        if setting_id in effective_global_config:
                            entry = effective_global_config[setting_id]
                            return self._empty_if_none(entry["value"]) if entry.get("method", "default") != "default" else None
                        row = session.query(Global_values.value).filter_by(setting_id=setting_id, suffix=0, is_draft=False).first()
                        return self._empty_if_none(row.value) if row else None

                    if not is_multisite and stored_global("MULTISITE") != "yes":
                        global_names = stored_global("SERVER_NAME")
                        if global_names is None:  # no stored value: a template may provide the names
                            template_id = stored_global("USE_TEMPLATE")
                            row = (
                                session.query(Template_settings.default).filter_by(template_id=template_id, setting_id="SERVER_NAME", suffix=0).first()
                                if template_id
                                else None
                            )
                            global_names = self._empty_if_none(row.default) if row else ""
                        # Single-site: the one service is named after the first SERVER_NAME entry, the other entries are its aliases.
                        if global_names.split()[:1] == [servers]:
                            servers = global_names

            config["SERVER_NAME"] = {
                "value": servers,
                "global": True,
                "method": "scheduler",
                "default": "",
                "template": None,
            }

            if service:
                # Use list() to avoid modifying dict during iteration, more efficient than copy()
                for key in list(config.keys()):
                    if (original_config is None or key not in ("SERVER_NAME", "MULTISITE", "USE_TEMPLATE")) and not key.startswith(f"{service}_"):
                        del config[key]
                        continue
                    if original_config is None:
                        config[key.replace(f"{service}_", "")] = config.pop(key)

            if not methods:
                # Avoid full dictionary copy - iterate over keys and update in place
                for key in list(config.keys()):
                    entry = config[key]
                    config[key] = _InheritedValue(entry["value"]) if global_copies.get(key) is entry else entry["value"]

            return config

    @retry_on_transient_db_errors
    def get_config(
        self,
        global_only: bool = False,
        methods: bool = False,
        with_drafts: bool = False,
        filtered_settings: Optional[Union[List[str], Set[str], Tuple[str]]] = None,
        *,
        service: Optional[str] = None,
        with_setting_drafts: bool = False,
    ) -> Dict[str, Any]:
        """Get the config from the database"""
        filtered_settings = set(filtered_settings or [])

        if filtered_settings and not global_only:
            filtered_settings.update(("SERVER_NAME", "MULTISITE", "USE_TEMPLATE"))
        # Whether a template's slot is served depends on the locations of both groups.
        if any(f"{group}_HOST" in filtered_settings for group in self.LOCATION_GROUPS):
            filtered_settings.update(self.LOCATION_SETTINGS)

        config = {}
        multisite = set()
        multiple_groups = {}
        with self._db_session() as session:
            query = (
                session.query(Settings)
                .with_entities(
                    Settings.id,
                    Settings.context,
                    Settings.default,
                    Settings.multiple,
                )
                .order_by(Settings.order)
            )

            if filtered_settings:
                query = query.filter(Settings.id.in_(filtered_settings))

            for setting in query:
                config[setting.id] = {
                    "value": self._empty_if_none(setting.default),
                    "global": True,
                    "method": "default",
                    "default": self._empty_if_none(setting.default),
                    "template": None,
                }
                if setting.context == "multisite":
                    multisite.add(setting.id)
                if setting.multiple:
                    multiple_groups[setting.id] = setting.multiple

        config = self.get_non_default_settings(
            global_only=global_only,
            methods=True,
            with_drafts=with_drafts,
            filtered_settings=filtered_settings,
            service=service,
            original_config=config,
            original_multisite=multisite,
            with_setting_drafts=with_setting_drafts,
        )

        template_used = config.get("USE_TEMPLATE", {"value": ""})["value"]
        templates = {"global": template_used} if template_used else {}
        with self._db_session() as session:
            if template_used:
                query = (
                    session.query(Template_settings)
                    .with_entities(Template_settings.setting_id, Template_settings.default, Template_settings.suffix)
                    .filter_by(template_id=template_used)
                    .order_by(Template_settings.order)
                )

                if filtered_settings:
                    query = query.filter(Template_settings.setting_id.in_(filtered_settings))

                for template_setting in query:
                    key = template_setting.setting_id + (f"_{template_setting.suffix}" if template_setting.suffix > 0 else "")
                    if key in config and config[key]["method"] != "default":
                        continue

                    config[key] = {
                        "value": self._empty_if_none(template_setting.default),
                        "global": True,
                        "method": "default",
                        "default": self._empty_if_none(template_setting.default),
                        "template": template_used,
                    }

            if not global_only and config["MULTISITE"]["value"] == "yes":
                server_names = config["SERVER_NAME"]["value"].split()

                # Collect all unique templates used by services
                service_templates = {}
                selected_on_service = set()
                for service_id in server_names:
                    entry = config.get(f"{service_id}_USE_TEMPLATE", {"value": self._empty_if_none(template_used), "global": True})
                    service_template_used = templates[service_id] = entry["value"]
                    if service_template_used:
                        service_templates.setdefault(service_template_used, []).append(service_id)
                        if not entry["global"]:
                            selected_on_service.add(service_id)

                # Batch query: fetch all template settings for all used templates at once
                if service_templates:
                    template_ids = list(service_templates.keys())
                    query = (
                        session.query(Template_settings)
                        .with_entities(Template_settings.template_id, Template_settings.setting_id, Template_settings.default, Template_settings.suffix)
                        .filter(Template_settings.template_id.in_(template_ids))
                        .order_by(Template_settings.order)
                    )

                    if filtered_settings:
                        query = query.filter(Template_settings.setting_id.in_(filtered_settings))

                    # Group template settings by template_id for efficient lookup
                    template_settings_map = {}
                    for setting in query:
                        template_settings_map.setdefault(setting.template_id, []).append(setting)

                    # Apply template settings to each service that uses them
                    for tmpl_id, service_ids in service_templates.items():
                        tmpl_settings = template_settings_map.get(tmpl_id, [])
                        for service_id in service_ids:
                            for setting in tmpl_settings:
                                # A template cannot name a service: its placeholder would replace the service's id.
                                if setting.setting_id == "SERVER_NAME":
                                    continue
                                key = f"{service_id}_{setting.setting_id}" + (f"_{setting.suffix}" if setting.suffix > 0 else "")
                                # The service's own value wins. An explicit global value does too, unless the template is
                                # selected on the service rather than inherited from the global settings.
                                if key in config and config[key]["method"] != "default" and not (config[key]["global"] and service_id in selected_on_service):
                                    continue

                                config[key] = {
                                    "value": self._empty_if_none(setting.default),
                                    "global": False,
                                    "method": "default",
                                    "default": self._empty_if_none(setting.default),
                                    "template": tmpl_id,
                                }

        multiple = {}
        services = config["SERVER_NAME"]["value"].split()
        services_set = set(services)  # O(1) lookup for service prefix matching

        # A template must not add a location an operator's slot already serves. The service key is emptied
        # explicitly: the un-prefixed template value is still there for the renderer to fall back on.
        if any(templates.values()):
            is_multisite = config.get("MULTISITE", {"value": "no"})["value"] == "yes"
            prefixes = {f"{name}_" for name in services} if is_multisite else {""}
            hosts = {}
            for key, data in config.items():
                match = self.LOCATION_HOST_RX.match(key) if data["value"] else None
                if match and match.group("prefix") in prefixes:
                    hosts.setdefault(match.group("prefix"), {})[(match.group("group"), match.group("suffix") or "")] = data
            for prefix, slots in hosts.items():
                served = {group for group in self.LOCATION_GROUPS if config.get(f"{prefix}USE_{group}", {"value": "no"})["value"] == "yes"}
                dropped = self._duplicate_template_slots(
                    {
                        (group, suffix): (config.get(f"{prefix}{group}_URL{suffix}", {"value": "/"})["value"], data["method"] == "default")
                        for (group, suffix), data in slots.items()
                        if data["method"] == "default" or group in served
                    }
                )
                for group, suffix in dropped:
                    config[f"{prefix}{group}_HOST{suffix}"] = {"value": "", "global": not prefix, "method": "default", "default": "", "template": None}

        if service:
            # Strip the prefix in one pass. Stripping inside the loop below popped every key and
            # re-inserted the stripped one, so an un-prefixed key later in the same snapshot popped
            # the value that had just been renamed onto it and dropped it on the `continue`. A
            # globally declared template writes exactly such keys (the block above fills the
            # un-prefixed name whenever no global row shadows it), so every setting the service set
            # for itself disappeared from its own configuration.
            prefix = f"{service}_"
            config = {key[len(prefix) :]: data for key, data in config.items() if key.startswith(prefix)}  # noqa: E203

        # Process config items - use list(items()) which is more memory efficient than copy().items()
        # for large dicts since it creates a list of tuples, not a full dict copy
        for key, data in list(config.items()):
            new_value = data if service else None

            if not methods:
                new_value = data["value"]

            # The setting starts at offset zero. Searching retries every offset on ordinary unsuffixed keys.
            match = self.SUFFIX_RX.match(key)
            if match:
                window = "global"
                matched_group = multiple_groups.get(match.group("setting"), None)
                if matched_group is None:
                    # Use set lookup and underscore scanning instead of O(n) service iteration
                    underscore_pos = 0
                    while True:
                        underscore_pos = key.find("_", underscore_pos)
                        if underscore_pos == -1:
                            break
                        potential_service = key[:underscore_pos]
                        if potential_service in services_set:
                            window = potential_service
                            matched_group = multiple_groups.get(match.group("setting").replace(f"{potential_service}_", ""), None)
                            break
                        underscore_pos += 1

                if matched_group is not None:
                    multiple.setdefault(matched_group, {}).setdefault(window, set()).add(int(match.group("suffix")))

            if new_value is not None:
                config[key] = new_value

        if multiple:
            with self._db_session() as session:
                query = session.query(Settings).with_entities(Settings.id, Settings.default).filter(Settings.multiple.in_(multiple.keys()))

                for setting in query:
                    group_key = multiple_groups.get(setting.id)
                    if group_key is None or group_key not in multiple:
                        continue

                    for window, suffixes in multiple[group_key].items():
                        template = templates.get(window, templates.get("global", ""))
                        for suffix in map(int, suffixes):
                            if window == "global" or service:
                                key = f"{setting.id}_{suffix}"
                            else:
                                key = f"{window}_{setting.id}_{suffix}"

                            default = self._empty_if_none(setting.default)
                            value = deepcopy(default)
                            if template:
                                template_setting = (
                                    session.query(Template_settings).filter_by(template_id=template, setting_id=setting.id, suffix=suffix).first()
                                )
                                if template_setting is not None:
                                    value = self._empty_if_none(template_setting.default)

                            if key not in config:
                                config[key] = (
                                    {
                                        "value": value,
                                        "global": True,
                                        "method": "default",
                                        "default": default,
                                        "template": template,
                                    }
                                    if methods
                                    else value
                                )

        return config

    def get_custom_configs(self, *, with_drafts: bool = False, with_data: bool = True, as_dict: bool = False) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
        """Get the custom configs from the database"""
        db_config = self.get_non_default_settings(with_drafts=with_drafts, filtered_settings=("USE_TEMPLATE",))

        with self._db_session() as session:
            services = session.query(Services).with_entities(Services.id, Services.is_draft).all()
            allowed_services = {srv.id for srv in services if with_drafts or not srv.is_draft}

            entities = [
                Custom_configs.service_id,
                Custom_configs.type,
                Custom_configs.name,
                Custom_configs.checksum,
                Custom_configs.method,
                Custom_configs.is_draft,
            ]
            if with_data:
                entities.append(Custom_configs.data)

            custom_configs = []
            for custom_config in session.query(Custom_configs).with_entities(*entities):
                if custom_config.service_id and custom_config.service_id not in allowed_services:
                    continue
                if custom_config.is_draft and not with_drafts:
                    continue

                data = {
                    "service_id": custom_config.service_id,
                    "type": custom_config.type,
                    "name": custom_config.name,
                    "checksum": custom_config.checksum,
                    "method": custom_config.method,
                    "template": None,
                    "is_draft": custom_config.is_draft,
                }
                if with_data:
                    data["data"] = custom_config.data
                custom_configs.append(data)

            if not db_config:
                if as_dict:
                    dict_custom_configs = {}
                    for custom_config in custom_configs:
                        dict_custom_configs[
                            (f"{custom_config['service_id']}_" if custom_config["service_id"] else "") + f"{custom_config['type']}_{custom_config['name']}"
                        ] = custom_config
                    return dict_custom_configs
                return custom_configs

            template_entities = [Template_custom_configs.type, Template_custom_configs.name, Template_custom_configs.checksum]
            if with_data:
                template_entities.append(Template_custom_configs.data)

            # Single-site has no per-service key and renders no service folder, so the template's configs are global there.
            template_keys = (
                {service_id: f"{service_id}_USE_TEMPLATE" for service_id in allowed_services} if db_config.get("MULTISITE") == "yes" else {None: "USE_TEMPLATE"}
            )

            for service_id, key in template_keys.items():
                value = db_config.get(key)
                if value:
                    for template_config in (
                        session.query(Template_custom_configs)
                        .with_entities(*template_entities)
                        .filter_by(template_id=value)
                        .order_by(Template_custom_configs.order)
                    ):
                        config_type = template_config.type.replace("_", "-").replace(".conf", "").strip()
                        # Real custom_configs rows use the underscore enum form while config_type is hyphenated here;
                        # normalize both sides so an overriding row correctly suppresses the template-provided config.
                        normalized_config_type = config_type.replace("-", "_")
                        if not any(
                            custom_config["service_id"] == service_id
                            and custom_config["type"].replace("-", "_") == normalized_config_type
                            and custom_config["name"] == template_config.name
                            for custom_config in custom_configs
                        ):
                            custom_config = {
                                "service_id": service_id,
                                "type": config_type,
                                "name": template_config.name,
                                "checksum": template_config.checksum,
                                "method": "default",
                                "template": value,
                                "is_draft": False,
                            }
                            if with_data:
                                custom_config["data"] = template_config.data
                            custom_configs.append(custom_config)

            if as_dict:
                dict_custom_configs = {}
                for custom_config in custom_configs:
                    dict_custom_configs[
                        (f"{custom_config['service_id']}_" if custom_config["service_id"] else "") + f"{custom_config['type']}_{custom_config['name']}"
                    ] = custom_config
                return dict_custom_configs
            return custom_configs

    def get_custom_config(self, config_type: str, name: str, *, service_id: Optional[str] = None, with_data: bool = True) -> Dict[str, Any]:
        """Get a custom config from the database"""
        config_type = config_type.strip().replace("-", "_").lower()
        with self._db_session() as session:
            entities = [
                Custom_configs.service_id,
                Custom_configs.type,
                Custom_configs.name,
                Custom_configs.checksum,
                Custom_configs.method,
                Custom_configs.is_draft,
            ]
            if with_data:
                entities.append(Custom_configs.data)

            db_config = session.query(Custom_configs).with_entities(*entities).filter_by(service_id=service_id, type=config_type, name=name).first()

        if not db_config:
            service_config = self.get_non_default_settings(with_drafts=True, filtered_settings=("USE_TEMPLATE",))
            # As in get_custom_configs: template configs sit on the services in multisite, and are global in single-site.
            if bool(service_id) == (service_config.get("MULTISITE") == "yes"):
                template_id = service_config.get(f"{service_id}_USE_TEMPLATE" if service_id else "USE_TEMPLATE")
                if template_id:
                    with self._db_session() as session:
                        template_config = session.query(Template_custom_configs).filter_by(template_id=template_id, type=config_type, name=name).first()
                        if template_config:
                            custom_config = {
                                "service_id": service_id,
                                "type": config_type,
                                "name": name,
                                "checksum": template_config.checksum,
                                "method": "default",
                                "template": template_id,
                                "is_draft": False,
                            }
                            if with_data:
                                custom_config["data"] = template_config.data
                            return custom_config
            return {}

        custom_config = {
            "service_id": service_id,
            "type": config_type,
            "name": name,
            "checksum": db_config.checksum,
            "method": db_config.method,
            "template": None,
            "is_draft": getattr(db_config, "is_draft", False),
        }
        if with_data:
            custom_config["data"] = db_config.data

        return custom_config

    def get_custom_config_compatibility_error(self, config_type: str, *, service_id: Optional[str] = None, with_drafts: bool = True) -> str:
        """Return a validation error when a custom config is incompatible with current global settings."""
        normalized_type = config_type.strip().replace("-", "_").lower()
        if normalized_type != "modsec_crs" or service_id in (None, "", "global"):
            return ""

        use_global_crs = self.get_config(global_only=True, methods=False, with_drafts=with_drafts, filtered_settings=("USE_MODSECURITY_GLOBAL_CRS",)).get(
            "USE_MODSECURITY_GLOBAL_CRS", "no"
        )
        if isinstance(use_global_crs, dict):
            use_global_crs = use_global_crs.get("value", "no")

        return self.GLOBAL_CRS_SERVICE_SCOPED_MODSEC_CRS_ERROR if use_global_crs == "yes" else ""

    def upsert_custom_config(self, config_type: str, name: str, config: Dict[str, Any], *, service_id: Optional[str] = None, new: bool = False) -> str:
        """Update or insert a custom config in the database"""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            filters = {
                "type": config_type,
                "name": name,
                "service_id": service_id or None,
            }

            custom_config = session.query(Custom_configs).filter_by(**filters).first()

            data = config["data"].encode("utf-8") if isinstance(config["data"], str) else config["data"]
            checksum = config.get("checksum") or bytes_hash(data, algorithm="sha256")
            is_draft = bool(config.get("is_draft", False))

            if not custom_config:
                session.add(
                    Custom_configs(
                        service_id=config.get("service_id"),
                        type=config["type"],
                        name=config["name"],
                        data=data,
                        checksum=checksum,
                        method=config["method"],
                        is_draft=is_draft,
                    )
                )
            else:
                if new:
                    return "The custom config already exists"
                custom_config.service_id = config.get("service_id")
                custom_config.data = data
                custom_config.checksum = checksum
                custom_config.is_draft = is_draft
                for key in ("type", "name", "method"):
                    if key in config:
                        setattr(custom_config, key, config[key])

            with suppress(ProgrammingError, OperationalError):
                metadata = session.query(Metadata).get(1)
                if metadata is not None:
                    metadata.custom_configs_changed = True
                    metadata.last_custom_configs_change = datetime.now().astimezone()

            try:
                session.commit()
            except BaseException as e:
                return str(e)

        return ""

    def get_services_settings(self, methods: bool = False, with_drafts: bool = False) -> List[Dict[str, Any]]:
        """Get the services' configs from the database"""
        config = self.get_config(methods=methods, with_drafts=with_drafts)
        service_names = config["SERVER_NAME"]["value"].split() if methods else config["SERVER_NAME"].split()
        by_service: Dict[str, Dict[str, Any]] = {name: {} for name in service_names}
        global_settings = {}
        pending: Dict[str, List[str]] = {}
        for key, value in config.items():
            # Service IDs can contain underscores. Preserve every matching prefix in older configurations.
            scoped = False
            pos = key.find("_")
            while pos != -1:
                name = key[:pos]
                if name in by_service:
                    setting = key.replace(f"{name}_", "")
                    by_service[name][setting] = value
                    if setting in config and setting not in global_settings:
                        pending.setdefault(setting, []).append(name)
                    scoped = True
                pos = key.find("_", pos + 1)
            if scoped:
                # The old in-place rename discarded an override if a later service key occupied its new name.
                for owner in pending.pop(key, ()):
                    by_service[owner].pop(key, None)
            else:
                global_settings[key] = value

        if not methods:
            return [global_settings | by_service[name] for name in service_names]

        services = []
        for name in service_names:
            settings = {
                key: {
                    "value": self._empty_if_none(value["value"]),
                    "global": value["global"],
                    "method": value["method"],
                    "default": self._empty_if_none(value["default"]),
                    "template": value["template"],
                }
                for key, value in global_settings.items()
            }
            settings.update(by_service[name])
            services.append(settings)
        return services

    @retry_on_transient_db_errors
    def get_services(self, *, with_drafts: bool = False) -> List[Dict[str, Any]]:
        """Get the services from the database"""
        services = []
        with self._db_session() as session:
            # Fetch all services with their USE_TEMPLATE and SECURITY_MODE settings in a single optimized query
            # This avoids N+1 query problem when loading many services
            template_alias = aliased(Services_settings)
            security_mode_alias = aliased(Services_settings)

            query = (
                session.query(Services)
                .outerjoin(template_alias, (Services.id == template_alias.service_id) & (template_alias.setting_id == "USE_TEMPLATE"))
                .outerjoin(security_mode_alias, (Services.id == security_mode_alias.service_id) & (security_mode_alias.setting_id == "SECURITY_MODE"))
                .with_entities(
                    Services.id,
                    Services.method,
                    Services.is_draft,
                    Services.creation_date,
                    Services.last_update,
                    template_alias.value.label("template"),
                    security_mode_alias.value.label("security_mode"),
                )
            )

            if not with_drafts:
                query = query.filter(Services.is_draft == False)  # noqa: E712

            db_services = query.all()

            # A service with no row of its own inherits the global value, and for USE_TEMPLATE that
            # template is in force at render time (get_config materialises {service}_USE_TEMPLATE
            # for every service). Reporting the missing row as "no template" told the operator the
            # opposite of what the generator does.
            inherited = dict(
                session.query(Global_values.setting_id, Global_values.value).filter(Global_values.setting_id.in_(("USE_TEMPLATE", "SECURITY_MODE"))).all()
            )

        for service in db_services:
            services.append(
                {
                    "id": service.id,
                    "method": service.method,
                    "is_draft": service.is_draft,
                    "creation_date": service.creation_date,
                    "last_update": service.last_update,
                    "template": service.template if service.template is not None else inherited.get("USE_TEMPLATE") or "",
                    "security_mode": service.security_mode or inherited.get("SECURITY_MODE") or "block",
                }
            )

        return services

    @retry_on_transient_db_errors
    def delete_services(self, service_ids: List[str]) -> str:
        """Hard-delete services and all their related rows (settings, custom configs, job caches).

        Bypasses the method-based protection in ``save_config`` and is intended for callers
        that have already authorised the deletion (e.g. the UI deleting a drafted autoconf
        service). Returns an empty string on success, or an error message.
        """
        if not service_ids:
            return ""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            session.query(Services_settings).filter(Services_settings.service_id.in_(service_ids)).delete(synchronize_session=False)
            session.query(Custom_configs).filter(Custom_configs.service_id.in_(service_ids)).delete(synchronize_session=False)
            session.query(Jobs_cache).filter(Jobs_cache.service_id.in_(service_ids)).delete(synchronize_session=False)
            session.query(Services).filter(Services.id.in_(service_ids)).delete(synchronize_session=False)
            self._blob_sweep(session)

            with suppress(ProgrammingError, OperationalError):
                metadata = session.query(Metadata).get(1)
                if metadata is not None:
                    now = datetime.now().astimezone()
                    metadata.custom_configs_changed = True
                    metadata.last_custom_configs_change = now

            try:
                session.commit()
            except BaseException as e:
                return str(e)
        return ""

    def _rename_service_rows(self, session: scoped_session, old_name: str, new_name: str) -> str:
        """Move a service and its dependent rows inside an existing transaction."""
        old_name = old_name.strip()
        new_name = new_name.strip()
        if not old_name or not new_name:
            return "Both the current and new service names are required"

        service = session.query(Services).get(old_name)
        if service is None:
            return f"Service {old_name} doesn't exist"

        if session.query(Services).get(new_name) is not None:
            return f"Service {new_name} already exists"

        # Rename the parent row first so a backend that enforces ON UPDATE CASCADE
        # cascades dependent rows immediately; the explicit updates catch backends
        # that do not enforce foreign keys.
        service.id = new_name
        service.last_update = datetime.now().astimezone()
        session.flush()

        session.query(Services_settings).filter_by(service_id=old_name).update({Services_settings.service_id: new_name}, synchronize_session=False)
        session.query(Custom_configs).filter_by(service_id=old_name).update({Custom_configs.service_id: new_name}, synchronize_session=False)
        session.query(Jobs_cache).filter_by(service_id=old_name).update({Jobs_cache.service_id: new_name}, synchronize_session=False)

        with suppress(ProgrammingError, OperationalError):
            metadata = session.query(Metadata).get(1)
            if metadata is not None:
                now = datetime.now().astimezone()
                metadata.custom_configs_changed = True
                metadata.last_custom_configs_change = now

        return ""

    def rename_service(self, old_name: str, new_name: str) -> str:
        """Rename a service, moving every service-owned row along with it in one transaction.

        Renaming a service must change only its identity, never its content: the
        ``bw_services`` primary key and the ``service_id`` foreign key of its
        dependent rows (per-service settings, custom configs, job cache) are all
        updated in a single database transaction, so a caller renaming a service
        can never end up with the old service gone and its custom configs or job
        cache orphaned/deleted (as happens if a rename is done by rewriting
        SERVER_NAME-prefixed keys through ``save_config``: the old service id
        disappears from the incoming config, which save_config treats as a
        deletion, cascading away its custom configs and job cache).

        Nothing but ``service_id``/``id`` values move: setting values, methods,
        checksums, ``is_draft`` and job cache data/checksums are left untouched.

        Returns an empty string on success, or a human-readable error message on
        failure. On failure nothing is written: the pre-checks below run before any
        statement is issued, and if ``commit()`` itself raises, SQLAlchemy has
        already rolled back the transaction (nothing was flushed to disk).
        """
        old_name = old_name.strip()
        new_name = new_name.strip()
        if not old_name or not new_name:
            return "Both the current and new service names are required"
        if old_name == new_name:
            return ""

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            try:
                err = self._rename_service_rows(session, old_name, new_name)
                if err:
                    return err

                session.commit()
            except BaseException as e:
                with suppress(Exception):
                    session.rollback()
                return str(e)
        return ""

    def add_job_run(self, job_name: str, success: bool, start_date: datetime, end_date: Optional[datetime] = None) -> str:
        """Add a job run."""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            session.add(Jobs_runs(job_name=job_name, success=success, start_date=start_date, end_date=end_date or datetime.now().astimezone()))

            try:
                session.commit()
            except BaseException as e:
                return str(e)
        return ""

    def cleanup_jobs_runs_excess(self, max_runs: int) -> str:
        """Remove excess jobs runs."""
        result = 0
        with self._db_session() as session:
            rows_count = session.query(Jobs_runs).count()
            if rows_count > max_runs:
                records_to_delete = session.query(Jobs_runs.id).order_by(Jobs_runs.end_date.asc()).limit(rows_count - max_runs).all()
                ids_to_delete = [record.id for record in records_to_delete]
                if ids_to_delete:
                    # One DELETE per primary key, like _blob_drop: a ranged DELETE fails with 1020 under MariaDB snapshot
                    # isolation when a job run is inserted between the SELECT above and this statement.
                    table = Jobs_runs.__table__
                    result = session.execute(
                        table.delete().where(table.c.id == bindparam("delete_id")), [{"delete_id": record_id} for record_id in ids_to_delete]
                    ).rowcount

                try:
                    session.commit()
                except BaseException as e:
                    return str(e)
        return f"Removed {result} excess jobs runs"

    def cleanup_expired_ui_sessions(self, max_age_days: int) -> str:
        """Remove UI sessions older than the provided age threshold."""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            cutoff = datetime.now().astimezone() - timedelta(days=max_age_days)

            deleted = session.query(UserSessions).filter(UserSessions.last_activity < cutoff).delete(synchronize_session=False)

            try:
                session.commit()
            except BaseException as e:
                return str(e)

        return f"Removed {deleted} expired UI user sessions"

    def delete_job_cache(
        self, file_name: str, *, job_name: Optional[str] = None, service_id: Optional[str] = None, plugin_id: Optional[str] = None
    ) -> Optional[str]:
        """Delete a job cache file: None means no matching row, an empty string means success, and other strings are errors."""
        job_name = job_name or argv[0].replace(".py", "")
        filters = {"file_name": file_name, "service_id": service_id or None}
        if job_name:
            filters["job_name"] = job_name

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            if plugin_id is not None and not session.query(Jobs).filter_by(name=job_name, plugin_id=plugin_id).first():
                return None

            deleted = session.query(Jobs_cache).filter_by(**filters).delete(synchronize_session=False)
            if not deleted:
                return None

            try:
                self._blob_sweep(session)
                session.commit()
            except BaseException as e:
                return str(e)

        return ""

    def upsert_job_cache(
        self,
        service_id: Optional[str],
        file_name: str,
        data: bytes,
        *,
        job_name: Optional[str] = None,
        checksum: Optional[str] = None,
    ) -> str:
        """Update the plugin cache in the database"""
        return self.upsert_job_caches(
            [{"job_name": job_name or argv[0].replace(".py", ""), "service_id": service_id, "file_name": file_name, "data": data, "checksum": checksum}]
        )

    def upsert_job_caches(self, entries: List[Dict[str, Any]], *, deletions: Sequence[Dict[str, Any]] = ()) -> str:
        """Save and delete cache files in one transaction, or roll back the whole set."""
        if not entries and not deletions:
            return ""
        if self.readonly:
            return "The database is read-only, the changes will not be saved"

        # A caller malformed against this contract is not a database outage: check the keys here so
        # the two are distinguishable, and keep the redaction below for driver errors only.
        for entry in entries:
            missing = {"job_name", "service_id", "file_name", "data", "checksum"}.difference(entry)
            if missing:
                return f"Malformed job cache entry, missing {', '.join(sorted(missing))}"
        for entry in deletions:
            missing = {"job_name", "service_id", "file_name"}.difference(entry)
            if missing:
                return f"Malformed job cache deletion, missing {', '.join(sorted(missing))}"

        try:
            with self._db_session() as session:
                for entry in entries:
                    key = {"job_name": entry["job_name"], "service_id": entry["service_id"] or None, "file_name": entry["file_name"]}
                    cache = session.query(Jobs_cache).filter_by(**key).first()
                    if cache is None:
                        # Flushed empty first: the chunks, when needed, are keyed by the row id.
                        cache = Jobs_cache(**key, data=b"", checksum=entry["checksum"])
                        session.add(cache)
                        session.flush()
                        cache.data = self._blob_store(session, f"bw_jobs_cache:{cache.id}", entry["data"])
                    elif entry["checksum"] is None or cache.checksum != entry["checksum"]:
                        cache.data = self._blob_store(session, f"bw_jobs_cache:{cache.id}", entry["data"])
                        cache.checksum = entry["checksum"]
                    # Unchanged data still refreshes the expiry window.
                    cache.last_update = datetime.now().astimezone()
                for entry in deletions:
                    key = {"job_name": entry["job_name"], "service_id": entry["service_id"] or None, "file_name": entry["file_name"]}
                    session.query(Jobs_cache).filter_by(**key).delete(synchronize_session=False)
                self._blob_sweep(session)
                session.commit()
        except Exception as e:
            # Driver exceptions can embed the cache payload or connection credentials.
            self.logger.error(f"Failed to save job caches ({type(e).__name__})")
            return "An error occurred while saving job caches"
        return ""

    def update_external_plugins(
        self,
        plugins: List[Dict[str, Any]],
        *,
        _type: Literal["external", "ui", "pro"] = "external",
        delete_missing: bool = True,
        only_clear_metadata: bool = False,
        per_plugin_commit: bool = True,
        preserve_ids: Optional[Set[str]] = None,
        staging_root: Optional[Path] = None,
    ) -> str:
        """Update external plugins from the database"""
        to_put = []
        changes = False
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            def _add_ordered(items: List[Any]) -> None:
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

                if buckets["jobs"]:
                    session.add_all(buckets["jobs"])
                # One page per flush: MariaDB's INSERT ... RETURNING otherwise batches every page into one statement.
                for page in buckets["plugin_pages"]:
                    session.add(page)
                    session.flush()
                if buckets["cli_commands"]:
                    session.add_all(buckets["cli_commands"])
                if buckets["other"]:
                    session.add_all(buckets["other"])

            db_plugins = session.query(Plugins).with_entities(Plugins.id).filter_by(type=_type).all()

            db_ids = []
            if delete_missing and db_plugins:
                db_ids = [plugin.id for plugin in db_plugins]
                ids = [plugin["id"] for plugin in plugins]
                missing_ids = [plugin for plugin in db_ids if plugin not in ids and plugin not in (preserve_ids or ())]

                # Never cascade-delete a pro plugin just because it's absent from the incoming list
                # (a transient disk/glob gap during re-ingest); that wipes UI-set values via
                # Plugins -> Settings -> Global_values. Pro removal only happens via only_clear_metadata.
                if missing_ids and _type == "pro" and not only_clear_metadata:
                    self.logger.warning(
                        f"Refusing to cascade-delete {len(missing_ids)} pro plugin(s) absent from the incoming list "
                        f"(likely a transient disk/glob gap); preserving their settings and user values. "
                        f"missing={sorted(missing_ids)}"
                    )
                    missing_ids = []

                if missing_ids:
                    # Data-loss guard: refuse the destructive plugin-wide cascade (Settings +
                    # Global_values + Services_settings + Jobs + Templates + Plugin_pages) when
                    # the incoming plugins list is entirely empty. An empty list almost always
                    # signals a transient failure at the caller — a filesystem glob race during
                    # `check_plugin_changes`, a read-only database window that returned no data,
                    # a download job that failed after a `clean_pro_plugins` call — rather than a
                    # legitimate mass-uninstall. Callers that genuinely want to wipe everything
                    # should use `only_clear_metadata=True`, which is the explicit clean-up path
                    # and is not affected by this guard.
                    if not only_clear_metadata and not ids:
                        self.logger.warning(
                            f"Refusing to cascade-delete {len(missing_ids)} {_type} plugin(s) via "
                            f"delete_missing=True because the incoming plugins list is empty. "
                            f"Aborting update_external_plugins to prevent catastrophic data loss. "
                            f"Use only_clear_metadata=True for explicit wipe operations. "
                            f"missing_ids={sorted(missing_ids)}"
                        )
                        return ""

                    changes = True
                    # Remove plugins that are no longer in the list
                    if not only_clear_metadata:
                        session.query(Plugins).filter(Plugins.id.in_(missing_ids)).delete()

                        session.query(Plugin_pages).filter(Plugin_pages.plugin_id.in_(missing_ids)).delete()
                        session.query(Bw_cli_commands).filter(Bw_cli_commands.plugin_id.in_(missing_ids)).delete()

                        for plugin_job in session.query(Jobs).with_entities(Jobs.name).filter(Jobs.plugin_id.in_(missing_ids)):
                            session.query(Jobs_runs).filter(Jobs_runs.job_name == plugin_job.name).delete()
                            session.query(Jobs_cache).filter(Jobs_cache.job_name == plugin_job.name).delete()
                            session.query(Jobs).filter(Jobs.name == plugin_job.name).delete()

                        for plugin_setting in session.query(Settings).with_entities(Settings.id).filter(Settings.plugin_id.in_(missing_ids)):
                            session.query(Selects).filter(Selects.setting_id == plugin_setting.id).delete()
                            session.query(Services_settings).filter(Services_settings.setting_id == plugin_setting.id).delete()
                            session.query(Global_values).filter(Global_values.setting_id == plugin_setting.id).delete()
                            session.query(Settings).filter(Settings.id == plugin_setting.id).delete()

                        for plugin_template in session.query(Templates).with_entities(Templates.id).filter(Templates.plugin_id.in_(missing_ids)):
                            session.query(Template_steps).filter(Template_steps.template_id == plugin_template.id).delete()
                            session.query(Template_settings).filter(Template_settings.template_id == plugin_template.id).delete()
                            session.query(Template_custom_configs).filter(Template_custom_configs.template_id == plugin_template.id).delete()
                            session.query(Templates).filter(Templates.id == plugin_template.id).delete()
                    else:
                        session.query(Plugins).filter(Plugins.id.in_(missing_ids)).update({Plugins.data: None, Plugins.checksum: None})
                        # Pro license loss/downgrade: drop the custom UI page so the stale DB blob
                        # (template.html + actions.py) can no longer be served or executed.
                        # Settings, Global_values, Services_settings, Jobs, Jobs_cache and Templates
                        # are deliberately preserved so user values survive a re-license.
                        session.query(Plugin_pages).filter(Plugin_pages.plugin_id.in_(missing_ids)).delete()

                    if per_plugin_commit:
                        try:
                            session.commit()
                        except BaseException as e:
                            return str(e)

            db_settings = [setting.id for setting in session.query(Settings).with_entities(Settings.id)]

            for plugin in plugins:
                local_to_put = []
                settings = plugin.pop("settings", {})
                jobs = plugin.pop("jobs", [])
                page = plugin.pop("page", False)
                commands = plugin.pop("bwcli", {})
                if not isinstance(commands, dict):
                    commands = {}
                plugin["type"] = _type
                db_plugin = (
                    session.query(Plugins)
                    .with_entities(
                        Plugins.name,
                        Plugins.stream,
                        Plugins.description,
                        Plugins.version,
                        Plugins.method,
                        Plugins.checksum,
                        Plugins.type,
                    )
                    .filter_by(id=plugin["id"])
                    .first()
                )

                if staging_root is not None:
                    plugin_path = staging_root / plugin["id"]
                else:
                    plugin_path = Path(sep, "var", "tmp", "bunkerweb", "ui", plugin["id"])
                    if not plugin_path.is_dir():
                        installed_root = Path(sep, "etc", "bunkerweb")
                        if _type != "external":
                            installed_root = installed_root / "pro"
                        plugin_path = installed_root / "plugins" / plugin["id"]

                if db_plugin:
                    if plugin["method"] not in (db_plugin.method, "autoconf"):
                        self.logger.warning(f'Plugin "{plugin["id"]}" already exists, but the method is different, skipping update')
                        continue

                    if db_plugin.type not in ("external", "ui", "pro"):
                        self.logger.warning(
                            f"Plugin \"{plugin['id']}\" is not {_type}, skipping update (updating a non-external, non-ui or non-pro plugin is forbidden for security reasons)",  # noqa: E501
                        )
                        continue

                    updates = {}

                    if plugin["stream"] != db_plugin.stream:
                        updates[Plugins.stream] = plugin["stream"]

                    if plugin["name"] != db_plugin.name:
                        updates[Plugins.name] = plugin["name"]

                    if plugin["description"] != db_plugin.description:
                        updates[Plugins.description] = plugin["description"]

                    if plugin["version"] != db_plugin.version:
                        updates[Plugins.version] = plugin["version"]

                    if plugin["method"] != db_plugin.method:
                        updates[Plugins.method] = plugin["method"]

                    if plugin.get("checksum") != db_plugin.checksum:
                        updates[Plugins.checksum] = plugin.get("checksum")
                        updates[Plugins.data] = self._blob_store(session, f"bw_plugins:{plugin['id']}", plugin.get("data"))

                    if plugin.get("type") != db_plugin.type:
                        updates[Plugins.type] = plugin.get("type")

                    if updates:
                        changes = True
                        session.query(Plugins).filter(Plugins.id == plugin["id"]).update(updates)

                    db_ids = [setting.id for setting in session.query(Settings).with_entities(Settings.id).filter_by(plugin_id=plugin["id"])]
                    setting_ids = [setting for setting in settings]
                    missing_ids = [setting for setting in db_ids if setting not in setting_ids]

                    if missing_ids:
                        # Data-loss guard: same-content reinstalls must never wipe user-set values.
                        # We detect them by comparing the freshly-computed plugin checksum against
                        # the one currently stored in the database. Identical checksums mean the
                        # plugin archive is byte-for-byte the same as what we already have — i.e. a
                        # spurious re-ingest (non-deterministic tar false positive, idempotent
                        # re-upload, download-plugins re-run, etc.). A genuine plugin update always
                        # changes the archive bytes, which flips the checksum and lets the cleanup
                        # proceed to prune settings that have been truly removed from plugin.json.
                        # The check is method-agnostic on purpose: checksum equality is a stronger
                        # signal than any caller-supplied method/version string.
                        incoming_checksum = plugin.get("checksum")
                        db_checksum = db_plugin.checksum
                        preserve_missing = bool(incoming_checksum) and bool(db_checksum) and incoming_checksum == db_checksum

                        if preserve_missing:
                            missing_preview = sorted(missing_ids)[:10]
                            overflow = f" ... (+{len(missing_ids) - 10} more)" if len(missing_ids) > 10 else ""
                            self.logger.info(
                                f"Plugin {plugin['id']!r} re-ingested with an identical checksum; "
                                f"preserving {len(missing_ids)} existing setting(s) to avoid data loss "
                                f"(missing from plugin.json: {missing_preview}{overflow})"
                            )
                        else:
                            changes = True
                            # Remove settings that are no longer in the list
                            session.query(Settings).filter(Settings.id.in_(missing_ids)).delete()
                            session.query(Selects).filter(Selects.setting_id.in_(missing_ids)).delete()
                            session.query(Multiselects).filter(Multiselects.setting_id.in_(missing_ids)).delete()
                            session.query(Services_settings).filter(Services_settings.setting_id.in_(missing_ids)).delete()
                            session.query(Global_values).filter(Global_values.setting_id.in_(missing_ids)).delete()
                            session.query(Template_settings).filter(Template_settings.setting_id.in_(missing_ids)).delete()

                    order = 0
                    plugin_settings = set()
                    for setting, value in settings.items():
                        value.update({"plugin_id": plugin["id"], "name": value["id"], "id": setting})
                        plugin_settings.add(setting)

                        db_setting = (
                            session.query(Settings)
                            .with_entities(
                                Settings.name,
                                Settings.context,
                                Settings.default,
                                Settings.help,
                                Settings.label,
                                Settings.regex,
                                Settings.type,
                                Settings.multiple,
                                Settings.separator,
                                Settings.accept,
                                Settings.order,
                            )
                            .filter_by(id=setting)
                            .first()
                        )

                        if setting not in db_ids or not db_setting:
                            changes = True
                            for sel_order, select in enumerate(value.pop("select", []), start=1):
                                local_to_put.append(Selects(setting_id=value["id"], value=self._empty_if_none(select), order=sel_order))

                            for msel_order, multiselect in enumerate(value.pop("multiselect", []), start=1):
                                if isinstance(multiselect, dict):
                                    local_to_put.append(
                                        Multiselects(
                                            setting_id=setting,
                                            option_id=multiselect.get("id", ""),
                                            label=multiselect.get("label", ""),
                                            value=self._empty_if_none(multiselect.get("value", "")),
                                            order=msel_order,
                                        )
                                    )

                            local_to_put.append(Settings(**value | {"order": order}))
                        else:
                            updates = {}

                            if value["name"] != db_setting.name:
                                updates[Settings.name] = value["name"]

                            if value["context"] != db_setting.context:
                                updates[Settings.context] = value["context"]

                            if value["default"] != db_setting.default:
                                updates[Settings.default] = value["default"]

                            if value["help"] != db_setting.help:
                                updates[Settings.help] = value["help"]

                            if value["label"] != db_setting.label:
                                updates[Settings.label] = value["label"]

                            if value["regex"] != db_setting.regex:
                                updates[Settings.regex] = value["regex"]

                            if value["type"] != db_setting.type:
                                updates[Settings.type] = value["type"]

                            if value.get("multiple") != db_setting.multiple:
                                updates[Settings.multiple] = value.get("multiple")

                            if value.get("separator") != db_setting.separator:
                                updates[Settings.separator] = value.get("separator")

                            if value.get("accept") != db_setting.accept:
                                updates[Settings.accept] = value.get("accept")

                            if order != db_setting.order:
                                updates[Settings.order] = order

                            if updates:
                                changes = True
                                session.query(Settings).filter(Settings.id == setting).update(updates)

                            db_values = [
                                (self._empty_if_none(select.value), select.order)
                                for select in session.query(Selects)
                                .with_entities(Selects.value, Selects.order)
                                .filter_by(setting_id=setting)
                                .order_by(Selects.order)
                            ]
                            select_values = [(self._empty_if_none(select), order) for order, select in enumerate(value.get("select", []), start=1)]
                            different_values = db_values != select_values

                            if different_values:
                                changes = True
                                # Remove old selects
                                session.query(Selects).filter(Selects.setting_id == setting).delete()
                                # Add new selects with the new values
                                for sel_order, select in enumerate(value.get("select", []), start=1):
                                    local_to_put.append(Selects(setting_id=setting, value=self._empty_if_none(select), order=sel_order))

                            # Handle multiselects
                            db_multiselect_values = [
                                (msel.option_id, msel.label, self._empty_if_none(msel.value), msel.order)
                                for msel in session.query(Multiselects)
                                .with_entities(Multiselects.option_id, Multiselects.label, Multiselects.value, Multiselects.order)
                                .filter_by(setting_id=setting)
                                .order_by(Multiselects.order)
                            ]
                            multiselect_values = [
                                (msel.get("id", ""), msel.get("label", ""), self._empty_if_none(msel.get("value", "")), order)
                                for order, msel in enumerate(value.get("multiselect", []), start=1)
                                if isinstance(msel, dict)
                            ]
                            different_multiselect_values = db_multiselect_values != multiselect_values

                            if different_multiselect_values:
                                changes = True
                                # Remove old multiselects
                                session.query(Multiselects).filter(Multiselects.setting_id == setting).delete()
                                # Add new multiselects with the new values
                                for msel_order, multiselect in enumerate(value.get("multiselect", []), start=1):
                                    if isinstance(multiselect, dict):
                                        local_to_put.append(
                                            Multiselects(
                                                setting_id=setting,
                                                option_id=multiselect.get("id", ""),
                                                label=multiselect.get("label", ""),
                                                value=self._empty_if_none(multiselect.get("value", "")),
                                                order=msel_order,
                                            )
                                        )

                        order += 1

                    db_names = [job.name for job in session.query(Jobs).with_entities(Jobs.name).filter_by(plugin_id=plugin["id"])]
                    job_names = [job["name"] for job in jobs]
                    missing_names = [job for job in db_names if job not in job_names]

                    if missing_names:
                        changes = True
                        # Remove jobs that are no longer in the list
                        session.query(Jobs).filter(Jobs.name.in_(missing_names)).delete()
                        session.query(Jobs_cache).filter(Jobs_cache.job_name.in_(missing_names)).delete()
                        session.query(Jobs_runs).filter(Jobs_runs.job_name.in_(missing_names)).delete()

                    for job in jobs:
                        db_job = (
                            session.query(Jobs)
                            .with_entities(Jobs.file_name, Jobs.every, Jobs.reload, Jobs.run_async)
                            .filter_by(name=job["name"], plugin_id=plugin["id"])
                            .first()
                        )

                        if job["name"] not in db_names or not db_job:
                            changes = True
                            job["file_name"] = job.pop("file")
                            job["reload"] = job.get("reload", False)
                            job["run_async"] = job.pop("async", False)
                            local_to_put.append(Jobs(plugin_id=plugin["id"], **job))
                        else:
                            updates = {}

                            if job["file"] != db_job.file_name:
                                updates[Jobs.file_name] = job["file"]

                            if job["every"] != db_job.every:
                                updates[Jobs.every] = job["every"]

                            if job.get("reload", False) != db_job.reload:
                                updates[Jobs.reload] = job.get("reload", False)

                            if job.get("async", False) != db_job.run_async:
                                updates[Jobs.run_async] = job.get("async", False)

                            if updates:
                                changes = True
                                session.query(Jobs_runs).filter(Jobs_runs.job_name == job["name"]).delete()
                                session.query(Jobs_cache).filter(Jobs_cache.job_name == job["name"]).delete()
                                session.query(Jobs).filter(Jobs.name == job["name"]).update(updates)

                    path_ui = plugin_path.joinpath("ui")

                    db_plugin_page = session.query(Plugin_pages).with_entities(Plugin_pages.checksum).filter_by(plugin_id=plugin["id"]).first()
                    remove = not path_ui.is_dir() and db_plugin_page

                    if path_ui.is_dir():
                        try:
                            plugin_page_content = create_plugin_tar_gz(path_ui)
                            checksum = bytes_hash(plugin_page_content, algorithm="sha256")
                            content = plugin_page_content.getvalue()
                        except (FileNotFoundError, OSError) as e:
                            self.logger.warning(f"Some files in {path_ui} could not be archived: {e}")
                            continue

                        if not db_plugin_page:
                            changes = True
                            content = self._blob_store(session, f"bw_plugin_pages:{plugin['id']}", content)
                            local_to_put.append(Plugin_pages(plugin_id=plugin["id"], data=content, checksum=checksum))
                        elif checksum != db_plugin_page.checksum:
                            changes = True
                            content = self._blob_store(session, f"bw_plugin_pages:{plugin['id']}", content)
                            session.query(Plugin_pages).filter(Plugin_pages.plugin_id == plugin["id"]).update(
                                {Plugin_pages.data: content, Plugin_pages.checksum: checksum}
                            )

                    if db_plugin_page and remove:
                        changes = True
                        session.query(Plugin_pages).filter(Plugin_pages.plugin_id == plugin["id"]).delete()

                    db_names = [
                        command.name for command in session.query(Bw_cli_commands).with_entities(Bw_cli_commands.name).filter_by(plugin_id=plugin["id"])
                    ]
                    missing_names = [command for command in db_names if command not in commands]

                    if missing_names:
                        # Remove commands that are no longer in the list
                        session.query(Bw_cli_commands).filter(Bw_cli_commands.name.in_(missing_names), Bw_cli_commands.plugin_id == plugin["id"]).delete()

                    for command, file_name in commands.items():
                        db_command = (
                            session.query(Bw_cli_commands).with_entities(Bw_cli_commands.file_name).filter_by(name=command, plugin_id=plugin["id"]).first()
                        )
                        command_path = plugin_path.joinpath("bwcli", file_name)

                        if command not in db_names or not db_command:
                            if not command_path.is_file():
                                self.logger.warning(
                                    f'Plugin "{plugin["id"]}"\'s Command "{command}"\'s file "{file_name}" does not exist in the plugin directory, skipping it'
                                )
                                continue

                            changes = True
                            local_to_put.append(Bw_cli_commands(name=command, plugin_id=plugin["id"], file_name=file_name))
                        else:
                            updates = {}

                            if file_name != db_command.file_name:
                                updates[Bw_cli_commands.file_name] = file_name

                            if updates:
                                changes = True
                                if not command_path.is_file():
                                    session.query(Bw_cli_commands).filter_by(name=command, plugin_id=plugin["id"]).delete()
                                    continue
                                session.query(Bw_cli_commands).filter_by(name=command, plugin_id=plugin["id"]).update(updates)

                    db_names = [template.id for template in session.query(Templates).with_entities(Templates.id).filter_by(plugin_id=plugin["id"])]
                    templates_path = plugin_path.joinpath("templates")

                    if templates_path.is_dir():
                        saved_templates = set()
                        for template_file in templates_path.iterdir():
                            if template_file.is_dir():
                                continue

                            try:
                                template_data = loads(template_file.read_text())
                            except JSONDecodeError:
                                self.logger.error(
                                    f"{plugin.get('type', 'core').title()} Plugin \"{plugin['id']}\"'s Template file \"{template_file}\" is not a valid JSON file"
                                )
                                continue

                            template_id = template_file.stem

                            db_template = session.query(Templates).with_entities(Templates.id).filter_by(id=template_id, plugin_id=plugin["id"]).first()

                            if not db_template:
                                changes = True
                                current_time = datetime.now().astimezone()
                                local_to_put.append(
                                    Templates(
                                        id=template_id,
                                        plugin_id=plugin["id"],
                                        name=template_data.get("name", template_id),
                                        method=plugin["method"],
                                        creation_date=current_time,
                                        last_update=current_time,
                                    )
                                )

                            saved_templates.add(template_id)

                            db_ids = [step.id for step in session.query(Template_steps).with_entities(Template_steps.id).filter_by(template_id=template_id)]
                            missing_ids = [x for x in db_ids if x > len(template_data.get("steps", []))]

                            if missing_ids:
                                changes = True
                                session.query(Template_settings).filter(
                                    Template_settings.template_id == template_id, Template_settings.step_id.in_(missing_ids)
                                ).delete()
                                session.query(Template_custom_configs).filter(
                                    Template_custom_configs.template_id == template_id, Template_custom_configs.step_id.in_(missing_ids)
                                ).delete()
                                session.query(Template_steps).filter(Template_steps.template_id == template_id, Template_steps.id.in_(missing_ids)).delete()

                            steps_settings = {}
                            steps_configs = {}
                            for step_id, step in enumerate(template_data.get("steps", []), start=1):
                                db_step = (
                                    session.query(Template_steps)
                                    .with_entities(Template_steps.id, Template_steps.title, Template_steps.subtitle)
                                    .filter_by(id=step_id, template_id=template_id)
                                    .first()
                                )
                                if not db_step:
                                    changes = True
                                    local_to_put.append(Template_steps(id=step_id, template_id=template_id, title=step["title"], subtitle=step["subtitle"]))
                                else:
                                    updates = {}

                                    if step["title"] != db_step.title:
                                        updates[Template_steps.title] = step["title"]

                                    if step["subtitle"] != db_step.subtitle:
                                        updates[Template_steps.subtitle] = step["subtitle"]

                                    if updates:
                                        changes = True
                                        session.query(Template_steps).filter_by(id=db_step.id, template_id=template_id).update(updates)

                                for setting in step.get("settings", []):
                                    if step_id not in steps_settings:
                                        steps_settings[step_id] = []
                                    steps_settings[step_id].append(setting)

                                for config in step.get("configs", []):
                                    if step_id not in steps_configs:
                                        steps_configs[step_id] = []
                                    steps_configs[step_id].append(config)

                            db_template_settings = {
                                (
                                    f"{template_setting.setting_id}_{template_setting.suffix}" if template_setting.suffix else template_setting.setting_id
                                ): template_setting.id
                                for template_setting in session.query(Template_settings)
                                .with_entities(Template_settings.id, Template_settings.setting_id, Template_settings.suffix)
                                .filter_by(template_id=template_id)
                                .order_by(Template_settings.order)
                            }
                            missing_ids = [row_id for setting, row_id in db_template_settings.items() if setting not in template_data.get("settings", {})]

                            if missing_ids:
                                changes = True
                                session.query(Template_settings).filter(Template_settings.id.in_(missing_ids)).delete()

                            order = 0
                            for setting, default in template_data.get("settings", {}).items():
                                setting_id, suffix = setting.rsplit("_", 1) if self.SUFFIX_RX.search(setting) else (setting, None)
                                if suffix is not None:
                                    suffix = int(suffix)
                                else:
                                    suffix = 0

                                if setting_id in self.RESTRICTED_TEMPLATE_SETTINGS:
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" is restricted, skipping it'
                                    )
                                    session.query(Template_settings).filter_by(template_id=template_id, setting_id=setting_id, suffix=suffix).delete()
                                    continue
                                elif setting_id not in plugin_settings and setting_id not in db_settings:
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" does not exist, skipping it'
                                    )
                                    session.query(Template_settings).filter_by(template_id=template_id, setting_id=setting_id, suffix=suffix).delete()
                                    continue

                                success, err = self.is_valid_setting(setting_id, value=default, multisite=True, session=session)
                                if not success:
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" is not a valid template setting ({err}), skipping it'
                                    )
                                    session.query(Template_settings).filter_by(template_id=template_id, setting_id=setting_id, suffix=suffix).delete()
                                    continue

                                step_id = None
                                for step, settings in steps_settings.items():
                                    if setting in settings:
                                        step_id = step
                                        break

                                if not step_id:
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" doesn\'t belong to a step, skipping it'
                                    )
                                    continue

                                template_setting = (
                                    session.query(Template_settings)
                                    .with_entities(
                                        Template_settings.id,
                                        Template_settings.step_id,
                                        Template_settings.default,
                                        Template_settings.order,
                                    )
                                    .filter_by(template_id=template_id, setting_id=setting_id, step_id=step_id, suffix=suffix)
                                    .first()
                                )

                                if not template_setting:
                                    changes = True
                                    local_to_put.append(
                                        Template_settings(
                                            template_id=template_id,
                                            setting_id=setting_id,
                                            step_id=step_id,
                                            suffix=suffix,
                                            default=default,
                                            order=order,
                                        )
                                    )
                                elif step_id != template_setting.step_id or default != template_setting.default or order != template_setting.order:
                                    changes = True
                                    session.query(Template_settings).filter_by(id=template_setting.id).update(
                                        {
                                            Template_settings.step_id: step_id,
                                            Template_settings.default: default,
                                            Template_settings.order: order,
                                        }
                                    )

                                order += 1

                            db_template_configs = {
                                f"{config.type.replace('_', '-')}/{config.name}.conf": config.id
                                for config in session.query(Template_custom_configs)
                                .with_entities(Template_custom_configs.id, Template_custom_configs.type, Template_custom_configs.name)
                                .filter_by(template_id=template_id)
                                .order_by(Template_custom_configs.order)
                            }
                            missing_ids = [row_id for config, row_id in db_template_configs.items() if config not in template_data.get("configs", [])]

                            if missing_ids:
                                changes = True
                                session.query(Template_custom_configs).filter(Template_custom_configs.id.in_(missing_ids)).delete()

                            order = 0
                            for config in template_data.get("configs", []):
                                try:
                                    config_type, config_name = config.split("/", 1)
                                except ValueError:
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" is invalid, skipping it'
                                    )
                                    continue

                                if config_type.replace("-", "_") not in self.MULTISITE_CUSTOM_CONFIG_TYPES:
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" is not a valid type, skipping it'
                                    )
                                    continue

                                if not templates_path.joinpath(template_id, "configs", config_type, config_name).is_file():
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" does not exist, skipping it'
                                    )
                                    continue

                                content = templates_path.joinpath(template_id, "configs", config_type, config_name).read_bytes()
                                config_type = config_type.strip().replace("-", "_").lower()
                                checksum = bytes_hash(content, algorithm="sha256")
                                config_name = config_name.removesuffix(".conf")

                                step_id = None
                                for step, configs in steps_configs.items():
                                    if config in configs:
                                        step_id = step
                                        break

                                if not step_id:
                                    self.logger.error(
                                        f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" doesn\'t belong to a step, skipping it'
                                    )
                                    continue

                                template_config = (
                                    session.query(Template_custom_configs)
                                    .with_entities(
                                        Template_custom_configs.id,
                                        Template_custom_configs.step_id,
                                        Template_custom_configs.checksum,
                                        Template_custom_configs.order,
                                    )
                                    .filter_by(template_id=template_id, step_id=step_id, type=config_type, name=config_name)
                                    .first()
                                )

                                if not template_config:
                                    changes = True
                                    local_to_put.append(
                                        Template_custom_configs(
                                            template_id=template_id,
                                            step_id=step_id,
                                            type=config_type,
                                            name=config_name,
                                            data=content,
                                            checksum=checksum,
                                            order=order,
                                        )
                                    )
                                elif step_id != template_config.step_id or checksum != template_config.checksum or order != template_config.order:
                                    changes = True
                                    session.query(Template_custom_configs).filter_by(id=template_config.id).update(
                                        {
                                            Template_custom_configs.step_id: step_id,
                                            Template_custom_configs.data: content,
                                            Template_custom_configs.checksum: checksum,
                                            Template_custom_configs.order: order,
                                        }
                                    )

                                order += 1

                        for template in db_names:
                            if template not in saved_templates:
                                changes = True
                                session.query(Template_steps).filter_by(template_id=template).delete()
                                session.query(Template_settings).filter_by(template_id=template).delete()
                                session.query(Template_custom_configs).filter_by(template_id=template).delete()
                                session.query(Templates).filter_by(id=template, plugin_id=plugin["id"]).delete()

                    elif db_names:
                        self.logger.warning(f'Plugin "{plugin["id"]}"\'s templates directory does not exist, removing all templates')
                        for template in db_names:
                            session.query(Templates).filter_by(id=template, plugin_id=plugin["id"]).delete()
                            session.query(Template_steps).filter_by(template_id=template).delete()
                            session.query(Template_settings).filter_by(template_id=template).delete()
                            session.query(Template_custom_configs).filter_by(template_id=template).delete()

                    try:
                        if per_plugin_commit:
                            if local_to_put:
                                _add_ordered(local_to_put)
                            # Commit also captures any .update() / .delete() executed above.
                            session.commit()
                        else:
                            to_put.extend(local_to_put)
                    except BaseException as e:
                        session.rollback()
                        return str(e)

                    continue

                changes = True
                local_to_put.append(
                    Plugins(
                        id=plugin["id"],
                        name=plugin["name"],
                        description=plugin["description"],
                        version=plugin["version"],
                        stream=plugin["stream"],
                        type=_type,
                        method=plugin["method"],
                        data=self._blob_store(session, f"bw_plugins:{plugin['id']}", plugin.get("data")),
                        checksum=plugin.get("checksum"),
                    )
                )

                order = 0
                plugin_settings = set()
                for setting, value in settings.items():
                    db_setting = session.query(Settings).filter_by(id=setting).first()

                    if db_setting is not None:
                        self.logger.warning(f"A setting with id {setting} already exists, therefore it will not be added.")
                        continue

                    value.update({"plugin_id": plugin["id"], "name": value["id"], "id": setting})

                    for sel_order, select in enumerate(value.pop("select", []), start=1):
                        local_to_put.append(Selects(setting_id=value["id"], value=self._empty_if_none(select), order=sel_order))

                    for msel_order, multiselect in enumerate(value.pop("multiselect", []), start=1):
                        if isinstance(multiselect, dict):
                            local_to_put.append(
                                Multiselects(
                                    setting_id=value["id"],
                                    option_id=multiselect.get("id", ""),
                                    label=multiselect.get("label", ""),
                                    value=self._empty_if_none(multiselect.get("value", "")),
                                    order=msel_order,
                                )
                            )

                    local_to_put.append(Settings(**value | {"order": order}))
                    order += 1
                    plugin_settings.add(setting)

                for job in jobs:
                    db_job = session.query(Jobs).filter_by(name=job["name"], plugin_id=plugin["id"]).first()

                    if db_job is not None:
                        self.logger.warning(f"A job with the name {job['name']} already exists in the database, therefore it will not be added.")
                        continue

                    job["file_name"] = job.pop("file")
                    job["reload"] = job.get("reload", False)
                    job["run_async"] = job.pop("async", False)
                    local_to_put.append(Jobs(plugin_id=plugin["id"], **job))

                if page:
                    path_ui = plugin_path.joinpath("ui")
                    if path_ui.is_dir():
                        try:
                            plugin_page_content = create_plugin_tar_gz(path_ui)
                            checksum = bytes_hash(plugin_page_content, algorithm="sha256")
                            content = self._blob_store(session, f"bw_plugin_pages:{plugin['id']}", plugin_page_content.getvalue())
                            local_to_put.append(Plugin_pages(plugin_id=plugin["id"], data=content, checksum=checksum))
                        except (FileNotFoundError, OSError) as e:
                            self.logger.warning(f"Some files in {path_ui} could not be archived: {e}")

                for command, file_name in commands.items():
                    if not plugin_path.joinpath("bwcli", file_name).is_file():
                        self.logger.warning(f'Command "{command}"\'s file "{file_name}" does not exist in the plugin directory, skipping it')
                        continue

                    local_to_put.append(Bw_cli_commands(name=command, plugin_id=plugin["id"], file_name=file_name))

                templates_path = plugin_path.joinpath("templates")

                if templates_path.is_dir():
                    for template_file in plugin_path.joinpath("templates").iterdir():
                        if template_file.is_dir():
                            continue

                        try:
                            template_data = loads(template_file.read_text())
                        except JSONDecodeError:
                            self.logger.error(f'Template file "{template_file}" is not a valid JSON file')
                            continue

                        template_id = template_file.stem
                        current_time = datetime.now().astimezone()

                        local_to_put.append(
                            Templates(
                                id=template_id,
                                plugin_id=plugin["id"],
                                name=template_data.get("name", template_id),
                                method=plugin["method"],
                                creation_date=current_time,
                                last_update=current_time,
                            )
                        )

                        steps_settings = {}
                        steps_configs = {}
                        for step_id, step in enumerate(template_data.get("steps", []), start=1):
                            local_to_put.append(Template_steps(id=step_id, template_id=template_id, title=step["title"], subtitle=step["subtitle"]))

                            for setting in step.get("settings", []):
                                if step_id not in steps_settings:
                                    steps_settings[step_id] = []
                                steps_settings[step_id].append(setting)

                            for config in step.get("configs", []):
                                if step_id not in steps_configs:
                                    steps_configs[step_id] = []
                                steps_configs[step_id].append(config)

                        order = 0
                        for setting, default in template_data.get("settings", {}).items():
                            setting_id, suffix = setting.rsplit("_", 1) if self.SUFFIX_RX.search(setting) else (setting, None)
                            if suffix is not None:
                                suffix = int(suffix)
                            else:
                                suffix = 0

                            if setting_id in self.RESTRICTED_TEMPLATE_SETTINGS:
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" is restricted, skipping it'
                                )
                                continue
                            elif setting_id not in plugin_settings and setting_id not in db_settings:
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" does not exist, skipping it'
                                )
                                continue

                            success, err = self.is_valid_setting(setting_id, value=default, multisite=True, session=session)
                            if not success:
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" is not a valid template setting ({err}), skipping it'
                                )
                                continue

                            step_id = None
                            for step, settings in steps_settings.items():
                                if setting in settings:
                                    step_id = step
                                    break

                            if not step_id:
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Setting "{setting}" doesn\'t belong to a step, skipping it'
                                )
                                continue

                            local_to_put.append(
                                Template_settings(
                                    template_id=template_id,
                                    setting_id=setting_id,
                                    step_id=step_id,
                                    default=default,
                                    suffix=suffix,
                                    order=order,
                                )
                            )
                            order += 1

                        order = 0
                        for config in template_data.get("configs", []):
                            try:
                                config_type, config_name = config.split("/", 1)
                            except ValueError:
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" is invalid, skipping it'
                                )
                                continue

                            if config_type.replace("-", "_") not in self.MULTISITE_CUSTOM_CONFIG_TYPES:
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" is not a valid type, skipping it'
                                )
                                continue

                            if not templates_path.joinpath(template_id, "configs", config_type, config_name).is_file():
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" does not exist, skipping it'
                                )
                                continue

                            content = templates_path.joinpath(template_id, "configs", config_type, config_name).read_bytes()
                            config_type = config_type.strip().replace("-", "_").lower()
                            checksum = bytes_hash(content, algorithm="sha256")
                            config_name = config_name.removesuffix(".conf")

                            step_id = None
                            for step, configs in steps_configs.items():
                                if config in configs:
                                    step_id = step
                                    break

                            if not step_id:
                                self.logger.error(
                                    f'{plugin.get("type", "core").title()} Plugin "{plugin["id"]}"\'s Template "{template_id}"\'s Custom config "{config}" doesn\'t belong to a step, skipping it'
                                )
                                continue

                            local_to_put.append(
                                Template_custom_configs(
                                    template_id=template_id,
                                    step_id=step_id,
                                    type=config_type,
                                    name=config_name,
                                    data=content,
                                    checksum=checksum,
                                    order=order,
                                )
                            )
                            order += 1

                try:
                    if per_plugin_commit:
                        if local_to_put:
                            _add_ordered(local_to_put)
                        # Commit also captures any .update() / .delete() executed above.
                        session.commit()
                    else:
                        to_put.extend(local_to_put)
                except BaseException as e:
                    session.rollback()
                    return str(e)

            if changes:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        if _type in ("external", "ui"):
                            metadata.external_plugins_changed = True
                            metadata.last_external_plugins_change = datetime.now().astimezone()
                            metadata.reload_ui_plugins = True
                        elif _type == "pro":
                            metadata.pro_plugins_changed = True
                            metadata.last_pro_plugins_change = datetime.now().astimezone()
                            metadata.reload_ui_plugins = True

            try:
                if not per_plugin_commit and to_put:
                    _add_ordered(to_put)
                self._blob_sweep(session)
                session.commit()
            except BaseException as e:
                session.rollback()
                return str(e)

        return ""

    def delete_plugin(self, plugin_id: str, method: str, *, changes: bool = True) -> str:
        """Delete a plugin from the database."""
        with self._db_session() as session:
            plugin = session.query(Plugins).filter_by(id=plugin_id, method=method).first()
            if not plugin:
                return f"Plugin with id {plugin_id} and method {method} not found"

            plugin_type = plugin.type
            session.query(Plugins).filter_by(id=plugin_id, method=method).delete()
            for db_setting in session.query(Settings).filter_by(plugin_id=plugin_id).all():
                session.query(Selects).filter_by(setting_id=db_setting.id).delete()
                session.query(Multiselects).filter_by(setting_id=db_setting.id).delete()
                session.query(Services_settings).filter_by(setting_id=db_setting.id).delete()
                session.query(Global_values).filter_by(setting_id=db_setting.id).delete()
                session.query(Template_settings).filter_by(setting_id=db_setting.id).delete()
                session.query(Settings).filter_by(id=db_setting.id).delete()

            for db_job in session.query(Jobs).filter_by(plugin_id=plugin_id).all():
                session.query(Jobs_cache).filter_by(job_name=db_job.name).delete()
                session.query(Jobs_runs).filter_by(job_name=db_job.name).delete()
                session.query(Jobs).filter_by(name=db_job.name).delete()

            session.query(Plugin_pages).filter_by(plugin_id=plugin_id).delete()
            session.query(Bw_cli_commands).filter_by(plugin_id=plugin_id).delete()

            for db_template in session.query(Templates).filter_by(plugin_id=plugin_id).all():
                session.query(Template_steps).filter_by(template_id=db_template.id).delete()
                session.query(Template_settings).filter_by(template_id=db_template.id).delete()
                session.query(Template_custom_configs).filter_by(template_id=db_template.id).delete()
                session.query(Templates).filter_by(id=db_template.id).delete()

            if changes:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        if method in ("external", "ui"):
                            metadata.external_plugins_changed = True
                            metadata.last_external_plugins_change = datetime.now().astimezone()
                            metadata.reload_ui_plugins = True
                        elif plugin_type == "pro":
                            metadata.pro_plugins_changed = True
                            metadata.last_pro_plugins_change = datetime.now().astimezone()
                            metadata.reload_ui_plugins = True

            try:
                self._blob_sweep(session)
                session.commit()
            except BaseException as e:
                return str(e)
        return ""

    @retry_on_transient_db_errors
    def get_plugins(self, *, _type: Literal["all", "external", "ui", "pro"] = "all", with_data: bool = False) -> List[Dict[str, Any]]:
        """Get all plugins from the database using batched queries to avoid N+1 issues."""
        with self._db_session() as session:
            # Build the base query.
            entities = [
                Plugins.id,
                Plugins.stream,
                Plugins.name,
                Plugins.description,
                Plugins.version,
                Plugins.type,
                Plugins.method,
                Plugins.checksum,
            ]
            if with_data:
                entities.append(Plugins.data)

            query = session.query(Plugins).with_entities(*entities)
            if _type == "external":
                query = query.filter(Plugins.type.in_(["external", "ui"]))
            elif _type != "all":
                query = query.filter_by(type=_type)
            query = query.order_by(Plugins.id.asc())

            plugin_ids = [plugin.id for plugin in query]

            # Pre-fetch plugin pages.
            pages = session.query(Plugin_pages.plugin_id).filter(Plugin_pages.plugin_id.in_(plugin_ids)).all()
            pages_map = {page.plugin_id: True for page in pages}

            # Pre-fetch settings.
            settings_rows = session.query(Settings).filter(Settings.plugin_id.in_(plugin_ids)).order_by(Settings.order).all()
            settings_map = {}
            # Also, collect setting IDs for select-type settings.
            select_setting_ids = [s.id for s in settings_rows if s.type == "select"]

            for setting in settings_rows:
                settings_map.setdefault(setting.plugin_id, []).append(setting)

            # Pre-fetch selects for settings of type "select".
            selects_map: Dict[str, List[Any]] = {}
            if select_setting_ids:
                selects = session.query(Selects).filter(Selects.setting_id.in_(select_setting_ids)).order_by(Selects.order).all()
                for sel in selects:
                    selects_map.setdefault(sel.setting_id, []).append(self._empty_if_none(sel.value))

            # Pre-fetch multiselects for settings of type "multiselect".
            multiselect_setting_ids = [s.id for s in settings_rows if s.type == "multiselect"]
            multiselects_map: Dict[str, List[Dict[str, Any]]] = {}
            if multiselect_setting_ids:
                multiselects = session.query(Multiselects).filter(Multiselects.setting_id.in_(multiselect_setting_ids)).order_by(Multiselects.order).all()
                for msel in multiselects:
                    multiselects_map.setdefault(msel.setting_id, []).append(
                        {"id": msel.option_id, "label": msel.label, "value": self._empty_if_none(msel.value)}
                    )

            # Pre-fetch bw_cli commands.
            commands_rows = session.query(Bw_cli_commands).filter(Bw_cli_commands.plugin_id.in_(plugin_ids)).all()
            commands_map: Dict[str, Dict[str, Any]] = {}
            for cmd in commands_rows:
                commands_map.setdefault(cmd.plugin_id, {})[cmd.name] = cmd.file_name

            # Assemble the plugin data.
            result = []
            for plugin in query.all():
                plugin_data: Dict[str, Any] = {
                    "id": plugin.id,
                    "stream": plugin.stream,
                    "name": plugin.name,
                    "description": plugin.description,
                    "version": plugin.version,
                    "type": plugin.type,
                    "method": plugin.method,
                    "page": pages_map.get(plugin.id, False),
                    "settings": {},
                    "checksum": plugin.checksum,
                }
                if with_data:
                    plugin_data["data"] = self._blob_load(
                        session,
                        f"bw_plugins:{plugin.id}",
                        plugin.data,
                        lambda plugin_id=plugin.id: session.query(Plugins.data).filter_by(id=plugin_id).scalar(),
                    )

                for setting in settings_map.get(plugin.id, []):
                    setting_data = {
                        "context": setting.context,
                        "default": self._empty_if_none(setting.default),
                        "help": setting.help,
                        "id": setting.name,
                        "label": setting.label,
                        "regex": setting.regex,
                        "type": setting.type,
                    }
                    if setting.multiple:
                        setting_data["multiple"] = setting.multiple
                    if setting.type == "select":
                        setting_data["select"] = selects_map.get(setting.id, [])
                    elif setting.type == "multiselect":
                        setting_data["multiselect"] = multiselects_map.get(setting.id, [])
                        sep_value = getattr(setting, "separator", None)
                        setting_data["separator"] = sep_value if sep_value is not None else " "
                    elif setting.type == "multivalue":
                        sep_value = getattr(setting, "separator", None)
                        setting_data["separator"] = sep_value if sep_value is not None else " "
                    elif setting.type == "file":
                        setting_data["accept"] = getattr(setting, "accept", "")
                    plugin_data["settings"][setting.id] = setting_data

                if plugin.id in commands_map:
                    plugin_data["bwcli"] = commands_map[plugin.id]

                result.append(plugin_data)

            return result

    def get_plugins_errors(self) -> int:
        """Get plugins errors."""
        with self._db_session() as session:
            # Subquery to get the latest run for each job
            latest_runs_subquery = (
                session.query(Jobs_runs.job_name, func.max(Jobs_runs.end_date).label("latest_end_date")).group_by(Jobs_runs.job_name).subquery()
            )

            # Main query to fetch latest job runs and count errors
            latest_job_runs = (
                session.query(Jobs_runs.job_name, Jobs_runs.success)
                .join(
                    latest_runs_subquery,
                    (Jobs_runs.job_name == latest_runs_subquery.c.job_name) & (Jobs_runs.end_date == latest_runs_subquery.c.latest_end_date),
                )
                .all()
            )

            return sum(1 for job_run in latest_job_runs if not job_run.success)

    def get_jobs(self) -> Dict[str, Dict[str, Any]]:
        """Get jobs."""
        with self._db_session() as session:
            return {
                job.name: {
                    "plugin_id": job.plugin_id,
                    "every": job.every,
                    "reload": job.reload,
                    "async": job.run_async,
                    "history": [
                        {
                            "start_date": job_run.start_date.astimezone().isoformat(),
                            "end_date": job_run.end_date.astimezone().isoformat(),
                            "success": job_run.success,
                        }
                        for job_run in session.query(Jobs_runs)
                        .with_entities(Jobs_runs.success, Jobs_runs.start_date, Jobs_runs.end_date)
                        .filter_by(job_name=job.name)
                        .order_by(Jobs_runs.end_date.desc())
                        .limit(10)
                    ],
                    "cache": [
                        {
                            "service_id": cache.service_id,
                            "file_name": cache.file_name,
                            "last_update": cache.last_update.strftime("%Y/%m/%d, %H:%M:%S %Z") if cache.last_update else "Never",
                            "checksum": cache.checksum,
                        }
                        for cache in session.query(Jobs_cache)
                        .with_entities(Jobs_cache.service_id, Jobs_cache.file_name, Jobs_cache.last_update, Jobs_cache.checksum)
                        .filter_by(job_name=job.name)
                    ],
                }
                for job in session.query(Jobs).with_entities(Jobs.name, Jobs.plugin_id, Jobs.every, Jobs.reload, Jobs.run_async)
            }

    def get_job_cache_file(
        self, job_name: str, file_name: str, *, service_id: str = "", plugin_id: str = "", with_info: bool = False, with_data: bool = True
    ) -> Optional[Union[Dict[str, Any], bytes]]:
        """Get job cache file."""
        entities = []
        if with_info:
            entities.extend([Jobs_cache.last_update, Jobs_cache.checksum, Jobs_cache.file_name, Jobs_cache.job_name])
        if with_data:
            entities.extend([Jobs_cache.id, Jobs_cache.data])

        filters = {"job_name": job_name, "file_name": file_name, "service_id": service_id or None}

        stored_plugin_id = ""
        with self._db_session() as session:
            job = None
            if plugin_id:
                job = session.query(Jobs).filter_by(name=job_name, plugin_id=plugin_id).first()
                if not job:
                    return None
            data = session.query(Jobs_cache).with_entities(*entities).filter_by(**filters).first()
            if data and with_info:
                # The filters above follow the database collation (MariaDB/MySQL: case-insensitive, trailing spaces ignored),
                # so the caller's spelling may differ from what is stored. Hand back the stored names for access decisions.
                stored_plugin_id = job.plugin_id if job else session.query(Jobs.plugin_id).filter_by(name=data.job_name).scalar() or ""
            if data and with_data:
                blob = self._blob_load(session, f"bw_jobs_cache:{data.id}", data.data, lambda: session.query(Jobs_cache.data).filter_by(id=data.id).scalar())

        if not data:
            return None
        elif with_data and not with_info:
            return blob

        ret_data = {}
        if with_info:
            ret_data["last_update"] = data.last_update.timestamp() if data.last_update is not None else "Never"
            ret_data["checksum"] = data.checksum
            ret_data["file_name"] = data.file_name
            ret_data["job_name"] = data.job_name
            ret_data["plugin_id"] = stored_plugin_id
        if with_data:
            ret_data["data"] = blob
        return ret_data

    def get_jobs_cache_files(self, *, with_data: bool = True, job_name: str = "", plugin_id: str = "", data_job_name: str = "") -> List[Dict[str, Any]]:
        """Get jobs cache files, filtered in the database. With data_job_name, only that job's rows carry their data."""
        with self._db_session() as session:
            entities = [
                Jobs_cache.id,
                Jobs_cache.job_name,
                Jobs_cache.service_id,
                Jobs_cache.file_name,
                Jobs_cache.last_update,
                Jobs_cache.checksum,
                Jobs.plugin_id,
            ]
            if with_data:
                # One query for every row, so paired files (CA and CRL, manifest and archive) come from the same read.
                data = Jobs_cache.data if not data_job_name else case((Jobs_cache.job_name == data_job_name, Jobs_cache.data), else_=None)
                entities.append(data.label("data"))
            query = session.query(Jobs_cache).with_entities(*entities).join(Jobs, Jobs.name == Jobs_cache.job_name)

            if job_name:
                query = query.filter(Jobs_cache.job_name == job_name)
            if plugin_id:
                query = query.filter(Jobs.plugin_id == plugin_id)

            cache_files = []
            for cache in query.all():
                cache_file = {
                    "plugin_id": cache.plugin_id,
                    "job_name": cache.job_name,
                    "service_id": cache.service_id,
                    "file_name": cache.file_name,
                    "last_update": cache.last_update if cache.last_update is not None else "Never",
                    "checksum": cache.checksum,
                }
                if with_data and (not data_job_name or cache.job_name == data_job_name):
                    cache_file["data"] = self._blob_load(
                        session,
                        f"bw_jobs_cache:{cache.id}",
                        cache.data,
                        lambda cache_id=cache.id: session.query(Jobs_cache.data).filter_by(id=cache_id).scalar(),
                    )
                cache_files.append(cache_file)

            return cache_files

    @staticmethod
    def parse_port(value: Any) -> Optional[int]:
        """The port a setting value or a column holds, or None when it is not an integer from 1 to 65535.

        Same reading as `API.build_endpoint`, which the scheduler runs on every instance row: whatever this
        accepts builds a client, whatever it refuses makes `API.from_instance` raise.
        """
        if isinstance(value, (bool, float)):
            return None
        try:
            port = int(value)
        except (TypeError, ValueError):
            return None
        return port if 1 <= port <= 65535 else None

    @staticmethod
    def is_text(value: Any) -> bool:
        """Whether an instance's `name` or `server_name` fits its String(256) column."""
        return isinstance(value, str) and len(value) <= 256

    def add_instance(
        self,
        hostname: str,
        port: int,
        server_name: str,
        method: str,
        changed: Optional[bool] = True,
        *,
        name: Optional[str] = None,
        listen_https: bool = False,
        https_port: int = 5443,
    ) -> str:
        """Add instance."""
        if not is_valid_host(hostname):
            return f"Invalid instance hostname: {hostname}"

        http_port, tls_port = self.parse_port(port), self.parse_port(https_port)
        if http_port is None:
            return f"Invalid instance port for {hostname}: expected a number between 1 and 65535"
        if tls_port is None:
            return f"Invalid instance https port for {hostname}: expected a number between 1 and 65535"
        port, https_port = http_port, tls_port

        for column, value in (("name", name or "manual instance"), ("server_name", server_name)):
            if not self.is_text(value):
                return f"Invalid instance {column} for {hostname}: expected a text of at most 256 characters"

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            db_instance = session.query(Instances).with_entities(Instances.hostname).filter_by(hostname=hostname).first()

            if db_instance is not None:
                return f"Instance {hostname} already exists, will not be added."

            current_time = datetime.now().astimezone()
            session.add(
                Instances(
                    hostname=hostname,
                    name=name or "manual instance",
                    port=port,
                    listen_https=listen_https,
                    https_port=https_port,
                    server_name=server_name,
                    method=method,
                    creation_date=current_time,
                    last_seen=current_time,
                )
            )

            if changed:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        metadata.instances_changed = True
                        metadata.last_instances_change = datetime.now().astimezone()

            try:
                session.commit()
            except BaseException as e:
                return f"An error occurred while adding the instance {hostname} (port: {port}, server name: {server_name}, method: {method}).\n{e}"

        return ""

    def delete_instances(self, hostnames: List[str], changed: Optional[bool] = True) -> str:
        """Delete instances."""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            db_instances = session.query(Instances).filter(Instances.hostname.in_(hostnames)).all()

            if not db_instances:
                return "No instances found to delete."

            for db_instance in db_instances:
                session.delete(db_instance)

            if changed:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        metadata.instances_changed = True
                        metadata.last_instances_change = datetime.now().astimezone()

            try:
                session.commit()
            except BaseException as e:
                return f"An error occurred while deleting the instances {', '.join(hostnames)}.\n{e}"

        return ""

    def delete_instance(self, hostname: str, changed: Optional[bool] = True) -> str:
        """Delete instance."""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            db_instance = session.query(Instances).filter_by(hostname=hostname).first()

            if db_instance is None:
                return f"Instance {hostname} does not exist, will not be deleted."

            session.delete(db_instance)

            if changed:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        metadata.instances_changed = True
                        metadata.last_instances_change = datetime.now().astimezone()

            try:
                session.commit()
            except BaseException as e:
                return f"An error occurred while deleting the instance {hostname}.\n{e}"

        return ""

    def update_instances(self, instances: List[Dict[str, Any]], method: str, changed: Optional[bool] = True) -> str:
        """Update instances."""
        for instance in instances:
            hostname = instance.get("hostname")
            if hostname is not None and not is_valid_host(hostname):
                return f"Invalid instance hostname: {hostname}"

        to_put = []
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            if not instances and method == "autoconf":
                existing_count = session.query(Instances).filter(Instances.method == method).count()
                if existing_count > 0:
                    self.logger.warning(
                        f"Received empty instances list for method 'autoconf' but database has {existing_count} existing instance(s), "
                        "skipping deletion to prevent data loss"
                    )
                    return ""

            # What each row holds before the delete: a value that cannot be stored keeps the last one that worked.
            previous = {
                row.hostname: row._mapping
                for row in session.query(
                    Instances.hostname, Instances.name, Instances.port, Instances.https_port, Instances.server_name, Instances.listen_https
                )
            }

            def usable(hostname: str, column: str, label: str, value: Any, default: Any, is_valid: Callable[[Any], bool]) -> Any:
                """`value` when the column can hold it, else the row's previous value, else `default`, and an error log either way."""
                if is_valid(value):
                    return value
                kept = previous.get(hostname, {}).get(column)
                fallback = kept if is_valid(kept) else default
                self.logger.error(f"Instance {hostname}: {label} {str(value)[:64]!r} is not usable, keeping {fallback!r} ...")
                return fallback

            def is_port(value: Any) -> bool:
                return self.parse_port(value) is not None

            session.query(Instances).filter(Instances.method == method).delete()

            for instance in instances:
                if instance.get("hostname") is None:
                    continue

                current_time = datetime.now().astimezone()
                hostname = instance["hostname"]
                env = instance["env"]
                name = usable(hostname, "name", "name", instance.get("name", "manual instance"), "manual instance", self.is_text)
                port = self.parse_port(usable(hostname, "port", "API_HTTP_PORT", env.get("API_HTTP_PORT", 5000), 5000, is_port))
                # The scheduler copies only global HTTP settings. Each row keeps its own TLS endpoint.
                stored = previous.get(hostname, {}) if method == "scheduler" else {}
                listen_https = env["API_LISTEN_HTTPS"] == "yes" if "API_LISTEN_HTTPS" in env else stored.get("listen_https", False)
                https_port = self.parse_port(
                    usable(hostname, "https_port", "API_HTTPS_PORT", env.get("API_HTTPS_PORT", stored.get("https_port", 5443)), 5443, is_port)
                )
                server_name = usable(hostname, "server_name", "API_SERVER_NAME", env.get("API_SERVER_NAME", "bwapi"), "bwapi", self.is_text)

                db_instance = session.query(Instances).filter_by(hostname=hostname).first()
                if db_instance is not None:
                    db_instance.name = name
                    db_instance.port = port
                    db_instance.listen_https = listen_https
                    db_instance.https_port = https_port
                    db_instance.server_name = server_name
                    db_instance.type = instance.get("type", "static")
                    db_instance.status = instance.get("status", "up" if instance.get("health", True) else "down")
                    db_instance.method = instance.get("method", method)
                    db_instance.last_seen = instance.get("last_seen", current_time)
                    to_put.append(db_instance)
                    continue

                to_put.append(
                    Instances(
                        hostname=hostname,
                        name=name,
                        port=port,
                        listen_https=listen_https,
                        https_port=https_port,
                        server_name=server_name,
                        type=instance.get("type", "static"),
                        status="up" if instance.get("health", True) else "down",
                        method=instance.get("method", method),
                        creation_date=instance.get("creation_date", current_time),
                        last_seen=instance.get("last_seen", current_time),
                    )
                )

            if changed:
                with suppress(ProgrammingError, OperationalError):
                    metadata = session.query(Metadata).get(1)
                    if metadata is not None:
                        metadata.instances_changed = True
                        metadata.last_instances_change = datetime.now().astimezone()

            try:
                session.add_all(to_put)
                session.commit()
            except BaseException as e:
                return str(e)

        return ""

    def update_instance(self, hostname: str, status: str) -> str:
        """Update instance."""
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            # Use a direct UPDATE to avoid race conditions with concurrent threads
            update_values: dict = {"status": status}
            if status != "down":
                update_values["last_seen"] = datetime.now().astimezone()

            try:
                result = session.query(Instances).filter_by(hostname=hostname).update(update_values, synchronize_session=False)

                if result == 0:
                    return f"Instance {hostname} does not exist, will not be updated."

                session.commit()
            except BaseException as e:
                return f"An error occurred while updating the instance {hostname}.\n{e}"

        return ""

    def update_instance_fields(
        self,
        hostname: str,
        *,
        name: Optional[str] = None,
        port: Optional[int] = None,
        listen_https: Optional[bool] = None,
        https_port: Optional[int] = None,
        server_name: Optional[str] = None,
        method: Optional[str] = None,
        changed: Optional[bool] = True,
    ) -> str:
        """Update instance metadata fields (name, port, server_name, method)."""
        for label, value in (("port", port), ("https port", https_port)):
            if value is not None and self.parse_port(value) is None:
                return f"Invalid instance {label} for {hostname}: expected a number between 1 and 65535"
        port = None if port is None else self.parse_port(port)
        https_port = None if https_port is None else self.parse_port(https_port)

        for column, value in (("name", name), ("server_name", server_name)):
            if value is not None and not self.is_text(value):
                return f"Invalid instance {column} for {hostname}: expected a text of at most 256 characters"

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            # Use a direct UPDATE to avoid race conditions with concurrent threads
            # (MariaDB error 1020: "Record has changed since last read")
            update_values: dict = {}
            if name is not None:
                update_values["name"] = name
            if port is not None:
                update_values["port"] = port
            if listen_https is not None:
                update_values["listen_https"] = listen_https
            if https_port is not None:
                update_values["https_port"] = https_port
            if server_name is not None:
                update_values["server_name"] = server_name
            if method is not None:
                update_values["method"] = method

            try:
                if update_values:
                    result = session.query(Instances).filter_by(hostname=hostname).update(update_values, synchronize_session=False)
                    if result == 0:
                        return f"Instance {hostname} does not exist, will not be updated."

                if changed:
                    with suppress(ProgrammingError, OperationalError):
                        session.query(Metadata).filter_by(id=1).update({"instances_changed": True, "last_instances_change": datetime.now().astimezone()})

                session.commit()
            except BaseException as e:
                return f"An error occurred while updating the instance {hostname}.\n{e}"

        return ""

    def get_instances(self, *, method: Optional[str] = None, autoconf: bool = False) -> List[Dict[str, Any]]:
        """Get instances."""
        with self._db_session() as session:
            query = session.query(Instances)
            if method:
                query = query.filter_by(method=method)

            return [
                {
                    "hostname": instance.hostname,
                    "name": instance.name,
                    "port": instance.port,
                    "listen_https": instance.listen_https,
                    "https_port": instance.https_port,
                    "server_name": instance.server_name,
                    "type": instance.type,
                    "status": instance.status,
                    "method": instance.method,
                    "creation_date": instance.creation_date,
                    "last_seen": instance.last_seen,
                }
                | ({"health": instance.status == "up", "env": {}} if autoconf else {})
                for instance in query
            ]

    def get_instance(self, hostname: str, *, method: Optional[str] = None) -> Dict[str, Any]:
        """Get instance."""
        with self._db_session() as session:
            query = session.query(Instances).filter_by(hostname=hostname)
            if method:
                query = query.filter_by(method=method)

            instance = query.first()

            if not instance:
                return {}

            return {
                "hostname": instance.hostname,
                "name": instance.name,
                "port": instance.port,
                "listen_https": instance.listen_https,
                "https_port": instance.https_port,
                "server_name": instance.server_name,
                "type": instance.type,
                "status": instance.status,
                "method": instance.method,
                "creation_date": instance.creation_date,
                "last_seen": instance.last_seen,
            }

    def get_plugin_page(self, plugin_id: str) -> Optional[bytes]:
        """Get plugin page."""
        with self._db_session() as session:
            page = session.query(Plugin_pages).with_entities(Plugin_pages.data).filter_by(plugin_id=plugin_id).first()

            if not page:
                return None

            return self._blob_load(
                session, f"bw_plugin_pages:{plugin_id}", page.data, lambda: session.query(Plugin_pages.data).filter_by(plugin_id=plugin_id).scalar()
            )

    def get_templates(self, plugin: Optional[str] = None) -> Dict[str, dict]:
        """Get templates."""
        with self._db_session() as session:
            query = (
                session.query(Templates)
                .with_entities(Templates.id, Templates.plugin_id, Templates.name, Templates.method, Templates.creation_date, Templates.last_update)
                .order_by(case((Templates.id == "low", 1), (Templates.id == "medium", 2), (Templates.id == "high", 3), else_=4), Templates.name)
            )

            if plugin:
                query = query.filter_by(plugin_id=plugin)

            templates = {}
            for template in query:
                templates[template.id] = {
                    "plugin_id": template.plugin_id,
                    "name": template.name,
                    "method": template.method,
                    "creation_date": template.creation_date,
                    "last_update": template.last_update,
                    "settings": {},
                    "configs": {},
                    "steps": [],
                }

                steps_settings = {}
                for setting in (
                    session.query(Template_settings)
                    .with_entities(Template_settings.setting_id, Template_settings.step_id, Template_settings.default, Template_settings.suffix)
                    .filter_by(template_id=template.id)
                    .order_by(Template_settings.order)
                ):
                    key = f"{setting.setting_id}_{setting.suffix}" if setting.suffix else setting.setting_id
                    templates[template.id]["settings"][key] = self._empty_if_none(setting.default)

                    if setting.step_id:
                        if setting.step_id not in steps_settings:
                            steps_settings[setting.step_id] = []
                        steps_settings[setting.step_id].append(key)

                steps_configs = {}
                for config in (
                    session.query(Template_custom_configs)
                    .with_entities(Template_custom_configs.step_id, Template_custom_configs.type, Template_custom_configs.name, Template_custom_configs.data)
                    .filter_by(template_id=template.id)
                    .order_by(Template_custom_configs.order)
                ):
                    key = f"{config.type}/{config.name}.conf"
                    templates[template.id]["configs"][key] = config.data.decode("utf-8")

                    if config.step_id:
                        if config.step_id not in steps_configs:
                            steps_configs[config.step_id] = []
                        steps_configs[config.step_id].append(key)

                for step in (
                    session.query(Template_steps)
                    .with_entities(Template_steps.id, Template_steps.title, Template_steps.subtitle)
                    .filter_by(template_id=template.id)
                    .order_by(Template_steps.id)
                ):
                    step_data = {"title": step.title, "subtitle": self._empty_if_none(step.subtitle)}
                    if step.id in steps_settings:
                        step_data["settings"] = steps_settings[step.id]
                    if step.id in steps_configs:
                        step_data["configs"] = steps_configs[step.id]
                    templates[template.id]["steps"].append(step_data)

            return templates

    def get_template_details(self, template_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a template with full metadata for edition."""
        with self._db_session() as session:
            template = session.query(Templates).filter_by(id=template_id).first()
            if not template:
                return None

            steps: List[Dict[str, Any]] = []
            step_lookup: Dict[int, Dict[str, Any]] = {}
            for step in (
                session.query(Template_steps)
                .with_entities(Template_steps.id, Template_steps.title, Template_steps.subtitle)
                .filter_by(template_id=template_id)
                .order_by(Template_steps.id)
            ):
                data = {
                    "id": step.id,
                    "title": step.title,
                    "subtitle": self._empty_if_none(step.subtitle),
                    "settings": [],
                    "configs": [],
                }
                steps.append(data)
                step_lookup[step.id] = data

            settings_payload: List[Dict[str, Any]] = []
            for setting in (
                session.query(Template_settings)
                .with_entities(
                    Template_settings.setting_id,
                    Template_settings.step_id,
                    Template_settings.default,
                    Template_settings.suffix,
                    Template_settings.order,
                )
                .filter_by(template_id=template_id)
                .order_by(Template_settings.order)
            ):
                key = f"{setting.setting_id}_{setting.suffix}" if setting.suffix else setting.setting_id
                payload = {
                    "key": key,
                    "setting_id": setting.setting_id,
                    "suffix": setting.suffix or 0,
                    "default": self._empty_if_none(setting.default),
                    "step_id": setting.step_id,
                    "order": setting.order,
                }
                settings_payload.append(payload)
                if setting.step_id in step_lookup:
                    step_lookup[setting.step_id]["settings"].append(key)

            configs_payload: List[Dict[str, Any]] = []
            for config in (
                session.query(Template_custom_configs)
                .with_entities(
                    Template_custom_configs.type,
                    Template_custom_configs.name,
                    Template_custom_configs.step_id,
                    Template_custom_configs.data,
                    Template_custom_configs.order,
                )
                .filter_by(template_id=template_id)
                .order_by(Template_custom_configs.order)
            ):
                key = f"{config.type}/{config.name}.conf"
                payload = {
                    "key": key,
                    "type": config.type,
                    "name": config.name,
                    "step_id": config.step_id,
                    "data": config.data.decode("utf-8", errors="replace"),
                    "order": config.order,
                }
                configs_payload.append(payload)
                if config.step_id in step_lookup:
                    step_lookup[config.step_id]["configs"].append(key)

            return {
                "id": template.id,
                "name": template.name,
                "plugin_id": template.plugin_id,
                "method": template.method,
                "creation_date": template.creation_date,
                "last_update": template.last_update,
                "steps": steps,
                "settings": settings_payload,
                "configs": configs_payload,
            }

    def get_template_settings(self, template_id: str) -> Dict[str, Any]:
        """Get templates settings."""
        with self._db_session() as session:
            settings = {}
            for setting in (
                session.query(Template_settings)
                .with_entities(Template_settings.setting_id, Template_settings.default, Template_settings.suffix)
                .filter_by(template_id=template_id)
                .order_by(Template_settings.order)
            ):
                settings[f"{setting.setting_id}_{setting.suffix}" if setting.suffix else setting.setting_id] = self._empty_if_none(setting.default)
            return settings

    def _prepare_template_entities(
        self,
        session,
        template_id: str,
        settings: Dict[str, Any],
        steps: List[Dict[str, Any]],
        configs: Optional[List[Dict[str, Any]]],
    ) -> Tuple[Optional[str], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Validate the incoming template payload and prepare ORM-ready entity dictionaries."""

        if not steps:
            return "A template must contain at least one step", [], [], []

        normalized_settings: Dict[str, str] = {}
        for raw_key, raw_value in settings.items():
            if not isinstance(raw_key, str) or not raw_key.strip():
                return "Template settings keys must be non-empty strings", [], [], []
            normalized_settings[raw_key.strip()] = "" if raw_value is None else str(raw_value)

        step_entities: List[Dict[str, Any]] = []
        step_assignments: Dict[str, int] = {}
        ordered_setting_keys: List[str] = []
        config_step_map: Dict[str, int] = {}

        for index, step in enumerate(steps, start=1):
            title = str(step.get("title", "")).strip()
            if not title:
                return f"Step {index} must have a title", [], [], []

            subtitle_value = step.get("subtitle")
            subtitle = None
            if subtitle_value is not None:
                subtitle = str(subtitle_value).strip() or None

            step_entities.append(
                {
                    "id": index,
                    "template_id": template_id,
                    "title": title,
                    "subtitle": subtitle,
                }
            )

            step_settings = step.get("settings") or []
            if not isinstance(step_settings, list):
                return f"Step {index} settings must be a list", [], [], []

            for setting_ref_raw in step_settings:
                if not isinstance(setting_ref_raw, str):
                    return f"Step {index} contains an invalid setting reference", [], [], []
                setting_ref = setting_ref_raw.strip()
                if setting_ref not in normalized_settings:
                    return f"Step {index} references unknown setting {setting_ref}", [], [], []
                if setting_ref in step_assignments:
                    return f"Setting {setting_ref} is assigned to multiple steps", [], [], []
                step_assignments[setting_ref] = index
                ordered_setting_keys.append(setting_ref)

            step_configs = step.get("configs") or []
            if step_configs is None:
                step_configs = []
            if not isinstance(step_configs, list):
                return f"Step {index} configs must be a list", [], [], []

            for config_ref_raw in step_configs:
                if not isinstance(config_ref_raw, str):
                    return f"Step {index} contains an invalid config reference", [], [], []
                normalized_ref = self._normalize_template_config_reference(config_ref_raw)
                if not normalized_ref:
                    return f"Step {index} contains an invalid config reference", [], [], []
                if normalized_ref in config_step_map:
                    return f"Config {normalized_ref} is assigned to multiple steps", [], [], []
                config_step_map[normalized_ref] = index

        missing_settings = [key for key in normalized_settings.keys() if key not in step_assignments]
        if missing_settings:
            return f"Settings {', '.join(missing_settings)} are not assigned to any step", [], [], []

        base_setting_ids: Set[str] = set()
        setting_entities: List[Dict[str, Any]] = []
        for order, setting_key in enumerate(ordered_setting_keys, start=1):
            setting_id, suffix = self._split_setting_key(setting_key)
            if setting_id in self.RESTRICTED_TEMPLATE_SETTINGS:
                return f"Setting {setting_id} cannot be part of a template", [], [], []
            base_setting_ids.add(setting_id)
            setting_entities.append(
                {
                    "template_id": template_id,
                    "setting_id": setting_id,
                    "suffix": suffix,
                    "step_id": step_assignments[setting_key],
                    "default": self._empty_if_none(normalized_settings[setting_key]),
                    "order": order,
                }
            )

        if base_setting_ids:
            existing_settings = {row[0] for row in session.query(Settings.id).filter(Settings.id.in_(base_setting_ids))}
            missing_base_ids = sorted(base_setting_ids - existing_settings)
            if missing_base_ids:
                return f"Unknown settings: {', '.join(missing_base_ids)}", [], [], []

        configs = configs or []
        config_map: Dict[str, Tuple[Dict[str, Any], int]] = {}
        for index, config in enumerate(configs):
            if not isinstance(config, dict):
                return "Config entries must be objects", [], [], []
            raw_type = str(config.get("type", "")).strip()
            normalized_type = raw_type.replace("-", "_").lower()
            raw_name = str(config.get("name", "")).strip()
            normalized_ref = self._normalize_template_config_reference(f"{normalized_type}/{raw_name}")
            if not normalized_ref:
                return f"Invalid config definition at index {index + 1}", [], [], []
            ref = normalized_ref
            if ref in config_map:
                return f"Duplicate config {ref}", [], [], []
            data_raw = config.get("data", "")
            data_str = data_raw if isinstance(data_raw, str) else str(data_raw)
            cfg_type, cfg_name_conf = ref.split("/", 1)
            cfg_name = cfg_name_conf.replace(".conf", "")
            config_map[ref] = (config | {"type": cfg_type, "name": cfg_name, "data": data_str}, index)

        for ref in config_step_map:
            if ref not in config_map:
                return f"Step references unknown config {ref}", [], [], []

        for ref in config_map:
            if ref not in config_step_map:
                return f"Config {ref} is not assigned to any step", [], [], []

        ordered_configs: List[Tuple[int, int, str]] = []
        for ref, (config, original_index) in config_map.items():
            provided_order = config.get("order")
            sort_key = provided_order if isinstance(provided_order, int) else original_index
            ordered_configs.append((sort_key, original_index, ref))

        ordered_configs.sort()

        config_entities: List[Dict[str, Any]] = []
        for order, (_, _, ref) in enumerate(ordered_configs, start=1):
            config, _ = config_map[ref]
            data_bytes = config["data"].encode("utf-8")
            checksum = bytes_hash(data_bytes, algorithm="sha256")
            cfg_type, cfg_name_conf = ref.split("/", 1)
            cfg_name = cfg_name_conf.replace(".conf", "")
            config_entities.append(
                {
                    "template_id": template_id,
                    "step_id": config_step_map[ref],
                    "type": cfg_type,
                    "name": cfg_name,
                    "data": data_bytes,
                    "checksum": checksum,
                    "order": order,
                }
            )

        return None, step_entities, setting_entities, config_entities

    def create_template(
        self,
        template_id: str,
        *,
        plugin_id: Optional[str] = None,
        name: str,
        settings: Dict[str, Any],
        steps: List[Dict[str, Any]],
        configs: Optional[List[Dict[str, Any]]] = None,
        method: str = "ui",
    ) -> str:
        """Create a new template."""

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            template_id = template_id.strip()
            if not template_id:
                return "Template id is required"

            normalized_name = name.strip()
            if not normalized_name:
                return "Template name cannot be empty"

            normalized_plugin = None
            if isinstance(plugin_id, str):
                normalized_value = plugin_id.strip()
                normalized_plugin = normalized_value or None

            if session.query(Templates.id).filter_by(id=template_id).first():
                return f"Template {template_id} already exists"

            if session.query(Templates.id).filter(Templates.name == normalized_name).first():
                return f"Template name {normalized_name} already exists"

            if normalized_plugin:
                if session.query(Plugins.id).filter_by(id=normalized_plugin).first() is None:
                    return f"Plugin {normalized_plugin} does not exist"

            error, step_entities, setting_entities, config_entities = self._prepare_template_entities(session, template_id, settings, steps, configs)
            if error:
                return error

            current_time = datetime.now().astimezone()
            session.add(
                Templates(
                    id=template_id,
                    plugin_id=normalized_plugin,
                    name=normalized_name,
                    method=method or "ui",
                    creation_date=current_time,
                    last_update=current_time,
                )
            )

            for step in step_entities:
                session.add(Template_steps(**step))

            for setting in setting_entities:
                session.add(Template_settings(**setting))

            for config_row in config_entities:
                config_row["type"] = config_row["type"].strip().replace("-", "_").lower()
                session.add(Template_custom_configs(**config_row))

            try:
                session.commit()
            except BaseException as e:
                return f"An error occurred while creating template {template_id}.\n{e}"

        return ""

    def update_template(
        self,
        template_id: str,
        *,
        plugin_id: Optional[str] = None,
        name: Optional[str] = None,
        settings: Optional[Dict[str, Any]] = None,
        steps: Optional[List[Dict[str, Any]]] = None,
        configs: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        """Update an existing template."""

        current_details = self.get_template_details(template_id)
        if not current_details:
            return "Template not found"

        current_settings = {item["key"]: item.get("default", "") for item in current_details.get("settings", [])}
        current_steps = [
            {
                "title": step.get("title", ""),
                "subtitle": step.get("subtitle"),
                "settings": step.get("settings", []),
                "configs": step.get("configs", []),
            }
            for step in current_details.get("steps", [])
        ]
        current_configs = [
            {
                "type": cfg.get("type", ""),
                "name": cfg.get("name", ""),
                "data": cfg.get("data", ""),
                "order": cfg.get("order"),
            }
            for cfg in current_details.get("configs", [])
        ]

        effective_settings = settings if settings is not None else current_settings
        effective_steps = steps if steps is not None else current_steps
        effective_configs = configs if configs is not None else current_configs

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            template = session.query(Templates).filter_by(id=template_id).first()
            if template is None:
                return "Template not found"

            if plugin_id is not None:
                normalized_plugin = None
                if isinstance(plugin_id, str):
                    normalized_value = plugin_id.strip()
                    normalized_plugin = normalized_value or None
                else:
                    normalized_plugin = str(plugin_id) or None

                if normalized_plugin != template.plugin_id:
                    if normalized_plugin and session.query(Plugins.id).filter_by(id=normalized_plugin).first() is None:
                        return f"Plugin {normalized_plugin} does not exist"
                    template.plugin_id = normalized_plugin

            if name is not None:
                normalized_name = name.strip()
                if not normalized_name:
                    return "Template name cannot be empty"
                conflict = session.query(Templates.id).filter(Templates.name == normalized_name, Templates.id != template_id).first()
                if conflict:
                    return f"Template name {normalized_name} already exists"

                template.name = normalized_name

            template.method = "ui"
            template.last_update = datetime.now().astimezone()

            error, step_entities, setting_entities, config_entities = self._prepare_template_entities(
                session, template_id, effective_settings, effective_steps, effective_configs
            )
            if error:
                return error

            session.query(Template_custom_configs).filter_by(template_id=template_id).delete(synchronize_session=False)
            session.query(Template_settings).filter_by(template_id=template_id).delete(synchronize_session=False)
            session.query(Template_steps).filter_by(template_id=template_id).delete(synchronize_session=False)

            for step in step_entities:
                session.add(Template_steps(**step))

            for setting in setting_entities:
                session.add(Template_settings(**setting))

            for config_row in config_entities:
                config_row["type"] = config_row["type"].strip().replace("-", "_").lower()
                session.add(Template_custom_configs(**config_row))

            session.query(Plugins).filter(Plugins.id.in_(set(plugin.id for plugin in session.query(Plugins).with_entities(Plugins.id).all()))).update(
                {Plugins.config_changed: True}, synchronize_session=False
            )

            with suppress(ProgrammingError, OperationalError):
                metadata = session.query(Metadata).get(1)
                if metadata is not None:
                    metadata.custom_configs_changed = True
                    metadata.last_custom_configs_change = datetime.now().astimezone()

            try:
                session.commit()
            except BaseException as e:
                return f"An error occurred while updating template {template_id}.\n{e}"

        return ""

    def delete_template(self, template_id: str) -> str:
        """Delete a template when it is not referenced by any configuration."""

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            template = session.query(Templates).filter_by(id=template_id).first()
            if template is None:
                return "Template not found"

            global_reference = session.query(Global_values.id).filter_by(setting_id="USE_TEMPLATE", value=template_id).first()
            if global_reference:
                return "Template is currently used by the global settings"

            service_reference = session.query(Services_settings.id).filter_by(setting_id="USE_TEMPLATE", value=template_id).first()
            if service_reference:
                return "Template is currently used by a service"

            session.delete(template)
            session.query(Plugins).filter(Plugins.id.in_(set(plugin.id for plugin in session.query(Plugins).with_entities(Plugins.id).all()))).update(
                {Plugins.config_changed: True}, synchronize_session=False
            )

            with suppress(ProgrammingError, OperationalError):
                metadata = session.query(Metadata).get(1)
                if metadata is not None:
                    metadata.custom_configs_changed = True
                    metadata.last_custom_configs_change = datetime.now().astimezone()

            try:
                session.commit()
            except BaseException as e:
                return f"An error occurred while deleting template {template_id}.\n{e}"

        return ""

    def use_ui_user_totp(self, username: str, totp_secret: str, counter: int) -> bool:
        """Consume a counter once, across replicas, only for the user's current secret."""
        if self.readonly or not totp_secret or type(counter) is not int or counter < 0:
            return False
        try:
            with self._db_session() as session:
                updated = (
                    session.query(Users)
                    .filter(
                        Users.username == username,
                        Users.totp_secret == totp_secret,
                        (Users.totp_last_counter.is_(None)) | (Users.totp_last_counter < counter),
                    )
                    .update({Users.totp_last_counter: counter}, synchronize_session=False)
                )
                session.commit()
                return updated == 1
        except Exception as e:
            self.logger.error(f"Failed to consume TOTP counter ({type(e).__name__})")
            return False

    def get_ui_users(self, *, as_dict: bool = False) -> Union[str, List[Union[Users, dict]]]:
        """Get ui users."""
        with self._db_session() as session:
            try:
                users = session.query(Users).options(joinedload(Users.roles), joinedload(Users.recovery_codes), joinedload(Users.columns_preferences)).all()
                if not as_dict:
                    return users

                users_data = []
                for user in users:
                    user_data = {
                        "username": user.username,
                        "email": user.email,
                        "password": user.password.encode("utf-8"),
                        "method": user.method,
                        "admin": user.admin,
                        "theme": user.theme,
                        "totp_secret": user.totp_secret,
                        "creation_date": user.creation_date.astimezone(),
                        "update_date": user.update_date.astimezone(),
                        "roles": [role.role_name for role in user.roles],
                        "recovery_codes": [recovery_code.code for recovery_code in user.recovery_codes],
                    }

                    users_data.append(user_data)

                return users_data
            except BaseException as e:
                return str(e)

    def get_ui_user_sessions(self, username: str, current_session_id: Optional[str] = None) -> List[dict]:
        """Get ui user sessions."""
        with self._db_session() as session:
            sessions = []
            if current_session_id:
                current_session = session.query(UserSessions).filter_by(user_name=username, id=current_session_id).all()
                other_sessions = (
                    session.query(UserSessions)
                    .filter_by(user_name=username)
                    .filter(UserSessions.id != current_session_id)
                    .order_by(UserSessions.creation_date.desc())
                    .all()
                )
                query = current_session + other_sessions
            else:
                query = session.query(UserSessions).filter_by(user_name=username).order_by(UserSessions.creation_date.desc())

            for session_data in query:
                sessions.append(
                    {
                        "id": session_data.id,
                        "ip": session_data.ip,
                        "user_agent": self._empty_if_none(session_data.user_agent),
                        "creation_date": session_data.creation_date,
                        "last_activity": session_data.last_activity,
                    }
                )

            return sessions
