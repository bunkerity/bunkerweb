#!/usr/bin/env python3
# push-configs: Render NGINX configs from the DB and ship them (plus cache,
# custom_configs, plugins, pro_plugins) to every registered BunkerWeb instance,
# then trigger a reload. Owned by the Celery worker; dispatched by the
# scheduler whenever the DB metadata flags signal a change. Replaces the
# in-process generate_*/send_file_to_bunkerweb path that lived in the
# scheduler before the worker refactor.

from contextlib import ExitStack, nullcontext, suppress
from datetime import datetime
from errno import EACCES, EINVAL, EPERM, EROFS
from hashlib import sha256
from io import BytesIO
from json import dumps, loads
from os import (
    O_NONBLOCK,
    O_RDONLY,
    R_OK,
    W_OK,
    X_OK,
    access,
    close as os_close,
    environ,
    getegid,
    geteuid,
    getenv,
    link as os_link,
    open as os_open,
    scandir,
    sep,
    stat,
    walk,
)
from os.path import exists, isdir, islink, join
from pathlib import Path
from shlex import quote
from shutil import copy2, copytree, move, rmtree
from stat import S_IMODE, S_IRGRP, S_IRUSR, S_IRWXU, S_ISDIR, S_IWUSR, S_IXGRP, S_IXUSR
from subprocess import DEVNULL, STDOUT, run as subprocess_run
from sys import executable as sys_executable, exit as sys_exit, path as sys_path
from tarfile import open as tar_open
from tempfile import TemporaryDirectory, mkdtemp
from time import sleep
from traceback import format_exc
from typing import Optional, Tuple
from uuid import uuid4

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",), ("gen",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

import redis  # type: ignore

from API import API  # type: ignore
from ApiCaller import ApiCaller  # type: ignore
from common_utils import safe_tar_extractall  # type: ignore
from cache_restore import checked_cache_path, checked_folder_target, recover_directory, restore_directory  # type: ignore
from env_file import ENV_FORMAT_MARKER, format_env_line  # type: ignore
from job_env import reload_timeout  # type: ignore
from Database import Database  # type: ignore
from custom_configs_drift import (  # type: ignore
    DRIFT_SETTING,
    custom_config_file_data,
    custom_config_path,
    get_drift_policy,
    holds_config,
    is_as_written,
    is_projected,
    log_drift,
    log_refusal,
    parked_files,
    read_projection,
    record_put_back,
    write_projection,
)
from logger import setup_logger  # type: ignore
from reload_outcome import is_not_attempted_reply, record_reload_responses, reload_applied_but_unconfirmed, reload_not_attempted  # type: ignore
import instance_state  # type: ignore
import reload_confirmation  # type: ignore
from push_lease import PushLease, PushLeaseLost  # type: ignore
from jobs import CachePublicationLockError, _write_atomic, cache_publication_lock, note_deferral  # type: ignore

try:
    from letsencrypt_consistency import le_cache_write_lock  # type: ignore
except Exception:
    le_cache_write_lock = None  # type: ignore

LOGGER = setup_logger("JOBS.PUSH-CONFIGS")

# `yes`: an instance that does not receive a push is named and left out of it, and the others are reloaded as usual, instead of the whole run failing and every instance
# being put back. It is read from THIS process' environment, the worker's: a variable set on the scheduler container alone never reaches a job (see `_tolerated_push_failures`).
IGNORE_FAIL_SENDING_CONFIG = getenv("IGNORE_FAIL_SENDING_CONFIG", "no").strip().lower() == "yes"

BUNKERWEB_PATH = Path(sep, "usr", "share", "bunkerweb")
CONFIG_PATH = Path(sep, "etc", "nginx")
CACHE_PATH = Path(sep, "var", "cache", "bunkerweb")
CUSTOM_CONFIGS_PATH = Path(sep, "etc", "bunkerweb", "configs")
EXTERNAL_PLUGINS_PATH = Path(sep, "etc", "bunkerweb", "plugins")
PRO_PLUGINS_PATH = Path(sep, "etc", "bunkerweb", "pro", "plugins")
# The recovery state of every instance, the one source a restore reads (see `_remember_confirmed_set`): `instances/<key>/` holds
# what that instance accepted at its last confirmed reload (key: `_instance_key`), and a run's own captures live beside it. It
# is on /var/lib/bunkerweb, which is on the /data volume in the worker and all-in-one images and a plain directory on Linux:
# unlike /var/tmp/bunkerweb it survives the recreation of a worker container and the systemd-tmpfiles clean of /var/tmp.
# Everything in it is owner only (0700): it holds every service's settings (private keys included), the custom configs and the
# cache, so a backup of that volume now carries those secrets.
CONFIRMED_SET_PATH = instance_state.STATE_ROOT
SHARED_KINDS = instance_state.SHARED_KINDS
# What earlier builds kept under /var/tmp/bunkerweb for the same purpose: removed on sight, they hold copies of the cache.
LEGACY_STATE_PATHS = tuple(Path(sep, "var", "tmp", "bunkerweb", name) for name in ("failover", "generated", "accepted"))
SET_MANIFEST = instance_state.SET_MANIFEST
# The instances whose recovery copy held links that a restore refused to send, filled by `_restore_accepted_files` for the reload summary (`_restore_from_snapshots`).
_LINKED_COPIES = set()
# What of the database this run could not write to disk, by name (never an exception text, this reaches the run row). Nothing is acknowledged while it is not empty.
_UNWRITTEN = []
# A custom configuration refused with one of these does not stop the run: what is on disk there stays and it is named in `_UNWRITTEN`. Any other error refuses it.
_DENIED = (EACCES, EPERM, EROFS)
# Where no instance reads the custom configs folder itself, the completed copy of it that is rendered and sent (`_completed_copy`).
# None until then, and when CUSTOM_CONFIGS_DRIFT=refuse projects nothing: the folder is then sent as it is, or not at all.
_OUTGOING = None
# The copy is a folder inside that temporary one: it takes the mode of the folder it copies, the temporary one stays owner-only.
_OUTGOING_FOLDER = "configs"

CUSTOM_CONFIGS_DIRS = (
    "http",
    "stream",
    "server-http",
    "server-stream",
    "default-server-http",
    "default-server-stream",
    "modsec",
    "modsec-crs",
    "crs-plugins-before",
    "crs-plugins-after",
)

# This lease (`push_lease.PushLease`) lives on the Celery broker, and its correctness depends on the broker running
# `maxmemory-policy noeviction`. It is a TTL'd key, so any `volatile-*` policy is free to evict
# it while a push is still in flight — a second worker could then start one, until the first finds its lease gone at its next check.
# That is why the broker is a dedicated instance everywhere (shipped compose stacks, k8s
# manifests, and `ensure_job_broker` in misc/install-bunkerweb.sh) and never shares a server
# with the WAF datastore, which evicts on purpose. Do not "optimize" the policy back.
LOCK_KEY = "bw:push_configs_inflight"
# Seconds. Short, because a killed push never releases it and every other one stays out until it expires; a running push renews it.
LOCK_TTL = 60
# How often a run the worker dispatched asks a silent broker for the lease, and the seconds between two tries, before it defers.
LEASE_ATTEMPTS = 3
LEASE_RETRY_DELAY = 2
# This run's lease once it holds one (None without a broker), and the check `_push_one_kind` makes before each upload of the candidate.
_LEASE = None
_BEFORE_SEND = None
INSTANCE_PUSH_TIMEOUT = (5, 60)
# The floor of the reload budget (kept in step with src/worker/tasks.py); `_trigger_reload` sizes the wait with `reload_timeout`.
RELOAD_TIMEOUT = (5, 30)
# After a reload that only failed to CONFIRM, how often to ask the instance whether that generation became ready on its
# own (one implementation, shared with the worker's job-driven cache push): see `reload_confirmation` for how long.
READINESS_POLL = reload_confirmation.READINESS_POLL
# Full render, push and reload attempts that may fail for ONE unchanged set of pending changes before the job stops
# repeating them (counted on the job broker, see `_retries_exhausted`), and how long that memory lives.
FULL_PUSH_RETRIES = 3
FULL_PUSH_RETRY_TTL = 1800
FULL_PUSH_RETRY_KEY = "bw:push_configs_failed_reloads:"
# The change flags and watermarks that identify "the same pending change" (mirrors `push_fingerprint` in the scheduler).
PENDING_FLAGS = (
    "pro_plugins_changed",
    "external_plugins_changed",
    "custom_configs_changed",
    "plugins_config_changed",
    "instances_changed",
    "certificates_changed",
)
CHANGE_KEYS = (
    "pro_plugins_changed",
    "last_pro_plugins_change",
    "external_plugins_changed",
    "last_external_plugins_change",
    "custom_configs_changed",
    "last_custom_configs_change",
    "plugins_config_changed",
    "instances_changed",
    "last_instances_change",
    "certificates_changed",
    "last_certificates_change",
)

RETIRED_CACHE_ROWS = {
    ("api-server-cert", "api-server-cert.key"),
    ("api-server-cert", "api-server-cert.pem"),
    ("default-server-cert", "default-server-cert.key"),
    ("default-server-cert", "default-server-cert.pem"),
    # The GeoIP databases moved from this plugin to the `geoip` core plugin
    ("mmdb-country", "country.mmdb"),
    ("mmdb-asn", "asn.mmdb"),
}
RETIRED_CACHE_PATHS = {
    ("jobs", "api-server-cert.key"),
    ("jobs", "api-server-cert.pem"),
    ("misc", "api-server-cert.key"),
    ("misc", "api-server-cert.pem"),
    ("misc", "default-server-cert.key"),
    ("misc", "default-server-cert.pem"),
    # Superseded by /var/cache/bunkerweb/geoip/*.mmdb
    ("jobs", "country.mmdb"),
    ("jobs", "asn.mmdb"),
}


# The cache push the worker recorded instead of making it (`src/worker/tasks.py`, `RELOAD_OWED_KEY` and the keys beside it, pinned by
# tests/unit/worker/test_hot_reload_round.py), and the run rows that waited for it.
OWED_PUSH_KEY = "bw:reload_owed"
OWED_PUSH_ATTEMPTS_KEY = "bw:reload_owed_attempts"
OWED_PUSH_ACKS_KEY = "bw:reload_pending_acks"
OWED_PUSH_ROW_PREFIXES = ("deferred: no reachable instance yet", "deferred: could not resolve any reachable instance")
SETTLE_OWED_PUSH = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('del', KEYS[1])
return 1
"""


def _claim_owed_push(client) -> Optional[tuple]:
    """The cache push owed right now, read BEFORE this run copies the cache: what a job raises later is not in that copy."""
    if client is None:
        return None
    try:
        token = client.get(OWED_PUSH_KEY)
    except Exception as exc:
        LOGGER.warning(f"Could not read whether a cache push is owed: {exc}")
        return None
    return (token, datetime.now().astimezone()) if token else None


def _settle_owed_push(client, db: Database, claim: Optional[tuple]) -> None:
    """This run sent the whole cache and every instance took it: the worker round still owed would apply or reload a second time.

    Kept while a job's acknowledgement waits, since only a worker round applies it. A debt raised since the claim has another token and stays.
    """
    if not claim:
        return
    token, since = claim
    try:
        if client.scard(OWED_PUSH_ACKS_KEY) or not client.eval(SETTLE_OWED_PUSH, 1, OWED_PUSH_KEY, token):
            return
        client.delete(OWED_PUSH_ATTEMPTS_KEY)
        err = db.clear_deferred_job_runs(*OWED_PUSH_ROW_PREFIXES, before=since)
    except Exception as exc:
        LOGGER.warning(f"Could not settle the owed cache push, a later job run sends the cache again: {exc}")
        return
    if err:
        LOGGER.warning(f"Could not clear the deferral marker on the job runs this push settled: {err}")


def _redis_client():
    broker_url = getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
    return redis.Redis.from_url(broker_url, socket_timeout=5)


def acquire_lease(client, lock_owner: str, reclaimable: bool) -> Optional[PushLease]:
    """This run's push-configs lease, renewed until released, or None while another run holds it.

    `lock_owner` is the Celery task id, which is stable across a redelivery: a run killed mid-push is very often delivered again,
    and takes its own lease back at once. `reclaimable` is False when there is no task id to match on (bwcli, an older worker).
    """
    lease = PushLease(client, LOCK_KEY, lock_owner, LOCK_TTL, LOGGER)
    return lease if lease.acquire(reclaimable) else None


def _hold_lease() -> None:
    """Raise `PushLeaseLost`, with the reason of the run noted, when this run may no longer publish."""
    if _LEASE is None:
        return
    try:
        _LEASE.verify()
    except PushLeaseLost:
        instance_state.note_refusal("Push stopped: this run no longer holds the push-configs lease. The next dispatch pushes again")
        raise


def acknowledge_changes(db: Database, metadata_snapshot, reason: str) -> None:
    """Tell the database this run applied the changes it read, and only those.

    The scheduler used to clear the change flags in the same iteration that DISPATCHED this job.
    Dispatch is fire-and-forget -- there is no result backend -- so a push that never completed
    left the flags already clear and nothing re-dispatched it: instances kept serving the
    previous configuration indefinitely.

    Acknowledging here, from the run that actually pushed, closes that. `metadata_snapshot` is
    taken before this job reads anything, and the clear is a compare-and-set against each
    change's `last_*_change` watermark, so a change that landed WHILE this run worked has a
    newer watermark, is not acknowledged, and gets picked up on the next poll.

    `plugins_config` belongs in that list: a settings change sets each affected plugin's
    `config_changed`, and this push is what applies it. Leaving it out stranded the flag —
    nothing else clears it — and autoconf's readiness gate blocks on it, so every
    configuration change cost autoconf the full 240s it waits before giving up.
    """
    error = db.clear_applied_changes(metadata_snapshot, ("custom_configs", "external_plugins", "pro_plugins", "instances", "plugins_config"))
    if error:
        # Not fatal: leaving a flag set costs a redundant push next poll, which is the safe
        # direction. Clearing it wrongly would cost a lost configuration.
        LOGGER.error(f"Could not acknowledge the applied changes ({reason}): {error}")
    else:
        LOGGER.info(f"Acknowledged the configuration changes applied by this run ({reason})")


def may_acknowledge_without_pushing(registered_instances) -> bool:
    """Whether a run that pushed to nobody may still clear the change flags.

    Only when nothing is registered at all, and that case is load-bearing rather than a
    convenience: autoconf refuses to register anything while a change flag is set
    (`autoconf/Config.py:have_to_wait`, which `wait_applying` spins on for 240s inside
    `expect_errors`, so it does it silently). Nothing but a push clears those flags, and a push
    needs an instance. Acknowledge here and the bootstrap proceeds; hold the flags and the two
    sides wait on each other until autoconf times out -- verified on an Autoconf stack, where the
    stack came up with zero instances and stayed that way, and no configuration was ever pushed.
    Registering an instance raises `instances_changed` (db_methods/instances.py:86), so a real
    push follows as soon as there is somewhere to push to.

    When instances ARE registered but every one of them is currently down, the change is still
    pending, not inapplicable. Acknowledging there clears the flags with nothing else to re-raise
    them, so the fleet keeps serving its previous configuration until an unrelated change happens
    along -- which is exactly what a container restart produced: the database held
    `USE_MODSECURITY=no` while the instance went on enforcing `yes`.
    """
    return not registered_instances


def _drift_policy_value(db: Database) -> str:
    """``CUSTOM_CONFIGS_DRIFT`` as this process can see it: environment first, database second.

    Same shape as `_api_token` in `worker/tasks.py`, and for the same reason. Under the Celery
    worker the environment already holds the stored value -- `tasks.py` clears the job environment
    and overlays `db.get_config()` (defaults included) before every job -- so `getenv` alone is
    right there. It is NOT right for a push run outside that overlay (bwcli, a diagnostic run),
    where the environment carries nothing and the setting would silently fall back to the default
    while the scheduler, which reads the same setting from the same database, used the stored one.
    """
    raw = getenv(DRIFT_SETTING, "").strip()
    if raw:
        return raw
    # `suppress(Exception)` and not BaseException: a SIGTERM landing inside the query must still
    # stop the push rather than be absorbed into "use the default".
    with suppress(Exception):
        return db.get_config(global_only=True, methods=False, with_drafts=False, filtered_settings=(DRIFT_SETTING,)).get(DRIFT_SETTING) or ""
    return ""


def _remove_tree_except(root: Path, keep: set, denied: Optional[dict] = None) -> None:
    """Delete ``root`` and what is below it, except the files in ``keep`` and the folders that hold one. A link is unlinked, never followed.

    A path that is already gone is not an error. Any other failure (a file that cannot be unlinked, a folder that cannot be listed) is
    raised: a withdrawn configuration still on disk is still loaded by NGINX, so the caller refuses the round. With `denied`, an entry
    this user may not list or remove is noted there (``{path: error}``) instead, and the others are still removed.
    """
    try:
        if root.is_symlink() or not root.is_dir():
            if root not in keep:
                root.unlink()
            return
        for entry in list(root.iterdir()):
            _remove_tree_except(entry, keep, denied)
    except FileNotFoundError:
        return
    except OSError as e:
        if denied is None or e.errno not in _DENIED:
            raise
        denied[root] = e
        return
    # A folder a kept file belongs in stays, also while that file could not be written: removing an empty mount point of another
    # container would detach that mount there.
    with suppress(OSError):  # not empty: it holds a kept file
        if not any(root.iterdir()) and not any(root in path.parents for path in keep):
            root.rmdir()


def _refuse_path_collisions(desired: dict) -> None:
    """Refuse the round when a wanted file would sit below another wanted file (``{path: config}``).

    A global configuration ``old`` is ``http/old.conf`` and the configuration ``policy`` of a service named ``old.conf`` is
    ``http/old.conf/policy.conf``: one path is the other's parent, and writing one destroys the other. Nothing was written or removed yet.
    """
    for path, config in desired.items():
        for parent in path.parents:
            if parent in desired:
                other = desired[parent]
                _refuse(
                    "Not pushing: two custom configurations collide on disk, "
                    f"{_describe_config(other)} is the file {parent} and {_describe_config(config)} would have to live inside it. "
                    "Nothing was written, sent or removed; rename one of them"
                )


def _describe_config(config: dict) -> str:
    service = config.get("service_id")
    return f"{config.get('type')!r} configuration {config.get('name')!r}" + (f" of service {service!r}" if service else "")


def _shares_folder_with_instance() -> bool:
    """All-in-one and Linux: an instance reads this very folder and a push swaps its entries, so what is sent has to be what is on disk.

    Told by the instance's own Lua code, which the worker image does not hold.
    """
    return BUNKERWEB_PATH.joinpath("lua").is_dir()


def _denied_entry(path: str) -> bool:
    """Whether this user may not read the file `path`, or not list and enter the folder. Any other failure is raised."""
    # `os.path` and `os`, as in `_repair`: before Python 3.14 the `Path` checks raise below a folder that cannot be entered.
    if islink(path):  # noqa: FURB146
        return False
    try:
        if S_ISDIR(stat(path).st_mode):  # noqa: FURB155
            stat(join(path, "."))
            with scandir(path):
                return False
        os_close(os_open(path, O_RDONLY | O_NONBLOCK))
    except OSError as e:
        if e.errno not in _DENIED:
            raise
        return True
    return False


def _unreadable(folder: str, names: list) -> list:
    """`copytree`'s ignore: what `_denied_entry` refuses. An I/O error is not one: leaving that entry out would delete it on the instances."""
    return [name for name in names if _denied_entry(join(folder, name))]


