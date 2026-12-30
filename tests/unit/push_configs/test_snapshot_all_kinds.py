"""What a restore puts back is what each instance was SENT and confirmed, one state per instance, five kinds of it.

A push replaces five kinds in an instance's live directories before the reload tests them. The recovery state of an instance is
therefore a copy of exactly what the push shipped to it (captured as it is sent, from the capture, never re-read from a live
directory a job may have changed since), promoted only once that instance's reload is confirmed, kept per instance and
generation, complete or reported as incomplete, owner only, and never replaced by a push that did not target the instance. An
instance that has no such copy (a lost worker volume, the first run after an upgrade) is pushed all the same, with a warning
naming it; if its reload is refused the run reports it as a failure, since there is nothing to put back.
"""

import ast
import os
import sys
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

import instance_state

JOB_PATH = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "jobs" / "jobs" / "push-configs.py"
NOT_ATTEMPTED = {"status": "error", "msg": "reload not attempted: nginx -t did not finish inside the 25s budget"}
OK = {"status": "success", "msg": "reload successful"}
BAD = {"status": "error", "msg": "config check failed"}


def _load(tmp_path):
    """The job's functions and constants, with every directory it touches moved under `tmp_path`."""
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"), filename=str(JOB_PATH))
    tree.body = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign))]
    stubs = {name: ModuleType(name) for name in ("redis", "API", "ApiCaller", "Database", "logger", "jobs", "letsencrypt_consistency")}
    stubs["redis"].Redis = Mock()
    stubs["API"].API = Mock()
    stubs["ApiCaller"].ApiCaller = Mock()
    stubs["Database"].Database = Mock()
    stubs["logger"].setup_logger = Mock(return_value=Mock())
    stubs["jobs"]._write_atomic = lambda path, data: Path(path).write_bytes(data)
    stubs["jobs"].note_deferral = Mock()
    stubs["jobs"].cache_publication_lock = lambda *a, **k: nullcontext(True)
    stubs["jobs"].CachePublicationLockError = type("CachePublicationLockError", (RuntimeError,), {})
    stubs["letsencrypt_consistency"].le_cache_write_lock = Mock()
    module = ModuleType("bw_push_configs_snapshot")
    module.__dict__["__file__"] = str(JOB_PATH)
    with patch.dict(sys.modules, stubs):
        exec(compile(tree, str(JOB_PATH), "exec"), module.__dict__)  # noqa: S102
    module.LOGGER = Mock()
    module.CONFIG_PATH = tmp_path / "etc-nginx"
    module.CACHE_PATH = tmp_path / "cache"
    module.CUSTOM_CONFIGS_PATH = tmp_path / "configs"
    module.EXTERNAL_PLUGINS_PATH = tmp_path / "plugins"
    module.PRO_PLUGINS_PATH = tmp_path / "pro-plugins"
    module.CONFIRMED_SET_PATH = tmp_path / "state" / "accepted"
    return module


def _write(root: Path, name: str, text: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)


def _instance(name, created="2026-01-01"):
    return {"hostname": name, "creation_date": created, "credential": f"token-{name}"}


def _live(push, label):
    """What this worker has on disk: for the run that just materialized, the candidate."""
    _write(push.CACHE_PATH, "cache.txt", f"cache-{label}")
    _write(push.CUSTOM_CONFIGS_PATH / "http", "mine.conf", f"custom-{label}")
    _write(push.EXTERNAL_PLUGINS_PATH / "plug", "plugin.json", f"plugin-{label}")
    _write(push.PRO_PLUGINS_PATH / "propl", "plugin.json", f"pro-{label}")


def _rendered(tmp_path, label):
    root = tmp_path / f"rendered-{label}"
    _write(root, "variables.env", f"nginx-{label}\n")
    return root


class Fleet:
    """A fake instance fleet: what `send_files` receives is recorded per instance, so a test can read what was SENT."""

    def __init__(self, push, hosts):
        self.push = push
        self.hosts = hosts
        self.received = {host: {} for host in hosts}  # host -> endpoint -> {relative path: text}
        self.during_send = None  # called while a cache is being sent (a job publishing)
        self.fail_endpoints = set()  # endpoints whose send reports a failure (after the files landed)
        self.raise_endpoints = set()  # endpoints whose send raises before anything lands (the archive cannot be built)
        push._build_api_caller = self._caller

    def _caller(self, instances, hostnames=None):
        fleet = self

        class Caller:
            apis = [Mock(endpoint=f"http://{i['hostname']}:5000") for i in instances]

            def send_files(self, path, endpoint, **kwargs):
                if endpoint in fleet.raise_endpoints:
                    fleet.raise_endpoints.discard(endpoint)  # once: the put-back of the same kind then works
                    raise OSError(f"cannot build the archive of {endpoint}")
                if kwargs.get("before_send"):
                    kwargs["before_send"]()  # as the real `send_files`: the last thing before the bytes leave
                tree = {p.relative_to(path).as_posix(): p.read_text() for p in Path(path).rglob("*") if p.is_file()}
                for instance in instances:
                    fleet.received[instance["hostname"]][endpoint] = tree
                if endpoint == "/cache" and fleet.during_send:
                    fleet.during_send()
                return endpoint not in fleet.fail_endpoints

        return Caller()


