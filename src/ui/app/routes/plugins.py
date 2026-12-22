from contextlib import ExitStack, suppress
from html import escape
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
from json import JSONDecodeError, loads as json_loads
from os import listdir
from os.path import basename, dirname, join, sep
from pathlib import Path
from re import compile as re_compile
from shutil import move, rmtree
from sys import modules as sys_modules, path as sys_path
from tarfile import CompressionError, HeaderError, ReadError, TarError, open as tar_open
from tempfile import TemporaryDirectory
from time import time
from typing import List, Optional, Tuple, Union
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from flask import Blueprint, Response, current_app, g, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from jinja2 import Environment, FileSystemLoader, select_autoescape
from werkzeug.routing import BuildError
from werkzeug.utils import secure_filename

from requests.exceptions import RequestException

from common_utils import bytes_hash, create_plugin_tar_gz, safe_tar_extractall, safe_zip_extractall  # type: ignore

from app.dependencies import (
    API_CLIENT,
    CORE_PLUGINS_PATH,
    BW_CONFIG,
    BW_INSTANCES_UTILS,
    DATA,
    DB,
    EXTERNAL_PLUGINS_PATH,
    PLUGIN_API,
    PRO_PLUGINS_PATH,
)
from app.api_client import ApiClientError, ApiUnavailableError
from app.i18n import translated
from app.models.plugin_catalog import (
    SOURCES,
    build_catalog_view,
    catalog_enabled,
    collides_with_installed,
    fetch_archive,
    find_item,
    is_stale,
    item_compatible,
    read_cached,
    repack_plugin,
    replaceable,
    verify_digest,
)
from app.utils import LOGGER, PLUGIN_NAME_RX, TMP_DIR, get_activation_map, is_plugin_active

from app.routes.utils import flash_from_task, PLUGIN_KEYS, error_message, handle_error, verify_data_in_form, wait_applying, submit_config_task

plugins = Blueprint("plugins", __name__)

# An owner folder is the sha256 hex of "<login>:<session id>" (`_pending_upload_dir`).
PENDING_OWNER_RX = re_compile(r"[0-9a-f]{64}")
PENDING_UPLOAD_TTL = 24 * 3600

# Only a master USE_* toggle may be flipped through /plugins/enable's core path.

# Plugin ids that ship a curated brand icon (static/img/plugins/plugin-<id>.svg AND its
# -white dark variant). Listed once at import time — these are shipped assets, not runtime
# state. The marketplace card renders both <img> variants for ids in this set and falls back
# to the boxicon for everything else, so no card can ever point at a missing file in either
# theme (require both variants below). Kept independent of the DB `icon` field on purpose:
# the card serves these static marks by id, so do NOT collapse this into plugin_data.icon —
# that would reintroduce the missing-file / broken-image risk this existence check prevents.
_ICON_DIR = Path(__file__).resolve().parent.parent / "static" / "img" / "plugins"
_ICON_LIGHT = {p.stem.removeprefix("plugin-") for p in _ICON_DIR.glob("plugin-*.svg") if not p.stem.endswith("-white")}
_ICON_DARK = {p.stem.removeprefix("plugin-").removesuffix("-white") for p in _ICON_DIR.glob("plugin-*-white.svg")}
CUSTOM_PLUGIN_ICONS = frozenset(_ICON_LIGHT & _ICON_DARK)
# Every static icon filename actually on disk, so the field-first template can serve a plugin.json
# ``icon`` that names a bare ``*.svg`` static asset only when the file exists (no broken <img>),
# and otherwise fall back to a boxicon. Existence-checked at import for the same reason as above.
STATIC_PLUGIN_ICONS = frozenset(p.name for p in _ICON_DIR.glob("*.svg"))


@plugins.route("/plugins", methods=["GET"])
@login_required
def plugins_page():
    # `plugins`/`config` come from the global before_request context; pass the manifest-driven
    # activation map the marketplace grid needs to tell a locked "always on" core plugin from one
    # whose state it merely reports. Since S5 the grid writes no activation at all -- a core card
    # shows Active/Inactive and links to the global compose shelf, which owns that write for both
    # pages -- so no per-plugin toggle key is computed here any more.

    return render_template(
        "plugins.html",
        plugin_activations=get_activation_map(),
        custom_icons=CUSTOM_PLUGIN_ICONS,
        static_icons=STATIC_PLUGIN_ICONS,
        **catalog_context("plugins"),
    )


def catalog_context(kind: str) -> dict:
    """Gather what `build_catalog_view` needs and hand it over.

    The two I/O calls are best-effort: a catalogue section is never worth failing a page over, so
    an unreachable API degrades to "nothing installed / unknown version". For plugins that marks
    every item incompatible rather than installable, because the version gate fails closed on an
    unparseable version. The install routes make both calls again and refuse outright when they
    fail -- fail-soft to render, fail-closed to act.
    """
    installed = ()
    bw_version = "unknown"
    with suppress(Exception):
        installed = BW_CONFIG.get_plugins(with_settings=False) if kind == "plugins" else API_CLIENT.get_templates()
    with suppress(Exception):
        bw_version = API_CLIENT.get_metadata().get("version", "unknown")
    view = build_catalog_view(kind, DATA.get("PLUGIN_CATALOG"), installed, bw_version)
    # The update preview needs the installed settings, which are 95% of the plugin payload, so
    # they are fetched only when some card actually offers an update. On failure the preview
    # stays unknown and the card offers no Update button.
    if kind == "plugins" and any(item.get("state") == "update" for item in view["catalog_items"]):
        with suppress(Exception):
            view = build_catalog_view(kind, DATA.get("PLUGIN_CATALOG"), BW_CONFIG.get_plugins(), bw_version)
    return view


# Same three neutralizing headers the API sets on an icon response: the bytes are
# attacker-controlled for external/pro plugins, so on top of <img src>-only intended usage we
# stop any script in an SVG from executing on direct navigation (CSP default-src 'none'; sandbox),
# block MIME confusion (nosniff), and quote the filename. Serving name is fixed to icon.<ext>.
def _icon_response_headers(content_type: str) -> dict:
    ext = "png" if content_type == "image/png" else "svg"
    return {
        "Content-Type": content_type,
        "Content-Disposition": f'inline; filename="icon.{ext}"',
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cache-Control": "private, max-age=3600",
    }


@plugins.route("/plugins/<string:plugin>/icon", methods=["GET"])
@login_required
def plugin_icon(plugin: str):
    """Proxy a plugin's shipped icon from the API (browsers can't authenticate to the API).

    The marketplace card's ``@file/<name>`` icons point here. ``plugin`` is validated against the
    same id regex as every other plugin route (no slashes -> no traversal), the bytes come from
    ``GET /plugins/<id>/icon`` on the API, and the response re-serves them with the same security
    headers plus a short private cache. A missing/unservable icon maps to 404, an unreachable API
    to 502."""
    if not PLUGIN_NAME_RX.match(plugin):
        return Response("Invalid plugin id", 404)
    try:
        content, content_type = API_CLIENT.get_plugin_icon(plugin)
    except ApiClientError as e:
        return Response("Plugin icon not found", e.status_code or 404)
    except ApiUnavailableError:
        return Response("Plugin icon unavailable", 502)
    return Response(content, headers=_icon_response_headers(content_type))


