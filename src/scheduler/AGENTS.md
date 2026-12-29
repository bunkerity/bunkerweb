# AGENTS.md

Agent guide for the BunkerWeb Scheduler in `src/scheduler/`. This is the canonical guide for this directory; `CLAUDE.md` here is a pointer to it.

## Read First

- Root: [quick guide](../../AGENTS.md#fast-start) and [architecture](../../ARCHITECTURE.md#architecture)
- Worker guide: [../worker/AGENTS.md](../worker/AGENTS.md) — where jobs actually run
- Shared code: [../common/AGENTS.md](../common/AGENTS.md)

## What This Component Does

The Scheduler is the central orchestrator — the "brain":

1. Saves configuration to the database on startup and on `SIGHUP`.
2. Schedules plugin jobs on `once` / `minute` / `hour` / `day` / `week` cadences and **dispatches** them through the API to Celery workers — execution happens in `src/worker/`.
3. Writes custom configs and external/PRO plugins from the database to its own disk, and imports the ones added by hand. A written custom config always ends with a newline the stored content may lack: tell drift with `holds_config`, and count a file as written only with `is_projected`.
4. Monitors instance health and dispatches `push-configs` to instances that come back.
5. Polls the database for changes through the API and triggers the matching work.

It does not render NGINX configs, send anything to the instances or handle failover: the `push-configs` job and the worker do.

## Critical Rules

- Scheduler orchestrates and dispatches; workers execute. `JobScheduler` must never import or run a job module.
- The scheduler saves the settings through `gen/save_config.py`, a subprocess with a restricted environment. Rendering (`gen/main.py`) is run by `push-configs` in the worker. Do not bypass validation or templating.
- Change detection is driven by DB metadata flags in `main.py`.
- Worker-driven reloads live in `src/worker/tasks.py`, not here.
- Runtime assumes the container filesystem layout under `/usr/share/bunkerweb/` and `/var/tmp/bunkerweb/`.

## Files

- `main.py` — entry point: main event loop, signal handlers, config saver, custom-config and plugin files, healthchecks, change-detection polling.
- `JobScheduler.py` — thin `JobScheduler` class. Standalone (it does **not** inherit `ApiCaller`; an `api_client` is injected). Discovers jobs from `plugin.json`, validates them, drives the `schedule` library and dispatches.
- `api_client.py` — the injected client.
- `entrypoint.sh` — runs Alembic migrations, detects the integration mode, launches `main.py`.
- `Dockerfile` — multi-stage; certbot and `maxminddb` arrive transitively through the shared `gen`/`db` requirements, not from `requirements.in`.

## Architecture

### Main loop

```
Startup -> wait for API -> save_config -> wait for DB init -> scan custom configs and plugins
        -> dispatch download jobs -> dispatch once-jobs (push-configs included) -> poll loop:
             sleep -> run_pending (healthcheck, due jobs) -> read DB metadata
             -> on change: write custom configs / plugins, refresh settings, dispatch jobs and push-configs
```

### Global state in `main.py`

- `SCHEDULER` (`JobScheduler`): holds the injected API client, the base environment snapshot and the discovered job set — no DB connection, no instance list.
- `APPLYING_CHANGES` (Event): set while a change is applied; `SIGTERM` waits for it and the healthcheck skips its pass.
- `SCHEDULER_LOCK` (Lock): defined here, passed into `JobScheduler`; serializes `run_single` dispatch and guards the mutable state `main.py` still owns.
- `SCHEDULER_TASKS_EXECUTOR` (ThreadPoolExecutor): parallel plugin scans and plugin writes at start-up.
- Flags: `FIRST_START`, `CONFIG_NEED_GENERATION`, `RUN_JOBS_ONCE`, `NEED_RELOAD`, `PLUGINS_NEED_GENERATION`, …

### JobScheduler internals

- **Discovery**: globs `plugin.json` from core, external and pro plugins (`__get_jobs`), then validates `name`, `file`, `every`, `reload` and `async` against pre-compiled regexes and the allowed `every` set (`__validate_jobs`).
- **Dispatch**: builds a payload (`_build_dispatch_item`) and calls `api_client.dispatch_jobs(...)`. Execution is `src/worker/tasks.py::execute_job` + `src/worker/executor.py::JobExecutor.run`.
- **Schedule management**: `setup()` registers periodic jobs with the `schedule` library; the callback is `_dispatch_scheduled_job`. `run_pending()` dispatches due jobs, `run_once()` dispatches all `once` jobs, `run_single(name)` dispatches one under the injected lock. A periodic dispatch that fails is retried after 1, 5 and 15 minutes (not for `minute` jobs) as extra `schedule` entries tagged `retry:<name>`.
- **Environment**: the `env` setter resets `os.environ` from the snapshot taken at `__init__` and overlays the given dict — global, across all threads.
- **`reload(env, changed_plugins=…, ignore_plugins=…)`**: resets the environment, re-discovers jobs, clears `schedule` state, dispatches once-jobs, re-schedules periodic ones.
- **Reload requests**: `request_reload(test=True)` calls `api_client.reload_instances(...)`. The reload a job triggers by calling `sys.exit(1)` is debounced inside the worker; the scheduler is not in that path.
- **Return codes and queue routing live in the worker.** For reference: `0` = success without reload, `1` = success plus debounced reload, anything else = failure; heavy jobs are routed by `HEAVY_JOBS`/`queue_for` in `src/common/utils/job_queues.py`, and Celery enforces `task_soft_time_limit`/`task_time_limit`.

### Signals

- `SIGTERM`/`SIGINT`: waits up to 30s for `APPLYING_CHANGES` to clear, then shuts down cleanly.
- `SIGHUP`: runs `save_config.py` to persist `/etc/bunkerweb/variables.env` to the database (used by the Linux integration; skipped when the file does not exist, as in the images), then the next tick rescans the custom configs folder.

### Healthchecks

- Every `HEALTHCHECK_INTERVAL` seconds (default 30), `GET /instances/{hostname}/health` forwards the instance's own state: `ok`, `loading`, `reloading`, `needs_config`, `unreadable`. A failure there means unreachable — the instance answers 200 in every state. `unreadable` (the instance cannot read its datastore, so `IS_LOADING` is unknown) is HTTP 200 too: the instance stays `up` and earns no re-push.
- **`loading` and `needs_config` both earn a re-push and are not the same thing.** `loading` means there is no configuration, so the plugins listed below are inactive: a real exposure. `needs_config` is a restart that kept its configuration, is enforcing all of it, and merely wants a fresh one — set by the entrypoint as `/var/tmp/bunkerweb/needs_config`, cleared by `POST /confs`. Do not merge their log messages: telling an operator that access controls are inactive when they are enforcing sends them chasing a bypass that does not exist.
- `push-configs` is dispatched when an instance transitions `down`/`failover` → `up`, **or** when a reachable instance reports `loading` — the case a short container restart needs.
- **`IS_LOADING=yes` is a security state, not telemetry.** Nine core plugins gate `is_needed()` on it — `mtls`, `authbasic`, `blacklist`, `limit`, greylist, whitelist, dnsbl, bunkernet, robotstxt — so an instance holding it serves traffic with no client certificates, no basic auth, no blacklist and no rate limit while answering healthchecks as `up`; timer-driven work stops too. ModSecurity/CRS, antibot, country and the bans path do **not** read the flag and keep enforcing, so this is a partial bypass, not a disabled WAF.
- The loading re-push is retried but **bounded**: `LOADING_FAST_RETRIES` in a row, then one every `LOADING_SLOW_RETRY_EVERY`. Retrying matters because `run_single` can report success without queueing anything (a read-only database does exactly that); bounding it matters because the instance is marked `up` before this branch, making each attempt a full `push-configs` — render, upload, fleet-wide reload — and only an affirmative `IS_LOADING=yes` answers `loading` (an unreadable datastore answers `unreadable`, which is not re-pushed), so a datastore hiccup alone does not land here. `LOADING_INSTANCES` counts consecutive waiting healthchecks by hostname and NGINX master. A fresh master gets fresh attempts even if the scheduler missed the restart. Both waiting states share the same budget for that master.
- Authenticated instance replies carry an opaque `boot` marker only while waiting. The HTTP shared dictionary keeps it across reloads and worker respawns, including on stream deployments. Without a marker (older instance, IP-only access or unavailable storage), the counter falls back to hostname and waiting state. Two same-state starts between polls are then indistinguishable.
- Instance status in the DB is `up`, `down` or `failover`. There is no in-memory `SCHEDULER.apis` list any more.

### Failover

Not here. The worker keeps the last accepted files and puts them back when an instance refuses a reload (see [../worker/AGENTS.md](../worker/AGENTS.md)). The scheduler only reads the outcome: an instance marked `failover` gets one more `push-configs` when it answers again, and a configuration that already ended in a failover is held for `FAILED_PUSH_HOLD` seconds.

### Change detection

The inner loop reads the metadata through the API every second (every 3 s when read-only) and reacts to `pro_plugins_changed` / `external_plugins_changed` (write plugins, run every once-job, push), `custom_configs_changed` (write custom configs, push), `plugins_config_changed` (re-run the once-jobs of those plugins and push; no filter when a plugin changed in the same tick), `instances_changed` (rewrite files, push) and `certificates_changed` (`deploy-certificates` only). Changes are timestamped to avoid reprocessing.

- The baseline adopted after the start pass keeps the certificate timestamp read **before** the jobs were dispatched, so a certificate raised by one of them is deployed at the next poll.
- **Re-arm.** Flags still raised `APPLY_RETRY_INTERVAL` (300 s) after a dispatch are dispatched again. While `push-configs` runs keep ending and leaving the same change pending (a plugin or cache file the worker cannot write) the wait grows: 5, then 10 minutes, no longer because job-driven cache pushes are held meanwhile. A new change goes out at once and starts the waits over; with no run on record (broker down, worker killed) the wait stays at 5 minutes. The healthcheck adds one dispatch per pending episode, no periodic ones.
- The reload block runs inside the loop's error budget: an API that answers 503 while a change is read is retried, and the scheduler stops only after six consecutive failures.

## Commands

```bash
docker compose -f misc/dev/docker-compose.ui.api.yml up -d
pre-commit run --all-files
./tests/scripts/test.sh docker core dev <category>   # see tests/AGENTS.md
```

That compose provisions the whole job path: `bw-scheduler`, `bw-api`, `bw-db`, `bw-jobs-broker` (Valkey, the Celery broker) and `bw-worker`. A compose file without the broker and worker **cannot run jobs at all**.

Unit tests for job validation and dispatch-payload building live in `tests/unit/scheduler/`.

## Runtime Gotchas

- **The manual scan of `/etc/bunkerweb/configs` replaces every `manual` row**, so a row it does not find is deleted unless the scan carries it. It is left out only when this folder is known to have held its file: `.bw-managed` present AND the path listed in `custom-configs-projection.json` (`record_held_files`, plus every projection). No marker, no manifest, or a restored database: the row is resubmitted from the database and its file written. The marker alone proves nothing. A row is written to `<name>.conf` (`custom_config_path`), so `my.rule` and `my` never share a file; `move_dotted_copies` turns the `my.conf` an earlier version wrote into `my.rule.conf`, removes it when it is the untouched copy of a non-`manual` row changed since, and, with a row `my` too, gives each file its own content. It runs before the scan because the scan saves every `.conf` as `manual`, over a `ui` or `api` row too. A file that still holds what the manifest records (`is_as_written`) is not submitted over a row of another method than `manual`: the database leads, and the next projection writes it. Nor is such a file imported when no row is left and the manifest lists it under `from_database` (written from a row of another method than `manual`, by either projection): the user deleted it, and the next projection removes it. A database restored to an older state therefore gets back its `manual` files only. A `push-configs` put-back on a shared folder rewrites it with the accepted files; `record_put_back` then records them as written from the database (`manual` files excepted) and forgets the removed ones, so no scan reads the put-back as a deletion or a hand edit. A `.conf` with a dot that is no row's file is not imported: `parked_files` keeps it through both projections and the drift report (`src/common/utils/custom_configs_drift.py`).
- `os.environ` is mutated globally by the `JobScheduler.env` setter — it affects every thread.
- Job execution errors surface in **worker** logs and in the DB job runs, not as scheduler stack traces. Scheduler-side failures are limited to discovery, validation and dispatch.
- The polling loop catches every `BaseException` with a 5-error threshold before calling `stop(1)`.
- **A once-batch has no execution order.** `run_once()` dispatches every `once` job at once and the workers run them in parallel, so a job that reads what another writes can no longer rely on plugin order. Two live consequences:
  - **A job must not read a database flag the scheduler clears around the dispatch.** `backup-data` skips itself when `scheduler_first_start` is set and `main.py` clears that flag right after dispatching — fire-and-forget, so the worker normally reads it already cleared, backs up a pristine database, stamps the plugin's "already done for this period" cache and suppresses the first real backup for a day. The job is kept out of the first batch (`skipped_plugins`); its own guard stays for the other dispatch paths.
  - **Certificate providers race `deploy-certificates`.** `self-signed`/`custom-cert`/`letsencrypt` decide the attachments, `deploy-certificates` materializes them; dispatched together the deploy usually wins and ships material the provider is about to detach. It self-corrects — the provider raises `certificates_changed`, the loop re-dispatches the deploy alone (`CERTIFICATES_NEED_DEPLOYMENT`) — so anything asserting on TLS right after a provider setting changes must wait for that flag to clear, not merely for the jobs to fall quiet.
- Local runs without the full container filesystem layout usually fail.

## Shared Code

Imported via `sys.path` manipulation, not pip: `common_utils`, `logger`, `jobs`, `ApiCaller` from `src/common/utils/`; `Database` from `src/common/db/`; `API` from `src/common/api/`; `Configurator` and `Templator` from `src/common/gen/` (as subprocesses).
