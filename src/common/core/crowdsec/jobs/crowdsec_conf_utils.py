#!/usr/bin/env python3
"""Settings resolution for the per-service CrowdSec configuration.

Every CROWDSEC_* setting is context=multisite, so each service resolves its own
value: the ``{service}_NAME`` key when it exists, the unprefixed key otherwise, and
finally the plugin default. Only ``common_utils`` is imported so it can be unit tested
with just ``src/common/utils`` on the path; callers pass ``os.getenv`` (never a ``from os import environ`` binding,
which freezes on a start-time snapshot of the job environment).
"""

from base64 import b64decode
from binascii import Error as Base64Error
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from common_utils import parse_duration_int  # type: ignore

# Template variable -> plugin.json default
SETTINGS = {
    "CROWDSEC_API": "http://crowdsec:8080",
    "CROWDSEC_API_KEY": "",
    "CROWDSEC_API_SSL_VERIFY": "",
    "CROWDSEC_API_TLS_AUTH": "no",
    "CROWDSEC_MANAGEMENT_LOGIN": "",
    "CROWDSEC_MANAGEMENT_PASSWORD": "",
    "CROWDSEC_MODE": "live",
    "CROWDSEC_ENABLE_INTERNAL": "no",
    "CROWDSEC_REQUEST_TIMEOUT": "1s",
    "CROWDSEC_STREAM_REQUEST_TIMEOUT": "15s",
    "CROWDSEC_EXCLUDE_LOCATION": "",
    "CROWDSEC_SCENARIOS_CONTAINING": "",
    "CROWDSEC_SCENARIOS_NOT_CONTAINING": "",
    "CROWDSEC_CAPTCHA_PROVIDER": "captcha",
    "CROWDSEC_CACHE_EXPIRATION": "1s",
    "CROWDSEC_UPDATE_FREQUENCY": "10s",
    "CROWDSEC_APPSEC_URL": "",
    "CROWDSEC_APPSEC_FAILURE_ACTION": "passthrough",
    "CROWDSEC_APPSEC_CONNECT_TIMEOUT": "100ms",
    "CROWDSEC_APPSEC_SEND_TIMEOUT": "100ms",
    "CROWDSEC_APPSEC_PROCESS_TIMEOUT": "500ms",
    "CROWDSEC_ALWAYS_SEND_TO_APPSEC": "no",
    "CROWDSEC_APPSEC_DROP_UNREADABLE_BODY": "no",
    "CROWDSEC_USAGE_METRICS": "yes",
    "CROWDSEC_APPSEC_SSL_VERIFY": "no",
}

# Rendered as the bare integer the vendored bouncer expects, in the unit it reads them in
DURATION_SETTINGS = {
    "CROWDSEC_REQUEST_TIMEOUT": "ms",
    "CROWDSEC_STREAM_REQUEST_TIMEOUT": "ms",
    "CROWDSEC_CACHE_EXPIRATION": "s",
    "CROWDSEC_UPDATE_FREQUENCY": "s",
    "CROWDSEC_APPSEC_CONNECT_TIMEOUT": "ms",
    "CROWDSEC_APPSEC_SEND_TIMEOUT": "ms",
    "CROWDSEC_APPSEC_PROCESS_TIMEOUT": "ms",
}

# Rendered as the true/false literals the bouncer config parser expects
BOOLEAN_SETTINGS = frozenset(
    {
        "CROWDSEC_API_SSL_VERIFY",
        "CROWDSEC_API_TLS_AUTH",
        "CROWDSEC_ENABLE_INTERNAL",
        "CROWDSEC_ALWAYS_SEND_TO_APPSEC",
        "CROWDSEC_APPSEC_DROP_UNREADABLE_BODY",
        "CROWDSEC_USAGE_METRICS",
        "CROWDSEC_APPSEC_SSL_VERIFY",
    }
)

# Free-text values rendered on a line of their own: a line break would add configuration keys
LINE_SETTINGS = frozenset({"CROWDSEC_SCENARIOS_CONTAINING", "CROWDSEC_SCENARIOS_NOT_CONTAINING"})

# Files the job caches next to crowdsec.conf for a service that authenticates to the Local API with a client certificate
TLS_CERT_NAME = "client.crt"
TLS_KEY_NAME = "client.key"


def get_setting(getenv, name: str, service: str = "", default: str = "") -> str:
    """Resolve one setting for one service, falling back to global then to default."""
    if service:
        value = getenv(f"{service}_{name}")
        if value is not None:
            return value
    return getenv(name, default)


def get_services(getenv):
    """Return (enabled, disabled) service ids.

    In multisite a service id is the server name; otherwise the whole instance is the
    single service with an empty id, which is also the empty ``service_id`` the job
    cache uses for instance-wide files.
    """
    if getenv("MULTISITE", "no") != "yes":
        if get_setting(getenv, "USE_CROWDSEC", default="no") == "yes":
            return [""], []
        return [], []

    enabled, disabled = [], []
    for server in getenv("SERVER_NAME", "").strip().split():
        if get_setting(getenv, "USE_CROWDSEC", server, "no") == "yes":
            enabled.append(server)
        else:
            disabled.append(server)
    return enabled, disabled


