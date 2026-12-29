"""Every shipped setting that says it holds a secret is classified as one, or reviewed as not being one.

``is_secret_setting`` is the single decision point behind the support export and the web UI masking for users without the `write`
permission. A setting that is neither typed `password`, named like a secret, nor listed in ``SECRET_SETTING_NAMES`` would be shown in clear:
this walks the shipped catalog (`settings.json` and every core `plugin.json`) so a new setting that mentions a secret fails here until someone
decides. Add the credential to ``SECRET_SETTING_NAMES`` (or type it `password`), or list it in ``REVIEWED_NOT_SECRET`` with the reason.
"""

from json import loads
from pathlib import Path
from re import IGNORECASE, compile as re_compile

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

if __name__ == "__main__":
    # The legacy runner invokes top-level test scripts directly.
    raise SystemExit(pytest.main([__file__, "-q", "-p", "no:cacheprovider"]))

from support_common import NON_TEXT_TYPES, REDACTED, SECRET_SETTING_NAMES, is_secret_setting, mask_config

SAYS_SECRET = re_compile(r"secret|token|key|passw|credential|webhook", IGNORECASE)

URL_LISTS = "list of URLs: the userinfo and the secret query parameters of each one are redacted by mask_url_secrets"
SITEKEY = "public site key, sent to the browser"
HELP_ONLY = "the keyword is in the help text only, the value is not a credential"
FILE_PATH = "path of a key or certificate file, not its content (the content is a *_KEY_DATA file setting, masked)"

REVIEWED_NOT_SECRET = {
    "ANTIBOT_CAPJS_SITEKEY": SITEKEY,
    "ANTIBOT_HCAPTCHA_SITEKEY": SITEKEY,
    "ANTIBOT_MCAPTCHA_SITEKEY": SITEKEY,
    "ANTIBOT_RECAPTCHA_SITEKEY": SITEKEY,
    "ANTIBOT_TURNSTILE_SITEKEY": SITEKEY,
    "BLACKLIST_IGNORE_IP_URLS": URL_LISTS,
    "BLACKLIST_IP_URLS": URL_LISTS,
    "BLACKLIST_COUNTRY": "country and country-group selectors",
    "WHITELIST_COUNTRY": "country and country-group selectors",
    "CORS_ALLOW_CREDENTIALS": "switch controlling the Access-Control-Allow-Credentials response header",
    "GREYLIST_IP_URLS": URL_LISTS,
    "WHITELIST_IP_URLS": URL_LISTS,
    "REAL_IP_FROM_URLS": URL_LISTS,
    "CROWDSEC_CACHE_SIZE": HELP_ONLY,
    "CROWDSEC_API_TLS_AUTH": "switch selecting the client certificate over the API key",
    "CROWDSEC_API_TLS_CERT": FILE_PATH,
    "CROWDSEC_API_TLS_CERT_PRIORITY": "selects the source of a certificate/key pair",
    "MAX_LRU_HISTORY": HELP_ONLY,
    "METRICS_REDIS_TTL": HELP_ONLY,
    "REDIS_KEEPALIVE_POOL": HELP_ONLY,
    "SSL_ECDH_CURVE": HELP_ONLY,
    "CUSTOM_SSL_KEY": FILE_PATH,
    "GRPC_SSL_CERT": FILE_PATH,
    "GRPC_SSL_KEY": FILE_PATH,
    "GRPC_SSL_CERT_PRIORITY": "selects the source of a certificate/key pair",
    "LETS_ENCRYPT_PASSTHROUGH": "switch for forwarding ACME challenge requests",
    "LETS_ENCRYPT_DNS_CREDENTIAL_DECODE_BASE64": "switch controlling how credential inputs are parsed",
    "REVERSE_PROXY_SSL_CERT": FILE_PATH,
    "REVERSE_PROXY_SSL_KEY": FILE_PATH,
    "REVERSE_PROXY_SSL_CERT_PRIORITY": "selects the source of a certificate/key pair",
    "PROXY_CACHE_KEY": "template of the cache key of a response, not a credential",
    "SECURITYTXT_ENCRYPTION": "URL of the public key security researchers encrypt to",
}


