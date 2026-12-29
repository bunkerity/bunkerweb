"""The Docker install lets the operator choose the database of a full or manager stack.

`--database mariadb|mysql|postgresql|external` picks a bundled container (MariaDB, the default and what every earlier
stack runs) or an existing server given by `--database-uri` or the `--db-*` options. SQLite is refused: the scheduler,
the Web UI and autoconf run in separate containers. A re-run keeps the installed engine and refuses another one.

Each run is one bash process: the real parser runs at source time, then the real preference and render functions
write the compose file and `.env` into the test's tmp dir. Nothing starts a container.
"""

import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import pytest
import yaml
from _t7_helpers import BASH, ROOT

# BW_TEST_INSTALLER_DIR points the tests at another copy of misc/installer (the red run against an unfixed HEAD).
PARTS = Path(os.environ.get("BW_TEST_INSTALLER_DIR") or ROOT / "misc" / "installer")
GOLDEN = Path(__file__).parent / "docker_db_golden"

# Secrets pinned by the harness so the byte-for-byte comparison with the pre-change output is exact.
PRESET = {
    "DOCKER_API_TOKEN_GENERATED": "tok-fixed",
    "DOCKER_TOTP_KEY_GENERATED": "totp-fixed-0123456789abcdefghijklmnopqrstuv",
    "DOCKER_FLASK_SECRET_GENERATED": "flask-fixed",
    "UI_ADMIN_PASSWORD_INPUT": "Admin-pass-1!",
}
DB_PASSWORD = "dbpass-fixed-123"

HARNESS = r"""
script=$1 mode=$2
shift 2
ip() { echo "192.0.2.1 src 10.0.0.1"; }
source "$script" "$@"
# The harness cannot answer a prompt: stand-ins return the offered default, or what the test queued.
tui_section() { :; }
tui_msgbox() { echo "MSGBOX $*" >&2; }
tui_yesno() { [ "${3:-yes}" = yes ]; }
tui_menu() {
    echo "MENU $1 | default=$3" >&2
    if [ "$1" = Database ]; then printf '%s' "${TEST_MENU:-$3}"; else printf '%s' "$3"; fi
}
tui_input() {
    local _t _v
    while IFS='=' read -r _t _v; do
        if [ "$_t" = "$1" ]; then printf '%s' "$_v"; return 0; fi
    done <<< "${TEST_INPUTS:-}"
    printf '%s' "$3"
}
tui_password() { echo "PASSWORD $1" >&2; printf '%s' "${TEST_PASSWORD:-}"; }
resolve_display_server_ip() { RESOLVED_SERVER_IP="203.0.113.7"; }
print_server_ip_note() { :; }
if [ -n "${TEST_INTERACTIVE:-}" ]; then INTERACTIVE_MODE=yes; fi
_docker_resolve_project_dir
while IFS='=' read -r _k _v; do
    [ -n "$_k" ] && printf -v "$_k" '%s' "$_v"
done <<< "${TEST_PRESET:-}"
case "$mode" in
    render)
        _docker_check_existing_stack
        ask_docker_preferences
        render_docker_env
        _docker_render_compose_variant
        ;;
    stack) _docker_check_existing_stack ;;
    rerun)
        # A re-run of an existing stack, as the install flow writes it: .env snapshot, new .env, custom lines carried over.
        _docker_check_existing_stack
        _docker_ask_database
        UPGRADE_SCENARIO=yes
        _docker_capture_env_extras
        render_docker_env
        _docker_restore_env_extras
        ;;
    ask) _docker_check_existing_stack; _docker_ask_database ;;
    leftover)
        # The fresh-install path up to the point where Docker is known to be usable, then the volume check alone.
        _docker_check_existing_stack
        [ "$DOCKER_STACK_DETECTED" = yes ] || ask_docker_preferences
        _docker_ensure_runtime
        _docker_refuse_leftover_data_volume
        echo CONTINUED
        ;;
    flow) _docker_check_existing_stack; ask_docker_preferences; docker_install_flow ;;
    flowfast)
        # The whole install flow with the two waits that need a running stack answered, so a stubbed docker is enough.
        _docker_prepare_upgrade_verification() { return 0; }
        wait_for_docker_stack_ready() { return 0; }
        _docker_check_existing_stack; ask_docker_preferences; docker_install_flow
        ;;
    config)
        _docker_check_existing_stack; ask_docker_preferences; render_docker_env; render_docker_compose
        echo "PROJECT=$(_docker_project_name)"
        _docker_compose config | sed -n 's/^name: /RESOLVED=/p'
        ;;
    configjson)
        # Real `docker compose config` on the rendered files; the resolved model goes to a file the test reads.
        _docker_check_existing_stack; ask_docker_preferences; render_docker_env; render_docker_compose
        _docker_compose config --format json > "$TEST_OUT"
        ;;
    summary) _build_configuration_summary ;;
    final) show_docker_final_info ;;
    parse) ;;
esac
for _n in ${TEST_PRINT:-}; do echo "$_n=${!_n}"; done
"""


@pytest.fixture(scope="module")
def script(tmp_path_factory):
    path = tmp_path_factory.mktemp("docker-db") / "installer.sh"
    joined = path.with_name("joined.sh")
    subprocess.run(["sh", str(PARTS / "build.sh"), str(joined)], check=True, timeout=60)
    path.write_text(joined.read_text(encoding="utf-8").removesuffix('main "$@"\n'), encoding="utf-8")
    return path


def run(script, mode, *args, env=None):
    return subprocess.run(
        [BASH, "-c", HARNESS, "_", str(script), mode, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        input="\n",
        env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1", **(env or {})},
    )


def preset(**extra):
    return "\n".join(f"{k}={v}" for k, v in {**PRESET, **extra}.items())


def fields(result):
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if re.match(r"^[A-Z_]+=", line))


def render(script, directory, *args, password: str | None = DB_PASSWORD, extra=None):
    """Run the non-interactive Docker flow for the given options and return (compose, env_lines, result)."""
    presets = dict(extra or {})
    if password:
        presets["DOCKER_DB_PASSWORD_GENERATED"] = password
    result = run(
        script, "render", "--docker", "--yes", "--compose-dir", str(directory), *args, env={"TEST_PRESET": preset(**presets), "TEST_PRINT": "DOCKER_DB_ENGINE"}
    )
    compose = directory / "docker-compose.yml"
    env_file = directory / ".env"
    return (compose.read_text(encoding="utf-8") if compose.exists() else None), (env_file.read_text(encoding="utf-8") if env_file.exists() else None), result


STACKS = {
    "standard": ["--full"],
    "autoconf": ["--full", "--autoconf"],
    "manager": ["--manager", "--api-token", "shared-token", "--instances", "10.0.0.11 10.0.0.12"],
}
ENGINES = {
    "mariadb": [],
    "mysql": ["--database", "mysql"],
    "postgresql": ["--database", "postgresql"],
    "external": ["--database", "external", "--db-engine", "postgresql", "--db-host", "db.example.com", "--db-password", "Ext-secret_1"],
}
URIS = {
    "mariadb": "mariadb+pymysql://bunkerweb:${MARIADB_PASSWORD}@bw-db:3306/db",
    "mysql": "mysql+pymysql://bunkerweb:${MYSQL_PASSWORD}@bw-db:3306/db",
    "postgresql": "postgresql://bunkerweb:${POSTGRES_PASSWORD}@bw-db:5432/db",
    "external": "${DATABASE_URI}",
}
PASSWORD_VARS = {"mariadb": "MARIADB_PASSWORD", "mysql": "MYSQL_PASSWORD", "postgresql": "POSTGRES_PASSWORD"}


def env_map(env_text):
    return dict(line.split("=", 1) for line in env_text.splitlines() if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", line))


def uri_anchor(data):
    return (data.get("x-bw-env") or data.get("x-ui-env"))["DATABASE_URI"]


# --------------------------------------------------------------------------- the default stays byte for byte


def default_image_tag():
    """The image tag the installer derives from DEFAULT_BUNKERWEB_VERSION (derive_docker_image_tag: `~` becomes `-`)."""
    version = re.search(r'^DEFAULT_BUNKERWEB_VERSION="([^"]+)"', (PARTS / "05-globals.sh").read_text(encoding="utf-8"), re.MULTILINE).group(1)
    return version.replace("~", "-")


GOLDEN_CASES = {
    "standard": (["--full"], {}),
    "autoconf": (["--full", "--autoconf"], {}),
    "manager": (STACKS["manager"], {}),
    "standard-syslog": (["--full", "--syslog"], {}),
}


@pytest.mark.parametrize("name", GOLDEN_CASES)
@pytest.mark.parametrize("explicit", [False, True], ids=["no-option", "database-mariadb"])
def test_a_default_install_renders_the_same_bytes_as_before_the_choice_existed(script, tmp_path, name, explicit, stub_env):
    args, _ = GOLDEN_CASES[name]
    # The compose project name comes from the directory name, so the directory name is part of the golden bytes.
    directory = tmp_path / "stack"
    directory.mkdir()
    flags = ["--database", "mariadb"] if explicit else []
    if name == "manager":
        # Fresh managers publish authenticated Redis. Existing managers keep the original private service.
        (directory / "docker-compose.yml").write_bytes((GOLDEN / "manager.docker-compose.yml").read_bytes())
        (directory / ".env").write_text((GOLDEN / "manager.env").read_text().replace("<version>", "1.6.19"))
        tools, _ = stub_env()
        result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), *flags, env=tools)
        compose, env = (directory / "docker-compose.yml").read_text(), (directory / ".env").read_text()
    else:
        compose, env, result = render(script, directory, *args, *flags)
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose == (GOLDEN / f"{name}.docker-compose.yml").read_text(encoding="utf-8")
    # The golden files hold a placeholder so a release bump does not rewrite them; the tag is asserted on its own.
    tag = re.search(r"^BW_TAG=(.*)$", env, re.MULTILINE).group(1)
    assert tag == default_image_tag()
    expected = (GOLDEN / f"{name}.env").read_text(encoding="utf-8")
    if name != "manager":
        expected = expected.replace("ADMIN_USERNAME=", "BW_INSTALL_CROWDSEC=no\nBW_INSTALL_CROWDSEC_APPSEC=no\nADMIN_USERNAME=", 1)
    assert env.replace(f"BW_TAG={tag}", "BW_TAG=<version>", 1) == expected


# --------------------------------------------------------------------------- every engine x stack


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("stack", STACKS)
def test_each_engine_renders_a_consistent_stack(script, tmp_path, engine, stack):
    base = tmp_path / "base"
    out = tmp_path / engine
    base.mkdir()
    out.mkdir()
    reference, _, ref_result = render(script, base, *STACKS[stack])
    assert ref_result.returncode == 0, ref_result.stdout + ref_result.stderr
    compose, env_text, result = render(script, out, *STACKS[stack], *ENGINES[engine])
    assert result.returncode == 0, result.stdout + result.stderr
    data = yaml.safe_load(compose)
    ref = yaml.safe_load(reference)
    env = env_map(env_text)
    services = data["services"]

    # The database service exists for a bundled engine only; the stack's other services are the same set.
    assert ("bw-db" in services) == (engine != "external")
    assert set(services) - {"bw-db"} == set(ref["services"]) - {"bw-db"}

    # DATABASE_URI, and every ${VAR} Compose will interpolate is defined in .env.
    assert uri_anchor(data) == URIS[engine]
    referenced = set(re.findall(r"\$\{(\w+)\}", "\n".join(line for line in compose.splitlines() if not line.lstrip().startswith("#"))))
    assert referenced <= set(env), f"compose uses {referenced - set(env)} that .env does not define"
    assert "$" not in "".join(v for k, v in env.items() if k != "COMPOSE_PROJECT_NAME")

    if engine == "external":
        # No container, volume or network of a database; the services still reach the server through bw-universe.
        assert "bw-data" not in (data.get("volumes") or {})
        assert "bw-db" not in data["networks"]
        for name, service in services.items():
            assert "bw-db" not in (service.get("networks") or []), name
        assert env["BW_DB_ENGINE"] == "external"
        assert env["DATABASE_URI"] == "postgresql+psycopg://bunkerweb:Ext-secret_1@db.example.com:5432/bw_db"
        assert not referenced & set(PASSWORD_VARS.values())
        for name in ("bw-scheduler", "bw-ui"):
            assert "bw-universe" in services[name]["networks"]
    else:
        block = services["bw-db"]
        assert block["networks"] == ["bw-db"] and block["restart"] == "unless-stopped"
        assert (
            block["volumes"]
            == {"mariadb": ["bw-data:/var/lib/mysql"], "mysql": ["bw-data:/var/lib/mysql"], "postgresql": ["bw-data:/var/lib/postgresql"]}[engine]
        )
        assert block["image"] == {"mariadb": "mariadb:11", "mysql": "mysql:9", "postgresql": "postgres:18-alpine"}[engine]
        assert "bw-data" in data["volumes"] and "bw-db" in data["networks"]
        for name in ("bw-scheduler", "bw-ui"):
            assert "bw-db" in services[name]["networks"], name
        assert env[PASSWORD_VARS[engine]] == DB_PASSWORD
        assert ("BW_DB_ENGINE" in env) == (engine != "mariadb")
        if engine != "mariadb":
            assert env["BW_DB_ENGINE"] == engine
        password_var = PASSWORD_VARS[engine]
        password_key = {"mariadb": "MYSQL_PASSWORD", "mysql": "MYSQL_PASSWORD", "postgresql": "POSTGRES_PASSWORD"}[engine]
        assert block["environment"][password_key] == "${" + password_var + "}"

    # The scheduler starts once the bundled database answers, on every engine; an external server has nothing to wait for.
    # Every other service is wired the way the default stack wires it (no depends_on).
    assert services["bw-scheduler"].get("depends_on") == ({"bw-db": {"condition": "service_healthy"}} if engine != "external" else None)
    others = {n: s.get("depends_on") for n, s in services.items() if n not in ("bw-db", "bw-scheduler")}
    assert others == {n: s.get("depends_on") for n, s in ref["services"].items() if n not in ("bw-db", "bw-scheduler")}
    if engine != "external":
        # Auth-free TCP readiness: the image entrypoints run their init server without networking.
        test = services["bw-db"]["healthcheck"]["test"]
        assert test[0] == "CMD" and "-h" in test and test[test.index("-h") + 1] == "127.0.0.1", test
        assert test[1] == {"mariadb": "mariadb-admin", "mysql": "mysqladmin", "postgresql": "pg_isready"}[engine]
        assert services["bw-db"]["healthcheck"]["retries"] * 10 >= 120, "a slow first initialisation must not mark the database unhealthy"


