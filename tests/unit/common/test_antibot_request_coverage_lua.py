"""Antibot request lifecycle decisions, using the real module and dependency boundaries."""

import hashlib

import pytest
from _lua_plugin_helpers import CORE, LUA, run_module, to_lua

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")
MODULE = CORE / "antibot" / "antibot.lua"

PREAMBLE = r"""
VARIABLES = {
    USE_ANTIBOT = "javascript", ANTIBOT_URI = "/challenge", ANTIBOT_SUCCESS_URI = "",
    ANTIBOT_TIME_VALID = "60", ANTIBOT_TIME_RESOLVE = "30",
    ANTIBOT_JAVASCRIPT_DIFFICULTY = "16", ANTIBOT_RDNS_GLOBAL = "yes",
    ANTIBOT_CAPJS_FRONTEND_URL = "https://widget.example", ANTIBOT_MCAPTCHA_URL = "https://captcha.example",
    ANTIBOT_RECAPTCHA_CLASSIC = "yes", ANTIBOT_RECAPTCHA_SCORE = "0.7",
    ANTIBOT_RECAPTCHA_PROJECT_ID = "project", ANTIBOT_RECAPTCHA_API_KEY = "api-key",
    ANTIBOT_ALTCHA_FRONTEND_URL = "https://widget.example", ANTIBOT_ALTCHA_BACKEND_URL = "",
    ANTIBOT_ALTCHA_SITEKEY = "public-key", ANTIBOT_ALTCHA_SECRET = "private-key",
}
for _, provider in ipairs({"RECAPTCHA", "HCAPTCHA", "TURNSTILE", "MCAPTCHA", "CAPJS"}) do
    VARIABLES["ANTIBOT_" .. provider .. "_SITEKEY"] = "public-key"
    VARIABLES["ANTIBOT_" .. provider .. "_SECRET"] = "private-key"
end
SESSION_DATA = nil
SESSION = {
    get = function() return SESSION_DATA end,
    set = function(_, key, value) SESSION_DATA = value end,
}
local utils = package.loaded["bunkerweb.utils"]
utils.get_session = function() if SESSION_ERROR then return nil, SESSION_ERROR end return SESSION end
utils.rand = function(len) return string.rep("n", len) end
ngx.now = function() return NOW end
ngx.HTTP_INTERNAL_SERVER_ERROR = 500
ngx.escape_uri = function(s)
    return (s:gsub("[^%w%-%._~]", function(c) return string.format("%%%02X", c:byte()) end))
end
ngx.req.get_uri_args = function() return URI_ARGS or {} end
ngx.req.get_post_args = function() return POST_ARGS or {}, POST_ERROR end
package.loaded["base64"] = { encode = function(s) return s end }
package.loaded["antibot.captcha"] = { new = function() error("not a CAPTCHA rendering test") end }
package.loaded["resty.sha256"] = {
    new = function()
        local data = ""
        return { update = function(_, s) data = data .. s end, final = function() return SHA256(data) end }
    end,
}
package.loaded["resty.string"] = {
    to_hex = function(s) return (s:gsub(".", function(c) return string.format("%02x", c:byte()) end)) end,
}
package.loaded["resty.http"] = { new = function() error("no external challenge verification") end }
package.loaded["resty.ipmatcher"].parse_ipv6 = function(host) return host == "[2001:db8::1]" end
local view = package.loaded["resty.template"]
view.new = function() return { render_file = view.render } end

local function issue_challenge(service)
    local issuer = new_plugin(PLUGIN, { uri = "/challenge", server_name = service })
    issuer.session, issuer.session_data = SESSION, {}
    issuer:prepare_challenge()
    return SESSION_DATA
end
"""


def run(body, setup=""):
    return run_module(MODULE, body, preamble=PREAMBLE + setup)


def test_initialize_decodes_ignore_lists_and_country_case_before_access():
    out = run(r"""
VARIABLES.ANTIBOT_IGNORE_IP = "1.2.3.4 10.0.0.0/8"
VARIABLES.ANTIBOT_IGNORE_URI = "^/health$ ^/assets/"
VARIABLES.ANTIBOT_IGNORE_RDNS = ".example.test"
VARIABLES.ANTIBOT_IGNORE_ASN = "64500"
VARIABLES.ANTIBOT_IGNORE_USER_AGENT = "trusted"
VARIABLES.ANTIBOT_IGNORE_COUNTRY = "fr de"
VARIABLES.ANTIBOT_ONLY_COUNTRY = "us gb"
COUNTRY = "US"
local a = new_plugin(PLUGIN, { ip_is_global = true })
local result = a:access()
emit({ result = result, lists = a.lists, ignore = a.country_ignore, only = a.country_only })
""")
    assert out["result"]["ret"] is True
    assert out["result"]["msg"] == "IP is ignored (info : ip)"
    assert out["lists"]["IGNORE_IP"] == ["1.2.3.4", "10.0.0.0/8"]
    assert out["lists"]["IGNORE_URI"] == ["^/health$", "^/assets/"]
    assert out["lists"]["IGNORE_RDNS"] == [".example.test"]
    assert out["lists"]["IGNORE_ASN"] == ["64500"]
    assert out["lists"]["IGNORE_USER_AGENT"] == ["trusted"]
    assert out["ignore"] == {"FR": True, "DE": True}
    assert out["only"] == {"US": True, "GB": True}


@pytest.mark.parametrize("error, message", [("HEADER_RULES_ERROR", "invalid rules"), ("STORE_SET_ERROR", "store full"), (None, None)])
def test_init_publishes_header_rules_or_reports_failure(error, message):
    setup = f"{error} = {to_lua(message)}\n" if error else ""
    out = run("PHASE = 'init'; local a = new_plugin(PLUGIN); emit({ result = a:init(), store = STORE })", setup)
    assert out["result"]["ret"] is (error is None)
    if error:
        assert out["result"]["msg"] == message
    else:
        assert out["store"]["plugin_antibot_header_rules"] == {"name": "ANTIBOT_IGNORE_HEADER"}


