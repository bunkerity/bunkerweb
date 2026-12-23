from base64 import b64encode
from collections import defaultdict
from datetime import timedelta
from fcntl import LOCK_EX, LOCK_NB, flock
from functools import wraps
from io import BytesIO
from re import error as RegexError, search as re_search
from time import monotonic, sleep, time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple, Union
from uuid import uuid4

from flask import Response, g, has_request_context, redirect, request, url_for
from flask_login import current_user
from qrcode.main import QRCode
from regex import compile as re_compile

from app.api_client import ApiClientError, ApiUnavailableError
from app.dependencies import API_CLIENT, BW_CONFIG
from app.i18n import translated
from app.raw_drafts import MaskedSetting
from app.utils import LOGGER, flash

from common_utils import get_redis_client as get_common_redis_client, getenv_bool, parse_duration_int  # type: ignore
from custom_configs_validation import build_env_style_key_rx  # type: ignore
from secret_settings import EXTRA_SECRET_SETTINGS, mask_setting_values, secret_ids_from_catalog  # type: ignore
from support_common import REDACTED  # type: ignore

LOG_RX = re_compile(r"^(?P<date>\d+/\d+/\d+\s\d+:\d+:\d+)\s\[(?P<level>[a-z]+)\]\s\d+#\d+:\s(?P<message>[^\n]+)$")
# `\Z`, not `$`: this validates the wizard's user-supplied `ui_host`, and `setup.py:226` then
# writes the *original* string into `REVERSE_PROXY_HOST` -- which is rendered into an nginx
# `proxy_pass`. With `$` a trailing newline passes validation and is carried through verbatim.
REVERSE_PROXY_PATH = re_compile(
    r"^(?P<host>https?://.{1,255}(:((6553[0-5])|(655[0-2]\d)|(65[0-4]\d{2})|(6[0-4]\d{3})|([1-5]\d{4})|([0-5]{0,5})|(\d{1,4})))?)\Z"
)
PLUGIN_KEYS = ["id", "name", "description", "version", "stream", "settings"]
# `\Z`, not `$`: `$` also matches before a trailing newline, so `"plugin\n"` would pass and
# become a directory name. Same defect as the config-name regexes.
PLUGIN_ID_RX = re_compile(r"^[\w_-]{1,64}\Z")
# Built by the shared validator so this stays in lockstep with its twin in
# `src/common/gen/save_config.py` -- the two have already drifted once (see
# `custom_configs_validation.build_env_style_key_rx`'s docstring). `services.py:1139` derives
# the same `http_x`-shaped key from either form, so a dirty match there would have silently
# aliased two form fields onto one config; the shared builder anchors on `\Z` to prevent it.
CUSTOM_CONF_RX = build_env_style_key_rx(with_service_prefix=False)
# Same aliasing as `CUSTOM_CONF_RX`: with `$`, `SETTING__FILE_NAME\n` matches and
# `extract_file_setting_names` derives the same `SETTING` key as the clean field.
FILE_SETTING_NAME_RX = re_compile(r"^(?P<setting>.+)__FILE_NAME(?P<suffix>_\d+)?\Z")


# The credential settings no data rule covers are listed once, in `secret_settings.py`, with the rule the API masks by.
EXTRA_SECRET_SETTING_NAMES = EXTRA_SECRET_SETTINGS


def can_view_secrets() -> bool:
    """Whether the current user may receive the stored value of a secret setting: only a user holding `write`, who has to be able to edit and keep it.

    The UI reaches the API with one administrator identity for every user, so the API cannot tell a reader from a writer: the UI hides the secrets itself."""
    return bool(getattr(current_user, "is_authenticated", False) and "write" in getattr(current_user, "list_permissions", ()))


def has_redacted_value(values: Any) -> bool:
    """Whether a posted or uploaded value carries what a reader's masked view shows in place of a secret."""
    if isinstance(values, dict):
        return any(has_redacted_value(value) for value in values.values())
    return isinstance(values, str) and REDACTED in values


def secret_ids(settings: dict) -> frozenset:
    """Ids of the credential settings of a catalog (`BW_CONFIG.get_plugins_settings()`, plugin-defined settings included): the rule of the API mask."""
    return secret_ids_from_catalog((name, data.get("type", "") if isinstance(data, dict) else "") for name, data in settings.items())


