"""``limit`` local counters: the read-prune-append-write of one key is serialized across workers.

Runs the **real** ``limit.lua`` (and the real ``bunkerweb/ratelimit.lua`` behind the aggregate rate) under
plain ``lua`` with OpenResty stubbed. Workers are modelled as coroutines: the fake shared-dict ``get`` yields
right after it has taken its snapshot (the point where another worker can be scheduled before the ``set``),
and the fake ``resty.lock`` makes a loser yield until the winner unlocks. Without a lock the interleaving
below admits more than the rate.

``BW_UNIT_LIMIT_LUA`` points the harness at another ``limit.lua`` (the RED run against the unfixed file).
A test body is Lua appended to :data:`HARNESS`; it reports with ``emit(key, value)``.
"""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
LIMIT_LUA = Path(os.environ.get("BW_UNIT_LIMIT_LUA") or ROOT / "src" / "common" / "core" / "limit" / "limit.lua")
LUA_DIR = ROOT / "src" / "bw" / "lua"

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

HARNESS = r"""
-- ---------------------------------------------------------------- scenario state
NOW = 1000000
VARIABLES = {}
STORE = {}                     -- internalstore
DS, WRITES = {}, {}            -- the datastore (shared dict) and every write of it
LOGS = {}
GETVAR = { USE_ANTIBOT = "no" }
REDIS_DOWN = nil

function emit(key, value) print(key .. "\t" .. tostring(value)) end

local real_time = os.time
os.time = function(t) if t then return NOW end return real_time() end

-- ---------------------------------------------------------------- ngx
ngx = {
    ERR = "ERR", WARN = "WARN", HTTP_TOO_MANY_REQUESTS = 429,
    var = {}, header = {},
    config = { subsystem = "__SUBSYSTEM__" },
    get_phase = function() return "access" end,
}

-- ---------------------------------------------------------------- libraries
package.path = "__LUA_DIR__/?.lua;" .. package.path

package.loaded["middleclass"] = function(name, parent)
    local klass = { name = name }
    klass.__index = klass
    setmetatable(klass, { __index = parent })
    klass.new = function(cls, ...)
        local obj = setmetatable({}, cls)
        obj:initialize(...)
        return obj
    end
    return klass
end

-- A flat array of integers is all the counters ever store.
package.loaded["cjson"] = {
    encode = function(value)
        local out = {}
        for _, v in ipairs(value) do out[#out + 1] = string.format("%d", v) end
        return "[" .. table.concat(out, ",") .. "]"
    end,
    decode = function(text)
        local out = {}
        for n in text:gmatch("%-?%d+") do out[#out + 1] = tonumber(n) end
        return out
    end,
}

package.loaded["bunkerweb.rediskeys"] = { cluster_mode = function() return false end, escape = function(k) return k end }

package.loaded["bunkerweb.plugin"] = {
    initialize = function(self, name, ctx)
        self.ctx = ctx
        self.variables = VARIABLES
        self.is_loading = false
        self.is_request = true
        self.logger = { log = function(_, level, msg) LOGS[#LOGS + 1] = level .. ": " .. tostring(msg) end }
        self.internalstore = {
            get = function(_, key)
                local value = STORE[key]
                if value == nil then return nil, "not found" end
                return value, "success"
            end,
        }
        self.datastore = {
            get = function(_, key)
                local value = DS[key]
                if value == nil then return nil, "not found" end
                return value, "success"
            end,
            set_with_retries = function(_, key, value, ttl)
                DS[key] = value
                WRITES[#WRITES + 1] = tostring(ttl) .. "=" .. value
                return true, "success"
            end,
            -- the aggregate counter: one atomic step, no worker can run inside it
            incr_with_retries = function(_, key, ttl)
                DS[key] = (DS[key] or 0) + 1
                WRITES[#WRITES + 1] = tostring(ttl) .. "=" .. DS[key]
                return DS[key], "success"
            end,
        }
        self.clusterstore = {
            connect = function() if REDIS_DOWN then return nil, REDIS_DOWN end return true end,
            close = function() end,
            call = function() return REDIS_COUNT end,
        }
    end,
    ret = function(_, ok, msg, status, redirect, data)
        return { ret = ok, msg = msg, status = status, redirect = redirect, data = data }
    end,
    set_metric = function() end,
}

package.loaded["bunkerweb.utils"] = {
    has_variable = function() return true end,
    get_multiple_variables = function() return {}, "success" end,
    get_variable = function(name)
        local value = GETVAR[name]
        if value == nil then return nil, "unset" end
        return value, "success"
    end,
    is_whitelisted = function() return false end,
    get_security_mode = function() return "block" end,
    regex_match = function(subject, pattern) return subject:find(pattern) and { subject } or nil end,
}

PLUGIN = assert(loadfile("__LIMIT_LUA__"))()

-- ---------------------------------------------------------------- lock and workers
-- Is this code running inside a worker coroutine (and so can be descheduled)?
local function in_task()
    local co, ismain = coroutine.running()
    return co ~= nil and ismain ~= true
end

HELD, LOCK_CALLS, UNLOCK_CALLS, LOCK_OPTS, LOCK_FAIL, NEW_FAIL = {}, 0, 0, {}, nil, nil
if __WITH_LOCK__ then
    package.loaded["resty.lock"] = {
        new = function(_, zone, opts)
            if NEW_FAIL then return nil, NEW_FAIL end
            LOCK_OPTS[#LOCK_OPTS + 1] = { zone = zone, timeout = opts.timeout, exptime = opts.exptime }
            local obj = {}
            function obj:lock(key)
                LOCK_CALLS = LOCK_CALLS + 1
                if LOCK_FAIL then return nil, LOCK_FAIL end
                while HELD[key] do
                    if not in_task() then return nil, "timeout" end
                    coroutine.yield("lock wait")
                end
                HELD[key] = true
                self.key = key
                return 0
            end
            function obj:unlock()
                if not self.key then return nil, "unlocked" end
                HELD[self.key] = nil
                self.key = nil
                UNLOCK_CALLS = UNLOCK_CALLS + 1
                return 1
            end
            return obj
        end,
    }
end

THROTTLED = {}
PLUGIN.log_throttled = function(_, level, key, msg) THROTTLED[#THROTTLED + 1] = level .. "|" .. key .. "|" .. msg end

function ctx(fields)
    fields = fields or {}
    return { bw = { server_name = "srv", remote_addr = "192.0.2.1", uri = fields.uri or "/" } }
end

-- One request of one client; every datastore read is a preemption point after the snapshot.
function request(uri)
    local p = PLUGIN:new(ctx({ uri = uri }))
    local get = p.datastore.get
    p.datastore.get = function(...)
        local value, err = get(...)
        if in_task() then coroutine.yield("snapshot read") end
        return value, err
    end
    return p:access()
end

-- Round-robin the workers until all of them are done; return how many requests were admitted.
function schedule(workers, per_worker)
    local admitted, tasks = 0, {}
    for w = 1, workers do
        tasks[w] = coroutine.create(function()
            for _ = 1, per_worker do
                local r = request()
                if r.status == nil then admitted = admitted + 1 end
            end
        end)
    end
    for _ = 1, 100000 do
        local alive = false
        for _, t in ipairs(tasks) do
            if coroutine.status(t) == "suspended" then
                alive = true
                assert(coroutine.resume(t))
            end
        end
        if not alive then return admitted end
    end
    error("workers never finished")
end
"""


