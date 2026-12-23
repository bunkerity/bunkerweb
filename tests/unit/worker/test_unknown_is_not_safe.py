"""'Could not find out' is never read as the favourable answer, in the worker's cache push.

Round 20 of the review left four ways, all on error paths of the two mechanisms the previous lane added (the locality test of
`_put_back_accepted_cache` and the reload lease), for a single-instance deployment to end with the wrong cache on disk or a stalled worker:
(1) any socket or bind error counted as 'remote', so the older cache was sent to an instance on this host; (2) the resolver had no
deadline and ran while the round held the publication lock; (3) `ReloadLease.verify()` passed on a broker timeout and ran before the
wait for the cache lock instead of after it; (4) a lease lost after the cache was sent left that cache on the disk of the instances with
no reload and no put-back. The socket layer is injected everywhere here (the reviewer's sandbox refused `bind`); one test uses the real one.
"""

import errno
import socket
import threading
import time
from contextlib import contextmanager

import pytest

import instance_state
from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_job_cache_recovery import REFUSED, _instance, _state
from test_job_reload_confirmation import _CONFIRMATION, SLOW, LocalAddressesOnly, Round, _tree
from test_reload_broadcast import _LockRedis, _with_redis
from unittest.mock import Mock

LOCK = TASKS.RELOAD_LOCK_KEY


# ── doubles ─────────────────────────────────────────────────────────────────────────────────────────────────────────


class Broker(_LockRedis):
    """The lock broker, which can stop answering. Every renewal check it is asked for is noted in `events` (shared with the round's)."""

    def __init__(self, events=None):
        super().__init__()
        self.down = False
        self.events = [] if events is None else events

    def eval(self, script, numkeys, *args):
        if script == TASKS.EXTEND_IF_OWNER:
            self.events.append("verify-down" if self.down else "verify")
            if self.down:
                raise TimeoutError("Timeout reading from socket")
        return super().eval(script, numkeys, *args)


def _round(tmp_path, monkeypatch, instances, **kwargs):
    push = Round(tmp_path, monkeypatch, instances, **kwargs)
    push.broker = Broker(push.events)
    return push


def _go(push):
    """What `Round.run` does, with the broker of this test."""
    try:
        with _with_redis(push.broker):
            TASKS._request_reload_debounced(push.apis, BROKER, LOGGER)
    finally:
        push.live_after = _tree(push.live)


def _on_cache_lock(push, monkeypatch, action, nth=1):
    """Run `action()` when the `nth` hold of the cache publication lock is entered: the lock was waited for, and something changed meanwhile."""
    entries = []

    @contextmanager
    def lock(_logger):
        entries.append(1)
        push.events.append("lock")
        if len(entries) == nth:
            action()
        yield
        push.events.append("unlock")

    monkeypatch.setattr(TASKS, "cache_publication_lock", lock)


def _record_reload(push):
    seen = []
    real = push.apis.send_to_apis

    def reload(*args, **kwargs):
        seen.append(args)
        return real(*args, **kwargs)

    push.apis.send_to_apis = reload
    return seen


def _publication_held(push):
    """Whether the publication lock is held by someone else right now: what a second writer of the instances would find."""
    try:
        with instance_state.publication_lock(push.root, timeout=0.0):
            return False
    except instance_state.StateLockError:
        return True


# ── outcome 1: only EADDRNOTAVAIL proves an address is not local ────────────────────────────────────────────────────


def _addresses(monkeypatch, *addresses):
    from socket import AF_INET, AF_INET6

    found = [(AF_INET6 if ":" in a else AF_INET, socket.SOCK_STREAM, 6, "", (a, 0, 0, 0) if ":" in a else (a, 0)) for a in addresses]
    monkeypatch.setattr(TASKS, "getaddrinfo", lambda *a, **k: found)


def _sockets(monkeypatch, bind=None, create=None):
    class Probe:
        def __init__(self, family, kind):
            if create is not None:
                raise create

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def bind(self, sockaddr):
            error = bind(sockaddr[0]) if bind else None
            if error is not None:
                raise error

    monkeypatch.setattr(TASKS, "new_socket", Probe)


def _not_here(_address):
    return OSError(errno.EADDRNOTAVAIL, "Cannot assign requested address")


