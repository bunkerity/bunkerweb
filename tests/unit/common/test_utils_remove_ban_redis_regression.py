"""Removing a ban must delete every ban key it collected from Redis, not only from the local datastores.

``utils.remove_ban`` clears the local shared dicts first and then deletes the same keys from Redis, so an unban reaches the
other instances of a cluster. This runs the real ``utils.lua`` with a recording stand-in for the Redis client and pins the
``del`` commands it issues: the global key and every service key of the IP for a global unban, only the service key for a
service-scoped one, nothing for other IPs, and no Redis call at all when Redis is off or unreachable.
"""

import pytest
from _t2_helpers import BW_MODULES, LUA, lua_str, run_script, utils_script

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

FAKE_REDIS = (
    r"""
CALLS, CLOSES = {}, 0
package.loaded["bunkerweb.rediskeys"].ban = function(key, cluster) return "ban:" .. key end
package.loaded["bunkerweb.rediskeys"].badbehavior = dofile("""
    + lua_str(BW_MODULES / "rediskeys.lua")
    + r""").badbehavior
package.loaded["bunkerweb.clusterstore"] = {
    new = function()
        return {
            connect = function() if CONNECT_ERR then return false, CONNECT_ERR end return true end,
            call = function(_, command, key)
                CALLS[#CALLS + 1] = command .. " " .. key
                if DEL_ERR then return nil, DEL_ERR end
                return 1
            end,
            close = function() CLOSES = CLOSES + 1 end,
        }
    end,
}
"""
)


def unban(setup: str, call: str, *, use_redis: str = "yes", subsystem: str = "http") -> dict:
    body = f"""
VARIABLES = {{ global = {{ USE_REDIS = "{use_redis}" }} }}
{FAKE_REDIS}
{setup}
local ok, msg = {call}
table.sort(CALLS)
emit({{ ok = ok, msg = msg, calls = CALLS, closes = CLOSES, left = SHARED.datastore:get_keys(), left_other = SHARED.datastore_stream:get_keys() }})
"""
    return run_script(utils_script(body, subsystem=subsystem))


SEEDED_BANS = """
SHARED.datastore.data["bans_ip_1.2.3.4"] = "global"
SHARED.datastore.data["bans_service_app.example.com_ip_1.2.3.4"] = "service"
SHARED.datastore_stream.data["bans_service_tcp.example.com_ip_1.2.3.4"] = "stream service"
SHARED.datastore.data["bans_ip_5.6.7.8"] = "other ip"
SHARED.datastore.data["bans_service_app.example.com_ip_5.6.7.8"] = "other ip service"
"""


def test_a_global_unban_deletes_the_global_and_every_service_key_of_the_ip_from_redis():
    out = unban(SEEDED_BANS, 'utils.remove_ban("1.2.3.4")')
    assert out["ok"] is True
    assert out["calls"] == [
        "del ban:bans_ip_1.2.3.4",
        "del ban:bans_service_app.example.com_ip_1.2.3.4",
        "del ban:bans_service_tcp.example.com_ip_1.2.3.4",
        "del plugin_bad_behavior_1.2.3.4",
        "del plugin_bad_behavior_app.example.com_1.2.3.4",
        "del plugin_bad_behavior_tcp.example.com_1.2.3.4",
    ]
    assert out["closes"] == 1
    assert out["left"] == ["bans_ip_5.6.7.8", "bans_service_app.example.com_ip_5.6.7.8"]
    assert out["left_other"] == []


def test_a_service_scoped_unban_deletes_only_that_service_key_from_redis():
    out = unban(SEEDED_BANS, 'utils.remove_ban("1.2.3.4", "app.example.com", "service")')
    assert out["ok"] is True
    assert out["calls"] == [
        "del ban:bans_service_app.example.com_ip_1.2.3.4",
        "del plugin_bad_behavior_app.example.com_1.2.3.4",
    ]
    assert "bans_ip_1.2.3.4" in out["left"]


