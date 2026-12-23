from datetime import datetime, timezone
from io import BytesIO
from json import JSONDecodeError, dumps, loads
from re import match
from time import time
from typing import Dict, List, Literal, Optional, Tuple

from flask import Blueprint, redirect, render_template, request, send_file, url_for
from flask_login import login_required

from common_utils import bytes_hash  # type: ignore
from custom_configs_validation import NAME_RX  # type: ignore

from app.dependencies import API_CLIENT, BW_CONFIG, DATA
from app.i18n import translated
from app.utils import flash, is_editable_method, is_readonly_request

from app.routes.utils import flash_from_task, handle_error, verify_data_in_form, wait_applying, submit_config_task

configs = Blueprint("configs", __name__)

# Shared with every other write source (src/common/utils/custom_configs_validation.py).
# `re.match()` accepts a pre-compiled pattern in place of a string, so every existing
# `match(CONFIG_NAME_RX, ...)` call below keeps working unchanged.
CONFIG_NAME_RX = NAME_RX
EXPORT_FORMAT_VERSION = 1

GLOBAL_CRS_SERVICE_SCOPED_MODSEC_CRS_ERROR = (
    "Service-scoped modsec-crs configs are not supported when USE_MODSECURITY_GLOBAL_CRS is enabled. "
    "Create a global modsec-crs config and scope it with a Host rule instead."
)

CONFIG_TYPES = {
    "HTTP": {"context": "global", "description": "Configurations at the HTTP level of NGINX."},
    "SERVER_HTTP": {"context": "multisite", "description": "Configurations at the HTTP/Server level of NGINX."},
    "DEFAULT_SERVER_HTTP": {
        "context": "global",
        "description": 'Configurations at the Server level of NGINX, specifically for the "default server" when the supplied client name doesn\'t match any server name in SERVER_NAME.',
    },
    "MODSEC_CRS": {"context": "multisite", "description": "Configurations applied before the OWASP Core Rule Set is loaded."},
    "MODSEC": {
        "context": "multisite",
        "description": "Configurations applied after the OWASP Core Rule Set is loaded, or used when the Core Rule Set is not loaded.",
    },
    "STREAM": {"context": "global", "description": "Configurations at the Stream level of NGINX."},
    "SERVER_STREAM": {"context": "multisite", "description": "Configurations at the Stream/Server level of NGINX."},
    "CRS_PLUGINS_BEFORE": {"context": "multisite", "description": "Configurations applied before the OWASP Core Rule Set plugins are loaded."},
    "CRS_PLUGINS_AFTER": {"context": "multisite", "description": "Configurations applied after the OWASP Core Rule Set plugins are loaded."},
}


def _valid_config_selection(configs: object) -> bool:
    # The selection only names existing rows, which the API matches exactly: file and env based configs can carry names
    # CONFIG_NAME_RX rejects (a dot, for one), and those must reach the protected-config report instead of failing the whole batch.
    if not isinstance(configs, list) or not configs:
        return False
    allowed_types = {config_type.lower() for config_type in CONFIG_TYPES}
    return all(
        isinstance(config, dict)
        and isinstance(config.get("name"), str)
        and 0 < len(config["name"]) <= 255
        and config["name"].isprintable()
        and isinstance(config.get("type"), str)
        and config["type"].strip().replace("-", "_").lower() in allowed_types
        and (config.get("service") is None or isinstance(config.get("service"), str))
        for config in configs
    )


def parse_configs_export(content: str) -> Tuple[List[Dict], List[str]]:
    """Parse a custom-configs export payload.

    Returns (valid_configs, errors). Invalid entries are skipped with a recorded
    error; callers may still import the valid ones."""
    errors: List[str] = []
    try:
        payload = loads(content)
    except JSONDecodeError as exc:
        # Where, not the parser's own wording ("Expecting property name enclosed in double
        # quotes" read as noise in a toast, QA-UI M28).
        return [], [f"The file is not valid JSON (line {exc.lineno}, column {exc.colno})."]

    if not isinstance(payload, dict):
        return [], ["Export payload must be a JSON object with a 'configs' array."]

    configs_raw = payload.get("configs")
    if not isinstance(configs_raw, list):
        return [], ["Export payload is missing a 'configs' array."]

    valid: List[Dict] = []
    allowed_types_lower = {key.lower() for key in CONFIG_TYPES}

    for index, entry in enumerate(configs_raw, start=1):
        label = f"entry #{index}"
        if not isinstance(entry, dict):
            errors.append(f"{label} is not a JSON object.")
            continue

        entry_name = entry.get("name")
        entry_type = entry.get("type")
        entry_service = entry.get("service_id")
        entry_data = entry.get("data", "")
        entry_draft = entry.get("is_draft", False)

        if not isinstance(entry_name, str) or not match(CONFIG_NAME_RX, entry_name):
            errors.append(f"{label} has an invalid name.")
            continue
        if not isinstance(entry_type, str):
            errors.append(f"{label} ({entry_name}) has a missing or invalid type.")
            continue
        normalized_type = entry_type.strip().replace("-", "_").lower()
        if normalized_type not in allowed_types_lower:
            errors.append(f"{label} ({entry_name}) has an unknown type '{entry_type}'.")
            continue
        if entry_service is not None and not isinstance(entry_service, str):
            errors.append(f"{label} ({entry_name}) has an invalid service_id.")
            continue
        if not isinstance(entry_data, str):
            errors.append(f"{label} ({entry_name}) has non-string data.")
            continue
        if not isinstance(entry_draft, bool):
            errors.append(f"{label} ({entry_name}) has a non-boolean is_draft value.")
            continue

        service_id: Optional[str]
        if entry_service in (None, "", "global"):
            service_id = None
        else:
            service_id = entry_service

        valid.append(
            {
                "service_id": service_id,
                "type": normalized_type,
                "name": entry_name,
                "data": entry_data,
                "is_draft": entry_draft,
            }
        )

    return valid, errors


