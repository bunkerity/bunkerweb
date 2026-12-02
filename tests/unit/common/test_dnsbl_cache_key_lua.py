"""The DNSBL verdict cache key must be unambiguous: one key per (service, client IP) pair.

``dnsbl:is_in_cache`` / ``dnsbl:add_to_cache`` used to join the service name and the client IP with
nothing in between, so ``("x1", "0.0.0.1")`` and ``("x", "10.0.0.1")`` both became
``plugin_dnsbl_x10.0.0.1`` and shared an allow or deny verdict for 24 hours.

Runs under plain Lua with OpenResty stubbed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "src" / "common" / "core" / "dnsbl" / "dnsbl.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

HARNESS = """
local MODULE = "%s"

ngx = {
    ERR = "ERR",
    INFO = "INFO",
    NOTICE = "NOTICE",
    var = {},
    get_phase = function() return "access" end,
    thread = { spawn = function() end, wait = function() end },
}

package.loaded["middleclass"] = function(_, parent)
    local klass = {}
    klass.__index = klass
    setmetatable(klass, { __index = parent })
    return klass
end
package.loaded["resty.ipmatcher"] = { new = function() return { match = function() return false end } end }
package.loaded["resty.dns.resolver"] = { arpa_str = function(addr) return addr end }
package.loaded["bunkerweb.plugin"] = {}
package.loaded["bunkerweb.utils"] = {}

local dnsbl = dofile(MODULE)

-- One shared store, as cachestore_local is one shared dict across services.
local store = {}
local cachestore = {
    get = function(_, key)
        return true, store[key]
    end,
    set = function(_, key, value)
        store[key] = value
        return true
    end,
}

local function plugin_for(server_name)
    return setmetatable({ ctx = { bw = { server_name = server_name } }, cachestore_local = cachestore }, dnsbl)
end

local function lookup(server_name, ip)
    local ok, data = plugin_for(server_name):is_in_cache(ip)
    assert(ok, "lookup failed")
    return data
end

-- The same pair still round-trips.
assert(plugin_for("x"):add_to_cache("10.0.0.1", "deny.example"))
assert(lookup("x", "10.0.0.1") == "deny.example", "a stored verdict must be found again for its own pair")

-- Colliding pairs: "x" + "10.0.0.1" and "x1" + "0.0.0.1" used to share the key "x10.0.0.1".
assert(lookup("x1", "0.0.0.1") == nil, "service x1 / 0.0.0.1 read the verdict of service x / 10.0.0.1")
plugin_for("x1"):add_to_cache("0.0.0.1", "ok")
assert(lookup("x", "10.0.0.1") == "deny.example", "service x1 / 0.0.0.1 overwrote the verdict of service x / 10.0.0.1")
assert(lookup("x1", "0.0.0.1") == "ok", "service x1 lost its own verdict")

-- IPv6: the same shape, a service name ending in a hex digit.
plugin_for("host1"):add_to_cache("::1", "deny.example")
assert(lookup("host1:", ":1") == nil, "an IPv6 tail must not slide into the service name")

print("OK")
"""


def test_two_service_ip_pairs_never_share_a_dnsbl_verdict_key():
    result = subprocess.run(["lua", "-e", HARNESS % MODULE.as_posix()], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"
