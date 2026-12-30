"""A full push sends what its CAPTURE held when the capture was complete, not what its paths name by the time the bytes are read.

`_push_captured` copies the cache, the configuration and the three small kinds into a `.capture-*` directory under the state root and sent that copy by path:
`ApiCaller.send_files` archived `realpath(path)`, so a kind of the capture (or the capture itself) replaced by a link between the copy and the send was
followed and its target uploaded to every instance (the capture-side half of the defect `test_state_pinned_on_send.py` closes for a restore). The capture is now
opened ONCE, with `O_NOFOLLOW`, as soon as the copies are done, and every kind is archived through the descriptors that were opened. The swap is made here by a
hook that runs when `send_files` is entered, that is after the capture is complete and before the archive of that send is built; the archives are built by the real
`ApiCaller.send_files`, link targets included, so nothing depends on timing. What is promoted to the recovery state afterwards is the same content.
"""

import os
import shutil
import tarfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

import instance_state
from test_snapshot_all_kinds import _instance, _live, _load, _rendered, _write
from test_state_pinned_on_send import BAIT_NAME, reference
from test_state_read_validation import VICTIM, Archives, _errors, _warnings, everything_sent

KINDS = ("cache", "custom_configs", "plugins", "pro_plugins")
ENDPOINTS = {"cache": "/cache", "custom_configs": "/custom_configs", "plugins": "/plugins", "pro_plugins": "/pro_plugins", "nginx": "/confs"}


class Hooked(Archives):
    """The real `send_files`, preceded by whatever the test queued for that endpoint: the swap lands after the capture is complete, before the archive is built."""

    def __init__(self, sent, instances, hooks):
        super().__init__(sent, instances)
        self.hooks = hooks

    def send_files(self, path, endpoint, **kwargs):
        for hook in self.hooks.pop(endpoint, []):
            hook()
        return super().send_files(path, endpoint, **kwargs)


def _aside_and_link(path: Path, target: Path) -> None:
    path.rename(path.with_name(path.name + ".aside"))
    path.symlink_to(target)


def _bait_capture(root: Path) -> Path:
    """A capture-shaped directory in which every file says VICTIM and every kind holds a bait name."""
    for kind in KINDS:
        _write(root / "shared" / kind, "secret.txt", VICTIM)
        _write(root / "shared" / kind, BAIT_NAME, VICTIM)
    _write(root / "nginx" / instance_state.instance_key("bw-1"), "variables.env", VICTIM)
    _write(root / "nginx" / instance_state.instance_key("bw-1"), BAIT_NAME, VICTIM)
    return root


def _replace_atomically(path, data: bytes) -> None:
    """What `_write_atomic` does to its target: the bytes go to a temporary beside it and are renamed over the name, so a link at the name is replaced by a regular file."""
    path = Path(path)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


@pytest.fixture
def pushing(tmp_path):
    push = _load(tmp_path)
    push._write_atomic = _replace_atomically
    instance = _instance("bw-1")
    _live(push, "x")
    _write(push.CACHE_PATH / "sub", "inner.txt", "cache-inner")
    _write(push.EXTERNAL_PLUGINS_PATH / "plug" / "sub", "inner.txt", "plugin-inner")
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "secret.txt").write_text(VICTIM)
    (victim / "variables.env").write_text(VICTIM)
    (victim / BAIT_NAME).write_text(VICTIM)
    rendered = _rendered(tmp_path, "x")
    _write(rendered, "other.conf", "other")
    capture = push._new_capture()
    sent, hooks, expected = {}, {}, {}
    push._build_api_caller = lambda instances, hostnames=None: Hooked(sent, instances, hooks)
    tree = capture / "nginx" / instance_state.instance_key("bw-1")

    def path_of(kind):
        return tree if kind == "nginx" else capture / "shared" / kind

    def record():
        """What each kind of the capture holds right now: what the push must send whatever happens to a path afterwards."""
        for kind, endpoint in ENDPOINTS.items():
            expected[endpoint] = reference(path_of(kind))

    def at(endpoint, *actions):
        def hook():
            record()
            for action in actions:
                action()

        hooks.setdefault(endpoint, []).append(hook)

    def run():
        return push._push_captured(Hooked(sent, [instance], hooks), [instance], rendered, capture)

    return SimpleNamespace(
        push=push,
        instance=instance,
        victim=victim,
        capture=capture,
        sent=sent,
        expected=expected,
        path_of=path_of,
        at=at,
        record=record,
        run=run,
        tmp_path=tmp_path,
        rendered=rendered,
    )