def apply_imported_configs(parsed_configs: List[Dict], overwrite: bool, parse_errors: Optional[List[str]] = None) -> Dict[str, List[str]]:
    """Apply parsed custom configs to the database.

    Returns a dict with keys 'created', 'overwritten', 'skipped', 'failed', 'parse_errors'.
    Callers are responsible for flashing results and updating RELOADING/CONFIG_CHANGED."""
    results: Dict[str, List[str]] = {
        "created": [],
        "overwritten": [],
        "skipped": [],
        "failed": [],
        "parse_errors": list(parse_errors or []),
    }

    services_value = BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",)).get("SERVER_NAME", "")
    existing_services = set(services_value.split()) if services_value else set()

    try:
        api_existing_configs = API_CLIENT.get_configs(with_drafts=True, with_data=False)
    except Exception as fetch_err:
        results["failed"].append(f"Could not fetch existing custom configs from the API: {fetch_err}")
        return results

    existing_configs = {}
    for db_config in api_existing_configs:
        sid = db_config.get("service") or None
        if sid in ("global", ""):
            sid = None
        # Key on the normalized (underscore) type: template-provided configs carry the hyphenated form.
        existing_configs[(sid, db_config["type"].strip().replace("-", "_").lower(), db_config["name"])] = db_config

    for entry in parsed_configs:
        service_id = entry["service_id"]
        config_type = entry["type"]
        config_name = entry["name"]
        label = f"{config_type}/{config_name}{f' for service {service_id}' if service_id else ''}"

        if service_id and service_id not in existing_services:
            results["failed"].append(f"{label} (service '{service_id}' does not exist)")
            continue

        existing = existing_configs.get((service_id, config_type, config_name))
        is_new = existing is None

        if existing is not None:
            if existing.get("template"):
                # The target serves this config from a template. Honor the change-detection rule:
                # only materialize a real UI override when the imported data differs from the
                # template default; identical data stays template-managed (no shadowing row).
                if bytes_hash(entry["data"], algorithm="sha256") == existing.get("checksum"):
                    results["skipped"].append(f"{label} (unchanged from template)")
                    continue
                is_new = True
            elif not is_editable_method(existing.get("method")):
                results["skipped"].append(f"{label} (non-editable method: {existing.get('method')})")
                continue
            elif not overwrite:
                results["skipped"].append(f"{label} (already exists; enable 'Overwrite existing' to replace)")
                continue

        try:
            if is_new:
                API_CLIENT.create_config(
                    service=service_id,
                    type=config_type,
                    name=config_name,
                    data=entry["data"],
                    is_draft=entry["is_draft"],
                )
            else:
                API_CLIENT.update_config(
                    service_id,
                    config_type,
                    config_name,
                    body={
                        "service": service_id,
                        "type": config_type,
                        "name": config_name,
                        "data": entry["data"],
                        "is_draft": entry["is_draft"],
                    },
                )
        except Exception as upsert_err:
            results["failed"].append(f"{label} ({upsert_err})")
            continue

        (results["created"] if is_new else results["overwritten"]).append(label)

    return results


