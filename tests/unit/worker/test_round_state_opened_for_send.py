"""The put-back of an accepted cache opens its state through `instance_state.open_state`: a state that is not the instance's own is never sent.

`_put_back_accepted_cache` read the manifest a second time after `confirmed_set` had selected the state, and asked that read nothing about whose it
was. The state is handed over here as `confirmed_set` found it (the swap this guards against happens between the two reads), and the archive is built by
the real `send_files`. `promote_cache` and `forget_cache` read a manifest a second time too: what they do with another instance's state is pinned below.
"""

import json
import shutil

import pytest
from test_delivery_guarantees import TASKS
from test_job_cache_recovery import _instance, _state
from test_round_state_read_validation import VICTIM, _blob, _errors, put_back  # noqa: F401

import instance_state


def _state_of_another_instance(state, tmp_path):
    """The state of bw-2 under a root of its own, with `state` (bw-1's) removed so a copy or a link can take its place."""
    other = _state(tmp_path / "elsewhere" / "accepted", _instance("bw-2"), cache=VICTIM)
    shutil.rmtree(state)
    return other


def test_a_state_of_another_instance_in_place_of_the_selected_one_is_not_sent(put_back, monkeypatch, tmp_path):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    shutil.copytree(_state_of_another_instance(state, tmp_path), state, symlinks=True)
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is False
    assert sent == {}
    assert VICTIM.encode() not in _blob(sent)
    assert any("holds no recovery copy of it" in e for e in _errors())


def test_a_link_to_the_state_of_another_instance_in_place_of_the_selected_one_is_not_sent(put_back, monkeypatch, tmp_path):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    state.symlink_to(_state_of_another_instance(state, tmp_path))
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is False
    assert sent == {}
    assert any("holds no recovery copy of it" in e for e in _errors())


def test_a_link_to_a_state_that_names_this_instance_is_not_sent_either(put_back, monkeypatch, tmp_path):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    other = _state(tmp_path / "elsewhere" / "accepted", instance, cache=VICTIM)
    shutil.rmtree(state)
    state.symlink_to(other)
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is False
    assert sent == {}
    assert VICTIM.encode() not in _blob(sent)


def test_the_selected_state_that_is_the_instances_own_is_put_back(put_back, monkeypatch):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is True
    assert b"accepted" in _blob(sent)
    assert not _errors()


@pytest.mark.parametrize("changes", [{"not_held": None}, {"not_held": "cache"}, {"not_held": ["cache"]}])
def test_a_manifest_with_an_invalid_not_held_is_never_sent_from(put_back, monkeypatch, changes):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    manifest = json.loads((state / "MANIFEST.json").read_text())
    manifest.update(changes)
    (state / "MANIFEST.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is False
    assert sent == {}


def test_the_manifest_is_read_once_after_the_state_is_selected(put_back, monkeypatch):  # noqa: F811
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    reads = []
    # The module `tasks` imported `open_state` from may not be the one this file imports (the suite loads it its own way): patch the one it runs in.
    namespace = TASKS.open_state.__globals__
    real = namespace["read_manifest_checked"]
    monkeypatch.setitem(namespace, "read_manifest_checked", lambda directory: (reads.append(directory), real(directory))[1])
    assert run() is True
    assert len(reads) == 1


# ── the second manifest read of `promote_cache` and `forget_cache` ───────────────────────────────────────────────────


def _second_read_is_the_state_of_another_instance(monkeypatch):
    """After the first read (`confirmed_set`), the manifest read names another instance: the swap between the two reads."""
    real = instance_state.read_manifest_checked
    reads = []

    def read(directory):
        manifest, failure = real(directory)
        reads.append(directory)
        if len(reads) == 2 and manifest is not None:
            manifest = {**manifest, "identity": instance_state.instance_identity(_instance("bw-2"))}
        return manifest, failure

    monkeypatch.setattr(instance_state, "read_manifest_checked", read)


def test_promotion_never_builds_the_state_of_an_instance_from_another_ones_manifest(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance, cache="old")
    copies = []
    real_copy = instance_state.PinnedDirectory.copy_to
    monkeypatch.setattr(instance_state.PinnedDirectory, "copy_to", lambda self, destination: (copies.append(destination), real_copy(self, destination))[1])
    _second_read_is_the_state_of_another_instance(monkeypatch)
    cache = tmp_path / "newcache"
    cache.mkdir()
    (cache / "job.txt").write_text("new")
    assert instance_state.promote_cache(root, instance, cache) is False
    assert copies == [], "nothing of the state was carried into a new one stamped with this instance's identity"


def test_the_cache_rewrite_never_touches_a_state_whose_manifest_names_another_instance(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance, cache="old")
    before = (state / "MANIFEST.json").read_bytes()
    _second_read_is_the_state_of_another_instance(monkeypatch)
    instance_state.forget_cache(root, instance)
    assert (state / "MANIFEST.json").read_bytes() == before
    assert (state / "cache" / "job.txt").read_text() == "old"
