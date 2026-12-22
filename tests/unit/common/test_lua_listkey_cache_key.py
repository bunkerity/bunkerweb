"""L-LISTKEY (wave 31): a verdict or counter cached for one service is never read back by another.

``blacklist``, ``greylist`` and ``limit`` used to join the service name and the client data (user agent, URI, client
address) with no separator, so ``("a", "ua" .. "uaX")`` and ``("aua", "ua" .. "X")`` built one key. The key now reads
``<prefix>:<service>/<element>``: a service name cannot contain ``/`` (``SERVER_NAME`` regex), so the first ``/`` always
ends the service and the rest is the element, whatever it holds.

Runs the **real** plugin Lua under plain ``lua`` with OpenResty stubbed. ``BW_UNIT_LUA_CORE_DIR`` points the
``limit`` cases at another tree (the RED run against the unfixed file); the list cases read ``MODULES``.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from _lua_sec_helpers import requires_lua, run as run_plugin

ROOT = Path(__file__).resolve().parents[3]
CORE = Path(os.environ.get("BW_UNIT_LUA_CORE_DIR") or ROOT / "src" / "common" / "core")

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")

LIST_HARNESS = """
local MODULE, NAME = %s, %s
ngx = { ERR = "ERR", INFO = "INFO", WARN = "WARN", get_phase = function() return "access" end }
CACHE = {}
local function noop() end
package.loaded["middleclass"] = function(_, parent)
    local klass = {}
    klass.__index = klass
    setmetatable(klass, { __index = parent })
    return klass
end
package.loaded["resty.ipmatcher"] = { new = function() return {} end }
package.loaded["bunkerweb.rules"] = {}
package.loaded["bunkerweb.plugin"] = {}
package.loaded["bunkerweb.utils"] = setmetatable({}, { __index = function() return noop end })
local plugin = dofile(MODULE)

-- An instance for one request, sharing the one cache every worker of a node reads.
local function request(server_name, over)
    local bw = { server_name = server_name, remote_addr = "1.2.3.4", http_user_agent = "", uri = "/" }
    for k, v in pairs(over or {}) do bw[k] = v end
    return setmetatable({
        ctx = { bw = bw },
        cachestore_local = {
            get = function(_, key) return true, CACHE[key] end,
            set = function(_, key, value) CACHE[key] = value return true end,
        },
    }, plugin)
end
"""


def lua_table(values: dict) -> str:
    return "{" + ", ".join(f"{k} = {json.dumps(v)}" for k, v in values.items()) + "}"


def run_list(name: str, body: str) -> str:
    assert LUA is not None
    script = LIST_HARNESS % (json.dumps(str(CORE / name / f"{name}.lua")), json.dumps(name)) + "\n" + body
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


# Each pair builds the same key under the old join and must stay apart now. The user agent is attacker data, the
# service names are ordinary host names.
COLLIDING = [
    pytest.param("a", {"http_user_agent": "uaMALICIOUS"}, "UA", "aua", {"http_user_agent": "MALICIOUS"}, "UA", id="ua-vs-ua"),
    pytest.param("a", {"http_user_agent": "uri/x"}, "UA", "aua", {"uri": "/x"}, "URI", id="ua-vs-uri"),
    pytest.param("a", {"http_user_agent": "ip9.9.9.9"}, "UA", "aua", {"remote_addr": "9.9.9.9"}, "IP", id="ua-vs-ip"),
]


@requires_lua
@pytest.mark.parametrize("name", ["blacklist", "greylist"])
@pytest.mark.parametrize(("server_a", "over_a", "kind_a", "server_b", "over_b", "kind_b"), COLLIDING)
def test_a_cached_verdict_is_not_read_by_another_service(name, server_a, over_a, kind_a, server_b, over_b, kind_b):
    out = run_list(
        name,
        f"""
