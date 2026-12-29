from contextlib import suppress
from typing import Annotated, Any, Dict, List, Optional
from re import sub as re_sub
from pathlib import Path

from anyio import from_thread
from fastapi import APIRouter, Depends, UploadFile, File, Form, Path as PathParam, Query, Request
from fastapi.responses import JSONResponse

from ..auth.guard import guard
from ..auth.biscuit import authorize_resource
from ..utils import get_db
from .ui_caller import is_ui_caller, recorded_method
from .lock_refusal import LOCK_REFUSAL_STATUS, is_lock_refusal
from ..schemas import (
    BulkSaveCustomConfigsRequest,
    ConfigCreateRequest,
    ConfigUpdateRequest,
    ConfigsDeleteRequest,
    ConfigKey,
    ConfigType,
    OptionalConfigType,
    validate_config_name,
)

router = APIRouter(prefix="/configs", tags=["configs"])
EDITABLE_METHODS = {"api", "ui"}


def _sanitize_name_from_filename(filename: str) -> str:
    base = Path(filename).stem
    # Replace invalid chars with underscore and collapse repeats
    cleaned = re_sub(r"[^\w-]+", "_", base).strip("_-")
    if len(cleaned) > 255:
        cleaned = cleaned[:255]
    return cleaned


def _service_exists(service: Optional[str]) -> bool:
    if not service:
        return True
    db = get_db()
    try:
        conf = db.get_config(global_only=True, methods=False, with_drafts=True)
        return service in (conf.get("SERVER_NAME", "www.example.com") or "").split()
    except Exception:
        return False


def _decode_data(val: bytes | str | None) -> str:
    if val is None:
        return ""
    if isinstance(val, bytes):
        with suppress(Exception):
            return val.decode("utf-8")
        return val.decode("utf-8", errors="replace")
    return str(val)


def _authorize_config_move(request: Request, source: Optional[str], destination: Optional[str]) -> None:
    """The route guard checked the source service; a move also needs ``config_update`` on the destination."""
    if source != destination:
        authorize_resource(request, "configs", "config_update", destination or "global")


@router.get("", dependencies=[Depends(guard)])
def list_configs(
    service: Optional[str] = None,
    type: Annotated[OptionalConfigType, Query(description="Config type filter")] = None,  # noqa: A002
    with_drafts: bool = True,
    with_data: bool = False,
) -> JSONResponse:
    """List custom configs.

    Query params:
    - service: service id, or "global"/empty for global configs
    - type: optional filter (e.g., http, server_http, modsec, ...)
    - with_drafts: include draft services when computing templates
    - with_data: include the content of configs
    """
    db = get_db()
    s_filter = None if (service in (None, "", "global")) else service
    t_filter = type  # Already normalized by Pydantic
    items = db.get_custom_configs(with_drafts=with_drafts, with_data=with_data)

    out: List[Dict[str, Any]] = []
    for it in items:
        if s_filter is not None and it.get("service_id") != s_filter:
            continue
        if t_filter is not None and it.get("type") != t_filter:
            continue
        data = {k: v for k, v in it.items() if k != "data"}
        if with_data:
            data["data"] = _decode_data(it.get("data"))
        # Normalize global service presentation
        data["service"] = data.pop("service_id", None) or "global"
        data["is_draft"] = bool(it.get("is_draft", False))
        out.append(data)

    return JSONResponse(status_code=200, content={"status": "success", "configs": out})


@router.post("/upload", dependencies=[Depends(guard)])
def upload_configs(
    files: List[UploadFile] = File(..., description="One or more config files to create"),
    service: Optional[str] = Form(None, description='Service id; use "global" or leave empty for global'),
    type: ConfigType = Form(..., description="Config type"),  # noqa: A002
    is_draft: bool = Form(False, description="Mark uploaded custom configs as draft"),
) -> JSONResponse:
    """Create new custom configs from uploaded files (method="api").

    The config name is derived from each file's basename (without extension),
    sanitized to `^[\\w_-]{1,255}\\Z`.

    Args:
        files: Config files to upload
        service: Service ID or "global"
        type: Config type
    """
    s_id = None if service in (None, "", "global") else service
    ctype = type  # Already normalized by Pydantic
    if not _service_exists(s_id):
        return JSONResponse(status_code=404, content={"status": "error", "message": "Service not found"})

    db = get_db()
    created: List[str] = []
    errors: List[Dict[str, str]] = []

    for f in files:
        try:
            filename = f.filename or ""
            name = _sanitize_name_from_filename(filename)
            err = validate_config_name(name)
            if err:
                errors.append({"file": filename or name, "error": err})
                continue
            content_bytes = f.file.read()
            # Decode as UTF-8 text; replace undecodable bytes
            config_content = ""
            with suppress(Exception):
                config_content = content_bytes.decode("utf-8")
            if not isinstance(content_bytes, (bytes, bytearray)):
                # Should not happen, but guard anyway
                config_content = str(content_bytes)
            else:
                try:
                    config_content = content_bytes.decode("utf-8", errors="replace")
                except Exception:
                    config_content = ""

            error = db.upsert_custom_config(
                ctype,
                name,
                {"service_id": s_id, "type": ctype, "name": name, "data": config_content, "method": "api", "is_draft": is_draft},
                service_id=s_id,
                new=True,
            )
            if error:
                errors.append({"file": filename or name, "error": error})
            else:
                created.append(f"{(s_id or 'global')}/{ctype}/{name}")
        except Exception as e:
            errors.append({"file": f.filename or "(unknown)", "error": str(e)})

    status_code = 207 if errors and created else (400 if errors and not created else 201)
    content: Dict[str, Any] = {"status": "success" if created and not errors else ("partial" if created else "error")}
    if created:
        content["created"] = created
    if errors:
        content["errors"] = errors
    return JSONResponse(status_code=status_code, content=content)


