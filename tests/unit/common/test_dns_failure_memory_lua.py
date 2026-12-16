"""The DNS failure memory seen from the plugins.

``get_rdns``, ``get_ips`` and ``rdns_forward_confirmed`` are the shipped functions of ``utils.lua`` (copied out of
the file), running under the real whitelist, greylist, blacklist and antibot with the resolver, the cachestore and the
``dns_failures`` shared dict stubbed. ``DNS_CLOCK`` drives the dict expiry; ``PTR_CALLS`` and ``FWD_CALLS`` count what
reached the resolver. The IPv4-only ipmatcher double of the plugin harness limits these tests to IPv4 clients: the
IPv6 families are covered in ``test_resume_rdns.py`` and ``test_utils_net_bans_coverage_lua.py``.
"""

import json
import re

import pytest
from _lua_plugin_helpers import CORE, LUA, ROOT, build_script, last_json, run_lua, to_lua  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

UTILS = ROOT / "src/bw/lua/bunkerweb/utils.lua"
SERVER = "www.example.com"
HELPERS = ("dns_failure_ttl", "get_dns_failure", "remember_dns_failure", "remember_dns_partial")
WHITELIST = CORE / "whitelist" / "whitelist.lua"
GREYLIST = CORE / "greylist" / "greylist.lua"
BLACKLIST = CORE / "blacklist" / "blacklist.lua"
ANTIBOT = CORE / "antibot" / "antibot.lua"

DNS_LUA = r"""
package.path = __BW_LUA__ .. "/?.lua;" .. package.path
package.loaded["resty.env"] = { set = function() end }
DNS_CLOCK, DNS_ENTRIES, DNS_CACHE = 0, {}, {}
PTRS, FWD, FWD_CALLS, PTR_CALLS = {}, {}, {}, 0
PTR_DOWN, FWD_DOWN = false, false
do
    local utils = package.loaded["bunkerweb.utils"]
    local ip_key = require("bunkerweb.ipaddr").key
    local ipmatcher_new = package.loaded["resty.ipmatcher"].new
    local encode, decode = json.encode, json.decode
    local ERR, WARN, INFO = ngx.ERR, ngx.WARN, ngx.INFO
    local logger = { log = function(_, level, msg) LOGS[#LOGS + 1] = { level, msg } end }
    local resolver = { new = function()
        return {
            TYPE_A = 1, TYPE_AAAA = 28,
            query = function(_, name, options)
                FWD_CALLS[#FWD_CALLS + 1] = name
                if FWD_DOWN then return nil, "timeout" end
                local address = FWD[options.qtype]
                if not address then return {} end
                return { { address = address } }
            end,
            reverse_query = function()
                PTR_CALLS = PTR_CALLS + 1
                if PTR_DOWN then return nil, "timeout" end
                local answers = {}
                for _, ptr in ipairs(PTRS) do answers[#answers + 1] = { ptrdname = ptr } end
                return answers
            end,
        }
    end }
    local dns_failures = {
        get = function(_, key)
            local entry = DNS_ENTRIES[key]
            if entry and entry.expires > DNS_CLOCK then return entry.value end
        end,
        add = function(_, key, value, ttl)
            local entry = DNS_ENTRIES[key]
            if entry and entry.expires > DNS_CLOCK then return false, "exists" end
            DNS_ENTRIES[key] = { value = value, ttl = ttl, expires = DNS_CLOCK + ttl }
            return true
        end,
        set = function(_, key, value, ttl)
            DNS_ENTRIES[key] = { value = value, ttl = ttl, expires = DNS_CLOCK + ttl }
            return true
        end,
    }
    utils.new_cachestore = function()
        return {
            get = function(_, key) return true, DNS_CACHE[key] end,
            set = function(_, key, value, ttl) assert(ttl == 3600); DNS_CACHE[key] = value; return true end,
        }
    end
    utils.get_resolvers = function() return { "127.0.0.1" } end
    local get_variable = utils.get_variable
    utils.get_variable = function(name, ...)
        if name == "USE_IPV6" then return "no", "success" end
        if name == "DNS_FAILURE_CACHE_TIME" then return nil, "not found" end
        return get_variable(name, ...)
    end
__CODE__
end
"""


