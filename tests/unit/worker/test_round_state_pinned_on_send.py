"""The put-back of an accepted cache sends what it CHECKED, not what the path points to when the archive is built.

`_put_back_accepted_cache` checked the manifest and the `cache` kind, then handed `send_files` a path that it resolved when it built the archive: a
`cache` directory, or the whole per-instance state directory, replaced by a link in between was followed and its target uploaded to the instance
(the same defect as the full restore of `push-configs`, proven live in VPS-LIVE-4 check 8). The state is now opened once with `O_NOFOLLOW` and the cache
is archived through the descriptors that were checked. The swap is made by a hook that runs when `send_files` is entered, that is after every check and
before the archive is built; the archives are built by the real `ApiCaller.send_files`, link targets included, so nothing depends on timing.
"""

import os
import shutil
import tarfile
from io import BytesIO
from pathlib import Path

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import _state
from test_round_state_read_validation import VICTIM, Archives, put_back  # noqa: F401

BAIT_NAME = "BAIT-NAME-THAT-MUST-NOT-APPEAR-IN-AN-ARCHIVE"


def members_of(archive_bytes: bytes) -> dict:
    with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:gz") as archive:
        return {m.name: (archive.extractfile(m).read() if m.isfile() else (m.linkname if m.issym() else None)) for m in archive.getmembers()}


def reference(path: Path) -> dict:
    """What `send_files` built before this change: `tf.add(realpath(path), arcname=".")`."""
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        tf.add(os.path.realpath(path), arcname=".")
    return members_of(buffer.getvalue())


class Hooked(Archives):
    """The real `send_files`, preceded by whatever the test queued: the swap lands after the checks and before the archive is built."""

    def __init__(self, sent, hooks):
        super().__init__(sent)
        self.hooks = hooks

    def send_files(self, *args, **kwargs):
        while self.hooks:
            self.hooks.pop()()
        return super().send_files(*args, **kwargs)

    def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
        self.sent[url] = members_of(files["archive.tar.gz"].read())  # names, bytes and the targets of links
        return True, {}


@pytest.fixture
def swapping(put_back, monkeypatch):  # noqa: F811
    root, instance, sent, victim, run = put_back
    (victim / BAIT_NAME).write_text(VICTIM)
    hooks = []
    monkeypatch.setattr(TASKS, "_caller_for", lambda api: Hooked(sent, hooks))
    state = _state(root, instance, cache="accepted-cache")
    return root, instance, sent, victim, run, state, hooks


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


# ── control ───────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_without_a_swap_the_archive_is_what_the_old_construction_built(swapping):
    root, instance, sent, victim, run, state, hooks = swapping
    expected = reference(state / "cache")
    assert run() is True
    assert sent["/cache"] == expected
    assert not _errors()


# ── the cache directory, and the whole state directory, swapped after the check ──────────────────────────────────────


def test_a_cache_directory_swapped_for_a_link_after_the_check_is_not_followed(swapping):
    root, instance, sent, victim, run, state, hooks = swapping
    expected = reference(state / "cache")

    def swap():
        (state / "cache").rename(state / "cache.aside")
        (state / "cache").symlink_to(victim)

    hooks.append(swap)
    run()
    _no_bait(sent, victim)
    assert sent["/cache"] == expected, "what was checked is what is sent, even though its path now points elsewhere"


def test_the_state_directory_swapped_for_a_link_to_a_bait_state_after_the_check_is_not_followed(swapping, tmp_path):
    root, instance, sent, victim, run, state, hooks = swapping
    expected = reference(state / "cache")
    bait = tmp_path / "bait-state"
    shutil.copytree(state, bait, symlinks=True)
    for file in [p for p in bait.rglob("*") if p.is_file() and p.name != "MANIFEST.json"]:
        file.write_text(VICTIM)
    (bait / "cache" / BAIT_NAME).write_text(VICTIM)

    def swap():
        state.rename(state.with_name(state.name + ".aside"))
        state.symlink_to(bait)

    hooks.append(swap)
    assert run() is True
    _no_bait(sent, bait)
    assert sent["/cache"] == expected


def test_the_state_directory_swapped_for_another_real_directory_after_the_check_is_not_read(swapping, tmp_path):
    root, instance, sent, victim, run, state, hooks = swapping
    expected = reference(state / "cache")
    bait = tmp_path / "bait-state"
    shutil.copytree(state, bait, symlinks=True)
    (bait / "cache" / "job.txt").write_text(VICTIM)
    (bait / "cache" / BAIT_NAME).write_text(VICTIM)

    def swap():
        state.rename(state.with_name(state.name + ".aside"))
        bait.rename(state)

    hooks.append(swap)
    assert run() is True
    _no_bait(sent)
    assert sent["/cache"] == expected


