"""A save that a data-loss guard refused stops the whole ``gen/save_config.py`` run.

The custom configurations and the instances come from the same environment the guard judged partial.
"""

import logging
import runpy
import sys
from pathlib import Path

import pytest

import common_utils  # type: ignore
import logger  # type: ignore

ROOT = Path(__file__).resolve().parents[3]
GEN = ROOT / "src" / "common" / "gen"
WRITERS = ["save_custom_configs", "update_instances", "checked_changes"]


@pytest.fixture
def run(db, tmp_path, monkeypatch):
    """Run the saver with ``save_config`` answering ``answer``; return its exit code and the later writes."""
    monkeypatch.syspath_prepend(str(GEN))
    monkeypatch.setattr(common_utils, "get_version", lambda: (ROOT / "src" / "VERSION").read_text().strip())
    monkeypatch.setattr(logger, "getLogger", logging.getLogger)
    for name in ("external", "pro"):
        (tmp_path / name).mkdir()
    variables = tmp_path / "variables.env"
    variables.write_text(f"DATABASE_URI={db.database_uri}\n")
    argv = [str(GEN / "save_config.py"), "--settings", str(ROOT / "src" / "common" / "settings.json"), "--core", str(ROOT / "src" / "common" / "core")]
    argv += ["--plugins", str(tmp_path / "external"), "--pro-plugins", str(tmp_path / "pro"), "--variables", str(variables)]
    monkeypatch.setattr(sys, "argv", argv)

    def _run(answer):
        calls = []
        monkeypatch.setattr(type(db), "save_config", lambda *args, **kwargs: answer)
        for writer in WRITERS:
            monkeypatch.setattr(type(db), writer, lambda *args, _name=writer, **kwargs: calls.append(_name) or "")
        code = 0
        try:
            runpy.run_path(str(GEN / "save_config.py"), run_name="__main__")
        except SystemExit as stopped:
            code = stopped.code
        return code, calls

    return _run


def test_a_refused_save_writes_nothing_else_and_exits_1(run):
    assert run("Refused to save, nothing was written: SERVER_NAME is missing and 2 services exist") == (1, [])


def test_another_save_error_still_writes_the_instances(run):
    # A first start must get its instances even when one setting of the environment is refused.
    assert run("Invalid setting USE_GZIP: not matching regex") == (1, WRITERS)
