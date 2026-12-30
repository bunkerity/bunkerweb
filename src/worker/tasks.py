import errno
import json
import os
from contextlib import ExitStack, contextmanager, suppress
from datetime import datetime
from pathlib import Path
from shutil import copytree
from socket import SOCK_STREAM, getaddrinfo, socket as new_socket
from threading import Event, Lock, Thread
from traceback import format_exc
from typing import Optional
from uuid import uuid4

from process_environment import replace_environment  # type: ignore
from worker.app import app, get_worker_db
from worker.executor import JobExecutor

SENSITIVE_ENV_KEYS = {"CELERY_BROKER_URL", "JOBS_HMAC_SECRET"}

# Core jobs that take a distributed lease and therefore need a broker of their own.
#
# Stripping CELERY_BROKER_URL left push-configs' lease inert in exactly the topology that needs
# it. A split-container worker has no Redis on localhost, so the job's `redis://localhost:6379/0`
# fallback could not connect, the acquisition raised, and the except branch runs the push anyway
# ("proceeding without coordination") -- on every single dispatch. The lease therefore worked
# only in all-in-one, where a single worker means there is nothing to coordinate with.
#
# Re-injected by name so the strip still holds for every other job, including every third-party
# plugin job. These are core jobs shipped in this tree, and they already receive DATABASE_URI --
# a strictly more sensitive credential -- so the marginal exposure is nil.
LEASE_JOBS = frozenset(("push-configs",))

# Config keys returned by Database.get_config() that must NOT overwrite the
# worker's own runtime env when overlaying settings for a job. Mirrors
# scheduler/main.py:_strip_bootstrap_env so the loaded config can't clobber the
# worker's DATABASE_URI / PATH / PYTHONPATH.
_BOOTSTRAP_ENV_KEYS = ("DATABASE_URI", "DATABASE_URI_READONLY", "PYTHONPATH", "PATH")


def _api_token(db, logger=None) -> Optional[str]:
    """The token the instances expect, from the worker env or, failing that, the stored config.

    API_TOKEN is a BunkerWeb setting, so a split deployment normally sets it on the instances and
    the API, not on the worker container. Reading only `os.environ` therefore built every caller
    tokenless and the instances answered 444 "missing API token" -- silently, because the caller
    logs that failure inside the worker child, whose output does not reach the container log.
    Jobs never hit this: `_load_job_config_env` overlays the stored config before they run, which
    is exactly why push-configs pushed fine while every other job's cache was refused.
    """
    token = os.getenv("API_TOKEN") or None
    if token or db is None:
        return token
    try:
        return db.get_config(global_only=True, methods=False, with_drafts=False).get("API_TOKEN") or None
    except Exception as exc:
        if logger is not None:
            logger.warning(f"Could not read API_TOKEN from the database: {exc}")
        return None


def _get_apis(logger=None):
    from API import API  # type: ignore
    from ApiCaller import ApiCaller  # type: ignore

    # Primary source: registered instances in the DB (filters out hosts marked
    # "down"). Falls back to BUNKERWEB_INSTANCES env only without a database handle, or when
    # the table holds no row at all (the standalone / diagnostic mode).
    db = get_worker_db()
    token = _api_token(db, logger)
    if db is not None:
        try:
            rows = db.get_instances(with_credential=True)
        except Exception as exc:
            # A failed read is not an empty fleet: None leaves the push owed.
            if logger is not None:
                logger.error(f"Could not read the instances from the database, sending nothing: {exc}")
            return None
        if rows:
            # A row with an unusable API port (logged) is kept apart: the others are served and the round does not count the push as delivered (`bw_unusable`).
            pairs = [(inst, API.try_from_instance(inst, token=token, logger=logger)) for inst in rows if inst.get("status") != "down"]
            usable = [(inst, api) for inst, api in pairs if api is not None]
            if not usable:
                # Never the environment fallback: the rows are the fleet, and a bare name would be dialled without its port, credential or pin.
                return None
            caller = ApiCaller([api for _inst, api in usable])
            # Parallel to `caller.apis`: the recovery state of an instance (see `_keep_cache_recovery`) is keyed by its row.
            caller.bw_instances = [inst for inst, _api in usable]
            caller.bw_unusable = [str(inst.get("hostname")) for inst, api in pairs if api is None]
            return caller

    env_hostnames = [hostname.strip() for hostname in os.getenv("BUNKERWEB_INSTANCES", "").split() if hostname.strip()]
    if not env_hostnames:
        return None
    return ApiCaller([API(f"http://{hostname}:5000", host=hostname, token=token) for hostname in env_hostnames])


def _load_job_config_env(db, logger, *, global_only: bool = False) -> dict:
    """Return the resolved BunkerWeb config as a flat env dict for the job.

    Jobs read their settings via ``os.getenv(...)``. Since jobs now run in the
    worker process (not the scheduler), the worker must materialize the full
    config — global plus per-service multisite keys (e.g. ``www.example.com_USE_BLACKLIST``),
    including defaults — from the shared DB, exactly like the scheduler used to
    overlay into ``os.environ`` before running jobs in-process. Without this,
    every job sees compiled defaults instead of the user configuration.

    The core push job needs only the global settings and roster. Its generator
    reads the service settings after the worker acquires the publication lock.
    Bootstrap keys are dropped so the config can't overwrite the worker's own
    ``DATABASE_URI`` / ``PATH`` / ``PYTHONPATH``.

    A failed read raises: a job takes an absent setting as "disabled" or "emptied" and deletes what it keeps.
    ``db`` None is no failed read, it is a worker started without ``DATABASE_URI`` whose settings are its own environment.
    """
    if db is None:
        # Not cosmetic: without the DB the job runs against compiled defaults, so USE_BLACKLIST,
        # AUTO_LETS_ENCRYPT and every per-service setting silently do not apply. Say so, because
        # the job itself will look like it succeeded.
        logger.warning("Worker database is not initialized; running the job with default settings, NOT the stored configuration")
        return {}
    config = db.get_config(global_only=global_only, methods=False, with_drafts=False)
    # Expand @resource-group tokens (e.g. WHITELIST_IP=@office) into flat values so jobs
    # reading settings via os.getenv() never see an unresolved token. The DB keeps the
    # @name; only the materialized job env is expanded.
    from resource_group_resolver import build_group_index, expand_resource_group_refs  # type: ignore

    # Not `expand_config_groups`: it drops the references when the groups cannot be read, which empties the lists that named them.
    config = expand_resource_group_refs(config, build_group_index(db), logger)
    for key in _BOOTSTRAP_ENV_KEYS:
        config.pop(key, None)
    return {key: "" if value is None else str(value) for key, value in config.items()}


def job_shadow_name(task, args, kwargs, options) -> str:
    if args and isinstance(args[0], dict):
        job_data = args[0]
        return f"job.{job_data.get('plugin_id', '?')}.{job_data.get('name', '?')}"
    return "job.unknown"


# How many times one dispatched job may be delivered before we give up on it. Celery's own
# loop protection (acknowledge a task whose child died by signal) is switched off in app.py so
# an OOM-killed job is actually retried, so this is the bound that replaces it: a job that
# reliably kills its worker would otherwise be requeued forever, taking the worker down with it
# on every lap and starving every other job in the lane.
MAX_DELIVERY_ATTEMPTS = int(os.getenv("WORKER_MAX_DELIVERY_ATTEMPTS", "3") or 3)


def _broker_client(broker_url: str):
    """Redis client for the broker, with timeouts. NEVER call `Redis.from_url` bare here.

    Both callers run on the job's critical path, and the conditions that make a worker die --
    a netsplit, a fenced node, a dropped security group -- are exactly the ones that black-hole
    the broker rather than refusing the connection. redis-py defaults to `socket_timeout=None`,
    so a bare client blocks forever: the job would hang until `task_time_limit` (1800s) fires,
    and a time-limit kill ACKs the message (`acks_on_failure_or_timeout` defaults True), losing
    the job silently -- reintroducing the exact bug at-least-once delivery exists to fix.
    """
    import redis

    return redis.Redis.from_url(broker_url, socket_timeout=2, socket_connect_timeout=2)


def _delivery_attempt(task_id: str, broker_url: str, logger) -> int:
    """Return which delivery of ``task_id`` this is, 1-based. 0 means "could not tell".

    The counter lives in the broker rather than in the process because the whole point is to
    survive the process dying. The key is the task id, which the API sets to the run id and
    Celery preserves across a redelivery, so a *rescheduled* run of the same job gets a fresh
    id and a fresh count -- this bounds retries of one dispatch, never the job itself.

    Fails OPEN: if the broker cannot be reached the job runs. A counter that cannot be read is
    a reason to lose visibility, not a reason to refuse work.
    """
    if not task_id:
        return 0
    try:
        client = _broker_client(broker_url)
        key = f"bw:job_attempt:{task_id}"
        attempt = int(client.incr(key))  # type: ignore[arg-type]  # sync client returns int, not an awaitable
        if attempt == 1:
            # Long enough to outlive any redelivery of this dispatch, short enough that the
            # keys do not accumulate. Every dispatch mints a new task id, so this only ever
            # garbage-collects.
            client.expire(key, 86400)
        return attempt
    except Exception as exc:
        logger.warning(
            f"Could not read the delivery counter, running the job unbounded: {exc}. A redelivery of a run that died after writing its output cannot be told from a first delivery now: "
            "if this is one, its output reaches the instances only with the next cache push"
        )
        return 0


# Acknowledgements a job deferred until its material actually reached the instances. A job that
# writes files and exits 1 cannot clear its own change flag honestly: the push and the reload happen
# here, afterwards, so clearing inside the job records a delivery that may still fail, and nothing
# re-dispatches it. Each entry is a JSON `{"keys": [...], "snapshot": {...}}` claimed alongside
# RELOAD_DIRTY_KEY and applied only once the push and the reload have both succeeded.
#
# Imported rather than duplicated: if the two sides ever named different keys nothing would error --
# the job would write one key, the worker drain another, and the change flag would stay pinned while
# the set grew. /usr/share/bunkerweb/utils is on PYTHONPATH in all three worker targets.
from job_env import accepted_job_env, reload_timeout  # type: ignore # noqa: E402
from job_queues import queue_for  # type: ignore # noqa: E402
from instance_state import (  # type: ignore # noqa: E402
    COPY_NOT_USABLE,
    cache_copy_ignore,
    is_internal_cache_name,
    NOTICE_PREFIX,
    OLDER_COPY_UNMARKED,
    REFUSAL_MAX_LENGTH,
    STATE_ROOT,
    Capture,
    Owner,
    StateLockError,
    StateRootError,
    archive_kwargs,
    begin_publication,
    confirmed_set,
    cut_text,
    discard_leftovers,
    fitted_at_risk,
    forget_cache,
    host_of,
    holds_cache,
    host_names,
    keep_failure_cause,
    kind_directory,
    registered_names,
    restore_eligible,
    withdraw,
    note_enumerated,
    note_notice,
    note_owed,
    note_refusal,
    note_unenumerated,
    open_capture,
    open_state,
    pending_hosts,
    promote_cache,
    publication_lock,
    refused_warning,
    row_cause,
    row_kind,
    set_path,
    state_lock,
    state_stamp,
    sweep_root,
    take_notice,
    take_owed,
    take_refusal,
    track_unkept_caches,
    unlisted_entries,
    unlisted_warning,
    unmarked_cause,
    unsettled_hosts,
)
from reload_confirmation import hosts_confirmed_late  # type: ignore # noqa: E402
from reload_outcome import is_unconfirmed_reply  # type: ignore # noqa: E402
from jobs import (  # type: ignore # noqa: E402
    JOB_DEFERRAL_PREFIX,
    JOB_REQUEUE_COUNT_ENV,
    MAX_JOB_CONTINUATIONS,
    MAX_JOB_REQUEUES,
    RELOAD_ACK_PENDING_KEY as ACK_PENDING_KEY,
    cache_publication_lock,
    repair_interrupted_sets,
    drain_deferral_reason,
    drain_pending_acks,
    drain_requeue_request,
    set_requeue_state,
)