def mask_secrets(config: Any, *, flat: bool = False, settings: Optional[dict] = None, ids: Optional[frozenset] = None) -> Any:
    """Return the flat (``{key: value}``) or detailed (``{key: {"value": ..., "default": ...}}``) settings as the current user may see them,
    without mutating the input. A user who cannot write gets every credential masked, by the rule the API masks with (`secret_settings.py`):
    the credential settings (`password` typed, private keys, free-form ones named like a secret, EXTRA_SECRET_SETTING_NAMES), then the
    credential headers and the URL credentials inside any other value. A masked value is a `MaskedSetting`. `ids` is `secret_ids(settings)`
    when the caller masks several configs of one catalog."""
    if not isinstance(config, dict) or not config or can_view_secrets():
        return config
    if ids is None:
        ids = secret_ids(settings if settings is not None else BW_CONFIG.get_plugins_settings())
    entries = (
        {key: {"value": value} for key, value in config.items()}
        if flat
        else {key: dict(data) if isinstance(data, dict) else data for key, data in config.items()}
    )
    masked = mask_setting_values(entries, ids)
    for key, data in masked.items():
        if not isinstance(data, dict):
            continue
        for field in ("value", "default"):
            value = data.get(field)
            if isinstance(value, str) and value != entries[key].get(field):
                data[field] = MaskedSetting(value)
                data["redacted"] = True
    return {key: data["value"] for key, data in masked.items()} if flat else masked


def mask_template(template: Any, *, settings: Optional[dict] = None, ids: Optional[frozenset] = None) -> Any:
    """A template (`{"settings": {name: value}, ...}`) as the current user may see it, see mask_secrets."""
    if not isinstance(template, dict) or not isinstance(template.get("settings"), dict):
        return template
    values = mask_secrets(template["settings"], flat=True, settings=settings, ids=ids)
    result = {**template, "settings": values}
    if any(isinstance(value, MaskedSetting) for value in values.values()):
        result["redacted"] = True
    return result


