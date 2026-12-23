# BunkerWeb tests

Two suites live here. They share no tooling.

| Suite | Path | What it is |
| --- | --- | --- |
| Unit | `tests/unit/` | Fast pytest suite over the Python layers, multi-engine. Own venv, own requirements. See [`unit/README.md`](unit/README.md). Nothing below touches it. |
| Integration / API / UI | `tests/` (this level) | YAML specs validated by Pydantic models, executed by Python runners, orchestrated from shell. |

The integration framework came from `bunkerity/bunkerweb-tests`, snapshot **`23c77b1`**
(2026-07-15) plus its uncommitted working tree. Product, specs and CI now move at one
commit. The old repository keeps its history; we imported a snapshot, not a rebase.

## Writing a test

One YAML file per subject: `core/*.yml`, `api/*.yml`, `ui/*.yml`. Each file declares
actions. Each action carries a type, and that type picks both the Pydantic model that
validates it and the handler that runs it.

```yaml
# tests/core/headers.yml
actions:
  check_headers:
    type: header
    url: "http://www.example.com"
    method: "HEAD"
    response_headers:
      Server: null # null asserts the header is absent
```

Per-integration overrides live inside the action (`Docker:`, `Linux:`, …). A `null` value
deletes the inherited key instead of overriding it. Set `integrations: "all"` or list the
ones you want.

Core actions accept these types: `string`, `status`, `header`, `url`, `database`, `bwcli`,
`redis`, `tool`, `ssl`, `xpath`, `cookie`. UI steps: `setup`, `login`, `access`, `click`,
`send_keys`, `find`, `refresh`, plus the service, instance and global-config CRUD steps.

Adding a core action type takes four edits: a model in `models/`, a handler in
`core_handlers/`, an export in `core_handlers/__init__.py`, a dispatch branch in `core.py`.
A UI step takes three: model in `models/ui/`, handler in `ui_handlers/`, dispatch in
`ui.py`.

### Testing an example

A spec can put an `examples/` stack under test instead of one the framework composes.
Add `example: <name>` at the top of a core spec and the runner deploys
`examples/<name>/docker-compose.yml` as a user would, then asserts against it:

```yaml
example: php-singlesite

integrations:
  - "Docker"

actions:
  serves_the_php_app:
    type: string
    url: "https://www.example.com"
    verify_ssl: false
    string: "Hello World"
```

The example is copied to `/tmp/example-stack` before anything is rewritten, so the
directory you ship stays untouched. The copy gets the images built from this commit and
a scheduler forced onto Let's Encrypt staging with BunkerNet, DNSBL and the anonymous
report off. If the example ships a `setup-<integration>.sh`, the runner executes it from
the copy first, and the matching `cleanup-` script at teardown — several examples fix a
web root's ownership or install a Helm chart there, and skipping that step gets you a
stack that boots and serves nothing.

Which file gets deployed depends on the integration, and so does what it replaces:

| Integration | File | Deployed |
| --- | --- | --- |
| Docker | `docker-compose.yml` | Replaces the framework's stack — the example ships BunkerWeb itself |
| Autoconf | `autoconf.yml` | On top of the framework's stack — the example ships applications and their `bunkerweb.*` labels |
| Kubernetes | `kubernetes.yml` | On top, same idea, through `kubectl apply` |

Linux has no example mode: it installs a package into a systemd container rather than
deploying a compose file.

