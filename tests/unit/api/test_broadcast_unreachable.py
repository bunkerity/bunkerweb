"""Use the real roster dependency and fan-out. Only the instance HTTP calls are stubbed."""

from unittest.mock import Mock

import pytest

import test_api_bans as bans
from test_api_metrics_timings import ROUTER as metrics
from test_api_web_cache import ROUTER as cache
from test_instance_reload_timeout import _load_route
from test_instance_unusable_row_deps import _load, _row


def _caller(rows):
    db = Mock()
    db.get_instances.return_value = rows
    caller = _load(db, Mock())["get_instances_api_caller"]()
    for api in caller.apis:
        api.request = Mock(return_value=(True, "", 200, {"status": "success", "msg": "ok"}))
    return caller


@pytest.mark.parametrize("healthy", [True, False])
@pytest.mark.parametrize("action", ["ping", "stop", "reload_config", "list_instance_bans", "ban", "unban"])
def test_unusable_port_counts_like_an_unreachable_instance(action, healthy, monkeypatch):
    caller = _caller([_row("bad", "5000x")] + ([_row("good")] if healthy else []))
    db = Mock()
    db.get_services.return_value = []
    db.record_reload_outcome.return_value = ""
    if action in ("ban", "unban"):
        write = Mock(return_value="")
        monkeypatch.setattr(bans.DB, "upsert_ban" if action == "ban" else "revoke_ban", write, raising=False)
        items = [bans._payload()]
        reply = bans.ROUTER.ban(items, caller) if action == "ban" else bans.ROUTER.unban(items, bans.REQUEST, caller)
        write.assert_called_once()
    elif action == "list_instance_bans":
        reply = bans.ROUTER.list_instance_bans(caller)
    else:
        reply = _load_route(action, db=db)(api_caller=caller)
    assert reply.status_code == 502
    if healthy:
        caller.apis[0].request.assert_called_once()
    if action in ("ping", "list_instance_bans"):
        assert reply.content["bad"]["status"] == "error"
        assert ("good" in reply.content) == healthy
    else:
        assert reply.content["status"] == "error"
        assert reply.content["unreachable"] == ["bad"]
        assert "bad" in reply.content["message"]
    if action == "reload_config" and healthy:
        db.record_reload_outcome.assert_called_once_with({"good": None}, fleet=False)


@pytest.mark.parametrize("healthy", [True, False])
@pytest.mark.parametrize("action", [metrics.query_metrics_timings, cache.web_cache_metrics, cache.web_cache_status, cache.web_cache_purge])
def test_partial_results_never_count_skips_as_replies(action, healthy):
    caller = _caller([_row("bad", 70000)] + ([_row("good")] if healthy else []))
    purge = action is cache.web_cache_purge
    reply = action(Mock(model_dump=lambda **kw: {"scope": "all"}), caller) if purge else action(caller)
    assert reply.status_code == (207 if healthy else 503)
    if purge:
        assert reply.content["instances"]["bad"] == {"status": "skipped", "reason": "unreachable", "queued": False}
        assert reply.content["summary"] == {"requested": 1 + healthy, "skipped": 1, "succeeded": int(healthy), "failed": 0}
    else:
        assert reply.content["unreachable"] == ["bad"]
        assert set(reply.content["instances"]) == ({"good"} if healthy else set())


def test_a_batch_keeps_misses_from_earlier_sends(monkeypatch):
    caller = _caller([_row("bad", 70000), _row("down"), _row("good")])
    caller.apis[0].request.side_effect = [(False, "offline", None, None), (True, "", 200, {"status": "success"})]
    monkeypatch.setattr(bans.DB, "upsert_ban", Mock(return_value=""), raising=False)
    reply = bans.ROUTER.ban([bans._payload(), bans._payload(ip="192.0.2.2")], caller)
    assert reply.status_code == 502
    assert reply.content["unreachable"] == ["bad", "down"]
    assert caller.apis[1].request.call_count == 2


def test_empty_roster_is_not_success():
    assert _load_route("stop")(api_caller=_caller([])).status_code == 502
