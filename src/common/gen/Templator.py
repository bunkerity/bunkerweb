#!/usr/bin/env python3

from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import suppress
from ctypes import CDLL, c_char_p, c_int, c_long, c_void_p
from ctypes.util import find_library
from functools import lru_cache
from hashlib import sha256
from importlib import import_module
from glob import glob
from math import ceil
import multiprocessing as mp
from os import getenv
from os.path import basename, join, sep
from pathlib import Path
from random import choice
from ssl import PROTOCOL_TLS_SERVER, SSLContext
from stat import S_ISDIR
from string import ascii_letters, digits
from re import search as re_search, escape as re_escape
from subprocess import run
from sys import path as sys_path
from time import perf_counter
from typing import Any, Dict, List, Optional, Type

deps_path = join("usr", "share", "bunkerweb", "deps", "python")
if deps_path not in sys_path:
    sys_path.append(deps_path)

from common_utils import effective_cpu_count  # type: ignore
from logger import getLogger  # type: ignore
from common_utils import get_integration  # type: ignore
from env_file import format_env_lines  # type: ignore
from default_server import (  # type: ignore
    DEFAULT_SERVER_ID,
    DEFAULT_SERVER_STREAM_TLS_SETTINGS,
    blocked_stream_ports,
    default_server_stream_listeners,
    strip_default_server_unless_alone,
)
from ports import (  # type: ignore
    HTTPS_PORT_SETTING,
    HTTP_PORT_SETTING,
    check_ports,
    drop_inherited_ports,
    inherited_port_keys,
    reserved_ports,
    stream_reuseport_owners,
    union_ports,
)

from jinja2 import Environment, FileSystemBytecodeCache, FileSystemLoader, Undefined

logger = getLogger("TEMPLATOR")
_ssl_ecdh_curve_resolution_logged = False


@lru_cache(maxsize=1)
def _set1_groups_list_probe():
    """Return a callable(group)->bool using the SAME call nginx makes for ssl_ecdh_curve
    (SSL_CTX_set1_groups_list), or None if libssl can't be bound. Faithful oracle:
    ssl.set_ecdh_curve() uses a different name table and ignores provider/FIPS policy, so it
    can pass a group nginx then refuses; set1_groups_list mirrors the active provider exactly.
    """
    try:
        SSL_CTRL_SET_GROUPS_LIST = 92  # == SSL_CTRL_SET_CURVES_LIST

        # find_library() returns None on musl/Alpine and slim images often lack the unversioned
        # libssl.so, so try the versioned sonames too.
        lib = None
        for _cand in (find_library("ssl"), "libssl.so.3", "libssl.so", "libssl.so.1.1"):
            if not _cand:
                continue
            try:
                lib = CDLL(_cand)
                break
            except OSError:
                continue
        if lib is None:
            logger.warning(
                "ssl_ecdh_curve: could not bind libssl for the faithful set1_groups_list probe; "
                "falling back to the looser ssl.set_ecdh_curve detection (FIPS-blind)"
            )
            return None
        lib.TLS_server_method.restype = c_void_p
        lib.SSL_CTX_new.restype = c_void_p
        lib.SSL_CTX_new.argtypes = [c_void_p]
        lib.SSL_CTX_ctrl.restype = c_long
        lib.SSL_CTX_ctrl.argtypes = [c_void_p, c_int, c_long, c_char_p]
        lib.SSL_CTX_free.argtypes = [c_void_p]

        def _probe(group: str) -> bool:
            try:
                method = lib.TLS_server_method()
                ctx = lib.SSL_CTX_new(method) if method else None
                if not ctx:
                    return False
                try:
                    return lib.SSL_CTX_ctrl(ctx, SSL_CTRL_SET_GROUPS_LIST, 0, group.encode("ascii")) == 1
                finally:
                    lib.SSL_CTX_free(ctx)
            except BaseException:
                return False

        # Smoke test: a real group must pass and a bogus one fail, else the binding is wrong.
        if not _probe("prime256v1") or _probe("bunkerweb-not-a-real-group"):
            logger.warning(
                "ssl_ecdh_curve: set1_groups_list smoke test failed (unexpected libssl/ctrl); "
                "falling back to the looser ssl.set_ecdh_curve detection (FIPS-blind)"
            )
            return None
        return _probe
    except BaseException:
        logger.warning("ssl_ecdh_curve: faithful set1_groups_list probe unavailable; using ssl.set_ecdh_curve (FIPS-blind)")
        return None


