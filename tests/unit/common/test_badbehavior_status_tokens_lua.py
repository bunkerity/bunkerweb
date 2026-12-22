"""Badbehavior counts whole status tokens on HTTP and stream paths (PR #4162)."""

import json
import subprocess

import pytest

from test_badbehavior_ban_clears_counter import BADBEHAVIOR_LUA, LUA, MIDDLECLASS_LUA, PREAMBLE, REDISKEYS_LUA, ROOT, needs_lua

pytestmark = needs_lua

LISTS = ["400 401 403 404 405 429 444", "400", "  400   401  ", " ".join(str(code) for code in range(100, 600))]


def run_log(body, subsystem):
    # The timer fixture omits parse_duration; log() captures it when loading the module.
    preamble = PREAMBLE.replace(
        "local badbehavior = dofile(BADBEHAVIOR)",
        'require("bunkerweb.utils").parse_duration = function(value) return tonumber(value) end\nlocal badbehavior = dofile(BADBEHAVIOR)',
    )
    result = subprocess.run(
        [LUA, "-", str(BADBEHAVIOR_LUA), str(MIDDLECLASS_LUA), str(REDISKEYS_LUA), subsystem],
        input=f'package.path = "{ROOT / "src/bw/lua"}/?.lua;" .. package.path\n' + preamble + """
local bb = new_plugin()
bb.ctx.bw.remote_addr = "203.0.113.9"
bb.ctx.bw.server_name = "app.example.com"
bb.variables = {
    USE_BAD_BEHAVIOR = "yes", BAD_BEHAVIOR_BAN_SCOPE = "service",
    BAD_BEHAVIOR_BAN_TIME = "3600", BAD_BEHAVIOR_COUNT_TIME = "60", BAD_BEHAVIOR_THRESHOLD = "10",
}
local function set_status(status)
    if subsystem == "http" then
        ngx.status = status
        ngx.var.status = "599"
    else
        ngx.status = nil
        ngx.var.status = tostring(status)
    end
end
local function log()
    if subsystem == "stream" then return bb:log_stream() end
    return bb:log()
end
""" + body,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("subsystem", ["http", "stream"])
@pytest.mark.parametrize("codes", LISTS, ids=["default", "single", "spaces", "all-codes"])
@pytest.mark.parametrize("status", [0, 4, 40, 400, 401, 404, 444, 499, 500])
def test_log_counts_only_listed_status_tokens(codes, status, subsystem):
    listed = str(status) in codes.split()
    run_log(
        f"""
bb.variables.BAD_BEHAVIOR_STATUS_CODES = {json.dumps(codes)}
set_status({status})
local ok, msg = log()
assert(ok, msg)
assert(msg == {json.dumps("success" if listed else "not increasing counter")}, msg)
assert(#(lists.plugin_badbehavior_incr or {{}}) == {int(listed)}, "wrong queue length")
assert(metric_writes == {2 * int(listed)}, "wrong metric count")
if lists.plugin_badbehavior_incr then
    assert(json.decode(lists.plugin_badbehavior_incr[1]).status == "{status}", "wrong queued status")
end
""",
        subsystem,
    )


@pytest.mark.parametrize("subsystem", ["http", "stream"])
def test_every_allowed_single_code_counts_itself_but_never_status_zero(subsystem):
    run_log(
        """
for status = 100, 599 do
    bb.variables.BAD_BEHAVIOR_STATUS_CODES = tostring(status)
    set_status(status)
    local ok, msg = log()
    assert(ok and msg == "success", "did not count status " .. status)
    set_status(0)
    ok, msg = log()
    assert(ok and msg == "not increasing counter", "counted zero for " .. status)
end
assert(#lists.plugin_badbehavior_incr == 500)
assert(metric_writes == 1000)
""",
        subsystem,
    )
