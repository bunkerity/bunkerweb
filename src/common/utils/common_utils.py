from contextlib import suppress
from copy import copy
import fcntl
from gzip import GzipFile
from hashlib import new as new_hash
from ipaddress import ip_address
from inspect import signature
from io import BytesIO
import os
from itertools import starmap
from json import loads as json_loads
from os import getenv, sched_getaffinity, sep, access, R_OK, cpu_count
from os.path import join as path_join, normpath
from packaging.version import InvalidVersion, Version
from pathlib import Path
from platform import machine
from re import compile as re_compile
from stat import S_ISDIR, S_ISREG
import tarfile
from tarfile import open as tar_open
from threading import Lock
from time import monotonic, sleep
from typing import Dict, List, Optional, Tuple, Union, Any, Iterator, Set
from urllib.parse import unquote, urlsplit
from math import ceil, isfinite
import logging

PLUGIN_TAR_COMPRESS_LEVEL: int = 3

# Stored in ``bw_plugins.checksum`` (with ``data`` NULL) of a plugin whose removal was decided and postponed because a template it
# ships is still named by a USE_TEMPLATE. NULL checksums come from other paths (a pro licence loss, a plugin registered without an
# archive), and every real checksum is a hex digest: this text is the one value only the postponing path writes.
PLUGIN_REMOVAL_PENDING_CHECKSUM: str = "removal-pending"


def is_reserved_plugin_checksum(checksum: Any) -> bool:
    """Whether a caller-supplied ``checksum`` is the reserved removal marker, however it is cased or padded (only the postponing path may write it)."""
    return isinstance(checksum, str) and checksum.strip().casefold() == PLUGIN_REMOVAL_PENDING_CHECKSUM


# Underscores are accepted because Docker/internal DNS commonly uses them in container names.
_HOSTNAME_LABEL_RX = re_compile(r"^(?!-)[A-Za-z0-9_-]{1,63}(?<!-)$")
_DURATION_RX = re_compile(r"^([0-9]+(?:\.[0-9]+)?)(ms|[smhdwMy])?$")
_DURATION_UNITS_MS = {"ms": 1, "s": 1000, "m": 60000, "h": 3600000, "d": 86400000, "w": 604800000, "M": 2592000000, "y": 31536000000}

# Plugins feature-detect the job-cache restriction with `try: from common_utils import SENSITIVE_JOB_CACHE_SUPPORTED`.
# Published only while both the API and the UI enforce it.
SENSITIVE_JOB_CACHE_SUPPORTED: bool = True
_SENSITIVE_LETSENCRYPT_JOB_CACHE_RX = re_compile(r"(?!public_suffix_list\.dat\Z)(?s:.*)")
# Entries that hold keys or credentials under names that cannot be renamed (readers and restore paths depend on them),
# keyed by (plugin id, job name). Core plugins, plus PRO plugins whose released versions predate the `.secret` naming.
# Plugin-scoped on purpose: `key.pem` is public material for other plugins.
_SENSITIVE_CORE_JOB_CACHE_RX = {
    ("customcert", "custom-cert"): re_compile(r"key\.pem|default-server-key\.pem"),
    ("selfsigned", "self-signed"): re_compile(r"key\.pem"),
    ("certificates", "deploy-certificates"): re_compile(r"key\.pem"),
    # Retired jobs, kept while an upgraded install may still hold their rows (`push-configs` purges them on its next run).
    ("misc", "default-server-cert"): re_compile(r"default-server-cert\.key"),
    ("jobs", "api-server-cert"): re_compile(r"api-server-cert\.key"),
    # Everything certbot-new stores but the public suffix list: the DNS credentials file, the provider sidecar files
    # (their names come from the provider, so they cannot be listed) and the archive of the whole certbot state.
    # certbot-new.py caches all of it under the job name `certbot-renew` (its Job is built from `__file__.replace("new",
    # "renew")`), so both names share one pattern and cannot drift apart.
    ("letsencrypt", "certbot-new"): _SENSITIVE_LETSENCRYPT_JOB_CACHE_RX,
    ("letsencrypt", "certbot-renew"): _SENSITIVE_LETSENCRYPT_JOB_CACHE_RX,
    # PRO acme: both jobs cache /var/cache/bunkerweb/acme/etc (account keys, private keys, DNS credentials) under the job
    # name `acme-renew` (acme-new.py builds its Job from `__file__.replace("new", "renew")`); `acme-new` covers drift.
    ("acme", "acme-renew"): re_compile(r"folder:/var/cache/bunkerweb/acme/etc\.tgz"),
    ("acme", "acme-new"): re_compile(r"folder:/var/cache/bunkerweb/acme/etc\.tgz"),
    # PRO prometheus_exporter: certificate chain plus private key of the exporter's TLS endpoint.
    ("prometheus_exporter", "prometheus-exporter-cert"): re_compile(r"pair\.pem"),
    ("crowdsec", "crowdsec-conf"): re_compile(r"crowdsec\.conf|client\.key"),
    # Archive of config, custom configs and the whole job cache (every key above included). Every name of the job, not only
    # today's `folder:/var/tmp/bunkerweb/failover.tgz`, so a changed FAILOVER_PATH cannot reopen it.
    ("jobs", "failover-backup"): re_compile(r"(?s:.*)"),
    # Upstream mTLS client keys (HTTP and gRPC), stored under the bare name (the service is a separate column). The CA,
    # certificate and CRL are public.
    ("reverseproxy", "trusted-cert"): re_compile(r"client-key\.pem|grpc-client\.key"),
}


def is_sensitive_job_cache_file(file_name: str, plugin_id: str = "", job_name: str = "") -> bool:
    """Tell whether a stored job-cache name holds secret material that only administrators may read.

    ``file_name`` is the stored name, already normalised by the caller (never a raw URL token). The convention is the
    final slash-separated component, minus at most one trailing ``.tgz``, being exactly ``secret`` or ending with
    ``.secret``; it is case-sensitive. The core mapping applies when ``plugin_id`` and ``job_name`` identify one of its
    entries. Its keys are compared case-insensitively because a database collation may match them that way.
    """
    if not isinstance(file_name, str):
        return False
    base = file_name.rsplit("/", 1)[-1].removesuffix(".tgz")
    if base == "secret" or base.endswith(".secret"):
        return True
    pattern = _SENSITIVE_CORE_JOB_CACHE_RX.get((plugin_id.lower(), job_name.lower()))
    return bool(pattern and pattern.fullmatch(file_name.lower()))


def has_embedded_newline(value: str, setting_type: Optional[str]) -> bool:
    """Tell whether a setting value carries a newline that would split it into several settings.

    variables.env is line-oriented ("KEY=VALUE\\n" per setting), so a value with its own newline
    defines a second setting when the file is read back. Settings of type "file" hold PEM data and
    are exempt, and trailing newlines stay valid because a Kubernetes ConfigMap block scalar always
    leaves one.
    """
    if setting_type == "file":
        return False
    stripped = value.rstrip("\r\n")
    return "\n" in stripped or "\r" in stripped


def parse_duration(value: Any, default_unit: str = "s") -> Union[int, float]:
    """Return a duration expressed in ``default_unit``.

    A bare number is already in ``default_unit``. Examples: ``parse_duration("2m") == 120`` and ``parse_duration("1500ms") == 1.5``.
    Mirrors ``bunkerweb/duration.lua``, which only accepts whole numbers.
    """
    if default_unit not in _DURATION_UNITS_MS:
        raise ValueError(f"Unknown duration unit: {default_unit}")
    match = _DURATION_RX.fullmatch(str(value).strip())
    if not match:
        raise ValueError(f"Invalid duration: {value}")
    result = float(match.group(1)) * _DURATION_UNITS_MS[match.group(2) or default_unit] / _DURATION_UNITS_MS[default_unit]
    if not isfinite(result):
        raise ValueError(f"Duration out of range: {value}")
    return int(result) if result.is_integer() else result


def parse_duration_int(value: Any, default_unit: str = "s") -> int:
    """Return a duration as a whole count of ``default_unit``, floored like the Lua parser.

    0 means permanent or disabled to the callers, so a non-zero duration below the unit gives 1.
    """
    result = parse_duration(value, default_unit)
    return max(1, int(result)) if result > 0 else 0


