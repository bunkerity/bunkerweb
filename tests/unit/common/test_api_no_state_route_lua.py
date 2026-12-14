"""The instance API does not export its own configuration: `/state` is an unknown route.

An earlier build served `GET /state?kind=` (the trees an instance runs, `variables.env` with its keys and tokens included) to a
worker that held no recovery copy. That export left the product: a worker with no copy pushes with a warning instead. The shipped
dispatcher (`api:do_api_call`) is run against every route pattern the shipped `api.lua` registers, and a request for `/state`
with a valid credential must get the answer any unknown route gets.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API_LUA = (ROOT / "src/bw/lua/bunkerweb/api.lua").read_text(encoding="utf-8")
pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="lua is not installed")

DISPATCH = re.search(r"^function api:do_api_call\(\).*?^end$", API_LUA, re.M | re.S)
assert DISPATCH, "api:do_api_call is gone from api.lua"
ROUTES = re.findall(r'^api\.global\.(GET|POST)\[("[^"\n]+")\] = function', API_LUA, re.M)
assert ROUTES, "no route found in api.lua"

HARNESS = r"""
local HTTP_OK, HTTP_NOT_FOUND, HTTP_INTERNAL_SERVER_ERROR = 200, 404, 500
local match = string.match
local ERR = 1
local logger = { log = function() end }
local internalstore = { get = function() return {} end }
local function encode(resp) return "json:" .. resp.status .. ":" .. resp.msg end
local api = {}
__DISPATCH__
local function stub(label) return function() return 200, { status = "success", msg = label } end end
local global = { GET = {}, POST = {} }
__ROUTES__
local function call(method, uri)
    local self = {
        global = global,
        ctx = { bw = { request_method = method, uri = uri } },
        response = function(_, status, level, message) return status, { status = level, msg = message } end,
    }
    return api.do_api_call(self)
end
__CHECKS__
"""


def _run(checks: str) -> None:
    dispatch = DISPATCH.group(0).replace("function api:do_api_call()", "function api.do_api_call(self)")
    routes = "\n".join(f"global.{method}[{pattern}] = stub({pattern})" for method, pattern in ROUTES)
    script = HARNESS.replace("__DISPATCH__", dispatch).replace("__ROUTES__", routes).replace("__CHECKS__", checks)
    result = subprocess.run(["lua", "-"], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_a_request_for_the_state_export_is_answered_as_an_unknown_route():
    _run("""
for _, method in ipairs({ "GET", "POST" }) do
    local ok, msg, status, body = call(method, "/state")
    assert(ok == false and status == 404 and msg == "error", method .. " /state: " .. tostring(status) .. " " .. tostring(msg))
    assert(body == "json:error:not found", body)
end
""")


def test_the_dispatcher_in_the_harness_still_reaches_a_route_that_exists():
    _run("""
local ok, msg, status = call("GET", "/ping")
assert(ok == true and status == 200 and msg == "^/ping$", tostring(status) .. " " .. tostring(msg))
""")


def test_no_route_is_registered_for_the_state_export_and_the_credential_method_for_it_is_gone():
    assert not [pattern for _, pattern in ROUTES if "state" in pattern], "a /state route is registered"
    assert "credential_verified" not in API_LUA, "its only caller left, so the method did too"
    assert "STATE_SOURCES" not in API_LUA and "STATE_MAX_BYTES" not in API_LUA
