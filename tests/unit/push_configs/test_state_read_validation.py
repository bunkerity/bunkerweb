"""What a recovery state NAMES is validated before it becomes a path, an archive or a request.

The earlier lanes guarded the writes below the state against links. These pin the read side: the kinds a manifest lists are `nginx` or one of
`SHARED_KINDS` and nothing else (a name with a separator, `..`, an absolute path or an unknown word makes the state not whole, so it is never
turned into a path by `promote_cache`); a restore sends a kind only when the manifest lists it AND it is a real, non-linked directory
(the archive is built by the real `ApiCaller.send_files`, which resolves its target first); and what the state is read through never blocks
on a FIFO (`capture_is_live`, `read_manifest`) while the sweep holds the state lock.
"""

import hashlib
import json
import os
import shutil
import tarfile
import threading
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

import instance_state
from ApiCaller import ApiCaller
from test_snapshot_all_kinds import Fleet, _instance, _load, _push_and_confirm

VICTIM = "VICTIM-CONTENT-THAT-MUST-NOT-LEAVE-THE-WORKER"
KINDS = ("cache", "custom_configs", "plugins", "pro_plugins")
ENDPOINTS = {"cache": "/cache", "custom_configs": "/custom_configs", "plugins": "/plugins", "pro_plugins": "/pro_plugins"}


class Archives(ApiCaller):
    """The real `ApiCaller.send_files` (resolve, tar, gzip); only the wire is replaced by a recorder of what the archive holds."""

    def __init__(self, sent, instances):
        super().__init__()
        self.sent = sent
        self.apis = [Mock(endpoint=f"http://{i['hostname']}:5000") for i in instances]

    def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
        with tarfile.open(fileobj=BytesIO(files["archive.tar.gz"].read()), mode="r:gz") as archive:
            self.sent[url] = {m.name: (archive.extractfile(m).read() if m.isfile() else (m.linkname if m.issym() else None)) for m in archive.getmembers()}
        return True, {}


def everything_sent(sent) -> bytes:
    """Every name and every byte of every archive, as one blob a test can search."""
    parts = []
    for endpoint, members in sent.items():
        parts.append(endpoint.encode())
        for name, content in members.items():
            parts.append(name.encode())
            parts.append(content if isinstance(content, bytes) else str(content).encode())
    return b"\n".join(parts)


def listing(root: Path) -> dict:
    entries = {}
    for directory, names, files in os.walk(root, followlinks=False):
        for name in (*names, *files):
            path = Path(directory, name)
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                entries[relative] = ("link", os.readlink(path))
            elif path.is_dir():
                entries[relative] = ("dir",)
            elif path.is_file():
                entries[relative] = ("file", hashlib.sha256(path.read_bytes()).hexdigest())
            else:
                entries[relative] = ("special",)
    return entries


def bounded(function, seconds=3.0, release=None):
    """Run `function` on a thread and fail, not hang, when it does not return in time. `release` unblocks a stuck open so the thread ends."""
    result = []

    def call():
        try:
            result.append(function())
        except BaseException as exc:  # handed back to the caller below
            result.append(exc)

    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        if release is not None:
            release()
        thread.join(2)
        pytest.fail(f"blocked for more than {seconds}s")
    if isinstance(result[0], BaseException):
        raise result[0]
    return result[0]


def unblock_fifo(path):
    """Open the write end without blocking: a reader stuck in `open(O_RDONLY)` returns, and closing it again gives that reader an EOF."""
    try:
        os.close(os.open(path, os.O_WRONLY | os.O_NONBLOCK))
    except OSError:
        pass


def _rewrite_manifest(state: Path, **changes):
    path = state / "MANIFEST.json"
    manifest = json.loads(path.read_text())
    manifest.update(changes)
    path.write_text(json.dumps(manifest))
    return manifest


def _listed(state: Path, *without):
    return [kind for kind in json.loads((state / "MANIFEST.json").read_text())["kinds"] if kind not in without]


