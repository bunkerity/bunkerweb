"""A reload NGINX refused must answer an error, not `reload successful`.

`POST /reload` used to send SIGHUP and return 200 as soon as the *signal* was delivered. NGINX
parses the new configuration in the master **after** the signal: when it refuses, it logs
`[emerg]`, keeps serving the previous cycle, and the signal still reports success. Nothing on
that path ever read the reload's real outcome -- the pre-`nginx -t` was the only thing that
could fail the call, so `DISABLE_CONFIGURATION_TESTING=yes` (which the whole integration suite
sets, `tests/utils/config.yml:15`) removed the last verdict and every refused reload answered
200. Proven in vivo on 2026-08-25, k8s `mtls_requires_client_certificate`:

    10:12:11 [notice] 65#65: signal 1 (SIGHUP) received from 82, reconfiguring
    10:12:11 [emerg]  65#65: duplicate location "/" in .../reverse-proxy.conf:38

with `POST /reload?test=no` answering `reload successful` **200** in that same second. The pod
never left the configuration it booted with and the spec's 200 came from the default server.

`confirm_reload()` is the fix, and this pins its three outcomes. Confirmation requires readiness from the new cycle. A configuration test cannot prove that
init_by_lua accepted it, and worker rotation alone cannot identify the requested reload.

Runs through the `lua` binary with OpenResty stubbed.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "api.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")


def real_function(name: str) -> str:
    """Return the shipped `local function <name>` source, source-exact.

    Splicing the real body in is what keeps this file honest: delete or narrow the verdict in
    api.lua and the extraction fails here rather than the assertions passing on a copy.
    """
    body = re.search(rf"^local function {name}\(.*?^end$", API_LUA.read_text(encoding="utf-8"), re.M | re.S)
    assert body, f"{name}() is gone from {API_LUA}"
    return body.group(0)


HARNESS = """
-- Fake clock: ngx.sleep advances it instead of blocking, so the 2s wait costs nothing here.
local now = 1000
local exiting_after = %s   -- number of exiting() polls before the workers rotate, or -1 = never
local polls = 0
local popen_calls = 0
local popen_output = %s

ngx = {
    NOTICE = 1,
    ERR = 1,
    now = function() return now end,
    update_time = function() end,
    sleep = function(d) now = now + d end,
    worker = {
        exiting = function()
            polls = polls + 1
            return exiting_after >= 0 and polls > exiting_after
        end,
    },
}
local ready = false
shared = { internalstore = { get = function(_, key)
    if key == "misc_ready_current" and exiting_after >= 0 and now > 1000 + 0.05 * exiting_after then return "ok" end
end } }
read_reload_marker = function() return "current" end
logger = { log = function() end }
RELOAD_CONFIRM_TIMEOUT = 2
get_nginx_bin = function() return "nginx" end
get_nginx_conf = function() return "/etc/nginx/nginx.conf" end

local real_popen = io.popen
io.popen = function(command)
    assert(command:find(" -t ", 1, true), "the fallback must be a config test, got: " .. command)
    popen_calls = popen_calls + 1
    return { read = function() return popen_output end, close = function() end }
end
local _ = real_popen

%s

%s