# What a job-driven push ships (`/cache` on the instances); the recovery states keep a copy of it, see `_keep_cache_recovery`.
CACHE_DIR = "/var/cache/bunkerweb"
RELOAD_LOCK_KEY = "bw:reload_pending"
RELOAD_DIRTY_KEY = "bw:reload_dirty"
# push-configs' own lease, held for its WHOLE run -- render, push, reload (its LOCK_KEY,
# src/common/core/jobs/jobs/push-configs.py). Read here, never written: it is the only signal a
# job's reload has that a push is rewriting the configuration tree underneath it. Kept pinned to
# the job's literal by tests/unit/worker/test_reload_defers_to_push_in_flight.py, because a rename
# on either side would disarm the guard below in silence.
PUSH_CONFIGS_LOCK_KEY = "bw:push_configs_inflight"
# A push that is owed but was not delivered: no instance was reachable when a job asked for one, or
# the push itself failed. Distinct from RELOAD_DIRTY_KEY, which only says "more files landed while
# this reload was running" and is claimed by the holder of the reload lock (one left behind by a dead
# holder is picked up through `_reload_is_owed`). This one carries across jobs and across worker
# children (a child dies after every task), and is cleared only once a push and a reload have both succeeded -- and then only if it is
# still the same debt. The value is a token minted by whoever raised it, never a bare flag: the
# settle is SETTLE_OWED_IF_UNCHANGED below, so a debt another job raised while this push was
# building its tar survives a push that cannot have carried it.
#
# Broker-global while /var/cache/bunkerweb is per-container, exactly like the pending-ack set: with
# more than one worker replica and no shared cache volume, the replica that settles the debt pushes
# its OWN tree and clears the marker anyway. See "Known limit" in src/worker/AGENTS.md -- the same
# shared-cache requirement covers both.
RELOAD_OWED_KEY = "bw:reload_owed"
# How many carry attempts that debt has already cost, so a push that keeps failing cannot reload the
# whole fleet on every job forever. `apis` stays truthy while a push fails -- a failed send_files
# marks nobody down -- and `send_files` gzip-tars the WHOLE cache tree per attempt, so retrying at
# full rate against one stuck instance (send_to_apis is all-or-nothing) pins the storm on the entire
# fleet. Same shape, same numbers and same "this needs an operator" escalation as the scheduler's
# LOADING_FAST_RETRIES / *_SLOW_RETRY_EVERY pair (scheduler/main.py). The debt is
# kept in the broker until a push settles it -- dropping it would be the silent loss this whole
# change exists to close -- only retried slowly.
#
# One narrowing to know about: `_mark_reload_owed` resets this counter, so the slow window is only
# guaranteed while the fleet stays reachable. A deployment that flaps -- some jobs finding no
# instance at all, others finding one whose push then fails -- resets the count on every no-instance
# job and can stay in the fast window indefinitely, never reaching the "this needs an operator"
# escalation. That trade is deliberate: the common case by far is a cold boot, where inheriting a
# stale count would delay the FIRST delivery by ~14 job runs.
RELOAD_OWED_ATTEMPTS_KEY = "bw:reload_owed_attempts"
RELOAD_OWED_FAST_RETRIES = 3
RELOAD_OWED_SLOW_RETRY_EVERY = 20
# Only a full push writes a recovery record again (`instance_state.install_set`), and after a failed job-driven round nothing else starts one: no change flag is raised and a later
# round leaves a pending host alone. So the worker asks for the full push itself, `len(RECOVERY_PUSH_DELAYS)` times at most (seconds before each). The count lives in the broker and
# starts over only when an ordinary publication (not one of these) succeeds and leaves every served instance with a usable copy: a push that works and a round that never does
# cannot take turns for ever.
RECOVERY_PUSH_DELAYS = (60, 300, 900)
RECOVERY_PUSH_COUNT_KEY = "bw:recovery_push_count"
# Set while one is on its way, so that publications following each other do not spend the count before the first one runs. It expires well after the delay, in case the message is lost.
RECOVERY_PUSH_QUEUED_KEY = "bw:recovery_push_queued"
# Set from the request until the copies are seen usable again, so that each is said once.
RECOVERY_WAITING_KEY = "bw:recovery_waiting"
# What marks the job payload of such a push.
RECOVERY_PUSH_FLAG = "recovery_push"
PUSH_CONFIGS_PLUGIN_PATH = "/usr/share/bunkerweb/core/jobs"
# The floor of the reload budget, aligned with common/core/jobs/jobs/push-configs.py. The wait itself is `reload_timeout(services, os.environ, RELOAD_TIMEOUT)`:
# `max(30, RELOAD_MIN_TIMEOUT, 3 * services)` seconds of read, as the scheduler sized it on 1.6 (`job_env`).
RELOAD_TIMEOUT = (5, 30)
# The job exit-code protocol. Success is 0 (nothing changed) or 1 (changed); 3 is a FAILED run that
# changed material anyway -- certbot-renew rotating one lineage while another errors -- so it is
# recorded failed but still published, where a plain failure (2) publishes nothing.
SUCCESS_CODES = (0, 1)
CHANGED_CODES = (1, 3)
# The reason of a failed run for which nothing safe to show is known (the executor kept none): the details are in the worker log.
JOB_FAILED_NO_REASON = "The job failed without a recorded reason; the worker log has the details"
# Long enough to cover a push plus a reload with configuration testing on a slow instance. The holder renews it while it works
# (`ReloadLease`) and releases it when it is done, so this only matters when a worker dies mid-reload.
RELOAD_LOCK_TTL = 300
# A job that finishes while the holder is pushing gets picked up by the next round. Bounded so a
# steady stream of jobs cannot pin one worker child in here forever -- whatever is left dirty is
# carried by the next job's reload.
MAX_RELOAD_ROUNDS = 5
# Releasing the lock and checking the dirty flag has to be one step. Do it in two and a job that
# raises the flag in between finds the holder already gone and the lock already free, having
# failed its own acquisition a moment earlier -- its files then wait for whatever reloads next.
#
# And only the OWNER may release: the lock holds the token its round minted (ARGV[1]). A round whose lease ran out and was taken
# by another one finds a token that is not its own and releases nothing (-1: "not yours"), where an unconditional `del` released the
# other round's lock and let a third one in on top of it.
RELEASE_IF_CLEAN = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return -1 end
if redis.call('exists', KEYS[2]) == 1 then return 0 end
redis.call('del', KEYS[1])
return 1
"""
# The same compare-and-act for the other two writes a round makes to the lock: renew the lease (ARGV[2] seconds) and give it up.
EXTEND_IF_OWNER = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
return redis.call('expire', KEYS[1], ARGV[2])
"""
RELEASE_IF_OWNER = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('del', KEYS[1])
return 1
"""
# How often the holder renews its lease while it works: a third of the TTL, so two renewals can be missed (a broker that
# answers late) before the lock could expire under a round that is still running.
RELOAD_LOCK_RENEW_EVERY = RELOAD_LOCK_TTL / 3
# Settling the debt is a compare-and-delete for the same reason releasing the lock is a
# compare-and-set. A job that found no instance while this push was building its tar wrote a debt
# this tar cannot possibly carry; a blind `del` erases it, RELEASE_IF_CLEAN then sees a clean run,
# and that job's material is dropped in silence -- the exact defect the marker exists to close, in a
# narrower window.
SETTLE_OWED_IF_UNCHANGED = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('del', KEYS[1])
return 1
"""

# The `deferred:` reasons a successful push answers on behalf of the job that recorded them, and the
# only ones it may clear. Mirrors the two `recorded` strings in `execute_job`'s no-instance branch
# below -- pinned against drift by tests/unit/worker/test_coldboot_reload_deferral.py, because a
# reworded reason there would not error here, it would just stop clearing and leave the pill up.
#
# Deliberately narrow, and therefore partial: a job that ALSO deferred for its own precondition
# records "deferred: every instance down; no reachable instance yet -- reload deferred", which
# starts with neither, so its pill stands. That is the safe direction -- the push carried its
# files, but "every instance down" is a statement about its own work, not about a delivery.
RELOAD_DEFERRAL_PREFIXES = (
    f"{JOB_DEFERRAL_PREFIX}no reachable instance yet",
    f"{JOB_DEFERRAL_PREFIX}could not resolve any reachable instance",
)


def _clear_settled_deferral_pills(before: datetime, logger) -> None:
    """Tell the run rows of the jobs this push just delivered for that they are no longer waiting.

    The debt is fleet-global and the marker is per-job: the jobs that recorded "no reachable
    instance yet" have now had their output shipped by this push, and an `every: once` job never
    runs again to say so itself, so the UI's "Deferred" pill would stay yellow forever.

    Best effort on purpose. A failure here costs a misleading pill, never a delivery, and the round
    it runs in has already pushed and reloaded -- raising from here would report the whole reload as
    failed and re-raise the debt for material that is already on the instances.
    """
    try:
        db = get_worker_db()
        if not db:
            return
        err = db.clear_deferred_job_runs(*RELOAD_DEFERRAL_PREFIXES, before=before)
        if err:
            logger.warning(f"Could not clear the deferral marker on the job runs this push settled: {err}")
    except BaseException as exc:
        logger.warning(f"Could not clear the deferral marker on the job runs this push settled: {exc}")


def _publish_deferred_acks(broker_url: str, logger) -> None:
    """Queue what the job that just ran deferred, from the side that holds the broker credentials.

    The job cannot do this itself -- CELERY_BROKER_URL is stripped from its environment -- so it
    leaves the payload in the jobs module and this ships it. Queue it before requesting the reload:
    the holder claims the set at the top of each round, so publishing afterwards would miss the very
    push this job asked for and leave the change waiting for the next one.

    A publish that fails drops the entry and leaves the change flag raised, which the scheduler
    already handles by re-dispatching the job.
    """
    pending = drain_pending_acks()
    if not pending:
        return

    try:
        _broker_client(broker_url).sadd(ACK_PENDING_KEY, *pending)
    except BaseException as exc:
        logger.error(f"Could not queue the deferred acknowledgements, leaving those changes pending: {exc}")


# How long a step of a re-queued job is remembered (`_handed_on`): far more than the broker takes to deliver a message again.
CHAIN_STEP_TTL = 7 * 86400


def _requeue_if_asked(job_data: dict, logger, broker_url: str = "", code: int = 2) -> Optional[str]:
    """Dispatch this job again later, because it told us its precondition is not met yet.

    A NEW task id, not a Celery retry. `_delivery_attempt` counts deliveries per task id to bound
    a job that keeps killing its worker, and `retry()` preserves the id -- a deferral chain would
    then be abandoned with "it keeps killing its worker", which is a diagnosis it never earned.
    Minting an id is also what the counter's own contract already says a rescheduled run does.

    The countdown is served by the broker, so nothing is held in this process and no prefork child
    is occupied while it waits.

    `code` is what the job answered: the record that the step was handed on keeps it, for a later delivery of this message (`_handed_on`).

    Returns what the run row must say when the re-run could not be queued: the rest of the work is then lost until the next dispatch.
    """
    request = drain_requeue_request()
    if not request:
        return None

    field, limit = ("continuation_count", MAX_JOB_CONTINUATIONS) if request.get("progress") else ("requeue_count", MAX_JOB_REQUEUES)
    count = int(job_data.get(field) or 0) + 1
    name = job_data.get("name", "unknown")
    if count > limit:
        # The job is told its budget (JOB_REQUEUE_COUNT_ENV) and is expected to stop asking, so
        # reaching this means a job -- possibly third-party -- ignored it. Refuse loudly rather
        # than re-dispatch forever.
        logger.error(f"Job {name} asked to be deferred more than {limit} times; refusing to re-dispatch it again")
        return f"Not queued again: the job asked for it more than {limit} times"

    payload = job_data.copy()
    payload[field] = count
    payload["run_id"] = str(uuid4())
    payload["chain_id"] = job_data.get("chain_id") or job_data.get("run_id", "")
    if request.get("state") is not None:
        payload["requeue_state"] = request["state"]
    try:
        execute_job.apply_async(args=[payload], task_id=payload["run_id"], queue=queue_for(name, is_async=job_data.get("async")), countdown=request["delay"])
    except BaseException as exc:
        # The work left is lost until the scheduler re-dispatches `once` jobs on the next change or restart, so the run is recorded as failed.
        logger.error(f"Could not re-dispatch {name} after it deferred: {exc}")
        return f"Not queued again, the rest of the job waits for its next dispatch ({row_kind(exc)})"

    try:
        _broker_client(broker_url).set(f"{_step_key(job_data)}:done", str(code), ex=CHAIN_STEP_TTL)
    except BaseException as exc:
        logger.warning(f"Could not record that {name} was queued again, a redelivery of this run would run it once more: {exc}")

    logger.warning(
        f"Job {name} queued again ({request['reason']}) as {payload['run_id']} in {request['delay']}s ({field.removesuffix('_count')} {count}/{limit})"
    )
    return None


def _chain_step(job_data: dict) -> int:
    """How many times this dispatch has been queued again: 0 for the dispatch itself."""
    return int(job_data.get("requeue_count") or 0) + int(job_data.get("continuation_count") or 0)


def _step_key(job_data: dict) -> str:
    return f"bw:job_step:{job_data.get('chain_id') or job_data.get('run_id', '')}:{_chain_step(job_data)}"


def _handed_on(job_data: dict, redelivered: bool, broker_url: str, logger) -> Optional[bool]:
    """None when this delivery must run the job. Otherwise another delivery carries this step of a re-queued job, and the answer is whether the cache may be sent for it.

    A worker that dies before it acknowledges gets its message again, although the run may have queued the next step already: that step is marked with the code of the
    run (`_requeue_if_asked`). A code the job does not vouch for the disk with (2) means its tree is not to be sent. A death between the publication and the mark makes
    the redelivery publish the step a second time, under another task id: the first one to start it holds it. Both are atomic in the broker. Fails open: with no
    answer, the job runs.
    """
    step = _chain_step(job_data)
    if not step and not redelivered:
        return None
    key = _step_key(job_data)
    try:
        client = _broker_client(broker_url)
        done = client.get(f"{key}:done")
        if done is not None:
            return int(done) in (*SUCCESS_CODES, *CHANGED_CODES)
        owner = job_data.get("run_id", "")
        if not step or client.set(key, owner, nx=True, ex=CHAIN_STEP_TTL):
            return None
        holder = client.get(key)
    except BaseException as exc:
        logger.warning(f"Could not check whether {job_data.get('name', 'unknown')} was already queued again, running it: {exc}")
        return None
    if (holder.decode("utf-8", "replace") if isinstance(holder, bytes) else holder) == owner:
        return None
    # A twin that lost the claim may be sent for too: an earlier delivery of it ran the job if the claim could not reach the broker then.
    return True


def _apply_deferred_acks(client, claimed, logger) -> None:
    """Clear the change flags whose material the push that just succeeded carried.

    An entry that cannot be applied stays in the set: the flag it belongs to remains raised, the
    scheduler re-dispatches the job, and the next successful reload tries again. Dropping it here
    would reproduce the bug this exists to close.
    """
    if not claimed:
        return

    db = get_worker_db()
    if db is None:
        logger.error("No database handle in the worker; leaving the delivered changes to acknowledge later")
        return

    for raw in claimed:
        try:
            entry = json.loads(raw)
            snapshot = dict(entry.get("snapshot") or {})
            # get_metadata() hands back datetimes; JSON gave them back as strings.
            for key, value in tuple(snapshot.items()):
                if key.startswith("last_") and isinstance(value, str):
                    snapshot[key] = datetime.fromisoformat(value)

            error = db.clear_applied_changes(snapshot, tuple(entry.get("keys") or ()))
            if error:
                logger.error(f"Could not acknowledge delivered changes {entry.get('keys')}: {error}")
                continue
        except BaseException as e:
            logger.error(f"Could not apply a deferred acknowledgement: {e}")
            continue

        client.srem(ACK_PENDING_KEY, raw)
        logger.info(f"Acknowledged {entry.get('keys')} now that the push reached the instances")


def _mark_reload_owed(broker_url: str, logger, client=None) -> None:
    """Remember that the cache tree still has to be pushed, for the next run that can push it.

    `client` lets a caller that already holds a broker connection reuse it: opening a second one
    here doubles the connect cost and, on a broker that is refusing, doubles the wait too.

    The value is a fresh token, not a flag, so that whoever settles the debt can tell it apart from
    one raised afterwards (SETTLE_OWED_IF_UNCHANGED). Overwriting an existing token is deliberate:
    the debt stands either way, and a token an in-flight push has already claimed must stop matching
    -- that push cannot have carried what this job just wrote.

    The attempt budget goes with it. It counts consecutive failures to *settle* a debt, and this
    branch never attempted one, so a fresh debt must not inherit an older one's backoff and start
    life in the slow window (~14 job runs of delay on a cold boot).
    """
    try:
        client = client if client is not None else _broker_client(broker_url)
        client.set(RELOAD_OWED_KEY, uuid4().hex)
        client.delete(RELOAD_OWED_ATTEMPTS_KEY)
    except BaseException as exc:
        # The warning above already told the operator; losing the marker only costs the recovery,
        # and the job's own change flags (if it raised any) are still pending for the scheduler.
        logger.error(f"Could not record that a cache push is still owed: {exc}")


