"""The API client retries over plain HTTP only when the peer is not speaking TLS (dev ``3d2cfa942``).

``API.request`` used to retry over HTTP, bearer token and payload included, after ANY ``ConnectionError`` of an
unpinned https endpoint, so whoever reset, dropped or let a handshake time out received both in cleartext. The
retry is kept for the one case it exists for: an instance with no certificate yet serves plain HTTP on the HTTPS
port (``confs/api.conf``), so the handshake fails because what answers is not TLS.

Real sockets for the transport cases (reset, EOF, silence, plaintext answer, TLS alert); mocks for the two
certificate cases, because the client dials with ``verify=False`` and a real server cannot trigger them here.
"""

import socket
import struct
import sys
from pathlib import Path
from ssl import SSLCertVerificationError, SSLError
from threading import Event, Lock, Thread
from unittest.mock import patch

import pytest
from requests.exceptions import ConnectionError as RequestsConnectionError, ConnectTimeout, SSLError as RequestsSSLError

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import API as api_module  # noqa: E402
from API import API  # noqa: E402

TOKEN = "secret-bearer-token"
HTTP_ANSWER = b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


class _Instance:
    """One listening port: a TLS ClientHello gets ``tls_answer``, a plain request gets the token check.

    tls_answer: bytes (sent back, then closed), "reset" (RST), "eof" (closed silently), "silent" (held open, never answered).
    """

    def __init__(self, tls_answer):
        self.tls_answer = tls_answer
        self.hellos = 0
        self.plain = []  # (request line, headers, body) of the plain requests that carried the token
        self.untokened = 0
        self.received = bytearray()
        self.lock = Lock()
        self.stop = Event()
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        try:
            conn.settimeout(5)
            head = conn.recv(65536)
            with self.lock:
                self.received += head
            if not head:
                return
            if head[0] == 0x16:  # a TLS ClientHello
                with self.lock:
                    self.hellos += 1
                if isinstance(self.tls_answer, bytes):
                    conn.sendall(self.tls_answer)
                elif self.tls_answer == "reset":
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                elif self.tls_answer == "silent":
                    self.stop.wait(3)
                return
            while b"\r\n\r\n" not in head:
                more = conn.recv(65536)
                if not more:
                    return
                head += more
                with self.lock:
                    self.received += more
            header_block, body = head.split(b"\r\n\r\n", 1)
            lines = header_block.decode().split("\r\n")
            headers = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
            while len(body) < int(headers.get("content-length", 0)):
                more = conn.recv(65536)
                if not more:
                    break
                body += more
                with self.lock:
                    self.received += more
            if headers.get("authorization") != f"Bearer {TOKEN}":
                with self.lock:
                    self.untokened += 1
                return  # the real gate closes the connection before answering
            with self.lock:
                self.plain.append((lines[0], headers, body))
            payload = b'{"status": "success"}'
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(payload), payload))
        except OSError:
            pass
        finally:
            conn.close()

    def close(self):
        self.stop.set()
        self.sock.close()


@pytest.fixture()
def instance_factory():
    made = []

    def make(tls_answer):
        made.append(_Instance(tls_answer))
        return made[-1]

    yield make
    for inst in made:
        inst.close()


class _Logger:
    def __init__(self):
        self.warnings = []

    def warning(self, message):
        self.warnings.append(message)

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


@pytest.fixture()
def logger(monkeypatch):
    log = _Logger()
    monkeypatch.setattr(api_module, "getLogger", lambda *args, **kwargs: log)
    return log


def _api(port, **kwargs):
    return API(f"https://127.0.0.1:{port}", token=TOKEN, **kwargs)


def _tls_never_answered(instance):
    """Nothing but the ClientHello reached the instance: no plain request, so no token on the wire."""
    assert instance.plain == [] and instance.untokened == 0
    assert TOKEN.encode() not in bytes(instance.received)


# ------------------------------------------------------------ the retry that must stay


@pytest.mark.parametrize("answer", [HTTP_ANSWER, b"hello, this is not tls at all\n", b"\x00" * 40], ids=["http-400", "garbage", "zeros"])
def test_a_peer_that_does_not_speak_tls_gets_one_credentialed_http_retry(instance_factory, logger, answer):
    inst = instance_factory(answer)

    ok, _, status, body = _api(inst.port).request("GET", "ping")

    assert (ok, status, body) == (True, 200, {"status": "success"})
    assert inst.hellos == 1
    assert len(inst.plain) == 1, "exactly one HTTP retry"
    assert inst.plain[0][1]["authorization"] == f"Bearer {TOKEN}"
    assert any("trying HTTP" in w for w in logger.warnings)


def test_a_certificate_less_instance_receives_the_retry_and_the_cache_push(instance_factory, logger):
    """The recovery path: the instance only answers once the bearer token is there, as the real gate does."""
    inst = instance_factory(HTTP_ANSWER)
    archive = b"PK-archive-bytes" * 100

    ok, _, status, body = _api(inst.port).request("POST", "cache", data=archive, write_timeout=5)

    assert (ok, status, body) == (True, 200, {"status": "success"})
    assert inst.untokened == 0
    request_line, headers, received = inst.plain[0]
    assert request_line.startswith("POST /cache ")
    assert headers["authorization"] == f"Bearer {TOKEN}"
    assert received == archive


