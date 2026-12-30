"""The archive a restore sends is built through descriptors that were opened with `O_NOFOLLOW`, and for an untouched state it equals today's.

`instance_state.StateTree` opens a recovery state once (every name below the trusted parent with `O_DIRECTORY | O_NOFOLLOW`) and `PinnedDirectory.archive`
walks it by descriptor. These tests pin three things: the archive of an untouched state is member for member, attribute for attribute and byte for byte what
`tf.add(realpath(path), arcname=".")` built (the construction `ApiCaller.send_files` used for every restore); nothing outside the opened tree is read and no
link is followed, whatever happens to a path after the open; and a link or a non-regular file met during the walk is refused and named.
"""

import os
import shutil
import socket
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

import pytest

import instance_state
from ApiCaller import ApiCaller
from instance_state import PinnedDirectory, StateTree

ATTRIBUTES = ("name", "type", "mode", "uid", "gid", "uname", "gname", "size", "linkname", "mtime")


def _members(buffer: BytesIO):
    buffer.seek(0)
    with tarfile.open(fileobj=buffer, mode="r:gz") as archive:
        return [(tuple(getattr(m, a) for a in ATTRIBUTES), archive.extractfile(m).read() if m.isfile() else None) for m in archive.getmembers()]


def old_construction(path: Path):
    """What `send_files` built before: the tree under the resolved path, nested links kept as links."""
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        tf.add(os.path.realpath(path), arcname=".")
    return _members(buffer)


def new_construction(pinned: PinnedDirectory):
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        pinned.archive(tf)
    return _members(buffer)


def _realistic_state(root: Path) -> Path:
    """A legacy state: kinds hard-linked from a capture, certificate links, modes, an empty directory, odd names."""
    capture = root / "capture"
    for relative, mode, text in (
        ("cache/letsencrypt/etc/archive/example.org/fullchain1.pem", 0o640, "CERT"),
        ("cache/letsencrypt/etc/archive/example.org/privkey1.pem", 0o600, "KEY"),
        ("cache/blacklist/ip.list", 0o644, "1.2.3.4\n"),
        ("cache/jobs/.key", 0o600, "k"),
        ("cache/ünï côdé/fïle.txt", 0o644, "unicode"),
        ("cache/with space/a b.txt", 0o644, "space"),
        ("custom_configs/http/mine.conf", 0o644, "custom"),
        ("plugins/plug/plugin.json", 0o644, "{}"),
        ("plugins/plug/run.sh", 0o755, "#!/bin/sh\n"),
        ("pro_plugins/pro/plugin.json", 0o644, "{}"),
        ("nginx/variables.env", 0o600, "A=1\nAPI_TOKEN=old\n"),
        ("nginx/conf.d/default.conf", 0o644, "server {}"),
    ):
        path = capture / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
    (capture / "cache" / "empty").mkdir()
    (capture / "cache" / "empty").chmod(0o750)
    live = capture / "cache" / "letsencrypt" / "etc" / "live" / "example.org"
    live.mkdir(parents=True)
    (live / "fullchain.pem").symlink_to("../../archive/example.org/fullchain1.pem")
    (live / "privkey.pem").symlink_to("../../archive/example.org/privkey1.pem")
    (capture / "cache" / "dangling").symlink_to("not-there")
    os.mkfifo(capture / "cache" / "pipe")
    os.link(capture / "cache" / "blacklist" / "ip.list", capture / "cache" / "blacklist" / "ip.copy")  # two names, one inode, inside one kind
    state = root / "instances" / "bw-1"
    state.parent.mkdir(parents=True)
    state.mkdir()
    for kind in ("cache", "custom_configs", "plugins", "pro_plugins", "nginx"):
        # What the old capture promotion did: every file a hard link of the captured one (so the state holds nlink > 1 files).
        shutil.copytree(capture / kind, state / kind, symlinks=True, copy_function=os.link)
    generation = "c" * 32
    (state / "MANIFEST.json").write_text(
        '{"kinds": ["nginx", "cache", "custom_configs", "plugins", "pro_plugins"], "not_held": [], "identity": "bw-1|2026", "generation": "%s"}' % generation
    )
    instance_state._write_record(state.with_name("bw-1.gen"), generation)  # the eligibility record that makes the state one for a reader
    return state


@pytest.fixture
def state(tmp_path):
    return _realistic_state(tmp_path / "accepted")