@plugins.route("/plugins/delete", methods=["POST"])
@login_required
def delete_plugin():
    if API_CLIENT.readonly:
        return Response(translated("flash.database_read_only_mode") or "Database is in read-only mode", 403)

    if not current_user.admin:
        return Response(translated("plugins.flash.plugin_management_restricted_administrators") or "Plugin management is restricted to administrators", 403)

    invalid = verify_data_in_form(
        data={"plugins": None},
        err_message=translated("plugins.flash.missing_plugins_parameter_plugins_delete") or "Missing plugins parameter on /plugins/delete.",
        redirect_url="plugins",
        next=True,
    )
    if invalid is not True:
        return invalid
    DATA.load_from_file()

    plugins = request.form["plugins"].split(",")

    def update_plugins(plugins: List[str]):
        wait_applying()

        try:
            deleted_plugins = []
            for plugin in plugins:
                try:
                    API_CLIENT.delete_plugin(plugin)
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.deleted_plugin_successfully", plugin=plugin) or f"Deleted plugin {plugin} successfully",
                            "type": "success",
                        },
                    )
                    deleted_plugins.append(plugin)
                except ApiClientError as e:
                    if "not found" in e.message.lower() or "does not exist" in e.message.lower():
                        message = translated("plugins.flash.plugin_not_found", plugin=plugin) or f"Plugin with id {plugin} not found"
                    else:
                        message = (
                            translated("plugins.flash.couldn_t_delete_plugin_in_database", plugin=plugin, message=e.message)
                            or f"Couldn't delete plugin {plugin} in database: {e.message}"
                        )
                    flash_from_task(DATA, {"content": message, "type": "error"})
                except ApiUnavailableError as e:
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.couldn_t_delete_plugin", plugin=plugin, message=e.message)
                            or f"Couldn't delete plugin {plugin}: {e.message}",
                            "type": "error",
                        },
                    )

            if deleted_plugins:
                with suppress(ApiClientError, ApiUnavailableError):
                    API_CLIENT.checked_changes(["config"], plugins_changes=deleted_plugins.copy(), value=True)
        finally:
            # Always clear the loading-page flag, even if something above raised unexpectedly.
            # submit_config_task restores this flag if another queued task remains.
            DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time()})

    submit_config_task(update_plugins, plugins)

    return redirect(
        url_for(
            "loading",
            next=url_for("plugins.plugins_page"),
            message=translated("loading.plugins.delete_other" if len(plugins) > 1 else "loading.plugins.delete_one", plugins=", ".join(plugins))
            or f"Deleting plugins: {', '.join(plugins)}",
        )
    )


@plugins.route("/plugins/enable", methods=["POST"])
@login_required
def enable_plugin():
    if API_CLIENT.readonly:
        return Response(translated("flash.database_read_only_mode") or "Database is in read-only mode", 403)

    if not current_user.admin:
        return Response(translated("plugins.flash.plugin_management_restricted_administrators") or "Plugin management is restricted to administrators", 403)

    invalid = verify_data_in_form(
        data={"plugin": None, "enabled": None},
        err_message=translated("plugins.flash.missing_plugin_enabled_parameter_plugins_enable") or "Missing plugin or enabled parameter on /plugins/enable.",
        redirect_url="plugins",
        next=True,
    )
    if invalid is not True:
        return invalid
    DATA.load_from_file()

    plugin = request.form["plugin"]
    enabled = request.form["enabled"].strip().lower() in ("1", "true", "yes", "on")

    # INSTALLED-OR-NOT, and nothing else. This route used to carry a second meaning: for a core
    # plugin (which cannot be DB-toggled at all, structurally) the grid passed a `setting` name
    # and this wrote that plugin's activation value globally -- the same write the compose shelf
    # makes, through a second derivation of "what is the active value". S5 split the two by
    # MEANING: activation belongs to the shelf on both pages, installation belongs here, and the
    # `setting` parameter is gone. That also retires `is_activation_setting`, whose own docstring
    # recorded that it delegated the guard to a manifest nothing verifies owns the keys it
    # declares.
    def toggle_plugin(plugin: str, enabled: bool):
        wait_applying()

        try:
            API_CLIENT.set_plugin_enabled(plugin, enabled)
            with suppress(ApiClientError, ApiUnavailableError):
                API_CLIENT.checked_changes(["config"], plugins_changes=[plugin], value=True)
            if enabled:
                message = translated("plugins.flash.plugin_enabled", plugin=plugin) or f"Plugin {plugin} enabled successfully"
            else:
                message = translated("plugins.flash.plugin_disabled", plugin=plugin) or f"Plugin {plugin} disabled successfully"
            flash_from_task(
                DATA,
                {
                    "content": message,
                    "type": "success",
                },
            )
        except (ApiClientError, ApiUnavailableError) as e:
            flash_from_task(
                DATA,
                {
                    "content": translated("plugins.flash.couldn_t_update_plugin", plugin=plugin, message=e.message)
                    or f"Couldn't update plugin {plugin}: {e.message}",
                    "type": "error",
                },
            )
        except Exception as e:
            # Keep the plugin-specific error; submit_config_task handles uncaught failures.
            LOGGER.exception(f"Failed to toggle plugin {plugin!r}")
            flash_from_task(
                DATA,
                {
                    "content": translated("plugins.flash.couldn_t_update_plugin_2", plugin=plugin, e=e) or f"Couldn't update plugin {plugin}: {e}",
                    "type": "error",
                },
            )
        finally:
            DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time()})

    submit_config_task(toggle_plugin, plugin, enabled)

    return redirect(
        url_for(
            "loading",
            next=url_for("plugins.plugins_page"),
            message=translated("loading.plugins.enable" if enabled else "loading.plugins.disable", plugin=plugin)
            or f"{'Enabling' if enabled else 'Disabling'} plugin: {plugin}",
        )
    )


def get_plugin_path(plugin_id: str) -> Optional[Path]:
    """
    Find the filesystem path for a plugin given its ID.
    First checks in pro plugins path, then in external plugins path.

    Args:
        plugin_id: The plugin ID to search for

    Returns:
        Path object if found, None otherwise
    """
    # Look in pro plugins first (higher priority)
    pro_path = PRO_PLUGINS_PATH / plugin_id
    if (pro_path / "ui").exists():
        return pro_path

    # Then look in external plugins
    ext_path = EXTERNAL_PLUGINS_PATH / plugin_id
    if (ext_path / "ui").exists():
        return ext_path

    # And finally in core plugins
    core_path = CORE_PLUGINS_PATH / plugin_id
    if (core_path / "ui").exists():
        return core_path

    # Plugin not found in filesystem
    return None