On Docker the example owns the stack, so anything the runner does to "the stack" has to
be routed to its compose project (`example-stack`) instead of the framework's files —
restarts, teardown, log dumps. Miss one and the symptom lands somewhere else entirely: a
restart against the framework's composes fails with `container name "/bw-scheduler" is
already in use`, and a log dump against them prints empty sections under every heading.
The framework's own `bw-db` network is skipped for the same reason — it claims
10.10.10.0/24, which `examples/proxy-protocol` wants for its `net-proxy`.

Three traps came over with the example scenarios the deleted legacy harness used to run.
That harness casefolded both sides of a string assertion, it used `requests` and followed
redirects, and it never verified TLS; this framework does none of that by default. The
migrated assertions in `core/example-*.yml` therefore carry `ignore_case: true`, `follow_redirects: true` and
`verify_ssl: false`. The last one is not optional on an example stack: the domains only
resolve through the framework's dnsmasq, Let's Encrypt can never issue for them, and
BunkerWeb serves its self-signed fallback. Write new specs without the first two: assert
the case a page actually returns, and let a redirect be a redirect.

A request that carries a body gets `Content-Type: application/x-www-form-urlencoded`
unless the spec sets one. `requests` did that; `httpx` does not, and CRS rules 920340 and
920640 turn a bodied request without the header into a 403 long before it reaches what
the spec is testing. Set `Content-Type: null` to send it bare on purpose.

Nothing rejects a key a model does not declare — pydantic drops it. A misspelt or
invented field means the assertion you thought you wrote never runs.

## Running locally

You can run the whole thing on a workstation. No pipeline, no self-hosted runner.

You need Docker, `redis-cli` (`apt install redis-tools`) and Python 3.13.

```bash
python3 -m venv .venv-tests
.venv-tests/bin/pip install --require-hashes -r tests/requirements.txt

# The shell scripts call bare `python3`, so activate the venv rather than
# calling its interpreter by path — otherwise parse.py runs against the system
# interpreter and dies on `cannot import name 'DockerClient' from 'docker'`.
source .venv-tests/bin/activate

# Keep generated env files away from a real installation (see below)
export BW_TESTS_ETC=/tmp/bunkerweb-tests/etc

# Build what is missing, then run
./tests/scripts/test.sh docker core dev headers
```

Some actions address a container by name from the runner rather than through BunkerWeb —
`bunkernet` talks straight to `http://custom-api:8000`. CI resolves those by appending
`misc/conf/dnsmasq.hosts` to `/etc/hosts`; do the same locally, or that spec fails with a
connection error while everything else passes:

```bash
sudo tee -a /etc/hosts < tests/misc/conf/dnsmasq.hosts
```

Read the file first. It maps bare names — `redis`, `valkey`, `crowdsec`, `php-fpm` — to
10.20.30.x, system-wide, which is fine on a throwaway CI host and less fine on a workstation
that uses those names for something else.

**Do not edit anything under `tests/scripts/` while a run is in flight.** Bash reads a script
incrementally, by byte offset, so an insert above the point it has reached shifts the rest of the
file under it and the running shell dies mid-command on a syntax error that is not in the file
(`run.sh: line 234: syntax error near unexpected token 'fi'` while `bash -n run.sh` is clean).
The spec's own verdict up to that point is still valid; everything after it — the final
`All tests passed`, the exit code — is not.

`BW_TESTS_ETC` roots the generated `variables.env`, `api.env`, `worker.env` and `ui.env`.
It defaults to `/etc/bunkerweb`, which suits a throwaway CI host. On a machine that has
BunkerWeb installed, that default overwrites your real config, so export the variable
before you run. The compose fragments read the same variable and follow, and the Linux
container bind-mounts it onto its own `/etc/bunkerweb`, so the packaged BunkerWeb reads
the files the runner writes.

`UI_HOST_PORT` (default `7000`) is the host port the `ui` stacks publish the web UI on. Nothing
in the suite drives it — every spec reaches the UI through BunkerWeb, and `UI_HOST` stays
`http://bw-ui:7000` on the internal network — but any host process already holding 7000 makes
the whole `ui` type fail at boot with `address already in use`. Export `UI_HOST_PORT=7001` (or
anything free) on such a machine.

On the Kubernetes arm the same variable moves the `127.0.0.1:<port>:30070` publish the cluster is
created with, so a machine running an AirPlay receiver (uxplay and friends listen on 7000) can still
create a cluster. It has to be set for the whole run, not just the `ui` type: the port list is
applied once, when `minikube start` creates the node, and port publishes cannot be added to a
running cluster afterwards. `build.sh` checks every host port in that list before starting and names
the process holding any of them, rather than letting docker fail on the first conflict 45 seconds in
and leave a half-created node behind.