def _open(path: Path) -> StateTree:
    tree = StateTree.open(path)
    assert tree is not None
    return tree


def test_archive_resolves_each_owner_once_per_walk(state, monkeypatch):
    directory = state / "nginx"
    for i in range(12):
        (directory / f"part-{i}.conf").write_text("data")
    expected = old_construction(directory)
    seen = []
    user, group = instance_state.pwd.getpwuid, instance_state.grp.getgrgid
    monkeypatch.setattr(instance_state.pwd, "getpwuid", lambda uid: seen.append(("user", uid)) or user(uid))
    monkeypatch.setattr(instance_state.grp, "getgrgid", lambda gid: seen.append(("group", gid)) or group(gid))
    tree = _open(state)
    try:
        for _ in range(2):
            seen.clear()
            assert new_construction(tree.kind("nginx")) == expected
            assert len(seen) == len(set(seen)) == 2
    finally:
        tree.close()


# ── an untouched state: today's archive, member for member ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["nginx", "cache", "custom_configs", "plugins", "pro_plugins"])
def test_the_archive_of_an_untouched_kind_equals_the_old_construction(state, kind):
    tree = _open(state)
    try:
        pinned = tree.kind(kind)
        assert pinned is not None
        assert new_construction(pinned) == old_construction(state / kind)
        assert not tree.refused
    finally:
        tree.close()


def test_the_cache_holds_what_makes_the_comparison_meaningful(state):
    """The realistic state is only a proof if it carries the cases: hard links, links that stay inside, an empty directory, unicode, modes."""
    members = {attrs[0]: attrs for attrs, _ in old_construction(state / "cache")}
    assert members["./letsencrypt/etc/live/example.org/fullchain.pem"][1] == tarfile.SYMTYPE
    assert members["./empty"][1] == tarfile.DIRTYPE and members["./empty"][2] == 0o750
    assert any(a[1] == tarfile.LNKTYPE for a in members.values()), "a hard link inside one kind is archived as a hard link member"
    assert "./ünï côdé/fïle.txt" in members
    assert members["./letsencrypt/etc/archive/example.org/privkey1.pem"][2] == 0o600


def test_the_configuration_with_a_rewritten_variables_file_equals_the_old_construction(state, tmp_path):
    """The old restore copied the tree, rewrote `variables.env` with the instance token and archived the copy; the new one overrides that one member."""
    token = b"A=1\nAPI_TOKEN=token-bw-1\n"
    copy = tmp_path / "copy"
    shutil.copytree(state / "nginx", copy, symlinks=True)
    (copy / "variables.env").write_bytes(token)  # `_write_atomic` keeps the mode of the file it replaces
    tree = _open(state)
    try:
        new = new_construction(tree.kind("nginx").with_override("variables.env", token))
    finally:
        tree.close()
    old = old_construction(copy)
    assert [(a[0][0], a[0][1], a[0][2], a[0][7], a[0][8], a[1]) for a in new] == [(a[0][0], a[0][1], a[0][2], a[0][7], a[0][8], a[1]) for a in old]
    assert dict((a[0][0], a[1]) for a in new)["./variables.env"] == token


def test_the_override_is_a_regular_file_even_when_the_original_shares_an_inode_with_an_earlier_name(state):
    """`tf.add` would archive a second name of one inode as a hard link; the member that carries the instance's token must stay a file with its own bytes."""
    os.unlink(state / "nginx" / "variables.env")
    os.link(state / "nginx" / "conf.d" / "default.conf", state / "nginx" / "conf.d" / "a-first")
    os.link(state / "nginx" / "conf.d" / "default.conf", state / "nginx" / "variables.env")
    tree = _open(state)
    try:
        members = new_construction(tree.kind("nginx").with_override("variables.env", b"X=1\n"))
    finally:
        tree.close()
    by_name = {attrs[0]: (attrs, content) for attrs, content in members}
    assert by_name["./variables.env"][0][1] == tarfile.REGTYPE
    assert by_name["./variables.env"][1] == b"X=1\n"


