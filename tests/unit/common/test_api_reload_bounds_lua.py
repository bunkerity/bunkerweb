"""Two holes in the reload confirmation that the deadline work left open.

1. `GET /reload/generation` answered "ready" for any generation that had EVER published readiness. After a later
   reload superseded it the answer was still "ready", and the worker acknowledged a generation nginx no longer served.
   It now says "ready" only for a generation that both published its own readiness (`serving_ready_<seq>`) and is the one
   the instance as a whole is serving (`serving_generation`, "<seq>\t<token>", claimed by the workers of a generation when
   they start), whichever worker answers.
2. The preflight and the FreeBSD `service` fallback ran unbounded when `timeout` was not installed, or outside the
   deadline. A reload now has a bounded path before the signal on every target, or answers that it was not attempted.

The shipped functions are spliced into a Lua harness (fake clock, fake `io.popen` honouring `timeout -k 1 N`).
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


BUDGET = _constant("RELOAD_ANSWER_BUDGET")

# ── GET /reload/generation ───────────────────────────────────────────────────────────────────────────────────────

ROUTE: re.Match = re.search(r'^api\.global\.GET\["\^/reload/generation\$"\] = function\(self\)(.*?)^end$', SOURCE, re.M | re.S)
assert ROUTE, "GET /reload/generation is gone"


def _ask(token, *, serving, answering=None, ready_keys=()):
    """Ask GET /reload/generation. `serving` is the token of the instance-wide `serving_generation` record (a Lua literal
    or nil; its <seq> is 2), `ready_keys` the tokens whose generation published readiness (seq 2 for the serving one, 1 for
    any other), `answering` the token of the worker that happens to answer (the one init_by_lua captured)."""
    script = f"""
local HTTP_OK, HTTP_BAD_REQUEST = 200, 400
package.loaded["bunkerweb.reload_marker_token"] = {answering or serving}
local serving = {serving}
local dict = {{ serving_generation = serving and ("2\\t" .. serving) or nil }}
{"".join(f'if "{key}" == tostring(serving) then dict["serving_ready_2"] = "ok" else dict["serving_ready_1"] = "ok" end' + chr(10) for key in ready_keys)}
local shared = {{ internalstore = {{ get = function(_, key) return dict[key] end }} }}
ngx = {{ req = {{ get_uri_args = function() return {{ token = {token} }} end }} }}
local self = {{ response = function(_, status, level, message) return status, {{ status = level, msg = message }} end }}
local handler = function(self){ROUTE.group(1)}end
local status, body = handler(self)
print(status .. "|" .. body.msg)
"""
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    status, message = result.stdout.strip().split("|", 1)
    return int(status), message


def test_the_generation_serving_now_is_ready():
    assert _ask('"7:1:1000.5"', serving='"7:1:1000.5"', ready_keys=["7:1:1000.5"]) == (200, "ready")


def test_a_generation_that_was_ready_but_has_been_superseded_is_not_ready():
    """Reload A published readiness, reload B replaced it: asking about A must not read as 'A is serving'."""
    assert _ask('"7:1:1000.5"', serving='"7:2:1010.0"', ready_keys=["7:1:1000.5", "7:2:1010.0"]) == (200, "pending")


def test_a_draining_worker_of_the_old_generation_cannot_vouch_for_its_own_token():
    """The worker answering still belongs to generation A (its captured token), B took over and wrote the shared value."""
    answer = _ask('"7:1:1000.5"', serving='"7:2:1010.0"', answering='"7:1:1000.5"', ready_keys=["7:1:1000.5", "7:2:1010.0"])
    assert answer == (200, "pending")
    assert _ask('"7:2:1010.0"', serving='"7:2:1010.0"', answering='"7:1:1000.5"', ready_keys=["7:2:1010.0"]) == (
        200,
        "ready",
    ), "any worker reports the instance-wide fact"


def test_a_serving_generation_that_has_not_published_readiness_is_pending():
    """Ownership alone is not readiness: the workers of the serving generation may still be inside their init_worker."""
    assert _ask('"7:1:1000.5"', serving='"7:1:1000.5"') == (200, "pending")


def test_nothing_published_yet_is_pending():
    assert _ask('"7:1:1000.5"', serving="nil", ready_keys=["7:1:1000.5"]) == (200, "pending")


def test_an_invalid_token_is_refused():
    assert _ask('"a b"', serving='"a b"')[0] == 400


# ── a bounded path before the signal on every target ─────────────────────────────────────────────────────────────

HARNESS = """
local now = 1000
local durations = { audit = 0.2, nginx_t = 1.0, service = __SERVICE__ }
local ready_after = 3
local hup_at = nil
local marker = nil
local popen_commands = {}

