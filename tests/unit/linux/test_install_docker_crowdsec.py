"""Exercise the joined Docker installer. Only Compose config runs against the real CLI."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from _t7_helpers import ROOT, bash

PARTS = Path(os.environ.get("BW_TEST_INSTALLER_DIR") or ROOT / "misc/installer")
IMAGE = "crowdsecurity/crowdsec:v1.8.0"

HARNESS = r"""
script=$1
shift
exec 3>&1
docker() {
    case "$*" in
        "compose version --short") echo "${VERSION:-2.23.1}" ;;
        "ps "*crowdsec*) [ -z "$OLD" ] || echo old ;;
        "ps "*|"volume ls "*) ;;
        "image inspect "*)
            if [[ "$*" == *"$MISSING"* && -n "$MISSING" && ! -e "$PULLED" ]]; then return 1; fi
            echo sha ;;
        "inspect "*Config.Labels*) echo "${OWNER:-install-bunkerweb.sh}|crowdsec|stack|crowdsec|crowdsecurity/crowdsec:v1.8.0" ;;
        "inspect "*Mounts*) echo 'volume|stack_bw-logs|/var/log/bunkerweb|false;volume|stack_crowdsec-data|/var/lib/crowdsec/data|true;volume|stack_crowdsec-config|/etc/crowdsec|true;stack_bw-universe;' ;;
        "inspect "*State.Running*) echo 'true sha' ;;
        "inspect "*State.Health*)
            local health=healthy
            [[ "$*" != *crowdsec ]] || health=${HEALTH:-healthy}
            [[ "$*" != *bw-scheduler ]] || health=${SCHEDULER:-healthy}
            if [[ "$*" == *RestartCount* ]]; then echo "sha 0 running $health"; else echo "$health"; fi ;;
        "inspect "*RestartCount*) echo 0 ;;
        "rm "*) echo "REMOVE $*" >&3 ;;
        *) echo "Unexpected docker call $*" >&2; return 1 ;;
    esac
}
source "$script" "$@"
tui_section() { :; }
_tui_explain() { :; }
tui_input() { echo "$3"; }
tui_password() { :; }
tui_menu() { echo "$3"; }
tui_yesno() { echo "PROMPT $1 $3"; [ "$1" != "$DECLINE" ] && [ "$3" = yes ]; }
resolve_display_server_ip() { RESOLVED_SERVER_IP=192.0.2.1; }
print_server_ip_note() { :; }
_docker_compose() {
    case "$*" in
        "config -q"|"ps"|"ps --services --status running") ;;
        "config --services") awk '/^services:/ { s=1; next } s && /^[^ ]/ { exit } s && /^  [^ ]/ { sub(/:$/, ""); print $1 }' "$DOCKER_COMPOSE_FILE" ;;
        "config "*) echo services:; echo "  $2:"; awk -v svc="  $2:" '$0 == svc { getline; print; exit }' "$DOCKER_COMPOSE_FILE" ;;
        "ps "*"-q "*|"ps -q "*) echo "${!#}" ;;
        "exec -T bw-scheduler "*) echo "$DOCKER_IMAGE_TAG" ;;
        pull*) echo "PULL $*"; [ "$#" = 1 ] || touch "$PULLED" ;;
        up*) echo "START $*"; [ -z "$FAIL_UP" ] ;;
        *) echo "Unexpected compose call $*" >&2; return 1 ;;
    esac
}
# Advance virtual time only when the readiness loop sleeps.
now=0
date() { echo "$now"; }
sleep() { now=$((now + $1)); }
DOCKER_WAIT_TIMEOUT=12
if [ "$DEFER" = yes ]; then
    DOCKER_NEED_INSTALL=yes
    _install_docker_convenience() { echo INSTALLED; }
    _docker_verify_runtime() { :; }
