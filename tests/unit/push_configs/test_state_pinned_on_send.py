"""A restore sends what it CHECKED, not what the path points to by the time the bytes are read.

`_restore_accepted_files` checked the state and every kind, then sent them one after the other, and `ApiCaller.send_files` archived `realpath(path)`: a kind
directory, or the per-instance state directory, replaced by a link between the check and the send was followed, and the link's target was uploaded to the
instance (proven live: VPS-LIVE-4 check 8). The state is now opened once, with `O_NOFOLLOW`, and every kind is archived through the descriptors that were
checked. The swap is made here by a hook that runs after the checks and before the first send (`_push_configs` carries the first send of a restore), so
nothing depends on timing; the archives are built by the real `ApiCaller.send_files` and the test reads what they hold, link targets included.
"""

import os
import shutil
import socket
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

import pytest

from test_state_read_validation import ENDPOINTS, KINDS, VICTIM, _errors, _warnings, everything_sent, restore  # noqa: F401

BAIT_NAME = "BAIT-NAME-THAT-MUST-NOT-APPEAR-IN-AN-ARCHIVE"


def members_of(archive_bytes: bytes) -> dict:
    """The same shape `Archives` records: name -> bytes of a file, the target of a link, None for a directory."""
    with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:gz") as archive:
        return {m.name: (archive.extractfile(m).read() if m.isfile() else (m.linkname if m.issym() else None)) for m in archive.getmembers()}


def reference(path: Path) -> dict:
    """What `send_files` built before this change for an untouched directory: `tf.add(realpath(path), arcname=".")`."""
    buffer = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer, compresslevel=3) as tf:
        tf.add(os.path.realpath(path), arcname=".")
    return members_of(buffer.getvalue())


def _bait_directory(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "secret.txt").write_text(VICTIM)
    (root / "variables.env").write_text(VICTIM)
    (root / BAIT_NAME).write_text(VICTIM)
    return root


def _bait_state(state: Path, destination: Path) -> Path:
    """A copy of the state of the instance in which every file says VICTIM and every kind holds a bait name: valid, and the same identity."""
    shutil.copytree(state, destination, symlinks=True)
    for kind_directory in [p for p in destination.iterdir() if p.is_dir()]:
        for file in [p for p in kind_directory.rglob("*") if p.is_file()]:
            file.write_text(VICTIM)
        (kind_directory / BAIT_NAME).write_text(VICTIM)
    return destination


def _no_bait(sent, *, bait_paths=()):
    blob = everything_sent(sent)
    assert VICTIM.encode() not in blob
    assert BAIT_NAME.encode() not in blob
    for path in bait_paths:
        assert str(path).encode() not in blob, f"the name of the bait {path} is in an archive"


@pytest.fixture
def swapping(restore, monkeypatch, tmp_path):  # noqa: F811
    """`restore`, with a hook that runs once after the checks and right before the first send of the restore."""
    push, instance, state, sent, victim = restore
    _bait_directory(victim)
    hooks = []
    real = push._push_configs

    def first_send(instances, source, *args, **kwargs):
        while hooks:
            hooks.pop()()
        return real(instances, source, *args, **kwargs)

    monkeypatch.setattr(push, "_push_configs", first_send)
    return push, instance, state, sent, victim, hooks


def _expected_before_the_swap(state: Path, expected: dict):
    """Recorded by the hook just before it swaps: what each kind held when the restore checked it."""
    for kind, endpoint in ENDPOINTS.items():
        expected[endpoint] = reference(state / kind)


# ── control: nothing swapped, the archives are what they were ─────────────────────────────────────────────────────────


def test_without_a_swap_every_archive_is_what_the_old_construction_built(swapping):
    push, instance, state, sent, victim, hooks = swapping
    expected = {}
    _expected_before_the_swap(state, expected)
    assert push._restore_accepted_files(state, instance) is True
    for endpoint, members in expected.items():
        assert sent[endpoint] == members, endpoint
    assert "API_TOKEN=token-bw-1" in sent["/confs"]["./variables.env"].decode()
    assert "nginx-accepted" in sent["/confs"]["./variables.env"].decode()
    assert not _errors(push)
    assert not [w for w in _warnings(push) if "were not sent" in w and "does not list" not in w]


# ── a kind directory swapped for a link after the check ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["nginx", *KINDS])
def test_a_kind_directory_swapped_for_a_link_after_the_check_is_not_followed(swapping, kind):
    push, instance, state, sent, victim, hooks = swapping
    expected = {}

    def swap():
        _expected_before_the_swap(state, expected)
        (state / kind).rename(state / f"{kind}.aside")
        (state / kind).symlink_to(victim)

    hooks.append(swap)
    push._restore_accepted_files(state, instance)
    _no_bait(sent, bait_paths=[victim])
    for other, endpoint in ENDPOINTS.items():
        if other != kind:
            assert sent[endpoint] == expected[endpoint], endpoint
    if kind == "nginx":
        assert "nginx-accepted" in sent["/confs"]["./variables.env"].decode()
    else:
        assert sent[ENDPOINTS[kind]] == expected[ENDPOINTS[kind]], "what was checked is what is sent, even though its path now points elsewhere"


