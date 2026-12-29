from base64 import b64encode
from collections import defaultdict
from datetime import datetime
from functools import wraps
from io import BytesIO
from re import error as RegexError, search as re_search
from time import sleep, time
from typing import Any, Dict, List, Optional, Tuple, Union
from uuid import uuid4

from flask import Response, g, has_request_context, redirect, request, url_for
from flask_login import current_user
from qrcode.main import QRCode
from regex import compile as re_compile

from app.dependencies import BW_CONFIG, CONFIG_TASKS_EXECUTOR, DATA, DB
from app.raw_drafts import MaskedSetting
from app.utils import LOGGER, flash

from common_utils import get_redis_client as get_common_redis_client, getenv_bool, parse_duration_int  # type: ignore
from support_common import REDACTED, mask_config as mask_settings  # type: ignore

LOG_RX = re_compile(r"^(?P<date>\d+/\d+/\d+\s\d+:\d+:\d+)\s\[(?P<level>[a-z]+)\]\s\d+#\d+:\s(?P<message>[^\n]+)$")
REVERSE_PROXY_PATH = re_compile(r"^(?P<host>https?://.{1,255}(:((6553[0-5])|(655[0-2]\d)|(65[0-4]\d{2})|(6[0-4]\d{3})|([1-5]\d{4})|([0-5]{0,5})|(\d{1,4})))?)$")
PLUGIN_KEYS = ["id", "name", "description", "version", "stream", "settings"]
CUSTOM_CONF_RX = re_compile(
    r"^CUSTOM_CONF_(?P<type>HTTP|SERVER_STREAM|STREAM|DEFAULT_SERVER_HTTP|SERVER_HTTP|MODSEC_CRS|MODSEC|CRS_PLUGINS_BEFORE|CRS_PLUGINS_AFTER)_(?P<name>.+)$"
)
FILE_SETTING_NAME_RX = re_compile(r"^(?P<setting>.+)__FILE_NAME(?P<suffix>_\d+)?$")


def can_view_secrets() -> bool:
    """Whether the current user may receive the stored value of a secret setting: only a user holding `write`, who has to be able to edit and keep it."""
    return bool(getattr(current_user, "is_authenticated", False) and "write" in getattr(current_user, "list_permissions", ()))


def mask_secrets(config: Any, *, flat: bool = False, settings: Optional[dict] = None) -> Any:
    """Return a view of flat or detailed settings for the current user without mutating the input."""
    if not isinstance(config, dict) or not config or can_view_secrets():
        return config
    if settings is None:
        settings = BW_CONFIG.get_plugins_settings()
    # Distinguish a redaction even if the original is a literal "[REDACTED]".
    token = uuid4().hex
    entries = (
        {key: {"value": value} for key, value in config.items()}
        if flat
        else {key: dict(data) if isinstance(data, dict) else data for key, data in config.items()}
    )
    masked = mask_settings(entries, settings, redacted=token)
    for data in masked.values():
        if isinstance(data, dict):
            for field in ("value", "default"):
                value = data.get(field)
                if isinstance(value, str) and token in value:
                    data[field] = MaskedSetting(value.replace(token, REDACTED))
                    data["redacted"] = True
    return {key: data["value"] for key, data in masked.items()} if flat else masked


def mask_template(template: Any, *, settings: Optional[dict] = None) -> Any:
    """A template (`{"settings": {name: value}, ...}`) as the current user may see it, see mask_secrets."""
    if not isinstance(template, dict) or not isinstance(template.get("settings"), dict):
        return template
    values = mask_secrets(template["settings"], flat=True, settings=settings)
    result = {**template, "settings": values}
    if any(isinstance(value, MaskedSetting) for value in values.values()):
        result["redacted"] = True
    return result


def mask_pre_render(pre_render: Any) -> Any:
    """The `pre_render` data of a plugin page as the current user may see it: the cards a plugin flags `secret` (BunkerNet instance ID, ...) hold the
    placeholder, see mask_secrets. Never modifies `pre_render`."""
    if not isinstance(pre_render, dict) or can_view_secrets():
        return pre_render
    return {
        key: {**card, "value": REDACTED} if isinstance(card, dict) and card.get("secret") and card.get("value") else card for key, card in pre_render.items()
    }


