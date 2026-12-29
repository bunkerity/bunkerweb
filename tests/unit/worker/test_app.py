"""Celery worker database extension lifecycle."""

import importlib.util
import sys
from json import loads
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

ROOT = Path(__file__).resolve().parents[3]


class _Conf(dict):
    __getattr__ = dict.get

    def __setattr__(self, name, value):
        self[name] = value


class _Celery:
    def __init__(self, *_args, **_kwargs):
        self.conf = _Conf()


class _Signal:
    def connect(self, function):
        return function


def _load_app():
    celery = ModuleType("celery")
    signals = ModuleType("celery.signals")
    kombu = ModuleType("kombu")
    celery.Celery = _Celery
    signals.worker_process_init = _Signal()
    signals.worker_process_shutdown = _Signal()
    kombu.Queue = lambda name: name
    modules = {"celery": celery, "celery.signals": signals, "kombu": kombu}
    with patch.dict(sys.modules, modules):
        path = ROOT / "src" / "worker" / "app.py"
        spec = importlib.util.spec_from_file_location("bw_worker_app", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


APP = _load_app()


def test_worker_registers_plugin_models_and_closes(monkeypatch):
    database = Mock()
    logger = Mock()
    register = Mock()
    database_module = ModuleType("Database")
    logger_module = ModuleType("logger")
    extensions_module = ModuleType("plugin_extensions")
    database_module.Database = Mock(return_value=database)
    logger_module.setup_logger = Mock(return_value=logger)
    extensions_module.register_plugin_models = register
    monkeypatch.setitem(sys.modules, "Database", database_module)
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setitem(sys.modules, "plugin_extensions", extensions_module)
    monkeypatch.setenv("DATABASE_URI", "sqlite:///worker.db")

    APP.init_worker_db()
    register.assert_called_once_with(logger, db=database)
    assert APP.get_worker_db() is database

    APP.shutdown_worker_db()
    database.close.assert_called_once()
    assert APP.get_worker_db() is None


def test_worker_without_database_uri_is_noop(monkeypatch):
    monkeypatch.delenv("DATABASE_URI", raising=False)
    APP._worker_db = Mock()
    APP.init_worker_db()
    assert APP.get_worker_db() is None


def test_plugin_registration_failure_does_not_abort_worker(monkeypatch):
    database = Mock()
    logger = Mock()
    database_module = ModuleType("Database")
    logger_module = ModuleType("logger")
    extensions_module = ModuleType("plugin_extensions")
    database_module.Database = Mock(return_value=database)
    logger_module.setup_logger = Mock(return_value=logger)
    extensions_module.register_plugin_models = Mock(side_effect=RuntimeError("bad plugin"))
    monkeypatch.setitem(sys.modules, "Database", database_module)
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setitem(sys.modules, "plugin_extensions", extensions_module)
    monkeypatch.setenv("DATABASE_URI", "sqlite:///worker.db")

    APP.init_worker_db()

    assert APP.get_worker_db() is database
    logger.error.assert_called_once()
    APP.shutdown_worker_db()


def test_a_starting_child_gives_up_on_an_absent_database_before_celery_kills_it(monkeypatch):
    # Celery kills a child that has not reported itself ready within worker_proc_alive_timeout (4 seconds by default), and the child
    # connects to the database before it reports: a shorter allowance than one child's wait kills and restarts it without end.
    database_module = ModuleType("Database")
    logger_module = ModuleType("logger")
    extensions_module = ModuleType("plugin_extensions")
    database_module.Database = Mock()
    logger_module.setup_logger = Mock(return_value=Mock())
    extensions_module.register_plugin_models = Mock()
    monkeypatch.setitem(sys.modules, "Database", database_module)
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setitem(sys.modules, "plugin_extensions", extensions_module)
    monkeypatch.setenv("DATABASE_URI", "sqlite:///worker.db")

    APP.init_worker_db()

    # A warm shutdown waits for a starting child: it must not sit on the 60 seconds a long-lived process retries for.
    retry = database_module.Database.call_args.kwargs.get("retry_timeout", 60)
    assert retry < 10
    # Two connection attempts of DATABASE_CONNECT_TIMEOUT (10s by default) and the pause between them fit.
    assert APP.app.conf.get("worker_proc_alive_timeout", 4.0) > retry + 2 * 10 + 5
    APP.shutdown_worker_db()


@pytest.mark.parametrize("worker_age, status, level", [(3, 0, "warning"), (61, 1, "error")], ids=["still-starting", "outage"])
def test_child_that_cannot_set_up_its_database_never_reports_ready(monkeypatch, worker_age, status, level):
    """Celery swallows what `worker_process_init` raises: a child that survives runs jobs on empty settings.

    A database that starts together with the worker is no error: Celery logs one for any status but 0."""

    class Exited(BaseException):
        pass

    def exit_process(code):
        raise Exited(code)

    database_module = ModuleType("Database")
    logger_module = ModuleType("logger")
    database_module.Database = Mock(side_effect=OSError("read-only file system"))
    logger = Mock()
    logger_module.setup_logger = Mock(return_value=logger)
    monkeypatch.setitem(sys.modules, "Database", database_module)
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setenv("DATABASE_URI", "sqlite:///worker.db")
    monkeypatch.setattr(APP.os, "_exit", exit_process)
    monkeypatch.setattr(APP, "sleep", Mock(), raising=False)
    monkeypatch.setattr(APP, "_worker_started", APP.monotonic() - worker_age, raising=False)

    with pytest.raises(Exited) as exited:
        APP.init_worker_db()

    assert exited.value.args == (status,)
    assert [call[0] for call in logger.method_calls] == [level]
    assert APP.get_worker_db() is None


@pytest.mark.parametrize("connect_seconds", [0, 4], ids=["refused-at-once", "hangs-4s"])
def test_a_child_without_its_database_holds_a_stop_no_longer_than_one_retry_period(monkeypatch, tmp_path, connect_seconds):
    """A warm shutdown waits for a starting child (connect and pause) and Docker kills at 10 s. The pause also paces the restarts: without it a
    refused connection respawns children without end."""
    from datetime import datetime, timedelta

    from sqlalchemy.engine import Engine
    from sqlalchemy.exc import OperationalError

    import Database as database_module

    class Exited(BaseException):
        pass

    clock = [0.0]
    attempts = []

    def pass_time(seconds):
        clock[0] += seconds

    def unreachable(engine):
        attempts.append(clock[0])
        pass_time(connect_seconds or 0.001)
        raise OperationalError("SELECT 1", {}, Exception("unable to reach the database"))

    def exit_process(code):
        raise Exited(code)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 1, 1, tzinfo=tz) + timedelta(seconds=clock[0])

    logger_module = ModuleType("logger")
    logger_module.setup_logger = Mock(return_value=Mock())
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    monkeypatch.setitem(sys.modules, "Database", database_module)
    monkeypatch.setenv("DATABASE_URI", f"sqlite:///{tmp_path}/worker.db")
    monkeypatch.setenv("DATABASE_URI_READONLY", "")
    monkeypatch.setattr(Engine, "connect", unreachable)
    monkeypatch.setattr(database_module, "datetime", Clock)
    monkeypatch.setattr(database_module, "sleep", pass_time)
    monkeypatch.setattr(database_module, "_exit", exit_process)
    monkeypatch.setattr(APP.os, "_exit", exit_process)
    monkeypatch.setattr(APP, "sleep", pass_time)
    monkeypatch.setattr(APP, "monotonic", lambda: clock[0], raising=False)

    with pytest.raises(Exited):
        APP.init_worker_db()

    assert len(attempts) == 1
    assert clock[0] == pytest.approx(max(5, connect_seconds))


