"""`promote_cache` carries the kinds other than the cache from the instance's current state into the new one through the descriptors it checked (BW-2711).

The state is opened once (`open_state(..., pin=True)`), every kind the manifest lists is asked for through `kind_directory` (which opens it without following a link) and
copied from that open directory (`PinnedDirectory.copy_to`): a kind swapped for a link, or the state itself swapped, after the check changes nothing that is kept. The swap is
made by a hook that runs right after `kind_directory` answered for the kind, which is the window the old by-path `copytree` left open.
"""

import os
import stat
from pathlib import Path

import pytest

import instance_state
from test_snapshot_all_kinds import _instance

MARKER = "BAIT-CONTENT-OF-A-SWAPPED-KIND"
KINDS = ("nginx", "custom_configs", "plugins", "pro_plugins")


def _write(path: Path, text: str, mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mode is not None:
        path.chmod(mode)
    return path


def _state(root: Path, instance, *, cache=True) -> Path:
    """A complete state of `instance`: the four kinds a restore sends, each with some content (modes, a nested directory, a relative link), and a cache."""
    instance_state.ensure_state_root(root)
    final = instance_state.set_path(root, instance)
    staging = final.with_name(final.name + ".new")
    _write(staging / "nginx" / "variables.env", "nginx-accepted\n", 0o600)
    _write(staging / "custom_configs" / "http" / "mine.conf", "custom", 0o640)
    _write(staging / "plugins" / "p" / "plugin.json", "plugin", 0o644)
    (staging / "plugins" / "p" / "link").symlink_to("plugin.json")
    _write(staging / "pro_plugins" / "q" / "plugin.json", "pro", 0o600)
    kinds = [*KINDS]
    if cache:
        _write(staging / "cache" / "old.txt", "old-cache")
        kinds.append("cache")
    instance_state.install_set(staging, final, instance, kinds, "confirmed reload")
    return final


def _pinned_cache(root: Path, text="new-cache"):
    """The round's copy of the cache as `Capture.pinned` hands it out: a directory of a capture under the state root, opened once. Returns the tree to close."""
    capture = root / ".capture-cache-test"
    _write(capture / "cache" / "job.txt", text)
    tree = instance_state.StateTree.open_capture(capture)
    assert tree is not None
    pinned = tree.below("cache", kind="cache")
    assert pinned is not None
    return tree, pinned


def _bait(tmp_path: Path) -> Path:
    """What a link is swapped to: a directory that is a kind with a marker in it, and, for a swapped state, a whole state of its own (every kind, a manifest)."""
    bait = tmp_path / "bait"
    _write(bait / "payload.txt", MARKER)
    _write(bait / "variables.env", MARKER)
    for kind in KINDS:
        _write(bait / kind / "payload.txt", MARKER)
    _write(bait / "nginx" / "variables.env", MARKER)
    return bait


def _tree_text(directory: Path) -> str:
    return "\n".join(path.read_text(errors="replace") for path in sorted(directory.rglob("*")) if path.is_file() and not path.is_symlink())


def _listing(directory: Path) -> dict:
    entries = {}
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory).as_posix()
        status = path.lstat()
        if stat.S_ISLNK(status.st_mode):
            entries[relative] = ("link", os.readlink(path))
        elif stat.S_ISDIR(status.st_mode):
            entries[relative] = ("dir", stat.S_IMODE(status.st_mode))
        else:
            entries[relative] = ("file", stat.S_IMODE(status.st_mode), path.read_bytes())
    return entries


def _swap_after_check(monkeypatch, tmp_path: Path, final: Path, kind: str, *, whole_state=False):
    """Make `kind` (or the whole state directory) a link to a bait directory right after `kind_directory` checked it, inside the promotion's own carry."""
    bait = _bait(tmp_path)
    armed = {"on": False, "done": False}
    real_open, real_check = instance_state.open_state, instance_state.kind_directory

    def open_state(*args, **kwargs):
        result = real_open(*args, **kwargs)
        armed["on"] = True  # the promotion's own read of the manifest; `confirmed_set` before it never calls `open_state`
        return result

    def kind_directory(directory, manifest, name):
        answer = real_check(directory, manifest, name)
        if armed["on"] and name == kind and not armed["done"]:
            armed["done"] = True
            if whole_state:
                moved = tmp_path / "moved-state"
                final.rename(moved)
                final.symlink_to(bait)
            else:
                moved = tmp_path / f"moved-{kind}"
                final.joinpath(kind).rename(moved)
                final.joinpath(kind).symlink_to(bait)
        return answer

    monkeypatch.setattr(instance_state, "open_state", open_state)
    monkeypatch.setattr(instance_state, "kind_directory", kind_directory)
    return armed


