"""Instances whose recovery copy was lost get one again without waiting for a user change.

A publication that may have reached an instance and was not confirmed leaves that instance's record pending, and only a full
push writes it again. After a failed job-driven cache round nothing started one: every instance stayed without a copy until
somebody saved a configuration, and a refused one then had nothing to put back.
"""

import logging
from json import loads
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import OK, Push, _instance, _state
from test_reload_broadcast import _LockRedis, _with_redis

import instance_state

HOSTS = ("bw-1", "bw-2", "bw-3")
ROOT = Path(__file__).resolve().parents[3]


class Fleet:
    """Three instances with a recovery copy each, one of which can stop answering; jobs run through the real `execute_job`."""

    def __init__(self, tmp_path, monkeypatch):
        self.rows = [_instance(host) for host in HOSTS]
        self.push = Push(tmp_path, monkeypatch, self.rows)
        for row in self.rows:
            _state(self.push.root, row)
        self.unreachable = False  # bw-3 stops answering: the send and the ping fail
        self.marked_down = False  # the healthcheck noticed: the worker no longer serves bw-3
        self.full_push_fails = False
        self.full_pushes = 0
        self.broker = _LockRedis()
        self.sent = []  # every `apply_async` of an extra full push
        self.log = []
        self.flags = {}
        self.push.apis.send_files = self._send_files
        self.push.apis.send_to_apis = self._send_to_apis

        db = Mock()
        db.get_config.return_value = {}
        db.get_resource_groups.return_value = {}
        db.get_services.return_value = []
        db.get_metadata.side_effect = lambda: self.flags.copy()
        db.add_job_run.return_value = ""
        db.record_reload_outcome.return_value = ""
        db.clear_deferred_job_runs.return_value = ""
        monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)
        monkeypatch.setattr(TASKS, "_get_apis", lambda *a: self._apis())
        monkeypatch.setattr(TASKS, "repair_interrupted_sets", lambda *a: None)
        monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *a, **k: False)
        monkeypatch.setattr(TASKS, "_caller_for", lambda api: Mock(send_files=lambda *a, **k: not self._down(api)))
        monkeypatch.setattr(TASKS.execute_job, "apply_async", lambda **kw: self.sent.append(kw), raising=False)
        monkeypatch.setattr(TASKS, "JobExecutor", lambda logger: Mock(run=self._run_job, last_error=None))

        handler = logging.Handler()
        handler.emit = lambda record: self.log.append(record.getMessage())
        logger = logging.getLogger("recovery-rearm-test")
        logger.handlers, logger.propagate = [handler], False
        logger.setLevel(logging.DEBUG)
        monkeypatch.setattr("logger.setup_logger", lambda *a, **k: logger)

    def _down(self, api):
        return self.unreachable and api.endpoint == "http://bw-3:5000"

    def _apis(self):
        served = self.rows[:2] if self.marked_down else self.rows
        apis = self.push.apis
        caller = Mock(apis=[api for api in apis.apis[: len(served)]], bw_instances=served, bw_unusable=[])
        caller.send_files, caller.send_to_apis = apis.send_files, apis.send_to_apis
        return caller

    def _send_files(self, path, endpoint, **kwargs):
        if kwargs.get("before_send") is not None:
            kwargs["before_send"]()
        return not self.unreachable or self.marked_down

    def _send_to_apis(self, method, url, **kwargs):
        ok = not self.unreachable or self.marked_down
        return ok, {row["hostname"]: OK for row in self._served()}

    def _served(self):
        return self.rows[:2] if self.marked_down else self.rows

    def _run_job(self, job_data):
        if job_data["name"] != "push-configs":
            return 1
        # What a full push does to the records: pending for itself before it sends, then a new plain state for every instance it confirmed.
        self.full_pushes += 1
        owner = instance_state.Owner()
        rows = self._served()
        for row in rows:
            instance_state.begin_publication(self.push.root, row, owner)
        if self.full_push_fails or (self.unreachable and not self.marked_down):
            raise SystemExit(2)
        for row in rows:
            _state(self.push.root, row, cache="new")
        return 0

    def execute(self, payload):
        with _with_redis(self.broker):
            task = Mock()
            task.request.id = payload["run_id"]
            task.request.delivery_info = {}
            return TASKS.execute_job(task, payload)

    def job(self, name="blacklist-download", run_id="run-1"):
        return self.execute({"name": name, "plugin_id": "p", "run_id": run_id})

    def run_queued(self):
        """Deliver the oldest extra push that was asked for."""
        queued = self.sent.pop(0)
        self.execute(queued["args"][0])
        return queued

    def usable(self):
        return [row["hostname"] for row in self.rows if self.push.state(row) is not None]

    def said(self, text):
        return [line for line in self.log if text in line]


