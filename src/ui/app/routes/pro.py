from datetime import datetime, timezone
from time import time
from typing import List
from flask import Blueprint, redirect, render_template, request, url_for
from flask_login import login_required

from default_server import is_reserved_default_server  # type: ignore

from app.dependencies import API_CLIENT, BW_CONFIG, DATA
from app.i18n import localized_duration, translated
from app.api_client import ApiClientError, ApiUnavailableError
from app.models.secret_settings import SECRET_PLACEHOLDER
from app.routes.utils import flash_from_task, get_remain, handle_error, verify_data_in_form, wait_applying, submit_config_task
from app.utils import billable_service_count, flash, is_readonly_request

pro = Blueprint("pro", __name__)


@pro.route("/pro", methods=["GET"])
@login_required
def pro_page():
    # TWO numbers, because they answer two questions and will stop being equal.
    # `online_services` is what the operator sees in the services table (non-draft
    # rows). `billable_services` is what the PRO license is actually billed for,
    # from the shared classifier -- a valid redirect-only service is online and
    # consumes nothing. Labelling the billable figure "Online services" would be a
    # lie the moment the two diverge, and the conception asks the operator to see
    # total / billable / exemptions / reasons, not one conflated count.
    online_services = 0
    draft_services = 0
    for service in API_CLIENT.get_services(with_drafts=True):
        # The reserved default server answers requests matching no configured service -- it is
        # not a service an operator manages or is billed for, so it counts in neither figure
        # (the reserved row is never a draft, so without this it fell into online_services).
        if is_reserved_default_server(service):
            continue
        if service["is_draft"]:
            draft_services += 1
            continue
        online_services += 1
    billable_services = billable_service_count()

    metadata = API_CLIENT.get_metadata()
    # Convert current date to UTC and normalize to midnight for daily comparison
    current_day_utc = datetime.now().astimezone().astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    pro_expires_in = "Unknown"
    pro_expire_date = ""
    if metadata["pro_expire"]:
        # Ensure pro_expire is timezone-aware UTC
        pro_expire = metadata["pro_expire"]
        if isinstance(pro_expire, str):
            pro_expire = datetime.fromisoformat(pro_expire)
        if pro_expire.tzinfo is None:
            pro_expire = pro_expire.replace(tzinfo=timezone.utc)
        else:
            pro_expire = pro_expire.astimezone(timezone.utc)
        # L4: `pro_expire` was never passed to the template, so its date-picker input fell back
        # to Jinja's Undefined and flatpickr warned trying to parse it. Feed it a real ISO date.
        pro_expire_date = pro_expire.date().isoformat()

        exp = (pro_expire - current_day_utc).total_seconds()
        remain = ("Unknown", "Unknown") if exp <= 0 else get_remain(exp)
        pro_expires_in = localized_duration(exp, remain[0])

    license_key = BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("PRO_LICENSE_KEY",)).get("PRO_LICENSE_KEY", "")
    # What the last license check concluded about THIS key. The job records the key it checked
    # (`pro_license`) next to the verdict (`pro_status`, "invalid" when the server rejects it), so
    # a verdict about another key -- or no check yet -- is "pending", not "invalid" (M34).
    if not license_key:
        license_key_state = "unset"
    elif metadata.get("pro_license") != license_key.strip():
        license_key_state = "pending"
    elif metadata.get("pro_status") in ("active", "expired", "suspended"):
        license_key_state = "checked"
    else:
        license_key_state = "invalid"

    return render_template(
        "pro.html",
        online_services=online_services,
        billable_services=billable_services,
        draft_services=draft_services,
        pro_expires_in=pro_expires_in,
        pro_expire=pro_expire_date,
        # Never the key itself: it would be in the page source (M35). See models/secret_settings.py.
        pro_license_key=SECRET_PLACEHOLDER if license_key else "",
        license_key_state=license_key_state,
    )