def run_action(plugin: str, function_name: str = "", *, tmp_dir: Optional[Path] = None) -> Union[dict, Response]:
    message = ""

    # Try to load from filesystem first if tmp_dir is not provided
    if not tmp_dir:
        plugin_path = get_plugin_path(plugin)

        if plugin_path and (plugin_path / "ui" / "actions.py").exists():
            # Plugin exists in filesystem
            tmp_dir = plugin_path / "ui"
        else:
            # Fall back to API if not found in filesystem
            try:
                page = API_CLIENT.get_plugin_page(plugin)
            except (ApiClientError, ApiUnavailableError):
                page = None

            if not page:
                return {"status": "ko", "code": 404, "message": "The plugin does not have a page"}

            # The scratch directory belongs to this call alone and goes away with it.
            with TemporaryDirectory(dir=TMP_DIR) as scratch:
                try:
                    with tar_open(fileobj=BytesIO(page), mode="r:gz") as tar:
                        # Validate all members before extracting any
                        scratch_resolved = Path(scratch).resolve()
                        for member in tar.getmembers():
                            if member.name.startswith("/") or ".." in Path(member.name).parts:
                                return {"status": "ko", "code": 400, "message": "Invalid file path"}
                            if not Path(scratch, member.name).resolve().is_relative_to(scratch_resolved):
                                return {"status": "ko", "code": 400, "message": "Invalid file path"}

                        safe_tar_extractall(tar, scratch)
                except BaseException as e:
                    LOGGER.error(f"An error occurred while extracting the plugin: {e}")
                    return {"status": "ko", "code": 500, "message": "An error occurred while extracting the plugin, see logs for more details"}
                return run_action(plugin, function_name, tmp_dir=Path(scratch, "ui"))

    action_file = tmp_dir.joinpath("actions.py")
    if not action_file.is_file():
        if function_name == "pre_render":
            # Mirror the missing pre_render method case: a plugin without an actions file is not a pre-render error
            return {"status": "ok", "code": 200, "message": "The plugin does not have an action file"}
        return {"status": "ko", "code": 404, "message": "The plugin does not have an action file"}

    # Every plugin's actions file gets its OWN module name, registered for the duration of the call
    # and removed in the `finally`. All three parts matter:
    #  * a shared name is what made `load_module()` re-execute into the module already registered
    #    *without clearing it*, so a plugin with no `pre_render` ran the previous plugin's one;
    #  * the name must still be registered while the module body runs, because the stdlib resolves
    #    a class's module through `sys.modules` -- `dataclasses._is_type` does
    #    `sys.modules.get(cls.__module__).__dict__` with no None guard, so an unregistered module
    #    makes any `@dataclass` in a plugin's actions.py fail to import at all (`typing.get_type_hints`,
    #    `pickle` and `inspect.getsource` need it too);
    #  * the name is unique per call, so removing it cannot race another thread under the UI's
    #    `worker_class = "gthread"` (`src/ui/utils/gunicorn.conf.py:130-131`) the way evicting a
    #    shared `"actions"` entry would.
    # `.` is legal in a plugin id (`PLUGIN_NAME_RX`, `app/utils.py:94`) but would make this a
    # dotted name, i.e. a submodule of a package that does not exist.
    module_name = f"bw_ui_actions_{plugin.replace('.', '_')}_{uuid4().hex}"

    # `sys_path.append` is the first statement under the `try` so cleanup can remove this exact
    # entry even when plugin code changes the path itself.
    try:
        sys_path.append(tmp_dir.as_posix())
        spec = spec_from_file_location(module_name, action_file)
        actions = module_from_spec(spec)
        sys_modules[module_name] = actions
        spec.loader.exec_module(actions)
    except BaseException as e:
        if tmp_dir.as_posix() in sys_path:
            sys_path.remove(tmp_dir.as_posix())
        sys_modules.pop(module_name, None)

        LOGGER.error(f"An error occurred while importing the plugin: {e}")
        return {"status": "ko", "code": 500, "message": "An error occurred while importing the plugin, see logs for more details"}

    exception = None
    res = None
    message = None

    try:
        # The three-argument `getattr` is what distinguishes a missing handler now -- not an
        # `except AttributeError`, which also caught the plugin's own AttributeError (PLUGIN_API
        # refusing an unsupported name, for one) and reported it as "the plugin does not have a
        # method". It still belongs INSIDE the `try`: a module-level `__getattr__` (PEP 562) may
        # raise anything, and the default only swallows AttributeError -- outside, that escapes
        # with the `sys.path` entry, the `sys.modules` entry and the extracted directory all left
        # behind.
        method = getattr(actions, function_name or plugin, None)

        if method is None:
            if function_name == "pre_render":
                return {"status": "ok", "code": 200, "message": "The plugin does not have a pre_render method"}
            message = f"The plugin does not have a {function_name or plugin} method"
        else:
            queries = request.args.to_dict()
            try:
                data = request.json or {}
            except BaseException:
                data = {}

            # `db` is the retired 1.6 handle: it is passed so a plugin that still takes it gets the
            # RuntimeError naming PLUGIN_API, which is what it should be reading from instead.
            res = method(
                app=current_app,
                db=DB,
                api_client=PLUGIN_API,
                bw_instances_utils=BW_INSTANCES_UTILS,
                args=queries,
                data=data,
            )
    except BaseException as e:
        message = "An error occurred while executing the plugin"
        exception = e
    finally:
        if tmp_dir.as_posix() in sys_path:
            sys_path.remove(tmp_dir.as_posix())
        sys_modules.pop(module_name, None)

    if message:
        LOGGER.error(message + (f": {exception}" if exception else ""))
    if message or not isinstance(res, dict) and not res:
        return {
            "status": "ko",
            "code": 500,
            "message": message + ", see logs for more details" if message else "The plugin did not return a valid response",
        }

    if isinstance(res, Response):
        return res

    return {"status": "ok", "code": 200, "data": res}


def _pending_upload_dir() -> Path:
    """Uploads waiting for `/plugins/refresh`, kept apart for every administrator login."""
    owner = bytes_hash(f"{current_user.get_id()}:{session.get('session_id', '')}", algorithm="sha256")
    return TMP_DIR / "ui" / ".bw-uploads" / owner


