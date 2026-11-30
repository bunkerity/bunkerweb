"""The recorded state of an instance is what that instance last CONFIRMED, whichever writer promotes last.

Two writers publish to the same instances: a full push (`push-configs`) and a job-driven round (`worker/tasks.py`). The generation
token a reload answers with is random and local to the instance, so the two cannot be ordered by comparing what they confirmed;
they are not interleaved instead (`instance_state.publication_lock`: send, reload and promotion belong to one writer at a time).
Each test makes the interleaving that used to break happen on purpose (a hook inside the first writer's send starts the other
writer in a thread) with DIFFERENT cache contents on each side, in both orders, and then compares the state's cache with the cache
of the reload that was confirmed last.
"""

import ast
import threading
from contextlib import ExitStack
from unittest.mock import Mock

import pytest

import instance_state
from test_delivery_guarantees import TASKS
from test_job_cache_recovery import OK, Push
from test_state_serialization import SNAP

JOB_PATH, Fleet = SNAP.JOB_PATH, SNAP.Fleet
_instance, _live, _load, _main_body, _push_and_confirm, _rendered = (
    SNAP._instance,
    SNAP._live,
    SNAP._load,
    SNAP._main_body,
    SNAP._push_and_confirm,
    SNAP._rendered,
)

FULL_CACHE = {"cache.txt": "cache-full"}  # what the full push sends and promotes
ROUND_CACHE = {"job.txt": "new"}  # what the job-driven round sends and promotes


class Writers:
    """One instance with a confirmed state, a full push that uses the publication lock like the main flow, and the shipped round."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp_path = tmp_path
        self.instance = _instance("bw-1")
        self.job = Push(tmp_path, monkeypatch, [self.instance])
        self.push = _load(tmp_path)
        self.push.CONFIRMED_SET_PATH = self.job.root
        self.fleet = Fleet(self.push, ["bw-1"])
        _push_and_confirm(self.push, tmp_path, self.fleet, [self.instance], "old")
        self.events = []  # in the order things really happened
        self.confirmed = []  # the writers whose reload was confirmed, in order
        self.errors = []
        self.round_sent = threading.Event()
        self.full_done = threading.Event()
        self.let_round_reload = threading.Event()
        self.let_full_confirm = threading.Event()
        self.job.apis.send_to_apis = self._round_reload
        self.job.during_send = self._round_send

    def _round_send(self):
        self.events.append("round:send")
        self.round_sent.set()

    def _round_reload(self, *args, **kwargs):
        self.let_round_reload.wait(10)
        self.events.append("round:reload")
        self.confirmed.append("round")
        return True, {"bw-1": OK}

    def full_publication(self):
        """What the main flow of push-configs does for one candidate: own the publication, send, confirm, promote."""
        try:
            with self.push.instance_state.publication_lock(self.job.root, timeout=10):
                _live(self.push, "full")
                capture = self.push._new_capture()
                self.fleet.during_send = lambda: self.events.append("full:send") or self.when_full_sent()
                assert self.push._push_captured(self.fleet._caller([self.instance]), [self.instance], _rendered(self.tmp_path, "full"), capture)
                self.let_full_confirm.wait(10)
                self.events.append("full:reload")
                self.confirmed.append("full")
                assert self.push._remember_confirmed_set(capture, [self.instance]) == []
                self.push.rmtree(capture)
                self.events.append("full:promoted")
        except BaseException as exc:  # reported by the test, a thread cannot raise into it
            self.errors.append(exc)
        finally:
            self.let_round_reload.set()
            self.full_done.set()

    def round(self):
        try:
            self.job.run()
        except BaseException as exc:
            self.errors.append(exc)

    def when_full_sent(self):  # replaced by the scenario
        pass

    def state_cache(self):
        return self.job.cache_of(self.instance)

    def expected(self):
        return FULL_CACHE if self.confirmed[-1] == "full" else ROUND_CACHE


def _in_thread(target):
    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread


def test_a_round_that_starts_during_a_full_push_waits_for_it_and_the_state_ends_on_the_last_confirmed_cache(tmp_path, monkeypatch):
    """The reviewer's order: the full push sent cache A, the round starts and would send cache B, the full push promotes A."""
    w = Writers(tmp_path, monkeypatch)
    threads = []

    def start_round():
        threads.append(_in_thread(w.round))
        w.round_sent.wait(0.5)  # the round is blocked on the publication lock: this times out. Without the lock it sends at once

    w.when_full_sent = start_round
    w.let_full_confirm.set()
    full = _in_thread(w.full_publication)
    full.join(30)
    threads[0].join(30)
    assert w.errors == []
    assert w.events == ["full:send", "full:reload", "full:promoted", "round:send", "round:reload"], w.events
    assert w.confirmed[-1] == "round"
    assert w.state_cache() == w.expected() == ROUND_CACHE, "the instance last confirmed the round's cache, and its state says so"
    assert w.job.leftovers() == []


