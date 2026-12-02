"""DNS_RESOLVERS refuses an entry repeated whole, never one that only contains an earlier entry.

The duplicate check looked for the earlier entry as a substring of the rest of the value, so
`10.0.0.1 10.0.0.10` and `::1 ::10` were refused while `10.0.0.10 10.0.0.1` passed, and a real
repeat after a wider gap (`z   a a`) slipped through. The regex is read from settings.json, never
copied, and run the way the server does (`re.search`).
"""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
REGEX = json.loads((ROOT / "src" / "common" / "settings.json").read_text(encoding="utf-8"))["DNS_RESOLVERS"]["regex"]

VALID = [
    "10.0.0.1 10.0.0.10",
    "10.0.0.1 110.0.0.1",
    "1.1.1.1 1.0.0.1 1.1.1.10",
    "::1 ::10",
    "a.b a.b.c",
    "10.0.0.10 10.0.0.1",
    "127.0.0.11",  # the default
    "",
    "86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1",
    "1.1.1.1  1.0.0.1",
    "x xx xxx",
]
INVALID = [
    "1.1.1.1 1.1.1.1",
    "1.1.1.1  1.0.0.1  1.1.1.1",
    "fe80::1 fe80::1",
    "x xx x",
    " 1.1.1.1",
    "1.1.1.1 ",
    "a b c a",
    "z   a a",  # the repeated entry sits after a wider gap than its first occurrence
]


@pytest.mark.parametrize("value", VALID)
def test_a_list_without_a_repeated_entry_is_accepted(value):
    assert re.search(REGEX, value) is not None


@pytest.mark.parametrize("value", INVALID)
def test_a_repeated_entry_or_a_stray_space_is_refused(value):
    assert re.search(REGEX, value) is None
