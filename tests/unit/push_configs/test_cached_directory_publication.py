"""push-configs publishes a cached directory the way `jobs.Job` and the scheduler do: staged beside, then swapped.

It used to `rmtree` the directory and extract into it, so a failed extraction left a partial tree that was then pushed.
"""

from io import BytesIO
from tarfile import TarFile, TarInfo, open as tar_open

import cache_restore  # type: ignore
import pytest

from test_snapshot_all_kinds import _load


def _tgz(files):
    buffer = BytesIO()
    with tar_open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in files.items():
            info = TarInfo(name)
            info.size = len(data)
            tar.addfile(info, BytesIO(data))
    return buffer.getvalue()


def _row(plugin_id, file_name, data, job_name="job"):
    return {"plugin_id": plugin_id, "service_id": None, "job_name": job_name, "file_name": file_name, "data": data}


@pytest.fixture
def push(tmp_path, monkeypatch):
    module = _load(tmp_path)
    monkeypatch.setattr(cache_restore, "FOLDER_ROOTS", (module.CACHE_PATH,))
    return module


def _disk_full_at(monkeypatch, name):
    real = TarFile._extract_member

    def extract(self, member, *args, **kwargs):
        if member.name.endswith(name):
            raise OSError(28, "No space left on device")
        return real(self, member, *args, **kwargs)

    monkeypatch.setattr(TarFile, "_extract_member", extract)


def test_a_failed_extraction_keeps_the_previous_directory(push, monkeypatch):
    target = push.CACHE_PATH / "plug"
    target.mkdir(parents=True)
    (target / "good").write_text("previous")
    _disk_full_at(monkeypatch, "b")

    push._materialize_cache_row(_row("plug", "tree.tgz", _tgz({"a": b"new", "b": b"new"})))

    assert sorted(p.name for p in target.iterdir()) == ["good"]
    assert (target / "good").read_text() == "previous"
    assert sorted(p.name for p in push.CACHE_PATH.iterdir()) == ["plug"], "staging left beside the target"


def test_a_folder_row_outside_the_cache_roots_is_refused(push, tmp_path):
    victim = tmp_path / "elsewhere"
    victim.mkdir()
    (victim / "keep").write_text("keep")

    push._materialize_cache_row(_row("plug", f"folder:{victim}.tgz", _tgz({"a": b"new"})))

    assert (victim / "keep").exists() and not (victim / "a").exists()


def test_half_a_crs_pair_leaves_both_alone(push):
    directory = push.CACHE_PATH / "modsecurity" / "crs" / "plugins"
    directory.mkdir(parents=True)
    (directory / "old").write_text("old")
    row = _row("modsecurity", f"folder:{directory}.tgz", _tgz({"new": b"new"}), "download-crs-plugins")
    push.db = None

    class Database:
        @staticmethod
        def get_jobs_cache_files(**_kwargs):
            return [row]

    push.cache_publication_lock = lambda _logger: __import__("contextlib").nullcontext()
    push._materialize_caches(Database())

    assert sorted(p.name for p in directory.iterdir()) == ["old"]
