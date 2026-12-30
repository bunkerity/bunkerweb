"""push-configs must find out which generation is serving after a reload that did not confirm, before it keeps or restores.

A reload answered `reload failed: timed out waiting for new workers after Ns` proves only that readiness was never
observed in the window. nginx may have accepted the configuration and be slow to publish readiness (keep it: a restore
would be a second reload that rolls a valid configuration back), or it may have rejected the candidate and kept its old
workers while the rejected files stay on disk, or the accepted generation may never publish readiness (restore).
The reload answer names its generation and `GET /reload/generation` says whether it became ready.
Also pinned here: the bound on repeated failed full pushes, and the plugin keep set.
"""

import ast
import sys
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

JOB_PATH = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "jobs" / "jobs" / "push-configs.py"


def _load_definitions():
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"), filename=str(JOB_PATH))
    tree.body = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign))]
    stubs = {name: ModuleType(name) for name in ("redis", "API", "ApiCaller", "Database", "logger", "jobs", "letsencrypt_consistency")}
    stubs["redis"].Redis = Mock()
    stubs["API"].API = Mock()
    stubs["ApiCaller"].ApiCaller = Mock()
    stubs["Database"].Database = Mock()
    stubs["logger"].setup_logger = Mock(return_value=Mock())
    stubs["jobs"]._write_atomic = Mock()
    stubs["jobs"].note_deferral = Mock()
    stubs["jobs"].cache_publication_lock = lambda *a, **k: nullcontext(True)
    stubs["jobs"].CachePublicationLockError = type("CachePublicationLockError", (RuntimeError,), {})
    stubs["letsencrypt_consistency"].le_cache_write_lock = Mock()
    module = ModuleType("bw_push_configs_unconfirmed")
    module.__dict__["__file__"] = str(JOB_PATH)
    with patch.dict(sys.modules, stubs):
        exec(compile(tree, str(JOB_PATH), "exec"), module.__dict__)  # noqa: S102
    module.LOGGER = Mock()
    return module


PUSH = _load_definitions()
SLOW = {"status": "error", "msg": "reload failed: timed out waiting for new workers after 20s", "generation": "7:1:1000.5"}
BAD = {"status": "error", "msg": 'config check failed: nginx: [emerg] unknown directive "bogus"'}
OK = {"status": "success", "msg": "reload successful"}


def _caller(hosts):
    caller = Mock()
    caller.apis = []
    for host in hosts:
        api = Mock()
        api.endpoint = f"http://{host}:5000"
        caller.apis.append(api)
    return caller


def test_a_slow_confirmation_is_a_candidate_for_the_readiness_check():
    assert PUSH._reload_left_applied({"bw-1": SLOW}, _caller(["bw-1"]))


def test_a_refused_configuration_is_not():
    assert not PUSH._reload_left_applied({"bw-1": BAD}, _caller(["bw-1"]))


def test_an_instance_that_never_answered_is_not():
    assert not PUSH._reload_left_applied({"bw-1": SLOW}, _caller(["bw-1", "bw-2"]))


class Clock:
    """A fake monotonic clock: pausing advances it, so a 45 s wait costs nothing."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def pause(self, seconds):
        self.now += seconds


def _wait(responses, hosts, probe, wait=45, poll=3):
    clock = Clock()
    ready = PUSH._generations_became_ready(_caller(hosts), responses, probe=probe, wait=wait, poll=poll, clock=clock, pause=clock.pause)
    return ready, clock.now


def test_a_generation_that_becomes_ready_later_is_kept():
    answers = iter([False, False, True])
    ready, waited = _wait({"bw-1": SLOW}, ["bw-1"], lambda api, generation, budget=None: next(answers))
    assert ready and waited == 6


def test_the_probe_asks_about_the_generation_the_reload_named():
    asked = []
    _wait({"bw-1": SLOW}, ["bw-1"], lambda api, generation, budget=None: asked.append(generation) or True)
    assert asked == ["7:1:1000.5"]


def test_a_generation_that_never_becomes_ready_is_given_up_after_the_bounded_wait():
    ready, waited = _wait({"bw-1": SLOW}, ["bw-1"], lambda api, generation, budget=None: False)
    assert not ready
    assert 45 <= waited <= 48, "the wait is bounded by READINESS_WAIT, not open ended"


def _declared_wait(monkeypatch, ready_at):
    """The job's own wait (no `wait=` given) after a reload that declared 90 s, for 30 services of which 25 are gone since."""
    monkeypatch.delenv("RELOAD_MIN_TIMEOUT", raising=False)
    counts = iter([30, 5, 5])
    monkeypatch.setattr(PUSH, "_service_count", lambda: next(counts))
    caller = _caller(["bw-1"])
    caller.send_to_apis = lambda *args, **kwargs: (False, {"bw-1": SLOW})
    _, responses = PUSH._trigger_reload(caller)
    clock = Clock()
    ready = PUSH._generations_became_ready(
        caller,
        responses,
        probe=lambda api, generation, budget=None: ready_at is not None and clock.now >= ready_at,
        clock=clock,
        pause=clock.pause,
    )
    return ready, clock.now


