"""Three defects of the 1.7 workflows: one matcher per leaf, a counter that lost hits, a regex NGINX refuses."""

import shutil
import subprocess
from logging import getLogger
from pathlib import Path
from sys import path as sys_path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys_path.insert(0, str(ROOT / "src" / "common" / "core" / "workflows" / "config"))

from compiler import compile_config  # type: ignore  # noqa: E402
from workflow_eval import U, _uri_leaf  # type: ignore  # noqa: E402
from workflow_schema import canonical_json, validate_definition  # type: ignore  # noqa: E402

LUA_DIR = ROOT / "src" / "bw" / "lua"
PLUGIN = ROOT / "src" / "common" / "core" / "workflows"
# Python's re compiles it, PCRE2 does not know \u.
NOT_PCRE = r"^/\u0061dmin"

needs_lua = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")


def _lua(script):
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK", result.stdout


# --------------------------------------------------------------------------- one matcher per group
MATCHERS = r"""
package.loaded["workflows.eval"] = dofile("@PLUGIN@/eval.lua")
local built, plan = 0, nil
local leaf = { op = "group", group_id = "g", kind = "ip" }
local artefact = {
    groups = { g = { ip = { "198.51.100.4" } } },
    services = { app = { "wf" } },
    workflows = { wf = { rules = {
        { id = "a", action = { type = "block" }, condition = leaf },
        { id = "b", action = { type = "block" }, condition = { op = "not", node = leaf } },
        { id = "c", action = { type = "block" }, condition = leaf },
    } } },
}
ngx = { ERR = "ERR", re = { find = function() end } }
package.loaded["cjson"] = { decode = function() return artefact end, null = {} }
package.loaded["middleclass"] = function() return {} end
package.loaded["resty.ipmatcher"] = { new = function() built = built + 1 return { match = function() return true end } end }
package.loaded["bunkerweb.plugin"] = {}
package.loaded["bunkerweb.ratelimit"] = {}
package.loaded["bunkerweb.utils"] = { get_variable = function() return "512" end }
local real_open = io.open
io.open = function() return { read = function() return "{}" end, close = function() end } end
local workflows = dofile("@PLUGIN@/workflows.lua")
io.open = real_open
local instance = {
    logger = { log = function() end },
    internalstore = { set = function(_, _, value) plan = value return true end },
    ret = function(_, ok) return ok end,
}
assert(workflows.init(instance))
assert(built == 1, "one address group named three times built " .. built .. " matchers")
local rules = plan.workflows.wf.rules
assert(rules[1].root.f == rules[3].root.f, "the leaves must share the predicate")
print("OK")
"""


@needs_lua
def test_an_address_group_is_compiled_once():
    _lua(MATCHERS.replace("@PLUGIN@", PLUGIN.as_posix()))


