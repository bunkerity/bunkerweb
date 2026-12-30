from base64 import b64decode, b64encode
from binascii import Error as BinasciiError
from io import BytesIO
from json import JSONDecodeError, loads as json_loads
from os import sep
from pathlib import Path
from re import compile as re_compile
from shutil import rmtree
from tarfile import TarFile, open as tar_open
from tempfile import mkdtemp
from typing import Any, Dict, List, Optional
from zipfile import ZipFile, BadZipFile

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse

from ..auth.guard import guard
from .lock_refusal import LOCK_REFUSAL_STATUS, is_lock_refusal
from ..schemas import PluginEnabledRequest, UpdateExternalPluginsRequest
from ..utils import get_db

from common_utils import bytes_hash, create_plugin_tar_gz, is_reserved_plugin_checksum, plugin_icon_content_type, read_local_plugin_icon, read_plugin_icon  # type: ignore

router = APIRouter(prefix="/plugins", tags=["plugins"])

# `\Z`, not `$`: this one guards a PATH-supplied `plugin_id` on four endpoints, so a trailing
# newline is attacker-influenced input reaching a filesystem path, not a form typo. The ".bw-"
# prefix is the instance-side swap's own bookkeeping namespace (`pushswap.RESERVED_PREFIX`): an
# entry carrying it is exempt from the stale-entry sweep, so a plugin named that way survives its
# own deletion.
_PLUGIN_ID_RX = re_compile(r"^(?!\.bw-)[\w.-]{4,64}\Z")
_RECOGNIZED_TYPES = {"all", "external", "ui", "pro"}

TMP_UI_ROOT = Path(sep, "var", "tmp", "bunkerweb", "ui")
# Core plugins ship their icon in-dir; the API container carries the core plugin tree here
# (see src/api/Dockerfile `COPY src/common/core core`).
CORE_PLUGINS_ROOT = Path(sep, "usr", "share", "bunkerweb", "core")


def _icon_response_headers(name: str) -> Dict[str, str]:
    """Response headers for a served plugin icon. The bytes are attacker-controlled for
    external/pro plugins, so on top of ``<img src>``-only intended usage we neutralize direct
    navigation: ``default-src 'none'; sandbox`` stops any script embedded in an SVG from
    executing when the endpoint URL is opened in a browser tab (CSP response headers never
    affect the page that embeds the image), ``nosniff`` blocks MIME confusion, and the filename
    is quoted. There is no path-traversal surface — ``name`` is one of the fixed allowlist."""
    return {
        "Content-Disposition": f'inline; filename="{name}"',
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }


def _safe_member_path(root: Path, member_name: str) -> Optional[Path]:
    try:
        # Prevent absolute paths and path traversal
        if member_name.startswith("/"):
            return None
        target = (root / member_name).resolve()
        if not target.is_relative_to(root.resolve()):
            return None
        return target
    except Exception:
        return None


def _extract_plugin_from_tar(tar: TarFile, root_dir: str, dest: Path) -> None:
    for member in tar.getmembers():
        # Filter only entries under the plugin root dir
        name = member.name
        if root_dir:
            if not name.startswith(root_dir + "/") and name != root_dir:
                continue
            rel = name[len(root_dir) + 1 :] if name != root_dir else ""  # noqa: E203
        else:
            rel = name
        if rel == "":
            continue
        target = _safe_member_path(dest, rel)
        if target is None:
            continue
        if member.isdir():
            target.mkdir(parents=True, exist_ok=True)
        elif member.isfile() or member.isreg():
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as src:  # type: ignore[arg-type]
                if src is None:
                    continue
                target.write_bytes(src.read())


def _extract_plugin_from_zip(zipf: ZipFile, root_dir: str, dest: Path) -> None:
    for name in zipf.namelist():
        if root_dir:
            if not name.startswith(root_dir + "/") and name != root_dir:
                continue
            rel = name[len(root_dir) + 1 :] if name != root_dir else ""  # noqa: E203
        else:
            rel = name
        if not rel or rel.endswith("/"):
            # Directory
            d = _safe_member_path(dest, rel)
            if d is not None:
                d.mkdir(parents=True, exist_ok=True)
            continue
        target = _safe_member_path(dest, rel)
        if target is None:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipf.open(name) as src:
            target.write_bytes(src.read())


def _find_plugin_roots_in_zip(zipf: ZipFile) -> List[str]:
    roots: List[str] = []
    for n in zipf.namelist():
        if n.endswith("plugin.json"):
            parent = str(Path(n).parent)
            roots.append(parent)
    return [r if r != "." else "" for r in roots]