def mask_render_context(context: dict) -> None:
    """Mask, in place, every variable a template receives that carries stored setting values. Runs on every render (`before_render_template`),
    so a page that forgets to mask its own config still cannot ship a secret to a user who cannot edit it. A new context variable holding
    setting values has to be listed here."""
    can_view = can_view_secrets()
    if "user_readonly" in context:
        context["user_readonly"] = not can_view
        context["is_readonly"] = context.get("db_readonly", False) or (not can_view and not (has_request_context() and request.path.startswith("/profile")))
        context["user_admin"] = getattr(current_user, "admin", False)
    if can_view:
        return
    settings = (
        BW_CONFIG.get_plugins_settings()
        if any(
            context.get(key)
            for key in (
                "config",
                "raw_draft_config",
                "templates",
                "template_data",
                "template_meta",
                "template_meta_serialized",
                "plugins",
                "plugin",
                "multisite_settings_catalog",
            )
        )
        else None
    )
    for key in ("config", "raw_draft_config"):
        if key in context:
            context[key] = mask_secrets(context[key], settings=settings)
    if isinstance(context.get("templates"), dict):
        context["templates"] = {template_id: mask_template(template, settings=settings) for template_id, template in context["templates"].items()}
    for key in ("template_data", "template_meta", "template_meta_serialized"):
        if key in context:
            context[key] = mask_template(context[key], settings=settings)
    if context.get("pro_license_key"):
        context["pro_license_key"] = REDACTED
    if isinstance(context.get("plugins"), dict):
        context["plugins"] = {
            plugin_id: {**plugin, "settings": mask_secrets(plugin["settings"], settings=settings)} if isinstance(plugin.get("settings"), dict) else plugin
            for plugin_id, plugin in context["plugins"].items()
        }
    if isinstance(context.get("plugin"), dict) and isinstance(context["plugin"].get("settings"), dict):
        context["plugin"] = {**context["plugin"], "settings": mask_secrets(context["plugin"]["settings"], settings=settings)}
    if isinstance(context.get("multisite_settings_catalog"), list):
        catalog = {entry["key"]: entry for entry in context["multisite_settings_catalog"]}
        context["multisite_settings_catalog"] = list(mask_secrets(catalog, settings=settings).values())
    if isinstance(context.get("pre_render"), dict) and isinstance(context["pre_render"].get("data"), dict):
        pre_render = context["pre_render"]
        context["pre_render"] = {**pre_render, "data": mask_pre_render(pre_render["data"])}


CONFIG_TASK_TIMEOUT = 60  # same bound as the loading watchdog in check_reloading
# one marker file per running task, next to the UIData file: UIData rewrites its whole dict on every set, so tasks cannot live in it
CONFIG_TASKS_DIR = DATA.file_path.parent.joinpath("config_tasks")


def active_config_tasks() -> int:
    """Count config tasks still running. Markers older than the watchdog are dropped so a crashed worker cannot pin the loading screen."""
    count = 0
    for marker in CONFIG_TASKS_DIR.glob("*"):
        try:
            if marker.stat().st_mtime + CONFIG_TASK_TIMEOUT > time():
                count += 1
            else:
                marker.unlink(missing_ok=True)
        except OSError:  # another worker removed it first
            continue
    return count


def _track_config_task(task_id: str, add: bool):
    marker = CONFIG_TASKS_DIR.joinpath(task_id)
    if add:
        CONFIG_TASKS_DIR.mkdir(parents=True, exist_ok=True)
        marker.touch()
    else:
        marker.unlink(missing_ok=True)


def submit_config_task(task, *args):
    """Run a config-changing task on the shared executor, with the loading screen state tied to its lifetime."""
    task_id = uuid4().hex

    def completed(future):
        try:
            future.result()
        except Exception:
            LOGGER.exception("Configuration task failed")
            DATA["TO_FLASH"].append(
                {"content": "An unexpected error occurred during the operation. Please check the UI logs for more information.", "type": "error"}
            )
            DATA["CONFIG_CHANGED"] = False
        finally:
            _track_config_task(task_id, False)
            # task bodies clear RELOADING themselves, only the last active task may end the loading screen
            if not active_config_tasks():
                DATA["RELOADING"] = False

    _track_config_task(task_id, True)
    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    try:
        future = CONFIG_TASKS_EXECUTOR.submit(task, *args)
    except Exception:
        _track_config_task(task_id, False)
        DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
        raise
    future.add_done_callback(completed)


