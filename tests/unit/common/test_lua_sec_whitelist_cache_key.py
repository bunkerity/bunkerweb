"""DEV-35 port (lane L-LUA-SEC, dev ``22a0fd37a``): the whitelist cache read of ``utils.is_ip_whitelisted`` shares the plugin's key.

The plugin writes ``plugin_whitelist:<service>/<kind>/<value>`` (service name separated from the check kind and its
value, so a user agent of one service cannot land on the key of another). ``bunkerweb.utils`` reads the IP verdict
back for the ban lift and the TLS drop, so a key that differs from the writer's makes the cached verdict invisible.

``BW_UNIT_UTILS_LUA`` points the harness at another ``utils.lua`` (the RED run against the unfixed file).
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_ban_lease_lua  # noqa: E402
from test_ban_lease_lua import needs_lua, run_lease  # noqa: E402


@pytest.fixture(autouse=True)
def _utils_under_test(monkeypatch):
    if os.environ.get("BW_UNIT_UTILS_LUA"):
        monkeypatch.setattr(test_ban_lease_lua, "UTILS_LUA", Path(os.environ["BW_UNIT_UTILS_LUA"]))


@needs_lua
@pytest.mark.parametrize("local_only", ["true", "false"])
def test_the_whitelist_cache_is_read_under_the_plugin_key(local_only):
    run_lease(rf"""
local reads = {{}}
package.loaded["bunkerweb.cachestore"] = {{
    new = function()
        local function read(_, key) reads[#reads + 1] = key return true, nil end
        return {{ get = read, get_local_nolock = read }}
    end,
}}
internal_store.variables.global.USE_WHITELIST = "yes"
internal_store.variables.www = {{ USE_WHITELIST = "yes" }}
internal_store.plugin_whitelist_lists_www = {{ IP = {{ "203.0.113.9" }} }}

utils.is_ip_whitelisted("192.0.2.1", "www", {{ local_only = {local_only} }})
assert(#reads == 1, "expected one cache read, got " .. #reads)
assert(reads[1] == "plugin_whitelist:www/ip/192.0.2.1", "read the wrong key: " .. reads[1])
""")


def test_the_default_server_template_reads_the_plugin_key():
    """The template builds ``<kind>/<value>`` checks and prefixes them like ``whitelist:is_in_cache`` does."""
    root = Path(__file__).resolve().parents[3]
    text = (root / "src" / "common" / "core" / "whitelist" / "confs" / "default-server-http" / "whitelist.conf").read_text()
    assert '"plugin_whitelist_"' not in text
    assert text.count('cachestore:get("plugin_whitelist:" .. domain .. "/" .. v)') == 2
    for check in ('"ip/" .. ngx_var.remote_addr', '"ua/" .. ngx_var.http_user_agent', '"uri/" .. ngx_var.uri'):
        assert check in text
