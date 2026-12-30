# AGENTS.md

Agent guide for the BunkerWeb NGINX/Lua runtime in `src/bw/`. This is the canonical guide for this directory; `CLAUDE.md` here is a pointer to it.

## Read First

- Root: [quick guide](../../AGENTS.md#fast-start) and [architecture](../../ARCHITECTURE.md#architecture)
- Shared code: [../common/AGENTS.md](../common/AGENTS.md)

## What This Is

The core NGINX container: the reverse-proxy runtime that processes HTTP and Stream requests through a Lua plugin pipeline. It packages the Lua runtime, the entrypoint, the loading page and static assets (GeoIP bootstrap databases, root CA) on top of `nginx:1.30.9` — Debian/glibc, migrated off Alpine because the certbot-dns-multi Go/CGO bridge cannot load on musl. Verify the pin in the Dockerfile before quoting it.

There is **no Python here**. This component depends on `src/common/` (core plugins, confs, gen, helpers, utils, settings) and `src/deps/` (compiled NGINX modules, Python deps for config generation).

## Critical Rules

- Request behavior runs through the Lua plugin phases, ordered by `PLUGINS_ORDER_<PHASE>`.
- HTTP and Stream are different subsystems with different shared dicts and different phases. Respect the split.
- Redis, DNS and any other async operation need cosockets, which do not exist in every phase.
- `lua/middleclass.lua` is third-party: do not lint, format or modify it.
- Generated NGINX config comes from the shared generation pipeline, never from ad-hoc runtime edits.

## Lua Architecture

Modules live in `lua/bunkerweb/`; run `ls` for the current set. They fall into families:

- **Plugin machinery** — `plugin.lua` (base class, instantiated per request) and `helpers.lua` (init-time plugin loading and ordering, variable parsing, `fill_ctx`, context saving for subrequests).
- **Storage tiers** — `datastore.lua` (worker-local LRU, size via `DATASTORE_LRU_SIZE`, over an NGINX shared dict), `cachestore.lua` (L1 worker LRU → L2 shared dict via mlcache → L3 Redis, degrading gracefully without Redis), `clusterstore.lua` (Redis pool with Sentinel support, lazily initialized only where cosockets exist).
- **Request-time utilities** — `utils.lua` (variable lookup, IP/ban/whitelist handling, DNS, GeoIP, sessions, security helpers) and `ctx.lua` (FFI-based context stashing across subrequests).
- **Surfaces and services** — `api.lua` (the internal NGINX API: ping, reload, ban/unban/bans, health, config upload; token plus IP-whitelist auth), `internal_api.lua`, `ban_sync.lua`, `ratelimit.lua`, `pushswap.lua`, `logger.lua`, and `mmdb.lua` (module-level singletons over the country/ASN/city databases in `/var/cache/bunkerweb/geoip/`; city may be nil).

All classes use `middleclass`.

### Request flow

1. **Init**: `helpers.lua` loads plugin metadata into the `internalstore` shared dict, parses variables, pre-compiles require paths.
2. **Per request**: `helpers.fill_ctx()` populates `ngx.ctx.bw` with the request metadata plus fresh datastore/cachestore/clusterstore instances.
3. **Plugin execution**: for each plugin in `PLUGINS_ORDER_<PHASE>`, instantiate with `plugin:new(ctx)` and call the phase method (set/rewrite/access/content/header_filter/body_filter/log/preread).
4. **Return convention**: every phase method returns a table built by `self:ret(...)` — `{ ret, msg, status, redirect, data }`.

### Enriched request context (`ctx.bw`)

`fill_ctx()` resolves request and session metadata **once**; every plugin reads it from `self.ctx.bw` and never re-resolves. `self.variables` stays reserved for configuration settings.

| Field                                      | Value                                                                                                                                                                                                                  |
| ------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `kind`                                     | `http` or `stream`                                                                                                                                                                                                     |
| `protocol`                                 | `http`, `https`, `tcp` or `udp`                                                                                                                                                                                        |
| `remote_addr`, `server_name`, `time_local` | as seen by NGINX                                                                                                                                                                                                       |
| `ip_is_global`, `ip_is_ipv4`, `ip_is_ipv6` | booleans                                                                                                                                                                                                               |
| `ip_version`                               | `4` or `6`                                                                                                                                                                                                             |
| `country`                                  | ISO 3166-1 alpha-2, `local` (non-global IP) or `unknown` (MMDB missing or lookup failed)                                                                                                                               |
| `city`                                     | city name, or `nil` — the city database is opt-in (`GEOIP_CITY`) and absent by default                                                                                                                                 |
| `asn_number`, `asn_org`                    | number / string, or `nil`                                                                                                                                                                                              |
| `country_ok`, `asn_ok`, `city_ok`          | `true` when the value is authoritative (including "no ASN because the IP is not global"), `false` only when the lookup itself failed                                                                                   |
| HTTP only                                  | `request_id`, `uri`, `request_uri`, `request_method`, `http_user_agent`, `http_host`, `http_content_type`, `http_content_length`, `http_origin`, `http_accept`, `http_referer`, `http_version`, `start_time`, `scheme` |

Enrichment is fail-open: a GeoIP failure never blocks a request and is logged at most once per worker. `utils.get_country()` / `get_asn()` / `get_city()` remain for lookups on **another** IP (the bans API, for instance) — not for the current request. A missing _optional_ database returns `false` rather than `nil`, which is how `fill_ctx` tells "city is not enabled" (silent) from "the lookup failed" (warn once).

The `*_ok` flags let a policy engine tell a **fact** from an **unknown**: a private IP has no ASN (`asn_number = nil`, `asn_ok = true` → the predicate is FALSE), whereas a broken MMDB also has no ASN but `asn_ok = false` → the predicate must degrade to UNKNOWN instead of silently reading as "no match".

Predicate semantics of the fields policies match on: `uri` is the NGINX-normalized, percent-decoded path **without** the query string (`/login%2Fx` matches a `/login/` prefix), `request_method` is upper-case, `remote_addr` is the effective client IP **after** Real-IP, and `server_name` is the service's first server name — the service identity used by per-service keys.

Plugins may store their own request state in `ctx.bw` prefixed with their plugin id (`antibot_session_data`, `sessions_checks`, …). Keep that convention: it is what stops core plugins, external plugins and PRO extensions from colliding in a shared table.

`helpers.export_ctx_vars(ctx)` mirrors the context into the `$bw_*` NGINX variables (`$bw_kind`, `$bw_protocol`, `$bw_ip_is_global`, `$bw_ip_version`, `$bw_country`, `$bw_city`, `$bw_asn_number`, `$bw_asn_org`) for use in `LOG_FORMAT`. Call it only from a phase where writing `ngx.var` is allowed — `set-lua.conf` (HTTP) and `preread-stream-lua.conf` (Stream) — and from a server block that declares the variables (`server-http/server.conf`, `server-stream/server-stream.conf`).

### HTTP vs Stream

Modules read `ngx.config.subsystem` and pick the matching shared dicts (`datastore` vs `datastore_stream`, `cachestore` vs `cachestore_stream`, …). Stream uses the `preread` and `log_stream` phases instead of the HTTP access/content phases.

### Cosockets

Async work (Redis, DNS) needs cosockets, available only in some phases. `utils.is_cosocket_available()` is authoritative: check it and fall back to the LRU or shared dict whenever it returns false.

### Shared dictionaries

| Dict                                           | Purpose                                    |
| ---------------------------------------------- | ------------------------------------------ |
| `internalstore` / `internalstore_stream`       | Plugin metadata, compiled variables        |
| `datastore` / `datastore_stream`               | General key-value store                    |
| `cachestore` / `cachestore_stream`             | mlcache L1+L2                              |
| `cachestore_ipc` / `cachestore_ipc_stream`     | mlcache IPC                                |
| `cachestore_miss` / `cachestore_miss_stream`   | Miss tracking (thundering-herd prevention) |
| `cachestore_locks` / `cachestore_locks_stream` | Distributed locks                          |

### Variable access

```lua
-- via utils, with multisite site-search
value, err = utils.get_variable("SETTING_NAME", true, ctx)

-- from a plugin instance, already resolved at init
value = self.variables["SETTING_NAME"]

-- multisite settings are prefixed with the server name:
-- www.example.com_USE_ANTIBOT=captcha
```

## Layout

- `lua/bunkerweb/` — the runtime modules
- `lua/middleclass.lua` — third-party, untouched
- `loading/index.html` — the page served while BunkerWeb initializes
- `misc/` — static assets: `asn.mmdb` and `country.mmdb` as GeoIP bootstrap fallbacks (there is deliberately no `city.mmdb`, it is ~125 MB and downloaded on demand), plus `root-ca.pem`
- `entrypoint.sh` — startup: detect the integration mode, generate the temporary config, start NGINX
- `Dockerfile` — multi-stage: compile the NGINX deps from `src/deps/`, then assemble the runtime image, which runs as `nginx:nginx`

## Commands

```bash
docker build -f src/bw/Dockerfile -t bunkerweb:dev .
docker build -f src/bw/Dockerfile -t bunkerweb:dev --build-arg SKIP_MINIFY=yes .   # skip HTML minification

pre-commit run stylua-github --files src/bw/lua/bunkerweb/*.lua
pre-commit run luacheck --files src/bw/lua/bunkerweb/*.lua
shellcheck src/bw/entrypoint.sh
pre-commit run --all-files
```

Lua style is configured at the repo root: `.luacheckrc` (declared globals and ignored codes — read the comments there, a global that looks removable is not always) and `stylua.toml` (`call_parentheses = "Input"`, sorted requires).

## Runtime Gotchas

- `utils.is_cosocket_available()` is the authoritative cosocket check; do not infer availability from a phase list.
- `KEEP_CONFIG_ON_RESTART=yes` preserves the NGINX config across restarts; a kept config that fails to start falls back once to the loading config. An interrupted install (`/etc/nginx/.bw-install-incomplete`) is never kept. A stop request during startup never starts nginx again. All-in-one HUP waits up to 300 s for an install in progress.
- `GET /health` answers `loading` only when `IS_LOADING` reads `yes`; a datastore that cannot be read answers `unreadable` (HTTP 200, logged at ERR). The scheduler does not re-push an `unreadable` instance, and the worker never treats it as a first install.
- The serving-generation claim in `init-worker-lua.conf` never proceeds without its lock: when the lock is held, the worker logs at ERR and retries from a timer under the lock (every 0.5 s, at most 12 times) instead of reading or writing the record unsynchronized.
- A push tree (staging, backup, trash) can hold directories without write permission: remove it with `pushswap.remove_tree`, not `rm -rf`, and never `chmod -R` it (staged files can be hard links of published ones). A push whose restore failed keeps its backup as `<backup>.first` or `.last`, private keys included.
- **A reload is named twice.** `POST /reload` writes its token in `/var/tmp/bunkerweb/reloading` (what `GET /health` calls `reloading`, removed when the confirm wait ends) and in the http `internalstore` as `reload_ticket`, which `init-lua.conf` reads after a parse of any length. A cycle claims the newest token signalled before it began, once, and only within 10 s of that signal (or of the cycle it queued behind): that is what keeps a manual reload from claiming it. `ngx.now()` must not be refreshed in `init_by_lua` before the claim: it is the start of the cycle. `nginx -t` and `nginx -s reload` run no `init_by_lua`. The stream subsystem reads only the marker.
- **Settings can be applied without a reload** (`hotapply.lua`, `POST /reload?hot=yes`). What a worker reads is then an overlay on the worker LRU (`datastore.lua`), pinned per request by `fill_ctx`, and `cachestore` keys are prefixed with its generation. A plugin declares `<plugin>.hot_apply = {}` on its class (fields: the head of `hotapply.lua`, `cache = true` included) only if its `init()` also runs in a worker timer (no `self.ctx`, no cosocket, no shared-dict writes) and nothing it derives from its settings lives outside the worker LRU and `cachestore`: a module-level cache or an `init_workers()` side effect would keep the old settings.
  - **After the commit** (`hot.target` renamed to `hot.applied`) workers run the change, whatever the answer. A worker that does not acknowledge in time, or whose `swapped()` failed, makes `POST /reload` reload in the same request; if that reload is not attempted, the answer is the unconfirmed one (`reload failed: timed out waiting for new workers …`, 500), never `reload not attempted`, so the publisher puts the old files back with a reload. A worker started after the apply only logs a failed `swapped()`: it cannot ask for a reload.
  - **Start reads are recorded** (`helpers.start_reads`), so an undeclared plugin cannot go stale: a setting its `init()`, `init_worker(s)`, constructor or module code read reloads. The record sits in `datastore:get("variables", true, names)`: a new reader of that table in `utils.lua` passes the names it reads, or every setting counts as read.
  - A setting of no Lua plugin applies only when it is in `LIVE` (`hotapply.lua`): read per request, by jobs or the control plane only. A new module-level or worker-LRU memo of a setting must be keyed on `datastore.generation()` (`clusterstore.lua`, `helpers.timings_enabled`).
  - Not seen by the record: a plugin that reads `variables.env` itself, keeps a value read in a request or timer in a module variable, or reads another plugin's cache files at start.
- **A publication holds the instance.** `push-configs` and the worker name their uploads and reload with `?publication=<token>` (`ApiCaller.publication`). From the upload until that reload answers, `POST /publication/release`, or 300 s after the last upload, `api.lua` answers any other `POST /reload` with 503 `a configuration swap is still in progress: a configuration push is running, try again` (the prefix is what older controllers read as busy). Uploads are never refused and nothing waits on the hold.
- **The pre-swap backup is named `backup_<uri>.unfinished` while a swap runs.** A push that finds one (NGINX worker killed mid-swap) takes it as its recovery point instead of copying the live tree; a successful push or restore removes it. `POST /reload` answers 503 `reload not attempted` while one exists.
- **A dead worker's swap lock is freed by the next caller** (`api.lua` `free_dead_swap_lock`), not while its shell commands still run or a reload it signalled may still be reading the tree. A new shell command in the push path must name the staging or backup path, or it is not seen.
- Logs are redirected to `/proc/1/fd/{1,2}` (container stdout/stderr).
- The entrypoint traps SIGTERM (stop) and SIGHUP (reload) and waits on the NGINX process.
- Container layout: code under `/usr/share/bunkerweb/` (`lua/`, `core/`, `confs/`, `gen/`, `helpers/`, `utils/`), persistent volume at `/data/` (cache, lib, www, configs, plugins, pro), generated config in `/etc/nginx/`.
