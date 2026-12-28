"""POST /reload answers inside ONE time budget: lock queue, preflight and confirmation share it.

The confirmation used to wait `max(10 s floor, what was left of the 25 s budget)` and the preflight (ModSecurity audit
check, `nginx -t`) had no deadline at all. With 21 s of work before the HUP the answer came after 31 s, past the
callers' 30 s read timeout: a `ReadTimeout` with no verdict, which push-configs answers with a restore.

The shipped functions are spliced into a harness with a fake clock and a fake `io.popen` that honours the
`timeout -k 1 N` wrapper the way coreutils does (a command longer than N is killed at N, exit 124).
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "api.lua"
SOURCE = API_LUA.read_text(encoding="utf-8")

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")


def _fn(name: str) -> str:
    body = re.search(rf"^local function {name}\(.*?^end$", SOURCE, re.M | re.S)
    assert body, f"{name}() is gone from {API_LUA}"
    return body.group(0)


def _line(pattern: str) -> str:
    found = re.search(pattern, SOURCE, re.M)
    assert found, f"{pattern} is gone from {API_LUA}"
    return found.group(0)


def _timeout_state() -> str:
    """The module-level state `have_timeout` reads: the cached answer, its miss expiry and the recheck delay."""
    found = re.search(r"^local timeout_available = nil$.*?^local TIMEOUT_MISS_RECHECK = \d+$", SOURCE, re.M | re.S)
    assert found, "the timeout state is gone from api.lua"
    return found.group(0)


def _constant(name: str) -> int:
    return int(_line(rf"^local {name} = (\d+)$").split("=")[1])


HARNESS = """
local now = 1000
local clock_started = now
local durations = { audit = __AUDIT__, nginx_t = __NGINX_T__ }
local ready_after = __READY_AFTER__   -- seconds after the HUP the new workers publish readiness, or -1 = never
local hup_at = nil
local marker = nil
local log = {}