def _sweep_stale_uploads(own: Path) -> None:
    """Remove the pending-upload folders of administrators who never refreshed, older than `PENDING_UPLOAD_TTL`.

    Called by the next upload: nothing else empties a folder whose owner walked away. A folder counts as in use
    until its newest entry (a refresh's scratch directory included) is older than the bound; the caller's own
    folder, a symlink and any name that is not an owner digest are never touched.
    """
    root = own.parent
    cutoff = time() - PENDING_UPLOAD_TTL
    try:
        entries = list(root.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry == own or not PENDING_OWNER_RX.fullmatch(entry.name) or entry.is_symlink() or not entry.is_dir():
            continue
        try:
            newest = max([entry.stat().st_mtime, *(child.lstat().st_mtime for child in entry.iterdir())])
            if newest < cutoff:
                rmtree(entry, ignore_errors=True)
        except OSError:
            continue


@plugins.route("/plugins/refresh", methods=["POST"])
@login_required
def plugins_refresh():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "plugins")

    if not current_user.admin:
        return handle_error(
            translated("plugins.flash.plugin_management_restricted_administrators") or "Plugin management is restricted to administrators", "plugins"
        )

    tmp_ui_path = _pending_upload_dir()

    invalid = verify_data_in_form(
        data={"csrf_token": None},
        err_message=translated("plugins.flash.missing_csrf_token_parameter_plugins") or "Missing csrf_token parameter on /plugins.",
        redirect_url="plugins",
        next=True,
    )
    if invalid is not True:
        return invalid

    # Upload plugins
    if not tmp_ui_path.is_dir() or not any(path.is_file() for path in tmp_ui_path.iterdir()):
        return handle_error(
            translated("plugins.flash.please_upload_new_plugins_reload_plugins") or "Please upload new plugins to reload plugins", "plugins", True
        )
    DATA.load_from_file()

    errors = 0
    files_count = 0
    new_plugins = []
    new_plugins_ids = []

    # Every archive is claimed (moved out of the pending folder) and unpacked in this scratch directory,
    # which goes away with the request: nothing else ever empties the pending folder.
    scratch = TemporaryDirectory(dir=tmp_ui_path)

    for index, pending in enumerate(sorted(path for path in tmp_ui_path.iterdir() if path.is_file())):
        file = pending.name
        claimed = Path(scratch.name, str(index))
        claimed.mkdir()
        try:
            pending.rename(claimed / file)
        except FileNotFoundError:
            continue  # Another refresh claimed the upload.

        files_count += 1
        folder_name = ""
        temp_folder_name = file.split(".")[0]
        temp_folder_path = claimed / "unpacked"
        is_dir = False

        try:
            if file.endswith(".zip"):
                try:
                    with ZipFile(str(claimed / file)) as zip_file:
                        try:
                            zip_file.getinfo("plugin.json")
                        except KeyError:
                            is_dir = True
                        safe_zip_extractall(zip_file, str(temp_folder_path))
                except (BadZipFile, ValueError):  # ValueError: traversal or past the expansion budget
                    errors += 1
                    message = f"{file} is not a valid zip file. ({folder_name or temp_folder_name})"
                    LOGGER.exception(message)
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.check_logs_more_details", message=message) or f"{message}, check logs for more details",
                            "type": "error",
                            "save": False,
                        },
                    )
            else:
                try:
                    with tar_open(str(claimed / file), errorlevel=2) as tar_file:
                        try:
                            tar_file.getmember("plugin.json")
                        except KeyError:
                            is_dir = True
                        safe_tar_extractall(tar_file, str(temp_folder_path))
                except ValueError:  # traversal or past the expansion budget, refused before writing
                    errors += 1
                    message = f"{file} is not a valid tar file ({folder_name or temp_folder_name})"
                    LOGGER.exception(message)
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.check_logs_more_details", message=message) or f"{message}, check logs for more details",
                            "type": "error",
                            "save": False,
                        },
                    )
                except ReadError:
                    errors += 1
                    message = f"Couldn't read file {file} ({folder_name or temp_folder_name})"
                    LOGGER.exception(message)
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.check_logs_more_details", message=message) or f"{message}, check logs for more details",
                            "type": "error",
                            "save": False,
                        },
                    )
                except CompressionError:
                    errors += 1
                    message = f"{file} is not a valid tar file ({folder_name or temp_folder_name})"
                    LOGGER.exception(message)
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.check_logs_more_details", message=message) or f"{message}, check logs for more details",
                            "type": "error",
                            "save": False,
                        },
                    )
                except HeaderError:
                    errors += 1
                    message = f"The file plugin.json in {file} is not valid ({folder_name or temp_folder_name})"
                    LOGGER.exception(message)
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.check_logs_more_details", message=message) or f"{message}, check logs for more details",
                            "type": "error",
                            "save": False,
                        },
                    )

            if is_dir:
                dirs = [d for d in listdir(str(temp_folder_path)) if temp_folder_path.joinpath(d).is_dir()]

                if not dirs or len(dirs) > 1 or not temp_folder_path.joinpath(dirs[0], "plugin.json").is_file():
                    raise KeyError

                for file_name in listdir(str(temp_folder_path.joinpath(dirs[0]))):
                    move(
                        str(temp_folder_path.joinpath(dirs[0], file_name)),
                        str(temp_folder_path.joinpath(file_name)),
                    )
                rmtree(
                    str(temp_folder_path.joinpath(dirs[0])),
                    ignore_errors=True,
                )

            plugin_file = json_loads(temp_folder_path.joinpath("plugin.json").read_text(encoding="utf-8"))

            if not all(key in plugin_file.keys() for key in PLUGIN_KEYS):
                raise ValueError

            folder_name = plugin_file["id"]

            if not PLUGIN_NAME_RX.match(folder_name):
                errors += 1
                flash_from_task(
                    DATA,
                    {
                        "content": translated("plugins.flash.invalid_plugin_name_can_only_contain", temp_folder_name=temp_folder_name)
                        or f"Invalid plugin name for {temp_folder_name}. (Can only contain numbers, letters, underscores and hyphens (min 4 characters and max 64))",
                        "type": "error",
                        "save": False,
                    },
                )
                raise Exception

            plugin_content = create_plugin_tar_gz(temp_folder_path, arc_root=folder_name)
            value = plugin_content.getvalue()

            new_plugins.append(
                plugin_file
                | {
                    "type": "ui",
                    "page": "ui" in listdir(str(temp_folder_path)),
                    "method": "ui",
                    "data": value,
                    "checksum": bytes_hash(value, algorithm="sha256"),
                }
            )
            new_plugins_ids.append(folder_name)
        except KeyError:
            errors += 1
            flash_from_task(
                DATA,
                {
                    "content": translated("plugins.flash.not_valid_plugin_plugin_json_file", file=file, value=folder_name or temp_folder_name)
                    or f"{file} is not a valid plugin (plugin.json file is missing) ({folder_name or temp_folder_name})",
                    "type": "error",
                    "save": False,
                },
            )
        except JSONDecodeError as e:
            errors += 1
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        "plugins.flash.file_plugin_json_not_valid_line",
                        file=file,
                        msg=e.msg,
                        lineno=e.lineno,
                        colno=e.colno,
                        pos=e.pos,
                        value=folder_name or temp_folder_name,
                    )
                    or f"The file plugin.json in {file} is not valid ({e.msg}: line {e.lineno} column {e.colno} (char {e.pos})) ({folder_name or temp_folder_name})",
                    "type": "error",
                    "save": False,
                },
            )
        except ValueError:
            errors += 1
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        "plugins.flash.file_plugin_json_missing_one_more", value=", ".join(PLUGIN_KEYS), value2=folder_name or temp_folder_name
                    )
                    or f"The file plugin.json is missing one or more of the following keys: {', '.join(PLUGIN_KEYS)} ({folder_name or temp_folder_name})",
                    "type": "error",
                    "save": False,
                },
            )
        except FileExistsError:
            errors += 1
            flash_from_task(
                DATA,
                {
                    "content": translated("plugins.flash.plugin_named_already_exists", folder_name=folder_name)
                    or f"A plugin named {folder_name} already exists",
                    "type": "error",
                    "save": False,
                },
            )
        except (TarError, OSError) as e:
            errors += 1
            flash_from_task(DATA, {"content": str(e), "type": "error", "save": False})
        except Exception as e:
            errors += 1
            flash_from_task(DATA, {"content": str(e), "type": "error", "save": False})

    scratch.cleanup()

    if errors >= files_count:
        return redirect(url_for("loading", next=url_for("plugins.plugins_page")))

    def update_plugins():
        wait_applying()

        plugins = BW_CONFIG.get_plugins(_type="ui", with_data=True)
        # Walk the two parallel lists together: deleting from one while indexing by the other shifted every
        # later plugin onto the wrong id.
        to_store = []
        for plugin_id, plugin in zip(new_plugins_ids, new_plugins):
            if plugin_id in plugins:
                flash_from_task(
                    DATA,
                    {"content": translated("plugins.flash.plugin_already_exists", plugin=plugin_id) or f"Plugin {plugin_id} already exists", "type": "error"},
                )
            else:
                to_store.append(plugin)

        if not to_store:
            DATA["RELOADING"] = False
            return

        # Upload each plugin's tar.gz data via the API upload endpoint
        upload_files = []
        for plugin in to_store:
            plugin_data = plugin.get("data", b"")
            if plugin_data:
                upload_files.append(("files", (f"{plugin['id']}.tar.gz", BytesIO(plugin_data), "application/gzip")))

        if upload_files:
            try:
                result = API_CLIENT.upload_plugins(upload_files, method="ui")
                created = result.get("created", [])
                errors = result.get("errors", [])
                if created:
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.plugins_uploaded_successfully", value=", ".join(created))
                            or f"Plugins uploaded successfully: {', '.join(created)}",
                            "type": "success",
                        },
                    )
                for error in errors:
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("plugins.flash.plugin_upload_error", value=error.get("file", "?"), value2=error.get("error", "unknown"))
                            or f"Plugin upload error ({error.get('file', '?')}): {error.get('error', 'unknown')}",
                            "type": "error",
                        },
                    )
                if not created and not errors:
                    flash_from_task(
                        DATA, {"content": translated("plugins.flash.plugins_uploaded_successfully_2") or "Plugins uploaded successfully", "type": "success"}
                    )
            except (ApiClientError, ApiUnavailableError) as e:
                flash_from_task(
                    DATA,
                    {"content": translated("plugins.flash.couldn_t_update_ui_plugins_via", e=e) or f"Couldn't update ui plugins via API: {e}", "type": "error"},
                )
        else:
            flash_from_task(DATA, {"content": translated("plugins.flash.no_plugin_data_upload") or "No plugin data to upload", "type": "error"})

        DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time()})
    submit_config_task(update_plugins)

    return redirect(url_for("loading", next=url_for("plugins.plugins_page"), message=translated("loading.plugins.reload") or "Reloading plugins"))


