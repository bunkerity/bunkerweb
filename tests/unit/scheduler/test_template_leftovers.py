"""Only a file BunkerWeb wrote from a template is dropped once no row claims it (1.6 parity).

The projection manifest says which files were written from the database. Content proves nothing: an operator may put a
byte-identical copy of a shipped template file there, and that file is theirs.
"""

from unittest.mock import Mock

import pytest

import custom_configs_drift  # type: ignore

from fixtures.seed import add_custom_config_row, add_global_value, add_service_setting, session
from model import Services_settings  # type: ignore
from test_manual_config_marker import scan  # noqa: F401
from test_scheduler_env_and_config_rescan import scheduler_main  # noqa: F401

DATA = 'SecAction "id:1,phase:1,pass"\n'
APP = "app1.example.com"


@pytest.fixture
def source(scan, db):  # noqa: F811
    assert (
        db.create_template(
            "tpl",
            name="Template",
            settings={"USE_REVERSE_PROXY": "yes"},
            steps=[{"title": "t", "settings": ["USE_REVERSE_PROXY"], "configs": ["modsec-crs/anomaly_score.conf"]}],
            configs=[{"type": "modsec-crs", "name": "anomaly_score", "data": DATA}],
        )
        == ""
    )
    scan.__globals__["LOGGER"] = Mock()
    return scan


def put(source, relative, content=DATA):
    path = source.root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode())
    return path


def rows(db):
    return [(c["service_id"], c["type"], c["name"], c["method"], c["data"]) for c in db.get_custom_configs()]


@pytest.mark.parametrize("folder", ["modsec-crs", "modsec-crs/app1.example.com"])
def test_a_copy_of_a_template_file_put_there_by_hand_is_imported(source, db, folder):
    """Nothing says BunkerWeb wrote it, so it is the operator's: the same bytes as a shipped template file change nothing."""
    path = put(source, f"{folder}/anomaly_score.conf")

    source()

    [(_, _, name, method, _)] = rows(db)
    assert (name, method) == ("anomaly_score", "manual")
    assert path.exists()


def generate_for_the_template_user(source, db):
    """A service takes the template and the folder is written from the database, then it leaves the template."""
    add_global_value(db, setting_id="MULTISITE", value="yes")
    add_service_setting(db, service_id=APP, setting_id="USE_TEMPLATE", value="tpl")
    source.__globals__["generate_custom_configs"](db.get_custom_configs())
    path = source.root / f"modsec-crs/{APP}/anomaly_score.conf"
    assert path.read_bytes() == DATA.encode()
    with session(db) as s:
        s.query(Services_settings).filter_by(service_id=APP, setting_id="USE_TEMPLATE").delete()
    return path


def test_a_file_written_from_a_template_is_not_imported_once_the_service_leaves_it(source, db):
    path = generate_for_the_template_user(source, db)

    assert source() is True

    assert rows(db) == []
    assert not path.exists()


def test_an_edited_leftover_is_imported(source, db):
    path = generate_for_the_template_user(source, db)
    path.write_bytes((DATA + "# mine\n").encode())

    source()

    [(_, _, name, method, _)] = rows(db)
    assert (name, method) == ("anomaly_score", "manual")


def test_without_the_record_a_leftover_is_imported_not_deleted(source, db):
    """An upgrade from 1.6 or a lost record: the file may be the operator's."""
    path = generate_for_the_template_user(source, db)
    custom_configs_drift.PROJECTION_STATE_PATH.unlink()

    source()

    assert [row[3] for row in rows(db)] == ["manual"]
    assert path.exists()


@pytest.mark.parametrize(
    "relative, content",
    [
        ("modsec-crs/anomaly_score.conf", DATA + "# edited\n"),
        ("modsec-crs/anomaly_score.conf", DATA.replace("\n", "\r\n")),
        ("modsec-crs/mine.conf", DATA),
        ("modsec/anomaly_score.conf", DATA),
    ],
    ids=["edited", "other-bytes", "other-name", "other-type"],
)
def test_operator_file_is_still_imported(source, db, relative, content):
    path = put(source, relative, content)

    assert source() is True

    [(_, _, name, method, _)] = rows(db)
    assert (name, method) == (path.stem, "manual")
    assert path.exists()


def test_stored_manual_copy_of_a_template_file_is_kept(source, db):
    add_custom_config_row(db, type="modsec_crs", name="anomaly_score", data=DATA.encode())
    path = put(source, "modsec-crs/anomaly_score.conf")

    source()

    assert rows(db) == [(None, "modsec_crs", "anomaly_score", "manual", DATA.encode())]
    assert path.exists()
