"""A generation claims a reload's token when its cycle is the one that reload's signal started, however long the parse.

The real POST /reload body (api.lua) runs against a fake clock, then the real token capture of init-lua.conf. `cycle()`
is one nginx configuration cycle: nginx refreshes `ngx.now()` when it begins one, parses, then runs init_by_lua.
"""

import re
import shutil

import pytest

from test_reload_readiness_lua import API, ROOT, function, run_lua

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="lua is not installed")


def capture(template):
    """The part of an init template that decides which reload token this cycle carries."""
    source = (ROOT / "src/common/confs" / template).read_text(encoding="utf-8")
    start = source.index("local function read_reload_marker()")
    last = 'package.loaded["bunkerweb.reload_marker_token"] = reload_token or false'
    return source[start : source.index(last) + len(last)]


def api_functions():
    names = ("confirm_reload", "keep_reload_ticket", "reload_locked")
    return "\n".join(function(name) for name in names if re.search(rf"^local function {name}\(", API.read_text(), re.M))


HARNESS = r"""
local MARKER = "/var/tmp/bunkerweb_reloading"
local clock, cached = 1000.0, 1000.0 -- the wall clock, and what ngx.now() answers
local files, data, errors = {}, {}, {}
local refuse_set = false
ngx = {
    now = function() return cached end,
    update_time = function() cached = clock end,
    sleep = function(seconds) clock = clock + seconds; cached = clock end,
}
os.time = function() return math.floor(clock) end
internalstore = {
    get = function(_, key) return data[key] end,
    set = function(_, key, value)
        if refuse_set and key == "reload_ticket" then return false, "no memory" end
        data[key] = value
        return true
    end,
    delete = function(_, key) data[key] = nil end,
}
shared = { internalstore = internalstore }
open = function(path, mode)
    if mode == "w" then
        return { write = function(_, value) files[path] = value; return true end, close = function() return true end }
    end
    if files[path] then return { read = function() return files[path] end, close = function() end } end
    return nil, "No such file"
end
RELOAD_CONFIRM_TIMEOUT, RELOAD_ANSWER_BUDGET = 20, 25
HTTP_INTERNAL_SERVER_ERROR, HTTP_OK, HTTP_SERVICE_UNAVAILABLE, ERR, NOTICE = 500, 200, 503, 1, 2
VARIABLES_PATH = "/etc/nginx/variables.env"
logger = { log = function(_, level, message) if level == ERR then errors[#errors + 1] = message end end }
check_audit_storage = function() return true end
test_nginx_conf = function() return true, "syntax is ok" end
local next_token
new_swap_token = function() return next_token end
read_reload_marker = function() return files[MARKER] end
clear_reload_marker = function(token) if files[MARKER] == token then files[MARKER] = nil end end
get_master_pid = function() return 1 end
kill = function() return true end
__API__

local function http_init()
__HTTP__
    return reload_token
end
local function stream_init()
__STREAM__
    return reload_token
end

-- POST /reload, answered without readiness after the whole confirm wait
local function api_reload(token)
    next_token = token
    clock = clock + 0.002 -- a signal is never sent in the millisecond an earlier cycle began
    local status, _, message, generation = reload_locked("yes")
    assert(status == 500 and generation == token, tostring(status) .. " " .. tostring(message))
end
-- nginx begins a cycle now; the returned function ends its parse `parse` seconds later and runs init_by_lua
local function cycle()
    clock = clock + 0.002
    local started = clock
    return function(parse, init)
        clock = math.max(clock, started + parse)
        cached = started
        local token = (init or http_init)()
        cached = clock
        return token or false
    end
end
local function expect(got, wanted, what)
    assert(got == wanted, what .. ": claimed " .. tostring(got) .. ", expected " .. tostring(wanted))
end
"""


def run(scenario):
    script = HARNESS.replace("__API__", api_functions()).replace("__HTTP__", capture("init-lua.conf"))
    run_lua(script.replace("__STREAM__", capture("init-stream-lua.conf")) + scenario)


