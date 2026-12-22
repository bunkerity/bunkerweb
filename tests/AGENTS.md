# AGENTS.md

Agent guide for `tests/`. This is the canonical guide for this directory; `CLAUDE.md` here is a pointer to it.

## Read First

- Root: [quick guide](../AGENTS.md#fast-start) and [architecture](../ARCHITECTURE.md#architecture)
- **[README.md](README.md)** — the full integration-framework manual: writing specs, per-integration overrides, running locally, stack shape, CI. This guide orients; that one explains.
- **[unit/README.md](unit/README.md)** — the pytest suite: venv setup, the engine matrix, the `api_app` lane, the coverage gate.

## The Two Suites Share No Tooling

| Suite                  | Path                  | What it is                                                                                                                          |
| ---------------------- | --------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| Unit                   | `tests/unit/`         | Fast pytest over the Python layers, multi-engine (SQLite / PostgreSQL / MariaDB / MySQL). Own venv (`.venv-unit`), own requirements |
| Integration / API / UI | `tests/` (this level) | YAML specs validated by Pydantic models, executed by Python runners, orchestrated from shell                                        |

```bash
# Unit
python3 -m venv .venv-unit
.venv-unit/bin/pip install --require-hashes -r tests/unit/requirements.txt
.venv-unit/bin/pytest                                   # SQLite
.venv-unit/bin/pytest --db-engines=sqlite,postgresql,mariadb   # full matrix, see unit/README.md
BW_TEST_MYSQL_URI=mysql://bw:bw@127.0.0.1:3308/bw_test .venv-unit/bin/pytest --db-engines=mysql   # MySQL is its own id, see unit/README.md

# Integration
python3 -m venv .venv-tests
.venv-tests/bin/pip install --require-hashes -r tests/requirements.txt
source .venv-tests/bin/activate                         # the shell scripts call bare `python3`
export BW_TESTS_ETC=/tmp/bunkerweb-tests/etc            # keep generated env files off a real install
./tests/scripts/test.sh docker core dev headers         # <integration> <type> <release> <category>
```

`test.sh` chains `build.sh` then `run.sh`; the other scripts in `tests/scripts/` are the stack lifecycle (`start`, `stop`, `restart`, `wait`, `log`) plus the `before/` and `after/` hooks.

## Writing a Spec

One YAML file per subject under `core/`, `api/`, `ui/`. Each file declares actions; an action's `type` selects both the Pydantic model that validates it and the handler that runs it. Per-integration overrides live inside the action (`Docker:`, `Linux:`, …), where a `null` value **deletes** the inherited key rather than overriding it.

Adding a core action type is four edits — a model in `models/`, a handler in `core_handlers/`, an export in `core_handlers/__init__.py`, a dispatch branch in `core.py`. A UI step is three — model in `models/ui/`, handler in `ui_handlers/`, dispatch in `ui.py`.

**Nothing rejects a key a model does not declare — Pydantic drops it.** A misspelt or invented field means the assertion you thought you wrote never runs. The current action types are listed in the README; the models directory is the authority.

## Gotchas

- **Part of `tests/unit/ui/` skips without `domino`, and a skip is not a pass.** Those files run the real page scripts under `node` over a `domino` document (a DOM implementation for Node), and each DOM test skips with `node and a domino package are required (BW_TEST_DOMINO)` when `node` is not on `PATH` or the package directory is missing. A green run without it never exercised that half. Give the tests a package one of two ways: set `BW_TEST_DOMINO` to the package directory (any directory `node` can `require`, e.g. `node_modules/@mixmark-io/domino`), or install it as `node_modules/domino` at the repository root, the default the tests look for. Check that the skips are gone with `BW_TEST_DOMINO=<dir> .venv-unit/bin/pytest tests/unit/ui -q -rs`: the `-rs` summary lists every remaining skip with its reason. `unit-tests.yml` installs neither node packages nor `domino`, so CI skips these tests unless that workflow gains the install step.
- **The legacy harness is gone.** `tests/main.py`, the `*Test.py` classes, `tests/examples/*.json` and `legacy-requirements.{in,txt}` were deleted once the Swarm arm and Linux example mode landed. `staging-tests.yml` was its only caller; wave 11 deleted that file too and gave `staging.yml` its own `parse-tests-*` / `run-*-tests-*` jobs instead, the same shape `1.7-dev.yml`/`dev.yml` already use — see `tests/README.md`'s "The legacy harness (deleted)" for what that recovers (4 of the `staging:` block's 9 Linux distros — the 256-job matrix cap rules out all 9, see below) and what it permanently does not (real domains / real Let's Encrypt certs — no code path in this framework takes a runtime domain, see below). `staging-create-infra.yml` and `staging-delete-infra.yml` (the terraform+ansible provisioning that registered the `bw-docker`/`bw-autoconf`/`bw-linux` self-hosted-runner labels) were deleted alongside it — those specific labels are unreferenced anywhere now, not because the framework has no self-hosted runners at all: `integration-tests.yml`'s `setup` job still runs on `[self-hosted, fireactions]` for every arm, staging included. `tests/scripts/test.sh` is the entry point; the `core.py` / `api.py` / `ui.py` runners below it can be driven directly for a single spec, but nothing else orchestrates a run.
- Example stacks are covered by `core/example-*.yml`, one spec per `examples/<name>/` directory, with the `example:` key naming the directory to deploy. The assertions live here, not in the example folder, so user-facing documentation carries none. Two arms are deliberately not covered — `nextcloud` and `wordpress` on Linux — and each spec says why in its `integrations:` block.
- **`linux-build.yml` no longer pushes a `<distro>-tests` image.** It used to (`ghcr.io/bunkerity/<distro>-tests:<release>`), gated behind a `TEST` input every pipeline passed `true`, but the sole consumer was the deleted staging arm — the Linux integration has always built its systemd runtime locally (`integration-tests.yml`, `docker build -f tests/linux/Dockerfile-<distro>`). Removed in wave 11, along with the now-dead `TEST` input, the ghcr login step, and `packages: write` on every caller's `build-packages` job (`1.7-dev.yml`, `dev.yml`, `ui.yml`, `staging.yml`, `release.yml`) — none of them write to a package registry through this workflow any more.
- **The Linux arm runs one distro — except from `staging.yml`, which runs 4.** `1.7-dev.yml`/`dev.yml`/`ui.yml` pass `--dev` and get `utils/integrations.yml`'s `dev:` block, `ubuntu/noble` alone; that is by design, they gate merges, not publishes. `staging.yml` (wave 11) omits `--dev` and reads the `staging:` block's 9 live distro rows, but then filters down to 4 (`ubuntu/noble`, `debian/bookworm`, `el/9`, `fedora/44`) in its `parse-tests-core` job — GitHub caps a single job's matrix at 256 entries, and 9 distros × the core spec count already exceeds that. See the comment there for the exact filter and the ceiling before it needs revisiting.
- **A healthy stack is not a configured one.** The scheduler queues `push-configs` and returns, so `wait.sh` waits for the worker to report that job done before any action runs. `wait_config.py` additionally requires the scheduler's change flags to be clear — `certificates_changed` is in that list because a certificate provider and `deploy-certificates` race in the same batch.
- **Every framework-managed current stack carries bunkerweb, scheduler, API, worker and broker.** Docker examples provide their own stack, and pre-1.7 upgrade stages do not use this topology. Drop one from a current framework-managed stack and it still boots, runs zero jobs, and passes any test that never needed one. All-in-one is exempt — its entrypoint enables the worker and forces the API on by itself.
- The job broker is **not** the WAF datastore Redis; 1.7 split those roles and core specs assert on datastore keys.
- `database` actions run their SQL in the API container: the scheduler image lost `sqlite3` when the database clients moved to the API, and both mount the same volume.
- **Do not edit anything under `tests/scripts/` while a run is in flight.** Bash reads a script incrementally by byte offset, so an insert above the current point shifts the rest of the file and the running shell dies on a syntax error that is not in the file. The verdict up to that point is still valid; the final `All tests passed` and the exit code are not.
- Every compose file under `tests/docker/` and `tests/misc/docker/` shares one implicit compose project, so a `down` targets the project, not the file — and the end-of-run cleanup adds `--remove-orphans`. Give a new compose file an explicit top-level `name:` if it must be torn down on its own.
- Some actions address a container by name from the runner (`bunkernet` talks straight to its custom API). CI appends `tests/misc/conf/dnsmasq.hosts` to `/etc/hosts`; read that file before doing the same locally — it maps bare names like `redis` and `valkey` system-wide.
- **The `bunkerweb` test container logs through Docker's syslog driver to `udp://10.20.30.254:514`, so the syslog sink must be up for every spec.** `tests/scripts/build.sh` starts `tests/misc/docker/syslog.yml` for every integration except Linux and All-in-one, whatever the spec holds. With nobody answering, Docker's log copier stalls on each line it cannot send, the container's stderr pipe fills and the NGINX workers block in `pipe_write`: requests hang (`curl` code `000`) and the spec fails or stalls for a reason that looks unrelated (`redis;cluster_slot_migration`: 151 of 151 worker samples in `pipe_write` without the sink, 0 with it). Only the crowdsec specs used to start it. Pinned by `tests/unit/tests_framework/test_syslog_sink_always_up.py`.
- **A stale app tree left in the host's `/var/www/html` by an old example-stack run collides with a fresh one.** Every harness container bind-mounts it (`tests/docker/docker-compose.bunkerweb.yml` and the scheduler/worker/all-in-one files alongside it) additively — `tests/scripts/utils.sh` already documents that the mount "never deletes what is already there" — so a leftover WordPress install, for instance, turns `/wp-admin` into a real directory nginx redirects with a `301` before the fresh container's app is ever reached (`AssertionError: /wp-admin: 301` on `admin_interface_probe`). Clearing it needs a privileged move/delete under `/var/www`, which is a host change to report, not something a lane does from inside a run.

## CI

`.github/workflows/integration-tests.yml` is the reusable entry point, taking `TYPE`, `TEST` (`INTEGRATION;ARCH;RUNS_ON;TEST`) and `RELEASE`. `utils/integrations.yml` maps each integration and architecture to a runner. Swarm rows sit at `TODO`; ARM is disabled on purpose (a matrix would hold an on-demand ARM node for a whole run).
