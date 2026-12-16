#!/usr/bin/env python3
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime, timedelta
from heapq import heappush, heapreplace, nlargest
from itertools import chain
from json import dumps as json_dumps, loads
from math import isfinite
from operator import itemgetter
from os import getenv
from re import fullmatch
from threading import Lock
from time import monotonic
from traceback import format_exc
from typing import Any, List, Literal, Optional, Tuple, Union

from urllib.parse import quote, unquote

from API import API  # type: ignore
from ApiCaller import ApiCaller, MIN_RELOAD_TIMEOUT  # type: ignore
from reload_outcome import PSEUDO_HOSTS, normalize_host, parse_failover_message  # type: ignore
from reload_utils import RELOAD_CONFIRM_HTTP_WAIT, wait_for_reload  # type: ignore

from app.utils import LOGGER, RESERVED_SERVICE_NAMES

from redis_keys import facet_key, initialized_key, is_cluster, requests_key  # type: ignore

# Short-lived process-local cache for home page aggregates. /home recomputes a
# full 7-day Redis aggregation on every load; caching it for a few seconds makes
# repeated/concurrent loads near-instant. Per-process (each gunicorn worker has
# its own), backed by a shared Redis snapshot (see _get/_set_shared_home_aggregates)
# so workers reuse one computation. Worst-case staleness is ~2x _HOME_AGG_CACHE_TTL:
# a worker can adopt another's snapshot near its TTL edge and hold it locally for a
# further TTL. Fine for a coarse 7-day dashboard.
_HOME_AGG_CACHE: dict[tuple, tuple[float, dict]] = {}
_HOME_AGG_CACHE_TTL = 30.0
# Serializes cache misses so concurrent /home loads compute the aggregation once
# (single-flight) instead of each running the full Redis scan in parallel.
_HOME_AGG_LOCK = Lock()


def encode_search_panes(panes: dict[str, list[str]]) -> str:
    """Serialize pane selections as `field1:v1,v2;field2:v3`, percent-encoding each value so `,` and `;` inside a value cannot split it."""
    return ";".join(f"{field}:{','.join(quote(value, safe='') for value in values)}" for field, values in panes.items())


def decode_search_panes(search_panes: str) -> dict[str, list[str]]:
    """Inverse of `encode_search_panes`."""
    pane_filters: dict[str, list[str]] = {}
    if not search_panes:
        return pane_filters
    for field_filter in search_panes.split(";"):
        if ":" in field_filter:
            field, values = field_filter.split(":", 1)
            pane_filters[field] = [unquote(value) for value in values.split(",")]
    return pane_filters


def _loads_lenient(raw):
    """``json.loads`` that survives invalid UTF-8 in stored bytes.

    ModSecurity matched data keeps its raw bytes after CRS transformations (latin-1
    accents, for example), so a stored report can hold bytes that strict decoding rejects.
    Those bytes become U+FFFD; anything still not JSON raises ``ValueError`` as before.
    ``loads`` goes first so BOM, UTF-16 and UTF-32 payloads keep the detection it does on bytes.
    """
    try:
        return loads(raw)
    except UnicodeDecodeError:
        if not isinstance(raw, (bytes, bytearray)):
            raise
        return loads(bytes(raw).decode("utf-8", "replace"))


def _copy_home_aggregates(agg: dict) -> dict:
    """Structured shallow copy of a home-aggregates dict.

    The cached entry is shared across requests for the TTL window, so callers
    must never receive the cached object directly — a single in-place mutation
    would poison every concurrent reader. This copies the known structure (a few
    hundred small entries) cheaply instead of a recursive deepcopy.
    """
    return {
        "request_countries": {k: dict(v) for k, v in agg.get("request_countries", {}).items()},
        "top_blocked_ips": {k: dict(v) for k, v in agg.get("top_blocked_ips", {}).items()},
        "blocked_unique_ips": agg.get("blocked_unique_ips", 0),
        "time_buckets": dict(agg.get("time_buckets", {})),
        "request_statuses": dict(agg.get("request_statuses", {})),
    }


# Sentinel distinguishing "no redis_client argument passed" (fetch one) from an
# explicit ``None`` (Redis disabled/unreachable — use the fallback, don't refetch).
_REDIS_UNSET = object()


def _parse_count(value: Any, default: int = 0) -> int:
    """Parse a plain integer or ``k``/``m`` shorthand (``10k``, ``1m``).

    Mirrors the Lua metrics ``parse_count`` (regex ``^%d+[kKmM]?$``) so the UI scan
    cap honours the same ``METRICS_MAX_BLOCKED_REQUESTS_REDIS`` value the Redis list
    is trimmed to, instead of ``int("10k")`` throwing and silently falling back.
    Only digits plus an optional ``k``/``m`` suffix are accepted; anything else
    (``1.5k``, negatives, exponents) returns ``default``, matching the Lua parser
    and the config-schema regex rather than diverging from them.
    """
    if isinstance(value, (int, float)):
        return int(value)
    try:
        s = str(value).strip().lower()
    except Exception:
        return default
    match = fullmatch(r"(\d+)([km]?)", s)
    if not match:
        return default
    return int(match.group(1)) * {"": 1, "k": 1000, "m": 1000000}[match.group(2)]


class UnusableInstanceAPI:
    """Stands in for the client of an instance row whose port nothing can be reached on (1.6.18 stored `5000x` and `70000`).

    An `ApiCaller` with no client reports success, so the row gets a client that fails every request with the reason:
    ping, reload, stop and the bans answer "Can't ..." instead of "done".
    """

    def __init__(self, hostname: str, port: Any, https_port: Any) -> None:
        self.endpoint = f"{hostname}/"
        self.reason = f"the port stored for this instance is not usable (port: {port!r}, https port: {https_port!r}), correct it in the instance settings"

    def request(self, method: str, url: str, **kwargs: Any) -> Tuple[bool, str, None, None]:
        return False, self.reason, None, None


def _api_caller(instance: dict) -> Tuple[ApiCaller, bool]:
    """The `ApiCaller` of an instance row, and whether the row is usable. An unusable row is logged and answers every request with a failure."""
    api = API.try_from_instance(instance, logger=LOGGER)
    if api is None:
        return ApiCaller([UnusableInstanceAPI(instance["hostname"], instance.get("port"), instance.get("https_port"))]), False  # type: ignore[list-item]
    return ApiCaller([api]), True


