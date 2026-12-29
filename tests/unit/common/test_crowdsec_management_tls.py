"""Certificate check of the management requests, from a rendered configuration to the options given to the HTTP client.

These requests send the machine login and password to the Local API, so only an explicit ``API_SSL_VERIFY=false``
may turn the check off: the value inherited from ``SSL_VERIFY`` (the AppSec switch) must not.
"""

import pytest
from _lua_state_helpers import LUA  # type: ignore

import test_crowdsec_bouncer_live_coverage_lua as live  # type: ignore
from test_crowdsec_upstream_port_lua import NGX_SSL, tls_files  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

# Records what control.lua hands to the client: the connect and request options, or the handshake with a client certificate
RECORDING_HTTP = r"""
local CALLS = {}
package.loaded['resty.http'].new = function()
    local obj = {}
    obj.sock = {
        setclientcert = function() return true end,
        sslhandshake = function(_, _, _, verify) CALLS[#CALLS+1] = {step='handshake', verify=verify} return true end,
    }
    function obj.set_timeout() end
    function obj.close() end
    function obj.parse_uri(_, link)
        local host, port, path = link:match('^https://([^:/]+):(%d+)(/[^?]*)')
        return {'https', host, tonumber(port), path, link:match('%?(.*)$') or ''}
    end
    function obj.connect(_, opts)
        -- with a client certificate this is the plain TCP connect, the TLS check is in sslhandshake
        if opts.path then CALLS[#CALLS+1] = {step='connect', verify=opts.ssl_verify} end
        return true
    end
    function obj.request(_, opts)
        CALLS[#CALLS+1] = {step='request', path=opts.path, verify=opts.ssl_verify}
        local body = opts.path == '/v1/watchers/login' and '{"token":"management-token"}' or '[]'
        local sent = false
        return {status=200, headers={}, body_reader=function() if sent then return nil end sent = true return body end}
    end
    return obj
end
"""


@pytest.mark.parametrize("client_certificate", [False, True], ids=["api-key", "client-certificate"])
@pytest.mark.parametrize(
    "api,appsec,expected",
    [
        (None, "false", True),  # default install: CROWDSEC_API_SSL_VERIFY empty, CROWDSEC_APPSEC_SSL_VERIFY=no
        (None, "true", True),
        ("true", "false", True),
        ("false", "false", False),
        ("false", "true", False),
    ],
)
def test_management_requests_verify_unless_the_api_switch_is_explicitly_off(tmp_path, client_certificate, api, appsec, expected):
    conf = {
        "API_URL": "https://lapi:8443",
        "MANAGEMENT_LOGIN": '"machine"',
        "MANAGEMENT_PASSWORD": '"password"',
        "SSL_VERIFY": appsec,
        **({"API_SSL_VERIFY": api} if api else {}),
        **(tls_files(tmp_path) if client_certificate else {}),
    }
    body = RECORDING_HTTP + "local data, err = b.Control('allowlists', {}); result({ok = data ~= nil, err = err, calls = CALLS})"
    out = live.run(tmp_path, body, conf=conf, setup=NGX_SSL)
    assert out["ok"] is True, out.get("err")
    requests = [call for call in out["calls"] if call["step"] == "request"]
    assert [call["path"] for call in requests] == ["/v1/watchers/login", "/v1/allowlists"]
    checks = [call for call in out["calls"] if call["step"] == ("handshake" if client_certificate else "connect")]
    assert [call["verify"] for call in checks] == [expected, expected]
    assert [call["verify"] for call in requests] == [expected, expected]
