"""Run shipped DNS functions and callers in Lua with resolver/cache/ipmatcher doubles.

The matcher double models canonical address equality using Python's ipaddress;
this is request-path proof, not OpenResty/FFI or live DNS integration proof.
"""

import ipaddress
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
UTILS = ROOT / "src/bw/lua/bunkerweb/utils.lua"
LUA = shutil.which("lua") or shutil.which("luajit") or "/usr/local/bin/lua"
pytestmark = pytest.mark.skipif(not Path(LUA).exists(), reason="Lua interpreter unavailable")


def function_source(path, signature):
    match = re.search(rf"^{re.escape(signature)}.*?^end$", path.read_text(), re.M | re.S)
    assert match, signature
    return match.group(0)


PREAMBLE = r"""
local utils, cache, encoded, queries, logs = {}, {}, {}, {}, {}
local ERR, WARN, INFO = 'ERR', 'WARN', 'INFO'
local ip_key = require('bunkerweb.ipaddr').key
local logger = {log = function(_, level, message) table.insert(logs, {level, message}) end}
local use_ipv6, setup_error, query_error = 'no', false, false
local negative_answer, reverse_answer, failure_ttl_setting, fail_qtype
local reverse_calls = 0
local ipv4, ipv6 = '192.0.2.1', '2001:db8::1'
local ptrs = {'bot.example.com'}
local function encode(value)
    local key = 'json:' .. (#encoded + 1)
    encoded[#encoded + 1] = value
    return key
end
local function decode(key) return encoded[tonumber(key:sub(6))] end
local cachestore = {
    get = function(_, key) return true, cache[key] end,
    set = function(_, key, value, ttl) assert(ttl == 3600); cache[key] = value; return true end,
}
utils.new_cachestore = function() return cachestore end
utils.get_variable = function(name)
    if name == 'USE_IPV6' then return use_ipv6 end
    assert(name == 'DNS_FAILURE_CACHE_TIME', name)
    if failure_ttl_setting == nil then return nil, 'not found' end
    return failure_ttl_setting, 'success'
end
-- Stand-in for the dns_failures shared dict: a controllable clock, atomic add, expiry on read.
local clock, dict_error, dict_hide_get, dict_entries = 0, nil, false, {}
local dns_failures = {
    get = function(_, key)
        local entry = dict_entries[key]
        if not dict_hide_get and entry and entry.expires > clock then return entry.value end
    end,
    add = function(_, key, value, ttl)
        if dict_error then return nil, dict_error end
        local entry = dict_entries[key]
        if entry and entry.expires > clock then return false, 'exists' end
        dict_entries[key] = {value = value, ttl = ttl, expires = clock + ttl}
        return true
    end,
    set = function(_, key, value, ttl)
        if dict_error then return nil, dict_error end
        dict_entries[key] = {value = value, ttl = ttl, expires = clock + ttl}
        return true
    end,
}
utils.get_resolvers = function()
    if setup_error then return nil, 'resolver unavailable' end
    return {'127.0.0.1'}
end
local resolver = {new = function()
    return {
        TYPE_A = 1, TYPE_AAAA = 28,
        query = function(_, fqdn, options)
            table.insert(queries, {fqdn, options.qtype})
            if query_error or fail_qtype == options.qtype then return nil, 'timeout' end
            if negative_answer then return negative_answer end
            local address = options.qtype == 28 and ipv6 or ipv4
            if not address then return {} end
            return {{address = address}}
        end,
        reverse_query = function()
            reverse_calls = reverse_calls + 1
            if query_error then return nil, 'timeout' end
            if reverse_answer then return reverse_answer end
            local answers = {}
            for _, ptr in ipairs(ptrs) do table.insert(answers, {ptrdname = ptr}) end
            return answers
        end,
    }
end}
local canonical = __CANONICAL__
local matcher_error, match_error = false, false
local function ipmatcher_new(values)
    if matcher_error then return nil, 'invalid address' end
    return {match = function(_, address)
        if match_error then return nil, 'invalid client' end
        for _, value in ipairs(values) do
            if (canonical[value] or value) == (canonical[address] or address) then return true end
        end
        return false
    end}
end
local ipmatcher = {new = ipmatcher_new}
local ngx = {ERR = ERR}
local ctx = {bw = {remote_addr = '2001:0DB8:0000:0000:0000:0000:0000:0001', ip_is_global = true}}
"""


