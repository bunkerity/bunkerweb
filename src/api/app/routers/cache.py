from contextlib import suppress
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from common_utils import is_sensitive_job_cache_file  # type: ignore

from ..schemas import CacheFilesDeleteRequest, CacheFileKey

from ..auth.guard import guard
from ..utils import get_db

router = APIRouter(prefix="/cache", tags=["cache"])


def _normalize_service(value: Optional[str]) -> Optional[str]:
    if value in (None, "", "global"):
        return None
    return str(value)


def _decode_printable(b: Optional[bytes]) -> tuple[str, bool]:
    if not isinstance(b, (bytes, bytearray)):
        return "", False
    try:
        s = b.decode("utf-8")
    except Exception:
        return "Download file to view content", False
    # Keep simple heuristic: printable if utf-8 decode succeeded and no control chars beyond common whitespace
    if any(ord(ch) < 9 or (13 < ord(ch) < 32) for ch in s):
        return "Download file to view content", False
    return s, True


@router.get("", dependencies=[Depends(guard)])
def list_cache(
    request: Request,
    service: Optional[str] = None,
    plugin: Optional[str] = None,
    job_name: Optional[str] = None,
    with_data: bool = Query(False, description="Include file data inline (text only)"),
) -> JSONResponse:
    """List cache files from job executions.

    Args:
        service: Filter by service ID
        plugin: Filter by plugin ID
        job_name: Filter by job name
        with_data: Include file content (text files only); never for sensitive entries unless the caller is an API admin
    """
    is_admin = getattr(request.state, "auth_admin", False) is True
    items = get_db().get_jobs_cache_files(with_data=with_data, job_name=job_name or "", plugin_id=plugin or "")
    out: List[Dict[str, Any]] = []
    for it in items:
        if service not in (None, "", "global") and it.get("service_id") != service:
            continue
        last_update = it.get("last_update")
        data = {
            "plugin": it.get("plugin_id"),
            "job_name": it.get("job_name"),
            "service": it.get("service_id") or "global",
            "file_name": it.get("file_name"),
            "last_update": last_update.astimezone().isoformat() if isinstance(last_update, datetime) else None,
            "checksum": it.get("checksum"),
        }
        if with_data and (is_admin or not is_sensitive_job_cache_file(it.get("file_name") or "", it.get("plugin_id") or "", it.get("job_name") or "")):
            text, printable = _decode_printable(it.get("data"))
            data["data"] = text
            data["printable"] = printable
        out.append(data)
    return JSONResponse(status_code=200, content={"status": "success", "cache": out})


def _transform_filename(path_token: str) -> str:
    # UI uses a special encoding for folders: prefix "folder:" and replace '_' with '/'. The
    # prefix itself is kept -- `cache_dir` stores `file_name` WITH it included
    # (src/common/utils/jobs.py:609) and the DB lookup matches that column exactly
    # (src/common/db/db_methods/jobs.py:245), so stripping it here made every folder-backed cache
    # file 404. GET callers must send the ENCODED token (`folder:_var_...`), one path segment, no
    # literal '/'; the DELETE body carries the raw stored name, which only survives because no
    # cached folder path contains '_'. `src/ui/app/routes/cache.py:42-43` decodes BEFORE calling the client instead --
    # sends slashes into a `<string:file_name>` client-side call and can never reach this route at
    # all (`{file_name}` is one FastAPI path segment). That caller is still broken; see followup.
    if path_token.startswith("folder:"):
        return path_token.replace("_", "/")
    return path_token