def _push_and_confirm(push, tmp_path, fleet, instances, label, confirm=None):
    """One full run: capture and ship the candidate `label`, then promote the instances whose reload was confirmed."""
    _live(push, label)
    capture = push._new_capture()
    ok = push._push_captured(fleet._caller(instances), instances, _rendered(tmp_path, label), capture)
    assert ok
    failed = push._remember_confirmed_set(capture, instances if confirm is None else confirm)
    assert failed == []
    push.rmtree(capture)
    return capture


# ── P1: the recovery copy is what was accepted ────────────────────────────────────────────────────────────────────


def test_the_state_of_an_instance_is_what_was_sent_to_it_for_all_five_kinds(tmp_path):
    push = _load(tmp_path)
    instances = [_instance("bw-1")]
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, instances, "accepted")
    state = push._confirmed_set(instances[0])
    assert state is not None
    assert "nginx-accepted" in (state / "nginx/variables.env").read_text()
    assert "API_TOKEN=token-bw-1" in (state / "nginx/variables.env").read_text(), "the tree as it was sent carries this instance's credential"
    assert (state / "cache/cache.txt").read_text() == "cache-accepted"
    assert (state / "custom_configs/http/mine.conf").read_text() == "custom-accepted"
    assert (state / "plugins/plug/plugin.json").read_text() == "plugin-accepted"
    assert (state / "pro_plugins/propl/plugin.json").read_text() == "pro-accepted"
    assert fleet.received["bw-1"]["/cache"] == {"cache.txt": "cache-accepted"}


def test_a_job_publishing_during_the_push_changes_neither_what_is_sent_nor_what_is_kept(tmp_path):
    """The review's case: the cache lock was released after the send and the copy was taken later, from the live directory."""
    push = _load(tmp_path)
    instances = [_instance("bw-1")]
    fleet = Fleet(push, ["bw-1"])
    fleet.during_send = lambda: (push.CACHE_PATH / "cache.txt").write_text("cache-published-by-a-job-after-the-send")
    _push_and_confirm(push, tmp_path, fleet, instances, "accepted")
    state = push._confirmed_set(instances[0])
    assert fleet.received["bw-1"]["/cache"] == {"cache.txt": "cache-accepted"}
    assert (state / "cache/cache.txt").read_text() == "cache-accepted", "the recovery copy is what the instance accepted, byte for byte"


def test_the_cache_is_captured_and_sent_inside_one_hold_of_the_publication_lock(tmp_path):
    push = _load(tmp_path)
    events = []

    class Lock:
        def __enter__(self):
            events.append("lock")

        def __exit__(self, *exc):
            events.append("unlock")

    push.cache_publication_lock = lambda logger: Lock()
    real_capture = push._capture_kind
    push._capture_kind = lambda live, dst: (events.append(f"capture:{dst.name}"), real_capture(live, dst))[1]
    fleet = Fleet(push, ["bw-1"])
    fleet.during_send = lambda: events.append("send-cache")
    _live(push, "x")
    push._push_captured(fleet._caller([_instance("bw-1")]), [_instance("bw-1")], _rendered(tmp_path, "x"), push._new_capture())
    lock_in = events.index("lock")
    assert events[lock_in : lock_in + 4] == ["lock", "capture:cache", "send-cache", "unlock"], events


def test_a_later_confirmed_reload_replaces_the_whole_state_and_resurrects_nothing(tmp_path):
    push = _load(tmp_path)
    instances = [_instance("bw-1")]
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, instances, "one")
    _live(push, "two")
    (push.EXTERNAL_PLUGINS_PATH / "plug" / "plugin.json").unlink()
    (push.EXTERNAL_PLUGINS_PATH / "plug").rmdir()
    capture = push._new_capture()
    push._push_captured(fleet._caller(instances), instances, _rendered(tmp_path, "two"), capture)
    assert push._remember_confirmed_set(capture, instances) == []
    state = push._confirmed_set(instances[0])
    assert "nginx-two" in (state / "nginx/variables.env").read_text()
    assert not (state / "plugins/plug").exists()


def test_a_run_that_confirmed_nothing_leaves_the_state_as_it_was(tmp_path):
    push = _load(tmp_path)
    instances = [_instance("bw-1")]
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, instances, "accepted")
    _push_and_confirm(push, tmp_path, fleet, instances, "refused", confirm=[])
    assert "nginx-accepted" in (push._confirmed_set(instances[0]) / "nginx/variables.env").read_text()


def test_a_failed_build_removes_the_older_state_instead_of_leaving_a_stale_one(tmp_path):
    """The older state predates the generation just confirmed: restoring it would put an older config over a newer one."""
    push = _load(tmp_path)
    instances = [_instance("bw-1")]
    fleet = Fleet(push, ["bw-1"])
    _push_and_confirm(push, tmp_path, fleet, instances, "older")
    _live(push, "newer")
    capture = push._new_capture()
    push._push_captured(fleet._caller(instances), instances, _rendered(tmp_path, "newer"), capture)
    # The promotion copies each kind of the capture through the descriptors it was sent from (`PinnedDirectory.copy_to`): the disk fills while the plugins are kept.
    real = instance_state.PinnedDirectory.copy_to
    failing = lambda self, destination: (_ for _ in ()).throw(OSError("disk full")) if self.kind == "plugins" else real(self, destination)  # noqa: E731
    with patch.object(instance_state.PinnedDirectory, "copy_to", failing):
        assert push._remember_confirmed_set(capture, instances) == instances
    assert push._confirmed_set(instances[0]) is None
    assert not list((push.CONFIRMED_SET_PATH / "instances").glob("*.new"))


