from contextlib import ExitStack
from html import escape
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
from json import JSONDecodeError, loads as json_loads
from os.path import basename, dirname, isabs, join, sep
from pathlib import Path
from sys import modules as sys_modules, path as sys_path
from tarfile import CompressionError, HeaderError, ReadError, TarError, open as tar_open
from tempfile import TemporaryDirectory
from time import time
from typing import List, Optional, Union
from zipfile import BadZipFile, ZipFile

from flask import Blueprint, Response, current_app, g, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from jinja2 import Environment, FileSystemLoader, select_autoescape
from werkzeug.routing import BuildError
from werkzeug.utils import secure_filename

from common_utils import bytes_hash, create_plugin_tar_gz, safe_tar_extractall, safe_zip_extractall, strip_plugin_write_bits  # type: ignore

from app.dependencies import CORE_PLUGINS_PATH, BW_CONFIG, BW_INSTANCES_UTILS, CONFIG_TASKS_EXECUTOR, DATA, DB, EXTERNAL_PLUGINS_PATH, PRO_PLUGINS_PATH
from app.utils import ALWAYS_USED_PLUGINS, LOGGER, PLUGIN_NAME_RX, PLUGINS_SPECIFICS, TMP_DIR

from app.routes.utils import PLUGIN_KEYS, error_message, handle_error, mask_render_context, verify_data_in_form, wait_applying

plugins = Blueprint("plugins", __name__)


@plugins.route("/plugins", methods=["GET"])
@login_required
def plugins_page():
    return render_template("plugins.html")


@plugins.route("/plugins/delete", methods=["POST"])
@login_required
def delete_plugin():
    if DB.readonly:
        return Response("Database is in read-only mode", 403)

    if not current_user.admin:
        return Response("Plugin management is restricted to administrators", 403)

    ret = verify_data_in_form(
        data={"plugins": None},
        err_message="Missing plugins parameter on /plugins/delete.",
        redirect_url="plugins",
        next=True,
    )
    if ret is not True:
        return ret
    DATA.load_from_file()

    plugins = request.form["plugins"].split(",")

    def update_plugins(plugins: List[str]):
        wait_applying()

        for plugin in plugins:
            err = DB.delete_plugin(plugin, "ui", changes=True)
            if err:
                if not err.startswith("Plugin with id"):
                    message = f"Couldn't delete plugin {plugin} in database: {err}"
                else:
                    message = err

                DATA["TO_FLASH"].append({"content": message, "type": "error"})
            else:
                DATA["TO_FLASH"].append({"content": f"Deleted plugin {plugin} successfully", "type": "success"})

        DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time()})

    CONFIG_TASKS_EXECUTOR.submit(update_plugins, plugins)

    return redirect(url_for("loading", next=url_for("plugins.plugins_page"), message=f"Deleting plugins: {', '.join(plugins)}"))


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
            # Fall back to database if not found in filesystem
            page = DB.get_plugin_page(plugin)

            if not page:
                return {"status": "ko", "code": 404, "message": "The plugin does not have a page"}

            with TemporaryDirectory(dir=TMP_DIR) as scratch:
                try:
                    with tar_open(fileobj=BytesIO(page), mode="r:gz") as tar:
                        for member in tar.getmembers():
                            if member.name.startswith("/") or ".." in Path(member.name).parts:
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

    sys_path.append(tmp_dir.as_posix())
    try:
        spec = spec_from_file_location(f"bw_ui_actions_{plugin}", action_file)
        if not spec or not spec.loader:
            raise ImportError(f"Could not load actions from {action_file}")
        actions = module_from_spec(spec)
        sys_modules[spec.name] = actions
        try:
            spec.loader.exec_module(actions)
        except BaseException:
            sys_modules.pop(spec.name, None)
            raise
    except BaseException as e:
        sys_path.remove(tmp_dir.as_posix())
        LOGGER.error(f"An error occurred while importing the plugin: {e}")
        return {"status": "ko", "code": 500, "message": "An error occurred while importing the plugin, see logs for more details"}

    exception = None
    res = None
    message = None

    try:
        # Try to get the custom plugin custom function and call it
        method = getattr(actions, function_name or plugin)
        queries = request.args.to_dict()
        try:
            data = request.json or {}
        except BaseException:
            data = {}

        res = method(app=current_app, db=DB, bw_instances_utils=BW_INSTANCES_UTILS, args=queries, data=data)
    except AttributeError as e:
        if function_name == "pre_render":
            return {"status": "ok", "code": 200, "message": "The plugin does not have a pre_render method"}

        message = "The plugin does not have a method"
        exception = e
    except BaseException as e:
        message = "An error occurred while executing the plugin"
        exception = e
    finally:
        sys_path.remove(tmp_dir.as_posix())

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
    owner = bytes_hash(f"{current_user.get_id()}:{session.get('session_id', '')}", algorithm="sha256")
    return TMP_DIR / "ui" / ".bw-uploads" / owner


