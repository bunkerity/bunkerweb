"""``whitelist:set()`` must take the whitelist verdict on a cold cache (dev e564e2eab, QAR Q2).

The ModSecurity kill switch tests ``ENV:is_whitelisted`` in phase 1, right after the ``set`` phase,
and ENV is frozen for the whole transaction. ``set()`` used to read only the cache (and the header
rules), so on the first request after a reload -- the cache is empty -- a client whitelisted by IP,
network, ASN, URI or User-Agent reached ModSecurity without a verdict and could be blocked by it.
The verdict was only taken later, in ``access()``, which is too late for the kill switch.

Runs the real ``whitelist.lua`` under plain Lua with OpenResty stubbed (same approach as
``test_header_rules_plugins_lua.py``). rDNS needs a DNS lookup that ``set_by_lua`` cannot make, so
it stays in ``access()``: the tests pin that ``set()`` never resolves it.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "src" / "common" / "core" / "whitelist" / "whitelist.lua"
SERVER = "www.example.com"

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

HARNESS = r"""
ngx = {
    ERR = "ERR", INFO = "INFO", WARN = "WARN", OK = "OK",
    var = {},
    get_phase = function() return "set" end,
}

ENV, CACHE, TTLS, LOGS, METRICS = {}, {}, {}, {}, {}
CACHE_SET_ERROR = nil
IPM_CALLS, REGEX_CALLS, RDNS_CALLS = 0, 0, 0
RDNS = {}      -- names get_rdns() returns
FCRDNS = false -- forward-confirmation verdict
RULE_MATCH = nil

package.loaded["middleclass"] = function(_, parent)
    local klass = {}
    klass.__index = klass
    setmetatable(klass, { __index = parent })
    return klass
end

package.loaded["resty.env"] = { set = function(k, v) ENV[k] = v end }

-- IPv4-only stand-in for resty.ipmatcher: exact address or a.b.c.d/n.
local function to_int(ip)
    local a, b, c, d = ip:match("^(%d+)%.(%d+)%.(%d+)%.(%d+)$")
    if not a then return nil end
    return ((a * 256 + b) * 256 + c) * 256 + d
end
package.loaded["resty.ipmatcher"] = {
    new = function(list)
        IPM_CALLS = IPM_CALLS + 1
        for _, entry in ipairs(list) do
            if not to_int((entry:gsub("/%d+$", ""))) then
                return nil, "invalid address " .. entry
            end
        end
        return {
            match = function(_, ip)
                local value = to_int(ip)
                for _, entry in ipairs(list) do
                    local base, bits = entry:match("^([^/]+)/(%d+)$")
                    if base then
                        local scale = 2 ^ (32 - tonumber(bits))
                        if math.floor(to_int(base) / scale) == math.floor(value / scale) then return true end
                    elseif entry == ip then
                        return true
                    end
                end
                return false
            end,
        }
    end,
}