def test_a_full_push_that_starts_during_a_round_waits_for_it_and_the_state_ends_on_the_last_confirmed_cache(tmp_path, monkeypatch):
    """The other order: the round sent cache B, the full push starts and would send cache A before the round has confirmed B."""
    w = Writers(tmp_path, monkeypatch)
    threads = []
    w.let_round_reload.set()

    def full_starts():
        w.events.append("round:send")
        threads.append(_in_thread(w.full_publication))
        w.full_done.wait(0.5)  # blocked on the publication lock: this times out. Without the lock the whole full push runs here

    w.job.during_send = full_starts
    w.let_full_confirm.set()
    w.round()
    threads[0].join(30)
    assert w.errors == []
    assert w.events == ["round:send", "round:reload", "full:send", "full:reload", "full:promoted"], w.events
    assert w.confirmed[-1] == "full"
    assert w.state_cache() == w.expected() == FULL_CACHE
    assert w.job.leftovers() == []


def test_a_round_that_cannot_get_the_publication_in_time_sends_nothing_and_leaves_the_push_owed(tmp_path, monkeypatch):
    w = Writers(tmp_path, monkeypatch)
    monkeypatch.setitem(TASKS.publication_lock.__wrapped__.__globals__, "PUBLICATION_WAIT", 0.2)
    sent = []
    w.job.apis.send_files = lambda *a, **k: sent.append(a) or True
    from test_job_cache_recovery import _LockRedis, _with_redis

    client = _LockRedis()
    with instance_state.publication_lock(w.job.root):
        with _with_redis(client):
            TASKS._request_reload_debounced(w.job.apis, "redis://broker:6379/0", Mock())
    assert sent == [], "nothing was sent to the instances while another writer owned the publication"
    assert TASKS.RELOAD_OWED_KEY in client.keys, "the push is owed: the next job carries it"
    assert TASKS.RELOAD_LOCK_KEY not in client.keys, "and the reload lock is not left behind"
    assert w.state_cache() == {"cache.txt": "cache-old"}


def test_the_publication_lock_is_exclusive_bounded_and_dropped_with_its_holder(tmp_path):
    root = tmp_path / "accepted"
    with instance_state.publication_lock(root):
        with pytest.raises(instance_state.StateLockError, match="still held"):
            with instance_state.publication_lock(root, timeout=0.2):
                pytest.fail("two owners of one publication")
        with instance_state.state_lock(root, timeout=0.2):
            pass  # the short state steps taken inside a publication never wait on it
    with instance_state.publication_lock(root, timeout=0.2):
        pass
    assert instance_state.publication_lock_path(root) == tmp_path / "accepted.publish"


# ── push-configs: the lock is taken where the main flow reads the states, and a refusal sends nothing ────────────────────


def _publication_statement():
    main = _main_body()
    index = next(i for i, stmt in enumerate(main.body) if "publication.enter_context" in ast.unparse(stmt))
    states = next(i for i, stmt in enumerate(main.body) if ast.unparse(stmt).startswith("states = _recovery_states("))
    return main.body[index], index, states


def test_push_configs_owns_the_publication_before_it_reads_the_states_it_may_restore():
    statement, taken, read = _publication_statement()
    assert taken < read, "the states a restore puts back are read after the other writer is out of the way"
    assert "instance_state.publication_lock(CONFIRMED_SET_PATH)" in ast.unparse(statement)
    final = ast.unparse(ast.Module(body=_main_body().finalbody, type_ignores=[]))
    assert "publication.close()" in final, "released however the run ends"


def test_push_configs_sends_nothing_when_the_publication_cannot_be_owned(tmp_path):
    push = _load(tmp_path)
    statement, _taken, _read = _publication_statement()

    def refuse(root):
        raise instance_state.StateLockError("still held after 600s")

    push.instance_state = Mock(publication_lock=refuse, StateLockError=instance_state.StateLockError, StateRootError=instance_state.StateRootError)
    exits = []
    namespace = {**push.__dict__, "publication": ExitStack(), "sys_exit": lambda code: (exits.append(code), (_ for _ in ()).throw(SystemExit(code)))[1]}
    with pytest.raises(SystemExit):
        exec(compile(ast.fix_missing_locations(ast.Module(body=[statement], type_ignores=[])), str(JOB_PATH), "exec"), namespace)  # noqa: S102
    assert exits == [2]
    assert any("Nothing was sent" in str(call) for call in push.LOGGER.error.call_args_list)