**A bare container name will not fail loudly on a workstation — it will hang.** Actions the
runner dials must use a `*.example.com` name (answered from `/etc/hosts`) or a published port on
`127.0.0.1`, never a bare name like `custom-api`. The suite expects dnsmasq to answer those, but the
runner asks the host's own resolver, and any `search` domain in `/etc/resolv.conf` turns the bare
name into an FQDN in someone else's zone. If that zone answers wildcard — as the author's did —
then *no* bare name can ever return NXDOMAIN: `custom-api`, `app1` and
`definitely-not-a-real-host-xyz9` all resolve to a real host, the connection is attempted, and the
action dies on a ten-second timeout that looks like anything except DNS. `ActionData.check_url` now
rejects these at parse time, and the same check covers `tool` arguments and `script` argv. Settings
in `config` are exempt on purpose: those are resolved inside the container network, where dnsmasq is
authoritative and a bare name is correct.

That guard is parse-time rather than a note because the same mechanism had already bitten this suite
once, one layer down. `misc/conf/coredns.conf` carries a block whose comment describes it exactly —
ndots:5 search-path escapes falling through to the host's upstream resolver, "e.g. dedyn.io wildcard
DNS", resolving in-cluster service names to public IPs and stopping nginx from starting. It arrived
with the framework in `71247ab38`, diagnosed and fixed for CoreDNS, while the runner-side path stayed
open and failed months later in `bunkernet` for the same reason. A comment fixing one config file did
not generalise to the next occurrence; a validator that refuses the shape does.

**A running Kubernetes arm and any other arm are mutually exclusive on one workstation.** The
minikube node publishes `127.0.0.1:80` and `127.0.0.1:443`, fixed at node creation, and Docker,
Linux, Autoconf and All-in-one all want the same two ports. Starting one of those while the cluster
is up fails 45 seconds in with `Bind for 127.0.0.1:80 failed: port is already allocated`, and the
aborted start then runs a full clean that takes the framework's state Redis with it — so the last
line on screen is `Could not connect to Redis at 127.0.0.1:6390`, which points nowhere near the
cause. There is nothing to configure around this: two arms that both want the standard HTTP port
cannot share it. Run `minikube stop` first — it frees both ports and keeps the node, so coming back
is one `minikube start` rather than the full re-create `minikube delete` would cost.

Outside CI (`IN_CICD` unset), `build.sh` builds any missing `bunkerity/<image>:tests` from
the Dockerfiles in this checkout. It reuses an image that already exists, so the second run
starts in seconds. Delete an image when you want it rebuilt. The framework starts its own
state Redis from `misc/docker/redis.yml`, on **127.0.0.1:6390** rather than the default 6379:
the Linux integration runs `network_mode: host` and BunkerWeb itself now pulls in `redis-server`
as a package dependency, so a state Redis on 6379 collides with the product's own broker and the
Linux stack refuses to start. `TESTS_REDIS_PORT` overrides it; the scripts go through the
`redis_cli` wrapper in `scripts/utils.sh` and the Python entry points read the same variable.

Running specs back to back locally is where CI and a workstation diverge. CI gives every spec
a fresh runner; here they share one Docker daemon, and the SQLite database lives in the
`bw-storage` volume, which `start.sh` creates outside any compose project — so Docker Compose 5
refuses to delete it on `down -v`. `build.sh` therefore removes it before each Docker or
Autoconf spec, and `cleanup_stack` after it and on a `full_clean` (a restart inside a spec
keeps it). `build.sh` also removes `bw-data`, the database server volume that a killed run
leaves behind. If you call `start.sh` by hand instead,
remove it yourself between specs (`docker volume rm -f bw-storage`), or the next stack boots on
the previous spec's global settings and bans: a run that set `REDIS_HOST=valkey` leaves the
following API answering 500 to every `/ping` while it waits on a container that is gone.

Once a stack is up, you can drive narrower loops:

```bash
.venv-tests/bin/python tests/parse.py core --integration Docker   # what would run
.venv-tests/bin/python tests/generate.py Docker core "headers;check_headers" --dev
.venv-tests/bin/python tests/core.py "headers;check_headers" Docker
HEADLESS=1 .venv-tests/bin/python tests/ui.py "panel;login" Docker
```

