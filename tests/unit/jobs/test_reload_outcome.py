"""reload_outcome: how the failover banner text is stored and parsed.

The stored `failover_message` is a per-host map rendered so that it parses back without guessing: a block starts
at a non-indented `"<host> - <first line>"` line and every continuation line is indented by two spaces. Whatever
does not parse cleanly (rows written by the old scheduler, which joined multi-line NGINX output unindented) is kept
as one opaque `(earlier)` entry. `(scheduler)` is the pseudo-host of the retry state that has no single owner.
"""

import pytest

from reload_outcome import (
    FAILOVER_MESSAGE_LIMIT,
    LEGACY_HOST,
    OMITTED_HOST,
    PSEUDO_HOSTS,
    RELOAD_MESSAGE_LIMIT,
    SCHEDULER_HOST,
    cap_reload_message,
    normalize_host,
    parse_failover_message,
    render_failover_message,
)

MESSAGES = [
    "single line",
    "first\nsecond\nthird",
    "  already indented\n    deeper",
    "trailing newline\n",
    "blank\n\nline between",
    "mentions another host:\nbw-2 - not a block start\nbw-9 - neither",
    "bw-2 - looks like a block at the very start",
    "windows\r\nline endings",
]


class TestRoundTrip:
    @pytest.mark.parametrize("message", MESSAGES)
    def test_a_single_entry_round_trips(self, message):
        text = render_failover_message({"bw-1": message})
        assert parse_failover_message(text) == {"bw-1": message}

    def test_several_hosts_round_trip_in_a_stable_order(self):
        entries = {"bw-3": "c\nc2", "bw-1": "a", "bw-2": "bw-1 - b\nb2"}
        text = render_failover_message(entries)
        assert parse_failover_message(text) == entries
        assert render_failover_message(dict(reversed(entries.items()))) == text

    @pytest.mark.parametrize("gone", ["bw-1", "bw-2", "bw-3"])
    def test_removing_the_first_middle_or_last_host_leaves_the_others_intact(self, gone):
        entries = {"bw-1": "a\n  a2", "bw-2": "b\nbw-3 - fake", "bw-3": "c"}
        parsed = parse_failover_message(render_failover_message(entries))
        del parsed[gone]
        expected = {h: m for h, m in entries.items() if h != gone}
        assert parse_failover_message(render_failover_message(parsed)) == expected

    def test_empty_means_no_entry(self):
        assert render_failover_message({}) == ""
        assert parse_failover_message("") == {}
        assert parse_failover_message("  \n ") == {}

    def test_the_banner_reads_naturally_for_a_single_line_message(self):
        assert render_failover_message({"bw-1": "bad"}) == "bw-1 - bad"


class TestLegacyText:
    LEGACY = "bw-1 - nginx: [emerg] bad directive\nin /etc/nginx/a.conf:3\nbw-2 - nginx: [emerg] other\nin /etc/nginx/b.conf:7"

    def test_the_unindented_multi_line_text_of_the_old_format_does_not_parse(self):
        assert parse_failover_message(self.LEGACY) is None

    @pytest.mark.parametrize("text", ["free text", "  starts indented", "bw-1 - a\nbw-1 - duplicate host", "bw-1 - a\n\nblank line unindented"])
    def test_text_that_is_not_the_new_format_is_opaque(self, text):
        assert parse_failover_message(text) is None

    def test_the_old_single_line_per_host_format_is_the_new_format(self):
        assert parse_failover_message("bw-1 - a\nbw-2 - b") == {"bw-1": "a", "bw-2": "b"}

    def test_an_opaque_entry_round_trips_byte_for_byte(self):
        text = render_failover_message({LEGACY_HOST: self.LEGACY, "bw-3": "new"})
        assert parse_failover_message(text) == {LEGACY_HOST: self.LEGACY, "bw-3": "new"}