def _unsendable_entries(root: Path) -> list:
    """What an instance of this host cannot be sent back as it is: what this user may not read, and the folders their owner may not
    write (a copy of one could not be removed after the run). The instance's own rescue and staging trees are left as they were."""
    found = []
    for folder, folders, files in walk(root):
        folders[:] = [name for name in folders if not name.startswith(".bw-")]
        blocked = _unreadable(folder, folders + files)
        folders[:] = [name for name in folders if name not in blocked]
        found.extend(Path(folder, name) for name in blocked)
        found.extend(Path(folder, name) for name in folders if not Path(folder, name).lstat().st_mode & S_IWUSR)
    return sorted(found)


def _repair(path: Path, error: Optional[OSError] = None) -> str:
    """What to repair for a `path` this job could not read, write or remove, its owner, and the command.

    The entry to repair is the first folder on the way to `path` that this job may not use, else `path` itself (its folder when it is not there).
    """
    root = next((root for root in (CUSTOM_CONFIGS_PATH, CONFIRMED_SET_PATH.parent) if root in path.parents), path.parent)
    folders = [folder for folder in reversed(path.parents) if folder == root or root in folder.parents]
    blocker = path if exists(path) else path.parent  # noqa: FURB141
    for folder in folders:
        if isdir(folder) and not access(folder, R_OK | W_OK | X_OK):  # noqa: FURB146
            blocker = folder
            break
    if error is not None and error.errno == EROFS:
        return f"{blocker} is on a read-only file system: mount it read-write"
    try:
        info = blocker.stat()
        owner = f"belongs to uid {info.st_uid}, gid {info.st_gid}, mode {S_IMODE(info.st_mode):04o}"
    except OSError:
        owner = "cannot be examined"
    # The images link the root of the custom configs to the data volume: the trailing slash makes `-R` follow it.
    target = quote(f"{blocker}/" if blocker == CUSTOM_CONFIGS_PATH else str(blocker))
    return (
        f"{blocker} {owner}, and this job runs as uid {geteuid()}, gid {getegid()}; as root where the worker runs: "
        f"chown -R {geteuid()}:{getegid()} {target} && chmod -R u+rwX {target}"
    )


def _config_names(paths) -> str:
    names = ", ".join(path.relative_to(CUSTOM_CONFIGS_PATH).as_posix() for path in sorted(paths)[:5])
    return names + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")


def _report_denied(denied: dict) -> None:
    """Name what could not be written or removed, its owner and the command that repairs it, in the log and, through `_UNWRITTEN`, on the job row."""
    repairs = {}
    for path, error in denied.items():
        # A copy that could not be kept aside fails on the state folder, not on the configuration.
        failed = Path(error.filename) if error.filename and CONFIRMED_SET_PATH.parent in Path(error.filename).parents else path
        repairs.setdefault(_repair(failed, error), []).append(path)
    for repair, paths in repairs.items():
        line = f"custom configuration{'s' if len(paths) > 1 else ''} {_config_names(paths)} ({repair})"
        LOGGER.error(f"Could not write or remove {line}. What is on disk there stays, the other configurations are written and everything is pushed")
        _UNWRITTEN.append(line)


def _keep_replaced(wanted: dict, parked: set, previous: Optional[dict], held: dict) -> Tuple[Optional[Path], list]:
    """Keep the files about to be overwritten or removed that hold neither what the last projection recorded nor what is about
    to be written, under `replaced-configs/<time>/`. Returns that folder (None when there is nothing to keep) and the
    ``(file, target)`` pairs that could be neither linked nor copied: the caller moves them where it would have removed them.
    A file this user may neither keep aside nor move is noted in `held` (``{file: error}``): the caller leaves it as it is."""
    folder = CONFIRMED_SET_PATH.parent.joinpath("replaced-configs")
    run = folder.joinpath(datetime.now().strftime("%Y%m%dT%H%M%S%f"))
    kept, moves = [], []
    try:
        found = {path for sub in CUSTOM_CONFIGS_PATH.iterdir() if sub.is_dir() and not sub.is_symlink() for path in sub.rglob("*")}
        for file in sorted((found | wanted.keys()) - parked):
            try:
                if not file.is_symlink():
                    if not file.exists() or file.is_dir():
                        continue
                    if file.is_file():
                        with suppress(OSError):  # unreadable: keep it
                            if (file in wanted and holds_config(file.read_bytes(), wanted[file]["data"] or b"")) or is_as_written(
                                CUSTOM_CONFIGS_PATH, file, previous
                            ):
                                continue
                name = file.relative_to(CUSTOM_CONFIGS_PATH)
                target = run / name
                target.parent.mkdir(parents=True, exist_ok=True)
                folder.chmod(0o750)
                with suppress(FileNotFoundError):
                    # A link or a copy leaves the folder as it is until the write. A file that allows neither is another user's unreadable one.
                    try:
                        os_link(file, target, follow_symlinks=False)
                    except OSError:
                        try:
                            copy2(file, target, follow_symlinks=False)
                        except OSError:
                            # Also below a folder that a wanted file replaces: the write comes before the move.
                            # A move the folder would refuse is not planned either: each retry would leave an empty copy that pushes out a real one.
                            if file in wanted or not wanted.keys().isdisjoint(file.parents) or not access(file.parent, W_OK | X_OK):
                                raise
                            moves.append((file, target))
                    kept.append(name.as_posix())
            except OSError as e:
                if e.errno not in _DENIED:
                    raise
                held[file] = e
    except Exception as e:
        LOGGER.error(f"Failed to keep a copy of a custom configuration file in {run}: {e}")
        _refuse(
            "Not pushing: a custom configuration file that is about to be replaced or removed could not be kept aside. "
            f"Nothing was written or sent; the next dispatch pushes again ({instance_state.row_cause(e)})"
        )
    if not kept:
        rmtree(run, ignore_errors=True)
        return None, moves
    more = f" and {len(kept) - 10} more ({len(kept)} files)" if len(kept) > 10 else ""
    LOGGER.warning(f"Files of {CUSTOM_CONFIGS_PATH} that the database replaces or removes are kept in {run}: {', '.join(kept[:10])}{more}")
    return run, moves


