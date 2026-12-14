"""``LIMIT_CONN_MAX_*`` must accept only what NGINX accepts: an ASCII integer from 1 to 65535.

The value is rendered raw into ``limit_conn <zone> <value>;`` (``confs/server-http/limitconn.conf``), and
NGINX refuses ``0`` and anything above 65535, so a regex that took any ``\\d+`` passed validation and then
failed the whole reload. Leading zeros are fine for NGINX's integer parser, and a non-ASCII digit is not.
The server validates with ``re.search`` (Configurator, ``Database.is_valid_setting``, the UI).
"""

import json
import re
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "src" / "common" / "core" / "limit" / "plugin.json"
SETTINGS = json.loads(MANIFEST.read_text(encoding="utf-8"))["settings"]
NAMES = ("LIMIT_CONN_MAX_HTTP1", "LIMIT_CONN_MAX_HTTP2", "LIMIT_CONN_MAX_HTTP3", "LIMIT_CONN_MAX_STREAM")
DEFAULTS = {"LIMIT_CONN_MAX_HTTP1": "10", "LIMIT_CONN_MAX_HTTP2": "100", "LIMIT_CONN_MAX_HTTP3": "100", "LIMIT_CONN_MAX_STREAM": "10"}

VALID = [
    "1",
    "10",
    "100",
    "9999",
    "10000",
    "59999",
    "60000",
    "64999",
    "65000",
    "65499",
    "65500",
    "65529",
    "65530",
    "65535",
    "0001",
    "00065535",
    "0" * 100 + "1",
]
INVALID = [
    "0",
    "00",
    "65536",
    "65540",
    "99999",
    "100000",
    "9" * 100,
    "١",
    "١٠",
    "１",
    "１００",
    "1١",
    "",
    "-1",
    "+1",
    "1.0",
    " 1",
    "1 ",
    "1;",
    "1x",
    "0x10",
    "1e3",
]


def _accepts(name: str, value: str) -> bool:
    return re.search(SETTINGS[name]["regex"], value) is not None


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("value", VALID)
def test_a_value_nginx_accepts_validates(name, value):
    assert _accepts(name, value), (name, value)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("value", INVALID)
def test_a_value_nginx_refuses_does_not_validate(name, value):
    assert not _accepts(name, value), (name, value)


def test_the_whole_range_matches_the_integer_check():
    """Every value from 0 to 70000 gets the verdict of ``1 <= n <= 65535`` (also with a leading zero)."""
    regex = re.compile(SETTINGS["LIMIT_CONN_MAX_HTTP1"]["regex"])
    wrong = [n for n in range(0, 70001) if bool(regex.search(str(n))) != (1 <= n <= 65535)]
    wrong += [n for n in range(0, 70001, 7) if bool(regex.search(f"00{n}")) != (1 <= n <= 65535)]
    assert wrong == []


def test_the_four_settings_share_one_regex():
    assert len({SETTINGS[name]["regex"] for name in NAMES}) == 1


@pytest.mark.parametrize("tail", ["x", "1", "9", "\x00", "٠"])
def test_a_long_near_miss_is_rejected_in_linear_time(tail):
    regex = re.compile(SETTINGS["LIMIT_CONN_MAX_HTTP1"]["regex"])
    values = ["9" * 200_000 + tail, "6" * 200_000 + tail]
    if tail not in "19":  # a run of zeros then 1 or 9 is a valid, long-winded 1 or 9
        values.append("0" * 200_000 + tail)
    for value in values:
        started = time.perf_counter()
        assert regex.search(value) is None
        assert time.perf_counter() - started < 1.0


def test_the_defaults_are_unchanged_and_valid():
    assert {name: SETTINGS[name]["default"] for name in NAMES} == DEFAULTS
    assert all(_accepts(name, default) for name, default in DEFAULTS.items())
