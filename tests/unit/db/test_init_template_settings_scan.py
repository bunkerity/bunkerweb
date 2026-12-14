"""init_tables' last step (_it_validate_template_settings) against a concurrent update_template.

The scan rereads every Template_settings row, deletes invalid ones and rewrites ``default`` in
canonical form. ``update_template`` replaces a template's rows (delete + insert, new ids). A scan
that already read the old rows must not fail the reload's settings sync when its UPDATE finds the
row gone, and must not issue an UPDATE for a value that is already canonical.
"""

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.orm.exc import StaleDataError

from fixtures.seed import FIXED_DT, add_setting, make_core_plugin, seed_minimal, session
from model import Settings, Template_settings, Template_steps, Templates  # type: ignore

pytestmark = pytest.mark.slow

TEMPLATE_ID = "tpl"


def _seed_template(db, settings, reuse_ids=False):
    """``settings``: list of (setting_id, default). Every setting is a ``check`` with a permissive regex.

    ``reuse_ids`` seeds the sibling template first, so the template's rows hold the highest ids and
    a delete-and-reinsert of them gets the very same ids back (SQLite reuses the max rowid).
    """
    seed_minimal(db)
    for setting_id, _ in settings:
        add_setting(db, setting_id, context="multisite", type="check", regex="^.*$", default="no")
    with session(db) as s:
        if reuse_ids:
            s.add(Templates(id="sibling", name="Sibling", method="manual", creation_date=FIXED_DT, last_update=FIXED_DT))
            s.flush()
            s.add(Template_steps(id=0, template_id="sibling", title="step"))
            s.flush()
            s.add(Template_settings(template_id="sibling", setting_id=settings[0][0], step_id=0, default="no", suffix=0, order=0))
            s.flush()
        s.add(Templates(id=TEMPLATE_ID, name="Tpl", method="manual", creation_date=FIXED_DT, last_update=FIXED_DT))
        s.flush()
        s.add(Template_steps(id=0, template_id=TEMPLATE_ID, title="step"))
        s.flush()
        for order, (setting_id, default) in enumerate(settings):
            s.add(Template_settings(template_id=TEMPLATE_ID, setting_id=setting_id, step_id=0, default=default, suffix=0, order=order))
        if reuse_ids:
            return
        # A sibling template whose row holds the highest id, as on a real database: SQLite reuses the
        # max rowid, so without it a replaced row would get the old id back and hide the race.
        s.add(Templates(id="sibling", name="Sibling", method="manual", creation_date=FIXED_DT, last_update=FIXED_DT))
        s.flush()
        s.add(Template_steps(id=0, template_id="sibling", title="step"))
        s.flush()
        s.add(Template_settings(template_id="sibling", setting_id=settings[0][0], step_id=0, default="no", suffix=0, order=0))


def _rows(db):
    with session(db) as s:
        stmt = select(Template_settings).filter_by(template_id=TEMPLATE_ID).order_by(Template_settings.order)
        return [(r.setting_id, r.default, r.id) for r in s.scalars(stmt)]


def _replace_rows(db, settings, reuse_ids=False):
    """What update_template does: delete the template's setting rows, insert new ones.

    By default the new rows get new ids; with ``reuse_ids`` they get the old ids back.
    """
    with session(db) as s:
        if not reuse_ids:
            # Keep the max id on a sibling row (see _seed_template) so the new rows never reuse an old id.
            n = len(s.scalars(select(Template_settings).filter_by(template_id="sibling")).all())
            s.add(Template_settings(template_id="sibling", setting_id=settings[0][0], step_id=0, default="no", suffix=n, order=n))
            s.flush()
        s.execute(Template_settings.__table__.delete().where(Template_settings.template_id == TEMPLATE_ID))
        s.flush()
        for order, (setting_id, default) in enumerate(settings):
            s.add(Template_settings(template_id=TEMPLATE_ID, setting_id=setting_id, step_id=0, default=default, suffix=0, order=order))


def _scan(db):
    with db._db_session() as s:
        db._it_validate_template_settings(s)
        s.commit()


def _race_after_first_read(db, replacement):
    """Run ``replacement`` once, from another session, right after the scan's read (inside its first is_valid_setting)."""
    real = db.is_valid_setting
    fired = []

    def hooked(*args, **kwargs):
        if not fired:
            fired.append(True)
            replacement()
        return real(*args, **kwargs)

    db.is_valid_setting = hooked
    return fired


def _updates(db, work):
    """Count the UPDATE statements ``work`` sends to bw_template_settings."""
    seen = []

    def spy(_conn, _cursor, statement, *_):
        if statement.lstrip().upper().startswith("UPDATE") and "bw_template_settings" in statement:
            seen.append(statement)

    event.listen(db.sql_engine, "before_cursor_execute", spy)
    try:
        work()
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", spy)
    return len(seen)


def _only_where_row_ids_are_reused(db):
    """Only SQLite hands a deleted row's id to the next insert; sequences on the server engines never do."""
    if db.sql_engine.dialect.name != "sqlite":
        pytest.skip("row ids are reused by SQLite only; on a server engine the old id matches nothing and the retry covers it")