# ------------------------------------------------------------ the retries that must go


@pytest.mark.parametrize("answer", ["reset", "eof", "silent"])
def test_reset_eof_and_timeout_never_send_the_token_over_http(instance_factory, logger, answer):
    inst = instance_factory(answer)

    ok, err, status, _ = _api(inst.port).request("GET", "ping", timeout=(0.5, 0.5))

    assert (ok, status) == (False, None) and err
    assert inst.hellos == 1
    _tls_never_answered(inst)
    assert not any("trying HTTP" in w for w in logger.warnings)


def test_a_refused_connection_is_not_retried_over_http(instance_factory, logger):
    inst = instance_factory("eof")
    inst.close()

    ok, err, status, _ = _api(inst.port).request("GET", "ping", timeout=(0.5, 0.5))

    assert (ok, status) == (False, None) and err
    assert not any("trying HTTP" in w for w in logger.warnings)


def test_a_tls_alert_is_not_a_plaintext_peer(instance_factory, logger):
    """A TLS alert means the peer does speak TLS: no downgrade."""
    inst = instance_factory(b"\x15\x03\x03\x00\x02\x02\x28")

    ok, err, _, _ = _api(inst.port).request("GET", "ping")

    assert not ok and err
    _tls_never_answered(inst)


def _first_call_fails_with(exc):
    calls = []

    def fake(method, url, **kwargs):
        calls.append((url, kwargs.get("headers", {})))
        raise exc

    return calls, fake


@pytest.mark.parametrize(
    "exc",
    [
        RequestsSSLError(SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate (_ssl.c:1000)")),
        RequestsSSLError(
            SSLCertVerificationError(
                1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: Hostname mismatch, certificate is not valid for 'a' (_ssl.c:1000)"
            )
        ),
        RequestsSSLError(SSLError(1, "[SSL: TLSV1_ALERT_UNKNOWN_CA] tlsv1 alert unknown ca (_ssl.c:1000)")),
        RequestsConnectionError("Connection reset by peer"),
        ConnectTimeout("connect timed out"),
    ],
    ids=["certificate-verify", "hostname-mismatch", "tls-alert", "reset", "connect-timeout"],
)
def test_a_certificate_or_connection_error_is_not_retried_over_http(logger, exc):
    calls, fake = _first_call_fails_with(exc)
    api = API("https://scheduler:5443", token=TOKEN)

    with patch("API.request", side_effect=fake):
        ok, err, status, _ = api.request("POST", "/cache", data={"k": "v"})

    assert (ok, status) == (False, None)
    assert len(calls) == 1 and calls[0][0].startswith("https://"), "no second, plain HTTP call"
    assert not any("trying HTTP" in w for w in logger.warnings)
    assert "https://scheduler:5443/" in err, err
    assert TOKEN not in err


def test_the_refusal_names_the_cause_and_not_the_token():
    exc = RequestsSSLError(SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed (_ssl.c:1000)"))
    _, fake = _first_call_fails_with(exc)

    with patch("API.request", side_effect=fake):
        _, err, _, _ = API("https://scheduler:5443", token=TOKEN).request("GET", "/ping")

    assert err.startswith("Connection error")
    assert "CERTIFICATE_VERIFY_FAILED" in err
    assert TOKEN not in err


def test_the_plaintext_retry_is_still_taken_through_the_mocked_sender(logger):
    """Same shape as the cases above, with the one error that must still retry, so the matrix cannot pass by refusing everything."""
    calls = []

    class _Resp:
        status_code = 200
        reason = "OK"
        headers = {}

        @staticmethod
        def json():
            return {"status": "success"}

    def fake(method, url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise RequestsSSLError(SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1000)"))
        return _Resp()

    with patch("API.request", side_effect=fake):
        ok, _, status, _ = API("https://scheduler:5443", token=TOKEN).request("GET", "/ping")

    assert (ok, status) == (True, 200)
    assert calls == ["https://scheduler:5443/ping", "http://scheduler:5443/ping"]


# ------------------------------------------------------------ pinned and plain-http endpoints behave as before


def test_a_pinned_endpoint_is_never_downgraded_even_for_a_plaintext_peer(instance_factory, logger):
    inst = instance_factory(HTTP_ANSWER)

    ok, err, status, _ = _api(inst.port, tls_mode="pinned", tls_fingerprint="ab" * 32).request("GET", "ping")

    assert (ok, status) == (False, None) and err.startswith("Connection error")
    _tls_never_answered(inst)


def test_an_http_endpoint_is_never_retried():
    calls, fake = _first_call_fails_with(RequestsConnectionError("refused"))

    with patch("API.request", side_effect=fake):
        ok, err, status, _ = API("http://scheduler:5000", token=TOKEN).request("GET", "/ping")

    assert (ok, status) == (False, None) and err.startswith("Connection error")
    assert len(calls) == 1