`parse.py` emits one matrix entry per spec file. For Docker that is **68 core, 9 api and 7
ui** entries (measured 2026-09-01; re-measure rather than trusting this line). The migration
conception recorded 37/8/7. core reaches 68 as 47 plain specs — the conception's 37 plus the
arms added since — and the 21 `example-*` specs that replaced the legacy harness's example
scenarios; the other four are single-arm and so absent from the Docker matrix — three
Kubernetes-only, plus `example-autoconf-configs` on Autoconf. api gained `instances-validation`, which arrived with the source working tree.

An `xpath` or `ui` action drives Firefox through Selenium, and `core_handlers/selenium_common.py`
looks for the driver at `./geckodriver` or `/usr/local/bin/geckodriver` — nowhere else. CI installs
Firefox and geckodriver explicitly; a workstation whose only Firefox is the snap fails with
`NoSuchDriverException`, so symlink your driver into the repo root (it is gitignored, as is the
`geckodriver.log` the framework writes there on every browser action).

**`restart_stack: false` on an action does not exempt that action from a fresh config** — the
field controls whether the *next* action's config gets applied before its own assertion runs,
not the current one (see `action.py`'s docstring). Copy it onto every action in a spec (as
`customcert.yml`/`bans.yml` do, where it is safe because those specs never change a setting
mid-file) and only the very first action's config ever takes effect: a later assertion expecting
a changed setting gets the *previous* value, because the new setting was written to
`variables.env` but the scheduler was never told to reload before the request fired. Leave it at
the default `true` unless an action's own config specifically must wait for a later one.

**An nginx variable inside a `config:` value needs its `$` doubled.** A setting like
`LOG_FORMAT: "CITYPROBE=[$bw_city]END"` lands in `variables.env`, which reaches the scheduler
container through Compose's `env_file:` — and Compose interpolates `$VAR` in an env file exactly
like it does in the compose YAML itself. A single `$bw_city` is silently swallowed (no such
Compose-level variable exists), so nginx's own `log_format` directive never sees the variable
reference at all. `docker compose` does warn (`The "bw_city" variable is not set. Defaulting to
a blank string.`) during the push, but nothing surfaces that warning into the test's own
pass/fail output, so the symptom just looks like the plugin never populated the variable.
Compose's own escape (`$$` → literal `$`) is what survives the trip: write
`"CITYPROBE=[$$bw_city]END"` for any setting value that must reach nginx carrying a literal `$`.

## Stack shape since 1.7

The scheduler stopped running jobs. It posts them to the API, the API queues them on a
Valkey broker, and `bw-worker` executes them. Every stack therefore carries bunkerweb,
scheduler, API, worker and broker, whatever the test type. Drop one of them and the stack
still boots, runs zero jobs, and passes any test that never needed one.

The job broker stays separate from the WAF datastore Redis. 1.7 split those two roles, and
core specs assert on datastore keys.

`database` actions run their SQL in the API container. The scheduler image lost `sqlite3`
when 1.7 moved the database clients to the API, and both mount the same `bw-storage`
volume, so the query reaches the same file.

All-in-one is exempt: its entrypoint enables the worker and forces the API on by itself.

That split also means a healthy stack is not a configured one. The scheduler queues
`push-configs` and returns, so `wait.sh` waits for the worker to report that job done
before any action runs. Without it a spec asserts against the previous action's
configuration and fails for reasons that have nothing to do with what it tests.

Job runs going quiet is not the whole signal either, which is why `wait_config.py` also
requires the scheduler's change flags to be clear. `certificates_changed` is in that list for
a specific race: a certificate provider (`self-signed`, `custom-cert`, `letsencrypt`) and the
`deploy-certificates` job that materializes its decisions are dispatched in the same batch and
run in parallel, so the deploy usually wins and ships material the provider is about to
detach. The provider raises the flag, the scheduler re-dispatches the deploy alone, and only
then does the service stop serving the old certificate — a spec that turns
`GENERATE_SELF_SIGNED_SSL` off and asserts on plain HTTP gets a 301 to HTTPS until that
second pass lands.

Every compose file under `tests/docker/` and `tests/misc/docker/` runs in the same implicit
compose project (`docker`, from the directory name), so `docker compose -f <one>.yml down` targets
the project rather than that file — and the end-of-run cleanup adds `--remove-orphans`, which
takes down everything else in it, including the framework's own state Redis on 127.0.0.1:6390.
That is where the `Could not connect to Redis` lines at the end of a run come from. Give a new
compose file an explicit top-level `name:` if you need it to be torn down on its own.

