"""The list plugins must not cache a verdict taken without a complete DNS answer (dev be59940aa, 0443a5652, 2f206bfea).

whitelist, greylist, blacklist and antibot decide on a client's reverse name. When the resolver failed
(``get_rdns`` returned ``false``) or a forward confirmation failed (third value of
``rdns_forward_confirmed``), the negative verdict was written to the cache for a day: an operator's
"ignore this crawler" / "whitelist this partner" silently stopped applying to that IP for 24 h after one
resolver hiccup. The check is incomplete, so the verdict must not be cached; the next request asks again.

A failure that was only remembered by ``utils`` (third value of ``get_rdns``) is logged below ERROR.

Runs the real plugin files under plain Lua with ``bunkerweb.utils`` replaced by a double, so the
tests pin the plugin side of the contract only; ``test_lua_rdns_port34_utils.py`` pins the utils side.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "src" / "common" / "core"
LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

HARNESS = r"""
ngx = {
    ERR = "ERR", INFO = "INFO", WARN = "WARN", NOTICE = "NOTICE", OK = "OK", HTTP_FORBIDDEN = 403,
    var = {}, ctx = {}, config = { subsystem = "http" }, now = function() return 0 end,
    get_phase = function() return "access" end,
    -- Threads run to completion when spawned; wait() hands back the first one nobody collected yet.
    thread = {
        spawn = function(fn, ...) return { results = table.pack(fn(...)), taken = false } end,
        wait = function(...)
            for _, thread in ipairs({ ... }) do
                if not thread.taken then
                    thread.taken = true
                    return true, table.unpack(thread.results, 1, thread.results.n)
                end
            end
        end,
    },
}
GETIPS = function() return {}, "success" end
CACHE, LOGS, TTLS = {}, {}, {}
RDNS = { false, "timeout" }     -- what utils.get_rdns returns
FWD = { nil, nil, false }       -- what utils.rdns_forward_confirmed returns
RDNS_CALLS = 0

