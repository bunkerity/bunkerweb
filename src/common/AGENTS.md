# AGENTS.md

Agent guide for the BunkerWeb shared library layer in `src/common/`. This is the canonical guide for this directory; `CLAUDE.md` here is a pointer to it.

## Read First

- Root: [quick guide](../../AGENTS.md#fast-start) and [architecture](../../ARCHITECTURE.md#architecture)
- Database layer: [db/AGENTS.md](db/AGENTS.md)
- Plugin contract: [core/AGENTS.md](core/AGENTS.md)
- Plugin reference (user-facing): [../../docs/plugins.md](../../docs/plugins.md)

## What This Is

The shared library used by the Scheduler, API, UI, Autoconf, CLI and Worker. It owns the database, configuration generation, the plugin system and the shared utilities. **No component runs independently of this code — treat every change as cross-component.**

## Critical Rules

- Settings flow through `settings.json` and the plugin `plugin.json` schemas → `Configurator` → database → `Templator`. Do not bypass a stage.
- Every schema change must work on SQLite, MariaDB, MySQL and PostgreSQL, and migrations need a revision in each engine directory. See [db/AGENTS.md](db/AGENTS.md).
- Lua and Python are decoupled: Lua reads NGINX shared-dict state that the Scheduler synchronizes, and never calls Python.
- **Job names are global across all plugins.** There is no namespace isolation; a collision silently changes queue routing and cache paths.
- Preserve the plugin metadata shape and the `order.json` execution ordering.

## Layout

- `db/` — models, `Database` coordinator, `db_methods/` mixins, Alembic. Its own guide: [db/AGENTS.md](db/AGENTS.md).
- `core/` — the core plugins. Its own guide: [core/AGENTS.md](core/AGENTS.md).
- `gen/` — settings validation and NGINX rendering.
- `confs/` — the Jinja2 templates rendered into NGINX configuration.
- `confs/bw-lua/`, `core/<plugin>/confs/bw-lua/` — the Lua a server block runs, rendered once into `/etc/nginx/bw-lua/` and shipped with the configuration. `init_by_lua` loads each file into `package.loaded.bw_phases` and the block only calls it (`{ return require("bw_phases")["<name>"]() }`), so a worker never reads the disk at request time: never use `*_by_lua_file` here, a push replaces the directory under running workers. Never write other Lua in the `*_by_lua_block` of a per-service template (one copy per service per worker), and list a new file in `init-lua.conf` or `init-stream-lua.conf`: a block that calls an unlisted name fails at request time.
- `utils/` — shared helpers.
- `api/` — the HTTP client for inter-component calls.
- `cli/` and `helpers/` — data setup, healthchecks, and the `bwcli` wrapper.
- `settings.json` — the global settings schema.

## Data Flow

```
settings.json + plugin.json schemas
        -> Configurator   (validates against type + regex)
        -> Database       (persists validated settings)
        -> Templator      (renders Jinja2 -> NGINX configs, ProcessPoolExecutor)
        -> NGINX reload
```

## Configuration Generation (`gen/`)

- **`Configurator.py`** loads `settings.json` and every `plugin.json` at startup and pre-compiles all validation regexes for O(1) membership testing. It carries an exclusion set for system environment variables (Docker, Kubernetes, Python internals). `IGNORE_REGEX_CHECK=yes` disables validation — development only.
- **`Templator.py`** renders the templates in `confs/` with a `ProcessPoolExecutor`. `ConfigurableCustomUndefined` falls back to config-dict values for undefined template variables. SSL helpers: `_supports_tls_group()` tests cipher support with result caching, `_best_ssl_ecdh_curve()` picks the ECDH curve.
- `main.py` and `save_config.py` are the subprocess entry points the Scheduler shells out to.
- When `Database.save_config` answers a data-loss refusal (`SAVE_REFUSAL_PREFIX`), `save_config.py` exits 1 before it writes the custom configs, the instances or the change flags: they come from the same input. Any other save error still lets them be written, so a first start gets its instances.
- Every `ssl_session_cache shared:` zone name ends with `{{ mtls_cache_digest }}`: a zone survives a reload, so a new CA bundle or CRL drops cached sessions only through a new name. A new declaration without it lets a revoked client resume.

**Validation is not one-shot.** The Configurator validates at generation time and the Database validates again at runtime (`is_valid_setting`) against its own compiled regex caches. Both matter.

## Settings Schema (`settings.json`)

Global settings live here; per-plugin settings live in each `plugin.json`. Entry shape:

```json
{
  "SETTING_ID": {
    "context": "global|multisite",
    "default": "value",
    "help": "description",
    "id": "kebab-case-id",
    "label": "Display label",
    "regex": "^validation_regex$",
    "type": "password|text|number|file|check|select|multiselect|multivalue",
    "multiple": "group-name",
    "separator": " ",
    "select": ["opt1", "opt2"]
  }
}
```

`multiple` enables the numbered families (`SETTING_1`, `SETTING_2`, …), validated per value. `settings.json` is read once at startup: a runtime change means a database update plus a reload signal.

## Utilities (`utils/`)

- **`jobs.py`** — the `Job` class managing the cache at `/var/cache/bunkerweb/<plugin_id>/`. `_write_atomic()` prevents partial files; tar.gz extraction is thread-safe under a lock; `restore_cache()` rebuilds from the database; `EXPIRE_TIME` drives cleanup scheduling. Also `defer_change_acknowledgement()`, the worker-side half of the deferred-ack chain.
- **`ApiCaller.py`** — `send_to_apis()` fans out to multiple endpoints through a `ThreadPoolExecutor`; `send_files()` uploads tar.gz. The callers are not listed here because the set grows: `git grep -l ApiCaller -- src`. `send_files()` takes an optional `before_send` callable: it runs once, after the archive is built and before the first request, and an exception it raises leaves before anything is sent. With several instances it runs once before the single fan-out, not once per instance. Callers that do not pass it behave as before. `ApiCaller(unreachable=set())` collects the hosts a batch could not reach, and once the set is not empty every later send of that caller returns False. A test double that replaces `send_files` must call `before_send` as the real function does, otherwise the test passes on code that skipped the check.
- **`base_api_client.py`** — the base class the UI and Autoconf API clients both extend.
- **`common_utils.py`** — `handle_docker_secrets()` (reads `/run/secrets` when present), `effective_cpu_count()` (respects cgroup limits), `bytes_hash()`/`file_hash()` (SHA512), plugin tar compression level.
- **`logger.py`** — `BWLogger` over stderr, file and syslog (UDP/TCP), configured by `LOG_LEVEL`, `LOG_FILE_PATH`, `LOG_SYSLOG_ADDRESS`, `LOG_SYSLOG_TAG`, with SQLAlchemy-specific level control.
- **`job_queues.py`** — `HEAVY_JOBS` and `queue_for()`: the single source of truth for Celery queue routing, imported by both the API dispatch side and the worker.
- **`location_claims.py`** — the render-time half of the per-service location namespace guard; its mutation-time mirror is `db/db_methods/locations.py`. Both compare _rendered_ locations, and normalizing only one produces a false refusal.
- **`instance_state.py`** — the worker's recovery copy of what each instance last accepted (`STATE_ROOT`), plus two `flock`s beside the root serializing its two writers: `publication_lock` (`accepted.publish`, a whole publication) and `state_lock` (`accepted.lock`, one short step), taken in that order, after the cache publication lock. Holds private keys: 0700. A manifest only names `nginx` or a member of `SHARED_KINDS` (`listed_kinds`, behind `confirmed_set`); every reader sends or copies a kind through `kind_directory` (listed and a real, non-linked directory) and reads files of the state through `open_regular_read` (no link, no wait on a FIFO). A restore opens the state it found earlier once through `open_state(..., pin=True)` (every name below the trusted parent `O_DIRECTORY | O_NOFOLLOW`, a valid manifest that names that instance, read through the open directory) and decides on that manifest alone; the kinds it returns from `kind_directory` are `PinnedDirectory` objects archived by descriptor (`ApiCaller.send_files(archive=...)`, which then never resolves its `path`), and the holder closes `manifest.tree`; a capture (`.capture-*`) is opened the same way once its writer is done copying (`open_capture_tree` / `capture_tree` / `close_capture_tree`, `StateTree.open_capture`, `StateTree.below`, `Capture.pinned`) and is promoted into a state by `PinnedDirectory.copy_to` (every regular file written as a new file of its own from the open descriptor, never a hard link to the capture, so the states of N instances hold N copies of the cache; `promote_cache` carries the other kinds of the instance's current state the same way, from that state opened once with `open_state(..., pin=True)` (copied, not hard-linked by path: a 40 MB state costs about 40 MB more while the promotion runs, and about 0.2-0.4 s instead of 0.01 s); links and special files judged as the archive judges them, and compared with the digest the archive recorded of what it carried, computed over the bytes as they are written: `CaptureChanged` when it differs), never by path; `not_held`, when present, is a list that shares no kind with `kinds` (`null` is not a list); a manifest that breaks this or the kind rule is no state. Two one-line slots carry what a job or a round wants the run row to say (`note_refusal`/`take_refusal` for a refusal, `note_notice`/`take_notice` for a success that could not keep a recovery copy, stored as `notice: <line>`); both are taken by `execute_job`, which also takes `note_owed`/`take_owed` (the broker holds the push's debt: the only thing that lets a failed round's row say `deferred: `). A slot holding several refusals of one run gives the first (`take_refusal`: the cause before its consequences), and `promote_cache(..., failure=[])` hands back the exception it swallowed for a caller that wants its `row_cause` (the return value is unchanged). A row text never carries the message of an exception: `row_cause` gives a recognised cause (the class is recognised by `isinstance`, never by name, so a field such as `CaptureHoldsLinks.names` is read only from the worker's own type) or the type and `errno` name, and only for exceptions the worker's own code raises or catches (a capture copy, a state lock, a round); an exception that came out of a JOB (the crash row of `execute_job`, the executor's failure row) goes through `row_kind`, the type and `errno` name and nothing else, because a job can raise `CaptureHoldsLinks` itself with any `names`. **Eligibility is a record that names a generation, withdrawn before anything is sent.** Every state's manifest carries a random `generation` (new per `install_set` and per `forget_cache_in` rewrite). Beside each state sits `instances/<key>.gen`, written atomically (`_write_record`: an exclusive `O_NOFOLLOW` temporary in the trusted parent, `fsync`, rename, `fsync` of the directory; never through a link): `{"generation": ...}` (plain) or `{"generation": ..., "owner": <token>}` (pending). A reader (`confirmed_set`, `open_state`, `state_stamp`, `holds_cache`, `promote_cache`, `forget_cache`, `sweep_root`) selects a state only when the record exists, is readable, names the generation of the manifest that same reader read (through the descriptors for `open_state(..., pin=True)`), and is plain or pending for the reader's own `owner` (`_eligible`). No record, an unreadable record (reported in `uncertain`), another generation, a pending record of another run: no state. Before a publication sends anything to a host (a full push: `_begin_publications` for every host, whatever the build order; a round: `_begin_round`) it sets that host's record pending for its `Owner` token (`begin_publication`: still the previous generation, plus the owner). Only the owning run may put that generation back when ITS reload is refused, and returns the record to plain (`restore_eligible`) only on **evidence of what the host runs** (Rule A): (i) nothing was sent to it, (ii) it answered `config check failed` and the put-back was made, (iii) the put-back was made and a reload of the restored files was confirmed, or a new generation was verified in place (`install_set` writes the record of the new generation). Once an upload may have happened nothing else is evidence, because a manual reload takes no publication lock: not "this run requested no reload", a missing reply, a busy or `not attempted` answer, or a timeout. The record stays pending. **Every actual destination is armed** (Rule B): the database's instances, the `BUNKERWEB_INSTANCES` fallback (`registered_names` finds the record of `BW-1` for the fallback host `bw-1`; a listing of the records that failed, other than an observed absence, goes to its `uncertain` list and the host is kept as unenumerated: `Owner.unenumerated`, `note_unenumerated`/`note_enumerated`, merged by `unsettled_hosts`; arming the one record found never clears it) and any other source; a host that could not be armed (`Owner.unarmed`, also when the directory `fsync` failed: `_sync_directory` raises, and each caller of `_write_record` or of the record removal says what that leads to) stays in `unsettled_hosts(owner)` until a promotion, a withdrawal or a release under Rule A puts it in `Owner.settled`, and a run that ends with one unsettled says so on its row. `install_set` builds in a pinned staging (`open_staging`, `pinned=`: manifest written through the descriptor, the installed directory must be the one that holds the checked copy). The cost: after a reload with no reply, or for a fallback host, there is no recovery copy until the next successful full push; `pending_hosts` is what the worker reads to ask for one (`src/worker/AGENTS.md`). After a confirmed reload the owner builds the new state and `install_set` writes the record of the new generation as its very last step, after the manifest was read back at the state path and the `.old` removed; a run that dies anywhere between leaves the record pending, so no host has an eligible state older than what it confirmed, and no cleanup has to succeed for that to hold; the cost is a host with no recovery copy until the next successful push (a host whose put-back was not made, or that shares the cache directory, also stays pending). `withdraw` removes a record for a writer that cannot take the lock or cannot trust what it read, and answers True only when what is left (the record gone, or a pending one) is durable: a directory sync that succeeded after the unlink, or after seeing a pending record whose own write may never have been synced. `sweep_root` makes a `<key>.old` current only when the final directory is missing or incomplete, the `.old` is a whole state of that instance AND the record is plain and names the `.old` manifest's generation (a pending record, another generation, or no record restores nothing: this is how a superseded `.old` left by a completed install is told from an interrupted swap); `<key>.gen` is kept, a `<key>.gen.<hex>.tmp` younger than an hour is kept, older ones go. Registry pruning (`_forget_deleted_instances`) uses `key_of_entry` so every directory and record of a registered host stays. `NotInService` (row cause `its new copy could not be put in service`) says that a whole new copy is in place but its record could not be written. When the record cannot be set pending the host is NOT touched by a promotion: `promote_cache(..., unmarked=[])` appends `True`, and the row says `its older copy could not be marked as out of date` with the consequence that an older cache (state) may be put back (`unmarked_cause`); the send itself is not changed (a warning names the host). A state written before this change has no record and is not eligible until the next successful full push writes one (1.7 is not released: no migration). A row for a host whose older directory an interrupted update left with nothing eligible says `an interrupted update left no usable recovery copy` (`COPY_NOT_USABLE`, `discard_leftovers`). `promote_cache` fails (False, the exception in `failure`) when a kind its manifest lists other than the cache cannot be opened or carried, or when the staged set is not a whole state (`_is_whole`: every kind a real directory, a regular `nginx/variables.env`); the host stays pending, except that the older state is rewritten as not holding the cache (`forget_cache_in`, relative to the state directory it opened and checked) when that can be done whole. `forget_cache` (the round with no copy of the cache) is the same for a caller that holds no opened state. An inspection that FAILED proves nothing: `read_manifest_checked` gives the manifest and the failure of ONE read; `confirmed_set(..., uncertain=[])` tells an observed absence (no file, a link, content that is not JSON, another instance's state) from a read that failed (`EIO`), `state_stamp` raises for the latter, and `promote_cache`/`forget_cache`/a round withdraw the record of such a host. `sweep_root(root, unreadable=[])` keeps both directories of a host whose manifest or record it could not read and names it in `unreadable`. A row with ordinary and at-risk hosts puts the at-risk hosts first and whole (`_fitted_notice`); the notice it builds is a `Notice` (a `str` that remembers its at-risk hosts, cause and wording), so a failed row with less room can format that part again with `fitted_at_risk`. And `track_unkept_caches` keeps one notice entry per host across the rounds of a run. `check_state_root` refuses a `STATE_ROOT` or `STATE_ROOT/instances` that is a symlink (`StateRootError`) before any sweep or write; only the parent `/var/lib/bunkerweb` is resolved, because the images link it to `/data/lib`.
- **`cache_restore.py`** — `write_atomic` and `checked_cache_path`, the way cache files are written without following a link. `_check_path` trusts three roots, `/var/cache/bunkerweb`, `/etc/bunkerweb/configs` and the state root, each resolved once because the images link them to `/data`, and refuses any symlink at or below the resolved path. For the state root only the parent is resolved, so a link planted as `accepted` is still refused.
- **`reload_confirmation.py`** — the shared readiness check of a reload that was not confirmed in time (`GET /reload/generation`), used by `push-configs` and the worker's job-driven cache push. It waits the longer of 45 s and the reload read timeout declared to the instance (at most 120 s).
- **`default_server.py`** — the reserved `default-server` pseudo-service: its id, its curated plugin subset and its stream-port election, all in one place so the string `"default-server"` is written down once. Read by `Templator`, `db_methods/services.py`/`config_save.py`, `service_classification.py`, and both the API and UI service routers. It exists only under `MULTISITE=yes`; the id-only predicate (`is_default_server`) and the id-and-method one (`is_reserved_default_server`) answer different questions and are not interchangeable — see `src/api/AGENTS.md`.

## API Client (`api/`)

`API.py` is a thin HTTP client for inter-component communication: `API(endpoint, host=None, token=None)`, bearer-token auth, HTTPS→HTTP fallback only for unpinned legacy connections (pinned TLS never downgrades), and `from_instance(dict)` to build one from a database instance record. `try_from_instance` is the same for a caller that serves every row: a row with an unusable port is logged and skipped (None), and that caller must not report it as served.

**`tls_mode=pinned` needs `listen_https`.** A pin is checked on the TLS channel, so `request()` refuses a pinned client on an http endpoint and such a row can never be dialled. `POST` and `PATCH /instances` answer 422 to the pair, also when a `PATCH` completes it with the stored half. The reconcile (`db_methods/instances.py::update_instances`) stores HTTPS for a pinned instance declared without it and logs the conflict. Any new writer of either column has to enforce the pair.

## CLI (`cli/`)

`CLI.py` inherits from `ApiCaller` and provides `ban`, `unban`, `bans`, `plugin_list` and the per-plugin `custom` commands. It reaches the database and Redis directly for cache operations. Entry point: `cli/main.py`, wrapped by `helpers/bwcli`, installed to `/usr/bin/bwcli` by the Linux packaging.

## Runtime Gotchas

- **`_db_session` is not reentrant.** It yields the shared scoped session and its `finally` calls `session.remove()`, so a nested `with self._db_session()` closes the session the outer block holds: everything it loaded becomes detached (the next lazy load raises `DetachedInstanceError`) and anything pending is discarded. Never call another session-opening method from inside a session — resolve the value first and pass it in, or pass `session=` where the callee accepts one. This bit `renew_self_signed_certificate`, which resolved the encryption keyring inside its own session; on a stock install (no `CERTIFICATE_ENCRYPTION_*` env) that read opens a session, `deploy-certificates` died on every run, and `certificates_changed` stayed set forever. The unit tests missed it because they all configure the env keyring; `tests/unit/db/test_certificates.py::test_renew_works_without_an_environment_keyring` covers the fallback now.
- Custom config types include `default_server_http` but **no** `default_server_stream`.
- Template rendering and API fan-out use process and thread pools — keep callables pickleable where a process pool is involved.
- Connection pooling is `QueuePool` on every engine; SQLite runs in WAL mode.

## Commands

```bash
pre-commit run --all-files
./tests/scripts/test.sh docker core dev <category>   # see tests/AGENTS.md
```