@pytest.mark.parametrize("engine", ["mysql", "postgresql", "external"])
def test_the_syslog_collector_survives_a_non_default_engine(script, tmp_path, engine):
    compose, _, result = render(script, tmp_path, "--full", "--syslog", *ENGINES[engine])
    assert result.returncode == 0, result.stdout + result.stderr
    data = yaml.safe_load(compose)
    assert "bw-syslog" in data["services"] and "bw-logs" in data["volumes"]
    assert data["services"].get("bw-db", {}).get("image") == {"mysql": "mysql:9", "postgresql": "postgres:18-alpine", "external": None}[engine]
    wanted = {"bw-syslog": {"condition": "service_started"}}
    if engine != "external":
        wanted["bw-db"] = {"condition": "service_healthy"}
    assert data["services"]["bw-scheduler"]["depends_on"] == wanted


@pytest.mark.skipif(not shutil.which("docker"), reason="docker compose is not installed")
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("stack", [*STACKS, "syslog"])
def test_docker_compose_parses_every_rendered_file(script, tmp_path, engine, stack):
    args = ["--full", "--syslog"] if stack == "syslog" else STACKS[stack]
    compose, env, result = render(script, tmp_path, *args, *ENGINES[engine])
    assert result.returncode == 0, result.stdout + result.stderr
    parsed = subprocess.run(
        ["docker", "compose", "-f", str(tmp_path / "docker-compose.yml"), "--env-file", str(tmp_path / ".env"), "config", "-q"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), "DOCKER_CONFIG": str(tmp_path / "dc")},
    )
    assert parsed.returncode == 0, parsed.stderr


# --------------------------------------------------------------------------- passwords


@pytest.mark.parametrize("engine", ["mariadb", "mysql", "postgresql"])
def test_a_generated_bundled_password_is_safe_inside_the_uri(script, tmp_path, engine):
    _, env, result = render(script, tmp_path, "--full", *ENGINES[engine], password=None)
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.fullmatch(r"[A-Za-z0-9]{32}", env_map(env)[PASSWORD_VARS[engine]])


@pytest.mark.parametrize("engine", ["mysql", "postgresql"])
def test_db_password_feeds_the_bundled_container(script, tmp_path, engine):
    _, env, result = render(script, tmp_path, "--full", *ENGINES[engine], "--db-password", "Good-pass.1_x~", password=None)
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)[PASSWORD_VARS[engine]] == "Good-pass.1_x~"


@pytest.mark.parametrize("password", ["has@at-sign1", "has:colon-123", "has/slash-123", "has#hash-123", "has%percent-1"])
def test_a_bundled_password_that_would_break_the_uri_is_refused(script, tmp_path, password):
    _, _, result = render(script, tmp_path, "--full", "--database", "postgresql", "--db-password", password, password=None)
    assert result.returncode == 1
    assert "letters, digits and . _ ~ -" in result.stderr


# --------------------------------------------------------------------------- argument parsing and refusals


@pytest.mark.parametrize(
    "value, engine",
    [("mariadb", "mariadb"), ("MySQL", "mysql"), ("mysql", "mysql"), ("postgres", "postgresql"), ("PostgreSQL", "postgresql"), ("external", "external")],
)
def test_database_values_select_the_engine(script, tmp_path, value, engine):
    extra = ["--db-engine", "mariadb", "--db-host", "db.example.com", "--db-password", "Ext-secret_1"] if engine == "external" else []
    _, _, result = render(script, tmp_path, "--full", "--database", value, *extra)
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result)["DOCKER_DB_ENGINE"] == engine


def test_database_uri_alone_means_an_external_database(script, tmp_path):
    uri = "mariadb+pymysql://u:p@db.example.com:3306/bw"
    compose, env, result = render(script, tmp_path, "--full", "--database-uri", uri)
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)["DATABASE_URI"] == uri and env_map(env)["BW_DB_ENGINE"] == "external"
    assert "bw-db" not in yaml.safe_load(compose)["services"]


def test_database_uri_from_the_environment_also_means_external(script, tmp_path):
    uri = "postgresql://u:p@db.example.com:5432/bw"
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(tmp_path), "--full", env={"BW_DATABASE_URI": uri, "TEST_PRESET": preset()})
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map((tmp_path / ".env").read_text())["DATABASE_URI"] == uri


@pytest.mark.parametrize("flags", [["--database", "none"], ["--database", "sqlite"], ["--database", "skip"]])
@pytest.mark.parametrize(
    "extra", [[], ["--dry-run"], ["--manager", "--api-token", "t"], ["--scheduler-only", "--api-token", "t", "--database-uri", "mariadb+pymysql://u:p@h/db"]]
)
def test_sqlite_is_refused_with_docker_and_says_why(script, tmp_path, flags, extra):
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(tmp_path), *flags, *extra, env={"TEST_PRESET": preset()})
    assert result.returncode == 1, result.stdout + result.stderr
    assert "SQLite) is not available with --docker" in result.stderr
    assert "separate containers" in result.stderr


def test_a_linux_install_still_offers_no_local_mysql(script, tmp_path):
    result = run(script, "parse", "--yes", "--database", "mysql")
    assert result.returncode == 1
    assert "only works with --docker" in result.stderr and "--db-engine mysql" in result.stderr


def test_a_linux_install_still_accepts_sqlite(script):
    result = run(script, "parse", "--yes", "--database", "none")
    assert result.returncode == 0, result.stdout + result.stderr


def test_an_unknown_engine_is_refused(script):
    result = run(script, "parse", "--docker", "--yes", "--database", "oracle")
    assert result.returncode == 1 and "--database must be one of" in result.stderr


@pytest.mark.parametrize(
    "extra, message",
    [
        (["--db-host", "db.example.com"], "only apply with --database external"),
        (["--db-engine", "mysql"], "only apply with --database external"),
        (["--db-name", "other"], "only apply with --database external"),
        (["--db-user", "other"], "only apply with --database external"),
        (["--database-uri", "mysql+pymysql://u:p@h/db"], "only apply with --database external"),
    ],
)
def test_connection_options_are_refused_on_a_bundled_engine(script, tmp_path, extra, message):
    # --db-host and friends imply external when --database is absent, so name the bundled engine.
    _, _, result = render(script, tmp_path, "--full", "--database", "postgresql", *extra)
    assert result.returncode == 1, result.stdout + result.stderr
    assert message in result.stderr


def test_an_external_install_names_what_is_missing_when_unattended(script, tmp_path):
    _, _, result = render(script, tmp_path, "--full", "--database", "external")
    assert result.returncode == 1
    assert "--database-uri, or: --db-engine --db-host --db-password" in result.stderr


def test_database_uri_and_connection_options_do_not_mix(script, tmp_path):
    _, _, result = render(script, tmp_path, "--full", "--database", "external", "--database-uri", "mysql+pymysql://u:p@h/db", "--db-host", "h")
    assert result.returncode == 1 and "not both" in result.stderr


@pytest.mark.parametrize(
    "args",
    [
        ["--worker", "--manager-ip", "10.0.0.5", "--api-token", "t", "--database", "postgresql"],
        ["--worker", "--manager-ip", "10.0.0.5", "--api-token", "t", "--db-host", "h"],
    ],
)
def test_a_worker_has_no_database_option(script, tmp_path, args):
    _, _, result = render(script, tmp_path, *args)
    assert result.returncode == 1 and "owns no database" in result.stderr


@pytest.mark.parametrize("kind", ["scheduler", "ui", "api"])
@pytest.mark.parametrize("flag", [["--database", "mysql"], ["--db-host", "h"]])
def test_headless_types_take_database_uri_only(script, tmp_path, kind, flag):
    type_flag = {"scheduler": "--scheduler-only", "ui": "--ui-only", "api": "--api-only"}[kind]
    _, _, result = render(script, tmp_path, type_flag, "--api-token", "t", "--database-uri", "mariadb+pymysql://u:p@h/db", *flag)
    assert result.returncode == 1 and "--database-uri" in result.stderr


@pytest.mark.parametrize("kind", ["--scheduler-only", "--ui-only", "--api-only"])
def test_headless_types_keep_working_with_database_uri(script, tmp_path, kind):
    compose, env, result = render(script, tmp_path, kind, "--api-token", "t", "--database-uri", "mariadb+pymysql://u:p@h/db", "--database", "external")
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)["DATABASE_URI"] == "mariadb+pymysql://u:p@h/db" and "BW_DB_ENGINE" not in env_map(env)


def test_ssl_options_land_in_the_external_uri(script, tmp_path):
    _, env, result = render(
        script,
        tmp_path,
        "--full",
        "--database",
        "external",
        "--db-engine",
        "mysql",
        "--db-host",
        "h.example.com",
        "--db-password",
        "Ext-secret_1",
        "--db-ssl",
        "--db-no-ssl-verify",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)["DATABASE_URI"] == "mysql+pymysql://bunkerweb:Ext-secret_1@h.example.com:3306/bw_db?ssl=true&ssl_verify_cert=false"


def test_a_loopback_external_host_is_called_out(script, tmp_path):
    _, _, result = render(
        script, tmp_path, "--full", "--database", "external", "--db-engine", "mariadb", "--db-host", "127.0.0.1", "--db-password", "Ext-secret_1"
    )
    assert result.returncode == 0
    assert "is the container itself" in result.stderr


# --------------------------------------------------------------------------- re-run guard


def stack_dir(script, tmp_path, *engine_args, stack="--full"):
    directory = tmp_path / "stack"
    directory.mkdir()
    compose, env, result = render(script, directory, stack, *engine_args)
    assert result.returncode == 0, result.stdout + result.stderr
    return directory


def stack_run(script, directory, *args):
    return run(script, "stack", "--docker", "--yes", "--compose-dir", str(directory), *args, env={"TEST_PRINT": "DOCKER_DB_ENGINE INSTALL_TYPE"})


@pytest.mark.parametrize("engine", ["mysql", "postgresql", "external"])
def test_a_rerun_without_an_option_keeps_the_installed_engine(script, tmp_path, engine):
    directory = stack_dir(script, tmp_path, *ENGINES[engine])
    result = stack_run(script, directory)
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result)["DOCKER_DB_ENGINE"] == engine


def test_a_rerun_naming_the_installed_engine_goes_through(script, tmp_path):
    directory = stack_dir(script, tmp_path, "--database", "postgresql")
    result = stack_run(script, directory, "--database", "postgresql")
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result)["DOCKER_DB_ENGINE"] == "postgresql"


@pytest.mark.parametrize(
    "installed, asked",
    [("postgresql", "mysql"), ("mysql", "mariadb"), ("mariadb", "postgresql"), ("mariadb", "external"), ("external", "mariadb"), ("postgresql", "external")],
)
def test_a_rerun_asking_for_another_engine_stops_and_explains(script, tmp_path, installed, asked):
    directory = stack_dir(script, tmp_path, *ENGINES[installed])
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    flags = (
        ["--database", asked]
        if asked != "external"
        else ["--database", "external", "--db-engine", "mariadb", "--db-host", "h", "--db-password", "Ext-secret_1"]
    )
    result = stack_run(script, directory, *flags)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Database engine mismatch" in result.stderr
    assert "never migrates data" in result.stderr and "docker compose down" in result.stderr and "bwcli plugin backup save" in result.stderr
    assert "Nothing was changed" in result.stderr
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


