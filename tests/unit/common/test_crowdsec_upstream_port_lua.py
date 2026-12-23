"""Fixes ported from crowdsecurity/lua-cs-bouncer into the vendored CrowdSec bouncer, one test per fix.

The vendored bouncer was copied from upstream 175231e1 (#86). Each test names the upstream pull request it
covers and runs the real files under plain Lua with OpenResty faked at its boundary, through the harnesses
of the live, stream, config and control coverage tests.

``CROWDSEC_PORT_ROOT`` points the whole module at another checkout (or an unpacked ``git archive`` of the
tree before the port), which is how the tests were shown to fail against the unported code.
"""

import json
import os
from pathlib import Path

import pytest
from _lua_state_helpers import LUA, to_lua  # type: ignore

import test_crowdsec_bouncer_live_coverage_lua as live  # type: ignore
import test_crowdsec_bouncer_stream_coverage_lua as stream  # type: ignore
import test_crowdsec_control_coverage_lua as control  # type: ignore
import test_crowdsec_lib_helpers_coverage_lua as helpers  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

ROOT = Path(os.environ.get("CROWDSEC_PORT_ROOT", Path(__file__).resolve().parents[3]))
live.ROOT = stream.ROOT = helpers.ROOT = ROOT
control.CONTROL = ROOT / "src/common/core/crowdsec/control.lua"

IP = live.IP
ESCAPE_URI = r"""
ngx.escape_uri = function(s) return (s:gsub('[^%w_.~-]', function(c) return string.format('%%%02X', c:byte()) end)) end
"""
# ngx.ssl stands in for the OpenSSL parsers: the "cdata" is the PEM text, tagged so a test can tell cert from key
NGX_SSL = r"""
package.loaded['ngx.ssl'] = {
    parse_pem_cert = function(pem) if pem:find('UNPARSABLE', 1, true) then return nil, 'bad pem' end return 'CERT:' .. pem end,
    parse_pem_priv_key = function(pem) if pem:find('UNPARSABLE', 1, true) then return nil, 'bad pem' end return 'KEY:' .. pem end,
}
"""


def tls_files(tmp_path, cert="CERT-PEM", key="KEY-PEM"):
    (tmp_path / "client.crt").write_text(cert)
    (tmp_path / "client.key").write_text(key)
    return {"USE_TLS_AUTH": "true", "TLS_CLIENT_CERT": str(tmp_path / "client.crt"), "TLS_CLIENT_KEY": str(tmp_path / "client.key")}


# --- #107: trailing slash on API_URL -------------------------------------------------------------------------


def test_107_trailing_slash_of_the_api_url_is_removed(tmp_path):
    out = live.run(tmp_path, "result({a=allow()})", conf={"API_URL": "http://lapi:8080//"})
    assert out["requests"][0]["uri"] == "http://lapi:8080/v1/decisions?ip=192.0.2.7"


# --- #116: default for CACHE_EXPIRATION ---------------------------------------------------------------------


def test_116_cache_expiration_has_a_default(tmp_path):
    out = helpers.config(tmp_path, "API_URL=http://lapi:8080\n")
    assert out["conf"]["CACHE_EXPIRATION"] == 1


# --- #143: scenario filters ----------------------------------------------------------------------------------

FILTERS = {"SCENARIOS_CONTAINING": "http-,wordpress", "SCENARIOS_NOT_CONTAINING": "ssh-bf"}
ENCODED = "&scenarios_containing=http-%2Cwordpress&scenarios_not_containing=ssh-bf"


