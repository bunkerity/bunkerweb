"""Behaviour of ``limit.lua``: under vs over the rate, per-URL rules, the global cap, init.

Runs the real plugin under plain Lua (see ``_lua_request_helpers``). The clock is the harness's
``NOW`` and the counters live in a fake datastore, so the windows are deterministic.
"""

import json
from pathlib import Path

import pytest
from _lua_request_helpers import requires_lua, run

pytestmark = requires_lua

SETUP = r"""
VARIABLES = { USE_LIMIT_REQ = "yes" }
STORE["plugin_limit_rules"] = { global = RULES }
STORE["plugin_limit_global_rules"] = { global = GLOBAL_RATE }
"""


def requests(rules, uris, *, global_rate="nil", advance=0, mode="block", pre=""):
    """Send one request per entry of ``uris``; emit ``status<i>``, ``msg<i>`` and ``rate<i>``."""
    quoted = ", ".join(f'"{u}"' for u in uris)
    return run(
        "limit",
        f"""
RULES = {rules}
GLOBAL_RATE = {global_rate}
{SETUP}
SECURITY_MODE = "{mode}"
{pre}
for i, uri in ipairs({{ {quoted} }}) do
    if i == {len(uris)} then NOW = NOW + {advance} end
    local r = PLUGIN:new(ctx({{ uri = uri }})):access()
    emit("status" .. i, r.status) emit("msg" .. i, r.msg) emit("ret" .. i, r.ret)
    emit("rate" .. i, r.data and r.data.current_rate) emit("scope" .. i, r.data and r.data.scope)
end
emit("metrics", metric_keys())
""",
    )


class TestPerUriRate:
    RULES = '{ ["/"] = "2r/s" }'

    def test_requests_within_the_rate_pass(self):
        out = requests(self.RULES, ["/", "/"])
        assert out["status1"] == out["status2"] == "nil"
        assert out["msg2"].startswith("client IP 1.2.3.4 is not limited for URL /")

    def test_request_over_the_rate_is_429_with_the_counted_rate(self):
        out = requests(self.RULES, ["/", "/", "/"])
        assert out["status3"] == "429"
        assert out["rate3"] == "3"
        assert out["msg3"] == "client IP 1.2.3.4 is limited for URL / (current rate = 3r/s and max rate = 2r/s)"
        assert out["metrics"] == "counters:limited_uri_/"

    def test_the_window_slides_so_a_later_request_passes_again(self):
        out = requests(self.RULES, ["/", "/", "/", "/"], advance=5)
        assert out["status3"] == "429"
        assert out["status4"] == "nil"

    def test_detect_mode_reports_instead_of_claiming_a_block(self):
        out = requests(self.RULES, ["/", "/", "/"], mode="detect")
        assert out["msg3"].startswith("detected client IP 1.2.3.4 limit for URL /")

    def test_a_url_rule_beats_the_catch_all(self):
        out = requests('{ ["/"] = "100r/s", ["^/login"] = "1r/s" }', ["/login", "/login", "/other", "/other"])
        assert out["status2"] == "429"
        assert out["status4"] == "nil"
        assert out["metrics"] == "counters:limited_uri_^/login"

    def test_no_matching_rule_and_no_catch_all_lets_the_request_through(self):
        out = requests('{ ["^/login"] = "1r/s" }', ["/other"])
        assert out["status1"] == "nil"
        assert out["msg1"] == "no rule for /other"


class TestGlobalRate:
    def test_the_aggregate_cap_applies_before_any_url_rule(self):
        out = requests('{ ["/"] = "100r/s" }', ["/a", "/b"], global_rate='"1r/s"')
        assert out["status1"] == "nil"
        assert out["status2"] == "429"
        assert out["scope2"] == "global"
        assert out["metrics"] == "counters:limited_global"


