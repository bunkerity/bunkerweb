import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from itertools import chain
from json import dumps
from typing import Dict, List, Optional, Tuple
from flask import Blueprint, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import login_required
from regex import sub

from certificate_validation import normalize_pem, uncovered_server_names, validate_certificate_pair  # type: ignore

from app.dependencies import BW_CONFIG, DATA, DB
from app.raw_drafts import (
    RAW_DRAFT_SETTINGS,
    RAW_PRESENT_SETTINGS,
    REDACTED_ENV_PREFIX,
    REDACTED_FORM_FIELD,
    STRUCTURAL_SETTINGS,
    RawDraftSettingsError,
    env_setting_line,
    existing_draft_keys,
    parse_raw_draft_settings,
)

from app.routes.configs import EXPORT_FORMAT_VERSION, apply_imported_configs, flash_import_results, parse_configs_export
from app.routes.utils import (
    ANTIBOT_PROVIDERS,
    ANTIBOT_SETTINGS,
    CUSTOM_CONF_RX,
    extract_file_setting_names,
    handle_error,
    mask_secrets,
    reset_cleared_settings,
    submit_config_task,
    validate_antibot,
    verify_data_in_form,
    wait_applying,
)
from app.utils import (
    LOGGER,
    can_delete_service,
    custom_config_data_matches,
    custom_config_needs_upsert,
    get_blacklisted_settings,
    is_editable_method,
    is_ui_api_method,
)

services = Blueprint("services", __name__)

ZIP_ALLOWED_MEMBERS = frozenset({"services_export.env", "configs_export.json"})
ZIP_MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024  # 20 MB aggregate cap guards against zip bombs.


def _first_service_id(value: object) -> str:
    return next(iter(str(value or "").split()), "")


def _service_aliases(service_ids: List[str]) -> Dict[str, List[str]]:
    """The other server names of each service that has some, in ``SERVER_NAME`` order. The service ID is not repeated."""
    config = DB.get_config(with_drafts=True, filtered_settings=("SERVER_NAME",))
    aliases = {}
    for service_id in service_ids:
        names = config.get(f"{service_id}_SERVER_NAME")
        # Outside multisite there is no per-service key: the global list names the only service.
        if names is None and len(service_ids) == 1:
            names = config.get("SERVER_NAME")
        others = [name for name in dict.fromkeys(str(names or "").split()) if name != service_id]
        if others:
            aliases[service_id] = others
    return aliases


def _settings_catalog() -> dict:
    settings = BW_CONFIG.get_plugins_settings()
    return settings if isinstance(settings, dict) else {}


def _validate_service_antibot(variables: dict, global_config: Optional[dict], drafts: set[str]) -> bool:
    if "USE_ANTIBOT" in variables and "USE_ANTIBOT" not in drafts and variables["USE_ANTIBOT"] not in ANTIBOT_PROVIDERS:
        return True
    if global_config is None:
        global_config = DB.get_config(global_only=True, methods=True, filtered_settings=ANTIBOT_SETTINGS | {"USE_TEMPLATE"})
    effective = {key: global_config[key]["value"] for key in ANTIBOT_SETTINGS if key in global_config}
    template = variables.get("USE_TEMPLATE", global_config.get("USE_TEMPLATE", {}).get("value", ""))
    if template:
        effective.update(DB.get_template_settings(template))
    effective.update({key: variables[key] for key in ANTIBOT_SETTINGS - drafts if key in variables})
    return validate_antibot(effective, _settings_catalog(), _first_service_id(variables["SERVER_NAME"]))


def _numbered_base(key: str, catalog: dict) -> str:
    """The catalog name behind a numbered slot (``REVERSE_PROXY_URL_1`` gives ``REVERSE_PROXY_URL``), ``""`` when ``key`` is not one."""
    base, _, suffix = key.rpartition("_")
    return base if suffix.isdigit() and base in catalog else ""


def _show_template_values(config: dict, template: str, template_values: dict, old_template: str, defaults: dict, *, fresh: bool) -> None:
    """Show in ``config`` what the service has under ``template``: the template's values over the defaults and the global values.

    A value the service sets itself (a non-default method that is not inherited from the global config) is never replaced.
    ``fresh`` is a new service, whose config is the global one and owns nothing yet. The values of the template the
    service had before and that ``template`` does not set go back to their default, or to the global value in ``defaults``;
    a numbered slot that only that template supplied, with no global value of its own, is dropped.
    """

    def owned(entry: dict) -> bool:
        return not fresh and entry.get("method", "default") != "default" and not entry.get("global")

    for key, entry in list(config.items()):
        if not isinstance(entry, dict) or owned(entry) or key == "USE_TEMPLATE":
            continue
        if key in template_values:
            config[key] = entry | {"value": template_values[key], "method": "default", "global": False, "template": template}
        elif old_template and entry.get("template") == old_template:
            if key in defaults:
                config[key] = {k: v for k, v in entry.items() if k != "template"} | {"value": defaults[key], "method": "default"}
            elif _numbered_base(key, defaults):
                del config[key]
    for key, value in template_values.items():
        if key not in config:
            config[key] = {"value": value, "method": "default", "template": template}


def parse_services_export(content: str) -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    services_map: Dict[str, Dict[str, str]] = {}
    errors: List[str] = []

    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            errors.append(f"Line {line_number} is not a valid key/value pair.")
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if "_" not in key:
            errors.append(f"Line {line_number} is missing a service prefix.")
            continue
        service_id, setting = key.split("_", 1)
        if not service_id or not setting:
            errors.append(f"Line {line_number} has an invalid key: {key}.")
            continue
        services_map.setdefault(service_id, {})[setting] = value

    return services_map, errors


@services.route("/services", methods=["GET"])
@login_required
def services_page():
    services_with_configs = sorted({config["service_id"] for config in DB.get_custom_configs(with_drafts=True, with_data=False) if config.get("service_id")})
    db_services = DB.get_services(with_drafts=True)
    return render_template(
        "services.html",
        services=db_services,
        service_aliases=_service_aliases([service["id"] for service in db_services]),
        templates=DB.get_templates(),
        services_with_configs=services_with_configs,
    )


