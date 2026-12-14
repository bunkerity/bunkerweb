"""`record_reload_outcome`: the scheduler's own entry, and the stored map fitting its TEXT column.

`(scheduler)` carries the retry state that has no single owner; a fleet round never prunes it, only an explicit `None` ends it.
The whole map is kept under 65,000 bytes (MySQL and MariaDB TEXT is 65,535 bytes), however many instances refuse.

Runs against every selected engine via the ``db`` fixture.
"""

import pytest

from reload_outcome import OMITTED_HOST, RELOAD_MESSAGE_LIMIT, SCHEDULER_HOST, cap_reload_message, parse_failover_message

REFUSED_A = 'nginx: [emerg] unknown directive "bogus" in /etc/nginx/a.conf:3\nnginx: configuration file test failed'


@pytest.fixture
def mdb(db):
    db.initialize_db("1.7.0", "Docker")
    return db


def _state(db):
    md = db.get_metadata()
    return md["failover"], parse_failover_message(md["failover_message"]) if md["failover_message"] else {}


class TestSchedulerEntry:
    """`(scheduler)` carries the retry state that has no single owner; only an explicit `None` ends it."""

    @pytest.fixture
    def fleet(self, mdb):
        for name in ("bw-1", "bw-2"):
            assert mdb.add_instance(name, 5000, "bwapi", "manual") == ""
        return mdb

    def test_the_scheduler_entry_survives_a_fleet_round_where_every_instance_accepted(self, fleet):
        fleet.record_reload_outcome({SCHEDULER_HOST: "retrying in 5s"})
        fleet.record_reload_outcome({"bw-1": None, "bw-2": None}, fleet=True)
        assert _state(fleet) == (True, {SCHEDULER_HOST: "retrying in 5s"})

    def test_the_scheduler_entry_is_cleared_only_by_an_explicit_none(self, fleet):
        fleet.record_reload_outcome({SCHEDULER_HOST: "retrying in 5s", "bw-1": REFUSED_A})
        fleet.record_reload_outcome({"bw-1": None})
        assert _state(fleet) == (True, {SCHEDULER_HOST: "retrying in 5s"})
        fleet.record_reload_outcome({SCHEDULER_HOST: None}, fleet=True)
        md = fleet.get_metadata()
        assert md["failover"] is False and md["failover_message"] == ""

    def test_a_multi_line_scheduler_entry_round_trips(self, fleet):
        message = "The configuration could not be confirmed.\nbw-2:5000 - busy\nbw-1:5000 - couldn't get message"
        fleet.record_reload_outcome({SCHEDULER_HOST: message})
        assert _state(fleet) == (True, {SCHEDULER_HOST: message})

    def test_the_method_does_not_cap_message_length(self, fleet):
        """The 8 KiB cap is the caller's job (the scheduler)."""
        message = "x" * 20000
        assert fleet.record_reload_outcome({"bw-1": message}) == ""
        assert _state(fleet) == (True, {"bw-1": message})


class TestStoredSizeFitsTheColumn:
    """`failover_message` is a TEXT: 65,535 bytes on MySQL/MariaDB, which reject a longer value in strict mode."""

    @pytest.mark.parametrize("char", ["x", "é", "字", "😀"], ids=["ascii", "2-byte", "3-byte", "4-byte"])
    def test_eight_hosts_with_a_maximum_message_each_are_stored(self, mdb, char):
        messages = {f"bw-{n}": cap_reload_message(char * RELOAD_MESSAGE_LIMIT) for n in range(8)}
        assert mdb.record_reload_outcome(messages) == ""
        md = mdb.get_metadata()
        assert md["failover"] is True
        assert len(md["failover_message"].encode()) <= 65535
        stored = parse_failover_message(md["failover_message"])
        assert sorted(stored) == sorted(messages) and all(message.startswith(char * 100) for message in stored.values())

    def test_the_bounded_state_keeps_working_across_rounds(self, mdb):
        messages = {f"bw-{n}": "x" * RELOAD_MESSAGE_LIMIT for n in range(8)}
        assert mdb.record_reload_outcome(messages) == ""
        assert mdb.record_reload_outcome({"bw-0": None}) == ""
        assert mdb.record_reload_outcome({"bw-9": REFUSED_A}) == ""
        stored = parse_failover_message(mdb.get_metadata()["failover_message"])
        assert sorted(stored) == [f"bw-{n}" for n in (1, 2, 3, 4, 5, 6, 7, 9)]
        assert stored["bw-9"] == REFUSED_A

    def test_a_thousand_long_hostnames_with_short_messages_are_stored(self, mdb):
        messages = {f"h{n:05d}" + "a" * 52: "x" * 100 for n in range(1000)}
        assert mdb.record_reload_outcome(messages) == ""
        md = mdb.get_metadata()
        assert md["failover"] is True and len(md["failover_message"].encode()) <= 65535
        assert sorted(parse_failover_message(md["failover_message"])) == sorted(messages)

    def test_a_fleet_whose_hostnames_alone_overflow_is_stored_with_a_count_and_survives_the_next_round(self, mdb):
        messages = {f"h{n:05d}" + "a" * 52: "x" * 100 for n in range(2000)}
        assert mdb.record_reload_outcome(messages) == ""
        md = mdb.get_metadata()
        assert md["failover"] is True and len(md["failover_message"].encode()) <= 65535
        stored = parse_failover_message(md["failover_message"])
        left_out = stored.pop(OMITTED_HOST)
        assert left_out == f"{2000 - len(stored)} more instance(s) not listed"
        # A later round rebuilds the count and never carries the old line as an instance.
        first = sorted(stored)[0]
        assert mdb.record_reload_outcome({first: None}) == ""
        md = mdb.get_metadata()
        again = parse_failover_message(md["failover_message"])
        assert len(md["failover_message"].encode()) <= 65535 and first not in again
        assert sum(host != OMITTED_HOST for host in again) >= len(stored) - 1
        assert list(again).count(OMITTED_HOST) <= 1