def has_url_userinfo(value: Any) -> bool:
    """Return whether a hostname or URL contains a userinfo delimiter."""
    return isinstance(value, str) and "@" in value


def normalize_host(host: Any) -> str:
    """Return a canonical IP literal or IDNA DNS hostname."""
    if not isinstance(host, str) or not host or has_url_userinfo(host):
        raise ValueError("Invalid hostname")
    with suppress(ValueError):
        return str(ip_address(host))

    trailing_dot = host.endswith(".")
    try:
        hostname = host.removesuffix(".").encode("idna").decode("ascii").lower()
    except UnicodeError as e:
        raise ValueError("Invalid hostname") from e
    if not hostname or len(hostname) > 253 or not all(_HOSTNAME_LABEL_RX.fullmatch(label) for label in hostname.split(".")):
        raise ValueError("Invalid hostname")
    return f"{hostname}{'.' if trailing_dot else ''}"


def is_valid_host(host: Any) -> bool:
    """Validate a parsed IPv4/IPv6 literal or DNS-style hostname without scheme or port."""
    with suppress(ValueError):
        normalize_host(host)
        return True
    return False


def parse_host(value: Any) -> tuple[str, str, Optional[int]]:
    """Parse a hostname or HTTP(S) URL into scheme, canonical host and port."""
    if not isinstance(value, str) or not value or has_url_userinfo(value):
        raise ValueError("Invalid hostname")

    with suppress(ValueError):
        return "", normalize_host(value), None

    has_scheme = "://" in value
    try:
        parsed = urlsplit(value if has_scheme else f"//{value}")
        port = parsed.port
    except ValueError as e:
        raise ValueError(f"Invalid hostname: {e}") from e
    if has_scheme and parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("Invalid hostname: only HTTP(S) URLs are supported")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("Invalid hostname: paths, queries and fragments are not allowed")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid hostname: port must be between 1 and 65535")
    return parsed.scheme.lower(), normalize_host(parsed.hostname), port


def getenv_bool(name: str, default: str = "no") -> bool:
    return getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def handle_docker_secrets() -> Dict[str, str]:
    """Handle Docker secrets by reading from the /run/secrets directory when it exists."""
    secrets = {}

    # Docker/Swarm secrets are mounted at /run/secrets regardless of the base distro.
    secrets_dir = Path("/run/secrets")
    if secrets_dir.is_dir():
        for secret_file in secrets_dir.glob("*"):
            if secret_file.is_file():
                try:
                    secret_name = secret_file.name.upper()
                    secret_value = secret_file.read_text(encoding="utf-8").strip()
                    secrets[secret_name] = secret_value
                except Exception as e:
                    print(f"Warning: Failed to read Docker secret {secret_file.name}: {e}")

    return secrets


def dict_to_frozenset(d):
    if isinstance(d, list):
        return tuple(sorted(d))
    elif isinstance(d, dict):
        return frozenset((k, dict_to_frozenset(v)) for k, v in d.items())
    return d


# Canonical truthy/falsy tokens for "check" type settings. Inputs are trimmed and
# lowercased before lookup. Callers apply this ONLY to type=="check" settings so the
# stored and consumed value is always the canonical "yes"/"no" the rest of the stack
# (Lua `== "yes"`, Jinja conditionals, jobs) already expects.
_CHECK_TRUE_TOKENS = frozenset(("yes", "y", "true", "t", "on", "1", "enable", "enabled"))
_CHECK_FALSE_TOKENS = frozenset(("no", "n", "false", "f", "off", "0", "disable", "disabled"))


def normalize_check_value(value: Any) -> Any:
    """Canonicalize a truthy/falsy string to "yes"/"no" for check-type settings.

    Matching is case-insensitive and ignores surrounding whitespace. Known tokens map
    to "yes"/"no"; any other value (including non-strings) is returned unchanged so the
    setting's ^(yes|no)$ regex still rejects it. Idempotent on canonical input.
    """
    if not isinstance(value, str):
        return value
    token = value.strip().lower()
    if token in _CHECK_TRUE_TOKENS:
        return "yes"
    if token in _CHECK_FALSE_TOKENS:
        return "no"
    return value


def normalize_list_value(value: Any, separator: str = " ") -> Any:
    """Canonicalize a multivalue/multiselect string for storage.

    Split on ``separator``, strip each item, drop empty items, and rejoin with a single
    ``separator``. Non-strings (and an empty separator) are returned unchanged. This only
    cleans the stored form — it mirrors what list consumers already compute (the schema
    regexes already tolerate surrounding spaces, and consumers strip per item), so it
    changes no acceptance decision (e.g. " 10.0.0.1  10.0.0.2 " -> "10.0.0.1 10.0.0.2").
    Idempotent on canonical input.
    """
    if not isinstance(value, str) or not separator:
        return value
    items = [item.strip() for item in value.split(separator)]
    return separator.join(item for item in items if item)


def split_templates(value: Any, separator: str = " ") -> List[str]:
    """Ordered template ids behind a ``USE_TEMPLATE`` value.

    ``USE_TEMPLATE`` is a ``multivalue`` setting whose ORDER IS THE PRECEDENCE: layers apply
    left to right and a later one overrides an earlier one (see ``merge_template_settings``).
    Empty/``None``/non-string give ``[]``; repeats are kept (the merge is idempotent under
    repetition, so de-duplicating would only hide what the user actually stored).

    Deliberately agrees with ``normalize_list_value`` on the same input -- the stored form and
    the split must never disagree, or a value could round-trip into a different layer list than
    the one that was validated.
    """
    if not isinstance(value, str) or not separator:
        return []
    return [item for item in (raw.strip() for raw in value.split(separator)) if item]


def merge_template_settings(templates: Dict[str, Dict[Any, Any]], template_ids: List[str]) -> Dict[Any, Any]:
    """Fold several templates' settings into one overlay, LAST-WINS.

    ``templates`` maps a template id to its settings; the key shape is the caller's (the DB
    layer uses ``(setting_id, suffix)``, ``get_template_settings`` uses the suffixed string
    form) and is never inspected here. Unknown ids are skipped, not fatal: a typo must cost
    one layer, never a boot (``gen/Configurator.py`` reports them separately).

    A left fold, hence associative -- which is what lets ``config_read``, ``config_save`` and
    ``Configurator`` each resolve the same list their own way without disagreeing. Returns a
    new dict and never mutates ``templates``: the per-service merge runs inside a
    ThreadPoolExecutor (``config_save._sc_process_service``), where mutating the shared map
    would corrupt every other service in the same save.
    """
    merged: Dict[Any, Any] = {}
    for template_id in template_ids:
        merged.update(templates.get(template_id) or {})
    return merged


# Setting types where leading/trailing whitespace can be semantically meaningful and
# therefore MUST NOT be trimmed at ingestion: free-form/regex text, file bodies, and
# secrets. Every other scalar type (number, select, check, size, duration, lists) is
# safe to trim — check/size/duration/list helpers already strip internally, so the
# net-new effect is on number/select (and any future scalar type).
NO_TRIM_TYPES = frozenset(("password", "file", "text"))


def trim_scalar_value(setting_type: Any, value: Any) -> Any:
    """Strip surrounding whitespace from a scalar setting value before type canonicalization.

    No-op for non-strings, for the NO_TRIM_TYPES exclusion set, and for an unknown/empty type
    (so a value whose schema wasn't resolved is never wrongly trimmed). Idempotent:
    ``trim(trim(v)) == trim(v)``.
    """
    if isinstance(value, str) and setting_type and setting_type not in NO_TRIM_TYPES:
        return value.strip()
    return value


