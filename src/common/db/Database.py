#!/usr/bin/env python3

from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from logging import Logger
from math import ceil
from os import _exit, getenv, sep
from os.path import join as os_join
from pathlib import Path
from re import IGNORECASE, Match, compile as re_compile
from sys import path as sys_path
from threading import local
from typing import Any, Dict, List, NoReturn, Optional, Tuple
from time import sleep
from uuid import uuid4

for deps_path in [os_join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from common_utils import parse_duration  # type: ignore

# Shared db-layer infrastructure (lock, retry decorator, engine event hooks, pool
# defaults). Importing db_methods.common also triggers the install_as_MySQLdb(),
# sqlite PRAGMA listener and SAWarning filter side effects — before any engine is
# created, exactly as when they lived at module level here. Names are re-exported
# to keep the module surface of `Database` backward compatible.
from db_methods.common import (  # noqa: F401
    DEFAULT_POOL_MAX_OVERFLOW,
    EDITABLE_METHODS,
    DEFAULT_POOL_PRE_PING,
    DEFAULT_POOL_RECYCLE,
    DEFAULT_POOL_SIZE,
    DEFAULT_POOL_TIMEOUT,
    LOCK,
    lock_refused,
    retry_on_transient_db_errors,
    set_sqlite_pragma,
)

from db_methods.metadata import DatabaseMetadataMixin
from db_methods.initialization import DatabaseInitTablesMixin
from db_methods.config_save import DatabaseConfigSaveMixin
from db_methods.config_read import DatabaseConfigReadMixin
from db_methods.custom_configs import DatabaseCustomConfigsMixin
from db_methods.services import DatabaseServicesMixin
from db_methods.jobs import DatabaseJobsMixin
from db_methods.plugins import DatabasePluginsMixin
from db_methods.plugins_update import DatabasePluginsUpdateMixin
from db_methods.instances import DatabaseInstancesMixin
from db_methods.templates import DatabaseTemplatesMixin
from db_methods.resource_groups import DatabaseResourceGroupsMixin
from db_methods.certificates import DatabaseCertificatesMixin
from db_methods.redirects import DatabaseRedirectsMixin
from db_methods.upstreams import DatabaseUpstreamsMixin
from db_methods.workflows import DatabaseWorkflowsMixin
from db_methods.ui_users import DatabaseUIUsersMixin
from db_methods.metrics import DatabaseMetricsMixin
from db_methods.bans import DatabaseBansMixin

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import (
    ArgumentError,
    DatabaseError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.orm import scoped_session, sessionmaker
from sqlalchemy.pool import QueuePool

# Driver-level timeouts, in seconds. Without them a connection whose peer vanishes without a reset blocks the caller forever.
DEFAULT_CONNECT_TIMEOUT = 10
DEFAULT_READ_TIMEOUT = 300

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
    or, worse, parses wrongly, so the regexes have to be able to stand on their own.
    """
    if not db_string:
        return db_string
    masked = db_string
    with suppress(BaseException):
        url = make_url(db_string)
        # make_url anchors at the start and its query group stops at the first newline, so a
        # string that merely BEGINS with a URI parses, and rendering it back would drop whatever
        # followed. Only let it rewrite a string it reproduces exactly; anything else keeps its
        # own text and is masked by regex.
        if url.render_as_string(hide_password=False) == db_string:
            masked = url.render_as_string(hide_password=True)
        elif url.password:
            # A password carrying "/", "?" or "#" does not survive the round trip
            # (render_as_string percent-encodes it) and is outside DB_URI_PASSWORD_RX's class as
            # well, so without this neither masker fires and the credential reaches the log
            # verbatim. `openssl rand -base64` produces "/" routinely. Matched by span rather than
            # by the value of url.password, which is percent-DECODED and so does not occur in the
            # text being masked whenever the operator escaped a delimiter.
            masked = DB_URI_AUTHORITY_PASSWORD_RX.sub(r"\1***@", masked, count=1)
    # Second pass on purpose: given an unencoded "@" in the password, make_url takes only
    # the part before it for the password and hides that, leaving the rest to reach the log.
    masked = DB_URI_PASSWORD_RX.sub(r"\1***@", masked)
    # Third: several drivers carry the credential in the query string, which neither pass above
    # touches.
    return DB_URI_QUERY_SECRET_RX.sub(r"\1***", masked)


# Same span as the mask above, captured instead of replaced. The username class is SQLAlchemy's
# own, "@" and whitespace included: a username this class rejects makes the whole match fail and
# leaves the driver's echo of the password unscrubbed.
DB_URI_SECRET_RX = re_compile(r"://[^:/]*:([^\s/?#]*)@")


def scrub_db_secret(text: str, db_string: str) -> str:
    """Redact credential material a driver echoed back inside its own error message.

    Masking the URI is not enough on this path. A password holding an unencoded "@" makes the URL
    parser split the authority at the *first* one, so the driver is handed the password's tail as
    part of the hostname and prints it verbatim:

        (2003, "Can't connect to MySQL server on 'ssw0rd!@127.0.0.1' ...")

    Hence suffixes, not just the whole secret. Four characters is the floor: shorter fragments
    collide with ordinary words in an exception and redacting those makes the message useless.
    """
    if not text or not db_string:
        return text
    match = DB_URI_SECRET_RX.search(db_string)
    secret = match.group(1) if match else ""
    for start in range(max(0, len(secret) - 3)):
        fragment = secret[start:]
        if fragment in text:
            text = text.replace(fragment, "***")
    return text


_CREATED = local()


class close_created_databases:
    """Close every Database this thread builds inside the block when the block ends, however it ends.

    The worker runs a job module in-process and drops it afterwards. Whatever the job built then lives in a reference cycle and is
    only finalised by the cyclic GC, which has already cleared the weakrefs a TLS socket depends on, so the COM_QUIT written by
    ``__del__`` fails and MariaDB logs "Aborted connection". A Database that was passed in, rather than built here, is never touched.

    A class, not a ``@contextmanager``: that wrapper writes ``exc.__traceback__`` on the way out, which an exception that rejects
    attribute writes (a frozen dataclass) turns into a different exception. ``__exit__`` here never reads, writes or replaces the
    exception leaving the block, so the job's own error and exit code reach the caller unchanged.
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
    """``_exit`` skips the ``__exit__`` of every close_created_databases() scope, so close what this thread built in all of them, innermost first."""
    for scope in reversed(getattr(_CREATED, "stack", [])):
        _close_all(scope)
    _exit(1)


class DatabaseInitError(Exception):
    """Raised instead of exiting the process by Database(exit_on_error=False)"""


class Database(
    DatabaseMetadataMixin,
    DatabaseInitTablesMixin,
    DatabaseConfigSaveMixin,
    DatabaseConfigReadMixin,
    DatabaseCustomConfigsMixin,
    DatabaseServicesMixin,
    DatabaseJobsMixin,
    DatabasePluginsMixin,
    DatabasePluginsUpdateMixin,
    DatabaseInstancesMixin,
    DatabaseTemplatesMixin,
    DatabaseResourceGroupsMixin,
    DatabaseCertificatesMixin,
    DatabaseRedirectsMixin,
    DatabaseUpstreamsMixin,
    DatabaseWorkflowsMixin,
    DatabaseUIUsersMixin,
    DatabaseMetricsMixin,
    DatabaseBansMixin,
):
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

    def __init__(
        self,
        logger: Logger,
        sqlalchemy_string: Optional[str] = None,
        *,
        external: bool = False,
        pool: Optional[bool] = None,
        log: bool = True,
        exit_on_error: bool = True,
        retry_timeout: Optional[float] = None,
        **kwargs,
    ) -> None:
        """Initialize the database. A failure exits the process, or raises DatabaseInitError without retrying a connection error when exit_on_error is False.

        retry_timeout: seconds to retry, instead of DATABASE_RETRY_TIMEOUT. Such a caller tries again later, so it settles for no read-only
        connection: neither a server that refuses writes nor DATABASE_URI_READONLY."""
        self.logger = logger
        # close() tolerates a half-built instance, so register before anything below can exit.
        if getattr(_CREATED, "stack", None):
            _CREATED.stack[-1].append(self)
        self.readonly = False
        self.last_connection_retry = None
        # single underscore on purpose: name-mangled (__) attributes break once the
        # methods that read them move to mixin classes
        self._ignore_regex_check = getenv("IGNORE_REGEX_CHECK", "no").lower() == "yes"
        self._request_retry_attempts = 2
        self._request_retry_delay = 0.25
        # Cached database-stored certificate keyring (see DatabaseMetadataMixin._keyring_values).
        # None means "not looked up yet"; an empty mapping means "none available", which makes
        # encryption fail closed instead of silently retrying the lookup on every call.
        self._db_keyring: Optional[Dict[str, str]] = None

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
            # The caller logs what it catches, at the level that fits it
            if not exit_on_error:
                raise DatabaseInitError(message)
            self.logger.error(message)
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
                # ValueError as well as ArgumentError: SQLAlchemy calls int() on the port component
                # before it validates anything, so a non-numeric port raises ValueError and used to
                # walk straight past this handler -- the process died on a traceback instead of the
                # message below.
                except (ArgumentError, ValueError):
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
            fail(f"Error when trying to create the engine: {scrub_db_secret(str(e), sqlalchemy_string)}")

        try:
            assert self.sql_engine is not None
        except AssertionError:
            fail("The database engine is not initialized")

        DATABASE_RETRY_TIMEOUT = getenv("DATABASE_RETRY_TIMEOUT", "60") if retry_timeout is None else retry_timeout
        try:
            DATABASE_RETRY_TIMEOUT = parse_duration(DATABASE_RETRY_TIMEOUT, "s")
        except ValueError:
            self.logger.warning(f"Invalid DATABASE_RETRY_TIMEOUT value: {DATABASE_RETRY_TIMEOUT}, using default value (60)")
            DATABASE_RETRY_TIMEOUT = 60

        current_time = datetime.now().astimezone()
        not_connected = True
        fallback = False

        # The retry lines named neither the target nor the reason, so nothing actionable was logged
        # until DATABASE_RETRY_TIMEOUT expired, 60 seconds later by default. Masked, always: this is
        # the same file that used to leak the password, and a diagnostic is not worth re-opening it.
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
                    if not fallback and self.database_uri_readonly and retry_timeout is None:
                        self.logger.error(f"Can't connect to database {connection_target}{waited}. Falling back to read-only database connection")
                        self.sql_engine.dispose(close=True)
                        self.sql_engine = self._create_engine(self.database_uri_readonly)
                        self.readonly = True
                        fallback = True
                        connection_target = mask_db_uri(self.database_uri_readonly)
                        reason_logged = False
                        continue
                    fail(f"Can't connect to database {connection_target}{waited}: {scrub_db_secret(str(e), sqlalchemy_string)}")

                if retry_timeout is None and any(error in str(e) for error in self.READONLY_ERROR):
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
                    detail = "" if reason_logged else f" : {scrub_db_secret(str(e), sqlalchemy_string)}"
                    reason_logged = True
                    self.logger.warning(f"Can't connect to database {connection_target}, retrying in 5 seconds ...{detail}")
                sleep(5)
            except BaseException as e:
                message = f"Error when trying to connect to the database: {scrub_db_secret(str(e), sqlalchemy_string)}"
                if not exit_on_error and isinstance(e, Exception):
                    raise DatabaseInitError(message) from e
                self.logger.error(message)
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

    def ext(self, plugin_id: str):
        """Return the DB-methods accessor for a plugin's ``db/methods.py`` extension.

        Lazily discovers plugin-shipped db-methods mixins (security-gated + checksum
        verified for pro/external) once, then binds the matching mixin to this live
        ``Database`` instance so its query helpers reuse ``_db_session``/``readonly``/
        retry config. Raises ``KeyError`` when the plugin ships no db-methods extension.
        """
        cache = self.__dict__.setdefault("_ext_proxy_cache", {})
        if plugin_id in cache:
            return cache[plugin_id]

        if self.__dict__.get("_ext_mixins") is None:
            try:
                from plugin_extensions import discover_db_methods  # type: ignore

                self._ext_mixins = discover_db_methods(self.logger, db=self)
            except Exception as e:
                self.logger.error(f"Failed to discover plugin DB methods: {e}")
                self._ext_mixins = {}

        mixin_cls = self._ext_mixins.get(plugin_id)
        if mixin_cls is None:
            raise KeyError(f"No DB extension methods registered for plugin '{plugin_id}'")

        from plugin_extensions import make_db_ext  # type: ignore

        proxy = make_db_ext(self, mixin_cls)
        cache[plugin_id] = proxy
        return proxy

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
        # Set after the merge so no caller (retry_connection included) can turn it off: a failed write is returned as text and logged,
        # and SQLAlchemy would render the bound values (a token, a certificate key) into it.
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
            old_engine.dispose(close=True)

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

            # A refused lock is classified first: its message or rendered parameters can contain a read-only marker ("Access denied" in a bound value), and flipping the shared instance to read-only blocks every write.
            if not lock_refused(e) and any(error in str(e) for error in self.READONLY_ERROR):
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
            # A refused lock is contention, not a lost connection: falling back would block every other write on the replica.
            elif isinstance(e, (ConnectionRefusedError, OperationalError)) and self.database_uri_readonly and not lock_refused(e):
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