def _catalog() -> dict:
    files = [REPO_ROOT / "src/common/settings.json", *sorted((REPO_ROOT / "src/common/core").glob("*/plugin.json"))]
    catalog = {}
    for file in files:
        data = loads(file.read_text(encoding="utf-8"))
        catalog.update(data.get("settings", data))
    return catalog


CATALOG = _catalog()
if "ANTIBOT_ALTCHA_SITEKEY" in CATALOG:
    # The ALTCHA catalog can land separately from this fix.
    REVIEWED_NOT_SECRET["ANTIBOT_ALTCHA_SITEKEY"] = SITEKEY


def test_the_walk_sees_the_shipped_catalog():
    assert len(CATALOG) > 500
    assert CATALOG["REDIS_PASSWORD"]["type"] == "password"


def test_every_setting_that_says_secret_is_classified_or_reviewed():
    unclassified = sorted(
        name
        for name, setting in CATALOG.items()
        if SAYS_SECRET.search(f"{name} {setting.get('help', '')} {setting.get('description', '')} {setting.get('label', '')}")
        and not is_secret_setting(name, CATALOG)
        and name not in REVIEWED_NOT_SECRET
    )
    assert not unclassified, f"decide each one: type it `password`, add it to SECRET_SETTING_NAMES, or review it in REVIEWED_NOT_SECRET: {unclassified}"


def test_the_reviewed_list_holds_no_stale_or_secret_entry():
    assert not sorted(set(REVIEWED_NOT_SECRET) - set(CATALOG)), "a reviewed setting that is gone from the catalog"
    assert not sorted(name for name in REVIEWED_NOT_SECRET if is_secret_setting(name, CATALOG)), "a reviewed setting the rule masks anyway"


def test_explicit_names_are_free_form_settings_of_the_catalog_when_shipped():
    shipped = SECRET_SETTING_NAMES & set(CATALOG)
    assert shipped, "the header names of the header rules ship in core"
    for name in shipped:
        assert CATALOG[name]["type"] not in NON_TEXT_TYPES, name


@pytest.mark.parametrize(
    "name",
    [
        "WHITELIST_HEADER_NAME",
        "BLACKLIST_HEADER_NAME",
        "GREYLIST_HEADER_NAME",
        "ANTIBOT_IGNORE_HEADER_NAME",
        "BLACKLIST_IGNORE_HEADER_NAME",
        "COUNTRY_IGNORE_HEADER_NAME",
        "DNSBL_IGNORE_HEADER_NAME",
    ],
)
def test_the_header_name_of_a_header_rule_is_a_secret(name):
    """The docs call a header rule a shared secret: the name is half of it, the `*_HEADER_VALUE` half is typed `password`."""
    assert name in CATALOG and "shared secret" in CATALOG[name]["help"]
    assert is_secret_setting(name, CATALOG)
    assert is_secret_setting(f"app.example.com_{name}_1", CATALOG), "a service prefix and a numeric suffix change nothing"


def test_a_webhook_url_with_a_credential_in_its_path_is_masked():
    catalog = {name: {"type": "text"} for name in ("ALERTING_WEBHOOK_URLS", "REPORTING_WEBHOOK_URLS", "ACME_ALERT_WEBHOOK_URLS", "WEBHOOK_URL")}
    url = "https://hooks.example.com/services/T000/B000/xoxb-secret-path"
    config = {name: {"value": url, "default": ""} for name in catalog}
    masked = mask_config(config, catalog)
    for name in catalog:
        assert masked[name]["value"] == REDACTED, name


def test_the_oidc_algorithms_are_public_configuration():
    name = "UI_SSO_OIDC_ID_TOKEN_ALGS"
    assert not is_secret_setting(name, {name: {"type": "text"}})
