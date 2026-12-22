"""A failed read-only probe is "unknown", never "the database is read-only", and is never remembered.

``BaseApiClient.readonly`` answered ``True`` and cached it for 5 s whenever ``GET /system/readonly``
failed, whatever the reason: a closed port, a 5xx the retry policy gave up on, a 401. A caller that
asked again within the TTL, after the API had come back, was still told "read-only". The scheduler
skipped its first-run config saver on that answer; the UI and autoconf refused writes.

The client is the real one, the API is a stub HTTP server, so what is asserted is what a caller sees
across a real outage and recovery.
"""

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from base_api_client import BaseApiClient  # type: ignore


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.hits.append(self.path)
        status, body = self.server.answer
        payload = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


WRITABLE = (200, '{"status": "success", "readonly": false}')
READ_ONLY = (200, '{"status": "success", "readonly": true}')


@pytest.fixture
def api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.answer = WRITABLE
    server.hits = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = BaseApiClient(f"http://127.0.0.1:{server.server_address[1]}", "token", timeout=2)
    client._logger = type("L", (), {"warning": lambda *a, **k: None, "error": lambda *a, **k: None, "debug": lambda *a, **k: None})()
    client.server = server
    try:
        yield client
    finally:
        server.shutdown()
        server.server_close()
        client.session.close()
        client._no_retry_session.close()


FAILURES = {
    "5xx": (500, '{"status": "error", "message": "boom"}'),
    "503-retried": (503, '{"status": "error"}'),
    "401": (401, '{"status": "error", "message": "unauthorized"}'),
    "403": (403, '{"status": "error", "message": "forbidden"}'),
}


@pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES.keys())
def test_a_failed_probe_is_not_remembered_as_read_only(api, failure):
    api.server.answer = failure
    assert api.readonly is True, "a write guard must still refuse while nothing can be confirmed"

    api.server.answer = WRITABLE
    assert api.readonly is False, "the API is back and writable: the failed probe must not be served from the cache"


def test_a_transport_failure_is_not_remembered_as_read_only(api):
    # Closed port first (connection refused), then the same client pointed at a live API.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        dead = probe.getsockname()[1]
    live = api.base_url
    api.base_url = f"http://127.0.0.1:{dead}"
    assert api.readonly is True

    api.base_url = live
    assert api.readonly is False


def test_readonly_state_is_none_when_the_probe_fails(api):
    for failure in FAILURES.values():
        api.server.answer = failure
        assert api.readonly_state() is None, f"{failure[0]} said nothing about the database"

    api.base_url = "http://127.0.0.1:1"
    assert api.readonly_state() is None


def test_readonly_state_reports_what_the_api_says(api):
    assert api.readonly_state() is False
    api._readonly_cache_time = 0  # expire the 5 s TTL
    api.server.answer = READ_ONLY
    assert api.readonly_state() is True
    assert api.readonly is True


def test_a_real_answer_is_still_cached_for_the_ttl(api):
    """The real read-only case keeps working exactly as before, including the 5 s memo."""
    api.server.answer = READ_ONLY
    assert api.readonly is True
    api.server.answer = WRITABLE
    assert api.readonly is True, "inside the TTL the answer is served from the cache"
    assert len(api.server.hits) == 1

    api._readonly_cache_time = 0
    assert api.readonly is False
    assert len(api.server.hits) == 2


def test_a_failure_inside_the_ttl_of_a_real_answer_is_not_reached(api):
    """A fresh real answer is served without probing, so a blip right after it changes nothing."""
    assert api.readonly is False
    api.server.answer = FAILURES["5xx"]
    assert api.readonly is False
    assert len(api.server.hits) == 1
