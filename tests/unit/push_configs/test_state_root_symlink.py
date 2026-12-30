"""A planted symlink as the recovery state root, or as its `instances` directory, is refused before anything behind it is read or removed.

The startup of a full push sweeps the state root (`_forget_legacy_state`), prunes the states of deleted instances
(`_forget_deleted_instances`) and then reads the states it may restore (`_recovery_states`). `is_dir()` and `iterdir()` follow a link, so
`accepted -> <an existing recovery set>` (or `accepted/instances -> ...`) had its manifest and saved configuration deleted by the sweep
before `write_atomic` refused the capture: a rejected round that destroys the last working policy (QAR Q3). The retired-cache purge
(`_purge_retired_caches`) enumerated `accepted/instances` too and ran before the publication lock refused. These run EVERY shipped statement of the
main flow, from its first line to the read of the states (`_startup_statements`, taken from the source, not picked), over a real directory
behind a link, and compare a full listing (sizes, modes and hashes) before and after; the destination holds a file the purge matches.

The image layout (`/var/lib/bunkerweb` itself a link to `/data/lib`) and the native one (real directories) both keep working.
"""

import ast
import hashlib
import json
import os
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock

import pytest

import instance_state
import push_lease
from test_snapshot_all_kinds import Fleet, _instance, _live, _load, _main_body, _push_and_confirm, _rendered

# A file the retired-cache purge removes from a recovery state's cache (`RETIRED_CACHE_PATHS`: a private key an earlier version cached).
RETIRED_IN_STATE = Path("instances", "bw-1", "cache", "jobs", "api-server-cert.key")


def listing(root: Path) -> dict:
    """Every entry below `root` (links not followed): kind, size, mode, content hash or link target."""
    entries = {}
    for directory, names, files in os.walk(root, followlinks=False):
        for name in (*names, *files):
            path = Path(directory, name)
            relative = path.relative_to(root).as_posix()
            status = path.lstat()
            if path.is_symlink():
                entries[relative] = ("link", os.readlink(path))
            elif path.is_dir():
                entries[relative] = ("dir", status.st_mode)
            else:
                entries[relative] = ("file", status.st_size, status.st_mode, hashlib.sha256(path.read_bytes()).hexdigest())
    return entries


@pytest.fixture(params=["native", "image"])
def layout(request, tmp_path):
    """Where the installed state root lives: below a real directory, or below `/var/lib/bunkerweb` -> `/data/lib` as in every image."""
    base = tmp_path.resolve()
    if request.param == "image":
        (base / "data" / "lib").mkdir(parents=True)
        parent = base / "var" / "lib" / "bunkerweb"
        parent.parent.mkdir(parents=True)
        parent.symlink_to(base / "data" / "lib")
    else:
        parent = base / "var" / "lib" / "bunkerweb"
        parent.mkdir(parents=True)
    return parent / "accepted"


def _recovery_set(tmp_path):
    """A complete recovery state root somewhere else, as a former or a foreign worker volume would leave it, plus what a sweep deletes."""
    victim = tmp_path.resolve() / "victim-state"
    push = _load(tmp_path / "victim-run")
    push.CONFIRMED_SET_PATH = victim
    push.LEGACY_STATE_PATHS = ()
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [_instance("bw-1")], "precious")
    (victim / ".capture-dead").mkdir()
    (victim / ".capture-dead" / "nginx.txt").write_text("a capture whose writer is gone")
    (victim / "stray.txt").write_text("a stray file")
    (victim / "instances" / "ghost").mkdir()
    (victim / "instances" / "ghost" / "MANIFEST.json").write_text("{}")
    (victim / "instances" / "bw-1.new").mkdir()
    (victim / "instances" / "bw-1.new" / "half.txt").write_text("a half-built set")
    (victim / "instances" / "bw-2.gen").write_text("{}")  # a record of a host that has no state here: a regular file the sweep must keep
    # What the retired-cache purge of the startup unlinks from every state it can reach (`_purge_retired_caches`).
    retired = victim / RETIRED_IN_STATE
    retired.parent.mkdir(parents=True, exist_ok=True)
    retired.write_text("RETIRED PRIVATE KEY")
    # Not owner-only on purpose: a `chmod 0700` through the link is a change the listing must be able to see.
    for directory in (victim, victim / "instances"):
        directory.chmod(0o755)
    return victim


def _startup_statements():
    """EVERY statement of the main flow from its first line to the read of the recovery states, taken from the shipped source.

    Not picked by name: a statement added (or moved) in front of the publication lock is run by these tests without anyone
    having to remember it. That is what a hand-picked list got wrong, and it left the retired-cache purge out.
    """
    body = _main_body().body
    end = next(i for i, stmt in enumerate(body) if ast.unparse(stmt).startswith("custom_configs_materialized ="))
    startup = body[:end]
    assert ast.unparse(startup[-1]).startswith("states = _recovery_states("), "the startup ends where the states are read"
    return startup


