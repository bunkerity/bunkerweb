"""Worker startup arms each real bouncer without waiting for request traffic (#4151)."""

import pytest
from _crowdsec_lua_helpers import BASE_LUA, LUA, last_json, run_lua, to_lua
from test_crowdsec_bouncer_stream_coverage_lua import HARNESS, ROOT

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

PLUGIN_HARNESS = r"""
local open = io.open
io.open = function(path, mode)
    return open(FILES[path] or path, mode)
end
local lines = io.lines
io.lines = function(path) return lines(FILES[path] or path) end
local bouncers, setup_calls = {}, {}
package.preload['crowdsec.lib.bouncer'] = function()
    local instance = dofile(ROOT .. '/src/common/core/crowdsec/lib/bouncer.lua')
    bouncers[#bouncers + 1] = instance
    local setup = instance.SetupStream
    instance.SetupStream = function()
        setup_calls[#setup_calls + 1] = instance
        return setup()
    end
    return instance
end
package.loaded['middleclass'] = function(_, parent)
    local klass = {}; klass.__index = klass
    return setmetatable(klass, {__index=parent})
end
package.loaded['bunkerweb.plugin'] = {
    initialize=function(self) self.logger={log=function(_,level,msg) ngx.log(level,msg) end} end,
    ret=function(_,ok,msg) return {ret=ok,msg=msg} end,
}
package.loaded['bunkerweb.utils'] = {
    has_variable=function() return ENABLED end,
    get_variable=function() return MULTISITE end,
    get_multiple_variables=function(names)
        if names[1] == 'USE_CROWDSEC' then return SCOPES end
        return {}
    end,
}
local klass = dofile(ROOT .. '/src/common/core/crowdsec/crowdsec.lua')
local instance = setmetatable({}, klass)
instance:initialize()
assert(instance:init().ret)
assert(type(instance.init_workers) == 'function', 'CrowdSec per-worker init_workers hook missing')
function worker_init() return instance:init_workers() end
function poller_count()
    local count=0
    for _,timer in ipairs(TIMERS) do if timer[1] > 0 then count=count+1 end end
    return count
end
"""


def run(tmp_path, body, *, configs=None, enabled=True, setup=""):
    configs = configs or {"global": {}}
    files = {}
    for scope, options in configs.items():
        # the usage metrics have a timer of their own: these tests count the pollers
        conf = {"API_URL": "https://lapi.example", "API_KEY": "unit-key", "MODE": "stream", "USAGE_METRICS": "false", **options}
        path = tmp_path / f"{scope}.conf"
        path.write_text("".join(f"{key}={value}\n" for key, value in conf.items()))
        files[f"/var/cache/bunkerweb/crowdsec/{'' if scope == 'global' else scope + '/'}crowdsec.conf"] = str(path)
    prelude = (
        f"ROOT={to_lua(str(ROOT))}\nDIR={to_lua(str(tmp_path))}\nIP6={{}}\n"
        f"FILES={to_lua(files)}\nENABLED={to_lua(enabled)}\n"
        f"MULTISITE={to_lua('no' if 'global' in configs else 'yes')}\n"
        f"SCOPES={to_lua({scope: {'USE_CROWDSEC': 'yes'} for scope in configs})}\n"
    )
    return last_json(run_lua(BASE_LUA + prelude + HARNESS + PLUGIN_HARNESS + setup + "\n" + body))


@pytest.mark.parametrize("worker", [0, 1])
def test_each_fresh_worker_polls_before_requests_and_does_not_duplicate_timer(tmp_path, worker):
    out = run(
        tmp_path,
        """
local result=worker_init()
local started=poller_count()
worker_init()
local repeated=poller_count()
-- No request has run: the timer alone must fetch and publish the new ban.
stream({decision(7)})
local timer=table.remove(TIMERS,1); timer[2](false)
local before=#REQUESTS
local allowed,kind=bouncers[1].allowIp('192.0.2.1')
emit({result=result,started=started,repeated=repeated,after=poller_count(),
    allowed=allowed,kind=kind,requests_before=before,requests_after=#REQUESTS})
""",
        setup=f"ngx.worker.id=function() return {worker} end",
    )
    assert out["result"] == {"ret": True, "msg": "1 CrowdSec bouncer stream setup call(s) completed"}
    assert out["started"] == out["repeated"] == out["after"] == 1
    assert (out["allowed"], out["kind"]) == (False, "ban")
    assert out["requests_before"] == out["requests_after"] == 1


@pytest.mark.parametrize("options", [{"MODE": "live"}, {"API_URL": "", "API_KEY": ""}])
def test_live_and_appsec_only_bouncers_schedule_no_poller(tmp_path, options):
    out = run(tmp_path, "emit({result=worker_init(),timers=#TIMERS,requests=#REQUESTS})", configs={"global": options})
    assert out == {"result": {"ret": True, "msg": "1 CrowdSec bouncer stream setup call(s) completed"}, "timers": 0, "requests": 0}


def test_disabled_plugin_does_not_start_poller(tmp_path):
    out = run(tmp_path, "emit({result=worker_init(),timers=#TIMERS,calls=#setup_calls})", enabled=False)
    assert out == {"result": {"ret": True, "msg": "init_workers not needed"}, "timers": 0, "calls": 0}


@pytest.mark.parametrize("distinct", [False, True])
def test_identical_configs_share_one_setup_and_distinct_configs_get_one_each(tmp_path, distinct):
    out = run(
        tmp_path,
        "emit({result=worker_init(),timers=poller_count(),bouncers=#bouncers,calls=#setup_calls})",
        configs={"svc1": {}, "svc2": {"API_URL": "https://other.example"} if distinct else {}},
    )
    count = 2 if distinct else 1
    assert out == {
        "result": {"ret": True, "msg": f"{count} CrowdSec bouncer stream setup call(s) completed"},
        "timers": count,
        "bouncers": count,
        "calls": count,
    }


@pytest.mark.parametrize("failed_call", [1, 2])
def test_setup_failure_reports_error_and_still_starts_other_bouncer(tmp_path, failed_call):
    out = run(
        tmp_path,
        "emit({result=worker_init(),timers=poller_count(),calls=calls,logs=LOGS})",
        configs={"svc1": {}, "svc2": {"API_URL": "https://other.example"}},
        setup=f"""
calls=0
local at=ngx.timer.at
ngx.timer.at=function(...)
    calls=calls+1
    if calls=={failed_call} then return nil,'no memory' end
    return at(...)
end
""",
    )
    error = "Failed to create the timer: no memory"
    assert out["result"] == {"ret": False, "msg": "error while setting up CrowdSec stream poller(s) : " + error}
    assert out["timers"] == 1
    assert out["calls"] == 2
    assert ["ERR", "error while setting up CrowdSec stream poller : " + error] in out["logs"]