package.loaded["bunkerweb.rules"] = {
    parse_family = function() return {}, {} end,
    warnings = function() return {} end,
    for_server = function() return RULES or {} end,
    evaluate = function() return RULE_MATCH end,
}
package.loaded["bunkerweb.plugin"] = {
    initialize = function() end,
    ret = function(_, ok, msg, status)
        return { ret = ok, msg = msg, status = status }
    end,
}
package.loaded["bunkerweb.utils"] = {
    has_variable = function() return true end,
    get_multiple_variables = function() return {} end,
    get_variable = function() return "", "success" end,
    deduplicate_list = function(l) return l end,
    match_header_rules = function() return nil end,
    -- Lua patterns are enough to tell a matching URI/UA from a non-matching one.
    regex_match = function(subject, pattern)
        REGEX_CALLS = REGEX_CALLS + 1
        return subject:find(pattern) ~= nil
    end,
    get_rdns = function()
        RDNS_CALLS = RDNS_CALLS + 1
        return RDNS
    end,
    rdns_forward_confirmed = function(names, suffixes)
        if not FCRDNS then return nil end
        for _, name in ipairs(names) do
            for _, suffix in ipairs(suffixes) do
                if name:sub(-#suffix) == suffix then return suffix end
            end
        end
        return nil
    end,
}

local PLUGIN = dofile("__MODULE__")

function new_plugin(lists, ctx_bw, variables)
    ctx_bw = ctx_bw or {}
    local bw = { server_name = "__SERVER__", remote_addr = "1.2.3.4", uri = "/", http_user_agent = "curl" }
    for k, v in pairs(ctx_bw) do bw[k] = v end
    local vars = { USE_WHITELIST = "yes", WHITELIST_RDNS_GLOBAL = "no" }
    for k, v in pairs(variables or {}) do vars[k] = v end
    local full = { IP = {}, RDNS = {}, ASN = {}, USER_AGENT = {}, URI = {} }
    for k, v in pairs(lists or {}) do full[k] = v end
    return setmetatable({
        is_loading = false,
        is_request = true,
        logger = { log = function(_, level, msg) LOGS[#LOGS + 1] = { level, msg } end },
        log_throttled = function() end,
        variables = vars,
        lists = full,
        rules = RULES or {},
        header_rules = {},
        ctx = { bw = bw },
        cachestore_local = {
            get = function(_, key) return true, CACHE[key] end,
            set = function(_, key, value, ttl)
                if CACHE_SET_ERROR then return false, CACHE_SET_ERROR end
                CACHE[key] = value
                TTLS[key] = ttl
                return true
            end,
        },
        internalstore = { get = function() return nil, "unused" end },
        set_metric = function(_, kind, key, value) METRICS[key] = value end,
    }, PLUGIN)
end

function flags(p)
    return { ngx.var.is_whitelisted, p.ctx.bw.is_whitelisted, ENV.is_whitelisted }
end

function emit(value)
    io.write(JSON_PREFIX, "\n")
    io.write(to_json(value), "\n")
end

-- Minimal JSON encoder (sorted keys); the harness has no cjson.
function to_json(v)
    local t = type(v)
    if t == "table" then
        if next(v) == nil then return "{}" end
        if #v > 0 then
            local parts = {}
            for _, item in ipairs(v) do parts[#parts + 1] = to_json(item) end
            return "[" .. table.concat(parts, ",") .. "]"
        end
        local keys = {}
        for k in pairs(v) do keys[#keys + 1] = tostring(k) end
        table.sort(keys)
        local parts = {}
        for _, k in ipairs(keys) do
            local value = v[k]
            if value == nil then value = v[tonumber(k)] end
            parts[#parts + 1] = string.format("%q:%s", k, to_json(value))
        end
        return "{" .. table.concat(parts, ",") .. "}"
    elseif t == "string" then
        return string.format("%q", v)
    elseif t == "nil" then
        return "null"
    end
    return tostring(v)
end
JSON_PREFIX = "@@JSON@@"
"""


def lua_table(value) -> str:
    """Render a JSON-able Python value as a Lua table literal."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"[{json.dumps(str(k))}] = {lua_table(v)}" for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "{" + ", ".join(lua_table(v) for v in value) + "}"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "nil"
    return json.dumps(value)


def run(body: str) -> dict:
    script = HARNESS.replace("__MODULE__", str(MODULE)).replace("__SERVER__", SERVER) + "\n" + body
    result = subprocess.run([str(LUA), "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.split("@@JSON@@\n", 1)[1])


def phase(method="set", lists=None, bw=None, setup="", variables=None):
    return run(f"""
{setup}
local p = new_plugin({lua_table(lists or {})}, {lua_table(bw or {})}, {lua_table(variables or {})})
local r = p:{method}()
emit({{ msg = r.msg, ret = r.ret, flags = flags(p), cache = CACHE, ttls = TTLS, logs = LOGS, metrics = METRICS,
        calls = {{ rdns = RDNS_CALLS, ipm = IPM_CALLS, regex = REGEX_CALLS }} }})
""")


def key(suffix: str) -> str:
    return f"plugin_whitelist:{SERVER}/{suffix}"


@pytest.mark.parametrize(
    "lists,bw,info,cached",
    [
        ({"IP": ["1.2.3.4"]}, {}, "IP is whitelisted (info : ip)", "ip/1.2.3.4"),
        ({"IP": ["1.2.3.0/24"]}, {}, "IP is whitelisted (info : ip)", "ip/1.2.3.4"),
        ({"URI": ["^/health"]}, {"uri": "/health/live"}, "URI is whitelisted (info : URI ^/health)", "uri//health/live"),
        ({"USER_AGENT": ["Monitor"]}, {"http_user_agent": "Monitor/1"}, "UA is whitelisted (info : UA Monitor)", "ua/Monitor/1"),
        ({"ASN": ["64496"]}, {"ip_is_global": True, "asn_number": 64496}, "IP is whitelisted (info : ASN 64496)", "ip/1.2.3.4"),
    ],
)
def test_set_on_cold_cache_whitelists_without_waiting_for_the_access_phase(lists, bw, info, cached):
    out = phase("set", lists, bw)
    assert out["ret"] is True and out["msg"] == info
    assert out["flags"] == ["yes", "yes", "yes"]
    assert out["cache"][key(cached)] != "ok"
    assert out["ttls"][key(cached)] == 86400
    assert out["metrics"] == {}  # access() counts the pass when it replays the cache


def test_cached_verdicts_of_one_service_never_share_a_key_with_another_service():
    """``a`` + a user agent ``ip1.2.3.4`` used to write the key ``aua`` + ``ip1.2.3.4`` looks up (dev 22a0fd37a)."""
    poisoner = phase("set", {"USER_AGENT": ["ip1.2.3.4"]}, {"server_name": "a", "http_user_agent": "ip1.2.3.4"})
    victim = phase("set", {"IP": ["1.2.3.4"]}, {"server_name": "aua"})
    assert poisoner["cache"] and victim["cache"]
    assert not set(poisoner["cache"]) & set(victim["cache"])


@pytest.mark.parametrize(
    "lists,bw",
    [
        ({"IP": ["1.2.4.0/24"]}, {}),
        ({"URI": ["^/health"], "USER_AGENT": ["Monitor"]}, {"http_user_agent": "curl"}),
        ({"ASN": ["64496"]}, {"ip_is_global": True, "asn_number": 64511}),
        ({"ASN": ["64496"]}, {"ip_is_global": False, "asn_number": 64496}),
        ({}, {}),
    ],
)
def test_set_on_cold_cache_leaves_other_clients_unwhitelisted_and_uncached(lists, bw):
    out = phase("set", lists, bw)
    assert out["ret"] is True and out["msg"] == "not in whitelist cache"
    assert out["flags"] == ["no", "no", "no"]
    # A negative verdict must not be cached here: access() still has to look at rDNS for this client.
    assert out["cache"] == {}


def test_set_never_resolves_rdns_and_access_still_applies_it_afterwards():
    out = run(f"""
RDNS = {{ "bot.trusted.example" }}; FCRDNS = true
local p = new_plugin({lua_table({"RDNS": [".trusted.example"]})})
local s = p:set()
local after_set = {{ ngx.var.is_whitelisted, ENV.is_whitelisted, RDNS_CALLS, next(CACHE) == nil }}
local a = p:access()
emit({{ set = s.msg, after_set = after_set, access = a.msg, status = a.status, flags = flags(p) }})
""")
    assert out["set"] == "not in whitelist cache"
    assert out["after_set"] == ["no", "no", 0, True]
    assert out["access"] == "IP is whitelisted (info : rDNS .trusted.example)"
    assert out["status"] == "OK"
    assert out["flags"] == ["yes", "yes", "yes"]


def test_set_then_access_reuses_the_verdict_set_wrote():
    out = run(f"""
local p = new_plugin({lua_table({"IP": ["1.2.3.4"]})})
p:set()
local calls = IPM_CALLS
local a = p:access()
emit({{ access = a.msg, extra_matches = IPM_CALLS - calls }})
""")
    assert out["access"] == "IP is in cached whitelist (info : ip)"
    assert out["extra_matches"] == 0


@pytest.mark.parametrize("cached", ["ip", "ok"])
def test_set_on_warm_cache_does_no_list_matching(cached):
    setup = f'CACHE["{key("ip/1.2.3.4")}"] = "{cached}"; CACHE["{key("ua/curl")}"] = "ok"; CACHE["{key("uri//")}"] = "ok"'
    out = phase("set", {"IP": ["1.2.3.4"], "URI": ["^/"], "USER_AGENT": ["curl"]}, setup=setup)
    assert out["calls"] == {"rdns": 0, "ipm": 0, "regex": 0}


def test_set_reports_list_errors_without_granting():
    out = phase("set", {"IP": ["bad-address"]})
    assert out["msg"] == "not in whitelist cache"
    assert ["ERR", "error while checking if IP is whitelisted : invalid address bad-address"] in out["logs"]
    assert out["flags"] == ["no", "no", "no"]


def test_set_keeps_a_cache_write_failure_from_losing_the_verdict():
    out = phase("set", {"IP": ["1.2.3.4"]}, setup='CACHE_SET_ERROR = "full"')
    assert out["flags"] == ["yes", "yes", "yes"]
    assert ["ERR", "error while adding element to cache : full"] in out["logs"]


def test_set_leaves_rdns_rules_to_access():
    # A rule with an rdns: term needs a DNS lookup that set_by_lua cannot make: access() decides it.
    out = run(f"""
RULES = {{ {{ id = "r1", text = "rdns:.x", terms = {{ {{ kind = "rdns" }} }} }} }}
RULE_MATCH = {{ id = "r1", text = "rdns:.x" }}
local p = new_plugin({lua_table({"IP": ["9.9.9.9"]})})
local s = p:set()
local after_set = {{ ngx.var.is_whitelisted, ENV.is_whitelisted }}
local a = p:access()
emit({{ set = s.msg, after_set = after_set, access = a.msg, status = a.status, flags = flags(p) }})
""")
    assert out["set"] == "not in whitelist cache"
    assert out["after_set"] == ["no", "no"]
    assert out["access"] == "rule r1 matched (rdns:.x)"
    assert out["status"] == "OK"
    assert out["flags"] == ["yes", "yes", "yes"]


def test_set_decides_a_composite_rule_that_needs_no_dns():
    # limit_conn reads the verdict right after set(), and a rule verdict is never cached. ModSecurity reads ENV, which
    # stays "no": a rule hit does not turn it off (README).
    out = phase("set", setup='RULES = { { id = "r1", text = "uri:/", terms = { { kind = "uri" } } } }; RULE_MATCH = RULES[1]')
    assert out["msg"] == "rule r1 matched (uri:/)"
    assert out["flags"] == ["yes", "yes", "no"]
