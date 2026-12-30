"""The environment of a job: published in one step, identical to what `os.environ.clear()` then `update()` leaves.

`os.environ` writes one variable at a time and glibc searches the whole list for each, so the 90,000 variables of 200 services cost two
minutes per job. These tests count the libc calls instead of timing them.
"""

import ctypes
import os
import subprocess
import sys
from types import ModuleType
from unittest.mock import Mock

import pytest

from test_coldboot_reload_deferral import runtime  # noqa: F401  (fixture)
from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_execute_job_deferral_reason import JOB, _Self
from test_reload_broadcast import _LockRedis, _with_redis

SERVICES_CONFIG = {f"app{index}.example.com_USE_BLACKLIST": "yes" for index in range(3000)}
AWKWARD = {"EMPTY": "", "EQUALS": "a=b=c", "UNICODE": "é€", "BYTES": "\udcff", "lower.and.dots_1": "x"}


def _c_environ():
    """The list libc holds, the one a subprocess inherits, in its order."""
    address = ctypes.c_void_p.in_dll(ctypes.CDLL(None), "environ").value
    entries = []
    while (entry := ctypes.c_char_p.from_address(address + len(entries) * ctypes.sizeof(ctypes.c_char_p)).value) is not None:
        entries.append(entry)
    return entries


def _c_only():
    """Set by C code (readline's `LINES` and `COLUMNS` for one): unknown to `os.environ`, so they outlive `clear()`, at the front."""
    return [entry for entry in _c_environ() if entry.partition(b"=")[0] not in os.environb]


def _inherited():
    """What a subprocess started without `env=` receives."""
    code = "import sys; sys.stdout.buffer.write(open('/proc/self/environ', 'rb').read())"
    return sorted(filter(None, subprocess.run([sys.executable, "-I", "-S", "-c", code], check=True, capture_output=True).stdout.split(b"\0")))


def _snapshot():
    return list(os.environ.items()), list(os.environb.items()), _c_environ(), _inherited()


def _as_before(env):
    os.environ.clear()
    os.environ.update(env)


@pytest.fixture(autouse=True)
def _restore_environment():
    saved = os.environ.copy()
    # A process starts with C-only entries anywhere in the list; the first `clear()` then `update()` moves them to the front.
    _as_before(saved)
    yield
    _as_before(saved)


def test_publishing_leaves_what_clear_and_update_left():
    from process_environment import replace_environment

    libc = ctypes.CDLL(None)
    start = {**os.environ, "DROPPED": "1", "KEPT": "old"}
    target = {"KEPT": "new", **AWKWARD, "PATH": os.environ.get("PATH", "")}

    def scene(publish):
        _as_before(start)
        # Set by C code, so `os.environ` never heard of it and `clear()` leaves it alone.
        libc.setenv(b"SET_BY_C", b"1", 1)
        publish(target)
        return _snapshot()

    today = scene(_as_before)
    libc.unsetenv(b"SET_BY_C")

    assert scene(replace_environment) == today
    assert b"SET_BY_C=1" in _c_environ()
    libc.unsetenv(b"SET_BY_C")


def test_a_name_set_by_c_code_and_by_the_new_environment_is_published_once():
    from process_environment import replace_environment

    libc = ctypes.CDLL(None)
    libc.getenv.restype = ctypes.c_char_p
    libc.setenv(b"SET_BY_C", b"old", 1)
    replace_environment({"PATH": os.environ.get("PATH", ""), "SET_BY_C": "new"})

    assert libc.getenv(b"SET_BY_C") == b"new"
    assert [entry for entry in _c_environ() if entry.startswith(b"SET_BY_C=")] == [b"SET_BY_C=new"]
    assert [entry for entry in _inherited() if entry.startswith(b"SET_BY_C=")] == [b"SET_BY_C=new"]


def test_a_published_environment_can_still_be_written():
    from process_environment import replace_environment

    foreign = _c_only()
    replace_environment({"PATH": os.environ.get("PATH", ""), "A": "1", "B": "2"})
    os.environ["C"] = "3"
    os.environ["A"] = "changed"
    del os.environ["B"]

    assert os.getenv("A") == "changed" and os.getenvb(b"C") == b"3" and "B" not in os.environ
    assert [entry for entry in _c_environ() if not entry.startswith(b"PATH=")] == [*foreign, b"A=changed", b"C=3"]
    assert [entry for entry in _inherited() if entry.startswith((b"A=", b"B=", b"C="))] == [b"A=changed", b"C=3"]


@pytest.mark.parametrize("env", ({"A=B": "x"}, {"": "x"}, {"A": "x\0y"}, {"A\0": "y"}, {"A": 1}))
def test_a_value_os_environ_refuses_is_refused_and_changes_nothing(env):
    from process_environment import replace_environment

    before = _snapshot()
    with pytest.raises((ValueError, TypeError)):
        replace_environment({"FIRST": "1", **env})

    assert _snapshot() == before


def test_without_the_private_structure_of_os_environ_the_public_writes_are_used(monkeypatch):
    from process_environment import replace_environment

    plain = {"OLD": "1"}
    monkeypatch.setattr(os, "environ", plain)
    replace_environment({"A": "1"})

    assert os.environ is plain and plain == {"A": "1"}