The Redis and Valkey containers are started once and reused: `start.sh` runs `docker compose up`
only when no such container exists, so an action that changes `/tmp/valkey.env` (a password, a
user, TLS) reaches a server still running the previous action's configuration unless the action
before it asked for a `full_clean`. `generate.py` also empties `/tmp/valkey-acl` on every action
and writes the ACL file only for an action that declares a `user:`, so the entrypoint passes
`--aclfile` only when the file is actually there — without that guard, the first action to
recreate the container without a user aborts valkey at startup and nothing listens on either
port.

A `redis` action with `cluster: true` runs against a three-master Redis Cluster
(`misc/docker/redis-cluster.yml`, no replicas). The nodes sit on `bw-universe` at fixed addresses
(`10.20.30.81-83`, named `redis-cluster-1..3` in `dnsmasq.hosts`) and announce those addresses, which
is what `CLUSTER SLOTS` returns to BunkerWeb. `redis-cluster-init` forms the cluster and exits;
`start.sh` waits for `cluster_state:ok`. The runner reaches the nodes through the published ports
`127.0.0.1:7001-7003` (`cluster_port` is the first), remapped from the announced addresses, runs the
query on every primary, and `cluster_owner: N` asserts that node N holds every key of `keys`. A cluster
needs `REDIS_DATABASE: "0"`. The stack exists on the Docker-network arms only (Docker, Autoconf,
All-in-one); Linux, Swarm and Kubernetes have no cluster manifest.

`bw-api` publishes `127.0.0.1:8888`, which the nine `api/*.yml` specs address directly. Anything
else that wants a host port has to avoid it — CrowdSec used to take 8888 and now publishes 8889
(`misc/docker/crowdsec.yml`, with the Linux `CROWDSEC_API` override following it), because docker
refuses to start the container with "port is already allocated". CrowdSec also downloads its whole
hub before reporting healthy, so `generate.py` raises the health timeout to 300s for any spec that
carries `crowdsec_config`.

The Docker stacks publish every port on `127.0.0.1` only, the copy of a deployed example included: on a
host with a public address, scanners reached a stack's `:80` and changed what a spec asserted on. The
Swarm stacks are the exception, because `docker stack deploy` cannot bind a host address.

## The ui specs and the settings panes

A service or the global configuration has two panes since the settings monolith was split:
**compose** (a shelf of plugin on/off toggles) and **raw** (an ACE editor holding the whole
`KEY=value` document). The easy and advanced panes are gone, and per-plugin editing moved to
`/services/<service>/plugins/<plugin>` and `/global-settings/plugins/<plugin>`.

`ui_handlers/services.py` drives **raw** for every value round-trip: it posts the same keys
through the same route as compose, and a text document is a steadier target than one widget per
setting. Two consequences worth knowing before writing a `ui` spec:

- The compose shelf and the per-plugin pages have **no coverage**. Settings are verified end to
  end, the compose UI itself is not.
- The pane is selected by URL (`?mode=raw`), not by clicking a tab. On `/services` and
  `/global-settings` those pills are links on purpose — both panes re-render from the database on
  navigation, so an unsaved twin cannot exist.
- A multiline value (a PEM block in a `file` setting) cannot go through raw here: the handler
  parses one key per line and would rewrite such a value as its first line alone.

Three more traps a `ui` spec hits sooner or later, all handled in `utils/ui.py` and `ui.py`:

- **The window is sized explicitly (1920x1080), never maximized.** Headless Firefox maximizes to
  the virtual screen (1366x768), which undoes the `--width/--height` given to the binary. At that
  width DataTables Responsive folds the right-hand columns into child rows, so every row-action
  button is in the DOM but `display: none` and no click can reach it. `assert_button_click`
  expands the collapsed parent row (`td.dtr-control`) before retrying, so a narrow viewport is
  recoverable rather than fatal.
- **`assert_button_click` re-resolves its selector on every attempt for 10 seconds.** These pages
  redraw themselves (Responsive recomputes on resize and on tab switch), so a node found once is
  regularly detached or momentarily unclickable by the time the click lands. It ends the run when
  the budget expires; the one call site that wants the exception instead — the wizard's optional
  confirm-DNS step — passes `error=True`.
