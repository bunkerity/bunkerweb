from contextlib import suppress
from ipaddress import ip_address
from traceback import format_exc
from typing import Optional
from datetime import datetime, timezone, timedelta

from fastapi import HTTPException, Request
from biscuit_auth import AuthorizerBuilder, Biscuit, BiscuitValidationError, Check, Policy, PublicKey, AuthorizationError, Fact, Rule

from common_utils import get_version  # type: ignore

from ..config import api_config
from ..utils import BISCUIT_PUBLIC_KEY_FILE
from .common import get_auth_header, parse_bearer_token

OPERATION_BY_METHOD = {
    "GET": "read",
    "OPTIONS": "read",
    "POST": "write",
    "PUT": "write",
    "PATCH": "write",
    "DELETE": "write",
}

# biscuit-rust authorizes under a wall-clock budget defaulting to 1 ms, and reports blowing it as
# the same AuthorizationError a policy denial raises. An honest token authorizes in ~0.01 ms, but a
# CPU-starved host still overran 1 ms often enough to turn valid tokens into 401s. Raise the clock
# only: max_facts and max_iterations are the dimensions a token's own content drives, so they keep
# their defaults and keep denying fast.
AUTHORIZE_MAX_TIME = timedelta(milliseconds=100)

# Whole-message marker for a run-limit abort, used only to log the cause. With the clock at 100 ms
# a residual abort means the token's own Datalog exploded the fact/iteration limits, which any
# holder of any valid token can arrange offline by appending a block (biscuit attenuation needs no
# private key). It is a hostile credential, not a busy host, so the status is the phase's normal
# denial and this marker is not a security boundary. Match the whole message anyway: a denial
# quotes back check text that token content can influence, so a substring test would misreport a
# plain denial as a run-limit abort.
RUN_LIMIT_ERROR = "Reached Datalog execution limits"


def _raise_time_budget(az: AuthorizerBuilder) -> None:
    # limits() hands back a copy, so set_limits() is what actually applies the change.
    limits = az.limits()
    limits.max_time = AUTHORIZE_MAX_TIME
    az.set_limits(limits)


# Default fine-grained permission verb mapping by method
PERM_VERB_BY_METHOD = {
    "GET": "read",
    "OPTIONS": "read",
    "POST": "create",
    "PUT": "update",
    "PATCH": "update",
    "DELETE": "delete",
}