def mask_render_context(context: dict) -> None:
    """Mask, in place, every variable a template receives that carries stored setting values. Runs on every render (`before_render_template`),
    so a page that forgets to mask its own config still cannot ship a secret to a user who cannot edit it. A new context variable holding
    setting values has to be listed here."""
    if can_view_secrets():
        return
    keys = (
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
    ids = secret_ids(BW_CONFIG.get_plugins_settings()) if any(context.get(key) for key in keys) else None
    for key in ("config", "raw_draft_config"):
        if key in context:
            context[key] = mask_secrets(context[key], ids=ids)
    if isinstance(context.get("templates"), dict):
        context["templates"] = {template_id: mask_template(template, ids=ids) for template_id, template in context["templates"].items()}
    for key in ("template_data", "template_meta", "template_meta_serialized"):
        if key in context:
            context[key] = mask_template(context[key], ids=ids)
    if isinstance(context.get("plugins"), dict):
        context["plugins"] = {
            plugin_id: (
                {**plugin, "settings": mask_secrets(plugin["settings"], ids=ids)}
                if isinstance(plugin, dict) and isinstance(plugin.get("settings"), dict)
                else plugin
            )
            for plugin_id, plugin in context["plugins"].items()
        }
    if isinstance(context.get("plugin"), dict) and isinstance(context["plugin"].get("settings"), dict):
        context["plugin"] = {**context["plugin"], "settings": mask_secrets(context["plugin"]["settings"], ids=ids)}
    if isinstance(context.get("multisite_settings_catalog"), list):
        catalog = {entry["key"]: entry for entry in context["multisite_settings_catalog"] if isinstance(entry, dict) and "key" in entry}
        context["multisite_settings_catalog"] = list(mask_secrets(catalog, ids=ids).values())


# A marker is created and locked in two steps; an unlocked marker younger than this is that gap, not a dead task.
CONFIG_TASK_START_GRACE = 5

# How long a save waits for the scheduler to finish a pending apply before it writes anyway. It has to stay
# well under gunicorn's `timeout` (120 s, utils/gunicorn.conf.py): a worker that recycles stops its heartbeat
# and the arbiter kills it `timeout` seconds later, task or not.
WAIT_APPLYING_TIMEOUT = 30


def flash_from_task(data, entry: dict) -> None:
    """Persist the complete flash entry for the next page, including its optional save flag."""
    data.enqueue_flash(entry)


def active_config_tasks() -> int:
    """Cross-worker task count. A live task holds its marker's lock, so it never expires.

    A marker nobody holds any more belongs to a worker that died mid-save (recycled, OOM-killed, restarted):
    the save never reached the API. It is removed and reported once, as an error flash, instead of vanishing.
    """
    from app.dependencies import DATA

    count = 0
    lost = 0
    for marker in DATA.file_path.parent.joinpath("config_tasks").glob("*"):
        try:
            with marker.open("r") as handle:
                try:
                    flock(handle, LOCK_EX | LOCK_NB)
                except BlockingIOError:
                    count += 1
                    continue
                if marker.stat().st_mtime + CONFIG_TASK_START_GRACE > time():
                    count += 1
                    continue
                marker.unlink()  # raises FileNotFoundError when another worker claimed it first
                lost += 1
        except FileNotFoundError:  # a completing task removed it
            continue
    if lost:
        LOGGER.error(f"{lost} configuration save(s) were lost: the worker running them exited before they finished")
        flash_from_task(
            DATA,
            {
                "content": translated("error.config_task_lost")
                or "Your last change was not saved: the task applying it was interrupted. Check the page and try again.",
                "type": "error",
            },
        )
        if not count:
            DATA["RELOADING"] = False  # nothing is left to wait for, and the loading page must not report a timeout on top
    return count


# How long the loading page waits for the scheduler to say whether it applied a saved change.
SCHEDULER_SETTLE_TIMEOUT = 25

SCHEDULER_PENDING_KEYS = ("custom_configs_changed", "external_plugins_changed", "pro_plugins_changed", "plugins_config_changed", "instances_changed")


def reloading_state() -> bool:
    """What `/check_reloading` answers: whether the loading page has to keep waiting."""
    from app.dependencies import DATA

    DATA.load_from_file()
    current_time = time()

    if active_config_tasks() > 0:
        # A save in flight settles it, and its lock is held until it ends, so the scheduler flags (one API round
        # trip per poll, the cost that made the poll outlast the loading page's timeout) can only change the
        # answer once it is done.
        if not DATA.get("RELOADING", False):
            DATA["RELOADING"] = True
        return True

    try:
        db_metadata = API_CLIENT.get_metadata()
    except Exception:
        db_metadata = {}

    pending = any(v for k, v in db_metadata.items() if k in SCHEDULER_PENDING_KEYS)

    # Every save task clears `RELOADING` as soon as the API took the write, so the page the user lands on used to
    # say "Created ..." while the scheduler had not even tried it. Wait, bounded, for its verdict: the flags clear
    # when it applied the change, and NGINX's own output (the failover message, which names the config file) says
    # it refused it -- a refused config keeps the flags raised, so the flags alone never end the wait.
    refused = bool(db_metadata.get("failover") and str(db_metadata.get("failover_message") or "").strip())
    if DATA.get("CONFIG_CHANGED", False) and pending and not refused:
        since = DATA.get("SETTLING_SINCE")
        if since is None or since < DATA.get("LAST_RELOAD", 0):  # none yet, or left by an earlier save
            since = DATA["SETTLING_SINCE"] = current_time
        if current_time < since + SCHEDULER_SETTLE_TIMEOUT:
            return True
        # Kept set, so a poll that crosses this one does not open a second wait.
        flash(
            translated("main.flash.change_still_applying")
            or "The change is saved and BunkerWeb is still applying it. If it fails, the error shows on the next page you open.",
            "warning",
            save=False,
        )
    elif DATA.get("SETTLING_SINCE") is not None:
        DATA["SETTLING_SINCE"] = None

    if not pending and DATA.get("LAST_RELOAD", 0) + 2 < current_time:
        DATA["RELOADING"] = False

    if DATA.get("RELOADING", False) and DATA.get("LAST_RELOAD", 0) + 60 < current_time:
        LOGGER.warning("Reloading took too long, forcing the state to be reloaded")
        flash(translated("main.flash.forced_status_reloaded") or "Forced the status to be reloaded", "error", save=False)
        DATA["RELOADING"] = False

    return DATA.get("RELOADING", False)


# `POST /users/<u>/access` is the "last seen" mark of a session. One per request made the API the busiest
# endpoint of the stack, and half a minute is as fine a "last seen" as the sessions page needs.
USER_ACCESS_MARK_INTERVAL = 30
_user_access_marked_at: Dict[str, float] = {}


def user_access_due(session_id: str, now: Optional[float] = None) -> bool:
    """True at most once per `USER_ACCESS_MARK_INTERVAL` seconds and session, in this worker."""
    now = monotonic() if now is None else now
    last = _user_access_marked_at.get(session_id)
    if last is not None and now - last < USER_ACCESS_MARK_INTERVAL:
        return False
    if len(_user_access_marked_at) >= 2048:
        for stale in [key for key, marked in _user_access_marked_at.items() if now - marked >= USER_ACCESS_MARK_INTERVAL]:
            _user_access_marked_at.pop(stale, None)
    _user_access_marked_at[session_id] = now
    return True


def submit_config_task(task, *args, **kwargs):
    """Tie loading state to a future on the existing, locale-aware executor."""
    from app.dependencies import CONFIG_TASKS_EXECUTOR, DATA

    directory = DATA.file_path.parent.joinpath("config_tasks")
    directory.mkdir(parents=True, exist_ok=True)
    marker = directory.joinpath(uuid4().hex)
    handle = marker.open("x")
    # Hold the marker lock even while queued. Kernel release on worker exit lets
    # stale markers expire without timing out live saves.
    flock(handle, LOCK_EX)
    error_message = translated("error.5xx.message") or "An unexpected server error occurred."

    def finished(future):
        try:
            future.result()
        except Exception:
            LOGGER.exception("Configuration task failed")
            # `main.py` announces a set CONFIG_CHANGED as "applied successfully" on the next page.
            DATA.update({"CONFIG_CHANGED": False})
            flash_from_task(DATA, {"content": error_message, "type": "error"})
        finally:
            try:
                marker.unlink(missing_ok=True)
            finally:
                handle.close()
            DATA["RELOADING"] = active_config_tasks() > 0

    try:
        DATA.update({"RELOADING": True, "LAST_RELOAD": time()})
        future = CONFIG_TASKS_EXECUTOR.submit(task, *args, **kwargs)
    except Exception:
        try:
            marker.unlink(missing_ok=True)
        finally:
            handle.close()
        DATA["RELOADING"] = active_config_tasks() > 0
        raise
    future.add_done_callback(finished)
    return future


def _sanitize_filename(name: str) -> str:
    """Strip path separators, null bytes, and control characters from an uploaded filename."""
    return "".join(ch for ch in name if ch >= " " and ch != "\x7f").replace("/", "").replace("\\", "").strip()


def wait_applying():
    """Wait, at most `WAIT_APPLYING_TIMEOUT` seconds, for the scheduler to finish a pending apply."""
    deadline = monotonic() + WAIT_APPLYING_TIMEOUT
    while monotonic() < deadline:
        try:
            db_metadata = API_CLIENT.get_metadata()
        except (ApiClientError, ApiUnavailableError) as e:
            LOGGER.error(f"An error occurred when checking for changes in the database : {e}")
            sleep(1)
            continue
        if not any(v for k, v in db_metadata.items() if k in SCHEDULER_PENDING_KEYS):
            return
        LOGGER.warning("Scheduler is already applying a configuration, retrying in 1s ...")
        sleep(1)

    # The write goes ahead: the API takes it and the scheduler applies it on its next pass.
    LOGGER.error(f"The scheduler is still applying a configuration after {WAIT_APPLYING_TIMEOUT}s, saving anyway")


def verify_data_in_form(
    data: Optional[Dict[str, Union[Tuple, Any]]] = None, err_message: str = "", redirect_url: str = "", next: bool = False
) -> Union[bool, Response]:
    if not request.form:
        return handle_error(translated("utils.flash.invalid_request") or "Invalid request", redirect_url, next, "error")

    LOGGER.debug(f"Verifying data in form: {data}")
    LOGGER.debug(f"Request form keys: {list(request.form)}")

    # Loop on each key in data
    for key, values in (data or {}).items():
        if key not in request.form:
            return handle_error(translated("utils.flash.missing_form", key=key) or f"Missing {key} in form", redirect_url, next, "error")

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
            return Response(translated("flash.cors_or_ajax_request_required") or "CORS or AJAX request required", status=403)

        return f(*args, **kwargs)

    return decorated_function


def get_redis_client(master_chose_redis: bool = False):
    """
    Get a Redis client using configuration from BW_CONFIG.

    ``master_chose_redis`` is for a worker booting its session backend after the gunicorn master
    picked Redis (``UI_SESSION_BACKEND=redis``): the worker never re-reads ``USE_REDIS`` and keeps
    the client when Redis is unreachable, so the resilient session falls back by itself instead of
    the worker switching backends. Nothing is cached on ``g`` and nothing is flashed.

    The client itself is memoised process-wide by ``common_utils.get_redis_client``,
    keyed on the connection parameters, so background executor threads share the
    same pool as request threads. The ``flask.g`` cache on top of it only saves the
    repeated BW_CONFIG DB query within a single request, and stores ``None`` too
    (Redis disabled or unreachable) so we don't keep re-probing. Outside of a
    request context (e.g. background executor threads, CLI) nothing is cached on
    ``g`` and ``flash`` is skipped.
    """
    if not master_chose_redis and has_request_context() and "bw_redis_client" in g:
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
            "REDIS_CLUSTER_NODES",
            "REDIS_PORT",
            "REDIS_DATABASE",
            "REDIS_TIMEOUT",
            "REDIS_KEEPALIVE_POOL",
            "REDIS_SSL",
            "REDIS_SSL_VERIFY",
            "REDIS_SSL_CA",
            "REDIS_USERNAME",
            "REDIS_PASSWORD",
            "REDIS_SENTINEL_HOSTS",
            "REDIS_SENTINEL_USERNAME",
            "REDIS_SENTINEL_PASSWORD",
            "REDIS_SENTINEL_MASTER",
        ),
    )

    use_redis = master_chose_redis or db_config.get("USE_REDIS", "no") == "yes"

    redis_client = get_common_redis_client(
        use_redis=use_redis,
        redis_host=db_config.get("REDIS_HOST"),
        redis_cluster_nodes=db_config.get("REDIS_CLUSTER_NODES", ""),
        redis_port=db_config.get("REDIS_PORT", "6379"),
        redis_db=db_config.get("REDIS_DATABASE", "0"),
        redis_timeout=db_config.get("REDIS_TIMEOUT", "1000.0"),
        redis_keepalive_pool=db_config.get("REDIS_KEEPALIVE_POOL", "10"),
        redis_ssl=db_config.get("REDIS_SSL", "no") == "yes",
        redis_ssl_verify=(db_config.get("REDIS_SSL_VERIFY", "yes") or "yes").lower() == "yes",
        redis_ssl_ca=db_config.get("REDIS_SSL_CA") or None,
        redis_username=db_config.get("REDIS_USERNAME") or None,
        redis_password=db_config.get("REDIS_PASSWORD") or None,
        redis_sentinel_hosts=db_config.get("REDIS_SENTINEL_HOSTS", []),
        redis_sentinel_username=db_config.get("REDIS_SENTINEL_USERNAME") or None,
        redis_sentinel_password=db_config.get("REDIS_SENTINEL_PASSWORD") or None,
        redis_sentinel_master=db_config.get("REDIS_SENTINEL_MASTER", ""),
        logger=LOGGER,
        keep_unreachable=master_chose_redis,
    )

    if master_chose_redis:
        return redis_client

    if use_redis and not redis_client and has_request_context():
        flash(translated("utils.flash.couldn_t_connect_redis") or "Couldn't connect to redis", "error")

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