def test_the_stream_subsystem_collects_the_same_keys():
    out = unban(SEEDED_BANS, 'utils.remove_ban("1.2.3.4")', subsystem="stream")
    assert out["calls"] == [
        "del ban:bans_ip_1.2.3.4",
        "del ban:bans_service_app.example.com_ip_1.2.3.4",
        "del ban:bans_service_tcp.example.com_ip_1.2.3.4",
        "del plugin_bad_behavior_1.2.3.4",
        "del plugin_bad_behavior_app.example.com_1.2.3.4",
        "del plugin_bad_behavior_tcp.example.com_1.2.3.4",
    ]


def test_no_redis_call_is_made_when_redis_is_disabled():
    out = unban(SEEDED_BANS, 'utils.remove_ban("1.2.3.4")', use_redis="no")
    assert out["ok"] is True
    assert out["calls"] == []
    assert out["left"] == ["bans_ip_5.6.7.8", "bans_service_app.example.com_ip_5.6.7.8"]


def test_an_unreachable_redis_still_clears_the_local_datastores_but_reports_the_failure():
    out = unban("CONNECT_ERR = 'connection refused'\n" + SEEDED_BANS, 'utils.remove_ban("1.2.3.4")')
    assert out["ok"] is False
    assert "connection refused" in out["msg"]
    assert out["calls"] == []
    # the remote keys wait for a retry under one pending key; the other address is untouched
    assert out["left"] == ["bans_ip_5.6.7.8", "bans_service_app.example.com_ip_5.6.7.8", "pending_unban_1.2.3.4"]
    assert out["left_other"] == []


def test_a_redis_delete_error_is_reported_and_the_other_keys_are_still_attempted():
    out = unban("DEL_ERR = 'READONLY You can not write against a read only replica'\n" + SEEDED_BANS, 'utils.remove_ban("1.2.3.4")')
    assert out["ok"] is False
    assert "READONLY" in out["msg"]
    assert len(out["calls"]) == 6
    assert out["closes"] == 1


def test_a_service_scoped_unban_reports_a_redis_delete_error():
    out = unban("DEL_ERR = 'timeout'\n" + SEEDED_BANS, 'utils.remove_ban("1.2.3.4", "app.example.com", "service")')
    assert out["ok"] is False
    assert "timeout" in out["msg"]


def retry_after_failure(failure: str, recovery: str, call: str = 'utils.remove_ban("1.2.3.4")') -> dict:
    """Two unbans of the same address: Redis fails on the first (``failure``) and is healthy on the second (``recovery``)."""
    body = f"""
VARIABLES = {{ global = {{ USE_REDIS = "yes" }} }}
{FAKE_REDIS}
{SEEDED_BANS}
{failure}
local ok1, msg1 = {call}
CALLS = {{}}
{recovery}
local ok2, msg2 = {call}
table.sort(CALLS)
local second = CALLS
CALLS = {{}}
local ok3, msg3 = {call}
emit({{ ok1 = ok1, ok2 = ok2, msg2 = msg2, second = second, third = CALLS }})
"""
    return run_script(utils_script(body))


ALL_SIX_DELETES = [
    "del ban:bans_ip_1.2.3.4",
    "del ban:bans_service_app.example.com_ip_1.2.3.4",
    "del ban:bans_service_tcp.example.com_ip_1.2.3.4",
    "del plugin_bad_behavior_1.2.3.4",
    "del plugin_bad_behavior_app.example.com_1.2.3.4",
    "del plugin_bad_behavior_tcp.example.com_1.2.3.4",
]


@pytest.mark.parametrize("failure", ["DEL_ERR = 'timeout'", "CONNECT_ERR = 'connection refused'"])
def test_a_retry_after_a_failed_redis_delete_still_deletes_every_remote_key(failure):
    recovery = "DEL_ERR = nil\nCONNECT_ERR = nil"
    out = retry_after_failure(failure, recovery)
    assert out["ok1"] is False
    # The local keys are gone after the first call, the retry must still find every remote key it has to delete.
    assert out["ok2"] is True and out["second"] == ALL_SIX_DELETES
    # Nothing is left pending once Redis acknowledged: a third unban only names the keys a global unban always names.
    assert out["third"] == ["del ban:bans_ip_1.2.3.4", "del plugin_bad_behavior_1.2.3.4"]


