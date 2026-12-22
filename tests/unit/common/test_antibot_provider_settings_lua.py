"""A challenge provider selected without its keys must deny, not serve a page that fails for every visitor.

Port of dev ``2e231abc2`` (#4291) for the providers 1.7 has (no ALTCHA here). Real ``antibot.lua`` on the
mocked-boundary harness of ``test_antibot_include_uri_lua``.
"""

import json
import subprocess

import pytest
from test_antibot_include_uri_lua import LUA, PREAMBLE, ROOT
from test_regex_match_memoize import regex_match_source

# The shared preamble stubs cjson as an empty table, which is enough to reach the redirect only for
# the javascript provider: the captcha providers encode their challenge policy first.
PREAMBLE = PREAMBLE.replace(
    "package.loaded['cjson'] = {}", "package.loaded['cjson'] = { encode = function() return '{}' end, decode = function() return {} end }"
)


def run(body):
    script = PREAMBLE + "\n" + regex_match_source() + f"\nPLUGIN = dofile({json.dumps(str(ROOT / 'src/common/core/antibot/antibot.lua'))})\n" + body
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr


COMPLETE = {
    "RECAPTCHA_SITEKEY": "site",
    "RECAPTCHA_SECRET": "secret",
    "RECAPTCHA_CLASSIC": "yes",
    "RECAPTCHA_SCORE": "0.7",
    "RECAPTCHA_PROJECT_ID": "project",
    "RECAPTCHA_API_KEY": "api-key",
    "HCAPTCHA_SITEKEY": "site",
    "HCAPTCHA_SECRET": "secret",
    "TURNSTILE_SITEKEY": "site",
    "TURNSTILE_SECRET": "secret",
    "MCAPTCHA_SITEKEY": "site",
    "MCAPTCHA_SECRET": "secret",
    "MCAPTCHA_URL": "https://captcha.example",
    "CAPJS_SITEKEY": "site",
    "CAPJS_SECRET": "secret",
    "CAPJS_FRONTEND_URL": "https://widget.example",
}


def setup(mode, drop=None, **override):
    values = {**COMPLETE, **override}
    if drop:
        values.pop(drop, None)
    lines = [f"VARIABLES.USE_ANTIBOT = {json.dumps(mode)}"]
    lines += [f"VARIABLES.ANTIBOT_{key} = {json.dumps(value)}" for key, value in values.items()]
    if drop:
        lines.append(f"VARIABLES.ANTIBOT_{drop} = nil")
    return "\n".join(lines)


@pytest.mark.parametrize("mode", ["recaptcha", "hcaptcha", "turnstile", "mcaptcha", "capjs"])
def test_complete_provider_is_challenged(mode):
    run(setup(mode) + """
local result = new('/page'):access()
assert(result.ret == true and result.redirect ~= nil, tostring(result.msg))
""")


@pytest.mark.parametrize(
    "mode,setting,override",
    [
        ("recaptcha", "RECAPTCHA_SITEKEY", {}),
        ("recaptcha", "RECAPTCHA_SECRET", {}),
        ("recaptcha", "RECAPTCHA_SCORE", {}),
        ("recaptcha", "RECAPTCHA_CLASSIC", {}),
        ("recaptcha", "RECAPTCHA_PROJECT_ID", {"RECAPTCHA_CLASSIC": "no"}),
        ("recaptcha", "RECAPTCHA_API_KEY", {"RECAPTCHA_CLASSIC": "no"}),
        ("hcaptcha", "HCAPTCHA_SITEKEY", {}),
        ("hcaptcha", "HCAPTCHA_SECRET", {}),
        ("turnstile", "TURNSTILE_SITEKEY", {}),
        ("turnstile", "TURNSTILE_SECRET", {}),
        ("mcaptcha", "MCAPTCHA_SITEKEY", {}),
        ("mcaptcha", "MCAPTCHA_SECRET", {}),
        ("mcaptcha", "MCAPTCHA_URL", {}),
        ("capjs", "CAPJS_SITEKEY", {}),
        ("capjs", "CAPJS_SECRET", {}),
        ("capjs", "CAPJS_FRONTEND_URL", {}),
    ],
)
@pytest.mark.parametrize("blank", [False, True])
def test_incomplete_provider_is_denied_and_named(mode, setting, override, blank):
    value = '"  "' if blank else "nil"
    run(setup(mode, **override) + f"""
VARIABLES.ANTIBOT_{setting} = {value}
local result = new('/page'):access()
assert(result.ret == true and result.status == 403 and result.redirect == nil, 'must deny: ' .. tostring(result.msg))
local named = false
for _, msg in ipairs(logs) do
    if msg:find('ANTIBOT_{setting}', 1, true) then named = true end
    assert(not msg:find('secret', 1, true) and not msg:find('api-key', 1, true), 'a log line carries a credential: ' .. msg)
end
assert(named, 'the log must name ANTIBOT_{setting}')
""")


def test_incomplete_provider_is_denied_on_the_challenge_post_too():
    run(setup("hcaptcha", drop="HCAPTCHA_SECRET") + """
session_error = 'must not be reached'
local result = new('/challenge', nil, 'POST'):access()
assert(result.ret == true and result.status == 403, tostring(result.msg))
""")


@pytest.mark.parametrize("mode", ["javascript", "cookie", "captcha", "no"])
def test_providers_without_keys_are_untouched(mode):
    run(f"""VARIABLES.USE_ANTIBOT = {json.dumps(mode)}
local result = new('/page'):access()
assert(result.status ~= 403 or {json.dumps(mode)} == 'no', tostring(result.msg))
assert(#logs == 0 or not logs[1]:find('invalid or missing', 1, true))
""")