def render_variables(getenv, service: str = "", tls_files: Optional[Tuple[str, str]] = None):
    """Template variables for one service's crowdsec.conf.

    ``tls_files`` is the (certificate, key) path pair the job cached for a service that authenticates to the
    Local API with a client certificate. Without it the bouncer is given no path, and refuses to start rather than
    fall back to the API key the operator meant to replace.
    """
    variables = {}
    for name, default in SETTINGS.items():
        value = get_setting(getenv, name, service, default)
        if name == "CROWDSEC_API_SSL_VERIFY" and not value:
            pass  # unset: crowdsec.conf omits the key and the Local API follows CROWDSEC_APPSEC_SSL_VERIFY
        elif name in BOOLEAN_SETTINGS:
            value = "true" if value == "yes" else "false"
        elif name in LINE_SETTINGS:
            value = default if any(char in value for char in "\r\n") else value.strip()
        elif name in DURATION_SETTINGS:
            unit = DURATION_SETTINGS[name]
            try:
                value = str(parse_duration_int(value, unit))
            except ValueError:
                value = str(parse_duration_int(default, unit))
        variables[name] = value
    variables["CROWDSEC_API_TLS_CERT_FILE"], variables["CROWDSEC_API_TLS_KEY_FILE"] = tls_files or ("", "")
    return variables


def _pick_source(priority: str, file_path: str, data: str) -> Tuple[str, str]:
    """Choose between the path and the inline data, falling back to whichever is actually set."""
    if priority == "file":
        return (file_path, "") if file_path else ("", data)
    return ("", data) if data else (file_path, "")


def _normalize_pem(data: str, kind: str) -> Tuple[Optional[bytes], str]:
    """PEM bytes from plaintext PEM or from the base64 of one."""
    text = data.strip()
    if "-----BEGIN" not in text:
        try:
            text = b64decode(text, validate=True).decode().strip()
        except (Base64Error, ValueError):
            return None, f"{kind} is neither PEM nor base64 of a PEM"
    if "-----BEGIN" not in text:
        return None, f"{kind} is not a PEM"
    return text.encode() + b"\n", ""


def _read_material(data: str, file_path: str, kind: str) -> Tuple[Optional[bytes], str]:
    """PEM bytes from a file the scheduler can read, or from inline PEM/base64 data."""
    if file_path:
        path = Path(file_path)
        try:
            if not path.is_file():
                return None, f"{kind} file {file_path} is not a valid file"
            return path.read_bytes(), ""
        except OSError as e:
            # An unreadable file is one service's problem: it must not stop the other services' configuration
            return None, f"{kind} file {file_path} cannot be read ({e.strerror or e})"
    pem, error = _normalize_pem(data, kind)
    return (pem, "") if pem else (None, error or f"No {kind} supplied")


def resolve_tls_client(getenv: Callable[..., Optional[str]], service: str = "") -> Tuple[Optional[Dict[str, bytes]], str]:
    """Certificate and key a service presents to the Local API, validated as a pair.

    Returns ``(None, "")`` when the service does not use client authentication, ``(None, reason)`` when it asks for
    it but the material is unusable, and ``({"cert": bytes, "key": bytes}, "")`` otherwise.
    """
    if get_setting(getenv, "CROWDSEC_API_TLS_AUTH", service, "no") != "yes":
        return None, ""

    def setting(name: str) -> str:
        return get_setting(getenv, name, service, "")

    cert_path, cert_data = setting("CROWDSEC_API_TLS_CERT"), setting("CROWDSEC_API_TLS_CERT_DATA")
    key_path, key_data = setting("CROWDSEC_API_TLS_KEY"), setting("CROWDSEC_API_TLS_KEY_DATA")
    if not (cert_path or cert_data) or not (key_path or key_data):
        return None, "CROWDSEC_API_TLS_CERT(_DATA) and CROWDSEC_API_TLS_KEY(_DATA) must both be set to use TLS client authentication"

    priority = setting("CROWDSEC_API_TLS_CERT_PRIORITY") or "file"
    cert_file, cert_inline = _pick_source(priority, cert_path, cert_data)
    key_file, key_inline = _pick_source(priority, key_path, key_data)
    cert, error = _read_material(cert_inline, cert_file, "cert")
    if cert is None:
        return None, f"Invalid client certificate: {error}"
    key, error = _read_material(key_inline, key_file, "key")
    if key is None:
        return None, f"Invalid client key: {error}"

    from certificate_utils import parse_certificate  # type: ignore

    try:
        parse_certificate(cert, key)
    except ValueError as e:
        return None, str(e)
    return {"cert": cert, "key": key}, ""