def test_the_engine_refusal_comes_before_the_totp_key_repair_and_writes_nothing(script, tmp_path):
    """A re-run that asks for another engine AND finds an unusable TOTP key stops at the engine guard."""
    directory = stack_dir(script, tmp_path)
    env_file = directory / ".env"
    env_file.write_text(re.sub(r"(?m)^TOTP_ENCRYPTION_KEYS=.*$", "TOTP_ENCRYPTION_KEYS=too-short", env_file.read_text()), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    assert b"TOTP_ENCRYPTION_KEYS=too-short" in before[".env"]
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), "--database", "postgresql")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Database engine mismatch" in result.stderr and "Nothing was changed" in result.stderr
    assert "TOTP_ENCRYPTION_KEYS" not in result.stdout + result.stderr
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


def test_a_stack_from_before_the_choice_is_read_as_mariadb(script, tmp_path):
    directory = stack_dir(script, tmp_path)
    assert "BW_DB_ENGINE" not in (directory / ".env").read_text()
    result = stack_run(script, directory)
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result)["DOCKER_DB_ENGINE"] == "mariadb"
    other = stack_run(script, directory, "--database", "postgresql")
    assert other.returncode == 1 and "uses MariaDB, but you asked for PostgreSQL" in other.stderr


def test_database_uri_on_a_mariadb_stack_is_a_switch_to_external(script, tmp_path):
    directory = stack_dir(script, tmp_path)
    result = stack_run(script, directory, "--database-uri", "mariadb+pymysql://u:p@h/db")
    assert result.returncode == 1 and "uses MariaDB, but you asked for an external database" in result.stderr


def test_sqlite_on_an_existing_stack_is_refused_before_the_engine_guard(script, tmp_path):
    directory = stack_dir(script, tmp_path, "--database", "postgresql")
    result = stack_run(script, directory, "--database", "none")
    assert result.returncode == 1 and "SQLite) is not available" in result.stderr