@pytest.mark.parametrize("method", ["access", "header", "content"])
def test_disabled_antibot_leaves_request_alone(method):
    out = run(f"VARIABLES.USE_ANTIBOT = 'no'; emit(new_plugin(PLUGIN):{method}())")
    assert out == {"ret": True, "msg": "antibot not activated"}


def test_access_redirect_carries_path_only_and_marks_cookie_response_uncacheable():
    out = run(r"""
local a = new_plugin(PLUGIN, { uri = "/private/page", request_uri = "/private/page?token=secret", http_accept = "text/html" })
emit({ result = a:access(), headers = ngx.header, session = SESSION_DATA, bw = a.ctx.bw })
""")
    assert out["result"] == {"ret": True, "msg": "redirecting client to the challenge uri", "redirect": "/challenge?next=%2Fprivate%2Fpage"}
    assert out["headers"]["Cache-Control"] == "no-store"
    assert out["session"]["original_uri"] == "/private/page?token=secret"
    assert out["session"]["prepared"] is True
    assert out["session"]["resolved"] is False
    assert out["bw"]["antibot_session_data"] == out["session"]
    assert out["bw"]["sessions_updated"] is True


def test_static_subrequest_cannot_seed_session_destination():
    out = run(r"""
local a = new_plugin(PLUGIN, { uri = "/favicon.ico", request_uri = "/favicon.ico", http_accept = "image/avif" })
local r = a:access()
emit({ result = r, session = SESSION_DATA })
""")
    assert out["result"]["redirect"] == "/challenge"
    assert out["session"] == {}


def test_an_rdns_outage_is_not_cached_so_the_recovered_lookup_ignores_the_next_request():
    out = run(r"""
VARIABLES.ANTIBOT_IGNORE_RDNS = ".good.example"
FCRDNS = true
RDNS = nil
local first = new_plugin(PLUGIN, { ip_is_global = true, uri = "/page", request_uri = "/page" })
local first_result = first:access()
local KEY = first:kind_to_ele("IP")
local _, after_outage = first:is_in_cache(KEY)
RDNS = { "crawler.good.example" }
local second = new_plugin(PLUGIN, { ip_is_global = true, uri = "/page", request_uri = "/page" })
local second_result = second:access()
local _, cached = second:is_in_cache(KEY)
emit({ first = first_result, after_outage = after_outage, second = second_result, cached = cached })
""")
    assert "redirect" in out["first"]
    assert out.get("after_outage") is None
    assert out["second"]["msg"] == "IP is ignored (info : rDNS .good.example)"
    assert out["cached"] == "rDNS .good.example"


def test_a_completed_rdns_lookup_without_a_match_is_cached_as_not_ignored():
    out = run(r"""
VARIABLES.ANTIBOT_IGNORE_RDNS = ".good.example"
FCRDNS = true
RDNS = { "host.other.example" }
local a = new_plugin(PLUGIN, { ip_is_global = true, uri = "/page", request_uri = "/page" })
a:access()
local _, cached = a:is_in_cache(a:kind_to_ele("IP"))
emit({ cached = cached })
""")
    assert out["cached"] == "ko"


def test_ignored_asset_bypasses_challenge_even_when_session_unavailable():
    out = run(r"""
VARIABLES.ANTIBOT_IGNORE_URI = "^/assets/"
SESSION_ERROR = "session offline"
local a = new_plugin(PLUGIN, { uri = "/assets/site.css", request_uri = "/assets/site.css?v=2" })
emit({ result = a:access(), cache = CACHE, ttl = CACHE_TTL })
""")
    assert out["result"]["msg"] == "URI is ignored (info : URI ^/assets/)"
    assert "redirect" not in out["result"]
    assert out["ttl"] == 86400


@pytest.mark.parametrize("uri, method", [("/page", "GET"), ("/challenge", "POST")])
def test_session_store_failure_fails_closed_with_http_500_instead_of_skipping_the_challenge(uri, method):
    out = run(f"""
SESSION_ERROR = "session store down"
local a = new_plugin(PLUGIN, {{ uri = "{uri}", request_uri = "{uri}", request_method = "{method}" }})
emit({{ result = a:access(), session = SESSION_DATA }})
""")
    assert out["result"] == {"ret": False, "msg": "can't get session : session store down", "status": 500}
    assert "session" not in out  # nothing stored: the request is refused, not challenged


def test_ignore_verdict_cache_uses_its_service_namespace():
    out = run(r"""
local p = new_plugin(PLUGIN, { server_name = "app.example" })
p:add_to_cache(p:kind_to_ele("IP"), "ip")
emit(CACHE)
""")
    assert out == {"plugin_antibot:app.example/ip1.2.3.4": "ip"}


def test_cache_keys_separate_queries_and_cached_ignores_bypass_session():
    out = run(r"""
local a = new_plugin(PLUGIN, { uri = "/page", request_uri = "/page?x=1", http_user_agent = "agent" })
local key = a:kind_to_ele("URI")
a:add_to_cache(key, "URI cached")
local first = a:access()
a.ctx.bw.request_uri = "/page?x=2"
SESSION_ERROR = "session offline"
local second = a:access()
emit({ key = key, first = first, second = second, ip = a:kind_to_ele("IP"), ua = a:kind_to_ele("UA"), country = a:kind_to_ele("COUNTRY") })
""")
    assert out["key"] == "uri#" + hashlib.sha256(b"/page?x=1").hexdigest()
    assert out["first"]["msg"] == "URI is in cached antibot ignored (info : URI cached)"
    assert out["second"] == {"ret": False, "msg": "can't get session : session offline", "status": 500}
    assert out["ip"] == "ip1.2.3.4"
    assert out["ua"] == "uaagent"
    assert out["country"] == "country1.2.3.4"


