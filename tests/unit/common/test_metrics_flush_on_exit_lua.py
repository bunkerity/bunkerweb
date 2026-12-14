"""Real metrics module and init-worker timer: local exit flush survives reloads.

OpenResty dependencies use the existing plain-Lua harness pattern. Each module load
represents a separate worker VM; shared stores and copied codec values model reloads.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("METRICS_TEST_ROOT", Path(__file__).resolve().parents[3]))
MODULE = ROOT / "src/common/core/metrics/metrics.lua"
CONF = ROOT / "src/common/confs/init-worker-lua.conf"
LUA = shutil.which("lua") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

PRELUDE = r"""
local function copy(v)
    if type(v) ~= "table" then return v end
    local out = {} for k, item in pairs(v) do out[k] = copy(item) end return out
end
local encoded, next_json = {}, 0
local json = {}
function json.encode(value)
    next_json = next_json + 1
    local key = "json:" .. next_json
    encoded[key] = copy(value)
    return key
end
function json.decode(key) assert(encoded[key], "invalid json"); return copy(encoded[key]) end
package.loaded["cjson"] = json

CUR_ID = 0
ngx = { config = { subsystem = SUBSYSTEM }, var = {} }
LOGS, NOW = {}, 100
ngx.worker = { id = function() return CUR_ID end, pid = function() return CUR_PID or 4242 end }
ngx.worker.exiting = function() return false end
ngx.now = function() return NOW end
ngx.status = 403
ngx.unescape_uri = function(v) return v end
ngx.md5 = function(v) return "md5" end
ngx.INFO, ngx.ERR, ngx.WARN, ngx.NOTICE = 7, 4, 5, 6
package.loaded["middleclass"] = function() return {} end
package.loaded["bunkerweb.plugin"] = {}
package.loaded["resty.lock"] = {}
package.loaded["resty.signal"] = { kill = function() return nil, "No such process" end }
package.loaded["bunkerweb.internal_api"] = { request = function() error("network on exit") end }
package.loaded["bunkerweb.logger"] = { new = function() return { log = function(_, level, msg) LOGS[#LOGS + 1] = { level, msg } end } end }
package.loaded["resty.lrucache"] = { new = function(capacity)
    local values = {}
    return {
        capacity = function() return capacity end,
        get_keys = function() local keys = {} for k in pairs(values) do keys[#keys + 1] = k end table.sort(keys) return keys end,
        get = function(_, k) return values[k] end,
        set = function(_, k, v) values[k] = v end,
        delete = function(_, k) values[k] = nil end,
    }
end }
VARS = { USE_METRICS = "yes" }
package.loaded["bunkerweb.utils"] = {
    has_variable = function(name, value) return VARS[name] == value end,
    get_variable = function(name) return VARS[name] end,
    get_reason = function(ctx) return ctx.reason, ctx.data, ctx.mode end,
    get_country = function() return "FR" end,
    is_connection_error = function() return false end,
    is_oom_error = function() return false end,
    rand = function() return "nonce" end,
    parse_duration = function() return nil end,
}

-- The shared dict, and the datastore wrapper metrics.lua talks to.
local function new_dict()
    local d = { data = {}, sets = {}, ttls = {} }
    function d:get(k) return self.data[k] end
    function d:set(k, v) self.data[k] = v self.sets[k] = (self.sets[k] or 0) + 1 return true end
    function d:delete(k) self.data[k] = nil end
    function d:get_keys() local keys = {} for k in pairs(self.data) do keys[#keys + 1] = k end table.sort(keys) return keys end
    return d
end
local DS = {}
DS.__index = DS
function DS:get(k) local v = self.dict:get(k) if v == nil then return nil, "not found" end return v, nil end
function DS:set(k, v) if STORE_ERROR then return false, STORE_ERROR end self.dict:set(k, v) return true, "success" end
function DS:set_with_retries(k, v, ttl) if STORE_ERROR then return false, STORE_ERROR end self.dict:set(k, v) self.dict.ttls[k] = ttl return true, "success" end
function DS:delete(k) self.dict:delete(k) return true end
function DS:keys() return self.dict:get_keys(0) end
package.loaded["bunkerweb.datastore"] = { new = function(_, dict) return setmetatable({ dict = dict }, DS) end }
ngx.shared = { metrics_datastore = new_dict(), internalstore = new_dict(), stream_reports = new_dict() }
SHM = ngx.shared.metrics_datastore

-- One worker: a fresh load of the module, hence a fresh LRU and fresh upvalues.
local forbidden = setmetatable({}, { __index = function(_, k) error("Redis touched: " .. tostring(k)) end })
function new_worker(id, use_redis)
    local mod = dofile(MODULE)
    mod.ret = function(_, ok, msg) return { ret = ok, msg = msg } end
    mod.log_throttled = function(_, level, _, msg) LOGS[#LOGS + 1] = {level, msg} end
    mod.flush_log_recaps = function() end
    local w = { id = id, mod = mod }
    function w.obj(vars)
        local o = setmetatable({
            logger = require("bunkerweb.logger"):new(),
            stream_reports_datastore = setmetatable({ dict = ngx.shared.stream_reports }, DS),
            variables = vars or {}, use_redis = use_redis or false, metrics_datastore = setmetatable({ dict = SHM }, DS),
            ctx = { bw = { remote_addr = "1.2.3.4", request_method = "GET", request_uri = "/", http_user_agent = "ua", server_name = "a.test" } },
        }, { __index = mod })
        if use_redis then o.clusterstore, o.redis_call = forbidden, function() error("Redis touched") end end
        return o
    end
    function w.call(method, o, ...) CUR_ID = id return o[method](o, ...) end
    function w.block(o, request_id, metrics)
        o.ctx.reason, o.ctx.data, o.ctx.mode = "antibot", {}, "block"
        o.ctx.bw.request_id, o.ctx.bw.start_time, o.ctx.bw.metrics = request_id, NOW, metrics
        return w.call("log", o, true)
    end
    function w.init(o) return w.call("init_workers", o) end
    return w
end

function requests_in_dict()
    local ids = {}
    for _, key in ipairs(SHM:get_keys()) do
        if key:match("^requests_[0-9]+$") then
            for _, r in ipairs(json.decode(SHM:get(key))) do ids[#ids + 1] = r.id end
        end
    end
    table.sort(ids)
    return ids
end
function handoff_keys()
    local keys = {}
    for _, key in ipairs(SHM:get_keys()) do
        if key:find("^handoff:") then keys[#keys + 1] = key end
    end
    return keys
end
-- Runs fn() right after the first lookup of the handoff marker by the tick of o: the exact point between
-- "adopt_exit_requests() found nothing" and flush_lru() rewriting requests_<id>.
function after_marker_lookup(o, fn)
    local fired = false
    function o.metrics_datastore:get(k)
        local v, err = DS.get(self, k)
        if not fired and k:find("^handoff:requests:[0-9]+$") then
            fired = true
            fn()
        end
        return v, err
    end
end
function api_view(o, uri)
    o.ctx.bw.uri, o.ctx.bw.request_method = uri, "GET"
    return o.mod_api(o).msg
end
"""

CONF_HARNESS = r"""

local source = assert(io.open(CONF, "r")):read("*a")
local body = assert(source:match("\ninit_worker_by_lua_block {\n(.*)}%s*$"), "unexpected layout")
local calls = {}
local order = { init_workers = {}, init_worker = {}, timer = TIMER_ORDER }
ngx.shared.internalstore:set("plugins_order", order)
package.loaded["resty.lock"] = { new = function() return { lock = function() return 0 end, unlock = function() return true end } end }
local timers = {}
ngx.timer = { at = function(delay, fn) timers[#timers + 1] = { delay = delay, fn = fn } return true end }
VARS.IS_LOADING, VARS.TIMERS_LOG_LEVEL = "no", "info"

local worker = new_worker(1)
local metrics_obj = worker.obj()
local plugins = {
    metrics = { new = function() return metrics_obj end, mod = worker.mod },
}
for _, id in ipairs({ "badbehavior", "sessions" }) do
    plugins[id] = { mod = { timer = function() calls[#calls + 1] = id .. ":timer" return { ret = true, msg = "ok" } end,
                            flush_on_exit = function() calls[#calls + 1] = id .. ":flush_on_exit" return { ret = true, msg = "ok" } end } }
end
package.loaded["bunkerweb.helpers"] = {
    require_plugin = function(id) return plugins[id] and plugins[id].mod or nil, "no plugin " .. id end,
    new_plugin = function(mod)
        if NEW_ERROR then return false, NEW_ERROR end
        for id, p in pairs(plugins) do
            if p.mod == mod then return true, p.new and p.new() or setmetatable({}, { __index = mod }) end
        end
    end,
    call_plugin = function(obj, method)
        if obj == metrics_obj then calls[#calls + 1] = "metrics:" .. method end
        local ok, ret = pcall(obj[method], obj)
        if not ok then return false, ret end
        return true, ret
    end,
}
assert(load(body, "=init-worker-lua.conf"))()
local ready
for _, t in ipairs(timers) do if t.delay == 5 then ready = t end end
timers = {}
ready.fn(false)                                  -- the ready timer registers the recurrent one
local recurrent
for _, t in ipairs(timers) do if t.delay == 0 then recurrent = t.fn end end
assert(recurrent, "the recurrent timer was not registered")
"""


def run(body, subsystem="http", conf=False):
    script = f'MODULE = [[{MODULE}]]; CONF = [[{CONF}]]; SUBSYSTEM = "{subsystem}"\n'
    script += PRELUDE
    if conf:
        script += 'TIMER_ORDER = {"metrics", "badbehavior", "sessions"}\n' + CONF_HARNESS
    result = subprocess.run([LUA, "-"], input=script + body, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr


def test_http_exit_reaches_api_once_without_redis():
    run("""
local w = new_worker(1, true)
local o = w.obj()
w.block(o, "r1")
assert(#requests_in_dict() == 0)
o.redis_ok = true -- exit must discard any prior connection state
assert(w.call("flush_on_exit", o).ret)
assert(w.call("flush_on_exit", o).ret)
o.ctx.bw.uri = "/metrics/requests"
local rows = w.call("api", o).msg.requests
assert(#rows == 1 and rows[1].id == "r1", "HTTP exit buffer lost or duplicated")
assert(rows[1].protocol == "http" and rows[1].method == "GET")
assert(rows[1].synced == false, "exit falsely acknowledged Redis")
""")


def test_new_worker_merges_live_reports_with_restored_reports():
    run("""
local old = new_worker(1)
local po = old.obj()
old.block(po, "r1")
assert(old.call("flush_on_exit", po).ret)
local new = new_worker(1)
local pn = new.obj()
new.init(pn)
new.block(pn, "n1")
assert(new.call("timer", pn).ret)
local ids = requests_in_dict()
assert(table.concat(ids, ",") == "n1,r1", "first tick overwrote live or restored reports")
assert(new.call("timer", pn).ret)
assert(#requests_in_dict() == 2, "exit report replayed twice")
""")


def test_late_exit_cannot_be_overwritten_by_replacement_tick():
    run("""
local old = new_worker(1)
local po = old.obj()
old.block(po, "r1")
assert(old.call("timer", po).ret)
local new = new_worker(1)
local pn = new.obj()
new.init(pn)
assert(new.call("timer", pn).ret)
new.block(pn, "n1")
old.block(po, "r2")
CUR_PID = 1001
after_marker_lookup(pn, function() old.call("flush_on_exit", po) end)
assert(new.call("timer", pn).ret)
assert(new.call("timer", pn).ret)
assert(table.concat(requests_in_dict(), ",") == "n1,r1,r2", "late exit overwritten")
assert(#handoff_keys() == 0)
""")


def test_stream_exit_persists_budget_exhaustion_without_network():
    run(
        """
local w = new_worker(1, true)
local o = w.obj()
ngx.var.status, ngx.var.server_port = "444", "9000"
for i = 1, 10 do w.block(o, "s" .. i) end
assert(w.call("flush_on_exit", o).ret)
local rows
for _, key in ipairs(ngx.shared.stream_reports:get_keys()) do
    rows = json.decode(ngx.shared.stream_reports:get(key))
end
assert(#rows == 10, "stream exit lost budget-exhausted reports")
assert(rows[10].protocol == "tcp" and rows[10].status == 444)
assert(rows[10].method == nil and rows[10].listen_port == 9000)
""",
        subsystem="stream",
    )


def test_disabled_metrics_exit_writes_nothing():
    run("""
local w = new_worker(1)
local o = w.obj()
w.block(o, "r1")
VARS.USE_METRICS = "no"
assert(w.call("flush_on_exit", o).ret)
assert(#SHM:get_keys() == 0)
""")


def test_premature_timer_flushes_only_metrics_and_does_not_rearm():
    run(
        """
worker.block(metrics_obj, "r1")
calls, timers = {}, {}
recurrent(true)
assert(table.concat(calls, ",") == "metrics:flush_on_exit", "exit did not flush metrics alone")
assert(#requests_in_dict() == 1, "premature timer lost HTTP buffer")
assert(#timers == 0, "exit rearmed timer")
""",
        conf=True,
    )


@pytest.mark.parametrize("failure", ["return", "raise", "new"])
def test_exit_failure_logged_without_crashing(failure):
    setup = {
        "return": 'STORE_ERROR = "write failed"',
        "raise": 'worker.mod.flush_on_exit = function() error("flush exploded") end',
        "new": 'NEW_ERROR = "constructor failed"',
    }[failure]
    run(
        """
worker.block(metrics_obj, "r1")
LOGS, calls, timers = {}, {}, {}
"""
        + setup
        + """
assert(pcall(recurrent, true), "exit escaped containment")
local logged = false
for _, row in ipairs(LOGS) do if row[1] == ngx.ERR then logged = true end end
assert(logged, "exit failure not logged")
assert(#timers == 0)
""",
        conf=True,
    )


def test_regular_timer_keeps_all_plugin_timers():
    run(
        """
calls = {}
recurrent(false)
assert(table.concat(calls, ",") == "metrics:timer,badbehavior:timer,sessions:timer")
""",
        conf=True,
    )


def test_two_late_exits_keep_bounded_snapshots_without_duplicate_reports():
    run("""
local new = new_worker(1)
local pn = new.obj({ METRICS_MAX_BLOCKED_REQUESTS = "3" })
new.init(pn)
assert(new.call("timer", pn).ret)
local a, b = new_worker(1), new_worker(1)
local pa, pb = a.obj({ METRICS_MAX_BLOCKED_REQUESTS = "3" }), b.obj()
for i = 1, 5 do a.block(pa, "a" .. i) end
b.block(pb, "b1")
CUR_PID = 1001
assert(a.call("flush_on_exit", pa).ret)
CUR_PID = 1002
assert(b.call("flush_on_exit", pb).ret)
local snapshots = 0
for _, key in ipairs(handoff_keys()) do
    assert(SHM.ttls[key] > 0)
    assert(not key:match("_[0-9]+$"), "snapshot entered ordinary restore scan")
    if key:match(":1001$") then
        snapshots = snapshots + 1
        assert(#json.decode(SHM:get(key)) == 3)
    elseif key:match(":1002$") then
        snapshots = snapshots + 1
    end
end
assert(snapshots == 2, "one exit overwrote the other snapshot")
assert(new.call("timer", pn).ret)
assert(#requests_in_dict() == 3, "adoption exceeded configured cap")
assert(#handoff_keys() == 0)
""")


def test_corrupt_exit_snapshot_does_not_break_timer():
    run("""
local w = new_worker(1)
local o = w.obj()
w.block(o, "r1")
SHM:set("handoff:requests:1", "1")
SHM:set("handoff:requests:1:999", "bad json")
assert(w.call("timer", o).ret)
assert(table.concat(requests_in_dict(), ",") == "r1")
assert(#handoff_keys() == 0)
""")


def test_missing_metrics_timer_runs_nothing_on_exit():
    run(
        """
ngx.shared.internalstore:get("plugins_order").timer = {"badbehavior", "sessions"}
calls = {}
recurrent(true)
assert(#calls == 0)
""",
        conf=True,
    )


def test_restored_exit_report_is_sent_to_redis_once():
    run("""
local old = new_worker(1, true)
local po = old.obj()
old.block(po, "r1")
assert(old.call("flush_on_exit", po).ret)
local new = new_worker(1, true)
local pn = new.obj()
pn.clusterstore = { connect = function() return true end, close = function() return true end }
local sends = 0
pn.redis_call = function(_, method, _, _, _, _, payload, id)
    if method == "eval" then
        sends = sends + 1
        assert(id == "r1" and json.decode(payload).id == id)
        return 1
    end
    return nil, "probe unavailable"
end
new.init(pn)
assert(new.call("timer", pn).ret)
assert(sends == 1, "exit report never reached Redis")
-- A repeated snapshot from the old process must not replace the live synced row.
assert(old.call("flush_on_exit", po).ret)
assert(new.call("timer", pn).ret)
assert(new.call("timer", pn).ret)
assert(sends == 1, "exit report sent to Redis twice")
""")


def test_ready_timer_premature_flushes_requests_before_first_regular_tick():
    run(
        """
worker.block(metrics_obj, "early")
calls, timers = {}, {}
ready.fn(true)
assert(table.concat(calls, ",") == "metrics:flush_on_exit", "ready timer skipped exit flush")
assert(table.concat(requests_in_dict(), ",") == "early", "early reload lost report")
assert(#timers == 0)
""",
        conf=True,
    )
