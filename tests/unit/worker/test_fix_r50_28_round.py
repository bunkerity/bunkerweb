"""FIX-R50-28 (review round 50, worker side).

Item 1: `reload failed: initialization did not confirm readiness` is NOT proof that the candidate did not take effect (`api.lua:315` returns nil on a marker open error, `api.lua:348` reads that as a changed marker, after the HUP).
"""

import pytest
from test_delivery_guarantees import TASKS

# replies that `api.lua` gives before the signal: this request signalled nothing, which says nothing about a manual reload of the same files (BW-2829)
UNPROVEN = [
    ("api.lua:818", "cannot take the swap lock: memory"),
    ("api.lua:824", "a configuration swap is still in progress"),
    ("api.lua:688", "reload not attempted: nginx -t did not finish inside the 25s budget"),
    ("api.lua:661", "cannot run ModSecurity audit preflight"),
    ("api.lua:734", "reload failed: can't create reload marker: Permission denied"),
    ("api.lua:742", "reload failed: can't write reload marker: No space left on device"),
    ("api.lua:775", "err = No such process"),
]


def test_the_readiness_reply_is_not_a_definite_refusal():
    answer = {"status": "error", "msg": "reload failed: initialization did not confirm readiness", "generation": "8:1:1000.9"}
    assert TASKS._reload_refused_for_certain(answer) is False


@pytest.mark.parametrize(("origin", "message"), UNPROVEN, ids=[origin for origin, _ in UNPROVEN])
def test_a_reply_that_only_says_this_request_signalled_nothing_is_no_proof(origin, message):
    assert TASKS._reload_refused_for_certain({"status": "error", "msg": message}) is False


def test_the_configuration_test_verdict_is_proof():
    assert TASKS._reload_refused_for_certain({"status": "error", "msg": "config check failed: nginx: [emerg] unknown directive"}) is True


# ── item 3: a run that follows an unfinished one owes the whole cache a round ─────────────────────────────────────────────────────────────────

from unittest.mock import MagicMock  # noqa: E402

from test_execute_job_deferral_reason import JOB, TASKS as RUN_TASKS, _Self, stub_runtime  # noqa: E402,F401


class _Killed(BaseException):
    """What a kill looks like from inside one process: nothing in `execute_job` catches it."""


class _Broker:
    """The two calls the delivery counter makes; everything else a MagicMock (`exists` is falsy: nothing is owed; `get` answers nothing: no step was handed on)."""

    def __init__(self, reachable=True):
        self.counts = {}
        self.reachable = reachable
        self.other = MagicMock()
        self.other.exists.return_value = 0
        self.other.get.return_value = None

    def incr(self, key):
        if not self.reachable:
            raise ConnectionError("down")
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    def __getattr__(self, name):
        return getattr(self.other, name)


@pytest.fixture
def harness(stub_runtime, monkeypatch, tmp_path):  # noqa: F811
    broker = _Broker()
    rounds = []
    monkeypatch.setattr(RUN_TASKS, "_broker_client", lambda _url: broker)
    monkeypatch.setattr(RUN_TASKS, "_get_apis", lambda *_a: [MagicMock()])
    monkeypatch.setattr(RUN_TASKS, "_request_reload_debounced", lambda apis, url, logger: rounds.append((tmp_path / "a.pem").exists()))
    monkeypatch.setattr(RUN_TASKS, "get_worker_db", lambda: MagicMock(add_job_run=MagicMock(return_value=None)))

    def job_that_writes_then(outcome):
        def run(_data):
            (tmp_path / "a.pem").write_text("issued")
            if isinstance(outcome, type) and issubclass(outcome, BaseException):
                raise outcome()
            return outcome

        stub_runtime.run = MagicMock(side_effect=run)

    return broker, rounds, job_that_writes_then, tmp_path


def test_a_run_redelivered_after_a_kill_requests_a_round_whatever_its_exit_code(harness):
    broker, rounds, job_that_writes_then, tmp_path = harness
    # the first delivery wrote the certificate, then the worker died before any debt was recorded or any send
    job_that_writes_then(_Killed)
    with pytest.raises(_Killed):
        RUN_TASKS.execute_job(_Self("task-7"), dict(JOB))
    assert rounds == [], "the killed run never got as far as a round"
    # the redelivery finds the active certificate, skips issuance and exits 0
    job_that_writes_then(0)
    RUN_TASKS.execute_job(_Self("task-7"), dict(JOB))
    assert rounds == [True], "one round, and the file the dead run wrote is on disk for it to send"