def test_a_later_name_of_the_inode_of_the_override_keeps_its_own_bytes(state):
    """The twin sorts after `variables.env`: it must not become a hard link member to the file whose bytes were replaced by the instance's token."""
    os.unlink(state / "nginx" / "variables.env")
    (state / "nginx" / "variables.env").write_text("A=1\n")
    os.link(state / "nginx" / "variables.env", state / "nginx" / "z-twin")
    tree = _open(state)
    try:
        members = new_construction(tree.kind("nginx").with_override("variables.env", b"X=1\n"))
    finally:
        tree.close()
    by_name = {attrs[0]: (attrs, content) for attrs, content in members}
    assert by_name["./variables.env"][1] == b"X=1\n"
    assert by_name["./z-twin"][0][1] == tarfile.REGTYPE
    assert by_name["./z-twin"][1] == b"A=1\n", "the twin keeps its own bytes"


def test_send_files_builds_the_same_archive_through_the_pinned_tree(state):
    seen = {}

    class Wire(ApiCaller):
        def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
            seen[url] = BytesIO(files["archive.tar.gz"].read())
            return True, {}

    tree = _open(state)
    try:
        pinned = tree.kind("cache")
        # `path` is only a label once an archive is given: nothing resolves it.
        assert Wire().send_files("/does/not/exist", "/cache", archive=pinned.archive) is True
    finally:
        tree.close()
    assert _members(seen["/cache"]) == old_construction(state / "cache")


def test_send_files_without_an_archive_resolves_its_path_as_before(state):
    seen = {}

    class Wire(ApiCaller):
        def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
            seen[url] = BytesIO(files["archive.tar.gz"].read())
            return True, {}

    assert Wire().send_files(str(state / "cache"), "/cache") is True
    assert _members(seen["/cache"]) == old_construction(state / "cache")


# ── nothing outside the opened tree is read, whatever happens to a path afterwards ───────────────────────────────────


def test_a_kind_moved_away_and_replaced_after_the_open_is_still_archived_from_what_was_opened(state, tmp_path):
    expected = old_construction(state / "cache")
    tree = _open(state)
    try:
        pinned = tree.kind("cache")
        bait = tmp_path / "bait"
        bait.mkdir()
        (bait / "secret.txt").write_text("BAIT")
        (state / "cache").rename(state / "cache.aside")
        (state / "cache").symlink_to(bait)
        assert new_construction(pinned) == expected
    finally:
        tree.close()


def test_a_state_directory_replaced_after_the_open_is_still_archived_from_what_was_opened(state, tmp_path):
    expected = old_construction(state / "cache")
    tree = _open(state)
    try:
        pinned = tree.kind("cache")
        state.rename(state.with_name("bw-1.aside"))
        state.symlink_to(tmp_path)
        assert new_construction(pinned) == expected
    finally:
        tree.close()


def test_a_closed_tree_cannot_be_archived(state):
    tree = _open(state)
    pinned = tree.kind("cache")
    tree.close()
    with pytest.raises((OSError, ValueError)):
        new_construction(pinned)
    tree.close()  # twice is fine


# ── opening: never through a link, at any level below the trusted parent ─────────────────────────────────────────────


def test_a_state_directory_that_is_a_link_does_not_open(state, tmp_path):
    other = tmp_path / "other"
    state.rename(other)
    state.symlink_to(other)
    assert StateTree.open(state) is None


def test_a_state_directory_that_is_missing_or_a_file_does_not_open(tmp_path):
    assert StateTree.open(tmp_path / "accepted" / "instances" / "nope") is None
    file = tmp_path / "accepted" / "instances" / "file"
    file.parent.mkdir(parents=True)
    file.write_text("x")
    assert StateTree.open(file) is None


def test_the_directory_that_holds_the_states_is_not_followed_when_it_is_a_link(state, tmp_path):
    instances = state.parent
    instances.rename(instances.with_name("instances.aside"))
    instances.symlink_to(tmp_path)
    (tmp_path / "bw-1").mkdir(exist_ok=True)
    assert StateTree.open(state) is None


def test_the_state_root_that_is_a_link_does_not_open(state, tmp_path):
    root = state.parent.parent
    root.rename(root.with_name("accepted.aside"))
    root.symlink_to(tmp_path / "accepted.aside")
    assert StateTree.open(state) is None


def test_the_parent_of_the_root_may_be_a_link_the_images_set_up(state, tmp_path):
    """`/var/lib/bunkerweb` is a link to `/data/lib` in the images: that indirection is trusted, only the root and what is below it are not."""
    root = state.parent.parent
    real = tmp_path / "data-lib"
    real.mkdir()
    root.rename(real / "accepted")
    link = tmp_path / "var-lib"
    link.symlink_to(real)
    assert StateTree.open(link / "accepted" / "instances" / "bw-1") is not None


