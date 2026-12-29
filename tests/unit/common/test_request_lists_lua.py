"""Count list work across requests without relying on wall-clock timings."""

import pytest
from _lua_plugin_helpers import CORE, LUA, run_module

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

COUNTERS = """
local ipmatcher = require "resty.ipmatcher"
local build, dedup = ipmatcher.new, utils.deduplicate_list
local builds, merges = 0, 0
ipmatcher.new = function(list)
    builds = builds + 1
    return build(list)
end
utils.deduplicate_list = function(list)
    if #list > 0 then merges = merges + 1 end
    return dedup(list)
end
"""


@pytest.mark.parametrize("plugin,kind", [("greylist", "IP"), ("dnsbl", "IGNORE_IP")])
def test_matcher_reuse_tracks_the_feed_and_inline_setting(plugin, kind):
    body = f'local name, kind = "{plugin}", "{kind}"\n' + """
local key = "plugin_" .. name .. "_lists_"
local setting = name:upper() .. "_" .. kind
VARIABLES = { USE_GREYLIST = "yes", USE_DNSBL = "yes", DNSBL_LIST = "bl.example", [setting] = "1.2.3.4" }
STORE[key .. "a"] = { [kind] = { "1.2.3.0/31" } }
STORE[key .. "b"] = { [kind] = { "9.0.0.0/8" } }
DNS["4.3.2.1.bl.example"] = { "127.0.0.2" }
DNS["1.3.2.1.bl.example"] = { "127.0.0.2" }
local function status(server, ip)
    CACHE = {}  -- uncached client verdict on every request
    return new_plugin(PLUGIN, { server_name = server, remote_addr = ip, ip_is_global = true }):access().status or 200
end
assert(status("a", "1.2.3.1") == 200)
assert(status("a", "1.2.3.4") == 200)
local warm = { builds, merges }
assert(status("b", "1.2.3.1") == 403)
assert(status("a", "1.2.3.1") == 200)
VARIABLES[setting] = ""
assert(status("a", "1.2.3.4") == 403)
STORE[key .. "a"] = { [kind] = { "9.0.0.0/8" } }
assert(status("a", "1.2.3.1") == 403)
emit({ warm = warm, builds = builds })
"""
    assert run_module(CORE / plugin / f"{plugin}.lua", body, preamble=COUNTERS) == {"warm": [1, 1], "builds": 4}


def test_cached_greylist_hit_does_not_merge_any_feed():
    body = """
VARIABLES = { USE_GREYLIST = "yes" }
STORE["plugin_greylist_lists_www.example.com"] = { IP = { "1.2.3.4" }, URI = { "^/health" } }
CACHE["plugin_greylist_www.example.comip1.2.3.4"] = "ip"
assert(new_plugin(PLUGIN):access().msg == "IP is in cached greylist (info : ip)")
emit({ builds, merges })
"""
    assert run_module(CORE / "greylist/greylist.lua", body, preamble=COUNTERS) == [0, 0]


def test_request_local_edits_never_enter_the_shared_matcher():
    body = """
VARIABLES = { USE_GREYLIST = "yes" }
STORE["plugin_greylist_lists_www.example.com"] = { IP = { "9.0.0.0/8" } }
local first = new_plugin(PLUGIN)
table.insert(first.lists.IP, "1.2.3.4")
assert(first:is_greylisted_ip())
assert(not new_plugin(PLUGIN):is_greylisted_ip())
assert(not new_plugin(PLUGIN):is_greylisted_ip())
emit(builds)
"""
    assert run_module(CORE / "greylist/greylist.lua", body, preamble=COUNTERS) == 2


def test_empty_greylist_still_reports_invalid_client_addresses():
    body = """
VARIABLES = { USE_GREYLIST = "yes" }
STORE["plugin_greylist_lists_www.example.com"] = { IP = {} }
local matched, reason = new_plugin(PLUGIN, {remote_addr = "invalid"}):is_greylisted_ip()
emit({ matched = matched, reason = reason })
"""
    assert run_module(CORE / "greylist/greylist.lua", body) == {"reason": "invalid client address"}
