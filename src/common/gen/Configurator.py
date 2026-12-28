#!/usr/bin/env python3

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import suppress
from copy import deepcopy
from functools import cache
from ipaddress import AddressValueError, IPv6Address
from json import loads
from logging import Logger
from os import getenv, listdir, sep
from os.path import join
from pathlib import Path
from re import ASCII, DOTALL, compile as re_compile, error as RegexError, search as re_search
from sys import path as sys_path
from typing import Any, Dict, Iterable, List, Literal, Optional, Set, Tuple, Union

if join(sep, "usr", "share", "bunkerweb", "utils") not in sys_path:
    sys_path.append(join(sep, "usr", "share", "bunkerweb", "utils"))

from env_file import make_key_predicate, parse_env_file  # type: ignore
from location_claims import colliding_template_slots  # type: ignore
from modsecurity_audit import validate_audit_log_settings  # type: ignore

from common_utils import (  # type: ignore
    bytes_hash,
    create_plugin_tar_gz,
    has_embedded_newline,
    normalize_check_value,
    normalize_list_value,
    normalize_select_value,
    split_templates,
    trim_scalar_value,
)

from ports import port_list_setting  # type: ignore
from resource_group_resolver import value_for_validation  # type: ignore
from unit_parser import normalize_unit  # type: ignore

# Manifest caps enforced identically by Python (Configurator.__validate_plugin) and Lua
# (helpers.load_plugin, src/bw/lua/bunkerweb/helpers.lua) : a plugin.json one side refuses must be
# refused by the other too, with the same field named, or the "loads in Lua while dropped from the
# generated configuration" split-brain (PX-A §2.2) comes right back. Lua cannot import this file,
# so any change here must be mirrored by hand in helpers.load_plugin. Measured in UTF-8 BYTES on
# both sides (Lua's ``#`` is byte length ; Python matches with ``len(value.encode())``), never
# `len()`/characters alone -- a multi-byte character must cost the same on both sides.
MANIFEST_CAPS = {
    "plugin_id_max": 64,
    "name_max": 128,
    "description_max": 256,
    "setting_id_max": 256,
    "setting_default_max": 4096,
    "setting_help_max": 512,
    "setting_label_max": 256,
    "setting_regex_max": 1024,
}


# How many unknown constraint keys a refusal names before the rest become "and N more".
# KEEP IN SYNC with MAX_UNKNOWN_ORDER_WARNINGS in src/bw/lua/bunkerweb/helpers.lua.
_MAX_SHOWN_ORDER_KEYS = 5

# Control bytes in a value a refusal quotes: a log line is written verbatim, so a newline would
# forge a second one. Mirrored by the %c substitution in helpers.shown_order_value.
_CONTROL_RX = re_compile(r"[\x00-\x1f\x7f]")


def _byte_len(value: str) -> int:
    """UTF-8 byte length -- matches Lua's ``#`` operator, unlike ``len()`` on a str."""
    return len(value.encode("utf-8"))


def _shown_order_value(value: str) -> str:
    """Bound a manifest-supplied value before a refusal quotes it into the log.

    The offending entry, the phase name and an unknown constraint key are all unbounded -- the
    64-byte cap is precisely the check a refused one failed -- and each refusal becomes one
    error.log line per configuration load. Mirrored by ``shown_order_value`` in
    src/bw/lua/bunkerweb/helpers.lua."""
    # Cut before escaping: the value can be megabytes long and the tail is dropped anyway.
    text = _CONTROL_RX.sub("?", value[:64])
    return text + "... (truncated)" if len(value) > 64 else text


