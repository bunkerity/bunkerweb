#!/usr/bin/env python3

from os.path import sep
from pathlib import Path
from typing import Any, Dict, Optional

from bcrypt import checkpw, gensalt, hashpw
from regex import compile as re_compile

from app.models.api_database import APIDatabase
from logger import getLogger  # type: ignore

from Database import Database  # type: ignore
from model import Settings  # type: ignore

TMP_DIR = Path(sep, "var", "tmp", "bunkerweb")
LIB_DIR = Path(sep, "var", "lib", "bunkerweb")

LOGGER = getLogger("API")

# Cached singletons for pooled DB engines
_DB_INSTANCE: Optional[Database] = None  # type: ignore
_API_DB_INSTANCE = None  # Late-bound type to avoid import cycles


def get_db(*, log: bool = True) -> Database:
    """Return a shared pooled Database instance.

    Creates it on first use; reuses the same engine/session factory afterwards.
    """
    global _DB_INSTANCE
    if _DB_INSTANCE is None or getattr(_DB_INSTANCE, "sql_engine", None) is None:  # type: ignore[attr-defined]
        from API import API  # type: ignore
        from Database import Database  # type: ignore

        _DB_INSTANCE = Database(LOGGER, log=log)  # type: ignore
        API.pin_from_database(_DB_INSTANCE)
    elif _DB_INSTANCE.readonly:
        _DB_INSTANCE.recover_write_access()
    return _DB_INSTANCE  # type: ignore


def get_api_db(*, log: bool = True) -> APIDatabase:
    """Return a shared pooled APIDatabase instance for API models."""
    global _API_DB_INSTANCE
    if _API_DB_INSTANCE is None or getattr(_API_DB_INSTANCE, "sql_engine", None) is None:  # type: ignore[attr-defined]
        from .models.api_database import APIDatabase

        _API_DB_INSTANCE = APIDatabase(LOGGER, log=log)
    elif _API_DB_INSTANCE.readonly:
        _API_DB_INSTANCE.recover_write_access()
    return _API_DB_INSTANCE


def reportable_config(conf: Dict[str, Any], *, methods: bool) -> Dict[str, Any]:
    """Reduce a full config to the settings that differ from a fresh install.

    Takes `Database.get_config(methods=True)` output, so a value a template supplies is already
    resolved the way the generator resolves it. `get_non_default_settings` cannot be used for
    this: it reports stored rows only, so a service whose template overrides an inherited global
    value was answered with the global value the generator was about to discard.

    An entry is kept when it is explicitly set (a row exists, so `method` is not the synthetic
    `default`) or when a template supplies it. The rest is the plugin default and stays out.
    """
    reportable = {}
    for key, data in conf.items():
        if not isinstance(data, dict):
            reportable[key] = data
        elif data.get("method", "default") != "default" or data.get("template"):
            reportable[key] = data if methods else data["value"]
    return reportable


SECRET_PLACEHOLDER = "********"
# Credentials no data rule covers: API_TOKEN is accepted as an admin Bearer, and DATABASE_URI* can carry the
# password in the query string (a userinfo part is already masked by URL_CREDENTIALS_RX).
EXTRA_SECRET_SETTINGS = frozenset(("API_TOKEN", "DATABASE_URI", "DATABASE_URI_READONLY"))
_MULTIPLE_SUFFIX_RX = re_compile(r"_\d+$")
# `scheme://user:password@host`: the whole userinfo goes, so a token used as the user name goes too. A setting that
# holds several URLs (`BLACKLIST_*_URLS`, `REAL_IP_FROM_URLS`) is masked per URL: the non-secret part stays readable.
URL_CREDENTIALS_RX = re_compile(r"(?<=://)[^/\s?#]+@")
_MASKED_URL = f"://{SECRET_PLACEHOLDER}@"


def is_secret_typed(setting_id: str, setting_type: str) -> bool:
    """Secret by data: type "password", or a private key typed "file" (`*_SSL_KEY_DATA`, `SAML_SP_PRIVATE_KEY`)."""
    return setting_type == "password" or (setting_type == "file" and ("KEY" in setting_id or "PRIVATE" in setting_id))