def _startup(push, instances, registered=None, broker=None):
    """The shipped startup of the main flow, run as it is: lease, change fingerprint, housekeeping, the instances, the publication lock, the states.

    The broker and the database are doubles (by default no broker, so the run goes on without coordination; with `broker`, one that grants
    the lease); everything that touches the state directory is the real code. The statements run INSIDE the shipped `try` of the main flow:
    its handlers (`except SystemExit`, `except BaseException`) and its `finally` (publication lock, capture, lease release) wrap them as in
    the job, so an exit raised by a housekeeping step is seen the way the worker sees it.
    """
    push.LEGACY_STATE_PATHS = ()
    push.sys_exit = lambda code: (_ for _ in ()).throw(SystemExit(code))
    push._redis_client = Mock(side_effect=OSError("no broker in this test")) if broker is None else Mock(return_value=broker)
    db = Mock()
    db.get_metadata.return_value = {}
    db.get_instances.return_value = instances if registered is None else registered
    db.delete_job_cache.return_value = ""
    push.Database = Mock(return_value=db)
    startup = _startup_statements()
    texts = [ast.unparse(stmt) for stmt in startup]
    # The purge is the statement a selection once left out: if a refactor moves it out of the startup, say so instead of skipping it.
    assert "_purge_retired_caches(db)" in texts and "_forget_legacy_state()" in texts, texts
    main = _main_body()
    wrapped = ast.Try(body=startup, handlers=main.handlers, orelse=[], finalbody=main.finalbody)
    module = ast.fix_missing_locations(ast.Module(body=[wrapped], type_ignores=[]))
    publication = ExitStack()
    env = push.__dict__
    env.update(publication=publication, states={}, instances=[])
    code = None
    try:
        exec(compile(module, "push-configs-startup", "exec"), env)  # noqa: S102
    except SystemExit as exit_info:
        code = exit_info.code
    finally:
        publication.close()
    push.startup_db = db
    return code, env["states"]


def _errors(push):
    return [str(call.args[0]) for call in push.LOGGER.error.call_args_list]


def test_the_startup_on_real_directories_works_and_reads_the_state_it_finds(tmp_path, layout):
    """The control: the same startup on a real state root sweeps its debris, keeps a whole state and reads it. Both layouts."""
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "kept")
    (layout / ".capture-dead").mkdir()
    code, states = _startup(push, [instance])
    assert code is None, _errors(push)
    assert not (layout / ".capture-dead").exists(), "the sweep still removes what an interrupted run left"
    assert states == {"bw-1": push._confirmed_set(instance)} and states["bw-1"] is not None
    assert _errors(push) == []


def test_the_startup_leaves_the_set_behind_a_symlinked_state_root_untouched(tmp_path, layout):
    victim = _recovery_set(tmp_path)
    layout.parent.mkdir(parents=True, exist_ok=True)
    layout.symlink_to(victim)
    before = listing(victim)
    assert before["instances/bw-1/MANIFEST.json"][0] == "file" and "stray.txt" in before
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    code, states = _startup(push, [_instance("bw-1")])
    assert listing(victim) == before, "nothing behind the link was read for deletion, removed, renamed or re-permissioned"
    assert (victim / RETIRED_IN_STATE).read_text() == "RETIRED PRIVATE KEY", "the retired-cache purge did not reach through the link"
    assert layout.is_symlink() and os.readlink(layout) == str(victim)
    assert code == 2, "the push does not go ahead on a state directory it cannot use"
    assert states == {}, "the state behind the link was not read as the recovery copy of the instance"


def test_the_startup_leaves_the_set_behind_a_symlinked_instances_directory_untouched(tmp_path, layout):
    victim = _recovery_set(tmp_path)
    layout.mkdir(mode=0o700, parents=True)
    (layout / "instances").symlink_to(victim / "instances")
    before = listing(victim)
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    code, states = _startup(push, [_instance("bw-1")])
    assert listing(victim) == before
    assert (victim / RETIRED_IN_STATE).read_text() == "RETIRED PRIVATE KEY", "the retired-cache purge did not reach through the link"
    assert (layout / "instances").is_symlink()
    assert code == 2 and states == {}


@pytest.mark.parametrize("what", ["root", "instances"])
def test_the_startup_deletes_nothing_the_retired_cache_purge_matches_behind_a_link_and_purges_nothing_else(tmp_path, layout, what):
    """The purge runs in the startup, before the publication lock: a refusal at the lock alone comes after the deletion."""
    victim = _recovery_set(tmp_path)
    if what == "root":
        layout.parent.mkdir(parents=True, exist_ok=True)
        layout.symlink_to(victim)
    else:
        layout.mkdir(mode=0o700, parents=True)
        (layout / "instances").symlink_to(victim / "instances")
    before = listing(victim)
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    code, _ = _startup(push, [_instance("bw-1")])
    assert code == 2
    assert listing(victim) == before and (victim / RETIRED_IN_STATE).is_file()
    assert len(_errors(push)) == 1, _errors(push)
    assert not push.startup_db.delete_job_cache.called, "no housekeeping ran on a refused state directory"


