"""The per-instance recovery state works on the layout every container image ships: `/var/lib/bunkerweb` is a symlink to `/data/lib`.

The component images run `ln -s /data/lib /var/lib/bunkerweb`, and `instance_state.STATE_ROOT` lives below it. `cache_restore.write_atomic`
refuses a path with a symlink ancestor, so the first `push-configs` of every Docker stack died writing the capture's `variables.env`
(`Cache path traverses a symlink: /var/lib/bunkerweb/accepted/.capture-<id>/nginx/<host>/variables.env`) and no configuration ever reached
the instance. The unit harness hid it twice over: it uses temporary directories with no symlink, and it replaces `_write_atomic` by a plain
`write_bytes`. These tests build the image layout in a temporary directory (a real `data/lib`, a symlink standing for `/var/lib/bunkerweb`,
the state root below it) and run the REAL `write_atomic`.

Two groups. The end-to-end ones go through the capture write and fail on the code as found. The guards (locks, state modes, promotion) do not
touch `_check_path`: they pass on the code as found and pin that the rest of the state machinery really works through the link.
"""

import json
import os
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

import cache_restore
import instance_state
from test_snapshot_all_kinds import Fleet, _instance, _load, _push_and_confirm


@pytest.fixture
def image(tmp_path, monkeypatch):
    """`<base>/var/lib/bunkerweb -> <base>/data/lib`, the state root `<link>/accepted`, and the real `cache_restore` pointed at it."""
    base = tmp_path.resolve()
    data_lib = base / "data" / "lib"
    data_lib.mkdir(parents=True)
    link = base / "var" / "lib" / "bunkerweb"
    link.parent.mkdir(parents=True)
    link.symlink_to(data_lib)
    installed = link / "accepted"
    monkeypatch.setattr(cache_restore, "STATE_ROOT", installed, raising=False)
    # raising=False: the constant is new, and the suite has to run (and fail on behaviour) against the code as found.
    monkeypatch.setattr(
        cache_restore,
        "RESOLVED_STATE_ROOT",
        cache_restore._resolved_below_parent(installed) if hasattr(cache_restore, "_resolved_below_parent") else installed,
        raising=False,
    )
    return SimpleNamespace(base=base, data_lib=data_lib, link=link, installed=installed, resolved=data_lib / "accepted")


def _push(tmp_path, image):
    """The shipped `push-configs` functions with the REAL atomic write, working on the state root behind the image link."""
    push = _load(tmp_path)
    push._write_atomic = cache_restore.write_atomic
    push.CONFIRMED_SET_PATH = image.installed
    return push


# ── end to end: the capture write, the promotion, a restore, a second push ───────────────────────────────────────────


def test_the_capture_write_of_variables_env_works_behind_the_image_link(tmp_path, image):
    push = _push(tmp_path, image)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "first")
    state = push._confirmed_set(instance)
    assert state is not None
    assert "API_TOKEN=token-bw-1" in (state / "nginx" / "variables.env").read_text(), "the instance's own credential was written into the capture"
    assert state.resolve() == image.resolved / "instances" / "bw-1", "the state lives on the volume behind the link"
    assert image.link.is_symlink(), "the image layout itself is untouched"


def test_the_capture_directory_is_owner_only_behind_the_link(tmp_path, image):
    push = _push(tmp_path, image)
    capture = push._new_capture()
    for directory in (image.resolved, image.resolved / "instances", capture, capture / "nginx", capture / "shared"):
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700, directory


def test_a_restore_ships_the_state_read_behind_the_image_link(tmp_path, image):
    push = _push(tmp_path, image)
    instance = _instance("bw-1")
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, [instance], "accepted")
    fleet.received["bw-1"].clear()
    assert push._restore_accepted_files(push._confirmed_set(instance), instance) is True
    sent = fleet.received["bw-1"]
    assert "nginx-accepted" in sent["/confs"]["variables.env"] and "API_TOKEN=token-bw-1" in sent["/confs"]["variables.env"]
    assert sent["/cache"] == {"cache.txt": "cache-accepted"}
    assert sent["/custom_configs"] == {"http/mine.conf": "custom-accepted"}


