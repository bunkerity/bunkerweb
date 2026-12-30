"""The `push-configs` lease is short, renewed by the push that holds it, and freed soon after that push dies.

A push releases its lease in a `finally`, which a SIGKILL never reaches. With one long expiry every later push skipped for up to
30 minutes, exited 0 and left the operator's change unapplied. The expiry is now about a minute, renewed while the push runs.

Everything runs against a real ``redis-server`` (skipped when the binary is missing): the compare-and-act steps are Lua.
"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest
import redis

import push_lease
import test_snapshot_all_kinds as snapshot

ROOT = Path(__file__).resolve().parents[3]
# Seconds of expiry the tests give the lease: the job's own LOCK_TTL scaled down, so a long expiry stays long (1800 s would be 90 s).
SCALE = 1 / 20

# The real job, run as a script up to the first thing it does with the lease: it reads the metadata, where the "push" blocks.
RUNNER = textwrap.dedent("""
    import ast, logging, sys, time
    from pathlib import Path
    from types import ModuleType
    from unittest.mock import Mock

    job, inside, hold, scale = Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
    logging.basicConfig(level=logging.INFO)
    sys.path[:0] = [str(job.parents[3] / name) for name in ("utils", "api", "db")]

    def get_metadata():
        inside.touch()
        time.sleep(hold)
        raise SystemExit(0)

    stubs = {name: ModuleType(name) for name in ("API", "ApiCaller", "Database", "logger", "letsencrypt_consistency")}
    stubs["API"].API = Mock()
    stubs["ApiCaller"].ApiCaller = Mock()
    stubs["Database"].Database = Mock(return_value=Mock(get_metadata=get_metadata))
    stubs["logger"].setup_logger = stubs["logger"].getLogger = lambda *a, **k: logging.getLogger("push")
    stubs["letsencrypt_consistency"].le_cache_write_lock = Mock()
    sys.modules.update(stubs)

    tree = ast.parse(job.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "LOCK_TTL":
            node.value.value = int(node.value.value * scale)
    exec(compile(tree, str(job), "exec"), {"__name__": "__main__", "__file__": str(job)})
    """)


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def broker(tmp_path, monkeypatch):
    server = shutil.which("redis-server")
    if not server:
        pytest.skip("redis-server is not installed")
    port = _free_port()
    process = subprocess.Popen(
        [server, "--port", str(port), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no", "--dir", str(tmp_path)],
        stdout=subprocess.DEVNULL,
    )
    client = redis.Redis(port=port, socket_timeout=0.2, retry=None)
    leases, acquire = [], push_lease.PushLease.acquire
    monkeypatch.setattr(push_lease.PushLease, "acquire", lambda self, reclaimable: leases.append(self) or acquire(self, reclaimable))
    try:
        _wait_for(lambda: _answers(client))
        client.url, client.process = f"redis://127.0.0.1:{port}/0", process
        yield client
    finally:
        process.send_signal(signal.SIGCONT)
        # A test that keeps its lease would leave a renewal thread and its sockets for the rest of the session.
        for lease in leases:
            lease.release()
        for thread in threading.enumerate():
            if thread.name == "bw-push-lease":
                thread.join(timeout=5)
        client.close()
        process.kill()
        process.wait()


def _answers(client):
    try:
        return client.ping()
    except redis.RedisError:
        return False


def _wait_for(condition, timeout=20.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def _start_push(tmp_path, broker, name, hold):
    """A `push-configs` run in a process of its own. `inside` appears once it holds the lease and is pushing."""
    runner = tmp_path / "runner.py"
    runner.write_text(RUNNER)
    inside = tmp_path / f"{name}.inside"
    env = os.environ | {"CELERY_BROKER_URL": broker.url, "BW_JOB_RUN_ID": name}
    log = (tmp_path / f"{name}.log").open("w")
    process = subprocess.Popen(
        [sys.executable, str(runner), str(snapshot.JOB_PATH), str(inside), str(hold), str(SCALE)], env=env, stdout=log, stderr=subprocess.STDOUT
    )
    process.inside, process.log = inside, tmp_path / f"{name}.log"
    return process


def test_a_push_killed_in_the_middle_does_not_hold_back_the_next_one(tmp_path, broker):
    holder = _start_push(tmp_path, broker, "killed", 600)
    try:
        _wait_for(holder.inside.exists)
        holder.send_signal(signal.SIGKILL)
        holder.wait()
        assert broker.exists("bw:push_configs_inflight"), "the kill left the lease behind: the case under test"

        following = _start_push(tmp_path, broker, "following", 0)
        assert following.wait(timeout=30) == 0
        assert following.inside.exists(), f"the next push skipped behind a dead one:\n{following.log.read_text()}"
    finally:
        holder.kill()


def test_a_push_that_outlives_several_expiries_keeps_its_lease(tmp_path, broker):
    """Blocked in one call for three expiries; a second run must still find the lease held, and the release must free it."""
    holder = _start_push(tmp_path, broker, "long", 20)
    try:
        _wait_for(holder.inside.exists)
        time.sleep(4)
        second = _start_push(tmp_path, broker, "second", 0)
        assert second.wait(timeout=30) == 0
        assert not second.inside.exists(), "two pushes ran at once"
        assert holder.poll() is None, "the first push was still running when the second gave up"
        assert holder.wait(timeout=30) == 0
        assert not broker.exists("bw:push_configs_inflight"), "a push that ends releases its lease"
    finally:
        holder.kill()


# ── a lease lost while publishing ─────────────────────────────────────────────────────────────────────────────────


def _publishing(tmp_path, broker, monkeypatch, hosts=("bw-1",)):
    """A job holding the lease, with a recovery copy of each instance, about to publish a candidate."""
    push = snapshot._load(tmp_path)
    instances = [snapshot._instance(host) for host in hosts]
    fleet = snapshot.Fleet(push, list(hosts))
    snapshot._push_and_confirm(push, tmp_path, fleet, instances, "accepted")
    states = push._recovery_states(instances)
    for received in fleet.received.values():
        received.clear()
    snapshot._live(push, "candidate")
    push._LEASE = push.acquire_lease(broker, "this-run", True)
    assert push._LEASE

    def publish():
        return push._publish(fleet._caller(instances), instances, snapshot._rendered(tmp_path, "candidate"), push._new_capture())

    return push, instances, fleet, states, publish


@pytest.mark.parametrize("taken_by", ["another-run", None], ids=["taken over", "gone with a broker restart"])
def test_a_push_that_lost_its_lease_sends_nothing_more(tmp_path, broker, monkeypatch, taken_by):
    push, instances, fleet, states, publish = _publishing(tmp_path, broker, monkeypatch)
    lose = (lambda: broker.set(push.LOCK_KEY, taken_by)) if taken_by else (lambda: broker.delete(push.LOCK_KEY))
    fleet.during_send = lose  # during the upload of the cache, the first send

    assert publish() is False, "a publication that lost its lease is a failed one: nothing is reloaded"
    assert sorted(fleet.received["bw-1"]) == ["/cache"], "nothing else is sent once the lease is lost"

    fleet.during_send = None
    assert push._undo_partial_push(states, instances) == [], "the accepted files still go back"
    assert fleet.received["bw-1"]["/cache"] == {"cache.txt": "cache-accepted"}
    assert "nginx-accepted" in fleet.received["bw-1"]["/confs"]["variables.env"]


def test_a_lease_lost_before_the_reload_fails_the_publication(tmp_path, broker, monkeypatch):
    """Every send went out; the lease is lost during the last one. The reload that follows `_publish` must not be asked for."""
    push, _, fleet, _, publish = _publishing(tmp_path, broker, monkeypatch)
    real = push._push_captured

    def then_lose(*args):
        ok = real(*args)
        broker.delete(push.LOCK_KEY)
        return ok

    push._push_captured = then_lose
    assert publish() is False


def test_a_push_that_kept_its_lease_publishes_everything(tmp_path, broker, monkeypatch):
    push, _, fleet, _, publish = _publishing(tmp_path, broker, monkeypatch)
    assert publish() is True
    assert sorted(fleet.received["bw-1"]) == ["/cache", "/confs", "/custom_configs", "/plugins", "/pro_plugins"]
    push._LEASE.release()
    assert not broker.exists(push.LOCK_KEY)


# ── the lease itself ──────────────────────────────────────────────────────────────────────────────────────────────


def _lease(tmp_path, broker, ttl, owner="run", reclaimable=True):
    push = snapshot._load(tmp_path)
    push.LOCK_TTL = ttl
    return push, push.acquire_lease(broker, owner, reclaimable)


def test_a_broker_that_is_silent_for_a_moment_does_not_cost_the_lease(tmp_path, broker):
    _, lease = _lease(tmp_path, broker, 3)
    broker.process.send_signal(signal.SIGSTOP)
    lease.verify()  # no answer, but the key cannot have expired yet
    broker.process.send_signal(signal.SIGCONT)
    lease.verify()
    lease.release()


def test_a_broker_silent_for_longer_than_the_expiry_costs_the_lease(tmp_path, broker):
    _, lease = _lease(tmp_path, broker, 1)
    broker.process.send_signal(signal.SIGSTOP)
    time.sleep(1.5)
    with pytest.raises(Exception, match="lease"):
        lease.verify()


def test_a_redelivery_takes_the_lease_over_and_the_first_holder_can_no_longer_release_it(tmp_path, broker):
    push, first = _lease(tmp_path, broker, 30, owner="task-1")
    second = push.acquire_lease(broker, "task-1", True)
    assert second
    with pytest.raises(Exception, match="lease"):
        first.verify()
    first.release()
    assert broker.exists(push.LOCK_KEY), "only the holder's own token releases the lease"
    second.release()
    assert not broker.exists(push.LOCK_KEY)


def test_a_broker_error_while_taking_over_does_not_push_beside_the_holder(tmp_path, broker, monkeypatch):
    """The broker said "held" and then failed to answer: the run waits for the lease, it does not go on without coordination."""
    push, first = _lease(tmp_path, broker, 1, owner="other")
    monkeypatch.setattr(broker, "get", lambda key: (_ for _ in ()).throw(redis.ConnectionError("gone")))
    assert push.acquire_lease(broker, "mine", True) is None
    first.release()


def test_a_forked_child_cannot_release_its_parents_lease(tmp_path, broker):
    push, lease = _lease(tmp_path, broker, 1)
    child = os.fork()
    if not child:
        status = 1
        try:
            lease.release()
            status = 0
        finally:
            os._exit(status)  # never back into the test session
    assert os.waitpid(child, 0)[1] == 0
    time.sleep(1.5)
    assert broker.exists(push.LOCK_KEY), "still held, and still renewed by the parent"
    lease.release()
    assert not broker.exists(push.LOCK_KEY)