@router.put("/external", dependencies=[Depends(guard)])
def update_external_plugins(payload: UpdateExternalPluginsRequest, request: Request) -> JSONResponse:
    """Bulk update external/pro plugins in the database.

    Args:
        payload: Plugin list, type, delete_missing flag and the ids delete_missing must spare
    """
    # The API loads a pro plugin's extensions whatever PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL says: `plugin_create` alone never picks that type.
    if payload.plugin_type == "pro" and getattr(request.state, "auth_admin", False) is not True:
        return JSONResponse(status_code=403, content={"status": "error", "message": "Only an admin can write pro plugins"})
    # The removal marker is internal: a caller-supplied checksum may not be the reserved value (the DB layer refuses it too).
    for plugin in payload.plugins:
        if isinstance(plugin, dict) and is_reserved_plugin_checksum(plugin.get("checksum")):
            return JSONResponse(status_code=422, content={"status": "error", "message": f"The checksum of plugin {plugin.get('id', '?')!r} is reserved"})
    # Plugin archive bytes arrive base64-encoded over JSON (the DB layer expects raw bytes).
    for plugin in payload.plugins:
        data = plugin.get("data") if isinstance(plugin, dict) else None
        if isinstance(data, str):
            try:
                plugin["data"] = b64decode(data)
            except (BinasciiError, ValueError):
                return JSONResponse(status_code=422, content={"status": "error", "message": f"Invalid base64 data for plugin {plugin.get('id', '?')!r}"})
    ret = get_db().update_external_plugins(
        payload.plugins, _type=payload.plugin_type, delete_missing=payload.delete_missing, preserve_ids=set(payload.preserve_ids)
    )
    if ret:
        # A refused lock rolled the whole synchronisation back: nothing was written, the same request may be sent again.
        code = LOCK_REFUSAL_STATUS if is_lock_refusal(ret) else 422 if str(ret).startswith("Invalid value in plugin") else 500
        return JSONResponse(status_code=code, content={"status": "error", "message": str(ret)})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.get("", dependencies=[Depends(guard)])
def list_plugins(type: str = "all", with_data: bool = False, only_enabled: bool = False, with_settings: bool = True) -> JSONResponse:  # noqa: A002
    """List plugins of specified type.

    Args:
        type: Plugin type filter ("all", "external", "ui", "pro")
        with_data: Include plugin data/content
        only_enabled: Exclude disabled external/ui/pro plugins (scheduler materialization)
        with_settings: Include each plugin's declared settings schema — 95% of this response.
            Callers that only list plugins (menus, pickers) should turn it off.
    """
    if type not in _RECOGNIZED_TYPES:
        return JSONResponse(status_code=422, content={"status": "error", "message": "Invalid type"})
    plugins = get_db().get_plugins(_type=type, with_data=with_data, only_enabled=only_enabled, with_settings=with_settings)
    if with_data:
        for plugin in plugins:
            if isinstance(plugin.get("data"), bytes):
                plugin["data"] = b64encode(plugin["data"]).decode("ascii")
    return JSONResponse(status_code=200, content={"status": "success", "plugins": plugins})


@router.delete("/{plugin_id}", dependencies=[Depends(guard)])
def delete_plugin(plugin_id: str) -> JSONResponse:
    """Delete a UI plugin.

    Args:
        plugin_id: ID of the plugin to delete
    """
    if not _PLUGIN_ID_RX.match(plugin_id):
        return JSONResponse(status_code=422, content={"status": "error", "message": "Invalid plugin id"})
    err = get_db().delete_plugin(plugin_id, "ui", changes=True)
    if err:
        # 409: a refused lock (retry) or a template the plugin ships that a USE_TEMPLATE still names (clear it first).
        conflict = is_lock_refusal(err) or "still named by a USE_TEMPLATE" in err
        return JSONResponse(status_code=409 if conflict else 404, content={"status": "error", "message": err})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.patch("/{plugin_id}", dependencies=[Depends(guard)])
def set_plugin_enabled(plugin_id: str, payload: PluginEnabledRequest) -> JSONResponse:
    """Enable or disable an external/ui/pro plugin.

    Core plugins are structurally required (baked into the image, listed in order.json)
    and cannot be toggled — the DB layer refuses them and the endpoint maps that refusal
    to 422. A missing plugin maps to 404.

    Args:
        plugin_id: ID of the plugin to toggle
        payload: ``{"enabled": bool}``
    """
    if not _PLUGIN_ID_RX.match(plugin_id):
        return JSONResponse(status_code=422, content={"status": "error", "message": "Invalid plugin id"})
    err = get_db().set_plugin_enabled(plugin_id, payload.enabled)
    if err:
        if "not found" in err.lower():
            return JSONResponse(status_code=404, content={"status": "error", "message": err})
        if "core plugin" in err.lower():
            return JSONResponse(status_code=422, content={"status": "error", "message": err})
        return JSONResponse(status_code=500, content={"status": "error", "message": err})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.get("/{plugin_id}/page", dependencies=[Depends(guard)], response_model=None)
