"""A configuration save that carries a `config_token` is sent once.

The token is used up by the write. A second `PUT` sent after a read timeout is answered 409 "the configuration
changed" although the first one landed, and that is what the user was told.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest

from app.api_client import ApiClient, ApiUnavailableError  # type: ignore  (src/ui on path via the ui conftest)


@pytest.fixture
def slow_api():
    """An API that reads the save and answers too late, counting what reaches it."""
    received, release = [], Event()

    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self):
            received.append(self.rfile.read(int(self.headers["Content-Length"])))
            release.wait(5)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    Thread(target=server.serve_forever, daemon=True).start()
    yield ApiClient(f"http://127.0.0.1:{server.server_address[1]}", "token", timeout=(3, 0.2)), received
    release.set()
    server.shutdown()
    server.server_close()


def test_a_save_with_a_config_token_is_not_sent_twice(slow_api):
    client, received = slow_api

    with pytest.raises(ApiUnavailableError, match="Read timed out"):
        client.save_config({"SERVER_NAME": ""}, "ui", config_token="t1")

    assert len(received) == 1


def test_a_save_without_a_config_token_keeps_its_retry(slow_api):
    client, received = slow_api

    with pytest.raises(ApiUnavailableError):
        client.save_config({"SERVER_NAME": ""}, "ui")

    assert len(received) == 2
