from contextlib import asynccontextmanager, suppress
from functools import lru_cache
from io import StringIO
from os import sep
from os.path import join
from re import fullmatch, split
from sys import path as sys_path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.gzip import GZipMiddleware
from traceback import format_exc
from ipaddress import ip_address, ip_network, IPv4Network, IPv6Network

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from yaml import safe_dump as yaml_dump

from common_utils import get_version  # type: ignore

from .routers.core import router as core_router
from .utils import LOGGER
from .refuse_nul import refuse_nul
from .rate_limit import setup_rate_limiter, limiter_dep_dynamic
from .config import api_config
from .host_allowlist import invalid_host_patterns
from .request_size_limit import (
    CERTIFICATE_UPLOAD_MAX_BODY_SIZE,
    CertificateUploadSizeLimitMiddleware,
)

BUNKERWEB_VERSION = get_version()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        from .routers.certificates import import_legacy_certificates

        import_legacy_certificates()
    except Exception as exc:
        LOGGER.warning(f"Unable to initialize the certificate inventory: {exc}")
    try:
        # The reserved `default-server` pseudo-service. Seeded here rather than in a migration
        # because it is DATA, not schema: an upgraded database gains the row on its first boot with
        # the API, a fresh one on its first boot full stop, and the call is a no-op on every boot
        # after that. The API is where this belongs -- it owns the database.
        from .utils import get_db

        error = get_db().seed_default_server_service()
        if error:
            LOGGER.warning(f"Unable to seed the reserved default-server service: {error}")
    except Exception as exc:
        LOGGER.warning(f"Unable to seed the reserved default-server service: {exc}")
    watcher = None
    try:
        from .plugin_files import start_watcher
        from .utils import get_db

        watcher = start_watcher(get_db, LOGGER)
    except Exception as exc:
        LOGGER.error(f"Unable to watch the stored plugins, a plugin change needs an API restart: {exc}")
    yield
    if watcher is not None:
        watcher.set()
    from .utils import _DB_INSTANCE, _API_DB_INSTANCE

    for db in (_DB_INSTANCE, _API_DB_INSTANCE):
        if db is not None:
            with suppress(Exception):
                db.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="BunkerWeb API",
        description=description,
        summary="The API used by BunkerWeb to communicate with the database and the instances",
        version=BUNKERWEB_VERSION,
        contact={
            "name": "BunkerWeb Team",
            "url": "https://www.bunkerweb.io",
            "email": "contact@bunkerity.com",
        },
        license_info={
            "name": "GNU Affero General Public License v3.0",
            "url": "https://github.com/bunkerity/bunkerweb/blob/master/LICENSE.md",
        },
        openapi_tags=tags_metadata,
        docs_url=api_config.docs_url,
        redoc_url=api_config.redoc_url,
        openapi_url=api_config.openapi_url,
        lifespan=lifespan,
        # Every route, plugin routers included.
        dependencies=[Depends(refuse_nul)],
    )
    if api_config.API_ROOT_PATH:
        # The constructor argument is deprecated since FastAPI 0.146.
        app.root_path = api_config.API_ROOT_PATH
    app.add_middleware(
        CertificateUploadSizeLimitMiddleware,
        max_body_size=CERTIFICATE_UPLOAD_MAX_BODY_SIZE,
    )

    # Optional IP whitelist (enabled by default, can be disabled)
    whitelist_networks: list[IPv4Network | IPv6Network] = []
    raw_whitelist = ""
    if api_config.whitelist_enabled:
        raw_whitelist = api_config.API_WHITELIST_IPS.strip()
        if raw_whitelist:
            for tok in split(r"[\s,]+", raw_whitelist):
                if not tok:
                    continue
                try:
                    if "/" in tok:
                        whitelist_networks.append(ip_network(tok, strict=False))
                    else:
                        ipobj = ip_address(tok)
                        cidr = f"{ipobj.exploded}/32" if ipobj.version == 4 else f"{ipobj.exploded}/128"
                        whitelist_networks.append(ip_network(cidr, strict=False))
                except ValueError:
                    LOGGER.error(f"Invalid IP/CIDR in API whitelist: {tok}")
                except Exception:
                    LOGGER.error(f"Error parsing API whitelist entry {tok}: {format_exc()}")
                    continue

            if not whitelist_networks:
                LOGGER.error("API_WHITELIST_IPS contains no valid IP/CIDR; all requests will be denied")

    # Installed whenever a whitelist was configured, even if no entry parsed: an empty network list denies every client (fail closed).
    if raw_whitelist:

        @app.middleware("http")
        async def whitelist_middleware(request: Request, call_next):  # pragma: no cover
            cip = request.client.host if request.client else "0.0.0.0"
            ipobj = ip_address(cip)
            for net in whitelist_networks:
                if ipobj in net:
                    return await call_next(request)
            LOGGER.warning(f"Blocking API request from non-whitelisted IP {request.client.host if request.client else 'unknown'}")
            return JSONResponse(status_code=403, content={"status": "error", "message": "forbidden"})

    # Optional Host header allowlist (defense-in-depth; disabled by default).
    # Rejects requests whose Host header is not in the configured allowlist before
    # any token issuance or route handling.
    allowed_hosts = api_config.allowed_hosts
    if allowed_hosts:
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        # Always permit the internal Host used by scheduler/Lua -> API calls (default "bwapi",
        # or API_SERVER_NAME) so enabling the allowlist cannot brick the control plane.
        internal_host = api_config.internal_api_host_header
        if internal_host and internal_host not in allowed_hosts:
            allowed_hosts = [*allowed_hosts, internal_host]
        # Validate wildcards ourselves: Starlette's assert runs lazily on first request (a
        # try/except around add_middleware can't catch it) and is stripped under -O.
        bad_hosts = invalid_host_patterns(allowed_hosts)
        if bad_hosts:
            LOGGER.error(f"Invalid API_ALLOWED_HOSTS entries {bad_hosts!r} (wildcards must be like '*.example.com'); host allowlist NOT enabled")
        else:
            try:
                app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
                LOGGER.info(f"API Host header allowlist enabled: {allowed_hosts}")
            except Exception:
                LOGGER.error(f"Invalid API_ALLOWED_HOSTS {allowed_hosts!r}, host allowlist NOT enabled: {format_exc()}")

    # Correlation: the UI stamps every call it makes with the id of the page render it belongs
    # to. Echoing it back is what lets one slow page be followed across both services' logs
    # without correlating by timestamp.
    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):  # pragma: no cover
        inbound = request.headers.get("X-Request-ID", "")
        # Caller-controlled, and it goes into a response header and the logs: accepted only in
        # this shape, dropped otherwise rather than sanitised into something misleading.
        request_id = inbound if fullmatch(r"[A-Za-z0-9._-]{1,64}", inbound) else ""
        request.state.request_id = request_id
        response = await call_next(request)
        if request_id:
            response.headers["X-Request-ID"] = request_id
        return response

    # Starlette's default exclusions already skip text/event-stream, application/gzip and other
    # already-compressed types, and anything that sets its own Content-Encoding.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    # Rate limiter (optional, safe if disabled)
    setup_rate_limiter(app)

    # Inject rate limit headers on successful responses when enabled
    @app.middleware("http")
    async def rate_limit_headers_middleware(request: Request, call_next):  # pragma: no cover
        response = await call_next(request)
        limiter = getattr(app.state, "limiter", None)
        if limiter is not None:
            # Only inject when slowapi has computed the current limit
            current = getattr(request.state, "view_rate_limit", None)
            if current is not None:
                limiter._inject_asgi_headers(response.headers, current)
        return response

    # The token issued by POST /auth must not be stored by a browser, a proxy or any cache
    @app.middleware("http")
    async def no_store_for_token_issuance(request: Request, call_next):
        response = await call_next(request)
        if request.method == "POST" and request.url.path.rstrip("/").endswith("/auth"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
        return response

    # Routers with optional dynamic per-endpoint rate limiting
    app.include_router(core_router, dependencies=[limiter_dep_dynamic()])

    # Plugin-shipped API extensions (auto-discovered; auth guard + rate limit injected
    # at mount time; security-gated + checksum-verified for pro/external plugins).
    with suppress(Exception):
        from .routers.plugin_loader import discover_plugin_routers

        discover_plugin_routers(app)

    # Error normalization
    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        if exc.status_code == 500:
            # Emit full traceback at debug level to aid diagnostics
            with suppress(Exception):
                LOGGER.debug(f"HTTPException 500: {exc}\n{format_exc()}")
        detail = exc.detail if isinstance(exc.detail, str) else "error"
        # Inert today: nothing in this app raises a fastapi HTTPException carrying headers, and
        # Starlette's own header-bearing 405 is a different class that never reaches this handler.
        # Kept so that body normalization stays exactly that -- the handler it shadows forwards
        # headers, and silently dropping them the day someone adds a WWW-Authenticate would be a
        # bug found in production rather than here.
        return JSONResponse(status_code=exc.status_code, content={"status": "error", "message": detail}, headers=exc.headers)

    # Log tracebacks for unexpected errors (500)
    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        # Emit full traceback at debug level to aid diagnostics
        with suppress(Exception):
            # The correlation id turns "the UI was slow at 14:03" into one grep.
            request_id = getattr(getattr(_request, "state", None), "request_id", "")
            LOGGER.debug(f"Unhandled exception{f' (rid={request_id})' if request_id else ''}: {exc}\n{format_exc()}")
        return JSONResponse(status_code=500, content={"status": "error", "message": "internal error"})

    @app.get("/openapi.yaml", include_in_schema=False)
    @lru_cache()
    def read_openapi_yaml():
        openapi_json = app.openapi()
        yaml_s = StringIO()
        yaml_dump(openapi_json, yaml_s)
        return Response(yaml_s.getvalue(), media_type="text/yaml")

    return app


description = """# BunkerWeb API

This API is the control plane for BunkerWeb. It manages configuration, instances, plugins, bans, and scheduler artefacts and should remain on a trusted network.

## Feature overview

- Core: `/ping` and `/health` offer lightweight liveness probes.
- Auth: `POST /auth` exchanges Basic credentials or the admin override token for a Biscuit; admin users may also authenticate with HTTP Basic directly.
- Instances: register, list, update, and remove instances or broadcast `/ping`, `/reload`, and `/stop` to all or specific hosts.
- Global settings: `GET`/`PATCH /global_settings` read or update API-owned global settings without touching other sources.
- Services: create, rename, toggle draft/online modes, convert, and delete services while keeping prefixed variables consistent.
- Custom configs: manage HTTP/stream/ModSecurity/CRS snippets via JSON payloads or uploads with `GET`/`POST`/`PATCH`/`DELETE /configs`.
- Bans: aggregate current bans and orchestrate ban/unban operations across instances with flexible bulk payloads.
- Plugins: list and install/remove UI plugins from supported archive formats with checksum validation.
- Cache & jobs: inspect, download, or purge job cache files and trigger scheduler jobs via `/cache` and `/jobs` endpoints.

All responses are normalised; errors return `{ "status": "error", "message": "..." }` with appropriate status codes.

## Access and security

- Authentication flows:
  - Login endpoint: send `Authorization: Basic <base64(username:password)>`, or provide `username`/`password` as form or JSON to `/auth`; it returns a Biscuit token you use as `Authorization: Bearer <token>` for subsequent calls.
  - Admin override: if `API_TOKEN` is set, `Authorization: Bearer <API_TOKEN>` grants full access without Biscuit.
  - Direct Basic admin: protected endpoints also accept HTTP Basic when the user is an admin; no Biscuit is required in that case.
- Biscuit token contents: facts such as `user(<username>)`, `time(<utc-iso>)`, `client_ip(<ip>)`, `domain(<host>)`, `version(<bw-version>)`; a coarse role `role("api_user", ["read"[, "write"]])`; and either `admin(true)` for admins or fine-grained permission facts like `api_perm(<resource_type>, <resource_id|*>, <permission>)` based on DB permissions. Keys are stored at `/var/lib/bunkerweb/.api_biscuit_private_key` (signing) and `/var/lib/bunkerweb/.api_biscuit_public_key` (verification).
- Biscuit checks: verification uses the public key and enforces freshness/IP binding, then authorizes routes by mapping path/method to a required permission (for example, bans and instances have specialised mappings) with wildcard (`*`) or specific resource IDs; the guard falls back to coarse read/write when no fine-grained mapping applies.
- Passwords: API user passwords are stored as bcrypt hashes and validated on login.
- IP allowlist: when enabled, only requests from allowed IPs/CIDRs can reach the API.
- Rate limiting: configurable global and auth-specific limits; headers are injected when enabled.

Example header:

```
Authorization: Bearer <your_token_here>
```

## Configuration

Settings can be provided via `/etc/bunkerweb/api.yml`, `/etc/bunkerweb/api.env`, and `/run/secrets` (environment variables take precedence). Common keys include:

- `API_DOCS_URL`, `API_REDOC_URL`, `API_OPENAPI_URL`, `API_ROOT_PATH`: documentation and OpenAPI exposure.
- `API_TOKEN`: optional admin Bearer token used at `/auth`.
- `API_WHITELIST_IPS`: space/comma-separated IPs/CIDRs for the allowlist.
- `API_RATE_LIMIT_*`: knobs to enable/shape rate limiting.
- `API_BISCUIT_TTL_SECONDS`: lifetime of Biscuit tokens in seconds (0 disables expiry; default 3600).

""" + f"See the [BunkerWeb documentation](https://docs.bunkerweb.io/{BUNKERWEB_VERSION}/api/) for more details."  # noqa: E501

tags_metadata = [
    {"name": "core", "description": "Health probes and global utility endpoints"},
    {"name": "auth", "description": "Authentication and Biscuit issuance"},
    {"name": "bans", "description": "Operations related to ban management"},
    {
        "name": "instances",
        "description": "Instance management, including single-use enrollment codes and per-instance credential rotation/revocation",
    },
    {"name": "global_settings", "description": "Operations related to global settings"},
    {
        "name": "services",
        "description": "Service management, including the reserved `default-server` pseudo-service (multisite only)",
    },
    {"name": "configs", "description": "Operations related to custom NGINX configs"},
    {"name": "plugins", "description": "Operations related to plugin management"},
    {"name": "cache", "description": "Operations related to job cache files"},
    {
        "name": "web_cache",
        "description": "Reverse-proxy cache status, metrics, and purge operations",
    },
    {"name": "jobs", "description": "Operations related to scheduler jobs"},
    {
        "name": "crowdsec",
        "description": "CrowdSec investigation and decision removal, relayed through the instances' crowdsec plugin",
    },
    {
        "name": "redirects",
        "description": "Reusable HTTP redirect rules, attachable to several services at once",
    },
    {
        "name": "upstreams",
        "description": "Reusable upstream pools (HTTP, gRPC, and stream), attachable to several services at once",
    },
    {
        "name": "metrics",
        "description": "Persisted request metrics: blocked-request reports and timeseries",
    },
    {
        "name": "workflows",
        "description": "Security-workflow engine: conditional rule chains evaluated in the access phase, ahead of antibot",
    },
    {
        "name": "system",
        "description": "System-level operations (readonly status, change tracking)",
    },
    {
        "name": "users",
        "description": "UI user management (login, profile, sessions, TOTP, recovery codes)",
    },
    {"name": "templates", "description": "Service template management (CRUD)"},
    {
        "name": "resource_groups",
        "description": "Reusable typed resource-list aliases and references",
    },
    {
        "name": "metadata",
        "description": "System metadata (pro license, scheduler state)",
    },
    {
        "name": "certificates",
        "description": "Centralized certificate inventory with provider-owned lifecycle extensions",
    },
    {
        "name": "bunkernet",
        "description": "BunkerNet community threat-intelligence network: effectiveness and stats",
    },
    {
        "name": "customcert",
        "description": "Certificate source: upload an operator-provided certificate into the inventory",
    },
    {
        "name": "letsencrypt",
        "description": "Certificate source: Let's Encrypt issuance, renewal, and orphan cleanup",
    },
    {
        "name": "selfsigned",
        "description": "Certificate source: self-signed issuance and renewal",
    },
]

app = create_app()