@lru_cache(maxsize=64)
def _supports_tls_group(name: str) -> bool:
    probe = _set1_groups_list_probe()
    if probe is not None:
        return probe(name)

    # Degraded fallback (libssl unbindable): looser, FIPS-blind, but better than nothing.
    with suppress(BaseException):
        ctx = SSLContext(PROTOCOL_TLS_SERVER)
        ctx.set_ecdh_curve(name)
        return True

    # set_ecdh_curve() misses PQC hybrids (e.g. X25519MLKEM768); try the CLI listing last.
    try:
        result = run(["openssl", "list", "-kem-algorithms"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0 and re_search(r"\b" + re_escape(name) + r"\b", result.stdout):
            return True
    except BaseException:
        logger.debug(f"OpenSSL CLI fallback failed for TLS group '{name}'")

    return False


@lru_cache(maxsize=1)
def _best_ssl_ecdh_curve() -> Optional[str]:
    # PQC-hybrid first, then classical CFRG/NIST. Keep every probed-supported group, so a
    # FIPS OpenSSL (rejects X25519/X448) lands on its NIST subset automatically.
    preferred = ("X25519MLKEM768", "X25519", "prime256v1", "secp384r1", "secp521r1", "X448")
    aliases = {"prime256v1": ("P-256",), "secp384r1": ("P-384",), "secp521r1": ("P-521",)}

    selected = []
    for name in preferred:
        if _supports_tls_group(name):
            selected.append(name)
            continue
        for alias in aliases.get(name, []):
            if _supports_tls_group(alias):
                selected.append(alias)
                break

    if not selected:
        return None

    return ":".join(selected)


def resolve_ssl_ecdh_curve(value: str, fallback: str = "prime256v1:secp384r1") -> str:
    global _ssl_ecdh_curve_resolution_logged

    if value and value != "auto":
        return value

    best_curve = _best_ssl_ecdh_curve()
    if best_curve:
        if not _ssl_ecdh_curve_resolution_logged:
            logger.debug(f"Resolved ssl_ecdh_curve (auto-detect): {best_curve}")
            _ssl_ecdh_curve_resolution_logged = True
        return best_curve

    if not _ssl_ecdh_curve_resolution_logged:
        logger.warning(f"Resolved ssl_ecdh_curve (fallback): {fallback}")
        _ssl_ecdh_curve_resolution_logged = True
    return fallback


def mtls_cache_digest() -> str:
    """Short hash of the published mTLS material of every service, "" when there is none.

    The TLS session cache zone name carries it: a zone survives a reload, so a client that a new CRL
    revokes, or whose CA left a bundle, would otherwise resume its cached session until
    ``ssl_session_timeout``. Any change gives a new zone and drops every cached session once.
    Each service counts as (name, CA bundle hash, CRL hash), so assigning a CRL to another service counts too.
    Staging and backup directories start with a dot and are not published; they are skipped.
    Raises when a published file cannot be read, so the generation keeps the previous configuration.
    """
    root = Path(sep, "var", "cache", "bunkerweb", "mtls")

    def file_hash(path: Path) -> str:
        try:
            return sha256(path.read_bytes()).hexdigest()
        except FileNotFoundError:
            return "-"
        except OSError as e:
            raise RuntimeError(f"Cannot read the published mTLS file {path}: {e}") from e

    def is_service_dir(path: Path) -> bool:
        # Path.is_dir() answers False on any OSError (Python 3.14), which would silently drop the service from the digest.
        # A vanished entry raises too: a publication renames directories, and skipping one could publish a partial digest.
        try:
            return S_ISDIR(path.lstat().st_mode)  # lstat: a symlink is not a service directory
        except OSError as e:
            raise RuntimeError(f"Cannot inspect the published mTLS entry {path}: {e}") from e

    try:
        entries = [path for path in root.iterdir() if not path.name.startswith(".")]
    except FileNotFoundError:
        return ""
    except OSError as e:
        raise RuntimeError(f"Cannot list the published mTLS directory {root}: {e}") from e

    services = sorted(path for path in entries if is_service_dir(path))

    entries = [(path.name, file_hash(path / "ca.pem"), file_hash(path / "crl.pem")) for path in services]
    # A purge can leave an empty service directory behind: it holds nothing and counts for nothing.
    entries = [entry for entry in entries if entry[1:] != ("-", "-")]
    return sha256(repr(entries).encode()).hexdigest()[:16] if entries else ""


class ConfigurableCustomUndefined(Undefined):
    """A custom undefined class that can access configuration values."""

    _config_dict = {}

    @classmethod
    def set_config(cls, config_dict: Dict[str, Any]):
        """Set the configuration dictionary for this class."""
        cls._config_dict = config_dict

    def __getattr__(self, name: str) -> Any:
        if self._undefined_name and self._undefined_name in self._config_dict:
            base_value = self._config_dict[self._undefined_name]
            if hasattr(base_value, name):
                return getattr(base_value, name)

        if self._undefined_name:
            attr_key = f"{self._undefined_name}.{name}"
        else:
            attr_key = name

        if attr_key in self._config_dict:
            return self._config_dict[attr_key]

        return self.__class__(name=attr_key)

    def __getitem__(self, key: str) -> Any:
        if self._undefined_name and self._undefined_name in self._config_dict:
            base_value = self._config_dict[self._undefined_name]
            if hasattr(base_value, "__getitem__"):
                with suppress(KeyError, TypeError, IndexError):
                    return base_value[key]

        if self._undefined_name:
            item_key = f"{self._undefined_name}[{key}]"
        else:
            item_key = f"[{key}]"

        if item_key in self._config_dict:
            return self._config_dict[item_key]

        return self.__class__(name=item_key)

    def __eq__(self, other: Any) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                if other == "" and isinstance(value, str):
                    value = value.strip()
                return value == other
        return super().__eq__(other)

    def __ne__(self, other: Any) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                if other == "" and isinstance(value, str):
                    value = value.strip()
                return value != other
        return super().__ne__(other)

    def __repr__(self) -> str:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                return repr(value)
        return super().__repr__()

    def __lt__(self, other: Any) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                with suppress(TypeError):
                    return value < other
        return super().__lt__(other)

    def __le__(self, other: Any) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                with suppress(TypeError):
                    return value <= other
        return super().__le__(other)

    def __gt__(self, other: Any) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                with suppress(TypeError):
                    return value > other
        return super().__gt__(other)

    def __ge__(self, other: Any) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                with suppress(TypeError):
                    return value >= other
        return super().__ge__(other)

    def __str__(self) -> str:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                return str(value)
        return super().__str__()

    def __len__(self) -> int:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None and hasattr(value, "__len__"):
                return len(value)
        return super().__len__()

    def __iter__(self):
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None and hasattr(value, "__iter__"):
                return iter(value)
        return super().__iter__()

    def __bool__(self) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None:
                if isinstance(value, str):
                    value = value.strip()
                return bool(value)
        return super().__bool__()

    def __contains__(self, item: Any) -> bool:
        if self._undefined_name:
            value = self._config_dict.get(self._undefined_name)
            if value is not None and hasattr(value, "__contains__"):
                return item in value
        return False


def create_custom_undefined_class(default_config: Dict[str, Any]):
    """Factory function that returns ConfigurableCustomUndefined with the config set."""
    ConfigurableCustomUndefined.set_config(default_config)
    return ConfigurableCustomUndefined


class Templator:
    """A class to render configuration files using Jinja2 templates."""

    def __init__(
        self,
        templates: str,
        core: str,
        plugins: str,
        pro_plugins: str,
        output: str,
        target: str,
        config: Dict[str, Any],
        default_config: Dict[str, Any],
        full_config: Dict[str, Any],
    ):
        """Initialize the Templator with paths and configuration.

        Args:
            templates (str): Path to the templates directory.
            core (str): Path to the core directory.
            plugins (str): Path to the plugins directory.
            pro_plugins (str): Path to the pro plugins directory.
            output (str): Path to the output directory.
            target (str): Target path.
            config (Dict[str, Any]): Configuration dictionary.
        """
        if not isinstance(templates, str):
            raise TypeError("templates must be a string")
        if not isinstance(core, str):
            raise TypeError("core must be a string")
        if not isinstance(plugins, str):
            raise TypeError("plugins must be a string")
        if not isinstance(pro_plugins, str):
            raise TypeError("pro_plugins must be a string")
        if not isinstance(output, str):
            raise TypeError("output must be a string")
        if not isinstance(target, str):
            raise TypeError("target must be a string")
        if not isinstance(config, dict):
            raise TypeError("config must be a dictionary")

        self._jinja_cache_dir = Path(sep, "var", "cache", "bunkerweb", "jinja_cache")
        self._jinja_cache_dir.mkdir(parents=True, exist_ok=True)
        self._templates = templates
        self._global_templates = frozenset(template.name for template in Path(self._templates).rglob("*.conf"))
        self._core = Path(core)
        self._plugins = Path(plugins)
        self._pro_plugins = Path(pro_plugins)
        self._output = Path(output)  # Convert to Path for efficiency
        self._target = target
        self._config = config
        self._default_config = default_config
        self._full_config = full_config
        self._custom_undefined = create_custom_undefined_class(default_config)

        # The reserved pseudo-service is MULTISITE-ONLY (PO ruling 2026-09-06), and single-site is
        # not merely a mode where the id is unused: it renders ONE block from the WHOLE SERVER_NAME
        # string (`_render_server` keeps `self._config`, so `server_name {{ SERVER_NAME }};` prints
        # it verbatim), which would hand the operator's single service a hostname nobody asked for
        # and put the id in every roster a template builds from SERVER_NAME. `config_read` already
        # keeps it out of the roster it builds; this is the guard for the environment-variable path
        # (`gen/main.py --variables` -> `Configurator`) and for a Templator built by hand.
        #
        # In __init__ rather than in `render()` because the stream-port election below reads
        # `_service_configs()`, which keys on the same string.
        #
        # Multisite is untouched: the id belongs in SERVER_NAME there (the stream-port election
        # reads it back) and the templates that iterate the roster filter it themselves. The general
        # caller-independent strip is wave 13, lane TS-1.
        #
        # The strip NEVER empties SERVER_NAME. Under MULTISITE=no the reserved pseudo-service does
        # not exist -- the seeding stands down and `config_read` strips the row from the roster ONLY
        # when its method is the reserved one -- so a `default-server` that reaches here as the ONLY
        # name can only be an operator's own service, and dropping it renders zero server blocks:
        # the deployment serves nothing at all, with one log line as the only signal. That path is
        # not hypothetical, it is the ordinary scheduler one (`push-configs.py` -> `gen/main.py`
        # with no `--variables` -> `db.get_non_default_settings()`), which is exactly the reader
        # `config_read` was made method-aware for. Keeping the name is strictly better than an
        # outage: the id is only reserved as a service id, and nothing else in a single-site render
        # gives it a second meaning.
        if config.get("MULTISITE", "no") != "yes":
            declared = str(config.get("SERVER_NAME", "")).split()
            # `strip_default_server_unless_alone` IS the rule this block enforces (strip the
            # reserved id, except when nothing else would remain): it returns `declared` UNCHANGED
            # in the alone case, so the two branches below tell "stripped" from "kept" by comparing
            # its result against `declared` rather than by re-deriving the bare strip themselves.
            names = strip_default_server_unless_alone(declared)
            if names != declared:
                # Never silently: dropping a name changes which hostnames are served. Not reachable
                # through a shipped integration (both `gen/main.py --variables` call sites hand it a
                # SERVER_NAME they built themselves), but a hand-invoked generator deserves to be
                # told rather than to wonder where a hostname went.
                logger.warning(
                    f"{DEFAULT_SERVER_ID!r} is the reserved default server and is a MULTISITE-only feature: dropped it from "
                    f"SERVER_NAME because MULTISITE is not 'yes'. Rendering: {' '.join(names)}"
                )
                for target_config in (self._config, self._full_config):
                    if "SERVER_NAME" in target_config:
                        target_config["SERVER_NAME"] = " ".join(names)
            elif DEFAULT_SERVER_ID in declared:
                logger.warning(
                    f"{DEFAULT_SERVER_ID!r} is the only server name of this single-site deployment, so it is KEPT and served as "
                    "usual: the reserved default server is a MULTISITE-only feature, it does not exist here, and dropping the "
                    "only name would render no server block at all -- the site would answer nothing. Please rename that service: "
                    f"{DEFAULT_SERVER_ID!r} has been a reserved service name since 1.7 and will collide if you switch MULTISITE on."
                )

        # DISABLE_DEFAULT_SERVER_STRICT_SNI only has a default server to enforce it on (MULTISITE=yes,
        # or DISABLE_DEFAULT_SERVER=yes in single-site) -- SNI is negotiated before NGINX picks a
        # server{} block, so with neither, the operator's own single-site block answers every request
        # regardless of what this setting says, and it is silently inert (`core/misc/README.md:49`
        # documents the same two-condition rule; `customcert/jobs/custom-cert.py`'s own `servable`
        # check agrees). Deliberately NOT a third condition on IS_LOADING: `http.conf` also renders
        # the default server block while IS_LOADING=yes, but that is a transient boot state, not
        # something an operator sets STRICT_SNI against -- ignored here on purpose, same as `servable`.
        # No behaviour change, generation-time echo only.
        if (
            config.get("DISABLE_DEFAULT_SERVER_STRICT_SNI", "no") == "yes"
            and config.get("MULTISITE", "no") != "yes"
            and config.get("DISABLE_DEFAULT_SERVER", "no") != "yes"
        ):
            logger.warning(
                "DISABLE_DEFAULT_SERVER_STRICT_SNI is 'yes' but has no effect here: this single-site deployment renders no "
                "default server block to enforce it on (SNI is negotiated before NGINX picks a server{} block). Set "
                "MULTISITE=yes or DISABLE_DEFAULT_SERVER=yes to activate it."
            )

        if config.get("MULTISITE", "no") == "yes":
            server_names = config.get("SERVER_NAME", "www.example.com").strip().split()
            self._server_prefixes = frozenset(f"{s}_" for s in server_names)
            self._server_names_set = frozenset(server_names)

            def is_global_key(key: str) -> bool:
                """Check if a key is a global setting (not prefixed by any server name)."""
                idx = 0
                while True:
                    underscore_pos = key.find("_", idx)
                    if underscore_pos == -1:
                        return True
                    potential_server = key[:underscore_pos]
                    if potential_server in self._server_names_set:
                        return False
                    idx = underscore_pos + 1

            self._global_only_config = {k: v for k, v in config.items() if is_global_key(k)}
            self._global_only_full_config = {k: v for k, v in full_config.items() if is_global_key(k)}
            self._global_only_default_config = {k: v for k, v in default_config.items() if is_global_key(k)}

            self._server_specific_config: Dict[str, Dict[str, Any]] = {s: {} for s in server_names}
            self._server_specific_full_config: Dict[str, Dict[str, Any]] = {s: {} for s in server_names}
            self._server_specific_default_config: Dict[str, Dict[str, Any]] = {s: {} for s in server_names}

            def extract_server_and_key(key: str) -> tuple:
                """Efficiently extract server name and stripped key from a prefixed config key."""
                idx = 0
                while True:
                    underscore_pos = key.find("_", idx)
                    if underscore_pos == -1:
                        return None, None
                    potential_server = key[:underscore_pos]
                    if potential_server in self._server_names_set:
                        return potential_server, key[underscore_pos + 1 :]  # noqa: E203
                    idx = underscore_pos + 1

            for key, value in config.items():
                server, stripped_key = extract_server_and_key(key)
                if server:
                    self._server_specific_config[server][stripped_key] = value

            for key, value in full_config.items():
                server, stripped_key = extract_server_and_key(key)
                if server:
                    self._server_specific_full_config[server][stripped_key] = value

            for key, value in default_config.items():
                server, stripped_key = extract_server_and_key(key)
                if server:
                    self._server_specific_default_config[server][stripped_key] = value
        else:
            self._server_prefixes = frozenset()
            self._server_names_set = frozenset()
            self._global_only_config = config
            self._global_only_full_config = full_config
            self._global_only_default_config = default_config
            self._server_specific_config = {}
            self._server_specific_full_config = {}
            self._server_specific_default_config = {}

        self._jinja_env = self._load_jinja_env()
        self.__all_templates = frozenset(self._jinja_env.list_templates())

        self._template_path_cache = {}

        self._categorized_templates = self._categorize_templates()

        # `reuseport` is a listen OPTION and NGINX binds listen options to the addr:port, not to the
        # server block: a second block setting one on the same addr:port is fatal
        # (src/deps/src/nginx/src/stream/ngx_stream.c:489-497). A template only ever sees its own
        # block, so the owner of each stream addr:port is elected HERE, where every service is
        # visible, and handed to the template as STREAM_REUSEPORT_PORTS.
        service_configs = self._service_configs()
        self._stream_reuseport_ports = stream_reuseport_owners(service_configs)

        # The default server is rendered globally, with the global configuration, so it used to
        # listen on the global ports only. Now that a service can declare a port of its own, a port
        # nobody else covers has NO default_server -- and the first block declared on it silently
        # becomes the implicit default, which takes DISABLE_DEFAULT_SERVER and the strict-SNI
        # rejection off that port. Measured, not assumed: spike S2 in the ports report shows an
        # unknown SNI completing the handshake with that service's certificate. The union closes it.
        self._all_http_ports = union_ports(self._full_config, service_configs, HTTP_PORT_SETTING)
        self._all_https_ports = union_ports(self._full_config, service_configs, HTTPS_PORT_SETTING)

        # The stream default server (PO ruling 6). Elected HERE for the same reason as
        # STREAM_REUSEPORT_PORTS above: `stream.conf` only ever sees the reserved service's own
        # settings, and deciding which of its ports may carry a `default_server` needs every
        # service's stream ports at once. A port a service declares is dropped and logged --
        # without SNI the default server would WIN on that addr:port and steal its traffic.
        # A GLOBAL DEFAULT_SERVER_STREAM_PORTS reaches this too, by ordinary multisite inheritance;
        # `blocked_stream_ports` is what keeps that from being dangerous as well as surprising.
        #
        # Gated on MULTISITE because the stream default server is part of the multisite-only
        # feature, and this is the accurate guard rather than a consequence of the SERVER_NAME strip
        # above: single-site keys `_service_configs()` on the whole SERVER_NAME string, so a
        # deployment whose only name IS the reserved id (kept, see __init__) would hand the election
        # the WHOLE global configuration as if it were the reserved service's own -- and a global
        # DEFAULT_SERVER_STREAM_PORTS would open listeners the ruling says cannot exist here.
        if self._config.get("MULTISITE", "no") == "yes":
            (
                self._default_server_stream_ports,
                self._default_server_stream_ssl_ports,
                default_server_stream_refused,
                default_server_stream_orphan_ssl,
            ) = default_server_stream_listeners(service_configs, blocked_stream_ports(self._full_config, service_configs))
        else:
            self._default_server_stream_ports, self._default_server_stream_ssl_ports = [], []
            default_server_stream_refused, default_server_stream_orphan_ssl = {}, []
        for port, owner in default_server_stream_refused.items():
            logger.warning(
                f"Default server stream port {port} is dropped: service {owner} already listens on it. "
                "Without SNI the default server would win on that address:port and answer instead of the service."
            )
        # The generation-time half of the subset rule both save surfaces enforce. A pair that got
        # here another way (env file, autoconf label, direct write) is not refusable any more --
        # the config is already stored -- so the TLS switch is dropped and the reason is said out
        # loud, because the operator's mental model is "that port is TLS" and it silently is not.
        for port in default_server_stream_orphan_ssl:
            logger.warning(
                f"Default server stream SSL port {port} is dropped: it is not in DEFAULT_SERVER_STREAM_PORTS, "
                "and the default server has no listener there to serve over TLS."
            )

        self._report_port_issues(service_configs)

        self._base_template_vars = {
            "is_custom_conf": Templator.is_custom_conf,
            "plugin_conf_contexts": self._plugin_conf_contexts(),
            "has_variable": Templator.has_variable,
            "has_service_with": Templator.has_service_with,
            "random": Templator.random,
            "read_lines": Templator.read_lines,
            "import": import_module,
            "resolve_ssl_ecdh_curve": resolve_ssl_ecdh_curve,
            # Read once per generation, so every zone declaration of the render carries the same name.
            "mtls_cache_digest": mtls_cache_digest(),
            "normalize_memory_size": Templator._normalize_memory_size,
        }

        self._server_env_cache: Dict[str, Environment] = {}

    def render(self) -> None:
        """Render the templates based on the provided configuration."""
        global _ssl_ecdh_curve_resolution_logged

        _ssl_ecdh_curve_resolution_logged = False
        if self._uses_auto_ssl_ecdh_curve():
            resolve_ssl_ecdh_curve("auto")

        self._render_global()
        # Already stripped of the reserved id in __init__ when this is not multisite -- EXCEPT when
        # it is the only name there, which __init__ deliberately keeps rather than render no block.
        server_name = self._config.get("SERVER_NAME", "www.example.com").strip()
        # an empty SERVER_NAME renders no server at all, like multisite already does, instead of an
        # empty server_name directive that NGINX refuses
        servers = [server_name] if server_name else []
        if self._config.get("MULTISITE", "no") == "yes":
            # The reserved pseudo-service renders into the default server block (_render_global
            # above), never into a server block of its own -- http.conf and stream.conf drop it from
            # their `map_servers` loops for the same reason, and rendering a sites directory nothing
            # includes would only be dead output on every reload.
            servers = [server for server in server_name.split() if server != DEFAULT_SERVER_ID]

        effective_cpus = effective_cpu_count()
        if len(servers) >= effective_cpus * 2:
            worker_target = effective_cpus
        else:
            worker_target = min(effective_cpus, max(1, ceil(effective_cpus * 0.75)))
        max_workers = min(worker_target, len(servers)) or 1
        batch_size = max(1, ceil(len(servers) / max_workers))

        server_start = perf_counter()
        with ProcessPoolExecutor(max_workers=max_workers, mp_context=mp.get_context("fork")) as executor:
            future_to_batch = {}
            for i in range(0, len(servers), batch_size):
                batch = servers[i : i + batch_size]  # noqa: E203
                future = executor.submit(self._render_server_batch, batch)
                future_to_batch[future] = len(batch)

            completed_servers = 0
            show_progress = len(servers) >= 100
            for future in as_completed(future_to_batch):
                future.result()  # Raise any exceptions
                completed_servers += future_to_batch[future]
                if show_progress:
                    progress_pct = (completed_servers / len(servers)) * 100
                    elapsed = perf_counter() - server_start
                    logger.info(f"Progress: {completed_servers}/{len(servers)} servers ({progress_pct:.1f}%) in {elapsed:.1f}s")

    def __getstate__(self) -> Dict[str, Any]:
        state = self.__dict__.copy()
        state.pop("_jinja_env", None)
        state.pop("_custom_undefined", None)
        return state

    def __setstate__(self, state: Dict[str, Any]) -> None:
        self.__dict__.update(state)
        self._custom_undefined = create_custom_undefined_class(self._default_config)
        if not hasattr(self, "_jinja_env") or self._jinja_env is None:
            self._jinja_env = self._load_jinja_env()
            self.__all_templates = frozenset(self._jinja_env.list_templates())
            self._template_path_cache = {}
            if not hasattr(self, "_categorized_templates"):
                self._categorized_templates = self._categorize_templates()
            if not hasattr(self, "_server_env_cache"):
                self._server_env_cache = {}

            self._template_basename_map = {}
            for template in self.__all_templates:
                base = basename(template)
                if base in self._global_templates:
                    self._template_basename_map[template] = base

    @staticmethod
    def _is_auto_ssl_ecdh_curve(value: Any) -> bool:
        return not value or value == "auto"

    def _uses_auto_ssl_ecdh_curve(self) -> bool:
        global_value = self._config.get("SSL_ECDH_CURVE", self._default_config.get("SSL_ECDH_CURVE"))
        if Templator._is_auto_ssl_ecdh_curve(global_value):
            return True

        if self._config.get("MULTISITE", "no") != "yes":
            return False

        global_default = self._global_only_config.get("SSL_ECDH_CURVE", self._global_only_default_config.get("SSL_ECDH_CURVE"))
        for server_config in self._server_specific_config.values():
            if Templator._is_auto_ssl_ecdh_curve(server_config.get("SSL_ECDH_CURVE", global_default)):
                return True

        return False

    @staticmethod
    def _normalize_memory_size(value: str) -> str:
        """Convert g/G suffix to megabytes for NGINX lua_shared_dict compatibility.

        NGINX's ngx_parse_size() only supports k/m suffixes. The g/G suffix is only
        supported by ngx_parse_offset() (used for file/body sizes, not memory allocations).

        Uses ``float()`` so the converter still works if the upstream regex is ever
        relaxed to accept decimal values (e.g. ``1.5g``); the result is rounded down
        to an integer megabyte count because NGINX's ``m`` suffix requires an integer.
        """
        value = value.strip()
        if value.endswith(("g", "G")):
            return f"{int(float(value[:-1]) * 1024)}m"
        return value

    def _load_jinja_env(self) -> Environment:
        """Load the Jinja2 environment with the appropriate search paths.

        Returns:
            Environment: The Jinja2 environment.
        """
        searchpath = [self._templates]
        searchpath.extend(p.as_posix() for p in (*self._core.glob("*/confs"), *self._plugins.glob("*/confs"), *self._pro_plugins.glob("*/confs")) if p.is_dir())
        return Environment(  # nosec B701 - rendering NGINX config files (not HTML); HTML autoescape would corrupt valid NGINX syntax.
            loader=FileSystemLoader(searchpath=searchpath),
            lstrip_blocks=True,
            trim_blocks=True,
            keep_trailing_newline=True,
            bytecode_cache=FileSystemBytecodeCache(directory=self._jinja_cache_dir.as_posix()),
            auto_reload=False,
            cache_size=-1,
            undefined=self._custom_undefined,
        )

    def _categorize_templates(self) -> Dict[str, List[str]]:
        """Pre-categorize templates by context for faster lookup.

        Returns:
            Dict[str, List[str]]: Dictionary mapping context names to template lists.
        """
        categories = {
            "global": [],
            "http": [],
            "stream": [],
            "default-server-http": [],
            "modsec": [],
            "modsec-crs": [],
            "crs-plugins-before": [],
            "crs-plugins-after": [],
            "server-http": [],
            "server-stream": [],
            "bw-lua": [],
        }

        for template in self.__all_templates:
            if "/" not in template:
                categories["global"].append(template)
            else:
                context = template.split("/", 1)[0]
                if context in categories:
                    categories[context].append(template)

        return categories

    def _find_templates(self, contexts: List[str]) -> List[str]:
        """Find templates matching the given contexts.

        Args:
            contexts (List[str]): List of context names.

        Returns:
            List[str]: List of template names in the same order as contexts.
        """
        cache_key = frozenset(contexts)
        if cache_key in self._template_path_cache:
            return self._template_path_cache[cache_key]

        templates = []

        for context in contexts:
            if context in self._categorized_templates:
                templates.extend(self._categorized_templates[context])

        seen = set()
        result = []
        for template in templates:
            if template not in seen:
                seen.add(template)
                result.append(template)

        self._template_path_cache[cache_key] = result
        return result

    def _report_port_issues(self, service_configs: Dict[str, Dict[str, Any]]) -> None:
        """Log the listen-port conflicts this configuration carries, once, at generation time.

        Here rather than in ``Configurator`` because Configurator is only on the ENVIRONMENT path:
        ``src/common/core/jobs/jobs/push-configs.py:362-379`` runs ``gen/main.py`` with no
        ``--variables``, so the database render never constructs one — and the database is where
        per-service ports are declared, so the deployments that can actually collide were the ones
        getting no report. Templator is the single object both paths build.

        ``service_configs`` is the post-merge, post-``drop_inherited_ports`` view, i.e. the ports
        each block will really bind. Feeding the raw config instead would credit every service with
        the fleet's whole list and miss both directions: a collision on a port only one service
        declares, and a service that VACATED a global port.

        Warn, never ``exit(1)``: this runs on the boot path and refusing to generate over a port the
        operator may well have meant would take a whole fleet down. Refusal belongs to the write
        paths (API/UI), where an operator is in front of the error and one service is at stake.
        """
        containerized = get_integration() != "Linux"
        # /etc/supervisor.d only exists in the all-in-one image (src/all-in-one/Dockerfile:252),
        # which is the only layout where the UI (7000) and the API service (8888) share this
        # network namespace and are therefore unavailable to a service.
        all_in_one = containerized and Path(sep, "etc", "supervisor.d").is_dir()
        with suppress(Exception):
            for issue in check_ports(
                service_configs,
                reserved=reserved_ports(self._full_config, all_in_one=all_in_one),
                containerized=containerized,
            ):
                if issue.level == "fatal":
                    logger.error(f"Listen port conflict : {issue.message}")
                else:
                    logger.warning(f"Listen port warning : {issue.message}")

    def _inherited_port_keys(self) -> List[str]:
        """The ``<service>_HTTP_PORT*`` / ``<service>_HTTPS_PORT*`` keys of ``_full_config`` that
        the service did NOT declare, and that its rendered ``listen`` lines therefore do not carry.

        `variables.env` is the Lua side's only view of the configuration, and
        `utils.listen_port_override` reads a service's port list straight out of it to decide which
        port an absolute URL must carry. The full config is the INHERITED view on purpose (the
        per-service editor needs it, `config_read.py:186-210`), so without this the Lua answer is
        the global port for a service that declared only a repetition of its own -- a port its
        block does not even listen on.

        Same discriminator as :meth:`_get_server_config`: `_server_specific_config` is built from
        the non-default settings, so a key is there only if the service really declared it.
        """
        dropped: List[str] = []
        for server, inherited in self._server_specific_full_config.items():
            dropped.extend(f"{server}_{key}" for key in inherited_port_keys(inherited, self._server_specific_config.get(server, {})))
        return dropped

    def _forged_variable_keys(self) -> List[str]:
        """Keys whose value would declare another setting once `variables.env` is read back.

        The file is line-oriented (`KEY=VALUE` per line), so a value carrying a line break defines whatever
        `NAME=...` its next line spells, whatever the plugin regex of the setting said. The Configurator refuses
        such values on the environment path, but the scheduler path renders straight from the database and never
        goes through it. Templator knows no setting types, and a `file` setting legitimately holds a multi-line PEM
        block whose lines are inert, so the test is on the effect: a continuation line is refused only when the
        name before its first `=` is a setting this render knows, with or without a service prefix or a numeric
        suffix. A trailing line break (a Kubernetes block scalar leaves one) is not a continuation.
        """
        known = set(self._full_config)

        def is_known(name: str) -> bool:
            candidates = {name}
            head, _, tail = name.rpartition("_")
            if head and tail.isdigit():
                candidates.add(head)
            for candidate in candidates:
                if candidate in known or any(candidate[i + 1 :] in known for i, char in enumerate(candidate) if char == "_"):
                    return True
            return False

        forged = []
        for key, value in self._full_config.items():
            if not isinstance(value, str):
                continue
            # splitlines() breaks on every separator a reader may honour (\r, \x0b, \x1c, \x85, \u2028 ...), not only \n.
            continuation = value.rstrip("\r\n").splitlines()[1:]
            if any("=" in line and is_known(line.partition("=")[0]) for line in continuation):
                forged.append(key)
        return forged

    def _write_config(self) -> None:
        """Write the configuration to a variables.env file.

        Written beside the target and renamed onto it, never written through: on All-in-one and on
        the Linux package the output directory IS the live `/etc/nginx`, and this file is read
        outside the render by readers nothing coordinates with -- `bw/entrypoint.sh` feeds it back
        to `gen/main.py --variables`, `init_by_lua` parses it at reload, and `api.lua` reads
        `API_TOKEN` and the whitelist out of it when the internalstore comes up empty. `write_text`
        truncates first, so those readers had a window where the file parses cleanly and is simply
        missing its tail. rename(2) has no such window. (A failed write leaves the PREVIOUS file
        intact only for a caller that does not wipe first -- not the shipped paths, where
        `gen/main.py:258-263` has already unlinked it and the residual failure mode is absence,
        which `api.lua:412-416` answers fail-CLOSED.)

        The temporary name is a dotfile and is unlinked on failure: nothing globs for it, no
        `*.conf` rule picks it up, and `gen/main.py` wipes whatever is left on the next render
        (its `iterdir()` is deliberately dotfile-inclusive).

        Failure aborts generation: shipping a tree without variables.env would remove the
        settings the Lua access controls depend on.
        """
        real_path = self._output / "variables.env"
        tmp_path = real_path.with_name(".variables.env.tmp")
        forged = self._forged_variable_keys()
        if forged:
            # Names only: the values may be secrets. Aborting keeps the previous configuration live on every instance.
            raise ValueError(f"Refusing to write {real_path}: the value of {', '.join(sorted(forged))} carries a line break that would declare another setting")
        try:
            real_path.parent.mkdir(parents=True, exist_ok=True)
            inherited_ports = frozenset(self._inherited_port_keys())
            # A value holding a line break is written as one `bw-b64:` line (src/common/utils/env_file.py), so it can neither
            # split into a second record nor come back different from the Lua and the Python readers.
            tmp_path.write_text(format_env_lines({k: v for k, v in self._full_config.items() if k not in inherited_ports}))
            tmp_path.replace(real_path)
        except IOError as e:
            with suppress(OSError):
                tmp_path.unlink()
            logger.error(f"Error writing configuration to {real_path}: {e}")
            raise

    def _get_server_config(self, server: str, global_only_config: Dict[str, Any], server_specific_config: Dict[str, Any]) -> Dict[str, Any]:
        """Get the configuration for a specific server.

        Args:
            server (str): Server name.
            global_only_config (Dict[str, Any]): Pre-filtered global-only settings.
            server_specific_config (Dict[str, Any]): Pre-grouped server-specific settings (already stripped).

        Returns:
            Dict[str, Any]: Configuration dictionary for the server (filtered).
        """
        filtered_config = global_only_config.copy()

        filtered_config.update(server_specific_config)

        # A service that declares a listen port REPLACES the global list rather than adding to it
        # (conception §2.2). This is the only place BOTH generation paths converge, and they need
        # different work: the environment path arrives pre-blanked from Configurator (every service
        # key is materialised there, so nothing is "inherited" and this is a no-op), while the
        # scheduler path runs through `src/common/core/jobs/jobs/push-configs.py:362-379`, which calls
        # gen/main.py with no `--variables` -- gen/main.py:128 therefore takes
        # `db.get_non_default_settings()` and never calls Configurator at all. Every port declared
        # through the UI, the API or autoconf comes in that way, and without this the service listened
        # on its own port AND on every global repetition.
        #
        # `_server_specific_config` is the discriminator on purpose: it is built from the
        # non-default settings, so a key is present there only if the service really declared it.
        # `_server_specific_full_config` cannot answer the question -- `get_config` fills the
        # inherited copies in (config_read.py:205-210, which the per-service editor needs), so every
        # service looks there like it declared everything.
        drop_inherited_ports(filtered_config, self._server_specific_config.get(server, {}))

        filtered_config["NGINX_PREFIX"] = f"{join(self._target, server)}/"

        if "SERVER_NAME" not in filtered_config:
            filtered_config["SERVER_NAME"] = server

        return filtered_config

    def _service_configs(self) -> Dict[str, Dict[str, Any]]:
        """``{service: effective config}`` in SERVER_NAME order, the view each block renders with.

        Same merge as :meth:`_get_server_config` because it is the same question: what a server
        block actually sees. Non-multisite has a single block, which then owns all of its ports and
        renders exactly as it did before the ownership rule existed.
        """
        # Same fallback as :meth:`render` (:474) and the prefix build (:369). A different default
        # here would hand the reuseport election and the port unions a service list the renderer
        # never renders -- not reachable today, since every caller sets SERVER_NAME, and left
        # aligned so it stays that way.
        server_name = str(self._config.get("SERVER_NAME", "www.example.com")).strip()
        if self._config.get("MULTISITE", "no") != "yes":
            return {server_name: self._full_config} if server_name else {}
        return {
            server: self._get_server_config(server, self._global_only_full_config, self._server_specific_full_config.get(server, {}))
            for server in server_name.split()
        }

    def _render_global(self) -> None:
        """Render global templates."""
        global_start = perf_counter()

        self._write_config()
        templates = self._find_templates(
            [
                "global",
                "http",
                "stream",
                "default-server-http",
                # The Lua files init_by_lua loads for the server blocks: rendered once, shipped with the tree.
                "bw-lua",
            ]
        )

        template_vars = self._base_template_vars.copy()
        template_vars["all"] = self._full_config
        template_vars.update(self._config)
        # Derived, never settings: set after update() so no configuration key can shadow them.
        template_vars["ALL_HTTP_PORTS"] = self._all_http_ports
        template_vars["ALL_HTTPS_PORTS"] = self._all_https_ports
        # Derived the same way and for the same reason: `stream.conf` cannot compute these itself.
        template_vars["DEFAULT_SERVER_STREAM_PORTS_RENDER"] = self._default_server_stream_ports
        template_vars["DEFAULT_SERVER_STREAM_SSL_PORTS_RENDER"] = self._default_server_stream_ssl_ports

        default_server_vars = self._default_server_template_vars(template_vars)
        # `stream.conf` is an ordinary GLOBAL template, so it renders with `template_vars` and never
        # sees the reserved service's own values -- but the TLS parameters its default block prints
        # belong to the `ssl` plugin, which IS on the Default server page. Handed down derived, the
        # way the port lists above are, so the two halves of one page's settings cannot diverge.
        # The last fallback is the SETTING DEFAULT, never `""`. The scheduler renders from
        # `get_non_default_settings()` (`jobs/push-configs.py`), so a TLS parameter left at its
        # default is in neither dict above -- which is every deployment that has not opened the
        # Default server page. `""` there is not a weak default, it is a syntax error: the stream
        # block prints `ssl_protocols ;`, nginx refuses the whole configuration with
        # `[emerg] invalid number of arguments`, push-configs exits 2 and the fleet keeps the
        # configuration it had. `self._default_config` is the same dict
        # `create_custom_undefined_class` resolves an undefined name from, so this block and
        # `default-server-http.conf` -- which reaches these names as Jinja undefineds -- answer with
        # the same value instead of diverging on exactly the deployments that configured nothing.
        template_vars["DEFAULT_SERVER_TLS_RENDER"] = {
            key: default_server_vars.get(key, template_vars.get(key, self._default_config.get(key, ""))) for key in DEFAULT_SERVER_STREAM_TLS_SETTINGS
        }

        for template in templates:
            self._render_template(template, default_server_vars if self._is_default_server_template(template) else template_vars)
        logger.debug(f"Global rendering completed in {perf_counter() - global_start:.3f}s")

    @staticmethod
    def _is_default_server_template(template: str) -> bool:
        """Templates that render INTO the default server block.

        Two shapes, one block: the block itself (``default-server-http.conf``, a root template and
        therefore in the ``global`` category) and the plugin fragments it includes
        (``default-server-http/*.conf``).
        """
        return template == "default-server-http.conf" or template.startswith("default-server-http/")

    def _default_server_template_vars(self, global_vars: Dict[str, Any]) -> Dict[str, Any]:
        """The variables the default server block renders with.

        The default server used to be rendered from the GLOBAL configuration alone, so it had no
        certificate, error pages or headers of its own. It is now rendered from the reserved
        ``default-server`` pseudo-service's configuration -- the same merge every service block gets
        (:meth:`_get_server_config`), which is what makes its page in the UI mean anything.

        Falls back to the caller's global variables, unchanged, whenever the reserved service is not
        there: non-multisite, a database that predates the seeding, and every unit test that builds a
        Templator by hand. That fallback is the pre-existing behaviour byte for byte.

        The Jinja environment is the GLOBAL one, undefined class included: `create_custom_undefined_class`
        resolves an undefined name to its DEFAULT, and a setting's default is global whatever the
        context, so a per-service class would answer identically -- and `_render_template` keys its
        environment cache on one literal string shared with the per-server renders, so building a
        second class here would hand the wrong defaults to every service block.

        ``all`` deliberately stays the FULL global configuration rather than the per-service merge:
        ``has_variable(all, "USE_UI", "yes")`` (``core/ui/.../ui.conf:1``) scans every service's keys
        to decide whether the bootstrap UI belongs in the default server, and a per-service ``all``
        would only ever see the reserved row.
        """
        if self._config.get("MULTISITE", "no") != "yes" or DEFAULT_SERVER_ID not in self._server_specific_config:
            return global_vars

        config = self._get_server_config(DEFAULT_SERVER_ID, self._global_only_config, self._server_specific_config[DEFAULT_SERVER_ID])

        template_vars = self._base_template_vars.copy()
        template_vars["all"] = self._full_config
        template_vars.update(config)
        # Derived, never settings: set after update() so no configuration key can shadow them.
        template_vars["ALL_HTTP_PORTS"] = self._all_http_ports
        template_vars["ALL_HTTPS_PORTS"] = self._all_https_ports
        return template_vars

    def _render_server_batch(self, servers: List[str]) -> None:
        """Render templates for a batch of servers.

        Args:
            servers (List[str]): List of server names to render.
        """
        for server in servers:
            self._render_server(server)

    def _render_server(self, server: str) -> None:
        """Render templates for a specific server.

        Args:
            server (str): Server name.
        """
        templates = self._find_templates(
            [
                "modsec",
                "modsec-crs",
                "crs-plugins-before",
                "crs-plugins-after",
                "server-http",
                "server-stream",
            ]
        )

        subpath = None
        config = self._config.copy()
        full_config = self._full_config.copy()
        default_config = self._default_config.copy()
        if self._config.get("MULTISITE", "no") == "yes":
            subpath = server
            config = self._get_server_config(server, self._global_only_config, self._server_specific_config.get(server, {}))
            full_config = self._get_server_config(server, self._global_only_full_config, self._server_specific_full_config.get(server, {}))
            default_config = self._get_server_config(server, self._global_only_default_config, self._server_specific_default_config.get(server, {}))

        if full_config.get("SERVER_TYPE", "http") == "http" and full_config.get("USE_REVERSE_PROXY") == full_config.get("USE_PROXY_CACHE") == "yes":
            for key, host in full_config.items():
                if not key.startswith("REVERSE_PROXY_HOST") or host == "":
                    continue
                suffix = key[18:]
                if suffix and not suffix.startswith("_"):
                    continue
                setting = f"REVERSE_PROXY_BUFFERING{suffix}"
                if full_config.get(setting, "yes") == "no":
                    logger.warning(
                        f"Service {server}: {setting}=no with USE_PROXY_CACHE=yes; new responses are not cached while response buffering is off "
                        "unless the upstream enables response buffering."
                    )

        server_custom_undefined = create_custom_undefined_class(default_config)

        template_vars = self._base_template_vars.copy()
        template_vars["all"] = full_config
        template_vars.update(config)
        # Set AFTER update(config) on purpose: these are derived variables, never settings, and a
        # configuration key must not be able to shadow them.
        template_vars["global_config"] = self._global_only_full_config
        template_vars["STREAM_REUSEPORT_PORTS"] = self._stream_reuseport_ports.get(server, frozenset())

        for template in templates:
            name = basename(template) if any(template.endswith(root_conf) for root_conf in self._global_templates) else None
            self._render_template(template, template_vars, subpath=subpath, name=name, custom_undefined=server_custom_undefined)

    def _render_template(
        self,
        template: str,
        template_vars: Optional[Dict[str, Any]] = None,
        subpath: Optional[str] = None,
        name: Optional[str] = None,
        custom_undefined: Optional[Type[Undefined]] = None,
    ) -> None:
        """Render a single template.

        Args:
            template (str): Template name.
            subpath (Optional[str], optional): Subpath under the output directory. Defaults to None.
            config (Optional[Dict[str, Any]], optional): Configuration dictionary. Defaults to None.
            name (Optional[str], optional): Output file name. Defaults to None.
        """
        real_path = Path(self._output, subpath or "", name or template)
        try:
            if custom_undefined:
                cache_key = "server_env"
                if cache_key not in self._server_env_cache:
                    self._server_env_cache[cache_key] = (
                        Environment(  # nosec B701 - rendering NGINX config files (not HTML); HTML autoescape would corrupt valid NGINX syntax.
                            loader=self._jinja_env.loader,
                            lstrip_blocks=True,
                            trim_blocks=True,
                            keep_trailing_newline=True,
                            bytecode_cache=self._jinja_env.bytecode_cache,
                            auto_reload=False,
                            cache_size=-1,
                            undefined=custom_undefined,
                        )
                    )
                jinja_template = self._server_env_cache[cache_key].get_template(template)
            else:
                jinja_template = self._jinja_env.get_template(template)

            real_path.parent.mkdir(parents=True, exist_ok=True)

            rendered_content = jinja_template.render(template_vars)
            real_path.write_text(rendered_content)
        except Exception as e:
            logger.error(f"Error rendering template {template}: {e}")
            raise

    def _plugin_conf_contexts(self) -> frozenset:
        """The template contexts that render at least one ``*.conf`` file into every tree of a generation.

        The ModSecurity rules files ``include`` the ``modsec``, ``modsec-crs``, ``crs-plugins-before``
        and ``crs-plugins-after`` directories that plugins fill through ``confs/<context>/``. Whether
        such a directory will exist is decided here, from the templates this generation renders, and
        not by globbing ``/etc/nginx`` on the rendering host: that path is the INSTANCE's tree, and
        the host that renders (the worker, or any render into a private directory) either has none
        or has the previous generation's, so a glob there answers about another machine or another
        run. Every template of a context is rendered for every service whatever its content, so
        the answer does not depend on the render order either.

        Returns:
            frozenset: Context names, e.g. ``{"modsec", "modsec-crs"}``.
        """
        return frozenset(
            context
            for context, templates in self._categorized_templates.items()
            if context != "global" and any(not basename(template).startswith(".") and basename(template).endswith(".conf") for template in templates)
        )

    @staticmethod
    def is_custom_conf(path: str) -> bool:
        """Check if the path contains any .conf files.

        Args:
            path (str): Path to check.

        Returns:
            bool: True if .conf files are found, False otherwise.
        """
        # push-configs sends instances a completed copy of the custom configs folder: the files are looked for in that copy.
        copy = getenv("CUSTOM_CONFIGS_RENDER_PATH")
        if copy and path.startswith("/etc/bunkerweb/configs/"):
            path = path.replace("/etc/bunkerweb/configs", copy, 1)
        return bool(glob(join(path, "*.conf")))

    @staticmethod
    def has_variable(all_vars: Dict[str, Any], variable: str, value: Any) -> bool:
        """Check if the variable has the specified value.

        Args:
            all_vars (Dict[str, Any]): Configuration variables.
            variable (str): Variable name.
            value (Any): Value to check against.

        Returns:
            bool: True if the variable has the specified value, False otherwise.
        """
        if all_vars.get(variable) == value:
            return True
        elif all_vars.get("MULTISITE", "no") == "yes":
            server_names = all_vars.get("SERVER_NAME", "").strip().split()
            for server_name in server_names:
                if all_vars.get(f"{server_name}_{variable}") == value:
                    return True
        return False

    @staticmethod
    def has_service_with(all_vars: Dict[str, Any], conditions: Dict[str, Any]) -> bool:
        """Check if at least one service matches every condition at once.

        `has_variable` answers each setting independently over the whole fleet, so ANDing several of
        its calls mixes services: one service can satisfy a condition another one fails. A fleet-wide
        template that needs the conditions to hold together has to evaluate them service by service.

        Args:
            all_vars (Dict[str, Any]): Configuration variables.
            conditions (Dict[str, Any]): Setting names mapped to the value each one must have.

        Returns:
            bool: True if one service, or the global config in single-site mode, matches them all.
                A multisite fleet with no service yet yields False: the global values never stand in
                for a missing service here, unlike `has_variable`.
        """
        if all_vars.get("MULTISITE", "no") != "yes":
            return all(all_vars.get(setting) == value for setting, value in conditions.items())
        return any(
            all(all_vars.get(f"{server_name}_{setting}", all_vars.get(setting)) == value for setting, value in conditions.items())
            for server_name in all_vars.get("SERVER_NAME", "").strip().split()
        )

    @staticmethod
    def random(nb: int, characters: str = ascii_letters + digits) -> str:
        """Generate a random string of specified length.

        Args:
            nb (int): Length of the random string.
            characters (str, optional): Characters to choose from. Defaults to ascii_letters + digits.

        Returns:
            str: Random string.
        """
        return "".join(choice(characters) for _ in range(nb))

    @staticmethod
    def read_lines(file: str) -> List[str]:
        """Read lines from a file.

        Args:
            file (str): Path to the file.

        Returns:
            List[str]: List of lines, or empty list if file not found.
        """
        try:
            return Path(file).read_text().splitlines()
        except FileNotFoundError:
            return []
