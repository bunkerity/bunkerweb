"""A full push whose reload failed, with the last accepted files put back, says so on its run row (BW-2629, case B).

Such a run exits 2 and used to be stored as `Job exited with code 2`: the reason was only in the worker and the instance logs. It now hands one line to the worker
(`instance_state.note_refusal`, the channel of the other refusals of this job), which stores it as the `error` of the failed run: the reload failed, the new
configuration was not kept, and whether the last accepted files were put back (and on which instance) or could not be. The text NGINX answered is NOT part of
it: it can quote configuration lines an operator wrote, and it already has a home of its own, the failover banner (`bw_metadata.failover_message`).
"""

import pytest
from test_publication_exception import _flow, _run_main_flow
from test_snapshot_all_kinds import OK

import instance_state

NGINX_TEXT = 'config check failed: nginx: [emerg] unknown directive "secret_token_abc" in /etc/nginx/server.conf:7'
BAD = {"status": "error", "msg": NGINX_TEXT}


@pytest.fixture(autouse=True)
def _no_refusal_left_over():
    instance_state.take_refusal()
    yield
    instance_state.take_refusal()


def _refuse_then(push, hosts, answers_after):
    """The first reload is refused by every host; the reload that follows the put-back answers `answers_after`."""
    calls = []

    def trigger(caller):
        calls.append(1)
        answers = {host: BAD for host in hosts} if len(calls) == 1 else answers_after
        return all(a.get("status") == "success" for a in answers.values()), answers

    push._trigger_reload = trigger


def test_a_refused_reload_that_was_put_back_stores_one_line_with_the_hostnames(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _refuse_then(push, ["bw-1", "bw-2"], {"bw-1": OK, "bw-2": OK})
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    line = instance_state.take_refusal()
    assert line is not None and "\n" not in line
    assert line.startswith("The reload failed on at least one instance")
    assert "put back and reloaded on bw-1, bw-2, so the new configuration was not kept there" in line
    assert "could not" not in line and "may still be" not in line


def test_a_put_back_that_failed_names_the_instance_it_could_not_be_made_on(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _refuse_then(push, ["bw-1", "bw-2"], {"bw-1": OK, "bw-2": OK})
    real = push._restore_accepted_files
    push._restore_accepted_files = lambda snapshot, instance: False if instance["hostname"] == "bw-2" else real(snapshot, instance)
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    line = instance_state.take_refusal()
    assert line is not None
    assert "On bw-2 the last accepted files could not be put back, or could not be reloaded after the put-back" in line
    assert "put back and reloaded on bw-1, so the new configuration was not kept there" in line
    assert "bw-1" not in line.split("On bw-2")[1], "the instance that was put back is not named as a failure"


def test_an_instance_with_no_recovery_copy_is_a_put_back_that_could_not_be_made(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _refuse_then(push, ["bw-1", "bw-2"], {"bw-1": OK})
    states.pop("bw-2")
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    line = instance_state.take_refusal()
    assert line is not None and "On bw-2" in line and "could not" in line
    assert line.index("not kept there") < line.index("On bw-2"), "the put-back is claimed for bw-1 only, before the failure"


def test_a_fleet_where_nothing_was_put_back_does_not_claim_the_configuration_was_dropped(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _refuse_then(push, ["bw-1", "bw-2"], {})
    states.clear()
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    line = instance_state.take_refusal()
    assert line is not None and line.startswith("The reload failed on at least one instance")
    assert "On bw-1, bw-2 the last accepted files could not be put back" in line
    assert "may still be the ones just pushed" in line
    assert "not kept" not in line and "put back and reloaded" not in line


def test_the_text_nginx_answered_is_not_stored(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _refuse_then(push, ["bw-1", "bw-2"], {"bw-1": OK, "bw-2": OK})
    _run_main_flow(push, tmp_path, instances, states)
    line = instance_state.take_refusal()
    assert line is not None
    assert "secret_token_abc" not in line and "/etc/nginx" not in line and "emerg" not in line


def test_the_line_of_a_large_fleet_is_bounded(tmp_path):
    hosts = tuple(f"bw-{n}-" + "x" * 40 for n in range(30))
    push, _fleet, instances, states = _flow(tmp_path, hosts=hosts)
    _refuse_then(push, list(hosts), {host: OK for host in hosts})
    _run_main_flow(push, tmp_path, instances, states)
    line = instance_state.take_refusal()
    assert line is not None and line.startswith("The reload failed on at least one instance")
    assert len(line) <= instance_state.REFUSAL_MAX_LENGTH


def test_a_hostname_cannot_split_the_line_or_forge_one():
    line = instance_state.reload_refusal_line([], ["bw-1\nERROR forged", "bw-2\x1b[31m"])
    assert "\n" not in line and "\x1b" not in line
    assert "bw-1\\nERROR forged" in line


def test_the_two_wordings_of_the_helper():
    put_back = instance_state.reload_refusal_line(["bw-1"], [])
    assert put_back.endswith("put back and reloaded on bw-1, so the new configuration was not kept there. The change stays pending")
    assert "may still be" not in put_back
    many = instance_state.reload_refusal_line([f"bw-{n}" for n in range(8)], [])
    assert "bw-0, bw-1, bw-2, bw-3, bw-4 and 3 more" in many and "bw-5" not in many, "at most five names"
    failed = instance_state.reload_refusal_line([], ["bw-2"])
    assert "On bw-2 the last accepted files could not be put back, or could not be reloaded after the put-back: their files may still be the ones" in failed
    assert failed.endswith("just pushed. The change stays pending")
    assert "not kept" not in failed and "put back and reloaded" not in failed
    many_failed = instance_state.reload_refusal_line([], [f"bw-{n}" for n in range(8)])
    assert "On bw-0, bw-1, bw-2, bw-3, bw-4 and 3 more the last accepted files" in many_failed and "bw-5" not in many_failed, "at most five names"
    mixed = instance_state.reload_refusal_line(["bw-1"], ["bw-2"])
    assert mixed.index("put back and reloaded on bw-1") < mixed.index("not kept there") < mixed.index("On bw-2 the last accepted files could not")
    assert mixed.count("not kept") == 1 and mixed.count("may still be") == 1


def test_a_confirmed_reload_stores_none(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    assert _run_main_flow(push, tmp_path, instances, states) == 0
    assert instance_state.take_refusal() is None


def test_restoring_without_a_refusal_to_report_stays_silent(tmp_path):
    """`_restore_from_snapshots` is also the function the tests of the put-back call directly: no line is made up when it is not the refused-reload path."""
    push, _fleet, instances, states = _flow(tmp_path)
    push._trigger_reload = lambda caller: (True, {"bw-1": OK, "bw-2": OK})
    assert push._undo_partial_push(states, instances) == []
    assert instance_state.take_refusal() is None