- **`data-i18n` lives on a button's inner `<span>`, never on the `<button>`** (see
  `components/button.html`), and a DataTables colvis entry renders as `"4. <span>Method</span>"`.
  Match the span, not the button's own attributes or its whole text.
- **A toolbar collection entry is the `<a class="dropdown-item">` inside `<li class="dt-button">`**,
  and `contains(@class, "dt-button")` also matches the toolbar's own `div.dt-buttons` — which sits
  earlier in the document, so a loose selector clicks *that*, the click does nothing, and the step
  still reports success. Anchor these on
  `//div[contains(@class, "dt-button-collection")]//a[contains(@class, "dropdown-item")]`.
- **`type: find` proves an element is in the DOM, never that it can be clicked.** The onboarding
  drawer — `offcanvas-end`, 400 px of fixed overlay with no backdrop — used to auto-open on the
  first page a session rendered and sat on that page's toolbar. Every `find` in every ui spec
  stayed green throughout, because the buttons were findable the whole time; only the click reds,
  and only on the page that happens to click. The assertion that catches it is `by: js`: the
  expression returns the node only when `document.elementFromPoint` at its centre resolves back
  to it, and `find` ends the run when the expression returns null. `first_run_cta_receives_click`
  in `ui/instances.yml`, `ui/services.yml` and `ui/configs.yml` is that guard, and it checks
  `#onboarding-button` first so it cannot pass vacuously on a session where the walkthrough is
  not rendered at all. A visibility or `is_displayed()` check is **not** a substitute — both were
  green during the defect.

### Browser console errors and empty tables

After every step `ui.py` drains the browser's console and fails the spec on any `error` entry
(`console.error` or an uncaught exception) that `ui_handlers/console_allowlist.yml` does not allow.
`TESTS_UI_CONSOLE` picks the behaviour:

| Value  | Effect                                                                                       |
| ------ | -------------------------------------------------------------------------------------------- |
| `fail` | an error outside the allow-list fails the spec, with the step and the page URL in the message |
| `log`  | the same errors are logged (`CONSOLE ERROR spec=… step=… page=…`), the spec is not failed     |
| `off`  | no console capture at all                                                                     |

The default is `log` (a typo in the value stops the run). To build or extend the allow-list, run the specs
in `log` mode with `TESTS_UI_CONSOLE_REPORT=<file>` set: every error is appended there as one JSON line
(spec, step, page, source, text, allowed). Each allow-list entry needs a `pattern` (a regex searched in the
message), an optional `page` regex and a `reason`; a message that merely varies (a port, an id) wants a
regex, not a copy of one run.

Firefox has no `get_log("browser")`. The runner starts the session with WebDriver BiDi and subscribes to
`log.entryAdded`, which sees errors raised while a page loads, across navigations and in every tab.
An injected `window.onerror` listener does not: it only exists once the page has loaded and is lost on the
next navigation. A failed resource load or a certificate error is a network event, not a console entry, so
it does not show up here.

A page step (`access`, `access_page`) takes an optional `expect_rows`: a table id, or a list of ids
(`expect_rows: "instances"`). The step waits up to 20 s for each table to be displayed (no `d-none` on it or an
ancestor) and hold at least one data row (the DataTables "No data available" placeholder is not a row) and fails
when it does not. A table the server rendered with rows but that stays hidden fails. It is an assertion of its own,
whatever `TESTS_UI_CONSOLE` says. Use it only on a page whose table is never empty on a fresh stack (`instances`,
`services`).

## Integrations

Docker, Linux, Autoconf, Kubernetes, All-in-one. `utils/integrations.yml` maps each
integration and architecture to a runner. The values are JSON and feed `runs-on` directly.

- **Swarm**: a real per-spec arm, deliberately opt-in. `tests/parse.py`'s `OPT_IN_ONLY`
  routes a spec there only when the spec names `Swarm` by name, so `integrations: "all"`
  cannot enrol seventy specs in an arm none of them has ever run on. Widening it is a
  one-line deletion once the catalogue has been proven against a real swarm.
