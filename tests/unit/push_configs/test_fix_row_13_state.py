"""FIX-ROW-13: the four REQUIRED items of review round 43, the ones that live in `instance_state` and `push-configs`.

1. `promote_cache` never installs a state that lost a kind its manifest lists, nor one whose staged `nginx/variables.env` is not the regular file the readers need.
2. A put-back that notes a preparation failure of its own does not hide the fleet summary of a refused reload.
3. The invalidation after a failed promotion acts on the state directory that was verified, never on whatever the path names by then.
"""

import ast
import errno
import shutil
from pathlib import Path

import pytest
from test_promote_kinds_pinned import _pinned_cache, _state
from test_publication_exception import _flow, _run_main_flow
from test_snapshot_all_kinds import JOB_PATH, OK, _instance

import instance_state

NASTY = "/home/secret/keys/tls.key password=hunter2"


@pytest.fixture(autouse=True)
def _nothing_left_over():
    instance_state.take_refusal()
    yield
    instance_state.take_refusal()


def _manifest(state: Path) -> dict:
    return instance_state.read_manifest(state)


def _promote(tmp_path, root, instance):
    tree, pinned = _pinned_cache(root)
    failure = []
    try:
        return instance_state.promote_cache(root, instance, pinned, failure=failure), failure
    finally:
        tree.close()


# ── item 1: a listed kind that cannot be opened fails the promotion ──────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["custom_configs", "plugins", "pro_plugins"])
def test_a_listed_kind_that_cannot_be_opened_after_the_manifest_was_read_fails_the_promotion(tmp_path, monkeypatch, kind):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    real = instance_state.open_state

    def open_then_swap(*args, **kwargs):
        manifest = real(*args, **kwargs)
        shutil.rmtree(state / kind)
        (state / kind).symlink_to(decoy)  # a kind the manifest lists, swapped for a link after the state was checked
        return manifest

    monkeypatch.setattr(instance_state, "open_state", open_then_swap)
    done, failure = _promote(tmp_path, root, instance)
    assert done is False, "the promotion must not install a state without a kind the manifest lists"
    assert len(failure) == 1 and isinstance(failure[0], OSError)
    assert not (state.with_name(state.name + ".new")).exists(), "no staging directory is left"
    manifest = _manifest(state)
    assert manifest is None or "cache" not in manifest["kinds"], "the state was not replaced by one that holds the new cache"


