"""``utils.ip_is_global`` must build its reserved-address matcher once per worker, not once per call.

``utils.lua`` requires resty modules at load time, so the function's real source is lifted (as
``test_lua_request_path_ports.py`` does) and run against a counting ``ipmatcher_new`` stub.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
UTILS_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "utils.lua"

LUA = shutil.which("lua") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

HARNESS = """
local constructions, fail = 0, false
local ipmatcher_new = function(networks)
    constructions = constructions + 1
    if fail then return nil, "forced construction failure" end
    return { match = function(_, ip)
        if ip == "bad" then return nil, "bad ip" end
        return ip == "10.0.0.1"
    end }
end
local function ip_key(ip) return ip end
local utils = {}
%s
local function check(ip, expected_global, expected_msg)
    local global, msg = utils.ip_is_global(ip)
    assert(global == expected_global and msg == expected_msg, ip .. ": " .. tostring(global) .. "|" .. tostring(msg))
end
%s
print("OK|" .. constructions)
"""


def lift() -> str:
    match = re.search(r"^local reserved_ipmatcher\n\nutils\.ip_is_global = function.*?^end$", UTILS_LUA.read_text(encoding="utf-8"), re.S | re.M)
    if match:
        return match.group(0)
    match = re.search(r"^utils\.ip_is_global = function.*?^end$", UTILS_LUA.read_text(encoding="utf-8"), re.S | re.M)
    assert match, "utils.ip_is_global not found -- renamed?"
    return match.group(0)


def run(body: str) -> str:
    result = subprocess.run([LUA, "-e", HARNESS % (lift(), body)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_the_matcher_is_built_once_and_results_are_unchanged():
    out = run("""
for _ = 1, 3 do
    check("10.0.0.1", false, "success")
    check("8.8.8.8", true, "success")
end
""")
    assert out == "OK|1"


def test_a_construction_failure_is_not_cached_and_a_later_call_retries():
    out = run("""
fail = true
for attempt = 1, 2 do
    check("8.8.8.8", nil, "can't instantiate ipmatcher : forced construction failure")
    assert(constructions == attempt)
end
fail = false
for _ = 1, 5 do check("8.8.8.8", true, "success") end
""")
    assert out == "OK|3"


def test_an_invalid_client_keeps_the_match_error_and_the_cached_matcher():
    out = run("""
check("bad", nil, "can't check ip : bad ip")
check("8.8.8.8", true, "success")
""")
    assert out == "OK|1"
