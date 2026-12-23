#!/usr/bin/env python3
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from json import dumps, loads
from operator import itemgetter
from re import fullmatch
from typing import Any, Dict, List, Optional

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from model import Baseline, Requests  # type: ignore

from .common import DatabaseMixinBase, retry_on_transient_db_errors

# An IN clause carries one bind parameter per value, and every engine caps them: PostgreSQL at
# 65535, SQLite at 32766 (999 on older builds). Both the retention sweep and the scrape upsert
# build their list from row counts, so at real traffic volumes an unchunked IN raises and takes
# the whole job with it. 500 is well under every limit and keeps the statement count sane.
_IN_CLAUSE_CHUNK = 500


def _chunked(values: List[Any], size: Optional[int] = None):
    """Yield slices small enough to pass to an IN clause on every supported engine.

    The size is read at call time, not bound as a default, so the cap stays tunable.
    """
    size = size or _IN_CLAUSE_CHUNK
    for start in range(0, len(values), size):
        end = start + size
        yield values[start:end]


# Columns the UI/API may sort by; anything else falls back to ``date``.
_ORDER_COLUMNS = {
    "date": Requests.date,
    "protocol": Requests.protocol,
    "ip": Requests.ip,
    "country": Requests.country,
    "method": Requests.method,
    "url": Requests.url,
    "status": Requests.status,
    "reason": Requests.reason,
    "server_name": Requests.server_name,
    "security_mode": Requests.security_mode,
    "listen_port": Requests.listen_port,
    "client_port": Requests.client_port,
    "bytes_sent": Requests.bytes_sent,
    "bytes_received": Requests.bytes_received,
    "session_time": Requests.session_time,
}
# Facet / search-pane fields (also the columns a faceted filter may target). ``protocol`` is what
# makes the HTTP/TCP/UDP split usable: it filters and counts through the same generic path as every
# other pane, so no endpoint needs a dedicated parameter.
_FACET_COLUMNS = {
    "protocol": Requests.protocol,
    "ip": Requests.ip,
    "country": Requests.country,
    "method": Requests.method,
    "url": Requests.url,
    "status": Requests.status,
    "reason": Requests.reason,
    "server_name": Requests.server_name,
    "security_mode": Requests.security_mode,
}
# Text columns scanned by a free-text search (status is matched numerically).
_SEARCH_COLUMNS = (
    Requests.protocol,
    Requests.ip,
    Requests.country,
    Requests.method,
    Requests.url,
    Requests.reason,
    Requests.server_name,
    Requests.user_agent,
    Requests.security_mode,
)

# Hard cap on get_metrics_timeseries' bucket_count: it sizes a Python list from the
# caller-controlled (start, end) window with no other bound. Real UI presets top out at
# 30d/1h = 720 buckets; 10000 (~416 days hourly) leaves generous headroom while still
# refusing a crafted multi-decade window that would otherwise allocate tens of millions of
# list entries (authenticated-DoS -- see get_metrics_timeseries). A future "1y hourly"
# custom-range preset would need this bumped (or bucketed by day instead of hour).
MAX_TIMESERIES_BUCKETS = 10000


