"""A worker killed while it held the swap key must not block pushes and reloads for the key's 900 s TTL.

The whole of ``api.lua`` runs in plain Lua with a faked ``ffi`` (who exists), shared dict and shell, so the handlers
under test are the shipped ones.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "api.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

KEY = "api_swap_in_progress"

HARNESS = r"""
local now, hups, args = 1000, 0, {}
local files, data, expires = {}, {}, {}
local alive_pids, errno, kill_errno = {}, 0, 3
local orphan, half = false, false
local function alive(key) if expires[key] and now >= expires[key] then data[key], expires[key] = nil, nil end return data[key] end
local dict = {
    get = function(_, key) return alive(key) end,
    safe_add = function(_, key, value, ttl)
        if alive(key) ~= nil then return false, "exists" end
        data[key], expires[key] = value, ttl and now + ttl
        return true
    end,
    safe_set = function(_, key, value, ttl) data[key], expires[key] = value, ttl and now + ttl return true end,
    set = function(_, key, value) data[key], expires[key] = value, nil return true end,
    delete = function(_, key) data[key], expires[key] = nil, nil end,
}
ngx = {
    ERR = 1, NOTICE = 5, HTTP_OK = 200, HTTP_INTERNAL_SERVER_ERROR = 500, HTTP_BAD_REQUEST = 400, HTTP_NOT_FOUND = 404,
    HTTP_SERVICE_UNAVAILABLE = 503,
    now = function() return now end,
    update_time = function() end,
    sleep = function(d) now = now + d end,
    worker = { pid = function() return 4242 end },
    var = { connection = 7 },
    req = { get_uri_args = function() return args end },
    shared = { internalstore = dict },
}
package.preload["ffi"] = function()
    return { cdef = function() end, errno = function() return errno end, C = { kill = function(pid)
        if alive_pids[pid] then return 0 end
        errno = kill_errno
        return -1
    end } }
end
package.preload["bit"] = function() return {} end
package.preload["cjson"] = function() return { encode = function() return "{}" end, decode = function() return {} end } end
package.preload["middleclass"] = function() return function() return {} end end
package.preload["bunkerweb.logger"] = function() return { new = function() return { log = function() end } end } end
package.preload["bunkerweb.datastore"] = function()
    return { new = function(_, backing)
        return { get = function(_, key) if backing then return backing:get(key) end end,
            delete = function(_, key) if backing then backing:delete(key) end end }
    end }
end
package.preload["bunkerweb.helpers"] = function() return {} end
package.preload["bunkerweb.utils"] = function() return { get_integration = function() return "Docker" end } end
package.preload["ngx.process"] = function() return { get_master_pid = function() return 1 end } end
package.preload["bunkerweb.pushswap"] = function()
    return { RESERVED_PREFIX = ".bw-", RESCUE_MAX_AGE = 1, remove_tree = function() return true end,
        swap = function() return true end, reap_rescues = function() return 0 end }
end
package.preload["resty.signal"] = function()
    return { kill = function()
        hups = hups + 1
        data["misc_ready_" .. files["/var/tmp/bunkerweb/reloading"]] = "ok"
        return true
    end }
end
package.preload["resty.upload"] = function()
    return { new = function() return { set_timeout = function() end, read = function() return "eof" end } end }
end
io.open = function(path, mode)
    if mode == "r" and files[path] == nil then return nil, "No such file" end
    return { read = function() return files[path] end, write = function(_, value) files[path] = value return true end,
        flush = function() end, close = function() return true end }
end
io.popen = function(command)
    local output = "ModSecurity audit preflight successful\n"
    if command:find(" -t ", 1, true) then output = "configuration file x test is successful\n" end
    return { read = function() return output .. "BW-EXIT:0\n" end, close = function() end }
end
os.execute = function(command)
    if command:find("grep -qsE", 1, true) then return orphan and 0 or 1 end
    if command:find("backup_*.unfinished", 1, true) then return half and 1 or 0 end
    if command:find("^test %-e") then return 1 end
    return 0
end
os.remove = function(path) files[path] = nil return true end

local api = dofile([[__API__]])
local self = {
    ctx = { bw = { uri = "/confs" } },
    response = function(_, status, level, message) return status, { status = level, msg = message } end,
}
local function reload()
    local status, body = api.global.POST["^/reload"](self)
    return status, body.msg
end
local function push()
    local status, body = api.global.POST["^/confs$"](self)
    return status, body.msg