def _push_configs_in_flight(client, logger) -> bool:
    """Whether a config push is running or its generation is still awaiting a retry.

    Fails OPEN, deliberately the opposite way round from `_reload_is_owed` below. A broker we
    cannot read is not evidence of a push in flight, and holding on a read error would turn a
    Redis hiccup into "nothing ever reloads again" -- far worse than the narrow race this closes,
    and the instance still refuses a reload that overlaps the /confs swap on its own.
    """
    try:
        if client.exists(PUSH_CONFIGS_LOCK_KEY):
            return True
    except BaseException as exc:
        logger.error(f"Could not check whether a configuration push is in flight: {exc}")
    try:
        db = get_worker_db()
        metadata = db.get_metadata() if db is not None else {}
        # Certificates use this very cache/reload path to acknowledge delivery; holding them deadlocks it.
        return isinstance(metadata, dict) and any(
            metadata.get(flag)
            for flag in ("pro_plugins_changed", "external_plugins_changed", "custom_configs_changed", "plugins_config_changed", "instances_changed")
        )
    except Exception as exc:
        logger.error(f"Could not check whether configuration generation is pending: {exc}")
        return False


def _reload_is_owed(broker_url: str, logger) -> bool:
    """Whether an earlier run's push never landed, so this run should carry it.

    Counts the consultation before answering, so a debt that keeps failing to settle backs off
    instead of reloading the fleet on every job: the first RELOAD_OWED_FAST_RETRIES carries cover the
    ordinary cases (an instance that came up a moment ago, a transient refusal), and after that one
    carry every RELOAD_OWED_SLOW_RETRY_EVERY consultations keeps a genuinely broken push -- a bad
    custom config, one wedged instance in an otherwise healthy fleet -- from re-tarring and
    re-shipping the whole cache tree twice a minute forever.

    What it counts is *consultations*, not settlement attempts: a carry that then loses the reload
    lock returns from `_request_reload_debounced` without pushing anything and has still spent a unit
    of budget. On a busy fleet that costs latency on the recovery, never the debt itself -- the
    marker stands until a push settles it.

    Fails CLOSED on a broker error: a push we cannot prove is owed is not worth reloading the whole
    fleet for, and the next run asks again.
    """
    try:
        client = _broker_client(broker_url)
        if not client.exists(RELOAD_OWED_KEY):
            # A flag with no lock: the holder that had to claim it died. The round it gets claims it, so it is carried once.
            return bool(client.exists(RELOAD_DIRTY_KEY) and not client.exists(RELOAD_LOCK_KEY))
        attempts = int(client.incr(RELOAD_OWED_ATTEMPTS_KEY))  # type: ignore[arg-type]
    except BaseException as exc:
        logger.warning(f"Could not tell whether a cache push is owed: {exc}")
        return False

    if attempts <= RELOAD_OWED_FAST_RETRIES:
        return True
    if attempts % RELOAD_OWED_SLOW_RETRY_EVERY == 0:
        logger.error(
            f"A cache push has been owed for {attempts} job runs with an instance reachable the whole time. "
            "The push or the reload is failing without marking any instance down -- a broken custom config or one "
            "wedged instance would do this -- so retrying on every job would re-ship the whole cache tree each time; "
            "carrying it once now, but this needs an operator."
        )
        return True
    return False


def _push_service_count(logger=None) -> int:
    """How many services the cache archive covers.

    DEV-2b3: the environment is the FALLBACK, not the source. A split-container worker has no
    SERVER_NAME of its own (`misc/dev/docker-compose.ui.api.yml` sets it on `bw-scheduler` only),
    and an all-in-one whose services come from the UI or autoconf exports it empty, so counting
    from the env alone left exactly the deployments this timeout is for on the flat floor. Same
    shape as `core/pro/jobs/download-pro-plugins.py`: database first, env second.
    """
    try:
        services = get_worker_db().get_services(with_drafts=True)
        if services:
            return len(services)
        reason = "no service is registered"
    # NOT `BaseException`: this ran on a worker being shut down, and swallowing the
    # KeyboardInterrupt/SystemExit that carries the shutdown turned Ctrl-C into a silent
    # fall-through to the env floor instead of stopping the task.
    except Exception as e:
        reason = f"the database could not be read ({e})"
    if logger is not None:
        logger.debug(f"Sizing the cache push from SERVER_NAME: {reason}")
    return len(os.getenv("SERVER_NAME", "").split())


def _settle_interrupted_swaps(logger) -> None:
    """Before the targets are chosen: put back what a swap that stopped between its two renames left (`<key>.old` and no `<key>`), the sweep a full push runs, under `state_lock`.

    A host that holds only `<key>.old` is then a host with a state, so the round tracks it and updates it (marked first) instead of leaving it for a later sweep to bring the older state
    back over what this round confirms. The sweep is housekeeping: a lock that cannot be taken only costs this (`_may_hold_state` still keeps such a host as a target).
    """
    try:
        with state_lock(STATE_ROOT):
            recovered = sweep_root(STATE_ROOT)
    except (OSError, StateLockError) as exc:
        logger.warning(f"Not cleaning the recovery state directory before the cache push: {exc}")
        return
    for key in recovered:
        logger.warning(f"Put the last confirmed recovery state of {key} back: an earlier run stopped while replacing it")


def _recovery_targets(apis) -> list:
    """The `(instance, api)` pairs of this push that have a recovery state to keep in step with what they are sent.

    A cache alone is not a state, so an instance with none (a first install, a worker with a fresh volume) gets none here: the
    next full push creates it. Empty when the caller carries no instance rows (the BUNKERWEB_INSTANCES fallback).
    """
    rows = getattr(apis, "bw_instances", None)
    if not isinstance(rows, list):
        return []
    return [(row, api) for row, api in zip(rows, apis.apis) if _may_hold_state(row)]


def _may_hold_state(row) -> bool:
    """Whether the instance has a recovery state, or MAY have one: a state that could not be read is no proof of none (`_keep_cache_recovery` marks it stale), and a `<key>.old` left aside is
    the older state a sweep would bring back: both stay targets."""
    unreadable: list = []
    try:
        directory = set_path(STATE_ROOT, row)
        return confirmed_set(STATE_ROOT, row, unreadable) is not None or bool(unreadable) or directory.with_name(directory.name + ".old").exists()
    except OSError:
        return True


def _open_recovery_capture(targets, logger) -> Optional[Capture]:
    """Create the owner-only directory this round copies the cache into, and note which state each target holds right now.

    Taken under `state_lock` for the length of the creation only, and BEFORE the cache publication lock, never inside it: the
    two locks are never nested here. The directory holds a lock of its own for as long as the round lives, so the sweep of a
    full push (`instance_state.sweep_root`) leaves it alone and removes it only once this process is dead. The stamps are the
    manifests' `at` of the states at this moment: a full push that replaces a state before this round promotes into it is
    seen by `_keep_cache_recovery` and wins. None when nothing needs keeping, or when the directory could not be made: the
    round then sends the cache as it is and the confirmed instances' states are marked as not holding it.
    """
    if not targets:
        return None
    try:
        with state_lock(STATE_ROOT):
            capture = open_capture(STATE_ROOT, "cache")
            for instance, _api in targets:
                try:
                    capture.stamps[instance.get("hostname")] = state_stamp(STATE_ROOT, instance)
                except OSError as exc:
                    capture.stamps[instance.get("hostname")] = exc  # a stamp that could not be read: never compared, a failure of that host
        return capture
    except (OSError, StateLockError) as exc:
        logger.warning(f"Could not prepare a copy of the cache for the recovery states ({exc}); sending it as it is, their cache is no longer kept")
        return None


def _copy_cache_for_recovery(capture: Optional[Capture], logger):
    """Copy `/var/cache/bunkerweb` into the capture, to be sent FROM and kept for the recovery states. None if not needed or not possible.

    Called under the cache publication lock, the same hold that sends it, so the copy is what the instances receive and what a
    restore will put back (`push-configs.py` `_push_captured` does the same for a full push). What comes back is the copy opened once,
    as soon as it is complete (`Capture.pinned`: `O_NOFOLLOW` from the trusted parent of the state root down): it is archived and later promoted
    through that open directory, so a swap of the copy or of the capture after this point changes nothing that is sent or kept. A copy that is
    no longer a real directory by then is no copy: the cache goes as it is, and the states are marked as not holding it.
    """
    if capture is None:
        return None
    try:
        cache = capture.path.joinpath("cache")
        cache.mkdir(mode=0o700)
        # Without the internal temporaries of the cache writers: this copy is sent and then kept as the recovery copy of every instance.
        copytree(CACHE_DIR, cache, symlinks=True, dirs_exist_ok=True, ignore=cache_copy_ignore)
        pinned = capture.pinned("cache", kind="cache")
        if pinned is None:
            raise OSError(f"{cache} is no longer a directory of its capture (a link, or gone)")
        return pinned
    except OSError as exc:
        logger.warning(f"Could not copy the cache for the recovery states ({exc}); sending it as it is, their cache is no longer kept")
        return None


def _round_destinations(apis, owner: Optional[Owner] = None, logger=None) -> list:
    """The `(instance row, api)` pairs the round sends to: whatever the list is built from (Rule B). The rows of the database list when the caller carries them, else a row made of the hostname of each
    api (the `BUNKERWEB_INSTANCES` fallback, which can name a host whose record was kept after its row was deleted). A destination is armed (`_begin_round`) but only a target (`_recovery_targets`: identity
    validated) is ever promoted or put back, so a fallback host is left pending after a confirmed reload."""
    rows = getattr(apis, "bw_instances", None)
    if isinstance(rows, list):
        return list(zip(rows, apis.apis))
    members = getattr(apis, "apis", None)
    if not isinstance(members, list):
        return []
    # A record is filed under the hostname the database gave, `host_of` is lower case: every name this host is filed under is armed (`registered_names`). A listing of the records that FAILED proves
    # nothing: that host could not be armed (`owner.unarmed`: the send still happens, the host is on the row until something settles it).
    destinations = []
    for api in members:
        host, uncertain = host_of(api), []
        destinations.extend(({"hostname": name}, api) for name in registered_names(STATE_ROOT, host, uncertain))
        if not uncertain:
            note_enumerated(owner, host)
        elif owner is not None and host not in getattr(owner, "unenumerated", ()):
            # Not `owner.unarmed`: arming the record named `host` (if there is one) must not settle the names that were never looked at.
            note_unenumerated(owner, host)
            if logger is not None:
                logger.warning(
                    f"Could not list the recovery records of {host} ({uncertain[0]}); its older copy may not be marked as out of date before the cache push: if a later reload is refused, an older cache may be put back on it"
                )
    return destinations


def _note_unsettled(owner: Owner) -> None:
    """At the end of the round: a host this round could not arm and that nothing settled (a promotion that armed it late, a withdrawal, a put-back with Rule A evidence, a release) says so on the row,
    with the at-risk sentence, whatever the row is (success or failure) and whichever host it is (a target or a fallback destination). Nothing is said for a host armed and settled.
    """
    hosts = unsettled_hosts(owner)
    if hosts:
        track_unkept_caches([], [(host, unmarked_cause("")) for host in hosts])


def _begin_round(destinations, owner: Owner, logger) -> None:
    """BEFORE the cache is sent: the record of every destination of the round (`_round_destinations`) goes pending for `owner`, whatever the order the promotions will come in.

    A kill, an exception or a failed step at any later point then leaves each of those hosts without an eligible state older than what it confirms (`instance_state.begin_publication`). A host whose record
    cannot be set pending is said in the log, and the cache is sent to it all the same: what is sent does not change; its promotion tries the record again and says so on the row when it cannot.
    """
    for instance, _api in destinations:
        name = instance.get("hostname")
        try:
            armed = begin_publication(STATE_ROOT, instance, owner)
        except Exception as exc:
            logger.warning(f"Could not mark the recovery state of {name} as in use: {exc}")
            if hasattr(owner, "unarmed") and name not in owner.unarmed:
                owner.unarmed.append(name)  # not armed, so said on the row unless something settles it
            continue
        if not armed:
            logger.warning(
                f"Could not mark the recovery state of {name} as out of date before the cache push: if a later reload is refused, an older cache may be put back on it"
            )


def _release_round(destinations, owner: Owner, logger) -> None:
    """The round ended before anything reached an instance: the records it set pending (and the hosts it could not arm) are exactly what the instances run, so they are plain again (evidence i of Rule A)."""
    for instance, _api in destinations:
        try:
            restore_eligible(STATE_ROOT, instance, owner)
        except Exception as exc:
            logger.warning(f"Could not return the recovery state of {instance.get('hostname')} to service: {exc}")


class ReloadLeaseError(RuntimeError):
    """The round cannot show that the reload lock is still its own. It stops touching instances (`_stand_down_after_send` first puts back what it already sent)."""


class ReloadLeaseLost(ReloadLeaseError):
    """The reload lock is no longer this round's: the broker answered that another round holds it, or that it expired."""


class ReloadLeaseUnverified(ReloadLeaseError):
    """The broker could not be asked, or did not answer: nothing is known about the lock, and unknown is not 'still mine'."""


# What a failed round says on its run row, by reason code: a closed set written here, each code mapped to its own sentence. The only text a failure of the worker's own
# (`RoundFailure`) chooses is one of these keys; the hosts it names travel as a list and are escaped and bounded (`host_names`) when the row is built.
ROUND_SEND_FAILED = "send-failed"
ROUND_RELOAD_REFUSED = "reload-refused"
ROUND_FAILURE_LINES = {
    ROUND_SEND_FAILED: "Failed to send /var/cache/bunkerweb to BunkerWeb instances",
    ROUND_RELOAD_REFUSED: "Failed to request BunkerWeb reload",
}


class RoundFailure(RuntimeError):
    """A failure of a cache round that the worker raises itself: `code` is a key of `ROUND_FAILURE_LINES`, `hosts` the instances it names (the hostnames the cache could not be put back on).

    `str(exc)` is the message the worker log keeps; the row never reads it (`_round_failure_line`).
    """

    def __init__(self, message: str, code: str, hosts=()):
        super().__init__(message)
        self.code = code
        self.hosts = list(hosts)