def test_a_kind_that_is_a_link_or_missing_or_a_file_is_not_a_kind(state, tmp_path):
    (state / "cache").rename(state / "cache.aside")
    (state / "cache").symlink_to(state / "cache.aside")
    (state / "plugins").rename(state / "plugins.aside")
    (state / "pro_plugins").rename(state / "pro_plugins.aside")
    (state / "pro_plugins").write_text("a file")
    tree = _open(state)
    try:
        assert tree.kind("cache") is None
        assert tree.kind("plugins") is None
        assert tree.kind("pro_plugins") is None
        assert tree.kind("custom_configs") is not None
    finally:
        tree.close()


# ── the walk: a link or a non-regular file is never followed, never sent, always named ───────────────────────────────


def _archive_names(pinned):
    return [attrs[0] for attrs, _ in new_construction(pinned)]


@pytest.mark.parametrize(
    "target",
    ["/etc", "../../x", "../cache.aside", "a/../../b", "sub/../.."],
    ids=["absolute", "climbs", "sibling", "after-segment", "to-the-parent"],
)
def test_a_link_that_leaves_its_kind_is_refused(state, target):
    (state / "cache" / "evil").symlink_to(target)
    tree = _open(state)
    try:
        names = _archive_names(tree.kind("cache"))
        assert "./evil" not in names
        assert tree.refused == ["cache/evil"]
    finally:
        tree.close()


def test_a_link_to_a_directory_is_never_descended(state, tmp_path):
    bait = tmp_path / "bait"
    bait.mkdir()
    (bait / "secret.txt").write_text("BAIT")
    (state / "cache" / "evil").symlink_to(bait)
    tree = _open(state)
    try:
        names = _archive_names(tree.kind("cache"))
        assert not any(name.startswith("./evil") for name in names)
        assert tree.refused == ["cache/evil"]
    finally:
        tree.close()


def _plant_socket(destination: Path):
    """A unix socket file at `destination`: bound under a short name (the address limit is ~100 bytes) and renamed into place. Returns the listener to close."""
    scratch = Path(tempfile.mkdtemp(prefix="bws"))
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(scratch / "s"))
    os.rename(scratch / "s", destination)
    scratch.rmdir()
    return listener


def test_a_fifo_is_carried_as_the_member_it_always_was_and_a_socket_is_refused_and_neither_is_opened(state):
    listener = _plant_socket(state / "cache" / "sock")
    try:
        tree = _open(state)
        try:
            members = dict((attrs[0], attrs) for attrs, _ in new_construction(tree.kind("cache")))
            assert members["./pipe"][1] == tarfile.FIFOTYPE
            assert "./sock" not in members
            assert tree.refused == ["cache/sock"]
            old = dict((attrs[0], attrs) for attrs, _ in old_construction(state / "cache"))
            assert old["./pipe"] == members["./pipe"], "the FIFO member is what tarfile builds"
        finally:
            tree.close()
    finally:
        listener.close()


def test_the_configuration_is_all_or_nothing_and_never_opens_a_fifo(state):
    os.mkfifo(state / "nginx" / "planted.fifo")
    tree = _open(state)
    try:
        with pytest.raises(OSError, match="planted.fifo"):
            new_construction(tree.kind("nginx"))
        assert tree.refused == ["nginx/planted.fifo"]
    finally:
        tree.close()


def test_a_link_that_leaves_the_configuration_makes_it_all_or_nothing(state):
    (state / "nginx" / "evil").symlink_to("/etc")
    tree = _open(state)
    try:
        with pytest.raises(OSError, match="evil"):
            new_construction(tree.kind("nginx"))
    finally:
        tree.close()


def test_a_relative_link_inside_its_kind_is_kept_as_a_link_and_not_refused(state):
    tree = _open(state)
    try:
        names = _archive_names(tree.kind("cache"))
        assert "./letsencrypt/etc/live/example.org/fullchain.pem" in names
        assert "./dangling" in names
        assert not tree.refused
    finally:
        tree.close()


