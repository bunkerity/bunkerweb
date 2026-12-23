"""An exception while publishing rolls back like a send that returned False.

A send that fails returns False and `_undo_partial_push` puts each instance's last accepted files back. An exception raised after
the first successful upload (the reviewer's example: the archive of a later kind cannot be built) skipped that and reached the outer
exit with the candidate half on the instances, where a default restart keeps it. These run the shipped main flow (the capture,
the push, the reload, the exits) over a fake fleet with the real push, undo and restore functions.
"""

import ast

import pytest
from unittest.mock import Mock

from test_snapshot_all_kinds import JOB_PATH, OK, Fleet, _instance, _live, _load, _main_body, _push_and_confirm, _rendered


def _flow(tmp_path, *, hosts=("bw-1", "bw-2")):
    """A job module over a fleet that has confirmed the `old` candidate, ready to run the main flow for `new`."""
    push = _load(tmp_path)
    instances = [_instance(host) for host in hosts]
    fleet = Fleet(push, list(hosts))
    _push_and_confirm(push, tmp_path, fleet, instances, "old")
    states = push._recovery_states(instances)
    _live(push, "new")
    push.LOGGER.reset_mock()
    push.acknowledge_changes = Mock()
    push._mark_failover = Mock()
    push._record_failover = Mock()
    push._trigger_reload = lambda caller: (True, {host: OK for host in hosts})
    push.sys_exit = lambda code: (_ for _ in ()).throw(SystemExit(code))
    return push, fleet, instances, states


def _run_main_flow(push, tmp_path, instances, states):
    """The shipped main flow from the capture to its handlers, as one `try`, with the fake fleet underneath."""
    main = _main_body()
    begin = next(i for i, stmt in enumerate(main.body) if ast.unparse(stmt).startswith("capture_dir = _new_capture()"))
    block = ast.Try(body=main.body[begin:], handlers=main.handlers, orelse=[], finalbody=[])
    module = ast.fix_missing_locations(ast.Module(body=[block], type_ignores=[]))
    env = push.__dict__
    env.update(
        api_caller=push._build_api_caller(instances),
        instances=instances,
        states=states,
        rendered_path=_rendered(tmp_path, "new"),
        db="db",
        client=None,
        change_fingerprint=None,
        target_hostnames=None,
        metadata_snapshot={},
        caches_materialized=True,
        custom_configs_materialized=True,
        status=0,
        unrestored=False,
    )
    with pytest.raises(SystemExit) as exit_info:
        exec(compile(module, str(JOB_PATH), "exec"), env)  # noqa: S102
    return exit_info.value.code


def _accepted_files_are_back(fleet, hosts):
    for host in hosts:
        assert fleet.received[host]["/cache"]["cache.txt"] == "cache-old", f"{host}: the candidate cache is still there"
        assert fleet.received[host]["/custom_configs"]["http/mine.conf"] == "custom-old"
        assert fleet.received[host]["/plugins"]["plug/plugin.json"] == "plugin-old"
        assert fleet.received[host]["/confs"]["variables.env"].startswith("nginx-old")


def test_an_exception_after_the_first_upload_puts_the_accepted_files_back_like_a_failed_send(tmp_path):
    """The reviewer's example: the cache landed, then the archive of the plugins cannot be built."""
    push, fleet, instances, states = _flow(tmp_path)
    fleet.raise_endpoints = {"/plugins"}
    reloaded = []
    push._trigger_reload = lambda caller: reloaded.append(1) or (True, {})
    landed = []
    real_undo = push._undo_partial_push
    push._undo_partial_push = lambda states_, instances_: (landed.append(fleet.received["bw-1"]["/cache"]["cache.txt"]), real_undo(states_, instances_))[1]
    code = _run_main_flow(push, tmp_path, instances, states)
    assert code == 2, "the run fails"
    assert landed == ["cache-new"], "the candidate cache had landed on the instance when the undo started"
    assert fleet.received["bw-1"]["/cache"]["cache.txt"] == "cache-old", "the cache the push had landed was put back"
    assert reloaded == [], "no reload ran: the instances still serve the accepted generation"
    push.acknowledge_changes.assert_not_called()
    errors = [str(call) for call in push.LOGGER.error.call_args_list]
    assert any("OSError" in line and "cannot build the archive of /plugins" in line for line in errors), errors
    assert not any("token-bw-1" in line for line in errors), "the exception is logged by type and message, never a payload"