# `save_custom_configs` answers with one overloaded string. Lines of this shape are accumulated
# while the payload is written and returned AFTER the commit -- the write landed and the caller is
# only being told that one referenced service does not exist. Anything else (a read-only database,
# the empty-payload data-loss guard) means nothing was written at all. Port of the classification
# dev `abb60b1ea` put in the scheduler: on 1.7 the scheduler reads this through HTTP, so the split
# has to happen here, where the string still exists.
_ADVISORY_PREFIX = "Service "
_ADVISORY_SUFFIX = " not found, please check your config"


def _is_advisory_only(err: str) -> bool:
    lines = [line for line in err.splitlines() if line.strip()]
    return bool(lines) and all(line.startswith(_ADVISORY_PREFIX) and line.endswith(_ADVISORY_SUFFIX) for line in lines)


@router.put("/bulk", dependencies=[Depends(guard)])
def bulk_save_custom_configs(req: BulkSaveCustomConfigsRequest) -> JSONResponse:
    """Bulk save custom configs for a given method.

    Replaces all custom configs with the given method tag, or only those of ``services`` when given.
    Used by Autoconf to sync discovered custom configurations.
    """
    db = get_db()
    if err := db.save_custom_configs(
        req.custom_configs,
        req.method,
        changed=req.changed,
        disable_cleanup=req.disable_cleanup,
        allow_empty_manual=req.allow_empty_manual,
        service_ids=req.services,
    ):
        if _is_advisory_only(err):
            # The rows are already committed; this is a report on the write, not a refusal of it.
            return JSONResponse(status_code=200, content={"status": "success", "message": err})
        # A refusal is a 4xx, never a 5xx: `base_api_client` discards the body of a 5xx, so a 500
        # here reached the caller as the bare string "API returned 500" with the reason gone.
        return JSONResponse(status_code=400, content={"status": "error", "message": err})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.get("/{service}/{config_type}/{name}", dependencies=[Depends(guard)])
def get_config(
    service: str,
    config_type: Annotated[ConfigType, PathParam(description="Config type")],
    name: str,
    with_data: bool = True,
) -> JSONResponse:
    """Get a specific custom config.

    Args:
        service: Service ID or "global"
        config_type: Config type
        name: Config name
        with_data: Include config content
    """
    db = get_db()
    s_id = None if service in (None, "", "global") else service
    ctype = config_type  # Already normalized by Pydantic
    item = db.get_custom_config(ctype, name, service_id=s_id, with_data=with_data)
    if not item:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Config not found"})
    data = {k: v for k, v in item.items() if k != "data"}
    if with_data:
        data["data"] = _decode_data(item.get("data"))
    data["service"] = data.pop("service_id", None) or "global"
    data["is_draft"] = bool(item.get("is_draft", False))
    return JSONResponse(status_code=200, content={"status": "success", "config": data})


@router.post("", dependencies=[Depends(guard)])
def create_config(req: ConfigCreateRequest, from_ui: bool = Depends(is_ui_caller)) -> JSONResponse:
    """Create a new custom config (method="api", or "ui" when the web UI asks).

    Body:
    - service: optional service id (use "global" or omit for global)
    - type: config type (e.g., http, server_http, modsec, ...)
    - name: config name (^[\\w_-]{1,255}\\Z)
    - data: content as UTF-8 string
    """
    service = req.service
    ctype = req.type
    name = req.name
    data = req.data
    is_draft = req.is_draft
    if not _service_exists(service):
        return JSONResponse(status_code=404, content={"status": "error", "message": "Service not found"})

    error = get_db().upsert_custom_config(
        ctype,
        name,
        {"service_id": service, "type": ctype, "name": name, "data": data, "method": recorded_method(req.method, from_ui), "is_draft": is_draft},
        service_id=service,
        new=True,
    )
    if error:
        code = LOCK_REFUSAL_STATUS if is_lock_refusal(error) else 400 if ("already exists" in error or "read-only" in error) else 500
        return JSONResponse(status_code=code, content={"status": "error", "message": error})
    return JSONResponse(status_code=201, content={"status": "success"})


