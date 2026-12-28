"""The scheduler never reads an unreachable API as "the database is read-only".

``BaseApiClient.readonly`` used to answer ``True`` when ``GET /system/readonly`` failed. Between the
start-up ping and the first read-only check (a package upgrade restarts the API right there) that
skipped the first-run config saver for good, with a warning that blamed the database. The same
false answer silently dropped the once-jobs of a run, a SIGHUP save, a plugin-settings save and the
manual-config rescan.

What an unknown answer must do, per caller:

- start-up: wait (bounded) and re-probe, run the saver when the answer comes, stop with an error when
  it never does. Never skip the saver on an unknown answer, never assume the database is writable.
- every other writer: re-probe briefly, then fail visibly. Never "success without doing anything".
- the manual-config rescan keeps its request armed instead of consuming it.

``src/scheduler/main.py`` cannot be imported (it starts the scheduler), so its functions are cut out
by AST and run against recorders, as ``test_config_saver_uses_scheduler_python.py`` does.
"""

import ast
import logging
import socket
import sys
from pathlib import Path
from subprocess import DEVNULL, STDOUT
from types import SimpleNamespace

import pytest

from api_client import SchedulerApiClient  # type: ignore
from JobScheduler import JobScheduler  # type: ignore

MAIN = Path(__file__).resolve().parents[3] / "src" / "scheduler" / "main.py"
TREE = ast.parse(MAIN.read_text(encoding="utf-8"), filename=str(MAIN))
UNKNOWN = None


# ── the client: wait for a real answer, bounded ─────────────────────────────────────────────────


class _Recorder:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, message, *a, **k):
        self.errors.append(str(message))

    def warning(self, message, *a, **k):
        self.warnings.append(str(message))

    def debug(self, *a, **k):
        pass


@pytest.fixture
def client():
    api = SchedulerApiClient("http://127.0.0.1:1", "token", timeout=1)
    api._logger = _Recorder()
    return api


def _answers(client, *states):
    queue = list(states)
    calls = []

    def readonly_state():
        calls.append(1)
        return queue.pop(0) if queue else UNKNOWN

    client.readonly_state = readonly_state
    return calls


def test_wait_returns_the_first_real_answer_and_stops_asking(client):
    calls = _answers(client, UNKNOWN, UNKNOWN, False, True)
    slept = []

    assert client.wait_readonly_state(attempts=5, delay=2, sleeper=slept.append) is False
    assert len(calls) == 3
    assert slept == [2, 2]


@pytest.mark.parametrize("state", [True, False])
def test_wait_does_not_sleep_when_the_first_probe_answers(client, state):
    _answers(client, state)
    slept = []

    assert client.wait_readonly_state(attempts=5, delay=2, sleeper=slept.append) is state
    assert slept == []


def test_wait_is_bounded_and_says_unknown(client):
    calls = _answers(client)
    slept = []

    assert client.wait_readonly_state(attempts=4, delay=3, sleeper=slept.append) is UNKNOWN
    assert len(calls) == 4
    assert slept == [3, 3, 3], "no sleep after the last probe"
    assert client._logger.warnings, "an answer that never came must be said"


def test_the_real_client_reads_a_dead_api_as_unknown_not_read_only():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    api = SchedulerApiClient(f"http://127.0.0.1:{port}", "token", timeout=1)
    api._logger = _Recorder()

    assert api.readonly_state() is UNKNOWN
    assert api.wait_readonly_state(attempts=2, delay=0, sleeper=lambda _s: None) is UNKNOWN
    assert api.readonly is True, "the plain guard keeps refusing while nothing can be confirmed"
    assert api._logger.errors == [], "an API restarting under the scheduler is not an ERROR"


# ── JobScheduler: no silent success on an unknown answer ────────────────────────────────────────


class _Api:
    def __init__(self, state):
        self.state = state
        self.dispatched = []

    def wait_readonly_state(self, *args, **kwargs):
        return self.state

    def dispatch_jobs(self, items):
        self.dispatched.extend(items)
        return True, []