def test_a_rerun_keeps_the_stored_database_password(script, tmp_path):
    directory = stack_dir(script, tmp_path, "--database", "postgresql")
    stored = env_map((directory / ".env").read_text())["POSTGRES_PASSWORD"]
    result = run(
        script,
        "ask",
        "--docker",
        "--yes",
        "--compose-dir",
        str(directory),
        "--db-password",
        "Other-pass-1",
        env={"TEST_PRINT": "DOCKER_DB_PASSWORD_GENERATED DOCKER_DB_ENGINE"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result) == {"DOCKER_DB_PASSWORD_GENERATED": stored, "DOCKER_DB_ENGINE": "postgresql"}
    assert "Ignoring --db-password" in result.stderr


# --------------------------------------------------------------------------- interactive prompt


def test_the_interactive_prompt_offers_four_engines_with_mariadb_preselected(script, tmp_path):
    result = run(
        script,
        "ask",
        "--docker",
        "--compose-dir",
        str(tmp_path),
        "--full",
        env={"TEST_INTERACTIVE": "yes", "TEST_PRINT": "DOCKER_DB_ENGINE DOCKER_DB_PASSWORD_GENERATED"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MENU Database | default=mariadb" in result.stderr
    assert fields(result)["DOCKER_DB_ENGINE"] == "mariadb"
    assert re.fullmatch(r"[A-Za-z0-9]{32}", fields(result)["DOCKER_DB_PASSWORD_GENERATED"])
    assert "PASSWORD Database Password" in result.stderr


@pytest.mark.parametrize("choice", ["mysql", "postgresql"])
def test_the_interactive_prompt_picks_a_bundled_engine(script, tmp_path, choice):
    result = run(
        script,
        "ask",
        "--docker",
        "--compose-dir",
        str(tmp_path),
        "--full",
        env={"TEST_INTERACTIVE": "yes", "TEST_MENU": choice, "TEST_PASSWORD": "Typed-pass-1", "TEST_PRINT": "DOCKER_DB_ENGINE DOCKER_DB_PASSWORD_GENERATED"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result)["DOCKER_DB_ENGINE"] == choice
    assert fields(result)["DOCKER_DB_PASSWORD_GENERATED"] == "Typed-pass-1"


def test_the_interactive_prompt_builds_an_external_uri(script, tmp_path):
    inputs = "External Database — Host=db.example.com\nExternal Database — Name=bw\nExternal Database — User=bwuser"
    result = run(
        script,
        "ask",
        "--docker",
        "--compose-dir",
        str(tmp_path),
        "--full",
        env={
            "TEST_INTERACTIVE": "yes",
            "TEST_MENU": "external",
            "TEST_INPUTS": inputs,
            "TEST_PASSWORD": "Typed-pass-1",
            "TEST_PRINT": "DOCKER_DB_ENGINE DOCKER_DATABASE_URI",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result)["DOCKER_DB_ENGINE"] == "external"
    assert fields(result)["DOCKER_DATABASE_URI"] == "mariadb+pymysql://bwuser:Typed-pass-1@db.example.com:3306/bw"


def test_a_flag_settles_the_engine_without_a_prompt(script, tmp_path):
    result = run(
        script,
        "ask",
        "--docker",
        "--compose-dir",
        str(tmp_path),
        "--full",
        "--database",
        "postgresql",
        env={"TEST_INTERACTIVE": "yes", "TEST_PRINT": "DOCKER_DB_ENGINE"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MENU Database" not in result.stderr and fields(result)["DOCKER_DB_ENGINE"] == "postgresql"


# --------------------------------------------------------------------------- what the operator reads


@pytest.mark.parametrize(
    "engine, services, database",
    [
        ("mariadb", "bunkerweb, bw-scheduler, bw-ui, bw-db, redis", "MariaDB (bundled bw-db)"),
        ("mysql", "bunkerweb, bw-scheduler, bw-ui, bw-db, redis", "MySQL (bundled bw-db)"),
        ("postgresql", "bunkerweb, bw-scheduler, bw-ui, bw-db, redis", "PostgreSQL (bundled bw-db)"),
        ("external", "bunkerweb, bw-scheduler, bw-ui, redis", "external (DATABASE_URI)"),
    ],
)
def test_the_recap_names_the_chosen_engine(script, tmp_path, engine, services, database):
    result = run(
        script,
        "summary",
        "--docker",
        "--compose-dir",
        str(tmp_path),
        env={"TEST_PRESET": f"DOCKER_MODE=yes\nINSTALL_TYPE=full\nDOCKER_DB_ENGINE={engine}\nDOCKER_AUTOCONF=no\nDOCKER_SYSLOG=no"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(rf"Services \.+ {re.escape(services)}$", result.stdout, re.M)
    assert re.search(rf"Database \.+ {re.escape(database)}$", result.stdout, re.M)


def test_the_manager_recap_drops_bw_db_for_an_external_database(script, tmp_path):
    result = run(
        script, "summary", "--docker", "--compose-dir", str(tmp_path), env={"TEST_PRESET": "DOCKER_MODE=yes\nINSTALL_TYPE=manager\nDOCKER_DB_ENGINE=external"}
    )
    assert re.search(r"Services \.+ bw-scheduler, bw-ui, redis$", result.stdout, re.M)


@pytest.mark.parametrize(
    "engine, expected, absent",
    [
        ("mariadb", ["The MariaDB root password is randomized at first boot", "GENERATED ROOT PASSWORD"], []),
        ("mysql", ["The MySQL root password is randomized at first boot", "GENERATED ROOT PASSWORD"], ["MariaDB"]),
        ("postgresql", ["POSTGRES_PASSWORD"], ["MariaDB", "GENERATED ROOT PASSWORD"]),
        ("external", ["see DATABASE_URI", "No database container was created"], ["MariaDB", "GENERATED ROOT PASSWORD"]),
    ],
)
def test_the_result_message_names_the_chosen_engine(script, tmp_path, engine, expected, absent):
    preset_text = f"INSTALL_TYPE=full\nDOCKER_DB_ENGINE={engine}\nDOCKER_PROJECT_DIR={tmp_path}\nDOCKER_ENV_FILE={tmp_path}/.env\nDOCKER_HTTPS_PORT=443\nDOCKER_AUTOCONF=no\nDOCKER_SYSLOG=no"
    result = run(script, "final", "--docker", "--compose-dir", str(tmp_path), env={"TEST_PRESET": preset_text})
    assert result.returncode == 0, result.stdout + result.stderr
    for text in expected:
        assert text in result.stdout, result.stdout
    for text in absent:
        assert text not in result.stdout


def test_help_documents_the_docker_database_choice(script):
    result = run(script, "parse", "--help")
    assert result.returncode == 0
    for text in (
        "a bundled bw-db container",
        "--database external",
        "--db-engine/--db-host/--db-password",
        "none (SQLite) is not available with --docker",
        "nor is a sqlite:// URI",
        "never together with",
    ):
        assert text in result.stdout, text


def test_dry_run_reports_the_chosen_engine(script, tmp_path):
    result = run(script, "parse", "--docker", "--dry-run", "--compose-dir", str(tmp_path), "--full", "--database", "postgresql")
    assert result.returncode == 0
    assert "Database: PostgreSQL (bundled bw-db container)" in result.stdout and "bw-db" in result.stdout
    external = run(script, "parse", "--docker", "--dry-run", "--compose-dir", str(tmp_path), "--manager", "--database-uri", "mariadb+pymysql://u:p@h/db")
    assert "Database: external (existing server, DATABASE_URI)" in external.stdout
    assert "Services: bw-scheduler, bw-ui, redis" in external.stdout
    default = run(script, "parse", "--docker", "--dry-run", "--compose-dir", str(tmp_path), "--full")
    assert "Database: MariaDB (bundled bw-db container)" in default.stdout


# --------------------------------------------------------------------------- review fixes (BW-2920)

SQLITE_URIS = [
    "sqlite:////data/test.sqlite",
    "sqlite:///relative.db",
    "sqlite://",
    "SQLite:///x.db",
    "SQLITE:///x.db",
    "sqlite+pysqlite:///x.db",
    "sqlite+aiosqlite:///x.db",
    "SQLite+PySQLite:///x.db",
]
SQLITE_REFUSAL = "A SQLite DATABASE_URI is not available with --docker"
HEADLESS = {"scheduler": "--scheduler-only", "ui": "--ui-only", "api": "--api-only"}


def written(directory):
    return sorted(p.name for p in directory.iterdir())


@pytest.mark.parametrize("uri", SQLITE_URIS)
@pytest.mark.parametrize("stack", ["--full", "--manager", "--scheduler-only", "--ui-only", "--api-only"])
def test_a_sqlite_database_uri_is_refused_before_anything_is_rendered(script, tmp_path, uri, stack):
    args = [stack, "--api-token", "t", "--database-uri", uri]
    _, _, result = render(script, tmp_path, *args)
    assert result.returncode == 1, result.stdout + result.stderr
    assert SQLITE_REFUSAL in result.stderr and "separate containers" in result.stderr
    assert written(tmp_path) == []
    assert uri not in result.stdout + result.stderr, "the refusal must not echo a URI that may hold a password"


@pytest.mark.parametrize("database", ["external", "mariadb", "postgresql"])
def test_a_sqlite_database_uri_is_refused_whatever_database_was_asked(script, tmp_path, database):
    _, _, result = render(script, tmp_path, "--full", "--database", database, "--database-uri", "sqlite:////data/test.sqlite")
    assert result.returncode == 1 and SQLITE_REFUSAL in result.stderr
    assert written(tmp_path) == []


@pytest.mark.parametrize("stack", ["--full", "--manager", "--scheduler-only", "--ui-only", "--api-only"])
def test_a_sqlite_database_uri_from_the_environment_is_refused(script, tmp_path, stack):
    result = run(
        script,
        "render",
        "--docker",
        "--yes",
        "--compose-dir",
        str(tmp_path),
        stack,
        "--api-token",
        "t",
        env={"BW_DATABASE_URI": "sqlite+pysqlite:////data/test.sqlite", "TEST_PRESET": preset()},
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert SQLITE_REFUSAL in result.stderr
    assert written(tmp_path) == []


@pytest.mark.parametrize("kind", ["--full", "--manager", "--scheduler-only", "--ui-only", "--api-only"])
def test_a_sqlite_database_uri_reloaded_from_an_existing_env_is_refused(script, tmp_path, kind):
    directory = tmp_path / "stack"
    directory.mkdir()
    flags = [kind, "--api-token", "t", "--database-uri", "mariadb+pymysql://u:p@db.example.com:3306/bw"]
    _, _, first = render(script, directory, *flags)
    assert first.returncode == 0, first.stdout + first.stderr
    env_file = directory / ".env"
    env_file.write_text(re.sub(r"(?m)^DATABASE_URI=.*$", "DATABASE_URI=sqlite:////data/test.sqlite", env_file.read_text()), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), env={"TEST_PRESET": preset()})
    assert result.returncode == 1, result.stdout + result.stderr
    assert SQLITE_REFUSAL in result.stderr
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


def test_a_sqlite_database_uri_typed_at_the_prompt_is_refused(script, tmp_path):
    result = run(
        script,
        "render",
        "--docker",
        "--compose-dir",
        str(tmp_path),
        "--scheduler-only",
        "--api-token",
        "t",
        env={"TEST_INTERACTIVE": "yes", "TEST_INPUTS": "Database URI=sqlite:////data/test.sqlite", "TEST_PRESET": preset()},
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert SQLITE_REFUSAL in result.stderr
    assert written(tmp_path) == []


def test_a_sqlite_database_uri_is_refused_by_a_dry_run(script, tmp_path):
    result = run(script, "parse", "--docker", "--dry-run", "--compose-dir", str(tmp_path), "--full", "--database-uri", "sqlite:////data/test.sqlite")
    assert result.returncode == 1 and SQLITE_REFUSAL in result.stderr


@pytest.mark.parametrize(
    "uri", ["mariadb+pymysql://u:p@db.example.com:3306/sqlite", "postgresql://u:p@db.example.com/sqlite_db", "mysql+pymysql://sqlite:p@h/db"]
)
def test_a_server_uri_that_mentions_sqlite_elsewhere_is_kept(script, tmp_path, uri):
    _, env, result = render(script, tmp_path, "--full", "--database-uri", uri)
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)["DATABASE_URI"] == uri


# A bundled database engine is not given a URI, so the connection options never combine with an explicit one.
EXPLICIT_URI = "mariadb+pymysql://u:p@db.example.com:3306/bw"


@pytest.mark.parametrize(
    "extra, named",
    [
        (["--db-name", "other"], ["--db-name"]),
        (["--db-user", "other"], ["--db-user"]),
        (["--db-password", "Ext-secret_1"], ["--db-password"]),
        (["--db-host", "h"], ["--db-host"]),
        (["--db-port", "3307"], ["--db-port"]),
        (["--db-engine", "postgresql"], ["--db-engine"]),
        (["--db-ssl"], ["--db-ssl"]),
        (["--db-no-ssl-verify"], ["--db-no-ssl-verify"]),
        (["--db-name", "other", "--db-user", "other", "--db-password", "Ext-secret_1"], ["--db-name", "--db-user", "--db-password"]),
    ],
)
@pytest.mark.parametrize("database", [[], ["--database", "external"]])
def test_an_explicit_uri_refuses_every_connection_option_and_names_them(script, tmp_path, extra, named, database):
    _, _, result = render(script, tmp_path, "--full", *database, "--database-uri", EXPLICIT_URI, *extra)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "--database-uri" in result.stderr and "not both" in result.stderr
    refusal = next(line for line in result.stderr.splitlines() if "cannot be combined" in line)
    assert set(re.findall(r"--db-[a-z-]+", refusal)) == set(named), "the message names the conflicting flags, and only those"
    assert written(tmp_path) == []


def test_an_explicit_uri_names_a_password_given_by_the_environment(script, tmp_path):
    result = run(
        script,
        "render",
        "--docker",
        "--yes",
        "--compose-dir",
        str(tmp_path),
        "--full",
        "--database-uri",
        EXPLICIT_URI,
        env={"BW_DB_PASSWORD": "Ext-secret_1", "TEST_PRESET": preset()},
    )
    assert result.returncode == 1 and "BW_DB_PASSWORD" in result.stderr


def test_an_explicit_uri_without_connection_options_still_goes_through(script, tmp_path):
    _, env, result = render(script, tmp_path, "--full", "--database-uri", EXPLICIT_URI, "--db-skip-probe")
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)["DATABASE_URI"] == EXPLICIT_URI


@pytest.mark.parametrize("kind", HEADLESS)
@pytest.mark.parametrize("flag", [["--db-name", "other"], ["--db-user", "other"], ["--db-password", "Ext-secret_1"]])
def test_headless_types_refuse_the_credential_options_with_a_uri(script, tmp_path, kind, flag):
    _, _, result = render(script, tmp_path, HEADLESS[kind], "--api-token", "t", "--database-uri", EXPLICIT_URI, *flag)
    assert result.returncode == 1 and "--database-uri" in result.stderr and flag[0] in result.stderr
    assert written(tmp_path) == []


@pytest.mark.parametrize("flag", [["--db-name", "other"], ["--db-user", "other"], ["--db-password", "Ext-secret_1"]])
def test_a_worker_refuses_the_credential_options(script, tmp_path, flag):
    _, _, result = render(script, tmp_path, "--worker", "--manager-ip", "10.0.0.5", "--api-token", "t", *flag)
    assert result.returncode == 1 and "owns no database" in result.stderr


EXTERNAL_FLAGS = ["--database", "external", "--db-engine", "postgresql", "--db-host", "db.example.com", "--db-password", "Ext-secret_1"]


@pytest.mark.parametrize("flag", [["--db-password", "Other-secret_2"], ["--db-name", "other"], ["--db-user", "other"], ["--db-name", "o", "--db-user", "o"]])
def test_a_rerun_refuses_partial_credentials_for_a_stored_uri(script, tmp_path, flag):
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    result = run(script, "rerun", "--docker", "--yes", "--compose-dir", str(directory), *flag, env={"TEST_PRESET": preset()})
    assert result.returncode == 1, result.stdout + result.stderr
    assert "stored DATABASE_URI" in result.stderr and flag[0] in result.stderr
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


def test_a_rerun_with_a_complete_set_of_options_builds_a_new_uri_and_says_so(script, tmp_path):
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    result = run(
        script,
        "rerun",
        "--docker",
        "--yes",
        "--compose-dir",
        str(directory),
        "--db-engine",
        "mysql",
        "--db-host",
        "other.example.com",
        "--db-password",
        "New-secret_3",
        "--db-name",
        "newdb",
        env={"TEST_PRESET": preset()},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "replaces the stored DATABASE_URI" in result.stderr
    assert env_map((directory / ".env").read_text())["DATABASE_URI"] == "mysql+pymysql://bunkerweb:New-secret_3@other.example.com:3306/newdb"


def test_a_rerun_with_an_incomplete_set_of_options_names_what_is_missing(script, tmp_path):
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    result = run(script, "rerun", "--docker", "--yes", "--compose-dir", str(directory), "--db-host", "other.example.com", env={"TEST_PRESET": preset()})
    assert result.returncode == 1 and "--db-engine --db-password" in result.stderr


# The engine guard's by-hand steps must not lead to a second project that mounts the old bw-data.


def test_the_engine_refusal_gives_steps_that_leave_the_old_volumes_alone(script, tmp_path):
    directory = stack_dir(script, tmp_path, "--database", "postgresql")
    result = stack_run(script, directory, "--database", "mysql")
    assert result.returncode == 1
    text = result.stderr
    assert "move docker-compose.yml and .env out" not in text
    assert "--compose-dir" in text and "Compose project name is different" in text
    assert "keeps its named volumes" in text and "docker compose down -v" in text
    assert text.index("--compose-dir") < text.index("docker compose down -v"), "the old project goes last, after the new one is verified"
    assert "Nothing was changed" in text


def test_every_option_the_engine_refusal_cites_exists(script, tmp_path):
    directory = stack_dir(script, tmp_path, "--database", "postgresql")
    cited = set(re.findall(r"--[a-z][a-z-]+", stack_run(script, directory, "--database", "mysql").stderr))
    help_text = run(script, "parse", "--help").stdout
    assert cited, "the refusal cites no option"
    for option in cited:
        assert option in help_text, option


def test_the_project_name_follows_the_directory_name_so_a_second_directory_needs_a_new_name(script, tmp_path):
    names = {}
    for label in ("bw-one", "bw-two"):
        directory = tmp_path / label
        directory.mkdir()
        _, env, result = render(script, directory, "--full")
        assert result.returncode == 0, result.stdout + result.stderr
        names[label] = env_map(env)["COMPOSE_PROJECT_NAME"]
    assert names["bw-one"] != names["bw-two"]
    # The advice the refusal used to give: files moved aside, same directory, hence the same project and its bw-data.
    old = stack_dir(script, tmp_path, "--database", "postgresql")
    old_name = env_map((old / ".env").read_text())["COMPOSE_PROJECT_NAME"]
    (old / ".env").rename(tmp_path / "env.aside")
    (old / "docker-compose.yml").rename(tmp_path / "compose.aside")
    _, env, result = render(script, old, "--full", "--database", "mysql")
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)["COMPOSE_PROJECT_NAME"] == old_name


# The recorded engine, not the order of the lines, picks the database password.

PASSWORD_FOREIGN = {"mariadb": "POSTGRES_PASSWORD", "mysql": "MARIADB_PASSWORD", "postgresql": "MARIADB_PASSWORD"}


def mixed_env(directory, engine, layout):
    """Rewrite the .env of a bundled stack so it also holds another engine's password variable, in the given order."""
    env_file = directory / ".env"
    lines = env_file.read_text().splitlines()
    foreign = f"{PASSWORD_FOREIGN[engine]}=foreign-pass-9"
    if layout == "foreign-first":
        lines.insert(next(i for i, line in enumerate(lines) if line.startswith("COMPOSE_PROJECT_NAME=")), foreign)
    elif layout == "foreign-last":
        lines.append(foreign)
    else:  # the engine line after both passwords
        engine_line = next((line for line in lines if line.startswith("BW_DB_ENGINE=")), None)
        lines.insert(next(i for i, line in enumerate(lines) if line.startswith("COMPOSE_PROJECT_NAME=")), foreign)
        if engine_line:
            lines.remove(engine_line)
            lines.append(engine_line)
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize("layout", ["foreign-first", "foreign-last", "engine-last"])
@pytest.mark.parametrize("engine", ["mariadb", "mysql", "postgresql"])
def test_the_password_is_picked_by_the_recorded_engine_not_by_line_order(script, tmp_path, engine, layout):
    directory = stack_dir(script, tmp_path, *ENGINES[engine])
    stored = env_map((directory / ".env").read_text())[PASSWORD_VARS[engine]]
    mixed_env(directory, engine, layout)
    result = run(script, "ask", "--docker", "--yes", "--compose-dir", str(directory), env={"TEST_PRINT": "DOCKER_DB_PASSWORD_GENERATED DOCKER_DB_ENGINE"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result) == {"DOCKER_DB_PASSWORD_GENERATED": stored, "DOCKER_DB_ENGINE": engine}


@pytest.mark.parametrize("layout", ["foreign-first", "foreign-last"])
@pytest.mark.parametrize("engine", ["mariadb", "postgresql"])
def test_a_rerun_keeps_the_engine_password_and_carries_the_other_variable_over(script, tmp_path, engine, layout):
    directory = stack_dir(script, tmp_path, *ENGINES[engine])
    stored = env_map((directory / ".env").read_text())[PASSWORD_VARS[engine]]
    mixed_env(directory, engine, layout)
    result = run(script, "rerun", "--docker", "--yes", "--compose-dir", str(directory), env={"TEST_PRESET": preset()})
    assert result.returncode == 0, result.stdout + result.stderr
    after = env_map((directory / ".env").read_text())
    assert after[PASSWORD_VARS[engine]] == stored
    assert after[PASSWORD_FOREIGN[engine]] == "foreign-pass-9", "the variable of the other engine is carried over, not dropped"
    uri = uri_anchor(yaml.safe_load((directory / "docker-compose.yml").read_text()))
    assert "${" + PASSWORD_VARS[engine] + "}" in uri


@pytest.mark.parametrize("engine", ["mariadb", "postgresql"])
def test_an_external_stack_does_not_load_a_bundled_password(script, tmp_path, engine):
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    with (directory / ".env").open("a", encoding="utf-8") as handle:
        handle.write(f"{PASSWORD_VARS[engine]}=left-over-pass-9\n")
    result = run(script, "ask", "--docker", "--yes", "--compose-dir", str(directory), env={"TEST_PRINT": "DOCKER_DB_PASSWORD_GENERATED"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert fields(result).get("DOCKER_DB_PASSWORD_GENERATED", "") == ""


# --------------------------------------------------------------------------- review fixes 2 (BW-2920, BW-2926)
# A stubbed `docker` first on PATH, in front of a copy of the host tools without any docker binary: nothing here
# touches a real daemon.

DOCKER_STUB = """#!/bin/sh
echo "$*" >> "$STUB_LOG"
[ "$STUB_DAEMON" = down ] && exit 1
if [ "$1" = compose ]; then
    env | sed 's/=.*//' >> "$STUB_LOG.env"
    env | grep '^DOCKER_' >> "$STUB_LOG.dockerenv"
    echo "--" >> "$STUB_LOG.dockerenv"
    echo "--" >> "$STUB_LOG.env"
fi
if [ "$1 $2 $3" = "ps -a -q" ]; then
    [ -n "$STUB_PS_FAIL" ] && { echo "$STUB_PS_FAIL" >&2; exit 1; }
    for a in "$@"; do
        case "$a" in
            label=com.docker.compose.project=*) want_p="${a#label=com.docker.compose.project=}" ;;
            label=com.docker.compose.project.working_dir=*) want_d="${a#label=com.docker.compose.project.working_dir=}" ;;
        esac
    done
    for c in $STUB_CONTAINERS; do
        p="${c%%@*}"; r="${c#*@}"; d="${r%@*}"; id="${r##*@}"
        if [ "$p" = "$want_p" ] && [ "$d" = "$want_d" ]; then echo "$id"; fi
    done
    exit 0
fi
if [ "$1 $2" = "volume ls" ]; then
    [ -n "$STUB_LS_FAIL" ] && { echo "$STUB_LS_FAIL" >&2; exit 1; }
    for a in "$@"; do case "$a" in name=*) want="${a#name=}" ;; esac; done
    for v in $STUB_VOLUMES; do case "$v" in *"$want"*) echo "$v" ;; esac; done
    exit 0
fi
if [ "$1 $2" = "volume inspect" ]; then
    for v in $STUB_VOLUMES; do
        if [ "$v" = "$3" ]; then echo "[{\\"Name\\": \\"$3\\"}]"; exit 0; fi
    done
    echo "Error response from daemon: get $3: no such volume" >&2
    exit 1
fi
exit 0
"""


@pytest.fixture(scope="module")
def toolbox(tmp_path_factory):
    """A directory of links to every host tool except docker, to stand behind the stub (the host has a real docker)."""
    farm = tmp_path_factory.mktemp("tools")
    for source_dir in ("/usr/bin", "/bin"):
        for entry in Path(source_dir).iterdir():
            if entry.name.startswith("docker") or (farm / entry.name).is_symlink():
                continue
            (farm / entry.name).symlink_to(entry)
    return farm


@pytest.fixture
def stub_env(tmp_path_factory, toolbox):
    def make(volumes=(), daemon="up", docker=True, **extra):
        stub_dir = tmp_path_factory.mktemp("stub")
        log = stub_dir / "docker.log"
        log.write_text("")
        if docker:
            (stub_dir / "docker").write_text(DOCKER_STUB, encoding="utf-8")
            (stub_dir / "docker").chmod(0o755)
        env = {
            "PATH": f"{stub_dir}:{toolbox}",
            "STUB_LOG": str(log),
            "STUB_VOLUMES": " ".join(volumes),
            "STUB_DAEMON": daemon,
            "TEST_PRESET": preset(DOCKER_DB_PASSWORD_GENERATED=DB_PASSWORD),
        }
        env.update(extra)
        return env, log

    return make


def stub_calls(log):
    return log.read_text(encoding="utf-8").splitlines()


def lookups(log, volume):
    """The volume lookups of the run for this volume name."""
    return [call for call in stub_calls(log) if call.startswith("volume ") and f"name={volume}" in call.split()]


# --- 1. the database options are checked before a same-version re-run exits "already running"

SAME_VERSION_REFUSALS = {
    "uri-and-db-user": (EXTERNAL_FLAGS, ["--database-uri", EXPLICIT_URI, "--db-user", "other"], "cannot be combined"),
    "uri-and-db-name": (EXTERNAL_FLAGS, ["--database-uri", EXPLICIT_URI, "--db-name", "other"], "cannot be combined"),
    "uri-and-db-password": (EXTERNAL_FLAGS, ["--database-uri", EXPLICIT_URI, "--db-password", "Ext-secret_1"], "cannot be combined"),
    "uri-and-db-host": (EXTERNAL_FLAGS, ["--database-uri", EXPLICIT_URI, "--db-host", "h"], "cannot be combined"),
    "stored-uri-and-db-user": (EXTERNAL_FLAGS, ["--db-user", "other"], "stored DATABASE_URI"),
    "stored-uri-and-db-name": (EXTERNAL_FLAGS, ["--db-name", "other"], "stored DATABASE_URI"),
    "stored-uri-and-db-password": (EXTERNAL_FLAGS, ["--db-password", "Other-secret_2"], "stored DATABASE_URI"),
    "bundled-and-db-user": ([], ["--db-user", "other"], "describe an existing server"),
    "bundled-and-db-host": (["--database", "postgresql"], ["--db-host", "h"], "Database engine mismatch"),
    "bundled-and-uri": (["--database", "mysql"], ["--database", "mysql", "--database-uri", EXPLICIT_URI], "describe an existing server"),
    "engine-mariadb-to-postgresql": ([], ["--database", "postgresql"], "Database engine mismatch"),
    "engine-postgresql-to-mysql": (["--database", "postgresql"], ["--database", "mysql"], "Database engine mismatch"),
    "engine-mariadb-to-external": ([], ["--database-uri", EXPLICIT_URI], "Database engine mismatch"),
    "engine-external-to-mariadb": (EXTERNAL_FLAGS, ["--database", "mariadb"], "Database engine mismatch"),
    "sqlite-uri": (EXTERNAL_FLAGS, ["--database-uri", "sqlite:////data/test.sqlite"], SQLITE_REFUSAL),
    "sqlite-none": (["--database", "postgresql"], ["--database", "none"], "SQLite) is not available"),
}


@pytest.mark.parametrize("case", SAME_VERSION_REFUSALS)
def test_a_same_version_rerun_refuses_a_conflicting_database_option(script, tmp_path, stub_env, case):
    installed, asked, message = SAME_VERSION_REFUSALS[case]
    directory = stack_dir(script, tmp_path, *installed)
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    env, log = stub_env()
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), *asked, env=env)
    assert result.returncode == 1, "exited 0 without refusing:\n" + result.stdout + result.stderr
    assert message in result.stderr, result.stderr
    assert "already running" not in result.stdout + result.stderr
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


@pytest.mark.parametrize(
    "kind, installed, asked, message",
    [
        (
            "--scheduler-only",
            ["--api-token", "t", "--database-uri", EXPLICIT_URI],
            ["--api-token", "t", "--db-user", "other"],
            "connects to an existing database",
        ),
        ("--ui-only", ["--database-uri", EXPLICIT_URI], ["--db-password", "Ext-secret_1"], "connects to an existing database"),
        ("--api-only", ["--database-uri", EXPLICIT_URI], ["--db-name", "other"], "connects to an existing database"),
        ("--worker", ["--manager-ip", "10.0.0.5", "--api-token", "t"], ["--api-token", "t", "--db-user", "other"], "owns no database"),
        ("--scheduler-only", ["--api-token", "t", "--database-uri", EXPLICIT_URI], ["--api-token", "t", "--database-uri", "sqlite:///x.db"], SQLITE_REFUSAL),
    ],
)
def test_a_same_version_rerun_of_a_headless_stack_refuses_a_database_option(script, tmp_path, stub_env, kind, installed, asked, message):
    directory = stack_dir(script, tmp_path, *installed, stack=kind)
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    env, _ = stub_env()
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), *asked, env=env)
    assert result.returncode == 1, "exited 0 without refusing:\n" + result.stdout + result.stderr
    assert message in result.stderr, result.stderr
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


@pytest.mark.parametrize(
    "installed, asked",
    [
        ([], []),
        (["--database", "postgresql"], ["--database", "postgresql"]),
        (EXTERNAL_FLAGS, []),
        (EXTERNAL_FLAGS, ["--db-skip-probe"]),
        (EXTERNAL_FLAGS, ["--database-uri", "postgresql+psycopg://bunkerweb:Ext-secret_1@db.example.com:5432/bw_db"]),
    ],
)
def test_a_same_version_rerun_with_no_conflicting_option_stays_a_no_op(script, tmp_path, stub_env, installed, asked):
    directory = stack_dir(script, tmp_path, *installed)
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    env, _ = stub_env()
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), *asked, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "already running" in result.stdout + result.stderr
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


# --- 2. a leftover bw-data volume of the same Compose project

LEFTOVER_ARGS = {
    "full": ["--full"],
    "manager": ["--manager", "--api-token", "shared-token", "--instances", "10.0.0.11"],
}
HEADLESS_ARGS = {
    "scheduler": ["--scheduler-only", "--api-token", "t", "--database-uri", EXPLICIT_URI],
    "ui": ["--ui-only", "--database-uri", EXPLICIT_URI],
    "api": ["--api-only", "--database-uri", EXPLICIT_URI],
    "worker": ["--worker", "--manager-ip", "10.0.0.5", "--api-token", "t"],
}


def test_a_leftover_data_volume_of_the_same_project_is_refused_with_the_real_names(script, tmp_path, stub_env):
    directory = tmp_path / "Old-Stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    text = result.stderr
    assert "old-stack_bw-data" in text and "old-stack" in text
    assert "Compose project name" in text and "earlier stack" in text
    assert "docker volume rm old-stack_bw-data" in text
    assert "wrong password" in text or "does not match" in text
    assert "CONTINUED" not in result.stdout
    assert written(directory) == []
    assert "volume rm old-stack_bw-data" not in "\n".join(stub_calls(log)), "the installer must never remove the volume itself"
    assert lookups(log, "old-stack_bw-data")


def test_an_absent_data_volume_lets_the_install_go_on(script, tmp_path, stub_env):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["another-project_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CONTINUED" in result.stdout
    assert lookups(log, "old-stack_bw-data"), "the check must ask Docker about this project's volume"


@pytest.mark.parametrize("stack", LEFTOVER_ARGS)
@pytest.mark.parametrize("engine", ["mariadb", "mysql", "postgresql"])
def test_every_bundled_engine_of_a_full_or_manager_stack_is_checked(script, tmp_path, stub_env, stack, engine):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, _ = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), *LEFTOVER_ARGS[stack], *ENGINES[engine], env=env)
    assert result.returncode == 1 and "docker volume rm old-stack_bw-data" in result.stderr, result.stdout + result.stderr
    assert written(directory) == []


@pytest.mark.parametrize("stack", LEFTOVER_ARGS)
def test_an_external_database_has_no_bw_data_to_collide_with(script, tmp_path, stub_env, stack):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), *LEFTOVER_ARGS[stack], *ENGINES["external"], env=env)
    assert result.returncode == 0 and "CONTINUED" in result.stdout, result.stdout + result.stderr
    assert not any("volume" in call for call in stub_calls(log))


@pytest.mark.parametrize("kind", HEADLESS_ARGS)
def test_the_headless_types_are_not_checked(script, tmp_path, stub_env, kind):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), *HEADLESS_ARGS[kind], env=env)
    assert result.returncode == 0 and "CONTINUED" in result.stdout, result.stdout + result.stderr
    assert not any("volume" in call for call in stub_calls(log))


@pytest.mark.parametrize("stack", ["--full", "--manager"])
def test_a_rerun_on_an_existing_stack_is_not_checked(script, tmp_path, stub_env, stack):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    args = [stack, "--api-token", "t", "--instances", "10.0.0.11"] if stack == "--manager" else [stack]
    compose, env_text, first = render(script, directory, *args)
    assert first.returncode == 0, first.stdout + first.stderr
    env, log = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), env=env)
    assert result.returncode == 0 and "CONTINUED" in result.stdout, result.stdout + result.stderr
    assert not any("volume" in call for call in stub_calls(log))


