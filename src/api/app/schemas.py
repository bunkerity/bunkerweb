from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
    RootModel,
    BeforeValidator,
    StrictBool,
)
from typing import Optional, List, Dict, Union, Literal, Annotated, Any

from ip_identity import normalize_ip  # type: ignore
from model import METHODS_ENUM, Instances, Jobs, Plugins, Settings  # type: ignore
from urllib.parse import urlsplit

from custom_configs_validation import (  # type: ignore  # noqa: F401
    CUSTOM_CONFIG_TYPES,
    NAME_RX as NAME_RX,  # re-exported: tests/unit/api pins schemas.NAME_RX is the shared object
    normalize_type as normalize_config_type,
    TYPE_ERROR_MESSAGE,
    validate_name as validate_config_name,
)

# What the columns behind the request values hold (`model.py`): PostgreSQL refuses more, SQLite stores it.
DB_INT_MAX = 2**31 - 1
# No NUL either: a ban body may arrive as a string of JSON, which the entry check of the request does not decode.
DbName = Annotated[str, Field(max_length=256, pattern=r"^[^\x00]*$")]


def _check_method(value: Optional[str]) -> Optional[str]:
    """A method outside the column's enum: SQLite stores it, and then the rows can no longer be read."""
    if value is not None and value not in METHODS_ENUM.enums:
        raise ValueError(f"method must be one of {', '.join(METHODS_ENUM.enums)}")
    return value


def _check_widths(table: type, row: Dict[str, Any], owner: str) -> None:
    """Refuse a string of a free-form row that is wider than the column of ``table`` it goes to."""
    for column in table.__table__.columns:
        value, width = row.get(column.name), getattr(column.type, "length", None)
        if width and isinstance(value, str) and len(value) > width:
            raise ValueError(f"{column.name} of {owner} is longer than {width} characters")


# Accepted config types - Literal includes both underscore and hyphen variants for OpenAPI docs.
# Normalized form (CUSTOM_CONFIG_TYPES, shared with every other write source) uses underscores.
ConfigTypeLiteral = Literal[
    # HTTP-level
    "http",
    "server_http",
    "server-http",
    "default_server_http",
    "default-server-http",
    # ModSecurity
    "modsec_crs",
    "modsec-crs",
    "modsec",
    # Stream
    "stream",
    "server_stream",
    "server-stream",
    # CRS plugins
    "crs_plugins_before",
    "crs-plugins-before",
    "crs_plugins_after",
    "crs-plugins-after",
]

# Kept for callers that still import the API's own name for the canonical set.
CONFIG_TYPES = set(CUSTOM_CONFIG_TYPES)


def _normalize_and_validate_config_type(v: str) -> str:
    """Normalize and validate config type, raising ValueError if invalid."""
    if not isinstance(v, str):
        raise ValueError("type must be a string")
    normalized = normalize_config_type(v)
    if normalized is None:
        # Same string every source uses (design AC 2) -- this used to be a locally-sorted
        # re-derivation of the same verdict, which drifted from the CLI's copy of this exact
        # message the moment a sibling lane started reusing TYPE_ERROR_MESSAGE verbatim.
        raise ValueError(TYPE_ERROR_MESSAGE)
    return normalized


# Annotated type that normalizes input and validates against CONFIG_TYPES
ConfigType = Annotated[ConfigTypeLiteral, BeforeValidator(_normalize_and_validate_config_type)]


class BanRequest(BaseModel):
    ip: str
    exp: int = Field(86400, le=DB_INT_MAX, description="Expiration in seconds (0 means permanent)")
    reason: DbName = Field("api", description="Reason for ban")
    service: Optional[DbName] = Field(None, description="Service name if service-specific ban")

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v):
        # Normalize, don't just validate: one address is one ban whatever its spelling (expanded, upper case,
        # IPv4-mapped). Storing "2001:0DB8::1" verbatim would create a ban that can never match the request it
        # was meant to block.
        return normalize_ip(v)  # Raises ValueError for anything but a bare IP address

    @field_validator("exp")
    @classmethod
    def validate_exp(cls, v):
        if v < 0:
            raise ValueError("exp must be non-negative")
        return v


