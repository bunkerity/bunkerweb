"""``securitytxt:access()`` claims a request only where securitytxt.conf renders the location (port of dev ``d8d320dfc``).

``access()`` answered ``OK`` for ``/security.txt`` and the configured URI whatever the service's settings, which ends the
access phase for every later plugin. A service that serves no security.txt (``USE_SECURITYTXT=no`` or no contact) has
no location for it in nginx, so the request must go on to the later access plugins.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "src" / "common" / "core" / "securitytxt" / "securitytxt.lua"

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

HARNESS = r"""
ngx = { ERR = "ERR", OK = 0, config = { subsystem = "http" }, get_phase = function() return "access" end }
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
package.loaded["bunkerweb.plugin"] = {
    initialize = function(self, _, ctx)
        self.ctx = ctx
        self.variables = VARIABLES
        self.logger = { log = function() end }
        self.internalstore = { get = function() return nil, "not found" end }
    end,
    ret = function(_, ok, msg, status) return { ret = ok, msg = msg, status = status } end,
}
package.loaded["bunkerweb.utils"] = { get_multiple_variables = function() return {}, "success" end }
package.loaded["resty.template"] = { render = function() end }
local plugin = dofile("__MODULE__")
local r = plugin:new({ bw = { uri = URI, server_name = "app.example.com" } }):access()
print("MSG=" .. tostring(r.msg))
print("STATUS=" .. tostring(r.status))
"""


def access(uri: str, use: str, contact: str) -> dict:
    script = (
        f'URI = "{uri}"\nVARIABLES = {{ USE_SECURITYTXT = "{use}", SECURITYTXT_CONTACT = "{contact}", SECURITYTXT_URI = "/.well-known/security.txt" }}\n'
        + HARNESS.replace("__MODULE__", str(MODULE))
    )
    res = subprocess.run([LUA, "-e", script], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return dict(line.split("=", 1) for line in res.stdout.splitlines())


@pytest.mark.parametrize("uri", ["/.well-known/security.txt", "/security.txt"])
@pytest.mark.parametrize("use,contact,claimed", [("no", "mailto:a@b.c", False), ("yes", "", False), ("yes", "mailto:a@b.c", True)])
def test_access_claims_only_locations_rendered_for_this_service(uri, use, contact, claimed):
    out = access(uri, use, contact)
    assert out["STATUS"] == ("0" if claimed else "nil"), out


def test_other_paths_are_left_to_the_next_plugin():
    assert access("/other", "yes", "mailto:a@b.c")["STATUS"] == "nil"
