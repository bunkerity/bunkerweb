"""DEV-35 port, lane L-LUA-SEC: ``headers`` cookie Secure flag, ``country`` allowlist fail-open, ``limit`` global cap.

Ports of dev ``30f4146b2``, ``8cb926942`` and ``252c9c166``, written against the 1.7 plugins (country resolves the
client once in ``fill_ctx()`` and reads ``ctx.bw.country``).
"""

import pytest
from _lua_sec_helpers import requires_lua, run  # type: ignore

pytestmark = requires_lua

HEADER_VARS = {
    "STRICT_TRANSPORT_SECURITY": "",
    "CONTENT_SECURITY_POLICY": "",
    "REFERRER_POLICY": "",
    "PERMISSIONS_POLICY": "",
    "X_FRAME_OPTIONS": "",
    "X_CONTENT_TYPE_OPTIONS": "",
    "X_DNS_PREFETCH_CONTROL": "",
    "CONTENT_SECURITY_POLICY_REPORT_ONLY": "no",
    "KEEP_UPSTREAM_HEADERS": "",
    "REMOVE_HEADERS": "",
    "COOKIE_AUTO_SECURE_FLAG": "yes",
}


def respond(upstream):
    lua_vars = ", ".join(f'{k} = "{v}"' for k, v in HEADER_VARS.items())
    return run(
        "headers",
        f"""
VARIABLES = {{ {lua_vars} }}
STORE["plugin_headers_custom_headers"] = {{ global = {{}} }}
ngx.header = {{ {upstream} }}
PLUGIN:new(ctx({{ scheme = "https" }})):header()
local cookie = ngx.header["Set-Cookie"]
emit("cookie", type(cookie) == "table" and table.concat(cookie, " | ") or cookie)
""",
    )["cookie"]


# ---------------------------------------------------------------- 30f4146b2
class TestCookieSecureFlag:
    @pytest.mark.parametrize(
        "cookie",
        [
            "sid=abc; Path=/secure; HttpOnly",
            "my_secure_sid=Zx; Path=/; HttpOnly",
            "a=b; Domain=secure.example.com",
            "a=secure",
            "a=b; Secured=1",
            "a=b; NotSecure",
        ],
    )
    def test_the_word_secure_outside_the_attributes_does_not_count(self, cookie):
        assert respond(f'["Set-Cookie"] = "{cookie}"') == f"{cookie}; Secure"

    @pytest.mark.parametrize(
        "cookie",
        ["a=1; Secure", "a=1; secure", "a=1; SECURE; HttpOnly", "a=1;Secure", "a=1; HttpOnly;  Secure ; Path=/", "a=1; Path=/; Secure"],
    )
    def test_an_existing_secure_attribute_is_never_doubled(self, cookie):
        assert respond(f'["Set-Cookie"] = "{cookie}"') == cookie

    def test_the_check_is_per_cookie_in_a_list(self):
        assert respond('["Set-Cookie"] = { "my_secure_sid=Zx; Path=/", "b=2; Secure" }') == "my_secure_sid=Zx; Path=/; Secure | b=2; Secure"


# ---------------------------------------------------------------- 8cb926942
def country_access(variables, country):
    lua_vars = ", ".join(f'{k} = "{v}"' for k, v in {"WHITELIST_COUNTRY": "", "BLACKLIST_COUNTRY": "", "COUNTRY_IGNORE_URI": "", **variables}.items())
    return run(
        "country",
        f"""
VARIABLES = {{ {lua_vars} }}
DENY_STATUS = 444
local c = ctx({{ remote_addr = "203.0.113.5", ip_is_global = true, country = {country} }})
local r = PLUGIN:new(c):access()
emit("ret", r.ret) emit("status", r.status) emit("msg", r.msg) emit("id", r.data and r.data.id)
emit("country", r.data and r.data.country)
emit("metrics", table.concat(METRICS, ","))
local n = 0 for _ in pairs(CACHE) do n = n + 1 end
emit("cached", n)
""",
    )


class TestCountryLookupFailure:
    @pytest.mark.parametrize("country", ["nil", '"unknown"'])
    @pytest.mark.parametrize("variables", [{"WHITELIST_COUNTRY": "FR"}, {"WHITELIST_COUNTRY": "FR", "BLACKLIST_COUNTRY": "CN"}])
    def test_an_unresolved_country_under_a_whitelist_is_denied_and_not_cached(self, variables, country):
        out = country_access(variables, country)
        assert (out["ret"], out["status"]) == ("true", "444")
        assert out["msg"].startswith("can't get country of client IP 203.0.113.5")
        assert (out["id"], out["country"]) == ("country", "unknown")
        assert out["metrics"] == "counters:failed_country=1"
        assert out["cached"] == "0"

    @pytest.mark.parametrize("country", ["nil", '"unknown"'])
    def test_with_a_blacklist_only_a_failed_lookup_still_passes(self, country):
        out = country_access({"BLACKLIST_COUNTRY": "CN"}, country)
        assert (out["ret"], out["status"]) == ("false", "nil")
        assert out["cached"] == "0"


# ---------------------------------------------------------------- 252c9c166
@pytest.mark.parametrize(("global_rate", "last_status", "last_scope"), [("100r/s", "nil", "nil"), ("1r/s", "429", "global")])
def test_use_limit_req_no_ignores_the_url_rules_even_with_the_global_cap_on(global_rate, last_status, last_scope):
    """The service opts out of the per-URL rules (which come from the global defaults); the aggregate cap stays its own switch."""
    out = run(
        "limit",
        f"""
VARIABLES = {{ USE_LIMIT_REQ = "no", USE_LIMIT_REQ_GLOBAL = "yes" }}
STORE["plugin_limit_rules"] = {{ global = {{ ["/"] = "1r/s" }} }}
STORE["plugin_limit_global_rules"] = {{ global = "{global_rate}" }}
for i = 1, 3 do
    local r = PLUGIN:new(ctx()):access()
    emit("status" .. i, r.status) emit("scope" .. i, r.data and r.data.scope) emit("msg" .. i, r.msg)
end
""",
    )
    assert out["status3"] == last_status
    assert out["scope3"] == last_scope
    if last_status == "nil":
        assert out["msg3"] == "no rule for /"


def test_use_limit_req_yes_still_applies_the_global_url_rules():
    out = run(
        "limit",
        """
VARIABLES = { USE_LIMIT_REQ = "yes", USE_LIMIT_REQ_GLOBAL = "no" }
STORE["plugin_limit_rules"] = { global = { ["/"] = "1r/s" } }
STORE["plugin_limit_global_rules"] = {}
for i = 1, 3 do
    local r = PLUGIN:new(ctx()):access()
    emit("status" .. i, r.status)
end
""",
    )
    assert out["status3"] == "429"
