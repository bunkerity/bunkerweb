"""BW-2829, the cache round: HTTP 200 alone is no reload verdict, and a manual reload through the API or the UI, which takes
no publication lock, can load the candidate between the upload and the put-back.
"""

import sys
import tarfile
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_job_cache_recovery import Push, _instance, _state
from test_reload_broadcast import _LockRedis, _with_redis

import instance_state
from ApiCaller import ApiCaller

# The manual reload goes through the real API routes, loaded by the API suite's own helper.
sys.path.append(str(Path(__file__).resolve().parents[1] / "api"))
from test_instance_reload_timeout import _load_route  # noqa: E402

OK = {"status": "success", "msg": "reload successful"}


@pytest.mark.parametrize("answer", [None, {}, {"msg": "ok"}, {"status": "error"}], ids=["missing", "empty", "no-status", "error"])
def test_a_round_without_a_verdict_acknowledges_nothing_and_stays_owed(tmp_path, monkeypatch, answer):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *a, **k: False)
    monkeypatch.setattr(TASKS, "_caller_for", lambda api: Mock(send_files=lambda *a, **k: True))
    applied = Mock()
    monkeypatch.setattr(TASKS, "_apply_deferred_acks", applied)
    responses = {} if answer is None else {"bw-1": answer}
    push.apis.send_to_apis = lambda *a, **k: (True, responses)  # what `ApiCaller` returns for HTTP 200
    broker = _LockRedis()
    with _with_redis(broker), pytest.raises(TASKS.RoundFailure):
        TASKS._request_reload_debounced(push.apis, BROKER, LOGGER)
    applied.assert_not_called()
    assert broker.get(TASKS.RELOAD_OWED_KEY)
    assert push.cache_on_disk(instance) == {"job.txt": "old"}, "nothing was promoted"


@pytest.mark.parametrize("route", ["reload_config", "reload_one", None])
def test_manual_reload_during_publication(tmp_path, monkeypatch, route):
    row = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [row])
    _state(push.root, row)
    monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *_: False)
    broker = _LockRedis()
    disk = running = "old"

    def request(method, url, files=None, **kwargs):
        nonlocal disk, running
        if url.partition("?")[0] == "cache":  # this instance predates the publication hold: it ignores the name
            with tarfile.open(fileobj=files["archive.tar.gz"], mode="r:gz") as archive:
                member = next(m for m in archive if m.name.removeprefix("./") == "job.txt")
                disk = archive.extractfile(member).read().decode()
        else:
            assert url.startswith("reload?")
            running = disk
        return True, "ok", 200, OK

    api = Mock(endpoint="http://bw-1:5000", request=request)
    caller = ApiCaller([api])
    caller.bw_instances = [row]
    send = caller.send_files

    def after_upload(*args, **kwargs):
        assert send(*args, **kwargs) and disk == "new"
        assert push.record_pending(row)
        if route:
            db = Mock(get_services=lambda **kw: [], record_reload_outcome=lambda *a, **k: "")
            reload_route = _load_route(route, ApiCaller, db=db)
            answer = reload_route(True, ApiCaller([api])) if route == "reload_config" else reload_route("bw-1", True, api)
            assert answer.status_code == 200
        assert broker.delete(TASKS.RELOAD_LOCK_KEY) == 1  # the lease is lost before the round's own reload
        return True

    caller.send_files = after_upload
    with _with_redis(broker), pytest.raises(TASKS.ReloadLeaseLost):
        TASKS._request_reload_debounced(caller, BROKER, LOGGER)
    assert broker.get(TASKS.RELOAD_OWED_KEY)
    assert disk == "old", "the disk repair is kept"
    assert running == ("new" if route else "old")
    eligible = push.cache_of(row)
    assert eligible is None or eligible["job.txt"] == running, "an eligible copy must match the last confirmed reload"
    assert instance_state.confirmed_set(push.root, row) is None and push.record_pending(row), "nothing proves what the instance serves"