@services.route("/services/", methods=["GET"])
@login_required
def services_redirect():
    return redirect(url_for("services.services_page"))


@services.route("/services/convert", methods=["POST"])
@login_required
def services_convert():
    if DB.readonly:
        return handle_error("Database is in read-only mode", "services")

    verify_data_in_form(
        data={"services": None},
        err_message="Missing services parameter on /services/convert.",
        redirect_url="services",
        next=True,
    )
    verify_data_in_form(
        data={"convert_to": None},
        err_message="Missing convert_to parameter on /services/convert.",
        redirect_url="services",
        next=True,
    )

    services = request.form["services"].split(",")
    if not services:
        return handle_error("No services selected.", "services", True)

    convert_to = request.form["convert_to"]
    if convert_to not in ("online", "draft"):
        return handle_error("Invalid convert_to parameter.", "services", True)
    DATA.load_from_file()

    def convert_services(services: List[str], convert_to: str):
        wait_applying()

        token = DB.get_config_token()
        db_services = DB.get_services(with_drafts=True)
        services_to_convert = set()
        non_editable_services = set()
        non_convertible_services = set()

        for db_service in db_services:
            if db_service["id"] in services:
                if not is_ui_api_method(db_service["method"]):
                    non_editable_services.add(db_service["id"])
                    continue
                if db_service["is_draft"] == (convert_to == "draft"):
                    non_convertible_services.add(db_service["id"])
                    continue
                services_to_convert.add(db_service["id"])

        for non_editable_service in non_editable_services:
            DATA["TO_FLASH"].append({"content": f"Service {non_editable_service} is not a UI/API service and will not be converted.", "type": "error"})

        for non_convertible_service in non_convertible_services:
            DATA["TO_FLASH"].append(
                {"content": f"Service {non_convertible_service} is already a {convert_to} service and will not be converted.", "type": "error"}
            )

        if not services_to_convert:
            DATA["TO_FLASH"].append({"content": "All selected services could not be found, are not UI/API services or are already converted.", "type": "error"})
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        db_config = DB.get_config(with_drafts=True)
        if convert_to == "online":
            catalog = _settings_catalog()
            for service in services_to_convert:
                effective = {key: db_config.get(f"{service}_{key}", db_config.get(key, "")) for key in ANTIBOT_SETTINGS}
                if not validate_antibot(effective, catalog, service):
                    DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                    return
        for service in services_to_convert:
            db_config[f"{service}_IS_DRAFT"] = "yes" if convert_to == "draft" else "no"

        ret = DB.save_config(db_config, "ui", changed=True, config_token=token)
        if isinstance(ret, str):
            DATA["TO_FLASH"].append({"content": ret, "type": "error"})
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return
        DATA["TO_FLASH"].append({"content": f"Converted to \"{convert_to.title()}\" services: {', '.join(services_to_convert)}", "type": "success"})

    submit_config_task(convert_services, services, convert_to)

    return redirect(
        url_for(
            "loading",
            next=url_for("services.services_page"),
            message=f"Converting service{'s' if len(services) > 1 else ''} {', '.join(services)} to {convert_to}",
        )
    )


@services.route("/services/delete", methods=["POST"])
@login_required
def services_delete():
    if DB.readonly:
        return handle_error("Database is in read-only mode", "services")

    verify_data_in_form(
        data={"services": None},
        err_message="Missing services parameter on /services/delete.",
        redirect_url="services",
        next=True,
    )
    services = request.form["services"].split(",")
    if not services:
        return handle_error("No services selected.", "services", True)
    DATA.load_from_file()

    def delete_services(services: List[str]):
        wait_applying()

        token = DB.get_config_token()
        db_config = BW_CONFIG.get_config(methods=False, with_drafts=True)
        db_services = DB.get_services(with_drafts=True)
        all_drafts = True
        services_to_delete = set()
        autoconf_drafts_to_delete = set()
        non_deletable_services = set()

        non_deletable_reasons: Dict[str, str] = {}
        for db_service in db_services:
            if db_service["id"] in services:
                if not can_delete_service(db_service):
                    non_deletable_services.add(db_service["id"])
                    if db_service["method"] == "autoconf":
                        non_deletable_reasons[db_service["id"]] = "online autoconf service (convert it to draft first)"
                    else:
                        non_deletable_reasons[db_service["id"]] = "not a UI/API service"
                    continue
                if not db_service["is_draft"]:
                    all_drafts = False
                services_to_delete.add(db_service["id"])
                if db_service["method"] == "autoconf" and db_service["is_draft"]:
                    autoconf_drafts_to_delete.add(db_service["id"])

        for non_deletable_service in non_deletable_services:
            reason = non_deletable_reasons.get(non_deletable_service, "not a UI/API service")
            DATA["TO_FLASH"].append({"content": f"Service {non_deletable_service} is {reason} and will not be deleted.", "type": "error"})

        if not services_to_delete:
            DATA["TO_FLASH"].append({"content": "All selected services could not be found or are not UI/API services.", "type": "error"})
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        db_config["SERVER_NAME"] = " ".join([service["id"] for service in db_services if service["id"] not in services_to_delete])
        new_env = db_config.copy()

        for setting in db_config:
            for service in services_to_delete:
                if setting.startswith(f"{service}_"):
                    del new_env[setting]

        ret = BW_CONFIG.gen_conf(new_env, [], check_changes=not all_drafts, config_token=token, delete_autoconf_drafts=autoconf_drafts_to_delete)
        if isinstance(ret, str):
            DATA["TO_FLASH"].append({"content": ret, "type": "error"})
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return
        DATA["TO_FLASH"].append({"content": f"Deleted service{'s' if len(services_to_delete) > 1 else ''}: {', '.join(services_to_delete)}", "type": "success"})

    submit_config_task(delete_services, services)

    return redirect(
        url_for(
            "loading",
            next=url_for("services.services_page"),
            message=f"Deleting service{'s' if len(services) > 1 else ''} {', '.join(services)}",
        )
    )