def test_a_generation_ready_after_45_seconds_is_kept_while_the_declared_read_timeout_lasts(monkeypatch):
    assert _declared_wait(monkeypatch, 60) == (True, 60)


def test_a_generation_that_never_becomes_ready_is_given_up_at_the_declared_read_timeout(monkeypatch):
    assert _declared_wait(monkeypatch, None) == (False, 90)


def test_an_instance_that_names_no_generation_is_not_trusted():
    """An older instance answers the timeout without a generation: nothing to ask about, so restore as before."""
    answer = {"status": "error", "msg": SLOW["msg"]}
    ready, waited = _wait({"bw-1": answer}, ["bw-1"], lambda api, generation, budget=None: True)
    assert not ready and waited == 0


def test_every_slow_instance_has_to_become_ready_and_the_confirmed_ones_are_not_asked():
    other = dict(SLOW, generation="8:1:1000.9")
    asked = []

    def probe(api, generation, budget=None):
        asked.append((api.endpoint, generation))
        return generation == "7:1:1000.5"

    ready, _ = _wait({"bw-1": SLOW, "bw-2": other, "bw-3": OK}, ["bw-1", "bw-2", "bw-3"], probe, wait=6)
    assert not ready
    assert all(endpoint != "http://bw-3:5000" for endpoint, _ in asked)
    assert PUSH._generations_became_ready(_caller(["bw-1", "bw-2"]), {"bw-1": SLOW, "bw-2": other}, probe=lambda api, generation, budget=None: True)


def test_a_probe_that_raises_counts_as_not_ready_instead_of_ending_the_job():
    def probe(api, generation, budget=None):
        raise OSError("connection refused")

    ready, _ = _wait({"bw-1": SLOW}, ["bw-1"], probe, wait=6)
    assert not ready


def _run_main_flow(responses, *, became_ready=False, restore_ok=True, restore_deferred_error=None, remember_error=None, put_back=True):
    """Run the shipped post-push section of push-configs with a reload that answered `responses`."""
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"))
    main = next(
        node
        for node in tree.body
        if isinstance(node, ast.Try) and any(isinstance(stmt, ast.If) and ast.unparse(stmt.test) == "reload_ok" for stmt in node.body)
    )
    begin = next(i for i, stmt in enumerate(main.body) if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "(reload_ok, reload_responses)")
    calls = Mock()
    caller = _caller(list(responses))
    namespace = dict(
        _trigger_reload=lambda api_caller: (False, responses),
        _record_failover=calls.record,
        _reload_left_applied=PUSH._reload_left_applied,
        _reload_not_attempted=PUSH._reload_not_attempted,
        is_not_attempted_reply=PUSH.is_not_attempted_reply,
        _generations_became_ready=lambda *args, **kwargs: became_ready,
        _host_of=PUSH._host_of,
        _restore_from_snapshots=calls.restore,
        _confirmed_instances=PUSH._confirmed_instances,
        _mark_failover=calls.mark_failover,
        _remember_confirmed_set=calls.remember,
        _restore_deferred_hosts=calls.restore_deferred,
        _note_failed_reload=calls.note_failed,
        _forget_failed_reloads=calls.forget,
        acknowledge_changes=calls.acknowledge,
        note_deferral=calls.defer,
        LOGGER=Mock(),
        api_caller=caller,
        db=object(),
        client=object(),
        change_fingerprint="abc",
        caches_materialized=True,
        custom_configs_materialized=True,
        metadata_snapshot={},
        rendered_path=Path("."),
        instances=[],
        target_hostnames=[],
        states={},
        capture_dir=Path("."),
        status=0,
        owed_push=None,
        _settle_owed_push=calls.settle,
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _tolerated_push_failures=lambda instances: [],
        sys_exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )
    calls.restore.return_value = [] if restore_ok else [{"hostname": "bw-1"}]
    calls.restore_deferred.side_effect = restore_deferred_error
    calls.remember.side_effect = remember_error
    calls.restore_deferred.return_value = put_back
    with pytest.raises(SystemExit) as exit_info:
        exec(compile(ast.Module(body=main.body[begin:], type_ignores=[]), str(JOB_PATH), "exec"), namespace)  # noqa: S102
    return exit_info.value.code, calls


