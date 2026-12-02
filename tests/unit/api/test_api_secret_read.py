"""The plaintext retry of `API.request` never logs an answer body.

`API.request` retries an `https` endpoint over plain HTTP when the peer does not speak TLS (the legacy fallback for an instance that comes
up before its certificate is in place). It used to log the whole answer body of that retry at debug level: an answer can carry
configuration secrets, and a debug log is not where they belong. The retry itself stays, for every caller.
"""

import logging
import sys
from pathlib import Path
from ssl import SSLError
from unittest.mock import patch

from requests.exceptions import SSLError as RequestsSSLError

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from API import API  # noqa: E402

SECRET = "U0VDUkVULUFSQ0hJVkU="


class _Resp:
    status_code = 200
    reason = "OK"

    def __init__(self, body: bytes = b'{"msg": {"data": "%s"}}' % SECRET.encode()):
        self.text = body.decode()
        self.headers = {}

    def json(self):
        import json

        return json.loads(self.text)


def _failing_first(second):
    calls = []

    def _fake(method, full_url, **kwargs):
        calls.append((full_url, kwargs))
        if len(calls) == 1:
            raise RequestsSSLError(SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1000)"))
        return second

    return calls, _fake


def test_the_plaintext_retry_never_logs_the_answer_body(caplog):
    api = API("https://bw:5443", token="t")
    calls, fake = _failing_first(_Resp())
    with caplog.at_level(logging.DEBUG, logger="API"), patch("API.request", side_effect=fake):
        sent, _msg, status, answer = api.request("GET", "/ping")
    assert sent and status == 200 and answer["msg"]["data"] == SECRET
    assert len(calls) == 2
    assert SECRET not in caplog.text, "the retry's debug line must carry no part of the body"
    assert "status=200" in caplog.text, "what is logged instead: the status and the length"


def test_the_retry_over_plain_http_is_kept_for_every_caller():
    api = API("https://bw:5443", token="t")
    calls, fake = _failing_first(_Resp())
    with patch("API.request", side_effect=fake):
        assert api.request("GET", "/ping")[0]
    assert [url for url, _ in calls] == ["https://bw:5443/ping", "http://bw:5443/ping"]


def test_an_http_endpoint_is_read_as_it_is_configured():
    api = API("http://bw:5000", token="t")
    seen = []
    with patch("API.request", side_effect=lambda method, url, **kw: seen.append(url) or _Resp()):
        sent, *_ = api.request("GET", "/ping")
    assert sent and seen == ["http://bw:5000/ping"]


def test_the_keywords_the_state_read_needed_are_gone():
    import inspect

    parameters = inspect.signature(API.request).parameters
    assert "cleartext_retry" not in parameters and "max_response_bytes" not in parameters
