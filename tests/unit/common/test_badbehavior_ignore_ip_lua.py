"""``BAD_BEHAVIOR_IGNORE_IP`` stops the automatic ban of an IP and nothing else.

Users behind one NAT address share a counter, so a few of them could get the whole office banned, and the whitelist, the
only exemption there was, also turns off every other check. The list is read by the timer when the threshold is reached:
requests are still counted, other IPs and services are still banned, and a failed lookup never lifts a ban. This runs the
real ``badbehavior.lua`` with stand-ins for the counter store, the ban store and the network matcher. Refs: #4259.
"""

import pytest
from _t2_helpers import requires_lua, run_plugin_script

pytestmark = requires_lua

IP = "203.0.113.9"
SKIPPED = "skipped badbehavior ban for ignored IP " + IP

HEADER = r"""
VARIABLES = {
    USE_BAD_BEHAVIOR = "yes", BAD_BEHAVIOR_STATUS_CODES = "403", BAD_BEHAVIOR_BAN_SCOPE = "service",
    BAD_BEHAVIOR_BAN_TIME = "3600", BAD_BEHAVIOR_COUNT_TIME = "60", BAD_BEHAVIOR_THRESHOLD = "10",
}
SITES, MATCHER_CALLS, LISTED = {}, {}, { ["203.0.113.9"] = true }
UTILS = {
    get_variable = function(name, _, ctx)
        local site = SITES[ctx.bw.server_name]
        return site and site[name] or VARIABLES[name]
    end,
    is_ip_in_networks = function(ip, networks)
        MATCHER_CALLS[#MATCHER_CALLS + 1] = { ip = ip, networks = networks }
        if MATCHER_ERR then return nil, MATCHER_ERR end
        return LISTED[ip] == true
    end,
}
package.loaded["metrics/metrics"] = { new = function() return { store_ban_evidence = function(_, events) return events end } end }
DS = {}
function offence(ip, server, scope, mode)
    DS["plugin_badbehavior_count_" .. (scope == "service" and server .. "_" or "") .. ip] = 9
    DICT.incr[#DICT.incr + 1] = json.encode({ ip = ip, count_time = 60, ban_time = 3600, threshold = 10, use_redis = false,
        server_name = server, security_mode = mode or "block", country = "FR", status = "403", ban_scope = scope })
end
"""


def timer(scenario: str):
    out = run_plugin_script(
        "badbehavior",
        scenario + r"""
local plugin = PLUGIN:new({ bw = {} })
plugin.datastore.delete = function(_, key) DS[key] = nil return true, "success" end
local r = plugin:timer()
local bans = {}
for i, ban in ipairs(BANS) do bans[i] = ban.ip .. "|" .. ban.service end
emit({ ok = r.ret, bans = bans, counters = DS, calls = MATCHER_CALLS, logs = LOGS })
""",
        header=HEADER,
    )
    assert out["ok"] is True, out
    return out


def logged(out, text):
    return [line for line in out["logs"] if text in line]


def test_an_ignored_ip_reaching_the_threshold_is_counted_but_not_banned():
    out = timer(f'VARIABLES.BAD_BEHAVIOR_IGNORE_IP = " 192.0.2.1  203.0.113.0/24 "\noffence("{IP}", "app.example.com", "service")')
    assert not out["bans"]
    assert out["counters"] == {f"plugin_badbehavior_count_app.example.com_{IP}": 10}
    assert out["calls"] == [{"ip": IP, "networks": ["192.0.2.1", "203.0.113.0/24"]}]
    assert logged(out, SKIPPED + " (10/10) on server app.example.com with scope service")


def test_an_ip_out_of_the_list_is_still_banned():
    out = timer('VARIABLES.BAD_BEHAVIOR_IGNORE_IP = "203.0.113.0/24"\noffence("198.51.100.7", "app.example.com", "service")')
    assert out["bans"] == ["198.51.100.7|app.example.com"]


@pytest.mark.parametrize("value", ["nil", '""', '"  "'])
def test_without_a_list_the_ip_is_banned_and_nothing_is_matched(value):
    out = timer(f'VARIABLES.BAD_BEHAVIOR_IGNORE_IP = {value}\noffence("{IP}", "app.example.com", "service")')
    assert out["bans"] == [f"{IP}|app.example.com"]
    assert not out["calls"]


def test_a_service_list_only_protects_that_service():
    out = timer(
        'SITES["app.example.com"] = { BAD_BEHAVIOR_IGNORE_IP = "203.0.113.0/24" }\n'
        f'offence("{IP}", "app.example.com", "service")\noffence("{IP}", "api.example.com", "service")'
    )
    assert out["bans"] == [f"{IP}|api.example.com"]


def test_a_global_ban_is_skipped_when_only_the_ignoring_service_reached_the_threshold():
    out = timer(f'SITES["app.example.com"] = {{ BAD_BEHAVIOR_IGNORE_IP = "203.0.113.0/24" }}\noffence("{IP}", "app.example.com", "global")')
    assert not out["bans"]


def test_another_service_can_still_place_a_global_ban():
    out = timer(
        'SITES["app.example.com"] = { BAD_BEHAVIOR_IGNORE_IP = "203.0.113.0/24" }\n'
        f'offence("{IP}", "app.example.com", "global")\noffence("{IP}", "api.example.com", "global")'
    )
    assert out["bans"] == [f"{IP}|api.example.com"]


def test_a_failed_lookup_does_not_lift_the_ban():
    out = timer(f'MATCHER_ERR = "bad network"\nVARIABLES.BAD_BEHAVIOR_IGNORE_IP = "203.0.113.0/24"\noffence("{IP}", "app.example.com", "service")')
    assert out["bans"] == [f"{IP}|app.example.com"]
    assert logged(out, f"can't check BAD_BEHAVIOR_IGNORE_IP for IP {IP} : bad network")


def test_detect_mode_does_not_report_a_ban_for_an_ignored_ip():
    out = timer(f'VARIABLES.BAD_BEHAVIOR_IGNORE_IP = "203.0.113.0/24"\noffence("{IP}", "app.example.com", "service", "detect")')
    assert not out["bans"]
    assert logged(out, SKIPPED)
    assert not logged(out, "detected IP")


def test_the_log_phase_still_queues_the_offence_of_an_ignored_ip():
    out = run_plugin_script(
        "badbehavior",
        f"""
VARIABLES.BAD_BEHAVIOR_IGNORE_IP = "203.0.113.0/24"
local r = PLUGIN:new({{ bw = {{ remote_addr = "{IP}", server_name = "app.example.com" }} }}):log()
emit({{ msg = r.msg, queued = #RPUSHES, calls = #MATCHER_CALLS }})
""",
        header=HEADER,
    )
    assert out == {"msg": "success", "queued": 1, "calls": 0}
