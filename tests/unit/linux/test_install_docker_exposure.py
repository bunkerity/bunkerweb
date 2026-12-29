"""Render Docker listeners and exercise reconfiguration without starting any containers."""

import re

import pytest
import test_install_docker_parity as parity
from test_install_docker_crowdsec import settings
from test_install_docker_parity import MANAGER, URI, model

pytest_plugins = ["test_install_docker_parity"]


@pytest.fixture(autouse=True)
def api_lifecycle(monkeypatch):
    harness = parity.HARNESS.replace(
        '        "ps "*crowdsec',
        """
        "ps "*service=bw-api*) [ -z "$OLD_API" ] || echo previous_api ;;
        "inspect "*previous_api)
            echo "install-bunkerweb.sh|api|stack|bw-api|$DOCKER_PROJECT_DIR|bunkerity/bunkerweb-api:1.6.19|volume|stack_bw-api-data|/data|true;stack_bw-db;stack_bw-universe;"
            if [ "$OLD_API" = foreign ]; then echo foreign; fi ;;
        """ + '"ps "*crowdsec',
    ).replace('echo "${!#}"', 'if [[ "${!#}" != bw-api || -z "$NEW_API" || "$1 $2" != "ps -a" ]]; then echo "${!#}"; fi')
    monkeypatch.setattr(parity, "HARNESS", harness.replace("up*) echo", "up*) NEW_API=; echo"))


def listener(service):
    (port,) = service["ports"]
    return port.get("host_ip"), port["published"], port["target"]


@pytest.mark.parametrize(
    "extra", [[], ["--database", "mysql"], ["--database", "postgresql"], ["--autoconf", "--crowdsec-appsec", "--redis-host", "cache", "--database-uri", URI]]
)
def test_api_on_shared_database(deploy, extra):
    directory, run = deploy
    out = run(*extra, "--api", "--image-tag", "1.6.19")
    services = model(directory)["services"]
    api = services["bw-api"]
    assert listener(api) == ("127.0.0.1", "8888", 8888)
    assert api["environment"]["DATABASE_URI"] == services["bw-scheduler"]["environment"]["DATABASE_URI"]
    assert ("bw-db" in api["networks"]) == ("bw-db" in services)
    assert "API_TOKEN" not in api["environment"]
    password = api["environment"]["API_PASSWORD"]
    assert password and api["environment"]["API_USERNAME"] == "admin"
    assert password not in out + (directory / "docker-compose.yml").read_text()
    assert (directory / ".env").stat().st_mode & 0o777 == 0o600
    assert "http://127.0.0.1:8888" in out
    assert "START up -d --pull never" in run("--api-listen-ip", "192.0.2.3", "--api-listen-port", "9111")
    run("--image-tag", "1.6.20")
    api = model(directory)["services"]["bw-api"]
    assert listener(api) == ("192.0.2.3", "9111", 8888)
    assert password == api["environment"]["API_PASSWORD"]
    assert "http://192.0.2.3:9222" in run("--fastapi-port", "9222")


def test_add_remove_retry(deploy):
    directory, run = deploy
    run("--image-tag", "1.6.19")
    before = (directory / ".env").read_bytes()
    assert "--no-pull" in run("--api", "--no-pull", MISSING="bunkerweb-api:", rc=1)
    assert (directory / ".env").read_bytes() == before
    out = run("--enable-api", NEW_API="yes", MISSING="bunkerweb-api:")
    assert "PULL pull bw-api" in out and "START up -d --pull never" in out
    password = settings(directory)["API_PASSWORD"]
    assert "START" not in run("--no-api", OLD_API="foreign", rc=1)
    assert "REMOVE" not in run("--no-api", OLD_API="owned", SCHEDULER="unhealthy", rc=2)
    out = run("--no-api", OLD_API="owned")
    assert out.index("remained healthy") < out.index("REMOVE rm -f previous_api")
    assert "bw-api" not in model(directory)["services"]
    run("--image-tag", "1.6.20")
    assert "bw-api" not in model(directory)["services"]
    run("--api", NEW_API="yes")
    assert model(directory)["services"]["bw-api"]["environment"]["API_PASSWORD"] == password


