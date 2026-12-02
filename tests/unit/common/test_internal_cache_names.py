"""Internal temporaries of the cache writers never leave the cache (F6-CACHE, Findings 1 and 3).

Only the exact names this code makes are internal: `.<name>.<8 chars>.bw-tmp` (a staged write) and `.<name>.pending-delete` (what an older build moved a withdrawn
file to). A plugin's own `report.pending-delete` or `x.bw-tmp` is a cache file. The filter applies to the kind `cache` of a state or capture, to the copy of the
cache and to the upload of the cache, and to nothing else.
"""

import tarfile
from io import BytesIO
from pathlib import Path
from shutil import copytree

import pytest

from instance_state import PinnedDirectory, StateTree, backup_target, cache_copy_ignore, is_internal_cache_name, staged_set_target, staged_target

KEY = b"withdrawn private key"
INTERNAL = (".key.pem.pending-delete", ".key.pem.abcdefgh.bw-tmp", ".key.pem.set.abcdefgh.bw-tmp", ".a b.0123_xyz.bw-tmp", "..x.pending-delete")
KEPT = (
    "report.pending-delete",
    "x.bw-tmp",
    ".x.bw-tmp",
    ".x.short.bw-tmp",
    ".x.ABCDEFGH.bw-tmp",
    ".x.abcdefghi.bw-tmp",
    "key.pem",
    "pending-delete",
    ".pending-delete",
    ".bw-tmp",
)


@pytest.mark.parametrize("name", INTERNAL)
def test_the_names_this_code_makes_are_internal(name):
    assert is_internal_cache_name(name)


@pytest.mark.parametrize("name", KEPT)
def test_a_plugin_file_that_only_looks_like_one_is_not(name):
    assert not is_internal_cache_name(name)


def test_the_target_of_each_convention_is_read_back():
    assert backup_target(".key.pem.pending-delete") == "key.pem" and backup_target("key.pem.pending-delete") is None
    assert staged_target(".key.pem.abcdefgh.bw-tmp") == "key.pem" and staged_target(".key.pem.pending-delete") is None
    assert staged_set_target(".key.pem.set.abcdefgh.bw-tmp") == "key.pem" and staged_set_target(".key.pem.abcdefgh.bw-tmp") is None


def _tree(root: Path):
    for name in (*INTERNAL, *KEPT):
        (root / "svc.example").mkdir(parents=True, exist_ok=True)
        (root / "svc.example" / name).write_bytes(KEY)
    return sorted(path.name for path in (root / "svc.example").iterdir())


def test_a_copy_of_the_cache_leaves_the_internal_names_out_and_keeps_the_rest(tmp_path):
    source, copy = tmp_path / "live", tmp_path / "copy"
    _tree(source)

    copytree(source, copy, symlinks=True, ignore=cache_copy_ignore)

    assert sorted(path.name for path in (copy / "svc.example").iterdir()) == sorted(KEPT)


def test_a_directory_whose_name_follows_the_convention_is_copied(tmp_path):
    source, copy = tmp_path / "live", tmp_path / "copy"
    (source / ".odd.pending-delete").mkdir(parents=True)
    (source / ".odd.pending-delete" / "inner").write_bytes(b"x")

    copytree(source, copy, ignore=cache_copy_ignore)

    assert (copy / ".odd.pending-delete" / "inner").read_bytes() == b"x"


def _state(tmp_path):
    state = tmp_path / "accepted" / "instances" / "bw-1"
    for kind in ("cache", "plugins"):
        _tree(state / kind)
    return state


def _archive(pinned: PinnedDirectory):
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        pinned.archive(tf)
    buffer.seek(0)
    with tarfile.open(fileobj=buffer, mode="r:gz") as archive:
        return sorted(Path(member.name).name for member in archive.getmembers() if member.isfile())


def test_a_state_read_back_for_a_restore_leaves_the_internal_names_of_its_cache_out(tmp_path):
    """A recovery state captured by an earlier build may hold a withdrawal backup: it is not put back on an instance."""
    tree = StateTree.open(_state(tmp_path))
    assert tree is not None
    try:
        assert _archive(tree.kind("cache")) == sorted(KEPT)
    finally:
        tree.close()


def test_the_filter_is_the_cache_kind_only(tmp_path):
    """A plugin archive is sent as it is: the names are internal to the cache and to nothing else."""
    tree = StateTree.open(_state(tmp_path))
    assert tree is not None
    try:
        assert _archive(tree.kind("plugins")) == sorted((*INTERNAL, *KEPT))
    finally:
        tree.close()


def test_a_promotion_keeps_what_was_sent_and_not_a_name_the_archive_left_out(tmp_path):
    """`copy_to` compares what it copies with what the archive carried: the two walks must skip the same names, or the promotion fails as a changed capture."""
    tree = StateTree.open(_state(tmp_path))
    assert tree is not None
    try:
        pinned = tree.kind("cache")
        _archive(pinned)
        kept = tmp_path / "kept"

        pinned.copy_to(kept)

        assert sorted(path.name for path in (kept / "svc.example").iterdir()) == sorted(KEPT)
    finally:
        tree.close()
