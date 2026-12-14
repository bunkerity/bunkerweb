"""``helpers.require_plugin`` caches successful lookups and ``helpers.call_plugin`` builds no table on success.

Runs the real ``helpers.lua`` under plain Lua with OpenResty and the sibling modules stubbed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "helpers.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

HARNESS = """
ngx = { config = { subsystem = "http" }, var = {}, req = {}, shared = {}, now = os.time, update_time = function() end }
package.loaded["resty.core.base"] = { get_request = function() end }
package.loaded["bunkerweb.ctx"] = {}
package.loaded["cjson"] = {
    decode = function() end,
    encode = function(list) return '["' .. table.concat(list, '","') .. '"]' end,
}
package.loaded["bunkerweb.ipaddr"] = { key = function(ip) return ip end }
package.loaded["bunkerweb.utils"] = {}
local helpers = dofile("%s")
%s
"""


def run(body: str) -> str:
    result = subprocess.run(["lua", "-e", HARNESS % (MODULE.as_posix(), body)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_require_success_is_cached_with_identical_returns():
    out = run("""
local module = { new = function() end }
package.preload["sample/sample"] = function() return module end
local real_require, calls = require, 0
require = function(name)
    calls = calls + 1
    return real_require(name)
end
local first, first_msg = helpers.require_plugin("sample")
local second, second_msg = helpers.require_plugin("sample")
assert(first == module and second == first and first_msg == second_msg)
print(calls, second_msg)
""")
    assert out == "1\trequire() call successful for plugin sample"


@pytest.mark.parametrize(
    ("mode", "expected", "message"),
    [
        ("missing", "nil", "plugin sample doesn't have LUA code"),
        ("broken", "false", "require error for plugin sample : broken module"),
        ("no_new", "false", "missing new() method for plugin sample"),
    ],
)
def test_require_failures_are_retried_and_can_recover(mode, expected, message):
    out = run(f"""
local mode, calls, module = "{mode}", 0, {{}}
require = function(name)
    calls = calls + 1
    if mode == "missing" then error("module 'sample/sample' not found", 0) end
    if mode == "broken" then error("broken module", 0) end
    return module
end
local first, first_msg = helpers.require_plugin("sample")
local second, second_msg = helpers.require_plugin("sample")
assert(first == second and first_msg == second_msg and calls == 2)
mode = "valid"
module.new = function() end
local recovered, recovered_msg = helpers.require_plugin("sample")
assert(recovered == module and recovered_msg == "require() call successful for plugin sample")
helpers.require_plugin("sample")
print(tostring(second), second_msg, calls)
""")
    assert out == f"{expected}\t{message}\t3"


@pytest.mark.parametrize(
    ("result", "message"),
    [
        ("{}", '["ret","msg"]'),
        ("{ ret = true }", '["msg"]'),
        ('{ msg = "ok" }', '["ret"]'),
    ],
)
def test_call_plugin_reports_exactly_the_missing_values(result, message):
    out = run(f"""
local plugin = {{ get_id = function() return "sample" end, access = function() return {result} end }}
local ok, err = helpers.call_plugin(plugin, "access")
print(tostring(ok), err)
""")
    assert out == f"false\tmissing required return value(s) : {message}"


def test_call_plugin_success_executes_no_table_constructor():
    out = run("""
local result = { ret = true, msg = "ok" }
local plugin = { access = function() return result end }
local executed = {}
debug.sethook(function(_, line)
    if debug.getinfo(2, "f").func == helpers.call_plugin then executed[line] = true end
end, "l")
local ok, returned = helpers.call_plugin(plugin, "access")
debug.sethook()
assert(ok and returned == result)
local lines = {}
for line in pairs(executed) do lines[#lines + 1] = line end
print(table.concat(lines, ","))
""")
    lines = [int(n) for n in out.split(",")]
    source = MODULE.read_text(encoding="utf-8").splitlines()
    # The line hook covers the real dispatch body, excluding constructors in the plugin and harness.
    assert not [source[n - 1] for n in lines if "{" in source[n - 1]]
