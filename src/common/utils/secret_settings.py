"""Which settings hold a credential: the one rule behind the API mask and the Web UI reader mask.

The API masks the secrets a caller who may not update settings would read (`app/utils.py::redact_secret_settings`); the Web UI
masks them for a user without `write` (`app/routes/utils.py::mask_secrets`), because it reaches the API with one administrator
identity. Both ask this module, so a setting masked on one side is masked on the other. A setting is a credential when:

* its catalog type is `password`;
* it is a private key typed `file` (`*_SSL_KEY_DATA`: `KEY` or `PRIVATE` in the id);
* it is free-form text named like a secret (`SECRET_SETTING` of `support_common`, the rule the support bundle masks by);
* it is listed in `EXTRA_SECRET_SETTINGS`: a credential that no data rule covers.

Any other setting can still carry a credential inside its value: a credential header of a header list (`REVERSE_PROXY_HEADERS`), the
userinfo or a secret query parameter of a URL. `mask_setting_value` and `carries_mask` apply the support bundle's own functions to them.
"""

from typing import Any, FrozenSet, Iterable, Mapping, Tuple

from regex import compile as re_compile

from support_common import (  # type: ignore
    HEADER_ITEM,
    HEADER_SETTING,
    NON_TEXT_TYPES,
    REDACTED,
    SECRET_SETTING,
    _URL_QUERY_PARAM,
    _is_secret_key,
    is_secret_header,
    mask_header_values,
    mask_url_secrets,
)

# Credentials no data rule covers: API_TOKEN is accepted as an admin Bearer (typed password on 1.7, kept so a retyped catalog cannot
# reopen it), DATABASE_URI* can carry the password in the query string, a header name that any client can send is a shared secret,
# and a webhook URL carries its token in the path, which the URL redaction never sees.
EXTRA_SECRET_SETTINGS = frozenset(
    {
        "API_TOKEN",
        "DATABASE_URI",
        "DATABASE_URI_READONLY",
        "ANTIBOT_IGNORE_HEADER_NAME",
        "BLACKLIST_HEADER_NAME",
        "BLACKLIST_IGNORE_HEADER_NAME",
        "COUNTRY_IGNORE_HEADER_NAME",
        "DNSBL_IGNORE_HEADER_NAME",
        "GREYLIST_HEADER_NAME",
        "WHITELIST_HEADER_NAME",
        "ACME_ALERT_WEBHOOK_URLS",
        "ALERTING_WEBHOOK_URLS",
        "REPORTING_WEBHOOK_URLS",
        "WEBHOOK_URL",
    }
)
_MULTIPLE_SUFFIX_RX = re_compile(r"_\d+$")


def is_secret_definition(setting_id: str, setting_type: str) -> bool:
    """True when the catalog entry (`id`, `type`) is a credential."""
    if setting_id in EXTRA_SECRET_SETTINGS or setting_type == "password":
        return True
    if setting_type == "file" and ("KEY" in setting_id or "PRIVATE" in setting_id):
        return True
    return setting_type not in NON_TEXT_TYPES and SECRET_SETTING.search(setting_id) is not None


def secret_ids_from_catalog(rows: Iterable[Tuple[str, str]]) -> FrozenSet[str]:
    """Ids of the credential settings among `(id, type)` pairs, plus the ones the catalog may not list (`EXTRA_SECRET_SETTINGS`)."""
    return EXTRA_SECRET_SETTINGS.union(setting_id for setting_id, setting_type in rows if is_secret_definition(setting_id, setting_type))


def is_secret_setting(key: str, secret_ids: FrozenSet[str]) -> bool:
    """True when a config key names a credential setting, with its multiple-setting suffix (`_1`) and/or a `<service>_` prefix."""
    bases = (key, _MULTIPLE_SUFFIX_RX.sub("", key))
    return any(base == sid or base.endswith(f"_{sid}") for base in bases for sid in secret_ids)


def mask_setting_value(key: str, value: Any, secret_ids: FrozenSet[str], placeholder: str = REDACTED) -> Any:
    """The value of one setting as a caller who may not read secrets sees it: the whole value of a credential setting, else the credential
    headers and the URL credentials (userinfo, secret query parameters) inside it. Anything but a non-empty string comes back as it is."""
    if not value or not isinstance(value, str):
        return value
    if is_secret_setting(key, secret_ids):
        return placeholder
    if HEADER_SETTING.search(_MULTIPLE_SUFFIX_RX.sub("", key)):
        value = mask_header_values(value, placeholder)
    return mask_url_secrets(value, placeholder=placeholder)


def mask_setting_values(config: Mapping[str, Any], secret_ids: FrozenSet[str], placeholder: str = REDACTED) -> dict:
    """Copy of a config read with every value masked (`mask_setting_value`). An entry is a plain value or a `{"value": ..., "default": ...}` dict,
    whose other fields stay as they are."""
    masked = {}
    for key, data in config.items():
        if isinstance(data, Mapping):
            masked[key] = {**data, **{field: mask_setting_value(key, data[field], secret_ids, placeholder) for field in ("value", "default") if field in data}}
        else:
            masked[key] = mask_setting_value(key, data, secret_ids, placeholder)
    return masked


def carries_mask(key: str, value: Any, secret_ids: FrozenSet[str], placeholder: str) -> bool:
    """True when a value to store holds `placeholder` where `mask_setting_value` would put it: the mask of a credential setting, of a header
    of a header list or of a URL credential, that a client sent back instead of the credential. The placeholder in a place no credential
    goes (a non-secret header, a plain parameter) is an ordinary value."""
    if not isinstance(value, str) or placeholder not in value:
        return False
    if value == placeholder and is_secret_setting(key, secret_ids):
        return True
    if f"://{placeholder}@" in value:
        return True
    if any(_is_secret_key(m["name"]) and m[0][len(m["head"]) :] == placeholder for m in _URL_QUERY_PARAM.finditer(value)):  # noqa: E203
        return True
    if HEADER_SETTING.search(_MULTIPLE_SUFFIX_RX.sub("", key)):
        for item in value.split(";"):
            header = HEADER_ITEM.match(item)
            if header and is_secret_header(header["name"]) and item[header.end() :].strip() == placeholder:  # noqa: E203
                return True
    return False
