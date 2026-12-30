"""Keepalive pools of the Redis connections after a hot apply: the real clusterstore and the real connector, over a
`resty.redis` stub that pools sockets by name as an OpenResty cosocket does.

clusterstore then names the pool after the settings. The connector hands the same `connection_options` to the
sentinels, the master and the replicas, and an explicit pool name replaces the default `host:port`: without the
address in it, a socket open to a Sentinel was reused for the master."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

PREAMBLE = r"""
ngx = { ERR = 1, WARN = 2, INFO = 3, log = function() end, md5 = function(value) return value end,
    config = { subsystem = "http" }, re = { match = function() end } }
package.preload["middleclass"] = function() return assert(loadfile(ROOT .. "/src/bw/lua/middleclass.lua"))() end
package.preload["bunkerweb.logger"] = function() return { new = function() return { log = function() end } end } end
local settings = {
    USE_REDIS = "yes", REDIS_HOST = "", REDIS_PORT = "6379", REDIS_DATABASE = "2", REDIS_SSL = "no",
    REDIS_SSL_VERIFY = "yes", REDIS_TIMEOUT = "1000", REDIS_KEEPALIVE_IDLE = "30000", REDIS_KEEPALIVE_POOL = "10",
    REDIS_USERNAME = "app", REDIS_PASSWORD = "redis-secret", REDIS_SENTINEL_HOSTS = "s1:26379 s2:26379",
    REDIS_SENTINEL_USERNAME = "", REDIS_SENTINEL_PASSWORD = "sentinel-secret", REDIS_SENTINEL_MASTER = "bw",
    REDIS_CLUSTER_NODES = "",
}
package.preload["bunkerweb.utils"] = function()
    return {
        get_variable = function(name) return settings[name] or "info" end,
        parse_duration = function(value) return tonumber(value) end,
        is_cosocket_available = function() return true end,
        is_connection_error = function() return false end,
        is_protocol_error = function() return false end,
    }
end
package.preload["bunkerweb.redisendpoints"] = function()
    return {
        socket_host = function(host) return host end,
        parse_endpoint = function(endpoint)
            local host, port = endpoint:match("^(.-):(%d+)$")
            return host, tonumber(port)
        end,
    }
end
package.preload["bunkerweb.rediskeys"] = function()
    return { cluster_config_error = function() end, nodes_value = function() end }
end
local generation
package.loaded["bunkerweb.datastore"] = { generation = function() return generation end }

-- A socket remembers the server it was opened to; a pooled one is handed back whatever address is asked for.
local idle, names = {}, {}
package.preload["resty.redis"] = function()
    return {
        add_commands = function() end,
        new = function()
            local red, socket = {}, nil
            function red.set_timeouts() end
            function red.connect(_, host, port, options)
                local address = host .. ":" .. port
                local name = options and options.pool or address
                names[address] = name
                local pooled = idle[name] and table.remove(idle[name])
                socket = pooled or { server = address, pool = name, reused = 0 }
                socket.reused = pooled and socket.reused + 1 or 0
                return true
            end
            function red.set_keepalive()
                idle[socket.pool] = idle[socket.pool] or {}
                table.insert(idle[socket.pool], socket)
                return true
            end
            function red.get_reused_times() return socket.reused end
            function red.auth() return true end
            function red.select() return true end
            function red.close() return true end
            function red.ping() return socket.server end
            function red.sentinel(_, command)
                assert(socket.server:match("^s%d:26379$"), "sentinel command sent to " .. socket.server)
                if command == "get-master-addr-by-name" then
                    return { "master", "6379" }
                end
                return { { "ip", "replica", "port", "6379", "master-link-status", "ok", "flags", "slave" } }
            end
            return red
        end,
    }
end
package.path = ROOT .. "/src/deps/src/lua-resty-redis-connector/lib/?.lua;" .. package.path
local clusterstore = assert(loadfile(ROOT .. "/src/bw/lua/bunkerweb/clusterstore.lua"))()

-- Which server answered one command on a connection of this kind.
local function answered(readonly)
    local store = clusterstore:new()
    assert(store:connect(readonly))
    local server = assert(store:call("ping"))
    store:close()
    return server, store
end
"""


def run(body):
    script = f"local ROOT = {str(ROOT)!r}\n{PREAMBLE}\n{body}\nprint('OK')"
    done = subprocess.run([LUA, "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.strip().endswith("OK"), done.stdout + done.stderr


def test_each_server_has_its_own_pool_after_a_hot_apply():
    run("""
for _, served in ipairs({ false, 1, 2 }) do
    generation = served or nil
    for _ = 1, 3 do
        local server, store = answered(false)
        assert(server == "master:6379", "a write reached " .. server)
        server = answered(true)
        assert(server == "replica:6379", "a read reached " .. server)
        -- the address is added to the connector's own copy, never to the memoised options
        local pool = store.options.connection_options.pool
        assert(pool == nil or not pool:find("|", 1, true), pool)
    end
    for _, address in ipairs({ "s1:26379", "master:6379", "replica:6379" }) do
        local name = names[address]
        if served then
            assert(name:sub(-#address - 1) == "|" .. address, name)
        else
            assert(name == address, "no pool name before the first hot apply: " .. name)
        end
    end
end
""")


@pytest.mark.parametrize(
    "setting",
    [
        "REDIS_SSL",
        "REDIS_SSL_VERIFY",
        "REDIS_DATABASE",
        "REDIS_USERNAME",
        "REDIS_PASSWORD",
        "REDIS_SENTINEL_USERNAME",
        "REDIS_SENTINEL_PASSWORD",
    ],
)
def test_other_credentials_tls_or_database_use_other_pools(setting):
    run(f"""
generation = 1
answered(false)
local before = {{ sentinel = names["s1:26379"], master = names["master:6379"] }}
settings.{setting} = settings.{setting} == "yes" and "no" or "yes"
generation = 2
answered(false)
assert(names["s1:26379"] ~= before.sentinel and names["master:6379"] ~= before.master, "a socket of the old settings could be reused")
""")