class ReloadLease:
    """The reload lock as ONE round owns it: a token, renewed while the round works, released only by that token.

    The key used to hold a bare "1" with a 300 s TTL that nothing renewed, and the round released it with an unconditional
    delete. A round that outlived its TTL (the cache publication lock alone can be waited for 600 s) was joined by a second
    one, and the first one's release then deleted the SECOND round's lock. Now: the value is a token (`SET NX`), a daemon
    thread renews the TTL every `RELOAD_LOCK_RENEW_EVERY` while the round runs, `verify()` renews synchronously (called after each
    blocking wait and immediately before each send to an instance), and every write goes through a script that compares the token
    first. The two differ on a broker that cannot be reached: the heartbeat retries it (the TTL is three beats long, so one miss costs
    nothing and is not a verdict), but `verify()` passes only on the broker's positive answer that the key holds this token, and raises
    `ReloadLeaseUnverified` otherwise; a broker that answers "not yours" is `ReloadLeaseLost`, and it stays lost.
    """

    def __init__(self, client, logger):
        self.client = client
        self.logger = logger
        self.token = uuid4().hex
        self.lost = Event()
        self._stop = Event()
        self._thread: Optional[Thread] = None

    def acquire(self) -> bool:
        if not self.client.set(RELOAD_LOCK_KEY, self.token, nx=True, ex=RELOAD_LOCK_TTL):
            return False
        self._thread = Thread(target=self._beat, daemon=True, name="bw-reload-lease")
        self._thread.start()
        return True

    def _beat(self) -> None:
        while not self._stop.wait(RELOAD_LOCK_RENEW_EVERY):
            if not self.extend():
                return

    def extend(self) -> bool:
        """Renew the TTL. False once the lock is known to belong to someone else (or to nobody)."""
        if self.lost.is_set():
            return False
        try:
            if int(self.client.eval(EXTEND_IF_OWNER, 1, RELOAD_LOCK_KEY, self.token, RELOAD_LOCK_TTL)) == 1:
                return True
        except Exception as exc:
            self.logger.warning(f"Could not renew the reload lock ({exc}); trying again")
            return True
        self.lost.set()
        return False

    def verify(self) -> None:
        """Return only when the broker answered that the lock holds this round's token (renewed on the way); raise otherwise.

        Not `extend()`: the heartbeat may retry a broker it cannot reach, because the TTL is three beats long. A check that a
        step is about to rely on has no such margin, so a timeout or any other error is `ReloadLeaseUnverified`, and only a
        positive answer passes. `ReloadLeaseLost` is the broker saying the key is not this round's (it stays lost).
        """
        if self.lost.is_set():
            raise ReloadLeaseLost(self._LOST)
        try:
            owned = int(self.client.eval(EXTEND_IF_OWNER, 1, RELOAD_LOCK_KEY, self.token, RELOAD_LOCK_TTL)) == 1
        except Exception as exc:
            raise ReloadLeaseUnverified(
                f"the reload lock could not be verified ({type(exc).__name__}: {exc}); this round does not act on an ownership it cannot confirm"
            ) from exc
        if not owned:
            self.lost.set()
            raise ReloadLeaseLost(self._LOST)

    _LOST = "the reload lock was taken over by another round while this one was still working; this round stopped without touching the instances again"

    def release_if_clean(self, dirty_key: str) -> int:
        """Release it when nothing is flagged: 1 released, 0 flagged (go round again), -1 the lock is not this round's."""
        return int(self.client.eval(RELEASE_IF_CLEAN, 2, RELOAD_LOCK_KEY, dirty_key, self.token))

    def release(self) -> bool:
        """Stop renewing and delete the lock, only if it is still this round's token."""
        self._stop.set()
        try:
            return bool(self.client.eval(RELEASE_IF_OWNER, 1, RELOAD_LOCK_KEY, self.token))
        except Exception as exc:
            self.logger.warning(f"Could not release the reload lock ({exc}); it expires on its own")
            return False


def _settle_late_reloads(apis, lease: "ReloadLease", responses: dict, logger, read_timeout: int = 0) -> tuple[bool, dict]:
    """Decide a reload that only failed to CONFIRM the way a full push does: from the generation that became ready.

    An instance whose answer is the confirmation timeout and names its generation is asked, within the longer of `READINESS_WAIT`
    and `read_timeout` (`reload_confirmation`, the function `push-configs` uses), whether that generation published readiness afterwards. If it
    did, its answer becomes a success: the reload counts, its banner entry clears and its recovery state is kept. If it did not
    inside the budget, nothing changes: it is neither confirmed nor refused, and `_keep_cache_recovery` treats it as not
    taken (the accepted cache goes back on its disk). That is the safe side: the disk then only ever holds a cache that was
    confirmed, so a restart cannot load an unconfirmed one, and the owed retry sends the new cache again and decides it.
    Only called for a reload that did not succeed everywhere. Returns whether every instance answered success now, and the answers.
    """
    waiting = any(isinstance(a, dict) and a.get("status") != "success" and is_unconfirmed_reply(a.get("msg")) for a in responses.values())
    if not waiting:
        return False, responses
    # The wait can be 120 s long: the holder keeps its lock for it (renewed by token, never a key that is someone else's). A lease that
    # cannot be shown to be this round's is not waited on: nothing is settled, which is the 'not confirmed' side (the accepted cache goes
    # back on the disk of those instances, the owed retry decides the new one).
    try:
        lease.verify()
    except ReloadLeaseError as exc:
        logger.warning(f"Not asking whether the new generation became ready: {exc}")
        return False, responses
    logger.warning("The reload was not confirmed in time; asking the instances whether the new generation became ready")
    late = hosts_confirmed_late(apis.apis, responses, read_timeout=read_timeout, logger=logger)
    settled = responses.copy()
    for host in late:
        logger.info(f"The new generation of {host} became ready after the confirmation window; keeping it")
        settled[host] = {"status": "success", "msg": "reload confirmed late"}
    return _all_took(apis, settled), settled


def _all_took(apis, responses: dict) -> bool:
    """Whether every instance of the caller answered, and answered success."""
    return all(isinstance(responses.get(host_of(api)), dict) and responses[host_of(api)].get("status") == "success" for api in apis.apis)


def _keep_cache_recovery(
    targets,
    capture: Optional[Capture],
    cache: Optional[Path],
    responses: dict,
    logger,
    lease: "Optional[ReloadLease]" = None,
    locality: Optional[dict] = None,
    owner: Optional[Owner] = None,
) -> list:
    """Make the recovery state of each instance agree with its own answer, so that a later refused save restores THIS cache.

    An instance that answered success, or confirmed late, gets the cache it was sent as the cache of its state (promoted under
    `state_lock`, unless a full push replaced the state since this round started: that state is newer and stays). Without a
    copy (it could not be taken) the state is marked as not holding the cache, which makes a restore from it report itself
    incomplete rather than put an older cache back; if the lock cannot be taken in its bound, the state is marked stale
    instead (no lock needed) and nothing is promoted. An instance that did not take the reload has the older cache of its state
    put back on its disk (`_put_back_accepted_cache`), so a restart loads the last accepted one. Returns the hostnames whose
    accepted cache could not be put back. `lease` is checked before each put-back but does not stop it (see there); `locality`
    is the dict of the round that remembers which instances read this worker's own cache directory. `owner` is the token of the publication this round is: the records of its hosts were set
    pending for it before the send (`_begin_round`), so only it reads those states as eligible, and it returns a host's record to plain only after the put-back of that host was made AND the refusal
    is certain (Rule A, `_reload_refused_for_certain`). With no reload answer (the cache send failed, the lease was lost before `/reload`, the host did not reply) the record stays pending: a manual
    reload may have loaded what was sent.
    """
    taken = [(instance, api) for instance, api in targets if _reload_took(responses.get(host_of(api)))]
    refused = [(instance, api) for instance, api in targets if not _reload_took(responses.get(host_of(api)))]
    # The copies this round could not update, with why (the first cause is the one the run row gives): said once, as a notice on the row of the job.
    unkept: list = []
    updated: list = []
    if taken:
        try:
            with state_lock(STATE_ROOT):
                for instance, _api in taken:
                    name = instance.get("hostname")
                    failures: list = []
                    unmarked: list = []  # `promote_cache` appends to it when its invalidation of the older state is not certain
                    try:
                        # `promote_cache` answers False both for an instance with no state (nothing was lost) and for a copy it could not build.
                        unreadable: list = []
                        try:
                            had_state = confirmed_set(STATE_ROOT, instance, unreadable, owner) is not None
                        except OSError as exc:
                            unreadable.append(exc)
                            had_state = False
                        if unreadable:
                            unkept.append((name, _unreadable_state_cause(instance, unreadable[0], logger, owner)))
                            continue
                        if not had_state and discard_leftovers(STATE_ROOT, instance):
                            # A swap that was interrupted left an older directory and nothing eligible (the sweep before the round could not run, or the record does not name it): there is nothing to
                            # promote into and nothing to invalidate, and the host says so instead of leaving it for a later sweep.
                            logger.warning(
                                f"The recovery state of {name} was left by an interrupted update and is not usable: it was removed, and the cache was not kept for it"
                            )
                            unkept.append((name, COPY_NOT_USABLE))
                            continue
                        # The two stamps of the state (when the round began, now) are compared only when BOTH were read: a read that failed is a failure of that host, never "replaced by a newer state".
                        began = now = stamp_error = None
                        if cache is not None and capture is not None:
                            began = capture.stamps.get(name)
                            if isinstance(began, OSError):
                                stamp_error = began
                            else:
                                try:
                                    now = state_stamp(STATE_ROOT, instance, owner)
                                except OSError as exc:
                                    stamp_error = exc
                        if cache is None or capture is None:
                            # The state is marked first, then opened and verified once and rewritten relative to that directory (`forget_cache`); not certain: it could not be marked, so the older cache may still be selected.
                            certain = forget_cache(STATE_ROOT, instance, owner)
                            if had_state or not certain:
                                cause = "no copy of the cache was taken for it"
                                unkept.append((name, cause if certain else _older_copy_unmarked(name, cause, logger)))
                        elif stamp_error is not None:
                            unkept.append((name, _unreadable_state_cause(instance, stamp_error, logger, owner)))
                        elif now != began:
                            # Another writer changed the state of this host while the round ran (two stamps that were both READ, and differ). Only a state that is there and holds a cache stands for the copy of this round
                            # (it is newer): one that is gone, or that holds no cache, is no copy of it, so the host keeps its notice (and gets one if it had a state when the round began).
                            if holds_cache(STATE_ROOT, instance, owner):
                                logger.warning(f"The recovery state of {name} was replaced by a full push while this cache push ran: keeping the newer state")
                                updated.append(name)
                            else:
                                again: list = []
                                try:
                                    gone = confirmed_set(STATE_ROOT, instance, again, owner) is None
                                except OSError as exc:
                                    gone = True
                                    again.append(exc)
                                if again:  # the state could not be read this time: not "gone", and not to be selected again once reads recover
                                    unkept.append((name, _unreadable_state_cause(instance, again[0], logger, owner)))
                                    continue
                                logger.warning(
                                    f"The recovery state of {name} {'is gone' if gone else 'was replaced by one that holds no cache'} after this cache push ran: "
                                    "its recovery copy was not updated with the cache"
                                )
                                if capture.stamps.get(name) is not None:
                                    unkept.append(
                                        (name, "its recovery copy is no longer there" if gone else "the recovery copy that replaced it holds no cache")
                                    )
                        elif promote_cache(STATE_ROOT, instance, cache, failure=failures, unmarked=unmarked, owner=owner):
                            updated.append(name)
                        elif had_state or unmarked:
                            # `promote_cache` swallowed the exception that made the build fail and handed it back: the log has it, the row has its cause (`row_cause`).
                            if failures:
                                logger.warning(f"Could not update the recovery copy of the cache of {name}: {failures[0]}")
                                cause = keep_failure_cause(failures[0])
                            else:
                                cause = "the recovery copy was not updated" if unmarked else "the copy of the cache could not be built"
                            unkept.append((name, _older_copy_unmarked(name, cause, logger) if unmarked else cause))
                    except Exception as exc:
                        logger.warning(f"Could not keep the cache sent to {name} for a later restore: {exc}")
                        cause = keep_failure_cause(exc)
                        unkept.append((name, _older_copy_unmarked(name, cause, logger) if unmarked else cause))
        except StateLockError as exc:
            logger.warning(f"Could not keep the cache sent for a later restore: {exc}. Nothing was promoted; the older states are withdrawn")
            updated = []
            unkept = []
            for instance, _api in taken:
                cause = keep_failure_cause(exc)
                if not withdraw(STATE_ROOT, instance, owner):
                    logger.error(f"Could not withdraw the recovery state of {instance.get('hostname')}: a restore may put back an older cache")
                    cause = unmarked_cause(cause)
                unkept.append((instance.get("hostname"), cause))
        # Per host, across the rounds of one run: a host is cleared only when ITS copy was updated here, never because another host confirmed.
        track_unkept_caches(updated, unkept)
    not_put_back = []
    locality = {} if locality is None else locality
    for instance, api in refused:
        certain = _reload_refused_for_certain(responses.get(host_of(api)))
        if not _put_back_accepted_cache(instance, api, logger, lease, locality, owner, refused=certain):
            not_put_back.append(str(instance.get("hostname")))
    return not_put_back


def _unreadable_state_cause(instance, error, logger, owner=None) -> str:
    """A recovery state that could not be READ (an inspection that failed proves no absence: once reads recover an older cache would be selected again): its record is withdrawn, no lock needed.

    Returns the cause for the host's notice: the failure (`keep_failure_cause`), with the fixed sentence of `_older_copy_unmarked` when the record could not be withdrawn.
    """
    name = instance.get("hostname")
    logger.warning(f"Could not read the recovery state of {name}: {error}")
    cause = keep_failure_cause(error)
    return cause if withdraw(STATE_ROOT, instance, owner) else _older_copy_unmarked(name, cause, logger)


def _older_copy_unmarked(name, cause: str, logger) -> str:
    """The cause of a host whose older recovery copy could not be invalidated for certain: said in the worker log, and on the row with a fixed sentence (`unmarked_cause`)."""
    logger.warning(f"Could not mark the older recovery copy of {name} as out of date: if a later reload is refused, an older cache may be put back on it")
    return unmarked_cause(cause)


def _reload_took(answer) -> bool:
    return isinstance(answer, dict) and answer.get("status") == "success"


# The one reply of `POST /reload` that PROVES the candidate on the disk did not take effect (Rule A (ii)): `nginx -t` refused those files (`src/bw/lua/bunkerweb/api.lua`, before any signal),
# so a manual reload of them, which takes no publication lock, is refused too. Every other reply, the pre-signal ones included (busy, not attempted, a marker or signal error), says only that
# THIS request did not load them.
_REFUSED_FILES_REPLY = "config check failed"


def _reload_refused_for_certain(answer) -> bool:
    """Whether the host answered that the configuration test refused the files, so that it still runs the generation it ran before (Rule A (ii))."""
    if not isinstance(answer, dict) or answer.get("status") == "success":
        return False
    return str(answer.get("msg") or "").startswith(_REFUSED_FILES_REPLY)


def _end_publication(apis) -> None:
    """Release the instances a round still holds (a failed send, a lost lease: no reload followed) and drop its name."""
    end = getattr(apis, "end_publication", None)
    if end is not None:
        end()
        apis.publication = None


def _caller_for(api):
    """A caller of ONE instance (the restore goes to the instance that did not take the reload, not to the fleet)."""
    from ApiCaller import ApiCaller  # type: ignore

    return ApiCaller([api])


