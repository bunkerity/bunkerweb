"""A Local API outage must not deny unknown visitors (BW-33): lookups made while the stream poller is waiting on it.

The flock fake is exclusive, so the real poller holds the real per-URL lock while its own request is in flight, and the
lookups run from inside that request.
"""

import pytest
from _lua_state_helpers import LUA, to_lua  # type: ignore
from test_crowdsec_bouncer_live_coverage_lua import run  # type: ignore
from test_crowdsec_enforcement_state_lua import run as run_state  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

KNOWN = """{new={
    {id=1,scope='Ip',value='192.0.2.8',type='ban',duration='10m'},
    {id=2,scope='Ip',value='192.0.2.9',type='captcha',duration='10m'},
    {id=3,scope='Range',value='198.51.100.0/24',type='ban',duration='10m'}}}"""

SETUP = r"""
local C = package.loaded.ffi.C
local held, opened = {}, nil
C.fopen = function(path)
    local file = io.open(path, 'a+')
    return file and {path = path, close = function() file:close() end}
end
C.fileno = function(handle) opened = handle return 1 end
C.flock = function()
    if held[opened.path] then return -1 end
    held[opened.path] = opened
    return 0
end
C.fclose = function(handle)
    if held[handle.path] == handle then held[handle.path] = nil end
    handle:close()
    return 0
end
local function hold(path) held[path] = {} end
local function release(path) held[path] = nil end

local function look(bouncer)
    local seen = {}
    for name, ip in pairs({unknown = '192.0.2.7', banned = '192.0.2.8', captcha = '192.0.2.9', ranged = '198.51.100.20'}) do
        local ok, remediation = bouncer.allowIp(ip)
        seen[name] = ok and 'allow' or remediation
    end
    return seen
end
-- One successful startup poll: publishes the known decisions and writes the checkpoint.
local function synchronize(bouncer)
    LAPI_BODY = json.encode(KNOWN)
    bouncer.SetupStream()
    TIMERS[#TIMERS].fn(false)
    LAPI_BODY = '[]'
    local info = bouncer.ConnectionInfo()
    assert(info.last_successful_sync and not info.last_sync_error, info.last_sync_error)
end
-- The next poll, against a stopped or hanging Local API; `during` runs while the poller waits for it.
local function outage_poll(during)
    local poll = TIMERS[#TIMERS].fn
    advance(11)
    LAPI_DOWN = true
    BEFORE_RESPONSE = function(uri) if uri:find('decisions/stream', 1, true) then during() end end
    poll(false)
    BEFORE_RESPONSE = nil
end
"""

# A restart keeps the files and loses the shared dicts and the module state.
RESTART = r"""
ngx.shared.crowdsec_cache.data, ngx.shared.crowdsec_metadata.data = {}, {}
package.loaded['crowdsec.lib.crowdsec'] = nil
local restarted = require('crowdsec.lib.crowdsec')
assert(restarted.init(CONF_PATH, 'unit-agent', 'live|', 'fingerprint'))
"""

EXPECTED = {"unknown": "allow", "banned": "ban", "captcha": "captcha", "ranged": "ban"}


def outage(tmp_path, body, mode="stream"):
    return run(tmp_path, body, conf={"MODE": mode}, setup=f"KNOWN={KNOWN}\n{SETUP}")


def test_stream_restarted_during_an_outage_allows_the_unknown_and_keeps_the_known(tmp_path):
    out = outage(
        tmp_path,
        "synchronize(b)\n" + RESTART + """
local during
restarted.SetupStream()
outage_poll(function() during = look(restarted) end)
result({during=during, after=look(restarted)})
""",
    )
    assert out["during"] == EXPECTED
    assert out["after"] == EXPECTED


@pytest.mark.parametrize("read_before", [False, True])
def test_live_service_beside_a_stream_service_on_one_lapi(tmp_path, read_before):
    # The live instance has to read what its stream sibling published while the poller waits: by a first restore of the
    # files, or, when it had read them before, by reading the checkpoint again.
    sibling = tmp_path / "stream.conf"
    sibling.write_text("API_URL=http://lapi:8080\nAPI_KEY=unit-key\nMODE=stream\nBOUNCING_ON_TYPE=all\nFALLBACK_REMEDIATION=ban\n")
    out = outage(
        tmp_path,
        f"""
package.loaded['crowdsec.lib.crowdsec'] = nil
local poller = require('crowdsec.lib.crowdsec')
assert(poller.init({to_lua(str(sibling))}, 'unit-agent', 'live|', 'fingerprint'))
if {to_lua(read_before)} then LAPI_DOWN=true; b.allowIp('192.0.2.200'); LAPI_DOWN=false end
synchronize(poller)
local during
outage_poll(function() during = look(b) end)
result({{during=during}})
""",
        mode="live",
    )
    assert out["during"] == EXPECTED


def test_a_corrupt_checkpoint_still_denies_while_the_poller_waits(tmp_path):
    out = outage(
        tmp_path,
        """
synchronize(b)
local f=assert(io.open('/var/lib/bunkerweb/crowdsec-state-'..partition.hash('live|')..'.json','w')); f:write('broken'); f:close()
"""
        + RESTART
        + """
local during
restarted.SetupStream()
outage_poll(function() during = look(restarted) end)
result({during=during})
""",
    )
    assert set(out["during"].values()) == {"ban"}