def normalize_select_value(value: Any, options, *, multi: bool = False, separator: str = " ", case_insensitive: bool = False) -> Any:
    """Casefold-map a select/multiselect value to its declared option casing (A3, opt-in).

    No-op unless ``case_insensitive`` is set and ``value`` is a string and ``options`` is
    non-empty. ``options`` is the flat list of canonical option strings (the stored values).
    A token matching an option case-insensitively is rewritten to that option's casing; a
    token with no match is returned unchanged so the schema regex still rejects it. For
    ``multi`` the value is split on ``separator`` (empty separator -> returned unchanged,
    can't tokenize), each item mapped, then rejoined. Expects ``multi`` input already cleaned
    by ``normalize_list_value`` (trimmed items). Idempotent on canonical input.
    """
    if not case_insensitive or not isinstance(value, str) or not options:
        return value
    canon = {}
    for opt in options:
        key = str(opt).casefold()
        if key not in canon:  # first declaration wins on a casefold collision
            canon[key] = opt
    if not multi:
        return canon.get(value.casefold(), value)
    if not separator:
        return value
    return separator.join(canon.get(item.casefold(), item) for item in value.split(separator))


def get_version() -> str:
    return Path(sep, "usr", "share", "bunkerweb", "VERSION").read_text(encoding="utf-8").strip()


def get_integration() -> str:
    try:
        integration_path = Path(sep, "usr", "share", "bunkerweb", "INTEGRATION")
        os_release_path = Path(sep, "etc", "os-release")
        if getenv("KUBERNETES_MODE", "no").lower() == "yes":
            return "Kubernetes"
        elif getenv("SWARM_MODE", "no").lower() == "yes":
            return "Swarm"
        elif getenv("AUTOCONF_MODE", "no").lower() == "yes":
            return "Autoconf"
        elif integration_path.is_file():
            return integration_path.read_text(encoding="utf-8").strip().title()
        elif Path(sep, ".dockerenv").is_file() or (os_release_path.is_file() and "Alpine" in os_release_path.read_text(encoding="utf-8")):
            # /.dockerenv exists in every Docker container regardless of base distro (Alpine match
            # kept for backward compatibility); os-release no longer says "Alpine" on the Debian images.
            return "Docker"

        return "Linux"
    except:
        return "Unknown"


def get_os_info() -> Dict[str, str]:
    os_data = {
        "name": "Linux",
        "version": "Unknown",
        "version_id": "Unknown",
        "version_codename": "Unknown",
        "id": "Unknown",
        "arch": machine(),
    }

    os_release = Path("/etc/os-release")
    if os_release.exists():
        for line in os_release.read_text().splitlines():
            if "=" not in line or line.split("=")[0].strip().lower() not in os_data:
                continue
            os_data[line.split("=")[0].lower()] = line.split("=")[1].strip('"')

    return os_data


def _cgroup_cpu_limit() -> Optional[int]:
    with suppress(Exception):
        cpu_max = Path("/sys/fs/cgroup/cpu.max").read_text().strip()
        quota, period = cpu_max.split()
        if quota != "max":
            quota_value = int(quota)
            period_value = int(period)
            if quota_value > 0 and period_value > 0:
                return max(1, ceil(quota_value / period_value))

    with suppress(Exception):
        quota_value = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us").read_text().strip())
        period_value = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us").read_text().strip())
        if quota_value > 0 and period_value > 0:
            return max(1, ceil(quota_value / period_value))

    return None


def effective_cpu_count() -> int:
    candidates = [cpu_count() or 1]

    with suppress(Exception):
        candidates.append(len(sched_getaffinity(0)))

    cgroup_limit = _cgroup_cpu_limit()
    if cgroup_limit:
        candidates.append(cgroup_limit)

    return max(1, min(candidates))


def file_hash(file: Union[str, Path], *, algorithm: str = "sha512") -> str:
    _hash = new_hash(algorithm)
    if not isinstance(file, Path):
        file = Path(file)

    with file.open("rb") as f:
        while True:
            data = f.read(1024)
            if not data:
                break
            _hash.update(data)
    return _hash.hexdigest()


def bytes_hash(bio: Union[str, bytes, BytesIO], *, algorithm: str = "sha512") -> str:
    if isinstance(bio, str):
        bio = BytesIO(bio.encode("utf-8"))
    elif isinstance(bio, bytes):
        bio = BytesIO(bio)

    assert isinstance(bio, BytesIO)

    _hash = new_hash(algorithm)
    while True:
        data = bio.read(1024)
        if not data:
            break
        _hash.update(data)
    bio.seek(0, 0)
    return _hash.hexdigest()


# -----------------------
# Safe tar helper utilities
# -----------------------

_EXCLUDED_DIR_NAMES = {
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "node_modules",
}

_EXCLUDED_FILE_SUFFIXES = {".pyc", ".pyo"}
_EXCLUDED_FILE_NAMES = {".DS_Store"}


def plugin_tar_exclude(path: Union[str, Path]) -> bool:
    """Return True if a path should be excluded from plugin tar archives.

    Excludes cache/hidden directories, compiled files, platform junk, and unreadable files.
    """
    p = Path(path)
    try:
        if any(part in _EXCLUDED_DIR_NAMES for part in p.parts):
            return True
        if p.suffix in _EXCLUDED_FILE_SUFFIXES:
            return True
        if p.name in _EXCLUDED_FILE_NAMES:
            return True
        if p.is_file() and not access(p.as_posix(), R_OK):
            return True
    except Exception:
        # Be conservative if checks fail
        return True
    return False


def plugin_tar_filter(tarinfo):
    """Tar filter for plugin archives to drop unwanted entries."""
    try:
        name = getattr(tarinfo, "name", "")
        p = Path(name)
        if any(part in _EXCLUDED_DIR_NAMES for part in p.parts):
            return None
        if p.suffix in _EXCLUDED_FILE_SUFFIXES:
            return None
        if p.name in _EXCLUDED_FILE_NAMES:
            return None
        tarinfo.mtime = 0
        # Group/other write never counts: safe_tar_extractall() drops it on restore (and leaves directory modes to
        # the umask), so a tree written under a group-writable umask would otherwise hash differently once restored.
        tarinfo.mode &= ~0o022
        # Restore ignores directory modes, so they must not affect the checksum.
        if tarinfo.isdir():
            tarinfo.mode = 0o755
        tarinfo.uid = 0
        tarinfo.gid = 0
        tarinfo.uname = "root"
        tarinfo.gname = "root"
        return tarinfo
    except Exception:
        return None


def add_dir_to_tar_safely(tar: Any, dir_path: Union[str, Path], arc_root: Optional[str] = None):
    """Recursively add a directory to an open TarFile, safely.

    - Skips excluded/unreadable files and directories via plugin_tar_exclude
    - Applies plugin_tar_filter on files/dirs

    Args:
        tar: an open TarFile in write mode
        dir_path: root directory to add
        arc_root: name of the directory inside the archive (defaults to basename)
    """
    d = Path(dir_path)
    if not d.exists():
        return
    if arc_root is None:
        arc_root = d.name

    # Ensure the root directory entry exists (non-recursive)
    with suppress(Exception):
        if not plugin_tar_exclude(d):
            tar.add(d.as_posix(), arcname=arc_root, recursive=False, filter=plugin_tar_filter)

    for p in sorted(d.rglob("*")):
        if plugin_tar_exclude(p):
            continue
        arcname = f"{arc_root}/{p.relative_to(d).as_posix()}"
        with suppress(Exception):
            if p.is_dir():
                tar.add(p.as_posix(), arcname=arcname, recursive=False, filter=plugin_tar_filter)
            elif p.is_file() and access(p.as_posix(), R_OK):
                tar.add(p.as_posix(), arcname=arcname, recursive=False, filter=plugin_tar_filter)
            # unreadable files are ignored silently


def create_plugin_tar_gz(dir_path: Union[str, Path], arc_root: Optional[str] = None) -> BytesIO:
    """Create a deterministic gzip-compressed tar archive of a plugin directory.

    Uses a fixed gzip mtime of 0 so that the same directory content always
    produces identical bytes (and therefore the same SHA-256 checksum).
    The result is a seeked-to-zero BytesIO ready for hashing or reading.
    """
    d = Path(dir_path)
    if arc_root is None:
        arc_root = d.name

    # 1. Build an uncompressed tar in memory
    with BytesIO() as raw:
        with tar_open(fileobj=raw, mode="w") as tar:
            add_dir_to_tar_safely(tar, d, arc_root=arc_root)
        raw_bytes = raw.getvalue()

    # 2. Compress with a deterministic gzip header (mtime=0)
    result = BytesIO()
    with GzipFile(fileobj=result, mode="wb", compresslevel=PLUGIN_TAR_COMPRESS_LEVEL, mtime=0) as gz:
        gz.write(raw_bytes)
    result.seek(0)
    return result