def run(body: str, *, rules: str = '{ ["/"] = "2r/s" }', global_rate: str = "nil", lock: bool = True, subsystem: str = "http") -> dict[str, str]:
    script = (
        HARNESS.replace("__SUBSYSTEM__", subsystem)
        .replace("__LUA_DIR__", str(LUA_DIR))
        .replace("__LIMIT_LUA__", str(LIMIT_LUA))
        .replace("__WITH_LOCK__", "true" if lock else "false")
    )
    script += f"""
VARIABLES = {{ USE_LIMIT_REQ = "yes", USE_LIMIT_REQ_GLOBAL = "yes" }}
STORE["plugin_limit_rules"] = {{ global = {rules} }}
STORE["plugin_limit_global_rules"] = {{ global = {global_rate} }}
{body}
"""
    assert LUA is not None
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return dict(line.split("\t", 1) for line in result.stdout.splitlines() if "\t" in line)


def scope_args(scope: str, rate: int | str) -> dict[str, Any]:
    """``rules``/``global_rate`` arguments of :func:`run` for the per-URL or the aggregate rate."""
    if scope == "global":
        return {"rules": "{}", "global_rate": f'"{rate}r/s"'}
    return {"rules": f'{{ ["/"] = "{rate}r/s" }}', "global_rate": "nil"}


