"""FIX-ROW-14: the two REQUIRED items of review round 44, the ones that live in `instance_state` and `push-configs`.

1. The invalidation by path (`forget_cache`) is gone: it opens and verifies the state once and acts relative to that directory (`forget_cache_in`), so a state path swapped between
   the check and the rewrite never loses another state's recovery cache.
2. An invalidation that is not certain (`forget_cache_in`, `promote_cache`, the full push) is reported to the caller, and the row says so for the affected host.
"""

import ast
import errno
import os
import shutil
from pathlib import Path

import pytest
from test_promote_kinds_pinned import _pinned_cache, _state
from test_snapshot_all_kinds import JOB_PATH, _instance, _load

import instance_state

UNMARKED = "its older copy could not be marked as out of date"
NASTY = "/home/secret/keys/tls.key password=hunter2"


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()
    yield
    for slot in (instance_state.take_refusal, instance_state.take_notice):
        slot()


def _tree(directory: Path) -> dict:
    return {p.relative_to(directory).as_posix(): (p.read_bytes() if p.is_file() and not p.is_symlink() else None) for p in sorted(directory.rglob("*"))}


def _swapped_in(state: Path, tmp_path: Path):
    """A complete, valid state of the same instance with a cache of its own, and what it holds: what the path is swapped to."""
    other = tmp_path / "swapped-in"
    shutil.copytree(state, other, symlinks=True)
    (other / "cache" / "job.txt").write_text("the cache of ANOTHER state")
    before = _tree(other)

    def swap():
        state.rename(state.with_name("moved-away"))
        shutil.copytree(other, state, symlinks=True)

    return swap, before


def _swap_at_the_rewrite(monkeypatch, swap):
    real = os.replace
    done = []

    def replace(source, destination, *args, **kwargs):
        if not done and os.fspath(destination).endswith("MANIFEST.json"):
            done.append(True)
            swap()
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)
    return done


def _pending(root, instance):
    """Whether the record of `instance` is pending (a publication owns it and nobody returned it to plain)."""
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    return record is not None and record.owner is not None


def _open(root, instance):
    return instance_state.open_state(instance_state.confirmed_set(root, instance), instance, pin=True)


# ── item 1: no invalidation by path ──────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_forget_cache_never_rewrites_a_state_that_replaced_the_one_it_verified(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    swap, before = _swapped_in(state, tmp_path)
    done = _swap_at_the_rewrite(monkeypatch, swap)
    assert instance_state.forget_cache(root, instance) is True, "the invalidation is certain: the record is pending, whatever is at the path"
    assert done
    assert _tree(state) == before
    assert _pending(root, instance), "no record names the replacement: the host stays pending"
    assert instance_state.confirmed_set(root, instance) is None