# ── the whole per-instance state directory swapped for a link to another state after the check ────────────────────────


def test_the_state_directory_swapped_for_a_link_to_a_bait_state_after_the_check_is_not_followed(swapping, tmp_path):
    push, instance, state, sent, victim, hooks = swapping
    expected = {}
    bait = _bait_state(state, tmp_path / "bait-state")

    def swap():
        _expected_before_the_swap(state, expected)
        state.rename(state.with_name(state.name + ".aside"))
        state.symlink_to(bait)

    hooks.append(swap)
    assert push._restore_accepted_files(state, instance) is True
    _no_bait(sent, bait_paths=[bait])
    for endpoint, members in expected.items():
        assert sent[endpoint] == members, endpoint
    assert "nginx-accepted" in sent["/confs"]["./variables.env"].decode()


def test_the_state_directory_swapped_for_a_real_bait_directory_after_the_check_is_not_read(swapping, tmp_path):
    """The same path now holds a different real directory: what was checked is the directory that was opened, never the path."""
    push, instance, state, sent, victim, hooks = swapping
    expected = {}
    bait = _bait_state(state, tmp_path / "bait-state")

    def swap():
        _expected_before_the_swap(state, expected)
        state.rename(state.with_name(state.name + ".aside"))
        bait.rename(state)

    hooks.append(swap)
    assert push._restore_accepted_files(state, instance) is True
    _no_bait(sent)
    for endpoint, members in expected.items():
        assert sent[endpoint] == members, endpoint


# ── a directory or a file BELOW a kind swapped for a link after the check ─────────────────────────────────────────────


def _plant_sub_tree(state: Path):
    (state / "cache" / "sub").mkdir()
    (state / "cache" / "sub" / "inner.txt").write_text("inner")


def test_a_sub_directory_swapped_for_a_link_after_the_check_is_not_followed_and_is_reported(swapping):
    push, instance, state, sent, victim, hooks = swapping
    _plant_sub_tree(state)

    def swap():
        shutil.rmtree(state / "cache" / "sub")
        (state / "cache" / "sub").symlink_to(victim)

    hooks.append(swap)
    assert push._restore_accepted_files(state, instance) is False, "a restore that left an entry out is incomplete"
    _no_bait(sent, bait_paths=[victim])
    assert sent["/cache"]["./cache.txt"] == b"cache-accepted", "the rest of the kind is still put back"
    assert not any(name.startswith("./sub") for name in sent["/cache"])
    refusals = [w for w in _warnings(push) if "cache/sub" in w]
    assert len(refusals) == 1, _warnings(push)


def test_a_file_swapped_for_a_link_to_a_file_outside_after_the_check_is_not_followed_and_is_reported(swapping):
    push, instance, state, sent, victim, hooks = swapping

    def swap():
        (state / "cache" / "cache.txt").unlink()
        (state / "cache" / "cache.txt").symlink_to(victim / "secret.txt")

    hooks.append(swap)
    assert push._restore_accepted_files(state, instance) is False
    _no_bait(sent, bait_paths=[victim])
    assert "./cache.txt" not in sent["/cache"]
    refusals = [w for w in _warnings(push) if "cache/cache.txt" in w]
    assert len(refusals) == 1, _warnings(push)


def test_a_file_swapped_for_a_fifo_after_the_check_is_not_read(swapping):
    """A FIFO is carried as the member it always was (the name, nothing else): it is never opened, so it cannot block the restore."""
    push, instance, state, sent, victim, hooks = swapping

    def swap():
        (state / "plugins" / "plug" / "plugin.json").unlink()
        os.mkfifo(state / "plugins" / "plug" / "plugin.json")

    hooks.append(swap)
    assert push._restore_accepted_files(state, instance) is True
    assert sent["/plugins"]["./plug/plugin.json"] is None


def test_a_socket_swapped_in_after_the_check_is_not_sent_and_is_reported(swapping):
    push, instance, state, sent, victim, hooks = swapping
    scratch = Path(tempfile.mkdtemp(prefix="bws"))  # the address of a unix socket is limited to ~100 bytes: bind short, rename into place
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(scratch / "s"))

    def swap():
        (state / "plugins" / "plug" / "plugin.json").unlink()
        os.rename(scratch / "s", state / "plugins" / "plug" / "plugin.json")

    hooks.append(swap)
    try:
        assert push._restore_accepted_files(state, instance) is False
    finally:
        listener.close()
        scratch.rmdir()
    assert "./plug/plugin.json" not in sent["/plugins"]
    assert len([w for w in _warnings(push) if "plugins/plug/plugin.json" in w]) == 1


