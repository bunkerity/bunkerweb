# BunkerWeb unit tests

Fast, isolated pytest coverage for Python components. These tests complement the Docker,
Linux, and orchestration integration suites by checking method-level behaviour without
starting a BunkerWeb stack.

## Setup

Runtime dependencies are normally installed in container images. Use a dedicated virtualenv
for local unit tests:

```bash
python3 -m venv .venv-unit
.venv-unit/bin/pip install --require-hashes -r tests/unit/requirements.txt
```

For UI DOM tests, install Node and run `npm ci --ignore-scripts` in `tests/unit/ui`.
Set `BW_TEST_DOMINO` to the absolute path of `tests/unit/ui/node_modules/@mixmark-io/domino`
before starting pytest. Local runs skip DOM tests when dependencies are absent. Both full-suite
GitHub Actions jobs install the locked package and require Node and the configured directory.

## Running

Default SQLite suite:

```bash
.venv-unit/bin/pytest
```

The `api_app` lane -- separate invocation, separate pins, opt-in by design:

```bash
.venv-unit/bin/pip install --require-hashes -r tests/unit/api_app/requirements.txt
BW_API_APP_LANE=1 .venv-unit/bin/pytest tests/unit/api_app
```

It imports the API's `app` package, which cannot share an interpreter with the UI's -- see
`tests/unit/api_app/README.md`. Without the env var the directory is ignored even when named
explicitly, so `.venv-unit/bin/pytest` above never collects it.

Pure normalization helpers only:

```bash
.venv-unit/bin/pytest tests/unit/common/test_common_utils.py tests/unit/common/test_unit_parser.py
```

Direct 1.7 changed-line coverage gate:

```bash
.venv-unit/bin/pytest tests/unit \
  --cov=src/common --cov=src/api --cov=src/ui \
  --cov=src/autoconf --cov=src/scheduler --cov=src/worker \
  --cov-branch --cov-report=json:coverage.json --cov-report=
.venv-unit/bin/python tests/unit/check_changed_coverage.py coverage.json --fail-under 80
```

SQLite, PostgreSQL and MariaDB matrix:

```bash
docker compose -f misc/dev/docker-compose.test-db.yml up -d --wait
export BW_TEST_PG_URI=postgresql://bw:bw@127.0.0.1:5433/bw_test
export BW_TEST_MARIA_URI=mariadb://bw:bw@127.0.0.1:3307/bw_test
.venv-unit/bin/pytest --db-engines=sqlite,postgresql,mariadb
docker compose -f misc/dev/docker-compose.test-db.yml down
```

`--db-engines` overrides `BW_TEST_DB_ENGINES`. Unconfigured or unreachable optional engines
are skipped.

MySQL is its own engine id (`mysql`, URI in `BW_TEST_MYSQL_URI`), not a spelling of `mariadb`: the
Alembic baseline-chain tests take their chain from the engine id (`mysql_versions` here,
`mariadb_versions` for `mariadb`), and the MariaDB-only tests (`innodb_snapshot_isolation`) skip on it.

Nightly and manual CI runs test `tests/unit/db` and `tests/unit/backup` separately on MySQL 8.4
and 9 with `mysql-client`. For local runs, `docker-compose.test-db.yml` has no MySQL service; start one yourself and add `mysql` to the list:

```bash
docker run -d --name bw-test-mysql --tmpfs /var/lib/mysql -e MYSQL_ROOT_PASSWORD=root \
  -e MYSQL_USER=bw -e MYSQL_PASSWORD=bw -e MYSQL_DATABASE=bw_test -p 127.0.0.1:3308:3306 mysql:9
docker exec bw-test-mysql mysql -uroot -proot -e "GRANT ALL ON *.* TO 'bw'@'%'"   # once the server answers
export BW_TEST_MYSQL_URI=mysql://bw:bw@127.0.0.1:3308/bw_test
.venv-unit/bin/pytest tests/unit/db tests/unit/backup --db-engines=mysql -ra
```

The backup tests need a client pair on `PATH` (`mysqldump` + `mysql`, or `mariadb-dump` + `mariadb`);
a reachable engine without one fails, it does not skip.

## Layout

| Path | Purpose |
| --- | --- |
| `conftest.py` | Source-path setup, engine selection, environment isolation, base DB fixture |
| `fixtures/engines.py` | Engine URI handling, reachability checks, schema reset |
| `fixtures/seed.py` | FK-valid deterministic seed builders |
| `common/` | Shared utility, parser, plugin-extension, and resource-group logic |
| `db/` | Database mixin and persistence behaviour |
| `api/` | API schemas, permissions, routing, and plugin loading |
| `ui/` | UI database methods, configuration validation, helpers, and routes |
| `gen/` | Configurator, Templator, and permission helpers |
| `autoconf/`, `scheduler/`, `worker/` | Orchestration component logic |
| `letsencrypt/`, `linux/` | Provider translation and installer behaviour |

## Conventions

- Tests consuming `db`, `api_db`, or `ui_db` run once per selected engine.
- SQLite uses a fresh temporary file per test. PostgreSQL, MariaDB and MySQL reset the shared test
  schema because database methods commit internally.
- Seeds remain foreign-key valid across every engine and use fixed timestamps where needed.
- Database mutators return `""` on success or an error string unless their documented return
  contract says otherwise; assert the result before reading state back.
- Expensive DB integration-style tests use `@pytest.mark.slow`; exclude them with
  `pytest -m 'not slow'` when a shorter feedback loop is enough.

Only one matrix run may use a shared PostgreSQL, MariaDB or MySQL database at a time. Concurrent
schema resets can deadlock; use separate databases for parallel runs.
