"""An unchanged custom configs push must not park an entry the instance user cannot write (port of dev ``501926e74``).

On Linux and all-in-one the scheduler and the instance share ``/etc/bunkerweb/configs``, so the archive
the scheduler pushes is a copy of the destination itself. ``pushswap.swap`` used to park every top-level
entry with ``rename(2)``, which needs write permission on a directory being moved to another parent: a
type directory owned ``root:nginx`` with mode 750 made the instance answer 500 ``cannot park <type>``
for a push that carried the very bytes already on disk, and the reload was held back.

Two layers are pinned:

* ``test_lua_pushswap_port34_unchanged.lua`` runs the real ``pushswap.lua`` on real directories: the
  unchanged entry stays in place (same inode and mode), a changed one is swapped, every doubt falls back
  to the old swap, and ``is_local_self_push`` only allows a loopback peer on a shared folder.
* ``api.lua``'s own ``is_local_self_push`` reads the verdict inputs (an error there is a refusal) and hands ``skip_unchanged`` to the
  swap for ``POST /custom_configs`` only. It is spliced out of the shipped file, so a rename or a removal
  fails this module instead of passing on a copy.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "api.lua"
LUA_DIR = ROOT / "src" / "bw" / "lua"
SPEC = Path(__file__).with_name("test_lua_pushswap_port34_unchanged.lua")

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")


def test_pushswap_leaves_an_unchanged_entry_alone():
    result = subprocess.run(["lua", str(SPEC)], cwd=ROOT, capture_output=True, text=True, timeout=300)
    if result.stdout.startswith("skip"):
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    assert "failures=0" in result.stdout, result.stdout


def _api_source() -> str:
    return API_LUA.read_text(encoding="utf-8")


def _verdict_function() -> str:
    body = re.search(r"^local function is_local_self_push\(ctx\).*?^end$", _api_source(), re.M | re.S)
    assert body, f"is_local_self_push() is gone from {API_LUA}"
    return body.group(0)


HARNESS = """
package.path = "{lua_dir}/?.lua;" .. package.path
package.loaded["resty.sha256"] = {{ new = function() return {{}} end }}
package.loaded["resty.string"] = {{ to_hex = function(s) return s end }}
local pushswap = require("bunkerweb.pushswap")
local marker_present = {marker}
local integration = "{integration}"
local peer = {peer}
local read_fails = {read_fails}
ngx = {{ var = {{ realip_remote_addr = peer }} }}
utils = {{ get_integration = function()
    if read_fails then error("boom") end
    return integration
end }}
function file_exists(path) return path == pushswap.SCHEDULER_MARKER and marker_present end
{function}
local ctx = {{ bw = {{ uri = "{uri}" }} }}
local read, verdict = pcall(is_local_self_push, ctx)
print("verdict:", tostring(read and verdict == true))
"""


def _verdict(uri="/custom_configs", integration="Linux", marker=True, peer='"127.0.0.1"', read_fails=False) -> str:
    script = HARNESS.format(
        lua_dir=LUA_DIR.as_posix(),
        marker="true" if marker else "false",
        integration=integration,
        peer=peer,
        read_fails="true" if read_fails else "false",
        function=_verdict_function(),
        uri=uri,
    )
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_the_api_allows_a_loopback_push_of_custom_configs_on_a_shared_folder():
    assert _verdict() == "verdict:\ttrue"
    assert _verdict(integration="Docker") == "verdict:\ttrue"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"uri": "/plugins"},
        {"uri": "/confs"},
        {"integration": "Kubernetes"},
        {"marker": False},
        {"peer": '"10.0.0.2"'},
        {"peer": "nil"},
        {"read_fails": True},
    ],
    ids=["plugins", "confs", "kubernetes", "no-scheduler", "remote-peer", "no-peer", "read-error"],
)
def test_the_api_refuses_the_shortcut_on_any_other_push_or_any_doubt(kwargs):
    assert _verdict(**kwargs) == "verdict:\tfalse"


def test_the_swap_call_site_hands_the_verdict_to_the_swap():
    source = _api_source()
    assert "pcall(is_local_self_push, self.ctx)" in source
    assert "pcall(pushswap.swap, destination, staging, { skip_unchanged = read_verdict and local_push == true })" in source
