from contextlib import suppress
from csv import Sniffer, reader as csv_reader
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from json import dumps, loads
from typing import Iterable, List, Optional, Set, Tuple, Dict, Any, Union
from io import StringIO
from itertools import starmap
from pathlib import Path

from fastapi import Depends, Request
from fastapi.responses import Response

from regex import compile as regex_compile, Pattern, escape, fullmatch, search, split
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from yaml import safe_load

from .auth.common import parse_bearer_token, tokens_equal
from common_utils import parse_duration  # type: ignore
from redis_keys import cluster_config_error, parse_nodes  # type: ignore

from .config import api_config
from os import getenv
from .utils import LOGGER, get_db

_enabled: bool = False
_limiter: Optional[Limiter] = None
_base_limits: List[str] = []
_auth_limit: Optional[str] = None
_exempt_networks: List[Union[IPv4Network, IPv6Network]] = []

DEFAULT_RATE = (100, 60)  # 100 requests per minute
DEFAULT_AUTH_RATE = (10, 60)
_BASIC_SCOPE = "basic-credentials"


class _Rule:
    __slots__ = ("methods", "pattern", "times", "seconds", "raw")

    def __init__(self, methods: Set[str], pattern: Pattern[str], times: int, seconds: int, raw: str):
        self.methods = methods
        self.pattern = pattern
        self.times = times
        self.seconds = seconds
        self.raw = raw

    @property
    def limit_string(self) -> str:
        return _limit_string(self.times, self.seconds)


_rules: List[_Rule] = []


def _normalize_method(m: str) -> str:
    return m.strip().upper()


def _compile_pattern(path: str) -> Pattern[str]:
    p = path.strip()
    if p.startswith("re:"):
        return regex_compile(p[3:])
    if "*" in p:
        return regex_compile("^" + escape(p).replace("\\*", ".*") + "$")
    return regex_compile("^" + escape(p) + "$")


def _parse_rate(rate: str) -> Tuple[int, int]:
    """Parse a rate limit item from a string.

    Supported forms (mirrors limits' rate string notation):
      [count] [per|/] [n optional] [second|minute|hour|day|month|year]

    Examples:
      10/hour, 10 per hour, 100/day, 500/7days, 200 per 30 minutes, 100/60
      NGINX-style: 3r/s, 40r/m, 200r/h
    """
    compact = "".join(rate.strip().lower().split())
    m_nginx = fullmatch(r"(\d+)r?/([smhd])", compact)
    if m_nginx:
        times = int(m_nginx.group(1))
        unit = m_nginx.group(2)
        unit_seconds_map = {"s": 1, "m": 60, "h": 3600, "d": 86400}
        return times, unit_seconds_map[unit]

    r = rate.strip().lower().replace("per ", "/")
    if "/" not in r:
        raise ValueError("rate must be like '10/hour', '10 per hour', '10/60', '100/day', '500/7days'")
    left, right = r.split("/", 1)
    times = int(left.strip())
    right = right.strip()

    # Fast path: plain integer seconds
    with suppress(Exception):
        seconds = int(right)
        return times, seconds

    # Accept forms like "hour", "1 hour", "7days", "30 minutes", etc.
    m = fullmatch(r"(?:(\d+)\s*)?([a-z]+)", right)
    if not m:
        raise ValueError(f"invalid rate unit '{right}'")
    mult_str, unit = m.groups()
    mult = int(mult_str) if mult_str else 1

    unit_seconds_map = {
        # seconds
        "s": 1,
        "sec": 1,
        "secs": 1,
        "second": 1,
        "seconds": 1,
        # minutes
        "m": 60,
        "min": 60,
        "mins": 60,
        "minute": 60,
        "minutes": 60,
        # hours
        "h": 3600,
        "hr": 3600,
        "hrs": 3600,
        "hour": 3600,
        "hours": 3600,
        # days
        "d": 86400,
        "day": 86400,
        "days": 86400,
        # months (30 days)
        "mo": 2592000,
        "mon": 2592000,
        "month": 2592000,
        "months": 2592000,
        # years (365 days)
        "y": 31536000,
        "yr": 31536000,
        "yrs": 31536000,
        "year": 31536000,
        "years": 31536000,
    }
    if unit not in unit_seconds_map:
        raise ValueError(f"unknown time unit '{unit}' in rate '{rate}'")
    seconds = mult * unit_seconds_map[unit]
    return times, seconds