@pytest.mark.parametrize("kind", [[], ["--autoconf", "--crowdsec", "--redis-host", "cache"]])
def test_direct_and_back(deploy, kind):
    directory, run = deploy
    run(*kind, "--image-tag", "1.6.19")
    before = (directory / "docker-compose.yml").read_bytes()
    out = run("--ui-direct")
    assert "START up -d --pull never" in out and "http://127.0.0.1:7000" in out and "/setup" not in out
    assert "192.0.2.4:7100" in run("--ui-listen-ip", "192.0.2.4", "--ui-port", "7100")
    run("--image-tag", "1.6.20")
    services = model(directory)["services"]
    ui = services["bw-ui"]
    assert not services["bw-scheduler"]["environment"].get("UI_HOST")
    assert not ui["environment"].get("UI_LISTEN_ADDR")
    assert listener(ui) == ("192.0.2.4", "7100", int(ui["environment"]["UI_LISTEN_PORT"]))
    assert listener(ui)[2] != 7000  # Existing wizard services target bw-ui:7000.
    assert "http://192.0.2.4:7200" in run("--ui-listen-port", "7200")
    assert "/setup" in run("--ui-reverse-proxy")
    assert (directory / "docker-compose.yml").read_bytes() == before
    run("--image-tag", "1.6.21")
    assert (directory / "docker-compose.yml").read_bytes() == before


@pytest.mark.parametrize(
    "kind,service,flag,port", [([*MANAGER], "bw-ui", "ui", 7000), (["--ui-only"], "bw-ui", "ui", 7000), (["--api-only"], "bw-api", "api", 8888)]
)
def test_published_service_bind(deploy, kind, service, flag, port):
    directory, run = deploy
    run(*kind, "--database-uri", URI, "--image-tag", "1.6.19")
    assert listener(model(directory)["services"][service]) == (None, str(port), port)
    out = run(f"--{flag}-listen-ip", "127.0.0.1", f"--{flag}-listen-port", "9111")
    assert "http://127.0.0.1:9111" in out
    run("--image-tag", "1.6.20")
    assert listener(model(directory)["services"][service]) == ("127.0.0.1", "9111", port)


@pytest.mark.parametrize("kind", [[], MANAGER, ["--ui-only", "--database-uri", URI]])
def test_skip_admin_and_restore(deploy, kind):
    directory, run = deploy
    out = run(*kind, "--no-ui-admin", "--image-tag", "1.6.19")
    assert "unclaimed" in out and "ADMIN_PASSWORD" not in out
    run("--image-tag", "1.6.20")
    for source in (settings(directory), model(directory)["services"]["bw-ui"]["environment"]):
        assert not {"ADMIN_USERNAME", "ADMIN_PASSWORD", "OVERRIDE_ADMIN_CREDS"} & source.keys()
        assert source["FLASK_SECRET"] and source["TOTP_ENCRYPTION_KEYS"]
    password = "SampleOnly1!"
    assert password not in run("--ui-admin-user", "new", BW_UI_ADMIN_PASSWORD=password)
    assert model(directory)["services"]["bw-ui"]["environment"]["ADMIN_PASSWORD"] == password
    run("--no-ui-admin")
    assert password not in (directory / ".env").read_text()
    assert "ADMIN_PASSWORD" not in model(directory)["services"]["bw-ui"]["environment"]


def test_wizard(deploy):
    directory, run = deploy
    assert "/setup" not in run("-n", "--image-tag", "1.6.19")
    assert "/setup" not in run("--image-tag", "1.6.20")
    services = model(directory)["services"]
    assert not services["bw-scheduler"]["environment"].get("UI_HOST")
    assert "ports" not in services["bw-ui"] and services["bw-ui"]["environment"]["ADMIN_PASSWORD"]
    assert "/setup" in run("-w")
    assert model(directory)["services"]["bw-scheduler"]["environment"]["UI_HOST"] == "http://bw-ui:7000"


def test_preview_and_prompts(deploy):
    directory, run = deploy
    out = run("--dry-run", "--api", "--no-ui-reverse-proxy", "--ui-listen-port", "7100", "--ui-port", "7100")
    assert "bw-api" in out and "127.0.0.1:8888" in out and "127.0.0.1:7100" in out
    assert not directory.exists()
    out = run("--image-tag", "1.6.19", interactive=True)
    prompts = ["Web UI Exposure yes", "BunkerWeb Setup Wizard yes", "BunkerWeb API Service no", "Web UI Admin User yes"]
    assert all(f"PROMPT {prompt}" in out for prompt in prompts)
    out = run("--image-tag", "1.6.20", interactive=True)
    assert all(f"PROMPT {prompt}" not in out for prompt in prompts)