def flash_import_results(results: Dict[str, List[str]]) -> None:
    """Append flash entries summarizing an apply_imported_configs run."""
    for error in results.get("parse_errors", []):
        flash_from_task(DATA, {"content": translated("flash.import_warning", error=error) or f"Import warning: {error}", "type": "error"})
    created = results.get("created", [])
    overwritten = results.get("overwritten", [])
    skipped = results.get("skipped", [])
    failed = results.get("failed", [])
    if created:
        flash_from_task(
            DATA,
            {
                "content": translated(
                    "configs.flash.imported_custom_configuration_other" if len(created) > 1 else "configs.flash.imported_custom_configuration_one",
                    names=", ".join(created),
                )
                or f"Imported custom configuration{'s' if len(created) > 1 else ''}: {', '.join(created)}",
                "type": "success",
            },
        )
    if overwritten:
        flash_from_task(
            DATA,
            {
                "content": translated(
                    "configs.flash.overwrote_custom_configuration_other" if len(overwritten) > 1 else "configs.flash.overwrote_custom_configuration_one",
                    names=", ".join(overwritten),
                )
                or f"Overwrote custom configuration{'s' if len(overwritten) > 1 else ''}: {', '.join(overwritten)}",
                "type": "success",
            },
        )
    if skipped:
        flash_from_task(
            DATA,
            {
                "content": translated(
                    "configs.flash.skipped_custom_configuration_other" if len(skipped) > 1 else "configs.flash.skipped_custom_configuration_one",
                    names=", ".join(skipped),
                )
                or f"Skipped custom configuration{'s' if len(skipped) > 1 else ''}: {', '.join(skipped)}",
                "type": "warning",
            },
        )
    if failed:
        flash_from_task(
            DATA,
            {
                "content": translated(
                    "configs.flash.failed_import_custom_configuration_other" if len(failed) > 1 else "configs.flash.failed_import_custom_configuration_one",
                    names=", ".join(failed),
                )
                or f"Failed to import custom configuration{'s' if len(failed) > 1 else ''}: {', '.join(failed)}",
                "type": "error",
            },
        )


def _use_modsecurity_global_crs() -> bool:
    value = BW_CONFIG.get_config(
        global_only=True,
        methods=False,
        with_drafts=True,
        filtered_settings=("USE_MODSECURITY_GLOBAL_CRS",),
    ).get("USE_MODSECURITY_GLOBAL_CRS", "no")
    return str(value).lower() == "yes"


@configs.route("/configs", methods=["GET"])
@login_required
def configs_page():
    service = request.args.get("service", "")
    config_type = request.args.get("type", "")
    return render_template(
        "configs.html",
        configs=API_CLIENT.get_configs(with_drafts=True, with_data=True),
        config_types=CONFIG_TYPES,
        services=BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",))["SERVER_NAME"],
        db_templates=" ".join([template for template in API_CLIENT.get_templates() if template != "ui"]),
        config_service=service,
        config_type=config_type,
    )


