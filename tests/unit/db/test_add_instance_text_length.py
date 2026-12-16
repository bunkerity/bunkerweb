"""`add_instance` refuses a name or a server name the String(256) columns cannot hold, as it refuses a bad port.

On PostgreSQL, MariaDB and MySQL the insert raised `DataError` (value too long) out of the flush, so the caller got an
exception instead of an error string. SQLite does not enforce the column length: the old code stored the long value.

Real ``Database`` (SQLite by default, the engine matrix with ``--db-engines``); nothing is faked.
"""

import pytest

from model import Instances  # type: ignore

LIMIT = 256


@pytest.fixture
def db_init(db):
    db.initialize_db("1.7.0", "Docker")
    return db


def stored(db):
    return {row["hostname"]: row for row in db.get_instances()}


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_a_text_over_the_column_length_is_refused_and_nothing_is_stored(db_init, column):
    kwargs = {"name": "bw", "server_name": "bwapi", column: "x" * (LIMIT + 1)}

    err = db_init.add_instance("bw-long", 5000, kwargs["server_name"], "manual", name=kwargs["name"])

    assert err and "bw-long" in err and column in err
    assert stored(db_init) == {}


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_a_text_of_exactly_the_column_length_is_stored(db_init, column):
    kwargs = {"name": "bw", "server_name": "bwapi", column: "x" * LIMIT}

    assert db_init.add_instance("bw-edge", 5000, kwargs["server_name"], "manual", name=kwargs["name"]) == ""

    row = stored(db_init)["bw-edge"]
    assert row[column] == "x" * LIMIT


def test_a_refused_instance_leaves_the_others_alone(db_init):
    assert db_init.add_instance("bw-ok", 5000, "bwapi", "manual") == ""

    assert db_init.add_instance("bw-long", 5000, "x" * (LIMIT + 1), "manual")

    assert sorted(stored(db_init)) == ["bw-ok"]
    with db_init._db_session() as session:
        assert session.query(Instances).filter_by(hostname="bw-long").first() is None


def test_the_longest_valid_hostname_fits_its_column(db_init):
    """The hostname column is String(256) too; `is_valid_host` caps a host at 253 characters, a trailing dot makes 254."""
    host = ".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 61]) + "."

    assert len(host) == 254
    assert db_init.add_instance(host, 5000, "bwapi", "manual") == ""
    assert host in stored(db_init)


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_an_update_to_a_text_over_the_column_length_is_refused_and_keeps_the_row(db_init, column):
    assert db_init.add_instance("bw-ok", 5000, "bwapi", "manual", name="bw") == ""
    before = stored(db_init)["bw-ok"][column]

    err = db_init.update_instance_fields("bw-ok", **{column: "x" * (LIMIT + 1)})

    assert err and "bw-ok" in err and column in err
    assert "x" * 10 not in err
    assert stored(db_init)["bw-ok"][column] == before


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_an_update_to_a_text_of_exactly_the_column_length_is_stored(db_init, column):
    assert db_init.add_instance("bw-ok", 5000, "bwapi", "manual") == ""

    assert db_init.update_instance_fields("bw-ok", **{column: "x" * LIMIT}) == ""

    assert stored(db_init)["bw-ok"][column] == "x" * LIMIT
