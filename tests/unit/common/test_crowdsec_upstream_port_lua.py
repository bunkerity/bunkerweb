"""Fixes ported from crowdsecurity/lua-cs-bouncer (dev b64a09376) into the CrowdSec bouncer of 1.7, one test per fix.

Each test names the upstream pull request it covers and runs the real ``lib/bouncer.lua`` under plain Lua with
OpenResty faked at its boundary, through the harnesses of the stream and live-bootstrap coverage tests.
"""

import json
import os
from pathlib import Path

import pytest
from _crowdsec_lua_helpers import LUA, to_lua  # type: ignore

import test_crowdsec_bouncer_live_bootstrap_lua as live  # type: ignore
import test_crowdsec_bouncer_stream_coverage_lua as stream  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

# CROWDSEC_PORT_ROOT points the whole module at another checkout (or an unpacked ``git archive`` of the tree before
# the port), which is how the tests were shown to fail against the unported code.
ROOT = Path(os.environ.get("CROWDSEC_PORT_ROOT", Path(__file__).resolve().parents[3]))
stream.ROOT = live.ROOT = ROOT

ESCAPE_URI = r"""
ngx.escape_uri = function(s) return (s:gsub('[^%w_.~-]', function(c) return string.format('%%%02X', c:byte()) end)) end
"""
LIVE = {"MODE": "live"}


def links(out):
    return [request["link"] for request in out]


# --- #107: trailing slash on API_URL ---------------------------------------------------------------------------


def test_107_trailing_slash_of_the_api_url_is_removed(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); b.allowIp('192.0.2.1'); emit(REQUESTS)", conf={**LIVE, "API_URL": "http://lapi:8080//"})
    assert links(out) == ["http://lapi:8080/v1/decisions?ip=192.0.2.1"]
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", conf={"API_URL": "http://lapi:8080/"})
    assert links(out) == ["http://lapi:8080/v1/decisions/stream?startup=true"]


# --- #143: scenario filters ------------------------------------------------------------------------------------

FILTERS = {"SCENARIOS_CONTAINING": "http-,wordpress", "SCENARIOS_NOT_CONTAINING": "ssh-bf"}
ENCODED = "&scenarios_containing=http-%2Cwordpress&scenarios_not_containing=ssh-bf"


