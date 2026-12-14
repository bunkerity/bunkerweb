"""A run that only rotates refreshes the backup list the UI shows and keeps the last backup date."""

import importlib.util
import logging
import runpy
import sys
from datetime import datetime
from json import dumps, loads
from pathlib import Path
from sqlite3 import connect
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[3]
BACKUP = ROOT / "src/common/core/backup"


def _load_backup(monkeypatch):
    spec = importlib.util.spec_from_file_location("job_backup", BACKUP / "backup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setitem(sys.modules, "backup", module)
    return module


def _run_job(tmp_path, monkeypatch, cached):
    module = _load_backup(monkeypatch)
    db_path = tmp_path / "source.sqlite3"
    connect(db_path).close()
    db = SimpleNamespace(database_uri=f"sqlite:///{db_path}", get_metadata=lambda: {"scheduler_first_start": False})
    monkeypatch.setitem(sys.modules, "Database", SimpleNamespace(Database=lambda *a, **kw: db))
    monkeypatch.setitem(sys.modules, "logger", SimpleNamespace(getLogger=lambda *a: logging.getLogger("job-backup")))
    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *a: SimpleNamespace(db=db, get_cache=lambda *a: dumps(cached).encode())))
    monkeypatch.setattr(module, "acquire_db_lock", lambda: 17)
    monkeypatch.setattr(module, "release_db_lock", Mock())
    monkeypatch.setattr(module, "ensure_backup_dir", lambda directory: directory)
    monkeypatch.setattr(module, "run", Mock(side_effect=AssertionError("a fresh backup must not dump")))
    update = Mock()
    monkeypatch.setattr(module, "update_cache_file", update)
    monkeypatch.setenv("BACKUP_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("FORCE_BACKUP", "no")
    monkeypatch.setenv("USE_BACKUP", "yes")
    monkeypatch.setenv("BACKUP_SCHEDULE", "daily")
    monkeypatch.setenv("BACKUP_ROTATION_STRATEGY", "fifo")
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(BACKUP / "jobs/backup-data.py"))
    return exc.value.code, update


@pytest.mark.parametrize("rotation, kept", [("2", 2), ("7", 4)])
def test_a_rotation_only_run_refreshes_the_list_and_keeps_the_date(tmp_path, monkeypatch, rotation, kept):
    for day, engine in enumerate(("sqlite", "sqlite", "mysql", "mariadb"), start=1):
        (tmp_path / f"backup-{engine}-2000-01-0{day}_00-00-00.zip").write_bytes(b"old")
    monkeypatch.setenv("BACKUP_ROTATION", rotation)

    code, update = _run_job(tmp_path, monkeypatch, {"date": datetime.now().astimezone().isoformat()})

    assert code == 0
    assert len(list(tmp_path.glob("backup-*.zip"))) == kept
    if kept == 2:
        update.assert_called_once()
        assert update.call_args.kwargs == {"keep_date": True}
    else:
        update.assert_not_called()


def test_keep_date_refreshes_only_the_inventory(tmp_path, monkeypatch):
    module = _load_backup(monkeypatch)
    (tmp_path / "backup-sqlite-2000-01-02_00-00-00.zip").write_bytes(b"x")
    stored = {"date": "2026-01-01T00:00:00+00:00", "files": ["backup-sqlite-2000-01-01_00-00-00.zip", "backup-sqlite-2000-01-02_00-00-00.zip"]}
    written = {}
    db = SimpleNamespace(
        get_job_cache_file=lambda *a: dumps(stored).encode(),
        upsert_job_cache=lambda service, name, content, **kw: written.update(content=content) or "",
    )

    assert module.update_cache_file(db, tmp_path, keep_date=True) == ""
    assert loads(written["content"]) == {"date": stored["date"], "files": ["backup-sqlite-2000-01-02_00-00-00.zip"]}

    # Without a stored date there is nothing to keep, so one is written.
    db.get_job_cache_file = lambda *a: b"{}"
    assert module.update_cache_file(db, tmp_path, keep_date=True) == ""
    assert "date" in loads(written["content"])