@services.route("/services/validate-certificate", methods=["POST"])
@login_required
def services_validate_certificate():
    """Check a custom certificate/key pair before the service is saved.

    Custom certificates are loaded at runtime by ssl_certificate_by_lua, so a bad
    pair does not fail nginx -t: it logs one line and the service falls back to the
    default certificate. Without this the operator's first signal is a browser
    warning. Nothing is stored here, the pair only reaches the same validator the
    scheduler job uses.
    """
    cert_data = request.form.get("cert", "")
    key_data = request.form.get("key", "")
    if not cert_data or not key_data:
        return jsonify({"ok": False, "error": "Both the certificate and the key are required.", "warnings": []}), 400

    cert_pem, error = normalize_pem(cert_data, "cert")
    if not cert_pem:
        return jsonify({"ok": False, "error": error, "warnings": []})

    key_pem, error = normalize_pem(key_data, "key")
    if not key_pem:
        return jsonify({"ok": False, "error": error, "warnings": []})

    result = validate_certificate_pair(cert_pem, key_pem)

    # Only meaningful on a service, the global config has no single server name.
    server_names = request.form.get("server_name", "").split()
    if result["ok"] and server_names:
        uncovered = uncovered_server_names(result, server_names)
        if uncovered:
            result["warnings"].append(f"Certificate does not cover {', '.join(uncovered)}.")

    return jsonify(result)