def _stage_plugin(archive: Path, unpacked: Path, staging_root: Path) -> dict:
    if archive.name.endswith(".zip"):
        try:
            with ZipFile(archive) as source:
                safe_zip_extractall(source, unpacked)
        except BadZipFile as exc:
            raise ValueError(f"{archive.name} is not a valid zip file") from exc
    else:
        try:
            with tar_open(archive, errorlevel=2) as source:
                safe_tar_extractall(source, unpacked)
        except (ReadError, CompressionError, HeaderError) as exc:
            raise ValueError(f"Couldn't read file {archive.name}") from exc

    if not (unpacked / "plugin.json").is_file():
        folders = [path for path in unpacked.iterdir() if path.is_dir()]
        if len(folders) != 1 or not (folders[0] / "plugin.json").is_file():
            raise ValueError(f"{archive.name} is not a valid plugin (plugin.json file is missing)")
        unpacked = folders[0]

    try:
        plugin = json_loads((unpacked / "plugin.json").read_text(encoding="utf-8"))
    except JSONDecodeError as exc:
        raise ValueError(f"The file plugin.json in {archive.name} is not valid ({exc})") from exc
    if not isinstance(plugin, dict) or not all(key in plugin for key in PLUGIN_KEYS):
        raise ValueError(f"The file plugin.json is missing one or more of the following keys: {', '.join(PLUGIN_KEYS)}")

    plugin_id = plugin["id"]
    if not isinstance(plugin_id, str) or not PLUGIN_NAME_RX.fullmatch(plugin_id):
        raise ValueError(f"Invalid plugin name for {archive.name}")
    destination = staging_root / plugin_id
    if destination.exists():
        raise ValueError(f"A plugin named {plugin_id} already exists")
    unpacked.rename(destination)
    strip_plugin_write_bits(destination)
    value = create_plugin_tar_gz(destination, arc_root=plugin_id).getvalue()
    return plugin | {"type": "ui", "page": (destination / "ui").is_dir(), "method": "ui", "data": value, "checksum": bytes_hash(value, algorithm="sha256")}