@plugins.route("/plugins/upload", methods=["POST"])
@login_required
def upload_plugin():
    if API_CLIENT.readonly:
        return {"status": "ko", "message": "Database is in read-only mode"}, 403

    if not current_user.admin:
        return {"status": "ko", "message": "Plugin management is restricted to administrators"}, 403

    if not request.files:
        return {"status": "ko"}, 400

    tmp_ui_path = _pending_upload_dir()
    tmp_ui_path.mkdir(parents=True, exist_ok=True)
    _sweep_stale_uploads(tmp_ui_path)

    # Bundles are unpacked and files are written here first, then moved into the pending folder whole.
    with TemporaryDirectory(dir=tmp_ui_path) as scratch:
        return _store_uploads(tmp_ui_path, Path(scratch))


def _store_uploads(tmp_ui_path: Path, scratch: Path):
    for index, uploaded_file in enumerate(request.files.values()):
        unpacked = scratch / f"{index}-bundle"
        if not uploaded_file.filename:
            return {"status": "ko"}, 422

        if not uploaded_file.filename.endswith((".zip", ".tar.gz", ".tar.xz")):
            return {"status": "ko"}, 422

        file_name = Path(secure_filename(uploaded_file.filename)).name
        folder_name = file_name.rsplit(".", 2)[0]

        # A file that only LOOKS like an archive (right extension, wrong bytes) raised straight out
        # of the route: a 500 with a traceback in the log and a bare "Failed" in the page (QA-UI M27).
        try:
            with BytesIO(uploaded_file.read()) as plugin_file:
                plugin_file.seek(0, 0)
                plugins = []
                if uploaded_file.filename.endswith(".zip"):
                    with ZipFile(plugin_file) as zip_file:
                        for file in zip_file.namelist():
                            if file.endswith("plugin.json"):
                                plugins.append(basename(dirname(file)))
                        if len(plugins) > 1:
                            for file in zip_file.namelist():
                                if Path(file).is_absolute() or ".." in file:
                                    return {"status": "ko"}, 422

                            safe_zip_extractall(zip_file, unpacked)
                else:
                    with tar_open(fileobj=plugin_file) as tar_file:
                        for file in tar_file.getnames():
                            if file.endswith("plugin.json"):
                                plugins.append(basename(dirname(file)))
                        if len(plugins) > 1:
                            for member in tar_file.getmembers():
                                if Path(member.name).is_absolute() or ".." in member.name:
                                    return {"status": "ko"}, 422

                            safe_tar_extractall(tar_file, unpacked)

                if len(plugins) <= 1:
                    plugin_file.seek(0, 0)
                    # deepcode ignore PT: The folder name is being sanitized before
                    staged = scratch / f"{index}-pending"
                    staged.write_bytes(plugin_file.read())
                    staged.replace(tmp_ui_path / file_name)
                    return {"status": "ok"}, 201
        except (BadZipFile, TarError, EOFError, ValueError) as exc:  # ValueError: safe_*_extractall refusals
            LOGGER.warning(f"Refused the uploaded plugin archive {file_name!r}: {exc}")
            message = translated("plugins.flash.invalid_archive") or "The file is not a valid plugin archive (.zip, .tar.gz or .tar.xz)."
            return {"status": "ko", "message": message}, 422

        for plugin in plugins:
            if unpacked.joinpath(folder_name, plugin).exists():
                with BytesIO() as tgz:
                    with tar_open(mode="w:gz", fileobj=tgz, dereference=True, compresslevel=3) as tf:
                        tf.add(str(unpacked.joinpath(folder_name, plugin)), arcname=plugin)
                    tgz.seek(0, 0)
                    staged = scratch / f"{index}-pending"
                    staged.write_bytes(tgz.read())
                    staged.replace(tmp_ui_path / f"{plugin}.tar.gz")

    return {"status": "ok"}, 201


class _Refusal(Exception):
    """A catalogue action refused before anything was submitted; the message is flashed."""


def _catalog_refusal() -> Optional[Response]:
    """The three refusals every catalogue action makes before any lookup, let alone any network
    call, so a direct POST that never rendered the page is refused with no side effect at all."""
    if not catalog_enabled():
        return handle_error(translated("plugins.flash.community_catalogue_disabled") or "The community catalogue is disabled", "plugins", True)
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "plugins", True)
    if not current_user.admin:
        return handle_error(
            translated("plugins.flash.plugin_management_restricted_administrators") or "Plugin management is restricted to administrators", "plugins", True
        )
    return None