def _sanitize_filename(name: str) -> str:
    """Strip path separators, null bytes, and control characters from an uploaded filename."""
    return "".join(ch for ch in name if ch >= " " and ch != "\x7f").replace("/", "").replace("\\", "").strip()


def wait_applying():
    current_time = datetime.now().astimezone()
    ready = False
    while not ready and (datetime.now().astimezone() - current_time).seconds < 120:
        db_metadata = DB.get_metadata()
        if isinstance(db_metadata, str):
            LOGGER.error(f"An error occurred when checking for changes in the database : {db_metadata}")
        elif not any(
            v
            for k, v in db_metadata.items()
            if k in ("custom_configs_changed", "external_plugins_changed", "pro_plugins_changed", "plugins_config_changed", "instances_changed")
        ):
            ready = True
            continue
        else:
            LOGGER.warning("Scheduler is already applying a configuration, retrying in 1s ...")
        sleep(1)

    if not ready:
        LOGGER.error("Too many retries while waiting for scheduler to apply configuration...")


def verify_data_in_form(
    data: Optional[Dict[str, Union[Tuple, Any]]] = None, err_message: str = "", redirect_url: str = "", next: bool = False
) -> Union[bool, Response]:
    if not request.form:
        return handle_error("Invalid request", redirect_url, next, "error")

    LOGGER.debug(f"Verifying data in form: {data}")
    LOGGER.debug(f"Request form keys: {list(request.form)}")

    # Loop on each key in data
    for key, values in (data or {}).items():
        if key not in request.form:
            return handle_error(f"Missing {key} in form", redirect_url, next, "error")

        # Case we want to only check if key is in form, we can skip the values check by setting values to falsy value
        if not values:
            continue

        if request.form[key] not in values:
            return handle_error(err_message, redirect_url, next, "error")

    return True


def handle_error(err_message: str = "", redirect_url: str = "", next: bool = False, log: Union[bool, str] = False) -> Union[bool, Response]:
    """Handle error message, flash it, log it if needed and redirect to redirect_url if provided or return False."""
    flash(err_message, "error")

    if log == "error":
        LOGGER.error(err_message)

    if log == "exception":
        LOGGER.exception(err_message)

    if not redirect_url:
        return False

    redirect_url = f"{redirect_url}.{redirect_url}_page" if "." not in redirect_url else redirect_url
    if next:
        return redirect(url_for("loading", next=url_for(redirect_url)))

    return redirect(url_for(redirect_url))


def error_message(msg: str):
    LOGGER.error(msg)
    return {"status": "ko", "message": msg}


def get_b64encoded_qr_image(data: str):
    qr = QRCode(version=1, box_size=10, border=5)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0b5577", back_color="white")
    buffered = BytesIO()
    img.save(buffered)
    return b64encode(buffered.getvalue()).decode("utf-8")


def get_remain(seconds):
    term = "minute(s)"
    years, seconds = divmod(seconds, 60 * 60 * 24 * 365)
    months, seconds = divmod(seconds, 60 * 60 * 24 * 30)
    while months >= 12:
        years += 1
        months -= 12
    days, seconds = divmod(seconds, 60 * 60 * 24)
    hours, seconds = divmod(seconds, 60 * 60)
    minutes, seconds = divmod(seconds, 60)
    time_parts = []
    if years > 0:
        term = "year(s)"
        time_parts.append(f"{int(years)} year{'' if years == 1 else 's'}")
    if months > 0:
        if term == "minute(s)":
            term = "month(s)"
        time_parts.append(f"{int(months)} month{'' if months == 1 else 's'}")
    if days > 0:
        if term == "minute(s)":
            term = "day(s)"
        time_parts.append(f"{int(days)} day{'' if days == 1 else 's'}")
    if hours > 0:
        if term == "minute(s)":
            term = "hour(s)"
        time_parts.append(f"{int(hours)} hour{'' if hours == 1 else 's'}")
    if minutes > 0:
        time_parts.append(f"{int(minutes)} minute{'' if minutes == 1 else 's'}")

    if len(time_parts) > 1:
        time_parts[-1] = f"and {time_parts[-1]}"

    return " ".join(time_parts), term