def test_a_restore_waits_for_a_publication_and_retries_at_once(tmp_path):
    # Reading several files while a writer publishes them is not safe: deny, then restore on the very next lookup.
    out = outage(
        tmp_path,
        "synchronize(b)\n" + RESTART + """
LAPI_DOWN=true
hold('/var/lib/bunkerweb/crowdsec-sequence.lock')
local during=look(restarted)
release('/var/lib/bunkerweb/crowdsec-sequence.lock')
result({during=during, after=look(restarted)})
""",
    )
    assert set(out["during"].values()) == {"ban"}
    assert out["after"] == EXPECTED


def test_a_request_that_waited_for_the_lock_does_not_restore_again(tmp_path):
    # The publication lock is shared by every Local API: repeating a restore per waiting request would queue them up.
    out = outage(
        tmp_path,
        "synchronize(b)\n" + RESTART + """
LAPI_DOWN=true
local reads, open, sleep = 0, io.open, ngx.sleep
io.open = function(path, mode) if path:find('crowdsec-state-', 1, true) then reads = reads + 1 end return open(path, mode) end
local lock = '/var/lib/bunkerweb/crowdsec-sequence.lock'
hold(lock)
-- While the first request sleeps, the lock is freed and a second request restores.
ngx.sleep = function(t) ngx.sleep = sleep; sleep(t); release(lock); restarted.allowIp('192.0.2.8') end
local _, remediation = restarted.allowIp('192.0.2.8')
result({reads=reads, remediation=remediation})
""",
    )
    assert (out["remediation"], out["reads"]) == ("ban", 1)


# The reader looks just before the save publishes; the save then dies on the binding.
INTERRUPTED = """
new_state().save({ [TARGET] = { x = captcha() } })
if RESTARTED then restart() end
local reader, writer = new_state(), new_state()
local lock = package.loaded["crowdsec.lib.stream_lock"]
local run_lock, rename = lock.run, os.rename
lock.run = function(path, fn)
    lock.run = run_lock
    reader.refresh()
    return run_lock(path, fn)
end
os.rename = function(a, b) if b == binding_path("alias") then return nil end return rename(a, b) end
local saved = writer.save({ [TARGET] = { x = ban() } }) or false
os.rename = rename
"""


@pytest.mark.parametrize("restarted", [False, True])
def test_the_first_lookup_after_an_interrupted_publication_uses_the_files(tmp_path, restarted):
    out = run_state(
        INTERRUPTED + """
local before = reader.get(TARGET)
-- No clock advance. As refresh_enforcement does: read again only when the state says it changed.
if reader.changed() then reader.refresh() end
emit({ saved = saved, before = before, after = reader.get(TARGET), settled = not reader.changed(),
       fresh = new_state().get(TARGET) })
""",
        tmp_path,
        RESTARTED=restarted,
    )
    assert out == {"saved": False, "before": "captcha", "after": "ban", "settled": True, "fresh": "ban"}


def test_a_pending_token_left_by_a_dead_writer_costs_one_restore(tmp_path):
    # After a restart the token stays pending for as long as the Local API is down.
    out = run_state(
        """
new_state().save({ [TARGET] = { x = ban() } })
restart()
local state = new_state()
local first = state.changed()
local refreshed = state.refresh()
NOW = NOW + 60
emit({ first = first, refreshed = refreshed, settled = not state.changed(), remediation = state.get(TARGET) })
""",
        tmp_path,
    )
    assert out == {"first": True, "refreshed": True, "settled": True, "remediation": "ban"}


@pytest.mark.parametrize("failure", ["lock", "token"])
def test_a_save_that_cannot_announce_itself_changes_neither_token_nor_files(tmp_path, failure):
    out = run_state(
        """
local state = new_state()
state.save({ [TARGET] = { x = captcha() } })
local key, dict = "crowdsec_state_revision|" .. h("pfx"), ngx.shared.crowdsec_cache
local token, file = dict:get(key), read_json(state_path("pfx")).seq
local sequence = read_json(SEQUENCE_PATH).seq
if FAILURE == "lock" then LOCK_BUSY = 1000 else SAFE_SET_FAIL = true end
local saved = state.save({ [TARGET] = { x = ban() } }) or false
emit({ saved = saved, token = dict:get(key) == token, file = read_json(state_path("pfx")).seq == file,
       sequence = read_json(SEQUENCE_PATH).seq == sequence })
""",
        tmp_path,
        FAILURE=failure,
    )
    assert out == {"saved": False, "token": True, "file": True, "sequence": True}


def test_a_writer_that_dies_before_any_file_leaves_the_old_records(tmp_path):
    out = run_state(
        """
new_state().save({ [TARGET] = { x = captcha() } })
local reader, writer = new_state(), new_state()
FFI_FAIL_OPEN = true
local saved = writer.save({ [TARGET] = { x = ban() } }) or false
FFI_FAIL_OPEN = false
local changed = reader.changed()
emit({ saved = saved, changed = changed, refreshed = reader.refresh(), remediation = reader.get(TARGET) })
""",
        tmp_path,
    )
    assert out == {"saved": False, "changed": True, "refreshed": True, "remediation": "captcha"}


def test_the_token_is_read_again_inside_the_lock(tmp_path):
    # A save that lands while the reader waits for the lock is covered by the one restore that follows.
    out = run_state(
        """
new_state().save({ [TARGET] = { x = captcha() } })
restart()
local reader, writer = new_state(), new_state()
local lock = package.loaded["crowdsec.lib.stream_lock"]
local run_lock = lock.run
lock.run = function(path, fn)
    lock.run = run_lock
    writer.save({ [TARGET] = { x = ban() } })
    return run_lock(path, fn)
end
local refreshed = reader.refresh()
emit({ refreshed = refreshed, settled = not reader.changed(), remediation = reader.get(TARGET) })
""",
        tmp_path,
    )
    assert out == {"refreshed": True, "settled": True, "remediation": "ban"}