ngx = {
    NOTICE = 1, ERR = 2,
    now = function() return now end,
    update_time = function() end,
    sleep = function(d) now = now + d end,
    worker = { pid = function() return 7 end },
}
local ERR, NOTICE = ngx.ERR, ngx.NOTICE
local logger = { log = function() end }
local shared = { internalstore = { get = function(_, key)
    if key == "misc_ready_" .. tostring(marker) and hup_at and now >= hup_at + ready_after then return "ok" end
end, set = function() return true end, delete = function() end } }
local HTTP_OK, HTTP_INTERNAL_SERVER_ERROR, HTTP_SERVICE_UNAVAILABLE = 200, 500, 503
local VARIABLES_PATH = "/etc/nginx/variables.env"

__CONSTANTS__

local files = {}
local function open(path, mode)
    if path == "/var/tmp/bunkerweb_reloading" then
        if mode == "w" then
            return { write = function(_, v) files[path] = v; marker = v; return true end, close = function() return true end }
        end
        if files[path] == nil then return nil end
        return { read = function() return files[path] end, close = function() end }
    end
    return nil
end
local function remove(path) files[path] = nil; return true end
local function execute(command)
    if command:find("command -v timeout", 1, true) then return __TIMEOUT_RC__ end
    return 0
end
local function kill() __KILL__ end
local function get_master_pid() return 1 end
local get_nginx_bin = function() return "nginx" end
local get_nginx_conf = function() return "/etc/nginx/nginx.conf" end
local swap_lock_seq = 0

