"""Run the joined installer with simulated lifecycle calls and validate the actual Compose model."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from _t7_helpers import bash
from test_install_docker_crowdsec import HARNESS

pytest_plugins = ["test_install_docker_crowdsec"]
MANAGER = ["--manager", "--instances", "10.0.0.2", "--api-token", "shared"]
WORKER = ["--worker", "--manager-ip", "10.0.0.1", "--api-token", "shared"]
URI = "mariadb+pymysql://u:p@db.example.org/db"


@pytest.fixture
def deploy(tmp_path, script):
    directory = tmp_path / "stack"
    # Dry runs exit while sourcing the installer, so stub the route lookup first.
    harness = 'ip() { echo "192.0.2.1 src ${PRIMARY_IP:-10.0.0.1}"; }\n' + HARNESS.replace('"exec -T bw-scheduler "*', '"exec -T "*')
    harness = harness.replace(
        'tui_input() { echo "$3"; }',
        """tui_input() {
            if [ "$1" = "Redis Bind Address" ]; then
                echo "BIND DEFAULT [$3]" >&3
                echo "${BIND_ANSWER-$3}"
            else echo "$3"; fi
        }""",
    )

    harness = harness.replace(
        '        "ps "*crowdsec',
        """
        "ps "*service=redis*) [ -z "$REDIS_OLD" ] || echo previous ;;
        "inspect "*previous)
            echo "stack|redis|$DOCKER_PROJECT_DIR|redis:8-alpine|volume|stack_redis-data|/data|true;stack_bw-universe;"
            if [ "$REDIS_OLD" = foreign ]; then echo foreign; fi ;;
        """ + '"ps "*crowdsec',
    )

    def run(*flags, rc=0, interactive=False, **env):
        args = ["--docker", "--compose-dir", str(directory), "--no-auto-backup"]
        if not interactive:
            args.append("--yes")
        result = bash(harness, str(script), *args, *flags, env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1", "PULLED": str(tmp_path / "pulled"), **env})
        output = result.stdout + result.stderr
        assert result.returncode == rc, output
        return output

    return directory, run


def model(directory):
    if not shutil.which("docker"):
        pytest.skip("docker compose not installed")
    result = subprocess.run(["docker", "compose", "-f", "docker-compose.yml", "config", "--format", "json"], cwd=directory, capture_output=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize("kind", [[], ["--autoconf", "--crowdsec-appsec"], MANAGER])
def test_external_redis_and_switch_back(deploy, kind):
    directory, run = deploy
    password = "test#one!"
    out = run(
        *kind,
        "--image-tag",
        "1.6.19",
        "--redis-host",
        "cache.example.org",
        "--redis-port",
        "6380",
        "--redis-database",
        "2",
        "--redis-username",
        "client",
        "--redis-ssl",
        "--redis-ssl-verify",
        BW_REDIS_PASSWORD=password,
    )
    raw = (directory / "docker-compose.yml").read_text()
    assert password not in out + raw and (directory / ".env").stat().st_mode & 0o777 == 0o600
    for version in ("1.6.19", "1.6.20"):
        assert password not in run("--image-tag", version)
        data = model(directory)
        assert "redis" not in data["services"] and "redis-data" not in data["volumes"]
        conf = data["services"]["bw-scheduler"]["environment"]
        assert conf["USE_REDIS"] == "yes" and conf["REDIS_HOST"] == "cache.example.org"
        assert conf["REDIS_PORT"] == "6380" and conf["REDIS_DATABASE"] == "2"
        assert conf["REDIS_USERNAME"] == "client" and conf["REDIS_PASSWORD"] == password
        assert conf["REDIS_SSL"] == conf["REDIS_SSL_VERIFY"] == "yes"
    assert "START up -d --pull never" in run("--redis-port", "6381", "--redis-no-ssl", "--redis-no-ssl-verify")
    conf = model(directory)["services"]["bw-scheduler"]["environment"]
    assert conf["REDIS_PORT"] == "6381" and conf["REDIS_PASSWORD"] == password and conf["REDIS_SSL"] == conf["REDIS_SSL_VERIFY"] == "no"
    run("--redis-host", "other.example.org")
    assert password not in (directory / ".env").read_text() and not model(directory)["services"]["bw-scheduler"]["environment"].get("REDIS_PASSWORD")
    run("--no-redis")
    assert "redis" not in model(directory)["services"]
    assert model(directory)["services"]["bw-scheduler"]["environment"]["USE_REDIS"] == "no"
    out = run("--redis", "--redis-flavor", "valkey", "--redis-maxmemory", "128mb", "--redis-maxmemory-policy", "allkeys-lfu", MISSING="valkey/")
    assert "PULL pull redis" in out and "START up -d --pull never" in out
    redis = model(directory)["services"]["redis"]
    assert redis["image"] == "valkey/valkey:8-alpine" and "valkey-data" in model(directory)["volumes"]
    command = " ".join(redis["command"])
    assert "valkey-server" in command and "--maxmemory 128mb" in command and "--maxmemory-policy allkeys-lfu" in command
    run("--image-tag", "1.6.21")
    assert model(directory)["services"]["redis"]["command"] == redis["command"]
    run("--redis-flavor", "redis", "--redis-maxmemory", "0")
    assert "--maxmemory 0" in " ".join(model(directory)["services"]["redis"]["command"])


def test_volume_warning_only_on_switch(deploy):
    _, run = deploy
    warning = "Redis and Valkey use separate data volumes"
    assert warning not in run("--redis-flavor", "valkey")
    assert warning in run("--redis-flavor", "redis")


@pytest.mark.parametrize("extra,ip", [([], "10.0.0.1"), (["--redis-bind", "10.0.0.3", "--redis-flavor", "valkey"], "10.0.0.3")])
def test_manager_authentication(deploy, extra, ip):
    directory, run = deploy
    out = run(*MANAGER, *extra, "--image-tag", "1.6.19")
    for version in ("1.6.19", "1.6.20"):
        out += run("--image-tag", version)
        services = model(directory)["services"]
        redis, conf = services["redis"], services["bw-scheduler"]["environment"]
        assert redis["ports"][0]["host_ip"] == conf["REDIS_HOST"] == ip
        assert redis["ports"][0]["target"] == 6379 and redis["ports"][0]["published"] == "6379"
        password = conf["REDIS_PASSWORD"]
        assert re.fullmatch("[a-zA-Z0-9]{32,}", password) and redis["environment"]["REDIS_PASSWORD"] == password
        assert password not in out + (directory / "docker-compose.yml").read_text() + str(redis["command"])
        assert "requirepass" in str(redis["command"]) and "--requirepass" not in str(redis["command"])
        assert password in (directory / ".env").read_text() and password not in out
    path = directory / ".env"
    path.write_text(path.read_text().replace(password, ""))
    assert "password" in run("--image-tag", "1.6.21", rc=1).lower()


@pytest.mark.parametrize("preview", [True, False])
def test_manager_skips_redis_on_public_primary(deploy, preview):
    directory, run = deploy
    out = run(*MANAGER, *(["--dry-run"] if preview else []), PRIMARY_IP="192.0.2.1")
    assert re.search(r"Redis[:. ]+disabled", out) and "bw-db, redis" not in out
    assert out.count("--redis-bind IP") == 1 and "--redis-host HOST" in out and "private" in out
    if preview:
        assert not directory.exists()
    else:
        assert "BW_INSTALL_REDIS=off" in (directory / ".env").read_text()
        services = model(directory)["services"]
        assert "redis" not in services and services["bw-scheduler"]["environment"]["USE_REDIS"] == "no"
        assert "Redis: disabled" in run("--dry-run")
        run("--redis-bind", "10.0.0.3", PRIMARY_IP="192.0.2.1")
        assert model(directory)["services"]["redis"]["ports"][0]["host_ip"] == "10.0.0.3"


@pytest.mark.parametrize("option", [["--redis"], ["--redis-flavor", "valkey"], ["--redis-maxmemory", "128"], ["--redis-maxmemory-policy", "allkeys-lru"]])
@pytest.mark.parametrize("preview", [[], ["--dry-run"]])
def test_manager_explicit_bundle_needs_bind_on_public_primary(deploy, option, preview):
    directory, run = deploy
    assert "--redis-bind" in run(*MANAGER, *option, *preview, PRIMARY_IP="192.0.2.1", rc=1)
    assert not directory.exists()


@pytest.mark.parametrize("bind", ["192.0.2.1", "0.0.0.0"])
def test_manager_bind_enables_saved_off_and_survives_upgrade(deploy, bind):
    directory, run = deploy
    run(*MANAGER, "--no-redis", "--image-tag", "1.6.19")
    for extra in (["--dry-run"], []):
        out = run("--redis-bind", bind, *extra, PRIMARY_IP="192.0.2.1")
        assert f"redis (bundled, {bind}:6379)" in out and "without TLS" in out
    run("--image-tag", "1.6.20")
    services = model(directory)["services"]
    assert services["redis"]["ports"][0]["host_ip"] == bind
    assert services["bw-scheduler"]["environment"]["REDIS_HOST"] == "192.0.2.1"


@pytest.mark.parametrize("primary,default", [("192.0.2.1", ""), ("10.0.0.1", "10.0.0.1")])
def test_manager_bind_prompt(deploy, primary, default):
    directory, run = deploy
    out = run(*MANAGER, interactive=True, PRIMARY_IP=primary, BIND_ANSWER=primary)
    assert f"BIND DEFAULT [{default}]" in out and f"redis (bundled, {primary}:6379)" in out
    assert model(directory)["services"]["redis"]["ports"][0]["host_ip"] == primary


def test_manager_blank_public_bind_rejected(deploy):
    directory, run = deploy
    assert "--redis-bind" in run(*MANAGER, interactive=True, PRIMARY_IP="192.0.2.1", rc=1)
    assert not directory.exists()


@pytest.mark.parametrize("primary,flags", [("10.0.0.1", []), ("192.0.2.1", ["--redis-bind", "192.0.2.1"])])
def test_manager_redis_preview_and_summary(deploy, primary, flags):
    directory, run = deploy
    for extra in (["--dry-run"], []):
        out = run(*MANAGER, *flags, *extra, PRIMARY_IP=primary)
        assert f"redis (bundled, {primary}:6379)" in out and "without TLS" in out
    assert model(directory)["services"]["redis"]["ports"][0]["host_ip"] == primary


def test_legacy_manager_is_private_until_requested(deploy):
    directory, run = deploy
    directory.mkdir()
    golden = Path(__file__).parent / "docker_db_golden"
    original = (golden / "manager.docker-compose.yml").read_bytes()
    (directory / "docker-compose.yml").write_bytes(original)
    (directory / ".env").write_text((golden / "manager.env").read_text().replace("<version>", "1.6.19"))
    assert "--redis-bind" in run("--image-tag", "1.6.20")
    assert (directory / "docker-compose.yml").read_bytes() == original
    assert "START up -d --pull never" in run("--redis-bind", "10.0.0.1")
    assert model(directory)["services"]["redis"]["ports"][0]["host_ip"] == "10.0.0.1"


def test_scheduler_warning(deploy):
    directory, run = deploy
    assert "Redis" in run("--scheduler-only", "--instances", "10.0.0.2", "--database-uri", URI, "--api-token", "shared")
    assert "ports" not in model(directory)["services"]["redis"]


@pytest.mark.parametrize("kind", [[], ["--autoconf", "--crowdsec"], WORKER])
def test_resolvers_and_https(deploy, kind):
    directory, run = deploy
    run(*kind, "--dns-resolvers", "192.0.2.2 192.0.2.3", "--api-https", "--image-tag", "1.6.19")
    for version in ("1.6.19", "1.6.20"):
        run("--image-tag", version)
        services = model(directory)["services"]
        bw = services["bunkerweb"]
        assert bw["dns"] == ["192.0.2.2", "192.0.2.3"]
        for name in {"bunkerweb", "bw-scheduler"} & services.keys():
            env = services[name]["environment"]
            assert env.get("DNS_RESOLVERS", "127.0.0.11") == "127.0.0.11"
            assert env["API_LISTEN_HTTPS"] == "yes" and env["API_HTTPS_PORT"] == "5443"
        if kind == WORKER:
            assert (5443, "5443") in {(p["target"], p["published"]) for p in bw["ports"]}
            assert all(p["target"] != 5000 for p in bw["ports"])
    assert "START up -d --pull never" in run("--dns-resolvers", "192.0.2.4")
    assert model(directory)["services"]["bunkerweb"]["dns"] == ["192.0.2.4"]
    run("--dns-resolvers", "default", "--no-api-https")
    bw = model(directory)["services"]["bunkerweb"]
    assert "dns" not in bw and bw["environment"].get("API_LISTEN_HTTPS", "no") == "no"
    if kind == WORKER:
        assert (5000, "5000") in {(p["target"], p["published"]) for p in bw["ports"]}


def test_worker_custom_mapping_and_manager_endpoint(deploy):
    directory, run = deploy
    run(*WORKER, "--api-port", "6500")
    assert "START up -d --pull never" in run("--api-https")
    assert (5443, "6500") in {(p["target"], p["published"]) for p in model(directory)["services"]["bunkerweb"]["ports"]}


def test_manager_https(deploy):
    directory, run = deploy
    run("--manager", "--instances", "worker:6500", "--api-token", "shared", "--api-https", "--no-redis")
    conf = model(directory)["services"]["bw-scheduler"]["environment"]
    assert conf["BUNKERWEB_INSTANCES"] == "worker:6500" and conf["API_LISTEN_HTTPS"] == "yes" and conf["API_HTTPS_PORT"] == "5443"


@pytest.mark.parametrize("preview", [[], ["--dry-run"]])
@pytest.mark.parametrize("saved", [False, True])
def test_manager_explicit_http_rejects_https_instances_before_writes(deploy, saved, preview):
    directory, run = deploy
    args = ["--manager", "--instances", "worker https://other:5443", "--api-token", "shared", "--no-redis"]
    if saved:
        run(*args, "--api-https")
        args = []
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in directory.glob("*")}
    out = run(*args, "--no-api-https", *preview, rc=1)
    assert "--no-api-https" in out and "--instances" in out and "http://" in out
    assert directory.exists() == saved
    assert {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in directory.glob("*")} == before
    if saved:
        run("--no-api-https", "--instances", "worker 10.0.0.2 http://other")
        assert model(directory)["services"]["bw-scheduler"]["environment"]["BUNKERWEB_INSTANCES"] == "worker 10.0.0.2 http://other"


def test_manager_implicit_http_allows_https_instances(deploy):
    directory, run = deploy
    args = ["--manager", "--instances", "https://worker", "--api-token", "shared", "--no-redis"]
    for extra in (["--dry-run"], []):
        run(*args, *extra)
    conf = model(directory)["services"]["bw-scheduler"]["environment"]
    assert conf["BUNKERWEB_INSTANCES"] == "https://worker" and conf.get("API_LISTEN_HTTPS", "no") == "no"


def test_edited_file_and_failed_pull_are_preserved(deploy):
    directory, run = deploy
    run("--image-tag", "latest")
    files = [directory / name for name in (".env", "docker-compose.yml")]
    before = [f.read_bytes() for f in files]
    assert "--no-pull" in run("--redis-flavor", "valkey", "--no-pull", MISSING="valkey/", rc=1)
    assert [f.read_bytes() for f in files] == before
    files[1].write_text("# edited\n" + files[1].read_text())
    assert "docker-compose.yml" in run("--dns-resolvers", "192.0.2.4", rc=1)
    assert files[0].read_bytes() == before[0]


@pytest.mark.parametrize(
    "flags,reason",
    [
        (["--redis-bind", "10.0.0.1"], "--redis-bind"),
        (["--worker", "--redis"], "--redis"),
        (["--scheduler-only", "--redis-host", "cache"], "--redis-host"),
        (["--redis-port", "1234"], "--redis-host"),
        (["--redis-host", "cache", "--no-redis"], "--no-redis"),
        (["--redis-flavor", "valkey", "--redis-host", "cache"], "--redis"),
        (["--manager", "--redis-no-password"], "--redis-no-password"),
        (["--redis-host", "cache", "--redis-database", "bad"], "--redis-database"),
        (["--redis-host", "cache", "--redis-ssl-verify"], "--redis-ssl"),
        (["--dns-resolvers", "1.2.3.999"], "--dns-resolvers"),
        (["--manager", "--dns-resolvers", "1.1.1.1"], "--dns-resolvers"),
        (["--scheduler-only", "--api-https"], "--api-https"),
        (["--worker", "--http-port", "70000"], "--http-port"),
        (["--ui-only", "--http-port", "8000"], "--http-port"),
        (["--worker", "--database-uri", URI], "--database-uri"),
        (["--manager", "--autoconf"], "--autoconf"),
        (["--manager", "--instances", "http://worker", "--api-https"], "--api-https"),
        (["--epel"], "--epel"),
    ],
)
def test_invalid_options_stop_before_writes(deploy, flags, reason):
    directory, run = deploy
    assert reason in run(*flags, "--dry-run", rc=1)
    assert not directory.exists()


@pytest.mark.parametrize("kind", ["--ui-only", "--api-only"])
def test_unused_token_warns_only_for_flag(deploy, kind):
    _, run = deploy
    flags = [kind, "--database-uri", URI, "--dry-run"]
    assert "not used" in run(*flags, "--api-token", "shared")
    assert "not used" not in run(*flags, BW_API_TOKEN="shared")


def test_dry_run_and_recap(deploy):
    directory, run = deploy
    flags = ["--redis-host", "cache.example.org", "--dns-resolvers", "192.0.2.3", "--api-https"]
    for output in (run(*flags, "--dry-run"), run(*flags)):
        assert "cache.example.org" in output and "192.0.2.3" in output and "5443" in output
        assert "bw-db, redis" not in output
    assert "bw-db, redis" not in run("--no-redis", "--dry-run")
    assert directory.exists()


@pytest.mark.parametrize("old,rc", [("managed", 0), ("foreign", 1)])
def test_disable_removes_only_own_redis_after_readiness(deploy, old, rc):
    _, run = deploy
    run("--image-tag", "1.6.19")
    out = run("--no-redis", REDIS_OLD=old, rc=rc)
    if rc:
        assert "REMOVE" not in out and "START" not in out
    else:
        assert out.index("remained healthy") < out.index("REMOVE rm -f previous")


def test_disable_timeout_then_retry(deploy):
    _, run = deploy
    run("--image-tag", "1.6.19")
    assert "REMOVE" not in run("--no-redis", REDIS_OLD="managed", SCHEDULER="unhealthy", rc=2)
    assert "REMOVE rm -f previous" in run("--no-redis", REDIS_OLD="managed")


def test_interactive_defaults_and_reuse(deploy):
    _, run = deploy
    out = run("--image-tag", "1.6.19", interactive=True)
    assert "PROMPT DNS Resolvers no" in out and "PROMPT Internal API HTTPS no" in out
    out = run("--image-tag", "1.6.20", interactive=True)
    assert "PROMPT DNS Resolvers" not in out and "PROMPT Internal API HTTPS" not in out


def test_reconfigure_token_and_reject_variant_change(deploy):
    directory, run = deploy
    run("--image-tag", "1.6.19")
    out = run("--api-token", "new-token")
    assert "START up -d --pull never" in out and "new-token" not in out
    assert model(directory)["services"]["bunkerweb"]["environment"]["API_TOKEN"] == "new-token"
    assert "--autoconf" in run("--autoconf", rc=1)


def test_missing_manager_marker_never_disables_authentication(deploy):
    directory, run = deploy
    run(*MANAGER, "--image-tag", "1.6.19")
    env = directory / ".env"
    env.write_text(re.sub(r"^BW_INSTALL_REDIS=.*\n", "", env.read_text(), flags=re.MULTILINE))
    before = (directory / "docker-compose.yml").read_bytes()
    assert "BW_INSTALL_REDIS" in run("--image-tag", "1.6.20", rc=1)
    assert (directory / "docker-compose.yml").read_bytes() == before


def test_private_defaults_apply_without_services(deploy):
    _, run = deploy
    assert "Installation type: worker" in run("--dry-run", *WORKER, "--no-autoconf", "--no-syslog", "--no-epel", "--db-skip-probe")


def test_redis_tuning_must_not_replace_external_server(deploy):
    directory, run = deploy
    run("--redis-host", "cache.example.org")
    before = (directory / ".env").read_bytes()
    assert "--redis" in run("--redis-maxmemory", "512", rc=1)
    assert (directory / ".env").read_bytes() == before


def test_enabled_manager_does_not_change_password(deploy):
    directory, run = deploy
    run(*MANAGER, "--image-tag", "latest")
    password = model(directory)["services"]["redis"]["environment"]["REDIS_PASSWORD"]
    out = run("--redis-bind", "10.0.0.1", "--redis-maxmemory", "256")
    assert "START up -d --pull never" in out and password not in out
    assert model(directory)["services"]["redis"]["environment"]["REDIS_PASSWORD"] == password
