"""The reload that follows a job asks the instances to apply the cache without reloading, and reports what each one did.

An instance that cannot apply reloads in the same request, one that predates the argument ignores it, and `HOT_APPLY=no` on the
worker stops the asking. Whatever an instance answers, a change is acknowledged only when every instance answered success.
"""

import ast
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_reload_broadcast import _LockRedis, _apis, _with_redis

APPLIED = {"status": "success", "msg": "settings applied without a reload"}
RELOADED = {"status": "success", "msg": "reload successful", "reload_reason": "setting X needs a reload"}
OLD = {"status": "success", "msg": "reload successful"}
REFUSED = {"status": "error", "msg": "config check failed: nginx: [emerg] bogus"}
ACK = json.dumps({"keys": ["certificates"], "snapshot": {}})


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("HOT_APPLY", raising=False)
    monkeypatch.setitem(TASKS.cache_publication_lock.__wrapped__.__globals__, "CACHE_PATH", tmp_path)


def _round(monkeypatch, answers, *, sent=True):
    """One round against the instances of `answers` (None: no answer at all)."""
    db = Mock()
    db.get_metadata.return_value = {}
    db.clear_applied_changes.return_value = ""
    db.record_reload_outcome.return_value = ""
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)
    monkeypatch.setattr(TASKS, "_push_service_count", lambda _logger=None: 1)
    noted = Mock()
    monkeypatch.setattr(TASKS, "note_notice", noted, raising=False)
    client = _LockRedis(pending_acks=[ACK])
    apis = _apis()
    apis.apis = [Mock(endpoint=f"http://{host}:5000") for host in answers]
    apis.send_to_apis = Mock(return_value=(sent, {host: answer for host, answer in answers.items() if answer is not None}))
    failure = None
    with _with_redis(client):
        try:
            TASKS._request_reload_debounced(apis, BROKER, LOGGER)
        except TASKS.RoundFailure as exc:
            failure = exc
    return apis.send_to_apis.call_args.args[1], db, client, noted, failure


@pytest.mark.parametrize("value, asked", [(None, True), ("yes", True), ("no", False), ("NO ", False)])
def test_the_round_asks_for_an_apply_unless_turned_off(monkeypatch, value, asked):
    if value is not None:
        monkeypatch.setenv("HOT_APPLY", value)

    url = _round(monkeypatch, {"bw-1": OLD})[0]

    assert url == f"/reload?test=yes{'&hot=yes' if asked else ''}&read_timeout=30"


def test_an_applied_change_is_acknowledged_and_said_on_the_row(monkeypatch):
    _url, db, client, noted, failure = _round(monkeypatch, {"bw-1": APPLIED})

    assert failure is None
    db.clear_applied_changes.assert_called_once()
    assert TASKS.RELOAD_OWED_KEY not in client.keys
    noted.assert_called_once_with("Applied without a reload on bw-1")


def test_two_instances_that_answer_differently_are_both_named(monkeypatch):
    _url, db, _client, noted, failure = _round(monkeypatch, {"bw-1": APPLIED, "bw-2": RELOADED})

    assert failure is None
    db.clear_applied_changes.assert_called_once()
    noted.assert_called_once_with("Applied without a reload on bw-1; reloaded: bw-2 (setting X needs a reload)")


def test_an_older_instance_reloads_and_the_row_says_nothing_new(monkeypatch):
    _url, db, _client, noted, failure = _round(monkeypatch, {"bw-1": OLD})

    assert failure is None
    db.clear_applied_changes.assert_called_once()
    noted.assert_not_called()


@pytest.mark.parametrize(
    "answers, sent", [({"bw-1": APPLIED, "bw-2": REFUSED}, False), ({"bw-1": APPLIED, "bw-2": None}, False)], ids=["refused", "unreachable"]
)
def test_a_refused_apply_or_a_silent_instance_leaves_the_change_owed(monkeypatch, answers, sent):
    _url, db, client, noted, failure = _round(monkeypatch, answers, sent=sent)

    assert failure is not None
    db.clear_applied_changes.assert_not_called()
    assert TASKS.RELOAD_OWED_KEY in client.keys
    noted.assert_not_called()


def test_the_full_push_settles_the_debt_the_round_records():
    """`push-configs` names the worker's keys itself (it cannot import the worker): a rename on one side would disarm it in silence."""
    source = (Path(__file__).resolve().parents[3] / "src/common/core/jobs/jobs/push-configs.py").read_text(encoding="utf-8")
    push = {
        n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(source).body if isinstance(n, ast.Assign) and n.targets[0].id.startswith("OWED_PUSH_")
    }
    assert push == {
        "OWED_PUSH_KEY": TASKS.RELOAD_OWED_KEY,
        "OWED_PUSH_ATTEMPTS_KEY": TASKS.RELOAD_OWED_ATTEMPTS_KEY,
        "OWED_PUSH_ACKS_KEY": TASKS.ACK_PENDING_KEY,
        "OWED_PUSH_ROW_PREFIXES": TASKS.RELOAD_DEFERRAL_PREFIXES,
    }
