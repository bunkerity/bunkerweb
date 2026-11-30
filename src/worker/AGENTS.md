# AGENTS.md

Agent guide for the BunkerWeb Celery job executor in `src/worker/`. This is the canonical guide for this directory; `CLAUDE.md` here is a pointer to it.

## Read First

- Root: [quick guide](../../AGENTS.md#fast-start) and [architecture](../../ARCHITECTURE.md#architecture)
- Scheduler guide: [../scheduler/AGENTS.md](../scheduler/AGENTS.md) — the dispatch side
- Shared code: [../common/AGENTS.md](../common/AGENTS.md)

## What This Is

The Worker executes plugin jobs. It replaces the in-process execution that used to live in `JobScheduler`: the Scheduler dispatches through the API, and every plugin job (blocklist downloads, certbot, backups, anti-bot refreshes) runs in a worker process consuming Celery queues on a Redis/Valkey broker. It runs independently of the Scheduler, shares the database for state, and broadcasts cache + reload requests to the instances when a job asks for a reload.

## Critical Rules

- The Worker executes; the Scheduler/API dispatches. Keep that separation.
- A Redis or Valkey broker is required. `CELERY_BROKER_URL` defaults to `redis://127.0.0.1:6379/0` — a literal IPv4 on purpose, because `localhost` is ambiguous on dual-stack hosts.
- Queue routing has **one** source of truth: `HEAVY_JOBS` and `queue_for()` in `src/common/utils/job_queues.py`, imported by both `app.py` and `src/api/app/routers/jobs.py`. Do not reintroduce a local copy.
- Job loading stays sandboxed under the core, external and pro plugin roots.
- Return codes are a protocol: `0` success, `1` success plus debounced reload, `3` failure that changed material (recorded failed, still published), anything else failure.
- The per-job environment must keep stripping the sensitive keys.

## Files

- `app.py` — Celery app: broker URL, the `default`/`heavy` queues, time limits, prefork tuning, `task_routes` wired to the shared `queue_for`, and the `worker_process_init` / `worker_process_shutdown` lifecycle hooks.
- `tasks.py` — the single task `worker.execute_job`: snapshots `os.environ`, strips `SENSITIVE_ENV_KEYS`, overlays `job_data["env"]`, runs the job through `JobExecutor`, persists every run via `db.add_job_run`, and triggers the debounced cache+reload broadcast when the job returns `1` — or when an earlier push is still owed (`bw:reload_owed`), which lets a run that changed nothing carry it.
- `executor.py` — `JobExecutor`: sandboxed dynamic loader. Resolves the job file, refuses anything outside `ALLOWED_ROOTS`, imports it under a hashed module name, restores `sys.path` afterwards.
- `entrypoint.sh` — writes the `INTEGRATION` file, waits for the database, then supervises separate Celery prefork workers for `default` and `heavy`, forwarding shutdown and failing if either master exits.
- `Dockerfile` — multi-stage **Debian-slim**, not Alpine: the certbot-dns-multi Go/CGO bridge cannot load on musl. Runs as UID/GID `101`, the same ids as the scheduler, API and UI images, so a SQLite stack can share one `/data` volume.
- `healthcheck-worker.sh` — `celery inspect ping --destination worker@<hostname>`, grepped for `pong`.

## Architecture

### Queues

Two queues: `default` for fast maintenance jobs, `heavy` for long or resource-intensive ones (certbot, backups, plugin/blocklist downloads, `push-configs`). `route_job` asks the shared `queue_for(job_data["name"])`. Separate processes consume `default` (two slots) and `heavy` (one slot); `WORKER_QUEUES` and `WORKER_HEAVY_QUEUES` override their queues, and an explicitly empty `WORKER_HEAVY_QUEUES` disables the second process.

### Celery knobs that carry a reason

Everything is set in `app.py`; these are the ones you must not change casually:

| Setting                                       | Value   | Why                                                                                 |
| --------------------------------------------- | ------- | ----------------------------------------------------------------------------------- |
| `task_acks_late`                              | `True`  | Ack after execution, so a killed job is redelivered instead of lost                 |
| `task_reject_on_worker_lost`                  | `True`  | A signal-killed prefork child requeues instead of being acked                       |
| `broker_transport_options.visibility_timeout` | `7200`  | Must cover a full task **plus** its reserved queue wait, not just `task_time_limit` |
| `worker_max_tasks_per_child`                  | `1`     | Recycles the child after every job — leaks are safe, cold start is paid every time  |
| `result_backend`                              | `None`  | Task return values are not retrievable; durable evidence goes to the DB or the log  |
| `worker_hijack_root_logger`                   | `False` | Preserves the BunkerWeb logger configuration                                        |
| `worker_redirect_stdouts`                     | `False` | Load-bearing — see Runtime Gotchas                                                  |

Hard and soft time limits are `task_time_limit` / `task_soft_time_limit`; concurrency, memory ceiling and prefetch are tuned alongside them.

### Return codes

`execute_job` maps what `JobExecutor.run` returns (or a `SystemExit` code):

- `0` — success, no reload
- `1` — success, request a debounced reload of every instance
- `3` — **failure that changed material**: recorded as a failed run (`Job exited with code 3 (changed material, run failed)`), but published like a `1` — cache push, reload, `regenerate` flag, deferral when no instance is reachable. Only `certbot-renew` exits it (one lineage rotated while another failed); external and PRO jobs exiting `3` publish too
- anything else, including unhandled exceptions — failure, nothing is published

In `tasks.py` these are `SUCCESS_CODES = (0, 1)` (what makes a run a success) and `CHANGED_CODES = (1, 3)` (what publishes); every publish branch keys on `CHANGED_CODES`.

**`JobExecutor.run` itself only ever returns `0` or `2`** (path outside `ALLOWED_ROOTS`, missing file, or any exception during load/execution). The `1` path is reachable **only** when the job script raises `SystemExit(1)` — i.e. calls `sys.exit(1)`. That is the convention every job in `src/common/core/*/jobs/` follows. A plain `return 1` from the job module does nothing: module return values are discarded and reported as `0`.

Every run is persisted with `db.add_job_run(name, success, start, end, error=...)`. `error` is the
failure message and is `None` on success — a non-zero `SystemExit`, an exception, or the message
`JobExecutor` kept in `last_error` when it returned `2` without ever reaching the job.

### Reload broadcast

On `ret in CHANGED_CODES`, and on any run that finds a push still owed in `bw:reload_owed`, `_request_reload_debounced` takes a Redis SETNX lock (`bw:reload_pending`, TTL `RELOAD_LOCK_TTL`) that holds a token (`ReloadLease`): a thread renews it every `RELOAD_LOCK_RENEW_EVERY` (100 s), it is released by token only, and a round that cannot show it is still its own stops and leaves the push owed: `ReloadLease.verify()` passes only on the broker's positive answer that the key holds its token (`ReloadLeaseLost` when the broker says it is not, and it stays lost; `ReloadLeaseUnverified` when the broker errors or answers oddly, because unknown is not "still mine"; the heartbeat `extend()` alone retries a broker it cannot reach, the TTL being three beats). It is checked after each blocking wait and immediately before each send to an instance: after the wait for the cache publication lock and before the cache send, before `/reload`, before each put-back (which is made anyway, with a warning, when the check fails: a recovery write fenced by the publication lock, and leaving the refused cache on the disk is the unsafe side), before the late-confirmation wait (not asked on a failed check, so the instance counts as not confirmed), and before another round. A lease lost after the cache was sent requests no reload: while the round still holds the publication lock it puts the last accepted cache back (`_stand_down_after_send`) and raises the same exception class naming what it put back and what it could not ("their disk holds a cache no reload confirmed, they must not be restarted before the next confirmed push"); the push stays owed. Under it the holder runs `send_files("/var/cache/bunkerweb", "/cache")` to every instance and `POST /reload?test=<yes|no>` (`no` only when `DISABLE_CONFIGURATION_TESTING=yes`). A job that loses the lock sets `bw:reload_dirty` and returns; the holder re-reads that flag after each reload and goes round again, up to `MAX_RELOAD_ROUNDS`, then releases the lock by its token. **The push is inside the loop** because `send_files` tars the tree as it stands — a job that wrote its cache after the holder's tar needs another push, not just another reload.

The lease check before a cache push goes through `send_files(..., before_send=lease.verify)`, because the archive is built inside `send_files` and a check at the call site cannot be the last thing before the bytes leave. A refused pre-send check does not count as an attempted push: nothing reached an instance, so no put-back runs and the reload debt stays. The known limit is that the check covers the start of the fan-out. Queued uploads and 503 retries can begin later, so the lease TTL is not a hard bound at dispatch time. The worker rechecks before the reload.

`_get_apis` resolves targets in two tiers: the database first (`db.get_instances()`, dropping hosts marked `down`), then `BUNKERWEB_INSTANCES` as a fallback. It runs **after** the job, so an instance that registers while the job is running still carries that job's push. If both tiers are empty it returns `None`, and a job that asked for a reload logs a warning naming it, records `deferred: no reachable instance yet` on its run, and leaves `bw:reload_owed` set in the broker — the next job that finishes with a reachable instance carries the push, since one push ships the whole cache tree. A push that fails or that gives up after `MAX_RELOAD_ROUNDS` leaves the same marker. It is retried on every job at first and then only every `RELOAD_OWED_SLOW_RETRY_EVERY` consultations, with an error saying an operator is needed: a push that keeps failing must not re-ship the whole tree twice a minute forever. The marker is kept until a push settles it, and settling is a compare-and-delete on the token it carries — a debt raised while a push was in flight is not erased by that push, which cannot have carried it.

### Environment isolation

Around each job: snapshot `os.environ`, copy it, pop `SENSITIVE_ENV_KEYS` (`CELERY_BROKER_URL`, `JOBS_HMAC_SECRET`), clear and repopulate `os.environ`, overlay `job_data["env"]`, run, and restore the snapshot in `finally`. This keeps broker credentials and the HMAC secret out of any subprocess a job spawns. `LEASE_JOBS` re-injects the broker URL for the named jobs that genuinely need it.

### Database lifecycle

`worker_process_init` runs once per prefork child: defaults the DB pool settings, and if `DATABASE_URI` is set imports the shared `Database` and assigns the module-global `_worker_db`. Without it, jobs still run and persistence is skipped with a warning. `worker_process_shutdown` closes it; `tasks.execute_job` fetches it through `get_worker_db()`.

### Sandboxed loading

`JobExecutor.run` only loads modules resolving under `ALLOWED_ROOTS` (`/usr/share/bunkerweb/core`, `/etc/bunkerweb/plugins`, `/etc/bunkerweb/pro/plugins`), checked with `Path.relative_to`. Anything outside, missing or unloadable returns `2`. The module is loaded as `bw_job_<name>_<md5[:8]>` so two plugins can share a job filename; the job folder and its parent are prepended to `sys.path` for the duration and removed in `finally`.

## Build and Run

```bash
docker build -f src/worker/Dockerfile -t bunkerweb-worker:dev .   # context must be the repo root
pip install --require-hashes -r src/worker/requirements.txt        # local IDE support

docker compose -f misc/dev/docker-compose.ui.api.yml up -d
docker compose -f misc/dev/docker-compose.ui.api.yml up -d --force-recreate bw-worker
```

The dev compose does **not** volume-mount the worker source — rebuild and recreate to pick up code changes. A compose stack without `bw-jobs-broker` and `bw-worker` cannot run jobs at all. In the all-in-one image supervisord launches the worker, gated by `SERVICE_WORKER=yes`.

certbot and certbot-dns-multi are direct dependencies here because the worker runs the Let's Encrypt jobs; that is also why the image is Debian-slim.

## Runtime Gotchas

- **Delivery is at-least-once, so every job may be re-run from the start.** `task_acks_late` + `task_reject_on_worker_lost` mean a job whose worker dies mid-run is redelivered rather than lost. The two flags cover different halves: `acks_late` alone catches the whole container dying; only `reject_on_worker_lost` catches a single prefork child killed by a signal, which Celery otherwise acks deliberately to stop a segfaulting task looping forever.
  - Because that removes Celery's loop protection, `tasks.py` supplies its own: `_delivery_attempt()` counts deliveries per task id in the broker and, past `WORKER_MAX_DELIVERY_ATTEMPTS` (default 3), drops the job and records a **failed** run. It fails **open** — an unreachable broker runs the job rather than blocking it. **Do not enable one flag without the other, and do not remove the counter.**
  - Never build a Redis client here without timeouts. `redis-py` defaults to `socket_timeout=None`, and a black-holed broker would hang a job until `task_time_limit`, whose kill **acks** the message — re-creating the silent loss this exists to prevent. Use `_broker_client()`.
  - **Recovery latency differs by failure mode.** A killed _child_ requeues immediately; a killed _container_ is only redelivered when the visibility timeout expires, measured from **delivery**, not from the crash. Restarting the worker does not accelerate it.
- **Not every job is safe to re-run.** The jobs were audited against "killed at an arbitrary instruction, then re-run from the start"; most are safe by construction (atomic writes via `Job._write_atomic`, DB upserts, expiry checks that short-circuit a second run). Known-unsafe remainder: `certbot-new` persists the issued certificate only at the very end and a re-run re-extracts the pre-issuance blob, so certbot re-orders the same SAN set and spends a Let's Encrypt duplicate slot; `certbot-renew`, `bunkernet-send`, `bunkernet-register` and `anonymous-report` can duplicate an external effect rather than corrupt state. **Read this before adding a job**: the safe ones are safe because they write atomically and commit their marker **last**, not by accident.
- **The debounce guards the reload, never the cache push.** It used to `return` before `send_files`, so every job finishing within the window had its output dropped — at boot a dozen jobs land inside a few seconds, and a freshly downloaded blocklist or certificate never reached the instances while the run was recorded a success. The loser now sets `bw:reload_dirty` and the holder pushes and reloads again. **Do not "simplify" the loser back into an early return**, and do not move the push out of the loop.
- **The deferred-acknowledgement set and `bw:reload_owed` are broker-global; `/var/cache/bunkerweb` is per-container.** A job that writes material and exits `1` leaves its acknowledgement in `bw:reload_pending_acks` (via `jobs.defer_change_acknowledgement`, published by `_publish_deferred_acks` — the job cannot reach the broker itself). The reload holder claims that set and clears the flags after **its own** push. With one worker that is exact; with replicas, worker B can acknowledge material that only exists on worker A's disk — the flag goes down, the instances never got the files, and nothing re-dispatches. `bw:reload_owed` has the same asymmetry: worker B settles A's debt by pushing **its own** tree and then clears the marker. Give the workers a shared cache volume, or make the ack carry the writing worker's identity, before scaling past one.
- **Change flags are cleared by the run that pushed, not by the dispatch.** `acknowledge_changes` is a compare-and-set against each change's watermark, so a push that is abandoned or delayed leaves the flags set and gets re-dispatched.
- **`push-configs` holds a lease keyed by its own dispatch id** (the worker exports the Celery task id as `BW_JOB_RUN_ID`), so a redelivery reclaims the lease its own kill orphaned instead of reading it as "another run is in flight", exiting 0 and being recorded a **success** while instances keep serving the old config.
- **With no registered instance and `BUNKERWEB_INSTANCES=""` there is nothing to push to**, which is a supported standalone/diagnostic mode — but it is no longer silent: each job returning `1` logs a warning, its run shows a **Deferred** pill in the web UI instead of a plain success, and the owed push waits in `bw:reload_owed`. If jobs return `1` and nothing reaches an instance, check that first.
- **The worker keeps a recovery copy of what each instance last accepted** (`src/common/utils/instance_state.py`, `STATE_ROOT` = `/var/lib/bunkerweb/accepted`, which is `/data/lib/accepted` on the worker volume; one 0700 directory per instance, manifest written last). `push-configs` rebuilds it from the capture it sent once that instance's reload is confirmed, and puts it back when the reload is refused or a push fails part way. A job-driven cache push (`_request_reload_debounced`) keeps it in step too, deciding per instance from that instance's own answer: a reload confirmed late (`reload_confirmation.hosts_confirmed_late`, the readiness check `push-configs` shares through `src/common/utils/reload_confirmation.py`) counts and promotes the cache it sent; an instance that did not take the reload (refused, never answered, not ready in time, or the send failed) has the last accepted cache sent back to it with no reload, so a restart loads it, and the round still raises. Whether an instance reads the very directory the jobs write (all-in-one, Linux) is decided BEFORE a put-back, from its address and without writing anything (`_shares_cache_directory`: resolve the name and `bind` each address, which only a local address allows). The test is three-valued and only `EADDRNOTAVAIL` from `bind` proves an address remote: a successful bind, any other error (no socket to be had, a denied bind, `EADDRINUSE`, an address family the host lacks), a name that does not resolve, or a name that does not resolve within `LOCALITY_LOOKUP_TIMEOUT` (3 s) all mean "cannot tell", which is treated as shared. The lookup runs on a daemon thread, one pending lookup per name and at most `MAX_PENDING_LOOKUPS` (4) at once, and is decided once per round (after one timeout the other names are not looked up). An instance that shares, or whose locality is unknown, is never sent the older cache, which would replace the worker's live one; it keeps the refused cache until the next push, reported by name (`reads this worker's own cache directory, or this worker cannot tell that it does not`). A remote instance that mounts the worker's cache volume is not detectable this way. `.capture-cache-*` directories under the state root live for one round only and are protected from the sweep by their own `flock` (`.alive`). Both writers of the state (`push-configs` and the round) take `instance_state.publication_lock`, a `flock` on `accepted.publish` beside the root (600 s bound), for a whole publication (send, reload, record): a full push and a round never interleave, because the reload token is random and local to the instance, so two writers' confirmations cannot be ordered afterwards. A round that cannot get it sends nothing and leaves the push owed; `push-configs` exits 2 before sending anything. Lock order everywhere: publication lock, then the cache publication lock, then `instance_state.state_lock`, a `flock` on `accepted.lock` beside the root taken for one short step at a time (30 s bound; on a timeout nothing is promoted and the state is marked stale, `<key>.stale`, so a later restore never puts an older state back, and the sweep and purge of a full push skip the marker). A swap that stopped between its two renames leaves `<key>.old`, which the next full push's sweep puts back. An exception during a `push-configs` publication rolls the instances back too. An instance with no copy (first install, lost volume, first run after an upgrade) is pushed anyway with the warning `This worker holds no recovery copy of <host>`; if its reload is refused there is nothing to put back and the run fails by name. The copies hold private keys: keep the volume across recreations and never log or export their content. In the stock images they live on the worker's `/data` volume, so they survive a worker recreate and are lost with `down -v` (the next push then warns that this worker holds no recovery copy). In the all-in-one image the co-located instance reads the worker's own cache directory, so a refused job-driven reload cannot put the cache back: the refused cache stays on its disk until the next push.
- **A symlink where the worker keeps its state or its live cache is refused, never followed.** `instance_state.check_state_root` raises `StateRootError` when `/var/lib/bunkerweb/accepted` or `accepted/instances` is a link, before any sweep or write. A full push then exits 2 with `Not pushing: ...` and sends nothing; a job-driven round logs `Not pushing the cache: ...` and records the push as owed. `_purge_retired_caches` in `push-configs.py` raises `instance_state.CacheLinkError` when the live-cache `jobs` or `misc` plugin directory is a link, and the full push ends before any instance is contacted with the same kind of line (`Not pushing: ... Nothing was sent`, exit 2, no traceback). The line of each full-push refusal is also handed to `execute_job` (`instance_state.note_refusal`/`take_refusal`) and stored as the `error` of the failed run in place of `Job exited with code 2`; the job-driven round's refusal (`Not pushing the cache:` for a linked state root, `Another publication still owns the instances` for a held publication lock) is handed to `execute_job` the same way after the round and written onto the row of the job that asked for it, found by the reference `add_job_run(..., run_id_out=...)` returned (id, job name, stored start and end dates, read back from the database inside the insert transaction and handed out only once the commit succeeded) and updated through `update_job_run_error`, which matches all four and a success row (never "the latest run of that job", and never the id alone: SQLite hands a deleted id to the next row, and run history is deleted while a round waits): the row stays a success and its reason is `deferred: <line>`, which the web UI shows as a Deferred pill. A full push whose reload failed stores one line with the hostnames (`instance_state.reload_refusal_line`): "the new configuration was not kept" only for the hosts whose last accepted files were put back and reloaded, and for the others that the put-back could not be made and their files may still be the ones just pushed, without the text NGINX answered (that is in the failover banner). A later successful push does not clear a refusal pill: only the two `no reachable instance yet` reasons are cleared. `/var/lib/bunkerweb` and `/var/cache/bunkerweb` themselves are links to `/data` in the images and stay trusted. A restore (`_restore_accepted_files`, `_put_back_accepted_cache`) opens the state once (`open_state(..., pin=True)`: every name below the trusted parent `O_DIRECTORY | O_NOFOLLOW`) and sends what it checked through those descriptors (`send_files(archive=...)`), never a path resolved again, so a swap of the state directory, of a kind, or of anything below it after the check changes nothing that is sent; a link that leaves its kind or a socket met in the walk is not sent, named once, and the restore is incomplete. What stays open: a writer with the worker's uid can still change the CONTENT of a file of the checked tree while it is read, and a writer that owns the state before the check is the state.
- **Job code edits require restarting `bw-worker`, not `bw-scheduler`.** Dynamic job module loading lives here now; the Scheduler caches nothing.
- **`worker_redirect_stdouts=False` is load-bearing, not cosmetic.** Celery's default hands every child a `LoggingProxy` for `sys.stdout`/`sys.stderr` that drops writes coming from a logging handler. `logger.py` binds its `StreamHandler` to `sys.stderr`, so with the redirect on, **every line a job or `tasks.py` logs inside the child is discarded** — the container log keeps Celery's own task lines and subprocess output, which reads like a healthy worker while job failures are invisible. Pinned by `tests/unit/worker/test_delivery_guarantees.py`.
- **Job names are globally unique across plugins**, and heavy-queue routing is by name only — an external plugin reusing a heavy job's name inherits the `heavy` queue.
- **The healthcheck pings `worker@<HOSTNAME>`.** Overriding `WORKER_HOSTNAME` to something that does not match `worker@$(hostname)` reports unhealthy on a perfectly good worker.

## Environment

| Variable                                            | Default                    | Purpose                                                                                                    |
| --------------------------------------------------- | -------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `CELERY_BROKER_URL`                                 | `redis://127.0.0.1:6379/0` | Broker URL, and the reload debounce lock. Sensitive: stripped from the per-job env except for `LEASE_JOBS` |
| `BUNKERWEB_INSTANCES`                               | (empty)                    | Space-separated hostnames, each becoming `http://<host>:5000`. Empty → no reload broadcast                 |
| `JOBS_HMAC_SECRET`                                  | (empty)                    | Sensitive — stripped from the per-job env                                                                  |
| `WORKER_CONCURRENCY`                                | `2`                        | `celery worker --concurrency`                                                                              |
| `WORKER_MAX_MEMORY_KB`                              | `300000`                   | `--max-memory-per-child` (KB)                                                                              |
| `WORKER_QUEUES`                                     | `default`                  | `-Q` argument                                                                                              |
| `WORKER_HOSTNAME`                                   | `worker@%h`                | `--hostname` argument                                                                                      |
| `WORKER_HEAVY_QUEUES`                               | `heavy`                    | Second process queues; explicitly empty disables it                                                        |
| `WORKER_HEAVY_CONCURRENCY`                          | `1`                        | Second process execution slots                                                                             |
| `WORKER_HEAVY_MAX_MEMORY_KB`                        | `WORKER_MAX_MEMORY_KB`     | Second process per-child memory threshold                                                                  |
| `WORKER_HEAVY_HOSTNAME`                             | `worker-heavy@%h`          | Second process hostname                                                                                    |
| `WORKER_MAX_DELIVERY_ATTEMPTS`                      | `3`                        | Redelivery ceiling before the job is dropped and recorded failed                                           |
| `DATABASE_URI`                                      | (empty)                    | Without it, job-run persistence is skipped                                                                 |
| `DATABASE_POOL_SIZE` / `DATABASE_POOL_MAX_OVERFLOW` | `5`                        | Defaulted at child init if unset                                                                           |
| `DISABLE_CONFIGURATION_TESTING`                     | `no`                       | `yes` makes the reload broadcast use `?test=no`                                                            |
| `LOG_LEVEL`                                         | `notice`                   | Mapped by `celery-loglevel.sh` from NGINX's vocabulary, then passed to `celery worker --loglevel`          |
| `LOG_SYSLOG_TAG`                                    | `bw-worker`                | Exported by `entrypoint.sh`                                                                                |
| `SWARM_MODE` / `KUBERNETES_MODE` / `AUTOCONF_MODE`  | `no`                       | Selects the value written to `/usr/share/bunkerweb/INTEGRATION`                                            |
