"""The HTTP phase chunks must not build INFO messages when the error log filters INFO out.

Every ``logger:log(INFO, ...)`` of the set/access/header/log chunks (and of the default-server partials)
sits behind ``info_on``, computed once per chunk from ``ngx.errlog.get_sys_filter_level()``. The real
chunk source is run under plain Lua with the plugin pipeline stubbed: below INFO no INFO call reaches the
logger and no message is concatenated or JSON-encoded, and at INFO and above the output is unchanged.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from phase_lua import read_conf  # type: ignore  (tests/unit is on the path)

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
PHASES = ("set", "access", "header", "log")
PARTIALS = tuple(sorted((CONFS / "partials").glob("default-server-*-lua.conf"))) + tuple(CONFS / "server-http" / f"{phase}-lua.conf" for phase in PHASES)

LUA = shutil.which("lua") or shutil.which("luajit")
needs_lua = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

HARNESS = r"""
local level, phase, scenario = tonumber(arg[1]), arg[2], arg[3]
local info_calls, built, encoded, filter_calls = 0, 0, 0, 0
local logs = {}
local token = setmetatable({}, { __concat = function(a, b)
    built = built + 1
    return (type(a) == "table" and "success" or a) .. (type(b) == "table" and "success" or b)
end })
local ctx = { bw = { remote_addr = "192.0.2.1", server_name = "www.example.com" } }
ngx = {
    ERR = 4, WARN = 5, NOTICE = 6, INFO = 7, DEBUG = 8, OK = 0,
    HTTP_MOVED_TEMPORARILY = 302, HTTP_BAD_REQUEST = 400,
    HTTP_TOO_MANY_REQUESTS = 429, HTTP_NOT_ALLOWED = 405,
    ctx = ctx, var = { server_name = "www.example.com" }, shared = { internalstore = {} },
    req = { is_internal = function() return scenario == "internal" end },
    exit = function(s) return s end, redirect = function(u, s) return s end,
}
package.loaded["ngx.errlog"] = { get_sys_filter_level = function()
    filter_calls = filter_calls + 1
    return level
end }
package.loaded["bunkerweb.logger"] = { new = function()
    return { log = function(_, severity, message)
        if severity == ngx.INFO then info_calls = info_calls + 1 end
        if severity <= level then logs[#logs + 1] = severity .. ":" .. message end
    end }
end }
local order = { [phase] = { "missing", "broken", "no_method", "new_fail", "call_fail", "ret_fail", "success" } }
package.loaded["bunkerweb.datastore"] = { new = function()
    return { get = function() return order end }
end }
package.loaded["bunkerweb.cachestore"] = { new = function()
    return { update = function() return true end }
end }
package.loaded["bunkerweb.helpers"] = {
    fill_ctx = function() return true, "success", nil, ctx end,
    save_ctx = function() end,
    export_ctx_vars = function() return true end,
    require_plugin = function(id)
        if id == "missing" then return nil, "missing plugin" end
        if id == "broken" then return false, "broken plugin" end
        if id == "no_method" then return {} end
        return { [phase] = true, id = id }
    end,
    new_plugin = function(p)
        if p.id == "new_fail" then return false, "new failed" end
        return true, p
    end,
    call_plugin = function(p)
        if p.id == "call_fail" then return false, "call failed" end
        if p.id == "ret_fail" then return true, { ret = false, msg = "ret failed" } end
        return true, { ret = true, msg = token, status = scenario == "status" and 201 or nil,
                       redirect = scenario == "redirect" and "/next" or nil }
    end,
}
package.loaded["bunkerweb.utils"] = {
    is_whitelisted = function() return scenario == "allowed" or scenario == "detect_allowed" end,
    is_ip_whitelisted = function() return false end,
    is_banned = function() return false end,
    set_reason = function() end, get_deny_status = function() return 403 end,
    save_session = function() return true, "session saved" end,
    get_security_mode = function() return scenario:match("^detect") and "detect" or "block" end,
    get_reason = function()
        return "test", scenario == "challenge" and { action = "challenge" } or {}, scenario:match("^detect") and "detect" or "block"
    end,
}
package.loaded["cjson"] = { encode = function()
    encoded = encoded + 1
    return "{}"
end }
local chunk = assert(loadfile(arg[4]))
chunk()
print(info_calls .. "|" .. built .. "|" .. encoded .. "|" .. filter_calls)
print(table.concat(logs, "\n"))
"""


def chunk_of(phase: str) -> str:
    text = read_conf(CONFS / "server-http" / f"{phase}-lua.conf")
    match = re.search(r"_by_lua_block[^{]*\{(.*)\}\s*$", text, re.S)
    assert match, f"{phase}-lua.conf: no lua block"
    return match.group(1)


def run_chunk(tmp_path, chunk, phase, level, scenario):
    script = tmp_path / "harness.lua"
    script.write_text(HARNESS, encoding="utf-8")
    source = tmp_path / "chunk.lua"
    source.write_text(chunk, encoding="utf-8")
    result = subprocess.run([LUA, str(script), str(level), phase, scenario, str(source)], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    counts, _, logs = result.stdout.partition("\n")
    return tuple(map(int, counts.split("|"))), logs


@needs_lua
@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize("scenario", ["normal", "internal", "allowed", "detect", "detect_allowed", "challenge", "status", "redirect"])
@pytest.mark.parametrize("level", [4, 6, 7, 8], ids=["err", "notice", "info", "debug"])
def test_info_messages_are_lazy_and_visible_output_is_unchanged(tmp_path, phase, scenario, level):
    chunk = chunk_of(phase)
    # Strip only this optimization to run the original calls as the output control.
    control = re.sub(r"if info_on then (logger:log\([^\n]*\)) end", r"\1", chunk)
    before, expected = run_chunk(tmp_path, control, phase, level, scenario)
    after, actual = run_chunk(tmp_path, chunk, phase, level, scenario)
    assert actual == expected
    if level < 7:
        assert after[0] == 0, f"suppressed INFO reached the logger: {after[0]} calls"
        # NOTICE lines for a status or redirect also concatenate the plugin message.
        if scenario not in ("status", "redirect"):
            assert after[1:3] == (0, 0), "suppressed INFO built strings or encoded JSON"
    else:
        assert after[:3] == before[:3]
    assert after[3] == 1, "the effective log level is queried once per chunk"


@pytest.mark.parametrize("path", PARTIALS, ids=lambda p: p.name)
def test_every_info_call_is_guarded_and_info_on_is_declared(path):
    text = read_conf(path)
    calls = re.findall(r"logger:log\((?:ngx\.)?INFO,", text)
    guarded = re.findall(r"if info_on then logger:log\((?:ngx\.)?INFO,", text)
    assert len(calls) == len(guarded), f"{path.name}: {len(calls) - len(guarded)} unguarded INFO call(s)"
    if calls:
        declaration = 'local info_on = require("ngx.errlog").get_sys_filter_level() >= ngx.INFO'
        assert text.count(declaration) == 1
        assert text.index("local ngx = ngx") < text.index(declaration) < text.index("info_on then")