def test_a_normal_run_that_changed_nothing_requests_no_round(harness):
    broker, rounds, job_that_writes_then, tmp_path = harness
    job_that_writes_then(0)
    RUN_TASKS.execute_job(_Self("task-8"), dict(JOB))
    RUN_TASKS.execute_job(_Self("task-9"), dict(JOB))  # another dispatch: a fresh task id
    assert rounds == []


def test_a_redelivered_failed_run_requests_no_round(harness, monkeypatch):
    # A run that failed did not vouch for what is on disk (`certbot-renew` / `certbot-new` exit 2 when they reject
    # their own tree after a failed restore): a round would send a tree the job refused to publish.
    # It behaves as a first delivery with that code: no round, no debt.
    broker, rounds, job_that_writes_then, tmp_path = harness
    owed = []
    monkeypatch.setattr(RUN_TASKS, "_mark_reload_owed", lambda url, logger: owed.append(True))
    job_that_writes_then(_Killed)
    with pytest.raises(_Killed):
        RUN_TASKS.execute_job(_Self("task-10"), dict(JOB))
    job_that_writes_then(2)
    RUN_TASKS.execute_job(_Self("task-10"), dict(JOB))
    assert rounds == [] and owed == []


def test_a_redelivered_failed_run_with_no_instance_writes_no_debt(harness, monkeypatch):
    broker, rounds, job_that_writes_then, tmp_path = harness
    owed = []
    monkeypatch.setattr(RUN_TASKS, "_get_apis", lambda *_a: None)
    monkeypatch.setattr(RUN_TASKS, "_mark_reload_owed", lambda url, logger: owed.append(True))
    job_that_writes_then(_Killed)
    with pytest.raises(_Killed):
        RUN_TASKS.execute_job(_Self("task-13"), dict(JOB))
    job_that_writes_then(2)
    RUN_TASKS.execute_job(_Self("task-13"), dict(JOB))
    assert owed == [] and rounds == []


def test_a_redelivery_with_no_instance_leaves_the_push_owed(harness, monkeypatch):
    broker, rounds, job_that_writes_then, tmp_path = harness
    owed = []
    monkeypatch.setattr(RUN_TASKS, "_get_apis", lambda *_a: None)
    monkeypatch.setattr(RUN_TASKS, "_mark_reload_owed", lambda url, logger: owed.append(True))
    job_that_writes_then(_Killed)
    with pytest.raises(_Killed):
        RUN_TASKS.execute_job(_Self("task-11"), dict(JOB))
    job_that_writes_then(0)
    RUN_TASKS.execute_job(_Self("task-11"), dict(JOB))
    assert owed == [True] and rounds == []


def test_an_unreachable_broker_at_the_start_runs_the_job_and_says_the_risk(harness):
    broker, rounds, job_that_writes_then, tmp_path = harness
    broker.reachable = False
    job_that_writes_then(0)
    RUN_TASKS.execute_job(_Self("task-12"), dict(JOB))
    assert rounds == [], "the job ran; a redelivery cannot be told from a first delivery"
    from test_execute_job_deferral_reason import LOGGER as LOG

    warnings = [str(call.args[0]) for call in LOG.warning.call_args_list]
    assert any("redelivery" in text and "delivery counter" in text for text in warnings), warnings


# ── item 4: a failed enumeration stays on the row whatever happens to the record that was found ───────────────────────────────────────────────

import errno  # noqa: E402
import os  # noqa: E402

from test_job_cache_recovery import Push, _instance, _state  # noqa: E402

import instance_state  # noqa: E402


class _OsWhoseListingFails:
    def __getattr__(self, name):
        return getattr(os, name)

    @staticmethod
    def listdir(*_args, **_kwargs):
        raise OSError(errno.EIO, "injected")


def test_arming_the_lowercase_record_that_exists_does_not_hide_the_unlisted_ones(tmp_path, monkeypatch):
    registered = _instance("bw-1")  # its own record exists and is armed, but `BW-1.gen` could not be looked for
    push = Push(tmp_path, monkeypatch, [registered])
    del push.apis.bw_instances
    _state(push.root, registered, cache="old")
    monkeypatch.setitem(TASKS.registered_names.__globals__, "os", _OsWhoseListingFails())
    push.run()
    assert push.sent == {"job.txt": "new"}, "the cache is still sent"
    notice = TASKS.take_notice()
    assert notice and instance_state.OLDER_COPY_UNMARKED in notice and "bw-1" in notice, notice