# Allowlisted, root-level icon files a plugin may ship inside its own archive, in
# resolution-priority order. When one is present it is recorded in Plugins.icon as a
# "@file/<name>" marker and served (never inlined) via GET /plugins/{id}/icon. Fixed names
# + root-only membership means there is no path-traversal surface to serve them.
PLUGIN_ICON_FILES = ("icon.svg", "icon.png", "logo.svg", "logo.png")
_PLUGIN_ICON_CONTENT_TYPES = {".svg": "image/svg+xml", ".png": "image/png"}


def plugin_icon_content_type(name: str) -> str:
    """Content-Type for an allowlisted plugin icon file name (defaults to octet-stream)."""
    return _PLUGIN_ICON_CONTENT_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")


def _root_level_icon_name(member_name: str, allowed: set) -> Optional[str]:
    """Return the allowlisted basename when ``member_name`` is a root-level icon inside a
    plugin archive (at the archive root, or directly under its single top-level dir), else
    None. Deeper paths (e.g. ``<id>/ui/icon.svg``) are intentionally not matched."""
    parts = member_name.strip("/").split("/")
    if 1 <= len(parts) <= 2 and parts[-1] in allowed:
        return parts[-1]
    return None


def detect_plugin_icon(data: Union[bytes, bytearray, BytesIO]) -> Optional[str]:
    """First allowlisted root-level icon file name shipped in a plugin ``tar.gz`` blob, in
    PLUGIN_ICON_FILES priority order (icon.svg > icon.png > logo.svg > logo.png), or None.
    Deterministic; swallows any archive error and returns None (bad/foreign blob -> no icon)."""
    if isinstance(data, (bytes, bytearray)):
        data = BytesIO(bytes(data))
    allowed = set(PLUGIN_ICON_FILES)
    found = set()
    try:
        data.seek(0)
        with tar_open(fileobj=data, mode="r:*") as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                name = _root_level_icon_name(member.name, allowed)
                if name:
                    found.add(name)
    except Exception:
        return None
    for candidate in PLUGIN_ICON_FILES:
        if candidate in found:
            return candidate
    return None


def read_plugin_icon(data: Union[bytes, bytearray, BytesIO], name: str, *, max_bytes: int = 512 * 1024) -> Optional[Tuple[Optional[bytes], bool]]:
    """Extract allowlisted root-level file ``name`` from a plugin ``tar.gz`` blob.

    Returns:
      - ``None`` when ``name`` is not allowlisted or not present in the archive (caller -> 404);
      - ``(None, True)`` when the stored file exceeds ``max_bytes`` (caller -> 413) — at most
        ``max_bytes + 1`` bytes are ever read, so a huge member never loads fully into memory;
      - ``(payload, False)`` with the file bytes otherwise.
    """
    if name not in PLUGIN_ICON_FILES:
        return None
    if isinstance(data, (bytes, bytearray)):
        data = BytesIO(bytes(data))
    allowed = {name}
    try:
        data.seek(0)
        with tar_open(fileobj=data, mode="r:*") as tar:
            for member in tar.getmembers():
                if not member.isfile() or _root_level_icon_name(member.name, allowed) != name:
                    continue
                extracted = tar.extractfile(member)
                if extracted is None:
                    return None
                chunk = extracted.read(max_bytes + 1)
                if len(chunk) > max_bytes:
                    return None, True
                return chunk, False
    except Exception:
        return None
    return None


def read_local_plugin_icon(dir_path: Union[str, Path], name: str, *, max_bytes: int = 512 * 1024) -> Optional[Tuple[Optional[bytes], bool]]:
    """Read allowlisted icon file ``name`` directly from a plugin directory on disk.

    Core plugins ship their icon in-dir (``<core>/<id>/icon.svg``) and carry no data blob, so the
    icon endpoint reads them straight off the filesystem. Same return contract as
    ``read_plugin_icon``: ``None`` (absent / not allowlisted / read error) -> 404,
    ``(None, True)`` (over ``max_bytes``) -> 413, ``(payload, False)`` -> the bytes. ``name`` is
    constrained to the fixed 4-name allowlist (no slashes), so there is no path-traversal surface."""
    if name not in PLUGIN_ICON_FILES:
        return None
    path = Path(dir_path) / name
    try:
        if not path.is_file():
            return None
        if path.stat().st_size > max_bytes:
            return None, True
        return path.read_bytes(), False
    except OSError:
        return None


def detect_local_plugin_icon(dir_path: Union[str, Path]) -> Optional[str]:
    """First allowlisted icon file present as a regular file directly in ``dir_path``, in
    PLUGIN_ICON_FILES priority order (icon.svg > icon.png > logo.svg > logo.png), or None.
    On-disk sibling of ``detect_plugin_icon`` for core plugins, which ship their icon in their
    own directory (``<core>/<id>/icon.svg``) instead of an archive blob."""
    base = Path(dir_path)
    for candidate in PLUGIN_ICON_FILES:
        if (base / candidate).is_file():
            return candidate
    return None


def resolve_plugin_icon(data: Optional[Union[bytes, bytearray, BytesIO]], icon_field: Any, *, dir_path: Optional[Union[str, Path]] = None) -> Optional[str]:
    """Effective ``Plugins.icon`` value for a plugin, applying the resolution order:

      1. an allowlisted icon file shipped in the archive ``data`` blob -> ``@file/<name>``
         (external/ui/pro plugins, whose files live in the tarball);
      2. no ``data`` blob and a ``dir_path`` was given (the core-plugin path: icons ship in-dir,
         auto-detected from the plugin's own directory):
           a. the plugin.json ``icon`` names an allowlisted file that actually exists in
              ``dir_path`` -> ``@file/<field>`` (explicit override, honored only when real);
           b. else the first allowlisted file found in ``dir_path``
              (``detect_local_plugin_icon``) -> ``@file/<detected>``;
           c. else the ``icon`` string verbatim (a ``*.svg`` static-asset name or a boxicon
              class) or None;
      3. no ``data`` blob and NO ``dir_path`` (back-compat for callers without a path): the
         plugin.json ``icon`` names an allowlisted file -> ``@file/<field>``;
      4. any other plugin.json ``icon`` string -> returned verbatim. This also covers a ``data``
         blob that was checked and did NOT contain the icon file its own plugin.json names: the
         string is not promoted to an ``@file/`` marker, because that marker would point at a file
         that isn't actually present (browser -> 404);
      5. None.

    A ``@file/`` marker is never emitted for an allowlisted name whose file is actually absent
    (broken-marker hardening, symmetric between the blob and dir paths). Used by both ingestion
    paths (init_tables core/external/pro seeding and update_external_plugins) so a rebooted
    scheduler cannot overwrite a detected/declared marker with a stale value."""
    has_data = isinstance(data, (bytes, bytearray, BytesIO))
    if has_data:
        name = detect_plugin_icon(data)
        if name:
            return f"@file/{name}"
    field = icon_field if isinstance(icon_field, str) and icon_field else None
    if not has_data and dir_path is not None:
        if field and field in PLUGIN_ICON_FILES and (Path(dir_path) / field).is_file():
            return f"@file/{field}"
        detected = detect_local_plugin_icon(dir_path)
        if detected:
            return f"@file/{detected}"
        return field
    if field:
        if not has_data and field in PLUGIN_ICON_FILES:
            return f"@file/{field}"
        return field
    return None