@pytest.mark.parametrize("damage", ["manifest", "kind", "variables"])
def test_a_state_that_is_not_whole_reads_as_no_state(tmp_path, damage):
    """A copy cut short by a crash or a clean of the disk is never a smaller state: it is none."""
    push = _load(tmp_path)
    instances = [_instance("bw-1")]
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), instances, "accepted")
    state = push._set_path(instances[0])
    if damage == "manifest":
        (state / "MANIFEST.json").unlink()
    elif damage == "kind":
        import shutil

        shutil.rmtree(state / "plugins")
    else:
        (state / "nginx" / "variables.env").unlink()
    assert push._confirmed_set(instances[0]) is None


# ── P3: recovery state is per target ──────────────────────────────────────────────────────────────────────────────


def test_a_push_to_one_instance_leaves_the_state_of_the_others_alone(tmp_path):
    push = _load(tmp_path)
    both = [_instance("bw-1"), _instance("bw-2")]
    fleet = Fleet(push, ["bw-1", "bw-2"])
    _push_and_confirm(push, tmp_path, fleet, both, "gen-one")
    _push_and_confirm(push, tmp_path, fleet, [both[0]], "gen-two")
    assert "nginx-gen-two" in (push._confirmed_set(both[0]) / "nginx/variables.env").read_text()
    assert "nginx-gen-one" in (push._confirmed_set(both[1]) / "nginx/variables.env").read_text(), "bw-2 still runs generation one"
    assert (push._confirmed_set(both[1]) / "cache/cache.txt").read_text() == "cache-gen-one"


def test_only_the_instances_that_confirmed_are_promoted(tmp_path):
    push = _load(tmp_path)
    both = [_instance("bw-1"), _instance("bw-2")]
    fleet = Fleet(push, ["bw-1", "bw-2"])
    _push_and_confirm(push, tmp_path, fleet, both, "gen-one")
    _push_and_confirm(push, tmp_path, fleet, both, "gen-two", confirm=[both[0]])
    assert "nginx-gen-two" in (push._confirmed_set(both[0]) / "nginx/variables.env").read_text()
    assert "nginx-gen-one" in (push._confirmed_set(both[1]) / "nginx/variables.env").read_text()


def test_the_confirmed_instances_are_read_from_the_answers_per_host():
    from test_unconfirmed_reload import PUSH, _caller

    instances = [{"hostname": "bw-1"}, {"hostname": "bw-2"}]
    assert PUSH._confirmed_instances(instances, _caller(["bw-1", "bw-2"]), {"bw-1": OK, "bw-2": NOT_ATTEMPTED}) == [instances[0]]
    assert PUSH._confirmed_instances(instances, _caller(["bw-1", "bw-2"]), {"bw-1": OK}) == [instances[0]], "no answer is no confirmation"


def test_instances_are_keyed_by_hostname_and_no_hostname_can_leave_the_directory(tmp_path):
    push = _load(tmp_path)
    keys = {push._instance_key(name) for name in ("bw-1", "BW-1", "10.0.0.1", "::1", "..", ".", "../etc", "a/b", "a%2Fb", "")}
    assert len(keys) == 10, "two different hostnames never share a key"
    for key in keys:
        assert "/" not in key and key not in ("", ".", ".."), key
        assert push.CONFIRMED_SET_PATH.joinpath("instances", key).parent == push.CONFIRMED_SET_PATH / "instances"


def test_a_deleted_instance_loses_its_state_and_a_registered_one_keeps_it(tmp_path):
    push = _load(tmp_path)
    both = [_instance("bw-1"), _instance("bw-2")]
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1", "bw-2"]), both, "x")
    push._forget_deleted_instances([both[0]])
    assert push._confirmed_set(both[0]) is not None and push._confirmed_set(both[1]) is None
    assert not push._set_path(both[1]).exists()


def test_an_empty_registry_answer_never_wipes_the_states(tmp_path):
    """An empty answer may be a database that could not be read: the next run would have nothing to restore from."""
    push = _load(tmp_path)
    one = [_instance("bw-1")]
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), one, "x")
    push._forget_deleted_instances([])
    assert push._confirmed_set(one[0]) is not None


def test_a_hostname_registered_again_after_a_delete_does_not_inherit_the_old_state(tmp_path):
    push = _load(tmp_path)
    old = _instance("bw-1", created="2026-01-01")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [old], "x")
    assert push._confirmed_set(_instance("bw-1", created="2026-06-01")) is None, "another instance behind the same name"
    assert push._confirmed_set(old) is not None


# ── P2: an incomplete restore is a failure ────────────────────────────────────────────────────────────────────────


def _record_pushes(push):
    seen = []
    push._push_configs = lambda instances, src: seen.append(("/confs", Path(src).name, [i["hostname"] for i in instances])) or True
    push._push_one_kind = lambda caller, src, endpoint, capture_to=None: seen.append((endpoint, Path(src).name, [_host(a) for a in caller.apis])) or True
    push._build_api_caller = lambda instances, hostnames=None: _caller([i["hostname"] for i in instances])
    return seen


def _caller(hosts):
    caller = Mock()
    caller.apis = []
    for host in hosts:
        api = Mock()
        api.endpoint = f"http://{host}:5000"
        caller.apis.append(api)
    return caller


def _host(api):
    return api.endpoint.split("//")[1].split(":")[0]


