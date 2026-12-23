"""A stored time is one instant, whatever the TZ of the component that writes or reads it.

SQLite, MariaDB and MySQL keep no offset, their drivers store the wall time they are handed, and every
reader takes a naive value as UTC: a scheduler under TZ=Europe/Paris recorded instances one hour ahead.
"""

from datetime import date, datetime, timedelta, timezone
from time import tzset

import pytest
from sqlalchemy import text

from model import Base, Instances, Metadata  # type: ignore


@pytest.fixture
def paris(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    tzset()
    assert datetime.now().astimezone().utcoffset() != timedelta(0)
    yield
    monkeypatch.undo()
    tzset()


def _near_now(moment: datetime) -> bool:
    assert moment.tzinfo is not None, f"{moment!r} is naive: a reader has to guess its zone"
    return abs(moment - datetime.now(timezone.utc)) < timedelta(minutes=1)


def test_an_instance_added_under_another_tz_is_created_now(db, paris):
    assert db.add_instance("bw-1", 5000, "bwapi", "manual") == ""

    instance = db.get_instances()[0]

    assert _near_now(instance["creation_date"]), instance["creation_date"]
    assert _near_now(instance["last_seen"]), instance["last_seen"]


def test_a_time_given_with_an_offset_reads_back_as_the_same_instant(db, paris):
    assert db.add_instance("bw-1", 5000, "bwapi", "manual") == ""
    offset = datetime(2026, 1, 2, 12, 30, 45, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    with db._db_session() as session:
        session.query(Instances).update({Instances.last_seen: offset})
        session.commit()

    with db._db_session() as session:
        stored = session.query(Instances.last_seen).scalar()
        # A naive bound is UTC, and a comparison converts like a write does.
        found = session.query(Instances).filter(Instances.last_seen == datetime(2026, 1, 2, 7, 0, 45)).count()

    assert stored == offset
    assert found == 1


def test_every_timestamp_column_goes_through_the_utc_type(db):
    plain = sorted(
        f"{table.name}.{column.name}" for table in Base.metadata.sorted_tables for column in table.columns if type(column.type).__name__ == "DateTime"
    )

    assert plain == []


@pytest.fixture(params=["UTC", "Europe/Paris", "America/New_York"])
def server_zone(request, db, monkeypatch):
    """A PostgreSQL server in that zone, with the metadata row a change flag lives in."""
    if db.sql_engine.dialect.name != "postgresql":
        pytest.skip("only PostgreSQL has columns with and without a time zone")
    monkeypatch.setenv("PGTZ", request.param)  # libpq sends it as the session's zone, like the server's own setting
    db.sql_engine.dispose()
    with db._db_session() as session:
        assert session.execute(text("SHOW timezone")).scalar() == request.param
        session.add(Metadata(id=1, is_initialized=True, first_config_saved=True))
        session.commit()
    return request.param


@pytest.mark.parametrize("column_type", ["timestamp without time zone", "timestamp with time zone"])
def test_a_change_flag_clears_whatever_the_column_and_server_zone(db, server_zone, column_type):
    # Schemas created before 1.6 keep the change watermarks without a time zone; the upgrade does not alter them.
    written = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    with db._db_session() as session:
        session.execute(text(f"ALTER TABLE bw_metadata ALTER COLUMN last_instances_change TYPE {column_type}"))
        # A row from before the upgrade: the old code bound an aware value too.
        session.execute(text("UPDATE bw_metadata SET instances_changed = TRUE, last_instances_change = CAST(:at AS TIMESTAMP WITH TIME ZONE)"), {"at": written})
        session.commit()

    snapshot = db.get_metadata()
    assert snapshot["last_instances_change"] == written
    assert db.clear_applied_changes(snapshot, ["instances"]) == ""
    assert db.get_metadata()["instances_changed"] is False

    assert db.checked_changes(["instances"], value=True) == ""
    snapshot = db.get_metadata()
    assert _near_now(snapshot["last_instances_change"]), snapshot["last_instances_change"]
    assert db.clear_applied_changes(snapshot, ["instances"]) == ""
    assert db.get_metadata()["instances_changed"] is False


def test_a_date_keeps_its_day_on_a_postgresql_server_in_another_zone(db, server_zone):
    # The PRO API answers a bare date, read back with `.date()` or `strftime`.
    assert db.set_metadata({"pro_expire": datetime(2026, 12, 31)}) == ""

    expire = db.get_metadata()["pro_expire"]

    assert expire.date() == date(2026, 12, 31), expire
    assert expire.utcoffset() == timedelta(0)
