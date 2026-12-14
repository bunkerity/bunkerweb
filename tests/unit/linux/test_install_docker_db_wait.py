"""The Docker scheduler waits for the bundled database (dev a883105e4).

bw-db gets a healthcheck and bw-scheduler starts once it is healthy, so the first boot no longer logs
connection retries. The real render functions run, writing the real compose file.
"""

import re
import subprocess

import pytest
import yaml
from _installer_single import installer_text
from _t7_helpers import BASH, function

STACKS = ("standard", "autoconf", "manager")


def _render(stack, tmp_path):
    text = installer_text()
    compose = tmp_path / "docker-compose.yml"
    script = f"""
        set -u
        DOCKER_COMPOSE_FILE='{compose}'
        {function(text, f"render_docker_compose_{stack}")}
        render_docker_compose_{stack}
    """
    out = subprocess.run([BASH, "-c", script], capture_output=True, text=True, check=False, timeout=30)
    assert out.returncode == 0, out.stderr
    return yaml.safe_load(compose.read_text(encoding="utf-8"))


@pytest.mark.parametrize("stack", STACKS)
def test_the_scheduler_starts_once_the_bundled_database_is_healthy(stack, tmp_path):
    services = _render(stack, tmp_path)["services"]
    assert services["bw-scheduler"]["depends_on"] == {"bw-db": {"condition": "service_healthy"}}


@pytest.mark.parametrize("stack", STACKS)
def test_the_bundled_database_has_a_slow_start_tolerant_healthcheck(stack, tmp_path):
    check = _render(stack, tmp_path)["services"]["bw-db"]["healthcheck"]
    # Auth-free TCP readiness: the image entrypoint runs its init server without networking.
    assert check["test"] == ["CMD", "mariadb-admin", "ping", "-h", "127.0.0.1", "--silent"]
    assert check["retries"] * 10 >= 120, "a slow first initialisation must not mark the database unhealthy"


@pytest.mark.parametrize("stack", STACKS)
def test_no_other_service_gains_a_dependency_on_the_database(stack, tmp_path):
    services = _render(stack, tmp_path)["services"]
    for name, service in services.items():
        if name == "bw-scheduler":
            continue
        assert "bw-db" not in (service.get("depends_on") or []), name


def test_the_external_database_scheduler_stack_has_nothing_to_wait_for(tmp_path):
    text = installer_text()
    compose = tmp_path / "docker-compose.yml"
    script = f"""
        set -u
        DOCKER_COMPOSE_FILE='{compose}'
        {function(text, "render_docker_compose_scheduler")}
        render_docker_compose_scheduler
    """
    out = subprocess.run([BASH, "-c", script], capture_output=True, text=True, check=False, timeout=30)
    assert out.returncode == 0, out.stderr
    services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
    assert "bw-db" not in services and not re.search(r"service_healthy", compose.read_text(encoding="utf-8"))
