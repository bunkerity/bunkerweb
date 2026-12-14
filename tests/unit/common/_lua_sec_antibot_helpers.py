"""Harness running the real ``antibot.lua`` with OpenResty stubbed, for the L-LUA-SEC port (dev ``fc6101d8f``, ``8bd4bc449``).

A test body is Lua appended to :data:`HARNESS`; it reports with ``emit(key, value)`` and :func:`run` hands the
values back as a ``dict[str, str]``. ``BW_UNIT_ANTIBOT_LUA`` points the harness at another ``antibot.lua`` (RED run).
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
ANTIBOT = ROOT / "src" / "common" / "core" / "antibot" / "antibot.lua"

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
requires_lua = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

HARNESS = r"""
NOW = 1000000
VARIABLES = {}
LOGS, CACHE, SESSION_WRITES = {}, {}, 0

function emit(key, value) print(key .. "\t" .. tostring(value)) end

ngx = {
    ERR = "ERR", INFO = "INFO", WARN = "WARN", OK = 0, HTTP_OK = 200, HTTP_INTERNAL_SERVER_ERROR = 500,
    var = {}, header = {},
    config = { subsystem = "http" },
    get_phase = function() return "access" end,
    now = function() return NOW end,
}

package.loaded["middleclass"] = function(name, parent)
    local klass = { name = name }
    klass.__index = klass
    setmetatable(klass, { __index = parent })
    klass.new = function(cls, ...)
        local obj = setmetatable({}, cls)
        obj:initialize(...)
        return obj
    end
    return klass
end

-- Arrays of strings are all the plugin encodes.
package.loaded["cjson"] = {
    encode = function(t)
        local parts = {}
        for _, v in ipairs(t) do parts[#parts + 1] = string.format("%q", v) end
        return "[" .. table.concat(parts, ",") .. "]"
    end,
    decode = function() return {} end,
}

-- A checksum, not a cryptographic hash: enough to tell two inputs apart and to hide them.
package.loaded["resty.sha256"] = { new = function()
    local data = {}
    return {
        update = function(_, chunk) data[#data + 1] = chunk end,
        final = function()
            local h = 5381
            for _, byte in ipairs({ table.concat(data):byte(1, -1) }) do h = (h * 33 + byte) % 4294967296 end
            return string.format("%08x", h)
        end,
    }
end }
package.loaded["resty.string"] = { to_hex = function(s) return s end }
package.loaded["base64"] = { encode = function(s) return s end }
package.loaded["antibot.captcha"] = { new = function() return {} end }
package.loaded["resty.http"] = { new = function() return nil, "stub" end }
package.loaded["resty.ipmatcher"] = { new = function() return {} end }
package.loaded["resty.template"] = { render = function() end }

package.loaded["bunkerweb.plugin"] = {
    initialize = function(self, name, ctx)
        self.ctx = ctx
        self.variables = VARIABLES
        self.is_loading = false
        self.is_request = true
        self.logger = { log = function(_, level, msg) LOGS[#LOGS + 1] = level .. ": " .. tostring(msg) end }
        self.cachestore_local = {
            get = function(_, key) return true, CACHE[key] end,
            set = function(_, key, value) CACHE[key] = value return true end,
        }
    end,
    load_header_rules = function() return {} end,
    ret = function(_, ok, msg) return { ret = ok, msg = msg } end,
}

local function parse_duration(value)
    local n, unit = tostring(value):match("^(%d+)(%a?)$")
    return tonumber(n) * ({ [""] = 1, s = 1, m = 60, h = 3600, d = 86400 })[unit]
end
if "__DURATION__" ~= "" then parse_duration = dofile("__DURATION__").parse_duration end
local counter = 0
package.loaded["bunkerweb.utils"] = {
    parse_duration = parse_duration,
    rand = function(len) counter = counter + 1 return string.rep(tostring(counter), len) end,
    regex_match = function() return nil end,
    match_header_rules = function() return nil end,
    get_deny_status = function() return 403 end,
}

local ANTIBOT = dofile("__MODULE__")

DEFAULTS = {
    USE_ANTIBOT = "javascript", ANTIBOT_URI = "/challenge", ANTIBOT_TIME_RESOLVE = "60", ANTIBOT_TIME_VALID = "86400",
    ANTIBOT_JAVASCRIPT_DIFFICULTY = "10", ANTIBOT_CAPTCHA_ALPHABET = "abc",
}

-- A plugin instance for `server_name`; `vars` patches the settings. The session is an in-memory table.
function new_plugin(server_name, vars, session_data)
    VARIABLES = {}
    for k, v in pairs(DEFAULTS) do VARIABLES[k] = v end
    for k, v in pairs(vars or {}) do VARIABLES[k] = v end
    local p = ANTIBOT:new({ bw = { server_name = server_name, uri = "/page", request_uri = "/page", http_accept = "text/html",
                                    remote_addr = "1.2.3.4", http_user_agent = "curl" } })
    p.provider = VARIABLES.USE_ANTIBOT
    p.session = { set = function(_, _, data) SESSION_WRITES = SESSION_WRITES + 1 end }
    p.session_data = session_data or {}
    return p
end

-- Prepare a challenge on `server_name`, then mark it solved: the session a client carries afterwards.
function solved_session(server_name, vars)
    local p = new_plugin(server_name, vars)
    p:prepare_challenge()
    p.session_data.resolved = true
    p.session_data.time_valid = NOW
    return p.session_data
end
"""


def run(body: str, *, duration: str = "") -> dict[str, str]:
    """``duration`` is the path of the shipped ``bunkerweb/duration.lua`` when the test needs the real parser."""
    assert LUA is not None
    module = os.environ.get("BW_UNIT_ANTIBOT_LUA") or str(ANTIBOT)
    script = HARNESS.replace("__MODULE__", module).replace("__DURATION__", duration) + "\n" + body
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    out = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition("\t")
        out[key] = value
    return out