def _checked_catalog_item(plugin_id: str) -> Tuple[dict, str, str]:
    """``(item, tag, digest)`` for one listed plugin, or ``_Refusal``. Shared by install and update.

    Everything comes from the server-side cached listing; the request contributes only the id.
    """
    cached = DATA.get("PLUGIN_CATALOG")
    item, section = find_item(cached, "plugins", plugin_id)
    if not item or not section:
        raise _Refusal(f"No catalogue entry named {plugin_id}")

    # C5: the hourly refresh gates whether a FETCH happens and keeps the old value on failure --
    # right for a star count, wrong for a supply-chain listing. Without this, a yanked vulnerable
    # item stays installable forever whenever fetches keep failing. Checked here, at install time,
    # against the value right now: a page left open overnight must not carry a stale install
    # token. It is also what bounds the recorded-digest promise below.
    _, fetched_at = read_cached(cached)
    if is_stale(fetched_at):
        raise _Refusal("The catalogue is out of date and cannot be installed from; wait for the next refresh")

    tag = section.get("tag")
    digest = section.get("sha256")
    if not tag or not digest:
        raise _Refusal(f"The cached catalogue entry for {plugin_id} is incomplete; wait for the next refresh")

    # C6: `bw_version` in main.py is a local of the request-context builder, unreachable from here,
    # so the route makes its own call -- and it FAILS CLOSED. An unreachable API is not permission
    # to skip a version check.
    try:
        bw_version = API_CLIENT.get_metadata().get("version", "unknown")
    except (ApiClientError, ApiUnavailableError) as e:
        raise _Refusal(f"Couldn't determine the BunkerWeb version, refusing to install: {e.message}") from e

    if not item_compatible("plugins", bw_version, item):
        if item.get("supported"):
            raise _Refusal(f"Release {item.get('version') or '?'} of {plugin_id} declares support for {', '.join(item['supported'])}; this is {bw_version}")
        # No entry is compatible under the PO rule, so an empty list refuses only because the
        # running version itself could not be parsed -- our fault, not the plugin's.
        raise _Refusal(
            translated("plugins.catalog.flash.version_unreadable", id=plugin_id, current=bw_version)
            or f"Couldn't read the BunkerWeb version ({bw_version}), so the compatibility of {plugin_id} cannot be checked; nothing was installed"
        )
    return item, tag, digest


def _installed_plugins() -> dict:
    try:
        return BW_CONFIG.get_plugins(with_settings=False)
    except (ApiClientError, ApiUnavailableError) as e:
        raise _Refusal(f"Couldn't list installed plugins: {e.message}") from e


# One whole sentence per plugin type: the type word is part of the translation, never interpolated.
_MANAGED_OUTSIDE_KEYS = {
    "core": "plugins.flash.managed_outside_catalogue_core",
    "external": "plugins.flash.managed_outside_catalogue_external",
    "pro": "plugins.flash.managed_outside_catalogue_pro",
    "ui": "plugins.flash.managed_outside_catalogue_ui",
}


def _catalog_job(plugin_id: str, tag: str, digest: str, *, replace: bool, done: str):
    """Download, verify, repack and upload one catalogue plugin. Runs on CONFIG_TASKS_EXECUTOR.

    ``replace`` is the only difference between an install and an update: the API then overwrites
    the existing ``ui`` row (and refuses any other kind of row with 409). ``done`` is the success
    flash.
    """
    action = "update" if replace else "install"
    # One whole sentence per action: the verb is part of the translation, never interpolated.
    keys = (
        {
            "refused": "plugins.flash.refused_update",
            "incomplete": "plugins.flash.update_did_not_complete",
            "failed": "plugins.flash.couldn_t_update_catalogue",
            "failed_unexpected": "plugins.flash.couldn_t_update_catalogue_2",
        }
        if replace
        else {
            "refused": "plugins.flash.refused_install",
            "incomplete": "plugins.flash.install_did_not_complete",
            "failed": "plugins.flash.couldn_t_install_catalogue",
            "failed_unexpected": "plugins.flash.couldn_t_install_catalogue_2",
        }
    )
    wait_applying()
    try:
        # AT THE PINNED TAG, never at "latest": re-resolving here would let a release
        # published between listing and clicking install something nobody saw.
        try:
            archive = fetch_archive(SOURCES["plugins"]["repo"], tag)
        except ValueError as e:
            flash_from_task(
                DATA,
                {"content": translated("plugins.flash.refused_download", plugin_id=plugin_id, e=e) or f"Refused to download {plugin_id}: {e}", "type": "error"},
            )
            return
        except RequestException as e:
            flash_from_task(
                DATA,
                {"content": translated("plugins.flash.couldn_t_download", plugin_id=plugin_id, e=e) or f"Couldn't download {plugin_id}: {e}", "type": "error"},
            )
            return

        # THE gate. On the exact bytes received, in memory, before anything is unpacked. A git
        # tag is not immutable -- it can be force-moved, and codeload will then serve different
        # bytes for the same URL -- so this is what makes "the bytes listed" and "the bytes
        # installed" the same claim. On mismatch: abort, no retry, and the cached listing is
        # NOT invalidated. A silent re-fetch-and-retry turns tampering into a loop that
        # eventually wins. A human decides. For an update it is also what makes the settings
        # preview the operator confirmed true: that list was read from these same bytes.
        if not verify_digest(archive, digest):
            LOGGER.error(f"Archive digest mismatch installing {plugin_id} from {tag}: expected {digest}")
            flash_from_task(
                DATA,
                {
                    "content": translated("plugins.flash.archive_no_longer_matches_what_catalogue", tag=tag, plugin_id=plugin_id)
                    or f"The {tag} archive no longer matches what the catalogue listed. Nothing was installed for {plugin_id}.",
                    "type": "error",
                },
            )
            return

        # Only now that the bytes are trusted. Both install branches in this router loop over
        # every plugin.json they find, so the nine-plugin release archive is never handed over
        # -- what goes up is a tarball holding exactly this one folder, its member names
        # rewritten under the id.
        payload, problem = repack_plugin(archive, plugin_id)
        if problem or payload is None:
            LOGGER.error(f"Rejected catalogue archive for {plugin_id}: {problem}")
            flash_from_task(
                DATA,
                {
                    "content": translated(keys["refused"], plugin_id=plugin_id, problem=problem) or f"Refused to {action} {plugin_id}: {problem}",
                    "type": "error",
                },
            )
            return

        files = [("files", (f"{plugin_id}.tar.gz", BytesIO(payload), "application/gzip"))]
        result = API_CLIENT.upload_plugins(files, method="ui", replace=True) if replace else API_CLIENT.upload_plugins(files, method="ui")

        # C4: the router appends the id to `created` even when the DB layer skipped the write
        # (`_uep_sync_plugin_row` returns (True, False), the loop continues, and
        # update_external_plugins still returns ""). So the response is checked, not trusted.
        # Equality, not membership: that single assertion catches a silent skip, an archive
        # that installed something extra, and an id that was not ours.
        created = sorted(result.get("created") or [])
        errors = result.get("errors") or []
        if created != [plugin_id] or errors:
            detail = "; ".join(f"{e.get('file', '?')}: {e.get('error', 'unknown')}" for e in errors) or f"the API reported {created or 'nothing'} as installed"
            flash_from_task(
                DATA,
                {
                    "content": translated(keys["incomplete"], plugin_id=plugin_id, detail=detail)
                    or f"{action.capitalize()} of {plugin_id} did not complete: {detail}",
                    "type": "error",
                },
            )
            return

        flash_from_task(DATA, {"content": done, "type": "success"})
        with suppress(ApiClientError, ApiUnavailableError):
            API_CLIENT.checked_changes(["config"], plugins_changes=[plugin_id], value=True)
    except (ApiClientError, ApiUnavailableError) as e:
        flash_from_task(
            DATA,
            {
                "content": translated(keys["failed"], plugin_id=plugin_id, message=e.message) or f"Couldn't {action} {plugin_id}: {e.message}",
                "type": "error",
            },
        )
    except Exception as e:
        # Keep the catalogue-specific error; submit_config_task handles uncaught failures.
        LOGGER.exception(f"Failed to {action} catalogue plugin {plugin_id!r}")
        flash_from_task(
            DATA,
            {
                "content": translated(keys["failed_unexpected"], plugin_id=plugin_id, e=e) or f"Couldn't {action} {plugin_id}: {e}",
                "type": "error",
            },
        )
    finally:
        DATA["RELOADING"] = False


