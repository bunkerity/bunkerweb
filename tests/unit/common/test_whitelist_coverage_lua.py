"""Whitelist criteria, cached decisions and initialization against the real Lua module."""

import pytest
from _lua_plugin_helpers import CORE, LUA, run_module, to_lua

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")
MODULE = CORE / "whitelist" / "whitelist.lua"
SERVER = "www.example.com"
KINDS = ("IP", "RDNS", "ASN", "USER_AGENT", "URI")
PREAMBLE = r"""
ENV = {}
package.loaded["resty.env"] = { set = function(k, v) ENV[k] = v end }
IPM_CALLS, REGEX_CALLS = 0, 0
local ipmatcher = package.loaded["resty.ipmatcher"]
local ipmatcher_new = ipmatcher.new
ipmatcher.new = function(...) IPM_CALLS = IPM_CALLS + 1 return ipmatcher_new(...) end
local utils = package.loaded["bunkerweb.utils"]
local regex_match = utils.regex_match
utils.regex_match = function(...) REGEX_CALLS = REGEX_CALLS + 1 return regex_match(...) end
"""
SETUP = "VARIABLES = " + to_lua({"USE_WHITELIST": "yes", "WHITELIST_RDNS_GLOBAL": "no", **{f"WHITELIST_{k}": "" for k in KINDS}})


def run(body, *, fs_root=None, preamble=""):
    return run_module(MODULE, SETUP + "\n" + body, fs_root=fs_root, preamble=PREAMBLE + preamble)


def access(lists=None, *, context=None, setup="", method="access"):
    return run(f"""
STORE["plugin_whitelist_lists_{SERVER}"] = {to_lua(lists or {})}
{setup}
local p = new_plugin(PLUGIN, {to_lua(context or {})})
local r = p:{method}()
emit({{ result = summary(r), flags = {{ ngx.var.is_whitelisted, p.ctx.bw.is_whitelisted, ENV.is_whitelisted }},
        metrics = METRICS, cache = CACHE, ttl = CACHE_TTL, logs = LOGS,
        calls = {{ rdns = RDNS_CALLS or 0, asn = ASN_CALLS or 0, ipm = IPM_CALLS, regex = REGEX_CALLS }} }})
""")


def test_service_and_criterion_have_separate_cache_key_fields():
    out = run("""
for _, name in ipairs({ "app", "appuat.example.com" }) do
    local p = new_plugin(PLUGIN, { server_name = name, http_user_agent = "monitor" })
    p:add_to_cache(p:kind_to_ele("UA"), name)
    assert(select(2, p:is_in_cache(p:kind_to_ele("UA"))) == name)
end
emit(CACHE)
""")
    assert out == {f"plugin_whitelist:{name}/ua/monitor": name for name in ("app", "appuat.example.com")}


@pytest.mark.parametrize(
    "lists,context,setup,info",
    [
        ({"IP": ["1.2.3.0/24"]}, {}, "", "IP is whitelisted (info : ip)"),
        ({"URI": ["^/health"]}, {"uri": "/health/live"}, "", "URI is whitelisted (info : URI ^/health)"),
        ({"USER_AGENT": ["Monitor"]}, {"http_user_agent": "Monitor/1"}, "", "UA is whitelisted (info : UA Monitor)"),
        ({"RDNS": [".trusted.example"]}, {}, 'RDNS = { "bot.trusted.example" }; FCRDNS = true', "IP is whitelisted (info : rDNS .trusted.example)"),
        ({"ASN": ["64496"]}, {"ip_is_global": True}, "ASN = 64496", "IP is whitelisted (info : ASN 64496)"),
    ],
)
def test_each_matching_criterion_grants_and_caches_only_its_verdict(lists, context, setup, info):
    out = access(lists, context=context, setup=setup)
    assert out["result"] == {"ret": True, "msg": info, "status": "OK"}
    assert out["flags"] == ["yes", "yes", "yes"]
    assert out["metrics"] == {"passed_whitelist": 1}
    assert out["ttl"] == 86400
    assert any(value != "ok" for value in out["cache"].values())


