"""A session whose check fails must be destroyed with its stale cookie cleared, and the cookie domain must follow the service.

When the stored IP or user agent no longer matched, ``utils.get_session`` destroyed the session but kept the request cookie,
so the next read re-opened the destroyed session and the browser looped on an empty page. The same function builds the
session cookie: ``SESSIONS_DOMAIN`` must reach ``session.start`` per service, and an empty value must keep the host-only
default. This test runs the real ``utils.lua`` against recording session stand-ins.
Refs: #556, #1018, #3415.
"""

import pytest
from _t2_helpers import LUA, run_script, utils_script

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

SESSION_STUBS = r"""
CALLS = {}
local function new_session(exists, metadata)
    local s = { id = #CALLS + 1 }
    local calls = {}
    CALLS[#CALLS + 1] = calls
    function s:get(key) calls[#calls + 1] = "get" return key == "metadata" and metadata or nil end
    function s:set(key, value) calls[#calls + 1] = "set:" .. key end
    function s:clear_request_cookie() calls[#calls + 1] = "clear_request_cookie" end
    function s:destroy() calls[#calls + 1] = "destroy" return table.unpack(DESTROY_RESULT or { true }) end
    return s, nil, exists, false
end
QUEUE = {}
NEXT_SESSION = function() return table.unpack(table.remove(QUEUE, 1)) end
local function push(exists, metadata) QUEUE[#QUEUE + 1] = table.pack(new_session(exists, metadata)) end
"""


def test_failed_check_clears_the_request_cookie_before_destroying_and_returns_a_fresh_session():
    out = run_script(utils_script(SESSION_STUBS + r"""
VARIABLES = { global = { SESSIONS_CHECK_IP = "yes", SESSIONS_CHECK_USER_AGENT = "no", SESSIONS_DOMAIN = "" } }
push(true, { IP = "9.9.9.9", USER_AGENT = "" })   -- stale session, client IP changed
push(false)                                       -- the fresh one
local ctx = { bw = { remote_addr = "1.2.3.4", http_user_agent = "curl" } }
local session = utils.get_session(ctx)
emit({ first = CALLS[1], fresh = session.id, cached = ctx.bw.sessions_session.id, starts = #SESSION_STARTS, second = CALLS[2] })
"""))
    assert out["first"] == ["get", "clear_request_cookie", "destroy"]
    assert out["fresh"] == 2
    assert out["cached"] == 2
    assert out["starts"] == 2
    assert out["second"] == ["set:metadata"]


def test_passing_check_keeps_the_existing_session_untouched():
    out = run_script(utils_script(SESSION_STUBS + r"""
VARIABLES = { global = { SESSIONS_CHECK_IP = "yes", SESSIONS_CHECK_USER_AGENT = "no", SESSIONS_DOMAIN = "" } }
push(true, { IP = "1.2.3.4", USER_AGENT = "" })
local session = utils.get_session({ bw = { remote_addr = "1.2.3.4", http_user_agent = "curl" } })
emit({ id = session.id, calls = CALLS[1], starts = #SESSION_STARTS })
"""))
    assert out["id"] == 1
    assert out["calls"] == ["get"]
    assert out["starts"] == 1


def test_sessions_domain_reaches_session_start_per_service_and_empty_keeps_the_host_only_default():
    out = run_script(utils_script(SESSION_STUBS + r"""
VARIABLES = {
    global = { MULTISITE = "yes", SESSIONS_CHECK_IP = "no", SESSIONS_CHECK_USER_AGENT = "no", SESSIONS_DOMAIN = "" },
    ["a.example"] = { SESSIONS_DOMAIN = ".a.example" },
    ["b.example"] = {},
}
for _ = 1, 2 do push(false) end
utils.get_session({ bw = { server_name = "a.example", remote_addr = "1.2.3.4" } })
utils.get_session({ bw = { server_name = "b.example", remote_addr = "1.2.3.4" } })
emit({ a = SESSION_STARTS[1] and SESSION_STARTS[1].cookie_domain or "none", b = SESSION_STARTS[2] and SESSION_STARTS[2].cookie_domain or "none" })
"""))
    assert out["a"] == ".a.example"
    assert out["b"] == "none"


def test_failed_revocation_write_on_destroy_is_a_warning_and_the_request_gets_a_fresh_session():
    """lua-resty-session 4.5.0 returns the error of a failed revocation write from ``destroy`` (4.3.0 swallowed it in "open" mode).

    The cookie is cleared and the session closed either way, so the request must carry on with a fresh session instead of
    failing the antibot check with a 500.
    """
    out = run_script(utils_script(SESSION_STUBS + r"""
VARIABLES = { global = { SESSIONS_CHECK_IP = "yes", SESSIONS_CHECK_USER_AGENT = "no", SESSIONS_DOMAIN = "" } }
DESTROY_RESULT = { nil, "unable to mark session revoked: no memory" }
push(true, { IP = "9.9.9.9", USER_AGENT = "" })
push(false)
local ctx = { bw = { remote_addr = "1.2.3.4", http_user_agent = "curl" } }
local session, err = utils.get_session(ctx)
local warned = false
for _, line in ipairs(LOGS) do
    if line:find("^WARN") and line:find("unable to mark session revoked", 1, true) then warned = true end
end
emit({ fresh = session and session.id, err = err, warned = warned, first = CALLS[1] })
"""))
    assert out.get("fresh") == 2
    assert out.get("err") is None
    assert out["warned"] is True
    assert out["first"] == ["get", "clear_request_cookie", "destroy"]


def test_other_destroy_errors_still_fail_the_session():
    out = run_script(utils_script(SESSION_STUBS + r"""
VARIABLES = { global = { SESSIONS_CHECK_IP = "yes", SESSIONS_CHECK_USER_AGENT = "no", SESSIONS_DOMAIN = "" } }
DESTROY_RESULT = { nil, "unable to destroy session: redis down" }
push(true, { IP = "9.9.9.9", USER_AGENT = "" })
push(false)
local session, err = utils.get_session({ bw = { remote_addr = "1.2.3.4", http_user_agent = "curl" } })
emit({ session = session and session.id, err = err })
"""))
    assert out.get("session") is None
    assert out.get("err") == "unable to destroy session: redis down"