SCOPES = ["uri", "global"]


class TestConcurrentWorkers:
    @pytest.mark.parametrize("rate", [1, 2, 5])
    @pytest.mark.parametrize("workers", [2, 4])
    def test_the_per_url_rate_holds_across_workers(self, rate, workers):
        out = run(f'emit("admitted", schedule({workers}, {rate + 2}))', **scope_args("uri", rate))
        assert out["admitted"] == str(rate)

    @pytest.mark.parametrize("rate", [1, 3, 5])
    @pytest.mark.parametrize("workers", [2, 4])
    def test_the_global_rate_holds_across_workers(self, rate, workers):
        out = run(f'emit("admitted", schedule({workers}, {rate + 2}))', **scope_args("global", rate))
        assert out["admitted"] == str(rate)

    @pytest.mark.parametrize("scope", SCOPES)
    def test_without_the_lock_workers_do_let_more_through(self, scope):
        """The scenario really is racy: with no lock library the same interleaving over-admits (the fallback path)."""
        out = run('emit("admitted", schedule(4, 5))', lock=False, **scope_args(scope, 3))
        if scope == "global":  # an atomic counter: the rate holds with no lock library too
            assert out["admitted"] == "3"
        else:
            assert int(out["admitted"]) > 3

    def test_clients_do_not_wait_for_each_others_lock(self):
        out = run(r"""
local held_keys = {}
local t = coroutine.create(function() request("/a") end)
assert(coroutine.resume(t))              -- parked inside its critical section on /a
for k in pairs(HELD) do held_keys[#held_keys + 1] = k end
local r = request("/b")                  -- main thread: a different key must not need /a's lock
emit("held", #held_keys) emit("other_status", r.status)
""")
        assert out["held"] == "1"
        assert out["other_status"] == "nil"


