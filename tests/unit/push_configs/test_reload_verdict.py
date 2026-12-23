"""A full push keeps, promotes and acknowledges a configuration only on each instance's own explicit success (BW-2829).

HTTP 200 alone is not a reload verdict. And once a push may have uploaded anything, a put-back of the files alone does not
make the older copy eligible again: a manual reload through the API or the UI may have loaded the candidate meanwhile.
"""

import ast
from unittest.mock import Mock

import pytest
import test_snapshot_all_kinds as snapshot

import instance_state
from ApiCaller import ApiCaller

OK = snapshot.OK


def _api(host, body):
    api = Mock(endpoint=f"http://{host}:5000")
    api.request.return_value = (True, "ok", 200, body)
    return api


def _record_owner(job, instance):
    return instance_state.read_record_checked(instance_state.record_path(job.CONFIRMED_SET_PATH, instance))[0].owner


@pytest.mark.parametrize(
    "body,peer",
    [({}, False), ({"msg": "ok"}, False), ({"status": "error"}, False), ({}, True), (OK, True), (OK, False)],
    ids=["empty", "no-status", "error", "mixed", "both-confirmed", "confirmed"],
)
def test_a_full_push_needs_the_verdict_of_every_instance(tmp_path, monkeypatch, body, peer):
    monkeypatch.delenv("API_TOKEN", raising=False)
    job = snapshot._load(tmp_path)
    row = snapshot._instance("bw-1")
    rows = [row, snapshot._instance("bw-2")] if peer else [row]
    for instance in rows:
        snapshot._state(job, instance)
    job._PUBLICATION_OWNER = instance_state.Owner()
    job._begin_publications(rows)
    snapshot._live(job, "candidate")
    capture = job._new_capture()
    apis = [_api("bw-1", body)] + ([_api("bw-2", OK)] if peer else [])
    ack = Mock()
    try:
        fleet = snapshot.Fleet(job, [instance["hostname"] for instance in rows])
        assert job._push_captured(fleet._caller(rows), rows, snapshot._rendered(tmp_path, "candidate"), capture)
        # The shipped decision, from the real `_trigger_reload` to the exit of the job.
        block = snapshot._main_body().body
        start = next(i for i, node in enumerate(block) if ast.unparse(node).startswith("reload_ok, reload_responses ="))
        scope = vars(job).copy()
        scope.update(
            api_caller=ApiCaller(apis),
            instances=rows,
            capture_dir=capture,
            target_hostnames=[],
            unreached_instances=[],
            unusable_instances=[],
            _UNWRITTEN=[],
            change_fingerprint=None,
            metadata_snapshot={},
            states={},
            db=Mock(record_reload_outcome=lambda *a, **k: ""),
            client=None,
            caches_materialized=True,
            custom_configs_materialized=True,
            status=0,
            acknowledge_changes=ack,
            _restore_from_snapshots=Mock(return_value=[]),
        )
        with pytest.raises(SystemExit) as stopped:
            exec(compile(ast.Module(body=block[start:], type_ignores=[]), str(snapshot.JOB_PATH), "exec"), scope)  # noqa: S102
        state = job._confirmed_set(row)
        promoted = state is not None and (state / "cache/cache.txt").is_file()
        confirmed = body.get("status") == "success"
        assert (promoted, ack.called, stopped.value.code == 0) == (confirmed, confirmed, confirmed)
    finally:
        instance_state.close_capture_tree(capture)


def test_two_targets_whose_answers_share_one_key_are_not_confirmed(tmp_path):
    """`ApiCaller` files answers by lower-cased host, so `bw-1` and `BW-1` get one answer between them: it confirms neither."""
    job = snapshot._load(tmp_path)
    caller = Mock(apis=[Mock(endpoint="http://bw-1:5000"), Mock(endpoint="http://BW-1:5000")])
    caller.send_to_apis.return_value = (True, {"bw-1": OK})
    assert job._trigger_reload(caller)[0] is False


def _armed(tmp_path):
    job = snapshot._load(tmp_path)
    instance = snapshot._instance("bw-1")
    snapshot._state(job, instance)
    states = {"bw-1": job._confirmed_set(instance)}
    job._PUBLICATION_OWNER = instance_state.Owner()
    job._begin_publications([instance])
    snapshot._live(job, "candidate")
    return job, instance, states, snapshot.Fleet(job, ["bw-1"])


def test_an_undo_after_an_upload_keeps_the_older_copy_out_of_service(tmp_path):
    job, instance, states, fleet = _armed(tmp_path)
    fleet.fail_endpoints.add("/cache")  # the files landed, the push failed
    capture = job._new_capture()
    assert not job._publish(fleet._caller([instance]), [instance], snapshot._rendered(tmp_path, "candidate"), capture)
    fleet.fail_endpoints.clear()
    assert job._undo_partial_push(states, [instance]) == []
    assert _record_owner(job, instance) == str(job._PUBLICATION_OWNER)
    assert job._confirmed_set(instance) is None


def test_an_undo_of_a_push_that_sent_nothing_returns_the_record_to_plain(tmp_path):
    job, instance, states, fleet = _armed(tmp_path)
    job._open_capture = lambda capture: None  # refused before the first send
    capture = job._new_capture()
    assert not job._publish(fleet._caller([instance]), [instance], snapshot._rendered(tmp_path, "candidate"), capture)
    assert job._undo_partial_push(states, [instance]) == []
    assert job._confirmed_set(instance) is not None