def test_forget_cache_reads_and_writes_the_state_only_through_the_directory_it_opened(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    asked = []
    for name in ("write_new_file", "read_manifest_checked"):
        real = getattr(instance_state, name)
        monkeypatch.setattr(instance_state, name, lambda *a, _real=real, _name=name, **k: (asked.append(_name), _real(*a, **k))[1])
    instance_state.forget_cache(root, instance)
    assert "write_new_file" not in asked, "no manifest is written by path"
    assert (
        asked.count("read_manifest_checked") == 3
    ), f"the manifest is read by `confirmed_set`, once by `open_state` and once to read the rewrite back through the descriptor: {asked}"


def test_forget_cache_of_a_state_that_is_no_longer_valid_when_opened_writes_nothing(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    before = _tree(state)
    monkeypatch.setattr(instance_state, "open_state", lambda *a, **k: None)
    assert instance_state.forget_cache(root, instance) is True
    assert _tree(state) == before and _pending(
        root, instance
    ), "set pending first, and nothing else written: the state could not be opened as the instance's own"


def test_forget_cache_of_an_instance_with_no_state_is_certain_and_writes_nothing(tmp_path):
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    assert instance_state.forget_cache(root, _instance("bw-1")) is True
    assert not list((root / "instances").iterdir())


def test_the_descriptor_forget_cache_opened_is_closed(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    before = len(os.listdir("/proc/self/fd"))
    instance_state.forget_cache(root, instance)
    assert len(os.listdir("/proc/self/fd")) == before


def test_no_production_caller_invalidates_by_path():
    """The by-path form is gone from the code: `forget_cache` itself is `confirmed_set`, `open_state(..., pin=True)`, then `forget_cache_in`."""
    tree = ast.parse(Path(instance_state.__file__).read_text(encoding="utf-8"))
    function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "forget_cache")
    calls = {ast.unparse(node.func) for node in ast.walk(function) if isinstance(node, ast.Call)}
    assert "forget_cache_in" in calls and "open_state" in calls
    assert not calls & {"write_new_file", "rmtree", "read_manifest", "current.joinpath", "temporary.replace"}, calls


# ── item 2: `forget_cache_in` and `promote_cache` say whether the invalidation is certain ───────────────────────────────────────────────────────


def test_an_invalidation_of_a_verified_state_that_is_still_at_the_path_is_certain(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    manifest = _open(root, instance)
    try:
        assert instance_state.forget_cache_in(root, instance, manifest) is True
    finally:
        manifest.tree.close()
    assert "cache" not in instance_state.read_manifest(state)["kinds"]


def test_a_replacement_state_at_the_path_is_not_put_in_service(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    manifest = _open(root, instance)
    swap, before = _swapped_in(state, tmp_path)
    swap()
    try:
        assert (
            instance_state.forget_cache_in(root, instance, manifest) is False
        ), "only the old directory was rewritten: the one at the path was not, and no record names it"
    finally:
        manifest.tree.close()
    assert _tree(state) == before, "the replacement was not touched"


def test_a_manifest_that_can_be_neither_rewritten_nor_removed_leaves_the_host_pending(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    real_replace, real_unlink = os.replace, os.unlink

    def refuse_replace(source, destination, *args, **kwargs):
        if os.fspath(destination).endswith("MANIFEST.json"):
            raise OSError(errno.EROFS, NASTY)
        return real_replace(source, destination, *args, **kwargs)

    def refuse_unlink(path, *args, **kwargs):
        if os.fspath(path) == "MANIFEST.json":
            raise OSError(errno.EROFS, NASTY)
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "replace", refuse_replace)
    monkeypatch.setattr(os, "unlink", refuse_unlink)
    manifest = _open(root, instance)
    assert instance_state.begin_publication(root, instance, instance_state.Owner())  # the caller's step: pending first
    try:
        assert instance_state.forget_cache_in(root, instance, manifest) is False
    finally:
        manifest.tree.close()
    assert instance_state.confirmed_set(root, instance) is None and _pending(root, instance), "the older state cannot be selected: the record stays pending"


def _promote(root, instance, unmarked):
    tree, pinned = _pinned_cache(root)
    failure = []
    try:
        return instance_state.promote_cache(root, instance, pinned, failure=failure, unmarked=unmarked), failure
    finally:
        tree.close()


def test_promote_cache_that_cannot_set_the_host_pending_attempts_nothing_and_hands_that_back(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    before = _tree(state)
    monkeypatch.setattr(instance_state, "begin_publication", lambda *_a, **_k: False)
    unmarked = []
    done, failure = _promote(root, instance, unmarked)
    assert done is False and unmarked == [True] and failure == []
    assert _tree(state) == before, "the state is left exactly as it is"


def test_promote_cache_hands_back_nothing_when_the_invalidation_is_certain(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    monkeypatch.setattr(instance_state, "install_set", lambda *_a, **_k: (_ for _ in ()).throw(OSError(errno.ENOSPC, NASTY)))
    unmarked = []
    done, _failure = _promote(root, instance, unmarked)
    assert done is False and unmarked == []


def test_a_changed_capture_is_raised_and_nothing_is_handed_back_while_the_older_cache_is_dropped(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    monkeypatch.setattr(instance_state, "install_set", lambda *_a, **_k: (_ for _ in ()).throw(instance_state.CaptureChanged(errno.EINVAL, NASTY)))
    unmarked = []
    tree, pinned = _pinned_cache(root)
    try:
        with pytest.raises(instance_state.CaptureChanged):
            instance_state.promote_cache(root, instance, pinned, unmarked=unmarked)
    finally:
        tree.close()
    assert unmarked == [] and not instance_state.holds_cache(root, instance), "the older cache is not what a restore sends"


# ── the row text ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_cause_with_the_unmarked_sentence_stays_one_bounded_line_whatever_the_cause_is():
    long_cause = "the capture held links that leave it or entries that are not regular files: " + ", ".join(f"cache/{'x' * 80}" for _ in range(5))
    cause = instance_state.unmarked_cause(long_cause)
    assert cause.endswith(UNMARKED) and len(cause) <= 200 and "\n" not in cause


def test_the_cache_notice_gives_each_host_the_consequence_of_its_own_cause():
    instance_state.track_unkept_caches([], [("bw-1", "OSError (ENOSPC)"), ("bw-2", instance_state.unmarked_cause("OSError (ENOSPC)"))])
    line = instance_state.take_notice()
    assert (
        "the recovery copy of bw-1 could not be updated with it (OSError (ENOSPC)). If a later reload is refused, the cache cannot be put back on bw-1 until the next successful push"
        in line
    )
    assert (
        f"the recovery copy of bw-2 could not be updated with it (OSError (ENOSPC); {UNMARKED}). If a later reload is refused, an older cache may be put back on bw-2"
        in line
    )
    assert len(line) <= 500


def test_the_cache_notice_of_hosts_that_are_all_certain_is_unchanged():
    instance_state.track_unkept_caches([], [("bw-1", "OSError (ENOSPC)"), ("bw-2", "OSError (ENOSPC)")])
    assert instance_state.take_notice() == (
        "The cache was applied, but the recovery copy of bw-1, bw-2 could not be updated with it (OSError (ENOSPC)). "
        "If a later reload is refused, the cache cannot be put back on bw-1, bw-2 until the next successful push"
    )


def test_the_full_push_notice_says_an_older_state_may_be_put_back_for_the_host_that_is_not_certain():
    one, two = _instance("bw-1"), _instance("bw-2")
    causes = {"bw-1": "OSError (ENOSPC)", "bw-2": instance_state.unmarked_cause("OSError (ENOSPC)")}
    instance_state.note_unkept_copies([one, two], causes)
    line = instance_state.take_notice()
    assert "there is nothing to put back on bw-1 until the next successful push" in line, line
    assert f"({'OSError (ENOSPC)'}; {UNMARKED}). If a later reload is refused, an older state may be put back on bw-2" in line, line


# ── the full push ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def push(tmp_path):
    module = _load(tmp_path)
    module.CONFIRMED_SET_PATH.mkdir(parents=True)
    return module


def _capture_with_no_configuration(push):
    capture = push.CONFIRMED_SET_PATH / ".capture-test"
    capture.mkdir()
    return capture


def _record_cannot_be_set_pending(monkeypatch):
    """A record that cannot be written as pending (a read-only volume, a full disk): every other record write is the real one."""
    real = instance_state._write_record

    def write(path, generation, owner=None):
        if owner is not None:
            raise OSError(errno.EROFS, NASTY)
        return real(path, generation, owner)

    monkeypatch.setattr(instance_state, "_write_record", write)


def test_a_confirmed_set_for_a_host_whose_record_cannot_be_set_pending_is_not_built_and_says_so(push, monkeypatch):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    before = _tree(state)
    _record_cannot_be_set_pending(monkeypatch)
    capture = _capture_with_no_configuration(push)
    failed = push._remember_confirmed_set(capture, [instance])
    assert failed == [instance]
    assert _tree(state) == before, "the host was not touched"
    line = instance_state.take_notice()
    assert line is not None and UNMARKED in line and "an older state may be put back on bw-1" in line, line
    assert any(
        "bw-1" in str(call.args[0]) and "out of date" in str(call.args[0]) for call in push.LOGGER.warning.call_args_list
    ), push.LOGGER.warning.call_args_list


def test_a_confirmed_set_that_could_not_be_built_keeps_its_line_when_the_older_state_was_removed(push):
    instance = _instance("bw-1")
    _state(push.CONFIRMED_SET_PATH, instance)
    capture = _capture_with_no_configuration(push)
    assert push._remember_confirmed_set(capture, [instance]) == [instance]
    line = instance_state.take_notice()
    assert line is not None and UNMARKED not in line and "there is nothing to put back on bw-1" in line, line
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None


def test_an_older_state_that_could_not_be_removed_is_not_eligible_instead(push, monkeypatch):
    instance = _instance("bw-1")
    state = _state(push.CONFIRMED_SET_PATH, instance)
    real = push.rmtree
    monkeypatch.setattr(push, "rmtree", lambda path, **kwargs: None if Path(path) == state else real(path, **kwargs))
    capture = _capture_with_no_configuration(push)
    assert push._remember_confirmed_set(capture, [instance]) == [instance]
    assert _pending(push.CONFIRMED_SET_PATH, instance), "the record stays pending: the older directory is on disk but no record makes it eligible"
    assert instance_state.confirmed_set(push.CONFIRMED_SET_PATH, instance) is None
    line = instance_state.take_notice()
    assert line is not None and UNMARKED not in line, "the pending record covers it: certain"


def test_a_lock_that_could_not_be_taken_and_a_record_that_could_not_be_withdrawn_say_so_in_the_full_push(push, monkeypatch):
    instance = _instance("bw-1")
    _state(push.CONFIRMED_SET_PATH, instance)
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name.endswith(".gen"):
            raise OSError(errno.EROFS, NASTY)  # the plain record cannot be removed: nothing makes the older state ineligible
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)

    def refuse(_root):
        raise instance_state.StateLockError("held elsewhere")

    monkeypatch.setattr(instance_state, "state_lock", refuse)
    capture = _capture_with_no_configuration(push)
    assert push._remember_confirmed_set(capture, [instance]) == [instance]
    line = instance_state.take_notice()
    assert line is not None and UNMARKED in line and "an older state may be put back on bw-1" in line, line
    assert any("Could not withdraw the recovery state of bw-1" in str(call.args[0]) for call in push.LOGGER.error.call_args_list)


def test_the_push_configs_job_has_no_other_invalidation_by_path():
    """Every `forget_cache` / `withdraw` / `begin_publication` of the job is accounted for: `withdraw` once (the lock failure), `begin_publication` twice (every host before the send, and the promotion), never `forget_cache`."""
    source = JOB_PATH.read_text(encoding="utf-8")
    assert "forget_cache" not in source
    assert source.count("instance_state.withdraw(") == 1, "the lock failure"
    assert source.count("instance_state.begin_publication(") == 2, "`_begin_publications` before the send, and the promotion of each host"
