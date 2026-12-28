"""Only workers from the requested reload can confirm it; syntax checks cannot."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API = ROOT / "src/bw/lua/bunkerweb/api.lua"
pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="lua is not installed")


def function(name):
    found = re.search(rf"^local function {name}\(.*?^end$", API.read_text(), re.M | re.S)
    assert found, name
    return found.group(0)


def run_lua(script):
    result = subprocess.run(["lua", "-"], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.mark.parametrize("ready", ["none", "stale", "current"])
@pytest.mark.parametrize("exiting", [False, True])
def test_confirmation_requires_current_readiness(ready, exiting):
    # A clean nginx -t and even an exiting worker cannot certify this token's init.
    script = r"""
local now, marker = 0, "current"
local data = { misc_ready = "ok", misc_ready_stale = "ok" }
local ready = "%s"
local tests = 0
ngx = {
    now = function() return now end,
    update_time = function() end,
    sleep = function(seconds)
        now = now + seconds
        if ready == "current" then data.misc_ready_current = "ok"; marker = nil end
    end,
    worker = { exiting = function() return %s end },
}
internalstore = { get = function(_, key) return data[key] end }
shared = { internalstore = internalstore }
RELOAD_CONFIRM_TIMEOUT = 2
read_reload_marker = function() return marker end
test_nginx_conf = function() tests = tests + 1; return true, "syntax is ok" end
%s
local ok, detail = confirm_reload("current")
assert(ok == %s, tostring(ok) .. ": " .. tostring(detail))
assert(tests == 0, "nginx -t cannot confirm init_by_lua")
if not ok then assert(now >= 2, "timeout returned before its deadline") end
"""
    run_lua(script % (ready, str(exiting).lower(), function("confirm_reload"), str(ready == "current").lower()))


def test_rejected_init_returns_http_failure_even_when_syntax_passes():
    script = r"""
local now, marker, written = 0, nil, nil
local data = {}
ngx = {
    now = function() return now end, update_time = function() end,
    sleep = function(seconds) now = now + seconds; marker = nil end,
    worker = { exiting = function() return false end },
}
shared = { internalstore = { get = function(_, key) return data[key] end } }
internalstore = shared.internalstore
RELOAD_CONFIRM_TIMEOUT = 2
HTTP_INTERNAL_SERVER_ERROR, HTTP_OK, ERR, NOTICE = 500, 200, 1, 2
VARIABLES_PATH = "/etc/nginx/variables.env"
logger = { log = function() end }
check_audit_storage = function() return true end
test_nginx_conf = function() return true, "syntax is ok" end
new_swap_token = function() return "current" end
read_reload_marker = function() return marker end
keep_reload_ticket = function() end
clear_reload_marker = function(token) if marker == token then marker = nil end end
get_variable = function() return "10s" end
utils = { parse_duration = function() return 10000 end }
open = function(_, mode)
    if mode == "w" then
        return { write = function(_, value) marker, written = value, value; return true end,
                 close = function() return true end }
    end
    if marker then return { read = function() return marker end, close = function() end } end
end
get_master_pid = function() return 1 end
kill = function() return true end
execute = function() error("unexpected fallback") end
%s
%s
local status, level, detail = reload_locked("yes")
assert(status == 500 and level == "error", tostring(status) .. ": " .. tostring(detail))
assert(written == "current", "marker must carry this reload's token")
"""
    run_lua(script % (function("confirm_reload"), function("reload_locked")))


@pytest.mark.parametrize("loading", ["no", "yes"])
@pytest.mark.parametrize("token,marker", [("current", "current"), ("stale", "current")])
def test_worker_publishes_captured_token_only(loading, token, marker):
    source = (ROOT / "src/common/confs/init-worker-lua.conf").read_text()
    body = source.split("init_worker_by_lua_block {", 1)[1].rsplit("\n}", 1)[0]
    script = r"""