def test_an_entry_refused_in_the_configuration_sends_no_configuration_at_all(swapping):
    """The configuration cannot be put back in part (as `copytree` already refused a special file in it): nothing goes to `/confs`, the other kinds do."""
    push, instance, state, sent, victim, hooks = swapping
    (state / "nginx" / "evil").symlink_to(victim)
    assert push._restore_accepted_files(state, instance) is False
    assert "/confs" not in sent
    _no_bait(sent, bait_paths=[victim])
    assert set(sent) == {*ENDPOINTS.values()}
    assert any("Failed to prepare instance-specific configuration for bw-1" in e and "nginx/evil" in e for e in _errors(push)), _errors(push)
    assert len([w for w in _warnings(push) if "nginx/evil" in w]) == 1


# ── links met inside a kind before the restore starts (item 2) ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "target",
    ["ABSOLUTE", "../../outside", "../cache-sibling", "sub/../../escape"],
    ids=["absolute", "climbs-out-of-the-kind", "sibling-of-the-kind", "dot-dot-after-a-segment"],
)
def test_a_link_planted_inside_a_kind_is_not_sent_and_is_named_once(swapping, target):
    push, instance, state, sent, victim, hooks = swapping
    (state / "cache" / "evil").symlink_to(str(victim) if target == "ABSOLUTE" else target)
    assert push._restore_accepted_files(state, instance) is False
    _no_bait(sent, bait_paths=[victim])
    assert "./evil" not in sent["/cache"]
    assert sent["/cache"]["./cache.txt"] == b"cache-accepted"
    refusals = [w for w in _warnings(push) if "cache/evil" in w]
    assert len(refusals) == 1, _warnings(push)
    assert refusals[0].count("cache/evil") == 1


def test_one_warning_names_every_refused_entry_of_the_restore(swapping):
    push, instance, state, sent, victim, hooks = swapping
    (state / "cache" / "evil").symlink_to(victim)
    (state / "plugins" / "evil2").symlink_to(victim)
    assert push._restore_accepted_files(state, instance) is False
    refusals = [w for w in _warnings(push) if "cache/evil" in w or "plugins/evil2" in w]
    assert len(refusals) == 1, _warnings(push)
    assert "cache/evil" in refusals[0] and "plugins/evil2" in refusals[0]


def test_a_name_with_a_control_character_cannot_split_the_warning(swapping):
    push, instance, state, sent, victim, hooks = swapping
    (state / "cache" / "ev\nil\x1b[31m").symlink_to(victim)
    assert push._restore_accepted_files(state, instance) is False
    refusals = [w for w in _warnings(push) if "cache/ev" in w]
    assert len(refusals) == 1
    assert "\n" not in refusals[0] and "\x1b" not in refusals[0]


def test_a_relative_link_that_stays_inside_its_kind_is_still_sent_as_a_link(swapping):
    """Let's Encrypt keeps `live/<name>/fullchain.pem -> ../../archive/<name>/fullchain1.pem` in the cache: a state our own writers produce."""
    push, instance, state, sent, victim, hooks = swapping
    le = state / "cache" / "letsencrypt" / "etc"
    (le / "archive" / "example.org").mkdir(parents=True)
    (le / "archive" / "example.org" / "fullchain1.pem").write_text("CERT")
    (le / "live" / "example.org").mkdir(parents=True)
    (le / "live" / "example.org" / "fullchain.pem").symlink_to("../../archive/example.org/fullchain1.pem")
    (le / "live" / "dangling").symlink_to("archive/missing")
    expected = reference(state / "cache")
    assert push._restore_accepted_files(state, instance) is True
    assert sent["/cache"] == expected
    assert sent["/cache"]["./letsencrypt/etc/live/example.org/fullchain.pem"] == "../../archive/example.org/fullchain1.pem"
    assert not _errors(push)
    assert not [w for w in _warnings(push) if "cache/letsencrypt" in w]


# ── descriptors are not leaked ────────────────────────────────────────────────────────────────────────────────────────


def _open_descriptors() -> int:
    return len(os.listdir("/proc/self/fd"))


@pytest.mark.parametrize("outcome", ["sent", "refused-link", "unreadable-state"])
def test_the_descriptors_of_a_restore_are_closed_when_it_ends(swapping, outcome):
    push, instance, state, sent, victim, hooks = swapping
    if outcome == "refused-link":
        (state / "cache" / "evil").symlink_to(victim)
    if outcome == "unreadable-state":
        shutil.rmtree(state / "nginx")
    before = _open_descriptors()
    push._restore_accepted_files(state, instance)
    assert _open_descriptors() == before