def test_without_a_docker_binary_the_lookup_fails_and_the_install_stops(script, tmp_path, stub_env):
    """_docker_ensure_runtime exits unless a verified docker exists, so this state never reaches the guard: it is an error."""
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data"], docker=False)
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1 and "CONTINUED" not in result.stdout, result.stdout + result.stderr
    assert "could not be checked" in result.stderr
    assert written(directory) == []


def test_a_daemon_that_does_not_answer_stops_the_install(script, tmp_path, stub_env):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data"], daemon="down")
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1 and "CONTINUED" not in result.stdout, result.stdout + result.stderr
    assert "could not be checked" in result.stderr
    assert "docker volume rm" not in result.stderr


@pytest.mark.parametrize("flags", [["--dry-run"], ["--dry-run", "--manager", "--api-token", "t"]])
@pytest.mark.parametrize("docker", [True, False])
def test_a_dry_run_never_asks_docker(script, tmp_path, stub_env, flags, docker):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data"], docker=docker)
    result = run(script, "parse", "--docker", "--compose-dir", str(directory), *flags, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "docker volume rm" not in result.stdout + result.stderr
    assert stub_calls(log) == []


@pytest.mark.parametrize(
    "first, second",
    [("one/BunkerWeb-New", "two/bunkerweb-new"), ("a/My Stack.v2", "b/my-stack-v2"), ("x/bunkerweb", "y/BUNKERWEB")],
)
def test_two_paths_that_resolve_to_the_same_project_are_both_refused(script, tmp_path, stub_env, first, second):
    project = re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9_-]", "-", Path(first).name.lower()))
    assert project == re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9_-]", "-", Path(second).name.lower()))
    for path in (first, second):
        directory = tmp_path / path
        directory.mkdir(parents=True)
        env, _ = stub_env(volumes=[f"{project}_bw-data"])
        result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
        assert result.returncode == 1, result.stdout + result.stderr
        assert f"docker volume rm {project}_bw-data" in result.stderr and project in result.stderr
        assert written(directory) == []


