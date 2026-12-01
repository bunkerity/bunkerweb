"""A restore opens a recovery state once, through `instance_state.open_state`, and sends nothing from one it cannot show is the instance's own.

`_restore_accepted_files` used to re-read the saved snapshot path without asking whether that path is still a real directory or whether the manifest
it reads now still names the instance being restored: another instance's state moved or linked to that path passed every check on its children and was
sent, authenticated, to this instance. And `listed_kinds` accepted `not_held: null` and a kind listed both as held and as not held, so a restore could
send material the manifest says it lacks and report the failure only after that write. The archives here are built by the real `ApiCaller.send_files`
(`Archives`), and a recorder replaces `_push_configs`, so what would reach the instance is read, never inferred.
"""

import json
import shutil
from pathlib import Path

import pytest

import instance_state
from test_promote_kinds_pinned import _pinned_cache
from test_snapshot_all_kinds import _instance
from test_state_read_validation import ENDPOINTS, KINDS, VICTIM, _errors, _link_to, _rewrite_manifest, _state_with_kinds, everything_sent, restore  # noqa: F401

ALL = {"/confs", *ENDPOINTS.values()}


@pytest.fixture
def recorded(restore, monkeypatch):  # noqa: F811
    """`restore`, with the send of the configuration tree recorded too: `sent` holds the archives of the other kinds."""
    push, instance, state, sent, victim = restore
    trees = []
    real = push._push_configs

    def push_configs(instances, source, *args, **kwargs):
        trees.append(Path(source))
        return real(instances, source, *args, **kwargs)

    monkeypatch.setattr(push, "_push_configs", push_configs)
    return push, instance, state, sent, victim, trees


def _state_of(root: Path, name: str, content=VICTIM) -> Path:
    """A complete, valid state of another instance, under its own root: every kind real, a manifest that names that instance."""
    instance = _instance(name)
    final = _state_with_kinds(root, instance, ["nginx", *KINDS], root.parent)
    for kind in ("nginx", *KINDS):
        (final / kind).mkdir(exist_ok=True)
        (final / kind / "variables.env" if kind == "nginx" else final / kind / "secret.txt").write_text(content)
    return final


def _nothing_left_the_worker(sent, trees):
    assert sent == {}
    assert trees == []
    assert VICTIM.encode() not in everything_sent(sent)


# ── item 1: the state is the instance's own, a real directory, or nothing is sent ────────────────────────────────────


def test_a_state_of_another_instance_in_place_of_the_saved_one_is_not_sent(recorded, tmp_path):
    push, instance, state, sent, _victim, trees = recorded
    other = _state_of(tmp_path / "elsewhere" / "accepted", "bw-2")
    shutil.rmtree(state)
    shutil.copytree(other, state, symlinks=True)
    assert push._restore_accepted_files(state, instance) is False
    _nothing_left_the_worker(sent, trees)
    assert "The recovery copy of bw-1 is not readable now (it was being replaced): nothing was put back" in _errors(push)


def test_a_link_to_the_state_of_another_instance_in_place_of_the_saved_one_is_not_sent(recorded, tmp_path):
    push, instance, state, sent, _victim, trees = recorded
    other = _state_of(tmp_path / "elsewhere" / "accepted", "bw-2")
    shutil.rmtree(state)
    state.symlink_to(other)
    assert push._restore_accepted_files(state, instance) is False
    _nothing_left_the_worker(sent, trees)
    assert "The recovery copy of bw-1 is not readable now (it was being replaced): nothing was put back" in _errors(push)


def test_a_link_to_a_state_that_names_this_instance_is_not_sent_either(recorded, tmp_path):
    """The identity is right, the directory is not the instance's own: only a link check says so."""
    push, instance, state, sent, _victim, trees = recorded
    other = _state_of(tmp_path / "elsewhere" / "accepted", "bw-1")
    assert json.loads((other / "MANIFEST.json").read_text())["identity"] == json.loads((state / "MANIFEST.json").read_text())["identity"]
    shutil.rmtree(state)
    state.symlink_to(other)
    assert push._restore_accepted_files(state, instance) is False
    _nothing_left_the_worker(sent, trees)
    assert "The recovery copy of bw-1 is not readable now (it was being replaced): nothing was put back" in _errors(push)