class TestLockContract:
    @pytest.mark.parametrize("scope", SCOPES)
    def test_the_lock_covers_the_read_and_the_write(self, scope):
        out = run(r"""
local p = PLUGIN:new(ctx())
local seen = {}
local function held() for _ in pairs(HELD) do return true end return false end
local get, set = p.datastore.get, p.datastore.set_with_retries
p.datastore.get = function(...) seen[#seen + 1] = "get:" .. tostring(held()); return get(...) end
p.datastore.set_with_retries = function(...) seen[#seen + 1] = "set:" .. tostring(held()); return set(...) end
local incr = p.datastore.incr_with_retries
p.datastore.incr_with_retries = function(...) seen[#seen + 1] = "incr:" .. tostring(held()); return incr(...) end
if SCOPE == "global" then p:limit_req_global_local(2, "s") else p:limit_req_local(2, "s") end
emit("seen", table.concat(seen, ",")) emit("after", tostring(held())) emit("lock_calls", LOCK_CALLS)
""".replace("SCOPE", f'"{scope}"'))
        assert out["seen"] == ("incr:true" if scope == "global" else "get:true,set:true")
        assert out["after"] == "false"
        assert out["lock_calls"] == "1"

    @pytest.mark.parametrize(("subsystem", "zone"), [("http", "cachestore_locks"), ("stream", "cachestore_locks_stream")])
    def test_the_wait_is_short_and_the_entry_expires_on_its_own(self, subsystem, zone):
        out = run(
            r"""
request()
local o = LOCK_OPTS[1]
emit("zone", o.zone) emit("timeout", o.timeout) emit("exptime", o.exptime)
""",
            subsystem=subsystem,
        )
        assert out["zone"] == zone
        assert 0 < float(out["timeout"]) <= 0.05
        assert float(out["timeout"]) < float(out["exptime"]) <= 5

    @pytest.mark.parametrize("scope", SCOPES)
    def test_one_lock_per_counter_key(self, scope):
        out = run(
            r"""
local keys = {}
for _, uri in ipairs({ "/", "/", "/" }) do
    local p = PLUGIN:new(ctx({ uri = uri }))
    p.with_counter_lock = function(self, key, ...) keys[#keys + 1] = key return PLUGIN.with_counter_lock(self, key, ...) end
    p:access()
end
emit("distinct", #keys == 3 and keys[1] == keys[2] and keys[2] == keys[3])
emit("key", keys[1])
""",
            **scope_args(scope, 5),
        )
        assert out["distinct"] == "true"
        assert out["key"].startswith("plugin_limit_")

    @pytest.mark.parametrize("scope", SCOPES)
    def test_the_redis_path_takes_no_lock(self, scope):
        out = run(
            r"""
REDIS_COUNT = 1
local p = PLUGIN:new(ctx())
p.use_redis = true
p.limit_req_redis = function() return { NOW } end
local r = p:access()
emit("status", r.status) emit("lock_calls", LOCK_CALLS)
""",
            **scope_args(scope, 5),
        )
        assert out == {"status": "nil", "lock_calls": "0"}

    @pytest.mark.parametrize("scope", SCOPES)
    def test_a_redis_failure_falls_back_to_the_locked_local_counter(self, scope):
        out = run(
            r"""
REDIS_DOWN = "down"
local p = PLUGIN:new(ctx())
p.use_redis = true
local r = p:access()
emit("status", r.status) emit("lock_calls", LOCK_CALLS) emit("unlock_calls", UNLOCK_CALLS)
""",
            **scope_args(scope, 5),
        )
        assert out == {"status": "nil", "lock_calls": "1", "unlock_calls": "1"}


# The lock only pays for itself while the timestamp list is short: above this many requests per window the
# counters keep their unlocked read-modify-write (the bound is limit.lua's LOCK_MAX_RATE).
LOCK_BOUND = 100


class TestLockIsBoundedToSmallRates:
    @pytest.mark.parametrize("scope", SCOPES)
    @pytest.mark.parametrize("workers", [2, 4])
    def test_a_huge_rate_takes_no_lock(self, scope, workers):
        out = run(
            f'emit("admitted", schedule({workers}, 5)) emit("locks", LOCK_CALLS) emit("opts", #LOCK_OPTS)',
            **scope_args(scope, 1000000),
        )
        assert out == {"admitted": str(workers * 5), "locks": "0", "opts": "0"}

    @pytest.mark.parametrize("scope", SCOPES)
    @pytest.mark.parametrize(("rate", "locked"), [(LOCK_BOUND, 1), (LOCK_BOUND + 1, 0)])
    def test_the_bound_is_inclusive(self, scope, rate, locked):
        out = run('request() emit("locks", LOCK_CALLS)', **scope_args(scope, rate))
        assert out["locks"] == str(locked)

    @pytest.mark.parametrize("scope", SCOPES)
    def test_the_rate_holds_across_workers_up_to_the_bound(self, scope):
        out = run(f'emit("admitted", schedule(4, {LOCK_BOUND // 4 + 3}))', **scope_args(scope, LOCK_BOUND))
        assert out["admitted"] == str(LOCK_BOUND)

    @pytest.mark.parametrize("failure", ["LOCK_FAIL", "NEW_FAIL"])
    @pytest.mark.parametrize("scope", SCOPES)
    def test_above_the_bound_a_broken_lock_is_neither_tried_nor_logged(self, scope, failure):
        out = run(
            f"""
{failure} = "timeout"
for _ = 1, 3 do request() end
emit("throttled", #THROTTLED) emit("locks", LOCK_CALLS) emit("opts", #LOCK_OPTS)
""",
            **scope_args(scope, LOCK_BOUND + 1),
        )
        assert out == {"throttled": "0", "locks": "0", "opts": "0"}

    def test_above_the_bound_the_decisions_are_the_unlocked_ones(self):
        out = run(
            r"""
local p = PLUGIN:new(ctx())
for _ = 1, 4 do p:limit_req_local(2000, "s") end
emit("stored", DS[p:counter_key()]) emit("locks", LOCK_CALLS)
""",
            **scope_args("uri", 2000),
        )
        assert out["stored"] == "[" + ",".join(["1000000"] * 4) + "]"
        assert out["locks"] == "0"

    @pytest.mark.parametrize("scope", SCOPES)
    def test_the_lock_call_gets_the_same_function_every_request(self, scope):
        """A closure built per request is an FNEW on the hot path: the method and its arguments are passed instead."""
        out = run(
            r"""
local seen = {}
local orig = PLUGIN.with_counter_lock
PLUGIN.with_counter_lock = function(self, key, fn, ...)
    seen[#seen + 1] = fn
    return orig(self, key, fn, ...)
end
for _ = 1, 3 do request() end
emit("calls", #seen) emit("kind", type(seen[1]))
emit("same", seen[1] == seen[2] and seen[2] == seen[3])
""",
            **scope_args(scope, 5),
        )
        assert out == {"calls": "3", "kind": "function", "same": "true"}


