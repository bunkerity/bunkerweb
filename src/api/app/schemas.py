from ipaddress import ip_address
from pydantic import BaseModel, Field, field_validator, RootModel, BeforeValidator
from typing import Optional, List, Dict, Union, Literal, Annotated
from re import compile as re_compile

# Shared helpers for Configs
# \Z, not $: Python's $ also matches before a trailing newline, so "name\n" passed and
# became a filename that breaks the line-based directory listing used when pushing configs.
NAME_RX = re_compile(r"^[\w_-]{1,255}\Z")


def normalize_config_type(t: str) -> str:
    return t.strip().replace("-", "_").lower()


def validate_config_name(name: str) -> Optional[str]:
    if not name or not NAME_RX.match(name):
        return "Invalid name: must match ^[\\w_-]{1,255}\\Z (letters, digits, underscore and hyphen only)"
    return None


# Accepted config types - Literal includes both underscore and hyphen variants for OpenAPI docs
# Normalized form uses underscores internally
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

# Set of normalized config types for validation
CONFIG_TYPES = {
    # HTTP-level
    "http",
    "server_http",
    "default_server_http",
    # ModSecurity
    "modsec_crs",
    "modsec",
    # Stream
    "stream",
    "server_stream",
    # CRS plugins
    "crs_plugins_before",
    "crs_plugins_after",
}


def _normalize_and_validate_config_type(v: str) -> str:
    """Normalize and validate config type, raising ValueError if invalid."""
    if not isinstance(v, str):
        raise ValueError("type must be a string")
    normalized = normalize_config_type(v)
    if normalized not in CONFIG_TYPES:
        raise ValueError(f"Invalid type: must be one of {', '.join(sorted(CONFIG_TYPES))}")
    return normalized


# Annotated type that normalizes input and validates against CONFIG_TYPES
ConfigType = Annotated[ConfigTypeLiteral, BeforeValidator(_normalize_and_validate_config_type)]


class BanRequest(BaseModel):
    ip: str
    exp: int = Field(86400, description="Expiration in seconds (0 means permanent)")
    reason: str = Field("api", description="Reason for ban")
    service: Optional[str] = Field(None, description="Service name if service-specific ban")

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v):
        v = v.strip()
        ip_address(v)  # Raises ValueError for invalid IPs
        return v

    @field_validator("exp")
    @classmethod
    def validate_exp(cls, v):
        if v < 0:
            raise ValueError("exp must be non-negative")
        return v


class UnbanRequest(BaseModel):
    ip: str
    service: Optional[str] = Field(None, description="Service name if service-specific unban")
    kind: Literal["ban", "crowdsec_lease"] = Field("ban", description="Row kind being unbanned: an explicit ban or a CrowdSec lease")
    remove_crowdsec_decisions: bool = Field(False, description="CrowdSec lease only: also delete the CrowdSec decisions behind the ban")
    confirmed: bool = Field(False, description="CrowdSec lease only: the caller reviewed the decisions that will be deleted")
    decision_keys: Optional[List[str]] = Field(None, description="CrowdSec lease only: keys of the reviewed decisions, as returned by the preview")

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v):
        v = v.strip()
        ip_address(v)  # Raises ValueError for invalid IPs
        return v


# Instances
class InstanceCreateRequest(BaseModel):
    hostname: str
    name: Optional[str] = Field(None, max_length=256, description="Friendly name for the instance")
    port: Optional[int] = Field(None, description="API HTTP port; defaults from settings if omitted")
    listen_https: Optional[bool] = Field(None, description="If true, instance API listens over HTTPS")
    https_port: Optional[int] = Field(None, description="API HTTPS port; defaults from settings if omitted")
    server_name: Optional[str] = Field(None, max_length=256, description="API server_name/Host header; defaults if omitted")
    method: Optional[str] = Field("ui", description='Source method tag (defaults to "ui")')

    @field_validator("hostname")
    @classmethod
    def validate_hostname(cls, value: str) -> str:
        if "@" in value:
            raise ValueError("hostname must not contain '@'")
        return value


class InstancesDeleteRequest(BaseModel):
    instances: List[str]


class InstanceUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, max_length=256, description="Friendly name for the instance")
    port: Optional[int] = Field(None, description="API HTTP port")
    listen_https: Optional[bool] = Field(None, description="If true, instance API listens over HTTPS")
    https_port: Optional[int] = Field(None, description="API HTTPS port")
    server_name: Optional[str] = Field(None, max_length=256, description="API server_name/Host header")
    method: Optional[str] = Field(None, description="Source method tag")


# Services
class ServiceCreateRequest(BaseModel):
    server_name: str = Field(..., description="Service server_name (first token used as ID)")
    is_draft: bool = Field(False, description="Create as draft service")
    variables: Optional[Dict[str, str]] = Field(None, description="Unprefixed settings for the service")


class ServiceUpdateRequest(BaseModel):
    server_name: Optional[str] = Field(None, description="Rename the service (first token used as ID)")
    is_draft: Optional[bool] = Field(None, description="Set draft flag")
    variables: Optional[Dict[str, str]] = Field(None, description="Unprefixed settings to upsert for the service")


# Configs
class ConfigCreateRequest(BaseModel):
    service: Optional[str] = Field(None, description='Service id; use "global" or leave empty for global')
    type: ConfigType = Field(..., description="Config type")
    name: str = Field(..., description=r"Config name (^[\w_-]{1,255}\Z)")
    data: str = Field(..., description="Config content as UTF-8 string")
    is_draft: bool = Field(False, description="Mark custom config as draft")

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