def test_a_retry_that_fails_again_keeps_the_remote_keys_pending_and_reports_it():
    out = retry_after_failure("DEL_ERR = 'timeout'", "-- still failing", 'utils.remove_ban("1.2.3.4")')
    assert out["ok1"] is False and out["ok2"] is False
    assert out["second"] == ALL_SIX_DELETES
    assert out["third"] == ALL_SIX_DELETES  # the third call (same failure) still finds them


def run_steps(steps: list[tuple[str, str]], setup: str = "") -> list[dict]:
    """Run ``(Lua before the call, call)`` steps in order against one datastore and record the Redis ``del`` of each."""
    body = f"""
VARIABLES = {{ global = {{ USE_REDIS = "yes" }} }}
{FAKE_REDIS}
{setup}
local results = {{}}
"""
    for before, call in steps:
        body += f"""
CALLS = {{}}
{before}
local ok, msg = {call}
table.sort(CALLS)
results[#results + 1] = {{ ok = ok, calls = CALLS, left = SHARED.datastore:get_keys() }}
"""
    body += "emit(results)\n"
    return run_script(utils_script(body))


TWO_SERVICES = """
SHARED.datastore.data["bans_service_a.example.com_ip_1.2.3.4"] = "a"
SHARED.datastore.data["bans_service_b.example.com_ip_1.2.3.4"] = "b"
"""
A_KEYS = ["del ban:bans_service_a.example.com_ip_1.2.3.4", "del plugin_bad_behavior_a.example.com_1.2.3.4"]
B_KEYS = ["del ban:bans_service_b.example.com_ip_1.2.3.4", "del plugin_bad_behavior_b.example.com_1.2.3.4"]
UNBAN_A = 'utils.remove_ban("1.2.3.4", "a.example.com", "service")'
UNBAN_B = 'utils.remove_ban("1.2.3.4", "b.example.com", "service")'


def test_an_unban_of_another_service_leaves_the_pending_keys_of_a_failed_unban_alone():
    failed, other, retry, again = run_steps(
        [("DEL_ERR = 'timeout'", UNBAN_A), ("DEL_ERR = nil", UNBAN_B), ("", UNBAN_A), ("", UNBAN_A)],
        TWO_SERVICES,
    )
    assert failed["ok"] is False
    # B's unban deletes B's keys only: a ban of A renewed since the failure is not B's to delete
    assert other["ok"] is True and other["calls"] == B_KEYS
    # A is still pending: its retry deletes the keys named by the failed call, nothing is pending afterwards
    assert retry["ok"] is True and retry["calls"] == A_KEYS
    assert again["calls"] == A_KEYS


def test_the_pending_keys_of_a_global_and_a_service_unban_are_kept_apart():
    failed, service, global_retry = run_steps(
        [("DEL_ERR = 'timeout'", 'utils.remove_ban("1.2.3.4")'), ("DEL_ERR = nil", UNBAN_A), ("", 'utils.remove_ban("1.2.3.4")')],
        TWO_SERVICES,
    )
    assert failed["ok"] is False
    assert service["ok"] is True and service["calls"] == A_KEYS
    # the global retry still holds every key of the failed global unban, service B's included
    assert global_retry["ok"] is True
    assert global_retry["calls"] == sorted(["del ban:bans_ip_1.2.3.4", "del plugin_bad_behavior_1.2.3.4"] + A_KEYS + B_KEYS)