def secret_setting_ids(db: Database) -> frozenset:  # type: ignore[valid-type]
    """Ids of the secret settings (core and external plugins): `is_secret_typed` plus EXTRA_SECRET_SETTINGS."""
    with db._db_session() as session:
        rows = session.query(Settings.id, Settings.type).filter(Settings.type.in_(("password", "file"))).all()
    return EXTRA_SECRET_SETTINGS.union(row.id for row in rows if is_secret_typed(row.id, row.type))


def is_secret_setting(key: str, secret_ids: frozenset) -> bool:
    """True when a config key names a secret setting, with its multiple-setting suffix (`_1`) and/or a `<service>_` prefix."""
    bases = (key, _MULTIPLE_SUFFIX_RX.sub("", key))
    return any(base == sid or base.endswith(f"_{sid}") for base in bases for sid in secret_ids)


def _mask_url_credentials(value: Any) -> Any:
    return URL_CREDENTIALS_RX.sub(f"{SECRET_PLACEHOLDER}@", value) if isinstance(value, str) else value


def redact_secret_settings(conf: Dict[str, Any], secret_ids: frozenset) -> Dict[str, Any]:
    """Copy of a `get_config`/`reportable_config` result with the secrets masked.

    Handles both shapes: a bare value, or the `methods=True` dict. In that dict `value` and `default` can both hold
    a secret (a template's value, the global value under a service row), so both are masked; the other fields
    (`method`, `global`, `template`, `file_name`, `is_draft`) hold none. A secret setting is masked whether or not
    it holds a value, so the answer does not tell which secrets are configured. Any other setting loses the
    credentials of the URLs it holds.
    """
    redacted = {}
    for key, data in conf.items():
        secret = is_secret_setting(key, secret_ids)
        if isinstance(data, dict):
            masked = {field: SECRET_PLACEHOLDER if secret else _mask_url_credentials(data[field]) for field in ("value", "default") if field in data}
            redacted[key] = {**data, **masked}
        else:
            redacted[key] = SECRET_PLACEHOLDER if secret else _mask_url_credentials(data)
    return redacted


def masked_setting_keys(settings: Dict[str, str], db: Database) -> list:  # type: ignore[valid-type]
    """Keys of a write whose value is what `redact_secret_settings` produces: storing it would replace a credential by its mask."""
    if not any(SECRET_PLACEHOLDER in value for value in settings.values()):
        return []
    secrets = secret_setting_ids(db)
    return sorted(key for key, value in settings.items() if (value == SECRET_PLACEHOLDER and is_secret_setting(key, secrets)) or _MASKED_URL in value)


# Settings the scheduler copies into the instance rows (`bw_instances.port`, `https_port`): their regex (`^\d+$`) lets
# `70000` through, and a row holding it makes `API.from_instance` raise. The range lives here, not in settings.json.
API_PORT_SETTINGS = frozenset(("API_HTTP_PORT", "API_HTTPS_PORT"))
# `is_valid_setting` answers these for a key that names no setting of that context: `save_config` ignores such a key, and
# a client that sends one keeps getting the answer it got before. Only a value is refused here.
IGNORED_KEY_REASONS = frozenset(("missing", "not multisite"))


def invalid_setting_values(db: Database, settings: Dict[str, Any], *, multisite: bool = False, current: Optional[Dict[str, Any]] = None) -> Dict[str, str]:  # type: ignore[valid-type]
    """`{key: reason}` for each value of a write the UI and the configurator would refuse, `{}` when all are storable.

    Same check as the UI (`Database.is_valid_setting`: the setting's regex, no embedded newline), plus the port range
    of `API_PORT_SETTINGS`. A key that names no setting is not judged (`IGNORED_KEY_REASONS`). `multisite` is for
    unprefixed keys of one service. The reason never holds the value, so the caller can return it as is.

    `current` is the stored value of each key (`get_config(methods=False)`): a key posted with that same value is not
    judged, as the UI does (it drops the unchanged variables before `check_variables`). A value stored under an older or
    looser rule must not lock out a client that writes back what it read.

    A numeric suffix on a setting that is not multiple (`API_HTTP_PORT_1`) is not ignored by `save_config`: the value
    lands on the setting itself. It is therefore judged against that setting.
    """
    invalid = {}
    for key, value in settings.items():
        text = "" if value is None else str(value)
        if current is not None and key in current and str(current[key]) == text:
            continue
        base = key
        valid, reason = db.is_valid_setting(key, value=text, multisite=multisite)
        if not valid and reason == "not multiple":
            base = _MULTIPLE_SUFFIX_RX.sub("", key)
            valid, reason = db.is_valid_setting(base, value=text, multisite=multisite)
        if not valid and reason in IGNORED_KEY_REASONS:
            continue
        if valid and base in API_PORT_SETTINGS and Database.parse_port(value) is None:
            valid, reason = False, "not a port number between 1 and 65535"
        if not valid:
            invalid[key] = reason
    return invalid


