"""A plugin ``ui/`` page that cannot be archived at initialisation never deletes the stored page.

``_it_build_desired_plugins`` used to log a warning and leave the page out of the desired state;
on a re-initialisation the diff then saw a stored page that was no longer desired and deleted it.
"""

from pathlib import Path

import db_methods.initialization as init_mod  # type: ignore
import pytest
from sqlalchemy import select

from fixtures.seed import make_core_plugin, session
from model import Plugin_pages, Plugins  # type: ignore

pytestmark = pytest.mark.slow


@pytest.fixture
def plugin_dir(tmp_path, monkeypatch):
    """Point the core plugin directory ``init_tables`` scans at a temp dir, with a ``ui/`` page."""
    root = tmp_path / "core"

    def fake_path(*parts):
        if tuple(map(str, parts[:5])) == ("/", "usr", "share", "bunkerweb", "core"):
            return Path(root, *parts[5:])
        return Path(*parts)

    monkeypatch.setattr(init_mod, "Path", fake_path)
    ui = root / "alpha" / "ui"
    ui.mkdir(parents=True)
    (ui / "page.html").write_text("<p>v1</p>")
    return root / "alpha"


def _init(db):
    return db.init_tables([make_core_plugin("alpha")])


def _page(db):
    with session(db) as s:
        row = s.scalars(select(Plugin_pages).filter_by(plugin_id="alpha")).first()
        return None if row is None else (bytes(row.data), row.checksum)


def _plugin_exists(db):
    with session(db) as s:
        return s.scalars(select(Plugins).filter_by(id="alpha")).first() is not None


@pytest.fixture
def errors(db, monkeypatch):
    """The messages sent to the Database's logger at error level (the unit logger is silenced and does not propagate)."""
    seen = []
    monkeypatch.setattr(db.logger, "error", lambda message, *args, **kwargs: seen.append(str(message)))
    return seen


def _break_archive(monkeypatch):
    def boom(_path):
        raise PermissionError(13, "Permission denied", "/usr/share/bunkerweb/core/alpha/ui/secret-name")

    monkeypatch.setattr(init_mod, "create_plugin_tar_gz", boom)


def test_a_re_initialisation_with_an_archive_error_keeps_the_stored_page_byte_for_byte(db, plugin_dir, monkeypatch, errors):
    assert _init(db) == (True, "")
    stored = _page(db)
    assert stored is not None

    (plugin_dir / "ui" / "page.html").write_text("<p>v2</p>")
    _break_archive(monkeypatch)
    _init(db)

    assert _page(db) == stored
    assert len(errors) == 1, errors
    assert 'plugin "alpha"' in errors[0]
    assert "PermissionError" in errors[0]
    assert "errno=13" in errors[0]
    assert "secret-name" not in errors[0]


def test_a_first_initialisation_with_an_archive_error_writes_the_plugin_without_the_page_and_says_so(db, plugin_dir, monkeypatch, errors):
    _break_archive(monkeypatch)
    assert _init(db) == (True, "")

    assert _plugin_exists(db)
    assert _page(db) is None
    assert len(errors) == 1, errors
    assert 'plugin "alpha"' in errors[0]
    assert "without its page" in errors[0]


def test_a_removed_ui_directory_still_drops_the_stored_page(db, plugin_dir):
    assert _init(db) == (True, "")
    assert _page(db) is not None

    (plugin_dir / "ui" / "page.html").unlink()
    (plugin_dir / "ui").rmdir()
    assert _init(db) == (True, "")

    assert _page(db) is None


def test_a_healthy_page_is_still_updated(db, plugin_dir):
    assert _init(db) == (True, "")
    before = _page(db)
    (plugin_dir / "ui" / "page.html").write_text("<p>v2</p>")
    assert _init(db) == (True, "")
    after = _page(db)
    assert after is not None and before is not None and after[1] != before[1]