def _try_json(s: str):
    try:
        return loads(s)
    except Exception:
        return None


def _parse_methods(value: Any) -> Set[str]:
    if isinstance(value, str):
        return {_normalize_method(x) for x in value.split("|") if x}
    if isinstance(value, Iterable):
        return {_normalize_method(str(x)) for x in value if str(x).strip()}
    return set()


def _resolve_rate(raw: Optional[str], fallback_times: int, fallback_seconds: int, *, label: str, allow_disable: bool = False) -> Optional[Tuple[int, int]]:
    if raw is None:
        return fallback_times, fallback_seconds
    val = str(raw).strip()
    if not val:
        return fallback_times, fallback_seconds
    lowered = val.lower()
    if allow_disable and lowered in ("off", "disabled", "none", "no", "false", "0"):
        return None
    try:
        return _parse_rate(val)
    except Exception as exc:
        LOGGER.warning(f"Invalid {label} '{val}', falling back to {fallback_times}/{fallback_seconds}: {exc}")
        return fallback_times, fallback_seconds


def _rule_from_dict(it: Dict[str, Any]) -> Optional[_Rule]:
    path = str(it.get("path", "/")).strip() or "/"
    methods = _parse_methods(it.get("methods"))
    rate_raw = it.get("rate")
    if rate_raw is not None:
        times, seconds = _parse_rate(str(rate_raw))
    else:
        times = int(it.get("times", DEFAULT_RATE[0]))
        seconds = int(it.get("seconds", DEFAULT_RATE[1]))
    try:
        raw_repr = dumps(it)
    except Exception:
        raw_repr = str(it)
    return _Rule(methods, _compile_pattern(path), times, seconds, raw_repr)


def _rule_from_mapping_key(key: str, value: Any) -> Optional[_Rule]:
    rate = str(value)
    parts = key.split()
    if len(parts) == 1:
        methods: Set[str] = set()
        path = parts[0]
    else:
        methods = {_normalize_method(x) for x in parts[0].split("|") if x}
        path = " ".join(parts[1:])
    times, seconds = _parse_rate(rate)
    return _Rule(methods, _compile_pattern(path), times, seconds, f"{key}={value}")


def _rules_from_sequence(data: Iterable[Any]) -> List[_Rule]:
    rules: List[_Rule] = []
    for it in data:
        if not isinstance(it, dict):
            continue
        rule = _rule_from_dict(it)
        if rule:
            rules.append(rule)
    return rules


def _rules_from_string(raw: str) -> List[_Rule]:
    rules: List[_Rule] = []
    for chunk in _csv_items(raw):
        s = chunk.strip()
        if not s:
            continue
        tail = search(r"(\S+)$", s)
        if not tail:
            continue
        rate = tail.group(1)
        try:
            times, seconds = _parse_rate(rate)
        except Exception:
            continue
        head = s[: -len(rate)].strip()
        toks = head.split()
        if not toks:
            continue
        if "/" in toks[0]:
            methods: Set[str] = set()
            path = head
        else:
            methods = {_normalize_method(x) for x in toks[0].split("|") if x}
            path = " ".join(toks[1:]).strip()
        if not path:
            path = "/"
        rules.append(_Rule(methods, _compile_pattern(path), times, seconds, s))
    return rules


def _load_rules(value: Optional[Union[str, Iterable[Any], Dict[str, Any]]]) -> List[_Rule]:
    """Load rules from any supported source: inline string, path, JSON/YAML data."""
    if value is None:
        return []
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        path = Path(raw)
        if path.is_file():
            try:
                file_content = path.read_text(encoding="utf-8").strip()
            except Exception as exc:
                LOGGER.warning(f"Cannot read rate limit rules file {path}: {exc}")
                return []
            if not file_content:
                return []
            # Allow JSON/YAML or CSV-like content inside the file
            return _load_rules(file_content)
        parsed = _try_json(raw)
        if parsed is not None:
            return _load_rules(parsed)
        with suppress(Exception):
            yaml_data = safe_load(raw)
            if isinstance(yaml_data, (dict, list)):
                return _load_rules(yaml_data)
        return _rules_from_string(raw)

    if isinstance(value, dict):
        rules: List[_Rule] = []
        for k, v in value.items():
            rule = _rule_from_mapping_key(str(k), v)
            if rule:
                rules.append(rule)
        return rules

    if isinstance(value, Iterable):
        return _rules_from_sequence(value)

    return []