def test_the_instances_own_state_still_restores(recorded):
    push, instance, state, sent, _victim, trees = recorded
    assert push._restore_accepted_files(state, instance) is True
    assert trees == [state / "nginx"]
    assert set(sent) == ALL
    assert not _errors(push)


def test_a_state_whose_identity_names_a_re_registered_instance_of_the_same_host_is_not_sent(recorded):
    push, instance, state, sent, _victim, trees = recorded
    _rewrite_manifest(state, identity=instance_state.instance_identity(_instance("bw-1", created="2027-01-01")))
    assert push._restore_accepted_files(state, instance) is False
    _nothing_left_the_worker(sent, trees)


def test_the_manifest_is_read_once_per_restore(recorded, monkeypatch):
    """Every decision up to the last send is taken on the one manifest that was validated: no later read can see another."""
    push, instance, state, sent, _victim, trees = recorded
    reads = []
    real = instance_state.read_manifest_checked
    monkeypatch.setattr(instance_state, "read_manifest_checked", lambda directory: (reads.append(directory), real(directory))[1])
    assert push._restore_accepted_files(state, instance) is True
    assert len(reads) == 1


# ── item 2: `not_held` is a list of known kinds disjoint from `kinds`, or absent ─────────────────────────────────────

INVALID = {
    "null": {"not_held": None},
    "string": {"not_held": "cache"},
    "number": {"not_held": 0},
    "object": {"not_held": {"cache": 1}},
    "overlap-cache": {"not_held": ["cache"]},
    "overlap-plugins": {"not_held": ["plugins"]},
    "overlap-nginx": {"not_held": ["nginx"]},
    "overlap-among-valid": {"not_held": ["cache", "custom_configs"]},
}


@pytest.mark.parametrize("label", sorted(INVALID))
def test_an_invalid_not_held_is_no_state_and_a_restore_sends_nothing(recorded, label):
    push, instance, state, sent, _victim, trees = recorded
    _rewrite_manifest(state, **INVALID[label])
    assert instance_state.listed_kinds(json.loads((state / "MANIFEST.json").read_text())) is None
    assert push._confirmed_set(instance) is None
    assert push._restore_accepted_files(state, instance) is False
    _nothing_left_the_worker(sent, trees)
    assert "The recovery copy of bw-1 is not readable now (it was being replaced): nothing was put back" in _errors(push)


def test_a_state_listing_a_kind_as_held_and_as_not_held_never_sends_that_kind_then_fails(recorded):
    """The reviewer's case: before, the kind went out and the failure was reported after the authenticated write."""
    push, instance, state, sent, _victim, trees = recorded
    _rewrite_manifest(state, not_held=["cache"])
    assert push._restore_accepted_files(state, instance) is False
    assert "/cache" not in sent
    _nothing_left_the_worker(sent, trees)


def test_an_absent_not_held_stays_valid(recorded):
    push, instance, state, sent, _victim, trees = recorded
    manifest = json.loads((state / "MANIFEST.json").read_text())
    del manifest["not_held"]
    (state / "MANIFEST.json").write_text(json.dumps(manifest))
    assert instance_state.listed_kinds(manifest) == manifest["kinds"]
    assert push._confirmed_set(instance) == state
    assert push._restore_accepted_files(state, instance) is True
    assert set(sent) == ALL


def test_an_empty_not_held_stays_valid(recorded):
    push, instance, state, sent, _victim, trees = recorded
    _rewrite_manifest(state, not_held=[])
    assert push._restore_accepted_files(state, instance) is True
    assert set(sent) == ALL