def test_the_instances_directory_swapped_for_a_link_after_the_early_check_is_not_followed(swapping, tmp_path):
    root, instance, sent, victim, run, state, hooks = swapping
    bait_root = tmp_path / "bait-instances"
    bait_root.mkdir()
    shutil.copytree(state, bait_root / state.name, symlinks=True)
    (bait_root / state.name / "cache" / BAIT_NAME).write_text(VICTIM)
    instances = state.parent
    instances.rename(instances.with_name("instances.aside"))
    instances.symlink_to(bait_root)
    run()
    _no_bait(sent, bait_root)


# ── a directory or a file BELOW the cache swapped for a link after the check ─────────────────────────────────────────


def test_a_sub_directory_swapped_for_a_link_after_the_check_is_not_followed_and_the_put_back_is_incomplete(swapping):
    root, instance, sent, victim, run, state, hooks = swapping
    (state / "cache" / "sub").mkdir()
    (state / "cache" / "sub" / "inner.txt").write_text("inner")

    def swap():
        shutil.rmtree(state / "cache" / "sub")
        (state / "cache" / "sub").symlink_to(victim)

    hooks.append(swap)
    assert run() is False
    _no_bait(sent, victim)
    assert sent["/cache"]["./job.txt"] == b"accepted-cache"
    assert not any(name.startswith("./sub") for name in sent["/cache"])
    assert len([w for w in _warnings() if "cache/sub" in w]) == 1, _warnings()
    assert any("Could not put the last accepted cache back" in e for e in _errors())


def test_a_file_swapped_for_a_link_to_a_file_outside_after_the_check_is_not_followed(swapping):
    root, instance, sent, victim, run, state, hooks = swapping

    def swap():
        (state / "cache" / "job.txt").unlink()
        (state / "cache" / "job.txt").symlink_to(victim / "secret.txt")

    hooks.append(swap)
    assert run() is False
    _no_bait(sent, victim)
    assert "./job.txt" not in sent["/cache"]
    assert len([w for w in _warnings() if "cache/job.txt" in w]) == 1, _warnings()


# ── links met inside the cache before the put-back starts (item 2) ───────────────────────────────────────────────────


@pytest.mark.parametrize("target", ["ABSOLUTE", "../../outside", "../sibling"], ids=["absolute", "climbs-out", "sibling"])
def test_a_link_planted_inside_the_cache_is_not_sent_and_is_named_once(swapping, target):
    root, instance, sent, victim, run, state, hooks = swapping
    (state / "cache" / "evil").symlink_to(str(victim) if target == "ABSOLUTE" else target)
    assert run() is False
    _no_bait(sent, victim)
    assert "./evil" not in sent["/cache"]
    assert sent["/cache"]["./job.txt"] == b"accepted-cache"
    assert len([w for w in _warnings() if "cache/evil" in w]) == 1, _warnings()


def test_a_relative_link_that_stays_inside_the_cache_is_still_sent_as_a_link(swapping):
    root, instance, sent, victim, run, state, hooks = swapping
    live = state / "cache" / "letsencrypt" / "etc"
    (live / "archive").mkdir(parents=True)
    (live / "archive" / "fullchain1.pem").write_text("CERT")
    (live / "live").mkdir()
    (live / "live" / "fullchain.pem").symlink_to("../archive/fullchain1.pem")
    expected = reference(state / "cache")
    assert run() is True
    assert sent["/cache"] == expected
    assert sent["/cache"]["./letsencrypt/etc/live/fullchain.pem"] == "../archive/fullchain1.pem"
    assert not [w for w in _warnings() if "cache/letsencrypt" in w]


# ── descriptors ───────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("outcome", ["sent", "refused-link", "no-cache"])
def test_the_descriptors_of_a_put_back_are_closed_when_it_ends(swapping, outcome):
    root, instance, sent, victim, run, state, hooks = swapping
    if outcome == "refused-link":
        (state / "cache" / "evil").symlink_to(victim)
    if outcome == "no-cache":
        shutil.rmtree(state / "cache")
    before = len(os.listdir("/proc/self/fd"))
    run()
    assert len(os.listdir("/proc/self/fd")) == before


def test_the_descriptors_are_closed_when_the_send_raises(swapping, monkeypatch):
    root, instance, sent, victim, run, state, hooks = swapping

    class Boom(Hooked):
        def send_files(self, *args, **kwargs):
            raise OSError("the wire is gone")

    monkeypatch.setattr(TASKS, "_caller_for", lambda api: Boom(sent, hooks))
    before = len(os.listdir("/proc/self/fd"))
    assert run() is False
    assert len(os.listdir("/proc/self/fd")) == before


# ── FIX-TOCTOU-2: a chained link never leaves the cache either ───────────────────────────────────────────────────────


def test_a_link_that_leaves_the_cache_through_a_second_link_is_not_sent_and_is_named_once(swapping):
    root, instance, sent, victim, run, state, hooks = swapping
    (state / "cache" / "dir").mkdir()
    (state / "cache" / "dir" / "b").symlink_to("..")
    (state / "cache" / "a").symlink_to("dir/b/../x")
    assert run() is False
    assert "./a" not in sent["/cache"]
    assert sent["/cache"]["./dir/b"] == ".."
    assert len([w for w in _warnings() if "cache/a" in w]) == 1, _warnings()
