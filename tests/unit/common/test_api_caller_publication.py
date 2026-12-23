"""The publication name travels with the uploads and the reload of a publication, and nothing else (`ApiCaller.publication`)."""

from io import BytesIO
from unittest.mock import Mock

import pytest

from ApiCaller import ApiCaller  # type: ignore
import reload_outcome  # type: ignore

BUSY = {"status": "error", "msg": "a configuration swap is still in progress"}
HELD = {"status": "error", "msg": "a configuration swap is still in progress: a configuration push is running, try again"}
OK = {"status": "success", "msg": "reload successful"}


def _sent_urls(publication):
    api = Mock(endpoint="http://bw-1:5000")
    api.request.return_value = (True, "ok", 200, OK)
    caller = ApiCaller([api])
    caller.publication = publication
    caller.send_to_apis("POST", "/confs", files={"archive.tar.gz": BytesIO(b"x")})
    caller.send_to_apis("POST", "/reload?test=yes")
    caller.send_to_apis("POST", "/reload")
    caller.send_to_apis("GET", "/ping")
    caller.send_to_apis("POST", "/ban", data={"ip": "1.2.3.4"})
    caller.end_publication()
    return [call.args[1] for call in api.request.call_args_list]


def test_uploads_and_reloads_are_named_and_the_publication_is_released():
    assert _sent_urls("abc") == [
        "confs?publication=abc",
        "reload?test=yes&publication=abc",
        "reload?publication=abc",
        "ping",
        "ban",
        "publication/release?publication=abc",
    ]


def test_without_a_publication_nothing_changes():
    assert _sent_urls(None) == ["confs", "reload?test=yes", "reload", "ping", "ban"]


def test_an_instance_that_cannot_be_told_does_not_fail_the_caller():
    api = Mock(endpoint="http://bw-1:5000")
    api.request.side_effect = RuntimeError("gone")
    caller = ApiCaller([api])
    caller.publication = "abc"
    caller.end_publication()


@pytest.mark.parametrize(
    "responses,expected",
    [
        ({"bw-1": HELD}, "bw-1: a configuration push is running, try again"),
        ({"bw-1": BUSY}, "bw-1: a configuration swap is in progress, try again"),
        ({"bw-2": HELD, "bw-1": OK}, "bw-2: a configuration push is running, try again"),
        ({"bw-1": HELD, "bw-2": {"status": "error", "msg": "config check failed: x"}}, ""),
        ({"bw-1": {"status": "error", "msg": "cannot take the swap lock: no memory"}}, ""),
        ({"bw-1": OK}, ""),
        ({}, ""),
    ],
)
def test_only_busy_answers_read_as_try_again(responses, expected):
    assert reload_outcome.busy_refusal(responses) == expected
