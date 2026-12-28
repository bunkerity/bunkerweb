"""ModSecurity / ModSecurity-nginx pins, and the BunkerWeb templates that must follow them."""

import json
from pathlib import Path
import re

import pytest

DEPS = Path(__file__).resolve().parents[3] / "src/deps"
CORE = DEPS.parent / "common/core"
ENTRIES = {dep["id"]: dep for dep in json.loads((DEPS / "deps.json").read_text())["git_repository"] if dep["id"] in ("modsecurity", "modsecurity-nginx")}


def test_pins():
    assert ENTRIES["modsecurity"]["name"] == "ModSecurity v3.0.19"
    assert ENTRIES["modsecurity"]["commit"] == "3e7c72a5da28805b9b39b1f08da86eebe4b48aa1"
    assert ENTRIES["modsecurity-nginx"]["name"] == "ModSecurity-nginx v1.0.6"
    assert ENTRIES["modsecurity-nginx"]["commit"] == "a09a58221eff802d6afd61665fa248cc20a74152"


@pytest.mark.parametrize("conf", ["errors/confs/server-http/errors.conf", "errors/confs/default-server-http/errors.conf"])
def test_every_named_error_location_turns_modsecurity_off_itself(conf):
    """Connector 1.0.6 replaces the page of a denied request by NGINX's own one when a named ``error_page`` location
    does not say ``modsecurity off`` itself (the server level does not count): a request it denied would otherwise
    reach whatever that location serves."""
    blocks = re.findall(r"^location[^\n]*(?:@|bwerror)[^\n]*\{$.*?^\}$", (CORE / conf).read_text(), re.S | re.M)
    assert blocks, "no error location found"
    for block in blocks:
        assert re.search(r"^\s*modsecurity off;$", block, re.M), block.splitlines()[0]


@pytest.mark.parametrize("conf", ["server-http/modsecurity-rules.conf.modsec", "http/modsecurity-rules-global-crs.conf.modsec"])
def test_a_filename_inside_a_quoted_part_name_is_rejected(conf):
    """Upstream rule 200016 of 3.0.19: BunkerWeb ships its own body rules, so it needs its own copy."""
    text = (CORE / "modsecurity/confs" / conf).read_text()
    recommended = (DEPS / "src/modsecurity/modsecurity.conf-recommended").read_text()
    pattern = re.search(r'^SecRule MULTIPART_PART_HEADERS ("@rx .*?") \\\n    "id:200016,', recommended, re.M).group(1)
    rule = text.split("id:'9800205',")[0].rsplit("SecRule ", 1)[1]
    assert rule.startswith(f"MULTIPART_PART_HEADERS {pattern} ")
    assert "bunkerweb_reason=modsecurity-body-9800205" in text
