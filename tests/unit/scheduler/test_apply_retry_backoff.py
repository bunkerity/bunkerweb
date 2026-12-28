"""A change that push-configs keeps running and leaving pending must not be re-sent at a fixed rate for ever.

While a plugin or a cache file cannot be written on the worker, push-configs pushes and reloads the rest and acknowledges nothing. The scheduler
re-armed every APPLY_RETRY_INTERVAL (300 s) and its healthcheck added a round every 20th pass, without end.

The real outer loop of ``main.py`` runs here on a simulated clock, against fakes.
"""

import ast
import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from traceback import format_exc
from unittest.mock import patch

import pytest

_MAIN_PATH = Path(__file__).resolve().parents[3] / "src" / "scheduler" / "main.py"
_REAL_MKDIR = Path.mkdir
TICK = 10
START = datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)
ERROR = "deferred: could not write external plugin clamav (see the log above), the previous files were kept; a re-push is still owed"


@pytest.fixture(scope="module")
def scheduler_main(tmp_path_factory):
    sandbox = tmp_path_factory.mktemp("backoff-sandbox")

    def _mkdir(self, *args, **kwargs):
        target = self if self.is_relative_to(sandbox) or not self.is_absolute() else sandbox.joinpath(*self.parts[1:])
        return _REAL_MKDIR(target, *args, **kwargs)

    spec = importlib.util.spec_from_file_location("bw_scheduler_main_backoff", _MAIN_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["bw_scheduler_main_backoff"] = module
    with patch.object(Path, "mkdir", _mkdir):
        spec.loader.exec_module(module)
    yield module
    sys.modules.pop("bw_scheduler_main_backoff", None)


class _Done(Exception):
    pass


def _stop(status):
    raise AssertionError(f"the scheduler stopped itself ({status}): the loop kept failing")


class _World:
    """The clock, the API, the job scheduler and the log in one place."""

    readonly = False

    def __init__(self, duration, run_recorded=True, changes_at=None):
        self.elapsed = 0
        self.duration = duration
        self.run_recorded = run_recorded
        self.changes_at = dict(changes_at or {})
        self.last_run = None
        self.rounds = []  # when the polling loop dispatched push-configs, seconds since the start
        self.healthcheck_rounds = []
        self.in_healthcheck = False
        self.deploys = []  # when deploy-certificates was dispatched
        self.instance_status = "up"
        self.instance_down_at = None
        self.lines = []
        self.metadata = {
            "pro_plugins_changed": False,
            "last_pro_plugins_change": None,
            "external_plugins_changed": True,
            "last_external_plugins_change": "t1",
            "custom_configs_changed": False,
            "last_custom_configs_change": None,
            "plugins_config_changed": {},
            "instances_changed": False,
            "last_instances_change": None,
            "certificates_changed": False,
            "last_certificates_change": None,
        }

    def now(self):
        return START + timedelta(seconds=self.elapsed)

    # the loop's sleep
    def sleep(self, seconds):
        self.elapsed += TICK
        if self.instance_down_at is not None and self.elapsed >= self.instance_down_at:
            self.instance_status, self.instance_down_at = "down", None
        for at in [at for at in self.changes_at if at <= self.elapsed]:
            self.metadata = self.metadata | self.changes_at.pop(at)
        if self.elapsed >= self.duration:
            raise _Done

    def _push(self):
        rounds = self.healthcheck_rounds if self.in_healthcheck else self.rounds
        if self.elapsed not in rounds:  # one pass can dispatch it through reload() and run_single()
            rounds.append(self.elapsed)
        if self.run_recorded:  # the run takes 20 s and leaves the flags raised
            self.last_run = {"success": True, "end_date": (self.now() + timedelta(seconds=20)).isoformat(), "error": ERROR}

    # job scheduler
    def reload(self, env, **kwargs):
        self._push()
        return True

    def run_single(self, name):
        if name == "push-configs":
            self._push()
        elif name == "deploy-certificates":
            self.deploys.append(self.elapsed)
        return True

    def confirm_worker_liveness(self):
        return True

    def run_pending(self):
        pass

    def update_jobs(self):
        pass

    # API client
    def get_metadata(self):
        return dict(self.metadata)

    def get_custom_configs(self):
        return []

    def get_last_job_run(self, name):
        return self.last_run

    def get_config(self):
        return {}

    def get_instances(self):
        return [{"hostname": "bw", "status": self.instance_status}]

    def get_instance_health(self, hostname):
        return "ok", None

    def update_instance(self, hostname, status):
        self.instance_status = status
        return ""

    def checked_changes(self, changes, value=True):
        return ""

    # logger
    def __getattr__(self, name):
        if name in ("debug", "info", "warning", "error"):
            return lambda message, *args: self.lines.append((self.elapsed, name, str(message)))
        raise AttributeError(name)


def _loop(scheduler_main, monkeypatch, tmp_path, world):
    node = next(n for n in ast.walk(ast.parse(_MAIN_PATH.read_text(encoding="utf-8"))) if isinstance(n, ast.While) and ast.unparse(n.test) == "True")

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return world.now()

    def _healthcheck_tick():
        if world.elapsed % 30 == 0:
            scheduler_main.HEALTHCHECK_EVENT.clear()
            world.in_healthcheck = True
            scheduler_main.healthcheck_job()
            world.in_healthcheck = False

    state = {
        "datetime": _Clock,
        "API_CLIENT": world,
        "SCHEDULER": world,
        "LOGGER": world,
        "HEALTHCHECK_LOGGER": world,
        "APPLYING_CHANGES": Event(),
        "DB_LOCK_FILE": tmp_path / "db.lock",
        "HEALTHY_PATH": tmp_path / "healthy",
        "RUN": True,
        "FIRST_START": False,
        "NEED_RELOAD": False,
        "RUN_JOBS_ONCE": True,
        "CONFIG_NEED_GENERATION": True,
        "CONFIGS_NEED_GENERATION": False,
        "PLUGINS_NEED_GENERATION": False,
        "PRO_PLUGINS_NEED_GENERATION": False,
        "CERTIFICATES_NEED_DEPLOYMENT": False,
        "task_futures": [],
        "changed_plugins": [],
        "old_changes": {},
        "last_dispatch": None,
        "healthcheck_job_run": True,
        "scheduler_first_start": False,
        "env": {},
        "sleep": world.sleep,
        "run_pending": _healthcheck_tick,
        "collect": lambda: None,
        "stop": _stop,
        "format_exc": format_exc,
        "refresh_instance_statuses": lambda: True,
        "rescan_configs_on_reload": lambda: False,
        "generate_custom_configs": lambda configs: None,
        "generate_external_plugins": lambda *args: None,
        # globals the healthcheck and the retry keep between passes
        "LAST_PUSH_DISPATCH": None,
        "PENDING_REDISPATCH_PASSES": 0,
        "FAILED_PUSH_FINGERPRINT": None,
        "FAILED_PUSH_AT": None,
        "APPLY_RETRY": (None, 0),
    }
    for name, value in state.items():
        monkeypatch.setattr(scheduler_main, name, value, raising=False)
    # in the module's own globals, as in the process: the healthcheck reads the loop's `old_changes`
    with pytest.raises(_Done):
        exec(compile(ast.unparse(node), str(_MAIN_PATH), "exec"), scheduler_main.__dict__)


def _gaps(rounds):
    return [later - earlier for earlier, later in zip(rounds, rounds[1:])]


def _close(gaps, expected):
    assert len(gaps) == len(expected) and all(abs(gap - want) <= 3 * TICK for gap, want in zip(gaps, expected)), f"waits between rounds: {gaps}"


def test_the_wait_doubles_once_and_never_passes_ten_minutes(scheduler_main, monkeypatch, tmp_path):
    """The worker holds every job-driven cache push while the change is pending, and tells the scheduler nothing: the longest wait is also how late a
    renewed certificate or security list reaches the instances."""
    world = _World(duration=300 + 4 * 600 + 200)

    _loop(scheduler_main, monkeypatch, tmp_path, world)

    _close(_gaps(world.rounds), [300, 600, 600, 600, 600])
    assert len(world.healthcheck_rounds) == 1, f"the healthcheck adds its own rounds: {world.healthcheck_rounds}"


def test_one_line_says_what_is_wrong_and_when_the_next_try_is(scheduler_main, monkeypatch, tmp_path):
    world = _World(duration=300 + 600 + 100)

    _loop(scheduler_main, monkeypatch, tmp_path, world)

    said = [message for _, level, message in world.lines if level in ("warning", "error") and "still pending" in message and ERROR in message]
    assert len(said) == 2, world.lines
    assert all("10 minutes" in message for message in said), said


def test_a_new_change_starts_a_round_at_once_and_the_waits_start_over(scheduler_main, monkeypatch, tmp_path):
    change = {"custom_configs_changed": True, "last_custom_configs_change": "t2"}
    world = _World(duration=3000 + 300 + 100, changes_at={3000: change})

    _loop(scheduler_main, monkeypatch, tmp_path, world)

    after = [at for at in world.rounds if at >= 3000]
    assert after[0] <= 3000 + 2 * TICK, f"the new change waited for the back-off: {world.rounds}"
    _close(_gaps(after), [300])


def test_a_settings_change_during_the_wait_is_pushed_at_once(scheduler_main, monkeypatch, tmp_path):
    world = _World(duration=1100, changes_at={1000: {"plugins_config_changed": {"blacklist": "t2"}}})

    _loop(scheduler_main, monkeypatch, tmp_path, world)

    assert [at for at in world.rounds if 1000 <= at <= 1000 + 2 * TICK], f"the settings change waited: {world.rounds}"


def test_an_instance_that_comes_back_during_the_wait_is_pushed_at_once(scheduler_main, monkeypatch, tmp_path):
    world = _World(duration=1100)
    world.instance_down_at = 1000

    _loop(scheduler_main, monkeypatch, tmp_path, world)

    assert [at for at in world.healthcheck_rounds if 1000 <= at <= 1000 + 30], f"the instance waited: {world.healthcheck_rounds}"


def test_an_attached_certificate_is_deployed_at_once_and_pushed_within_five_minutes(scheduler_main, monkeypatch, tmp_path):
    """deploy-certificates runs at once; its cache push is held by the worker, so the next push-configs carries it."""
    world = _World(duration=1400, changes_at={1000: {"certificates_changed": True, "last_certificates_change": "t2"}})

    _loop(scheduler_main, monkeypatch, tmp_path, world)

    assert [at for at in world.deploys if 1000 <= at <= 1000 + 2 * TICK], f"the certificate was not deployed at once: {world.deploys}"
    # counted from the certificate: that dispatch is the last one, and the change is a new one, so the waits start over
    assert [at for at in world.rounds if 1000 <= at <= 1000 + 300 + 3 * TICK], f"the certificate waited for the back-off: {world.rounds}"


def test_a_dispatch_that_no_run_answered_keeps_the_short_wait(scheduler_main, monkeypatch, tmp_path):
    """Broker down, worker killed: the change must go out soon after it is back."""
    world = _World(duration=4 * 300 + 100, run_recorded=False)

    _loop(scheduler_main, monkeypatch, tmp_path, world)

    _close(_gaps(world.rounds), [300, 300, 300, 300])
