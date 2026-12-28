from contextlib import suppress
from functools import wraps
from operator import itemgetter
from time import sleep
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from antibot_settings import antibot_refusals_for  # type: ignore
from db_methods.common import EDITABLE_METHODS, SAVE_REFUSAL_PREFIX, STALE_CONFIG_ERROR  # type: ignore
from default_server import (  # type: ignore
    DEFAULT_SERVER_ID,
    DEFAULT_SERVER_RESERVED_MESSAGE,
    DEFAULT_SERVER_SERVER_TYPE_MESSAGE,
    DEFAULT_SERVER_STREAM_PORTS_SETTING,
    DEFAULT_SERVER_STREAM_SSL_PORTS_SETTING,
    default_server_stream_refusal,
    is_default_server,
    is_reserved_default_server,
)
from ports import collect_ports  # type: ignore
from service_classification import (  # type: ignore
    MODE_REDIRECT_ONLY,
    MODE_STANDARD,
    SERVICE_MODE_SETTING,
    explain,
    setting_value,
    split_services,
)
from service_prefix import service_prefix_conflict  # type: ignore

from ..auth.guard import guard
from ..http01 import http01_refusals_for
from ..utils import (  # DEV-2b4: reportable_config
    LOGGER,
    SECRET_PLACEHOLDER,
    caller_may_write,
    get_db,
    is_unchanged,
    masked_setting_keys,
    redact_secret_settings,
    reportable_config,
    secret_setting_ids,
)
from .lock_refusal import LOCK_REFUSAL_STATUS, is_lock_refusal
from .ui_caller import is_ui_caller, recorded_method
from ..schemas import ServiceCreateRequest, ServiceUpdateRequest

router = APIRouter(prefix="/services", tags=["services"])

# One sentence, said the same way on every refusal, because it is the only place an operator finds
# out WHY the id is refused (PO ruling 7).
RESERVED_SERVICE_MESSAGE = f"{DEFAULT_SERVER_RESERVED_MESSAGE} Edit its certificate, TLS, headers and error pages with " f"PATCH /services/{DEFAULT_SERVER_ID}."


# Save attempts of one mutation, the first included, before a stale snapshot is answered with a 409.
STALE_ATTEMPTS = 3


class _StaleSave(Exception):
    """The save was refused because the stored configuration changed after the handler read it: nothing was written."""