@services.route("/services/<string:service>", methods=["GET", "POST"])
@login_required
def services_service_page(service: str):
    if request.method == "POST":
        if DB.readonly:
            return handle_error("Database is in read-only mode", "services")
        if REDACTED_FORM_FIELD in request.form:
            return handle_error("Redacted settings cannot be saved. Reload the page with write access and try again.", "services", True)
        token = DB.get_config_token()
    services = BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",))["SERVER_NAME"].split()
    service_exists = service in services

    if service != "new" and not service_exists:
        return redirect(url_for("services.services_page"))

    if request.method == "POST":
        DATA.load_from_file()

        # Check variables
        variables = request.form.to_dict().copy()
        del variables["csrf_token"]
        file_setting_names = extract_file_setting_names(variables)

        mode = request.args.get("mode", "easy")
        clone = request.args.get("clone", "")
        raw_draft_value = variables.pop(RAW_DRAFT_SETTINGS, None)
        raw_present_value = variables.pop(RAW_PRESENT_SETTINGS, None)

        if mode != "raw" and (raw_draft_value is not None or raw_present_value is not None):
            return handle_error("Setting draft metadata is only accepted in raw mode.", "services", True)

        if mode == "raw":
            if raw_present_value is None:
                return handle_error("Missing RAW_PRESENT_SETTINGS metadata.", "services", True)
            server_name = _first_service_id(variables.get("SERVER_NAME", variables.get("OLD_SERVER_NAME", "")))
            for variable, value in variables.copy().items():
                if variable.endswith("_SERVER_NAME") and variable != "OLD_SERVER_NAME":
                    server_name = _first_service_id(value)
            if service != "new":
                server_name = _first_service_id(variables.get("SERVER_NAME", "")) or service
            source_services = tuple(dict.fromkeys(filter(None, (service, variables.get("OLD_SERVER_NAME", ""), server_name))))
            for variable in variables.copy():
                for source_service in source_services:
                    prefix = f"{source_service}_"
                    if variable.startswith(prefix):
                        variables[variable.replace(prefix, "", 1)] = variables.pop(variable)
                        break
            source_service = clone if service == "new" and clone else service if service != "new" else ""
            saved_draft_config = DB.get_config(methods=True, with_drafts=True, with_setting_drafts=True, service=source_service) if source_service else {}
            saved_draft_keys = existing_draft_keys(saved_draft_config if isinstance(saved_draft_config, dict) else {})
        else:
            source_services = ()
            saved_draft_keys = ()

        if service == "new":
            name = _first_service_id(variables.get("SERVER_NAME"))
            for other in services:
                if name and (name.startswith(f"{other}_") or other.startswith(f"{name}_")):
                    return handle_error(f"Service IDs {name} and {other} share a settings prefix", "services")

        is_draft = variables.pop("IS_DRAFT", "no") == "yes"

        draft_settings = None
        if mode == "raw":
            target_service = _first_service_id(variables.get("SERVER_NAME", "")) or (service if service != "new" else "")
            try:
                draft_settings = parse_raw_draft_settings(
                    raw_draft_value,
                    posted_keys=set(variables),
                    service=target_service or None,
                    source_services=source_services,
                    present_value=raw_present_value,
                    existing_draft_keys=saved_draft_keys,
                    settings=_settings_catalog(),
                )
            except RawDraftSettingsError as error:
                return handle_error(str(error), "services", True)

        def update_service(
            service: str,
            variables: Dict[str, str],
            is_draft: bool,
            mode: str,
            clone: str,
            file_setting_names: Dict[str, str],
            draft_settings: Optional[Dict[str, Optional[bool]]],
        ):
            wait_applying()

            if mode == "easy" and not BW_CONFIG._Config__ignore_regex_check:
                # An emptied field the setting cannot hold empty takes its default, like typing the default would.
                # Without it check_variables rejects the empty value and the whole save is dropped.
                reset_cleared_settings(variables, BW_CONFIG.get_plugins_settings())

            continuity_draft_settings: Dict[str, bool] = {}
            source_draft_config: Dict[str, dict] = {}
            preserved_draft_edits: set[str] = set()
            if clone and service == "new":
                source_draft_config = DB.get_config(methods=True, with_drafts=True, with_setting_drafts=True, service=clone)
                cloned_service_config = {
                    k: v
                    for k, v in DB.get_config(
                        methods=False,
                        with_drafts=True,
                        service=clone,
                    ).items()
                }
                clone_prefix = f"{clone}_"

                for key, value in cloned_service_config.items():
                    # Strip the clone service prefix from keys so they are recognized as valid setting names
                    stripped_key = key.removeprefix(clone_prefix)
                    if stripped_key in variables or stripped_key in ("SERVER_NAME", "OLD_SERVER_NAME", "IS_DRAFT", "USE_UI"):
                        continue

                    variables[stripped_key] = value.get("value", "") if isinstance(value, dict) else value

                for key, setting in source_draft_config.items():
                    if isinstance(setting, dict) and setting.get("is_draft") and key not in STRUCTURAL_SETTINGS:
                        continuity_draft_settings[key] = True
                        retained_file_name = str(setting.get("file_name", "") or "").strip()
                        if retained_file_name:
                            file_setting_names.setdefault(key, retained_file_name)

            # Edit check fields and remove already existing ones
            if service != "new":
                db_config = DB.get_config(methods=True, with_drafts=True, service=service)
            else:
                db_config = DB.get_config(global_only=True, methods=True)

            if service != "new":
                source_draft_config = DB.get_config(methods=True, with_drafts=True, with_setting_drafts=True, service=service)
                for key, setting in source_draft_config.items():
                    if isinstance(setting, dict) and setting.get("is_draft") and key not in STRUCTURAL_SETTINGS:
                        continuity_draft_settings[key] = True
                        retained_file_name = str(setting.get("file_name", "") or "").strip()
                        if retained_file_name:
                            file_setting_names.setdefault(key, retained_file_name)

            effective_draft_config = db_config
            if clone and service == "new":
                effective_draft_config = DB.get_config(methods=True, with_drafts=True, service=clone)

            def _entry_value(config: dict, key: str):
                value = config.get(key, {"value": None})
                return value.get("value") if isinstance(value, dict) else value

            def _is_draft(config: dict, key: str) -> bool:
                value = config.get(key, {})
                return isinstance(value, dict) and bool(value.get("is_draft"))

            service_method = db_config.get("SERVER_NAME", {}).get("method", "ui") if service != "new" else "ui"
            override_method = service_method if is_editable_method(service_method) else "ui"

            was_draft = db_config.get("IS_DRAFT", {"value": "no"})["value"] == "yes"

            # OLD_SERVER_NAME is a form field; use the database value so a
            # forged hidden field cannot redirect this edit to another service.
            variables.pop("OLD_SERVER_NAME", None)
            old_server_name = db_config.get("SERVER_NAME", {}).get("value", service) if service != "new" else ""

            def _draft_setting_name(full_key: str) -> str:
                setting = full_key
                for candidate in filter(None, (_first_service_id(variables.get("SERVER_NAME", "")), service, old_server_name)):
                    prefix = f"{candidate}_"
                    if setting.startswith(prefix):
                        return setting.removeprefix(prefix)
                return setting

            if mode != "raw":
                for setting, metadata in source_draft_config.items():
                    if not isinstance(metadata, dict) or not metadata.get("is_draft") or setting in STRUCTURAL_SETTINGS:
                        continue
                    if setting in variables:
                        if variables[setting] != _entry_value(effective_draft_config, setting):
                            preserved_draft_edits.add(setting)
                    variables[setting] = metadata.get("value", "")
                    if setting in file_setting_names:
                        effective_file_name = str(effective_draft_config.get(setting, {}).get("file_name", "") or "").strip()
                        if file_setting_names[setting] != effective_file_name:
                            preserved_draft_edits.add(setting)
                    if setting in file_setting_names or metadata.get("file_name") is not None:
                        # Preserve the draft row's filename even when the form
                        # posted the effective fallback filename. This matters
                        # when a clone/rename creates the replacement row.
                        file_setting_names[setting] = str(metadata.get("file_name", "") or "").strip()
            # A template change must not pin what the old template or the defaults gave: the rows stored with the
            # "default" method are derived values, the new template and the defaults supply them again.
            template_unchanged = db_config.get("USE_TEMPLATE", {}).get("value", "") == variables.get("USE_TEMPLATE", "") if service != "new" else True

            db_custom_configs = {}
            all_custom_configs = DB.get_custom_configs(with_drafts=True, as_dict=True)
            removed_custom_configs: set[str] = set()
            new_configs = set()
            configs_changed = False

            if mode == "easy":
                db_custom_configs = all_custom_configs.copy()

                for variable, value in variables.copy().items():
                    conf_match = CUSTOM_CONF_RX.match(variable)
                    if conf_match:
                        del variables[variable]
                        key = f"{conf_match['type'].lower()}_{conf_match['name']}"
                        value = value.replace("\r\n", "\n").strip().encode("utf-8")

                        new_configs.add(key)
                        db_custom_config = db_custom_configs.get(f"{service}_{key}", {"data": None, "method": override_method, "is_draft": False})

                        if db_custom_config["data"] is not None and custom_config_data_matches(value, db_custom_config["data"]):
                            continue

                        if not is_editable_method(db_custom_config["method"]) and db_custom_config["template"] != variables.get("USE_TEMPLATE", ""):
                            DATA["TO_FLASH"].append(
                                {
                                    "content": (
                                        f"The template Custom config {key} cannot be edited because it has been created via the {db_custom_config['method']} method."
                                    ),
                                    "type": "error",
                                }
                            )
                            continue
                        configs_changed = True
                        db_custom_configs[f"{service}_{key}"] = {
                            "service_id": variables.get("SERVER_NAME", old_server_name).split(" ")[0],
                            "type": conf_match["type"].lower(),
                            "name": conf_match["name"],
                            "data": value,
                            "method": override_method,
                            "is_draft": db_custom_config.get("is_draft", False),
                        }

                if service != "new":
                    for setting, value in db_config.items():
                        if setting in variables or (value.get("method") == "default" and not template_unchanged):
                            continue
                        variables[setting] = value["value"]

                for db_custom_config, data in db_custom_configs.copy().items():
                    if data["method"] == "default" and data["template"]:
                        LOGGER.debug(f"Removing default custom config {db_custom_config} because it is not used anymore.")
                        removed_custom_configs.add(db_custom_config)
                        del db_custom_configs[db_custom_config]
                        continue

                    if db_custom_config.startswith(f"{service}_") and db_custom_config.replace(f"{service}_", "", 1) not in new_configs and data["template"]:
                        LOGGER.debug(f"Removing custom config {db_custom_config} because it is not used anymore.")
                        configs_changed = True
                        removed_custom_configs.add(db_custom_config)
                        del db_custom_configs[db_custom_config]
                        continue

                    db_custom_configs[db_custom_config] = {
                        "service_id": data["service_id"],
                        "type": data["type"],
                        "name": data["name"],
                        "data": data["data"],
                        "method": data["method"],
                        "is_draft": data.get("is_draft", False),
                    }
                    if "checksum" in data:
                        db_custom_configs[db_custom_config]["checksum"] = data["checksum"]

            for db_custom_config, data in all_custom_configs.items():
                if data.get("method") == "default" and data.get("template"):
                    removed_custom_configs.add(db_custom_config)

            # Defense-in-depth: in advanced/raw modes the form may omit keys (multi-value
            # rebuild dropping a suffix, conditional Jinja branch, plugin tab not in DOM,
            # JS race). Without this restoration the cleanup pass in Database.save_config
            # would delete the corresponding DB rows. Only restore values whose method is
            # NOT editable from the UI — legitimate user clears of a ui-method setting
            # still go through (the form rebuild posts an empty value, not absence).
            # Skip transient/form-managed keys plus the existing blacklist.
            restore_skip = get_blacklisted_settings() | {"SERVER_NAME", "OLD_SERVER_NAME", "USE_TEMPLATE", "USE_UI"}
            if service != "new" and mode != "easy":
                for setting, value in db_config.items():
                    if setting in variables or setting in restore_skip:
                        continue
                    setting_method = value.get("method")
                    if not is_editable_method(setting_method, allow_default=False):
                        # Don't carry old-template values or bare defaults forward when switching templates.
                        if setting_method == "default" and not template_unchanged:
                            continue
                        variables[setting] = value["value"]

            variables_to_check = variables.copy()
            has_file_name_changes = False

            for variable, value in variables.items():
                # Simple/Advanced values are rendered from the effective config. A
                # saved draft is intentionally kept out of the ordinary change set
                # after its attempted edit was restored above; otherwise the
                # retained draft value would look like a new edit on every save.
                if mode != "raw" and _is_draft(source_draft_config, variable):
                    del variables_to_check[variable]
                    continue
                comparison_config = source_draft_config if mode == "raw" and _is_draft(source_draft_config, variable) else db_config
                if value == _entry_value(comparison_config, variable):
                    del variables_to_check[variable]

            for setting_name, file_name in file_setting_names.items():
                if mode != "raw" and _is_draft(source_draft_config, setting_name):
                    continue
                file_config = source_draft_config if _is_draft(source_draft_config, setting_name) else db_config
                current_file_name = str(file_config.get(setting_name, {}).get("file_name", "") or "").strip()
                if file_name != current_file_name:
                    has_file_name_changes = True
                    break

            validation_variables = variables_to_check.copy()
            draft_value_keys = set()
            if mode == "raw":
                for full_key, desired in (draft_settings or {}).items():
                    setting = _draft_setting_name(full_key)
                    current_is_draft = _is_draft(source_draft_config, setting)
                    state_changed = (desired is None and current_is_draft) or (desired is not None and bool(desired) != current_is_draft)
                    metadata = source_draft_config.get(setting, {})
                    # A setting with no stored row has no method yet: it is a default, and drafting it is
                    # exactly how a new value gets staged from the RAW editor.
                    if state_changed and isinstance(metadata, dict) and not is_editable_method(metadata.get("method") or "default", allow_default=True):
                        DATA["TO_FLASH"].append(
                            {
                                "content": f"Setting {setting} cannot change draft state because it is managed by the {metadata.get('method')} method.",
                                "type": "error",
                            }
                        )
                        DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                        return

                    value_changed = setting in variables and variables[setting] != _entry_value(source_draft_config, setting)
                    needs_value_validation = (desired is True and (state_changed or value_changed)) or (desired is False and current_is_draft)
                    if needs_value_validation:
                        draft_value_keys.add(setting)
                        if setting in variables:
                            validation_variables.setdefault(setting, variables[setting])

            variables = BW_CONFIG.check_variables(variables, db_config, validation_variables, new=service == "new", threaded=True)

            invalid_draft_values = []
            for full_key in draft_settings or {}:
                setting = _draft_setting_name(full_key)
                if setting in draft_value_keys and setting not in variables:
                    invalid_draft_values.append(setting)
            # Rejected values must not reach the save, which treats missing keys as deletions.
            if invalid_draft_values or validation_variables.keys() - variables.keys():
                DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                return

            draft_state_changed = False
            for full_key, desired in (draft_settings or {}).items():
                setting = _draft_setting_name(full_key)
                current = _is_draft(source_draft_config, setting)
                if (desired is None and current) or (desired is not None and bool(desired) != current):
                    draft_state_changed = True

            no_removed_settings = True
            blacklist = get_blacklisted_settings()
            for setting in db_config:
                if setting not in blacklist and setting not in variables:
                    no_removed_settings = False
                    break

            if (
                no_removed_settings
                and service != "new"
                and was_draft == is_draft
                and not variables_to_check
                and not draft_state_changed
                and not configs_changed
                and not has_file_name_changes
            ):
                draft_notice = " Draft settings remain unchanged; activate or edit them in Raw mode." if preserved_draft_edits else ""
                DATA["TO_FLASH"].append(
                    {
                        "content": (
                            f"The service {service} was not edited because no values{' or custom configs' if mode == 'easy' else ''} were changed.{draft_notice}"
                        ),
                        "type": "warning",
                    }
                )
                DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                return

            # A blank name can skip check_variables: on the first service it equals the empty global.
            if not _first_service_id(variables.get("SERVER_NAME")):
                if service == "new":
                    DATA["TO_FLASH"].append({"content": "The service was not created because the server name was not provided.", "type": "error"})
                    DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                    return
                variables["SERVER_NAME"] = old_server_name

            # Build the final custom config map taking into account removals and additions
            new_server_name = variables.get("SERVER_NAME", "").split(" ")[0]
            old_server_name_splitted = old_server_name.split()
            old_server_id = old_server_name_splitted[0] if old_server_name_splitted and old_server_name_splitted[0] else service
            renamed_service = service != "new" and new_server_name and new_server_name != old_server_id

            final_custom_configs: dict[str, dict] = {}
            for key, data in all_custom_configs.items():
                if key in removed_custom_configs:
                    continue

                # If this config belongs to the service being renamed, rewrite it
                if renamed_service and key.startswith(f"{old_server_id}_"):
                    new_key = key.replace(f"{old_server_id}_", f"{new_server_name}_", 1)
                    final_custom_configs[new_key] = data | {"service_id": new_server_name}
                    continue

                final_custom_configs[key] = data

            # Apply changes from the current edit session (db_custom_configs overrides base)
            for key, data in db_custom_configs.items():
                target_key = key
                target_data = data
                if renamed_service and key.startswith(f"{service}_"):
                    target_key = key.replace(f"{service}_", f"{new_server_name}_", 1)
                    target_data = data | {"service_id": new_server_name}
                final_custom_configs[target_key] = target_data

            custom_config_changes = []
            if renamed_service and mode == "easy":
                old_custom_configs = {
                    (data["type"].replace("-", "_"), data["name"]): data for data in all_custom_configs.values() if data.get("service_id") == old_server_id
                }
                for config_name in new_configs:
                    config = db_custom_configs.get(f"{service}_{config_name}")
                    if config is None:
                        continue
                    original = old_custom_configs.get((config["type"].replace("-", "_"), config["name"]))
                    if not custom_config_needs_upsert(config, original):
                        continue
                    custom_config_changes.append(
                        {
                            "type": config["type"],
                            "name": config["name"],
                            "config": config | {"service_id": new_server_name},
                        }
                    )

            save_draft_settings = dict(draft_settings) if draft_settings is not None else None
            if continuity_draft_settings and (renamed_service or (service == "new" and clone)):
                continuity = {f"{new_server_name}_{key}": state for key, state in continuity_draft_settings.items()}
                if save_draft_settings is None:
                    save_draft_settings = continuity
                else:
                    continuity.update(save_draft_settings)
                    save_draft_settings = continuity

            if renamed_service:
                # The rename moves the rows of old_server_id, so it must be the service being edited.
                if old_server_id != service:
                    DATA["TO_FLASH"].append(
                        {
                            "content": f"Service {service} has an inconsistent SERVER_NAME ({old_server_id}) and cannot be renamed from the Web UI.",
                            "type": "error",
                        }
                    )
                    DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                    return

                service_metadata = next((item for item in DB.get_services(with_drafts=True) if item["id"] == service), None)
                service_owner_method = service_metadata["method"] if service_metadata else service_method
                if not is_editable_method(service_owner_method):
                    DATA["TO_FLASH"].append(
                        {
                            "content": f"Service {old_server_id} is managed by the {service_owner_method} method and cannot be renamed from the Web UI.",
                            "type": "error",
                        }
                    )
                    DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                    return

            if not is_draft:
                # The form also carries retained drafts. Only their template/global fallback is active.
                drafts = {
                    key for key in ANTIBOT_SETTINGS if (draft_settings or {}).get(f"{new_server_name}_{key}", _is_draft(source_draft_config, key)) is not False
                }
                if not _validate_service_antibot(variables, db_config if service == "new" else None, drafts):
                    DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                    return

            if service == "new":
                old_server_name = variables["SERVER_NAME"]
                operation, error = BW_CONFIG.new_service(
                    variables,
                    is_draft=is_draft,
                    override_method=override_method,
                    file_name_map=file_setting_names,
                    draft_settings=save_draft_settings,
                    config_token=token,
                )
            else:
                operation, error = BW_CONFIG.edit_service(
                    old_server_name,
                    variables,
                    check_changes=(was_draft != is_draft or not is_draft),
                    is_draft=is_draft,
                    override_method=override_method,
                    file_name_map=file_setting_names,
                    draft_settings=save_draft_settings,
                    custom_config_changes=custom_config_changes if renamed_service else None,
                    config_token=token,
                )

            if error:
                DATA["TO_FLASH"].append(
                    {"content": operation, "type": "error" if renamed_service else ("warning" if operation.endswith("already exists.") else "error")}
                )
                DATA["CONFIG_CHANGED"] = False
                return

            # Save non-rename edits using the existing method-owned batch path.
            if not renamed_service and (configs_changed or new_configs):
                config_error = DB.save_custom_configs(
                    final_custom_configs.values(),
                    override_method,
                    changed=service != "new" and (was_draft != is_draft or not is_draft),
                )
                if config_error:
                    DATA["TO_FLASH"].append({"content": f"An error occurred while saving the custom configs: {config_error}", "type": "error"})
                    DATA["CONFIG_CHANGED"] = False
                    return

            operation = f"Configuration successfully {'created' if service == 'new' else 'saved'} for service {variables['SERVER_NAME'].split(' ')[0]}."
            DATA["TO_FLASH"].append({"content": operation, "type": "success"})
            if preserved_draft_edits:
                DATA["TO_FLASH"].append({"content": "Draft settings remain unchanged; activate or edit them in Raw mode.", "type": "warning"})
            DATA["TO_FLASH"].append({"content": "The Scheduler will be in charge of applying the changes.", "type": "success", "save": False})

        submit_config_task(update_service, service, variables.copy(), is_draft, mode, clone, file_setting_names, draft_settings)

        new_service = False
        if service == "new":
            if not _first_service_id(variables.get("SERVER_NAME")):
                return redirect(url_for("loading", next=url_for("services.services_page")))
            new_service = True
            service = _first_service_id(variables["SERVER_NAME"])

        arguments = {}
        if mode != "easy":
            arguments["mode"] = mode
        if request.args.get("type", "all") != "all":
            arguments["type"] = request.args["type"]

        return redirect(
            url_for(
                "loading",
                next=(
                    url_for(
                        "services.services_service_page",
                        service=service,
                    )
                    + f"?{'&'.join([f'{k}={v}' for k, v in arguments.items()])}"
                    if new_service or variables.get("SERVER_NAME", "").split(" ")[0] == variables.get("OLD_SERVER_NAME", "").split(" ")[0]
                    else url_for("services.services_page")
                ),
                message=f"{'Creating' if new_service else 'Saving'} configuration for {'draft ' if is_draft else ''}service {service}",
            )
        )

    mode = request.args.get("mode", "easy")
    search_type = request.args.get("type", "all")
    db_templates = DB.get_templates()
    used_dom_ids = set()

    for template_id, template_data in db_templates.items():
        dom_id = sub(r"[^0-9A-Za-z_-]+", "-", template_id).strip("-")
        if not dom_id:
            dom_id = "template"

        base_dom_id = dom_id
        suffix = 2
        while dom_id in used_dom_ids:
            dom_id = f"{base_dom_id}-{suffix}"
            suffix += 1

        used_dom_ids.add(dom_id)
        template_data["dom_id"] = dom_id

    db_custom_configs = DB.get_custom_configs(with_drafts=True, as_dict=True)
    clone = None
    raw_draft_config = None
    if service == "new":
        clone = request.args.get("clone", "")
        db_config = DB.get_config(global_only=True, methods=True)
        if clone:
            for key, setting in DB.get_config(methods=True, with_drafts=True, service=clone).items():
                original_value = db_config.get(key, {}).get("value")
                db_config[key] = setting | {"clone": original_value != setting.get("value")}
            db_config["SERVER_NAME"].update({"value": "", "clone": False})
            db_config["USE_UI"].update({"value": "no", "clone": False})
            for key, value in DB.get_custom_configs(with_drafts=True, as_dict=True).items():
                if key.startswith(f"{clone}_"):
                    db_custom_configs[key.replace(f"{clone}_", f"{service}_", 1)] = value
            raw_draft_config = DB.get_config(methods=True, with_drafts=True, with_setting_drafts=True, service=clone)
        else:
            # A new service has no service-owned rows yet. Use effective global
            # values as its RAW baseline so a global draft is not accidentally
            # materialized as a service override during cloning/creation.
            raw_draft_config = DB.get_config(global_only=True, methods=True, with_drafts=True)
    else:
        db_config = DB.get_config(methods=True, with_drafts=True, service=service)
        raw_draft_config = DB.get_config(methods=True, with_drafts=True, with_setting_drafts=True, service=service)

    # The template is one choice for the whole page, whatever the mode. An existing service (or the source of a clone)
    # opens on its stored template, "" when it has none. A new service opens on `low` when it arrives on Easy and on no
    # template when it is opened directly on Advanced or Raw. `?template=<id>` picks one, `?template=` picks none.
    stored_template = db_config.get("USE_TEMPLATE", {}).get("value", "") if (service != "new" or clone) else ""
    if "template" in request.args:
        template = request.args["template"]
        if template and (template not in db_templates or template == "ui") and template != stored_template:
            template = stored_template if service != "new" else ""
    elif service != "new" or clone:
        template = stored_template
    else:
        template = "low" if mode == "easy" and "low" in db_templates else ""

    # Advanced and Raw show what the service has once saved: the chosen template's values over the defaults and the
    # global values. The values a service sets itself keep winning over the template.
    template_values = {}
    if template and template != "ui" and template in db_templates:
        template_values = db_templates[template].get("settings", {})
    if template != stored_template or service == "new":
        # What the service has once the old template's rows are gone: the effective global value, else the plugin default.
        defaults = {key: data.get("default", "") for key, data in _settings_catalog().items()}
        if stored_template:
            global_config = DB.get_config(global_only=True, methods=True)
            defaults |= {
                key: entry["value"]
                for key, entry in global_config.items()
                if (key in defaults or _numbered_base(key, defaults)) and isinstance(entry, dict) and "value" in entry
            }
        for view in (db_config, raw_draft_config):
            if view is not None:
                _show_template_values(view, template, template_values, stored_template, defaults, fresh=service == "new" and not clone)

    return render_template(
        "service_settings.html",
        config=db_config,
        templates=db_templates,
        configs=db_custom_configs,
        clone=clone,
        mode=mode,
        type=search_type,
        current_template=template,
        stored_template=stored_template,
        template_values=template_values if service == "new" else {},
        raw_draft_config=raw_draft_config,
    )