ngx = {
    NOTICE = 1, ERR = 2,
    now = function() return now end,
    update_time = function() end,
    sleep = function(d) now = now + d end,
    worker = { pid = function() return 7 end },
}
local ERR, NOTICE = ngx.ERR, ngx.NOTICE
local logger = { log = function(_, level, message) log[#log + 1] = message end }
local shared = { internalstore = { get = function(_, key)
    if key == "misc_ready_" .. tostring(marker) and hup_at and ready_after >= 0 and now >= hup_at + ready_after then return "ok" end
end, set = function() return true end, delete = function() end } }
local HTTP_OK, HTTP_INTERNAL_SERVER_ERROR, HTTP_SERVICE_UNAVAILABLE = 200, 500, 503
local VARIABLES_PATH = "/etc/nginx/variables.env"

__CONSTANTS__

local files = {}
local function open(path, mode)
    if path == "/var/tmp/bunkerweb/reloading" then
        if mode == "w" then
            return { write = function(_, v) files[path] = v; marker = v; return true end, close = function() return true end }
        end
        if files[path] == nil then return nil end
        return { read = function() return files[path] end, close = function() end }
    end
    return nil
end
local function remove(path) files[path] = nil; return true end
local function execute() return 0 end
local function kill() hup_at = now; return true end
local function get_master_pid() return 1 end
local get_nginx_bin = function() return "nginx" end
local get_nginx_conf = function() return "/etc/nginx/nginx.conf" end
local swap_lock_seq = 0

local io = { popen = function(command)
    local seconds = tonumber(command:match("timeout %-k %d+ (%d+) "))
    local kind = command:find("modsecurity_audit", 1, true) and "audit" or "nginx_t"
    local took = durations[kind]
    local out
    if seconds and took > seconds then
        now = now + seconds
        out = "BW-EXIT:124\\n"
    else
        now = now + took
        if kind == "audit" then
            out = "ModSecurity audit preflight successful\\nBW-EXIT:0\\n"
        else
            out = "nginx: the configuration file /etc/nginx/nginx.conf syntax is ok\\nnginx: configuration file /etc/nginx/nginx.conf test is successful\\nBW-EXIT:0\\n"
        end
    end
    return { read = function() return out end, close = function() end }
end }

__EXIT_MARK__
__TIMEOUT_AVAILABLE__
__FUNCTIONS__

local started = now - __QUEUED__
local status, level, message, generation = reload_locked("__TEST__", started)
print(string.format("%s|%s|%.1f|%s|%s", tostring(status), level, now - started, tostring(generation), message))
"""


def run_reload(*, audit=0.2, nginx_t=1.0, ready_after=8, queued=0, test="yes"):
    functions = "\n\n".join(
        _fn(name)
        for name in (
            "have_timeout",
            "run_bounded",
            "test_nginx_conf",
            "read_reload_marker",
            "clear_reload_marker",
            "keep_reload_ticket",
            "confirm_reload",
            "check_audit_storage",
            "reload_locked",
        )
    )
    # new_swap_token is shared with the lock code; the harness only needs a unique token.
    functions = "local function new_swap_token() swap_lock_seq = swap_lock_seq + 1; return '7:' .. swap_lock_seq .. ':' .. now end\n" + functions
    constants = "\n".join(
        f"local {name} = {_constant(name)}" for name in ("RELOAD_CONFIRM_TIMEOUT", "RELOAD_ANSWER_BUDGET", "RELOAD_CONFIRM_RESERVE", "PREFLIGHT_KILL_GRACE")
    )
    script = (
        HARNESS.replace("__AUDIT__", str(audit))
        .replace("__NGINX_T__", str(nginx_t))
        .replace("__READY_AFTER__", str(ready_after))
        .replace("__CONSTANTS__", constants)
        .replace("__EXIT_MARK__", _line(r"^local EXIT_MARK = .*$"))
        .replace("__TIMEOUT_AVAILABLE__", _timeout_state())
        .replace("__FUNCTIONS__", functions)
        .replace("__QUEUED__", str(queued))
        .replace("__TEST__", test)
    )
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    status, level, elapsed, generation, message = result.stdout.strip().split("|", 4)
    return int(status), level, float(elapsed), generation, message


BUDGET = _constant("RELOAD_ANSWER_BUDGET")


def test_a_slow_confirmation_after_a_normal_preflight_answers_inside_the_budget():
    status, _, elapsed, generation, message = run_reload(ready_after=-1)
    assert status == 500 and message.startswith("reload failed: timed out waiting for new workers")
    assert elapsed <= BUDGET, f"answered after {elapsed}s of a {BUDGET}s budget"
    assert generation != "nil", "the unconfirmed answer must name its generation"


def test_a_preflight_that_does_not_finish_in_its_share_is_killed_and_nothing_is_reloaded():
    """21 s of nginx -t: the old code answered after 31 s. Now it is killed at the share, before any HUP."""
    status, level, elapsed, generation, message = run_reload(nginx_t=21)
    assert (status, level) == (503, "error"), message
    assert message.startswith("reload not attempted: nginx -t did not finish")
    assert generation == "nil", "no HUP was sent, so there is no generation to ask about"
    assert elapsed <= BUDGET - _constant("RELOAD_CONFIRM_RESERVE") + 1, elapsed


def test_a_slow_audit_preflight_is_bounded_too():
    status, _, elapsed, generation, message = run_reload(audit=40)
    assert status == 503 and message.startswith("reload not attempted: the ModSecurity audit preflight")
    assert generation == "nil" and elapsed <= BUDGET


def test_a_slow_but_finished_preflight_leaves_the_confirmation_what_is_left_of_the_budget():
    """12 s of nginx -t fits its share; the confirmation then waits the rest, never past the budget (the old floor gave 31 s)."""
    status, _, elapsed, _, message = run_reload(nginx_t=12, ready_after=-1)
    assert status == 500 and "timed out waiting" in message
    assert elapsed <= BUDGET + 0.1, f"answered after {elapsed}s of a {BUDGET}s budget"


def test_a_request_that_queued_for_the_lock_gets_a_smaller_share_and_still_answers_inside_the_budget():
    status, _, elapsed, _, message = run_reload(nginx_t=5, queued=12)
    assert status == 503 and "nginx -t did not finish" in message
    assert elapsed <= BUDGET + 0.1


@pytest.mark.parametrize(
    "durations",
    [{"nginx_t": 21}, {"audit": 40}, {"audit": 15, "nginx_t": 1}],
    ids=["nginx_t", "audit", "no_time_left_for_nginx_t"],
)
def test_only_a_refusal_after_a_lock_wait_says_so(durations):
    """`ApiCaller` sends the reload again when the message names the swap lock wait, and not otherwise."""
    status, _, _, _, message = run_reload(**durations)
    assert status == 503 and message.startswith("reload not attempted") and "swap lock wait" not in message, message

    status, _, _, _, message = run_reload(queued=9, **durations)
    assert status == 503 and message.startswith("reload not attempted") and "swap lock wait" in message, message


def test_a_request_with_no_time_left_for_the_preflight_is_refused_before_running_it():
    status, _, elapsed, _, message = run_reload(queued=BUDGET)
    assert status == 503 and "left no time" in message
    assert elapsed == BUDGET


def test_a_confirmed_reload_reports_success_and_its_generation():
    status, level, _, generation, message = run_reload(ready_after=3)
    assert (status, level, message) == (200, "success", "reload successful")
    assert generation != "nil"


def test_the_untested_mode_skips_nginx_t_but_keeps_the_audit_preflight_bounded():
    status, _, _, _, message = run_reload(test="no", nginx_t=999, audit=40)
    assert status == 503 and "ModSecurity audit preflight" in message
    status, _, elapsed, _, _ = run_reload(test="no", nginx_t=999, ready_after=2)
    assert status == 200 and elapsed < 5


def test_a_not_attempted_answer_is_a_deferral_for_the_control_plane_not_a_refusal():
    from reload_outcome import classify_reload_responses, failover_is_deferred

    answer = {"status": "error", "msg": "reload not attempted: nginx -t did not finish inside the 25s budget"}
    # Recorded, so the UI can say the reload was deferred and why; but never as a configuration error.
    assert classify_reload_responses({"bw-1": answer}) == {"bw-1": answer["msg"]}
    assert failover_is_deferred(f"bw-1 - {answer['msg']}")


def test_the_generation_route_reads_the_keys_the_workers_write():
    route = re.search(r'api\.global\.GET\["\^/reload/generation\$"\] = function\(self\)(.*?)^end$', SOURCE, re.M | re.S)
    assert route, "GET /reload/generation is gone"
    body = route.group(1)
    worker_conf = (ROOT / "src/common/confs/init-worker-lua.conf").read_text(encoding="utf-8")
    assert '"serving_generation"' in body and '"serving_generation"' in worker_conf, "ownership: read where the workers claim it"
    assert '"serving_ready_"' in body and "serving_ready_" in worker_conf, "readiness: per generation, as the workers publish it"
    assert "misc_current_generation" not in body + worker_conf, "the shared 'current' value an old callback could overwrite is gone"
    assert "misc_serving" not in body + worker_conf and "misc_ready" not in body, "the route reads nothing the init wipe deletes"
    assert "HTTP_BAD_REQUEST" in body, "an unusable token must be refused, not looked up"
