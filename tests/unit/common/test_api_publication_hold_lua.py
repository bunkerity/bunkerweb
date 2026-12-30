"""A reload that lands between a publication's first upload and its own reload is refused as busy.

A full push uploads several archives and then asks for a reload. A reload from anyone else in that gap made NGINX load
half a publication. The publisher names itself with `?publication=<token>`; the instance holds that name from the upload
until the publication's own reload has answered, or `POST /publication/release`, or a TTL. The whole shipped `api.lua`
is loaded, with OpenResty, the filesystem and the swap stubbed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from reload_outcome import classify_reload_responses, is_not_attempted_reply, is_unconfirmed_reply  # type: ignore

ROOT = Path(__file__).resolve().parents[3]
API_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "api.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

HARNESS = r"""
local now, hups, args = 1000, 0, {}
local config_ok = true
local files, data, expires = {}, {}, {}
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
local logged = {}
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
package.preload["bit"] = function() return {} end
package.preload["cjson"] = function() return { encode = function() return "{}" end, decode = function() return {} end } end
package.preload["middleclass"] = function() return function() return {} end end
package.preload["bunkerweb.logger"] = function()
    return { new = function() return { log = function(_, _, line) logged[#logged + 1] = tostring(line) end } end }
end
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
    if command:find(" -t ", 1, true) then
        output = config_ok and "configuration file x test is successful\n" or "nginx: [emerg] broken\n"
    end
    return { read = function() return output .. "BW-EXIT:0\n" end, close = function() end }
end
os.execute = function(command) if command:find("^test %-e") then return 1 end return 0 end
os.remove = function(path) files[path] = nil return true end

local api = dofile([[__API__]])
local self = {
    ctx = { bw = { uri = "/confs" } },
    response = function(_, status, level, message) return status, { status = level, msg = message } end,
}
local function upload(publication, uri)
    args, self.ctx.bw.uri = { publication = publication }, uri or "/confs"
    local status, body = api.global.POST["^/confs$"](self)
    assert(status == 200, "upload: " .. tostring(body.msg))
end
local function reload(publication)
    args = { publication = publication }
    local status, body = api.global.POST["^/reload"](self)
    return status, body.msg
end
local function release(publication)
    args = { publication = publication }
    local route = assert(api.global.POST["^/publication/release$"], "no release route")
    assert(route(self) == 200)
end
local function refused(publication)
    local before = hups
    local status, msg = reload(publication)
    assert(status == 503, "expected a refusal, got " .. status .. " " .. msg)
    assert(msg:find("a configuration push is running, try again", 1, true), msg)
    assert(hups == before, "nginx was signalled by a refused reload")
    return msg
end
local function accepted(publication)
    local status, msg = reload(publication)
    assert(status == 200, "expected a reload, got " .. status .. " " .. msg)
end
__CHECKS__
"""


def _run(checks: str) -> str:
    result = subprocess.run(
        ["lua", "-"], input=HARNESS.replace("__API__", str(API_LUA)).replace("__CHECKS__", checks), capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_a_reload_between_the_upload_and_the_publication_reload_is_refused():
    _run('upload("aaa") refused(nil)')


@pytest.mark.parametrize("uri", ["/cache", "/custom_configs", "/plugins", "/pro_plugins", "/data"])
def test_every_upload_of_a_publication_holds_the_instance(uri):
    _run(f'upload("aaa", "{uri}") refused(nil)')


def test_the_publication_reload_passes_and_ends_the_hold():
    _run('upload("aaa") accepted("aaa") accepted(nil)')


def test_a_publication_whose_reload_is_refused_by_nginx_ends_the_hold():
    """The put-back that follows uploads again, and holds the instance again."""
    _run("""
upload("aaa") config_ok = false
local status, msg = reload("aaa")
assert(status == 500 and msg:find("config check failed", 1, true), msg)
config_ok = true
accepted(nil)
upload("aaa") refused(nil)
""")


def test_only_the_holder_releases():
    _run('upload("aaa") release("bbb") refused(nil) release(nil) refused(nil) release("aaa") accepted(nil)')


def test_a_dead_publication_stops_blocking_after_the_ttl():
    _run('upload("aaa") now = now + 299 refused(nil) now = now + 2 accepted(nil)')


def test_each_upload_renews_the_ttl():
    _run('upload("aaa") now = now + 200 upload("aaa") now = now + 200 refused(nil)')


def test_a_newer_publication_takes_the_hold_over():
    """The holder died: the next job round uploads, holds the instance and its reload passes."""
    _run('upload("aaa") upload("bbb") refused("aaa") accepted("bbb") accepted(nil)')


def test_an_upload_outside_a_publication_holds_nothing():
    """An older controller, and any upload with no usable name."""
    _run('upload(nil) accepted(nil) upload("not a token") accepted(nil) upload({ "aaa", "bbb" }) accepted(nil)')


def test_an_older_controller_reload_is_busy_and_not_a_refusal_of_the_configuration():
    message = _run('upload("aaa") print(refused(nil))').strip()
    assert classify_reload_responses({"bw-1": {"status": "error", "msg": message}}) == {}


# A hot apply that leaves no time for the reload that follows it (`?hot=yes`, `bunkerweb.hotapply` stubbed).
HOT_WITHOUT_TIME = """
package.preload["bunkerweb.hotapply"] = function()
    return {
        apply = function() now = now + 100 return false, "timed out with 3/4 http workers applied", __COMMITTED__ end,
        snapshot = function() return function() end end,
    }
end
args = { hot = "yes" }
local status, body = api.global.POST["^/reload"](self)
assert(hups == 0, "nginx was signalled")
print(status .. "|" .. body.msg)
"""


def _hot_without_time(committed: str) -> tuple:
    status, message = _run(HOT_WITHOUT_TIME.replace("__COMMITTED__", committed)).strip().split("|", 1)
    return int(status), {"status": "error", "msg": message}


def test_a_reload_not_attempted_after_a_committed_apply_is_never_read_as_nothing_applied():
    """The workers run the new settings: a publisher that read "not attempted" would put the old files back under them."""
    status, answer = _hot_without_time("true")
    assert status == 500
    assert is_unconfirmed_reply(answer["msg"]) and not is_not_attempted_reply(answer), answer["msg"]
    assert "reload not attempted: the swap lock wait" in answer["msg"], "the reason is lost"


def test_a_reload_not_attempted_after_a_refused_apply_stays_not_attempted():
    status, answer = _hot_without_time("false")
    assert status == 503 and is_not_attempted_reply(answer), answer["msg"]
