"""Bad Behavior does not count the failures mTLS causes unless ``MTLS_COUNT_BAD_BEHAVIOR`` is yes.

The mark is the nginx variable ``$mtls_cert_error`` (set by the plugin's 495/496 error location) or the ``mtls`` deny
reason recorded by the access phase. Any other 400 on the same service counts under both values.
"""

import subprocess

import pytest

from test_badbehavior_ban_clears_counter import BADBEHAVIOR_LUA, LUA, MIDDLECLASS_LUA, PREAMBLE, REDISKEYS_LUA, ROOT, needs_lua

pytestmark = needs_lua


def log(*, status=400, count=None, mark=False, reason=None, var_reason=None):
    """Run ``badbehavior:log()`` once and return (message, queued increments)."""
    preamble = PREAMBLE.replace(
        "local badbehavior = dofile(BADBEHAVIOR)",
        """local utils = require("bunkerweb.utils")
utils.parse_duration = function(value) return tonumber(value) end
utils.get_variable = function(name) return MTLS_SETTINGS[name], "success" end
local badbehavior = dofile(BADBEHAVIOR)""",
    )
    body = f"""
MTLS_SETTINGS = {{ {f'MTLS_COUNT_BAD_BEHAVIOR = "{count}"' if count else ""} }}
local bb = new_plugin()
bb.ctx.bw.remote_addr = "203.0.113.9"
bb.ctx.bw.server_name = "app.example.com"
bb.variables = {{
    USE_BAD_BEHAVIOR = "yes", BAD_BEHAVIOR_STATUS_CODES = "400 403", BAD_BEHAVIOR_BAN_SCOPE = "service",
    BAD_BEHAVIOR_BAN_TIME = "3600", BAD_BEHAVIOR_COUNT_TIME = "60", BAD_BEHAVIOR_THRESHOLD = "10",
}}
ngx.status = {status}
ngx.var.mtls_cert_error = {'"yes"' if mark else "nil"}
ngx.var.reason = {f'"{var_reason}"' if var_reason else "nil"}
bb.ctx.bw.reason = {f'"{reason}"' if reason else "nil"}
local ok, msg = bb:log()
assert(ok, msg)
io.write(msg, "\\n", #(lists.plugin_badbehavior_incr or {{}}))
"""
    result = subprocess.run(
        [LUA, "-", str(BADBEHAVIOR_LUA), str(MIDDLECLASS_LUA), str(REDISKEYS_LUA), "http"],
        input=f'package.path = "{ROOT / "src/bw/lua"}/?.lua;" .. package.path\n' + preamble + body,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    message, queued = result.stdout.splitlines()[-2:]
    return message, int(queued)


SKIPPED = "mTLS failure, not counted (MTLS_COUNT_BAD_BEHAVIOR=no)"
COUNTED = ("success", 1)


@pytest.mark.parametrize("count", [None, "no"])
def test_the_failures_mtls_causes_are_not_counted(count):
    assert log(count=count, mark=True) == (SKIPPED, 0)
    assert log(status=403, count=count, reason="mtls") == (SKIPPED, 0)
    assert log(count=count, var_reason="mtls") == (SKIPPED, 0)


def test_they_count_when_the_setting_is_yes():
    assert log(count="yes", mark=True) == COUNTED
    assert log(status=403, count="yes", reason="mtls") == COUNTED


@pytest.mark.parametrize("count", [None, "no", "yes"])
def test_other_failures_of_the_service_still_count(count):
    assert log(count=count) == COUNTED
    assert log(status=403, count=count, reason="blacklist") == COUNTED


def test_an_unwatched_status_is_left_alone_first():
    assert log(status=200, mark=True) == ("not increasing counter", 0)
