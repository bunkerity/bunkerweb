"""Restoring the previous config recovers service, but the requested apply still failed."""

import ast
from pathlib import Path
from unittest.mock import Mock

import pytest
from reload_outcome import is_not_attempted_reply, reload_applied_but_unconfirmed, reload_not_attempted

JOB = Path(__file__).resolve().parents[3] / "src/common/core/jobs/jobs/push-configs.py"


REFUSED = {"bw-1": {"status": "error", "msg": 'config check failed: nginx: [emerg] unknown directive "bogus"'}}
SLOW = {"bw-1": {"status": "error", "msg": "reload failed: timed out waiting for new workers after 20s", "generation": "7:1:1000.5"}}
OK = {"bw-1": {"status": "success", "msg": "reload successful"}}


@pytest.mark.parametrize(
    "responses,accepted,became_ready,exit_code",
    [
        (REFUSED, False, False, 2),  # refused: restored, the apply still failed
        (OK, True, False, 0),  # confirmed: acknowledged
        (SLOW, False, False, 2),  # never became ready: restored, the apply still failed
        (SLOW, False, True, 0),  # became ready after the window: kept and acknowledged
    ],
    ids=["refused", "confirmed", "never-ready", "late-ready"],
)
def test_failed_reload_is_not_hidden_by_successful_failover(responses, accepted, became_ready, exit_code):
    tree = ast.parse(JOB.read_text())
    push = next(
        node
        for node in tree.body
        if isinstance(node, ast.Try) and any(isinstance(stmt, ast.If) and ast.unparse(stmt.test) == "reload_ok" for stmt in node.body)
    )
    start = next(i for i, stmt in enumerate(push.body) if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "(reload_ok, reload_responses)")
    body = ast.Module(body=push.body[start:], type_ignores=[])
    ack, restore = Mock(), Mock(return_value=[])
    api = Mock(endpoint="http://bw-1:5000")
    api_caller = Mock(apis=[api])

    def exit_job(code):
        raise SystemExit(code)

    namespace = dict(
        _trigger_reload=Mock(return_value=(accepted, responses)),
        _record_failover=Mock(),
        _reload_left_applied=lambda answers, caller: reload_applied_but_unconfirmed(answers, len(caller.apis)),
        _reload_not_attempted=lambda answers, caller: reload_not_attempted(answers, len(caller.apis)),
        _generations_became_ready=Mock(return_value=became_ready),
        is_not_attempted_reply=is_not_attempted_reply,
        _host_of=lambda _api: "bw-1",
        _remember_confirmed_set=Mock(),
        _restore_deferred_hosts=Mock(),
        _note_failed_reload=Mock(),
        _forget_failed_reloads=Mock(),
        note_deferral=Mock(),
        capture_dir=Path("/private/capture"),
        _restore_from_snapshots=restore,
        _confirmed_instances=lambda *args: [],
        states={},
        _mark_failover=Mock(),
        acknowledge_changes=ack,
        LOGGER=Mock(),
        db=Mock(),
        client=Mock(),
        change_fingerprint="abc",
        api_caller=api_caller,
        instances=[],
        target_hostnames=[],
        metadata_snapshot={},
        push_ok=True,
        caches_materialized=True,
        custom_configs_materialized=True,
        status=0,
        owed_push=None,
        _settle_owed_push=Mock(),
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _tolerated_push_failures=lambda instances: [],
        sys_exit=exit_job,
    )
    with pytest.raises(SystemExit) as result:
        exec(compile(body, str(JOB), "exec"), namespace)
    assert result.value.code == exit_code
    assert ack.call_count == int(exit_code == 0)
    assert restore.call_count == int(exit_code != 0)
    # the verdict is only asked for when the failure was a pure confirmation timeout
    assert namespace["_generations_became_ready"].call_count == int(responses is SLOW)