def _completed_copy(wanted: dict) -> TemporaryDirectory:
    """A copy of the custom configs folder that holds the database version of every wanted file (``{path below it: content}``),
    whether this job could not write it (missing or stale on disk) or read it. The render looks for the files in this copy and
    the capture sends it, so an instance includes what it receives. The copy is in `_OUTGOING_FOLDER` of the returned folder.

    Folders are made usable by their owner: without it they can be neither filled, nor removed after the run, nor replaced
    by the next push on the instance.
    """
    copy = TemporaryDirectory(prefix="bw-custom-configs-")
    root = Path(copy.name, _OUTGOING_FOLDER)
    copytree(CUSTOM_CONFIGS_PATH, root, symlinks=True, ignore=_unreadable)
    for folder, _, _ in walk(root):
        Path(folder).chmod(Path(folder).stat().st_mode | S_IRWXU)
    for relative, data in wanted.items():
        target = root / relative
        # A real folder takes the place of a linked one: nothing is written through a link. From the top, or a lower one is looked up through it.
        for parent in reversed(target.parents):
            if root in parent.parents and parent.is_symlink():
                parent.unlink()
        if target.is_dir() and not target.is_symlink():
            rmtree(target)
        else:
            target.unlink(missing_ok=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(custom_config_file_data(data))
        target.chmod(0o640)
    return copy


def _materialize_custom_configs(db: Database) -> bool:
    global _OUTGOING
    _OUTGOING = None
    LOGGER.info("Materializing custom configs from DB ...")
    CUSTOM_CONFIGS_PATH.mkdir(parents=True, exist_ok=True)
    for sub in CUSTOM_CONFIGS_DIRS:
        try:
            CUSTOM_CONFIGS_PATH.joinpath(sub).mkdir(parents=True, exist_ok=True)
        except OSError as e:
            if e.errno not in _DENIED:  # what is wanted there is named when its write fails
                raise

    # Read before the wipe, same reason as the scheduler's `generate_custom_configs`: the drift
    # report needs the on-disk half and the database half at the same time. On the split
    # Docker/Kubernetes layout this folder lives inside the worker container and nobody edits it,
    # but all-in-one (supervisord, one container) and Linux (two systemd units, one host) share it
    # with the scheduler -- and this wipe runs before every push, whereas the scheduler only
    # rescans the folder on boot and on SIGHUP.
    configs = db.get_custom_configs()

    # Measured against the manifest the last projection left behind, not against the current rows:
    # the rows move on their own and a folder that has not caught up is a pending update, not an
    # operator edit. Both writers share the manifest on all-in-one and Linux, where they share the
    # folder, which is exactly right -- whichever wrote it last is the one whose output is on disk.
    policy = get_drift_policy(_drift_policy_value(db))
    previous = read_projection()
    drifts = log_drift(LOGGER, CUSTOM_CONFIGS_PATH, configs, policy, previous)
    if drifts and policy == "refuse":
        # False, and the caller must not acknowledge on it: NOTHING was materialized here, not
        # just the drifted file, so a custom config the operator added elsewhere is still owed to
        # the instances. Acknowledging would clear `custom_configs_changed` with nothing left to
        # re-raise it, and the change would be lost until an unrelated one happened along -- the
        # exact failure `may_acknowledge_without_pushing` above exists to describe.
        log_refusal(LOGGER, CUSTOM_CONFIGS_PATH, drifts)
        return False

    # Write first, remove after: a file of the folder is replaced atomically or left as it was, and nothing is removed
    # until every replacement is in place. On Linux and all-in-one this folder is also the scheduler's source folder
    # (the next scan reads it as the whole truth), so a manual file removed here and not rewritten costs its row.
    # An empty manual config is still a file (it came from an empty `.conf`), where an empty scheduler config is not.
    desired_perms = S_IRUSR | S_IWUSR | S_IRGRP  # 0o640
    wanted = {}
    for cc in configs:
        if cc.get("is_draft") or not (cc.get("data") or cc.get("method") == "manual"):
            continue
        wanted[custom_config_path(CUSTOM_CONFIGS_PATH, cc)] = cc
    _refuse_path_collisions(wanted)
    # An operator's file with a dot in its name is not in the database and stays.
    parked = parked_files(CUSTOM_CONFIGS_PATH, configs, previous)
    desired = set(wanted) | parked
    held = {}
    aside, moves = _keep_replaced(wanted, parked, previous, held)
    denied = held.copy()
    for tmp_path, cc in wanted.items():
        # What could not be kept aside is not overwritten, at this path or below a folder the file would replace.
        if any(path == tmp_path or tmp_path in path.parents for path in held):
            continue
        try:
            tmp_path.parent.mkdir(parents=True, exist_ok=True)
            if tmp_path.is_dir() and not tmp_path.is_symlink():
                # A folder where a file goes. The collision check above guarantees nothing wanted is inside it, and what is left is
                # what the cleanup below would remove anyway, so it goes now to make room for the file.
                _remove_tree_except(tmp_path, desired)
            _write_atomic(tmp_path, custom_config_file_data(cc["data"] or b""))
            if tmp_path.stat().st_mode & 0o777 != desired_perms:
                tmp_path.chmod(desired_perms)
        except Exception as e:
            permission = isinstance(e, OSError) and e.errno in _DENIED
            if permission and is_projected(tmp_path, cc["data"] or b""):
                continue
            LOGGER.error(f"Failed to materialize custom config {cc.get('name')!r}: {e}")
            if permission:
                denied[tmp_path] = e
                continue
            # A refusal like the other ones of this run: nothing was sent, nothing was removed, and the next dispatch tries again.
            _refuse(
                "Not pushing: a custom configuration could not be written, and publishing a folder that is not complete would "
                f"drop the operator's files. Nothing was sent or removed; the next dispatch pushes again ({instance_state.row_cause(e)})"
            )

    try:
        for file, target in moves:
            try:
                file.rename(target)
            except OSError as e:
                if e.errno not in _DENIED:
                    raise
                denied[file] = e
        # What could not be written, kept aside or moved is not removed either.
        keep = desired | set(denied)
        for sub_dir in CUSTOM_CONFIGS_PATH.iterdir():
            if sub_dir.is_dir() and not sub_dir.is_symlink():
                try:
                    entries = list(sub_dir.iterdir())
                except OSError as e:
                    if e.errno not in _DENIED:
                        raise
                    denied[sub_dir] = e
                    continue
                for entry in entries:
                    _remove_tree_except(entry, keep, denied)
    except Exception as e:
        LOGGER.error(f"Failed to remove a withdrawn custom configuration: {e}")
        # Before the projection is recorded and before anything is sent: a file that stays is still loaded by NGINX.
        _refuse(
            "Not pushing: a withdrawn custom configuration could not be removed from the folder, and publishing it would keep it loaded. "
            f"Nothing was sent; the next dispatch pushes again ({instance_state.row_cause(e)})"
        )

    # After the write, never before: the manifest must describe what is actually on disk.
    write_projection(CUSTOM_CONFIGS_PATH, skip=parked, held=held, configs=configs)
    # Only after a complete round: a round that is refused and tried again prunes nothing.
    if aside:
        for old in sorted(aside.parent.iterdir())[:-5]:
            rmtree(old, ignore_errors=True)
    _report_denied(denied)
    blocked = []
    try:
        if _shares_folder_with_instance():
            blocked = _unsendable_entries(CUSTOM_CONFIGS_PATH)
        else:
            _OUTGOING = _completed_copy({path.relative_to(CUSTOM_CONFIGS_PATH): cc["data"] or b"" for path, cc in wanted.items()})
    except OSError as e:
        LOGGER.error(f"Failed to read or copy the custom configurations: {e}")
        _refuse(
            "Not pushing: the custom configurations could not be read or copied. "
            f"Nothing was sent; the next dispatch pushes again ({instance_state.row_cause(e)})"
        )
    if blocked:
        _refuse(
            f"Not pushing: {_config_names(blocked)} cannot be read or copied, and an instance of this host reads the same folder, so a push "
            f"without it would delete it ({_repair(blocked[0])}). Nothing was sent; the next dispatch pushes again"
        )
    return True


# Where a plugin is extracted before it takes its place, inside the plugin folder (same filesystem). One level too deep for the `*/plugin.json` scans.
PLUGIN_STAGING_PREFIX = ".bw-staging-"


def _plugin_digest(directory: Path) -> Optional[str]:
    """What a plugin directory holds (names and contents, Python's own caches aside). None when it cannot be read."""
    digest = sha256()
    try:
        for path in sorted(directory.rglob("*")):
            if "__pycache__" not in path.relative_to(directory).parts and path.is_file():
                digest.update(path.relative_to(directory).as_posix().encode() + b"\0" + sha256(path.read_bytes()).digest())
    except OSError:
        return None
    return digest.hexdigest()


def _plugin_root(plugin: dict) -> Optional[str]:
    """The directory name inside the stored archive: the plugin id, or the name of the folder a manual plugin was added from. None when unreadable."""
    try:
        with tar_open(fileobj=BytesIO(plugin["data"]), mode="r:gz") as tar:
            roots = {Path(name).parts[0] for name in tar.getnames() if Path(name).parts}
    except BaseException:
        return None
    root = plugin["id"] if plugin["id"] in roots else next(iter(roots)) if len(roots) == 1 else ""
    # One plain name: it is joined to the plugin folder.
    return root if root != ".." and Path(root).name == root and root else None


def _put_plugin_aside(directory: Path, label: str) -> Path:
    """Move a directory that holds something this job did not write out of the plugin folder; the last five copies of each are kept."""
    folder = CONFIRMED_SET_PATH.parent.joinpath("replaced-plugins", label, directory.name)
    folder.mkdir(parents=True, exist_ok=True)
    aside = folder.joinpath(datetime.now().strftime("%Y%m%dT%H%M%S%f"))
    move(directory.as_posix(), aside.as_posix())
    for old in sorted(folder.iterdir())[:-5]:
        rmtree(old, ignore_errors=True)
    return aside


def _make_plugin_executable(plugin_dir: Path) -> None:
    desired_exec = S_IRUSR | S_IWUSR | S_IXUSR | S_IRGRP | S_IXGRP  # 0o750
    for subdir, pattern in (("jobs", "*"), ("bwcli", "*"), ("ui", "*.py")):
        sub = plugin_dir.joinpath(subdir)
        if not sub.is_dir():
            continue
        for executable in sub.rglob(pattern):
            if executable.is_file() and executable.stat().st_mode & 0o777 != desired_exec:
                executable.chmod(desired_exec)


def _materialize_plugins(db: Database, target: Path, *, pro: bool) -> None:
    """Write the plugins the database stores into `target`.

    On all-in-one and Linux the scheduler shares this folder and keeps manual plugins the database does not hold (invalid, copied in
    after its start, save failed). So a directory is removed only when this job wrote it (the manifest) or the database has a row
    of that name, and one that is replaced or removed while holding something this job did not write is moved aside, never deleted.
    """
    label = "pro" if pro else "external"
    LOGGER.info(f"Materializing {label} plugins from DB ...")
    target.mkdir(parents=True, exist_ok=True)

    rows = db.get_plugins(_type="pro" if pro else "external", with_data=True)
    # A row without an archive is a plugin whose uninstall is pending (its template is still named by a USE_TEMPLATE, or a
    # PRO licence lapsed): its files are no longer shipped, so its directory goes, as that of a disabled one.
    plugins = [p for p in rows if p.get("data") and p.get("enabled", True)]
    roots = {p["id"]: _plugin_root(p) for p in rows if p.get("data")}
    keep_names = {roots[p["id"]] or p["id"] for p in plugins}
    known_names = {p["id"] for p in rows} | {root for root in roots.values() if root}
    claims = {}
    for p in plugins:
        claims.setdefault(roots[p["id"]] or p["id"], []).append(p["id"])
    # Still shipped, but not written this time (unreadable archive, or a directory name two plugins claim): the previous version stays.
    held_back = {p["id"] for p in plugins if roots[p["id"]] is None or len(claims[roots[p["id"]]]) > 1}

    # What this job wrote, by directory name: the plugin it belongs to and the digest of what it left there.
    state_path = CONFIRMED_SET_PATH.parent
    manifest = state_path.joinpath(f"{label}-plugins-projection.json")
    try:
        written = {name: {"id": entry["id"], "digest": entry["digest"]} for name, entry in loads(manifest.read_bytes()).items()}
    except (OSError, AttributeError, KeyError, TypeError, ValueError):
        written = {}
    record = {}

    unknown = []
    for entry in list(target.iterdir()):
        if entry.name in keep_names:
            continue
        staged = entry.name.startswith(PLUGIN_STAGING_PREFIX)
        ours = written.get(entry.name)
        if ours and ours["id"] in held_back:
            record[entry.name] = ours
            continue
        if not staged and entry.is_dir() and entry.name not in known_names and not ours:
            unknown.append(entry.name)
            continue
        try:
            if not entry.is_dir() or entry.is_symlink():
                entry.unlink(missing_ok=True)
            elif staged or (ours and _plugin_digest(entry) == ours["digest"]):
                rmtree(entry)
            else:
                LOGGER.warning(f"Removing {entry}, no longer an enabled {label} plugin; it held other files, moved to {_put_plugin_aside(entry, label)}")
        except OSError as e:
            LOGGER.error(f"Failed to remove {entry}, still sent to the instances: {e}")
            _UNWRITTEN.append(f"{label} plugin {entry.name} (removal)")
            if ours:
                record[entry.name] = ours
    if unknown:
        LOGGER.warning(
            f"Keeping {', '.join(sorted(unknown))} in {target}: the database holds no {label} plugin of that name and this worker did not write it. "
            "It is still sent to the instances; remove it by hand if it is obsolete"
        )

    for plugin in plugins:
        plugin_id = plugin["id"]
        name = roots[plugin_id] or plugin_id
        destination = target.joinpath(name)
        staging = None
        try:
            if len(claims[name]) > 1:
                # The directory stays as it is: writing one would silently drop the other.
                raise ValueError(f"the plugins {', '.join(claims[name])} are all stored under the directory {name}, rename the directory of all but one")
            staging = Path(mkdtemp(prefix=PLUGIN_STAGING_PREFIX, dir=target))
            with tar_open(fileobj=BytesIO(plugin["data"]), mode="r:gz") as tar:
                safe_tar_extractall(tar, staging, links="contained")
            fresh = staging.joinpath(name)
            if not fresh.is_dir():
                raise ValueError("the archive does not hold one plugin directory")
            _make_plugin_executable(fresh)
            digest = _plugin_digest(fresh) or ""
            present = destination.exists() or destination.is_symlink()
            current = _plugin_digest(destination) if present and destination.is_dir() else None
            if digest and current == digest:
                _make_plugin_executable(destination)  # unchanged: the directory stays as it is
            else:
                previous = None
                if present:
                    if current is None or name not in written or current != written[name]["digest"]:
                        previous = _put_plugin_aside(destination, label)
                        LOGGER.warning(f"Replacing {destination} with the stored plugin; it held other files, moved to {previous}")
                    else:
                        previous = staging.joinpath(".previous")
                        move(destination.as_posix(), previous.as_posix())
                try:
                    fresh.rename(destination)
                except OSError:
                    if previous is not None:
                        move(previous.as_posix(), destination.as_posix())
                    raise
            record[name] = {"id": plugin_id, "digest": digest}
        except BaseException as e:
            LOGGER.error(f"Failed to extract {label} plugin {plugin_id!r}: {e}")
            _UNWRITTEN.append(f"{label} plugin {plugin_id}")
            if name in written:
                record[name] = written[name]
        finally:
            if staging is not None:
                rmtree(staging, ignore_errors=True)

    try:
        state_path.mkdir(parents=True, exist_ok=True)
        temporary = manifest.with_name(f"{manifest.name}.tmp")
        temporary.write_text(dumps(record), encoding="utf-8")
        temporary.replace(manifest)
    except OSError as e:
        LOGGER.warning(f"Could not record the {label} plugins written here, an uninstalled one may stay on disk: {e}")


def _purge_retired_caches(db: Database) -> None:
    """Drop the cache rows and files left behind by PREVIOUS versions.

    The two failure modes are deliberately NOT treated the same.

    A ROW that will not delete is a non-event, so it only warns. `_materialize_caches` skips every
    RETIRED_CACHE_ROWS entry, so a surviving row never reaches disk and never reaches an instance.
    This used to raise, and it cost the fleet its configuration once: a single transient
    `(1146, "Table 'db.bw_jobs_cache' doesn't exist")` on a freshly forked Celery child came out of
    here, and since this runs before any instance is contacted, every instance carried on serving
    the previous configuration -- to protect a row whose only cost is disk. Note this does NOT make
    the push survive a structurally missing `bw_jobs_cache`: `_materialize_caches` reads that same
    table a few lines below and that read is load-bearing.

    A FILE that will not delete stays fatal, and that is the point of the asymmetry. The retired
    entries include `api-server-cert.key` and `default-server-cert.key`, and whatever is still
    under CACHE_PATH after this point gets copied into the confirmed set (`_remember_confirmed_set`)
    and pushed to every instance (`_push_captured`). Aborting beats redistributing retired private keys,
    so no exception is caught below.

    The same goes for a plugin directory of the live cache that is a link: the unlink below would follow it, and a retired key behind it would stay and
    be copied into the capture and the recovery states. The run stops before anything is deleted. The root `CACHE_PATH` itself may be a link (the
    images link it to the data volume) and stays trusted.
    """
    linked = sorted(plugin_id for plugin_id in {plugin_id for plugin_id, _ in RETIRED_CACHE_PATHS} if CACHE_PATH.joinpath(plugin_id).is_symlink())
    if linked:
        # A deliberate refusal, ended by the handler of the main flow with one line and no traceback (`CacheLinkError`).
        raise instance_state.CacheLinkError(
            f"{', '.join(str(CACHE_PATH.joinpath(plugin_id)) for plugin_id in linked)} {'is a symlink' if len(linked) == 1 else 'are symlinks'}, and a retired "
            "private key behind it would be captured and pushed to every instance. Replace the link with a real directory, or remove it"
        )
    errors = []
    for job_name, file_name in RETIRED_CACHE_ROWS:
        error = db.delete_job_cache(file_name, job_name=job_name, allow_sensitive=True)
        if error:
            errors.append(f"{job_name}/{file_name}: {error}")

    # Every instance's recovery state holds a copy of the cache that a restore would ship back to it. Each state holds files of its own (no inode is
    # shared with the capture or with another state), so each name is removed from each state.
    # `instances/` also holds regular files (`<key>.stale`, the marker of a state that must not be restored): only a directory has a cache.
    # A link as a state, as its `cache` or as a plugin directory in it is no state of ours (`instance_state._is_whole`): an unlink through it
    # would delete a file elsewhere. The live cache's plugin directories were checked above; its root may be a link to the data volume in the images.
    sets = CONFIRMED_SET_PATH.joinpath("instances")
    state_caches = [state.joinpath("cache") for state in sets.iterdir() if state.is_dir() and not state.is_symlink()] if sets.is_dir() else []
    for cache_root in (CACHE_PATH, *(cache for cache in state_caches if not cache.is_symlink())):
        for plugin_id, file_name in RETIRED_CACHE_PATHS:
            plugin_dir = cache_root.joinpath(plugin_id)
            if cache_root is not CACHE_PATH and plugin_dir.is_symlink():
                continue
            plugin_dir.joinpath(file_name).unlink(missing_ok=True)

    if errors:
        LOGGER.warning(f"Could not purge some retired cache rows from the database: {'; '.join(errors)}")


def _cache_row_usable(cache: dict) -> bool:
    plugin_id = cache.get("plugin_id")
    file_name = cache.get("file_name") or ""
    if not plugin_id or not file_name:
        return False
    return (cache.get("job_name"), file_name) not in RETIRED_CACHE_ROWS and (plugin_id, file_name) not in RETIRED_CACHE_PATHS


def _is_letsencrypt_tree(cache: dict) -> bool:
    return cache.get("plugin_id") == "letsencrypt" and (cache.get("file_name") or "").endswith(".tgz")


def _materialize_cache_row(cache: dict, manifest: bytes = None) -> None:
    """Write one job-cache row to disk. The caller holds the locks (see `_materialize_caches`).

    A directory is extracted beside its target and swapped in (`restore_directory`), so a failure keeps the previous one.
    `manifest` is the CRS `crs-plugins.json`, published in the same transaction as the directory it describes.
    """
    plugin_id = cache["plugin_id"]
    file_name = cache["file_name"]
    plugin_path = CACHE_PATH.joinpath(plugin_id)
    service_id = cache.get("service_id") or ""
    desired_perms = S_IRUSR | S_IWUSR | S_IRGRP  # 0o640
    try:
        if file_name.endswith(".tgz"):
            extract_path = plugin_path.joinpath(service_id, file_name).parent
            if file_name.startswith("folder:"):
                extract_path = checked_folder_target(file_name)
            if plugin_id == "letsencrypt":
                with tar_open(fileobj=BytesIO(cache["data"]), mode="r:gz") as tar:
                    names = [member.name.replace("\\", "/") for member in tar.getmembers()]
                if not any(name.endswith("fullchain.pem") and "/live/" in ("/" + name) for name in names):
                    # Empty/skeleton LE row: never wipe a possibly-good on-disk tree
                    # (certbot may be mid-issuance or already delivered a real cert).
                    LOGGER.warning("Skipping rebuild of Let's Encrypt cache tree: DB row contains no live/*/fullchain.pem (empty/skeleton row)")
                    return
            if manifest is None:
                restore_directory(extract_path, cache["data"])
            else:
                restore_directory(extract_path, cache["data"], plugin_path.joinpath("crs-plugins.json"), manifest)
            # The staging directory is private (0700); what is published has the mode of the rest of the cache.
            extract_path.chmod(S_IRUSR | S_IWUSR | S_IXUSR | S_IRGRP | S_IXGRP)
            return
        cache_path = checked_cache_path(plugin_path, service_id, file_name)
        _write_atomic(cache_path, cache["data"])
        if cache_path.stat().st_mode & 0o777 != desired_perms:
            cache_path.chmod(desired_perms)
    except BaseException as e:
        LOGGER.error(f"Failed to materialize cache {file_name!r}: {e}")
        _UNWRITTEN.append(f"cache file {'/'.join(filter(None, (plugin_id, service_id, file_name)))}")


def _materialize_caches(db: Database) -> bool:
    """Rewrite the job-cache tree from the DB. False when the publication lock could not be taken.

    `Job.cache_file` writes the disk copy and then the DB row under `cache_publication_lock`. Reading
    the rows and writing them out under the same lock makes a job's write either wholly before the
    read (the read sees it) or wholly after the write-out (it lands on top); without it a stale blob
    overwrote a fresh certificate on disk, and the disk is what gets pushed (BW-214).

    The Let's Encrypt trees are rebuilt in a second pass, `le_cache_write_lock` THEN
    `cache_publication_lock`, the order `certbot-new.py` and `certbot-renew.py` take them in: taking
    the LE lock while holding the publication lock would deadlock against them. The row is re-read
    inside the locks so the rebuild cannot restore a stale archive either.

    A `CachePublicationLockError` (600 s wait) leaves the cache untouched and returns False: the
    caller must not acknowledge the changes, so the next run redoes it.
    """
    LOGGER.info("Materializing job caches from DB ...")
    CACHE_PATH.mkdir(parents=True, exist_ok=True)

    has_letsencrypt_tree = False
    try:
        with cache_publication_lock(LOGGER):
            rows = [cache for cache in db.get_jobs_cache_files() if _cache_row_usable(cache)]
            # The rendered ModSecurity configuration is the intersection of the CRS manifest and its directory: both or neither.
            crs_directory = CACHE_PATH.joinpath("modsecurity", "crs", "plugins")
            crs_archive = f"folder:{crs_directory}.tgz"
            crs = {
                row["file_name"]: row
                for row in rows
                if row["plugin_id"] == "modsecurity" and row.get("job_name") == "download-crs-plugins" and row["file_name"] in ("crs-plugins.json", crs_archive)
            }
            if crs:
                try:
                    recover_directory(crs_directory)
                    if len(crs) != 2:
                        raise ValueError("Incomplete CRS plugin cache pair; keeping the existing directory and manifest")
                except BaseException as e:
                    LOGGER.error(f"Failed to materialize the CRS plugins: {e}")
                    _UNWRITTEN.append("the CRS plugins")
                    rows = [row for row in rows if row not in crs.values()]
                    crs = {}
            for cache in rows:
                if _is_letsencrypt_tree(cache):
                    has_letsencrypt_tree = True
                    continue
                if crs and cache is crs["crs-plugins.json"]:
                    continue  # published with its directory
                _materialize_cache_row(cache, crs["crs-plugins.json"]["data"] if crs and cache is crs[crs_archive] else None)

        if has_letsencrypt_tree:
            # Serialize the LE-tree rebuild against certbot-new's direct /cache push.
            with le_cache_write_lock() if le_cache_write_lock is not None else nullcontext(), cache_publication_lock(LOGGER):
                for cache in db.get_jobs_cache_files(plugin_id="letsencrypt"):
                    if _cache_row_usable(cache) and _is_letsencrypt_tree(cache):
                        _materialize_cache_row(cache)
    except CachePublicationLockError:
        return False
    return True


def _render_nginx_configs(output_path: Path = CONFIG_PATH) -> bool:
    cmd_env = {
        "PATH": getenv("PATH", ""),
        "PYTHONPATH": getenv("PYTHONPATH", ""),
        "LOG_LEVEL": getenv("LOG_LEVEL", ""),
        "DATABASE_URI": getenv("DATABASE_URI", ""),
    }
    # The logging variables have to travel with it, same reason as `build_cmd_env` in the
    # scheduler: without them gen/main.py falls back to LOG_TYPES=stderr, so on Linux every
    # rendering error lands in journald while the log file only keeps the one-line summary.
    # Forwarded only when set: an empty CUSTOM_LOG_LEVEL is an override that hides LOG_LEVEL, not "unset" (as `build_cmd_env` in the scheduler).
    for key in ("TZ", "CUSTOM_LOG_LEVEL", "LOG_TYPES", "LOG_FILE_PATH", "LOG_SYSLOG_ADDRESS", "LOG_SYSLOG_TAG", "DATABASE_LOG_LEVEL"):
        value = getenv(key)
        if value:
            cmd_env[key] = value

    if _OUTGOING is not None:  # the includes follow what is sent, not what this folder holds
        cmd_env["CUSTOM_CONFIGS_RENDER_PATH"] = join(_OUTGOING.name, _OUTGOING_FOLDER)

    LOGGER.info("Rendering NGINX configs via gen/main.py ...")
    proc = subprocess_run(
        [
            sys_executable,  # the bundled modules are built for this Python, not for whatever `python3` is
            BUNKERWEB_PATH.joinpath("gen", "main.py").as_posix(),
            "--settings",
            BUNKERWEB_PATH.joinpath("settings.json").as_posix(),
            "--templates",
            BUNKERWEB_PATH.joinpath("confs").as_posix(),
            "--output",
            output_path.as_posix(),
        ],
        stdin=DEVNULL,
        stderr=STDOUT,
        check=False,
        env=cmd_env,
    )
    if proc.returncode != 0:
        LOGGER.error("gen/main.py failed; configs not rendered")
        return False
    return True


def _build_api_caller(instances, *, hostnames=None) -> ApiCaller:
    token = getenv("API_TOKEN") or None
    apis = []
    for inst in instances:
        if hostnames is not None and inst.get("hostname") not in hostnames:
            continue
        # Per-instance credential wins; fall back to the global API token when unset.
        api = API.try_from_instance(inst, token=inst.get("credential") or token, logger=LOGGER)
        if api is None:
            continue  # a row with an unusable port, logged: the healthy instances still get the push
        apis.append(api)
    caller = ApiCaller(apis)
    # Once the run owns a publication, its uploads and reloads are named for the instances (`ApiCaller.publication`).
    caller.publication = _PUBLICATION_OWNER
    return caller


def _sent(api_caller: ApiCaller, result) -> bool:
    """The verdict of a `send_files` made with `response=IGNORE_FAIL_SENDING_CONFIG`; with the setting on, a failed send also records which instances it did not reach (`_UNREACHED`)."""
    if not IGNORE_FAIL_SENDING_CONFIG:
        return bool(result)
    sent, answers = result
    if not sent:
        answers = answers or {}
        missed = {
            host
            for host in (_host_of(api) for api in api_caller.apis)
            if not (isinstance(answers.get(host), dict) and answers[host].get("status") == "success")
        }
        # A send that failed with every answer a success is not explained by any instance: it stays a failure of the whole push.
        _UNREACHED.update(missed or {None})
    return bool(sent)


def _push_one_kind(api_caller: ApiCaller, src: Path, endpoint: str, capture_to: Path | None = None) -> bool:
    """Ship one directory. With `capture_to`, the directory is first copied there and the copy is what is sent (through the open capture it is in, when there is one)."""
    if not src.exists():
        LOGGER.warning(f"Skipping push of {src} → {endpoint}: source does not exist")
        return True
    LOGGER.info(f"Pushing {src} → {endpoint} ({len(api_caller.apis)} instance(s)) ...")
    guard = {"before_send": _BEFORE_SEND} if _BEFORE_SEND else {}
    # A directory a restore or a capture opened and checked once is archived through that open directory: `send_files` would resolve its path again, and a path can
    # name something else by now. Nothing is passed for a plain path, so every other push is the call it always was.
    if endpoint != "/cache":
        source = _captured_source(src, capture_to)
        return _sent(
            api_caller,
            api_caller.send_files(
                source.as_posix(),
                endpoint,
                timeout=INSTANCE_PUSH_TIMEOUT,
                response=IGNORE_FAIL_SENDING_CONFIG,
                **guard,
                **instance_state.archive_kwargs(source),
            ),
        )
    # A co-located instance (all-in-one, Linux) swaps THIS host's /var/cache/bunkerweb, so a job's
    # `cache_file` landing between the tar and the swap is deleted: see `jobs.cache_publication_lock`. The capture is taken
    # and sent under the SAME hold of that lock: what was captured is what the instance receives and what it swapped in.
    # Whatever the database says is a whole set, made whole BEFORE the cache is copied, in this same hold: a process killed inside `Job.cache_files` or `Job.del_caches`
    # leaves part of a set on disk and the kernel released its lock, so no earlier step can be relied on (a job start is not enough, this push starts no job).
    from ApiCaller import folder_push_timeout  # type: ignore  # noqa: PLC0415

    timeout = folder_push_timeout(INSTANCE_PUSH_TIMEOUT[1], _service_count())  # the budget a worker round gives the same upload
    try:
        with cache_publication_lock(LOGGER):
            if db is not None:
                from jobs import repair_interrupted_sets  # type: ignore  # noqa: PLC0415

                repair_interrupted_sets(db, LOGGER)
            source = _captured_source(src, capture_to)
            return _sent(
                api_caller,
                api_caller.send_files(
                    source.as_posix(),
                    endpoint,
                    timeout=timeout,
                    response=IGNORE_FAIL_SENDING_CONFIG,
                    skip=instance_state.is_internal_cache_name,
                    **guard,
                    **instance_state.archive_kwargs(source),
                ),
            )
    except CachePublicationLockError:  # also a set that could not be made whole (`CacheRepairError`): nothing is copied, nothing is sent
        _UNREACHED.add(None)
        return False


def _captured_source(src: Path, capture_to: Path | None):
    """What is sent: `src` itself, or, when the run captures, the copy of it just made.

    When the capture is open (`_open_capture`) the copy is taken from it as soon as it is complete: the directory that comes back is the one that was copied into, opened
    without following a link and archived through its descriptor, whatever `capture_to` names by the time the bytes are read.
    """
    if capture_to is None:
        return src
    _capture_kind(src, capture_to)
    tree = instance_state.capture_tree(capture_to)
    if tree is None:
        return capture_to
    pinned = tree.below(*capture_to.relative_to(tree.directory.path).parts, kind=capture_to.name)
    if pinned is None:
        raise OSError(EINVAL, f"{capture_to} is no longer a directory of its capture after it was copied (a link, or gone), so nothing is sent from it")
    return pinned


def _config_with_api_token(data: bytes, token: str) -> bytes:
    if "\n" in token or "\r" in token:
        raise ValueError("instance API credential contains a newline")
    # A file the generator wrote (`format_env_lines`) is read with `bw-b64:` values decoded, so the token goes through the same writer; any other file is never decoded.
    marked = data.split(b"\n", 1)[0].removesuffix(b"\r") == ENV_FORMAT_MARKER.encode()
    line = (format_env_line("API_TOKEN", token) if marked else f"API_TOKEN={token}").encode()
    lines = data.splitlines(keepends=True)
    for index, existing in enumerate(lines):
        if existing.startswith(b"API_TOKEN="):
            # The Lua readers split on "\n" only and keep a "\r", so the token line of a marked file always ends in "\n".
            ending = b"\r\n" if existing.endswith(b"\r\n") and not marked else b"\n"
            lines[index] = line + ending
            return b"".join(lines)
    if data and not data.endswith((b"\n", b"\r")):
        data += b"\n"
    return data + line + b"\n"


def _prepare_failed(hostname, exc) -> None:
    """The configuration of one instance could not be prepared, so it is not sent: logged, and kept as the reason of the run if the run fails because of it."""
    LOGGER.error(f"Failed to prepare instance-specific configuration for {hostname}: {exc}")
    # The row never carries the message of the exception (a path, any text): its type and errno name, or a cause the code recognises (`instance_state.row_cause`).
    instance_state.note_refusal(f"Failed to prepare instance-specific configuration for {hostname}: {instance_state.row_cause(exc)}")
    if IGNORE_FAIL_SENDING_CONFIG:
        _UNREACHED.add(str(hostname).lower())


def _push_configs(instances, src: Path = CONFIG_PATH) -> bool:
    if not src.exists():
        LOGGER.warning(f"Skipping push of {src} → /confs: source does not exist")
        return True

    ok = True
    for instance in instances:
        hostname = instance.get("hostname", "unknown")
        try:
            if isinstance(src, instance_state.PinnedDirectory):
                # A recovery state's configuration, opened and checked once: the instance's token replaces `variables.env` in the archive, read from the open
                # directory, instead of in a copy made from a path that can name something else by now.
                # A capture's configuration already carries the bytes read and adjusted when it was opened (`_push_captured`): they are what its state keeps too.
                token_config = src.overrides.get("variables.env")
                if token_config is None:
                    token_config = _config_with_api_token(src.read_file("variables.env"), instance.get("credential") or getenv("API_TOKEN", ""))
                ok = _push_one_kind(_build_api_caller([instance]), src.with_override("variables.env", token_config), "/confs") and ok
                continue
            with TemporaryDirectory(prefix="bw-push-configs-") as tmp:
                rendered = Path(tmp, "nginx")
                copytree(src, rendered, symlinks=True)
                variables = rendered.joinpath("variables.env")
                _write_atomic(variables, _config_with_api_token(variables.read_bytes(), instance.get("credential") or getenv("API_TOKEN", "")))
                ok = _push_one_kind(_build_api_caller([instance]), rendered, "/confs") and ok
        except (OSError, ValueError) as exc:
            _prepare_failed(hostname, exc)
            ok = False
    return ok


def _open_capture(capture: Path):
    """Open the capture once (`StateTree.open_capture`) and keep it until the promotion or the end of the run (`_close_capture`). None when it is not a real directory."""
    return instance_state.open_capture_tree(capture)


def _close_capture(capture: Path) -> None:
    instance_state.close_capture_tree(capture)


def _push_captured(api_caller: ApiCaller, instances, rendered: Path, capture: Path) -> bool:
    """Capture every artifact of this run as it is sent, and send it FROM the capture.

    The private render stays alive through promotion. Each instance gets a pinned view with its own credential. Other sources
    and the three small kinds are copied before anything is shipped. The cache is copied and sent under
    one hold of the cache publication lock (`_push_one_kind`), the only way to know what the instance swapped in. What a later
    restore puts back is this capture, promoted once the reload is confirmed (`_remember_confirmed_set`), never a re-copy of a
    live directory.

    The capture is opened ONCE, as soon as those copies are done (and the cache the moment its copy is complete), and everything is archived and later promoted
    through the descriptors that were opened: a kind, a sub-directory, a file or the capture itself replaced by a link between the copy and the send is never followed.
    A capture that is not what was copied (a link or a missing directory where a kind or the capture was) sends nothing at all. What the walk refused (a link that
    leaves its kind, a file that is not regular) is named once and fails the push, as a send that returned False does.

    Each instance's `variables.env` is read from its open directory once the capture is open, adjusted in memory, and those bytes are what `/confs` carries and what
    the recovery copy keeps (`PinnedDirectory.override`). What each directory archived is noted (`StateTree.record`), and the promotion keeps a copy only if it is
    what was sent (`CaptureChanged` otherwise).
    """
    ok = True
    trees = {}
    private = rendered.name.startswith("bw-render-")
    _UNREACHED.clear()
    _UPLOADED.clear()
    for instance in instances:
        hostname = instance.get("hostname", "unknown")
        if hostname in trees:
            _prepare_failed(hostname, ValueError("Duplicate instance in configuration capture"))
            _UNREACHED.add(None)
            return False
        try:
            tree = capture.joinpath("nginx", _instance_key(hostname))
            if private:
                trees[hostname] = tree
                continue
            tree.mkdir(mode=0o700)
            # The rendered `variables.env` lands in the capture already carrying this instance's own token, created exclusively as part of the copy: nothing in the capture
            # is read or written back by path once the copy is complete. What is sent and kept is decided again from the opened file (below).
            variables = rendered.joinpath("variables.env")
            token_config = _config_with_api_token(variables.read_bytes(), instance.get("credential") or getenv("API_TOKEN", ""))
            copytree(rendered, tree, symlinks=True, dirs_exist_ok=True, copy_function=instance_state.copier_with_content(variables, token_config))
            trees[hostname] = tree
        except (OSError, ValueError) as exc:
            _prepare_failed(hostname, exc)
            ok = False
    present = []
    for src, kind in ((CUSTOM_CONFIGS_PATH, "custom_configs"), (EXTERNAL_PLUGINS_PATH, "plugins"), (PRO_PLUGINS_PATH, "pro_plugins")):
        if src.exists():
            _capture_kind(src, capture.joinpath("shared", kind))
            present.append(kind)

    opened = _open_capture(capture)
    if opened is None:
        LOGGER.error(f"Not pushing: the capture {capture} is no longer a directory of the state (a link, or gone). Nothing was sent")
        _UNREACHED.add(None)
        return False
    if private:
        opened.pin_render(rendered, [path.name for path in trees.values()])
    configurations = {hostname: opened.below("nginx", path.name, kind="nginx", new=not private) for hostname, path in trees.items()}
    shared = {kind: opened.below("shared", kind, kind=kind) for kind in present}
    gone = [name for name, pinned in (*configurations.items(), *shared.items()) if pinned is None]
    if gone:
        LOGGER.error(f"Not pushing: {', '.join(gone)} of the capture {capture} is no longer a directory (a link, or gone). Nothing was sent")
        _UNREACHED.add(None)
        return False

    # The instance's own `variables.env` is read from the open directory (never a link, never by path), adjusted in memory, and those bytes are what `/confs` carries
    # and what the recovery copy keeps (`override`): the capture is not written to once it is complete. One that cannot be read sends nothing for that instance.
    for instance in instances:
        hostname = instance.get("hostname", "unknown")
        pinned = configurations.get(hostname)
        if pinned is None:
            continue
        try:
            pinned.override("variables.env", _config_with_api_token(pinned.read_file("variables.env"), instance.get("credential") or getenv("API_TOKEN", "")))
        except (OSError, ValueError) as exc:
            _prepare_failed(hostname, exc)
            del configurations[hostname]
            ok = False

    _UPLOADED.update(instance.get("hostname") for instance in instances)  # BEFORE the first send: a partial upload counts
    ok = _push_one_kind(api_caller, CACHE_PATH, "/cache", capture_to=capture.joinpath("shared", "cache")) and ok
    for instance in instances:
        pinned = configurations.get(instance.get("hostname", "unknown"))
        if pinned is not None:
            # Emitted exactly once as a regular member carrying the bytes above, or nothing is sent (`_push_configs`).
            ok = _push_configs([instance], pinned) and ok
    for kind, endpoint in (("custom_configs", "/custom_configs"), ("plugins", "/plugins"), ("pro_plugins", "/pro_plugins")):
        if kind in shared:
            ok = _push_one_kind(api_caller, shared[kind], endpoint) and ok
        else:
            LOGGER.warning(f"Skipping push of {capture.joinpath('shared', kind)} → {endpoint}: source does not exist")
    if opened.refused:
        LOGGER.warning(instance_state.refused_warning("this push", opened.refused))
        instance_state.note_refusal(instance_state.refused_notice("this push", opened.refused))
        _UNREACHED.add(None)
        ok = False
    return ok


def _service_count() -> int:
    """How many services the reload covers: the database first, `SERVER_NAME` as the fallback (the worker has none of its own on a split deployment)."""
    try:
        services = db.get_services(with_drafts=True) if db is not None else None
        if services:
            return len(services)
    except Exception as exc:
        LOGGER.debug(f"Sizing the reload from SERVER_NAME: the database could not be read ({exc})")
    return len(getenv("SERVER_NAME", "").split())


# The read timeout the last reload of this run declared: services can be removed while it runs, and a count read again would shorten the wait.
_DECLARED = {"read_timeout": 0}


def _trigger_reload(api_caller: ApiCaller) -> tuple[bool, dict]:
    """Apply what was pushed, or reload, on every instance. Returns ``(all_ok, {host: answer})``; an unreachable instance has no answer.

    `all_ok` needs each instance's own explicit success under its own host: HTTP 200 alone is no verdict, and one answer shared by two targets confirms neither.
    """
    test = "no" if getenv("DISABLE_CONFIGURATION_TESTING", "no").lower() == "yes" else "yes"
    from ApiCaller import hot_apply_argument, log_apply_outcome  # type: ignore  # noqa: PLC0415

    argument = "" if getattr(api_caller, "must_reload", False) is True else hot_apply_argument()
    LOGGER.info(f"{'Applying the change on' if argument else 'Reloading'} {len(api_caller.apis)} instance(s) (test={test}) ...")
    # The read timeout is also declared to the instance, which sizes its own answer budget from it.
    read_timeout = reload_timeout(_service_count(), environ, RELOAD_TIMEOUT, LOGGER)
    _DECLARED["read_timeout"] = read_timeout[1]
    # The instance decides: it applies the change in its running workers when it can, and reloads otherwise.
    test += argument
    sent, responses = api_caller.send_to_apis("POST", f"/reload?test={test}&read_timeout={int(read_timeout[1])}", timeout=read_timeout, response=True)
    responses = responses or {}
    applied = log_apply_outcome(responses, LOGGER) if argument else None
    hosts = [_host_of(api) for api in api_caller.apis]
    unconfirmed = [host for host in hosts if hosts.count(host) > 1 or not _reload_succeeded(responses.get(host))]
    if sent and unconfirmed:
        LOGGER.error(f"No reload confirmation of its own from {', '.join(unconfirmed)}")
    ok = bool(sent) and bool(hosts) and not unconfirmed
    if ok and applied:
        # For the run row. Noted before the recovery copies are kept: a notice about one of them is the line that stays.
        instance_state.note_notice(applied)
    return ok, responses


def _record_failover(db: Database, responses: dict, *, fleet: bool = True) -> None:
    """Feed the UI's NGINX failover banner from what each instance answered to a reload.

    Per host and atomic (`Database.record_reload_outcome`): a refusal sets that host's entry with
    NGINX's own output, an accepted reload drops it. Instances that did not answer, or answered
    "busy", give no verdict and keep what they had -- an outage is not a failover (M18) and must not
    erase an earlier real refusal. `fleet` is false for a push aimed at a subset of the instances.
    """
    record_reload_responses(db, responses, fleet=fleet, logger=LOGGER)


def _reload_left_applied(responses: dict, api_caller: ApiCaller) -> bool:
    """Whether the failed reload only failed to CONFIRM in time on some hosts (the others took it or never attempted it).

    api.lua answers that way once `nginx -t` passed and the HUP landed but the new workers did not publish readiness
    inside the window (a loaded host). That is NOT proof the new configuration is serving: nginx may have kept its old
    workers (a rejected candidate under DISABLE_CONFIGURATION_TESTING=yes) or the generation may never publish. The
    caller therefore asks the instances (`_generations_became_ready`) before keeping or restoring. See
    `reload_outcome.reload_applied_but_unconfirmed` for what counts. A host that never attempted its reload is judged on
    its own (it is deferred): it neither blocks the check of the slow hosts nor is asked about.
    """
    return reload_applied_but_unconfirmed(responses, len(api_caller.apis))


def _host_of(api) -> str:
    """The key `ApiCaller.send_to_apis` files this instance's answer under."""
    return instance_state.host_of(api)


def _reload_not_attempted(responses: dict, api_caller: ApiCaller) -> bool:
    """Whether the failed reload never reached nginx: the instance's preflight ran out of budget before any HUP.

    Nothing was applied and nothing was refused, so there is nothing to restore and no failure to count.
    """
    return reload_not_attempted(responses, len(api_caller.apis))


def _generation_ready(api, generation: str, budget: float | None = None) -> bool:
    """Ask one instance whether the generation of a reload is serving and published readiness (`GET /reload/generation`)."""
    return reload_confirmation.generation_ready(api, generation, budget)


def _generations_became_ready(api_caller: ApiCaller, responses: dict, *, probe=None, wait=None, poll=None, clock=None, pause=None) -> bool:
    """Whether every instance whose reload failed only to confirm later published readiness for THAT reload.

    A confirmation timeout proves only that readiness was never observed inside the window. The generation can still
    become ready afterwards (a loaded host), or never (nginx kept its old workers, or init aborted). The reload answer
    names its generation; the instance says whether it published readiness for it. Anything unknown, a missing
    generation (an older instance), a failing probe or the wait running out, is "not ready": the caller restores.
    A host that never attempted its reload has no generation to ask about and is not part of this check: the caller
    defers it, whatever the other hosts answered. One implementation for this job and for the worker's job-driven cache
    push (`reload_confirmation`): one deadline for the whole check, the instances asked at the same time, a probe still
    running when it ends abandoned in a daemon thread.
    """
    return reload_confirmation.generations_became_ready(
        api_caller.apis,
        responses,
        probe=probe or _generation_ready,
        read_timeout=_DECLARED["read_timeout"],
        wait=wait,
        poll=READINESS_POLL if poll is None else poll,
        clock=clock,
        pause=pause,
        logger=LOGGER,
    )


def _change_fingerprint(metadata) -> str | None:
    """A short digest of the pending change flags and watermarks, or None when nothing is pending or it cannot be read.

    A push with no flag raised (an instance back from a restart, still loading) is not "a change that failed": every such
    push would share one fingerprint, and bounding it would hold a loading instance's access controls off.
    """
    if not isinstance(metadata, dict) or not any(metadata.get(flag) for flag in PENDING_FLAGS):
        return None
    return sha256(repr([(key, metadata.get(key)) for key in CHANGE_KEYS]).encode()).hexdigest()[:16]


def _retries_exhausted(client, fingerprint: str | None) -> bool:
    """Whether this very set of pending changes already failed its full push `FULL_PUSH_RETRIES` times.

    The scheduler re-dispatches a push whose changes stay pending (healthcheck redispatch, the APPLY_RETRY_INTERVAL
    re-arm), and a run that reloads and fails leaves them pending, so without a bound the same render, push and
    reload repeat forever. It mirrors the scheduler's FAILED_PUSH_FINGERPRINT: a NEW change has another fingerprint and
    is attempted at once, and the memory expires after FULL_PUSH_RETRY_TTL so a fixed environment gets another go.
    Without the broker (no coordination, see the lease) nothing is counted.
    """
    if client is None or not fingerprint:
        return False
    try:
        count = client.get(FULL_PUSH_RETRY_KEY + fingerprint)
        return int(count or 0) >= FULL_PUSH_RETRIES
    except Exception as exc:
        LOGGER.debug(f"Could not read the failed-reload counter: {exc}")
        return False


def _note_failed_reload(client, fingerprint: str | None) -> None:
    if client is None or not fingerprint:
        return
    try:
        # One MULTI/EXEC: a count with no expiry (an EXPIRE that failed after the INCR) would block this change for good.
        key = FULL_PUSH_RETRY_KEY + fingerprint
        pipe = client.pipeline(transaction=True)
        pipe.incr(key)
        pipe.expire(key, FULL_PUSH_RETRY_TTL)
        pipe.execute()
    except Exception as exc:
        LOGGER.debug(f"Could not count the failed reload: {exc}")


def _forget_failed_reloads(client, fingerprint: str | None) -> None:
    if client is None or not fingerprint:
        return
    with suppress(Exception):
        client.delete(FULL_PUSH_RETRY_KEY + fingerprint)


def _instance_key(hostname) -> str:
    """The directory name one instance's recovery state lives under (see `instance_state.instance_key`)."""
    return instance_state.instance_key(hostname)


def _instance_identity(instance) -> str:
    """What tells an instance from another that was later registered under the same hostname (delete, then add again)."""
    return instance_state.instance_identity(instance)


def _set_path(instance) -> Path:
    return instance_state.set_path(CONFIRMED_SET_PATH, instance)


def _ensure_state_root() -> None:
    """The directory every piece of recovery material lives under: owner only, before anything is written into it."""
    instance_state.ensure_state_root(CONFIRMED_SET_PATH)


def _refuse(line: str, row: str | None = None) -> None:
    """End the run on a refusal: the line is logged, `row` (the line itself when it is not given) is handed to the worker, which stores it as the reason of the run, then exit 2.

    Only for a run that sent nothing: every refusal of this kind comes before the first instance is contacted. A line that quotes an exception gives a `row` without it.
    """
    LOGGER.error(line)
    instance_state.note_refusal(line if row is None else row)
    sys_exit(2)


def _refuse_state_root(exc: instance_state.StateRootError) -> None:
    """End the run: a planted link as the state directory. Nothing behind it was read or changed.

    With no usable place to capture what is sent there is nothing to put back if the reload is refused, so nothing is sent: the same
    outcome as a publication lock that cannot be taken.
    """
    _refuse(
        f"Not pushing: {exc}. Nothing was sent; the next dispatch pushes again",
        "Not pushing: the recovery state directory of this worker, or the directory of its instances, is a symbolic link. Nothing was sent; the next dispatch pushes again",
    )


def _forget_legacy_state() -> None:
    """Remove what no run uses any more, before anything else touches the state directory.

    The copies earlier builds kept under /var/tmp, the layout of the single confirmed set (files directly under the root),
    and what an interrupted run left behind: a capture (`.capture-*`) or a half-built set (`*.new`, `*.old`).

    The sweep of the state root runs under `state_lock`, which the worker's job-driven cache push takes too (`instance_state`):
    it leaves alone a capture that push is still using, and a swap that stopped between its two renames is put back from its
    `.old` before anything is removed (`instance_state.sweep_root`). When the lock cannot be taken inside its bound nothing in
    the root is touched: the sweep is housekeeping, and a state or a capture that is kept is never a loss.
    """
    for legacy in LEGACY_STATE_PATHS:
        if legacy.is_dir():
            rmtree(legacy, ignore_errors=True)
    for sibling in ("new", "old"):
        rmtree(CONFIRMED_SET_PATH.with_name(f"{CONFIRMED_SET_PATH.name}.{sibling}"), ignore_errors=True)
    if not CONFIRMED_SET_PATH.is_dir():
        return
    unreadable: list = []
    try:
        with instance_state.state_lock(CONFIRMED_SET_PATH):
            recovered = instance_state.sweep_root(CONFIRMED_SET_PATH, unreadable)
    except instance_state.StateRootError as exc:
        # A link planted after the check at the start of the run: nothing was touched, and the run ends here, before the purge and the prune enumerate it.
        _refuse_state_root(exc)
    except instance_state.StateLockError as exc:
        LOGGER.error(f"Not cleaning the recovery state directory: {exc}. Nothing in it was touched")
        return
    for key in recovered:
        LOGGER.warning(f"Put the last confirmed recovery state of {key} back: an earlier run stopped while replacing it")
    for key in unreadable:
        LOGGER.warning(
            f"Could not read the recovery state of {key} while cleaning up after an interrupted run: both of its directories were kept, and neither was used"
        )


def _forget_deleted_instances(registered_instances) -> None:
    """Drop the recovery state of instances that are no longer registered.

    Only when something is registered: an empty answer may be a database that could not be read, and wiping every state on
    it would leave the next run with nothing to restore from. A deleted instance costs disk until then, not safety, and a
    hostname registered again later is not mistaken for it (the identity in the manifest holds its creation date).
    """
    if not registered_instances:
        return
    kept = {_instance_key(inst.get("hostname", "unknown")) for inst in registered_instances}
    sets = CONFIRMED_SET_PATH.joinpath("instances")
    if not sets.is_dir():
        return
    try:
        with instance_state.state_lock(CONFIRMED_SET_PATH):
            for state in sets.iterdir():
                # Everything that belongs to a registered host stays, whatever its suffix: its state, its `.old` and `.new` (an interrupted update the sweep or the next push settles), its record.
                if instance_state.key_of_entry(state.name) in kept:
                    continue
                if state.is_dir():
                    rmtree(state, ignore_errors=True)
                else:
                    with suppress(OSError):
                        state.unlink()
    except instance_state.StateRootError as exc:
        _refuse_state_root(exc)  # a link planted after the check at the start of the run, see `_forget_legacy_state`
    except instance_state.StateLockError as exc:
        LOGGER.warning(f"Not removing the recovery state of deleted instances: {exc}")


def _read_manifest(directory: Path) -> dict | None:
    return instance_state.read_manifest(directory)


def _confirmed_set(instance) -> Path | None:
    """The last state this worker confirmed for ONE instance, or None when it holds none for it.

    One directory per instance: its own `nginx` tree as it was sent (its credential included), the other kinds the push
    shipped it (`cache`, `custom_configs`, `plugins`, `pro_plugins`) and a manifest written last. A set is complete only
    when the manifest exists, names this very instance (hostname and creation date) and every kind it lists is there, so a
    copy cut short by a crash or a clean of the disk, or one left by an instance that was deleted and registered again, reads
    as "no set", never as a smaller one. It is read in place: it is only replaced after a confirmed reload of this
    instance, by the run that holds the push lease, or by a job-driven cache push (`worker/tasks.py`, same module).
    """
    return instance_state.confirmed_set(CONFIRMED_SET_PATH, instance)


def _install_set(staging: Path, final: Path, instance, kinds: list[str], source: str, not_held: tuple[str, ...] = (), pinned: int | None = None) -> None:
    """Make `staging` the state of `instance`: manifest last, then swap in with the old one kept until the new one is in place. `pinned` is the open staging directory (`open_staging`)."""
    instance_state.install_set(staging, final, instance, kinds, source, not_held, pinned=pinned)


def _new_capture() -> Path:
    """The directory this run copies everything it sends into. Owner only from its creation; removed by the run, or by the next one."""
    _ensure_state_root()
    capture = CONFIRMED_SET_PATH.joinpath(f".capture-{uuid4().hex}")
    capture.mkdir(mode=0o700)
    for sub in ("shared", "nginx"):
        capture.joinpath(sub).mkdir(mode=0o700)
    return capture


def _capture_kind(live: Path, destination: Path) -> None:
    """Copy one live directory into the capture, the directory created owner-only before its first file lands in it.

    The cache is copied without the internal temporaries of its writers (`instance_state.is_internal_cache_name`): a copy that held one would send it and keep it.
    """
    destination.mkdir(mode=0o700, parents=True)
    ignore = instance_state.cache_copy_ignore if destination.name == "cache" else None
    if destination.name == "custom_configs" and _OUTGOING is not None:
        live = Path(_OUTGOING.name, _OUTGOING_FOLDER)
    copytree(live, destination, symlinks=True, dirs_exist_ok=True, ignore=ignore)


# The token of the publication this run is (set by the main block before anything is sent): the owner of the pending records `_begin_publications` wrote, and the only run that may put those
# generations back (`_restore_accepted_files`) and return them to plain with evidence of what the host runs (`_put_back_confirmed`). None outside a run.
_PUBLICATION_OWNER = None

# The hostnames the files of this run may have reached (set by `_push_captured` right before the first send). A manual reload through the API or the UI takes no publication lock, so from then on
# such a host may run the candidate: a put-back of its files alone does not return its record to plain (Rule A: a put-back followed by a confirmed reload does).
_UPLOADED = set()

# With IGNORE_FAIL_SENDING_CONFIG: the instances the publication of this run did not reach, by lower-cased host (the key `send_to_apis` files an answer under), as the senders note them
# (`_sent`, `_prepare_failed`). `None` is a failure of the push that no instance explains (a capture that was refused, a lock that was not free, an exception): such a
# push is never tolerated, because nothing says who still has to be sent what. Cleared by `_push_captured`, read once by `_tolerated_push_failures`.
_UNREACHED = set()


def _begin_publications(instances, owner=None) -> None:
    """BEFORE anything is sent: set the eligibility record of every host of this run pending for `owner`, so that no run but this one can put back an older generation of any of them.

    Every host, whatever the order the builds will come in: a kill at any later point, in the build of the first host or of the last, leaves the record of each host that has one pending, so no
    host has an eligible state older than what it confirms. A host whose record cannot be set pending is warned about and sent to all the same (the push is not changed by it): its older copy is still
    eligible until the promotion marks it again (`_remember_confirmed_set` says so on the row when it cannot).
    """
    owner = owner or _PUBLICATION_OWNER or instance_state.Owner()
    for instance in instances:
        try:
            armed = instance_state.begin_publication(CONFIRMED_SET_PATH, instance, owner)
        except Exception as exc:
            LOGGER.warning(f"Could not mark the recovery state of {instance.get('hostname')} as in use: {exc}")
            if hasattr(owner, "unarmed") and instance.get("hostname") not in owner.unarmed:
                owner.unarmed.append(instance.get("hostname"))  # not armed, so said on the row unless something settles it
            continue
        if not armed:
            LOGGER.warning(
                f"Could not mark the recovery state of {instance.get('hostname')} as out of date before the push: if a later reload is refused, an older state may be put back"
            )


def _say_unsettled(instances) -> None:
    """At the end of the run, success or failure (Rule B): a host this run could not arm (`_PUBLICATION_OWNER.unarmed`) and that nothing settled (a promotion that armed it late, a withdrawal, a confirmed
    put-back, a release with evidence) is said on the row with the at-risk sentence, together with the causes `_remember_confirmed_set` already noted (the last notice of a run is the one stored). Nothing
    is said when every host was armed or settled."""
    owner = _PUBLICATION_OWNER
    unsettled = instance_state.unsettled_hosts(owner) if owner is not None else []
    if not unsettled:
        return
    causes = dict(getattr(owner, "kept_causes", {}))
    for host in unsettled:
        cause = causes.get(host, "")
        causes[host] = cause if instance_state.OLDER_COPY_UNMARKED in cause else instance_state.unmarked_cause(cause)
    instance_state.note_unkept_copies([instance for instance in instances if instance.get("hostname") in causes], causes)


def _put_back_confirmed(instance) -> None:
    """The last accepted files of `instance` were put back and reloaded, or nothing of this run was ever sent to it: the generation this run held pending is again the last working one."""
    try:
        instance_state.restore_eligible(CONFIRMED_SET_PATH, instance, _PUBLICATION_OWNER)
    except Exception as exc:
        LOGGER.warning(f"Could not return the recovery state of {instance.get('hostname')} to service after the put-back: {exc}")


def _remember_confirmed_set(capture: Path, instances, owner=None) -> list:
    """Promote, for each of `instances`, what was SENT to it in this run (the capture) to its confirmed state.

    Called only for the instances whose reload this run saw confirmed. The capture holds the artifacts as they left this
    worker, so the set is what the instance accepted, byte for byte, and nothing is read back from a live directory a later
    job may have changed. A set is replaced instance by instance: the state of an instance this run did not push to, or whose
    reload was not confirmed, is untouched. Returns the instances whose set could not be built. The record of every host was set pending BEFORE anything was sent
    (`_begin_publications`; a caller that did not does it for each host here, before it touches the state) and the record of the new generation is written only as the very last step of an install that
    succeeded (`install_set`), so a host whose set could not be built stays pending (the older set predates the generation just confirmed, and restoring it would put an older configuration over a newer accepted one): the next
    run finds no recovery copy for it, warns, and pushes anyway. A host whose record cannot be set pending is not touched at all and says so (`unmarked_cause`).

    The whole promotion runs under `state_lock`, so the worker's job-driven cache push never builds in the same `<key>.new`
    at the same moment. When the lock cannot be taken inside its bound nothing is promoted and every instance is returned as
    failed: each record is withdrawn (`instance_state.withdraw`, no lock needed), which reads as "no recovery
    copy" and keeps an older state from being restored over what the instance now runs.
    """
    owner = owner or _PUBLICATION_OWNER or instance_state.Owner()
    failed = []
    causes = {}  # hostname -> why its copy could not be kept: the first one is what the run row says (`instance_state.note_unkept_copies`)
    # Promoted from the capture as it was opened for the sends (`_push_captured`), never from its paths: a kind or the capture replaced since changes nothing that is kept,
    # and a kind that was not in the capture when it was opened is not taken from whatever appeared there later. A capture nobody opened is opened now, kinds included.
    # What is copied is also compared with what each send carried (`PinnedDirectory.copy_to`): a member added, removed or changed between the send and here fails the
    # promotion of that instance (`CaptureChanged`), which is handled as any failed build below: its older state goes, and the next run warns that it has no recovery copy.
    tree = instance_state.capture_tree(capture)
    fresh = tree is None
    if fresh:
        try:
            tree = instance_state.StateTree.open_capture(capture)
        except (OSError, ValueError) as exc:
            # Nothing can be promoted: no instance keeps a copy of this run. Said on the row (the caller only logs the exception and goes on).
            instance_state.note_unkept_copies(list(instances), {instance.get("hostname"): instance_state.keep_failure_cause(exc) for instance in instances})
            raise
    try:
        with instance_state.state_lock(CONFIRMED_SET_PATH):
            for instance in instances:
                hostname = instance.get("hostname")
                final = _set_path(instance)
                staging = final.with_name(final.name + ".new")
                # PENDING FIRST, record last (`install_set`): from here on a kill, an exception or a failed step leaves the record pending (or naming a generation that is no longer at the path), and nothing older is eligible for a put-back.
                if not instance_state.begin_publication(CONFIRMED_SET_PATH, instance, owner):
                    LOGGER.warning(
                        f"Could not mark the recovery state of {hostname} as out of date, so it was not replaced: if a later reload is refused, an older state may be put back"
                    )
                    causes[hostname] = instance_state.unmarked_cause("")
                    failed.append(instance)
                    continue
                pinned = None
                try:
                    rmtree(staging, ignore_errors=True)
                    if tree is None:
                        raise OSError(EINVAL, f"the capture {capture} is no longer a directory of the state (a link, or gone)")
                    staging.mkdir(mode=0o700, parents=True)
                    pinned = instance_state.open_staging(staging)  # held through the copy: what is installed is the directory that holds the checked copy
                    kinds = ["nginx"]
                    configuration = tree.below("nginx", _instance_key(instance.get("hostname", "unknown")), kind="nginx", new=fresh)
                    if configuration is None:
                        raise OSError(EINVAL, f"no configuration of the capture {capture} was kept for it")
                    configuration.copy_to(staging.joinpath("nginx"))
                    for kind in SHARED_KINDS:
                        shared = tree.below("shared", kind, kind=kind, new=fresh)
                        if shared is not None:
                            shared.copy_to(staging.joinpath(kind))
                            kinds.append(kind)
                    _install_set(staging, final, instance, kinds, "confirmed reload", pinned=pinned)
                except Exception as exc:  # any failure of the build: the host stays pending, whatever the exception was
                    LOGGER.warning(f"Could not keep the confirmed state of {hostname} for a later restore: {exc}")
                    causes[hostname] = instance_state.keep_failure_cause(exc)
                    rmtree(staging, ignore_errors=True)  # housekeeping: the record is what keeps the older state from being restored
                    failed.append(instance)
                finally:
                    if pinned is not None:
                        os_close(pinned)
    except instance_state.StateLockError as exc:
        names = ", ".join(str(instance.get("hostname")) for instance in instances)
        LOGGER.warning(f"Could not keep the confirmed state of {names} for a later restore: {exc}. Nothing was promoted; the older state is withdrawn")
        for instance in instances:
            causes[instance.get("hostname")] = instance_state.keep_failure_cause(exc)
            if not instance_state.withdraw(CONFIRMED_SET_PATH, instance, owner):
                LOGGER.error(f"Could not withdraw the recovery state of {instance.get('hostname')}: a restore may put back an older state")
                causes[instance.get("hostname")] = instance_state.unmarked_cause(causes[instance.get("hostname")])
        instance_state.note_unkept_copies(instances, causes)
        getattr(owner, "kept_causes", {}).update(causes)
        return list(instances)
    finally:
        # The promotion is the end of the capture: its descriptors go with it.
        _close_capture(capture)
        if fresh and tree is not None:
            tree.close()
    # The run stays a success: the line goes to its row as a notice, and the older copy of each of these instances is already gone.
    instance_state.note_unkept_copies(failed, causes)
    getattr(owner, "kept_causes", {}).update(causes)  # `_say_unsettled` merges the unsettled hosts into what was noted here
    return failed


def _recovery_states(instances) -> dict:
    """For each instance that has one: the state a restore will read. An instance with none is warned about, and pushed.

    A state is what this worker confirmed the instance accepted (`_remember_confirmed_set`). An instance without one (a first
    install, a worker volume that was lost, the first run after an upgrade) is pushed all the same: nothing is read from the
    instance and nothing refuses the push. The cost is a known limit: if that reload is refused there is nothing to put back,
    which the run reports as a failure of that instance (`_restore_from_snapshots`). Its state is created from what the push
    sent once a reload of it is confirmed, so the warning is seen once per instance, not on every run.
    """
    states = {}
    for instance in instances:
        hostname = instance.get("hostname", "unknown")
        snapshot = _confirmed_set(instance)
        if snapshot is not None:
            states[hostname] = snapshot
            continue
        if instance_state.foreign_state(CONFIRMED_SET_PATH, instance):
            LOGGER.warning(
                f"The recovery copy found for {hostname} belongs to another instance (or to an earlier registration of this hostname), so it is not used: "
                "the push goes ahead, and if this reload is refused there is nothing to put back. The copy is made once a reload of it is confirmed"
            )
            continue
        if instance_state.unusable_state(CONFIRMED_SET_PATH, instance):
            LOGGER.warning(
                f"The recovery copy found for {hostname} is unreadable (its manifest is not valid or does not say which instance it belongs to), so it is not used: "
                "the push goes ahead, and if this reload is refused there is nothing to put back. The copy is made once a reload of it is confirmed"
            )
            continue
        LOGGER.warning(
            f"This worker holds no recovery copy of {hostname} (a first install, a worker volume that was lost, or the first run after an upgrade): "
            "the push goes ahead, and if this reload is refused there is nothing to put back. The copy is made once a reload of it is confirmed"
        )
    return states


def _restore_accepted_files(snapshot: Path, instance) -> bool:
    """Ship every kind the snapshot holds back to ONE instance, in the order a push ships them, WITHOUT reloading.

    The pushes do not reload by themselves, so this is also what puts the last accepted files back on a host that never
    attempted its reload. A restore that cannot put back everything the instance was sent is a failure, not a smaller
    success: a kind the manifest lists but the directory lacks, or one the set records as not held (the cache of a set whose
    rebuild failed, or of a set an older build kept without one), is reported and makes this False.
    """
    # Opened once, now, because the path was found earlier: a swap by the other writer may be between its two renames, and a restore of a directory that is
    # not there would otherwise push nothing and call itself done. What was put in its place (another instance's state, or a link to one) is not this instance's.
    # The manifest returned is the one every decision below is taken on, up to the last send, and it carries the opened state: the kinds are opened without
    # following a link now, and what is sent is read through those descriptors, so a swap of any path after this point changes nothing that is sent.
    manifest = instance_state.open_state(snapshot, instance, pin=True, owner=_PUBLICATION_OWNER)
    if manifest is None:
        LOGGER.error(f"The recovery copy of {instance.get('hostname')} is not readable now (it was being replaced): nothing was put back")
        return False
    try:
        if not instance_state.has_configuration(snapshot, manifest):
            LOGGER.error(f"The recovery copy of {instance.get('hostname')} is not readable now (it was being replaced): nothing was put back")
            return False
        endpoints = (("cache", "/cache"), ("custom_configs", "/custom_configs"), ("plugins", "/plugins"), ("pro_plugins", "/pro_plugins"))
        # Only a kind the manifest lists AND that is a real directory is sent, and it is sent from the directory that was opened here, never from its path: a link,
        # or a directory nobody listed, would otherwise ship whatever it points to, authenticated, to the instance. All are resolved before the first send.
        sources = {kind: instance_state.kind_directory(snapshot, manifest, kind) for kind, _endpoint in endpoints}
        configuration = instance_state.kind_directory(snapshot, manifest, "nginx")
        api_caller = _build_api_caller([instance])
        ok = _push_configs([instance], configuration)
        for kind, endpoint in endpoints:
            source = sources[kind]
            if source is not None:
                ok = _push_one_kind(api_caller, source, endpoint) and ok
            elif kind in (instance_state.listed_kinds(manifest) or []):
                LOGGER.error(f"The recovery copy of {instance.get('hostname')} lists {kind} but does not hold it")
                ok = False
        # On Linux and all-in-one that folder is the scheduler's source folder: the manifest must not let the next scan read the put-back as the operator
        # deleting or editing files.
        if sources["custom_configs"] is not None and CUSTOM_CONFIGS_PATH.joinpath(".bw-managed").is_file():
            record_put_back(CUSTOM_CONFIGS_PATH)
        # Once per restore: a kind the manifest does not list, or any other entry of the state it does not name, is skipped and never sent.
        unlisted = instance_state.unlisted_entries(snapshot, manifest)
        if unlisted:
            LOGGER.warning(instance_state.unlisted_warning(instance.get("hostname"), unlisted))
        # Once per restore: what the walk met inside a kind and did not send (a link that leaves its kind, a file that is not regular). The rest of the kind
        # went, and the restore is incomplete.
        if manifest.tree.refused:
            LOGGER.warning(instance_state.refused_warning(instance.get("hostname"), manifest.tree.refused))
            _LINKED_COPIES.add(str(instance.get("hostname", "unknown")))
            ok = False
        for kind in manifest.get("not_held") or []:
            LOGGER.error(
                f"The recovery copy of {instance.get('hostname')} holds no {kind}: it stays as the refused run pushed it, so the restore is incomplete"
            )
            ok = False
        return ok
    finally:
        manifest.tree.close()


def _restore_from_snapshots(states: dict, instances) -> list:
    """Put each instance's own last accepted files back and reload them. Returns the instances that could not be restored."""
    LOGGER.warning("Reload failed; restoring the last accepted files of each instance")
    failed, restored, linked = [], [], []
    for instance in instances:
        hostname = instance.get("hostname", "unknown")
        snapshot = states.get(hostname)
        if snapshot is None:
            LOGGER.error(f"{hostname} refused the reload and this worker holds no recovery copy of it: there is nothing to put back, its files stay as pushed")
            failed.append(instance)
            continue
        _LINKED_COPIES.discard(str(hostname))
        try:
            ok = _restore_accepted_files(snapshot, instance)
        except Exception as exc:
            LOGGER.error(f"Restoring {hostname} raised: {exc}")
            ok = False
        if ok:
            restored.append(instance)
        else:
            LOGGER.error(f"Failed to ship the recovery copy to {hostname}")
            failed.append(instance)
            if str(hostname) in _LINKED_COPIES:
                linked.append(str(hostname))
    if restored:
        caller = _build_api_caller(restored)
        # Never an apply: after a refused or unconfirmed reload, only a new one says for sure what the workers run.
        caller.must_reload = True
        _all_ok, answers = _trigger_reload(caller)
        for instance, api in zip(restored, caller.apis):
            if not _reload_succeeded(answers.get(_host_of(api))):
                failed.append(instance)
            else:
                _put_back_confirmed(instance)  # put back AND reloaded: the generation it holds is again the last working one
    # The put-back above works through `_push_configs`, which notes a preparation failure of its own (`_prepare_failed`, already in the log): those notes are the
    # put-back's, not the reason of the run. The slot keeps the FIRST note, so one left in it would hide the reload failure and the hosts that could not be put back.
    instance_state.take_refusal()
    # The reason of the run, in place of `Job exited with code 2`: said once, with the hostnames, and without the text NGINX answered.
    put_back = [str(instance.get("hostname", "unknown")) for instance in restored if instance not in failed]
    instance_state.note_refusal(instance_state.reload_refusal_line(put_back, [str(instance.get("hostname", "unknown")) for instance in failed], linked))
    return failed


def _reload_succeeded(answer) -> bool:
    return isinstance(answer, dict) and answer.get("status") == "success"


def _confirmed_instances(instances, api_caller: ApiCaller, responses: dict) -> list:
    """The instances whose reload answered success, from the answers `send_to_apis` filed per host."""
    return [inst for inst, api in zip(instances, api_caller.apis) if _reload_succeeded(responses.get(_host_of(api)))]


def _restore_deferred_hosts(states: dict, api_caller: ApiCaller, instances, responses: dict) -> bool:
    """Put the last accepted files back, without a reload, on the hosts that never attempted theirs.

    The pushes swapped the candidate into those hosts' live directories and the reload that would have tested it never
    ran, so a restart there would load an unchecked candidate. The hosts that did reload are left alone: their running
    generation is the new one. The next dispatch pushes the candidate again. A host with no recovery copy has nothing to put
    back, and that is a failure the caller reports.
    """
    deferred = [inst for inst, api in zip(instances, api_caller.apis) if is_not_attempted_reply(responses.get(_host_of(api)))]
    if not deferred:
        return True
    names = ", ".join(str(inst.get("hostname")) for inst in deferred)
    LOGGER.warning(f"Putting the last accepted files back on {names} (their reload was not attempted)")
    ok = True
    # The put-back logs lines of its own; none of them is the reason of the run, which stays the one noted before it (or none).
    kept = instance_state.take_refusal()
    try:
        for instance in deferred:
            hostname = instance.get("hostname", "unknown")
            snapshot = states.get(hostname)
            if snapshot is None:
                LOGGER.error(f"This worker holds no recovery copy of {hostname}: nothing to put back; the candidate stays there until the next push")
                ok = False
                continue
            try:
                put_back = _restore_accepted_files(snapshot, instance)
            except Exception as exc:
                LOGGER.error(f"Putting the last accepted files back on {hostname} raised: {exc}")
                put_back = False
            if not put_back:
                LOGGER.error(f"Could not put the last accepted files back on {hostname}; the candidate may still be on disk there")
                ok = False
            else:
                # Its record stays pending: this request reloaded nothing there, which says nothing about a manual reload of the candidate.
                LOGGER.warning(f"The recovery copy of {hostname} stays out of service until the next successful full push")
    finally:
        instance_state.take_refusal()
        if kept:
            instance_state.note_refusal(kept)
    return ok


def _undo_partial_push(states: dict, instances) -> list:
    """After a push that failed: put each instance's last accepted files back, with no reload. Returns those left mixed.

    A push replaces files kind by kind, so a failure in the middle leaves the instances it reached with part of the candidate
    on disk, and a default restart keeps whatever is on disk (`KEEP_CONFIG_ON_RESTART`, bw/entrypoint.sh), so that mixed tree
    would run. Every instance of the run is treated as touched: the cache goes to all of them first and the sender cannot say
    which one failed. No reload is requested here. The record of a host the push may have reached stays pending, because a manual
    reload may have loaded what it received; with nothing sent at all it returns to plain. An instance with no recovery copy
    (nothing to put back) or whose put-back failed is returned: it keeps what the push left, which the caller reports by name.
    """
    mixed = []
    # The put-back logs lines of its own; none of them is the reason of the run, which stays the one the failure noted before it (or none).
    kept = instance_state.take_refusal()
    try:
        for instance in instances:
            hostname = instance.get("hostname", "unknown")
            snapshot = states.get(hostname)
            if snapshot is None:
                LOGGER.error(f"{hostname} was only partly pushed and this worker holds no recovery copy of it: its files are left incomplete")
                mixed.append(instance)
                continue
            try:
                put_back = _restore_accepted_files(snapshot, instance)
            except Exception as exc:
                LOGGER.error(f"Putting the last accepted files back on {hostname} raised: {exc}")
                put_back = False
            if put_back:
                LOGGER.warning(f"Put the last accepted files back on {hostname} after a push that failed part way")
                if hostname in _UPLOADED:
                    LOGGER.warning(f"The recovery copy of {hostname} stays out of service until the next successful full push")
                else:
                    _put_back_confirmed(instance)  # nothing was sent: the instance still serves that generation
            else:
                LOGGER.error(f"Could not put the last accepted files back on {hostname}: the push left its files incomplete")
                mixed.append(instance)
    finally:
        instance_state.take_refusal()
        if kept:
            instance_state.note_refusal(kept)
    return mixed


def _publish(api_caller: ApiCaller, instances, rendered: Path, capture: Path) -> bool:
    """`_push_captured`, with an exception counted as a failed publication, exactly like a send that returned False.

    A send that fails returns False and the caller puts the accepted files back; an exception raised after the first
    successful upload (building the archive of a later kind, a credential that cannot be read) used to skip that and reach
    the outer exit with the candidate half on the instances. The type and message of the exception are logged, never a
    payload.
    """
    global _BEFORE_SEND
    # This caller was built before the run had a name, and the reload that follows goes through it too.
    api_caller.publication = _PUBLICATION_OWNER
    # Only the candidate is held back once the lease is lost: the accepted files still go back (`_restore_accepted_files`), which is
    # safe because this run keeps `instance_state.publication_lock` until it ends.
    _BEFORE_SEND = _hold_lease
    try:
        ok = _push_captured(api_caller, instances, rendered, capture)
        _hold_lease()  # nor is the reload that follows asked for
        return ok
    except Exception as exc:
        LOGGER.error(f"Publishing the configuration raised {type(exc).__name__}: {exc}")
        instance_state.note_refusal(f"Publishing the configuration failed: {instance_state.row_cause(exc)}")
        _UNREACHED.add(None)
        return False
    finally:
        _BEFORE_SEND = None


def _tolerated_push_failures(instances) -> list:
    """With IGNORE_FAIL_SENDING_CONFIG, the instances a failed push is blamed on, when the rest of the fleet can go on without them; `[]` keeps the failure whole.

    Tolerated only when every failure of the push was explained by a named instance of this run and at least one instance took the whole push. Anything else (the flag off, a failure
    no instance explains, an unknown host, nobody left) stays what it always was: the accepted files go back everywhere and the run fails.
    """
    if not IGNORE_FAIL_SENDING_CONFIG or not _UNREACHED or None in _UNREACHED:
        return []
    named = {str(instance.get("hostname")).lower() for instance in instances}
    if not _UNREACHED <= named or _UNREACHED == named:
        return []
    return [instance for instance in instances if str(instance.get("hostname")).lower() in _UNREACHED]


def _roll_back_after_crash(db: Database, states: dict, instances) -> None:
    """The run is ending on an exception, with candidate files that no reload has confirmed on the instances: put the accepted ones back.

    The same undo as a failed push (`_undo_partial_push`: files only, no reload). It never
    raises, so it cannot hide the exception that brought the run here; what it could not put back is named and marked.
    """
    try:
        left_mixed = _undo_partial_push(states, instances)
        if left_mixed:
            LOGGER.error(f"Left with an incomplete tree after the failed run: {', '.join(str(inst.get('hostname')) for inst in left_mixed)}")
            _mark_failover(db, left_mixed)
    except BaseException as exc:
        LOGGER.error(f"Could not put the last accepted files back after the failed run: {type(exc).__name__}: {exc}")


def _mark_failover(db: Database, instances) -> None:
    for inst in instances:
        hostname = inst.get("hostname")
        if not hostname:
            continue
        err = db.update_instance(hostname, "failover")
        if err:
            LOGGER.error(f"Failed to mark instance {hostname} as failover: {err}")


# ── Main ────────────────────────────────────────────────────────────────────

status = 0
lock_acquired = False
client = None
render_dir = None
capture_dir = None
change_fingerprint = None
# Read by the handler at the end of the main block, which can run before any of them was set.
unrestored = False
owed_push = None
db = None
states: dict = {}
instances: list = []
# The instances IGNORE_FAIL_SENDING_CONFIG left out of this run after a push they did not take: `instances` is narrowed to the others, and the end of the run still accounts for these.
unreached_instances = []
# The instance rows with an unusable API port: nothing can be sent to them, so they leave the run before it starts and nothing is acknowledged.
unusable_instances = []
# Holds `instance_state.publication_lock` once this run owns a publication; closed by the handler at the end, whichever way it ends.
publication = ExitStack()

try:
    target_hostnames_env = getenv("PUSH_CONFIGS_TARGETS", "").strip()
    target_hostnames = {h for h in target_hostnames_env.split() if h} or None

    # The worker exports the Celery task id, which is stable across a redelivery of the same
    # dispatch -- that is what makes the lease reclaimable below. Outside the worker (bwcli, an
    # older worker) there is no such id, so fall back to a value that is unique per process and
    # can therefore never match an existing holder: no id means no reclaiming, which is the
    # safe direction.
    run_id = getenv("BW_JOB_RUN_ID", "").strip()
    lock_owner = run_id or f"anonymous-{uuid4()}"

    for attempt in range(1, LEASE_ATTEMPTS + 1):
        try:
            client = _redis_client()
            _LEASE = acquire_lease(client, lock_owner, bool(run_id))
            lock_acquired = _LEASE is not None
            break
        except Exception as e:
            if not run_id:
                LOGGER.warning(f"Could not acquire Redis lock ({e}); proceeding without coordination")
                client = None
                lock_acquired = True
                break
            # A run the worker dispatched came through the broker: it is there, and another run may hold the lease.
            LOGGER.warning(f"Could not acquire Redis lock (attempt {attempt}/{LEASE_ATTEMPTS}): {e}")
            if attempt < LEASE_ATTEMPTS:
                sleep(LEASE_RETRY_DELAY)
    else:
        reason = "the job broker did not answer, so no lease could be taken; nothing was pushed"
        LOGGER.error(f"Not pushing: {reason}")
        note_deferral(reason)
        sys_exit(0)

    if not lock_acquired:
        LOGGER.info("Another push-configs run is in flight; skipping")
        note_deferral("another push-configs run is in flight; this one applied nothing")
        sys_exit(0)

    db = Database(LOGGER)

    # Snapshot the change flags BEFORE reading anything we are about to apply. Everything below
    # -- the materialize calls, and gen/main.py inside _render_nginx_configs, which opens its own
    # connection later still -- reads the database strictly after this point, so any change that
    # lands from here on carries a newer watermark than the snapshot and will not be acknowledged
    # by this run. Snapshotting after the reads would swallow it.
    metadata_snapshot = db.get_metadata()

    # The same unchanged set of pending changes that already failed its full reload FULL_PUSH_RETRIES times is not
    # pushed again: a render, a push to every instance and a reload that failed before will fail the same way, and
    # the scheduler would otherwise dispatch it again for as long as the changes stay pending.
    change_fingerprint = _change_fingerprint(metadata_snapshot)
    if _retries_exhausted(client, change_fingerprint):
        reason = (
            f"this set of pending changes already failed its reload {FULL_PUSH_RETRIES} times; not pushing it again "
            f"until it changes or {FULL_PUSH_RETRY_TTL // 60} minutes pass (see the earlier runs)"
        )
        LOGGER.error(f"Not pushing: {reason}")
        note_deferral(reason)
        sys_exit(0)

    # A link as the state directory is refused BEFORE any housekeeping: the sweep, the retired-cache purge and the prune enumerate and
    # delete through it, and a refusal at the publication lock further down comes after that deletion. Reported once, here.
    try:
        instance_state.check_state_root(CONFIRMED_SET_PATH)
    except instance_state.StateRootError as exc:
        _refuse_state_root(exc)

    # Before anything else uses the state directory: what an interrupted run left in it (a capture, a half-built set) goes first.
    _forget_legacy_state()
    _purge_retired_caches(db)

    registered_instances = db.get_instances(with_credential=True)
    _forget_deleted_instances(registered_instances)
    instances = [inst for inst in registered_instances if inst.get("status") != "down"]
    if not instances:
        # "Nothing registered" and "everything registered is down" look the same here and are
        # opposites -- see may_acknowledge_without_pushing().
        if not may_acknowledge_without_pushing(registered_instances):
            # A restart is the ordinary way to land here: the instances exist but the scheduler
            # has them marked down, so this run has nowhere to push *yet*. Leave the flags set
            # and let a later run apply them -- the scheduler re-dispatches when an instance
            # comes back up (healthcheck_job) and again on the APPLY_RETRY_INTERVAL re-arm.
            reason = f"All {len(registered_instances)} registered BunkerWeb instance(s) are down; leaving the changes pending for a later run"
            LOGGER.warning(reason)
            note_deferral(reason)
            sys_exit(0)

        LOGGER.warning("No BunkerWeb instances registered; nothing to push")
        acknowledge_changes(db, metadata_snapshot, "no instances registered")
        sys_exit(0)

    if target_hostnames:
        instances = [inst for inst in instances if inst.get("hostname") in target_hostnames]
        if not instances:
            LOGGER.warning(f"No live targets matched {sorted(target_hostnames)}; nothing to push")
            sys_exit(0)

    # `_build_api_caller` has no caller for such a row. It is taken out before anything is armed, sent or promoted, so it is never counted as delivered
    # and every other instance stays paired with its own answer (`zip(instances, api_caller.apis)`). The warning naming it is `try_from_instance`'s.
    unusable_instances = [inst for inst in instances if API.try_from_instance(inst, logger=LOGGER) is None]
    if unusable_instances:
        instances = [inst for inst in instances if inst not in unusable_instances]
        unusable_names = ", ".join(str(inst.get("hostname")) for inst in unusable_instances)
        if not instances:
            reason = f"{unusable_names} did not receive the push (unusable API port); no other instance to push to, a re-push is still owed"
            LOGGER.warning(f"Not pushing: {reason}")
            note_deferral(reason)
            sys_exit(0)

    # One writer at a time owns a publication, from here to the end of the run: the worker's job-driven cache push sends the same
    # instances their cache and reloads them, and two writers that interleave cannot be ordered afterwards (the state of an instance
    # would record the cache of whichever promoted last, not the one its last confirmed reload loaded). Taken BEFORE the states
    # are read, so what a restore puts back is what the other writer left. Nothing was sent yet when it cannot be taken.
    try:
        publication.enter_context(instance_state.publication_lock(CONFIRMED_SET_PATH))
    except instance_state.StateRootError as exc:
        # Only a link planted after the check at the start of the run: that check is the one that normally reports it.
        _refuse_state_root(exc)
    except instance_state.StateLockError as exc:
        # Not `_refuse`: the tests of this branch replace `sys_exit` in the namespace they run the statement in.
        LOGGER.error(
            f"Not pushing: another publication (the worker's cache push) still owns the instances: {exc}. Nothing was sent; the next dispatch pushes again"
        )
        instance_state.note_refusal(
            f"Not pushing: another publication (the worker's cache push) still owns the instances ({instance_state.row_cause(exc)}). Nothing was sent; the next dispatch pushes again"
        )
        sys_exit(2)

    # What a restore puts back, per instance: its last confirmed state. Read BEFORE anything below rewrites the worker's
    # directories. An instance with none is warned about and pushed all the same (see `_recovery_states`).
    states = _recovery_states(instances)

    custom_configs_materialized = _materialize_custom_configs(db)
    _materialize_plugins(db, EXTERNAL_PLUGINS_PATH, pro=False)
    _materialize_plugins(db, PRO_PLUGINS_PATH, pro=True)
    caches_materialized = _materialize_caches(db)

    # Runtime output is private even on Linux/AIO, where /etc/nginx is shared with nginx.
    render_dir = TemporaryDirectory(prefix="bw-render-")
    rendered_path = Path(render_dir.name)
    if not _render_nginx_configs(rendered_path):
        LOGGER.error("Aborting push: NGINX config rendering failed")
        sys_exit(2)

    api_caller = _build_api_caller(instances)

    capture_dir = _new_capture()
    # BEFORE anything is sent: every host's eligibility record goes pending for this run (the generation it names can be put back by this run alone, and only after its put-back is
    # confirmed is it plain again), so a kill at any later point, whichever host is being built, leaves no host with an older state eligible.
    _PUBLICATION_OWNER = instance_state.Owner()
    _begin_publications(instances, _PUBLICATION_OWNER)
    # From the first byte sent until the candidate is confirmed, or the accepted files are back: an exception in between
    # (the handler at the end of this block) puts them back too, whatever raised it.
    unrestored = True
    owed_push = _claim_owed_push(client)
    push_ok = _publish(api_caller, instances, rendered_path, capture_dir)
    if not push_ok:
        unreached_instances = _tolerated_push_failures(instances)
    if unreached_instances:
        # The setting is the operator's say-so to go on without them, not to call them up to date: the change flags stay raised (nothing below acknowledges), so the next dispatch pushes to them again.
        names = ", ".join(str(instance.get("hostname")) for instance in unreached_instances)
        LOGGER.warning(f"{names} did not receive the configuration (IGNORE_FAIL_SENDING_CONFIG is set): reloading the other instance(s) without it")
        left_mixed = _undo_partial_push(states, unreached_instances)
        if left_mixed:
            LOGGER.error(f"Left with an incomplete tree after the failed push: {', '.join(str(inst.get('hostname')) for inst in left_mixed)}")
            _mark_failover(db, left_mixed)
        instances = [instance for instance in instances if instance not in unreached_instances]
        api_caller = _build_api_caller(instances)
        push_ok = True
    if not push_ok:
        LOGGER.error("One or more artifact pushes failed (see per-instance logs above)")
        # A failed install may have left a mixed tree on the instances it reached: put each one's last accepted files back (the
        # old workers keep serving, nothing is reloaded or acknowledged) and retry delivery on the next dispatch.
        left_mixed = _undo_partial_push(states, instances)
        unrestored = False
        if left_mixed:
            LOGGER.error(f"Left with an incomplete tree after the failed push: {', '.join(str(inst.get('hostname')) for inst in left_mixed)}")
            _mark_failover(db, left_mixed)
        sys_exit(2)

    reload_ok, reload_responses = _trigger_reload(api_caller)
    if not reload_ok and _reload_left_applied(reload_responses, api_caller):
        # Only the confirmation timed out. Establish which generation is serving before deciding: if the new one
        # became ready after the window, the reload succeeded late and must be kept and acknowledged like any other.
        LOGGER.warning("The reload was not confirmed in time; asking the instances whether the new generation became ready")
        if _generations_became_ready(api_caller, reload_responses):
            LOGGER.info("The new generation became ready after the confirmation window; keeping it")
            # Decided per host: the slow hosts took the change, a host that never attempted its reload still owes it.
            reload_responses = {
                host: answer if is_not_attempted_reply(answer) else {"status": "success", "msg": "reload confirmed late"}
                for host, answer in reload_responses.items()
            }
            reload_ok = not _reload_not_attempted(reload_responses, api_caller)
        else:
            LOGGER.error("The new generation did not become ready; treating the reload as failed")
    _record_failover(db, reload_responses, fleet=not target_hostnames and not unreached_instances and not unusable_instances)
    if reload_ok:
        unrestored = False
        applied = any(isinstance(answer, dict) and answer.get("msg") == "settings applied without a reload" for answer in reload_responses.values())
        LOGGER.info("Push completed successfully, applied without a reload" if applied else "Push and reload completed successfully")
        _forget_failed_reloads(client, change_fingerprint)
        try:
            # What each instance was SENT is what it now runs: promote the capture, per instance. That is also how an instance
            # that had no recovery copy gets one. An instance whose set cannot be built loses the older one (it predates this
            # generation): the next run warns that it has none.
            _remember_confirmed_set(capture_dir, instances)
        except (OSError, ValueError) as exc:
            LOGGER.warning(f"Could not keep the confirmed state for a later restore: {exc}")
        # Exit 0 also covers lease skips and deferrals; only confirmed delivery can acknowledge changes.
        if not caches_materialized:
            # The cache publication lock was not free within its budget, so the cache pushed above is
            # the previous disk tree, not the database's. Acknowledging would clear the flag with
            # nothing left to re-raise it; leave it raised so the next run rewrites the cache.
            reason = "the job cache could not be rewritten (cache publication lock unavailable); a re-push is still owed"
            LOGGER.warning(f"Not acknowledging the changes: {reason}")
            note_deferral(reason)
        elif unreached_instances:
            reason = (
                f"{', '.join(str(instance.get('hostname')) for instance in unreached_instances)} did not receive the push "
                "(IGNORE_FAIL_SENDING_CONFIG is set); a re-push is still owed"
            )
            LOGGER.warning(f"Not acknowledging the changes: {reason}")
            note_deferral(reason)
        elif unusable_instances:
            reason = f"{unusable_names} did not receive the push (unusable API port); a re-push is still owed"
            LOGGER.warning(f"Not acknowledging the changes: {reason}")
            note_deferral(reason)
        elif _UNWRITTEN:
            reason = f"could not write {', '.join(_UNWRITTEN)} (see the log above), the previous files were kept; a re-push is still owed"
            LOGGER.warning(f"Not acknowledging the changes: {reason}")
            note_deferral(reason)
        elif not custom_configs_materialized:
            # CUSTOM_CONFIGS_DRIFT=refuse wrote NOTHING from the database into the custom configs
            # folder -- not merely the drifted file -- so whatever raised `custom_configs_changed`
            # has not reached the instances. Acknowledging here would clear the flag with nothing
            # left to re-raise it and the change would be lost until an unrelated one came along.
            reason = "custom configs were held back by CUSTOM_CONFIGS_DRIFT=refuse; resolve the drift reported above, a re-push is still owed"
            LOGGER.warning(f"Not acknowledging the changes: {reason}")
            note_deferral(reason)
        else:
            acknowledge_changes(db, metadata_snapshot, "pushed and reloaded")
            if not target_hostnames:
                _settle_owed_push(client, db, owed_push)
    elif _reload_not_attempted(reload_responses, api_caller):
        # No HUP was sent on at least one host (its preflight ran out of its time budget) and no host refused or stayed
        # unconfirmed: nothing was applied there and nothing was refused. Restoring would push the old tree over a
        # configuration that was never tried, marking failover would blame it, and counting it would spend the retry
        # budget of a change that has not failed yet. Leave the changes pending, unacknowledged, for the next dispatch.
        reason = "the reload was not attempted (the instance's preflight ran out of time); nothing was applied or refused, a re-push is still owed"
        LOGGER.warning(f"Not restoring, not counting a failure: {reason}")
        # Only a run that ends 0 shows this as a deferral (worker/tasks.py reads the reason for a success only): a failed
        # put-back below ends 2, which the job history shows as a failed run.
        note_deferral(reason)
        # The candidate files are already in the live directories of those hosts, and a restart there would load them
        # without any test. Put the last accepted ones back (no reload); the hosts that did reload keep the new ones.
        try:
            # The hosts that DID reload run the new generation now: what they were sent is their confirmed state.
            confirmed_hosts = _confirmed_instances(instances, api_caller, reload_responses)
            if confirmed_hosts:
                _remember_confirmed_set(capture_dir, confirmed_hosts)
        except Exception as exc:
            LOGGER.warning(f"Could not keep the confirmed state for a later restore: {exc}")
        try:
            put_back = _restore_deferred_hosts(states, api_caller, instances, reload_responses)
        except Exception as exc:
            LOGGER.error(f"Could not put the last accepted files back on the deferred hosts: {exc}")
            put_back = False
        unrestored = False
        if not put_back:
            # Not a clean deferral any more: a restart of a deferred host would load the candidate nobody tested. The
            # changes stay pending (nothing is acknowledged here) so the next dispatch pushes again, and the run reports
            # a failure instead of 0 so the caller and the job history show it. It is not a failed reload: the retry
            # budget is not spent on it.
            LOGGER.error("The last accepted files could not be put back on the deferred host(s): the candidate files stay there until the next push")
            status = 2
    else:
        LOGGER.error("Reload failed on at least one instance")
        status = 2
        # Counted whatever happens next (restored, failover, or an unconfirmed generation): the changes stay
        # pending and the scheduler re-dispatches this push, which must not repeat the same full reload forever.
        _note_failed_reload(client, change_fingerprint)
        failed = _restore_from_snapshots(states, instances)
        unrestored = False
        if not failed:
            LOGGER.warning("Successfully restored previous configuration after reload failure")
        else:
            LOGGER.error(f"Failover restore failed for {', '.join(str(inst.get('hostname')) for inst in failed)}; marking them as failover")
            _mark_failover(db, failed)

    # Return 2 on a failed apply, even if failover restored service. Never return 1: the legacy
    # ret==1 / _request_reload_debounced path in worker.tasks would otherwise
    # double-fire a cache push + reload that we already performed here.
    if status == 0:
        sys_exit(0)
    sys_exit(status)
except SystemExit:
    raise
except instance_state.CacheLinkError as e:
    # Before any instance was contacted (the purge runs at the start): nothing to put back, and no crash to report.
    _refuse(
        f"Not pushing: {e}. Nothing was sent; the next dispatch pushes again",
        "Not pushing: a plugin directory of the live cache is a symbolic link, and a retired private key behind it would be captured and pushed to every instance. "
        "Nothing was sent; the next dispatch pushes again",
    )
except BaseException as e:
    LOGGER.error(f"push-configs crashed: {type(e).__name__}: {e}\n{format_exc()}")
    if unrestored:
        # Instances were pushed and nothing confirmed or restored them: whatever raised this, the accepted files go back.
        _roll_back_after_crash(db, states, instances)
    sys_exit(2)
finally:
    if _PUBLICATION_OWNER is not None:
        try:
            _say_unsettled([*instances, *unreached_instances])
        except Exception as exc:  # the row loses a sentence, never the exit code
            LOGGER.warning(f"Could not say which hosts may still have an older recovery copy eligible: {exc}")
        try:
            # A failed push, a put-back, an instance left out: no reload of ours ended their hold.
            _build_api_caller([*instances, *unreached_instances]).end_publication()
        except Exception as exc:
            LOGGER.debug(f"Could not release the instances of this publication: {exc}")
    publication.close()
    if capture_dir is not None:
        # The capture is a second copy of everything this run sent, secrets included: it never outlives the run.
        _close_capture(capture_dir)
        rmtree(capture_dir, ignore_errors=True)
    for temporary in (render_dir, _OUTGOING):
        if temporary is None:
            continue
        try:
            temporary.cleanup()
        except OSError as exc:
            LOGGER.warning(f"Could not remove the temporary render or custom configurations: {exc}")
    if _LEASE is not None:
        _LEASE.release()