def get_plugin_page(plugin_id: str):
    """Get plugin UI page data (tar.gz blob).

    Args:
        plugin_id: ID of the plugin
    """
    if not _PLUGIN_ID_RX.match(plugin_id):
        return JSONResponse(status_code=422, content={"status": "error", "message": "Invalid plugin id"})
    page = get_db().get_plugin_page(plugin_id)
    if not page:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Plugin page not found"})
    from fastapi.responses import Response

    return Response(content=page, media_type="application/gzip")


@router.get("/{plugin_id}/icon", dependencies=[Depends(guard)], response_model=None)
def get_plugin_icon(plugin_id: str):
    """Serve a plugin's shipped icon file (allowlisted root-level icon.svg/png or logo.svg/png).

    Only plugins whose stored icon is an ``@file/<name>`` marker have a servable file; anything
    else (a ``*.svg`` static-asset name, a boxicon class, or absent) returns 404. Two source
    branches, chosen by the plugin ``type`` the DB returns:

    - **core** — the icon ships inside the plugin's on-disk directory (no data blob), so the file
      is read straight from ``CORE_PLUGINS_ROOT/<plugin_id>/<name>`` via ``read_local_plugin_icon``;
    - **external/ui/pro** — the icon lives in the plugin archive, so it is extracted from the
      stored ``data`` blob via ``read_plugin_icon``.

    Every response carries the three neutralizing headers from ``_icon_response_headers`` —
    ``Content-Security-Policy: default-src 'none'; sandbox`` (kills any script in an SVG opened by
    direct navigation), ``Content-Disposition: inline; filename="<name>"`` (quoted), and
    ``X-Content-Type-Options: nosniff`` — with the correct image Content-Type. The fixed 4-name
    allowlist (root only) means there is no path-traversal surface. Files over 512KB return 413.

    Args:
        plugin_id: ID of the plugin
    """
    if not _PLUGIN_ID_RX.match(plugin_id):
        return JSONResponse(status_code=422, content={"status": "error", "message": "Invalid plugin id"})
    row = get_db().get_plugin_icon(plugin_id)
    if row is None:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Plugin not found"})
    plugin_type, icon, data = row
    if not (isinstance(icon, str) and icon.startswith("@file/")):
        return JSONResponse(status_code=404, content={"status": "error", "message": "Plugin has no shipped icon"})
    name = icon[len("@file/") :]  # noqa: E203
    if plugin_type == "core":
        result = read_local_plugin_icon(CORE_PLUGINS_ROOT / plugin_id, name)
    elif isinstance(data, (bytes, bytearray)):
        result = read_plugin_icon(bytes(data), name)
    else:
        result = None
    if result is None:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Plugin icon not found"})
    payload, oversized = result
    if oversized:
        return JSONResponse(status_code=413, content={"status": "error", "message": "Plugin icon exceeds the 512KB limit"})
    from fastapi.responses import Response

    return Response(content=payload, media_type=plugin_icon_content_type(name), headers=_icon_response_headers(name))


def _replace_refusal(pid: str, existing: Dict[str, Dict[str, Any]], replace: bool, done: List[str]) -> Optional[str]:
    """Why an archive's plugin id may not be written, or None when it may.

    Without ``replace`` any existing id is refused. With it, only a ``ui`` row installed by the
    ``ui`` method may be overwritten: that is what an upload or a catalogue install writes. Core,
    pro, external and scheduler rows are refused HERE because the DB layer would skip them
    silently (``_uep_sync_plugin_row``) and this router would then report the id as written. An id
    already written by this same request is refused either way.
    """
    row = existing.get(pid)
    if pid in done or (row is not None and not replace):
        return f"Plugin {pid} already exists"
    if row is not None and not row.get("type") == row.get("method") == "ui":
        return f"Plugin {pid} is a {row.get('type')} plugin installed by {row.get('method')} and cannot be replaced"
    return None