# ── item 5: a failed row is composed to fit, the at-risk consequence whole ─────────────────────────────────────────────────────────────────────

import re  # noqa: E402

ROW_MAX = instance_state.REFUSAL_MAX_LENGTH
EXIT_3 = "Job exited with code 3 (changed material, run failed)"


def _at_risk_notice(hosts, cause="OSError (EIO)", cache=True):
    instance_state.take_notice()
    if cache:
        instance_state.track_unkept_caches([], [(host, instance_state.unmarked_cause(cause)) for host in hosts])
    else:
        instance_state.note_unkept_copies([{"hostname": host} for host in hosts], {host: instance_state.unmarked_cause(cause) for host in hosts})
    return instance_state.take_notice()


def _assert_whole_consequence(row, hosts):
    assert len(row) <= ROW_MAX, (len(row), row)
    match = re.search(r"If a later reload is refused, an older (?:cache|state) may be put back on (.*)$", row)
    assert match, row
    names = match.group(1)
    shown = [name for name in re.split(r", | and \d+ more", names) if name]
    assert shown and all(
        any(host == name or host.startswith(name.removesuffix("...")) for host in hosts) for name in shown
    ), names  # a hostname over 100 characters is cut with `...`
    more = re.search(r" and (\d+) more$", names)
    assert len(shown) + (int(more.group(1)) if more else 0) == len(hosts), names


HOSTS_4 = [("h" * 40) + str(i) for i in range(4)]


def test_four_hosts_on_an_exit_3_row_fit_and_keep_the_consequence_whole():
    notice = _at_risk_notice(HOSTS_4)
    assert len(notice) + 2 + len(EXIT_3) > ROW_MAX, "the reviewer's case: the row used to be cut by the database helper"
    row = TASKS._failed_row(EXIT_3, "", notice)
    _assert_whole_consequence(row, HOSTS_4)
    assert row.startswith(EXIT_3 + ". "), "the primary failure is kept whole while it is short"


def test_the_round_row_is_the_same_composition():
    notice = _at_risk_notice(HOSTS_4)
    db = MagicMock()
    TASKS._record_round_refusal(db, ("id",), False, EXIT_3, None, "plugin/job", "run", MagicMock(), notice, True)
    (_run, reason), kwargs = db.update_job_run_error.call_args
    assert kwargs == {"success": False}
    assert reason == TASKS._failed_row(EXIT_3, "", notice)
    _assert_whole_consequence(reason, HOSTS_4)


def test_a_long_primary_failure_is_cut_to_a_minimum_and_the_notice_stays_whole():
    notice = _at_risk_notice(HOSTS_4)
    refusal = "The reload failed on at least one instance. " + "On a host the last accepted files could not be put back. " * 8
    row = TASKS._failed_row(EXIT_3, refusal, notice)
    _assert_whole_consequence(row, HOSTS_4)
    assert row.startswith("The reload failed on at least one instance.")
    assert len(row.split(". If a later")[0]) > 0


@pytest.mark.parametrize("count", [1, 2, 4, 5, 6, 9])
@pytest.mark.parametrize("host_length", [5, 40, 100])
@pytest.mark.parametrize("cache", [True, False], ids=["round", "full-push"])
@pytest.mark.parametrize("primary", [EXIT_3, "x" * 300, "x" * 600])
def test_no_row_exceeds_500_and_the_consequence_is_always_whole(count, host_length, cache, primary):
    hosts = [("n" * host_length) + str(index) for index in range(count)]
    cause = "OSError (EIO)" if host_length < 100 else "a capture that changed after it was sent: " + "m" * 200
    row = TASKS._failed_row(EXIT_3, "" if primary == EXIT_3 else primary, _at_risk_notice(hosts, cause, cache))
    _assert_whole_consequence(row, hosts)


def test_a_row_that_already_fits_is_byte_identical():
    notice = _at_risk_notice(["bw-1"])
    assert TASKS._failed_row(EXIT_3, "", notice) == f"{EXIT_3}. {notice}"


def test_a_row_with_no_at_risk_host_is_the_head_only():
    ordinary = instance_state.recovery_copy_notice(["bw-1"], "OSError (EIO)", cache=True)
    assert TASKS._failed_row(EXIT_3, "", ordinary) == EXIT_3
    assert TASKS._failed_row(EXIT_3, "refused: x", None) == "refused: x"
