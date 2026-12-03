"""The default DATASTORE_LRU_SIZE must hold the worker-LRU keys of a large multisite install, and every doc must say so.

With the old ``1k`` default, ~311 services filled the per-worker LRU (about 3 ``plugin_*_lists_<server>`` keys per service
plus ~65 fixed keys): from ~313 services on, ``plugin_<id>``/``plugins_order`` entries were evicted and plugins stopped
running. The default is now ``10k``. This test drives the real ``datastore.lua`` with the default read from the real
``settings.json``, so the setting and the Lua side cannot drift apart again.
"""

import json
import re

import pytest
from _lua_core_helpers import BW_MODULES, LUA, ROOT, run_core  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

MODULE = BW_MODULES / "datastore.lua"
EXPECTED_DEFAULT = "10k"
README_PATHS = (
    sorted((ROOT / "src" / "common").glob("README*.md")) + sorted((ROOT / "docs").glob("features.md")) + sorted((ROOT / "docs").glob("*/features.md"))
)

SETUP = r"""
-- Capacity-bound stand-in for resty.lrucache: records every size it is built with, evicts the oldest key beyond ``size``.
SIZES = {}
package.preload["resty.lrucache"] = function()
    local M = {}
    M.__index = M
    function M.new(size)
        SIZES[#SIZES + 1] = size
        return setmetatable({ size = size, order = {}, vals = {}, flags = {} }, M)
    end
    function M:set(key, value, ttl, flags)
        if self.vals[key] == nil then
            self.order[#self.order + 1] = key
            if #self.order > self.size then self.vals[table.remove(self.order, 1)] = nil end
        end
        self.vals[key], self.flags[key] = value, flags
    end
    function M:get(key) return self.vals[key], nil, self.flags[key] end
    function M:get_keys() local ks = {} for _, k in ipairs(self.order) do if self.vals[k] ~= nil then ks[#ks + 1] = k end end return ks end
    return M
end
VARIABLES_READY = false
package.loaded["bunkerweb.utils"] = {
    get_variable = function(name)
        if name == "DATASTORE_LRU_SIZE" and VARIABLES_READY then return LRU_SETTING end
        return nil, "not found"
    end,
}
local datastore = dofile(MODULE)
local store = datastore:new({})
"""


def settings_default() -> str:
    return json.loads((ROOT / "src" / "common" / "settings.json").read_text())["DATASTORE_LRU_SIZE"]["default"]


def run(body, setting):
    return run_core(MODULE, SETUP + body, LRU_SETTING=setting)


def test_settings_json_default_is_10k():
    assert settings_default() == EXPECTED_DEFAULT


def test_unset_install_gets_a_10k_worker_lru():
    out = run(
        r"""
store:set("variables", "bootstrap", nil, true)
VARIABLES_READY = true
store:get("variables", true)
emit(SIZES)
""",
        settings_default(),
    )
    assert out[-1] == 10000


def test_multisite_of_400_services_keeps_plugin_metadata():
    out = run(
        r"""
for i = 1, 65 do store:set("fixed_" .. i, i, nil, true) end   -- variables, plugins, plugin_<id>, plugins_order, header rules, ...
VARIABLES_READY = true
for i = 1, 400 do
    for _, plugin in ipairs({ "whitelist", "blacklist", "dnsbl" }) do store:set("plugin_" .. plugin .. "_lists_s" .. i, i, nil, true) end
end
local missing = 0
for i = 1, 65 do if store:get("fixed_" .. i, true) == nil then missing = missing + 1 end end
emit({ missing = missing })
""",
        settings_default(),
    )
    assert out == {"missing": 0}


@pytest.mark.parametrize("setting,size", [("2k", 2000), ("5k", 5000), ("1m", 1000000)])
def test_an_explicit_size_keeps_its_value(setting, size):
    out = run('store:set("variables", "b", nil, true) VARIABLES_READY = true store:get("variables", true) emit(SIZES)', setting)
    assert out[-1] == size


def test_an_explicit_size_at_or_below_the_bootstrap_size_never_shrinks_the_cache():
    out = run('store:set("variables", "b", nil, true) VARIABLES_READY = true store:get("variables", true) emit(SIZES)', "500")
    assert out == [1000]


@pytest.mark.parametrize("path", README_PATHS, ids=lambda p: str(p.relative_to(ROOT)))
def test_docs_state_the_default(path):
    rows = [line for line in path.read_text(encoding="utf-8").splitlines() if "`DATASTORE_LRU_SIZE`" in line]
    assert len(rows) == 1, path
    assert re.match(r"\s*\|\s*`DATASTORE_LRU_SIZE`\s*\|\s*`%s`\s*\|" % EXPECTED_DEFAULT, rows[0]), rows[0]
