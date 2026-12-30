"""A re-queued job after a lost worker: one chain goes on, and what the dead run wrote is still delivered.

Same loading technique as ``test_execute_job_deferral_reason.py``: ``execute_job`` runs for real, with the job, the broker and the publication replaced.
"""

from unittest.mock import Mock

import pytest

from jobs import drain_requeue_request, request_requeue
from test_execute_job_deferral_reason import TASKS, _Self


class _Broker:
    def __init__(self):
        self.values = {}

    def incr(self, key):
        self.values[key] = int(self.values.get(key, 0)) + 1
        return self.values[key]

    def expire(self, key, seconds):
        pass

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.values:
            return None
        self.values[key] = value
        return True

    def get(self, key):
        value = self.values.get(key)
        return None if value is None else str(value).encode()

    def exists(self, key):
        return int(key in self.values)

    def delete(self, key):
        self.values.pop(key, None)


class Worker:
    """`certbot-new` on a worker: `deliver` is one delivery of a message, the messages it publishes are in `published`."""

    def __init__(self, monkeypatch):
        self.broker = _Broker()
        self.runs = []
        self.published = []
        self.rounds = []
        self.rows = []
        self.asks = True
        self.code = 1
        logger_module = Mock(setup_logger=Mock(return_value=Mock()))
        monkeypatch.setitem(__import__("sys").modules, "logger", logger_module)
        monkeypatch.setattr(TASKS, "_broker_client", lambda url: self.broker)
        monkeypatch.setattr(TASKS, "get_worker_db", lambda: Mock(add_job_run=lambda name, success, *a, **k: self.rows.append((success, k.get("error")))))
        monkeypatch.setattr(TASKS, "_load_job_config_env", lambda db, logger, *, global_only: {})
        monkeypatch.setattr(TASKS, "_get_apis", lambda *_: Mock())
        monkeypatch.setattr(TASKS, "_request_reload_debounced", self._send)
        monkeypatch.setattr(TASKS, "_check_recovery_copies", lambda *_: None)
        monkeypatch.setattr(TASKS, "queue_for", lambda *a, **k: "heavy")
        monkeypatch.setattr(TASKS, "JobExecutor", lambda logger: Mock(run=self._job, last_error=None))
        monkeypatch.setattr(TASKS.execute_job, "apply_async", self._publish, raising=False)

    def _job(self, job_data):
        self.runs.append(job_data["run_id"])
        if self.asks:
            request_requeue(30, "1 certificate order(s) left", Mock(), state={"services": {}}, progress=True)
        return self.code

    def _send(self, *_):
        self.rounds.append(True)
        self.broker.delete(TASKS.RELOAD_OWED_KEY)

    @property
    def owed(self):
        return self.broker.exists(TASKS.RELOAD_OWED_KEY) == 1

    def next_run(self):
        """Any later job that changes nothing and finds an instance."""
        self.asks, self.code = False, 0
        self.deliver({"name": "sync-bans", "plugin_id": "misc", "run_id": "later"})

    def _publish(self, args, **_):
        self.published.append(args[0])

    def deliver(self, message):
        return TASKS.execute_job(_Self(message["run_id"]), dict(message))


@pytest.fixture
def worker(monkeypatch):
    drain_requeue_request()
    yield Worker(monkeypatch)
    drain_requeue_request()


def dispatch(run_id="run-1", time="2026-12-28T10:00:00+00:00"):
    return {"name": "certbot-new", "plugin_id": "letsencrypt", "file": "certbot-new.py", "path": "/x", "run_id": run_id, "dispatch_time": time}


def test_a_worker_that_died_after_it_queued_the_rest_does_not_start_a_second_chain(worker):
    worker.deliver(dispatch())
    second = worker.published[0]
    worker.deliver(second)
    worker.rounds.clear()

    # The acknowledgement of each of the two was lost, so the broker delivers both again.
    for message in (dispatch(), second):
        worker.deliver(message)

    assert worker.runs == ["run-1", second["run_id"]]
    assert len(worker.published) == 2
    assert len(worker.rows) == 2
    # What the dead run wrote may never have been sent: the next run sends it.
    assert worker.rounds == []
    worker.next_run()
    assert worker.rounds == [True]


def test_two_messages_for_the_same_step_of_a_chain_run_it_once(worker):
    """A worker that died between the publication and its record: the redelivery publishes the step again, under another task id."""
    worker.deliver(dispatch())
    first = worker.published[0]
    twin = first | {"run_id": "twin"}
    worker.deliver(first)
    worker.deliver(twin)
    assert worker.runs == ["run-1", first["run_id"]]
    assert not worker.owed

    # The one that holds the step keeps it through its own redelivery when it had not queued the next one.
    worker.asks = False
    last = worker.published[1]
    worker.deliver(last)
    worker.deliver(last)
    assert worker.runs[-2:] == [last["run_id"], last["run_id"]]