def _state(push, instance, *, kinds=("nginx", "cache", "custom_configs", "plugins", "pro_plugins"), not_held=()):
    from json import dumps

    state = push._set_path(instance)
    for kind in kinds:
        _write(state / kind, "variables.env" if kind == "nginx" else "f", kind)
    generation = "c" * 32
    (state / "MANIFEST.json").write_text(
        dumps({"kinds": list(kinds), "not_held": list(not_held), "identity": push._instance_identity(instance), "generation": generation})
    )
    # The eligibility record beside the state names that generation: without it no run reads the state as one.
    push.instance_state._write_record(state.with_name(state.name + ".gen"), generation)
    return state


def test_a_restore_puts_all_five_kinds_back_in_the_order_a_push_ships_them(tmp_path):
    push = _load(tmp_path)
    seen = _record_pushes(push)
    push._trigger_reload = lambda caller: (True, {"bw-1": OK})
    instance = _instance("bw-1")
    failed = push._restore_from_snapshots({"bw-1": _state(push, instance)}, [instance])
    assert failed == []
    assert [entry[0] for entry in seen] == ["/confs", "/cache", "/custom_configs", "/plugins", "/pro_plugins"]


def test_a_restore_that_cannot_put_back_the_cache_it_never_held_is_a_failure_that_says_so(tmp_path):
    """A state with no cache (its rebuild failed): the refused run's cache stays on the instance, which is an incomplete restore."""
    push = _load(tmp_path)
    _record_pushes(push)
    instance = _instance("bw-1")
    state = _state(push, instance, kinds=("nginx", "custom_configs", "plugins", "pro_plugins"), not_held=("cache",))
    assert push._restore_accepted_files(state, instance) is False
    assert any("holds no cache" in str(call) and "incomplete" in str(call) for call in push.LOGGER.error.call_args_list)


def test_a_restore_of_a_state_that_lists_a_kind_it_lacks_is_a_failure(tmp_path):
    push = _load(tmp_path)
    _record_pushes(push)
    instance = _instance("bw-1")
    state = _state(push, instance)
    import shutil

    shutil.rmtree(state / "plugins")
    assert push._restore_accepted_files(state, instance) is False
    assert any("plugins" in str(call) for call in push.LOGGER.error.call_args_list)


def test_a_state_without_a_cache_because_none_was_ever_sent_restores_cleanly(tmp_path):
    push = _load(tmp_path)
    seen = _record_pushes(push)
    instance = _instance("bw-1")
    state = _state(push, instance, kinds=("nginx", "custom_configs"))
    assert push._restore_accepted_files(state, instance) is True
    assert [entry[0] for entry in seen] == ["/confs", "/custom_configs"]


def test_an_incomplete_restore_is_returned_as_a_failed_instance_and_the_others_are_still_reloaded(tmp_path):
    push = _load(tmp_path)
    _record_pushes(push)
    reloaded = []
    push._trigger_reload = lambda caller: reloaded.append([_host(a) for a in caller.apis]) or (True, {"bw-2": OK})
    one, two = _instance("bw-1"), _instance("bw-2")
    states = {"bw-1": _state(push, one, kinds=("nginx",), not_held=("cache",)), "bw-2": _state(push, two)}
    assert push._restore_from_snapshots(states, [one, two]) == [one]
    assert reloaded == [["bw-2"]]


def test_a_failed_push_of_any_kind_fails_the_restore_before_it_reloads(tmp_path):
    push = _load(tmp_path)
    _record_pushes(push)
    push._push_one_kind = lambda caller, src, endpoint, capture_to=None: endpoint != "/plugins"
    reloaded = []
    push._trigger_reload = lambda caller: reloaded.append(True) or (True, {})
    instance = _instance("bw-1")
    assert push._restore_from_snapshots({"bw-1": _state(push, instance)}, [instance]) == [instance]
    assert reloaded == []


