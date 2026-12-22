"""The reload asked from the UI outlasts everything below it.

The API declares its read timeout `R` to the instance (`?read_timeout=R`, at most `MAX_RELOAD_READ_TIMEOUT`) and sends the
reload through `ApiCaller`, which sends it again when the instance answers 503 (`BUSY_ATTEMPTS` times, `BUSY_RETRY_DELAY` apart):
a preflight refused after its whole budget is also a 503. So the API can take `BUSY_ATTEMPTS * R + (BUSY_ATTEMPTS - 1) * delay`
seconds, and the UI client waits for that and 5 s more. Every number is read from the code that owns it.
"""

from unittest.mock import Mock

import pytest

from ApiCaller import BUSY_ATTEMPTS, BUSY_RETRY_DELAY
from job_env import MAX_RELOAD_READ_TIMEOUT, reload_timeout

from app.api_client import ApiClient

MARGIN = 5


def _api_worst_case(read_timeout):
    return BUSY_ATTEMPTS * read_timeout + (BUSY_ATTEMPTS - 1) * BUSY_RETRY_DELAY


def _sent(monkeypatch, method, *args, **kwargs):
    client = ApiClient("http://api:8888", "token")
    post = Mock(return_value={"status": "success"})
    monkeypatch.setattr(client, "_post", post)
    getattr(client, method)(*args, **kwargs)
    return post.call_args


def test_the_largest_read_timeout_the_api_declares_is_the_worker_cap():
    assert reload_timeout(10**6, {}, (5, 30))[1] == MAX_RELOAD_READ_TIMEOUT
    assert reload_timeout(10**6, {"RELOAD_MIN_TIMEOUT": "10000"}, (5, 30))[1] == MAX_RELOAD_READ_TIMEOUT


@pytest.mark.parametrize(("method", "args", "path"), [("reload_instance", ("bw-1",), "/instances/bw-1/reload"), ("reload_instances", (), "/instances/reload")])
def test_the_ui_client_outlasts_the_longest_reload_the_api_can_run(monkeypatch, method, args, path):
    (sent_path,), kwargs = _sent(monkeypatch, method, *args)

    assert sent_path == path
    assert kwargs["timeout"][1] >= _api_worst_case(MAX_RELOAD_READ_TIMEOUT) + MARGIN
    assert kwargs["retry"] is False, "a reload the API already forwarded must not be sent twice"