class TestGuards:
    def test_whitelisted_client_is_never_counted(self):
        out = requests('{ ["/"] = "1r/s" }', ["/", "/", "/"], pre="WHITELISTED = true")
        assert {out["status1"], out["status2"], out["status3"]} == {"nil"}
        assert out["msg3"] == "client is whitelisted"

    def test_disabled_service_is_not_limited(self):
        out = run(
            "limit",
            r"""
VARIABLES = { USE_LIMIT_REQ = "no", USE_LIMIT_REQ_GLOBAL = "no" }
STORE["plugin_limit_rules"] = { global = { ["/"] = "1r/s" } }
local r = PLUGIN:new(ctx()):access()
emit("msg", r.msg) emit("status", r.status)
""",
        )
        assert out["msg"] == "limit request not enabled"
        assert out["status"] == "nil"

    @pytest.mark.parametrize(("global_rate", "last_status", "last_scope"), [("100r/s", "nil", "nil"), ("1r/s", "429", "global")])
    def test_use_limit_req_no_ignores_the_url_rules_even_with_the_global_cap_on(self, global_rate, last_status, last_scope):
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

    def test_a_datastore_failure_is_an_error_not_a_pass(self):
        out = requests('{ ["/"] = "1r/s" }', ["/"], pre='DS_ERR = "boom"')
        assert out["ret1"] == "false"
        assert out["msg1"] == "limit_req_local failed : boom"


def test_init_stores_the_rules_per_service():
    out = run(
        "limit",
        r"""
VARIABLES = { USE_LIMIT_REQ = "yes" }
MULTI_VARS = { ["www.example.com"] = { USE_LIMIT_REQ = "yes", LIMIT_REQ_URL = "/api", LIMIT_REQ_RATE = "5r/m",
                                       USE_LIMIT_REQ_GLOBAL = "yes", LIMIT_REQ_GLOBAL_RATE = "50r/s" },
               other = { USE_LIMIT_REQ = "no", LIMIT_REQ_URL = "/x", LIMIT_REQ_RATE = "1r/s" } }
local r = PLUGIN:new(ctx()):init()
emit("msg", r.msg) emit("rate", STORE["plugin_limit_rules"]["www.example.com"]["/api"])
emit("other", STORE["plugin_limit_rules"].other) emit("global", STORE["plugin_limit_global_rules"]["www.example.com"])
""",
    )
    assert out["msg"] == "successfully loaded 1 limit rules for requests"
    assert out["rate"] == "5r/m"
    assert out["other"] == "nil"
    assert out["global"] == "50r/s"


@pytest.mark.parametrize("unit", ["s", "m", "h", "d"])
def test_every_rate_unit_is_a_counted_window(unit):
    out = requests(f'{{ ["/"] = "1r/{unit}" }}', ["/", "/"])
    assert out["status1"] == "nil"
    assert out["status2"] == "429"


CAPJS = '{ USE_ANTIBOT = "capjs", ANTIBOT_URI = "/challenge" }'
ALTCHA = '{ USE_ANTIBOT = "altcha", ANTIBOT_URI = "/challenge" }'


def counter_key(uri, *, arg="1", getvar=CAPJS, frame="capjs", method="GET"):
    """The counter key for a challenge frame request."""
    arg_lua = "nil" if arg is None else f'"{arg}"'
    out = run(
        "limit",
        f"""
VARIABLES = {{ USE_LIMIT_REQ = "yes" }}
STORE["plugin_limit_rules"] = {{ global = {{ ["/"] = "2r/s" }} }}
STORE["plugin_limit_global_rules"] = {{ global = nil }}
GETVAR = {getvar}
ngx.var.arg_{frame}_frame = {arg_lua}
emit("key", PLUGIN:new(ctx({{ uri = "{uri}", request_method = "{method}" }})):counter_key())
""",
    )
    return out["key"]


