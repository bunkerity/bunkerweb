"""A job-driven round sends the cache copy it took when the copy was complete, not what the path of that copy names when the archive is built.

`_copy_cache_for_recovery` copies `/var/cache/bunkerweb` into a `.capture-cache-*` directory under the state root and the round sent that copy by path
(`ApiCaller.send_files` archived `realpath(path)`): the copy, or the capture directory above it, replaced by a link between the copy and the send was followed and its
target uploaded to every instance. The capture is now opened once, with `O_NOFOLLOW`, right after the copy, and the cache is archived through the descriptors that were
opened; `promote_cache` copies the same open directory into the state of each instance that confirmed. The swap is made by a hook that runs when `send_files` is
entered (after the copy, before the archive is built), the archives are built by the real `ApiCaller.send_files`, and nothing depends on timing.
"""

import os
import shutil
import tarfile
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

import instance_state
from ApiCaller import ApiCaller
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import OK, Push, _instance, _state, _write

VICTIM = "VICTIM-CONTENT-THAT-MUST-NOT-LEAVE-THE-WORKER"
BAIT_NAME = "BAIT-NAME-THAT-MUST-NOT-APPEAR-IN-AN-ARCHIVE"


def members_of(archive_bytes: bytes) -> dict:
    with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:gz") as archive:
        return {m.name: (archive.extractfile(m).read() if m.isfile() else (m.linkname if m.issym() else None)) for m in archive.getmembers()}


def reference(path: Path) -> dict:
    """What `send_files` built before this change for an untouched directory: `tf.add(realpath(path), arcname=".")`."""
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        tf.add(os.path.realpath(path), arcname=".")
    return members_of(buffer.getvalue())


class Real(ApiCaller):
    """The real `ApiCaller.send_files`, preceded by the hooks the test queued; only the wire is replaced by a recorder of what each archive holds."""

    def __init__(self, sent, hooks, hosts):
        super().__init__()
        self.sent = sent
        self.hooks = hooks
        self.apis = [Mock(endpoint=f"http://{host}:5000") for host in hosts]

    def send_files(self, path, url, **kwargs):
        while self.hooks:
            self.hooks.pop()()
        return super().send_files(path, url, **kwargs)

    def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
        self.sent[url] = members_of(files["archive.tar.gz"].read())
        return True, {}


class Round:
    """The `Push` harness of `test_job_cache_recovery`, with the real archive construction and a victim directory."""

    def __init__(self, tmp_path, monkeypatch, instances=None):
        self.instance = _instance("bw-1")
        self.push = Push(tmp_path, monkeypatch, instances or [self.instance])
        self.sent, self.hooks = {}, []
        self.victim = tmp_path / "victim"
        self.victim.mkdir()
        (self.victim / "secret.txt").write_text(VICTIM)
        (self.victim / BAIT_NAME).write_text(VICTIM)
        self.tmp_path = tmp_path
        caller = Real(self.sent, self.hooks, [i["hostname"] for i in self.push.instances])
        self.push.apis.send_files = caller.send_files
        self.expected = {}
        monkeypatch.setattr(TASKS, "_caller_for", lambda api: Real(self.sent, [], [api.endpoint.split("//")[1].split(":")[0]]))

    @property
    def capture(self) -> Path:
        found = sorted(p for p in self.push.root.iterdir() if p.name.startswith(".capture-cache-"))
        assert len(found) == 1, found
        return found[0]

    def record(self):
        self.expected["/cache"] = reference(self.capture / "cache")

    def at_the_send(self, *actions):
        def hook():
            self.record()
            for action in actions:
                action()

        self.hooks.append(hook)

    def run(self):
        self.push.run()


def _aside_and_link(path: Path, target: Path) -> None:
    path.rename(path.with_name(path.name + ".aside"))
    path.symlink_to(target)


def _blob(sent) -> bytes:
    parts = []
    for members in sent.values():
        for name, content in members.items():
            parts.append(name.encode())
            parts.append(content if isinstance(content, bytes) else str(content or "").encode())
    return b"\n".join(parts)


def _no_bait(sent, *paths):
    blob = _blob(sent)
    assert VICTIM.encode() not in blob
    assert BAIT_NAME.encode() not in blob
    for path in paths:
        assert str(path).encode() not in blob, f"the name of the bait {path} is in an archive"


def _warnings():
    return [str(call.args[0]) for call in LOGGER.warning.call_args_list]


def _errors():
    return [str(call.args[0]) for call in LOGGER.error.call_args_list]