@pytest.mark.parametrize(
    "lists,context,setup",
    [
        ({"IP": ["1.2.4.0/24"]}, {}, ""),
        ({"URI": ["^/health"], "USER_AGENT": ["Monitor"]}, {"http_user_agent": "curl"}, ""),
        ({"RDNS": [".trusted.example"]}, {}, 'RDNS = { "bot.trusted.example" }; FCRDNS = false'),
        ({"RDNS": [".trusted.example"]}, {}, 'VARIABLES.WHITELIST_RDNS_GLOBAL = "yes"; RDNS = { "bot.trusted.example" }; FCRDNS = true'),
        ({"ASN": ["64496"]}, {"ip_is_global": False}, "ASN = 64496"),
        ({"ASN": ["64496"]}, {"ip_is_global": True}, "ASN = 64511"),
    ],
)
def test_nonmatching_or_unconfirmed_criteria_never_grant(lists, context, setup):
    out = access(lists, context=context, setup=setup)
    assert out["result"] == {"ret": True, "msg": "not whitelisted"}
    assert out["metrics"] == {}
    assert all(value == "ok" for value in out["cache"].values())


@pytest.mark.parametrize(
    "lists,context,error",
    [
        ({"IP": ["bad-address"]}, {}, "error while checking if IP is whitelisted : invalid address bad-address"),
        ({}, {"remote_addr": "bad-address"}, "error while checking if IP is whitelisted : invalid client address"),
        ({"RDNS": [".trusted.example"]}, {}, "error while getting rdns : rdns lookup failed"),
        ({"ASN": ["64496"]}, {"ip_is_global": True}, "can't get ASN of IP 1.2.3.4 : asn lookup failed"),
    ],
)
def test_lookup_failures_are_logged_without_granting(lists, context, error):
    out = access(lists, context=context)
    assert out["result"] == {"ret": True, "msg": "not whitelisted"}
    assert ["ERR", error] in out["logs"]
    assert out["metrics"] == {}


def test_an_rdns_outage_is_not_cached_so_the_recovered_lookup_whitelists_the_next_request():
    out = run(f"""
STORE["plugin_whitelist_lists_{SERVER}"] = {{ RDNS = {{ ".trusted.example" }} }}
local KEY = "plugin_whitelist:{SERVER}/ip/1.2.3.4"
FCRDNS = true
RDNS = nil
local first = new_plugin(PLUGIN):access()
local after_outage = CACHE[KEY]
RDNS = {{ "bot.trusted.example" }}
local second = new_plugin(PLUGIN):access()
emit({{ first = summary(first), after_outage = after_outage, second = summary(second), cached = CACHE[KEY] }})
""")
    assert out["first"] == {"ret": True, "msg": "not whitelisted"}
    assert out.get("after_outage") is None
    assert out["second"] == {"ret": True, "msg": "IP is whitelisted (info : rDNS .trusted.example)", "status": "OK"}
    assert out["cached"] == "rDNS .trusted.example"


def test_a_completed_rdns_lookup_without_a_match_is_still_cached_clean():
    out = access({"RDNS": [".trusted.example"]}, setup='RDNS = { "host.other.example" }; FCRDNS = true')
    assert out["cache"][f"plugin_whitelist:{SERVER}/ip/1.2.3.4"] == "ok"


@pytest.mark.parametrize("method", ["set", "access"])
def test_cached_pass_sets_all_three_whitelist_flags(method):
    out = access(setup=f'CACHE["plugin_whitelist:{SERVER}/ip/1.2.3.4"] = "ip"', method=method)
    assert out["flags"] == ["yes", "yes", "yes"]
    assert out["result"]["msg"] == "IP is in cached whitelist (info : ip)"
    assert out["metrics"] == ({"passed_whitelist": 1} if method == "access" else {})