def _validate_tar_members(members, *, allow_symlinks=False):
    """Pre-validate tar members before extraction (defense-in-depth against CVE-2025-4517).

    Checks archive metadata only — no disk access — so PATH_MAX symlink chain attacks are impossible.
    When allow_symlinks is False, all symlinks/hardlinks are rejected (matching filter="data").
    When allow_symlinks is True, symlinks are permitted but their targets are still validated.
    """
    for member in members:
        # Block absolute paths
        if member.name.startswith("/"):
            raise ValueError(f"Tar member {member.name!r} has absolute path")
        # Block path traversal in member name
        if ".." in Path(member.name).parts:
            raise ValueError(f"Tar member {member.name!r} contains '..'")
        # Block device files and pipes
        if member.isdev() or member.isfifo():
            raise ValueError(f"Tar member {member.name!r} is a device or pipe")
        # Check symlinks/hardlinks
        if member.issym() or member.islnk():
            if not allow_symlinks:
                raise ValueError(f"Tar member {member.name!r} is a symlink/hardlink (not permitted)")
            # Even when symlinks are allowed, validate their targets
            if Path(member.linkname).is_absolute():
                raise ValueError(f"Tar member {member.name!r} links to absolute path {member.linkname!r}")
            # Normalize to collapse valid .. segments, then check if any remain (= escaping)
            # TarFile resolves a symlink target from the member's parent but a hardlink target
            # from the extraction root.
            link_parent = Path(member.name).parent if member.issym() else Path()
            normalized = normpath(path_join(str(link_parent), member.linkname))
            if ".." in Path(normalized).parts:
                raise ValueError(f"Tar member {member.name!r} links outside target directory")


# Expansion budget for every archive the two helpers below extract: plugin downloads and uploads,
# job-cache, Let's Encrypt and backup restores. The official bunkerweb-plugins v1.12 archive
# expands to 1.27 MB in 265 members, so this leaves ~800x/~190x headroom for any real plugin set
# or cache, and still turns a 50 MiB DEFLATE bomb (~50 GiB on disk) into a refusal. Checked from
# the archive metadata before anything is written, which bounds what extraction can write:
# zipfile stops a member at its declared file_size, and a tar member is exactly `size` bytes.
MAX_ARCHIVE_EXTRACTED_BYTES = 1 << 30  # 1 GiB
MAX_ARCHIVE_MEMBERS = 50_000


def _enforce_archive_budget(kind: str, sizes) -> None:
    """Raise ValueError once the running member count or size passes the budget (lazy on `sizes`)."""
    count = total = 0
    for size in sizes:
        count += 1
        total += size
        if count > MAX_ARCHIVE_MEMBERS:
            raise ValueError(f"{kind} archive has more than {MAX_ARCHIVE_MEMBERS} members")
        if total > MAX_ARCHIVE_EXTRACTED_BYTES:
            raise ValueError(f"{kind} archive expands to more than {MAX_ARCHIVE_EXTRACTED_BYTES} bytes")


def _supports_tar_filter(tar) -> bool:
    try:
        return "filter" in signature(tar.extract).parameters
    except (TypeError, ValueError):
        return False


def _is_contained(candidate, destination):
    return os.path.commonpath([candidate, destination]) == destination


def _has_symlinked_parent(parent, path):
    relative = os.path.relpath(parent, path)
    if relative == os.curdir:
        return False
    current = path
    for part in Path(relative).parts:
        current = os.path.join(current, part)
        if os.path.islink(current):
            return True
    return False


def _resolve_path(path):
    """Resolve links component by component, so a link followed by '..' cannot hide an escape."""
    path = os.fspath(path)
    if not os.path.isabs(path):
        path = os.path.join(Path.cwd(), path)
    pending = list(Path(path).parts)
    resolved = []
    link_count = 0
    while pending:
        part = pending.pop(0)
        if part in (os.curdir, os.sep):
            if part == os.sep:
                resolved = [os.sep]
            continue
        if part == os.pardir:
            if len(resolved) > 1:
                resolved.pop()
            continue
        candidate = os.path.join(*resolved, part)
        if os.path.islink(candidate):
            link_count += 1
            if link_count > 40:
                raise OSError("too many symbolic links")
            target = os.readlink(candidate)
            if os.path.isabs(target):
                resolved = [os.sep]
            pending = list(Path(target).parts) + pending
            continue
        resolved.append(part)
    return os.path.join(*resolved) if resolved != [os.sep] else os.sep


def _verify_tar_tree(path, destination, members):
    """Check on disk, once every member is written, that each link still ends inside `destination`."""
    relative = "."
    try:
        for member in members:
            relative = member.name
            entry = os.path.join(path, member.name)
            mode = os.lstat(entry).st_mode
            if os.path.islink(entry):
                target = os.path.join(path, os.path.dirname(member.name), member.linkname)
            elif member.islnk():
                target = os.path.join(path, member.linkname)
            elif S_ISDIR(mode) or S_ISREG(mode):
                continue
            else:
                raise ValueError(f"Tar member {relative!r} is an unexpected entry type")
            if not _is_contained(_resolve_path(target), destination):
                raise ValueError(f"Tar member {relative!r} links outside target directory")
    except (OSError, ValueError) as error:
        if isinstance(error, ValueError) and str(error).startswith("Tar member "):
            raise
        raise ValueError(f"Tar member {relative!r} could not be verified: {error}") from error


def safe_tar_extractall(tar, path, *, links="none", **kwargs):
    """Extract a tar archive with runtime-independent path and link containment checks.

    `links="none"` refuses every symlink and hardlink member; `links="contained"` keeps the ones
    whose target stays inside `path` (the Let's Encrypt `live/` links, a folder cache). Only
    `members` and `numeric_owner` are accepted as extra keywords.

    The members are pre-validated from the archive metadata (CVE-2025-4517: a PATH_MAX symlink
    chain defeats tarfile's own filters), then extracted one at a time. Before each one its parent
    and its link target are resolved on disk, and once all are written the tree is verified again,
    because a later member can turn an earlier link hostile. The first failed check raises
    ValueError and the caller discards the whole extraction. The data filter is used when the
    runtime has it; Python 3.9 on RHEL 9 does not, and relies on these checks alone. A `TypeError`
    from the extraction itself is never answered by extracting again without the filter.
    """
    if links not in ("none", "contained"):
        raise ValueError(f"Unsupported links policy: {links!r}")
    members_to_check = kwargs.pop("members", None)
    numeric_owner = kwargs.pop("numeric_owner", False)
    if kwargs:
        raise TypeError(f"safe_tar_extractall() got an unexpected keyword argument {next(iter(kwargs))!r}")
    if members_to_check is None:
        # Read the member list lazily so a bomb is refused before the rest of a compressed stream
        # is inflated.
        members_to_check = []

        def _collect():
            for member in tar:
                members_to_check.append(member)
                yield member.size if member.isreg() else 0

        _enforce_archive_budget("Tar", _collect())
    else:
        members_to_check = list(members_to_check)
        _enforce_archive_budget("Tar", (member.size if member.isreg() else 0 for member in members_to_check))
    _validate_tar_members(members_to_check, allow_symlinks=(links != "none"))

    destination = os.path.realpath(path)
    native_filter = getattr(tarfile, "data_filter", None) if _supports_tar_filter(tar) else None
    extract_kwargs = {}
    if "numeric_owner" in signature(tar.extract).parameters:
        extract_kwargs["numeric_owner"] = numeric_owner
    if native_filter is not None:
        extract_kwargs["filter"] = native_filter

    directories = []
    for member in members_to_check:
        try:
            member_path = os.path.join(path, member.name)
            member_parent = os.path.join(path, os.path.dirname(member.name))
            if not _is_contained(os.path.realpath(member_parent), destination):
                raise ValueError(f"Tar member {member.name!r} parent escapes target directory")
            if _has_symlinked_parent(member_parent, path):
                raise ValueError(f"Tar member {member.name!r} writes through a symlinked parent")
            if os.path.islink(member_path):
                raise ValueError(f"Tar member {member.name!r} replaces an existing symlink")
            if member.issym():
                link_target = os.path.join(path, os.path.dirname(member.name), member.linkname)
            elif member.islnk():
                link_target = os.path.join(path, member.linkname)
            else:
                link_target = None
            if link_target is not None and not _is_contained(os.path.realpath(link_target), destination):
                raise ValueError(f"Tar member {member.name!r} links outside target directory")
            extract_member = member
            if member.isdir():
                # Writable while the tree is filled; the archive's own mode is applied below.
                extract_member = copy(member)
                extract_member.mode = 0o700
                directories.append((member, member_path))
            tar.extract(extract_member, path, **extract_kwargs)
        except (OSError, ValueError, tarfile.TarError, KeyError) as error:
            if isinstance(error, ValueError) and str(error).startswith("Tar member "):
                raise
            raise ValueError(f"Tar member {member.name!r} could not be extracted: {error}") from error

    _verify_tar_tree(path, destination, members_to_check)
    for member, member_path in sorted(directories, key=lambda item: item[0].name, reverse=True):
        try:
            if not S_ISDIR(os.lstat(member_path).st_mode):
                continue
            # Keep the archive's directory mode (0o700 on the certbot key directories) minus
            # setuid/setgid/sticky and group/other write: the data filter drops directory modes
            # and the runtimes without it would apply the raw mode.
            directory_mode = member.mode & 0o755 if member.mode is not None else None
            if native_filter is not None:
                attributes = native_filter(member, path)
                if attributes is None:
                    continue
                if attributes.mode is None and directory_mode is not None:
                    attributes = attributes.replace(mode=directory_mode, deep=False)
            else:
                attributes = copy(member)
                attributes.mode = directory_mode
            tar.chown(attributes, member_path, numeric_owner)
            tar.utime(attributes, member_path)
            tar.chmod(attributes, member_path)
        except FileNotFoundError:
            continue
        except (OSError, ValueError, tarfile.TarError, KeyError) as error:
            if isinstance(error, ValueError) and str(error).startswith("Tar member "):
                raise
            raise ValueError(f"Tar member {member.name!r} could not be finalized: {error}") from error