def test_a_directory_whose_name_gives_another_project_is_not_refused(script, tmp_path, stub_env):
    directory = tmp_path / "new-stack"
    directory.mkdir()
    env, _ = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0 and "CONTINUED" in result.stdout, result.stdout + result.stderr


def test_the_install_flow_refuses_before_it_renders_or_starts_anything(script, tmp_path, stub_env):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "flow", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "docker volume rm old-stack_bw-data" in result.stderr
    assert written(directory) == []
    assert not any(call.startswith("compose") for call in stub_calls(log)), "nothing is pulled or started"


def test_the_engine_refusal_names_the_current_project_and_the_volume_guard(script, tmp_path):
    directory = tmp_path / "Old Stack"
    directory.mkdir()
    render(script, directory, "--full", "--database", "postgresql")
    result = stack_run(script, directory, "--database", "mysql")
    assert result.returncode == 1
    step = next(line for line in result.stderr.splitlines() if "  2. " in line)
    assert "Compose project name is different" in step
    assert "old-stack" in step
    assert "refuses a project whose database volume already exists" in step
    assert "different name" not in result.stderr


# --------------------------------------------------------------------------- review fixes 3 (BW-2920)
# --- 1. a stored DATABASE_URI is kept, or replaced as a whole, never half changed and never dropped by the same-version exit

NEW_URI = "postgresql+psycopg://bunkerweb:New-secret_3@other.example.com:5432/newdb"
CONNECTION_OPTIONS = {
    "engine": ["--db-engine", "mysql"],
    "host": ["--db-host", "other.example.com"],
    "port": ["--db-port", "3307"],
    "ssl": ["--db-ssl"],
    "ssl-verify": ["--db-ssl-verify"],
    "name": ["--db-name", "newdb"],
    "user": ["--db-user", "newuser"],
    "password": ["--db-password", "New-secret_3"],
    "uri": ["--database-uri", NEW_URI],
}
COMPLETE = {"engine", "host", "password"}
REFUSAL_TEXT = {
    "conflict": "cannot be combined",
    "credentials": "stored DATABASE_URI",
    "incomplete": "--database external in non-interactive mode requires --database-uri, or: ",
}


def expected_outcome(names):
    """(outcome, refusal kind) of a same-version re-run of an external stack that gives these connection options."""
    if "uri" in names:
        return ("refused", "conflict") if names - {"uri"} else ("replaced", None)
    if not names:
        return "noop", None
    if COMPLETE <= names:
        return "replaced", None
    return "refused", ("credentials" if names <= {"name", "user", "password"} else "incomplete")


def built_uri(names):
    if "uri" in names:
        return NEW_URI
    scheme = "mysql+pymysql"
    query = ("?ssl=true&ssl_verify_cert=true") if "ssl" in names else ""
    user = "newuser" if "user" in names else "bunkerweb"
    name = "newdb" if "name" in names else "bw_db"
    port = "3307" if "port" in names else "3306"
    return f"{scheme}://{user}:New-secret_3@other.example.com:{port}/{name}{query}"


def snapshot(directory):
    return {p.name: p.read_bytes() for p in directory.iterdir()}


def subsets():
    names = list(CONNECTION_OPTIONS)
    for size in range(len(names) + 1):
        yield from (set(c) for c in combinations(names, size))


def run_rerun(script, base, names, env):
    """One same-version re-run in a private copy of the stack, so a replacement cannot leak into the next case."""
    directory = base.parent / ("copy-" + ("-".join(sorted(names)) or "none"))
    shutil.copytree(base, directory)
    args = [a for name in CONNECTION_OPTIONS if name in names for a in CONNECTION_OPTIONS[name]]
    result = run(
        script,
        "render",
        "--docker",
        "--yes",
        "--compose-dir",
        str(directory),
        *args,
        env={**env, "TEST_PRINT": "DOCKER_RECONFIGURATION DOCKER_PULL DOCKER_DB_REPLACED"},
    )
    return directory, result


def test_every_subset_of_the_connection_options_is_refused_or_a_complete_replacement(script, tmp_path, stub_env):
    base = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    before = snapshot(base)
    stored = env_map((base / ".env").read_text())["DATABASE_URI"]
    env, _ = stub_env()
    cases = list(subsets())
    with ThreadPoolExecutor(max_workers=8) as pool:
        runs = list(pool.map(lambda names: run_rerun(script, base, names, env), cases))
    wrong = []
    for names, (directory, result) in zip(cases, runs):
        want, kind = expected_outcome(names)
        text = result.stdout + result.stderr
        label = ", ".join(sorted(names)) or "(none)"
        if result.returncode == 1:
            got = "refused"
            if REFUSAL_TEXT[kind or "conflict"] not in text or "already running" in text or snapshot(directory) != before:
                wrong.append(f"{label}: refused, but the message or the directory is wrong\n{text}")
                continue
        elif result.returncode == 0 and "applying the new database connection" not in text:
            assert "already running" in text, text
            got = "noop"
            if snapshot(directory) != before:
                wrong.append(f"{label}: a no-op that changed the directory")
        elif result.returncode == 0:
            got = "replaced"
            state = fields(result)
            new_env = env_map((directory / ".env").read_text())
            if (state["DOCKER_RECONFIGURATION"], state["DOCKER_PULL"]) != ("yes", "no") or new_env["DATABASE_URI"] != built_uri(names):
                wrong.append(f"{label}: replaced, but {state} / {new_env['DATABASE_URI']}")
            if "replaces the stored DATABASE_URI" not in result.stderr:
                wrong.append(f"{label}: replaced without the warning")
        else:
            got = f"rc={result.returncode}"
        if got != want:
            wrong.append(f"{label}: wanted {want}, got {got}\n{text}")
    assert stored != NEW_URI
    assert not wrong, f"{len(wrong)} of {len(cases)} subsets:\n" + "\n".join(wrong[:12])


def test_the_db_host_and_db_user_pair_of_the_review_is_refused_naming_what_is_missing(script, tmp_path, stub_env):
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    before = snapshot(directory)
    env, _ = stub_env()
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), "--db-host", "h.example.com", "--db-user", "u", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "requires --database-uri, or: --db-engine --db-password" in result.stderr
    assert "already running" not in result.stdout + result.stderr
    assert snapshot(directory) == before


def test_an_interactive_partial_replacement_is_refused_too_since_no_prompt_follows_a_same_version_exit(script, tmp_path, stub_env):
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    before = snapshot(directory)
    env, _ = stub_env(TEST_INTERACTIVE="1")
    result = run(script, "render", "--docker", "--compose-dir", str(directory), "--db-host", "h.example.com", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "--db-engine --db-password" in result.stderr and "already running" not in result.stdout + result.stderr
    assert snapshot(directory) == before


@pytest.mark.parametrize(
    "asked",
    [
        ["--database-uri", "postgresql+psycopg://bunkerweb:Ext-secret_1@db.example.com:5432/bw_db"],
        ["--db-engine", "postgresql", "--db-host", "db.example.com", "--db-password", "Ext-secret_1"],
        [
            "--db-engine",
            "postgresql",
            "--db-host",
            "db.example.com",
            "--db-password",
            "Ext-secret_1",
            "--db-user",
            "bunkerweb",
            "--db-name",
            "bw_db",
            "--db-port",
            "5432",
        ],
    ],
    ids=["same-uri", "same-options", "same-options-spelled-out"],
)
def test_a_rerun_that_gives_the_stored_connection_again_stays_a_no_op(script, tmp_path, stub_env, asked):
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    before = snapshot(directory)
    env, _ = stub_env()
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), *asked, env=env)
    assert result.returncode == 0 and "already running" in result.stdout + result.stderr, result.stdout + result.stderr
    assert snapshot(directory) == before


@pytest.mark.parametrize("kind", ["--scheduler-only", "--ui-only", "--api-only"])
def test_a_headless_rerun_with_another_database_uri_replaces_the_stored_one(script, tmp_path, stub_env, kind):
    extra = ["--api-token", "t"] if kind == "--scheduler-only" else []
    directory = stack_dir(script, tmp_path, *extra, "--database-uri", EXPLICIT_URI, stack=kind)
    env, _ = stub_env()
    result = run(
        script,
        "render",
        "--docker",
        "--yes",
        "--compose-dir",
        str(directory),
        kind,
        *extra,
        "--database-uri",
        NEW_URI,
        env={**env, "TEST_PRINT": "DOCKER_RECONFIGURATION DOCKER_PULL"},
    )
    assert result.returncode == 0 and "applying the new database connection" in result.stdout + result.stderr, result.stdout + result.stderr
    assert fields(result) == {"DOCKER_RECONFIGURATION": "yes", "DOCKER_PULL": "no"}
    assert "replaces the stored DATABASE_URI" in result.stderr
    assert env_map((directory / ".env").read_text())["DATABASE_URI"] == NEW_URI


