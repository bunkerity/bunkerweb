"""`utils.add_ban` must publish a due ban to Redis even when the local shared dict refuses the write (dev 0244c5883, #4306).

Bad behavior bans from a timer that already counted the offences. With `USE_REDIS=yes` a full local dict (`no memory`)
used to abort the ban before it reached Redis, so the other instances never learned it, and the counter that produced it
was kept for the next hit. The write now goes on to Redis, reports the local failure, and says through a third result
whether Redis acknowledged the SET, so the caller can tell "no ban anywhere" from "banned cluster-wide, locally refused".

Harness: `test_ban_lease_lua.LEASE_PREAMBLE` (the real `utils.lua`, a Redis that executes SET), with the ban keys of the
local datastore made refusable.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402
from test_ban_lease_lua import LEASE_PREAMBLE, needs_lua, run_lease  # noqa: E402

# Wrap the datastore the module loads so a test can make the local ban write fail, as a full shared dict does.
PREAMBLE = LEASE_PREAMBLE.replace(
    "local utils = dofile(arg[1])",
    r"""
local real_datastore = package.preload["bunkerweb.datastore"]
package.preload["bunkerweb.datastore"] = function()
    local module = real_datastore()
    local real_new = module.new
    module.new = function(self, dict)
        local store = real_new(self, dict)
        local real_set = store.set_with_retries
        store.set_with_retries = function(s, key, value, ttl)
            if LOCAL_WRITE_FAILS and key:find("^bans_") then return false, "no memory" end
            return real_set(s, key, value, ttl)
        end
        return store
    end
    return module
end
local utils = dofile(arg[1])
""",
)
assert PREAMBLE != LEASE_PREAMBLE


def run(body: str) -> None:
    run_lease(body, preamble=PREAMBLE)


@needs_lua
@pytest.mark.parametrize("ttl", [0, 120])
def test_a_refused_local_write_still_publishes_the_ban_to_redis(ttl):
    run(f"""
internal_store.variables.global.USE_REDIS = "yes"
LOCAL_WRITE_FAILS = true
local ok, msg, published = utils.add_ban("192.0.2.1", "bad behavior", {ttl}, "app.example", "FR", "service", {{ n = 1 }})
assert(ok == false, "the local failure was not reported: " .. tostring(ok))
assert(published == true, "Redis was not asked: " .. tostring(published))
assert(msg:find("no memory", 1, true) and msg:find("published to Redis", 1, true), msg)
assert(main_store["bans_service_app.example_ip_192.0.2.1"] == nil, "the refused local write left a copy")
local sets = 0
for _, call in ipairs(redis_calls) do
    if call[1] == "set" then
        sets = sets + 1
        assert(call[2]:find("bans_service_app.example_ip_192.0.2.1", 1, true), call[2])
    end
end
assert(sets == 1, "expected one Redis SET, got " .. sets)
""")


@needs_lua
def test_a_refused_local_write_without_redis_is_a_plain_failure():
    run(r"""
LOCAL_WRITE_FAILS = true
local ok, msg, published = utils.add_ban("192.0.2.1", "bad behavior", 60)
assert(ok == false and msg:find("no memory", 1, true), tostring(msg))
assert(published == nil, "nothing was published")
assert(#redis_calls == 0, "Redis was reached with USE_REDIS=no")
""")


@needs_lua
def test_a_refused_local_write_and_a_failed_redis_set_publish_nothing():
    run(r"""
internal_store.variables.global.USE_REDIS = "yes"
LOCAL_WRITE_FAILS = true
redis_fail_command = "set"
local ok, msg, published = utils.add_ban("192.0.2.1", "bad behavior", 60)
assert(ok == false and published == false, tostring(ok) .. " " .. tostring(published))
assert(msg:find("no memory", 1, true) and msg:find("redis SET failed", 1, true), msg)
""")


@needs_lua
def test_a_refused_local_write_and_an_unreachable_redis_publish_nothing():
    run(r"""
internal_store.variables.global.USE_REDIS = "yes"
LOCAL_WRITE_FAILS = true
redis_connect_ok = false
local ok, msg, published = utils.add_ban("192.0.2.1", "bad behavior", 60)
assert(ok == false and published == nil, tostring(ok) .. " " .. tostring(published))
assert(msg:find("no memory", 1, true) and msg:find("can't connect to redis server", 1, true), msg)
""")


@needs_lua
def test_an_unreadable_use_redis_setting_keeps_the_local_failure_the_error():
    run(r"""
internal_store.variables.global.USE_REDIS = nil
LOCAL_WRITE_FAILS = true
local ok, msg, published = utils.add_ban("192.0.2.1", "bad behavior", 60)
assert(ok == false and published == nil and #redis_calls == 0, tostring(ok))
assert(msg:find("no memory", 1, true), msg)
""")


@needs_lua
def test_a_successful_write_reports_the_redis_acknowledgement():
    run(r"""
internal_store.variables.global.USE_REDIS = "yes"
local ok, msg, published = utils.add_ban("192.0.2.1", "bad behavior", 60)
assert(ok == true and msg == "success" and published == true, tostring(ok) .. " " .. tostring(msg) .. " " .. tostring(published))
assert(main_store["bans_ip_192.0.2.1"] ~= nil)

internal_store.variables.global.USE_REDIS = "no"
local ok2, _, published2 = utils.add_ban("192.0.2.2", "bad behavior", 60)
assert(ok2 == true and published2 == nil, "no SET was attempted, so there is no publication status")
""")


@needs_lua
def test_a_failed_redis_set_after_a_good_local_write_reports_not_published():
    run(r"""
internal_store.variables.global.USE_REDIS = "yes"
redis_fail_command = "set"
local ok, msg, published = utils.add_ban("192.0.2.1", "bad behavior", 60)
assert(ok == false and published == false and msg:find("redis SET failed", 1, true), tostring(msg))
assert(main_store["bans_ip_192.0.2.1"] ~= nil, "the local ban must stand")
""")


@needs_lua
def test_the_insert_only_write_has_no_publication_status():
    run(r"""
internal_store.variables.global.USE_REDIS = "yes"
local status, _, extra = utils.add_ban("192.0.2.1", "antiddos", 60, nil, "FR", "global", {}, { if_absent = true })
assert(status == "added" and extra == nil, tostring(status) .. " " .. tostring(extra))
""")
