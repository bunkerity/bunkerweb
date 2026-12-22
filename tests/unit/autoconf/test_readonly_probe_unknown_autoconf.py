"""Autoconf must not stay in "read-only" after an API blip.

``BaseApiClient.readonly`` cached ``True`` for 5 s when ``GET /system/readonly`` failed. Autoconf's
``_check_api_available`` reads it right after recovering from degraded mode: the ping succeeded, the
read-only probe was served from the poisoned cache, and the apply was refused with "API reports
read-only mode" although the database was writable. A refused apply is retried on the next event,
so the cost was a delayed configuration, and an error line that blamed the database.

The client is the real ``BaseApiClient`` against a stub API; ``Config`` is loaded the way
``test_config.py`` loads it.
"""

import importlib.util
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import pytest

from base_api_client import ApiUnavailableError, BaseApiClient  # type: ignore

ROOT = Path(__file__).resolve().parents[3]


def _load_config():
    api_client = ModuleType("api_client")
    api_client.ApiUnavailableError = ApiUnavailableError
    with patch.dict(sys.modules, {"api_client": api_client}):
        spec = importlib.util.spec_from_file_location("bw_autoconf_config_probe", ROOT / "src" / "autoconf" / "Config.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.Config


Config = _load_config()


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, body = self.server.answers.get(self.path, (200, '{"status": "success"}'))
        payload = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


DOWN = (500, '{"status": "error", "message": "restarting"}')
WRITABLE = (200, '{"status": "success", "readonly": false}')
READ_ONLY = (200, '{"status": "success", "readonly": true}')


@pytest.fixture
def stub():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.answers = {"/system/readonly": WRITABLE}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api = BaseApiClient(f"http://127.0.0.1:{server.server_address[1]}", "token", timeout=2)
    try:
        yield server, api
    finally:
        server.shutdown()
        server.server_close()
        api.session.close()
        api._no_retry_session.close()


def test_recovery_after_a_blip_is_not_refused_as_read_only(stub):
    server, api = stub
    config = Config("docker", api_client=api)

    server.answers = {"/system/readonly": DOWN, "/ping": DOWN}
    assert config._check_api_available() is False
    assert config._api_available is False, "an unreachable API puts autoconf in degraded mode"

    server.answers = {"/system/readonly": WRITABLE}
    assert config._check_api_available() is True, "the API is back and writable: no 5 s of 'read-only' from a cached failure"
    assert config._api_available is True


def test_failed_probe_with_working_ping_refuses_without_claiming_read_only(stub):
    server, api = stub
    config = Config("docker", api_client=api)
    server.answers = {"/system/readonly": DOWN}

    with patch.object(config._Config__logger, "error") as error:
        assert config.apply([], []) is False
        assert config._api_available is True
        error.assert_called_once_with("Cannot determine API read-only state, configuration will not be saved")


def test_a_real_read_only_database_still_refuses_without_degraded_mode(stub):
    server, api = stub
    config = Config("docker", api_client=api)

    server.answers = {"/system/readonly": READ_ONLY}
    assert config._check_api_available() is False
    assert config._api_available is True, "a read-only database is not an unreachable API"