def invalid_values_response(invalid: Dict[str, str]):
    """The 400 that names each refused key and its reason."""
    from fastapi.responses import JSONResponse

    message = "; ".join(f"Invalid value for {key}: {reason}" for key, reason in sorted(invalid.items()))
    return JSONResponse(status_code=400, content={"status": "error", "message": message})


def caller_may_write(request: Any, resource_type: str, permission: str, resource_id: str = "*") -> bool:
    """True for an admin, or a caller holding `permission` on `resource_id` (every resource by default). Fails closed."""
    from fastapi import HTTPException

    from .auth.biscuit import authorize_resource

    try:
        authorize_resource(request, resource_type, permission, resource_id)
    except HTTPException:
        return False
    return True


USER_PASSWORD_RX = re_compile(r"^(?=.*\p{Ll})(?=.*\p{Lu})(?=.*\d)(?=.*\P{Alnum}).{8,}$")
BCRYPT_HASH_RX = re_compile(r"^\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}\Z")
RECOMMENDED_BCRYPT_COST = 12  # below this, a supplied pre-hashed credential triggers a warning
MIN_BCRYPT_COST = 10  # absolute floor; a supplied pre-hashed credential below this is refused
MAX_PASSWORD_BYTES = 72  # bcrypt only consumes the first 72 bytes of a secret; 5.x raises ValueError on more

BISCUIT_PUBLIC_KEY_FILE = LIB_DIR.joinpath(".api_biscuit_public_key")
BISCUIT_PRIVATE_KEY_FILE = LIB_DIR.joinpath(".api_biscuit_private_key")


def _bcrypt_secret(password: str) -> bytes:
    # bcrypt only ever consumes the first 72 bytes of a secret. bcrypt 4.x truncated
    # longer input silently; bcrypt 5.x raises ValueError instead. Truncate explicitly
    # so behaviour (and every already-stored hash) stays identical across both versions.
    # Set-time flows reject >72 bytes up front (see password_exceeds_bcrypt_limit); this
    # truncation only matters for verifying legacy hashes created before that cap existed.
    return password.encode("utf-8")[:MAX_PASSWORD_BYTES]


def password_exceeds_bcrypt_limit(password: str) -> bool:
    """True if the password is longer than bcrypt's MAX_PASSWORD_BYTES-byte limit.

    bcrypt 5.x raises a ValueError past 72 bytes (4.x silently truncated). Password
    set/change flows reject overly long input with this check so nothing is silently
    truncated going forward; verification still truncates so pre-cap hashes keep working.
    """
    return len(password.encode("utf-8")) > MAX_PASSWORD_BYTES


def gen_password_hash(password: str) -> bytes:
    return hashpw(_bcrypt_secret(password), gensalt(rounds=13))


def is_bcrypt_hash(value: str) -> bool:
    """True if value is a well-formed bcrypt hash this build's bcrypt lib can verify."""
    if not BCRYPT_HASH_RX.match(value):
        return False
    try:
        checkpw(b"bunkerweb-bcrypt-probe", value.encode("utf-8"))
    except (ValueError, TypeError):
        return False  # prefix/format the installed bcrypt lib cannot parse -> treat as plaintext
    return True


def bcrypt_cost(value: str) -> int:
    """Cost factor of a bcrypt hash. Caller must ensure value passed is_bcrypt_hash() first."""
    return int(value[4:6])


def check_password(password: str, hashed: bytes) -> bool:
    try:
        return checkpw(_bcrypt_secret(password), hashed)
    except ValueError:
        LOGGER.warning("Stored bcrypt hash is unusable, credential check refused")
        # Spend the normal cost-13 verification work even when the stored salt is invalid.
        checkpw(_bcrypt_secret(password), b"$2b$13$sVeBUZx0Jw7D4gGJQf7k7O5Wh2tJReLrfhp/SdAkh7AaQ.PuzvAmC")
        return False
