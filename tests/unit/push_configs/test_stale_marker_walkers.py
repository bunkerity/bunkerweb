"""`instances/` holds regular files as well as directories, and no walker of it may stop on one.

A run that dies after it set `instances/<key>.gen` pending leaves that record (a regular file: the state it describes must not be restored). The
startup purge of retired cache files treated every entry under `instances/` as a state directory and unlinked beneath it; Python
raises `NotADirectoryError` there, which `missing_ok=True` does not cover, so every later full push exited before it could replace
the state and write its record. These run the next full push through the startup steps of its main flow with a record present.
"""

import ast
from unittest.mock import Mock

import instance_state
from test_snapshot_all_kinds import JOB_PATH, Fleet, _instance, _load, _main_body, _push_and_confirm


def _startup(push, db):
    """The two statements the main flow runs before it reads any state: the sweep of the state root and the purge of retired caches."""
    wanted = ("_forget_legacy_state()", "_purge_retired_caches(db)")
    statements = [stmt for stmt in _main_body().body if isinstance(stmt, ast.Expr) and ast.unparse(stmt) in wanted]
    assert [ast.unparse(stmt) for stmt in statements] == list(wanted), "the main flow no longer starts with the sweep and the purge"
    exec(compile(ast.fix_missing_locations(ast.Module(body=statements, type_ignores=[])), str(JOB_PATH), "exec"), {**push.__dict__, "db": db})  # noqa: S102


def _left_pending_by_a_dead_run(push, tmp_path, instances, fleet):
    """A confirmed push, then a publication that set the record of each host pending and died before its last step."""
    _push_and_confirm(push, tmp_path, fleet, instances, "old")
    dead = instance_state.Owner()
    for instance in instances:
        assert instance_state.begin_publication(push.CONFIRMED_SET_PATH, instance, dead)


def test_the_next_full_push_after_a_dead_publication_replaces_the_state_and_rewrites_the_record(tmp_path, monkeypatch):
    push = _load(tmp_path)
    instances = [_instance("bw-1")]
    fleet = Fleet(push, ["bw-1"])
    _left_pending_by_a_dead_run(push, tmp_path, instances, fleet)
    record = instance_state.record_path(push.CONFIRMED_SET_PATH, instances[0])
    assert record.is_file() and push._confirmed_set(instances[0]) is None, "the older state reads as none"

    _startup(push, Mock(delete_job_cache=Mock(return_value=None)))  # raised NotADirectoryError on the record
    assert record.is_file(), "the sweep and the purge leave the record alone: it is what keeps the older state from being restored"
    assert push._confirmed_set(instances[0]) is None

    _push_and_confirm(push, tmp_path, fleet, instances, "newer")
    state = push._confirmed_set(instances[0])
    assert state is not None and "nginx-newer" in (state / "nginx/variables.env").read_text(), "the state is replaced"
    assert instance_state.read_record_checked(record)[0].owner is None, "and its record is plain again"


def test_the_purge_of_retired_cache_files_reaches_every_state_directory_and_skips_every_file(tmp_path):
    push = _load(tmp_path)
    instances = [_instance("bw-1"), _instance("bw-2")]
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1", "bw-2"]), instances, "accepted")
    retired_plugin, retired_file = sorted(push.RETIRED_CACHE_PATHS)[0]
    for instance in instances:
        retired = push._confirmed_set(instance) / "cache" / retired_plugin / retired_file
        retired.parent.mkdir(parents=True, exist_ok=True)
        retired.write_text("retired private key")
    root = push.CONFIRMED_SET_PATH / "instances"
    (root / "bw-3.gen").write_text("")
    (root / "stray").write_text("")
    (root / "bw-1.new").mkdir()  # a half-built state of another run: a directory, so it is walked like one
    push._purge_retired_caches(Mock(delete_job_cache=Mock(return_value=None)))
    for instance in instances:
        assert not (push._confirmed_set(instance) / "cache" / retired_plugin / retired_file).exists()
    assert (root / "bw-3.gen").is_file() and (root / "stray").is_file(), "files are not touched by the purge"


def test_the_sweep_keeps_a_record_and_removes_a_file_that_is_nothing_of_ours(tmp_path):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    instances = root / "instances"
    (instances / "bw-1.gen").write_text("")
    (instances / "stray.txt").write_text("")
    (instances / "bw-2.new").write_text("a file where a half-built state would be")
    (instances / "bw-2.old").write_text("")
    (instances / "bw-4").mkdir()
    instance_state.sweep_root(root)
    assert sorted(p.name for p in instances.iterdir()) == ["bw-1.gen", "bw-4"]


def test_a_file_where_a_final_state_should_be_does_not_stop_the_recovery_from_its_old_copy(tmp_path):
    """`.old` is a whole state of that instance, the final name is a regular file: the file goes, the state comes back."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = root
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    final = push._set_path(instance)
    final.replace(final.with_name(final.name + ".old"))
    final.write_text("not a directory")
    assert instance_state.sweep_root(root) == [final.name]
    assert push._confirmed_set(instance) is not None