local a = request({json.dumps(server_a)}, {lua_table(over_a)})
local b = request({json.dumps(server_b)}, {lua_table(over_b)})
assert(a:add_to_cache(a:kind_to_ele({json.dumps(kind_a)}), "verdict-of-a"))
local ok, cached = b:is_in_cache(b:kind_to_ele({json.dumps(kind_b)}))
print(tostring(ok) .. "|" .. tostring(cached))
""",
    )
    assert out == "true|nil", f"service {server_b!r} read the verdict cached for {server_a!r}: {out}"


@requires_lua
@pytest.mark.parametrize("name", ["blacklist", "greylist"])
def test_the_same_service_still_reads_its_own_verdict(name):
    out = run_list(
        name,
        """
local a = request("www.example.com", { http_user_agent = "curl" })
assert(a:add_to_cache(a:kind_to_ele("UA"), "mine"))
local again = request("www.example.com", { http_user_agent = "curl" })
local ok, cached = again:is_in_cache(again:kind_to_ele("UA"))
local other_ua = request("www.example.com", { http_user_agent = "wget" })
local _, miss = other_ua:is_in_cache(other_ua:kind_to_ele("UA"))
print(tostring(ok) .. "|" .. tostring(cached) .. "|" .. tostring(miss))
""",
    )
    assert out == "true|mine|nil"


@requires_lua
@pytest.mark.parametrize("name", ["blacklist", "greylist"])
def test_the_rule_term_cache_is_per_service_too(name):
    """``match_rules`` caches terms through the same builders, under its own ``rule_term:`` element."""
    out = run_list(
        name,
        """
local a = request("a")
assert(a:add_to_cache("rule_term:ip:7:1.2.3.4:x", "1"))
local b = request("arule_term")
local _, hit = b:is_in_cache(":ip:7:1.2.3.4:x")
local _, same = a:is_in_cache("rule_term:ip:7:1.2.3.4:x")
print(tostring(hit) .. "|" .. tostring(same))
""",
    )
    assert out == "nil|1"


@requires_lua
def test_the_limit_counter_is_not_shared_between_services():
    """``("a", "12.3.4.5")`` and ``("a1", "2.3.4.5")`` used to be one counter: one tenant's clients limited another's."""
    out = run_plugin(
        "limit",
        """
VARIABLES = { USE_LIMIT_REQ = "yes", USE_LIMIT_REQ_GLOBAL = "no" }
STORE["plugin_limit_rules"] = { global = { ["/"] = "1r/s" } }
STORE["plugin_limit_global_rules"] = {}
local first = PLUGIN:new(ctx({ server_name = "a", remote_addr = "12.3.4.5", uri = "/x" }))
local second = PLUGIN:new(ctx({ server_name = "a1", remote_addr = "2.3.4.5", uri = "/x" }))
emit("same_key", first:counter_key() == second:counter_key())
for i = 1, 2 do
    local r = PLUGIN:new(ctx({ server_name = "a", remote_addr = "12.3.4.5", uri = "/x" })):access()
    emit("a" .. i, r.status)
end
emit("other_service", PLUGIN:new(ctx({ server_name = "a1", remote_addr = "2.3.4.5", uri = "/x" })):access().status)
""",
    )
    assert out["same_key"] == "false"
    assert (out["a1"], out["a2"]) == ("nil", "429")
    assert out["other_service"] == "nil"


@requires_lua
def test_the_limit_counter_key_is_unambiguous_for_a_crafted_uri():
    out = run_plugin(
        "limit",
        """
local keys = {}
for _, case in ipairs({
    { "a", "1.2.3.4", "/5/x" }, { "a", "1.2.3.45", "/x" }, { "a1", "2.3.4.5", "/x" }, { "a", "12.3.4.5", "/x" },
    { "a", "1.2.3.4", "//x" }, { "a", "1.2.3.4", "/x" },
}) do
    keys[#keys + 1] = PLUGIN:new(ctx({ server_name = case[1], remote_addr = case[2], uri = case[3] })):counter_key()
end
local seen, dup = {}, 0
for _, k in ipairs(keys) do if seen[k] then dup = dup + 1 end seen[k] = true end
emit("dup", dup)
""",
    )
    assert out["dup"] == "0"