def test_an_entry_replaced_by_a_link_between_the_listing_and_the_open_is_refused(state, tmp_path, monkeypatch):
    """The walk lists a directory, then opens each name with `O_NOFOLLOW`: a name that became a link in between is refused, not followed."""
    bait = tmp_path / "bait"
    bait.mkdir()
    (bait / "secret.txt").write_text("BAIT")
    real_stat = os.stat
    swapped = []

    def stat_then_swap(path, *args, **kwargs):
        result = real_stat(path, *args, **kwargs)
        if path == "ip.list" and not swapped and kwargs.get("dir_fd") is not None:
            swapped.append(True)
            os.unlink("ip.list", dir_fd=kwargs["dir_fd"])
            os.symlink(str(bait / "secret.txt"), "ip.list", dir_fd=kwargs["dir_fd"])
        return result

    monkeypatch.setattr(instance_state.os, "stat", stat_then_swap)
    tree = _open(state)
    try:
        members = new_construction(tree.kind("cache"))
    finally:
        tree.close()
    assert swapped
    assert b"BAIT" not in b"".join(content or b"" for _attrs, content in members)
    assert "cache/blacklist/ip.list" in tree.refused


def test_the_descriptors_of_a_walk_are_closed(state):
    before = len(os.listdir("/proc/self/fd"))
    tree = _open(state)
    tree.kind("cache")
    new_construction(tree.kind("nginx"))
    tree.close()
    assert len(os.listdir("/proc/self/fd")) == before


# ── the manifest and the listing are read through the descriptor too ─────────────────────────────────────────────────


def test_the_manifest_is_read_through_the_opened_directory(state, tmp_path):
    tree = _open(state)
    try:
        manifest = instance_state.read_manifest(tree.directory)
        assert manifest["identity"] == "bw-1|2026"
        state.rename(state.with_name("bw-1.aside"))
        state.mkdir()
        (state / "MANIFEST.json").write_text('{"identity": "someone-else|1"}')
        assert instance_state.read_manifest(tree.directory)["identity"] == "bw-1|2026"
    finally:
        tree.close()


def test_the_unlisted_entries_are_read_through_the_opened_directory(state):
    instance = {"hostname": "bw-1", "creation_date": "2026"}
    manifest = instance_state.open_state(state, instance, pin=True)
    assert manifest is not None
    try:
        (state / "planted").mkdir()
        state.rename(state.with_name("bw-1.aside"))
        state.mkdir()
        (state / "other-instance-only").mkdir()
        assert instance_state.unlisted_entries(state, manifest) == ["planted"]
    finally:
        manifest.tree.close()


def test_a_pinned_open_of_a_foreign_or_invalid_state_is_refused_and_closes_its_descriptors(state):
    before = len(os.listdir("/proc/self/fd"))
    assert instance_state.open_state(state, {"hostname": "bw-2", "creation_date": "2026"}, pin=True) is None
    (state / "MANIFEST.json").write_text('{"kinds": ["nginx"], "not_held": null, "identity": "bw-1|2026"}')
    assert instance_state.open_state(state, {"hostname": "bw-1", "creation_date": "2026"}, pin=True) is None
    assert len(os.listdir("/proc/self/fd")) == before


def test_open_state_without_pin_still_returns_a_plain_manifest(state):
    manifest = instance_state.open_state(state, {"hostname": "bw-1", "creation_date": "2026"})
    assert type(manifest) is dict
    assert not hasattr(manifest, "tree")


# ── FIX-TOCTOU-2 item 1: every override that was asked for is emitted exactly once, as a regular file with the override's bytes ─────────────────────────────


def _archive_bytes(pinned: PinnedDirectory) -> bytes:
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        pinned.archive(tf)
    return buffer.getvalue()


def test_an_override_that_is_present_and_regular_is_emitted_once_with_its_bytes(state):
    tree = _open(state)
    try:
        data = _archive_bytes(tree.kind("nginx").with_override("variables.env", b"X=1\n"))
    finally:
        tree.close()
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        named = [m for m in archive.getmembers() if m.name == "./variables.env"]
        assert len(named) == 1 and named[0].isreg()
        assert archive.extractfile(named[0]).read() == b"X=1\n"


def _replace_variables_file(state: Path, how: str) -> None:
    target = state / "nginx" / "variables.env"
    target.unlink()
    if how == "relative-link-inside":
        target.symlink_to("conf.d/default.conf")
    elif how == "directory":
        target.mkdir()
    elif how == "fifo":
        os.mkfifo(target)