def dns_preamble():
    text = UTILS.read_text()

    def source(signature):
        match = re.search(rf"^{re.escape(signature)}.*?^end$", text, re.M | re.S)
        assert match, signature
        return match.group(0)

    code = "\n".join(
        [source(f"local function {name}(") for name in HELPERS]
        + [source(f"utils.{name} = function") for name in ("get_rdns", "get_ips", "rdns_forward_confirmed")]
    )
    return DNS_LUA.replace("__BW_LUA__", json.dumps(str(ROOT / "src/bw/lua"))).replace("__CODE__", code)


def run(module, body, preamble=""):
    return last_json(run_lua(build_script(module, body, preamble=preamble + dns_preamble())))


def kinds(prefix, names, **overrides):
    return {f"{prefix}_{name}": "" for name in names} | overrides


def levels(logs, text):
    return [level for level, msg in logs if text in msg]


WL_KINDS = ("IP", "RDNS", "ASN", "USER_AGENT", "URI")
BL_KINDS = ("IP", "RDNS", "ASN", "USER_AGENT", "URI", "IGNORE_IP", "IGNORE_RDNS", "IGNORE_ASN", "IGNORE_USER_AGENT", "IGNORE_URI")


def stored(names, **lists):
    return {name: lists.get(name, []) for name in names}


WL_SETUP = f"""
VARIABLES = {to_lua({"USE_WHITELIST": "yes", "WHITELIST_RDNS_GLOBAL": "no"} | kinds("WHITELIST", WL_KINDS))}
STORE["plugin_whitelist_lists_{SERVER}"] = {to_lua(stored(WL_KINDS, RDNS=[".trusted.example"]))}
PTRS = {{ "bot.trusted.example" }}
"""
GL_SETUP = f"""
VARIABLES = {to_lua({"USE_GREYLIST": "yes", "GREYLIST_RDNS_GLOBAL": "no"} | kinds("GREYLIST", WL_KINDS[:5]))}
STORE["plugin_greylist_lists_{SERVER}"] = {to_lua(stored(WL_KINDS, RDNS=[".good.example"]))}
PTRS = {{ "crawler.good.example" }}
"""
BL_SETUP = f"""
VARIABLES = {to_lua({"USE_BLACKLIST": "yes", "BLACKLIST_RDNS_GLOBAL": "no"} | kinds("BLACKLIST", BL_KINDS))}
STORE["plugin_blacklist_lists_{SERVER}"] = {to_lua(stored(BL_KINDS, RDNS=[".example"], IGNORE_RDNS=[".good.example"]))}
PTRS = {{ "crawler.good.example" }}
"""


def test_whitelist_does_not_cache_a_negative_verdict_after_a_failed_forward_lookup():
    out = run(
        WHITELIST,
        WL_SETUP + f"""
local KEY = "plugin_whitelist:{SERVER}/ip/1.2.3.4"
FWD_DOWN = true
local first = new_plugin(PLUGIN):access()
local after_outage = CACHE[KEY]
local second = new_plugin(PLUGIN):access()
local calls = {{ptr = PTR_CALLS, forward = #FWD_CALLS}}
FWD_DOWN = false
FWD[1] = "1.2.3.4"
DNS_CLOCK = 61
local third = new_plugin(PLUGIN):access()
emit({{ first = summary(first), after_outage = after_outage, calls = calls, third = summary(third), cached = CACHE[KEY], logs = LOGS }})
""",
    )
    assert out["first"] == {"ret": True, "msg": "not whitelisted"}
    assert out.get("after_outage") is None, "a failed forward lookup must not cache a negative verdict for a day"
    assert out["calls"] == {"ptr": 1, "forward": 1}, "the PTR is cached and the forward failure is remembered"
    assert out["third"] == {"ret": True, "msg": "IP is whitelisted (info : rDNS .trusted.example)", "status": "OK"}
    assert out["cached"] == "rDNS .trusted.example"
    assert levels(out["logs"], "forward check") == ["ERR", "INFO"]


