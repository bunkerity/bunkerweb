"""`push-configs` asks every instance to apply the change without a reload by default, reports what each did, and settles the cache
push a job owed so that one change does not end in a second apply or reload.
"""

import ast
from unittest.mock import Mock, patch

import pytest

from test_unconfirmed_reload import JOB_PATH, PUSH

APPLIED = {"status": "success", "msg": "settings applied without a reload"}
RELOADED = {"status": "success", "msg": "reload successful", "reload_reason": "the list of services changed"}
OLD = {"status": "success", "msg": "reload successful"}
REFUSED = {"status": "error", "msg": "config check failed: nginx: [emerg] bogus"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in ("HOT_APPLY", "DISABLE_CONFIGURATION_TESTING", "RELOAD_MIN_TIMEOUT", "SERVER_NAME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(PUSH, "db", None)
    monkeypatch.setattr(PUSH, "LOGGER", Mock())


def _trigger(answers):
    """The verdict, the URL asked and the line noted for the run row."""
    caller = Mock(apis=[Mock(endpoint=f"http://{host}:5000") for host in answers])
    caller.send_to_apis.return_value = (True, {host: answer for host, answer in answers.items() if answer is not None})
    with patch.object(PUSH.instance_state, "note_notice") as note:
        ok = PUSH._trigger_reload(caller)[0]
    return ok, caller.send_to_apis.call_args.args[1], note.call_args.args[0] if note.called else None


@pytest.mark.parametrize("value, asked", [(None, True), ("yes", True), ("no", False)])
def test_an_apply_is_asked_for_unless_turned_off(monkeypatch, value, asked):
    if value is not None:
        monkeypatch.setenv("HOT_APPLY", value)

    assert ("&hot=yes" in _trigger({"bw-1": APPLIED})[1]) is asked


@pytest.mark.parametrize(
    "answers, ok, line",
    [
        ({"bw-1": APPLIED}, True, "Applied without a reload on bw-1"),
        ({"bw-1": OLD}, True, None),
        ({"bw-1": APPLIED, "bw-2": RELOADED}, True, "Applied without a reload on bw-1; reloaded: bw-2 (the list of services changed)"),
        ({"bw-1": APPLIED, "bw-2": REFUSED}, False, None),
        ({"bw-1": APPLIED, "bw-2": None}, False, None),
    ],
    ids=["applied", "older", "different", "refused", "unreachable"],
)
def test_the_verdict_and_the_report_of_each_instance(answers, ok, line):
    result = _trigger(answers)

    assert (result[0], result[2]) == (ok, line)


def test_a_put_back_after_a_refused_reload_never_asks_for_an_apply(monkeypatch):
    """A generation nobody confirmed may still have taken the workers: applying the old files to it would leave its NGINX configuration running."""
    caller = Mock(apis=[Mock(endpoint="http://bw-1:5000")])
    caller.send_to_apis.return_value = (True, {"bw-1": OLD})
    monkeypatch.setattr(PUSH, "_restore_accepted_files", Mock(return_value=True))
    monkeypatch.setattr(PUSH, "_put_back_confirmed", Mock())
    monkeypatch.setattr(PUSH, "_build_api_caller", lambda instances: caller)

    assert PUSH._restore_from_snapshots({"bw-1": object()}, [{"hostname": "bw-1"}]) == []

    assert "hot=" not in caller.send_to_apis.call_args.args[1]


def _broker(token=b"debt", acks=0, unchanged=1):
    client = Mock()
    client.get.return_value = token
    client.scard.return_value = acks
    client.eval.return_value = unchanged
    return client


def _settle(client):
    db = Mock()
    db.clear_deferred_job_runs.return_value = ""
    PUSH._settle_owed_push(client, db, PUSH._claim_owed_push(client))
    return db


def test_a_full_push_settles_the_debt_it_carried():
    client = _broker()
    db = _settle(client)

    client.eval.assert_called_once_with(PUSH.SETTLE_OWED_PUSH, 1, "bw:reload_owed", b"debt")
    client.delete.assert_called_once_with("bw:reload_owed_attempts")
    db.clear_deferred_job_runs.assert_called_once()


@pytest.mark.parametrize("client", [_broker(token=None), _broker(acks=1), _broker(unchanged=0)], ids=["no-debt", "acknowledgement-waits", "newer-debt"])
def test_the_debt_stays_when_a_round_is_still_needed(client):
    db = _settle(client)

    client.delete.assert_not_called()
    db.clear_deferred_job_runs.assert_not_called()


def _main_after_reload(responses, **over):
    """Run the shipped section of the job from the reload to its exit, with a real `_trigger_reload`."""
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"))
    main = next(
        node for node in tree.body if isinstance(node, ast.Try) and any(isinstance(s, ast.If) and ast.unparse(s.test) == "reload_ok" for s in node.body)
    )
    begin = next(i for i, s in enumerate(main.body) if isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "(reload_ok, reload_responses)")
    caller = Mock(apis=[Mock(endpoint=f"http://{host}:5000") for host in responses])
    caller.send_to_apis.return_value = (True, responses)
    scope = dict(vars(PUSH))
    scope.update(
        api_caller=caller,
        db=Mock(),
        client=_broker(),
        owed_push=(b"debt", None),
        record_reload_responses=Mock(),
        _record_failover=Mock(),
        _settle_owed_push=Mock(),
        _remember_confirmed_set=Mock(),
        _forget_failed_reloads=Mock(),
        _note_failed_reload=Mock(),
        _restore_from_snapshots=Mock(return_value=[]),
        acknowledge_changes=Mock(),
        change_fingerprint=None,
        caches_materialized=True,
        custom_configs_materialized=True,
        metadata_snapshot={},
        instances=[],
        target_hostnames=[],
        states={},
        capture_dir=None,
        status=0,
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
    )
    scope.update(over)
    with pytest.raises(SystemExit):
        exec(compile(ast.Module(body=main.body[begin:], type_ignores=[]), str(JOB_PATH), "exec"), scope)  # noqa: S102
    return scope


@pytest.mark.parametrize(
    "responses, over, settled",
    [
        ({"bw-1": APPLIED}, {}, True),
        ({"bw-1": OLD}, {}, True),
        ({"bw-1": APPLIED, "bw-2": REFUSED}, {}, False),
        ({"bw-1": APPLIED}, {"target_hostnames": ["bw-1"]}, False),
        ({"bw-1": APPLIED}, {"caches_materialized": False}, False),
    ],
    ids=["applied", "reloaded", "refused", "targeted", "stale-cache"],
)
def test_only_a_push_that_reached_everything_settles_the_debt(responses, over, settled):
    scope = _main_after_reload(responses, **over)

    assert scope["_settle_owed_push"].called is settled