end
local function held_by(pid) data["api_swap_in_progress"] = pid .. ":1:900.0" end
-- What was asked, how long it waited and whether it got through.
local function expect(call, want)
    local before = now
    local status, msg = call()
    assert(status == want, "expected " .. want .. ", got " .. status .. " " .. tostring(msg))
    return now - before, msg
end
__CHECKS__
"""


def _run(checks: str) -> None:
    result = subprocess.run(
        ["lua", "-"], input=HARNESS.replace("__API__", str(API_LUA)).replace("__CHECKS__", checks), capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("call", ["reload", "push"])
def test_the_key_of_a_worker_that_no_longer_exists_is_taken_within_a_second(call):
    _run(f'held_by(77) assert(expect({call}, 200) < 1) assert(data["{KEY}"] == nil, "not released")')


@pytest.mark.parametrize("call", ["reload", "push"])
def test_a_holder_that_exists_keeps_the_key(call):
    _run(f'held_by(77) alive_pids[77] = true assert(expect({call}, 503) >= 10) assert(data["{KEY}"] == "77:1:900.0")')


def test_a_pid_taken_by_another_user_reads_as_alive():
    _run("held_by(77) kill_errno = 1 expect(reload, 503)")


def test_the_dead_workers_shell_commands_keep_the_key_until_they_end():
    _run("held_by(77) orphan = true expect(push, 503) orphan = false assert(expect(push, 200) < 1)")


def test_a_reload_the_dead_worker_signalled_keeps_the_key_while_nginx_may_still_read_the_tree():
    _run("""
held_by(77)
files["/var/tmp/bunkerweb/reloading"] = "77:2:995"
expect(push, 503)                                   -- 15 s after the signal: still loading
assert(expect(push, 200) <= 5.2)                    -- as long as the worker would have waited for it (20 s), no more
held_by(78) files["/var/tmp/bunkerweb/reloading"] = "78:1:" .. now
files["/var/tmp/bunkerweb/reloading"] = nil         -- the new workers are ready and removed the marker
assert(expect(push, 200) < 1)
held_by(79) files["/var/tmp/bunkerweb/reloading"] = "5:1:" .. now  -- another worker's reload
assert(expect(push, 200) < 1)
""")


def test_only_one_waiter_frees_a_dead_key():
    """A second waiter that read the dead token must not delete the key taken since."""
    _run(f'held_by(77) data["{KEY}:77:1:900.0"] = true expect(reload, 503) assert(data["{KEY}"] == "77:1:900.0")')


def test_a_tree_left_half_swapped_is_not_loaded_but_can_be_pushed_again():
    _run(f"""
held_by(77) half = true
local _, msg = expect(reload, 503)
assert(msg:find("reload not attempted", 1, true), msg)
assert(hups == 0, "nginx was signalled")
assert(data["{KEY}"] == nil, "the refusal keeps the key")
held_by(78) expect(push, 200)
""")


def _shell_command(needle: str) -> str:
    """The shipped shell command holding `needle`, evaluated by Lua from its own source expression."""
    source = API_LUA.read_text(encoding="utf-8")
    found = [m.group(1) for m in re.finditer(r"execute\(\s*((?:'[^'\n]*'|\"[^\"\n]*\")(?:\s*\.\.\s*(?:'[^'\n]*'|\"[^\"\n]*\"))*)\s*\)", source)]
    expressions = [e for e in found if needle in e]
    assert len(expressions) == 1, f"one command with {needle!r} expected, got {expressions}"
    return subprocess.run(["lua", "-e", f"io.write({expressions[0]})"], capture_output=True, text=True, check=True).stdout


def test_the_half_swapped_command_sees_an_unfinished_backup(tmp_path):
    command = _shell_command("unfinished").replace("/var/tmp/bunkerweb/", f"{tmp_path}/")

    assert subprocess.run(["sh", "-c", command]).returncode == 0
    (tmp_path / "backup_confs.unfinished").mkdir()
    assert subprocess.run(["sh", "-c", command]).returncode != 0


def test_the_search_for_a_dead_workers_commands_finds_one_and_not_itself():
    command = _shell_command("grep -qsE")
    # Itself only: other processes of this host may well be BunkerWeb's.
    own = command.replace("/proc/[0-9]*/cmdline", "/proc/$$/cmdline").split(" || ")[0]
    assert subprocess.run(["sh", "-c", own]).returncode == 1

    orphan = subprocess.Popen(["sh", "-c", "sleep 30; : cp -R /etc/nginx/.bw-staging"])
    try:
        assert subprocess.run(["sh", "-c", command]).returncode == 0
    finally:
        orphan.kill()
        orphan.wait()