local ok, detail = confirm_reload("current")
print(string.format("%%s|%%d|%%s", tostring(ok), popen_calls, detail))
"""


def run(exiting_after: int, popen_output: str):
    script = HARNESS % (exiting_after, "[==[" + popen_output + "]==]", real_function("test_nginx_conf"), real_function("confirm_reload"))
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    ok, popen_calls, detail = result.stdout.strip().split("|", 2)
    return ok == "true", int(popen_calls), detail


REFUSED = 'nginx: [emerg] duplicate location "/" in /etc/nginx/www.example.com/server-http/reverse-proxy.conf:38\nnginx: configuration file /etc/nginx/nginx.conf test failed\n'
CLEAN = "nginx: the configuration file /etc/nginx/nginx.conf syntax is ok\nnginx: configuration file /etc/nginx/nginx.conf test is successful\n"
NON_ROOT = 'nginx: the configuration file /etc/nginx/nginx.conf syntax is ok\nnginx: [emerg] open() "/var/run/nginx.pid" failed (13: Permission denied)\n'


def test_a_refused_reload_is_reported_as_a_failure():
    """The regression under test: NGINX kept the old cycle, so the call must not answer success."""
    ok, popen_calls, detail = run(-1, REFUSED)
    assert not ok, "a reload NGINX refused must not be reported as successful"
    assert popen_calls == 0, "nginx -t cannot confirm init_by_lua"
    assert "timed out" in detail, detail


def test_new_worker_readiness_confirms_without_a_configuration_test():
    """The common path: workers publish the requested token after initialization."""
    ok, popen_calls, detail = run(1, REFUSED)
    assert ok, f"a reload the master accepted must be reported as successful, got: {detail}"
    assert popen_calls == 0, "confirmation from the worker rotation must not run nginx -t at all"


def test_clean_syntax_without_readiness_times_out():
    ok, popen_calls, detail = run(-1, CLEAN)
    assert not ok, "clean syntax does not prove init_by_lua accepted the reload"
    assert popen_calls == 0
    assert "timed out" in detail


def test_non_root_permission_warnings_do_not_confirm_readiness():
    ok, _, _ = run(-1, NON_ROOT)
    assert not ok


def test_the_shipped_handler_actually_acts_on_the_verdict():
    """The functions above are only worth testing while POST /reload still fails on them."""
    src = API_LUA.read_text(encoding="utf-8")
    # DEV-2b5: the body moved into `reload_locked` when POST /reload was made to TAKE the swap
    # lock instead of polling it (Criticos REQUIRED 1); the handler is now the lock wrapper.
    handler = re.search(r"^local function reload_locked\(test_arg, started, answer_budget\).*?^end$", src, re.M | re.S)
    assert handler, "the POST /reload handler is gone from api.lua"
    body = handler.group(0)
    assert "confirm_reload(token, started, answer_budget, previous)" in body, "POST /reload no longer confirms the reload it signalled"
    assert re.search(r"if not reloaded then.*?HTTP_INTERNAL_SERVER_ERROR", body, re.S), "an unconfirmed reload no longer answers an error"


def test_the_reloading_marker_is_created_before_the_signal():
    """The marker is removed by the NEW cycle's worker init (init-worker-lua.conf), and
    confirm_reload() only returns once those workers are up. Created after the wait, the marker
    outlives its remover and /health answers "reloading" forever -- the api;health red of run
    33106855238. Order in the handler source is the contract: marker, then HUP, then confirm."""
    src = API_LUA.read_text(encoding="utf-8")
    # DEV-2b5: the body moved into `reload_locked` when POST /reload was made to TAKE the swap
    # lock instead of polling it (Criticos REQUIRED 1); the handler is now the lock wrapper.
    handler = re.search(r"^local function reload_locked\(test_arg, started, answer_budget\).*?^end$", src, re.M | re.S)
    assert handler, "the POST /reload handler is gone from api.lua"
    body = handler.group(0)
    marker = body.find('open("/var/tmp/bunkerweb_reloading", "w")')
    hup = body.find('"HUP"')
    confirm = body.find("= confirm_reload(token, started, answer_budget, previous)")
    assert marker != -1 and hup != -1 and confirm != -1, "marker write, HUP signal or confirm_reload missing from the handler"
    assert marker < hup < confirm, "the reloading marker must be written before the HUP signal (its remover is the new cycle's worker init)"


CAP_HARNESS = """
-- Fake clock again; the constants are read from the shipped api.lua so the test follows them.
local now = 1000
ngx = { NOTICE = 1, ERR = 1, now = function() return now end, update_time = function() end, sleep = function(d) now = now + d end }
shared = { internalstore = { get = function() return nil end } }
read_reload_marker = function() return "current" end
RELOAD_CONFIRM_TIMEOUT = %d
RELOAD_ANSWER_BUDGET = %d

