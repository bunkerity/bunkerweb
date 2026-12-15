#!/usr/bin/env python3
"""Mutation-time guard for the per-service HTTP location namespace.

``reverseproxy``, ``grpc``, ``redirect`` and ``php`` all render a ``location`` into the same
server block, and NGINX refuses two ``location`` blocks with the same URI. A path is therefore
claimed across all four families at once — by an inline setting or by an attached resource alike — so
every vertical that mounts something on a path checks here rather than only against its own
kind. The render-time mirror of this lives in ``utils/location_claims.py``.

⚠️ Both mirrors compare ``rendered_location()`` output, not the stored value: an anchored path
renders as a regex ``location``, so ``^/api`` and ``~ ^/api`` are one location and must be one
claim. **Normalizing only one mirror produces a false refusal** — the guard rejecting an attach
NGINX would accept — which is what happened when the templates gained the rule and this file did
not. ``tests/unit/db/test_redirects.py`` pins both directions.
"""

from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from functools import cached_property
from hashlib import md5
from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED
from typing import Any, Dict, List, Optional, Tuple

from config_snapshots import expand_location_resources, read_database_config  # type: ignore
from model import Global_values, Redirects, ResourceAttachments, Resources, Services_settings, Settings, Upstreams  # type: ignore
from location_claims import LOCATION_FAMILIES, LOCATION_TRIGGERS, claimed_paths, inline_location_conflict, rendered_location  # type: ignore
from redirect_resolver import RedirectConflictError, config_servers, scan_prefixes  # type: ignore
from upstream_resolver import UpstreamConflictError  # type: ignore
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError, SQLAlchemyError
from sqlalchemy.orm import Session

from .common import LOCATION_LOCK_ERROR, lock_refusal_boundary, log_lock_refusal, savepoint_scope, transaction_lost, writer_on_stack
from .config_read import DatabaseConfigReadMixin
from .services import DatabaseServicesMixin

_LOCATION_KEYS = (*LOCATION_TRIGGERS, *(path for _, path in LOCATION_FAMILIES.values() if path))
_LOCATION_SAVE_KEYS = frozenset((*_LOCATION_KEYS, "USE_TEMPLATE", "MULTISITE", "SERVER_NAME"))
_LOCATION_LOCK_ERROR = LOCATION_LOCK_ERROR


def mysql_location_lock_name(db: Any) -> str:
    """Named-lock key of the MySQL/MariaDB location lock, one per database.

    Built here and sent as a bound parameter: MySQL 9.6+ moved ``MD5()`` and ``SHA1()`` into the optional ``classic_hashing``
    component, so a name hashed on the server fails there with ``1305 FUNCTION ... does not exist``. The value stays
    ``MD5(LOWER(DATABASE()))`` as hex, so a process that still hashes on the server (a rolling upgrade on MariaDB or MySQL < 9.6)
    takes the same lock. 52 characters, under the 64 ``GET_LOCK`` allows.
    """
    return "bunkerweb:locations:" + md5((db.sql_engine.url.database or "").lower().encode(), usedforsecurity=False).hexdigest()


def _sqlstate(error) -> Optional[str]:
    return getattr(error.orig, "sqlstate", None) or getattr(error.orig, "pgcode", None)


def missing_table(error) -> bool:
    # An error that took the transaction with it is not "the table is missing", whatever it says.
    if transaction_lost(error):
        return False
    return _sqlstate(error) == "42P01" or error.orig.args[:1] == (1146,) or str(error.orig).startswith("no such table:")


