"""Settings applied without a reload (`POST /reload?hot=yes`): the real datastore and hotapply modules in a stand-alone
Lua, one VM playing both the coordinator and its single worker (the worker's timer runs while the coordinator sleeps)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LUA_DIR = ROOT / "src" / "bw" / "lua"
LUA = shutil.which("lua") or shutil.which("luajit")
needs_lua = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

PREAMBLE = r"""
local tmp = TMP
local now, phase, timer = 1000, "init", nil
local dict = {}
local shared_dict = {
    get = function(_, k) return dict[k] end,
    set = function(_, k, v) dict[k] = v return true end,
    delete = function(_, k) dict[k] = nil end,
    incr = function(_, k, n, init) dict[k] = (dict[k] or init) + n return dict[k] end,
}
ngx = {
    ERR = 1, WARN = 2, NOTICE = 3, INFO = 4,
    ctx = {},
    config = { subsystem = "http" },
    shared = { internalstore = shared_dict, datastore = shared_dict },
    get_phase = function() return phase end,
    now = function() return now end,
    update_time = function() end,
    -- Real time passes too: the fingerprint is computed by a background shell.
    sleep = function(s) now = now + s; os.execute("sleep " .. s); if timer then timer(false) end end,
    timer = { every = function(_, fn) timer = fn return true end },
    worker = { pid = function() return 42 end, pids = function() return { 42 } end, count = function() return 1 end, exiting = function() return false end },
    decode_base64 = function(v) return v end,
    encode_base64 = function(v) return v end,
}
package.preload["middleclass"] = function() return assert(loadfile(LUA_DIR .. "/middleclass.lua"))() end
package.preload["resty.lrucache"] = function()
    return { new = function()
        local store = {}
        return {
            get = function(_, k) return store[k] end,
            set = function(_, k, v) store[k] = v end,
            get_keys = function() local keys = {} for k in pairs(store) do keys[#keys + 1] = k end return keys end,
            delete = function(_, k) store[k] = nil end,
        }
    end }
end
package.preload["bunkerweb.logger"] = function()
    return { new = function() return { log = function() end } end }
end
package.preload["bunkerweb.datastore"] = function() return assert(loadfile(LUA_DIR .. "/bunkerweb/datastore.lua"))() end
-- The ModSecurity map looks at the same stand-in tree as hotapply does below.
package.preload["bunkerweb.modsec"] = function()
    local source = assert(io.open(LUA_DIR .. "/bunkerweb/modsec.lua")):read("*a")
    for name, folder in pairs({ NGINX = "nginx", CONFIGS = "configs", CACHE = "cache/modsecurity", IMAGE = "image" }) do
        source = source:gsub("local " .. name .. ' = "[^"]+"', "local " .. name .. ' = "' .. tmp .. "/tree/" .. folder .. '/"')
    end
    return assert((loadstring or load)(source, "modsec"))()
end

-- variables.env here is "KEY=value" lines; a key "scope:KEY" belongs to a service.
local init_result = { ret = true, msg = "ok" }
local inits, swaps = {}, {}
local declared = { blacklist = {}, cors = {} }
local no_swapped, swap_fails, on_init = {}, {}, nil
package.preload["bunkerweb.helpers"] = function()
    return {
        start_reads = { init = {}, once = {} },
        parse_variables = function(content)
            local out = {}
            for k, v in content:gmatch("([^\n=]+)=([^\n]*)") do out[k] = v end
            return out
        end,
        load_variables = function(all)
            local out = { global = {} }
            for k, v in pairs(all) do out.global[k] = v end
            return true, out
        end,
        require_plugin = function(id)
            return { id = id, init = function() end, hot_apply = declared[id], swapped = not no_swapped[id] and function() end or nil }
        end,
        new_plugin = function(lua) return true, lua end,
        call_plugin = function(obj, method)
            if method == "swapped" then
                swaps[#swaps + 1] = obj.id .. "=" .. tostring(require("bunkerweb.datastore").generation())
                if swap_fails[obj.id] then
                    return true, { ret = false, msg = "boom" }
                end
                return true, { ret = true }
            end
            inits[#inits + 1] = obj.id
            if on_init then
                on_init()
            end
            local store = require("bunkerweb.datastore"):new(shared_dict)
            store:set("plugin_" .. obj.id .. "_built", require("bunkerweb.datastore").stage and "yes", nil, true)
            return true, init_result
        end,
    }
end

local datastore = require "bunkerweb.datastore"
local store = datastore:new(shared_dict)
assert(store:set("plugins", {
    { id = "blacklist", settings = { BLACKLIST_IP = {}, BLACKLIST_RULE = { multiple = "rule" } } },
    { id = "cors", settings = { USE_CORS = {} } },
    { id = "modsecurity", settings = { USE_MODSECURITY = {} } },
}, nil, true))
assert(store:set("variables", { global = { BLACKLIST_IP = "", USE_CORS = "no", USE_MODSECURITY = "yes" } }, nil, true))
assert(store:set("plugins_order", { init = { "modsecurity", "blacklist" } }, nil, true))

local source = assert(io.open(LUA_DIR .. "/bunkerweb/hotapply.lua")):read("*a")
source = source:gsub('local DIR = "[^"]+"', 'local DIR = "' .. tmp .. '/"')
source = source:gsub('local TREES = "[^"]+"', 'local TREES = "' .. tmp .. '/tree"')
source = source:gsub('local CACHE = "[^"]+"', 'local CACHE = "' .. tmp .. '/tree/cache/"')
-- The instance's preflight is not on this host.
source = source:gsub('local AUDIT = .-\nlocal AUDIT_OK', 'local AUDIT = "sh -c \'echo ModSecurity audit preflight successful\' sh"\nlocal AUDIT_OK')
assert(os.execute("mkdir -p " .. tmp .. "/tree/cache/blacklist " .. tmp .. "/tree/cache/geoip"))
local function file(path, text)
    local handle = assert(io.open(tmp .. "/" .. path, "w"))
    handle:write(text)
    handle:close()
end
file("tree/list", "one")
file("tree/cache/blacklist/ip.list", "10.0.0.1")
file("tree/cache/geoip/country.mmdb", "one")
local helpers = require "bunkerweb.helpers"
local SAME = "BLACKLIST_IP=\nUSE_CORS=no\nUSE_MODSECURITY=yes\n"
local hotapply = assert((loadstring or load)(source, "hotapply"))()
-- A confirmed reload, as api.lua records it.
local function reloaded() hotapply.snapshot(true)() end

local function variables() return store:get("variables", true).global end
local function push(text)
    local path = tmp .. "/variables.env"
    local file = assert(io.open(path, "w"))
    file:write(text)
    file:close()
    return path
end
-- The instance API handles POST /reload in the access phase (confs/api.conf).
phase = "access"
hotapply.start_worker()
if hotapply.started then hotapply.started() end
"""

NEW = 'push("BLACKLIST_IP=10.0.0.1\\nUSE_CORS=yes\\nUSE_MODSECURITY=yes\\n")'


def run(tmp_path, body):
    script = f"local TMP = {str(tmp_path)!r}\nlocal LUA_DIR = {str(LUA_DIR)!r}\n{PREAMBLE}\n{body}\nprint('OK')"
    done = subprocess.run([LUA, "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.endswith("OK\n"), done.stdout + done.stderr


@needs_lua
def test_unknown_state_is_reloaded(tmp_path):
    run(tmp_path, f'local ok, why = hotapply.apply({NEW}); assert(not ok and why:find("no confirmed reload"), why)')


@needs_lua
def test_an_unconfirmed_reload_forgets_the_files(tmp_path):
    """The workers may run newer files than the record: putting the old ones back on disk must not look like no change."""
    run(
        tmp_path,
        f"""
reloaded()
hotapply.snapshot(true)
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("no confirmed reload"), why)
reloaded()
assert(hotapply.apply({NEW}))
""",
    )


@needs_lua
def test_ready_settings_are_applied_and_init_runs_for_changed_plugins(tmp_path):
    run(
        tmp_path,
        f"""
reloaded()
local ok, why = hotapply.apply({NEW})
assert(ok, why)
assert(variables().BLACKLIST_IP == "10.0.0.1" and variables().USE_CORS == "yes")
assert(store:get("plugin_blacklist_built", true) == "yes")
assert(table.concat(inits, ",") == "blacklist", "init() of an unchanged plugin ran: " .. table.concat(inits, ","))
assert(datastore.generation() == 1)
assert(io.open(TMP .. "/hot.applied") and not io.open(TMP .. "/hot.target"))
""",
    )


@needs_lua
@pytest.mark.parametrize("line", ["USE_MODSECURITY=no", "SERVER_NAME=other.example"])
def test_setting_outside_the_ready_plugins_is_reloaded(tmp_path, line):
    run(
        tmp_path,
        f"""
reloaded()
local ok, why = hotapply.apply(push("BLACKLIST_IP=10.0.0.1\\nUSE_CORS=no\\nUSE_MODSECURITY=yes\\n{line}\\n"))
assert(not ok and why:find("needs a reload"), why)
assert(variables().BLACKLIST_IP == "" and not datastore.current())
""",
    )


@needs_lua
def test_failed_init_keeps_the_old_tables(tmp_path):
    run(
        tmp_path,
        f"""
reloaded()
init_result = {{ ret = false, msg = "boom" }}
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("boom"), why)
assert(variables().BLACKLIST_IP == "" and not datastore.current())
assert(store:get("plugin_blacklist_built", true) == nil, "a failed build left a key behind")
assert(not io.open(TMP .. "/hot.target") and not io.open(TMP .. "/hot.applied"))
""",
    )


@needs_lua
def test_a_stream_service_without_stream_workers_is_reloaded(tmp_path):
    run(
        tmp_path,
        """
assert(store:set("variables", { global = { BLACKLIST_IP = "", SERVER_TYPE = "stream" } }, nil, true))
reloaded()
local ok, why = hotapply.apply(push("BLACKLIST_IP=10.0.0.1\\nSERVER_TYPE=stream\\n"))
assert(not ok and why:find("no stream worker"), why)
""",
    )


@needs_lua
def test_ack_files_of_gone_workers_are_dropped(tmp_path):
    run(
        tmp_path,
        """
io.open(TMP .. "/hot.ack.http.7", "w"):close()
reloaded()
assert(not io.open(TMP .. "/hot.ack.http.7") and io.open(TMP .. "/hot.ack.http.42"))
""",
    )


@needs_lua
def test_a_file_changed_on_disk_since_the_last_reload_is_reloaded(tmp_path):
    # No upload brought it: on Linux and all-in-one a job writes the instance's own cache directory.
    run(
        tmp_path,
        f"""
reloaded()
file("tree/list", "two")
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("differ"), why)
assert(variables().BLACKLIST_IP == "" and not datastore.current())
""",
    )


@needs_lua
def test_a_silent_worker_means_no_swap(tmp_path):
    run(
        tmp_path,
        f"""