@pytest.mark.parametrize("failure", ["CACHE_ERROR", "CACHE_SET_ERROR"])
def test_cache_errors_do_not_exempt_client_and_log_failure(failure):
    out = run(
        "local a = new_plugin(PLUGIN, { uri = '/private', request_uri = '/private' }); emit({ result = a:access(), logs = LOGS })",
        f"{failure} = 'cache offline'\n",
    )
    assert out["result"]["redirect"] == "/challenge?next=%2Fprivate"
    assert any("cache offline" in msg for _, msg in out["logs"])


def test_request_header_exemption_is_not_cached_for_next_request():
    out = run(r"""
local a = new_plugin(PLUGIN, { uri = "/private", request_uri = "/private" })
HEADER_MATCH = "x-health"
local first = a:access()
HEADER_MATCH = nil
local second = a:access()
emit({ first = first, second = second })
""")
    assert out["first"] == {"ret": True, "msg": "header x-health is ignored"}
    assert out["second"]["redirect"] == "/challenge?next=%2Fprivate"


@pytest.mark.parametrize("uri, target", [("/challenge", "/welcome"), ("/page", None)])
def test_valid_resolved_session_redirects_only_on_challenge_endpoint(uri, target):
    out = run(f"""
local issued = issue_challenge()
issued.resolved, issued.time_valid, issued.original_uri = true, NOW, '/deep?x=1'
VARIABLES.ANTIBOT_SUCCESS_URI = '/welcome'
local a = new_plugin(PLUGIN, {{ uri = {to_lua(uri)} }})
emit(a:access())
""")
    assert out["ret"] is True
    assert out["msg"] == "client already resolved the challenge"
    assert out.get("redirect") == target


@pytest.mark.parametrize(
    "service,mode",
    [("other.example", "captcha"), ("site.example", "captcha"), ("other.example", "cookie")],
    ids=["different-service-and-mode", "different-mode", "different-service"],
)
def test_solved_session_requires_current_service_and_mode(service, mode):
    out = run(f"""
VARIABLES.USE_ANTIBOT = "cookie"
local issuer = new_plugin(PLUGIN, {{ server_name = "site.example", uri = "/challenge" }})
issuer:access()
assert(SESSION_DATA.resolved)
VARIABLES.USE_ANTIBOT = {to_lua(mode)}
ngx.var.http_sec_fetch_mode = "navigate"
local current = new_plugin(PLUGIN, {{ server_name = {to_lua(service)}, uri = "/page", request_uri = "/page" }})
emit(current:access())
""")
    assert out.get("redirect") == "/challenge?next=%2Fpage"


@pytest.mark.parametrize("prepared", [False, True])
@pytest.mark.parametrize(
    "mode,setting,value",
    [
        ("javascript", "ANTIBOT_JAVASCRIPT_DIFFICULTY", "24"),
        ("captcha", "ANTIBOT_CAPTCHA_ALPHABET", "ABCDEF"),
        ("recaptcha", "ANTIBOT_RECAPTCHA_SCORE", "0.9"),
        ("recaptcha", "ANTIBOT_RECAPTCHA_CLASSIC", "no"),
        ("hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY", "updated-key"),
        ("turnstile", "ANTIBOT_TURNSTILE_SITEKEY", "updated-key"),
        ("mcaptcha", "ANTIBOT_MCAPTCHA_URL", "https://new.example"),
        ("capjs", "ANTIBOT_CAPJS_SITEKEY", "updated-key"),
        ("altcha", "ANTIBOT_ALTCHA_BACKEND_URL", "https://new.example"),
    ],
)
def test_changed_challenge_settings_invalidate_issued_state(mode, setting, value, prepared):
    out = run(f"""
VARIABLES.USE_ANTIBOT = {to_lua(mode)}
local issuer = new_plugin(PLUGIN, {{ uri = "/challenge", request_method = "GET" }})
issuer:access()
assert(SESSION_DATA.prepared)
SESSION_DATA.prepared = {to_lua(prepared)}
SESSION_DATA.resolved = not SESSION_DATA.prepared
SESSION_DATA.time_valid = NOW
VARIABLES[{to_lua(setting)}] = {to_lua(value)}
local current = new_plugin(PLUGIN, {{ uri = "/challenge", request_method = "GET" }})
current:access()
emit({{ display = current.ctx.bw.antibot_display_content, updated = current.ctx.bw.sessions_updated, session = SESSION_DATA }})
""")
    assert out.get("display") and out.get("updated")
    assert out["session"]["prepared"] and not out["session"]["resolved"]


def test_legacy_solve_is_replaced_once_without_errors():
    out = run("""
VARIABLES.USE_ANTIBOT = "cookie"
SESSION_DATA = { resolved = true, time_valid = NOW, type = "cookie" }
local first = new_plugin(PLUGIN)
local challenge = first:access()
local second = new_plugin(PLUGIN)
local result = second:access()
emit({ challenge = challenge, result = result, updated = second.ctx.bw.sessions_updated, logs = LOGS })
""")
    assert out["challenge"].get("redirect") == "/challenge"
    assert out["result"]["msg"] == "client already resolved the challenge"
    assert not out.get("updated")
    assert all(level not in ("ERR", "WARN") for level, _ in out["logs"])


def test_cookie_challenge_resolves_and_redirects_without_document_headers():
    out = run(r"""
VARIABLES.USE_ANTIBOT = "cookie"
URI_ARGS = { next = "/deep" }
local a = new_plugin(PLUGIN, { uri = "/challenge", request_uri = "/challenge?next=%2Fdeep" })
emit({ result = a:access(), session = SESSION_DATA })
""")
    assert out["result"]["redirect"] == "/deep"
    assert out["session"]["resolved"] is True
    assert out["session"]["time_valid"] == 1000000