LOCALITY_LOOKUP_TIMEOUT = 3.0
MAX_PENDING_LOOKUPS = 4
_STALLED = "<stalled>"  # a key of the per-round dict that cannot be a host name
_PENDING_LOOKUPS: dict = {}
_PENDING_LOOKUPS_LOCK = Lock()


def _shares_cache_directory(host: str, round_state: Optional[dict] = None) -> bool:
    """Whether the instance at `host` may read the very directory this worker's jobs write (`/var/cache/bunkerweb`).

    Decided BEFORE anything is sent to it, by comparing addresses and writing nothing: the instance is on this host when
    one of the addresses its name resolves to is an address of this host, which only a local address can be bound to
    (every 127.x.y.z, `::1`, and each address of each local interface; an address of another host, container or pod fails
    with EADDRNOTAVAIL). That covers the all-in-one image and the Linux package whatever name the instance was registered
    under (`127.0.0.1`, `localhost`, the machine's name, its LAN address). Only a PROOF that every address is not local says
    'remote': `EADDRNOTAVAIL` from `bind`. Anything the worker could not find out (a name that does not resolve, or not inside
    `LOCALITY_LOOKUP_TIMEOUT`, no socket to be had, a denied bind) is treated as shared: the cost is one put-back not made and
    named, the cost of the opposite error is the worker's own live cache replaced. Not covered, by the nature of the test: a
    remote instance that mounts this worker's cache volume. `round_state` (a dict the caller keeps for one round) remembers the
    answer per name and, once a lookup has timed out, answers 'shared' for the other names without looking them up.
    """
    if round_state is not None and host in round_state:
        return round_state[host]
    shared = _lookup_shares_cache_directory(host, round_state)
    if round_state is not None:
        round_state[host] = shared
    return shared


class _Lookup:
    """One name resolution on a thread of its own, so that waiting for it can be given up (`getaddrinfo` has no deadline)."""

    def __init__(self, host: str):
        self.host = host
        self.done = Event()
        self.found = None
        self.thread = Thread(target=self._run, daemon=True, name="bw-locality-lookup")

    def _run(self) -> None:
        try:
            self.found = getaddrinfo(self.host, None, type=SOCK_STREAM)
        except BaseException:
            self.found = None  # any failure to resolve is 'unknown', the same as an empty answer
        finally:
            self.done.set()
            with _PENDING_LOOKUPS_LOCK:
                if _PENDING_LOOKUPS.get(self.host) is self:
                    del _PENDING_LOOKUPS[self.host]


def _resolve_within_deadline(host: str):
    """`(addresses, stalled)`: the addresses of `host`, or None when they are not known; `stalled` when the cause is the deadline (or no thread to run it).

    A lookup that outlives the deadline keeps running on its daemon thread, which never keeps the process from exiting. It stays
    in `_PENDING_LOOKUPS` until it returns: a second request for the same name waits on that one instead of starting another, and
    no more than `MAX_PENDING_LOOKUPS` run at once (the rest answer None at once), so a stuck resolver costs a bounded number
    of threads however many rounds ask.
    """
    with _PENDING_LOOKUPS_LOCK:
        lookup = _PENDING_LOOKUPS.get(host)
        if lookup is None:
            if len(_PENDING_LOOKUPS) >= MAX_PENDING_LOOKUPS:
                return None, True
            lookup = _Lookup(host)
            try:
                lookup.thread.start()
            except RuntimeError:
                return None, True
            _PENDING_LOOKUPS[host] = lookup
    if not lookup.done.wait(LOCALITY_LOOKUP_TIMEOUT):
        return None, True
    return lookup.found or None, False


def _lookup_shares_cache_directory(host: str, round_state: Optional[dict]) -> bool:
    """`True` unless every address of `host` was proven not to be an address of this host. Unknown is shared.

    Only `EADDRNOTAVAIL` from `bind` proves an address is not local. A successful bind proves it is. Anything else (no socket
    to be had, a bind that is denied, an address family this host lacks, a name that does not resolve in time) proves nothing,
    and the answer is the one that sends nothing: the cost is a put-back not made and named, where the opposite mistake would
    replace the worker's own live cache. After one lookup has timed out in this round, the other names are not looked up at all.
    """
    if round_state is not None and round_state.get(_STALLED):
        return True
    found, stalled = _resolve_within_deadline(host)
    if stalled and round_state is not None:
        round_state[_STALLED] = True
    if found is None:
        return True
    for family, _kind, _proto, _name, sockaddr in found:
        try:
            with new_socket(family, SOCK_STREAM) as probe:
                probe.bind((sockaddr[0], 0, *sockaddr[2:]))
            return True
        except OSError as exc:
            if exc.errno != errno.EADDRNOTAVAIL:
                return True
        except Exception:
            return True
    return False


def _put_back_accepted_cache(
    instance, api, logger, lease: "Optional[ReloadLease]" = None, locality: Optional[dict] = None, owner: Optional[Owner] = None, refused: bool = False
) -> bool:
    """The reload of this instance was refused or never confirmed: put the cache of its last accepted state back on its disk.

    The push already replaced the instance's `/var/cache/bunkerweb` with the new cache, and nginx kept its old workers, so a
    restart before the next push would load a cache no reload accepted. No reload follows: none ran or none was confirmed, the
    instance still serves the generation that state belongs to. A state with no cache, or no state, has nothing to put back and
    is reported by name. The files are sent from the state, never from the live directory, so nothing here reads or writes it.

    An instance on THIS host (all-in-one, Linux) reads the very directory the jobs write: putting the older cache on its disk
    would replace the worker's live cache with it, and the owed retry would then send, confirm and acknowledge material that is
    no longer there. That is established first (`_shares_cache_directory`), and such an instance keeps the refused cache on its
    disk until the next push, which is reported by name.

    The put-back is disk only: the record of the host returns to plain only when `refused` says that the host cannot run what was sent (its configuration test refused those files: Rule A).
    Otherwise it stays pending for `owner` and the host has no recovery copy until the next successful full push.
    """
    name = instance.get("hostname")
    state = confirmed_set(STATE_ROOT, instance, owner=owner)
    # Read once more, now: it must still be a valid manifest of this very instance (`open_state`), and it is the only one the decisions below are taken on. The
    # state is opened once here (`pin`): the cache is sent from the directory that was opened and checked, never from a path resolved again at the send, so a
    # swap of the cache directory or of the state directory after this point changes nothing that is sent. The record of its host is pending for `owner` (the round that
    # sent the cache): only that round reads it as eligible, and it returns it to plain below once the put-back was made.
    manifest = open_state(state, instance, pin=True, owner=owner) if state is not None else None
    if state is None or manifest is None:
        logger.error(f"{name} did not take the cache reload and this worker holds no recovery copy of it: the cache it was sent stays on its disk")
        return False
    try:
        # Once per put-back: an entry of the state its manifest does not list is never sent.
        unlisted = unlisted_entries(state, manifest)
        if unlisted:
            logger.warning(unlisted_warning(name, unlisted))
        # Listed in the manifest and a real directory, never a link: opened without following one, and archived through that open directory.
        kept = kind_directory(state, manifest, "cache")
        if "cache" in (manifest.get("not_held") or []) or kept is None:
            logger.error(f"The recovery copy of {name} holds no cache: the cache it was sent stays on its disk, the restore is incomplete")
            return False
        if _shares_cache_directory(host_of(api), locality):
            logger.error(
                f"{name} reads this worker's own cache directory, or this worker cannot tell that it does not: the accepted cache cannot be put back there without replacing the live one, the refused cache stays on its disk until the next push"
            )
            return False
        from ApiCaller import folder_push_timeout  # type: ignore

        try:
            put_back_timeout = folder_push_timeout(30, _push_service_count(logger))  # sizing first: the check below is the last thing before the send

            def check_lease() -> None:
                # Run by `send_files` after the archive is built, immediately before the first request. A put-back is a recovery write, fenced
                # by the publication lock the round still holds (no other writer of any instance can send or reload meanwhile), so a lease that
                # cannot be shown to be this round's does not stop it: leaving the refused cache on the disk is the unsafe side. It is said.
                try:
                    if lease is not None:
                        lease.verify()
                except ReloadLeaseError as exc:
                    logger.warning(
                        f"Putting the last accepted cache back on {name} without the reload lock ({exc}); the publication lock still serializes the writers"
                    )

            # Under the cache publication lock like every other `/cache` push (`tests/unit/common/test_cache_publication_lock.py` holds the
            # tree to it): the send reads the state, not the live directory, so the lock costs the jobs a wait and protects nothing here.
            with cache_publication_lock(logger):
                put_back = bool(
                    _caller_for(api).send_files(
                        kept.as_posix(), "/cache", timeout=put_back_timeout, before_send=check_lease if lease is not None else None, **archive_kwargs(kept)
                    )
                )
        except Exception as exc:
            logger.error(f"Putting the last accepted cache back on {name} raised {type(exc).__name__}: {exc}")
            return False
        if manifest.tree.refused:
            # What the walk met inside the cache and did not send (a link that leaves it, a file that is not regular): the rest went, and the put-back is incomplete.
            logger.warning(refused_warning(name, manifest.tree.refused))
            put_back = False
        if not put_back:
            logger.error(f"Could not put the last accepted cache back on {name}: the cache it was sent stays on its disk")
        else:
            logger.warning(f"Put the last accepted cache back on {name}: its reload was not confirmed")
            # Put back, and the instance serves the generation of that state again only when it is certain that it never took the new one (`refused`): only then is the record plain (for any run).
            if refused:
                restore_eligible(STATE_ROOT, instance, owner)
            else:
                logger.warning(f"The reload of {name} was not refused for certain: its recovery copy stays out of service until the next successful push")
        return put_back
    finally:
        manifest.tree.close()


def _stand_down_after_send(exc: "ReloadLeaseError", apis, targets, capture, cache, logger, locality: dict, owner: Optional[Owner] = None) -> "ReloadLeaseError":
    """The cache was sent and the reload lock cannot be shown to be this round's: no reload is requested, the last accepted cache goes back.

    Without this the instances that already received the candidate cache would keep it with no reload coming and no put-back, and a
    restart before the retry would load a cache nothing confirmed. Writing to the instances without the reload lock is safe HERE
    because this round still holds `instance_state.publication_lock` (taken before the capture, released by the caller after this
    returns): every other writer of an instance, a second round that took the reload lock over and `push-configs` alike, waits for
    it before it sends, reloads or records anything, so it can neither send meanwhile nor see the instance between the two writes,
    and what it sends afterwards is applied after the put-back. A job writing the worker's cache directory touches no instance. The
    exposure that remains is a second worker with a private state volume (its publication lock is another file): `src/worker/AGENTS.md`
    already limits the supported topology to one worker, or workers sharing `/var/lib/bunkerweb`.

    The put-back is the usual one (`_put_back_accepted_cache`: an instance on this host or without a usable copy is skipped and named).
    Returns the exception to raise, the same class as `exc`, whose message names what could not be put back.
    """
    not_put_back = _keep_cache_recovery(targets, capture, cache, {}, logger, None, locality, owner)
    held = {id(api) for _instance, api in targets}
    # An instance with no recovery state at all received the cache too, and has nothing to be given back.
    every = apis.apis if isinstance(getattr(apis, "apis", None), list) else []
    unmanaged = [str(host_of(api)) for api in every if id(api) not in held]
    stuck = not_put_back + unmanaged
    put_back = [str(instance.get("hostname")) for instance, _api in targets if str(instance.get("hostname")) not in not_put_back]
    message = f"{exc}. The cache already sent to the instances was never confirmed by a reload"
    if put_back:
        message += f"; the last accepted cache was put back on {', '.join(put_back)}"
    if stuck:
        message += (
            f"; it could not be put back on {', '.join(stuck)}: their disk holds a cache no reload confirmed, "
            "they must not be restarted before the next confirmed push"
        )
        logger.error(message)
    else:
        logger.warning(message)
    failure = type(exc)(message)
    failure.put_back, failure.stuck = put_back, stuck  # said on the row, as hostnames, instead of the message
    return failure