class TestFallbackWhenTheLockIsUnavailable:
    """A lock that cannot be taken fails open to the count of before the lock: the request is counted, never rejected."""

    @pytest.mark.parametrize("failure", ["LOCK_FAIL", "NEW_FAIL"])
    @pytest.mark.parametrize("scope", SCOPES)
    def test_the_request_is_counted_as_before_and_the_problem_is_logged_throttled(self, failure, scope):
        out = run(
            f"""
{failure} = "timeout"
local statuses = {{}}
for i = 1, 4 do statuses[i] = tostring(request().status) end
emit("statuses", table.concat(statuses, ","))
emit("throttled", #THROTTLED) emit("first", THROTTLED[1])
local keys = {{}}
for _, line in ipairs(THROTTLED) do keys[line:match("^[^|]*|([^|]*)|")] = true end
local n = 0 for _ in pairs(keys) do n = n + 1 end
emit("distinct_keys", n)
emit("held", next(HELD) == nil)
""",
            **scope_args(scope, 2),
        )
        assert out["statuses"] == "nil,nil,429,429"
        assert out["distinct_keys"] == "1"
        assert out["throttled"] == "4"  # one call per request; the base plugin throttles to one line per interval
        assert out["first"].startswith("WARN|counter_lock|")
        assert "timeout" in out["first"]
        assert out["held"] == "true"

    @pytest.mark.parametrize("scope", SCOPES)
    def test_a_missing_lock_library_still_counts(self, scope):
        out = run(
            r"""
local statuses = {}
for i = 1, 4 do statuses[i] = tostring(request().status) end
emit("statuses", table.concat(statuses, ","))
local warns = 0
for _, line in ipairs(LOGS) do if line:find("resty.lock is not available", 1, true) then warns = warns + 1 end end
emit("warns", warns) emit("throttled", #THROTTLED)
""",
            lock=False,
            **scope_args(scope, 2),
        )
        assert out["statuses"] == "nil,nil,429,429"
        assert out["warns"] == "1"  # once per worker: the library does not come back
        assert out["throttled"] == "0"