- **ARM**: disabled. The builds provision an ARM node on demand (`create-arm.yml`, buildx
  over SSH, then `rm-arm.yml`). A test matrix would hold that node for a whole run instead
  of one build, so we priced it out rather than enabling it by default.

## CI

`.github/workflows/integration-tests.yml` is the reusable entry point. It takes `TYPE`,
`TEST` (`INTEGRATION;ARCH;RUNS_ON;TEST`) and `RELEASE`. `1.7-dev.yml`, `dev.yml`, `ui.yml`
and `staging.yml` each parse the specs, then fan out one job per integration.
`container-build.yml` publishes the images under their `-tests` names and the workflow
retags them to what the stacks reference.

`tests/parse.py "core"|"api"|"ui"` is invoked from four workflows. `1.7-dev.yml` (`core` and
`api`), `dev.yml` (`core`) and `ui.yml` (`ui`) all pass `--dev` and read
`utils/integrations.yml`'s `dev:` block — `ubuntu/noble` alone on Linux, every other
integration a single `ubuntu-latest` row. `staging.yml` (`core` and `api`) is the one caller
that does **not** pass `--dev`: it reads the `staging:` block instead, which is identical to
`dev:` for every integration except Linux, where it carries 8 live distro rows (`el/8`, `el/9`,
`el/10`, `fedora/44`, `ubuntu/noble`, `ubuntu/jammy`, `debian/bookworm`,
`debian/trixie` — aarch64/arm64 stay `TODO`). This is deliberate: `staging`/`fix-cve` publish
to Docker Hub, ghcr and packagecloud, so that pipeline runs a wider Linux spread than the dev
pipelines. GitHub caps a single job's matrix at 256 entries, and 9 distros × the framework's
"all"-eligible core specs (42 at the time of writing) is 378 — too many for one job — so
`staging.yml` filters the parsed `Linux_tests` list down to 4 of the 9 distros
(`ubuntu/noble`, `debian/bookworm`, `el/9`, `fedora/44`: one current release per package
family/arch) before fanning out. Every core spec still runs on both `dpkg` and `rpm`; the
tradeoff is breadth of distros, not breadth of specs. This has headroom to ~64 core specs
before it needs widening again (256 / 4) — see the comment in `staging.yml`'s
`parse-tests-core` job for the exact mechanism and the reduce-or-shard escape hatch.

## The legacy harness (deleted)

`tests/main.py`, the `*Test.py` classes, the `tests/examples/<name>.json` scenario
descriptors and `legacy-requirements.{in,txt}` were deleted once the two gaps that kept them
alive closed: the Swarm arm above, and Linux example mode. `staging-tests.yml` was the only
pipeline that ran them; it briefly ran nothing (wave 10) and was itself deleted in wave 11
once `staging.yml` grew its own `parse-tests-*` / `run-*-tests-*` jobs (the same pattern
`1.7-dev.yml`/`dev.yml` already used) instead of calling out to a separate reusable file.
`staging-create-infra.yml` and `staging-delete-infra.yml` — the terraform+ansible jobs that
provisioned the legacy harness's self-hosted runners — went with it too. This is **not**
because the framework has no self-hosted runners at all: `integration-tests.yml`'s `setup`
job runs on `[self-hosted, fireactions]` for every arm, `staging.yml` included. It is because
the specific `bw-docker`/`bw-autoconf`/`bw-linux` labels the now-orphaned `tests/ansible/`
playbooks registered (their only caller, `tests/create.sh`, has no workflow left that runs
it) are referenced nowhere in the current framework — nothing routes a test to them,
and (see the real-domain paragraph below) nothing in the current framework knows how to test
against a real domain even if it did. Keeping the two infra workflows would have meant
provisioning and destroying four cloud infrastructures on every `staging`/`fix-cve` push for
runner labels nothing used.
`tests/requirements.txt` has always belonged to this framework and is unaffected.

All 25 scenarios have a spec in `core/example-*.yml`, one per `examples/<name>/` directory,
covering the same *integrations* the descriptors declared — plus Linux on `php-singlesite` and
`proxy-protocol`, which the harness never ran there. Two arms were deliberately **not**
carried over, and each spec says so in its `integrations:` block:

