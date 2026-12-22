"""The Python rule must agree with ``provider_configured`` in antibot.lua (see test_antibot_provider_settings_lua)."""

import pytest
from antibot_settings import applied_antibot_config, effective_antibot_settings, missing_provider_settings


@pytest.mark.parametrize(
    "values,missing",
    [
        ({"USE_ANTIBOT": "no"}, []),
        ({"USE_ANTIBOT": "captcha"}, []),
        ({"USE_ANTIBOT": "hcaptcha"}, ["ANTIBOT_HCAPTCHA_SITEKEY", "ANTIBOT_HCAPTCHA_SECRET"]),
        ({"USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY": " ", "ANTIBOT_HCAPTCHA_SECRET": "s"}, ["ANTIBOT_HCAPTCHA_SITEKEY"]),
        ({"USE_ANTIBOT": "turnstile", "ANTIBOT_TURNSTILE_SITEKEY": "k", "ANTIBOT_TURNSTILE_SECRET": "s"}, []),
        ({"USE_ANTIBOT": "mcaptcha", "ANTIBOT_MCAPTCHA_SITEKEY": "k", "ANTIBOT_MCAPTCHA_SECRET": "s"}, ["ANTIBOT_MCAPTCHA_URL"]),
        ({"USE_ANTIBOT": "capjs", "ANTIBOT_CAPJS_SITEKEY": "k", "ANTIBOT_CAPJS_SECRET": "s"}, ["ANTIBOT_CAPJS_FRONTEND_URL"]),
        (
            {"USE_ANTIBOT": "recaptcha", "ANTIBOT_RECAPTCHA_SITEKEY": "k", "ANTIBOT_RECAPTCHA_CLASSIC": "yes", "ANTIBOT_RECAPTCHA_SCORE": "0.7"},
            ["ANTIBOT_RECAPTCHA_SECRET"],
        ),
        (
            {"USE_ANTIBOT": "recaptcha", "ANTIBOT_RECAPTCHA_SITEKEY": "k", "ANTIBOT_RECAPTCHA_CLASSIC": "no", "ANTIBOT_RECAPTCHA_SCORE": "0.7"},
            ["ANTIBOT_RECAPTCHA_PROJECT_ID", "ANTIBOT_RECAPTCHA_API_KEY"],
        ),
        (
            {"USE_ANTIBOT": "recaptcha", "ANTIBOT_RECAPTCHA_SITEKEY": "k", "ANTIBOT_RECAPTCHA_CLASSIC": "maybe", "ANTIBOT_RECAPTCHA_SCORE": ""},
            ["ANTIBOT_RECAPTCHA_SCORE", "ANTIBOT_RECAPTCHA_CLASSIC"],
        ),
    ],
)
def test_missing_provider_settings(values, missing):
    assert missing_provider_settings(values) == missing


def test_effective_precedence():
    config = {"S_USE_ANTIBOT": "capjs", "USE_ANTIBOT": "hcaptcha", "ANTIBOT_HCAPTCHA_SITEKEY": "global"}
    defaults = {"USE_ANTIBOT": "no", "ANTIBOT_HCAPTCHA_SITEKEY": "default", "ANTIBOT_HCAPTCHA_SECRET": "default-secret"}
    out = effective_antibot_settings(config, "S", defaults, {"ANTIBOT_HCAPTCHA_SITEKEY": "svc-template"}, {"ANTIBOT_HCAPTCHA_SECRET": "global-template"})
    assert out["USE_ANTIBOT"] == "capjs"  # the service's own key wins
    assert out["ANTIBOT_HCAPTCHA_SITEKEY"] == "svc-template"  # then its template layers, over the global key
    assert out["ANTIBOT_HCAPTCHA_SECRET"] == "global-template"  # then the global template, over the default
    assert out["ANTIBOT_CAPJS_SECRET"] == ""


S = "s.example.com"
K = f"{S}_ANTIBOT_HCAPTCHA_SECRET"


@pytest.mark.parametrize(
    "config,drafted,draft_settings,stored,expected",
    [
        # a drafted row the save does not name is skipped, a live one is written
        ({K: "x"}, {K}, None, {}, {}),
        ({K: "x"}, set(), None, {}, {K: "x"}),
        # true drafts the value, false activates it
        ({K: "x"}, set(), {K: True}, {K: "live"}, {}),
        ({K: "x"}, {K}, {K: False}, {}, {K: "x"}),
        # null on a live row leaves the stored value, on a drafted row deletes it; either way the payload value is not written
        ({K: "x"}, set(), {K: None}, {K: "live"}, {K: "live"}),
        ({K: "x"}, {K}, {K: None}, {}, {}),
        # cleanup never deletes a live row the map names, even when the payload omits it
        ({}, set(), {K: None}, {K: "live"}, {K: "live"}),
        # control keys are not setting-draftable: SERVER_NAME and USE_TEMPLATE always pass through
        (
            {"SERVER_NAME": S, "USE_TEMPLATE": "t"},
            {"SERVER_NAME"},
            {"SERVER_NAME": None, "USE_TEMPLATE": True},
            {"SERVER_NAME": "old"},
            {"SERVER_NAME": S, "USE_TEMPLATE": "t"},
        ),
    ],
)
def test_applied_antibot_config(config, drafted, draft_settings, stored, expected):
    assert applied_antibot_config(config, drafted, draft_settings, stored) == expected
