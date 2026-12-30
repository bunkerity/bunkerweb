"""What a plugin reads while it starts, recorded through the real `helpers`, `utils` and `datastore` modules: a hot apply
(`hotapply.lua`) decides from it whether that plugin's state would stay stale."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LUA_DIR = ROOT / "src" / "bw" / "lua"
LUA = shutil.which("lua") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

PREAMBLE = r"""
local phase = "init"
local any = setmetatable({}, { __index = function(self) return self end, __call = function(self) return self end })
local dict = setmetatable({}, { __index = function() return function() return nil end end })
ngx = setmetatable({
    ctx = {}, var = {}, req = {}, config = { subsystem = "http" },
    shared = setmetatable({}, { __index = function() return dict end }),
    get_phase = function() return phase end,
    now = function() return 0 end,
    time = function() return 0 end,
}, { __index = function() return any end })
local loaded = {}
package.preload["middleclass"] = function() return assert(loadfile(LUA_DIR .. "/middleclass.lua"))() end
package.preload["resty.lrucache"] = function()
    return { new = function()
        local store = {}
        return { get = function(_, k) return store[k] end, set = function(_, k, v) store[k] = v end }
    end }
end
for _, name in ipairs({ "datastore", "utils", "helpers" }) do
    package.preload["bunkerweb." .. name] = function() return assert(loadfile(LUA_DIR .. "/bunkerweb/" .. name .. ".lua"))() end
end
table.insert(package.searchers or package.loaders, function(name)
    if name == "external/external" then
        return nil
    end
    return function() return any end
end)
local helpers = require "bunkerweb.helpers"
local utils = require "bunkerweb.utils"
local datastore = require "bunkerweb.datastore"
local store = datastore:new(dict)
assert(store:set("variables", { global = { MULTISITE = "no", A = "1", B = "2", C_1 = "3", D = "4", E = "5" } }, nil, true))

local function keys(set)
    local out = {}
    for k in pairs(set or {}) do out[#out + 1] = k end
    table.sort(out)
    return table.concat(out, " ")
end
"""


def run(body):
    script = f"local LUA_DIR = {str(LUA_DIR)!r}\n{PREAMBLE}\n{body}\nprint('OK')"
    done = subprocess.run([LUA, "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.endswith("OK\n"), done.stdout + done.stderr


def test_reads_are_kept_by_plugin_and_by_start_method():
    run("""
local plugin = {
    new = function(self)
        utils.get_variable("A", false)
        return setmetatable({ get_id = function() return "p" end }, { __index = self })
    end,
    init = function()
        utils.has_variable("B", "2")
        utils.get_multiple_variables({ "C" })
        store:set("built", true, nil, true)
        store:get("other", true)
        return { ret = true, msg = "ok" }
    end,
    init_worker = function()
        utils.has_not_variable("D", "0")
        return { ret = true, msg = "ok" }
    end,
    access = function()
        utils.get_variable("E", false)
        return { ret = true, msg = "ok" }
    end,
}
local ok, obj = helpers.new_plugin(plugin)
assert(ok and helpers.call_plugin(obj, "init"))
assert(keys(helpers.start_reads.init.p) == ">built @other A B C", keys(helpers.start_reads.init.p))
phase = "timer"
ok, obj = helpers.new_plugin(plugin)
assert(helpers.call_plugin(obj, "init_worker"))
assert(keys(helpers.start_reads.once.p) == "A D", keys(helpers.start_reads.once.p))
-- A request: nothing of it is a start read.
phase = "access"
ok, obj = helpers.new_plugin(plugin, {})
assert(helpers.call_plugin(obj, "access"))
utils.get_variable("E", false)
assert(keys(helpers.start_reads.init.p) == ">built @other A B C" and keys(helpers.start_reads.once.p) == "A D")
""")


def test_a_read_of_the_whole_table_counts_for_every_setting():
    run("""
local into = {}
local stop = datastore.record(into)
store:get("variables", true)
utils.get_multiple_variables({ "C.*" })
stop()
store:get("late", true)
assert(keys(into) == "*", keys(into))
""")


def test_module_level_reads_are_kept():
    run("""
package.loaded["external/external"] = nil
package.preload["external/external"] = function()
    utils.get_variable("A", false)
    return { new = function() end }
end
assert(helpers.require_plugin("external"))
assert(keys(helpers.start_reads.once.external) == "A", keys(helpers.start_reads.once.external))
""")


def test_redis_connections_of_an_applied_configuration_do_not_share_the_old_pool():
    # A pooled socket skips AUTH and SELECT: after a hot apply the worker and its pools stay.
    run("""
phase = "content"
package.loaded["bunkerweb.clusterstore"] = nil
for name, stub in pairs({
    ["resty.redis.connector"] = { new = function(options) return { options = options } end },
    ["bunkerweb.redisendpoints"] = { socket_host = function(host) return host end },
    ["bunkerweb.rediskeys"] = {
        cluster_config_error = function() end,
        nodes_value = function() return nodes end,
        parse_nodes = function(value) return value end,
    },
}) do
    package.loaded[name] = stub
end
ngx.md5 = function(value) return value end
utils.get_variable = function(name) return name == "USE_REDIS" and "yes" or name == "REDIS_PASSWORD" and password or "" end
utils.is_cosocket_available = function() return true end
utils.parse_duration = function() return 1000 end
local generation
datastore.static.generation = function() return generation end
local clusterstore = assert(loadfile(LUA_DIR .. "/bunkerweb/clusterstore.lua"))()
password = "one"
assert(clusterstore:new().options.connection_options.pool == nil)
password = "two"
assert(clusterstore:new().options.password == "one", "memoised until a new configuration")
generation = 1
local options = clusterstore:new().options
assert(options.password == "two", options.password)
assert(options.connection_options.pool and options.connection_options.pool:find("two", 1, true), options.connection_options.pool)
-- A cluster client caches the slots of its nodes by name, in the module: new nodes need a new name.
nodes, generation = "10.0.0.1:6379", nil
local first = clusterstore:new()
assert(first.options.name == "bw")
generation = 2
local second = clusterstore:new()
assert(second.options.name ~= "bw", second.options.name)
""")
