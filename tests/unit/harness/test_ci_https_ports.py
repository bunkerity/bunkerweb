"""The runner can already have a listener on 127.0.0.2:443."""

import importlib.util
import logging
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("stack,service", [("bunkerweb", "bunkerweb"), ("all-in-one", "bunkerweb-all-in-one")])
def test_https_published_on_loopback(stack, service):
    compose = yaml.safe_load((ROOT / f"tests/docker/docker-compose.{stack}.yml").read_text())
    ports = compose["services"][service]["ports"]
    assert sorted(port for port in ports if port.endswith((":443/tcp", ":443/udp"))) == ["127.0.0.1:443:443/tcp", "127.0.0.1:443:443/udp"]


@pytest.fixture
def example(monkeypatch, tmp_path):
    package = ModuleType("ci_utils")
    package.HOST_ROOT = tmp_path
    monkeypatch.setitem(sys.modules, package.__name__, package)
    spec = importlib.util.spec_from_file_location("ci_utils.example", ROOT / "tests/utils/example.py")
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)
    example.STACK_DIR = tmp_path / "stack"
    example.STACK_MARKER = tmp_path / "marker"
    monkeypatch.chdir(ROOT)
    return example


def test_example_publishes_proxy_https_on_loopback(example):
    path = example.materialise(logging.getLogger(__name__), "proxy-protocol", "Docker", "tests")
    ports = yaml.safe_load(path.read_text())["services"]["myproxy"]["ports"]
    assert ports == ["80:8080/tcp", "127.0.0.1:443:8443/tcp", "127.0.0.1:443:8443/udp"]


@pytest.mark.parametrize("name", ["php-multisite", "behind-reverse-proxy"])
def test_linux_example_uses_runner_https_port(example, monkeypatch, name):
    monkeypatch.delenv("BW_TESTS_LINUX_HTTPS_PORT", raising=False)
    path = example.materialise(logging.getLogger(__name__), name, "Linux", "tests")
    original = path.read_text()
    assert original.endswith((ROOT / "examples" / name / "variables.env").read_text())
    monkeypatch.setenv("BW_TESTS_LINUX_HTTPS_PORT", "18443")
    path = example.materialise(logging.getLogger(__name__), name, "Linux", "tests")
    assert [line for line in path.read_text().splitlines() if line.startswith("HTTPS_PORT=")] == ["HTTPS_PORT=18443"]


def test_linux_https_before_install(tmp_path):
    steps = yaml.safe_load((ROOT / ".github/workflows/integration-tests.yml").read_text())["jobs"]["test"]["steps"]
    step = next(step for step in steps if "linux-https.sh" in step.get("run", ""))
    assert step["if"] == "needs.setup.outputs.integration == 'Linux'"
    assert steps.index(step) < next(i for i, item in enumerate(steps) if item["name"] == "Run Linux container")

    # Stub both commands so this test never needs privileges or changes the host network.
    (tmp_path / "ss").write_text('#!/bin/bash\ncase "$*" in\n  *-4ltn*) echo "$LISTENER" ;;\n  *:8443) echo busy ;;\nesac\n')
    (tmp_path / "iptables").write_text('#!/bin/bash\necho "$*" >> rules\n[[ "$*" != *"$FAIL_ON"* ]]\n')
    for tool in ("ss", "iptables"):
        (tmp_path / tool).chmod(0o755)
    env = dict(os.environ, PATH=f"{tmp_path}:/usr/bin:/bin", LISTENER="", FAIL_ON="never")
    command = ["bash", str(ROOT / "tests/scripts/linux-https.sh"), str(tmp_path)]
    config = tmp_path / "variables.env"
    rules = tmp_path / "rules"
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert not result.stdout and not config.exists() and not rules.exists()

    env["LISTENER"] = "LISTEN 0 128 127.0.0.2:443 0.0.0.0:*"
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert result.stdout == "BW_TESTS_LINUX_HTTPS_PORT=18443\n"
    assert "HTTPS_PORT=18443\n" in config.read_text() and "IS_LOADING=yes\n" in config.read_text()
    assert "UI_HOST=" not in config.read_text()
    assert rules.read_text().splitlines() == [
        f"-w 5 -t nat -I OUTPUT -d 127.0.0.1 -p {protocol} --dport 443 -j REDIRECT --to-ports 18443" for protocol in ("tcp", "udp")
    ]

    config.unlink()
    env["FAIL_ON"] = "udp"
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode != 0 and "443" in result.stderr and not result.stdout


def test_linux_ui_wizard_port(tmp_path):
    steps = yaml.safe_load((ROOT / ".github/workflows/integration-tests.yml").read_text())["jobs"]["test"]["steps"]
    guard, release = [step for step in steps if "ci-https.conf" in step.get("run", "")]
    assert guard["if"] == release["if"] == "needs.setup.outputs.integration == 'Linux' && inputs.TYPE == 'ui' && env.BW_TESTS_LINUX_HTTPS_PORT != ''"
    names = [step["name"] for step in steps]
    for package in ("deb", "rpm"):
        assert names.index("Run Linux container") < steps.index(guard) < names.index(f"Install {package} file") < steps.index(release) < names.index("Run test")

    # Run the container scripts in a temporary tree. Record the port visible at each start.
    (tmp_path / "docker").write_text('#!/bin/bash\nshift 5\nexec "$@"\n')
    (tmp_path / "systemctl").write_text('#!/bin/bash\nif [[ $1 == start ]]; then echo "$2 $(grep ^HTTPS_PORT= variables.env)" >> starts; fi\n')
    for tool in ("docker", "systemctl"):
        (tmp_path / tool).chmod(0o755)
    env = dict(PATH=f"{tmp_path}:/usr/bin:/bin", BW_TESTS_LINUX_HTTPS_PORT="18443")

    def run(step):
        script = step["run"].replace("/run/systemd/system", str(tmp_path)).replace("/etc/bunkerweb", str(tmp_path))
        return subprocess.run(["bash", "-ec", script], cwd=tmp_path, env=env)

    run(guard).check_returncode()
    units = ("bunkerweb", "bunkerweb-scheduler", "bunkerweb-ui")
    for unit in units:
        dropin = tmp_path / f"{unit}.service.d/ci-https.conf"
        assert dropin.read_text() == f"[Unit]\nConditionPathExists=!{dropin}\n"
    config = tmp_path / "variables.env"
    config.write_text("IS_LOADING=yes\nHTTPS_PORT=18443\n")
    assert run(release).returncode != 0 and not (tmp_path / "starts").exists()
    config.write_text("MULTISITE=yes\nUI_HOST=http://127.0.0.1:7000\nHTTPS_PORT=443\n")
    run(release).check_returncode()
    assert not list(tmp_path.glob("*.service.d/ci-https.conf"))
    assert (tmp_path / "starts").read_text().splitlines() == [f"{unit} HTTPS_PORT=18443" for unit in units]