ngx.worker.count = function() return 2 end
ngx.worker.pids = function() return {{ 42, 43 }} end
reloaded()
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("1/2 http workers ready"), tostring(why))
assert(variables().BLACKLIST_IP == "" and not datastore.current())
""",
    )


@needs_lua
def test_a_worker_being_replaced_does_not_coordinate(tmp_path):
    run(
        tmp_path,
        f"""
reloaded()
ngx.worker.exiting = function() return true end
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("being replaced"), tostring(why))
assert(not io.open(TMP .. "/hot.target"))
""",
    )


@needs_lua
def test_request_keeps_the_configuration_it_started_with(tmp_path):
    run(
        tmp_path,
        f"""
reloaded()
local request = {{ bw = {{ config = datastore.current() or false }} }}
assert(hotapply.apply({NEW}))
ngx.ctx = request
assert(variables().BLACKLIST_IP == "" and datastore.generation() == nil)
ngx.ctx = {{}}
assert(variables().BLACKLIST_IP == "10.0.0.1")
""",
    )


@needs_lua
def test_respawned_worker_takes_the_applied_configuration(tmp_path):
    # Same cycle (datastore.cycle), tables still those of the last reload: what a worker forked from the master holds.
    run(
        tmp_path,
        f"""
reloaded()
assert(hotapply.apply({NEW}))
datastore.commit(nil)
assert(variables().BLACKLIST_IP == "")
local respawned = assert((loadstring or load)(source, "hotapply"))()
respawned.start_worker()
assert(variables().BLACKLIST_IP == "10.0.0.1")
""",
    )


@needs_lua
def test_cache_keys_are_namespaced_after_a_hot_apply(tmp_path):
    run(
        tmp_path,
        f"""