@pytest.mark.parametrize(
    "session, expected, cleared",
    [
        ({"original_uri": "/stale"}, "not prepared", True),
        ({"resolved": True, "time_valid": 999939}, "need new resolve", True),
        ({"resolved": True, "time_valid": 1000001}, "need new resolve", True),
        ({"resolved": False, "time_resolve": 999969}, "need new prepare", True),
        ({"resolved": False, "time_resolve": 1000001}, "need new prepare", True),
        ({"resolved": True, "time_valid": 999940}, "valid", False),
        ({"resolved": False, "time_resolve": 999970}, "valid", False),
    ],
)
def test_session_expiration_clears_persisted_and_request_state(session, expected, cleared):
    session = {**session, "type": "javascript", "service": "www.example.com", "difficulty": 16}
    out = run(f"""
local a = new_plugin(PLUGIN)
a.session = SESSION
a.session_data = {to_lua(session)}
local msg = a:check_session()
emit({{ msg = msg, data = a.session_data, saved = SESSION_DATA, updated = a.ctx.bw.sessions_updated }})
""")
    assert out["msg"] == expected
    assert out["data"] == ({} if cleared else session)
    if cleared:
        assert out["saved"] == {}
        assert out["updated"] is True
    else:
        assert "updated" not in out


@pytest.mark.parametrize("method, status", [("GET", "OK"), ("HEAD", 403), ("DELETE", 403)])
def test_challenge_endpoint_displays_get_and_denies_unsupported_methods(method, status):
    out = run(f"""
local a = new_plugin(PLUGIN, {{ uri = '/challenge', request_method = {to_lua(method)} }})
emit({{ result = a:access(), display = a.ctx.bw.antibot_display_content }})
""")
    assert out["result"]["status"] == status
    assert out.get("display") is (True if method == "GET" else None)
    if method != "GET":
        assert out["result"]["data"] == {"id": "suspicious-method", "method": method}


@pytest.mark.parametrize("outcome", ["wrong", "error", "solved"])
def test_post_challenge_outcome_controls_status_metrics_and_redirect(outcome):
    setup = "VARIABLES.USE_ANTIBOT = 'captcha'\n"
    if outcome == "error":
        setup = "VARIABLES.USE_ANTIBOT = 'unknown'\n"
    answer = "abcdef" if outcome == "solved" else "wrong"
    out = run(
        f"""
local issued = issue_challenge()
issued.captcha, issued.original_uri = 'abcdef', '/deep?token=secret'
POST_ARGS = {{ captcha = {to_lua(answer)}, next = '/deep' }}
local a = new_plugin(PLUGIN, {{ uri = '/challenge', request_method = 'POST' }})
emit({{ result = a:access(), metrics = METRICS, display = a.ctx.bw.antibot_display_content, session = SESSION_DATA, logs = LOGS }})
""",
        setup,
    )
    if outcome == "error":
        assert out["result"] == {"ret": False, "msg": "check challenge error : unknown", "status": 500}
    elif outcome == "wrong":
        assert out["result"]["status"] == "OK"
        assert out["display"] is True
        assert out["metrics"]["failed_challenges"] == 1
        assert any(level == "WARN" and "client failed challenge" in msg for level, msg in out["logs"])
    else:
        assert out["result"]["redirect"] == "/deep?token=secret"
        assert out["session"]["resolved"] is True
        assert out["metrics"] == {}


@pytest.mark.parametrize(
    "state, message, status, redirect",
    [
        ("no-display", "display content not needed", None, "/"),
        ("no-session", "missing session data", 500, None),
        ("unprepared", "no session", None, "/"),
        ("prepared", "content displayed", None, None),
    ],
)
def test_content_requires_prepared_session_and_generates_nonces(state, message, status, redirect):
    out = run(f"""
local a = new_plugin(PLUGIN)
a.ctx.bw.antibot_display_content = {to_lua(state != 'no-display')}
if {to_lua(state not in ('no-display', 'no-session'))} then
    a.ctx.bw.antibot_session_data = {{ prepared = {to_lua(state != 'unprepared')}, type = 'javascript' }}
end
emit({{ result = a:content(), script = a.ctx.bw.antibot_nonce_script, style = a.ctx.bw.antibot_nonce_style, renders = RENDERS }})
""")
    assert out["result"]["msg"] == message
    assert out["result"].get("status") == status
    assert out["result"].get("redirect") == redirect
    if state == "prepared":
        assert out["script"] == "n" * 32
        assert out["style"] == "n" * 32
        assert out["renders"][0]["name"] == "javascript.html"