def test_143_filters_are_sent_on_the_stream_query(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", conf=FILTERS, setup=ESCAPE_URI)
    assert links(out) == ["https://lapi.example/v1/decisions/stream?startup=true" + ENCODED]


def test_143_filters_are_sent_on_the_live_query(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); b.allowIp('192.0.2.1'); emit(REQUESTS)", conf={**LIVE, **FILTERS}, setup=ESCAPE_URI)
    assert links(out) == ["https://lapi.example/v1/decisions?ip=192.0.2.1" + ENCODED]


def test_143_filters_are_sent_when_an_ip_is_refreshed(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); b.RefreshIp({ip='192.0.2.1'}); emit(REQUESTS)", conf={**LIVE, **FILTERS}, setup=ESCAPE_URI)
    assert links(out) == ["https://lapi.example/v1/decisions?ip=192.0.2.1&contains=true" + ENCODED]


def test_143_no_filter_leaves_the_queries_as_they_were(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", setup=ESCAPE_URI)
    assert links(out) == ["https://lapi.example/v1/decisions/stream?startup=true"]
    out = stream.run(tmp_path, "assert(boot()); b.allowIp('192.0.2.1'); emit(REQUESTS)", conf=LIVE, setup=ESCAPE_URI)
    assert links(out) == ["https://lapi.example/v1/decisions?ip=192.0.2.1"]


def test_143_filters_change_the_cache_fingerprint_only_when_set(tmp_path):
    body = """
assert(boot())
cp = require('crowdsec.cache_partition')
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


# --- #158: STREAM_REQUEST_TIMEOUT --------------------------------------------------------------------------------


def test_158_stream_query_uses_the_stream_timeout_and_live_queries_the_request_timeout(tmp_path):
    conf = {"STREAM_REQUEST_TIMEOUT": 7000, "REQUEST_TIMEOUT": 300}
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", conf=conf)
    assert out[0]["timeout"] == 7000
    out = stream.run(tmp_path, "assert(boot()); b.allowIp('192.0.2.1'); emit(REQUESTS)", conf={**conf, **LIVE})
    assert out[0]["timeout"] == 300


# --- #127: sub-second durations ----------------------------------------------------------------------------------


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


# --- the Local API certificate check has its own switch ---------------------------------------------------------


@pytest.mark.parametrize("api,shared,expected", [(None, "false", False), (None, "true", True), ("true", "false", True), ("false", "true", False)])
def test_api_verification_follows_ssl_verify_when_not_configured(tmp_path, api, shared, expected):
    conf = {"SSL_VERIFY": shared, **({"API_SSL_VERIFY": api} if api else {})}
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); emit(REQUESTS)", conf=conf)
    assert out[0]["options"]["ssl_verify"] is expected


def test_api_verification_has_its_own_switch_and_appsec_keeps_ssl_verify(tmp_path):
    conf = {"API_SSL_VERIFY": "false", "SSL_VERIFY": "true", "APPSEC_URL": "http://appsec:7422"}
    out = stream.run(tmp_path, "assert(boot()); stream({}); poll(); b.AppSecCheck('192.0.2.1'); emit(REQUESTS)", conf=conf, setup=APPSEC_SETUP)
    lapi, appsec = out[0]["options"], out[-1]["options"]
    assert lapi["ssl_verify"] is False and appsec["ssl_verify"] is True


# The management calls carry the machine password, then its token: only an explicit switch turns the check off there.
MANAGEMENT_SETUP = r"""
package.loaded['cjson.safe'] = {new=function() return {array_mt=json.array_mt, null=json.null, decode=json.decode,
    encode=json.encode, decode_array_with_array_mt=function() end} end}
SEEN = {}
package.loaded['resty.http'].new = function()
    local http = {set_timeout=function() end, close=function() end,
        parse_uri=function(_, link) return {'https', 'lapi.example', 443, link:match('(/v1/[^?]*)'), ''} end,
        connect=function(self, options) self.verify = options.ssl_verify return true end}
    function http:request(options)
        SEEN[#SEEN+1] = {path=options.path, verify=self.verify}
        local answer, sent = options.path:find('login') and '{"token":"t"}' or '{}', false
        return {status=200, headers={}, body_reader=function() if sent then return nil end sent = true return answer end}
    end
    return http
end
"""


@pytest.mark.parametrize(
    "api,shared,management,bouncer_key",
    [(None, "false", True, False), (None, "true", True, True), ("true", "false", True, True), ("false", "true", False, False)],
)
def test_management_requests_verify_the_certificate_unless_told_not_to(tmp_path, api, shared, management, bouncer_key):
    conf = {"SSL_VERIFY": shared, "MANAGEMENT_LOGIN": '"m"', "MANAGEMENT_PASSWORD": '"p"', **({"API_SSL_VERIFY": api} if api else {})}
    body = "assert(boot()); b.Control('allowlistcheck', {ip='192.0.2.1'}); b.Control('decisions', {}); emit(SEEN)"
    out = stream.run(tmp_path, body, conf=conf, setup=MANAGEMENT_SETUP)
    assert [call["path"] for call in out] == ["/v1/watchers/login", "/v1/allowlists/check/192.0.2.1", "/v1/decisions"]
    # The decision list is read with the bouncer's own key: it keeps the bouncer's behaviour.
    assert [call["verify"] for call in out] == [management, management, bouncer_key]


# --- config parser -----------------------------------------------------------------------------------------------

CONFIG = r"""
package.path = ROOT .. '/src/common/core/?.lua;' .. package.path
package.loaded['cjson.safe'] = json
ngx = {ERR='ERR', log=function(level, ...) LOGS[#LOGS+1]={level,table.concat({...})} end}
LOGS = {}
local config = require('crowdsec.lib.config')
function load(path) local conf, err = config.loadConfig(path); return conf, err end
"""


def config(tmp_path, text):
    from _crowdsec_lua_helpers import BASE_LUA, last_json, run_lua  # type: ignore

    path = tmp_path / "bouncer.conf"
    path.write_text(text)
    return last_json(
        run_lua(BASE_LUA + f"ROOT={to_lua(str(stream.ROOT))}\n" + CONFIG + f"local conf = load({to_lua(str(path))})\nemit({{conf=conf,logs=LOGS}})\n")
    )


@pytest.mark.parametrize("key,default", [("APPSEC_DROP_UNREADABLE_BODY", "false"), ("API_SSL_VERIFY", "true")])
def test_new_boolean_keys_reject_other_values(tmp_path, key, default):
    assert config(tmp_path, f"{key}=maybe\n")["conf"][key] == default


def test_new_keys_are_read_and_default_to_off(tmp_path):
    out = config(tmp_path, "SCENARIOS_CONTAINING=a,b\nSCENARIOS_NOT_CONTAINING=c\nAPPSEC_DROP_UNREADABLE_BODY=true\nAPI_SSL_VERIFY=false\n")
    conf = out["conf"]
    assert (conf["SCENARIOS_CONTAINING"], conf["SCENARIOS_NOT_CONTAINING"], conf["APPSEC_DROP_UNREADABLE_BODY"], conf["API_SSL_VERIFY"]) == (
        "a,b",
        "c",
        "true",
        "false",
    )
    empty = config(tmp_path, "API_URL=x\n")["conf"]
    assert empty["SCENARIOS_CONTAINING"] == empty["SCENARIOS_NOT_CONTAINING"] == "" and empty["APPSEC_DROP_UNREADABLE_BODY"] == "false"
    assert "API_SSL_VERIFY" not in empty
    assert "unsupported configuration" not in json.dumps(out["logs"])


# --- AppSec request body (#140, #141, #154, #163) ----------------------------------------------------------------

# AppSec stand-in: records the request options, drains an iterator body in chunks the way lua-resty-http does
APPSEC_SETUP = r"""
package.loaded['resty.http'].new = function()
    return {set_timeout=function() end, set_timeouts=function() end, close=function() CLOSED=(CLOSED or 0)+1 end,
        request_uri=function(_, link, opts)
            local seen = {}
            for k, v in pairs(opts) do seen[k] = v end
            if type(opts.body) == 'function' then
                local parts, chunks = {}, 0
                for chunk in opts.body do parts[#parts+1] = chunk; chunks = chunks + 1 end
                seen.body, seen.streamed_chunks = table.concat(parts), chunks
            end
            REQUESTS[#REQUESTS+1] = {link=link, options=seen}
            return {status=APPSEC_STATUS or 200, body=APPSEC_BODY or '{}'}
        end}
end
HEADERS, HTTP_VERSION, BODY, BODY_FILE = {}, 1.1, nil, nil
ngx.var = {request_uri='/private?q=1', request_method='GET', http_host='app.example', http_user_agent='browser'}
ngx.req = {
    get_headers = function() local out = {} for k, v in pairs(HEADERS) do out[k] = v end return out end,
    http_version = function() return HTTP_VERSION end,
    read_body = function() BODY_READ = true end,
    get_body_data = function() return BODY end,
    get_body_file = function() return BODY_FILE end,
}
ngx.HTTP_FORBIDDEN = 403
package.loaded['bunkerweb.utils'].get_variable = function() return '100' end
"""
APPSEC = {"APPSEC_URL": "http://appsec:7422", "API_URL": ""}


def appsec(tmp_path, setup="", conf=None, body=None):
    """Run AppSecCheck once; ``a`` holds its returns (ok, remediation, status, response, failure, evidence)."""
    script = body or "local r = table.pack(b.AppSecCheck('192.0.2.7')); emit({a=r, requests=REQUESTS, logs=LOGS, read=BODY_READ})"
    return stream.run(tmp_path, "assert(boot()); " + script, conf={**APPSEC, **(conf or {})}, setup=APPSEC_SETUP + setup)


def last(out):
    return out["requests"][-1]["options"]


def test_140_transfer_encoding_is_not_forwarded_with_the_decoded_body(tmp_path):
    out = appsec(tmp_path, "BODY='payload'; HEADERS={['transfer-encoding']='chunked'}")
    headers = last(out)["headers"]
    assert "transfer-encoding" not in headers and headers["x-crowdsec-appsec-transfer-encoding"] == "chunked"
    assert headers["content-length"] == "7"


def test_140_a_request_without_transfer_encoding_gets_no_such_header(tmp_path):
    out = appsec(tmp_path, "BODY='payload'")
    assert "x-crowdsec-appsec-transfer-encoding" not in last(out)["headers"]


def test_154_a_file_backed_body_is_streamed_in_chunks_and_announced_by_its_size(tmp_path):
    payload = b"abcdefghij" * 25600  # 256000 bytes: four chunks of 64 KiB at most
    (tmp_path / "body").write_bytes(payload)
    out = appsec(tmp_path, "BODY_FILE=" + to_lua(str(tmp_path / "body")) + "; HEADERS={['content-length']='1'}")
    request = last(out)
    assert request["streamed_chunks"] == 4 and request["method"] == "POST"
    assert request["headers"]["content-length"] == str(len(payload))
    assert request["body"] == payload.decode()


def test_154_the_body_file_is_read_in_binary_mode(tmp_path):
    (tmp_path / "body").write_bytes(b"a\r\nb\x00c")
    out = appsec(tmp_path, f"BODY_FILE={to_lua(str(tmp_path / 'body'))}")
    assert last(out)["headers"]["content-length"] == "6"


def test_154_a_body_file_that_cannot_be_opened_is_sent_as_a_bodyless_request(tmp_path):
    out = appsec(tmp_path, "BODY_FILE='/nonexistent/body'")
    request = last(out)
    assert request["method"] == "GET" and "body" not in request and out["a"]["2"] == "allow"
    assert any("failed to open request body file" in message for _, message in out["logs"])


def test_154_the_body_file_is_closed_once_the_request_is_done(tmp_path):
    (tmp_path / "body").write_bytes(b"x" * 10)
    out = appsec(
        tmp_path,
        f"BODY_FILE={to_lua(str(tmp_path / 'body'))}; " + counting_open("/body"),
        body="b.AppSecCheck('192.0.2.7'); emit({open=OPEN})",
    )
    assert out["open"] == 0


UNREADABLE = "ngx.config = {ngx_lua_version = 10026}; HTTP_VERSION = 2; ngx.var.request_method = 'POST'"
DROP = {"APPSEC_DROP_UNREADABLE_BODY": "true"}


def appsec_uris(out):
    return [request["link"] for request in out["requests"] if "appsec" in request["link"]]


def test_141_an_unreadable_body_is_dropped_when_the_option_is_on(tmp_path):
    out = appsec(tmp_path, UNREADABLE, conf=DROP)
    # ok, remediation, status_code, response, failure, evidence
    assert out["a"]["1"] is False and out["a"]["2"] == "ban" and out["a"]["3"] == 403
    assert out["a"]["6"]["source"] == "failure_policy"
    assert appsec_uris(out) == []


@pytest.mark.parametrize("failure", ["open", "size", "rewind"])
def test_141_a_body_file_that_cannot_be_read_is_unreadable_and_dropped_when_the_option_is_on(tmp_path, failure):
    (tmp_path / "body").write_bytes(b"x" * 10)
    path = "/nonexistent/body" if failure == "open" else str(tmp_path / "body")
    seek_failure = {"size": "end", "rewind": "set"}.get(failure)
    setup = f"BODY_FILE={to_lua(path)}; " + counting_open("/body", seek_failure)
    out = appsec(tmp_path, setup, conf=DROP)
    assert out["a"]["1"] is False and out["a"]["6"]["source"] == "failure_policy" and appsec_uris(out) == []


@pytest.mark.parametrize("failure", ["open", "size", "rewind"])
def test_141_a_body_file_that_cannot_be_read_goes_through_when_the_option_is_off(tmp_path, failure):
    (tmp_path / "body").write_bytes(b"x" * 10)
    path = "/nonexistent/body" if failure == "open" else str(tmp_path / "body")
    seek_failure = {"size": "end", "rewind": "set"}.get(failure)
    setup = f"BODY_FILE={to_lua(path)}; " + counting_open("/body", seek_failure)
    out = appsec(tmp_path, setup, conf={"APPSEC_DROP_UNREADABLE_BODY": "false"})
    assert out["a"]["1"] is True and out["a"]["2"] == "allow" and appsec_uris(out) == ["http://appsec:7422"]


def counting_open(path_part, seek_failure=None):
    """Lua setup: io.open of the body file hands out a proxy that counts open handles and can fail one seek mode."""
    return (
        f"local real = io.open; OPEN = 0; io.open = function(path, mode) local fh, open_err, open_errno = real(path, mode); if fh and path:find({to_lua(path_part)}, 1, true) then OPEN = OPEN + 1 "
        "local close = fh.close; return setmetatable({close = function(self) OPEN = OPEN - 1; return close(fh) end, "
        f"seek = function(_, mode, ...) if mode == {to_lua(seek_failure)} then return nil, 'seek failed' end return fh:seek(mode, ...) end, "
        "read = function(_, ...) return fh:read(...) end}, {}) end return fh, open_err, open_errno end"
    )


def test_141_an_unreadable_body_goes_through_without_it_when_the_option_is_off(tmp_path):
    out = appsec(tmp_path, UNREADABLE, conf={"APPSEC_DROP_UNREADABLE_BODY": "false"})
    request = out["requests"][-1]
    assert request["link"] == "http://appsec:7422" and request["options"]["method"] == "GET" and out["a"]["2"] == "allow"


def test_141_a_request_that_cannot_have_a_body_is_not_dropped(tmp_path):
    out = appsec(tmp_path, UNREADABLE.replace("'POST'", "'GET'"), conf=DROP)
    assert out["a"]["2"] == "allow" and out["requests"][-1]["link"] == "http://appsec:7422"


def test_163_a_grpc_stream_without_content_length_is_not_read(tmp_path):
    setup = "HTTP_VERSION = 2; ngx.var.request_method = 'POST'; ngx.var.http_content_type = 'Application/GRPC+proto'; BODY = 'never read'"
    out = appsec(tmp_path, setup, conf=DROP)
    assert out["a"]["1"] is False and not out.get("read")


def test_163_an_http2_body_without_content_length_is_read_on_a_lua_module_that_can(tmp_path):
    out = appsec(
        tmp_path,
        "ngx.config = {ngx_lua_version = 10029}; HTTP_VERSION = 2; ngx.var.request_method = 'POST'; BODY = 'payload'",
        conf=DROP,
        body=None,
    )
    request = last(out)
    assert out["read"] is True and request["body"] == "payload" and request["method"] == "POST" and out["a"]["2"] == "allow"


# --- #126: mTLS to the Local API -----------------------------------------------------------------------------------

# ngx.ssl stands in for the OpenSSL parsers: the "cdata" is the PEM text, tagged so a test can tell cert from key
NGX_SSL = r"""
package.loaded['ngx.ssl'] = {
    parse_pem_cert = function(pem) if pem:find('UNPARSABLE', 1, true) then return nil, 'bad pem' end return 'CERT:' .. pem end,
    parse_pem_priv_key = function(pem) if pem:find('UNPARSABLE', 1, true) then return nil, 'bad pem' end return 'KEY:' .. pem end,
}
"""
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


def tls_files(tmp_path, cert="CERT-PEM", key="KEY-PEM"):
    (tmp_path / "client.crt").write_text(cert)
    (tmp_path / "client.key").write_text(key)
    return {"USE_TLS_AUTH": "true", "TLS_CLIENT_CERT": str(tmp_path / "client.crt"), "TLS_CLIENT_KEY": str(tmp_path / "client.key")}


def test_126_local_api_requests_present_the_client_certificate_and_no_api_key(tmp_path):
    conf = {**tls_files(tmp_path), **LIVE, "API_URL": "https://lapi:8443"}
    out = stream.run(
        tmp_path, "assert(boot()); local a = allowed(); local h = b.Health(); emit({a=a,h=h,calls=TLS_CALLS})", conf=conf, setup=NGX_SSL + MTLS_HTTP
    )
    calls = out["calls"]
    assert [call["step"] for call in calls] == ["connect", "cert", "handshake", "request"] * 2
    assert calls[0] == {"step": "connect", "scheme": "http", "host": "lapi", "port": 8443}
    assert calls[1]["cert"] == "CERT:CERT-PEM" and calls[1]["key"] == "KEY:KEY-PEM"
    assert calls[2] == {"step": "handshake", "name": "lapi", "verify": True}
    assert calls[3]["path"] == "/v1/decisions" and calls[3]["query"] == "ip=192.0.2.1"
    assert all("x-api-key" not in call["headers"] for call in calls if call["step"] == "request")
    assert out["a"]["allowed"] is True


def test_126_the_server_certificate_is_verified_unless_the_api_switch_is_off(tmp_path):
    for api_verify, expected in (("true", True), ("false", False)):
        conf = {**tls_files(tmp_path), **LIVE, "API_URL": "https://lapi:8443", "API_SSL_VERIFY": api_verify}
        out = stream.run(tmp_path, "assert(boot()); allowed(); emit(TLS_CALLS)", conf=conf, setup=NGX_SSL + MTLS_HTTP)
        assert out[2]["verify"] is expected


def test_126_a_plain_http_local_api_cannot_carry_a_client_certificate(tmp_path):
    conf = {**tls_files(tmp_path), **LIVE, "API_URL": "http://lapi:8080"}
    out = stream.run(tmp_path, "assert(boot()); emit({a=allowed(),calls=TLS_CALLS,info=b.ConnectionInfo()})", conf=conf, setup=NGX_SSL + MTLS_HTTP)
    assert out["calls"] == {} and out["a"]["allowed"] is True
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
    conf = {**tls_files(tmp_path), **LIVE, "API_URL": "https://lapi:8443"}
    wrap = f"""
local make = package.loaded['resty.http'].new
package.loaded['resty.http'].new = function()
    local obj = make()
    local sock = obj.sock
    {breakage}
    obj.close = function() CLOSES = (CLOSES or 0) + 1 end
    return obj
end
"""
    out = stream.run(
        tmp_path, "assert(boot()); emit({a=allowed(),info=b.ConnectionInfo(),closes=CLOSES,calls=TLS_CALLS})", conf=conf, setup=NGX_SSL + MTLS_HTTP + wrap
    )
    assert out["info"]["last_sync_error"] == "Local API request failed" and out["closes"] >= 1
    assert all(call["step"] != "request" for call in out["calls"])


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


def unusable_conf(tmp_path, conf):
    conf = dict(conf)
    files = tls_files(tmp_path, cert=conf.pop("CERT_CONTENT", "CERT-PEM"), key=conf.pop("KEY_CONTENT", "KEY-PEM"))
    return {**files, **conf}


def tls_errors(out):
    return [message for level, message in out["logs"] if level == "ERR" and "TLS client authentication" in message]


@pytest.mark.parametrize("conf,error", UNUSABLE_MATERIAL)
def test_126_unusable_material_disables_the_local_api_side_only(tmp_path, conf, error):
    """The Local API requests fail like an unreachable Local API and never use the API key; AppSec still checks."""
    out = stream.run(
        tmp_path,
        "assert(boot()); local a = allowed(); local r = table.pack(b.AppSecCheck('192.0.2.1')); emit({a=a, r=r, requests=REQUESTS, logs=LOGS, info=b.ConnectionInfo()})",
        conf={**unusable_conf(tmp_path, conf), **LIVE, "APPSEC_URL": "http://appsec:7422"},
        setup=NGX_SSL + APPSEC_SETUP + "APPSEC_STATUS=403; APPSEC_BODY=json.encode({action='ban'})",
    )
    assert out["r"]["1"] is False and out["r"]["2"] == "ban"
    # no Local API request at all (so none with the API key)
    assert links(out["requests"]) == ["http://appsec:7422"]
    assert out["info"]["last_sync_error"] == "Local API request failed"
    (logged,) = tls_errors(out)
    assert error in logged and "bouncer.conf" in logged


@pytest.mark.parametrize("conf,error", UNUSABLE_MATERIAL[:2])
def test_126_unusable_material_treats_the_local_api_like_an_unreachable_one(tmp_path, conf, error):
    unreachable = stream.run(tmp_path, "assert(boot()); HTTP_ERROR='refused'; emit({a=allowed()})", conf=LIVE)
    out = stream.run(tmp_path, "assert(boot()); emit({a=allowed(), requests=REQUESTS})", conf={**unusable_conf(tmp_path, conf), **LIVE}, setup=NGX_SSL)
    assert out["a"]["allowed"] == unreachable["a"]["allowed"] is True
    assert out["requests"] == {}


def test_126_an_appsec_only_service_does_not_load_the_client_certificate(tmp_path):
    conf = {**tls_files(tmp_path), "TLS_CLIENT_CERT": "/nonexistent/client.crt", "API_URL": "", "APPSEC_URL": "http://appsec:7422"}
    out = stream.run(tmp_path, "assert(boot()); emit({logs=LOGS})", conf=conf, setup=NGX_SSL)
    assert tls_errors(out) == []


def test_126_the_stream_poller_of_an_unusable_certificate_fails_without_the_api_key(tmp_path):
    out = stream.run(
        tmp_path,
        "assert(boot()); stream({}); poll(); emit({requests=#REQUESTS, error=b.ConnectionInfo().last_sync_error})",
        conf={**tls_files(tmp_path), "TLS_CLIENT_CERT": "/nonexistent/client.crt"},
        setup=NGX_SSL,
    )
    assert out == {"requests": 0, "error": "Local API request failed"}


CONTROL_HARNESS = r"""
local safe = { array_mt = json.array_mt, null = json.null, encode = json.encode,
    decode_array_with_array_mt = function() end,
    decode = function(body) local ok, value = pcall(json.decode, body); if ok then return value end end }
package.loaded['cjson.safe'] = { new = function() return safe end }
ngx = { time = function() return 1000 end, now = function() return 1000 end,
    encode_args = function(values) return '' end }
package.loaded['crowdsec.tls_client'] = dofile(ROOT .. '/src/common/core/crowdsec/tls_client.lua')
CALLS = {}
package.loaded['resty.http'] = { new = function()
    local obj, sent = {}, false
    obj.sock = {
        setclientcert = function(_, cert, key) CALLS[#CALLS+1] = {step='cert', cert=cert, key=key} return true end,
        sslhandshake = function(_, session, name, verify) CALLS[#CALLS+1] = {step='handshake', name=name, verify=verify} return true end,
    }
    function obj.set_timeout() end
    function obj.parse_uri(_, uri) local path, query = uri:match('^https?://[^/]+(/[^?]*)%??(.*)$') return {'https', 'lapi.example', 8443, path, query} end
    function obj.connect(_, opts) CALLS[#CALLS+1] = {step='connect', verify=opts.ssl_verify} return true end
    function obj.close() end
    function obj.request(_, opts)
        CALLS[#CALLS+1] = {step='request', headers=opts.headers}
        return {status=200, headers={}, body_reader=function() if sent then return nil end sent = true return '[]' end}
    end
    return obj
end }
local control = dofile(ROOT .. '/src/common/core/crowdsec/control.lua')
local conf = { API_URL = 'https://lapi.example:8443/', API_KEY = 'bouncer-key', BOUNCING_ON_TYPE = 'all', FALLBACK_REMEDIATION = 'ban' }
"""


def control_run(tmp_path, conf_lua):
    from _crowdsec_lua_helpers import BASE_LUA, last_json, run_lua  # type: ignore

    script = BASE_LUA + f"ROOT={to_lua(str(stream.ROOT))}\n" + CONTROL_HARNESS + conf_lua
    script += "\nlocal result, err, status = control.run(conf, nil, 'decisions', {ip='192.0.2.1'}); emit({status=status, err=err, calls=CALLS})"
    return last_json(run_lua(script))


def test_126_management_requests_use_the_client_certificate(tmp_path):
    out = control_run(tmp_path, "conf.USE_TLS_AUTH = true; conf.TLS_CLIENT_CERT_PARSED = 'CERT'; conf.TLS_CLIENT_KEY_PARSED = 'KEY'")
    assert [call["step"] for call in out["calls"]] == ["connect", "cert", "handshake", "request"]
    assert out["calls"][1]["cert"] == "CERT" and out["calls"][1]["key"] == "KEY"
    assert "X-Api-Key" not in out["calls"][3]["headers"]


def test_126_management_requests_refuse_an_unusable_client_certificate(tmp_path):
    out = control_run(tmp_path, "conf.USE_TLS_AUTH = true")
    assert out["err"] == "CrowdSec Local API client certificate is unusable" and out["calls"] == {}


def test_control_requests_follow_the_api_switch(tmp_path):
    assert control_run(tmp_path, "conf.API_SSL_VERIFY = false")["calls"][0]["verify"] is False
    assert control_run(tmp_path, "")["calls"][0]["verify"] is True


# --- #80, #98, #117, #146: usage metrics ---------------------------------------------------------------------------

METRICS_TIMERS = r"""
function tick()
    for i, timer in ipairs(TIMERS) do
        if timer[1] == 900 then table.remove(TIMERS, i); timer[2](false); return end
    end
    error('no metrics timer')
end
function stream_tick()
    b.SetupStream()
    for i, timer in ipairs(TIMERS) do
        if timer[1] == 10 then table.remove(TIMERS, i); timer[2](false); return end
    end
    error('no stream timer')
end
BAN_BODY = '[{"id":7,"scope":"Ip","value":"192.0.2.9","type":"ban","duration":"3600s","origin":"CAPI"}]'
OK = {status=200, body='[]'}
"""
LAPI = {"API_URL": "http://lapi:8080"}


def metrics_posts(requests):
    return [r for r in (requests or []) if r["link"].endswith("/v1/usage-metrics")]


def metrics_items(post):
    (component,) = json.loads(post["options"]["body"])["remediation_components"]
    return component, {(i["name"], json.dumps(i["labels"], sort_keys=True)): i["value"] for i in component["metrics"][0]["items"]}


def test_80_requests_and_drops_are_counted_and_sent_once_through_the_api_key(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot())
b.SetupMetrics(); b.SetupMetrics()
RESPONSE = OK
allowed('192.0.2.1'); allowed('192.0.2.2')
RESPONSE = {status=200, body=BAN_BODY}
allowed('192.0.2.9')
RESPONSE = OK
NOW = NOW + 900
tick()
local sent = #REQUESTS
tick()
local locked = #REQUESTS
NOW = NOW + 900
tick()
emit({requests = REQUESTS, sent = sent, locked = locked, timers = #TIMERS})
""",
        conf={**LIVE, **LAPI},
        setup=METRICS_TIMERS,
    )
    posts = metrics_posts(out["requests"])
    assert len(posts) == 2 and out["locked"] == out["sent"], "one send per period, however many ticks"
    assert out["timers"] == 1, "one chain"
    post = posts[0]
    assert post["options"]["method"] == "POST" and post["options"]["headers"]["x-api-key"] == "unit-key"
    assert post["options"]["headers"]["Content-Type"] == "application/json"
    component, items = metrics_items(post)
    assert component["type"] == "lua-bouncer" and component["version"] == "unit-agent"
    assert component["feature_flags"] == []
    assert items[("processed", json.dumps({"ip_type": "ipv4"}, sort_keys=True))] == 3
    assert items[("dropped", json.dumps({"ip_type": "ipv4", "origin": "CAPI"}, sort_keys=True))] == 1
    # what was sent is not counted again
    assert metrics_items(posts[1])[1] == {}


def test_80_a_live_recheck_after_the_snapshot_is_one_request_not_two(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot())
b.SetupMetrics()
-- the first request finds no snapshot, queries the Local API, and the snapshot is published while it waits
BEFORE_RESPONSE = function() BEFORE_RESPONSE = nil; stream({}); stream_tick() end
RESPONSE = OK
allowed('192.0.2.1')
RESPONSE = OK
NOW = NOW + 900
tick()
emit({requests = REQUESTS})
""",
        setup=METRICS_TIMERS,
        conf=LAPI,
    )
    (post,) = metrics_posts(out["requests"])
    assert metrics_items(post)[1][("processed", json.dumps({"ip_type": "ipv4"}, sort_keys=True))] == 1


def test_80_the_setting_turns_the_metrics_off(tmp_path):
    out = stream.run(
        tmp_path,
        "assert(boot()); b.SetupMetrics(); allowed(); emit({timers=#TIMERS, keys=CACHE:get_keys()})",
        conf={**LIVE, "USAGE_METRICS": "false"},
        setup=METRICS_TIMERS,
    )
    assert out["timers"] == 0 and not any("metrics_" in key for key in out["keys"])


def test_80_an_appsec_only_service_sends_no_metrics(tmp_path):
    out = stream.run(
        tmp_path, "assert(boot()); b.SetupMetrics(); emit({timers=#TIMERS})", conf={"API_URL": "", "APPSEC_URL": "http://appsec:7422"}, setup=METRICS_TIMERS
    )
    assert out["timers"] == 0


def test_80_nothing_is_sent_before_the_first_period_and_a_worker_that_exits_sets_no_timer(tmp_path):
    out = stream.run(tmp_path, "assert(boot()); b.SetupMetrics(); emit({delay=TIMERS[1][1], requests=#REQUESTS})", conf=LAPI, setup=METRICS_TIMERS)
    assert out == {"delay": 900, "requests": 0}
    out = stream.run(
        tmp_path,
        "assert(boot()); b.SetupMetrics(); emit({timers=#TIMERS})",
        conf=LAPI,
        setup=METRICS_TIMERS + "ngx.worker.exiting = function() return true end",
    )
    assert out["timers"] == 0


def test_80_a_failed_send_keeps_the_counts_for_the_next_one(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot()); b.SetupMetrics()
RESPONSE = OK; allowed()
RESPONSE = {status=500, body=''}
NOW = NOW + 900; tick()
RESPONSE = OK
NOW = NOW + 900; tick()
emit({requests = REQUESTS, logs = LOGS})
""",
        conf={**LIVE, **LAPI},
        setup=METRICS_TIMERS,
    )
    posts = metrics_posts(out["requests"])
    assert len(posts) == 2 and metrics_items(posts[0])[1] == metrics_items(posts[1])[1] != {}
    assert any("failed to send metrics" in message for _, message in out["logs"])


def test_80_a_local_api_without_the_endpoint_gets_one_warning_and_no_more_sends(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot()); b.SetupMetrics()
RESPONSE = OK; allowed()
RESPONSE = {status=404, body=''}
NOW = NOW + 900; tick()
NOW = NOW + 900; tick()
NOW = NOW + 900; tick()
emit({requests = REQUESTS, logs = LOGS})
""",
        conf={**LIVE, **LAPI},
        setup=METRICS_TIMERS,
    )
    assert len(metrics_posts(out["requests"])) == 1, "no POST after the 404, whatever the period"
    warnings = [m for level, m in out["logs"] if level == "WARN" and "metrics" in m]
    assert len(warnings) == 1 and "HTTP 404" in warnings[0] and "CROWDSEC_USAGE_METRICS=no" in warnings[0]


def test_80_workers_and_services_of_one_credential_share_one_bucket_and_one_send(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot())
local first = b
-- a second worker/service: another private copy of the module on the same shared dicts, same Local API and key
package.loaded['crowdsec.lib.bouncer'] = nil
local second = dofile(ROOT .. '/src/common/core/crowdsec/lib/bouncer.lua')
assert(second.init(CONF, 'unit-agent', 'p|', 'policy', {'alias'}))
first.SetupMetrics(); second.SetupMetrics()
RESPONSE = OK
first.allowIp('192.0.2.7'); second.allowIp('192.0.2.8')
NOW = NOW + 900
tick(); tick()
emit({requests = REQUESTS})
""",
        conf={**LIVE, **LAPI},
        setup=METRICS_TIMERS,
    )
    (post,) = metrics_posts(out["requests"])
    assert metrics_items(post)[1][("processed", json.dumps({"ip_type": "ipv4"}, sort_keys=True))] == 2


def test_80_a_different_api_key_is_a_different_bouncer_with_its_own_send(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot())
local first = b
package.loaded['crowdsec.lib.bouncer'] = nil
local second = dofile(ROOT .. '/src/common/core/crowdsec/lib/bouncer.lua')
local other = CONF .. '.other'
local content = io.open(CONF):read('a'):gsub('API_KEY=unit%-key', 'API_KEY=other-key')
io.open(other, 'w'):write(content):close()
assert(second.init(other, 'unit-agent', 'p|', 'policy', {'alias'}))
first.SetupMetrics(); second.SetupMetrics()
RESPONSE = OK
first.allowIp('192.0.2.7'); second.allowIp('192.0.2.8')
NOW = NOW + 900
tick(); tick()
emit({requests = REQUESTS})
""",
        conf={**LIVE, **LAPI},
        setup=METRICS_TIMERS,
    )
    keys = sorted(post["options"]["headers"]["x-api-key"] for post in metrics_posts(out["requests"]))
    assert keys == ["other-key", "unit-key"]


def test_80_active_decisions_are_a_gauge_of_the_stream_snapshot(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot())
local function origin(d, name) d.origin = name; return d end
stream({origin(decision(7, '192.0.2.7', 'Ip', 'ban', '3600s'), 'cscli'), origin(decision(8, '2001:db8::/64', 'Range', 'ban', '3600s'), 'cscli'), origin(decision(9, '192.0.2.9', 'Ip', 'ban', '3600s'), 'cscli')}); poll()
b.SetupMetrics()
RESPONSE = OK
NOW = NOW + 900
tick()
emit({requests = REQUESTS})
""",
        setup=METRICS_TIMERS,
        conf=LAPI,
    )
    (post,) = metrics_posts(out["requests"])
    items = json.loads(post["options"]["body"])["remediation_components"][0]["metrics"][0]["items"]
    gauges = {(i["labels"]["ip_type"], i["labels"]["origin"]): i["value"] for i in items if i["name"] == "active_decisions"}
    assert gauges == {("ipv4", "cscli"): 2, ("ipv6", "cscli"): 1}


# A recording proxy of the shared dict: every call on a metrics key is noted, a full dict is simulated for the metrics keys
# (the evicting calls would drop other entries, i.e. ban records, to make room) and, while SCHED is set, every call yields
# first so coroutines acting as workers interleave at each shared dict access.
RECORDING_DICT = r"""
CALLS, EVICTIONS, SCHED, FULL, FULL_REGISTRY = {}, {}, false, false, false
RCACHE = setmetatable({}, {__index = function(_, name)
    local f = CACHE[name]
    if type(f) ~= 'function' then return f end
    return function(self, key, ...)
        if SCHED and coroutine.isyieldable() then coroutine.yield() end
        local extra = {...}
        if type(key) == 'string' and key:find('metrics_', 1, true) then
            CALLS[#CALLS+1] = {name, key}
            local evicts = name == 'set' or name == 'add' or (name == 'incr' and extra[2] ~= nil)
            if FULL and (name == 'safe_set' or name == 'safe_add') then return nil, 'no memory' end
            if FULL_REGISTRY and key:find('registry_%d') and (name == 'safe_set' or name == 'safe_add') then return nil, 'no memory' end
            if FULL and evicts and (name ~= 'incr' or CACHE.data[key] == nil) then
                EVICTIONS[#EVICTIONS+1] = {name, key}
                return nil, 'no memory', true
            end
        end
        return f(CACHE, key, ...)
    end
end})
ngx.shared.crowdsec_cache = RCACHE
"""


def evicting(out):
    """The recorded evicting calls on metrics keys: simulated evictions, and any plain set/add (an empty Lua table is {})."""
    return [*(out["evictions"] or []), *[c for c in (out["calls"] or []) if c[0] in ("set", "add")]]


def test_80_metrics_never_use_an_evicting_write_on_the_enforcement_dict(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot()); b.SetupMetrics()
RESPONSE = {status=200, body=BAN_BODY}
for i = 1, 3 do allowed('192.0.2.1') end
b.allowIp('192.0.2.9')
RESPONSE = OK
NOW = NOW + 900
tick()
emit({calls = CALLS, evictions = EVICTIONS, requests = REQUESTS})
""",
        conf={**LIVE, **LAPI},
        setup=METRICS_TIMERS + RECORDING_DICT,
    )
    assert len(metrics_posts(out["requests"])) == 1, "the metrics still go out"
    assert evicting(out) == [], "set/add allocate and may evict: only safe_* may touch the dict"


def test_80_a_full_dict_drops_the_metric_samples_and_evicts_nothing(tmp_path):
    out = stream.run(
        tmp_path,
        """
assert(boot()); b.SetupMetrics()
FULL = true
RESPONSE = {status=200, body=BAN_BODY}
local ret
for i = 1, 20 do ret = allowed('192.0.2.1') end
local banned = allowed('192.0.2.9')
RESPONSE = OK
NOW = NOW + 900
tick()
emit({calls = CALLS, evictions = EVICTIONS, banned = banned, logs = LOGS, requests = REQUESTS})
""",
        conf={**LIVE, **LAPI},
        setup=METRICS_TIMERS + RECORDING_DICT,
    )
    assert evicting(out) == [], "no write of the metrics could have evicted a ban record"
    assert out["banned"]["allowed"] is False, "enforcement is unaffected"
    errors = [m for _, m in out["logs"] if "failed to" in m and "metric" in m]
    assert 1 <= len(errors) <= 3, "a full dict logs once a minute, not once per request"
    for post in metrics_posts(out["requests"]):
        assert metrics_items(post)[1] == {}


SLOTS = r"""
local metrics = require('crowdsec.lib.metrics')
local function request() return {status = 200} end
local function reported(m)
    local items = {}
    for _, i in ipairs(json.decode((m:toJson(900))).remediation_components[1].metrics[1].items) do items[i.name .. (i.labels.ip_type or '')] = i.value end
    return items
end
local function listed(m)
    local keys = {}
    for slot = 1, 512 do
        local key = RCACHE:get(m.prefix .. 'registry_' .. slot)
        if key then keys[#keys+1] = key end
    end
    return keys
end
"""


def direct(tmp_path, body):
    return stream.run(tmp_path, body, setup=RECORDING_DICT)


def test_80_registrations_interleaved_between_workers_lose_no_counter(tmp_path):
    out = direct(
        tmp_path,
        SLOTS + """
local function interleave(bucket, first_steps)
    local m = metrics.new(RCACHE, 'unit-agent', request, bucket)
    local workers = {
        coroutine.create(function() m:increment('processed', 1, {ip_type = 'ipv4'}) end),
        coroutine.create(function() m:increment('processed', 1, {ip_type = 'ipv6'}) end),
        coroutine.create(function() m:increment('processed', 1, {ip_type = 'ipv6'}) end),
    }
    SCHED = true
    for _ = 1, first_steps do coroutine.resume(workers[1]) end
    local alive = true
    while alive do
        alive = false
        for _, w in ipairs(workers) do
            if coroutine.status(w) == 'suspended' then coroutine.resume(w); alive = true end
        end
    end
    SCHED = false
    return reported(m)
end
local results = {}
for steps = 0, 8 do results[#results+1] = interleave('race' .. steps, steps) end
emit({results = results, calls = CALLS, evictions = EVICTIONS})
""",
    )
    assert len(out["results"]) == 9
    for steps, items in enumerate(out["results"]):
        assert items == {"processedipv4": 1, "processedipv6": 2}, f"worker 1 ran {steps} steps alone: every incremented counter must be reported"
    assert evicting(out) == []


def test_80_a_counter_that_cannot_be_registered_is_dropped_whole_and_retried_later(tmp_path):
    out = direct(
        tmp_path,
        SLOTS + """
local m = metrics.new(RCACHE, 'unit-agent', request, 'retry')
FULL = true
m:increment('processed', 1, {ip_type = 'ipv4'})
FULL = false
m:increment('processed', 1, {ip_type = 'ipv4'})
emit({items = reported(m)})
""",
    )
    assert out["items"] == {"processedipv4": 1}, "the sample counted while the dict was full is dropped, the next one is reported"


def test_80_failed_slot_writes_consume_no_registry_capacity(tmp_path):
    out = direct(
        tmp_path,
        SLOTS + """
local m = metrics.new(RCACHE, 'unit-agent', request, 'leak')
FULL_REGISTRY = true
for i = 1, 600 do m:increment('processed', 1, {ip_type = 'gone' .. i}) end
FULL_REGISTRY = false
m:increment('processed', 1, {ip_type = 'ipv4'})
m:increment('processed', 1, {ip_type = 'ipv6'})
emit({items = reported(m), listed = listed(m), calls = CALLS, evictions = EVICTIONS})
""",
    )
    assert out["items"] == {"processedipv4": 1, "processedipv6": 1}, "no capacity was lost to the failed registrations"
    assert sorted(out["listed"]) == ["processed/ip_type=ipv4&", "processed/ip_type=ipv6&"]
    assert evicting(out) == []


def test_80_a_full_registry_fails_the_registration_without_looping_or_evicting(tmp_path):
    out = direct(
        tmp_path,
        SLOTS + """
local m = metrics.new(RCACHE, 'unit-agent', request, 'full')
for i = 1, 512 do assert(m:add('c' .. i, 1) == 1) end
local before = #CALLS
local value = m:add('one-too-many', 1)
local probes = #CALLS - before
local again = m:add('c7', 1)
local items = reported(m)
local n = 0
for _ in pairs(items) do n = n + 1 end
emit({value = value, probes = probes, again = again, n = n, c7 = items.c7, extra = items['one-too-many'], calls = CALLS, evictions = EVICTIONS, logs = LOGS})
""",
    )
    assert out.get("value") is None, "the sample of the 513th counter is dropped"
    assert out["probes"] <= 512 * 2 + 10, "the search is bounded by the table size"
    assert out["again"] == 2 and out["n"] == 512 and out["c7"] == 2 and out.get("extra") is None
    assert len([m for _, m in out["logs"] if "too many metric keys" in m]) == 1
    assert evicting(out) == []