@contextmanager
def _forwarded_environment(forwarded_env: dict):
    """The settings the scheduler forwarded (`job_env`), over this process' own for the length of the block.

    The reload that follows a job runs after the job's environment is restored, and reads `DISABLE_CONFIGURATION_TESTING` like the job does.
    """
    previous = {name: os.environ.get(name) for name in forwarded_env}
    os.environ.update(forwarded_env)
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _request_reload_debounced(apis, broker_url: str, logger) -> None:
    """Push the cache tree to every instance and reload them, one reload at a time.

    `send_files` ships the whole /var/cache/bunkerweb tree, so one push carries every job's
    output -- but only the output that existed when the tar was built. The debounce therefore
    guards the reload alone: a job that loses the lock flags the run dirty, and the holder goes
    round again, so the last writer's files always leave with a push. Skipping the push for the
    losers instead (which is what this did) silently dropped the output of every job that landed
    inside the window -- a downloaded blocklist or a fresh certificate that never reached the
    instances, with the job recorded as a success.
    """
    from ApiCaller import folder_push_timeout, hot_apply_argument, log_apply_outcome  # type: ignore  # DEV-2b3 (deps are on sys.path by now, like every other import here)
    from reload_outcome import record_reload_responses  # type: ignore

    client = _broker_client(broker_url)
    test = "no" if os.getenv("DISABLE_CONFIGURATION_TESTING", "no").lower() == "yes" else "yes"
    # Decided once for the whole call: which instances read this worker's own cache directory (`_shares_cache_directory`).
    locality: dict = {}
    # The rows `_get_apis` could build no caller for: nothing is sent to them.
    unusable = getattr(apis, "bw_unusable", None)
    unusable = unusable if isinstance(unusable, list) else []

    # Never reload on top of a configuration push. push-configs renders with
    # `gen/main.py --output /etc/nginx`, and gen/main.py EMPTIES its output directory before
    # rendering into it; on a co-located deployment (All-in-one, the Linux package) that directory
    # is the running instance's live configuration, so for the length of a render there is no
    # variables.env on disk. A reload landing there brings the new cycle up with an empty
    # internalstore -- the variables live in a per-Lua-VM LRU, so init_by_lua's "keeping previous
    # LRU data" branch keeps nothing -- and api.lua's IP whitelist comes from that store, so the
    # instance then refuses EVERY control-plane request, POST /confs included. That is the one
    # request that could repair it, so the instance never recovers: CI run 34576775876 spent five
    # minutes answering `ping` and 444 to everything else after exactly this interleaving.
    #
    # The instance already refuses a reload that overlaps the /confs SWAP (the swap lock in
    # api.lua). The render happens here, on the worker, outside anything the instance can observe,
    # which is why the guard has to live on this side.
    #
    # Holding costs no reload: the push ends with its own `_trigger_reload`. A lease left behind by
    # a killed worker holds reloads until it expires, about a minute (only its holder renews it).
    if _push_configs_in_flight(client, logger):
        # Owed, not dropped, and NOT via RELOAD_DIRTY_KEY: that flag is only ever read by the
        # holder of the reload lock, so raising it on a path that returns without taking the lock
        # leaves the material on this worker with nothing to back off a retry. The push ships the whole
        # cache tree, but it may already have pushed /cache before this job wrote its files -- the
        # lease covers the reload too -- so the durable marker is what guarantees the next run
        # carries them. Same marker and same reasoning as the no-instance branch in `execute_job`.
        logger.info("A configuration push is running or pending; leaving the reload to it and recording the cache push as owed")
        _mark_reload_owed(broker_url, logger, client=client)
        return

    # Announce the files BEFORE bidding for the lock. The holder cannot release while this flag
    # stands, so whoever ends up holding it either claims the flag and pushes after we set it, or
    # cannot release and goes round again. Flagging after a failed acquisition instead leaves the
    # window where the holder checked, found nothing, and released.
    # No expiry: a round can outlast any fixed life, and only the round that pushes may clear it.
    client.set(RELOAD_DIRTY_KEY, "1")

    lease = ReloadLease(client, logger)
    if not lease.acquire():
        logger.info("Reload already running, flagged the run as dirty for the holder to pick up")
        return

    released = False
    try:
        for _ in range(MAX_RELOAD_ROUNDS):
            # A failed render releases its lease but leaves the generation flags raised between retries.
            if _push_configs_in_flight(client, logger):
                logger.info("Configuration generation is pending; holding job publication")
                return
            # Claim every flag raised so far: those jobs wrote their files before flagging, so
            # this push carries them. Anything raised from here on earns another round.
            client.delete(RELOAD_DIRTY_KEY)
            claimed_acks = client.smembers(ACK_PENDING_KEY)
            # Claimed with them, and for the same reason: this push carries what was owed when the
            # tar was built, and nothing raised after it.
            claimed_owed = client.get(RELOAD_OWED_KEY)
            # Read before the tar is built, for the same reason `claimed_owed` is: it is the cutoff
            # that says which run rows this push can honestly speak for.
            round_start = datetime.now().astimezone()

            # DEV-2b3 (port of dev 462c1e851): the archive is the whole cache tree, so its size
            # tracks the number of services -- a fleet with a hundred of them regularly needs more
            # than the flat 30s read budget this used to take, and the push failed on the timeout
            # with every file already built. The floor stays at that same 30s, so a small install
            # behaves exactly as before. `send_files` derives the body-write budget from the read
            # one; it reaches the socket only once `API.request` accepts it (dev 7a6bf2c70).
            #
            # Under the publication lock, and only the push: `POST /cache` publishes by replacing
            # every top-level entry of the destination with this tar's copy, and on a co-located
            # deployment (the Linux package, all-in-one) that destination is the very directory the
            # jobs write into. A `cache_file` landing between the tar and the instance's swap was
            # renamed into `.bw-trash` and deleted -- row in the database, no file on disk, job
            # recorded a success. `send_files` returns only once the instance has swapped, so
            # holding it here is what covers that whole window -- for the three `jobs.Job` methods
            # that take the lock (`cache_file`, `del_cache`, `restore_cache`). A job writing into
            # its cache directory directly, as certbot does through `--config-dir`, is not covered.
            # The reload below is deliberately OUTSIDE it: it touches no file, and a job blocked
            # behind a 30 s reload buys nothing.
            # Acquisition failure raises before send_files; the existing failure path retains
            # reload debt and deferred acknowledgements for a later attempt.
            #
            # The recovery states follow what is sent here: an instance that has one gets, once ITS reload is
            # confirmed, the cache it was just sent as the cache of that state (a refused save of push-configs restores the
            # state, and one that kept an older cache would put it back over a newer accepted one). The copy is taken in
            # the same hold of the lock that sends it, and sent from, so it is what the instance received.
            # One writer at a time owns a publication (`instance_state.publication_lock`): `push-configs` sends the same instances their
            # files and reloads them, and the state of an instance has to end up holding what its LAST confirmed reload loaded, which
            # two interleaved writers cannot be ordered to. The states a round keeps are read, and the instances touched, only
            # inside it. The wait is bounded; the reload lease is renewed meanwhile, so waiting for it never costs the lock.
            publication = ExitStack()
            # The token of THIS publication: the records of its hosts go pending for it before the send, and only it reads them as eligible until they are plain again.
            owner = Owner()
            try:
                publication.enter_context(publication_lock(STATE_ROOT))
            except StateRootError as exc:
                logger.error(f"Not pushing the cache: {exc}. Nothing was sent; recording the cache push as owed")
                # The job that asked for this round has already written its run row: its caller stores the line on that row (without the path of the exception).
                note_refusal(
                    "Not pushing the cache: the recovery state directory of this worker, or the directory of its instances, is a symbolic link. Nothing was sent"
                )
                return
            except StateLockError as exc:
                logger.warning(f"Another publication still owns the instances ({exc}); recording the cache push as owed instead of interleaving with it")
                note_refusal(f"Another publication still owns the instances ({row_cause(exc)}); nothing was sent")
                return
            try:
                _settle_interrupted_swaps(logger)
                targets = _recovery_targets(apis)
                destinations = _round_destinations(apis, owner, logger)
                captured = _open_recovery_capture(targets, logger)
                # From the upload until the reload has answered, the instances refuse a reload that is not this round's.
                apis.publication = str(owner)
                not_restored = []
                cache = None
                try:
                    attempted = sent = False
                    try:
                        with cache_publication_lock(logger):
                            # Before anything is copied or sent, in this same hold: a process killed inside a set (`Job.cache_files`, `Job.del_caches`) left part of it
                            # on disk and the kernel released its lock. A failure raises: the round is owed, nothing is sent.
                            repair_interrupted_sets(get_worker_db(), logger)
                            cache = _copy_cache_for_recovery(captured, logger)
                            # Sizing (a database query) first: it is slow and the lease may change hands meanwhile.
                            service_count = _push_service_count(logger)
                            push_timeout = folder_push_timeout(30, service_count)
                            _begin_round(destinations, owner, logger)  # every destination, BEFORE the first byte is sent
                            attempted = True
                            try:
                                # The archive is built inside `send_files`, which then runs `lease.verify` and sends at once: the check is
                                # the last thing before the bytes leave, after the wait for the lock (up to 600 s), the copy, the sizing
                                # and the compression. Only a positive answer of the broker passes.
                                sent = bool(
                                    apis.send_files(
                                        cache.as_posix() if cache is not None else CACHE_DIR,
                                        "/cache",
                                        timeout=push_timeout,
                                        before_send=lease.verify,
                                        skip=is_internal_cache_name,
                                        **archive_kwargs(cache),
                                    )
                                )
                                if sent and cache is not None and captured.tree is not None and captured.tree.refused:
                                    # What the walk met in the copy and did not send (a link that leaves it, a file that is not regular): the instances hold a
                                    # cache without it, and it is no cache this round can call sent. Handled as a send that returned False.
                                    logger.warning(refused_warning("this cache push", captured.tree.refused))
                                    sent = False
                            except ReloadLeaseError:
                                # Raised by the check, before the first request: nothing reached an instance, so nothing to put back.
                                attempted = False
                                raise
                    finally:
                        if attempted and not sent:
                            # Some instance may already hold the new cache with no reload coming: none of them has confirmed it.
                            # Outside the cache publication lock: the put-back sends from the state, not from the live directory.
                            not_restored = _keep_cache_recovery(targets, captured, cache, {}, logger, lease, locality, owner)
                        elif not attempted:
                            _release_round(destinations, owner, logger)  # nothing reached an instance: what each one runs is what its state says
                    if not sent:
                        raise RoundFailure("Failed to send /var/cache/bunkerweb to BunkerWeb instances", ROUND_SEND_FAILED)

                    # The answers, not just the verdict: a refusal raises the UI's failover banner and an
                    # accepted reload clears it (a busy instance is neither). Recording is best effort and
                    # runs before the raise, so a refused reload is both shown and still retried.
                    try:
                        lease.verify()
                    except ReloadLeaseError as exc:
                        # The cache is on the instances and no reload will confirm it: the publication lock this round still holds is
                        # what serializes the writers of the instances, so the last accepted cache goes back before it is let go.
                        raise _stand_down_after_send(exc, apis, targets, captured, cache, logger, locality, owner) from exc
                    # The read timeout is also declared to the instance, which sizes its own answer budget from it.
                    read_timeout = reload_timeout(service_count, os.environ, RELOAD_TIMEOUT, logger)
                    # The instance may take the cache in its running workers instead of reloading.
                    hot = hot_apply_argument()
                    wanted = test + hot
                    reloaded, reload_responses = apis.send_to_apis(
                        "POST", f"/reload?test={wanted}&read_timeout={int(read_timeout[1])}", timeout=read_timeout, response=True
                    )
                    applied = log_apply_outcome(reload_responses, logger) if hot else None
                    # HTTP 200 alone is no verdict: every instance has to answer success itself before anything is acknowledged or settled.
                    reloaded = reloaded and _all_took(apis, reload_responses)
                    if not reloaded:
                        # Decided like a full push decides it: from the generation that became ready, before the copy is dropped.
                        reloaded, reload_responses = _settle_late_reloads(apis, lease, reload_responses, logger, read_timeout[1])
                    record_reload_responses(get_worker_db(), reload_responses, fleet=True, logger=logger)
                    # Before the copies are kept: a notice about one of them is the line that stays.
                    if reloaded and applied:
                        note_notice(applied)
                    # Per instance, before the raise below: the ones that took the reload run the new cache even if another did
                    # not, and the ones that did not have the last accepted cache put back on their disk.
                    not_restored = _keep_cache_recovery(targets, captured, cache, reload_responses, logger, lease, locality, owner)
                finally:
                    if captured is not None:
                        captured.release()
            finally:
                _note_unsettled(owner)
                _end_publication(apis)
                publication.close()
            if not reloaded:
                raise RoundFailure(
                    "Failed to request BunkerWeb reload"
                    + (
                        f"; the last accepted cache could not be put back on {', '.join(not_restored)}, its disk holds the cache the refused reload carried"
                        if not_restored
                        else ""
                    ),
                    ROUND_RELOAD_REFUSED,
                    not_restored,
                )

            if unusable:
                # Nothing reached those rows: no deferred acknowledgement is applied and no debt is settled (its attempt budget stays, so the retries back off). Owed before
                # the lock goes, as in the `finally` below. The round itself goes on, so what a later job wrote still reaches the instances that can be served.
                client.set(RELOAD_OWED_KEY, uuid4().hex)
                note_owed()
                note_refusal(f"Not reached (unusable API port): {host_names(unusable)}. The other instance(s) were served, the cache push stays owed")
            else:
                # The material is on the instances and they have reloaded: now, and only now, is a
                # change that shipped with it genuinely applied.
                _apply_deferred_acks(client, claimed_acks, logger)
                # Whatever was owed when this round started left with this push: it ships the whole
                # tree, so one successful round settles every job whose own push was skipped or failed
                # earlier. Compare-and-delete, never a blind one -- a debt raised after the tar was
                # built belongs to material this push did not carry. The attempt budget is reset either
                # way: it counts consecutive failures to settle, not lifetime ones, and a debt that
                # outlived this round is a new debt entitled to its own fast window.
                if claimed_owed is not None:
                    client.eval(SETTLE_OWED_IF_UNCHANGED, 1, RELOAD_OWED_KEY, claimed_owed)
                    # Only when a debt was actually outstanding, and for cost rather than correctness:
                    # with nothing owed nothing deferred, so the LIKE scan over bw_jobs_runs would find
                    # nothing on every reload round of an untroubled deployment. The price of the gate
                    # is that a debt the broker loses (eviction, a Redis restart) leaves those pills up
                    # for good -- `_mark_reload_owed` runs before the run row is written, so the row can
                    # outlive the key it was recorded against.
                    #
                    # Not gated on the compare-and-set above: whether a NEWER debt survived this push
                    # says nothing about the rows `round_start` already vouches for.
                    _clear_settled_deferral_pills(round_start, logger)
                client.delete(RELOAD_OWED_ATTEMPTS_KEY)

            outcome = lease.release_if_clean(RELOAD_DIRTY_KEY)
            if outcome == -1:
                # Everything this round did was verified at the time; what cannot be said is whether another round started
                # meanwhile. Owed (the `finally` below), so the next job re-sends and re-confirms.
                logger.error("The reload lock was no longer this round's when it finished: another round took it over. Recording the cache push as owed")
                return
            released = outcome == 1
            if released:
                return
            logger.info("Another job finished during the reload, pushing and reloading again")
            lease.verify()

        logger.warning(f"Still dirty after {MAX_RELOAD_ROUNDS} reload rounds, leaving it to the next job")
    finally:
        # The bound was hit, or the push raised. Either way the flag stays up, and the next job to
        # finish takes the lock and carries whatever is still waiting -- but "the next job" only
        # used to mean a job that exits 1, so a failed push waited for the next *change* instead of
        # the next run. The owed flag makes any later run carry it.
        if not released:
            # Owed BEFORE the lock goes, not after: release first and another worker can take the
            # lock, push, clear the debt, and then have this frame raise it again behind it -- one
            # fleet reload nobody owed. A new token, so the next push settles this debt and not an
            # older one it never carried.
            try:
                client.set(RELOAD_OWED_KEY, uuid4().hex)
                # Only now does the run row get to say `deferred: `: the broker acknowledged the debt.
                note_owed()
            except BaseException as exc:
                # Every other broker write here says so when it fails; this one was the last silent
                # path left in a change whose whole subject is silent paths.
                logger.error(f"Could not record that a cache push is still owed after a failed reload: {exc}")
        # Only by the token this round minted: a lock another round took over is not deleted from under it.
        lease.release()


def _row_reason(error: Optional[str], refusal: Optional[str], notice: Optional[str]) -> str:
    """The `error` of a success row once a refusal and/or a notice are added to what it already says.

    A refusal is a deferral (the push is owed): it takes `JOB_DEFERRAL_PREFIX` and the row is rendered as Deferred. A notice alone takes `NOTICE_PREFIX` (nothing is owed, so
    it must not read as "waiting"). What the row already carries is kept in front, per kind, with `; ` between the pieces; a row with a deferral stays a deferral.
    """
    old_deferral = error[len(JOB_DEFERRAL_PREFIX) :] if error and error.startswith(JOB_DEFERRAL_PREFIX) else None
    old_notice = error[len(NOTICE_PREFIX) :] if error and error.startswith(NOTICE_PREFIX) else None
    deferrals = [text for text in (old_deferral, refusal) if text]
    notices = [text for text in (old_notice, notice) if text]
    return (JOB_DEFERRAL_PREFIX if deferrals else NOTICE_PREFIX) + "; ".join(deferrals + notices)


