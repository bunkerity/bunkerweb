"""Real antibot lifecycle and regex wrapper; mock only NGINX/dependency boundaries."""

import json
import subprocess
from pathlib import Path

import pytest
from test_regex_match_memoize import LUA, regex_match_source

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

PREAMBLE = r"""
local utils = {}
local ERR, var = 'ERR', { server_name = 'example.test' }
local logs, cache = {}, {}
local logger = { log = function(_, _, msg) logs[#logs + 1] = msg end }
local re_match = function(subject, pattern, options)
    assert(options == 'o')
    if pattern == '[' then return nil, 'pcre_compile() failed' end
    if pattern == 'runtime' and subject ~= '' then return nil, 'pcre_exec() failed' end
    return subject:find(pattern) and {} or nil
end
ngx = {
    config = { subsystem = 'http' }, HTTP_INTERNAL_SERVER_ERROR = 500, OK = 0,
    ERR = ERR, INFO = 'INFO', header = {}, var = var,
    get_phase = function() return 'access' end, now = function() return 1000 end,
    escape_uri = function(s) return (s:gsub('/', '%%2F')) end,
    req = { get_uri_args = function() return {} end },
}
local session_data, session_error
utils.get_session = function()
    if session_error then return nil, session_error end
    return { get = function() return session_data end, set = function(_, _, data) session_data = data end }
end
utils.rand = function(n) return string.rep('x', n) end
utils.parse_duration = function(value) return tonumber(value) end
utils.get_deny_status = function() return 403 end
utils.set_reason = function() end
utils.match_header_rules = function() return nil end
local class = require 'middleclass'
local plugin = class('plugin')
function plugin:initialize(id, ctx)
    self.id, self.ctx, self.variables, self.logger = id, ctx, VARIABLES, logger
    self.cachestore_local = {
        get = function(_, key) return true, cache[key] end,
        set = function(_, key, value, ttl) assert(ttl == 86400); cache[key] = value; return true end,
    }
end
function plugin:ret(ret, msg, status, redirect, data)
    return { ret = ret, msg = msg, status = status, redirect = redirect, data = data }
end
function plugin:load_header_rules() return {} end
package.loaded['bunkerweb.plugin'] = plugin
package.loaded['bunkerweb.utils'] = utils
package.loaded['cjson'] = {}
package.loaded['base64'] = {}
package.loaded['antibot.captcha'] = {}
package.loaded['resty.http'] = {}
package.loaded['resty.template'] = { render = function() RENDERS = (RENDERS or 0) + 1 end }
package.loaded['resty.ipmatcher'] = { new = function() return { match = function() return false end } end }
package.loaded['resty.sha256'] = { new = function()
    local data
    return { update = function(_, s) data = s end, final = function() return data end }
end }
package.loaded['resty.string'] = { to_hex = function(s) return s end }
VARIABLES = {
    USE_ANTIBOT = 'javascript', ANTIBOT_URI = '/challenge', ANTIBOT_SUCCESS_URI = '',
    ANTIBOT_TIME_VALID = '60', ANTIBOT_TIME_RESOLVE = '30', ANTIBOT_RDNS_GLOBAL = 'yes',
    ANTIBOT_JAVASCRIPT_DIFFICULTY = '16',
}
local function new(uri, request_uri, method, server, workflow)
    return PLUGIN:new({ bw = {
        uri = uri or '/page', request_uri = request_uri or uri or '/page',
        request_method = method or 'GET', remote_addr = '1.2.3.4',
        server_name = server or 'example.test', http_host = 'example.test',
        http_accept = 'text/html', workflow_antibot_provider = workflow,
    } })
end
"""


def run(body):
    script = PREAMBLE + "\n" + regex_match_source() + f"\nPLUGIN = dofile({json.dumps(str(ROOT / 'src/common/core/antibot/antibot.lua'))})\n" + body
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("uri,method", [("/page", "GET"), ("/challenge", "POST")])
def test_session_store_failure_returns_500(uri, method):
    run(f"""
session_error = 'session store down'
local result = new({json.dumps(uri)}, nil, {json.dumps(method)}):access()
assert(result.ret == false and result.status == 500, 'session error must stop request with HTTP 500')
assert(result.redirect == nil and session_data == nil)
""")