@pytest.fixture
def jobs(caplog):
    caplog.set_level(logging.DEBUG, logger="readonly-unknown")
    js = JobScheduler(logging.getLogger("readonly-unknown"))
    js._JobScheduler__jobs = {"misc": [{"name": "noop", "file": "noop.py", "every": "once", "reload": False, "async": False, "path": "/x"}]}
    return js


def test_run_once_fails_loudly_when_the_database_state_is_unknown(jobs, caplog):
    jobs.api_client = _Api(UNKNOWN)

    assert jobs.run_once([], None) is False, "returning True here made a skipped once-batch look like a success"
    assert jobs.api_client.dispatched == []
    assert any(r.levelno >= logging.ERROR and "cannot tell" in r.getMessage().lower() for r in caplog.records)


def test_run_single_fails_loudly_when_the_database_state_is_unknown(jobs, caplog):
    jobs.api_client = _Api(UNKNOWN)

    assert jobs.run_single("noop") is False
    assert jobs.api_client.dispatched == []
    assert any(r.levelno >= logging.ERROR and "cannot tell" in r.getMessage().lower() for r in caplog.records)


def test_run_pending_skips_the_tick_and_keeps_the_jobs_due(jobs, caplog):
    jobs.api_client = _Api(UNKNOWN)
    ran = []
    jobs._schedule.clear()
    try:
        jobs._schedule.every(1).seconds.do(lambda: ran.append(1))
        jobs._schedule.jobs[0].next_run = jobs._schedule.jobs[0].next_run.replace(year=2000)
        assert jobs.run_pending() is True
        assert ran == [], "a job ran while the database state was unknown"
        assert jobs._schedule.jobs[0].should_run, "the job must stay due for the next tick"
    finally:
        jobs._schedule.clear()


def test_a_real_read_only_answer_keeps_its_no_op_contract(jobs):
    jobs.api_client = _Api(True)

    assert jobs.run_once([], None) is True
    assert jobs.run_single("noop") is True
    assert jobs.api_client.dispatched == []


def test_a_writable_answer_dispatches(jobs):
    jobs.api_client = _Api(False)

    assert jobs.run_once([], None) is True
    assert [item["name"] for item in jobs.api_client.dispatched] == ["noop"]


# ── main.py: handlers cut out by AST ────────────────────────────────────────────────────────────


def _function(name):
    node = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))


class _Logger:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, message, *a, **k):
        self.errors.append(str(message))

    def warning(self, message, *a, **k):
        self.warnings.append(str(message))

    def info(self, *a, **k):
        pass

    def debug(self, *a, **k):
        pass


class _Client:
    def __init__(self, state):
        self.state = state
        self.waits = []

    def wait_readonly_state(self, *args, **kwargs):
        self.waits.append(kwargs)
        return self.state

    def readonly_state(self):
        return self.state

    @property
    def readonly(self):
        return self.state is None or self.state

    def get_plugins(self):
        return []


class _Stopped(Exception):
    pass


def _namespace(client, calls, logger):
    def fake_run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=0)

    def stop(status):
        raise _Stopped(status)

    return {
        "subprocess_run": fake_run,
        "sys_executable": sys.executable,
        "BUNKERWEB_PATH": Path("/usr/share/bunkerweb"),
        "LOGGER": logger,
        "API_CLIENT": client,
        "SCHEDULER": object(),
        "RUN": True,
        "RELOAD_SCAN_CONFIGS": False,
        "DEVNULL": DEVNULL,
        "STDOUT": STDOUT,
        "sep": "/",
        "join": lambda *parts: "/".join(parts).replace("//", "/"),
        "build_cmd_env": lambda: {},
        "isfile": lambda path: True,
        "NGINX_TMP_VARIABLES_PATH": Path("/nonexistent/variables.env"),
        "deepcopy": lambda value: value,
        "args": SimpleNamespace(variables=True),
        "tmp_variables_path": Path("/nonexistent/tmp-variables.env"),
        "env": {},
        "environ": {},
        "stop": stop,
        "STARTUP_READONLY_ATTEMPTS": 12,
        "STARTUP_READONLY_DELAY": 5,
        "Optional": __import__("typing").Optional,
    }


