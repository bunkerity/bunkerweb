"""The stream worker timer chain survives an early return, a raised error and a dropped dispatch.

Runs the real `init_worker_by_lua_block` of init-stream-lua.conf in plain Lua. The harness models
`ngx.timer.at` (one-shots), `ngx.timer.every` (NGINX arms the next tick before it dispatches this one, so a
dispatch that never enters Lua does not stop later ticks) and a dispatch that can be dropped.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CONF = ROOT / "src" / "common" / "confs" / "init-stream-lua.conf"
LUA = shutil.which("lua") or shutil.which("luajit")

pytestmark = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")


def _lua_block(path: Path, directive: str) -> str:
    source = path.read_text(encoding="utf-8")
    start = source.index("{", source.index(f"{directive}_by_lua_block"))
    body_start, depth = start + 1, 0
    for index in range(start, len(source)):
        depth += source[index] == "{"
        depth -= source[index] == "}"
        if depth == 0:
            return source[body_start:index]
    raise AssertionError(f"unbalanced {directive}_by_lua_block")


PREAMBLE = (
    r"""
calls, timers, periodic, attempts, LOGS = {}, {}, nil, 0, {}
VARS = { IS_LOADING = "no", TIMERS_LOG_LEVEL = "info" }
RECONCILES = 0
ngx = {
    ERR = "ERR", INFO = "INFO", WARN = "WARN",
    worker = { id = function() return 0 end, pid = function() return 1 end },
    shared = { internalstore_stream = {} },
    timer = {
        at = function(delay, fn)
            if delay == 0 and FAIL_IMMEDIATE then return nil, "no immediate slot" end
            timers[#timers + 1] = { delay = delay, fn = fn }
            return true
        end,
        every = function(delay, fn)
            attempts = attempts + 1
            if attempts <= (FAIL_REGISTRATIONS or 0) then
                if attempts == 1 then error("no periodic slot") end
                return nil, "no periodic slot"
            end
            assert(not periodic and delay == 5)
            periodic = { delay = delay, fn = fn }
            return true
        end,
    },
}

package.loaded["bunkerweb.ban_sync"] = { reconcile = function() RECONCILES = RECONCILES + 1 return true end }
package.loaded["bunkerweb.logger"] = { new = function() return { log = function(_, level, msg) LOGS[#LOGS + 1] = { level, msg } end } end }
package.loaded["bunkerweb.utils"] = { get_variable = function(name) return VARS[name] end }
package.loaded["bunkerweb.helpers"] = {
    require_plugin = function(id) return { id = id, timer = function() end } end,
    new_plugin = function(plugin) return true, plugin end,
    call_plugin = function(plugin)
        if RAISE_IN == plugin.id then error("plugin exploded") end
        calls[#calls + 1] = plugin.id
        return true, { ret = true, msg = "ok" }
    end,
}
-- ORDER_HOOK runs on a plugins_order lookup and may raise or re-enter the timer.
package.loaded["bunkerweb.datastore"] = {
    new = function()
        return {
            get = function(_, key)
                if key == "plugins_order" then
                    if ORDER_HOOK then ORDER_HOOK() end
                    if NO_ORDER then return nil, "not found" end
                    return { timer = { "badbehavior", "metrics" } }
                end
                return { stream = "yes" }
            end,
        }
    end,
}

local function run() """
    + "\n"
    + "@@BODY@@"
    + r"""
end
run()

-- What NGINX delivers next: the periodic timer when one is armed, else the first one-shot at `delay`.
-- A dropped dispatch consumes a one-shot only: NGINX copies a periodic timer before entering Lua.
function fire(delay, drop)
    local event = periodic
    for i, t in ipairs(timers) do
        if t.delay == delay then event = table.remove(timers, i) break end
    end
    assert(event, "the timer chain is dead: nothing is armed")
    if not drop then event.fn(false) end
    return event
end
function logged(text, level)
    for _, row in ipairs(LOGS) do
        if (not level or row[1] == level) and tostring(row[2]):find(text, 1, true) then return true end
    end
    return false
end
BOTH = "badbehavior,metrics"
"""
)


def run(body, setup=""):
    script = PREAMBLE.replace("@@BODY@@", _lua_block(CONF, "init_worker"))
    script = setup + script + body
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_regular_tick_runs_the_stream_timers_and_bans():
    run("""
fire(0)
assert(table.concat(calls, ",") == BOTH, table.concat(calls, ","))
assert(RECONCILES == 1)
""")


@pytest.mark.parametrize("early", ["loading", "no_order"])
def test_an_early_return_does_not_stop_later_ticks(early):
    run(('VARS.IS_LOADING = "yes"\n' if early == "loading" else "NO_ORDER = true\n") + """
fire(0)
assert(#calls == 0, "the early-return tick ran the plugin timers")
VARS.IS_LOADING, NO_ORDER = "no", false
fire(5)
assert(table.concat(calls, ",") == BOTH, table.concat(calls, ","))
""")


def test_a_loading_tick_still_reconciles_bans():
    run("""
VARS.IS_LOADING = "yes"
fire(0)
assert(RECONCILES == 1 and #calls == 0)
""")


@pytest.mark.parametrize("where", ["order", "plugin"])
def test_a_raised_error_does_not_stop_later_ticks(where):
    hook = 'ORDER_HOOK = function() ORDER_HOOK = nil error("order lookup failed") end' if where == "order" else 'RAISE_IN = "badbehavior"'
    run(
        hook + """
fire(0)
assert(logged("failed", "ERR") or logged("exploded", "ERR"), "the failed tick was not logged")
RAISE_IN, calls = nil, {}
fire(5)
assert(table.concat(calls, ",") == BOTH, "the chain stopped after a raised error: " .. table.concat(calls, ","))
""",
    )


@pytest.mark.parametrize("dropped", ["immediate", "periodic"])
def test_a_dropped_dispatch_does_not_stop_later_ticks(dropped):
    run(
        ("fire(0, true)\n" if dropped == "immediate" else "fire(0)\ncalls = {}\nfire(5, true)\n") + """
fire(5)
assert(table.concat(calls, ",") == BOTH, "the chain stopped after a dropped dispatch: " .. table.concat(calls, ","))
""",
    )


def test_no_tick_runs_after_the_worker_starts_exiting():
    run("""
local immediate = fire(0, true)
immediate.fn(true)
assert(logged("exiting", "WARN"))
local before = #timers
assert(#calls == 0)
if periodic then periodic.fn(false) end
immediate.fn(false)
assert(#calls == 0, "a tick ran after the worker started exiting: " .. table.concat(calls, ","))
assert(#timers == before, "an exiting worker armed a timer")
""")


def test_two_ticks_never_overlap():
    run("""
local nested
local tick = timers[1].fn
ORDER_HOOK = function()
    ORDER_HOOK = nil
    local before = #calls
    tick(false)
    nested = #calls - before
end
fire(0)
assert(nested == 0, "a tick ran inside a slow tick")
assert(table.concat(calls, ",") == BOTH, table.concat(calls, ","))
calls = {}
fire(5)
assert(table.concat(calls, ",") == BOTH, "the guard stayed set after a tick")
""")


def test_failed_periodic_registration_retries_with_capped_backoff():
    run(
        """
fire(0)
for _, delay in ipairs({5, 10, 20, 30, 30}) do fire(delay) end
assert(periodic, "the periodic timer was never registered")
assert(attempts == 6, attempts)
local failures = 0
for _, row in ipairs(LOGS) do
    if tostring(row[2]):find("no periodic slot", 1, true) then failures = failures + 1 end
end
assert(failures == 5, failures)
calls = {}
fire(5)
assert(table.concat(calls, ",") == BOTH)
""",
        setup="FAIL_REGISTRATIONS = 5\n",
    )


def test_failed_immediate_registration_leaves_the_periodic_timer_running():
    run(
        """
fire(5)
assert(table.concat(calls, ",") == BOTH, table.concat(calls, ","))
assert(logged("no immediate slot", "ERR"), "the failed registration was not logged")
""",
        setup="FAIL_IMMEDIATE = true\n",
    )
