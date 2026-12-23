from contextlib import suppress
from functools import wraps
from time import sleep
from typing import Any, Callable, Dict, Optional, Set, Tuple

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from ..auth.guard import guard
from ..utils import (
    SECRET_PLACEHOLDER,
    caller_may_write,
    get_db,
    invalid_setting_values,
    invalid_values_response,
    masked_setting_keys,
    redact_secret_settings,
    reportable_config,
    secret_setting_ids,
)
from ..schemas import ServiceCreateRequest, ServiceUpdateRequest

router = APIRouter(prefix="/services", tags=["services"])

STALE_RETRIES = 3


def _retry_when_stale(handler: Callable[..., JSONResponse]) -> Callable[..., JSONResponse]:
    """Run a handler again, from a fresh snapshot, while its save is refused because another change landed first.

    The handler is rebuilt from scratch each time (snapshot, validation, save), so a retry never reuses stale data. After
    `STALE_RETRIES` refusals the 409 reaches the caller, who can send the request again.
    """

    @wraps(handler)
    def wrapper(*args, **kwargs) -> JSONResponse:
        for attempt in range(1, STALE_RETRIES + 1):
            response = handler(*args, **kwargs)
            if response.status_code != 409 or attempt == STALE_RETRIES:
                return response
            sleep(0.05 * attempt)

    return wrapper


def _refuse_masked_variables(handler: Callable[..., JSONResponse]) -> Callable[..., JSONResponse]:
    """Refuse, before anything is read or written, a variable that is the mask a read returned for a secret.

    It wraps `_retry_when_stale`, so the check runs once per request, not once per retry.
    """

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


def _iso(dt) -> Optional[str]:
    with suppress(Exception):
        return dt.astimezone().isoformat()
    return None


@router.get("", dependencies=[Depends(guard)])
def list_services(with_drafts: bool = True) -> JSONResponse:
    """List all services with their configurations.

    Args:
        with_drafts: Include draft services in the results (default: True)
    """
    services = get_db().get_services(with_drafts=with_drafts)
    for it in services:
        it["creation_date"] = _iso(it.get("creation_date"))
        it["last_update"] = _iso(it.get("last_update"))
    return JSONResponse(status_code=200, content={"status": "success", "services": services})


@router.get("/{service}", dependencies=[Depends(guard)])
def get_service(request: Request, service: str, full: bool = False, methods: bool = True, with_drafts: bool = True) -> JSONResponse:
    """Get configuration for a specific service.

    Secret settings are masked unless the caller may update this service and the global config. A caller who may only
    update this service keeps the secrets set on it and loses the inherited ones.

    Args:
        service: Service identifier
        full: Return complete configuration including defaults
        methods: Include method metadata for each setting
        with_drafts: Include draft services when computing templates
    """
    db = get_db()
    # Check existence
    exists = any(s.get("id") == service for s in db.get_services(with_drafts=True))
    if not exists:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"Service {service} not found"})

    service_writer = caller_may_write(request, "services", "service_update", service)
    if not (service_writer and caller_may_write(request, "global_config", "global_config_update")):
        conf = db.get_config(methods=True, with_drafts=with_drafts, service=service)
        if not full:
            conf = reportable_config(conf, methods=True)
        conf = _hide_secrets(db, conf, service_writer)
        if not methods:
            conf = {key: data["value"] if isinstance(data, dict) else data for key, data in conf.items()}
        return JSONResponse(status_code=200, content={"status": "success", "service": service, "config": conf})

    if full:
        conf = db.get_config(methods=methods, with_drafts=with_drafts, service=service)
        return JSONResponse(status_code=200, content={"status": "success", "service": service, "config": conf})

    conf = reportable_config(db.get_config(methods=True, with_drafts=with_drafts, service=service), methods=methods)
    return JSONResponse(status_code=200, content={"status": "success", "service": service, "config": conf})