def _no_bait(ns, *bait_paths):
    blob = everything_sent(ns.sent)
    assert VICTIM.encode() not in blob
    assert BAIT_NAME.encode() not in blob
    for path in bait_paths:
        assert str(path).encode() not in blob, f"the name of the bait {path} is in an archive"


def _sent_equals_what_was_captured(ns, *, except_for=()):
    for endpoint, members in ns.expected.items():
        if endpoint not in except_for:
            assert ns.sent[endpoint] == members, endpoint


# ── control: nothing swapped, every archive is what the old construction built ────────────────────────────────────────────


def test_without_a_swap_every_archive_is_what_the_old_construction_built(pushing):
    ns = pushing
    assert ns.run() is True
    ns.record()
    _sent_equals_what_was_captured(ns)
    assert "API_TOKEN=token-bw-1" in ns.sent["/confs"]["./variables.env"].decode()
    assert not _errors(ns.push)
    assert not [w for w in _warnings(ns.push) if "were not sent" in w]


def test_private_render_is_pinned_once_and_each_confirmed_copy_matches_its_archive(pushing, monkeypatch):
    import zlib

    ns = pushing
    rendered = ns.rendered.rename(ns.tmp_path / "bw-render-private")
    rendered.chmod(0o700)
    (rendered / "variables.env").write_bytes(b"X=1\nAPI_TOKEN=original\n")
    (rendered / "variables.env").chmod(0o600)
    common = os.urandom(96 * 1024)
    (rendered / "large.conf").write_bytes(common)
    rows = [ns.instance, _instance("second-instance")]
    received = {row["hostname"]: {} for row in rows}
    added = []
    add_file = instance_state._add_file

    def count(tf, directory, name, *args):
        added.append(name)
        return add_file(tf, directory, name, *args)

    monkeypatch.setattr(instance_state, "_add_file", count)

    class Wire(Archives):
        def send_to_apis(self, method, url, files, **kwargs):
            decoder = zlib.decompressobj(wbits=31)
            decoder.decompress(files["archive.tar.gz"].getvalue())
            assert decoder.eof and not decoder.unused_data
            return super().send_to_apis(method, url, files=files, **kwargs)

    ns.push._build_api_caller = lambda instances: Wire(received[instances[0]["hostname"]], instances)
    original = rendered.stat()
    caller = Hooked(ns.sent, rows, {"/cache": [lambda: _aside_and_link(rendered, ns.victim)]})
    assert ns.push._push_captured(caller, rows, rendered, ns.capture)
    assert added.count("other.conf") == 1
    assert added.count("variables.env") == 2
    tree = instance_state.capture_tree(ns.capture)
    for row in rows:
        host = row["hostname"]
        pinned = tree.below("nginx", instance_state.instance_key(host), new=False)
        assert os.path.samestat(os.fstat(pinned.fd), original)
        sent = received[host]["/confs"]
        assert sent["./variables.env"] == f"X=1\nAPI_TOKEN=token-{host}\n".encode()
        assert sent["./large.conf"] == common
        assert sent["./other.conf"] == b"other"
    assert ns.push._remember_confirmed_set(ns.capture, rows) == []
    for row in rows:
        saved = ns.push._confirmed_set(row) / "nginx"
        assert reference(saved) == received[row["hostname"]]["/confs"]
        assert (saved / "variables.env").stat().st_mode & 0o777 == 0o600
        assert not _inodes(saved) & _inodes(rendered.with_name("bw-render-private.aside"))
    ns.push._close_capture(ns.capture)


@pytest.mark.parametrize("invalid", ["mode", "duplicate"])
def test_private_render_requires_private_directory_and_distinct_hosts(pushing, invalid):
    ns = pushing
    rendered = ns.rendered.rename(ns.tmp_path / "bw-render-private")
    rendered.chmod(0o755 if invalid == "mode" else 0o700)
    rows = [ns.instance, _instance("bw-2") if invalid == "mode" else dict(ns.instance, credential="another")]
    assert not ns.push._publish(Archives(ns.sent, rows), rows, rendered, ns.capture)
    assert ns.sent == {}
    ns.push._close_capture(ns.capture)