def test_a_replacement_runs_the_reconfiguration_path_of_the_install_flow(script, tmp_path, stub_env):
    """Same as the TOTP key repair: .env re-rendered, `up -d --pull never`, no image pulled, the new URI in .env."""
    directory = stack_dir(script, tmp_path, *EXTERNAL_FLAGS)
    env, log = stub_env()
    result = run(
        script,
        "flowfast",
        "--docker",
        "--yes",
        "--compose-dir",
        str(directory),
        "--db-engine",
        "mysql",
        "--db-host",
        "other.example.com",
        "--db-password",
        "New-secret_3",
        env=env,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    calls = stub_calls(log)
    assert any(call.endswith(" up -d --pull never") for call in calls), calls
    assert not any(call.split()[-1] == "pull" for call in calls), calls
    assert env_map((directory / ".env").read_text())["DATABASE_URI"] == "mysql+pymysql://bunkerweb:New-secret_3@other.example.com:3306/bw_db"
    assert "replaces the stored DATABASE_URI" in result.stderr
    assert "Applying the new database connection" in result.stdout + result.stderr
    assert "reconfigured" in result.stdout + result.stderr


# --- 2. one effective Compose project name


def compose_calls(log):
    return [call for call in stub_calls(log) if call.startswith("compose ")]


def test_every_compose_call_carries_the_one_project_name_whatever_the_operator_exported(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, log = stub_env(COMPOSE_PROJECT_NAME="oldstack")
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    compose = compose_calls(log)
    assert compose and all(call.startswith("compose -p fresh-stack ") for call in compose), compose
    assert lookups(log, "fresh-stack_bw-data") and not lookups(log, "oldstack_bw-data")
    assert not any("oldstack" in call for call in stub_calls(log))
    assert re.search(r"COMPOSE_PROJECT_NAME.*oldstack.*ignored|ignored.*COMPOSE_PROJECT_NAME.*oldstack", result.stderr), result.stderr
    assert env_map((directory / ".env").read_text())["COMPOSE_PROJECT_NAME"] == "fresh-stack"


def test_without_an_exported_name_the_wrapper_passes_the_same_name_and_says_nothing(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, log = stub_env()
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert all(call.startswith("compose -p fresh-stack ") for call in compose_calls(log))
    assert "COMPOSE_PROJECT_NAME" not in result.stderr


def test_an_exported_name_does_not_hide_the_leftover_volume_of_the_stack_name(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["fresh-stack_bw-data"], COMPOSE_PROJECT_NAME="oldstack")
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1 and "docker volume rm fresh-stack_bw-data" in result.stderr, result.stdout + result.stderr
    assert compose_calls(log) == []
    assert written(directory) == []


def test_an_exported_name_that_owns_a_volume_does_not_block_a_stack_of_another_name(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["oldstack_bw-data"], COMPOSE_PROJECT_NAME="oldstack")
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert all(call.startswith("compose -p fresh-stack ") for call in compose_calls(log))


def test_a_renamed_directory_keeps_the_recorded_project_name_in_every_compose_call(script, tmp_path, stub_env):
    first = tmp_path / "first-name"
    first.mkdir()
    assert render(script, first, "--full")[2].returncode == 0
    second = tmp_path / "second-name"
    first.rename(second)
    env, log = stub_env(COMPOSE_PROJECT_NAME="oldstack")
    result = run(script, "render", "--docker", "--yes", "--compose-dir", str(second), env=env)
    assert result.returncode == 0 and "already running" in result.stdout + result.stderr, result.stdout + result.stderr
    compose = compose_calls(log)
    assert compose and all(call.startswith("compose -p first-name ") for call in compose), compose


@pytest.mark.skipif(not shutil.which("docker"), reason="docker compose is not installed")
@pytest.mark.parametrize("exported", [None, "oldstack", "Other_Name"], ids=["unset", "lowercase", "mixed-case"])
def test_docker_compose_resolves_the_project_name_the_guard_uses(script, tmp_path, exported):
    """A parse only (`docker compose config`): nothing is started and no daemon is asked."""
    directory = tmp_path / "Fresh Stack"
    directory.mkdir()
    env = {"TEST_PRESET": preset(DOCKER_DB_PASSWORD_GENERATED=DB_PASSWORD)}
    if exported:
        env["COMPOSE_PROJECT_NAME"] = exported
    result = run(script, "config", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if line.startswith(("PROJECT=", "RESOLVED=")))
    assert values == {"PROJECT": "fresh-stack", "RESOLVED": "fresh-stack"}, values


# --- 3. the volume check is skipped only for a stack of the installer that owns a bundled database

FOREIGN_DIRECTORIES = {
    "env-only": {".env": "FOO=bar\n"},
    "empty-env": {".env": ""},
    "env-and-foreign-compose": {".env": "FOO=bar\n", "docker-compose.yml": "services: {}\n"},
    "marker-of-another-type": {
        ".env": "# BunkerWeb Docker stack (bogus) \u2014 generated by install-bunkerweb.sh\nFOO=1\n",
        "docker-compose.yml": "services: {}\n",
    },
    "marker-without-compose": {".env": "# BunkerWeb Docker stack (full) \u2014 generated by install-bunkerweb.sh\nFOO=1\n"},
}


@pytest.mark.parametrize("name", FOREIGN_DIRECTORIES)
def test_a_directory_that_is_not_a_recognised_stack_is_checked_whatever_files_it_holds(script, tmp_path, stub_env, name):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    for filename, content in FOREIGN_DIRECTORIES[name].items():
        (directory / filename).write_text(content, encoding="utf-8")
    before = snapshot(directory)
    env, log = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--overwrite-compose", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1 and "docker volume rm old-stack_bw-data" in result.stderr, result.stdout + result.stderr
    assert "CONTINUED" not in result.stdout
    assert snapshot(directory) == before


def test_a_stack_recorded_without_a_bundled_database_may_not_claim_the_volume_of_another_life(script, tmp_path, stub_env):
    """--force-type-change from a worker to a full stack: the worker never owned bw-data, so the volume is foreign."""
    directory = stack_dir(script, tmp_path, "--manager-ip", "10.0.0.5", "--api-token", "t", stack="--worker")
    env, _ = stub_env(volumes=["stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", "--force-type-change", env=env)
    assert result.returncode == 1 and "docker volume rm stack_bw-data" in result.stderr, result.stdout + result.stderr


@pytest.mark.parametrize("stack", ["--full", "--manager"])
@pytest.mark.parametrize("engine", ["mariadb", "postgresql"])
def test_a_recognised_stack_of_the_installer_reuses_its_own_volume(script, tmp_path, stub_env, stack, engine):
    args = [stack, "--api-token", "t", "--instances", "10.0.0.11"] if stack == "--manager" else [stack]
    directory = tmp_path / "old-stack"
    directory.mkdir()
    assert render(script, directory, *args, *ENGINES[engine])[2].returncode == 0
    env, log = stub_env(volumes=["old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), env=env)
    assert result.returncode == 0 and "CONTINUED" in result.stdout, result.stdout + result.stderr
    assert not any(call.startswith("volume ") for call in stub_calls(log))


# --- 4. a failed lookup is not an absent volume


def test_the_lookup_is_one_exact_name_query_and_never_an_inspect(script, tmp_path, stub_env):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env()
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0 and "CONTINUED" in result.stdout, result.stdout + result.stderr
    volume_calls = [call for call in stub_calls(log) if call.startswith("volume ")]
    assert volume_calls == ["volume ls -q --filter name=old-stack_bw-data"], volume_calls


def test_a_name_that_only_contains_the_volume_name_is_not_this_volume(script, tmp_path, stub_env):
    """The name filter is a substring match: the volumes below come back from the lookup and none of them is the one."""
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(volumes=["old-stack_bw-data-backup", "prefix-old-stack_bw-data", "old-stack_bw-data2"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0 and "CONTINUED" in result.stdout, result.stdout + result.stderr
    assert lookups(log, "old-stack_bw-data")


def test_the_exact_volume_among_substring_matches_is_still_refused(script, tmp_path, stub_env):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, _ = stub_env(volumes=["old-stack_bw-data-backup", "old-stack_bw-data"])
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1 and "docker volume rm old-stack_bw-data" in result.stderr, result.stdout + result.stderr


@pytest.mark.parametrize("failure", ["permission denied while trying to connect to the Docker daemon socket", "error during connect: daemon hiccup"])
def test_a_failed_lookup_stops_the_install_and_says_why(script, tmp_path, stub_env, failure):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, _ = stub_env(volumes=["old-stack_bw-data"], STUB_LS_FAIL=failure)
    result = run(script, "leftover", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1 and "CONTINUED" not in result.stdout, result.stdout + result.stderr
    assert "could not be checked" in result.stderr and "old-stack_bw-data" in result.stderr
    assert failure in result.stderr, "the reason Docker gave is shown"
    assert "Nothing was changed" in result.stderr
    assert "docker volume rm" not in result.stderr, "an unknown state must not suggest deleting data"
    assert written(directory) == []


def test_a_failed_lookup_stops_the_whole_flow_before_anything_is_rendered(script, tmp_path, stub_env):
    directory = tmp_path / "old-stack"
    directory.mkdir()
    env, log = stub_env(STUB_LS_FAIL="permission denied")
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 1 and "could not be checked" in result.stderr
    assert written(directory) == [] and compose_calls(log) == []


def test_the_result_message_warns_about_the_exported_name_before_the_manage_commands(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, _ = stub_env(COMPOSE_PROJECT_NAME="oldstack")
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    text = result.stdout
    assert "unset COMPOSE_PROJECT_NAME" in text and text.index("unset COMPOSE_PROJECT_NAME") < text.index("docker compose ps")
    quiet_env, _ = stub_env()
    other = tmp_path / "other-stack"
    other.mkdir()
    assert "unset COMPOSE_PROJECT_NAME" not in run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(other), "--full", env=quiet_env).stdout


# --------------------------------------------------------------------------- review fixes 4 (BW-2920)
# --- 1. an exported COMPOSE_PROJECT_NAME never moves an existing stack to another project

HISTORICAL = "historical"
BARE_ID = "0123456789ab"


def recorded_stack(script, tmp_path):
    """A stack of the installer whose .env records the project `recorded` (the directory is named `stack`)."""
    directory = stack_dir(script, tmp_path)
    env_file = directory / ".env"
    text = env_file.read_text(encoding="utf-8")
    assert "COMPOSE_PROJECT_NAME=stack\n" in text
    env_file.write_text(text.replace("COMPOSE_PROJECT_NAME=stack\n", "COMPOSE_PROJECT_NAME=recorded\n"), encoding="utf-8")
    return directory


def container(project, directory, ident=BARE_ID):
    return f"{project}@{Path(directory).resolve()}@{ident}"


def rerun_with(script, directory, env):
    return run(script, "render", "--docker", "--yes", "--compose-dir", str(directory), env=env)


def lookup_calls(log):
    return [call for call in stub_calls(log) if call.startswith(("ps -a -q", "volume "))]


OWNERSHIP_STOPS = {
    "exported-name-owns-the-running-stack": dict(containers=[(HISTORICAL, "here")], volumes=[], message="second stack"),
    "both-projects-have-containers": dict(containers=[(HISTORICAL, "here"), ("recorded", "here")], volumes=[], message="both"),
    "stopped-stack-only-the-exported-volume": dict(containers=[], volumes=["historical_bw-data"], message="second stack"),
    "mixed-case-export-is-the-same-project": dict(containers=[(HISTORICAL, "here")], volumes=[], message="second stack", exported="Historical"),
}
OWNERSHIP_GOES_ON = {
    "installer-name-owns-the-stack": dict(containers=[("recorded", "here")], volumes=[]),
    "nothing-runs-and-no-volume": dict(containers=[], volumes=[]),
    "installer-volume-only": dict(containers=[], volumes=["recorded_bw-data"]),
    "exported-project-belongs-to-another-directory": dict(containers=[(HISTORICAL, "elsewhere")], volumes=[]),
}


def containers_of(directory, specs):
    return " ".join(container(project, directory if where == "here" else "/srv/other") for project, where in specs)


@pytest.mark.parametrize("name", OWNERSHIP_STOPS)
def test_an_exported_project_name_that_owns_the_stack_stops_the_run_before_anything_acts(script, tmp_path, stub_env, name):
    case = OWNERSHIP_STOPS[name]
    directory = recorded_stack(script, tmp_path)
    before = snapshot(directory)
    env, log = stub_env(
        volumes=case["volumes"], COMPOSE_PROJECT_NAME=case.get("exported", HISTORICAL), STUB_CONTAINERS=containers_of(directory, case["containers"])
    )
    result = rerun_with(script, directory, env)
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert HISTORICAL in result.stderr.lower() and "recorded" in result.stderr and "Nothing was changed" in result.stderr, result.stderr
    assert case["message"] in result.stderr, result.stderr
    assert "COMPOSE_PROJECT_NAME=historical" in result.stderr, "the way out names the value to record"
    assert compose_calls(log) == [], "no Compose call may act on the stack before the ownership is settled"
    assert snapshot(directory) == before


@pytest.mark.parametrize("name", OWNERSHIP_GOES_ON)
def test_an_exported_project_name_that_does_not_own_the_stack_is_ignored_with_the_notice(script, tmp_path, stub_env, name):
    case = OWNERSHIP_GOES_ON[name]
    directory = recorded_stack(script, tmp_path)
    env, log = stub_env(volumes=case["volumes"], COMPOSE_PROJECT_NAME=HISTORICAL, STUB_CONTAINERS=containers_of(directory, case["containers"]))
    result = rerun_with(script, directory, env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(log) and all(call.startswith("compose -p recorded ") for call in compose_calls(log))


@pytest.mark.parametrize("failing", ["containers", "volumes"])
def test_a_failed_ownership_lookup_is_not_a_clean_bill(script, tmp_path, stub_env, failing):
    directory = recorded_stack(script, tmp_path)
    before = snapshot(directory)
    extra = (
        {"STUB_PS_FAIL": "permission denied while trying to connect to the Docker daemon socket"}
        if failing == "containers"
        else {"STUB_LS_FAIL": "daemon hiccup"}
    )
    env, log = stub_env(COMPOSE_PROJECT_NAME=HISTORICAL, **extra)
    result = rerun_with(script, directory, env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "could not be checked" in result.stderr and "Nothing was changed" in result.stderr, result.stderr
    assert extra.get("STUB_PS_FAIL", extra.get("STUB_LS_FAIL")) in result.stderr, "the reason Docker gave is shown"
    assert compose_calls(log) == [] and snapshot(directory) == before


def test_without_a_conflicting_export_the_ownership_is_not_looked_up(script, tmp_path, stub_env):
    directory = recorded_stack(script, tmp_path)
    for exported in (None, "recorded", "Recorded"):
        env, log = stub_env(**({"COMPOSE_PROJECT_NAME": exported} if exported else {}))
        result = rerun_with(script, directory, env)
        assert result.returncode == 0, result.stdout + result.stderr
        assert lookup_calls(log) == [], exported


def test_a_fresh_install_ignores_the_exported_name_without_asking_who_owns_what(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, log = stub_env(COMPOSE_PROJECT_NAME=HISTORICAL, STUB_CONTAINERS=container(HISTORICAL, directory))
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not [call for call in lookup_calls(log) if call.startswith("ps ")]
    assert all(call.startswith("compose -p fresh-stack ") for call in compose_calls(log))


def test_recording_the_owning_name_in_the_env_is_a_way_out(script, tmp_path, stub_env):
    """The stop says: set COMPOSE_PROJECT_NAME=<exported> in the .env. Doing that makes the next run use it everywhere."""
    directory = recorded_stack(script, tmp_path)
    containers = container(HISTORICAL, directory)
    env, log = stub_env(COMPOSE_PROJECT_NAME=HISTORICAL, STUB_CONTAINERS=containers)
    assert rerun_with(script, directory, env).returncode == 1
    env_file = directory / ".env"
    env_file.write_text(
        env_file.read_text(encoding="utf-8").replace("COMPOSE_PROJECT_NAME=recorded\n", f"COMPOSE_PROJECT_NAME={HISTORICAL}\n"), encoding="utf-8"
    )
    env, log = stub_env(COMPOSE_PROJECT_NAME=HISTORICAL, STUB_CONTAINERS=containers)
    result = rerun_with(script, directory, env)
    assert result.returncode == 0 and "already running" in result.stdout + result.stderr, result.stdout + result.stderr
    assert compose_calls(log) and all(call.startswith("compose -p historical ") for call in compose_calls(log))
    assert lookup_calls(log) == [], "the exported name is now the installer's own: nothing to settle"
    assert "ignored" not in result.stderr
    assert env_map(env_file.read_text(encoding="utf-8"))["COMPOSE_PROJECT_NAME"] == HISTORICAL


# --- 2. the .env the installer wrote is the only source of its own variables for every Compose call

ENV_NAME_LAYOUTS = {
    "plain": "{n}=from-env\n",
    "export-prefix": "export {n}=from-env\n",
    "spaces": "  {n} = from-env\n",
    "inline-comment": "{n}=from-env # a note\n",
}


@pytest.mark.parametrize("layout", ENV_NAME_LAYOUTS)
def test_every_variable_defined_in_the_env_is_taken_out_of_the_compose_environment(script, tmp_path, stub_env, layout):
    directory = recorded_stack(script, tmp_path)
    with (directory / ".env").open("a", encoding="utf-8") as handle:
        handle.write(ENV_NAME_LAYOUTS[layout].format(n="EXTRA_FROM_ENV"))
    env, log = stub_env(
        DATABASE_URI="exported-old", TOTP_ENCRYPTION_KEYS="exported-old", EXTRA_FROM_ENV="exported-old", NOT_IN_ENV="kept", DOCKER_HOST="unix:///x"
    )
    result = rerun_with(script, directory, env)
    assert result.returncode == 0, result.stdout + result.stderr
    blocks = [set(block.split()) for block in Path(f"{log}.env").read_text(encoding="utf-8").split("--\n") if block.strip()]
    assert blocks, "compose was called"
    for names in blocks:
        assert not names & {"TOTP_ENCRYPTION_KEYS", "EXTRA_FROM_ENV"}, sorted(names)
        assert {"NOT_IN_ENV", "DOCKER_HOST"} <= names, "a variable the .env does not define still reaches Compose"


def test_the_variables_that_redirect_compose_to_other_files_or_containers_do_not_reach_it(script, tmp_path, stub_env):
    directory = recorded_stack(script, tmp_path)
    env, log = stub_env(COMPOSE_ENV_FILES="/elsewhere/.env", COMPOSE_DISABLE_ENV_FILE="true", COMPOSE_REMOVE_ORPHANS="true", COMPOSE_COMPATIBILITY="true")
    assert rerun_with(script, directory, env).returncode == 0
    names = set(Path(f"{log}.env").read_text(encoding="utf-8").split())
    assert not names & {"COMPOSE_ENV_FILES", "COMPOSE_DISABLE_ENV_FILE", "COMPOSE_REMOVE_ORPHANS", "COMPOSE_COMPATIBILITY"}, sorted(names)


def test_compose_calls_before_any_env_exists_still_run(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, log = stub_env(DATABASE_URI="exported-old")
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(log)


@pytest.mark.skipif(not shutil.which("docker"), reason="docker compose is not installed")
@pytest.mark.parametrize("stack", ["--full", "--manager"])
def test_docker_compose_resolves_the_env_value_over_an_exported_variable(script, tmp_path, stack):
    """A parse only (`docker compose config`): nothing is started and no daemon is asked. Values are compared, never printed."""
    directory = tmp_path / "stack"
    directory.mkdir()
    out = tmp_path / "resolved.json"
    args = [stack, "--database", "external", "--db-engine", "postgresql", "--db-host", "db.example.com", "--db-password", "Ext-secret_1"]
    if stack == "--manager":
        args += ["--api-token", "t", "--instances", "10.0.0.11"]
    env = {
        "TEST_PRESET": preset(),
        "TEST_OUT": str(out),
        "DATABASE_URI": "postgresql://old:old@old.example.com/old",
        "TOTP_ENCRYPTION_KEYS": "exported-old-key",
    }
    result = run(script, "configjson", "--docker", "--yes", "--compose-dir", str(directory), *args, env=env)
    assert result.returncode == 0, "the render or the validation failed"
    written_env = env_map((directory / ".env").read_text(encoding="utf-8"))
    services = json.loads(out.read_text(encoding="utf-8"))["services"]
    environment = services["bw-ui"]["environment"]
    uri_wins = environment["DATABASE_URI"] == written_env["DATABASE_URI"]
    key_wins = environment["TOTP_ENCRYPTION_KEYS"] == written_env["TOTP_ENCRYPTION_KEYS"]
    scheduler_wins = services["bw-scheduler"]["environment"]["DATABASE_URI"] == written_env["DATABASE_URI"]
    assert uri_wins, "the DATABASE_URI of the service is not the one the installer wrote"
    assert key_wins, "the TOTP_ENCRYPTION_KEYS of the service is not the one the installer wrote"
    assert scheduler_wins, "the scheduler is on another database"


def test_the_result_message_warns_about_exported_variables_that_beat_the_env_by_hand(script, tmp_path):
    (tmp_path / ".env").write_text("# marker\nDATABASE_URI=from-env\nexport TOTP_ENCRYPTION_KEYS=from-env\nHTTP_PORT=80\n", encoding="utf-8")
    preset_text = (
        f"INSTALL_TYPE=full\nDOCKER_PROJECT_DIR={tmp_path}\nDOCKER_ENV_FILE={tmp_path}/.env\nDOCKER_HTTPS_PORT=443\nDOCKER_AUTOCONF=no\nDOCKER_SYSLOG=no"
    )
    env = {"TEST_PRESET": preset_text, "DATABASE_URI": "from-shell", "TOTP_ENCRYPTION_KEYS": "from-shell", "UNRELATED": "x"}
    text = run(script, "final", "--docker", "--compose-dir", str(tmp_path), env=env).stdout
    assert "DATABASE_URI TOTP_ENCRYPTION_KEYS exported here beat the values of the .env" in text
    assert "unset DATABASE_URI TOTP_ENCRYPTION_KEYS" in text and text.index("unset DATABASE_URI") < text.index("docker compose ps")
    assert "from-shell" not in text and "HTTP_PORT" not in text and "UNRELATED" not in text
    assert "beat the values" not in run(script, "final", "--docker", "--compose-dir", str(tmp_path), env={"TEST_PRESET": preset_text}).stdout


# --------------------------------------------------------------------------- review fixes 5 (BW-2920)
# --- 1. no container and both data volumes: which dataset is the stack's is unknown, so the run stops


def test_two_data_volumes_and_no_container_stop_the_run_with_both_ways_out(script, tmp_path, stub_env):
    directory = recorded_stack(script, tmp_path)
    before = snapshot(directory)
    env, log = stub_env(volumes=["historical_bw-data", "recorded_bw-data"], COMPOSE_PROJECT_NAME=HISTORICAL)
    result = rerun_with(script, directory, env)
    assert result.returncode == 1, result.stdout + result.stderr
    err = result.stderr
    assert "historical_bw-data" in err and "recorded_bw-data" in err and "Nothing was changed" in err, err
    assert "check which volume holds the data" in err, err
    assert "unset COMPOSE_PROJECT_NAME" in err and "COMPOSE_PROJECT_NAME=historical" in err, err
    assert compose_calls(log) == [] and snapshot(directory) == before


def test_the_down_stack_message_does_not_claim_ownership_as_a_fact(script, tmp_path, stub_env):
    directory = recorded_stack(script, tmp_path)
    env, _ = stub_env(volumes=["historical_bw-data"], COMPOSE_PROJECT_NAME=HISTORICAL)
    result = rerun_with(script, directory, env)
    assert result.returncode == 1, result.stdout + result.stderr
    err = result.stderr
    assert "historical_bw-data exists and recorded_bw-data does not" in err and "second stack on an empty" in err, err
    assert "belongs to that Compose project" not in err, err


# --- 2. no docker executable: ownership cannot be checked, so a conflicting export stops the run


def test_without_docker_a_conflicting_export_stops_the_run_before_anything_changes(script, tmp_path, stub_env):
    directory = recorded_stack(script, tmp_path)
    before = snapshot(directory)
    env, log = stub_env(docker=False, COMPOSE_PROJECT_NAME=HISTORICAL)
    result = rerun_with(script, directory, env)
    assert result.returncode == 1, result.stdout + result.stderr
    err = result.stderr
    assert "cannot be checked without Docker" in err and "Nothing was changed" in err, err
    assert "Install Docker and run the installer again with COMPOSE_PROJECT_NAME still exported" in err, err
    # Without the export the retry skips the ownership check and could start the recorded project on an empty volume.
    assert "unset COMPOSE_PROJECT_NAME" not in result.stdout + err, result.stdout + err
    assert snapshot(directory) == before


@pytest.mark.parametrize("exported", [None, "recorded", "Recorded"])
def test_without_docker_no_stop_when_no_name_conflicts(script, tmp_path, stub_env, exported):
    directory = recorded_stack(script, tmp_path)
    env, _ = stub_env(docker=False, **({"COMPOSE_PROJECT_NAME": exported} if exported else {}))
    result = rerun_with(script, directory, env)
    assert "cannot be checked without Docker" not in result.stderr, result.stderr


def test_without_docker_no_stop_when_no_stack_is_detected(script, tmp_path, stub_env):
    directory = tmp_path / "fresh-stack"
    directory.mkdir()
    env, _ = stub_env(docker=False, COMPOSE_PROJECT_NAME=HISTORICAL)
    result = run(script, "flowfast", "--docker", "--yes", "--compose-dir", str(directory), "--full", env=env)
    assert "cannot be checked without Docker" not in result.stderr, result.stderr


# --- 3. Docker client connection settings are never taken out of Compose's environment

CLIENT_SETTINGS = ["DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"]


def test_a_client_setting_in_the_env_reaches_compose_with_the_shell_value(script, tmp_path, stub_env):
    directory = recorded_stack(script, tmp_path)
    with (directory / ".env").open("a", encoding="utf-8") as handle:
        handle.write("".join(f"{name}=from-env\n" for name in CLIENT_SETTINGS) + "EXTRA_FROM_ENV=from-env\n")
    shell = {name: f"shell-{name}" for name in CLIENT_SETTINGS}
    env, log = stub_env(EXTRA_FROM_ENV="exported-old", **shell)
    result = rerun_with(script, directory, env)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = [set(block.split()) for block in Path(f"{log}.dockerenv").read_text(encoding="utf-8").split("--\n") if block.strip()]
    assert calls and len(calls) == len(compose_calls(log)), "one block per Compose call"
    for number, seen in enumerate(calls):
        for name, value in shell.items():
            assert f"{name}={value}" in seen, (number, name)
        assert not any("from-env" in line for line in seen), number
    assert "EXTRA_FROM_ENV" not in Path(f"{log}.env").read_text(encoding="utf-8").split(), "other .env names are still removed"


def test_the_by_hand_banner_never_tells_to_unset_a_client_setting(script, tmp_path):
    lines = "DATABASE_URI=from-env\n" + "".join(f"{name}=from-env\n" for name in CLIENT_SETTINGS)
    (tmp_path / ".env").write_text("# marker\n" + lines, encoding="utf-8")
    preset_text = (
        f"INSTALL_TYPE=full\nDOCKER_PROJECT_DIR={tmp_path}\nDOCKER_ENV_FILE={tmp_path}/.env\nDOCKER_HTTPS_PORT=443\nDOCKER_AUTOCONF=no\nDOCKER_SYSLOG=no"
    )
    env = {"TEST_PRESET": preset_text, "DATABASE_URI": "from-shell", **{name: "x" for name in CLIENT_SETTINGS}}
    text = run(script, "final", "--docker", "--compose-dir", str(tmp_path), env=env).stdout
    assert "unset DATABASE_URI" in text
    assert not any(name in text for name in CLIENT_SETTINGS), text


# --------------------------------------------------------------------------- values Compose would cut or trim (W3-INST)


def test_an_admin_password_that_compose_would_cut_at_a_comment_is_refused(script, tmp_path):
    """`ADMIN_PASSWORD=Admin #pass-1!` is read back by Compose as `Admin`."""
    _, _, result = render(script, tmp_path, "--full", extra={"UI_ADMIN_PASSWORD_INPUT": "Admin #pass-1!"})
    assert result.returncode == 1, result.stdout + result.stderr
    assert "cannot carry safely" in result.stdout + result.stderr
    assert not (tmp_path / ".env").exists()


def test_a_host_list_with_edge_blanks_is_trimmed_not_refused(script, tmp_path):
    """Compose trims an unquoted value anyway; only secrets and URIs are refused for edge blanks."""
    _, env, result = render(script, tmp_path, "--manager", "--api-token", "shared-token", "--instances", " 10.0.0.11 10.0.0.12 ")
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_map(env)["BUNKERWEB_INSTANCES"] == "10.0.0.11 10.0.0.12"
