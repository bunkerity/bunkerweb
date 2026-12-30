"""The plugins that start work or keep state outside the worker store, under settings applied without a reload.

``init()`` of a ready plugin also runs in a running worker (``hotapply.lua``), and in ``init_worker_by_lua`` for a worker
respawned after an apply. Three things follow, checked here under plain Lua with OpenResty stubbed:

- ``dnsbl``'s constructor builds its per-request lists only when there is a request: in ``init_worker`` there is no ``ctx``;
- ``bunkernet:init()`` writes the absence of an instance ID, because a key it leaves alone keeps its previous value, and
  the ping of its API reads that absence as such;
- ``redis`` and ``crowdsec`` declare nothing, so every change of their settings still reloads.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

HARNESS = """
local CORE = "%s"
local PHASE = "init_worker"
ngx = {
    ERR = 1, WARN = 2, NOTICE = 3, INFO = 4, HTTP_OK = 200, HTTP_INTERNAL_SERVER_ERROR = 500,
    get_phase = function() return PHASE end,
    thread = {}, var = {},
}
local function any()
    return setmetatable({}, { __index = function(t, k) t[k] = function() return true end; return t[k] end })
end
package.loaded["middleclass"] = function(_, parent)
    local klass = {}
    klass.__index = klass
    return setmetatable(klass, { __index = parent })
end
package.loaded["bunkerweb.plugin"] = {
    initialize = function() end,
    ret = function(_, ok, msg, status) return { ret = ok, msg = msg, status = status } end,
}
package.loaded["bunkerweb.utils"] = any()
package.loaded["resty.ipmatcher"] = any()
package.loaded["resty.dns.resolver"] = any()
package.loaded["cjson"] = any()
package.loaded["resty.http"] = any()

local dnsbl = dofile(CORE .. "/dnsbl/dnsbl.lua")
dnsbl.is_loading = false
dnsbl.is_request = false
dnsbl.variables = { USE_DNSBL = "yes" }
dnsbl.internalstore = { get = function() return {}, "success" end }
local built = setmetatable({}, dnsbl)
built:initialize()
assert(built.lists == nil, "no request, no per-request lists")

-- No instance.id on disk.
local real_open = io.open
io.open = function() return nil, "no such file" end
local bunkernet = dofile(CORE .. "/bunkernet/bunkernet.lua")
io.open = real_open
local stored = { plugin_bunkernet_id = "previous-id" }
local store = {
    set = function(_, key, value) stored[key] = value; return true end,
    get = function(_, key)
        if stored[key] == nil then return nil, "not found" end
        return stored[key], "success"
    end,
}
local function instance(extra)
    local self = { internalstore = store, logger = { log = function() end }, variables = {} }
    for k, v in pairs(extra or {}) do self[k] = v end
    return setmetatable(self, bunkernet)
end
assert(instance({ is_needed = function() return true end }):init().ret)
assert(stored.plugin_bunkernet_id == false, "the previous instance ID stayed readable")

local ping = instance({ ctx = { bw = { uri = "/bunkernet/ping", request_method = "POST" } } }):api()
assert(ping.msg == "missing instance ID", "unexpected ping answer : " .. tostring(ping.msg))

for _, id in ipairs({ "redis", "crowdsec" }) do
    local file = assert(real_open(CORE .. "/" .. id .. "/" .. id .. ".lua", "r"))
    assert(not file:read("*a"):find("hot_apply", 1, true), id .. " must keep reloading")
    file:close()
end
assert(dnsbl.hot_apply and bunkernet.hot_apply)
print("OK")
"""


def test_state_plugins_under_a_hot_apply():
    result = subprocess.run(["lua", "-e", HARNESS % CORE.as_posix()], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"