@plugins.route("/plugins/catalog/install", methods=["POST"])
@login_required
def install_catalog_plugin():
    """Install one community-catalogue plugin.

    The request contributes exactly ONE value: `id`. The repository, the pinned release tag, the
    recorded archive digest and the compatibility list all come from the server-side cached
    listing -- honouring a client-supplied URL, tag or hash would hand the browser precisely the
    power a pinned source exists to remove.

    The order of the checks is the security design, not a style choice. In particular the archive
    is only unpacked AFTER its bytes are shown to be the ones that were listed, and what reaches
    the installer is a tarball we build containing that one plugin -- never the release archive,
    which holds nine.
    """
    refusal = _catalog_refusal()
    if refusal:
        return refusal

    invalid = verify_data_in_form(
        data={"csrf_token": None, "id": None},
        err_message=translated("plugins.flash.missing_id_parameter_plugins_catalog_install") or "Missing id parameter on /plugins/catalog/install.",
        redirect_url="plugins",
        next=True,
    )
    if invalid is not True:
        return invalid
    DATA.load_from_file()

    plugin_id = request.form["id"].strip()
    try:
        _, tag, digest = _checked_catalog_item(plugin_id)
        # Up-front collision check against EVERY plugin type, not just `ui` -- the API's own
        # check is `_type="ui"` only, so a core or scheduler id is invisible to it. This is a
        # courtesy check that produces a good message; the authoritative one is the `created`
        # assertion after the upload, which also covers the race this cannot.
        if collides_with_installed(plugin_id, _installed_plugins()):
            raise _Refusal(translated("plugins.flash.already_installed", plugin_id=plugin_id) or f"A plugin with id {plugin_id} is already installed")
    except _Refusal as e:
        return handle_error(str(e), "plugins", True)

    DATA.update({"RELOADING": True, "LAST_RELOAD": time()})
    submit_config_task(
        _catalog_job,
        plugin_id,
        tag,
        digest,
        replace=False,
        done=translated("plugins.flash.installed_successfully", plugin_id=plugin_id) or f"Plugin {plugin_id} installed successfully",
    )

    return redirect(
        url_for(
            "loading",
            next=url_for("plugins.plugins_page"),
            message=translated("loading.plugins.install", plugin=plugin_id) or f"Installing plugin: {plugin_id}",
        )
    )


@plugins.route("/plugins/catalog/update", methods=["POST"])
@login_required
def update_catalog_plugin():
    """Replace an installed catalogue plugin with the listed release (design-catalog.md §2.2, C3).

    The install chain, plus what only an update needs:

    * ``version`` is the listed version the operator confirmed in the update modal, which named
      the replaced plugin and its version and listed the settings the update deletes. A listing
      refreshed since then is refused: the operator reviewed a preview of other bytes.
    * the listing must carry the new version's setting ids -- the preview was built from them.
      A listing cached before they were recorded waits for the next refresh.
    * the installed row must be one the catalogue owns (``ui`` type, ``ui`` method). The API
      refuses anything else too; this refusal is the one with a readable message.

    The DB then prunes the settings the new plugin.json dropped, with every value set for them
    (``_uep_prune_removed_settings``). Removal is not a separate route: the card's Remove button
    is the existing ``/plugins/delete``.
    """
    refusal = _catalog_refusal()
    if refusal:
        return refusal

    invalid = verify_data_in_form(
        data={"csrf_token": None, "id": None, "version": None},
        err_message=translated("plugins.flash.missing_id_version_parameter_plugins_catalog") or "Missing id or version parameter on /plugins/catalog/update.",
        redirect_url="plugins",
        next=True,
    )
    if invalid is not True:
        return invalid
    DATA.load_from_file()

    plugin_id = request.form["id"].strip()
    confirmed = request.form["version"].strip()
    try:
        item, tag, digest = _checked_catalog_item(plugin_id)
        version = item.get("version") or ""
        if not confirmed or confirmed != version:
            raise _Refusal(
                translated("plugins.flash.catalogue_entry_changed", plugin_id=plugin_id)
                or f"The catalogue entry for {plugin_id} changed since the update was confirmed; review the update again"
            )
        if not isinstance(item.get("settings"), list):
            raise _Refusal(
                translated("plugins.flash.catalogue_entry_predates_updates", plugin_id=plugin_id)
                or f"The cached catalogue entry for {plugin_id} predates updates; wait for the next refresh"
            )
        row = _installed_plugins().get(plugin_id)
        if row is None:
            raise _Refusal(
                translated("plugins.flash.not_installed_install_from_catalogue", plugin_id=plugin_id)
                or f"Plugin {plugin_id} is not installed; install it from the catalogue instead"
            )
        if not replaceable(row):
            raise _Refusal(
                translated(_MANAGED_OUTSIDE_KEYS.get(row.get("type"), "plugins.flash.managed_outside_catalogue"), plugin_id=plugin_id)
                or f"Plugin {plugin_id} is managed outside the catalogue and cannot be updated from it"
            )
        if row.get("version") == version:
            raise _Refusal(
                translated("plugins.flash.already_at_version", plugin_id=plugin_id, version=version) or f"Plugin {plugin_id} is already at version {version}"
            )
    except _Refusal as e:
        return handle_error(str(e), "plugins", True)

    DATA.update({"RELOADING": True, "LAST_RELOAD": time()})
    submit_config_task(
        _catalog_job,
        plugin_id,
        tag,
        digest,
        replace=True,
        done=translated("plugins.flash.updated_to_version", plugin_id=plugin_id, version=version) or f"Plugin {plugin_id} updated to version {version}",
    )

    return redirect(
        url_for(
            "loading", next=url_for("plugins.plugins_page"), message=translated("loading.plugins.update", plugin=plugin_id) or f"Updating plugin: {plugin_id}"
        )
    )


@plugins.route("/plugins/<string:plugin>", methods=["GET", "POST"])
@login_required
def custom_plugin_page(plugin: str):
    # The page extracted from the API blob lives in a scratch directory that goes away with the request.
    with ExitStack() as cleanup:
        return _custom_plugin_page(plugin, cleanup)


