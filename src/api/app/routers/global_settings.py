from typing import Dict

from fastapi import APIRouter, Depends, Request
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
from ..schemas import GlobalSettingsUpdate

config_router = APIRouter(prefix="/global_config", tags=["global_settings"])
router = APIRouter(prefix="/global_settings", tags=["global_settings"])


@config_router.get("", dependencies=[Depends(guard)])
@router.get("", dependencies=[Depends(guard)])
def read_global_settings(request: Request, full: bool = False, methods: bool = False) -> JSONResponse:
    """Read the current global settings.

    Secret settings are masked unless the caller may also update the global config.

    Args:
        full: Include all settings, even those with default values
        methods: Include method metadata for each setting
    """
    db = get_db()
    if full:
        conf = db.get_config(global_only=True, methods=methods)
    else:
        conf = reportable_config(db.get_config(global_only=True, methods=True), methods=methods)
    if not caller_may_write(request, "global_config", "global_config_update"):
        conf = redact_secret_settings(conf, secret_setting_ids(db))
    return JSONResponse(status_code=200, content={"status": "success", "settings": conf})


@config_router.patch("", dependencies=[Depends(guard)])
@router.patch("", dependencies=[Depends(guard)])
def update_global_settings(payload: GlobalSettingsUpdate) -> JSONResponse:
    """Update global settings.

    Args:
        payload: JSON object with setting key-value pairs to update
    """
    # Normalize values to strings (DB expects strings for settings)
    to_set: Dict[str, str] = {}
    for k, v in payload.root.items():
        to_set[str(k)] = "" if v is None else str(v)

    # What a read-only client saw must never be stored back as a credential.
    masked = masked_setting_keys(to_set, get_db())
    if masked:
        return JSONResponse(
            status_code=400,
            content={
                "status": "error",
                "message": f"The value {SECRET_PLACEHOLDER} is the placeholder for a hidden secret or credential, not a value: {', '.join(masked)}",
            },
        )

    # `save_config` checks no value: what the UI would refuse must not be stored here either.
    # Like the UI, only what changes is checked: a stored value that fails its regex and is sent back unchanged is not refused.
    db = get_db()
    invalid = invalid_setting_values(db, to_set, current=db.get_config(global_only=True, methods=False))
    if invalid:
        return invalid_values_response(invalid)

    ret = get_db().save_config(to_set, "api", changed=True, skip_service_management=True, partial=True)
    if isinstance(ret, str):
        if "modified by another change" in ret:  # a save holds the config write lock: nothing was saved, the caller can send it again
            return JSONResponse(status_code=409, content={"status": "error", "message": ret})
        code = 400 if ret and ("read-only" in ret or "already exists" in ret or "doesn't exist" in ret) else (200 if ret == "" else 500)
        status = "success" if code == 200 else "error"
        return JSONResponse(status_code=code, content={"status": status, "message": ret} if status == "error" else {"status": status})
    # Success: return list of plugins impacted (may be empty set)
    return JSONResponse(status_code=200, content={"status": "success"})