@pytest.mark.parametrize(
    "lists,context,setup,info,cached",
    [
        ({"IP": ["1.2.3.4"]}, {}, "", "IP is whitelisted (info : ip)", "ip/1.2.3.4"),
        ({"IP": ["1.2.3.0/24"]}, {}, "", "IP is whitelisted (info : ip)", "ip/1.2.3.4"),
        ({"URI": ["^/health"]}, {"uri": "/health/live"}, "", "URI is whitelisted (info : URI ^/health)", "uri//health/live"),
        ({"USER_AGENT": ["Monitor"]}, {"http_user_agent": "Monitor/1"}, "", "UA is whitelisted (info : UA Monitor)", "ua/Monitor/1"),
        ({"ASN": ["64496"]}, {"ip_is_global": True}, "ASN = 64496", "IP is whitelisted (info : ASN 64496)", "ip/1.2.3.4"),
    ],
)
def test_set_on_cold_cache_whitelists_without_waiting_for_the_access_phase(lists, context, setup, info, cached):
    # ModSecurity phase 1 reads ENV right after set() and freezes it: the verdict has to exist by then.
    out = access(lists, context=context, setup=setup, method="set")
    assert out["result"] == {"ret": True, "msg": info}
    assert out["flags"] == ["yes", "yes", "yes"]
    assert out["cache"][f"plugin_whitelist:{SERVER}/{cached}"] != "ok"
    assert out["ttl"] == 86400
    assert out["metrics"] == {}  # access() counts the pass once it replays the cache.


@pytest.mark.parametrize(
    "lists,context,setup",
    [
        ({"IP": ["1.2.4.0/24"]}, {}, ""),
        ({"URI": ["^/health"], "USER_AGENT": ["Monitor"]}, {"http_user_agent": "curl"}, ""),
        ({"ASN": ["64496"]}, {"ip_is_global": True}, "ASN = 64511"),
        ({"ASN": ["64496"]}, {"ip_is_global": False}, "ASN = 64496"),
        ({}, {}, ""),
    ],
)
def test_set_on_cold_cache_leaves_other_clients_unwhitelisted_and_uncached(lists, context, setup):
    out = access(lists, context=context, setup=setup, method="set")
    assert out["result"] == {"ret": True, "msg": "not in whitelist cache"}
    assert out["flags"] == ["no", "no", "no"]
    assert out["cache"] == {}  # access() still has to look at rDNS for this client.


def test_set_never_resolves_rdns_and_access_still_applies_it_afterwards():
    out = run(f"""
STORE["plugin_whitelist_lists_{SERVER}"] = {{ RDNS = {{ ".trusted.example" }} }}
RDNS = {{ "bot.trusted.example" }}; FCRDNS = true
local p = new_plugin(PLUGIN)
local s = p:set()
local after_set = {{ ngx.var.is_whitelisted, ENV.is_whitelisted, RDNS_CALLS or 0, next(CACHE) == nil }}
local a = p:access()
emit({{ set = s.msg, after_set = after_set, access = summary(a), flags = {{ ngx.var.is_whitelisted, ENV.is_whitelisted }} }})
""")
    assert out["set"] == "not in whitelist cache"
    assert out["after_set"] == ["no", "no", 0, True]
    assert out["access"] == {"ret": True, "msg": "IP is whitelisted (info : rDNS .trusted.example)", "status": "OK"}
    assert out["flags"] == ["yes", "yes"]


def test_set_then_access_reuses_the_verdict_set_wrote():
    out = run(f"""
STORE["plugin_whitelist_lists_{SERVER}"] = {{ IP = {{ "1.2.3.4" }} }}
local p = new_plugin(PLUGIN)
p:set()
local calls = IPM_CALLS
local a = p:access()
emit({{ access = summary(a), extra_matches = IPM_CALLS - calls }})
""")
    assert out["access"] == {"ret": True, "msg": "IP is in cached whitelist (info : ip)", "status": "OK"}
    assert out["extra_matches"] == 0


def test_cached_decision_does_not_rebuild_lists():
    out = run(
        """
STORE["plugin_whitelist_lists_www.example.com"] = { IP = { "1.2.3.4" } }
CACHE["plugin_whitelist:www.example.com/ip/1.2.3.4"] = "ip"
local result = new_plugin(PLUGIN):access()
emit({ status = result.status, rebuilds = rebuilds })
""",
        preamble="""
local deduplicate = utils.deduplicate_list
local rebuilds = 0
utils.deduplicate_list = function(list)
    rebuilds = rebuilds + 1
    return deduplicate(list)
end
""",
    )
    assert out == {"status": "OK", "rebuilds": 0}


