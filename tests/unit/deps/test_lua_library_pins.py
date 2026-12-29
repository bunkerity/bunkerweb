"""lua-resty-session, lua-resty-openssl and lualogging: the deps.json pin and the vendored tree must name the same release."""

import json
from pathlib import Path

import pytest

DEPS = Path(__file__).resolve().parents[3] / "src/deps"
ENTRIES = {dep["id"]: dep for dep in json.loads((DEPS / "deps.json").read_text())["git_repository"]}


@pytest.mark.parametrize(
    ("dep_id", "version", "commit", "source", "marker"),
    [
        ("lua-resty-session", "4.5.1", "16283b8836cf18997a6d30a2573ad583a3a175e7", "lib/resty/session.lua", '_VERSION = "4.5.1"'),
        ("lua-resty-openssl", "1.10.1", "a7bbbb672ec72dc2166a713d6b2863901a0172cd", "lib/resty/openssl.lua", "_VERSION = '1.10.1'"),
        ("lualogging", "1.8.3", "9301d41302537f7c78527de94fade81696816d2b", "src/logging.lua", '_VERSION = "LuaLogging 1.8.3"'),
    ],
)
def test_pin_matches_the_vendored_tree(dep_id, version, commit, source, marker):
    assert ENTRIES[dep_id]["name"] == f"{dep_id} v{version}"
    assert ENTRIES[dep_id]["commit"] == commit
    assert marker in (DEPS / "src" / dep_id / source).read_text()