@pro.route("/pro/key", methods=["POST"])
@login_required
def pro_key():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "pro")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "pro")

    invalid = verify_data_in_form(
        data={"PRO_LICENSE_KEY": None},
        err_message=translated("pro.flash.missing_license_key_parameter_pro_key") or "Missing license key parameter on /pro/key.",
        redirect_url="pro",
        next=True,
    )
    if invalid is not True:
        return invalid
    license_key = request.form["PRO_LICENSE_KEY"]
    if not license_key:
        return handle_error(translated("pro.flash.invalid_license_key") or "Invalid license key", "pro")
    # The page renders the stored key as a placeholder: posting it back untouched changes nothing.
    if license_key == SECRET_PLACEHOLDER:
        flash(translated("pro.flash.license_key_same_current_one") or "The license key is the same as the current one.", "warning")
        return redirect(url_for("pro.pro_page"))

    # Before the first read of the configuration: the save is refused when another change lands while it is prepared.
    try:
        config_token = API_CLIENT.get_config_token()
    except (ApiClientError, ApiUnavailableError):
        return handle_error(translated("flash.could_not_fetch_global_settings_api") or "Could not fetch global settings from the API.", "pro")

    global_config = BW_CONFIG.get_config(global_only=True, methods=False)
    global_config_methods = BW_CONFIG.get_config(global_only=True, methods=True)
    # Same shape as services.py's `update_service`: a fresh, caller-owned list so a refusal
    # (reverted or dropped, either shape) decides the final flash instead of an unconditional
    # success -- see models/config.py:check_variables's own docstring for why this can't be a
    # before/after diff of DATA["TO_FLASH"] (its own load_from_file() reload hazard).
    refused: List[str] = []
    variables = BW_CONFIG.check_variables(
        global_config | {"PRO_LICENSE_KEY": license_key},
        global_config_methods,
        {"PRO_LICENSE_KEY": license_key},
        global_config=True,
        refused=refused,
    )
    refused_count = len(refused)

    if not variables:
        flash(translated("pro.flash.license_key_same_current_one") or "The license key is the same as the current one.", "warning")
        return redirect(url_for("pro.pro_page"))

    DATA.load_from_file()

    def update_license_key(variables: dict, refused_count: int, config_token: str):
        wait_applying()

        operation, error = BW_CONFIG.edit_global_conf(variables, check_changes=True, config_token=config_token)

        if error or refused_count:
            DATA["CONFIG_CHANGED"] = False

        if not error:
            operation = translated("pro.flash.license_key_updated_successfully") or "The PRO license key was updated successfully."

        if operation:
            if error:
                flash_from_task(DATA, {"content": operation, "type": "error"})
            else:
                if refused_count:
                    # Unlike services.py/global_settings.py, this route checks exactly one
                    # variable (PRO_LICENSE_KEY): a refusal here IS the whole save, not a partial
                    # one -- reject_value reverts it to the stored value, so the payload that
                    # just went to edit_global_conf is byte-identical to what was already there.
                    # Neither "the key was updated" nor "the Scheduler will apply changes and
                    # download PRO plugins" is true; say only what happened.
                    operation = translated("pro.flash.license_key_not_updated_refused") or "The PRO license key was not updated: the value was refused."
                    flash_from_task(DATA, {"content": operation, "type": "warning"})
                else:
                    flash_from_task(DATA, {"content": operation, "type": "success"})
                    flash_from_task(
                        DATA,
                        {
                            "content": translated("pro.flash.scheduler_will_attempt_apply_changes_download")
                            or "The Scheduler will attempt to apply the changes and download the PRO plugins.",
                            "type": "success",
                            "save": False,
                        },
                    )

        DATA["RELOADING"] = False

    DATA.update(
        {
            "RELOADING": True,
            "LAST_RELOAD": time(),
            "CONFIG_CHANGED": True,
            "PRO_LOADING": True,
        }
    )
    flash(translated("pro.flash.checking_license_key") or "Checking license key.")
    submit_config_task(update_license_key, variables, refused_count, config_token)
    return redirect(
        url_for(
            "loading",
            next=url_for("pro.pro_page"),
            message=translated("loading.pro.update_license") or "Updating license key",
        )
    )


@pro.route("/pro/force-check", methods=["POST"])
@login_required
def force_check():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "pro")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "pro")

    try:
        API_CLIENT.update_metadata({"last_pro_check": None})
        API_CLIENT.checked_changes(["config"], plugins_changes=["pro"], value=True)
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(e.message, "pro")

    flash(translated("pro.flash.new_check_pro_plugins_has_scheduled") or "A new check for PRO plugins has been scheduled.", "success")
    DATA["PRO_LOADING"] = True
    return redirect(url_for("pro.pro_page"))


@pro.route("/pro/force-update", methods=["POST"])
@login_required
def force_update():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "pro")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "pro")

    try:
        API_CLIENT.update_metadata({"force_pro_update": True})
        API_CLIENT.update_metadata({"last_pro_check": None})
        API_CLIENT.checked_changes(["config"], plugins_changes=["pro"], value=True)
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(e.message, "pro")

    flash(translated("pro.flash.forced_update_pro_plugins_has_scheduled") or "A forced update of PRO plugins has been scheduled.", "success")
    DATA["PRO_LOADING"] = True
    return redirect(url_for("pro.pro_page"))


@pro.route("/pro/refresh-ui", methods=["POST"])
@login_required
def refresh_ui():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "pro")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "pro")

    # safe_reload_plugins()'s own finally clears IS_RELOADING_PLUGINS after every reload
    # (dependencies.py), so this is just the DB-side trigger; no manual latch clear needed.
    try:
        API_CLIENT.checked_changes(["ui_plugins"], value=True)
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(e.message, "pro")

    flash(translated("pro.flash.web_ui_will_reload_pro_plugins") or "The web UI will reload its PRO plugins shortly.", "success")
    return redirect(url_for("pro.pro_page"))