def test_a_second_push_replaces_the_state_and_the_sweep_leaves_it_alone(tmp_path, image):
    push = _push(tmp_path, image)
    instance = _instance("bw-1")
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, [instance], "one")
    push._forget_legacy_state()
    assert push._confirmed_set(instance) is not None, "the sweep of the root keeps a whole state"
    _push_and_confirm(push, tmp_path, fleet, [instance], "two")
    push._forget_legacy_state()
    state = push._confirmed_set(instance)
    assert "nginx-two" in (state / "nginx" / "variables.env").read_text() and (state / "cache" / "cache.txt").read_text() == "cache-two"
    assert not [p for p in image.resolved.iterdir() if p.name.startswith(".capture")], "no capture is left behind"


# ── guards: what never went through `_check_path` and must keep working through the link ────────────────────────────


def test_both_locks_beside_the_state_work_behind_the_image_link(image):
    for take, name in ((instance_state.state_lock, "accepted.lock"), (instance_state.publication_lock, "accepted.publish")):
        with take(image.installed):
            assert (image.data_lib / name).is_file(), "the lock file is created beside the state, on the volume"
            assert stat.S_IMODE((image.data_lib / name).stat().st_mode) == 0o600
            with pytest.raises(instance_state.StateLockError, match="still held"):
                with take(image.installed, timeout=0.2, poll=0.02):
                    pass
        with take(image.installed, timeout=0.2):
            pass  # released with its holder


def test_a_capture_is_protected_from_the_sweep_while_its_writer_lives_behind_the_image_link(image):
    with instance_state.state_lock(image.installed):
        capture = instance_state.open_capture(image.installed, "cache")
    assert instance_state.capture_is_live(capture.path)
    with instance_state.state_lock(image.installed):
        instance_state.sweep_root(image.installed)
    assert capture.path.is_dir(), "a live capture survives the sweep"
    capture.release()
    with instance_state.state_lock(image.installed):
        instance_state.sweep_root(image.installed)
    assert not capture.path.exists()


# ── the path check: what is trusted, and what is still refused ────────────────────────────────────────────────────────


def test_the_state_root_is_resolved_below_its_parent_only(image, tmp_path):
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    image.resolved.symlink_to(outside)  # `accepted` itself replaced by a link: the indirection trusted is the parent's, never this one
    assert cache_restore._resolved_below_parent(image.installed) == image.resolved


def test_the_module_resolves_the_state_root_it_imports_below_its_parent_at_import(image, tmp_path):
    """The constant itself, as the module computes it when it is imported on an image: a fresh interpreter, `instance_state.STATE_ROOT` set first."""
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    code = (
        "import sys, json; sys.path[:0] = json.loads(sys.argv[1])\n"
        "from pathlib import Path\n"
        "import instance_state\n"
        "instance_state.STATE_ROOT = Path(sys.argv[2])\n"
        "import cache_restore\n"
        "print(cache_restore.STATE_ROOT, cache_restore.RESOLVED_STATE_ROOT, sep=chr(10))\n"
    )
    answer = subprocess.run([sys.executable, "-I", "-c", code, json.dumps(sys.path), str(image.installed)], capture_output=True, text=True, check=True)
    assert answer.stdout.split() == [str(image.installed), str(image.resolved)]
    image.resolved.symlink_to(outside)  # and `accepted` itself as a link is not followed at import either
    answer = subprocess.run([sys.executable, "-I", "-c", code, json.dumps(sys.path), str(image.installed)], capture_output=True, text=True, check=True)
    assert answer.stdout.split() == [str(image.installed), str(image.resolved)]