@pytest.mark.parametrize("kind", ["javascript", "recaptcha", "hcaptcha", "turnstile", "mcaptcha", "capjs", "altcha"])
def test_header_nonce_csp_is_uncacheable_and_provider_scoped(kind):
    out = run(f"""
local a = new_plugin(PLUGIN, {{ uri = '/challenge', scheme = 'https' }})
a.ctx.bw.antibot_session_data = {{ type = {to_lua(kind)} }}
a.ctx.bw.antibot_nonce_script = 'script-nonce'
a.ctx.bw.antibot_nonce_style = 'style-nonce'
a.ctx.bw.antibot_display_content = true
ngx.header['Permissions-Policy'] = {{ 'camera=()', 'picture-in-picture=()', 'microphone=()' }}
emit({{ result = a:header(), headers = ngx.header }})
""")
    assert out["result"]["ret"] is True
    headers = out["headers"]
    assert headers["Cache-Control"] == "no-store"
    directives = dict(item.strip().split(" ", 1) for item in headers["Content-Security-Policy"].split(";") if " " in item.strip())
    assert directives["default-src"] == "'none'"
    assert "'nonce-script-nonce'" in directives["script-src"]
    assert "'nonce-style-nonce'" in directives["style-src"]
    assert directives["require-trusted-types-for"] == "'script'"
    assert "upgrade-insecure-requests;" in headers["Content-Security-Policy"]
    if kind == "javascript":
        assert directives["worker-src"] == "blob:"
    elif kind == "recaptcha":
        assert "https://www.google.com/recaptcha/" in directives["connect-src"]
    elif kind == "hcaptcha":
        assert "https://*.hcaptcha.com" in directives["style-src"]
    elif kind == "turnstile":
        assert directives["frame-src"] == "https://challenges.cloudflare.com"
        assert headers["Permissions-Policy"] == "camera=(), microphone=()"
    elif kind == "mcaptcha":
        assert directives["frame-src"] == "https://captcha.example"
    else:
        assert directives["script-src"] == "'nonce-script-nonce'"
        assert directives["frame-src"] == "'self'"
        assert "worker-src" not in directives and "connect-src" not in directives


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_altcha_frame_csp_only_relaxes_the_get_frame(method):
    out = run(f"""
VARIABLES.USE_ANTIBOT = 'altcha'
ngx.var.arg_altcha_frame = "1"
local a = new_plugin(PLUGIN, {{ uri = "/challenge", request_method = "{method}" }})
a.ctx.bw.antibot_session_data = {{ type = "altcha" }}
a.ctx.bw.antibot_nonce_script, a.ctx.bw.antibot_nonce_style = "s", "t"
a.ctx.bw.antibot_display_content = true
ngx.header['X-Frame-Options'] = 'DENY'
a:header()
emit(ngx.header)
""")
    csp = out["Content-Security-Policy"]
    assert out["Cache-Control"] == "no-store"
    assert "unsafe-eval" not in csp and "unsafe-inline" not in csp
    if method == "GET":
        assert "script-src 'nonce-s' https://widget.example;" in csp
        assert "connect-src https://widget.example;" in csp
        assert "worker-src blob:;" in csp
        assert "frame-ancestors 'self';" in csp
        assert "require-trusted-types-for" not in csp
        assert out["X-Frame-Options"] == "SAMEORIGIN"
    else:
        assert "script-src 'nonce-s';" in csp
        assert "frame-src 'self';" in csp
        assert "frame-ancestors 'none';" in csp
        assert "require-trusted-types-for 'script';" in csp
        assert "https://widget.example" not in csp
        assert out["X-Frame-Options"] == "DENY"


@pytest.mark.parametrize(
    "setting,value",
    [
        ("ANTIBOT_ALTCHA_FRONTEND_URL", ""),
        ("ANTIBOT_ALTCHA_FRONTEND_URL", "http://widget.example"),
        ("ANTIBOT_ALTCHA_FRONTEND_URL", "https://widget.example/"),
        ("ANTIBOT_ALTCHA_BACKEND_URL", "https://widget.example/verify"),
        ("ANTIBOT_ALTCHA_BACKEND_URL", "http://verifier:65536"),
        ("ANTIBOT_ALTCHA_SITEKEY", ""),
        ("ANTIBOT_ALTCHA_SECRET", ""),
        ("ANTIBOT_ALTCHA_SECRET", None),
        ("ANTIBOT_ALTCHA_SITEKEY", "not valid"),
        ("ANTIBOT_ALTCHA_FRONTEND_URL", "https://."),
        ("ANTIBOT_ALTCHA_BACKEND_URL", "https://bad:port"),
        ("ANTIBOT_ALTCHA_SITEKEY", 123),
        ("ANTIBOT_ALTCHA_FRONTEND_URL", True),
        ("ANTIBOT_ALTCHA_BACKEND_URL", False),
    ],
)
def test_altcha_bad_configuration_fails_closed(setting, value):
    out = run(f"""
VARIABLES.USE_ANTIBOT = 'altcha'
DENY_STATUS = 444
VARIABLES[{to_lua(setting)}] = {to_lua(value)}
local a = new_plugin(PLUGIN, {{ uri = "/page" }})
emit({{ result = a:access(), headers = ngx.header, logs = LOGS }})
""")
    assert out["result"]["status"] == 444
    assert ["ERR", f"invalid or missing ALTCHA settings: {setting}"] in out["logs"]
    assert "private-key" not in str(out["logs"])
    assert "redirect" not in out["result"]
    assert out["headers"]["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "mode,setting",
    [
        ("recaptcha", "RECAPTCHA_SECRET"),
        ("recaptcha", "RECAPTCHA_SCORE"),
        ("recaptcha", "RECAPTCHA_CLASSIC"),
        ("recaptcha", "RECAPTCHA_PROJECT_ID"),
        ("recaptcha", "RECAPTCHA_API_KEY"),
        ("hcaptcha", "HCAPTCHA_SITEKEY"),
        ("turnstile", "TURNSTILE_SECRET"),
        ("mcaptcha", "MCAPTCHA_URL"),
        ("capjs", "CAPJS_FRONTEND_URL"),
        ("altcha", "ALTCHA_SECRET"),
    ],
)
def test_incomplete_provider_denied_before_session_or_post(mode, setting):
    out = run(f"""
VARIABLES.USE_ANTIBOT = {to_lua(mode)}
if {to_lua(setting in ("RECAPTCHA_API_KEY", "RECAPTCHA_PROJECT_ID"))} then VARIABLES.ANTIBOT_RECAPTCHA_CLASSIC = "no" end
VARIABLES["ANTIBOT_" .. {to_lua(setting)}] = nil
SESSION_ERROR = "should not get session"
local a = new_plugin(PLUGIN, {{ uri = "/challenge", request_method = "POST" }})
emit({{ result = a:access(), logs = LOGS }})
""")
    assert out["result"]["status"] == 403
    assert ["ERR", f"invalid or missing {mode.upper()} settings: ANTIBOT_{setting}"] in out["logs"]
    assert "private-key" not in str(out)
    assert "api-key" not in str(out)