@plugins.route("/plugins/refresh", methods=["POST"])
@login_required
def plugins_refresh():
    if DB.readonly:
        return handle_error("Database is in read-only mode", "plugins")

    if not current_user.admin:
        return handle_error("Plugin management is restricted to administrators", "plugins")

    tmp_ui_path = _pending_upload_dir()

    ret = verify_data_in_form(
        data={"csrf_token": None},
        err_message="Missing csrf_token parameter on /plugins.",
        redirect_url="plugins",
        next=True,
    )
    if ret is not True:
        return ret

    archives = [path for path in tmp_ui_path.glob("*") if path.is_file()]
    if not archives:
        return handle_error("Please upload new plugins to reload plugins", "plugins", True)
    DATA.load_from_file()

    # The DB worker reads page, command and template files after the HTTP request returns.
    staging = TemporaryDirectory(dir=tmp_ui_path)
    staging_root = Path(staging.name)
    new_plugins = []
    for path in archives:
        with TemporaryDirectory(dir=tmp_ui_path) as scratch:
            archive = Path(scratch, path.name)
            try:
                path.rename(archive)
            except FileNotFoundError:
                continue  # Another refresh claimed the upload.
            try:
                new_plugins.append(_stage_plugin(archive, Path(scratch, "unpacked"), staging_root))
            except (OSError, TarError, ValueError) as exc:
                DATA["TO_FLASH"].append({"content": str(exc), "type": "error", "save": False})

    if not new_plugins:
        staging.cleanup()
        return redirect(url_for("loading", next=url_for("plugins.plugins_page")))

    def update_plugins():
        try:
            wait_applying()
            plugins = BW_CONFIG.get_plugins(_type="ui", with_data=True)
            to_store = []
            for plugin in new_plugins:
                if plugin["id"] in plugins:
                    DATA["TO_FLASH"].append({"content": f"Plugin {plugin['id']} already exists", "type": "error"})
                else:
                    to_store.append(plugin)
            if to_store:
                err = DB.update_external_plugins(to_store, _type="ui", delete_missing=False, staging_root=staging_root)
                if err:
                    DATA["TO_FLASH"].append({"content": f"Couldn't update ui plugins to database: {err}", "type": "error"})
                else:
                    DATA["TO_FLASH"].append({"content": "Plugins uploaded successfully", "type": "success"})
        except Exception:
            LOGGER.exception("Failed to store uploaded plugins")
            DATA["TO_FLASH"].append({"content": "Failed to store uploaded plugins, see logs for details", "type": "error"})
        finally:
            staging.cleanup()
            DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time()})
    try:
        CONFIG_TASKS_EXECUTOR.submit(update_plugins)
    except Exception:
        staging.cleanup()
        DATA["RELOADING"] = False
        raise

    return redirect(url_for("loading", next=url_for("plugins.plugins_page"), message="Reloading plugins"))


@plugins.route("/plugins/upload", methods=["POST"])
@login_required
def upload_plugin():
    if DB.readonly:
        return {"status": "ko", "message": "Database is in read-only mode"}, 403

    if not current_user.admin:
        return {"status": "ko", "message": "Plugin management is restricted to administrators"}, 403

    if not request.files:
        return {"status": "ko"}, 400

    tmp_ui_path = _pending_upload_dir()

    for uploaded_file in request.files.values():
        if not uploaded_file.filename:
            return {"status": "ko"}, 422

        if not uploaded_file.filename.endswith((".zip", ".tar.gz", ".tar.xz")):
            return {"status": "ko"}, 422

        tmp_ui_path.mkdir(parents=True, exist_ok=True)
        file_name = Path(secure_filename(uploaded_file.filename)).name
        folder_name = file_name.rsplit(".", 2)[0]

        with BytesIO(uploaded_file.read()) as plugin_file, TemporaryDirectory(dir=tmp_ui_path) as scratch:
            unpacked = Path(scratch, "bundle")
            plugin_file.seek(0, 0)
            plugins = []
            if uploaded_file.filename.endswith(".zip"):
                with ZipFile(plugin_file) as zip_file:
                    for file in zip_file.namelist():
                        if file.endswith("plugin.json"):
                            plugins.append(basename(dirname(file)))
                    if len(plugins) > 1:
                        for file in zip_file.namelist():
                            if isabs(file) or ".." in file:
                                return {"status": "ko"}, 422

                        safe_zip_extractall(zip_file, unpacked)
            else:
                with tar_open(fileobj=plugin_file) as tar_file:
                    for file in tar_file.getnames():
                        if file.endswith("plugin.json"):
                            plugins.append(basename(dirname(file)))
                    if len(plugins) > 1:
                        for member in tar_file.getmembers():
                            if isabs(member.name) or ".." in member.name:
                                return {"status": "ko"}, 422

                        safe_tar_extractall(tar_file, unpacked)

            if len(plugins) <= 1:
                plugin_file.seek(0, 0)
                # deepcode ignore PT: The folder name is being sanitized before
                pending = Path(scratch, "pending")
                pending.write_bytes(plugin_file.read())
                pending.replace(tmp_ui_path / file_name)
                return {"status": "ok"}, 201

            for plugin in plugins:
                if unpacked.joinpath(folder_name, plugin).exists():
                    with BytesIO() as tgz:
                        with tar_open(mode="w:gz", fileobj=tgz, dereference=True, compresslevel=3) as tf:
                            tf.add(str(unpacked.joinpath(folder_name, plugin)), arcname=plugin)
                        tgz.seek(0, 0)
                        pending = Path(scratch, "pending")
                        pending.write_bytes(tgz.read())
                        pending.replace(tmp_ui_path / f"{plugin}.tar.gz")

    return {"status": "ok"}, 201


