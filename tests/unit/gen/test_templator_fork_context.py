"""Rendering workers inherit globals even after another caller selects forkserver."""

import logging
import multiprocessing as mp
from pathlib import Path

import pytest

import Templator as T
from Configurator import Configurator
from _t4_helpers import CONFS, CORE, SETTINGS


@pytest.fixture(params=[None, "forkserver"])
def default_context(request):
    previous = mp.get_start_method(allow_none=True)
    mp.set_start_method(request.param, force=True)
    try:
        yield request.param
    finally:
        mp.set_start_method(previous, force=True)


def test_workers_inherit_globals_without_changing_the_default_context(tmp_path, monkeypatch, default_context):
    templates = tmp_path / "templates"
    (templates / "server-http").mkdir(parents=True)
    (templates / "server-http/probe.conf").write_text('{{ import("pathlib").Path(PROBE_PATH).is_file() }}\n')
    for name in ("core", "plugins", "pro-plugins"):
        (tmp_path / name).mkdir()
    probe = tmp_path / "absent-ca.pem"
    assert not probe.exists()
    real_is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: path == probe or real_is_file(path))
    monkeypatch.setattr(T, "sep", str(tmp_path))
    config = {"SERVER_NAME": "app.example", "SSL_ECDH_CURVE": "prime256v1", "PROBE_PATH": str(probe)}
    output = tmp_path / "output"
    templator = T.Templator(
        str(templates),
        str(tmp_path / "core"),
        str(tmp_path / "plugins"),
        str(tmp_path / "pro-plugins"),
        str(output),
        "/etc/nginx",
        config,
        config.copy(),
        config.copy(),
    )

    assert templator.render() == []
    assert (output / "probe.conf").read_text() == "True\n"
    assert mp.get_start_method(allow_none=True) == default_context


class _FleetConfig(dict):
    scans = 0

    def items(self):
        self.scans += 1
        return super().items()

    def copy(self):
        raise AssertionError("A service copied the entire fleet")

    def __reduce__(self):
        raise AssertionError("A worker task serialized the entire fleet")


def test_multisite_render_only_scans_the_fleet_to_group_settings_and_write_variables(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "sep", str(tmp_path))
    monkeypatch.setattr(T, "effective_cpu_count", lambda: 1)
    variables = {"MULTISITE": "yes", "SERVER_NAME": "a_one.example b.example", "HTTP_PORT_1": "9081", "a_one.example_CLIENT_BODY_TIMEOUT": "17s"}
    empty = str(tmp_path)
    config = Configurator(str(SETTINGS), str(CORE), empty, empty, variables, logging.getLogger()).get_config(None)
    full = _FleetConfig(config)
    output = tmp_path / "output"
    templator = T.Templator(str(CONFS), str(CORE), empty, empty, str(output), "/etc/nginx", _FleetConfig(config), _FleetConfig(config), full)

    assert templator.render() == []
    assert full.scans <= 2
    for service in ("a_one.example", "b.example"):
        server = (output / service / "server.conf").read_text()
        assert f"server_name {service};" in server
        assert ("client_body_timeout 17s;" in server) == (service == "a_one.example")
    default = (output / "default-server-http.conf").read_text()
    assert "listen 0.0.0.0:9081 default_server;" in default