def test_altcha_logs_all_invalid_names_without_values():
    out = run("""
VARIABLES.USE_ANTIBOT = "altcha"
VARIABLES.ANTIBOT_ALTCHA_SECRET = "invalid fixture secret"
VARIABLES.ANTIBOT_ALTCHA_SITEKEY = "invalid fixture key"
local a = new_plugin(PLUGIN, { uri = "/page" })
emit({ result = a:access(), logs = LOGS })
""")
    assert out["result"]["status"] == 403
    assert ["ERR", "invalid or missing ALTCHA settings: ANTIBOT_ALTCHA_SITEKEY, ANTIBOT_ALTCHA_SECRET"] in out["logs"]
    assert "invalid fixture" not in str(out)


@pytest.mark.parametrize("setting", ["ANTIBOT_ALTCHA_FRONTEND_URL", "ANTIBOT_ALTCHA_BACKEND_URL"])
@pytest.mark.parametrize(
    "host",
    [
        "192.0.2.17",
        "192.0.2.17.",
        "[2001:db8::1]",
        "192.2.17",
        "3221226001",
        "0300.0.2.17",
        "0xc0000211",
        "0xc0.0.2.0x11",
        "-verifier.example",
        "verifier-.example",
        ".verifier.example",
        "verifier..example",
        "a" * 64 + ".example",
        ".".join(["a" * 63] * 4),
    ],
)
def test_altcha_access_requires_a_dns_host_for_the_selected_https_verifier(setting, host):
    out = run(f"""
VARIABLES.USE_ANTIBOT = 'altcha'
VARIABLES[{to_lua(setting)}] = {to_lua(f'https://{host}:8443')}
local a = new_plugin(PLUGIN, {{ uri = "/page" }})
emit({{ result = a:access(), headers = ngx.header, session = SESSION_DATA }})
""")
    assert out["result"]["status"] == 403
    assert out["headers"]["Cache-Control"] == "no-store"
    assert "session" not in out


@pytest.mark.parametrize(
    "frontend,backend",
    [
        ("https://widget.example", ""),
        ("https://widget.example", "https://verify-1.example:8443"),
        ("https://widget.example", "http://[2001:db8::1]:8000"),
    ],
)
def test_altcha_access_preserves_browser_https_and_internal_http_origins(frontend, backend):
    out = run(f"""
VARIABLES.USE_ANTIBOT = 'altcha'
VARIABLES.ANTIBOT_ALTCHA_FRONTEND_URL = {to_lua(frontend)}
VARIABLES.ANTIBOT_ALTCHA_BACKEND_URL = {to_lua(backend)}
local a = new_plugin(PLUGIN, {{ uri = "/page", request_uri = "/page" }})
ngx.var.http_sec_fetch_mode = "navigate"
emit(a:access())
""")
    assert out["redirect"] == "/challenge?next=%2Fpage"


@pytest.mark.parametrize("frontend_host", ["[2001:db8::1]", "192.0.2.17"])
def test_altcha_frontend_requires_dns_even_with_an_explicit_verifier(frontend_host):
    out = run(f"""
VARIABLES.USE_ANTIBOT = 'altcha'
VARIABLES.ANTIBOT_ALTCHA_FRONTEND_URL = {to_lua(f'https://{frontend_host}')}
VARIABLES.ANTIBOT_ALTCHA_BACKEND_URL = 'http://verifier:8000'
emit(new_plugin(PLUGIN, {{ uri = "/page" }}):access())
""")
    assert out["status"] == 403
    assert "redirect" not in out


@pytest.mark.parametrize("provider,uri", [("altcha", "/challenge"), ("altcha", "/page"), ("javascript", "/challenge")])
def test_altcha_already_resolved_redirect_is_uncacheable(provider, uri):
    out = run(f"""
VARIABLES.USE_ANTIBOT = {to_lua(provider)}
local issued = issue_challenge("site.example")
issued.resolved, issued.time_valid, issued.original_uri = true, NOW, "/deep?q=private"
local a = new_plugin(PLUGIN, {{ uri = {to_lua(uri)}, server_name = "site.example" }})
emit({{ result = a:access(), headers = ngx.header }})
""")
    assert out["result"].get("redirect") == ("/deep?q=private" if uri == "/challenge" else None)
    assert out["headers"].get("Cache-Control") == ("no-store" if provider == "altcha" and uri == "/challenge" else None)


@pytest.mark.parametrize(
    "previous_kind,previous_service,previous_key,accepted",
    [
        ("altcha", "site.example", "public-key", True),
        ("altcha", "other.example", "public-key", False),
        ("altcha", "site.example", "old-key", False),
        ("cookie", "site.example", "public-key", False),
    ],
)
def test_altcha_resolved_session_is_scoped_to_provider_service_and_key(previous_kind, previous_service, previous_key, accepted):
    out = run(f"""
VARIABLES.USE_ANTIBOT = {to_lua(previous_kind)}
VARIABLES.ANTIBOT_ALTCHA_SITEKEY = {to_lua(previous_key)}
local issued = issue_challenge({to_lua(previous_service)})
issued.resolved, issued.time_valid = true, NOW
VARIABLES.USE_ANTIBOT, VARIABLES.ANTIBOT_ALTCHA_SITEKEY = "altcha", "public-key"
local a = new_plugin(PLUGIN, {{ uri = "/page", request_uri = "/page?test=1", server_name = "site.example" }})
ngx.var.http_sec_fetch_mode = "navigate"
emit({{ result = a:access(), session = SESSION_DATA }})
""")
    if accepted:
        assert "redirect" not in out["result"]
        assert out["session"]["resolved"] is True
    else:
        assert out["result"]["redirect"] == "/challenge?next=%2Fpage"
        assert out["session"]["resolved"] is False
        assert out["session"]["service"] == "site.example"
        assert out["session"]["type"] == "altcha"


