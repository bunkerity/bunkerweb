"""The random session cookie name and secret live in worker memory, not in shared memory.

``sessions:init()`` recovers (or generates and stores) them once per configuration load; the
per-request constructor must not read ``storage_sessions_*`` from the shared dict again.

Runs under plain Lua with OpenResty stubbed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "src" / "common" / "core" / "sessions" / "sessions.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

HARNESS = """
ngx = { ERR = "ERR", NOTICE = "NOTICE", shared = {} }
STORE, GETS, SETS = {}, {}, {}
VARIABLES = { SESSIONS_SECRET = "random", SESSIONS_NAME = "random" }
local rand_calls = 0

package.loaded["cjson"] = { encode = function() return "{}" end }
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
package.loaded["bunkerweb.plugin"] = {
    initialize = function(self, _, ctx)
        self.ctx = ctx
        self.kind = "http"
        self.is_loading = false
        self.variables = VARIABLES
        self.logger = { log = function() end }
        self.internalstore = {
            get = function(_, key) GETS[key] = (GETS[key] or 0) + 1 return STORE[key] end,
            set = function(_, key, value) SETS[key] = value STORE[key] = value return true end,
        }
    end,
    ret = function(_, ok, msg) return { ret = ok, msg = msg } end,
}
package.loaded["bunkerweb.redisendpoints"] = {}
package.loaded["bunkerweb.rediskeys"] = { cluster_config_error = function() return nil end }
package.loaded["resty.session"] = { init = function(config) CONFIG = config end }
package.loaded["bunkerweb.utils"] = {
    get_variable = function() return "" end,
    parse_duration = function() return 1 end,
    rand = function(len) rand_calls = rand_calls + 1 return string.rep(tostring(rand_calls), len) end,
}
local sessions = dofile("%s")
local function new() return sessions:new({ bw = {} }) end
%s
"""


def run(body: str) -> str:
    result = subprocess.run(["lua", "-e", HARNESS % (MODULE.as_posix(), body)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_request_constructor_does_not_read_random_values_from_shared_memory():
    out = run("""
new():init()
GETS = {}
for _ = 1, 5 do new() end
print((GETS.storage_sessions_SESSIONS_SECRET or 0) + (GETS.storage_sessions_SESSIONS_NAME or 0))
""")
    assert out == "0"


def test_values_stored_by_a_previous_configuration_are_recovered_once_and_exposed_on_randoms():
    out = run("""
STORE.storage_sessions_SESSIONS_SECRET = "old-secret"
STORE.storage_sessions_SESSIONS_NAME = "old-name"
new():init()
local q = new()
print(CONFIG.secret, CONFIG.cookie_name, q.randoms.SESSIONS_SECRET, q.randoms.SESSIONS_NAME,
      GETS.storage_sessions_SESSIONS_SECRET, GETS.storage_sessions_SESSIONS_NAME)
""")
    assert out.split("\t") == ["old-secret", "old-name", "old-secret", "old-name", "1", "1"]


def test_generated_values_are_stored_once_and_survive_a_reload():
    out = run("""
new():init()
local first_secret, first_name = CONFIG.secret, CONFIG.cookie_name
new():init()
local q = new()
print(first_secret, first_name, CONFIG.secret, CONFIG.cookie_name, q.randoms.SESSIONS_SECRET, rand_calls)
""")
    first_secret, first_name, secret, name, request_secret, calls = out.split("\t")
    assert (first_secret, first_name) == ("1" * 16, "2" * 16)
    assert (secret, name, request_secret) == (first_secret, first_name, first_secret)
    assert calls == "2"


def test_an_explicit_setting_replaces_the_random_value_and_leaves_randoms_empty():
    out = run("""
new():init()
VARIABLES.SESSIONS_SECRET, VARIABLES.SESSIONS_NAME = "fixed-secret", "fixed-name"
new():init()
print(CONFIG.secret, CONFIG.cookie_name, next(new().randoms) == nil)
""")
    assert out == "fixed-secret\tfixed-name\ttrue"


def test_apply_keeps_session_defaults_and_never_touches_shared_storage():
    run("""
new():init()
local defaults = CONFIG
STORE, GETS, SETS = {}, {}, {}
for _, phase in ipairs({ "timer", "init_worker" }) do
    ngx.get_phase = function() return phase end
    assert(new():init().ret)
    assert(CONFIG == defaults and rand_calls == 2, "worker reconfigured session defaults")
    assert(not next(GETS) and not next(SETS), "worker touched shared storage")
end
local reload = sessions.hot_apply.reload
assert(reload.SESSIONS_NAME and reload.SESSIONS_SECRET)
assert(reload.SESSIONS_IDLING_TIMEOUT and reload.SESSIONS_ROLLING_TIMEOUT and reload.SESSIONS_ABSOLUTE_TIMEOUT)
assert(not reload.SESSIONS_DOMAIN and not reload.SESSIONS_CHECK_IP and not reload.SESSIONS_CHECK_USER_AGENT)
""")
