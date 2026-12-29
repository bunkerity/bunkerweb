"""Dev ``eeb946821`` and ``efb72bac5``: a manual custom config must survive an incomplete scan, a failed write and a template twin.

The ``/etc/bunkerweb/configs`` folder holds the operator's own ``.conf`` files, and ``check_configs_changes``
reads it back as the whole truth: ``save_custom_configs(..., "manual")`` replaces EVERY manual row with what
the scan found. So any scan that quietly sees less than is on disk deletes rows, and any pass that removes a
source file before its replacement is safely written lets the next scan delete the row too.

``check_configs_changes`` is nested inside ``main()``, so (like ``test_scheduler_env_and_config_rescan``) the
real function body is lifted out of the file and run over a throwaway tree.
"""

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import custom_configs_drift

from test_scheduler_env_and_config_rescan import _MAIN_PATH, _check_configs_changes_source, scheduler_main  # noqa: F401


class _Api:
    def __init__(self, db_configs=()):
        self.db_configs = list(db_configs)
        self.saved = None

    def get_custom_configs(self):
        return list(self.db_configs)

    def save_custom_configs(self, configs, method):
        self.saved = (configs, method)
        return ""


def _row(name, *, type="http", service_id=None, data=b"# db", method="manual", template=None):
    return {"service_id": service_id, "type": type, "name": name, "data": data, "method": method, "template": template, "is_draft": False}