def test_a_newer_dispatch_stops_no_chain_whatever_its_clock_says(worker):
    newer = dispatch("new", "2026-12-28T10:00:01+00:00")
    older = dispatch("old", "2026-12-28T10:00:00+00:00")
    worker.deliver(older)
    worker.deliver(newer)
    of_older, of_newer = worker.published
    worker.deliver(of_newer)
    worker.deliver(of_older)
    assert worker.runs == ["old", "new", of_newer["run_id"], of_older["run_id"]]


def test_an_older_chain_delivered_again_after_a_newer_dispatch_still_sends_what_it_wrote(worker):
    worker.deliver(dispatch("old"))
    older = worker.published[0]
    worker.broker.incr(f"bw:job_attempt:{older['run_id']}")  # its first delivery died after it saved a certificate
    worker.asks, worker.code = False, 0
    worker.deliver(dispatch("new", "2026-12-28T10:00:01+00:00"))
    worker.rounds.clear()
    worker.deliver(older)
    assert worker.rounds == [True]


@pytest.mark.parametrize("code, owed", [(0, True), (1, True), (3, True), (2, False)])
def test_a_handed_on_message_delivered_again_owes_the_send_unless_its_run_refused_the_tree(worker, code, owed):
    """2 is what a run answers when it does not vouch for what is on disk: a tree it refused is not sent for it."""
    worker.code = code
    worker.deliver(dispatch())
    worker.rounds.clear()
    worker.broker.delete(TASKS.RELOAD_OWED_KEY)

    worker.deliver(dispatch())

    assert worker.runs == ["run-1"]
    assert worker.rounds == []
    assert worker.owed is owed


def test_the_send_is_owed_even_when_the_settings_cannot_be_read(worker, monkeypatch):
    worker.deliver(dispatch())
    monkeypatch.setattr(TASKS, "_load_job_config_env", Mock(side_effect=OSError("database away")))

    assert worker.deliver(dispatch())["success"]

    assert worker.owed
    assert len(worker.rows) == 1


def test_a_late_redelivery_does_not_hide_that_the_chain_ended_in_failure(worker):
    """The jobs page shows the newest row."""
    worker.deliver(dispatch())
    worker.asks, worker.code = False, 2
    worker.deliver(worker.published[0])

    worker.deliver(dispatch())

    assert [success for success, _ in worker.rows] == [True, False]
    assert worker.owed


def test_a_handed_on_message_is_never_abandoned_as_a_job_that_kills_its_worker(worker):
    worker.deliver(dispatch())
    for _ in range(TASKS.MAX_DELIVERY_ATTEMPTS):
        worker.broker.incr("bw:job_attempt:run-1")

    worker.deliver(dispatch())

    assert len(worker.rows) == 1
    assert worker.owed


def test_a_twin_that_ran_because_its_claim_failed_still_owes_its_send(worker):
    """The claim fails open: a twin that could not reach the broker ran the job, and may have written before it died."""
    worker.deliver(dispatch())
    first = worker.published[0]
    twin = first | {"run_id": "twin"}
    worker.broker.incr("bw:job_attempt:twin")  # its first delivery ran without a claim and died
    worker.asks, worker.code = False, 0
    worker.deliver(first)  # takes the claim, and finds nothing left to do
    worker.rounds.clear()

    worker.deliver(twin)

    assert worker.runs == ["run-1", first["run_id"]]
    assert worker.owed


@pytest.mark.parametrize("code, returned, rounds", [(1, 3, [True]), (0, 2, [])])
def test_a_refused_re_queue_is_a_failed_run_that_still_sends_what_changed(worker, monkeypatch, code, returned, rounds):
    monkeypatch.setattr(TASKS.execute_job, "apply_async", Mock(side_effect=RuntimeError("down")), raising=False)
    worker.code = code
    result = worker.deliver(dispatch())
    assert (result["return_code"], result["success"]) == (returned, False)
    assert worker.rounds == rounds


def test_a_redelivered_run_whose_re_queue_is_refused_still_sends(worker, monkeypatch):
    monkeypatch.setattr(TASKS.execute_job, "apply_async", Mock(side_effect=RuntimeError("down")), raising=False)
    worker.code = 0
    worker.broker.incr("bw:job_attempt:run-1")
    worker.deliver(dispatch())
    assert worker.rounds == [True]
