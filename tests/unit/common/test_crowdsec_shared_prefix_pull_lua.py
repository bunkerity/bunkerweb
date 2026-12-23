"""Services sharing one Local API share its cache prefix and take turns at one stream pull per period.

Each distinct configuration has its own bouncer instance and timer in every worker, and the timers of a worker fire
together. The harness runs each timer as a coroutine and holds the flock across the request, as OpenResty does.
"""

import pytest
from _crowdsec_lua_helpers import LUA  # type: ignore

import test_crowdsec_bouncer_stream_coverage_lua as stream  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

PERIOD = 10

SCHEDULER = r"""
math.randomseed(1)
local C = package.loaded['ffi'].C
local holders, opened, files = {}, 0, {}
C.fopen = function(path) opened = opened + 1; files[opened] = path return {fd=opened} end
C.fileno = function(file) return file.fd end
C.flock = function(fd)
    local path = files[fd]
    if holders[path] and holders[path] ~= fd then return -1 end
    holders[path] = fd
    return 0
end
C.fclose = function(file) if holders[files[file.fd]] == file.fd then holders[files[file.fd]] = nil end return 0 end

local events, sequence = {}, 0
local function push(at, co) sequence = sequence + 1; events[#events+1] = {at=at, seq=sequence, co=co} end
local run_now = ngx.timer.at
SLEEPS = 0
ngx.timer.running_count = function() return RUNNING or 0 end
ngx.timer.at = function(delay, fn)
    if delay == 0 then return run_now(delay, fn) end  -- request-side helpers, run by the semaphore fake
    push(NOW + delay, coroutine.create(function() fn(false) end))
    return true
end
ngx.sleep = function(n) SLEEPS = SLEEPS + 1; if coroutine.isyieldable() then coroutine.yield(n) else NOW = NOW + n end end

PULLS, OUTAGE, PUBLISHED, RTT = {}, false, 0, 0.05
package.loaded['resty.http'].new = function()
    return {set_timeout=function() end, close=function() end, request_uri=function(_, link, opts)
        local key = opts.headers['x-api-key']
        PULLS[#PULLS+1] = key
        if RTT > 0 then ngx.sleep(RTT) end
        if OUTAGE then return nil, 'connection refused' end
        if key:find('^wrong') then return {status=403, body=''} end
        PUBLISHED = PUBLISHED + 1
        return {status=200, body=json.encode({new=setmetatable({decision(PUBLISHED, '198.51.100.' .. PUBLISHED, nil, nil, '1h')}, json.array_mt),
            deleted=setmetatable({}, json.array_mt)})}
    end}
end

-- One instance per configuration (`lines` are appended to the base one), `workers` times over, started in order.
function start(workers, ...)
    local instances = {}
    for _ = 1, workers do
        for i, lines in ipairs({...}) do
            local path = CONF .. '.' .. i
            local f = io.open(path, 'w')
            for line in io.lines(CONF) do f:write(line, '\n') end
            f:write(lines)
            f:close()
            local instance = dofile(ROOT .. '/src/common/core/crowdsec/lib/bouncer.lua')
            assert(instance.init(path, 'unit-agent', 'p|', 'policy', {'alias'}))
            instance.SetupStream()
            instances[#instances+1] = instance
        end
    end
    return instances
end

function run(periods)
    local stop = NOW + periods * 10 + 1
    while #events > 0 do
        local best = 1
        for i = 2, #events do
            local a, b = events[i], events[best]
            if a.at < b.at or (a.at == b.at and a.seq < b.seq) then best = i end
        end
        if events[best].at > stop then break end
        local event = table.remove(events, best)
        NOW = math.max(NOW, event.at)
        local ok, wait = coroutine.resume(event.co)
        assert(ok, wait)
        if coroutine.status(event.co) ~= 'dead' then push(NOW + wait, event.co) end
    end
    NOW = stop
end

function pulls(key) local n = 0 for _, k in ipairs(PULLS) do if key == nil or k == key then n = n + 1 end end return n end
"""


def run(tmp_path, body):
    return stream.run(tmp_path, body, setup=SCHEDULER)


BROKEN = {
    "wrong key": "API_KEY=wrong\n",
    "unusable client certificate": "API_KEY=wrong\nUSE_TLS_AUTH=true\n",
}


@pytest.mark.parametrize("workers", [1, 4])
@pytest.mark.parametrize("broken", list(BROKEN.values()), ids=list(BROKEN))
def test_a_broken_service_does_not_keep_the_periods_from_its_neighbours(tmp_path, broken, workers):
    out = run(
        tmp_path,
        f"""
local i = start({workers}, {stream.to_lua(broken)}, '')
run(30)
local healthy = i[#i]
local latest = healthy.allowIp('198.51.100.' .. PUBLISHED)
emit({{healthy=pulls('unit-key'), all=pulls(), latest_allowed=latest}})
""",
    )
    assert out["healthy"] >= 27
    assert out["latest_allowed"] is False
    assert out["all"] <= 30


def test_several_broken_services_still_leave_the_healthy_one_its_periods(tmp_path):
    out = run(
        tmp_path,
        """
start(2, 'API_KEY=wrong1\\n', 'API_KEY=wrong2\\n', 'API_KEY=wrong3\\n', '')
run(30)
emit({healthy=pulls('unit-key')})
""",
    )
    assert out["healthy"] >= 25


# 0: a refused connection is back before the next worker's timer runs, so the lock does not hold that one off.
@pytest.mark.parametrize("rtt", [0.05, 0])
def test_outage_request_rate_grows_with_neither_services_nor_workers(tmp_path, rtt):
    out = run(
        tmp_path,
        f"""
OUTAGE, RTT = true, {rtt}
start(8, 'API_KEY=k1\\n', 'API_KEY=k2\\n', 'API_KEY=k3\\n', 'API_KEY=k4\\n', 'API_KEY=k5\\n', 'API_KEY=k6\\n')
run(30)
emit({{all=pulls()}})
""",
    )
    # One pull per period and Local API, as before; a few periods may be missed, none may be added.
    assert 20 <= out["all"] <= 30


def test_every_service_gets_a_turn_again_after_an_outage(tmp_path):
    out = run(
        tmp_path,
        """
start(1, 'API_KEY=wrong\\n', '')
OUTAGE = true
run(10)
OUTAGE, PULLS = false, {}
run(10)
emit({healthy=pulls('unit-key')})
""",
    )
    # Every instance is marked by the outage: the healthy one must not stay behind the broken one.
    assert out["healthy"] >= 5


@pytest.mark.parametrize("running,waits", [(0, True), (64, False)])
def test_the_wait_is_skipped_when_many_timers_already_run(tmp_path, running, waits):
    out = run(
        tmp_path,
        f"""
RUNNING, RTT = {running}, 0
start(1, 'API_KEY=wrong\\n')
run(5)
emit({{sleeps=SLEEPS, all=pulls()}})
""",
    )
    assert (out["sleeps"] > 0) is waits
    assert out["all"] == 5