def cors_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        fetch_mode = request.headers.get("Sec-Fetch-Mode")
        x_requested_with = request.headers.get("X-Requested-With")

        # Check for CORS mode or AJAX request
        if fetch_mode != "cors" and (not x_requested_with or x_requested_with.lower() != "xmlhttprequest"):
            return Response("CORS or AJAX request required", status=403)

        return f(*args, **kwargs)

    return decorated_function


def get_redis_client():
    """
    Get a Redis client using configuration from BW_CONFIG.

    The client itself is memoised process-wide by ``common_utils.get_redis_client``,
    keyed on the connection parameters, so background executor threads share the
    same pool as request threads. The ``flask.g`` cache on top of it only saves the
    repeated BW_CONFIG DB query within a single request, and stores ``None`` too
    (Redis disabled or unreachable) so we don't keep re-probing. Outside of a
    request context (e.g. background executor threads, CLI) nothing is cached on
    ``g`` and ``flash`` is skipped.
    """
    if has_request_context() and "bw_redis_client" in g:
        return g.bw_redis_client

    # Per-container opt-out, read from the environment so it works when the shared Redis is
    # the thing that is broken: sessions go to the local store and every other Redis branch
    # falls back to the instances API, without taking Redis away from the rest of the stack
    # the way the global USE_REDIS setting does.
    if not getenv_bool("UI_USE_REDIS", "yes"):
        if has_request_context():
            g.bw_redis_client = None
        return None

    db_config = BW_CONFIG.get_config(
        global_only=True,
        methods=False,
        filtered_settings=(
            "USE_REDIS",
            "REDIS_HOST",
            "REDIS_PORT",
            "REDIS_DATABASE",
            "REDIS_TIMEOUT",
            "REDIS_KEEPALIVE_POOL",
            "REDIS_SSL",
            "REDIS_SSL_VERIFY",
            "REDIS_USERNAME",
            "REDIS_PASSWORD",
            "REDIS_SENTINEL_HOSTS",
            "REDIS_SENTINEL_USERNAME",
            "REDIS_SENTINEL_PASSWORD",
            "REDIS_SENTINEL_MASTER",
            "REDIS_CLUSTER_NODES",
        ),
    )

    use_redis = db_config.get("USE_REDIS", "no") == "yes"

    redis_client = get_common_redis_client(
        use_redis=use_redis,
        redis_host=db_config.get("REDIS_HOST"),
        redis_port=db_config.get("REDIS_PORT", "6379"),
        redis_db=db_config.get("REDIS_DATABASE", "0"),
        redis_timeout=db_config.get("REDIS_TIMEOUT", "1000.0"),
        redis_keepalive_pool=db_config.get("REDIS_KEEPALIVE_POOL", "10"),
        redis_ssl=db_config.get("REDIS_SSL", "no") == "yes",
        # db_config holds the non-default settings only, so an absent key means "equal to the
        # plugin.json default" (no), not "never set". The fallback has to be that default, like
        # the WAF, or an operator cannot turn verification off; an explicit "yes" is honored.
        redis_ssl_verify=db_config.get("REDIS_SSL_VERIFY", "no") != "no",
        redis_username=db_config.get("REDIS_USERNAME") or None,
        redis_password=db_config.get("REDIS_PASSWORD") or None,
        redis_sentinel_hosts=db_config.get("REDIS_SENTINEL_HOSTS", []),
        redis_sentinel_username=db_config.get("REDIS_SENTINEL_USERNAME") or None,
        redis_sentinel_password=db_config.get("REDIS_SENTINEL_PASSWORD") or None,
        redis_sentinel_master=db_config.get("REDIS_SENTINEL_MASTER", ""),
        redis_cluster_nodes=db_config.get("REDIS_CLUSTER_NODES", ""),
        logger=LOGGER,
    )

    if use_redis and not redis_client and has_request_context():
        flash("Couldn't connect to redis", "error")

    if has_request_context():
        g.bw_redis_client = redis_client

    return redis_client