def test_an_instance_with_no_state_cannot_be_restored_and_is_reported(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    assert push._restore_from_snapshots({}, [instance]) == [instance]
    assert any("bw-1" in str(call) and "no recovery copy" in str(call) for call in push.LOGGER.error.call_args_list)


def test_a_deferral_puts_the_files_back_on_the_deferred_host_only_and_never_reloads(tmp_path):
    push = _load(tmp_path)
    seen = _record_pushes(push)
    push._trigger_reload = lambda caller: pytest.fail("the restore on a deferral must not reload")
    one, two = _instance("bw-1"), _instance("bw-2")
    states = {"bw-1": _state(push, one), "bw-2": _state(push, two)}
    responses = {"bw-1": OK, "bw-2": NOT_ATTEMPTED}
    assert push._restore_deferred_hosts(states, _caller(["bw-1", "bw-2"]), [one, two], responses)
    assert [entry[0] for entry in seen] == ["/confs", "/cache", "/custom_configs", "/plugins", "/pro_plugins"]
    assert all(entry[2] == ["bw-2"] for entry in seen), "the host that did reload keeps the new generation's files"


def test_a_deferral_with_every_host_reloaded_pushes_nothing(tmp_path):
    push = _load(tmp_path)
    seen = _record_pushes(push)
    instance = _instance("bw-1")
    assert push._restore_deferred_hosts({"bw-1": _state(push, instance)}, _caller(["bw-1"]), [instance], {"bw-1": OK})
    assert seen == []


def test_a_deferral_with_no_state_to_put_back_is_a_failure_logged_at_error_with_the_host(tmp_path):
    push = _load(tmp_path)
    seen = _record_pushes(push)
    assert not push._restore_deferred_hosts({}, _caller(["bw-1"]), [_instance("bw-1")], {"bw-1": NOT_ATTEMPTED})
    assert seen == []
    message = push.LOGGER.error.call_args.args[0]
    assert "bw-1" in message and "nothing to put back" in message


def test_a_deferral_with_an_incomplete_state_is_a_failure(tmp_path):
    push = _load(tmp_path)
    _record_pushes(push)
    instance = _instance("bw-1")
    state = _state(push, instance, kinds=("nginx",), not_held=("cache",))
    assert not push._restore_deferred_hosts({"bw-1": state}, _caller(["bw-1"]), [instance], {"bw-1": NOT_ATTEMPTED})


def test_a_deferral_restore_that_cannot_ship_returns_false_and_names_the_host(tmp_path):
    push = _load(tmp_path)
    _record_pushes(push)
    push._push_configs = lambda instances, src: False
    instance = _instance("bw-1")
    assert not push._restore_deferred_hosts({"bw-1": _state(push, instance)}, _caller(["bw-1"]), [instance], {"bw-1": NOT_ATTEMPTED})
    assert any("bw-1" in str(call) and "may still be on disk" in str(call) for call in push.LOGGER.error.call_args_list)


def test_a_put_back_that_raises_is_a_failed_put_back_that_names_the_host(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    state = _state(push, instance)

    def boom(*args, **kwargs):
        raise OSError("disk full")

    push._restore_accepted_files = boom
    assert push._restore_deferred_hosts({"bw-1": state}, _caller(["bw-1"]), [instance], {"bw-1": NOT_ATTEMPTED}) is False
    assert any("bw-1" in str(call) for call in push.LOGGER.error.call_args_list)


# ── P4: a push never waits for a recovery copy it cannot get ──────────────────────────────────────────────────────


def _no_instance_is_asked(push):
    """The recovery states are read from this worker's own disk: no instance is dialled to settle them."""
    push._build_api_caller = lambda *args, **kwargs: pytest.fail("an instance was asked something while the recovery states were settled")


def test_an_instance_with_a_confirmed_state_is_covered_and_never_warned_about(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "x")
    push.LOGGER.reset_mock()
    _no_instance_is_asked(push)
    states = push._recovery_states([instance])
    assert list(states) == ["bw-1"]
    push.LOGGER.warning.assert_not_called()


def test_an_instance_with_no_recovery_copy_is_pushed_anyway_with_one_warning_naming_it(tmp_path):
    """A serving instance with no copy (a lost worker volume, the first run after an upgrade) is not refused any more."""
    push = _load(tmp_path)
    covered, bare, other = _instance("bw-1"), _instance("bw-2"), _instance("bw-3")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [covered], "old")
    push.LOGGER.reset_mock()
    _no_instance_is_asked(push)
    states = push._recovery_states([covered, bare, other])
    assert list(states) == ["bw-1"], "only the instance that has a copy has a state"
    lines = [call.args[0] for call in push.LOGGER.warning.call_args_list]
    assert len(lines) == 2, "one warning per instance without a copy, none for the covered one"
    assert "bw-2" in lines[0] and "bw-3" in lines[1]
    for line in lines:
        assert "no recovery copy" in line and "goes ahead" in line and "nothing to put back" in line, line
    push.LOGGER.error.assert_not_called()


def test_an_instance_pushed_without_a_copy_has_its_state_after_its_confirmed_reload_and_it_holds_the_five_kinds(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    assert push._recovery_states([instance]) == {}
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "first")
    state = push._confirmed_set(instance)
    assert state is not None
    manifest = push._read_manifest(state)
    assert manifest["kinds"] == ["nginx", "cache", "custom_configs", "plugins", "pro_plugins"] and manifest["not_held"] == []
    assert (state / "nginx" / "variables.env").read_text().startswith("nginx-first")
    assert (state / "cache" / "cache.txt").read_text() == "cache-first"
    assert (state / "custom_configs" / "http" / "mine.conf").read_text() == "custom-first"
    assert (state / "plugins" / "plug" / "plugin.json").read_text() == "plugin-first"
    assert (state / "pro_plugins" / "propl" / "plugin.json").read_text() == "pro-first"
    assert list(push._recovery_states([instance])) == ["bw-1"], "the next run finds it"


def test_a_state_an_earlier_build_adopted_from_an_instance_still_serves_and_the_next_confirmed_reload_completes_it(tmp_path):
    """Earlier builds kept an adopted state (no cache, `not_held`) on the worker volume. It is read as any other, never breaks a run."""
    from json import dumps

    push = _load(tmp_path)
    instance = _instance("bw-1")
    state = _state(push, instance, kinds=("nginx", "custom_configs", "plugins", "pro_plugins"), not_held=("cache",))
    (state / "MANIFEST.json").write_text(
        dumps(
            {
                "kinds": ["nginx", "custom_configs", "plugins", "pro_plugins"],
                "not_held": ["cache"],
                "identity": push._instance_identity(instance),
                "source": "adopted from bw-1",
                "at": "2026-11-20T10:00:00+00:00",
                "generation": "c" * 32,  # the record `_state` wrote beside it names this one
            }
        )
    )
    push.LOGGER.reset_mock()
    _no_instance_is_asked(push)
    states = push._recovery_states([instance])
    assert states == {"bw-1": state}
    push.LOGGER.warning.assert_not_called()
    _record_pushes(push)
    assert push._restore_accepted_files(state, instance) is False, "the cache it never held cannot be put back: an incomplete restore, reported"
    assert any("holds no cache" in str(call) for call in push.LOGGER.error.call_args_list)
    push = _load(tmp_path)  # a later run: same worker volume, the senders are the real ones again
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "next")
    manifest = push._read_manifest(push._confirmed_set(instance))
    assert manifest["not_held"] == [] and "cache" in manifest["kinds"], "a confirmed reload replaces it with a whole state"