local marker, captured = "%s", "%s"
local data = { misc_ready = "ok" }
local timers = {}
local store = {
    get = function(_, key)
        if key == "plugins_order" then return { init_workers = {}, init_worker = {}, timer = {} } end
        if data[key] then return data[key] end
        return nil, "not found"
    end,
    set = function(_, key, value) data[key] = value; return true end,
}
package.loaded["bunkerweb.reload_marker_token"] = captured
package.loaded["bunkerweb.reload_generation_seq"] = 7
local clock = 0
local dict = {
    get = function(_, key) return data[key] end,
    set = function(_, key, value) data[key] = value; return true end,
    add = function(_, key, value) if data[key] ~= nil then return false, "exists" end; data[key] = value; return true end,
    delete = function(_, key) data[key] = nil end,
}
package.preload["bunkerweb.helpers"] = function() return {} end
package.preload["bunkerweb.utils"] = function() return {
    get_variable = function(key) if key == "IS_LOADING" then return "%s" end; return "info" end,
} end
package.preload["bunkerweb.logger"] = function() return { new = function() return { log = function() end } end } end
package.preload["bunkerweb.datastore"] = function() return { new = function() return store end } end
package.preload["resty.lock"] = function() return {
    new = function() return { lock = function() return 0 end, unlock = function() return true end } end,
} end
ngx = {
    ERR = 1, INFO = 2, WARN = 3, NOTICE = 4, config = { subsystem = "http" }, shared = { internalstore = dict },
    update_time = function() clock = clock + 0.01 end, now = function() return clock end,
    worker = { id = function() return 0 end, pid = function() return 1 end, exiting = function() return false end },
    timer = { at = function(_, callback) timers[#timers+1] = callback; return true end },
}
io.open = function() if marker then return { read = function() return marker end, close = function() end } end end
os.remove = function() marker = nil; return true end
local function init_worker()
%s
end
init_worker()
if timers[1] then timers[1](false) end
assert(data["misc_ready_" .. captured] == "ok", "captured readiness was not published")
assert(data.serving_generation == "7\t" .. captured, "the generation did not claim serving when its worker started")
assert(data.serving_ready_7 == "ok", "its readiness was not published for GET /reload/generation")
if captured == "current" then
    assert(marker == nil, "matching marker not cleared")
else
    assert(data.misc_ready_current == nil, "old worker confirmed a new reload")
    assert(marker == "current", "old worker cleared a new marker")
end
"""
    run_lua(script % (marker, token, loading, body))


# The real init_worker block with a periodic timer. `init_workers` of the probe lets the cached clock go stale, as a slow
# phase does; DURING runs inside its init_worker().
EARLY_HARNESS = r"""
local data, marker = {}, "current"
local timers, periodic, fresh, runs = {}, nil, false, 0
local probe = {
    init_workers = function() fresh = false; return { ret = true, msg = "ok" } end,
    init_worker = function()
        runs = runs + 1
        if DURING then DURING() end
        return { ret = true, msg = "ok" }
    end,
}
local store = {
    get = function(_, key)
        if key == "plugins_order" then return { init_workers = { "probe" }, init_worker = { "probe" }, timer = {} } end
        if data[key] then return data[key] end
        return nil, "not found"
    end,
    set = function(_, key, value) data[key] = value; return true end,
}
local dict = {
    get = function(_, key) return data[key] end,
    set = function(_, key, value) data[key] = value; return true end,
    add = function(_, key, value) if data[key] ~= nil then return false, "exists" end; data[key] = value; return true end,
    delete = function(_, key) data[key] = nil end,
}
package.loaded["bunkerweb.reload_marker_token"] = "current"
package.loaded["bunkerweb.reload_generation_seq"] = 7
package.preload["bunkerweb.helpers"] = function() return {
    require_plugin = function() return probe end,
    new_plugin = function() return true, probe end,
    call_plugin = function(obj, method) return true, obj[method](obj) end,
} end
package.preload["bunkerweb.utils"] = function() return {
    get_variable = function(key) if key == "IS_LOADING" then return "no" end; return "info" end,
} end
package.preload["bunkerweb.logger"] = function() return { new = function() return { log = function() end } end } end
package.preload["bunkerweb.datastore"] = function() return { new = function() return store end } end
-- A lock that never blocks: only the block's own guard can keep a worker from entering the work twice.
package.preload["resty.lock"] = function() return {
    new = function() return { lock = function() return 0 end, unlock = function() return true end } end,
} end
ngx = {
    ERR = 1, INFO = 2, WARN = 3, NOTICE = 4, config = { subsystem = "http" }, shared = { internalstore = dict },
    update_time = function() fresh = true end, now = function() return 0 end,
    worker = { id = function() return 0 end, pid = function() return 1 end, exiting = function() return false end },
    timer = {
        at = function(delay, callback) timers[#timers + 1] = { delay = delay, fn = callback, fresh = fresh }; return true end,
        every = function(delay, callback) periodic = { delay = delay, fn = callback }; return true end,
    },
}
io.open = function() if marker then return { read = function() return marker end, close = function() end } end end
os.remove = function() marker = nil; return true end
local function init_worker()
%s
end
init_worker()
assert(periodic and periodic.delay == 5, "the recurrent work must stay every 5 s")
local early
for _, timer in ipairs(timers) do
    if timer.delay < periodic.delay then assert(not early, "one early timer only"); early = timer end
end
assert(early, "readiness waits for the first periodic tick")
"""


def run_early(body, during="nil"):
    source = (ROOT / "src/common/confs/init-worker-lua.conf").read_text()
    block = source.split("init_worker_by_lua_block {", 1)[1].rsplit("\n}", 1)[0]
    run_lua(f"local DURING\n{EARLY_HARNESS % block}\n{body}")


def test_readiness_does_not_wait_for_the_first_periodic_tick():
    run_early("""
-- Above the 100 ms after which the master signals the old workers, and far below the periodic tick.
assert(early.delay >= 0.5 and early.delay <= 1, early.delay)
assert(early.fresh, "the delay was counted from a stale cached time")
assert(marker == "current" and data.serving_ready_7 == nil, "confirmed before the old workers were signalled")
early.fn(false)
assert(data.misc_ready_current == "ok" and data.serving_ready_7 == "ok" and marker == nil, "not confirmed")
periodic.fn(false)
assert(runs == 1, "init_worker() ran " .. runs .. " times")
""")


def test_an_exiting_worker_confirms_nothing_from_its_early_timer():
    run_early("""
early.fn(true)
assert(runs == 0 and data.misc_ready_current == nil and marker == "current")
""")


def test_a_periodic_tick_during_a_slow_init_worker_neither_repeats_it_nor_confirms():
    run_early("""
DURING = function()
    DURING = nil
    periodic.fn(false)
    assert(data.misc_ready_current == nil and marker == "current", "confirmed while init_worker() was still running")
end
early.fn(false)
assert(runs == 1, "init_worker() ran " .. runs .. " times in one worker")
assert(data.misc_ready_current == "ok" and marker == nil)
""")


@pytest.mark.parametrize("loading", ["no", "yes"])
def test_a_worker_told_to_stop_reports_its_generation_before_any_readiness(loading):
    # NGINX runs the pending timers of a worker it told to stop with premature=true. A loading generation has no
    # periodic timer of its own and is the one the first real reload replaces.
    source = (ROOT / "src/common/confs/init-worker-lua.conf").read_text()
    block = source.split("init_worker_by_lua_block {", 1)[1].rsplit("\n}", 1)[0]
    harness = (EARLY_HARNESS % block).split("init_worker()\nassert(periodic", 1)[0]
    harness = harness.replace('if key == "IS_LOADING" then return "no" end', f'if key == "IS_LOADING" then return "{loading}" end')
    harness = harness.replace("every = function(delay, callback) periodic =", "every = function(delay, callback) every[#every + 1] = callback; periodic =")
    run_lua(f"""
local DURING
local every = {{}}
{harness}
-- Four workers of one generation, each running the block and then told to stop.
ngx.worker.count = function() return 4 end
dict.incr = function(_, key, value, init) data[key] = (data[key] or init) + value; return data[key] end
for _ = 1, 4 do init_worker() end
assert(data.retired_generation_7 == nil, "a running worker reported itself stopped")
local told = {{}}
for _, callback in ipairs(every) do callback(false) end
assert(data.retired_generation_7 == nil, "a tick of a running worker counted as a stop")
for i, callback in ipairs(every) do
    callback(true)
    told[#told + 1] = data.retired_generation_7 or "-"
end
-- The periodic 5 s timers of the loaded generation are in `every` too: only the last report may set the flag.
assert(data.retired_generation_7 == "ok", "the replaced generation never reports that it was told to stop")
assert(told[1] == "-" and told[3] == "-", "reported before the last worker was told to stop: " .. table.concat(told, ","))
""")