def test_whitelist_still_caches_a_mismatch_when_the_forward_lookup_completed():
    out = run(
        WHITELIST,
        WL_SETUP + f"""
FWD[1] = "9.9.9.9"
local first = new_plugin(PLUGIN):access()
emit({{ first = summary(first), cached = CACHE["plugin_whitelist:{SERVER}/ip/1.2.3.4"] }})
""",
    )
    assert out["first"] == {"ret": True, "msg": "not whitelisted"}
    assert out["cached"] == "ok"


def test_greylist_does_not_cache_a_negative_verdict_after_a_failed_forward_lookup():
    out = run(
        GREYLIST,
        GL_SETUP + f"""
local KEY = "plugin_greylist_{SERVER}ip1.2.3.4"
FWD_DOWN = true
local first = new_plugin(PLUGIN):access()
local after_outage = CACHE[KEY]
FWD_DOWN = false
FWD[1] = "1.2.3.4"
DNS_CLOCK = 61
local second = new_plugin(PLUGIN):access()
emit({{ first = summary(first), after_outage = after_outage, second = summary(second), cached = CACHE[KEY], logs = LOGS }})
""",
    )
    assert out["first"]["status"] == 403 and out["first"]["msg"] == "not in greylist"
    assert out.get("after_outage") is None, "a failed forward lookup must not cache the denial for a day"
    assert out["second"].get("status") is None and out["second"]["msg"] == "IP is in greylist"
    assert out["cached"] == "rDNS .good.example"
    assert levels(out["logs"], "forward check") == ["ERR"]


def test_blacklist_denies_but_does_not_cache_when_the_ignore_suffix_could_not_be_confirmed():
    out = run(
        BLACKLIST,
        BL_SETUP + f"""
local KEY = "plugin_blacklist_{SERVER}ip1.2.3.4"
FWD_DOWN = true
local first = new_plugin(PLUGIN):access()
local after_outage = CACHE[KEY]
FWD_DOWN = false
FWD[1] = "1.2.3.4"
DNS_CLOCK = 61
local second = new_plugin(PLUGIN):access()
emit({{ first = summary(first), after_outage = after_outage, second = summary(second), cached = CACHE[KEY] }})
""",
    )
    assert out["first"]["status"] == 403, "an unconfirmed ignore never rescues the client"
    assert out["first"]["msg"] == "IP is blacklisted (info : rDNS .example)"
    assert out.get("after_outage") is None, "the deny taken on an incomplete check is not cached"
    assert out["second"].get("status") is None, "once confirmed, the ignore rescues the client"
    assert out["cached"] == "ok"


def test_blacklist_still_caches_a_deny_when_the_forward_lookup_completed_with_a_mismatch():
    out = run(
        BLACKLIST,
        BL_SETUP + f"""
FWD[1] = "9.9.9.9"
local first = new_plugin(PLUGIN):access()
emit({{ first = summary(first), cached = CACHE["plugin_blacklist_{SERVER}ip1.2.3.4"] }})
""",
    )
    assert out["first"]["status"] == 403
    assert out["cached"] == "rDNS .example"


ANTIBOT_SETUP = """
VARIABLES.ANTIBOT_IGNORE_RDNS = ".good.example"
PTRS = { "crawler.good.example" }
"""


def run_antibot(body):
    from test_antibot_request_coverage_lua import PREAMBLE  # type: ignore

    return run(ANTIBOT, body, preamble=PREAMBLE)