def test_nothing_of_the_state_export_or_its_adoption_is_left_in_the_job():
    source = JOB_PATH.read_text(encoding="utf-8")
    for name in ("/state", "_adopt", "ADOPT_", "_instance_serving", "_read_instance_state", "cleartext_retry", "max_response_bytes"):
        assert name not in source, name


def _main_body():
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"))
    return next(
        node for node in tree.body if isinstance(node, ast.Try) and any(isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "db" for s in node.body)
    )


def test_the_recovery_states_are_settled_before_the_worker_rewrites_or_pushes_anything():
    order = [ast.unparse(stmt) for stmt in _main_body().body]
    settled = next(i for i, text in enumerate(order) if text.startswith("states = _recovery_states(instances)"))
    materialized = next(i for i, text in enumerate(order) if text.startswith("custom_configs_materialized ="))
    captured = next(i for i, text in enumerate(order) if text.startswith("capture_dir = _new_capture()"))
    pushed = next(i for i, text in enumerate(order) if text.startswith("push_ok ="))
    assert settled < materialized < captured < pushed
    assert order[settled + 1].startswith("custom_configs_materialized"), "no instance is left out of the push"


def _after_reload(responses, *, instances, states, restore_answers=None, push=None):
    """The post-push section of the main flow for a reload that answered `responses`; the restore is the shipped one when `push` is given."""
    main = _main_body()
    begin = next(i for i, stmt in enumerate(main.body) if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "(reload_ok, reload_responses)")
    calls = Mock()
    real = push is not None
    namespace = dict(
        _trigger_reload=lambda caller: (not any(answer.get("status") != "success" for answer in responses.values()), responses),
        _record_failover=calls.record,
        _reload_left_applied=lambda *a: False,
        _reload_not_attempted=lambda *a: False,
        _forget_failed_reloads=calls.forget,
        _note_failed_reload=calls.note_failed,
        _remember_confirmed_set=calls.remember,
        _restore_from_snapshots=push._restore_from_snapshots if real else calls.restore,
        _mark_failover=calls.mark_failover,
        acknowledge_changes=calls.acknowledge,
        note_deferral=calls.defer,
        LOGGER=push.LOGGER if real else Mock(),
        api_caller=_caller(list(responses)),
        db="db",
        client=object(),
        change_fingerprint="abc",
        caches_materialized=True,
        custom_configs_materialized=True,
        metadata_snapshot={},
        capture_dir=Path("."),
        instances=instances,
        target_hostnames=[],
        states=states,
        status=0,
        owed_push=None,
        _settle_owed_push=calls.settle,
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _tolerated_push_failures=lambda instances: [],
        sys_exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )
    if not real:
        calls.restore.return_value = []
    with pytest.raises(SystemExit) as exit_info:
        exec(compile(ast.Module(body=main.body[begin:], type_ignores=[]), str(JOB_PATH), "exec"), namespace)  # noqa: S102
    return exit_info.value.code, calls


def test_a_run_that_confirmed_every_reload_acknowledges_the_change():
    bare = _instance("bw-2")
    code, calls = _after_reload({"bw-2": OK}, instances=[bare], states={})
    assert code == 0
    calls.acknowledge.assert_called_once()
    # the instance that had no copy is remembered too: this is how it gets one
    calls.remember.assert_called_once_with(Path("."), [bare])
    assert calls.record.call_args.kwargs["fleet"] is True


def test_a_refused_reload_on_an_instance_with_no_recovery_copy_is_a_reported_failure_while_the_other_is_restored(tmp_path):
    push = _load(tmp_path)
    fleet = Fleet(push, ["bw-1", "bw-2"])
    bare, covered = _instance("bw-1"), _instance("bw-2")
    _push_and_confirm(push, tmp_path, fleet, [covered], "old")
    states = push._recovery_states([bare, covered])
    assert list(states) == ["bw-2"]
    _push_and_confirm(push, tmp_path, fleet, [bare, covered], "new", confirm=[])  # the candidate is on both, nothing confirmed
    push.LOGGER.reset_mock()
    reloaded = []
    push._trigger_reload = lambda caller: reloaded.append([_host(a) for a in caller.apis]) or (True, {"bw-2": OK})
    code, calls = _after_reload({"bw-1": BAD, "bw-2": BAD}, instances=[bare, covered], states=states, push=push)
    assert code == 2, "the run fails"
    calls.acknowledge.assert_not_called()
    calls.remember.assert_not_called()
    calls.mark_failover.assert_called_once_with("db", [bare])
    assert reloaded == [["bw-2"]], "only the instance that has a copy is restored and reloaded"
    assert fleet.received["bw-2"]["/cache"]["cache.txt"] == "cache-old" and fleet.received["bw-2"]["/confs"]["variables.env"].startswith("nginx-old")
    assert fleet.received["bw-1"]["/cache"]["cache.txt"] == "cache-new", "nothing was put back on the instance with no copy"
    errors = [str(call) for call in push.LOGGER.error.call_args_list]
    assert any("bw-1" in line and "no recovery copy" in line for line in errors), errors
    assert not any("Successfully restored" in str(call) for call in push.LOGGER.warning.call_args_list)
    assert any("bw-1" in str(call) and "marking them as failover" in str(call) for call in push.LOGGER.error.call_args_list)