# What a failed row keeps of its own failure before the at-risk notice is formatted into the rest: its fixed sentence, cut to this many characters when it is longer.
FAILED_ROW_PRIMARY_MIN = 100


def _failed_row(error: str, refusal: str, notice: Optional[str]) -> str:
    """The `error` of a failed run that carries the at-risk notice: its refusal (the primary failure) or its exit-code reason, then, when another host of the same run could not have its older recovery
    copy invalidated (the notice names `OLDER_COPY_UNMARKED`), that warning, in at most `REFUSAL_MAX_LENGTH` characters in all. The same composer writes a full push row and a round row.

    Composed to fit, not cut afterwards: the room of the primary failure is reserved first (all of it up to `FAILED_ROW_PRIMARY_MIN` characters), the at-risk summary is then formatted into what
    remains with the `and N more` form (`instance_state.fitted_at_risk`), so its consequence sentence is always whole, and what the notice left over goes back to the primary failure, which is cut
    (`...`) only when it is longer. A row that fits as it is stays exactly `<head>. <notice>`. An ordinary notice (the older copy is certainly out of use) adds nothing to a failed run, as before.
    """
    head = refusal or error  # a mixed push can exit 2 with an at-risk notice and no refusal: the exit-code reason is then what the notice is appended to
    if not notice or OLDER_COPY_UNMARKED not in notice:
        return head
    if len(head) + 2 + len(notice) <= REFUSAL_MAX_LENGTH:
        return f"{head}. {notice}"
    fitted = fitted_at_risk(notice, REFUSAL_MAX_LENGTH - 2 - min(len(head), FAILED_ROW_PRIMARY_MIN))
    if fitted is None:
        # A plain line with no structure to format again (the instance_state builders always give one): the old rule, the refusal is the part that is cut, the line is kept whole.
        room = REFUSAL_MAX_LENGTH - len(notice) - 2
        return f"{head if len(head) <= room else cut_text(head, room) if room >= 24 else error}. {notice}"
    room = REFUSAL_MAX_LENGTH - 2 - len(fitted)
    return f"{head if len(head) <= room else cut_text(head, room)}. {fitted}"


def _host_key(host) -> str:
    """A hostname as `host_of` files it (the endpoint of an instance gives it in lower case and without the brackets of an IPv6 literal)."""
    return str(host).casefold().strip("[]")


def _round_hosts(apis) -> Optional[set]:
    """The hostnames of the instances the round was working on (`apis.apis`), or `None` when `apis` does not hold a list of them."""
    members = getattr(apis, "apis", None)
    if not isinstance(members, list):
        return None
    try:
        return {_host_key(host_of(api)) for api in members}
    except Exception:
        return None


def _host_list(value, known: Optional[set] = None) -> list:
    """The hostnames a worker-owned failure names, as a list of strings; anything that is not a list or a tuple names none.

    With `known` (`_round_hosts`), a host that is not one of the instances of the round is dropped.
    """
    hosts = [str(host) for host in value] if isinstance(value, (list, tuple)) else []
    return hosts if known is None else [host for host in hosts if _host_key(host) in known]


def _round_failure_line(exc, known_hosts: Optional[set] = None) -> str:
    """What the row says of a round that failed, in place of the message of the exception (which stays in the worker log).

    Only a failure type the worker defines chooses words, and it does so through a fixed reason code: a `RoundFailure` gives the sentence of its code in `ROUND_FAILURE_LINES`
    (a code outside that set, of any type, is not a choice: the safe fallback), the lease errors give one of three fixed sentences by class, and both name hosts only through a list,
    escaped and bounded (`host_names`), and only hosts of `known_hosts` (the instances of the round) when the caller holds that list. No string field of an exception (`row_line`, a
    message) travels to the row. Anything else is `instance_state.row_cause`: the type name and, for an `OSError`, its `errno` name.
    The class is recognised by `isinstance` against the classes of this module, never by name: a foreign class that shares a name and carries `code`, `hosts`, `put_back` or `stuck`
    gets the fallback. There is one class object per type in a worker child (`worker.tasks` is imported once and defines them), so `isinstance` has no false negative in production.
    """
    if isinstance(exc, RoundFailure):
        code = getattr(exc, "code", None)
        line = ROUND_FAILURE_LINES.get(code) if isinstance(code, str) else None
        if line is None:
            return row_cause(exc)
        hosts = _host_list(getattr(exc, "hosts", None), known_hosts)
        if code == ROUND_RELOAD_REFUSED and hosts:
            line += f"; the last accepted cache could not be put back on {host_names(hosts)}, its disk holds the cache the refused reload carried"
        return line
    if not isinstance(exc, ReloadLeaseError):
        return row_cause(exc)
    line = (
        "the reload lock was no longer this round's"
        if isinstance(exc, ReloadLeaseLost)
        else "the reload lock could not be verified" if isinstance(exc, ReloadLeaseUnverified) else "the reload lock could not be shown to be this round's"
    )
    put_back, stuck = getattr(exc, "put_back", None), getattr(exc, "stuck", None)
    if put_back is stuck is None:
        return line
    put_back, stuck = _host_list(put_back, known_hosts), _host_list(stuck, known_hosts)
    line += ". The cache already sent to the instances was never confirmed by a reload"
    if put_back:
        line += f"; the last accepted cache was put back on {host_names(put_back)}"
    if stuck:
        line += f"; it could not be put back on {host_names(stuck)}: their disk holds a cache no reload confirmed, they must not be restarted before the next confirmed push"
    return line


def _record_round_refusal(
    db, run: tuple, success: bool, error: Optional[str], refusal: Optional[str], job: str, run_id: str, logger, notice: Optional[str] = None, owed: bool = True
) -> None:
    """Write what a cache round said onto the run row of the job that asked for the round: the line it logged when it refused or failed, and its notice.

    The row stays a success: the job did its work. A refusal or a failure of the round leaves the push owed and retried, which is a deferral, so it takes the form the "Deferred" pill reads
    (`JOB_DEFERRAL_PREFIX`); a notice (a recovery copy that could not be updated) is not, and takes `NOTICE_PREFIX` (`_row_reason`). A reason the run already carries is kept in front of
    it. The row is found by the reference `add_job_run` handed out (id, job name and the stored timestamps), never as "the latest run of that job": a newer
    dispatch of the same job can have written its own row while the round ran. A run that failed keeps its own reason: it is already shown as a failure, and only the at-risk notice (a host whose older
    copy may still be put back, `OLDER_COPY_UNMARKED`) is appended to it, whole, the part that is cut being its own text (`_failed_row`).
    Best effort: a database that refuses costs the reason on the row, never the run.
    """
    if not success:
        # A run that failed keeps its own reason (it is shown as a failure) and a refusal of the round is no deferral for it. Only the notice of a host whose older copy may still be put back is
        # appended, whole, as `_failed_row` does for a full push: a job that exits 3 (changed material, the round follows) or any failed run that carried a debt would otherwise hide it.
        if not error or not notice or OLDER_COPY_UNMARKED not in notice or notice in error:
            return
        reason, success_row = _failed_row(error, "", notice), False
    else:
        success_row = True
        if error and not error.startswith((JOB_DEFERRAL_PREFIX, NOTICE_PREFIX)):
            return
        if refusal and not owed:
            # `deferred: ` promises a retry, and the broker never acknowledged the debt that would make one: say what failed, and that the retry is not confirmed.
            notice = "; ".join(
                filter(None, (notice, f"{refusal}. The cache delivery failed and its retry is not confirmed: the push could not be recorded as owed"))
            )
            refusal = None
        reason = _row_reason(error, refusal, notice)
    try:
        err = db.update_job_run_error(run, reason) if success_row else db.update_job_run_error(run, reason, success=False)
        if err:
            logger.warning(f"[{run_id}] Could not record the refusal of the cache push on the run of {job}: {err}")
    except Exception as exc:
        logger.warning(f"[{run_id}] Could not record the refusal of the cache push on the run of {job}: {exc}")


def _queue_recovery_push(job_data: dict, missing: list, client, logger) -> None:
    """Dispatch one more `push-configs` for the instances in `missing`, within `RECOVERY_PUSH_DELAYS`."""
    if not client.set(RECOVERY_PUSH_QUEUED_KEY, "1", nx=True, ex=RECOVERY_PUSH_DELAYS[-1] * 2):
        return
    attempt = int(client.incr(RECOVERY_PUSH_COUNT_KEY))
    limit = len(RECOVERY_PUSH_DELAYS)
    if attempt > limit:
        client.delete(RECOVERY_PUSH_QUEUED_KEY)
        if attempt == limit + 1:
            logger.error(
                f"{host_names(missing)} stays without a recovery copy: {limit} extra full pushes did not restore it. Until a push succeeds, a refused reload has nothing to put back there"
            )
        return
    delay = RECOVERY_PUSH_DELAYS[attempt - 1]
    run_id = str(uuid4())
    payload = {
        "name": "push-configs",
        "plugin_id": "jobs",
        "file": "push-configs.py",
        "path": PUSH_CONFIGS_PLUGIN_PATH,
        "async": True,
        "run_id": run_id,
        RECOVERY_PUSH_FLAG: True,
    }
    if job_data.get("env"):
        payload["env"] = job_data["env"]
    try:
        execute_job.apply_async(args=[payload], task_id=run_id, queue=queue_for("push-configs", is_async=True), countdown=delay)
    except BaseException:
        client.delete(RECOVERY_PUSH_QUEUED_KEY)  # nothing is on its way: the next publication asks again
        raise
    client.set(RECOVERY_WAITING_KEY, "1")
    logger.warning(f"{host_names(missing)} has no usable recovery copy: asking for a full push in {delay}s (request {attempt}/{limit})")


def _say_recovery_restored(client, logger) -> None:
    if client.delete(RECOVERY_WAITING_KEY):
        logger.info("The recovery copies are usable again on every reachable instance")


def _check_recovery_copies(job_data: dict, apis, broker_url: str, logger, succeeded: bool) -> None:
    """At the end of a run that published: ask for a full push when a served instance is left without a usable recovery copy. Best effort, never the run's result."""
    rows = getattr(apis, "bw_instances", None)
    if not isinstance(rows, list) or not rows:
        return
    try:
        try:
            # A publication in progress holds its records pending: its own run looks at them when it ends.
            with publication_lock(STATE_ROOT, timeout=0):
                missing = pending_hosts(STATE_ROOT, rows)
        except StateLockError:
            return
        client = _broker_client(broker_url)
        if not missing:
            _say_recovery_restored(client, logger)
            if succeeded and not job_data.get(RECOVERY_PUSH_FLAG):
                client.delete(RECOVERY_PUSH_COUNT_KEY)
        elif not _push_configs_in_flight(client, logger):
            # Otherwise a push is running, or a change is pending and its push is the scheduler's (it restores the copies when it succeeds).
            _queue_recovery_push(job_data, missing, client, logger)
    except Exception as exc:
        logger.warning(f"Could not ask for a full push to restore the recovery copies: {exc}")


def _start_recovery_push(job_data: dict, broker_url: str, logger) -> bool:
    """Whether the extra full push that was asked for should still run, now that its delay is over."""
    try:
        client = _broker_client(broker_url)
        client.delete(RECOVERY_PUSH_QUEUED_KEY)
        if _push_configs_in_flight(client, logger):
            logger.info("A configuration push is running or a change is pending: leaving the recovery copies to it")
            return False
        apis = _get_apis(logger)
        rows = getattr(apis, "bw_instances", None)
        if not rows:
            return False
        missing = pending_hosts(STATE_ROOT, rows)
        if not missing:
            _say_recovery_restored(client, logger)
            return False
        # A push that cannot reach one instance fails for all of them, and would take the usable copies of the others away.
        if not apis.send_to_apis("GET", "/ping")[0]:
            logger.warning("Not starting the full push for the recovery copies yet: an instance does not answer")
            _queue_recovery_push(job_data, missing, client, logger)
            return False
        return True
    except Exception as exc:
        logger.warning(f"Not starting the full push for the recovery copies: {exc}")
        return False