def _new_scratch(scratches: List[Path]) -> Path:
    """A fresh 0700 directory under ``TMP_UI_ROOT``, recorded in ``scratches`` so the caller removes it on every exit path."""
    TMP_UI_ROOT.mkdir(parents=True, exist_ok=True)
    scratch = Path(mkdtemp(dir=TMP_UI_ROOT, prefix=".bw-api-"))
    scratches.append(scratch)
    return scratch


@router.post("/upload", dependencies=[Depends(guard)])
def upload_plugins(files: List[UploadFile] = File(...), method: str = Form("ui"), replace: bool = Form(False)) -> JSONResponse:
    """Upload and install UI plugins from archive files.

    Supports .zip, .tar.gz, .tar.xz formats. Each archive may contain
    multiple plugins if they have separate plugin.json files.

    Args:
        files: Archive files containing plugins
        method: Installation method (currently only "ui" supported)
        replace: Overwrite an existing plugin of the same id. Only a ``ui`` plugin installed by
            the ``ui`` method (an upload or a catalogue install) can be replaced; any other
            existing id answers 409. The DB prunes the settings the new plugin.json no longer
            declares, together with their values. This is how the catalogue updates a plugin.
    """
    scratches: List[Path] = []
    try:
        return _upload_plugins(files, method, replace, scratches)
    finally:
        for scratch in scratches:
            rmtree(scratch, ignore_errors=True)


