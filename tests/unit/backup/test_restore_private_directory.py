"""Pre-restore safety dumps use private directories and remain discoverable in logs."""

import logging
import os
import runpy
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from zipfile import ZipFile

import pytest

_BACKUP = Path(__file__).resolve().parents[3] / "src/common/core/backup"
if str(_BACKUP) not in sys.path:
    sys.path.insert(0, str(_BACKUP))

from backup import write_backup_archive


@pytest.fixture
def restore(tmp_path, monkeypatch, caplog):
    archive = tmp_path / "input.zip"
    archive.write_bytes(b"input")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.delenv("BWCLI_RESTORE_SAFETY_DIRECTORY", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "argv", ["restore.py", str(archive)])
    caplog.set_level(logging.INFO, logger="restore-private")
    seen = {}
    module = ModuleType("backup")
    module.LOGGER = logging.getLogger("restore-private")
    module.BACKUP_DIR = tmp_path / "backups"
    module.DatabaseLockBusy = type("DatabaseLockBusy", (Exception,), {})
    module.acquire_db_lock = lambda: 41
    module.release_db_lock = lambda lock: seen.update(released=lock)
    module.sorted_backups = lambda: []
    module.restore_database = lambda file, db, *, rollback_file=None: seen.update(restored=file, rollback=rollback_file)

    # Contain the unfixed command's predictable shared path during RED runs.
    mkdir = Path.mkdir

    def contained_mkdir(path, *args, **kwargs):
        if path == Path("/tmp/bunkerweb/backups"):
            return None
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", contained_mkdir)

    def backup_database(current_time, *, backup_dir):
        seen["directory"] = backup_dir
        assert backup_dir.is_relative_to(tmp_path), f"unsafe shared directory: {backup_dir}"
        dump = backup_dir / "dump.zip"
        write_backup_archive(dump, "dump.sql", b"-- synthetic database")
        seen["dump"] = dump
        return "db", dump

    module.backup_database = backup_database
    monkeypatch.setitem(sys.modules, "backup", module)

    def run():
        seen.clear()
        old_umask = os.umask(0)
        try:
            with pytest.raises(SystemExit) as exited:
                runpy.run_path(str(_BACKUP / "bwcli/restore.py"), run_name="__main__")
        finally:
            os.umask(old_umask)
        assert seen["directory"].is_relative_to(tmp_path), seen
        assert exited.value.code == 0, caplog.text
        assert seen["released"] == 41
        assert seen["restored"] == archive
        assert seen["rollback"] == seen["dump"], "the restore needs the safety dump to roll back to"
        assert seen["dump"].stat().st_mode & 0o777 == 0o600
        with ZipFile(seen["dump"]) as dumped:
            assert dumped.read("dump.sql") == b"-- synthetic database"
        return seen["directory"]

    return run, scratch


def test_default_dump_directory_is_private_and_fresh(restore):
    run, scratch = restore
    first = run()
    second = run()

    assert first != second
    for directory in (first, second):
        assert directory.parent == scratch
        assert directory.stat().st_mode & 0o777 == 0o700


def test_safety_dump_path_is_logged(restore, tmp_path, monkeypatch, caplog):
    run, _ = restore
    monkeypatch.setenv("BWCLI_RESTORE_SAFETY_DIRECTORY", str(tmp_path / "custom"))

    directory = run()

    assert str(directory / "dump.zip") in caplog.text


@pytest.mark.parametrize("existing_mode", [None, 0o750])
def test_override_is_used_without_changing_existing_permissions(restore, tmp_path, monkeypatch, existing_mode):
    run, _ = restore
    override = tmp_path / "custom"
    if existing_mode is not None:
        override.mkdir(mode=existing_mode)
        override.chmod(existing_mode)
    monkeypatch.setenv("BWCLI_RESTORE_SAFETY_DIRECTORY", str(override))

    assert run() == override
    assert override.stat().st_mode & 0o777 == (0o700 if existing_mode is None else existing_mode)