- `nextcloud` on Linux and `wordpress` on Linux, still not enrolled as of wave 11. The original
  blocker — no database next to the Linux images' php-fpm — is fixed (`tests/linux/Dockerfile-*`
  now carry `mariadb-server`, and each example's `setup-linux.sh` provisions it). `wordpress`
  looks otherwise ready (its `variables.env` already sets `LOCAL_PHP`/`LOCAL_PHP_PATH`, and
  `mysqli`/`pdo_mysql` are its only hard-required extensions) but has not been run against the
  real harness. `nextcloud` has two more gaps: no image ships `unzip` (its `setup-linux.sh`
  needs it), and `variables.env` sets neither `LOCAL_PHP` nor `LOCAL_PHP_PATH` at all, so the
  Linux integration never hands it a running php-fpm to reach.

The harness never ran a Swarm scenario at all: no descriptor declared `swarm` in its `kinds`,
and `staging.yml`'s matrix only ever passed `docker`, `autoconf`, `k8s` and `linux`.

Two things went with it. One is **partly recovered as of wave 11**: `staging.yml` now runs
Linux specs on 4 distros instead of 1 — `ubuntu/noble` alone was the old "40 specs on one
distro" gap for every pipeline; `staging.yml` now covers both package families
(`ubuntu/noble` + `debian/bookworm` for `dpkg`, `el/9` + `fedora/44` for `rpm`), not the
`staging:` block's full 9-distro spread — the 256-job matrix cap makes running all 9 against
every spec impossible in a single job (see the CI section above). `1.7-dev.yml`/`dev.yml`/`ui.yml`
are unchanged — still `--dev`, still one distro, by design: they gate merges, not publishes.
The other is **not recoverable without new harness code, and is not attempted here**: the
legacy harness tested released artifacts on self-hosted runners against real domains with real
Let's Encrypt certificates
(`ROOT_DOMAIN`/`TEST_DOMAINS_*` env vars consumed only by the deleted `*Test.py` classes — grep
confirms zero references anywhere in the current framework). This framework's domains are the
fixed `*.example.com` names in `tests/misc/conf/dnsmasq.hosts`, resolved by a local dnsmasq
container to `127.0.0.1` or a fixed overlay IP; there is no code path that takes a
runtime-supplied domain, requests a real certificate for it, and serves it from an
internet-reachable runner. Building one would be a new feature, not a CI port. Every current
pipeline, `staging.yml` included, runs local stacks behind dnsmasq with a self-signed fallback.

### Retired per-feature stacks

`core/` used to hold one directory per feature — its own `docker-compose.yml`, its own
`test.sh`, sometimes its own driver and fixture app — beside the `*.yml` specs that replaced
them. All thirty pinned `bunkerity/bunkerweb:1.6.0-beta` and declared no `bw-api` and no
`bw-worker`, so on 1.7 they could not start at all: the scheduler dispatches through the API
and the Celery broker, and neither was in those stacks. Nothing referenced them either — the
`core/example-*.yml` specs cover those stacks now, not `core/<name>/`. Removed, along with
`tests/linux.sh`, which nothing had called for some time.

`core/internalcert/` stayed. It is not a stack: it runs one container with its own volume and
checks a property of the container lifecycle rather than of a configured deployment — the
internal certificates are generated on first boot, served by the listener that owns them, and
survive a restart byte for byte. `core/internalcert.yml` schedules it as a `script` action.

One thing went with the deleted directories and had no replacement: `bwcli ban`, `unban` and
`bans`. The `bwcli` action type was used only for `plugin backup save/list/restore`, and the
`/bans` API specs exercise the HTTP path rather than the CLI — which is not the same path,
since `bans` reads the database first and treats it as the source of truth. `core/bwcli.yml`
covers it now: a global ban and a service-scoped one, each listed back, then both lifted.

Asserting the unban's own success message was not enough: the message is printed by the
command, not derived from the ban store, so it would pass against a `bwcli` that reported
success and removed nothing. The `bwcli` action now takes `not_result` beside `result` —
either one, enforced by the model — and the spec lists the bans back after lifting them and
requires each address to be absent. That is the check that fails if the unban is a no-op.
