#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from fcntl import LOCK_EX, LOCK_NB, LOCK_UN, flock
from gzip import GzipFile
from json import dumps as json_dumps
from inspect import currentframe, getframeinfo
from io import BytesIO
from logging import Logger
from os import O_CREAT, O_RDWR, close as os_close, getenv, open as os_open, replace as os_replace
from os.path import sep
from pathlib import Path
from shutil import rmtree
from stat import S_IMODE
from tarfile import open as tar_open
from tempfile import NamedTemporaryFile
from threading import Lock
from traceback import format_exc
from typing import Any, Dict, Iterable, List, Literal, Optional, Tuple, Union
from time import monotonic, sleep, time

from common_utils import bytes_hash, file_hash
from instance_state import backup_target, staged_set_target, staged_target  # type: ignore
from cache_restore import (  # type: ignore
    ATOMIC_TMP_SUFFIX,
    cache_tree,
    checked_cache_path,
    checked_folder_target,
    is_preserved,
    recover_directory,
    restore_directory,
    transaction_markers,
    write_atomic as _write_atomic,
)

LOCK = Lock()
EXPIRE_TIME = {
    "hour": timedelta(hours=1).total_seconds(),
    "day": timedelta(days=1).total_seconds(),
    "week": timedelta(weeks=1).total_seconds(),
    "month": timedelta(days=30).total_seconds(),
}


# `ATOMIC_TMP_SUFFIX` moved to `cache_restore` with the writer itself (dev 63a7f6a4d) and is
# re-exported here: `jobs` is what every job script and test imports.
# How long a temporary may exist before the sweep treats it as an orphan of a killed process rather
# than someone else's write in progress. A leaked temporary is not harmless: the cache is shipped to
# instances as a tar of this directory, so it would travel with it.
ATOMIC_TMP_GRACE_SECONDS = 300
# What an older build moved a withdrawn file to, beside it. Nothing creates it any more (see `_take_out`); `reconcile_withdrawals` clears what it left, and the
# cache push never archives the name.
PENDING_DELETE_SUFFIX = ".pending-delete"

# The root of the cache tree, and the lock that keeps it still while it is being published.
#
# `POST /cache` publishes by REPLACING every top-level entry of the destination with the archive's
# copy (`api.lua`'s /confs handler -> `pushswap.swap`), and on a co-located deployment -- the Linux
# package, all-in-one -- that destination IS this directory. A job write that lands between the tar
# being built and the swap completing is therefore renamed into `.bw-trash` and deleted: the row is
# in the database, the file is gone from disk, and the job reported success. Seen live on the Linux
# `customcert` action, where `customcert/default-server/cert.pem` was written at 11:10:51 into an
# in-flight push; the swap rolled the directory back, the three reloads that followed all logged
# "No such file or directory", and the instance served the internal self-signed certificate instead
# of the operator's -- `custom-cert` is `every: day`, so until the next run or the next restore.
#
# `cache_file`, `del_cache` and `restore_cache` take this lock, and
# `src/worker/tasks.py::_request_reload_debounced` holds it across `send_files` -- which returns
# only once the instance has swapped -- so no write THROUGH THIS API can land inside that window.
# It is the cache API that is covered, not the cache tree: a job writing into its `job_path`
# directly is still exposed, and the live example is Let's Encrypt, whose certbot runs are handed
# `--config-dir /var/cache/bunkerweb/letsencrypt/etc` (`core/letsencrypt/jobs/letsencrypt_utils.py:35-36`,
# `certbot-new.py:690`) and write there for minutes at a time. Co-location is what makes the loss
# permanent, and it is also what makes a plain `flock` enough: the only writers a swap can destroy
# are the ones on the pushing host.
#
# Reserved `.bw-` prefix on purpose: `pushswap.is_reserved` skips those entries, so the swap never
# replaces this file and every process keeps flocking the same inode. The counter-example is in the
# tree already: `letsencrypt_consistency.py`'s `.letsencrypt-cache-write.lock` carries no reserved
# prefix, so every co-located `/cache` swap renames the archive's copy over it and its holders end
# up on different inodes.
CACHE_PATH = Path(sep, "var", "cache", "bunkerweb")
CACHE_PUBLICATION_LOCK_NAME = ".bw-cache-publish.lock"
# A bounded wait, not a promise to outlast a push: the network phases alone can take
# 3 * (5 s connect + 120 s body write + 120 s read) + 4 s retries = 739 s, before tar
# creation. If the 600 s deadline expires, callers must fail without writing or publishing.
CACHE_PUBLICATION_LOCK_WAIT = 600


def _stage_file(target: Path, data: bytes) -> Path:
    """Write `data` to a temporary name beside `target` (`.<name>.set.<8 characters>.bw-tmp`), with the mode `target` has, ready to be renamed over it.

    The `.set.` part says that `Job.cache_files` made it: it only does so under the cache publication lock, so `repair_interrupted_sets` (which runs under
    that lock) knows any it meets is the orphan of a process that died inside a set, which no other temporary (a plain `write_atomic`) tells."""
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = S_IMODE(target.lstat().st_mode) if target.exists() else None
    with NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.set.", suffix=ATOMIC_TMP_SUFFIX, delete=False) as tmp:
        staged = Path(tmp.name)
        tmp.write(data)
        tmp.flush()
    if mode is not None:
        staged.chmod(mode)
    return staged


def _holds(target: Path, data: bytes) -> bool:
    """Whether `target` is a regular file holding exactly `data`."""
    try:
        return target.is_file() and not target.is_symlink() and target.read_bytes() == data
    except OSError:
        return False


def _take_out(path: Path) -> Optional[Tuple[bytes, int]]:
    """Remove one cache file and keep its bytes and mode in memory, so a refused deletion can put it back.

    The copy must not sit beside the file: the cache directory is archived whole and shipped to every instance, so a backup left there by a killed run would
    ship the key it was meant to protect. A kill between this and the database commit leaves the row without its file, which the next run's restore writes
    back (or the retry withdraws again); a kill after the commit leaves nothing."""
    if not path.is_file():
        return None
    kept = (path.read_bytes(), S_IMODE(path.lstat().st_mode))
    path.unlink()
    return kept


def _put_back(path: Path, kept: Tuple[bytes, int]) -> None:
    _write_atomic(path, kept[0])
    path.chmod(kept[1])


class CachePublicationLockError(RuntimeError):
    """The cache must not be written or published without its publication lock."""


def _open_cache_publication_lock(logger: Optional[Logger]):
    try:
        # A missing publication source must stay missing: creating an empty tree here
        # would let send_files replace the instance's cache with an empty archive.
        return os_open(CACHE_PATH.joinpath(CACHE_PUBLICATION_LOCK_NAME).as_posix(), O_CREAT | O_RDWR, 0o660)
    except InterruptedError:
        raise
    except (OSError, ValueError) as e:
        raise CachePublicationLockError(f"Could not open the cache publication lock: {e}") from e