def _link_to(path: Path, target: Path):
    shutil.rmtree(path)
    path.symlink_to(target)


# ── item 1: a restore sends a listed, real, non-linked kind and nothing else (full push) ─────────────────────────────


@pytest.fixture
def restore(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    state = push._confirmed_set(instance)
    assert state is not None
    sent = {}
    push._build_api_caller = lambda instances, hostnames=None: Archives(sent, instances)
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "secret.txt").write_text(VICTIM)
    (victim / "variables.env").write_text(VICTIM)
    push.LOGGER.reset_mock()
    return push, instance, state, sent, victim


def _errors(push):
    return [str(call.args[0]) for call in push.LOGGER.error.call_args_list]


def _warnings(push):
    return [str(call.args[0]) for call in push.LOGGER.warning.call_args_list]


def test_a_normal_state_restores_every_kind_as_before(restore):
    push, instance, state, sent, _victim = restore
    assert push._restore_accepted_files(state, instance) is True
    assert set(sent) == {"/confs", *ENDPOINTS.values()}
    assert not _errors(push)
    assert not [w for w in _warnings(push) if "does not list" in w]


@pytest.mark.parametrize("kind", KINDS)
def test_a_real_directory_the_manifest_does_not_list_is_not_sent_and_is_not_a_failure(restore, kind):
    push, instance, state, sent, _victim = restore
    (state / kind / "planted.txt").write_text(VICTIM)
    _rewrite_manifest(state, kinds=_listed(state, kind))
    assert push._restore_accepted_files(state, instance) is True
    assert ENDPOINTS[kind] not in sent
    assert VICTIM.encode() not in everything_sent(sent)
    assert any(kind in w and "does not list" in w for w in _warnings(push)), _warnings(push)
    assert not _errors(push)


@pytest.mark.parametrize("kind", KINDS)
def test_a_linked_directory_the_manifest_does_not_list_is_never_sent(restore, kind):
    push, instance, state, sent, victim = restore
    _rewrite_manifest(state, kinds=_listed(state, kind))
    _link_to(state / kind, victim)
    assert push._restore_accepted_files(state, instance) is True
    assert ENDPOINTS[kind] not in sent
    assert VICTIM.encode() not in everything_sent(sent)


@pytest.mark.parametrize("kind", KINDS)
def test_a_listed_kind_replaced_by_a_link_is_never_sent_and_the_restore_fails(restore, kind):
    push, instance, state, sent, victim = restore
    _link_to(state / kind, victim)
    assert push._restore_accepted_files(state, instance) is False
    assert ENDPOINTS[kind] not in sent
    assert VICTIM.encode() not in everything_sent(sent)
    assert f"The recovery copy of bw-1 lists {kind} but does not hold it" in _errors(push)


@pytest.mark.parametrize("kind", KINDS)
def test_a_listed_kind_that_is_missing_is_reported_as_before(restore, kind):
    push, instance, state, sent, _victim = restore
    shutil.rmtree(state / kind)
    assert push._restore_accepted_files(state, instance) is False
    assert f"The recovery copy of bw-1 lists {kind} but does not hold it" in _errors(push)
    assert ENDPOINTS[kind] not in sent
    assert set(ENDPOINTS.values()) - {ENDPOINTS[kind]} <= set(sent), "the other kinds still go"


def test_a_kind_recorded_as_not_held_is_reported_as_before(restore):
    push, instance, state, sent, _victim = restore
    shutil.rmtree(state / "cache")
    _rewrite_manifest(state, kinds=_listed(state, "cache"), not_held=["cache"])
    assert push._restore_accepted_files(state, instance) is False
    assert "The recovery copy of bw-1 holds no cache: it stays as the refused run pushed it, so the restore is incomplete" in _errors(push)
    assert "/cache" not in sent


def test_a_configuration_tree_replaced_by_a_link_is_not_sent(restore):
    push, instance, state, sent, victim = restore
    _link_to(state / "nginx", victim)
    assert push._restore_accepted_files(state, instance) is False
    assert VICTIM.encode() not in everything_sent(sent)
    assert any("is not readable now" in e for e in _errors(push))