def test_the_row_of_a_promotion_that_lost_a_kind_names_the_cause(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    real = instance_state.open_state

    def open_then_swap(*args, **kwargs):
        manifest = real(*args, **kwargs)
        shutil.rmtree(state / "custom_configs")
        return manifest

    monkeypatch.setattr(instance_state, "open_state", open_then_swap)
    done, failure = _promote(tmp_path, root, instance)
    assert done is False
    cause = instance_state.keep_failure_cause(failure[0])
    assert "custom_configs" not in cause and "/" not in cause and cause.startswith("OSError")


@pytest.mark.parametrize("damage", ["missing", "link", "directory"])
def test_a_staged_configuration_without_a_regular_variables_env_fails_the_promotion(tmp_path, monkeypatch, damage):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    real = instance_state.PinnedDirectory.copy_to

    def copy_then_damage(self, destination):
        real(self, destination)
        if self.kind == "nginx":
            target = Path(destination) / "variables.env"
            target.unlink()
            if damage == "link":
                target.symlink_to("/etc/hostname")
            elif damage == "directory":
                target.mkdir()

    monkeypatch.setattr(instance_state.PinnedDirectory, "copy_to", copy_then_damage)
    done, failure = _promote(tmp_path, root, instance)
    assert done is False, "a state whose configuration lacks a regular variables.env is no state"
    assert len(failure) == 1 and isinstance(failure[0], OSError)
    assert instance_state.confirmed_set(root, instance) is None or "cache" not in _manifest(state)["kinds"]
    assert (state / "nginx" / "variables.env").read_text() == "nginx-accepted\n", "the older configuration stays as it was"


def test_a_whole_state_still_promotes(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    done, failure = _promote(tmp_path, root, instance)
    assert done is True and failure == []
    assert sorted(_manifest(state)["kinds"]) == sorted(["nginx", "custom_configs", "plugins", "pro_plugins", "cache"])
    assert (state / "cache" / "job.txt").read_text() == "new-cache"


# ── item 3: the invalidation acts on the verified directory ──────────────────────────────────────────────────────────────────────────────────────


def _tree_listing(directory: Path) -> dict:
    return {
        path.relative_to(directory).as_posix(): (path.read_bytes() if path.is_file() and not path.is_symlink() else None)
        for path in sorted(directory.rglob("*"))
    }


def test_the_state_path_swapped_after_the_pinned_open_is_never_rewritten_by_the_cleanup(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    swapped_in = tmp_path / "swapped-in"
    shutil.copytree(state, swapped_in, symlinks=True)  # a complete, valid state of the same instance: what the old cleanup would have rewritten
    before = _tree_listing(swapped_in)

    def swap_then_fail(*_args, **_kwargs):
        state.rename(state.with_name("moved-away"))
        shutil.copytree(swapped_in, state, symlinks=True)
        raise OSError(errno.ENOSPC, NASTY)

    monkeypatch.setattr(instance_state, "install_set", swap_then_fail)
    done, failure = _promote(tmp_path, root, instance)
    assert done is False and len(failure) == 1
    assert _tree_listing(state) == before, "the directory that replaced the state was not rewritten and its cache was not removed"
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert (
        record is not None and record.owner is not None
    ), "the state at the path cannot be identified: its record stays pending, no record names the replacement"
    assert instance_state.confirmed_set(root, instance) is None, "and nothing restores from it"


def test_the_state_that_was_verified_is_still_invalidated_when_the_path_is_unchanged(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)

    def fail(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, NASTY)

    monkeypatch.setattr(instance_state, "install_set", fail)
    done, failure = _promote(tmp_path, root, instance)
    assert done is False and len(failure) == 1
    manifest = _manifest(state)
    assert "cache" not in manifest["kinds"] and "cache" in manifest["not_held"]
    assert not (state / "cache").exists(), "the older cache is not kept"
    assert (state / "nginx" / "variables.env").is_file(), "the rest of the state is still restorable"
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert (
        record is not None and record.owner is None and record.generation == manifest["generation"]
    ), "the record names the rewritten state, plain, when it could be identified"
    assert instance_state.confirmed_set(root, instance) == state


# ── item 2: the row of a refused reload is the fleet summary ─────────────────────────────────────────────────────────────────────────────────────

BAD = {"status": "error", "msg": "config check failed"}


def _refuse_then_prepare_fails(push, fails: set):
    """The first reload is refused; during the put-back that follows, the configuration of the hosts in `fails` cannot be prepared."""
    state = {"refused": False}

    def trigger(caller):
        if not state["refused"]:
            state["refused"] = True
            return False, {"bw-1": BAD, "bw-2": BAD}
        return True, {"bw-1": OK, "bw-2": OK}

    push._trigger_reload = trigger
    real = push._config_with_api_token

    def config(data, token):
        if state["refused"] and token in {f"token-{host}" for host in fails}:
            raise ValueError(NASTY)
        return real(data, token)

    push._config_with_api_token = config


@pytest.mark.parametrize(
    "fails, summary_names, put_back_names", [({"bw-2"}, "On bw-2 the last", "reloaded on bw-1,"), ({"bw-1", "bw-2"}, "On bw-1, bw-2 the last", None)]
)
def test_a_preparation_failure_inside_the_put_back_does_not_replace_the_fleet_summary(tmp_path, fails, summary_names, put_back_names):
    push, _fleet, instances, states = _flow(tmp_path)
    _refuse_then_prepare_fails(push, fails)
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    row = instance_state.take_refusal()
    assert row is not None and row.startswith("The reload failed on at least one instance."), row
    assert summary_names in row, "the hosts that could not be put back are named"
    if put_back_names:
        assert put_back_names in row
    assert "Failed to prepare" not in row
    assert "hunter2" not in row and "/home/secret" not in row
    logged = [str(call.args[0]) for call in push.LOGGER.error.call_args_list]
    assert any("Failed to prepare instance-specific configuration" in line and "hunter2" in line for line in logged), "the put-back's own note stays in the log"


def test_a_note_made_before_the_put_back_does_not_outrank_the_fleet_summary(tmp_path):
    """The row of a refused reload is always the fleet summary, whatever was noted earlier in the run."""
    push, _fleet, instances, states = _flow(tmp_path)
    push._trigger_reload = lambda caller: (False, {"bw-1": BAD, "bw-2": BAD})
    real = push._restore_from_snapshots

    def noted_first(states_, instances_):
        instance_state.note_refusal("an earlier note of this run")
        return real(states_, instances_)

    push._restore_from_snapshots = noted_first
    _run_main_flow(push, tmp_path, instances, states)
    row = instance_state.take_refusal()
    assert row is not None and row.startswith("The reload failed on at least one instance."), row


def _functions(path: Path):
    return {node.name: node for node in ast.parse(path.read_text()).body if isinstance(node, ast.FunctionDef)}


def _calls(node) -> set:
    return {
        child.func.attr if isinstance(child.func, ast.Attribute) else getattr(child.func, "id", "") for child in ast.walk(node) if isinstance(child, ast.Call)
    }


def test_every_put_back_site_of_the_job_drains_the_notes_of_its_own_work():
    """`_restore_accepted_files` reaches `_push_configs`, which notes a preparation failure: its callers drain the slot (the two that restore a note re-note it)."""
    functions = _functions(JOB_PATH)
    callers = [name for name, node in functions.items() if "_restore_accepted_files" in _calls(node) and name != "_restore_accepted_files"]
    assert sorted(callers) == ["_restore_deferred_hosts", "_restore_from_snapshots", "_undo_partial_push"]
    for name in callers:
        assert "take_refusal" in _calls(functions[name]), f"{name} leaves what its put-back noted in the slot"


def test_the_worker_put_back_sites_note_nothing_themselves():
    """The cache put-back of the worker sends a state's cache and logs: it never reaches `note_refusal`, so there is nothing of its own to drain."""
    functions = _functions(JOB_PATH.parents[4] / "worker" / "tasks.py")
    for name in ("_put_back_accepted_cache", "_keep_cache_recovery", "_stand_down_after_send"):
        assert "note_refusal" not in _calls(functions[name]), name


def test_a_state_that_is_no_longer_the_instances_own_when_it_is_opened_keeps_its_record_pending_and_is_not_rewritten(tmp_path, monkeypatch):
    """Nothing was verified (`open_state` answered None): there is no directory to act on, so the pending record is the whole answer and the state at the path is untouched."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    before = _tree_listing(state)
    monkeypatch.setattr(instance_state, "open_state", lambda *args, **kwargs: None)
    done, failure = _promote(tmp_path, root, instance)
    assert done is False and len(failure) == 1 and isinstance(failure[0], ValueError)
    assert _tree_listing(state) == before
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    assert record is not None and record.owner is not None
    assert instance_state.confirmed_set(root, instance) is None


def test_the_invalidation_uses_no_path_to_the_state_after_the_open(tmp_path, monkeypatch):
    """The cleanup reads, writes and removes below the open directory: `confirmed_set`, `read_manifest` and `write_new_file` are never asked about the state path again."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    _state(root, instance)
    asked = []
    real_confirmed, real_write = instance_state.confirmed_set, instance_state.write_new_file
    monkeypatch.setattr(instance_state, "install_set", lambda *_a, **_k: (_ for _ in ()).throw(OSError(errno.ENOSPC, NASTY)))
    tree, pinned = _pinned_cache(root)
    monkeypatch.setattr(instance_state, "confirmed_set", lambda *a, **k: (asked.append("confirmed_set"), real_confirmed(*a, **k))[1])
    monkeypatch.setattr(instance_state, "write_new_file", lambda *a, **k: (asked.append("write_new_file"), real_write(*a, **k))[1])
    try:
        # `promote_cache` itself asks `confirmed_set` once, before anything is opened; the cleanup must add nothing.
        assert instance_state.promote_cache(root, instance, pinned) is False
    finally:
        tree.close()
    assert asked == ["confirmed_set"], asked


def test_the_other_caller_of_forget_cache_keeps_its_outcome(tmp_path):
    """The round with no cache copy (`tasks._keep_cache_recovery`) calls `forget_cache`, which opens and verifies the state once (FIX-ROW-14) and gets the same outcome."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    state = _state(root, instance)
    instance_state.forget_cache(root, instance)
    manifest = _manifest(state)
    assert "cache" not in manifest["kinds"] and "cache" in manifest["not_held"] and not (state / "cache").exists()


def test_row_kind_is_the_type_and_the_errno_name_of_whatever_it_is_given():
    links = instance_state.CaptureHoldsLinks(errno.EINVAL, NASTY)
    links.names = ("marker-name", "/abs/path")
    assert instance_state.row_kind(links) == "CaptureHoldsLinks (EINVAL)"
    assert instance_state.row_kind(instance_state.CaptureChanged(errno.EINVAL, NASTY)) == "CaptureChanged (EINVAL)"
    assert instance_state.row_kind(ValueError(NASTY)) == "ValueError"
    assert instance_state.row_kind(KeyError("/x")) == "KeyError"
    assert instance_state.row_cause(ValueError(NASTY)) == "ValueError", "row_cause falls back to the same form for what it does not recognise"
    assert instance_state.row_cause(links).endswith(": marker-name, /abs/path"), "and still names the members at the sites that construct the exception"