@contextmanager
def cache_publication_lock(logger: Optional[Logger] = None, *, timeout: Optional[float] = None):
    """Serialise cooperating cache writers and worker reload pushes, or fail closed."""
    budget = CACHE_PUBLICATION_LOCK_WAIT if timeout is None else timeout
    fd = _open_cache_publication_lock(logger)
    held = False
    try:
        deadline = monotonic() + max(budget, 0)
        while True:
            try:
                flock(fd, LOCK_EX | LOCK_NB)
                held = True
                break
            except BlockingIOError as e:
                if monotonic() >= deadline:
                    raise CachePublicationLockError(f"Could not take the cache publication lock within {budget}s") from e
                sleep(0.05)
            except InterruptedError:
                raise
            except OSError as e:
                raise CachePublicationLockError(f"Could not take the cache publication lock: {e}") from e
        yield True
    except CachePublicationLockError as e:
        if logger:
            logger.warning(str(e))
        raise
    finally:
        if held:
            with suppress(OSError):
                flock(fd, LOCK_UN)
        with suppress(OSError):
            os_close(fd)


class CacheRepairError(CachePublicationLockError):
    """An interrupted set could not be made whole, so the cache must not be copied out. A `CachePublicationLockError` for the callers: the cache is neither
    written nor published, and the existing handling of that error (fail the push, keep it owed) is the right one."""


def repair_interrupted_sets(db, logger: Optional[Logger] = None) -> List[str]:
    """Make every per-service set the database knows whole again on disk. THE CALLER HOLDS THE CACHE PUBLICATION LOCK.

    A process killed between the steps of `Job.cache_files` or `Job.del_caches` leaves part of a set (`key.pem` without `cert.pem`, a certificate beside the
    previous key) and the kernel releases its lock, so the next holder could copy the cache out with that half in it. Both push paths run this first, in the same
    hold of the lock that copies, so that nothing is captured, sent or kept before it:

    - a `.<name>.set.<8 characters>.bw-tmp` is what `cache_files` stages, only under this lock: met here it is an orphan. The rows are the truth, so its target is
      rewritten from the row when the bytes differ (a commit happened, a rename did not), and the temporary goes whether there is a row or not;
    - a row (of a service or of the plugin's root directory, not a directory archive) whose file is missing is rewritten from the row: that is what a withdrawal killed before its commit leaves.
      A file that stays without a row after a committed withdrawal cannot exist: the files are taken out before the rows go.

    Returns the relative paths it rewrote. Raises `CacheRepairError` when the rows cannot be read or a file cannot be rewritten: copying a half set is worse than not
    copying."""
    if db is None:
        # A worker without a database persists nothing and no job of it can have written a set: there are no rows to settle against.
        if logger:
            logger.warning("No database to settle interrupted cache sets against, copying the cache as it is")
        return []
    if not callable(getattr(db, "get_jobs_cache_files", None)):
        if logger:
            logger.warning("The database cannot list cache rows, copying the cache as it is")
        return []
    try:
        rows = db.get_jobs_cache_files(with_data=False)
    except BaseException as error:
        raise CacheRepairError(f"Could not list the cache rows to settle interrupted sets: {type(error).__name__}") from error
    if not isinstance(rows, list):
        # `get_jobs_cache_files` returns a list or raises; anything else is no listing to judge a set by.
        if logger:
            logger.warning("The database gave no list of cache rows, copying the cache as it is")
        return []
    # ONE spelling of the root for the rows, the walk and the rewrites: the resolved one. The images link `/var/cache/bunkerweb` to `/data/cache`, and
    # `checked_cache_path` (which every row and every write goes through) answers with the resolved path; indexing the rows under that and walking the link meant
    # that no staged file was ever found in `stored`, and `relative_to` of a rewritten path raised `ValueError`.
    root = CACHE_PATH.resolve()
    stored: Dict[Path, Dict[str, Any]] = {}
    for row in rows:
        plugin_id, service_id, name = row.get("plugin_id"), row.get("service_id") or "", row.get("file_name") or ""
        # A row without a service id is a file of the plugin's root directory (the default-server override of `custom-cert.py`), judged by the same rules. A row
        # of a directory archive (`folder:` / `.tgz`) is not a file the repair rewrites, wherever it sits.
        if not (plugin_id and name) or name.startswith("folder:") or name.endswith(".tgz"):
            continue
        try:
            stored[checked_cache_path(root / plugin_id, service_id, name)] = row
        except ValueError:
            continue

    repaired: List[str] = []

    def stored_bytes(row: Dict[str, Any]) -> Optional[bytes]:
        data = db.get_job_cache_file(
            row["job_name"], row["file_name"], service_id=row["service_id"], plugin_id=row["plugin_id"], with_info=False, with_data=True
        )
        data = data.get("data") if isinstance(data, dict) else data
        if data is not None and not isinstance(data, bytes):
            raise CacheRepairError(f"Could not read the row of {row['service_id']}/{row['file_name']}")
        return data

    def rewrite(path: Path, data: bytes, reason: str) -> None:
        shown = path.relative_to(root).as_posix()
        try:
            _write_atomic(path, data)
        except OSError as error:
            raise CacheRepairError(f"Could not rewrite {shown} from its row: {error}") from error
        repaired.append(shown)
        if logger:
            logger.warning(f"Rewrote {shown} from its row: {reason}")

    try:
        plugin_dirs = [directory for directory in root.iterdir() if directory.is_dir() and not directory.is_symlink()]
    except OSError:
        plugin_dirs = []

    def settle_staged(directory: Path) -> bool:
        """Settle the `.set.` files of one directory against the rows; True when it removed one."""
        cleaned = False
        for file in list(directory.iterdir()):
            target_name = staged_set_target(file.name)
            if target_name is None or file.is_symlink() or not file.is_file():
                continue
            target = directory / target_name
            if (row := stored.get(target)) is not None and (data := stored_bytes(row)) is not None:
                if not target.is_file() or target.read_bytes() != data:
                    rewrite(target, data, "the set was interrupted")
            file.unlink(missing_ok=True)  # only once its target is settled: a failed rewrite above keeps the marker for the next attempt
            cleaned = True
        return cleaned

    for plugin_dir in plugin_dirs:
        settle_staged(plugin_dir)  # the sets stored without a service id live in the plugin's own directory
        for service_dir in [entry for entry in plugin_dir.iterdir() if entry.is_dir() and not entry.is_symlink()]:
            if settle_staged(service_dir) and not any(service_dir.iterdir()):
                rmtree(service_dir, ignore_errors=True)
    for path, row in stored.items():
        if not path.is_file() and not path.is_symlink() and (data := stored_bytes(row)) is not None:
            rewrite(path, data, "the file was missing")
    return repaired


# The Redis set the worker drains. Defined here and imported by src/worker/tasks.py rather than
# duplicated: two literals that drifted apart would not error anywhere -- one side would write a key
# the other never reads, and the change flag would stay pinned while the set grew.
RELOAD_ACK_PENDING_KEY = "bw:reload_pending_acks"

# What the job just deferred, waiting for the worker to publish it.
#
# A job cannot reach the broker itself: the worker strips CELERY_BROKER_URL from every job env
# (jobs include third-party plugin code, and the URL carries credentials), so a job's own client
# falls back to redis://localhost, which a split-container worker refuses -- the deferral then
# failed on every run and the feature was inert. Jobs run in-process in the worker, so hand the
# payload over through this module and let `_publish_deferred_acks` ship it.
_PENDING_ACKS: List[str] = []


def drain_pending_acks() -> List[str]:
    """Take what the job that just ran deferred. Worker side."""
    drained = _PENDING_ACKS.copy()
    _PENDING_ACKS.clear()
    return drained