class UnbanRequest(BaseModel):
    ip: str
    service: Optional[DbName] = Field(None, description="Service name if service-specific unban")
    remove_crowdsec_decisions: bool = Field(False, description="CrowdSec lease only: also delete the CrowdSec decisions behind the ban")
    confirmed: bool = Field(False, description="CrowdSec lease only: the caller reviewed the decisions that will be deleted")
    decision_keys: Optional[List[str]] = Field(None, description="CrowdSec lease only: keys of the reviewed decisions, as returned by the preview")

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v):
        # Normalize, don't just validate: one address is one ban whatever its spelling (expanded, upper case,
        # IPv4-mapped). Storing "2001:0DB8::1" verbatim would create a ban that can never match the request it
        # was meant to block.
        return normalize_ip(v)  # Raises ValueError for anything but a bare IP address


# Instances
def _normalize_tls_mode(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    value = value.strip().lower()
    if value not in ("off", "pinned"):
        raise ValueError('tls_mode must be "off" or "pinned"')
    return value


def _normalize_tls_fingerprint(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    normalized = value.strip().lower().replace(":", "")
    if normalized == "":
        return None
    if len(normalized) != 64 or any(c not in "0123456789abcdef" for c in normalized):
        raise ValueError("tls_fingerprint must be a SHA-256 hex digest (64 hex chars, optional colons)")
    return normalized


class InstanceCreateRequest(BaseModel):
    hostname: str
    name: Optional[str] = Field(None, max_length=256, description="Friendly name for the instance")
    port: Optional[int] = Field(None, description="API HTTP port; defaults from settings if omitted")
    listen_https: Optional[bool] = Field(None, description="If true, instance API listens over HTTPS")
    https_port: Optional[int] = Field(None, description="API HTTPS port; defaults from settings if omitted")
    server_name: Optional[str] = Field(None, max_length=256, description="API server_name/Host header; defaults if omitted")
    method: Optional[str] = Field("ui", description='Source method tag (defaults to "ui")')
    credential: Optional[str] = Field(None, description="Per-instance control-plane API token (write-only; stored encrypted, never returned)")
    tls_mode: Optional[str] = Field(None, description='Per-instance TLS trust for control-plane dials: "off" (default) or "pinned"')
    tls_fingerprint: Optional[str] = Field(None, description="Peer certificate SHA-256 hex digest; required for tls_mode=pinned")

    @field_validator("hostname")
    @classmethod
    def validate_hostname(cls, value: str) -> str:
        if "@" in value:
            raise ValueError("hostname must not contain '@'")
        return value

    @field_validator("tls_mode")
    @classmethod
    def validate_tls_mode(cls, value: Optional[str]) -> Optional[str]:
        return _normalize_tls_mode(value)

    @field_validator("tls_fingerprint")
    @classmethod
    def validate_tls_fingerprint(cls, value: Optional[str]) -> Optional[str]:
        return _normalize_tls_fingerprint(value)

    @field_validator("method")
    @classmethod
    def validate_method(cls, value: Optional[str]) -> Optional[str]:
        return _check_method(value)

    @model_validator(mode="after")
    def validate_pinned_fingerprint(self):
        if self.tls_mode == "pinned" and not self.tls_fingerprint:
            raise ValueError("tls_fingerprint is required when tls_mode=pinned")
        return self


class InstancesDeleteRequest(BaseModel):
    instances: List[str]


class InstanceEnrollRequest(BaseModel):
    ttl_seconds: Optional[int] = Field(None, ge=1, le=3600, description="Lifetime of the issued join code in seconds (default 900, hard cap 3600)")


class InstanceEnrollRedeemRequest(BaseModel):
    """Payload of the one unauthenticated endpoint: a booting instance redeeming its join code."""

    hostname: str = Field(..., min_length=1, max_length=256)
    # Bounded so an unauthenticated caller cannot make the server hash an arbitrarily large body.
    code: str = Field(..., min_length=1, max_length=512)

    @field_validator("hostname")
    @classmethod
    def validate_hostname(cls, value: str) -> str:
        if "@" in value:
            raise ValueError("hostname must not contain '@'")
        return value


class InstanceUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, max_length=256, description="Friendly name for the instance")
    port: Optional[int] = Field(None, description="API HTTP port")
    listen_https: Optional[bool] = Field(None, description="If true, instance API listens over HTTPS")
    https_port: Optional[int] = Field(None, description="API HTTPS port")
    server_name: Optional[str] = Field(None, max_length=256, description="API server_name/Host header")
    method: Optional[str] = Field(None, description="Source method tag")
    credential: Optional[str] = Field(None, description="Per-instance control-plane API token (write-only); empty string clears it")
    tls_mode: Optional[str] = Field(None, description='Per-instance TLS trust: "off" or "pinned"')
    tls_fingerprint: Optional[str] = Field(None, description="Peer certificate SHA-256 hex digest; empty string clears it when tls_mode is off")

    @field_validator("tls_mode")
    @classmethod
    def validate_tls_mode(cls, value: Optional[str]) -> Optional[str]:
        return _normalize_tls_mode(value)

    @field_validator("tls_fingerprint")
    @classmethod
    def validate_tls_fingerprint(cls, value: Optional[str]) -> Optional[str]:
        return _normalize_tls_fingerprint(value)

    @field_validator("method")
    @classmethod
    def validate_method(cls, value: Optional[str]) -> Optional[str]:
        return _check_method(value)

    @model_validator(mode="after")
    def validate_pinned_fingerprint(self):
        if self.tls_mode == "pinned" and not self.tls_fingerprint:
            raise ValueError("tls_fingerprint is required when tls_mode=pinned")
        return self


# Services
class ServiceCreateRequest(BaseModel):
    server_name: str = Field(..., description="Service server_name (first token used as ID)")
    is_draft: bool = Field(False, description="Create as draft service")
    variables: Optional[Dict[str, str]] = Field(None, description="Unprefixed settings for the service")
    method: Optional[Literal["ui", "api"]] = Field(None, description="`ui` is kept for the web UI's own credential only; anything else records `api`")


class ServiceUpdateRequest(BaseModel):
    server_name: Optional[str] = Field(None, description="Rename the service (first token used as ID)")
    is_draft: Optional[bool] = Field(None, description="Set draft flag")
    variables: Optional[Dict[str, str]] = Field(None, description="Unprefixed settings to upsert for the service")
    method: Optional[Literal["ui", "api"]] = Field(None, description="`ui` is kept for the web UI's own credential only; anything else records `api`")


# Configs
class ConfigCreateRequest(BaseModel):
    service: Optional[str] = Field(None, description='Service id; use "global" or leave empty for global')
    type: ConfigType = Field(..., description="Config type")
    name: str = Field(..., description=r"Config name (^[\w_-]{1,255}\Z)")
    data: str = Field(..., description="Config content as UTF-8 string")
    is_draft: bool = Field(False, description="Mark custom config as draft")
    method: Optional[Literal["ui", "api"]] = Field(None, description="`ui` is kept for the web UI's own credential only; anything else records `api`")

    @field_validator("service")
    @classmethod
    def _normalize_service(cls, v: Optional[str]) -> Optional[str]:
        return None if v in (None, "", "global") else v

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        v = v.strip()
        err = validate_config_name(v)
        if err:
            raise ValueError(err)
        return v


def _normalize_optional_config_type(v: Optional[str]) -> Optional[str]:
    """Normalize and validate optional config type."""
    if v is None:
        return None
    return _normalize_and_validate_config_type(v)


# Optional ConfigType for update requests
OptionalConfigType = Annotated[Optional[ConfigTypeLiteral], BeforeValidator(_normalize_optional_config_type)]


class ConfigUpdateRequest(BaseModel):
    service: Optional[str] = Field(None, description='New service id; use "global" or leave empty for global')
    type: OptionalConfigType = Field(None, description="New config type")
    name: Optional[str] = Field(None, description="New config name")
    data: Optional[str] = Field(None, description="New config content as UTF-8 string")
    is_draft: Optional[bool] = Field(None, description="Update draft flag")

    @field_validator("service")
    @classmethod
    def _normalize_service(cls, v: Optional[str]) -> Optional[str]:
        return None if v in (None, "", "global") else v

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip()
        err = validate_config_name(v)
        if err:
            raise ValueError(err)
        return v


class ConfigKey(BaseModel):
    service: Optional[str] = Field(None, description='Service id; use "global" or leave empty for global')
    type: ConfigType
    name: str

    @field_validator("service")
    @classmethod
    def _normalize_service(cls, v: Optional[str]) -> Optional[str]:
        return None if v in (None, "", "global") else v

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        v = v.strip()
        err = validate_config_name(v)
        if err:
            raise ValueError(err)
        return v


class ConfigsDeleteRequest(BaseModel):
    configs: List[ConfigKey] = Field(..., min_length=1)


# Cache
class CacheFileKey(BaseModel):
    service: Optional[str] = Field(None, description='Service id; use "global" or leave empty for global')
    plugin: str
    jobName: str
    fileName: str

    @field_validator("service")
    @classmethod
    def _normalize_service(cls, v: Optional[str]) -> Optional[str]:
        return None if v in (None, "", "global") else v

    @field_validator("plugin", "jobName", "fileName")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must be a non-empty string")
        return v


class CacheFilesDeleteRequest(BaseModel):
    cache_files: List[CacheFileKey] = Field(..., min_length=1)
    include_sensitive: bool = Field(False, description="Also delete sensitive entries (keys, secrets); Basic API admin or API_TOKEN only")


# Web cache (proxy_cache) management
class WebCachePurgeUrl(BaseModel):
    url: str = Field(
        ...,
        max_length=8192,
        description="Absolute URL whose cached response should be purged",
    )
    key: Optional[str] = Field(
        None,
        max_length=4096,
        description="Custom PROXY_CACHE_KEY template if the service overrides the default",
    )

    @field_validator("url")
    @classmethod
    def _non_empty_url(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("url must be a non-empty string")
        try:
            parsed = urlsplit(v)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError as exc:
            raise ValueError("url must be an absolute HTTP(S) URL") from exc
        if parsed.scheme.lower() not in {"http", "https"} or not hostname:
            raise ValueError("url must be an absolute HTTP(S) URL")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("url must not contain credentials")
        if "#" in v:
            raise ValueError("url must not contain a fragment")
        if port is not None and not 1 <= port <= 65535:
            raise ValueError("url port must be between 1 and 65535")

        # Match the variables reconstructed by the instance-side Lua handler:
        # normalized scheme/host, an explicit port when supplied, and a request
        # URI that always starts with a slash (including query-only URLs).
        host = hostname.lower()
        authority = f"[{host}]" if ":" in host else host
        if port is not None:
            authority = f"{authority}:{port}"
        request_uri = parsed.path or "/"
        if "?" in v:
            request_uri = f"{request_uri}?{parsed.query}"
        return f"{parsed.scheme.lower()}://{authority}{request_uri}"

    @field_validator("key")
    @classmethod
    def _non_empty_key(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("key must be a non-empty string when provided")
        return v


class WebCachePurgeRequest(BaseModel):
    scope: Literal["all", "url"] = Field(
        "url",
        description='"all" clears the whole proxy cache; "url" purges specific URLs',
    )
    urls: Optional[List[WebCachePurgeUrl]] = Field(
        None,
        max_length=100,
        description="URLs to purge when scope is 'url'",
    )

    @model_validator(mode="after")
    def _require_urls_for_url_scope(self):
        if self.scope == "url" and not self.urls:
            raise ValueError("scope 'url' requires a non-empty 'urls' list")
        return self


# Certificates
_CERTIFICATE_PROVIDER_METADATA_KEYS = frozenset({"cache_checksum", "cert_name", "legacy", "managed_by", "service_ids"})


def _non_secret_certificate_metadata(value: Dict[str, Any]) -> Dict[str, Any]:
    forbidden = ("password", "secret", "credential", "private_key", "api_key", "token")

    reserved = _CERTIFICATE_PROVIDER_METADATA_KEYS.intersection(value)
    if reserved:
        raise ValueError(f"renewal_metadata keys are provider-managed and cannot be changed: {', '.join(sorted(reserved))}")

    def check(nested: Any) -> None:
        if isinstance(nested, dict):
            for key, item in nested.items():
                normalized = str(key).lower()
                if any(marker in normalized for marker in forbidden):
                    raise ValueError("renewal_metadata must not contain credentials or private keys")
                check(item)
        elif isinstance(nested, (list, tuple)):
            for item in nested:
                check(item)

    check(value)
    return value


class CertificateCreateRequest(BaseModel):
    source: Literal["letsencrypt", "selfsigned"]
    name: str = Field(..., min_length=1, max_length=256)
    description: str = Field("", max_length=4096)
    common_name: str = Field(..., min_length=1, max_length=253)
    sans: List[str] = Field(default_factory=list, max_length=100)
    service_ids: List[str] = Field(default_factory=list, max_length=100)
    primary: bool = True
    valid_days: int = Field(365, ge=1, le=825)
    key_type: Literal["ec", "rsa"] = "ec"
    renewal_metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("name", "common_name")
    @classmethod
    def _certificate_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("must be a non-empty string without NUL bytes")
        return value

    @field_validator("sans", "service_ids")
    @classmethod
    def _certificate_unique_values(cls, values: List[str]) -> List[str]:
        normalized = list(dict.fromkeys(value.strip() for value in values if value.strip()))
        if any("\x00" in value or len(value) > 253 for value in normalized):
            raise ValueError("values must be at most 253 characters without NUL bytes")
        return normalized

    @field_validator("renewal_metadata")
    @classmethod
    def _certificate_metadata(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        return _non_secret_certificate_metadata(value)

    @model_validator(mode="after")
    def _letsencrypt_requires_service(self):
        if self.source == "letsencrypt" and not self.service_ids:
            raise ValueError("Let's Encrypt issuance requires at least one service_id")
        return self


class CertificateUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=256)
    description: Optional[str] = Field(None, max_length=4096)
    renewal_metadata: Optional[Dict[str, Any]] = None

    @field_validator("name")
    @classmethod
    def _certificate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("name must be a non-empty string without NUL bytes")
        return value

    @field_validator("renewal_metadata")
    @classmethod
    def _certificate_update_metadata(cls, value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return _non_secret_certificate_metadata(value) if value is not None else None


class CertificateAttachmentRequest(BaseModel):
    service_id: str = Field(..., min_length=1, max_length=256)
    primary: bool = True

    @field_validator("service_id")
    @classmethod
    def _certificate_service_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("service_id must be a non-empty string")
        return value


class CertificateRenewRequest(BaseModel):
    valid_days: int = Field(365, ge=1, le=825)


class CertificateRevokeRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=512)


# Redirects
# The rule fields are re-validated against the redirect plugin's own regexes in the database
# layer; the constraints here only keep obviously malformed payloads out of it.
class RedirectCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    description: str = Field("", max_length=4096)
    from_path: str = Field("/", min_length=1, max_length=256)
    to_url: str = Field(..., min_length=1, max_length=512)
    status_code: Literal["301", "302", "303", "307", "308"] = "301"
    append_request_uri: bool = False
    service_ids: List[str] = Field(default_factory=list, max_length=100)

    @field_validator("name", "from_path", "to_url")
    @classmethod
    def _redirect_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("must be a non-empty string without NUL bytes")
        return value

    @field_validator("service_ids")
    @classmethod
    def _redirect_service_ids(cls, value: List[str]) -> List[str]:
        cleaned = [item.strip() for item in value if item and item.strip()]
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("service_ids must not contain duplicates")
        return cleaned


class RedirectUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=256)
    description: Optional[str] = Field(None, max_length=4096)
    from_path: Optional[str] = Field(None, min_length=1, max_length=256)
    to_url: Optional[str] = Field(None, min_length=1, max_length=512)
    status_code: Optional[Literal["301", "302", "303", "307", "308"]] = None
    append_request_uri: Optional[bool] = None

    @field_validator("name", "from_path", "to_url")
    @classmethod
    def _redirect_optional_non_empty(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("must be a non-empty string without NUL bytes")
        return value


class RedirectAttachmentRequest(BaseModel):
    service_id: str = Field(..., min_length=1, max_length=256)

    @field_validator("service_id")
    @classmethod
    def _redirect_service_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("service_id must be a non-empty string")
        return value


# Upstreams
# Every field here ends up verbatim in an NGINX ``upstream {}`` block; the database layer
# re-validates them, the constraints below only keep obviously malformed payloads out of it.
class UpstreamServerRequest(BaseModel):
    host: str = Field(..., min_length=1, max_length=256)
    weight: int = Field(1, ge=1, le=1000)
    max_fails: int = Field(1, ge=0, le=1000)
    fail_timeout: str = Field("10s", min_length=1, max_length=16)
    backup: bool = False
    down: bool = False

    @field_validator("host", "fail_timeout")
    @classmethod
    def _upstream_server_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("must be a non-empty string without NUL bytes")
        return value


class UpstreamAttachmentRequest(BaseModel):
    service_id: str = Field(..., min_length=1, max_length=256)
    match_path: str = Field("/", min_length=1, max_length=256)

    @field_validator("service_id")
    @classmethod
    def _upstream_service_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("service_id must be a non-empty string")
        return value

    @field_validator("match_path")
    @classmethod
    def _upstream_match_path(cls, value: str) -> str:
        value = value.strip()
        if not value.startswith("/"):
            raise ValueError("match_path must start with /")
        return value


class UpstreamCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str = Field("", max_length=4096)
    # http and grpc are proxied per location; stream takes over the whole connection and
    # therefore ignores match_path. backend_ssl is orthogonal (https:// / grpcs://).
    protocol: Literal["http", "grpc", "stream"] = "http"
    backend_ssl: bool = False
    method: Literal["round_robin", "least_conn", "ip_hash"] = "round_robin"
    keepalive: Optional[int] = Field(None, ge=1, le=10000)
    servers: List[UpstreamServerRequest] = Field(..., min_length=1, max_length=64)
    services: List[UpstreamAttachmentRequest] = Field(default_factory=list, max_length=100)

    @field_validator("name")
    @classmethod
    def _upstream_name(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("must be a non-empty string without NUL bytes")
        return value


class UpstreamUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=64)
    description: Optional[str] = Field(None, max_length=4096)
    protocol: Optional[Literal["http", "grpc", "stream"]] = None
    backend_ssl: Optional[bool] = None
    method: Optional[Literal["round_robin", "least_conn", "ip_hash"]] = None
    # Explicitly nullable: null clears the keepalive directive, omitting the field keeps it.
    keepalive: Optional[int] = Field(None, ge=1, le=10000)
    servers: Optional[List[UpstreamServerRequest]] = Field(None, min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def _upstream_optional_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("must be a non-empty string without NUL bytes")
        return value


# Jobs
class JobItem(BaseModel):
    plugin: str
    name: Optional[str] = Field(None, description="Job name (optional; not required to trigger)")

    @field_validator("plugin")
    @classmethod
    def _non_empty_plugin(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("plugin must be a non-empty string")
        return v


class RunJobsRequest(BaseModel):
    jobs: List[JobItem] = Field(..., min_length=1)


# Global settings
Scalar = Union[str, int, float, bool, None]


class GlobalSettingsUpdate(RootModel[Dict[str, Scalar]]):
    @field_validator("root")
    @classmethod
    def _validate_scalars(cls, v: Dict[str, Scalar]) -> Dict[str, Scalar]:
        if not isinstance(v, dict):
            raise ValueError("Body must be a JSON object")
        for k, val in v.items():
            if isinstance(val, (dict, list)):
                raise ValueError(f"Invalid value for {k}: must be scalar")
        return v


class ValidateSettingRequest(BaseModel):
    setting: str = Field(..., description="Setting name to validate")
    value: Optional[str] = Field(None, description="Value to validate against the setting regex")
    multisite: bool = Field(False, description="Whether to validate as a multisite setting")
    extra_services: Optional[List[str]] = Field(None, description="Additional service names for context")


# `api` is allowed because the UI saves a service under the method that owns it (`routes/services.py`,
# `override_method`): editing one created through the API sends `api`. `Database._methods_are_compatible`
# already treats ui/api/wizard as one family, and the caller is authenticated on this API either way.
_ALLOWED_BULK_METHODS = {"autoconf", "scheduler", "manual", "ui", "api", "wizard"}
# Narrower still for the *instances* bulk reconcile, which is a DELETE-by-method followed by a
# re-INSERT from the payload: a call carrying a method whose rows can be enrolled deletes every
# enrolled row the payload omits, credential included. `"manual"` joined `"ui"` here on 2026-09-02,
# when environment-declared instances became enrollable: the rebuild `save_config.py` drives now
# carries a minted credential across (`db_methods/instances.py`), but only because it sends
# the whole roster again from the environment, which an API caller has no way to reproduce.
# Nothing in-tree passes either -- autoconf sends "autoconf" and `save_config.py` calls
# `db.update_instances()` directly, not this route -- so this closes a door, not a workflow.
_ALLOWED_INSTANCE_BULK_METHODS = _ALLOWED_BULK_METHODS - {"ui", "api", "manual"}


def _validate_instance_bulk_method(v: str) -> str:
    if v not in _ALLOWED_INSTANCE_BULK_METHODS:
        raise ValueError(f"Method '{v}' is not allowed for bulk instance operations. Allowed: {', '.join(sorted(_ALLOWED_INSTANCE_BULK_METHODS))}")
    return v


def _validate_bulk_method(v: str) -> str:
    """Only allow known bulk methods — a free `method` field must not name an owner this API does not know."""
    if v not in _ALLOWED_BULK_METHODS:
        raise ValueError(f"Method '{v}' is not allowed for bulk operations. Allowed: {', '.join(sorted(_ALLOWED_BULK_METHODS))}")
    return v


class SaveConfigRequest(BaseModel):
    config: Dict[str, str] = Field(..., description="Full config environment dict")
    method: str = Field(..., description="Source method (e.g. 'autoconf')")
    changed: bool = Field(False, description="Whether to immediately signal changes")
    disable_cleanup: bool = Field(
        False,
        description="Whether to cleanup or convert to draft any existing services not in the provided config dict",
    )
    # StrictBool: lax pydantic would read "yes"/"no" as a draft state, and a typo must not draft a setting.
    draft_settings: Optional[Dict[str, Optional[StrictBool]]] = Field(
        None,
        description=(
            "RAW-editor setting drafts, keyed like `config` (`KEY` or `<service>_KEY`): true stores the value as a draft that is "
            "never applied, false activates it, null deletes a drafted row. Omitted keys keep their state."
        ),
    )

    config_token: Optional[str] = Field(
        None,
        description=(
            "The `token` of `GET /global_settings/config_token`, read before the configuration `config` was built from. "
            "The save is answered 409, nothing written, when the ui/api configuration changed since."
        ),
    )

    @field_validator("method")
    @classmethod
    def _validate_method(cls, v: str) -> str:
        return _validate_bulk_method(v)


class BulkUpdateInstancesRequest(BaseModel):
    instances: List[Dict[str, Any]] = Field(..., description="List of instance dicts to persist")
    method: str = Field(..., description="Source method (e.g. 'autoconf')")
    changed: bool = Field(False, description="Whether to signal instance changes")

    @field_validator("method")
    @classmethod
    def _validate_method(cls, v: str) -> str:
        return _validate_instance_bulk_method(v)

    @field_validator("instances")
    @classmethod
    def _readable_rows(cls, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        # A row without a hostname is skipped; one with a hostname is read with its environment.
        for row in rows:
            if row.get("hostname") is not None and not (isinstance(row["hostname"], str) and isinstance(row.get("env"), dict)):
                raise ValueError("each instance needs a string hostname and an env mapping")
            # SQLite stores a value outside these enums, and then no instance can be read.
            for name in ("type", "status", "method", "tls_mode"):
                if row.get(name) is not None and row[name] not in Instances.__table__.columns[name].type.enums:
                    raise ValueError(f"{name} of an instance must be one of {', '.join(Instances.__table__.columns[name].type.enums)}")
        return rows


class BulkSaveCustomConfigsRequest(BaseModel):
    custom_configs: List[Dict[str, Any]] = Field(..., description="List of custom config dicts")
    method: str = Field(..., description="Source method (e.g. 'autoconf')")
    changed: bool = Field(False, description="Whether to signal custom config changes")
    allow_empty_manual: StrictBool = Field(default=False, description="Allow a complete scan of a marked manual folder to remove its last config")
    disable_cleanup: bool = Field(
        False,
        description="Whether to cleanup or convert to draft any existing configs not in the list",
    )
    services: Optional[List[str]] = Field(
        None,
        description="Replace only the custom configs of these services (the payload may carry a whole-fleet snapshot); omit to replace every config of the method",
    )

    @field_validator("method")
    @classmethod
    def _validate_method(cls, v: str) -> str:
        return _validate_bulk_method(v)


# Plugins (external/pro bulk update)
class UpdateExternalPluginsRequest(BaseModel):
    plugins: list = Field(..., min_length=0)
    plugin_type: str = Field("external", alias="_type", pattern="^(external|pro)$")
    delete_missing: bool = True
    # Ids the caller did not list but that must survive ``delete_missing`` (the scheduler lists only what changed on disk).
    preserve_ids: List[str] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("plugins")
    @classmethod
    def _fit_their_columns(cls, plugins: list) -> list:
        for plugin in plugins:
            if not isinstance(plugin, dict):
                continue
            owner = f"plugin {str(plugin.get('id'))[:64]!r}"
            _check_widths(Plugins, plugin, owner)
            settings, jobs = plugin.get("settings"), plugin.get("jobs")
            for name, setting in settings.items() if isinstance(settings, dict) else ():
                if isinstance(setting, dict):
                    # The manifest's key is the column ``id``, its ``id`` is the column ``name``.
                    _check_widths(Settings, setting | {"id": name, "name": setting.get("id")}, owner)
            for job in jobs if isinstance(jobs, list) else ():
                if isinstance(job, dict):
                    _check_widths(Jobs, job | {"file_name": job.get("file")}, owner)
        return plugins


# Plugins (enable/disable a single plugin)
class PluginEnabledRequest(BaseModel):
    enabled: bool


# Instance status
class InstanceStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(up|down|failover)$")


# Job dispatch
class DispatchJobItem(BaseModel):
    name: str = Field(..., pattern=r"^[\w.-]{1,128}$")
    plugin_id: str = Field(..., pattern=r"^[\w.-]{2,64}$")
    file: str = Field(..., pattern=r"^[\w.-]{1,128}\.py$")
    path: str
    every: str = Field(..., pattern="^(once|minute|hour|day|week)$")
    reload: bool = False
    run_async: bool = Field(False, alias="async")
    # Whether a change from this job requires the NGINX configuration to be rendered again, not
    # just pushed. Declared in the plugin's own plugin.json; see src/common/core/AGENTS.md.
    regenerate: bool = False
    # Scheduler settings the worker reads (`job_env.FORWARDED_JOB_ENV`). The router keeps the listed names with a yes/no value and
    # drops the rest; the bound only stops a caller from sending a large mapping to be dropped.
    env: Optional[Dict[str, Any]] = Field(None, max_length=16)

    model_config = ConfigDict(populate_by_name=True)


class DispatchJobsRequest(BaseModel):
    jobs: List[DispatchJobItem] = Field(..., min_length=1, max_length=100)