@app.task(
    bind=True,
    name="worker.execute_job",
    shadow_name=job_shadow_name,
    # Mirrors app.conf. The decorator wins over the app config, so leaving this at False would
    # have silently kept early-acking no matter what app.py says -- see the comment there for
    # why both halves are on.
    acks_late=True,
    track_started=True,
)
def execute_job(self, job_data: dict) -> dict:
    from logger import setup_logger  # type: ignore

    logger = setup_logger("WORKER")
    db = get_worker_db()

    name = job_data.get("name", "unknown")
    plugin = job_data.get("plugin_id", "unknown")
    run_id = job_data.get("run_id", "")
    broker_url = os.getenv("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
    start = datetime.now().astimezone()

    # Count this delivery before doing anything expensive. A job that OOM-kills its worker gets
    # requeued (reject_on_worker_lost), comes back here, and would loop forever otherwise; the
    # run is recorded as failed so the operator sees the job dying rather than silence.
    attempt = _delivery_attempt(self.request.id or run_id, broker_url, logger)

    # A delivery after the first means an earlier one started this dispatch and never acknowledged it (the worker died, `task_acks_late`): it may have written files the instances never got
    # (a certificate persisted before its delivery debt was recorded), and this run, which finds that work done, exits 0 and owes nothing by itself. The counter is written to the broker
    # BEFORE the job starts and survives the process, so it is the signal; Celery's own `redelivered` flag only backs it up when the counter could not be written. When this run
    # exits 0 (a failed one vouches for nothing on disk), one cache round follows: it sends the whole live cache, which carries what the dead run wrote. A first delivery costs nothing more than the counter it always wrote.
    redelivered = attempt > 1 or ((getattr(self.request, "delivery_info", None) or {}).get("redelivered") is True)

    # The work of this message is carried by another one: no job, no settings read and no run row (the newest row of a job is the one shown). Before the bound below, since a
    # job that is not run kills nothing. What the dead run wrote is left to the next cache push as a debt, which needs the broker alone.
    sendable = _handed_on(job_data, redelivered, broker_url, logger)
    if sendable is not None:
        logger.info(f"[{run_id}] Job {plugin}/{name} was already queued again from this step: not running it a second time")
        if redelivered and sendable:
            logger.info(
                f"[{run_id}] Job {plugin}/{name}: the next job run that reaches an instance sends the cache, which carries what the unfinished run wrote"
            )
            _mark_reload_owed(broker_url, logger)
        return {"duration_seconds": 0.0, "name": name, "needs_reload": False, "plugin": plugin, "return_code": 0, "run_id": run_id, "success": True}

    if attempt > MAX_DELIVERY_ATTEMPTS:
        logger.error(
            f"[{run_id}] Job {plugin}/{name} has been delivered {attempt} times "
            f"(limit {MAX_DELIVERY_ATTEMPTS}) -- it keeps killing its worker. Giving up on this dispatch."
        )
        if db:
            with suppress(Exception):
                db.add_job_run(
                    name,
                    False,
                    start,
                    datetime.now().astimezone(),
                    error=f"Abandoned after {attempt} deliveries (limit {MAX_DELIVERY_ATTEMPTS}) -- the job keeps killing its worker",
                )
        return {
            "duration_seconds": 0.0,
            "name": name,
            "needs_reload": False,
            "plugin": plugin,
            "return_code": 2,
            "run_id": run_id,
            "success": False,
            "abandoned_after_attempts": attempt,
        }

    if job_data.get(RECOVERY_PUSH_FLAG) and not _start_recovery_push(job_data, broker_url, logger):
        return {"duration_seconds": 0.0, "name": name, "needs_reload": False, "plugin": plugin, "return_code": 0, "run_id": run_id, "success": True}

    executor = JobExecutor(logger)

    logger.info(f"[{run_id}] Starting job {plugin}/{name}" + (f" (delivery {attempt})" if attempt > 1 else ""))

    saved_env = os.environ.copy()
    safe_env = saved_env.copy()
    for key in SENSITIVE_ENV_KEYS:
        safe_env.pop(key, None)

    # The one documented exception to the strip above -- see LEASE_JOBS.
    if name in LEASE_JOBS and saved_env.get("CELERY_BROKER_URL"):
        safe_env["CELERY_BROKER_URL"] = saved_env["CELERY_BROKER_URL"]

    ret = 2
    success = False
    # Why this run failed, in the operator's words rather than an exit code. Only this frame sees
    # all three sources (a non-zero SystemExit, an exception, the executor's own refusals), so it
    # is where the message is assembled for Jobs_runs.error.
    error: Optional[str] = None
    # The job did not run: nothing is sent or acknowledged on this dispatch, an owed push included.
    settings_unread = False
    # What the job deferred instead of doing, if anything -- drained in `finally` below, folded
    # into `error` (prefixed) only once we know the run is otherwise a success.
    deferral_reason: Optional[str] = None
    # Set when the job asked to be queued again and could not be.
    requeue_error: Optional[str] = None
    # The line a refused full push logged (`instance_state.note_refusal`): the reason of a failed run, in place of its exit code.
    refusal: Optional[str] = None
    # A line for a run that succeeded and could not keep a recovery copy (`instance_state.note_notice`): its own prefix, never a deferral.
    notice: Optional[str] = None

    # Whatever an earlier run of this process left in the two slots a job and a round hand their lines through is not this run's.
    take_refusal()
    take_notice()
    take_owed()

    forwarded_env = accepted_job_env(job_data.get("env"), logger, f"dispatch of {plugin}/{name}")

    try:
        replace_environment(safe_env)

        # Materialize the BunkerWeb settings from the shared DB so jobs that read
        # config via os.getenv() honor the user's configuration (USE_BLACKLIST,
        # AUTO_LETS_ENCRYPT, multisite per-service settings, ...) instead of
        # compiled defaults. The scheduler no longer runs jobs in-process, so it
        # can no longer provide this env — the worker must.
        try:
            # In one step: written one by one, the 90,000 variables of 200 services cost two minutes per job (`process_environment`).
            replace_environment(os.environ | _load_job_config_env(db, logger, global_only=plugin == "jobs" and name == "push-configs"))
        except Exception as exc:
            settings_unread = True
            error = f"Job not run: the configuration could not be read from the database ({row_kind(exc)})"
            logger.error(f"[{run_id}] Job {plugin}/{name} not run, the configuration could not be read from the database: {exc}")
        else:
            # Identity of THIS dispatch, stable across a redelivery (Celery keeps the task id). A
            # job that takes a distributed lease needs it: without an owner token it cannot tell a
            # lease held by another run from the one its own killed delivery left behind, and the
            # retry then skips itself. Set after the config overlay so a stored setting cannot
            # shadow it, and before the per-job env so an explicit override still wins.
            os.environ["BW_JOB_RUN_ID"] = self.request.id or run_id
            # Which deferral of this dispatch the job is on, so a job that gates itself on a
            # precondition can tell "not ready yet" from "not ready after N tries" and stop waiting.
            os.environ[JOB_REQUEUE_COUNT_ENV] = str(int(job_data.get("requeue_count") or 0))
            set_requeue_state(job_data.get("requeue_state"))

            # What the scheduler forwarded (`job_env`): its settings that jobs read here, in another container. Over the worker's own value, which
            # stays when nothing is forwarded. Nothing else is applied: the dispatch is not a way to set an arbitrary variable in a job.
            os.environ.update(forwarded_env)

            ret = executor.run(job_data)
            success = ret in SUCCESS_CODES
    except SystemExit as exc:
        # As Python: `sys.exit()` is a success without change, `sys.exit("text")` a failure. The text goes to the log only, never to the run row.
        if exc.code is None:
            ret = 0
        elif isinstance(exc.code, int):
            ret = exc.code
        else:
            logger.error(f"[{run_id}] Job {plugin}/{name} exited with: {exc.code}")
            ret = 2
        success = ret in SUCCESS_CODES
        if not success:
            error = f"Job exited with code {ret}" + (" (changed material, run failed)" if ret in CHANGED_CODES else "")
            logger.error(f"[{run_id}] Job {plugin}/{name} exited with code {ret}")
    except Exception as exc:
        # The row never carries the message of the exception (it can hold an absolute path or any text): the type name and `errno` name (`row_kind`: a job can raise any type, with any fields, so none is read). The log keeps it, and the traceback.
        error = f"Job crashed: {row_kind(exc)}"
        logger.error(f"[{run_id}] Job {plugin}/{name} crashed: {exc}")
        logger.error(f"[{run_id}] Job {plugin}/{name} crashed, traceback:\n{format_exc()}")
    finally:
        # First, before anything below that could itself raise (e.g. `_requeue_if_asked`'s
        # unguarded `int(job_data.get("requeue_count") or 0)`): a reason left by a job that then
        # crashed must not attach itself to a later, unrelated run in this same worker child, and
        # that guarantee only holds unconditionally if nothing between here and the drain can skip
        # it.
        deferral_reason = drain_deferral_reason()
        refusal = take_refusal()
        notice = take_notice()
        replace_environment(saved_env)
        # After the restore: the job ran without CELERY_BROKER_URL in its environment, and this
        # needs it back.
        _publish_deferred_acks(broker_url, logger)
        # Same reason as above -- re-dispatching needs the broker URL the job did not have. Drained
        # unconditionally so a request cannot leak into whatever runs next in this worker child.
        requeue_error = _requeue_if_asked(job_data, logger, broker_url, ret)

    # What the job itself answered: a refused re-queue fails the run, and changes nothing about what it wrote.
    job_ret = ret
    if requeue_error:
        success = False
        ret = 3 if ret in CHANGED_CODES else 2
        error = f"{error}; {requeue_error}" if error else requeue_error

    end = datetime.now().astimezone()
    duration = (end - start).total_seconds()

    # Resolved here rather than before the run: a job takes seconds to minutes, and an instance
    # that registers while it runs can carry this very push. Asking beforehand answered for a
    # fleet that no longer exists -- on a cold boot, one that did not exist yet. Guarded because it
    # now runs after the work: a raise here used to cost a dispatch that had done nothing, and would
    # now cost the run row and re-run a job that already ran.
    resolution_failed = False
    # Only a redelivered run that exits 0 owes the round: it found the work the dead run did already done. A run that failed did not vouch for what is on disk (`certbot-renew` and `certbot-new` exit 2
    # when they reject their own tree after a failed restore), so a round would send a tree the job itself refused to publish; it behaves as a first delivery with that code.
    redelivered_clean = redelivered and job_ret == 0
    try:
        apis = _get_apis(logger)
    except BaseException as exc:
        logger.error(f"[{run_id}] Could not resolve the BunkerWeb instances to reload: {exc}")
        apis = None
        resolution_failed = True

    if (ret in CHANGED_CODES or redelivered_clean) and not apis:
        # The job wrote its output and asked for it to be shipped, and there is nobody to ship it
        # to. Left silent (which it was), the cache stays on the worker, the instances keep serving
        # the previous configuration, and the run records as a plain success -- the operator has
        # nothing to grep for. Say it, record it as a deferral, and remember the push is owed so the
        # next run that does have an instance carries it.
        #
        # "Nobody to ship it to" and "the resolution itself broke" are different operator problems,
        # so they do not get the same words. Note how narrow the second one is: a database that
        # *refuses* never reaches it -- `_get_apis` logs it and returns None itself, so it is still
        # reported as no reachable instance. `resolution_failed` means `_get_apis` raised: a failed
        # `from API import API`, or an `ApiCaller()` that will not construct.
        said, recorded = (
            ("the BunkerWeb instances could not be resolved", "could not resolve any reachable instance")
            if resolution_failed
            else ("no BunkerWeb instance is reachable yet", "no reachable instance yet")
        )
        logger.warning(f"[{run_id}] Job {plugin}/{name} requested a reload but {said}; deferring its cache push to the next job that completes with one")
        _mark_reload_owed(broker_url, logger)
        deferral_reason = "; ".join(filter(None, (deferral_reason, f"{recorded} -- reload deferred")))

    # The executor returns a bare 2 for a job it could not even load or import; the reason it
    # logged is the only description of that failure there is.
    if not success and error is None:
        error = executor.last_error
        if not isinstance(error, str) or not error:
            # A failed row always has a reason: nothing safe is known here, so the row sends the operator to the log.
            error = JOB_FAILED_NO_REASON
    elif not success and (refusal or notice) and error.startswith("Job exited with code"):
        # A full push that refused to go ahead said why in its own words; a crash keeps its own message. A host of that push whose older copy may still be put back says so too: appended, never cut,
        # also when the push said no reason of its own (a mixed push exits 2 with the notice alone).
        error = _failed_row(error, refusal, notice)
    elif success and (deferral_reason or notice):
        # Not a failure: the flags are still raised on purpose, waiting for a precondition (e.g.
        # push-configs: every instance down). Prefixed so the UI can tell this apart from a plain
        # success (error is None) and from a real failure (success is False). A notice alone (a recovery
        # copy that was not kept, nothing owed) has a prefix of its own and is no deferral.
        error = _row_reason(None, deferral_reason, notice)

    # The reference of the row written just below (`add_job_run` fills it): the cache round further down runs after it, and a refusal of that round belongs on this very row.
    run_refs: list = []
    if db:
        try:
            err = db.add_job_run(name, success, start, end, error=error, run_id_out=run_refs)
            if err:
                logger.error(f"[{run_id}] Failed to record job run: {err}")
        except Exception as exc:
            logger.error(f"[{run_id}] Failed to record job run: {exc}")
    else:
        logger.warning(f"[{run_id}] Worker database is not initialized, skipping job run persistence")

    # Pushing the cache does not apply a change a TEMPLATE reads. The instances reload the
    # configuration the Scheduler rendered *before* this job ran, and that render does not mention
    # the material the job just wrote -- an inlined list, a certificate the template probes with
    # `is_file()`. Raising the plugin's config-changed flag is what makes the Scheduler render
    # again, ship that render and reload; the debounced push below still runs, and the two are
    # independent on purpose (the render is owed even when no instance is reachable to push to).
    #
    # Declared per job in `plugin.json` (`"regenerate": true`), so an external or PRO plugin gets
    # the same behaviour. 1.6 hardcoded the two core jobs it knew about in the scheduler and
    # silently gave every other one a cache push with no re-render.
    if ret in CHANGED_CODES and job_data.get("regenerate"):
        if db:
            try:
                err = db.checked_changes(["config"], plugins_changes=[plugin], value=True)
                if err:
                    logger.error(f"[{run_id}] Could not request a configuration re-render for plugin {plugin}: {err}")
                else:
                    logger.info(f"[{run_id}] Job {plugin}/{name} changed material a template reads; requested a configuration re-render")
            except Exception as exc:
                logger.error(f"[{run_id}] Could not request a configuration re-render for plugin {plugin}: {exc}")
        else:
            # Same failure the run-persistence branch above reports, but worth its own line: the
            # cache push will still happen and look like a success, while the render stays stale.
            logger.error(f"[{run_id}] Worker database is not initialized; the configuration re-render owed by {plugin}/{name} was not requested")

    # `or _reload_is_owed(...)`: the push ships the whole /var/cache/bunkerweb tree, so any run
    # with a reachable instance can settle what an earlier one could not deliver -- it does not have
    # to be a run that changed something itself.
    round_refusal: Optional[str] = None
    round_notice: Optional[str] = None
    # Whether the broker holds the debt of the push this round failed to make (`note_owed`): without it the row must not promise a retry.
    round_owed = False
    published = name == "push-configs" and not settings_unread
    if apis and not settings_unread and (ret in CHANGED_CODES or redelivered_clean or _reload_is_owed(broker_url, logger)):
        published = True
        try:
            logger.info(
                f"[{run_id}] Job {plugin}/{name} requested reload"
                if ret in CHANGED_CODES
                else (
                    f"[{run_id}] Job {plugin}/{name} was redelivered after an unfinished run: sending the cache, which carries what that run wrote"
                    if redelivered_clean
                    else f"[{run_id}] Carrying a cache push an earlier job could not deliver"
                )
            )
            with _forwarded_environment(forwarded_env):
                _request_reload_debounced(apis, broker_url, logger)
        except Exception as exc:
            logger.error(f"[{run_id}] Cache/reload failed: {exc}")
            # The push is owed and retried: said on the row of the job that asked for it, as the refusal of a round is.
            # A failure after the round started is the last word of the round: it replaces a refusal the round noted earlier (a slot keeps the first line of a run, so this one takes it first).
            take_refusal()
            note_refusal(f"Cache/reload failed: {_round_failure_line(exc, _round_hosts(apis))}")
        finally:
            # Taken whatever the round did, so a line never reaches a later run.
            round_refusal = take_refusal()
            round_notice = take_notice()
            round_owed = take_owed()
            # Written here, not after the block: an exit that is no `Exception` (the round interrupted) still leaves the notice of a host at risk on the row.
            if (round_refusal or round_notice) and db and run_refs:
                _record_round_refusal(db, run_refs[0], success, error, round_refusal, f"{plugin}/{name}", run_id, logger, round_notice, round_owed)

    if published:
        _check_recovery_copies(job_data, apis, broker_url, logger, success and not round_refusal)

    logger.info(f"[{run_id}] Job {plugin}/{name} completed with code {ret} in {duration:.1f}s")

    return {
        "duration_seconds": duration,
        "name": name,
        "needs_reload": ret in CHANGED_CODES,
        "plugin": plugin,
        "return_code": ret,
        "run_id": run_id,
        "success": success,
    }