def _put(root: Path, relative: str, content: str = "# manual") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def rescan(scheduler_main, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(custom_configs_drift, "PROJECTION_STATE_PATH", tmp_path / "projection.json")
    root = tmp_path / "configs"
    root.mkdir()

    def run(db_configs=(), *, generate=False):
        api = _Api(db_configs)
        namespace = dict(vars(scheduler_main))
        namespace.update(
            {
                "API_CLIENT": api,
                "LOGGER": Mock(),
                "CUSTOM_CONFIGS_PATH": root,
                "generate_custom_configs": lambda *a, **k: None,
                "scheduler_first_start": False,
            }
        )
        exec(compile(_check_configs_changes_source(), str(_MAIN_PATH), "exec"), namespace)  # noqa: S102
        result = namespace["check_configs_changes"](generate=generate)
        return SimpleNamespace(result=result, api=api, logger=namespace["LOGGER"])

    run.root = root
    return run


class TestEfb72bac5TemplateTwinOfAnotherType:
    """A service whose template carries ``tpl`` as a ``modsec`` config must not swallow an operator's
    ``server-http/<service>/tpl.conf``: the two share a service and a name, not a type."""

    def test_a_manual_file_with_the_name_of_a_template_config_of_another_type_is_saved(self, rescan):
        _put(rescan.root, "server-http/app.example/tpl.conf")
        run = rescan([_row("tpl", type="modsec", service_id="app.example", method="default", template="low")])

        assert run.result is True
        assert run.api.saved is not None
        configs, method = run.api.saved
        assert method == "manual"
        assert [c["exploded"] for c in configs] == [("app.example", "server-http", "tpl")]

    def test_the_template_config_of_the_same_type_is_still_not_saved_back(self, rescan):
        """The API stores the type with an underscore, the folder spells it with a hyphen."""
        _put(rescan.root, "server-http/app.example/tpl.conf", "# written by the projection")
        run = rescan([_row("tpl", type="server_http", service_id="app.example", method="default", template="low")])

        assert run.api.saved is None or run.api.saved[0] == []


class TestEeb946821ScanMustBeComplete:
    def test_an_unreadable_subfolder_does_not_commit_a_partial_scan(self, rescan, monkeypatch):
        """``Path.rglob`` swallows the ``PermissionError``: the scan then reports one file where two exist, and
        the bulk save deletes the row of the one it could not see."""
        _put(rescan.root, "http/keep.conf", "# keep")
        hidden = _put(rescan.root, "server-http/app1.example.com/hidden.conf", "# hidden")
        rows = [_row("keep", data=b"# keep"), _row("hidden", type="server_http", service_id="app1.example.com", data=b"# hidden")]
        scandir = os.scandir

        def deny(path="."):
            if not isinstance(path, int) and os.fspath(path) == str(hidden.parent):
                raise PermissionError(13, "unreadable subfolder", str(path))
            return scandir(path)

        monkeypatch.setattr(os, "scandir", deny)
        run = rescan(rows)

        assert run.api.saved is None, "a scan that could not read part of the folder must not replace the rows"
        assert not run.result, "and must not ask its caller to regenerate over the folder"
        assert hidden.read_text(encoding="utf-8") == "# hidden"

    def test_an_unreadable_file_does_not_raise_nor_save(self, rescan, monkeypatch):
        path = _put(rescan.root, "http/only.conf", "# unsaved edit")
        read = Path.read_text

        def deny(self, *args, **kwargs):
            if self == path:
                raise PermissionError(13, "read denied", str(self))
            return read(self, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", deny)
        run = rescan([_row("only", data=b"# retained")])

        assert run.api.saved is None
        assert not run.result
        assert path.read_bytes() == b"# unsaved edit"

    def test_a_missing_folder_is_created_not_read_as_a_failed_scan(self, rescan):
        rescan.root.rmdir()
        run = rescan([])

        assert run.result is False
        assert run.api.saved is None


class TestEeb946821GenerationKeepsManualSources:
    @pytest.fixture
    def generate(self, scheduler_main, tmp_path, monkeypatch):  # noqa: F811
        root = tmp_path / "configs"
        root.mkdir()
        monkeypatch.setattr(scheduler_main, "read_projection", lambda *a, **k: None)
        monkeypatch.setattr(scheduler_main, "write_projection", lambda *a, **k: None)
        monkeypatch.setattr(scheduler_main, "LOGGER", Mock())

        def run(configs):
            return scheduler_main.generate_custom_configs(configs, original_path=root)

        run.root = root
        return run

    def test_a_failed_write_keeps_the_manual_source_for_the_next_scan(self, generate, scheduler_main, monkeypatch):  # noqa: F811
        path = _put(generate.root, "http/only.conf", "# retained")

        def fail(path, data):
            raise OSError("disk full")

        monkeypatch.setattr(scheduler_main, "_write_atomic", fail)
        generate([_row("only", data=b"# retained")])

        assert path.read_text(encoding="utf-8") == "# retained", "the only copy of an operator's file is gone: the next scan deletes its row"

    def test_an_empty_manual_config_keeps_its_file(self, generate):
        """No data is not no file: a manual row with an empty body came from an empty file, and without it the
        next scan no longer finds the row's file and deletes the row."""
        path = _put(generate.root, "http/empty.conf", "")
        generate([_row("empty", data=b"")])

        assert path.is_file()

    def test_a_stale_file_and_a_non_manual_file_are_still_removed(self, generate):
        stale = _put(generate.root, "http/stale.conf")
        stale_service = _put(generate.root, "server-http/app.example/stale.conf")
        ui_file = _put(generate.root, "http/from-ui.conf", "# old")
        generate([_row("from-ui", data=b"# new", method="ui")])

        assert not stale.exists()
        assert not stale_service.exists()
        assert not stale_service.parent.exists()
        assert ui_file.read_text(encoding="utf-8") == "# new\n"

    def test_a_manual_row_replaces_its_file_with_the_database_bytes(self, generate):
        path = _put(generate.root, "server-http/app.example/mine.conf", "# old")
        generate([_row("mine", type="server_http", service_id="app.example", data=b"# new")])

        assert path.read_text(encoding="utf-8") == "# new\n"

    def test_a_symlinked_subfolder_is_unlinked_never_followed(self, generate, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        keep = outside / "do-not-touch.conf"
        keep.write_text("# not ours")
        (generate.root / "http").mkdir()
        (generate.root / "http" / "link").symlink_to(outside, target_is_directory=True)
        generate([])

        assert keep.read_text() == "# not ours"
        assert not (generate.root / "http" / "link").exists()