@pytest.fixture
def fleet(tmp_path, monkeypatch):
    return Fleet(tmp_path, monkeypatch)


def test_a_cache_round_that_loses_the_recovery_copies_asks_for_a_full_push_that_restores_them(fleet):
    fleet.unreachable = True
    fleet.job()
    assert fleet.usable() == [], "the failed round leaves every instance without a usable copy"
    assert len(fleet.sent) == 1, "a full push is asked for"
    queued = fleet.sent[0]
    assert queued["args"][0]["name"] == "push-configs" and queued["countdown"] == 60
    assert queued["task_id"] == queued["args"][0]["run_id"] and queued["queue"] == "heavy"
    assert len(fleet.said("full push")) == 1, "said once"

    fleet.unreachable = False
    fleet.run_queued()
    assert fleet.usable() == list(HOSTS)
    assert fleet.sent == []
    assert len(fleet.said("usable again")) == 1


def test_an_instance_that_stays_unreachable_costs_at_most_three_requests_and_no_push_to_the_others(fleet):
    fleet.unreachable = True
    fleet.job()
    delays = []
    while fleet.sent:
        delays.append(fleet.run_queued()["countdown"])
    assert delays == [60, 300, 900]
    assert fleet.full_pushes == 0, "a push that cannot reach every instance would take the other copies away again"
    for attempt in range(30):  # the owed cache round keeps failing on every later job
        fleet.job(run_id=f"later-{attempt}")
    assert fleet.sent == []
    assert len(fleet.said("stays without a recovery copy")) == 1


def test_once_the_healthcheck_drops_the_unreachable_instance_the_others_are_restored(fleet):
    fleet.unreachable = True
    fleet.job()
    fleet.marked_down = True
    fleet.run_queued()
    assert fleet.full_pushes == 1
    assert fleet.usable() == ["bw-1", "bw-2"], "bw-3 gets its copy with the push its recovery triggers"
    assert fleet.sent == []


def test_a_full_push_that_keeps_failing_is_tried_three_times_and_never_again(fleet):
    fleet.unreachable = True
    fleet.job()
    fleet.unreachable = False
    fleet.full_push_fails = True
    while fleet.sent:
        fleet.run_queued()
    assert fleet.full_pushes == 3
    fleet.job("push-configs", "scheduler-push")
    assert fleet.sent == [], "an ordinary push that fails too does not start over"

    fleet.full_push_fails = False
    fleet.job("push-configs", "user-save")  # an ordinary publication that leaves every copy usable starts a new count
    assert fleet.usable() == list(HOSTS)
    fleet.unreachable = True
    fleet.job(run_id="next-failure")
    assert len(fleet.sent) == 1


def test_rounds_that_lose_the_copies_again_after_each_restore_stop_at_three(fleet):
    """A full push that works and a cache round that never does must not take turns for ever."""
    for attempt in range(8):
        fleet.unreachable = True
        fleet.job(run_id=f"round-{attempt}")
        fleet.unreachable = False
        while fleet.sent:
            fleet.run_queued()
    assert fleet.full_pushes == 3


def test_publications_that_follow_each_other_queue_one_push(fleet):
    fleet.unreachable = True
    for attempt in range(5):
        fleet.job(run_id=f"round-{attempt}")
    assert len(fleet.sent) == 1


def test_a_pending_change_is_left_to_the_scheduler(fleet):
    fleet.unreachable = True
    fleet.job()
    fleet.unreachable = False
    fleet.flags = {"plugins_config_changed": {"modsecurity": "now"}}  # saved between the request and its delivery
    fleet.run_queued()
    assert fleet.full_pushes == 0 and fleet.sent == []
    fleet.full_push_fails = True
    fleet.job("push-configs", "scheduler-push")  # that change's own push, refused: the copies stay lost
    assert fleet.usable() == [] and fleet.sent == []