def test_ip_matcher_is_reused_across_requests_and_replaced_with_the_service_list():
    out = run("""
local function load_list(ip)
    PHASE, IS_REQUEST = "init", false
    GETVAR = { SERVER_NAME = "www.example.com", WHITELIST_IP = ip }
    VARIABLES.WHITELIST_IP = ip
    assert(new_plugin(PLUGIN):init().ret)
    PHASE, IS_REQUEST = "access", true
end
load_list("1.2.3.0/24")
local first = new_plugin(PLUGIN)
first:set()
table.insert(first.lists.IP, "9.9.9.9")
local second = new_plugin(PLUGIN, { remote_addr = "9.9.9.9" }):access()
local builds = IPM_CALLS
load_list("9.9.9.0/24")
local old = new_plugin(PLUGIN, { remote_addr = "1.2.3.5" }):access()
local current = new_plugin(PLUGIN, { remote_addr = "9.9.9.8" }):preread()
emit({ first = first.ctx.bw.is_whitelisted, second = second.msg, old = old.msg, current = current.status,
       builds = builds, total = IPM_CALLS })
""")
    assert out["first"] == "yes" and out["second"] == out["old"] == "not whitelisted" and out["current"] == "OK"
    assert (out["builds"], out["total"]) == (1, 2)


@pytest.mark.parametrize("cached", ["ip", "ok"])
def test_set_on_warm_cache_does_no_list_matching(cached):
    out = access(
        {"IP": ["1.2.3.4"], "URI": ["^/"], "USER_AGENT": ["x"]},
        context={"http_user_agent": "x"},
        setup=f'CACHE["plugin_whitelist:{SERVER}/ip/1.2.3.4"] = "{cached}"; CACHE["plugin_whitelist:{SERVER}/ua/" .. "x"] = "ok"; '
        f'CACHE["plugin_whitelist:{SERVER}/uri//"] = "ok"',
        method="set",
    )
    assert out["calls"] == {"rdns": 0, "asn": 0, "ipm": 0, "regex": 0}


def test_set_reports_list_errors_like_access_without_granting():
    out = access({"IP": ["bad-address"]}, method="set")
    assert out["result"]["msg"] == "not in whitelist cache"
    assert ["ERR", "error while checking if IP is whitelisted : invalid address bad-address"] in out["logs"]
    assert out["flags"] == ["no", "no", "no"]


def test_set_keeps_a_cache_write_failure_from_losing_the_verdict():
    out = access({"IP": ["1.2.3.4"]}, setup='CACHE_SET_ERROR = "full"', method="set")
    assert out["flags"] == ["yes", "yes", "yes"]
    assert ["ERR", "error while adding element to cache : full"] in out["logs"]


def test_cached_negative_skips_a_now_matching_ip():
    out = access({"IP": ["1.2.3.4"]}, setup=f'CACHE["plugin_whitelist:{SERVER}/ip/1.2.3.4"] = "ok"')
    assert out["result"]["msg"] == "not whitelisted"
    assert out["metrics"] == {}


def test_cache_read_failure_logs_then_evaluates_lists():
    out = access({"IP": ["1.2.3.4"]}, setup='CACHE_ERROR = "unavailable"')
    assert out["result"]["status"] == "OK"
    assert ["ERR", "error while checking cache : unavailable"] in out["logs"]


def test_cache_write_failure_preserves_positive_decision_and_logs():
    out = access({"IP": ["1.2.3.4"]}, setup='CACHE_SET_ERROR = "full"')
    assert out["result"]["status"] == "OK"
    assert ["ERR", "error while adding element to cache : full"] in out["logs"]
    assert out["cache"] == {}


@pytest.mark.parametrize("method", ["set", "access"])
def test_missing_lists_is_an_error_in_both_request_phases(method):
    out = run(f"""
local p = new_plugin(PLUGIN)
p.lists = nil
emit(summary(p:{method}()))
""")
    assert out == {"ret": False, "msg": "lists is nil"}