def test_a_write_below_the_installed_state_root_lands_on_the_volume(image):
    target = image.installed / ".capture-a" / "nginx" / "bw-1" / "variables.env"
    cache_restore.write_atomic(target, b"API_TOKEN=x\n")
    assert (image.resolved / ".capture-a" / "nginx" / "bw-1" / "variables.env").read_bytes() == b"API_TOKEN=x\n"
    cache_restore.write_atomic(image.resolved / ".capture-a" / "again", b"y")  # the already-resolved spelling works too
    assert (image.resolved / ".capture-a" / "again").read_bytes() == b"y"


def test_a_symlinked_directory_below_the_state_root_is_still_refused(image, tmp_path):
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    (image.resolved / ".capture-a").mkdir(parents=True)
    (image.resolved / ".capture-a" / "nginx").symlink_to(outside)
    for spelling in (image.installed, image.resolved):
        with pytest.raises(ValueError, match="symlink"):
            cache_restore.write_atomic(spelling / ".capture-a" / "nginx" / "variables.env", b"API_TOKEN=x\n")
    assert list(outside.iterdir()) == [], "nothing was written through the planted link"


def test_a_symlinked_file_below_the_state_root_is_still_refused(image, tmp_path):
    victim = tmp_path.resolve() / "victim"
    victim.write_text("keep")
    (image.resolved / ".capture-a").mkdir(parents=True)
    (image.resolved / ".capture-a" / "variables.env").symlink_to(victim)
    with pytest.raises(ValueError, match="symlink"):
        cache_restore.write_atomic(image.installed / ".capture-a" / "variables.env", b"API_TOKEN=x\n")
    assert victim.read_text() == "keep"


def test_a_state_root_replaced_by_a_link_to_elsewhere_is_refused(image, tmp_path):
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    image.resolved.symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        cache_restore.write_atomic(image.installed / ".capture-a" / "variables.env", b"API_TOKEN=x\n")
    assert list(outside.iterdir()) == []


def test_dot_dot_is_still_refused_in_both_spellings(image):
    for spelling in (image.installed, image.resolved):
        with pytest.raises(ValueError, match="Invalid cache path"):
            cache_restore.write_atomic(spelling / "a" / ".." / "b", b"x")


def test_the_trust_covers_the_state_root_and_nothing_beside_it(image, tmp_path):
    for sibling in (image.link / "other", image.link / "accepted-other"):
        with pytest.raises(ValueError, match="symlink"):
            cache_restore.write_atomic(sibling / "f", b"x")
    elsewhere = tmp_path.resolve() / "elsewhere"
    (tmp_path.resolve() / "real").mkdir()
    elsewhere.symlink_to(tmp_path.resolve() / "real")
    with pytest.raises(ValueError, match="symlink"):
        cache_restore.write_atomic(elsewhere / "f", b"x")
    assert not (image.data_lib / "other").exists() and not (tmp_path.resolve() / "real" / "f").exists()


def test_the_state_root_itself_is_not_a_writable_target(image):
    for spelling in (image.installed, image.resolved):
        with pytest.raises(ValueError, match="Invalid cache path"):
            cache_restore.write_atomic(spelling, b"x")


def test_a_native_install_with_a_real_directory_behaves_as_before(tmp_path, monkeypatch):
    real = tmp_path.resolve() / "var" / "lib" / "bunkerweb" / "accepted"
    real.mkdir(parents=True)
    monkeypatch.setattr(cache_restore, "STATE_ROOT", real, raising=False)
    monkeypatch.setattr(
        cache_restore,
        "RESOLVED_STATE_ROOT",
        cache_restore._resolved_below_parent(real) if hasattr(cache_restore, "_resolved_below_parent") else real,
        raising=False,
    )
    cache_restore.write_atomic(real / ".capture-a" / "nginx" / "variables.env", b"API_TOKEN=x\n")
    assert (real / ".capture-a" / "nginx" / "variables.env").read_bytes() == b"API_TOKEN=x\n"
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    os.symlink(outside, real / ".capture-a" / "evil")
    with pytest.raises(ValueError, match="symlink"):
        cache_restore.write_atomic(real / ".capture-a" / "evil" / "f", b"x")