@services.route("/services/export", methods=["GET"])
@login_required
def services_service_export():
    services = request.args.get("services", "").split(",")
    if not services:
        return handle_error("No services selected.", "services", True)

    include_configs = request.args.get("include_configs", "").lower() in ("1", "yes", "true", "on")

    db_config = mask_secrets(BW_CONFIG.get_config(methods=False, with_drafts=True), flat=True)

    def export_service(service: str) -> List[str]:
        if service not in db_config["SERVER_NAME"].split():
            return [f"# Configuration for {service} not found\n\n"]

        lines = [f"# Configuration for {service}\n"]
        for setting in db_config:
            if setting.startswith(f"{service}_"):
                lines.append(env_setting_line(setting, db_config[setting]) + "\n")
        lines.append("\n")
        return lines

    with ThreadPoolExecutor() as executor:
        futures = executor.map(export_service, services)
        env_lines = list(chain.from_iterable(futures))

    if not env_lines:
        return handle_error("No services to export.", "services", True)

    env_bytes = "".join(env_lines).encode("utf-8")

    if not include_configs:
        return send_file(BytesIO(env_bytes), mimetype="text/plain", as_attachment=True, download_name="services_export.env")

    selected_services = {service for service in services if service}
    db_configs = DB.get_custom_configs(with_drafts=True, with_data=True)
    configs_payload: List[Dict] = []
    for db_config_row in db_configs:
        service_id = db_config_row.get("service_id") or None
        if service_id not in selected_services:
            continue
        raw_data = db_config_row.get("data", b"") or b""
        if isinstance(raw_data, bytes):
            try:
                data_str = raw_data.decode("utf-8")
            except UnicodeDecodeError:
                data_str = raw_data.decode("utf-8", errors="replace")
        else:
            data_str = str(raw_data)
        configs_payload.append(
            {
                "service_id": service_id,
                "type": db_config_row["type"].strip().replace("-", "_").lower(),
                "name": db_config_row["name"],
                "data": data_str,
                "is_draft": bool(db_config_row.get("is_draft", False)),
            }
        )

    configs_doc = {
        "version": EXPORT_FORMAT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "configs": configs_payload,
    }

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr("services_export.env", env_bytes)
        zip_file.writestr("configs_export.json", dumps(configs_doc, indent=2, ensure_ascii=False))
    zip_buffer.seek(0)
    return send_file(zip_buffer, mimetype="application/zip", as_attachment=True, download_name="services_export.zip")