@pytest.mark.parametrize("change", ["settings", "config"])
def test_private_render_changed_between_uploads(pushing, change):
    ns = pushing
    rendered = ns.rendered.rename(ns.tmp_path / "bw-render-private")
    rendered.chmod(0o700)
    rows = [ns.instance, _instance("bw-2")]
    first, second = {}, {}

    def alter():
        if change == "settings":
            (rendered / "variables.env").unlink()
            (rendered / "variables.env").symlink_to(ns.victim / "variables.env")
        else:
            (rendered / "other.conf").write_text("later")

    def caller(instances):
        if instances[0] == rows[0]:
            return Archives(first, instances)
        return Hooked(second, instances, {"/confs": [alter]})

    ns.push._build_api_caller = caller
    ok = ns.push._push_captured(Archives(ns.sent, rows), rows, rendered, ns.capture)
    assert first["/confs"]["./other.conf"] == b"other"
    if change == "settings":
        assert not ok
        assert "/confs" not in second
    else:
        assert ok
        assert second["/confs"]["./other.conf"] == b"other"
        assert ns.push._remember_confirmed_set(ns.capture, rows) == rows
        assert all(ns.push._confirmed_set(row) is None for row in rows)
    ns.push._close_capture(ns.capture)


# ── a kind of the capture swapped for a link between the copy and the first send ──────────────────────────────────────────


@pytest.mark.parametrize("kind", ["nginx", *KINDS])
def test_a_kind_of_the_capture_swapped_for_a_link_before_the_first_send_is_not_followed(pushing, kind):
    ns = pushing
    ns.at("/cache", lambda: _aside_and_link(ns.path_of(kind), ns.victim))
    assert ns.run() is True, "what was captured is what is sent, even though its path now points elsewhere"
    _no_bait(ns, ns.victim)
    _sent_equals_what_was_captured(ns)


@pytest.mark.parametrize(
    ("endpoint", "kind"),
    [("/confs", "custom_configs"), ("/custom_configs", "plugins"), ("/plugins", "pro_plugins"), ("/confs", "cache"), ("/custom_configs", "nginx")],
)
def test_a_kind_swapped_for_a_link_between_two_sends_is_not_followed(pushing, endpoint, kind):
    ns = pushing
    ns.at(endpoint, lambda: _aside_and_link(ns.path_of(kind), ns.victim))
    assert ns.run() is True
    _no_bait(ns, ns.victim)
    _sent_equals_what_was_captured(ns)


def test_a_kind_swapped_for_another_real_directory_before_a_send_is_not_read(pushing):
    ns = pushing
    bait = _bait_capture(ns.tmp_path / "bait-capture")

    def swap():
        (ns.capture / "shared" / "plugins").rename(ns.capture / "shared" / "plugins.aside")
        (bait / "shared" / "plugins").rename(ns.capture / "shared" / "plugins")

    ns.at("/custom_configs", swap)
    assert ns.run() is True
    _no_bait(ns)
    _sent_equals_what_was_captured(ns)


# ── the capture directory itself moved aside and replaced by a link ───────────────────────────────────────────────────────


@pytest.mark.parametrize("endpoint", ["/cache", "/confs", "/plugins"])
def test_the_capture_moved_aside_and_replaced_by_a_link_is_not_followed(pushing, endpoint):
    ns = pushing
    bait = _bait_capture(ns.tmp_path / "bait-capture")
    ns.at(endpoint, lambda: _aside_and_link(ns.capture, bait))
    assert ns.run() is True
    _no_bait(ns, bait)
    _sent_equals_what_was_captured(ns)


def test_the_capture_replaced_by_another_real_directory_before_a_send_is_not_read(pushing):
    ns = pushing
    bait = _bait_capture(ns.tmp_path / "bait-capture")

    def swap():
        ns.capture.rename(ns.capture.with_name(ns.capture.name + ".aside"))
        bait.rename(ns.capture)

    ns.at("/cache", swap)
    assert ns.run() is True
    _no_bait(ns)
    _sent_equals_what_was_captured(ns)


# ── a sub-directory and a file BELOW a kind swapped for links ─────────────────────────────────────────────────────────────