@pytest.mark.parametrize("how", ["missing", "relative-link-inside", "directory", "fifo"])
def test_an_override_that_is_not_a_regular_file_by_the_time_of_the_archive_fails_the_archive(state, how):
    """The restore read `variables.env` through the open directory, then the entry was removed or swapped before the walk: a configuration without the
    instance's own credentials must never be archived (the old walk finished silently, or archived the link or the directory as it was)."""
    tree = _open(state)
    try:
        pinned = tree.kind("nginx").with_override("variables.env", b"X=1\n")
        _replace_variables_file(state, how)
        with pytest.raises(OSError, match="variables.env"):
            _archive_bytes(pinned)
    finally:
        tree.close()


def test_an_override_emitted_twice_fails_the_archive(state, monkeypatch):
    real = instance_state._add_file

    def twice(tf, directory, name, arcname, relative, refuse, overrides):
        real(tf, directory, name, arcname, relative, refuse, overrides)
        if relative in overrides:
            real(tf, directory, name, arcname, relative, refuse, overrides)

    monkeypatch.setattr(instance_state, "_add_file", twice)
    tree = _open(state)
    try:
        with pytest.raises(OSError, match="variables.env"):
            _archive_bytes(tree.kind("nginx").with_override("variables.env", b"X=1\n"))
    finally:
        tree.close()


# ── item 2: a link is archived only when following it, through the members that are archived, stays inside its kind ───────────────────────────────────────


def _assert_extracted_links_stay_inside(data: bytes, tmp_path: Path) -> None:
    """Unpack the archive as an instance would and resolve every link there: none may resolve outside the extraction root."""
    root = tmp_path / "extracted"
    root.mkdir()
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        archive.extractall(root, filter="tar")
        links = [m.name for m in archive.getmembers() if m.issym()]
    real_root = os.path.realpath(root)
    for name in links:
        resolved = os.path.realpath(root / name)
        assert os.path.commonpath([resolved, real_root]) == real_root, f"{name} resolves to {resolved}, outside {real_root}"


def _links_of(state: Path, tmp_path: Path, kind: str = "cache"):
    """The names archived and the names refused for `kind`, after unpacking the archive and checking every link of it."""
    tree = _open(state)
    try:
        data = _archive_bytes(tree.kind(kind))
        refused = list(tree.refused)
    finally:
        tree.close()
    _assert_extracted_links_stay_inside(data, tmp_path)
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        return {m.name: m.linkname for m in archive.getmembers() if m.issym()}, refused


def test_a_link_that_escapes_through_a_second_link_is_refused(state, tmp_path):
    """`dir/b -> ..` stays inside (it is the root of the kind); `a -> dir/b/../x` reads inside as text, and on the instance climbs out through `b`."""
    (state / "cache" / "dir").mkdir()
    (state / "cache" / "dir" / "b").symlink_to("..")
    (state / "cache" / "a").symlink_to("dir/b/../x")
    links, refused = _links_of(state, tmp_path)
    assert "./a" not in links
    assert links["./dir/b"] == ".."
    assert refused == ["cache/a"]


def test_a_chain_of_three_links_that_ends_outside_is_refused_whole(state, tmp_path):
    (state / "cache" / "dir").mkdir()
    (state / "cache" / "dir" / "l3").symlink_to("..")
    (state / "cache" / "l2").symlink_to("dir/l3/../..")
    (state / "cache" / "l1").symlink_to("l2")
    links, refused = _links_of(state, tmp_path)
    assert "./l1" not in links and "./l2" not in links
    assert links["./dir/l3"] == ".."
    assert sorted(refused) == ["cache/l1", "cache/l2"]


def test_a_cycle_of_two_links_is_refused(state, tmp_path):
    (state / "cache" / "c1").symlink_to("c2")
    (state / "cache" / "c2").symlink_to("c1")
    links, refused = _links_of(state, tmp_path)
    assert "./c1" not in links and "./c2" not in links
    assert refused == ["cache/c1", "cache/c2"]


def test_a_link_to_itself_is_refused(state, tmp_path):
    (state / "cache" / "me").symlink_to("me")
    links, refused = _links_of(state, tmp_path)
    assert "./me" not in links and refused == ["cache/me"]


def test_a_link_whose_path_passes_through_a_refused_link_is_refused_and_is_not_a_stepping_stone(state, tmp_path):
    (state / "cache" / "evil").symlink_to("/etc")
    (state / "cache" / "via").symlink_to("evil/passwd")
    (state / "cache" / "dir").mkdir()
    (state / "cache" / "dir" / "up").symlink_to("../evil/../..")
    links, refused = _links_of(state, tmp_path)
    assert "./evil" not in links and "./via" not in links and "./dir/up" not in links
    assert sorted(refused) == ["cache/dir/up", "cache/evil", "cache/via"]