def test_a_generation_that_became_ready_is_kept_and_acknowledged_like_a_confirmed_reload():
    code, calls = _run_main_flow({"bw-1": SLOW}, became_ready=True)
    assert code == 0
    calls.restore.assert_not_called()
    calls.mark_failover.assert_not_called()
    calls.acknowledge.assert_called_once()
    calls.remember.assert_called_once()
    calls.forget.assert_called_once()
    calls.note_failed.assert_not_called()
    recorded = calls.record.call_args.args[1]
    assert recorded["bw-1"]["status"] == "success", "the banner must be cleared, not set"


def test_a_generation_that_never_became_ready_is_restored_and_counted():
    code, calls = _run_main_flow({"bw-1": SLOW}, became_ready=False)
    assert code == 2
    calls.restore.assert_called_once()
    calls.acknowledge.assert_not_called()
    calls.note_failed.assert_called_once()
    assert calls.record.call_args.args[1] == {"bw-1": SLOW}, "the original verdict is what the banner shows"


def test_a_refused_configuration_is_restored_without_asking_about_readiness():
    code, calls = _run_main_flow({"bw-1": BAD}, became_ready=True)
    assert code == 2
    calls.restore.assert_called_once()
    calls.mark_failover.assert_not_called()
    calls.note_failed.assert_called_once()


def test_a_refused_configuration_that_cannot_be_restored_is_still_marked_failover():
    _, calls = _run_main_flow({"bw-1": BAD}, restore_ok=False)
    calls.mark_failover.assert_called_once()


# ── full-push retries are bounded per change ─────────────────────────────────────────────────────────────────────


class FakeBroker:
    """A broker whose `expire` can be made to fail, and whose MULTI/EXEC applies all of its commands or none."""

    def __init__(self, expire_fails=False):
        self.values = {}
        self.ttl = {}
        self.expire_fails = expire_fails

    def get(self, key):
        return self.values.get(key)

    def incr(self, key):
        self.values[key] = int(self.values.get(key, 0)) + 1

    def expire(self, key, seconds):
        if self.expire_fails:
            raise OSError("connection lost")
        self.ttl[key] = seconds

    def delete(self, key):
        self.values.pop(key, None)

    def pipeline(self, transaction=True):
        assert transaction, "a pipeline without MULTI/EXEC is not atomic"
        broker, queued = self, []

        class Pipe:
            def incr(self, key):
                queued.append(("incr", key))

            def expire(self, key, seconds):
                queued.append(("expire", key, seconds))

            def execute(self):
                values, ttl = dict(broker.values), dict(broker.ttl)
                try:
                    for command, *args in queued:
                        getattr(broker, command)(*args)
                except Exception:
                    broker.values, broker.ttl = values, ttl
                    raise

        return Pipe()


PENDING = {"custom_configs_changed": True, "last_custom_configs_change": "2026-11-20T10:00:00", "plugins_config_changed": {}}


def test_nothing_pending_has_no_fingerprint_so_a_loading_instance_re_push_is_never_bounded():
    assert PUSH._change_fingerprint({"custom_configs_changed": False, "plugins_config_changed": {}}) is None
    assert PUSH._change_fingerprint("could not read") is None