@pytest.mark.parametrize("what", ["root", "instances"])
def test_the_operator_gets_one_error_naming_the_path_and_the_link(tmp_path, layout, what):
    victim = _recovery_set(tmp_path)
    if what == "root":
        layout.symlink_to(victim)
        planted = layout
    else:
        layout.mkdir(mode=0o700, parents=True)
        (layout / "instances").symlink_to(victim / "instances")
        planted = layout / "instances"
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    _startup(push, [_instance("bw-1")])
    errors = _errors(push)
    assert len(errors) == 1, errors
    assert str(planted) in errors[0] and "symlink" in errors[0]
    assert "another publication" not in errors[0], "the cause is the link, not a lock another writer holds"
    assert "bw-1" not in errors[0] and "precious" not in errors[0] and "token" not in errors[0], "no content of the state and no secret in the line"


def test_nothing_is_sent_and_no_capture_is_made_when_the_state_root_is_a_link(tmp_path, layout):
    victim = _recovery_set(tmp_path)
    layout.symlink_to(victim)
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    fleet = Fleet(push, ["bw-1"])
    code, _ = _startup(push, [_instance("bw-1")])
    assert code == 2
    assert fleet.received == {"bw-1": {}}
    with pytest.raises(instance_state.StateLockError, match="symlink"):
        push._new_capture()
    assert not any(victim.glob(".capture-*/nginx/bw-1")), "no capture was written behind the link"


# ── every entry point of `instance_state` that takes the root ─────────────────────────────────────────────────────────


def _linked(tmp_path, layout, what):
    victim = _recovery_set(tmp_path)
    if what == "root":
        layout.symlink_to(victim)
    else:
        layout.mkdir(mode=0o700, parents=True)
        (layout / "instances").symlink_to(victim / "instances")
    return victim


@pytest.mark.parametrize("what", ["root", "instances"])
def test_every_way_into_the_state_refuses_a_linked_root_and_touches_nothing(tmp_path, layout, what):
    victim = _linked(tmp_path, layout, what)
    before = listing(victim)
    instance = _instance("bw-1")
    for take in (instance_state.state_lock, instance_state.publication_lock):
        with pytest.raises(instance_state.StateLockError, match="symlink"):
            with take(layout):
                pytest.fail("the body ran on a state directory behind a link")
    with pytest.raises(instance_state.StateLockError, match="symlink"):
        instance_state.ensure_state_root(layout)
    with pytest.raises(instance_state.StateLockError, match="symlink"):
        instance_state.open_capture(layout, "cache")
    owner = instance_state.Owner()
    assert instance_state.begin_publication(layout, instance, owner) is False, "no record is set pending behind the link"
    assert owner.unarmed == ["bw-1"]
    assert instance_state.restore_eligible(layout, instance, owner) is False, "no record is returned to plain behind the link"
    assert instance_state.withdraw(layout, instance) is False, "a plain record behind the link cannot be removed through it, and still makes a state eligible"
    assert listing(victim) == before


def test_a_real_root_with_a_real_instances_directory_is_accepted_in_both_layouts(layout):
    instance_state.ensure_state_root(layout)
    for take in (instance_state.state_lock, instance_state.publication_lock):
        with take(layout):
            pass
    capture = instance_state.open_capture(layout, "cache")
    capture.release()
    instance = _instance("bw-1")
    owner = instance_state.Owner()
    instance_state._write_record(instance_state.record_path(layout, instance), "g" * 32)
    assert instance_state.begin_publication(layout, instance, owner) is True
    record = instance_state.read_record_checked(instance_state.record_path(layout, instance))[0]
    assert record == instance_state.Record("g" * 32, str(owner)) and owner.unarmed == []


def test_a_root_that_does_not_exist_yet_is_created_as_before(layout):
    assert not layout.exists()
    with instance_state.state_lock(layout):
        pass
    instance_state.ensure_state_root(layout)
    assert layout.is_dir() and not layout.is_symlink() and (layout / "instances").is_dir()


# ── entries below the root: a per-instance directory, a kind, a leftover ──────────────────────────────────────────────


