"""A manual reload between a cache round's upload and its own reload is told to try again, and the round goes through.

The real round, `ApiCaller` and API reload routes. The instance is a model of api.lua's hold, whose real code is run by
`tests/unit/common/test_api_publication_hold_lua.py`: an upload names a holder, another reload gets the busy 503.
"""

import sys
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs

import pytest
from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_job_cache_recovery import Push, _instance, _state
from test_reload_broadcast import _LockRedis, _with_redis

import ApiCaller as api_caller_module
from ApiCaller import ApiCaller

sys.path.append(str(Path(__file__).resolve().parents[1] / "api"))
from test_instance_reload_timeout import _load_route  # noqa: E402

PUSH_RUNNING = {"status": "error", "msg": "a configuration swap is still in progress: a configuration push is running, try again"}
OK = {"status": "success", "msg": "reload successful"}


class Instance:
    def __init__(self):
        self.holder, self.calls, self.refuse_upload = None, [], False
        self.api = Mock(endpoint="http://bw-1:5000", request=self.request)

    def request(self, method, url, files=None, **kwargs):
        path, _, query = url.partition("?")
        name = parse_qs(query).get("publication", [None])[0]
        self.calls.append((path, name))
        if files:
            self.holder = name or self.holder
            if self.refuse_upload:
                return True, "ok", 500, {"status": "error", "msg": "cannot extract archive"}
        elif path == "reload":
            if self.holder and self.holder != name:
                return True, "ok", 503, PUSH_RUNNING
            self.holder = None
        elif path == "publication/release" and self.holder == name:
            self.holder = None
        return True, "ok", 200, OK


def _round(tmp_path, monkeypatch):
    row = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [row])
    _state(push.root, row)
    monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *_: False)
    monkeypatch.setattr(api_caller_module, "sleep", lambda _: None)
    instance = Instance()
    caller = ApiCaller([instance.api])
    caller.bw_instances = [row]
    return push, row, instance, caller


@pytest.mark.parametrize("route", ["reload_config", "reload_one"])
def test_a_manual_reload_during_a_round_is_refused_as_busy_and_the_round_succeeds(tmp_path, monkeypatch, route):
    push, row, instance, caller = _round(tmp_path, monkeypatch)
    record = Mock(return_value="")
    reload_route = _load_route(route, ApiCaller, db=Mock(get_services=lambda **kw: [], record_reload_outcome=record))
    send, answers = caller.send_files, []

    def manual():
        api = ApiCaller([instance.api])
        return reload_route(True, api) if route == "reload_config" else reload_route("bw-1", True, instance.api)

    def after_upload(*args, **kwargs):
        sent = send(*args, **kwargs)
        answers.append(manual())
        return sent

    caller.send_files = after_upload
    with _with_redis(_LockRedis()):
        TASKS._request_reload_debounced(caller, BROKER, LOGGER)

    (answer,) = answers
    assert answer.status_code == 409
    assert answer.content["msg"] == "Not reloaded on bw-1: a configuration push is running, try again"
    record.assert_not_called()  # busy is no verdict on the configuration
    assert push.cache_of(row) == {"job.txt": "new"} and not push.record_pending(row)
    assert instance.holder is None and caller.publication is None
    assert manual().status_code == 200


def test_a_round_whose_send_failed_releases_the_instance(tmp_path, monkeypatch):
    _, _, instance, caller = _round(tmp_path, monkeypatch)
    instance.refuse_upload = True
    monkeypatch.setattr(TASKS, "_caller_for", lambda api: Mock(send_files=lambda *a, **k: True))
    with _with_redis(_LockRedis()), pytest.raises(TASKS.RoundFailure):
        TASKS._request_reload_debounced(caller, BROKER, LOGGER)
    assert instance.calls[-1][0] == "publication/release"
    assert instance.holder is None