def _retry_when_stale(handler: Callable[..., JSONResponse]) -> Callable[..., JSONResponse]:
    """Run a handler again, from a fresh snapshot, while its save is refused because another change landed first.

    The handler is rebuilt from scratch each time (token, snapshot, validation, save), so a retry never reuses stale data.
    After ``STALE_ATTEMPTS`` refusals the 409 reaches the caller, who can send the request again.
    """

    @wraps(handler)
    def wrapper(*args, **kwargs) -> JSONResponse:
        for attempt in range(1, STALE_ATTEMPTS + 1):
            try:
                return handler(*args, **kwargs)
            except _StaleSave:
                if attempt == STALE_ATTEMPTS:
                    return JSONResponse(status_code=LOCK_REFUSAL_STATUS, content={"status": "error", "message": STALE_CONFIG_ERROR})
                sleep(0.05 * attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    return wrapper


def _refuse_masked_variables(handler: Callable[..., JSONResponse]) -> Callable[..., JSONResponse]:
    """Refuse, before anything is read or written, a variable that is the mask a read returned for a secret."""

    @wraps(handler)
    def wrapper(*args, **kwargs) -> JSONResponse:
        req = kwargs["req"] if "req" in kwargs else args[-1]
        masked = masked_setting_keys({key: "" if value is None else str(value) for key, value in (req.variables or {}).items()}, get_db())
        if masked:
            message = f"The value {SECRET_PLACEHOLDER} is the placeholder for a hidden secret or credential, not a value: {', '.join(masked)}"
            return JSONResponse(status_code=400, content={"status": "error", "message": message})
        return handler(*args, **kwargs)

    return wrapper


def _hide_secrets(db, conf: Dict[str, Any], service_writer: bool) -> Dict[str, Any]:
    """Mask the secrets of a `get_config(methods=True)` service read for a caller who may not write both the service and the global config.

    - A caller who may not write the service sees no secret.
    - A service writer keeps the secrets stored on its own service (a row of that service) and loses the ones the
      service only inherits (a global value, a template value, a plugin default): they are global data it cannot
      read through `/global_settings`. The `default` of an own entry is the global value of that setting, so it is
      masked too.
    """
    secrets = secret_setting_ids(db)
    if not service_writer:
        return redact_secret_settings(conf, secrets)

    hidden = {}
    for key, data in conf.items():
        if isinstance(data, dict) and data.get("global") is False and data.get("method", "default") != "default":
            hidden[key] = {**data, "default": redact_secret_settings({key: {"default": data.get("default", "")}}, secrets)[key]["default"]}
        else:
            hidden[key] = redact_secret_settings({key: data}, secrets)[key]
    return hidden


def _reserved_refusal() -> JSONResponse:
    """403, not 400: the request is well-formed, the operation is forbidden on this id."""
    return JSONResponse(status_code=403, content={"status": "error", "message": RESERVED_SERVICE_MESSAGE})


def _foreign_owner_refusal(service: str, row: Optional[Dict[str, Any]]) -> Optional[JSONResponse]:
    """409 when another method owns the row: ``save_config(method="api")`` would leave it as it is and answer success."""
    owner = (row or {}).get("method")
    if not owner or owner in EDITABLE_METHODS:
        return None
    message = f"Service {service} is managed by {owner} and cannot be changed this way through the API: change it where it is declared"
    return JSONResponse(status_code=409, content={"status": "error", "message": message})


def _declared_stream_ports(variables: Optional[Dict[str, Any]]) -> List[str]:
    """The stream-port values a request carries, base key and numbered suffixes, for BOTH lists.

    The SSL list is in here too because a refusal on it -- an SSL port the port list does not
    contain -- is just as much "something this request asked for" as a colliding port is.
    """
    return collect_ports(variables or {}, DEFAULT_SERVER_STREAM_PORTS_SETTING) + collect_ports(variables or {}, DEFAULT_SERVER_STREAM_SSL_PORTS_SETTING)


def _iso(dt) -> Optional[str]:
    with suppress(Exception):
        return dt.astimezone().isoformat()
    return None


# --------------------------------------------------------------------------
# redirect_only mode -- candidate audit and explicit conversion.
#
# `explain()` is the SHARED rule (src/common/utils/service_classification.py); nothing here
# re-implements any part of it. What this section owns is the EVIDENCE: the classifier judges a
# service on its persisted settings *plus* its custom NGINX snippets and its attached resources,
# and a caller that omits either gets a verdict that trusts the settings alone -- which is exactly
# the gap the ADR (§3bis) says makes the exemption unsafe to bill on. So both are gathered here,
# for real, before anything is answered.
# --------------------------------------------------------------------------

# The resource accessors clamp `limit` to 500 and report the unpaged `total`, so ONE call per
# family is not evidence on a large fleet -- and a MISSING attachment reads as "would qualify",
# the fail-OPEN direction. Page instead of trusting the first page.
_RESOURCE_PAGE = 500

# family -> (accessor name, key holding the attached services in each row). Certificates report
# theirs under "attachments"; the other three under "services". Rows are either bare service ids
# (redirect, workflow) or mappings carrying `service_id` (certificate, upstream).
_RESOURCE_FAMILIES = (
    ("redirect", "get_redirects", "services"),
    ("upstream", "get_upstreams", "services"),
    ("certificate", "get_certificates", "attachments"),
    ("workflow", "get_workflows", "services"),
)


def _all_resources(accessor: str) -> List[Dict[str, Any]]:
    """Every row of one resource family, paged past the accessors' 500-row clamp."""
    rows: List[Dict[str, Any]] = []
    offset = 0
    while True:
        page = getattr(get_db(), accessor)(offset=offset, limit=_RESOURCE_PAGE)
        items = page.get("items") or []
        rows.extend(items)
        offset += len(items)
        if not items or offset >= int(page.get("total") or 0):
            return rows


def _attachments_by_service() -> Dict[str, List[Dict[str, str]]]:
    """``{service: [{"type": <family>}, ...]}`` -- what `explain()` reads from an attachment.

    All four families are fetched, not just the two that are forbidden today:
    ``ALLOWED_ATTACHMENT_TYPES`` is data the classifier owns, and a caller that pre-filters on it
    would be holding a second copy of the allowlist that drifts the day the set widens.
    """
    attachments: Dict[str, List[Dict[str, str]]] = {}
    for kind, accessor, rows_key in _RESOURCE_FAMILIES:
        for resource in _all_resources(accessor):
            for entry in resource.get(rows_key) or ():
                service = entry.get("service_id") if isinstance(entry, dict) else entry
                if service:
                    attachments.setdefault(str(service), []).append({"type": kind})
    return attachments


def _custom_configs_by_service() -> Dict[str, List[Dict[str, Any]]]:
    """``{service: [snippet, ...]}`` -- only snippets ATTACHED TO A SERVICE.

    A GLOBAL snippet is deliberately not counted against any service: the ADR forbids "any custom
    config attached to a `redirect_only` service" (§4), and charging every redirect service for one
    fleet-wide snippet would make the exemption unreachable on any real deployment. Drafts are
    included -- a draft snippet on a live service is still a snippet the moment it is published,
    and this is the fail-closed direction.
    """
    by_service: Dict[str, List[Dict[str, Any]]] = {}
    for config in get_db().get_custom_configs(with_drafts=True, with_data=False) or ():
        service = config.get("service_id")
        if service:
            by_service.setdefault(str(service), []).append(config)
    return by_service


def _redirect_only_refusal(service: str, service_config: Dict[str, Any]) -> List[str]:
    """Why ``service`` cannot be declared ``redirect_only`` -- empty list means it can.

    ``service_config`` is that service's slice of the NON-DEFAULT snapshot, already carrying
    ``SERVICE_MODE=redirect_only`` (the counterfactual): `explain()` is only meaningful on a
    declaration, so the caller states one before asking why it would be refused.
    """
    return explain(
        service_config,
        custom_configs=_custom_configs_by_service().get(service, ()),
        attachments=_attachments_by_service().get(service, ()),
    )


@router.get("/redirect-candidates", dependencies=[Depends(guard)])
def redirect_candidates() -> JSONResponse:
    """Which standard services would pass `explain()` if they were declared ``redirect_only``.

    Read-only, and money-inert on its own: it neither converts anything nor changes what is
    billed. It answers the one question the operator cannot answer by looking -- "which of these
    am I paying for without needing to" -- and, when the answer is no, *why* not.

    Declared BEFORE ``GET /{service}``: FastAPI matches routes in declaration order, so the
    literal path has to come first or it is swallowed as a service named "redirect-candidates".

    Drafts are excluded (``with_drafts=False``): a draft is never counted either way, so offering
    to convert one is offering a saving that does not exist. Services already declared
    ``redirect_only`` are excluded too -- there is nothing to convert.
    """
    snapshot = get_db().get_non_default_settings(global_only=False, methods=False, with_drafts=False)
    custom_configs = _custom_configs_by_service()
    attachments = _attachments_by_service()

    candidates = []
    for service, service_config in split_services(snapshot).items():
        mode = setting_value(service_config.get(SERVICE_MODE_SETTING, MODE_STANDARD)) or MODE_STANDARD
        if mode == MODE_REDIRECT_ONLY:
            continue
        counterfactual = dict(service_config)
        counterfactual[SERVICE_MODE_SETTING] = MODE_REDIRECT_ONLY
        reasons = explain(counterfactual, custom_configs=custom_configs.get(service, ()), attachments=attachments.get(service, ()))
        candidates.append({"service": service, "would_qualify": not reasons, "blocking_reasons": reasons})

    candidates.sort(key=itemgetter("service"))
    return JSONResponse(status_code=200, content={"status": "success", "candidates": candidates})


@router.get("", dependencies=[Depends(guard)])
def list_services(with_drafts: bool = True) -> JSONResponse:
    """List all services with their configurations.

    Args:
        with_drafts: Include draft services in the results (default: True)
    """
    services = get_db().get_services(with_drafts=with_drafts)
    # Single-site: the reserved row is not part of the product there (PO ruling 2026-09-06). The
    # seeding stands down, but a database that was multisite once still holds the row, and every
    # client -- the UI list first -- would otherwise pin a page whose settings render nowhere. An
    # operator's own service that merely took the name is NOT hidden: it is a real service.
    if not _is_multisite():
        services = [it for it in services if not is_reserved_default_server(it)]
    for it in services:
        it["creation_date"] = _iso(it.get("creation_date"))
        it["last_update"] = _iso(it.get("last_update"))
        # The reserved default server is returned like any other service -- it is configurable, and
        # a client that hides it would hide the only place its certificate can be set -- but flagged
        # so a UI knows to pin it and to offer no delete. Id AND method: a row that only took the
        # name carries none of the refusals, so it must not be flagged as if it did.
        it["reserved"] = is_reserved_default_server(it)
    return JSONResponse(status_code=200, content={"status": "success", "services": services})


@router.get("/{service}", dependencies=[Depends(guard)])
def get_service(
    request: Request, service: str, full: bool = False, methods: bool = True, with_drafts: bool = True, with_setting_drafts: bool = False
) -> JSONResponse:
    """Get configuration for a specific service.

    Secret settings are masked unless the caller may update this service and the global config. A caller who may only
    update this service keeps the secrets set on it and loses the inherited ones.

    Args:
        service: Service identifier
        full: Return complete configuration including defaults
        methods: Include method metadata for each setting
        with_drafts: Include draft services when computing templates
        with_setting_drafts: Return RAW-editor setting drafts with their stored value instead of
            the effective one
    """
    db = get_db()
    # Check existence
    exists = any(s.get("id") == service for s in db.get_services(with_drafts=True))
    if not exists:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"Service {service} not found"})

    service_writer = caller_may_write(request, "services", "service_update", service)
    if not (service_writer and caller_may_write(request, "global_config", "global_config_update")):
        conf = db.get_config(methods=True, with_drafts=with_drafts, service=service, with_setting_drafts=with_setting_drafts)
        if not full:
            conf = reportable_config(conf, methods=True, service=service)
        conf = _hide_secrets(db, conf, service_writer)
        if not methods:
            conf = {key: data["value"] if isinstance(data, dict) else data for key, data in conf.items()}
        return JSONResponse(status_code=200, content={"status": "success", "service": service, "config": conf})

    if full:
        conf = db.get_config(methods=methods, with_drafts=with_drafts, service=service, with_setting_drafts=with_setting_drafts)
        return JSONResponse(status_code=200, content={"status": "success", "service": service, "config": conf})

    # DEV-2b4: `get_config(methods=True)` then reduce, NOT `get_non_default_settings`: the latter reports
    # stored rows only, so a service whose template supplies a value was answered with the global
    # value the generator was about to discard. See `reportable_config`.
    # DEV-2b5: `service=` so the reduction can tell an inherited port list from a declared one.
    conf = reportable_config(
        db.get_config(methods=True, with_drafts=with_drafts, service=service, with_setting_drafts=with_setting_drafts), methods=methods, service=service
    )
    return JSONResponse(status_code=200, content={"status": "success", "service": service, "config": conf})


