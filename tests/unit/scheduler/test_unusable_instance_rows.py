"""An instance row no API client can be built from must not stop the scheduler.

A stored API port that is not a port (`5000x` written by 1.6.18 on SQLite, `70000` on every engine, an autoconf
annotation) made `API.from_instance` raise `ValueError` at the scheduler's start, at each instance regeneration and in
the healthcheck, and the bare `except` of `main()` ended in `stop(1)`. The scheduler now logs the instance and skips
it; the others keep being served.

Real SQLite `Database` behind the scheduler stand-in; the real `API.build_endpoint`; the real functions of `main.py`.
"""

import logging
from types import SimpleNamespace

import pytest

from model import Instances  # type: ignore

ALL_BAD_ROWS = {"bw-70000": {"port": 70000}, "bw-text": {"port": "5000x"}, "bw-zero": {"https_port": 0, "listen_https": True}}
SQLITE_ONLY_ROWS = {"bw-text"}  # the integer column of a strict engine refuses "5000x"; only SQLite stored it


@pytest.fixture
def rows(db, db_engine, fake_sched, fake_api, sched_main, monkeypatch):
    """A real database holding a healthy instance and one of each bad row, installed as `main.SCHEDULER.db`."""
    bad = {hostname: columns for hostname, columns in ALL_BAD_ROWS.items() if db_engine == "sqlite" or hostname not in SQLITE_ONLY_ROWS}
    db.initialize_db("1.7.0", "Docker")
    db.add_instance("bw-ok", 5000, "bwapi", "manual")
    for hostname in bad:
        db.add_instance(hostname, 5000, "bwapi", "manual")
    with db._db_session() as session:
        for hostname, columns in bad.items():
            session.query(Instances).filter_by(hostname=hostname).update(columns)
        session.commit()
    fake_sched.db = db
    getattr(sched_main, "_REPORTED_UNUSABLE_INSTANCES", set()).clear()
    sched_main.HEALTHCHECK_EVENT.clear()
    sched_main.APPLYING_CHANGES.clear()
    sched_main.NEEDS_CONFIG_PASSES.clear()
    sched_main.NEEDS_CONFIG_PENDING.clear()
    monkeypatch.setattr(sched_main, "ApiCaller", lambda apis: SimpleNamespace(apis=apis, send_to_apis=lambda *a, **k: (True, {})))
    yield SimpleNamespace(sched=fake_sched, api=fake_api, main=sched_main, db=db, bad=bad)
    getattr(sched_main, "_REPORTED_UNUSABLE_INSTANCES", set()).clear()
    sched_main.HEALTHCHECK_EVENT.clear()


def hostnames(instances):
    return sorted(instance["hostname"] for instance in instances)


def test_the_stored_rows_really_are_unusable(rows):
    """Guards the fixture: without this the other tests could pass on rows that were never bad."""
    stored = {row["hostname"]: row for row in rows.db.get_instances()}

    for hostname in rows.bad:
        with pytest.raises(ValueError):
            rows.main._instance_endpoint(stored[hostname])
    assert rows.main._instance_endpoint(stored["bw-ok"]) == "http://bw-ok:5000"


def test_only_the_instances_a_client_can_be_built_from_are_returned(rows, caplog):
    with caplog.at_level(logging.ERROR):
        usable = rows.main.usable_instances()

    assert hostnames(usable) == ["bw-ok"]
    for hostname in rows.bad:
        assert any(hostname in record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR), hostname


def test_an_unusable_row_is_reported_once_not_on_every_call(rows, caplog):
    rows.main.usable_instances()
    caplog.clear()

    with caplog.at_level(logging.ERROR):
        rows.main.usable_instances()

    assert [record for record in caplog.records if record.levelno >= logging.ERROR] == []


def test_a_row_that_changes_is_reported_again(rows, caplog):
    rows.main.usable_instances()
    with rows.db._db_session() as session:
        session.query(Instances).filter_by(hostname="bw-70000").update({"port": 70001})
        session.commit()
    caplog.clear()

    with caplog.at_level(logging.ERROR):
        rows.main.usable_instances()

    assert [record.getMessage() for record in caplog.records if "bw-70000" in record.getMessage()]


