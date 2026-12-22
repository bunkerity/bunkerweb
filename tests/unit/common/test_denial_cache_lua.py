"""A failed verdict-cache write must never discard a denial."""

import pytest

from test_core_lua_regressions import CORE, LUA, _lua, run

pytestmark = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")


@pytest.mark.parametrize("phase", ["access", "preread"])
@pytest.mark.parametrize("cache_fails", [False, True])
@pytest.mark.parametrize("policy", ["whitelist_deny", "blacklist_deny", "whitelist_allow", "blacklist_allow", "local_allow"])
def test_country_cache_write_preserves_verdict(phase, cache_fails, policy):
    denied = policy.endswith("deny")
    whitelist = "CN" if policy == "whitelist_deny" else "FR" if policy == "whitelist_allow" else ""
    blacklist = "FR" if policy == "blacklist_deny" else "CN" if not whitelist else ""
    run(f"""
variables.WHITELIST_COUNTRY, variables.BLACKLIST_COUNTRY = '{whitelist}', '{blacklist}'
ctx.bw.country = 'FR'
ctx.bw.ip_is_global = {str(policy != 'local_allow').lower()}
local country = dofile({_lua(str(CORE / 'country/country.lua'))})
local p = country:new(ctx)
local writes = 0
p.cachestore_local = {{
    get = function() return true, nil end,
    set = function(_, key, value, ttl)
        writes = writes + 1
        assert(key == 'plugin_country_example.com/1.2.3.4' and ttl == 86400)
        local verdict = require('cjson').decode(value)
        assert(verdict.result == '{'ko' if denied else 'ok'}')
        assert(verdict.country == '{'unknown' if policy == 'local_allow' else 'FR'}')
        return {str(not cache_fails).lower()}, 'no memory'
    end,
}}
local result = p:{phase}()
assert(writes == 1, 'verdict cache write must be attempted')
assert(result.status == {'403' if denied else 'nil'}, 'country verdict lost after cache write')
assert(result.ret == {str(denied or not cache_fails).lower()})
assert((metrics.failed_country or 0) == {int(denied)})
if {str(denied).lower()} then
    assert(result.data.id == 'country' and result.data.country == 'FR')
end
if {str(cache_fails and denied).lower()} then
    assert(#logs == 1 and logs[1]:find('no memory', 1, true), 'cache error must be logged')
elseif {str(cache_fails).lower()} then
    assert(result.msg:find('no memory', 1, true), 'allow verdict must report cache error')
else
    assert(#logs == 0)
end
""")


@pytest.mark.parametrize("phase", ["access", "preread"])
@pytest.mark.parametrize("cache_fails", [False, True])
@pytest.mark.parametrize("denied", [False, True])
def test_dnsbl_cache_write_preserves_verdict(phase, cache_fails, denied):
    run(f"""
package.loaded['resty.ipmatcher'] = {{}}
package.loaded['resty.dns.resolver'] = {{arpa_str = function() return '4.3.2.1.in-addr.arpa' end}}
variables.USE_DNSBL, variables.DNSBL_LIST = 'yes', 'bl.example.org'
local queries, writes = 0, 0
utils.get_ips = function(name)
    assert(name == '4.3.2.1.bl.example.org')
    queries = queries + 1
    return {{{"'127.0.0.2'" if denied else ''}}}
end
local dnsbl = dofile({_lua(str(CORE / 'dnsbl/dnsbl.lua'))})
local p = setmetatable({{ctx = ctx, variables = variables, logger = logger}}, {{__index = dnsbl}})
p.cachestore_local = {{
    get = function() return true, nil end,
    set = function(_, key, value, ttl)
        writes = writes + 1
        assert(key == 'plugin_dnsbl_example.com|1.2.3.4' and ttl == 86400)
        assert(value == '{'bl.example.org' if denied else 'ok'}')
        return {str(not cache_fails).lower()}, 'no memory'
    end,
}}
local result = p:{phase}()
assert(queries == 1 and writes == 1, 'DNS verdict must reach cache write')
assert(result.status == {'403' if denied else 'nil'}, 'DNSBL verdict lost after cache write')
assert(result.ret == {str(denied or not cache_fails).lower()})
assert((metrics.failed_dnsbl or 0) == {int(denied)})
if {str(denied).lower()} then
    assert(result.data.id == 'dnsbl' and result.data.dnsbl == 'bl.example.org')
end
if {str(cache_fails and denied).lower()} then
    assert(#logs == 1 and logs[1]:find('no memory', 1, true), 'cache error must be logged')
elseif {str(cache_fails).lower()} then
    assert(result.msg:find('no memory', 1, true), 'allow verdict must report cache error')
else
    assert(#logs == 0)
end
""")


@pytest.mark.parametrize("phase", ["access", "preread"])
@pytest.mark.parametrize("cache_fails", [False, True])
@pytest.mark.parametrize("denied", [False, True])
def test_reversescan_cache_write_preserves_verdict(phase, cache_fails, denied):
    run(f"""
variables.USE_REVERSE_SCAN = 'yes'
variables.REVERSE_SCAN_PORTS, variables.REVERSE_SCAN_TIMEOUT = '8080', '1s'
local connects, writes = 0, 0
ngx.socket.tcp = function() return {{
    settimeout = function() end,
    connect = function(_, ip, port)
        assert(ip == '1.2.3.4' and port == 8080)
        connects = connects + 1
        return {str(denied).lower()}, 'connection refused'
    end,
    close = function() end,
}} end
local reversescan = dofile({_lua(str(CORE / 'reversescan/reversescan.lua'))})
local p = reversescan:new(ctx)
p.cachestore = {{
    get = function() return true, nil end,
    set = function(_, key, value, ttl)
        writes = writes + 1
        assert(key == 'plugin_reverse_scan_1.2.3.4:8080' and ttl == 86400)
        assert(value == '{'open' if denied else 'close'}')
        return {str(not cache_fails).lower()}, 'no memory'
    end,
}}
local result = p:{phase}()
assert(connects == 1 and writes == 1, 'scan verdict must reach cache write')
assert(result.status == {'403' if denied else 'nil'}, 'reverse scan verdict lost after cache write')
assert(result.ret)
assert((metrics.failed_8080 or 0) == {int(denied)})
assert(#logs == {int(cache_fails)})
if {str(cache_fails).lower()} then
    assert(logs[1]:find('no memory', 1, true), 'cache error must be logged')
end
""")
