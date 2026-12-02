"""An instance row is refused before the write when a column could not be stored or dialled.

`bw_instances.name` and `server_name` are `String(256)`: MariaDB and PostgreSQL refuse a longer value at the commit with a
driver error, so the caller got an unreadable failure. A port outside 1..65535 was stored as it came and made
`API.from_instance` raise on every instance round of the scheduler.
"""

import pytest

pytestmark = pytest.mark.multiengine

LONGEST = "n" * 256
TOO_LONG = "n" * 257


@pytest.fixture
def db_init(db):
    db.initialize_db("1.7.0", "Docker")
    return db


class TestAddInstance:
    def test_a_name_and_a_server_name_of_256_characters_are_stored(self, db_init):
        assert db_init.add_instance("bw-1", 5000, LONGEST, "manual", name=LONGEST) == ""

        stored = db_init.get_instance("bw-1")
        assert (stored["name"], stored["server_name"]) == (LONGEST, LONGEST)

    @pytest.mark.parametrize("column", ["name", "server_name"])
    def test_a_text_over_256_characters_is_refused_and_nothing_is_stored(self, db_init, column):
        kwargs = {"name": "ok", "server_name": "bwapi"}
        kwargs[column] = TOO_LONG

        error = db_init.add_instance("bw-1", 5000, kwargs.pop("server_name"), "manual", **kwargs)

        assert column in error and "256" in error
        assert not db_init.get_instance("bw-1")

    @pytest.mark.parametrize("port", [0, 65536, 70000, -1, "0", "00", "abc"])
    def test_a_port_outside_1_65535_is_refused(self, db_init, port):
        error = db_init.add_instance("bw-1", port, "bwapi", "manual")

        assert "port" in error
        assert not db_init.get_instance("bw-1")

    @pytest.mark.parametrize("port", [0, 65536, 70000])
    def test_an_https_port_outside_1_65535_is_refused(self, db_init, port):
        error = db_init.add_instance("bw-1", 5000, "bwapi", "manual", listen_https=True, https_port=port)

        assert "https port" in error
        assert not db_init.get_instance("bw-1")

    @pytest.mark.parametrize("port", [1, 5000, 65535, "8080"])
    def test_a_port_in_range_is_stored(self, db_init, port):
        assert db_init.add_instance("bw-1", port, "bwapi", "manual") == ""


class TestUpdateInstanceFields:
    @pytest.mark.parametrize("column", ["name", "server_name"])
    def test_a_text_over_256_characters_is_refused_and_the_row_is_kept(self, db_init, column):
        db_init.add_instance("bw-1", 5000, "bwapi", "manual", name="before")

        error = db_init.update_instance_fields("bw-1", **{column: TOO_LONG})

        assert column in error and "256" in error
        stored = db_init.get_instance("bw-1")
        assert (stored["name"], stored["server_name"]) == ("before", "bwapi")

    def test_a_text_of_256_characters_is_stored(self, db_init):
        db_init.add_instance("bw-1", 5000, "bwapi", "manual")

        assert db_init.update_instance_fields("bw-1", name=LONGEST, server_name=LONGEST) == ""

        stored = db_init.get_instance("bw-1")
        assert (stored["name"], stored["server_name"]) == (LONGEST, LONGEST)