def test_route_job_uses_the_manifest_async_flag_when_present():
    assert APP.route_job("task", ({"name": "external-job", "async": True},), {}, {}) == {"queue": "heavy"}
    assert APP.route_job("task", ({"name": "backup-data", "async": False},), {}, {}) == {"queue": "default"}
    assert APP.route_job("task", ({"name": "backup-data"},), {}, {}) == {"queue": "heavy"}
    assert APP.route_job("task", ({"name": "cleanup"},), {}, {}) == {"queue": "default"}
    assert APP.route_job("task", ("not-a-dict",), {}, {}) == {"queue": "default"}


def test_task_routes_is_a_router_sequence_celery_can_evaluate():
    # Celery's MapRoute does `dict(route)` on a dict's values, so a name-to-callable dict raised
    # `TypeError: 'function' object is not iterable` on every publish through this app.
    routes = APP.app.conf.task_routes
    assert isinstance(routes, (list, tuple)), routes
    assert all(callable(router) for router in routes), routes
    assert routes[0]("worker.execute_job", ({"name": "backup-data"},), {}, {}) == {"queue": "heavy"}


def test_worker_and_api_route_from_the_same_set():
    """The API used to carry a hand-synced copy of HEAVY_JOBS; both now import one set.

    Identity can't be asserted here — ``_load_app`` runs under ``patch.dict(sys.modules)``,
    which drops whatever it imported — so this pins the property that made the copies
    drift: no job name is written down anywhere but ``job_queues``.
    """
    import job_queues

    assert APP.HEAVY_JOBS == job_queues.HEAVY_JOBS
    assert job_queues.queue_for("external-job", is_async=True) == "heavy"
    assert job_queues.queue_for("push-configs", is_async=False) == "default"
    assert job_queues.queue_for("push-configs") == "heavy"
    assert job_queues.queue_for("update-check") == "default"

    for source in (ROOT / "src" / "worker" / "app.py", ROOT / "src" / "api" / "app" / "routers" / "jobs.py"):
        assert "backup-data" not in source.read_text(encoding="utf-8"), f"{source} grew a second copy of HEAVY_JOBS"


def test_core_manifest_async_flags_match_heavy_jobs():
    """The manifest source of truth and name-only fallback stay in lockstep."""
    import job_queues

    async_jobs = set()
    missing_async = []
    for manifest in (ROOT / "src" / "common" / "core").glob("*/plugin.json"):
        for job in loads(manifest.read_text(encoding="utf-8")).get("jobs", []):
            if not isinstance(job.get("async"), bool):
                missing_async.append(job["name"])
            if job.get("async") is True:
                async_jobs.add(job["name"])

    assert not missing_async, f"jobs without explicit async: {sorted(missing_async)}"
    assert job_queues.HEAVY_JOBS <= async_jobs, f"heavy jobs without async: {sorted(job_queues.HEAVY_JOBS - async_jobs)}"
    assert async_jobs <= job_queues.HEAVY_JOBS, f"non-heavy async jobs: {sorted(async_jobs - job_queues.HEAVY_JOBS)}"