def _client_identifier(request: Request) -> str:
    """Return the client IP address."""
    return request.client.host if request.client else "0.0.0.0"


def _limit_string(times: int, seconds: int) -> str:
    # Prefer friendly units when we can express exactly
    if seconds in (1, 60, 3600, 86400, 2592000, 31536000):
        unit_map = {1: "second", 60: "minute", 3600: "hour", 86400: "day", 2592000: "month", 31536000: "year"}
        unit = unit_map[seconds]
        return f"{times}/{unit}"

    for base, name in ((31536000, "year"), (2592000, "month"), (86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds % base == 0:
            n = seconds // base
            plural = name + ("s" if n != 1 else "")
            return f"{times}/{n}{plural}"

    return f"{times} per {seconds} seconds"


def _csv_items(s: str) -> List[str]:
    """Parse a CSV-like string of items using csv module.

    - Detects delimiter between comma and semicolon.
    - Handles quoted items and newlines.
    - Trims whitespace and drops empty fields.
    """
    if not s:
        return []
    sample = s
    try:
        dialect = Sniffer().sniff(sample, delimiters=",;")
        delimiter = dialect.delimiter
    except Exception:
        # Fallback: prefer comma when present
        delimiter = "," if ("," in s or ";" not in s) else ";"
    items: List[str] = []
    reader = csv_reader(StringIO(s), delimiter=delimiter, skipinitialspace=True)
    for row in reader:
        for field in row:
            val = field.strip()
            if val:
                items.append(val)
    return items


def _build_key_func():
    sel = (api_config.API_RATE_LIMIT_KEY or "ip").strip().lower()
    if sel == "ip":
        return _client_identifier
    if sel in ("ip_ua", "ip-user-agent", "ip-useragent"):

        def _key(req: Request) -> str:  # type: ignore[return-type]
            ip = _client_identifier(req)
            ua = req.headers.get("user-agent", "")
            return f"{ip}|{ua}"

        return _key
    if sel.startswith("header:"):
        header_name = sel.split(":", 1)[1].strip()

        def _key(req: Request) -> str:  # type: ignore[return-type]
            val = req.headers.get(header_name) or req.headers.get(header_name.title()) or ""
            return val or _client_identifier(req)

        return _key
    return _client_identifier


def _parse_exempt_ips(env_val: Optional[str]) -> List[Union[IPv4Network, IPv6Network]]:
    nets: List[Union[IPv4Network, IPv6Network]] = []
    if not env_val:
        return nets
    for tok in split(r"[\s,]+", env_val.strip()):
        if not tok:
            continue
        try:
            if "/" in tok:
                nets.append(ip_network(tok, strict=False))
            else:
                # single IP
                ip = ip_address(tok)
                nets.append(ip_network(ip.exploded + ("/32" if ip.version == 4 else "/128"), strict=False))
        except Exception:
            continue
    return nets


def is_enabled() -> bool:
    return _enabled


def _carries_admin_token(request: Request) -> bool:
    """Is this request authenticated with the admin API_TOKEN?

    Every BunkerWeb component talks to the API with that token: the UI on each page render, the
    Scheduler on each dispatch, the Worker on each job. They share the container network, so the
    limiter saw one IP making the traffic of the whole control plane and answered 429 well inside
    normal use -- a UI login alone spends several calls per request. Rate limiting the holder of a
    token that already grants full admin protects nothing, so it is skipped. A *wrong* bearer never
    matches, and so stays limited.
    """
    return tokens_equal(parse_bearer_token(request.headers.get("authorization") or ""), api_config.API_TOKEN)


def _is_exempt(request: Request) -> bool:
    if _carries_admin_token(request):
        return True
    with suppress(Exception):
        cip = _client_identifier(request)
        ipobj = ip_address(cip)
        for net in _exempt_networks:
            if ipobj in net:
                return True
    return False


def _build_storage(cfg: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    from common_utils import parse_redis_endpoint  # type: ignore

    # Optional storage options (JSON), can be augmented by Redis settings
    storage_options: Dict[str, Any] = {}
    so_raw = api_config.API_RATE_LIMIT_STORAGE_OPTIONS
    if so_raw:
        so = _try_json(so_raw)
        if isinstance(so, dict):
            storage_options = {str(k): v for k, v in so.items()}

    def _env_or_cfg(name: str, default: str | None = None) -> str | None:
        val = getenv(name)
        if val is not None:
            return val
        return cfg.get(name, default)  # type: ignore[return-value]

    storage: Optional[str] = None
    use_redis = str(_env_or_cfg("USE_REDIS", "no") or "no").lower() == "yes"
    if use_redis:
        sentinels = str(_env_or_cfg("REDIS_SENTINEL_HOSTS", "") or "").strip()
        sentinel_master = str(_env_or_cfg("REDIS_SENTINEL_MASTER", "") or "").strip()
        username = str(_env_or_cfg("REDIS_USERNAME", "") or "").strip()
        password = str(_env_or_cfg("REDIS_PASSWORD", "") or "").strip()
        redis_ssl = str(_env_or_cfg("REDIS_SSL", "no") or "no").lower() == "yes"
        # timeouts are in ms; convert to seconds for redis client options
        try:
            timeout_ms = float(parse_duration(str(_env_or_cfg("REDIS_TIMEOUT", "1000") or "1000"), "ms"))
        except Exception:
            timeout_ms = 1000.0
        try:
            keepalive_pool = int(str(_env_or_cfg("REDIS_KEEPALIVE_POOL", "10") or "10"))
        except Exception:
            keepalive_pool = 10

        # Build options common to redis storages
        storage_options.setdefault("socket_timeout", timeout_ms / 1000.0)
        storage_options.setdefault("socket_connect_timeout", timeout_ms / 1000.0)
        storage_options.setdefault("socket_keepalive", True)
        storage_options.setdefault("max_connections", keepalive_pool)

        # REDIS_SSL_VERIFY was read from the configuration and then ignored, so `rediss://`
        # always verified: an operator who turned verification off still could not reach a
        # Redis serving its own certificate, and every request paid a failed TLS handshake.
        # `clusterstore.lua` honours the same setting on the request path.
        redis_ssl_ca = ""
        redis_ssl_unverified = redis_ssl and str(_env_or_cfg("REDIS_SSL_VERIFY", "yes") or "yes").lower() != "yes"
        if redis_ssl_unverified:
            storage_options.setdefault("ssl_cert_reqs", None)
        elif redis_ssl:
            # Verification is on. A private CA is in neither the system store nor certifi, so a
            # perfectly good certificate still fails CERTIFICATE_VERIFY_FAILED and every request
            # pays a doomed handshake -- the only escape used to be turning verification off
            # wholesale. REDIS_SSL_CA names the bundle to trust instead. It is read only on this
            # side of the branch: with ssl_cert_reqs=None nothing is verified, so a CA there
            # would just be dead configuration.
            redis_ssl_ca = str(_env_or_cfg("REDIS_SSL_CA", "") or "").strip()
            if redis_ssl_ca:
                storage_options.setdefault("ssl_ca_certs", redis_ssl_ca)

        cluster_nodes = str(_env_or_cfg("REDIS_CLUSTER_NODES", "") or "").strip()
        config_error = cluster_config_error(cluster_nodes, sentinels, _env_or_cfg("REDIS_DATABASE", "0"))
        if config_error:
            LOGGER.error(f"Invalid Redis configuration, API rate limiting uses local memory: {config_error}")
            return "memory://", {}
        if cluster_nodes:
            from redis.cluster import ClusterNode

            startup_nodes = list(starmap(ClusterNode, parse_nodes(cluster_nodes)))
            first = startup_nodes[0]
            host = f"[{first.host}]" if ":" in first.host else first.host
            storage = f"redis+cluster://{host}:{first.port}"
            storage_options["startup_nodes"] = startup_nodes
            storage_options.setdefault("ssl", redis_ssl)
            if username:
                storage_options.setdefault("username", username)
            if password:
                storage_options.setdefault("password", password)
        elif sentinels and sentinel_master:
            # redis sentinel URI must not embed master auth, otherwise limits applies
            # these credentials to Sentinel too. Keep Sentinel and Redis auth separate.
            # ensure ports on sentinels (default 26379)
            parts = []
            try:
                for item in sentinels.split():
                    host, port = parse_redis_endpoint(item, 26379)
                    parts.append(f"[{host}]:{port}" if ":" in host else f"{host}:{port}")
            except ValueError as exc:
                LOGGER.error(f"Invalid Redis configuration, API rate limiting uses local memory: {exc}")
                return "memory://", storage_options
            # urlsplit requires a bracketed IPv6 literal first in the authority.
            parts.sort(key=lambda item: not item.startswith("["))
            hostlist = ",".join(parts)
            storage = f"redis+sentinel://{hostlist}/{sentinel_master}"
            # pass SSL and auth to sentinel via options.
            storage_options.setdefault("ssl", redis_ssl)
            if username:
                storage_options.setdefault("username", username)
            if password:
                storage_options.setdefault("password", password)
            sent_user = str(_env_or_cfg("REDIS_SENTINEL_USERNAME", "") or "").strip()
            sent_pass = str(_env_or_cfg("REDIS_SENTINEL_PASSWORD", "") or "").strip()
            current_sentinel_kwargs = storage_options.get("sentinel_kwargs")
            if not isinstance(current_sentinel_kwargs, dict):
                current_sentinel_kwargs = {}

            sentinel_kwargs = dict(current_sentinel_kwargs)
            # Ensure sentinel_kwargs is truthy even without Sentinel auth.
            sentinel_kwargs.setdefault("socket_timeout", storage_options.get("socket_timeout"))
            sentinel_kwargs.setdefault("socket_connect_timeout", storage_options.get("socket_connect_timeout"))
            sentinel_kwargs.setdefault("socket_keepalive", storage_options.get("socket_keepalive"))
            sentinel_kwargs.setdefault("ssl", redis_ssl)
            if redis_ssl_unverified:
                # The connections to the sentinels come from sentinel_kwargs, not from storage_options.
                sentinel_kwargs.setdefault("ssl_cert_reqs", None)
            if redis_ssl_ca:
                sentinel_kwargs.setdefault("ssl_ca_certs", redis_ssl_ca)

            # Explicit None values prevent limits from reusing master auth
            # when Sentinel auth is intentionally unset.
            sentinel_kwargs.setdefault("username", sent_user or None)
            sentinel_kwargs.setdefault("password", sent_pass or None)

            storage_options["sentinel_kwargs"] = sentinel_kwargs
        else:
            # Direct redis connection
            host = str(_env_or_cfg("REDIS_HOST", "") or "").strip()
            port = str(_env_or_cfg("REDIS_PORT", "6379") or "6379").strip()
            db = str(_env_or_cfg("REDIS_DATABASE", "0") or "0").strip()
            scheme = "rediss" if redis_ssl else "redis"
            auth = ""
            if username or password:
                auth = f"{username}:{password}@"
            if host:
                try:
                    host = parse_redis_endpoint(host)[0]
                except ValueError as exc:
                    LOGGER.error(f"Invalid Redis configuration, API rate limiting uses local memory: {exc}")
                    return "memory://", storage_options
                if ":" in host:
                    host = f"[{host}]"
                storage = f"{scheme}://{auth}{host}:{port}/{db}"

    # Final fallback
    if not storage:
        storage = "memory://"

    return storage, storage_options


def _redact_storage(storage: str) -> str:
    """Storage URI without its user:password, for logs. Host and path never contain "@", so the last one ends the credentials."""
    scheme, sep, rest = storage.partition("://")
    return f"{scheme}{sep}{rest.rpartition('@')[2]}"


def _make_limiter(storage: str, storage_options: Dict[str, Any], *, key_func, default_limits: List[str], strategy: str, headers_enabled: bool) -> Limiter:
    """Construct the Limiter, falling back to local memory if the storage backend cannot be reached.

    Standalone and Sentinel storages connect lazily, so this except path is only ever taken
    for a Redis Cluster that is down or still forming when the API starts.
    """
    try:
        return Limiter(
            key_func=key_func,
            default_limits=default_limits,  # type: ignore[arg-type]
            storage_uri=storage,
            storage_options=storage_options,
            strategy=strategy,
            headers_enabled=headers_enabled,
            key_prefix="bwapi-rl-",
            in_memory_fallback_enabled=True,
        )
    except Exception as exc:
        # The message is left out: URI parser errors echo pieces of the credentials.
        LOGGER.error(f"Could not reach Redis storage ({_redact_storage(storage)}), API rate limiting uses local memory ({type(exc).__name__})")
        return Limiter(
            key_func=key_func,
            default_limits=default_limits,  # type: ignore[arg-type]
            storage_uri="memory://",
            strategy=strategy,
            headers_enabled=headers_enabled,
            key_prefix="bwapi-rl-",
            in_memory_fallback_enabled=True,
        )


def _path_variants(path: str) -> List[str]:
    paths = [path]
    rp = (api_config.API_ROOT_PATH or "").rstrip("/")
    if rp and path.startswith(rp + "/"):
        paths.append(path[len(rp) :])  # noqa: E203
    return paths


def _match_rule(method: str, path: str) -> Optional[str]:
    if not _rules:
        return None
    m = _normalize_method(method)
    paths = _path_variants(path)
    for rule in _rules:
        if rule.methods and m not in rule.methods and "*" not in rule.methods:
            continue
        for p in paths:
            if rule.pattern.match(p):
                return rule.limit_string
    return None


# Unauthenticated POST endpoints that hand out a credential on success. /instances/enroll is one
# by construction (it is what a booting instance calls before it has any credential), so it gets
# the same tight default as /auth instead of the 100/min base limit -- a join code must not be
# brute-forceable at API_RATE_LIMIT speed.
_AUTH_DEFAULT_PATHS = ("/auth", "/instances/enroll")


def _auth_default_limit(method: str, path: str) -> Optional[str]:
    if _normalize_method(method) != "POST":
        return None
    if _auth_limit is None:
        return None
    for candidate in _path_variants(path):
        if candidate.rstrip("/") in _AUTH_DEFAULT_PATHS:
            return _auth_limit
    return None


_limit_checks: Dict[Tuple[str, Optional[str]], Any] = {}


def _reset_limit_cache() -> None:
    _limit_checks.clear()


def _limit_check(limit_value: str, scope: Optional[str] = None):
    """Decorated no-op carrying `limit_value`, built once per distinct limit string and scope.

    slowapi keeps route limits per function name and appends on every decoration, so each limit
    string needs its own name and a single decoration. A `scope` makes every request share one
    bucket; without it the bucket is per request path.
    """
    check = _limit_checks.get((limit_value, scope))
    if check is None:

        async def _noop(request: Request, response: Response | None = None):
            return None

        _noop.__name__ = f"_limit_check_{len(_limit_checks)}"
        decorator = _limiter.shared_limit(limit_value, scope=scope) if scope else _limiter.limit(limit_value)  # type: ignore[union-attr]
        check = _limit_checks[(limit_value, scope)] = decorator(_noop)
    return check


def limiter_dep_dynamic():
    async def _dep(request: Request):  # pragma: no cover
        if not _enabled or _limiter is None:
            return None
        if _is_exempt(request):
            return None

        match = _match_rule(request.method, request.scope.get("path", "/"))
        if match is None:
            match = _auth_default_limit(request.method, request.scope.get("path", "/"))

        if match is None:
            match = ";".join(_base_limits)
        if match:
            await _limit_check(match)(request, response=Response())  # type: ignore[arg-type]

        # Admin Basic credentials are checked on every guarded route, so each request that carries them is also charged
        # against the auth limit, in one bucket per client for all routes: a password cannot be guessed at the base rate
        # through a route other than POST /auth, nor by spreading the attempts over routes. An explicit rule does not lift it.
        if _auth_limit and request.headers.get("authorization", "")[:6].lower() == "basic ":
            # slowapi runs one check per request and then sets this flag; clear it so the second check runs too.
            request.state._rate_limiting_complete = False
            await _limit_check(_auth_limit, scope=_BASIC_SCOPE)(request, response=Response())  # type: ignore[arg-type]
        return None

    return Depends(_dep)


def setup_rate_limiter(app) -> None:
    if not api_config.rate_limit_enabled:
        LOGGER.info("API rate limiting disabled by configuration")
        return

    global _limiter, _enabled, _rules, _base_limits, _exempt_networks, _auth_limit

    _rules = _load_rules(getattr(api_config, "API_RATE_LIMIT_RULES", None))

    # Base/default limits (new simple string form wins over legacy split knobs)
    _base_limits = []
    default_rate = _resolve_rate(getattr(api_config, "API_RATE_LIMIT", None), DEFAULT_RATE[0], DEFAULT_RATE[1], label="API_RATE_LIMIT")
    if default_rate:
        _base_limits.append(_limit_string(*default_rate))

    auth_rate = _resolve_rate(
        getattr(api_config, "API_RATE_LIMIT_AUTH", None),
        DEFAULT_AUTH_RATE[0],
        DEFAULT_AUTH_RATE[1],
        label="API_RATE_LIMIT_AUTH",
        allow_disable=True,
    )
    _auth_limit = _limit_string(*auth_rate) if auth_rate else None

    # Auto-derive Redis settings, preferring environment variables first, then database
    try:
        cfg = get_db(log=False).get_config(
            global_only=True,
            methods=False,
            filtered_settings=(
                "USE_REDIS",
                "REDIS_HOST",
                "REDIS_PORT",
                "REDIS_DATABASE",
                "REDIS_TIMEOUT",
                "REDIS_KEEPALIVE_POOL",
                "REDIS_SSL",
                "REDIS_SSL_VERIFY",
                "REDIS_SSL_CA",
                "REDIS_USERNAME",
                "REDIS_PASSWORD",
                "REDIS_SENTINEL_HOSTS",
                "REDIS_SENTINEL_USERNAME",
                "REDIS_SENTINEL_PASSWORD",
                "REDIS_SENTINEL_MASTER",
                "REDIS_CLUSTER_NODES",
            ),
        )
    except Exception:
        cfg = {}

    storage, storage_options = _build_storage(cfg)

    _exempt_networks = _parse_exempt_ips(api_config.API_RATE_LIMIT_EXEMPT_IPS)

    # Normalize strategy names to SlowAPI/limits canonical values
    orig_strategy = (api_config.API_RATE_LIMIT_STRATEGY or "fixed-window").strip().lower()
    strategy = orig_strategy
    if strategy in ("fixed", "fixed-window", "fixed_window"):
        strategy = "fixed-window"
    elif strategy in ("moving", "moving-window", "moving_window"):
        strategy = "moving-window"
    elif strategy in ("sliding", "sliding-window", "sliding_window", "sliding-window-counter", "sliding_window_counter"):
        strategy = "sliding-window-counter"
    else:
        # Fallback to fixed-window if unknown
        strategy = "fixed-window"
        LOGGER.warning(f"Unknown API rate limit strategy '{orig_strategy}'; falling back to '{strategy}'")

    _limiter = _make_limiter(
        storage,
        storage_options,
        key_func=_build_key_func(),
        default_limits=_base_limits,
        strategy=strategy,
        headers_enabled=api_config.rate_limit_headers_enabled,
    )
    _reset_limit_cache()
    app.state.limiter = _limiter

    # Use slowapi's default handler to include useful headers
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    _enabled = True
    sentinel_opts = storage_options.get("sentinel_kwargs", {})
    sentinel_auth_enabled = isinstance(sentinel_opts, dict) and bool(sentinel_opts.get("password"))
    master_auth_enabled = bool(storage_options.get("password"))
    LOGGER.info(
        f"Rate limiting enabled with storage={_redact_storage(storage)}; strategy={api_config.API_RATE_LIMIT_STRATEGY}; headers={api_config.rate_limit_headers_enabled}; defaults={len(_base_limits)}; rules={len(_rules)}; auth_limit={'on' if _auth_limit else 'off'}; "
        + f"redis_master_auth={'on' if master_auth_enabled else 'off'}; redis_sentinel_auth={'on' if sentinel_auth_enabled else 'off'}"
    )
