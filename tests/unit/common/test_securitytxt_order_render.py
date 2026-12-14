"""security.txt: fields come out alphabetically and repeatable values keep their configured order.

Runs the real ``securitytxt.lua`` (``init``) and the real ``files/security.txt`` template through the
vendored lua-resty-template under plain ``lua``, with OpenResty stubbed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
PLUGIN_DIR = ROOT / "src" / "common" / "core" / "securitytxt"
TEMPLATE_LIB = ROOT / "src" / "deps" / "src" / "lua-resty-template" / "lib" / "resty" / "template.lua"

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

REPEATABLE = ("contact", "acknowledgements", "canonical", "csaf", "encryption", "hiring", "policy")

INIT_HARNESS = r"""
ngx = { ERR = "ERR", OK = 0, config = { subsystem = "http" }, get_phase = function() return "init" end }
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
STORE = {}
package.loaded["bunkerweb.plugin"] = {
    initialize = function(self)
        self.variables = {}
        self.logger = { log = function() end }
        self.internalstore = { set = function(_, key, value) STORE[key] = value return true end }
    end,
    ret = function(_, ok, msg) return { ret = ok, msg = msg } end,
}
package.loaded["bunkerweb.utils"] = { get_multiple_variables = function() return MULTI_VARS, "success" end }
package.loaded["resty.template"] = { render = function() end }
PLUGIN = dofile("__MODULE__")
"""


def _lua(script: str) -> str:
    assert LUA is not None
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def _render(canonical: str) -> str:
    return _lua(f"""
local template = dofile("{TEMPLATE_LIB}")
io.write(template.process_file("{PLUGIN_DIR}/files/security.txt", {{
    acknowledgements = {{ "https://z.example/thanks", "https://a.example/thanks" }},
    canonical = {canonical},
    contact = {{ "mailto:z@example.com", "mailto:a@example.com" }},
    csaf = {{ "https://z.example/csaf", "https://a.example/csaf" }},
    encryption = {{ "https://z.example/key", "https://a.example/key" }},
    expires = "2030-01-02T03:04:05Z",
    hiring = {{ "https://z.example/jobs", "https://a.example/jobs" }},
    policy = {{ "https://z.example/policy", "https://a.example/policy" }},
    preferred_lang = "fr, en", server_name = "www.example.com", uri = "/.well-known/security.txt"
}}))
""")


@pytest.mark.parametrize("canonical", ['{ "https://z.example/c", "https://a.example/c" }', "{}", "nil"])
def test_template_orders_fields_and_preserves_value_order(canonical):
    canonical_lines = (
        "Canonical: https://z.example/c\nCanonical: https://a.example/c\n"
        if canonical.startswith("{ ")
        else "Canonical: https://www.example.com/.well-known/security.txt\n"
    )
    assert _render(canonical) == (
        "Acknowledgments: https://z.example/thanks\n"
        "Acknowledgments: https://a.example/thanks\n" + canonical_lines + "Contact: mailto:z@example.com\n"
        "Contact: mailto:a@example.com\n"
        "CSAF: https://z.example/csaf\n"
        "CSAF: https://a.example/csaf\n"
        "Encryption: https://z.example/key\n"
        "Encryption: https://a.example/key\n"
        "Expires: 2030-01-02T03:04:05Z\n"
        "Hiring: https://z.example/jobs\n"
        "Hiring: https://a.example/jobs\n"
        "Policy: https://z.example/policy\n"
        "Policy: https://a.example/policy\n"
        "Preferred-Languages: fr, en\n"
    )


def test_init_preserves_numeric_configuration_order_for_repeatable_fields():
    fields = ", ".join(f'"{f.upper()}"' for f in REPEATABLE)
    out = _lua(INIT_HARNESS.replace("__MODULE__", str(PLUGIN_DIR / "securitytxt.lua")) + f"""
MULTI_VARS = {{ global = {{}} }}
for _, field in ipairs({{ {fields} }}) do
    MULTI_VARS.global["SECURITYTXT_" .. field .. "_10"] = "tenth"
    MULTI_VARS.global["SECURITYTXT_" .. field] = "first"
    MULTI_VARS.global["SECURITYTXT_" .. field .. "_2"] = "second"
end
local result = PLUGIN:new({{ bw = {{}} }}):init()
assert(result.ret == true, result.msg)
for field, values in pairs(STORE.plugin_securitytxt_security_policies.global) do
    if type(values) == "table" then print(field .. "\\t" .. table.concat(values, ",")) end
end
""")
    got = dict(line.split("\t", 1) for line in out.splitlines())
    assert got == dict.fromkeys(REPEATABLE, "first,second,tenth")