def defer_change_acknowledgement(keys: Tuple[str, ...], snapshot: Dict[str, Any], logger: Logger) -> str:
    """Hand a change acknowledgement to whoever performs the next successful push and reload.

    A job that writes files and requests a reload (exit 1) has not delivered anything yet: the push
    to the instances happens later, in the worker. Clearing its change flag on the way out records a
    delivery that may still fail, and nothing re-dispatches it -- the instances then keep serving the
    previous material with only a successful job run as evidence. Enqueue it instead; the worker
    applies it once the instances have the files and have reloaded, and leaves it queued otherwise.

    Returns an error string, empty when the acknowledgement was queued.
    """
    # Everything below stays inside the try: this runs on a job's way out, and a caller that hands
    # in something unexpected must get an error string back, not an exception that replaces the
    # job's own exit status.
    try:
        # Only scalars survive JSON. That is fine for the watermarks clear_applied_changes
        # compares -- until a caller defers a key whose watermark is not one: `plugins_config`
        # carries {plugin_id: last_config_change}, and silently dropping it would make the clear
        # match nothing, report success, and lose the flag forever. Refuse instead of degrading.
        serializable: Dict[str, Any] = {}
        for key, value in snapshot.items():
            if isinstance(value, datetime):
                serializable[key] = value.isoformat()
            elif value is None or isinstance(value, (bool, str, int, float)):
                serializable[key] = value
            elif any(key in (f"{k}_changed", f"last_{k}_change") for k in keys):
                return f"cannot defer {key}: {type(value).__name__} does not survive the broker, and dropping it would silently no-op the acknowledgement"

        _PENDING_ACKS.append(json_dumps({"keys": list(keys), "snapshot": serializable}))
        logger.info(f"Deferred the {list(keys)} acknowledgement until the configuration reaches the instances")
    except BaseException as e:
        logger.debug(format_exc())
        return str(e)

    return ""


# What the job that just ran asked to have re-dispatched, waiting for the worker to queue it.
#
# Same constraint as `_PENDING_ACKS` above -- a job cannot reach the broker, so it hands the
# request over through this module -- plus one of its own: a job whose precondition is not met yet
# must NOT wait for it in place. Waiting holds a slot of its lane (the heavy one has a single slot
# by default, `src/worker/entrypoint.sh`), and a job waiting there for a push blocks the very push
# it is waiting for. So the job returns immediately and leaves the re-run here.
_PENDING_REQUEUE: List[Dict[str, Any]] = []

# How many times the worker honours one dispatch's requeue chain, whatever the job asks for. Jobs
# include third-party plugin code, so the bound is enforced worker-side; the constant lives here so
# a job can see the budget it is spending and decide what to do when it runs out.
MAX_JOB_REQUEUES = 20

# Environment variable the worker sets to tell the job which deferral of this dispatch it is on.
JOB_REQUEUE_COUNT_ENV = "BW_JOB_REQUEUE_COUNT"


def job_requeue_count() -> int:
    """How many times this dispatch has already been deferred. 0 on its first run."""
    try:
        return max(0, int(getenv(JOB_REQUEUE_COUNT_ENV, "0")))
    except ValueError:
        return 0


def can_requeue() -> bool:
    """Whether anything will actually pick up a `request_requeue`.

    The worker sets `JOB_REQUEUE_COUNT_ENV` on every job it runs, including the first. Absent, the
    job is running with no dispatcher behind it -- a manual invocation, a future caller that runs
    jobs in-process -- and deferring there means doing nothing and never coming back. A job must
    gate on this before choosing to defer instead of doing its work.
    """
    return getenv(JOB_REQUEUE_COUNT_ENV) is not None


def drain_requeue_request() -> Optional[Dict[str, Any]]:
    """Take the re-run the job that just ran asked for, if any. Worker side.

    Always drained, even when the job failed, so a request cannot leak into whatever runs next in
    the same worker child.
    """
    request = _PENDING_REQUEUE[-1] if _PENDING_REQUEUE else None
    _PENDING_REQUEUE.clear()
    return request


# How many new runs one dispatch may hand its unfinished work to (`request_requeue(..., progress=True)`). Apart from the deferral budget above: each of those
# runs did part of the work, so hundreds of certificates need hundreds of them.
MAX_JOB_CONTINUATIONS = 10000

# What the previous run of this chain handed to this one. The worker sets it before each job, through this module like the request itself.
_REQUEUE_STATE: Dict[str, Any] = {}


def set_requeue_state(state: Optional[Dict[str, Any]]) -> None:
    """Worker side: what `job_requeue_state` answers to the job about to run."""
    _REQUEUE_STATE.clear()
    if isinstance(state, dict):
        _REQUEUE_STATE.update(state)


def job_requeue_state() -> Dict[str, Any]:
    """The `state` the previous run passed to `request_requeue`, empty on a new dispatch."""
    return _REQUEUE_STATE.copy()


def request_requeue(delay_seconds: int, reason: str, logger: Logger, *, state: Optional[Dict[str, Any]] = None, progress: bool = False) -> None:
    """Ask for this job to be dispatched again in `delay_seconds`, and return NOW.

    `reason` is logged at WARNING rather than DEBUG on purpose. A job that defers has, from the
    outside, done nothing -- exactly like a job with nothing to do -- so a quiet deferral turns a
    precondition that never becomes true (one instance permanently down, say) into a job that
    silently never runs. The reason and the remaining budget have to be in the log for that state
    to be diagnosable at all.

    The caller keeps its own exit status: this only queues the re-run.

    `state` is JSON the next run reads with `job_requeue_state`; without it, that run gets what this one got. `progress` says this run did part of the work and the
    next one does the rest: it spends none of the deferral budget. A new dispatch of the same job does not stop the continuations still queued.
    """
    if progress:
        logger.warning(f"Continuing in a new run in {delay_seconds}s: {reason}")
    else:
        remaining = MAX_JOB_REQUEUES - job_requeue_count()
        logger.warning(f"Deferring this run by {delay_seconds}s: {reason} (deferrals left: {max(0, remaining - 1)})")
    request = {"delay": max(1, int(delay_seconds)), "reason": reason}  # noqa: FURB123 — third-party job scripts may pass a string
    _PENDING_REQUEUE.append(request | {"state": state, "progress": progress})


# Why a job that exited 0 left its change flags raised instead of applying them (e.g.
# push-configs finding every registered instance down) -- waiting for the worker to record it
# against the run. Same constraint as `_PENDING_ACKS`/`_PENDING_REQUEUE` above: the job cannot see
# its own `Jobs_runs` row, that is written by `execute_job` after the job process has already
# exited, so the reason has to cross through this module instead.
_PENDING_DEFERRAL_REASON: List[str] = []

# Marks a `Jobs_runs.error` value as a deferral reason rather than a failure reason. A deferred
# run is recorded `success=True` -- nothing broke, the flags are still raised for the next
# dispatch to retry -- so a plain "error is set" check cannot tell it apart from a real failure,
# and a successful run otherwise never sets `error` at all. The UI switches on this prefix to
# render the distinct "waiting for an instance" state instead of either.
JOB_DEFERRAL_PREFIX = "deferred: "


