"""The runner can already have a listener on 127.0.0.2:443."""

import importlib.util
import logging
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


def test_example_publishes_proxy_https_on_loopback(monkeypatch, tmp_path):
    package = ModuleType("ci_utils")
    package.HOST_ROOT = tmp_path
    monkeypatch.setitem(sys.modules, package.__name__, package)
    spec = importlib.util.spec_from_file_location("ci_utils.example", ROOT / "tests/utils/example.py")
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)
    example.STACK_DIR = tmp_path / "stack"
    example.STACK_MARKER = tmp_path / "marker"
    monkeypatch.chdir(ROOT)

    path = example.materialise(logging.getLogger(__name__), "proxy-protocol", "Docker", "tests")
    ports = yaml.safe_load(path.read_text())["services"]["myproxy"]["ports"]
    assert ports == ["80:8080/tcp", "127.0.0.1:443:8443/tcp", "127.0.0.1:443:8443/udp"]