class Instance:
    hostname: str
    name: str
    method: Literal["ui", "scheduler", "autoconf", "manual"]
    status: Literal["loading", "up", "down", "failover"]
    type: Literal["static", "container", "pod"]
    creation_date: datetime
    last_seen: datetime
    apiCaller: ApiCaller
    last_reload_error: Optional[str]

    def __init__(
        self,
        hostname: str,
        name: str,
        method: Literal["ui", "scheduler", "autoconf", "manual"],
        status: Literal["loading", "up", "down", "failover"],
        type: Literal["static", "container", "pod"],
        creation_date: datetime,
        last_seen: datetime,
        apiCaller: ApiCaller,
        last_reload_error: Optional[str] = None,
    ) -> None:
        self.hostname = hostname
        self.name = name
        self.method = method
        self.status = status
        self.type = type
        self.creation_date = creation_date
        self.last_seen = last_seen
        self.apiCaller = apiCaller or ApiCaller()
        self.last_reload_error = last_reload_error

    @staticmethod
    def from_hostname(hostname: str, db) -> Optional["Instance"]:
        instance = db.get_instance(hostname)
        if not instance:
            return None

        api_caller, usable = _api_caller(instance)
        return Instance(
            instance["hostname"],
            instance["server_name"],
            instance["method"],
            instance["status"] if usable else "down",
            instance["type"],
            instance["creation_date"],
            instance["last_seen"],
            api_caller,
        )

    @property
    def id(self) -> str:
        return self.hostname

    def reload(self) -> str:
        try:
            result, responses = self.apiCaller.send_to_apis(
                "POST",
                f"/reload?test={'no' if getenv('DISABLE_CONFIGURATION_TESTING', 'no').lower() == 'yes' else 'yes'}",
                timeout=(5, MIN_RELOAD_TIMEOUT),
                response=True,
            )
            pending, failed = wait_for_reload(self.apiCaller.apis, responses or {}, RELOAD_CONFIRM_HTTP_WAIT)
            if result and not failed and pending:
                return f"Can't reload instance {self.hostname}: reload signalled, confirmation still pending ({', '.join(pending.values())})."
            if failed:
                return f"Can't reload instance {self.hostname}: {', '.join(failed.values())}"
        except BaseException as e:
            return f"Can't reload instance {self.hostname}: {e}"

        if result:
            return f"Instance {self.hostname} has been reloaded."
        return f"Can't reload instance {self.hostname}"

    def start(self) -> str:
        raise NotImplementedError("Method not implemented yet")
        try:
            result = self.apiCaller.send_to_apis("POST", "/start")[0]
        except BaseException as e:
            return f"Can't start instance {self.hostname}: {e}"

        if result:
            return f"Instance {self.hostname} has been started."
        return f"Can't start instance {self.hostname}"

    def stop(self) -> str:
        try:
            result = self.apiCaller.send_to_apis("POST", "/stop")[0]
        except BaseException as e:
            return f"Can't stop instance {self.hostname}: {e}"

        if result:
            return f"Instance {self.hostname} has been stopped."
        return f"Can't stop instance {self.hostname}"

    def restart(self) -> str:
        try:
            result = self.apiCaller.send_to_apis("POST", "/restart")[0]
        except BaseException as e:
            return f"Can't restart instance {self.hostname}: {e}"

        if result:
            return f"Instance {self.hostname} has been restarted."
        return f"Can't restart instance {self.hostname}"

    def ban(self, ip: str, exp: float, reason: str, service: str, ban_scope: str = "global") -> str:
        try:
            # Ensure ban_scope is either 'global' or 'service'
            if ban_scope not in ("global", "service"):
                ban_scope = "global"

            # If ban_scope is service but no valid service provided, default to global
            if ban_scope == "service" and (not service or service in RESERVED_SERVICE_NAMES):
                ban_scope = "global"

            result = self.apiCaller.send_to_apis("POST", "/ban", data={"ip": ip, "exp": exp, "reason": reason, "service": service, "ban_scope": ban_scope})[0]
        except BaseException as e:
            return f"Can't ban {ip} on instance {self.hostname}: {e}"

        if result:
            scope_text = "globally" if ban_scope == "global" else f"for service {service}"
            return f"IP {ip} has been banned {scope_text} on instance {self.hostname} for {exp} seconds{f' with reason: {reason}' if reason else ''}."
        return f"Can't ban {ip} on instance {self.hostname}"

    def unban(self, ip: str, service: Optional[str] = None, ban_scope: str = "global") -> str:
        try:
            # Prepare request data
            data = {"ip": ip, "ban_scope": ban_scope}
            if service and service not in RESERVED_SERVICE_NAMES:
                data["service"] = service
            result = self.apiCaller.send_to_apis("POST", "/unban", data=data)[0]
        except BaseException as e:
            service_text = f" for service {service}" if service else ""
            return f"Can't unban {ip}{service_text} on instance {self.hostname}: {e}"

        if result:
            service_text = f" for service {service}" if service else ""
            return f"IP {ip} has been unbanned{service_text} on instance {self.hostname}."
        return f"Can't unban {ip} on instance {self.hostname}"

    def bans(self) -> Tuple[str, dict[str, Any]]:
        try:
            result = self.apiCaller.send_to_apis("GET", "/bans", response=True)
        except BaseException as e:
            return f"Can't get bans from instance {self.hostname}: {e}", {}

        if result[0]:
            return "", result[1]
        return f"Can't get bans from instance {self.hostname}", result[1]

    def reports(self) -> Tuple[bool, dict[str, Any]]:
        return self.apiCaller.send_to_apis("GET", "/metrics/requests", response=True)

    def reports_query(
        self,
        start: int = 0,
        length: int = 10,
        search: str = "",
        order_column: str = "date",
        order_dir: str = "desc",
        search_panes: str = "",
        count_only: bool = False,
    ) -> Tuple[bool, dict[str, Any]]:
        """Query reports with pagination and filtering support"""
        params = {
            "start": start,
            "length": length,
            "search": quote(search),
            "order_column": order_column,
            "order_dir": order_dir,
            "search_panes": quote(search_panes),
            "count_only": "true" if count_only else "false",
        }
        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        return self.apiCaller.send_to_apis("GET", f"/metrics/requests/query?{query_string}", response=True)

    def metrics(self, plugin_id) -> Tuple[bool, dict[str, Any]]:
        return self.apiCaller.send_to_apis("GET", f"/metrics/{plugin_id}", response=True)

    def metrics_redis(self) -> Tuple[bool, dict[str, Any]]:
        return self.apiCaller.send_to_apis("GET", "/redis/stats", response=True)

    def ping(self, plugin_id: Optional[str] = None) -> Tuple[Union[bool, str], dict[str, Any]]:
        if not plugin_id:
            try:
                result = self.apiCaller.send_to_apis("GET", "/ping")
            except BaseException as e:
                return f"Can't ping instance {self.hostname}: {e}", {}

            if result[0]:
                return f"Instance {self.hostname} is up", result[1]
            return f"Can't ping instance {self.hostname}", result[1]
        return self.apiCaller.send_to_apis("POST", f"/{plugin_id}/ping", response=True)

    def data(self, plugin_endpoint) -> Tuple[bool, dict[str, Any]]:
        return self.apiCaller.send_to_apis("GET", f"/{plugin_endpoint}", response=True)