def _custom_plugin_page(plugin: str, cleanup: ExitStack):
    if not PLUGIN_NAME_RX.match(plugin):
        return handle_error(
            translated("plugins.flash.invalid_plugin_id_must_between_4")
            or "Invalid plugin id, (must be between 4 and 64 characters, only letters, numbers, underscores and hyphens)",
            "plugins",
        )

    if request.method == "POST":
        if not current_user.admin:
            return error_message("Plugin management is restricted to administrators"), 403
        action_result = run_action(plugin)

        if isinstance(action_result, Response):
            LOGGER.info("Plugin action executed successfully")
            return action_result

        # case error
        if action_result["status"] == "ko":
            return error_message(escape(action_result["message"])), action_result["code"]

        LOGGER.info(f"Plugin {plugin} action executed successfully")

        if request.content_type == "application/x-www-form-urlencoded":
            return redirect(f"{url_for('plugins.plugins_page')}/{plugin}", code=303)
        return jsonify({"message": "ok", "data": action_result["data"]}), 200

    plugin_data = {}
    for db_plugin, db_plugin_data in BW_CONFIG.get_plugins().items():
        if db_plugin == plugin:
            plugin_data = db_plugin_data | {"id": db_plugin}
            break

    if not plugin_data:
        return error_message("Plugin not found"), 404

    db_config = BW_CONFIG.get_config(methods=False)

    def plugin_used(prefix: str = "") -> bool:
        # Delegate to the single activation authority (manifest map, falling back to the
        # USE_<ID>/USE_<NAME> convention) instead of re-deriving the rules here, so this
        # plugin's own page can never disagree with the marketplace grid. is_plugin_active
        # takes a lowercase plugin id (manifest keys are lowercase) and `{"value": ...}`-shaped
        # config entries; db_config (methods=False) is flat strings, so wrap it.
        scoped = {key.removeprefix(prefix): value for key, value in db_config.items() if key.startswith(prefix)} if prefix else db_config
        return is_plugin_active(plugin, plugin_data["name"], {key: {"value": value} for key, value in scoped.items()})

    is_metrics_on = db_config.get("USE_METRICS", "yes") != "no"
    is_used = plugin_used() or plugin_data["type"] in ("pro", "ui")

    if is_metrics_on and not is_used:
        # Check if at least one service is using metrics and/or the plugin
        for service in db_config.get("SERVER_NAME", "www.example.com").split():
            if not is_metrics_on and db_config.get(f"{service}_USE_METRICS", "yes") != "no":
                is_metrics_on = True
            elif not is_used and plugin_used(f"{service}_"):
                is_used = True
            if is_metrics_on and is_used:
                break

    pre_render = {}
    plugin_page = ""

    if is_used and is_metrics_on:
        # A plugin-shipped page is CODE, not data, and loading one executes it twice over:
        # `run_action(..., "pre_render")` below does `spec.loader.exec_module()` on it and
        # calls into it with `app=current_app`, and `template.html` is rendered through a
        # NON-sandboxed `jinja2.Environment` with `current_app.jinja_env.globals` merged in.
        # Either one is arbitrary execution in the UI process, with reach to API_CLIENT, the
        # Flask secret and the biscuit private key.
        #
        # Every other route that touches plugins already gates on admin -- /plugins/delete,
        # /plugins/enable, /plugins/refresh, /plugins/upload, and this very route's POST arm
        # ("Plugin management is restricted to administrators"). The GET arm did not, and
        # `reader` is a seeded role whose entire permission set is ["read"]
        # (db_methods/ui_users.py) while the biscuit middleware maps GET -> "read"
        # (models/biscuit.py) -- so a read-only account got code execution by loading a page.
        # Executing is not reading. The gate goes BEFORE the extraction, so a non-admin request
        # never unpacks a plugin tarball either.
        #
        # The cost is real and accepted: a reader can no longer see a plugin's own dashboard.
        # Giving that back safely needs a sandboxed render AND a trusted-plugin story (the PRO
        # licence-hardening chantier owns the second half) -- not a looser gate here.
        if not current_user.admin:
            return render_template(
                "plugin_page.html", plugin_page="", plugin=plugin_data, is_used=is_used, is_metrics=is_metrics_on, pre_render={}, restricted=True
            )

        # Try loading from filesystem first
        plugin_fs_path = get_plugin_path(plugin)
        tmp_page_dir = None

        if plugin_fs_path and (plugin_fs_path / "ui").exists():
            # Use the filesystem path directly
            tmp_page_dir = plugin_fs_path / "ui"
            LOGGER.debug(f"Using filesystem path for plugin {plugin}: {tmp_page_dir}")
        else:
            # Fall back to API if not found in filesystem
            try:
                page = API_CLIENT.get_plugin_page(plugin)
            except (ApiClientError, ApiUnavailableError):
                page = None
            if not page:
                return error_message("The plugin does not have a page"), 404

            # Extract from API blob to temporary location
            tmp_page_dir = Path(cleanup.enter_context(TemporaryDirectory(dir=TMP_DIR)))

            with tar_open(fileobj=BytesIO(page), mode="r:gz") as tar:
                # Validate all members before extracting any
                tmp_page_dir_resolved = tmp_page_dir.resolve()
                for member in tar.getmembers():
                    if member.name.startswith("/") or ".." in Path(member.name).parts:
                        return {"status": "ko", "code": 400, "message": "Invalid file path"}
                    if not tmp_page_dir.joinpath(member.name).resolve().is_relative_to(tmp_page_dir_resolved):
                        return {"status": "ko", "code": 400, "message": "the plugin page has an invalid file path"}

                safe_tar_extractall(tar, tmp_page_dir)

            tmp_page_dir = tmp_page_dir.joinpath("ui")
            LOGGER.debug(f"Plugin {plugin} page extracted successfully")

        # Blueprint-only plugins have neither an actions file nor an embedded template:
        # send the user to their dedicated page when it is registered instead of
        # rendering an empty (previously misleading) embedded page
        if not (tmp_page_dir / "template.html").is_file() and not (tmp_page_dir / "actions.py").is_file():
            try:
                return redirect(url_for(f"{plugin}.{plugin}_page"))
            except BuildError:
                try:
                    return redirect(url_for(plugin))
                except BuildError:
                    # A registered blueprint without a page endpoint never gets a page: only a blueprint loaded after the UI started needs a restart
                    return render_template(
                        "plugin_page.html",
                        plugin_page="",
                        plugin=plugin_data,
                        is_used=is_used,
                        is_metrics=is_metrics_on,
                        pre_render={},
                        no_page=True,
                        blueprint_loaded=plugin in current_app.blueprints,
                    )

        # Execute pre-render action if exists
        pre_render = run_action(plugin, "pre_render", tmp_dir=tmp_page_dir)
        template_path = tmp_page_dir / "template.html"

        if template_path.is_file():
            page_content = template_path.read_text(encoding="utf-8")

            if page_content.startswith('{% extends "base.html" %}'):
                page_content = """<div class="d-flex align-items-center justify-content-center">
    <div class="text-center text-primary">
        <p class="text-center relative w-full p-2 text-primary rounded-lg fw-bold">
            Plugin page uses old template, therefore it will not be displayed correctly. Please update it to the new format.
        </p>
    </div>
</div>"""

            try:
                # Merge globals and ENV with ENV taking precedence
                template_vars = {**current_app.jinja_env.globals, **getattr(g, "_env", {})}

                # deepcode ignore Ssti: We trust the plugin template
                plugin_page = (
                    Environment(
                        loader=FileSystemLoader((tmp_page_dir.as_posix() + "/", join(sep, "usr", "share", "bunkerweb", "ui", "templates") + "/")),
                        autoescape=select_autoescape(["html"]),
                    )
                    .from_string(page_content)
                    .render(pre_render=pre_render, **template_vars)
                )
            except BaseException:
                LOGGER.exception("An error occurred while rendering the plugin page")
                plugin_page = '<div class="mt-2 mb-2 alert alert-danger text-center" role="alert">An error occurred while rendering the plugin page<br/>See logs for more details</div>'

    return render_template("plugin_page.html", plugin_page=plugin_page, plugin=plugin_data, is_used=is_used, is_metrics=is_metrics_on, pre_render=pre_render)