def test_a_symlinked_per_instance_directory_is_no_state_and_nothing_behind_it_is_changed(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    victim = _recovery_set(tmp_path) / "instances" / "bw-1"
    instance_state.ensure_state_root(root)
    set_path = instance_state.set_path(root, instance)
    set_path.symlink_to(victim)
    before = listing(victim)
    assert instance_state.confirmed_set(root, instance) is None, "a state behind a link is not read as the state of the instance"
    instance_state.forget_cache(root, instance)
    assert instance_state.promote_cache(root, instance, tmp_path) is False
    assert listing(victim) == before, "its manifest and cache were neither rewritten nor removed"
    with instance_state.state_lock(root):
        instance_state.sweep_root(root)
    assert listing(victim) == before
    assert not set_path.exists() and not set_path.is_symlink(), "the link itself is swept"


def test_a_symlinked_kind_makes_the_state_incomplete(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = root
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "one")
    state = instance_state.confirmed_set(root, instance)
    assert state is not None
    elsewhere = tmp_path / "elsewhere"
    (state / "cache").rename(elsewhere)
    (state / "cache").symlink_to(elsewhere)
    assert instance_state.confirmed_set(root, instance) is None


def test_a_symlinked_old_directory_is_not_put_back_as_the_state(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = root
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "one")
    final = instance_state.set_path(root, instance)
    real = tmp_path / "foreign-state"
    final.rename(real)
    final.with_name(final.name + ".old").symlink_to(real)
    before = listing(real)
    with instance_state.state_lock(root):
        assert instance_state.sweep_root(root) == []
    assert listing(real) == before
    assert instance_state.confirmed_set(root, instance) is None


# ── the retired-cache purge below a valid root ────────────────────────────────────────────────────────────────────────


def _purge(push, root):
    push.CONFIRMED_SET_PATH = root
    db = Mock()
    db.delete_job_cache.return_value = ""
    push._purge_retired_caches(db)


@pytest.mark.parametrize("plant", ["instance", "kind", "plugin"])
def test_the_retired_cache_purge_does_not_follow_a_link_below_a_valid_root(tmp_path, plant):
    """A per-instance directory, its `cache` or a plugin directory in it that is a link is no state of ours: the purge unlinks nothing behind it."""
    foreign = _recovery_set(tmp_path)
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    state = root / "instances" / "bw-1"
    if plant == "instance":
        state.symlink_to(foreign / "instances" / "bw-1")
        victim = foreign / "instances" / "bw-1"
    elif plant == "kind":
        state.mkdir(mode=0o700)
        (state / "cache").symlink_to(foreign / "instances" / "bw-1" / "cache")
        victim = foreign / "instances" / "bw-1" / "cache"
    else:
        (state / "cache").mkdir(mode=0o700, parents=True)
        (state / "cache" / "jobs").symlink_to(foreign / "instances" / "bw-1" / "cache" / "jobs")
        victim = foreign / "instances" / "bw-1" / "cache" / "jobs"
    before = listing(foreign)
    _purge(_load(tmp_path), root)
    assert listing(foreign) == before, "a file behind the link was unlinked"
    assert victim.is_dir() and (foreign / RETIRED_IN_STATE).read_text() == "RETIRED PRIVATE KEY"


def test_the_retired_cache_purge_still_empties_the_real_states_next_to_a_link(tmp_path):
    foreign = _recovery_set(tmp_path)
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    (root / "instances" / "bw-link").symlink_to(foreign / "instances" / "bw-1")
    real = root / "instances" / "bw-2" / "cache" / "misc"
    real.mkdir(parents=True)
    (real / "default-server-cert.key").write_text("RETIRED")
    (real / "keep.txt").write_text("kept")
    (root / "instances" / "bw-2.gen").write_text("{}")
    before = listing(foreign)
    _purge(_load(tmp_path), root)
    assert not (real / "default-server-cert.key").exists()
    assert (real / "keep.txt").read_text() == "kept"
    assert listing(foreign) == before


# ── FIX-SNAPSHOT-13: the housekeeping refusals reach the exit, and every write below the root refuses a link ─────────────


def _victim_file(tmp_path, name="victim.txt", text="PRECIOUS VICTIM CONTENT"):
    """A file OUTSIDE the state, with a mode a write through a link could not keep unnoticed."""
    path = tmp_path / name
    path.write_text(text)
    path.chmod(0o640)
    return path


def _file_state(path: Path):
    """Existence, content, size and mode of a file: what a write, a truncation or a chmod through a link would change."""
    if not path.exists():
        return None
    status = path.stat()
    return (path.read_bytes(), status.st_size, status.st_mode)


def _confirmed_state(tmp_path, root, label="one"):
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = root
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], label)
    state = instance_state.confirmed_set(root, instance)
    assert state is not None
    return push, instance, state


def _late_check(monkeypatch):
    """`check_state_root` that lets the FIRST call pass (the check at the start of the run) and checks every later one: a link planted after it."""
    real = instance_state.check_state_root
    calls = []

    def check(root):
        calls.append(root)
        if len(calls) > 1:
            real(root)

    monkeypatch.setattr(instance_state, "check_state_root", check)
    return calls


def test_a_sweep_refused_after_the_early_check_ends_the_run_and_the_purge_never_starts(tmp_path, layout, monkeypatch):
    """Outcome 1: the sweep detects a link planted after the check, and the run used to go on and run the purge against the path it just refused."""
    victim = _recovery_set(tmp_path)
    layout.parent.mkdir(parents=True, exist_ok=True)
    layout.symlink_to(victim)
    before = listing(victim)
    _late_check(monkeypatch)
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    push._purge_retired_caches = Mock(wraps=push._purge_retired_caches)
    code, _ = _startup(push, [_instance("bw-1")])
    assert code == 2, "the sweep refusal ends the run"
    assert not push._purge_retired_caches.called, "the purge never starts after a refused sweep"
    assert not push.startup_db.delete_job_cache.called
    assert listing(victim) == before and (victim / RETIRED_IN_STATE).read_text() == "RETIRED PRIVATE KEY"
    errors = _errors(push)
    assert len(errors) == 1 and str(layout) in errors[0] and "symlink" in errors[0], errors