def _replace_with_link(path: Path, target: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()
    path.symlink_to(target)


@pytest.mark.parametrize(
    ("kind", "relative", "expected_name"),
    [
        ("cache", "sub", "cache/sub"),
        ("plugins", "plug/sub", "plugins/plug/sub"),
        ("custom_configs", "http/mine.conf", "custom_configs/http/mine.conf"),
        ("pro_plugins", "propl/plugin.json", "pro_plugins/propl/plugin.json"),
    ],
)
def test_an_entry_below_a_kind_swapped_for_a_link_out_of_the_kind_is_not_sent_and_fails_the_push(pushing, kind, relative, expected_name):
    ns = pushing
    ns.at("/cache", lambda: _replace_with_link(ns.path_of(kind) / relative, ns.victim / "secret.txt"))
    assert ns.run() is False, "a capture that was changed under the push is not a push that succeeded"
    _no_bait(ns, ns.victim)
    assert not any(name.startswith(f"./{relative}") for name in ns.sent[ENDPOINTS[kind]]), "the swapped entry is not sent"
    assert len(ns.sent[ENDPOINTS[kind]]) > 1, "the rest of the kind is still sent"
    for other, endpoint in ENDPOINTS.items():
        if other != kind:
            assert ns.sent[endpoint] == ns.expected[endpoint], endpoint
    refusals = [w for w in _warnings(ns.push) if expected_name in w]
    assert len(refusals) == 1, _warnings(ns.push)
    assert "were not sent" in refusals[0] or "not sent" in refusals[0]


def test_a_relative_link_inside_the_kind_that_replaced_a_file_is_still_a_link_inside_the_kind(pushing):
    ns = pushing
    ns.at("/cache", lambda: _replace_with_link(ns.path_of("cache") / "cache.txt", Path("sub/inner.txt")))
    ns.run()
    _no_bait(ns)
    assert ns.sent["/cache"]["./cache.txt"] == "sub/inner.txt"


# ── the rendered configuration swapped ────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("how", ["relative-link-inside", "absolute-link-out", "directory"])
def test_the_variables_file_swapped_after_the_capture_sends_no_configuration_at_all(pushing, how):
    ns = pushing
    variables = ns.path_of("nginx") / "variables.env"

    def swap():
        variables.unlink()
        if how == "relative-link-inside":
            variables.symlink_to("other.conf")
        elif how == "absolute-link-out":
            variables.symlink_to(ns.victim / "variables.env")
        else:
            variables.mkdir()

    ns.at("/cache", swap)
    assert ns.run() is False
    _no_bait(ns, ns.victim)
    assert "/confs" not in ns.sent, "a configuration without this instance's own credentials is never sent"
    assert any("Failed to prepare instance-specific configuration for bw-1" in e for e in _errors(ns.push))
    for kind in KINDS:
        assert ns.sent[ENDPOINTS[kind]] == ns.expected[ENDPOINTS[kind]], kind


def test_another_file_of_the_configuration_swapped_for_a_link_out_fails_it_as_a_whole(pushing):
    ns = pushing
    ns.at("/cache", lambda: _replace_with_link(ns.path_of("nginx") / "other.conf", ns.victim / "secret.txt"))
    assert ns.run() is False
    _no_bait(ns, ns.victim)
    assert "/confs" not in ns.sent
    assert any("Failed to prepare instance-specific configuration for bw-1" in e for e in _errors(ns.push))


# ── a swap between the copy and the opening of the capture: nothing is sent at all ────────────────────────────────────────


def test_a_kind_replaced_by_a_link_before_the_capture_is_opened_sends_nothing(pushing):
    ns = pushing
    real = ns.push._capture_kind

    def capture_then_swap(live, destination):
        real(live, destination)
        if destination.name == "plugins":
            _aside_and_link(destination, ns.victim)

    ns.push._capture_kind = capture_then_swap
    assert ns.run() is False
    _no_bait(ns, ns.victim)
    assert ns.sent == {}, "nothing leaves while the capture is not what was copied"
    assert _errors(ns.push) or _warnings(ns.push)


def test_the_capture_replaced_by_a_link_before_it_is_opened_sends_nothing(pushing):
    ns = pushing
    bait = _bait_capture(ns.tmp_path / "bait-capture")
    real = ns.push._capture_kind

    def capture_then_swap(live, destination):
        real(live, destination)
        if destination.name == "pro_plugins":
            _aside_and_link(ns.capture, bait)

    ns.push._capture_kind = capture_then_swap
    assert ns.run() is False
    _no_bait(ns, bait)
    assert ns.sent == {}


# ── what is promoted afterwards is what was sent ──────────────────────────────────────────────────────────────────────────


def _state_text(state: Path) -> bytes:
    return b"\n".join(p.read_bytes() + p.name.encode() for p in sorted(state.rglob("*")) if p.is_file() and not p.is_symlink())


def test_after_a_swap_following_the_sends_what_is_promoted_is_what_was_sent(pushing):
    ns = pushing
    assert ns.run() is True
    ns.record()
    for kind in ("nginx", *KINDS):
        _aside_and_link(ns.path_of(kind), ns.victim)
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    state = ns.push._confirmed_set(ns.instance)
    assert state is not None
    assert VICTIM.encode() not in _state_text(state)
    assert BAIT_NAME.encode() not in _state_text(state)
    for kind, endpoint in ENDPOINTS.items():
        assert reference(state / kind) == ns.sent[endpoint], kind
    ns.push._close_capture(ns.capture)


def test_after_the_capture_itself_was_replaced_by_a_link_what_is_promoted_is_what_was_sent(pushing):
    ns = pushing
    bait = _bait_capture(ns.tmp_path / "bait-capture")
    assert ns.run() is True
    _aside_and_link(ns.capture, bait)
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    state = ns.push._confirmed_set(ns.instance)
    assert state is not None
    assert VICTIM.encode() not in _state_text(state)
    for kind, endpoint in ENDPOINTS.items():
        assert reference(state / kind) == ns.sent[endpoint], kind
    ns.push._close_capture(ns.capture)


def test_a_kind_that_was_absent_when_the_capture_was_opened_is_not_promoted_from_what_appears_there_later(pushing):
    ns = pushing
    shutil.rmtree(ns.push.PRO_PLUGINS_PATH)
    assert ns.run() is True
    assert "/pro_plugins" not in ns.sent
    _write(ns.capture / "shared" / "pro_plugins", "secret.txt", VICTIM)
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    state = ns.push._confirmed_set(ns.instance)
    assert state is not None
    assert not (state / "pro_plugins").exists()
    assert VICTIM.encode() not in _state_text(state)
    ns.push._close_capture(ns.capture)


def test_a_kind_that_cannot_be_promoted_loses_the_older_state_instead_of_keeping_it(pushing):
    """An entry that leaves its kind after the send is refused in the promotion too: the state of that instance cannot be built, so it holds none."""
    ns = pushing
    assert ns.run() is True
    _replace_with_link(ns.path_of("plugins") / "plug" / "plugin.json", ns.victim / "secret.txt")
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == [ns.instance]
    assert ns.push._confirmed_set(ns.instance) is None
    ns.push._close_capture(ns.capture)


# ── descriptors ───────────────────────────────────────────────────────────────────────────────────────────────────────────


def _open_descriptors() -> int:
    return len(os.listdir("/proc/self/fd"))


def test_the_descriptors_of_a_push_are_closed_when_its_capture_is_closed(pushing):
    ns = pushing
    before = _open_descriptors()
    assert ns.run() is True
    assert _open_descriptors() > before, "the capture is held open from the copy to the promotion"
    ns.push._close_capture(ns.capture)
    assert _open_descriptors() == before


def test_the_descriptors_of_a_promotion_are_closed_when_it_ends(pushing):
    ns = pushing
    before = _open_descriptors()
    assert ns.run() is True
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    assert _open_descriptors() == before, "a promotion is the end of the capture"


# ── equivalence: what an instance receives from an untouched capture is what the old construction sent ─────────────────────


def _full_members(archive_bytes: bytes) -> list:
    """Every attribute of every member the instance would extract, and its bytes: name, type, mode, owner, size, link target, mtime."""
    with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:gz") as archive:
        return [
            (
                m.name,
                m.type,
                m.mode,
                m.uid,
                m.gid,
                m.uname,
                m.gname,
                m.size,
                m.linkname,
                m.mtime,
                archive.extractfile(m).read() if m.isfile() else None,
            )
            for m in archive.getmembers()
        ]


def _old_construction(path: Path) -> list:
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        tf.add(os.path.realpath(path), arcname=".")
    return _full_members(buffer.getvalue())


class Recording(Hooked):
    def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
        self.sent[url] = _full_members(files["archive.tar.gz"].read())
        return True, {}


def test_the_archives_of_an_untouched_capture_equal_the_old_construction_member_by_member(pushing):
    """Names, types, modes, owners, sizes, link targets, mtimes and bytes, on a capture with modes, relative and dangling links, an empty 0750 directory and unicode names."""
    ns = pushing
    cache = ns.push.CACHE_PATH
    _write(cache, "private.key", "key")
    (cache / "private.key").chmod(0o600)
    _write(cache / "bin", "run.sh", "#!/bin/sh\n")
    (cache / "bin" / "run.sh").chmod(0o755)
    _write(cache / "archive" / "site", "fullchain1.pem", "pem")
    (cache / "live" / "site").mkdir(parents=True)
    (cache / "live" / "site" / "fullchain.pem").symlink_to("../../archive/site/fullchain1.pem")
    (cache / "dangling").symlink_to("nowhere/at/all")
    (cache / "empty").mkdir(mode=0o750)
    (cache / "empty").chmod(0o750)
    _write(cache / "ünï cödé", "fichier avec blancs.txt", "unicode")
    _write(ns.push.CUSTOM_CONFIGS_PATH / "server-http", "a.conf", "a")
    (ns.push.CUSTOM_CONFIGS_PATH / "server-http" / "a.conf").chmod(0o640)
    ns.push._build_api_caller = lambda instances, hostnames=None: Recording(ns.sent, instances, {})
    caller = Recording(ns.sent, [ns.instance], {})
    assert ns.push._push_captured(caller, [ns.instance], ns.rendered, ns.capture) is True
    for kind, endpoint in ENDPOINTS.items():
        assert ns.sent[endpoint] == _old_construction(ns.path_of(kind)), kind
    ns.push._close_capture(ns.capture)


# ── FIX-TOCTOU-4, item 1: the instance's own `variables.env` is read from the open capture, never from its path ─────────────────────────────────────


def _after_the_configuration_copy(ns, action):
    """Run `action` as soon as the copy of the rendered configuration into the capture is complete: before anything reads a file of it."""
    real = ns.push.copytree
    tree = ns.path_of("nginx")

    def copytree_then(src, dst, *args, **kwargs):
        result = real(src, dst, *args, **kwargs)
        if Path(dst) == tree:
            action()
        return result

    ns.push.copytree = copytree_then


def _swap_the_variables_file(ns, how):
    variables = ns.path_of("nginx") / "variables.env"

    def swap():
        variables.unlink()
        if how == "absolute-link-out":
            variables.symlink_to(ns.victim / "variables.env")
        elif how == "relative-link-inside":
            variables.symlink_to("other.conf")
        elif how == "directory":
            variables.mkdir()

    return swap


@pytest.mark.parametrize("how", ["absolute-link-out", "relative-link-inside", "removed", "directory"])
def test_the_variables_file_swapped_before_its_first_read_sends_and_keeps_nothing_for_that_instance(pushing, how):
    ns = pushing
    _after_the_configuration_copy(ns, _swap_the_variables_file(ns, how))
    assert ns.run() is False
    _no_bait(ns, ns.victim)
    assert "/confs" not in ns.sent, "nothing is sent for an instance whose own credentials could not be read from the capture"
    assert len([e for e in _errors(ns.push) if "Failed to prepare instance-specific configuration for bw-1" in e]) == 1, _errors(ns.push)
    for kind in KINDS:
        assert ns.sent[ENDPOINTS[kind]], kind
    ns.push._remember_confirmed_set(ns.capture, [ns.instance])
    state = ns.push._confirmed_set(ns.instance)
    assert state is None or (VICTIM.encode() not in _state_text(state) and b"other" not in (state / "nginx" / "variables.env").read_bytes())
    ns.push._close_capture(ns.capture)


def test_the_variables_file_is_adjusted_in_memory_and_the_same_bytes_are_sent_and_kept(pushing):
    ns = pushing
    seen = {}

    def record():
        variables = ns.path_of("nginx") / "variables.env"
        status = variables.stat()
        seen["before"] = (variables.read_bytes(), status.st_ino, status.st_mtime_ns)

    ns.at("/cache", record)
    assert ns.run() is True
    variables = ns.path_of("nginx") / "variables.env"
    status = variables.stat()
    assert (variables.read_bytes(), status.st_ino, status.st_mtime_ns) == seen["before"], "the capture is not rewritten once it is open"
    sent = ns.sent["/confs"]["./variables.env"]
    assert sent == ns.push._config_with_api_token(seen["before"][0], "token-bw-1")
    assert b"API_TOKEN=token-bw-1\n" in sent
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    state = ns.push._confirmed_set(ns.instance)
    assert (state / "nginx" / "variables.env").read_bytes() == sent, "the recovery copy holds what the instance was sent"
    assert (state / "nginx" / "other.conf").read_bytes() == variables.with_name("other.conf").read_bytes()


def test_a_variables_file_replaced_by_another_regular_file_is_what_is_read_adjusted_sent_and_kept_alike(pushing):
    """A regular file is the tree's own content (its writer owns the tree): what matters is that the bytes sent and the bytes kept are the same ones."""
    ns = pushing
    variables = ns.path_of("nginx") / "variables.env"

    def replace():
        variables.unlink()
        variables.write_text("OTHER=1\n")

    _after_the_configuration_copy(ns, replace)
    assert ns.run() is True
    sent = ns.sent["/confs"]["./variables.env"]
    assert sent == b"OTHER=1\nAPI_TOKEN=token-bw-1\n"
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    assert (ns.push._confirmed_set(ns.instance) / "nginx" / "variables.env").read_bytes() == sent
    assert variables.read_text() == "OTHER=1\n", "the capture itself is not rewritten"


def test_the_variables_file_is_read_once_when_the_capture_is_opened_not_again_at_each_send(pushing):
    ns = pushing
    variables = ns.path_of("nginx") / "variables.env"

    def replace_later():
        variables.unlink()
        variables.write_text("LATE=1\n")

    ns.at("/cache", replace_later)  # after the capture is open, before the configuration is sent
    assert ns.run() is True
    sent = ns.sent["/confs"]["./variables.env"]
    assert sent == b"nginx-x\nAPI_TOKEN=token-bw-1\n", "the bytes read when the capture was opened"
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    assert (ns.push._confirmed_set(ns.instance) / "nginx" / "variables.env").read_bytes() == sent


# ── item 2: what is promoted is what was sent: a capture that changed between the send and the promotion is not kept ────────────────────────────────

FILES = {"cache": "cache.txt", "custom_configs": "http/mine.conf", "plugins": "plug/plugin.json", "pro_plugins": "propl/plugin.json", "nginx": "other.conf"}


def _plain_replace(path: Path, text: str) -> None:
    other = path.with_name(path.name + ".other")
    other.write_text(text)
    other.chmod(path.stat().st_mode & 0o7777)
    os.replace(other, path)


def _in_place(path: Path, text: str) -> None:
    with path.open("r+") as handle:
        handle.write(text)


CHANGES = {
    "a file added": lambda directory, name: _write(directory, "late.txt", "late"),
    "a file removed": lambda directory, name: (directory / name).unlink(),
    "a file replaced by other bytes of the same size": lambda directory, name: _plain_replace(directory / name, "X" * len((directory / name).read_bytes())),
    "a file rewritten in place": lambda directory, name: _in_place(directory / name, "X" * len((directory / name).read_bytes())),
    "a file replaced by a link inside the kind": lambda directory, name: ((directory / name).unlink(), (directory / name).symlink_to("nowhere-in-particular")),
    "the mode of a file changed": lambda directory, name: (directory / name).chmod(0o600),
}


@pytest.mark.parametrize("change", list(CHANGES))
@pytest.mark.parametrize("kind", ["cache", "plugins", "nginx"])
def test_a_capture_changed_after_the_sends_is_not_promoted_and_the_warning_says_so(pushing, kind, change):
    ns = pushing
    assert ns.run() is True
    CHANGES[change](ns.path_of(kind), FILES[kind])
    ns.push.LOGGER.reset_mock()
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == [ns.instance]
    assert ns.push._confirmed_set(ns.instance) is None
    assert not list(ns.push.CONFIRMED_SET_PATH.glob("instances/*.new")), "the staged copy is not left behind"
    changed = [w for w in _warnings(ns.push) if "changed after it was sent" in w]
    assert len(changed) == 1, _warnings(ns.push)
    assert "bw-1" in changed[0]
    ns.push.LOGGER.reset_mock()
    ns.push._recovery_states([ns.instance])
    assert any("no recovery copy" in w for w in _warnings(ns.push)), "the next run reads it as having no recovery copy"


def test_a_capture_changed_after_the_sends_takes_the_older_state_with_it(pushing):
    ns = pushing
    assert ns.run() is True
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    assert ns.push._confirmed_set(ns.instance) is not None
    second = ns.push._new_capture()
    assert ns.push._push_captured(Hooked(ns.sent, [ns.instance], {}), [ns.instance], ns.rendered, second) is True
    _write(second / "shared" / "plugins" / "plug", "late.json", "late")
    assert ns.push._remember_confirmed_set(second, [ns.instance]) == [ns.instance]
    assert ns.push._confirmed_set(ns.instance) is None, "the older state predates what the instance now runs: it goes, as in every failed build"


def test_a_capture_that_is_what_was_sent_is_promoted_as_before_and_equals_what_was_sent(pushing):
    ns = pushing
    assert ns.run() is True
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    state = ns.push._confirmed_set(ns.instance)
    assert state is not None
    for kind, endpoint in ENDPOINTS.items():
        assert reference(state / kind) == ns.sent[endpoint], kind
    assert not [w for w in _warnings(ns.push) if "after it was sent" in w]


def test_one_changed_kind_fails_the_instance_once_and_not_the_others(pushing):
    ns = pushing
    other = {"hostname": "bw-2", "creation_date": "2026-01-01", "credential": "token-bw-2"}
    caller = Hooked(ns.sent, [ns.instance, other], {})
    ns.push._build_api_caller = lambda instances, hostnames=None: Hooked(ns.sent, instances, {})
    capture = ns.push._new_capture()
    assert ns.push._push_captured(caller, [ns.instance, other], ns.rendered, capture) is True
    _write(capture / "nginx" / instance_state.instance_key("bw-2"), "late.conf", "late")
    ns.push.LOGGER.reset_mock()
    assert ns.push._remember_confirmed_set(capture, [ns.instance, other]) == [other]
    assert ns.push._confirmed_set(ns.instance) is not None
    assert ns.push._confirmed_set(other) is None
    assert len([w for w in _warnings(ns.push) if "changed after it was sent" in w]) == 1


# ── FIX-TOCTOU-5: the recovery copy installed is independent of the capture: a write through the capture after the copy cannot reach it ───────────────


def _write_through_the_capture(directory: Path) -> None:
    """In place, through the name the capture holds (same inode): rewrite the first regular file and append to the last one."""
    names = sorted(p for p in directory.rglob("*") if p.is_file() and not p.is_symlink())
    with names[0].open("r+b") as handle:
        handle.write(b"REWRITTEN-AFTER-THE-COPY")
    with names[-1].open("ab") as handle:
        handle.write(b"APPENDED-AFTER-THE-COPY")


def _inodes(root: Path) -> set:
    return {(p.stat().st_dev, p.stat().st_ino) for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


def test_a_write_through_the_capture_between_the_copy_and_the_install_does_not_reach_the_installed_state(pushing, monkeypatch):
    ns = pushing
    assert ns.run() is True
    in_the_capture = set()
    real = ns.push._install_set

    def write_then_install(staging, *args, **kwargs):
        for kind in ("nginx", *KINDS):
            in_the_capture.update(_inodes(ns.path_of(kind)))
            _write_through_the_capture(ns.path_of(kind))
        return real(staging, *args, **kwargs)

    monkeypatch.setattr(ns.push, "_install_set", write_then_install)
    assert ns.push._remember_confirmed_set(ns.capture, [ns.instance]) == []
    assert in_the_capture, "the hook ran, between the copy and the install"
    state = ns.push._confirmed_set(ns.instance)
    assert state is not None
    assert b"AFTER-THE-COPY" not in _state_text(state)
    for kind, endpoint in ENDPOINTS.items():
        assert reference(state / kind) == ns.sent[endpoint], f"{kind}: the installed copy is what the instance was sent"
    assert not (_inodes(state) & in_the_capture), "no file of the state is an inode of the capture"