@pytest.mark.parametrize(
    "include,ignore,uri,request_uri,challenged",
    [
        ("", "", "/about", "/about", True),
        ("   ", "", "/about", "/about", True),
        ("^/search", "", "/search", "/search", True),
        ("^/search", "", "/about", "/about", False),
        ("^/search", "", "/Search", "/Search", False),
        ("search", "", "/deep/search", "/deep/search", True),
        ("^/search", "^/search/public", "/search/public", "/search/public", False),
        ("^/search", "^/search", "/search", "/search", False),
        ("[?]q=1$", "", "/search", "/search?q=1", True),
        ("[?]q=1$", "", "/search", "/search?q=2", False),
        ("[?]q=1$", "[?]q=1$", "/search", "/search?q=1", False),
        *[("^/search", "", "/search", raw, True) for raw in ("//search", "/%73earch", "/./search")],
        ("^//search", "", "/search", "//search", False),
        ("^/%%73earch", "", "/search", "/%73earch", False),
        ("^/other", "", "/search", "//search?q=1", False),
        ("", "[", "/search", "/search", True),
        ("[", "^/search", "/search", "/search", False),
    ],
)
def test_include_ignore_uri_policy(include, ignore, uri, request_uri, challenged):
    run(f"""
VARIABLES.ANTIBOT_INCLUDE_URI = {json.dumps(include)}
VARIABLES.ANTIBOT_IGNORE_URI = {json.dumps(ignore)}
local result = new({json.dumps(uri)}, {json.dumps(request_uri)}):access()
assert(result.ret == true)
assert((result.redirect ~= nil) == {str(challenged).lower()}, result.msg)
""")


@pytest.mark.parametrize("pattern", ["[", "^/other [", "runtime"])
def test_invalid_include_fails_closed_with_throttled_compile_errors(pattern):
    run(f"""
VARIABLES.ANTIBOT_INCLUDE_URI = {json.dumps(pattern)}
for _, uri in ipairs({{ '/search', '/about' }}) do
    assert(new(uri):access().redirect ~= nil, 'invalid include must still challenge')
end
local errors = 0
for _, msg in ipairs(logs) do
    if msg:find('invalid regex for ANTIBOT_INCLUDE_URI', 1, true) then errors = errors + 1 end
end
assert(errors == {2 if pattern == 'runtime' else 1}, 'unexpected regex error log count: ' .. errors)
""")


def test_lists_parse_once_and_challenge_endpoint_remains_reachable():
    run(r"""
VARIABLES.ANTIBOT_INCLUDE_URI = '  ^/search\t^/login\n^/other  '
VARIABLES.ANTIBOT_IGNORE_URI = '^/challenge'
local a = new('/challenge')
VARIABLES.ANTIBOT_INCLUDE_URI = '^/changed'
assert(table.concat(a.lists.INCLUDE_URI, ',') == '^/search,^/login,^/other')
local result = a:access()
assert(result.status == ngx.OK and a.ctx.bw.antibot_display_content)
assert(a:content().ret and RENDERS == 1)
""")


def test_cache_isolates_queries_paths_servers_and_workflow_override():
    run(r"""
VARIABLES.ANTIBOT_INCLUDE_URI = '[?]q=1$'
assert(new('/search', '/search?q=2'):access().redirect == nil)
assert(new('/search', '/search?q=1'):access().redirect ~= nil)
assert(new('/other'):access().redirect == nil)
assert(new('/search', '/search?q=2'):access().msg:find('cached antibot ignored', 1, true))
VARIABLES.ANTIBOT_INCLUDE_URI = ''
assert(new('/search', '/search?q=2', nil, 'other.test'):access().redirect ~= nil)
assert(new('/search', '/search?q=2', nil, nil, 'javascript'):access().redirect ~= nil)
""")


def test_setting_schema_and_all_readmes():
    root = ROOT / "src/common/core/antibot"
    settings = json.loads((root / "plugin.json").read_text())["settings"]
    include = settings["ANTIBOT_INCLUDE_URI"]
    assert list(settings).index("ANTIBOT_INCLUDE_URI") == list(settings).index("ANTIBOT_IGNORE_URI") + 1
    assert include["default"] == "" and include["context"] == "multisite"
    assert include["type"] == "multivalue" and include["regex"] == "^.*$"
    assert len(include["help"]) <= 512
    for readme in root.glob("README*.md"):
        assert "ANTIBOT_INCLUDE_URI" in readme.read_text(), readme