class TestCounterKey:
    PLAIN = "plugin_limit_www.example.com1.2.3.4"

    @pytest.mark.parametrize("frame,provider", [("capjs", CAPJS), ("altcha", ALTCHA)])
    def test_challenge_frame_gets_its_own_counter(self, frame, provider):
        assert counter_key("/challenge", frame=frame, getvar=provider) == f"{self.PLAIN}/challenge?{frame}_frame=1"

    @pytest.mark.parametrize(
        ("uri", "arg", "getvar"),
        [
            ("/challenge", None, CAPJS),
            ("/challenge", "2", CAPJS),
            ("/other", "1", CAPJS),
            ("/challenge", "1", '{ USE_ANTIBOT = "captcha", ANTIBOT_URI = "/challenge" }'),
            ("/challenge", "1", '{ USE_ANTIBOT = "no", ANTIBOT_URI = "/challenge" }'),
        ],
    )
    def test_every_other_request_keeps_the_plain_counter(self, uri, arg, getvar):
        assert counter_key(uri, arg=arg, getvar=getvar) == f"{self.PLAIN}{uri}"

    @pytest.mark.parametrize(
        ("uri", "arg", "method", "provider"),
        [
            ("/challenge", None, "GET", ALTCHA),
            ("/challenge", "2", "GET", ALTCHA),
            ("/other", "1", "GET", ALTCHA),
            ("/other", "1", "POST", ALTCHA),
            ("/challenge", "1", "GET", CAPJS),
        ],
    )
    def test_other_requests_keep_plain_counter_on_altcha_frame_flag(self, uri, arg, method, provider):
        assert counter_key(uri, arg=arg, method=method, getvar=provider, frame="altcha") == f"{self.PLAIN}{uri}"

    @pytest.mark.parametrize("frame,provider", [("capjs", CAPJS), ("altcha", ALTCHA)])
    def test_default_rate_allows_normal_solve_but_caps_each_bucket(self, frame, provider):
        manifest = Path(__file__).resolve().parents[3] / "src/common/core/limit/plugin.json"
        settings = json.loads(manifest.read_text(encoding="utf-8"))["settings"]
        rate = settings["LIMIT_REQ_RATE"]["default"]
        out = run(
            "limit",
            f"""
VARIABLES = {{ USE_LIMIT_REQ = "yes" }}
STORE["plugin_limit_rules"] = {{ global = {{ ["/"] = "{rate}" }} }}
STORE["plugin_limit_global_rules"] = {{ global = nil }}
GETVAR = {provider}
for i, query in ipairs({{ "0", "1", "0", "1", "0", "1", "0", "1", "0" }}) do
    ngx.var.arg_{frame}_frame = query
    local method = (i == 3 or i == 7 or i == 8) and "POST" or "GET"
    local r = PLUGIN:new(ctx({{ uri = "/challenge", request_method = method }})):access()
    emit("status" .. i, r.status)
end
""",
        )
        # page, frame, POST: 3 requests, 2 in the page bucket and 1 in the frame bucket.
        assert [out[f"status{i}"] for i in range(1, 5)] == ["nil"] * 4
        if frame == "capjs":
            assert out["status5"] == out["status6"] == "429"
        else:
            # The favicon's redirect also fetches the page. Both GET buckets and the proof POST stay bounded.
            assert [out[f"status{i}"] for i in range(5, 10)] == ["nil", "429", "nil", "429", "429"]


# Lua pattern and PCRE agree on it: the sign-in page with an optional format suffix.
SIGN_IN = "^/users/sign_in[^/]*$"

# One Redis script run per counter key, keeping the timestamps the plugin would get back.
REDIS = r"""
REDIS_DS = {}
local base_init = PLUGIN.initialize
PLUGIN.initialize = function(self, c)
    base_init(self, c)
    self.use_redis = true
    self.clusterstore = {
        connect = function() return true end,
        close = function() end,
        call = function(_, _, _, _, key, _, _, now)
            REDIS_DS[key] = REDIS_DS[key] or {}
            table.insert(REDIS_DS[key], now)
            local copy = {}
            for i, v in ipairs(REDIS_DS[key]) do copy[i] = v end
            return copy
        end,
    }
end
"""