def test_a_variables_file_that_is_a_link_is_no_state_and_is_not_restored(restore):
    push, instance, state, sent, victim = restore
    (state / "nginx" / "variables.env").unlink()
    (state / "nginx" / "variables.env").symlink_to(victim / "variables.env")
    assert push._confirmed_set(instance) is None
    assert push._restore_accepted_files(state, instance) is False
    assert VICTIM.encode() not in everything_sent(sent)


# ── item 2: a kind name is never a path unless it is one of the known kinds ────────────────────────────────────────────


def _bad_name(label, tmp_path):
    return {
        "parent": "../x",
        "nested": "a/b",
        "absolute": str(tmp_path / "outside"),
        "empty": "",
        "dot": ".",
        "unknown": "unknown",
        "number": 5,
        "known-with-slash": "cache/",
        "known-with-parent": "cache/../plugins",
    }[label]


LABELS = ["parent", "nested", "absolute", "empty", "dot", "unknown", "number", "known-with-slash", "known-with-parent"]


def _state_with_kinds(root: Path, instance, kinds, tmp_path):
    """A state whose manifest lists `kinds` (the names are whatever a planted manifest says) and whose cache and nginx are real."""
    instance_state.ensure_state_root(root)
    final = instance_state.set_path(root, instance)
    staging = final.with_name(final.name + ".new")
    (staging / "nginx").mkdir(parents=True)
    (staging / "nginx" / "variables.env").write_text("nginx-accepted\n")
    (staging / "cache").mkdir()
    (staging / "cache" / "job.txt").write_text("old")
    instance_state.install_set(staging, final, instance, kinds, "confirmed reload")
    # What each name would reach if it were joined to the state: a real directory holding something a copy would carry out.
    for name in kinds:
        if isinstance(name, str) and name not in ("", ".", "nginx", "cache"):
            target = Path(final, name)
            target.mkdir(parents=True, exist_ok=True)
            (target / "payload.txt").write_text(VICTIM)
    return final


@pytest.mark.parametrize("label", LABELS)
def test_a_manifest_naming_a_path_is_no_state_and_promotion_never_builds_a_path_from_it(tmp_path, monkeypatch, label):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    name = _bad_name(label, tmp_path)
    _state_with_kinds(root, instance, ["nginx", "cache", name], tmp_path)
    cache = tmp_path / "newcache"
    cache.mkdir()
    (cache / "job.txt").write_text("new")
    copies = []
    real = instance_state.PinnedDirectory.copy_to
    monkeypatch.setattr(instance_state.PinnedDirectory, "copy_to", lambda self, destination: (copies.append(destination), real(self, destination))[1])
    before = listing(tmp_path)
    assert instance_state.confirmed_set(root, instance) is None
    assert instance_state.promote_cache(root, instance, cache) is False
    assert copies == [], "a bad manifest never reaches the copy"
    assert listing(tmp_path) == before, "nothing was read into, created or changed anywhere"