%s

local started = %s
local t0 = now
local ok, detail = confirm_reload("current", started)
print(string.format("%%s|%%.1f|%%s", tostring(ok), now - t0, detail))
"""


def _constant(name: str) -> int:
    found = re.search(rf"^local {name} = (\d+)$", API_LUA.read_text(encoding="utf-8"), re.M)
    assert found, f"{name} is gone from {API_LUA}"
    return int(found.group(1))


def waited(elapsed_before_confirm):
    """Seconds confirm_reload spends when the request started `elapsed_before_confirm` s ago (None: no start given)."""
    started = "nil" if elapsed_before_confirm is None else f"now - {elapsed_before_confirm}"
    script = CAP_HARNESS % (
        _constant("RELOAD_CONFIRM_TIMEOUT"),
        _constant("RELOAD_ANSWER_BUDGET"),
        real_function("confirm_reload"),
        started,
    )
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    ok, seconds, detail = result.stdout.strip().split("|", 2)
    assert ok == "false"
    return float(seconds), detail


def test_a_fresh_request_waits_the_full_confirmation_timeout():
    seconds, detail = waited(1)
    assert seconds == _constant("RELOAD_CONFIRM_TIMEOUT"), detail
    assert detail == f"timed out waiting for new workers after {_constant('RELOAD_CONFIRM_TIMEOUT')}s"


def test_a_call_without_a_start_time_waits_the_full_confirmation_timeout():
    assert waited(None)[0] == _constant("RELOAD_CONFIRM_TIMEOUT")


def test_a_request_that_queued_for_the_swap_lock_waits_less_so_its_answer_still_fits_the_budget():
    queued = 12
    seconds, detail = waited(queued)
    assert seconds == _constant("RELOAD_ANSWER_BUDGET") - queued, detail
    assert detail.endswith(f"after {int(seconds)}s")


def test_the_wait_never_overruns_the_answer_budget_even_when_the_request_is_already_late():
    """The 10 s floor that used to override the budget answered after 31 s once 21 s were spent before the HUP."""
    seconds, detail = waited(_constant("RELOAD_ANSWER_BUDGET") + 5)
    assert seconds <= 0.1, detail
    assert detail == "timed out waiting for new workers after 0s"


def test_the_timeout_answer_is_recognised_by_the_control_plane_as_unconfirmed_not_refused():
    """api.lua's wording and reload_outcome's matcher are one contract in two languages."""
    from reload_outcome import is_unconfirmed_reply

    _, detail = waited(1)
    assert is_unconfirmed_reply("reload failed: " + detail)
    assert not is_unconfirmed_reply("config check failed: nginx: [emerg] boom")


# The new workers are ready from the start; the replaced generation 4 reports that it was told to stop after RETIRED
# seconds (nil: never).
RETIRE_HARNESS = """
local now = 1000
local RETIRED = %s
ngx = { now = function() return now end, update_time = function() end, sleep = function(d) now = now + d end }
shared = { internalstore = { get = function(_, key)
    if key == "misc_ready_current" then return "ok" end
    if key == "retired_generation_4" and RETIRED and now >= 1000 + RETIRED then return "ok" end
end } }
read_reload_marker = function() return nil end
logger = { log = function() end }
RELOAD_CONFIRM_TIMEOUT = 2
%s
local ok, detail = confirm_reload("current", nil, nil, "4")
print(tostring(ok) .. "|" .. (now - 1000) .. "|" .. detail)
"""


@pytest.mark.parametrize("retired, low, high", [("0.3", 0.3, 0.4), ("nil", 2.0, 2.1)])
def test_readiness_alone_does_not_confirm_while_the_old_workers_still_accept(retired, low, high):
    script = RETIRE_HARNESS % (retired, real_function("confirm_reload"))
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    ok, spent, _ = result.stdout.strip().split("|", 2)
    # A generation that never reports does not turn a ready reload into a failure: it is confirmed at the deadline.
    assert ok == "true"
    assert low <= float(spent) <= high, spent