class TestPseudoHosts:
    def test_pseudo_hosts_cannot_be_instance_names(self):
        assert PSEUDO_HOSTS == (LEGACY_HOST, SCHEDULER_HOST, OMITTED_HOST)
        for host in PSEUDO_HOSTS:
            assert "(" in host and normalize_host(host) == host

    def test_the_scheduler_entry_with_notes_round_trips(self):
        entries = {SCHEDULER_HOST: "retrying in 5s\nbw-2:5000 - busy\nbw-3:5000 - couldn't get message", "bw-1": "x\ny"}
        assert parse_failover_message(render_failover_message(entries)) == entries


class TestNormalizeHost:
    @pytest.mark.parametrize("raw, expected", [("BW-1", "bw-1"), (" bw 1 ", "bw_1"), ("bad host\nname", "bad_host_name")])
    def test_normalize(self, raw, expected):
        assert normalize_host(raw) == expected


class TestCapReloadMessage:
    def test_a_short_message_is_untouched(self):
        assert cap_reload_message("nginx: [emerg] bad\nnginx: test failed") == "nginx: [emerg] bad\nnginx: test failed"

    def test_a_long_message_is_cut_with_a_marker_and_still_round_trips(self):
        capped = cap_reload_message("x" * (RELOAD_MESSAGE_LIMIT * 3))
        assert capped.startswith("x" * RELOAD_MESSAGE_LIMIT) and capped.endswith("... (truncated)")
        assert len(capped) < RELOAD_MESSAGE_LIMIT + 32
        assert parse_failover_message(render_failover_message({"bw-1": capped})) == {"bw-1": capped}


class TestFailoverMessageByteBound:
    """The whole map lives in one TEXT column (65,535 bytes on MySQL/MariaDB): the bound is in encoded bytes."""

    @staticmethod
    def _entries(char, hosts=8):
        return {f"bw-{n}": "nginx: [emerg] " + cap_reload_message(char * RELOAD_MESSAGE_LIMIT) for n in range(hosts)}

    @pytest.mark.parametrize("char", ["x", "é", "字", "😀"], ids=["ascii", "2-byte", "3-byte", "4-byte"])
    def test_the_rendered_map_fits_the_column_and_every_host_keeps_its_verdict(self, char):
        entries = self._entries(char)
        text = render_failover_message(entries)
        assert len(text.encode()) <= FAILOVER_MESSAGE_LIMIT <= 65535
        parsed = parse_failover_message(text)
        assert parsed is not None and sorted(parsed) == sorted(entries)
        for host, message in parsed.items():
            assert message.startswith("nginx: [emerg] ")
            assert message.endswith("(truncated)")

    def test_the_8_x_8192_ascii_case_overflowed_before_the_bound(self):
        entries = {f"bw-{n}": "x" * RELOAD_MESSAGE_LIMIT for n in range(8)}
        assert len("\n".join(f"{h} - {m}" for h, m in entries.items()).encode()) > 65535
        assert len(render_failover_message(entries).encode()) <= 65535

    def test_a_map_that_fits_is_rendered_untouched(self):
        entries = {"bw-1": "a\nb", "bw-2": "c" * 5000}
        assert parse_failover_message(render_failover_message(entries)) == entries

    def test_short_messages_are_not_taxed_for_a_long_one(self):
        entries = {"bw-1": "short\nsecond", "bw-2": "x" * 70000, "bw-3": "also short"}
        parsed = parse_failover_message(render_failover_message(entries))
        assert parsed["bw-1"] == "short\nsecond" and parsed["bw-3"] == "also short"
        assert parsed["bw-2"].endswith("(truncated)")

    def test_a_long_first_line_keeps_the_host_and_its_start(self):
        parsed = parse_failover_message(render_failover_message({f"bw-{n}": "y" * 70000 for n in range(3)}))
        assert sorted(parsed) == ["bw-0", "bw-1", "bw-2"] and all(m.startswith("yyyy") for m in parsed.values())

    def test_a_rendered_bounded_map_is_stable_when_rendered_again(self):
        text = render_failover_message(self._entries("字"))
        assert render_failover_message(parse_failover_message(text)) == text

    def test_a_cut_that_lands_after_a_line_break_still_parses(self):
        # Every cut position of a many-line message must leave text that parses back with both hosts.
        for lines in range(1, 40):
            entries = {"bw-1": "\n".join(["l" * 9] * lines), "bw-2": "z" * 80000}
            parsed = parse_failover_message(render_failover_message(entries, limit=200 + lines))
            assert parsed is not None and sorted(parsed) == ["bw-1", "bw-2"], lines