@configs.route("/configs/convert", methods=["POST"])
@login_required
def configs_convert():
    # BOTH halves, at every write path on this page. `API_CLIENT.readonly` is the DATABASE's flag;
    # `is_readonly_request` (app/utils.py) also covers a session whose permissions lack `write`, and
    # that is the one that matters here -- the UI holds a single process-wide bearer token, so the
    # API cannot tell a viewer's request from an admin's. A custom config is raw NGINX/ModSecurity
    # dropped into the server block; "the page dimmed the button" is not a gate.
    #
    # Split into two checks on purpose, as `services_mode_convert` does: one message for both causes
    # sends an operator looking at the wrong thing.
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "configs")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "configs")

    invalid = verify_data_in_form(
        data={"configs": None},
        err_message=translated("configs.flash.missing_configs_parameter_configs_convert") or "Missing configs parameter on /configs/convert.",
        redirect_url="configs",
        next=True,
    )
    if invalid is not True:
        return invalid
    invalid = verify_data_in_form(
        data={"convert_to": None},
        err_message=translated("configs.flash.missing_convert_parameter_configs_convert") or "Missing convert_to parameter on /configs/convert.",
        redirect_url="configs",
        next=True,
    )
    if invalid is not True:
        return invalid

    raw_configs = request.form["configs"]
    if not raw_configs:
        return handle_error(translated("configs.flash.no_configs_selected") or "No configs selected.", "configs", True)
    try:
        configs = loads(raw_configs)
    except JSONDecodeError:
        return handle_error(
            translated("configs.flash.invalid_configs_parameter_configs_convert") or "Invalid configs parameter on /configs/convert.", "configs", True
        )
    if not _valid_config_selection(configs):
        return handle_error(
            translated("configs.flash.invalid_configs_parameter_configs_convert") or "Invalid configs parameter on /configs/convert.", "configs", True
        )

    convert_to = request.form["convert_to"]
    if convert_to not in ("online", "draft"):
        return handle_error(translated("flash.invalid_convert_parameter") or "Invalid convert_to parameter.", "configs", True)
    DATA.load_from_file()

    def convert_configs(configs: List[Dict[str, str]], convert_to: str):
        wait_applying()

        api_configs = API_CLIENT.get_configs(with_drafts=True)
        db_config_map = {}
        for c in api_configs:
            sid = c.get("service") or None
            sid = None if sid in ("global", "") else sid
            db_config_map[(sid, c["type"], c["name"])] = c

        configs_to_convert = set()
        non_editable_configs = set()
        non_convertible_configs = set()
        missing_configs = set()

        for config in configs:
            service_id = config.get("service") or None
            service_id = None if service_id in ("global", "") else service_id
            config_type = config.get("type", "").strip().replace("-", "_").lower()
            name = config.get("name")
            key = (service_id, config_type, name)
            db_config = db_config_map.get(key)
            config_label = f"{config_type}/{name}{f' for service {service_id}' if service_id else ''}"
            if not db_config:
                missing_configs.add(config_label)
                continue
            if db_config.get("template") or not is_editable_method(db_config.get("method")):
                non_editable_configs.add(config_label)
                continue
            if db_config.get("is_draft", False) == (convert_to == "draft"):
                non_convertible_configs.add(config_label)
                continue
            configs_to_convert.add(key)

        for non_editable_config in non_editable_configs:
            flash_from_task(
                DATA,
                {
                    "content": translated("configs.flash.custom_config_not_ui_api_custom", non_editable_config=non_editable_config)
                    or f"Custom config {non_editable_config} is not a UI/API custom config and will not be converted.",
                    "type": "error",
                },
            )

        for non_convertible_config in non_convertible_configs:
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        (
                            "configs.flash.custom_config_already_draft_will_not"
                            if convert_to == "draft"
                            else "configs.flash.custom_config_already_online_will_not"
                        ),
                        non_convertible_config=non_convertible_config,
                    )
                    or f"Custom config {non_convertible_config} is already a {convert_to} config and will not be converted.",
                    "type": "error",
                },
            )

        for missing_config in missing_configs:
            flash_from_task(
                DATA,
                {
                    "content": translated("configs.flash.custom_config_could_not_found", missing_config=missing_config)
                    or f"Custom config {missing_config} could not be found.",
                    "type": "error",
                },
            )

        if not configs_to_convert:
            flash_from_task(
                DATA,
                {
                    "content": translated("configs.flash.all_selected_custom_configs_could_not")
                    or "All selected custom configs could not be found, are not UI/API custom configs or are already converted.",
                    "type": "error",
                },
            )
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        for key in configs_to_convert:
            db_config = db_config_map[key]
            service_id = db_config.get("service") or None
            service_id = None if service_id in ("global", "") else service_id
            try:
                API_CLIENT.update_config(
                    service_id,
                    db_config["type"],
                    db_config["name"],
                    is_draft=convert_to == "draft",
                )
            except Exception as e:
                flash_from_task(
                    DATA,
                    {
                        "content": translated("flash.error_occurred_while_saving_custom_configs", e=e)
                        or f"An error occurred while saving the custom configs: {e}",
                        "type": "error",
                    },
                )
                DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                return

        converted_labels = [f"{config[1]}/{config[2]}{f' ({config[0]})' if config[0] else ''}" for config in configs_to_convert]
        flash_from_task(
            DATA,
            {
                "content": translated(
                    "configs.flash.converted_configs_draft" if convert_to == "draft" else "configs.flash.converted_configs_online",
                    names=", ".join(converted_labels),
                )
                or f"Converted to \"{convert_to.title()}\" configs: {', '.join(converted_labels)}",
                "type": "success",
            },
        )
        DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    submit_config_task(convert_configs, configs, convert_to)

    return redirect(
        url_for(
            "loading",
            next=url_for("configs.configs_page"),
            message=translated(
                (
                    ("loading.configs.convert_draft_other" if len(configs) > 1 else "loading.configs.convert_draft_one")
                    if convert_to == "draft"
                    else ("loading.configs.convert_online_other" if len(configs) > 1 else "loading.configs.convert_online_one")
                ),
                count=len(configs),
            )
            or f"Converting config{'s' if len(configs) > 1 else ''} to {convert_to}",
        )
    )


@configs.route("/configs/delete", methods=["POST"])
@login_required
def configs_delete():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "configs")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "configs")

    invalid = verify_data_in_form(
        data={"configs": None},
        err_message=translated("configs.flash.missing_configs_parameter_configs_delete") or "Missing configs parameter on /configs/delete.",
        redirect_url="configs",
        next=True,
    )
    if invalid is not True:
        return invalid
    configs = request.form["configs"]
    if not configs:
        return handle_error(translated("configs.flash.no_configs_selected") or "No configs selected.", "configs", True)
    try:
        configs = loads(configs)
    except JSONDecodeError:
        return handle_error(
            translated("configs.flash.invalid_configs_parameter_configs_delete") or "Invalid configs parameter on /configs/delete.", "configs", True
        )
    if not _valid_config_selection(configs):
        return handle_error(
            translated("configs.flash.invalid_configs_parameter_configs_delete") or "Invalid configs parameter on /configs/delete.", "configs", True
        )
    DATA.load_from_file()

    def delete_configs(configs: List[Dict[str, str]]):
        wait_applying()

        # Delete exactly the selected keys via the API (which routes to
        # db.delete_custom_configs) instead of the old method-wide re-save. Only UI/API
        # method configs are removable; the API reports the rest as skipped.
        # A name CONFIG_NAME_RX refuses can only belong to a file or env based config (the API refuses to create one), and
        # the API validates every name of a batch, so one such row would fail the whole request: report it as skipped here.
        api_configs = [config for config in configs if match(CONFIG_NAME_RX, config["name"])]
        try:
            resp = API_CLIENT.delete_configs(api_configs) if api_configs else {"deleted": [], "skipped": []}
        except Exception as e:
            flash_from_task(
                DATA,
                {
                    "content": translated("configs.flash.error_occurred_while_deleting_custom_configs", e=e)
                    or f"An error occurred while deleting the custom configs: {e}",
                    "type": "error",
                },
            )
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        deleted = resp.get("deleted", []) if isinstance(resp, dict) else []
        skipped = resp.get("skipped", []) if isinstance(resp, dict) else []
        skipped += [
            f"{config.get('service') or 'global'}/{config['type'].strip().replace('-', '_').lower()}/{config['name']}"
            for config in configs
            if config not in api_configs
        ]

        for skipped_config in skipped:
            flash_from_task(
                DATA,
                {
                    "content": translated("configs.flash.custom_config_not_ui_api_custom_2", skipped_config=skipped_config)
                    or f"Custom config {skipped_config} is not a UI/API custom config and will not be deleted.",
                    "type": "error",
                },
            )

        if not deleted:
            flash_from_task(
                DATA,
                {
                    "content": translated("configs.flash.all_selected_custom_configs_could_not_2")
                    or "All selected custom configs could not be found or are not UI/API custom configs.",
                    "type": "error",
                },
            )
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        flash_from_task(
            DATA,
            {
                "content": translated(
                    "configs.flash.deleted_config_other" if len(deleted) > 1 else "configs.flash.deleted_config_one", names=", ".join(sorted(deleted))
                )
                or f"Deleted config{'s' if len(deleted) > 1 else ''}: {', '.join(sorted(deleted))}",
                "type": "success",
            },
        )
        DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    submit_config_task(delete_configs, configs)

    return redirect(
        url_for(
            "loading",
            next=url_for("configs.configs_page"),
            message=translated("loading.configs.delete_other" if len(configs) > 1 else "loading.configs.delete_one", count=len(configs))
            or f"Deleting selected config{'s' if len(configs) > 1 else ''}",
        )
    )