local function stub(name, value) package.loaded[name] = value end
stub("middleclass", function(_, parent)
    local klass = {}
    klass.__index = klass
    setmetatable(klass, { __index = parent })
    return klass
end)
stub("resty.env", { set = function() end })
stub("base64", {}); stub("antibot.captcha", {}); stub("cjson", {}); stub("resty.http", {})
stub("resty.sha256", {}); stub("resty.string", {}); stub("resty.template", {}); stub("resty.dns.resolver", { arpa_str = function(address) return address .. ".in-addr.arpa" end })
stub("resty.ipmatcher", { new = function() return { match = function() return false end } end })
stub("bunkerweb.rules", {
    parse_family = function() return {}, {} end, warnings = function() return {} end,
    for_server = function() return {} end, evaluate = function() return nil end,
})
stub("bunkerweb.plugin", {
    initialize = function(self, id, ctx)
        self.ctx = ctx
        self.variables = VARIABLES
        self.logger = LOGGER
        self.internalstore = STORE
        self.is_loading = false
        self.is_request = true
    end,
    ret = function(_, ok, msg, status) return { ret = ok, msg = msg, status = status } end,
})
LOGGER = { log = function(_, level, msg) LOGS[#LOGS + 1] = { level, msg } end }
STORE = { get = function() return STORED, "none" end }
STORED = {}
VARIABLES = {}
stub("bunkerweb.utils", {
    has_variable = function() return true end,
    get_multiple_variables = function() return {} end,
    get_variable = function() return nil end,
    deduplicate_list = function(list) return list end,
    match_header_rules = function() return nil end,
    regex_match = function() return false end,
    get_deny_status = function() return 403 end,
    get_session = function() return nil, "stop here" end,
    get_ips = function(name) return GETIPS(name) end,
    kill_all_threads = function() end,
    get_rdns = function()
        RDNS_CALLS = RDNS_CALLS + 1
        return RDNS[1], RDNS[2], RDNS[3]
    end,
    rdns_forward_confirmed = function() return FWD[1], FWD[2], FWD[3] end,
})

function load_plugin(path) return dofile(path) end

local function empty_lists()
    local lists = {}
    for _, kind in ipairs({ "IP", "RDNS", "ASN", "USER_AGENT", "URI", "IGNORE_IP", "IGNORE_RDNS", "IGNORE_ASN", "IGNORE_USER_AGENT", "IGNORE_URI" }) do
        lists[kind] = {}
    end
    return lists
end

function new_plugin(PLUGIN, variables, lists)
    local bw = { server_name = "www.example.com", remote_addr = "1.2.3.4", ip_is_global = true, asn_number = 64500 }
    local self = setmetatable({
        is_loading = false, is_request = true,
        logger = LOGGER, log_throttled = function() end,
        variables = variables, lists = lists or empty_lists(),
        rules = {}, header_rules = {}, ignore_header_rules = {},
        ctx = { bw = bw },
        cachestore_local = {
            get = function(_, key) return true, CACHE[key] end,
            set = function(_, key, value, ttl) CACHE[key] = value; TTLS[key] = ttl; return true end,
        },
        internalstore = { get = function() return nil, "unused" end },
        set_metric = function() end,
        country_filter_enabled = false,
        ip_matcher = { match = function() return false end },
    }, PLUGIN)
    self.is_needed = function() return true end
    return self
end

function cached_ip_verdicts()
    local found = {}
    for key, value in pairs(CACHE) do
        if key:find("ip1.2.3.4", 1, true) or key:find("ip/1.2.3.4", 1, true) then found[#found + 1] = value end
    end
    return found
end

function rdns_error_logs(level)
    local n = 0
    for _, l in ipairs(LOGS) do
        if l[1] == level and l[2]:find("error while getting rdns", 1, true) then n = n + 1 end
    end
    return n
end

function emit(value) io.write("@@JSON@@", value, "\n") end
"""

# plugin -> (settings enabling it, rDNS lists the check reads, verdict cached when nothing matched)
PLUGINS = {
    "whitelist": ({"USE_WHITELIST": "yes", "WHITELIST_RDNS_GLOBAL": "no"}, {"RDNS": [".example.com"]}, "ok"),
    "greylist": ({"USE_GREYLIST": "yes", "GREYLIST_RDNS_GLOBAL": "no"}, {"RDNS": [".example.com"]}, "ko"),
    "blacklist": (
        {"USE_BLACKLIST": "yes", "BLACKLIST_RDNS_GLOBAL": "no"},
        {"RDNS": [".evil.test"], "IGNORE_RDNS": [".example.com"]},
        "ok",
    ),
    "antibot": (
        {"USE_ANTIBOT": "captcha", "ANTIBOT_RDNS_GLOBAL": "no", "ANTIBOT_URI": "/challenge"},
        {"IGNORE_RDNS": [".example.com"]},
        "ko",
    ),
}


def lua_value(value):
    return json.dumps(value)


def lua_table(value):
    if isinstance(value, dict):
        return "{" + ", ".join(f"[{json.dumps(k)}] = {lua_table(v)}" for k, v in value.items()) + "}"
    return "{" + ", ".join(json.dumps(v) for v in value) + "}"


def run(plugin, body, variables=None) -> dict:
    default_variables, rdns_lists, _ = PLUGINS.get(plugin, ({}, {}, ""))
    variables = variables or default_variables
    script = HARNESS + f"""
local P = load_plugin("{CORE / plugin / (plugin + '.lua')}")
local function make()
    local lists = {lua_table(rdns_lists)}
    local all = {{}}
    for _, kind in ipairs({{ "IP", "RDNS", "ASN", "USER_AGENT", "URI", "IGNORE_IP", "IGNORE_RDNS", "IGNORE_ASN", "IGNORE_USER_AGENT", "IGNORE_URI" }}) do
        all[kind] = lists[kind] or {{}}
    end
    return new_plugin(P, {{ {', '.join(f'{k} = {lua_value(v)}' for k, v in variables.items())} }}, all)
end
""" + body
    result = subprocess.run([str(LUA), "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "@@JSON@@" in result.stdout, result.stdout
    return json.loads(result.stdout.split("@@JSON@@", 1)[1])


def verdict_of(plugin):
    return PLUGINS[plugin][2]


EMIT = 'emit(string.format(\'{"cached":%s,"calls":%d,"rdns_errors":%d,"rdns_infos":%d}\', "[" .. table.concat((function() local t = {} for _, v in ipairs(cached_ip_verdicts()) do t[#t + 1] = string.format("%q", v) end return t end)(), ",") .. "]", RDNS_CALLS, rdns_error_logs("ERR"), rdns_error_logs("INFO")))'


@pytest.mark.parametrize("plugin", sorted(PLUGINS))
def test_resolver_failure_leaves_the_verdict_uncached_and_is_asked_again(plugin):
    out = run(
        plugin,
        f"""
RDNS = {{ false, 'timeout' }}
local p = make()
p:access()
p:access()
{EMIT}
""",
    )
    assert out["cached"] == [], f"{plugin} cached a verdict taken without the rDNS check: {out['cached']}"
    assert out["calls"] == 2, "the next request must ask again"
    assert out["rdns_errors"] == 2


# blacklist: a failed forward confirmation only matters when a deny entry matched (see the tests below).
@pytest.mark.parametrize("plugin", ["whitelist", "greylist", "antibot"])
def test_failed_forward_confirmation_leaves_the_verdict_uncached(plugin):
    out = run(
        plugin,
        f"""
RDNS = {{ {{ 'bot.example.com' }}, 'success' }}
FWD = {{ nil, nil, true }}
local p = make()
p:access()
{EMIT}
""",
    )
    assert out["cached"] == [], f"{plugin} cached a verdict whose forward confirmation failed: {out['cached']}"


@pytest.mark.parametrize("plugin", sorted(PLUGINS))
def test_a_complete_negative_check_is_still_cached(plugin):
    out = run(
        plugin,
        f"""
RDNS = {{ {{ 'bot.example.com' }}, 'success' }}
FWD = {{ nil, nil, false }}
local p = make()
p:access()
p:access()
{EMIT}
""",
    )
    assert out["cached"] == [verdict_of(plugin)]
    assert out["calls"] == 1, "a complete verdict is cached: the second request must not look up rDNS"


@pytest.mark.parametrize("plugin", sorted(PLUGINS))
def test_remembered_resolver_failure_is_logged_below_error(plugin):
    out = run(
        plugin,
        f"""
RDNS = {{ false, 'timeout', true }}
local p = make()
p:access()
{EMIT}
""",
    )
    assert out["rdns_errors"] == 0, "a failure remembered from an earlier request is not an error again"
    assert out["rdns_infos"] == 1
    assert out["cached"] == []


@pytest.mark.parametrize("plugin", ["whitelist", "greylist", "antibot"])
def test_confirmed_suffix_is_still_granted_and_cached(plugin):
    out = run(
        plugin,
        f"""
RDNS = {{ {{ 'bot.example.com' }}, 'success' }}
FWD = {{ '.example.com', 'bot.example.com', false }}
local p = make()
p:access()
{EMIT}
""",
    )
    assert len(out["cached"]) == 1 and out["cached"][0].startswith("rDNS ")


def test_blacklisted_rdns_with_unconfirmable_ignore_is_denied_but_not_cached():
    # RDNS deny list matches; IGNORE_RDNS could not be confirmed (forward lookup failed): the client stays denied, the
    # verdict is incomplete and is asked again.
    out = run(
        "blacklist",
        f"""
RDNS = {{ {{ 'bot.evil.test' }}, 'success' }}
FWD = {{ nil, nil, true }}
local p = make()
p.lists.RDNS = {{ '.evil.test' }}
local r = p:access()
{EMIT}
""",
    )
    assert out["cached"] == []


def test_blacklisted_rdns_with_a_complete_check_is_denied_and_cached():
    out = run(
        "blacklist",
        f"""
RDNS = {{ {{ 'bot.evil.test' }}, 'success' }}
FWD = {{ nil, nil, false }}
local p = make()
p.lists.RDNS = {{ '.evil.test' }}
local r = p:access()
assert(r.status == 403, 'denied')
{EMIT}
""",
    )
    assert out["cached"] == ["rDNS .evil.test"]


def test_blacklisted_rdns_with_unconfirmable_ignore_is_still_denied():
    out = run(
        "blacklist",
        """
RDNS = { { 'bot.evil.test' }, 'success' }
FWD = { nil, nil, true }
local p = make()
p.lists.RDNS = { '.evil.test' }
local r = p:access()
emit(string.format('{"status":%s}', tostring(r.status)))
""",
    )
    assert out["status"] == 403


# --- 2f206bfea: a list setting missing from the configuration must not crash the plugin -----------------


@pytest.mark.parametrize(
    "plugin,missing",
    [
        ("whitelist", "WHITELIST_ASN"),
        ("greylist", "GREYLIST_URI"),
        ("blacklist", "BLACKLIST_IGNORE_ASN"),
    ],
)
def test_missing_list_setting_does_not_crash_initialize(plugin, missing):
    prefix = plugin.upper()
    out = run(
        plugin,
        f"""
ngx.get_phase = function() return "access" end
VARIABLES = {{ USE_{prefix} = "yes" }}
for _, kind in ipairs({{ "IP", "RDNS", "ASN", "USER_AGENT", "URI", "IGNORE_IP", "IGNORE_RDNS", "IGNORE_ASN", "IGNORE_USER_AGENT", "IGNORE_URI" }}) do
    VARIABLES["{prefix}_" .. kind] = "192.0.2.1"
end
VARIABLES["{missing}"] = nil
STORED = {{}}
local self = setmetatable({{ ctx = {{ bw = {{ server_name = "www.example.com" }} }}, is_needed = function() return true end,
    load_header_rules = function() return {{}} end, log_throttled = function() end }}, P)
P.initialize(self, self.ctx)
emit(string.format('{{"lists":%d}}', #self.lists.IP))
""",
    )
    assert out["lists"] == 1, "the other settings are still read"


# --- dnsbl: a provider failure remembered by utils is not logged as an error again ------------------------

DNSBL_VARIABLES = {"USE_DNSBL": "yes", "DNSBL_LIST": "a.bl b.bl"}

DNSBL_EMIT = (
    'emit(string.format(\'{"errors":%d,"infos":%d,"cached":%d,"msg":%q}\', '
    "(function() local n = 0 for _, l in ipairs(LOGS) do if l[1] == 'ERR' and l[2]:find('sending DNS request', 1, true) then n = n + 1 end end return n end)(), "
    "(function() local n = 0 for _, l in ipairs(LOGS) do if l[1] == 'INFO' and l[2]:find('sending DNS request', 1, true) then n = n + 1 end end return n end)(), "
    "(function() local n = 0 for _ in pairs(CACHE) do n = n + 1 end return n end)(), r.msg))"
)


def test_dnsbl_remembered_provider_failure_is_logged_below_error_and_not_cached():
    out = run(
        "dnsbl",
        f"""
GETIPS = function(name)
    if name:find("a.bl", 1, true) then return false, "timeout", true end
    return {{}}, "success"
end
local p = make()
local r = p:access()
{DNSBL_EMIT}
""",
        DNSBL_VARIABLES,
    )
    assert out["errors"] == 0 and out["infos"] == 1
    assert out["cached"] == 0, "a provider that failed proves nothing: no clean verdict is cached"
    assert out["msg"] == "IP is not in DNSBL"


def test_dnsbl_fresh_provider_failure_is_still_an_error():
    out = run(
        "dnsbl",
        f"""
GETIPS = function(name)
    if name:find("a.bl", 1, true) then return false, "timeout" end
    return {{}}, "success"
end
local p = make()
local r = p:access()
{DNSBL_EMIT}
""",
        DNSBL_VARIABLES,
    )
    assert out["errors"] == 1 and out["infos"] == 0 and out["cached"] == 0


def test_dnsbl_clean_answers_from_every_provider_are_cached():
    out = run(
        "dnsbl",
        f"""
local p = make()
local r = p:access()
{DNSBL_EMIT}
""",
        DNSBL_VARIABLES,
    )
    assert out["errors"] == 0 and out["cached"] == 1


def test_dnsbl_listed_client_is_denied_even_when_another_provider_failed():
    out = run(
        "dnsbl",
        """
GETIPS = function(name)
    if name:find("a.bl", 1, true) then return false, "timeout", true end
    return { "127.0.0.2" }, "success"
end
local p = make()
local r = p:access()
emit(string.format('{"status":%s,"msg":%q}', tostring(r.status), r.msg))
""",
        DNSBL_VARIABLES,
    )
    assert out["status"] == 403 and out["msg"] == "IP is blacklisted by b.bl"


def test_dnsbl_startup_probe_logs_a_remembered_failure_below_error():
    out = run(
        "dnsbl",
        f"""
GETIPS = function() return false, "timeout", true end
local p = make()
local r = p:init_worker()
{DNSBL_EMIT.replace("r.msg", "tostring(r.msg)")}
""",
        DNSBL_VARIABLES,
    )
    assert out["errors"] == 0 and out["infos"] == 2
