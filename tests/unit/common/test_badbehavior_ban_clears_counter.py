"""Banning an IP must delete the Bad Behavior counter the ban was derived from (issue #3818).

Complement to ``test_remove_ban_clears_badbehavior_state.py`` (the ``utils.remove_ban`` purge). That purge runs in the VM that
owns the *ban*; this one runs in the VM that owns the *counter*, at the moment the ban is created. It covers what an unban can
never do: when a ban simply lapses nothing calls ``remove_ban``, so the counter that produced it is still at the threshold and
the first offence after the expiry re-bans at once (``expiry_one_offence_is_not_enough`` in ``tests/core/badbehavior.yml``). It
also reaches a Stream service without Redis, whose counter lives in ``datastore_stream`` where the HTTP-side unban cannot go.

Why the counter may go at ban time: once banned, ``log()`` returns early and the timer skips banned IPs before ``increase()``,
so nothing reads the key again until the ban is lifted. Pending ``plugin_badbehavior_decr`` entries must neither resurrect
the old counter nor subtract from a later one (pinned below, local and Redis).

Delete the counter on success or confirmed Redis publication, even if the primary local write failed.
Deleting it when neither succeeded would reset an attacker's progress while the ban never sticks.

Harness: pytest driving stand-alone Lua. The real ``badbehavior.lua``, ``middleclass.lua`` and ``rediskeys.lua`` run; the
plugin base class, ``cjson``, ``bunkerweb.utils``, the metrics module, the datastore and the clusterstore are stubs. The
counter a test asserts on is the one ``increase()`` really wrote, and the Redis key is the one ``rediskeys`` really spells.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BADBEHAVIOR_LUA = ROOT / "src" / "common" / "core" / "badbehavior" / "badbehavior.lua"
MIDDLECLASS_LUA = ROOT / "src" / "bw" / "lua" / "middleclass.lua"
REDISKEYS_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "rediskeys.lua"

LUA = shutil.which("lua") or shutil.which("luajit")
needs_lua = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")


PREAMBLE = r"""
local BADBEHAVIOR, MIDDLECLASS, REDISKEYS, subsystem = arg[1], arg[2], arg[3], arg[4]

-- cjson: opaque round-trip tokens, so a test can never accidentally depend on the JSON text.
local encoded, next_json = {}, 0
local json = {
    encode = function(value)
        next_json = next_json + 1
        local key = "json:" .. next_json
        encoded[key] = value
        return key
    end,
    decode = function(value)
        if encoded[value] == nil then error("invalid json") end
        return encoded[value]
    end,
}
package.preload["cjson"] = function() return json end

local class = dofile(MIDDLECLASS)
package.preload["middleclass"] = function() return class end

ngx = {
    var = {},
    ERR = 3,
    WARN = 4,
    NOTICE = 5,
    null = {},
    config = { subsystem = subsystem },
    worker = { id = function() return 0 end },
    shared = { datastore = {}, datastore_stream = {} },
}