# The session cookie is named per request, not per worker. Behind a proxy (X-Forwarded-For set)
# it is a `__Host-` cookie, which the browser only accepts over HTTPS with `Secure`; a direct
# http://host:7000 visit cannot use that prefix at all, so it gets the plain name. This used to be
# decided once per worker, in before_request, on the worker's first request -- but flask-session
# opens the session *before* before_request runs, so the first request of every fresh worker was
# read under the default name, came up anonymous, and its response overwrote the user's cookie
# with an empty session: a logout on every gunicorn max_requests recycle (H10). It also let the
# first request of a worker choose the name for every user of that worker.
PROXIED_SESSION_COOKIE = "__Host-bw_ui_session"
DIRECT_SESSION_COOKIE = "bw_ui_session"


def session_cookie_for(environ: Dict[str, Any]) -> Tuple[str, bool]:
    """The (name, secure) pair of the session cookie for the request described by ``environ``."""
    if environ.get("HTTP_X_FORWARDED_FOR") is not None:
        return PROXIED_SESSION_COOKIE, True
    return DIRECT_SESSION_COOKIE, False


def bind_session_cookie_per_request(interface: Any) -> None:
    """Make a flask-session interface read and write the per-request cookie of `session_cookie_for`.

    flask-session 0.8 reads the cookie in ``open_session`` straight from
    ``app.config["SESSION_COOKIE_NAME"]``, a key every thread of the worker shares, so it is handed
    a view of the request whose only cookie is this request's session id under that configured name.
    ``save_session`` goes through ``get_cookie_name``/``get_cookie_secure``, overridden here.
    """
    open_session = interface.open_session

    def _open_session(flask_app, req):
        name, _ = session_cookie_for(req.environ)
        return open_session(flask_app, SimpleNamespace(cookies={flask_app.config["SESSION_COOKIE_NAME"]: req.cookies.get(name)}))

    interface.open_session = _open_session
    interface.get_cookie_name = lambda flask_app: session_cookie_for(request.environ)[0]
    interface.get_cookie_secure = lambda flask_app: session_cookie_for(request.environ)[1]