@pytest.mark.parametrize(
    ("addresses", "create", "bind"),
    [
        (["127.0.0.1"], OSError(errno.EMFILE, "Too many open files"), None),  # socket exhaustion on a loopback address
        (["192.0.2.9"], OSError(errno.ENOBUFS, "No buffer space available"), None),  # ... and on one that is not local: unknown either way
        (["127.0.0.1"], None, lambda a: PermissionError(errno.EACCES, "Permission denied")),  # a bind a sandbox refuses
        (["192.0.2.9"], None, lambda a: OSError(errno.EADDRINUSE, "Address already in use")),
        (["10.0.0.5", "10.0.0.6"], None, lambda a: _not_here(a) if a == "10.0.0.5" else PermissionError(errno.EPERM, "Operation not permitted")),
        (["10.0.0.5", "2001:db8::1"], OSError(errno.EAFNOSUPPORT, "Address family not supported by protocol"), None),
    ],
)
def test_an_error_that_is_not_address_not_available_leaves_the_answer_unknown_and_unknown_is_shared(monkeypatch, addresses, create, bind):
    _addresses(monkeypatch, *addresses)
    _sockets(monkeypatch, bind=bind, create=create)
    assert TASKS._shares_cache_directory("bw-1") is True


@pytest.mark.parametrize("where", ["create", "bind"])
def test_an_exception_that_is_not_even_an_os_error_is_unknown_too(monkeypatch, where):
    """A malformed address (`OverflowError`, `ValueError`) or a broken socket layer says nothing about whether the address is local."""
    _addresses(monkeypatch, "192.0.2.9")
    if where == "create":
        _sockets(monkeypatch, create=RuntimeError("socket layer broke"))
    else:
        _sockets(monkeypatch, bind=lambda a: ValueError("illegal address"))
    assert TASKS._shares_cache_directory("bw-1") is True


def test_every_address_refused_with_address_not_available_is_the_only_proof_of_remote(monkeypatch):
    _addresses(monkeypatch, "192.0.2.9", "2001:db8::9")
    _sockets(monkeypatch, bind=_not_here)
    assert TASKS._shares_cache_directory("bw-1") is False


def test_one_address_that_binds_makes_the_instance_local_whatever_the_others_say(monkeypatch):
    _addresses(monkeypatch, "192.0.2.9", "127.0.0.2")
    _sockets(monkeypatch, bind=lambda a: None if a.startswith("127.") else _not_here(a))
    assert TASKS._shares_cache_directory("bw-1") is True


@pytest.mark.parametrize("failure", [UnicodeError("label empty or too long"), socket.gaierror(socket.EAI_AGAIN, "Temporary failure"), RuntimeError("boom")])
def test_a_resolver_that_fails_in_any_way_is_unknown(monkeypatch, failure):
    def lookup(*args, **kwargs):
        raise failure

    monkeypatch.setattr(TASKS, "getaddrinfo", lookup)
    assert TASKS._shares_cache_directory("bw-1") is True


def test_a_resolver_that_answers_nothing_is_unknown(monkeypatch):
    monkeypatch.setattr(TASKS, "getaddrinfo", lambda *a, **k: [])
    assert TASKS._shares_cache_directory("bw-1") is True