# Fraction of PERMANENT_SESSION_LIFETIME an unmodified session's stored copy may burn
# before it is written back purely to slide its expiry. At the 12h default that is one
# write every 3h per session instead of one per request, and it leaves 9h of TTL slack
# behind every skipped write: flask-session's save_session returns before
# should_set_cookie when storage is skipped, so the browser cookie and the store entry
# only ever slide together and a client can never hold a cookie for an expired key.
# The cost is that a session idle for longer than lifetime * (1 - ratio) after its last
# write can expire early: 9h instead of 12h in the worst case.
SESSION_STORAGE_REFRESH_RATIO = 0.25
SESSION_LAST_STORED_KEY = "_last_stored_at"


def session_storage_due(session: Any, lifetime_seconds: float, now: Optional[float] = None) -> bool:
    """Decide whether a server-side session must be written back to storage.

    flask-session's ``should_set_storage`` returns ``session.modified or
    SESSION_REFRESH_EACH_REQUEST``, and the Web UI sets that flag, so every request with a
    non-empty session rewrites the whole payload, static assets included, since Flask
    serves them at the URL root here.

    A modified session still writes immediately: login, logout and session id rotation all
    depend on it. An unmodified one writes only once its stored copy is old enough, tracked
    by a stamp inside the payload so no extra read is needed.
    """
    now = time() if now is None else now

    if not session.modified:
        last_stored = session.get(SESSION_LAST_STORED_KEY)
        if isinstance(last_stored, (int, float)) and not isinstance(last_stored, bool) and now - last_stored < lifetime_seconds * SESSION_STORAGE_REFRESH_RATIO:
            return False

    session[SESSION_LAST_STORED_KEY] = now
    return True


def extract_file_setting_names(variables: Dict[str, str]) -> Dict[str, str]:
    """
    Extract `<SETTING>__FILE_NAME` metadata fields from a form payload.

    Supported keys:
    - `SETTING__FILE_NAME`
    - `SETTING__FILE_NAME_<suffix>` (for multiple settings)
    """
    file_setting_names: Dict[str, str] = {}
    for key in list(variables.keys()):
        match = FILE_SETTING_NAME_RX.match(key)
        if not match:
            continue

        setting_name = match.group("setting") + (match.group("suffix") or "")
        file_setting_names[setting_name] = _sanitize_filename(variables.pop(key, ""))

    return file_setting_names


ANTIBOT_PROVIDERS = {
    "altcha": ("ANTIBOT_ALTCHA_SITEKEY", "ANTIBOT_ALTCHA_SECRET", "ANTIBOT_ALTCHA_FRONTEND_URL"),
    "capjs": ("ANTIBOT_CAPJS_SITEKEY", "ANTIBOT_CAPJS_SECRET", "ANTIBOT_CAPJS_FRONTEND_URL"),
    "hcaptcha": ("ANTIBOT_HCAPTCHA_SITEKEY", "ANTIBOT_HCAPTCHA_SECRET"),
    "turnstile": ("ANTIBOT_TURNSTILE_SITEKEY", "ANTIBOT_TURNSTILE_SECRET"),
    "mcaptcha": ("ANTIBOT_MCAPTCHA_SITEKEY", "ANTIBOT_MCAPTCHA_SECRET", "ANTIBOT_MCAPTCHA_URL"),
    "recaptcha": ("ANTIBOT_RECAPTCHA_SITEKEY", "ANTIBOT_RECAPTCHA_CLASSIC", "ANTIBOT_RECAPTCHA_SCORE"),
}
ANTIBOT_SETTINGS = {
    "USE_ANTIBOT",
    "ANTIBOT_RECAPTCHA_SECRET",
    "ANTIBOT_RECAPTCHA_PROJECT_ID",
    "ANTIBOT_RECAPTCHA_API_KEY",
    "ANTIBOT_ALTCHA_BACKEND_URL",
    "ANTIBOT_CAPJS_BACKEND_URL",
}.union(*ANTIBOT_PROVIDERS.values())