@pytest.mark.parametrize("what", ["root", "instances"])
def test_the_sweep_and_the_prune_end_the_run_when_they_find_a_link(tmp_path, layout, what):
    """Both housekeeping handlers answer a `StateRootError` with the one refusal line and exit 2, not with a silent return."""
    victim = _linked(tmp_path, layout, what)
    before = listing(victim)
    for step in ("_forget_legacy_state", "_forget_deleted_instances"):
        push = _load(tmp_path)
        push.CONFIRMED_SET_PATH = layout
        push.LEGACY_STATE_PATHS = ()
        arguments = ([_instance("bw-9")],) if step == "_forget_deleted_instances" else ()
        with pytest.raises(SystemExit) as info:
            getattr(push, step)(*arguments)
        assert info.value.code == 2, step
        errors = _errors(push)
        assert len(errors) == 1 and "symlink" in errors[0] and errors[0].startswith("Not pushing:"), (step, errors)
        assert listing(victim) == before
    assert (victim / RETIRED_IN_STATE).is_file()


def _released(broker):
    """The keys the run asked the broker to delete, each only if it still held the run's own token."""
    return [c.args[2] for c in broker.eval.call_args_list if c.args[0] == push_lease.RELEASE_LEASE]


def test_the_wrapped_startup_exits_with_the_refusal_and_lets_go_of_the_lease(tmp_path, layout):
    """With a broker that grants the lease, a refusal inside the startup leaves through the job's own handlers and `finally`: the lease is released."""
    victim = _recovery_set(tmp_path)
    layout.parent.mkdir(parents=True, exist_ok=True)
    layout.symlink_to(victim)
    before = listing(victim)
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    broker = Mock()
    broker.set.return_value = True
    code, _ = _startup(push, [_instance("bw-1")], broker=broker)
    assert code == 2 and listing(victim) == before
    assert broker.set.called, "the lease was asked for"
    assert _released(broker) == [push.LOCK_KEY]
    assert len(_errors(push)) == 1


def test_the_wrapped_startup_on_real_directories_goes_through_with_a_lease_and_releases_it(tmp_path, layout):
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "kept")
    broker = Mock()
    broker.set.return_value = True
    code, states = _startup(push, [instance], broker=broker)
    assert code is None, _errors(push)
    assert states == {"bw-1": push._confirmed_set(instance)} and states["bw-1"] is not None
    assert _released(broker) == [push.LOCK_KEY]
    assert _errors(push) == []


@pytest.mark.parametrize("plugin", ["jobs", "misc"])
def test_a_linked_plugin_directory_in_the_live_cache_aborts_the_purge_before_anything_is_unlinked(tmp_path, plugin):
    """Outcome 2: `CACHE_PATH` may be the image's link, a plugin directory below it may not: a retired key behind it could be captured and pushed."""
    push = _load(tmp_path)
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    push.CONFIRMED_SET_PATH = root
    foreign = tmp_path / "foreign-plugin"
    foreign.mkdir()
    victim = foreign / "api-server-cert.key"
    victim.write_text("RETIRED PRIVATE KEY BEHIND A LINK")
    victim.chmod(0o600)
    push.CACHE_PATH.mkdir()
    (push.CACHE_PATH / plugin).symlink_to(foreign)
    elsewhere = push.CACHE_PATH / ("misc" if plugin == "jobs" else "jobs")
    elsewhere.mkdir()
    live = elsewhere / "api-server-cert.key"
    live.write_text("RETIRED KEY IN A REAL PLUGIN DIRECTORY")
    real_state = root / "instances" / "bw-2" / "cache" / "misc"
    real_state.mkdir(parents=True)
    state_file = real_state / "default-server-cert.key"
    state_file.write_text("RETIRED KEY IN A STATE")
    before = (_file_state(victim), _file_state(live), _file_state(state_file), listing(foreign))
    db = Mock()
    db.delete_job_cache.return_value = ""
    with pytest.raises(RuntimeError, match="symlink"):
        push._purge_retired_caches(db)
    assert (_file_state(victim), _file_state(live), _file_state(state_file), listing(foreign)) == before, "nothing was unlinked, behind the link or beside it"
    assert (push.CACHE_PATH / plugin).is_symlink()


def test_the_purge_still_empties_a_live_cache_whose_root_is_the_images_link(tmp_path):
    """The root `CACHE_PATH` is the image's link to the data volume and stays trusted: only a plugin directory below it is refused."""
    push = _load(tmp_path)
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    push.CONFIRMED_SET_PATH = root
    data = tmp_path / "data-cache"
    (data / "jobs").mkdir(parents=True)
    (data / "jobs" / "api-server-cert.key").write_text("RETIRED")
    (data / "jobs" / "keep.txt").write_text("kept")
    push.CACHE_PATH.symlink_to(data)
    db = Mock()
    db.delete_job_cache.return_value = ""
    push._purge_retired_caches(db)
    assert not (data / "jobs" / "api-server-cert.key").exists() and (data / "jobs" / "keep.txt").read_text() == "kept"


