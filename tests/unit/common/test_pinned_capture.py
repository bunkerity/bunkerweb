"""The capture of a push: a directory under the state root a writer fills by path, then opens ONCE and reads only through the descriptors it opened.

`StateTree.open_capture` opens the capture with every name below the trusted parent `O_DIRECTORY | O_NOFOLLOW`; `StateTree.below` opens a directory of it the same way
and hands it out as the `PinnedDirectory` the archive and the promotion walk; `PinnedDirectory.copy_to` makes a copy of it for a state (every regular file a file of its own,
never a hard link to the capture), judging links and special files exactly as the archive does.
"""

import os
import shutil
import stat
import tarfile
from io import BytesIO
from pathlib import Path

import pytest

import instance_state


def _write(path: Path, text: str = "x", mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mode is not None:
        path.chmod(mode)
    return path


def _capture(tmp_path) -> Path:
    root = tmp_path / "state" / "accepted"
    instance_state.ensure_state_root(root)
    path = root / ".capture-x"
    (path / "shared").mkdir(parents=True, mode=0o700)
    (path / "nginx").mkdir(mode=0o700)
    return path


def _realistic(directory: Path) -> Path:
    """A kind as the capture holds it: modes, a hard link pair, Let's Encrypt style relative links, a dangling link, an empty directory, a FIFO, unicode names."""
    _write(directory / "a.txt", "alpha", 0o640)
    _write(directory / "sub" / "b.txt", "beta", 0o600)
    _write(directory / "sub" / "run.sh", "#!/bin/sh\n", 0o755)
    os.link(directory / "a.txt", directory / "sub" / "a-again.txt")
    _write(directory / "archive" / "site" / "fullchain1.pem", "pem")
    (directory / "live" / "site").mkdir(parents=True)
    (directory / "live" / "site" / "fullchain.pem").symlink_to("../../archive/site/fullchain1.pem")
    (directory / "dangling").symlink_to("nowhere/at/all")
    (directory / "empty").mkdir(mode=0o750)
    (directory / "empty").chmod(0o750)
    _write(directory / "ünï cödé" / "fichier avec blancs.txt", "unicode")
    os.mkfifo(directory / "pipe")
    return directory


def _listing(root: Path) -> dict:
    entries = {}
    for current, names, files in os.walk(root, followlinks=False):
        for name in (*names, *files):
            path = Path(current, name)
            relative = path.relative_to(root).as_posix()
            status = path.lstat()
            if path.is_symlink():
                entries[relative] = ("link", os.readlink(path))
            elif stat.S_ISDIR(status.st_mode):
                entries[relative] = ("dir", stat.S_IMODE(status.st_mode), status.st_mtime_ns)
            elif stat.S_ISREG(status.st_mode):
                entries[relative] = ("file", stat.S_IMODE(status.st_mode), status.st_size, path.read_bytes(), status.st_mtime_ns)
            else:
                entries[relative] = ("special", stat.S_IMODE(status.st_mode))
    return entries


# ── opening ──────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_capture_opens_and_keeps_the_directory_it_opened(tmp_path):
    capture = _capture(tmp_path)
    _write(capture / "shared" / "plugins" / "p.txt", "original")
    tree = instance_state.StateTree.open_capture(capture)
    assert tree is not None
    try:
        pinned = tree.below("shared", "plugins", kind="plugins")
        capture.rename(capture.with_name(".capture-aside"))
        bait = tmp_path / "bait"
        _write(bait / "shared" / "plugins" / "p.txt", "BAIT")
        capture.symlink_to(bait)
        buffer = BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as tf:
            pinned.archive(tf)
        buffer.seek(0)
        with tarfile.open(fileobj=buffer) as tf:
            assert tf.extractfile("./p.txt").read() == b"original"
    finally:
        tree.close()


@pytest.mark.parametrize("what", ["link", "missing", "file"])
def test_a_capture_that_is_a_link_or_missing_or_a_file_is_not_opened(tmp_path, what):
    capture = _capture(tmp_path)
    shutil.rmtree(capture)
    if what == "link":
        bait = tmp_path / "bait"
        bait.mkdir()
        capture.symlink_to(bait)
    elif what == "file":
        capture.write_text("x")
    assert instance_state.StateTree.open_capture(capture) is None


def test_a_state_root_that_is_a_link_does_not_open_a_capture(tmp_path):
    capture = _capture(tmp_path)
    root = capture.parent
    real = root.with_name("accepted-real")
    root.rename(real)
    root.symlink_to(real)
    assert instance_state.StateTree.open_capture(root / capture.name) is None


@pytest.mark.parametrize("swap", ["link", "missing", "file"])
def test_a_directory_of_the_capture_that_is_not_a_real_directory_is_not_opened(tmp_path, swap):
    capture = _capture(tmp_path)
    _write(capture / "shared" / "plugins" / "p.txt")
    target = capture / "shared" / "plugins"
    shutil.rmtree(target)
    if swap == "link":
        bait = tmp_path / "bait"
        bait.mkdir()
        target.symlink_to(bait)
    elif swap == "file":
        target.write_text("x")
    tree = instance_state.StateTree.open_capture(capture)
    try:
        assert tree.below("shared", "plugins", kind="plugins") is None
    finally:
        tree.close()


def test_a_link_in_the_middle_of_the_chain_is_not_followed(tmp_path):
    capture = _capture(tmp_path)
    bait = tmp_path / "bait"
    _write(bait / "plugins" / "p.txt", "BAIT")
    shutil.rmtree(capture / "shared")
    (capture / "shared").symlink_to(bait)
    tree = instance_state.StateTree.open_capture(capture)
    try:
        assert tree.below("shared", "plugins", kind="plugins") is None
    finally:
        tree.close()


def test_below_gives_the_directory_it_opened_before_and_never_opens_a_new_one_when_asked_not_to(tmp_path):
    capture = _capture(tmp_path)
    _write(capture / "shared" / "plugins" / "p.txt")
    tree = instance_state.StateTree.open_capture(capture)
    try:
        assert tree.below("shared", "cache", kind="cache", new=False) is None
        first = tree.below("shared", "plugins", kind="plugins")
        _write(capture / "shared" / "cache" / "c.txt")
        assert tree.below("shared", "plugins", kind="plugins") is first
        assert tree.below("shared", "plugins", kind="plugins", new=False) is first
        assert tree.below("shared", "cache", kind="cache", new=False) is None, "what appeared after the capture was opened is not part of it"
    finally:
        tree.close()


def test_the_kind_a_pinned_directory_carries_decides_how_strict_the_archive_is(tmp_path):
    capture = _capture(tmp_path)
    for name in ("nginx/bw-1", "shared/cache"):
        _write(capture / name / "variables.env", "x")
        (capture / name / "evil").symlink_to("/etc")
    tree = instance_state.StateTree.open_capture(capture)
    try:
        configuration = tree.below("nginx", "bw-1", kind="nginx")
        with pytest.raises(OSError, match="not sent"):
            with tarfile.open(fileobj=BytesIO(), mode="w") as tf:
                configuration.archive(tf)
        cache = tree.below("shared", "cache", kind="cache")
        with tarfile.open(fileobj=BytesIO(), mode="w") as tf:
            cache.archive(tf)
        assert tree.refused == ["nginx/evil", "cache/evil"]
    finally:
        tree.close()


def test_closing_the_capture_tree_closes_every_descriptor(tmp_path):
    capture = _capture(tmp_path)
    _write(capture / "shared" / "plugins" / "p.txt")
    before = len(os.listdir("/proc/self/fd"))
    tree = instance_state.StateTree.open_capture(capture)
    tree.below("shared", "plugins", kind="plugins")
    tree.below("nginx", kind="nginx")
    assert len(os.listdir("/proc/self/fd")) > before
    tree.close()
    assert len(os.listdir("/proc/self/fd")) == before


def test_a_capture_pins_itself_on_first_use_and_closes_with_its_release(tmp_path):
    root = tmp_path / "state" / "accepted"
    instance_state.ensure_state_root(root)
    held = instance_state.open_capture(root, "cache")
    _write(held.path / "cache" / "c.txt", "c")
    before = len(os.listdir("/proc/self/fd"))
    pinned = held.pinned("cache", kind="cache")
    assert pinned is not None and held.pinned("cache", kind="cache") is pinned
    assert len(os.listdir("/proc/self/fd")) > before
    held.release()
    assert len(os.listdir("/proc/self/fd")) < before, "the lock of the capture and the pinned directories are both let go"
    assert not held.path.exists()


def test_a_capture_that_was_replaced_before_its_first_use_does_not_pin(tmp_path):
    root = tmp_path / "state" / "accepted"
    instance_state.ensure_state_root(root)
    held = instance_state.open_capture(root, "cache")
    bait = tmp_path / "bait"
    _write(bait / "cache" / "c.txt", "BAIT")
    held.path.rename(held.path.with_name(".aside"))
    held.path.symlink_to(bait)
    assert held.pinned("cache", kind="cache") is None
    held.release()


# ── copying a pinned directory into a state ──────────────────────────────────────────────────────────────────────────────


def _without_fifos(directory, names):
    return [name for name in names if stat.S_ISFIFO(os.lstat(os.path.join(directory, name)).st_mode)]


def _pinned(tmp_path, source: Path, kind="cache"):
    capture = _capture(tmp_path)
    shutil.copytree(source, capture / "shared" / kind, symlinks=True, ignore=_without_fifos)
    for fifo in [p for p in Path(source).rglob("*") if stat.S_ISFIFO(p.lstat().st_mode)]:
        os.mkfifo(capture / "shared" / kind / fifo.relative_to(source))
    tree = instance_state.StateTree.open_capture(capture)
    return capture, tree, tree.below("shared", kind, kind=kind)


def test_the_copy_of_an_untouched_directory_equals_the_old_construction(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source)
    try:
        old = tmp_path / "old"
        shutil.copytree(capture / "shared" / "cache", old, symlinks=True, copy_function=instance_state.link_or_copy, ignore=_without_fifos)
        new = tmp_path / "new"
        pinned.copy_to(new)
        assert stat.S_ISFIFO((new / "pipe").lstat().st_mode), "a FIFO is carried as the FIFO, as the archive carries it"
        assert {k: v for k, v in _listing(new).items() if k != "pipe"} == _listing(old)
        assert stat.S_IMODE(new.stat().st_mode) == stat.S_IMODE(old.stat().st_mode)
        for relative in ("a.txt", "sub/b.txt", "sub/run.sh"):
            assert (new / relative).stat().st_ino != (
                capture / "shared" / "cache" / relative
            ).stat().st_ino, "regular files are copies of their own, not hard links to the capture (FIX-TOCTOU-5)"
    finally:
        tree.close()


def test_the_copy_reads_the_directory_that_was_opened_not_the_path(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source)
    try:
        bait = tmp_path / "bait"
        _write(bait / "a.txt", "BAIT")
        (capture / "shared" / "cache").rename(capture / "shared" / "cache.aside")
        (capture / "shared" / "cache").symlink_to(bait)
        new = tmp_path / "new"
        pinned.copy_to(new)
        assert (new / "a.txt").read_text() == "alpha"
        assert not (new / "BAIT").exists()
    finally:
        tree.close()


@pytest.mark.parametrize("target", ["/etc", "../../outside", "a/../../up"])
def test_a_link_that_leaves_the_directory_is_not_copied_and_fails_the_copy(tmp_path, target):
    source = _realistic(tmp_path / "source")
    (source / "evil").symlink_to(target)
    capture, tree, pinned = _pinned(tmp_path, source)
    try:
        with pytest.raises(OSError, match="evil"):
            pinned.copy_to(tmp_path / "new")
    finally:
        tree.close()


def test_a_fifo_is_carried_where_the_archive_carries_it_and_refused_in_the_configuration(tmp_path):
    source = tmp_path / "source"
    _write(source / "variables.env")
    os.mkfifo(source / "pipe")
    capture, tree, cache = _pinned(tmp_path, source)
    try:
        cache.copy_to(tmp_path / "new")
        assert stat.S_ISFIFO((tmp_path / "new" / "pipe").lstat().st_mode)
        shutil.rmtree(capture / "nginx")
        shutil.copytree(source, capture / "nginx", symlinks=True, ignore=_without_fifos)
        os.mkfifo(capture / "nginx" / "pipe")
        tree.close()
        tree = instance_state.StateTree.open_capture(capture)
        configuration = tree.below("nginx", kind="nginx")
        with pytest.raises(OSError, match="pipe"):
            configuration.copy_to(tmp_path / "new-nginx")
    finally:
        tree.close()


def test_a_socket_is_refused(tmp_path):
    import socket

    source = tmp_path / "source"
    _write(source / "a.txt")
    capture, tree, pinned = _pinned(tmp_path, source)
    server = socket.socket(socket.AF_UNIX)
    try:
        server.bind(str(capture / "shared" / "cache" / "sock"))
        with pytest.raises(OSError, match="sock"):
            pinned.copy_to(tmp_path / "new")
    finally:
        server.close()
        tree.close()


def test_the_copy_of_a_closed_tree_fails(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source)
    tree.close()
    with pytest.raises(ValueError):
        pinned.copy_to(tmp_path / "new")


def test_promote_cache_copies_a_pinned_cache_and_a_path_the_way_it_always_did(tmp_path):
    root = tmp_path / "state" / "accepted"
    instance_state.ensure_state_root(root)
    instance = {"hostname": "bw-1", "creation_date": "2026-01-01"}
    final = instance_state.set_path(root, instance)
    staging = final.with_name(final.name + ".new")
    _write(staging / "nginx" / "variables.env", "nginx\n")
    _write(staging / "custom_configs" / "c.conf", "c")
    instance_state.install_set(staging, final, instance, ["nginx", "custom_configs"], "confirmed reload")
    cache = _realistic(tmp_path / "cache-source")
    capture, tree, pinned = _pinned(tmp_path, cache)
    try:
        (capture / "shared" / "cache").rename(capture / "shared" / "cache.aside")
        bait = tmp_path / "bait"
        _write(bait / "a.txt", "BAIT")
        (capture / "shared" / "cache").symlink_to(bait)
        assert instance_state.promote_cache(root, instance, pinned) is True
        assert (final / "cache" / "a.txt").read_text() == "alpha"
        assert not (final / "cache" / "BAIT").exists()
        assert "cache" in instance_state.read_manifest(final)["kinds"]
    finally:
        tree.close()


def test_promote_cache_of_a_pinned_cache_with_a_link_out_fails_and_drops_the_cache_of_the_state(tmp_path):
    root = tmp_path / "state" / "accepted"
    instance_state.ensure_state_root(root)
    instance = {"hostname": "bw-1", "creation_date": "2026-01-01"}
    final = instance_state.set_path(root, instance)
    staging = final.with_name(final.name + ".new")
    _write(staging / "nginx" / "variables.env", "nginx\n")
    _write(staging / "cache" / "old.txt", "old")
    instance_state.install_set(staging, final, instance, ["nginx", "cache"], "confirmed reload")
    cache = _realistic(tmp_path / "cache-source")
    (cache / "evil").symlink_to("/etc")
    capture, tree, pinned = _pinned(tmp_path, cache)
    try:
        assert instance_state.promote_cache(root, instance, pinned) is False
        assert not (final / "cache").exists()
        assert "cache" in (instance_state.read_manifest(final).get("not_held") or [])
    finally:
        tree.close()


@pytest.mark.parametrize("swap", ["link", "another file"])
def test_a_file_swapped_after_it_was_opened_is_copied_as_the_file_that_was_opened(tmp_path, monkeypatch, swap):
    """The copy is written from the descriptor that was opened: an entry swapped for a link, or for another file, after the open changes nothing of what is kept."""
    source = tmp_path / "source"
    _write(source / "a.txt", "alpha")
    capture, tree, pinned = _pinned(tmp_path, source)
    entry = capture / "shared" / "cache" / "a.txt"
    bait = _write(tmp_path / "bait.txt", "BAIT")
    real = instance_state._own_regular

    def swap_after_the_open(opened):
        handle = real(opened)
        entry.unlink()
        if swap == "link":
            entry.symlink_to(bait)
        else:
            _write(entry, "BAIT")
        return handle

    monkeypatch.setattr(instance_state, "_own_regular", swap_after_the_open)
    try:
        pinned.copy_to(tmp_path / "new")
        copied = tmp_path / "new" / "a.txt"
        assert copied.is_file() and not copied.is_symlink()
        assert copied.read_bytes() == b"alpha", "the bytes of the file that was opened, not the bait"
    finally:
        tree.close()


@pytest.mark.parametrize("swap", ["directory", "link", "gone"])
def test_an_entry_that_is_no_longer_what_the_listing_recorded_is_not_kept(tmp_path, monkeypatch, swap):
    source = tmp_path / "source"
    _write(source / "a.txt", "alpha")
    capture, tree, pinned = _pinned(tmp_path, source)
    real = instance_state._scan_directory

    def scan_then_swap(*args, **kwargs):
        entries = real(*args, **kwargs)
        entry = capture / "shared" / "cache" / "a.txt"
        entry.unlink()
        if swap == "directory":
            entry.mkdir()
        elif swap == "link":
            entry.symlink_to("elsewhere")
        return entries

    monkeypatch.setattr(instance_state, "_scan_directory", scan_then_swap)
    try:
        with pytest.raises(OSError, match="changed while it was copied"):
            pinned.copy_to(tmp_path / "new")
    finally:
        tree.close()


# ── FIX-TOCTOU-4: what is kept is what was sent, a regular file's descriptor is owned from the open ───────────────────────────────────────────────────


def _archived(pinned) -> list:
    """What `ApiCaller.send_files(archive=...)` does with a pinned directory: walk it into an open archive. Returns the members, for the tests that compare them."""
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tf:
        pinned.archive(tf)
    buffer.seek(0)
    with tarfile.open(fileobj=buffer, mode="r:gz") as tf:
        return [(m.name, m.type, m.mode, m.size, m.linkname, tf.extractfile(m).read() if m.isfile() else None) for m in tf.getmembers()]


def _open_descriptors() -> int:
    return len(os.listdir("/proc/self/fd"))


def _plain_replace(path: Path, text: str) -> None:
    """A new inode with other bytes under the same name (a writer that renames a file over it)."""
    other = path.with_name(path.name + ".other")
    other.write_text(text)
    other.chmod(path.stat().st_mode & 0o7777)
    os.replace(other, path)


def _in_place(path: Path, text: str) -> None:
    with path.open("r+") as handle:
        handle.write(text)


CHANGES_AFTER_THE_SEND = {
    "a file added": lambda root: _write(root / "late.txt", "late"),
    "a file removed": lambda root: (root / "a.txt").unlink(),
    "a file replaced by another of the same size": lambda root: _plain_replace(root / "a.txt", "ALPHA"),
    "a file rewritten in place with the same size": lambda root: _in_place(root / "a.txt", "ALPHA"),
    "a file replaced by a link": lambda root: ((root / "a.txt").unlink(), (root / "a.txt").symlink_to("sub/b.txt")),
    "the mode of a file changed": lambda root: (root / "a.txt").chmod(0o600),
    "the mode of a directory changed": lambda root: (root / "empty").chmod(0o700),
    "an empty directory removed": lambda root: (root / "empty").rmdir(),
    "a link retargeted": lambda root: ((root / "dangling").unlink(), (root / "dangling").symlink_to("somewhere/else")),
    "a file replaced by a directory": lambda root: ((root / "sub" / "b.txt").unlink(), (root / "sub" / "b.txt").mkdir()),
    "a FIFO replaced by a file": lambda root: ((root / "pipe").unlink(), _write(root / "pipe", "no longer a pipe")),
}


@pytest.mark.parametrize("change", list(CHANGES_AFTER_THE_SEND))
def test_a_directory_that_changed_after_it_was_archived_is_not_kept(tmp_path, change):
    """The archive records, per member, name, type, mode, size, link target and the bytes of a regular file; the copy is checked against it before it is kept."""
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        _archived(pinned)
        CHANGES_AFTER_THE_SEND[change](capture / "shared" / "plugins")
        with pytest.raises(OSError, match="changed after it was sent"):
            pinned.copy_to(tmp_path / "new")
    finally:
        tree.close()


def test_a_directory_that_is_what_was_archived_is_kept_as_before_whatever_its_members_are(tmp_path):
    """Hard link pair (a tar hard link member), relative and dangling links, an empty directory, a FIFO, unicode names: archive then copy, nothing refused."""
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        os.link(capture / "shared" / "plugins" / "a.txt", capture / "shared" / "plugins" / "sub" / "linked.txt")
        (capture / "shared" / "plugins" / "pipe").chmod(0o666)  # `mkfifo` is cut by the umask: the copy must set the mode again
        members = _archived(pinned)
        assert any(member[1] == tarfile.LNKTYPE for member in members), "the capture holds a second name of an inode: a hard link member"
        pinned.copy_to(tmp_path / "new")
        assert stat.S_IMODE((tmp_path / "new" / "pipe").lstat().st_mode) == 0o666, "the FIFO carries its own mode, not the one the umask left"
        plain = tmp_path / "plain"
        pinned.copy_to(plain)
        assert _listing(tmp_path / "new") == _listing(plain)
    finally:
        tree.close()


def test_only_a_change_of_time_is_not_a_change_of_what_was_sent(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        _archived(pinned)
        os.utime(capture / "shared" / "plugins" / "a.txt", (1, 1))
        pinned.copy_to(tmp_path / "new")
    finally:
        tree.close()


def test_a_directory_archived_twice_with_different_content_cannot_be_kept(tmp_path):
    """Two archives of one directory are two different things sent: the copy cannot be both."""
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        _archived(pinned)
        _write(capture / "shared" / "plugins" / "late.txt", "late")
        _archived(pinned)
        with pytest.raises(OSError, match="changed after it was sent"):
            pinned.copy_to(tmp_path / "new")
    finally:
        tree.close()


def test_a_directory_archived_twice_with_the_same_content_is_kept(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        _archived(pinned)
        _archived(pinned)
        pinned.copy_to(tmp_path / "new")
    finally:
        tree.close()


def test_a_directory_that_was_never_archived_is_copied_without_a_check(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        _write(capture / "shared" / "plugins" / "late.txt", "late")
        pinned.copy_to(tmp_path / "new")
        assert (tmp_path / "new" / "late.txt").read_text() == "late"
    finally:
        tree.close()


def test_the_record_of_what_was_sent_is_not_kept_when_the_archive_fails(tmp_path):
    """An archive that raised (a configuration with a link out) sent nothing: it leaves no record to hold a later copy to."""
    source = tmp_path / "source"
    _write(source / "variables.env", "x")
    (source / "evil").symlink_to("/etc")
    capture, tree, pinned = _pinned(tmp_path, source, kind="nginx")
    try:
        with pytest.raises(OSError):
            _archived(pinned)
        assert tree.sent == {}
    finally:
        tree.close()


def test_the_record_holds_digests_and_no_content(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        _archived(pinned)
        record = repr(tree.sent)
        for text in ("alpha", "beta", "unicode"):
            assert text not in record
    finally:
        tree.close()


# ── an override (the instance's own `variables.env`) is archived and kept with its own bytes, never written into the capture ─────────────────────────


def test_an_override_of_a_pinned_directory_is_archived_and_kept_and_the_captured_file_stays_as_it_was(tmp_path):
    source = tmp_path / "source"
    _write(source / "variables.env", "RENDERED\n", 0o640)
    _write(source / "other.conf", "other")
    capture, tree, pinned = _pinned(tmp_path, source, kind="nginx")
    try:
        captured = capture / "shared" / "nginx" / "variables.env"
        before = (captured.read_bytes(), captured.stat().st_ino, captured.stat().st_mtime_ns)
        pinned.override("variables.env", b"ADJUSTED\n")
        members = {member[0]: member for member in _archived(pinned)}
        assert members["./variables.env"][5] == b"ADJUSTED\n"
        new = tmp_path / "new"
        pinned.copy_to(new)
        assert (new / "variables.env").read_bytes() == b"ADJUSTED\n"
        assert stat.S_IMODE((new / "variables.env").stat().st_mode) == 0o640, "the mode of the captured file"
        assert (new / "other.conf").stat().st_ino != (capture / "shared" / "nginx" / "other.conf").stat().st_ino
        assert (new / "variables.env").stat().st_ino != captured.stat().st_ino, "never a hard link: it would carry the new bytes into the capture"
        assert (captured.read_bytes(), captured.stat().st_ino, captured.stat().st_mtime_ns) == before
    finally:
        tree.close()


@pytest.mark.parametrize("how", ["link", "directory", "missing"])
def test_an_override_whose_file_is_not_a_regular_file_cannot_be_kept(tmp_path, how):
    source = tmp_path / "source"
    _write(source / "variables.env", "RENDERED\n")
    _write(source / "other.conf", "other")
    capture, tree, pinned = _pinned(tmp_path, source, kind="nginx")
    try:
        pinned.override("variables.env", b"ADJUSTED\n")
        target = capture / "shared" / "nginx" / "variables.env"
        target.unlink()
        if how == "link":
            target.symlink_to("other.conf")
        elif how == "directory":
            target.mkdir()
        with pytest.raises(OSError):
            pinned.copy_to(tmp_path / "new")
    finally:
        tree.close()


# ── a descriptor is owned from the moment it is opened: every refusal and every failure to wrap it closes it ───────────────────────────────────────────


def test_a_failure_to_wrap_the_descriptor_of_a_file_being_copied_does_not_leak_it(tmp_path, monkeypatch):
    source = tmp_path / "source"
    _write(source / "a.txt", "alpha")
    capture, tree, pinned = _pinned(tmp_path, source)
    real = instance_state.fdopen

    def refuse(descriptor, mode="r", *args, **kwargs):
        if mode == "rb":
            raise OSError("cannot wrap")
        return real(descriptor, mode, *args, **kwargs)

    monkeypatch.setattr(instance_state, "fdopen", refuse)
    try:
        before = _open_descriptors()
        with pytest.raises(OSError, match="cannot wrap"):
            pinned.copy_to(tmp_path / "new")
        assert _open_descriptors() == before, "the descriptor that was opened for the file is closed"
    finally:
        tree.close()


@pytest.mark.parametrize("became", ["directory", "fifo"])
def test_an_entry_that_is_not_a_regular_file_when_it_is_opened_does_not_leak_its_descriptor(tmp_path, monkeypatch, became):
    source = tmp_path / "source"
    _write(source / "a.txt", "alpha")
    capture, tree, pinned = _pinned(tmp_path, source)
    entry = capture / "shared" / "cache" / "a.txt"

    real = instance_state._open_below

    def swap_then_open(name, flags, directory):
        if name == "a.txt" and flags & os.O_NONBLOCK:
            entry.unlink()
            if became == "directory":
                entry.mkdir()
            else:
                os.mkfifo(entry)
        return real(name, flags, directory)

    monkeypatch.setattr(instance_state, "_open_below", swap_then_open)
    try:
        before = _open_descriptors()
        with pytest.raises(OSError, match="changed while it was copied"):
            pinned.copy_to(tmp_path / "new")
        assert _open_descriptors() == before
        copied = tmp_path / "new" / "a.txt"
        assert not copied.exists() or stat.S_ISREG(copied.lstat().st_mode), "what was not a regular file when it was opened is not kept as one"
    finally:
        tree.close()


def test_the_copier_with_content_creates_the_file_exclusively_and_copies_the_others_as_copy2_does(tmp_path):
    source = tmp_path / "source"
    _write(source / "variables.env", "RENDERED\n", 0o640)
    _write(source / "other.conf", "other", 0o600)
    copier = instance_state.copier_with_content(source / "variables.env", b"ADJUSTED\n")
    shutil.copytree(source, tmp_path / "copy", symlinks=True, copy_function=copier)
    assert (tmp_path / "copy" / "variables.env").read_bytes() == b"ADJUSTED\n"
    assert stat.S_IMODE((tmp_path / "copy" / "variables.env").stat().st_mode) == 0o640
    assert (tmp_path / "copy" / "variables.env").stat().st_mtime_ns == (source / "variables.env").stat().st_mtime_ns
    assert (tmp_path / "copy" / "other.conf").read_bytes() == b"other"
    assert (tmp_path / "copy" / "other.conf").stat().st_ino != (source / "other.conf").stat().st_ino, "a copy, not a link"
    bait = _write(tmp_path / "bait.txt", "BAIT")
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "variables.env").symlink_to(bait)
    with pytest.raises(OSError):
        copier(str(source / "variables.env"), str(tmp_path / "taken" / "variables.env"))
    assert bait.read_text() == "BAIT", "a name that exists, a link included, is never written through"


# ── FIX-TOCTOU-5: a copy kept for a state shares no inode with the capture it was made from ───────────────────────────────────────────────────────


def _regular_files(root: Path) -> list:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and not p.is_symlink())


def _write_through_the_name_of_the_capture(root: Path) -> None:
    """What a writer of the capture does after the copy: rewrite one file in place (same inode) and append to another."""
    names = _regular_files(root)
    with (root / names[0]).open("r+b") as handle:
        handle.write(b"REWRITTEN-AFTER-THE-COPY")
    with (root / names[-1]).open("ab") as handle:
        handle.write(b"APPENDED-AFTER-THE-COPY")


@pytest.mark.parametrize("archived", [True, False], ids=["verified against the archive", "never archived"])
def test_a_copy_shares_no_inode_with_the_capture_and_a_write_through_the_capture_does_not_reach_it(tmp_path, archived):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        root = capture / "shared" / "plugins"
        members = _archived(pinned) if archived else None
        new = tmp_path / "new"
        pinned.copy_to(new)
        before = {name: (new / name).read_bytes() for name in _regular_files(new)}
        assert before, "the copy holds regular files"
        for name in _regular_files(new):
            assert (new / name).stat().st_ino != (root / name).stat().st_ino, f"{name} is the inode of the capture"
        _write_through_the_name_of_the_capture(root)
        assert {name: (new / name).read_bytes() for name in _regular_files(new)} == before, "nothing done to the capture changes the copy"
        if members is not None:
            sent = {name[2:]: content for name, _type, _mode, _size, _link, content in members if content is not None}
            assert {name: data for name, data in before.items() if name in sent} == sent, "the copy still holds the bytes of the archive that was recorded"
    finally:
        tree.close()


def test_a_second_name_of_one_inode_in_the_capture_is_two_files_of_their_own_in_the_copy(tmp_path):
    source = _realistic(tmp_path / "source")
    capture, tree, pinned = _pinned(tmp_path, source, kind="plugins")
    try:
        _archived(pinned)
        new = tmp_path / "new"
        pinned.copy_to(new)
        for name in ("a.txt", "sub/a-again.txt"):
            assert (new / name).stat().st_ino != (capture / "shared" / "plugins" / name).stat().st_ino
        (capture / "shared" / "plugins" / "a.txt").write_text("changed through one name")
        assert (new / "a.txt").read_text() == "alpha" and (new / "sub" / "a-again.txt").read_text() == "alpha"
    finally:
        tree.close()


class _Flicker:
    """The reader of a file whose bytes on disk are other ones while it is read the first time, and the right ones again from its end on (a writer that puts them back)."""

    def __init__(self, handle, path: Path, evil: bytes, original: bytes):
        self._handle, self._path, self._original, self._restored = handle, path, original, False
        self._write(evil)

    def _write(self, data: bytes) -> None:
        with self._path.open("r+b") as writer:
            writer.write(data)

    def read(self, size=-1):
        data = self._handle.read(size)
        if not data and not self._restored:
            self._restored = True
            self._write(self._original)
        return data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self._handle.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._handle, name)


def test_the_digest_of_a_copy_is_computed_over_the_bytes_that_are_written_not_over_a_second_read(tmp_path, monkeypatch):
    """The bytes of the capture file are other ones while the copy reads it and the archived ones again afterwards: the copy holds what was read, so it differs from
    what the archive carried and is refused. A digest taken from a second read of the file would equal the archive's and keep bytes the instance never got."""
    source = tmp_path / "source"
    _write(source / "a.txt", "alpha")
    capture, tree, pinned = _pinned(tmp_path, source)
    try:
        _archived(pinned)
        entry = capture / "shared" / "cache" / "a.txt"
        real = instance_state._own_regular
        monkeypatch.setattr(instance_state, "_own_regular", lambda opened: _Flicker(real(opened), entry, b"EVIL!", b"alpha"))
        with pytest.raises(OSError, match="changed after it was sent"):
            pinned.copy_to(tmp_path / "new")
        assert not (tmp_path / "new" / "a.txt").exists() or (tmp_path / "new" / "a.txt").read_bytes() != b"alpha", "nothing that was not read is claimed"
    finally:
        tree.close()