@router.patch("/{service}/{config_type}/{name}", dependencies=[Depends(guard)])
def update_config(
    service: str,
    config_type: Annotated[ConfigType, PathParam(description="Config type")],
    name: str,
    req: ConfigUpdateRequest,
    request: Request,
) -> JSONResponse:
    """Update or move a custom config. Only configs managed by method "api"/"ui" or template-derived ones can be edited via API."""
    s_orig = None if service in (None, "", "global") else service
    ctype_orig = config_type  # Already normalized by Pydantic
    name_orig = name

    db = get_db()
    current = db.get_custom_config(ctype_orig, name_orig, service_id=s_orig, with_data=True)
    if not current:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Config not found"})
    # Enforce ownership similar to UI: allow editing only if current method is "api" or "ui", or template-derived
    if not current.get("template") and current.get("method") not in EDITABLE_METHODS:
        return JSONResponse(status_code=403, content={"status": "error", "message": "Config is not UI/API-managed and cannot be edited"})

    # New values (optional)
    # A body without `service` keeps the current one: None means global, and reading the absent
    # field as global moved every plain content edit out of its service.
    service_new = req.service if "service" in req.model_fields_set else current.get("service_id")
    type_new = req.type if req.type is not None else current.get("type")
    name_new = req.name if req.name is not None else current.get("name")
    data_new = req.data if req.data is not None else _decode_data(current.get("data"))
    is_draft_new = req.is_draft if req.is_draft is not None else current.get("is_draft", False)

    # Disallow renaming (changing the name) for template-derived configs; content edits are allowed
    if current.get("template") and name_new != current.get("name"):
        return JSONResponse(status_code=403, content={"status": "error", "message": "Renaming a template-based custom config is not allowed"})
    _authorize_config_move(request, s_orig, service_new)
    if not _service_exists(service_new):
        return JSONResponse(status_code=404, content={"status": "error", "message": "Service not found"})
    if (
        current.get("type") == type_new
        and current.get("name") == name_new
        and current.get("service_id") == service_new
        and _decode_data(current.get("data")) == data_new
        and bool(current.get("is_draft", False)) == bool(is_draft_new)
    ):
        return JSONResponse(status_code=400, content={"status": "error", "message": "No values were changed"})

    error = db.upsert_custom_config(
        ctype_orig,
        name_orig,
        {
            "service_id": service_new,
            "type": type_new,
            "name": name_new,
            "data": data_new,
            "method": current.get("method", "api"),
            "is_draft": is_draft_new,
        },
        service_id=s_orig,
    )
    if error:
        code = (
            LOCK_REFUSAL_STATUS if is_lock_refusal(error) else 400 if ("read-only" in error or "already exists" in error or "does not exist" in error) else 500
        )
        return JSONResponse(status_code=code, content={"status": "error", "message": error})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.patch("/{service}/{config_type}/{name}/upload", dependencies=[Depends(guard)])