# ── P8: owner only from the first byte, and never left behind ─────────────────────────────────────────────────────


def _owner_only(path: Path) -> bool:
    return path.stat().st_mode & 0o077 == 0


def test_every_directory_that_receives_recovery_material_is_owner_only_before_the_first_copy(tmp_path):
    old = os.umask(0o022)
    try:
        push = _load(tmp_path)
        seen = []
        real_copytree = push.copytree
        real_capture = push._capture_kind

        def watch_copytree(src, dst, *args, **kwargs):
            dst = Path(dst)
            seen.append((str(dst), all(_owner_only(p) for p in _ancestors_below(dst, push.CONFIRMED_SET_PATH) if p.exists())))
            return real_copytree(src, dst, *args, **kwargs)

        push.copytree = watch_copytree
        push._capture_kind = real_capture
        instances = [_instance("bw-1")]
        _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), instances, "x")
        assert seen, "nothing was copied?"
        assert all(ok for _, ok in seen), [path for path, ok in seen if not ok]
        root = push.CONFIRMED_SET_PATH
        for directory in (root, root / "instances", push._set_path(instances[0])):
            assert _owner_only(directory), directory
    finally:
        os.umask(old)


def _ancestors_below(path: Path, top: Path):
    """The directories from `top` (included) down to the PARENT of `path`: the ones that already exist when it is created."""
    parts = path.relative_to(top).parts[:-1]
    current = top
    yield current
    for part in parts:
        current = current / part
        yield current


def test_a_capture_and_a_staging_directory_are_created_owner_only_whatever_the_umask(tmp_path):
    old = os.umask(0)
    try:
        push = _load(tmp_path)
        capture = push._new_capture()
        assert all(_owner_only(p) for p in (push.CONFIRMED_SET_PATH, capture, capture / "shared", capture / "nginx"))
        source = tmp_path / "live"
        _write(source, "f", "x")
        push._capture_kind(source, capture / "shared" / "kind")
        assert _owner_only(capture / "shared"), "the kind directory takes the source's mode at the end, but its parents stay 0700"
    finally:
        os.umask(old)


def test_what_an_interrupted_run_left_behind_is_removed_before_anything_uses_the_parent(tmp_path):
    push = _load(tmp_path)
    instance = _instance("bw-1")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1"]), [instance], "x")
    root = push.CONFIRMED_SET_PATH
    _write(root / ".capture-dead" / "shared" / "cache", "secret", "x")
    _write(root / "instances" / "bw-2.new" / "nginx", "variables.env", "secret")
    _write(root / "instances" / "bw-3.old", "f", "x")
    _write(root / "nginx", "variables.env", "legacy single-set layout")
    (root / "MANIFEST.json").write_text("{}")
    _write(root.with_name("accepted.new"), "f", "x")
    push._forget_legacy_state()
    assert sorted(p.name for p in root.iterdir()) == ["instances"]
    key = push._instance_key("bw-1")
    assert sorted(p.name for p in (root / "instances").iterdir()) == sorted([key, key + ".gen"]), "the state and its record are kept, nothing else"
    assert push._confirmed_set(instance) is not None, "the confirmed state itself is kept"
    assert not root.with_name("accepted.new").exists()


def test_the_main_flow_clears_the_leftovers_first_and_always_removes_its_own_capture():
    order = [ast.unparse(stmt) for stmt in _main_body().body]
    assert order.index("_forget_legacy_state()") < order.index("_purge_retired_caches(db)")
    cleanup = "\n".join(ast.unparse(stmt) for stmt in _main_body().finalbody)
    assert "rmtree(capture_dir, ignore_errors=True)" in cleanup


def test_the_retired_cache_files_are_purged_from_every_instance_state_too(tmp_path):
    push = _load(tmp_path)
    instances = [_instance("bw-1"), _instance("bw-2")]
    _live(push, "x")
    retired = ("jobs", "api-server-cert.key")
    _write(push.CACHE_PATH / retired[0], retired[1], "PRIVATE KEY")
    _push_and_confirm(push, tmp_path, Fleet(push, ["bw-1", "bw-2"]), instances, "x")
    for instance in instances:
        assert (push._confirmed_set(instance) / "cache" / "jobs" / "api-server-cert.key").exists()
    db = Mock()
    db.delete_job_cache.return_value = ""
    (push.CACHE_PATH / retired[0] / retired[1]).unlink()
    push._purge_retired_caches(db)
    for instance in instances:
        assert not (push._confirmed_set(instance) / "cache" / "jobs" / "api-server-cert.key").exists(), "a restore must not ship a retired key back"


# ── a push that fails part way ────────────────────────────────────────────────────────────────────────────────────


def _partial_push(push, tmp_path, instances, fleet, states):
    """A full run's capture and sends for the candidate `new`, with `fleet` failing some endpoint: what `_push_captured` returns."""
    _live(push, "new")
    capture = push._new_capture()
    try:
        return push._push_captured(fleet._caller(instances), instances, _rendered(tmp_path, "new"), capture)
    finally:
        push.rmtree(capture)