def safe_zip_extractall(zf, path, *, capped=True):
    """Extract a zip archive safely, rejecting members with absolute paths or path traversal, and
    archives past the expansion budget unless `capped=False` (a local SQLite backup restore, which
    has already cleared the database and must not be refused for being large)."""
    if capped:
        _enforce_archive_budget("Zip", (info.file_size for info in zf.infolist()))
    dest = Path(path).resolve()
    for member in zf.namelist():
        member_path = (dest / member).resolve()
        # Path.is_relative_to() was added in Python 3.9; fall back to relative_to()
        # for older interpreters so this helper still raises on traversal attempts.
        try:
            contained = member_path.is_relative_to(dest)
        except AttributeError:
            try:
                member_path.relative_to(dest)
                contained = True
            except ValueError:
                contained = False
        if not contained:
            raise ValueError(f"Zip member {member!r} would escape target directory")
    zf.extractall(path)


class DatabaseLockBusy(Exception):
    """Raised by acquire_db_lock() when another process still holds the lock after the timeout."""


def acquire_db_lock(path: Path, timeout: float = 30.0, on_wait=None) -> int:
    """Take an exclusive `fcntl.flock` on `path` and return the descriptor to hand to release_db_lock().

    The kernel is the lock: it drops it when its holder dies, so a file left by a dead process
    blocks nobody, and a live holder is never displaced. The file is never truncated nor
    unlinked, and holds the pid of the last holder for the busy message. It must sit on one local
    filesystem shared by every caller (the scheduler, its jobs and bwcli on the same host or
    container); flock is not a lock across NFS or hosts.

    Retries once a second until `timeout` seconds (monotonic) have passed, calling `on_wait()`
    before each wait, then raises DatabaseLockBusy and leaves the holder alone.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except PermissionError:
        # Created by another user (bwcli as root, the job as nginx): flock needs no write access.
        fd = os.open(path, os.O_RDONLY)
    try:
        deadline = monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if monotonic() >= deadline:
                    holder = ""
                    with suppress(OSError):
                        holder = path.read_text().strip()
                    raise DatabaseLockBusy(f"database is locked by pid {holder}, try again later" if holder else "database is locked, try again later")
                if on_wait is not None:
                    on_wait()
                sleep(1)
    except BaseException:
        os.close(fd)
        raise

    with suppress(OSError):  # informational only; a read-only descriptor cannot write it
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
    return fd


def release_db_lock(fd: int) -> None:
    """Release a descriptor from acquire_db_lock(), exactly once: it unlocks and closes only that
    descriptor, and the file stays. The number is the kernel's to reuse after the close."""
    with suppress(OSError):
        fcntl.flock(fd, fcntl.LOCK_UN)
    with suppress(OSError):
        os.close(fd)


def normalize_bunkerweb_version(version: str) -> str:
    """Normalize BunkerWeb version strings for semantic comparison.

    Converts Debian-style pre-release versions such as ``1.6.9~rc2`` to
    ``1.6.9-rc2`` so they can be parsed by ``packaging.version.Version``.
    """
    return version.strip().lower().removeprefix("v").replace("~", "-")


def is_newer_version_available(current_version: str, latest_version: str) -> bool:
    """Return True when the latest version is newer than the current one.

    Returns False when semantic parsing fails, since a false negative (missing
    an update notification) is safer than a false positive.
    """
    current_normalized = normalize_bunkerweb_version(current_version)
    latest_normalized = normalize_bunkerweb_version(latest_version)

    try:
        return Version(current_normalized) < Version(latest_normalized)
    except InvalidVersion:
        return False