class Configurator:
    def __init__(
        self,
        settings: str,
        core: str,
        external_plugins: Union[str, List[Dict[str, str]]],
        pro_plugins: Union[str, List[Dict[str, str]]],
        variables: Union[str, Dict[str, str]],
        logger: Logger,
        registered_plugin_ids: Iterable[str] = (),
    ):
        self.__logger = logger
        self.__registered_plugin_ids = frozenset(registered_plugin_ids)
        self.__ignore_regex_check = getenv("IGNORE_REGEX_CHECK", "no").lower() == "yes"
        # id/version/stream/setting shape below is mirrored by hand in helpers.load_plugin (Lua) --
        # see MANIFEST_CAPS above this class for why. re.ASCII + \Z (not $) so these agree with
        # Lua's %w/%d (ASCII-only) and strict end-of-string match : plain $ lets a trailing
        # newline slip through, and \w/\d are Unicode-aware by default, so an id/version/setting-id
        # Python would accept but Lua's load_plugin would refuse (or vice-versa) is closed here
        # rather than by loosening the Lua side.
        self.__plugin_id_rx = re_compile(rf"^[\w.-]{{1,{MANIFEST_CAPS['plugin_id_max']}}}\Z", ASCII)
        self.__plugin_version_rx = re_compile(r"^\d+\.\d+(\.\d+)?\Z", ASCII)
        self.__setting_id_rx = re_compile(rf"^[A-Z0-9_]{{1,{MANIFEST_CAPS['setting_id_max']}}}\Z", ASCII)
        self.__name_rx = re_compile(r"^[\w.-]{1,128}$")
        self.__job_file_rx = re_compile(r"^[\w./-]{1,256}$")
        # Plugin API/DB extension manifest validation (1.7): module paths are .py files
        # inside the plugin dir (no traversal, no leading slash). The table prefix, if
        # declared, must equal the id-derived ``bw_<sanitized_id>_`` (checked inline).
        self.__ext_module_rx = re_compile(r"^[\w][\w/-]{0,254}\.py$")

        # Pre-compile sets for O(1) membership testing
        self.__mandatory_plugin_keys = frozenset(("id", "name", "description", "version", "stream", "settings"))
        self.__mandatory_setting_keys = frozenset(("context", "default", "help", "id", "label", "regex", "type"))
        self.__mandatory_job_keys = frozenset(("name", "file", "every", "reload"))
        # Closed on purpose. A job key is only honoured if a reader knows it, so a typo like
        # "regenrate" used to be accepted and silently ignored -- exactly the class of defect the
        # `regenerate` flag exists to close. Adding a key here means adding a reader for it.
        self.__allowed_job_keys = frozenset(("name", "file", "every", "reload", "async", "regenerate"))
        self.__valid_stream_values = frozenset(("yes", "no", "partial"))
        # Phase names a plugin may order itself in. KEEP IN SYNC with utils.get_phases()
        # (src/bw/lua/bunkerweb/utils.lua) plus the ``headers`` alias order.json already uses;
        # the Lua side resolves the alias the same way (helpers.order_plugins).
        self.__valid_order_phases = frozenset(
            (
                "init",
                "init_worker",
                "set",
                "rewrite",
                "access",
                "content",
                "ssl_client_hello",
                "ssl_client_hello_default",
                "ssl_certificate",
                "ssl_certificate_default",
                "header",
                "headers",
                "log",
                "preread",
                "log_stream",
                "log_default",
                "timer",
                "init_workers",
            )
        )
        self.__valid_order_keys = frozenset(("before", "after"))
        self.__valid_contexts = frozenset(("global", "multisite"))
        self.__valid_setting_types = frozenset(("password", "text", "number", "file", "check", "select", "multiselect", "multivalue", "size", "duration"))
        self.__valid_job_every_values = frozenset(("once", "minute", "hour", "day", "week"))

        # Pre-compile regex patterns cache
        self.__compiled_regexes = {}

        # Pre-defined exclusion sets for config processing
        self.__excluded_prefixes = ("_", "PYTHON", "KUBERNETES_", "SVC_", "LB_", "SUPERVISOR_")
        self.__excluded_vars = frozenset(
            {
                "DOCKER_HOST",
                "SLAVE_MODE",
                "MASTER_MODE",
                "CUSTOM_LOG_LEVEL",
                "HEALTHCHECK_INTERVAL",
                "DATABASE_RETRY_TIMEOUT",
                "RELOAD_MIN_TIMEOUT",
                "DISABLE_CONFIGURATION_TESTING",
                "IGNORE_FAIL_SENDING_CONFIG",
                "GPG_KEY",
                "HOME",
                "HOSTNAME",
                "LANG",
                "PATH",
                "NGINX_VERSION",
                "NJS_VERSION",
                "PKG_RELEASE",
                "PWD",
                "SHLVL",
                "SERVER_SOFTWARE",
                "NAMESPACE",
                "TZ",
                "DYNPKG_RELEASE",
                "OLDPWD",
                "SERVICE_SCHEDULER",
                "SERVICE_UI",
                "SERVICE_API",
                "IGNORE_REGEX_CHECK",
                "CROWDSEC_DISABLE_PARSERS",
                "DISABLE_ONLINE_API",
                "CROWDSEC_EXTRA_COLLECTIONS",
                "HIDE_SERVICE_LOGS",
                "LOG_TYPES",
                "LOG_FILE_PATH",
                "LOG_SYSLOG_ADDRESS",
                "LOG_SYSLOG_TAG",
            }
        )

        self.__settings = self.__load_settings(Path(settings))
        self.__core_plugins = []
        self.__load_plugins(Path(core))

        if isinstance(external_plugins, str):
            self.__external_plugins = []
            self.__load_plugins(Path(external_plugins), "external")
        else:
            self.__external_plugins = external_plugins

        if isinstance(pro_plugins, str):
            self.__pro_plugins = []
            self.__load_plugins(Path(pro_plugins), "pro")
        else:
            self.__pro_plugins = pro_plugins

        if isinstance(variables, str):
            self.__variables = self.__load_variables(Path(variables))
        else:
            self.__variables = variables

        self.__multisite = normalize_check_value(self.__variables.get("MULTISITE", "no")) == "yes"
        self.__servers = self.__map_servers()

        # Raw variables/environ keys that passed __check_var during the last get_config()
        # call (service-prefixed and suffixed forms included, default fills excluded).
        self.explicit_keys: Set[str] = set()

    def get_settings(self) -> Dict[str, str]:
        return self.__settings.copy()

    def get_plugins(self, _type: Literal["core", "external", "pro"]) -> List[Dict[str, str]]:
        if _type == "core":
            return deepcopy(self.__core_plugins)
        elif _type == "external":
            return deepcopy(self.__external_plugins)
        elif _type == "pro":
            return deepcopy(self.__pro_plugins)
        return []

    @cache
    def get_plugins_settings(self, _type: Literal["core", "external", "pro"]) -> Dict[str, str]:
        return {k: v for plugin in self.get_plugins(_type) for k, v in plugin.get("settings", {}).items()}

    def validate_manual_plugin(self, plugin: Dict[str, Any], others: Iterable[Dict[str, Any]] = ()) -> Tuple[bool, str]:
        """Validate a hand-mounted ``plugin.json`` the way the scheduler is about to store it.

        ``__validate_plugin`` plus what the database needs on top: a setting is stored under its key
        (primary key) and its ``id`` field (unique ``name``), so a key or an ``id`` that another
        plugin already holds, or that the plugin repeats, fails the whole save with a bare
        ``1062 Duplicate entry`` and the plugin is gone. ``others`` are the plugins already known
        (core and the global settings are always checked); a plugin never conflicts with itself.
        """
        plugin = deepcopy(plugin)
        valid, message = self.__validate_plugin(plugin)
        if not valid:
            return valid, message
        return self.__check_setting_ids(plugin, others)

    def __check_setting_ids(self, plugin: Dict[str, Any], others: Iterable[Dict[str, Any]]) -> Tuple[bool, str]:
        """Setting key / ``id`` uniqueness of a manifest ``__validate_plugin`` already accepted."""
        pid = plugin["id"]
        key_owners: Dict[str, str] = {}
        id_owners: Dict[str, Tuple[str, str]] = {}
        for other in ({"id": "general", "settings": self.__settings}, *self.__core_plugins, *others):
            if other.get("id") == pid or not isinstance(other.get("settings"), dict):
                continue
            for key, data in other["settings"].items():
                key_owners.setdefault(key, other["id"])
                if isinstance(data, dict) and isinstance(data.get("id"), str):
                    id_owners.setdefault(data["id"], (key, other["id"]))

        own_ids: Dict[str, str] = {}
        for key, data in plugin["settings"].items():
            setting_id = data["id"]
            if not isinstance(setting_id, str):
                return False, f"id of setting {key} of plugin {pid} must be a string"
            if key in key_owners:
                return False, f"setting {key} of plugin {pid} is already declared by plugin {key_owners[key]}"
            if setting_id in own_ids:
                return False, f"id {setting_id!r} is used by both settings {own_ids[setting_id]} and {key} of plugin {pid}, each setting needs its own"
            if setting_id in id_owners:
                other_key, other_plugin = id_owners[setting_id]
                return False, f"id {setting_id!r} of setting {key} of plugin {pid} is already used by setting {other_key} of plugin {other_plugin}"
            own_ids[setting_id] = key
        return True, "ok"

    @staticmethod
    def _redact_value(value: str) -> str:
        """Return a redacted summary safe for log output.

        The Configurator emits a WARN line for every unknown environment variable
        ("Ignoring variable X : ..."). Because the variable is unknown, its type
        is also unknown — it may carry a DNS API token, ACME EAB key, or other
        credential that the operator dropped into the env (e.g. via `env_file`
        in docker compose). Printing the raw value to syslog / docker logs /
        downstream log shippers leaks the secret.

        We log only the length so the operator can still spot empty-vs-set
        misconfigurations. Empty strings stay empty (helpful for typos).
        """
        if not value:
            return "''"
        return f"'<redacted, length={len(value)}>'"

    @cache
    def __map_servers(self) -> Dict[str, List[str]]:
        if not self.__multisite or "SERVER_NAME" not in self.__variables:
            return {}

        servers = {}
        server_regex = self.__get_compiled_regex(self.__settings["SERVER_NAME"]["regex"])
        if not server_regex:
            return {}

        # Split once and filter empty strings
        server_names = [s for s in self.__variables["SERVER_NAME"].split() if s]

        for server_name in server_names:
            if not self.__ignore_regex_check and not server_regex.search(server_name):
                self.__logger.warning(f"Ignoring server name {server_name} because regex is not valid")
                continue

            # Use get() with default instead of 'in' check
            server_name_var = f"{server_name}_SERVER_NAME"
            names_str = self.__variables.get(server_name_var, server_name).strip()

            if names_str == server_name:
                servers[server_name] = [server_name]
            elif not self.__ignore_regex_check and not server_regex.search(names_str):
                self.__logger.warning(f"Ignoring {server_name_var} because regex is not valid")
                servers[server_name] = [server_name]
            else:
                servers[server_name] = [n for n in names_str.split() if n]

        return servers

    def __load_settings(self, path: Path) -> Dict[str, str]:
        return loads(path.read_text())

    def __load_plugins(self, path: Path, _type: Literal["core", "external", "pro"] = "core"):
        plugin_files = list(path.glob("*/plugin.json"))

        # Use optimal number of threads for I/O operations
        max_workers = min(len(plugin_files), 4) if plugin_files else 1

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_file = {executor.submit(self.__load_plugin, file, _type): file for file in plugin_files}

            # Process completed futures as they finish
            for future in as_completed(future_to_file):
                file = future_to_file[future]
                try:
                    self.__logger.debug(f"Loading {_type} plugin {file}")
                    future.result()
                except Exception as e:
                    self.__logger.error(f"Failed to load plugin {file}: {e}")

        if _type != "core":
            self.__drop_conflicting_plugins(_type)

        count = len(plugin_files)
        self.__logger.info(f"Computed {count} {_type} plugin{'s' if count > 1 else ''}")

    def __drop_conflicting_plugins(self, _type: Literal["external", "pro"]):
        """Refuse the loaded plugins whose setting keys or ids another plugin already holds.

        The database stores a setting under its key and a unique ``id``, so two plugins sharing either
        make every ``init_tables`` fail with a bare duplicate-key error and nothing is saved. The files
        are loaded concurrently, hence the sort: the plugin refused must not depend on which thread won.
        Core always wins, then registered plugins, then external over pro, then the lower plugin id.
        """
        loaded = self.__pro_plugins if _type == "pro" else self.__external_plugins
        accepted = self.__external_plugins if _type == "pro" else []
        # A registered pro plugin must also beat a new external plugin loaded in the earlier pass.
        if _type == "pro" and any(plugin["id"] in self.__registered_plugin_ids for plugin in loaded):
            loaded = [*self.__external_plugins, *loaded]
            accepted = []
        for plugin in sorted(loaded, key=lambda plugin: (plugin["id"] not in self.__registered_plugin_ids, plugin.get("type") == "pro", plugin["id"])):
            valid, message = self.__check_setting_ids(plugin, accepted)
            if valid:
                accepted = [*accepted, plugin]
                continue
            plugin_type = plugin.get("type", _type)
            self.__logger.error(f"Refusing {plugin_type} plugin {plugin['id']} : {message}")
            (self.__pro_plugins if plugin_type == "pro" else self.__external_plugins).remove(plugin)

    def __load_plugin(self, file: Path, _type: Literal["core", "external", "pro"] = "core"):
        try:
            data = self.__load_settings(file)

            resp, msg = self.__validate_plugin(data)
            if not resp:
                # ERROR, not WARNING : a refused manifest must be as loud here as it is in
                # helpers.load_plugin (Lua) -- see MANIFEST_CAPS. The whole plugin is dropped from
                # the generated configuration and the DB, so a WARNING buried in the scheduler log
                # let this go unnoticed (PX-A §2.2).
                self.__logger.error(f"Refusing {_type} plugin {file} ({data.get('id', 'unknown')}) : {msg}")
                return

            data["page"] = "ui" in listdir(file.parent)

            if _type != "core":
                plugin_content = create_plugin_tar_gz(file.parent, arc_root=file.parent.name)
                checksum = bytes_hash(plugin_content, algorithm="sha256")
                value = plugin_content.getvalue()

                data.update({"type": _type, "method": "manual", "data": value, "checksum": checksum})

                if _type == "pro":
                    self.__pro_plugins.append(data)
                else:
                    self.__external_plugins.append(data)
                self.__logger.debug(f"Loaded {_type} plugin {file} with {len(data.get('settings', {}))} setting(s)")
                return
            self.__core_plugins.append(data)
            self.__logger.debug(f"Loaded core plugin {file} with {len(data.get('settings', {}))} setting(s)")
        except BaseException as e:
            self.__logger.debug(f"Exception details: {e}", exc_info=True)
            self.__logger.error(f"Exception while loading JSON from {file} : {e}")

    def __setting_names(self) -> Tuple[Set[str], Set[str]]:
        """Every known setting name, and the subset whose value can span several lines."""
        known: Set[str] = set()
        multiline: Set[str] = set()
        for settings in (self.__settings, self.get_plugins_settings("core"), self.get_plugins_settings("external"), self.get_plugins_settings("pro")):
            for name, data in settings.items():
                known.add(name)
                if isinstance(data, dict) and data.get("type") == "file":
                    multiline.add(name)
        return known, multiline

    def __load_variables(self, path: Path) -> Dict[str, str]:
        try:
            # Split on physical lines and a PEM certificate arrives truncated to its
            # "-----BEGIN CERTIFICATE-----" line, which get_config() then hands to
            # save_config() as the operator's declared value.
            known, multiline = self.__setting_names()
            return parse_env_file(path, make_key_predicate(multiline), make_key_predicate(known))
        except Exception as e:
            self.__logger.error(f"Failed to load variables from {path}: {e}")
            return {}

    def get_config(self, db=None, *, first_run: bool = False) -> Dict[str, str]:
        # Supplement server list from database Services table.
        # This ensures autoconf-managed services are recognized even when
        # SERVER_NAME in the variables hasn't been updated yet (startup timing).
        # Drafts are excluded so a half-configured service can never leak into
        # the generated config and produce a server block.
        if db and self.__multisite:
            with suppress(Exception):
                for service in db.get_services(with_drafts=False):
                    server_id = service.get("id", "")
                    if server_id and server_id not in self.__servers:
                        self.__servers[server_id] = [server_id]

        # Reject known audit candidates before regex fallbacks, including DB-supplemented service scopes.
        audit_variables = self.__variables | {"SERVER_NAME": " ".join(self.__servers)} if self.__multisite else self.__variables
        validate_audit_log_settings(audit_variables, partial=True)

        config = {}
        template = self.__variables.get("USE_TEMPLATE", "")

        # Extract default settings
        default_settings = [
            self.get_settings(),
            self.get_plugins_settings("core"),
            self.get_plugins_settings("external"),
            self.get_plugins_settings("pro"),
        ]

        if not default_settings[0]:
            self.__logger.error("No settings found, exiting")
            exit(1)
        elif not default_settings[1]:
            self.__logger.error("No core plugins found, exiting")
            exit(1)

        # Extract template overridden settings. USE_TEMPLATE is an ORDERED LIST: layers apply
        # left to right, a later one overrides an earlier one.
        template_settings = {}
        if template and db:
            template_settings = self.__resolve_template_settings(db, template, "the global settings")

        for settings in default_settings:
            for setting, data in settings.items():
                config[setting] = template_settings.get(setting, data["default"])

        # What a template supplies, in the global view and in each service's.
        template_keys = {setting for setting in config if setting in template_settings}

        # Override with variables
        self.explicit_keys = set()
        for variable, value in self.__variables.items():
            # Use optimized exclusion checks
            if variable.startswith(self.__excluded_prefixes) or variable in self.__excluded_vars or "CUSTOM_CONF" in variable:
                continue

            ret, err, canonical_value = self.__check_var(variable)
            if ret:
                config[variable] = canonical_value
                self.explicit_keys.add(variable)
            elif variable == "SERVER_NAME":
                self.__logger.critical(f"Invalid SERVER_NAME (check for duplicates or invalid characters) : {err} - {value=!r}")
                exit(1)
            elif (
                not first_run
                or variable in self.get_settings()
                or variable in self.get_plugins_settings("core")
                or not self.__variables.get("EXTERNAL_PLUGIN_URLS")
            ) or variable == "KUBERNETES_MODE":
                # Redact the value: unknown variables may carry secrets dropped via env_file
                # (DNS API tokens, ACME EAB keys, etc.). Logging the raw value would leak them
                # into syslog / docker logs / log shippers downstream.
                self.__logger.warning(f"Ignoring variable {variable} : {err} - value={self._redact_value(value)}")

        self.__warn_non_canonical_ipv6_names(config)
        template_keys -= self.explicit_keys

        # Expand variables to each sites if MULTISITE=yes and if not present
        if config.get("MULTISITE", "no") == "yes":
            for server_name in config["SERVER_NAME"].strip().split():
                server_name = server_name.strip()
                if not server_name:
                    continue

                service_template = config.get(f"{server_name}_USE_TEMPLATE", template)
                service_template_settings = {}
                # Compare the canonical LISTS, not the raw strings: "low high" and "low  high"
                # are the same overlay and must not cost a second resolution, while "low high"
                # and "high low" are genuinely different and must.
                if split_templates(service_template) != split_templates(template) and db:
                    service_template_settings = self.__resolve_template_settings(db, service_template, f"service {server_name}")

                for settings in default_settings:
                    for setting, data in settings.items():
                        if data["context"] == "global":
                            continue

                        key = f"{server_name}_{setting}"
                        if key not in config:
                            if setting == "SERVER_NAME":
                                config[key] = server_name
                            elif port_list_setting(setting):
                                # NOT inherited, on purpose. A listen port is the one setting whose
                                # per-service presence MEANS something: a service that declares any
                                # member of the list replaces the whole inherited list rather than
                                # adding to it (conception §2.2), and the renderer decides that by
                                # asking whether the key is there at all
                                # (Templator._get_server_config -> ports.drop_inherited_ports).
                                # Materialising an inherited copy here would make every service look
                                # like it had declared one -- and it would be PERSISTED as such,
                                # since the scheduler saves this config back, so the database path
                                # would then read a declaration the operator never made.
                                # A template supplying the port IS a declaration, and lands here.
                                if setting in service_template_settings:
                                    config[key] = service_template_settings[setting]
                            elif setting in config:
                                config[key] = service_template_settings.get(setting, config[setting])
                                if setting in service_template_settings or (not service_template_settings and setting in template_keys):
                                    template_keys.add(key)

        if db and template_keys:
            self.__drop_colliding_template_slots(config, default_settings, template_keys)

        # The listen-port report used to run here. It moved to `Templator.__init__`
        # (`_report_port_issues`): this method is only reached on the environment path, and the
        # scheduler renders straight from the database without ever constructing a Configurator --
        # so the fleet that can actually declare per-service ports got no report at all. Templator
        # is the one object both paths build, and it holds the merged per-service views the check
        # needs (`_service_configs`, after `drop_inherited_ports`).

        validate_audit_log_settings(config)
        return config

    def __drop_colliding_template_slots(self, config: Dict[str, str], default_settings: List[Dict[str, Any]], template_keys: Set[str]) -> None:
        """Reset the template slots that claim a location the variables already serve (``colliding_template_slots``)."""
        schema = {setting: data for settings in default_settings for setting, data in settings.items()}
        multisite = config.get("MULTISITE", "no") == "yes"
        reset = colliding_template_slots(
            config,
            config["SERVER_NAME"].split() if multisite else [],
            template_keys,
            self.explicit_keys,
            {setting: data.get("multiple") for setting, data in schema.items()},
        )
        for key, (setting, _) in reset.items():
            config[key] = schema[setting]["default"]

    def __warn_non_canonical_ipv6_names(self, config: Dict[str, str]) -> None:
        """Warn about an IPv6 server name that is not written the way a client sends it.

        A client sends the compressed lowercase form in its Host header, so another spelling of the
        same address never matches. The value is kept: dropping the global SERVER_NAME would remove
        every service.
        """
        names = {
            name
            for variable, value in config.items()
            if variable == "SERVER_NAME" or variable.endswith("_SERVER_NAME")
            for name in value.split()
            if ":" in name
        }
        for name in sorted(names):
            try:
                canonical = IPv6Address(name).compressed
            except AddressValueError:
                self.__logger.warning(f"Server name {name} looks like an IPv6 address but is not a valid one, it will never match a Host header")
                continue
            if canonical != name:
                self.__logger.warning(
                    f"Server name {name} is not written in its canonical form, use {canonical}: another spelling never matches the Host header"
                )

    def __check_var(self, variable: str) -> Tuple[bool, str, str]:
        value = self.__variables[variable]
        # MULTISITE=no
        if not self.__multisite:
            where, real_var = self.__find_var(variable)
            if not where:
                return False, f"variable name {variable} doesn't exist", value

            # Canonicalize the value to its stored form (boolean aliases -> yes/no,
            # size/duration -> NGINX unit form, list items trimmed) before the regex.
            ok, value = self.__normalize_value(where[real_var], value)
            if not ok and not self.__ignore_regex_check:
                return (False, f"value isn't a valid {where[real_var]['type']}", value)

            if has_embedded_newline(value, where[real_var].get("type")):
                return False, f"value of {variable} contains a newline", value

            try:
                regex_flags = DOTALL if where[real_var].get("type") == "file" else 0
                if not self.__ignore_regex_check and re_search(where[real_var]["regex"], value_for_validation(real_var, value), regex_flags) is None:
                    return (False, f"value doesn't match regex {where[real_var]['regex']}", value)
            except RegexError:
                self.__logger.warning(f"Invalid regex for {variable} : {where[real_var]['regex']}, ignoring regex check")

            return True, "ok", value
        # MULTISITE=yes
        prefixed, real_var = self.__var_is_prefixed(variable)
        where, real_var = self.__find_var(real_var)
        if not where:
            return False, f"variable name {variable} doesn't exist", value
        elif prefixed and where[real_var]["context"] != "multisite":
            return False, f"context of {variable} isn't multisite", value
        # Only the global SERVER_NAME may be empty (no service yet, QAR Q4): a service always needs a
        # name, and an empty one renders `server_name ;`, which makes nginx refuse the whole configuration.
        # Refused here, the service keeps the id it is named by (see `get_config`).
        elif prefixed and real_var == "SERVER_NAME" and not value.strip():
            return False, f"{variable} can't be empty", value

        ok, value = self.__normalize_value(where[real_var], value)
        if not ok and not self.__ignore_regex_check:
            return (False, f"value isn't a valid {where[real_var]['type']}", value)

        if has_embedded_newline(value, where[real_var].get("type")):
            return False, f"value of {variable} contains a newline", value

        try:
            regex_flags = DOTALL if where[real_var].get("type") == "file" else 0
            if not self.__ignore_regex_check and re_search(where[real_var]["regex"], value_for_validation(real_var, value), regex_flags) is None:
                return (False, f"value doesn't match regex {where[real_var]['regex']}", value)
        except RegexError:
            self.__logger.warning(f"Invalid regex for {variable} : {where[real_var]['regex']}, ignoring regex check")

        return True, "ok", value

    def __normalize_value(self, setting_schema: Dict[str, Any], value: Any) -> Tuple[bool, Any]:
        """Canonicalize a value to its stored form before regex validation, by type, and
        report validity. Returns ``(ok, value)``:
        - check -> (True, yes/no); list -> (True, trimmed items); other -> (True, value)
          (their content is still gated by the regex afterwards).
        - size/duration -> the parser is AUTHORITATIVE: a valid value returns
          ``(True, canonical NGINX form)``; an invalid one returns ``(False, value)``.
          The regex cannot encode NGINX's unit-order rule, so it must not be the fallback
          gate for these types."""
        stype = setting_schema.get("type")
        value = trim_scalar_value(stype, value)
        if stype == "check":
            return True, normalize_check_value(value)
        if stype in ("size", "duration"):
            canonical = normalize_unit(stype, value)
            if canonical is None:
                return False, value
            return True, canonical
        case_insensitive = setting_schema.get("case_insensitive", False)
        if stype == "select":
            return True, normalize_select_value(value, setting_schema.get("select", []), case_insensitive=case_insensitive)
        if stype in ("multiselect", "multivalue"):
            separator = setting_schema.get("separator", " ")
            value = normalize_list_value(value, separator)
            if stype == "multiselect":
                options = [o.get("value", "") for o in setting_schema.get("multiselect", []) if isinstance(o, dict)]
                value = normalize_select_value(value, options, multi=True, separator=separator, case_insensitive=case_insensitive)
            return True, value
        return True, value

    def __resolve_template_settings(self, db, raw_value: str, scope: str) -> Dict[str, Any]:
        """Merged overlay of a raw ``USE_TEMPLATE`` value, reporting layers that do not exist.

        An unknown id used to be silent: ``get_template_settings`` returns ``{}`` for a typo and
        for a settings-less template alike, and this method logged "Using template X" BEFORE
        resolving, so the log asserted the opposite of what happened. With one template a typo
        merely meant "no template"; with a list it drops one layer out of N, which is far harder
        to notice -- hence the explicit per-position report.

        Warn and continue, never ``exit(1)``: this runs on the boot path, and refusing to
        generate over a cosmetic typo would take a whole fleet down. That matches how every
        other unrecognised variable is handled here.
        """
        settings, unknown = db.resolve_template_settings(raw_value)
        template_ids = split_templates(raw_value)
        self.__logger.info(f"Using template{'s' if len(template_ids) > 1 else ''} {' '.join(template_ids)} for {scope}")
        # Enumerate the declared list rather than walking `unknown`: `.index()` would report the
        # FIRST occurrence for every repeat, so "hgh low hgh" would blame position 1 twice.
        unknown_ids = set(unknown)
        for position, template_id in enumerate(template_ids, start=1):
            if template_id in unknown_ids:
                self.__logger.warning(f'Unknown template "{template_id}" at position {position} of USE_TEMPLATE for {scope} - layer skipped')
        return settings

    def __find_var(self, variable: str) -> Tuple[Optional[Dict[str, str]], str]:
        targets = [
            self.get_settings(),
            self.get_plugins_settings("core"),
            self.get_plugins_settings("external"),
            self.get_plugins_settings("pro"),
        ]
        for target in targets:
            if variable in target:
                return target, variable
            for real_var, settings in target.items():
                if "multiple" in settings and re_search(f"^{real_var}_[0-9]+$", variable):
                    return target, real_var
        return None, variable

    def __var_is_prefixed(self, variable: str) -> Tuple[bool, str]:
        for server in self.__servers:
            if variable.startswith(f"{server}_"):
                return True, variable.replace(f"{server}_", "", 1)
        return False, variable

    def __validate_plugin(self, plugin: dict) -> Tuple[bool, str]:
        if not all(key in plugin for key in self.__mandatory_plugin_keys):
            return (False, f"Missing mandatory keys for plugin {plugin.get('id', 'unknown')} (id, name, description, version, stream, settings)")

        # Type guards mirror helpers.load_plugin (Lua) : a non-string field must be REFUSED with
        # the field named, not surface as a bare exception message from `except BaseException` in
        # __load_plugin -- that already stops the plugin loading (same verdict) but breaks the
        # "same field named" half of the contract.
        if not isinstance(plugin["id"], str):
            return (False, f"id of plugin {plugin['id']!r} must be a string")
        elif not self.__plugin_id_rx.match(plugin["id"]):
            return (False, f"id of plugin {plugin['id']!r} is invalid, must match ^[\\w.-]{{1,64}}$")
        elif not isinstance(plugin["name"], str):
            return (False, f"name of plugin {plugin['id']} must be a string")
        elif _byte_len(plugin["name"]) > MANIFEST_CAPS["name_max"]:
            return (False, f"name of plugin {plugin['id']} is {_byte_len(plugin['name'])} bytes, max {MANIFEST_CAPS['name_max']}")
        elif not isinstance(plugin["description"], str):
            return (False, f"description of plugin {plugin['id']} must be a string")
        elif _byte_len(plugin["description"]) > MANIFEST_CAPS["description_max"]:
            return (False, f"description of plugin {plugin['id']} is {_byte_len(plugin['description'])} bytes, max {MANIFEST_CAPS['description_max']}")
        elif not isinstance(plugin["version"], str):
            return (False, f"version of plugin {plugin['id']} must be a string")
        elif not self.__plugin_version_rx.match(plugin["version"]):
            return (False, f"version of plugin {plugin['id']} is {plugin['version']!r}, must match ^\\d+\\.\\d+(\\.\\d+)?$")
        elif plugin["stream"] not in self.__valid_stream_values:
            return (False, f"stream of plugin {plugin['id']} is {plugin['stream']!r}, must be one of {', '.join(sorted(self.__valid_stream_values))}")
        elif not isinstance(plugin["settings"], dict):
            return (False, f"settings of plugin {plugin['id']} must be an object")

        for setting, data in plugin["settings"].items():
            if not isinstance(data, dict):
                return (False, f"setting {setting} of plugin {plugin['id']} must be an object")

            missing_setting_keys = sorted(self.__mandatory_setting_keys - data.keys())
            if missing_setting_keys:
                return (
                    False,
                    f"setting {setting} of plugin {plugin['id']} is missing key(s) {', '.join(missing_setting_keys)}, "
                    f"must have {', '.join(sorted(self.__mandatory_setting_keys))}",
                )

            if not self.__setting_id_rx.match(setting):
                return (False, f"id of setting {setting} of plugin {plugin['id']} is invalid, must match ^[A-Z0-9_]{{1,256}}$")
            elif data["context"] not in self.__valid_contexts:
                return (
                    False,
                    f"context of setting {setting} of plugin {plugin['id']} is {data['context']!r}, must be one of {', '.join(sorted(self.__valid_contexts))}",
                )
            elif not isinstance(data["default"], str):
                return (False, f"default of setting {setting} of plugin {plugin['id']} must be a string")
            elif _byte_len(data["default"]) > MANIFEST_CAPS["setting_default_max"]:
                return (
                    False,
                    f"default of setting {setting} of plugin {plugin['id']} is {_byte_len(data['default'])} bytes, max {MANIFEST_CAPS['setting_default_max']}",
                )
            elif not isinstance(data["help"], str):
                return (False, f"help of setting {setting} of plugin {plugin['id']} must be a string")
            elif _byte_len(data["help"]) > MANIFEST_CAPS["setting_help_max"]:
                return (
                    False,
                    f"help of setting {setting} of plugin {plugin['id']} is {_byte_len(data['help'])} bytes, max {MANIFEST_CAPS['setting_help_max']}",
                )
            elif not isinstance(data["label"], str):
                return (False, f"label of setting {setting} of plugin {plugin['id']} must be a string")
            elif _byte_len(data["label"]) > MANIFEST_CAPS["setting_label_max"]:
                return (
                    False,
                    f"label of setting {setting} of plugin {plugin['id']} is {_byte_len(data['label'])} bytes, max {MANIFEST_CAPS['setting_label_max']}",
                )
            elif not isinstance(data["regex"], str):
                return (False, f"regex of setting {setting} of plugin {plugin['id']} must be a string")
            elif _byte_len(data["regex"]) > MANIFEST_CAPS["setting_regex_max"]:
                return (
                    False,
                    f"regex of setting {setting} of plugin {plugin['id']} is {_byte_len(data['regex'])} bytes, max {MANIFEST_CAPS['setting_regex_max']}",
                )
            elif data["type"] not in self.__valid_setting_types:
                return (
                    False,
                    f"type of setting {setting} of plugin {plugin['id']} is {data['type']!r}, must be one of {', '.join(sorted(self.__valid_setting_types))}",
                )

            if "multiple" in data:
                if not self.__name_rx.match(data["multiple"]):
                    return (
                        False,
                        f"Invalid multiple for setting {setting} in plugin {plugin['id']} (Can only contain numbers, letters, underscores and hyphens (min 1 characters and max 128))",
                    )

            if data["type"] in ("multivalue", "multiselect"):
                if "separator" in data:
                    if len(data["separator"]) > 10:
                        return (False, f"Invalid separator for setting {setting} in plugin {plugin['id']} (Max 10 characters)")
                    if data["type"] == "multivalue" and not data["separator"]:
                        return (False, f"Empty separator for multivalue setting {setting} in plugin {plugin['id']} (Must have at least 1 character)")
                else:
                    # Set default separator if not provided
                    data["separator"] = " "
            elif "separator" in data:
                # Keep data model clean for setting types without separator support.
                data.pop("separator", None)

            if data["type"] == "file":
                if "accept" in data:
                    if not isinstance(data["accept"], str):
                        return (False, f"Invalid accept for file setting {setting} in plugin {plugin['id']} (Must be a string)")
                    if len(data["accept"]) > 512:
                        return (False, f"Invalid accept for setting {setting} in plugin {plugin['id']} (Max 512 characters)")
                else:
                    data["accept"] = ""
            elif "accept" in data:
                # Keep data model clean for non-file settings.
                data.pop("accept", None)

            for select in data.get("select", []):
                if len(select) > 256:
                    return (False, f"Invalid select value {select} for setting {setting} in plugin {plugin['id']} (Max 256 characters)")

            if "case_insensitive" in data:
                if not isinstance(data["case_insensitive"], bool):
                    return (False, f"Invalid case_insensitive for setting {setting} in plugin {plugin['id']} (Must be a boolean)")
                if data["case_insensitive"]:
                    if data["type"] not in ("select", "multiselect"):
                        return (False, f"Invalid case_insensitive for setting {setting} in plugin {plugin['id']} (Only select/multiselect support it)")
                    if data["type"] == "multiselect" and not data.get("separator"):
                        return (
                            False,
                            f"Invalid case_insensitive for multiselect setting {setting} in plugin {plugin['id']} (Empty separator can't be tokenized)",
                        )
                    options = (
                        data.get("select", []) if data["type"] == "select" else [o.get("value", "") for o in data.get("multiselect", []) if isinstance(o, dict)]
                    )
                    folded = [str(o).casefold() for o in options]
                    if len(folded) != len(set(folded)):
                        return (False, f"Invalid case_insensitive for setting {setting} in plugin {plugin['id']} (Options collide case-insensitively)")

        for job in plugin.get("jobs", []):
            if not all(key in job.keys() for key in self.__mandatory_job_keys):
                return (False, f"missing keys for job {job['name']} in plugin {plugin['id']}, must have name, file, every and reload")

            if not self.__name_rx.match(job["name"]):
                return (False, f"Invalid name for job {job['name']} in plugin {plugin['id']}")
            elif not self.__job_file_rx.match(job["file"]):
                return (
                    False,
                    f"Invalid file for job {job['name']} in plugin {plugin['id']} (Can only contain numbers, letters, underscores, hyphens and slashes (min 1 characters and max 256))",
                )
            elif job["every"] not in self.__valid_job_every_values:
                return (False, f"Invalid every for job {job['name']} in plugin {plugin['id']} (Must be once, minute, hour, day or week)")
            elif job.get("reload", False) is not True and job.get("reload", False) is not False:
                return (False, f"Invalid reload for job {job['name']} in plugin {plugin['id']} (Must be true or false)")
            elif job.get("async", False) is not True and job.get("async", False) is not False:
                return (False, f"Invalid async for job {job['name']} in plugin {plugin['id']} (Must be true or false)")
            elif job.get("regenerate", False) is not True and job.get("regenerate", False) is not False:
                return (False, f"Invalid regenerate for job {job['name']} in plugin {plugin['id']} (Must be true or false)")

            unknown_keys = sorted(set(job.keys()) - self.__allowed_job_keys)
            if unknown_keys:
                return (
                    False,
                    f"Unknown key(s) {', '.join(unknown_keys)} for job {job['name']} in plugin {plugin['id']} "
                    f"(Allowed: {', '.join(sorted(self.__allowed_job_keys))})",
                )

        extensions = plugin.get("extensions")
        if extensions is not None:
            ok, msg = self.__validate_plugin_extensions(plugin["id"], extensions)
            if not ok:
                return (False, msg)

        if "order" in plugin:
            ok, msg = self.__validate_plugin_order(plugin["id"], plugin["order"])
            if not ok:
                # Deliberately not a refusal : the block only reshuffles a list the Lua runtime
                # rebuilds on every load, and a refusal here drops the whole plugin from the
                # generated configuration while its Lua half keeps running.
                self.__logger.warning(f"{msg}, ignoring the order declaration")
                plugin.pop("order", None)

        return True, "ok"

    def __validate_plugin_order(self, plugin_id: str, order) -> Tuple[bool, str]:
        """Validate the optional ``order`` block (declared phase order, 1.7).

        Shape: ``{"<phase>": {"before": ["<id>", ...], "after": ["<id>", ...]}}``. The operator's
        ``PLUGINS_ORDER_<PHASE>`` still has the last word, so this is a hint, not a guarantee --
        hence the caller warns and drops instead of refusing the plugin.

        Mirrored by hand in helpers.parse_declared_order (src/bw/lua/bunkerweb/helpers.lua): the
        runtime re-reads plugin.json from disk and never sees the ``pop`` below, so a shape refused
        here and accepted there reorders a phase while this warning says it was ignored. The EMPTY
        container is the one place the mirror cannot be exact -- cjson decodes JSON ``[]`` and JSON
        ``{}`` into the same empty Lua table -- so the three guards below accept it wherever it can
        appear, which is the side the Lua half is forced onto. A non-empty container of the wrong
        kind is still refused by both."""
        if isinstance(order, list) and not order:
            return (True, "ok")
        if not isinstance(order, dict):
            return (False, f"Invalid order for plugin {plugin_id} (Must be an object)")

        for phase, constraints in order.items():
            if phase not in self.__valid_order_phases:
                return (
                    False,
                    f"Invalid order phase {_shown_order_value(str(phase))} for plugin {plugin_id} "
                    f"(Must be one of {', '.join(sorted(self.__valid_order_phases))})",
                )
            if isinstance(constraints, list) and not constraints:
                continue
            if not isinstance(constraints, dict):
                return (False, f"Invalid order for phase {_shown_order_value(str(phase))} in plugin {plugin_id} (Must be an object with before and/or after)")

            unknown_keys = [_shown_order_value(str(key)) for key in sorted(set(constraints) - self.__valid_order_keys)]
            if unknown_keys:
                # Bounded in count as well as in length: a manifest may declare any number of keys.
                extra = len(unknown_keys) - _MAX_SHOWN_ORDER_KEYS
                if extra > 0:
                    unknown_keys = unknown_keys[:_MAX_SHOWN_ORDER_KEYS] + [f"and {extra} more"]
                return (
                    False,
                    f"Unknown order key(s) {', '.join(unknown_keys)} for phase {_shown_order_value(str(phase))} "
                    f"in plugin {plugin_id} (Allowed: after, before)",
                )

            for key, ids in constraints.items():
                if isinstance(ids, dict) and not ids:
                    continue
                if not isinstance(ids, list):
                    return (False, f"Invalid order {key} for phase {_shown_order_value(str(phase))} in plugin {plugin_id} (Must be a list of plugin ids)")
                for other_id in ids:
                    # "*" is the wildcard token (every other plugin implementing the phase that
                    # is not itself constrained relative to me) -- a valid id on its own, not a
                    # regex-matchable plugin id.
                    if not isinstance(other_id, str) or not (other_id == "*" or self.__plugin_id_rx.match(other_id)):
                        # Bounded before repr() rather than after: repr() of a 50 MB entry is a
                        # second 50 MB allocation, and slicing its output would cut the closing
                        # quote off. See _shown_order_value.
                        shown = repr(_shown_order_value(other_id)) if isinstance(other_id, str) else _shown_order_value(repr(other_id))
                        return (
                            False,
                            f"Invalid order {key} entry {shown} for phase {_shown_order_value(str(phase))} in plugin {plugin_id} "
                            '(Can only contain numbers, letters, underscores, dots and hyphens (min 1 characters and max 64), or the wildcard "*")',
                        )

        return True, "ok"

    def __validate_plugin_extensions(self, plugin_id: str, extensions: dict) -> Tuple[bool, str]:
        """Validate the optional ``extensions`` block (plugin-shipped API/DB code).

        Trust boundary: this Python runs in the API process and defines tables in the
        central DB, so the declaration is validated strictly — module paths are .py
        files inside the plugin dir (no traversal), the API prefix is locked to
        ``/<id>`` so a plugin can't shadow a core router, and table prefixes are
        bw_-namespaced and tied to the plugin id (schema-poisoning defense)."""
        if not isinstance(extensions, dict):
            return (False, f"Invalid extensions for plugin {plugin_id} (Must be an object)")

        api_ext = extensions.get("api")
        db_ext = extensions.get("db")
        config_ext = extensions.get("config")
        # 'activation', 'certificate_source' and 'downgrade' are purely declarative — no plugin
        # code is loaded for them — so a manifest may carry any of them on its own. Requiring
        # api/db/config here rejected the whole plugin: ssl, misc, errors, headers, sessions,
        # antibot, country, inject, limit, php, pro and redirect all declare activation alone, so
        # all twelve were dropped and NGINX rendered an empty `ssl_protocols ;`.
        declarative_ext = (
            extensions.get("activation") is not None or extensions.get("certificate_source") is not None or extensions.get("downgrade") is not None
        )
        if api_ext is db_ext is config_ext is None and not declarative_ext:
            return (
                False,
                f"Invalid extensions for plugin {plugin_id} (Must declare 'api', 'db', 'config', 'activation', 'certificate_source' and/or 'downgrade')",
            )

        if api_ext is not None:
            if not isinstance(api_ext, dict):
                return (False, f"Invalid extensions.api for plugin {plugin_id} (Must be an object)")
            module = api_ext.get("module")
            if not isinstance(module, str) or ".." in module or not self.__ext_module_rx.match(module):
                return (False, f"Invalid extensions.api.module for plugin {plugin_id} (Must be a .py file path inside the plugin, no traversal)")
            prefix = api_ext.get("prefix")
            if prefix is not None and prefix != f"/{plugin_id}":
                return (False, f"Invalid extensions.api.prefix for plugin {plugin_id} (Must equal /{plugin_id} to avoid shadowing core routers)")

        if db_ext is not None:
            if not isinstance(db_ext, dict):
                return (False, f"Invalid extensions.db for plugin {plugin_id} (Must be an object)")
            if "models" not in db_ext and "methods" not in db_ext:
                return (False, f"Invalid extensions.db for plugin {plugin_id} (Must declare at least 'models' or 'methods')")
            for key in ("models", "methods"):
                module = db_ext.get(key)
                if module is None:
                    continue
                if not isinstance(module, str) or ".." in module or not self.__ext_module_rx.match(module):
                    return (False, f"Invalid extensions.db.{key} for plugin {plugin_id} (Must be a .py file path inside the plugin, no traversal)")
            table_prefix = db_ext.get("table_prefix")
            if table_prefix is not None:
                sanitized = plugin_id.replace("-", "_").replace(".", "_")
                if table_prefix != f"bw_{sanitized}_":
                    return (False, f"Invalid extensions.db.table_prefix for plugin {plugin_id} (Must equal bw_{sanitized}_)")

        if config_ext is not None:
            # The compiler runs inside config generation and can abort the whole push, so
            # it is held to the same module-path rules as the api/db code. It declares no
            # output path: the core writes its artefact to one fixed location per plugin.
            if not isinstance(config_ext, dict):
                return (False, f"Invalid extensions.config for plugin {plugin_id} (Must be an object)")
            module = config_ext.get("module")
            if not isinstance(module, str) or ".." in module or not self.__ext_module_rx.match(module):
                return (False, f"Invalid extensions.config.module for plugin {plugin_id} (Must be a .py file path inside the plugin, no traversal)")

        return (True, "ok")

    def __get_compiled_regex(self, pattern: str):
        """Get or compile a regex pattern with caching to avoid recompilation."""
        if pattern not in self.__compiled_regexes:
            try:
                self.__compiled_regexes[pattern] = re_compile(pattern)
            except RegexError as e:
                self.__logger.warning(f"Invalid regex pattern {pattern}: {e}")
                return None
        return self.__compiled_regexes[pattern]