@pytest.mark.parametrize(
    "args,reason",
    [
        ("--api-listen-ip 127.0.0.1", "--api"),
        ("--fastapi-port 9010", "--api"),
        ("--api --fastapi-port 9010 --api-listen-port 9000", "--fastapi-port"),
        ("--api --no-api", "--no-api"),
        ("--api-only --no-api", "--no-api"),
        ("--manager --enable-api", "--enable-api"),
        ("--worker --ui-direct", "--ui-direct"),
        ("--ui-direct --ui-reverse-proxy", "--ui-direct"),
        ("--ui-listen-ip 192.0.2.1", "--ui-direct"),
        ("--ui-port 7100", "--ui-direct"),
        ("--ui-direct --ui-listen-port 7000 --ui-port 7100", "--ui-port"),
        ("--ui-direct --enable-wizard", "--enable-wizard"),
        ("--ui-direct --ui-https-selfsigned", "--ui-https-selfsigned"),
        ("--manager --ui-https-selfsigned", "--ui-https-selfsigned"),
        ("--no-ui-admin --ui-admin-user demo", "--no-ui-admin"),
        ("--api-only --enable-wizard", "--enable-wizard"),
        ("--no-wizard --enable-wizard", "--no-wizard"),
        ("--api --ui-direct --ui-port 8888", "8888"),
    ],
)
def test_refuse_before_writing(deploy, args, reason):
    directory, run = deploy
    assert reason in run(*args.split(), "--dry-run", rc=1)
    assert not directory.exists()


def test_preserve_edited_compose_and_missing_bind(deploy):
    directory, run = deploy
    run("--api", "--image-tag", "1.6.19")
    env = directory / ".env"
    env.write_text(re.sub(r"^_BW_FASTAPI_BIND=.*\n", "", env.read_text(), flags=re.MULTILINE))
    assert "_BW_FASTAPI_BIND" in run("--image-tag", "1.6.20", rc=1)
    compose = directory / "docker-compose.yml"
    compose.write_text(compose.read_text() + "# user change\n")
    assert "docker-compose.yml" in run("--api-listen-ip", "127.0.0.1", rc=1)


def test_combined_listeners_with_existing_services(deploy):
    directory, run = deploy
    run("--api", "--ui-direct", "--autoconf", "--crowdsec-appsec", "--redis-host", "cache", "--api-https", "--image-tag", "1.6.19")
    run("--image-tag", "1.6.20")
    services = model(directory)["services"]
    assert {"bw-api", "bw-ui", "bw-autoconf", "crowdsec", "bw-syslog"} <= services.keys()
    assert "redis" not in services and services["bw-scheduler"]["environment"]["REDIS_HOST"] == "cache"
    assert services["bw-api"]["environment"]["AUTOCONF_MODE"] == "yes"
    assert services["bw-scheduler"]["environment"]["API_LISTEN_HTTPS"] == "yes"
    assert not services["bw-scheduler"]["environment"].get("UI_HOST")
    assert listener(services["bw-api"]) == ("127.0.0.1", "8888", 8888)
    assert listener(services["bw-ui"])[:2] == ("127.0.0.1", "7000")


def test_lost_admin_marker_does_not_reset_credentials(deploy):
    directory, run = deploy
    run("--no-ui-admin", "--image-tag", "1.6.19")
    env = directory / ".env"
    env.write_text(env.read_text().replace("BW_INSTALL_UI_ADMIN=no\n", ""))
    assert "BW_INSTALL_UI_ADMIN" in run("--image-tag", "1.6.20", rc=1)
    assert "ADMIN_PASSWORD" not in settings(directory)


def test_manager_explicit_no_wizard(deploy):
    directory, run = deploy
    run(*MANAGER, "--no-wizard", "--image-tag", "1.6.19")
    run("--image-tag", "1.6.20")
    assert not model(directory)["services"]["bw-scheduler"]["environment"].get("UI_HOST")


@pytest.mark.parametrize(
    "args,reason",
    [
        ("--api --api-listen-port 9010 --api-listen-port 9000", "--api-listen-port"),
        ("--api --fastapi-port 9010 --fastapi-port 9000", "--fastapi-port"),
        ("--ui-direct --ui-port 7100 --ui-port 7000", "--ui-port"),
        ("--ui-direct --no-ui-admin --no-wizard", "--no-wizard"),
        ("--ui-only --no-ui-admin --no-wizard", "--no-wizard"),
        ("--manager --ui-port 6379", "6379"),
    ],
)
def test_incompatible_listeners(deploy, args, reason):
    _, run = deploy
    assert reason in run(*args.split(), "--dry-run", rc=1)
