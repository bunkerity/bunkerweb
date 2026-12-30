"""One allow or deny decision: what the phase runners do with a denial and with a banned client a whitelist rule matches.

Also the guard on the two ways the decision can be escaped: a plugin or a template that answers a
request by itself, and a new phase runner that reads SECURITY_MODE without being tested here.
"""

import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest
from test_default_server_runners_lua import lua_block, render  # type: ignore  (tests/unit/common is on the path)
from test_detect_dispatch import HTTP, STREAM, _lua_block  # type: ignore

ROOT = Path(__file__).resolve().parents[3]
COMMON = ROOT / "src" / "common"
CONFS = COMMON / "confs"
CORE = COMMON / "core"
DEFAULT_ACCESS = "partials/default-server-access-lua.conf"

LUA = shutil.which("lua") or shutil.which("luajit")
needs_lua = pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")

HARNESS = r"""
local called, reasons, exit_status = {}, {}, "none"
local ctx = { bw = { remote_addr = "192.0.2.1", server_name = "example.test", is_whitelisted = "no" } }
local verdicts = { %(verdicts)s }
local function plugin(id)
    return {
        id = id,
        access = true,
        preread = true,
    }
end
ngx = {
    ERR = "ERR", INFO = "INFO", WARN = "WARN", NOTICE = "NOTICE", OK = 0,
    HTTP_MOVED_TEMPORARILY = 302, HTTP_BAD_REQUEST = 400, HTTP_TOO_MANY_REQUESTS = 429, HTTP_NOT_ALLOWED = 405,
    ctx = {}, var = { server_name = "example.test" }, shared = { internalstore = {}, internalstore_stream = {} },
    req = { is_internal = function() return false end },
    exit = function(status) exit_status = tostring(status) return status end,
    redirect = function() end,
}
package.loaded["bunkerweb.logger"] = { new = function() return { log = function() end } end }
package.loaded["ngx.errlog"] = { get_sys_filter_level = function() return "INFO" end }
package.loaded["bunkerweb.helpers"] = {
    fill_ctx = function() return true, "ok", nil, ctx end,
    export_ctx_vars = function() return true end,
    save_ctx = function() return true end,
    require_plugin = function(id) return plugin(id) end,
    new_plugin = function(p) return true, p end,
    call_plugin = function(p)
        called[#called + 1] = p.id
        local verdict = verdicts[p.id] or {}
        if verdict.whitelists then ctx.bw.is_whitelisted = "yes" end
        return true, { ret = true, msg = "m", status = verdict.status, data = {} }
    end,
}
package.loaded["bunkerweb.utils"] = {
    is_whitelisted = function(c) return c.bw.is_whitelisted == "yes" end,
    is_ip_whitelisted = function() return false, "ok" end,
    is_banned = function() return %(banned)s, "manual", 60, {} end,
    set_reason = function(id) reasons[#reasons + 1] = id end,
    get_deny_status = function() return 403 end,
    save_session = function() return true, "saved" end,
    get_security_mode = function() return "%(mode)s" end,
}
package.loaded["bunkerweb.datastore"] = {
    new = function()
        return { get = function() local o = { %(order)s } return { access = o, preread = o, global = { access = o } } end }
    end,
}
package.loaded["bunkerweb.cachestore"] = { new = function() return { update = function() return true end } end }
local function run()
%(body)s
end
run()
print(table.concat(called, ",") .. "|" .. exit_status .. "|" .. tostring(reasons[#reasons]))
"""


def run_runner(path, order: list, verdicts: dict, *, mode: str = "block", banned: bool = False):
    if path == DEFAULT_ACCESS:
        body = lua_block(render("default-server-http.conf"), "access_by_lua_block")
    else:
        body = _lua_block(path, "access" if path == HTTP else "preread")
    script = HARNESS % {
        "verdicts": ", ".join(f'["{k}"] = {{ {", ".join(f"{a} = {b}" for a, b in v.items())} }}' for k, v in verdicts.items()),
        "banned": str(banned).lower(),
        "mode": mode,
        "order": ", ".join(f'"{p}"' for p in order),
        "body": body,
    }
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    called, exit_status, reason = result.stdout.strip().split("|")
    return called.split(",") if called else [], exit_status, reason


PASS = {"status": 0, "whitelists": "true"}
CHAIN = ["whitelist", "letsencrypt", "blacklist", "limit", "authbasic", "antibot"]


@needs_lua
@pytest.mark.parametrize("path", [HTTP, STREAM, DEFAULT_ACCESS], ids=["http", "stream", "default-server"])
def test_block_stops_at_the_first_denial(path):
    # The default server only runs its curated subset.
    first, second = ("misc", "headers") if path == DEFAULT_ACCESS else ("blacklist", "greylist")
    called, exit_status, reason = run_runner(path, ["whitelist", first, second], {first: {"status": 403}, second: {"status": 403}})
    assert called == ["whitelist", first]
    assert (exit_status, reason) == ("403", first)