def _run(name, state, *call_args, extra=None):
    calls, logger = [], _Logger()
    client = _Client(state)
    namespace = _namespace(client, calls, logger)
    namespace.update(extra or {})
    exec(compile(_function(name), str(MAIN), "exec"), namespace)  # noqa: S102
    try:
        result = namespace[name](*call_args)
    except _Stopped as stopped:
        result = ("stopped", stopped.args[0])
    return SimpleNamespace(calls=calls, logger=logger, client=client, result=result, namespace=namespace)


def test_first_run_waits_for_the_answer_and_never_skips_the_saver_on_unknown():
    out = _run("first_run_readonly", UNKNOWN)

    assert out.result == ("stopped", 1), "an answer that never comes ends the process with an error, so the supervisor restarts it"
    assert out.client.waits and out.client.waits[0].get("attempts", 0) > 1, "start-up must wait, not probe once"
    assert any("read-only" in m for m in out.logger.errors)


@pytest.mark.parametrize("state", [True, False])
def test_first_run_returns_a_real_answer(state):
    out = _run("first_run_readonly", state)

    assert out.result is state


def test_sighup_save_is_not_dropped_as_read_only_when_the_answer_is_unknown():
    out = _run("handle_reload", UNKNOWN, None, None)

    assert out.calls == [], "no write while nothing can be confirmed"
    assert any("cannot tell" in m.lower() for m in out.logger.errors), "the dropped save must be an ERROR that says why"
    assert not any("is read-only" in m for m in out.logger.warnings), "an unknown answer is not a read-only database"


def test_sighup_save_runs_when_writable_and_is_skipped_when_read_only():
    assert len(_run("handle_reload", False, None, None).calls) == 1
    assert _run("handle_reload", True, None, None).calls == []


def test_plugin_settings_save_fails_loudly_on_an_unknown_answer():
    out = _run("run_config_saver", UNKNOWN, "log")

    assert out.result is False
    assert out.calls == []
    assert any("cannot tell" in m.lower() for m in out.logger.errors)


def test_plugin_settings_save_keeps_its_read_only_and_writable_behaviour():
    assert _run("run_config_saver", True, "log").result is False
    assert _run("run_config_saver", True, "log").calls == []
    out = _run("run_config_saver", False, "log")
    assert out.result is True and len(out.calls) == 1


def test_rescan_request_stays_armed_while_the_answer_is_unknown():
    scans = []
    out = _run(
        "rescan_configs_on_reload",
        UNKNOWN,
        extra={"RELOAD_SCAN_CONFIGS": True, "check_configs_changes": lambda generate: scans.append(generate) or True},
    )

    assert out.result is False and scans == []
    assert out.namespace["RELOAD_SCAN_CONFIGS"] is True, "consuming the request on an unknown answer lost the rescan"


def test_rescan_runs_once_writable_and_is_consumed():
    scans = []
    out = _run(
        "rescan_configs_on_reload",
        False,
        extra={"RELOAD_SCAN_CONFIGS": True, "check_configs_changes": lambda generate: scans.append(generate) or True},
    )

    assert out.result is True and scans == [False]
    assert out.namespace["RELOAD_SCAN_CONFIGS"] is False


def test_rescan_is_consumed_without_scanning_when_read_only():
    scans = []
    out = _run(
        "rescan_configs_on_reload",
        True,
        extra={"RELOAD_SCAN_CONFIGS": True, "check_configs_changes": lambda generate: scans.append(generate) or True},
    )

    assert out.result is False and scans == []
    assert out.namespace["RELOAD_SCAN_CONFIGS"] is False


def test_no_site_left_that_reads_the_plain_guard_where_an_unknown_answer_loses_work():
    """The sites above replaced `API_CLIENT.readonly`; this keeps a new one from creeping back in."""
    guarded = {"handle_reload", "run_config_saver", "first_run_readonly", "rescan_configs_on_reload"}
    for node in ast.walk(TREE):
        if isinstance(node, ast.FunctionDef) and node.name in guarded:
            for sub in ast.walk(node):
                assert not (
                    isinstance(sub, ast.Attribute) and sub.attr == "readonly" and isinstance(sub.value, ast.Name) and sub.value.id == "API_CLIENT"
                ), f"{node.name} reads API_CLIENT.readonly at line {sub.lineno}"