@pytest.mark.parametrize("kind", ["nginx", "custom_configs", "plugins", "pro_plugins"])
def test_a_kind_swapped_for_a_link_after_the_check_is_not_followed_into_the_new_state(tmp_path, monkeypatch, kind):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    original = _listing(final / kind)
    armed = _swap_after_check(monkeypatch, tmp_path, final, kind)
    tree, cache = _pinned_cache(root)
    try:
        failure = []
        assert instance_state.promote_cache(root, instance, cache, failure) is True, failure
    finally:
        tree.close()
    assert armed["done"], "the swap hook ran between the check and the carry"
    promoted = instance_state.confirmed_set(root, instance)
    assert promoted is not None
    assert MARKER not in _tree_text(promoted), "what the link pointed to was not carried into the new state"
    assert _listing(promoted / kind) == original, "the kind that was checked is the kind that was kept"
    assert (promoted / "cache" / "job.txt").read_text() == "new-cache"


def test_the_state_directory_swapped_for_a_link_after_the_check_is_not_followed_into_the_new_state(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    armed = _swap_after_check(monkeypatch, tmp_path, final, "plugins", whole_state=True)
    original = {kind: _listing(final / kind) for kind in KINDS}
    tree, cache = _pinned_cache(root)
    try:
        # The kinds are carried from the state that was opened; the swap of its path afterwards neither reaches the copy nor stops the install.
        failure = []
        assert instance_state.promote_cache(root, instance, cache, failure) is True, failure
    finally:
        tree.close()
    assert armed["done"]
    promoted = instance_state.confirmed_set(root, instance)
    assert promoted is not None and not promoted.is_symlink()
    assert MARKER not in _tree_text(promoted), "what the swapped-in directory held was not carried into the new state"
    for kind in KINDS:
        assert _listing(promoted / kind) == original[kind], kind


def test_the_kinds_carried_equal_the_old_construction_and_share_no_inode_with_the_state_they_came_from(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    before = {kind: _listing(final / kind) for kind in KINDS}
    # A second name for every file keeps the inode of the old state alive after the install removes it: a hard link carried over would still be that inode.
    held = tmp_path / "held"
    inodes = {}
    for kind in KINDS:
        for path in (final / kind).rglob("*"):
            if path.is_file() and not path.is_symlink():
                relative = path.relative_to(final).as_posix()
                (held / relative).parent.mkdir(parents=True, exist_ok=True)
                os.link(path, held / relative)
                inodes[relative] = path.stat().st_ino
    modes = {kind: stat.S_IMODE((final / kind).stat().st_mode) for kind in KINDS}
    tree, cache = _pinned_cache(root)
    try:
        assert instance_state.promote_cache(root, instance, cache) is True
    finally:
        tree.close()
    promoted = instance_state.confirmed_set(root, instance)
    manifest = instance_state.read_manifest(promoted)
    assert manifest["kinds"] == [*KINDS, "cache"]
    for kind in KINDS:
        assert _listing(promoted / kind) == before[kind], kind
        assert stat.S_IMODE((promoted / kind).stat().st_mode) == modes[kind]
    for relative, inode in inodes.items():
        copy = promoted / relative
        assert copy.stat().st_ino != inode, f"{relative} is a file of its own, not a hard link to the file of the state it was carried from"
        assert copy.stat().st_nlink == 1


def test_a_link_that_leaves_its_kind_in_the_current_state_is_not_carried_and_the_promotion_fails(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    (final / "plugins" / "evil").symlink_to("/etc")
    tree, cache = _pinned_cache(root)
    try:
        failure = []
        assert instance_state.promote_cache(root, instance, cache, failure) is False
    finally:
        tree.close()
    assert len(failure) == 1 and isinstance(failure[0], instance_state.CaptureHoldsLinks)
    assert failure[0].names == ("plugins/evil",)
    assert not any(path.name == ".new" or path.name.endswith(".new") for path in (root / "instances").iterdir()), "no staging directory is left"
    assert "cache" in (instance_state.read_manifest(final).get("not_held") or []), "the older state is marked as not holding the cache, as for any failed build"


def _open_descriptors() -> int:
    return len(os.listdir("/proc/self/fd"))


@pytest.mark.parametrize("outcome", ["promoted", "refused"])
def test_the_descriptors_of_the_state_opened_for_the_carry_are_closed(tmp_path, outcome):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    if outcome == "refused":
        (final / "custom_configs" / "evil").symlink_to("../../outside")
    tree, cache = _pinned_cache(root)
    try:
        instance_state.promote_cache(root, instance, cache, [])  # warm anything lazily opened
        _state(root, instance)
        if outcome == "refused":
            (instance_state.set_path(root, instance) / "custom_configs" / "evil").symlink_to("../../outside")
        before = _open_descriptors()
        failure = (
            []
        )  # kept alive, and with it the traceback of the exception it holds and every frame and local that traceback reaches: only a close in the function frees them
        instance_state.promote_cache(root, instance, cache, failure)
        assert bool(failure) == (outcome == "refused")
        assert _open_descriptors() == before
    finally:
        tree.close()
