"""Access plugin state during a worker timer swap, without a request or a live Redis."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LUA = shutil.which("lua") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(not LUA, reason="no Lua interpreter")


def run(plugin, body):
    assert LUA is not None
    script = f"""
package.path = "{ROOT}/src/bw/lua/?.lua;" .. package.path
ngx = {{ get_phase = function() return "timer" end, config = {{ subsystem = "http" }}, thread = {{}} }}
local base = require("middleclass")("plugin")
package.loaded["bunkerweb.plugin"] = base
local enabled, stored = true, {{}}
function base:initialize()
    self.variables = {{}}
    self.internalstore = {{ set = function(_, key, value, ttl, worker)
        assert(worker and ttl == nil)
        stored[key] = value
        return true
    end }}
end
function base:ret(ok, msg) return {{ret = ok, msg = msg}} end
package.loaded["bunkerweb.utils"] = {{
    has_variable = function() return enabled end,
    get_variable = function(key) assert(key == "SERVER_NAME") return "one two" end,
}}
package.loaded["bunkerweb.datastore"] = {{cycle = 100}}
for _, name in ipairs({{"resty.env", "resty.ipmatcher", "bunkerweb.rules", "bunkerweb.rediskeys", "cjson"}}) do
    package.loaded[name] = {{}}
end
local id = "{plugin}"
local cls = dofile("{ROOT}/src/common/core/" .. id .. "/" .. id .. ".lua")
"""
    result = subprocess.run([LUA, "-"], input=script + body, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("plugin", ["whitelist", "greylist", "blacklist"])
def test_lists_construct_in_timer_and_disable_clears_previous_generation(plugin):
    run(
        plugin,
        """
cls:new()
enabled = false
assert(cls:new():init().ret)
local keys = {"lists_one", "lists_two", "rules", "header_rules"}
if id == "blacklist" then table.insert(keys, "ignore_header_rules") end
for _, suffix in ipairs(keys) do
    local entry = stored["plugin_" .. id .. "_" .. suffix]
    assert(entry and next(entry) == nil, "missing empty worker override for " .. suffix)
end
assert(cls.hot_apply.cache)
""",
    )


@pytest.mark.parametrize("plugin", ["country", "badbehavior", "reversescan"])
def test_access_plugin_declares_hot_apply(plugin):
    run(plugin, 'assert(type(cls.hot_apply) == "table")')


def test_reversescan_redis_verdict_stays_in_its_generation():
    run(
        "reversescan",
        """
local cache = {
    get = function(_, key) return true, stored[key] end,
    set = function(_, key, value) stored[key] = value return true end,
}
local function request(config, timeout)
    local p = cls:new()
    p.use_redis = true
    p.cachestore = cache
    p.ctx = {bw = {config = config}}
    p.variables.REVERSE_SCAN_TIMEOUT = timeout
    return p
end
local key = "127.0.0.1:1234"
local old = request(false, "500ms")
local current = request({generation = 1}, "500ms")
local restored = request({generation = 2}, "500ms")
assert(old:add_to_cache(key, "close"))
assert(select(2, current:is_in_cache(key)) == nil)
assert(current:add_to_cache(key, "open"))
assert(select(2, current:is_in_cache(key)) == "open")
assert(select(2, request({generation = 1}, "1s"):is_in_cache(key)) == nil)
assert(select(2, restored:is_in_cache(key)) == nil)
assert(select(2, old:is_in_cache(key)) == "close")
""",
    )


def test_reversescan_local_services_with_different_timeouts_after_swap():
    run(
        "reversescan",
        """
local p = cls:new()
p.ctx = {bw = {config = {generation = 1}}}
p.cachestore = {
    get = function(_, key) return true, stored[key] end,
    set = function(_, key, value) stored[key] = value return true end,
}
p.variables.REVERSE_SCAN_TIMEOUT = "500ms"
assert(p:add_to_cache("127.0.0.1:1234", "close"))
p.variables.REVERSE_SCAN_TIMEOUT = "1s"
assert(select(2, p:is_in_cache("127.0.0.1:1234")) == nil)
""",
    )
