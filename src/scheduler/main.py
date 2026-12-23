#!/usr/bin/env python3

from argparse import ArgumentParser
from base64 import b64encode
from contextlib import suppress
from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from gc import collect
from io import BytesIO
from os import _exit, environ, getenv, getpid, sep, walk
from os.path import join
from pathlib import Path
from shutil import rmtree
from signal import SIGINT, SIGTERM, signal, SIGHUP
from stat import S_IRGRP, S_IRUSR, S_IWUSR, S_IXGRP, S_IXUSR
from subprocess import run as subprocess_run, DEVNULL, STDOUT
from sys import executable as sys_executable, path as sys_path
from tarfile import open as tar_open
from threading import Event, Lock
from time import sleep
from traceback import format_exc
from typing import Any, Dict, List, Literal, Mapping, Optional, Set, Tuple, Union

BUNKERWEB_PATH = Path(sep, "usr", "share", "bunkerweb")

for deps_path in [BUNKERWEB_PATH.joinpath(*paths).as_posix() for paths in (("deps", "python"), ("utils",), ("gen",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from schedule import every as schedule_every, run_pending

from common_utils import (  # type: ignore
    acquire_db_lock,
    bytes_hash,
    create_plugin_tar_gz,
    DatabaseLockBusy,
    dict_to_frozenset,
    handle_docker_secrets,
    parse_duration_int,
    PLUGIN_REMOVAL_PENDING_CHECKSUM,
    plugin_tar_exclude,
    release_db_lock,
)
from custom_configs_drift import (  # type: ignore
    DRIFT_SETTING,
    PROJECTION_STATE_PATH,
    custom_config_path,
    forget_projection,
    get_drift_policy,
    is_as_written,
    log_drift,
    log_refusal,
    move_dotted_copies,
    parked_files,
    read_database_files,
    read_projection,
    record_held_files,
    write_projection,
)
from custom_configs_validation import NAME_ERROR_MESSAGE  # type: ignore
from env_file import format_env_lines, parse_env_file  # type: ignore
from logger import getLogger  # type: ignore
from jobs import _write_atomic  # type: ignore
from manual_plugins import read_manual_plugin  # type: ignore
from cache_restore import (  # type: ignore
    cache_tree,
    checked_cache_path,
    checked_folder_target,
    is_preserved,
    recover_directory,
    restore_directory,
    transaction_markers,
)
from api_client import SchedulerApiClient

from JobScheduler import JobScheduler

# System vars that may leak into API /global_settings defaults but must not
# clobber container env when applied via SCHEDULER.env = ...
_BOOTSTRAP_ENV_KEYS = ("DATABASE_URI", "DATABASE_URI_READONLY", "PYTHONPATH", "PATH")


def _strip_bootstrap_env(env: dict) -> dict:
    """Drop system-only keys returned by /global_settings full=true so the real
    container env (DATABASE_URI etc.) wins on subprocess invocations."""
    for k in _BOOTSTRAP_ENV_KEYS:
        env.pop(k, None)
    return env


APPLYING_CHANGES = Event()

RUN = True
# Set by the SIGHUP handler, consumed by the main loop: rescan /etc/bunkerweb/configs
# before it gets regenerated from the database.
RELOAD_SCAN_CONFIGS = False
SCHEDULER: Optional[JobScheduler] = None
API_CLIENT: Optional[SchedulerApiClient] = None
SCHEDULER_LOCK = Lock()

CUSTOM_CONFIGS_PATH = Path(sep, "etc", "bunkerweb", "configs")
CUSTOM_CONFIGS_PATH.mkdir(parents=True, exist_ok=True)
CUSTOM_CONFIGS_DIRS = (
    "http",
    "stream",
    "server-http",
    "server-stream",
    "default-server-http",
    "modsec",
    "modsec-crs",
    "crs-plugins-before",
    "crs-plugins-after",
)

for custom_config_dir in CUSTOM_CONFIGS_DIRS:
    CUSTOM_CONFIGS_PATH.joinpath(custom_config_dir).mkdir(parents=True, exist_ok=True)

CONFIG_PATH = Path(sep, "etc", "nginx")
NGINX_VARIABLES_PATH = CONFIG_PATH.joinpath("variables.env")

EXTERNAL_PLUGINS_PATH = Path(sep, "etc", "bunkerweb", "plugins")
EXTERNAL_PLUGINS_PATH.mkdir(parents=True, exist_ok=True)

PRO_PLUGINS_PATH = Path(sep, "etc", "bunkerweb", "pro", "plugins")
PRO_PLUGINS_PATH.mkdir(parents=True, exist_ok=True)

TMP_PATH = Path(sep, "var", "tmp", "bunkerweb")
TMP_PATH.mkdir(parents=True, exist_ok=True)
NGINX_TMP_VARIABLES_PATH = TMP_PATH.joinpath("variables.env")

HEALTHY_PATH = TMP_PATH.joinpath("scheduler.healthy")

DB_LOCK_FILE = Path(sep, "var", "lib", "bunkerweb", "db.lock")
LOGGER = getLogger("SCHEDULER")

try:
    HEALTHCHECK_INTERVAL = parse_duration_int(getenv("HEALTHCHECK_INTERVAL", "30"), "s")
except ValueError:
    LOGGER.error("HEALTHCHECK_INTERVAL must be a duration like 30 or 30s, defaulting to 30")
    HEALTHCHECK_INTERVAL = 30

# A change flag is now cleared by the job that applies it, not by us on dispatch. So a flag
# still set this long after our last dispatch means that dispatch never landed, and nothing
# else will ever retry it.
APPLY_RETRY_INTERVAL = int(getenv("APPLY_RETRY_INTERVAL", "300") or 300)
HEALTHCHECK_EVENT = Event()
HEALTHCHECK_LOGGER = getLogger("SCHEDULER.HEALTHCHECK")
# Instances currently reporting the loading state, mapped to how many consecutive healthchecks
# have seen them that way. Drives both the retry cadence and the log level: see healthcheck_job.
LOADING_INSTANCES: Dict[Tuple[str, str], int] = {}
# Re-push on each of the first few passes (the restart case clears within one), then back off to
# one attempt every N passes. Retrying is not free -- see the comment in healthcheck_job.
LOADING_FAST_RETRIES = 3
LOADING_SLOW_RETRY_EVERY = 20
# Consecutive healthchecks that found pending changes on a reachable, non-loading fleet, and the
# rate the re-dispatch drops to after the first. Same shape and the same reason as the loading
# retries above: the first observation is almost always a push that deferred and only needs
# re-dispatching, but a push that keeps failing *before* it can mark anything down is not
# self-limiting. push-configs exits 2 at the render step on a broken template or custom config
# (`Aborting push: NGINX config rendering failed`), which is upstream of both the per-instance
# upload and the failover marking -- so every status stays "up", nothing reports loading, and the
# flags stay raised. Unbounded, that would re-run a full materialize + ProcessPoolExecutor render
# of the whole config tree on the heavy queue every HEALTHCHECK_INTERVAL, ten times more often
# than the 300s re-arm it is meant to improve on.
PENDING_REDISPATCH_PASSES = 0
PENDING_REDISPATCH_SLOW_RETRY_EVERY = 20
# A push-configs this process dispatched for the pending flags is "in flight" for this long, unless a run
# of the job has ended since. A push takes 14 to 54 s on a loaded host, so 120 s covers a slow one, and it
# bounds how long a push that was really lost (worker killed, message dropped) waits for the healthcheck
# net: at most this grace plus one HEALTHCHECK_INTERVAL, against APPLY_RETRY_INTERVAL's 300 s.
PUSH_INFLIGHT_GRACE = 120
# (when, push_fingerprint of the pending flags it acted on or None) of the last push-configs this process
# dispatched successfully (main loop, first start or healthcheck). healthcheck_job runs inline in the polling
# loop (`schedule.run_pending()`), the same thread, so a plain global needs no lock.
LAST_PUSH_DISPATCH: Optional[Tuple[datetime, Optional[str]]] = None
# The polling loop's change baseline (assigned at module level in the main block, below). None outside the
# scheduler process, which disables the "the polling loop has not read this yet" guard in push_already_owed.
old_changes: Optional[dict] = None
# What the change flags and watermarks looked like when a `failover` -> `up` recovery last re-pushed.
# push-configs marks the fleet `failover` when a reload is refused and the previous configuration cannot
# be restored, and the healthcheck flips it back to `up` on its next pass: without this, an unchanged
# broken configuration was re-pushed (and refused again) on every pass. Held in memory on purpose -- a
# scheduler restart earns one more attempt, which is what a restart should do.
FAILED_PUSH_FINGERPRINT = None
# When that hold started, and how long it lasts. push-configs remembers a failing change on the job broker for 30 minutes
# (FULL_PUSH_RETRY_TTL), and this hold must not outlive that memory: a fixed environment (the instance healthy again,
# the broker key expired) has to get the change pushed once more, and the hold then restarts from that dispatch.
FAILED_PUSH_AT: Optional[datetime] = None
FAILED_PUSH_HOLD = 1800

# Shared executor to reuse worker threads across scheduler tasks
SCHEDULER_TASKS_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bw-scheduler-tasks")

try:
    RELOAD_MIN_TIMEOUT = parse_duration_int(getenv("RELOAD_MIN_TIMEOUT", "5"), "s")
except ValueError:
    LOGGER.error("RELOAD_MIN_TIMEOUT must be a duration like 30 or 30s, defaulting to 5")
    RELOAD_MIN_TIMEOUT = 5

DISABLE_CONFIGURATION_TESTING = getenv("DISABLE_CONFIGURATION_TESTING", "no").lower() == "yes"

if DISABLE_CONFIGURATION_TESTING:
    LOGGER.warning("Configuration testing is disabled, changes will be applied without testing (we hope you know what you're doing) ...")


def build_cmd_env() -> Dict[str, str]:
    """Environment handed to the gen/ and save_config subprocesses.

    The logging variables have to travel with it. Without them the child falls back to
    LOG_TYPES=stderr, so on Linux -- where the scheduler runs with LOG_TYPES=file -- every
    error the config saver reports lands in journald while the scheduler log file only keeps
    the one-line "failed" summary, which reads as "no logs at all".
    """
    cmd_env = {
        "PATH": getenv("PATH", ""),
        "PYTHONPATH": getenv("PYTHONPATH", ""),
        "LOG_LEVEL": getenv("LOG_LEVEL", ""),
        "DATABASE_URI": getenv("DATABASE_URI", ""),
    }

    # DEV-2b4: forwarded only when SET. An empty CUSTOM_LOG_LEVEL is not "unset" to the child, it is
    # an override that hides LOG_LEVEL and drops the child back to INFO -- so the scheduler running
    # at DEBUG got a config saver logging at INFO and lost exactly the lines it was raised for.
    # SCHEDULER_LOG_TO_FILE has to travel too: `logger.py` derives LOG_FILE_PATH from it, so a
    # file-logging child with no explicit path fell back to stderr, which on Linux means journald
    # while the scheduler's own log file keeps only the one-line "failed" summary.
    for key in ("TZ", "CUSTOM_LOG_LEVEL", "LOG_TYPES", "LOG_FILE_PATH", "LOG_SYSLOG_ADDRESS", "LOG_SYSLOG_TAG", "SCHEDULER_LOG_TO_FILE", "DATABASE_LOG_LEVEL"):
        value = getenv(key)
        if value:
            cmd_env[key] = value

    for key, value in environ.items():
        if "CUSTOM_CONF" in key:
            cmd_env[key] = value

    return cmd_env


def build_save_variables(snapshot: Dict[str, str], current_environ: Mapping[str, str], plugins: List[Dict[str, Any]]) -> Dict[str, str]:
    """Input of the config saver that follows the restoration of the plugin files.

    The snapshot (`get_config()` after the first save) keeps the stored values of the plugins whose files were not restored yet
    (Database.save_config), so for their settings it is stale: a variable removed since would be written back, and the environment
    is the only source of a new one (`PROPLUG_MULTI_2`) whose key the snapshot does not hold. Those settings therefore come from
    the environment alone; anything else keeps the snapshot merge, which filters out the environment variables that are no setting.

    A key is such a setting only when it names it the way the Configurator (`__find_var`, `__var_is_prefixed`) and `Database.save_config`
    read a key: the setting id, optionally behind a service name (an entry of `SERVER_NAME`) and, for a `multiple` setting, a `_<n>` suffix.
    A key whose readings are all restored settings is matched whichever one the save picks. A key that can also be read as a core
    setting, or as no setting, is not matched: the snapshot merge then applies, as before.
    """
    # id -> is it `multiple`, for every plugin: a key that also names a core setting must not be taken for a restored one
    multiple_by_id = {setting_id: bool(setting.get("multiple")) for plugin in plugins for setting_id, setting in plugin.get("settings", {}).items()}
    restored_ids = {setting_id for plugin in plugins if plugin.get("method") != "manual" for setting_id in plugin.get("settings", {})}
    service_ids = set(snapshot.get("SERVER_NAME", "").split()) | set(current_environ.get("SERVER_NAME", "").split())

    def of_plugin(key: str) -> bool:
        readings = set()
        # the key as is (global), then behind every service name it starts with (a service name may hold underscores)
        for rest in [key] + [key[at + 1 :] for at, char in enumerate(key) if char == "_" and key[:at] in service_ids]:  # noqa: E203
            if rest in multiple_by_id:
                readings.add(rest)
            base, _, suffix = rest.rpartition("_")
            if suffix.isdigit() and multiple_by_id.get(base):
                readings.add(base)
        return bool(readings) and readings <= restored_ids

    merged = {key: value for key, value in snapshot.items() if not of_plugin(key)}
    merged.update({key: value for key, value in current_environ.items() if key in snapshot or of_plugin(key)})
    return {key: value for key, value in merged.items() if "CUSTOM_CONF" not in key}


def changes_from_metadata(db_metadata: dict) -> dict:
    """The change flags the polling loop compares from one iteration to the next."""
    return {
        "pro_plugins_changed": db_metadata["pro_plugins_changed"],
        "last_pro_plugins_change": db_metadata["last_pro_plugins_change"],
        "external_plugins_changed": db_metadata["external_plugins_changed"],
        "last_external_plugins_change": db_metadata["last_external_plugins_change"],
        "custom_configs_changed": db_metadata["custom_configs_changed"],
        "last_custom_configs_change": db_metadata["last_custom_configs_change"],
        "plugins_config_changed": db_metadata["plugins_config_changed"],
        "instances_changed": db_metadata["instances_changed"],
        "last_instances_change": db_metadata["last_instances_change"],
        "certificates_changed": db_metadata.get("certificates_changed", False),
        "last_certificates_change": db_metadata.get("last_certificates_change"),
    }


def push_fingerprint(changes: dict) -> str:
    """A comparable digest of the change flags and their watermarks (see FAILED_PUSH_FINGERPRINT)."""
    return repr(sorted(changes.items()))


# The change flags a job clears when it acknowledges an apply. Kept in one place: the healthcheck
# re-dispatch and the APPLY_RETRY_INTERVAL re-arm both test it.
PENDING_CHANGE_FLAGS = (
    "pro_plugins_changed",
    "external_plugins_changed",
    "custom_configs_changed",
    "plugins_config_changed",
    "instances_changed",
    "certificates_changed",
)


def has_pending_changes(changes: dict) -> bool:
    """Whether any change flag is still raised, i.e. no job has acknowledged the apply yet.

    `plugins_config_changed` is a {plugin_id: timestamp} dict rather than a bool, so it needs the
    same truthiness test as the others but reads differently; spelling the tuple once is what
    keeps the healthcheck's re-dispatch and the APPLY_RETRY_INTERVAL re-arm from drifting apart,
    which is exactly how `plugins_config_changed` once went missing from one of two copies of
    this list in autoconf.
    """
    return any(changes.get(flag) for flag in PENDING_CHANGE_FLAGS)


def refresh_instance_statuses() -> bool:
    """Ping every registered instance and write the result to its ``status`` column.

    Returns whether the whole fleet answered.

    Must run BEFORE push-configs is dispatched. push-configs filters the registered instances on
    this column and, when every one of them reads "down", deliberately exits 0 and leaves the
    change flags pending for a later run. The column is telemetry this loop writes, so refreshing
    it after the dispatch -- which is what the loop did until now -- handed the worker whatever
    the *previous* scheduler process left behind. On an upgrade that is "down" for every instance,
    so the first push after the migration deferred against a fleet that was already serving:
    CI run 33528164796, autoconf/mysql arm, has push-configs logging "All 1 registered BunkerWeb
    instance(s) are down" at 16:44:14 and the loop logging "All BunkerWeb instances are up" at
    16:44:15 -- one second later and one step too late. Nothing re-examined that decision, so the
    configuration sat unapplied until the APPLY_RETRY_INTERVAL re-arm 300s on, past the health
    window the integration harness (and any orchestrator's readiness probe) allows.
    """
    try:
        success = True
        # Update instance statuses (push + reload happen in the worker now)
        for db_instance in API_CLIENT.get_instances():
            hostname = db_instance["hostname"]
            is_up = API_CLIENT.ping_instance(hostname)
            ret = API_CLIENT.update_instance(hostname, "up" if is_up else "down")
            if ret:
                LOGGER.error(f"Couldn't update instance {hostname} status: {ret}")
            elif not is_up:
                success = False
        return success
    except BaseException as e:
        LOGGER.error(f"Exception while updating instance statuses : {e}")
        return False


def handle_stop(signum, frame):
    current_time = datetime.now().astimezone()
    while APPLYING_CHANGES.is_set() and (datetime.now().astimezone() - current_time).seconds < 30:
        LOGGER.warning("Waiting for the changes to be applied before stopping ...")
        sleep(1)

    if APPLYING_CHANGES.is_set():
        LOGGER.warning("Timeout reached, stopping without waiting for the changes to be applied ...")

    if SCHEDULER is not None:
        SCHEDULER.clear()
    stop(0)


signal(SIGINT, handle_stop)
signal(SIGTERM, handle_stop)


# The API answered the start-up ping a moment ago; it can still go away right after (a package upgrade
# restarts it while the scheduler starts). 12 x 5 s matches the ping loop's own pace.
STARTUP_READONLY_ATTEMPTS = 12
STARTUP_READONLY_DELAY = 5


def first_run_readonly() -> bool:
    """Is the database read-only, asked before the first-run config saver.

    A failed probe is not "read-only": reading it that way skipped the saver and left a fresh or
    upgraded install without its settings, with a warning that blamed the database. It is re-probed
    for a bounded time. When the API still does not say, nothing is saved and nothing is assumed:
    stop with an error so the supervisor restarts the scheduler.
    """
    readonly = API_CLIENT.wait_readonly_state(attempts=STARTUP_READONLY_ATTEMPTS, delay=STARTUP_READONLY_DELAY)
    if readonly is None:
        LOGGER.error(
            f"Cannot tell whether the database is read-only: the API stopped answering after the start-up ping ({STARTUP_READONLY_ATTEMPTS} probes). "
            "The configuration was not saved, stopping so the scheduler is restarted ..."
        )
        stop(1)
    return readonly


def rescan_configs_on_reload() -> bool:
    """SIGHUP asked for a rescan of /etc/bunkerweb/configs: run it when the database is writable.

    True when the rescan found changes. The request is consumed only on a real answer; while the API
    cannot say, it stays armed and the next tick asks again, so a transient failure loses nothing.
    """
    global RELOAD_SCAN_CONFIGS

    if not RELOAD_SCAN_CONFIGS:
        return False
    readonly = API_CLIENT.readonly_state()
    if readonly is None:
        return False
    RELOAD_SCAN_CONFIGS = False
    return not readonly and check_configs_changes(generate=False)


# Function to catch SIGHUP and reload the scheduler (save_config stays in scheduler per spec)
def handle_reload(signum, frame):
    global RELOAD_SCAN_CONFIGS

    try:
        if SCHEDULER is not None and RUN:
            readonly = API_CLIENT.wait_readonly_state() if API_CLIENT else False
            if readonly is None:
                LOGGER.error(
                    "Cannot tell whether the database is read-only (API unreachable?), the changes in the configuration were not saved, send SIGHUP again"
                )
                return
            if readonly:
                LOGGER.warning("The database is read-only, no need to save the changes in the configuration as they will not be saved")
                return

            RELOAD_SCAN_CONFIGS = True
            cmd_env = build_cmd_env()

            proc = subprocess_run(
                [
                    sys_executable,
                    BUNKERWEB_PATH.joinpath("gen", "save_config.py").as_posix(),
                    "--settings",
                    BUNKERWEB_PATH.joinpath("settings.json").as_posix(),
                    "--variables",
                    join(sep, "etc", "bunkerweb", "variables.env"),
                ],
                stdin=DEVNULL,
                stderr=STDOUT,
                check=False,
                env=cmd_env,
            )
            if proc.returncode != 0:
                LOGGER.error("Config saver failed, configuration will not work as expected...")
        else:
            LOGGER.warning("Ignored reload operation because scheduler is not running ...")
    except BaseException as e:
        LOGGER.error(f"Exception while reloading scheduler : {e}")


signal(SIGHUP, handle_reload)


def stop(status):
    Path(sep, "var", "run", "bunkerweb", "scheduler.pid").unlink(missing_ok=True)
    HEALTHY_PATH.unlink(missing_ok=True)
    SCHEDULER_TASKS_EXECUTOR.shutdown(wait=False)
    _exit(status)


def _drift_policy_value() -> str:
    """``CUSTOM_CONFIGS_DRIFT`` as this process can see it: environment first, database second.

    The database half is not optional. The worker reads the same setting from the database on
    every job -- `worker/tasks.py` clears the job environment and overlays `db.get_config()`,
    defaults included, before running one -- so reading only `getenv` here would let the two
    projections of the SAME folder disagree: a value set in the web UI would apply in the worker
    and be ignored here, which on all-in-one and Linux means the two writers of one directory
    follow different policies.
    """
    raw = getenv(DRIFT_SETTING, "").strip()
    if raw:
        return raw
    if API_CLIENT is None:
        return ""
    # `suppress(Exception)` and not BaseException: a SIGTERM landing inside the HTTP call must stop
    # the scheduler rather than be absorbed into "use the default".
    with suppress(Exception):
        return API_CLIENT.get_config().get(DRIFT_SETTING) or ""
    return ""


def _remove_tree_except(root: Path, keep: Set[Path]) -> None:
    """Delete ``root`` and what is below it, except the files in ``keep`` and the folders that hold one.

    A symlink is unlinked, never followed.
    """
    if root.is_symlink() or not root.is_dir():
        if root not in keep:
            with suppress(OSError):
                root.unlink()
        return
    with suppress(OSError):
        for entry in list(root.iterdir()):
            _remove_tree_except(entry, keep)
    with suppress(OSError):  # not empty: it holds a kept file
        root.rmdir()


def generate_custom_configs(
    configs: Optional[List[Dict[str, Any]]] = None, *, original_path: Union[Path, str] = CUSTOM_CONFIGS_PATH, restore_only: bool = False
):
    if not isinstance(original_path, Path):
        original_path = Path(original_path)

    # Fetched BEFORE the removal, not after it as it used to be: the drift report compares what is
    # on disk with what is about to replace it, so it needs both halves while both still exist.
    if configs is None:
        assert API_CLIENT is not None
        configs = API_CLIENT.get_custom_configs()

    # The folder is a projection of bw_custom_configs and this is where an operator's hand edit
    # used to disappear without a trace. Drift is measured against the manifest this projection
    # left behind, NOT against the current rows: the rows move on their own, and a folder that has
    # not caught up with them yet is a pending update rather than an edit. `overwrite` (the
    # default) keeps today's behaviour and only names it; `refuse` writes nothing at all and leaves
    # the resolution to the operator -- deliberately the whole folder and not just the drifted
    # file, so the tree is never left in a state neither side asked for.
    policy = get_drift_policy(_drift_policy_value())
    previous = read_projection()
    drifts = log_drift(LOGGER, original_path, configs, policy, previous)
    if drifts and policy == "refuse":
        log_refusal(LOGGER, original_path, drifts)
        return

    # A manual source file is the operator's copy until its replacement is safely written: the next scan
    # reads the folder as the whole truth, so a file removed here and not rewritten (a full disk, an
    # unwritable folder) would cost its row at that scan. Only the atomic write below may replace it.
    preserved = {custom_config_path(original_path, config) for config in configs if config.get("method") == "manual" and not config.get("is_draft")}

    # Nor may the files with a dot in their name that no scan imports.
    parked = parked_files(original_path, configs, previous)
    preserved |= parked

    # Remove old custom configs files
    if not restore_only and original_path.is_dir():
        LOGGER.info("Removing old custom configs files ...")
        for file in original_path.glob("*/*"):
            if file.is_symlink() or file.is_file():
                if file not in preserved:
                    with suppress(OSError):
                        file.unlink()
            elif file.is_dir():
                _remove_tree_except(file, preserved)

    if configs:
        LOGGER.info("Generating new custom configs ...")
        original_path.mkdir(parents=True, exist_ok=True)
        for custom_config in configs:
            try:
                if custom_config.get("is_draft"):
                    continue
                # An empty manual config is still a file: it came from an empty `.conf`, and without it the
                # next scan no longer finds the row.
                if custom_config["data"] or custom_config.get("method") == "manual":
                    tmp_path = custom_config_path(original_path, custom_config)
                    if restore_only and tmp_path.exists():
                        continue
                    tmp_path.parent.mkdir(parents=True, exist_ok=True)
                    _write_atomic(tmp_path, custom_config["data"] or b"")
                    desired_perms = S_IRUSR | S_IWUSR | S_IRGRP  # 0o640
                    if tmp_path.stat().st_mode & 0o777 != desired_perms:
                        tmp_path.chmod(desired_perms)
            except OSError as e:
                LOGGER.debug(format_exc())
                if custom_config["method"] != "manual":
                    LOGGER.error(
                        f"Error while generating custom configs \"{custom_config['name']}\"{' for service ' + custom_config['service_id'] if custom_config['service_id'] else ''}: {e}"
                    )
            except BaseException as e:
                LOGGER.debug(format_exc())
                LOGGER.error(
                    f"Error while generating custom configs \"{custom_config['name']}\"{' for service ' + custom_config['service_id'] if custom_config['service_id'] else ''}: {e}"
                )

    # Record surviving on-disk bytes after the projection attempt, including files left behind
    # by a failed deletion or write.
    if not restore_only:
        write_projection(original_path, skip=parked, configs=configs)


PLUGIN_VALIDATOR: Any = None


def get_plugin_validator() -> Any:
    """The ``Configurator`` hand-mounted plugins are validated with, built on first use (it loads the core plugins)."""
    global PLUGIN_VALIDATOR

    if PLUGIN_VALIDATOR is None:
        from Configurator import Configurator  # type: ignore

        PLUGIN_VALIDATOR = Configurator(BUNKERWEB_PATH / "settings.json", BUNKERWEB_PATH / "core", [], [], {}, LOGGER)
    return PLUGIN_VALIDATOR


# Plugin directories each generation wrote, by plugins path, as (device, inode). A directory the database has
# no row for is either an uninstalled plugin (it is one of these: remove it) or a plugin copied in since the
# last startup scan (it is not: keep it, the next scan registers it).
_MANAGED_PLUGIN_DIRS: Dict[Path, Dict[str, Tuple[int, int]]] = {}


# Manual plugin edits whose save to the database failed, by plugins path: directory name -> (plugin id, checksum of the row
# the edit was meant to replace, None when there was none). Every generation leaves these directories alone, for as long as
# the process lives, until the row changes (the plugin was removed or updated elsewhere) or a scan saves them.
_UNSAVED_PLUGIN_EDITS: Dict[Path, Dict[str, Tuple[str, Optional[str]]]] = {}


def generate_external_plugins(original_path: Union[Path, str] = EXTERNAL_PLUGINS_PATH):

    def installed_plugin_matches_archive(plugin_content, plugin):
        """Compare content after scheduler-owned permission changes."""
        from tarfile import TarError

        data = plugin.get("data")
        if not data or bytes_hash(data, algorithm="sha256") != plugin["checksum"]:
            return False
        try:
            plugin_content.seek(0)
            with tar_open(fileobj=plugin_content, mode="r:gz") as installed, tar_open(fileobj=BytesIO(data), mode="r:gz") as stored:
                actual = {member.name: member for member in installed.getmembers()}
                expected = {member.name: member for member in stored.getmembers()}
                if actual.keys() != expected.keys():
                    return False
                for name, member in expected.items():
                    current = actual[name]
                    parts = Path(name).parts[1:]
                    mode = member.mode & ~0o022
                    if member.isdir():
                        mode = 0o755
                    elif member.isfile() and len(parts) > 1 and (parts[0] in ("jobs", "bwcli") or (parts[0] == "ui" and parts[-1].endswith(".py"))):
                        mode = 0o750
                    if (current.type, current.mode, current.size, current.linkname) != (member.type, mode, member.size, member.linkname):
                        return False
                    if member.isfile():
                        current_file = installed.extractfile(current)
                        stored_file = stored.extractfile(member)
                        assert current_file is not None and stored_file is not None
                        with current_file, stored_file:
                            if current_file.read() != stored_file.read():
                                return False
                return True
        except (OSError, TarError, ValueError):
            return False

    if not isinstance(original_path, Path):
        original_path = Path(original_path)
    pro = original_path.as_posix().endswith("/pro/plugins")

    assert API_CLIENT is not None
    # only_enabled=True: disabled plugins are skipped so they are never written to the
    # filesystem. The removal loop below then deletes any leftover dir of a newly-disabled
    # plugin (absent from `plugins`), removing it from every runtime glob (Configurator,
    # Templator, JobScheduler, Lua loader). Re-enabling re-materializes it from the DB.
    plugins = API_CLIENT.get_plugins(_type="pro" if pro else "external", with_data=True, only_enabled=True)
    assert plugins is not None, "Couldn't get plugins from API"

    # Remove old external/pro plugins files
    LOGGER.info(f"Removing old/changed {'pro ' if pro else ''}external plugins files ...")
    ignored_plugins: Set[str] = set()
    unsaved = _UNSAVED_PLUGIN_EDITS.get(original_path, {})
    for name, (plugin_id, checksum) in list(unsaved.items()):
        row = next((plugin for plugin in plugins if plugin["id"] == plugin_id), None)
        if (row["checksum"] if row else None) == checksum:
            ignored_plugins |= {name, plugin_id}
        else:
            unsaved.pop(name, None)
    known_plugins: Optional[List[Dict[str, Any]]] = None
    previous_dirs = _MANAGED_PLUGIN_DIRS.get(original_path, {})
    if original_path.is_dir():
        for file in original_path.glob("*"):
            if file.name in ignored_plugins:
                continue
            with suppress(StopIteration, IndexError, FileNotFoundError):
                index = next(i for i, plugin in enumerate(plugins) if plugin["id"] == file.name)

                if file.is_dir():
                    plugin_content = create_plugin_tar_gz(file, arc_root=file.name)
                elif file.is_file():
                    if plugin_tar_exclude(file.as_posix()):
                        LOGGER.debug(f"Excluding file from tar: {file}")
                        continue
                    plugin_content = create_plugin_tar_gz(file, arc_root=file.name)
                else:
                    continue
                if bytes_hash(plugin_content, algorithm="sha256") == plugins[index]["checksum"] or installed_plugin_matches_archive(
                    plugin_content, plugins[index]
                ):
                    ignored_plugins.add(file.name)
                    continue
                LOGGER.debug(f"Checksum of {file} has changed, removing it ...")

            # A hand-mounted plugin the scan refused (or has not registered yet because its manifest is broken) has no
            # usable database row, so the sweep below would delete the only copy of the operator's work.
            if file.is_dir() and not file.is_symlink() and file.joinpath("plugin.json").is_file():
                if known_plugins is None:
                    known_plugins = API_CLIENT.get_plugins(_type="all")
                manifest, problem = read_manual_plugin(file, get_plugin_validator(), known_plugins)
                manifest_id = manifest.get("id") if manifest else None
                stored_plugin = next((plugin for plugin in plugins if plugin["id"] in (file.name, manifest_id)), None)
                if problem and (stored_plugin is None or stored_plugin["method"] == "manual"):
                    ignored_plugins.add(file.name)
                    if isinstance(manifest_id, str):
                        ignored_plugins.add(manifest_id)
                    LOGGER.warning(f"Preserving invalid manual plugin {file.name} during generation: {problem}")
                    continue
                # `plugins` holds the enabled rows only: a row the database has but did not hand over is a disabled
                # plugin, which is removed from disk like any other, not a copy the scan has yet to register.
                if not problem and not pro and stored_plugin is None and not any(plugin["id"] in (file.name, manifest_id) for plugin in known_plugins):
                    try:
                        identity = file.stat()
                    except FileNotFoundError:
                        continue
                    if previous_dirs.get(file.name) != (identity.st_dev, identity.st_ino):
                        LOGGER.info(f"Preserving manual plugin {file.name} until the next startup scan")
                        ignored_plugins.add(file.name)
                        continue

            if file.is_symlink() or file.is_file():
                with suppress(OSError):
                    file.unlink()
            elif file.is_dir():
                rmtree(file, ignore_errors=True)

    if plugins:
        LOGGER.info(f"Generating new {'pro ' if pro else ''}external plugins ...")
        original_path.mkdir(parents=True, exist_ok=True)
        for plugin in plugins:
            if plugin["id"] in ignored_plugins:
                continue

            try:
                if plugin["data"]:
                    with tar_open(fileobj=BytesIO(plugin["data"]), mode="r:gz") as tar:
                        # The archive root is the directory name, which need not be the plugin id.
                        if plugin["method"] == "manual" and any(Path(name).parts and Path(name).parts[0] in ignored_plugins for name in tar.getnames()):
                            continue
                        try:
                            tar.extractall(original_path, filter="fully_trusted")
                        except TypeError:
                            tar.extractall(original_path)

                    # Add u+x permissions to executable files
                    plugin_path = original_path.joinpath(plugin["id"])
                    desired_perms = S_IRUSR | S_IWUSR | S_IXUSR | S_IRGRP | S_IXGRP  # 0o750
                    for subdir, pattern in (
                        ("jobs", "*"),
                        ("bwcli", "*"),
                        ("ui", "*.py"),
                    ):
                        for executable_file in plugin_path.joinpath(subdir).rglob(pattern):
                            if executable_file.stat().st_mode & 0o777 != desired_perms:
                                executable_file.chmod(desired_perms)
            except OSError as e:
                LOGGER.debug(format_exc())
                if plugin["method"] != "manual":
                    LOGGER.error(f"Error while generating {'pro ' if pro else ''}external plugins \"{plugin['name']}\": {e}")
            except BaseException as e:
                LOGGER.debug(format_exc())
                LOGGER.error(f"Error while generating {'pro ' if pro else ''}external plugins \"{plugin['name']}\": {e}")

    if not pro:
        managed_dirs = {}
        for plugin in plugins:
            with suppress(FileNotFoundError):
                identity = original_path.joinpath(plugin["id"]).stat()
                managed_dirs[plugin["id"]] = (identity.st_dev, identity.st_ino)
        _MANAGED_PLUGIN_DIRS[original_path] = managed_dirs


def generate_caches():
    assert API_CLIENT is not None

    job_cache_files = API_CLIENT.get_jobs_cache_files()
    plugin_cache_files = set()
    plugin_dirs: Set[Path] = set()
    ignored_dirs = set()
    # A plugin whose restore failed keeps whatever the previous generation left on disk, so it is
    # excluded from the sweep below: sweeping it against a cache set the failed row is missing from
    # would delete exactly the material the failure preserved.
    failed_plugins: Set[Path] = set()

    # The first CRS publication can be interrupted before its first DB row exists. Recover that
    # declared transaction target before any row is restored, whatever order the rows arrive in.
    crs_plugin_path = Path(sep, "var", "cache", "bunkerweb", "modsecurity")
    crs_archive_name = f"folder:{crs_plugin_path / 'crs/plugins'}.tgz"
    crs_rows = {row["file_name"]: row for row in job_cache_files if row["plugin_id"] == "modsecurity" and row["job_name"] == "download-crs-plugins"}
    try:
        recover_directory(crs_plugin_path / "crs/plugins")
        # The rendered configuration is the intersection of the manifest and the directory, so half
        # a pair renders a plugin set nobody produced.
        if ("crs-plugins.json" in crs_rows) != (crs_archive_name in crs_rows):
            raise ValueError("Incomplete CRS plugin cache pair; keeping the existing directory and manifest")
    except BaseException as e:
        LOGGER.error(f"Error recovering CRS plugin publication: {e}")
        failed_plugins.add(crs_plugin_path)

    # A directory journal may include its companion manifest. Recover before any row is restored,
    # regardless of database row ordering.
    for row in job_cache_files:
        if not row["file_name"].endswith(".tgz"):
            continue
        job_path = Path(sep, "var", "cache", "bunkerweb", row["plugin_id"])
        target = job_path.joinpath(row["service_id"] or "", row["file_name"]).parent
        try:
            if row["file_name"].startswith("folder:"):
                target = checked_folder_target(row["file_name"])
            recover_directory(target)
        except BaseException as e:
            LOGGER.error(f"Error recovering cache directory {target}: {e}")
            failed_plugins.add(job_path)

    for job_cache_file in job_cache_files:
        job_path = Path(sep, "var", "cache", "bunkerweb", job_cache_file["plugin_id"])
        plugin_dirs.add(job_path)
        cache_path = job_path.joinpath(job_cache_file["service_id"] or "", job_cache_file["file_name"])
        plugin_cache_files.add(cache_path)

        if job_path in failed_plugins:
            continue
        if job_path == crs_plugin_path and job_cache_file["file_name"] == "crs-plugins.json":
            # Published by the archive's own transaction below, never on its own.
            continue

        try:
            if job_cache_file["file_name"].endswith(".tgz"):
                extract_path = cache_path.parent
                if job_cache_file["file_name"].startswith("folder:"):
                    extract_path = checked_folder_target(job_cache_file["file_name"])
                ignored_dirs.add(extract_path)
                ignored_dirs.update(transaction_markers(extract_path))
                # Staged, then renamed into place: the rmtree-then-extract this replaces published
                # an EMPTY directory whenever the extraction failed or the process was killed
                # between the two, and `filter="fully_trusted"` extracted whatever the archive
                # claimed. `restore_directory` pre-validates every member (CVE-2025-4517).
                if job_path == crs_plugin_path and job_cache_file["file_name"] == crs_archive_name:
                    manifest = crs_rows.get("crs-plugins.json")
                    if manifest is None:
                        raise ValueError("CRS plugin manifest not found in database")
                    restore_directory(extract_path, job_cache_file["data"], crs_plugin_path / "crs-plugins.json", manifest["data"])
                else:
                    restore_directory(extract_path, job_cache_file["data"])
                LOGGER.debug(f"Restored cache directory {extract_path}")
                continue
            checked_path = checked_cache_path(job_path, job_cache_file["service_id"] or "", job_cache_file["file_name"])
            _write_atomic(checked_path, job_cache_file["data"])
            desired_perms = S_IRUSR | S_IWUSR | S_IRGRP  # 0o640
            if checked_path.stat().st_mode & 0o777 != desired_perms:
                checked_path.chmod(desired_perms)
            LOGGER.debug(f"Restored cache file {job_cache_file['file_name']}")
        except BaseException as e:
            LOGGER.error(f"Exception while restoring cache file {job_cache_file['file_name']} :\n{e}")
            failed_plugins.add(job_path)

    for plugin_path in plugin_dirs:
        if plugin_path in failed_plugins or not plugin_path.is_dir():
            continue
        for resource_path in sorted(cache_tree(plugin_path), key=lambda path: len(path.parts), reverse=True):
            if is_preserved(resource_path, ignored_dirs):
                continue

            LOGGER.debug(f"Checking if {resource_path} should be removed")
            if resource_path not in plugin_cache_files and (resource_path.is_symlink() or resource_path.is_file()):
                LOGGER.debug(f"Removing non-cached file {resource_path}")
                resource_path.unlink(missing_ok=True)
                if resource_path.parent.is_dir() and not list(resource_path.parent.iterdir()):
                    LOGGER.debug(f"Removing empty directory {resource_path.parent}")
                    rmtree(resource_path.parent, ignore_errors=True)
                    if resource_path.parent == plugin_path:
                        break
                continue
            elif not resource_path.is_symlink() and resource_path.is_dir() and not list(resource_path.iterdir()):
                LOGGER.debug(f"Removing empty directory {resource_path}")
                rmtree(resource_path, ignore_errors=True)
                continue
            elif resource_path.is_symlink():
                # A cached symlink (Let's Encrypt live/* -> archive/*) is a cache entry, not a
                # permission target: chmod would follow it onto the file it points at.
                continue

            # DEV-2b4: directories ONLY. Everything reaching here that is not a directory is a
            # RETAINED cache file (the first branch already unlinked the non-cached ones), and it was
            # restored 0640 a few lines up -- chmod-ing it 0750 handed every cached credential,
            # certificate key and job payload the execute bit back on every sweep.
            if resource_path.is_dir():
                desired_perms = S_IRUSR | S_IWUSR | S_IRGRP | S_IXUSR | S_IXGRP  # 0o750
                if resource_path.stat().st_mode & 0o777 != desired_perms:
                    resource_path.chmod(desired_perms)


def apply_rearm_due(changes: dict, last_dispatch, now) -> bool:
    """Whether the APPLY_RETRY_INTERVAL re-arm should forget the baseline and dispatch again.

    Never for the configuration a failover already rejected (FAILED_PUSH_FINGERPRINT): that one stays
    pending with every instance up, and re-arming it would re-push it every interval. The hold lasts
    FAILED_PUSH_HOLD, after which it is pushed once more (see failed_push_holds).
    """
    return (
        has_pending_changes(changes)
        and last_dispatch is not None
        and (now - last_dispatch).total_seconds() >= APPLY_RETRY_INTERVAL
        and not failed_push_holds(push_fingerprint(changes), now)
    )


def failed_push_holds(fingerprint: str, now: Optional[datetime] = None) -> bool:
    """Whether this fingerprint is the rejected configuration and its hold (FAILED_PUSH_HOLD) has not run out.

    Pure apart from stamping a hold that was set without a start. A dispatch of the held change restarts the hold
    (`note_push_dispatch`), so an expired hold lets exactly one more push through.
    """
    global FAILED_PUSH_AT
    if FAILED_PUSH_FINGERPRINT is None or fingerprint != FAILED_PUSH_FINGERPRINT:
        return False
    now = now or datetime.now().astimezone()
    if FAILED_PUSH_AT is None:
        FAILED_PUSH_AT = now
    return (now - FAILED_PUSH_AT).total_seconds() < FAILED_PUSH_HOLD


def note_push_dispatch(changes: Optional[dict] = None) -> None:
    """Remember that push-configs was just dispatched for these pending flags (None: unknown)."""
    global LAST_PUSH_DISPATCH, FAILED_PUSH_AT
    now = datetime.now().astimezone()
    fingerprint = push_fingerprint(changes) if changes else None
    LAST_PUSH_DISPATCH = (now, fingerprint)
    if fingerprint is not None and fingerprint == FAILED_PUSH_FINGERPRINT:
        FAILED_PUSH_AT = now


def pending_changes_or_none() -> Optional[dict]:
    """The current change flags, or None when the metadata cannot be read."""
    try:
        metadata = API_CLIENT.get_metadata()
        return None if isinstance(metadata, str) else changes_from_metadata(metadata)
    except BaseException as e:
        HEALTHCHECK_LOGGER.debug(f"Could not read the change flags: {e}")
        return None


def push_already_owed(changes: dict) -> bool:
    """Whether a push-configs for these pending flags is already on its way, so the healthcheck must not add another.

    The healthcheck runs at the top of a polling tick, before the loop reads the metadata, so a save that just
    landed is seen by the healthcheck first. Two cases:
      - the loop's baseline differs from the flags: it has not read them yet and dispatches in this same tick;
      - this process dispatched a push for these very flags less than PUSH_INFLIGHT_GRACE ago and no run of the
        job has ended since: it is queued or running (the heavy queue runs one job at a time, so a second
        dispatch would only render, push and reload everything again after the first, and the UI waits for both).
    A run that ended with the flags still raised (deferred, unconfirmed reload, failed render) is not in flight:
    that is the lost push the re-dispatch exists for. An unreadable run record falls back to the grace alone.
    """
    if old_changes is not None and old_changes != changes:
        return True
    if LAST_PUSH_DISPATCH is None:
        return False
    dispatched, fingerprint = LAST_PUSH_DISPATCH
    if fingerprint != push_fingerprint(changes) or (datetime.now().astimezone() - dispatched).total_seconds() >= PUSH_INFLIGHT_GRACE:
        return False
    try:
        last_run = API_CLIENT.get_last_job_run("push-configs")
        if last_run and datetime.fromisoformat(last_run["end_date"]) >= dispatched:
            return False
    except BaseException as e:
        HEALTHCHECK_LOGGER.debug(f"Could not read the last push-configs run: {e}")
    return True


def failover_retry_is_pointless() -> bool:
    """Whether the configuration is the very one whose push already ended in a failover.

    Records the fingerprint when it is not, so the first recovery is still retried once. Any error
    reading the metadata means "retry": the old behaviour.
    """
    global FAILED_PUSH_FINGERPRINT, FAILED_PUSH_AT
    try:
        metadata = API_CLIENT.get_metadata()
        if isinstance(metadata, str):
            return False
        fingerprint = push_fingerprint(changes_from_metadata(metadata))
    except BaseException as e:
        HEALTHCHECK_LOGGER.error(f"Exception while fingerprinting the pending configuration: {e}")
        return False
    if failed_push_holds(fingerprint):
        return True
    # A new fingerprint, or the hold ran out: this push is the one retry, and the hold starts again from it.
    FAILED_PUSH_FINGERPRINT = fingerprint
    FAILED_PUSH_AT = datetime.now().astimezone()
    return False


def healthcheck_job():
    global PENDING_REDISPATCH_PASSES, FAILED_PUSH_FINGERPRINT, FAILED_PUSH_AT, LAST_PUSH_DISPATCH

    if HEALTHCHECK_EVENT.is_set():
        HEALTHCHECK_LOGGER.warning("Healthcheck job is already running, skipping execution ...")
        return

    try:
        assert API_CLIENT is not None
    except AssertionError:
        return

    HEALTHCHECK_EVENT.set()

    if APPLYING_CHANGES.is_set():
        HEALTHCHECK_EVENT.clear()
        return

    recovered = False
    fleet_reachable = True
    still_loading: Dict[Tuple[str, str], int] = {}
    try:
        for db_instance in API_CLIENT.get_instances():
            hostname = db_instance["hostname"]
            previous_status = db_instance.get("status")
            health = boot = None
            try:
                health, boot = API_CLIENT.get_instance_health(hostname)
            except BaseException as e:
                HEALTHCHECK_LOGGER.error(f"Exception while checking instance {hostname}: {e}")

            if health is None:
                fleet_reachable = False
                HEALTHCHECK_LOGGER.warning(f"Instance {hostname} is not reachable, healthcheck will be retried in {HEALTHCHECK_INTERVAL} seconds ...")
                ret = API_CLIENT.update_instance(hostname, "down")
                if ret:
                    HEALTHCHECK_LOGGER.error(f"Couldn't update instance {hostname} status to down: {ret}")
                continue

            ret = API_CLIENT.update_instance(hostname, "up")
            if ret:
                HEALTHCHECK_LOGGER.error(f"Couldn't update instance {hostname} status to up: {ret}")
                continue

            if previous_status == "failover" and failover_retry_is_pointless():
                HEALTHCHECK_LOGGER.info(
                    f"Instance {hostname} answers again after a failover, but the configuration is unchanged since the last push; not retrying"
                )
            elif previous_status in ("down", "failover"):
                HEALTHCHECK_LOGGER.info(f"Instance {hostname} recovered from {previous_status} → up; will trigger push-configs to re-sync it")
                recovered = True

            # An instance that restarted comes back reachable but keeps IS_LOADING=yes until
            # something pushes it a configuration -- and in that state both timer loops return
            # early, so bad-behavior counting, the metrics flush and the sessions cleanup are all
            # silently dead while the instance serves traffic normally. The down → up transition
            # above misses it whenever the restart fits between two healthchecks, which a ~15s
            # container restart regularly does.
            #
            # Worth more than one attempt, because the loading state is not only a telemetry
            # outage: nine core plugins gate their `is_needed()` on it (mtls, authbasic, blacklist,
            # greylist, whitelist, limit, dnsbl, bunkernet, robotstxt), so an instance holding it
            # answers healthchecks as up while enforcing no client certificates, no basic auth, no
            # blacklist and no rate limit. ModSecurity/CRS, antibot and country filtering are
            # unaffected -- they do not read this flag. A dispatch can also report success without
            # landing (a read-only database makes `run_single` return True without queueing
            # anything), so a single attempt is not a guarantee that anything was tried.
            #
            # Bounded, though, because retrying is not cheap: the instance was marked up above, so
            # each dispatch is a full push-configs -- config render, per-instance upload and a
            # reload of the whole fleet. An unreadable datastore reports "unreadable" instead. A few quick
            # attempts cover the restart case; after that one attempt every LOADING_SLOW_RETRY_EVERY
            # passes keeps a genuinely stuck instance from reloading the fleet every 30s forever.
            # Two different states earn a re-push, and they are not equally urgent.
            #   loading      -- the instance has no configuration to enforce, so the nine plugins
            #                   that gate is_needed() on it are inactive. A real exposure.
            #   needs_config -- a restart kept its configuration and is enforcing all of it; it
            #                   just wants a fresh one. Nothing is bypassed, so this is routine.
            if health in ("loading", "needs_config"):
                # A restart can fit between polls. Without a boot marker only a state change distinguishes it.
                key = (hostname, boot or health)
                attempts = LOADING_INSTANCES.get(key, 0) + 1
                still_loading[key] = attempts
                if attempts <= LOADING_FAST_RETRIES or attempts % LOADING_SLOW_RETRY_EVERY == 0:
                    recovered = True
                    unprotected = health == "loading"
                    if attempts == 1:
                        if unprotected:
                            HEALTHCHECK_LOGGER.warning(
                                f"Instance {hostname} is up but still reports the loading state; will trigger push-configs to re-sync it"
                            )
                        else:
                            HEALTHCHECK_LOGGER.info(
                                f"Instance {hostname} restarted with its configuration preserved and is asking for a fresh one; triggering push-configs"
                            )
                    elif attempts <= LOADING_FAST_RETRIES:
                        HEALTHCHECK_LOGGER.warning(f"Instance {hostname} still reports the {health} state after {attempts} healthchecks; re-pushing")
                    elif unprotected:
                        HEALTHCHECK_LOGGER.error(
                            f"Instance {hostname} has reported the loading state for {attempts} consecutive healthchecks. "
                            "It is serving traffic with mTLS, basic auth, blacklist, greylist and rate limiting inactive; "
                            "re-pushing, but this needs an operator."
                        )
                    else:
                        HEALTHCHECK_LOGGER.error(
                            f"Instance {hostname} has asked for a configuration for {attempts} consecutive healthchecks. "
                            "It is still enforcing the configuration it restarted with, so traffic is protected, but that "
                            "configuration is now stale -- re-pushing, and this needs an operator."
                        )

        # A push that was deferred rather than lost leaves no transition for the branches above to
        # catch. push-configs exits 0 without applying when every registered instance reads
        # "down", and the scheduler's own boot pass then marks them "up" -- so by the first
        # healthcheck there is no down → up edge left to see, the instance is simply up with the
        # change flags still raised. Until now nothing noticed: the APPLY_RETRY_INTERVAL re-arm
        # was the only path back, 300s later, which is the whole reason the mariadb/mysql upgrade
        # arms of CI run 33528164796 timed out with a healthy fleet and an unapplied config.
        #
        # Three guards, none of them decoration:
        #   fleet_reachable -- while an instance is genuinely down the flags are *supposed* to
        #     stay raised and a re-dispatch would just defer again; the down → up branch above
        #     covers that case when it comes back.
        #   not still_loading -- an instance that is up but loading is the *normal* companion of
        #     pending flags (it is loading precisely because the push never landed), and the
        #     branch above deliberately backs that off to one attempt every
        #     LOADING_SLOW_RETRY_EVERY passes because each dispatch is a full render + upload +
        #     fleet reload. Without this clause that backoff is dead: `recovered` is False on the
        #     passes it skips, so this branch would re-dispatch on every one of them.
        #   not readonly -- `run_single` logs an error and returns True on a read-only database
        #     without queueing anything, so the flags can never clear; re-dispatching would emit
        #     a warning and an error every pass, forever.
        if not recovered and fleet_reachable and not still_loading and SCHEDULER is not None and not API_CLIENT.readonly:
            try:
                metadata = API_CLIENT.get_metadata()
                changes = None if isinstance(metadata, str) else changes_from_metadata(metadata)
                if changes is not None and not has_pending_changes(changes):
                    PENDING_REDISPATCH_PASSES = 0
                    FAILED_PUSH_FINGERPRINT = None  # applied: the next failure gets its one retry again
                    FAILED_PUSH_AT = None
                    LAST_PUSH_DISPATCH = None  # applied: nothing is in flight for flags that are clear
                elif (
                    changes is not None
                    and not failed_push_holds(push_fingerprint(changes))
                    # Only the first pass: the every-20th retry is already ten minutes apart and deliberate
                    and not (PENDING_REDISPATCH_PASSES == 0 and push_already_owed(changes))
                ):
                    # A fingerprint equal to the failover-recovery one is the rejected configuration the instance now
                    # stays `up` with: re-pushing it here (every 20th pass included) would loop as the failover did.
                    PENDING_REDISPATCH_PASSES += 1
                    if PENDING_REDISPATCH_PASSES == 1:
                        HEALTHCHECK_LOGGER.warning("Changes are still pending while every instance is up; re-dispatching push-configs ...")
                        recovered = True
                    elif PENDING_REDISPATCH_PASSES % PENDING_REDISPATCH_SLOW_RETRY_EVERY == 0:
                        HEALTHCHECK_LOGGER.error(
                            f"Changes have been pending for {PENDING_REDISPATCH_PASSES} consecutive healthchecks with every instance up. "
                            "The push is failing before it can mark an instance down -- a broken template or custom config would do "
                            "this -- so retrying at the full rate would re-render the whole configuration every pass; re-dispatching "
                            "once now, but this needs an operator."
                        )
                        recovered = True
            except BaseException as e:
                HEALTHCHECK_LOGGER.error(f"Exception while checking for pending changes: {e}")

        if recovered and SCHEDULER is not None:
            try:
                if SCHEDULER.run_single("push-configs"):
                    note_push_dispatch(pending_changes_or_none())
                else:
                    HEALTHCHECK_LOGGER.error("Failed to dispatch push-configs after instance recovery")
            except BaseException as e:
                HEALTHCHECK_LOGGER.error(f"Exception dispatching push-configs after recovery: {e}")
    finally:
        # Rebuilt from this pass rather than discarded per instance, so an unreachable or deleted
        # instance drops out on its own and gets a fresh push if it ever comes back loading.
        LOADING_INSTANCES.clear()
        LOADING_INSTANCES.update(still_loading)
        HEALTHCHECK_EVENT.clear()


if __name__ == "__main__":
    try:
        # Handle Docker secrets first
        docker_secrets = handle_docker_secrets()
        if docker_secrets:
            LOGGER.info(f"Loaded {len(docker_secrets)} Docker secrets")
            environ.update(docker_secrets)

        # Don't execute if pid file exists
        pid_path = Path(sep, "var", "run", "bunkerweb", "scheduler.pid")
        if pid_path.is_file():
            LOGGER.error("Scheduler is already running, skipping execution ...")
            _exit(1)

        # Write pid to file
        pid_path.write_text(str(getpid()), encoding="utf-8")

        del pid_path

        # Parse arguments
        parser = ArgumentParser(description="Job scheduler for BunkerWeb")
        parser.add_argument("--variables", type=str, help="path to the file containing environment variables")
        args = parser.parse_args()

        tmp_variables_path = Path(args.variables) if args.variables else NGINX_TMP_VARIABLES_PATH

        dotenv_env = {}
        if tmp_variables_path.is_file():
            dotenv_env = parse_env_file(tmp_variables_path)

        # Initialize API client
        api_url = getenv("API_URL", dotenv_env.get("API_URL", "http://bw-api:5000"))
        api_token = getenv("API_TOKEN", dotenv_env.get("API_TOKEN", ""))
        API_CLIENT = SchedulerApiClient(api_url, api_token)

        # Wait for API to be ready
        LOGGER.info(f"Waiting for API at {api_url} to be ready ...")
        with API_CLIENT.expect_errors():
            while True:
                try:
                    API_CLIENT.ping()
                    break
                except Exception:
                    LOGGER.warning("API not ready yet, retrying in 5s ...")
                    sleep(5)
        LOGGER.info("API is ready")

        SCHEDULER = JobScheduler(LOGGER, api_client=API_CLIENT, lock=SCHEDULER_LOCK)

        APPLYING_CHANGES.set()

        if first_run_readonly():
            LOGGER.warning("The database is read-only, no need to save the changes in the configuration as they will not be saved")
        else:
            env_file_path = deepcopy(NGINX_TMP_VARIABLES_PATH)
            if args.variables:
                env_file_path = deepcopy(tmp_variables_path)
            else:
                env_file_path.write_text(format_env_lines({key: value for key, value in environ.items() if "CUSTOM_CONF" not in key}), encoding="utf-8")

            cmd_env = build_cmd_env()

            # run the config saver (first-run stays in scheduler per spec)
            proc = subprocess_run(
                [
                    sys_executable,
                    BUNKERWEB_PATH.joinpath("gen", "save_config.py").as_posix(),
                    "--settings",
                    BUNKERWEB_PATH.joinpath("settings.json").as_posix(),
                    "--first-run",
                    "--variables",
                    env_file_path.as_posix(),
                ],
                stdin=DEVNULL,
                stderr=STDOUT,
                check=False,
                env=cmd_env,
            )
            if proc.returncode != 0:
                LOGGER.error("Config saver failed, configuration will not work as expected...")

        ready = False
        # Two different failures used to print the same line. `get_metadata()` returns the API
        # error as a STRING (scheduler/api_client.py), so an authentication or transport failure
        # was reported as "Database is not initialized" -- a claim about the database made by a
        # call that never reached it. On the Linux arm that is exactly what a missing API token
        # looks like: the readonly probe fails first (it used to skip the configuration saver as if
        # the database were read-only, see `first_run_readonly`), and this loop then spins for the
        # whole stack-wait window with 60 identical warnings and no mention of the API. Print what
        # actually happened.
        while not ready:
            db_metadata = API_CLIENT.get_metadata()
            if isinstance(db_metadata, str):
                LOGGER.warning(f"Could not read the database metadata from the API, retrying in 5s ... : {db_metadata}")
            elif not db_metadata["is_initialized"]:
                LOGGER.warning("Database is not initialized, retrying in 5s ...")
            else:
                ready = True
                continue
            sleep(5)

        env = API_CLIENT.get_config()
        _strip_bootstrap_env(env)
        tz = getenv("TZ")
        if tz:
            env["TZ"] = tz

        # Instantiate scheduler environment
        SCHEDULER.env = env | {"RELOAD_MIN_TIMEOUT": str(RELOAD_MIN_TIMEOUT)}

        task_futures: List[Future] = []

        scheduler_first_start = db_metadata["scheduler_first_start"]

        LOGGER.info("Scheduler started ...")

        def run_config_saver(log_message: str) -> bool:
            readonly = API_CLIENT.wait_readonly_state()
            if readonly is None:
                LOGGER.error("Cannot tell whether the database is read-only (API unreachable?), plugins settings changes were not saved")
                return False
            if readonly:
                LOGGER.warning("The database is read-only, no need to save plugins settings changes as they will not be saved")
                return False

            LOGGER.info(log_message)
            env_file_path = deepcopy(NGINX_TMP_VARIABLES_PATH)
            if args.variables:
                env_file_path = deepcopy(tmp_variables_path)
            else:
                try:
                    plugins = API_CLIENT.get_plugins()
                except Exception as e:
                    # Without the plugin list the old merge applies: the snapshot stays the base of the input.
                    LOGGER.warning(f"Couldn't list the plugins to build the config saver input, using the stored configuration only: {e}")
                    plugins = []
                env_file_path.write_text(format_env_lines(build_save_variables(env, environ, plugins)), encoding="utf-8")

            cmd_env = build_cmd_env()

            proc = subprocess_run(
                [
                    sys_executable,
                    BUNKERWEB_PATH.joinpath("gen", "save_config.py").as_posix(),
                    "--settings",
                    BUNKERWEB_PATH.joinpath("settings.json").as_posix(),
                    "--variables",
                    env_file_path.as_posix(),
                ],
                stdin=DEVNULL,
                stderr=STDOUT,
                check=False,
                env=cmd_env,
            )
            if proc.returncode != 0:
                LOGGER.error("Config saver failed, configuration will not work as expected...")
                return False
            return True

        def check_configs_changes(*, generate: bool = True) -> Optional[bool]:
            # Checking if any custom config has been created by the user
            assert API_CLIENT is not None, "API_CLIENT is not defined"
            LOGGER.info("Checking if there are any changes in custom configs ...")
            custom_configs = []
            db_configs = API_CLIENT.get_custom_configs()
            changes = False
            refused = ""
            held_files: List[Path] = []  # read from disk and stored as they are: the folder held them
            marker = CUSTOM_CONFIGS_PATH / ".bw-managed"

            def mark_managed() -> None:
                try:
                    marker.touch(exist_ok=False)
                except OSError as e:
                    LOGGER.warning(f"Couldn't mark the manual custom configs folder as managed: {e}")

            def scan_error(error: OSError) -> None:
                raise error

            # The save below replaces EVERY manual row with what this scan found, so a scan that saw less than is on
            # disk deletes rows. `Path.rglob` swallows an unreadable subfolder, hence `walk` with an error hook, and an
            # unreadable file stops the scan too: nothing is saved, nothing is regenerated, rows and files stay as they are.
            try:
                CUSTOM_CONFIGS_PATH.mkdir(parents=True, exist_ok=True)
                # A new database never held the rows: the files are the last copy. They are imported, and one no scan imports (a dot in
                # its name) stays. Forgotten for good, because this scan can be refused and the next one is no longer a first start.
                if scheduler_first_start:
                    try:
                        forget_projection()
                    except OSError as e:
                        # Going on would end the first start: the next scan and push-configs would then trust it and remove the files.
                        LOGGER.error(
                            f"Couldn't remove {PROJECTION_STATE_PATH}, which describes the custom configs of another database: {e}. "
                            "Remove it by hand, then start the scheduler again. No file was changed."
                        )
                        stop(1)
                written = read_projection()
                from_database = read_database_files()
                move_dotted_copies(LOGGER, CUSTOM_CONFIGS_PATH, db_configs, written)
                row_files = {custom_config_path(CUSTOM_CONFIGS_PATH, config) for config in db_configs if not config.get("is_draft")}
                for root, _, names in walk(CUSTOM_CONFIGS_PATH, onerror=scan_error):
                    for name in sorted(names):
                        if not name.endswith(".conf"):
                            continue
                        file = Path(root, name)
                        if len(file.parts) > len(CUSTOM_CONFIGS_PATH.parts) + 3:
                            LOGGER.warning(f"Custom config file {file} is not in the correct path, skipping ...")
                            continue

                        # A dot is kept in a stored row's own file only: the name rule refuses it for a new one.
                        if "." in file.stem and file not in row_files:
                            LOGGER.warning(
                                f"Custom config file {file} is not imported. {NAME_ERROR_MESSAGE}. "
                                "The file is left in place; NGINX still loads it where it reads this folder (Linux, all-in-one)."
                            )
                            continue

                        content = file.read_text(encoding="utf-8")
                        service_id = file.parent.name if file.parent.name not in CUSTOM_CONFIGS_DIRS else None
                        config_type = file.parent.parent.name if service_id else file.parent.name

                        saving = True
                        in_db = False
                        from_template = False
                        row = None
                        owner = None
                        for db_conf in db_configs:
                            # The type is part of the identity: a config of another type that shares the service and the
                            # name is not this file. The API spells the type with underscores, the folder with hyphens.
                            if (
                                db_conf["service_id"] == service_id
                                and db_conf["name"] == file.stem
                                and db_conf["type"].replace("-", "_") == config_type.replace("-", "_")
                            ):
                                in_db = True
                                row = db_conf
                                owner = db_conf.get("method")
                                if db_conf["template"]:
                                    from_template = True

                        if from_template or (not in_db and content.startswith("# CREATED BY ENV")):
                            saving = False
                            changes = not from_template
                        # Nobody edited this file since it was written, so it is only older than a row changed since:
                        # submitting it would undo that change. A `manual` row's file is its source and is always read.
                        elif row is not None and owner != "manual" and is_as_written(CUSTOM_CONFIGS_PATH, file, written):
                            saving = False
                            if row.get("is_draft") or (row.get("data") or b"") != file.read_bytes():
                                LOGGER.warning(
                                    f"Custom config file {file} has not changed since it was last written and the stored configuration has: "
                                    "it is not imported, the stored one is kept."
                                )
                        # Unchanged too, and its row is gone: it was deleted. A `manual` file is never in that list.
                        elif (
                            row is None
                            and file.relative_to(CUSTOM_CONFIGS_PATH).as_posix() in from_database
                            and is_as_written(CUSTOM_CONFIGS_PATH, file, written)
                        ):
                            saving = False
                            changes = True  # the folder has to be written again, without it
                            LOGGER.warning(
                                f"Custom config file {file} has not changed since it was written from a configuration that is no longer stored: "
                                "it is not imported, and the next write of the folder removes it."
                            )

                        if saving:
                            custom_configs.append({"value": content, "exploded": (service_id, config_type, file.stem), "is_draft": False})
                            # A submission against a row of another method is dropped: its file is not the stored content.
                            if owner in (None, "manual", "ui", "api"):
                                held_files.append(file)

                managed = not marker.is_symlink() and marker.is_file()
                manual_files = {
                    custom_config_path(CUSTOM_CONFIGS_PATH, config): config
                    for config in db_configs
                    if config.get("method") == "manual" and not config.get("is_draft")
                }
                # walk silently skips linked folders. Check only the source directories below the trusted volume root.
                for file, config in manual_files.items():
                    folders = (file.parent.parent, file.parent) if config.get("service_id") else (file.parent,)
                    if any(folder.is_symlink() or (folder.exists() and not folder.is_dir()) for folder in folders) or file.is_dir():
                        raise OSError(f"Cannot verify the manual custom config path {file}")
                # A row the scan did not find is withdrawn only when this folder is known to have held its file: marked, and
                # listed in the manifest that projections and scans keep in /var/lib/bunkerweb. A new volume, a restored database,
                # or a missing or unreadable manifest give no such proof: the row stays and its file is written from the database.
                held = (read_projection() if managed else None) or {}
                scanned = {(service, kind.replace("-", "_"), name) for service, kind, name in (config["exploded"] for config in custom_configs)}

                def unscanned(config: Dict[str, Any]) -> bool:
                    return (config.get("service_id") or None, config["type"].replace("-", "_"), config["name"]) not in scanned

                def as_scanned(config: Dict[str, Any], *, is_draft: bool = False) -> Dict[str, Any]:
                    exploded = (config.get("service_id"), config["type"], config["name"])
                    return {"value": (config["data"] or b"").decode("utf-8"), "exploded": exploded, "is_draft": is_draft}

                absent = {file: config for file, config in manual_files.items() if unscanned(config)}
                withdrawn = {file for file in absent if not file.is_file() and file.relative_to(CUSTOM_CONFIGS_PATH).as_posix() in held}
                retained = [file for file in absent if file not in withdrawn]
                if not all(file.is_file() for file in retained):
                    LOGGER.warning(
                        "Manual custom configs are missing from a folder with no record of having held them: keeping their rows "
                        "and writing the files from the database. Delete a file again and reload to remove its row."
                    )
                    generate_custom_configs(
                        [config for config in db_configs if custom_config_path(CUSTOM_CONFIGS_PATH, config) not in withdrawn],
                        restore_only=bool(custom_configs or withdrawn),
                    )
                if retained and not custom_configs and not withdrawn:
                    # Nothing on disk to save, so the rows stay as they are. Mark only a folder that now holds them all.
                    if all(file.is_file() for file in retained) and not managed:
                        mark_managed()
                    return False
                # The save replaces every manual row, so the ones kept without a file travel with the scanned ones.
                custom_configs.extend(as_scanned(absent[file]) for file in retained)
                held_files.extend(file for file in retained if file.is_file())
                if custom_configs:
                    # A draft never has a file, so its absence proves nothing.
                    custom_configs.extend(
                        as_scanned(config, is_draft=True)
                        for config in db_configs
                        if config.get("method") == "manual" and config.get("is_draft") and unscanned(config)
                    )
            except (OSError, UnicodeError) as e:
                LOGGER.warning(f"Couldn't completely scan the manual custom configs, keeping the database rows and the source files unchanged: {e}")
                return None

            changes = changes or {hash(dict_to_frozenset(d)) for d in custom_configs} != {hash(dict_to_frozenset(d)) for d in db_configs}

            # With nothing to submit and nothing to withdraw, the save could only be refused (over `manual` drafts).
            if changes and (custom_configs or withdrawn):
                try:
                    if not custom_configs and withdrawn:
                        err = API_CLIENT.save_custom_configs([], "manual", allow_empty_manual=True)
                    else:
                        err = API_CLIENT.save_custom_configs(custom_configs, "manual")
                    if err:
                        LOGGER.error(f"Couldn't save some manually created custom configs to database: {err}")
                        refused = err
                except BaseException as e:
                    LOGGER.error(f"Error while saving custom configs to database: {e}")
                    # An exception whose str() is empty must not read as "nothing was refused":
                    # falling through would regenerate over the edit and delete it.
                    refused = str(e) or type(e).__name__

                # `generate_custom_configs` unlinks EVERY file under CUSTOM_CONFIGS_PATH/*/* before
                # rewriting from the database, so regenerating after a refused write does not merely
                # fail to apply the operator's edit -- it deletes the only copy of it and puts the
                # stale database one back.
                #
                # Port of dev `abb60b1ea`, which returns None here rather than the `changes` flag,
                # and that matters: the SIGHUP rescan below calls this with `generate=False` and
                # reads a truthy return as "set CONFIGS_NEED_GENERATION", which regenerates through
                # the very same unlink a few lines later. Handing back `changes` would leave the
                # guard a no-op on the one runtime path a manual edit travels.
                #
                # Keyed on the refusal MESSAGE and NOT on `API_CLIENT.readonly`: `base_api_client.py`
                # answers True when the API is merely unreachable, so dev's own condition
                # would disarm this guard in exactly the case it is needed. Anchored at the start of
                # the string, because a commit failure behind an advisory returns
                # `Service <name> not found ...\n<reason>` and <name> is operator-chosen -- an
                # unanchored `"read-only" in refused` is disarmed by a service called `read-only.x`.
                #
                # A genuinely read-only database is exempt: nothing can ever be stored there, so the
                # folder has to keep being materialized from the database. Only the boot-time call
                # is affected, the rescan caller below is already gated on `rescan_configs_on_reload()`.
                if refused and not refused.startswith("The database is read-only"):
                    return None

            if generate:
                generate_custom_configs(API_CLIENT.get_custom_configs())
            if not refused:
                record_held_files(CUSTOM_CONFIGS_PATH, held_files, configs=db_configs)

            # Never over a kept row whose file could not be written: its absence must stay without proof.
            if not managed and all(file.is_file() for file in retained):
                mark_managed()
            return changes

        def check_plugin_changes(_type: Literal["external", "pro"] = "external"):
            # Check if any external or pro plugin has been added by the user
            assert API_CLIENT is not None, "API_CLIENT is not defined"
            LOGGER.info(f"Checking if there are any changes in {_type} plugins ...")
            plugin_path = PRO_PLUGINS_PATH if _type == "pro" else EXTERNAL_PLUGINS_PATH
            plugins_before = {file.parent.name for file in plugin_path.glob("*/plugin.json")}
            db_plugins = API_CLIENT.get_plugins(_type=_type)
            external_plugins = []
            tmp_external_plugins = []
            # The edits this scan tries to save (directory name -> id): kept on disk by every generation while the save fails.
            attempted: Dict[str, str] = {}
            # This scan finds every pending edit again, so what an earlier failed save left is rebuilt below.
            _UNSAVED_PLUGIN_EDITS.pop(plugin_path, None)
            # delete_missing reads the list below as "everything else is gone", but it only holds what is new or changed
            # on disk. Every plugin the scan does not own is named so it is spared: the ones the download job (or the
            # pro job) installed, which are never `manual`, and below the manual ones whose files did not change.
            preserve_ids = {plugin["id"] for plugin in db_plugins if plugin["method"] != "manual"}
            # Every plugin the database holds, so a setting id one of them owns is refused here with a sentence
            # instead of by the database with a bare duplicate-key error; the ones accepted below join the list.
            known_plugins = API_CLIENT.get_plugins(_type="all")
            validator = get_plugin_validator()
            for file in sorted(plugin_path.glob("*/plugin.json")):
                plugin_data, problem = read_manual_plugin(file.parent, validator, known_plugins)

                if plugin_data and plugin_data.get("id") == "letsencrypt_dns":
                    continue

                if problem:
                    # A broken manifest is the operator's to fix: report it, keep the directory and any row it already
                    # has (a name that may differ from the id when the manifest is unreadable).
                    LOGGER.error(f"Ignoring invalid {_type} plugin {file.parent.name}: {problem}")
                    preserve_ids.add(file.parent.name)
                    if plugin_data and isinstance(plugin_data.get("id"), str):
                        preserve_ids.add(plugin_data["id"])
                    continue

                known_plugins = [plugin for plugin in known_plugins if plugin["id"] != plugin_data["id"]] + [plugin_data]
                plugin_content = create_plugin_tar_gz(file.parent, arc_root=file.parent.name)

                checksum = bytes_hash(plugin_content, algorithm="sha256")
                common_data = plugin_data | {
                    "type": _type,
                    "page": file.parent.joinpath("ui").is_dir(),
                    "checksum": checksum,
                }
                jobs = common_data.pop("jobs", [])

                with suppress(StopIteration, IndexError):
                    index = next(i for i, plugin in enumerate(db_plugins) if plugin["id"] == common_data["id"])

                    if checksum == db_plugins[index]["checksum"] or db_plugins[index]["method"] != "manual":
                        preserve_ids.add(common_data["id"])
                        continue

                tmp_external_plugins.append(common_data.copy())
                attempted[file.parent.name] = common_data["id"]

                external_plugins.append(
                    common_data
                    | {
                        "method": "manual",
                        # base64 so the bytes survive JSON serialization to the API;
                        # the API decodes it back to bytes before storing (see plugins router).
                        "data": b64encode(plugin_content.getvalue()).decode("ascii"),
                    }
                    | ({"jobs": jobs} if jobs else {})
                )

            # A manual plugin whose removal an earlier synchronisation postponed (its template was still named by a USE_TEMPLATE) has
            # no archive, the removal marker as its checksum, and no directory: the sync below finishes the removal once nothing
            # names the template, whether or not another plugin changed. One that is back on disk goes through the normal update (it
            # is in the list). A NULL checksum is not the marker: a plugin registered without one, or cleared by a pro licence loss.
            pending_removals = {plugin["id"] for plugin in db_plugins if plugin["method"] == "manual" and plugin["checksum"] == PLUGIN_REMOVAL_PENDING_CHECKSUM}
            pending_removals -= preserve_ids | {plugin["id"] for plugin in external_plugins}

            changes = False
            saved_changes = False
            if tmp_external_plugins:
                changes = {hash(dict_to_frozenset(d)) for d in tmp_external_plugins} != {hash(dict_to_frozenset(d)) for d in db_plugins}

                if not changes and not pending_removals:
                    return False

            if changes or pending_removals:
                try:
                    err = API_CLIENT.update_external_plugins(external_plugins, _type=_type, delete_missing=True, preserve_ids=preserve_ids)
                    saved_changes = not err
                    if err:
                        LOGGER.error(
                            f"Couldn't save some manually added {_type} plugins to database: {err}. Keeping them on disk, the next startup scan retries"
                        )
                except BaseException as e:
                    err = str(e) or type(e).__name__
                    LOGGER.error(f"Error while saving {_type} plugins to database: {e}. Keeping them on disk, the next startup scan retries")
                if err:
                    stored = {plugin["id"]: plugin["checksum"] for plugin in db_plugins}
                    _UNSAVED_PLUGIN_EDITS[plugin_path] = {name: (plugin_id, stored.get(plugin_id)) for name, plugin_id in attempted.items()}

            generate_external_plugins(plugin_path)
            plugins_after = {file.parent.name for file in plugin_path.glob("*/plugin.json")}
            return saved_changes or plugins_before != plugins_after

        check_configs_changes()
        plugins_refreshed = []
        try:
            get_plugin_validator()
        except Exception as e:
            LOGGER.error(f"Skipping the scan of manually added plugins because their validation is unavailable: {e}")
        else:
            task_futures.extend(
                [
                    SCHEDULER_TASKS_EXECUTOR.submit(check_plugin_changes, "external"),
                    SCHEDULER_TASKS_EXECUTOR.submit(check_plugin_changes, "pro"),
                ]
            )

        for future in task_futures:
            plugins_refreshed.append(bool(future.result()))

        task_futures.clear()

        if any(plugins_refreshed):
            if run_config_saver("Running config saver after restoring plugin files from database ..."):
                SCHEDULER.update_jobs()
                env = API_CLIENT.get_config()
                _strip_bootstrap_env(env)
                tz = getenv("TZ")
                if tz:
                    env["TZ"] = tz

        LOGGER.info("Running plugins download jobs ...")
        SCHEDULER.run_once(["misc", "pro"])

        db_metadata = API_CLIENT.get_metadata()
        if isinstance(db_metadata, str):
            LOGGER.error(f"Error getting metadata: {db_metadata}")
        elif db_metadata["pro_plugins_changed"] or db_metadata["external_plugins_changed"]:
            task_futures.clear()

            if db_metadata["pro_plugins_changed"]:
                task_futures.append(SCHEDULER_TASKS_EXECUTOR.submit(generate_external_plugins, PRO_PLUGINS_PATH))
            if db_metadata["external_plugins_changed"]:
                task_futures.append(SCHEDULER_TASKS_EXECUTOR.submit(generate_external_plugins))

            for future in task_futures:
                future.result()

            task_futures.clear()

            if API_CLIENT.readonly_state() is True:
                LOGGER.warning("The database is read-only, no need to look for changes in the plugins settings as they will not be saved")
            else:
                # An unknown answer goes through: the saver re-probes and reports it itself.
                run_config_saver("Running config saver to save potential ignored external plugins settings ...")

            SCHEDULER.update_jobs()
            env = API_CLIENT.get_config()
            _strip_bootstrap_env(env)
            tz = getenv("TZ")
            if tz:
                env["TZ"] = tz

        LOGGER.info("Executing scheduler ...")

        del dotenv_env

        FIRST_START = True
        CONFIG_NEED_GENERATION = True
        RUN_JOBS_ONCE = True
        CERTIFICATES_NEED_DEPLOYMENT = False

        changed_plugins = []
        old_changes = {}
        last_dispatch = None
        healthcheck_job_run = False

        while True:
            task_futures.clear()
            push_dispatched = False

            # Before any dispatch, deliberately: push-configs reads the statuses this writes.
            # See refresh_instance_statuses.
            success = refresh_instance_statuses()

            if RUN_JOBS_ONCE:
                # Dispatch all `once` jobs to workers (includes the
                # push-configs job, which renders + ships the NGINX config
                # tree to every BW instance and triggers a reload).
                skipped_plugins = ["misc", "pro"] if FIRST_START else []
                if scheduler_first_start:
                    # backup-data skips itself on the very first start of a fresh install: there
                    # is nothing worth archiving yet, and a backup of the pristine database would
                    # stamp its "already done for this period" cache and suppress the first real
                    # one for a whole day. That guard reads `scheduler_first_start` from the
                    # database -- the flag we clear a few lines below -- and dispatch is
                    # fire-and-forget, so the worker usually reads it already cleared and backs
                    # up anyway. Hold the job back here instead of racing its own guard.
                    skipped_plugins.append("backup")
                if not SCHEDULER.reload(
                    env | {"TZ": getenv("TZ", "UTC"), "RELOAD_MIN_TIMEOUT": str(RELOAD_MIN_TIMEOUT)},
                    changed_plugins=changed_plugins,
                    ignore_plugins=skipped_plugins or None,
                ):
                    LOGGER.error("At least one job in run_once() failed")
                else:
                    # an unfiltered once-batch includes push-configs (see the run_single comment below)
                    push_dispatched = not changed_plugins
                    if not FIRST_START or SCHEDULER.confirm_worker_liveness():
                        LOGGER.info("All jobs in run_once() were successful")
                    if API_CLIENT.readonly:
                        generate_caches()
                # No reset of `healthcheck_job_run`: reload() clears the plugin jobs' scheduler only,
                # so the healthcheck registered on the library's default scheduler survives it.

            if CONFIG_NEED_GENERATION and not FIRST_START:
                # Change detected — ask the worker to re-push. push-configs is
                # idempotent and Redis-locked against concurrent runs, so
                # bursty changes coalesce naturally. We must dispatch via
                # run_single (not rely on RUN_JOBS_ONCE) because SCHEDULER.reload
                # filters run_once to the `changed_plugins` set, which never
                # includes the "jobs" core plugin where push-configs lives.
                LOGGER.info("Configuration change detected — dispatching push-configs ...")
                if SCHEDULER.run_single("push-configs"):
                    push_dispatched = True
                else:
                    LOGGER.error("Failed to dispatch push-configs job")

            # `success` is the ping result, not a reload result: an unreachable instance is not an
            # NGINX configuration error (M18). push-configs owns the failover metadata (`_record_failover`).
            if success:
                LOGGER.info("All BunkerWeb instances are up")
            else:
                LOGGER.error("One or more BunkerWeb instances are unreachable")

            # The change flags are NOT cleared here any more. This ran in the same iteration that
            # dispatched push-configs, which is fire-and-forget (no result backend), so a push
            # that never completed left the flags clear and nothing ever re-dispatched it --
            # instances kept serving the previous configuration with only a failed job run as
            # evidence. The job that applies a change now acknowledges it, compare-and-set
            # against the watermark it read (Database.clear_applied_changes).
            #
            # What remains is the one thing `checked_changes` does that is not a clear: "config"
            # only latches `first_config_saved` (db_methods/metadata.py), which autoconf's
            # readiness gate blocks on. Never call it with an empty list -- `changes or [...]`
            # in that method turns `[]` into a blanket clear of every flag, including ones the
            # scheduler does not own.
            if CONFIG_NEED_GENERATION:
                try:
                    ret = API_CLIENT.checked_changes(["config"], value=False)
                    if ret:
                        LOGGER.error(f"An error occurred when latching first_config_saved in the database : {ret}")
                except BaseException as e:
                    LOGGER.error(f"Error while latching first_config_saved in the database: {e}")

            last_dispatch = datetime.now().astimezone()

            # Adopt what this pass just acted on as the polling baseline. Saving the
            # configuration raises every change flag, and since 1.7 those flags are cleared by
            # the job that applies them rather than by us on dispatch -- push-configs is
            # asynchronous, so a poll one second later still sees them set. With `old_changes`
            # empty, `not old_changes` reads that as brand new and runs the whole pass again:
            # every once-job dispatched twice on every cold boot, which is how `backup-data`
            # produced a backup the "first start of the scheduler" guard exists to prevent.
            # Nothing this pass applied is lost by adopting it -- it regenerated the
            # configuration and dispatched the jobs.
            # Only when the fleet answered. A pass that ran against an unreachable instance
            # applied nothing -- push-configs had nowhere to push -- so adopting its flags
            # parks the change until the APPLY_RETRY_INTERVAL re-arm, 300s later. Leaving the
            # baseline empty is what the loop did before this seed existed: the next poll reads
            # the still-set flags as new and dispatches again, which is the right thing while
            # an instance is coming back.
            # ponytail: a change landing between the generation and this read is still adopted
            # without having been applied, and only the re-arm below picks it up. Narrow the
            # window with a per-change watermark if that ever shows up in practice -- autoconf,
            # the one writer fast enough to hit it, gates its first write on first_config_saved,
            # which this pass has already latched.
            if not old_changes and success:
                try:
                    dispatched_metadata = API_CLIENT.get_metadata()
                    if not isinstance(dispatched_metadata, str):
                        old_changes = changes_from_metadata(dispatched_metadata)
                except BaseException as e:
                    LOGGER.error(f"Error while reading the change baseline after the first dispatch: {e}")

            if push_dispatched:
                # After the baseline is adopted: it is the very flags this pass dispatched for (see push_already_owed)
                note_push_dispatch(old_changes)

            FIRST_START = False
            NEED_RELOAD = False
            RUN_JOBS_ONCE = False
            CONFIG_NEED_GENERATION = False
            CONFIGS_NEED_GENERATION = False
            PLUGINS_NEED_GENERATION = False
            PRO_PLUGINS_NEED_GENERATION = False
            CERTIFICATES_NEED_DEPLOYMENT = False
            changed_plugins.clear()

            if scheduler_first_start:
                try:
                    ret = API_CLIENT.set_metadata({"scheduler_first_start": False})

                    if ret == "The database is read-only, the changes will not be saved":
                        LOGGER.warning("The database is read-only, the scheduler first start will not be saved")
                    elif ret:
                        LOGGER.error(f"An error occurred when setting the scheduler first start : {ret}")
                except BaseException as e:
                    LOGGER.error(f"Error while setting the scheduler first start : {e}")
                finally:
                    scheduler_first_start = False

            if not HEALTHY_PATH.is_file():
                HEALTHY_PATH.write_text(datetime.now().astimezone().isoformat(), encoding="utf-8")

            APPLYING_CHANGES.clear()
            if not healthcheck_job_run:
                LOGGER.debug("Scheduling healthcheck job ...")
                schedule_every(HEALTHCHECK_INTERVAL).seconds.do(healthcheck_job)
                healthcheck_job_run = True

            # infinite schedule for the jobs
            LOGGER.info("Executing job scheduler ...")
            errors = 0
            _gc_counter = 0
            while RUN and not NEED_RELOAD:
                try:
                    # SIGHUP: re-read /etc/bunkerweb/configs before the folder gets regenerated
                    # from the database, otherwise a manual edit is reverted on every reload.
                    if rescan_configs_on_reload():
                        CONFIGS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        NEED_RELOAD = True
                        # Same reason as the read-only branch below: `continue` leaves the
                        # try statement, so the `else` never runs. A rescan that found work
                        # is a clean pass, not a failure.
                        errors = 0
                        continue

                    sleep(3 if API_CLIENT.readonly else 1)
                    run_pending()
                    SCHEDULER.run_pending()
                    _gc_counter += 1
                    if _gc_counter >= 60:
                        collect()
                        _gc_counter = 0
                    # The lock is only a barrier against a running backup or restore: take it, read the
                    # metadata, release it right away (never held across the loop body).
                    try:
                        db_lock = acquire_db_lock(DB_LOCK_FILE, timeout=30.0)
                    except DatabaseLockBusy as e:
                        LOGGER.warning(f"{e}, skipping this scheduler tick")
                        # Same reason as the other early exits: `continue` skips the `else`, and a
                        # skipped tick is no failure.
                        errors = 0
                        continue

                    try:
                        db_metadata = API_CLIENT.get_metadata()
                    finally:
                        release_db_lock(db_lock)

                    if isinstance(db_metadata, str):
                        raise Exception(f"An error occurred when checking for changes in the database : {db_metadata}")

                    changes = changes_from_metadata(db_metadata)

                    if API_CLIENT.readonly and changes == old_changes:
                        # Reset here too: `continue` leaves the try statement, so the `else`
                        # below never runs, and on a read-only instance this is the branch the
                        # loop takes almost every second.
                        errors = 0
                        continue

                    # check if the plugins have changed since last time
                    if changes["pro_plugins_changed"] and (
                        not changes["last_pro_plugins_change"]
                        or not old_changes
                        or old_changes["last_pro_plugins_change"] != changes["last_pro_plugins_change"]
                    ):
                        LOGGER.info("Pro plugins changed, generating ...")
                        PRO_PLUGINS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        RUN_JOBS_ONCE = True
                        NEED_RELOAD = True

                    if changes["external_plugins_changed"] and (
                        not changes["last_external_plugins_change"]
                        or not old_changes
                        or old_changes["last_external_plugins_change"] != changes["last_external_plugins_change"]
                    ):
                        LOGGER.info("External plugins changed, generating ...")
                        PLUGINS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        RUN_JOBS_ONCE = True
                        NEED_RELOAD = True

                    # check if the custom configs have changed since last time
                    if changes["custom_configs_changed"] and (
                        not changes["last_custom_configs_change"]
                        or not old_changes
                        or old_changes["last_custom_configs_change"] != changes["last_custom_configs_change"]
                    ):
                        LOGGER.info("Custom configs changed, generating ...")
                        CONFIGS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        NEED_RELOAD = True

                    # check if the config have changed since last time
                    # No `not API_CLIENT.readonly` short-circuit: the flags now survive until
                    # the job acknowledges them, so an un-guarded truthiness test would
                    # re-dispatch push-configs and re-run SCHEDULER.reload() every second while
                    # a push is in flight. The dict is {plugin_id: last_config_change}, so a
                    # genuinely new change moves a timestamp and compares unequal.
                    # (A `not changes.get("last_plugins_config_change")` clause used to sit
                    # here; that key is never in the dict built above, so it was always true.)
                    if changes["plugins_config_changed"] and (not old_changes or old_changes["plugins_config_changed"] != changes["plugins_config_changed"]):
                        LOGGER.info("Plugins config changed, generating ...")
                        CONFIG_NEED_GENERATION = True
                        RUN_JOBS_ONCE = True
                        NEED_RELOAD = True
                        changed_plugins = list(changes["plugins_config_changed"])

                    # check if the instances have changed since last time
                    if changes["instances_changed"] and (
                        not changes["last_instances_change"] or not old_changes or old_changes["last_instances_change"] != changes["last_instances_change"]
                    ):
                        LOGGER.info("Instances changed, generating ...")
                        PRO_PLUGINS_NEED_GENERATION = True
                        PLUGINS_NEED_GENERATION = True
                        CONFIGS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        NEED_RELOAD = True

                    # check if the attached certificates have changed since last time. Nothing
                    # needs regenerating here — the material comes from the inventory, not from
                    # the templates — so only the deployment job runs; it pushes the cache and
                    # requests the reload itself when it actually wrote something.
                    if changes["certificates_changed"] and (
                        not changes["last_certificates_change"]
                        or not old_changes
                        or old_changes.get("last_certificates_change") != changes["last_certificates_change"]
                    ):
                        LOGGER.info("Attached certificates changed, deploying ...")
                        CERTIFICATES_NEED_DEPLOYMENT = True
                        NEED_RELOAD = True

                    old_changes = changes.copy()

                    # Re-arm. A flag still set this long after the last dispatch means that
                    # dispatch never landed -- the broker was down so the dispatch was refused,
                    # the worker was killed and the delivery abandoned past its retry limit, the
                    # job failed to render, or it skipped on a lease it could not take. None of
                    # those produce a new timestamp, so the dedup above would sit on them
                    # forever. Forgetting what we last saw makes the next poll treat the pending
                    # flags as new and dispatch again.
                    # ponytail: fixed interval, no backoff -- add one only if flapping shows up.
                    if apply_rearm_due(changes, last_dispatch, datetime.now().astimezone()):
                        LOGGER.warning(
                            f"Configuration changes are still pending {APPLY_RETRY_INTERVAL}s after the last dispatch, "
                            "so the apply has not been confirmed. Dispatching again ..."
                        )
                        old_changes = {}
                        last_dispatch = None
                except BaseException:
                    LOGGER.debug(format_exc())
                    if errors > 5:
                        LOGGER.error(f"An error occurred when executing the scheduler : {format_exc()}")
                        stop(1)
                    errors += 1
                    sleep(5)
                else:
                    # Consecutive failures, not failures ever. Without this the counter only
                    # goes up for the life of the process, so six unrelated hiccups spread over
                    # days -- a 429 from the API's own rate limit, a momentary DB lock -- add up
                    # to a scheduler that exits and, with no restart policy on the shipped
                    # stacks, never comes back.
                    errors = 0

            if NEED_RELOAD:
                APPLYING_CHANGES.set()
                LOGGER.debug(f"Changes: {changes}")

                if CERTIFICATES_NEED_DEPLOYMENT:
                    SCHEDULER.run_single("deploy-certificates")

                if CONFIGS_NEED_GENERATION:
                    generate_custom_configs(API_CLIENT.get_custom_configs())

                if PLUGINS_NEED_GENERATION:
                    generate_external_plugins()
                    SCHEDULER.update_jobs()

                if PRO_PLUGINS_NEED_GENERATION:
                    generate_external_plugins(PRO_PLUGINS_PATH)
                    SCHEDULER.update_jobs()

                if CONFIG_NEED_GENERATION:
                    old_env = env.copy()
                    env = API_CLIENT.get_config()
                    _strip_bootstrap_env(env)
                    if old_env.get("API_HTTP_PORT", "5000") != env.get("API_HTTP_PORT", "5000") or old_env.get("API_SERVER_NAME", "bwapi") != env.get(
                        "API_SERVER_NAME", "bwapi"
                    ):
                        err = API_CLIENT.update_instance_endpoints(
                            API_CLIENT.get_instances(),
                            int(env.get("API_HTTP_PORT", "5000")),
                            env.get("API_SERVER_NAME", "bwapi"),
                        )
                        if err:
                            LOGGER.error(f"Couldn't update instances: {err}")
                    tz = getenv("TZ")
                    if tz:
                        env["TZ"] = tz

    except:
        LOGGER.error(f"Exception while executing scheduler : {format_exc()}")
        stop(1)