def test_set_resets_stale_flags_when_disabled():
    out = run("""
VARIABLES.USE_WHITELIST = "no"
local p = new_plugin(PLUGIN)
ngx.var.is_whitelisted, p.ctx.bw.is_whitelisted, ENV.is_whitelisted = "yes", "yes", "yes"
local r = p:set()
emit({ msg = r.msg, flags = { ngx.var.is_whitelisted, p.ctx.bw.is_whitelisted, ENV.is_whitelisted } })
""")
    assert out == {"msg": "whitelist not activated", "flags": ["no", "no", "no"]}


def test_initialize_copies_deduplicates_and_does_not_mutate_shared_lists():
    out = run(f"""
VARIABLES.WHITELIST_IP = "1.2.3.4 9.9.9.9"
STORE["plugin_whitelist_lists_{SERVER}"] = {{ IP = {{ "1.2.3.4" }} }}
local p = new_plugin(PLUGIN)
local other = new_plugin(PLUGIN)
emit({{ own = p.lists.IP, other = other.lists.IP, shared = STORE["plugin_whitelist_lists_{SERVER}"].IP }})
""")
    assert out == {"own": ["1.2.3.4", "9.9.9.9"], "other": ["1.2.3.4", "9.9.9.9"], "shared": ["1.2.3.4"]}


def test_missing_internalstore_lists_still_applies_manual_setting():
    out = access(setup='STORE = {}; VARIABLES.WHITELIST_IP = "1.2.3.4"')
    assert out["result"]["status"] == "OK"
    assert ["ERR", f"no such key plugin_whitelist_lists_{SERVER}"] in out["logs"]


def test_preread_keeps_the_access_decision():
    assert access({"IP": ["1.2.3.4"]}, method="preread")["result"]["status"] == "OK"


def test_init_merges_active_downloads_and_manual_entries_per_service(tmp_path):
    for server in ("a.example", "b.example"):
        folder = tmp_path / "whitelist" / server
        folder.mkdir(parents=True)
        (folder / "IP.list").write_text("1.2.3.4\n\n1.2.3.4\n", encoding="utf-8")
    out = run(
        """
PHASE, IS_REQUEST = "init", false
local r = new_plugin(PLUGIN):init()
emit({ result = summary(r), store = STORE })
""",
        fs_root=tmp_path,
        preamble="""
local settings = {
    ["a.example"] = { WHITELIST_IP_URLS = "https://example.test/list", WHITELIST_IP = "9.9.9.9 1.2.3.4" },
    ["b.example"] = { WHITELIST_IP_URLS = "", WHITELIST_URI = "^/health" },
}
package.loaded["bunkerweb.utils"].get_variable = function(name, _, context)
    if name == "SERVER_NAME" then return "a.example b.example" end
    return settings[context.bw.server_name][name]
end
""",
    )
    assert out["result"]["ret"] is True
    a = out["store"]["plugin_whitelist_lists_a.example"]
    b = out["store"]["plugin_whitelist_lists_b.example"]
    assert a["IP"] == ["1.2.3.4", "9.9.9.9"]
    assert not b["IP"]  # A retired downloaded file must not grant trust.
    assert b["URI"] == ["^/health"]
    assert out["store"]["plugin_whitelist_header_rules"] == {"name": "WHITELIST_HEADER"}


@pytest.mark.parametrize(
    "setup,msg",
    [
        ("HAS_VARIABLE = false", "init not needed"),
        ("GETVAR = {}", "can't get SERVER_NAME variable : no such variable SERVER_NAME"),
        ('STORE_SET_ERROR = "full"', f"can't store whitelist {SERVER} list into internalstore : full"),
        ('HEADER_RULES_ERROR = "invalid header"', "invalid header"),
    ],
)
def test_init_guards_and_failures(setup, msg):
    out = run(f"""
PHASE, IS_REQUEST = "init", false
GETVAR = {{ SERVER_NAME = "{SERVER}" }}
{setup}
emit(summary(new_plugin(PLUGIN):init()))
""")
    assert out == {"ret": msg == "init not needed", "msg": msg}