def _upload_plugins(files: List[UploadFile], method: str, replace: bool, scratches: List[Path]) -> JSONResponse:
    """Body of ``upload_plugins``; every scratch directory it creates is appended to ``scratches`` for the caller to remove."""
    if method != "ui":
        return JSONResponse(status_code=422, content={"status": "error", "message": "Only method=ui is supported"})

    db = get_db()
    created: List[str] = []
    errors: List[Dict[str, str]] = []

    # Build the set of existing plugin ids to avoid collisions. EVERY type, not just `ui`:
    # `Plugins.id` is the primary key, so a core, external, pro or scheduler-installed plugin
    # occupies the id just as much as a UI one does. Scoped to `ui`, this check let a colliding
    # archive through to `update_external_plugins`, which SKIPS it in `_uep_sync_plugin_row`
    # (method mismatch, or `db_plugin.type` not in external/ui/pro) and still returns "" -- so
    # the id landed in `created` and the API answered success for a plugin it never installed.
    try:
        existing = {p.get("id"): p for p in db.get_plugins(_type="all", with_data=False, with_settings=False)}
    except Exception:
        return JSONResponse(status_code=500, content={"status": "error", "message": "Could not read plugin inventory"})
    # id -> checksum written, for the ids this request replaced (confirmed at the end).
    replaced: Dict[str, str] = {}
    refused = 0

    for up in files:
        try:
            filename = up.filename or ""
            lower = filename.lower()
            data = up.file.read()
            if not lower.endswith((".zip", ".tar.gz", ".tar.xz")):
                errors.append({"file": filename, "error": "Unsupported archive format"})
                continue

            # Parse archive and find plugin roots
            plugin_roots: List[str] = []
            is_zip = lower.endswith(".zip")
            if is_zip:
                try:
                    with ZipFile(BytesIO(data)) as zipf:
                        plugin_roots = _find_plugin_roots_in_zip(zipf)
                        if not plugin_roots:
                            errors.append({"file": filename, "error": "plugin.json not found"})
                            continue
                        # Process each plugin root found
                        for root in plugin_roots:
                            # Load plugin.json
                            pj_path = f"{root + '/' if root else ''}plugin.json"
                            try:
                                meta = json_loads(zipf.read(pj_path).decode("utf-8"))
                            except KeyError:
                                errors.append({"file": filename, "error": "Invalid plugin.json location"})
                                continue
                            except JSONDecodeError as e:
                                errors.append({"file": filename, "error": f"Invalid plugin.json: {e}"})
                                continue

                            pid = str(meta.get("id", ""))
                            if not _PLUGIN_ID_RX.match(pid):
                                errors.append({"file": filename, "error": f"Invalid plugin id '{pid}'"})
                                continue
                            refusal = _replace_refusal(pid, existing, replace, created)
                            if refusal:
                                refused += "cannot be replaced" in refusal
                                errors.append({"file": filename, "error": refusal})
                                continue

                            # Extract to a scratch directory of this request alone (0700): two uploads of one id never share it
                            dest = _new_scratch(scratches)
                            _extract_plugin_from_zip(zipf, root, dest)

                            # Package full plugin dir to tar.gz bytes
                            buf = create_plugin_tar_gz(dest, arc_root=pid)
                            blob = buf.getvalue()
                            checksum = bytes_hash(BytesIO(blob), algorithm="sha256")

                            # Compute flags and call DB update
                            page = dest.joinpath("ui").is_dir()
                            plugin_item = meta | {"type": "ui", "page": page, "method": "ui", "data": blob, "checksum": checksum}
                            err = db.update_external_plugins([plugin_item], _type="ui", delete_missing=False)
                            if err:
                                errors.append({"file": filename, "error": err})
                            else:
                                if pid in existing:
                                    replaced[pid] = checksum
                                created.append(pid)
                except BadZipFile:
                    errors.append({"file": filename, "error": "Invalid zip archive"})
                continue

            # Tar formats
            try:
                with tar_open(fileobj=BytesIO(data)) as tarf:
                    # Members keep the prefix they were stored with ("./bundle/plugin.json"), and the root that
                    # selects a plugin's files in `_extract_plugin_from_tar` must carry the same prefix.
                    manifests = []
                    for member in tarf.getmembers():
                        path = Path(member.name)
                        if member.isfile() and path.name == "plugin.json" and not path.is_absolute() and ".." not in path.parts:
                            manifests.append(member)
                    if not manifests:
                        errors.append({"file": filename, "error": "plugin.json not found"})
                        continue
                    for manifest in manifests:
                        root = manifest.name.rpartition("/")[0]
                        try:
                            meta = json_loads(tarf.extractfile(manifest).read().decode("utf-8"))  # type: ignore[union-attr]
                        except JSONDecodeError as e:
                            errors.append({"file": filename, "error": f"Invalid plugin.json: {e}"})
                            continue

                        pid = str(meta.get("id", ""))
                        if not _PLUGIN_ID_RX.match(pid):
                            errors.append({"file": filename, "error": f"Invalid plugin id '{pid}'"})
                            continue
                        refusal = _replace_refusal(pid, existing, replace, created)
                        if refusal:
                            refused += "cannot be replaced" in refusal
                            errors.append({"file": filename, "error": refusal})
                            continue

                        dest = _new_scratch(scratches)
                        _extract_plugin_from_tar(tarf, root, dest)

                        buf = create_plugin_tar_gz(dest, arc_root=pid)
                        blob = buf.getvalue()
                        checksum = bytes_hash(BytesIO(blob), algorithm="sha256")

                        page = dest.joinpath("ui").is_dir()
                        plugin_item = meta | {"type": "ui", "page": page, "method": "ui", "data": blob, "checksum": checksum}
                        err = db.update_external_plugins([plugin_item], _type="ui", delete_missing=False)
                        if err:
                            errors.append({"file": filename, "error": err})
                        else:
                            if pid in existing:
                                replaced[pid] = checksum
                            created.append(pid)
            except Exception as e:
                errors.append({"file": filename, "error": f"Invalid tar archive: {e}"})
                continue
        except Exception as e:
            errors.append({"file": up.filename or "(unknown)", "error": str(e)})

    # `update_external_plugins` returns "" both when it installed the plugin and when it silently
    # skipped it, so `created` is confirmed against the database rather than assumed. The check
    # above already refused every id that existed BEFORE this request, so a `ui` row carrying one
    # of these ids now can only be one this request wrote -- which also closes the window between
    # that check and the write. Same-request-only: an id we did not append is never inspected.
    # A REPLACED id is the exception to "a ui row now carrying it is ours": the row existed before
    # this request, so its presence proves nothing. The stored checksum must be the one we wrote.
    if created:
        try:
            installed = {p.get("id"): p.get("checksum") for p in db.get_plugins(_type="ui", with_data=False, with_settings=False)}
        except Exception:
            installed = None
        if installed is not None:
            skipped = [pid for pid in created if pid not in installed]
            stale = [pid for pid in created if pid in replaced and installed.get(pid) != replaced[pid]]
            if skipped or stale:
                created = [pid for pid in created if pid not in skipped and pid not in stale]
                errors.extend({"file": pid, "error": f"Plugin {pid} was not installed: the id is already taken by another plugin"} for pid in skipped)
                errors.extend({"file": pid, "error": f"Plugin {pid} was not replaced: the stored plugin is not the uploaded one"} for pid in stale)

    if refused and refused == len(errors) and not created:
        status = 409
    else:
        status = 207 if errors and created else (400 if errors and not created else 201)
    body: Dict[str, Any] = {"status": "success" if created and not errors else ("partial" if created else "error")}
    if created:
        body["created"] = sorted(created)
    if errors:
        body["errors"] = errors
    return JSONResponse(status_code=status, content=body)
