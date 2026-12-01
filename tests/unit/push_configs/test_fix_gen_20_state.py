"""FIX-GEN-20 (review round 48, items 3 and 4).

Item 4: `install_set` writes the manifest of a new generation into the directory it was built in. Staging is pinned from the moment it is made, and the installed directory must be
the one that holds the checked copy before the record is written: a staging directory swapped after the copy is never activated.

Item 3 (Rule A in the full push): once a reload was requested of a host, a put-back of its files is disk only; the record of that host stays pending.
"""

import shutil
from pathlib import Path

import pytest
from test_fix_gen_17_state import _capture
from test_promote_kinds_pinned import _pinned_cache, _state
from test_snapshot_all_kinds import _instance, _load
from test_snapshot_all_kinds import _state as _hand_state
from test_snapshot_all_kinds import _record_pushes

import instance_state

FOREIGN = "FOREIGN-PAYLOAD\n"


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()
    yield
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()


@pytest.fixture
def push(tmp_path):
    module = _load(tmp_path)
    module.CONFIRMED_SET_PATH.mkdir(parents=True)
    return module


def _swap_staging(staging: Path) -> None:
    """What a writer with the worker's uid does between the copy and the install: the built directory goes away, a whole state with another payload takes its name."""
    staging.rename(staging.with_name("moved-away"))
    (staging / "nginx").mkdir(parents=True)
    (staging / "nginx" / "variables.env").write_text(FOREIGN)


def _texts(root: Path, instance) -> str | None:
    selected = instance_state.confirmed_set(root, instance)
    return (
        None
        if selected is None
        else "".join(p.read_text() for p in sorted(selected.rglob("*")) if p.is_file() and not p.is_symlink() and p.name != "MANIFEST.json")
    )


# ── item 4: the full push promotes through a pinned staging ────────────────────────────────────────────────────────────────────────────────────────


def test_a_staging_directory_swapped_after_the_copy_is_not_activated_by_the_full_push(push):
    instance = _instance("bw-1")
    _state(push.CONFIRMED_SET_PATH, instance)
    capture = _capture(push, [instance])
    real = push._install_set

    def swap_then_install(staging, final, *args, **kwargs):
        _swap_staging(staging)
        return real(staging, final, *args, **kwargs)

    push._install_set = swap_then_install
    failed = push._remember_confirmed_set(capture, [instance], owner="owner-1")
    assert failed == [instance], "the installed directory is not the one that holds the checked copy: the host's copy is not kept"
    assert FOREIGN not in (_texts(push.CONFIRMED_SET_PATH, instance) or ""), "a swapped staging is never eligible"


# ── item 4: the round promotes through a pinned staging ────────────────────────────────────────────────────────────────────────────────────────────


def test_a_staging_directory_swapped_after_the_copy_is_not_activated_by_the_round(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    staging = final.with_name(final.name + ".new")
    tree, cache = _pinned_cache(root)
    real = instance_state._is_whole
    swapped = []

    def swap_after_the_check(directory, manifest):
        answer = real(directory, manifest)
        if Path(directory) == staging and not swapped:
            swapped.append(True)
            _swap_staging(staging)
        return answer

    instance_state._is_whole, original = swap_after_the_check, real
    try:
        owner = instance_state.Owner()
        with instance_state.state_lock(root):
            promoted = instance_state.promote_cache(root, instance, cache, owner=owner)
    finally:
        instance_state._is_whole = original
        tree.close()
    assert swapped, "the swap ran between the check and the install"
    assert promoted is False
    assert FOREIGN not in (_texts(root, instance) or "")


def test_install_set_refuses_a_staging_path_that_no_longer_names_the_pinned_directory(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    staging = final.with_name(final.name + ".new")
    (staging / "nginx").mkdir(parents=True)
    (staging / "nginx" / "variables.env").write_text("built\n")
    pinned = instance_state.open_staging(staging)
    try:
        _swap_staging(staging)
        before = sorted(p.name for p in final.parent.iterdir())
        with pytest.raises(OSError):
            instance_state.install_set(staging, final, instance, ["nginx"], "confirmed reload", pinned=pinned)
    finally:
        instance_state.os_close(pinned)
    assert sorted(p.name for p in final.parent.iterdir()) == before, "nothing was swapped in, no record was written"
    assert (final / "nginx" / "variables.env").read_text() == "nginx-accepted\n"
    assert instance_state.confirmed_set(root, instance) is not None, "the older state is untouched and still eligible"


def test_install_set_refuses_a_directory_put_at_the_state_path_between_the_rename_and_the_record(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    final = _state(root, instance)
    staging = final.with_name(final.name + ".new")
    (staging / "nginx").mkdir(parents=True)
    (staging / "nginx" / "variables.env").write_text("built\n")
    real_replace = Path.replace

    def replace_then_swap(self, target):
        moved = real_replace(self, target)
        if self == staging:  # the built directory is at the state path: a directory with the manifest that was written takes its place
            shutil.move(final, tmp_path / "moved-final")
            (final / "nginx").mkdir(parents=True)
            (final / "nginx" / "variables.env").write_text(FOREIGN)
            shutil.copy(tmp_path / "moved-final" / "MANIFEST.json", final / "MANIFEST.json")
        return moved

    monkeypatch.setattr(Path, "replace", replace_then_swap)
    with pytest.raises(OSError):
        instance_state.install_set(staging, final, instance, ["nginx"], "confirmed reload")
    monkeypatch.undo()
    assert FOREIGN not in (_texts(root, instance) or ""), "the directory that holds the checked copy is the one that was installed, or nothing is eligible"


# ── item 3: after a reload was requested, a put-back of the files does not release the record ─────────────────────────────────────────────────────


def _armed(tmp_path, hosts=("bw-1",)):
    push = _load(tmp_path)
    _record_pushes(push)
    instances = [_instance(host) for host in hosts]
    states = {instance["hostname"]: _hand_state(push, instance) for instance in instances}
    owner = instance_state.Owner()
    push._PUBLICATION_OWNER = owner
    push._begin_publications(instances, owner)
    return push, instances, states, owner


def _owner_of(push, instance):
    return instance_state.read_record_checked(instance_state.record_path(push.CONFIRMED_SET_PATH, instance))[0].owner


def test_an_undo_after_a_reload_was_requested_puts_the_files_back_but_keeps_the_record_pending(tmp_path):
    push, [one, two], states, owner = _armed(tmp_path, ("bw-1", "bw-2"))
    push._RELOAD_ISSUED = {"bw-1"}  # `POST /reload` was requested of bw-1 only
    assert push._undo_partial_push(states, [one, two]) == []
    assert _owner_of(push, one) == str(owner), "bw-1 may already run the candidate: its older generation is not what it runs"
    assert _owner_of(push, two) is None, "bw-2 was never asked to reload: the put-back of its files is the last step"


def test_an_undo_with_no_reload_requested_returns_the_record_to_plain(tmp_path):
    push, [one], states, _owner = _armed(tmp_path)
    assert not push._RELOAD_ISSUED
    assert push._undo_partial_push(states, [one]) == []
    assert _owner_of(push, one) is None