class InstancesUtils:
    _REPORT_PANE_FIELDS = ["ip", "country", "method", "url", "status", "reason", "server_name", "security_mode"]
    _REPORT_PANE_MAX_VALUES = 200

    def __init__(self, db):
        self.__db = db
        # The UI has no job cache on disk: the instances' API certificate it pins comes from the database.
        API.pin_from_database(db)

    # Mirrors the METRICS_MAX_BLOCKED_REQUESTS_REDIS default in
    # src/common/core/metrics/plugin.json. A larger fallback here would let a failed
    # config read authorise a scan wider than the operator ever configured.
    _DEFAULT_MAX_BLOCKED_REQUESTS_REDIS = 10000

    def _get_max_blocked_requests_redis(self) -> int:
        default_max = self._DEFAULT_MAX_BLOCKED_REQUESTS_REDIS
        try:
            # Filtered: an unfiltered get_config() pulls the whole global configuration
            # out of the database, and this runs on every Redis read path.
            config = self.__db.get_config(global_only=True, methods=False, filtered_settings=("METRICS_MAX_BLOCKED_REQUESTS_REDIS",))
            value = _parse_count(config.get("METRICS_MAX_BLOCKED_REQUESTS_REDIS", default_max), default_max)
            return max(0, value)
        except Exception:
            return default_max

    def _get_redis_scan_window(self, redis_client, max_requests: int) -> Tuple[int, Optional[int]]:
        """Return ``(start_index, total)`` for a capped scan of the "requests" list.

        The length is returned alongside the offset so callers can pass it into the
        iterators, which would otherwise issue their own LLEN for the same list on
        the same request. ``total`` is None when the length could not be read, which
        is the iterators' signal to fall back to chunk-based termination.
        """
        try:
            total = int(redis_client.llen(requests_key(is_cluster(redis_client))) or 0)
        except Exception:
            return 0, None
        if max_requests <= 0:
            return 0, total
        return max(0, total - max_requests), total

    @staticmethod
    def _decode_redis_text(value: Any) -> str:
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)

    # Below this many fields, read a facet hash with a single HGETALL instead of
    # an HSCAN cursor loop. Above it, HGETALL would block the Redis server and
    # materialize the whole hash, so the cursor loop is kept.
    _FACET_HGETALL_MAX = 50000

    # Bounded re-reads of a page whose generation changed under a concurrent push.
    _FAST_PAGE_ATTEMPTS = 3

    def _iter_redis_hash(self, redis_client, hash_key: str, *, count: int = 1000):
        """Yield ``(raw_field, raw_value)`` pairs from a Redis hash.

        Uses HGETALL (1 round-trip) for small hashes, falling back to an HSCAN
        cursor loop for large ones to keep Redis non-blocking and memory bounded.
        """
        try:
            hlen = int(redis_client.hlen(hash_key) or 0)
        except Exception:
            hlen = None

        if hlen is not None and hlen <= self._FACET_HGETALL_MAX:
            for raw_field, raw_value in redis_client.hgetall(hash_key).items():
                yield raw_field, raw_value
            return

        cursor = 0
        while True:
            cursor, raw_pairs = redis_client.hscan(hash_key, cursor=cursor, count=count)
            for raw_field, raw_value in raw_pairs.items():
                yield raw_field, raw_value
            if cursor == 0:
                break

    def _get_redis_request_state(self, redis_client) -> Optional[dict]:
        """Read the metrics writer's certificate for the current retained list.

        The certificate and the list length are fetched in one pipelined round trip.
        Besides halving the cost, sending them together narrows the window in which a
        concurrent push can land between the two reads and make a valid certificate
        look stale.
        """
        with suppress(ValueError, TypeError):
            cluster = is_cluster(redis_client)
            pipe = redis_client.pipeline(transaction=False)
            pipe.get(initialized_key(cluster))
            pipe.llen(requests_key(cluster))
            raw_state, raw_length = pipe.execute()
            state = loads(raw_state or "null")
            if isinstance(state, dict) and state.get("version") == 2 and state.get("length") == int(raw_length or 0):
                return state
        return None

    @staticmethod
    def _decode_redis_report(raw) -> Optional[dict]:
        try:
            report = _loads_lenient(raw)
            if not isinstance(report, dict):
                return None
            report_id = report.get("id")
            if report_id is not None and not isinstance(report_id, (str, int, float)):
                return None
            if not isfinite(float(report.get("date", 0) or 0)):
                return None
            return report
        except (ValueError, TypeError, OverflowError):
            return None

    def _get_redis_pane_counts_from_facets(
        self, redis_client, pane_fields: List[str], *, state: Optional[dict] = None
    ) -> Optional[dict[str, dict[str, dict[str, int]]]]:
        # "nonfast" is a paging property: one legacy row raises it while the facets stay
        # exactly the count of state["valid"], which is what the per-field check below
        # verifies. Only _get_redis_requests_fast_page needs a nonfast-free list.
        cluster = is_cluster(redis_client)
        state = state or self._get_redis_request_state(redis_client)
        if not state:
            return None
        pane_counts: dict[str, dict[str, dict[str, int]]] = {}

        for field in pane_fields:
            max_values = max(0, self._REPORT_PANE_MAX_VALUES)
            top_heap: list[tuple[int, str]] = []
            # Only labels that distinct raw keys can share are summed in a dict. Valid UTF-8 decodes
            # one-to-one, so the two merging steps are the replacement character (invalid bytes, or a
            # literal U+FFFD) and the empty key mapped to "N/A". Ordinary labels stay in the bounded heap.
            collidable: dict[str, int] = {}
            total = 0
            try:
                for raw_value, raw_count in self._iter_redis_hash(redis_client, facet_key(cluster, field)):
                    value = self._decode_redis_text(raw_value) or "N/A"
                    count = int(self._decode_redis_text(raw_count))
                    if count <= 0:
                        raise ValueError("invalid facet count")
                    total += count
                    if max_values == 0:
                        continue
                    if value == "N/A" or "\ufffd" in value:
                        collidable[value] = collidable.get(value, 0) + count
                        continue
                    item = (count, value)
                    if len(top_heap) < max_values:
                        heappush(top_heap, item)
                    elif item > top_heap[0]:
                        heapreplace(top_heap, item)
                if total != state.get("valid"):
                    continue
            except Exception:
                continue

            top = nlargest(max_values, chain(top_heap, ((count, value) for value, count in collidable.items())))
            pane_counts[field] = {value: {"total": count, "count": count} for count, value in sorted(top, key=lambda item: (-item[0], item[1]))}

        # Concurrent trim/push invalidates the snapshot rather than combining generations.
        if self._get_redis_request_state(redis_client) != state:
            return None
        if len(pane_counts) != len(pane_fields):
            # Deep validation piggybacks on this existing scan. Ask the next metrics
            # timer to repair the cache, but never invalidate a newer writer generation.
            with suppress(Exception):
                marker = redis_client.get(initialized_key(cluster))
                if loads(marker) == state:
                    redis_client.eval(
                        "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0",
                        1,
                        initialized_key(cluster),
                        marker,
                    )
        return pane_counts

    def _get_redis_pane_counts_streaming_fallback(
        self,
        redis_client,
        *,
        max_requests: int,
        pane_fields: List[str],
    ) -> dict[str, dict[str, dict[str, int]]]:
        pane_counts: dict[str, dict[str, dict[str, int]]] = {field: {} for field in pane_fields}
        seen_ids: set = set()
        scan_start_idx, scan_total = self._get_redis_scan_window(redis_client, max_requests)

        for report in self._iter_redis_requests(redis_client, chunk_size=256, pipeline_batch=1, start_index=scan_start_idx, total=scan_total):
            report_id = report.get("id")
            if report_id is not None:
                if report_id in seen_ids:
                    continue
                seen_ids.add(report_id)

            for field in pane_fields:
                value = str(report.get(field, "N/A"))
                if value not in pane_counts[field]:
                    pane_counts[field][value] = {"total": 0, "count": 0}
                pane_counts[field][value]["total"] += 1
                pane_counts[field][value]["count"] += 1

        return pane_counts

    def _get_redis_requests_fast_page(
        self,
        redis_client,
        *,
        max_requests: int,
        start: int,
        length: int,
        order_dir: str,
        state: Optional[dict] = None,
    ) -> Optional[tuple[int, list[dict[str, Any]]]]:
        """Fast pagination for default date queries, preserving Redis insertion order.

        The writer validates legacy data during facet rebuild. Uncertified lists
        and page anomalies return None so the caller uses logical streaming offsets.
        """
        if length <= 0:
            return None

        cluster = is_cluster(redis_client)

        # A worker sync burst changes the generation between the two reads on a busy
        # deployment; re-page the new one instead of taking a transient change for a
        # permanent disqualification and streaming the whole retained list.
        for _ in range(self._FAST_PAGE_ATTEMPTS):
            if state is None:
                state = self._get_redis_request_state(redis_client)
            if not state or state.get("nonfast") != 0:
                return None
            total_requests = state["length"]

            if total_requests <= 0:
                return 0, []

            # The certificate is the writer's own length, already checked against LLEN.
            scan_start_idx = max(0, total_requests - max_requests) if max_requests > 0 else 0
            capped_total = max(0, total_requests - scan_start_idx)
            if capped_total <= 0 or start >= capped_total:
                return capped_total, []

            reports: list[dict[str, Any]] = []
            seen_ids: set = set()
            next_idx = scan_start_idx + start if order_dir == "asc" else total_requests - 1 - start
            remaining_scan = min(capped_total - start, length)

            while len(reports) < length and remaining_scan > 0 and scan_start_idx <= next_idx < total_requests:
                fetch_count = min(length, remaining_scan)
                remaining_scan -= fetch_count
                if order_dir == "asc":
                    start_idx = next_idx
                    end_idx = start_idx + fetch_count - 1
                    next_idx = end_idx + 1
                else:
                    # Descending order: newest first from the capped window.
                    end_idx = next_idx
                    start_idx = end_idx - fetch_count + 1
                    next_idx = start_idx - 1

                raw_chunk = redis_client.lrange(requests_key(cluster), start_idx, end_idx)
                if not raw_chunk:
                    break
                if order_dir == "desc":
                    raw_chunk.reverse()

                for report_raw in raw_chunk:
                    report = self._decode_redis_report(report_raw)
                    if report is None:
                        return None

                    report_id = report.get("id")
                    if report_id is not None:
                        if report_id in seen_ids:
                            return None
                        seen_ids.add(report_id)

                    reports.append(report)
                    if len(reports) == length:
                        break

            current = self._get_redis_request_state(redis_client)
            if current != state:
                # Re-page the generation just observed rather than reading it again.
                state = current
                continue
            if len(reports) != min(length, capped_total - start):
                return None
            return capped_total, reports
        return None

    def _last_reload_errors(self) -> dict[str, str]:
        """The scheduler's last refusal of each instance, by normalized hostname (empty when none or unreadable)."""
        try:
            metadata = self.__db.get_metadata()
            if not isinstance(metadata, dict) or not metadata.get("failover"):
                return {}
            entries = parse_failover_message(metadata.get("failover_message") or "")
        except Exception as e:
            LOGGER.debug(f"Couldn't read the last reload errors: {e}")
            return {}
        # `(earlier)` and `(scheduler)` are not instances: they only show in the banner.
        return {host: message for host, message in (entries or {}).items() if host not in PSEUDO_HOSTS}

    def get_instances(self, status: Optional[Literal["loading", "up", "down", "failover"]] = None, *, with_reload_errors: bool = False) -> List[Instance]:
        instances = []
        # Opt-in: the reload, ban and ping paths also list instances and do not need the extra query.
        reload_errors = self._last_reload_errors() if with_reload_errors else {}
        for instance in self.__db.get_instances():
            # A row with an unusable port is listed as down, so the page that corrects it still renders.
            api_caller, usable = _api_caller(instance)
            instance_status = instance["status"] if usable else "down"
            if status and instance_status != status:
                continue
            instances.append(
                Instance(
                    instance["hostname"],
                    instance["name"],
                    instance["method"],
                    instance_status,
                    instance["type"],
                    instance["creation_date"],
                    instance["last_seen"],
                    api_caller,
                    reload_errors.get(normalize_host(instance["hostname"])),
                )
            )
        return instances

    def reload_instances(self, *, instances: Optional[List[Instance]] = None) -> Union[list[str], str]:
        return [
            instance.name for instance in instances or self.get_instances() if instance.status == "down" or instance.reload().startswith("Can't reload")
        ] or "Successfully reloaded instances"

    def ban(
        self, ip: str, exp: float, reason: str, service: str, ban_scope: str = "global", *, instances: Optional[List[Instance]] = None
    ) -> Union[list[str], str]:
        return [
            instance.name
            for instance in instances or self.get_instances(status="up")
            if instance.ban(ip, exp, reason, service, ban_scope).startswith("Can't ban")
        ] or ""

    def unban(self, ip: str, service: Optional[str] = None, ban_scope: str = "global", *, instances: Optional[List[Instance]] = None) -> Union[list[str], str]:
        return [
            instance.name for instance in instances or self.get_instances(status="up") if instance.unban(ip, service, ban_scope).startswith("Can't unban")
        ] or ""

    @staticmethod
    def _gather_from_instances(instances: List["Instance"], collect) -> List[dict[str, Any]]:
        """Query every instance at once instead of one after another.

        Each call is a blocking HTTP round trip, so a serial loop cost the sum of
        every instance's latency on a page that only needs the slowest one.
        """
        if not instances:
            return []
        if len(instances) == 1:
            return collect(instances[0])
        gathered: List[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=min(len(instances), 8)) as executor:
            for result in executor.map(collect, instances):
                gathered.extend(result)
        return gathered

    def get_bans(self, hostname: Optional[str] = None, *, instances: Optional[List[Instance]] = None) -> List[dict[str, Any]]:
        """Get unique bans from all instances or a specific instance and sort them by expiration date"""

        def get_instance_bans(instance: Instance) -> List[dict[str, Any]]:
            resp, instance_bans = instance.bans()
            if resp:
                return []
            return instance_bans[instance.hostname].get("data", [])

        bans: List[dict[str, Any]] = []
        if hostname:
            instance = Instance.from_hostname(hostname, self.__db)
            if not instance:
                return []
            bans = get_instance_bans(instance)
        else:
            bans = self._gather_from_instances(instances or self.get_instances(status="up"), get_instance_bans)

        # Improved deduplication that considers IP, scope, and service combination
        # A unique ban is defined by the combination of IP address, ban scope, and service
        unique_bans = {}
        for item in sorted(bans, key=itemgetter("exp")):
            # Normalize ban scope if not present
            if "ban_scope" not in item:
                if item.get("service", "_") == "_":
                    item["ban_scope"] = "global"
                else:
                    item["ban_scope"] = "service"

            # Create a unique key that combines IP, ban scope, service and kind, so a CrowdSec lease and an explicit ban stay apart
            ban_key = (item["ip"], item["ban_scope"], item.get("service", "_"), item.get("kind", "ban"))
            if ban_key not in unique_bans:
                unique_bans[ban_key] = item

        return list(unique_bans.values())

    def get_reports(self, hostname: Optional[str] = None, *, instances: Optional[List[Instance]] = None) -> List[dict[str, Any]]:
        """Get reports from all instances or a specific instance and sort them by date"""

        def get_instance_reports(instance: Instance) -> List[dict[str, Any]]:
            resp, instance_reports = instance.reports()
            if not resp:
                return []
            return (instance_reports[instance.hostname].get("msg") or {"requests": []}).get("requests", [])

        reports: List[dict[str, Any]] = []
        if hostname:
            instance = Instance.from_hostname(hostname, self.__db)
            if not instance:
                return []
            reports = get_instance_reports(instance)
        else:
            reports = self._gather_from_instances(instances or self.get_instances(status="up"), get_instance_reports)

        return sorted(reports, key=itemgetter("date"), reverse=True)

    def get_report_data(
        self,
        report_id: str,
        hostname: Optional[str] = None,
        *,
        instances: Optional[List[Instance]] = None,
    ) -> Optional[Any]:
        """Get the `data` field for a specific report ID."""
        from app.routes.utils import get_redis_client

        if not report_id:
            return None

        redis_client = get_redis_client()
        # A cap of 0 keeps reports out of Redis entirely; it does not mean there are none.
        # The instances still buffer them, so treat it like no Redis at all rather than
        # answering empty while every instance holds a full window.
        max_redis_requests = self._get_max_blocked_requests_redis() if redis_client else 0

        if redis_client and max_redis_requests > 0 and not hostname:
            try:
                scan_start_idx, scan_total = self._get_redis_scan_window(redis_client, max_redis_requests)
                # Iterate newest-first and stop at the first match: the tail-most
                # occurrence of an id is its most recent one, so this avoids the
                # full O(N) scan the forward loop needed to pick the max-date match.
                for report in self._iter_redis_requests_reverse(redis_client, chunk_size=2000, start_index=scan_start_idx, total=scan_total):
                    if str(report.get("id", "")) == report_id:
                        return self._resolve_ban_evidence(report.get("data", {}), redis_client, instances=instances)
            except Exception as e:
                LOGGER.warning(f"Failed to fetch report data from Redis: {e}")

        # Fallback to instance APIs (or when hostname is specified)
        best_match = None
        best_date = float("-inf")
        target_instances = []
        if hostname:
            instance = Instance.from_hostname(hostname, self.__db)
            if instance:
                target_instances = [instance]
            else:
                # A non-instance hostname can be sent by the UI (e.g. service/server_name).
                # Fall back to searching across instances instead of returning no data.
                target_instances = instances or self.get_instances(status="up")
        else:
            target_instances = instances or self.get_instances(status="up")

        for instance in target_instances:
            try:
                resp, instance_reports = instance.reports()
            except Exception:
                continue
            if not resp:
                continue
            reports = (instance_reports.get(instance.hostname, {}).get("msg") or {"requests": []}).get("requests", [])
            if not isinstance(reports, list):
                continue
            for report in reports:
                if str(report.get("id", "")) != report_id:
                    continue
                report_date = float(report.get("date", 0) or 0)
                if report_date >= best_date:
                    best_date = report_date
                    best_match = report

        if best_match is None:
            return None
        return self._resolve_ban_evidence(best_match.get("data", {}), redis_client, instances=instances or target_instances)

    def _resolve_ban_evidence(self, data: Any, redis_client, *, instances: Optional[List[Instance]] = None) -> Any:
        if not isinstance(data, dict) or "ban_id" not in data:
            return data
        ban_id = data["ban_id"]
        missing = {**data, "evidence_missing": True}
        if not isinstance(ban_id, str) or not fullmatch(r"[A-Za-z0-9:_.@~-]{1,256}", ban_id):
            return missing

        def resolved(evidence):
            if (
                not isinstance(evidence, dict)
                or evidence.get("ban_id") != ban_id
                or not isinstance(evidence.get("events"), list)
                or not evidence["events"]
                or any(not isinstance(event, dict) for event in evidence["events"])
            ):
                return None
            # Keep PRO's list contract and the historical settings on every event.
            summary = {key: value for key, value in evidence.items() if key not in ("events", "server_name")}
            return [{**event, **summary} for event in evidence["events"]]

        if redis_client:
            try:
                payload = redis_client.get(f"{requests_key(is_cluster(redis_client))}:ban_evidence:{ban_id}")
                result = resolved(_loads_lenient(payload)) if payload else None
                if result is not None:
                    return result
            except Exception as e:
                LOGGER.warning(f"Failed to fetch ban evidence from Redis: {e}")
        for instance in instances or self.get_instances(status="up"):
            try:
                ok, response = instance.metrics(f"badbehavior/ban/{quote(ban_id, safe='')}")
                result = resolved(response.get(instance.hostname, {}).get("msg")) if ok else None
                if result is not None:
                    return result
            except Exception as e:
                LOGGER.warning(f"Failed to fetch ban evidence from {instance.hostname}: {e}")
        return missing

    def get_reports_pane_counts(
        self,
        hostname: Optional[str] = None,
        *,
        instances: Optional[List[Instance]] = None,
    ) -> dict[str, dict[str, dict[str, int]]]:
        """Get SearchPanes counts without loading report pages in memory."""
        from app.routes.utils import get_redis_client

        pane_fields = self._REPORT_PANE_FIELDS
        redis_client = get_redis_client()
        # A cap of 0 keeps reports out of Redis entirely; it does not mean there are none.
        # The instances still buffer them, so treat it like no Redis at all rather than
        # answering empty while every instance holds a full window.
        max_redis_requests = self._get_max_blocked_requests_redis() if redis_client else 0

        if redis_client and max_redis_requests > 0 and not hostname:
            try:
                # The facets cover the whole retained list, which the 5 s trim leaves above
                # the cap for most of every tick. Discarding them there means a full
                # streaming scan on nearly every page load.
                facet_counts = self._get_redis_pane_counts_from_facets(redis_client, pane_fields) or {}
                missing_fields = [field for field in pane_fields if field not in facet_counts]
                if not missing_fields:
                    return facet_counts
                facet_counts.update(
                    self._get_redis_pane_counts_streaming_fallback(
                        redis_client,
                        max_requests=max_redis_requests,
                        pane_fields=missing_fields,
                    )
                )
                return facet_counts
            except Exception as e:
                LOGGER.warning(f"Failed to compute pane counts from Redis: {e}")

        # Fallback to instances when Redis is unavailable or scoped by hostname.
        reports = self.get_reports(hostname=hostname, instances=instances)
        return self._calculate_pane_counts(reports, reports)

    def get_reports_query(
        self,
        start: int = 0,
        length: int = 10,
        search: str = "",
        order_column: str = "date",
        order_dir: str = "desc",
        search_panes: str = "",
        count_only: bool = False,
        include_pane_counts: bool = True,
        hostname: Optional[str] = None,
        *,
        instances: Optional[List[Instance]] = None,
    ) -> dict[str, Any]:
        """Get paginated and filtered reports using optimized query endpoint.

        This method uses memory-efficient streaming to process large Redis datasets.
        Pane counts are computed incrementally during the streaming pass.
        """
        from app.routes.utils import get_redis_client

        redis_client = get_redis_client()

        def matches_filters(report: dict[str, Any], search_value: str, pane_filters: dict[str, list[str]]) -> bool:
            if search_value:
                search_lower = search_value.lower()
                if not any(
                    search_lower in str(report.get(field, "")).lower()
                    for field in ("id", "ip", "country", "method", "url", "status", "user_agent", "reason", "server_name")
                ):
                    return False

            for field, allowed_values in pane_filters.items():
                if str(report.get(field, "N/A")) not in allowed_values:
                    return False

            return True

        # A cap of 0 keeps reports out of Redis entirely; it does not mean there are none.
        # The instances still buffer them, so treat it like no Redis at all rather than
        # answering empty while every instance holds a full window.
        max_redis_requests = self._get_max_blocked_requests_redis() if redis_client else 0

        # If Redis is available, use it for optimized queries
        if redis_client and max_redis_requests > 0 and not hostname:
            try:
                pane_filters = decode_search_panes(search_panes)
                pane_fields = self._REPORT_PANE_FIELDS
                selected_pane_values = {field: set(values) for field, values in pane_filters.items()}
                max_pane_values = max(0, self._REPORT_PANE_MAX_VALUES)
                pane_counts_enabled = include_pane_counts
                can_use_precomputed_pane_counts = pane_counts_enabled and search == "" and not pane_filters
                # Read once for the facet scan, the paging decision and the count shortcut;
                # each helper still re-reads it afterwards to validate its own snapshot.
                certificate = self._get_redis_request_state(redis_client) if can_use_precomputed_pane_counts else None
                precomputed_pane_counts = self._get_redis_pane_counts_from_facets(redis_client, pane_fields, state=certificate) if certificate else None
                precomputed_pane_counts = precomputed_pane_counts or {}
                use_precomputed_pane_counts = all(field in precomputed_pane_counts for field in pane_fields)
                pane_counts = {field: precomputed_pane_counts.get(field, {}) for field in pane_fields} if pane_counts_enabled else {}

                # Complete facets do not imply a pageable list: only a certificate with no
                # nonfast row guarantees every retained row is countable and uniquely identified.
                is_pageable = bool(certificate and use_precomputed_pane_counts and certificate.get("nonfast") == 0)

                is_default_fast_path = (
                    search == ""
                    and not pane_filters
                    and order_column == "date"
                    and order_dir in ("asc", "desc")
                    and length != -1
                    and not count_only
                    and (not pane_counts_enabled or (use_precomputed_pane_counts and is_pageable))
                )
                if is_default_fast_path:
                    fast_page = self._get_redis_requests_fast_page(
                        redis_client,
                        max_requests=max_redis_requests,
                        start=start,
                        length=length,
                        order_dir=order_dir,
                        state=certificate if is_pageable else None,
                    )
                    if fast_page is not None:
                        total_count, fast_reports = fast_page
                        return {"total": total_count, "filtered": total_count, "data": fast_reports, "pane_counts": pane_counts}
                    precomputed_pane_counts = {}
                    pane_counts = {field: {} for field in pane_fields} if pane_counts_enabled else {}
                    use_precomputed_pane_counts = False

                if count_only and use_precomputed_pane_counts and is_pageable:
                    total_requests = certificate["length"]
                    scan_start_idx = max(0, total_requests - max_redis_requests) if max_redis_requests > 0 else 0
                    capped_total = max(0, total_requests - scan_start_idx)
                    return {"total": capped_total, "filtered": capped_total, "data": [], "pane_counts": pane_counts}

                seen_ids: set = set()
                valid_total = 0
                filtered_count = 0
                filtered_requests: List[dict[str, Any]] = []

                use_heap_pagination = not count_only and length != -1 and order_column == "date" and (start + length) > 0
                top_k = start + length if use_heap_pagination else 0
                top_reports: List[tuple[float, int, dict[str, Any]]] = []
                heap_seq = 0
                is_desc = order_dir == "desc"

                scan_start_idx, scan_total = self._get_redis_scan_window(redis_client, max_redis_requests)
                for report in self._iter_redis_requests(redis_client, chunk_size=256, pipeline_batch=1, start_index=scan_start_idx, total=scan_total):
                    report_id = report.get("id")
                    if report_id is not None:
                        if report_id in seen_ids:
                            continue
                        seen_ids.add(report_id)

                    valid_total += 1
                    matches = matches_filters(report, search, pane_filters)

                    if pane_counts_enabled:
                        # Update pane counts incrementally to avoid a second pass.
                        for field in pane_fields:
                            if field in precomputed_pane_counts:
                                continue
                            value = str(report.get(field, "N/A"))
                            if value not in pane_counts[field]:
                                # Keep pane maps bounded for high-cardinality fields
                                # while always retaining currently selected values.
                                if max_pane_values and len(pane_counts[field]) >= max_pane_values and value not in selected_pane_values.get(field, set()):
                                    continue
                                pane_counts[field][value] = {"total": 0, "count": 0}
                            pane_counts[field][value]["total"] += 1
                            if matches:
                                pane_counts[field][value]["count"] += 1

                    if matches:
                        filtered_count += 1
                        if not count_only:
                            if use_heap_pagination:
                                date_value = float(report.get("date", 0) or 0)
                                heap_key = date_value if is_desc else -date_value
                                item = (heap_key, heap_seq, report)
                                heap_seq += 1
                                if len(top_reports) < top_k:
                                    heappush(top_reports, item)
                                elif heap_key > top_reports[0][0]:
                                    heapreplace(top_reports, item)
                            else:
                                filtered_requests.append(report)

                if count_only:
                    return {"total": valid_total, "filtered": filtered_count, "data": [], "pane_counts": pane_counts if pane_counts_enabled else {}}

                if use_heap_pagination:
                    selected_reports = [item[2] for item in top_reports]
                    selected_reports = self._sort_reports(selected_reports, order_column, order_dir)
                    paginated = selected_reports[start:] if length == -1 else selected_reports[start : start + length]  # noqa: E203
                else:
                    # Sort and paginate
                    filtered_requests = self._sort_reports(filtered_requests, order_column, order_dir)
                    if length == -1:
                        paginated = filtered_requests
                    else:
                        paginated = filtered_requests[start : start + length]  # noqa: E203
                    # Clear the large list after pagination to help GC
                    del filtered_requests

                return {"total": valid_total, "filtered": filtered_count, "data": paginated, "pane_counts": pane_counts}
            except Exception as e:
                LOGGER.error(f"Error querying Redis for reports: {e}")
                LOGGER.debug(format_exc())
                # Fall through to instance queries

        # Query instances directly
        result = {"total": 0, "filtered": 0, "data": [], "pane_counts": {}}

        if hostname:
            instance = Instance.from_hostname(hostname, self.__db)
            if instance:
                api_result = instance.reports_query(start, length, search, order_column, order_dir, search_panes, count_only)
                if api_result[0] and isinstance(api_result[1], dict):
                    instance_response = api_result[1].get(instance.hostname, {}).get("msg", {})
                    if isinstance(instance_response, dict):
                        result = instance_response
        else:
            # Aggregate from all instances
            all_data = []
            total_count = 0

            for instance in instances or self.get_instances(status="up"):
                api_result = instance.reports_query(0, -1, search, order_column, "desc", search_panes, False)
                if api_result[0] and isinstance(api_result[1], dict):
                    instance_response = api_result[1].get(instance.hostname, {}).get("msg", {})
                    if isinstance(instance_response, dict) and "data" in instance_response:
                        all_data.extend(instance_response["data"])
                        total_count = max(total_count, instance_response.get("total", 0))

            # Deduplicate by ID
            seen_ids = set()
            unique_data = []
            for report in all_data:
                if report.get("id") not in seen_ids:
                    seen_ids.add(report.get("id"))
                    unique_data.append(report)

            if count_only:
                pane_counts = self._calculate_pane_counts(unique_data, unique_data) if include_pane_counts else {}
                result = {"total": total_count, "filtered": len(unique_data), "data": [], "pane_counts": pane_counts}
            else:
                # Sort and paginate
                sorted_data = self._sort_reports(unique_data, order_column, order_dir)
                if length == -1:
                    paginated = sorted_data
                else:
                    paginated = sorted_data[start : start + length]  # noqa: E203

                pane_counts = self._calculate_pane_counts(unique_data, unique_data)

                result = {"total": total_count, "filtered": len(unique_data), "data": paginated, "pane_counts": pane_counts}

        return result

    def _apply_report_filters(self, reports: List[dict], search: str, search_panes: str) -> List[dict]:
        """Apply search and search panes filters to reports"""
        filtered = reports

        # Global search
        if search:
            search_lower = search.lower()
            filtered = [
                r
                for r in filtered
                if any(
                    search_lower in str(r.get(field, "")).lower()
                    for field in ("id", "ip", "country", "method", "url", "status", "user_agent", "reason", "server_name")
                )
            ]

        # Search panes filters (format: field1:value1,value2;field2:value3)
        if search_panes:
            for field, allowed_values in decode_search_panes(search_panes).items():
                filtered = [r for r in filtered if str(r.get(field, "N/A")) in allowed_values]

        return filtered

    def _sort_reports(self, reports: List[dict], order_column: str, order_dir: str) -> List[dict]:
        """Sort reports by specified column and direction"""
        reverse = order_dir == "desc"

        if order_column == "date":
            return sorted(reports, key=lambda x: float(x.get("date", 0) or 0), reverse=reverse)

        def sort_key(report: dict):
            # Numbers sort before text and anything else (the "data" dict, a missing field) sorts by its
            # string form, so a mixed column never raises TypeError.
            value = report.get(order_column, "")
            return (0, value, "") if isinstance(value, (int, float)) else (1, 0, str(value))

        return sorted(reports, key=sort_key, reverse=reverse)

    def _iter_redis_requests(self, redis_client, chunk_size: int = 2000, start_index: int = 0, pipeline_batch: int = 25, total: Optional[int] = None):
        """Lazily yield decoded request reports from the Redis "requests" list.

        LRANGE calls are batched through a non-transactional pipeline
        (``pipeline_batch`` ranges per round-trip) instead of one round-trip per
        chunk, collapsing ~50 sequential LRANGE calls into ~2. The generator
        stays lazy: at most one batch of look-ahead is fetched before yielding,
        so a caller that breaks early wastes at most ``pipeline_batch`` chunks.
        """
        start = max(0, start_index)
        cluster = is_cluster(redis_client)

        # Bound the scan with the list length so we don't pipeline ranges past the
        # end of it. Callers that already computed a scan window pass it in; only
        # fetch it when they did not. On error, fall back to short/empty-chunk
        # termination (the original contract).
        if total is None:
            try:
                total = int(redis_client.llen(requests_key(cluster)) or 0)
            except Exception:
                total = None

        while True:
            if total is not None and start >= total:
                break

            pipe = redis_client.pipeline(transaction=False)
            issued = 0
            s = start
            for _ in range(pipeline_batch):
                if total is not None and s >= total:
                    break
                pipe.lrange(requests_key(cluster), s, s + chunk_size - 1)
                issued += 1
                s += chunk_size
            if issued == 0:
                break

            results = pipe.execute()

            stop = False
            for chunk in results:
                if not chunk:
                    stop = True
                    break
                for report_raw in chunk:
                    report = self._decode_redis_report(report_raw)
                    if report is not None:
                        yield report
                if len(chunk) < chunk_size:
                    stop = True
                    break
            if stop:
                break
            start = s

    def _iter_redis_requests_reverse(self, redis_client, chunk_size: int = 2000, start_index: int = 0, total: Optional[int] = None):
        """Lazily yield decoded reports newest-first (tail -> head).

        RPUSH appends the newest report at the tail, and the list is written in
        chronological order, so the first match a caller finds here is the most
        recent occurrence of an id. Lets single-id lookups break early instead of
        scanning the whole capped window (which is what the forward iterator
        forces when it must pick the max-date match).
        """
        cluster = is_cluster(redis_client)
        if total is None:
            try:
                total = int(redis_client.llen(requests_key(cluster)) or 0)
            except Exception:
                # Redis flaky: yield nothing so single-id callers fall through to the
                # instance-API fallback (unlike the forward iterator's chunk-based
                # termination — reverse callers early-break, so there is nothing to salvage).
                return
        low = max(0, start_index)
        hi = total - 1
        while hi >= low:
            lo = max(low, hi - chunk_size + 1)
            try:
                chunk = redis_client.lrange(requests_key(cluster), lo, hi)
            except Exception:
                return
            if not chunk:
                return
            for report_raw in reversed(chunk):
                report = self._decode_redis_report(report_raw)
                if report is not None:
                    yield report
            hi = lo - 1

    def _iter_instance_api_requests(self):
        """Fetch requests from BunkerWeb instance API (fallback when Redis is unavailable).

        Reads from the NGINX shared dict via the /metrics/requests endpoint.
        """
        seen_ids: set = set()
        for instance in self.get_instances(status="up"):
            try:
                resp, instance_metrics = instance.metrics("requests")
            except Exception:
                continue
            if not resp:
                continue

            instance_data = instance_metrics.get(instance.hostname, {})
            if instance_data.get("status") != "success":
                continue

            data = instance_data.get("data", instance_data.get("msg", {}))
            if not isinstance(data, dict):
                continue

            requests_list = data.get("requests", [])
            if not isinstance(requests_list, list):
                continue

            for request in requests_list:
                if not isinstance(request, dict):
                    continue
                req_id = request.get("id")
                if req_id is None:
                    continue
                if req_id in seen_ids:
                    continue
                seen_ids.add(req_id)
                yield request

    def get_home_aggregates(self, hours: int = 24 * 7, top_ips_limit: int = 10, *, redis_client: Any = _REDIS_UNSET) -> dict[str, Any]:
        """
        Compute home page aggregates (country counts, IP counts, time buckets)
        using streaming/chunked processing to minimize memory usage.

        This method processes requests in chunks and computes aggregates incrementally,
        only keeping the aggregated counts in memory instead of all request data.

        Args:
            hours: Number of hours to look back for requests (default: 24)
            top_ips_limit: Max number of top blocked IPs to return.
            redis_client: Optional pre-fetched Redis client. When provided, this
                method does no request-context-bound work (no get_redis_client,
                no flash), so it is safe to call from a worker thread.

        Returns:
            Dictionary containing:
            - request_countries: Dict of country -> {blocked: count}
            - top_blocked_ips: Dict of IP -> {blocked: count}
            - blocked_unique_ips: Number of unique blocked IP addresses
            - time_buckets: Dict of ISO timestamp -> blocked count
            - request_statuses: Dict of status code -> count
        """
        cache_key = (hours, top_ips_limit)

        def _fresh():
            cached = _HOME_AGG_CACHE.get(cache_key)
            if cached is not None and (monotonic() - cached[0]) < _HOME_AGG_CACHE_TTL:
                return cached[1]
            return None

        # Fast path: warm cache hit, no lock. Return a copy so the shared cached
        # object is never mutated by a caller.
        hit = _fresh()
        if hit is not None:
            return _copy_home_aggregates(hit)

        if redis_client is _REDIS_UNSET:
            from app.routes.utils import get_redis_client

            redis_client = get_redis_client()

        # Redis-down fallback is uncached, so the single-flight lock only serializes every
        # /home request per worker during an outage with no benefit. Skip it.
        if not redis_client:
            return self._compute_home_aggregates(hours, top_ips_limit, redis_client)

        # Single-flight: only one thread computes a given key at a time; others
        # wait and reuse its result instead of all running the full Redis scan.
        with _HOME_AGG_LOCK:
            hit = _fresh()
            if hit is not None:
                return _copy_home_aggregates(hit)

            # Cross-worker shared cache: another gunicorn worker may have computed
            # this within the TTL. Read it from Redis before paying the full O(N)
            # scan, so N workers don't each rescan the whole requests list.
            shared = self._get_shared_home_aggregates(redis_client, cache_key)
            if shared is not None:
                _HOME_AGG_CACHE[cache_key] = (monotonic(), shared)
                return _copy_home_aggregates(shared)

            result = self._compute_home_aggregates(hours, top_ips_limit, redis_client)
            _HOME_AGG_CACHE[cache_key] = (monotonic(), result)
            # ponytail: no distributed lock — on a cold miss up to N workers may
            # each compute once before the first write lands (same as the old
            # per-worker behaviour); afterwards all workers read the shared key.
            self._set_shared_home_aggregates(redis_client, cache_key, result)
            # Hand the caller a copy; the cached object stays private.
            return _copy_home_aggregates(result)

    @staticmethod
    def _home_agg_redis_key(cache_key: tuple) -> str:
        hours, top_ips_limit = cache_key
        return f"metrics:home_agg:{hours}:{top_ips_limit}"

    def _get_shared_home_aggregates(self, redis_client, cache_key: tuple) -> Optional[dict]:
        """Read a home-aggregates snapshot another worker stored in Redis.

        Returns None on miss/error. ``request_statuses`` keys are ints in-process
        but JSON stringifies them, so they are converted back.
        """
        if not redis_client:
            return None
        try:
            raw = redis_client.get(self._home_agg_redis_key(cache_key))
        except Exception:
            return None
        if not raw:
            return None
        try:
            data = loads(raw)
            statuses = data.get("request_statuses") or {}
            data["request_statuses"] = {int(k): v for k, v in statuses.items()}
            return data
        except Exception:
            return None

    def _set_shared_home_aggregates(self, redis_client, cache_key: tuple, result: dict) -> None:
        """Publish a home-aggregates snapshot to Redis with the same TTL as the
        per-worker cache (volatile so it stays evictable under volatile-lru)."""
        if not redis_client:
            return
        with suppress(Exception):
            redis_client.set(self._home_agg_redis_key(cache_key), json_dumps(result), px=int(_HOME_AGG_CACHE_TTL * 1000))

    def _compute_home_aggregates(self, hours: int, top_ips_limit: int, redis_client: Any) -> dict[str, Any]:
        """Compute home aggregates from Redis (or the instance-API fallback).

        The returned dict may be stored directly in the cache; the public
        wrapper hands callers a copy (see ``_copy_home_aggregates``), so this
        object is never mutated externally.
        """
        # Initialize aggregates
        request_countries: dict[str, dict[str, int]] = {}
        blocked_ip_counts: dict[str, int] = {}
        request_statuses: dict[int, int] = {}
        blocked_unique_ips = 0

        current_date = datetime.now().astimezone()
        cutoff_timestamp = (current_date - timedelta(hours=hours)).timestamp()

        # Initialize time buckets for the last N hours
        time_buckets: dict[datetime, int] = {(current_date - timedelta(hours=i)).replace(minute=0, second=0, microsecond=0): 0 for i in range(hours)}

        # A cap of 0 keeps reports out of Redis entirely; the instances still buffer them.
        max_redis_requests = self._get_max_blocked_requests_redis() if redis_client else 0
        if not redis_client or max_redis_requests == 0:
            # Fallback: fetch requests from instance API when Redis holds none
            requests_iter = self._iter_instance_api_requests()
        else:
            # Process requests in chunks using the iterator
            # This avoids loading all requests into memory at once
            scan_start_idx, scan_total = self._get_redis_scan_window(redis_client, max_redis_requests)
            requests_iter = self._iter_redis_requests(redis_client, chunk_size=2000, start_index=scan_start_idx, total=scan_total)

        seen_ids: set = set()
        for request in requests_iter:
            report_id = request.get("id")
            if report_id is not None:
                if report_id in seen_ids:
                    continue
                seen_ids.add(report_id)
            request_date = request.get("date", 0)
            if not isinstance(request_date, (int, float)):
                try:
                    request_date = float(request_date)
                except (ValueError, TypeError):
                    continue

            # Apply the same selected window to every dashboard aggregate.
            if not isfinite(request_date) or request_date < cutoff_timestamp or request_date > current_date.timestamp():
                continue

            country = request.get("country", "unknown")
            status = request.get("status", 0)
            if not isinstance(status, int):
                with suppress(ValueError, TypeError):
                    status = int(status)
            if not isinstance(status, int):
                status = 0

            # Track status distribution in the selected window.
            request_statuses[status] = request_statuses.get(status, 0) + 1

            # Every stored report was blocked, whatever status it got (DENY_HTTP_STATUS, a 400 from
            # bad behavior on the default server...), except detect-mode ones that were only logged.
            if request.get("security_mode") != "detect":
                if country not in request_countries:
                    request_countries[country] = {"blocked": 0}
                request_countries[country]["blocked"] += 1

                ip = request.get("ip")
                if ip is None or ip == "":
                    ip = "unknown"
                ip_str = str(ip)
                blocked_ip_counts[ip_str] = blocked_ip_counts.get(ip_str, 0) + 1

                # Add to time bucket
                with suppress(ValueError, OSError):
                    timestamp = datetime.fromtimestamp(request_date).astimezone()
                    bucket = timestamp.replace(minute=0, second=0, microsecond=0)
                    if bucket in time_buckets:
                        time_buckets[bucket] += 1

        sorted_ips = sorted(blocked_ip_counts.items(), key=lambda item: (-item[1], item[0]))
        if top_ips_limit > 0:
            sorted_ips = sorted_ips[:top_ips_limit]
        top_blocked_ips = {ip: {"blocked": count} for ip, count in sorted_ips}
        blocked_unique_ips = len(blocked_ip_counts)
        blocked_total = sum(time_buckets.values())

        # Defensive fallback: if timeline has blocked data but statuses are empty,
        # keep status cards/charts usable.
        if blocked_total > 0 and not request_statuses:
            request_statuses[403] = blocked_total

        return {
            "request_countries": request_countries,
            "top_blocked_ips": top_blocked_ips,
            "blocked_unique_ips": blocked_unique_ips,
            "time_buckets": {key.isoformat(): value for key, value in time_buckets.items()},
            "request_statuses": request_statuses,
        }

    def _calculate_pane_counts(self, all_reports: List[dict], filtered_reports: List[dict]) -> dict:
        """Calculate search panes counts"""
        pane_counts = {}
        filtered_ids = {r.get("id") for r in filtered_reports}

        pane_fields = ["ip", "country", "method", "url", "status", "reason", "server_name", "security_mode"]

        for field in pane_fields:
            pane_counts[field] = {}

        seen_ids: set = set()
        for report in all_reports:
            report_id = report.get("id")
            if report_id is not None:
                if report_id in seen_ids:
                    continue
                seen_ids.add(report_id)
            for field in pane_fields:
                value = str(report.get(field, "N/A"))
                if value not in pane_counts[field]:
                    pane_counts[field][value] = {"total": 0, "count": 0}
                pane_counts[field][value]["total"] += 1
                if report.get("id") in filtered_ids:
                    pane_counts[field][value]["count"] += 1

        return pane_counts

    def get_metrics(self, plugin_id: str, hostname: Optional[str] = None, *, instances: Optional[List[Instance]] = None, redis_client: Any = _REDIS_UNSET):
        """Get metrics from all instances or a specific instance, with Redis integration.

        ``redis_client`` may be passed pre-fetched so this method does no
        request-context-bound work (no get_redis_client, no flash) and is safe
        to call from a worker thread.
        """
        if redis_client is _REDIS_UNSET:
            from app.routes.utils import get_redis_client

            redis_client = get_redis_client()

        def _safe_numeric_add(current, addend):
            """Add two values expected to be numeric, tolerating a non-numeric
            ``current`` (e.g. a stale/partial/OOM-evicted Redis value decoded as
            a string). Prevents ``TypeError: can only concatenate str (not
            "int") to str`` from taking down the whole metrics page. ``addend``
            is assumed numeric (callers guard it). A string-encoded number
            (``"5"``, ``"10.5"``) is coerced and summed; truly garbage
            ``current`` (``""``, ``"nil"``, ``None``, list/dict) falls back to
            ``addend`` alone."""
            if isinstance(current, (int, float)) and not isinstance(current, bool):
                return current + addend
            try:
                coerced = float(current)
            except (TypeError, ValueError):
                return addend
            # Keep integer typing for plain counters; only widen to float when a
            # fractional part is actually present.
            if isinstance(addend, int) and coerced.is_integer():
                coerced = int(coerced)
            return coerced + addend

        def aggregate_metrics(base_metrics: dict, new_metrics: dict) -> dict[str, Any]:
            """Aggregate metrics from different sources"""
            for key, value in new_metrics.items():
                if key not in base_metrics:
                    base_metrics[key] = value
                    continue

                # Some values are the same for all instances, don't aggregate them
                if key == "redis_nb_keys":
                    continue

                # Aggregate based on value type
                if isinstance(value, (int, float)):
                    base_metrics[key] = _safe_numeric_add(base_metrics[key], value)
                elif isinstance(value, str):
                    base_metrics[key] = value
                elif isinstance(value, list):
                    if isinstance(base_metrics[key], list):
                        base_metrics[key].extend(value)
                    else:
                        base_metrics[key] = value
                elif isinstance(value, dict):
                    if not isinstance(base_metrics[key], dict):
                        base_metrics[key] = {}
                    for k, v in value.items():
                        if k not in base_metrics[key]:
                            base_metrics[key][k] = v
                        elif isinstance(v, (int, float)):
                            base_metrics[key][k] = _safe_numeric_add(base_metrics[key][k], v)
                        elif isinstance(v, list):
                            if isinstance(base_metrics[key][k], list):
                                base_metrics[key][k].extend(v)
                            else:
                                base_metrics[key][k] = v
                        else:
                            base_metrics[key][k] = v
            return base_metrics

        def get_redis_metrics() -> dict[str, Any]:
            """Get aggregated metrics from Redis"""
            if not redis_client:
                return {}

            try:
                if plugin_id == "requests":
                    # WARNING: Loading all requests into memory can consume significant memory
                    # for large Redis datasets. Consider using get_home_aggregates() for the
                    # home page or get_reports_query() for paginated report access instead.
                    max_redis_requests = self._get_max_blocked_requests_redis()
                    if max_redis_requests == 0:
                        # Reports live on the instances only; an empty dict falls through to them.
                        return {}

                    requests_list = []
                    seen_ids: set = set()
                    scan_start_idx, scan_total = self._get_redis_scan_window(redis_client, max_redis_requests)
                    for request in self._iter_redis_requests(redis_client, chunk_size=2000, start_index=scan_start_idx, total=scan_total):
                        req_id = request.get("id")
                        if req_id is not None:
                            if req_id in seen_ids:
                                continue
                            seen_ids.add(req_id)
                        requests_list.append(request)
                    return {"requests": requests_list}

                # Check if METRICS_SAVE_TO_REDIS is enabled for errors
                config = self.__db.get_config(global_only=True, methods=False)
                if config.get("METRICS_SAVE_TO_REDIS", "yes").lower() != "yes":
                    return {}

                if plugin_id == "errors":
                    # For errors, get all counter_* keys and aggregate them.
                    # SCAN_ITER (non-blocking, cursor-based) replaces the
                    # O(N) blocking KEYS, and a single MGET replaces per-key GET.
                    # dict.fromkeys dedupes the keys SCAN may return twice under
                    # rehash (aggregation is additive, so dupes would double-count).
                    pattern = "metrics:errors_counter_*"
                    keys = list(dict.fromkeys(redis_client.scan_iter(match=pattern, count=1000)))
                    error_counters = {}
                    if not keys:
                        return error_counters
                    values = redis_client.mget_nonatomic(keys) if is_cluster(redis_client) else redis_client.mget(keys)
                    for key, value in zip(keys, values):
                        try:
                            if value is None:
                                continue
                            key_str = key.decode("utf-8") if isinstance(key, bytes) else key
                            # Extract the error code from the key
                            error_code = key_str.split("counter_")[1].split(":")[0]
                            count = int(value.decode("utf-8") if isinstance(value, bytes) else value)
                            counter_key = f"counter_{error_code}"
                            if counter_key in error_counters:
                                error_counters[counter_key] += count
                            else:
                                error_counters[counter_key] = count
                        except Exception:
                            continue
                    return error_counters

                redis_metrics = {}
                # Get all metric keys for this plugin from all workers. SCAN_ITER
                # (non-blocking) replaces the O(N) blocking KEYS; dict.fromkeys
                # dedupes keys SCAN may return twice under rehash.
                pattern = f"metrics:{plugin_id}_*"
                keys = list(dict.fromkeys(redis_client.scan_iter(match=pattern, count=1000)))
                if not keys:
                    return redis_metrics

                # Phase 1: pipeline TYPE for every key (1 round-trip) instead of
                # one TYPE call per key.
                type_pipe = redis_client.pipeline(transaction=False)
                for key in keys:
                    type_pipe.type(key)
                key_types = type_pipe.execute()

                string_keys = []
                list_keys = []
                for key, key_type in zip(keys, key_types):
                    if isinstance(key_type, bytes):
                        key_type = key_type.decode("utf-8")
                    if key_type == "string":
                        string_keys.append(key)
                    elif key_type == "list":
                        list_keys.append(key)
                    elif key_type == "none":
                        continue
                    else:
                        key_str = key.decode("utf-8") if isinstance(key, bytes) else key
                        self.__db.logger.warning(f"Unsupported Redis data type {key_type} for key {key_str}")

                # Phase 2: pipeline the value reads (GET for strings, LRANGE for
                # lists). On a WRONGTYPE race (key retyped between phases) the
                # whole batch aborts, so we fall back to per-key reads to keep
                # the original resilience.
                def _pipeline_values(value_keys, issue):
                    if not value_keys:
                        return {}
                    pipe = redis_client.pipeline(transaction=False)
                    for k in value_keys:
                        issue(pipe, k)
                    try:
                        results = pipe.execute()
                    except Exception:
                        results = []
                        for k in value_keys:
                            single = redis_client.pipeline(transaction=False)
                            issue(single, k)
                            try:
                                results.append(single.execute()[0])
                            except Exception:
                                results.append(None)
                    return dict(zip(value_keys, results))

                string_values = _pipeline_values(string_keys, lambda pipe, k: pipe.get(k))
                list_values_map = _pipeline_values(list_keys, lambda pipe, k: pipe.lrange(k, 0, -1))

                for key in keys:
                    try:
                        key_str = key.decode("utf-8") if isinstance(key, bytes) else key
                        # Extract metric name from key (remove prefix and worker suffix)
                        metric_name = key_str.replace(f"metrics:{plugin_id}_", "").split(":")[0]

                        decoded_value = None

                        if key in string_values:
                            # Handle string values (counters and simple metrics)
                            value = string_values[key]
                            if value is None:
                                continue

                            # Decode value based on its content
                            try:
                                decoded_value = loads(value.decode("utf-8"))
                            except (ValueError, UnicodeDecodeError):
                                # Try as number
                                try:
                                    decoded_value = float(value.decode("utf-8"))
                                    if decoded_value.is_integer():
                                        decoded_value = int(decoded_value)
                                except ValueError:
                                    # Fall back to string
                                    decoded_value = value.decode("utf-8")

                        elif key in list_values_map:
                            # Handle list values (table metrics)
                            list_values = list_values_map[key]
                            if list_values is None:
                                continue
                            decoded_value = []
                            for item in list_values:
                                try:
                                    decoded_item = loads(item.decode("utf-8"))
                                    decoded_value.append(decoded_item)
                                except (ValueError, UnicodeDecodeError):
                                    # Fall back to string
                                    decoded_value.append(item.decode("utf-8"))

                        else:
                            # Key doesn't exist or unsupported type (already logged)
                            continue

                        if decoded_value is None:
                            continue

                        # Aggregate values for the same metric name across workers
                        if metric_name in redis_metrics:
                            current = redis_metrics[metric_name]
                            if isinstance(current, (int, float)) and isinstance(decoded_value, (int, float)):
                                redis_metrics[metric_name] += decoded_value
                            elif isinstance(current, list) and isinstance(decoded_value, list):
                                current.extend(decoded_value)
                            elif isinstance(decoded_value, (int, float)) and not isinstance(current, (int, float)):
                                # A garbage per-worker key (SCAN order is arbitrary, so it can
                                # land first) must not shadow the workers that hold real counts.
                                redis_metrics[metric_name] = decoded_value
                        else:
                            redis_metrics[metric_name] = decoded_value

                    except Exception as e:
                        self.__db.logger.warning(f"Failed to process Redis metric key {key}: {e}")
                        continue

                return redis_metrics
            except Exception as e:
                self.__db.logger.warning(f"Failed to get metrics from Redis: {e}")
                return {}

        def get_instance_metrics(instance: Instance) -> dict[str, Any]:
            """Get metrics from a single instance"""
            try:
                if plugin_id == "redis":
                    resp, instance_metrics = instance.metrics_redis()
                else:
                    resp, instance_metrics = instance.metrics(plugin_id)
            except Exception as e:
                self.__db.logger.warning(f"Can't get metrics from {instance.hostname}: {e}")
                return {}

            if not resp:
                self.__db.logger.warning(f"Can't get metrics from {instance.hostname}")
                return {}

            instance_data = instance_metrics.get(instance.hostname, {})
            status = instance_data.get("status")

            if status != "success":
                self.__db.logger.warning(f"Can't get metrics from {instance.hostname}: {instance_data.get('msg')} - {status}")
                return {}

            # Handle both nested data structure and direct data response
            if "data" in instance_data and isinstance(instance_data["data"], dict):
                return instance_data["data"]
            elif isinstance(instance_data.get("msg"), dict):
                return instance_data["msg"]
            # For direct response format (like redis metrics)
            return {k: v for k, v in instance_data.items() if k not in ("status", "msg")}

        # Initialize metrics
        metrics = {}

        # If redis_client is available and we're not targeting a specific hostname,
        # prioritize Redis metrics as they're aggregated across all workers
        if redis_client and not hostname:
            redis_metrics = get_redis_metrics()
            if redis_metrics:
                # For requests (always in Redis) and errors (when METRICS_SAVE_TO_REDIS is enabled),
                # if we have Redis data, don't fetch from instances to avoid duplicates
                if (plugin_id == "requests" or (plugin_id == "errors" and redis_metrics)) and redis_metrics:
                    return redis_metrics
                metrics = aggregate_metrics(metrics, redis_metrics)

        # Get instance metrics (either as fallback or for specific hostname)
        if hostname:
            instance = Instance.from_hostname(hostname, self.__db)
            if instance:
                instance_metrics = get_instance_metrics(instance)
                metrics = aggregate_metrics(metrics, instance_metrics)
        else:
            # Only fetch from instances if we don't have Redis data for requests
            # or if errors metrics are not saved to Redis
            should_fetch_from_instances = True
            if redis_client and plugin_id == "requests" and metrics:
                should_fetch_from_instances = False
            elif redis_client and plugin_id == "errors" and metrics:
                should_fetch_from_instances = False

            if should_fetch_from_instances:
                for instance in instances or self.get_instances(status="up"):
                    instance_metrics = get_instance_metrics(instance)
                    metrics = aggregate_metrics(metrics, instance_metrics)

        return metrics

    def get_ping(self, plugin_id: str, *, instances: Optional[List[Instance]] = None):
        """Get ping from all instances and return the first success.

        Carries the instance ``msg`` (the human-readable reason behind the
        status) so callers can surface *why* a ping failed instead of a bare
        "error"/"success".
        """
        ping = {"status": "error", "msg": ""}
        for instance in instances or self.get_instances(status="up"):
            try:
                _, ping_data = instance.ping(plugin_id)
            except Exception:
                # Narrow (not bare) so code errors surface in logs instead of
                # masquerading as an unreachable instance.
                LOGGER.debug(f"Error pinging {instance.hostname} for {plugin_id}:\n{format_exc()}")
                continue

            # The per-instance payload (with its "msg") is returned even when the
            # ping fails (HTTP != 200), so read it directly instead of gating on
            # the success flag -- otherwise the failure reason is lost.
            if not isinstance(ping_data, dict):
                continue
            instance_ping = ping_data.get(instance.hostname)
            if not isinstance(instance_ping, dict):
                continue

            ping["status"] = instance_ping.get("status", "error")
            ping["msg"] = instance_ping.get("msg", "")

            if ping["status"] == "success":
                return ping
        return ping

    def get_data(self, plugin_endpoint: str, *, instances: Optional[List[Instance]] = None):
        """Get data from all instances and return the first success"""
        data = []
        for instance in instances or self.get_instances(status="up"):
            try:
                resp, instance_data = instance.data(plugin_endpoint)
            except:
                data.append({instance.hostname: {"status": "error"}})
                continue

            if not resp:
                data.append({instance.hostname: {"status": "error"}})
                continue

            if instance_data[instance.hostname].get("status", "error") == "error":
                data.append({instance.hostname: {"status": "error"}})
                continue

            data.append({instance.hostname: instance_data[instance.hostname].get("msg", {})})
        return data