def _resolve_bans(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve bans endpoints to fine-grained permissions.

    Supported endpoints:
    - GET    /bans            -> ban_read
    - GET    /bans/instances  -> ban_read (via the verb fallback below)
    - POST   /bans            -> ban_created
    - POST   /bans/ban        -> ban_created
    - DELETE /bans            -> ban_delete
    - POST   /bans/unban      -> ban_delete
    For any other path under /bans, fallback to verb-based mapping.
    """
    rtype = "bans"
    p = path_normalized
    if p == "/bans":
        if method_u == "GET":
            return rtype, "ban_read"
        if method_u == "POST":
            return rtype, "ban_created"
        if method_u == "DELETE":
            return rtype, "ban_delete"
    elif p == "/bans/ban" and method_u == "POST":
        return rtype, "ban_created"
    elif p == "/bans/unban" and method_u == "POST":
        return rtype, "ban_delete"

    verb = PERM_VERB_BY_METHOD.get(method_u)
    if verb == "read":
        return rtype, "ban_read"
    if verb == "update":
        return rtype, "ban_update"
    if verb == "delete":
        return rtype, "ban_delete"
    if verb == "create":
        return rtype, "ban_created"
    return rtype, None


def _resolve_instances(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve instances endpoints to fine-grained permissions.

    Supported endpoints:
    - GET    /instances/health | /instances/ping -> instances_read
    - GET    /instances/{hostname}/ping|health   -> instances_read
    - POST   /instances/reload | legacy /reload  -> instances_execute
    - POST   /instances/stop   | legacy /stop    -> instances_execute
    - POST   /instances/{hostname}/enroll        -> instances_enroll
    - POST   /instances/{hostname}/rotate|revoke -> instances_rotate
    Fallback: instances_<verb> based on method.

    Note: POST /instances/enroll (the instance-side redemption) carries no guard at all -- it is
    the only endpoint reachable before a credential exists -- so it never reaches this resolver.
    """
    rtype = "instances"
    p = path_normalized
    parts = [seg for seg in p.split("/") if seg]
    # Read actions
    if method_u in {"GET", "OPTIONS"}:
        if p in {"/instances/health", "/instances/ping"}:
            return rtype, "instances_read"
        # Support per-instance ping/health: /instances/{hostname}/ping|health
        if len(parts) == 3 and parts[0] == "instances" and parts[2] in {"ping", "health"}:
            return rtype, "instances_read"
    # Execute actions
    if method_u == "POST":
        if p in {"/instances/reload", "/reload", "/instances/stop", "/stop"}:
            return rtype, "instances_execute"
        # Support per-instance reload/stop: /instances/{hostname}/reload|stop
        if len(parts) == 3 and parts[0] == "instances" and parts[2] in {"reload", "stop"}:
            return rtype, "instances_execute"
        # Credential lifecycle: /instances/{hostname}/enroll|rotate|revoke
        if len(parts) == 3 and parts[0] == "instances":
            if parts[2] == "enroll":
                return rtype, "instances_enroll"
            if parts[2] in {"rotate", "revoke"}:
                return rtype, "instances_rotate"
    verb = PERM_VERB_BY_METHOD.get(method_u)
    if verb:
        return rtype, f"instances_{verb}"
    return rtype, None


def _resolve_global_settings(method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve global_settings endpoints to fine-grained permissions.

    Supported endpoints:
    - GET              /global_settings       -> global_config_read
    - POST|PUT|PATCH   /global_settings       -> global_config_update
    Also accepts the hyphenated path prefix (global-settings) and /global_config as an alias; all
    of them resolve to resource type global_config.

    The vocabulary is global_config_*, not global_settings_*: API_RESOURCE_ENUM and
    API_PERMISSION_ENUM only ever accepted global_config / global_config_read / global_config_update,
    so a grant row holding any other spelling cannot exist and every non-admin user was refused
    (admins pass on the admin(true) policy, which is why this went unnoticed).
    """
    rtype = "global_config"
    verb = PERM_VERB_BY_METHOD.get(method_u)
    if verb == "read":
        return rtype, "global_config_read"
    if verb in {"create", "update"}:
        return rtype, "global_config_update"
    # For DELETE or other methods, no fine-grained permission mapping
    return rtype, None


def _resolve_services(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve services endpoints to fine-grained permissions.

    Permissions are named with singular prefix (service_*), resource_type is plural "services".
    Special endpoints:
    - POST   /services/{id}/convert -> service_convert
    - GET    /services/export  -> service_export
    CRUD:
    - GET    /services or /services/{id} -> service_read
    - POST   /services                   -> service_create
    - PUT|PATCH /services/{id}           -> service_update
    - DELETE /services/{id}              -> service_delete
    """
    rtype = "services"
    p = path_normalized
    parts = [seg for seg in p.split("/") if seg]

    # Special actions
    if len(parts) == 3 and parts[0] == "services" and parts[2] == "convert" and method_u == "POST":
        return rtype, "service_convert"
    if p == "/services/export" and method_u in {"GET", "OPTIONS"}:
        return rtype, "service_export"

    # Read
    if method_u in {"GET", "OPTIONS"}:
        if p == "/services" or (len(parts) == 2 and parts[0] == "services"):
            return rtype, "service_read"
    # Create
    if method_u == "POST" and p == "/services":
        return rtype, "service_create"
    # Update
    if method_u in {"PUT", "PATCH"} and len(parts) == 2 and parts[0] == "services":
        return rtype, "service_update"
    # Delete
    if method_u == "DELETE" and len(parts) == 2 and parts[0] == "services":
        return rtype, "service_delete"

    # Fallback by verb if under services
    verb = PERM_VERB_BY_METHOD.get(method_u)
    if verb == "read":
        return rtype, "service_read"
    if verb == "create":
        return rtype, "service_create"
    if verb == "update":
        return rtype, "service_update"
    if verb == "delete":
        return rtype, "service_delete"
    return rtype, None


def _resolve_configs(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve configs endpoints to fine-grained permissions (singular names).

    Maps to: config_read, config_create, config_update, config_delete
    Examples:
    - GET    /configs or /configs/{...}                 -> config_read
    - POST   /configs or /configs/upload                -> config_create
    - PUT|PATCH /configs/{service}/{type}/{name}[... ]  -> config_update
    - DELETE /configs[...]                              -> config_delete
    """
    rtype = "configs"
    p = path_normalized
    parts = [seg for seg in p.split("/") if seg]

    # Read
    if method_u in {"GET", "OPTIONS"}:
        if p == "/configs":
            return rtype, "configs_read"
        if len(parts) >= 2 and parts[0] == "configs":
            return rtype, "config_read"
    # Create
    if method_u == "POST" and p in ("/configs", "/configs/upload"):
        return rtype, "config_create"
    # Update
    if method_u in {"PUT", "PATCH"} and len(parts) >= 2 and parts[0] == "configs":
        return rtype, "config_update"
    # Delete
    if method_u == "DELETE" and parts and parts[0] == "configs":
        return rtype, "config_delete"

    # Fallback by verb
    verb = PERM_VERB_BY_METHOD.get(method_u)
    if verb == "read":
        return rtype, "config_read"
    if verb == "create":
        return rtype, "config_create"
    if verb == "update":
        return rtype, "config_update"
    if verb == "delete":
        return rtype, "config_delete"
    return rtype, None


def _resolve_plugins(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve plugins endpoints to fine-grained permissions (singular names).

    Maps to: plugin_read, plugin_create, plugin_delete
    Examples:
    - GET       /plugins or /plugins/{id}  -> plugin_read
    - POST      /plugins/upload            -> plugin_create
    - PATCH     /plugins/{id}              -> plugin_create (enable/disable toggle)
    - DELETE    /plugins/{id}              -> plugin_delete
    """
    rtype = "plugins"
    p = path_normalized
    parts = [seg for seg in p.split("/") if seg]

    if method_u in {"GET", "OPTIONS"}:
        if p == "/plugins" or (len(parts) == 2 and parts[0] == "plugins"):
            return rtype, "plugin_read"
    if method_u == "POST" and p == "/plugins/upload":
        return rtype, "plugin_create"
    if method_u == "PATCH" and len(parts) == 2 and parts[0] == "plugins":
        # Toggling enable/disable is a mutation but there is no separate plugin_update
        # permission — treat it as plugin_create, matching the verb-fallback below.
        return rtype, "plugin_create"
    if method_u == "DELETE" and len(parts) == 2 and parts[0] == "plugins":
        return rtype, "plugin_delete"

    # Fallback by verb
    verb = PERM_VERB_BY_METHOD.get(method_u)
    if verb == "read":
        return rtype, "plugin_read"
    if verb == "create":
        return rtype, "plugin_create"
    if verb == "update":
        # No explicit update endpoint yet; treat as create for permission purposes
        return rtype, "plugin_create"
    if verb == "delete":
        return rtype, "plugin_delete"
    return rtype, None


def _resolve_cache(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve cache endpoints to fine-grained permissions.

    Supported endpoints (current router):
    - GET    /cache                                  -> cache_read
    - GET    /cache/{service}/{plugin}/{job}/{file}  -> cache_read
    - DELETE /cache                                  -> cache_delete
    - DELETE /cache/{service}/{plugin}/{job}/{file}  -> cache_delete

    For any other method, fall back to coarse role-based auth.
    """
    rtype = "cache"
    if method_u in {"GET", "OPTIONS"}:
        return rtype, "cache_read"
    if method_u == "DELETE":
        return rtype, "cache_delete"
    return rtype, None


def _resolve_web_cache(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve web-cache (proxy_cache) endpoints to fine-grained permissions.

    Supported endpoints (current router):
    - GET  /web-cache/status   -> web_cache_read
    - GET  /web-cache/metrics  -> web_cache_read
    - POST /web-cache/purge    -> web_cache_purge

    resource_type is "web_cache" (underscore, matching API_RESOURCE_ENUM) even
    though the URL path uses a hyphen ("/web-cache").
    """
    rtype = "web_cache"
    if method_u in {"GET", "OPTIONS"}:
        return rtype, "web_cache_read"
    if method_u == "POST":
        return rtype, "web_cache_purge"
    return rtype, None


def _resolve_jobs(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve jobs endpoints to fine-grained permissions.

    - GET    /jobs           -> job_read
    - GET    /jobs/errors    -> job_read
    - POST   /jobs/run       -> job_run
    - POST   /jobs/dispatch  -> job_run
    """
    rtype = "jobs"
    p = path_normalized
    if method_u in {"GET", "OPTIONS"}:
        if p in {"/jobs", "/jobs/errors"}:
            return rtype, "job_read"
    if method_u == "POST" and p in {"/jobs/run", "/jobs/dispatch"}:
        return rtype, "job_run"

    # Fallback by verb
    verb = PERM_VERB_BY_METHOD.get(method_u)
    if verb == "read":
        return rtype, "job_read"
    return rtype, None


def _resolve_resource_groups(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    rtype = "resource_groups"
    parts = [segment for segment in path_normalized.split("/") if segment]
    if method_u in {"GET", "OPTIONS"}:
        return rtype, "resource_group_read"
    if method_u == "POST" and len(parts) == 3 and parts[2] == "clone":
        return rtype, "resource_group_clone"
    if method_u == "POST" and len(parts) == 1:
        return rtype, "resource_group_create"
    if method_u in {"PUT", "PATCH"}:
        return rtype, "resource_group_update"
    if method_u == "DELETE":
        return rtype, "resource_group_delete"
    return rtype, None


def _resolve_certificates(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    rtype = "certificates"
    parts = [segment for segment in path_normalized.split("/") if segment]
    action = parts[-1] if len(parts) > 1 else ""
    if method_u in {"GET", "OPTIONS"}:
        return rtype, "certificate_download" if action == "download" else "certificate_read"
    # Before the actions below: the last segment of a detach is a service id, which may be "renew" or "revoke".
    if "attachments" in parts:
        return rtype, "certificate_assign"
    if action in {"renew", "renew-due"}:
        return rtype, "certificate_renew"
    if action == "revoke":
        return rtype, "certificate_revoke"
    if method_u == "POST" and (len(parts) == 1 or action == "upload"):
        return rtype, "certificate_create"
    if method_u in {"PUT", "PATCH"}:
        return rtype, "certificate_update"
    if method_u == "DELETE":
        return rtype, "certificate_delete"
    return rtype, None


def _resolve_redirects(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    rtype = "redirects"
    parts = [segment for segment in path_normalized.split("/") if segment]
    if method_u in {"GET", "OPTIONS"}:
        return rtype, "redirect_read"
    # Attaching a shared rule to a service changes what that service serves without touching
    # the rule, so it carries its own permission instead of redirect_update.
    if "attachments" in parts:
        return rtype, "redirect_assign"
    if method_u == "POST":
        return rtype, "redirect_create"
    if method_u in {"PUT", "PATCH"}:
        return rtype, "redirect_update"
    if method_u == "DELETE":
        return rtype, "redirect_delete"
    return rtype, None


def _resolve_upstreams(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    rtype = "upstreams"
    parts = [segment for segment in path_normalized.split("/") if segment]
    if method_u in {"GET", "OPTIONS"}:
        return rtype, "upstream_read"
    # Attaching a shared pool to a service changes what that service proxies without touching
    # the pool, so it carries its own permission instead of upstream_update.
    if "attachments" in parts:
        return rtype, "upstream_assign"
    if method_u == "POST":
        return rtype, "upstream_create"
    if method_u in {"PUT", "PATCH"}:
        return rtype, "upstream_update"
    if method_u == "DELETE":
        return rtype, "upstream_delete"
    return rtype, None


def _resolve_workflows(path_normalized: str, method_u: str) -> tuple[Optional[str], Optional[str]]:
    rtype = "workflows"
    parts = [segment for segment in path_normalized.split("/") if segment]
    if method_u in {"GET", "OPTIONS"}:
        return rtype, "workflow_read"
    # Attaching a shared policy to a service changes what that service enforces without
    # touching the policy, so it carries its own permission instead of workflow_update.
    if "attachments" in parts:
        return rtype, "workflow_assign"
    # Validating a draft writes nothing — it is the editor asking whether a definition
    # would be accepted, so reading is enough.
    if "validate" in parts:
        return rtype, "workflow_read"
    # Same for the tester: it evaluates a candidate against a synthetic request and stores
    # nothing. Both branches must stay ahead of the POST line below, or a read-only operator
    # is refused a question they are entitled to ask.
    if "test" in parts:
        return rtype, "workflow_read"
    if method_u == "POST":
        return rtype, "workflow_create"
    if method_u in {"PUT", "PATCH"}:
        return rtype, "workflow_update"
    if method_u == "DELETE":
        return rtype, "workflow_delete"
    return rtype, None


def _resolve_resource_and_perm(path: str, method: str) -> tuple[Optional[str], Optional[str]]:
    """Derive resource_type and required permission name from request path and method.

    Rules:
    - Category (resource_type) is the first path segment ("/x/..." -> x).
    - Bans:
        - GET /bans -> ban_read
        - POST /ban -> ban_created
        - POST /unban -> ban_delete
        - Else map by method: ban_update/ban_delete/ban_read/ban_created
    - Instances:
        - POST /reload or /stop -> instances_execute
        - Else instances_<verb>
    - Generic fallback:
        - {resource_type}_{verb}
    Returns (resource_type, permission) or (None, None) if not applicable.
    """
    # Normalize and split path (ignore trailing slash)
    if not path.startswith("/"):
        path = "/" + path
    p = path.rstrip("/") or "/"
    parts = [seg for seg in p.split("/") if seg]
    if not parts:
        return None, None

    first = parts[0].lower()
    method_u = method.upper()

    if first == "crowdsec":
        # Reuse the persisted bans resource with independent CrowdSec permissions.
        return "bans", "crowdsec_delete" if method_u == "DELETE" else "crowdsec_read"

    # Bans category
    if first == "bans" or p.startswith("/bans"):
        return _resolve_bans(p, method_u)

    # Instances special cases
    if first in {"instances", "reload", "stop"}:
        return _resolve_instances(p, method_u)
    # Global settings endpoint and canonical resource-name alias
    if first in {"global_settings", "global_config"}:
        return _resolve_global_settings(method_u)
    # Services special cases
    if first == "services":
        return _resolve_services(p, method_u)
    # Configs special cases
    if first == "configs":
        return _resolve_configs(p, method_u)
    # Plugins special cases
    if first == "plugins":
        return _resolve_plugins(p, method_u)
    # Jobs special cases
    if first == "jobs":
        return _resolve_jobs(p, method_u)
    # Cache special cases
    if first == "cache":
        return _resolve_cache(p, method_u)
    # Web cache special cases (canonicalize hyphenated URL segment to the enum value)
    if first in {"web-cache", "web_cache"}:
        return _resolve_web_cache(p, method_u)
    if first == "resource_groups":
        return _resolve_resource_groups(p, method_u)
    if first == "certificates":
        return _resolve_certificates(p, method_u)
    if first == "redirects":
        return _resolve_redirects(p, method_u)
    if first == "upstreams":
        return _resolve_upstreams(p, method_u)
    if first == "workflows":
        return _resolve_workflows(p, method_u)
    if first in {"selfsigned", "customcert", "letsencrypt"} and len(parts) >= 2 and parts[1] == "certificates":
        return _resolve_certificates("/" + "/".join(parts[1:]), method_u)

    # Generic mapping based on first segment
    rtype = first
    verb = PERM_VERB_BY_METHOD.get(method_u)
    if not verb:
        return rtype, None
    return rtype, f"{rtype}_{verb}"


def _extract_resource_id(path: str, rtype: Optional[str]) -> Optional[str]:
    """Extract a resource identifier from the path when possible.

    Convention: /<rtype>/<id>/... -> id
    For action-only routes like /reload, /stop, /ban, /unban, returns None.
    """
    if not rtype:
        return None
    if not path.startswith("/"):
        path = "/" + path
    parts = [p for p in path.split("/") if p]
    if not parts:
        return None
    if parts[0] in {"selfsigned", "customcert", "letsencrypt"} and len(parts) >= 2 and parts[1] == "certificates":
        parts = parts[1:]
    # Skip known action-like endpoints without IDs
    if parts[0] in {"reload", "stop", "ban", "unban", "bans", "global_settings", "global-settings"}:
        return None
    # Skip services action endpoints when extracting ID
    if parts[0] == "services" and len(parts) == 2 and parts[1] in {"convert", "export"}:
        return None
    # Skip upload pseudo-id segments for configs/plugins
    if parts[0] in {"configs", "plugins"} and len(parts) >= 2 and parts[1] == "upload":
        return None
    # Skip jobs pseudo-action segments
    if parts[0] == "jobs" and len(parts) >= 2 and parts[1] in {"run", "dispatch", "errors"}:
        return None
    if parts[0] == "certificates" and len(parts) >= 2 and parts[1] in {"orphans", "upload", "renew", "renew-due"}:
        return None
    # For instances category, skip action subpaths like /instances/ping, /instances/reload, /instances/stop
    if parts[0] == "instances" and len(parts) >= 2 and parts[1] in {"ping", "reload", "stop"}:
        return None
    # Second segment is considered the resource_id if present
    if len(parts) >= 2:
        return parts[1]
    return None


def _add_fine_grained_policies(az: AuthorizerBuilder) -> None:
    az.add_policy(Policy("allow if admin(true)"))
    # Global grant (resource_id == "*")
    az.add_policy(Policy('allow if api_perm($rt, "*", $perm), required_perm($perm), resource_type($rt)'))
    # Specific resource grant
    az.add_policy(Policy("allow if api_perm($rt, $rid, $perm), required_perm($perm), resource_type($rt), resource_id($rid)"))


class BiscuitGuard:
    def __init__(self) -> None:
        from ..utils import LOGGER  # local import to avoid cycles

        self._logger = LOGGER
        self._public_key: Optional[PublicKey] = None
        self._load_public_key()

    def _load_public_key(self) -> None:
        try:
            hex_key = BISCUIT_PUBLIC_KEY_FILE.read_text().strip()
            if not hex_key:
                raise ValueError("Biscuit public key file is empty")
            self._public_key = PublicKey(hex_key)
            self._logger.debug("Biscuit public key loaded successfully")
        except Exception as e:
            with suppress(Exception):
                self._logger.debug(f"Failed to load Biscuit public key: {e}")
            raise RuntimeError(f"Failed to load Biscuit public key: {e}")

    def __call__(self, request: Request) -> None:
        # Skip auth for health, ping and login (the documentation pages are FastAPI routes outside this dependency,
        # so they need no exemption: one would only ever exempt a management route sharing their prefix)
        # Strip root_path prefix if configured (handles proxy/gateway scenarios)
        path = request.scope.get("path", request.url.path)
        root_path = api_config.API_ROOT_PATH
        if root_path and path.startswith(root_path):
            path = path[len(root_path) :] or "/"  # noqa: E203
        self._logger.debug(f"Biscuit start: {request.method} {path} from {request.client.host if request.client else 'unknown'}")
        if path in ("/health", "/ping") or path == "/auth" or path.startswith("/auth/"):
            self._logger.debug(f"Biscuit skip for path: {path}")
            return

        authz = get_auth_header(request)
        token_str = parse_bearer_token(authz)
        if not token_str:
            self._logger.debug("Biscuit missing bearer token")
            raise HTTPException(status_code=401, detail="Unauthorized")
        try:
            assert self._public_key is not None
            token = Biscuit.from_base64(token_str, self._public_key)
            self._logger.debug("Biscuit token parsed and verified against public key")
        except BiscuitValidationError:
            self._logger.debug(f"Biscuit token validation error:\n{format_exc()}")
            raise HTTPException(status_code=401, detail="Unauthorized")
        except Exception:
            self._logger.debug(f"Biscuit token parsing failed with unexpected error:\n{format_exc()}")
            raise HTTPException(status_code=401, detail="Unauthorized")

        # Every token this product issues is a single authority block: both mints (routers/auth.py
        # here, models/biscuit.py in the UI) add every fact to one builder and never append. Nothing
        # in the product or its docs attenuates, so an extra block only ever comes from an attacker,
        # and it is the entire attenuation DoS: the Datalog run limits are checked only *between*
        # iterations, so one crafted join inside an appended block runs to completion however small
        # max_time is. Rejecting on the block count costs the parse we already did instead of ~17 s
        # of blocked event loop. Revisit only if attenuation ever becomes a supported feature, and
        # bound block size rather than reallowing this.
        if token.block_count() != 1:
            self._logger.warning(f"Biscuit token carries {token.block_count()} blocks, expected 1 (attenuated token), rejecting")
            raise HTTPException(status_code=401, detail="Unauthorized")

        # Phase 1: freshness and IP binding
        try:
            az = AuthorizerBuilder()
            az.add_check(Check(f'check if version("{get_version()}")'))
            # Enforce token issuance time not older than configured TTL
            try:
                ttl_s = int(api_config.biscuit_ttl_seconds)
            except Exception:
                ttl_s = 0
            if ttl_s > 0:
                cutoff = datetime.now(timezone.utc) - timedelta(seconds=ttl_s)
                # Token contains a typed datetime literal via time(<iso8601>)
                az.add_check(Check(f"check if time($t), $t >= {cutoff.isoformat()}"))
                self._logger.debug(f"Biscuit phase1: enforce TTL={ttl_s}s (cutoff={cutoff.isoformat()})")

            client_ip = request.client.host if request.client else "0.0.0.0"
            if api_config.check_private_ip or not ip_address(client_ip).is_private:
                az.add_check(Check("check if client_ip({client_ip})", {"client_ip": client_ip}))
                self._logger.debug(f"Biscuit phase1: enforce client_ip={client_ip} (check_private_ip={api_config.check_private_ip})")
            else:
                self._logger.debug(f"Biscuit phase1: skip client_ip check for private IP {client_ip}")

            az.add_policy(Policy("allow if true"))
            _raise_time_budget(az)
            self._logger.debug("Biscuit phase1: authorizing freshness/IP checks")
            az.build(token).authorize()
            self._logger.debug("Biscuit phase1: authorization success")
        except AuthorizationError as e:
            self._logger.debug(f"Biscuit phase1: authorization failed (AuthorizationError):\n{format_exc()}")
            if str(e) == RUN_LIMIT_ERROR:
                # Say so explicitly: this is a hostile token, not the ACL misconfiguration the
                # generic "auth failed" line sends operators hunting.
                self._logger.warning("Biscuit phase1: token exhausted the Datalog fact/iteration limits, rejecting")
            raise HTTPException(status_code=401, detail="Unauthorized")
        except Exception:
            self._logger.debug(f"Biscuit phase1: authorization failed (unexpected error):\n{format_exc()}")
            raise HTTPException(status_code=401, detail="Unauthorized")

        # Keep the verified token for authorize_resource(): a handler that acts on a second
        # resource (the destination of a move) than the one in the path has to ask again.
        if hasattr(request, "state"):
            request.state.biscuit_token = token

        # Phase 2: route authorization (coarse and fine-grained)
        try:
            az = AuthorizerBuilder()

            # Always add operation fact for observability
            operation = OPERATION_BY_METHOD.get(request.method.upper(), "read")
            az.add_fact(Fact("operation({operation})", {"operation": operation}))
            self._logger.debug(f"Biscuit phase2: operation={operation}")

            # Derive fine-grained context. The request path is attacker-controlled, so it
            # is bound as a parameter to prevent Datalog fact injection into the authorizer.
            rtype, req_perm = _resolve_resource_and_perm(path, request.method)
            if rtype and req_perm:
                az.add_fact(Fact("resource({resource})", {"resource": path}))
                az.add_fact(Fact("resource_type({resource_type})", {"resource_type": rtype}))
                az.add_fact(Fact("required_perm({required_perm})", {"required_perm": req_perm}))
                rid = _extract_resource_id(path, rtype)
                if rid is not None:
                    az.add_fact(Fact("resource_id({resource_id})", {"resource_id": str(rid)}))
                self._logger.debug(f"Biscuit phase2: rtype={rtype}, required_perm={req_perm}, resource_id={rid if rid is not None else '*none*'}")

                # Enforce fine-grained authorization
                _add_fine_grained_policies(az)
            else:
                # Fallback to coarse role-based authorization when no fine-grained mapping exists
                az.add_policy(Policy("allow if role($role, $perms), operation($op), $perms.contains($op)"))
                self._logger.debug("Biscuit phase2: fallback to coarse role-based authorization")

            _raise_time_budget(az)
            self._logger.debug("Biscuit phase2: authorizing route access")
            authorized = az.build(token)
            authorized.authorize()
            if path.startswith("/crowdsec") and hasattr(request, "state"):
                subjects = authorized.query(Rule("subject($name) <- user($name) trusting authority"))
                request.state.auth_subject = str(subjects[0].terms[0]) if subjects else "biscuit"
            self._logger.debug("Biscuit phase2: authorization success")
        except AuthorizationError as e:
            self._logger.debug(f"Biscuit phase2: authorization failed (AuthorizationError):\n{format_exc()}")
            if str(e) == RUN_LIMIT_ERROR:
                # Say so explicitly: this is a hostile token, not the ACL misconfiguration the
                # generic "auth failed" line sends operators hunting.
                self._logger.warning("Biscuit phase2: token exhausted the Datalog fact/iteration limits, rejecting")
            raise HTTPException(status_code=403, detail="Forbidden")
        except Exception:
            self._logger.debug(f"Biscuit phase2: authorization failed (unexpected error):\n{format_exc()}")
            raise HTTPException(status_code=403, detail="Forbidden")


def authorize_resource(request: Request, resource_type: str, permission: str, resource_id: str) -> None:
    """Authorize a resource other than the one in the path, with the route guard's own policies.

    The guard only sees the first path segment after the resource type, so a handler that reads a
    second resource out of the body (a move's destination, one CrowdSec connection among several)
    must call this once per resource. Raises 403; returns for an admin or a matching grant.
    """
    if getattr(request.state, "auth_admin", False):
        return

    token = getattr(request.state, "biscuit_token", None)
    if token is None:
        raise HTTPException(status_code=403, detail="Forbidden")

    try:
        az = AuthorizerBuilder()
        az.add_fact(Fact("resource_type({resource_type})", {"resource_type": resource_type}))
        az.add_fact(Fact("required_perm({required_perm})", {"required_perm": permission}))
        az.add_fact(Fact("resource_id({resource_id})", {"resource_id": resource_id}))
        _add_fine_grained_policies(az)
        _raise_time_budget(az)
        az.build(token).authorize()
    except AuthorizationError:
        raise HTTPException(status_code=403, detail="Forbidden")
    except Exception:
        from ..utils import LOGGER  # local import to avoid cycles

        LOGGER.debug(f"Biscuit destination check failed unexpectedly for {resource_type}/{resource_id}:\n{format_exc()}")
        raise HTTPException(status_code=403, detail="Forbidden")


guard = BiscuitGuard()