def test_the_fingerprint_follows_the_change_not_the_clock():
    assert PUSH._change_fingerprint(PENDING) == PUSH._change_fingerprint(dict(PENDING))
    assert PUSH._change_fingerprint(PENDING) != PUSH._change_fingerprint(dict(PENDING, last_custom_configs_change="2026-11-20T10:05:00"))


def test_the_third_failed_reload_for_one_change_stops_the_next_full_push():
    broker, fingerprint = FakeBroker(), PUSH._change_fingerprint(PENDING)
    for _ in range(PUSH.FULL_PUSH_RETRIES - 1):
        PUSH._note_failed_reload(broker, fingerprint)
        assert not PUSH._retries_exhausted(broker, fingerprint)
    PUSH._note_failed_reload(broker, fingerprint)
    assert PUSH._retries_exhausted(broker, fingerprint)
    assert broker.ttl[PUSH.FULL_PUSH_RETRY_KEY + fingerprint] == PUSH.FULL_PUSH_RETRY_TTL, "the memory expires on its own"


def test_a_new_change_and_a_success_both_start_from_zero():
    broker, fingerprint = FakeBroker(), PUSH._change_fingerprint(PENDING)
    for _ in range(PUSH.FULL_PUSH_RETRIES):
        PUSH._note_failed_reload(broker, fingerprint)
    assert not PUSH._retries_exhausted(broker, PUSH._change_fingerprint(dict(PENDING, last_custom_configs_change="2026-11-20T11:00:00")))
    PUSH._forget_failed_reloads(broker, fingerprint)
    assert not PUSH._retries_exhausted(broker, fingerprint)


def test_without_a_broker_nothing_is_bounded_or_raises():
    assert not PUSH._retries_exhausted(None, "abc")
    PUSH._note_failed_reload(None, "abc")
    PUSH._forget_failed_reloads(None, "abc")


def test_a_broker_that_fails_never_blocks_the_push():
    broken = Mock()
    broken.get.side_effect = OSError("down")
    broken.incr.side_effect = OSError("down")
    assert not PUSH._retries_exhausted(broken, "abc")
    PUSH._note_failed_reload(broken, "abc")


def test_the_main_flow_stops_before_any_work_when_the_bound_is_reached():
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"))
    main = next(
        node
        for node in tree.body
        if isinstance(node, ast.Try) and any(isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "db" for stmt in node.body)
    )
    guard = next(stmt for stmt in main.body if isinstance(stmt, ast.If) and "_retries_exhausted" in ast.unparse(stmt.test))
    # Nothing that does work (purge, instances, render, push) may sit between the metadata snapshot and the guard.
    names = [ast.unparse(stmt).split("(")[0] for stmt in main.body]
    assert main.body.index(guard) < next(i for i, name in enumerate(names) if "_purge_retired_caches" in name)
    calls = Mock()
    namespace = dict(
        _retries_exhausted=lambda client, fingerprint: True,
        change_fingerprint="abc",
        client=object(),
        FULL_PUSH_RETRIES=3,
        FULL_PUSH_RETRY_TTL=1800,
        note_deferral=calls.defer,
        LOGGER=Mock(),
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _tolerated_push_failures=lambda instances: [],
        sys_exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )
    with pytest.raises(SystemExit) as exit_info:
        exec(compile(ast.Module(body=[guard], type_ignores=[]), str(JOB_PATH), "exec"), namespace)  # noqa: S102
    assert exit_info.value.code == 0
    calls.defer.assert_called_once()


# ── a plugin whose uninstall is pending is no longer shipped by either worker ────────────────────────────────────


def _plugins_db(plugins):
    db = Mock()
    db.get_plugins.return_value = plugins
    return db


def test_a_plugin_without_an_archive_loses_its_stale_directory_on_a_warm_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(PUSH, "CONFIRMED_SET_PATH", tmp_path / "state" / "confirmed.json")
    stale = tmp_path / "pending"
    stale.mkdir()
    (stale / "plugin.json").write_text("{}")
    (tmp_path / "gone").mkdir()
    PUSH._materialize_plugins(_plugins_db([{"id": "pending", "data": None}]), tmp_path, pro=False)
    assert not stale.exists(), "its files must stop shipping, exactly as on a fresh worker that has nothing to extract"
    assert (tmp_path / "gone").exists(), "no row and not written by this job: it can be the operator's only copy"


