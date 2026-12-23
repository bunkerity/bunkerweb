"""A stored API port that is not a port must never reach the instance rows, nor stop the scheduler.

The scheduler copies the global ``API_HTTP_PORT`` / ``API_SERVER_NAME`` into every instance row
(``src/scheduler/main.py``, the ``CONFIG_NEED_GENERATION`` branch), and autoconf copies an Ingress annotation
into the rows it owns. Neither value was checked: ``5000x`` went to the ORM as it was. On MariaDB the flush raised
``DataError`` (the scheduler exited), on SQLite the text was stored in the integer column and ``API.from_instance``
raised ``ValueError`` at the next start. ``70000`` fits the column on every engine and failed the same way.

Real ``Database`` (SQLite by default, the engine matrix with ``--db-engines``); nothing is faked.
"""

import logging

import pytest

from model import Instances  # type: ignore

BAD_PORTS = ["5000x", "70000", "0", "65536", "-1", "", " ", "5000.5", "٥٠٠٠x", "9" * 40, None]


@pytest.fixture
def db_init(db):
    db.initialize_db("1.7.0", "Docker")
    return db


@pytest.fixture
def errors(db_init):
    """The error records the database logger emits (its fixture logger is silent and does not propagate)."""
    records = []

    class Collector(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = Collector(level=logging.ERROR)
    logger = db_init.logger
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    yield records
    logger.removeHandler(handler)
    logger.setLevel(previous)


def scheduler_payload(db, **env):
    """The list `main.py` builds when the global API settings change: every row, the new value on each of them."""
    return [
        {
            "hostname": row["hostname"],
            "name": row["name"],
            "env": {"API_HTTP_PORT": "5000", "API_SERVER_NAME": "bwapi", **env},
            "type": row["type"],
            "status": row["status"],
            "method": row["method"],
            "last_seen": row["last_seen"],
        }
        for row in db.get_instances()
    ]


def entry(hostname, *, method="autoconf", **env):
    return {"hostname": hostname, "name": hostname, "env": env, "method": method}


def messages(records):
    return [record.getMessage() for record in records]


class TestUpdateInstancesKeepsRowsUsable:
    @pytest.mark.parametrize("existing", ["new", "pinned", "legacy"])
    def test_pinning_never_dials_plain_http(self, db_init, errors, existing):
        if existing != "new":
            assert (
                db_init.add_instance("bw-pin", 5000, "bwapi", "manual", listen_https=existing == "pinned", tls_mode="pinned", tls_fingerprint="ab" * 32) == ""
            )
        spec = entry("bw-pin", method="manual", API_LISTEN_HTTPS="no") | {"tls_mode": "pinned", "tls_fingerprint": "ab" * 32}
        assert db_init.update_instances([spec, entry("bw-ok", method="manual", API_HTTP_PORT="8080")], "manual") == ""
        assert db_init.get_instance("bw-ok")["port"] == 8080
        row = db_init.get_instance("bw-pin")
        assert row["tls_mode"] == "pinned" and row["listen_https"]
        assert row["tls_fingerprint"] == "ab" * 32
        assert len(errors) == 1
        assert all(term in messages(errors)[0] for term in ("bw-pin", "BUNKERWEB_INSTANCE_TLS_MODE", "API_LISTEN_HTTPS"))

    def test_a_reconcile_that_omits_the_mode_cannot_disable_https_under_a_pin(self, db_init, errors):
        assert db_init.add_instance("bw-pin", 5000, "bwapi", "autoconf", listen_https=True, tls_mode="pinned", tls_fingerprint="ab" * 32) == ""
        assert db_init.update_instances([entry("bw-pin", API_HTTP_PORT="8080")], "autoconf") == ""
        row = db_init.get_instance("bw-pin")
        assert row["listen_https"] and row["tls_mode"] == "pinned" and row["port"] == 8080
        assert len(errors) == 1

    @pytest.mark.parametrize("bad", BAD_PORTS)
    def test_a_new_instance_gets_the_default_port_and_the_others_are_updated(self, db_init, errors, bad):
        err = db_init.update_instances([entry("bw-bad", API_HTTP_PORT=bad), entry("bw-ok", API_HTTP_PORT="8080")], "autoconf")

        assert err == ""
        assert db_init.get_instance("bw-bad")["port"] == 5000
        assert db_init.get_instance("bw-ok")["port"] == 8080
        logged = [m for m in messages(errors) if "API_HTTP_PORT" in m]
        assert len(logged) == 1 and "bw-bad" in logged[0] and "bw-ok" not in logged[0]

    @pytest.mark.parametrize("bad", BAD_PORTS)
    def test_an_existing_instance_keeps_the_port_it_was_reached_on(self, db_init, errors, bad):
        db_init.add_instance("bw-1", 6000, "bwapi", "autoconf", https_port=6443)

        assert db_init.update_instances([entry("bw-1", API_HTTP_PORT=bad, API_HTTPS_PORT=bad)], "autoconf") == ""

        row = db_init.get_instance("bw-1")
        assert (row["port"], row["https_port"]) == (6000, 6443)
        logged = " ".join(messages(errors))
        assert "API_HTTP_PORT" in logged and "API_HTTPS_PORT" in logged and "bw-1" in logged

    def test_a_row_stored_invalid_by_an_older_release_falls_back_to_the_default(self, db_init, errors):
        db_init.add_instance("bw-1", 5000, "bwapi", "autoconf")
        with db_init._db_session() as session:
            session.query(Instances).filter_by(hostname="bw-1").update({"port": 70000, "https_port": 0})
            session.commit()

        assert db_init.update_instances([entry("bw-1", API_HTTP_PORT="5000x", API_HTTPS_PORT="x")], "autoconf") == ""

        row = db_init.get_instance("bw-1")
        assert (row["port"], row["https_port"]) == (5000, 5443)

    def test_valid_ports_are_stored_as_integers(self, db_init, errors):
        db_init.update_instances(
            [entry("bw-1", API_HTTP_PORT="8080", API_HTTPS_PORT=8443), entry("bw-2", API_HTTP_PORT="65535", API_HTTPS_PORT="1")], "autoconf"
        )

        assert [(r["port"], r["https_port"]) for r in map(db_init.get_instance, ("bw-1", "bw-2"))] == [(8080, 8443), (65535, 1)]
        assert errors == []

    def test_no_port_in_the_environment_means_the_defaults_without_a_log(self, db_init, errors):
        db_init.update_instances([entry("bw-1")], "autoconf")

        row = db_init.get_instance("bw-1")
        assert (row["port"], row["https_port"], row["server_name"]) == (5000, 5443, "bwapi")
        assert errors == []

    @pytest.mark.parametrize("bad", ["x" * 300, 5, None])
    def test_an_unusable_server_name_keeps_the_previous_one_or_the_default(self, db_init, errors, bad):
        db_init.add_instance("bw-old", 5000, "kept.example", "autoconf")

        assert db_init.update_instances([entry("bw-old", API_SERVER_NAME=bad), entry("bw-new", API_SERVER_NAME=bad)], "autoconf") == ""

        assert db_init.get_instance("bw-old")["server_name"] == "kept.example"
        assert db_init.get_instance("bw-new")["server_name"] == "bwapi"
        assert any("API_SERVER_NAME" in m and "bw-old" in m for m in messages(errors))

    def test_an_overlong_instance_name_does_not_reach_the_orm(self, db_init, errors):
        assert db_init.update_instances([{"hostname": "bw-1", "name": "n" * 400, "env": {}, "method": "autoconf"}], "autoconf") == ""

        assert db_init.get_instance("bw-1")["name"] == "manual instance"
        assert any("bw-1" in m for m in messages(errors))


class TestTheSchedulerCopyOfTheGlobalSetting:
    """`PATCH /global_settings {"API_HTTP_PORT": "5000x"}` then the scheduler's own `update_instances` call."""

    @pytest.mark.parametrize("bad", ["5000x", "70000"])
    def test_every_row_survives_whatever_its_method(self, db_init, errors, bad):
        db_init.add_instance("bw-manual", 5001, "bwapi", "manual")
        db_init.update_instances([entry("bw-auto", API_HTTP_PORT="5002")], "autoconf")
        db_init.update_instances([entry("bw-sched", method="scheduler", API_HTTP_PORT="5003")], "scheduler")

        err = db_init.update_instances(scheduler_payload(db_init, API_HTTP_PORT=bad), method="scheduler")

        assert err == ""
        ports = {row["hostname"]: row["port"] for row in db_init.get_instances()}
        assert ports == {"bw-manual": 5001, "bw-auto": 5002, "bw-sched": 5003}
        assert {row["method"] for row in db_init.get_instances()} == {"manual", "autoconf", "scheduler"}
        assert len([m for m in messages(errors) if "API_HTTP_PORT" in m]) == 3


class TestInstanceHelpersRefuseWhatTheyCannotStore:
    @pytest.mark.parametrize("bad", ["5000x", 70000, 0, -5, True, 12.5, None])
    def test_add_instance_refuses_a_bad_port_and_stores_nothing(self, db_init, bad):
        err = db_init.add_instance("bw-1", bad, "bwapi", "manual")

        assert "port" in err.lower()
        assert db_init.get_instance("bw-1") == {}

    @pytest.mark.parametrize("bad", ["x", 65536, 0])
    def test_add_instance_refuses_a_bad_https_port(self, db_init, bad):
        assert "port" in db_init.add_instance("bw-1", 5000, "bwapi", "manual", https_port=bad).lower()
        assert db_init.get_instance("bw-1") == {}

    def test_add_instance_stores_a_numeric_string_as_an_integer(self, db_init):
        assert db_init.add_instance("bw-1", "8080", "bwapi", "manual", https_port="8443") == ""

        assert (db_init.get_instance("bw-1")["port"], db_init.get_instance("bw-1")["https_port"]) == (8080, 8443)

    @pytest.mark.parametrize("field", ["port", "https_port"])
    @pytest.mark.parametrize("bad", ["5000x", 70000, 0])
    def test_update_instance_fields_refuses_a_bad_port_and_changes_nothing(self, db_init, field, bad):
        db_init.add_instance("bw-1", 5000, "bwapi", "manual")
        before = db_init.get_instance("bw-1")

        err = db_init.update_instance_fields("bw-1", name="renamed", **{field: bad})

        assert "port" in err.lower()
        assert db_init.get_instance("bw-1") == before

    def test_update_instance_fields_still_updates_valid_ports(self, db_init):
        db_init.add_instance("bw-1", 5000, "bwapi", "manual")

        assert db_init.update_instance_fields("bw-1", port=8080, https_port=8443) == ""
        assert (db_init.get_instance("bw-1")["port"], db_init.get_instance("bw-1")["https_port"]) == (8080, 8443)


def test_the_port_parser_agrees_with_the_client_builder():
    """`API.build_endpoint` is what the scheduler runs on a row: a port the parser accepts must build, one it refuses must not."""
    from API import API  # type: ignore
    from db_methods.instances import _is_instance_port  # type: ignore
    from ports import parse_port  # type: ignore

    # `parse_port` also reads 0 (a listener's "any port"); `_is_instance_port` is what the instance rows go through.
    for value in (1, 80, "5000", "65535", " 8080 ", 65536, 0, "x", "", "5000x", 12.5, True):
        port = parse_port(value)
        try:
            API.build_endpoint("bw", port=value, listen_https=False)
            builds = True
        except (ValueError, TypeError):
            builds = False
        # bool and float are refused by the parser on purpose: the column holds integers only.
        if isinstance(value, (bool, float)):
            assert port is None
        else:
            assert _is_instance_port(value) == builds, value