def test_an_unban_that_fails_while_a_retry_is_in_flight_keeps_its_keys_pending():
    # Worker 2 fails a global unban of the address, naming a ban created since, while worker 1's retry is deleting.
    interleave = """
local inner_done = false
local real_new = package.loaded["bunkerweb.clusterstore"].new
package.loaded["bunkerweb.clusterstore"].new = function()
    local client = real_new()
    local real_call = client.call
    client.call = function(self, command, key)
        if not inner_done then
            inner_done = true
            local saved_calls = CALLS
            SHARED.datastore.data["bans_service_new.example.com_ip_1.2.3.4"] = "renewed"
            DEL_ERR = "timeout"
            utils.remove_ban("1.2.3.4")
            DEL_ERR = nil
            CALLS = saved_calls
        end
        return real_call(self, command, key)
    end
    return client
end
"""
    failed, retry, last = run_steps(
        [("DEL_ERR = 'timeout'", 'utils.remove_ban("1.2.3.4")'), (interleave, 'utils.remove_ban("1.2.3.4")'), ("", 'utils.remove_ban("1.2.3.4")')],
        SEEDED_BANS,
    )
    assert failed["ok"] is False and retry["ok"] is True
    # the keys worker 2 failed on were not forgotten when worker 1 acknowledged its own
    assert "del ban:bans_service_new.example.com_ip_1.2.3.4" in last["calls"]
    assert "del plugin_bad_behavior_new.example.com_1.2.3.4" in last["calls"]


def pending(step: dict) -> list[str]:
    return [key for key in step["left"] if key.startswith("pending_unban_")]


def test_a_global_unban_also_retries_the_pending_keys_of_a_failed_service_unban():
    failed, global_unban, service_retry = run_steps(
        [("DEL_ERR = 'timeout'", UNBAN_A), ("DEL_ERR = nil", 'utils.remove_ban("1.2.3.4")'), ("", UNBAN_A)],
        TWO_SERVICES,
    )
    assert failed["ok"] is False and pending(failed)
    # the global unban deletes the keys service A's failed unban left, and nothing stays pending afterwards
    assert global_unban["ok"] is True
    assert set(A_KEYS) <= set(global_unban["calls"])
    assert pending(global_unban) == []
    assert service_retry["calls"] == A_KEYS and pending(service_retry) == []


def test_a_global_unban_that_fails_again_keeps_the_service_keys_pending_for_a_service_retry():
    failed, global_failed, service_retry = run_steps(
        [("DEL_ERR = 'timeout'", UNBAN_A), ("DEL_ERR = 'timeout'", 'utils.remove_ban("1.2.3.4")'), ("DEL_ERR = nil", UNBAN_A)],
        TWO_SERVICES,
    )
    assert failed["ok"] is False and global_failed["ok"] is False
    assert service_retry["ok"] is True and service_retry["calls"] == A_KEYS


def test_an_unban_acknowledged_late_does_not_erase_the_pending_record_of_a_newer_failed_unban_of_the_same_key():
    # Unban 2 re-adds service A's ban key, fails, while unban 1 (the retry) is deleting the same key in Redis: unban 1
    # acknowledges the key it read at an older generation, so the record of unban 2 must stay pending.
    interleave = """
local inner_done = false
local real_new = package.loaded["bunkerweb.clusterstore"].new
package.loaded["bunkerweb.clusterstore"].new = function()
    local client = real_new()
    local real_call = client.call
    client.call = function(self, command, key)
        if not inner_done then
            inner_done = true
            local saved_calls = CALLS
            SHARED.datastore.data["bans_service_a.example.com_ip_1.2.3.4"] = "renewed"
            DEL_ERR = "timeout"
            utils.remove_ban("1.2.3.4", "a.example.com", "service")
            DEL_ERR = nil
            CALLS = saved_calls
        end
        return real_call(self, command, key)
    end
    return client
end
"""
    failed, retry, last = run_steps(
        [("DEL_ERR = 'timeout'", UNBAN_A), (interleave, UNBAN_A), ("", UNBAN_A)],
        TWO_SERVICES,
    )
    assert failed["ok"] is False and retry["ok"] is True
    assert pending(retry) != []  # the newer failed unban of the same key is still waiting for its retry
    assert last["ok"] is True and last["calls"] == A_KEYS and pending(last) == []