def test_a_valid_disjoint_not_held_is_a_state_and_keeps_reporting_an_incomplete_restore(recorded):
    push, instance, state, sent, _victim, trees = recorded
    shutil.rmtree(state / "plugins")
    kinds = [kind for kind in json.loads((state / "MANIFEST.json").read_text())["kinds"] if kind != "plugins"]
    _rewrite_manifest(state, kinds=kinds, not_held=["plugins"])
    assert push._confirmed_set(instance) == state
    assert push._restore_accepted_files(state, instance) is False
    assert "The recovery copy of bw-1 holds no plugins: it stays as the refused run pushed it, so the restore is incomplete" in _errors(push)
    assert "/plugins" not in sent
    assert set(sent) == ALL - {"/plugins"}, "what the state does hold still goes back"


@pytest.mark.parametrize("not_held", [[], ["cache"], ["plugins", "pro_plugins"]])
def test_what_our_own_writers_produce_is_accepted(tmp_path, not_held):
    """`install_set` writes a list, `forget_cache` moves `cache` from `kinds` to `not_held`, `promote_cache` does the reverse: all disjoint lists."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    kinds = ["nginx", *(kind for kind in KINDS if kind not in not_held)]
    final = _state_with_kinds(root, instance, kinds, tmp_path)
    for kind in kinds:
        (final / kind).mkdir(exist_ok=True)
    _rewrite_manifest(final, not_held=not_held)
    assert instance_state.confirmed_set(root, instance) == final


def test_forget_cache_then_promote_cache_keep_the_state_valid(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state_with_kinds(root, instance, ["nginx", "cache"], tmp_path)
    instance_state.forget_cache(root, instance)
    manifest = json.loads((final / "MANIFEST.json").read_text())
    assert manifest["kinds"] == ["nginx"] and manifest["not_held"] == ["cache"]
    assert instance_state.confirmed_set(root, instance) == final
    tree, cache = _pinned_cache(root, "new")
    try:
        assert instance_state.promote_cache(root, instance, cache) is True
    finally:
        tree.close()
    manifest = json.loads((final / "MANIFEST.json").read_text())
    assert "cache" in manifest["kinds"] and manifest["not_held"] == []
    assert (final / "cache" / "job.txt").read_text() == "new"
    assert instance_state.confirmed_set(root, instance) == final


# ── item 3: a failure known before the first send is reported before it, with nothing sent ──────────────────────────


def test_a_restore_that_cannot_be_completed_for_a_known_reason_sends_nothing_at_all(recorded):
    """No manifest, a configuration tree that is a link, another instance's manifest: each is known before the first send."""
    push, instance, state, sent, victim, trees = recorded
    _link_to(state / "nginx", victim)
    assert push._restore_accepted_files(state, instance) is False
    _nothing_left_the_worker(sent, trees)
    (state / "MANIFEST.json").unlink()
    assert push._restore_accepted_files(state, instance) is False
    _nothing_left_the_worker(sent, trees)


def test_a_kind_that_cannot_be_read_is_known_before_the_first_send_and_the_others_still_go(recorded):
    """Kept as FIX-SNAPSHOT-14 reports it: a smaller restore is still put back, and it is reported as a failure."""
    push, instance, state, sent, victim, trees = recorded
    _link_to(state / "cache", victim)
    assert push._restore_accepted_files(state, instance) is False
    assert "The recovery copy of bw-1 lists cache but does not hold it" in _errors(push)
    assert "/cache" not in sent
    assert VICTIM.encode() not in everything_sent(sent)
    assert set(sent) == ALL - {"/cache"}


def test_every_kind_is_resolved_before_the_first_send(recorded, monkeypatch):
    push, instance, state, sent, _victim, trees = recorded
    events = []
    real = instance_state.kind_directory
    monkeypatch.setattr(instance_state, "kind_directory", lambda *a, **k: (events.append("resolve"), real(*a, **k))[1])
    real_one = push._push_one_kind
    monkeypatch.setattr(push, "_push_one_kind", lambda *a, **k: (events.append("send"), real_one(*a, **k))[1])
    assert push._restore_accepted_files(state, instance) is True
    assert "send" in events
    assert events[: events.index("send")].count("resolve") >= 1 + len(ENDPOINTS), events
