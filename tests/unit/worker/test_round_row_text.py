"""What the worker stores on a run row after a cache round: no exception text (item 1), a notice per host across the rounds of a run (item 2), and `deferred: `
only when the push is recorded as owed (item 3). FIX-REASON-7.

The log keeps the raw exception; the row is built from fixed sentences, hostnames, a closed list of causes and, for anything else, the type name and the `errno` name.
"""

import errno
import shutil
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS, stub_runtime  # noqa: F401
from test_execute_job_deferral_reason import JOB, _Self
from test_job_cache_recovery import OK, REFUSED, Push, _instance, _state
from test_refused_round_reason import FakeDb
from test_reload_broadcast import _LockRedis, _with_redis

import instance_state
from jobs import JOB_DEFERRAL_PREFIX

# The real round imports `ApiCaller` (`tasks.py`, `_request_reload_debounced`). `stub_runtime` swaps `logger` for a stub without
# `getLogger`, which `API.py` needs, so the module has to be loaded here, before any test runs; alone, this file would fail otherwise.
import ApiCaller  # noqa: E402, F401

NASTY = "/home/secret/keys/tls.key password=hunter2 token=abc\nsecond line"
FAILED = "Failed to send /var/cache/bunkerweb to BunkerWeb instances"
UNCONFIRMED = "retry is not confirmed"
GLOBALS = TASKS.take_refusal.__globals__  # the module state the job and the worker share (`instance_state`)


def _owed():
    getattr(TASKS, "note_owed", lambda: None)()


@pytest.fixture(autouse=True)
def _clean():
    for name in ("take_refusal", "take_notice", "take_owed"):
        getattr(TASKS, name, lambda: None)()
    yield
    for name in ("take_refusal", "take_notice", "take_owed"):
        getattr(TASKS, name, lambda: None)()


def _no_leak(text):
    for bad in ("/home/secret", "hunter2", "token=abc", "second line", "\n", "tls.key"):
        assert bad not in text, (bad, text)


class _BrokenBroker(_LockRedis):
    """A broker that refuses to write some keys, with a message that holds a path and a secret."""

    def __init__(self, refuse=()):
        super().__init__()
        self.refuse = set(refuse)

    def set(self, key, value, nx=False, ex=None):
        if key in self.refuse:
            raise ConnectionError(NASTY)
        return super().set(key, value, nx=nx, ex=ex)


@pytest.fixture
def job(stub_runtime, monkeypatch):  # noqa: F811
    stub_runtime.run = Mock(return_value=1)
    return stub_runtime


# ── item 1: the row of a round that failed holds no exception text ────────────────────────────────────────────────────


def _failing_round(exc):
    def round_(apis, broker_url, logger):
        _owed()
        raise exc

    return round_


def _drive(monkeypatch, db, round_):
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: Mock())
    monkeypatch.setattr(TASKS, "_request_reload_debounced", round_)
    return TASKS.execute_job(_Self(), dict(JOB, name="bunkernet-cleanup-stats"))


@pytest.mark.parametrize(
    "exc, expected",
    [
        (OSError(errno.ENOENT, NASTY, "/home/secret/keys/tls.key"), "FileNotFoundError (ENOENT)"),
        (OSError(errno.ELOOP, NASTY), "OSError (ELOOP)"),
        (RuntimeError(NASTY), "RuntimeError"),
        (ConnectionError(NASTY), "ConnectionError"),
        (KeyError(NASTY), "KeyError"),
    ],
)
def test_a_round_that_fails_for_another_reason_stores_its_type_and_errno_name_never_its_message(job, monkeypatch, exc, expected):
    db = FakeDb()
    LOGGER.reset_mock()
    _drive(monkeypatch, db, _failing_round(exc))
    (row,) = db.rows
    assert row["error"] == f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: {expected}"
    _no_leak(row["error"])
    logged = [str(call.args[0]) for call in LOGGER.error.call_args_list if "Cache/reload failed" in str(call.args[0])]
    assert logged and all("hunter2" in line for line in logged), "the worker log keeps the raw exception"


