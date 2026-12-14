"""``blacklist:initialize()`` must hand the stored, already deduplicated lists to the matcher without copying them.

The download job stores each kind deduplicated (``blacklist:init()``), so a request only copies and
merges when the service has inline ``BLACKLIST_<KIND>`` entries; a kind without any shares the stored
array itself, and the merge is always done on a copy so the shared array is never mutated.

Runs under plain Lua with OpenResty stubbed.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "src" / "common" / "core" / "blacklist" / "blacklist.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

KINDS = ["IP", "RDNS", "ASN", "USER_AGENT", "URI", "IGNORE_IP", "IGNORE_RDNS", "IGNORE_ASN", "IGNORE_USER_AGENT", "IGNORE_URI"]

HARNESS = """
local MODULE = "%s"
local KINDS = %s
ngx = { ERR = "ERR", INFO = "INFO", WARN = "WARN", get_phase = function() return "access" end }
STORE = { plugin_blacklist_rules = {} }
VARIABLES = {}

package.loaded["middleclass"] = function(_, parent)
    local klass = {}
    klass.__index = klass
    klass.new = function(k, ctx)
        local o = setmetatable({}, k)
        o:initialize(ctx)
        return o
    end
    setmetatable(klass, { __index = parent })
    return klass
end
package.loaded["resty.ipmatcher"] = { new = function() return {} end }
package.loaded["bunkerweb.rules"] = { for_server = function() return {} end }
package.loaded["bunkerweb.plugin"] = {
    initialize = function(self, _, ctx)
        self.ctx = ctx
        self.variables = VARIABLES
        self.logger = { log = function() end }
        self.internalstore = { get = function(_, key) return STORE[key], "missing" end }
    end,
    is_needed = function() return true end,
    log_throttled = function() end,
    load_header_rules = function() return {} end,
}
package.loaded["bunkerweb.utils"] = {
    has_variable = function() return true end,
    get_deny_status = function() return 403 end,
    get_rdns = function() return {} end,
    rdns_forward_confirmed = function() return false end,
    regex_match = function() return false end,
    match_header_rules = function() return false end,
    get_variable = function() return nil end,
    get_multiple_variables = function() return {} end,
    deduplicate_list = function(list)
        local seen, out = {}, {}
        for _, item in ipairs(list) do
            if not seen[item] then
                seen[item] = true
                out[#out + 1] = item
            end
        end
        return out
    end,
}
local blacklist = dofile(MODULE)

local function build(stored, inline)
    VARIABLES = {}
    for _, kind in ipairs(KINDS) do
        VARIABLES["BLACKLIST_" .. kind] = (inline or {})[kind] or ""
    end
    local full = {}
    for _, kind in ipairs(KINDS) do full[kind] = {} end
    for kind, list in pairs(stored) do full[kind] = list end
    STORE["plugin_blacklist_lists_www.example.com"] = full
    return blacklist:new({ bw = { server_name = "www.example.com" } }), full
end

local function join(list) return table.concat(list, ",") end
%s
"""


def run(body: str) -> str:
    script = HARNESS % (MODULE.as_posix(), "{" + ",".join(json.dumps(k) for k in KINDS) + "}", body)
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_kinds_without_inline_entries_share_the_stored_array():
    out = run("""
local p1, stored = build({ IP = { "1.1.1.1" }, URI = { "^/a" } })
local p2 = build({ IP = { "1.1.1.1" } })
local same = true
for _, kind in ipairs(KINDS) do same = same and p1.lists[kind] == stored[kind] end
print(tostring(same) .. "|" .. tostring(p1.lists ~= stored))
""")
    assert out == "true|true"


def test_a_kind_with_inline_entries_is_merged_and_deduplicated_on_a_copy():
    out = run("""
local p, stored = build({ IP = { "1.1.1.1", "2.2.2.2" }, URI = { "^/a" } }, { IP = "3.3.3.3 1.1.1.1 3.3.3.3" })
print(join(p.lists.IP) .. "|" .. join(stored.IP) .. "|" .. tostring(p.lists.IP ~= stored.IP) .. "|" .. tostring(p.lists.URI == stored.URI))
""")
    assert out == "1.1.1.1,2.2.2.2,3.3.3.3|1.1.1.1,2.2.2.2|true|true"


def test_a_kind_missing_from_the_stored_table_gets_its_own_empty_array():
    out = run("""
local p = build({})
STORE["plugin_blacklist_lists_www.example.com"] = { IP = { "1.2.3.4" } }
local q1 = blacklist:new({ bw = { server_name = "www.example.com" } })
local q2 = blacklist:new({ bw = { server_name = "www.example.com" } })
q1.lists.URI[1] = "^/x"
print(#q1.lists.URI .. "|" .. #q2.lists.URI .. "|" .. tostring(q1.lists.IP == q2.lists.IP))
""")
    assert out == "1|0|true"
