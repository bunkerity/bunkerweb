"""DNS failure handling of ``utils.get_rdns`` / ``get_ips`` / ``rdns_forward_confirmed`` (dev be59940aa + 0443a5652).

A resolver that times out, answers SERVFAIL or REFUSED has not said "no record". The whitelist,
greylist, blacklist and antibot checks decide on those answers, so a failure must

* never be cached as an empty PTR / empty address list (the old code kept it for an hour);
* be remembered briefly (``DNS_FAILURE_CACHE_TIME``) so an outage costs one query, not one per request;
* reach the caller as a failure (``false`` plus the error, and ``true`` as third value when it was
  only remembered), and a lookup where one record type failed must be reported as incomplete.

The shipped functions are extracted from ``utils.lua`` and run under plain Lua with the resolver, the
cachestore and the failure dict replaced by doubles: request-path proof, not live DNS proof.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
UTILS = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "utils.lua"
LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")


def _extract(pattern):
    match = re.search(pattern, UTILS.read_text(encoding="utf-8"), re.M | re.S)
    return match.group(0) if match else None


def _shipped():
    parts = []
    # Failure-memory helpers: absent on a tree that does not remember failures yet.
    for name in ("dns_failure_ttl", "get_dns_failure", "remember_dns_failure", "remember_dns_partial"):
        src = _extract(rf"^local function {name}\(.*?^end$")
        if src:
            parts.append(src)
    export = _extract(r"^utils\.get_dns_failure_ttl = dns_failure_ttl$")
    if export:
        parts.append(export)
    for name in ("get_rdns", "get_ips", "rdns_forward_confirmed"):
        src = _extract(rf"^utils\.{name} = function\(.*?^end$")
        assert src, f"utils.{name} is gone"
        parts.append(src)
    return "\n".join(parts)


PREAMBLE = r"""
package.path = "__LUAPATH__/?.lua;" .. package.path
local ERR, WARN, INFO = "ERR", "WARN", "INFO"
local ip_key = require("bunkerweb.ipaddr").key
local utils = {}
logs, queries, cache, cache_sets = {}, {}, {}, {}
local logger = { log = function(_, level, message) logs[#logs + 1] = { level, message } end }

local blobs = {}
local function encode(value) blobs[#blobs + 1] = value; return "json:" .. #blobs end
local function decode(key) return blobs[tonumber(key:sub(6))] end

local cachestore = {
    get = function(_, key) return true, cache[key] end,
    set = function(_, key, value, ttl) cache[key] = value; cache_sets[key] = ttl; return true end,
}
utils.new_cachestore = function() return cachestore end

-- Node-local dict of remembered failures (ngx.shared.dns_failures): add() is atomic and refuses a live key.
fail_store, fail_ttls = {}, {}
local dns_failures = nil
if __MEMORY__ then
    dns_failures = {
        get = function(_, key) return fail_store[key] end,
        add = function(_, key, value, ttl)
            if fail_store[key] ~= nil then return false, "exists" end
            fail_store[key] = value; fail_ttls[key] = ttl
            return true
        end,
    }
end
function expire_failures() fail_store, fail_ttls = {}, {} ; if dns_failures then dns_failures.get = function(_, k) return fail_store[k] end end end

vars = { USE_IPV6 = "no" }
utils.get_variable = function(name) if vars[name] ~= nil then return vars[name], "success" end return nil, "not found" end
utils.get_resolvers = function()
    if plan.resolvers_error then return nil, plan.resolvers_error end
    return { "127.0.0.1" }
end

-- plan.PTR / plan.A / plan.AAAA: "timeout" | { errcode = n, errstr = s } | { "address", ... }
plan = { PTR = {}, A = { "192.0.2.1" }, AAAA = { "2001:db8::1" } }
local function answer(spec)
    if spec == "timeout" then return nil, "timeout" end
    if spec.errcode then return { errcode = spec.errcode, errstr = spec.errstr } end
    local out = {}
    for _, value in ipairs(spec) do out[#out + 1] = { address = value, ptrdname = value } end
    return out
end
local resolver = { new = function()
    return {
        TYPE_A = 1, TYPE_AAAA = 28,
        query = function(_, fqdn, options)
            local qtype = options.qtype == 28 and "AAAA" or "A"
            queries[#queries + 1] = qtype .. ":" .. fqdn
            return answer(plan[qtype])
        end,
        reverse_query = function(_, ip)
            queries[#queries + 1] = "PTR:" .. ip
            return answer(plan.PTR)
        end,
    }
end }

-- Matcher double: exact equality after ip_key canonicalisation.
local function ipmatcher_new(values)
    return { match = function(_, address)
        for _, value in ipairs(values) do
            if ip_key(value) == ip_key(address) then return true end
        end
        return false
    end }
end
"""


def run(body, memory=True):
    source = PREAMBLE.replace("__LUAPATH__", str(ROOT / "src/bw/lua")).replace("__MEMORY__", "true" if memory else "false") + "\n" + _shipped() + "\n" + body
    result = subprocess.run([LUA, "-"], input=source, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


CLIENT = "192.0.2.50"
CLIENT6 = "2001:db8::1"


# --- reverse lookups -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "spec",
    ['"timeout"', "{ errcode = 2, errstr = 'server failure' }", "{ errcode = 5, errstr = 'refused' }"],
    ids=["timeout", "servfail", "refused"],
)
def test_resolver_failure_is_not_a_missing_ptr_and_is_never_cached(spec):
    run(f"""
plan.PTR = {spec}
local ptrs, err = utils.get_rdns('{CLIENT}', nil, true)
assert(ptrs == false, 'a resolver failure must come back as a failure, not as an empty PTR list')
assert(type(err) == 'string')
assert(next(cache) == nil, 'a resolver failure must never be written to the cachestore')
-- the failure ends: the next lookup asks again and caches the real answer
expire_failures()
plan.PTR = {{ 'bot.example.com' }}
local again = utils.get_rdns('{CLIENT}', nil, true)
assert(again and again[1] == 'bot.example.com', 'recovery must be visible once the failure memory ended')
assert(cache['rdns_{CLIENT}'] ~= nil)
""")


def test_nxdomain_on_a_reverse_lookup_is_a_real_negative_answer_and_is_cached():
    run(f"""
plan.PTR = {{ errcode = 3, errstr = 'name error' }}
local ptrs, err = utils.get_rdns('{CLIENT}', nil, true)
assert(type(ptrs) == 'table' and #ptrs == 0, 'NXDOMAIN means no PTR record')
assert(cache['rdns_{CLIENT}'] ~= nil, 'a negative answer is cached')
assert(cache_sets['rdns_{CLIENT}'] == 3600)
local n = #queries
utils.get_rdns('{CLIENT}', nil, true)
assert(#queries == n, 'the cached negative answer must avoid a second query')
""")


def test_resolver_setup_failure_is_a_failure():
    run(f"""
plan.resolvers_error = 'no resolver configured'
local ptrs, err = utils.get_rdns('{CLIENT}', nil, true)
assert(ptrs == false and err == 'no resolver configured')
assert(next(cache) == nil)
""")


def test_reverse_failure_is_remembered_so_an_outage_costs_one_query():
    run(f"""
plan.PTR = 'timeout'
local ptrs, err, remembered = utils.get_rdns('{CLIENT}', nil, true)
assert(ptrs == false and not remembered, 'the first failure is a fresh one')
assert(#queries == 1)
local warns = 0
for _, l in ipairs(logs) do if l[1] == WARN then warns = warns + 1 end end
assert(warns == 1, 'the failure is logged once')
for _ = 1, 5 do
    local p, e, r = utils.get_rdns('{CLIENT}', nil, true)
    assert(p == false and e == err and r == true, 'a remembered failure is still a failure, flagged as remembered')
end
assert(#queries == 1, 'no query while the failure is remembered')
for _, l in ipairs(logs) do if l[1] == WARN then warns = warns - 1 end end
assert(warns == 0, 'a remembered failure must not be logged again')
-- another client is not affected
plan.PTR = {{ 'bot.example.com' }}
assert(utils.get_rdns('192.0.2.77', nil, true)[1] == 'bot.example.com')
-- the memory ends: ask again
expire_failures()
utils.get_rdns('{CLIENT}', nil, true)
assert(#queries == 3)
""")


def test_without_the_failure_dict_lookups_still_report_failures():
    run(
        f"""
plan.PTR = 'timeout'
local ptrs, err, remembered = utils.get_rdns('{CLIENT}', nil, true)
assert(ptrs == false and err and not remembered)
utils.get_rdns('{CLIENT}', nil, true)
assert(#queries == 2, 'without the dict an older template behaves as before the memory: it asks again')
assert(next(cache) == nil)
""",
        memory=False,
    )


# --- failure time setting --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [(None, 60), ("30", 30), ("1", 1), ("3600", 3600), ("0", 60), ("3601", 60), ("abc", 60), ("1.5", 60), ("-5", 60), ("", 60)],
)
def test_failure_cache_time_setting(value, expected):
    lua_value = "nil" if value is None else f'"{value}"'
    run(f"vars.DNS_FAILURE_CACHE_TIME = {lua_value}\nassert(utils.get_dns_failure_ttl() == {expected}, tostring(utils.get_dns_failure_ttl()))")


def test_failure_is_remembered_for_the_configured_time():
    run(f"""
vars.DNS_FAILURE_CACHE_TIME = '15'
plan.PTR = 'timeout'
utils.get_rdns('{CLIENT}', nil, true)
assert(fail_ttls['rdns_{CLIENT}'] == 15, tostring(fail_ttls['rdns_{CLIENT}']))
""")


# --- forward lookups -------------------------------------------------------------------------------------


def test_failed_forward_lookup_is_a_failure_remembered_briefly_and_never_cached():
    run("""
plan.A = 'timeout'
local ips, err, remembered = utils.get_ips('bot.example.com', false, nil, true)
assert(ips == false and type(err) == 'string' and not remembered)
assert(next(cache) == nil)
local n = #queries
local ips2, err2, remembered2 = utils.get_ips('bot.example.com', false, nil, true)
assert(ips2 == false and err2 == err and remembered2 == true)
assert(#queries == n, 'no query while the failure is remembered')
local errors = 0
for _, l in ipairs(logs) do if l[1] == ERR then errors = errors + 1 end end
assert(errors == 1, 'the failing call logs it once, got ' .. errors)
""")


def test_partial_answer_is_reported_and_never_enters_the_cachestore():
    # IPv6 client: AAAA is the family that proves it. A answered, AAAA timed out.
    run("""
plan.AAAA = 'timeout'
local ips, err, remembered, failed = utils.get_ips('bot.example.com', nil, nil, true, true)
assert(type(ips) == 'table' and ips[1] == '192.0.2.1', 'the answered family is returned')
assert(failed and failed.AAAA == true and not failed.A, 'the failed family is named')
assert(next(cache) == nil, 'a partial answer must not live an hour in the cachestore')
local n = #queries
local ips2, _, remembered2, failed2 = utils.get_ips('bot.example.com', nil, nil, true, true)
assert(ips2[1] == '192.0.2.1' and remembered2 == true and failed2.AAAA == true)
assert(#queries == n, 'the partial answer is remembered briefly: no new query')
assert(next(cache) == nil)
-- once the memory ended and both families answer, the full answer is cached
expire_failures()
plan.AAAA = { '2001:db8::1' }
local full, _, _, failed3 = utils.get_ips('bot.example.com', nil, nil, true, true)
assert(#full == 2 and failed3 == nil)
assert(cache['dns_46_bot.example.com'] ~= nil)
""")


def test_complete_answers_and_nxdomain_keep_their_hour_in_the_cachestore():
    run("""
plan.A = { errcode = 3, errstr = 'name error' }
local ips, _, remembered, failed = utils.get_ips('gone.example.com', false, nil, true)
assert(type(ips) == 'table' and #ips == 0 and not remembered and not failed)
assert(cache_sets['dns_4_gone.example.com'] == 3600)
plan.A = { '192.0.2.1' }
local ok = utils.get_ips('bot.example.com', false, nil, true)
assert(ok[1] == '192.0.2.1' and cache_sets['dns_4_bot.example.com'] == 3600)
""")


# --- forward-confirmed reverse DNS -----------------------------------------------------------------------


def test_forward_confirmation_reports_a_failed_forward_lookup_as_incomplete():
    run(f"""
plan.A = 'timeout'
local suffix, rdns, forward_failed = utils.rdns_forward_confirmed({{ 'bot.example.com' }}, {{ '.example.com' }}, nil, '{CLIENT}', logger)
assert(suffix == nil and rdns == nil)
assert(forward_failed == true, 'a failed forward lookup leaves the check incomplete, not "no match"')
""")


def test_forward_confirmation_of_the_clients_own_family_failing_is_not_a_spoof():
    # IPv6 client; AAAA failed, A answered with another address. That proves nothing about the client.
    run(f"""
plan.AAAA = 'timeout'
local suffix, _, forward_failed = utils.rdns_forward_confirmed({{ 'bot.example.com' }}, {{ '.example.com' }}, nil, '{CLIENT6}', logger)
assert(suffix == nil and forward_failed == true)
for _, l in ipairs(logs) do
    assert(not l[2]:find('spoof', 1, true), 'a failed AAAA lookup must not be reported as a spoofed name')
end
""")


def test_forward_confirmation_other_family_failing_still_flags_a_real_spoof():
    # IPv6 client; AAAA answered (another address), only A failed: the client's family answered and does not match.
    run(f"""
plan.A = 'timeout'
plan.AAAA = {{ '2001:db8::99' }}
local suffix, _, forward_failed = utils.rdns_forward_confirmed({{ 'bot.example.com' }}, {{ '.example.com' }}, nil, '{CLIENT6}', logger)
assert(suffix == nil and not forward_failed)
local spoof = false
for _, l in ipairs(logs) do if l[2]:find('spoof', 1, true) then spoof = true end end
assert(spoof, 'a mismatch on the client family is a possible spoof')
""")


def test_forward_confirmation_success_and_spoof_are_unchanged():
    run(f"""
plan.A = {{ '{CLIENT}' }}
local suffix, rdns, forward_failed = utils.rdns_forward_confirmed({{ 'bot.example.com' }}, {{ '.example.com' }}, nil, '{CLIENT}', logger)
assert(suffix == '.example.com' and rdns == 'bot.example.com' and not forward_failed)
plan.A = {{ '192.0.2.99' }}
expire_failures(); cache = {{}}
local s, _, ff = utils.rdns_forward_confirmed({{ 'bot.example.com' }}, {{ '.example.com' }}, nil, '{CLIENT}', logger)
assert(s == nil and not ff, 'a real mismatch is a refusal, not an incomplete check')
""")


def test_remembered_forward_failure_is_logged_below_error():
    run(f"""
plan.A = 'timeout'
utils.rdns_forward_confirmed({{ 'bot.example.com' }}, {{ '.example.com' }}, nil, '{CLIENT}', logger)
logs = {{}}
utils.rdns_forward_confirmed({{ 'bot.example.com' }}, {{ '.example.com' }}, nil, '{CLIENT}', logger)
assert(#logs >= 1)
for _, l in ipairs(logs) do
    assert(l[1] ~= ERR, 'a failure remembered from an earlier request must not be logged as an error again')
end
""")