def fetch_bunkerweb_releases(http_get, max_pages: int = 10) -> List[Dict[str, Any]]:
    """Fetch up to ten 100-entry GitHub release pages, stopping on a short page.

    ``http_get`` is ``requests.get``; HTTP and decoding errors propagate to the caller.
    """
    releases: List[Dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        response = http_get(
            f"https://api.github.com/repos/bunkerity/bunkerweb/releases?per_page=100&page={page}", headers={"User-Agent": "BunkerWeb"}, timeout=3
        )
        response.raise_for_status()
        batch = response.json()
        if not isinstance(batch, list):
            raise ValueError("Expected a GitHub release list")
        releases.extend(batch)
        if len(batch) < 100:
            break
    return releases


def pick_latest_line_release(releases: List[Dict[str, Any]], current_version: str) -> Optional[Dict[str, Any]]:
    """Pick the highest version in the installed major.minor line, ignoring drafts.

    Prerelease installs also receive prereleases. A known line with no eligible release
    returns None; an unparsable install (dev/testing) receives the highest stable overall.
    """
    try:
        current = Version(normalize_bunkerweb_version(current_version))
    except InvalidVersion:
        current = None

    best = best_version = None
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        try:
            version = Version(normalize_bunkerweb_version(release["tag_name"]))
        except (InvalidVersion, KeyError, TypeError, AttributeError):
            continue
        if current is not None and (version.major, version.minor) != (current.major, current.minor):
            continue
        if (current is None or not current.is_prerelease) and (release.get("prerelease") or version.is_prerelease):
            continue
        if best_version is None or version > best_version:
            best, best_version = release, version
    return best


_REDIS_CLIENT_LOCK = Lock()
# Single-entry, process-wide memo: (cache_key, client_or_None, negative_window_deadline).
# A configuration change yields a different key and therefore a new client, so there is no
# separate invalidation path. The superseded client is never closed: the Web UI hands the
# very same object to flask-session as app.config["SESSION_REDIS"], and closing it would
# break every live session in the worker. Dropping the reference is enough, the pool is
# garbage collected once nothing uses it.
_REDIS_CLIENT_ENTRY: Optional[Tuple[tuple, Any, float]] = None

# How long a failed connection is remembered before another connect is attempted.
# REDIS_TIMEOUT feeds both socket_timeout and socket_connect_timeout (default 1000 ms), so
# without a negative window every single request against a down Redis pays a full timeout.
REDIS_NEGATIVE_CACHE_SECONDS = 10.0


class _LazyRedisCluster:
    """Stand-in for a RedisCluster that could not be built because no seed node answered.

    RedisCluster() needs a reachable node, so a cluster that is down at boot leaves no client to
    hand out. This one builds the real client on first use, retries after the negative window, and
    until then raises redis' ConnectionError, which is the error callers already treat as an outage.
    ponytail: attribute access only; redis_keys.is_cluster() sees a plain object, fine for the one
    caller that asks for it (session storage), widen if another does.
    """

    def __init__(self, build):
        self._build = build
        self._client = None
        self._retry_at = monotonic() + REDIS_NEGATIVE_CACHE_SECONDS
        self._lock = Lock()

    def __getattr__(self, name):
        client = self._client
        if client is None:
            from redis.exceptions import ConnectionError as RedisConnectionError

            with self._lock:
                client = self._client
                if client is None:
                    if monotonic() < self._retry_at:
                        raise RedisConnectionError("Redis Cluster is unreachable")
                    try:
                        client = self._client = self._build()
                    except Exception as e:
                        self._retry_at = monotonic() + REDIS_NEGATIVE_CACHE_SECONDS
                        raise RedisConnectionError(f"Redis Cluster is unreachable: {e}") from e
        return getattr(client, name)


def shared_redis_pool_size() -> int:
    """Upper bound on connections in the process-wide Redis pool.

    Deliberately NOT derived from REDIS_KEEPALIVE_POOL: that setting sizes the per-NGINX-worker
    keepalive pool of the OpenResty Lua client and means nothing here. It was only safe as a
    Python max_connections while every call owned a private pool.

    Now that one client is shared, the cap has to cover everything in the process that can
    talk to Redis at once: the gunicorn gthread request threads (MAX_THREADS, defaulting to
    MAX_WORKERS * 2, src/ui/utils/gunicorn.conf.py) plus the two 4-worker executors in
    src/ui/app/dependencies.py. redis-py *raises* MaxConnectionsError rather than blocking
    once the pool is exhausted, so this is a hard ceiling, not a target. Connections are
    created lazily, so a generous cap costs nothing while idle.
    """
    try:
        workers = int(getenv("MAX_WORKERS") or max(effective_cpu_count() - 1, 1))
    except ValueError:
        workers = 1
    try:
        threads = int(getenv("MAX_THREADS") or workers * 2)
    except ValueError:
        threads = workers * 2

    # + 8 for CONFIG_TASKS_EXECUTOR and PAGE_TASKS_EXECUTOR, doubled for short overlaps
    # (a thread holding a connection while another is checked out), floored at 32.
    return max(32, (max(threads, 1) + 8) * 2)


def parse_redis_endpoint(value: str, default_port: int = 6379) -> tuple[str, int]:
    """Return a bare host and port for Redis or Sentinel settings."""
    scheme, host, port = parse_host(value)
    if scheme or "%" in host:
        raise ValueError(f"Invalid Redis endpoint: {value}")
    return host, port if port is not None else default_port


def get_redis_client(
    use_redis: bool = False,
    redis_host: Optional[str] = None,
    redis_port: Union[str, int] = "6379",
    redis_db: Union[str, int] = "0",
    redis_timeout: Union[str, float] = "1000.0",
    redis_keepalive_pool: Union[str, int] = "10",
    redis_ssl: bool = False,
    redis_ssl_verify: bool = True,
    redis_ssl_ca: Optional[str] = None,
    redis_username: Optional[str] = None,
    redis_password: Optional[str] = None,
    redis_sentinel_hosts: Union[List[List[str]], List[tuple], str] = [],
    redis_sentinel_username: Optional[str] = None,
    redis_sentinel_password: Optional[str] = None,
    redis_sentinel_master: str = "",
    logger: Optional[logging.Logger] = None,
    redis_cluster_nodes: str = "",
    keep_unreachable: bool = False,
) -> Any:
    """
    Get a Redis client using provided configuration parameters.

    Args:
        use_redis: Whether to use Redis or not
        redis_host: Redis host address
        redis_port: Redis port number
        redis_db: Redis database number
        redis_timeout: Connection timeout in milliseconds
        redis_keepalive_pool: retained for signature compatibility; it sizes the OpenResty Lua
            keepalive pool, not this one. The Python pool is sized by shared_redis_pool_size()
            because a single client is shared process-wide.
        redis_ssl: Whether to use SSL for connection
        redis_ssl_verify: Whether to verify the server certificate when SSL is enabled
        redis_ssl_ca: Path to a PEM CA bundle used when SSL verification is enabled
        redis_username: Redis username for authentication
        redis_password: Redis password for authentication
        redis_sentinel_hosts: List of Redis Sentinel hosts
        redis_sentinel_username: Redis Sentinel username
        redis_sentinel_password: Redis Sentinel password
        redis_sentinel_master: Redis Sentinel master name
        logger: Logger instance for logging errors
        keep_unreachable: return the client even when the first ping fails (it connects lazily, so
            it works once Redis is back). The failure is still logged and still arms the negative
            window, so every other caller keeps getting ``None``. A cluster client cannot be built
            without a reachable node, so that topology returns a lazy stand-in that builds it once
            a node answers.

    Returns:
        Redis client instance or None if connection fails
    """
    global _REDIS_CLIENT_ENTRY

    if not use_redis:
        return None

    from redis_keys import cluster_config_error, parse_nodes

    config_error = cluster_config_error(redis_cluster_nodes, redis_sentinel_hosts, redis_db)
    if config_error:
        if logger:
            logger.error(config_error)
        return None
    cluster_nodes = parse_nodes(redis_cluster_nodes)

    try:
        from redis import StrictRedis, Sentinel
    except ImportError:
        if logger:
            logger.error("Redis package is not installed")
        return None

    if not redis_host and not redis_sentinel_hosts and not cluster_nodes:
        if logger:
            logger.error("Neither redis_host nor redis_sentinel_hosts is provided")
        return None

    # Convert string parameters to appropriate types
    try:
        if isinstance(redis_port, str):
            redis_port = int(redis_port)

        if isinstance(redis_db, str):
            redis_db = int(redis_db)

        if isinstance(redis_timeout, str):
            redis_timeout = float(parse_duration(redis_timeout, "ms"))

        if isinstance(redis_keepalive_pool, str):
            redis_keepalive_pool = int(redis_keepalive_pool)
    except ValueError as e:
        if logger:
            logger.error(f"Error converting redis parameters: {e}")
            logger.error("Using defaults: redis_port=6379, redis_db=0, redis_timeout=1000.0, redis_keepalive_pool=10")
        redis_port = 6379
        redis_db = 0
        redis_timeout = 1000.0
        redis_keepalive_pool = 10

    try:
        if redis_host and not redis_sentinel_hosts and not cluster_nodes:
            redis_host = parse_redis_endpoint(redis_host, redis_port)[0]
        if isinstance(redis_sentinel_hosts, str):
            redis_sentinel_hosts = [parse_redis_endpoint(host, 26379) for host in redis_sentinel_hosts.split()]
        else:
            redis_sentinel_hosts = [(parse_redis_endpoint(host)[0], int(port)) for host, port in redis_sentinel_hosts]
    except ValueError as e:
        if logger:
            logger.error(f"Invalid Redis endpoint: {e}")
        return None

    # redis-py defaults SSLConnection to ssl_cert_reqs="required", so verification stays secure
    # unless explicitly disabled. REDIS_SSL_CA names a private bundle to trust when verification
    # is on; when it is off, the CA would be dead configuration and is deliberately omitted.
    ssl_kwargs = {"ssl_cert_reqs": "none"} if (redis_ssl and not redis_ssl_verify) else {"ssl_ca_certs": redis_ssl_ca} if (redis_ssl and redis_ssl_ca) else {}

    # Every connection parameter except the logger, so a configuration change simply
    # produces a different key.
    cache_key = (
        redis_host,
        redis_port,
        redis_db,
        redis_timeout,
        redis_ssl,
        redis_ssl_verify,
        redis_ssl_ca,
        redis_username,
        redis_password,
        tuple(redis_sentinel_hosts),
        redis_sentinel_username,
        redis_sentinel_password,
        redis_sentinel_master,
        tuple(cluster_nodes),
    )

    entry = _REDIS_CLIENT_ENTRY
    if entry is not None and entry[0] == cache_key:
        if entry[1] is not None:
            # No ping on a cache hit: it never proved anything about the next command, and
            # every Redis branch in the Web UI already falls back to the instance HTTP APIs.
            return entry[1]
        if monotonic() < entry[2] and not keep_unreachable:
            return None

    redis_client = None

    try:
        # Connect via Sentinel if sentinel hosts are provided
        if cluster_nodes:
            from redis.cluster import ClusterNode, RedisCluster

            def build_cluster():
                return RedisCluster(
                    startup_nodes=list(starmap(ClusterNode, cluster_nodes)),
                    username=redis_username,
                    password=redis_password,
                    socket_timeout=redis_timeout / 1000,
                    socket_connect_timeout=redis_timeout / 1000,
                    socket_keepalive=True,
                    max_connections=shared_redis_pool_size(),
                    ssl=redis_ssl,
                    **ssl_kwargs,
                )

            try:
                redis_client = build_cluster()
            except Exception:
                if keep_unreachable:
                    # The outer handler logs, arms the window and returns this client.
                    redis_client = _LazyRedisCluster(build_cluster)
                raise
        elif redis_sentinel_hosts:
            if logger:
                logger.info(f"Connecting to Redis Sentinel cluster: {redis_sentinel_hosts}")

            sentinel_kwargs = {
                "ssl": redis_ssl,
                "socket_timeout": redis_timeout / 1000,
                "socket_connect_timeout": redis_timeout / 1000,
                "socket_keepalive": True,
            } | ssl_kwargs
            if redis_sentinel_username:
                sentinel_kwargs["username"] = redis_sentinel_username
            if redis_sentinel_password:
                sentinel_kwargs["password"] = redis_sentinel_password

            sentinel = Sentinel(
                redis_sentinel_hosts,
                sentinel_kwargs=sentinel_kwargs,
                ssl=redis_ssl,
                socket_timeout=redis_timeout / 1000,
                socket_connect_timeout=redis_timeout / 1000,
                socket_keepalive=True,
                max_connections=shared_redis_pool_size(),
                **ssl_kwargs,
            )

            # Get master connection. Lazy, so it exists before the discovery below can fail.
            redis_client = sentinel.master_for(
                redis_sentinel_master,
                db=redis_db,
                username=redis_username,
                password=redis_password,
            )

            # Test the connection. No inner handler: a Sentinel failure must reach the outer
            # except below, which is what arms the negative window. Returning early here left
            # every request paying a full discover_master timeout against a down Sentinel.
            sentinel.discover_master(redis_sentinel_master)

        # Direct connection to Redis
        else:
            if not redis_host:
                if logger:
                    logger.error("redis_host is required when not using sentinel")
                return None
            if logger:
                logger.info(f"Connecting to Redis at {redis_host}:{redis_port}")

            redis_client = StrictRedis(
                host=redis_host,
                port=redis_port,
                db=redis_db,
                username=redis_username,
                password=redis_password,
                socket_timeout=redis_timeout / 1000,
                socket_connect_timeout=redis_timeout / 1000,
                socket_keepalive=True,
                max_connections=shared_redis_pool_size(),
                ssl=redis_ssl,
                **ssl_kwargs,
            )

        # Test the connection once, when the client is built.
        redis_client.ping()
        if logger:
            logger.info("Successfully connected to Redis")

        # Built outside the lock, published under it: holding a lock across a connect would
        # serialise every thread in the worker behind one slow handshake.
        with _REDIS_CLIENT_LOCK:
            entry = _REDIS_CLIENT_ENTRY
            if entry is not None and entry[0] == cache_key and entry[1] is not None:
                # Another thread won the race; drop ours (never close it) and share theirs.
                return entry[1]
            _REDIS_CLIENT_ENTRY = (cache_key, redis_client, 0.0)

        return redis_client

    except Exception as e:
        if logger:
            logger.error(f"Failed to connect to Redis: {e}")
        with _REDIS_CLIENT_LOCK:
            entry = _REDIS_CLIENT_ENTRY
            if entry is None or entry[0] != cache_key or entry[1] is None:
                _REDIS_CLIENT_ENTRY = (cache_key, None, monotonic() + REDIS_NEGATIVE_CACHE_SECONDS)
        return redis_client if keep_unreachable else None


LIST_JSON_MIME_SUFFIXES = ("json", "jsonl", "jsonlines")


def split_list_url(url: str) -> Tuple[str, str]:
    """Split a list URL into the URL to download and its JSON filter (the fragment, never sent to the server)."""
    download_url, _, url_filter = url.partition("#")
    return download_url, url_filter


def _json_strings(node: Any) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _json_strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _json_strings(value)


def _json_matches(value: Any, wanted: str) -> bool:
    if isinstance(value, list):
        return any(_json_matches(item, wanted) for item in value)
    return isinstance(value, (str, int)) and not isinstance(value, bool) and str(value) == wanted


def _json_select(node: Any, conditions: List[Tuple[str, str]], keys: Set[str]) -> Iterator[str]:
    if isinstance(node, list):
        for item in node:
            yield from _json_select(item, conditions, keys)
        return
    if not isinstance(node, dict):
        return
    matched = all(key in node and _json_matches(node[key], wanted) for key, wanted in conditions)
    if matched and not keys:
        yield from _json_strings(node)
        return
    for key, value in node.items():
        if matched and key in keys:
            yield from _json_strings(value)
        else:
            yield from _json_select(value, conditions, keys)


def _json_filtered_strings(documents: List[Any], url_filter: str) -> Iterator[str]:
    conditions: List[Tuple[str, str]] = []
    keys: Set[str] = set()
    for term in url_filter.split("&") if url_filter else ():
        # Only exact key selections/equality are supported; malformed syntax must not unfilter a trust list.
        if not term or re_compile(r"%(?![0-9a-fA-F]{2})").search(term):
            return iter(())
        key, sep, wanted = term.partition("=")
        decoded_key = unquote(key)
        if not decoded_key or any(char in decoded_key for char in "!=[]()&\\") or (sep and not wanted):
            return iter(())
        if sep:
            conditions.append((unquote(key), unquote(wanted)))
        else:
            keys.add(unquote(key))
    if conditions or keys:
        return _json_select(documents, conditions, keys)
    return _json_strings(documents)


def iter_list_entries(
    data: bytes,
    *,
    content_type: str = "",
    url_filter: str = "",
    ip_list: bool = False,
    whole_line: bool = False,
    logger: Optional[logging.Logger] = None,
) -> Iterator[bytes]:
    """Yield the distinct candidate entries of a downloaded list, comments and blank lines dropped.

    Each line yields its first whitespace-separated token, or the whole line when whole_line is set (user agents).
    With ip_list, commas also separate tokens and JSON is understood: a JSON document or JSON lines are walked for
    every string value, or only the part url_filter selects (key=value keeps matching objects, a bare key keeps
    the values under that key, & combines terms). Validation stays with the caller.
    """
    data = data.removeprefix(b"\xef\xbb\xbf")
    mime = content_type.partition(";")[0].strip().lower()
    documents: List[Any] = []
    lines = data.splitlines()

    if ip_list and (mime.endswith(LIST_JSON_MIME_SUFFIXES) or data.lstrip()[:1] in (b"{", b"[")):
        with suppress(ValueError):
            documents.append(json_loads(data))
            lines = []
    elif mime.endswith(LIST_JSON_MIME_SUFFIXES) and logger:
        logger.warning(f"Got a {mime} list, JSON is only parsed for IP lists: reading it line by line")

    def token(entry: bytes) -> bytes:
        if whole_line:
            return entry
        tokens = (entry.replace(b",", b" ") if ip_list else entry).split()
        return tokens[0] if tokens else b""

    line_entries: List[bytes] = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith((b"#", b";")):
            continue
        if ip_list and line[:1] in (b"{", b"["):
            try:
                documents.append(json_loads(line))
            except ValueError:
                if url_filter:
                    return
            continue
        line_entries.append(token(line))

    if url_filter:
        # A filter narrows a trust list: it only ever selects from JSON, and fails closed on anything else
        if not documents:
            if logger:
                logger.warning(f"Filter #{url_filter} needs a JSON list, ignoring the {len(line_entries)} text entries")
            return
        if line_entries:
            return
        line_entries = []

    seen: Set[bytes] = set()
    for entry in line_entries:
        if entry and entry not in seen:
            seen.add(entry)
            yield entry

    matched = False
    for value in _json_filtered_strings(documents, url_filter):
        matched = True
        entry = token(value.strip().encode("utf-8"))
        if entry and entry not in seen:
            seen.add(entry)
            yield entry

    if url_filter and not matched and logger:
        logger.warning(f"Filter #{url_filter} matched nothing in the JSON list")