def note_deferral(reason: str) -> None:
    """Record why a run that is about to exit 0 left its change flags pending instead of applying them.

    Call this right before the job exits, on the branch where a precondition -- not an error --
    stopped it from doing the work it was dispatched for. The caller keeps logging its own
    message; this only hands the same reason to the worker so the run row can say more than
    "succeeded, changed nothing".
    """
    _PENDING_DEFERRAL_REASON.append(reason)


def drain_deferral_reason() -> Optional[str]:
    """Take the deferral reason the job that just ran recorded, if any. Worker side.

    Always drained, even when the job failed, so a reason left by a job that then raised cannot
    leak into whatever the same worker child runs next.
    """
    reason = _PENDING_DEFERRAL_REASON[-1] if _PENDING_DEFERRAL_REASON else None
    _PENDING_DEFERRAL_REASON.clear()
    return reason


class Job:
    def __init__(self, logger: Logger, job_path: Optional[Union[str, Path]] = None, db=None, *, deprecated: bool = False):
        """Initialize Job class."""
        if job_path:
            job_path = Path(job_path)
            plugin_id = job_path.parent.parent.name
            job_name = job_path.stem
        else:
            frame = currentframe()
            if not frame:
                raise ValueError("frame could not be determined.")

            source_path = Path(getframeinfo(frame.f_back).filename)

            if not source_path.exists():
                raise ValueError("source_file could not be determined.")

            plugin_id = source_path.parent.parent.name
            job_name = source_path.stem

        if not job_name:
            raise ValueError("Could not determine job name.")

        # Set job_path and job_name
        self.job_path = Path(sep, "var", "cache", "bunkerweb", plugin_id)
        self.job_name = job_name

        # Additional validation for job_path
        if self.job_path == Path(sep, "var", "cache", "bunkerweb"):
            raise ValueError("Could not determine job path. Ensure passed_plugin_id is valid.")

        self.job_path.mkdir(parents=True, exist_ok=True)

        self.db = db
        if not self.db:
            from Database import Database  # type: ignore

            self.db = Database(logger, sqlalchemy_string=getenv("DATABASE_URI"))
        self.logger = logger or self.db.logger

        # Tracks whether the most recent cache restore succeeded. Callers that subsequently
        # re-cache their on-disk state (e.g. certbot-new / certbot-renew) MUST check this
        # flag before overwriting the DB — otherwise a failed restore + successful re-cache
        # silently wipes the good cached data from both disk and DB.
        self.restore_ok = True

        if not deprecated:
            try:
                self.reconcile_withdrawals()
            except BaseException as e:
                self.logger.error(f"Exception while settling interrupted withdrawals in Job.__init__ for plugin '{self.job_path.name}': {e}")
            try:
                db_metadata = self.db.get_metadata()
                if not isinstance(db_metadata, str) and not db_metadata["scheduler_first_start"]:
                    self.restore_ok = self.restore_cache(manual=False)
            except BaseException as e:
                # Any unexpected failure during auto-restore must fail closed so that
                # downstream re-caching guards still hold — a crash here would have
                # skipped the guards entirely and left job scripts thinking restore_ok
                # was still the default True.
                self.restore_ok = False
                self.logger.error(f"Exception while auto-restoring cache in Job.__init__ for plugin '{self.job_path.name}': {e}")

    def restore_cache(self, *, job_name: str = "", plugin_id: str = "", manual: bool = True) -> bool:
        """Restore job cache files from database.

        Under the publication lock like every other writer here: a restore rewrites the whole plugin
        directory, and a `/cache` push landing in the middle of it rolls the tree back to the copy
        its tar holds (see `cache_publication_lock`).
        """
        try:
            with cache_publication_lock(self.logger):
                return self._restore_cache(job_name=job_name, plugin_id=plugin_id, manual=manual)
        except CachePublicationLockError:
            return False

    def _restore_cache(self, *, job_name: str = "", plugin_id: str = "", manual: bool = True) -> bool:
        ret = True
        job_name = job_name or self.job_name
        # Sibling paths protect their files from the sweep; only this job needs its blobs.
        job_cache_files = self.db.get_jobs_cache_files(plugin_id=plugin_id or self.job_path.name, data_job_name=job_name)  # type: ignore
        plugin_cache_files = set()
        ignored_dirs = set()

        crs_manifest = None
        crs_archive_name = f"folder:{self.job_path / 'crs/plugins'}.tgz"

        if self.job_path.name == "modsecurity" and job_name == "download-crs-plugins":
            try:
                with LOCK:
                    recover_directory(self.job_path / "crs/plugins")
            except Exception as e:
                self.logger.error(f"Error recovering CRS plugin publication: {e}")
                return False
            crs_rows = {row["file_name"]: row for row in job_cache_files if row["job_name"] == job_name}
            # The rendered ModSecurity configuration is the intersection of the manifest and the
            # directory, so half a pair renders a plugin set that never existed.
            if ("crs-plugins.json" in crs_rows) != (crs_archive_name in crs_rows):
                self.logger.error("Incomplete CRS plugin cache pair; keeping the existing directory and manifest")
                return False
            crs_manifest = crs_rows.get("crs-plugins.json")

        # Recover all pending swaps before restoring a companion file from the DB.
        for row in job_cache_files:
            if row["job_name"] != job_name or not row["file_name"].endswith(".tgz"):
                continue
            target = self.job_path.joinpath(row["service_id"] or "", row["file_name"]).parent
            try:
                if row["file_name"].startswith("folder:"):
                    target = checked_folder_target(row["file_name"])
                with LOCK:
                    recover_directory(target)
            except Exception as e:
                self.logger.error(f"Error recovering cache directory {target}: {e}")
                return False

        for job_cache_file in job_cache_files:
            cache_path = self.job_path.joinpath(job_cache_file["service_id"] or "", job_cache_file["file_name"])
            plugin_cache_files.add(cache_path)
            # Published by the archive's own transaction below, not on its own: a manifest written
            # here and a directory that then rolls back leave the two out of step.
            if crs_manifest is not None and job_cache_file is crs_manifest:
                continue

            try:
                if job_cache_file["file_name"].endswith(".tgz"):
                    extract_path = cache_path.parent
                    if job_cache_file["file_name"].startswith("folder:"):
                        extract_path = checked_folder_target(job_cache_file["file_name"])
                    if job_cache_file["job_name"] != job_name:
                        ignored_dirs.add(extract_path)
                        ignored_dirs.update(transaction_markers(extract_path))
                        continue
                    with LOCK:
                        # Staged, then renamed into place: an extraction that fails -- or a process
                        # killed mid-restore -- leaves the previous directory untouched instead of
                        # the empty post-rmtree state this code used to publish.
                        if crs_manifest is not None and job_cache_file["file_name"] == crs_archive_name:
                            restore_directory(extract_path, job_cache_file["data"], self.job_path / "crs-plugins.json", crs_manifest["data"])
                        else:
                            restore_directory(extract_path, job_cache_file["data"])
                        ignored_dirs.add(extract_path)
                        ignored_dirs.update(transaction_markers(extract_path))
                        self.logger.debug(f"Restored cache directory {extract_path}")
                    continue
                elif job_cache_file["job_name"] != job_name:
                    continue
                _write_atomic(checked_cache_path(self.job_path, job_cache_file["service_id"] or "", job_cache_file["file_name"]), job_cache_file["data"])
                ignored_dirs.add(cache_path.parent)
                self.logger.debug(
                    "Restored cache file " + ((job_cache_file["service_id"] + "/") if job_cache_file["service_id"] else "") + job_cache_file["file_name"]
                )
            except BaseException as e:
                self.logger.error(
                    "Exception while restoring cache file "
                    + ((job_cache_file["service_id"] + "/") if job_cache_file["service_id"] else "")
                    + job_cache_file["file_name"]
                    + f" :\n{e}"
                )
                ret = False

        with LOCK:
            # An empty row set means the plugin's cache is UNKNOWN, not that everything on disk is
            # unused. The sweep below deletes any file `not in plugin_cache_files`, and with no rows
            # that set is empty, so every file under job_path qualifies while `ret` stays True. For
            # Let's Encrypt that is accounts/, archive/ and the live/ symlinks -- destroyed by
            # deleting one cache row in the web UI, with the job reporting success.
            # (dev reaches the same loss through `startswith(())`; 1.7's sweep is a set membership
            # test, so the expression differs and the outcome does not.)
            if not job_cache_files and self.job_path.is_dir() and any(self.job_path.iterdir()):
                self.logger.warning(f"No cache row for plugin '{self.job_path.name}'; keeping the files already in {self.job_path} instead of clearing them.")
            elif ret and not manual and self.job_path.is_dir():
                # `ret` gates the sweep: a row that failed to restore left the disk holding the
                # previous generation, and sweeping it against a cache set that row is missing
                # from would delete exactly the material the failure preserved.
                # Deepest first: unlink stale non-cached files, then drop only now-empty dirs —
                # never rmtree the job_path root (its children are freshly restored cache dirs).
                for file in sorted(cache_tree(self.job_path), key=lambda p: len(p.parts), reverse=True):
                    if is_preserved(file, ignored_dirs):
                        continue

                    # Another job's in-flight atomic write lives here and is not in
                    # plugin_cache_files, so this sweep used to delete it out from under the writer.
                    # This guard covers the sweep only. `_materialize_caches` in push-configs swaps the whole directory of every
                    # `folder:`/`.tgz` row, and only the Let's Encrypt tree takes a lock of its own for it (letsencrypt_consistency.py),
                    # so a job writing into another such tree can still lose its work.
                    # `_write_atomic` retries three times, which is exactly how many times the
                    # temporary vanished, so the write failed and the instance silently lost the
                    # file -- seen live as "Failed to materialize cache 'asn.mmdb'" while geoip-asn
                    # was restoring into the same directory a second earlier.
                    # The exact name this code makes (`instance_state.staged_target`), never a suffix: a plugin's own `x.bw-tmp` is a cache file. A `.set.` file of
                    # `cache_files` is left to `repair_interrupted_sets`, which judges it against its row under the lock: it may be what a half-done set still needs.
                    if file.is_file() and staged_target(file.name) is not None:
                        if staged_set_target(file.name) is not None:
                            continue
                        try:
                            orphaned = time() - file.stat().st_mtime >= ATOMIC_TMP_GRACE_SECONDS
                        except OSError:
                            continue
                        if orphaned:
                            self.logger.debug(f"Removing orphaned temporary file {file}")
                            file.unlink(missing_ok=True)
                        continue

                    self.logger.debug(f"Checking if {file} should be removed")
                    if (file.is_symlink() or file.is_file()) and file not in plugin_cache_files:
                        self.logger.debug(f"Removing non-cached file {file}")
                        file.unlink(missing_ok=True)
                    elif not file.is_symlink() and file.is_dir() and file != self.job_path and not any(file.iterdir()):
                        self.logger.debug(f"Removing empty directory {file}")
                        rmtree(file, ignore_errors=True)

        return ret

    def get_cache(
        self, name: Union[str, Path], *, job_name: str = "", service_id: str = "", plugin_id: str = "", with_info: bool = False, with_data: bool = True
    ) -> Optional[Union[Dict[str, Any], bytes]]:
        """Get cache file from database or from local cache file."""
        if isinstance(name, Path):
            name = str(name)

        try:
            cache_path = checked_cache_path(self.job_path, service_id, name)
        except ValueError as error:
            self.logger.error(f"Refusing to read cache entry {name!r}: {error}")
            return None
        ret_data = {}
        if cache_path.is_file():
            if with_data and not with_info:
                return cache_path.read_bytes()
            if with_data:
                ret_data["data"] = cache_path.read_bytes()

        if not ret_data:
            return self.db.get_job_cache_file(job_name or self.job_name, name, service_id=service_id, plugin_id=plugin_id or self.job_path.name, with_info=with_info, with_data=with_data)  # type: ignore
        ret_data.update(self.db.get_job_cache_file(job_name or self.job_name, name, service_id=service_id, plugin_id=plugin_id or self.job_path.name, with_info=True, with_data=False) or {})  # type: ignore
        return ret_data

    def is_cached_file(
        self, name: Union[str, Path], expire: Literal["hour", "day", "week", "month"], *, job_name: str = "", service_id: str = "", plugin_id: str = ""
    ) -> bool:
        """Check if cache file is cached and if it's still fresh."""
        if isinstance(name, Path):
            name = str(name)

        is_cached = False
        try:
            cache_info = self.get_cache(name, job_name=job_name, service_id=service_id, plugin_id=plugin_id, with_info=True, with_data=False)
            if isinstance(cache_info, dict) and cache_info.get("last_update"):
                current_time = datetime.now().astimezone().timestamp()
                if current_time < cache_info["last_update"]:
                    return False
                is_cached = current_time - cache_info["last_update"] < EXPIRE_TIME[expire]
        except BaseException:
            is_cached = False
        return is_cached

    def cache_file(
        self,
        name: Union[str, Path],
        file_cache: Union[bytes, str, Path],
        *,
        job_name: str = "",
        service_id: str = "",
        checksum: Optional[str] = None,
        delete_file: bool = True,
        overwrite_file: bool = True,
    ) -> Tuple[bool, str]:
        """Cache file in database and in local cache file."""
        if isinstance(name, Path):
            name = str(name)

        ret, err = True, "success"
        cache_path = self.job_path.joinpath(service_id, name)
        if not name.startswith("folder:"):
            try:
                cache_path = checked_cache_path(self.job_path, service_id, name)
            except ValueError as error:
                return False, str(error)

        if isinstance(file_cache, bytes):
            content = file_cache
        else:
            if isinstance(file_cache, str):
                file_cache = Path(file_cache)
            assert isinstance(file_cache, Path)
            content = file_cache.read_bytes()

        if not checksum:
            checksum = bytes_hash(content)

        # The lock covers the disk write AND the row, because a push that rolls the file back while
        # the row already carries the new checksum leaves the instance without the material and the
        # job's next run believing it is already current.
        try:
            with cache_publication_lock(self.logger):
                if not name.startswith("folder:") and (overwrite_file or not cache_path.is_file()):
                    _write_atomic(cache_path, content)

                try:
                    err = self.db.upsert_job_cache(service_id, name, content, job_name=job_name or self.job_name, checksum=checksum)  # type: ignore
                    if err:
                        ret = False

                    if ret and isinstance(file_cache, Path) and delete_file and file_cache.resolve() != cache_path:
                        file_cache.unlink(missing_ok=True)
                except:
                    return False, f"exception :\n{format_exc()}"
        except CachePublicationLockError as e:
            return False, str(e)
        return ret, err

    def cache_files(self, files: Dict[str, bytes], *, job_name: str = "", service_id: str = "") -> Tuple[bool, str]:
        """Cache files that only make sense together (a certificate and its key) as one unit.

        Every file is first staged beside its target (`_stage_file`), then the rows go to the database in ONE transaction, and only then do the renames follow back
        to back. The rows are the truth: a process killed after the commit leaves the staged files that were not renamed yet, which `repair_interrupted_sets`
        (run under the publication lock before any push copies the cache) rewrites from the rows; one killed before the commit leaves rows that are still the
        previous set, whose files are untouched. An error or a raise from the database call means the outcome is unknown, not that it rolled back: the staged files stay and the repair judges each against the rows. A rename that fails after the
        commit is made good from the rows right here (`_write_atomic`); when that fails too the set is reported failed and the next repair settles it."""
        if any(name.startswith("folder:") for name in files):
            return False, "cache_files does not take folder: entries"
        job_name = job_name or self.job_name
        try:
            paths = {name: checked_cache_path(self.job_path, service_id, name) for name in files}
        except ValueError as error:
            return False, str(error)
        entries = [
            {"job_name": job_name, "service_id": service_id or None, "file_name": name, "data": data, "checksum": bytes_hash(data)}
            for name, data in files.items()
        ]

        try:
            with cache_publication_lock(self.logger):
                staged: Dict[str, Path] = {}
                err = ""
                committed = False
                sent = False
                try:
                    for name, path in paths.items():
                        staged[name] = _stage_file(path, files[name])
                    sent = True
                    err = self.db.upsert_job_caches(entries)  # type: ignore
                    committed = not err
                    if not err:
                        for name, path in paths.items():
                            checked_cache_path(self.job_path, service_id, name)
                            try:
                                os_replace(staged[name], path)
                                del staged[name]
                            except BaseException as error:
                                # The rows already say this set: finish it from them instead of leaving one file behind the others.
                                self.logger.error(f"Could not put the staged {name} in place, writing it again from its row : {error}")
                                _write_atomic(path, files[name])
                                staged.pop(name).unlink(missing_ok=True)
                except BaseException:
                    err = f"exception :\n{format_exc()}"
                finally:
                    for name, leftover in staged.items():
                        # Once the rows committed, a staged file is the evidence that its target may still be the previous one: it goes only when the target is what
                        # the row says (`repair_interrupted_sets` settles the rest under the lock before any copy). The same once the rows were SENT and no
                        # answer says they committed: an error string or a raise from the batch write is "outcome unknown" (the transaction may have committed and
                        # lost its acknowledgement), so no rename happened and every marker stays for the repair to judge against the rows. Only a failure before
                        # anything was sent (the staging itself) proves the rows are the previous set.
                        if sent and not committed:
                            self.logger.warning(
                                f"Keeping the staged {name}: the database did not say whether the set committed, the next push settles it from the rows"
                            )
                            continue
                        if committed and not _holds(paths[name], files[name]):
                            self.logger.warning(
                                f"Keeping the staged {name}: its target is not what the committed row says, the next push settles it from the row"
                            )
                            continue
                        leftover.unlink(missing_ok=True)

                if err:
                    return False, err
        except CachePublicationLockError as e:
            return False, str(e)
        return True, "success"

    def cache_dir(self, dir_path: Union[str, Path], *, job_name: str = "", service_id: str = "") -> Tuple[bool, str]:
        """Cache directory in database and in local cache file."""
        if isinstance(dir_path, str):
            dir_path = Path(dir_path)
        assert isinstance(dir_path, Path)

        file_name = f"folder:{dir_path.as_posix()}.tgz"
        content = BytesIO()
        # Pin the gzip header (mtime=0, no stored name) so an unchanged directory always produces
        # the same bytes. The header otherwise carries the current time, every rebuild got a fresh
        # checksum, and upsert_job_cache rewrote the whole blob each call -- ~48 MiB per reload for
        # failover-backup. tarfile.add() already walks the tree in sorted order.
        with GzipFile(filename="", fileobj=content, mode="wb", compresslevel=9, mtime=0) as gz:
            with tar_open(fileobj=gz, mode="w") as tgz:
                tgz.add(dir_path, arcname=".")
        content.seek(0, 0)

        return self.cache_file(file_name, content.getvalue(), job_name=job_name, service_id=service_id)

    def _stored_row(self, name: str, *, job_name: str, service_id: str) -> Optional[Dict[str, Any]]:
        """The committed row of one name of this plugin (`checksum` included), or None when there is none. A read that fails raises: the caller decides what an
        unreadable row means."""
        row = self.db.get_job_cache_file(job_name, name, service_id=service_id, plugin_id=self.job_path.name, with_info=True, with_data=False)  # type: ignore
        return row or None

    def _row_state(self, name: str, *, job_name: str, service_id: str) -> Optional[bool]:
        """What the database says about the row of `name` after an error from a deletion: True (confirmed there), False (confirmed gone) or None (it could not be
        read). The transaction may have committed and lost its acknowledgement, so only a read answers."""
        try:
            return self._stored_row(name, job_name=job_name, service_id=service_id) is not None
        except Exception:
            return None

    def _row_survives(self, name: str, *, job_name: str, service_id: str) -> bool:
        """Whether the row of `name` is CONFIRMED to be there. A file is put back only on this evidence. An absent row, or one that cannot be read, is not: a file
        put back beside a row that is gone is a withdrawn key nothing repairs and every push ships, whereas a file left out beside a row that survives is rewritten
        from it (`repair_interrupted_sets` under the lock before any copy, `restore_cache` at the next start of the owning job)."""
        return self._row_state(name, job_name=job_name, service_id=service_id) is True

    def del_cache(self, name: Union[str, Path], *, job_name: str = "", service_id: str = "", db_first: bool = False) -> Tuple[bool, str]:
        """Delete cache file from database and local cache file.

        With ``db_first`` the local file is moved aside, the row is deleted, and the file only goes once the row is gone: a database
        failure puts the file back, so a feed whose row could not be deleted keeps its file and the next run sees both."""
        if isinstance(name, Path):
            name = str(name)

        ret, err = True, "success"
        job_name = job_name or self.job_name
        job_path = self.job_path.joinpath(service_id)
        try:
            cache_path = checked_cache_path(self.job_path, service_id, name)
        except ValueError as error:
            return False, str(error)

        def delete_row() -> str:
            try:
                return self.db.delete_job_cache(name, job_name=job_name, service_id=service_id, allow_sensitive=True)  # type: ignore
            except:
                return f"exception :\n{format_exc()}"

        # Mirrors `cache_file`: a withdrawal a push rolls back is a retired certificate the instance
        # keeps serving, with the row already gone.
        try:
            with cache_publication_lock(self.logger):
                if db_first:
                    try:
                        kept = _take_out(cache_path)
                    except OSError as error:
                        return False, f"Could not take {name} out of the cache : {error}"
                    if err := delete_row():
                        # The error may be a lost acknowledgement of a commit, so the rows are read back: a row CONFIRMED gone means the withdrawal happened (the file
                        # stays out and the call says it is done, as a deletion that answered cleanly would); a row confirmed there means it was refused (the file
                        # goes back); a row that cannot be read leaves the outcome unknown (the file stays out, the call fails, and the next push settles it).
                        state = self._row_state(name, job_name=job_name, service_id=service_id)
                        if state is False:
                            self.logger.warning(f"The deletion of {name} answered with an error but its row is gone: the withdrawal is done ({err})")
                            err = ""
                        else:
                            if kept is not None and state is True:
                                try:
                                    _put_back(cache_path, kept)
                                except BaseException as error:
                                    self.logger.error(
                                        f"Could not put {name} back after a refused deletion, the next restore rewrites it from its row : {error}"
                                    )
                            return False, err

                try:
                    if cache_path.is_file():
                        cache_path.unlink(missing_ok=True)

                    if job_path.is_dir() and not list(job_path.iterdir()):
                        rmtree(job_path, ignore_errors=True)
                except OSError as error:
                    if not db_first:
                        raise
                    # The row and the canonical file are gone: a cleanup failure must not hide the change from the reload.
                    self.logger.warning(f"Could not clean up deleted cache entry {cache_path}: {error}")

                if not db_first:
                    # The local file is already gone; reporting success here left the caller believing
                    # the row went with it.
                    if err := delete_row():
                        return False, err
        except CachePublicationLockError as e:
            return False, str(e)
        return ret, ""

    def del_caches(
        self, names: Iterable[Union[str, Path]], *, job_name: str = "", service_id: str = "", expected: Optional[Dict[str, str]] = None
    ) -> Tuple[bool, str, List[str]]:
        """Delete the cache files of one withdrawn set (a certificate, its key and its marker) as one unit, and say what was stored.

        Returns `(ok, error, removed)`. `removed` is decided inside the publication lock, by the withdrawal itself: the names among `names` that were stored, on
        disk or as a row, at the moment they were taken out. Nothing that is asked after the fact can tell, since another writer may create the set in between, and a
        withdrawal of something already absent changes nothing the instances hold. On a failure it holds the names whose file is no longer in the cache directory
        (outcome unknown, rows unreadable, a put-back that failed): the cache changed although the call failed, and the caller must publish that (exit `3`, a failed
        run that changed material) instead of leaving it to a retry that would find nothing stored. Empty when every file is back.

        The rows go in one transaction (`upsert_job_caches(deletions=...)`). Each local file is first taken out, its bytes kept in memory and never beside the
        cache (see `_take_out`): when the database refuses, every file is put back, so the next run still sees the service and retries from the rows it holds. A
        process killed after some files were taken out and before the commit leaves their rows: `repair_interrupted_sets` rewrites those files from the rows, so no
        push ships half of the set. Rows whose local file is already missing are deleted all the same.

        `expected` (`{name: checksum}`) makes the withdrawal conditional on what the caller looked at: it is checked INSIDE the lock, against the checksum of the
        COMMITTED ROW (never the file on disk, which may still be the previous copy of a set whose rename failed), and when one name no longer holds that checksum
        (or has no row) NOTHING is removed and `(True, "", [])` comes back, which is no error: a writer that replaced the pair between the caller's own look and this
        lock keeps its replacement. A row that cannot be read is a failure (`(False, error, [])`), not a mismatch. A check made before calling cannot give that,
        since the lock is taken only here.

        A failure BEFORE the deletion was attempted (a row lookup, a file that cannot be taken out) is its own path: every file already taken out is put back, the call
        fails with `removed` holding only a file that could not be put back, and no read-back runs (nothing was deleted, so there is nothing to confirm).

        An error from the deletion is "outcome unknown", not "rolled back" (the transaction may have committed and lost its acknowledgement), so the rows are read
        back. Every row confirmed gone: the withdrawal happened and is reported as done (`(True, "", removed)`), never as a failure whose retry finds nothing. A row
        confirmed there: the file goes back and the call fails with an empty list. A row that cannot be read: the file stays out, the call fails with the names that
        left the cache, and `repair_interrupted_sets` rewrites a file whose row survives before any copy, so the push that follows ships what the rows say.
        """
        names = [str(name) for name in names]
        job_name = job_name or self.job_name
        try:
            paths = {name: checked_cache_path(self.job_path, service_id, name) for name in names}
        except ValueError as error:
            return False, str(error), []
        deletions = [{"job_name": job_name, "service_id": service_id or None, "file_name": name} for name in names]

        try:
            with cache_publication_lock(self.logger):
                if expected:
                    # The COMMITTED row is what is compared, never the file on disk: a replacement whose first rename failed leaves the refused certificate on disk
                    # (its staged file is the unresolved marker) while the rows already hold the valid one, and a disk comparison would withdraw the replacement.
                    try:
                        rows = {name: self._stored_row(name, job_name=job_name, service_id=service_id) for name in expected}
                    except Exception:
                        return False, f"exception :\n{format_exc()}", []
                    if any(
                        (row.get("checksum") if isinstance(row, dict) else None) != checksum
                        for row, checksum in ((rows[name], c) for name, c in expected.items())
                    ):
                        return True, "", []
                taken: Dict[str, Tuple[bytes, int]] = {}
                with_row: set = set()
                # Preparation (a row lookup, taking a file out) is told apart from the deletion: only an error from the deletion is "outcome unknown".
                try:
                    for name, path in paths.items():
                        if self.db.get_job_cache_file(job_name, name, service_id=service_id, plugin_id=self.job_path.name, with_info=True, with_data=False):  # type: ignore
                            with_row.add(name)
                        if (kept := _take_out(path)) is not None:
                            taken[name] = kept
                except BaseException:
                    # Nothing was asked of the database to delete: no row changed, so there is nothing to read back and nothing to confirm. Every file already
                    # taken out goes back (a file that cannot be put back is reported as having left the cache, and the caller publishes it).
                    self.logger.error(f"The withdrawal of {', '.join(names)} failed before the deletion was attempted, putting back what was taken out")
                    left_out = []
                    for name in taken:
                        try:
                            _put_back(paths[name], taken[name])
                        except BaseException as error:
                            self.logger.error(f"Could not put {name} back after a failed preparation, the next restore rewrites it from its row : {error}")
                            left_out.append(name)
                    return False, f"exception :\n{format_exc()}", left_out

                try:
                    err = self.db.upsert_job_caches([], deletions=deletions)  # type: ignore
                except BaseException:
                    err = f"exception :\n{format_exc()}"

                if err:
                    # An error is "outcome unknown", not "rolled back": the transaction may have committed and lost its acknowledgement. A file goes back only
                    # while its row is confirmed to be there (rolled back: disk and rows agree again). Otherwise it stays out: rows that survive are rewritten by the
                    # repair before any copy, rows that are gone leave nothing to ship. Either way disk and rows agree.
                    states = {name: self._row_state(name, job_name=job_name, service_id=service_id) for name in with_row}
                    # Decided by name, never by `all()` over a list that may be empty: no row existed at all (files taken out, nothing stored: disk and rows agree), or
                    # every row that existed is CONFIRMED gone.
                    nothing_stored = not with_row and bool(taken)
                    rows_confirmed_gone = bool(states) and all(state is False for state in states.values())
                    if nothing_stored or rows_confirmed_gone:
                        # The deletion committed and only its acknowledgement was lost (or there was no row to delete). The withdrawal happened, so it is
                        # reported as done with what it removed, and the caller publishes it. Reporting a failure here left the instances serving the withdrawn
                        # material for good: the retry finds nothing stored and changes nothing.
                        self.logger.warning(f"The withdrawal of {', '.join(names)} answered with an error but its rows are gone: it is done ({err})")
                        directory = self.job_path.joinpath(service_id)
                        if service_id and directory.is_dir() and not any(directory.iterdir()):
                            rmtree(directory, ignore_errors=True)
                        return True, "", [name for name in names if name in taken or name in with_row]
                    left_out = []
                    for name in taken:
                        if states.get(name) is not True:
                            self.logger.warning(f"Not putting {name} back: its row is gone or could not be read, the rows are the truth")
                            left_out.append(name)
                            continue
                        try:
                            _put_back(paths[name], taken[name])
                        except BaseException as error:
                            self.logger.error(f"Could not put {name} back after a refused deletion, the next restore rewrites it from its row : {error}")
                            left_out.append(name)
                    # `left_out` is what is no longer in the cache directory although the outcome is a failure: the caller must publish that (a failed run that
                    # changed material, exit 3). Empty when every file is back, which changed nothing.
                    return False, err, left_out

                directory = self.job_path.joinpath(service_id)
                if service_id and directory.is_dir() and not any(directory.iterdir()):
                    rmtree(directory, ignore_errors=True)
        except CachePublicationLockError as e:
            return False, str(e), []
        return True, "", [name for name in names if name in taken or name in with_row]

    def reconcile_withdrawals(self) -> bool:
        """Settle what an interrupted withdrawal or write left in this plugin's cache directory, before anything is restored or pushed.

        The directory is archived whole and shipped to every instance, so a leftover is not harmless. A `.<name>.pending-delete` (what an older build moved a
        withdrawn file to) whose row is gone is destroyed: that is the withdrawn key. One whose row still exists is put back, unless the file is there. A staged
        `.bw-tmp` of a plain write older than the grace period is an orphan and goes (a younger one may be another process's write in progress); a `.set.` one of
        `cache_files` stays for `repair_interrupted_sets`, which judges it against its row. Directories this empties go too,
        so the service is not rediscovered. The database is read only when there is a backup to judge. Only the names this code itself makes are touched
        (`instance_state.backup_target`, `staged_target`): a plugin's own `report.pending-delete` is a cache file."""
        try:
            with cache_publication_lock(self.logger):
                backups, orphans = [], []
                for file in cache_tree(self.job_path):
                    if file.is_symlink() or not file.is_file():
                        continue
                    if backup_target(file.name) is not None:
                        backups.append(file)
                    elif staged_target(file.name) is not None and staged_set_target(file.name) is None:
                        # a `.set.` file is not aged out here: it is the evidence of an unfinished set, and `repair_interrupted_sets` judges it against its row
                        try:
                            if time() - file.stat().st_mtime >= ATOMIC_TMP_GRACE_SECONDS:
                                orphans.append(file)
                        except OSError:
                            continue
                rows = None
                if backups:
                    listed = self.db.get_jobs_cache_files(plugin_id=self.job_path.name, with_data=False)  # type: ignore
                    if not isinstance(listed, list):
                        self.logger.warning("Could not list the cache rows, keeping the interrupted withdrawals as they are")
                        backups = []
                    else:
                        rows = {f"{row['service_id']}/{row['file_name']}" if row.get("service_id") else row["file_name"] for row in listed}
                touched = set()
                for backup in backups:
                    target = backup.with_name(backup_target(backup.name) or "")
                    try:
                        if target.relative_to(self.job_path).as_posix() in (rows or ()) and not target.exists():
                            backup.replace(target)
                            self.logger.info(f"Put back {target.name}, its withdrawal was interrupted before the row was deleted")
                        else:
                            backup.unlink()
                            self.logger.info(f"Removed the leftover of an interrupted withdrawal of {target.name}")
                    except (OSError, ValueError) as error:
                        self.logger.error(f"Could not settle the leftover {backup} : {error}")
                    touched.add(backup.parent)
                for orphan in orphans:
                    self.logger.debug(f"Removing orphaned temporary file {orphan}")
                    orphan.unlink(missing_ok=True)
                    touched.add(orphan.parent)
                for directory in sorted(touched, key=lambda p: len(p.parts), reverse=True):
                    if directory != self.job_path and directory.is_dir() and not any(directory.iterdir()):
                        rmtree(directory, ignore_errors=True)
        except CachePublicationLockError:
            return False
        return True

    def cache_hash(self, name: Union[str, Path], *, job_name: str = "", service_id: str = "", plugin_id: str = "") -> Optional[str]:
        """Get cache file hash from database or from local cache file."""
        if isinstance(name, Path):
            name = str(name)

        try:
            cache_path = checked_cache_path(self.job_path, service_id, name)
        except ValueError as error:
            self.logger.error(f"Refusing to hash cache entry {name!r}: {error}")
            return None
        if cache_path.is_file():
            return file_hash(cache_path)

        cache_info = self.get_cache(name, with_info=True, with_data=False, job_name=job_name, service_id=service_id, plugin_id=plugin_id)

        if isinstance(cache_info, dict):
            return cache_info.get("checksum")
        return None


