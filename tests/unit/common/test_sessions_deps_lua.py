"""What the bundled lua-resty-session 4.5.0 needs from BunkerWeb's own session code.

* ``sessions:init()`` reads revocations straight from the shared dictionary (no worker-local cache, no error cache): a
  cached revocation or lookup error would let a destroyed cookie session live on in another worker.
* ``sessions:init()`` warns, and still uses the value, when an operator-chosen ``SESSIONS_SECRET`` is shorter than 16
  characters: the secret is hashed once and never stretched, so a short one can be guessed offline from a captured cookie.
* ``utils.get_session`` carries on with a fresh session when the revocation write of ``session:destroy()`` fails (4.5.0
  returns that error, 4.3.0 swallowed it), and still fails on every other destroy error.

Runs the real ``sessions.lua`` and ``utils.lua`` under plain Lua with OpenResty and the sibling modules stubbed.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SESSIONS = ROOT / "src/common/core/sessions/sessions.lua"
UTILS = ROOT / "src/bw/lua/bunkerweb/utils.lua"
LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

EMIT = r"""
local function enc(v)
    local t = type(v)
    if t == "table" then
        local n, keys = 0, {}
        for k in pairs(v) do n = n + 1 keys[#keys + 1] = k end
        if n == #v then
            local p = {}
            for _, x in ipairs(v) do p[#p + 1] = enc(x) end
            return "[" .. table.concat(p, ",") .. "]"
        end
        table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
        local p = {}
        for _, k in ipairs(keys) do p[#p + 1] = enc(tostring(k)) .. ":" .. enc(v[k]) end
        return "{" .. table.concat(p, ",") .. "}"
    elseif t == "string" then
        return '"' .. v:gsub('[%c"\\]', function(c) return string.format("\\u%04x", c:byte()) end) .. '"'
    elseif t == "nil" then
        return "null"
    end
    return tostring(v)
end
function emit(v) print(enc(v)) end
unpack = unpack or table.unpack
"""

SESSIONS_PRELUDE = r"""
ngx = { ERR = "ERR", WARN = "WARN", NOTICE = "NOTICE", shared = { sessions_revocation = {} } }
LOGS, STORE = {}, {}
VARIABLES = { SESSIONS_SECRET = "a-long-enough-secret-value", SESSIONS_NAME = "test" }

package.loaded["cjson"] = { encode = function() return "{}" end }
package.loaded["middleclass"] = function(_, parent)
    local klass = {}
    klass.__index = klass
    klass.new = function(k, ctx)
        local o = setmetatable({}, k)
        o:initialize(ctx)
        return o
    end
    setmetatable(klass, { __index = parent })
    return klass
end
package.loaded["bunkerweb.plugin"] = {
    initialize = function(self, _, ctx)
        self.ctx = ctx
        self.kind = "http"
        self.is_loading = false
        self.variables = VARIABLES
        self.logger = { log = function(_, level, msg) LOGS[#LOGS + 1] = { level, msg } end }
        self.internalstore = {
            get = function(_, key) return STORE[key] end,
            set = function(_, key, value) STORE[key] = value return true end,
        }
    end,
    ret = function(_, ok, msg) return { ret = ok, msg = msg } end,
}
package.loaded["bunkerweb.redisendpoints"] = {}
package.loaded["bunkerweb.rediskeys"] = { cluster_config_error = function() return nil end }
package.loaded["resty.session"] = { init = function(config) CONFIG = config end }
package.loaded["bunkerweb.utils"] = {
    get_variable = function() return "" end,
    parse_duration = function() return 1 end,
    rand = function(len) return string.rep("r", len) end,
}
redis_vars = nil
local sessions = dofile(__MODULE__)
local p = sessions:new({})
"""

UTILS_PRELUDE = r"""
LOGS = {}
NULL = setmetatable({}, { __tostring = function() return "ngx.null" end })
VARIABLES = { global = {} }

local function new_dict()
    local d = { data = {} }
    function d:get(k) return self.data[k] end
    function d:set(k, v) self.data[k] = v return true end
    function d:safe_set(k, v) self.data[k] = v return true end
    function d:safe_add(k, v) if self.data[k] ~= nil then return false, "exists" end self.data[k] = v return true end
    function d:delete(k) self.data[k] = nil end
    function d:get_keys() local ks = {} for k in pairs(self.data) do ks[#ks + 1] = k end table.sort(ks) return ks end
    return d
end
SHARED = {}
for _, n in ipairs({ "datastore", "datastore_stream", "internalstore", "internalstore_stream" }) do SHARED[n] = new_dict() end

ngx = {
    ERR = "ERR", WARN = "WARN", INFO = "INFO", NOTICE = "NOTICE", DEBUG = "DEBUG", OK = 0,
    HTTP_FORBIDDEN = 403, null = NULL, var = {},
    config = { subsystem = "http" },
    shared = SHARED,
    now = function() return 1000 end,
    sleep = function() end,
    get_phase = function() return "access" end,
    thread = { kill = function() end },
    re = { match = function() return nil end },
    ctx = {},
}

local datastore = {}
datastore.__index = datastore
function datastore:new(dict) return setmetatable({ dict = dict or SHARED.datastore }, datastore) end
function datastore:get(key)
    if key == "variables" then return VARIABLES, "success" end
    local v = self.dict:get(key)
    if v == nil then return nil, "not found" end
    return v, "success"
end
function datastore:set(key, value) self.dict:set(key, value) return true, "success" end
function datastore:set_with_retries(key, value) self.dict:set(key, value) return true, "success" end
function datastore:delete(key) self.dict:delete(key) return true, "success" end
function datastore:keys() return self.dict:get_keys() end
package.loaded["bunkerweb.datastore"] = datastore
package.loaded["bunkerweb.logger"] = { new = function() return { log = function(_, level, msg) LOGS[#LOGS + 1] = level .. ": " .. tostring(msg) end } end }
package.loaded["bunkerweb.mmdb"] = {}
package.loaded["bunkerweb.ipaddr"] = {}
package.loaded["resty.lock"] = {}
package.loaded["bunkerweb.rediskeys"] = { cluster_mode = function() return false end, ban = function(k) return k end }
package.loaded["bunkerweb.duration"] = { parse_duration = function(v) return tonumber(v) end }
package.loaded["cjson"] = { encode = function() return "{}" end, decode = function() return {} end }
package.loaded["resty.ipmatcher"] = {
    new = function() return { match = function() return false end } end,
    parse_ipv4 = function(ip) return type(ip) == "string" and ip:match("^%d+%.%d+%.%d+%.%d+$") ~= nil end,
    parse_ipv6 = function(ip) return type(ip) == "string" and ip:find(":", 1, true) ~= nil end,
}
package.loaded["resty.random"] = { bytes = function(n) return string.rep("\1", n) end }
package.loaded["resty.dns.resolver"] = {}
SESSION_STARTS = {}
package.loaded["resty.session"] = {
    start = function(config)
        SESSION_STARTS[#SESSION_STARTS + 1] = config or false
        return NEXT_SESSION()
    end,
}
local utils = dofile(__MODULE__)

CALLS = {}
local function new_session(exists, metadata)
    local s = { id = #CALLS + 1 }
    local calls = {}
    CALLS[#CALLS + 1] = calls
    function s:get(key) calls[#calls + 1] = "get" return key == "metadata" and metadata or nil end
    function s:set(key) calls[#calls + 1] = "set:" .. key end
    function s:clear_request_cookie() calls[#calls + 1] = "clear_request_cookie" end
    function s:destroy() calls[#calls + 1] = "destroy" return table.unpack(DESTROY_RESULT or { true }) end
    return s, nil, exists, false
end
QUEUE = {}
NEXT_SESSION = function() return table.unpack(table.remove(QUEUE, 1)) end
local function push(exists, metadata) QUEUE[#QUEUE + 1] = table.pack(new_session(exists, metadata)) end
VARIABLES = { global = { SESSIONS_CHECK_IP = "yes", SESSIONS_CHECK_USER_AGENT = "no", SESSIONS_DOMAIN = "" } }
push(true, { IP = "9.9.9.9", USER_AGENT = "" })  -- stale session: the client IP changed
push(false)                                      -- the fresh one
"""


def lua_string(value):
    """A Lua string literal of decimal byte escapes, so multibyte text reaches Lua as its UTF-8 bytes."""
    return '"' + "".join(f"\\{byte:03d}" for byte in value.encode("utf-8")) + '"'


def run(script):
    assert LUA is not None
    result = subprocess.run([LUA, "-"], input=EMIT + script, capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def init_sessions(secret=None, shm=True):
    body = SESSIONS_PRELUDE.replace("__MODULE__", json.dumps(str(SESSIONS)))
    if secret is not None:
        body += f"VARIABLES.SESSIONS_SECRET = {lua_string(secret)}\n"
    if not shm:
        body += "ngx.shared.sessions_revocation = nil\n"
    return run(body + "local r = p:init()\nemit({ ret = r.ret, logs = LOGS, config = CONFIG })")


def get_session_after_failed_destroy(destroy_result):
    body = UTILS_PRELUDE.replace("__MODULE__", json.dumps(str(UTILS))) + f"DESTROY_RESULT = {destroy_result}\n"
    return run(body + r"""
local ctx = { bw = { remote_addr = "1.2.3.4", http_user_agent = "curl" } }
local session, err = utils.get_session(ctx)
local warned = false
for _, line in ipairs(LOGS) do
    if line:find("^WARN") and line:find("unable to mark session revoked", 1, true) then warned = true end
end
emit({ fresh = session and session.id, err = err, warned = warned, first = CALLS[1] })
""")


def test_revocations_are_read_from_the_shared_dictionary_on_every_request():
    out = init_sessions()

    assert out["ret"] is True
    config = out["config"]
    assert config["revocation"] == "shm"
    assert config["revocation_fail_mode"] == "open"
    assert config["revocation_cache_ttl"] == 0
    assert config["revocation_error_cache_ttl"] == 0


def test_no_revocation_config_without_the_shared_dictionary():
    out = init_sessions(shm=False)

    assert "revocation" not in out["config"]
    assert "revocation_cache_ttl" not in out["config"]


def _warnings(out):
    return [msg for level, msg in out["logs"] if level == "WARN" and "SESSIONS_SECRET" in msg]


@pytest.mark.parametrize("secret", ["s3cr3t!", "9", "x" * 15, "é" * 8, "é" * 15, "€" * 15, "😀" * 15])
def test_a_short_secret_is_warned_about_and_still_used(secret):
    out = init_sessions(secret)

    assert out["ret"] is True
    assert len(_warnings(out)) == 1 and "16" in _warnings(out)[0]
    assert all(secret not in msg for _, msg in out["logs"])  # the value itself is never logged
    assert out["config"]["secret"] == secret


@pytest.mark.parametrize("secret", ["x" * 16, "a-long-enough-secret-value-123", "random", "é" * 16, "€" * 16, "😀" * 16, "é" * 8 + "x" * 8])
def test_a_long_enough_secret_or_random_is_not_warned_about(secret):
    assert _warnings(init_sessions(secret)) == []


def test_failed_revocation_write_on_destroy_is_a_warning_and_the_request_gets_a_fresh_session():
    out = get_session_after_failed_destroy('{ nil, "unable to mark session revoked: no memory" }')

    assert out.get("fresh") == 2
    assert out.get("err") is None
    assert out["warned"] is True
    assert out["first"] == ["get", "clear_request_cookie", "destroy"]


def test_other_destroy_errors_still_fail_the_session():
    out = get_session_after_failed_destroy('{ nil, "unable to destroy session: redis down" }')

    assert out.get("fresh") is None
    assert out.get("err") == "unable to destroy session: redis down"
    assert out["warned"] is False
