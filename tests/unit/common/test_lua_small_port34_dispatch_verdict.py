"""The access and log dispatchers name the decision that was applied, not the whitelist flag (dev ef275c949).

A plugin ordered before ``whitelist`` (``mtls`` is) can refuse a client that the whitelist flag already marks.
The access phase returns the 403 whatever the flag says, but its WARN line read ``allowed access from mtls``
and the log phase wrote ``client was allowed with reason mtls``: an operator reading the log concluded that a
refused client got through. The rendered ``access_by_lua_block`` and ``log_by_lua_block`` run under plain
``lua`` with the BunkerWeb modules stubbed.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_access_rewritten_requests import lua_block  # type: ignore  # noqa: E402

LUA = shutil.which("lua") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

HARNESS = r"""
local access_path, log_path, scenario = arg[1], arg[2], arg[3]
local EMITTED, EXITS = {}, {}
local function emit(line) EMITTED[#EMITTED + 1] = line end

MODE, WHITELISTED, RESULT, STORED_BAN = "block", false, { ret = true, msg = "ok" }, nil
assert(load(scenario))()

_G.ngx = {
    ERR = "ERR", WARN = "WARN", NOTICE = "NOTICE", INFO = "INFO", OK = 0,
    HTTP_MOVED_TEMPORARILY = 302, HTTP_BAD_REQUEST = 400, HTTP_TOO_MANY_REQUESTS = 429, HTTP_NOT_ALLOWED = 405,
    ctx = {}, shared = { internalstore = {} }, var = { server_name = "svc.test" },
    req = { is_internal = function() return false end },
    exit = function(status) EXITS[#EXITS + 1] = tostring(status) end,
    redirect = function() end,
}

local order = { global = { access = { "p1" }, log = {} } }
local modules = {
    cjson = { encode = function() return "{}" end },
    ["ngx.errlog"] = { get_sys_filter_level = function() return "INFO" end },
    ["bunkerweb.logger"] = { new = function(_, name) return { log = function(_, level, msg) emit(level .. " [" .. name .. "] " .. msg) end } end },
    ["bunkerweb.datastore"] = { new = function() return { get = function() return order end } end },
    ["bunkerweb.cachestore"] = { new = function() return { update = function() return true end } end },
    ["bunkerweb.helpers"] = {
        fill_ctx = function()
            ngx.ctx.bw = ngx.ctx.bw or { remote_addr = "203.0.113.9", server_name = "svc.test", is_whitelisted = WHITELISTED and "yes" or "no" }
            return true, "ok", nil, ngx.ctx
        end,
        save_ctx = function() end,
        require_plugin = function() return { access = true } end,
        new_plugin = function(plugin) return true, plugin end,
        call_plugin = function() return true, RESULT end,
    },
    ["bunkerweb.utils"] = {
        is_whitelisted = function(ctx) return ctx.bw.is_whitelisted == "yes" end,
        is_ip_whitelisted = function() return false, "no" end,
        is_banned = function() return false end,
        get_deny_status = function() return 403 end,
        get_security_mode = function() return MODE end,
        save_session = function() return true, "saved" end,
        set_reason = function(reason, data, ctx)
            ctx.bw.reason, ctx.bw.reason_data, ctx.bw.security_mode = reason, data or {}, MODE
        end,
        -- a ban record found at log time is what get_reason returns for a request no plugin denied
        get_reason = function(ctx)
            if ctx.bw.reason then return ctx.bw.reason, ctx.bw.reason_data, MODE end
            if STORED_BAN then return STORED_BAN, {}, MODE end
        end,
    },
}
_G.require = function(name)
    return assert(modules[name], "unexpected require : " .. tostring(name))
end

assert(loadfile(access_path))()
assert(loadfile(log_path))()
for _, line in ipairs(EMITTED) do print("LOG\t" .. line) end
for _, status in ipairs(EXITS) do print("EXIT\t" .. status) end
"""

DENY_403 = "RESULT = { ret = true, msg = 'client certificate required', status = 403, data = { id = 'mtls' } }"
DENY_429 = "RESULT = { ret = true, msg = 'too many', status = 429, data = { id = 'limit' } }"


def run(tmp_path, scenario: str):
    """Run the access then the log dispatcher once; return ``(verdict lines, exits)``."""
    for name, template, directive in (
        ("access.lua", "server-http/access-lua.conf", "access_by_lua_block"),
        ("log.lua", "server-http/log-lua.conf", "log_by_lua_block"),
    ):
        (tmp_path / name).write_text(lua_block(template, directive), encoding="utf-8")
    (tmp_path / "harness.lua").write_text(HARNESS, encoding="utf-8")
    done = subprocess.run(
        [str(LUA), str(tmp_path / "harness.lua"), str(tmp_path / "access.lua"), str(tmp_path / "log.lua"), scenario],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    rows = [line.split("\t", 1) for line in done.stdout.splitlines()]
    lines = [value for kind, value in rows if kind == "LOG"]
    verdicts = [line for line in lines if any(word in line for word in (" allow", " denied", " deny", "was allowed", "was denied"))]
    return verdicts, [value for kind, value in rows if kind == "EXIT"]


@pytest.mark.parametrize("whitelisted", ["false", "true"], ids=["not whitelisted", "whitelisted"])
@pytest.mark.parametrize(
    ("deny", "reason"),
    [(DENY_403, "p1"), (DENY_429, "p1")],
    ids=["deny status", "reason status"],
)
def test_a_denied_request_is_logged_denied_in_both_phases(tmp_path, whitelisted, deny, reason):
    verdicts, exits = run(tmp_path, f"WHITELISTED = {whitelisted}\n{deny}")
    assert exits in (["403"], ["429"])
    assert verdicts == [
        f"WARN [ACCESS] denied access from p1 : {'client certificate required' if deny is DENY_403 else 'too many'}",
        f"INFO [LOG] client was denied with reason {reason} and data = {{}}",
    ]


def test_a_whitelisted_request_a_stored_ban_would_have_denied_is_still_logged_allowed(tmp_path):
    """The whitelist rescued it: no plugin denied it, so the reason found at log time was not applied."""
    verdicts, exits = run(tmp_path, "WHITELISTED = true\nSTORED_BAN = 'bad behavior'")
    assert exits == []
    assert verdicts == ["INFO [LOG] client was allowed with reason bad behavior and data = {}"]


def test_a_request_denied_by_the_stored_ban_is_still_logged_denied(tmp_path):
    verdicts, _ = run(tmp_path, "STORED_BAN = 'bad behavior'")
    assert verdicts == ["INFO [LOG] client was denied with reason bad behavior and data = {}"]


@pytest.mark.parametrize(
    ("whitelisted", "access_line", "log_line"),
    [
        ("false", "WARN [ACCESS] detected deny access from p1 : client certificate required", "INFO [LOG] detected client deny with reason p1 and data = {}"),
        ("true", "WARN [ACCESS] detected allow access from p1 : client certificate required", "INFO [LOG] detected client allow with reason p1 and data = {}"),
    ],
    ids=["not whitelisted", "whitelisted"],
)
def test_detect_mode_wording_is_unchanged(tmp_path, whitelisted, access_line, log_line):
    verdicts, exits = run(tmp_path, f"MODE = 'detect'\nWHITELISTED = {whitelisted}\n{DENY_403}")
    assert exits == []
    assert verdicts == [access_line, log_line]
