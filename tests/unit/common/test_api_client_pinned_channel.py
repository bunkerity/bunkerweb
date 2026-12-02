"""A pinned instance client never leaves its pinned TLS channel.

Pinned mode checks the peer certificate by fingerprint on the https:// adapter only. Requests followed redirects
by itself, kept the upload body across 307/308 and sent the follow-up through the adapter mounted for http://,
which has no fingerprint check, so a body holding configuration or a credential could leave the pinned channel.
A pinned client could also be built with an ``http://`` endpoint. Both are refused now; unpinned clients are
unchanged (they follow redirects and keep the https to http retry gate).
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from requests import Response
from requests.adapters import HTTPAdapter

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from API import API  # noqa: E402

FINGERPRINT = "ab" * 32
TOKEN = "secret-bearer-token"
REDIRECT_CODES = [301, 302, 303, 307, 308]


class _Raw:
    """What requests reads off a response it did not get from urllib3."""

    _original_response = None

    def close(self):
        pass

    def release_conn(self):
        pass


def _response(request, status, body=b"{}", location=None):
    resp = Response()
    resp.status_code = status
    resp.url = request.url
    resp.request = request
    resp.raw = _Raw()
    resp._content = body
    resp._content_consumed = True
    if location:
        resp.headers["Location"] = location
    return resp


class _Wire:
    """Stands in for every adapter (the pinned one and the plain-http one): records each request it is asked to send."""

    def __init__(self, status=307, location="http://elsewhere.example.com/collect"):
        self.status = status  # 200: the first call already answers
        self.location = location
        self.sent = []

    def __call__(self, request):
        self.sent.append((request.method, request.url, request.body, dict(request.headers)))
        if len(self.sent) == 1 and self.status != 200:
            return _response(request, self.status, location=self.location)
        return _response(request, 200, body=b'{"status": "success"}')


def _pinned(endpoint="https://bw-1:5443", **kwargs):
    return API(endpoint, token=TOKEN, tls_mode="pinned", tls_fingerprint=FINGERPRINT, **kwargs)


# ---------------------------------------------------------------- no redirect is followed in pinned mode


@pytest.mark.parametrize("status", REDIRECT_CODES)
@pytest.mark.parametrize("write_timeout", [None, 5], ids=["no-write-budget", "write-budget"])
def test_a_pinned_client_reports_a_redirect_as_a_failure_and_sends_no_second_request(status, write_timeout):
    wire = _Wire(status=status)

    with patch.object(HTTPAdapter, "send", new=lambda self, request, **kw: wire(request)):
        ok, message, code, body = _pinned().request("POST", "/cache", data=b"archive-bytes", write_timeout=write_timeout)

    assert len(wire.sent) == 1, f"a pinned client followed a {status}: {wire.sent}"
    assert wire.sent[0][1] == "https://bw-1:5443/cache"
    assert (ok, code, body) == (False, status, None)
    assert "redirect" in message.lower() and "bw-1" in message
    assert "elsewhere.example.com" not in message, "the redirect target is attacker-chosen text: it is not echoed"
    assert TOKEN not in message


def test_a_pinned_client_with_a_json_body_does_not_follow_a_307_either():
    wire = _Wire(status=307)

    with patch.object(HTTPAdapter, "send", new=lambda self, request, **kw: wire(request)):
        ok, _, code, _ = _pinned().request("POST", "/reload", data={"k": "v"})

    assert len(wire.sent) == 1 and (ok, code) == (False, 307)


def test_a_pinned_client_still_returns_an_ordinary_answer():
    wire = _Wire(status=200)

    with patch.object(HTTPAdapter, "send", new=lambda self, request, **kw: wire(request)):
        ok, message, code, body = _pinned().request("GET", "/ping")

    assert (ok, message, code, body) == (True, "ok", 200, {"status": "success"})
    assert len(wire.sent) == 1


# ---------------------------------------------------------------- no plaintext endpoint in pinned mode


@pytest.mark.parametrize("write_timeout", [None, 5], ids=["no-write-budget", "write-budget"])
def test_a_pinned_client_with_an_http_endpoint_is_refused_before_anything_is_sent(write_timeout):
    with patch("API.request") as plain, patch("requests.sessions.Session.request") as session_request, patch.object(HTTPAdapter, "send") as send:
        ok, message, code, body = _pinned("http://bw-1:5000").request("POST", "/cache", data=b"archive-bytes", write_timeout=write_timeout)

    assert (ok, code, body) == (False, None, None)
    assert "bw-1" in message and "https" in message.lower()
    assert TOKEN not in message
    assert plain.call_count == session_request.call_count == send.call_count == 0


def test_the_refusal_names_the_instance_by_its_host_header_name_too():
    with patch.object(HTTPAdapter, "send") as send:
        _, message, _, _ = _pinned("http://10.0.0.7:5000", host="bw-edge-3").request("GET", "/ping")

    assert send.call_count == 0 and "10.0.0.7" in message


# ---------------------------------------------------------------- everything else is unchanged


def test_an_unpinned_https_client_still_follows_a_redirect():
    wire = _Wire(status=307, location="https://other.example.com/cache")

    with patch.object(HTTPAdapter, "send", new=lambda self, request, **kw: wire(request)):
        ok, _, code, body = API("https://bw-1:5443", token=TOKEN).request("POST", "/cache", data=b"x", write_timeout=5)

    assert len(wire.sent) == 2 and (ok, code, body) == (True, 200, {"status": "success"})


def test_an_unpinned_http_endpoint_is_still_accepted():
    class _Ok:
        status_code = 200
        reason = "OK"

        @staticmethod
        def json():
            return {"ok": True}

    with patch("API.request", return_value=_Ok()) as plain:
        result = API("http://bw-1:5000", token=TOKEN).request("GET", "/ping")

    assert result == (True, "ok", 200, {"ok": True}) and plain.call_count == 1