def _config_new_form(config_service: str, config_type: str, config_name: str, config_value: str, is_draft: str):
    return render_template(
        "config_edit.html",
        config_types=CONFIG_TYPES,
        config_value=config_value,
        config_service=config_service,
        type=config_type.upper(),
        name=config_name,
        is_draft=is_draft,
        use_modsecurity_global_crs=_use_modsecurity_global_crs(),
        global_crs_service_scoped_modsec_crs_error=GLOBAL_CRS_SERVICE_SCOPED_MODSEC_CRS_ERROR,
        services=BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",))["SERVER_NAME"].split(),
    )


def _refuse_config_new(*, service: Optional[str] = None):
    """Answer a create request that is already known to be invalid: the form again, what was typed kept.

    The caller flashes the reason first. Queueing the request instead would send the user through /loading to
    the task that refuses it, with the form content lost.
    """
    return _config_new_form(
        request.form.get("service", "") if service is None else service,
        request.form.get("type", ""),
        request.form.get("name", ""),
        request.form.get("value", ""),
        "yes" if request.form.get("is_draft", "no") == "yes" else "no",
    )


@configs.route("/configs/new", methods=["GET", "POST"])
@login_required
def configs_new():
    if request.method == "POST":
        if API_CLIENT.readonly:
            return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "configs")
        if is_readonly_request(API_CLIENT.readonly):
            return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "configs")

        invalid = verify_data_in_form(
            data={"service": None},
            err_message=translated("configs.flash.missing_service_parameter_configs_new") or "Missing service parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        service = request.form["service"]
        services = BW_CONFIG.get_config(global_only=True, with_drafts=True, methods=False, filtered_settings=("SERVER_NAME",))["SERVER_NAME"].split()
        if service != "global" and service not in services:
            flash(translated("flash.service_does_not_exist", service=service) or f"Service {service} does not exist.", "error")
            return _refuse_config_new(service="")

        invalid = verify_data_in_form(
            data={"type": None},
            err_message=translated("configs.flash.missing_type_parameter_configs_new") or "Missing type parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        config_type = request.form["type"]
        if config_type not in CONFIG_TYPES:
            flash(translated("configs.flash.invalid_type_parameter_configs_new") or "Invalid type parameter on /configs/new.", "error")
            return _refuse_config_new()

        invalid = verify_data_in_form(
            data={"name": None},
            err_message=translated("configs.flash.missing_name_parameter_configs_new") or "Missing name parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        config_name = request.form["name"]
        if not match(CONFIG_NAME_RX, config_name):
            flash(translated("configs.flash.invalid_name_parameter_configs_new") or "Invalid name parameter on /configs/new.", "error")
            return _refuse_config_new()

        invalid = verify_data_in_form(
            data={"value": None},
            err_message=translated("configs.flash.missing_value_parameter_configs_new") or "Missing value parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        config_value = request.form["value"].replace("\r\n", "\n").strip()
        is_draft = request.form.get("is_draft", "no") == "yes"

        scope = service if service != "global" else None
        stored_type = config_type.lower()
        try:
            already_exists = bool(API_CLIENT.get_config_item(scope, stored_type, config_name, with_data=False))
        except Exception:  # not knowing is not a refusal: the task reports whatever is wrong
            already_exists = False
        if already_exists:
            flash(
                translated(
                    "configs.flash.config_already_exists_service" if scope else "configs.flash.config_already_exists",
                    config_type=stored_type,
                    config_name=config_name,
                    service=scope,
                )
                or f"Config {stored_type}/{config_name}{' for service ' + scope if scope else ''} already exists",
                "error",
            )
            return _refuse_config_new()

        DATA.load_from_file()

        def create_config(
            service: Optional[str],
            config_type: Literal[
                "HTTP",
                "SERVER_HTTP",
                "DEFAULT_SERVER_HTTP",
                "MODSEC_CRS",
                "MODSEC",
                "STREAM",
                "SERVER_STREAM",
                "CRS_PLUGINS_BEFORE",
                "CRS_PLUGINS_AFTER",
            ],
            config_name: str,
            config_value: str,
            is_draft: bool,
        ):
            wait_applying()
            config_type = config_type.lower()

            try:
                API_CLIENT.create_config(
                    service=service,
                    type=config_type,
                    name=config_name,
                    data=config_value,
                    is_draft=is_draft,
                )
            except Exception as e:
                error_msg = str(e)
                if "already exists" in error_msg:
                    flash_from_task(
                        DATA,
                        {
                            "content": translated(
                                "configs.flash.config_already_exists_service" if service else "configs.flash.config_already_exists",
                                config_type=config_type,
                                config_name=config_name,
                                service=service,
                            )
                            or f"Config {config_type}/{config_name}{' for service ' + service if service else ''} already exists",
                            "type": "error",
                        },
                    )
                    DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                    return
                flash_from_task(
                    DATA,
                    {
                        "content": translated("configs.flash.error_occurred_while_saving_custom_configs", error_msg=error_msg)
                        or f"An error occurred while saving the custom configs: {error_msg}",
                        "type": "error",
                    },
                )
                DATA["CONFIG_CHANGED"] = False
                return
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        "configs.flash.created_custom_configuration_service" if service else "configs.flash.created_custom_configuration",
                        config_type=config_type,
                        config_name=config_name,
                        service=service,
                    )
                    or f"Created custom configuration {config_type}/{config_name}{' for service ' + service if service else ''}",
                    "type": "success",
                },
            )
            DATA["RELOADING"] = False

        DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
        submit_config_task(create_config, service if service != "global" else None, config_type, config_name, config_value, is_draft)

        return redirect(
            url_for(
                "loading",
                next=url_for("configs.configs_edit", service="global" if service == "global" else service, config_type=config_type.lower(), name=config_name),
                message=(
                    (
                        translated("loading.configs.create_for_service", config=f"{config_type}/{config_name}", service=service)
                        or f"Creating custom configuration {config_type}/{config_name} for service {service}"
                    )
                    if service != "global"
                    else (
                        translated("loading.configs.create", config=f"{config_type}/{config_name}")
                        or f"Creating custom configuration {config_type}/{config_name}"
                    )
                ),
            )
        )

    clone = request.args.get("clone", "")
    config_service = ""
    config_type = ""
    config_name = ""
    is_draft = "no"

    if clone:
        clone_parts = clone.split("/")
        db_custom_config = None
        if len(clone_parts) == 3:
            config_service, config_type, config_name = clone_parts
            db_custom_config = API_CLIENT.get_config_item(config_service if config_service != "global" else None, config_type, config_name, with_data=True)
        if not db_custom_config:
            flash(translated("configs.flash.config_does_not_exist", clone=clone) or f"Config {clone} does not exist.", "error")
            config_service = config_type = config_name = ""
            clone = ""
        else:
            clone = db_custom_config.get("data", "")
            is_draft = "yes" if db_custom_config.get("is_draft") else "no"

    return _config_new_form(config_service, config_type, config_name, clone, is_draft)


@configs.route("/configs/<string:service>/<string:config_type>/<string:name>", methods=["GET", "POST"])
@login_required
def configs_edit(service: str, config_type: str, name: str):
    if service == "global":
        service = None
    # The name is looked up exactly as stored, never rewritten: file and env based configs may carry names
    # CONFIG_NAME_RX rejects, so only create and rename gate on the pattern.

    db_config = API_CLIENT.get_config_item(service, config_type, name, with_data=True)
    if not db_config:
        # LOW (Q6): `value` used to carry a raw, never-translated " for service X" fragment into
        # an otherwise fully translated sentence (a de user saw "... existiert nicht." with an
        # English tail). The fragment itself is now translated too.
        return handle_error(
            translated(
                "configs.flash.config_does_not_exist_service" if service else "configs.flash.config_does_not_exist_2",
                config_type=config_type,
                name=name,
                service=service,
            )
            or f"Config {config_type}/{name}{f' for service {service}' if service else ''} does not exist.",
            "configs",
            True,
        )
    is_draft = "yes" if db_config.get("is_draft") else "no"

    if request.method == "POST":
        if API_CLIENT.readonly:
            return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "configs")
        if is_readonly_request(API_CLIENT.readonly):
            return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "configs")

        if not db_config["template"] and not is_editable_method(db_config["method"]):
            return handle_error(
                translated(
                    "configs.flash.config_not_ui_api_custom_config_service" if service else "configs.flash.config_not_ui_api_custom_config",
                    config_type=config_type,
                    name=name,
                    service=service,
                )
                or f"Config {config_type}/{name}{' for service ' + service if service else ''} is not a UI/API custom config and cannot be edited.",
                "configs",
                True,
            )

        invalid = verify_data_in_form(
            data={"service": None},
            err_message=translated("configs.flash.missing_service_parameter_configs_new") or "Missing service parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        new_service = request.form["service"]
        services = BW_CONFIG.get_config(global_only=True, with_drafts=True, methods=False, filtered_settings=("SERVER_NAME",))["SERVER_NAME"].split()
        if new_service != "global" and new_service not in services:
            return handle_error(
                translated("configs.flash.service_does_not_exist", new_service=new_service) or f"Service {new_service} does not exist.",
                "configs.configs_new",
                True,
            )

        if new_service == "global":
            new_service = None

        invalid = verify_data_in_form(
            data={"type": None},
            err_message=translated("configs.flash.missing_type_parameter_configs_new") or "Missing type parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        new_type = request.form["type"]
        if new_type not in CONFIG_TYPES:
            return handle_error(
                translated("configs.flash.invalid_type_parameter_configs_new") or "Invalid type parameter on /configs/new.", "configs.configs_new", True
            )
        new_type = new_type.lower()

        invalid = verify_data_in_form(
            data={"name": None},
            err_message=translated("configs.flash.missing_name_parameter_configs_new") or "Missing name parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        new_name = request.form["name"]
        if not match(CONFIG_NAME_RX, new_name):
            return handle_error(
                translated("configs.flash.invalid_name_parameter_configs_new") or "Invalid name parameter on /configs/new.", "configs.configs_new", True
            )

        # Forbid renaming template-based configs (content can still be edited)
        if db_config.get("template") and new_name != name:
            return handle_error(
                translated("configs.flash.renaming_template_based_custom_config_not") or "Renaming a template-based custom config is not allowed.",
                "configs",
                True,
            )

        invalid = verify_data_in_form(
            data={"value": None},
            err_message=translated("configs.flash.missing_value_parameter_configs_new") or "Missing value parameter on /configs/new.",
            redirect_url="configs.configs_new",
            next=True,
        )
        if invalid is not True:
            return invalid
        config_value = request.form["value"].replace("\r\n", "\n").strip()
        new_is_draft = request.form.get("is_draft", "no") == "yes"
        DATA.load_from_file()

        db_config_service = db_config.get("service") or None
        db_config_service = None if db_config_service in ("global", "") else db_config_service
        no_changes = (
            db_config["type"] == new_type
            and db_config["name"] == new_name
            and db_config_service == new_service
            and db_config.get("data", "") == config_value
            and db_config.get("is_draft", False) == new_is_draft
        )
        if no_changes:
            return handle_error(translated("configs.flash.no_values_changed") or "No values were changed.", "configs", True)

        try:
            API_CLIENT.update_config(
                service,
                config_type,
                name,
                body={"service": new_service, "type": new_type, "name": new_name, "data": config_value, "is_draft": new_is_draft},
            )
            flash(
                translated(
                    "configs.flash.saved_custom_configuration_service" if new_service else "configs.flash.saved_custom_configuration",
                    new_type=new_type,
                    new_name=new_name,
                    service=new_service,
                )
                or f"Saved custom configuration {new_type}/{new_name}{' for service ' + new_service if new_service else ''}"
            )
        except Exception as e:
            flash(translated("flash.error_occurred_while_saving_custom_configs", e=e) or f"An error occurred while saving the custom configs: {e}", "error")

        return redirect(
            url_for(
                "configs.configs_edit",
                service=new_service or "global",
                config_type=new_type,
                name=new_name,
            )
        )

    return render_template(
        "config_edit.html",
        config_types=CONFIG_TYPES,
        config_value=db_config.get("data", ""),
        config_service=db_config.get("service") if db_config.get("service") not in ("global", "") else None,
        type=db_config["type"].upper(),
        name=db_config["name"],
        config_method=db_config["method"],
        config_template=db_config.get("template"),
        is_draft=is_draft,
        use_modsecurity_global_crs=_use_modsecurity_global_crs(),
        global_crs_service_scoped_modsec_crs_error=GLOBAL_CRS_SERVICE_SCOPED_MODSEC_CRS_ERROR,
        services=BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",))["SERVER_NAME"].split(),
    )


@configs.route("/configs/export", methods=["GET"])
@login_required
def configs_export():
    selection_raw = request.args.get("configs", "").strip()
    selection: Optional[List[Tuple[Optional[str], str, str]]] = None

    if selection_raw:
        try:
            decoded = loads(selection_raw)
        except JSONDecodeError:
            return handle_error(
                translated("configs.flash.invalid_configs_parameter_configs_export") or "Invalid configs parameter on /configs/export.", "configs", True
            )
        if not isinstance(decoded, list) or not decoded:
            return handle_error(
                translated("configs.flash.invalid_configs_parameter_configs_export") or "Invalid configs parameter on /configs/export.", "configs", True
            )
        selection = []
        for entry in decoded:
            if not isinstance(entry, dict):
                return handle_error(
                    translated("configs.flash.invalid_configs_parameter_configs_export") or "Invalid configs parameter on /configs/export.", "configs", True
                )
            entry_service = entry.get("service")
            entry_type = entry.get("type")
            entry_name = entry.get("name")
            if not isinstance(entry_type, str) or not isinstance(entry_name, str):
                return handle_error(
                    translated("configs.flash.invalid_configs_parameter_configs_export") or "Invalid configs parameter on /configs/export.", "configs", True
                )
            normalized_service: Optional[str]
            if entry_service in (None, "", "global"):
                normalized_service = None
            elif isinstance(entry_service, str):
                normalized_service = entry_service
            else:
                return handle_error(
                    translated("configs.flash.invalid_configs_parameter_configs_export") or "Invalid configs parameter on /configs/export.", "configs", True
                )
            selection.append((normalized_service, entry_type.strip().replace("-", "_").lower(), entry_name))

    try:
        db_configs = API_CLIENT.get_configs(with_drafts=True, with_data=True)
    except Exception as fetch_err:
        return handle_error(
            translated("configs.flash.could_not_fetch_custom_configurations_api", fetch_err=fetch_err)
            or f"Could not fetch custom configurations from the API: {fetch_err}",
            "configs",
            True,
        )
    exported: List[Dict] = []
    selection_set = set(selection) if selection else None

    for db_config in db_configs:
        # A template-provided config is left out of a whole-inventory export (it is the template's,
        # not the operator's), but one the operator SELECTED is exported: skipping it too turned
        # Export on a template row into "No custom configurations to export." (QA-UI M29). Its
        # round trip is harmless -- the import skips data identical to the template's.
        if db_config.get("template") and selection_set is None:
            continue
        # The API names the column `service` ("global" for a global config), as the import path reads it.
        service_id = db_config.get("service") or None
        if service_id in ("global", ""):
            service_id = None
        config_type = db_config["type"]
        config_name = db_config["name"]
        # Normalised like the selection: template-provided rows carry the hyphenated type.
        if selection_set is not None and (service_id, config_type.strip().replace("-", "_").lower(), config_name) not in selection_set:
            continue
        raw_data = db_config.get("data", b"") or b""
        if isinstance(raw_data, bytes):
            try:
                data_str = raw_data.decode("utf-8")
            except UnicodeDecodeError:
                data_str = raw_data.decode("utf-8", errors="replace")
        else:
            data_str = str(raw_data)
        exported.append(
            {
                "service_id": service_id,
                "type": config_type,
                "name": config_name,
                "data": data_str,
                "is_draft": bool(db_config.get("is_draft", False)),
            }
        )

    if not exported:
        return handle_error(translated("configs.flash.no_custom_configurations_export") or "No custom configurations to export.", "configs", True)

    payload = {
        "version": EXPORT_FORMAT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "configs": exported,
    }

    buffer = BytesIO(dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))
    buffer.seek(0)
    return send_file(buffer, mimetype="application/json", as_attachment=True, download_name="configs_export.json")


@configs.route("/configs/import", methods=["POST"])
@login_required
def configs_import():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "configs")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "configs")

    configs_file = request.files.get("configs_file")
    if not configs_file or not configs_file.filename:
        return handle_error(translated("configs.flash.no_custom_configurations_file_uploaded") or "No custom configurations file uploaded.", "configs", True)

    try:
        content = configs_file.read().decode("utf-8")
    except UnicodeDecodeError:
        return handle_error(
            translated("configs.flash.invalid_file_encoding_please_upload_utf") or "Invalid file encoding. Please upload a UTF-8 JSON file.", "configs", True
        )

    parsed_configs, parse_errors = parse_configs_export(content)
    if not parsed_configs and parse_errors:
        for error in parse_errors:
            flash(translated("configs.flash.import_error", error=error) or f"Import error: {error}", "error")
        return redirect(url_for("configs.configs_page"))
    if not parsed_configs:
        return handle_error(
            translated("configs.flash.no_custom_configurations_found_import_file") or "No custom configurations found in the import file.", "configs", True
        )

    overwrite = request.form.get("overwrite", "no") == "yes"
    DATA.load_from_file()

    def import_configs(parsed_configs: List[Dict], parse_errors: List[str], overwrite: bool):
        wait_applying()
        results = apply_imported_configs(parsed_configs, overwrite, parse_errors)
        flash_import_results(results)
        DATA.update({"RELOADING": False, "CONFIG_CHANGED": bool(results["created"] or results["overwritten"])})

    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    submit_config_task(import_configs, parsed_configs, parse_errors, overwrite)

    return redirect(
        url_for(
            "loading",
            next=url_for("configs.configs_page"),
            message=translated("loading.configs.import") or "Importing custom configurations",
        )
    )