@router.get(
    "/{service}/{plugin_id}/{job_name}/{file_name}",
    dependencies=[Depends(guard)],
    response_model=None,
)
def fetch_cache_file(
    request: Request,
    service: str,
    plugin_id: str,
    job_name: str,
    file_name: str,
    download: bool = False,
) -> Response:
    """Fetch content of a specific cache file.

    Args:
        service: Service ID
        plugin_id: Plugin ID
        job_name: Job name
        file_name: File name
        download: Return as downloadable attachment
    """
    fname = _transform_filename(file_name)
    # Before the DB read, and for absent rows too, so the answer does not reveal which sensitive names exist. Only the
    # Basic admin and API_TOKEN paths set `auth_admin`; an admin-issued Biscuit deliberately does not.
    is_admin = getattr(request.state, "auth_admin", False) is True
    if not is_admin and is_sensitive_job_cache_file(fname, plugin_id, job_name):
        return JSONResponse(status_code=403, content={"status": "error", "message": "Forbidden"})
    data = get_db().get_job_cache_file(job_name, fname, service_id=_normalize_service(service) or "", plugin_id=plugin_id, with_info=True, with_data=True)
    if not data:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Cache file not found"})
    # The lookup follows the database collation, so the row found may carry other spellings than the request (case, trailing
    # spaces): decide again on the stored names, before any byte leaves.
    if not is_admin and is_sensitive_job_cache_file(data["file_name"], data["plugin_id"], data["job_name"]):
        return JSONResponse(status_code=403, content={"status": "error", "message": "Forbidden"})
    # The names the row is stored under, which the Web UI re-checks (its own sensitive-entry gate) before any byte reaches
    # a non-administrator. A caller whose database is a test double may not carry them: the request's spelling stands in.
    stored_plugin = data.get("plugin_id") or plugin_id
    stored_job = data.get("job_name") or job_name
    stored_file = data.get("file_name") or fname
    if download:
        content = data.get("data") if isinstance(data, dict) else data
        if not isinstance(content, (bytes, bytearray)):
            content = b""
        headers = {
            "Content-Disposition": f'attachment; filename="{quote(fname, safe="")}"',
            "X-BW-Cache-Plugin": quote(stored_plugin, safe=""),
            "X-BW-Cache-Job": quote(stored_job, safe=""),
            "X-BW-Cache-File": quote(stored_file, safe=""),
        }
        return Response(status_code=200, content=content, media_type="application/octet-stream", headers=headers)
    # Return printable content only
    content = data.get("data") if isinstance(data, dict) else data
    text, printable = _decode_printable(content)
    last_update = data.get("last_update") if isinstance(data, dict) else None
    return JSONResponse(
        status_code=200,
        content={
            "status": "success",
            "file": {
                "plugin": stored_plugin,
                "job_name": stored_job,
                "service": service or "global",
                "file_name": stored_file,
                "last_update": (datetime.fromtimestamp(last_update).astimezone().isoformat() if isinstance(last_update, (int, float)) else None),
                "checksum": (data.get("checksum") if isinstance(data, dict) else None),
                "data": text,
                "printable": printable,
            },
        },
    )


@router.delete("", dependencies=[Depends(guard)])
def delete_cache_files(payload: CacheFilesDeleteRequest, request: Request) -> JSONResponse:
    """Delete multiple cache files.

    Args:
        payload: Request containing list of cache files to delete, and whether sensitive entries may go too
    """
    items = payload.cache_files
    # Same callers as the sensitive read (Basic admin and API_TOKEN, never a Biscuit), and only when they ask for it.
    allow_sensitive = payload.include_sensitive and getattr(request.state, "auth_admin", False) is True

    db = get_db()
    deleted = 0
    errors: List[str] = []
    changed_plugins: set[str] = set()
    for it in items:
        fname = _transform_filename(it.fileName)
        job = it.jobName
        svc = _normalize_service(it.service)
        plug = it.plugin
        if not fname or not job:
            continue
        # The requested name first, so an absent sensitive name answers like a stored one; the database method then
        # decides on the stored rows.
        if not allow_sensitive and is_sensitive_job_cache_file(fname, plug, job):
            errors.append(f"{fname}: restricted to administrators")
            continue
        err = db.delete_job_cache(fname, job_name=job, service_id=svc, allow_sensitive=allow_sensitive)
        if err:
            errors.append(f"{fname}: {err}")
        else:
            changed_plugins.add(plug)
            deleted += 1

    # Notify scheduler to apply changes for affected plugins
    with suppress(Exception):
        db.checked_changes(changes=["config"], plugins_changes=list(changed_plugins), value=True)

    status_code = 207 if errors and deleted else (400 if errors and not deleted else 200)
    body: Dict[str, Any] = {"status": "success" if deleted and not errors else ("partial" if deleted else "error")}
    body["deleted"] = deleted
    if errors:
        body["errors"] = errors
    return JSONResponse(status_code=status_code, content=body)


@router.delete("/{service}/{plugin_id}/{job_name}/{file_name}", dependencies=[Depends(guard)])
def delete_cache_file(request: Request, service: str, plugin_id: str, job_name: str, file_name: str, include_sensitive: bool = False) -> JSONResponse:
    """Delete a specific cache file.

    Args:
        service: Service ID
        plugin_id: Plugin ID
        job_name: Job name
        file_name: File name
        include_sensitive: Delete it even if it is a sensitive entry (Basic API admin or API_TOKEN only)
    """
    req = CacheFilesDeleteRequest(
        cache_files=[CacheFileKey(service=service, plugin=plugin_id, jobName=job_name, fileName=file_name)], include_sensitive=include_sensitive
    )
    return delete_cache_files(req, request)
