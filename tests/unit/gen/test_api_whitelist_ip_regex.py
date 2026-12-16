"""API_WHITELIST_IP rejects an entry repeated whole, never one that only looks like an earlier entry (BW-2852).

The duplicate check used `\\D` and `[^\\d/]` as entry boundaries. That fits decimal IPv4, but the hex letters
of an IPv6 address count as boundaries too, so `::1 abc::1` and `::1 ::1f` were refused as duplicates.
The regex is read from settings.json, never copied, and run the way the server does (`re.search`).
"""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
REGEX = json.loads((ROOT / "src" / "common" / "settings.json").read_text(encoding="utf-8"))["API_WHITELIST_IP"]["regex"]

VALID = [
    "127.0.0.0/8",  # the default
    "",
    "1.2.3.4 1.2.3.4/32",  # same IP, different CIDR
    "2001:db8::1 2001:db8::1/128",
    "10.0.0.1 10.0.0.10",
    "1.2.3.4 11.2.3.4",
    "::1 abc::1",
    "::1 ::1f",
    "abc::1 ::1",
    "::1 fe80::1",
    "1.2.3.4 ",  # trailing space, unchanged
]
INVALID = [
    "1.2.3.4 1.2.3.4",
    "1.2.3.4/32 1.2.3.4/32",
    "::1 ::1",
    "fe80::1 fe80::1",
    "abc::1 abc::1",
    "1.2.3.4  1.2.3.4",
    " 1.2.3.4",
]


@pytest.mark.parametrize("value", VALID)
def test_a_list_without_a_repeated_entry_is_accepted(value):
    assert re.search(REGEX, value) is not None


@pytest.mark.parametrize("value", INVALID)
def test_a_repeated_entry_or_a_leading_space_is_refused(value):
    assert re.search(REGEX, value) is None
