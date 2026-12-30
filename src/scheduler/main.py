#!/usr/bin/env python3

from argparse import ArgumentParser
from contextlib import suppress
from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from gc import collect
from io import BytesIO
from json import dumps as json_dumps, load as json_load, loads as json_loads
from logging import Logger
from os import _exit, environ, getenv, getpid, sep, access, R_OK, walk
from os.path import join
from pathlib import Path
from shutil import copy, rmtree, copytree
from signal import SIGINT, SIGTERM, signal, SIGHUP
from stat import S_IRGRP, S_IRUSR, S_IWUSR, S_IXGRP, S_IXUSR
from subprocess import run as subprocess_run, DEVNULL, STDOUT
from sys import executable as sys_executable, path as sys_path
from tarfile import open as tar_open
from tarfile import TarError
from threading import Event, Lock
from time import monotonic, sleep
from traceback import format_exc
from typing import Any, Dict, List, Literal, Mapping, Optional, Set, Tuple, Union, cast

BUNKERWEB_PATH = Path(sep, "usr", "share", "bunkerweb")

for deps_path in [BUNKERWEB_PATH.joinpath(*paths).as_posix() for paths in (("deps", "python"), ("utils",), ("api",), ("db",), ("gen",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from schedule import clear as schedule_clear, every as schedule_every, run_pending

from common_utils import (  # type: ignore
    acquire_db_lock,
    bytes_hash,
    create_plugin_tar_gz,
    DatabaseLockBusy,
    dict_to_frozenset,
    handle_docker_secrets,
    parse_duration,
    plugin_tar_exclude,
    release_db_lock,
    safe_tar_extractall,
    use_system_ca_bundle,
)
from env_file import format_env_lines, parse_env_file  # type: ignore
from logger import getLogger  # type: ignore
from Database import Database  # type: ignore
from Configurator import Configurator  # type: ignore
from JobScheduler import JobScheduler
from jobs import Job, _write_atomic  # type: ignore
from cache_restore import (  # type: ignore
    cache_tree,
    checked_cache_path,
    checked_folder_target,
    is_preserved,
    recover_directory,
    restore_directory,
    restore_mtls_cache,
    transaction_markers,
)
from API import API  # type: ignore

from ApiCaller import ApiCaller, MIN_RELOAD_TIMEOUT, folder_push_timeout  # type: ignore
from reload_outcome import SCHEDULER_HOST, cap_reload_message  # type: ignore
from reload_utils import RELOAD_CONFIRM_MIN_WAIT, RELOAD_CONFIRM_MAX_WAIT, tick_deadline, wait_for_reload  # type: ignore

APPLYING_CHANGES = Event()
BACKING_UP_FAILOVER = Event()

RUN = True
# Set by the SIGHUP handler, consumed by the main loop: rescan /etc/bunkerweb/configs
# before it gets regenerated from the database.
RELOAD_SCAN_CONFIGS = False
# Set with it, cleared by the scan: tells a new reload from a refused scan waiting for its backoff.
RELOAD_REQUESTED = Event()
# Relative path and checksum of each custom config file the folder and the database last agreed on.
WRITTEN_CONFIGS: Dict[str, str] = {}
SCHEDULER: Optional[JobScheduler] = None
SCHEDULER_LOCK = Lock()

CACHE_PATH = Path(sep, "var", "cache", "bunkerweb")

CUSTOM_CONFIGS_PATH = Path(sep, "etc", "bunkerweb", "configs")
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

CONFIG_PATH = Path(sep, "etc", "nginx")
NGINX_VARIABLES_PATH = CONFIG_PATH.joinpath("variables.env")

EXTERNAL_PLUGINS_PATH = Path(sep, "etc", "bunkerweb", "plugins")

PRO_PLUGINS_PATH = Path(sep, "etc", "bunkerweb", "pro", "plugins")

TMP_PATH = Path(sep, "var", "tmp", "bunkerweb")
NGINX_TMP_VARIABLES_PATH = TMP_PATH.joinpath("variables.env")

FAILOVER_PATH = TMP_PATH.joinpath("failover")

HEALTHY_PATH = TMP_PATH.joinpath("scheduler.healthy")

DB_LOCK_FILE = Path(sep, "var", "lib", "bunkerweb", "db.lock")


def ensure_runtime_dirs() -> None:
    """Create the folders the scheduler writes to. Called first by main(), never at import."""
    for path in (
        CACHE_PATH,
        CUSTOM_CONFIGS_PATH,
        *(CUSTOM_CONFIGS_PATH.joinpath(d) for d in CUSTOM_CONFIGS_DIRS),
        EXTERNAL_PLUGINS_PATH,
        PRO_PLUGINS_PATH,
        TMP_PATH,
        FAILOVER_PATH,
    ):
        path.mkdir(parents=True, exist_ok=True)


LOGGER = getLogger("SCHEDULER")
PLUGIN_VALIDATOR: Optional[Configurator] = None

try:
    HEALTHCHECK_INTERVAL = parse_duration(getenv("HEALTHCHECK_INTERVAL", "30"), "s")
except ValueError:
    LOGGER.error("HEALTHCHECK_INTERVAL must be a duration like 30 or 30s, defaulting to 30")
    HEALTHCHECK_INTERVAL = 30
HEALTHCHECK_EVENT = Event()
HEALTHCHECK_LOGGER = getLogger("SCHEDULER.HEALTHCHECK")

# A restart that kept its configuration reports "needs_config": it serves and enforces that
# configuration and only asks for the latest one. If the instance cannot clear its marker, a
# render, push and reload on every healthcheck would follow, so those pushes are bounded.
NEEDS_CONFIG_FAST_RETRIES = 3
NEEDS_CONFIG_SLOW_RETRY_EVERY = 20
NEEDS_CONFIG_PASSES: dict = {}
# The instance drops its marker as soon as /confs lands, so when the push fails after that (a
# sibling upload or the reload) it answers "ok" although the configuration it was sent is not
# live. These still need a push, until a reload succeeds.
NEEDS_CONFIG_PENDING: set = set()
# Accepted reloads are polled on later healthchecks, never pushed/reloaded again while pending.
HEALTHCHECK_RELOADS: Dict[str, Dict[str, Any]] = {}


def needs_config_push_due(hostname: str) -> bool:
    passes = NEEDS_CONFIG_PASSES.get(hostname, 0) + 1
    NEEDS_CONFIG_PASSES[hostname] = passes
    return passes <= NEEDS_CONFIG_FAST_RETRIES or (passes - NEEDS_CONFIG_FAST_RETRIES) % NEEDS_CONFIG_SLOW_RETRY_EVERY == 0


# Shared executor to reuse worker threads across scheduler tasks
SCHEDULER_TASKS_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bw-scheduler-tasks")

try:
    RELOAD_MIN_TIMEOUT = parse_duration(getenv("RELOAD_MIN_TIMEOUT", "5"), "s")
except ValueError:
    LOGGER.error("RELOAD_MIN_TIMEOUT must be a duration like 30 or 30s, defaulting to 5")
    RELOAD_MIN_TIMEOUT = 5
# Reloads now wait for the new workers' delayed readiness publication.
RELOAD_MIN_TIMEOUT = max(MIN_RELOAD_TIMEOUT, RELOAD_MIN_TIMEOUT)

try:
    SEND_FILES_MIN_TIMEOUT = parse_duration(getenv("SEND_FILES_MIN_TIMEOUT", "30"), "s")
except ValueError:
    LOGGER.error("SEND_FILES_MIN_TIMEOUT must be a duration like 30 or 30s, defaulting to 30")
    SEND_FILES_MIN_TIMEOUT = 30

# Cadence for work the loop is holding on to: a configuration push the once-jobs are waiting for,
# and a manual custom-config edit whose database write was refused. Both have to be retried by the
# loop itself, since neither an instance coming back nor a database recovering produces a change
# the loop watches for, and neither may be retried on every iteration.
PENDING_RETRY_DELAY = 30

# How many times the once-jobs may be deferred before they run anyway. Deferring them is not free:
# SCHEDULER.reload() is the only path that reaches JobScheduler.setup(), so while it is skipped no
# periodic job is registered at all. A configuration check that fails because a job has not yet
# created the file it needs would otherwise deadlock, the jobs waiting on a push that waits on the
# jobs, so the deferral is bounded and then gives way.
PRE_PUSH_MAX_DEFERRALS = 3

# Wait before the next attempt after the 1st, 2nd, 3rd ... consecutive failed generation, then
# every 5 minutes: a generator that keeps failing must not be run in a tight loop.
GENERATION_RETRY_DELAYS = (30, 60, 120, 300)

# Backoff ceiling for the pending custom-config rescan: a database that stays broken must not keep
# rescanning the folder every PENDING_RETRY_DELAY seconds for the life of the process.
PENDING_RETRY_MAX_DELAY = 600

DISABLE_CONFIGURATION_TESTING = getenv("DISABLE_CONFIGURATION_TESTING", "no").lower() == "yes"

if DISABLE_CONFIGURATION_TESTING:
    LOGGER.warning("Configuration testing is disabled, changes will be applied without testing (we hope you know what you're doing) ...")

IGNORE_FAIL_SENDING_CONFIG = getenv("IGNORE_FAIL_SENDING_CONFIG", "no").lower() == "yes"

if IGNORE_FAIL_SENDING_CONFIG:
    LOGGER.warning("Ignoring fail sending config to some BunkerWeb instances ...")

IGNORE_REGEX_CHECK = getenv("IGNORE_REGEX_CHECK", "no").lower() == "yes"

if IGNORE_REGEX_CHECK:
    LOGGER.warning("Ignoring regex check for settings (we hope you know what you're doing) ...")


def _instance_endpoint(db_instance: Dict[str, Any]) -> str:
    """Return full scheme://host:port for an instance based on HTTPS settings.

    Rendered by the same builder API.from_instance uses, because every endpoint comparison in this
    module weighs one against the other. A bare IPv6 hostname is bracketed on one side only when the
    two disagree, and then no comparison ever matches: the instance is appended to SCHEDULER.apis
    again on each successful send and receives one upload per duplicate.
    """
    return API.build_endpoint(
        db_instance.get("hostname", "127.0.0.1"),
        port=db_instance.get("port"),
        listen_https=bool(db_instance.get("listen_https", False)),
        https_port=db_instance.get("https_port"),
    )


# Rows already reported as unusable, so that the healthcheck (every HEALTHCHECK_INTERVAL) does not repeat the error. Cleared at each regeneration.
_REPORTED_UNUSABLE_INSTANCES: Set[Tuple[Any, ...]] = set()


def usable_instances() -> List[Dict[str, Any]]:
    """`SCHEDULER.db.get_instances()` without the rows no API client can be built from.

    A stored port that is not a port (1.6.18 wrote `5000x`, autoconf copies an annotation, the environment) made
    `API.from_instance` and `_instance_endpoint` raise `ValueError` out of the main loop, and the bare `except`
    of `main()` stopped the scheduler. Such a row is logged and skipped: the other instances keep being served,
    and the row stays in the database for its owner to correct.
    """
    assert SCHEDULER is not None
    usable = []
    for db_instance in SCHEDULER.db.get_instances():
        try:
            _instance_endpoint(db_instance)
        except ValueError as e:
            key = tuple(db_instance.get(column) for column in ("hostname", "port", "https_port", "listen_https"))
            if key not in _REPORTED_UNUSABLE_INSTANCES:
                _REPORTED_UNUSABLE_INSTANCES.add(key)
                LOGGER.error(
                    f"Ignoring instance {db_instance.get('hostname')} (port: {db_instance.get('port')!r}, https port: {db_instance.get('https_port')!r}, "
                    f"listen https: {db_instance.get('listen_https')!r}): {e}. It stays in the database: correct its port to serve it again ..."
                )
            if db_instance.get("status") != "down":
                # Left `up`, the UI and the API would show a healthy instance that never receives a configuration.
                ret = SCHEDULER.db.update_instance(db_instance["hostname"], "down")
                if ret:
                    LOGGER.error(f"Couldn't update instance {db_instance.get('hostname')} status to down in the database: {ret}")
            continue
        usable.append(db_instance)
    return usable


def build_instance_apis() -> List[API]:
    """One API client per usable instance row. Called at the start and at each configuration regeneration: an unusable row is reported again each time."""
    _REPORTED_UNUSABLE_INSTANCES.clear()
    return [API.from_instance(db_instance) for db_instance in usable_instances()]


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

    # Forwarded only when set. An empty CUSTOM_LOG_LEVEL is not "unset" to the child, it is an
    # override that hides LOG_LEVEL and drops it back to INFO, and SCHEDULER_LOG_TO_FILE has to
    # travel too or a file-logging child with no explicit path falls back to stderr.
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
    multiple_by_id = {setting_id: bool(setting.get("multiple")) for plugin in plugins for setting_id, setting in plugin["settings"].items()}
    restored_ids = {setting_id for plugin in plugins if plugin["method"] != "manual" for setting_id in plugin["settings"]}
    service_ids = set(snapshot.get("SERVER_NAME", "").split()) | set(current_environ.get("SERVER_NAME", "").split())

    def readings_of(key: str) -> set:
        readings = set()
        # the key as is (global), then behind every service name it starts with (a service name may hold underscores)
        for rest in [key] + [key[at + 1 :] for at, char in enumerate(key) if char == "_" and key[:at] in service_ids]:  # noqa: E203
            if rest in multiple_by_id:
                readings.add(rest)
            base, _, suffix = rest.rpartition("_")
            if suffix.isdigit() and multiple_by_id.get(base):
                readings.add(base)
        return readings

    def of_plugin(key: str) -> bool:
        readings = readings_of(key)
        return bool(readings) and readings <= restored_ids

    merged = {key: value for key, value in snapshot.items() if not of_plugin(key)}
    merged.update({key: value for key, value in current_environ.items() if key in snapshot or of_plugin(key)})
    # The snapshot names a `_0` member by its base key. The declared form has to travel too, or its declaration is lost.
    for key, value in current_environ.items():
        base = key.removesuffix("_0")
        if base != key and base in snapshot and any(multiple_by_id.get(setting_id) for setting_id in readings_of(base)):
            merged[key] = value
    return {key: value for key, value in merged.items() if "CUSTOM_CONF" not in key}


def handle_stop(signum, frame):
    current_time = datetime.now().astimezone()
    while APPLYING_CHANGES.is_set() and (datetime.now().astimezone() - current_time).seconds < 30:
        LOGGER.warning("Waiting for the changes to be applied before stopping ...")
        sleep(1)

    if APPLYING_CHANGES.is_set():
        LOGGER.warning("Timeout reached, stopping without waiting for the changes to be applied ...")

    if SCHEDULER is not None:
        SCHEDULER.clear()
        with suppress(Exception):
            SCHEDULER.db.close()
    stop(0)


# Function to catch SIGHUP and reload the scheduler
def handle_reload(signum, frame):
    global RELOAD_SCAN_CONFIGS

    try:
        if SCHEDULER is not None and RUN:
            if SCHEDULER.db.readonly:
                LOGGER.warning("The database is read-only, no need to save the changes in the configuration as they will not be saved")
                return

            RELOAD_SCAN_CONFIGS = True
            RELOAD_REQUESTED.set()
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
                LOGGER.error(f"Config saver failed with return code {proc.returncode}, configuration will not work as expected...")
        else:
            LOGGER.warning("Ignored reload operation because scheduler is not running ...")
    except BaseException as e:
        LOGGER.error(f"Exception while reloading scheduler : {e}")


def install_signal_handlers() -> None:
    signal(SIGINT, handle_stop)
    signal(SIGTERM, handle_stop)
    signal(SIGHUP, handle_reload)


def stop(status):
    Path(sep, "var", "run", "bunkerweb", "scheduler.pid").unlink(missing_ok=True)
    HEALTHY_PATH.unlink(missing_ok=True)
    SCHEDULER_TASKS_EXECUTOR.shutdown(wait=False)
    # _exit skips every finaliser: a connection still open here reaches MariaDB as "Aborted connection".
    # handle_stop already closed it on SIGTERM; the error paths that call stop(1) did not.
    if SCHEDULER is not None:
        with suppress(Exception):
            SCHEDULER.db.close()
    _exit(status)


def wait_for_reachable_instance(timeout: int = 60) -> bool:
    """Wait for an instance to answer, put the ones that did back in SCHEDULER.apis.

    Nothing orders the instance before the scheduler: the two systemd units share only
    After=network.target, and depends_on merely waits for the container to exist. So on a
    reboot the config sends that run during startup hit an instance that is not listening
    yet and drop it from SCHEDULER.apis, which then skips both the first-start push and the
    reload after the once-jobs -- and nothing puts it back, because send_file_to_bunkerweb
    only re-adds an instance whose send succeeded, and it has none left to send to. The
    instance keeps its loading configuration (no vhost, so no certificate either) until
    healthcheck_job takes over, and that is only scheduled once every once-job has finished.
    """
    assert SCHEDULER is not None
    deadline = monotonic() + timeout
    announced = False

    while True:
        reachable = False
        for db_instance in SCHEDULER.db.get_instances():
            with suppress(BaseException):
                # A "loading" answer counts: the instance is listening and will take the config.
                if not API.from_instance(db_instance).request("GET", "health")[0]:
                    continue
                reachable = True
                endpoint = f"{_instance_endpoint(db_instance)}/"
                with SCHEDULER_LOCK:
                    if all(api.endpoint != endpoint for api in SCHEDULER.apis):
                        LOGGER.debug(f"Adding {endpoint} to the list of reachable instances")
                        SCHEDULER.apis.append(API.from_instance(db_instance))

        if reachable:
            return True

        if monotonic() >= deadline:
            LOGGER.warning(f"No BunkerWeb instance answered within {timeout}s, skipping the initial configuration push ...")
            return False

        if not announced:
            LOGGER.info(f"Waiting up to {timeout}s for a BunkerWeb instance to answer before sending the initial configuration ...")
            announced = True
        sleep(2)


# What the instance's API answers (the JSON "msg" of a 503) while another change holds its marker or lock.
BUSY_MESSAGES = ("a configuration generation is in progress", "a push swap is in progress", "another push swap is in progress")
BUSY_RELOAD_PREFIX = "a reload is in progress ("

# Instances that answered a scheduler-wide push with a busy 503, hostname -> message. The push keeps them listed,
# so whoever pushed (or reloaded) next has to read this, or it would report a configuration nothing took.
PUSH_BUSY: Dict[str, str] = {}


def is_busy_message(msg: str) -> bool:
    return msg in BUSY_MESSAGES or msg.startswith(BUSY_RELOAD_PREFIX)


def response_for(responses: Dict[str, Any], hostname: str, default: Dict[str, Any]) -> Dict[str, Any]:
    """ApiCaller keys the answers by the lowercased URL hostname, the database keeps the hostname as written."""
    response = responses.get(hostname)
    if response is None:
        response = responses.get(hostname.strip("[]").lower())
    return default if response is None else response


def take_busy_pushes() -> Dict[str, str]:
    with SCHEDULER_LOCK:
        busy = PUSH_BUSY.copy()
        PUSH_BUSY.clear()
    return busy


def confirm_unconfirmed_reloads(responses: Dict[str, Any], timeout: Union[int, float]) -> Dict[str, str]:
    """Keep scheduler's readiness bound and database hostnames around the shared health poll."""
    assert SCHEDULER is not None
    instances = usable_instances()
    apis = []
    for instance in instances:
        response = response_for(responses, instance["hostname"], {})
        if isinstance(response, dict) and response.get("status") == "success" and response.get("confirmed") is False:
            apis.append(API.from_instance(instance))
    pending, failed = wait_for_reload(apis, responses, min(max(timeout, RELOAD_CONFIRM_MIN_WAIT), RELOAD_CONFIRM_MAX_WAIT))
    for instance in instances:
        hostname = instance["hostname"]
        message = failed.get(hostname.strip("[]").lower())
        if message is not None:
            response_for(responses, hostname, {}).update(status="error", msg=f"reload failed: {message}")
    outstanding = {**pending, **failed}
    return {instance["hostname"]: outstanding[key] for instance in instances if (key := instance["hostname"].strip("[]").lower()) in outstanding}


def send_file_to_bunkerweb(
    file_path: Path, endpoint: str, logger: Logger = LOGGER, *, api_caller: Optional[ApiCaller] = None, failed: Optional[Dict[str, Any]] = None
):
    assert SCHEDULER is not None, "SCHEDULER is not defined"
    logger.info(f"Sending {file_path} to {'specific' if api_caller else 'all reachable'} BunkerWeb instances ...")
    targets = {api.endpoint for api in (api_caller or SCHEDULER).apis}
    success, responses = (api_caller or SCHEDULER).send_files(
        file_path.as_posix(),
        endpoint,
        timeout=folder_push_timeout(SEND_FILES_MIN_TIMEOUT, len(SCHEDULER.env.get("SERVER_NAME", "www.example.com").split())),
        response=True,
    )
    responses = responses or {}
    fails = []
    busy_names = []

    # A push aimed at one instance says nothing about the others: they are simply absent from
    # responses, which the loop below would read as "down" and write to the database before evicting
    # them. The healthcheck pushes to a single loading instance, so without this one restarting node
    # drops every other node in the cluster.
    targeted = {api.endpoint for api in api_caller.apis} if api_caller is not None else None

    if failed is not None or not IGNORE_FAIL_SENDING_CONFIG:
        for db_instance in usable_instances():
            instance_endpoint = f"{_instance_endpoint(db_instance)}/"
            if targeted is not None and instance_endpoint not in targeted:
                continue

            response = response_for(responses, db_instance["hostname"], {})
            status = response.get("status", "down")
            if failed is not None and instance_endpoint in targets and status != "success":
                failed[db_instance["hostname"]] = response
            if IGNORE_FAIL_SENDING_CONFIG:
                continue

            with SCHEDULER_LOCK:
                known = any(api.endpoint == instance_endpoint for api in SCHEDULER.apis)

            # The instance answered: it is busy with another change, not down. A busy 503 used to evict it, and
            # the reload that followed then reported a configuration the instance never received.
            busy = status != "success" and is_busy_message(str(response.get("msg", "")))

            # Upload success proves reachability, not that the desired configuration is running.
            instance_status = "up" if status == "success" or busy else "down"
            if db_instance["status"] == "failover":
                instance_status = "failover"
            ret = SCHEDULER.db.update_instance(db_instance["hostname"], instance_status)
            if ret:
                logger.error(f"Couldn't update instance {db_instance['hostname']} status to down in the database: {ret}")

            port_display = db_instance["https_port"] if db_instance.get("listen_https") else db_instance["port"]

            # The database update above runs with the lock released, so a position read before it is
            # already stale here: two concurrent failing sends to the same instance both kept index 0
            # and the second delete raised IndexError. Address the entry by endpoint, which stays
            # correct whatever the other thread did in between.
            with SCHEDULER_LOCK:
                if status == "success":
                    success = True
                    if not any(api.endpoint == instance_endpoint for api in SCHEDULER.apis):
                        logger.debug(f"Adding {db_instance['hostname']}:{port_display} to the list of reachable instances")
                        SCHEDULER.apis.append(API.from_instance(db_instance))
                elif busy:
                    busy_names.append(f"{db_instance['hostname']}:{port_display}")
                    if api_caller is None:
                        PUSH_BUSY[db_instance["hostname"]] = str(response.get("msg", ""))
                elif known:
                    fails.append(f"{db_instance['hostname']}:{port_display}")
                    logger.debug(f"Removing {db_instance['hostname']}:{port_display} from the list of reachable instances")
                    SCHEDULER.apis[:] = [api for api in SCHEDULER.apis if api.endpoint != instance_endpoint]

    if busy_names:
        logger.warning(f"{file_path} was not applied on {', '.join(busy_names)}: the instance is busy applying another change, the configuration stays pending")
    if not success:
        if not busy_names:
            logger.error(f"Error while sending {file_path} to BunkerWeb instances")
    elif fails:
        logger.warning(f"Error while sending {file_path} to some BunkerWeb instances, removing them from the list of reachable instances: {', '.join(fails)}")
    elif not busy_names:
        logger.info(f"Successfully sent {file_path} folder to reachable BunkerWeb instances")

    return success


def drop_tolerated_push_failures(endpoint: str, failed: Dict[str, Any], logger: Logger = LOGGER) -> None:
    if IGNORE_FAIL_SENDING_CONFIG and failed:
        logger.warning(f"{endpoint} was not applied on {', '.join(sorted(failed))}, reloading without it (IGNORE_FAIL_SENDING_CONFIG is set)")
        failed.clear()


def finish_folder_push(endpoint: str, hosts: Set[str], failed: Dict[str, Any], future: Future, logger: Logger = LOGGER) -> None:
    try:
        if future.result() is False and not failed:
            failed.update({hostname: {} for hostname in hosts})
    except BaseException as error:
        logger.error(f"Exception while sending {endpoint}: {error}")
        failed.update({hostname: {} for hostname in hosts})
    drop_tolerated_push_failures(endpoint, failed, logger)


def custom_config_path(root: Path, config: Dict[str, Any]) -> Path:
    return root.joinpath(config["type"].replace("_", "-"), config.get("service_id") or "", f"{Path(config['name']).stem}.conf")


def custom_config_file_data(data: bytes) -> bytes:
    """Return the on-disk projection without changing the stored configuration."""
    # ModSecurity includes need a line terminator to avoid parser errors across files.
    return data + b"\n" if data and not data.endswith(b"\n") else data


def template_configs_record() -> Path:
    # Path and checksum of each file written from a template: the only unclaimed files that are safe to delete.
    return Path(sep, "var", "lib", "bunkerweb", "template_configs.json")


def read_template_configs_record() -> Dict[str, str]:
    try:
        written = json_loads(template_configs_record().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return written if isinstance(written, dict) else {}


def generate_custom_configs(configs: Optional[List[Dict[str, Any]]] = None, *, original_path: Union[Path, str] = CUSTOM_CONFIGS_PATH, send: bool = True):
    if not isinstance(original_path, Path):
        original_path = Path(original_path)

    if configs is None:
        assert SCHEDULER is not None
        configs = SCHEDULER.db.get_custom_configs()
    assert configs is not None, "Couldn't get custom configs from database"

    # Keep manual sources until atomic replacement succeeds; a write failure must not look like a deletion on the next scan.
    preserved = {custom_config_path(original_path, config) for config in configs if config.get("method") == "manual" and not config.get("is_draft")}

    record = template_configs_record()
    written = {}
    WRITTEN_CONFIGS.clear()
    # Dropped before any file changes: an interrupted generation must not leave a record that claims someone else's file.
    with suppress(OSError):
        record.unlink()

    # Remove old custom configs files
    LOGGER.info("Removing old custom configs files ...")
    if original_path.is_dir():
        for file in sorted(original_path.rglob("*"), reverse=True):
            if len(file.relative_to(original_path).parts) < 2 or file in preserved:
                continue
            if file.is_symlink() or file.is_file():
                with suppress(OSError):
                    file.unlink()
            elif file.is_dir():
                with suppress(OSError):
                    file.rmdir()

    if configs:
        LOGGER.info("Generating new custom configs ...")
        original_path.mkdir(parents=True, exist_ok=True)
        for custom_config in configs:
            try:
                if custom_config.get("is_draft"):
                    continue
                if SCHEDULER:
                    compatibility_error = SCHEDULER.db.get_custom_config_compatibility_error(
                        custom_config["type"],
                        service_id=custom_config.get("service_id"),
                        with_drafts=True,
                    )
                    if compatibility_error:
                        LOGGER.warning(
                            f"Ignoring incompatible custom config \"{custom_config['name']}\""
                            f"{' for service ' + custom_config['service_id'] if custom_config['service_id'] else ''}: {compatibility_error}"
                        )
                        # Preserve existing manual sources and restore missing ones, still inactive in global CRS mode.
                        if custom_config.get("method") != "manual" or custom_config_path(original_path, custom_config).is_file():
                            continue
                if custom_config["data"] or custom_config.get("method") == "manual":
                    tmp_path = custom_config_path(original_path, custom_config)
                    tmp_path.parent.mkdir(parents=True, exist_ok=True)
                    content = custom_config_file_data(custom_config["data"])
                    _write_atomic(tmp_path, content)
                    WRITTEN_CONFIGS[tmp_path.relative_to(original_path).as_posix()] = bytes_hash(content, algorithm="sha256")
                    desired_perms = S_IRUSR | S_IWUSR | S_IRGRP  # 0o640
                    if tmp_path.stat().st_mode & 0o777 != desired_perms:
                        tmp_path.chmod(desired_perms)
                    if custom_config.get("template"):
                        written[tmp_path.relative_to(original_path).as_posix()] = bytes_hash(tmp_path.read_bytes(), algorithm="sha256")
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

    try:
        record.parent.mkdir(parents=True, exist_ok=True)
        # Not _write_atomic: it refuses /var/lib/bunkerweb, a link to /data/lib in the images. A partial file reads as no record.
        record.write_text(json_dumps(written), encoding="utf-8")
    except OSError as e:
        LOGGER.warning(f"Couldn't record the custom configs written from templates: {e}")

    if send and SCHEDULER and SCHEDULER.apis:
        send_file_to_bunkerweb(original_path, "/custom_configs")


def installed_plugin_matches_archive(plugin_content: BytesIO, plugin: Dict[str, Any]) -> bool:
    """Compare archive contents after accounting for scheduler-owned permission changes."""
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
                if (current.type, current.mode, current.size) != (member.type, mode, member.size):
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


# Track managed directories across reloads. A missing row alone cannot distinguish
# an uninstall from a manual plugin copied in since the last startup scan.
_MANAGED_PLUGIN_DIRS: Dict[Path, Dict[str, Tuple[int, int]]] = {}


def generate_external_plugins(original_path: Union[Path, str] = EXTERNAL_PLUGINS_PATH, *, send: bool = True):
    if not isinstance(original_path, Path):
        original_path = Path(original_path)
    pro = original_path.as_posix().endswith("/pro/plugins")

    assert SCHEDULER is not None
    plugins = SCHEDULER.db.get_plugins(_type="pro" if pro else "external", with_data=True)
    assert plugins is not None, "Couldn't get plugins from database"

    # Remove old external/pro plugins files
    LOGGER.info(f"Removing old/changed {'pro ' if pro else ''}external plugins files ...")
    ignored_plugins = set()
    previous_dirs = _MANAGED_PLUGIN_DIRS.get(original_path, {})
    if original_path.is_dir():
        for file in original_path.glob("*"):
            with suppress(StopIteration, IndexError, FileNotFoundError):
                index = next(i for i, plugin in enumerate(plugins) if plugin["id"] == file.name)

                if file.is_dir():
                    plugin_content = create_plugin_tar_gz(file, arc_root=file.name)
                elif file.is_file():
                    if plugin_tar_exclude(file.as_posix()) or not access(file.as_posix(), R_OK):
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

            if file.is_dir() and not file.is_symlink() and file.joinpath("plugin.json").is_file():
                plugin_data: Any = None
                with suppress(OSError, TypeError, ValueError):
                    with file.joinpath("plugin.json").open("r", encoding="utf-8") as plugin_file:
                        plugin_data = json_load(plugin_file)
                plugin_id = plugin_data.get("id") if isinstance(plugin_data, dict) else None
                stored_plugin = next((plugin for plugin in plugins if plugin["id"] in (file.name, plugin_id)), None)
                if stored_plugin is None or stored_plugin["method"] == "manual":
                    if not isinstance(plugin_data, dict) or not validate_manual_plugin(plugin_data, file, log_invalid=False):
                        ignored_plugins.add(file.name)
                        if isinstance(plugin_id, str):
                            ignored_plugins.add(plugin_id)
                        LOGGER.warning(f"Preserving invalid manual plugin {file.name} during generation")
                        continue
                    if stored_plugin is None and not pro:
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
                        if plugin["method"] == "manual" and any(Path(name).parts and Path(name).parts[0] in ignored_plugins for name in tar.getnames()):
                            continue
                        safe_tar_extractall(tar, original_path)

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
            if plugin["method"] != "manual":
                with suppress(FileNotFoundError):
                    identity = original_path.joinpath(plugin["id"]).stat()
                    managed_dirs[plugin["id"]] = (identity.st_dev, identity.st_ino)
        _MANAGED_PLUGIN_DIRS[original_path] = managed_dirs

    if send and SCHEDULER and SCHEDULER.apis:
        LOGGER.info(f"Sending {'pro ' if pro else ''}external plugins to BunkerWeb")
        send_file_to_bunkerweb(original_path, "/pro_plugins" if original_path.as_posix().endswith("/pro/plugins") else "/plugins")


def get_plugin_validator() -> Configurator:
    global PLUGIN_VALIDATOR

    if PLUGIN_VALIDATOR is None:
        PLUGIN_VALIDATOR = Configurator(BUNKERWEB_PATH / "settings.json", BUNKERWEB_PATH / "core", [], [], {}, LOGGER)
    return PLUGIN_VALIDATOR


def validate_manual_plugin(plugin_data: Dict[str, Any], plugin_path: Path, *, log_invalid: bool = True) -> bool:
    try:
        valid, message = get_plugin_validator()._Configurator__validate_plugin(deepcopy(plugin_data))
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as e:
        if log_invalid:
            LOGGER.error(f"Ignoring invalid manual plugin {plugin_path.name}: {e}")
        return False
    if not valid and log_invalid:
        LOGGER.error(f"Ignoring invalid manual plugin {plugin_path.name}: {message}")
    return valid


def generate_caches() -> Set[str]:
    """Restore all ``bw_jobs_cache`` rows to disk.

    Returns a set of ``plugin_id/job_name`` identifiers for any cache files whose
    extraction or write failed. Callers can use this to avoid downstream actions
    (e.g. re-caching empty state) for affected plugins.
    """
    assert SCHEDULER is not None

    # Fetch metadata only (no binary data) to avoid loading GBs into memory
    job_cache_files = SCHEDULER.db.get_jobs_cache_files(with_data=False)
    plugin_cache_files = set()
    plugin_dirs: Set[Path] = set()
    ignored_dirs = set()
    failed_restores: Set[str] = set()
    failed_plugins: Set[Path] = set()

    mtls_plugin_path = Path(sep, "var", "cache", "bunkerweb", "mtls")
    try:
        # Fetch both members in one DB snapshot; per-row reads can mix generations.
        mtls_rows = (
            SCHEDULER.db.get_jobs_cache_files(plugin_id="mtls", job_name="client-cert")
            if any(row["plugin_id"] == "mtls" and row["job_name"] == "client-cert" for row in job_cache_files)
            else []
        )
        ignored_dirs.update(restore_mtls_cache(mtls_plugin_path, mtls_rows))
    except Exception as e:
        LOGGER.error(f"Error restoring mTLS cache pairs: {e}")
        failed_plugins.add(mtls_plugin_path)
        failed_restores.add("mtls/client-cert")

    # The first CRS publication can be interrupted before its first DB row exists.
    # Recover this declared transaction target without sweeping unknown cache roots.
    crs_plugin_path = Path(sep, "var", "cache", "bunkerweb", "modsecurity")
    crs_archive_name = f"folder:{crs_plugin_path / 'crs/plugins'}.tgz"
    crs_rows = {row["file_name"]: row for row in job_cache_files if row["plugin_id"] == "modsecurity" and row["job_name"] == "download-crs-plugins"}
    try:
        recover_directory(crs_plugin_path / "crs/plugins")
        if ("crs-plugins.json" in crs_rows) != (crs_archive_name in crs_rows):
            raise ValueError("Incomplete CRS plugin cache pair; keeping the existing directory and manifest")
    except Exception as e:
        LOGGER.error(f"Error recovering CRS plugin publication: {e}")
        failed_plugins.add(crs_plugin_path)
        failed_restores.add("modsecurity/download-crs-plugins")

    # A directory journal may include its companion manifest. Recover before any
    # row is restored, regardless of database row ordering.
    for row in job_cache_files:
        if not row["file_name"].endswith(".tgz"):
            continue
        job_path = Path(sep, "var", "cache", "bunkerweb", row["plugin_id"])
        target = job_path.joinpath(row["service_id"] or "", row["file_name"]).parent
        try:
            if row["file_name"].startswith("folder:"):
                target = checked_folder_target(row["file_name"])
            recover_directory(target)
        except Exception as e:
            LOGGER.error(f"Error recovering cache directory {target}: {e}")
            failed_plugins.add(job_path)

    for job_cache_file in job_cache_files:
        job_path = Path(sep, "var", "cache", "bunkerweb", job_cache_file["plugin_id"])
        plugin_dirs.add(job_path)
        cache_path = job_path.joinpath(job_cache_file["service_id"] or "", job_cache_file["file_name"])
        plugin_cache_files.add(cache_path)
        failure_id = f"{job_cache_file['plugin_id']}/{job_cache_file['job_name']}"
        if job_path in failed_plugins:
            failed_restores.add(failure_id)
            continue
        if failure_id == "mtls/client-cert" and job_cache_file["file_name"] in ("ca.pem", "crl.pem"):
            continue
        if failure_id == "modsecurity/download-crs-plugins" and job_cache_file["file_name"] == "crs-plugins.json":
            continue

        try:
            extract_path = None
            if job_cache_file["file_name"].endswith(".tgz"):
                extract_path = cache_path.parent
                if job_cache_file["file_name"].startswith("folder:"):
                    extract_path = checked_folder_target(job_cache_file["file_name"])
                ignored_dirs.add(extract_path)
                ignored_dirs.update(transaction_markers(extract_path))
                recover_directory(extract_path)
            # Fetch binary data for this single file to keep memory usage bounded
            data = SCHEDULER.db.get_job_cache_file(job_cache_file["job_name"], job_cache_file["file_name"], service_id=job_cache_file["service_id"] or "")
            if data is None:
                raise ValueError(f"Cache file {job_cache_file['file_name']} not found in database")

            if extract_path is not None:
                if failure_id == "modsecurity/download-crs-plugins" and job_cache_file["file_name"] == crs_archive_name:
                    manifest_data = SCHEDULER.db.get_job_cache_file("download-crs-plugins", "crs-plugins.json", service_id="")
                    if manifest_data is None:
                        raise ValueError("CRS plugin manifest not found in database")
                    restore_directory(extract_path, data, crs_plugin_path / "crs-plugins.json", manifest_data)
                else:
                    restore_directory(extract_path, data)
                LOGGER.debug(f"Restored cache directory {extract_path}")
                continue
            checked_path = checked_cache_path(job_path, job_cache_file["service_id"] or "", job_cache_file["file_name"])
            _write_atomic(checked_path, data)
            desired_perms = S_IRUSR | S_IWUSR | S_IRGRP  # 0o640
            if checked_path.stat().st_mode & 0o777 != desired_perms:
                checked_path.chmod(desired_perms)
            LOGGER.debug(f"Restored cache file {job_cache_file['file_name']}")
        except BaseException as e:
            LOGGER.error(
                f"Exception while restoring cache file '{job_cache_file['file_name']}' "
                f"for job '{job_cache_file['job_name']}' (plugin '{job_cache_file['plugin_id']}') :\n{e}"
            )
            failed_restores.add(failure_id)
            failed_plugins.add(job_path)

    for plugin_path in plugin_dirs:
        if plugin_path in failed_plugins or not plugin_path.is_dir():
            continue
        for resource_path in sorted(cache_tree(plugin_path), key=lambda path: len(path.parts), reverse=True):
            if is_preserved(resource_path, ignored_dirs):
                continue

            LOGGER.debug(f"Checking if {resource_path} should be removed")
            if resource_path.is_symlink():
                # Both type tests below follow the link. A live target outside the cache would be
                # re-permissioned through it, and a dangling one makes both tests false, leaving
                # stat() to raise and take the whole scheduler down. Restored cache entries are
                # regular files, and the links an archive carries live under ignored_dirs, so a
                # link reached here is never cache content.
                if resource_path not in plugin_cache_files:
                    LOGGER.debug(f"Removing non-cached symlink {resource_path}")
                    resource_path.unlink(missing_ok=True)
                continue
            if resource_path not in plugin_cache_files and resource_path.is_file():
                LOGGER.debug(f"Removing non-cached file {resource_path}")
                resource_path.unlink(missing_ok=True)
                if resource_path.parent.is_dir() and not list(resource_path.parent.iterdir()):
                    LOGGER.debug(f"Removing empty directory {resource_path.parent}")
                    rmtree(resource_path.parent, ignore_errors=True)
                    if resource_path.parent == plugin_path:
                        break
                continue
            elif resource_path.is_dir() and not list(resource_path.iterdir()):
                LOGGER.debug(f"Removing empty directory {resource_path}")
                rmtree(resource_path, ignore_errors=True)
                continue

            # Directories only: a retained regular cache file keeps the 0640 it was restored with.
            if resource_path.is_dir():
                desired_perms = S_IRUSR | S_IWUSR | S_IRGRP | S_IXUSR | S_IXGRP  # 0o750
                if resource_path.stat().st_mode & 0o777 != desired_perms:
                    resource_path.chmod(desired_perms)

    return failed_restores


def generate_configs(logger: Logger = LOGGER) -> bool:
    cmd_env = build_cmd_env()

    # run the generator
    proc = subprocess_run(
        [
            sys_executable,
            BUNKERWEB_PATH.joinpath("gen", "main.py").as_posix(),
            "--settings",
            BUNKERWEB_PATH.joinpath("settings.json").as_posix(),
            "--templates",
            BUNKERWEB_PATH.joinpath("confs").as_posix(),
            "--output",
            CONFIG_PATH.as_posix(),
        ],
        stdin=DEVNULL,
        stderr=STDOUT,
        check=False,
        env=cmd_env,
    )

    if proc.returncode != 0:
        logger.error("Config generator failed, configuration will not work as expected...")
        return False

    copy(NGINX_VARIABLES_PATH.as_posix(), NGINX_TMP_VARIABLES_PATH.as_posix())
    return True


def _render_holding_applying_changes() -> bool:
    """Render inside the APPLYING_CHANGES window, and leave the event alone when it is already held."""
    held = not APPLYING_CHANGES.is_set()
    if held:
        APPLYING_CHANGES.set()
    try:
        return generate_configs()
    finally:
        if held:
            APPLYING_CHANGES.clear()


def claim_changes(changes: Optional[List[str]] = None, *, plugins_changes=None) -> Dict[str, Any]:
    """Acknowledge pending changes, then return a fresh configuration snapshot.

    The order is the whole point: the flags are cleared first, so anything written after this
    call is still flagged when the returned snapshot is rendered, and the next tick picks it up.
    """
    try:
        ret = SCHEDULER.db.checked_changes(changes, plugins_changes=plugins_changes)
        if ret:
            LOGGER.error(f"An error occurred when setting the changes to checked in the database : {ret}")
    except BaseException as e:
        LOGGER.error(f"Error while setting changes to checked in the database: {e}")
    env = SCHEDULER.db.get_config()
    env["DATABASE_URI"] = SCHEDULER.db.database_uri
    tz = getenv("TZ")
    if tz:
        env["TZ"] = tz
    return env


def generate_configs_for_jobs() -> bool:
    """Render for JobScheduler.run_pending(), which runs on this same main-loop thread.

    healthcheck_job skips its push while APPLYING_CHANGES is set, so the render has to hold the
    event, but handle_stop runs on this very thread: holding it here would leave nobody to clear
    it and every SIGTERM landing in the window would wait the full 30 s and then _exit(0) over
    the same half-written /etc/nginx. A worker thread clears it while the main frame is suspended
    in the signal handler, so handle_stop waits for the render it is meant to wait for.

    backup_failover copytrees /etc/nginx on that same pool; the main loop waits for it before
    every other render and so does this one, or the failover snapshot mixes two generations.
    """
    while BACKING_UP_FAILOVER.is_set():
        LOGGER.warning("Waiting for the failover backup to finish ...")
        sleep(1)

    return SCHEDULER_TASKS_EXECUTOR.submit(_render_holding_applying_changes).result()


def publish_configuration(env: Dict[str, Any], outcome: Dict[str, Any]) -> None:
    """Retain recipients, unfinished folders and accepted reloads until this generation is confirmed."""
    assert SCHEDULER is not None
    reload_timeout = max(RELOAD_MIN_TIMEOUT, 3 * len(env.get("SERVER_NAME", "www.example.com").split()))
    responses = outcome.setdefault("responses", {})
    catchup_reloads = set()
    if outcome.get("changed") or "recipients" not in outcome:
        reachable = {api.endpoint for api in SCHEDULER.apis}
        for instance in usable_instances():
            hostname = instance["hostname"]
            if hostname in HEALTHCHECK_RELOADS and f"{_instance_endpoint(instance)}/" in reachable:
                responses[hostname] = response_for(HEALTHCHECK_RELOADS[hostname], hostname, {}).copy()
                catchup_reloads.add(hostname)
                outcome["changed"] = True
    unconfirmed = confirm_unconfirmed_reloads(responses, reload_timeout)
    for hostname in catchup_reloads:
        if hostname not in unconfirmed or responses[hostname].get("status") != "success":
            HEALTHCHECK_RELOADS.pop(hostname, None)
    for hostname, response in responses.items():
        if response.get("status") == "success" and hostname not in unconfirmed:
            response["confirmed"] = True

    # A later change waits for accepted reloads before replacing their publication state.
    if outcome.get("changed") and not any(response.get("confirmed") is False for response in responses.values() if response.get("status") == "success"):
        folders = set(outcome.get("new_folders", ())) | {endpoint for endpoint, hosts in outcome.get("folders", {}).items() if hosts}
        outcome.clear()
        outcome["new_folders"] = folders
        responses = outcome.setdefault("responses", {})
        unconfirmed = {}

    if "recipients" not in outcome:
        with SCHEDULER_LOCK:
            apis = {api.endpoint: api for api in SCHEDULER.apis}
        instances = usable_instances()
        outcome["recipients"] = {instance["hostname"]: apis[endpoint] for instance in instances if (endpoint := f"{_instance_endpoint(instance)}/") in apis}
        for instance in instances:
            if instance["hostname"] not in outcome["recipients"]:
                NEEDS_CONFIG_PENDING.add(instance["hostname"])
                HEALTHCHECK_RELOADS.pop(instance["hostname"], None)
        outcome["folders"] = {endpoint: set(outcome["recipients"]) for endpoint in {"/confs", "/cache"} | set(outcome.pop("new_folders", ()))}
        for hostname in set(outcome["recipients"]) & NEEDS_CONFIG_PENDING:
            for endpoint in ("/custom_configs", "/plugins", "/pro_plugins"):
                outcome["folders"].setdefault(endpoint, set()).add(hostname)

    recipients = outcome["recipients"]
    registered = {instance["hostname"] for instance in SCHEDULER.db.get_instances()}
    for hostname in set(recipients) - registered:
        recipients.pop(hostname)
        responses.pop(hostname, None)
        unconfirmed.pop(hostname, None)
        for hosts in outcome["folders"].values():
            hosts.discard(hostname)

    outcome["unconfirmed"] = unconfirmed
    outcome["success"] = False
    outcome["generation_failed"] = False
    if outcome.get("changed"):
        return
    if not outcome.get("rendered"):
        if not generate_configs():
            outcome["generation_failed"] = True
            return
        outcome["rendered"] = True

    paths = {
        "/confs": CONFIG_PATH,
        "/cache": CACHE_PATH,
        "/custom_configs": CUSTOM_CONFIGS_PATH,
        "/plugins": EXTERNAL_PLUGINS_PATH,
        "/pro_plugins": PRO_PLUGINS_PATH,
    }
    futures = []
    reachable = {api.endpoint for api in SCHEDULER.apis}
    for endpoint, pending_hosts in outcome["folders"].items():
        hosts = {hostname for hostname in pending_hosts if recipients[hostname].endpoint in reachable}
        if not hosts:
            continue
        failed = {}
        caller = ApiCaller([recipients[hostname] for hostname in hosts])
        futures.append(
            (endpoint, set(hosts), failed, SCHEDULER_TASKS_EXECUTOR.submit(send_file_to_bunkerweb, paths[endpoint], endpoint, api_caller=caller, failed=failed))
        )
    for endpoint, hosts, failed, future in futures:
        finish_folder_push(endpoint, hosts, failed, future)
        outcome["folders"][endpoint].difference_update(hosts - failed.keys())
        responses.update(failed)
    for hostname, message in take_busy_pushes().items():
        if hostname in recipients:
            responses[hostname] = {"status": "error", "msg": message}
            for hosts in outcome["folders"].values():
                hosts.add(hostname)

    blocked = set().union(*outcome["folders"].values())
    targets = {
        hostname: api
        for hostname, api in recipients.items()
        if api.endpoint in reachable and hostname not in blocked and responses.get(hostname, {}).get("status") != "success"
    }
    if targets:
        caller = SCHEDULER if {api.endpoint for api in targets.values()} == {api.endpoint for api in SCHEDULER.apis} else ApiCaller(list(targets.values()))
        _, replies = caller.send_to_apis("POST", f"/reload?test={'no' if DISABLE_CONFIGURATION_TESTING else 'yes'}", timeout=reload_timeout, response=True)
        responses.update({hostname: response_for(replies or {}, hostname, {}).copy() for hostname in targets})
        for hostname in targets:
            if responses[hostname].get("confirmed") is False:
                LOGGER.warning(f"Reload readiness is unconfirmed on {hostname}: {responses[hostname].get('msg', '')}")
        unconfirmed = confirm_unconfirmed_reloads(responses, reload_timeout)
        outcome["unconfirmed"] = unconfirmed

    for hostname, response in responses.items():
        if response.get("status") == "success" and hostname not in unconfirmed:
            response["confirmed"] = True
            NEEDS_CONFIG_PENDING.discard(hostname)
    outcome["success"] = bool(recipients) and not blocked and not unconfirmed and all(response.get("status") == "success" for response in responses.values())


def pre_push_configuration(env: Dict[str, Any], first_start: bool, outcome: Optional[Dict[str, Any]] = None) -> Tuple[bool, bool, bool]:
    """Generate and push the configuration the once-jobs are about to validate against.

    Returns (took_it, rendered, generation_failed). The second one matters to the caller: a render that
    happened here must not happen again in the same iteration. The third one keeps a failed generation
    apart from a push that reached no instance, since only the first is retried on a backoff.
    When supplied, outcome keeps the per-instance reload results for publication bookkeeping.

    Plugins need their API endpoints loaded on the instances and jobs validate against the running
    configuration; certbot-new is the expensive case, since a service added now has no server{} on
    the instance yet, so an ACME probe falls to the default server, and the job is "once", so nothing
    retries it until the next change. On the first start the instance may still be booting, hence the
    wait, which also repopulates SCHEDULER.apis after the startup sends emptied it; later it is
    already known.
    """
    assert SCHEDULER is not None

    if outcome is not None:
        if not outcome.get("recipients") and not (wait_for_reachable_instance() if first_start else SCHEDULER.apis):
            return False, False, False
        if first_start and not outcome.get("rendered"):
            outcome.setdefault("new_folders", set()).add("/custom_configs")
        LOGGER.info("Generating and sending the configuration before running jobs ...")
        publish_configuration(env, outcome)
        took_it = any(response.get("status") == "success" and hostname not in outcome["unconfirmed"] for hostname, response in outcome["responses"].items())
        return (
            IGNORE_FAIL_SENDING_CONFIG or (not outcome.get("changed") and took_it and not any(outcome.get("folders", {}).values())),
            bool(outcome.get("rendered")),
            outcome["generation_failed"],
        )

    if not (wait_for_reachable_instance() if first_start else SCHEDULER.apis):
        return False, False, False

    LOGGER.info("Generating and sending the configuration before running jobs ...")
    if not generate_configs():
        return False, False, True

    if first_start:
        # Startup generation may have run before any instance was reachable.
        send_file_to_bunkerweb(CUSTOM_CONFIGS_PATH, "/custom_configs")

    futures = [
        SCHEDULER_TASKS_EXECUTOR.submit(send_file_to_bunkerweb, CONFIG_PATH, "/confs"),
        SCHEDULER_TASKS_EXECUTOR.submit(send_file_to_bunkerweb, CACHE_PATH, "/cache"),
    ]
    push_failed = False
    for future in futures:
        # A send that raised is a failed push, not a reason to leave: unhandled here it reaches the
        # outer handler, which turns a transient outage into stop(1).
        try:
            future.result()
        except BaseException as e:
            LOGGER.error(f"Exception while sending the configuration before running jobs : {e}")
            push_failed = True

    # A busy instance kept its place in SCHEDULER.apis: the reload below is answered by it too, and a 200 from an
    # instance that never received the configuration says nothing about this one.
    busy_pushes = take_busy_pushes()
    if busy_pushes:
        push_failed = True

    reload_timeout = max(RELOAD_MIN_TIMEOUT, 3 * len(env.get("SERVER_NAME", "www.example.com").split()))
    reloaded, responses = SCHEDULER.send_to_apis(
        "POST",
        f"/reload?test={'no' if DISABLE_CONFIGURATION_TESTING else 'yes'}",
        timeout=reload_timeout,
        response=True,
    )
    responses = responses or {}

    # 200 with confirmed=false: signalled, not known to be live. /health says when it is.
    unconfirmed = confirm_unconfirmed_reloads(responses, reload_timeout)
    for hostname, state in unconfirmed.items():
        LOGGER.error(f"The reload was signalled to {hostname} but not confirmed: the instance is still {state}, treating the configuration as not applied")

    # send_to_apis answers False when any single instance failed, so one node failing its own
    # configuration check would otherwise hold back the jobs of every other node. One instance
    # running the new configuration is what the jobs need.
    took_it = (reloaded and not unconfirmed) or any(
        isinstance(resp, dict) and resp.get("status") == "success" and not any(name.lower() == str(host).lower() for name in unconfirmed)
        for host, resp in responses.items()
    )

    if outcome is not None:
        outcome.update(
            success=reloaded,
            responses=responses | {hostname: {"status": "error", "msg": msg} for hostname, msg in busy_pushes.items()},
            unconfirmed=unconfirmed,
        )

    # An empty API list answers True, so the reload result on its own does not say the configuration
    # reached anything. IGNORE_FAIL_SENDING_CONFIG is the operator saying to proceed regardless.
    if not SCHEDULER.apis:
        return False, True, False
    return IGNORE_FAIL_SENDING_CONFIG or (took_it and not push_failed), True, False


def generation_retry_delay(failures: int) -> int:
    """Seconds to wait before generating again, given the number of consecutive failed generations (at least 1)."""
    return GENERATION_RETRY_DELAYS[min(failures, len(GENERATION_RETRY_DELAYS)) - 1]


def pre_push_deferral(pushed: bool, deferrals: int) -> Tuple[bool, int]:
    """Decide whether to hold the once-jobs back for another attempt, and count the deferral.

    Returns (defer, deferrals). Holding them back is not free: SCHEDULER.reload() is the only path
    that reaches JobScheduler.setup(), so for as long as it is skipped no periodic job is registered
    at all, and a configuration check that fails because a job has not yet produced the file it needs
    would deadlock the two against each other. The deferral is therefore bounded and then gives way,
    which costs one round of jobs running against a configuration nothing took and buys back a
    scheduler that cannot be stuck with an empty schedule.
    """
    if pushed or deferrals >= PRE_PUSH_MAX_DEFERRALS:
        return False, 0
    return True, deferrals + 1


def once_jobs_republish(first_start: bool, pre_push_done: bool, pre_push_rendered: bool, jobs_changed: bool, readonly: bool) -> bool:
    """Whether the iteration still has to render, push and reload after the once-jobs ran.

    The pre-job push already delivered the configuration and reloaded the instances, so doing it again
    is only worth it when a once-job reported a change (exit status 1 or 3: a file for the templates such
    as api-server-cert.pem, a cache entry, ...). An unchanged second reload is pure cost: on Kubernetes
    it lands while the workers of the first one are still draining and the instance holds the compiled
    ruleset three times (#4106). The first start, a read-only database (the caches are only restored
    locally) and IGNORE_FAIL_SENDING_CONFIG (a push nothing confirmed counts as taken) always publish.
    """
    if first_start or readonly or IGNORE_FAIL_SENDING_CONFIG or not (pre_push_done and pre_push_rendered):
        return True
    return jobs_changed


def custom_configs_save_failed(err: str) -> bool:
    """Whether save_custom_configs refused the write, as opposed to reporting on it.

    Its return value is one overloaded string: a per-config warning means the rest of the payload
    landed, anything else means nothing was written. The caller cannot read it as a boolean, because
    on a refused write it regenerates /etc/bunkerweb/configs from the database and writes it over
    the edit that is still only on disk.
    """
    return any(not (line.startswith("Service ") and line.endswith(" not found, please check your config")) for line in err.splitlines() if line.strip())


def mark_custom_configs_managed() -> None:
    try:
        CUSTOM_CONFIGS_PATH.joinpath(".bw-managed").touch(exist_ok=True)
    except OSError as e:
        LOGGER.warning(f"Couldn't mark the manual custom configs folder as managed: {e}")


def check_configs_changes(*, generate: bool = True) -> Optional[bool]:
    # Checking if any custom config has been created by the user
    assert SCHEDULER is not None, "SCHEDULER is not defined"
    LOGGER.info("Checking if there are any changes in custom configs ...")
    custom_configs = []
    db_configs = cast(List[Dict[str, Any]], SCHEDULER.db.get_custom_configs())
    # A file as last agreed is no edit, though the database may have moved on since: its row wins, and without a row it
    # is not imported (a template's file outlives the service's use of it). A file the user did change still wins.
    written = read_template_configs_record() | WRITTEN_CONFIGS
    scanned: Dict[str, str] = {}
    changes = False

    def scan_error(error: OSError) -> None:
        raise error

    try:
        CUSTOM_CONFIGS_PATH.mkdir(parents=True, exist_ok=True)
        for root, _, names in walk(CUSTOM_CONFIGS_PATH, onerror=scan_error):
            for name in names:
                if not name.endswith(".conf"):
                    continue
                file = Path(root, name)
                if len(file.parts) > len(CUSTOM_CONFIGS_PATH.parts) + 3:
                    LOGGER.warning(f"Custom config file {file} is not in the correct path, skipping ...")
                    continue

                # Read once: an edit between two reads would be recorded as agreed, yet not imported.
                raw = file.read_bytes()
                content = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
                value: Union[str, bytes] = content
                relative = file.relative_to(CUSTOM_CONFIGS_PATH).as_posix()
                scanned[relative] = bytes_hash(raw, algorithm="sha256")
                unchanged = written.get(relative) == scanned[relative]
                service_id = file.parent.name if file.parent.name not in CUSTOM_CONFIGS_DIRS else None
                config_type = file.parent.parent.name if service_id else file.parent.name

                saving = True
                in_db = False
                from_template = False
                for db_conf in db_configs:
                    if (
                        db_conf["service_id"] == service_id
                        and db_conf["name"] == file.stem
                        and db_conf["type"].replace("-", "_") == config_type.replace("-", "_")
                    ):
                        in_db = True
                        if db_conf["template"]:
                            from_template = True
                        # A generated terminator is not a manual edit. Keep the original
                        # bytes (and checksum), including existing CRLF line endings.
                        stored_data = db_conf.get("data")
                        if isinstance(stored_data, bytes):
                            projected = custom_config_file_data(stored_data)
                            # The content was read with universal newlines.
                            if unchanged or content.encode("utf-8") == projected.replace(b"\r\n", b"\n").replace(b"\r", b"\n"):
                                value = stored_data
                        break

                if unchanged and not in_db:
                    # A row hidden since (a draft, or a draft service) still exists: the manual replace below must keep it.
                    rows = SCHEDULER.db.get_custom_configs(with_drafts=True)
                    hidden = next((row for row in rows if row["method"] == "manual" and custom_config_path(CUSTOM_CONFIGS_PATH, row) == file), None)
                    if hidden:
                        custom_configs.append({"value": hidden["data"], "exploded": (service_id, config_type, file.stem), "is_draft": bool(hidden["is_draft"])})
                        continue

                if from_template or (not in_db and (unchanged or content.startswith("# CREATED BY ENV"))):
                    saving = False
                    changes = not from_template

                if saving:
                    custom_configs.append({"value": value, "exploded": (service_id, config_type, file.stem), "is_draft": False})
    except (OSError, UnicodeError) as e:
        LOGGER.warning(f"Couldn't completely scan manual custom configs; keeping database rows and source files unchanged: {e}")
        return False

    manual_configs = [config for config in db_configs if config.get("method") == "manual"]
    if not custom_configs and manual_configs and not CUSTOM_CONFIGS_PATH.joinpath(".bw-managed").is_file():
        LOGGER.warning("Empty manual custom configs folder has no management marker; keeping database rows and restoring files from the database")
        generate_custom_configs(db_configs, send=generate)
        # A failed restore must not authorize an empty scan on the next restart.
        if all(custom_config_path(CUSTOM_CONFIGS_PATH, config).is_file() for config in manual_configs):
            mark_custom_configs_managed()
        return False

    changes = changes or {hash(dict_to_frozenset(d)) for d in custom_configs} != {hash(dict_to_frozenset(d)) for d in db_configs}

    saved = True
    if changes:
        try:
            if not custom_configs and manual_configs:
                err = SCHEDULER.db.save_custom_configs(custom_configs, "manual", allow_empty_manual=True)
                if not err:
                    LOGGER.info("Managed custom configs folder is empty; removed the last manual custom configs from the database")
            else:
                err = SCHEDULER.db.save_custom_configs(custom_configs, "manual")
            if err:
                LOGGER.error(f"Couldn't save some manually created custom configs to database: {err}")
                saved = not custom_configs_save_failed(err)
        except BaseException as e:
            LOGGER.error(f"Error while saving custom configs to database: {e}")
            saved = False

        # A read-only database was never going to take the write and remains the source of truth for
        # the folder, so its refusal is not the one this guards against: rendering the folder from it
        # is exactly what a read-only scheduler is for.
        if not saved and not SCHEDULER.db.readonly:
            return None

    # Imported: a UI change made to one of these before the folder is regenerated must not be undone either.
    if saved:
        WRITTEN_CONFIGS.clear()
        WRITTEN_CONFIGS.update(scanned)

    if generate:
        scan_new_reloads()
        generate_custom_configs(SCHEDULER.db.get_custom_configs())

    mark_custom_configs_managed()
    return changes


def scan_new_reloads() -> None:
    """Before the folder is regenerated, import what a reload announced since the last scan."""
    global RELOAD_SCAN_CONFIGS
    # One pass per signal; a refused scan stays pending for the main loop.
    while RELOAD_REQUESTED.is_set() and not SCHEDULER.db.readonly:
        RELOAD_REQUESTED.clear()
        RELOAD_SCAN_CONFIGS = False
        if check_configs_changes(generate=False) is None:
            RELOAD_SCAN_CONFIGS = True
            return


HEALTHCHECK_TAG = "healthcheck"


def schedule_healthcheck() -> None:
    """Register the one healthcheck on the default registry. Cleared first, so a reload can never leave two."""
    schedule_clear(HEALTHCHECK_TAG)
    schedule_every(HEALTHCHECK_INTERVAL).seconds.do(healthcheck_job).tag(HEALTHCHECK_TAG)


def scheduler_tick(generation_pending: bool) -> None:
    """One main-loop pass over the schedules: the healthcheck on the default registry, then the plugin jobs."""
    run_pending()  # the library: the default registry only holds the healthcheck
    SCHEDULER.generation_pending = generation_pending
    SCHEDULER.run_pending()  # every plugin job, through the job runner


def healthcheck_job():
    if HEALTHCHECK_EVENT.is_set():
        HEALTHCHECK_LOGGER.warning("Healthcheck job is already running, skipping execution ...")
        return

    try:
        assert SCHEDULER is not None
    except AssertionError:
        return

    HEALTHCHECK_EVENT.set()
    try:
        # The early return below used to leave the event set for the life of the process, and every
        # later healthcheck then reported itself as already running and did nothing.
        if APPLYING_CHANGES.is_set():
            return

        env = None
        confirm_deadline = tick_deadline()

        for db_instance in usable_instances():
            bw_instance = API.from_instance(db_instance)
            try:
                try:
                    sent, err, status, resp = bw_instance.request("GET", "health")
                except BaseException as e:
                    err = str(e)
                    sent = False
                    status = 500
                    resp = {"status": "down", "msg": err}

                HEALTHCHECK_LOGGER.debug(resp)

                success = True
                if not sent:
                    HEALTHCHECK_LOGGER.warning(
                        f"Can't send API request to {bw_instance.endpoint}health : {err}, healthcheck will be retried in {HEALTHCHECK_INTERVAL} seconds ..."
                    )
                    success = False
                elif status != 200:
                    HEALTHCHECK_LOGGER.warning(
                        f"Error while sending API request to {bw_instance.endpoint}health : status = {resp['status']}, msg = {resp['msg']}, healthcheck will be retried in {HEALTHCHECK_INTERVAL} seconds ..."
                    )
                    success = False

                if not success:
                    ret = SCHEDULER.db.update_instance(db_instance["hostname"], "failover" if db_instance["status"] == "failover" else "down")
                    if ret:
                        HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to down in the database: {ret}")

                    for i, api in enumerate(SCHEDULER.apis):
                        if api.endpoint == bw_instance.endpoint:
                            HEALTHCHECK_LOGGER.debug(f"Removing {bw_instance.endpoint} from the list of reachable instances")
                            del SCHEDULER.apis[i]
                            break
                    continue

                hostname = db_instance["hostname"]
                state = resp["msg"]
                pending_status = "failover" if db_instance["status"] == "failover" else "loading"
                if hostname in HEALTHCHECK_RELOADS:
                    # This health response can confirm an earlier reload even after the polling budget is spent.
                    if state == "ok" and resp.get("status") == "success":
                        pending, failed = {}, {}
                    else:
                        pending, failed = wait_for_reload([bw_instance], HEALTHCHECK_RELOADS[hostname], deadline=confirm_deadline)
                    if pending:
                        HEALTHCHECK_LOGGER.warning(f"Reload confirmation still pending for instance {bw_instance.endpoint}: {pending}")
                        ret = SCHEDULER.db.update_instance(hostname, pending_status)
                        if ret:
                            HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to {pending_status} in the database: {ret}")
                        continue
                    del HEALTHCHECK_RELOADS[hostname]
                    if failed:
                        HEALTHCHECK_LOGGER.error(f"Error while confirming reload of instance {bw_instance.endpoint}: {failed}")
                        ret = SCHEDULER.db.update_instance(hostname, pending_status)
                        if ret:
                            HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to {pending_status} in the database: {ret}")
                        continue
                    HEALTHCHECK_LOGGER.info(f"Successfully reloaded instance {bw_instance.endpoint}")
                    NEEDS_CONFIG_PENDING.discard(hostname)
                    state = "ok"
                if state == "ok" and hostname in NEEDS_CONFIG_PENDING:
                    state = "needs_config"
                if state not in ("needs_config", "reloading"):
                    NEEDS_CONFIG_PASSES.pop(hostname, None)

                push = state == "loading"
                if state == "needs_config":
                    push = needs_config_push_due(hostname)
                    if not push and NEEDS_CONFIG_PASSES[hostname] == NEEDS_CONFIG_FAST_RETRIES + 1:
                        HEALTHCHECK_LOGGER.error(
                            f"Instance {bw_instance.endpoint} still asks for its configuration after {NEEDS_CONFIG_FAST_RETRIES} pushes, it keeps enforcing the configuration it restarted with; check that it can remove /var/tmp/bunkerweb_needs_config. Retrying every {NEEDS_CONFIG_SLOW_RETRY_EVERY} healthchecks ..."
                        )

                if push:
                    if db_instance["status"] == "failover":
                        # Pushing from here is not an option: this runs on the scheduler loop and would
                        # submit five tasks into a four-worker pool. Clearing the status that made the
                        # push be skipped is enough, the next healthcheck takes the normal loading path
                        # and the main loop targets the instance again. Without it the instance keeps
                        # its loading configuration, with every is_loading-gated control bypassed,
                        # until an unrelated configuration change happens to come along.
                        HEALTHCHECK_LOGGER.warning(
                            f"Instance {db_instance['hostname']} is in failover mode and reports {state}, marking it down so its configuration is pushed again ..."
                        )
                        ret = SCHEDULER.db.update_instance(db_instance["hostname"], "down")
                        if ret:
                            HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to down in the database: {ret}")
                        continue

                    if state == "needs_config":
                        # Recorded before the uploads: /confs clears the instance's marker, so a failure
                        # in a sibling upload would otherwise leave an "ok" instance nobody retries.
                        NEEDS_CONFIG_PENDING.add(hostname)
                        HEALTHCHECK_LOGGER.info(
                            f"Instance {bw_instance.endpoint} restarted with its configuration preserved and enforced, sending the latest config ..."
                        )
                    else:
                        HEALTHCHECK_LOGGER.info(f"Instance {bw_instance.endpoint} is loading, sending config ...")
                    api_caller = ApiCaller([bw_instance])

                    if env is None:
                        env = SCHEDULER.db.get_config()
                        env["DATABASE_URI"] = SCHEDULER.db.database_uri
                        tz = getenv("TZ")
                        if tz:
                            env["TZ"] = tz

                    if not generate_configs(HEALTHCHECK_LOGGER):
                        HEALTHCHECK_LOGGER.error(f"Configuration generation failed for instance {bw_instance.endpoint}, catch-up remains pending")
                        continue

                    pushes = {
                        "/custom_configs": CUSTOM_CONFIGS_PATH,
                        "/plugins": EXTERNAL_PLUGINS_PATH,
                        "/pro_plugins": PRO_PLUGINS_PATH,
                        "/confs": CONFIG_PATH,
                        "/cache": CACHE_PATH,
                    }
                    push_failures: Dict[str, Dict[str, Any]] = {endpoint: {} for endpoint in pushes}
                    tmp_futures = {
                        endpoint: SCHEDULER_TASKS_EXECUTOR.submit(
                            send_file_to_bunkerweb, path, endpoint, HEALTHCHECK_LOGGER, api_caller=api_caller, failed=push_failures[endpoint]
                        )
                        for endpoint, path in pushes.items()
                    }
                    # Every upload is awaited before judging: a reload on a partial push would clear the
                    # pending marker for an instance that still lacks part of its configuration.
                    blocked_pushes = False
                    for endpoint, future in tmp_futures.items():
                        failed_push = push_failures[endpoint]
                        finish_folder_push(endpoint, {hostname}, failed_push, future, HEALTHCHECK_LOGGER)
                        blocked_pushes |= bool(failed_push)
                    if blocked_pushes:
                        HEALTHCHECK_LOGGER.error(
                            f"Error while sending the configuration to instance {bw_instance.endpoint}, reload skipped, it will be retried"
                        )
                        ret = SCHEDULER.db.update_instance(db_instance["hostname"], "loading")
                        if ret:
                            HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to loading in the database: {ret}")
                        continue

                    reloaded, responses = api_caller.send_to_apis(
                        "POST",
                        f"/reload?test={'no' if DISABLE_CONFIGURATION_TESTING else 'yes'}",
                        timeout=max(RELOAD_MIN_TIMEOUT, 3 * len(env.get("SERVER_NAME", "www.example.com").split())),
                        response=True,
                    )
                    pending, failed = wait_for_reload([bw_instance], responses or {}, deadline=confirm_deadline)
                    if pending:
                        HEALTHCHECK_RELOADS[hostname] = responses or {}
                        HEALTHCHECK_LOGGER.warning(f"Reload signalled to instance {bw_instance.endpoint}, confirmation still pending: {pending}")
                        ret = SCHEDULER.db.update_instance(hostname, pending_status)
                        if ret:
                            HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to {pending_status} in the database: {ret}")
                        continue
                    if not reloaded or failed:
                        HEALTHCHECK_LOGGER.error(f"Error while reloading instance {bw_instance.endpoint}")
                        ret = SCHEDULER.db.update_instance(db_instance["hostname"], "loading")
                        if ret:
                            HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to loading in the database: {ret}")
                        continue
                    HEALTHCHECK_LOGGER.info(f"Successfully reloaded instance {bw_instance.endpoint}")
                    NEEDS_CONFIG_PENDING.discard(hostname)

                # A healthy old generation does not confirm application of the rejected configuration.
                ret = SCHEDULER.db.update_instance(db_instance["hostname"], "failover" if db_instance["status"] == "failover" and not push else "up")
                if ret:
                    HEALTHCHECK_LOGGER.error(f"Couldn't update instance {bw_instance.endpoint} status to down in the database: {ret}")

                found = False
                for api in SCHEDULER.apis:
                    if api.endpoint == bw_instance.endpoint:
                        found = True
                        break
                if not found:
                    HEALTHCHECK_LOGGER.debug(f"Adding {bw_instance.endpoint} to the list of reachable instances")
                    SCHEDULER.apis.append(bw_instance)
            except BaseException as e:
                HEALTHCHECK_LOGGER.error(f"Exception while checking instance {bw_instance.endpoint}: {e}")
                for i, api in enumerate(SCHEDULER.apis):
                    if api.endpoint == bw_instance.endpoint:
                        HEALTHCHECK_LOGGER.debug(f"Removing {bw_instance.endpoint} from the list of reachable instances")
                        del SCHEDULER.apis[i]
                        break

    finally:
        HEALTHCHECK_EVENT.clear()


def backup_failover():
    BACKING_UP_FAILOVER.set()
    try:
        rmtree(FAILOVER_PATH, ignore_errors=True)
        FAILOVER_PATH.mkdir(parents=True, exist_ok=True)

        for src, dst_name in (
            (CONFIG_PATH, "config"),
            (CUSTOM_CONFIGS_PATH, "custom_configs"),
            (CACHE_PATH, "cache"),
        ):
            try:
                copytree(src, FAILOVER_PATH / dst_name, dirs_exist_ok=True)
            except Exception as e:
                LOGGER.error(f"Error copying {src} to failover path: {e}")

        success, err = JOB.cache_dir(FAILOVER_PATH, job_name="failover-backup")
        if not success:
            LOGGER.error(f"Error while caching failover backup: {err}")
    except Exception as e:
        LOGGER.error(f"Failed to initialize failover backup: {e}")
    finally:
        BACKING_UP_FAILOVER.clear()


def main() -> None:
    global SCHEDULER, JOB, RELOAD_SCAN_CONFIGS

    ensure_runtime_dirs()
    install_signal_handlers()

    try:
        # Handle Docker secrets first
        docker_secrets = handle_docker_secrets()
        if docker_secrets:
            LOGGER.info(f"Loaded {len(docker_secrets)} Docker secrets")
            # Update environment with secrets
            environ.update(docker_secrets)

        # Job downloads use requests, which ignores the system CA store; point it there before
        # JobScheduler copies the environment, so every job inherits it.
        ca_bundle = use_system_ca_bundle()
        if ca_bundle:
            LOGGER.info(f"Using the system CA bundle for job downloads: {ca_bundle}")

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

        SCHEDULER = JobScheduler(
            LOGGER,
            db=Database(LOGGER, sqlalchemy_string=dotenv_env.get("DATABASE_URI", getenv("DATABASE_URI", None))),
            generate_configs=generate_configs_for_jobs,
        )  # type: ignore

        JOB = Job(LOGGER, __file__, SCHEDULER.db)

        APPLYING_CHANGES.set()

        if SCHEDULER.db.readonly:
            LOGGER.warning("The database is read-only, no need to save the changes in the configuration as they will not be saved")
        else:
            env_file_path = deepcopy(NGINX_TMP_VARIABLES_PATH)
            if args.variables:
                env_file_path = deepcopy(tmp_variables_path)
            else:
                env_file_path.write_text(format_env_lines({key: value for key, value in environ.items() if "CUSTOM_CONF" not in key}), encoding="utf-8")

            cmd_env = build_cmd_env()

            # run the config saver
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
                LOGGER.error(f"Config saver failed with return code {proc.returncode}, configuration will not work as expected...")

        ready = False
        while not ready:
            db_metadata = SCHEDULER.db.get_metadata()
            if isinstance(db_metadata, str) or not db_metadata["is_initialized"]:
                LOGGER.warning("Database is not initialized, retrying in 5s ...")
            else:
                ready = True
                continue
            sleep(5)

        env = SCHEDULER.db.get_config()
        env["DATABASE_URI"] = SCHEDULER.db.database_uri
        tz = getenv("TZ")
        if tz:
            env["TZ"] = tz

        # Instantiate scheduler environment
        SCHEDULER.env = env | {"RELOAD_MIN_TIMEOUT": str(RELOAD_MIN_TIMEOUT), "SEND_FILES_MIN_TIMEOUT": str(SEND_FILES_MIN_TIMEOUT)}

        task_futures: List[Future] = []

        SCHEDULER.apis = build_instance_apis()

        db_metadata = cast(Dict[str, Any], db_metadata)
        scheduler_first_start = db_metadata["scheduler_first_start"]

        LOGGER.info("Scheduler started ...")

        def run_config_saver(log_message: str) -> bool:
            if SCHEDULER.db.readonly:
                LOGGER.warning("The database is read-only, no need to save plugins settings changes as they will not be saved")
                return False

            LOGGER.info(log_message)
            env_file_path = deepcopy(NGINX_TMP_VARIABLES_PATH)
            if args.variables:
                env_file_path = deepcopy(tmp_variables_path)
            else:
                env_file_path.write_text(format_env_lines(build_save_variables(env, environ, SCHEDULER.db.get_plugins())), encoding="utf-8")

            cmd_env = build_cmd_env()
            if not args.variables:
                # The file is a snapshot of the database: the operator declared only what the environment holds.
                cmd_env["SAVE_CONFIG_DECLARED_KEYS"] = " ".join(environ)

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
                LOGGER.error(f"Config saver failed with return code {proc.returncode}, configuration will not work as expected...")
                return False
            return True

        def check_plugin_changes(_type: Literal["external", "pro"] = "external"):
            # Check if any external or pro plugin has been added by the user
            assert SCHEDULER is not None, "SCHEDULER is not defined"
            LOGGER.info(f"Checking if there are any changes in {_type} plugins ...")
            plugin_path = PRO_PLUGINS_PATH if _type == "pro" else EXTERNAL_PLUGINS_PATH
            plugins_before = {file.parent.name for file in plugin_path.glob("*/plugin.json")}
            db_plugins = SCHEDULER.db.get_plugins(_type=_type)
            external_plugins = []
            tmp_external_plugins = []
            ignored_plugins = set()
            unchanged_ids = set()
            for file in plugin_path.glob("*/plugin.json"):
                try:
                    with file.open("r", encoding="utf-8") as f:
                        plugin_data = json_load(f)
                    if not isinstance(plugin_data, dict):
                        raise ValueError("plugin.json must contain a JSON object")
                    if plugin_data.get("id") == "letsencrypt_dns":
                        continue
                    if not validate_manual_plugin(plugin_data, file.parent):
                        ignored_plugins.add(file.parent.name)
                        if isinstance(plugin_data.get("id"), str):
                            ignored_plugins.add(plugin_data["id"])
                        continue
                except (OSError, ValueError) as e:
                    LOGGER.error(f"Ignoring invalid manual plugin {file.parent.name}: {e}")
                    ignored_plugins.add(file.parent.name)
                    continue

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
                        unchanged_ids.add(common_data["id"])
                        continue

                tmp_external_plugins.append(common_data.copy())

                external_plugins.append(
                    common_data
                    | {
                        "method": "manual",
                        "data": plugin_content.getvalue(),
                    }
                    | ({"jobs": jobs} if jobs else {})
                )

            if ignored_plugins:
                LOGGER.debug(f"Preserving ignored {_type} plugin(s): {sorted(ignored_plugins)}")

            saved_changes = False
            if tmp_external_plugins:
                changes = {hash(dict_to_frozenset(d)) for d in tmp_external_plugins} != {hash(dict_to_frozenset(d)) for d in db_plugins}

                if changes:
                    try:
                        err = SCHEDULER.db.update_external_plugins(
                            external_plugins, _type=_type, delete_missing=True, preserve_ids=ignored_plugins | unchanged_ids
                        )
                        saved_changes = not err
                        if err:
                            LOGGER.error(f"Couldn't save some manually added {_type} plugins to database: {err}")
                    except BaseException as e:
                        LOGGER.error(f"Error while saving {_type} plugins to database: {e}")
                else:
                    send_file_to_bunkerweb(plugin_path, "/pro_plugins" if _type == "pro" else "/plugins")
                    return False

            generate_external_plugins(plugin_path)
            plugins_after = {file.parent.name for file in plugin_path.glob("*/plugin.json")}
            return saved_changes or plugins_before != plugins_after

        check_configs_changes()
        plugins_refreshed = []
        try:
            get_plugin_validator()
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as e:
            LOGGER.error(f"Skipping manual plugin scan because validation is unavailable: {e}")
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
                env = SCHEDULER.db.get_config()
                env["DATABASE_URI"] = SCHEDULER.db.database_uri
                tz = getenv("TZ")
                if tz:
                    env["TZ"] = tz

        LOGGER.info("Running plugins download jobs ...")
        if not SCHEDULER.run_once(["misc", "pro"]):
            failed = SCHEDULER.failed_jobs
            if failed:
                LOGGER.error(f"Plugin download jobs failed: {', '.join(failed)}")
            else:
                LOGGER.error("At least one plugin download job failed (no failed-job names captured)")

        db_metadata = SCHEDULER.db.get_metadata()
        if db_metadata["pro_plugins_changed"] or db_metadata["external_plugins_changed"]:
            task_futures.clear()

            if db_metadata["pro_plugins_changed"]:
                task_futures.append(SCHEDULER_TASKS_EXECUTOR.submit(generate_external_plugins, PRO_PLUGINS_PATH))
            if db_metadata["external_plugins_changed"]:
                task_futures.append(SCHEDULER_TASKS_EXECUTOR.submit(generate_external_plugins))

            for future in task_futures:
                future.result()

            task_futures.clear()

            if SCHEDULER.db.readonly:
                LOGGER.warning("The database is read-only, no need to look for changes in the plugins settings as they will not be saved")
            else:
                run_config_saver("Running config saver to save potential ignored external plugins settings ...")

            SCHEDULER.update_jobs()
            env = SCHEDULER.db.get_config()
            env["DATABASE_URI"] = SCHEDULER.db.database_uri
            tz = getenv("TZ")
            if tz:
                env["TZ"] = tz

        LOGGER.info("Executing scheduler ...")
        JOB.restore_cache(job_name="failover-backup", plugin_id="jobs")

        del dotenv_env

        # Every pending change is acknowledged before the configuration it will be rendered from is
        # read. Acknowledging after the render used to wipe flags raised while the jobs were running,
        # so that later change was rendered (nginx saw it) but never reached the once-jobs (mTLS CA
        # removal kept the cached bundle, a new CrowdSec service never got its crowdsec.conf).
        # A write landing after this point stays flagged and is handled by the first loop tick.
        env = claim_changes(plugins_changes="all")

        FIRST_START = True
        CONFIG_NEED_GENERATION = True
        RUN_JOBS_ONCE = True
        CHANGES = []

        changed_plugins = []
        changes = {}
        old_changes = {}
        healthcheck_job_run = False
        pending_retry_at = None
        pre_push_deferrals = 0
        generation_failures = 0
        jobs_ran_stale = False
        configs_rescan_at = None
        configs_rescan_delay = PENDING_RETRY_DELAY
        publication: Dict[str, Any] = {"new_folders": {"/custom_configs", "/plugins", "/pro_plugins"}}
        CONFIGS_NEED_GENERATION = PLUGINS_NEED_GENERATION = PRO_PLUGINS_NEED_GENERATION = INSTANCES_NEED_GENERATION = False

        while True:
            task_futures.clear()

            while BACKING_UP_FAILOVER.is_set():
                LOGGER.warning("Waiting for the failover backup to finish ...")
                sleep(1)

            # Whenever both are pending, the configuration is generated and pushed before the jobs
            # run, not only on the first start. pre_push_configuration carries the reasoning.
            pre_push_done = False
            pre_push_failed = False
            pre_push_rendered = False
            pre_push_outcome = publication
            generation_failed = False
            republish_after_jobs = True
            prepared_plugins = []
            preparation_success = True
            preparation_failed_jobs = []
            if CONFIG_NEED_GENERATION and RUN_JOBS_ONCE:
                # A fault in here is a failed push, not a reason to leave: uncaught it reaches the
                # outer handler, which turns it into stop(1).
                try:
                    # Like misc's default-server-cert at startup, local pairs must exist before nginx loads this generation.
                    SCHEDULER.env = env | {
                        "TZ": getenv("TZ", "UTC"),
                        "RELOAD_MIN_TIMEOUT": str(RELOAD_MIN_TIMEOUT),
                        "SEND_FILES_MIN_TIMEOUT": str(SEND_FILES_MIN_TIMEOUT),
                    }
                    prepared_plugins = ["customcert", "selfsigned"]
                    preparation_success = SCHEDULER.run_once(prepared_plugins)
                    preparation_failed_jobs = SCHEDULER.failed_jobs
                    pre_push_done, pre_push_rendered, generation_failed = pre_push_configuration(env, FIRST_START, pre_push_outcome)
                except BaseException as e:
                    LOGGER.error(f"Exception while pushing the configuration before running jobs : {e}")
                    pre_push_done, pre_push_rendered = False, False

                # Cleared on any render, not only on success: the body of this iteration renders and
                # pushes again otherwise, doubling the work on every deferred attempt.
                if pre_push_rendered:
                    CONFIG_NEED_GENERATION = False

                pre_push_failed, pre_push_deferrals = pre_push_deferral(pre_push_done, pre_push_deferrals)
                # The deferral gave way while the generator was failing: the jobs run against the old
                # configuration and have to run again once a generation finally succeeds.
                if generation_failed and not pre_push_failed:
                    jobs_ran_stale = True
                if pre_push_failed and generation_failed:
                    LOGGER.error(
                        f"The configuration the once-jobs depend on could not be generated, deferring them "
                        f"({pre_push_deferrals}/{PRE_PUSH_MAX_DEFERRALS}) rather than running them against a configuration nothing received ..."
                    )
                elif pre_push_failed:
                    LOGGER.error(
                        "The configuration the once-jobs depend on reached no instance, deferring them for "
                        f"{PENDING_RETRY_DELAY}s ({pre_push_deferrals}/{PRE_PUSH_MAX_DEFERRALS}) rather than running them "
                        "against a configuration nothing received ..."
                    )
                elif not pre_push_done:
                    LOGGER.error(
                        f"The configuration still reached no instance after {PRE_PUSH_MAX_DEFERRALS} attempts, running the jobs "
                        "anyway: holding them back any longer would leave every periodic job unregistered."
                    )

            if RUN_JOBS_ONCE and not pre_push_failed:
                # Only run jobs once
                if (
                    not SCHEDULER.reload(
                        env
                        | {
                            "TZ": getenv("TZ", "UTC"),
                            "RELOAD_MIN_TIMEOUT": str(RELOAD_MIN_TIMEOUT),
                            "SEND_FILES_MIN_TIMEOUT": str(SEND_FILES_MIN_TIMEOUT),
                        },
                        changed_plugins=changed_plugins,
                        ignore_plugins=prepared_plugins + (["misc", "pro"] if FIRST_START else []),
                    )
                    or not preparation_success
                ):
                    failed = preparation_failed_jobs + SCHEDULER.failed_jobs
                    if failed:
                        LOGGER.error(f"Jobs failed in run_once(): {', '.join(failed)}")
                    else:
                        LOGGER.error("At least one job in run_once() failed (no failed-job names captured)")
                else:
                    LOGGER.info("All jobs in run_once() were successful")
                    if SCHEDULER.db.readonly:
                        try:
                            failed_restores = generate_caches()
                        except BaseException as e:
                            LOGGER.error(f"Exception while restoring the job caches : {e}")
                        else:
                            if failed_restores:
                                LOGGER.error(
                                    f"generate_caches() failed to restore: {', '.join(sorted(failed_restores))}. "
                                    "Affected plugins will run with stale or empty on-disk cache."
                                )
                # The once-jobs only record what they changed; this iteration publishes it below.
                # Taking the flags here keeps the render/push/reload to exactly one per applied
                # change instead of letting the first run_pending() rediscover and repeat it.
                jobs_changed, jobs_need_generation = SCHEDULER.consume_pending_publication()
                if jobs_need_generation:
                    CONFIG_NEED_GENERATION = True
                    jobs_changed = True

                healthcheck_job_run = False
                # Jobs may have created files needed by config templates (e.g. api-server-cert.pem),
                # so undo the flag the push above cleared and let the normal path render again. Keyed
                # on the render, not on the push succeeding: the jobs also run once the deferral has
                # given way, and that render is the only thing that carries what they produced to the
                # instances. Only when a job reported a change though, otherwise the same configuration
                # is pushed and reloaded a second time for nothing (#4106).
                republish_after_jobs = once_jobs_republish(FIRST_START, pre_push_done, pre_push_rendered, jobs_changed, SCHEDULER.db.readonly)
                if pre_push_rendered:
                    if republish_after_jobs:
                        LOGGER.info("Regenerating config after once-jobs to pick up files created by jobs (e.g. api-server-cert.pem)")
                        CONFIG_NEED_GENERATION = True
                    else:
                        LOGGER.info("No once-job changed anything since the configuration was pushed, skipping the second push and reload")

            if pre_push_rendered and republish_after_jobs and not pre_push_failed:
                publication["changed"] = True

            retry_delay = PENDING_RETRY_DELAY if pre_push_failed else None
            # What this round tells about the instances, recorded below as the failover state (BW-2896):
            # `reload_results` maps an instance hostname to its refusal (or None once it took the reload),
            # `reload_notes` is the scheduler's own retry state (busy or silent instances, nothing listed),
            # `reload_log` names every instance that did not take the reload, for the log line only.
            reload_results: Dict[str, Optional[str]] = {}
            reload_notes: List[str] = []
            reload_log: List[str] = []
            reload_round_ran = False
            try:
                success = True
                reachable = True
                reloaded = False
                if generation_failed:
                    # Nothing new reached the instances: a reload now would load the plugins and custom
                    # configs already pushed against the previous configuration, and report it as applied.
                    success = False
                elif SCHEDULER.apis or publication.get("recipients") or not republish_after_jobs:
                    reload_round_ran = True
                    if not republish_after_jobs:
                        # Jobs changed nothing: retain each node's pre-push result without another reload.
                        reloaded = True
                        success = pre_push_outcome["success"]
                        responses = pre_push_outcome["responses"]
                        unconfirmed = pre_push_outcome["unconfirmed"]
                    else:
                        reloaded = not pre_push_failed
                        publish_configuration(env, publication)
                        generation_failed = (
                            publication["generation_failed"] or publication.get("changed", False) or any(publication.get("folders", {}).values())
                        )
                        success = publication["success"]
                        responses = publication["responses"]
                        unconfirmed = publication["unconfirmed"]

                    for db_instance in usable_instances():
                        if generation_failed and not publication.get("rendered"):
                            break
                        if db_instance["hostname"] not in publication.get("recipients", {}):
                            continue
                        metadata = response_for(responses, db_instance["hostname"], {})
                        status = metadata.get("status", "down")
                        msg = str(metadata.get("msg", ""))
                        init_failed = status != "success" and msg.startswith("reload failed:")
                        # ApiCaller returns the JSON body without the HTTP status; these are the API's 503 messages.
                        reload_busy = status != "success" and is_busy_message(msg)
                        # No answer at all (timeout, connection error): the configuration was not applied and nothing else retries it.
                        no_answer = status != "success" and not metadata
                        config_check_failed = msg.startswith("config check failed") or init_failed
                        generation_failed = generation_failed or init_failed or reload_busy or no_answer

                        port_display = db_instance["https_port"] if db_instance.get("listen_https") else db_instance["port"]
                        if status == "success":
                            success = True
                            if db_instance["hostname"] in unconfirmed:
                                generation_failed = True
                                message = f"the reload was signalled but not confirmed (the instance is still {unconfirmed[db_instance['hostname']]})"
                                reload_results[db_instance["hostname"]] = message
                                reload_log.append(f"{db_instance['hostname']}:{port_display} - {message}")
                            else:
                                reload_results[db_instance["hostname"]] = None
                        else:
                            message = cap_reload_message(msg or "couldn't get message")
                            reload_log.append(f"{db_instance['hostname']}:{port_display} - {message}")
                            if reload_busy or no_answer:
                                # No verdict on the configuration: the instance keeps its previous entry and the
                                # scheduler says why the generation is retried.
                                reload_notes.append(f"{db_instance['hostname']}:{port_display} - {message}")
                            else:
                                reload_results[db_instance["hostname"]] = message

                        instance_status = "up" if status == "success" or reload_busy else ("failover" if config_check_failed else "down")
                        if db_instance["status"] == "failover" and (db_instance["hostname"] in unconfirmed or status != "success"):
                            instance_status = "failover"
                        ret = SCHEDULER.db.update_instance(db_instance["hostname"], instance_status)
                        if ret:
                            LOGGER.error(
                                f"Couldn't update instance {db_instance['hostname']} status to {'up' if status == 'success' else 'down'} in the database: {ret}"
                            )

                        if status == "success" or config_check_failed or reload_busy:
                            found = False
                            for api in SCHEDULER.apis:
                                if api.endpoint == f"{_instance_endpoint(db_instance)}/":
                                    found = True
                                    break
                            if not found:
                                LOGGER.debug(
                                    f"Adding {db_instance['hostname']}:{db_instance['https_port'] if db_instance.get('listen_https') else db_instance['port']} to the list of reachable instances"
                                )
                                SCHEDULER.apis.append(API.from_instance(db_instance))
                            continue

                        for i, api in enumerate(SCHEDULER.apis):
                            if api.endpoint == f"{_instance_endpoint(db_instance)}/":
                                LOGGER.debug(
                                    f"Removing {db_instance['hostname']}:{db_instance['https_port'] if db_instance.get('listen_https') else db_instance['port']} from the list of reachable instances"
                                )
                                del SCHEDULER.apis[i]
                                break

                    # "reachable" means we can still talk to at least one instance,
                    # including instances that failed only due to config checks.
                    reachable = bool(SCHEDULER.apis)
                else:
                    for future in task_futures:
                        future.result()

                    task_futures.clear()
                    NEEDS_CONFIG_PENDING.update(instance["hostname"] for instance in SCHEDULER.db.get_instances())
                    LOGGER.warning(
                        "No usable BunkerWeb instance found (none registered, or every registered instance has an unusable port), skipping bunkerweb reload ..."
                    )
                    # The stored failover state is a per-host map that persists as it is: nothing to carry over.
                    if generation_failures:
                        # A configuration that already failed to apply has reached nobody since: not applied, so not
                        # forgotten. The healthcheck puts a healthy instance back in the list without pushing.
                        generation_failed = True
                        reload_notes.append("no BunkerWeb instance is listed, the pending configuration reached none")
            except BaseException as e:
                LOGGER.error(f"Exception while reloading after running jobs once scheduling : {e}")

            if generation_failed:
                success = False
                generation_failures += 1
                retry_delay = generation_retry_delay(generation_failures)
                reload_notes.insert(
                    0,
                    f"The configuration could not be confirmed on every instance. Retrying in {retry_delay}s "
                    f"(failed attempt {generation_failures}), check the scheduler's logs for the cause.",
                )
            else:
                generation_failures = 0

            # The scheduler's own entry: the retry state, or (a round ran and nothing is pending) cleared. A round that
            # failed without a single line to show still raises the flag, as it always did.
            if reload_notes:
                reload_results[SCHEDULER_HOST] = "\n".join(reload_notes)
            elif not success and not any(reload_results.values()):
                reload_results[SCHEDULER_HOST] = "the pending configuration has not been confirmed on any instance"
            elif reload_round_ran:
                reload_results[SCHEDULER_HOST] = None

            if reload_results:
                try:
                    ret = SCHEDULER.db.record_reload_outcome(reload_results, fleet=True)
                    if ret and "read-only" in ret:
                        LOGGER.debug(f"Not recording the failover state: {ret}")
                    elif ret:
                        LOGGER.error(f"Error while recording the reload outcome in the database: {ret}")
                except BaseException as e:
                    LOGGER.error(f"Error while recording the reload outcome in the database: {e}")

            try:
                if generation_failed:
                    LOGGER.error(f"The configuration was not confirmed, retrying the generation in {retry_delay}s ...")
                elif not success and reachable:
                    LOGGER.error("Error while reloading bunkerweb, failing over to last working configuration ...")
                    failover_dirs = [FAILOVER_PATH / name for name in ("config", "custom_configs", "cache")]
                    failover_available = all(failover_dir.is_dir() for failover_dir in failover_dirs)
                    if not failover_available:
                        # Temporary files may be aged away while the scheduler keeps running.
                        failover_available = JOB.restore_cache(job_name="failover-backup", plugin_id="jobs") and all(
                            failover_dir.is_dir() for failover_dir in failover_dirs
                        )
                    if not failover_available:
                        LOGGER.error("No failover configuration found, ignoring failover ...")
                    else:
                        # Failover to last working configuration
                        if SCHEDULER.apis:
                            tmp_futures = [
                                SCHEDULER_TASKS_EXECUTOR.submit(
                                    send_file_to_bunkerweb,
                                    FAILOVER_PATH.joinpath("config"),
                                    "/confs",
                                ),
                                SCHEDULER_TASKS_EXECUTOR.submit(
                                    send_file_to_bunkerweb,
                                    FAILOVER_PATH.joinpath("cache"),
                                    "/cache",
                                ),
                                SCHEDULER_TASKS_EXECUTOR.submit(
                                    send_file_to_bunkerweb,
                                    FAILOVER_PATH.joinpath("custom_configs"),
                                    "/custom_configs",
                                ),
                            ]
                            for future in tmp_futures:
                                future.result()

                        if not SCHEDULER.send_to_apis(
                            "POST",
                            f"/reload?test={'no' if DISABLE_CONFIGURATION_TESTING else 'yes'}",
                            timeout=max(RELOAD_MIN_TIMEOUT, 3 * len(env.get("SERVER_NAME", "www.example.com").split())),
                        )[0]:
                            LOGGER.error("Error while reloading bunkerweb with failover configuration, skipping ...")
                elif not reachable:
                    LOGGER.warning(
                        "Every BunkerWeb instance failed the reload, skipping failover: "
                        + ("; ".join(line for entry in reload_log for line in entry.splitlines()) or "no answer details")
                    )
                elif reloaded:
                    LOGGER.info("Successfully reloaded bunkerweb")
                    SCHEDULER_TASKS_EXECUTOR.submit(backup_failover)
            except BaseException as e:
                LOGGER.error(f"Exception while executing failover logic : {e}")

            # A pre-job push that reached no instance leaves its work pending: the once-jobs have to
            # run against the configuration the instances actually hold, and a job scheduled "once"
            # is retried by nothing once its flag has been cleared.
            FIRST_START = FIRST_START and pre_push_failed
            NEED_RELOAD = False
            RUN_JOBS_ONCE = pre_push_failed
            CONFIG_NEED_GENERATION = pre_push_failed or generation_failed
            if jobs_ran_stale and not generation_failed:
                # Back after a failed streak: run the once-jobs against the configuration now served,
                # one second from now (certbot-new needs the new server{} for its ACME challenge).
                jobs_ran_stale = False
                RUN_JOBS_ONCE = CONFIG_NEED_GENERATION = True
                retry_delay = 1
            CONFIGS_NEED_GENERATION = bool(publication.get("folders", {}).get("/custom_configs"))
            PLUGINS_NEED_GENERATION = bool(publication.get("folders", {}).get("/plugins"))
            PRO_PLUGINS_NEED_GENERATION = bool(publication.get("folders", {}).get("/pro_plugins"))
            INSTANCES_NEED_GENERATION = False
            changed_plugins.clear()

            if scheduler_first_start:
                try:
                    ret = SCHEDULER.db.set_metadata({"scheduler_first_start": False})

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
                schedule_healthcheck()
                healthcheck_job_run = True

            # infinite schedule for the jobs
            LOGGER.info("Executing job scheduler ...")
            pending_retry_at = monotonic() + retry_delay if retry_delay else None
            errors = 0
            retrying_publication = False
            _gc_counter = 0
            while RUN and not NEED_RELOAD:
                try:
                    # SIGHUP: re-read /etc/bunkerweb/configs before the folder gets regenerated
                    # from the database, otherwise a manual edit is reverted on every reload.
                    if RELOAD_REQUESTED.is_set():
                        RELOAD_REQUESTED.clear()
                        configs_rescan_at, configs_rescan_delay = None, PENDING_RETRY_DELAY
                    if RELOAD_SCAN_CONFIGS and (configs_rescan_at is None or monotonic() >= configs_rescan_at):
                        RELOAD_SCAN_CONFIGS = False
                        configs_rescan_at = None
                        if not SCHEDULER.db.readonly:
                            scanned = check_configs_changes(generate=False)
                            if scanned is None:
                                # The write was refused. Reporting a change here would regenerate the
                                # folder from the database that just refused it, over the edit that
                                # only exists on disk, so keep the scan pending and come back to it,
                                # backing off so a database that stays broken is not rescanned at the
                                # base cadence for the life of the process.
                                RELOAD_SCAN_CONFIGS = True
                                configs_rescan_at = monotonic() + configs_rescan_delay
                                configs_rescan_delay = min(PENDING_RETRY_MAX_DELAY, configs_rescan_delay * 2)
                            else:
                                configs_rescan_delay = PENDING_RETRY_DELAY
                                if scanned:
                                    CONFIGS_NEED_GENERATION = True
                                    CONFIG_NEED_GENERATION = True
                                    NEED_RELOAD = True
                                    continue

                    if pending_retry_at is not None and monotonic() >= pending_retry_at:
                        pending_retry_at = None
                        LOGGER.info("Retrying the pending configuration ...")
                        NEED_RELOAD = True
                        retrying_publication = True
                        break

                    sleep(3 if SCHEDULER.db.readonly else 1)
                    scheduler_tick(CONFIG_NEED_GENERATION)
                    _gc_counter += 1
                    if _gc_counter >= 10:
                        collect()
                        _gc_counter = 0
                    # The lock is only a barrier against a running bwcli save/restore: take it,
                    # read the metadata, release it right away (never held across the loop body).
                    try:
                        db_lock = acquire_db_lock(DB_LOCK_FILE, timeout=30.0)
                    except DatabaseLockBusy as e:
                        LOGGER.warning(f"{e}, skipping this scheduler tick")
                        continue

                    try:
                        db_metadata = SCHEDULER.db.get_metadata()
                    finally:
                        release_db_lock(db_lock)

                    if isinstance(db_metadata, str):
                        raise Exception(f"An error occurred when checking for changes in the database : {db_metadata}")

                    errors = 0  # the stop limit counts consecutive failed ticks

                    # A reload landed during this tick: scan the folder before acting on what its config saver flagged.
                    if RELOAD_REQUESTED.is_set():
                        continue

                    changes = {
                        "pro_plugins_changed": db_metadata["pro_plugins_changed"],
                        "last_pro_plugins_change": db_metadata["last_pro_plugins_change"],
                        "external_plugins_changed": db_metadata["external_plugins_changed"],
                        "last_external_plugins_change": db_metadata["last_external_plugins_change"],
                        "custom_configs_changed": db_metadata["custom_configs_changed"],
                        "last_custom_configs_change": db_metadata["last_custom_configs_change"],
                        "plugins_config_changed": db_metadata["plugins_config_changed"],
                        "instances_changed": db_metadata["instances_changed"],
                        "last_instances_change": db_metadata["last_instances_change"],
                    }

                    if SCHEDULER.db.readonly and changes == old_changes:
                        continue

                    # check if the plugins have changed since last time
                    if changes["pro_plugins_changed"] and (
                        not SCHEDULER.db.readonly
                        or not changes["last_pro_plugins_change"]
                        or not old_changes
                        or old_changes["last_pro_plugins_change"] != changes["last_pro_plugins_change"]
                    ):
                        LOGGER.info("Pro plugins changed, generating ...")
                        PRO_PLUGINS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        RUN_JOBS_ONCE = True
                        NEED_RELOAD = True

                    if changes["external_plugins_changed"] and (
                        not SCHEDULER.db.readonly
                        or not changes["last_external_plugins_change"]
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
                        not SCHEDULER.db.readonly
                        or not changes["last_custom_configs_change"]
                        or not old_changes
                        or old_changes["last_custom_configs_change"] != changes["last_custom_configs_change"]
                    ):
                        LOGGER.info("Custom configs changed, generating ...")
                        CONFIGS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        NEED_RELOAD = True

                    # check if the config have changed since last time
                    if changes["plugins_config_changed"] and (
                        not SCHEDULER.db.readonly or not old_changes or old_changes["plugins_config_changed"] != changes["plugins_config_changed"]
                    ):
                        LOGGER.info("Plugins config changed, generating ...")
                        CONFIG_NEED_GENERATION = True
                        RUN_JOBS_ONCE = True
                        NEED_RELOAD = True
                        changed_plugins = list(changes["plugins_config_changed"])

                    # check if the instances have changed since last time
                    if changes["instances_changed"] and (
                        not SCHEDULER.db.readonly
                        or not changes["last_instances_change"]
                        or not old_changes
                        or old_changes["last_instances_change"] != changes["last_instances_change"]
                    ):
                        LOGGER.info("Instances changed, generating ...")
                        INSTANCES_NEED_GENERATION = True
                        PRO_PLUGINS_NEED_GENERATION = True
                        PLUGINS_NEED_GENERATION = True
                        CONFIGS_NEED_GENERATION = True
                        CONFIG_NEED_GENERATION = True
                        NEED_RELOAD = True

                    old_changes = changes.copy()
                except BaseException:
                    LOGGER.debug(format_exc())
                    if errors > 5:
                        LOGGER.error(f"An error occurred when executing the scheduler : {format_exc()}")
                        stop(1)
                    errors += 1
                    sleep(5)

            if NEED_RELOAD:
                APPLYING_CHANGES.set()
                if retrying_publication:
                    continue
                publication["changed"] = True
                publication.setdefault("new_folders", set()).update(
                    endpoint
                    for needed, endpoint in (
                        (CONFIGS_NEED_GENERATION, "/custom_configs"),
                        (PLUGINS_NEED_GENERATION, "/plugins"),
                        (PRO_PLUGINS_NEED_GENERATION, "/pro_plugins"),
                    )
                    if needed
                )
                LOGGER.debug(f"Changes: {changes}")
                SCHEDULER.try_database_readonly(force=True)
                CHANGES.clear()
                for flag, change in (
                    (INSTANCES_NEED_GENERATION, "instances"),
                    (CONFIGS_NEED_GENERATION, "custom_configs"),
                    (PLUGINS_NEED_GENERATION, "external_plugins"),
                    (PRO_PLUGINS_NEED_GENERATION, "pro_plugins"),
                    (CONFIG_NEED_GENERATION, "config"),
                ):
                    if flag:
                        CHANGES.append(change)
                # Claim exactly what this iteration is about to read (the plugin ids came from the
                # same metadata snapshot), before reading it: see the note above the main loop.
                claim_changes(CHANGES, plugins_changes=changed_plugins or None)

                if INSTANCES_NEED_GENERATION:
                    SCHEDULER.apis = build_instance_apis()

                if CONFIGS_NEED_GENERATION:
                    if RELOAD_REQUESTED.is_set():
                        configs_rescan_at, configs_rescan_delay = None, PENDING_RETRY_DELAY
                        scan_new_reloads()
                    generate_custom_configs(SCHEDULER.db.get_custom_configs(), send=False)

                if PLUGINS_NEED_GENERATION:
                    generate_external_plugins(send=False)
                    SCHEDULER.update_jobs()

                if PRO_PLUGINS_NEED_GENERATION:
                    generate_external_plugins(PRO_PLUGINS_PATH, send=False)
                    SCHEDULER.update_jobs()

                if CONFIG_NEED_GENERATION:
                    old_env = env.copy()
                    env = SCHEDULER.db.get_config()
                    if old_env.get("API_HTTP_PORT", "5000") != env.get("API_HTTP_PORT", "5000") or old_env.get("API_SERVER_NAME", "bwapi") != env.get(
                        "API_SERVER_NAME", "bwapi"
                    ):
                        err = SCHEDULER.db.update_instances(
                            [
                                {
                                    "hostname": db_instance["hostname"],
                                    "name": db_instance["name"],
                                    "env": {
                                        "API_HTTP_PORT": env.get("API_HTTP_PORT", "5000"),
                                        "API_SERVER_NAME": env.get("API_SERVER_NAME", "bwapi"),
                                    },
                                    "type": db_instance["type"],
                                    "status": db_instance["status"],
                                    "method": db_instance["method"],
                                    "last_seen": db_instance["last_seen"],
                                }
                                for db_instance in SCHEDULER.db.get_instances()
                            ],
                            method="scheduler",
                        )
                        if err:
                            LOGGER.error(f"Couldn't update instances in the database: {err}")
                    env["DATABASE_URI"] = SCHEDULER.db.database_uri
                    tz = getenv("TZ")
                    if tz:
                        env["TZ"] = tz

    except:
        LOGGER.error(f"Exception while executing scheduler : {format_exc()}")
        stop(1)


if __name__ == "__main__":
    main()