@services.route("/services/import", methods=["POST"])
@login_required
def services_service_import():
    if DB.readonly:
        return handle_error("Database is in read-only mode", "services")

    services_file = request.files.get("services_file")
    if not services_file or not services_file.filename:
        return handle_error("No services file uploaded.", "services", True)

    raw_bytes = services_file.read()
    is_zip = raw_bytes.startswith(b"PK\x03\x04") or (services_file.filename or "").lower().endswith(".zip")

    env_content: Optional[str] = None
    parsed_configs: List[Dict] = []
    configs_parse_errors: List[str] = []

    if is_zip:
        try:
            zip_buffer = BytesIO(raw_bytes)
            with zipfile.ZipFile(zip_buffer, "r") as zip_file:
                entries = {zinfo.filename: zinfo for zinfo in zip_file.infolist() if zinfo.filename in ZIP_ALLOWED_MEMBERS}
                if not entries:
                    return handle_error(
                        "The uploaded archive must contain services_export.env and/or configs_export.json.",
                        "services",
                        True,
                    )
                total_uncompressed = sum(zinfo.file_size for zinfo in entries.values())
                if total_uncompressed > ZIP_MAX_UNCOMPRESSED_BYTES or any(zinfo.file_size > ZIP_MAX_UNCOMPRESSED_BYTES for zinfo in entries.values()):
                    return handle_error("Refusing to extract the archive: uncompressed size exceeds the safety limit.", "services", True)
                env_zinfo = entries.get("services_export.env")
                if env_zinfo is not None:
                    try:
                        env_content = zip_file.read(env_zinfo).decode("utf-8")
                    except UnicodeDecodeError:
                        return handle_error("Invalid encoding for services_export.env inside the archive.", "services", True)
                json_zinfo = entries.get("configs_export.json")
                if json_zinfo is not None:
                    try:
                        configs_raw = zip_file.read(json_zinfo).decode("utf-8")
                    except UnicodeDecodeError:
                        return handle_error("Invalid encoding for configs_export.json inside the archive.", "services", True)
                    parsed_configs, configs_parse_errors = parse_configs_export(configs_raw)
        except zipfile.BadZipFile:
            return handle_error("Uploaded file is not a valid zip archive.", "services", True)
    else:
        try:
            env_content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return handle_error("Invalid file encoding. Please upload a UTF-8 file.", "services", True)

    services_map: Dict[str, Dict[str, str]] = {}
    parse_errors: List[str] = []
    if env_content:
        if any(line.lstrip().startswith(REDACTED_ENV_PREFIX) for line in env_content.splitlines()):
            return handle_error("The export contains redacted settings and cannot be imported.", "services", True)
        services_map, parse_errors = parse_services_export(env_content)

    if not services_map and not parsed_configs and not configs_parse_errors:
        return handle_error("No services or custom configurations found in the import file.", "services", True)

    overwrite_configs = request.form.get("overwrite_configs", "no") == "yes"

    DATA.load_from_file()

    def import_services(
        services_map: Dict[str, Dict[str, str]],
        parse_errors: List[str],
        parsed_configs: List[Dict],
        configs_parse_errors: List[str],
        overwrite_configs: bool,
    ):
        wait_applying()

        for error in parse_errors:
            DATA["TO_FLASH"].append({"content": f"Import warning: {error}", "type": "error"})

        existing_services = {service["id"] for service in DB.get_services(with_drafts=True)}
        base_config = DB.get_config(global_only=True, methods=True)
        created = []
        skipped = []
        failed = []

        for service_id, variables in services_map.items():
            service_variables = variables.copy()
            is_draft = service_variables.pop("IS_DRAFT", "no") == "yes"

            if service_id in existing_services:
                skipped.append(service_id)
                continue

            server_name = service_variables.get("SERVER_NAME", "").strip()
            if not server_name:
                failed.append(f"{service_id} (missing SERVER_NAME)")
                continue

            service_variables = BW_CONFIG.check_variables(service_variables, base_config, service_variables.copy(), new=True, threaded=True)
            if (variables.keys() - service_variables.keys()) & ANTIBOT_SETTINGS:
                failed.append(f"{service_id} (invalid antibot settings)")
                continue
            server_name = service_variables.get("SERVER_NAME", "").strip()
            if not server_name:
                failed.append(f"{service_id} (invalid SERVER_NAME)")
                continue

            if not is_draft and not _validate_service_antibot(service_variables, base_config, set()):
                failed.append(service_id)
                continue

            operation, error = BW_CONFIG.new_service(service_variables, is_draft=is_draft, override_method="ui", check_changes=not is_draft)
            if error:
                failed.append(service_id)
                DATA["TO_FLASH"].append({"content": operation, "type": "error"})
                continue

            created.append(server_name.split(" ")[0])

        if created:
            DATA["TO_FLASH"].append({"content": f"Imported service{'s' if len(created) > 1 else ''}: {', '.join(created)}", "type": "success"})
        if skipped:
            DATA["TO_FLASH"].append({"content": f"Skipped existing service{'s' if len(skipped) > 1 else ''}: {', '.join(skipped)}", "type": "warning"})
        if failed:
            DATA["TO_FLASH"].append({"content": f"Failed to import service{'s' if len(failed) > 1 else ''}: {', '.join(failed)}", "type": "error"})

        configs_results = None
        if parsed_configs or configs_parse_errors:
            # Let the scheduler observe the new services before we reference them by service_id.
            wait_applying()
            configs_results = apply_imported_configs(parsed_configs, overwrite_configs, configs_parse_errors)
            flash_import_results(configs_results)

        config_changed = bool(created) or bool(configs_results and (configs_results["created"] or configs_results["overwritten"]))
        DATA.update({"RELOADING": False, "CONFIG_CHANGED": config_changed})

    submit_config_task(
        import_services,
        services_map,
        parse_errors,
        parsed_configs,
        configs_parse_errors,
        overwrite_configs,
    )

    message = "Importing services and custom configurations" if parsed_configs or configs_parse_errors else "Importing services"
    return redirect(
        url_for(
            "loading",
            next=url_for("services.services_page"),
            message=message,
        )
    )