# ? Backward compatibility functions


def is_cached_file(file: Union[str, Path], expire: Literal["hour", "day", "week", "month"], db) -> bool:
    job = Job(None, db, deprecated=True)
    job.logger.warning("is_cached_file is deprecated, use the Job.is_cached_file method instead.")
    if not isinstance(file, Path):
        file = Path(file)
    return job.is_cached_file(file.name, expire)


def get_file_in_db(file: Union[str, Path], db, *, job_name: str = "") -> Optional[bytes]:
    job = Job(None, db, deprecated=True)
    job.logger.warning("get_file_in_db is deprecated, use the Job.get_cache method instead.")
    if not isinstance(file, Path):
        file = Path(file)
    cache = job.get_cache(file.name, job_name=job_name, with_data=True)
    if isinstance(cache, dict):
        return cache.get("data")
    return None


def set_file_in_db(name: str, content: bytes, db, *, job_name: str = "", service_id: str = "", checksum: Optional[str] = None) -> Tuple[bool, str]:
    job = Job(None, db, deprecated=True)
    job.logger.warning("set_file_in_db is deprecated, use the Job.cache_file method instead.")
    return job.cache_file(name, content, job_name=job_name, service_id=service_id, checksum=checksum)


def del_file_in_db(name: str, db, *, service_id: str = "") -> Tuple[bool, str]:
    job = Job(None, db, deprecated=True)
    job.logger.warning("del_file_in_db is deprecated, use the Job.del_cache method instead.")
    return job.del_cache(name, service_id=service_id)


def cache_hash(cache: Union[str, Path], db) -> Optional[str]:
    job = Job(None, db, deprecated=True)
    job.logger.warning("cache_hash is deprecated, use the Job.cache_hash method instead.")
    if not isinstance(cache, Path):
        cache = Path(cache)
    return job.cache_hash(cache.name)


def cache_file(
    file: Union[str, Path], cache: Union[str, Path], _hash: Optional[str], db, *, delete_file: bool = True, service_id: str = ""
) -> Tuple[bool, str]:
    job = Job(None, db, deprecated=True)
    job.logger.warning("cache_file is deprecated, use the Job.cache_file method instead.")
    if not isinstance(file, Path):
        file = Path(file)
    if not isinstance(cache, Path):
        cache = Path(cache)
    return job.cache_file(cache.name, file, job_name=cache.name, service_id=service_id, checksum=_hash, delete_file=delete_file)
