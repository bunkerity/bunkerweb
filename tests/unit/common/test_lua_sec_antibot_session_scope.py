"""DEV-35 port, lane L-LUA-SEC: a solved antibot session is only accepted by the service, mode and settings that issued it.

Port of dev ``fc6101d8f`` (without its ALTCHA settings: 1.7 has no ALTCHA) and ``8bd4bc449`` (ignore-cache key).
"""

import pytest
from _lua_sec_antibot_helpers import requires_lua, run  # type: ignore

pytestmark = requires_lua


def check(issue_vars, check_vars, *, issue_service="a.example.com", check_service="a.example.com", mutate=""):
    """Solve a challenge on ``issue_service`` with ``issue_vars``, then check the session on ``check_service`` with ``check_vars``."""
    out = run(f"""
local session = solved_session("{issue_service}", {{ {issue_vars} }})
{mutate}
local p = new_plugin("{check_service}", {{ {check_vars} }}, session)
emit("verdict", p:check_session())
emit("cleared", next(p.session_data) == nil)
""")
    return out["verdict"], out["cleared"]


class TestSessionScope:
    def test_the_same_service_and_settings_accept_the_session(self):
        assert check("", "") == ("valid", "false")

    def test_another_service_does_not_accept_the_session(self):
        assert check("", "", check_service="b.example.com") == ("challenge scope changed", "true")

    @pytest.mark.parametrize(
        ("issued", "now"),
        [
            ('USE_ANTIBOT = "captcha"', 'USE_ANTIBOT = "javascript"'),
            ('USE_ANTIBOT = "javascript"', 'USE_ANTIBOT = "captcha"'),
            ('USE_ANTIBOT = "turnstile"', 'USE_ANTIBOT = "hcaptcha"'),
        ],
    )
    def test_a_changed_mode_asks_for_a_new_solve(self, issued, now):
        verdict, cleared = check(issued, now)
        assert verdict != "valid" and cleared == "true"

    def test_a_changed_javascript_difficulty_asks_for_a_new_solve(self):
        assert check('ANTIBOT_JAVASCRIPT_DIFFICULTY = "8"', 'ANTIBOT_JAVASCRIPT_DIFFICULTY = "20"') == ("challenge scope changed", "true")

    @pytest.mark.parametrize(
        ("mode", "setting"),
        [
            ("captcha", "ANTIBOT_CAPTCHA_ALPHABET"),
            ("recaptcha", "ANTIBOT_RECAPTCHA_SECRET"),
            ("recaptcha", "ANTIBOT_RECAPTCHA_SITEKEY"),
            ("hcaptcha", "ANTIBOT_HCAPTCHA_SECRET"),
            ("turnstile", "ANTIBOT_TURNSTILE_SITEKEY"),
            ("mcaptcha", "ANTIBOT_MCAPTCHA_URL"),
            ("capjs", "ANTIBOT_CAPJS_BACKEND_URL"),
        ],
    )
    def test_a_changed_verifier_setting_asks_for_a_new_solve(self, mode, setting):
        assert check(f'USE_ANTIBOT = "{mode}", {setting} = "old"', f'USE_ANTIBOT = "{mode}", {setting} = "new"') == ("challenge scope changed", "true")

    def test_a_setting_of_another_mode_does_not_invalidate_the_session(self):
        assert check('USE_ANTIBOT = "captcha", ANTIBOT_TURNSTILE_SECRET = "old"', 'USE_ANTIBOT = "captcha", ANTIBOT_TURNSTILE_SECRET = "new"') == (
            "valid",
            "false",
        )

    @pytest.mark.parametrize(
        ("mode", "field"),
        [("javascript", "service"), ("javascript", "difficulty"), ("recaptcha", "service"), ("recaptcha", "policy")],
    )
    def test_a_session_solved_before_the_upgrade_asks_for_a_new_solve(self, mode, field):
        """A session without the recorded scope was issued by an older build: it must solve once more."""
        variables = f'USE_ANTIBOT = "{mode}", ANTIBOT_RECAPTCHA_SECRET = "s"'
        assert check(variables, variables, mutate=f"session.{field} = nil") == ("challenge scope changed", "true")

    def test_the_cookie_mode_session_is_scoped_to_its_service_too(self):
        assert check('USE_ANTIBOT = "cookie"', 'USE_ANTIBOT = "cookie"') == ("valid", "false")
        assert check('USE_ANTIBOT = "cookie"', 'USE_ANTIBOT = "cookie"', check_service="b.example.com") == ("challenge scope changed", "true")

    def test_the_session_never_holds_a_verifier_secret(self):
        out = run("""
local session = solved_session("a.example.com", { USE_ANTIBOT = "recaptcha", ANTIBOT_RECAPTCHA_SECRET = "TOPSECRETVALUE" })
local blob = {}
for k, v in pairs(session) do blob[#blob + 1] = k .. "=" .. tostring(v) end
emit("blob", table.concat(blob, ";"))
emit("service", session.service)
emit("policy", session.policy)
""")
        assert "TOPSECRETVALUE" not in out["blob"]
        assert out["service"] == "a.example.com" and out["policy"] not in ("nil", "")


# ---------------------------------------------------------------- 8bd4bc449
def test_the_ignore_cache_key_separates_the_service_from_the_check():
    """Service ``a`` + user agent ``ip1.2.3.4`` used to write the key service ``aua`` reads for the IP ``1.2.3.4``."""
    out = run("""
local a = new_plugin("a")
a:add_to_cache(a:kind_to_ele("UA"), "ignored")
a.ctx.bw.http_user_agent = "ip1.2.3.4"
CACHE = {}
a:add_to_cache(a:kind_to_ele("UA"), "ignored")
local first = next(CACHE)
CACHE = {}
local b = new_plugin("aua")
b.ctx.bw.remote_addr = "1.2.3.4"
b:add_to_cache(b:kind_to_ele("IP"), "ignored")
emit("same", first == next(CACHE))
emit("first", first)
emit("second", next(CACHE))
""")
    assert out["same"] == "false", f"key collision: {out['first']} == {out['second']}"
    assert out["first"] == "plugin_antibot:a/uaip1.2.3.4"
