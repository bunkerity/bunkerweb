"""`GET /health`: only an affirmative IS_LOADING=yes says "loading".

A control plane that reads `loading` re-pushes the instance as a first install (the scheduler's health job). An instance whose
variables cannot be read is not a first install: it answers its own status, `unreadable`, which every reader of /health counts
as "serving" (or ignores).
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API_LUA = (ROOT / "src/bw/lua/bunkerweb/api.lua").read_text(encoding="utf-8")
pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="lua is not installed")

ROUTE = re.search(r'^api\.global\.GET\["\^/health\$"\] = function\(self\)(.*?)^end$', API_LUA, re.M | re.S)
assert ROUTE, "GET /health is gone from api.lua"

HARNESS = r"""
local HTTP_OK = 200
local NEEDS_CONFIG_PATH = "/var/tmp/bunkerweb_needs_config"
local ERR = 1
local logged = {}
local logger = { log = function(_, _, message) logged[#logged + 1] = message end }
local variable, variable_err = __VARIABLE__, __ERR__
local function get_variable(name) assert(name == "IS_LOADING"); if variable == nil then return nil, variable_err end; return variable, "success" end
local files = __FILES__
local function open(path) if files[path] then return { close = function() end } end; return nil end
local self = { api_token = "configured", response = function(_, status, level, message) return status, { status = level, msg = message } end }
local serial = 0
package.loaded["resty.random"] = { bytes = function()
    serial = serial + 1
    return tostring(serial)
end }
local ngx = { encode_base64 = function(value) return "opaque-" .. value end }
local shared = { internalstore = {
    get = function(self, key) return self[key] end,
    safe_add = function(self, key, value)
        if self[key] then return nil, "exists" end
        self[key] = value
        return true
    end,
} }
local handler = function(self)%(route)s end
local status, body = handler(self)
assert(status == 200, "status " .. tostring(status))
assert(body.status == "success")
__CHECKS__
"""


def _run(variable, err='"can\'t access variables from internalstore : no memory"', files="{}", checks=""):
    script = HARNESS % {"route": ROUTE.group(1)}
    script = script.replace("__VARIABLE__", variable).replace("__ERR__", err).replace("__FILES__", files).replace("__CHECKS__", checks)
    result = subprocess.run(["lua", "-"], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_the_loading_variable_set_to_yes_is_a_first_install():
    _run('"yes"', checks='assert(body.msg == "loading", body.msg)')


def test_waiting_workers_share_one_marker_until_a_new_master_starts():
    _run(
        '"yes"',
        checks="""
        assert(body.boot == "opaque-1", "missing boot marker")
        variable, files[NEEDS_CONFIG_PATH] = "no", true
        self.api_token, self.instance_credential = nil, "enrolled"
        local _, retry = handler(self)
        assert(retry.msg == "needs_config" and retry.boot == body.boot)
        local dict = shared.internalstore
        shared.internalstore = { get = dict.get, safe_add = dict.safe_add }
        local _, restart = handler(self)
        assert(restart.boot and restart.boot ~= body.boot)
        self.instance_credential = nil
        local _, anonymous = handler(self)
        assert(anonymous.msg == "needs_config" and anonymous.boot == nil)
    """,
    )


def test_only_the_shared_winner_is_returned_even_when_storage_is_full():
    _run(
        '"yes"',
        checks="""
        local dict = shared.internalstore
        shared.internalstore = { get = dict.get, safe_add = function() return nil, "no memory" end }
        for i = 1, 40 do
            local code, retry = handler(self)
            assert(code == 200 and retry.msg == "loading" and retry.boot == nil)
        end
        shared.internalstore.safe_add = function(self, key)
            self[key] = "other-worker"
            return nil, "exists"
        end
        local _, raced = handler(self)
        assert(raced.boot == "other-worker")
    """,
    )


def test_an_unreadable_datastore_is_not_a_first_install():
    """The reviewer's case: `loading` here let a control plane overwrite a serving instance with no recovery copy."""
    _run("nil", checks='assert(body.msg == "unreadable", body.msg); assert(#logged == 1, "the failure must still be logged")')


def test_a_readable_store_that_does_not_carry_the_variable_is_not_a_first_install_either():
    _run("nil", err='"not found"', checks='assert(body.msg == "unreadable", body.msg)')


@pytest.mark.parametrize(
    "files,expected",
    [
        ("{}", "ok"),
        ('{ ["/var/tmp/bunkerweb_reloading"] = true }', "reloading"),
        ("{ [NEEDS_CONFIG_PATH] = true }", "needs_config"),
    ],
)
def test_the_other_answers_are_unchanged(files, expected):
    _run('"no"', files=files, checks=f'assert(body.msg == "{expected}", body.msg)')