def _run_job(monkeypatch, config, run, worker_env=None):
    logger_module = ModuleType("logger")
    logger_module.setup_logger = Mock(return_value=LOGGER)
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setattr(TASKS, "_load_job_config_env", lambda db, logger, *, global_only: dict(config))
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: Mock(add_job_run=Mock(return_value=None)))
    monkeypatch.setattr(TASKS, "_delivery_attempt", lambda *_args: 1)
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: None)
    monkeypatch.setenv("CELERY_BROKER_URL", BROKER)
    for name, value in (worker_env or {}).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(TASKS, "JobExecutor", Mock(return_value=Mock(run=run)))
    with _with_redis(_LockRedis()):
        # Not a LEASE_JOBS one, which gets the broker URL back.
        return TASKS.execute_job(_Self(), {**JOB, "name": "ordinary-job"})


@pytest.mark.parametrize("name, global_only", [("push-configs", True), ("other", False)])
def test_job_settings_scope(monkeypatch, name, global_only):
    database = Mock()
    database.get_resource_groups.return_value = {}
    database.get_config.side_effect = lambda **kwargs: {
        "SERVER_NAME": "site.test",
        "API_TOKEN": "synthetic",
        "PATH": "stored",
        **({} if kwargs["global_only"] else {"site.test_USE_BLACKLIST": "yes"}),
    }
    logger_module = ModuleType("logger")
    logger_module.setup_logger = Mock(return_value=LOGGER)
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: database)
    monkeypatch.setattr(TASKS, "_delivery_attempt", lambda *_args: 1)
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: None)
    monkeypatch.delenv("site.test_USE_BLACKLIST", raising=False)
    seen = {}

    def run(_):
        seen.update(os.environ)
        return 0

    monkeypatch.setattr(TASKS, "JobExecutor", Mock(return_value=Mock(run=run)))
    with _with_redis(_LockRedis()):
        TASKS.execute_job(_Self(), {**JOB, "name": name})
    database.get_config.assert_called_once_with(global_only=global_only, methods=False, with_drafts=False)
    database.get_resource_groups.assert_called_once()
    assert seen["SERVER_NAME"] == "site.test"
    assert seen["API_TOKEN"] == "synthetic"
    assert seen["PATH"] == os.environ["PATH"]
    assert seen.get("site.test_USE_BLACKLIST") == (None if global_only else "yes")


def test_a_job_and_its_subprocesses_see_the_same_environment_as_before(monkeypatch):
    worker_env = {"SHADOWED": "worker", "JOBS_HMAC_SECRET": "secret"}
    config = {"SHADOWED": "stored", "www.example.com_USE_BLACKLIST": "yes", **AWKWARD}
    seen = {}

    def run(_data):
        seen.update(job=_snapshot())
        return 0

    for name, value in worker_env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("CELERY_BROKER_URL", BROKER)
    before = _snapshot()
    expected = {name: value for name, value in os.environ.items() if name not in TASKS.SENSITIVE_ENV_KEYS}
    foreign = _c_only()
    _run_job(monkeypatch, config, run, worker_env)
    after = _snapshot()

    items, _, c_entries, inherited = seen["job"]
    run_vars = {name: value for name, value in items if name in ("BW_JOB_RUN_ID", TASKS.JOB_REQUEUE_COUNT_ENV)}
    expected.update(config)
    expected.update(run_vars)
    assert items == list(expected.items())
    assert c_entries == foreign + [os.fsencode(name) + b"=" + os.fsencode(value) for name, value in expected.items()]
    assert inherited == sorted(c_entries)
    assert after == before


def _raises(_data):
    os.environ["LEFT_BY_JOB"] = "1"
    raise RuntimeError("job failed")


def _edits(_data):
    os.environ["LEFT_BY_JOB"] = "1"
    os.environ["PATH"] = "/nowhere"
    del os.environ["www.example.com_USE_BLACKLIST"]
    ctypes.CDLL(None).unsetenv(b"EQUALS")
    return 0


def _clears(_data):
    os.environ.clear()
    return 0


@pytest.mark.parametrize("run", (_raises, _edits, _clears))
def test_the_workers_environment_is_back_whatever_the_job_did(monkeypatch, run):
    monkeypatch.setenv("CELERY_BROKER_URL", BROKER)
    before = _snapshot()

    _run_job(monkeypatch, {"www.example.com_USE_BLACKLIST": "yes", **AWKWARD}, run)

    assert _snapshot() == before


def test_a_job_environment_is_not_written_one_variable_at_a_time(monkeypatch):
    calls = {"putenv": 0, "unsetenv": 0}

    def counting(name, real):
        def call(*args):
            calls[name] += 1
            return real(*args)

        return call

    seen = {}

    def run(_data):
        seen["services"] = sum(name in os.environ for name in SERVICES_CONFIG)
        return 0

    with monkeypatch.context() as patched:
        patched.setattr(os, "putenv", counting("putenv", os.putenv))
        patched.setattr(os, "unsetenv", counting("unsetenv", os.unsetenv))
        _run_job(patched, SERVICES_CONFIG, run)

    assert seen["services"] == len(SERVICES_CONFIG)
    # What is left is the few variables of the run itself, set on top of the published environment.
    assert calls["putenv"] < 20 and calls["unsetenv"] < 20, calls