def test_antibot_does_not_cache_a_negative_verdict_after_a_failed_forward_lookup():
    out = run_antibot(ANTIBOT_SETUP + """
FWD_DOWN = true
local first = new_plugin(PLUGIN, { ip_is_global = true, uri = "/page", request_uri = "/page" })
local first_result = first:access()
local KEY = first:kind_to_ele("IP")
local _, after_outage = first:is_in_cache(KEY)
FWD_DOWN = false
FWD[1] = "1.2.3.4"
DNS_CLOCK = 61
local second = new_plugin(PLUGIN, { ip_is_global = true, uri = "/page", request_uri = "/page" })
local second_result = second:access()
local _, cached = second:is_in_cache(KEY)
emit({ first = first_result, after_outage = after_outage, second = second_result, cached = cached, logs = LOGS })
""")
    assert "redirect" in out["first"]
    assert out.get("after_outage") is None, "a failed forward lookup must not cache the challenge decision for a day"
    assert out["second"]["msg"] == "IP is ignored (info : rDNS .good.example)"
    assert out["cached"] == "rDNS .good.example"
    assert levels(out["logs"], "forward check") == ["ERR"]


@pytest.mark.parametrize("plugin", ["whitelist", "greylist", "blacklist", "antibot"])
def test_a_remembered_rdns_failure_logs_info_in_the_plugins(plugin):
    if plugin == "antibot":
        out = run_antibot(ANTIBOT_SETUP + """
PTR_DOWN = true
local first = new_plugin(PLUGIN, { ip_is_global = true })
first:is_ignored("IP")
local second = new_plugin(PLUGIN, { ip_is_global = true })
second:is_ignored("IP")
emit({ logs = LOGS, ptr = PTR_CALLS })
""")
    else:
        module, setup = {"whitelist": (WHITELIST, WL_SETUP), "greylist": (GREYLIST, GL_SETUP), "blacklist": (BLACKLIST, BL_SETUP)}[plugin]
        out = run(
            module,
            setup + """
PTR_DOWN = true
new_plugin(PLUGIN):access()
new_plugin(PLUGIN):access()
emit({ logs = LOGS, ptr = PTR_CALLS })
""",
        )
    assert out["ptr"] == 1, "the second request must send no PTR query"
    assert levels(out["logs"], "error while getting rdns : ") == ["ERR", "INFO"]


def test_one_ptr_query_serves_whitelist_and_blacklist_during_an_outage():
    out = run(
        WHITELIST,
        WL_SETUP + BL_SETUP.replace("VARIABLES = ", "VARIABLES_BL = ", 1) + f"""
for k, v in pairs(VARIABLES_BL) do VARIABLES[k] = v end
PTR_DOWN = true
local blacklist = dofile({json.dumps(str(BLACKLIST))})
local whitelisted = new_plugin(PLUGIN):access()
local blacklisted = new_plugin(blacklist):access()
emit({{ whitelist = summary(whitelisted), blacklist = summary(blacklisted), ptr = PTR_CALLS, logs = LOGS }})
""",
    )
    assert out["whitelist"]["msg"] == "not whitelisted" and out["blacklist"].get("status") is None
    assert out["ptr"] == 1, "whitelist and blacklist share the one remembered failure"
    assert levels(out["logs"], "error while getting rdns : ") == ["ERR", "INFO"]


@pytest.mark.parametrize("conf, name", [("http.conf", "dns_failures"), ("stream.conf", "dns_failures_stream")])
def test_the_templates_declare_the_dict_that_utils_looks_up(conf, name):
    assert re.search(rf"^lua_shared_dict {name} 4m;$", (ROOT / "src/common/confs" / conf).read_text(), re.M)
    assert f'"{name}"' in UTILS.read_text()


@pytest.mark.parametrize(
    "value, valid",
    [("1", True), ("60", True), ("999", True), ("1000", True), ("3599", True), ("3600", True)]
    + [(v, False) for v in ("", "0", "3601", "4000", "01", "1.5", "-5", "abc", "60 ")],
)
def test_the_setting_is_global_defaults_to_60_and_accepts_1_to_3600(value, valid):
    setting = json.loads((ROOT / "src/common/settings.json").read_text())["DNS_FAILURE_CACHE_TIME"]
    assert (setting["context"], setting["default"], setting["type"]) == ("global", "60", "text")
    assert setting["label"] and setting["help"] and setting["id"] == "dns-failure-cache-time"
    assert bool(re.match(setting["regex"], value)) is valid