def test_a_push_that_fails_part_way_puts_every_touched_instance_back_on_its_accepted_files_without_a_reload(tmp_path):
    push = _load(tmp_path)
    instances = [_instance("bw-1"), _instance("bw-2")]
    fleet = Fleet(push, ["bw-1", "bw-2"])
    _live(push, "old")
    _push_and_confirm(push, tmp_path, fleet, instances, "old")
    states = {i["hostname"]: push._confirmed_set(i) for i in instances}
    fleet.fail_endpoints = {"/plugins"}  # the candidate is on the instances when this one fails
    assert _partial_push(push, tmp_path, instances, fleet, states) is False
    assert fleet.received["bw-1"]["/cache"]["cache.txt"] == "cache-new", "the candidate had landed"
    push._trigger_reload = lambda caller: pytest.fail("no reload ran this run: the instances still serve the accepted generation")
    fleet.fail_endpoints = set()
    assert push._undo_partial_push(states, instances) == []
    for host in ("bw-1", "bw-2"):
        assert fleet.received[host]["/cache"]["cache.txt"] == "cache-old", "the accepted cache is back"
        assert fleet.received[host]["/custom_configs"]["http/mine.conf"] == "custom-old"
        assert fleet.received[host]["/plugins"]["plug/plugin.json"] == "plugin-old"
        assert fleet.received[host]["/pro_plugins"]["propl/plugin.json"] == "pro-old"
        assert fleet.received[host]["/confs"]["variables.env"].startswith("nginx-old")


def test_an_instance_with_no_recovery_state_is_reported_as_left_incomplete_by_name(tmp_path):
    push = _load(tmp_path)
    fleet = Fleet(push, ["bw-1", "bw-2"])
    one, two = _instance("bw-1"), _instance("bw-2")
    _live(push, "old")
    _push_and_confirm(push, tmp_path, fleet, [one], "old")
    states = {"bw-1": push._confirmed_set(one)}
    left = push._undo_partial_push(states, [one, two])
    assert left == [two], "bw-2 has no recovery copy: there is nothing to put back"
    assert any("bw-2" in str(call) and "no recovery copy" in str(call) and "incomplete" in str(call) for call in push.LOGGER.error.call_args_list)


def test_a_put_back_that_fails_leaves_the_instance_in_the_incomplete_list(tmp_path):
    push = _load(tmp_path)
    fleet = Fleet(push, ["bw-1"])
    instance = _instance("bw-1")
    _live(push, "old")
    _push_and_confirm(push, tmp_path, fleet, [instance], "old")
    states = {"bw-1": push._confirmed_set(instance)}
    fleet.fail_endpoints = {"/custom_configs"}
    assert push._undo_partial_push(states, [instance]) == [instance]
    push._restore_accepted_files = Mock(side_effect=OSError("disk full"))
    assert push._undo_partial_push(states, [instance]) == [instance]


def _push_phase(push_ok, mixed):
    """The statements of the main flow from the capture to the end of the failed-push branch, run with fakes."""
    main = _main_body()
    begin = next(i for i, stmt in enumerate(main.body) if ast.unparse(stmt).startswith("capture_dir = _new_capture()"))
    end = next(i for i, stmt in enumerate(main.body) if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "(reload_ok, reload_responses)")
    calls = Mock()
    namespace = dict(
        _new_capture=lambda: Path("capture"),
        _publish=lambda *a: (calls.publish(), push_ok)[1],
        _claim_owed_push=lambda client: None,
        client=None,
        _begin_publications=calls.begin,
        instance_state=instance_state,
        _undo_partial_push=lambda *a: (calls.undo(*a), mixed)[1],
        _mark_failover=calls.mark,
        api_caller="caller",
        _trigger_reload=lambda caller: pytest.fail("a failed push must not reload"),
        acknowledge_changes=lambda *a: pytest.fail("a failed push acknowledges nothing"),
        LOGGER=Mock(),
        db="db",
        instances=["one", "two"],
        states={"one": "state"},
        rendered_path=Path("."),
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _tolerated_push_failures=lambda instances: [],
        sys_exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )
    with pytest.raises(SystemExit) as exit_info:
        exec(compile(ast.Module(body=main.body[begin:end], type_ignores=[]), str(JOB_PATH), "exec"), namespace)  # noqa: S102
    return exit_info.value.code, calls, namespace["LOGGER"]


def test_the_main_flow_restores_before_it_exits_and_still_fails_without_acknowledging():
    code, calls, _ = _push_phase(False, [])
    assert code == 2
    assert [c[0] for c in calls.mock_calls[:2]] == ["begin", "publish"], "every host's record is set pending before anything is published"
    assert calls.begin.call_args.args[0] == ["one", "two"] and isinstance(calls.begin.call_args.args[1], instance_state.Owner)
    calls.undo.assert_called_once_with({"one": "state"}, ["one", "two"])
    calls.mark.assert_not_called()


def test_the_main_flow_names_and_marks_the_instances_it_could_not_put_back():
    code, calls, logger = _push_phase(False, [{"hostname": "bw-9"}])
    assert code == 2
    calls.mark.assert_called_once_with("db", [{"hostname": "bw-9"}])
    assert any("incomplete" in str(call) and "bw-9" in str(call) for call in logger.error.call_args_list)
