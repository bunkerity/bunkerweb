"""A file the scheduler generated from a template, and no row claims any more, is a leftover. Every other unclaimed file is the operator's."""

from functools import partial
from types import SimpleNamespace

import pytest

from model import Global_values, Services_settings

from fixtures.seed import add_custom_config_row, add_global_value, add_service_setting, seed_minimal, session

DATA = 'SecAction "id:1,phase:1,pass"\n'


@pytest.fixture
def source(sched_main, sandbox, db, monkeypatch, sched_logger):
    seed_minimal(db)
    assert (
        db.create_template(
            "tpl",
            plugin_id=None,
            name="Template",
            settings={"USE_REVERSE_PROXY": "yes"},
            steps=[{"title": "t", "settings": ["USE_REVERSE_PROXY"], "configs": ["modsec-crs/anomaly_score.conf"]}],
            configs=[{"type": "modsec-crs", "name": "anomaly_score", "data": DATA}],
        )
        == ""
    )
    monkeypatch.setattr(sched_main, "SCHEDULER", SimpleNamespace(db=db, apis=[]))
    monkeypatch.setattr(sched_main, "LOGGER", sched_logger)
    monkeypatch.setattr(
        sched_main, "generate_custom_configs", partial(sched_main.generate_custom_configs, original_path=sandbox.CUSTOM_CONFIGS_PATH, send=False)
    )
    return sandbox.CUSTOM_CONFIGS_PATH


@pytest.fixture
def record(sandbox):
    return sandbox.root / "var" / "lib" / "bunkerweb" / "template_configs.json"


def put(source, relative, content=DATA):
    path = source / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode())
    return path


def generate(sched_main, service_id=None, data=DATA):
    """What a scheduler does while a template is in use."""
    config = {"type": "modsec_crs", "service_id": service_id, "name": "anomaly_score", "data": data.encode(), "method": "default", "template": "tpl"}
    sched_main.generate_custom_configs([config])


def rows(db):
    return [(c["service_id"], c["type"], c["name"], c["method"], c["data"]) for c in db.get_custom_configs()]


def manual_rows(db):
    return [row for row in rows(db) if row[3] == "manual"]


@pytest.mark.parametrize("service_id", [None, "app1.example.com", "removed.example.com"])
def test_leftover_generated_file_is_removed_not_imported(sched_main, source, db, service_id):
    generate(sched_main, service_id)
    [path] = source.rglob("*.conf")

    assert sched_main.check_configs_changes() is True

    assert rows(db) == []
    assert not path.exists()


@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_template_dropped_between_two_runs(sched_main, source, db, multisite):
    add_global_value(db, setting_id="MULTISITE", value=multisite)
    (
        add_global_value(db, setting_id="USE_TEMPLATE", value="tpl")
        if multisite == "no"
        else add_service_setting(db, service_id="app1.example.com", setting_id="USE_TEMPLATE", value="tpl")
    )
    sched_main.check_configs_changes()
    sched_main.check_configs_changes()
    [path] = source.rglob("*.conf")
    assert manual_rows(db) == []

    with session(db) as s:
        s.query(Global_values).filter_by(setting_id="USE_TEMPLATE").delete()
        s.query(Services_settings).filter_by(setting_id="USE_TEMPLATE").delete()
    sched_main.check_configs_changes()

    assert rows(db) == []
    assert not path.exists()


def test_reload_scan_reports_a_leftover_so_the_folder_is_regenerated(sched_main, source, db):
    generate(sched_main, "app1.example.com")

    assert sched_main.check_configs_changes(generate=False) is True
    assert rows(db) == []


def test_identical_copy_on_a_never_templated_service_is_imported(sched_main, source, db):
    path = put(source, "modsec-crs/app1.example.com/anomaly_score.conf")

    sched_main.check_configs_changes()

    assert rows(db) == [("app1.example.com", "modsec_crs", "anomaly_score", "manual", DATA.encode())]
    assert path.read_bytes() == DATA.encode()


def test_identical_copy_put_back_after_the_leftover_was_removed_is_imported(sched_main, source, db):
    generate(sched_main, "app1.example.com")
    sched_main.check_configs_changes()

    put(source, "modsec-crs/app1.example.com/anomaly_score.conf")
    sched_main.check_configs_changes()

    assert [row[:4] for row in rows(db)] == [("app1.example.com", "modsec_crs", "anomaly_score", "manual")]


@pytest.mark.parametrize(
    "relative, content",
    [
        ("modsec-crs/anomaly_score.conf", DATA + "# edited\n"),
        ("modsec-crs/anomaly_score.conf", DATA.replace("\n", "\r\n")),
        ("modsec-crs/mine.conf", DATA),
        ("modsec/anomaly_score.conf", DATA),
        ("modsec-crs/app1.example.com/anomaly_score.conf", DATA),
    ],
    ids=["edited", "other-bytes", "other-name", "other-type", "other-service"],
)
def test_operator_file_is_still_imported(sched_main, source, db, relative, content):
    generate(sched_main)
    (source / "modsec-crs/anomaly_score.conf").unlink()
    path = put(source, relative, content)

    assert sched_main.check_configs_changes() is True

    [(_, _, name, method, _)] = rows(db)
    assert (name, method) == (path.stem, "manual")
    assert path.exists()


@pytest.mark.parametrize("lost", [None, "{", "[]"], ids=["missing", "truncated", "wrong-shape"])
def test_without_a_usable_record_the_file_is_imported(sched_main, source, db, record, lost, monkeypatch):
    generate(sched_main, "app1.example.com")
    monkeypatch.setattr(sched_main, "WRITTEN_CONFIGS", {})  # a new process only has the record on disk
    record.unlink() if lost is None else record.write_text(lost)

    sched_main.check_configs_changes()

    assert [row[:4] for row in rows(db)] == [("app1.example.com", "modsec_crs", "anomaly_score", "manual")]


def test_leftover_of_an_older_template_content_is_removed(sched_main, source, db):
    generate(sched_main, "app1.example.com", data=DATA + "# as shipped before the upgrade\n")

    sched_main.check_configs_changes()

    assert rows(db) == []


def test_the_record_stays_out_of_the_folder_sent_to_instances(sched_main, source, record):
    generate(sched_main, "app1.example.com")

    assert record.is_file()
    assert sorted(p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file()) == ["modsec-crs/app1.example.com/anomaly_score.conf"]


def test_unwritable_record_does_not_stop_generation(sched_main, source, record):
    record.mkdir(parents=True)

    generate(sched_main)

    assert (source / "modsec-crs/anomaly_score.conf").read_bytes() == DATA.encode()


def test_leftover_does_not_cost_the_manual_rows_of_an_unmarked_empty_folder(sched_main, source, db):
    generate(sched_main, "app1.example.com")
    add_custom_config_row(db, name="only", data=b"# retained")

    assert sched_main.check_configs_changes() is False

    assert rows(db) == [(None, "http", "only", "manual", b"# retained")]
    assert not (source / "modsec-crs/app1.example.com/anomaly_score.conf").exists()
    assert (source / "http/only.conf").read_bytes() == b"# retained\n"


def test_stored_manual_copy_of_a_template_file_is_kept(sched_main, source, db):
    generate(sched_main)
    add_custom_config_row(db, type="modsec_crs", name="anomaly_score", data=DATA.encode())

    sched_main.check_configs_changes()

    assert rows(db) == [(None, "modsec_crs", "anomaly_score", "manual", DATA.encode())]
    assert (source / "modsec-crs/anomaly_score.conf").exists()