def update_config_upload(
    request: Request,
    service: str,
    config_type: Annotated[ConfigType, PathParam(description="Config type")],
    name: str,
    file: UploadFile = File(...),
    new_service: Optional[str] = Form(None),
    new_type: Annotated[OptionalConfigType, Form(description="New config type")] = None,
    new_name: Optional[str] = Form(None),
    new_is_draft: Optional[bool] = Form(None),
) -> JSONResponse:
    """Update an existing custom config using an uploaded file.

    Optional form fields `new_service`, `new_type`, `new_name` allow moving/renaming.
    """
    # FastAPI 0.161 reads an omitted bool form field as False; omission must preserve the draft.
    if new_is_draft is False and "new_is_draft" not in from_thread.run(request.form):
        new_is_draft = None

    s_orig = None if service in (None, "", "global") else service
    ctype_orig = config_type  # Already normalized by Pydantic
    name_orig = name

    db = get_db()
    current = db.get_custom_config(ctype_orig, name_orig, service_id=s_orig, with_data=True)
    if not current:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Config not found"})
    if not current.get("template") and current.get("method") not in EDITABLE_METHODS:
        return JSONResponse(status_code=403, content={"status": "error", "message": "Config is not UI/API-managed and cannot be edited"})

    # Preserve the current service unless the caller explicitly requests a move.
    s_new = current.get("service_id") if new_service is None else (None if new_service in ("", "global") else new_service)
    _authorize_config_move(request, s_orig, s_new)
    t_new = new_type or current.get("type")  # Already normalized by Pydantic if provided
    n_new = new_name.strip() if isinstance(new_name, str) and new_name else current.get("name")
    if n_new == current.get("name") and not new_name:
        # If no explicit new_name, derive name from uploaded file if different
        filename = file.filename or ""
        derived = _sanitize_name_from_filename(filename)
        # Disallow implicit rename for template-derived configs
        if current.get("template") and derived and derived != n_new:
            return JSONResponse(status_code=403, content={"status": "error", "message": "Renaming a template-based custom config is not allowed"})
        if derived and derived != n_new:
            n_new = derived

    # If explicit new_name is provided and differs, forbid for template-derived configs
    if current.get("template") and new_name and n_new != current.get("name"):
        return JSONResponse(status_code=403, content={"status": "error", "message": "Renaming a template-based custom config is not allowed"})

    err = validate_config_name(n_new)
    if err:
        return JSONResponse(status_code=422, content={"status": "error", "message": err})
    if not _service_exists(s_new):
        return JSONResponse(status_code=404, content={"status": "error", "message": "Service not found"})

    content_bytes = file.file.read()
    try:
        content = content_bytes.decode("utf-8", errors="replace")
    except Exception:
        content = ""

    if (
        current.get("type") == t_new
        and current.get("name") == n_new
        and current.get("service_id") == s_new
        and _decode_data(current.get("data")) == content
        and (new_is_draft is None or bool(current.get("is_draft", False)) == bool(new_is_draft))
    ):
        return JSONResponse(status_code=400, content={"status": "error", "message": "No values were changed"})

    error = db.upsert_custom_config(
        ctype_orig,
        name_orig,
        {
            "service_id": s_new,
            "type": t_new,
            "name": n_new,
            "data": content,
            "method": current.get("method", "api"),
            "is_draft": bool(new_is_draft) if new_is_draft is not None else current.get("is_draft", False),
        },
        service_id=s_orig,
    )
    if error:
        code = (
            LOCK_REFUSAL_STATUS if is_lock_refusal(error) else 400 if ("read-only" in error or "already exists" in error or "does not exist" in error) else 500
        )
        return JSONResponse(status_code=code, content={"status": "error", "message": error})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.delete("", dependencies=[Depends(guard)])
def delete_configs(req: ConfigsDeleteRequest) -> JSONResponse:
    """Delete multiple UI/API-managed custom configs.

    Body example:
    {"configs": [{"service": "global", "type": "http", "name": "my_snippet"}, ...]}
    Only configs with method in {"api", "ui"} will be deleted; others are ignored.
    """
    configs = req.configs

    # Build a set of keys to delete
    to_del = {(it.service, it.type, it.name) for it in configs}

    if not to_del:
        return JSONResponse(status_code=422, content={"status": "error", "message": "No valid configs to delete"})

    db = get_db()
    error, deleted_keys, protected_keys = db.delete_custom_configs(to_del)
    missing_keys = to_del - deleted_keys - protected_keys
    skipped_keys = protected_keys | missing_keys
    deleted = [
        f"{service_id or 'global'}/{config_type}/{name}"
        for service_id, config_type, name in sorted(deleted_keys, key=lambda key: (key[0] or "", key[1], key[2]))
    ]
    skipped = [
        f"{service_id or 'global'}/{config_type}/{name}"
        for service_id, config_type, name in sorted(skipped_keys, key=lambda key: (key[0] or "", key[1], key[2]))
    ]

    if error:
        return JSONResponse(status_code=500, content={"status": "error", "message": error, "skipped": skipped})

    if not deleted:
        return JSONResponse(status_code=404, content={"status": "error", "message": "No deletable UI/API configs found among selection", "skipped": skipped})

    content: Dict[str, Any] = {"status": "success", "deleted": deleted}
    if skipped:
        content["skipped"] = skipped
    return JSONResponse(status_code=200, content=content)


@router.delete("/{service}/{config_type}/{name}", dependencies=[Depends(guard)])
def delete_config(
    service: str,
    config_type: Annotated[ConfigType, PathParam(description="Config type")],
    name: str,
) -> JSONResponse:
    """Delete a single UI/API-managed custom config."""
    s_id = None if service in (None, "", "global") else service
    # config_type is already normalized by Pydantic
    if err := validate_config_name(name.strip()):
        return JSONResponse(status_code=422, content={"status": "error", "message": err})
    return delete_configs(ConfigsDeleteRequest(configs=[ConfigKey(service=s_id or "global", type=config_type, name=name)]))