def _fleet(hosts, size, char="x"):
    """`hosts` valid 58-character hostnames, each with a `size`-byte message of `char`."""
    return {f"h{n:05d}" + "a" * 52: char * (size // len(char.encode())) for n in range(hosts)}


class TestFleetSizeByteBound:
    """The bound holds for any number of hosts: the `host - ` prefixes are reserved first, details get what is left."""

    def test_a_thousand_58_character_hosts_with_100_byte_messages_fit(self):
        entries = _fleet(1000, 100)
        text = render_failover_message(entries)
        assert len(text.encode()) <= FAILOVER_MESSAGE_LIMIT
        parsed = parse_failover_message(text)
        assert sorted(parsed) == sorted(entries)  # every prefix fits, so no host is left out
        assert all(message.startswith("xxx") for message in parsed.values())

    def test_a_marker_is_added_only_when_it_fits(self):
        # 1000 hosts leave 3 to 4 bytes each after the prefixes: a cut without marker. 500 hosts leave 69: a cut with marker.
        tight = parse_failover_message(render_failover_message(_fleet(1000, 100)))
        assert all(message in ("xxx", "xxxx") for message in tight.values())
        roomy = parse_failover_message(render_failover_message(_fleet(500, 100)))
        assert all(message.startswith("x") and message.endswith("\n... (truncated)") for message in roomy.values())

    def test_prefixes_alone_over_the_limit_leave_a_parseable_text_that_counts_the_omitted_hosts(self):
        entries = _fleet(2000, 100)
        text = render_failover_message(entries)
        assert len(text.encode()) <= FAILOVER_MESSAGE_LIMIT
        parsed = parse_failover_message(text)
        assert parsed is not None
        note = parsed.pop(OMITTED_HOST)
        assert sorted(entries)[: len(parsed)] == sorted(parsed)  # a deterministic prefix of the sorted hosts
        assert note == f"{2000 - len(parsed)} more instance(s) not listed"
        assert 0 < len(parsed) < 2000
        assert render_failover_message(entries) == text

    @pytest.mark.parametrize("char", ["x", "é", "字", "😀"], ids=["ascii", "2-byte", "3-byte", "4-byte"])
    def test_every_fleet_size_and_message_size_stays_bounded_and_parseable(self, char):
        for hosts in (1, 2, 7, 100, 500, 1000, 1070, 1100, 2000, 5000):
            for size in (0, 1, 30, 100, 1000, 8192):
                entries = _fleet(hosts, size, char)
                text = render_failover_message(entries)
                assert len(text.encode()) <= FAILOVER_MESSAGE_LIMIT, (hosts, size)
                parsed = parse_failover_message(text)
                assert parsed is not None, (hosts, size)
                left_out = parsed.pop(OMITTED_HOST, None)
                assert sorted(parsed) == sorted(entries)[: len(parsed)], (hosts, size)
                assert (left_out is None) == (len(parsed) == hosts), (hosts, size)
                if left_out is not None:
                    assert left_out == f"{hosts - len(parsed)} more instance(s) not listed", (hosts, size)

    def test_multi_line_messages_stay_bounded_and_parseable(self):
        for hosts in (3, 300, 900, 1500):
            entries = {host: "\n".join(["nginx: [emerg] bad"] * 20) for host in _fleet(hosts, 0)}
            text = render_failover_message(entries)
            assert len(text.encode()) <= FAILOVER_MESSAGE_LIMIT and parse_failover_message(text) is not None, hosts
