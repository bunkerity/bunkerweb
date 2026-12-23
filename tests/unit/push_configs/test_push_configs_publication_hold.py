"""A full push names its uploads and reload, and releases the instances no reload of its own released."""

import ast
from unittest.mock import Mock

import test_snapshot_all_kinds as snapshot

import instance_state


def test_the_callers_of_a_run_carry_its_name_once_it_owns_a_publication(tmp_path):
    job = snapshot._load(tmp_path)
    job.API.try_from_instance = Mock(return_value=Mock())
    assert job._build_api_caller([snapshot._instance("bw-1")]).publication is None
    job._PUBLICATION_OWNER = instance_state.Owner()
    assert job._build_api_caller([snapshot._instance("bw-1")]).publication == job._PUBLICATION_OWNER


def test_the_end_of_a_run_releases_every_instance_it_pushed_to(tmp_path):
    job = snapshot._load(tmp_path)
    job._PUBLICATION_OWNER = instance_state.Owner()
    rows, left_out = [snapshot._instance("bw-1")], [snapshot._instance("bw-2")]
    caller = Mock()
    build = Mock(return_value=caller)
    main = next(node for node in ast.parse(snapshot.JOB_PATH.read_text(encoding="utf-8")).body if isinstance(node, ast.Try) and node.finalbody)
    scope = vars(job).copy()
    scope.update(
        _build_api_caller=build,
        _say_unsettled=Mock(),
        instances=rows,
        unreached_instances=left_out,
        publication=Mock(),
        capture_dir=None,
        render_dir=None,
        lock_acquired=False,
        client=None,
    )
    exec(compile(ast.Module(body=main.finalbody, type_ignores=[]), str(snapshot.JOB_PATH), "exec"), scope)  # noqa: S102
    build.assert_called_once_with(rows + left_out)
    caller.end_publication.assert_called_once_with()


def test_the_caller_that_publishes_carries_the_name_to_the_reload(tmp_path):
    job = snapshot._load(tmp_path)
    job._PUBLICATION_OWNER = instance_state.Owner()
    job._push_captured = Mock(return_value=True)
    caller = Mock(publication=None)
    assert job._publish(caller, [], tmp_path, tmp_path)
    assert caller.publication == job._PUBLICATION_OWNER
