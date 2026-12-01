"""What an operator reads when a full push refuses to go ahead, and what a restore says about the recovery copy it found.

Three log lines misled (live run on the stock images, 2026-11-27): a linked `jobs` or `misc` directory of the live cache was reported as a crash with a
traceback, a recovery copy that belongs to another instance was reported as a first install, and a directory the manifest does not list was skipped with no
word. And the reason of a refusal reached only the worker log: the run row said `Job exited with code 2`. The refusals of this series now hand their line to
the worker (`instance_state.note_refusal`), which stores it as the reason of the run.
"""

import json
import os
import shutil
from unittest.mock import Mock, patch

import pytest

import instance_state
from test_snapshot_all_kinds import Fleet, _instance, _load, _push_and_confirm
from test_state_read_validation import KINDS, VICTIM, _errors, _rewrite_manifest, _warnings, restore  # noqa: F401
from test_state_root_symlink import _startup


@pytest.fixture(autouse=True)
def _no_refusal_left_over():
    getattr(instance_state, "take_refusal", lambda: None)()
    yield
    getattr(instance_state, "take_refusal", lambda: None)()


def _startup_over(tmp_path, *, plant=None, instances=None):
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = tmp_path / "var" / "lib" / "bunkerweb" / "accepted"
    push.CACHE_PATH.mkdir(parents=True)
    if plant is not None:
        plant(push)
    code, _ = _startup(push, instances if instances is not None else [_instance("bw-1")])
    return push, code


def _link_cache_directory(plugin, tmp_path):
    def plant(push):
        foreign = tmp_path / "foreign"
        foreign.mkdir()
        (foreign / "api-server-cert.key").write_text("RETIRED KEY BEHIND A LINK")
        (push.CACHE_PATH / plugin).symlink_to(foreign)

    return plant


# ── A1: a linked plugin directory of the live cache is a refusal, not a crash ─────────────────────────────────────────


@pytest.mark.parametrize("plugin", ["jobs", "misc"])
def test_a_linked_live_cache_directory_is_one_refusal_line_with_no_crash_and_no_traceback(tmp_path, plugin):
    push, code = _startup_over(tmp_path, plant=_link_cache_directory(plugin, tmp_path))
    assert code == 2
    errors = _errors(push)
    assert len(errors) == 1, errors
    line = errors[0]
    assert line.startswith("Not pushing: "), line
    assert str(push.CACHE_PATH / plugin) in line and "symlink" in line
    assert "Replace the link with a real directory, or remove it" in line
    assert "Nothing was sent" in line and "next dispatch pushes again" in line
    assert "crashed" not in line and "Traceback" not in line and "RuntimeError" not in line
    assert not push.startup_db.get_instances.called, "no instance was contacted or even listed"


def test_both_linked_directories_are_named_in_the_one_line(tmp_path):
    def plant(push):
        foreign = tmp_path / "foreign"
        foreign.mkdir()
        for plugin in ("jobs", "misc"):
            (push.CACHE_PATH / plugin).symlink_to(foreign)

    push, code = _startup_over(tmp_path, plant=plant)
    assert code == 2
    (line,) = _errors(push)
    assert str(push.CACHE_PATH / "jobs") in line and str(push.CACHE_PATH / "misc") in line and "symlinks" in line


def test_an_unexpected_exception_in_the_same_place_still_prints_the_crash_line_and_traceback(tmp_path):
    def plant(push):
        push._purge_retired_caches = Mock(side_effect=RuntimeError("boom"))

    push, code = _startup_over(tmp_path, plant=plant)
    assert code == 2
    crashes = [line for line in _errors(push) if line.startswith("push-configs crashed: RuntimeError: boom")]
    assert len(crashes) == 1 and "Traceback" in crashes[0], _errors(push)
    assert instance_state.take_refusal() is None, "a crash is not a refusal: its reason stays the exit code"


def test_a_real_directory_is_not_refused(tmp_path):
    push, code = _startup_over(tmp_path)
    assert code is None, _errors(push)
    assert _errors(push) == []
    assert instance_state.take_refusal() is None