def _to_datetime(value: Any) -> datetime:
    """Coerce a metrics record ``date`` (Unix epoch int/float, datetime, or string) to an aware datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        with suppress(ValueError):
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        with suppress(ValueError):
            return datetime.fromisoformat(value)
    return datetime.now().astimezone()


def _safe_epoch_to_datetime(value: int, label: str) -> datetime:
    """``datetime.fromtimestamp(value, tz=timezone.utc)``, normalizing the stdlib's out-of-range
    failures (``ValueError`` past year 9999, ``OverflowError``/``OSError`` past the platform's
    ``time_t``) into a single clean ``ValueError`` so an absurd caller-supplied epoch is a 400,
    not a 500."""
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (ValueError, OverflowError, OSError) as e:
        raise ValueError(f"{label} epoch out of range: {value}") from e


def _row_to_dict(row: Requests) -> Dict[str, Any]:
    """Serialize a row into the report shape the API/UI consume (``id`` aliases ``request_id``;
    ``data`` is deserialized back from its stored JSON text)."""
    return {
        "id": row.request_id,
        "request_id": row.request_id,
        "instance_hostname": row.instance_hostname,
        # epoch seconds, matching the Lua report contract the UI consumes. _to_datetime() re-applies
        # UTC when the driver drops tzinfo on read-back (SQLite/MySQL/MariaDB return a naive datetime
        # for a UTC wall-clock value; a bare .timestamp() would then apply the local system timezone).
        "date": int(_to_datetime(row.date).timestamp()),
        "protocol": row.protocol,
        "ip": row.ip,
        "country": row.country,
        "method": row.method,
        "url": row.url,
        "status": row.status,
        "user_agent": row.user_agent,
        "reason": row.reason,
        "server_name": row.server_name,
        "data": loads(row.data) if row.data else None,
        "asn_number": row.asn_number,
        "asn_org": row.asn_org,
        "security_mode": row.security_mode,
        # Stream-only; null on an HTTP row. Kept out of the HTTP columns rather than folded into
        # them so nothing has to guess which vocabulary a value is written in.
        "listen_port": row.listen_port,
        "client_port": row.client_port,
        "bytes_sent": row.bytes_sent,
        "bytes_received": row.bytes_received,
        "session_time": row.session_time,
    }


def _build_request_row(request_id: str, record: Dict[str, Any], instance_hostname: str, created_at: datetime) -> Requests:
    """Build a ``Requests`` row from a scraped record. ``data`` (the WAF detail blob, a dict in the
    Lua payload) is stored as JSON text so it round-trips back to a dict on read.

    HTTP and L4 fields are stored as sent, empty meaning absent: an instance that predates the
    protocol split sends neither ``protocol`` nor any L4 field, and its records are HTTP."""
    raw_data = record.get("data")
    return Requests(
        request_id=request_id,
        instance_hostname=instance_hostname,
        date=_to_datetime(record.get("date")),
        protocol=str(record.get("protocol") or "http").lower()[:8],
        ip=str(record.get("ip") or ""),
        country=str(record.get("country") or ""),
        method=_str_or_none(record.get("method"), 16),
        url=_str_or_none(record.get("url")),
        status=int(record.get("status") or 0),
        user_agent=record.get("user_agent"),
        reason=str(record.get("reason") or ""),
        server_name=str(record.get("server_name") or ""),
        data=dumps(raw_data) if raw_data not in (None, "") else None,
        asn_number=record.get("asn_number"),
        asn_org=record.get("asn_org"),
        security_mode=str(record.get("security_mode") or ""),
        listen_port=_int_or_none(record.get("listen_port")),
        client_port=_int_or_none(record.get("client_port")),
        bytes_sent=_int_or_none(record.get("bytes_sent")),
        bytes_received=_int_or_none(record.get("bytes_received")),
        session_time=_float_or_none(record.get("session_time")),
        created_at=created_at,
    )


def _int_or_none(value: Any) -> Optional[int]:
    """Coerce a scraped numeric to int, or None. NGINX hands some of these back as strings,
    and $upstream_response_time is a comma-separated list when several upstreams were tried —
    a value we would rather drop than half-parse into a misleading number."""
    if value is None or isinstance(value, bool):
        return None
    with suppress(TypeError, ValueError):
        return int(float(value))
    return None


def _float_or_none(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    with suppress(TypeError, ValueError):
        return float(value)
    return None


def _str_or_none(value: Any, limit: Optional[int] = None) -> Optional[str]:
    """Truncate to the column width (``None`` for an unbounded ``Text`` column). A cipher name or
    content-type longer than its column would abort the whole batch on MySQL/MariaDB rather than
    lose one field."""
    if value is None or value == "":
        return None
    return str(value)[:limit] if limit else str(value)


def _build_baseline_row(request_id: str, record: Dict[str, Any], instance_hostname: str, created_at: datetime) -> Baseline:
    """Build a ``Baseline`` row from a scraped sample. Deliberately no ``ip``: the sample
    models traffic shape, not identity."""
    return Baseline(
        request_id=request_id,
        instance_hostname=instance_hostname,
        date=_to_datetime(record.get("date")),
        server_name=str(record.get("server_name") or "")[:256],
        method=str(record.get("method") or "")[:16],
        uri=str(record.get("uri") or ""),
        status=int(record.get("status") or 0),
        request_time=_float_or_none(record.get("request_time")),
        request_length=_int_or_none(record.get("request_length")),
        body_bytes_sent=_int_or_none(record.get("body_bytes_sent")),
        upstream_time=_float_or_none(record.get("upstream_time")),
        connection_requests=_int_or_none(record.get("connection_requests")),
        http_version=_str_or_none(record.get("http_version"), 16),
        scheme=_str_or_none(record.get("scheme"), 8),
        content_type=_str_or_none(record.get("content_type"), 256),
        content_length=_int_or_none(record.get("content_length")),
        ssl_protocol=_str_or_none(record.get("ssl_protocol"), 16),
        ssl_cipher=_str_or_none(record.get("ssl_cipher"), 64),
        country=str(record.get("country") or "")[:16],
        asn_number=_int_or_none(record.get("asn_number")),
        ip_version=_int_or_none(record.get("ip_version")),
        user_agent=record.get("user_agent"),
        created_at=created_at,
    )


# Reasons whose recorded status is the *remediation's* own rather than a block code, because the
# plugin answered the request itself -- or bounced the client somewhere else -- and the origin was
# never reached. CrowdSec 1.8 serves its AppSec bot-detection challenge page with a 200, a
# ``workflows`` redirect action exits with a 3xx, and antibot serves its challenge page on
# ``ngx.OK``; without this arm all three are stored with a reason and shown nowhere. Keyed on the
# reason and not on a widened status range on purpose: a range that admitted 2xx and 3xx would drag
# in every ordinary-looking row a future plugin records for some other purpose. Mirrored in Lua by
# the reason arm inside ``is_report()`` (``src/common/core/metrics/metrics.lua``), which spells the
# same reasons inline rather than in a table -- the Lua unit harness lifts that function out of the
# module, where an upvalue would be nil.
#
# Compared lowercased on both sides: ``reason`` is a plain ``String`` column, so ``IN`` is
# case-sensitive on PostgreSQL and case-insensitive under MariaDB's default collation. Every
# producer writes ``self.id``, which is lowercase, so this changes no verdict today -- it stops the
# two engines from disagreeing the day one does not. ``reason`` *is* indexed
# (``model.py``: ``index=True``) and ``lower()`` is not sargable against that index -- but this arm
# sits inside an ``or_()`` that already contains ``Requests.protocol != "http"``, so the clause was
# never index-driven to begin with and nothing is lost.
_SELF_SERVED_REASONS = ("crowdsec", "workflows", "antibot")


def _status_code(value: str) -> Optional[int]:
    """A status term as the integer the column holds, or ``None``: PostgreSQL refuses text and anything past 32 bits."""
    value = value.strip()
    return int(value) if value.isdecimal() and len(value) <= 9 else None


def _blocking_clause():
    """A row where the request was actually stopped, or would have been outside ``detect``.

    This is the report filter exactly as it stood before a self-served remediation could be a
    report — blocked (4xx), merely detected (any status), or a stream session (a report by
    construction: Lua only buffers one when a plugin set a reason, and an NGINX session status is
    not an HTTP code, so the 4xx test does not apply. Before this arm existed the stream path had
    to pin every deny to 403 to survive the filter).

    Kept as its own predicate because the two questions came apart. "Show me this row" and "this
    row is evidence someone attacked me" used to have one answer; a served challenge and a workflow
    redirect are rows the operator asked to *see* and that nobody was blocked by. The analytical
    views (top offenders, threat map, the overview timeseries) ask the second question and must use
    this one — a visitor shown a captcha is not an offender."""
    return or_(
        and_(Requests.status >= 400, Requests.status < 500),
        Requests.security_mode == "detect",
        Requests.protocol != "http",
    )


def _report_clause():
    """A row is a report when it was blocked or detected (``_blocking_clause``) **or** when a
    plugin answered the request itself (``_SELF_SERVED_REASONS``, any status).

    Mirrored in Lua by ``is_report()`` (``src/common/core/metrics/metrics.lua``)."""
    return or_(
        _blocking_clause(),
        func.lower(Requests.reason).in_(_SELF_SERVED_REASONS),
    )


def _filter_conditions(search: str = "", filters: Optional[Dict[str, List[str]]] = None, *, blocking_only: bool = False) -> list:
    """WHERE clauses selecting reports, narrowed by free-text ``search`` and faceted ``filters``.

    ``blocking_only`` narrows to rows something was actually stopped by (``_blocking_clause``), for
    the views that count attacks rather than list events."""
    conditions = [_blocking_clause() if blocking_only else _report_clause()]
    if search:
        like = f"%{search}%"
        clauses = [col.ilike(like) for col in _SEARCH_COLUMNS]
        status = _status_code(search)
        if status is not None:
            clauses.append(Requests.status == status)
        conditions.append(or_(*clauses))
    if filters:
        for field, values in filters.items():
            col = _FACET_COLUMNS.get(field)
            if col is not None and values:
                if col is Requests.status:
                    values = [code for code in map(_status_code, values) if code is not None]  # none left: no row
                conditions.append(col.in_(values))
    return conditions


def _filtered_select(search: str = "", filters: Optional[Dict[str, List[str]]] = None):
    """``SELECT`` over reports, narrowed by free-text ``search`` and faceted ``filters``."""
    return select(Requests).where(*_filter_conditions(search, filters))


class DatabaseMetricsMixin(DatabaseMixinBase):
    """Blocked-request reports persistence (``bw_metrics_requests``)."""

    @retry_on_transient_db_errors
    def batch_upsert_metrics_requests(self, records: List[Dict[str, Any]], *, instance_hostname: str = "") -> str:
        """Insert blocked-request report rows, skipping any ``(instance_hostname, request_id)`` already
        stored (idempotent re-scrape) and collapsing duplicates within the batch. Returns "" on success.

        The periodic scrape job is the single writer per instance; a rare concurrent insert that races
        the existence check is absorbed by re-querying and re-inserting only the still-missing remainder
        (rather than aborting the whole batch on the unique-constraint violation)."""
        err = self._batch_upsert_by_request_id(Requests, _build_request_row, records, instance_hostname, "metrics")
        if err:
            return err
        snapshots = {}
        for record in records:
            data = record.get("data")
            if (
                record.get("reason") == "bad behavior"
                and isinstance(data, dict)
                and fullmatch(r"http:[A-Za-z0-9]{32}", str(data.get("ban_id", "")))
                and not data.get("evidence_missing")
                and isinstance(data.get("events"), list)
                and len(data["events"]) == data.get("event_count")
                and len(data["events"]) <= 10000
                and all(isinstance(event, dict) for event in data["events"])
            ):
                snapshots[str(record.get("id") or record.get("request_id") or "")] = data
        if snapshots:
            try:
                with self._db_session() as session:
                    if self.readonly:
                        return "The database is read-only, the changes will not be saved"
                    for chunk in _chunked(list(snapshots)):
                        rows = session.scalars(
                            select(Requests).where(
                                Requests.instance_hostname == instance_hostname, Requests.request_id.in_(chunk), Requests.reason == "bad behavior"
                            )
                        ).all()
                        for row in rows:
                            old = loads(row.data) if row.data else None
                            new = snapshots[row.request_id]
                            if isinstance(old, dict) and old.get("evidence_missing") is True and old.get("ban_id") == new["ban_id"]:
                                # Compare the original JSON too: a concurrent repair must never be overwritten.
                                session.execute(update(Requests).where(Requests.id == row.id, Requests.data == row.data).values(data=dumps(new)))
                    session.commit()
            except Exception as err:
                return str(err)
        return ""

    @retry_on_transient_db_errors
    def get_metrics_request_data(self, request_id: str, *, instance_hostname: Optional[str] = None) -> Any:
        """Read an exact report's durable JSON without relying on an instance buffer."""
        with self._db_session() as session:
            query = select(Requests.data).where(Requests.request_id == request_id, _report_clause())
            if instance_hostname is not None:
                query = query.where(Requests.instance_hostname == instance_hostname)
            data = session.scalar(query.order_by(Requests.date.desc(), Requests.id.desc()).limit(1))
            return loads(data) if data else None

    @retry_on_transient_db_errors
    def batch_upsert_metrics_baseline(self, records: List[Dict[str, Any]], *, instance_hostname: str = "") -> str:
        """Insert sampled baseline rows. Same idempotent re-scrape contract as the blocked
        reports: dedup on ``(instance_hostname, request_id)``. Returns "" on success."""
        return self._batch_upsert_by_request_id(Baseline, _build_baseline_row, records, instance_hostname, "baseline")

    def _batch_upsert_by_request_id(self, model, build_row, records: List[Dict[str, Any]], instance_hostname: str, label: str) -> str:
        """Shared insert path for the two scraped tables: both are keyed on
        ``(instance_hostname, request_id)`` and both are written by the same once-a-minute job,
        so they need identical duplicate collapsing and conflict handling."""
        if not records:
            return ""

        # collapse duplicates within the batch (last record for an id wins)
        by_id: Dict[str, Dict[str, Any]] = {}
        for record in records:
            rid = str(record.get("id") or record.get("request_id") or "")
            if rid:
                by_id[rid] = record
        if not by_id:
            return ""

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            now = datetime.now().astimezone()
            ids = list(by_id.keys())
            last_error = ""
            # Two attempts: on a concurrent unique-conflict, re-query the stored ids (now including the
            # racing rows) and re-insert only the remainder, so one conflict never drops the whole batch.
            for _attempt in (1, 2):
                existing = set()
                for chunk in _chunked(ids):
                    existing.update(
                        session.scalars(select(model.request_id).where(model.instance_hostname == instance_hostname, model.request_id.in_(chunk))).all()
                    )
                to_add = [build_row(rid, by_id[rid], instance_hostname, now) for rid in ids if rid not in existing]
                if not to_add:
                    return ""
                session.add_all(to_add)
                try:
                    session.commit()
                    return ""
                except IntegrityError as e:
                    session.rollback()
                    last_error = str(e)
                except BaseException as e:
                    return str(e)
        # both attempts hit a persistent unique conflict (abnormal for a single writer) — surface it
        # rather than reporting a silent success that hides un-inserted rows / a real constraint bug.
        return last_error or f"{label} batch upsert: unresolved unique conflict after retry"

    @retry_on_transient_db_errors
    def get_metrics_requests(
        self,
        *,
        start: int = 0,
        length: int = 10,
        search: str = "",
        order_column: str = "date",
        order_dir: str = "desc",
        filters: Optional[Dict[str, List[str]]] = None,
        count_only: bool = False,
    ) -> Dict[str, Any]:
        """Return persisted reports as ``{total, filtered, data}``.

        ``total`` is every stored row; ``filtered`` is the count after the report clause,
        ``search`` and ``filters`` (ignoring pagination); ``data`` is the requested page.
        """
        with self._db_session() as session:
            total = session.scalar(select(func.count()).select_from(Requests)) or 0
            stmt = _filtered_select(search, filters)
            filtered = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            if count_only:
                return {"total": total, "filtered": filtered, "data": []}

            column = _ORDER_COLUMNS.get(order_column, Requests.date)
            stmt = stmt.order_by(column.asc() if order_dir == "asc" else column.desc())
            if length is not None and length >= 0:
                stmt = stmt.offset(max(0, start)).limit(length)
            rows = session.scalars(stmt).all()
            return {"total": total, "filtered": filtered, "data": [_row_to_dict(row) for row in rows]}

    @retry_on_transient_db_errors
    def get_metrics_facets(self, *, search: str = "", filters: Optional[Dict[str, List[str]]] = None) -> Dict[str, Dict[Any, Dict[str, int]]]:
        """Per-field search-pane facet counts: ``{field: {value: {"total": N, "count": M}}}``.

        Faithful to the metrics Lua endpoint (``metrics.lua:772-785``), replacing the per-instance Redis
        facet hashes with SQL ``GROUP BY``:
          * ``total`` counts the whole report set, ignoring ``search`` and all pane selections;
          * ``count`` counts the currently-shown set — report clause + ``search`` + **all** panes (a
            field's own selection included, exactly like the Lua ``filtered_ids`` gate). ``total`` keeps
            every value visible while ``count`` reflects the active filter.

        NULL is not a facet value. The HTTP columns are null on a stream session and vice versa, and
        a pane offering "None" as something to filter by would be offering the absence of a notion,
        not a value — the protocol pane is where that distinction belongs.
        """
        report_only = _report_clause()
        filtered = _filter_conditions(search, filters)
        facets: Dict[str, Dict[Any, Dict[str, int]]] = {}
        with self._db_session() as session:
            for field, column in _FACET_COLUMNS.items():
                totals = dict(session.execute(select(column, func.count()).where(report_only, column.is_not(None)).group_by(column)).all())
                counts = dict(session.execute(select(column, func.count()).where(*filtered, column.is_not(None)).group_by(column)).all())
                facets[field] = {value: {"total": total, "count": counts.get(value, 0)} for value, total in totals.items()}
        return facets

    @retry_on_transient_db_errors
    def get_metrics_threatmap(
        self,
        *,
        start: int,
        end: int,
        recent_limit: int = 50,
        facet_limit: int = 25,
        filters: Optional[Dict[str, List[str]]] = None,
    ) -> Dict[str, Any]:
        """Everything the threatmap page paints, for the window ``[start, end)``, in one round trip:
        ``{count, by_country, by_server, by_reason, recent}``.

        Deliberately not ``get_metrics_facets``: that fires two ``GROUP BY`` per facet field across
        all 8 fields (16 queries) and ignores the date window entirely. The map reads 3 fields over
        one day, so this is 3 ``GROUP BY`` + 1 bounded ``SELECT``.

        ``count`` is summed over the *whole* country facet before truncation, so the "TODAY" counter
        stays correct however few rows the caller asks for. It is not queried separately: one less
        round trip, and the counter agrees with the map by construction. That matters because
        ``country`` legitimately holds the non-ISO sentinels ``local`` (private client IP),
        ``unknown`` (lookup failure) and ``""``: they never join a map polygon, so a separately
        queried total would silently exceed the sum of the countries drawn. The caller buckets them
        as "not localised" instead.

        Facets come back as lists sorted by count descending then name ascending — deterministic
        across engines (no ``ORDER BY`` on a ``GROUP BY`` is unspecified), and directly usable both
        as the map's fill source and as the top-N panels.

        ``facet_limit`` truncates each list. This is a payload bound, not a display choice: a
        deployment with 5 000 services (1.7's stated target) would otherwise ship 5 000 server rows
        on every poll, to every open board, to render five of them. ``distinct`` reports how many
        values existed before truncation so the caller can say what it is hiding rather than
        silently showing a partial list. The country facet is exempt: the map needs every country
        it can colour, and that list is bounded by ~250 anyway.

        Raises ``ValueError`` (a 400 at the API boundary, not a 500) on an epoch the stdlib cannot
        represent as a datetime.
        """
        start_dt = _safe_epoch_to_datetime(start, "start")
        end_dt = _safe_epoch_to_datetime(end, "end")
        conditions = _filter_conditions("", filters, blocking_only=True) + [Requests.date >= start_dt, Requests.date < end_dt]

        def _facet(session, column) -> List[Dict[str, Any]]:
            rows = session.execute(select(column, func.count()).where(*conditions).group_by(column)).all()
            return sorted(({"name": name or "", "count": count} for name, count in rows), key=lambda f: (-f["count"], f["name"]))

        limit = max(1, facet_limit)
        with self._db_session() as session:
            by_country = _facet(session, Requests.country)
            by_server = _facet(session, Requests.server_name)
            by_reason = _facet(session, Requests.reason)
            recent = session.scalars(select(Requests).where(*conditions).order_by(Requests.date.desc()).limit(max(1, recent_limit))).all()

        return {
            # Summed before truncation — the counter must not shrink when the caller asks for
            # fewer facet rows.
            "count": sum(facet["count"] for facet in by_country),
            "distinct": {"country": len(by_country), "server": len(by_server), "reason": len(by_reason)},
            "by_country": by_country,
            "by_server": by_server[:limit],
            "by_reason": by_reason[:limit],
            "recent": [_row_to_dict(row) for row in recent],
        }

    @retry_on_transient_db_errors
    def get_metrics_timeseries(
        self,
        *,
        start: int,
        end: int,
        bucket: str = "hour",
        filters: Optional[Dict[str, List[str]]] = None,
    ) -> Dict[str, Any]:
        """Time-bucketed report counts over ``[start, end)`` (Unix epoch seconds), plus the same
        count over the immediately-preceding equal-length window for a period-over-period trend
        delta. Bucketing is done in Python rather than per-engine SQL (``date_trunc``/
        ``DATE_FORMAT``/``strftime``) to stay portable across all 4 supported engines — the query
        itself is bounded by the date range, not the whole table, but every matching row's ``date``
        is still materialized into Python to bucket it: O(rows-in-range), not O(buckets). Fine for
        dashboard-sized windows (hours/days); a "last 30 days" pull on a high-traffic WAF table can
        still be a large scan — if that shows up as slow, move the bucketing to per-engine SQL
        (``date_trunc``/``DATE_FORMAT``/``strftime``) instead.

        ``bucket`` accepts ``"hour"``; anything else (including typos) is treated as ``"day"``.

        Raises ``ValueError`` (400 at the API/UI boundary, not a 500) if the requested window
        would need more than ``MAX_TIMESERIES_BUCKETS`` buckets, or if ``start``/``end`` are
        epochs the stdlib can't represent as a datetime -- both computed/checked before any
        DB query or list allocation happens.
        """
        bucket_seconds = 3600 if bucket == "hour" else 86400
        window = end - start
        bucket_count = max(1, -(-window // bucket_seconds))  # ceil division
        if bucket_count > MAX_TIMESERIES_BUCKETS:
            raise ValueError(f"requested range too large: {bucket_count} buckets exceeds {MAX_TIMESERIES_BUCKETS}")

        start_dt = _safe_epoch_to_datetime(start, "start")
        end_dt = _safe_epoch_to_datetime(end, "end")
        prev_start_dt = _safe_epoch_to_datetime(start - window, "start")

        conditions = _filter_conditions("", filters, blocking_only=True) + [Requests.date >= start_dt, Requests.date < end_dt]
        prev_conditions = _filter_conditions("", filters, blocking_only=True) + [Requests.date >= prev_start_dt, Requests.date < start_dt]

        with self._db_session() as session:
            dates = session.scalars(select(Requests.date).where(*conditions)).all()
            prev_total = session.scalar(select(func.count()).select_from(select(Requests).where(*prev_conditions).subquery())) or 0

        counts = [0] * bucket_count
        for d in dates:
            # SQLite drops tzinfo on read-back (returns a naive datetime representing UTC wall-clock
            # time); .timestamp() on a naive datetime uses the local system timezone, which would
            # silently shift every bucket index outside UTC. _to_datetime() (below) already carries
            # this exact "treat naive as UTC" fix for the write path — reuse it here for reads.
            idx = int((_to_datetime(d).timestamp() - start) // bucket_seconds)
            if 0 <= idx < bucket_count:
                counts[idx] += 1

        total = len(dates)
        trend_pct = round(((total - prev_total) / prev_total) * 100, 1) if prev_total else None
        return {
            "buckets": [start + i * bucket_seconds for i in range(bucket_count)],
            "counts": counts,
            "total": total,
            "prev_total": prev_total,
            "trend_pct": trend_pct,
        }

    @retry_on_transient_db_errors
    def get_metrics_top_offenders(
        self,
        *,
        start: int,
        end: int,
        limit: int = 10,
        filters: Optional[Dict[str, List[str]]] = None,
    ) -> List[Dict[str, Any]]:
        """Top attacker IPs in ``[start, end)`` by block count, with country/ASN attribution
        (``None`` for rows predating the ASN migration), the most frequent block reason, and
        first/last-seen timestamps."""
        start_dt = _safe_epoch_to_datetime(start, "start")
        end_dt = _safe_epoch_to_datetime(end, "end")
        conditions = _filter_conditions("", filters, blocking_only=True) + [Requests.date >= start_dt, Requests.date < end_dt]

        with self._db_session() as session:
            rows = session.execute(
                select(Requests.ip, Requests.country, Requests.asn_number, Requests.asn_org, Requests.reason, Requests.date).where(*conditions)
            ).all()

        by_ip: Dict[str, Dict[str, Any]] = {}
        for ip, country, asn_number, asn_org, reason, date in rows:
            entry = by_ip.setdefault(
                ip,
                {"ip": ip, "country": country, "asn_number": asn_number, "asn_org": asn_org, "blocks": 0, "reasons": {}, "first_seen": date, "last_seen": date},
            )
            # asn_number/asn_org are nullable and only populated post-ASN-migration (NULL on older
            # rows); country is NOT NULL but can still be "" (unset) pre-lookup. Row order across
            # engines is unspecified (no ORDER BY), so coalesce instead of trusting whichever row
            # landed first — once a truthy value is seen for an IP it's kept, and a later truthy
            # value backfills a still-empty field. Makes attribution order-independent by construction.
            entry["country"] = entry["country"] or country
            entry["asn_number"] = entry["asn_number"] or asn_number
            entry["asn_org"] = entry["asn_org"] or asn_org
            entry["blocks"] += 1
            entry["reasons"][reason] = entry["reasons"].get(reason, 0) + 1
            entry["first_seen"] = min(entry["first_seen"], date)
            entry["last_seen"] = max(entry["last_seen"], date)

        offenders = [
            {
                "ip": entry["ip"],
                "country": entry["country"],
                "asn_number": entry["asn_number"],
                "asn_org": entry["asn_org"],
                "blocks": entry["blocks"],
                "top_reason": max(entry["reasons"].items(), key=itemgetter(1))[0],
                # _to_datetime() re-applies UTC when the driver drops tzinfo on read-back (see the
                # module docstring note on _row_to_dict's "date" field / get_metrics_timeseries above) —
                # a bare .timestamp() on a naive datetime would silently apply the host's local timezone.
                "first_seen": int(_to_datetime(entry["first_seen"]).timestamp()),
                "last_seen": int(_to_datetime(entry["last_seen"]).timestamp()),
            }
            for entry in by_ip.values()
        ]
        offenders.sort(key=itemgetter("blocks"), reverse=True)
        return offenders[:limit]

    @retry_on_transient_db_errors
    def get_metrics_top_rules(self, *, start: int, end: int, limit: int = 10) -> List[Dict[str, Any]]:
        """Most-frequently-fired ModSecurity rule IDs in ``[start, end)``, tallied from the
        ``data.ids`` JSON array each modsecurity-reason row carries (see ``utils.get_reason`` in
        ``utils.lua``). Non-modsecurity rows carry no ``ids`` and are skipped."""
        start_dt = _safe_epoch_to_datetime(start, "start")
        end_dt = _safe_epoch_to_datetime(end, "end")
        conditions = [Requests.reason == "modsecurity", Requests.date >= start_dt, Requests.date < end_dt]

        with self._db_session() as session:
            blobs = session.scalars(select(Requests.data).where(*conditions)).all()

        tally: Dict[str, int] = {}
        for blob in blobs:
            if not blob:
                continue
            try:
                parsed = loads(blob)
            except (TypeError, ValueError):
                continue
            for rule_id in (parsed or {}).get("ids", []) or []:
                tally[str(rule_id)] = tally.get(str(rule_id), 0) + 1

        ranked = sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))
        return [{"rule_id": rule_id, "count": count} for rule_id, count in ranked[:limit]]

    @retry_on_transient_db_errors
    def cleanup_metrics_by_age(self, days: int) -> str:
        """Delete reports older than ``days``. Returns ``"Removed N metrics requests by age"``."""
        return self._cleanup_by_age(Requests, days, "metrics requests")

    @retry_on_transient_db_errors
    def cleanup_metrics_by_count(self, max_rows: int) -> str:
        """Keep only the ``max_rows`` newest reports. Returns ``"Removed N metrics requests by count"``."""
        return self._cleanup_by_count(Requests, max_rows, "metrics requests")

    @retry_on_transient_db_errors
    def cleanup_baseline_by_age(self, days: int) -> str:
        """Delete baseline samples older than ``days``.

        The baseline needs its own retention, and a much tighter one: at 1% of 10k req/s it
        grows by ~8.6M rows a day against the blocked table's 1M-row total default, so sharing
        the reports policy would let it swamp the database."""
        return self._cleanup_by_age(Baseline, days, "baseline records")

    @retry_on_transient_db_errors
    def cleanup_baseline_by_count(self, max_rows: int) -> str:
        """Keep only the ``max_rows`` newest baseline samples."""
        return self._cleanup_by_count(Baseline, max_rows, "baseline records")

    def _cleanup_by_age(self, model, days: int, label: str) -> str:
        removed = 0
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            cutoff = datetime.now().astimezone() - timedelta(days=days)
            removed = session.execute(delete(model).where(model.date < cutoff), execution_options={"synchronize_session": False}).rowcount
            try:
                session.commit()
            except BaseException as e:
                return str(e)
        return f"Removed {removed} {label} by age"

    def _cleanup_by_count(self, model, max_rows: int, label: str) -> str:
        removed = 0
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            rows_count = session.scalar(select(func.count()).select_from(model)) or 0
            if rows_count > max_rows:
                ids_to_delete = list(session.scalars(select(model.id).order_by(model.date.asc()).limit(rows_count - max_rows)).all())
                for chunk in _chunked(ids_to_delete):
                    removed += session.execute(delete(model).where(model.id.in_(chunk)), execution_options={"synchronize_session": False}).rowcount
                try:
                    session.commit()
                except BaseException as e:
                    return str(e)
        return f"Removed {removed} {label} by count"
