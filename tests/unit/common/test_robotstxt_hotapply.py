"""A cache refresh replaces every service's file rules as one worker-local value."""

import pytest

from test_core_lua_regressions import CORE, LUA, run


@pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")
def test_timer_refresh_drops_deleted_files_and_disabled_services():
    run("""
ngx.get_phase = function() return "timer" end
variables.SERVER_NAME = "example.com other.test"
variables.MULTISITE = "yes"
variables.USE_ROBOTSTXT = "yes"
utils.has_variable = function() return variables.USE_ROBOTSTXT == "yes" end
utils.get_multiple_variables = function() return {} end
local file_rule = "Allow: /old"
io.open = function(path)
    if file_rule and path:find("/example.com/rules.list", 1, true) then
        return { lines = function() return file_rule:gmatch(".+") end, close = function() end }
    end
    return nil, "No such file", 2
end
local keys, writes = {}, 0
local store = {
    set = function(_, k, v, ttl, worker)
        assert(worker and not ttl)
        keys[k], writes = v, writes + 1
        return true
    end,
    get = function(_, k, worker) assert(worker) return keys[k] end,
}
local initialize = plugin.initialize
function plugin:initialize(id, request)
    initialize(self, id, request)
    self.internalstore, self.kind, self.is_request = store, "http", request ~= nil
end
local robots = dofile("MODULE")
ctx.bw.uri = "/robots.txt"
local function refresh(expected)
    writes = 0
    assert(robots:new():init().ret)
    assert(writes == 1, "per-service keys can evict other plugins from the worker LRU")
    assert(robots:new(ctx).policies.rule[1] == expected)
end
refresh(file_rule)
file_rule = nil
refresh(nil)
file_rule = "Allow: /new"
refresh(file_rule)
variables.USE_ROBOTSTXT = "no"
assert(robots:new():init().ret)
variables.USE_ROBOTSTXT = "yes"
assert(not robots:new(ctx).policies.rule[1], "disabled service kept its old file")
""".replace("MODULE", (CORE / "robotstxt/robotstxt.lua").as_posix()))