def _full_config_snapshot() -> Tuple[str, Dict[str, Any]]:
    """Return the version token of the stored config and a full snapshot (global + services) as flat dict of values only.

    The token is read first: a change that lands between the two only makes the save refuse, it never lets a stale one through.
    """
    db = get_db()
    return db.get_config_token(), db.get_non_default_settings(methods=False, with_drafts=True)


def _declared_keys(service: str, variables: Optional[Dict[str, Any]]) -> set:
    """The keys the client posted for ``service``: the rest of the snapshot is only what was stored."""
    return {f"{service}_{key}" for key in (variables or {}) if key != "SERVER_NAME"}


def _persist_config(config: Dict[str, Any], token: Optional[str] = None, method: str = "api", declared: Optional[set] = None) -> JSONResponse:
    extra = {} if token is None else {"config_token": token}
    if declared:
        extra["explicit_keys"] = declared
    ret = get_db().save_config(config, method, changed=True, **extra)

    if isinstance(ret, str):
        if ret == STALE_CONFIG_ERROR:
            raise _StaleSave(ret)
        if is_lock_refusal(ret):
            code = LOCK_REFUSAL_STATUS
        elif ret.startswith(SAVE_REFUSAL_PREFIX):
            code = 409
        # The request's own fault: an invalid value, a path or a server type an attached resource rules out, a resource group.
        elif ret.startswith(("Invalid setting", "Cannot ", "Redirect ", "Upstream ", "Service ")) or any(
            hint in ret.lower() for hint in ("read-only", "already exists", "doesn't exist", "resource group")
        ):
            code = 400
        else:
            code = 500
        return JSONResponse(status_code=code, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success", "changed_plugins": sorted(list(ret))})


def _invalid_variables(variables: Optional[Dict[str, Any]], *, skip: tuple = (), current: Optional[Dict[str, Any]] = None) -> List[str]:
    """Return "KEY: reason" for every variable the setting's own schema forbids.

    save_config runs no regex check of its own: an unknown key is dropped inside it, and a
    known key with an illegal value is WRITTEN to Services_settings and echoed back by GET,
    then dropped at generation time by gen/Configurator.py with a log line. Either way this
    endpoint used to answer 200 having lost the value -- the defect PATCH /global_settings
    was fixed for.

    Keys arrive unprefixed and are service-scoped, so multisite=True: the same gate
    Configurator applies to `<service>_<KEY>`, and how autoconf validates the same kind of
    key (autoconf/Config.py). extra_services is deliberately NOT passed -- it is only
    consulted when an already-prefixed key misses the plain lookup (config_read.py), and
    that branch does not set multisite, so routing through it would silently weaken the
    very context check this exists to perform.

    Only the keys in THIS payload, never the merged snapshot: a pre-existing invalid row
    must not block an unrelated future save (same rule as global_settings.py). For the same
    reason a key that already holds the posted value in ``current`` (the stored config the
    service sees) is not judged: a client that writes back what it read must not be refused.
    """
    db = get_db()
    invalid = []
    for key, value in (variables or {}).items():
        if key in skip or is_unchanged(current, key, value):
            continue
        # value=None means "check the name only" and would skip value validation entirely.
        ok, err = db.is_valid_setting(key, value="" if value is None else value, multisite=True)
        if not ok:
            invalid.append(f"{key}: {err}")
            continue

        # USE_TEMPLATE holds an ORDERED LIST of template ids, and its regex is `^.*$` because
        # the ids are user-created -- so a typo passes every lexical gate above and is only
        # noticed at generation time, which drops ONE LAYER OF N with a log line nobody reads.
        # Referential check, same principle as the SERVER_NAME gate below: refuse at the save.
        if key == "USE_TEMPLATE" and value is not None:
            unknown = db.unknown_template_layers(str(value))
            if unknown:
                invalid.append(f"{key}: " + ", ".join(f'unknown template "{layer}" at position {position}' for position, layer in unknown))
    return invalid


def _http01_refusal(config: Dict[str, Any], service: str) -> Optional[str]:
    """Why ``service`` cannot keep ``LETS_ENCRYPT_CHALLENGE=http``, or None.

    Checked on the config the handler is ABOUT TO PERSIST, not on the payload: the challenge and
    the port can arrive in different requests, or one of the two can already be stored, and only
    the merged result says whether the combination is reachable.

    A hard refusal rather than a warning, on the PO's ruling: an ACME server contacts public port
    80 and follows no redirect, so the alternative is a job failing sixty seconds after a save that
    answered 200 — a support ticket instead of an error message. Only the service being written is
    judged; a pre-existing violation on a sibling must not block an unrelated save, which is why
    the shared helper takes the service set from its caller.
    """
    return http01_refusals_for(get_db(), config, [service]).get(service)


def _antibot_refusal(config: Dict[str, Any], service: str, stored: Optional[Dict[str, Any]]) -> Optional[str]:
    """Why ``service`` cannot keep the antibot provider it selects, or None.

    Judged on the config about to be persisted, like ``_http01_refusal``. ``stored`` is the config before this
    request: a service whose antibot settings this request leaves as they were keeps saving.
    """
    return antibot_refusals_for(get_db(), config, [service], stored).get(service)


def _invalid_server_name(name: str) -> Optional[str]:
    """Return the reason `name` is unusable as a server name, or None.

    An illegal name is not merely dropped: it lands in the global SERVER_NAME roster, and
    gen/Configurator.py answers an invalid SERVER_NAME with exit(1). The generator is a
    subprocess so the scheduler survives, but NO config is regenerated for ANY service until
    the bad name is found and removed. Validate the incoming name only, never the whole
    roster -- a legacy-invalid sibling must not block an unrelated create.
    """
    ok, err = get_db().is_valid_setting("SERVER_NAME", value=name, multisite=True)
    return None if ok else err


def _server_name_conflict(conf: Dict[str, Any], server_name: str, ignore: Optional[str] = None) -> Optional[str]:
    """Return the id of a service other than `ignore` that already uses one of the given server names.

    nginx serves a name for one server block only, and the Web UI deletes the sibling when it saves
    either service of a pair that shares one. Only the names handed in are judged, never the whole
    roster: two siblings that already clash must not block an unrelated save.
    """
    names = set(server_name.split())
    for other in (conf.get("SERVER_NAME", "") or "").split():
        if other != ignore and names & ({other} | set((conf.get(f"{other}_SERVER_NAME") or "").split())):
            return other
    return None


def _prefix_refusal(name: str, other: str) -> JSONResponse:
    return JSONResponse(status_code=400, content={"status": "error", "message": f"Service IDs {name} and {other} share a settings prefix"})


def _service_method(service: str) -> Optional[str]:
    for item in get_db().get_services(with_drafts=True):
        if item.get("id") == service:
            return item.get("method")
    return None


def _is_multisite() -> bool:
    """Whether this deployment runs in multisite mode.

    The reserved default server is a multisite-only feature (PO ruling 2026-09-06): single-site has
    no per-service settings materialisation and no per-site variables table, so the row would be a
    page whose every setting resolves to the globals. Read live rather than cached -- an operator
    can flip MULTISITE from the global settings page while this process runs.

    `Database.is_multisite` rather than `get_config`: this runs on `GET /services`, the hottest
    endpoint the web UI has, and `get_config` rebuilds `SERVER_NAME` from `bw_services` on the way
    to answering a one-key question.

    Fails OPEN (multisite) on a database hiccup: the only thing this gate does is HIDE the reserved
    row, and hiding it takes the operator's Default server page away. Showing it for a moment on a
    single-site deployment is the cheaper of the two mistakes.
    """
    try:
        return get_db().is_multisite()
    except Exception as exc:
        LOGGER.warning(f"Could not read MULTISITE, defaulting to multisite: {exc}")
        return True


def _is_reserved(service: str) -> bool:
    """Whether ``service`` is the reserved default server AND is the row this API refuses to touch.

    The id alone is not the answer: a row an operator created under that name before 1.7 reserved it
    is not the reserved service, is not adopted by the seeding, and must stay renamable and
    deletable -- it is the only way out of a site `http.conf` already dropped from its roster.
    """
    return is_reserved_default_server({"id": service, "method": _service_method(service)})


@router.post("", dependencies=[Depends(guard)])
@_refuse_masked_variables
@_retry_when_stale
def create_service(req: ServiceCreateRequest, from_ui: bool = Depends(is_ui_caller)) -> JSONResponse:
    """Create a new service with the specified configuration.

    Args:
        req: Service creation request with server_name, variables, and draft status
    """
    token, conf = _full_config_snapshot()
    name = req.server_name.split(" ")[0].strip()
    if not name:
        return JSONResponse(status_code=422, content={"status": "error", "message": "server_name is required"})

    if is_default_server(name):
        return _reserved_refusal()

    err = _invalid_server_name(name)
    if err:
        return JSONResponse(status_code=400, content={"status": "error", "message": f"Invalid server_name: {err}"})

    # Reject duplicates
    existing = set((conf.get("SERVER_NAME", "") or "").split())
    if name in existing:
        return JSONResponse(status_code=400, content={"status": "error", "message": f"Service {name} already exists"})

    # `app` and `app_api` would read each other's `app_*` settings: both orders are refused.
    if other := service_prefix_conflict(name, existing):
        return _prefix_refusal(name, other)

    # SERVER_NAME is not skipped here: unlike the update handler, this one honours
    # variables["SERVER_NAME"] below, so it is a real write and must be gated.
    invalid = _invalid_variables(req.variables, current=get_db().get_config(global_only=True, methods=False))
    if invalid:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Invalid settings: " + "; ".join(invalid)})

    # Draft flag
    conf[f"{name}_IS_DRAFT"] = "yes" if req.is_draft else "no"

    # Set provided variables (unprefixed)
    for k, v in (req.variables or {}).items():
        if isinstance(v, (dict, list)):
            return JSONResponse(status_code=422, content={"status": "error", "message": f"Invalid value for {k}: must be scalar"})
        conf[f"{name}_{k}"] = "" if v is None else v

    if "SERVER_NAME" not in (req.variables or {}):
        conf[f"{name}_SERVER_NAME"] = name
    # Only the global SERVER_NAME may be empty (no service yet): a service always needs a name.
    elif not str(conf[f"{name}_SERVER_NAME"]).strip():
        return JSONResponse(status_code=422, content={"status": "error", "message": "SERVER_NAME can't be empty"})

    other = _server_name_conflict(conf, str(conf[f"{name}_SERVER_NAME"]))
    if other:
        return JSONResponse(status_code=400, content={"status": "error", "message": f"A server name of {name} is already used by service {other}"})

    conf["SERVER_NAME"] = " ".join(sorted(existing | {name}))

    refusal = _http01_refusal(conf, name) or _antibot_refusal(conf, name, None)
    if refusal:
        return JSONResponse(status_code=400, content={"status": "error", "message": refusal})

    return _persist_config(conf, token, recorded_method(req.method, from_ui), _declared_keys(name, req.variables))


@router.patch("/{service}", dependencies=[Depends(guard)])
@_refuse_masked_variables
@_retry_when_stale
def update_service(service: str, req: ServiceUpdateRequest, from_ui: bool = Depends(is_ui_caller)) -> JSONResponse:
    """Update an existing service's configuration.

    Args:
        service: Current service identifier
        req: Update request with new server_name, variables, and draft status
    """
    token, conf = _full_config_snapshot()
    stored = conf.copy()
    services_list = (conf.get("SERVER_NAME", "") or "").split()
    if service not in services_list:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"Service {service} not found"})

    # SERVER_NAME is skipped to match the handler: it ignores direct edits to that key below,
    # so rejecting on a value that is never written would be a 400 for nothing.
    invalid = _invalid_variables(req.variables, skip=("SERVER_NAME",), current=get_db().get_config(methods=False, with_drafts=True, service=service))
    if invalid:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Invalid settings: " + "; ".join(invalid)})

    target = service
    # Handle rename
    if req.server_name:
        new_name = req.server_name.split(" ")[0].strip()
        if not new_name:
            return JSONResponse(status_code=422, content={"status": "error", "message": "server_name cannot be empty"})
        err = _invalid_server_name(new_name)
        if err:
            return JSONResponse(status_code=400, content={"status": "error", "message": f"Invalid server_name: {err}"})
        if new_name != service and (is_default_server(new_name) or _is_reserved(service)):
            # Both directions: the reserved service cannot be renamed away, and no other service may
            # take the reserved id. Renaming it to itself is not a rename, and stays allowed so a
            # PATCH that echoes back the current server_name is not a 403.
            #
            # Asymmetric on purpose. Taking the id is refused whatever the target row is. Renaming
            # AWAY from it is refused only for the reserved row itself: a service an operator
            # created under that name before 1.7 reserved it gets no server block any more
            # (`http.conf` drops the id by name, whatever the method) and the seeding refuses to
            # adopt it, so this rename is its only recovery.
            return _reserved_refusal()
        if new_name != service and new_name in services_list:
            return JSONResponse(status_code=400, content={"status": "error", "message": f"Service {new_name} already exists"})
        # The renamed service leaves under its old id, so it is not a sibling to clash with.
        if new_name != service and (other := service_prefix_conflict(new_name, set(services_list) - {service})):
            return _prefix_refusal(new_name, other)
        other = _server_name_conflict(conf, new_name, ignore=service) if new_name != service else None
        if other:
            return JSONResponse(status_code=400, content={"status": "error", "message": f"A server name of {new_name} is already used by service {other}"})

        # Replace in SERVER_NAME and prefix keys
        services_list = [new_name if s == service else s for s in services_list]
        conf["SERVER_NAME"] = " ".join(services_list)
        # Rename prefixed keys
        renames: List[tuple[str, str]] = []
        for key in list(conf.keys()):
            if key.startswith(f"{service}_"):
                suffix = key[len(service) + 1 :]  # noqa: E203
                renames.append((key, f"{new_name}_{suffix}"))
        for old, new in renames:
            conf[new] = conf.pop(old)
        target = new_name

    # Draft flag update
    if req.is_draft is not None:
        if _is_reserved(target) and bool(req.is_draft):
            # Same reason as POST /{service}/convert: a drafted default server is a deleted one.
            return _reserved_refusal()
        conf[f"{target}_IS_DRAFT"] = "yes" if bool(req.is_draft) else "no"

    # Update provided variables (unprefixed)
    for k, v in (req.variables or {}).items():
        if k == "SERVER_NAME":
            # Ignore direct edits to SERVER_NAME via variables
            continue
        if isinstance(v, (dict, list)):
            return JSONResponse(status_code=422, content={"status": "error", "message": f"Invalid value for {k}: must be scalar"})
        conf[f"{target}_{k}"] = "" if v is None else v

    refusal = _http01_refusal(conf, target) or _antibot_refusal(conf, target, stored)
    if refusal:
        return JSONResponse(status_code=400, content={"status": "error", "message": refusal})

    # Only when the reserved service itself is being edited. A PATCH on an ordinary service that
    # happens to take a port the default server declared is NOT refused: the gate's rule is to fail
    # safe towards the real service, so that collision is resolved at generation time by dropping
    # the reserved block instead.
    if is_default_server(target):
        if "SERVER_TYPE" in (req.variables or {}):
            return JSONResponse(status_code=400, content={"status": "error", "message": DEFAULT_SERVER_SERVER_TYPE_MESSAGE})
        # Only the ports THIS request declares: a service can take a port the reserved list already
        # held, and refusing every later write on the reserved service for it would lock the whole
        # resource over stored state the renderer already neutralises by dropping the port.
        refusal = default_server_stream_refusal(conf, _declared_stream_ports(req.variables))
        if refusal:
            return JSONResponse(status_code=400, content={"status": "error", "message": refusal})

    return _persist_config(conf, token, recorded_method(req.method, from_ui), _declared_keys(target, req.variables))