def paths(rules, pairs, *, redis=False):
    """Send one request per ``(request_uri, uri)`` pair; also emit the counter keys that were written."""
    requests_lua = ", ".join(f'{{ "{raw}", "{uri}" }}' for raw, uri in pairs)
    return run(
        "limit",
        f"""
RULES = {rules}
GLOBAL_RATE = nil
{SETUP}
{REDIS if redis else ""}
for i, request in ipairs({{ {requests_lua} }}) do
    local r = PLUGIN:new(ctx({{ request_uri = request[1], uri = request[2] }})):access()
    emit("status" .. i, r.status) emit("msg" .. i, r.msg)
end
local keys = {{}}
for key in pairs({"REDIS_DS" if redis else "DS"}) do keys[#keys + 1] = key end
table.sort(keys)
emit("keys", table.concat(keys, " "))
emit("metrics", metric_keys())
""",
    )


@pytest.mark.parametrize("redis", [False, True], ids=["local", "redis"])
class TestEncodedSlash:
    RULES = f'{{ ["/"] = "100r/s", ["{SIGN_IN}"] = "1r/s" }}'
    CLIENT = "www.example.com1.2.3.4"

    def test_two_spellings_share_the_counter_of_the_rule(self, redis):
        out = paths(self.RULES, [("/users/sign_in.a%2Fx", "/users/sign_in.a/x"), ("/users/sign_in.b%2Fy", "/users/sign_in.b/y")], redis=redis)
        assert out["status1"] == "nil"
        assert out["status2"] == "429"
        assert out["msg2"] == "client IP 1.2.3.4 is limited for URL /users/sign_in.b/y (current rate = 2r/s and max rate = 1r/s)"
        assert out["metrics"] == f"counters:limited_uri_{SIGN_IN}"
        assert f"plugin_limit_rule_{self.CLIENT}{SIGN_IN}" in out["keys"]

    def test_the_counter_of_the_path_is_unchanged(self, redis):
        out = paths(self.RULES, [("/users/sign_in.a%2Fx", "/users/sign_in.a/x")], redis=redis)
        assert out["keys"] == f"plugin_limit_rule_{self.CLIENT}{SIGN_IN} plugin_limit_{self.CLIENT}/users/sign_in.a/x"

    def test_the_canonical_path_is_not_counted_on_the_rule_key(self, redis):
        out = paths(self.RULES, [("/users/sign_in", "/users/sign_in"), ("/users/sign_in", "/users/sign_in")], redis=redis)
        assert out["status2"] == "429"
        assert out["keys"] == f"plugin_limit_{self.CLIENT}/users/sign_in"

    def test_a_rule_matching_both_readings_adds_no_counter(self, redis):
        pairs = [(f"/@scope%2Fname-{i}", f"/@scope/name-{i}") for i in range(1, 4)]
        out = paths('{ ["/"] = "1r/s", ["^/@scope"] = "1r/s" }', pairs, redis=redis)
        assert {out["status1"], out["status2"], out["status3"]} == {"nil"}
        assert out["keys"] == " ".join(f"plugin_limit_{self.CLIENT}/@scope/name-{i}" for i in range(1, 4))

    def test_the_rule_applies_without_any_rule_for_the_decoded_path(self, redis):
        out = paths(f'{{ ["{SIGN_IN}"] = "1r/s" }}', [("/users/sign_in.a%2Fx", "/users/sign_in.a/x")] * 2, redis=redis)
        assert out["msg1"] == "no rule for /users/sign_in.a/x"
        assert out["status2"] == "429"
        assert out["keys"] == f"plugin_limit_rule_{self.CLIENT}{SIGN_IN}"