def test_a_missing_list_setting_does_not_crash_the_constructor():
    out = access({"IP": ["1.2.3.4"]}, setup="VARIABLES.WHITELIST_IP = nil; VARIABLES.WHITELIST_URI = nil")
    assert out["result"]["status"] == "OK"


# An exempting rule needs both readings of the path to match
READINGS = [
    pytest.param("/public", "/admin/x%2F..%2F..%2Fpublic", False, id="other-reading-not-listed"),
    pytest.param("/public/a/b", "/public/a%2Fb", True, id="both-readings-listed"),
    pytest.param("/public/a", "/public/a", True, id="no-encoded-slash"),
    pytest.param("/admin", "/public/x%2F..%2F..%2Fadmin", False, id="decoded-not-listed"),
]


@pytest.mark.parametrize("method", ["access", "set"])
@pytest.mark.parametrize("uri,request_uri,granted", READINGS)
def test_uri_whitelist_needs_both_readings(method, uri, request_uri, granted):
    out = access({"URI": ["^/public"]}, context={"uri": uri, "request_uri": request_uri}, method=method)
    assert (out["flags"] == ["yes"] * 3) is granted


@pytest.mark.parametrize("order", [("plain", "spelled"), ("spelled", "plain")])
def test_uri_whitelist_cache_keeps_the_two_spellings_apart(order):
    out = run(f"""
STORE["plugin_whitelist_lists_{SERVER}"] = {{ URI = {{ "^/public" }} }}
local requests = {{ plain = "/public", spelled = "/admin/x%2F..%2F..%2Fpublic" }}
local seen = {{}}
for _, name in ipairs({to_lua(list(order) * 2)}) do
    for _, method in ipairs({{ "set", "access", "set" }}) do
        local p = new_plugin(PLUGIN, {{ uri = "/public", request_uri = requests[name] }})
        p[method](p)
        seen[#seen + 1] = name .. ":" .. (p.ctx.bw.is_whitelisted or "no")
    end
end
emit(seen)
""")
    assert set(out) == {"plain:yes", "spelled:no"}


@pytest.mark.parametrize("multisite", ["yes", "no"])
@pytest.mark.parametrize("order", [("plain", "spelled"), ("spelled", "plain")])
def test_the_default_server_reads_the_verdict_of_the_same_spelling(multisite, order):
    conf = (CORE / "whitelist" / "confs" / "default-server-http" / "whitelist.conf").read_text()
    block = conf.split("set_by_lua_block $whitelist_default {", 1)[1].rsplit("}", 1)[0]
    requests = {"plain": "/public", "spelled": "/admin/x%2F..%2F..%2Fpublic"}
    # The service that owns the cache writes its verdict for one spelling, the default server is asked for both
    out = run(f"""
STORE["plugin_whitelist_lists_{SERVER}"] = {{ URI = {{ "^/public" }} }}
local requests = {to_lua(requests)}
local first = new_plugin(PLUGIN, {{ uri = "/public", request_uri = requests[{to_lua(order[0])}] }})
first:set()
package.loaded["bunkerweb.cachestore"] = {{ new = function() return {{ get = function(_, key) return true, CACHE[key] end }} end }}
package.loaded["bunkerweb.datastore"] = {{ new = function() return {{ get = function() return {{ global = {{ SERVER_NAME = "{SERVER}" }} }} end }} end }}
package.loaded["bunkerweb.logger"] = {{ new = function() return {{ log = function() end }} end }}
package.loaded["bunkerweb.utils"].get_variable = function(name) return name == "MULTISITE" and "{multisite}" or "{SERVER}" end
ngx.shared = ngx.shared or {{}}
local seen = {{}}
for _, name in ipairs({to_lua(list(order))}) do
    ngx.var.uri, ngx.var.request_uri, ngx.var.remote_addr, ngx.var.is_whitelisted = "/public", requests[name], "9.9.9.9", "no"
    ;(function()
{block}
    end)()
    seen[name] = ngx.var.is_whitelisted
end
emit(seen)
""")
    # Only the plain spelling has a positive verdict to reuse, and only once it has been seen
    assert out == {"plain": "yes" if order[0] == "plain" else "no", "spelled": "no"}