def test_a_chain_longer_than_the_bound_is_refused_and_a_short_one_is_not(state, tmp_path):
    (state / "cache" / "end.txt").write_text("end")
    for number in range(50):
        (state / "cache" / f"h{number:02d}").symlink_to(f"h{number + 1:02d}" if number < 49 else "end.txt")
    links, refused = _links_of(state, tmp_path)
    assert "./h00" not in links, "fifty hops is beyond what a kernel follows"
    assert "./h49" in links and "./h40" in links
    assert "cache/h00" in refused


def test_a_two_hop_chain_that_stays_inside_is_archived(state, tmp_path):
    (state / "cache" / "dir").mkdir()
    (state / "cache" / "dir" / "target.txt").write_text("t")
    (state / "cache" / "y").symlink_to("dir/target.txt")
    (state / "cache" / "x").symlink_to("y")
    (state / "cache" / "dir" / "back").symlink_to("../x")
    links, refused = _links_of(state, tmp_path)
    assert links["./x"] == "y" and links["./y"] == "dir/target.txt" and links["./dir/back"] == "../x"
    assert not refused


def test_a_dangling_link_that_stays_inside_is_archived_as_it_always_was(state, tmp_path):
    (state / "cache" / "gone").symlink_to("missing/deeper/../file")
    (state / "cache" / "gone2").symlink_to("gone")
    links, refused = _links_of(state, tmp_path)
    assert links["./gone"] == "missing/deeper/../file" and links["./gone2"] == "gone"
    assert not refused


def test_a_dangling_link_that_climbs_out_after_a_missing_part_is_refused(state, tmp_path):
    (state / "cache" / "gone").symlink_to("missing/../../outside")
    links, refused = _links_of(state, tmp_path)
    assert "./gone" not in links and refused == ["cache/gone"]


def test_the_lets_encrypt_layout_is_archived_and_resolves_inside_the_extraction_root(state, tmp_path):
    links, refused = _links_of(state, tmp_path)
    assert links["./letsencrypt/etc/live/example.org/fullchain.pem"] == "../../archive/example.org/fullchain1.pem"
    assert not refused


def test_a_link_does_not_climb_out_through_a_directory_that_was_refused(state, tmp_path, monkeypatch):
    """`d` is listed as a directory and is a link to elsewhere when it is opened: refused, it holds no member that a link could pass through."""
    (state / "cache" / "d").mkdir()
    (state / "cache" / "a").symlink_to("d/../../x")
    (state / "cache" / "b").symlink_to("d/x")
    outside = tmp_path / "outside"
    outside.mkdir()
    real_stat = os.stat

    def stat_then_swap(path, *args, **kwargs):
        result = real_stat(path, *args, **kwargs)
        if path == "d" and kwargs.get("dir_fd") is not None and not os.path.islink(state / "cache" / "d"):
            os.rmdir("d", dir_fd=kwargs["dir_fd"])
            os.symlink(str(outside), "d", dir_fd=kwargs["dir_fd"])
        return result

    monkeypatch.setattr(instance_state.os, "stat", stat_then_swap)
    links, refused = _links_of(state, tmp_path)
    assert "./a" not in links, "a path that climbs out after the missing directory is not archived"
    assert links["./b"] == "d/x", "a path that stays inside lexically after the missing directory is kept, as it always was"
    assert "cache/d" in refused


# ── item 3: no descriptor stays open on a rejection or a wrapping failure ────────────────────────────────────────────────────────────────────────────────


def _walk_one_name(state: Path, name: str) -> None:
    """What the walk does for a regular file it listed, aimed at `name` of the cache: the entry is whatever it has become by the time it is opened."""
    directory = os.open(state / "cache", os.O_RDONLY | os.O_DIRECTORY)
    try:
        with tarfile.open(fileobj=BytesIO(), mode="w") as tf:
            instance_state._add_file(tf, directory, name, f"./{name}", name, lambda relative: None, {})
    finally:
        os.close(directory)