@pytest.fixture
def rounding(tmp_path, monkeypatch):
    LOGGER.reset_mock()
    ns = Round(tmp_path, monkeypatch)
    _state(ns.push.root, ns.instance, cache="old")
    _write(ns.push.live / "sub", "inner.txt", "inner")
    return ns


# ── control ───────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_without_a_swap_the_archive_is_what_the_old_construction_built(rounding):
    ns = rounding
    ns.at_the_send()
    ns.run()
    assert ns.sent["/cache"] == ns.expected["/cache"]
    assert ns.sent["/cache"]["./job.txt"] == b"new"
    assert not _errors()
    assert not [w for w in _warnings() if "not sent" in w]


# ── the copy, or the capture above it, swapped between the copy and the send ─────────────────────────────────────────────


def test_the_cache_copy_swapped_for_a_link_before_the_send_is_not_followed(rounding):
    ns = rounding
    ns.at_the_send(lambda: _aside_and_link(ns.capture / "cache", ns.victim))
    ns.run()
    _no_bait(ns.sent, ns.victim)
    assert ns.sent["/cache"] == ns.expected["/cache"], "what was copied is what is sent, even though its path now points elsewhere"
    assert ns.push.cache_of(ns.instance) == {"job.txt": "new", "sub/inner.txt": "inner"}


def test_the_capture_moved_aside_and_replaced_by_a_link_is_not_followed(rounding):
    ns = rounding
    bait = ns.tmp_path / "bait-capture"
    _write(bait / "cache", "job.txt", VICTIM)
    _write(bait / "cache", BAIT_NAME, VICTIM)
    ns.at_the_send(lambda: _aside_and_link(ns.capture, bait))
    ns.run()
    _no_bait(ns.sent, bait)
    assert ns.sent["/cache"] == ns.expected["/cache"]


def test_the_capture_replaced_by_another_real_directory_is_not_read(rounding):
    ns = rounding
    bait = ns.tmp_path / "bait-capture"
    _write(bait / "cache", "job.txt", VICTIM)
    _write(bait / "cache", BAIT_NAME, VICTIM)

    def swap():
        capture = ns.capture
        capture.rename(capture.with_name(capture.name + ".aside"))
        bait.rename(capture)

    ns.at_the_send(swap)
    ns.run()
    _no_bait(ns.sent)
    assert ns.sent["/cache"] == ns.expected["/cache"]


# ── an entry below the copy swapped for a link ───────────────────────────────────────────────────────────────────────────