def test_the_descriptors_are_closed_when_a_send_raises(swapping, monkeypatch):
    push, instance, state, sent, victim, hooks = swapping

    def boom(*args, **kwargs):
        raise OSError("the wire is gone")

    monkeypatch.setattr(push, "_push_one_kind", boom)
    before = _open_descriptors()
    with pytest.raises(OSError):
        push._restore_accepted_files(state, instance)
    assert _open_descriptors() == before


# ── the state is still opened without following a link at any level (the root and its parents are the image's, trusted) ─


def test_a_state_directory_that_is_a_link_is_not_opened_at_all(swapping, tmp_path):
    push, instance, state, sent, victim, hooks = swapping
    bait = _bait_state(state, tmp_path / "bait-state")
    shutil.rmtree(state)
    state.symlink_to(bait)
    assert push._restore_accepted_files(state, instance) is False
    assert sent == {}


def test_the_instances_directory_swapped_for_a_link_after_the_early_check_is_not_followed(swapping, tmp_path):
    """The directory that holds the states is a link by the time the restore opens its state: the open starts at the state root, never through it."""
    push, instance, state, sent, victim, hooks = swapping
    bait_root = tmp_path / "bait-instances"
    bait_root.mkdir()
    _bait_state(state, bait_root / state.name)
    instances = state.parent
    aside = instances.with_name("instances.aside")
    instances.rename(aside)
    instances.symlink_to(bait_root)
    assert push._restore_accepted_files(state, instance) is False
    _no_bait(sent, bait_paths=[bait_root])
    assert sent == {}


# ── FIX-TOCTOU-2: the instance's own configuration is never sent without its override, and a chained link never leaves its kind ─────────────────────────────


@pytest.fixture
def late_swapping(swapping, monkeypatch):
    """`swapping`, plus a second queue that runs right before the configuration is archived: after `variables.env` was read through the open directory."""
    push, instance, state, sent, victim, hooks = swapping
    late = []
    real = push._push_one_kind

    def before_the_configuration(api_caller, src, endpoint, *args, **kwargs):
        if endpoint == "/confs":
            while late:
                late.pop()()
        return real(api_caller, src, endpoint, *args, **kwargs)

    monkeypatch.setattr(push, "_push_one_kind", before_the_configuration)
    return push, instance, state, sent, victim, late


def _configuration_not_sent(push, sent, state):
    assert "/confs" not in sent
    assert any("Failed to prepare instance-specific configuration for bw-1" in e and "variables.env" in e for e in _errors(push)), _errors(push)
    assert set(sent) == {*ENDPOINTS.values()}


def test_a_configuration_whose_variables_file_vanished_after_it_was_read_is_not_sent(late_swapping):
    push, instance, state, sent, victim, late = late_swapping
    late.append(lambda: (state / "nginx" / "variables.env").unlink())
    assert push._restore_accepted_files(state, instance) is False
    _configuration_not_sent(push, sent, state)


def test_a_configuration_whose_variables_file_became_a_link_inside_after_it_was_read_is_not_sent(late_swapping):
    push, instance, state, sent, victim, late = late_swapping

    def swap():
        (state / "nginx" / "variables.env").unlink()
        (state / "nginx" / "variables.env").symlink_to("conf.d/default.conf")

    late.append(swap)
    assert push._restore_accepted_files(state, instance) is False
    _configuration_not_sent(push, sent, state)


def test_a_configuration_whose_variables_file_became_a_directory_after_it_was_read_is_not_sent(late_swapping):
    push, instance, state, sent, victim, late = late_swapping

    def swap():
        (state / "nginx" / "variables.env").unlink()
        (state / "nginx" / "variables.env").mkdir()

    late.append(swap)
    assert push._restore_accepted_files(state, instance) is False
    _configuration_not_sent(push, sent, state)


def test_a_configuration_whose_variables_file_is_untouched_is_sent_with_the_token(late_swapping):
    push, instance, state, sent, victim, late = late_swapping
    assert push._restore_accepted_files(state, instance) is True
    assert "API_TOKEN=token-bw-1" in sent["/confs"]["./variables.env"].decode()
    assert not _errors(push)


def test_a_link_that_leaves_its_kind_through_a_second_link_is_not_sent_and_is_named_once(swapping):
    push, instance, state, sent, victim, hooks = swapping
    (state / "cache" / "dir").mkdir()
    (state / "cache" / "dir" / "b").symlink_to("..")
    (state / "cache" / "a").symlink_to("dir/b/../x")
    assert push._restore_accepted_files(state, instance) is False
    assert "./a" not in sent["/cache"]
    assert sent["/cache"]["./dir/b"] == ".."
    refusals = [w for w in _warnings(push) if "cache/a" in w]
    assert len(refusals) == 1, _warnings(push)
