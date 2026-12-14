"""Resources pages: the group bulk importer and the static-table Columns menus.

`bwResourceValueValid` (groups.js) flags a bulk value the server would refuse before the save, so an
invalid value is named instead of silently failing the whole group; it mirrors
`common/utils/resource_validation.py`. The Groups and Upstreams tables are not DataTables, so their
Columns menu hides the columns the design hides by default until the operator picks columns.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
JS = ROOT / "src/ui/app/static/js/pages"
TEMPLATES = ROOT / "src/ui/app/templates"


def _validator_source():
    source = (JS / "groups.js").read_text(encoding="utf-8")
    start = source.index("function bwResourceValueValid(")
    end = source.index("// Columns menu for a static table")
    return source[start:end]


CASES = [
    ("ip", "203.0.113.10", True),
    ("ip", "203.0.113.0/28", True),
    ("ip", "2001:db8::1", True),
    ("ip", "2001:db8::/32", True),
    ("ip", "not-an-ip", False),
    ("ip", "256.1.1.1", False),
    ("ip", "10.0.0.1/33", False),
    ("ip", "01.2.3.4", False),
    ("ip", "10.0.0.1 10.0.0.2", False),
    ("country", "fr", True),
    ("country", "FRA", False),
    ("asn", "AS13335", True),
    ("asn", "13335", True),
    ("asn", "ASX", False),
    ("rdns", ".googlebot.com", True),
    ("user_agent", "sqlmap", True),
    ("uri", "/wp-login.php", True),
    ("uri", "", False),
]


def test_bulk_value_validator_matches_the_server_rules():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed to exercise the bulk value validator")
    sys.path.insert(0, str(ROOT / "src/common/utils"))
    try:
        from resource_validation import validate_resource_value  # type: ignore
    finally:
        sys.path.pop(0)
    script = "const assert = require('node:assert/strict');\n" + _validator_source()
    for kind, value, expected in CASES:
        # The browser check and the server check must agree, both ways.
        assert validate_resource_value(kind, value)[0] is expected, (kind, value)
        script += f"assert.equal(bwResourceValueValid({kind!r}, {value!r}), {str(expected).lower()}, {f'{kind}:{value}'!r});\n"
    result = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("template", "key", "hidden"),
    [
        ("groups.html", "bw-resource-groups-columns", "7 8 9"),
        ("upstreams.html", "bw-upstreams-columns", "4 5"),
    ],
)
def test_static_tables_declare_their_hidden_by_default_columns(template, key, hidden):
    page = (TEMPLATES / template).read_text(encoding="utf-8")
    assert f'data-columns-key="{key}"' in page
    assert f'data-columns-hidden="{hidden}"' in page
    assert "res-columns-menu" in page