def _replace_with_link(path: Path, target: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()
    path.symlink_to(target)


@pytest.mark.parametrize("relative", ["sub", "job.txt"])
def test_an_entry_below_the_copy_swapped_for_a_link_out_of_it_is_not_sent_and_fails_the_push(rounding, relative):
    ns = rounding
    target = ns.victim / "secret.txt"
    ns.at_the_send(lambda: _replace_with_link(ns.capture / "cache" / relative, target))
    with pytest.raises(RuntimeError, match="Failed to send /var/cache/bunkerweb"):
        ns.run()
    _no_bait(ns.sent, ns.victim)
    assert not any(name.startswith(f"./{relative}") for name in ns.sent["/cache"] if relative != "job.txt") or relative == "job.txt"
    assert f"./{relative}" not in ns.sent["/cache"] or ns.sent["/cache"][f"./{relative}"] != VICTIM.encode()
    refusals = [w for w in _warnings() if f"cache/{relative}" in w]
    assert len(refusals) == 1, _warnings()
    assert "not sent" in refusals[0]
    # A push that failed promotes nothing: the state on disk is the old one, and its record stays pending (nobody put it back), so no run reads it as eligible.
    state = instance_state.set_path(ns.push.root, ns.instance)
    assert {p.relative_to(state / "cache").as_posix(): p.read_text() for p in (state / "cache").rglob("*") if p.is_file()} == {"job.txt": "old"}
    assert instance_state.read_record_checked(instance_state.record_path(ns.push.root, ns.instance))[0].owner is not None
    assert ns.push.cache_of(ns.instance) is None


def test_a_link_inside_the_cache_that_stays_inside_is_sent_as_the_link_it_is(rounding):
    ns = rounding
    ns.at_the_send(lambda: _replace_with_link(ns.capture / "cache" / "job.txt", Path("sub/inner.txt")))
    ns.run()
    assert ns.sent["/cache"]["./job.txt"] == "sub/inner.txt"
    _no_bait(ns.sent)


# ── what is promoted is what was sent ────────────────────────────────────────────────────────────────────────────────────


def test_after_a_swap_following_the_send_what_is_promoted_is_what_was_sent(rounding):
    ns = rounding

    def swap_after_the_send(*_args, **_kwargs):
        _aside_and_link(ns.capture / "cache", ns.victim)
        return True, {"bw-1": OK}

    ns.push.apis.send_to_apis = swap_after_the_send
    ns.at_the_send()
    ns.run()
    assert ns.push.cache_of(ns.instance) == {
        "job.txt": "new",
        "sub/inner.txt": "inner",
    }, "the state holds what was sent, not what the path points to afterwards"
    state = ns.push.state(ns.instance)
    assert VICTIM.encode() not in b"\n".join(p.read_bytes() for p in state.rglob("*") if p.is_file())
    assert reference(state / "cache") == ns.sent["/cache"]


def test_after_the_capture_was_replaced_by_a_link_what_is_promoted_is_what_was_sent(rounding):
    ns = rounding
    bait = ns.tmp_path / "bait-capture"
    _write(bait / "cache", "job.txt", VICTIM)

    def swap_after_the_send(*_args, **_kwargs):
        _aside_and_link(ns.capture, bait)
        return True, {"bw-1": OK}

    ns.push.apis.send_to_apis = swap_after_the_send
    ns.at_the_send()
    ns.run()
    assert ns.push.cache_of(ns.instance) == {"job.txt": "new", "sub/inner.txt": "inner"}
    assert reference(ns.push.state(ns.instance) / "cache") == ns.sent["/cache"]


def test_an_entry_that_leaves_its_directory_after_the_send_cannot_be_promoted_and_the_state_holds_no_cache(rounding):
    ns = rounding

    def swap_after_the_send(*_args, **_kwargs):
        _replace_with_link(ns.capture / "cache" / "sub", ns.victim)
        return True, {"bw-1": OK}

    ns.push.apis.send_to_apis = swap_after_the_send
    ns.at_the_send()
    ns.run()
    assert ns.push.cache_of(ns.instance) is None, "the older cache is not kept as if it were current"
    state = ns.push.state(ns.instance)
    assert state is None or VICTIM.encode() not in b"\n".join(p.read_bytes() for p in state.rglob("*") if p.is_file())


# ── descriptors ──────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_descriptors_of_a_round_are_closed_when_it_ends(rounding):
    ns = rounding
    ns.at_the_send()
    before = len(os.listdir("/proc/self/fd"))
    ns.run()
    assert len(os.listdir("/proc/self/fd")) == before


def test_the_descriptors_of_a_failed_round_are_closed_when_it_ends(rounding):
    ns = rounding
    ns.at_the_send(lambda: _replace_with_link(ns.capture / "cache" / "sub", ns.victim))
    before = len(os.listdir("/proc/self/fd"))
    with pytest.raises(RuntimeError):
        ns.run()
    assert len(os.listdir("/proc/self/fd")) == before


def test_the_capture_is_still_removed_when_the_round_ends(rounding):
    ns = rounding
    ns.at_the_send()
    ns.run()
    assert ns.push.leftovers() == []
    assert instance_state.confirmed_set(ns.push.root, ns.instance) is not None


# ── equivalence: every attribute of every member, not only names and bytes ──────────────────────────────────────────────────


def _full_members(archive_bytes: bytes) -> list:
    with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:gz") as archive:
        return [
            (m.name, m.type, m.mode, m.uid, m.gid, m.uname, m.gname, m.size, m.linkname, m.mtime, archive.extractfile(m).read() if m.isfile() else None)
            for m in archive.getmembers()
        ]


def test_the_archive_of_an_untouched_copy_equals_the_old_construction_member_by_member(rounding, monkeypatch):
    ns = rounding
    live = ns.push.live
    _write(live, "private.key", "key")
    (live / "private.key").chmod(0o600)
    _write(live / "archive" / "site", "fullchain1.pem", "pem")
    (live / "live" / "site").mkdir(parents=True)
    (live / "live" / "site" / "fullchain.pem").symlink_to("../../archive/site/fullchain1.pem")
    (live / "dangling").symlink_to("nowhere/at/all")
    (live / "empty").mkdir(mode=0o750)
    (live / "empty").chmod(0o750)
    _write(live / "ünï cödé", "fichier avec blancs.txt", "unicode")
    got = {}

    def record(self, method, url, files=None, **_kwargs):
        got[url] = _full_members(files["archive.tar.gz"].read())
        return True, {}

    monkeypatch.setattr(Real, "send_to_apis", record)
    ns.at_the_send()
    ns.run()
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        tf.add(os.path.realpath(live), arcname=".")
    assert got["/cache"] == _full_members(buffer.getvalue())


# ── FIX-TOCTOU-4, item 2: what is promoted is what was sent ───────────────────────────────────────────────────────────────────────────────────────────


def _plain_replace(path: Path, text: str) -> None:
    other = path.with_name(path.name + ".other")
    other.write_text(text)
    other.chmod(path.stat().st_mode & 0o7777)
    os.replace(other, path)


def _in_place(path: Path, text: str) -> None:
    with path.open("r+") as handle:
        handle.write(text)


CHANGES = {
    "a file added": lambda cache: _write(cache, "late.txt", "late"),
    "a file removed": lambda cache: (cache / "job.txt").unlink(),
    "a file replaced by other bytes of the same size": lambda cache: _plain_replace(cache / "job.txt", "XXX"),
    "a file rewritten in place": lambda cache: _in_place(cache / "sub" / "inner.txt", "XXXXX"),
    "a file replaced by a link inside the cache": lambda cache: ((cache / "job.txt").unlink(), (cache / "job.txt").symlink_to("nowhere-in-particular")),
    "the mode of a file changed": lambda cache: (cache / "job.txt").chmod(0o600),
}


@pytest.mark.parametrize("change", list(CHANGES))
def test_a_cache_copy_changed_after_the_send_is_not_promoted_and_the_state_holds_no_cache(rounding, change):
    ns = rounding

    def change_after_the_send(*_args, **_kwargs):
        CHANGES[change](ns.capture / "cache")
        return True, {"bw-1": OK}

    ns.push.apis.send_to_apis = change_after_the_send
    ns.at_the_send()
    ns.run()
    assert ns.push.cache_of(ns.instance) is None, "neither the cache that was sent nor the older one: the state says it holds none"
    changed = [w for w in _warnings() if "changed after it was sent" in w]
    assert len(changed) == 1, _warnings()
    assert "bw-1" in changed[0]
    manifest = instance_state.read_manifest(ns.push.state(ns.instance))
    assert "cache" in manifest["not_held"], "a restore from it reports itself incomplete"
    assert not list(ns.push.root.glob("instances/*.new")), "the staged copy is not left behind"


def test_a_cache_copy_that_is_what_was_sent_is_promoted_as_before(rounding):
    ns = rounding
    ns.at_the_send()
    ns.run()
    assert ns.push.cache_of(ns.instance) == {"job.txt": "new", "sub/inner.txt": "inner"}
    assert not [w for w in _warnings() if "after it was sent" in w]
    assert reference(ns.push.state(ns.instance) / "cache") == ns.sent["/cache"]


# ── FIX-TOCTOU-5: the cache copy installed is independent of the capture ─────────────────────────────────────────────────────────────────────────────


def _inodes(root: Path) -> set:
    return {(p.stat().st_dev, p.stat().st_ino) for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


def test_a_write_through_the_capture_between_the_copy_and_the_install_does_not_reach_the_installed_cache(rounding, monkeypatch):
    ns = rounding
    in_the_capture = set()
    scope = TASKS.promote_cache.__globals__  # the module `promote_cache` really runs in, whatever `instance_state` names after other tests reloaded it
    real = scope["install_set"]

    def write_then_install(staging, *args, **kwargs):
        cache = ns.capture / "cache"
        in_the_capture.update(_inodes(cache))
        names = sorted(p for p in cache.rglob("*") if p.is_file() and not p.is_symlink())
        with names[0].open("r+b") as handle:
            handle.write(b"REWRITTEN-AFTER-THE-COPY")
        with names[-1].open("ab") as handle:
            handle.write(b"APPENDED-AFTER-THE-COPY")
        return real(staging, *args, **kwargs)

    monkeypatch.setitem(scope, "install_set", write_then_install)
    ns.at_the_send()
    ns.run()
    assert in_the_capture, "the hook ran, between the copy and the install"
    state = ns.push.state(ns.instance)
    assert b"AFTER-THE-COPY" not in b"\n".join(p.read_bytes() for p in (state / "cache").rglob("*") if p.is_file())
    assert reference(state / "cache") == ns.sent["/cache"], "the installed cache is what the instance was sent"
    assert not (_inodes(state / "cache") & in_the_capture), "no file of the cache of the state is an inode of the capture"