fi
_docker_check_existing_stack
ask_docker_preferences
_build_configuration_summary
echo
docker_install_flow
"""


@pytest.fixture(scope="module")
def script(tmp_path_factory):
    path = tmp_path_factory.mktemp("installer") / "installer.sh"
    subprocess.run(["sh", str(PARTS / "build.sh"), str(path)], check=True)
    source = path.read_text()
    assert source.endswith('main "$@"\n')
    path.write_text(source.removesuffix('main "$@"\n'))
    return path


@pytest.fixture
def stack(tmp_path, script):
    directory = tmp_path / "stack"

    def run(*flags, interactive=False, rc=0, **env):
        args = ["--docker", "--compose-dir", str(directory), "--no-auto-backup"]
        if not interactive:
            args.append("--yes")
        result = bash(HARNESS, str(script), *args, *flags, env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1", "PULLED": str(tmp_path / "pulled"), **env})
        output = result.stdout + result.stderr
        assert result.returncode == rc, output
        return output

    return directory, run


def settings(directory):
    return dict(re.findall(r"^(\w+)=(.*)$", (directory / ".env").read_text(), re.MULTILINE))


@pytest.mark.parametrize("variant", [[], ["--autoconf"]])
@pytest.mark.parametrize("appsec", [False, True])
def test_full_stack(stack, variant, appsec):
    directory, run = stack
    out = run(*variant, "--crowdsec-appsec" if appsec else "--crowdsec")
    env = settings(directory)
    key = env["CROWDSEC_API_KEY"]
    assert re.fullmatch("[a-zA-Z0-9]{32,}", key)
    assert (directory / ".env").stat().st_mode & 0o777 == 0o600
    raw = (directory / "docker-compose.yml").read_text()
    assert key not in raw and key not in out
    assert "docker compose exec crowdsec cscli decisions list" in out
    assert re.search(r"CrowdSec \.+ yes \(AppSec: (yes|no)\)", out.split("START")[0])
    assert "docker compose logs crowdsec" not in out
    assert env["BW_INSTALL_CROWDSEC"] == env["BW_INSTALL_SYSLOG"] == "yes"
    assert env["BW_INSTALL_CROWDSEC_APPSEC"] == ("yes" if appsec else "no")
    model = yaml.safe_load(raw)
    services = model["services"]
    assert ("bw-autoconf" in services) == bool(variant)
    cs = services["crowdsec"]
    assert cs["image"] == IMAGE and cs["restart"] == "unless-stopped" and cs["healthcheck"]
    assert "ports" not in cs and cs["networks"] == {"bw-universe": {"aliases": ["crowdsec.bunkerweb.internal"]}}
    assert cs["labels"]["io.bunkerweb.installer.component"] == "crowdsec"
    assert "bw-logs:/var/log/bunkerweb:ro" in cs["volumes"] and "bw-syslog" in services
    for target in ["/etc/crowdsec", "/var/lib/crowdsec/data"]:
        assert any(mount == f"{name}:{target}" for name in model["volumes"] for mount in cs["volumes"])
    scheduler = services["bw-scheduler"]
    assert "crowdsec" not in scheduler.get("depends_on", {})
    conf = scheduler["environment"]
    assert conf["USE_CROWDSEC"] == "yes" and conf["CROWDSEC_API"] == "http://crowdsec.bunkerweb.internal:8080"
    assert conf["CROWDSEC_API_KEY"] == cs["environment"]["BOUNCER_KEY_bunkerweb"] == "${CROWDSEC_API_KEY}"
    assert conf.get("CROWDSEC_APPSEC_URL") == ("http://crowdsec.bunkerweb.internal:7422" if appsec else None)
    collections = ["bunkerity/bunkerweb"]
    if appsec:
        collections.extend(["crowdsecurity/appsec-virtual-patching", "crowdsecurity/appsec-generic-rules"])
    assert cs["environment"]["COLLECTIONS"].split() == collections
    assert cs["environment"]["PARSERS"] == "crowdsecurity/geoip-enrich"
    docs = []
    for config in cs["configs"]:
        assert config["target"].startswith("/etc/crowdsec/acquis")
        docs.extend(yaml.safe_load_all(model["configs"][config["source"]]["content"]))
    assert len(docs) == 1 + appsec
    assert docs[0]["labels"] == {"type": "bunkerweb"}
    assert sorted(docs[0]["filenames"]) == ["/var/log/bunkerweb/bunkerweb.log", "/var/log/bunkerweb/bunkerweb_access.log"]
    if appsec:
        assert docs[1]["source"] == "appsec" and docs[1]["listen_addr"] == "0.0.0.0:7422"
    if shutil.which("docker"):
        subprocess.run(["docker", "compose", "-f", "docker-compose.yml", "config", "-q"], cwd=directory, check=True)


@pytest.mark.parametrize("decline,expected", [("", ("yes", "yes")), ("CrowdSec AppSec", ("yes", "no")), ("CrowdSec", ("no", "no"))])
def test_fresh_prompts(stack, decline, expected):
    directory, run = stack
    out = run(interactive=True, DECLINE=decline)
    assert "PROMPT CrowdSec yes" in out
    assert ("PROMPT CrowdSec AppSec yes" in out) == (expected[0] == "yes")
    assert ("PROMPT Local Log Collection" in out) == (expected[0] == "no")
    env = settings(directory)
    assert (env["BW_INSTALL_CROWDSEC"], env["BW_INSTALL_CROWDSEC_APPSEC"]) == expected


@pytest.mark.parametrize("flag", ["--crowdsec", "--crowdsec-appsec", "--no-crowdsec"])
def test_explicit_choice_skips_questions(stack, flag):
    directory, run = stack
    out = run(flag, interactive=True)
    assert "PROMPT CrowdSec" not in out
    assert settings(directory)["BW_INSTALL_CROWDSEC_APPSEC"] == ("yes" if flag == "--crowdsec-appsec" else "no")


@pytest.mark.parametrize("kind", ["--manager", "--worker", "--scheduler-only", "--ui-only", "--api-only"])
def test_full_only(stack, kind):
    _, run = stack
    out = run(kind, "--crowdsec", "--dry-run", rc=1)
    assert "Full Docker" in out and "CrowdSec" in out


def test_dry_run_and_help(stack):
    directory, run = stack
    assert "Compose 2.23.1" in run("--help")
    assert "CrowdSec: no" in run("--dry-run")
    out = run("--dry-run", "--crowdsec-appsec")
    assert "CrowdSec: yes" in out and "AppSec" in out and "bw-syslog" in out
    assert not directory.exists()


@pytest.mark.parametrize("defer", ["no", "yes"])
def test_compose_floor_before_writes(stack, defer):
    directory, run = stack
    out = run("--crowdsec", VERSION="v2.23.0", DEFER=defer, rc=1)
    assert "2.23.1" in out and "2.23.0" in out
    assert ("INSTALLED" in out) == (defer == "yes")
    assert not directory.exists()
    run(VERSION="2.22.0")
    assert settings(directory)["BW_INSTALL_CROWDSEC"] == "no"


def test_no_syslog_conflicts_with_requested_or_saved_crowdsec(stack):
    directory, run = stack
    assert "--no-crowdsec" in run("--no-syslog", "--crowdsec", rc=1)
    run("--crowdsec")
    before = (directory / ".env").read_bytes()
    assert "--no-crowdsec" in run("--no-syslog", rc=1)
    assert (directory / ".env").read_bytes() == before
    run("--no-crowdsec", "--no-syslog")
    assert settings(directory)["BW_INSTALL_SYSLOG"] == "no"


def test_legacy_and_same_version_changes(stack):
    directory, run = stack
    run("--image-tag", "1.6.18")
    env = directory / ".env"
    env.write_text(re.sub(r"^(BW_INSTALL_CROWDSEC\w*|_BW_COMPOSE_SHA256)=.*\n", "", env.read_text(), flags=re.MULTILINE))
    out = run("--image-tag", "1.6.19", interactive=True)
    assert "PROMPT CrowdSec" not in out and "crowdsec" not in (directory / "docker-compose.yml").read_text()
    assert settings(directory)["BW_INSTALL_CROWDSEC"] == "no"
    env.write_text(re.sub(r"^_BW_COMPOSE_SHA256=.*\n", "", env.read_text(), flags=re.MULTILINE))
    out = run("--crowdsec", MISSING=IMAGE)
    assert "START up -d --pull never" in out and re.findall("^PULL .*", out, re.MULTILINE) == ["PULL pull crowdsec"]
    key = settings(directory)["CROWDSEC_API_KEY"]
    assert settings(directory)["BW_TAG"] == "1.6.19"
    out = run("--image-tag", "1.6.19", "--crowdsec-appsec")
    assert "START up -d --pull never" in out and "PULL" not in out
    assert settings(directory)["BW_INSTALL_CROWDSEC_APPSEC"] == "yes"
    assert "CrowdSec: yes" in run("--dry-run")
    out = run("--image-tag", "1.6.20", interactive=True)
    assert "PROMPT CrowdSec" not in out and key not in out
    assert settings(directory)["CROWDSEC_API_KEY"] == key and settings(directory)["BW_INSTALL_CROWDSEC_APPSEC"] == "yes"
    compose = directory / "docker-compose.yml"
    assert "http://crowdsec.bunkerweb.internal:7422" in compose.read_text()
    out = run("--no-crowdsec", OLD="yes")
    assert out.index("START up -d --pull never") < out.index("remained healthy") < out.index("REMOVE rm -f old")
    assert "PULL" not in out and key not in out
    assert "crowdsec" not in (directory / "docker-compose.yml").read_text()
    assert settings(directory)["BW_INSTALL_SYSLOG"] == "yes"
    run("--crowdsec")
    assert settings(directory)["CROWDSEC_API_KEY"] == key
    assert "http://crowdsec.bunkerweb.internal:8080" in compose.read_text()


@pytest.mark.parametrize("assignment", ["CROWDSEC_API_KEY=manual", "export CROWDSEC_API = custom", "USE_CROWDSEC=yes"])
def test_operator_environment(stack, assignment):
    directory, run = stack
    run()
    path = directory / ".env"
    before = path.read_text() + assignment + "\n"
    path.write_text(before)
    assert "CrowdSec" in run("--crowdsec", rc=1)
    assert path.read_text() == before


def test_edited_compose_cannot_claim_crowdsec(stack):
    directory, run = stack
    run("--crowdsec", "--image-tag", "1.6.19")
    path = directory / "docker-compose.yml"
    path.write_text("services: {}\n")
    assert "CrowdSec: yes" not in run("--dry-run", rc=1)
    out = run("--image-tag", "1.6.20", rc=1)
    assert "CrowdSec" in out and "docker-compose.yml" in out and "cscli decisions" not in out
    assert path.read_text() == "services: {}\n"


def test_missing_image_with_no_pull_restores_stack(stack):
    directory, run = stack
    run("--syslog")
    files = [directory / name for name in (".env", "docker-compose.yml", "syslog-ng.conf")]
    before = [path.read_bytes() for path in files]
    out = run("--crowdsec", "--no-pull", MISSING=IMAGE, rc=1)
    assert "--no-pull" in out and "PULL" not in out and "START" not in out
    assert [path.read_bytes() for path in files] == before


def test_same_version_rerun_keeps_saved_settings(stack):
    directory, run = stack
    run("--crowdsec-appsec", "--image-tag", "1.6.19")
    key = settings(directory)["CROWDSEC_API_KEY"]
    out = run("--image-tag", "1.6.19", interactive=True)
    assert "already running" in out and "PROMPT CrowdSec" not in out and "START" not in out
    assert settings(directory)["CROWDSEC_API_KEY"] == key and key not in out
    path = directory / ".env"
    path.write_text(path.read_text().replace(key, ""))
    assert "CROWDSEC_API_KEY" in run("--image-tag", "1.6.20", rc=1)


@pytest.mark.parametrize("failure", ["foreign", "failed-start", "timeout"])
def test_disable_never_sweeps_other_containers_or_cleans_up_early(stack, failure):
    _, run = stack
    run("--crowdsec")
    out = run(
        "--no-crowdsec",
        OLD="yes",
        OWNER="operator" if failure == "foreign" else "",
        FAIL_UP="1" if failure == "failed-start" else "",
        SCHEDULER="unhealthy" if failure == "timeout" else "healthy",
        rc={"failed-start": 1, "timeout": 2, "foreign": 0}[failure],
    )
    assert "REMOVE" not in out and "START up -d --pull never" in out


def test_existing_foreign_service_is_never_recreated(stack):
    directory, run = stack
    run()
    before = (directory / ".env").read_bytes()
    out = run("--crowdsec", OLD="yes", OWNER="operator", rc=1)
    assert "CrowdSec" in out and "START" not in out
    assert (directory / ".env").read_bytes() == before


def test_floating_stack_stays_local_when_reconfiguring(stack):
    directory, run = stack
    run("--image-tag", "latest")
    out = run("--crowdsec-appsec", MISSING="syslog-ng")
    assert "START up -d --pull never" in out and re.findall("^PULL .*", out, re.MULTILINE) == ["PULL pull bw-syslog"]
    out = run("--crowdsec")
    assert "START up -d --pull never" in out and "PULL" not in out
    assert "7422" not in (directory / "docker-compose.yml").read_text()
    assert settings(directory)["BW_TAG"] == "latest"
    assert "PULL" not in run("--crowdsec")
    assert "PULL" not in run("--crowdsec-appsec", "--image-tag", "latest")


def test_retry_disable_after_timeout(stack):
    _, run = stack
    run("--crowdsec")
    assert "REMOVE" not in run("--no-crowdsec", OLD="yes", SCHEDULER="unhealthy", rc=2)
    assert "REMOVE rm -f old" in run("--no-crowdsec", OLD="yes")


def test_unhealthy_crowdsec_warns_without_blocking(stack):
    _, run = stack
    for version in ("1.6.19", "1.6.20"):
        out = run("--crowdsec", "--image-tag", version, HEALTH="unhealthy")
        assert "docker compose logs crowdsec" in out and "START up -d" in out