def test_a_linked_live_plugin_directory_ends_the_startup_before_the_instances_are_read(tmp_path, layout):
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = layout
    foreign = tmp_path / "foreign-plugin"
    foreign.mkdir()
    (foreign / "api-server-cert.key").write_text("RETIRED")
    push.CACHE_PATH.mkdir()
    (push.CACHE_PATH / "jobs").symlink_to(foreign)
    code, _ = _startup(push, [_instance("bw-1")])
    assert code == 2, "the run aborts like a retired file that will not delete"
    assert not push.startup_db.get_instances.called, "no instance was contacted or even listed"
    assert (foreign / "api-server-cert.key").read_text() == "RETIRED"


def test_the_live_cache_capture_never_reads_through_a_linked_plugin_directory(tmp_path):
    """What the capture and the archive would do with the linked plugin directory the purge refuses: it stays a link, its content is not copied."""
    push = _load(tmp_path)
    foreign = tmp_path / "foreign-plugin"
    foreign.mkdir()
    (foreign / "api-server-cert.key").write_text("RETIRED PRIVATE KEY")
    push.CACHE_PATH.mkdir()
    (push.CACHE_PATH / "jobs").symlink_to(foreign)
    destination = tmp_path / "capture" / "cache"
    push._capture_kind(push.CACHE_PATH, destination)
    assert (destination / "jobs").is_symlink(), "copytree(symlinks=True): the link is copied as a link"
    assert not any(path.name == "api-server-cert.key" and not path.is_symlink() for path in destination.rglob("*"))
    import tarfile
    from io import BytesIO

    with BytesIO() as buffer:
        with tarfile.open(mode="w:gz", fileobj=buffer) as archive:
            archive.add(os.path.realpath(destination), arcname=".")  # what ApiCaller.send_files does
        buffer.seek(0)
        with tarfile.open(fileobj=buffer, mode="r:gz") as archive:
            members = {member.name: member for member in archive.getmembers()}
    assert members["./jobs"].issym() and not any(name.endswith("api-server-cert.key") for name in members)


def test_the_cache_rewrite_of_a_state_through_a_planted_temporary_manifest_name_leaves_the_victim_alone(tmp_path):
    """Outcome 3: `forget_cache` rewrote the manifest through a FIXED temporary name; a link there redirected the write outside the state."""
    root = tmp_path / "accepted"
    _push, instance, state = _confirmed_state(tmp_path, root)
    victim = _victim_file(tmp_path)
    (state / "MANIFEST.json.tmp").symlink_to(victim)
    before = _file_state(victim)
    instance_state.forget_cache(root, instance)
    assert _file_state(victim) == before, "the write did not follow the link"
    manifest = instance_state.read_manifest(state)
    assert manifest is not None and "cache" not in manifest["kinds"] and "cache" in manifest["not_held"], "the manifest was replaced"
    assert not state.joinpath("cache").exists()
    assert instance_state.confirmed_set(root, instance) == state, "the state is still whole"
    assert not [
        name for name in os.listdir(state) if name.startswith("MANIFEST.json.") and name.endswith(".tmp") and not (state / name).is_symlink()
    ], "no temporary left"


def test_the_manifest_temporary_of_a_state_is_a_fresh_file_in_the_state_directory(tmp_path, monkeypatch):
    """The temporary is created exclusively under a name nobody can have planted (not a name a second run would reuse), then renamed over the manifest."""
    root = tmp_path / "accepted"
    _push, instance, state = _confirmed_state(tmp_path, root)
    seen = []
    real_replace = os.replace

    def spy(source, target, **kwargs):
        # The rename is relative to the open state directory (`src_dir_fd`): that descriptor is the state directory, never a path resolved again.
        directory = kwargs.get("src_dir_fd")
        seen.append((str(source), str(target), directory is not None and os.fstat(directory).st_ino == state.stat().st_ino))
        return real_replace(source, target, **kwargs)

    monkeypatch.setattr(os, "replace", spy)
    instance_state.forget_cache(root, instance)
    renames = [entry for entry in seen if entry[1] == "MANIFEST.json"]
    assert len(renames) == 1 and renames[0][2] and renames[0][0] != "MANIFEST.json.tmp"
    assert renames[0][0].startswith("MANIFEST.json.") and renames[0][0].endswith(".tmp") and "/" not in renames[0][0]