def test_143_filters_are_sent_on_the_stream_query(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", conf=FILTERS, setup=ESCAPE_URI)
    assert out[0]["link"] == "https://lapi.example/v1/decisions/stream?startup=true" + ENCODED


def test_143_filters_are_sent_on_the_live_query(tmp_path):
    out = live.run(tmp_path, "result({a=allow()})", conf=FILTERS, setup=ESCAPE_URI)
    assert out["requests"][0]["uri"] == "http://lapi:8080/v1/decisions?ip=192.0.2.7" + ENCODED


def test_143_filters_are_sent_when_an_ip_is_refreshed(tmp_path):
    out = live.run(tmp_path, "local r,e,s=b.RefreshIp({ip='192.0.2.7'}); result({r=r,e=e,s=s})", conf=FILTERS, setup=ESCAPE_URI)
    assert out["requests"][0]["uri"] == "http://lapi:8080/v1/decisions?ip=192.0.2.7&contains=true" + ENCODED


def test_143_no_filter_leaves_the_queries_as_they_were(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", setup=ESCAPE_URI)
    assert out[0]["link"] == "https://lapi.example/v1/decisions/stream?startup=true"
    out = live.run(tmp_path, "result({a=allow()})", setup=ESCAPE_URI)
    assert out["requests"][0]["uri"] == "http://lapi:8080/v1/decisions?ip=192.0.2.7"


def test_143_filters_change_the_cache_fingerprint_only_when_set(tmp_path):
    body = """
assert(boot())
local cp = require('crowdsec.cache_partition')
local base = {API_URL='https://lapi.example/', API_KEY='k', BOUNCING_ON_TYPE='all', FALLBACK_REMEDIATION='ban', MODE='stream', CACHE_EXPIRATION=30}
local function with(extra) local c = {} for k, v in pairs(base) do c[k] = v end for k, v in pairs(extra) do c[k] = v end return c end
-- what the fingerprint was before the filters existed
local legacy = cp.hash(json.encode({cp.normalize(base.API_URL), cp.hash(base.API_KEY), 'all', 'ban', 'stream', 30}))
emit({
    unfiltered_is_unchanged = cp.fingerprint(base) == legacy and cp.fingerprint(with({SCENARIOS_CONTAINING='', SCENARIOS_NOT_CONTAINING=''})) == legacy,
    containing_differs = cp.fingerprint(with({SCENARIOS_CONTAINING='ssh'})) ~= legacy,
    not_containing_differs = cp.fingerprint(with({SCENARIOS_NOT_CONTAINING='ssh'})) ~= legacy,
    the_two_are_not_interchangeable = cp.fingerprint(with({SCENARIOS_CONTAINING='ssh'})) ~= cp.fingerprint(with({SCENARIOS_NOT_CONTAINING='ssh'})),
})
"""
    assert stream.run(tmp_path, body) == {
        "unfiltered_is_unchanged": True,
        "containing_differs": True,
        "not_containing_differs": True,
        "the_two_are_not_interchangeable": True,
    }


def test_143_services_on_one_local_api_with_different_filters_do_not_share_decisions(tmp_path):
    body = """
assert(boot())
local cp = require('crowdsec.cache_partition')
local function content(containing, not_containing)
    return 'API_URL=https://lapi.example/\\nSCENARIOS_CONTAINING=' .. containing .. '\\nSCENARIOS_NOT_CONTAINING=' .. not_containing .. '\\nAPPSEC_URL=http://appsec\\n'
end
local plain = cp.api_url('API_URL=https://lapi.example/\\nAPPSEC_URL=http://appsec\\n')
local ssh, ssh_again, http, slash = cp.api_url(content('', 'ssh-bf')), cp.api_url(content('', 'ssh-bf')), cp.api_url(content('http-', '')), cp.api_url(content('', 'crowdsecurity/'))
local prefixes, count = cp.prefixes({plain, ssh, http})
local conf = {API_URL = 'https://lapi.example', BOUNCING_ON_TYPE = 'all', FALLBACK_REMEDIATION = 'ban', MODE = 'stream', CACHE_EXPIRATION = 1}
local filtered = {API_URL = 'https://lapi.example/', SCENARIOS_NOT_CONTAINING = 'ssh-bf', BOUNCING_ON_TYPE = 'all', FALLBACK_REMEDIATION = 'ban', MODE = 'stream', CACHE_EXPIRATION = 1}
local fingerprints = cp.fingerprints({conf, filtered})
emit({
    plain_is_the_bare_url = plain == 'https://lapi.example/',
    plain_prefix_unchanged = prefixes[plain] == cp.prefix_for('https://lapi.example'),
    three_namespaces = count == 3 and prefixes[plain] ~= prefixes[ssh] and prefixes[ssh] ~= prefixes[http] and prefixes[plain] ~= prefixes[http],
    same_filters_same_namespace = ssh == ssh_again and cp.prefixes({ssh, ssh_again}) ~= nil,
    trailing_slash_in_a_filter_survives = cp.normalize(slash) == slash,
    fingerprints_follow_the_same_key = fingerprints[cp.normalize(ssh)] ~= nil and fingerprints[cp.normalize(plain)] ~= nil,
    no_api_no_namespace = cp.api_url('SCENARIOS_CONTAINING=x\\n') == '',
})
"""
    out = stream.run(tmp_path, body)
    assert all(out.values()), out


# --- #158: STREAM_REQUEST_TIMEOUT --------------------------------------------------------------------------


def test_158_stream_query_uses_the_stream_timeout_and_live_queries_the_request_timeout(tmp_path):
    conf = {"STREAM_REQUEST_TIMEOUT": 7000, "REQUEST_TIMEOUT": 300}
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", conf=conf)
    assert out[0]["timeout"] == 7000
    out = stream.run(tmp_path, "assert(boot()); b.allowIp('192.0.2.1'); emit(REQUESTS)", conf={**conf, "MODE": "live"})
    assert out[0]["timeout"] == 300


# --- #127: sub-second durations -----------------------------------------------------------------------------


def test_127_durations_below_a_second_are_decisions_not_a_broken_response(tmp_path):
    body = """
assert(boot())
local duration = require('crowdsec.lib.decision_cache').duration
stream({decision(7, nil, nil, nil, '632.5ms')}); poll()
local before = allowed(); NOW = NOW + 1
emit({
    ms = duration('632.5ms'), mixed = duration('1h2m3.5s'), full = duration('1m1s500ms'), micro = duration('2500\\194\\181s'), nano = duration('5ns'), tiny = duration('0.0000001s'),
    banned_then_expired = {before.allowed, allowed().allowed}, last_error = b.ConnectionInfo().last_sync_error,
    rejected = {duration('1s2m'), duration('1h1h'), duration('5'), duration(''), duration('0s'), duration('1.5.5s'), duration('1x'), duration('ms')},
})
"""
    out = stream.run(tmp_path, body)
    assert out["ms"] == 0.6325 and out["mixed"] == 3723.5 and out["full"] == 61.5
    assert out["micro"] == pytest.approx(0.0025) and out["nano"] == 0.001 and out["tiny"] == 0.001
    assert out["banned_then_expired"] == [False, True] and "last_error" not in out
    assert out["rejected"] == {}


# --- #126: mTLS to the Local API ----------------------------------------------------------------------------


# resty.http connection stand-in for the client-certificate path: records the socket calls, answers one empty list
MTLS_HTTP = r"""
TLS_CALLS = {}
package.loaded['resty.http'].new = function()
    local obj = {}
    obj.sock = {
        setclientcert = function(_, cert, key) TLS_CALLS[#TLS_CALLS+1] = {step='cert', cert=cert, key=key} return true end,
        sslhandshake = function(_, session, name, verify) TLS_CALLS[#TLS_CALLS+1] = {step='handshake', name=name, verify=verify} return true end,
    }
    function obj.set_timeout() end
    function obj.set_timeouts() end
    function obj.parse_uri(_, link)
        local scheme, host, port, path = link:match('^(%w+)://([^:/]+):?(%d*)(/[^?]*)')
        return {scheme, host, tonumber(port) or 443, path, link:match('%?(.*)$') or ''}
    end
    function obj.connect(_, opts) TLS_CALLS[#TLS_CALLS+1] = {step='connect', scheme=opts.scheme, host=opts.host, port=opts.port} return true end
    function obj.request(_, opts)
        TLS_CALLS[#TLS_CALLS+1] = {step='request', path=opts.path, query=opts.query, headers=opts.headers}
        return {status=200, headers={}, read_body=function() return '[]' end}
    end
    function obj.close() end
    function obj.request_uri() error('request_uri must not be used with a client certificate') end
    return obj
end
"""


def mtls_calls(out):
    return out["calls"]


def test_126_local_api_requests_present_the_client_certificate_and_no_api_key(tmp_path):
    conf = {**tls_files(tmp_path), "API_URL": "https://lapi:8443"}
    out = live.run(tmp_path, "local a = allow(); local h = b.Health(); result({a=a,h=h,calls=TLS_CALLS})", conf=conf, setup=NGX_SSL + MTLS_HTTP)
    calls = out["calls"]
    assert [call["step"] for call in calls] == ["connect", "cert", "handshake", "request"] * 2
    assert calls[0] == {"step": "connect", "scheme": "http", "host": "lapi", "port": 8443}
    assert calls[1]["cert"] == "CERT:CERT-PEM" and calls[1]["key"] == "KEY:KEY-PEM"
    assert calls[2] == {"step": "handshake", "name": "lapi", "verify": True}
    assert calls[3]["path"] == "/v1/decisions" and calls[3]["query"] == "ip=192.0.2.7"
    assert all("x-api-key" not in call["headers"] for call in calls if call["step"] == "request")
    assert out["a"]["2"] == "allow"


def test_126_the_server_certificate_is_verified_unless_the_api_switch_is_off(tmp_path):
    for api_verify, expected in (("true", True), ("false", False)):
        conf = {**tls_files(tmp_path), "API_URL": "https://lapi:8443", "API_SSL_VERIFY": api_verify}
        out = live.run(tmp_path, "allow(); result({calls=TLS_CALLS})", conf=conf, setup=NGX_SSL + MTLS_HTTP)
        assert out["calls"][2]["verify"] is expected


def test_126_a_plain_http_local_api_cannot_carry_a_client_certificate(tmp_path):
    out = live.run(tmp_path, "result({a=allow(),calls=TLS_CALLS,info=b.ConnectionInfo()})", conf=tls_files(tmp_path), setup=NGX_SSL + MTLS_HTTP)
    assert out["calls"] == {} and out["a"]["2"] == "allow"
    assert out["info"]["last_sync_error"] == "Local API request failed"


@pytest.mark.parametrize(
    "breakage,expected",
    [
        ("sock.sslhandshake = function() return nil, 'certificate verify failed' end", "certificate verify failed"),
        ("sock.setclientcert = function() return nil, 'bad key' end", "could not set the client certificate: bad key"),
        ("sock.setclientcert = nil", "cannot use an SSL client certificate without mTLS support"),
    ],
)
def test_126_a_failed_client_certificate_connection_is_closed_and_reported(tmp_path, breakage, expected):
    conf = {**tls_files(tmp_path), "API_URL": "https://lapi:8443"}
    wrap = f"""
local make = package.loaded['resty.http'].new
package.loaded['resty.http'].new = function()
    local obj = make()
    local sock = obj.sock
    {breakage}
    local close = obj.close
    obj.close = function() CLOSES = (CLOSES or 0) + 1 end
    return obj
end
"""
    out = live.run(tmp_path, "result({a=allow(),info=b.ConnectionInfo(),closes=CLOSES,calls=TLS_CALLS})", conf=conf, setup=NGX_SSL + MTLS_HTTP + wrap)
    assert out["info"]["last_sync_error"] == "Local API request failed" and out["closes"] >= 1
    assert all(call["step"] != "request" for call in out["calls"])
    assert any(expected in message for _, message in out["logs"])


def test_126_stream_requests_present_the_client_certificate(tmp_path):
    conf = {**tls_files(tmp_path), "API_URL": "https://lapi.example"}
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(TLS_CALLS)", conf=conf, setup=NGX_SSL + MTLS_HTTP)
    assert [call["step"] for call in out] == ["connect", "cert", "handshake", "request"]
    assert out[3]["query"] == "startup=true" and "x-api-key" not in out[3]["headers"]


UNUSABLE_MATERIAL = [
    ({"TLS_CLIENT_CERT": ""}, "TLS_CLIENT_CERT path is required when USE_TLS_AUTH is enabled"),
    ({"TLS_CLIENT_KEY": ""}, "TLS_CLIENT_KEY path is required when USE_TLS_AUTH is enabled"),
    ({"TLS_CLIENT_CERT": "/nonexistent/client.crt"}, "Failed to open client certificate /nonexistent/client.crt"),
    ({"TLS_CLIENT_KEY": "/nonexistent/client.key"}, "Failed to open client private key /nonexistent/client.key"),
    ({"CERT_CONTENT": "UNPARSABLE"}, "Failed to parse client certificate"),
    ({"KEY_CONTENT": "UNPARSABLE"}, "Failed to parse client private key"),
]
APPSEC_BAN = "APPSEC_STATUS=403; APPSEC_BODY=json.encode({action='ban'})"
INIT_ONLY = "local ok, err = b.init(CONF_PATH, 'unit-agent', 'live|', 'fingerprint'); "


def unusable_conf(tmp_path, conf):
    conf = dict(conf)
    files = tls_files(tmp_path, cert=conf.pop("CERT_CONTENT", "CERT-PEM"), key=conf.pop("KEY_CONTENT", "KEY-PEM"))
    return {**files, **conf}


def uris(out):
    return [request["uri"] for request in (out["requests"] or [])]


def appsec_uris(out):
    return [uri for uri in uris(out) if "appsec" in uri]


def tls_errors(out):
    return [message for level, message in out["logs"] if level == 4 and "TLS client authentication" in message]


@pytest.mark.parametrize("conf,error", UNUSABLE_MATERIAL)
def test_126_unusable_material_disables_the_local_api_side_only(tmp_path, conf, error):
    """Item 3: the Local API requests fail like an unreachable Local API and never use the API key; AppSec still checks."""
    out = live.run(
        tmp_path,
        INIT_ONLY + "local a = allow(); result({ok=ok,err=err,a=a,info=b.ConnectionInfo()})",
        conf={**unusable_conf(tmp_path, conf), "APPSEC_URL": "http://appsec:7422"},
        setup=NGX_SSL + APPSEC_BAN,
        initialize=False,
    )
    assert out["ok"] is True and "err" not in out
    # AppSec answered and its ban is enforced
    assert out["a"]["2"] == "denied" and out["a"]["4"]["source"] == "appsec"
    # no Local API request at all (so none with the API key), nothing sent with a certificate
    assert uris(out) == ["http://appsec:7422"]
    assert out["info"]["last_sync_error"] == "Local API request failed"
    # logged once, at error level, with the reason and the configuration it belongs to
    (logged,) = tls_errors(out)
    assert error in logged and "bouncer.conf" in logged


@pytest.mark.parametrize("conf,error", UNUSABLE_MATERIAL[:2])
def test_126_unusable_material_treats_the_local_api_like_an_unreachable_one(tmp_path, conf, error):
    unreachable = live.run(tmp_path, "result({a=allow()})", setup="LAPI_DOWN=true")
    out = live.run(tmp_path, INIT_ONLY + "result({a=allow()})", conf=unusable_conf(tmp_path, conf), setup=NGX_SSL, initialize=False)
    assert out["a"]["1"] == unreachable["a"]["1"] and out["a"]["2"] == unreachable["a"]["2"] == "allow"
    assert uris(out) == []


def test_126_an_appsec_only_service_does_not_load_the_client_certificate(tmp_path):
    conf = {**tls_files(tmp_path), "TLS_CLIENT_CERT": "/nonexistent/client.crt", "API_URL": "", "APPSEC_URL": "http://appsec:7422"}
    out = live.run(
        tmp_path,
        INIT_ONLY + "result({ok=ok,a=allow()})",
        conf=conf,
        setup=NGX_SSL + APPSEC_BAN,
        initialize=False,
    )
    assert out["ok"] is True and out["a"]["2"] == "denied" and tls_errors(out) == []
    assert not any("/nonexistent/client.crt" in message for _, message in out["logs"])


def test_126_the_stream_poller_of_an_unusable_certificate_fails_without_the_api_key(tmp_path):
    out = stream.run(
        tmp_path,
        "assert(boot()); stream({}); poll(); emit({requests=#REQUESTS, error=b.ConnectionInfo().last_sync_error})",
        conf={**tls_files(tmp_path), "TLS_CLIENT_CERT": "/nonexistent/client.crt"},
        setup=NGX_SSL,
    )
    assert out == {"requests": 0, "error": "Local API request failed"}


def control_call(conf_lua):
    script = control.BASE_LUA + f"CONTROL_PATH={to_lua(str(control.CONTROL))}\nREPLIES={{{{body='[]'}}}}\n" + control.HARNESS + conf_lua
    return control.last_json(
        control.run_lua(script + "\nlocal result, err, status = control.run(conf, nil, 'decisions', {ip='192.0.2.1'}); emit({status=status, calls=calls})")
    )


def test_126_management_requests_use_the_client_certificate():
    tls_setup = "package.loaded['crowdsec.tls_client'] = dofile(" + to_lua(str(ROOT / "src/common/core/crowdsec/tls_client.lua")) + ")\n" + MTLS_HTTP + """
local make = package.loaded['resty.http'].new
package.loaded['resty.http'].new = function()
    local obj, sent = make(), false
    local request = obj.request
    obj.request = function(self, opts)
        request(self, opts)
        return {status = 200, headers = {}, body_reader = function() if sent then return nil end sent = true return '[]' end}
    end
    return obj
end
""" + "conf.USE_TLS_AUTH = true; conf.TLS_CLIENT_CERT_PARSED = 'CERT'; conf.TLS_CLIENT_KEY_PARSED = 'KEY'; conf.API_URL = 'https://lapi.example:8443'\n"
    script = control.BASE_LUA + f"CONTROL_PATH={to_lua(str(control.CONTROL))}\nREPLIES={{{{body='[]'}}}}\n" + control.HARNESS + tls_setup
    script += "\nlocal result, err, status = control.run(conf, nil, 'decisions', {ip='192.0.2.1'}); emit({status=status, err=err, calls=TLS_CALLS})"
    out = control.last_json(control.run_lua(script))
    assert [call["step"] for call in out["calls"]] == ["connect", "cert", "handshake", "request"]
    assert out["calls"][1]["cert"] == "CERT" and out["calls"][1]["key"] == "KEY"
    assert "X-Api-Key" not in out["calls"][3]["headers"]


def test_126_management_requests_refuse_an_unusable_client_certificate():
    out = control_call("conf.USE_TLS_AUTH = true; conf.API_URL = 'https://lapi.example:8443'")
    assert out["status"] is not None and out["calls"] == {}


# --- API_SSL_VERIFY (BunkerWeb) -----------------------------------------------------------------------------


def test_api_verification_has_its_own_switch_and_appsec_keeps_ssl_verify(tmp_path):
    conf = {"API_SSL_VERIFY": "false", "SSL_VERIFY": "true", "APPSEC_URL": "http://appsec:7422"}
    out = live.run(tmp_path, "result({a=allow()})", conf=conf)
    lapi, appsec = out["requests"][0]["opts"], out["requests"][-1]["opts"]
    assert lapi["ssl_verify"] is False and appsec["ssl_verify"] is True


@pytest.mark.parametrize("api,shared,expected", [(None, "false", False), (None, "true", True), ("true", "false", True), ("false", "true", False)])
def test_api_verification_follows_ssl_verify_when_not_configured(tmp_path, api, shared, expected):
    conf = {"SSL_VERIFY": shared, **({"API_SSL_VERIFY": api} if api else {})}
    out = live.run(tmp_path, "result({a=allow()})", conf=conf)
    assert out["requests"][0]["opts"]["ssl_verify"] is expected


@pytest.mark.parametrize(
    "conf,expected",
    [
        ({"SSL_VERIFY": "false"}, False),  # default install: CROWDSEC_API_SSL_VERIFY empty, CROWDSEC_APPSEC_SSL_VERIFY=no
        ({"SSL_VERIFY": "true"}, True),  # CROWDSEC_APPSEC_SSL_VERIFY=yes
        ({"SSL_VERIFY": "false", "API_SSL_VERIFY": "true"}, True),
        ({"SSL_VERIFY": "true", "API_SSL_VERIFY": "false"}, False),
    ],
)
def test_api_verification_resolution_matches_the_rendered_configuration(tmp_path, conf, expected):
    out = live.run(tmp_path, "result({a=allow()})", conf=conf)
    assert out["requests"][0]["opts"]["ssl_verify"] is expected


def test_a_configuration_without_the_api_key_leaves_it_unset(tmp_path):
    assert "API_SSL_VERIFY" not in helpers.config(tmp_path, "API_URL=x\nSSL_VERIFY=false\n")["conf"]


def test_control_requests_follow_the_api_switch():
    assert control_call("conf.MANAGEMENT_SSL_VERIFY = false")["calls"][0]["ssl_verify"] is False
    assert control_call("")["calls"][0]["ssl_verify"] is True


# --- config parser ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("key,default", [("USE_TLS_AUTH", "false"), ("APPSEC_DROP_UNREADABLE_BODY", "false"), ("API_SSL_VERIFY", "true")])
def test_new_boolean_keys_reject_other_values(tmp_path, key, default):
    out = helpers.config(tmp_path, f"{key}=maybe\n")
    assert out["conf"][key] == default


def test_new_keys_are_read_and_default_to_off(tmp_path):
    out = helpers.config(tmp_path, "SCENARIOS_CONTAINING=a,b\nSCENARIOS_NOT_CONTAINING=c\nTLS_CLIENT_CERT=/c.crt\nUSE_TLS_AUTH=true\n")
    conf = out["conf"]
    assert (conf["SCENARIOS_CONTAINING"], conf["SCENARIOS_NOT_CONTAINING"], conf["TLS_CLIENT_CERT"], conf["USE_TLS_AUTH"]) == ("a,b", "c", "/c.crt", "true")
    empty = helpers.config(tmp_path, "API_URL=x\n")["conf"]
    assert empty["SCENARIOS_CONTAINING"] == empty["SCENARIOS_NOT_CONTAINING"] == empty["TLS_CLIENT_CERT"] == "" and empty["USE_TLS_AUTH"] == "false"
    assert "unsupported configuration" not in json.dumps(out["logs"])


# --- #140: transfer-encoding ------------------------------------------------------------------------------


def appsec(tmp_path, setup, conf=None, body="result({a=allow()})"):
    return live.run(tmp_path, body, conf={"APPSEC_URL": "http://appsec:7422", **(conf or {})}, setup=setup)


def test_140_transfer_encoding_is_not_forwarded_with_the_decoded_body(tmp_path):
    out = appsec(tmp_path, "BODY='payload'; ngx.req.get_headers = function() return {['transfer-encoding']='chunked'} end")
    headers = out["requests"][-1]["opts"]["headers"]
    assert "transfer-encoding" not in headers and headers["x-crowdsec-appsec-transfer-encoding"] == "chunked"
    assert headers["content-length"] == "7"


def test_140_a_request_without_transfer_encoding_gets_no_such_header(tmp_path):
    out = appsec(tmp_path, "BODY='payload'")
    assert "x-crowdsec-appsec-transfer-encoding" not in out["requests"][-1]["opts"]["headers"]


# --- #154: the body is streamed to the AppSec -----------------------------------------------------------------


def test_154_a_file_backed_body_is_streamed_in_chunks_and_announced_by_its_size(tmp_path):
    payload = b"abcdefghij" * 25600  # 256000 bytes: four chunks of 64 KiB at most
    (tmp_path / "body").write_bytes(payload)
    setup = "BODY_FILE=" + to_lua(str(tmp_path / "body")) + "; ngx.req.get_headers = function() return {['content-length']='1'} end"
    out = appsec(tmp_path, setup)
    request = out["requests"][-1]["opts"]
    assert request["streamed_chunks"] == 4 and request["method"] == "POST"
    assert request["headers"]["content-length"] == str(len(payload))
    assert request["body"] == payload.decode()


def test_154_the_body_file_is_read_in_binary_mode(tmp_path):
    (tmp_path / "body").write_bytes(b"a\r\nb\x00c")
    out = appsec(tmp_path, f"BODY_FILE={to_lua(str(tmp_path / 'body'))}")
    assert out["requests"][-1]["opts"]["headers"]["content-length"] == "6"


def test_154_a_body_file_that_cannot_be_opened_is_sent_as_a_bodyless_request(tmp_path):
    out = appsec(tmp_path, "BODY_FILE='/nonexistent/body'")
    request = out["requests"][-1]["opts"]
    assert request["method"] == "GET" and "body" not in request and out["a"]["2"] == "allow"
    assert any("failed to open request body file" in message for _, message in out["logs"])


def test_154_the_body_file_is_closed_once_the_request_is_done(tmp_path):
    (tmp_path / "body").write_bytes(b"x" * 10)
    out = appsec(
        tmp_path,
        f"BODY_FILE={to_lua(str(tmp_path / 'body'))}; local real = io.open; OPEN = 0; "
        "io.open = function(path, mode) local fh = real(path, mode); if fh and path:find('/body', 1, true) then OPEN = OPEN + 1 "
        "local close = fh.close; return setmetatable({close = function(self) OPEN = OPEN - 1; return close(fh) end, "
        "seek = function(_, ...) return fh:seek(...) end, read = function(_, ...) return fh:read(...) end}, {}) end return fh end",
        body="result({a=allow(),open=OPEN})",
    )
    assert out["open"] == 0


# --- #141 and #163: unreadable bodies ---------------------------------------------------------------------------

UNREADABLE = "ngx.config = {ngx_lua_version = 10026}; HTTP_VERSION = 2; ngx.var.request_method = 'POST'"


def test_141_an_unreadable_body_is_dropped_when_the_option_is_on(tmp_path):
    out = appsec(tmp_path, UNREADABLE, conf={"APPSEC_DROP_UNREADABLE_BODY": "true"}, body="result({a=allow(),info=b.ConnectionInfo()})")
    assert out["a"]["1"] is True and out["a"]["2"] == "denied" and out["a"]["3"] is True
    assert out["a"]["4"]["source"] == "failure_policy"
    assert all("appsec" not in request["uri"] for request in out["requests"]) and not out["requests"] == {}


def counting_open(path_part, seek_failure=None):
    """Lua setup: io.open of the body file hands out a proxy that counts open handles and can fail one seek mode."""
    return (
        f"local real = io.open; OPEN = 0; io.open = function(path, mode) local fh, open_err, open_errno = real(path, mode); if fh and path:find({to_lua(path_part)}, 1, true) then OPEN = OPEN + 1 "
        "local close = fh.close; return setmetatable({close = function(self) OPEN = OPEN - 1; return close(fh) end, "
        f"seek = function(_, mode, ...) if mode == {to_lua(seek_failure)} then return nil, 'seek failed' end return fh:seek(mode, ...) end, "
        "read = function(_, ...) return fh:read(...) end}, {}) end return fh, open_err, open_errno end"
    )


@pytest.mark.parametrize("failure", ["open", "size", "rewind"])
def test_141_a_body_file_that_cannot_be_read_is_unreadable_and_dropped_when_the_option_is_on(tmp_path, failure):
    (tmp_path / "body").write_bytes(b"x" * 10)
    path = "/nonexistent/body" if failure == "open" else str(tmp_path / "body")
    setup = f"BODY_FILE={to_lua(path)}; " + counting_open("/body", {"size": "end", "rewind": "set"}.get(failure))
    out = appsec(tmp_path, setup, conf={"APPSEC_DROP_UNREADABLE_BODY": "true"}, body="result({a=allow(),open=OPEN})")
    assert out["a"]["2"] == "denied" and out["a"]["3"] is True and out["a"]["4"]["source"] == "failure_policy"
    assert appsec_uris(out) == [] and out["open"] == 0


@pytest.mark.parametrize("failure", ["open", "size", "rewind"])
def test_141_a_body_file_that_cannot_be_read_goes_through_when_the_option_is_off(tmp_path, failure):
    (tmp_path / "body").write_bytes(b"x" * 10)
    path = "/nonexistent/body" if failure == "open" else str(tmp_path / "body")
    setup = f"BODY_FILE={to_lua(path)}; " + counting_open("/body", {"size": "end", "rewind": "set"}.get(failure))
    out = appsec(tmp_path, setup, conf={"APPSEC_DROP_UNREADABLE_BODY": "false"}, body="result({a=allow(),open=OPEN})")
    assert out["a"]["2"] == "allow" and appsec_uris(out) == ["http://appsec:7422"] and out["open"] == 0


def test_141_an_unreadable_body_goes_through_without_it_when_the_option_is_off(tmp_path):
    out = appsec(tmp_path, UNREADABLE, conf={"APPSEC_DROP_UNREADABLE_BODY": "false"})
    request = out["requests"][-1]
    assert request["uri"] == "http://appsec:7422" and request["opts"]["method"] == "GET" and out["a"]["2"] == "allow"


def test_141_a_request_that_cannot_have_a_body_is_not_dropped(tmp_path):
    out = appsec(tmp_path, UNREADABLE.replace("'POST'", "'GET'"), conf={"APPSEC_DROP_UNREADABLE_BODY": "true"})
    assert out["a"]["2"] == "allow" and out["requests"][-1]["uri"] == "http://appsec:7422"


def test_163_a_grpc_stream_without_content_length_is_not_read(tmp_path):
    setup = "HTTP_VERSION = 2; ngx.var.request_method = 'POST'; ngx.var.http_content_type = 'Application/GRPC+proto'; BODY = 'never read'"
    out = appsec(tmp_path, setup, conf={"APPSEC_DROP_UNREADABLE_BODY": "true"}, body="result({a=allow(),read=BODY_READ})")
    assert out["a"]["2"] == "denied" and not out.get("read")


def test_163_an_http2_body_without_content_length_is_read_on_a_lua_module_that_can(tmp_path):
    out = appsec(
        tmp_path,
        "ngx.config = {ngx_lua_version = 10029}; HTTP_VERSION = 2; ngx.var.request_method = 'POST'; BODY = 'payload'",
        conf={"APPSEC_DROP_UNREADABLE_BODY": "true"},
        body="result({a=allow(),read=BODY_READ})",
    )
    request = out["requests"][-1]["opts"]
    assert out["read"] is True and request["body"] == "payload" and request["method"] == "POST" and out["a"]["2"] == "allow"


def test_163_the_captcha_solution_of_an_http2_request_without_content_length_is_not_read_on_lua_module_0_10_26(tmp_path):
    conf = {"CAPTCHA_PROVIDER": "turnstile", "SITE_KEY": "site", "SECRET_KEY": "secret", "CAPTCHA_TEMPLATE_PATH": str(tmp_path / "captcha.html")}
    (tmp_path / "captcha.html").write_text("challenge {{captcha_site_key}}\n")
    out = live.run(
        tmp_path,
        "ngx.shared.crowdsec_cache:set('captcha-v2|captcha_192.0.2.7', '/previous', 60, 2 | 1); BODY_READ = false; result({a=allow(),read=BODY_READ})",
        conf=conf,
        setup="ngx.config = {ngx_lua_version = 10026}; HTTP_VERSION = 2; ngx.var.request_method = 'POST'",
    )
    assert not out.get("read")


# --- #97: no timer in a worker that is shutting down ------------------------------------------------------------


@pytest.mark.parametrize("exiting,timers", [(True, 0), (False, 1)])
def test_97_a_worker_that_is_exiting_creates_no_stream_timer(tmp_path, exiting, timers):
    out = live.run(tmp_path, "b.SetupStream(); result({})", conf={"MODE": "stream"}, setup=f"WORKER_EXITING = {str(exiting).lower()}")
    assert out["timers"] == timers


def test_97_the_stream_poller_does_not_reschedule_itself_when_the_worker_is_exiting(tmp_path):
    body = "assert(boot()); stream({}); b.SetupStream(); local timer = table.remove(TIMERS, 1); WORKER_EXITING = true; timer[2](false); emit({requests=#REQUESTS, timers=#TIMERS})"
    assert stream.run(tmp_path, body) == {"requests": 0, "timers": 0}
    body = body.replace("WORKER_EXITING = true", "WORKER_EXITING = false")
    assert stream.run(tmp_path, body) == {"requests": 1, "timers": 1}


# --- #80, #98, #117, #146: usage metrics --------------------------------------------------------------------

METRICS_URL = "http://lapi:8080/v1/usage-metrics"
SPLIT_IPS = """
local function allow_ip(ip) return b.allowIp(ip) end
"""


def metrics_posts(out):
    return [r for r in out["requests"] if r["uri"].endswith("/v1/usage-metrics")]


def metrics_items(post):
    (component,) = json.loads(post["opts"]["body"])["remediation_components"]
    return component, {(i["name"], json.dumps(i["labels"], sort_keys=True)): i["value"] for i in component["metrics"][0]["items"]}


def test_80_requests_and_drops_are_counted_and_sent_once_through_the_api_key(tmp_path):
    out = live.run(
        tmp_path,
        """
b.SetupMetrics()
b.SetupMetrics()
LAPI_BODY = '[]'
allow(); allow()
LAPI_BODY = DECISION_BODY; ngx.var.uri = '/a'
b.allowIp('192.0.2.9')
advance(900)
TIMERS[1].fn(false)  -- the first tick sends and sets the next one
local sent = #requests
TIMERS[#TIMERS].fn(false) -- the same period again: the lock is taken
local locked = #requests
advance(900)
TIMERS[#TIMERS].fn(false) -- the next period
result({delay = TIMERS[1].delay, timers = #TIMERS, sent = sent, locked = locked})
""",
        conf={"API_URL": "http://lapi:8080"},
        setup="DECISION_BODY=" + to_lua(live.decision(value="192.0.2.9", origin="CAPI", scenario="")),
    )
    assert out["delay"] == 900 and out["timers"] == 4  # one chain, three ticks fired (each reschedules)
    posts = metrics_posts(out)
    assert len(posts) == 2 and out["locked"] == out["sent"], "one send per period, however many ticks"
    post = posts[0]
    assert post["opts"]["method"] == "POST" and post["opts"]["headers"]["x-api-key"] == "unit-key"
    assert post["opts"]["headers"]["Content-Type"] == "application/json"
    component, items = metrics_items(post)
    assert component["type"] == "lua-bouncer" and component["version"] == "unit-agent"
    assert component["feature_flags"] == []
    assert items[("processed", json.dumps({"ip_type": "ipv4"}, sort_keys=True))] == 3
    assert items[("dropped", json.dumps({"ip_type": "ipv4", "origin": "CAPI"}, sort_keys=True))] == 1
    # what was sent is not counted again
    _, next_items = metrics_items(posts[1])
    assert next_items == {}


def test_80_workers_and_services_of_one_credential_share_one_bucket_and_one_send(tmp_path):
    out = live.run(
        tmp_path,
        """
local first = b
-- a second worker/service: another private copy of the module on the same shared dicts, same Local API and key
package.loaded['crowdsec.lib.crowdsec'] = nil
local second = require('crowdsec.lib.crowdsec')
package.loaded['crowdsec.lib.crowdsec'] = nil
assert(second.init(CONF_PATH, 'unit-agent', 'live|', 'fingerprint'))
first.SetupMetrics(); second.SetupMetrics()
first.Allow('192.0.2.7', 'challenge|'); second.Allow('192.0.2.8', 'challenge|')
advance(900)
TIMERS[1].fn(false); TIMERS[2].fn(false)
result({timers = #TIMERS})
""",
    )
    posts = metrics_posts(out)
    assert len(posts) == 1
    _, items = metrics_items(posts[0])
    assert items[("processed", json.dumps({"ip_type": "ipv4"}, sort_keys=True))] == 2


def test_80_a_different_api_key_is_a_different_bouncer_with_its_own_send(tmp_path):
    out = live.run(
        tmp_path,
        """
local first = b
package.loaded['crowdsec.lib.crowdsec'] = nil
local second = require('crowdsec.lib.crowdsec')
package.loaded['crowdsec.lib.crowdsec'] = nil
local other = CONF_PATH .. '.other'
local content = io.open(CONF_PATH):read('a'):gsub('API_KEY=unit%-key', 'API_KEY=other-key')
io.open(other, 'w'):write(content):close()
assert(second.init(other, 'unit-agent', 'live|', 'fingerprint'))
first.SetupMetrics(); second.SetupMetrics()
first.Allow('192.0.2.7', 'challenge|'); second.Allow('192.0.2.8', 'challenge|')
advance(900)
TIMERS[1].fn(false); TIMERS[2].fn(false)
result({})
""",
    )
    keys = sorted(post["opts"]["headers"]["x-api-key"] for post in metrics_posts(out))
    assert keys == ["other-key", "unit-key"]


def test_80_the_setting_turns_the_metrics_off(tmp_path):
    out = live.run(tmp_path, "b.SetupMetrics(); allow(); result({})", conf={"USAGE_METRICS": "false"})
    assert out["timers"] == 0 and metrics_posts(out) == []
    assert not any(key.startswith("live|metrics_") for key in out["cache"])


def test_80_an_appsec_only_service_sends_no_metrics(tmp_path):
    out = live.run(tmp_path, "b.SetupMetrics(); result({})", conf={"API_URL": "", "APPSEC_URL": "http://appsec:7422"})
    assert out["timers"] == 0


def test_80_nothing_is_sent_before_the_first_period_and_a_worker_that_exits_sets_no_timer(tmp_path):
    out = live.run(tmp_path, "b.SetupMetrics(); result({delay=TIMERS[1].delay})")
    assert out["delay"] == 900 and metrics_posts(out) == []
    out = live.run(tmp_path, "WORKER_EXITING = true; b.SetupMetrics(); result({})")
    assert out["timers"] == 0


def test_80_a_failed_send_keeps_the_counts_for_the_next_one(tmp_path):
    out = live.run(
        tmp_path,
        """
b.SetupMetrics(); allow()
LAPI_STATUS = 500
advance(900); TIMERS[1].fn(false)
LAPI_STATUS = 200
advance(900); TIMERS[#TIMERS].fn(false)
result({})
""",
    )
    posts = metrics_posts(out)
    assert len(posts) == 2
    assert metrics_items(posts[0])[1] == metrics_items(posts[1])[1]
    assert any("failed to send metrics" in message for _, message in out["logs"])


LEVELS = "ngx.ERR, ngx.WARN = 'ERR', 'WARN'"


def metrics_logs(out, level):
    return [m for lvl, m in out["logs"] if lvl == level and "metrics" in m]


def test_80_a_local_api_without_the_endpoint_gets_one_warning_and_no_more_sends(tmp_path):
    out = live.run(
        tmp_path,
        """
b.SetupMetrics(); allow()
LAPI_STATUS = 404
advance(900); TIMERS[1].fn(false)
advance(900); TIMERS[#TIMERS].fn(false)
advance(900); TIMERS[#TIMERS].fn(false)
result({})
""",
        setup=LEVELS,
    )
    assert len(metrics_posts(out)) == 1, "no POST after the 404, whatever the period"
    assert len(metrics_logs(out, "WARN")) == 1 and "HTTP 404" in metrics_logs(out, "WARN")[0]
    assert "CROWDSEC_USAGE_METRICS=no" in metrics_logs(out, "WARN")[0]
    assert metrics_logs(out, "ERR") == []


def test_80_two_credentials_answered_404_at_once_log_one_warning_and_both_get_their_counts_back(tmp_path):
    out = live.run(
        tmp_path,
        """
local first = b
package.loaded['crowdsec.lib.crowdsec'] = nil
local second = require('crowdsec.lib.crowdsec')
package.loaded['crowdsec.lib.crowdsec'] = nil
local other = CONF_PATH .. '.other'
local content = io.open(CONF_PATH):read('a'):gsub('API_KEY=unit%-key', 'API_KEY=other-key')
io.open(other, 'w'):write(content):close()
assert(second.init(other, 'unit-agent', 'live|', 'fingerprint'))
first.SetupMetrics(); second.SetupMetrics()
first.Allow('192.0.2.7', 'challenge|'); second.Allow('192.0.2.8', 'challenge|')
LAPI_STATUS = 404
-- both POSTs are in flight before either answer is handled
BEFORE_RESPONSE = function() coroutine.yield() end
advance(900)
local senders = {coroutine.create(function() TIMERS[1].fn(false) end), coroutine.create(function() TIMERS[2].fn(false) end)}
for _, co in ipairs(senders) do assert(coroutine.resume(co)) end
BEFORE_RESPONSE = nil
for _, co in ipairs(senders) do assert(coroutine.resume(co)) end
result({})
""",
        setup=LEVELS,
    )
    posts = metrics_posts(out)
    assert sorted(p["opts"]["headers"]["x-api-key"] for p in posts) == ["other-key", "unit-key"], "both were in flight"
    assert len(metrics_logs(out, "WARN")) == 1 and metrics_logs(out, "ERR") == []
    # each credential's counts went back to its own bucket
    processed = [value for key, value in out["cache"].items() if "|metrics_" in key and "|processed/" in key]
    assert sorted(processed) == [1, 1]


def test_80_a_server_error_is_logged_as_an_error_and_retried_every_period(tmp_path):
    out = live.run(
        tmp_path,
        """
b.SetupMetrics(); allow()
LAPI_STATUS = 500
advance(900); TIMERS[1].fn(false)
advance(900); TIMERS[#TIMERS].fn(false)
advance(900); TIMERS[#TIMERS].fn(false)
result({})
""",
        setup=LEVELS,
    )
    assert len(metrics_posts(out)) == 3
    assert len(metrics_logs(out, "ERR")) == 3 and metrics_logs(out, "WARN") == []


def test_80_a_reload_sends_again_after_a_404(tmp_path):
    out = live.run(
        tmp_path,
        """
b.SetupMetrics(); allow()
LAPI_STATUS = 404
advance(900); TIMERS[1].fn(false)
-- reload: a new worker, same shared dicts, fresh modules; the Local API was upgraded
package.loaded['crowdsec.lib.crowdsec'] = nil
package.loaded['crowdsec.lib.plugins.crowdsec.metrics'] = nil
local reloaded = require('crowdsec.lib.crowdsec')
package.loaded['crowdsec.lib.crowdsec'] = nil
assert(reloaded.init(CONF_PATH, 'unit-agent', 'live|', 'fingerprint'))
LAPI_STATUS = 200
reloaded.SetupMetrics()
advance(900); TIMERS[#TIMERS].fn(false)
result({})
""",
        setup=LEVELS,
    )
    posts = metrics_posts(out)
    assert len(posts) == 2, "the first got the 404, the one after the reload went out"
    assert metrics_items(posts[1])[1] != {}, "the counts of the 404 were kept"
    assert len(metrics_logs(out, "WARN")) == 1 and metrics_logs(out, "ERR") == []


def test_80_metrics_go_through_the_client_certificate_and_no_api_key(tmp_path):
    conf = {**tls_files(tmp_path), "API_URL": "https://lapi:8443"}
    out = live.run(
        tmp_path,
        "b.SetupMetrics(); allow(); advance(900); TIMERS[1].fn(false); result({calls=TLS_CALLS})",
        conf=conf,
        setup=NGX_SSL
        + MTLS_HTTP.replace(
            "TLS_CALLS[#TLS_CALLS+1] = {step='request', path=opts.path, query=opts.query, headers=opts.headers}",
            "TLS_CALLS[#TLS_CALLS+1] = {step='request', path=opts.path, query=opts.query, headers=opts.headers, method=opts.method, body=opts.body}",
        ),
    )
    posts = [c for c in out["calls"] if c["step"] == "request" and c["path"] == "/v1/usage-metrics"]
    assert len(posts) == 1 and posts[0]["method"] == "POST"
    assert "x-api-key" not in posts[0]["headers"]
    assert json.loads(posts[0]["body"])["remediation_components"][0]["type"] == "lua-bouncer"


def test_80_active_decisions_are_a_gauge_of_the_stream_snapshot(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot())
local function origin(d, name) d.origin = name; return d end
stream({origin(decision(7, '192.0.2.7'), 'cscli'), origin(decision(8, '2001:db8::/64', 'Range'), 'cscli'), origin(decision(9, '192.0.2.9'), 'cscli')}); poll()
b.SetupMetrics()
advance(); TIMERS[#TIMERS][2](false)
local posts = {}
for _, r in ipairs(REQUESTS) do if r.link:find('usage-metrics', 1, true) then posts[#posts+1] = r.options.body end end
emit({posts = posts})
""",
    )
    (body,) = out["posts"]
    items = json.loads(body)["remediation_components"][0]["metrics"][0]["items"]
    gauges = {(i["labels"]["ip_type"], i["labels"]["origin"]): i["value"] for i in items if i["name"] == "active_decisions"}
    assert gauges == {("ipv4", "cscli"): 2, ("ipv6", "cscli"): 1}


def test_80_a_live_service_sharing_the_credential_reports_the_gauge_of_the_stream_snapshot(tmp_path):
    """The sender is whichever instance of the bucket wins the election: the gauge must not depend on its mode."""
    out = stream.run(
        tmp_path,
        """
assert(boot())
local function origin(d, name) d.origin = name; return d end
stream({origin(decision(7, '192.0.2.7'), 'cscli')}); poll()
-- a live-mode instance of the same Local API and credential
package.loaded['crowdsec.lib.crowdsec'] = nil
local live = dofile(ROOT .. '/src/common/core/crowdsec/lib/crowdsec.lua')
local content = io.open(CONF):read('a') .. 'MODE=live\\n'
io.open(CONF .. '.live', 'w'):write(content):close()
assert(live.init(CONF .. '.live', 'unit-agent', 'p|', 'policy', {'alias'}))
assert(content:find('MODE=live', 1, true))
live.SetupMetrics()
advance(); TIMERS[#TIMERS][2](false)
local posts = {}
for _, r in ipairs(REQUESTS) do if r.link:find('usage-metrics', 1, true) then posts[#posts+1] = r.options.body end end
emit({posts = posts})
""",
    )
    (body,) = out["posts"]
    items = json.loads(body)["remediation_components"][0]["metrics"][0]["items"]
    assert [(i["name"], i["value"]) for i in items if i["name"] == "active_decisions"] == [("active_decisions", 1)]


# --- Criticos findings on the revendor: metrics never evict enforcement state, registrations are atomic -----

# Wraps the shared dict the bouncer counts in: every call is recorded, a full dict is simulated for the metrics keys
# (the evicting calls would drop other entries, i.e. ban records, to make room) and, while SCHED is set, every call
# yields first so coroutines acting as workers interleave at each shared dict access.
RECORDING_DICT = r"""
CALLS, EVICTIONS, SCHED = {}, {}, false
FULL = false
-- FULL_REGISTRY: no memory for the allocating writes of the registry slots `registry_<n>` only, the counters themselves still fit
FULL_REGISTRY = false
do
    local real = ngx.shared.crowdsec_cache
    ngx.shared.crowdsec_cache = setmetatable({}, {__index = function(_, name)
        local f = real[name]
        if type(f) ~= 'function' then return f end
        return function(self, key, ...)
            if SCHED and coroutine.isyieldable() then coroutine.yield() end
            local extra = {...}
            if type(key) == 'string' and key:find('metrics_', 1, true) then
                CALLS[#CALLS+1] = {name, key}
                local evicts = name == 'set' or name == 'add' or (name == 'incr' and extra[2] ~= nil)
                if FULL and (name == 'safe_set' or name == 'safe_add') then return nil, 'no memory' end
                if FULL_REGISTRY and key:find('registry_%d') and (name == 'safe_set' or name == 'safe_add') then
                    return nil, 'no memory'
                end
                if FULL and evicts and (name ~= 'incr' or real.data[key] == nil) then
                    EVICTIONS[#EVICTIONS+1] = {name, key}
                    return nil, 'no memory', true
                end
            end
            return f(real, key, ...)
        end
    end})
end
"""


def evicting(out):
    """The recorded evicting calls on metrics keys: simulated evictions, and any plain set/add (an empty Lua table is {})."""
    return [*(out["evictions"] or []), *[c for c in out["calls"] if c[0] in ("set", "add")]]


def test_80_metrics_never_use_an_evicting_write_on_the_enforcement_dict(tmp_path):
    out = live.run(
        tmp_path,
        """
b.SetupMetrics()
LAPI_BODY = DECISION_BODY
for i = 1, 3 do allow() end
b.allowIp('192.0.2.9')
advance(900)
TIMERS[1].fn(false)
result({calls = CALLS, evictions = EVICTIONS})
""",
        setup=RECORDING_DICT + "DECISION_BODY=" + to_lua(live.decision(value="192.0.2.9", origin="CAPI", scenario="")),
    )
    posts = metrics_posts(out)
    assert len(posts) == 1, "the metrics still go out"
    assert evicting(out) == [], "set/add allocate and may evict: only safe_* may touch the dict"


def test_80_a_full_dict_drops_the_metric_samples_and_evicts_nothing(tmp_path):
    out = live.run(
        tmp_path,
        """
FULL = true
b.SetupMetrics()
LAPI_BODY = DECISION_BODY
local ret
for i = 1, 20 do ret = allow() end
local banned = table.pack(b.allowIp('192.0.2.9'))
advance(900)
TIMERS[1].fn(false)
result({calls = CALLS, evictions = EVICTIONS, banned = banned})
""",
        setup=RECORDING_DICT + "DECISION_BODY=" + to_lua(live.decision(value="192.0.2.9", origin="CAPI", scenario="")),
    )
    assert evicting(out) == [], "no write of the metrics could have evicted a ban record"
    assert out["banned"]["1"] is False, "enforcement is unaffected"
    errors = [m for level, m in out["logs"] if "metrics" in m.lower() or "failed to" in m]
    assert 1 <= len(errors) <= 3, "a full dict logs once a minute, not once per request"
    for post in metrics_posts(out):
        assert metrics_items(post)[1] == {}


INTERLEAVED = r"""
local metrics = require('crowdsec.lib.plugins.crowdsec.metrics')
local function request() return {status = 200} end
local function interleave(bucket, first_steps)
    local m = metrics.new(ngx.shared.crowdsec_cache, 'unit-agent', request, bucket)
    local workers = {
        coroutine.create(function() m:increment('processed', 1, {ip_type = 'ipv4'}) end),
        coroutine.create(function() m:increment('processed', 1, {ip_type = 'ipv6'}) end),
        coroutine.create(function() m:increment('processed', 1, {ip_type = 'ipv6'}) end),
    }
    SCHED = true
    -- the first worker runs `first_steps` steps alone, then the workers alternate one step each
    for _ = 1, first_steps do coroutine.resume(workers[1]) end
    local alive = true
    while alive do
        alive = false
        for _, w in ipairs(workers) do
            if coroutine.status(w) == 'suspended' then coroutine.resume(w); alive = true end
        end
    end
    SCHED = false
    local sent = json.decode((m:toJson(900)))
    local items = {}
    for _, i in ipairs(sent.remediation_components[1].metrics[1].items) do items[i.labels.ip_type] = i.value end
    return items
end
"""


def test_80_registrations_interleaved_between_workers_lose_no_counter(tmp_path):
    out = live.run(
        tmp_path,
        INTERLEAVED + """
local results = {}
for steps = 0, 8 do results[#results+1] = interleave('race' .. steps, steps) end
result({results = results, calls = CALLS, evictions = EVICTIONS})
""",
        setup=RECORDING_DICT,
        initialize=False,
    )
    assert len(out["results"]) == 9
    for steps, items in enumerate(out["results"]):
        assert items == {"ipv4": 1, "ipv6": 2}, f"worker 1 ran {steps} steps alone: every incremented counter must be reported"
    assert evicting(out) == []


def test_80_a_counter_that_cannot_be_registered_is_dropped_whole_and_retried_later(tmp_path):
    out = live.run(
        tmp_path,
        INTERLEAVED + """
local m = metrics.new(ngx.shared.crowdsec_cache, 'unit-agent', request, 'retry')
FULL = true
m:increment('processed', 1, {ip_type = 'ipv4'})
FULL = false
m:increment('processed', 1, {ip_type = 'ipv4'})
local sent = json.decode((m:toJson(900)))
local items = {}
for _, i in ipairs(sent.remediation_components[1].metrics[1].items) do items[#items+1] = {i.labels.ip_type, i.value} end
result({items = items})
""",
        setup=RECORDING_DICT,
        initialize=False,
    )
    assert out["items"] == [["ipv4", 1]], "the sample counted while the dict was full is dropped, the next one is reported"


SLOTS = r"""
local metrics = require('crowdsec.lib.plugins.crowdsec.metrics')
local function request() return {status = 200} end
-- the counters of a payload: name -> value
local function reported(m)
    local items = {}
    for _, i in ipairs(json.decode((m:toJson(900))).remediation_components[1].metrics[1].items) do items[i.name .. (i.labels.ip_type or '')] = i.value end
    return items
end
local function listed(m)
    local keys = {}
    for slot = 1, 512 do
        local key = ngx.shared.crowdsec_cache:get(m.prefix .. 'registry_' .. slot)
        if key then keys[#keys+1] = key end
    end
    return keys
end
"""


def test_80_failed_slot_writes_consume_no_registry_capacity(tmp_path):
    # the counter exists, only the write of its registry slot fails: 600 times with other keys, then the memory recovers
    out = live.run(
        tmp_path,
        SLOTS + """
local m = metrics.new(ngx.shared.crowdsec_cache, 'unit-agent', request, 'leak')
FULL_REGISTRY = true
for i = 1, 600 do m:increment('processed', 1, {ip_type = 'gone' .. i}) end
FULL_REGISTRY = false
m:increment('processed', 1, {ip_type = 'ipv4'})
m:increment('processed', 1, {ip_type = 'ipv6'})
result({items = reported(m), listed = listed(m), calls = CALLS, evictions = EVICTIONS})
""",
        setup=RECORDING_DICT,
        initialize=False,
    )
    assert out["items"] == {"processedipv4": 1, "processedipv6": 1}, "no capacity was lost to the failed registrations"
    assert sorted(out["listed"]) == ["processed/ip_type=ipv4&", "processed/ip_type=ipv6&"]
    assert evicting(out) == []


def test_80_one_registered_counter_and_511_failed_registrations_leave_the_capacity_whole(tmp_path):
    out = live.run(
        tmp_path,
        SLOTS + """
local m = metrics.new(ngx.shared.crowdsec_cache, 'unit-agent', request, 'repro')
m:increment('processed', 1, {ip_type = 'ipv4'})
FULL_REGISTRY = true
for i = 1, 511 do m:increment('processed', 1, {ip_type = 'gone' .. i}) end
FULL_REGISTRY = false
m:increment('processed', 1, {ip_type = 'ipv6'})
result({items = reported(m), calls = CALLS, evictions = EVICTIONS})
""",
        setup=RECORDING_DICT,
        initialize=False,
    )
    assert out["items"] == {"processedipv4": 1, "processedipv6": 1}


def test_80_two_keys_on_one_start_slot_both_register_whatever_the_interleaving(tmp_path):
    out = live.run(
        tmp_path,
        SLOTS + """
-- two keys whose search starts at the same slot: the first one registered on a fresh bucket lands on its start slot
local by_start, first, second = {}, nil, nil
for i = 1, 5000 do
    local probe = metrics.new(ngx.shared.crowdsec_cache, 'unit-agent', request, 'probe' .. i)
    local key = 'k' .. i
    assert(probe:register(key))
    local start
    for slot = 1, 512 do if ngx.shared.crowdsec_cache:get(probe.prefix .. 'registry_' .. slot) == key then start = slot end end
    if by_start[start] then first, second = by_start[start], key; break end
    by_start[start] = key
end
assert(first and second, 'no collision found')
local results = {}
for steps = 0, 8 do
    local m = metrics.new(ngx.shared.crowdsec_cache, 'unit-agent', request, 'collide' .. steps)
    local workers = {}
    for w = 1, 3 do
        workers[w] = coroutine.create(function()
            -- every worker counts both keys, in a different order
            if w == 2 then m:add(second, 1); m:add(first, 1) else m:add(first, 1); m:add(second, 1) end
        end)
    end
    SCHED = true
    for _ = 1, steps do coroutine.resume(workers[1]) end
    local alive = true
    while alive do
        alive = false
        for _, w in ipairs(workers) do
            if coroutine.status(w) == 'suspended' then coroutine.resume(w); alive = true end
        end
    end
    SCHED = false
    local items = reported(m)
    results[#results+1] = {first = items[first], second = items[second], listed = #listed(m)}
end
result({results = results, evictions = EVICTIONS, calls = CALLS})
""",
        setup=RECORDING_DICT,
        initialize=False,
    )
    assert len(out["results"]) == 9
    for steps, res in enumerate(out["results"]):
        assert res == {"first": 3, "second": 3, "listed": 2}, f"worker 1 ran {steps} steps alone: both keys, once each in the registry"
    assert evicting(out) == []


def test_80_a_full_registry_fails_the_registration_without_looping_or_evicting(tmp_path):
    out = live.run(
        tmp_path,
        SLOTS + """
local m = metrics.new(ngx.shared.crowdsec_cache, 'unit-agent', request, 'full')
for i = 1, 512 do assert(m:add('c' .. i, 1) == 1) end
local before = #CALLS
local value = m:add('one-too-many', 1)
local probes = #CALLS - before
-- an already registered counter is still counted
local again = m:add('c7', 1)
local items = reported(m)
local n = 0
for _ in pairs(items) do n = n + 1 end
result({value = value, probes = probes, again = again, n = n, c7 = items.c7, extra = items['one-too-many'], calls = CALLS, evictions = EVICTIONS})
""",
        setup=RECORDING_DICT,
        initialize=False,
    )
    assert out.get("value") is None, "the sample of the 513th counter is dropped"
    assert out["probes"] <= 512 * 2 + 10, "the search is bounded by the table size"
    assert out["again"] == 2 and out["n"] == 512 and out["c7"] == 2 and out.get("extra") is None
    errors = [m for _, m in out["logs"] if "too many metric keys" in m]
    assert len(errors) == 1
    assert evicting(out) == []


def test_80_a_failed_send_gives_the_counts_back_without_an_allocating_write(tmp_path):
    out = live.run(
        tmp_path,
        """
b.SetupMetrics(); allow()
LAPI_STATUS = 500
advance(900); TIMERS[1].fn(false)
LAPI_STATUS = 200
advance(900); TIMERS[#TIMERS].fn(false)
result({calls = CALLS, evictions = EVICTIONS})
""",
        setup=RECORDING_DICT,
    )
    posts = metrics_posts(out)
    assert len(posts) == 2 and metrics_items(posts[0])[1] == metrics_items(posts[1])[1] != {}
    assert evicting(out) == []


# --- an AppSec answer never downgrades a Local API ban ---------------------------------------------------------


def test_a_local_api_ban_is_not_replaced_by_an_appsec_captcha(tmp_path):
    conf = {**live.captcha_conf(tmp_path), "APPSEC_URL": "http://appsec:7422", "ALWAYS_SEND_TO_APPSEC": "true"}
    out = live.run(
        tmp_path,
        "local a = allow(); result({a = a, output = OUTPUT, captcha = ngx.shared.crowdsec_cache:get('challenge|captcha_192.0.2.7')})",
        conf=conf,
        setup='APPSEC_STATUS=403; APPSEC_BODY=\'{"action":"captcha"}\'; LAPI_BODY=' + to_lua(live.decision()),
    )
    assert out["a"].get("2") == "denied" and out["a"].get("3") is True
    assert out["a"]["4"]["remediation"] == "ban"
    assert out.get("output") is None, "no captcha page is served to a banned IP"
    assert out.get("captcha") is None, "no captcha state is stored for it either"


def test_an_appsec_ban_still_applies_over_a_local_api_captcha(tmp_path):
    conf = {**live.captcha_conf(tmp_path), "APPSEC_URL": "http://appsec:7422", "ALWAYS_SEND_TO_APPSEC": "true"}
    out = live.run(
        tmp_path,
        "local a = allow(); result({a = a, output = OUTPUT})",
        conf=conf,
        setup='APPSEC_STATUS=403; APPSEC_BODY=\'{"action":"ban"}\'; LAPI_BODY=' + to_lua(live.decision(type="captcha")),
    )
    assert out["a"]["2"] == "denied" and out["a"]["4"]["remediation"] == "ban" and out.get("output") is None