local io = { popen = function(command)
    popen_commands[#popen_commands + 1] = command
    local seconds = tonumber(command:match("timeout %-k %d+ (%d+) "))
    local kind = command:find("modsecurity_audit", 1, true) and "audit" or (command:find("service bunkerweb", 1, true) and "service" or "nginx_t")
    local took = durations[kind]
    local out
    if seconds and took > seconds then
        now = now + seconds
        out = "BW-EXIT:124\\n"
    else
        now = now + took
        if kind == "service" then
            hup_at = now
            out = "BW-EXIT:0\\n"
        elseif kind == "audit" then
            out = "ModSecurity audit preflight successful\\nBW-EXIT:0\\n"
        else
            out = "nginx: configuration file /etc/nginx/nginx.conf test is successful\\nBW-EXIT:0\\n"
        end
    end
    return { read = function() return out end, close = function() end }
end }

__EXIT_MARK__
__TIMEOUT_AVAILABLE__
__FUNCTIONS__

local started = now - __QUEUED__
local status, level, message, generation = reload_locked("yes", started)
print(string.format("%s|%s|%.1f|%s|%d|%s|%s", tostring(status), level, now - started, tostring(generation), #popen_commands, table.concat(popen_commands, "  ;;  "), message))
"""


def run_reload(*, timeout_installed=True, kill_refused=False, service=0.5, queued=0) -> dict:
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
    functions = "local function new_swap_token() swap_lock_seq = swap_lock_seq + 1; return '7:' .. swap_lock_seq .. ':' .. now end\n" + functions
    names = ("RELOAD_CONFIRM_TIMEOUT", "RELOAD_ANSWER_BUDGET", "RELOAD_CONFIRM_RESERVE", "PREFLIGHT_KILL_GRACE", "SIGNAL_FALLBACK_LIMIT")
    constants = "\n".join(f"local {name} = {_constant(name)}" for name in names if re.search(rf"^local {name} = \d+$", SOURCE, re.M))
    kill = 'return nil, "Operation not permitted"' if kill_refused else "hup_at = now; return true"
    script = (
        HARNESS.replace("__SERVICE__", str(service))
        .replace("__CONSTANTS__", constants)
        .replace("__TIMEOUT_RC__", "0" if timeout_installed else "1")
        .replace("__KILL__", kill)
        .replace("__EXIT_MARK__", _line(r"^local EXIT_MARK = .*$"))
        .replace("__TIMEOUT_AVAILABLE__", _timeout_state())
        .replace("__FUNCTIONS__", functions)
        .replace("__QUEUED__", str(queued))
    )
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    status, level, elapsed, generation, popens, commands, message = result.stdout.strip().split("|", 6)
    return dict(status=int(status), level=level, elapsed=float(elapsed), generation=generation, popens=int(popens), commands=commands, message=message)


def test_without_timeout_nothing_is_run_unbounded_and_the_answer_says_so():
    answer = run_reload(timeout_installed=False)
    assert (answer["status"], answer["level"]) == (503, "error"), answer
    assert answer["message"].startswith("reload not attempted:") and "timeout" in answer["message"]
    assert answer["popens"] == 0, f"a command ran with no way to bound it: {answer['commands']}"
    assert answer["generation"] == "nil"


def test_with_timeout_every_preflight_command_is_wrapped_in_it():
    answer = run_reload()
    assert answer["status"] == 200, answer
    for command in answer["commands"].split("  ;;  "):
        assert "timeout -k" in command, f"unbounded command: {command}"


def test_the_freebsd_service_fallback_runs_under_the_same_wrapper_and_the_reload_goes_on():
    answer = run_reload(kill_refused=True)
    assert answer["status"] == 200, answer
    service = [c for c in answer["commands"].split("  ;;  ") if "service bunkerweb" in c]
    assert len(service) == 1 and "timeout -k" in service[0], service
    assert answer["elapsed"] <= BUDGET


def test_a_service_fallback_that_hangs_is_killed_inside_the_answer_budget():
    answer = run_reload(kill_refused=True, service=120)
    assert (answer["status"], answer["level"]) == (500, "error"), answer
    assert "service reload did not finish" in answer["message"]
    assert answer["generation"] == "nil"
    assert answer["elapsed"] <= BUDGET, f"answered after {answer['elapsed']}s of a {BUDGET}s budget"


def test_a_service_fallback_with_no_time_left_is_not_started():
    answer = run_reload(kill_refused=True, queued=BUDGET - 12, service=120)
    # The preflight leaves RELOAD_CONFIRM_RESERVE seconds; what remains for the fallback is below one second.
    assert answer["status"] in (500, 503), answer
    assert answer["elapsed"] <= BUDGET + 0.1, answer


def test_a_limit_is_never_run_without_timeout_but_no_limit_still_runs():
    fn = _fn("have_timeout") + "\n" + _fn("run_bounded")
    script = f"""
local PREFLIGHT_KILL_GRACE = 1
local ran = 0
local function execute() return 1 end
local io = {{ popen = function(command) ran = ran + 1; return {{ read = function() return "out\\nBW-EXIT:0\\n" end, close = function() end }} end }}
{_line(r"^local EXIT_MARK = .*$")}
{_timeout_state()}
{fn}
local output = run_bounded("echo hi", 5)
assert(output == nil and ran == 0, "a limit was asked and `timeout` is missing: nothing may run")
local output2 = run_bounded("echo hi", nil)
assert(output2 == "out\\n" and ran == 1, "no limit asked: the upload path still runs")
print("ok")
"""
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr or result.stdout


def test_a_missing_timeout_command_is_looked_for_again_after_a_while():
    """A cached miss used to last until the workers were recycled: installing `timeout` changed nothing."""
    fn = _fn("have_timeout")
    script = f"""
local probes, installed, clock = 0, false, 1000
os.time = function() return clock end
local function execute() probes = probes + 1; return installed and 0 or 1 end
{_timeout_state()}
{fn}
assert(have_timeout() == false and probes == 1)
installed = true
clock = clock + TIMEOUT_MISS_RECHECK - 1
assert(have_timeout() == false and probes == 1, "a miss is cached inside its window")
clock = clock + 1
assert(have_timeout() == true and probes == 2, "the command was installed: the next reload after the window sees it")
clock = clock + 100000
assert(have_timeout() == true and probes == 2, "a hit is cached for good")
print("ok")
"""
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr or result.stdout