@plugins.route("/plugins/<string:plugin>", methods=["GET", "POST"])
@login_required
def custom_plugin_page(plugin: str):
    with ExitStack() as cleanup:
        return _custom_plugin_page(plugin, cleanup)


def _custom_plugin_page(plugin: str, cleanup: ExitStack):
    if not PLUGIN_NAME_RX.match(plugin):
        return handle_error("Invalid plugin id, (must be between 1 and 64 characters, only letters, numbers, underscores and hyphens)", "plugins")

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

    plugin_id = plugin.upper()
    plugin_name_formatted = plugin_data["name"].replace(" ", "_").upper()
    db_config = DB.get_config()

    def plugin_used(prefix: str = "") -> bool:
        if plugin_id in PLUGINS_SPECIFICS:
            for key, value in PLUGINS_SPECIFICS[plugin_id].items():
                if db_config.get(f"{prefix}{key}", value) != value:
                    return True
        elif db_config.get(f"{prefix}USE_{plugin_id}", db_config.get(f"{prefix}USE_{plugin_name_formatted}", "no")) != "no":
            return True
        return False

    is_metrics_on = db_config.get("USE_METRICS", "yes") != "no"
    is_used = plugin in ALWAYS_USED_PLUGINS or plugin_used() or plugin_data["type"] in ("pro", "ui")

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
        # Try loading from filesystem first
        plugin_fs_path = get_plugin_path(plugin)
        tmp_page_dir = None

        if plugin_fs_path and (plugin_fs_path / "ui").exists():
            # Use the filesystem path directly
            tmp_page_dir = plugin_fs_path / "ui"
            LOGGER.debug(f"Using filesystem path for plugin {plugin}: {tmp_page_dir}")
        else:
            # Fall back to database if not found in filesystem
            page = DB.get_plugin_page(plugin)
            if not page:
                return error_message("The plugin does not have a page"), 404

            # Extract from database blob to temporary location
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
            LOGGER.debug(f"Plugin {plugin} page extracted from database successfully")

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
                    # A registered blueprint without a page endpoint never gets a page, only a blueprint loaded after the UI started needs a restart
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
                template_vars = {**current_app.jinja_env.globals, **getattr(g, "_env", {}), "pre_render": pre_render}
                mask_render_context(template_vars)

                # deepcode ignore Ssti: We trust the plugin template
                plugin_page = (
                    Environment(
                        loader=FileSystemLoader((tmp_page_dir.as_posix() + "/", join(sep, "usr", "share", "bunkerweb", "ui", "templates") + "/")),
                        autoescape=select_autoescape(["html"]),
                    )
                    .from_string(page_content)
                    .render(**template_vars)
                )
            except BaseException:
                LOGGER.exception("An error occurred while rendering the plugin page")
                plugin_page = '<div class="mt-2 mb-2 alert alert-danger text-center" role="alert">An error occurred while rendering the plugin page<br/>See logs for more details</div>'

    return render_template("plugin_page.html", plugin_page=plugin_page, plugin=plugin_data, is_used=is_used, is_metrics=is_metrics_on, pre_render=pre_render)