def test_the_kinds_of_a_normal_state_are_accepted(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state_with_kinds(root, instance, ["nginx", *KINDS], tmp_path)
    for kind in KINDS:
        (final / kind).mkdir(exist_ok=True)
    assert instance_state.confirmed_set(root, instance) == final


@pytest.mark.parametrize("not_held", ["cache", 5, [["cache"]], ["unknown"], [5], {"cache": 1}])
def test_a_not_held_entry_that_is_not_a_list_of_known_kinds_is_no_state(tmp_path, not_held):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state_with_kinds(root, instance, ["nginx", "cache"], tmp_path)
    assert instance_state.confirmed_set(root, instance) == final
    _rewrite_manifest(final, not_held=not_held)
    assert instance_state.confirmed_set(root, instance) is None


def test_promotion_re_validates_the_manifest_it_reads_a_second_time(tmp_path, monkeypatch):
    """`promote_cache` reads the manifest again after `confirmed_set` did: what that second read names is checked too, not trusted."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state_with_kinds(root, instance, ["nginx", "cache"], tmp_path)
    escape = final.parent / "x"
    escape.mkdir()
    (escape / "payload.txt").write_text(VICTIM)
    real = instance_state.read_manifest_checked
    reads = []

    def read(directory):
        manifest, failure = real(directory)
        reads.append(directory)
        if len(reads) > 1 and manifest is not None:
            manifest = {**manifest, "kinds": ["nginx", "../x"]}
        return manifest, failure

    monkeypatch.setattr(instance_state, "read_manifest_checked", read)
    copies = []
    real_copy = instance_state.PinnedDirectory.copy_to
    monkeypatch.setattr(instance_state.PinnedDirectory, "copy_to", lambda self, destination: (copies.append(destination), real_copy(self, destination))[1])
    cache = tmp_path / "newcache"
    cache.mkdir()
    (cache / "job.txt").write_text("new")
    before = listing(escape)
    assert instance_state.promote_cache(root, instance, cache) is False
    assert copies == []
    assert listing(escape) == before


@pytest.mark.parametrize("hostname", ["../../etc", "a/b", "..", ".", "", "/abs/path", "bw-1/../../x"])
def test_an_instance_key_never_holds_a_separator_or_names_a_parent(tmp_path, hostname):
    key = instance_state.instance_key(hostname)
    assert "/" not in key and key not in ("", ".", "..") and ".." not in key
    path = instance_state.set_path(tmp_path / "accepted", {"hostname": hostname})
    assert path.parent == tmp_path / "accepted" / "instances"


# ── item 3: nothing read from the state blocks on a FIFO ───────────────────────────────────────────────────────────────


def _capture(root: Path, name=".capture-cache-dead") -> Path:
    instance_state.ensure_state_root(root)
    capture = root / name
    capture.mkdir(mode=0o700)
    return capture


def test_a_capture_whose_alive_file_is_a_fifo_with_no_writer_is_not_live_and_the_call_returns(tmp_path):
    capture = _capture(tmp_path / "accepted")
    fifo = capture / ".alive"
    os.mkfifo(fifo)
    assert bounded(lambda: instance_state.capture_is_live(capture), release=lambda: unblock_fifo(fifo)) is False


def test_the_sweep_under_the_state_lock_returns_on_a_capture_with_a_fifo_alive_file_and_removes_it(tmp_path):
    root = tmp_path / "accepted"
    capture = _capture(root)
    fifo = capture / ".alive"
    os.mkfifo(fifo)
    bounded(lambda: instance_state.sweep_root(root), release=lambda: unblock_fifo(fifo))
    assert not capture.exists()


def test_a_lock_held_on_a_fifo_alive_file_does_not_keep_the_capture_alive(tmp_path):
    from fcntl import LOCK_EX, LOCK_NB, flock

    root = tmp_path / "accepted"
    capture = _capture(root)
    fifo = capture / ".alive"
    os.mkfifo(fifo)
    holder = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    try:
        flock(holder, LOCK_EX | LOCK_NB)
        assert (
            bounded(lambda: instance_state.capture_is_live(capture), release=lambda: unblock_fifo(fifo)) is False
        ), "only a regular file is a lock of a writer"
    finally:
        os.close(holder)


def test_a_live_capture_is_still_live_while_its_writer_holds_the_lock(tmp_path):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    capture = instance_state.open_capture(root, "cache")
    try:
        assert instance_state.capture_is_live(capture.path) is True
    finally:
        capture.release()
    assert instance_state.capture_is_live(capture.path) is False


def test_the_regular_file_helper_does_not_block_on_a_fifo_with_no_reader(tmp_path):
    fifo = tmp_path / "slot"
    os.mkfifo(fifo)
    with pytest.raises(OSError):
        bounded(lambda: instance_state.open_regular_nofollow(fifo, exclusive=False), release=lambda: os.close(os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)))


def test_a_manifest_that_is_a_fifo_is_no_manifest_and_the_read_returns(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    fifo = state / "MANIFEST.json"
    os.mkfifo(fifo)
    assert bounded(lambda: instance_state.read_manifest(state), release=lambda: unblock_fifo(fifo)) is None


def test_a_manifest_that_is_a_link_is_not_read(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text(json.dumps({"kinds": ["nginx"]}))
    (state / "MANIFEST.json").symlink_to(elsewhere)
    assert instance_state.read_manifest(state) is None


def test_a_regular_manifest_is_read_as_before(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "MANIFEST.json").write_text(json.dumps({"kinds": ["nginx"]}))
    assert instance_state.read_manifest(state) == {"kinds": ["nginx"]}
    (state / "MANIFEST.json").write_text("[1, 2]")
    assert instance_state.read_manifest(state) is None
    (state / "MANIFEST.json").write_text("not json")
    assert instance_state.read_manifest(state) is None
    (state / "MANIFEST.json").unlink()
    assert instance_state.read_manifest(state) is None


def test_a_state_whose_manifest_is_a_fifo_does_not_stop_the_sweep(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state_with_kinds(root, instance, ["nginx", "cache"], tmp_path)
    old = final.with_name(final.name + ".old")
    final.rename(old)
    fifo = old / "MANIFEST.json"
    fifo.unlink()
    os.mkfifo(fifo)
    bounded(lambda: instance_state.sweep_root(root), release=lambda: unblock_fifo(fifo))
    assert not final.exists(), "an `.old` with no readable manifest is not put back"


def test_a_fifo_inside_a_kind_of_the_state_does_not_block_the_restore(restore):
    """The archive and the copies read names, never open what is not a regular file: a FIFO in a kind is carried as a FIFO member (or the copy refuses it)."""
    push, instance, state, sent, _victim = restore
    fifo = state / "plugins" / "planted.fifo"
    os.mkfifo(fifo)
    assert bounded(lambda: push._restore_accepted_files(state, instance), release=lambda: unblock_fifo(fifo)) is True
    assert "/plugins" in sent


def test_a_fifo_inside_the_configuration_tree_does_not_block_the_restore_and_fails_it(restore):
    push, instance, state, sent, _victim = restore
    fifo = state / "nginx" / "planted.fifo"
    os.mkfifo(fifo)
    assert bounded(lambda: push._restore_accepted_files(state, instance), release=lambda: unblock_fifo(fifo)) is False
    assert "/confs" not in sent


def test_a_fifo_inside_a_kind_does_not_block_the_promotion(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state_with_kinds(root, instance, ["nginx", "cache"], tmp_path)
    fifo = final / "nginx" / "planted.fifo"
    os.mkfifo(fifo)
    cache = tmp_path / "newcache"
    cache.mkdir()
    (cache / "job.txt").write_text("new")
    bounded(lambda: instance_state.promote_cache(root, instance, cache), release=lambda: unblock_fifo(fifo))


def test_the_cache_rewrite_of_a_state_whose_manifest_is_no_longer_valid_when_it_is_opened_writes_nothing(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state_with_kinds(root, instance, ["nginx", "cache"], tmp_path)
    escape = final.parent / "x"
    escape.mkdir()
    real = instance_state.read_manifest_checked
    reads = []

    def read(directory):
        manifest, failure = real(directory)
        reads.append(directory)
        return (manifest if len(reads) == 1 or manifest is None else {**manifest, "kinds": ["nginx", "../x"]}), failure

    monkeypatch.setattr(instance_state, "read_manifest_checked", read)
    before = (final / "MANIFEST.json").read_bytes()
    # The second read is the one `open_state` makes of the directory it opened: a manifest that names a path is no state, so there is nothing to rewrite and nothing a restore would read.
    assert instance_state.forget_cache(root, instance) is True
    assert (final / "MANIFEST.json").read_bytes() == before, "a state whose manifest names a path is never rewritten"
    assert escape.exists() and not list(final.glob("*.tmp"))