def test_a_parse_that_outlasts_the_confirm_window_still_claims_its_token():
    run(r"""
next_token = "a"
local signalled = clock
local status, _, message = reload_locked("yes")
assert(status == 500 and message:find("timed out waiting"), message)
assert(files[MARKER] == nil, "/health must stop answering reloading")
-- the cycle began with the signal, 20 s before the answer, and its parse ends 20 s after it
clock = signalled
expect(cycle()(40), "a", "the late generation")
""")


@pytest.mark.parametrize("parse", [1, 30], ids=["after a confirmed reload", "after an unconfirmed one"])
def test_a_manual_reload_does_not_claim_a_token_already_claimed(parse):
    run(r"""
local signalled = clock
api_reload("a")
clock = signalled
expect(cycle()(%d), "a", "the reload's own cycle")
files[MARKER] = nil
expect(cycle()(1), false, "a manual reload right after it")
clock = clock + 600
expect(cycle()(1), false, "a manual reload much later")
""" % parse)


def test_a_manual_reload_after_a_refused_parse_does_not_claim_the_token():
    # nginx refused the configuration while parsing it: init never ran, only time tells the next cycle apart
    run(r"""
api_reload("a")
expect(cycle()(1), false, "a manual reload after a refused one")
""")


def test_a_rejected_init_does_not_leave_its_token_for_the_next_cycle():
    run(r"""
local signalled = clock
api_reload("a")
clock = signalled
expect(cycle()(1), "a", "the cycle whose init then aborts")
expect(cycle()(1), false, "the next cycle")
""")


def test_a_second_reload_asked_during_the_first_parse_goes_to_the_next_cycle():
    run(r"""
local signalled = clock
api_reload("a")
local answered = clock
clock = signalled
local first = cycle() -- the cycle a's signal started: still parsing when b is asked
clock = answered
api_reload("b")
expect(first(60), "a", "the first cycle, still parsing when b was asked")
expect(cycle()(60), "b", "the cycle nginx starts for the pending signal")
expect(cycle()(1), false, "a manual reload after both")
""")


def test_a_reload_asked_while_a_manual_cycle_parses_is_claimed_by_the_next_one():
    run(r"""
local manual = cycle()
api_reload("a")
expect(manual(60), false, "a cycle that began before the signal")
expect(cycle()(30), "a", "the cycle of the pending signal")
""")


def test_two_signals_merged_into_one_cycle_claim_the_newest_token_only():
    # nginx folds two pending HUPs into one reload: the caller of `a` is told pending, the caller of `b` ready
    run(r"""
local manual = cycle()
api_reload("a")
api_reload("b")
expect(manual(60), false, "a cycle that began before both")
expect(cycle()(30), "b", "the one cycle for both signals")
expect(cycle()(1), false, "the next cycle")
""")


def test_a_worker_killed_before_its_signal_leaves_nothing_for_a_later_cycle_or_a_start():
    run(r"""
next_token = "a"
kill = function() error("worker killed") end
assert(not pcall(reload_locked, "yes"))
clock = clock + 60
files[MARKER] = nil -- entrypoint.sh and start.sh remove it
expect(cycle()(1), false, "a manual reload")
data = {} -- a restart starts with an empty shared dict
expect(cycle()(1), false, "a start")
""")


@pytest.mark.parametrize("order", ["http_init, stream_init", "stream_init, http_init"], ids=["http first", "stream first"])
def test_http_and_stream_init_of_one_cycle_both_carry_the_token(order):
    run(r"""
local signalled = clock
api_reload("a")
files[MARKER], clock = "a", signalled -- still inside the confirm window
local first, second = %s
local finish = cycle()
expect(finish(1, first), "a", "first init")
expect(finish(1, second), "a", "second init")
""" % order)


def test_a_token_that_cannot_be_kept_is_logged_and_the_marker_still_works():
    run(r"""
refuse_set = true
data.reload_ticket = "1.000 stale\n"
local signalled = clock
api_reload("a")
assert(#errors > 0 and table.concat(errors):find("no memory"), "the failure to keep the token is silent")
files[MARKER], clock = "a", signalled
expect(cycle()(1), "a", "inside the confirm window, from the marker")
files[MARKER] = nil
expect(cycle()(1), false, "after it")
""")