class TestRelease:
    @pytest.mark.parametrize("scope", SCOPES)
    @pytest.mark.parametrize("failure", ["raise", "read_error", "write_error"])
    def test_the_lock_is_released_on_every_path(self, scope, failure):
        broken = {
            "raise": 'p.datastore.get = function() error("boom", 0) end',
            "read_error": 'p.datastore.get = function() return nil, "broken" end',
            "write_error": 'p.datastore.set_with_retries = function() return nil, "broken" end',
        }[failure]
        if scope == "global":  # the aggregate counter has a single datastore call
            broken = broken.replace("p.datastore.get ", "p.datastore.incr_with_retries ").replace("set_with_retries", "incr_with_retries")
        out = run(
            f"""
local p = PLUGIN:new(ctx())
{broken}
local ok, r = pcall(p.access, p)
emit("raised", not ok) emit("ret", ok and tostring(r.ret) or r)
emit("locks", LOCK_CALLS) emit("unlocks", UNLOCK_CALLS) emit("held", next(HELD) == nil)
local again = request()          -- a later request is not stuck behind a leaked lock
emit("again", again.status)
""",
            **scope_args(scope, 2),
        )
        assert out["locks"] == out["unlocks"] == "1"
        assert out["held"] == "true"
        assert out["raised"] == ("true" if failure == "raise" else "false")
        assert out["again"] == "nil"


class TestSignature:
    def test_the_local_aggregate_counter_takes_the_rate_and_the_window(self):
        """``limit_req_global_local(rate_max, rate_time)``: the rate decides whether the counter is locked."""
        out = run(
            r"""
local p = PLUGIN:new(ctx())
local count = p:limit_req_global_local(5, "m")
emit("count", count) emit("locks", LOCK_CALLS) emit("ttl", WRITES[1])
local big = p:limit_req_global_local(5000, "m")
emit("big", big) emit("locks_after_big", LOCK_CALLS)
""",
            **scope_args("global", 5),
        )
        assert out == {"count": "1", "locks": "1", "ttl": "60=1", "big": "2", "locks_after_big": "1"}


# The decisions of one client, one request at a time, recorded on the unlocked counter and required unchanged.
SERIAL = r"""
function serial(steps)
    local out = {}
    for _, step in ipairs(steps) do
        NOW = NOW + step
        local r = request()
        out[#out + 1] = (r.status or "ok") .. ":" .. tostring(r.data and r.data.current_rate or "-")
    end
    return table.concat(out, " ")
end
"""

WINDOWS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


@pytest.mark.parametrize("lock", [True, False])
@pytest.mark.parametrize("unit", sorted(WINDOWS))
@pytest.mark.parametrize("rate", [0, 2, 10])
def test_serial_decisions_are_those_of_the_unlocked_counter(rate, unit, lock):
    delay = WINDOWS[unit]
    # rate+3 requests in one second, then one at +delay (age == delay is still inside the window: the denied
    # marker survives), three more, then one at +delay+1 (everything pruned) and one more.
    steps = [0] * (rate + 3) + [delay, 0, 0, 0, delay + 1, 0]
    t0, t2 = 1000000, 1000000 + 2 * delay + 1
    if rate == 0:
        decisions = ["429:1"] * 9
        writes = [f"{delay}=[{t0}]", f"{delay}=[{t2}]"]
    else:
        decisions = ["ok:-"] * rate + [f"429:{rate + 1}"] * 7 + ["ok:-"] * 2
        writes = [f"{delay}=[{','.join([str(t0)] * k)}]" for k in range(1, rate + 2)]
        writes += [f"{delay}=[{t2}]", f"{delay}=[{t2},{t2}]"]
    out = run(
        f"""
{SERIAL}
emit("decisions", serial({{ {", ".join(map(str, steps))} }}))
emit("writes", table.concat(WRITES, ";"))
""",
        rules=f'{{ ["/"] = "{rate}r/{unit}" }}',
        lock=lock,
    )
    assert out["decisions"].split() == decisions
    assert out["writes"].split(";") == writes


@pytest.mark.parametrize("lock", [True, False])
def test_serial_aggregate_decisions_are_those_of_the_unlocked_counter(lock):
    out = run(
        f"""
{SERIAL}
emit("decisions", serial({{ 0, 0, 0, 0, 1, 0 }}))
""",
        lock=lock,
        **scope_args("global", 3),
    )
    assert out["decisions"].split() == ["ok:-", "ok:-", "ok:-", "429:4", "ok:-", "ok:-"]
