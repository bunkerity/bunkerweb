"""Small Lua harness for the request-path security regressions of the DEV-35 port (lane L-LUA-SEC).

Runs the **real** ``src/common/core/<plugin>/<plugin>.lua`` under plain ``lua`` with OpenResty stubbed at its
boundary. A test body is Lua appended to :data:`HARNESS`; it reports with ``emit(key, value)`` and :func:`run`
hands the values back as a ``dict[str, str]``.

``BW_UNIT_LUA_CORE_DIR`` points the harness at another tree with the same ``<plugin>/<plugin>.lua`` layout, for
the RED run against the unfixed files.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "src" / "common" / "core"

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
requires_lua = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

HARNESS = r"""
-- ---------------------------------------------------------------- scenario state (tests override)
PHASE = "access"
NOW = 1000000
VARIABLES = {}      -- self.variables of the plugin
STORE = {}          -- internalstore
DS = {}             -- datastore
CACHE = {}          -- cachestore_local
METRICS, LOGS = {}, {}
GETVAR = {}
SECURITY_MODE, DENY_STATUS = "block", 403
COUNTRY_DB_ERR = nil

function emit(key, value) print(key .. "\t" .. tostring(value)) end

local real_time = os.time
os.time = function(t) if t then return NOW end return real_time() end

-- ---------------------------------------------------------------- ngx
ngx = {
    ERR = "ERR", WARN = "WARN", INFO = "INFO", OK = 0,
    HTTP_TOO_MANY_REQUESTS = 429,
    var = {}, header = {},
    config = { subsystem = "http" },
    get_phase = function() return PHASE end,
}

-- ---------------------------------------------------------------- libraries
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

-- Flat arrays of integers (limit counters) and flat string maps (country verdicts) are all the plugins store.
package.loaded["cjson"] = {
    encode = function(t)
        if #t > 0 then
            local parts = {}
            for _, v in ipairs(t) do parts[#parts + 1] = string.format("%d", v) end
            return "[" .. table.concat(parts, ",") .. "]"
        end
        local keys = {}
        for k in pairs(t) do keys[#keys + 1] = k end
        table.sort(keys)
        local parts = {}
        for _, k in ipairs(keys) do parts[#parts + 1] = '"' .. k .. '":"' .. tostring(t[k]) .. '"' end
        return "{" .. table.concat(parts, ",") .. "}"
    end,
    decode = function(s)
        local t = {}
        if s:sub(1, 1) == "[" then
            for n in s:gmatch("%-?%d+") do t[#t + 1] = tonumber(n) end
            return t
        end
        for k, v in s:gmatch('"([^"]+)":"([^"]*)"') do t[k] = v end
        return t
    end,
}

package.loaded["bunkerweb.plugin"] = {
    initialize = function(self, name, ctx)
        self.ctx = ctx
        self.variables = VARIABLES
        self.is_loading = false
        self.is_request = true
        self.logger = { log = function(_, level, msg) LOGS[#LOGS + 1] = level .. ": " .. tostring(msg) end }
        self.internalstore = {
            get = function(_, key)
                local value = STORE[key]
                if value == nil then return nil, "not found" end
                return value, "success"
            end,
        }
        self.datastore = {
            get = function(_, key)
                local value = DS[key]
                if value == nil then return nil, "not found" end
                return value, "success"
            end,
            set_with_retries = function(_, key, value) DS[key] = value return true end,
            incr_with_retries = function(_, key) DS[key] = (DS[key] or 0) + 1 return DS[key] end,
        }
        self.cachestore_local = {
            get = function(_, key)
                if CACHE[key] == nil then return false, nil end
                return true, CACHE[key]
            end,
            set = function(_, key, value, ttl) CACHE[key] = value CACHE_TTL = ttl return true end,
        }
    end,
    load_header_rules = function() return {} end,
    ret = function(_, ok, msg, status, redirect, data)
        return { ret = ok, msg = msg, status = status, redirect = redirect, data = data }
    end,
    set_metric = function(_, kind, key, value) METRICS[#METRICS + 1] = kind .. ":" .. key .. "=" .. tostring(value) end,
}

package.loaded["bunkerweb.utils"] = {
    has_variable = function() return true end,
    get_multiple_variables = function() return {}, "success" end,
    get_variable = function(name)
        local value = GETVAR[name]
        if value == nil then return nil, "unset" end
        return value, "success"
    end,
    get_deny_status = function() return DENY_STATUS end,
    get_security_mode = function() return SECURITY_MODE end,
    is_whitelisted = function() return false end,
    match_header_rules = function() return nil end,
    regex_match = function(subject, pattern) if subject and subject:find(pattern) then return { subject } end return nil end,
}

package.loaded["bunkerweb.rediskeys"] = { cluster_mode = function() return false end, escape = function(k) return k end }

PLUGIN = dofile("__MODULE__")

-- Request context; `over` patches ctx.bw.
function ctx(over)
    local bw = { server_name = "www.example.com", remote_addr = "1.2.3.4", uri = "/", scheme = "http", request_method = "GET" }
    for k, v in pairs(over or {}) do bw[k] = v end
    return { bw = bw }
end
"""


def run(plugin: str, body: str) -> dict[str, str]:
    assert LUA is not None
    base = Path(os.environ.get("BW_UNIT_LUA_CORE_DIR") or CORE)
    script = HARNESS.replace("__MODULE__", str(base / plugin / f"{plugin}.lua")) + "\n" + body
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    out = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition("\t")
        out[key] = value
    return out