def test_the_publication_wrapper_turns_an_exception_into_a_failed_publication(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)
    push._push_captured = Mock(side_effect=OSError("disk full"))
    assert push._publish(push._build_api_caller(instances), instances, _rendered(tmp_path, "new"), tmp_path) is False
    assert any("OSError" in str(call) and "disk full" in str(call) for call in push.LOGGER.error.call_args_list)


def test_a_publication_that_returns_normally_is_passed_through(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)
    push._push_captured = Mock(return_value=True)
    assert push._publish(push._build_api_caller(instances), instances, tmp_path, tmp_path) is True


def test_every_instance_of_the_run_is_put_back_after_the_exception_and_a_failed_put_back_is_named(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)
    fleet.raise_endpoints = {"/plugins"}
    left = []
    real_restore = push._restore_accepted_files
    push._restore_accepted_files = lambda snapshot, instance: False if instance["hostname"] == "bw-2" else real_restore(snapshot, instance)
    push._mark_failover = lambda db, marked: left.extend(i["hostname"] for i in marked)
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    assert left == ["bw-2"], "the instance that could not be put back is marked failover, by name"
    assert any("bw-2" in str(call) and "incomplete" in str(call) for call in push.LOGGER.error.call_args_list)


# ── the other places between the first byte and the end of the run ──────────────────────────────────────────────────


@pytest.mark.parametrize("error", [RuntimeError("answers lost"), OSError("socket"), KeyboardInterrupt()])
def test_a_failure_while_asking_for_the_reload_puts_the_accepted_files_back(tmp_path, error):
    """The candidate is on the instances, no verdict came: whatever raised, the accepted files go back (no reload)."""
    push, fleet, instances, states = _flow(tmp_path)

    def broken(caller):
        raise error

    push._trigger_reload = broken
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    _accepted_files_are_back(fleet, ("bw-1", "bw-2"))
    push.acknowledge_changes.assert_not_called()
    assert any(type(error).__name__ in str(call) for call in push.LOGGER.error.call_args_list), "the original exception stays visible"


def test_a_failure_while_asking_whether_the_generation_became_ready_puts_the_accepted_files_back(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)
    slow = {"status": "error", "msg": "reload failed: timed out waiting for new workers after 20s", "generation": "g"}
    push._trigger_reload = lambda caller: (False, {"bw-1": slow, "bw-2": slow})

    def broken(*args, **kwargs):
        raise RuntimeError("probe machinery failed")

    push._generations_became_ready = broken
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    _accepted_files_are_back(fleet, ("bw-1", "bw-2"))


def test_a_failure_inside_the_restore_after_a_refused_reload_still_ends_with_the_accepted_files_on_the_instances(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)
    push._trigger_reload = lambda caller: (False, {"bw-1": {"status": "error", "msg": "config check failed"}, "bw-2": {"status": "success", "msg": "ok"}})
    calls = []

    def restore(states_, instances_):
        calls.append(1)
        raise RuntimeError("reload after the restore raised")

    push._restore_from_snapshots = restore
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    assert calls == [1]
    _accepted_files_are_back(fleet, ("bw-1", "bw-2"))


def test_a_failure_after_a_confirmed_reload_does_not_undo_what_the_instances_accepted(tmp_path):
    """Once the reload is confirmed the candidate IS the accepted configuration: putting the old one back would undo it."""
    push, fleet, instances, states = _flow(tmp_path)
    push._undo_partial_push = Mock(return_value=[])
    push.acknowledge_changes = Mock(side_effect=RuntimeError("database gone"))
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    push._undo_partial_push.assert_not_called()
    assert fleet.received["bw-1"]["/cache"]["cache.txt"] == "cache-new"


def test_a_put_back_that_itself_raises_never_hides_the_first_failure(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)

    def broken(caller):
        raise RuntimeError("first failure")

    push._trigger_reload = broken
    push._undo_partial_push = Mock(side_effect=OSError("second failure"))
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    errors = [str(call) for call in push.LOGGER.error.call_args_list]
    assert any("first failure" in line for line in errors) and any("second failure" in line for line in errors), errors


def test_a_normal_failed_push_is_undone_exactly_once(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)
    fleet.fail_endpoints = {"/plugins"}
    push._undo_partial_push = Mock(return_value=[])
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    push._undo_partial_push.assert_called_once()
