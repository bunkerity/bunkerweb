"""init_tables on an unchanged installation is a no-op: no write, and it reports no change.

The core ``api`` template declares ``MAX_CLIENT_SIZE`` = ``1G`` while the validation scan stores
the canonical ``1g``. The template diff used to compare the raw file value with the stored
canonical one, so every scheduler reload rewrote the row (and the scan rewrote it back) and
``init_tables`` answered "changes applied" each time. The select/multiselect diff did the same by
deleting and re-inserting every option on every run.
"""

import re
from collections import Counter
from json import dumps
from pathlib import Path

import db_methods.initialization as init_mod  # type: ignore
import pytest
from sqlalchemy import event, select

from fixtures.seed import make_core_plugin, session
from model import Multiselects, Selects, Template_settings  # type: ignore

pytestmark = pytest.mark.slow

_DML = re.compile(r"^\s*(INSERT INTO|UPDATE|DELETE FROM)\s+(\w+)", re.I)


def _setting(setting_id, **extra):
    return {"id": f"{setting_id.lower()}-id", "context": "multisite", "default": "", "help": "h", "label": "L", "regex": "^.*$", **extra}


def _settings():
    return {
        "ALPHA_SIZE": _setting("ALPHA_SIZE", type="size", default="1m"),
        "ALPHA_FLAG": _setting("ALPHA_FLAG", type="check", default="no"),
        "ALPHA_MODE": _setting("ALPHA_MODE", type="select", default="a", select=["a", "b"]),
        "ALPHA_LIST": _setting(
            "ALPHA_LIST",
            type="multiselect",
            default="x",
            multiselect=[{"id": "x", "label": "X", "value": "x"}, {"id": "y", "label": "Y", "value": "y"}],
        ),
    }


@pytest.fixture
def plugin_dir(tmp_path, monkeypatch):
    """Point the core plugin directory ``init_tables`` scans at a temp dir."""
    root = tmp_path / "core"

    def fake_path(*parts):
        if tuple(map(str, parts[:5])) == ("/", "usr", "share", "bunkerweb", "core"):
            return Path(root, *parts[5:])
        return Path(*parts)

    monkeypatch.setattr(init_mod, "Path", fake_path)
    return root / "alpha"


def _write_template(plugin_dir, settings):
    (plugin_dir / "templates").mkdir(parents=True, exist_ok=True)
    template = {"name": "Tpl", "steps": [{"title": "s", "subtitle": "s", "settings": list(settings)}], "settings": settings}
    (plugin_dir / "templates" / "tpl.json").write_text(dumps(template))


def _init(db, settings=None):
    return db.init_tables([make_core_plugin("alpha", settings=settings if settings is not None else _settings())])


def _dml(db, work):
    """Run ``work``; return its result and a Counter of (verb, table) statements it sent."""
    seen = Counter()

    def spy(_conn, _cursor, statement, *_):
        match = _DML.match(statement)
        if match:
            seen[(match.group(1).split()[0].upper(), match.group(2))] += 1

    event.listen(db.sql_engine, "before_cursor_execute", spy)
    try:
        return work(), seen
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", spy)


def _defaults(db):
    with session(db) as s:
        return {r.setting_id: r.default for r in s.scalars(select(Template_settings))}


class TestTemplateDefaultsSteadyState:
    def test_a_default_whose_canonical_form_differs_is_stored_canonical(self, db, plugin_dir):
        _write_template(plugin_dir, {"ALPHA_SIZE": "1G", "ALPHA_FLAG": "YES"})
        (ok, err), seen = _dml(db, lambda: _init(db))
        assert (ok, err) == (True, "")
        assert _defaults(db) == {"ALPHA_SIZE": "1g", "ALPHA_FLAG": "yes"}
        # inserted canonical: the validation scan has nothing left to rewrite
        assert seen[("UPDATE", "bw_template_settings")] == 0

    def test_a_second_run_on_unchanged_files_writes_nothing_and_reports_no_change(self, db, plugin_dir):
        _write_template(plugin_dir, {"ALPHA_SIZE": "1G", "ALPHA_FLAG": "YES"})
        assert _init(db) == (True, "")

        result, seen = _dml(db, lambda: _init(db))

        assert result == (False, "")
        assert sum(seen.values()) == 0, dict(seen)

    def test_a_changed_template_default_is_applied_once_and_reported_once(self, db, plugin_dir):
        _write_template(plugin_dir, {"ALPHA_SIZE": "1G"})
        assert _init(db) == (True, "")

        _write_template(plugin_dir, {"ALPHA_SIZE": "2G"})
        result, seen = _dml(db, lambda: _init(db))
        assert result == (True, "")
        assert _defaults(db) == {"ALPHA_SIZE": "2g"}
        assert seen[("UPDATE", "bw_template_settings")] == 1

        result, seen = _dml(db, lambda: _init(db))
        assert result == (False, "")
        assert sum(seen.values()) == 0, dict(seen)

    def test_a_stored_non_canonical_default_is_fixed_once(self, db, plugin_dir):
        """A row left non-canonical by an older release: one rewrite, then steady."""
        _write_template(plugin_dir, {"ALPHA_SIZE": "1G"})
        assert _init(db) == (True, "")
        with session(db) as s:
            s.execute(Template_settings.__table__.update().values(default="1G"))

        _dml(db, lambda: _init(db))
        assert _defaults(db) == {"ALPHA_SIZE": "1g"}
        result, seen = _dml(db, lambda: _init(db))
        assert result == (False, "")
        assert sum(seen.values()) == 0, dict(seen)


class TestOptionsSteadyState:
    def test_unchanged_selects_and_multiselects_are_not_rewritten(self, db, plugin_dir):
        assert _init(db) == (True, "")

        result, seen = _dml(db, lambda: _init(db))

        assert result == (False, "")
        assert sum(seen.values()) == 0, dict(seen)

    def test_a_changed_option_list_is_applied_once(self, db, plugin_dir):
        assert _init(db) == (True, "")

        changed = _settings()
        changed["ALPHA_MODE"]["select"] = ["a", "c", "b"]
        changed["ALPHA_LIST"]["multiselect"] = [{"id": "y", "label": "Y", "value": "y"}]
        result, _ = _dml(db, lambda: _init(db, changed))
        assert result == (True, "")
        with session(db) as s:
            assert [(r.value, r.order) for r in s.scalars(select(Selects).filter_by(setting_id="ALPHA_MODE").order_by(Selects.order))] == [
                ("a", 1),
                ("c", 2),
                ("b", 3),
            ]
            assert [r.option_id for r in s.scalars(select(Multiselects).filter_by(setting_id="ALPHA_LIST"))] == ["y"]

        def again():
            changed = _settings()
            changed["ALPHA_MODE"]["select"] = ["a", "c", "b"]
            changed["ALPHA_LIST"]["multiselect"] = [{"id": "y", "label": "Y", "value": "y"}]
            return _init(db, changed)

        result, seen = _dml(db, again)
        assert result == (False, "")
        assert sum(seen.values()) == 0, dict(seen)

    def test_options_removed_from_a_setting_are_deleted(self, db, plugin_dir):
        assert _init(db) == (True, "")

        dropped = _settings()
        dropped["ALPHA_LIST"].pop("multiselect")
        dropped["ALPHA_MODE"].pop("select")
        assert _init(db, dropped) == (True, "")
        with session(db) as s:
            assert s.scalars(select(Selects).filter_by(setting_id="ALPHA_MODE")).all() == []
            assert s.scalars(select(Multiselects).filter_by(setting_id="ALPHA_LIST")).all() == []