@pytest.mark.parametrize("elapsed", [0, 31])
def test_altcha_rejected_post_renders_parent_for_manual_retry_and_keeps_destination(elapsed):
    out = run(f"""
VARIABLES.USE_ANTIBOT = 'altcha'
local issued = issue_challenge("site.example")
issued.time_resolve, issued.original_uri = NOW - {elapsed}, "/page?don't-share=true"
local a = new_plugin(PLUGIN, {{ uri = "/challenge", request_method = "POST", server_name = "site.example" }})
local result = a:access()
if a.ctx.bw.antibot_display_content then a:content() end
emit({{ result = result, render = RENDERS[1], session = SESSION_DATA }})
""")
    assert out["result"]["status"] == "OK"
    assert "redirect" not in out["result"]
    assert out["render"]["name"] == "altcha.html"
    assert out["render"]["data"]["altcha_failed"] is True
    assert out["render"]["data"]["next"] == "/page"
    assert out["session"]["original_uri"] == "/page?don't-share=true"


def test_capjs_iframe_relaxes_only_widget_csp():
    out = run(r"""
ngx.var.arg_capjs_frame = "1"
local a = new_plugin(PLUGIN, { uri = "/challenge" })
a.ctx.bw.antibot_session_data = { type = "capjs" }
a.ctx.bw.antibot_nonce_script, a.ctx.bw.antibot_nonce_style = "s", "t"
a.ctx.bw.antibot_display_content = true
a:header()
emit(ngx.header)
""")
    csp = out["Content-Security-Policy"]
    assert "'unsafe-eval'" in csp and "'wasm-unsafe-eval'" in csp
    assert "worker-src blob: https://widget.example;" in csp
    assert "frame-ancestors 'self';" in csp
    assert "require-trusted-types-for" not in csp


@pytest.mark.parametrize("state", ["other-uri", "no-session", "resolved", "no-nonces", "error"])
def test_header_preserves_existing_csp_when_challenge_not_displayed(state):
    out = run(f"""
local a = new_plugin(PLUGIN, {{ uri = {to_lua('/page' if state == 'other-uri' else '/challenge')} }})
ngx.header['Content-Security-Policy'] = 'existing-policy'
if {to_lua(state != 'no-session')} then
    a.ctx.bw.antibot_session_data = {{ resolved = {to_lua(state == 'resolved')}, original_uri = '//evil.example' }}
end
if {to_lua(state != 'no-nonces')} then a.ctx.bw.antibot_nonce_script, a.ctx.bw.antibot_nonce_style = 's', 't' end
emit({{ result = a:header(), headers = ngx.header }})
""")
    assert out["headers"]["Content-Security-Policy"] == "existing-policy"
    assert "Cache-Control" not in out["headers"]
    if state == "resolved":
        assert out["result"]["redirect"] == "/"


@pytest.mark.parametrize(
    "mode, dest, accept, expected",
    [
        ("navigate", "empty", None, True),
        ("cors", "document", None, True),
        ("cors", "image", "text/html", False),
        (None, None, "text/html,application/xhtml+xml", True),
        (None, None, "*/*", False),
        (None, None, None, False),
    ],
)
def test_navigation_metadata_beats_accept_fallback(mode, dest, accept, expected):
    out = run(f"""
ngx.var.http_sec_fetch_mode = {to_lua(mode)}
ngx.var.http_sec_fetch_dest = {to_lua(dest)}
ngx.var.http_accept = {to_lua(accept)}
emit(new_plugin(PLUGIN):is_navigation_request())
""")
    assert out is expected


@pytest.mark.parametrize(
    "referer, expected",
    [
        (None, "/"),
        ("", "/"),
        ("nonsense", "/"),
        ("https://other.example/deep", "/"),
        ("https://app.example:8443/deep?x=1", "/deep?x=1"),
        ("/relative", "/relative"),
        ("/asset.css", "/"),
        ("//evil.example", "/"),
    ],
)
def test_static_original_uri_uses_only_safe_same_host_document_referer(referer, expected):
    out = run(f"""
local a = new_plugin(PLUGIN, {{ uri = '/app.JS', request_uri = '/app.JS?v=1', http_host = 'app.example:443', http_referer = {to_lua(referer)} }})
emit(a:get_original_uri())
""")
    assert out == expected


@pytest.mark.parametrize(
    "target",
    [
        True,
        [True],
        "",
        "relative",
        "//evil.example",
        "/\\evil.example",
        "/x?u=https://evil.example",
        "/x\r\nLocation:y",
        "/%63hallenge",
        "/a/../challenge",
        "/challenge#x",
    ],
)
def test_unsafe_success_target_logs_warning_and_falls_back_without_echoing_value(target):
    out = run(f"""
VARIABLES.ANTIBOT_SUCCESS_URI = {to_lua(target)}
local a = new_plugin(PLUGIN)
a.session_data = {{ original_uri = '/deep?x=1' }}
emit({{ target = a:resolve_redirect_target({{ next = {{ '/other?secret=drop', '/ignored' }} }}), logs = LOGS }})
""")
    assert out["target"] == "/other"
    if target == "":
        assert out["logs"] == {}
    else:
        assert out["logs"] == [["WARN", "ignoring unsafe ANTIBOT_SUCCESS_URI, redirecting to the original destination instead"]]


