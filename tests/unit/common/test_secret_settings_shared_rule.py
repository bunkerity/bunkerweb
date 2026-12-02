"""`secret_settings.py`: the one rule of which settings hold a credential (API mask and Web UI reader mask)."""

import pytest
from secret_settings import (
    EXTRA_SECRET_SETTINGS,
    carries_mask,
    is_secret_definition,
    is_secret_setting,
    mask_setting_value,
    mask_setting_values,
    secret_ids_from_catalog,
)
from support_common import REDACTED, mask_header_values, mask_url_secrets


@pytest.mark.parametrize(
    "setting_id, setting_type, expected",
    [
        ("REDIS_PASSWORD", "password", True),
        ("CUSTOM_SSL_KEY_DATA", "file", True),
        ("CUSTOM_SSL_CERT_DATA", "file", False),
        ("SESSIONS_SECRET", "text", True),
        ("CROWDSEC_API_KEY", "text", True),
        ("REVERSE_PROXY_SSL_CLIENT_KEY", "text", True),
        ("WHITELIST_HEADER_NAME", "text", True),
        ("WEBHOOK_URL", "text", True),
        ("DATABASE_URI", "text", True),
        ("USE_ANTIBOT_KEY", "check", False),  # a flag never holds a credential
        ("LIMIT_KEY", "number", False),
        ("SERVER_NAME", "text", False),
        ("CUSTOM_SSL_KEY", "text", False),  # `*_SSL_KEY` is a path, `*_CACHE_KEY` a cache key template
        ("REVERSE_PROXY_CACHE_KEY", "text", False),
    ],
)
def test_the_catalog_entry_decides(setting_id, setting_type, expected):
    assert is_secret_definition(setting_id, setting_type) is expected


def test_the_extra_ids_are_secret_whatever_the_catalog_says():
    for setting_id in EXTRA_SECRET_SETTINGS:
        assert is_secret_definition(setting_id, "select") is True


def test_the_ids_come_from_the_catalog_plus_the_extra_ones():
    ids = secret_ids_from_catalog([("REDIS_PASSWORD", "password"), ("SERVER_NAME", "text")])

    assert "REDIS_PASSWORD" in ids and "SERVER_NAME" not in ids
    assert EXTRA_SECRET_SETTINGS <= ids


@pytest.mark.parametrize(
    "key, expected",
    [
        ("REDIS_PASSWORD", True),
        ("REDIS_PASSWORD_2", True),
        ("app.example.com_REDIS_PASSWORD", True),
        ("app.example.com_REDIS_PASSWORD_1", True),
        ("REDIS_PASSWORD_HINT", False),
        ("SERVER_NAME", False),
    ],
)
def test_a_numbered_or_service_prefixed_key_is_seen_through(key, expected):
    assert is_secret_setting(key, frozenset({"REDIS_PASSWORD"})) is expected


IDS = secret_ids_from_catalog([("REDIS_PASSWORD", "password"), ("CUSTOM_SSL_KEY_DATA", "file"), ("SERVER_NAME", "text")])
MASK = "********"


@pytest.mark.parametrize(
    "key, value, expected",
    [
        ("REDIS_PASSWORD", "hunter2", REDACTED),
        ("www.example.com_REDIS_PASSWORD_1", "hunter2", REDACTED),
        ("REVERSE_PROXY_HEADERS", "X-A 1;Authorization Bearer abc", f"X-A 1;Authorization {REDACTED}"),
        ("REVERSE_PROXY_HEADERS_2", "Proxy-Authorization: Basic abc", f"Proxy-Authorization: {REDACTED}"),
        ("app_CUSTOM_HEADER", "Cookie: sid=1", f"Cookie: {REDACTED}"),
        ("BLACKLIST_IP_URLS", "https://h/a?token=t&x=1 https://u:p@h/b", f"https://h/a?token={REDACTED}&x=1 https://{REDACTED}@h/b"),
        ("SERVER_NAME", "example.com", "example.com"),
        ("REVERSE_PROXY_HEADERS", "X-A 1;Access-Control-Allow-Headers Authorization", "X-A 1;Access-Control-Allow-Headers Authorization"),
        ("SERVER_NAME", "", ""),
        ("SERVER_NAME", 5, 5),
    ],
)
def test_a_value_is_masked_as_a_reader_may_see_it(key, value, expected):
    assert mask_setting_value(key, value, IDS) == expected


def test_the_placeholder_is_the_callers_and_the_support_functions_keep_theirs_by_default():
    assert mask_setting_value("REVERSE_PROXY_HEADERS", "Authorization abc", IDS, MASK) == f"Authorization {MASK}"
    assert mask_url_secrets("https://u:p@h/?token=t", placeholder=MASK) == f"https://{MASK}@h/?token={MASK}"
    assert mask_header_values("Authorization abc", MASK) == f"Authorization {MASK}"
    assert mask_url_secrets("https://u:p@h/?token=t") == f"https://{REDACTED}@h/?token={REDACTED}"
    assert mask_header_values("Authorization abc") == f"Authorization {REDACTED}"


def test_a_config_is_masked_in_either_shape_and_the_other_fields_stay():
    config = {"REDIS_PASSWORD": {"value": "a", "default": "b", "method": "ui"}, "CUSTOM_HEADER": "Cookie: x", "SERVER_NAME": {"value": "e.com"}}

    assert mask_setting_values(config, IDS, MASK) == {
        "REDIS_PASSWORD": {"value": MASK, "default": MASK, "method": "ui"},
        "CUSTOM_HEADER": f"Cookie: {MASK}",
        "SERVER_NAME": {"value": "e.com"},
    }
    assert config["REDIS_PASSWORD"]["value"] == "a", "the input is not mutated"


@pytest.mark.parametrize(
    "key, value, expected",
    [
        ("REDIS_PASSWORD", MASK, True),
        ("REDIS_PASSWORD", f"x{MASK}", False),  # a password that merely contains the mask characters
        ("SERVER_NAME", MASK, False),
        ("BLACKLIST_IP_URLS", f"https://{MASK}@h/x", True),
        ("SERVER_NAME", f"https://{MASK}@h/x", True),
        ("BLACKLIST_IP_URLS", f"https://h/x?token={MASK}", True),
        ("BLACKLIST_IP_URLS", f"https://h/x?format={MASK}", False),
        ("REVERSE_PROXY_HEADERS", f"X-A 1;Authorization {MASK}", True),
        ("REVERSE_PROXY_HEADERS", f"X-A {MASK};Authorization real", False),
        ("REVERSE_PROXY_HEADERS", f"Authorization Bearer {MASK}", False),  # the header value is not the mask itself
        ("SERVER_NAME", "example.com", False),
        ("SERVER_NAME", None, False),
    ],
)
def test_a_value_carries_a_mask_only_where_a_credential_goes(key, value, expected):
    assert carries_mask(key, value, IDS, MASK) is expected