@router.delete("/{service}", dependencies=[Depends(guard)])
@_retry_when_stale
def delete_service(service: str) -> JSONResponse:
    """Delete a service and all its configuration.

    Args:
        service: Service identifier to delete
    """
    token, conf = _full_config_snapshot()
    services_list = (conf.get("SERVER_NAME", "") or "").split()
    if service not in services_list:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"Service {service} not found"})

    svc = next((s for s in get_db().get_services(with_drafts=True) if s.get("id") == service), None)
    # The reserved row only -- an operator's own service that took the name stays deletable, which
    # with the rename above is the second half of its recovery path.
    if is_reserved_default_server(svc or {"id": service, "method": _service_method(service)}):
        return _reserved_refusal()

    if (svc.get("method") if svc else _service_method(service)) == "wizard":
        return JSONResponse(status_code=403, content={"status": "error", "message": f"Service {service} is managed by wizard and cannot be deleted"})

    # Drafted autoconf services can't be removed through save_config(method="api") — the bulk-method
    # guard protects autoconf-owned rows. Hard-delete them directly for this authorized deletion.
    if svc is not None and svc.get("method") == "autoconf" and svc.get("is_draft"):
        err = get_db().delete_services([service])
        if err:
            code = LOCK_REFUSAL_STATUS if is_lock_refusal(err) else 400 if "read-only" in err else 500
            return JSONResponse(status_code=code, content={"status": "error", "message": err})
        return JSONResponse(status_code=200, content={"status": "success", "changed_plugins": []})

    if refusal := _foreign_owner_refusal(service, svc):
        return refusal

    # Remove from server list
    conf["SERVER_NAME"] = " ".join([s for s in services_list if s != service])
    # Drop prefixed keys
    for key in list(conf.keys()):
        if key.startswith(f"{service}_"):
            conf.pop(key)

    return _persist_config(conf, token)