@contextmanager
def location_write_session(db: Any, *, lock: bool = True) -> Iterator[tuple[Any, str]]:
    """Acquire the location lock before preflight, service rows, or scheduler flags."""
    with db._db_session() as session:
        if db.readonly:
            yield None, "The database is read-only, the changes will not be saved"
            return
        if not lock:
            with lock_refusal_boundary(session, _LOCATION_LOCK_ERROR, db.logger):
                yield session, ""
            return

        dialect = db.sql_engine.dialect.name
        if dialect in ("mysql", "mariadb"):
            # Pin the named lock and the committing session to one connection. A pool rollback
            # does not release a named lock, so discard the connection if release is uncertain.
            lock_name = mysql_location_lock_name(db)
            with db.sql_engine.connect() as connection:
                try:
                    acquired = connection.exec_driver_sql("SELECT GET_LOCK(%s, 5)", (lock_name,)).scalar_one()
                except BaseException:
                    connection.invalidate()
                    raise
                if acquired != 1:
                    # 0: another connection held the named lock for the whole 5 s wait; NULL: the server could not take it.
                    log_lock_refusal(db.logger, _LOCATION_LOCK_ERROR, detail=f"GET_LOCK returned {acquired!r} after waiting 5s", writer=writer_on_stack())
                    yield None, _LOCATION_LOCK_ERROR
                    return
                try:
                    # Start the ORM transaction after the wait, with a fresh InnoDB read view.
                    connection.rollback()
                    with Session(bind=connection, expire_on_commit=False) as locked_session, lock_refusal_boundary(
                        locked_session, _LOCATION_LOCK_ERROR, db.logger
                    ):
                        yield locked_session, ""
                finally:
                    if not connection.invalidated:
                        released = False
                        try:
                            connection.rollback()
                            released = connection.exec_driver_sql("SELECT RELEASE_LOCK(%s)", (lock_name,)).scalar_one() == 1
                        except SQLAlchemyError as exc:
                            db.logger.warning(f"Could not release the location write lock: {exc}")
                        finally:
                            if not released:
                                connection.invalidate()
            return

        try:
            connection = session.connection()
            if dialect == "sqlite":
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
                # PostgreSQL scopes advisory keys to the database.
                connection.exec_driver_sql("SELECT pg_advisory_xact_lock(1113017423, 1128354889)")
        except OperationalError as exc:
            sqlite_code = getattr(exc.orig, "sqlite_errorcode", 0) & 0xFF
            if sqlite_code not in (SQLITE_BUSY, SQLITE_LOCKED) and _sqlstate(exc) != "55P03":
                raise
            log_lock_refusal(db.logger, _LOCATION_LOCK_ERROR, exc, writer=writer_on_stack())
            yield None, _LOCATION_LOCK_ERROR
            return

        with lock_refusal_boundary(session, _LOCATION_LOCK_ERROR, db.logger):
            yield session, ""


