"""A log directory the UI user cannot list is skipped, not a 500 on /logs (dev ca6da15cf).

``_list_log_files`` called ``listdir`` on the log directory and on ``letsencrypt/`` unguarded: a mode that allows entering but not
listing (``0o300``) raised ``PermissionError`` out of the page.
"""

import importlib.util
import os
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def logs_module():
    path = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "logs.py"
    spec = importlib.util.spec_from_file_location("logs_route_unlistable", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists any directory")
@pytest.mark.parametrize("unlistable", ["main", "letsencrypt"])
def test_an_unlistable_log_directory_is_skipped(logs_module, monkeypatch, tmp_path, unlistable):
    monkeypatch.setattr(logs_module, "LOGS_PATH", tmp_path)
    (tmp_path / "letsencrypt").mkdir()
    (tmp_path / "ui.log").write_text("x\n")
    (tmp_path / "letsencrypt" / "letsencrypt.log").write_text("x")
    blocked = tmp_path if unlistable == "main" else tmp_path / "letsencrypt"
    blocked.chmod(0o300)  # enter and create, no listing
    try:
        files = logs_module._list_log_files()
    finally:
        blocked.chmod(0o755)

    assert files[unlistable] == []
    other = "letsencrypt" if unlistable == "main" else "main"
    assert files[other] == (["letsencrypt_letsencrypt.log"] if other == "letsencrypt" else ["ui.log"])


def test_a_missing_or_empty_log_directory_is_still_skipped(logs_module, monkeypatch, tmp_path):
    monkeypatch.setattr(logs_module, "LOGS_PATH", tmp_path / "absent")
    assert logs_module._list_log_files() == {"main": [], "letsencrypt": []}