HELPERS = ("dns_failure_ttl", "get_dns_failure", "remember_dns_failure", "remember_dns_partial")


def run_lua(tmp_path, body):
    addresses = ["2001:db8::1", "2001:0DB8:0000:0000:0000:0000:0000:0001", "2001:db8::2", "192.0.2.1", "192.0.2.2"]
    mapping = "{" + ",".join(f"[{json.dumps(ip)}]={json.dumps(str(ipaddress.ip_address(ip)))}" for ip in addresses) + "}"
    source = PREAMBLE.replace("__CANONICAL__", mapping)
    for name in HELPERS:
        source += "\n" + function_source(UTILS, f"local function {name}(")
    for name in ("get_rdns", "get_ips", "rdns_forward_confirmed"):
        source += "\n" + function_source(UTILS, f"utils.{name} = function")
    script = tmp_path / "rdns.lua"
    script.write_text(source + "\n" + body)
    result = subprocess.run([LUA, str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("client", ["2001:db8::1", "2001:0DB8:0000:0000:0000:0000:0000:0001", "192.0.2.1"])
@pytest.mark.parametrize("setting", ["yes", "no"])
def test_forward_confirmed_address(tmp_path, client, setting):
    run_lua(
        tmp_path, f"use_ipv6 = '{setting}'\nassert(utils.rdns_forward_confirmed(ptrs, {{'.example.com'}}, ctx, {json.dumps(client)}, logger) == '.example.com')"
    )


@pytest.mark.parametrize("first_force", [False, True])
def test_family_cache_isolation(tmp_path, first_force):
    forced = str(first_force).lower()
    run_lua(
        tmp_path,
        f"""
local first = utils.get_ips('bot.example.com', false, ctx, true, {forced})
local second = utils.get_ips('bot.example.com', false, ctx, true, not {forced})
assert(#first == ({forced} and 2 or 1), 'wrong initial family')
assert(#second == ({forced} and 1 or 2), 'cross-family cache contamination')
assert(#queries == 3)
utils.get_ips('bot.example.com', false, ctx, true, {forced})
assert(#queries == 3, 'cache miss')
""",
    )


def test_setting_change_selects_family_cache(tmp_path):
    run_lua(
        tmp_path,
        """
assert(#utils.get_ips('bot.example.com', nil, ctx, true) == 1)
use_ipv6 = 'yes'
assert(#utils.get_ips('bot.example.com', nil, ctx, true) == 2)
assert(#utils.get_ips('bot.example.com', false, ctx, true) == 1, 'DNSBL must stay A-only')
assert(#queries == 3)
""",
    )


@pytest.mark.parametrize(
    "failure", ["ipv4 = '192.0.2.2'; ipv6 = '2001:db8::2'", "query_error = true", "setup_error = true", "matcher_error = true", "match_error = true"]
)
def test_spoof_and_failures_do_not_grant(tmp_path, failure):
    run_lua(tmp_path, failure + "\nassert(utils.rdns_forward_confirmed(ptrs, {'.example.com'}, ctx, ctx.bw.remote_addr, logger) == nil)")


@pytest.mark.parametrize("negative_answer", ["{}", "{errcode = 3, errstr = 'name error'}"], ids=["empty", "nxdomain"])
def test_negative_dns_cache_is_family_specific(tmp_path, negative_answer):
    run_lua(
        tmp_path,
        f"negative_answer = {negative_answer}\n"
        + """
assert(#utils.get_ips('bot.example.com', false, ctx, true) == 0)
assert(#queries == 1)
negative_answer = nil
assert(#utils.get_ips('bot.example.com', false, ctx, true) == 0)
assert(#queries == 1, 'negative A cache must avoid another query')
assert(utils.rdns_forward_confirmed(ptrs, {'.example.com'}, ctx, ctx.bw.remote_addr, logger) == '.example.com')
assert(#queries == 3, 'negative A cache must not suppress AAAA')
cache = {}; queries = {}
"""
        + f"negative_answer = {negative_answer}\n"
        + """
assert(#utils.get_ips('bot.example.com', nil, ctx, true, true) == 0)
negative_answer = nil
assert(#utils.get_ips('bot.example.com', nil, ctx, true, true) == 0)
assert(#queries == 2, 'negative dual-stack cache must avoid another query')
assert(#utils.get_ips('bot.example.com', false, ctx, true) == 1)
assert(#queries == 3, 'negative dual-stack cache must not suppress A-only lookup')
""",
    )


@pytest.mark.parametrize("force_ipv6", [False, True])
def test_dns_timeout_is_remembered_then_retried_after_the_ttl(tmp_path, force_ipv6):
    forced = str(force_ipv6).lower()
    run_lua(
        tmp_path,
        f"""
query_error = true
local ips, err, remembered = utils.get_ips('bot.example.com', false, ctx, true, {forced})
assert(ips == false, 'timeout must return false')
assert(type(err) == 'string' and #err > 0 and remembered == nil)
assert(next(cache) == nil, 'timeout must not write DNS cache')
local sent = #queries
assert(sent == ({forced} and 2 or 1))
local again, again_err, again_remembered = utils.get_ips('bot.example.com', false, ctx, true, {forced})
assert(again == false and again_err == err and again_remembered == true, 'the second call must report the remembered failure')
assert(#queries == sent, 'a remembered failure must send no query')
assert(next(cache) == nil, 'a remembered failure must never reach the cachestore')
query_error = false
assert(utils.get_ips('bot.example.com', false, ctx, true, {forced}) == false, 'recovery inside the TTL stays a failure')
assert(#queries == sent and next(cache) == nil)
clock = 61
assert(#utils.get_ips('bot.example.com', false, ctx, true, {forced}) == ({forced} and 2 or 1))
assert(next(cache) ~= nil, 'recovered answer must be cached')
assert(#queries == sent + ({forced} and 2 or 1), 'after the TTL the lookup must query again')
utils.get_ips('bot.example.com', false, ctx, true, {forced})
assert(#queries == sent + ({forced} and 2 or 1), 'recovered cache must avoid another query')
""",
    )


@pytest.mark.parametrize("first_force", [False, True])
def test_dns_failure_memory_is_per_family_key(tmp_path, first_force):
    forced = str(first_force).lower()
    run_lua(
        tmp_path,
        f"""
query_error = true
utils.get_ips('bot.example.com', false, ctx, true, {forced})
local after_first = #queries
assert(dict_entries['dns_' .. ({forced} and '46_' or '4_') .. 'bot.example.com'], 'the failure must be remembered under its family key')
assert(dict_entries['dns_' .. ({forced} and '4_' or '46_') .. 'bot.example.com'] == nil)
utils.get_ips('bot.example.com', false, ctx, true, not {forced})
assert(#queries > after_first, 'the other family key must not read this memory')
""",
    )


def test_reverse_timeout_is_remembered_then_retried_after_the_ttl(tmp_path):
    run_lua(
        tmp_path,
        """
local key = 'rdns_' .. ip_key(ctx.bw.remote_addr)
query_error = true
local first, err, remembered = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(first == false and err == 'timeout' and remembered == nil)
assert(next(cache) == nil, 'timeout must not write rDNS cache')
assert(dict_entries[key] and dict_entries[key].ttl == 60, 'the failure must be remembered for 60 s by default')
local again, again_err, again_remembered = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(again == false and again_err == 'timeout' and again_remembered == true, 'second call must report the remembered failure')
assert(reverse_calls == 1, 'second call must send no query')
query_error = false
local within = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(within == false and reverse_calls == 1, 'recovery inside the TTL stays a failure')
assert(next(cache) == nil, 'the outage must never become a "no PTR" answer')
clock = 61
assert(#utils.get_rdns(ctx.bw.remote_addr, ctx, true) == 1, 'after the TTL the PTR comes back')
assert(reverse_calls == 2)
assert(cache[key] ~= nil, 'recovered answer must be cached (the stub asserts the 3600 s TTL)')
""",
    )


@pytest.mark.parametrize("answer", ["{errcode = 2, errstr = 'server failure'}", "{errcode = 5}"], ids=["servfail", "refused-no-errstr"])
def test_reverse_resolver_error_is_remembered_not_cached(tmp_path, answer):
    run_lua(
        tmp_path,
        f"""
reverse_answer = {answer}
local ptrs_out, err = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(ptrs_out == false, 'resolver error must return false')
assert(type(err) == 'string' and #err > 0)
assert(next(cache) == nil, 'resolver error must not write rDNS cache')
local again, again_err, remembered = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(again == false and again_err == err and remembered == true and reverse_calls == 1)
""",
    )


def test_reverse_setup_failure_is_remembered(tmp_path):
    run_lua(
        tmp_path,
        """
setup_error = true
local first, err = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(first == false and err == 'resolver unavailable')
setup_error = false
local again, again_err, remembered = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(again == false and again_err == 'resolver unavailable' and remembered == true and reverse_calls == 0)
""",
    )


@pytest.mark.parametrize("setting, ttl", [("'30'", 30), ("'3600'", 3600), ("nil", 60), ("'abc'", 60), ("'0'", 60), ("'4000'", 60), ("'1.5'", 60), ("'-5'", 60)])
def test_failure_memory_time_comes_from_the_setting_or_falls_back_to_60(tmp_path, setting, ttl):
    run_lua(
        tmp_path,
        f"""
failure_ttl_setting = {setting}
query_error = true
utils.get_rdns(ctx.bw.remote_addr, ctx, true)
local entry = dict_entries['rdns_' .. ip_key(ctx.bw.remote_addr)]
assert(entry, 'the failure must be remembered')
assert(entry.ttl == {ttl}, 'memory time ' .. tostring(entry.ttl))
""",
    )


def test_remembered_error_is_cut_to_200_bytes(tmp_path):
    run_lua(
        tmp_path,
        """
reverse_answer = {errcode = 2, errstr = string.rep('x', 500)}
local _, err = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(#err == 500, 'the first call returns the original error')
local _, again = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(#again == 200 and again == err:sub(1, 200))
""",
    )


def test_one_warning_per_key_and_none_when_another_request_recorded_it_first(tmp_path):
    run_lua(
        tmp_path,
        """
local function warnings()
    local n = 0
    for _, entry in ipairs(logs) do if entry[1] == 'WARN' then n = n + 1 end end
    return n
end
query_error = true
utils.get_rdns(ctx.bw.remote_addr, ctx, true)
utils.get_rdns(ctx.bw.remote_addr, ctx, true)
utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(warnings() == 1, 'only the call that records the failure warns')
-- a concurrent cold request started its query before the first failure was recorded: its add() loses
dict_hide_get = true
assert(utils.get_rdns(ctx.bw.remote_addr, ctx, true) == false)
assert(reverse_calls == 2 and warnings() == 1, 'the loser of the atomic add must not warn')
""",
    )


def test_a_full_failure_dict_still_returns_the_failure_and_logs_once(tmp_path):
    run_lua(
        tmp_path,
        """
dict_error = 'no memory'
query_error = true
local ok, result = pcall(utils.get_rdns, ctx.bw.remote_addr, ctx, true)
assert(ok and result == false, 'no error may be raised')
assert(#logs == 1 and logs[1][1] == 'ERR' and logs[1][2]:find('no memory', 1, true), 'one ERR line')
assert(next(dict_entries) == nil and next(cache) == nil)
assert(utils.get_rdns(ctx.bw.remote_addr, ctx, true) == false and reverse_calls == 2, 'nothing was remembered')
""",
    )


def test_without_the_failure_dict_a_failure_is_retried_like_before(tmp_path):
    run_lua(
        tmp_path,
        """
dns_failures = nil
query_error = true
assert(utils.get_rdns(ctx.bw.remote_addr, ctx, true) == false)
local _, _, remembered = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(remembered == nil and reverse_calls == 2, 'no dict: one query per call')
local warnings = 0
for _, entry in ipairs(logs) do if entry[1] == 'WARN' then warnings = warnings + 1 end end
assert(warnings == 2, 'no dict: every failure warns')
assert(utils.get_ips('bot.example.com', false, ctx, true) == false and utils.get_ips('bot.example.com', false, ctx, true) == false)
assert(#queries == 2)
""",
    )


@pytest.mark.parametrize(
    "client, qtype, ipv6_setting",
    [("2001:db8::1", 28, "no"), ("192.0.2.1", 1, "yes"), ("192.0.2.1", 1, "no")],
    ids=["ipv6-client-AAAA-failed", "ipv4-client-A-failed-dual-stack", "ipv4-client-A-failed-single-stack"],
)
def test_forward_confirmation_is_incomplete_when_the_clients_family_failed(tmp_path, client, qtype, ipv6_setting):
    run_lua(
        tmp_path,
        f"""
use_ipv6 = {json.dumps(ipv6_setting)}
fail_qtype = {qtype}
local function confirm() return utils.rdns_forward_confirmed(ptrs, {{'.example.com'}}, ctx, {json.dumps(client)}, logger) end
local suffix, name, incomplete = confirm()
assert(suffix == nil and name == nil and incomplete == true, 'a failed lookup of the client family is no verdict')
local sent = #queries
suffix, name, incomplete = confirm()
assert(suffix == nil and incomplete == true, 'the remembered lookup must stay incomplete')
assert(#queries == sent, 'the second call must send no query')
assert(next(cache) == nil, 'a partial or failed answer must never reach the cachestore')
for _, entry in ipairs(logs) do assert(not entry[2]:find('may spoof', 1, true), 'incomplete is not a spoof') end
""",
    )


@pytest.mark.parametrize(
    "client, qtype, ipv6_setting, address",
    [("192.0.2.1", 28, "yes", "ipv4"), ("2001:db8::1", 1, "no", "ipv6")],
    ids=["ipv4-client-AAAA-failed", "ipv6-client-A-failed"],
)
def test_forward_confirmation_is_kept_when_only_the_other_family_failed(tmp_path, client, qtype, ipv6_setting, address):
    run_lua(
        tmp_path,
        f"""
use_ipv6 = {json.dumps(ipv6_setting)}
fail_qtype = {qtype}
local function confirm() return utils.rdns_forward_confirmed(ptrs, {{'.example.com'}}, ctx, {json.dumps(client)}, logger) end
assert(confirm() == '.example.com', 'the relevant family answered: confirmed')
local sent = #queries
assert(confirm() == '.example.com' and #queries == sent, 'and confirmed again from the remembered answer')
-- the relevant family answered with another address: a real mismatch, a cacheable negative
{address} = '198.51.100.9'
clock = 61
local suffix, name, incomplete = confirm()
assert(suffix == nil and name == nil and not incomplete, 'a mismatch with the relevant family answered stays a negative verdict')
""",
    )


def test_a_recovered_dual_stack_answer_is_cached_for_an_hour(tmp_path):
    run_lua(
        tmp_path,
        """
use_ipv6 = 'yes'
fail_qtype = 28
local ips, _, _, failed = utils.get_ips('bot.example.com', nil, ctx, true)
assert(#ips == 1 and failed and failed.AAAA == true, 'the partial answer reports its failed family')
assert(next(cache) == nil, 'a partial answer never reaches the cachestore')
local remembered_ips, _, remembered, remembered_failed = utils.get_ips('bot.example.com', nil, ctx, true)
assert(remembered == true and remembered_failed and remembered_failed.AAAA == true, 'the partial answer is remembered')
assert(#remembered_ips == 1 and #queries == 2, 'the second call sends no query')
fail_qtype = nil
clock = 61
assert(#utils.get_ips('bot.example.com', nil, ctx, true) == 2)
assert(cache['dns_46_bot.example.com'] ~= nil, 'the complete answer is cached (the stub asserts the 3600 s TTL)')
assert(utils.rdns_forward_confirmed(ptrs, {'.example.com'}, ctx, ipv4, logger) == '.example.com')
""",
    )


def test_without_the_failure_dict_a_partial_answer_is_never_cached(tmp_path):
    # Rewritten (L49): this used to pin the old behaviour, a partial answer cached for an hour when the dict is absent.
    # That let the first caller see the failed family while the next cache hit lost it.
    run_lua(
        tmp_path,
        """
dns_failures = nil
use_ipv6 = 'yes'
fail_qtype = 28
for _ = 1, 2 do
    local ips, _, remembered, failed = utils.get_ips('bot.example.com', nil, ctx, true)
    assert(#ips == 1 and remembered == nil and failed and failed.AAAA == true, 'every call reports the failed family')
end
assert(next(cache) == nil, 'a partial answer never reaches the cachestore, dict or no dict')
assert(#queries == 4, 'with no dict each call queries again')
assert(select(3, utils.rdns_forward_confirmed(ptrs, {'.example.com'}, ctx, ctx.bw.remote_addr, logger)) == true)
""",
    )


def test_the_loser_of_the_atomic_add_does_not_log_the_query_errors(tmp_path):
    run_lua(
        tmp_path,
        """
local function errors()
    local n = 0
    for _, entry in ipairs(logs) do if entry[1] == 'ERR' then n = n + 1 end end
    return n
end
-- a full failure: the call that records it logs, the one that lost the add does not
query_error = true
assert(utils.get_ips('a.example.com', false, ctx, true) == false)
assert(errors() == 1, 'the winner logs once')
dict_hide_get = true
assert(utils.get_ips('a.example.com', false, ctx, true) == false)
assert(#queries == 2 and errors() == 1, 'a concurrent cold miss that lost the add must not log')
-- a partial answer: same rule
query_error, dict_hide_get, clock = false, false, 0
use_ipv6 = 'yes'
fail_qtype = 28
local before = errors()
utils.get_ips('b.example.com', nil, ctx, true)
assert(errors() == before + 1, 'the winner of a partial answer logs once')
dict_hide_get = true
utils.get_ips('b.example.com', nil, ctx, true)
assert(errors() == before + 1, 'the loser of a partial answer must not log')
""",
    )


def test_a_failed_forward_lookup_is_incomplete_and_logs_info_once_remembered(tmp_path):
    run_lua(
        tmp_path,
        """
query_error = true
local function confirm() return utils.rdns_forward_confirmed(ptrs, {'.example.com'}, ctx, ctx.bw.remote_addr, logger) end
local suffix, name, incomplete = confirm()
assert(suffix == nil and name == nil and incomplete == true)
confirm()
local levels = {}
for _, entry in ipairs(logs) do
    if entry[2]:find('forward check', 1, true) then levels[#levels + 1] = entry[1] end
end
assert(table.concat(levels, ',') == 'ERR,INFO', table.concat(levels, ','))
assert(select(3, utils.rdns_forward_confirmed(nil, {'.example.com'}, ctx, ctx.bw.remote_addr, logger)) == nil)
""",
    )


@pytest.mark.parametrize("answer", ["{}", "{errcode = 3, errstr = 'name error'}"], ids=["empty", "nxdomain"])
def test_reverse_negative_answer_is_cached(tmp_path, answer):
    run_lua(
        tmp_path,
        f"""
reverse_answer = {answer}
local first = utils.get_rdns(ctx.bw.remote_addr, ctx, true)
assert(type(first) == 'table' and #first == 0)
assert(next(cache) ~= nil, 'negative answer must be cached')
reverse_answer = nil
assert(#utils.get_rdns(ctx.bw.remote_addr, ctx, true) == 0, 'negative answer must stay cached')
""",
    )