def test_a_fresh_worker_ships_nothing_for_it_either(tmp_path):
    PUSH._materialize_plugins(_plugins_db([{"id": "pending", "data": None}]), tmp_path, pro=False)
    assert list(tmp_path.iterdir()) == []


def test_a_plugin_with_an_archive_is_extracted_and_kept(tmp_path):
    import io
    import tarfile

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        payload = b"{}"
        info = tarfile.TarInfo("kept/plugin.json")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    PUSH._materialize_plugins(_plugins_db([{"id": "kept", "data": buffer.getvalue()}, {"id": "pending", "data": None}]), tmp_path, pro=False)
    assert (tmp_path / "kept" / "plugin.json").is_file()
    assert not (tmp_path / "pending").exists()


def test_the_probe_reads_the_ready_answer_of_the_generation_route():
    api = Mock()
    api.request.return_value = (True, "", 200, {"status": "success", "msg": "ready"})
    assert PUSH._generation_ready(api, "7:1:1000.5")
    assert api.request.call_args.args == ("GET", "/reload/generation?token=7%3A1%3A1000.5"), "the token is percent-encoded"
    api.request.return_value = (True, "", 200, {"status": "success", "msg": "pending"})
    assert not PUSH._generation_ready(api, "7:1:1000.5")
    api.request.return_value = (False, "refused", None, None)
    assert not PUSH._generation_ready(api, "7:1:1000.5")
    api.request.return_value = (True, "", 503, {"status": "error", "msg": "ready"})
    assert not PUSH._generation_ready(api, "7:1:1000.5"), "only a 200 answer counts"


# ── a reload that was never attempted is deferred, not restored or counted ───────────────────────────────────────

NOT_ATTEMPTED = {"status": "error", "msg": "reload not attempted: nginx -t did not finish inside the 25s budget"}


def test_a_reload_that_was_never_attempted_is_deferred_without_restore_failover_or_failure_count():
    code, calls = _run_main_flow({"bw-1": NOT_ATTEMPTED}, became_ready=True)
    assert code == 0, "nothing failed: the changes simply stay pending for the next dispatch"
    calls.restore.assert_not_called()
    calls.mark_failover.assert_not_called()
    calls.note_failed.assert_not_called()
    calls.acknowledge.assert_not_called()
    calls.remember.assert_not_called()
    calls.defer.assert_called_once()
    assert "not attempted" in calls.defer.call_args.args[0]


def test_a_mix_of_not_attempted_and_a_real_refusal_is_still_restored():
    _, calls = _run_main_flow({"bw-1": NOT_ATTEMPTED, "bw-2": BAD})
    calls.restore.assert_called_once()
    calls.note_failed.assert_called_once()


def test_the_not_attempted_verdict_needs_every_instance_to_have_answered():
    assert PUSH._reload_not_attempted({"bw-1": NOT_ATTEMPTED}, _caller(["bw-1"]))
    assert PUSH._reload_not_attempted({"bw-1": NOT_ATTEMPTED, "bw-2": OK}, _caller(["bw-1", "bw-2"]))
    assert not PUSH._reload_not_attempted({"bw-1": NOT_ATTEMPTED}, _caller(["bw-1", "bw-2"])), "an unanswered instance is unknown"
    assert not PUSH._reload_not_attempted({"bw-1": OK}, _caller(["bw-1"])), "nothing was skipped"
    assert not PUSH._reload_not_attempted({"bw-1": BAD}, _caller(["bw-1"]))
    assert not PUSH._reload_not_attempted({"bw-1": SLOW}, _caller(["bw-1"]))


# ── one verdict per host: a skipped host is deferred, a timed-out host is asked ──────────────────────────────────────


def test_a_skipped_host_next_to_a_slow_one_is_still_a_candidate_for_the_readiness_check():
    assert PUSH._reload_left_applied({"bw-1": NOT_ATTEMPTED, "bw-2": SLOW}, _caller(["bw-1", "bw-2"]))
    assert not PUSH._reload_left_applied({"bw-1": NOT_ATTEMPTED, "bw-2": BAD}, _caller(["bw-1", "bw-2"])), "a real refusal restores"


