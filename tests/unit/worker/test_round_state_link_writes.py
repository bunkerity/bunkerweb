"""The worker's cache round writes into a recovery state only through names it created itself, never through a link planted there.

`_keep_cache_recovery` is the round's one writer of the states: it rewrites a manifest when the round has no cache copy to keep (`forget_cache`) and
marks a state stale when the state lock cannot be taken (`mark_stale`). Both used to write through a link at a fixed name (`MANIFEST.json.tmp`,
`<key>.stale`) to any file the worker may write. See `tests/unit/push_configs/test_state_root_symlink.py` for the full push and the other entries.
"""

from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import _instance, _state

import instance_state


def _file_state(path):
    status = path.stat()
    return (path.read_bytes(), status.st_size, status.st_mode)


@pytest.fixture
def victim(tmp_path):
    path = tmp_path / "victim.txt"
    path.write_text("PRECIOUS VICTIM CONTENT")
    path.chmod(0o640)
    return path


def _round(monkeypatch, root, instance):
    monkeypatch.setattr(TASKS, "STATE_ROOT", root)
    LOGGER.reset_mock()
    api = Mock(endpoint=f"http://{instance['hostname']}:5000")
    return [(instance, api)], {instance["hostname"]: {"status": "success"}}


def test_a_round_without_a_cache_copy_rewrites_the_manifest_without_following_a_planted_temporary(tmp_path, monkeypatch, victim):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance, cache="old")
    (state / "MANIFEST.json.tmp").symlink_to(victim)
    before = _file_state(victim)
    targets, responses = _round(monkeypatch, root, instance)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    assert _file_state(victim) == before, "the manifest rewrite did not follow the link"
    manifest = instance_state.read_manifest(state)
    assert "cache" not in manifest["kinds"] and "cache" in manifest["not_held"]
    assert instance_state.confirmed_set(root, instance) == state


def test_a_round_that_cannot_take_the_state_lock_does_not_write_through_a_linked_marker_and_says_so(tmp_path, monkeypatch, victim):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance, cache="old")
    instance_state.stale_path(root, instance).symlink_to(victim)
    before = _file_state(victim)
    targets, responses = _round(monkeypatch, root, instance)

    def refuse(_root):
        raise TASKS.StateLockError("held elsewhere")

    monkeypatch.setattr(TASKS, "state_lock", refuse)
    TASKS._keep_cache_recovery(targets, None, None, responses, LOGGER)
    assert _file_state(victim) == before, "the stale marker was not written through the link"
    assert any("Could not mark the recovery state of bw-1 stale" in str(call.args[0]) for call in LOGGER.error.call_args_list), "the failure is reported"