class TransactionLocationConfig(DatabaseConfigReadMixin):
    """Read generator inputs and attachments without opening or closing the writer's session."""

    _stored_multisite = staticmethod(DatabaseServicesMixin._stored_multisite)

    def __init__(self, db: Any, session):
        self._db = db
        self._session = session
        self.SUFFIX_RX = db.SUFFIX_RX
        self.database_uri = db.database_uri

    def _db_session(self):
        return nullcontext(self._session)

    def _empty_if_none(self, value: Any) -> Any:
        return self._db._empty_if_none(value)

    @cached_property
    def snapshots(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        raw, effective, _ = read_database_config(self)
        return raw, effective

    @cached_property
    def _redirects(self) -> Dict[str, List[Dict[str, Any]]]:
        return self._db._service_redirects(self._session)

    @cached_property
    def _upstreams(self) -> Dict[str, List[Dict[str, Any]]]:
        return self._db._service_upstreams(self._session)

    def get_service_redirects(self) -> Dict[str, List[Dict[str, Any]]]:
        return self._redirects

    def get_service_upstreams(self) -> Dict[str, List[Dict[str, Any]]]:
        return self._upstreams

    def expansion_conflict(self) -> str:
        # Read before expansion so database exceptions reach the writer and trigger rollback.
        self.get_service_redirects()
        self.get_service_upstreams()
        try:
            expand_location_resources(*self.snapshots, self)
        except (RedirectConflictError, UpstreamConflictError) as exc:
            return str(exc)
        return ""

    def inline_locations(self, service_id: str, *, families: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
        claims: Dict[str, str] = {}
        raw, effective = self.snapshots
        for config in (raw, effective):
            if service_id in config_servers(config):
                claims.update(claimed_paths(config, scan_prefixes(service_id, config.get("MULTISITE") == "yes"), families=families))

        # Before mode or a template is configured, retain service-scoped authoring checks.
        # Generation's single-site view legitimately omits those stored service settings.
        if "MULTISITE" not in raw and effective.get("MULTISITE") != "yes" and not effective.get("USE_TEMPLATE"):
            pending = self.get_non_default_settings(with_drafts=True, original_config={"MULTISITE": {"value": "yes"}})
            claims.update(claimed_paths(pending, scan_prefixes(service_id, multisite=True), families=families))
        return claims


def saved_location_conflict(db: Any, session, pending: Optional[TransactionLocationConfig] = None) -> str:
    # `pending` lets a caller that also reads the snapshots share them instead of reading twice.
    pending = pending or TransactionLocationConfig(db, session)
    try:
        # Continue to support settings saves on schemas predating attached resources.
        with savepoint_scope(session):
            redirects = pending.get_service_redirects()
            upstreams = pending.get_service_upstreams()
    except (OperationalError, ProgrammingError) as exc:
        if not missing_table(exc):
            raise
        db.logger.warning(f"Could not load attached resources while validating config: {exc}")
        return ""
    if not redirects and not upstreams:
        return ""

    for config in pending.snapshots:
        multisite = config.get("MULTISITE") == "yes"
        for server in config_servers(config):
            paths = [rule["from_path"] for rule in redirects.get(server, ())]
            paths.extend(pool["match_path"] or "/" for pool in upstreams.get(server, ()) if pool["protocol"] != "stream")
            if error := inline_location_conflict(config, server, scan_prefixes(server, multisite), paths):
                return error
    return pending.expansion_conflict()


def written_location_conflict(db: Any, session) -> str:
    session.flush()
    return TransactionLocationConfig(db, session).expansion_conflict()


def location_settings_changed(session, changes: set[Tuple[str, Optional[int]]]) -> bool:
    if any(key in _LOCATION_SAVE_KEYS for key, _ in changes):
        return True
    numbered = {key for key, suffix in changes if suffix and suffix > 0}
    if not numbered:
        return False
    # Any numbered sibling can create or remove a slot that materializes a location key.
    groups = select(Settings.multiple).where(Settings.id.in_(_LOCATION_KEYS))
    return session.scalar(select(Settings.id).where(Settings.id.in_(numbered), Settings.multiple.in_(groups)).limit(1)) is not None


def _resource_location_claims(session, service_ids: List[str], exclude_resource_id: str) -> List[Tuple[str, str, str, str]]:
    """``[(service_id, path, kind, resource name)]`` for attached resources that mount a location.

    A redirect carries its path on the resource, shared by every attachment; an upstream pool
    carries it on the attachment, so the same pool can sit on a different path per service. A
    stream pool has no path at all and is skipped.
    """
    claims: List[Tuple[str, str, str, str]] = []
    other_resources = (ResourceAttachments.service_id.in_(service_ids), ResourceAttachments.resource_id != exclude_resource_id)
    redirects = (
        select(ResourceAttachments.service_id, Resources.name, Redirects.from_path)
        .join(Resources, Resources.id == ResourceAttachments.resource_id)
        .join(Redirects, Redirects.resource_id == Resources.id)
        .where(*other_resources)
    )
    upstreams = (
        select(ResourceAttachments.service_id, ResourceAttachments.match_path, Resources.name)
        .join(Resources, Resources.id == ResourceAttachments.resource_id)
        .join(Upstreams, Upstreams.resource_id == Resources.id)
        .where(*other_resources, Upstreams.protocol != "stream")
    )

    for row in session.execute(redirects):
        claims.append((row.service_id, row.from_path, "redirect", row.name))
    for row in session.execute(upstreams):
        claims.append((row.service_id, row.match_path, "upstream", row.name))
    return claims


def location_conflict(pending: TransactionLocationConfig, resource_id: str, path: str, service_ids: List[str], *, subject: str) -> str:
    """Return an actionable error when ``path`` is already served on one of the services.

    Refusing here keeps a configuration NGINX would reject outright out of the database,
    instead of discovering it at render time and falling back to the last valid configuration.
    """
    if not service_ids:
        return ""
    # Compare what NGINX will receive, not what was stored; the messages keep the operator's own
    # spelling, since that is what they have to go and change.
    location = rendered_location("", path)
    for service_id, claimed, kind, name in _resource_location_claims(pending._session, service_ids, resource_id):
        if rendered_location("", claimed) == location:
            return (
                f"Cannot attach {subject}: {service_id} already serves {claimed} through the {kind} “{name}”. "
                f"Detach “{name}” from {service_id}, or give one of them a different path."
            )
    for service_id in service_ids:
        inline = pending.inline_locations(service_id)
        if location in inline:
            return (
                f"Cannot attach {subject}: {service_id} already serves {path} through its own {inline[location]} settings. "
                f"Clear those settings for {path} on {service_id}, or use a different path."
            )
    return ""


def stored_service_setting(session, service_id: str, setting_id: str) -> Optional[str]:
    """The service's OWN stored value, or None when it inherits the global one.

    ``service_setting`` collapses both cases into one value, which is wrong for any caller that
    has to tell "this service overrides the global" apart from "this service follows it".
    """
    value = session.execute(
        select(Services_settings.value)
        .where(Services_settings.service_id == service_id, Services_settings.setting_id == setting_id, Services_settings.is_draft == False)  # noqa: E712
        .limit(1)
    ).scalar_one_or_none()
    return value or None


def service_setting(session, service_id: str, setting_id: str, default: str = "") -> Any:
    """One service's effective value for a setting, falling back to the global one."""
    value = stored_service_setting(session, service_id, setting_id)
    if value is None:
        value = session.execute(
            select(Global_values.value).where(Global_values.setting_id == setting_id, Global_values.is_draft == False).limit(1)  # noqa: E712
        ).scalar_one_or_none()
    return value or default


def server_type_attachment_conflict(session, config: Dict[str, Any]) -> str:
    """Reject SERVER_TYPE changes that would make an attached resource invalid."""
    if not any(key == "SERVER_TYPE" or key.endswith("_SERVER_TYPE") for key in config):
        return ""

    multisite = str(config.get("MULTISITE", "no")) == "yes"
    service_ids = set(str(config.get("SERVER_NAME", "")).split())
    attached_service_ids = set(session.scalars(select(ResourceAttachments.service_id).distinct()).all())
    if "SERVER_TYPE" in config:
        service_ids.update(attached_service_ids)
    service_ids.update(service_id for service_id in attached_service_ids if f"{service_id}_SERVER_TYPE" in config)
    for service_id in service_ids:
        # A service that stores its own SERVER_TYPE is untouched by the global key, so the global
        # default riding along in a whole-config payload must not read as a change to it. Getting
        # this wrong made every global save fail for any service with a stream upstream attached.
        explicit = config.get(f"{service_id}_SERVER_TYPE")
        if explicit is not None:
            desired = str(explicit)
        else:
            stored = stored_service_setting(session, service_id, "SERVER_TYPE")
            desired = str(stored if stored is not None else config.get("SERVER_TYPE", service_setting(session, service_id, "SERVER_TYPE", "http")))
        for resource_type, protocol in session.execute(
            select(Resources.type, Upstreams.protocol)
            .join(ResourceAttachments, ResourceAttachments.resource_id == Resources.id)
            .outerjoin(Upstreams, Upstreams.resource_id == Resources.id)
            .where(ResourceAttachments.service_id == service_id)
        ):
            if resource_type == "redirect" and desired != "http":
                return f"Cannot change {service_id} to stream while a redirect is attached"
            if resource_type == "upstream":
                wanted = "stream" if protocol == "stream" else "http"
                if desired != wanted:
                    key = f"{service_id}_SERVER_TYPE" if multisite else "SERVER_TYPE"
                    return f"Cannot set {key} to {desired} while a {protocol} upstream is attached to {service_id}"
    return ""
