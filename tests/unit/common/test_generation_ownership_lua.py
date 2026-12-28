"""Which generation `GET /reload/generation` calls ready, across overlapping and failing reloads.

The shipped init_by_lua block, init_worker_by_lua block and route handler run in one Lua process over ONE shared dict,
the way a reload overlaps them: the master of generation N+1 runs its init while the workers of N still serve on the
same dict, then forks workers of its own whose timers fire whenever they fire.

Two facts decide the answer: the instance-wide `serving_generation` record ("<seq>\t<token>") its workers claim when they
start, and that generation's own `serving_ready_<seq>`. <seq> is the counter init-lua.conf advances once per init, and a
claim only moves to a higher one. These tests pin what neither a late old worker, a late old callback nor a failed init may
change; neither key matches the `^misc_` wipe of init-lua.conf.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src/common/confs"
API = (ROOT / "src/bw/lua/bunkerweb/api.lua").read_text(encoding="utf-8")

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="lua is not installed")

ROUTE = re.search(r'^api\.global\.GET\["\^/reload/generation\$"\] = function\(self\)(.*?)^end$', API, re.M | re.S)
assert ROUTE, "GET /reload/generation is gone"

HARNESS = r"""
local INIT_BODY, WORKER_BODY = assert(loadfile([[%(init)s]])), assert(loadfile([[%(worker)s]]))
-- the phase files init checks live in the rendered tree
loadfile = function() return function() end end
local data, marker, fail = {}, nil, nil
local first_timer
local retries, logged = {}, {}
local clock = 0
local dict = {
    get = function(_, key) return data[key] end,
    set = function(_, key, value) data[key] = value; return true end,
    add = function(_, key, value) if data[key] ~= nil then return false, "exists" end; data[key] = value; return true end,
    delete = function(_, key) data[key] = nil end,
    incr = function(_, key, by, init) data[key] = (data[key] or init) + by; return data[key] end,
}
local store = {
    get = function(_, key)
        if key == "plugins_order" then return { init = {}, init_workers = {}, init_worker = {}, timer = {} } end
        if data[key] ~= nil then return data[key] end
        return nil, "not found"
    end,
    set = function(_, key, value)
        if fail == "set:" .. key then return false, "write failed" end
        data[key] = value
        return true
    end,
    delete_all = function(_, pattern)
        for key in pairs(data) do if key:match(pattern) then data[key] = nil end end
        return true
    end,
    flush_lru = function() return true end,
}
package.preload["bunkerweb.helpers"] = function()
    return {
        load_plugin = function() return true, { id = "probe", version = "1.0" } end,
        load_variables = function() return true, { global = { IS_LOADING = "no" } } end,
        order_plugins = function() return true, { init = {} }, {} end,
    }