def test_socket_exhaustion_does_not_send_the_older_cache_to_an_instance_on_this_host(tmp_path, monkeypatch):
    """The reviewer's sequence: the worker runs out of descriptors, the loopback instance is read as remote, the older cache replaces the live one."""
    instance = _instance("127.0.0.1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["127.0.0.1"] = REFUSED
    _sockets(monkeypatch, create=OSError(errno.EMFILE, "Too many open files"))
    with pytest.raises(RuntimeError) as failure:
        _go(push)
    assert push.put_back == [], "nothing is sent to an instance that may read this worker's live cache"
    assert push.live_after == {"job.txt": "new"}
    assert "127.0.0.1" in str(failure.value) and "could not be put back" in str(failure.value)


def test_a_denied_bind_does_not_send_the_older_cache_to_an_instance_on_this_host(tmp_path, monkeypatch):
    instance = _instance("bw-local")
    push = _round(tmp_path, monkeypatch, [instance], colocated={"bw-local"})
    _state(push.root, instance, cache="old")
    push.responses["bw-local"] = REFUSED
    _sockets(monkeypatch, bind=lambda a: PermissionError(errno.EACCES, "Permission denied"))
    with pytest.raises(RuntimeError):
        _go(push)
    assert push.put_back == []
    assert push.live_after == {"job.txt": "new"}


def test_a_remote_instance_is_still_given_its_accepted_cache_back_when_the_proof_is_there(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = REFUSED
    monkeypatch.setattr(TASKS, "new_socket", LocalAddressesOnly)
    with pytest.raises(RuntimeError):
        _go(push)
    assert push.disk["bw-1"] == {"job.txt": "old"}


def test_the_one_test_on_real_sockets_agrees_with_the_injected_ones():
    """The real resolver (literal addresses: no DNS) and the real `bind`. Skipped when this host will not let a test bind."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("192.0.2.9", 0))
                pytest.skip("this host owns 192.0.2.9")
            except OSError as exc:
                if exc.errno != errno.EADDRNOTAVAIL:
                    pytest.skip(f"this host answers {exc!r} to a bind on an address it does not own")
    except OSError as exc:
        pytest.skip(f"this host refuses sockets or bind: {exc!r}")
    assert TASKS._shares_cache_directory("127.0.0.1") is True
    assert TASKS._shares_cache_directory("192.0.2.9") is False


# ── outcome 2: the locality lookup is bounded ───────────────────────────────────────────────────────────────────────


@pytest.fixture
def stuck_resolver(monkeypatch):
    """A resolver that does not answer until the test lets it (and, if the test forgets, after a few seconds, so a red run does not hang)."""
    gate = threading.Event()
    calls = []

    def lookup(host, *args, **kwargs):
        calls.append(host)
        gate.wait(4)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.9", 0))]

    monkeypatch.setattr(TASKS, "getaddrinfo", lookup)
    monkeypatch.setattr(TASKS, "new_socket", LocalAddressesOnly)
    monkeypatch.setattr(TASKS, "LOCALITY_LOOKUP_TIMEOUT", 0.2, raising=False)
    yield calls, gate
    gate.set()
    deadline = time.monotonic() + 5
    while getattr(TASKS, "_PENDING_LOOKUPS", None) and time.monotonic() < deadline:
        time.sleep(0.01)


def test_a_stuck_resolver_is_given_up_on_and_means_shared(stuck_resolver):
    calls, _gate = stuck_resolver
    start = time.monotonic()
    assert TASKS._shares_cache_directory("bw-slow") is True
    assert time.monotonic() - start < 1.5, "the worker did not wait for the resolver"


def test_a_lookup_that_never_returns_does_not_keep_the_worker_from_exiting(stuck_resolver):
    TASKS._shares_cache_directory("bw-slow")
    lookups = [t for t in threading.enumerate() if t.name == "bw-locality-lookup"]
    assert lookups and all(t.daemon for t in lookups), "a daemon thread: the process can exit with the lookup still running"


def test_repeated_stuck_lookups_do_not_pile_up(stuck_resolver):
    calls, _gate = stuck_resolver
    for _ in range(10):
        assert TASKS._shares_cache_directory("bw-slow") is True
    assert calls == ["bw-slow"], f"one lookup per name, however often it is asked for: {calls}"
    for n in range(20):
        TASKS._shares_cache_directory(f"bw-{n}")
    assert len(set(calls)) <= TASKS.MAX_PENDING_LOOKUPS, f"at most {TASKS.MAX_PENDING_LOOKUPS} lookups at once: {len(set(calls))}"


def test_a_lookup_that_finally_returns_leaves_nothing_pending(stuck_resolver):
    calls, gate = stuck_resolver
    TASKS._shares_cache_directory("bw-slow")
    gate.set()
    deadline = time.monotonic() + 3
    while TASKS._PENDING_LOOKUPS and time.monotonic() < deadline:
        time.sleep(0.01)
    assert TASKS._PENDING_LOOKUPS == {}
    assert TASKS._shares_cache_directory("bw-slow") is False, "a later round asks again, and now has an answer"
    assert calls == ["bw-slow", "bw-slow"]


def test_once_per_round_a_name_is_looked_up_once_and_after_a_timeout_the_others_are_not_looked_up(stuck_resolver, monkeypatch):
    calls, gate = stuck_resolver
    gate.set()
    state = {}
    assert TASKS._shares_cache_directory("bw-1", state) is False
    assert TASKS._shares_cache_directory("bw-1", state) is False
    assert calls == ["bw-1"], "decided once for the round"
    gate.clear()
    assert TASKS._shares_cache_directory("bw-stuck", state) is True
    assert TASKS._shares_cache_directory("bw-2", state) is True
    assert "bw-2" not in calls, "after one timeout the round does not wait again for another name"


def test_a_stuck_resolver_does_not_hold_the_round_for_every_instance(tmp_path, monkeypatch, stuck_resolver):
    """Two refused instances, a resolver that answers neither: the round gives up once, sends nothing and names both."""
    calls, _gate = stuck_resolver
    one, two = _instance("bw-1"), _instance("bw-2")
    push = _round(tmp_path, monkeypatch, [one, two])
    monkeypatch.setattr(TASKS, "getaddrinfo", lambda host, *a, **k: calls.append(host) or stuck_resolver[1].wait(4) and [])
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    push.responses["bw-1"] = push.responses["bw-2"] = REFUSED
    start = time.monotonic()
    with pytest.raises(RuntimeError) as failure:
        _go(push)
    assert time.monotonic() - start < 1.5, "one deadline for the round, not one per instance"
    assert len(calls) == 1, calls
    assert push.put_back == []
    assert "bw-1" in str(failure.value) and "bw-2" in str(failure.value)


# ── outcome 3: an ownership check that cannot reach the broker does not pass ───────────────────────────────────────


class _Unreachable:
    def eval(self, *args, **kwargs):
        raise TimeoutError("Timeout reading from socket")


def test_the_heartbeat_retries_a_broker_it_cannot_reach_but_the_synchronous_check_does_not_pass():
    lease = TASKS.ReloadLease(_Unreachable(), Mock())
    assert lease.extend() is True, "the heartbeat keeps its retry: the TTL is three beats long"
    with pytest.raises(TASKS.ReloadLeaseUnverified, match="could not be verified"):
        lease.verify()
    assert not lease.lost.is_set(), "unknown is not lost: the next answer of the broker decides"


def test_lost_and_could_not_be_verified_are_two_distinct_messages():
    client = _LockRedis()
    lease = TASKS.ReloadLease(client, Mock())
    assert lease.acquire()
    client.keys[LOCK] = "another-round"
    with pytest.raises(TASKS.ReloadLeaseLost) as lost:
        lease.verify()
    with pytest.raises(TASKS.ReloadLeaseUnverified) as unverified:
        TASKS.ReloadLease(_Unreachable(), Mock()).verify()
    assert "taken over" in str(lost.value) and "could not be verified" not in str(lost.value)
    assert "could not be verified" in str(unverified.value) and "taken over" not in str(unverified.value)
    assert not isinstance(unverified.value, TASKS.ReloadLeaseLost)
    assert issubclass(TASKS.ReloadLeaseLost, TASKS.ReloadLeaseError) and issubclass(TASKS.ReloadLeaseUnverified, TASKS.ReloadLeaseError)
    lease.release()


def test_a_lease_the_broker_said_was_lost_stays_lost_even_if_the_key_holds_its_token_again():
    client = _LockRedis()
    lease = TASKS.ReloadLease(client, Mock())
    assert lease.acquire()
    token = client.keys[LOCK]
    client.keys[LOCK] = "another-round"
    with pytest.raises(TASKS.ReloadLeaseLost):
        lease.verify()
    client.keys[LOCK] = token  # the other round's key expired and an old value came back: still not this round's decision to make
    with pytest.raises(TASKS.ReloadLeaseLost):
        lease.verify()
    assert lease.extend() is False
    lease.release()


def test_an_answer_that_is_not_a_positive_one_does_not_pass_either():
    class Odd:
        def eval(self, *args, **kwargs):
            return None

    with pytest.raises(TASKS.ReloadLeaseUnverified):
        TASKS.ReloadLease(Odd(), Mock()).verify()


def test_the_check_before_the_cache_send_comes_after_the_wait_for_the_cache_lock(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    _go(push)
    send = push.events.index("send")
    assert push.events[send - 1] == "verify", push.events
    assert push.events[send - 3 : send] == ["lock", "copy", "verify"], "after the lock was won, immediately before the send"


def test_a_broker_that_stops_answering_while_the_cache_lock_is_waited_for_sends_nothing(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    reloads = _record_reload(push)
    _on_cache_lock(push, monkeypatch, lambda: setattr(push.broker, "down", True))
    with pytest.raises(TASKS.ReloadLeaseUnverified):
        _go(push)
    assert push.sent_from == [] and reloads == [], "no send, no reload"
    assert push.disk["bw-1"] == {"job.txt": "old"} and push.put_back == []
    assert TASKS.RELOAD_OWED_KEY in push.broker.keys, "the push is owed"
    assert push.leftovers() == []


def test_a_broker_that_stops_answering_after_the_cache_was_sent_requests_no_reload_and_the_accepted_cache_goes_back(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    reloads = _record_reload(push)
    push.during_send = lambda: setattr(push.broker, "down", True)
    with pytest.raises(TASKS.ReloadLeaseUnverified):
        _go(push)
    assert reloads == [], "a reload is only requested by a round that can show it owns the lock"
    assert push.disk["bw-1"] == {"job.txt": "old"}, "the instance does not keep a cache no reload confirmed"
    assert push.cache_of(instance) is None and push.record_pending(instance), "a manual reload may have loaded it: the put-back proves nothing"
    assert TASKS.RELOAD_OWED_KEY in push.broker.keys


def test_the_check_before_a_put_back_comes_after_the_wait_for_the_cache_lock_too(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = REFUSED
    _on_cache_lock(push, monkeypatch, lambda: setattr(push.broker, "down", True), nth=2)  # the put-back's own hold of the lock
    with pytest.raises(RuntimeError):
        _go(push)
    second = [i for i, event in enumerate(push.events) if event == "lock"][1]
    assert push.events[second + 1 : second + 3] == ["verify-down", "send"] or push.events[second + 1] == "verify-down", push.events
    assert push.events[second + 1] == "verify-down", "checked inside the lock, before the put-back is sent"
    assert push.disk["bw-1"] == {"job.txt": "old"}, "the put-back is a recovery write fenced by the publication lock: it is still made"


def test_a_broker_that_stops_answering_before_the_late_confirmation_wait_does_not_ask_the_instances(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance], ready={"bw-1"})
    _state(push.root, instance, cache="old")
    asked = []
    monkeypatch.setitem(_CONFIRMATION, "generation_ready", lambda api, generation, budget=None: asked.append(generation) or True)
    push.responses["bw-1"] = SLOW
    real = push.apis.send_to_apis

    def reload(*args, **kwargs):
        answer = real(*args, **kwargs)
        push.broker.down = True  # gone while the reload ran
        return answer

    push.apis.send_to_apis = reload
    with pytest.raises(RuntimeError):
        _go(push)
    assert asked == [], "an instance is not waited on for a round that cannot show it owns the lock"
    # Rule A: an unconfirmed reply is no evidence of what the host runs: the accepted cache is put back on its disk, and its record stays pending.
    assert push.cache_of(instance) is None and push.disk["bw-1"] == {"job.txt": "old"}


# ── outcome 4: a lease lost after the cache was sent never leaves an unconfirmed cache silently on a disk ──────────


def _fleet(tmp_path, monkeypatch, **kwargs):
    """bw-1 remote with a copy, bw-local on this host with a copy, bw-3 remote with no copy at all, bw-4 remote whose copy holds no cache."""
    instances = [_instance("bw-1"), _instance("bw-local"), _instance("bw-3"), _instance("bw-4")]
    push = _round(tmp_path, monkeypatch, instances, colocated={"bw-local"}, **kwargs)
    _state(push.root, instances[0], cache="old")
    _state(push.root, instances[1], cache="old")
    _state(push.root, instances[3], cache=None, not_held=("cache",))
    return push


def _watch_publication_lock(push, monkeypatch):
    held = []
    real = TASKS._caller_for

    def caller(api):
        wrapped = real(api)
        send = wrapped.send_files

        def send_files(*args, **kwargs):
            held.append(_publication_held(push))
            return send(*args, **kwargs)

        wrapped.send_files = send_files
        return wrapped

    monkeypatch.setattr(TASKS, "_caller_for", caller)
    return held


def test_a_lease_lost_after_the_send_puts_the_accepted_cache_back_and_names_what_it_could_not(tmp_path, monkeypatch):
    push = _fleet(tmp_path, monkeypatch)
    held = _watch_publication_lock(push, monkeypatch)
    reloads = _record_reload(push)
    push.during_send = lambda: push.broker.keys.__setitem__(LOCK, "second-round")
    with pytest.raises(TASKS.ReloadLeaseLost, match="taken over") as failure:
        _go(push)
    message = str(failure.value)
    assert reloads == [], "no reload is requested by a round that lost the lock"
    assert push.disk["bw-1"] == {"job.txt": "old"}, "the disk of the remote instance holds the last accepted cache again, not the candidate"
    assert [host for host, _, _ in push.put_back] == ["bw-1"], "an instance on this host and the ones without a usable copy are not sent anything"
    assert push.live_after == {"job.txt": "new"}, "the worker's own cache is untouched"
    assert held == [True], "the put-back is written while this round still holds the publication lock, which serializes every writer of the instances"
    left = message.split("could not be put back on ")[1]
    assert all(name in left for name in ("bw-local", "bw-3", "bw-4")) and "bw-1" not in left, message
    assert "no reload confirmed" in message and "must not be restarted before the next confirmed push" in message
    assert push.broker.keys[LOCK] == "second-round", "the other round's lock is not touched"
    assert TASKS.RELOAD_OWED_KEY in push.broker.keys
    assert push.leftovers() == []
    assert _publication_held(push) is False, "and it is let go afterwards"


def test_a_put_back_that_fails_after_a_lease_loss_is_named_as_well(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.restore_ok = False
    push.during_send = lambda: push.broker.keys.__setitem__(LOCK, "second-round")
    with pytest.raises(TASKS.ReloadLeaseLost) as failure:
        _go(push)
    assert "could not be put back on bw-1" in str(failure.value)


def test_when_everything_could_be_put_back_the_loss_is_reported_as_a_warning(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = _round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.during_send = lambda: push.broker.keys.__setitem__(LOCK, "second-round")
    logger = Mock()
    monkeypatch.setattr(TASKS, "LOGGER", logger, raising=False)
    with pytest.raises(TASKS.ReloadLeaseLost) as failure:
        with _with_redis(push.broker):
            TASKS._request_reload_debounced(push.apis, BROKER, logger)
    assert "put back on bw-1" in str(failure.value) and "could not be put back" not in str(failure.value)
    assert not logger.error.called or all("could not be put back" not in str(c) for c in logger.error.call_args_list)
    assert push.disk["bw-1"] == {"job.txt": "old"}


def test_a_lease_lost_during_the_put_backs_does_not_leave_the_next_instance_on_the_candidate_cache(tmp_path, monkeypatch):
    """The previous lane stopped here; the instance it did not touch kept the refused cache on its disk."""
    one, two = _instance("bw-1"), _instance("bw-2")
    push = _round(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    push.responses["bw-1"] = push.responses["bw-2"] = REFUSED
    real_caller = TASKS._caller_for

    def caller(api):
        wrapped = real_caller(api)
        send = wrapped.send_files

        def send_files(*a, **k):
            push.broker.keys[LOCK] = "second-round"  # gone after the first put-back
            return send(*a, **k)

        wrapped.send_files = send_files
        return wrapped

    monkeypatch.setattr(TASKS, "_caller_for", caller)
    with pytest.raises(RuntimeError):
        _go(push)
    assert [host for host, _, _ in push.put_back] == ["bw-1", "bw-2"], "both instances get the last accepted cache back, under the publication lock"
    assert push.disk == {"bw-1": {"job.txt": "old"}, "bw-2": {"job.txt": "old"}}
    assert push.broker.keys[LOCK] == "second-round"