local seen = {{}}
package.preload["resty.mlcache"] = function()
    return {{ new = function()
        return {{ set = function(_, key) seen[#seen + 1] = key return true end }}
    end }}
end
package.preload["bunkerweb.clusterstore"] = function() return {{}} end
package.preload["bunkerweb.rediskeys"] = function() return {{}} end
package.preload["bunkerweb.utils"] = function() return {{ is_cosocket_available = function() return false end }} end
local cachestore = assert(loadfile(LUA_DIR .. "/bunkerweb/cachestore.lua"))()
local cache = cachestore:new()
assert(cache:set("verdict", "ok"))
reloaded()
assert(hotapply.apply({NEW}))
assert(cache:set("verdict", "ok"))
assert(seen[1] == "verdict" and seen[2] == "g1:verdict", seen[1] .. " / " .. seen[2])
""",
    )


@needs_lua
@pytest.mark.parametrize("plugin_id", ["blacklist", "limit"])
def test_ready_plugin_constructs_outside_a_request(tmp_path, plugin_id):
    # init() of a hot apply runs in a worker timer, where the object has no self.ctx.
    script = f"""
local any = setmetatable({{}}, {{ __index = function() return function() return true end end }})
ngx = setmetatable({{ get_phase = function() return "timer" end, config = {{ subsystem = "http" }} }}, {{ __index = function() return 0 end }})
package.preload["middleclass"] = function() return assert(loadfile("{LUA_DIR}/middleclass.lua"))() end
package.preload["bunkerweb.plugin"] = function()
    local class = require "middleclass"
    local plugin = class("plugin")
    function plugin:initialize() self.is_request, self.is_loading, self.variables = false, false, {{}} end
    return plugin
end
for _, name in ipairs({{ "bunkerweb.utils", "bunkerweb.rules", "bunkerweb.ratelimit", "bunkerweb.rediskeys", "resty.ipmatcher", "cjson" }}) do
    package.preload[name] = function() return any end
end
local lua = assert(loadfile("{ROOT}/src/common/core/{plugin_id}/{plugin_id}.lua"))()
lua:new()
print("OK")
"""
    done = subprocess.run([LUA, "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.endswith("OK\n"), done.stdout + done.stderr


@needs_lua
def test_a_setting_the_plugin_excludes_is_reloaded(tmp_path):
    run(
        tmp_path,
        f"""
declared.blacklist = {{ reload = {{ BLACKLIST_IP = true }} }}
reloaded()
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("BLACKLIST_IP needs a reload", 1, true), why)
assert(#inits == 0 and #swaps == 0)
""",
    )


@needs_lua
def test_init_runs_again_for_a_setting_of_another_plugin_it_declares(tmp_path):
    run(
        tmp_path,
        """
declared.blacklist = { with = { USE_CORS = true } }
reloaded()
assert(hotapply.apply(push("BLACKLIST_IP=\\nUSE_CORS=yes\\nUSE_MODSECURITY=yes\\n")))
assert(table.concat(inits, ",") == "blacklist", table.concat(inits, ","))
""",
    )


@needs_lua
def test_swapped_runs_once_after_the_swap(tmp_path):
    run(
        tmp_path,
        f"""
reloaded()
assert(hotapply.apply({NEW}))
table.sort(swaps)
assert(table.concat(swaps, ",") == "blacklist=1,cors=1", table.concat(swaps, ","))
""",
    )


@needs_lua
def test_a_timeout_after_the_commit_says_the_settings_are_committed(tmp_path):
    """The caller must not read this like a refusal: the workers already take the new settings."""
    run(
        tmp_path,
        f"""
reloaded()
local sleep = ngx.sleep
ngx.sleep = function(s) if io.open(TMP .. "/hot.applied") then now = now + s else sleep(s) end end
local ok, why, committed = hotapply.apply({NEW})
assert(not ok and why:find("timed out") and committed == true, tostring(why) .. " " .. tostring(committed))
ngx.sleep = sleep
local again, again_why, again_committed = hotapply.apply(push("USE_MODSECURITY=no\\n"))
assert(not again and not again_committed, "a refusal before the commit says committed : " .. tostring(again_why))
""",
    )


@needs_lua
def test_a_failed_swapped_makes_the_caller_reload_and_stops_no_other(tmp_path):
    run(
        tmp_path,
        f"""
reloaded()
swap_fails.blacklist, swap_fails.cors = true, true
local ok, why, committed = hotapply.apply({NEW})
assert(not ok and committed, "applied although swapped() failed")
assert(why:find("blacklist:swapped() failed : boom", 1, true) and why:find("cors:swapped() failed : boom", 1, true), why)
table.sort(swaps)
assert(table.concat(swaps, ",") == "blacklist=1,cors=1", table.concat(swaps, ","))
""",
    )


@needs_lua
def test_a_respawned_worker_whose_swapped_fails_acknowledges_the_failure(tmp_path):
    run(
        tmp_path,
        f"""
reloaded()
assert(hotapply.apply({NEW}))
datastore.commit(nil)
swap_fails.cors = true
local respawned = assert((loadstring or load)(source, "hotapply"))()
respawned.start_worker()
assert(variables().BLACKLIST_IP == "10.0.0.1")
local ack = assert(io.open(TMP .. "/hot.ack.http.42")):read("*a")
assert(ack:find(" 1 failed cors:swapped() failed : boom", 1, true), ack)
""",
    )


@needs_lua
def test_a_respawned_worker_whose_init_fails_serves_the_applied_settings_and_tries_again(tmp_path):
    # The other workers run this generation already: staying on the last reload's rules and certificates is the worse failure.
    run(
        tmp_path,
        f"""
reloaded()
assert(hotapply.apply({NEW}))
datastore.commit(nil)
init_result, inits = {{ ret = false, msg = "boom" }}, {{}}
local respawned = assert((loadstring or load)(source, "hotapply"))()
respawned.start_worker()
assert(variables().BLACKLIST_IP == "10.0.0.1")
local function ack() return assert(io.open(TMP .. "/hot.ack.http.42")):read("*a") end
assert(not ack():find(" 1 applied", 1, true), ack())
assert(#inits == 1)
init_result = {{ ret = true, msg = "ok" }}
-- Not at every tick: init() can be heavy.
timer(false)
assert(#inits == 1, #inits)
now = now + 5
timer(false)
assert(#inits == 2 and ack():find(" 1 applied", 1, true), ack())
""",
    )


@needs_lua
def test_new_cache_files_of_a_plugin_that_declares_it_are_applied(tmp_path):
    run(
        tmp_path,
        """
declared.blacklist = { cache = true }
reloaded()
file("tree/cache/blacklist/ip.list", "10.0.0.2")
file("tree/cache/blacklist/rdns.list", "new")
local ok, why = hotapply.apply(push(SAME))
assert(ok, why)
assert(table.concat(inits, ",") == "blacklist" and datastore.generation() == 1, table.concat(inits, ","))
-- What runs is what was read: the same files are not a difference any more, and init() is not run again for nothing.
assert(hotapply.apply(push(SAME)))
assert(#inits == 1, table.concat(inits, ","))
""",
    )


@needs_lua
@pytest.mark.parametrize("path", ["cache/geoip/country.mmdb", "cache/blacklist.list"])
def test_new_cache_files_without_the_declaration_are_reloaded(tmp_path, path):
    run(
        tmp_path,
        f"""
declared.blacklist = {{ cache = true }}
reloaded()
file("tree/{path}", "two")
local ok, why = hotapply.apply(push(SAME))
assert(not ok and why:find("differ"), tostring(why))
assert(#inits == 0 and not datastore.current())
""",
    )


@needs_lua
def test_respawned_worker_runs_init_again_for_new_cache_files(tmp_path):
    # variables.env is the one the master loaded: only the state file says the cache moved.
    run(
        tmp_path,
        """
declared.blacklist = { cache = true }
reloaded()
file("tree/cache/blacklist/ip.list", "10.0.0.2")
assert(hotapply.apply(push(SAME)))
assert(hotapply.apply(push("BLACKLIST_IP=\\nUSE_CORS=yes\\nUSE_MODSECURITY=yes\\n")))
datastore.commit(nil)
inits = {}
local respawned = assert((loadstring or load)(source, "hotapply"))()
respawned.start_worker()
assert(table.concat(inits, ",") == "blacklist", table.concat(inits, ","))
""",
    )


@needs_lua
def test_files_rewritten_while_the_workers_read_them_are_reloaded(tmp_path):
    run(
        tmp_path,
        """
declared.blacklist = { cache = true }
reloaded()
file("tree/cache/blacklist/ip.list", "10.0.0.2")
on_init = function() file("tree/cache/blacklist/ip.list", "10.0.0.3") end
local ok, why = hotapply.apply(push(SAME))
assert(not ok and why:find("changed while they were read"), tostring(why))
assert(not datastore.current() and not io.open(TMP .. "/hot.applied"))
""",
    )


@needs_lua
def test_a_setting_read_by_init_of_an_undeclared_plugin_is_reloaded(tmp_path):
    run(
        tmp_path,
        f"""
helpers.start_reads.init.external = {{ USE_CORS = true }}
reloaded()
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("init() of external reads it", 1, true), tostring(why))
assert(#inits == 0 and not datastore.current())
""",
    )


@needs_lua
def test_a_setting_read_by_init_of_a_declared_plugin_runs_it_again(tmp_path):
    run(
        tmp_path,
        """
helpers.start_reads.init.blacklist = { USE_CORS = true }
reloaded()
assert(hotapply.apply(push("BLACKLIST_IP=\\nUSE_CORS=yes\\nUSE_MODSECURITY=yes\\n")))
assert(table.concat(inits, ",") == "blacklist", table.concat(inits, ","))
""",
    )


@needs_lua
@pytest.mark.parametrize(
    "plugin_id, has_swapped, applied",
    [("external", "false", False), ("external", "true", False), ("limit", "false", False), ("limit", "true", True), ("cors", "false", True)],
)
def test_a_setting_read_at_start_only(tmp_path, plugin_id, has_swapped, applied):
    # USE_CORS belongs to cors: its declaration covers its own settings, another plugin needs swapped().
    run(
        tmp_path,
        f"""
declared.limit = {{}}
no_swapped["{plugin_id}"] = not {has_swapped}
helpers.start_reads.once["{plugin_id}"] = {{ USE_CORS = true }}
reloaded()
local ok, why = hotapply.apply(push("BLACKLIST_IP=\\nUSE_CORS=yes\\nUSE_MODSECURITY=yes\\n"))
assert(ok == {str(applied).lower()}, tostring(why))
assert((table.concat(swaps, ","):find("{plugin_id}=", 1, true) ~= nil) == {str(applied and has_swapped == "true").lower()}, table.concat(swaps, ","))
""",
    )


@needs_lua
def test_reads_of_init_worker_reach_the_coordinator_through_the_state_file(tmp_path):
    run(
        tmp_path,
        f"""
helpers.start_reads.once.external = {{ USE_CORS = true }}
if hotapply.started then hotapply.started() end
helpers.start_reads.once.external = nil
reloaded()
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("external read it", 1, true), tostring(why))
""",
    )


@needs_lua
def test_no_apply_before_the_init_worker_methods_finished(tmp_path):
    run(
        tmp_path,
        f"""
os.remove(TMP .. "/hot.started.http")
reloaded()
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("have not finished"), tostring(why))
""",
    )


@needs_lua
def test_a_plugin_that_reads_what_another_one_builds_is_reloaded(tmp_path):
    run(
        tmp_path,
        f"""
helpers.start_reads.init.blacklist = {{ [">lists"] = true }}
helpers.start_reads.init.external = {{ ["@lists"] = true }}
reloaded()
local ok, why = hotapply.apply({NEW})
assert(not ok and why:find("external reads at start what blacklist builds", 1, true), tostring(why))
""",
    )


@needs_lua
def test_a_live_setting_needs_no_declaration(tmp_path):
    run(
        tmp_path,
        """
reloaded()
local ok, why = hotapply.apply(push("BLACKLIST_IP=\\nUSE_CORS=no\\nUSE_MODSECURITY=yes\\nSECURITY_MODE=detect\\n"))
assert(ok, why)
assert(variables().SECURITY_MODE == "detect" and #inits == 0)
""",
    )


def test_live_settings_belong_to_no_lua_plugin():
    source = (LUA_DIR / "bunkerweb" / "hotapply.lua").read_text()
    live = source.split("LIVE = {}", 1)[1].split("[[", 1)[1].split("]]", 1)[0].split()
    known = set(json.loads((ROOT / "src/common/settings.json").read_text()))
    for manifest in ROOT.glob("src/common/core/*/plugin.json"):
        if not list(manifest.parent.glob("*.lua")):
            known |= set(json.loads(manifest.read_text())["settings"])
    assert live and not set(live) - known


@needs_lua
def test_the_state_file_holds_the_difference_only_and_only_its_owner_reads_it(tmp_path):
    run(tmp_path, f"reloaded()\nassert(hotapply.apply({NEW}))")
    applied = tmp_path / "hot.applied"
    assert applied.stat().st_mode & 0o777 == 0o600
    assert sorted(line.split("\t")[1] for line in applied.read_text().splitlines()[1:]) == ["BLACKLIST_IP", "USE_CORS"]


@needs_lua
def test_a_stuck_worker_costs_the_pickup_wait_only(tmp_path):
    run(
        tmp_path,
        f"""
ngx.worker.count = function() return 2 end
ngx.worker.pids = function() return {{ 42, 43 }} end
reloaded()
local asked = ngx.now()
assert(not hotapply.apply({NEW}))
assert(ngx.now() - asked < 2.5, ngx.now() - asked)
""",
    )


# Forty services, their scopes written "s1:KEY=value".
SERVICES = r"""
helpers.load_variables = function(all, _, rest)
    local out = { global = {} }
    for k, v in pairs(all) do
        if rest then rest() end
        local scope, key = k:match("^(.-):(.+)$")
        out[scope or "global"] = out[scope or "global"] or {}
        out[scope or "global"][key or k] = v
    end
    return true, out
end
local lines, base = { "USE_CORS=no" }, { global = { USE_CORS = "no" } }
for i = 1, 200 do
    lines[#lines + 1] = "s" .. i .. ":BLACKLIST_IP="
    base["s" .. i] = { BLACKLIST_IP = "" }
end
assert(store:set("variables", base, nil, true))
reloaded()
"""


@needs_lua
def test_only_the_scopes_that_differ_are_rebuilt(tmp_path):
    run(
        tmp_path,
        SERVICES + """
lines[2] = "s1:BLACKLIST_IP=10.0.0.1"
assert(hotapply.apply(push(table.concat(lines, "\\n") .. "\\n")))
local variables = store:get("variables", true)
assert(variables.s1.BLACKLIST_IP == "10.0.0.1" and variables.s1 ~= base.s1)
assert(variables.s2 == base.s2 and variables.global == base.global)
""",
    )
    assert len((tmp_path / "hot.applied").read_text().splitlines()) == 2


@needs_lua
def test_a_long_comparison_lets_requests_run_between_its_slices(tmp_path):
    run(
        tmp_path,
        SERVICES + """
local yields = 0
local sleep = ngx.sleep
ngx.update_time = function() now = now + 0.001 end
ngx.sleep = function(seconds)
    if seconds == 0 then yields = yields + 1 end
    sleep(seconds)
end
assert(hotapply.apply(push(table.concat(lines, "\\n") .. "\\n")))
assert(yields >= 2, yields)
""",
    )


@needs_lua
def test_the_files_are_hashed_off_the_event_loop(tmp_path):
    # A read of the hashing command's output would hold the worker for as long as it runs.
    run(
        tmp_path,
        """
local popen, sleeps = io.popen, 0
io.popen = function(command)
    assert(not command:find("sha256sum"), "the worker waits on the hashing")
    return popen(command)
end
local sleep = ngx.sleep
ngx.sleep = function(s) sleeps = sleeps + 1 sleep(s) end
reloaded()
assert(sleeps > 0)
""",
    )


@needs_lua
def test_the_generators_bytecode_cache_is_not_a_change(tmp_path):
    # Written by gen/main.py on Linux and all-in-one, and shipped by a /cache push: nothing on an instance loads it.
    run(
        tmp_path,
        """
reloaded()
assert(os.execute("mkdir -p " .. TMP .. "/tree/cache/jinja_cache"))
file("tree/cache/jinja_cache/__jinja2_x.cache", "bytecode")
local ok, why = hotapply.apply(push(SAME))
assert(ok, why)
""",
    )


@needs_lua
def test_a_request_that_queued_behind_an_apply_compares_with_what_runs_now(tmp_path):
    # Pinned to the configuration of the last reload, it would see no change in going back to it, and not check
    # that the files blacklist is about to read stayed the same.
    run(
        tmp_path,
        f"""
declared.blacklist = {{ cache = true }}
reloaded()
assert(hotapply.apply({NEW}))
ngx.ctx = {{ bw = {{ config = false }} }}
on_init = function() file("tree/cache/blacklist/ip.list", "rewritten") end
local ok, why = hotapply.apply(push(SAME))
assert(not ok and why:find("changed while they were read"), tostring(why))
""",
    )