def _full_config_snapshot() -> Tuple[str, Dict[str, Any]]:
    """Return the version token of the stored config and a full snapshot (global + services) as flat dict of values only.

    The token is read first: a change that lands between the two only makes the save refuse, it never lets a stale one through.
    """
    db = get_db()
    return db.get_config_token(), db.get_non_default_settings(methods=False, with_drafts=True)


def _persist_config(config: Dict[str, Any], token: str, rename: Optional[tuple[str, str]] = None, posted: Optional[Set[str]] = None) -> JSONResponse:
    kwargs = {"changed": True, "config_token": token}
    if posted:
        kwargs["explicit_keys"] = posted
    if rename is not None:
        kwargs["rename"] = rename
    ret = get_db().save_config(config, "api", **kwargs)

    if isinstance(ret, str):
        if "modified by another change" in ret:
            return JSONResponse(status_code=409, content={"status": "error", "message": ret})
        code = 400 if ("read-only" in ret or "already exists" in ret or "doesn't exist" in ret) else 500
        return JSONResponse(status_code=code, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success", "changed_plugins": sorted(list(ret))})


def _server_name_conflict(conf: Dict[str, Any], server_name: str, ignore: Optional[str] = None) -> Optional[str]:
    """Return the name of a service other than `ignore` that already uses one of the given server names."""
    names = set(server_name.split())
    for other in (conf.get("SERVER_NAME", "") or "").split():
        if other != ignore and names & ({other} | set((conf.get(f"{other}_SERVER_NAME") or "").split())):
            return other
    return None


def _service_method(service: str) -> Optional[str]:
    for item in get_db().get_services(with_drafts=True):
        if item.get("id") == service:
            return item.get("method")
    return None


@router.post("", dependencies=[Depends(guard)])
@_refuse_masked_variables
@_retry_when_stale
def create_service(req: ServiceCreateRequest) -> JSONResponse:
    """Create a new service with the specified configuration.

    Args:
        req: Service creation request with server_name, variables, and draft status
    """
    token, conf = _full_config_snapshot()
    name = req.server_name.split(" ")[0].strip()
    if not name:
        return JSONResponse(status_code=422, content={"status": "error", "message": "server_name is required"})

    # Reject duplicates
    existing = set((conf.get("SERVER_NAME", "") or "").split())
    if name in existing:
        return JSONResponse(status_code=400, content={"status": "error", "message": f"Service {name} already exists"})

    for other in existing:
        if name.startswith(f"{other}_") or other.startswith(f"{name}_"):
            return JSONResponse(status_code=400, content={"status": "error", "message": f"Service IDs {name} and {other} share a settings prefix"})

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

    # `save_config` checks no value: PATCH /services/{service} refuses what the UI refuses, and so must the creation.
    # As in the UI, a value equal to the global one the service inherits is not a change.
    invalid = invalid_setting_values(get_db(), req.variables or {}, multisite=True, current=get_db().get_config(global_only=True, methods=False))
    if invalid:
        return invalid_values_response(invalid)

    conf["SERVER_NAME"] = " ".join(sorted(existing | {name}))

    return _persist_config(conf, token, posted={f"{name}_{k}" for k in req.variables or {}})


@router.patch("/{service}", dependencies=[Depends(guard)])
@_refuse_masked_variables
@_retry_when_stale
def update_service(service: str, req: ServiceUpdateRequest) -> JSONResponse:
    """Update an existing service's configuration.

    Args:
        service: Current service identifier
        req: Update request with new server_name, variables, and draft status
    """
    db = get_db()
    token, conf = _full_config_snapshot()
    services_list = (conf.get("SERVER_NAME", "") or "").split()
    if service not in services_list:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"Service {service} not found"})

    target = service
    rename = None
    # Build the complete save payload from the pre-rename snapshot. Database.save_config
    # moves the service rows in the same transaction.
    if req.server_name:
        new_name = req.server_name.split(" ")[0].strip()
        if not new_name:
            return JSONResponse(status_code=422, content={"status": "error", "message": "server_name cannot be empty"})
        if new_name != service:
            if new_name in services_list:
                return JSONResponse(status_code=400, content={"status": "error", "message": f"Service {new_name} already exists"})

            # A service defined outside the API (environment, autoconf, wizard) is re-asserted
            # by its owner on the next scheduler pass, which would treat the renamed row as a
            # removed service and cascade-delete its custom configs and job cache.
            method = _service_method(service)
            if method not in ("ui", "api"):
                return JSONResponse(
                    status_code=403,
                    content={
                        "status": "error",
                        "message": f"Service {service} is managed by {method or 'another component'} and must be renamed where it is defined",
                    },
                )

            valid, reason = db.is_valid_setting("SERVER_NAME", value=new_name, multisite=True)
            if not valid:
                return JSONResponse(status_code=422, content={"status": "error", "message": f"Invalid server_name {new_name}: {reason}"})

            own = db.get_non_default_settings(methods=True, with_drafts=True, service=service).get("SERVER_NAME")
            rewritten = {}
            prefix = f"{service}_"
            for key, value in conf.items():
                rewritten[f"{new_name}_{key[len(prefix):]}" if key.startswith(prefix) else key] = value
            conf = rewritten
            conf["SERVER_NAME"] = " ".join(new_name if token == service else token for token in str(conf.get("SERVER_NAME", "") or "").split())
            target = new_name
            rename = (service, new_name)

            if isinstance(own, dict) and own.get("global") is False:
                conf[f"{target}_SERVER_NAME"] = " ".join(new_name if token == service else token for token in str(own.get("value") or "").split()) or new_name
            else:
                conf[f"{target}_SERVER_NAME"] = new_name

            other = _server_name_conflict(conf, str(conf[f"{target}_SERVER_NAME"]), ignore=target)
            if other:
                return JSONResponse(status_code=400, content={"status": "error", "message": f"A server name of {new_name} is already used by service {other}"})

    # Only what changes is checked, as in the UI: a stored value that fails its regex and is sent back unchanged is not refused.
    current = db.get_config(methods=False, with_drafts=True, service=service)
    for key, value in (req.variables or {}).items():
        if key in current and str(current[key]) == ("" if value is None else str(value)):
            continue
        valid, reason = db.is_valid_setting(key, value=value, multisite=True)
        if not valid:
            return JSONResponse(status_code=422, content={"status": "error", "message": f"Invalid value for {key}: {reason}"})

    # Draft flag update
    if req.is_draft is not None:
        conf[f"{target}_IS_DRAFT"] = "yes" if bool(req.is_draft) else "no"

    # Update provided variables (unprefixed)
    for k, v in (req.variables or {}).items():
        if k == "SERVER_NAME":
            # Ignore direct edits to SERVER_NAME via variables
            continue
        conf[f"{target}_{k}"] = "" if v is None else v

    return _persist_config(conf, token, rename=rename, posted={f"{target}_{k}" for k in req.variables or {}})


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
    if _service_method(service) == "wizard":
        return JSONResponse(status_code=403, content={"status": "error", "message": f"Service {service} is managed by wizard and cannot be deleted"})

    # Remove from server list
    conf["SERVER_NAME"] = " ".join([s for s in services_list if s != service])
    # Drop prefixed keys
    for key in list(conf.keys()):
        if key.startswith(f"{service}_"):
            conf.pop(key)

    return _persist_config(conf, token)


@router.post("/{service}/convert", dependencies=[Depends(guard)])
@_retry_when_stale
def convert_service(service: str, convert_to: str = Query(..., pattern="^(online|draft)$")) -> JSONResponse:
    """Convert a service between online and draft status.

    Args:
        service: Service identifier
        convert_to: Target status ("online" or "draft")
    """
    token, conf = _full_config_snapshot()
    services_list = (conf.get("SERVER_NAME", "") or "").split()
    to_convert = [s for s in (service,) if s in services_list]
    if not to_convert:
        return JSONResponse(status_code=400, content={"status": "error", "message": "No valid services to convert"})
    to_val = "no" if convert_to == "online" else "yes"
    for s in to_convert:
        conf[f"{s}_IS_DRAFT"] = to_val
    return _persist_config(conf, token)