end
package.preload["bunkerweb.datastore"] = function() return { new = function() return store end, seal = function() return true end } end
package.preload["bunkerweb.logger"] = function() return { new = function() return { log = function(_, level, message) logged[#logged + 1] = tostring(message) end } end } end
package.preload["bunkerweb.utils"] = function() return { get_variable = function() return "no" end } end
package.preload["bunkerweb.cachestore"] = function() return { new = function() return { purge = function() return true end } end } end
package.preload["cjson"] = function() return { encode = function() return "[]" end } end
package.preload["resty.random"] = function() return {} end
package.preload["resty.string"] = function() return {} end
package.preload["ngx.process"] = function() return { type = function() return "master" end } end
package.preload["resty.lock"] = function()
    return { new = function() return { lock = function() return 0 end, unlock = function() return true end } end }
end
local current_token
ngx = {
    config = { subsystem = "http" }, shared = { internalstore = dict }, INFO = 1,
    update_time = function() clock = clock + 0.01 end, now = function() return clock end, ERR = 2, NOTICE = 3, WARN = 4,
    worker = { id = function() return 0 end, pid = function() return 1 end, exiting = function() return false end },
    -- the workers' own 5 s timer is `first_timer`; a retry of the serving claim (a short delay) is queued apart
    timer = { at = function(delay, callback) if delay == 0.5 then retries[#retries + 1] = callback else first_timer = first_timer or callback end; return true end },
    sleep = function() clock = clock + 0.02 end,
    req = { get_uri_args = function() return { token = current_token } end },
}
io.open = function(path)
    if path == "/var/tmp/bunkerweb/reloading" then
        if not marker then return nil, "No such file", 2 end
        return { read = function() return marker end, close = function() end }
    end
    if path == "/var/run/bunkerweb/api-internal.token" then
        return { read = function() return string.rep("a", 64) end, close = function() end }
    end
    if path == "/etc/nginx/variables.env" then return { close = function() end } end
    return nil, "No such file", 2
end
io.lines = function() return function() return nil end end
io.popen = function()
    return { lines = function() local once = false; return function() if not once then once = true; return "/plugin" end end end, close = function() return true end }
end
os.execute = function() return true end
os.remove = function(path) if path == "/var/tmp/bunkerweb/reloading" then marker = nil end; return true end

-- A reload request wrote its token, the master runs init, and the generation's workers fork afterwards.
local seq_of = {}
function init(token, failure)
    marker, fail = token, failure
    local ok, err = pcall(INIT_BODY)
    fail = nil
    seq_of[token or "none"] = package.loaded["bunkerweb.reload_generation_seq"]
    return ok, err
end
-- Starting a worker runs the shipped init_worker block now; the returned callback is its 5 s timer, fired later.
function start(token)
    package.loaded["bunkerweb.reload_marker_token"] = token
    -- the workers of a generation inherit the number its init minted, however late they start
    package.loaded["bunkerweb.reload_generation_seq"] = seq_of[token or "none"]
    first_timer = nil
    WORKER_BODY()
    return first_timer
end
-- Fire the claim retries that are queued now (each may queue the next one); how many fired.
function run_retries()
    local fired, queued = 0, retries
    retries = {}
    for _, callback in ipairs(queued) do callback(false); fired = fired + 1 end
    return fired
end
local shared = { internalstore = dict }
local HTTP_OK, HTTP_BAD_REQUEST = 200, 400
local self = { response = function(_, status, level, message) return status, { status = level, msg = message } end }
local handler = function(self)%(route)s end
function answer(token)
    current_token = token
    local _, body = handler(self)
    return body.msg
end
function serves(token, expected, why)
    assert(answer(token) == expected, why .. ": GET /reload/generation?token=" .. token .. " said " .. answer(token))
end
%(scenario)s
"""


def run(scenario: str) -> None:
    init_source = (CONFS / "init-lua.conf").read_text(encoding="utf-8").split("init_by_lua_block {", 1)[1].split("\n}", 1)[0]
    worker_source = (CONFS / "init-worker-lua.conf").read_text(encoding="utf-8").split("init_worker_by_lua_block {", 1)[1].rsplit("\n}", 1)[0]
    return _run(init_source, worker_source, scenario)


def _run(init_source: str, worker_source: str, scenario: str) -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        init_path, worker_path = Path(tmp, "init.lua"), Path(tmp, "worker.lua")
        init_path.write_text(init_source)
        worker_path.write_text(worker_source)
        script = HARNESS % {"init": init_path, "worker": worker_path, "route": ROUTE.group(1), "scenario": scenario}
        result = subprocess.run(["lua", "-"], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def _serving_and_ready(token="T1"):
    return f'assert(init("{token}")); local t = start("{token}"); t(false); serves("{token}", "ready", "the first generation")\n'


def test_a_healthy_reload_moves_ready_from_the_old_generation_to_the_new_one():
    run(_serving_and_ready("T1") + """
        assert(init("T2")); local t2 = start("T2")
        serves("T2", "pending", "the new workers have not published yet")
        t2(false)
        serves("T2", "ready", "the new generation published")
        serves("T1", "pending", "the old generation no longer serves")
        """)


@pytest.mark.parametrize("order", ["after the newer one published", "before the newer one published"])
def test_a_late_callback_of_an_older_generation_cannot_change_what_is_ready(order):
    """The old generation's timer fires late. Whatever it writes, it must not make T1 ready or keep T2 pending."""
    fire_late_first = order.startswith("before")
    run(f"""
        assert(init("T1")); local t1 = start("T1")
        assert(init("T2")); local t2 = start("T2")
        {"t1(false)" if fire_late_first else "t2(false)"}
        {"serves('T2', 'pending', 'the newer one has not published')" if fire_late_first else "serves('T2', 'ready', 'the newer one published')"}
        {"t2(false)" if fire_late_first else "t1(false)"}
        serves("T2", "ready", "the newest generation is ready once it published, whatever the old callback did")
        serves("T1", "pending", "a late callback must not make the old generation ready again")
        """)


def test_a_failed_init_between_two_healthy_generations_leaves_the_serving_one_ready():
    run(_serving_and_ready("T1") + """
        local ok = init("T2", "set:plugins_order")
        assert(not ok, "the init was meant to fail after the wipe")
        serves("T1", "ready", "T1's workers still serve and nobody will publish again for them")
        serves("T2", "pending", "the generation whose init failed never served")
        assert(init("T3")); local t3 = start("T3"); t3(false)
        serves("T3", "ready", "the next healthy generation takes over")
        serves("T1", "pending", "and the first one is no longer the serving one")
        """)


@pytest.mark.parametrize("failing_key", ["plugins", "variables", "plugins_order", "internal_api_token"])
def test_whatever_the_failed_init_wrote_before_failing_the_serving_generation_survives(failing_key):
    run(_serving_and_ready("T1") + f"""
        assert(not init("T2", "set:{failing_key}"))
        serves("T1", "ready", "T1 serves")
        """)


def test_a_reload_that_passed_init_but_forked_no_workers_does_not_take_over():
    """nginx can still refuse a generation after init_by_lua (a listen error): no worker starts, nothing claims."""
    run(_serving_and_ready("T1") + 'assert(init("T2")); serves("T1", "ready", "T1 keeps serving"); serves("T2", "pending", "T2 never forked")')


def test_the_first_start_with_nothing_before_it():
    run('assert(init("T1")); serves("T1", "pending", "init alone is not readiness"); local t = start("T1"); t(false); serves("T1", "ready", "started")')


def test_a_worker_of_an_older_generation_that_starts_after_the_newer_one_published_cannot_take_serving_back():
    """The reviewer's check (round 16): old token pending, new token ready, and it stays so after the old worker exits."""
    run("""
        assert(init("T1")); assert(init("T2"))
        local t2 = start("T2"); t2(false)
        serves("T2", "ready", "the newer generation published")
        local t1 = start("T1")  -- generation 1's worker only gets to run its first line now
        serves("T2", "ready", "a late worker start must not take the serving place back")
        serves("T1", "pending", "the old token is not the serving one")
        t1(false)  -- and its timer fires: it publishes its own readiness, nothing else
        serves("T2", "ready", "still ready after the old worker finished")
        serves("T1", "pending", "still pending after the old worker finished")
        """)


def test_ownership_and_readiness_survive_the_misc_wipe():
    run(_serving_and_ready("T1") + """
        for _, key in ipairs({ "serving_generation", "serving_ready_1", "reload_generation_seq" }) do
            assert(not key:match("^misc_") and not key:match("^plugin"), key .. " would be wiped by the init")
        end
        assert(init("T2")); serves("T1", "ready", "an init that forked no workers wiped nothing that matters")
        """)


def test_the_generation_number_only_goes_up_whatever_the_token_or_the_failed_inits_in_between():
    run("""
        local seen = {}
        for _, t in ipairs({ "T1", "T2", "T3", "B", "A" }) do
            init(t, t == "T3" and "set:plugins_order" or nil)
            seen[#seen + 1] = seq_of[t]
        end
        for i = 2, #seen do assert(seen[i] > seen[i - 1], "the counter went backwards at " .. i) end
        """)


def test_a_tokenless_generation_claims_and_the_old_tokened_one_stops_being_ready():
    run(_serving_and_ready("T1") + """
        marker = nil; assert(init(nil)); local t = start(nil); t(false)
        serves("T1", "pending", "a later generation without a token still took the serving place")
        """)


def test_a_claim_that_cannot_take_the_lock_leaves_the_serving_record_alone_and_lands_when_the_lock_is_free():
    """Round 17: after the lock timeout the worker used to read and write the record without owning it."""
    run(_serving_and_ready("T1") + """
        assert(init("T2"))
        local record = data["serving_generation"]
        data["serving_claim_lock"] = "1"  -- another claimant holds the lock
        local t2 = start("T2")
        assert(data["serving_generation"] == record, "a claim without the lock changed the serving record: " .. tostring(data["serving_generation"]))
        assert(data["serving_ready_1"] == "ok", "a claim without the lock deleted the serving readiness")
        t2(false)
        serves("T1", "ready", "T1 is still the serving generation while the claim waits")
        serves("T2", "pending", "T2 has not claimed yet, whatever it published")
        assert(#retries == 1, "the worker must retry its claim from a timer, queued: " .. #retries)
        data["serving_claim_lock"] = nil  -- the holder finished (or its TTL ran out)
        assert(run_retries() == 1)
        serves("T2", "ready", "the retry claimed under the lock")
        serves("T1", "pending", "and the older generation stopped being the serving one")
        assert(data["serving_claim_lock"] == nil, "the retry left its lock behind")
        assert(#retries == 0, "a claim that landed queued another retry")
        """)


def test_a_late_retry_cannot_overwrite_a_newer_generation_that_claimed_in_the_meantime():
    run("""
        assert(init("T1")); assert(init("T2"))
        data["serving_claim_lock"] = "1"
        local t1 = start("T1")  -- generation 1's claim is blocked
        data["serving_claim_lock"] = nil
        local t2 = start("T2"); t2(false)
        serves("T2", "ready", "generation 2 claimed and published")
        assert(run_retries() == 1)
        serves("T2", "ready", "the late retry of generation 1 must not take the place back")
        serves("T1", "pending", "generation 1 is not the serving one")
        t1(false)
        serves("T2", "ready", "nor may its late readiness change that")
        assert(#retries == 0, "a retry that found a newer generation queued another")
        """)


def test_the_claim_retries_are_bounded_and_the_giving_up_is_logged_while_the_lock_stays_held():
    run(_serving_and_ready("T1") + """
        assert(init("T2"))
        local record = data["serving_generation"]
        data["serving_claim_lock"] = "1"
        start("T2")
        local rounds = 0
        while #retries > 0 do
            rounds = rounds + 1
            assert(rounds < 100, "the retries never stop")
            run_retries()
            assert(data["serving_generation"] == record, "a retry without the lock changed the record")
        end
        assert(rounds >= 3 and rounds <= 20, "unexpected number of retries: " .. rounds)
        local gave_up = false
        for _, line in ipairs(logged) do if line:find("stayed held through", 1, true) then gave_up = true end end
        assert(gave_up, "giving up was not logged")
        serves("T1", "ready", "the serving generation never changed")
        """)