def test_the_readiness_check_does_not_ask_a_host_that_never_attempted_its_reload():
    asked = []

    def probe(api, generation, budget=None):
        asked.append(api.endpoint)
        return True

    ready, _ = _wait({"bw-1": NOT_ATTEMPTED, "bw-2": SLOW}, ["bw-1", "bw-2"], probe)
    assert ready, "the skipped host has no generation: it must not make the slow host's check fail"
    assert asked == ["http://bw-2:5000"]


def test_a_skipped_host_and_a_slow_host_that_became_ready_defer_without_restore_or_failure_count():
    code, calls = _run_main_flow({"bw-1": NOT_ATTEMPTED, "bw-2": SLOW}, became_ready=True)
    assert code == 0
    calls.restore.assert_not_called()
    calls.mark_failover.assert_not_called()
    calls.note_failed.assert_not_called()
    calls.acknowledge.assert_not_called()  # the skipped host still owes the change
    calls.remember.assert_not_called()
    calls.defer.assert_called_once()
    recorded = calls.record.call_args.args[1]
    assert recorded["bw-2"]["status"] == "success", "the late-ready host cleared its banner entry"
    assert recorded["bw-1"] == NOT_ATTEMPTED, "the skipped host gives no verdict"


def test_a_skipped_host_and_a_slow_host_that_never_became_ready_restore_and_count():
    code, calls = _run_main_flow({"bw-1": NOT_ATTEMPTED, "bw-2": SLOW}, became_ready=False)
    assert code == 2
    calls.restore.assert_called_once()
    calls.note_failed.assert_called_once()
    calls.acknowledge.assert_not_called()


def test_a_slow_host_that_became_ready_next_to_a_confirmed_one_is_acknowledged():
    code, calls = _run_main_flow({"bw-1": OK, "bw-2": SLOW}, became_ready=True)
    assert code == 0
    calls.acknowledge.assert_called_once()
    calls.restore.assert_not_called()


# ── the failure count and its expiry are one operation ───────────────────────────────────────────────────────────


def test_a_failed_expire_never_leaves_a_count_without_a_ttl():
    broker, fingerprint = FakeBroker(expire_fails=True), PUSH._change_fingerprint(PENDING)
    for _ in range(PUSH.FULL_PUSH_RETRIES + 2):
        PUSH._note_failed_reload(broker, fingerprint)
    key = PUSH.FULL_PUSH_RETRY_KEY + fingerprint
    assert key not in broker.values, "a count that never expires would block this change for good"
    assert not PUSH._retries_exhausted(broker, fingerprint)


def test_the_count_and_its_expiry_go_through_one_transaction():
    broker, fingerprint = FakeBroker(), PUSH._change_fingerprint(PENDING)
    PUSH._note_failed_reload(broker, fingerprint)
    key = PUSH.FULL_PUSH_RETRY_KEY + fingerprint
    assert broker.values[key] == 1 and broker.ttl[key] == PUSH.FULL_PUSH_RETRY_TTL


# ── the readiness check shares ONE deadline across the instances ─────────────────────────────────────────────────


def _real_wait(hosts, probe, wait):
    from time import monotonic

    responses = {host: SLOW for host in hosts}
    started = monotonic()
    ready = PUSH._generations_became_ready(_caller(hosts), responses, probe=probe, wait=wait, poll=0.05)
    return ready, monotonic() - started


def test_slow_instances_are_asked_at_the_same_time_not_one_after_another():
    from time import sleep

    hosts = [f"bw-{n}" for n in range(8)]

    def slow(api, generation, budget=None):
        sleep(0.4)
        return True

    ready, took = _real_wait(hosts, slow, wait=3.0)
    assert ready
    assert took < 1.5, f"eight 0.4 s probes took {took:.1f}s: they ran one after another"


def test_the_whole_wait_never_exceeds_its_limit_even_when_probes_hang():
    from time import sleep

    def hung(api, generation, budget=None):
        sleep(3)
        return True

    ready, took = _real_wait([f"bw-{n}" for n in range(8)], hung, wait=0.5)
    assert not ready
    assert took < 1.5, f"a 0.5 s wait took {took:.1f}s"