def chain_session_fallback(primary: Any, fallback: Any) -> None:
    """Let a flask-session interface find the sessions another backend holds, and move them over.

    A session missing from ``primary`` is read from ``fallback``; any write to ``primary`` drops the
    fallback copy, and any delete hits both, so a logout can never leave a live copy behind to be
    read back. Used with Redis as primary and the file store as fallback: an upgrade from file
    sessions, or a worker that booted before the scheduler stored ``USE_REDIS`` (H18), then costs
    nobody their session when Redis takes over.
    """
    retrieve, upsert, delete = primary._retrieve_session_data, primary._upsert_session, primary._delete_session

    def _fallback_id(store_id: str) -> str:
        return fallback._get_store_id(store_id[len(primary.key_prefix) :])  # noqa: E203

    def _retrieve(store_id):
        data = retrieve(store_id)
        return fallback._retrieve_session_data(_fallback_id(store_id)) if data is None else data

    def _upsert(session_lifetime, session, store_id):
        upsert(session_lifetime, session, store_id)
        fallback._delete_session(_fallback_id(store_id))

    def _delete(store_id):
        delete(store_id)
        fallback._delete_session(_fallback_id(store_id))

    primary._retrieve_session_data, primary._upsert_session, primary._delete_session = _retrieve, _upsert, _delete


# A session with nobody logged in carries only what the login page needs: its form's CSRF token and a
# language picked there. Flask-WTF refuses that token after an hour (WTF_CSRF_TIME_LIMIT's default),
# so keeping the session longer keeps nothing usable -- it only let anyone who can reach /login fill
# the non-evicting broker with 12 h keys, one per request (H17).
ANONYMOUS_SESSION_SECONDS = 3600


def cap_anonymous_session_lifetime(interface: Any) -> None:
    """Store a session that no user is logged into (no Flask-Login `_user_id`) for an hour at most."""
    upsert = interface._upsert_session

    def _upsert(session_lifetime, session, store_id):
        if "_user_id" not in session:
            session_lifetime = min(session_lifetime, timedelta(seconds=ANONYMOUS_SESSION_SECONDS))
        upsert(session_lifetime, session, store_id)

    interface._upsert_session = _upsert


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
