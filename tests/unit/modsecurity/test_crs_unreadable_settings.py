"""A job is not run on settings that could not be read.

Run on an empty environment, the CRS downloader reads an absent `MODSECURITY_CRS_PLUGINS` as "the operator emptied it": it publishes an
empty set, removes every plugin and asks for a render. Here the real `execute_job` dispatches the real job over real cache files.
"""

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import logger
from test_crs_manifest_no_url import CUSTOM_URL, job  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]
PLUGINS = f"sample {CUSTOM_URL}"


def _load_tasks():
    """celery is not in the unit venv: `src/worker/tasks.py` is loaded for real with its `worker.*` imports stubbed."""
    worker_app = ModuleType("worker.app")
    worker_app.app = SimpleNamespace(task=lambda **_options: lambda function: function)
    worker_app.get_worker_db = lambda: None
    worker_executor = ModuleType("worker.executor")
    worker_executor.JobExecutor = Mock()
    with patch.dict(sys.modules, {"worker": ModuleType("worker"), "worker.app": worker_app, "worker.executor": worker_executor}):
        spec = importlib.util.spec_from_file_location("bw_worker_tasks_unreadable", ROOT / "src" / "worker" / "tasks.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


TASKS = _load_tasks()


@pytest.fixture
def worker(job, monkeypatch):  # noqa: F811
    monkeypatch.setattr(logger, "setup_logger", Mock(return_value=Mock()))
    monkeypatch.setattr(TASKS, "_delivery_attempt", lambda *_args: 1)
    monkeypatch.setattr(TASKS, "_get_apis", lambda *_args: Mock())
    monkeypatch.setattr(TASKS, "_reload_is_owed", lambda *_args: True)
    monkeypatch.setattr(TASKS, "_check_recovery_copies", Mock())
    reload_round = Mock()
    monkeypatch.setattr(TASKS, "_request_reload_debounced", reload_round)

    def run_job(_data):
        seen = job(MODSECURITY_CRS_PLUGINS=os.environ.get("MODSECURITY_CRS_PLUGINS", ""))
        raise SystemExit(seen.status)

    executor = Mock(run=Mock(side_effect=run_job))
    monkeypatch.setattr(TASKS, "JobExecutor", Mock(return_value=executor))

    db = Mock()
    db.add_job_run.return_value = None
    db.get_config.return_value = {"MODSECURITY_CRS_PLUGINS": PLUGINS}
    db.get_resource_groups.return_value = {}
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: db)

    def dispatch():
        data = {"name": "download-crs-plugins", "plugin_id": "modsecurity", "run_id": "run-1"}
        return TASKS.execute_job(SimpleNamespace(request=SimpleNamespace(id="run-1", delivery_info={})), data)

    return SimpleNamespace(db=db, executor=executor, dispatch=dispatch, reload_round=reload_round)


@pytest.mark.parametrize("broken", ["get_config", "get_resource_groups"])
def test_unreadable_settings_fail_the_run_and_publish_nothing(job, worker, broken):  # noqa: F811
    seen = job(MODSECURITY_CRS_PLUGINS=PLUGINS)
    assert seen.installed == ["custom-1", "sample-1"]
    stored = dict(seen.rows)
    getattr(worker.db, broken).side_effect = OSError("password=hunter2 at /var/lib/secret")

    result = worker.dispatch()

    worker.executor.run.assert_not_called()
    assert seen.rows == stored and sorted(p.name for p in seen.plugins_dir.iterdir()) == ["custom-1", "sample-1"]
    assert result["success"] is False and result["needs_reload"] is False
    row = worker.db.add_job_run.call_args
    assert row.args[1] is False
    assert row.kwargs["error"] == "Job not run: the configuration could not be read from the database (OSError)"
    worker.db.checked_changes.assert_not_called()
    worker.reload_round.assert_not_called()  # not even a push an earlier job left owed: its acknowledgements wait too

    # The next dispatch, once the database answers, runs as usual and settles what was owed.
    getattr(worker.db, broken).side_effect = None
    assert worker.dispatch()["success"] is True
    worker.executor.run.assert_called_once()
    worker.reload_round.assert_called_once()