def test_a_push_in_flight_is_not_doubled(fleet):
    fleet.unreachable = True
    fleet.job()
    fleet.unreachable = False
    fleet.broker.set(TASKS.PUSH_CONFIGS_LOCK_KEY, "someone")
    fleet.run_queued()
    assert fleet.full_pushes == 0 and fleet.sent == []


def test_nothing_is_pushed_when_the_copies_came_back_on_their_own(fleet):
    fleet.unreachable = True
    fleet.job()
    fleet.unreachable = False
    fleet.job("push-configs", "healthcheck-push")
    assert len(fleet.said("usable again")) == 1
    fleet.run_queued()
    assert fleet.full_pushes == 1 and fleet.sent == []
    assert len(fleet.said("usable again")) == 1


def test_a_publication_in_progress_is_not_mistaken_for_lost_copies(fleet):
    owner = instance_state.Owner()
    for row in fleet.rows:
        instance_state.begin_publication(fleet.push.root, row, owner)
    with instance_state.publication_lock(fleet.push.root), _with_redis(fleet.broker):
        TASKS._check_recovery_copies({}, fleet._apis(), "redis://broker", LOGGER, True)
    assert fleet.sent == []


def test_a_job_that_publishes_nothing_neither_asks_nor_restarts_the_count(fleet):
    fleet.unreachable = True
    fleet.job()
    fleet.sent.clear()
    fleet.broker.delete(TASKS.RECOVERY_PUSH_QUEUED_KEY)
    fleet.broker.delete(TASKS.RELOAD_OWED_KEY)
    fleet._run_job = lambda job_data: 0
    fleet.job("sync-bans", "minute")
    assert fleet.sent == []
    assert fleet.broker.get(TASKS.RECOVERY_PUSH_COUNT_KEY) == 1


def test_a_request_the_broker_refuses_is_asked_again_by_the_next_publication(fleet, monkeypatch):
    def refuse(**kwargs):
        raise OSError("broker gone")

    monkeypatch.setattr(TASKS.execute_job, "apply_async", refuse, raising=False)
    fleet.unreachable = True
    result = fleet.job()
    assert result["success"], "the job's own result is untouched"
    monkeypatch.setattr(TASKS.execute_job, "apply_async", lambda **kw: fleet.sent.append(kw), raising=False)
    fleet.job(run_id="next")
    assert len(fleet.sent) == 1


def test_the_scheduler_settings_travel_with_the_extra_push(fleet):
    fleet.unreachable = True
    fleet.execute({"name": "blacklist-download", "plugin_id": "p", "run_id": "r", "env": {"IGNORE_FAIL_SENDING_CONFIG": "yes"}})
    assert fleet.sent[0]["args"][0]["env"] == {"IGNORE_FAIL_SENDING_CONFIG": "yes"}


def test_a_run_that_fails_does_not_restart_the_count(fleet, monkeypatch):
    """A round refused before it sends anything leaves every copy usable: that is no sign that publications work again."""
    fleet.unreachable = True
    fleet.job()
    fleet.unreachable = False
    fleet.run_queued()
    assert fleet.usable() == list(HOSTS)

    def broken(*_a):
        raise OSError("interrupted set")

    monkeypatch.setattr(TASKS, "repair_interrupted_sets", broken)
    fleet.job(run_id="fails-before-sending")
    assert fleet.usable() == list(HOSTS)
    assert fleet.broker.get(TASKS.RECOVERY_PUSH_COUNT_KEY) == 1


def test_the_extra_push_is_the_job_the_plugin_declares(fleet):
    plugin = loads((ROOT / "src" / "common" / "core" / "jobs" / "plugin.json").read_text())
    declared = next(job for job in plugin["jobs"] if job["name"] == "push-configs")
    fleet.unreachable = True
    fleet.job()
    payload = fleet.sent[0]["args"][0]
    assert (payload["plugin_id"], payload["file"], payload["async"]) == (plugin["id"], declared["file"], declared["async"])
    assert payload["path"] == f"/usr/share/bunkerweb/core/{plugin['id']}"
