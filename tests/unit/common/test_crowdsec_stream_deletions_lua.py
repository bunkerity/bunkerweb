"""A decision deleted in the Local API stops applying at the next stream pull.

The fake answers follow what CrowdSec 1.8.1 does: the stream reports one decision per type, scope and value (the
longest), reports it deleted only when no decision of those three is still active, and keeps one position per
bouncer credential, whatever scenario filters a pull asks with.
"""

import pytest
from _crowdsec_lua_helpers import LUA  # type: ignore

import test_crowdsec_bouncer_stream_coverage_lua as stream  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

# value, an address it covers
TARGETS = [("198.51.100.0/24", "198.51.100.7"), ("200.1.0.0/16", "200.1.2.3"), ("255.255.255.255", "255.255.255.255"), ("2001:db8::/33", "2001:db8::1")]


def run(tmp_path, body, setup=""):
    return stream.run(tmp_path, body, setup=setup)


@pytest.mark.parametrize("value,address", TARGETS)
def test_a_value_deleted_after_its_shorter_decision_was_withheld_is_lifted(tmp_path, value, address):
    scope = "Range" if "/" in value else "Ip"
    # Two decisions on one value: the stream only ever sent the longer one (1). Deleting 1 is not reported while the
    # other is active; deleting the other one (2), which this bouncer never saw, is.
    out = run(
        tmp_path,
        f"""
assert(boot()); stream({{decision(1,'{value}','{scope}','ban','4h')}}); poll()
local before=allowed('{address}')
advance(); stream({{}}, {{decision(2,'{value}','{scope}','ban','-1s')}}); poll()
local after=allowed('{address}')
CACHE.data, CACHE.deadlines = {{}}, {{}}; assert(boot()); RESPONSE={{status=500, body=''}}
emit({{before=before, after=after, restored=allowed('{address}')}})
""",
    )
    assert out["before"]["allowed"] is False
    assert out["after"] == {"allowed": True}
    # nor does the on-disk checkpoint bring it back after a restart with the Local API down
    assert out["restored"]["allowed"] is True


@pytest.mark.parametrize(
    "other,scope",
    [("200.1.2.3/16", "Range"), ("200.1.0.0/24", "Range"), ("200.1.0.7", "Ip")],
    ids=["same network, other value", "narrower range", "address"],
)
def test_a_deletion_leaves_every_other_decision_that_covers_the_address(tmp_path, other, scope):
    out = run(
        tmp_path,
        f"""
assert(boot()); local first=decision(1,'200.1.0.0/16','Range','ban','4h')
stream({{first, decision(2,'{other}','{scope}','ban','4h')}}); poll()
advance(); stream({{}}, {{first}}); poll()
local kept=allowed('200.1.0.7')
advance(); stream({{}}, {{decision(2,'{other}','{scope}','ban','-1s')}}); poll()
emit({{kept=kept, after=allowed('200.1.0.7')}})
""",
    )
    assert out["kept"]["allowed"] is False
    assert out["after"] == {"allowed": True}


# One Local API, its stream position kept per credential: `new` is what was added after it, `deleted` what expired
# since that credential's last pull, unless the pull is a full one.
LAPI = r"""
local rows, position, pulled = {}, {}, {}
STARTUPS = {}
function add(id, value) rows[#rows+1] = {id=id, value=value} end
function delete(id) for _, row in ipairs(rows) do if row.id == id then row.expired = NOW end end end
package.loaded['resty.http'].new = function()
    return {set_timeout=function() end, close=function() end, request_uri=function(_, link, opts)
        local key, startup = opts.headers['x-api-key'], link:find('startup=true', 1, true) ~= nil
        STARTUPS[#STARTUPS+1] = startup
        local new, deleted = setmetatable({}, json.array_mt), setmetatable({}, json.array_mt)
        for _, row in ipairs(rows) do
            local d = decision(row.id, row.value, row.value:find('/', 1, true) and 'Range' or 'Ip', 'ban', '4h')
            if not row.expired then
                if startup or row.id > (position[key] or 0) then new[#new+1] = d end
            elseif startup or row.expired >= (pulled[key] or 0) - 2 then
                deleted[#deleted+1] = d
            end
        end
        position[key], pulled[key] = rows[#rows] and rows[#rows].id or 0, NOW
        return {status=200, body=json.encode({new=new, deleted=deleted})}
    end}
end

local partition = require 'crowdsec.cache_partition'
-- One service per (mode, key, filter), initialized as crowdsec:init() does it.
function services(...)
    local configs, paths = {}, {}
    for i, service in ipairs({...}) do
        paths[i] = CONF .. '.' .. i
        local f = io.open(paths[i], 'w')
        for line in io.lines(CONF) do f:write(line, '\n') end
        f:write('MODE=', service[1], '\nAPI_KEY=', service[2], '\nSCENARIOS_NOT_CONTAINING=', service[3], '\n')
        f:close()
        configs[i] = assert(require('crowdsec.lib.config').loadConfig(paths[i]))
    end
    local fingerprints, shared = partition.fingerprints(configs)
    local instances = {}
    for i, path in ipairs(paths) do
        local f = io.open(path); local content = f:read('*a'); f:close()
        local endpoint = partition.api_url(content)
        local instance = dofile(ROOT .. '/src/common/core/crowdsec/lib/bouncer.lua')
        assert(instance.init(path, 'unit-agent', partition.prefix_for(endpoint), fingerprints[partition.normalize(endpoint)], {path}, shared))
        instances[i] = instance
    end
    return instances
end
-- Every instance pulls, in order, one period after the other, through the timer its own SetupStream() created.
local timers = {}
function round(instances)
    for _, instance in ipairs(instances) do
        NOW = NOW + 11
        if not timers[instance] then TIMERS = {}; instance.SetupStream(); timers[instance] = TIMERS[1][2] end
        timers[instance](false)
    end
end
ngx.escape_uri = function(value) return value end
"""


@pytest.mark.parametrize("first", [0, 1])
def test_two_scenario_filters_on_one_key_each_get_every_change(tmp_path, first):
    out = run(
        tmp_path,
        f"""
local i = services({{'stream','k',''}}, {{'stream','k','ssh-bf'}})
if {first} == 1 then i[1], i[2] = i[2], i[1] end
local function ask() return {{(i[1].allowIp('200.1.2.3')), (i[2].allowIp('200.1.2.3'))}} end
round(i); add(1, '200.1.0.0/16'); round(i)
local banned = ask()
delete(1); round(i)
emit({{banned=banned, after=ask()}})
""",
        setup=LAPI,
    )
    assert out["banned"] == [False, False]
    assert out["after"] == [True, True]


@pytest.mark.parametrize(
    "fleet",
    [
        "{'stream','k',''}",
        "{'stream','k',''}, {'stream','other',  'ssh-bf'}",
        "{'stream','k',''}, {'live','k','ssh-bf'}",
        "{'stream','k',''}, {'stream','k',''}",
    ],
    ids=["one service", "one key per filter", "the other is live", "same filters"],
)
def test_pulls_stay_incremental_when_no_position_is_shared(tmp_path, fleet):
    out = run(
        tmp_path,
        f"""
local i = services({fleet})
local pulling = {{i[1]}}
round(pulling); round(pulling)
emit({{startups=STARTUPS}})
""",
        setup=LAPI,
    )
    assert out["startups"] == [True, False]