@router.post("/{service}/convert", dependencies=[Depends(guard)])
@_retry_when_stale
def convert_service(
    service: str,
    convert_to: Optional[str] = Query(None, pattern="^(online|draft)$"),
    mode: Optional[str] = Query(None, pattern="^(standard|redirect_only)$"),
) -> JSONResponse:
    """Convert a service between online/draft status and/or between service modes.

    The two are INDEPENDENT axes stored as two settings (``IS_DRAFT``, ``SERVICE_MODE``), so a
    call may carry either or both; at least one is required. They share this route and its
    ``service_convert`` permission because they are the same kind of act -- an explicit,
    operator-initiated change of what a service *is*, never a side effect of an ordinary save.

    ``mode=redirect_only`` is the only direction that can be refused: the service must currently
    hold nothing the redirect-only allowlist forbids, judged by the SHARED classifier on the real
    persisted config plus this service's real custom snippets and attached resources. A refusal is
    409 with the reasons -- the request is well formed, the STATE forbids it. Going back to
    ``standard`` is always allowed: an ordinary service has no capability restriction.

    Nothing else is written. A conversion never rewrites the capabilities it refused (the ADR's
    "explicit, never a side-effecting rewrite"), so the operator drops them and asks again.

    Args:
        service: Service identifier
        convert_to: Target status ("online" or "draft")
        mode: Target service mode ("standard" or "redirect_only")
    """
    if _is_reserved(service):
        # Drafting it is deletion by another name: a draft row drops out of SERVER_NAME, the default
        # server falls silently back to the global-only rendering and every setting on its page stops
        # applying with no error anywhere. The reserved row only, for the same reason as the rename
        # and the delete above. It is refused a MODE too: the block that answers unmatched requests
        # is not a service an operator created, so it is neither billed nor exemptible.
        return _reserved_refusal()

    if not convert_to and not mode:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Nothing to convert: pass convert_to and/or mode"})

    token, conf = _full_config_snapshot()
    services_list = (conf.get("SERVER_NAME", "") or "").split()
    if service not in services_list:
        return JSONResponse(status_code=400, content={"status": "error", "message": "No valid services to convert"})

    if convert_to is not None and (convert_to == "draft") != (conf.get(f"{service}_IS_DRAFT") == "yes"):
        row = next((item for item in get_db().get_services(with_drafts=True) if item.get("id") == service), None)
        if refusal := _foreign_owner_refusal(service, row):
            return refusal

    if mode == MODE_REDIRECT_ONLY:
        # Judged on the NON-DEFAULT snapshot, not on `conf`: `_full_config_snapshot` is already
        # that snapshot, but drafts ride along in it and the classifier's input contract is what
        # the database holds for THIS service. `split_services` slices it the one way the two
        # read-time counters do -- but only the SLICING agrees with them, not the EVIDENCE: both
        # `src/ui/app/utils.py:billable_service_count` and
        # `src/common/core/pro/jobs/download-pro-plugins.py` still call `count_snapshot` with no
        # custom configs and no attachments (ADR §3bis, still open). A service this endpoint 409s
        # WOULD therefore read as valid there the day the gate opens, which is why the flip and
        # that evidence plumbing have to ship in one commit. Not this endpoint's to fix.
        counterfactual = dict(split_services(conf).get(service, {}))
        counterfactual[SERVICE_MODE_SETTING] = MODE_REDIRECT_ONLY
        reasons = _redirect_only_refusal(service, counterfactual)
        if reasons:
            return JSONResponse(
                status_code=409,
                content={"status": "error", "message": f"Service {service} cannot be converted to redirect-only", "reasons": reasons},
            )

    stored = conf.copy()
    if convert_to is not None:
        conf[f"{service}_IS_DRAFT"] = "no" if convert_to == "online" else "yes"
        # A draft is not served, so what it holds was never judged: it is judged when it goes online.
        if convert_to == "online" and (refusal := _antibot_refusal(conf, service, stored)):
            return JSONResponse(status_code=400, content={"status": "error", "message": refusal})
    if mode is not None:
        conf[f"{service}_{SERVICE_MODE_SETTING}"] = mode
    return _persist_config(conf, token)