-- Datastore: `store` holds the counters, `lists` the incr/decr work queues, `deletes` every key
-- the module asked to remove (so a test can tell "never written" from "written then deleted").
local store, ttls, lists, deletes = {}, {}, {}, {}
local datastore = {
    dict = {
        rpush = function(_, key, value)
            lists[key] = lists[key] or {}
            lists[key][#lists[key] + 1] = value
            return true
        end,
    },
    llen = function(_, key) return #(lists[key] or {}) end,
    lpop = function(_, key)
        local list = lists[key] or {}
        if #list == 0 then return nil, "empty list" end
        return table.remove(list, 1)
    end,
    get = function(_, key)
        if store[key] == nil then return nil, "not found" end
        return store[key]
    end,
    set_with_retries = function(_, key, value, ttl)
        store[key], ttls[key] = value, ttl
        return true, "success"
    end,
    delete = function(_, key)
        deletes[#deletes + 1] = key
        store[key], ttls[key] = nil, nil
        return true, "success"
    end,
}

-- Run the actual EVAL bodies so a premature Redis ban is visible even if add_ban is never called.
local redis_calls, redis_counters, redis_ttls = {}, {}, {}
local redis_bans, redis_epochs, scripts = {}, {}, {}
local function command(op, key, value, _, ttl)
    if op == "INCR" or op == "DECR" then
        redis_counters[key] = (redis_counters[key] or 0) + (op == "INCR" and 1 or -1)
        return redis_counters[key]
    elseif op == "EXPIRE" then
        redis_ttls[key] = tonumber(value)
    elseif op == "TTL" then
        return redis_ttls[key] or -1
    elseif op == "GET" then
        return redis_counters[key] or redis_epochs[key] or false
    elseif op == "DEL" then
        redis_counters[key], redis_ttls[key] = nil, nil
        if value then redis_epochs[value], redis_ttls[value] = nil, nil end
    elseif op == "SET" and key:match("^bans_") then
        redis_bans[key] = tonumber(ttl) or 0
    elseif op == "SET" then
        redis_epochs[key], redis_ttls[key] = value, assert(tonumber(ttl))
    else
        error("unexpected Redis command " .. op .. " " .. key)
    end
    return 1
end
local function eval(script, nkeys, ...)
    if not scripts[script] then
        scripts[script] = assert((loadstring or load)("local redis, KEYS, ARGV = ...\n" .. script))
    end
    local keys, argv = {}, {}
    for i, v in ipairs({...}) do
        if i <= nkeys then keys[i] = v else argv[i - nkeys] = tostring(v) end
    end
    return scripts[script]({call = command, pcall = command}, keys, argv)
end
local redis_connect_ok, redis_connect_calls = true, 0
local redis_del_error = nil
local redis_del_returns_zero = false
local clusterstore = {
    connect = function()
        redis_connect_calls = redis_connect_calls + 1
        if redis_connect_ok then return true end
        return false, "redis unavailable"
    end,
    call = function(_, ...)
        local arguments = { ... }
        redis_calls[#redis_calls + 1] = arguments
        if arguments[1] == "eval" then
            assert(arguments[2]:find('"EXPIRE"', 1, true), "Redis counter has no expiry")
            return eval(select(2, ...))
        end
        if arguments[1] == "del" then
            if redis_del_error then return false, redis_del_error end
            redis_counters[arguments[2]], redis_ttls[arguments[2]] = nil, nil
            -- Redis answers 0 when the key was not there. 0 is TRUTHY in Lua, so a test must be able
            -- to produce it: `if not deleted` is the right guard, `deleted == 0` is not a failure.
            if redis_del_returns_zero then return 0 end
            return 1
        end
        return true
    end,
    close = function() return true end,
}

-- utils: the symbols `badbehavior.lua` localises at load time, plus `get_variable` for the real rediskeys.
local add_ban_ok, add_ban_err, published = true, nil, nil
local add_ban_calls, remove_ban_calls = {}, {}
local banned, whitelisted = {}, {}
local now, lookup_delay, lookups = 10000, 0, 0
-- A real counter may expire between ticks, before the queued decrements run.
local function advance_to(t)
    local function expire(counters, lifetimes)
        for key, ttl in pairs(lifetimes) do
            assert(ttl > 0 and ttl < math.huge, "counter TTL must be positive and finite")
            if ttl <= t - now then
                counters[key], lifetimes[key] = nil, nil
                if counters == redis_counters then redis_epochs[key] = nil end
            else
                lifetimes[key] = ttl - (t - now)
            end
        end
    end
    expire(store, ttls)
    expire(redis_counters, redis_ttls)
    now = t
end

local cluster_nodes = nil
local nonce = 0
package.preload["bunkerweb.utils"] = function()
    return {
        rand = function() nonce = nonce + 1 return tostring(nonce) end,
        add_ban = function(ip, reason, ban_time, server_name, country, ban_scope, reason_data)
            add_ban_calls[#add_ban_calls + 1] = {
                ip = ip,
                reason = reason,
                ban_time = ban_time,
                server_name = server_name,
                country = country,
                ban_scope = ban_scope,
                reason_data = reason_data,
                -- How far the replay had gone when the ban was placed.
                lookups = lookups,
                redis_calls = #redis_calls,
            }
            return add_ban_ok, add_ban_err or (add_ban_ok and "success" or "can't save ban"), published
        end,
        remove_ban = function(ip, server_name, ban_scope)
            remove_ban_calls[#remove_ban_calls + 1] = { ip = ip, server_name = server_name, ban_scope = ban_scope }
            return true, "success"
        end,
        is_whitelisted = function() return false end,
        is_ip_whitelisted = function(ip, server)
            local match = whitelisted[server .. "/" .. ip] or whitelisted[ip]
            if match == "error" then return nil, "lookup failed" end
            return match or false, "ip"
        end,
        is_banned = function(ip, server_name)
            now, lookups = now + lookup_delay, lookups + 1
            return banned[server_name .. "/" .. ip] or banned[ip] or false
        end,
        get_security_mode = function() return "block" end,
        get_variable = function(name)
            if name == "REDIS_CLUSTER_NODES" then return cluster_nodes end
            return nil
        end,
    }
end

-- The real key spelling: local datastore keys and Redis keys differ, and cluster mode hash-tags the IP.
package.preload["bunkerweb.rediskeys"] = function() return dofile(REDISKEYS) end

-- The ban evidence store is a separate module with its own tests; keep what the timer hands it.
local evidence = {}
package.preload["metrics/metrics"] = function()
    return {
        new = function()
            return {
                store_ban_evidence = function(_, events, meta)
                    evidence[#evidence + 1] = { events = events, meta = meta }
                    return events
                end,
            }
        end,
    }
end

-- Plugin base class: the methods `badbehavior.lua` inherits, no more.
local logs, metric_writes, metric_tables = {}, 0, { increments = {} }
local plugin = class("plugin")
function plugin:initialize(id, ctx)
    self.id = id
    self.ctx = ctx
end
function plugin:ret(ret, msg) return ret, msg end
function plugin:set_metric(_, _, _) metric_writes = metric_writes + 1 end
function plugin:get_metric(_, key) return metric_tables[key] end
function plugin:log_throttled(_, _, msg) logs[#logs + 1] = msg end
function plugin:flush_log_recaps() return true end
package.preload["bunkerweb.plugin"] = function() return plugin end

os.time = function() return now end
local badbehavior = dofile(BADBEHAVIOR)

local function new_plugin()
    local instance = badbehavior:new({ bw = {} })
    instance.datastore = datastore
    instance.clusterstore = clusterstore
    instance.logger = { log = function(_, _, message) logs[#logs + 1] = message end }
    instance.variables = {}
    instance.use_redis = false
    return instance
end

-- Queue one increment operation, shaped exactly like `badbehavior:log()` builds it.
local function queue_offence(options)
    lists["plugin_badbehavior_incr"] = lists["plugin_badbehavior_incr"] or {}
    local queue = lists["plugin_badbehavior_incr"]
    queue[#queue + 1] = json.encode({
        ip = options.ip or "192.0.2.1",
        count_time = options.count_time or 60,
        ban_time = options.ban_time or 86400,
        threshold = options.threshold or 5,
        use_redis = options.use_redis or false,
        server_name = options.server_name or "www.example.com",
        security_mode = options.security_mode or "block",
        country = options.country or "FR",
        timestamp = options.timestamp or now,
        status = options.status or "403",
        ban_scope = options.ban_scope or "global",
    })
end

local function redis_del_keys()
    local keys = {}
    for _, call in ipairs(redis_calls) do
        if call[1] == "del" then
            for index = 2, #call do keys[#keys + 1] = call[index] end
        end
    end
    return keys
end

local function deleted_once(key)
    local seen = 0
    for _, deleted in ipairs(deletes) do
        if deleted == key then seen = seen + 1 end
    end
    return seen
end

-- Make every queued decrement due now, as it is once COUNT_TIME has elapsed.
local function make_decrements_due()
    for _, token in ipairs(lists["plugin_badbehavior_decr"] or {}) do encoded[token].timestamp = 1 end
end
"""


def _run(body: str, subsystem: str = "http") -> None:
    assert LUA is not None
    result = subprocess.run(
        [LUA, "-", str(BADBEHAVIOR_LUA), str(MIDDLECLASS_LUA), str(REDISKEYS_LUA), subsystem],
        input=PREAMBLE + body,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@needs_lua
@pytest.mark.parametrize("scope", ["global", "service"])
@pytest.mark.parametrize("redis", [False, True])
@pytest.mark.parametrize(
    ("ages", "fresh"),
    [
        pytest.param(range(2700, -1, -300), 1, id="sparse-404s"),
        pytest.param(range(10, 0, -1), 10, id="fresh-burst"),
        pytest.param([80, 5, 65, 20], 2, id="mixed"),
        pytest.param([61, 60, 59], 2, id="inclusive-boundary"),
    ],
)
def test_backlog_counts_only_events_in_the_window(scope, redis, ages, fresh):
    _run(f"""
local bb = new_plugin()
local scope, redis = "{scope}", {str(redis).lower()}
local expected = {fresh}
local deadlines = {{}}
for _, age in ipairs({{{", ".join(map(str, ages))}}}) do
    queue_offence({{ threshold = 10, status = "404", timestamp = now - age, ban_scope = scope, use_redis = redis }})
    if age <= 60 then deadlines[#deadlines + 1] = now - age + 60 end
end
assert(bb:timer())
assert(#add_ban_calls == (expected == 10 and 1 or 0), "wrong ban decision for queued 404s")
local suffix = (scope == "service" and "www.example.com_" or "") .. "192.0.2.1"
local remaining = expected < 10 and expected or nil
assert(store["plugin_badbehavior_count_" .. suffix] == remaining, "wrong local count")
if redis then
    assert(redis_counters["plugin_bad_behavior_" .. suffix] == remaining, "wrong Redis count")
    assert(#redis_calls == expected + #add_ban_calls, "unexpected Redis increment")
else
    assert(#redis_calls == 0)
end
local pending = lists.plugin_badbehavior_decr
assert(#pending == expected, "wrong number of decrements")
for i, token in ipairs(pending) do
    assert(json.decode(token).timestamp == deadlines[i], "decrement scheduled from drain time")
end
now = now + 61
assert(bb:timer())
assert(not next(store) and not next(redis_counters) and #pending == 0)
""")


@needs_lua
@pytest.mark.parametrize("scope", ["global", "service"])
@pytest.mark.parametrize("redis", [False, True])
@pytest.mark.parametrize(
    ("window", "ages", "threshold", "bans", "after_ban"),
    [
        pytest.param(2, [4] * 5, 5, 1, 0, id="shorter-than-tick"),
        pytest.param(60, [5] * 10, 10, 1, 0, id="default-window-normal-tick"),
        pytest.param(60, [120] * 10, 10, 1, 0, id="default-window-delayed-tick"),
        pytest.param(2, [30, 7, 8, 6, 8, 7, 1], 5, 1, 1, id="out-of-order-peak-before-tail"),
        pytest.param(2, [1, 3, 2, 1, 3], 5, 1, 0, id="straddles-cutoff"),
        pytest.param(2, [4, 4, 2, 1, 1], 5, 0, 0, id="one-second-too-wide"),
        pytest.param(0, [4] * 5, 5, 1, 0, id="same-second-delayed"),
    ],
)
def test_batch_threshold_uses_event_times_but_only_live_events_enter_storage(scope, redis, window, ages, threshold, bans, after_ban):
    _run(f"""
local bb = new_plugin()
local scope, redis = "{scope}", {str(redis).lower()}
local deadlines = {{}}
for _, age in ipairs({{{", ".join(map(str, ages))}}}) do
    queue_offence({{ timestamp = now - age, threshold = {threshold}, count_time = {window}, ban_scope = scope, use_redis = redis }})
    if age <= {window} then deadlines[#deadlines + 1] = now - age + {window} end
end
assert(bb:timer())
assert(#add_ban_calls == {bans}, "wrong number of bans: " .. #add_ban_calls)
if #add_ban_calls > 0 then
    assert(add_ban_calls[1].ban_scope == scope and evidence[1].meta.counter == {threshold})
    assert(not next(store) and not next(redis_counters))
end
-- Live events that follow the ban in the same run are not counted any more.
for _ = 1, {after_ban} do table.remove(deadlines) end
local pending = lists.plugin_badbehavior_decr or {{}}
assert(#pending == #deadlines, "expired events must never be persisted")
for i, token in ipairs(pending) do assert(json.decode(token).timestamp == deadlines[i]) end
assert(#redis_calls == (redis and #deadlines + {bans} or 0), "unexpected Redis write")
""")


@needs_lua
def test_delayed_bursts_are_isolated_by_ip_and_scope_but_global_spans_services():
    _run("""
local bb = new_plugin()
for _, server in ipairs({ "www", "api" }) do
    for _, scope in ipairs({ "global", "service" }) do
        for _, ip in ipairs({ "192.0.2.1", "192.0.2.2" }) do
            queue_offence({ timestamp = now - 4, count_time = 2, threshold = 3, ip = ip, server_name = server, ban_scope = scope })
        end
    end
end
queue_offence({ timestamp = now - 4, count_time = 2, threshold = 3, ip = "192.0.2.2", server_name = "api", ban_scope = "global" })
assert(bb:timer())
assert(#add_ban_calls == 1 and add_ban_calls[1].ip == "192.0.2.2" and add_ban_calls[1].ban_scope == "global")
assert(evidence[1].meta.counter == 3)
""")


@needs_lua
@pytest.mark.parametrize("redis", [False, True])
def test_default_window_includes_live_counter_from_previous_tick(redis):
    _run(f"""
local bb = new_plugin()
for _ = 1, 9 do queue_offence({{ threshold = 10, use_redis = {str(redis).lower()} }}) end
now = now + 5
assert(bb:timer() and #add_ban_calls == 0)
queue_offence({{ threshold = 10, use_redis = {str(redis).lower()} }})
now = now + 5
assert(bb:timer() and #add_ban_calls == 1)
assert(evidence[1].meta.counter == 10)
""")


@needs_lua
@pytest.mark.parametrize("scope", ["global", "service"])
@pytest.mark.parametrize("redis", [False, True])
@pytest.mark.parametrize(("last", "bans"), [(61, 1), (62, 1), (63, 0)])
def test_cross_drain_threshold_counts_events_through_the_deadline(scope, redis, last, bans):
    _run(f"""
local bb, start = new_plugin(), now
local scope, redis = "{scope}", {str(redis).lower()}
local function hit(second)
    queue_offence({{ timestamp = start + second, threshold = 10, ban_scope = scope, use_redis = redis }})
end
for _ = 1, 8 do hit(2) end
for tick = 5, 65, 5 do
    if tick == 60 then hit(56) end
    if tick == 65 then hit({last}) end
    advance_to(start + tick)
    assert(bb:timer())
    assert(#add_ban_calls == (tick == 65 and {bans} or 0), "wrong ban count at tick " .. tick)
end
local suffix = (scope == "service" and "www.example.com_" or "") .. "192.0.2.1"
local remaining = {bans} == 0 and 2 or nil
assert(store["plugin_badbehavior_count_" .. suffix] == remaining)
assert(#lists.plugin_badbehavior_decr == 2, "only the two later offences should remain queued")
if redis then
    assert(redis_counters["plugin_bad_behavior_" .. suffix] == remaining)
    assert(redis_calls[10][2]:find({bans} == 1 and '"INCR"' or '"DECR"', 1, true), "wrong Redis operation order")
end
if #add_ban_calls > 0 then
    assert(add_ban_calls[1].ban_scope == scope and evidence[1].meta.counter == 10)
end
""")


@needs_lua
@pytest.mark.parametrize("redis", [False, True])
@pytest.mark.parametrize(("window", "last", "bans"), [(0, 6, 0), (2, 6, 1), (2, 7, 1), (2, 8, 0), (5, 10, 1), (60, 65, 1)])
def test_counter_survives_until_the_tick_replaying_its_last_eligible_event(redis, window, last, bans):
    _run(f"""
local bb, start = new_plugin(), now
local function hit(second)
    queue_offence({{ timestamp = start + second, threshold = 2, count_time = {window}, use_redis = {str(redis).lower()} }})
end
hit(5)
for tick = 5, math.ceil({last} / 5) * 5, 5 do
    if tick - 5 < {last} and {last} <= tick then hit({last}) end
    advance_to(start + tick)
    assert(bb:timer())
end
assert(#add_ban_calls == {bans}, "wrong cross-tick ban count: " .. #add_ban_calls)
if #add_ban_calls > 0 then
    assert(evidence[1].meta.counter == 2)
    assert(not next(store) and not next(redis_counters))
end
""")


@needs_lua
@pytest.mark.parametrize("redis", [False, True])
def test_old_deadlines_cannot_erase_the_first_hit_after_a_ban_lapses(redis):
    _run(f"""
local bb, start = new_plugin(), now
local redis = {str(redis).lower()}
local function hit(second)
    queue_offence({{ timestamp = start + second, threshold = 2, ban_time = 10, use_redis = redis }})
end
hit(2)
hit(2)
advance_to(start + 5)
assert(bb:timer() and #add_ban_calls == 1)
assert(not next(store) and not next(redis_counters))
hit(61)
advance_to(start + 65)
assert(bb:timer() and #add_ban_calls == 1)
assert(store["plugin_badbehavior_count_192.0.2.1"] == 1, "old deadlines consumed a new counter")
if redis then assert(redis_counters["plugin_bad_behavior_192.0.2.1"] == 1) end
hit(66)
advance_to(start + 70)
assert(bb:timer() and #add_ban_calls == 2)
""")


@needs_lua
@pytest.mark.parametrize("scope", ["global", "service"])
@pytest.mark.parametrize("redis", [False, True])
@pytest.mark.parametrize("reset", ["ban", "unban"])
def test_old_deadlines_cannot_erase_a_counter_restarted_in_an_earlier_drain(scope, redis, reset):
    _run(f"""
local bb, start = new_plugin(), now
local scope, redis, reset = "{scope}", {str(redis).lower()}, "{reset}"
local suffix = (scope == "service" and "www.example.com_" or "") .. "192.0.2.1"
local function hit(second)
    queue_offence({{ timestamp = start + second, threshold = 2, ban_time = 10, ban_scope = scope, use_redis = redis }})
end
hit(2)
if reset == "ban" then hit(2) end
for tick = 5, 65, 5 do
    if tick == 60 then hit(56) end
    if tick == 65 then hit(64) end
    advance_to(start + tick)
    assert(bb:timer())
    if tick == 5 then
        if reset == "ban" then
            assert(#add_ban_calls == 1 and add_ban_calls[1].ban_time == 10)
        else
            -- An administrative unban purges the counter without touching the timer queue.
            datastore:delete("plugin_badbehavior_count_" .. suffix)
            redis_counters["plugin_bad_behavior_" .. suffix] = nil
            redis_ttls["plugin_bad_behavior_" .. suffix] = nil
        end
    elseif tick == 60 then
        assert(store["plugin_badbehavior_count_" .. suffix] == 1)
        if redis then assert(redis_counters["plugin_bad_behavior_" .. suffix] == 1) end
    end
end
assert(#add_ban_calls == (reset == "ban" and 2 or 1), "old deadlines consumed the hit at 56s")
assert(not next(store) and not next(redis_counters))
""")


@needs_lua
@pytest.mark.parametrize("scope", ["global", "service"])
def test_redis_decrement_checks_the_counter_recreated_on_another_node(scope):
    _run(f"""
local bb, start, scope = new_plugin(), now, "{scope}"
local function hit(second)
    queue_offence({{ timestamp = start + second, threshold = 2, ban_time = 10, ban_scope = scope, use_redis = true }})
    advance_to(start + math.ceil(second / 5) * 5)
    assert(bb:timer())
end
hit(2)
local first_store, first_ttls, first_lists = store, ttls, lists
-- Second node shares Redis only. Its ban clears the first node's contribution too.
store, ttls, lists = {{}}, {{}}, {{}}
hit(8)
assert(#add_ban_calls == 1)
hit(56)
local second_store, second_ttls, second_lists = store, ttls, lists
store, ttls, lists = first_store, first_ttls, first_lists
advance_to(start + 65)
assert(bb:timer())
store, ttls, lists = second_store, second_ttls, second_lists
hit(66)
assert(#add_ban_calls == 2, "another node's old deadline erased a new Redis hit")
""")


@needs_lua
@pytest.mark.parametrize("mode", ["block", "detect", "whitelisted"])
def test_redis_crossing_survives_a_failed_local_mirror(mode):
    _run(f"""
local hit = {{ threshold = 2, use_redis = true }}
queue_offence(hit)
assert(new_plugin():timer())
local epoch = assert(redis_epochs["plugin_bad_behavior_192.0.2.1:epoch"])

-- Only Redis is shared. The second node cannot mirror its increment.
store, ttls, lists = {{}}, {{}}, {{}}
datastore.set_with_retries = function() return false, "no memory" end
hit.security_mode = "{mode}" == "detect" and "detect" or "block"
whitelisted["192.0.2.1"] = "{mode}" == "whitelisted"
queue_offence(hit)
local ok, err = new_plugin():timer()
assert(table.concat(logs, "\\n"):find("no memory", 1, true))
assert(not next(redis_bans), "bypassed add_ban")
if "{mode}" == "block" then
    assert(#add_ban_calls == 1, "lost Redis threshold crossing")
    assert(evidence[1].meta.counter == 2 and not next(redis_counters))
else
    assert(#add_ban_calls == 0)
end
assert(ok, err)
assert(#lists.plugin_badbehavior_decr == 1)
local decr = json.decode(lists.plugin_badbehavior_decr[1])
assert(decr.use_redis and decr.redis_epoch == epoch and decr.timestamp == now + 60)
""")


@needs_lua
@pytest.mark.parametrize("redis_down", [False, True])
@pytest.mark.parametrize("threshold", [2, 3])
def test_failed_local_increment_checks_crossing_without_queuing_a_decrement(redis_down, threshold):
    _run(f"""
local key = "plugin_badbehavior_count_192.0.2.1"
store[key] = 1
redis_connect_ok = false
datastore.set_with_retries = function() return false, "no memory" end
queue_offence({{ threshold = {threshold}, use_redis = {str(redis_down).lower()} }})
local ok, err = new_plugin():timer()
assert(not ok and err:find("no memory", 1, true))
assert(table.concat(logs, "\\n"):find("no memory", 1, true))
assert(not lists.plugin_badbehavior_decr, "queued a decrement for an unstored hit")
if {threshold} == 2 then
    assert(#add_ban_calls == 1, "lost local threshold crossing")
    assert(evidence[1].meta.counter == 2 and not store[key])
else
    assert(#add_ban_calls == 0 and store[key] == 1)
end
""")


@needs_lua
@pytest.mark.parametrize("scope", ["global", "service"])
@pytest.mark.parametrize("redis", [False, True])
@pytest.mark.parametrize("first", ["detect", "whitelisted", "error"])
def test_non_enforceable_crossing_does_not_hide_the_next_blocking_service(scope, redis, first):
    _run(f"""
local bb, scope, redis = new_plugin(), "{scope}", {str(redis).lower()}
whitelisted["first/192.0.2.1"] = "{first}" == "error" and "error" or "{first}" == "whitelisted"
for _, server in ipairs({{"first", "first", "second", "second"}}) do
    local mode = server == "first" and "{first}" == "detect" and "detect" or "block"
    queue_offence({{ server_name = server, security_mode = mode, threshold = 2, ban_scope = scope, use_redis = redis,
                     ban_time = server == "first" and 10 or 30 }})
end
assert(bb:timer())
assert(#add_ban_calls == 1, "first crossing masked the blocking service")
local ban = add_ban_calls[1]
assert(ban.server_name == "second" and ban.ban_scope == scope and ban.ban_time == 30)
assert(evidence[1].meta.counter == (scope == "global" and 3 or 2), "wrong first enforceable crossing")
assert(not redis_bans["bans_service_first_ip_192.0.2.1"], "first service wrote a Redis ban")
if "{first}" == "error" then
    assert(table.concat(logs, "\\n"):find("lookup failed", 1, true), "lost whitelist error")
end
""")


@needs_lua
@pytest.mark.parametrize("first", ["detect", "whitelisted"])
def test_redis_does_not_publish_a_ban_before_enforcement_checks(first):
    _run(f"""
local bb = new_plugin()
whitelisted["first/192.0.2.1"] = "{first}" == "whitelisted"
queue_offence({{ server_name = "first", threshold = 1, security_mode = "{first}" == "detect" and "detect" or "block", use_redis = true }})
assert(bb:timer() and #add_ban_calls == 0)
assert(not next(redis_bans), "Redis enforced a non-blocking crossing")
""")


@needs_lua
@pytest.mark.parametrize("redis", [False, True])
def test_shorter_service_window_cannot_expire_another_services_global_hit(redis):
    _run(f"""
local bb, start, redis = new_plugin(), now, {str(redis).lower()}
queue_offence({{ timestamp = start + 2, server_name = "long", threshold = 3, count_time = 60, use_redis = redis }})
queue_offence({{ timestamp = start + 4, server_name = "short", threshold = 4, count_time = 2, use_redis = redis }})
for tick = 5, 60, 5 do
    if tick == 60 then
        queue_offence({{ timestamp = start + 59, server_name = "block", threshold = 2, count_time = 5, use_redis = redis }})
    end
    advance_to(start + tick)
    assert(bb:timer())
    if tick < 60 then assert(#add_ban_calls == 0) end
end
assert(#add_ban_calls == 1, "short window truncated the global counter TTL")
assert(add_ban_calls[1].server_name == "block" and evidence[1].meta.counter == 2)
""")


@needs_lua
def test_decrement_expires_before_the_next_increase_and_legacy_events_count_as_now():
    _run("""
local bb = new_plugin()
queue_offence({ timestamp = now - 59, threshold = 2 })
assert(bb:timer())
now = now + 2
queue_offence({ threshold = 2 })
json.decode(lists.plugin_badbehavior_incr[1]).timestamp = nil
assert(bb:timer())
assert(#add_ban_calls == 0, "expired counter contributed to a ban")
assert(store["plugin_badbehavior_count_192.0.2.1"] == 1)
assert(json.decode(lists.plugin_badbehavior_decr[1]).timestamp == now + 60)
""")


@needs_lua
def test_slow_drain_rechecks_age_before_increment_but_preserves_the_threshold_crossing():
    _run("""
local bb = new_plugin()
queue_offence({ timestamp = now - 60, use_redis = true, threshold = 1 })
lookup_delay = 1
assert(bb:timer())
assert(#add_ban_calls == 1, "one offence met the threshold before the lookup yielded")
assert(#redis_calls == 1 and redis_calls[1][1] == "del", "expired during lookup, must never INCR")
assert(not next(store) and not lists.plugin_badbehavior_decr)
""")


@needs_lua
def test_zero_window_only_accepts_same_second():
    _run("""
local bb = new_plugin()
queue_offence({ timestamp = now - 1, count_time = 0 })
queue_offence({ timestamp = now, count_time = 0 })
assert(bb:timer())
assert(store["plugin_badbehavior_count_192.0.2.1"] == 1)
now = now + 1
assert(bb:timer())
assert(not next(store))
""")


# ------------------------------------------------------------------ when the ban is placed


@needs_lua
@pytest.mark.parametrize("subsystem", ["http", "stream"])
@pytest.mark.parametrize("scope", ["global", "service"])
@pytest.mark.parametrize("redis", [False, True])
def test_the_ban_is_placed_at_the_crossing_and_not_after_the_whole_queue(subsystem, scope, redis):
    # The stub never reports the new ban back, like a Stream snapshot that is not refreshed yet.
    _run(
        f"""
local bb, scope, redis = new_plugin(), "{scope}", {str(redis).lower()}
for _, ip in ipairs({{ "192.0.2.1", "192.0.2.2" }}) do
    for _ = 1, 20 do queue_offence({{ ip = ip, threshold = 5, ban_scope = scope, use_redis = redis }}) end
end
assert(bb:timer())
assert(#add_ban_calls == 2, "one ban per crossing, got " .. #add_ban_calls)
local first, second = add_ban_calls[1], add_ban_calls[2]
assert(first.ip == "192.0.2.1" and second.ip == "192.0.2.2")
assert(first.lookups == 5, "the ban waited for " .. first.lookups .. " events")
assert(second.lookups == 10 and lookups == 10, "a banned client's events were still looked up: " .. lookups)
if redis then
    -- Five increments per client, plus the delete of the first counter before the second client.
    assert(first.redis_calls == 5 and second.redis_calls == 11 and #redis_calls == 12, "extra Redis round trips: " .. #redis_calls)
end
assert(not next(store) and not next(redis_counters))
assert(#lists.plugin_badbehavior_decr == 10, "only counted offences get a decrement")
""",
        subsystem=subsystem,
    )


@needs_lua
@pytest.mark.parametrize(("ok", "published", "counted"), [(False, "nil", 20), (False, "true", 5)])
def test_a_ban_that_did_not_take_effect_is_tried_once_and_counting_goes_on(ok, published, counted):
    _run(f"""
local bb = new_plugin()
add_ban_ok, published = {str(ok).lower()}, {published}
for _ = 1, 20 do queue_offence({{ threshold = 5 }}) end
local done, err = bb:timer()
assert(not done and err:find("can't save ban", 1, true), tostring(err))
assert(#add_ban_calls == 1, "got " .. #add_ban_calls .. " attempts")
assert(lookups == {counted}, "events counted: " .. lookups)
""")


# ------------------------------------------------------------------ local datastore


@needs_lua
def test_the_reported_scenario_a_global_ban_deletes_the_counter_it_was_derived_from():
    # #3818 from the expiry end: BAD_BEHAVIOR_THRESHOLD=5, the 5th offence bans, and the counter that
    # reached 5 must not be sitting there when the ban lapses.
    _run(
        r"""
local bb = new_plugin()
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global" })

assert(bb:timer())

assert(#add_ban_calls == 1, "the 5th offence did not ban")
assert(
    store["plugin_badbehavior_count_192.0.2.1"] == nil,
    "counter survived its own ban: the lapsed ban hands the IP a threshold-1 head start"
)
assert(deleted_once("plugin_badbehavior_count_192.0.2.1") == 1, "counter was never written then deleted")
""",
    )


@needs_lua
def test_a_below_threshold_offence_bans_nothing_and_keeps_the_counter():
    # The delete is tied to the ban, not to every timer pass: a counter still climbing must climb.
    _run(
        r"""
local bb = new_plugin()
store["plugin_badbehavior_count_192.0.2.1"] = 2
queue_offence({ threshold = 5, ban_scope = "global" })

assert(bb:timer())

assert(#add_ban_calls == 0, "banned below the threshold")
assert(store["plugin_badbehavior_count_192.0.2.1"] == 3, "counter was cleared without a ban")
""",
    )


@needs_lua
def test_a_service_ban_deletes_that_services_counter_and_no_other():
    _run(
        r"""
local bb = new_plugin()
store["plugin_badbehavior_count_smtp_192.0.2.1"] = 4
store["plugin_badbehavior_count_192.0.2.1"] = 7
store["plugin_badbehavior_count_web_192.0.2.1"] = 3
store["plugin_badbehavior_count_smtp_198.51.100.9"] = 4
queue_offence({ threshold = 5, ban_scope = "service", server_name = "smtp" })

assert(bb:timer())

assert(#add_ban_calls == 1 and add_ban_calls[1].ban_scope == "service")
assert(store["plugin_badbehavior_count_smtp_192.0.2.1"] == nil, "target counter survived")
assert(store["plugin_badbehavior_count_192.0.2.1"] == 7, "a service ban cleared the global counter")
assert(store["plugin_badbehavior_count_web_192.0.2.1"] == 3, "another service's counter was cleared")
assert(store["plugin_badbehavior_count_smtp_198.51.100.9"] == 4, "another IP's counter was cleared")
""",
    )


@needs_lua
def test_a_global_ban_does_not_reach_into_another_services_counter():
    # Global scope owns the unsuffixed key only. The per-service leftovers are `utils.remove_ban`'s
    # job (it sweeps by prefix); the ban-time delete knows one key.
    _run(
        r"""
local bb = new_plugin()
store["plugin_badbehavior_count_192.0.2.1"] = 4
store["plugin_badbehavior_count_smtp_192.0.2.1"] = 3
queue_offence({ threshold = 5, ban_scope = "global", server_name = "www.example.com" })

assert(bb:timer())

assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "global counter survived")
assert(store["plugin_badbehavior_count_smtp_192.0.2.1"] == 3, "a global ban swept a per-service counter")
""",
    )


@needs_lua
def test_a_failed_add_ban_leaves_the_counter_intact():
    # THE hazard. A delete placed above the `if not ok` check resets an attacker's progress on every
    # FAILED ban: the IP needs the full threshold again, forever, while the ban never sticks.
    _run(
        r"""
local bb = new_plugin()
add_ban_ok, add_ban_err = false, "datastore full"
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global" })

local ok, err = bb:timer()

assert(#add_ban_calls == 1, "add_ban was not attempted")
assert(not ok and err:find("can't save ban", 1, true), "the timer swallowed the ban failure: " .. tostring(err))
assert(
    store["plugin_badbehavior_count_192.0.2.1"] == 5,
    "counter was reset by a ban that FAILED: every failure gives the attacker a clean slate"
)
assert(deleted_once("plugin_badbehavior_count_192.0.2.1") == 0, "delete was issued on the failure path")
""",
    )


@needs_lua
def test_a_failed_add_ban_issues_no_redis_delete_either():
    # Same hazard, Redis half: a `DEL` on the failure path resets the shared counter fleet-wide.
    _run(
        r"""
local bb = new_plugin()
add_ban_ok = false
redis_counters["plugin_bad_behavior_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global", use_redis = true })

local ok = bb:timer()

assert(not ok)
assert(#redis_del_keys() == 0, "a failed ban still issued a Redis DEL")
assert(redis_counters["plugin_bad_behavior_192.0.2.1"] == 5, "the Redis counter was reset by a failed ban")
""",
    )


@needs_lua
@pytest.mark.parametrize(
    "ok, message, published",
    [
        (False, "datastore full. Ban published to Redis", True),
        (False, "datastore full. redis SET failed : timeout", False),
        (True, "success", True),
        (True, "mirror failed. Ban published to Redis", True),
    ],
)
def test_redis_ban_consumes_the_counter_even_when_the_local_write_fails(ok, message, published):
    _run(f"""
local bb, ip = new_plugin(), "192.0.2.1"
local local_key, redis_key = "plugin_badbehavior_count_" .. ip, "plugin_bad_behavior_" .. ip
local hit = {{ threshold = 2, count_time = 60, ban_time = 10, use_redis = true }}
add_ban_ok, add_ban_err, published = {str(ok).lower()}, "{message}", {str(published).lower()}
queue_offence(hit)
queue_offence(hit)
local result, err = bb:timer()
assert(#add_ban_calls == 1 and result == add_ban_ok)
if not result then assert(err == "can't save ban : " .. add_ban_err) end
if not published then
    assert(store[local_key] == 2 and redis_counters[redis_key] == 2)
    assert(deleted_once(local_key) == 0 and #redis_del_keys() == 0)
    return
end

banned[ip] = true
local expiry = now + add_ban_calls[1].ban_time
advance_to(expiry - 1)
queue_offence(hit)
assert(bb:timer() and #add_ban_calls == 1)
advance_to(expiry + 1)
banned[ip] = nil
queue_offence(hit)
local fresh_ok = bb:timer()
assert(#add_ban_calls == 1, "one fresh offence after expiry triggered a second ban")
assert(fresh_ok and store[local_key] == 1 and redis_counters[redis_key] == 1)
assert(deleted_once(local_key) == 1 and #redis_del_keys() == 1)
""")


@needs_lua
def test_a_whitelisted_ip_at_the_threshold_is_not_banned_and_its_counter_is_not_deleted_here():
    # The whitelist branch never reaches add_ban, so the new delete must not run there: that path
    # clears state through `remove_ban`, which is covered by its own test file.
    _run(
        r"""
local bb = new_plugin()
whitelisted["192.0.2.1"] = true
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global" })

assert(bb:timer())

assert(#add_ban_calls == 0, "a whitelisted IP was banned")
assert(#remove_ban_calls == 1, "the whitelist branch no longer calls remove_ban")
assert(deleted_once("plugin_badbehavior_count_192.0.2.1") == 0, "the ban-time delete ran without a ban")
""",
    )


# ------------------------------------------------------------------------- Redis


@needs_lua
def test_a_global_ban_deletes_the_global_redis_counter():
    # Not optional: `increase()` prefers the Redis counter and overwrites the local one with it, so
    # deleting the local key alone re-bans on the first request after the expiry.
    _run(
        r"""
local bb = new_plugin()
redis_counters["plugin_bad_behavior_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global", use_redis = true })

assert(bb:timer())

assert(#add_ban_calls == 1)
local keys = redis_del_keys()
assert(#keys == 1, "expected exactly one DEL, got " .. #keys)
assert(keys[1] == "plugin_bad_behavior_192.0.2.1", "wrong Redis key deleted: " .. tostring(keys[1]))
assert(redis_counters["plugin_bad_behavior_192.0.2.1"] == nil, "the Redis counter survived the ban")
assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "the local mirror survived the ban")
""",
    )


@needs_lua
def test_a_service_ban_deletes_the_service_spelling_of_the_redis_key():
    _run(
        r"""
local bb = new_plugin()
redis_counters["plugin_bad_behavior_smtp_192.0.2.1"] = 4
redis_counters["plugin_bad_behavior_192.0.2.1"] = 9
queue_offence({ threshold = 5, ban_scope = "service", server_name = "smtp", use_redis = true })

assert(bb:timer())

local keys = redis_del_keys()
assert(#keys == 1 and keys[1] == "plugin_bad_behavior_smtp_192.0.2.1", "wrong key: " .. table.concat(keys, ","))
assert(redis_counters["plugin_bad_behavior_192.0.2.1"] == 9, "a service ban deleted the global Redis counter")
""",
    )


@needs_lua
def test_redis_cluster_mode_deletes_the_hash_tagged_counter_keys():
    # Dev differs from 1.7 here: in cluster mode `rediskeys.badbehavior` tags the IP, and the counter
    # lives under that spelling. A hard-coded `plugin_bad_behavior_<ip>` DEL would miss it entirely.
    _run(
        r"""
cluster_nodes = "n1:7000 n2:7000"
local bb = new_plugin()
queue_offence({ threshold = 5, ban_scope = "service", server_name = "smtp", use_redis = true, ip = "192.0.2.1" })
queue_offence({ threshold = 1, ban_scope = "global", use_redis = true, ip = "192.0.2.2" })
redis_counters["plugin_bad_behavior_smtp_{192.0.2.1}"] = 4
redis_counters["plugin_bad_behavior_{192.0.2.2}"] = 0

assert(bb:timer())

assert(#add_ban_calls == 2, "expected two bans, got " .. #add_ban_calls)
local keys = redis_del_keys()
table.sort(keys)
assert(
    table.concat(keys, ",") == "plugin_bad_behavior_smtp_{192.0.2.1},plugin_bad_behavior_{192.0.2.2}",
    "wrong cluster keys deleted: " .. table.concat(keys, ",")
)
assert(next(redis_counters) == nil, "a hash-tagged Redis counter survived the ban")
""",
    )


@needs_lua
def test_the_redis_connection_failure_does_not_break_the_ban():
    # An unreachable Redis must not turn a successful ban into a timer failure.
    _run(
        r"""
local bb = new_plugin()
redis_connect_ok = false
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global", use_redis = true })

local ok, err = bb:timer()

assert(#add_ban_calls == 1, "the ban did not happen")
assert(ok, "a Redis outage failed the whole timer pass : " .. tostring(err))
assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "the local counter survived a Redis outage")
""",
    )


@needs_lua
def test_a_refused_redis_del_is_logged_and_leaves_the_ban_and_the_local_purge_standing():
    # The connection opened, the DEL came back refused. The counter genuinely survives in Redis: that
    # is worth a log line, not a rolled-back ban, and the local key must still be gone.
    _run(
        r"""
local bb = new_plugin()
redis_del_error = "READONLY You can't write against a read only replica"
redis_counters["plugin_bad_behavior_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global", use_redis = true })

local ok, err = bb:timer()

assert(#add_ban_calls == 1, "the ban did not happen")
assert(ok, "a refused Redis DEL failed the whole timer pass : " .. tostring(err))
assert(#redis_del_keys() == 1, "no DEL was attempted")
assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "the local counter was not purged")

local logged = false
for _, message in ipairs(logs) do
    if message:find("can't delete redis counter", 1, true) and message:find("READONLY", 1, true) then
        logged = true
    end
end
assert(logged, "the refused DEL was swallowed silently")
""",
    )


@needs_lua
def test_a_del_that_answers_zero_is_a_success_not_a_failure():
    # Redis returns 0 from DEL when the key was already gone (routine: a decrement may have floored and
    # deleted it moments earlier). 0 is TRUTHY in Lua, so nothing is wrong and nothing is logged.
    _run(
        r"""
local bb = new_plugin()
redis_del_returns_zero = true
redis_counters["plugin_bad_behavior_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global", use_redis = true })

local ok, err = bb:timer()

assert(#add_ban_calls == 1, "the ban did not happen")
assert(ok, "a DEL that answered 0 failed the whole timer pass : " .. tostring(err))
assert(#redis_del_keys() == 1, "no DEL was attempted")

for _, message in ipairs(logs) do
    assert(
        not message:find("can't delete redis counter", 1, true),
        "an absent Redis key was reported as a failure : " .. message
    )
end

-- Direct call too, so the return value is pinned and not only its logging side effect.
local del_ok, del_err = bb:redis_delete_counter("192.0.2.1", "www.example.com", "global")
assert(del_ok == true, "redis_delete_counter returned " .. tostring(del_ok) .. " / " .. tostring(del_err))
""",
    )


@needs_lua
def test_no_redis_call_is_made_when_redis_is_off():
    _run(
        r"""
local bb = new_plugin()
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global", use_redis = false })

assert(bb:timer())

assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "the local counter survived")
assert(redis_connect_calls == 0, "Redis was contacted with use_redis=false")
assert(#redis_calls == 0, "Redis was called with use_redis=false")
""",
    )


# ------------------------------------------------------------- Stream / metrics / queues


@needs_lua
def test_the_stream_vm_deletes_its_own_counter():
    # `utils.add_ban` forwards Stream to the HTTP zone, so an HTTP-side unban cannot address
    # `datastore_stream`; this delete runs in the Stream VM itself. In-process the harness cannot tell
    # the zones apart: it pins that the Stream subsystem reaches the delete at all.
    _run(
        r"""
local bb = new_plugin()
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global" })

assert(bb:timer())

assert(#add_ban_calls == 1, "the stream VM did not ban")
assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "the stream VM left its own counter behind")
""",
        subsystem="stream",
    )


@needs_lua
def test_the_ban_writes_no_metric_and_leaves_the_increments_ring_alone():
    # Issue #3818 also asks for the `badbehavior_*` metrics to be reset. They are history, not state:
    # the timer only READS the ring to build the ban's evidence. Scope guard, not a behaviour claim.
    _run(
        r"""
local bb = new_plugin()
metric_tables.increments = { { ip = "192.0.2.1", status = "403", server_name = "www.example.com", date = 100 } }
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global" })

assert(bb:timer())

assert(#add_ban_calls == 1)
assert(metric_writes == 0, "the timer wrote a metric while banning")
assert(#metric_tables.increments == 1, "the increments ring was mutated by the ban")
assert(evidence[1].events[1].ip == "192.0.2.1", "the ban's evidence lost its event")
""",
    )


@needs_lua
def test_the_pending_decrement_queue_is_left_alone_by_the_ban():
    # The decrement loop has no ban check, so entries queued before the ban still fire afterwards, on a
    # key that no longer exists. The ban must not drop other IPs' queued work.
    _run(
        r"""
local bb = new_plugin()
lists["plugin_badbehavior_decr"] = { json.encode({
    ip = "198.51.100.9", count_time = 60, threshold = 5, use_redis = false,
    server_name = "www.example.com", status = "403", old_counter = 2,
    ban_scope = "global", timestamp = 2 ^ 40,
}) }
store["plugin_badbehavior_count_198.51.100.9"] = 2
store["plugin_badbehavior_count_192.0.2.1"] = 4
queue_offence({ threshold = 5, ban_scope = "global" })

assert(bb:timer())

assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "the banned IP's counter survived")
assert(#lists["plugin_badbehavior_decr"] >= 1, "another IP's queued decrement was dropped")
assert(store["plugin_badbehavior_count_198.51.100.9"] == 2, "another IP's counter was touched")
""",
    )


@needs_lua
def test_a_pending_local_decrement_after_the_ban_does_not_recreate_or_drive_the_counter_negative():
    # The offences that led to the ban each queued a decrement. They come due after the ban-time delete
    # and must find nothing to lower: the key stays absent and nothing is logged as an error.
    _run(
        r"""
local bb = new_plugin()
for _ = 1, 5 do queue_offence({ threshold = 5, ban_scope = "global" }) end
assert(bb:timer())
assert(#add_ban_calls == 1, "the 5th offence did not ban")
assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "counter survived its own ban")
assert(#lists["plugin_badbehavior_decr"] == 5, "the offences queued no decrement")

make_decrements_due()
assert(bb:timer(), "a decrement after the ban failed the timer")

assert(store["plugin_badbehavior_count_192.0.2.1"] == nil, "a stale decrement recreated the counter")
assert(#lists["plugin_badbehavior_decr"] == 0, "the decrements did not run")
for _, message in ipairs(logs) do
    assert(not message:find("can't ", 1, true), "a stale decrement logged a failure : " .. message)
end
""",
    )


@needs_lua
def test_a_pending_redis_decrement_after_the_ban_leaves_no_counter_behind():
    # Redis half: DECR on the deleted key goes to -1, and the script DELs anything at 0 or less, so the
    # key is never left negative. The local mirror is floored to 0 and deleted, not recreated.
    _run(
        r"""
local bb = new_plugin()
for _ = 1, 5 do queue_offence({ threshold = 5, ban_scope = "service", server_name = "smtp", use_redis = true }) end
assert(bb:timer())
assert(#add_ban_calls == 1, "the 5th offence did not ban")
assert(redis_counters["plugin_bad_behavior_smtp_192.0.2.1"] == nil, "the Redis counter survived its own ban")

make_decrements_due()
assert(bb:timer(), "a decrement after the ban failed the timer")

assert(redis_counters["plugin_bad_behavior_smtp_192.0.2.1"] == nil, "a stale decrement left a Redis counter behind")
assert(store["plugin_badbehavior_count_smtp_192.0.2.1"] == nil, "a stale decrement recreated the local counter")
for _, message in ipairs(logs) do
    assert(not message:find("can't ", 1, true), "a stale decrement logged a failure : " .. message)
end
""",
    )


@needs_lua
def test_deleting_the_counter_twice_is_harmless():
    # The ban-time delete and `remove_ban`'s purge overlap on an unban of a banned IP. The second one
    # finds nothing: no error, no log, no Redis failure.
    _run(
        r"""
local bb = new_plugin()
store["plugin_badbehavior_count_192.0.2.1"] = 5
redis_counters["plugin_bad_behavior_192.0.2.1"] = 5

bb:delete_counter("192.0.2.1", "www.example.com", "global", true)
local logged = #logs
bb:delete_counter("192.0.2.1", "www.example.com", "global", true)

assert(store["plugin_badbehavior_count_192.0.2.1"] == nil)
assert(redis_counters["plugin_bad_behavior_192.0.2.1"] == nil)
assert(#logs == logged, "the second delete logged : " .. tostring(logs[#logs]))
""",
    )


# ------------------------------------------------------------------ static backstops


def test_the_add_ban_failure_check_precedes_counter_deletion():
    # Static backstop for the hazard above: even if the behavioural test were ever weakened, the
    # ordering itself is pinned. The failure check must be reached before any counter delete.
    source = BADBEHAVIOR_LUA.read_text()
    timer = source.partition("function badbehavior:timer()")[2].partition("function badbehavior:increase(")[0]

    failure_check = timer.index("""ret_err = "can't save ban : " .. err""")
    assert "delete_counter" in timer, "the ban-time counter delete is missing from the timer"
    assert failure_check < timer.index("delete_counter"), "the counter delete runs before the add_ban success check"


def test_both_counter_key_spellings_are_covered_by_the_ban_time_delete():
    # The naming drift between the two stores is the trap: the local datastore says
    # `plugin_badbehavior_count_`, Redis says `plugin_bad_behavior_` (owned by `rediskeys.badbehavior`,
    # hash-tagged in cluster mode). Handling one shape only fixes half the deployments.
    source = BADBEHAVIOR_LUA.read_text()
    delete_counter = source.partition("function badbehavior:delete_counter(")[2].partition("\nfunction ")[0]
    redis_delete = source.partition("function badbehavior:redis_delete_counter(")[2].partition("\nend\n")[0]

    assert '"plugin_badbehavior_count_"' in delete_counter, "the local counter spelling is not deleted"
    assert "self:redis_delete_counter(" in delete_counter, "the Redis half was dropped"
    assert "rediskeys.badbehavior(" in redis_delete, "the Redis counter key does not come from rediskeys"
    assert "rediskeys.cluster_mode()" in redis_delete, "the Redis counter key ignores cluster mode"
    assert '"del"' in redis_delete, "redis_delete_counter issues no DEL"
    # Same scope split as `increase()` builds, local spelling.
    assert delete_counter.count('server_name .. "_" .. ip') == 1
