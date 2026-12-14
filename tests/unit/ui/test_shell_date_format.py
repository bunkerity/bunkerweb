"""The shell's shared date helper (`bwFormatDateTime` in static/js/utils.js).

Dates read in the browser's own locale and time zone, with the time by default, and an unparseable
value comes back unchanged rather than as "Invalid Date".
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

UTILS_JS = Path(__file__).resolve().parents[3] / "src/ui/app/static/js/utils.js"


def helper_source():
    match = re.search(r"^function bwFormatDateTime\(.*?^}\n", UTILS_JS.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL)
    assert match, "bwFormatDateTime is no longer a top-level function in utils.js"
    return match.group(0)


def test_dates_carry_the_time_in_the_browser_locale():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed to run the helper")
    script = helper_source() + r"""
const assert = require('node:assert/strict');
const iso = '2025-03-14T02:02:28Z';
assert.equal(bwFormatDateTime(iso), new Date(iso).toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'medium'}));
assert.match(bwFormatDateTime(iso), /02:28/);
assert.match(bwFormatDateTime(new Date(iso)), /2025/);
// A date-only caller (the news feed) gets no clock.
assert.doesNotMatch(bwFormatDateTime(iso, {dateStyle: 'medium'}), /:/);
assert.equal(bwFormatDateTime('not a date'), 'not a date');
assert.equal(bwFormatDateTime(''), '');
assert.equal(bwFormatDateTime(null), '');
"""
    result = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False, env={"TZ": "UTC", "LANG": "en_GB.UTF-8"})
    assert result.returncode == 0, result.stdout + result.stderr