def validate_antibot(values: dict, catalog: dict, scope: str) -> bool:
    """Validate the active provider after inheritance. Never include credentials in the error."""
    mode = values.get("USE_ANTIBOT")
    if mode not in ANTIBOT_PROVIDERS:
        return True

    def value(key: str) -> str:
        return values.get(key, catalog.get(key, {}).get("default", ""))

    keys = list(ANTIBOT_PROVIDERS[mode])
    if mode == "recaptcha":
        if value("ANTIBOT_RECAPTCHA_CLASSIC") == "no":
            keys.extend(("ANTIBOT_RECAPTCHA_PROJECT_ID", "ANTIBOT_RECAPTCHA_API_KEY"))
        else:
            keys.append("ANTIBOT_RECAPTCHA_SECRET")
    elif mode in ("altcha", "capjs"):
        backend = f"ANTIBOT_{mode.upper()}_BACKEND_URL"
        if value(backend):
            keys.append(backend)
    invalid = []
    for key in keys:
        setting = value(key)
        if not setting.strip() or not re_search(catalog.get(key, {}).get("regex", ".*"), setting):
            invalid.append(key)
    if not invalid:
        return True
    DATA["TO_FLASH"].append({"content": f"{scope} requires valid {mode.upper()} settings: {', '.join(invalid)}.", "type": "error"})
    return False


def reset_cleared_settings(variables: Dict[str, str], plugins_settings: Dict[str, dict]) -> List[str]:
    """
    Easy mode: give a field the user emptied the setting's default, as if the default had been typed.

    Only a field the setting cannot hold empty is touched, and only when the setting has a non-empty
    default. A setting whose regex accepts the empty string keeps it, so an empty CSP or cookie-flags
    value stays reachable. A numbered field (``REVERSE_PROXY_URL_1``) is never reset: the base default
    would duplicate the first group (a second ``location /``), so it keeps failing validation and the
    save reports the error. Returns the names of the fields that were reset.
    """
    reset: List[str] = []
    for key, value in list(variables.items()):
        if value != "":
            continue

        setting = plugins_settings.get(key)
        if setting is None:
            continue

        default = setting.get("default", "")
        if not default or setting.get("type") == "file":
            continue

        try:
            if re_search(setting.get("regex", ""), "") is not None:
                continue
        except RegexError:
            continue

        variables[key] = default
        reset.append(key)

    return reset


def parse_search_panes(source, *, sort_values: bool = False) -> str:
    """Parse `searchPanes[field][i]=value` keys from a Werkzeug MultiDict-like
    source (request.form, request.args, ...) into the `field1:value1,value2;field2:value3`
    format expected by data-collection helpers (BW_INSTANCES_UTILS.get_reports_query, etc.)."""
    search_panes = defaultdict(list)
    for key, value in source.items():
        if not key.startswith("searchPanes["):
            continue
        try:
            field = key.split("[", 1)[1].split("]", 1)[0]
        except IndexError:
            continue
        if field:
            search_panes[field].append(value)

    if not search_panes:
        return ""

    if sort_values:
        items = sorted(search_panes.items())
        return ";".join(f"{field}:{','.join(sorted(values))}" for field, values in items)

    return ";".join(f"{field}:{','.join(values)}" for field, values in search_panes.items())


def get_default_ban_time(config: dict, server_name: str) -> int:
    """Resolve the Bad Behavior ban duration for a report service."""
    try:
        if server_name and server_name not in ("_", ""):
            service_key = f"{server_name}_BAD_BEHAVIOR_BAN_TIME"
            if service_key in config:
                return parse_duration_int(config[service_key], "s")
        return parse_duration_int(config.get("BAD_BEHAVIOR_BAN_TIME", "1d"), "s")
    except (AttributeError, TypeError, ValueError):
        return 86400


def parse_search_panes_dict(source) -> Dict[str, list]:
    """Same as `parse_search_panes` but returns the parsed mapping for callers
    that need to apply the filter in-process rather than forwarding a string."""
    parsed: Dict[str, list] = defaultdict(list)
    for key, value in source.items():
        if not key.startswith("searchPanes["):
            continue
        try:
            field = key.split("[", 1)[1].split("]", 1)[0]
        except IndexError:
            continue
        if field:
            parsed[field].append(value)
    return parsed