@needs_lua
def test_a_composite_rule_lifts_a_ban():
    """The set phase evaluates neither rDNS nor composite rules: the ban branch asks the plugin."""
    _, exit_status, reason = run_runner(HTTP, CHAIN, {"whitelist": PASS}, banned=True)
    assert (exit_status, reason) == ("0", "nil")


def test_every_runner_that_reads_the_security_mode_is_executed_above():
    readers = {p.relative_to(CONFS).as_posix() for p in CONFS.rglob("*") if p.is_file() and "get_security_mode" in p.read_text(errors="ignore")}
    assert readers == {"bw-lua/access.lua", "bw-lua/preread-stream.lua", DEFAULT_ACCESS}


# Everything that answers a request outside the runners' decision. A new entry needs its reason here:
# a plugin returns self:ret(true, msg, status, redirect) and lets the runner apply SECURITY_MODE.
LUA_EXITS = {
    "core/redirect/redirect.lua": (2, "routing: the redirect location's own content handler"),
    "core/crowdsec/lib/ban.lua": (3, "vendored bouncer library"),
    "core/crowdsec/lib/bouncer.lua": (1, "vendored bouncer library, captcha redirect"),
    "core/crowdsec/lib/challenge.lua": (0, "serves the AppSec challenge and returns"),
    "core/mtls/confs/bw-lua/mtls-cert-error.lua": (0, "answers the 400 NGINX already decided in the TLS layer"),
}
TEMPLATE_RETURNS = {
    "core/reverseproxy/confs/server-http/reverse-proxy.conf": (1, "the running configuration holds no backend address for this location: nothing to protect"),
    "core/grpc/confs/server-http/grpc.conf": (1, "same as the reverse proxy"),
    "confs/healthcheck.conf": (1, "local healthcheck server"),
    "core/misc/confs/default-server-http/disable.conf": (1, "DISABLE_DEFAULT_SERVER: no service is configured for this request"),
    "core/misc/confs/default-server-http/page.conf": (1, "DISABLE_DEFAULT_SERVER page"),
    "core/mtls/confs/server-http/mtls.conf": (1, "client certificate refused by the TLS layer"),
    "core/redirect/confs/server-http/redirect.conf": (1, "routing"),
    "core/securitytxt/confs/server-http/securitytxt.conf": (1, "routing"),
}
LUA_EXIT = re.compile(r"\bngx\.(?:exit|redirect|exec)\b")
TEMPLATE_RETURN = re.compile(r"(?:^|[;{])\s*return\s+(?:[0-9]{3}\b|\{\{)")


def count_matches(paths, pattern, comment):
    found = Counter()
    for path in paths:
        for line in path.read_text(errors="ignore").splitlines():
            code = line.split(comment)[0]
            found[path.relative_to(COMMON).as_posix()] += len(pattern.findall(code))
    return {name: count for name, count in found.items() if count}


def test_no_plugin_ends_a_request_by_itself():
    found = count_matches(CORE.rglob("*.lua"), LUA_EXIT, "--")
    assert found == {name: count for name, (count, _) in LUA_EXITS.items() if count}


def test_no_template_returns_a_status_of_its_own():
    templates = [p for root in (CONFS, CORE) for p in root.rglob("*") if p.is_file() and ".conf" in p.name and "confs" in p.parts]
    found = count_matches(templates, TEMPLATE_RETURN, "#")
    assert found == {name: count for name, (count, _) in TEMPLATE_RETURNS.items() if count}


@pytest.mark.parametrize(
    ("whitelisted", "uri", "counted"),
    [("no", "/a", True), ("yes", "/a", False), ("yes", "/.well-known/acme-challenge/t", True), ("", "/a", True)],
)
def test_limit_conn_does_not_count_a_whitelisted_client(whitelisted, uri, counted):
    """NGINX counts nothing under an empty key. ACME paths stay counted: a passthrough marks anyone whitelisted."""
    conf = (CORE / "limit" / "confs" / "http" / "limitconn.conf").read_text()
    block = re.search(r'map "\$is_whitelisted\$uri" \$limit_conn_addr \{(.*?)\n\}', conf, re.S)
    assert block, "limit_conn keys no longer depend on the whitelist verdict"
    rules = dict(line.strip().rstrip(";").split() for line in block[1].strip().splitlines())
    default = rules.pop("default")
    value = next((v for k, v in rules.items() if re.search(k[1:], whitelisted + uri)), default)
    assert (value == "$binary_remote_addr") is counted
    # Every zone key goes through it.
    assert conf.count("$binary_remote_addr") == len([v for v in (*rules.values(), default) if v == "$binary_remote_addr"])
