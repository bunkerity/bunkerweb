"""The UI's read-only banner and save guards follow the API, not a remembered failure.

Every UI request reads ``API_CLIENT.readonly`` (banner, disabled forms, the ``if API_CLIENT.readonly``
guard of ~40 save handlers). It answered ``True`` and cached it for 5 s when the probe failed, so for
5 s after an API restart the UI kept claiming "the database is read-only" and refusing saves although
the API was back. A failed probe still refuses writes (the safe answer to "unknown"), but it is not
remembered.

The client is the UI's real ``ApiClient`` against a stub API.
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.api_client import ApiClient


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, body = self.server.answer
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
    server.answer = WRITABLE
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api = ApiClient(f"http://127.0.0.1:{server.server_address[1]}", "token")
    try:
        yield server, api
    finally:
        server.shutdown()
        server.server_close()
        api.session.close()
        api._no_retry_session.close()


def test_the_ui_leaves_read_only_as_soon_as_the_api_is_back(stub):
    server, api = stub

    server.answer = DOWN
    assert api.readonly is True, "writes stay refused while nothing can be confirmed"

    server.answer = WRITABLE
    assert api.readonly is False, "the banner and the save guards must not outlive the outage"


def test_the_ui_can_tell_unknown_from_read_only(stub):
    server, api = stub

    server.answer = DOWN
    assert api.readonly_state() is None


def test_a_real_read_only_database_keeps_the_ui_read_only(stub):
    server, api = stub

    server.answer = READ_ONLY
    assert api.readonly is True
    assert api.readonly_state() is True