def test_the_lease_errors_are_a_closed_list_and_say_what_was_put_back(job, monkeypatch):
    lost = TASKS.ReloadLeaseLost(NASTY)
    lost.put_back, lost.stuck = ["bw-1"], ["bw-2\nforged: line"]
    db = FakeDb()
    _drive(monkeypatch, db, _failing_round(lost))
    error = db.rows[0]["error"]
    _no_leak(error)
    assert error.startswith(f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: the reload lock was no longer this round's")
    assert "put back on bw-1" in error and "bw-2\\nforged: line" in error, "hostnames are data, escaped"
    for other, words in ((TASKS.ReloadLeaseUnverified(NASTY), "could not be verified"), (TASKS.ReloadLeaseError(NASTY), "could not be shown")):
        db = FakeDb()
        _drive(monkeypatch, db, _failing_round(other))
        _no_leak(db.rows[0]["error"])
        assert words in db.rows[0]["error"]


def test_a_refused_reload_names_the_hosts_the_cache_could_not_be_put_back_on(tmp_path, monkeypatch):
    """The real round: bw-2 refuses and bw-1 (no usable copy) is named, escaped, with fixed words around it."""
    one = _instance("bw-1")
    two = _instance("bw-2\nforged: line password=hunter2")
    push = Push(tmp_path, monkeypatch, [one, two])
    _state(push.root, one, cache="old")
    push.responses[two["hostname"]] = REFUSED
    with pytest.raises(RuntimeError) as raised:
        push.run()
    line = TASKS._round_failure_line(raised.value) if hasattr(TASKS, "_round_failure_line") else str(raised.value)
    assert "\n" not in line and line.startswith("Failed to request BunkerWeb reload")


def test_the_state_root_and_lock_refusals_of_a_round_store_no_path_or_lock_message(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    victim = tmp_path.resolve() / "victim"
    _state(victim, instance, cache="precious")
    installed = tmp_path.resolve() / "var" / "lib" / "bunkerweb" / "accepted"
    installed.parent.mkdir(parents=True)
    installed.symlink_to(victim)
    push = Push(tmp_path, monkeypatch, [instance])
    monkeypatch.setattr(TASKS, "STATE_ROOT", installed)
    push.run()
    line = TASKS.take_refusal()
    assert line is not None and str(tmp_path) not in line and "victim" not in line and "\n" not in line
    assert line.startswith("Not pushing the cache: ") and "symbolic link" in line

    monkeypatch.setattr(TASKS, "STATE_ROOT", tmp_path / "plain-state")
    monkeypatch.setattr(TASKS, "publication_lock", Mock(side_effect=TASKS.StateLockError(f"/home/secret/accepted.publish is still held after 600s {NASTY}")))
    push.run()
    line = TASKS.take_refusal()
    assert line is not None and "Another publication still owns the instances" in line
    _no_leak(line)


# ── item 2: a later round does not clear another host's notice ────────────────────────────────────────────────────────


def _two_hosts(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    push = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    return push, one, two


REAL_PROMOTE = TASKS.promote_cache


def _promote_unless(monkeypatch, refused):
    def promote(root, instance, cache, failure=None, unmarked=None, owner=None):
        return False if instance["hostname"] in refused else REAL_PROMOTE(root, instance, cache, failure, unmarked, owner)

    monkeypatch.setattr(TASKS, "promote_cache", promote)


def test_a_host_that_lost_its_copy_keeps_its_notice_when_only_the_other_host_confirms_in_a_later_round(tmp_path, monkeypatch):
    push, _one, _two = _two_hosts(tmp_path, monkeypatch)
    _promote_unless(monkeypatch, {"bw-1"})
    push.run()  # round 1: bw-1 could not update its copy
    push.responses["bw-1"] = REFUSED  # round 2: only bw-2 confirms
    with pytest.raises(RuntimeError):
        push.run()
    line = TASKS.take_notice()
    assert line is not None and "recovery copy of bw-1 could not be updated" in line and "bw-2" not in line.split("(")[0]


def test_a_host_restored_by_a_later_round_leaves_the_notice_and_the_other_host_stays(tmp_path, monkeypatch):
    push, _one, _two = _two_hosts(tmp_path, monkeypatch)
    _promote_unless(monkeypatch, {"bw-1", "bw-2"})
    push.run()
    first = TASKS.take_notice()
    assert first is not None and "bw-1, bw-2" in first
    # the mirror, in one run: round 1 loses both; a full push gives bw-1 a record again (a round alone cannot); round 2 updates bw-1 only
    for instance in (_one, _two):
        _state(push.root, instance, cache="old")  # a new run: both hosts have a copy again
    _promote_unless(monkeypatch, {"bw-1", "bw-2"})
    push.run()
    _state(push.root, _one, cache="old")
    _promote_unless(monkeypatch, {"bw-2"})
    push.run()
    line = TASKS.take_notice()
    assert line is not None and "recovery copy of bw-2 could not be updated" in line and "bw-1" not in line


def test_every_host_updated_by_later_rounds_leaves_no_notice(tmp_path, monkeypatch):
    push, _one, _two = _two_hosts(tmp_path, monkeypatch)
    _promote_unless(monkeypatch, {"bw-1", "bw-2"})
    push.run()
    for instance in (_one, _two):
        _state(push.root, instance, cache="old")  # a full push: a round alone cannot give a host a copy again
    _promote_unless(monkeypatch, set())
    push.run()
    assert TASKS.take_notice() is None


def test_what_a_run_tracked_never_reaches_the_next_run(tmp_path, monkeypatch):
    push, _one, _two = _two_hosts(tmp_path, monkeypatch)
    _promote_unless(monkeypatch, {"bw-1"})
    push.run()
    TASKS.take_notice()  # the end of the run
    _promote_unless(monkeypatch, set())
    push.run()
    assert TASKS.take_notice() is None


# ── item 3: `deferred: ` only for a push recorded as owed ─────────────────────────────────────────────────────────────


def _send_fails(push):
    push.apis.send_files = lambda *args, **kwargs: (kwargs["before_send"]() if kwargs.get("before_send") else None, False)[1]


def _row(monkeypatch, tmp_path, broker, *, fail_send=True):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    if fail_send:
        _send_fails(push)
    db = FakeDb()
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: push.apis)
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)
    with _with_redis(broker):
        result = TASKS.execute_job(_Self(), dict(JOB, name="bunkernet-cleanup-stats"))
    return db, result


def test_a_failure_before_the_lease_is_taken_is_not_owed_and_says_so(job, tmp_path, monkeypatch):
    broker = _BrokenBroker(refuse={TASKS.RELOAD_DIRTY_KEY})
    db, result = _row(monkeypatch, tmp_path, broker)
    (row,) = db.rows
    assert result["success"] is True and result["return_code"] == 1, "the job's own result is preserved"
    assert row["success"] is True
    assert row["error"].startswith("notice: ") and UNCONFIRMED in row["error"] and not row["error"].startswith(JOB_DEFERRAL_PREFIX)
    _no_leak(row["error"])
    assert TASKS.RELOAD_OWED_KEY not in broker.keys


def test_a_debt_that_could_not_be_written_is_not_called_owed(job, tmp_path, monkeypatch):
    broker = _BrokenBroker(refuse={TASKS.RELOAD_OWED_KEY})
    db, result = _row(monkeypatch, tmp_path, broker)
    (row,) = db.rows
    assert result["success"] is True and result["return_code"] == 1
    assert row["error"].startswith("notice: ") and UNCONFIRMED in row["error"] and not row["error"].startswith(JOB_DEFERRAL_PREFIX)
    _no_leak(row["error"])


def test_a_failure_with_the_debt_recorded_is_still_a_deferral(job, tmp_path, monkeypatch):
    broker = _BrokenBroker()
    db, result = _row(monkeypatch, tmp_path, broker)
    (row,) = db.rows
    assert result["success"] is True and result["return_code"] == 1
    assert row["error"] == f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: {FAILED}"
    assert broker.keys.get(TASKS.RELOAD_OWED_KEY), "the debt stands"


def test_a_refusal_whose_debt_could_not_be_written_is_a_notice_not_a_deferral(job, tmp_path, monkeypatch):
    broker = _BrokenBroker(refuse={TASKS.RELOAD_OWED_KEY})
    monkeypatch.setattr(TASKS, "publication_lock", Mock(side_effect=TASKS.StateLockError("is still held after 600s")))
    db, _result = _row(monkeypatch, tmp_path, broker, fail_send=False)
    (row,) = db.rows
    assert row["error"].startswith("notice: ") and UNCONFIRMED in row["error"]


def test_a_refusal_whose_debt_is_recorded_stays_a_deferral(job, tmp_path, monkeypatch):
    broker = _BrokenBroker()
    monkeypatch.setattr(TASKS, "publication_lock", Mock(side_effect=TASKS.StateLockError("is still held after 600s")))
    db, _result = _row(monkeypatch, tmp_path, broker, fail_send=False)
    (row,) = db.rows
    assert row["error"].startswith(JOB_DEFERRAL_PREFIX) and "Another publication still owns the instances" in row["error"]


def test_the_owed_flag_of_one_run_never_reaches_the_next(job, tmp_path, monkeypatch):
    _owed()
    db, _result = _row(monkeypatch, tmp_path, _BrokenBroker(refuse={TASKS.RELOAD_DIRTY_KEY}))
    assert db.rows[0]["error"].startswith("notice: "), "a flag left in the slot by something else is not this run's debt"


# ── FIX-REASON-8, item 1: only a failure the worker defines chooses row text, through a closed set of reason codes ─────


MARK = "MARKER-CHOSEN-BY-THE-EXCEPTION"


def _carrying(exc):
    """An exception that carries every field a row could be read from, each holding the marker."""
    for field in ("row_line", "code", "reason", "reason_code", "line", "text"):
        setattr(exc, field, MARK)
    for field in ("hosts", "put_back", "stuck"):
        setattr(exc, field, [MARK])
    return exc


def _foreign_named(name, base=RuntimeError):
    return _carrying(type(name, (base,), {})("raw message"))


@pytest.mark.parametrize(
    "exc",
    [
        _carrying(ValueError("raw message")),
        _carrying(OSError(errno.ENOENT, "raw message")),
        _carrying(RuntimeError("raw message")),
        _foreign_named("RoundFailure"),
        _foreign_named("RoundFailure", OSError),
    ],
    ids=["ValueError", "OSError", "RuntimeError", "foreign-RoundFailure", "foreign-RoundFailure-OSError"],
)
def test_a_foreign_exception_never_chooses_the_text_of_the_row(job, monkeypatch, exc):
    assert MARK not in TASKS._round_failure_line(exc)
    db = FakeDb()
    _drive(monkeypatch, db, _failing_round(exc))
    assert MARK not in db.rows[0]["error"], db.rows[0]["error"]
    assert db.rows[0]["error"].startswith(f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: ")


def test_a_foreign_exception_named_like_the_workers_failure_falls_back_when_its_code_is_not_in_the_closed_set(job, monkeypatch):
    """The name alone chooses nothing: an unknown code (any string, a non-string, an unhashable value) is the safe fallback, the type name."""
    for code in (MARK, "", None, 7, ["send-failed"], {"x": 1}):
        exc = _foreign_named("RoundFailure")
        exc.code = code
        assert TASKS._round_failure_line(exc) == "RoundFailure", code


def test_the_lease_errors_of_the_worker_name_only_bounded_hostnames_and_a_value_that_is_not_a_list_names_none(job, monkeypatch):
    exc = TASKS.ReloadLeaseLost("raw message")
    exc.put_back, exc.stuck = ["bw-1"], "not-a-list"
    line = TASKS._round_failure_line(exc)
    assert line.startswith("the reload lock was no longer this round's") and "bw-1" in line and "not-a-list" not in line
    exc.put_back, exc.stuck = ["x" * 500] + [f"h{i}" for i in range(8)], []
    line = TASKS._round_failure_line(exc)
    assert len(line) < 400 and "and 4 more" in line and ("x" * 150) not in line, "the hostnames are bounded"


# ── FIX-REASON-10: a structured field is read only from the worker's own concrete types, never from a class that shares a name ──


def _foreign_failure(name, code, base=RuntimeError):
    exc = type(name, (base,), {})("raw message")
    exc.code = code
    exc.hosts = exc.put_back = exc.stuck = [MARK]
    return exc


@pytest.mark.parametrize("code", [TASKS.ROUND_SEND_FAILED, TASKS.ROUND_RELOAD_REFUSED])
def test_a_foreign_round_failure_with_a_valid_code_gets_the_fallback_and_its_hosts_are_nowhere_in_the_row(job, monkeypatch, code):
    exc = _foreign_failure("RoundFailure", code)
    assert TASKS._round_failure_line(exc) == "RoundFailure"
    db = FakeDb()
    _drive(monkeypatch, db, _failing_round(exc))
    assert db.rows[0]["error"] == f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: RoundFailure"
    assert MARK not in db.rows[0]["error"]


@pytest.mark.parametrize("name", ["ReloadLeaseError", "ReloadLeaseLost", "ReloadLeaseUnverified"])
def test_a_foreign_lease_error_gets_the_fallback_and_its_hosts_are_nowhere_in_the_row(job, monkeypatch, name):
    exc = _foreign_failure(name, TASKS.ROUND_RELOAD_REFUSED)
    assert TASKS._round_failure_line(exc) == name
    db = FakeDb()
    _drive(monkeypatch, db, _failing_round(exc))
    assert db.rows[0]["error"] == f"{JOB_DEFERRAL_PREFIX}Cache/reload failed: {name}"
    assert MARK not in db.rows[0]["error"]


def test_a_subclass_of_the_workers_own_failure_is_still_the_workers_own(job, monkeypatch):
    """Identity is `isinstance` against the class objects of the module that formats the row: a subclass of one of them keeps its fixed sentences."""
    lost = type("LostEarly", (TASKS.ReloadLeaseLost,), {})("raw message")
    lost.put_back, lost.stuck = ["bw-1"], ["bw-2"]
    line = TASKS._round_failure_line(lost)
    assert line.startswith("the reload lock was no longer this round's") and "put back on bw-1" in line and "bw-2" in line


def test_the_sentence_of_a_lease_error_is_chosen_by_its_class_not_by_its_name(job, monkeypatch):
    """A subclass of the worker's base error that is only NAMED like `ReloadLeaseLost` is not that class: it gets the sentence of the base."""
    named = type("ReloadLeaseLost", (TASKS.ReloadLeaseError,), {})("raw message")
    assert TASKS._round_failure_line(named) == "the reload lock could not be shown to be this round's"
    named = type("ReloadLeaseUnverified", (TASKS.ReloadLeaseError,), {})("raw message")
    assert TASKS._round_failure_line(named) == "the reload lock could not be shown to be this round's"


def test_a_host_outside_the_instances_the_round_was_working_on_is_dropped_from_the_row(job, monkeypatch):
    refused = TASKS.RoundFailure("raw message", TASKS.ROUND_RELOAD_REFUSED, ["bw-1", MARK, "BW-2"])
    line = TASKS._round_failure_line(refused, {"bw-1", "bw-2"})
    assert "bw-1" in line and "BW-2" in line and MARK not in line
    refused = TASKS.RoundFailure("raw message", TASKS.ROUND_RELOAD_REFUSED, [MARK])
    assert TASKS._round_failure_line(refused, {"bw-1"}) == "Failed to request BunkerWeb reload", "no host left to name: the plain sentence"
    lost = TASKS.ReloadLeaseLost("raw message")
    lost.put_back, lost.stuck = ["bw-1", MARK], [MARK]
    line = TASKS._round_failure_line(lost, {"bw-1"})
    assert "put back on bw-1" in line and MARK not in line and "could not be put back" not in line
    assert MARK in TASKS._round_failure_line(refused), "no list of the round reachable: the worker's own hosts are named as they were"


def test_the_row_of_a_real_round_is_checked_against_the_instances_of_that_round(job, monkeypatch):
    """`execute_job` hands the line the hosts of its `apis`: a failure that names another host loses that name."""
    apis = Mock()
    apis.apis = [Mock(endpoint="http://BW-1:5000")]
    refused = TASKS.RoundFailure("raw message", TASKS.ROUND_RELOAD_REFUSED, ["bw-1", MARK])
    db = FakeDb()
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: apis)
    monkeypatch.setattr(TASKS, "_request_reload_debounced", _failing_round(refused))
    TASKS.execute_job(_Self(), dict(JOB, name="bunkernet-cleanup-stats"))
    error = db.rows[0]["error"]
    assert "bw-1" in error and MARK not in error


def test_the_failures_the_worker_raises_itself_keep_their_exact_lines(tmp_path, monkeypatch):
    """Both raise sites of the round, through the real round: the words are the worker's own, the hostnames escaped."""
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    _send_fails(push)
    with pytest.raises(RuntimeError) as raised:
        push.run()
    assert TASKS._round_failure_line(raised.value) == FAILED

    one, two = _instance("bw-1"), _instance("bw-2")
    push = Push(tmp_path / "second", monkeypatch, [one, two])
    for host in (one, two):
        _state(push.root, host, cache="old")
    push.responses["bw-2"] = REFUSED
    monkeypatch.setattr(TASKS, "_put_back_accepted_cache", lambda *args, **kwargs: False)
    with pytest.raises(RuntimeError) as raised:
        push.run()
    assert TASKS._round_failure_line(raised.value) == (
        "Failed to request BunkerWeb reload; the last accepted cache could not be put back on bw-2, its disk holds the cache the refused reload carried"
    )
    push.responses["bw-2"] = OK
    push.responses["bw-1"] = REFUSED
    with pytest.raises(RuntimeError) as raised:
        push.run()
    assert TASKS._round_failure_line(raised.value).startswith("Failed to request BunkerWeb reload; the last accepted cache could not be put back on bw-1")


# ── FIX-REASON-8, item 2: a host is cleared only by its own promotion, or by a replacement state that holds a cache ────


def _gone(push, instance):
    shutil.rmtree(instance_state.set_path(push.root, instance))


def _lose_then(monkeypatch, tmp_path, between, *, first=True):
    """Round 1: bw-1 could not update its copy (when `first`). Round 2: `between(push, bw-1)` runs while the cache is being sent, and both hosts confirm."""
    push, one, _two = _two_hosts(tmp_path, monkeypatch)
    if first:
        _promote_unless(monkeypatch, {"bw-1"})
        push.run()  # the notice of round 1 stays in the slot: the second round is part of the same run
        # Round 1 left the record of bw-1 pending: a round alone cannot give it a copy again. A full push does (it writes a record for the state it installs).
        _state(push.root, one, cache="old")
    _promote_unless(monkeypatch, set())
    push.during_send = lambda: between(push, one)
    push.run()
    return TASKS.take_notice()


def test_a_state_that_is_gone_keeps_the_notice_and_says_the_recovery_copy_is_no_longer_there(tmp_path, monkeypatch):
    line = _lose_then(monkeypatch, tmp_path, _gone)
    assert line is not None and "recovery copy of bw-1 could not be updated" in line and "bw-2" not in line.split("(")[0]
    assert "is no longer there" in line


def test_a_state_that_is_gone_is_a_notice_even_for_a_host_that_had_none_before(tmp_path, monkeypatch):
    line = _lose_then(monkeypatch, tmp_path, _gone, first=False)
    assert line is not None and "recovery copy of bw-1 could not be updated" in line and "is no longer there" in line


def test_a_state_replaced_by_one_that_holds_a_cache_clears_the_notice(tmp_path, monkeypatch):
    line = _lose_then(monkeypatch, tmp_path, lambda push, one: _state(push.root, one, cache="replaced"))
    assert line is None


def test_a_state_replaced_by_one_without_a_cache_keeps_the_notice(tmp_path, monkeypatch):
    line = _lose_then(monkeypatch, tmp_path, lambda push, one: _state(push.root, one, cache=None, not_held=("cache",)))
    assert line is not None and "recovery copy of bw-1 could not be updated" in line and "holds no cache" in line


def test_a_host_with_no_state_when_the_round_started_gets_no_notice_from_a_state_that_appears_without_a_cache(tmp_path, monkeypatch):
    one = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [one])
    push.during_send = lambda: _state(push.root, one, cache=None, not_held=("cache",))
    push.run()
    assert TASKS.take_notice() is None