# ── B: the line of each refusal is handed to the worker ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("plugin", ["jobs", "misc"])
def test_the_purge_refusal_hands_its_logged_line_to_the_worker(tmp_path, plugin):
    push, code = _startup_over(tmp_path, plant=_link_cache_directory(plugin, tmp_path))
    assert code == 2
    # The row says the same without the path of the link (FIX-REASON-7); the log keeps it.
    assert instance_state.take_refusal() == (
        "Not pushing: a plugin directory of the live cache is a symbolic link, and a retired private key behind it would be captured and pushed to every instance. "
        "Nothing was sent; the next dispatch pushes again"
    )


@pytest.mark.parametrize("what", ["root", "instances"])
def test_the_state_root_refusal_hands_its_logged_line_to_the_worker(tmp_path, what):
    def plant(push):
        foreign = tmp_path / "foreign-state"
        (foreign / "instances").mkdir(parents=True)
        root = push.CONFIRMED_SET_PATH
        root.parent.mkdir(parents=True)
        if what == "root":
            root.symlink_to(foreign)
        else:
            root.mkdir(mode=0o700)
            (root / "instances").symlink_to(foreign / "instances")

    push, code = _startup_over(tmp_path, plant=plant)
    assert code == 2
    (line,) = _errors(push)
    assert line.startswith("Not pushing: ") and "is a symlink" in line
    assert instance_state.take_refusal() == (
        "Not pushing: the recovery state directory of this worker, or the directory of its instances, is a symbolic link. Nothing was sent; the next dispatch pushes again"
    )


def test_the_publication_lock_refusal_hands_its_logged_line_to_the_worker(tmp_path, monkeypatch):
    def plant(push):
        def busy(root, *args, **kwargs):
            raise instance_state.StateLockError(f"{root}.publish is still held after 600s")

        monkeypatch.setattr(instance_state, "publication_lock", busy)

    push, code = _startup_over(tmp_path, plant=plant)
    assert code == 2
    (line,) = _errors(push)
    assert line.startswith("Not pushing: another publication") and "Nothing was sent" in line
    assert instance_state.take_refusal() == (
        "Not pushing: another publication (the worker's cache push) still owns the instances (the lock was still held when the wait ran out). "
        "Nothing was sent; the next dispatch pushes again"
    )


def test_a_clean_run_hands_over_no_reason(tmp_path):
    _startup_over(tmp_path)
    assert instance_state.take_refusal() is None


def test_the_handed_line_is_bounded_and_taking_it_empties_the_slot():
    instance_state.note_refusal("x" * 5000)
    line = instance_state.take_refusal()
    assert line is not None and len(line) <= instance_state.REFUSAL_MAX_LENGTH
    assert instance_state.take_refusal() is None


# ── A2: a copy that belongs to another instance is not a first install ───────────────────────────────────────────────


def _recovery_states_for(push, instance):
    push.LOGGER.reset_mock()
    return push._recovery_states([instance])


def test_a_recovery_copy_of_another_instance_is_reported_as_what_it_is(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    _rewrite_manifest(push._confirmed_set(instance), identity=instance_state.instance_identity(_instance("bw-2")))
    assert _recovery_states_for(push, instance) == {}
    (line,) = _warnings(push)
    assert "bw-1" in line and "belongs to another instance" in line and "it is not used" in line
    assert "a first install" not in line


def test_a_hostname_registered_again_is_reported_the_same_way(tmp_path):
    push = _load(tmp_path)
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [_instance("bw-1")], "accepted")
    assert _recovery_states_for(push, _instance("bw-1", created="2027-06-01")) == {}
    (line,) = _warnings(push)
    assert "belongs to another instance" in line and "a first install" not in line


def test_no_state_at_all_keeps_the_first_install_line(tmp_path):
    push = _load(tmp_path)
    assert _recovery_states_for(push, _instance("bw-1")) == {}
    (line,) = _warnings(push)
    assert "This worker holds no recovery copy of bw-1 (a first install" in line
    assert "belongs to another instance" not in line