# --------------------------------------------------------------------------- the local counter
COUNTER = r"""
package.path = "@LUA@/?.lua;" .. package.path
package.preload["resty.lrucache"] = function() return { new = function() return {} end } end
local warnings = {}
package.preload["ngx.errlog"] = function() return { raw_log = function(_, message) warnings[#warnings + 1] = message end } end

-- A shared dict: get() lets another worker run before its caller can write back, incr() cannot be interrupted.
local dict = { data = {}, ttls = {}, refusals = 0, forcible = false }
function dict:get(key)
    local value = self.data[key]
    if coroutine.isyieldable() then coroutine.yield() end
    return value
end
function dict:set(key, value, ttl)
    self.data[key], self.ttls[key] = value, ttl
    return true, nil, self.forcible
end
dict.safe_set = dict.set
function dict:incr(key, step, init, ttl)
    if self.refusals > 0 then
        self.refusals = self.refusals - 1
        return nil, "no memory"
    end
    if self.data[key] == nil then
        self.data[key], self.ttls[key] = init + step, ttl
        return init + step, nil, self.forcible
    end
    if type(self.data[key]) ~= "number" then return nil, "not a number" end
    self.data[key] = self.data[key] + step
    return self.data[key], nil, false
end

ngx = {
    ERR = 1, WARN = 2, INFO = 3, config = { subsystem = "http" }, shared = { datastore = dict },
    log = function(_, ...) warnings[#warnings + 1] = table.concat({ ... }) end,
    now = function() return 0 end, time = function() return 0 end,
}
local datastore = require "bunkerweb.datastore"
local ratelimit = require "bunkerweb.ratelimit"
local owner = { datastore = datastore:new(dict) }
local function incr(prefix) return ratelimit.incr_local(owner, prefix, 100000) end
local function key_of(prefix)
    for key in pairs(dict.data) do
        if key:sub(1, #prefix + 1) == prefix .. "_" then return key end
    end
end

-- Eight workers count at once.
local workers, seen = {}, {}
for i = 1, 8 do workers[i] = coroutine.create(function() seen[assert(incr("race"))] = true end) end
local running = true
while running do
    running = false
    for _, worker in ipairs(workers) do
        if coroutine.status(worker) ~= "dead" then
            assert(coroutine.resume(worker))
            running = true
        end
    end
end
for i = 1, 8 do assert(seen[i], "eight hits, none may be lost : count " .. i .. " was never returned") end
assert(dict.ttls[key_of("race")] == 100000, "the counter must expire with its window")

-- A counter stored as a string by a worker that started before the change keeps counting, also if one writes again.
assert(incr("legacy") == 1)
local key = key_of("legacy")
dict.data[key] = "41"
assert(incr("legacy") == 42 and incr("legacy") == 43)
dict.data[key] = "50"
assert(incr("legacy") == 51)

-- A full zone: retried, reported when it stays full, and an eviction is warned about.
dict.refusals = 4
assert(incr("full") == 1)
dict.refusals = 99
local count, err = incr("fuller")
assert(count == nil and err == "no memory", tostring(err))
dict.refusals, dict.forcible = 0, true
local before = #warnings
assert(incr("evicting") == 1)
assert(#warnings > before and warnings[#warnings]:find("shared dict is full", 1, true), "no eviction warning")
print("OK")
"""


@needs_lua
def test_the_local_counter_loses_no_hit():
    _lua(COUNTER.replace("@LUA@", LUA_DIR.as_posix()))


# --------------------------------------------------------------------------- a regex PCRE2 refuses
def _definition(value):
    rule = {"id": "r1", "name": "admin", "condition": {"op": "uri", "match": "regex", "value": value}, "action": {"type": "block"}}
    return {"schema_version": 1, "rules": [rule]}


@pytest.mark.parametrize("value", [NOT_PCRE, r"\N{DOLLAR SIGN}", r"\U00000041"])
def test_a_regex_nginx_cannot_compile_is_refused(value):
    definition, errors = validate_definition(_definition(value), group_index={})
    assert definition is None
    assert [(error["path"], error["code"]) for error in errors] == [("rules[0].condition.value", "regex_invalid")]
    assert "PCRE2" in errors[0]["message"]


@pytest.mark.parametrize("value", [r"^/admin", r"^/(admin|login)/[a-z]+\d{2,}$", "^/é"])
def test_a_regex_both_engines_know_is_accepted(value):
    definition, errors = validate_definition(_definition(value), group_index={})
    assert definition is not None, errors


def test_a_stored_one_does_not_abort_the_configuration_push():
    """It was saved before the check: the compiler must keep shipping the deployment's policy."""
    attached = {"app.example.com": [{"id": "wf", "name": "old", "schema_version": 1, "definition": canonical_json(_definition(NOT_PCRE))}]}
    db = SimpleNamespace(get_service_workflows=lambda: attached, get_resource_groups=lambda: {})
    compiled = compile_config(db, {"MULTISITE": "yes", "SERVER_NAME": "app.example.com"}, getLogger(__name__))
    assert compiled["data"]["workflows"]["wf"]["rules"][0]["condition"]["value"] == NOT_PCRE


def test_the_tester_says_unknown_for_a_stored_one():
    assert _uri_leaf({"op": "uri", "match": "regex", "value": NOT_PCRE}, "/admin") == U