def test_the_scheduler_keeps_serving_the_healthy_instances_when_it_builds_its_clients(rows):
    """The start (`main.py` ~1706) and the instance regeneration (~2446) both build `SCHEDULER.apis` from the rows."""
    apis = rows.main.build_instance_apis()

    assert [api.endpoint for api in apis] == ["http://bw-ok:5000/"]


def test_the_healthcheck_survives_an_unusable_row_and_still_checks_the_others(rows):
    rows.main.healthcheck_job()

    assert [api.endpoint for api in rows.sched.apis] == ["http://bw-ok:5000/"]
    assert {row["hostname"]: row["status"] for row in rows.db.get_instances()}["bw-ok"] == "up"


def test_a_push_survives_an_unusable_row_and_registers_the_healthy_instance(rows, tmp_path):
    archive = tmp_path / "confs.tgz"
    archive.write_bytes(b"x")
    rows.sched.responses = {"bw-ok": {"status": "success", "msg": "ok"}}

    rows.main.send_file_to_bunkerweb(archive, "/confs")

    assert [api.endpoint for api in rows.sched.apis] == ["http://bw-ok:5000/"]


def test_reload_confirmation_survives_an_unusable_row(rows, monkeypatch):
    seen = []
    monkeypatch.setattr(rows.main, "wait_for_reload", lambda apis, responses, timeout: seen.append([api.endpoint for api in apis]) or ({}, {}))
    responses = {name: {"status": "success", "confirmed": False} for name in ("bw-ok", "bw-70000", "bw-text")}

    assert rows.main.confirm_unconfirmed_reloads(responses, 10) == {}
    assert seen == [["http://bw-ok:5000/"]]


def test_a_usable_instance_is_left_alone(rows, caplog):
    for hostname in rows.bad:
        rows.db.delete_instance(hostname)

    with caplog.at_level(logging.ERROR):
        assert hostnames(rows.main.usable_instances()) == ["bw-ok"]

    assert [record for record in caplog.records if record.levelno >= logging.ERROR] == []


def test_an_ipv6_instance_is_still_usable(rows):
    rows.db.add_instance("2001:db8::1", 5000, "bwapi", "manual")

    assert "2001:db8::1" in hostnames(rows.main.usable_instances())


def statuses(db):
    return {row["hostname"]: row["status"] for row in db.get_instances()}


def mark_up(rows):
    for hostname in (*rows.bad, "bw-ok"):
        assert rows.db.update_instance(hostname, "up") == ""


def test_an_unusable_row_is_marked_down_so_the_ui_and_the_api_stop_showing_it_up(rows):
    mark_up(rows)

    rows.main.usable_instances()

    assert statuses(rows.db) == {"bw-ok": "up", **{hostname: "down" for hostname in rows.bad}}


def test_the_healthcheck_marks_an_unusable_row_down(rows):
    mark_up(rows)

    rows.main.healthcheck_job()

    assert {hostname: status for hostname, status in statuses(rows.db).items() if hostname in rows.bad} == {hostname: "down" for hostname in rows.bad}


def test_a_row_that_is_already_down_is_not_written_again(rows, monkeypatch):
    mark_up(rows)
    rows.main.usable_instances()
    calls = []
    real = rows.db.update_instance
    monkeypatch.setattr(rows.db, "update_instance", lambda hostname, status: calls.append((hostname, status)) or real(hostname, status))

    rows.main.usable_instances()

    assert [call for call in calls if call[0] in rows.bad] == []


def test_a_failed_status_update_is_logged_and_the_instance_is_still_skipped(rows, monkeypatch, caplog):
    mark_up(rows)
    monkeypatch.setattr(rows.db, "update_instance", lambda hostname, status: "The database is read-only, the changes will not be saved")

    with caplog.at_level(logging.ERROR):
        usable = rows.main.usable_instances()

    assert hostnames(usable) == ["bw-ok"]
    assert [record for record in caplog.records if "bw-70000" in record.getMessage() and "read-only" in record.getMessage()]


def test_the_error_is_repeated_at_each_configuration_regeneration(rows, caplog):
    rows.main.build_instance_apis()
    caplog.clear()

    with caplog.at_level(logging.ERROR):
        rows.main.build_instance_apis()

    for hostname in rows.bad:
        assert any(hostname in record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR), hostname
