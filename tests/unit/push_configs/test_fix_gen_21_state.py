"""FIX-GEN-21 (review round 48, Rule B in the full push, items 1 and 6).

A host whose record could not be set pending (`owner.unarmed`) and that nothing settled (a promotion that armed it late, a withdrawal, a put-back that was confirmed or a release with evidence)
is said on the stored row at the end of the run, with the at-risk sentence, whether the run succeeded or failed. A run in which every host was armed and settled stores the row it always stored.
"""

import errno

import pytest
from test_fix_gen_17_state import _capture
from test_promote_kinds_pinned import _state
from test_snapshot_all_kinds import _instance, _load, _record_pushes
from test_snapshot_all_kinds import _state as _hand_state

OK = {"status": "success", "msg": "reload successful"}


@pytest.fixture
def push(tmp_path):
    module = _load(tmp_path)
    module.CONFIRMED_SET_PATH.mkdir(parents=True)
    for slot in (module.instance_state.take_refusal, module.instance_state.take_notice):
        slot()
    yield module
    for slot in (module.instance_state.take_refusal, module.instance_state.take_notice):
        slot()


def _fail_arming(push, monkeypatch, *, times=None):
    real = push.instance_state._write_record
    failures = []

    def write(path, generation, owner=None):
        if owner is not None and (times is None or len(failures) < times):
            failures.append(path)
            raise OSError(errno.EIO, "injected")
        return real(path, generation, owner)

    monkeypatch.setattr(push.instance_state, "_write_record", write)


def _said(push):
    return push.instance_state.take_notice()


def test_an_unarmed_host_whose_put_back_failed_is_said_on_the_row(push, monkeypatch):
    instance = _instance("bw-1")
    state = _hand_state(push, instance)
    _fail_arming(push, monkeypatch)
    push._PUBLICATION_OWNER = owner = push.instance_state.Owner()
    push._begin_publications([instance], owner)
    assert push.instance_state.unsettled_hosts(owner) == ["bw-1"]
    _record_pushes(push)
    push._push_configs = lambda instances, src: False  # the put-back cannot be made
    push._trigger_reload = lambda caller: (True, {"bw-1": OK})
    assert push._restore_from_snapshots({"bw-1": state}, [instance]) == [instance]
    push._say_unsettled([instance])
    notice = _said(push)
    assert notice and push.instance_state.OLDER_COPY_UNMARKED in notice and "bw-1" in notice, notice


def test_an_unarmed_host_whose_put_back_was_confirmed_says_nothing(push, monkeypatch):
    instance = _instance("bw-1")
    state = _hand_state(push, instance)
    _fail_arming(push, monkeypatch)
    push._PUBLICATION_OWNER = owner = push.instance_state.Owner()
    push._begin_publications([instance], owner)
    _record_pushes(push)
    push._trigger_reload = lambda caller: (True, {"bw-1": OK})
    assert push._restore_from_snapshots({"bw-1": state}, [instance]) == []
    assert push.instance_state.unsettled_hosts(owner) == [], "the confirmed put-back is the evidence"
    push._say_unsettled([instance])
    assert _said(push) is None


def test_a_run_in_which_every_host_was_armed_says_nothing(push):
    instance = _instance("bw-1")
    _hand_state(push, instance)
    push._PUBLICATION_OWNER = owner = push.instance_state.Owner()
    push._begin_publications([instance], owner)
    push._say_unsettled([instance])
    assert _said(push) is None


def test_the_final_notice_keeps_the_causes_the_promotion_already_noted_and_names_the_unsettled_host_first(push, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    for instance in (one, two):
        _state(push.CONFIRMED_SET_PATH, instance)
    capture = _capture(push, [one, two])
    push._PUBLICATION_OWNER = owner = push.instance_state.Owner()
    real = push.instance_state.begin_publication

    def arm_only_the_second(root, instance, who):
        if instance.get("hostname") == "bw-2":
            return real(root, instance, who)
        who.unarmed.append("bw-1")
        return False

    monkeypatch.setattr(push.instance_state, "begin_publication", arm_only_the_second)
    push._install_set = lambda *a, **k: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full"))
    failed = push._remember_confirmed_set(capture, [one, two], owner)
    assert [i["hostname"] for i in failed] == ["bw-1", "bw-2"]
    push._say_unsettled([one, two])
    notice = _said(push)
    assert notice and "bw-1" in notice and "bw-2" in notice, notice
    assert notice.index("bw-1") < notice.index("bw-2"), "the at-risk host comes first"
    assert push.instance_state.OLDER_COPY_UNMARKED in notice


def test_a_state_lock_that_cannot_be_taken_withdraws_with_the_owner(push, monkeypatch):
    instance = _instance("bw-1")
    _state(push.CONFIRMED_SET_PATH, instance)
    capture = _capture(push, [instance])
    owner = push.instance_state.Owner()
    _fail_arming(push, monkeypatch)
    assert push.instance_state.begin_publication(push.CONFIRMED_SET_PATH, instance, owner) is False

    def timed_out(_root):
        raise push.instance_state.StateLockError("timed out")

    monkeypatch.setattr(push.instance_state, "state_lock", timed_out)
    push._remember_confirmed_set(capture, [instance], owner)
    assert push.instance_state.unsettled_hosts(owner) == [], "the withdrawal removed the record: nothing older is eligible"


def test_the_finally_block_of_the_main_flow_says_the_unsettled_hosts_before_it_lets_go_of_the_lock(push, monkeypatch):
    import ast
    from contextlib import suppress
    from unittest.mock import Mock

    from test_snapshot_all_kinds import JOB_PATH

    instance = _instance("bw-1")
    _hand_state(push, instance)
    _fail_arming(push, monkeypatch)
    push._PUBLICATION_OWNER = owner = push.instance_state.Owner()
    push._begin_publications([instance], owner)
    main = next(node for node in ast.parse(JOB_PATH.read_text()).body if isinstance(node, ast.Try) and node.finalbody)
    publication = Mock()
    namespace = dict(
        render_dir=Mock(),
        capture_dir=None,
        LOGGER=Mock(),
        lock_acquired=False,
        client=Mock(),
        LOCK_KEY="k",
        suppress=suppress,
        publication=publication,
        instances=[instance],
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _PUBLICATION_OWNER=owner,
        _say_unsettled=push._say_unsettled,
        _OUTGOING=None,
    )
    exec(compile(ast.Module(body=main.finalbody, type_ignores=[]), str(JOB_PATH), "exec"), namespace)  # noqa: S102
    notice = _said(push)
    assert notice and "bw-1" in notice and push.instance_state.OLDER_COPY_UNMARKED in notice
    publication.close.assert_called_once_with()