@pytest.mark.parametrize("target", ["/done", "/done/", "/one/./two", "/one/../two", "/done?x=1"])
def test_safe_success_uri_overrides_posted_and_session_destinations(target):
    out = run(f"""
VARIABLES.ANTIBOT_SUCCESS_URI = {to_lua(target)}
local a = new_plugin(PLUGIN)
a.session_data = {{ original_uri = '/session' }}
emit(a:resolve_redirect_target({{ next = '/posted' }}))
""")
    assert out == target


@pytest.mark.parametrize(
    "country, global_ip, only, ignore, expected",
    [
        ("fr", True, "", "FR", True),
        ("US", True, "FR", "", True),
        ("FR", True, "FR", "", False),
        (None, True, "FR", "", False),
        (None, False, "FR", "", True),
        (None, False, "", "FR", False),
        ("FR", True, "", "", False),
    ],
)
def test_country_ignore_and_only_filters(country, global_ip, only, ignore, expected):
    out = run(f"""
COUNTRY = {to_lua(country)}
VARIABLES.ANTIBOT_ONLY_COUNTRY, VARIABLES.ANTIBOT_IGNORE_COUNTRY = {to_lua(only)}, {to_lua(ignore)}
local a = new_plugin(PLUGIN, {{ ip_is_global = {to_lua(global_ip)} }})
local ok, reason = a:is_ignored('COUNTRY')
emit({{ ok = ok, reason = reason, logs = LOGS }})
""")
    assert out["ok"] is expected
    assert (out["reason"] != "ko") is expected
    if country is None and global_ip:
        assert "can't get country" in out["logs"][0][1]


@pytest.mark.parametrize(
    "case, expected", [("ip", "ip"), ("rdns", "rDNS .example.test"), ("asn", "ASN 64500"), ("unconfirmed", "ko"), ("local", "ko"), ("lookup-failure", "ko")]
)
def test_ip_ignore_requires_network_match_confirmed_rdns_or_asn(case, expected):
    out = run(f"""
local case = {to_lua(case)}
if case == 'ip' then VARIABLES.ANTIBOT_IGNORE_IP = '1.2.3.4' end
VARIABLES.ANTIBOT_IGNORE_RDNS = '.example.test'
VARIABLES.ANTIBOT_IGNORE_ASN = '64500'
RDNS = case ~= 'lookup-failure' and {{ 'crawler.example.test' }} or nil
FCRDNS = case == 'rdns'
ASN = case == 'asn' and 64500 or nil
local a = new_plugin(PLUGIN, {{ ip_is_global = case ~= 'local' }})
local ok, reason = a:is_ignored('IP')
emit({{ ok = ok, reason = reason, logs = LOGS }})
""")
    assert out["ok"] is (expected != "ko")
    assert out["reason"] == expected
    if case == "lookup-failure":
        assert any("error while getting rdns" in msg for _, msg in out["logs"])


def test_ip_matcher_reuse_is_limited_to_identical_settings_and_checks_every_client():
    setup = """
local ipmatcher = package.loaded["resty.ipmatcher"]
local build = ipmatcher.new
local builds, splits = 0, 0
local gmatch = string.gmatch
string.gmatch = function(value, pattern)
    if value == VARIABLES.ANTIBOT_IGNORE_IP then splits = splits + 1 end
    return gmatch(value, pattern)
end
ipmatcher.new = function(ips)
    builds = builds + 1
    return build(ips)
end
"""
    out = run(
        """
local function check(service, setting, ip)
    VARIABLES.ANTIBOT_IGNORE_IP = setting
    local a = new_plugin(PLUGIN, { server_name = service, remote_addr = ip })
    local _, reason = a:is_ignored_ip()
    return reason
end
local answers = {
    check("one.test", "10.0.0.0/8", "10.1.1.1"),
    check("one.test", "10.0.0.0/8", "192.168.1.1"),
    check("two.test", "192.168.0.0/16", "10.1.1.1"),
    check("one.test", "10.0.0.0/8", "10.2.2.2"),
    check("one.test", "192.168.0.0/16", "10.1.1.1"),
    check("one.test", "broken", "10.1.1.1"),
    check("one.test", "broken", "10.1.1.1"),
}
emit({ answers = answers, builds = builds, splits = splits })
""",
        setup,
    )
    assert out["answers"] == ["ip", "ko", "ko", "ip", "ko", "invalid address broken", "invalid address broken"]
    assert (out["builds"], out["splits"]) == (4, 4)


@pytest.mark.parametrize("network, client, error", [("broken", "1.2.3.4", "invalid address broken"), ("1.2.3.4", "broken", "invalid client address")])
def test_ip_matcher_errors_are_reported_without_ignoring_client(network, client, error):
    out = run(f"""
VARIABLES.ANTIBOT_IGNORE_IP = {to_lua(network)}
local a = new_plugin(PLUGIN, {{ remote_addr = {to_lua(client)} }})
local ok, reason = a:is_ignored_ip()
emit({{ ok = ok, reason = reason }})
""")
    assert "ok" not in out
    assert out["reason"] == error


@pytest.mark.parametrize("agent, ignored", [("trusted-client", True), ("other-client", False)])
def test_user_agent_ignore_dispatch(agent, ignored):
    out = run(f"""
VARIABLES.ANTIBOT_IGNORE_USER_AGENT = '^trusted'
local a = new_plugin(PLUGIN, {{ http_user_agent = {to_lua(agent)} }})
local ok, reason = a:is_ignored('UA')
local unknown, err = a:is_ignored('OTHER')
emit({{ ok = ok, reason = reason, unknown = unknown, err = err }})
""")
    assert out["ok"] is ignored
    assert out["reason"] == ("UA ^trusted" if ignored else "ko")
    assert out["unknown"] is False
    assert out["err"] == "unknown kind OTHER"