class TestTemplateSettingsScan:
    def test_canonicalizes_a_non_canonical_default(self, db):
        _seed_template(db, [("TPL_A", "YES")])
        _scan(db)
        assert _rows(db)[0][1] == "yes"

    def test_canonical_rows_issue_no_update(self, db):
        _seed_template(db, [("TPL_A", "yes"), ("TPL_B", "no")])
        assert _updates(db, lambda: _scan(db)) == 0
        assert [r[1] for r in _rows(db)] == ["yes", "no"]

    def test_only_the_non_canonical_row_is_updated(self, db):
        _seed_template(db, [("TPL_A", "yes"), ("TPL_B", "YES")])
        assert _updates(db, lambda: _scan(db)) == 1
        assert [r[1] for r in _rows(db)] == ["yes", "yes"]

    def test_invalid_row_is_still_deleted(self, db):
        _seed_template(db, [("TPL_A", "yes"), ("TPL_B", "YES")])
        with session(db) as s:
            s.execute(update(Template_settings).where(Template_settings.setting_id == "TPL_A").values(default="x"))
            s.execute(update(Settings).where(Settings.id == "TPL_A").values(regex="^(yes|no)$"))
        _scan(db)
        assert [(r[0], r[1]) for r in _rows(db)] == [("TPL_B", "yes")]

    def test_rows_replaced_between_read_and_flush_do_not_fail_the_scan(self, db):
        """The race: the scan read the old rows, update_template replaced them, the scan flushes."""
        _seed_template(db, [("TPL_A", "YES"), ("TPL_B", "YES")])
        fired = _race_after_first_read(db, lambda: _replace_rows(db, [("TPL_A", "YES"), ("TPL_B", "YES")]))
        _scan(db)  # was: StaleDataError / database is locked
        assert fired
        # the retry started from a fresh read: the NEW rows end canonical
        assert [r[1] for r in _rows(db)] == ["yes", "yes"]

    def test_a_replacement_that_reuses_the_row_id_is_not_overwritten(self, db):
        """Probe (a): SQLite hands the replaced row's id to the new row; the scan's UPDATE must not match it."""
        _only_where_row_ids_are_reused(db)
        _seed_template(db, [("TPL_A", "YES")], reuse_ids=True)
        old_ids = [r[2] for r in _rows(db)]
        fired = _race_after_first_read(db, lambda: _replace_rows(db, [("TPL_A", "no")], reuse_ids=True))
        _scan(db)
        assert fired
        rows = _rows(db)
        assert [r[2] for r in rows] == old_ids, "the replacement must reuse the id, or this test proves nothing"
        assert [r[1] for r in rows] == ["no"], "the operator's fresh edit was overwritten by the stale scan"

    def test_a_valid_replacement_that_reuses_the_row_id_is_not_deleted(self, db):
        """Probe (b): the scan read an invalid row, the valid replacement took its id; it must survive."""
        _only_where_row_ids_are_reused(db)
        _seed_template(db, [("TPL_A", "yes")], reuse_ids=True)
        with session(db) as s:
            s.execute(update(Template_settings).where(Template_settings.template_id == TEMPLATE_ID).values(default="x"))
            s.execute(update(Settings).where(Settings.id == "TPL_A").values(regex="^(yes|no)$"))
        old_ids = [r[2] for r in _rows(db)]
        fired = _race_after_first_read(db, lambda: _replace_rows(db, [("TPL_A", "yes")], reuse_ids=True))
        _scan(db)
        assert fired
        rows = _rows(db)
        assert [(r[0], r[1]) for r in rows] == [("TPL_A", "yes")], "the valid replacement was deleted by the stale scan"
        assert [r[2] for r in rows] == old_ids, "the replacement must reuse the id, or this test proves nothing"

    def test_a_row_that_is_still_invalid_after_the_retry_is_deleted(self, db):
        """The retry still deletes what really is invalid."""
        _seed_template(db, [("TPL_A", "yes"), ("TPL_B", "YES")], reuse_ids=True)
        with session(db) as s:
            s.execute(update(Settings).where(Settings.id == "TPL_A").values(regex="^(yes|no)$"))
            s.execute(update(Template_settings).where(Template_settings.setting_id == "TPL_A").values(default="x"))
        _race_after_first_read(db, lambda: _replace_rows(db, [("TPL_A", "x"), ("TPL_B", "YES")], reuse_ids=True))
        _scan(db)
        assert [(r[0], r[1]) for r in _rows(db)] == [("TPL_B", "yes")]

    def test_a_second_stale_read_gives_up_with_the_error(self, db):
        """Retry once only: a scan that goes stale twice raises."""
        _seed_template(db, [("TPL_A", "YES")])
        real = db.is_valid_setting

        def always_racing(*args, **kwargs):
            _replace_rows(db, [("TPL_A", "YES")])
            return real(*args, **kwargs)

        db.is_valid_setting = always_racing
        with pytest.raises(StaleDataError):
            _scan(db)

    def test_init_tables_reports_a_scan_failure_instead_of_raising(self, db, monkeypatch):
        def stale(session):
            raise StaleDataError("stale")

        monkeypatch.setattr(db, "_it_validate_template_settings", stale)
        ok, err = db.init_tables([make_core_plugin("alpha")])
        assert (ok, err) == (False, "stale")