def test_the_instances_own_state_logs_neither(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    assert list(_recovery_states_for(push, instance)) == ["bw-1"]
    assert _warnings(push) == []


# ── A3: a directory the manifest does not list is named, once per restore ────────────────────────────────────────────


def _unlisted_warnings(push):
    return [w for w in _warnings(push) if "does not list" in w]


def test_a_directory_that_is_not_a_kind_is_named_in_one_warning(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    (state / "planted").mkdir()
    (state / "planted" / "MARKER").write_text(VICTIM)
    assert push._restore_accepted_files(state, instance) is True
    (line,) = _unlisted_warnings(push)
    assert "planted" in line and "bw-1" in line and "not sent" in line
    assert VICTIM not in line


def test_several_unlisted_directories_give_one_warning_not_one_per_directory(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    (state / "planted").mkdir()
    (state / "other").mkdir()
    (state / "pro_plugins" / "x.txt").write_text("x")
    _rewrite_manifest(state, kinds=[kind for kind in json.loads((state / "MANIFEST.json").read_text())["kinds"] if kind != "pro_plugins"])
    assert push._restore_accepted_files(state, instance) is True
    (line,) = _unlisted_warnings(push)
    assert all(name in line for name in ("planted", "other", "pro_plugins")), line
    assert "/pro_plugins" not in sent


def test_a_clean_state_logs_no_such_warning(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    assert push._restore_accepted_files(state, instance) is True
    assert _unlisted_warnings(push) == []


def test_a_listed_kind_the_state_does_not_hold_is_not_an_unlisted_directory(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    shutil.rmtree(state / "cache")
    assert push._restore_accepted_files(state, instance) is False
    assert _unlisted_warnings(push) == []


def test_the_names_in_the_warning_are_bounded(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    for index in range(40):
        (state / f"stray-{index:02d}").mkdir()
    assert push._restore_accepted_files(state, instance) is True
    (line,) = _unlisted_warnings(push)
    assert len(line) < 400 and "more" in line, line


# ── FIX-REASON-2: which entries the warning leaves out, how names are shown, and an unusable manifest is not a foreign one ──────────────────────────────────


@pytest.mark.parametrize(
    "name", ["MANIFEST.json.backup", "MANIFEST.json.tmp", "MANIFEST.jsonx", "MANIFEST.json.OLD", f"MANIFEST.json.{'a' * 32}.tmp.bak", "MANIFEST.json.xyz.tmp"]
)
@pytest.mark.parametrize("as_directory", [True, False])
def test_an_entry_that_only_starts_like_the_manifest_is_named(restore, name, as_directory):  # noqa: F811
    push, instance, state, sent, _victim = restore
    (state / name).mkdir() if as_directory else (state / name).write_text("x")
    assert push._restore_accepted_files(state, instance) is True
    (line,) = _unlisted_warnings(push)
    assert name in line


def test_the_manifest_itself_is_not_named(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    assert push._restore_accepted_files(state, instance) is True
    assert _unlisted_warnings(push) == []
    assert instance_state.unlisted_entries(state, json.loads((state / "MANIFEST.json").read_text())) == []


def test_the_temporary_manifest_the_writer_leaves_is_not_named(restore):  # noqa: F811
    """Driven from the writer: `forget_cache` writes `<manifest>.<uuid4 hex>.tmp` and renames it over the manifest; stop the rename and the temporary stays."""
    push, instance, state, sent, _victim = restore
    real_replace = os.replace
    with patch.object(os, "replace", lambda source, target, **kwargs: None if str(source).endswith(".tmp") else real_replace(source, target, **kwargs)):
        instance_state.forget_cache(push.CONFIRMED_SET_PATH, instance)
    left = [entry.name for entry in state.iterdir() if entry.name.endswith(".tmp")]
    assert len(left) == 1 and left[0].startswith("MANIFEST.json."), left
    assert instance_state.unlisted_entries(state, json.loads((state / "MANIFEST.json").read_text())) == []


def test_a_name_with_control_characters_is_one_log_line(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    nasty = "a\nb\rc\x1bd\te f"
    (state / nasty).mkdir()
    assert push._restore_accepted_files(state, instance) is True
    (line,) = _unlisted_warnings(push)
    assert len(line.splitlines()) == 1, repr(line)
    assert all(char.isprintable() for char in line), repr(line)
    assert "\\n" in line and "\\r" in line and "\\x1b" in line and "\\t" in line


def test_a_plain_name_is_shown_as_it_is(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    (state / "plugin é-1.d").mkdir()
    assert push._restore_accepted_files(state, instance) is True
    (line,) = _unlisted_warnings(push)
    assert "plugin é-1.d" in line


def test_the_names_stay_bounded_when_they_are_escaped(restore):  # noqa: F811
    push, instance, state, sent, _victim = restore
    for index in range(40):
        (state / f"stray\n{index:02d}").mkdir()
    assert push._restore_accepted_files(state, instance) is True
    (line,) = _unlisted_warnings(push)
    assert len(line.splitlines()) == 1 and "and 35 more" in line, line


def _corrupt_manifest(push, instance, text):
    directory = push._confirmed_set(instance)
    assert directory is not None
    (directory / "MANIFEST.json").write_text(text)


@pytest.mark.parametrize(
    "text",
    [
        "{}",
        json.dumps({"kinds": ["nginx"], "identity": 5}),
        json.dumps({"kinds": ["nginx"], "identity": None}),
        json.dumps({"kinds": ["nginx"], "identity": ["bw-1|2026-01-01"]}),
        json.dumps({"kinds": ["nginx"], "identity": ""}),
        json.dumps({"kinds": ["nginx"], "identity": "no separator"}),
        "{not json",
        "[]",
        "[1, 2]",
        '"bw-1|2026-01-01"',
    ],
    ids=["empty-object", "int-identity", "null-identity", "list-identity", "empty-identity", "no-separator", "invalid-json", "empty-list", "list", "string"],
)
def test_a_manifest_without_a_usable_identity_is_unusable_not_foreign(tmp_path, text):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    _corrupt_manifest(push, instance, text)
    assert _recovery_states_for(push, instance) == {}
    (line,) = _warnings(push)
    assert "bw-1" in line and "unreadable" in line and "not used" in line and "push goes ahead" in line, line
    assert "belongs to another instance" not in line and "a first install" not in line


def test_an_empty_manifest_is_not_foreign_for_the_helper_either(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    _corrupt_manifest(push, instance, "{}")
    assert instance_state.foreign_state(push.CONFIRMED_SET_PATH, instance) is False
    assert instance_state.unusable_state(push.CONFIRMED_SET_PATH, instance) is True


def test_a_valid_identity_that_differs_is_still_foreign(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    _rewrite_manifest(push._confirmed_set(instance), identity=instance_state.instance_identity(_instance("bw-2")))
    assert instance_state.foreign_state(push.CONFIRMED_SET_PATH, instance) is True
    assert instance_state.unusable_state(push.CONFIRMED_SET_PATH, instance) is False
    assert _recovery_states_for(push, instance) == {}
    (line,) = _warnings(push)
    assert "belongs to another instance" in line and "unreadable" not in line


def test_no_state_is_neither_foreign_nor_unusable(tmp_path):
    push = _load(tmp_path)
    assert instance_state.foreign_state(push.CONFIRMED_SET_PATH, _instance("bw-1")) is False
    assert instance_state.unusable_state(push.CONFIRMED_SET_PATH, _instance("bw-1")) is False


def test_the_instances_own_state_is_neither_foreign_nor_unusable(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    assert instance_state.foreign_state(push.CONFIRMED_SET_PATH, instance) is False
    assert instance_state.unusable_state(push.CONFIRMED_SET_PATH, instance) is False


def test_a_manifest_that_is_a_link_is_unusable(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "accepted")
    directory = push._confirmed_set(instance)
    (directory / "MANIFEST.json").unlink()
    (directory / "MANIFEST.json").symlink_to(tmp_path / "elsewhere.json")
    assert _recovery_states_for(push, instance) == {}
    (line,) = _warnings(push)
    assert "unreadable" in line and "belongs to another instance" not in line