def test_each_probe_is_given_only_what_is_left_of_the_deadline():
    budgets = []
    clock = Clock()

    def probe(api, generation, budget=None):
        budgets.append(budget)
        return False

    PUSH._generations_became_ready(_caller(["bw-1"]), {"bw-1": SLOW}, probe=probe, wait=10, poll=4, clock=clock, pause=clock.pause)
    assert budgets == [10, 6, 2], "every probe is given the time left to the one deadline, never a fresh allowance"


def test_the_probe_request_is_capped_by_the_budget_it_was_given():
    api = Mock()
    api.request.return_value = (True, "", 200, {"msg": "ready"})
    PUSH._generation_ready(api, "7:1:1000.5", 2)
    assert api.request.call_args.kwargs["timeout"] == (2, 2)
    PUSH._generation_ready(api, "7:1:1000.5")
    assert api.request.call_args.kwargs["timeout"] == (5, 10)


def test_a_probe_still_running_when_the_wait_ends_cannot_hold_the_job_open():
    """A pool worker is joined at interpreter exit, so an abandoned request kept the whole job alive past its deadline."""
    import threading
    from time import sleep

    release = threading.Event()

    def hung(api, generation, budget=None):
        release.wait(5)
        return True

    try:
        ready, took = _real_wait(["bw-1", "bw-2"], hung, wait=0.3)
        assert not ready and took < 1.5
        stragglers = [thread for thread in threading.enumerate() if thread.name == "bw-readiness"]
        assert stragglers, "the probes are still running: that is the situation under test"
        assert all(thread.daemon for thread in stragglers), "a non-daemon straggler is joined by Python at exit"
    finally:
        release.set()
        sleep(0.05)


def test_the_probe_does_not_go_through_the_pooled_caller():
    """ApiCaller's own thread pool is joined at exit and its busy retry would triple the request budget."""
    source = (JOB_PATH.parents[3] / "utils" / "reload_confirmation.py").read_text(encoding="utf-8")
    probe = source[source.index("def generation_ready(") : source.index("def ask_in_background(")]
    assert "ApiCaller(" not in probe and "send_to_apis" not in probe


# ── what the deferral and the confirmed reload do with the files ─────────────────────────────────────────────────


def test_a_deferred_reload_puts_the_last_accepted_files_back_without_restoring_or_remembering():
    code, calls = _run_main_flow({"bw-1": NOT_ATTEMPTED}, became_ready=True)
    assert code == 0
    calls.restore_deferred.assert_called_once()
    assert calls.restore_deferred.call_args.args[3] == {"bw-1": NOT_ATTEMPTED}
    calls.restore.assert_not_called()
    calls.remember.assert_not_called()


def test_a_failed_put_back_is_not_a_clean_deferral():
    """The candidate stays on the deferred host: the run reports it, the changes stay pending, and no retry budget is spent."""
    for kwargs in ({"put_back": False}, {"restore_deferred_error": OSError("disk full")}):
        code, calls = _run_main_flow({"bw-1": NOT_ATTEMPTED}, **kwargs)
        assert code == 2, "a caller must be able to tell this from a clean deferral (exit 0)"
        calls.acknowledge.assert_not_called()
        calls.note_failed.assert_not_called()
        calls.mark_failover.assert_not_called()
        calls.restore.assert_not_called()


def test_a_clean_deferral_still_exits_zero():
    code, calls = _run_main_flow({"bw-1": NOT_ATTEMPTED}, put_back=True)
    assert code == 0
    calls.defer.assert_called_once()
    calls.acknowledge.assert_not_called()


def test_a_confirmed_reload_remembers_the_confirmed_set_and_survives_a_failure_to_do_so():
    code, calls = _run_main_flow({"bw-1": SLOW}, became_ready=True)
    assert code == 0
    calls.remember.assert_called_once()
    code, calls = _run_main_flow({"bw-1": SLOW}, became_ready=True, remember_error=OSError("disk full"))
    assert code == 0, "the reload is confirmed; a missing set only costs a later restore"
    calls.acknowledge.assert_called_once()


def test_a_refused_or_unconfirmed_reload_never_replaces_the_confirmed_set():
    for responses, ready in (({"bw-1": BAD}, True), ({"bw-1": SLOW}, False)):
        _, calls = _run_main_flow(responses, became_ready=ready)
        calls.remember.assert_not_called()
        calls.restore_deferred.assert_not_called()