@pytest.mark.parametrize("make", ["directory", "fifo", "socket"])
def test_an_entry_that_is_not_a_regular_file_when_it_is_opened_leaves_no_descriptor_open(state, make):
    target = state / "cache" / "swapped"
    listener = None
    if make == "directory":
        target.mkdir()
    elif make == "fifo":
        os.mkfifo(target)
    else:
        listener = _plant_socket(target)
    before = len(os.listdir("/proc/self/fd"))
    try:
        _walk_one_name(state, "swapped")
        assert len(os.listdir("/proc/self/fd")) == before
    finally:
        if listener is not None:
            listener.close()


def test_a_failure_to_wrap_the_descriptor_leaves_no_descriptor_open(state, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("cannot wrap")

    (state / "cache" / "plain.txt").write_text("plain")
    monkeypatch.setattr(instance_state, "fdopen", broken)
    before = len(os.listdir("/proc/self/fd"))
    with pytest.raises(OSError, match="cannot wrap"):
        _walk_one_name(state, "plain.txt")
    assert len(os.listdir("/proc/self/fd")) == before


# ── an entry that changes between the decision on the links and the walk is refused, never archived ───────────────────────────────────────────────────────


def _after_the_scan(monkeypatch, hook):
    """Run `hook` once, right after the walk listed the tree and judged its links, and before the first member is written."""
    real = instance_state._refused_links

    def judged(entries):
        result = real(entries)
        hook()
        return result

    monkeypatch.setattr(instance_state, "_refused_links", judged)


def _archive_after_the_scan(state, monkeypatch, hook, kind="cache"):
    """Archive `kind` with `hook` run between the decision on the links and the walk; returns the error the archive ended with, or None."""
    _after_the_scan(monkeypatch, hook)
    tree = _open(state)
    try:
        _archive_bytes(tree.kind(kind))
    except OSError as exc:
        return exc
    finally:
        tree.close()
    return None


def test_a_link_whose_target_changed_after_the_decision_fails_the_archive(state, monkeypatch):
    (state / "cache" / "ok").symlink_to("blacklist/ip.list")

    def swap():
        (state / "cache" / "ok").unlink()
        (state / "cache" / "ok").symlink_to("blacklist/../../outside")

    error = _archive_after_the_scan(state, monkeypatch, swap)
    assert error is not None and "changed while it was read" in str(error)


def test_a_link_replaced_by_a_directory_after_the_decision_fails_the_archive(state, monkeypatch):
    """`a -> b/../../x` reads inside while `b -> sub/deep` is followed; `b` turned into a directory takes the ground from `a`, which was already written."""
    (state / "cache" / "sub" / "deep").mkdir(parents=True)
    (state / "cache" / "b").symlink_to("sub/deep")
    (state / "cache" / "a").symlink_to("b/../../x")

    def swap():
        (state / "cache" / "b").unlink()
        (state / "cache" / "b").mkdir()

    error = _archive_after_the_scan(state, monkeypatch, swap)
    assert error is not None and "changed while it was read" in str(error)


def test_a_directory_that_holds_a_link_removed_after_the_decision_fails_the_archive(state, monkeypatch):
    (state / "cache" / "d").mkdir()
    (state / "cache" / "d" / "l").symlink_to("../blacklist/ip.list")
    error = _archive_after_the_scan(state, monkeypatch, lambda: shutil.rmtree(state / "cache" / "d"))
    assert error is not None and "changed while it was read" in str(error)


def test_a_link_that_is_new_after_the_decision_is_not_archived_and_is_not_an_error(state, monkeypatch):
    error = _archive_after_the_scan(state, monkeypatch, lambda: (state / "cache" / "late").symlink_to("/etc"))
    assert error is None


def test_an_entry_that_vanished_after_the_scan_is_refused_and_the_rest_is_archived(state, monkeypatch):
    _after_the_scan(monkeypatch, lambda: os.unlink(state / "cache" / "jobs" / ".key"))
    tree = _open(state)
    try:
        names = _archive_names(tree.kind("cache"))
        assert "./jobs/.key" not in names and "./blacklist/ip.list" in names
        assert tree.refused == ["cache/jobs/.key"]
    finally:
        tree.close()


def test_an_entry_that_is_new_after_the_scan_is_not_archived(state, monkeypatch):
    _after_the_scan(monkeypatch, lambda: (state / "cache" / "late.txt").write_text("late"))
    tree = _open(state)
    try:
        assert "./late.txt" not in _archive_names(tree.kind("cache"))
    finally:
        tree.close()