@pytest.mark.parametrize("plant", ["link", "dangling-link", "directory", "fifo"])
def test_a_record_path_that_is_not_a_regular_file_is_never_written_through(tmp_path, plant):
    """A link, a FIFO or a directory planted where the record goes: nothing behind it is written or created, and the record is a regular file of ours or an error, never the planted thing."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    instance_state.ensure_state_root(root)
    record = instance_state.record_path(root, instance)
    victim = _victim_file(tmp_path)
    created = tmp_path / "not-created.txt"
    if plant == "link":
        record.symlink_to(victim)
    elif plant == "dangling-link":
        record.symlink_to(created)
    elif plant == "fifo":
        os.mkfifo(record)
    else:
        record.mkdir()
    before = _file_state(victim)
    # A FIFO with a reader would let a non-blocking open succeed: only the type of what was opened refuses it.
    reader = os.open(record, os.O_RDONLY | os.O_NONBLOCK) if plant == "fifo" else None
    try:
        # What is planted is no record: there is nothing to set pending, and nothing is written behind it.
        assert instance_state.begin_publication(root, instance, instance_state.Owner()) is True
        assert _file_state(victim) == before and not created.exists()
        assert instance_state.confirmed_set(root, instance) is None
        if plant == "directory":
            with pytest.raises(OSError):
                instance_state._write_record(record, "g" * 32)
            assert record.is_dir() and not list(record.parent.glob("*.tmp")), "the temporary is removed after the failed rename"
        else:
            instance_state._write_record(record, "g" * 32)  # the NAME is replaced by a regular file; what it pointed to is never opened
            assert record.is_file() and not record.is_symlink()
    finally:
        if reader is not None:
            os.close(reader)
    assert _file_state(victim) == before
    assert not created.exists(), "a dangling link was not followed to create its target"


def test_a_record_is_a_regular_owner_only_file_replaced_by_a_rename_that_leaves_no_temporary(tmp_path):
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    instance_state.ensure_state_root(root)
    record = instance_state.record_path(root, instance)
    instance_state._write_record(record, "a" * 32)
    assert record.is_file() and not record.is_symlink() and record.stat().st_mode & 0o777 == 0o600
    assert json.loads(record.read_text()) == {"generation": "a" * 32}
    inode = record.stat().st_ino
    instance_state._write_record(record, "a" * 32, "someone")
    assert json.loads(record.read_text()) == {"generation": "a" * 32, "owner": "someone"}
    assert record.stat().st_ino != inode, "replaced by a rename of a new file, not rewritten in place"
    assert sorted(path.name for path in record.parent.iterdir()) == [record.name]


# ── the inventory rows: every other write below the root ──────────────────────────────────────────────────────────────


def test_a_capture_whose_alive_file_is_a_link_is_not_live_and_its_target_is_not_locked_or_opened(tmp_path):
    """`capture_is_live` opened `.alive` read-write through a link: a lock held on the file behind it kept a dead capture (and its copy of the keys) alive."""
    from fcntl import LOCK_EX, flock

    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    victim = _victim_file(tmp_path)
    capture = root / ".capture-dead"
    capture.mkdir(mode=0o700)
    (capture / "nginx.txt").write_text("a capture whose writer is gone")
    (capture / ".alive").symlink_to(victim)
    before = _file_state(victim)
    descriptor = os.open(victim, os.O_RDWR)
    try:
        flock(descriptor, LOCK_EX)
        assert instance_state.capture_is_live(capture) is False
        with instance_state.state_lock(root):
            instance_state.sweep_root(root)
    finally:
        os.close(descriptor)
    assert not capture.exists(), "the dead capture is swept even though its link target is locked"
    assert _file_state(victim) == before


def test_a_linked_entry_in_the_root_is_unlinked_and_never_followed(tmp_path):
    """The last loop of the sweep took a link to a directory for a capture: it asked it whether it is live, and `rmtree` refused it, so it stayed."""
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    foreign = tmp_path / "foreign-capture"
    foreign.mkdir()
    (foreign / ".alive").write_text("")
    (foreign / "secret.txt").write_text("a directory elsewhere")
    (root / ".capture-link").symlink_to(foreign)
    (root / "stray-link").symlink_to(foreign / "secret.txt")
    before = listing(foreign)
    with instance_state.state_lock(root):
        instance_state.sweep_root(root)
    assert not (root / ".capture-link").is_symlink() and not (root / "stray-link").is_symlink()
    assert listing(foreign) == before


def test_a_manifest_slot_that_is_a_link_in_a_staging_directory_is_not_written_through(tmp_path):
    """`install_set` writes the manifest into a staging directory that must be new: a link planted at that name is refused, not followed."""
    root = tmp_path / "accepted"
    instance = _instance("bw-1")
    instance_state.ensure_state_root(root)
    final = instance_state.set_path(root, instance)
    staging = final.with_name(final.name + ".new")
    (staging / "nginx").mkdir(parents=True)
    victim = _victim_file(tmp_path)
    (staging / "MANIFEST.json").symlink_to(victim)
    before = _file_state(victim)
    with pytest.raises(OSError):
        instance_state.install_set(staging, final, instance, ["nginx"], "confirmed reload")
    assert _file_state(victim) == before and not final.exists()


@pytest.mark.parametrize("sibling", ["new", "old"])
def test_a_linked_sibling_of_the_root_left_by_an_earlier_run_is_not_followed_by_the_sweep(tmp_path, sibling):
    """`accepted.new` / `accepted.old` beside the root go on every full push: `rmtree` refuses a link, so only the link could be at risk."""
    push = _load(tmp_path)
    push.LEGACY_STATE_PATHS = ()
    root = tmp_path / "state" / "accepted"
    instance_state.ensure_state_root(root)
    push.CONFIRMED_SET_PATH = root
    foreign = tmp_path / "foreign-dir"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("kept")
    link = root.with_name(f"accepted.{sibling}")
    link.symlink_to(foreign)
    before = listing(foreign)
    push._forget_legacy_state()
    assert listing(foreign) == before


@pytest.mark.parametrize("plant", ["staging-link", "staging-dir-with-link"])
def test_a_planted_staging_directory_does_not_redirect_a_promotion(tmp_path, plant):
    """`<key>.new` is built with an exclusive `mkdir`: a link planted there refuses the promotion (the instance is reported), nothing behind it is written."""
    root = tmp_path / "accepted"
    push, instance, state = _confirmed_state(tmp_path, root, "one")
    foreign = tmp_path / "foreign-staging"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("kept")
    staging = state.with_name(state.name + ".new")
    staging.symlink_to(foreign)
    before = listing(foreign)
    capture = push._new_capture()
    _live(push, "two")
    assert push._push_captured(Fleet(push, ["bw-1"])._caller([instance]), [instance], _rendered(tmp_path, "two"), capture)
    failed = push._remember_confirmed_set(capture, [instance])
    push.rmtree(capture)
    assert failed == [instance], "the promotion is reported as failed, never completed through the link"
    assert listing(foreign) == before


def test_hard_links_between_a_capture_a_promotion_and_the_states_keep_working(tmp_path):
    """A recovery copy is a file of its own (FIX-TOCTOU-5: no hard link to the capture), and so is what a cache promotion carries over from the old state (BW-2711: copied from the opened state)."""
    root = tmp_path / "accepted"
    push = _load(tmp_path)
    push.CONFIRMED_SET_PATH = root
    instance = _instance("bw-1")
    _live(push, "one")
    capture = push._new_capture()
    assert push._push_captured(Fleet(push, ["bw-1"])._caller([instance]), [instance], _rendered(tmp_path, "one"), capture)
    captured = os.stat(capture / "shared" / "custom_configs" / "http" / "mine.conf")
    assert push._remember_confirmed_set(capture, [instance]) == []
    state = instance_state.confirmed_set(root, instance)
    kept = os.stat(state / "custom_configs" / "http" / "mine.conf")
    assert kept.st_ino != captured.st_ino and kept.st_nlink == 1, "the state's file is a copy of its own, not a hard link to the capture's"
    push.rmtree(capture)
    capture = root / ".capture-cache-round"
    (capture / "cache").mkdir(parents=True)
    (capture / "cache" / "cache.txt").write_text("cache-two")
    held = tmp_path / "held-mine.conf"
    os.link(state / "custom_configs" / "http" / "mine.conf", held)  # keeps the inode of the old state's file after the install replaces it
    tree = instance_state.StateTree.open_capture(capture)
    try:
        with instance_state.state_lock(root):
            assert instance_state.promote_cache(root, instance, tree.below("cache", kind="cache")) is True
    finally:
        tree.close()
    promoted = instance_state.confirmed_set(root, instance)
    assert (promoted / "cache" / "cache.txt").read_text() == "cache-two"
    carried = os.stat(promoted / "custom_configs" / "http" / "mine.conf")
    assert carried.st_ino != os.stat(held).st_ino and carried.st_nlink == 1, "the other kinds are carried over as files of their own, not hard links"


@pytest.mark.parametrize("plant", ["symlink", "hardlink"])
def test_even_a_guessed_temporary_name_cannot_redirect_the_manifest_rewrite(tmp_path, monkeypatch, plant):
    """The temporary is created exclusively as well: a link, or a hard link (which `O_NOFOLLOW` does not see), at the very name is refused, never written."""
    root = tmp_path / "accepted"
    _push, instance, state = _confirmed_state(tmp_path, root)
    victim = _victim_file(tmp_path)
    monkeypatch.setattr(instance_state, "uuid4", lambda: Mock(hex="guessed"))
    planted = state / "MANIFEST.json.guessed.tmp"
    if plant == "symlink":
        planted.symlink_to(victim)
    else:
        os.link(victim, planted)
    before = _file_state(victim)
    instance_state.forget_cache(root, instance)
    assert _file_state(victim) == before, "nothing was written to the file behind the planted name"
    assert instance_state.confirmed_set(root, instance) is None, "a state that could not be rewritten is removed, as for any failure of the rewrite"


def test_a_capture_is_never_opened_through_a_link_planted_in_its_fresh_directory(tmp_path, monkeypatch):
    """`open_capture` creates `.alive` exclusively and without following a link, even in a directory it has just made (a writer racing the creation)."""
    root = tmp_path / "accepted"
    instance_state.ensure_state_root(root)
    victim = _victim_file(tmp_path)
    real_mkdir = Path.mkdir

    def planting_mkdir(self, *args, **kwargs):
        real_mkdir(self, *args, **kwargs)
        if self.name.startswith(".capture-"):
            (self / ".alive").symlink_to(victim)

    monkeypatch.setattr(Path, "mkdir", planting_mkdir)
    before = _file_state(victim)
    with pytest.raises(OSError):
        instance_state.open_capture(root, "cache")
    assert _file_state(victim) == before
    assert not list(root.glob(".capture-*")), "the half-made capture is removed"
