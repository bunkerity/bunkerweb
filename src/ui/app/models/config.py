#!/usr/bin/env python3

from concurrent.futures import ThreadPoolExecutor
from os import getenv, sep
from json import loads as json_loads
from pathlib import Path
from re import DOTALL, error as RegexError, search as re_search
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, Union

from app.utils import flash, get_blacklisted_settings, is_editable_method


def server_name_conflict(services: list[dict], server_name: str, ignore: Optional[str] = None) -> Optional[str]:
    """Error message when a service other than `ignore` (matched by its first server name) already uses one of the names."""
    names = server_name.split()
    for service in services:
        used = service["SERVER_NAME"].split()
        if not used or used[0] == ignore:
            continue
        if names and names[0] == used[0]:
            return f"Service {used[0]} already exists."
        shared = next((name for name in names if name in used), None)
        if shared:
            return f"Server name {shared} is already used by service {used[0]}, remove it from one of the two services."
    return None


def service_prefix_conflict(services: list[dict], server_name: str) -> Optional[str]:
    """Error message when the service ID (first server name) and an existing one overlap as `<id>_` setting prefixes (`app` / `app_api`)."""
    name = next(iter(server_name.split()), "")
    if not name:
        return None
    for service in services:
        other = next(iter(service["SERVER_NAME"].split()), "")
        if other and other != name and (name.startswith(f"{other}_") or other.startswith(f"{name}_")):
            return f"Service IDs {name} and {other} share a settings prefix"
    return None


class Config:
    def __init__(self, db, data) -> None:
        self.__settings = json_loads(Path(sep, "usr", "share", "bunkerweb", "settings.json").read_text(encoding="utf-8"))
        self.__db = db
        self.__data = data
        self.__ignore_regex_check = getenv("IGNORE_REGEX_CHECK", "no").lower() == "yes"
        # Per-process cache of the plugin catalog (get_plugins). Keyed by _type,
        # invalidated by a plugin-change signal, so the ~6-query catalog build is
        # paid once per plugin change instead of on every request. Bounded to one
        # entry per _type. Only the with_data=False catalog is cached.
        self.__plugins_cache: dict = {}

    def _plugins_cache_version(self, metadata=None):
        """A value that changes only when the plugin catalog itself changes
        (plugins installed/removed/updated/reloaded), NOT when setting values are
        edited. Returns None if it can't be determined, in which case get_plugins
        skips the cache and always recomputes.

        Note: this deliberately does not track ``init_tables`` core-plugin schema
        writes. That is safe only because core plugins change solely on an image
        upgrade (which restarts the UI, emptying this per-process cache) and core
        settings are backstopped by ``settings.json`` in ``get_plugins_settings``.
        A future "hot-reload core plugins without restart" feature would need a
        signal added here.
        """
        if metadata is None:
            try:
                metadata = self.__db.get_metadata()
            except Exception:
                return None
        # get_metadata swallows read errors and returns its default dict flagged
        # with "default": don't cache against an unreliable version, recompute.
        if metadata.get("default"):
            return None
        plugins_config_changed = metadata.get("plugins_config_changed")
        return (
            metadata.get("last_external_plugins_change"),
            metadata.get("last_pro_plugins_change"),
            bool(metadata.get("external_plugins_changed")),
            bool(metadata.get("pro_plugins_changed")),
            bool(metadata.get("reload_ui_plugins")),
            tuple(sorted(plugins_config_changed.items())) if isinstance(plugins_config_changed, dict) else plugins_config_changed,
        )

    def gen_conf(
        self,
        global_conf: dict,
        services_conf: list[dict],
        *,
        check_changes: bool = True,
        changed_service: Optional[str] = None,
        override_method: str = "ui",
        file_name_map: Optional[dict[str, str]] = None,
        draft_settings: Optional[Dict[str, Optional[bool]]] = None,
        rename: Optional[Tuple[str, str]] = None,
        custom_config_changes: Optional[List[Dict[str, Any]]] = None,
        config_token: Optional[str] = None,
        delete_autoconf_drafts: Optional[Set[str]] = None,
    ) -> Union[str, Set[str]]:
        """Generates the nginx configuration file from the given configuration

        `config_token` is the `get_config_token()` read before the caller's snapshot: the save is refused when another change landed since.

        Parameters
        ----------
        variables : dict
            The configuration to add to the file

        Raises
        ------
        ConfigGenerationError
            If an error occurred during the generation of the configuration file, raises this exception
        """
        conf = global_conf.copy()

        servers = []
        plugins_settings = self.get_plugins_settings()

        def process_service(service):
            server_name = service["SERVER_NAME"].split(" ")[0]
            if not server_name:
                return None

            for k, v in service.items():
                if server_name != changed_service and f"{server_name}_{k}" in conf:
                    continue

                if plugins_settings[k.rsplit("_", 1)[0] if re_search(r"_\d+$", k) else k]["context"] == "multisite":
                    conf[f"{server_name}_{k}"] = v

            return server_name

        with ThreadPoolExecutor() as executor:
            results = executor.map(process_service, services_conf)

        servers.extend(filter(None, results))

        if servers:
            conf["SERVER_NAME"] = " ".join(servers)
        conf["DATABASE_URI"] = self.__db.database_uri

        save_kwargs = {"changed": check_changes, "file_names": file_name_map}
        if draft_settings is not None:
            save_kwargs["draft_settings"] = draft_settings
        if rename is not None:
            save_kwargs["rename"] = rename
        if custom_config_changes is not None:
            save_kwargs["custom_config_changes"] = custom_config_changes
        if config_token is not None:
            save_kwargs["config_token"] = config_token
        if delete_autoconf_drafts:
            save_kwargs["delete_autoconf_drafts"] = delete_autoconf_drafts
        return self.__db.save_config(conf, override_method, **save_kwargs)

    def get_plugins_settings(self) -> dict:
        return {
            **{k: v for x in self.get_plugins().values() for k, v in x["settings"].items()},
            **self.__settings,
        }

    def get_plugins(self, *, _type: Literal["all", "external", "ui", "pro"] = "all", with_data: bool = False, metadata=None) -> dict:
        # with_data payloads are large and only requested on specific user actions
        # (plugin/template pages), never on the per-request render path, so they are
        # not cached. The hot path is get_plugins() (with_data=False) on every request.
        version = None if with_data else self._plugins_cache_version(metadata)

        db_plugins = None
        if version is not None:
            cached = self.__plugins_cache.get(_type)
            if cached is not None and cached[0] == version:
                db_plugins = cached[1]

        if db_plugins is None:
            db_plugins = self.__db.get_plugins(_type=_type, with_data=with_data)
            if version is not None:
                self.__plugins_cache[_type] = (version, db_plugins)

        # Reshape a FRESH catalog on every call (new outer + per-plugin dicts, "id"
        # dropped) so callers get an unaliased object exactly like the original
        # code did. A caller mutating the returned dict can never poison the cache,
        # and db_plugins is never mutated (no ``.pop``), so the cached raw result
        # stays intact for the next reshape.
        plugins = {"general": {}}
        for plugin in db_plugins:
            plugins[plugin["id"]] = {k: v for k, v in plugin.items() if k != "id"}

        return plugins

    def get_settings(self) -> dict:
        return self.__settings

    def get_config(
        self,
        global_only: bool = False,
        methods: bool = True,
        with_drafts: bool = False,
        filtered_settings: Optional[Union[List[str], Set[str], Tuple[str]]] = None,
        *,
        with_setting_drafts: bool = False,
    ) -> dict:
        """Get the nginx variables env file and returns it as a dict

        Returns
        -------
        dict
            The nginx variables env file as a dict
        """
        return self.__db.get_non_default_settings(
            global_only=global_only,
            methods=methods,
            with_drafts=with_drafts,
            filtered_settings=filtered_settings,
            with_setting_drafts=with_setting_drafts,
        )

    def get_services(self, methods: bool = True, with_drafts: bool = False) -> list[dict]:
        """Get nginx's services

        Returns
        -------
        list
            The services
        """
        return self.__db.get_services_settings(methods=methods, with_drafts=with_drafts)

    def check_variables(self, variables: dict, config: dict, to_check: dict, *, global_config: bool = False, new: bool = False, threaded: bool = False) -> dict:
        """
        Validate and filter variables based on allowed settings and patterns.

        This function checks each variable from 'to_check' to determine if it is editable:
         - Variables on the blacklist are removed.
         - Variables not defined in the plugin settings (or not matching the allowed multiple format)
           are considered invalid and removed.
         - Variables managed by a non-user method (i.e. not 'default' or 'ui') are not editable
           and are removed.
         - Each variable's value is validated against the regex provided in the plugin settings.
           A RegexError will also result in the variable being removed.

        Error messages are either flashed immediately (non-threaded) or appended to
        self.__data["TO_FLASH"] (threaded).
        """
        self.__data.load_from_file()
        plugins_settings = self.get_plugins_settings()
        blacklisted_settings = get_blacklisted_settings(global_config)

        def report_error(message: str) -> None:
            if threaded:
                self.__data["TO_FLASH"].append({"content": message, "type": "error"})
            else:
                flash(message, "error", save=False)

        # Iterate over a copy of the items to safely modify the dictionary.
        for key, value in to_check.items():
            # Remove blacklisted variables.
            if key in blacklisted_settings:
                report_error(f"Variable {key} is not editable, ignoring it.")
                variables.pop(key, None)
                continue

            # Determine the base setting key.
            setting = key
            if key not in plugins_settings:
                if "_" not in key:
                    report_error(f"Variable {key} is not valid.")
                    variables.pop(key, None)
                    continue

                setting, suffix = key.rsplit("_", 1)
                if setting not in plugins_settings or "multiple" not in plugins_settings[setting] or not suffix.isdigit():
                    report_error(f"Variable {key} is not valid.")
                    variables.pop(key, None)
                    continue

            # Check if the variable is not editable because it is managed externally.
            if (
                not new
                and setting != "IS_DRAFT"
                and key in config
                and ((global_config or not config[key].get("global", False)) and not is_editable_method(config[key].get("method"), allow_default=True))
            ):
                report_error(f"Variable {key} is not editable as it is managed by the {config[key]['method']}, ignoring it.")
                variables.pop(key, None)
                continue

            # Only the global SERVER_NAME may be empty (no service yet): a service always needs a name.
            if setting == "SERVER_NAME" and not global_config and not value.strip():
                report_error("The server name of a service can't be empty.")
                variables.pop(key, None)
                continue

            if plugins_settings[setting].get("type") != "file":
                stripped_value = value.rstrip("\r\n")
                if "\n" in stripped_value or "\r" in stripped_value:
                    report_error(f"Value of {key} contains a newline.")
                    variables.pop(key, None)
                    continue

            # Validate the variable's value against the regex pattern.
            try:
                regex_flags = DOTALL if plugins_settings[setting].get("type") == "file" else 0
                if not self.__ignore_regex_check and re_search(plugins_settings[setting]["regex"], value, regex_flags) is None:
                    report_error(f"Variable {key} is not valid.")
                    variables.pop(key, None)
            except RegexError as e:
                report_error(f"Invalid regex for setting {setting}: {plugins_settings[setting]['regex']}. Ignoring regex check: {e}")
                variables.pop(key, None)

        return variables

    def new_service(
        self,
        variables: dict,
        is_draft: bool = False,
        override_method: str = "ui",
        check_changes: bool = True,
        file_name_map: Optional[dict[str, str]] = None,
        draft_settings: Optional[Dict[str, Optional[bool]]] = None,
        config_token: Optional[str] = None,
    ) -> Tuple[str, int]:
        """Creates a new service from the given variables

        Parameters
        ----------
        variables : dict
            The settings for the new service

        Returns
        -------
        str
            The confirmation message

        Raises
        ------
        Exception
            raise this if the service already exists
        """
        if config_token is None:
            config_token = self.__db.get_config_token()
        services = self.get_services(methods=False, with_drafts=True)
        conflict = server_name_conflict(services, variables["SERVER_NAME"])
        if conflict:
            return conflict, 1
        conflict = service_prefix_conflict(services, variables["SERVER_NAME"])
        if conflict:
            return conflict, 1

        services.append(variables | {"IS_DRAFT": "yes" if is_draft else "no"})
        # Seed with the global config only, like edit_service. The full stored config carries each
        # service's inherited global value as a fallback that ignores templates, and gen_conf keeps
        # it over the template-aware value from get_services, so it was saved back as a service row.
        ret = self.gen_conf(
            self.get_config(global_only=True, methods=False),
            services,
            check_changes=False if not check_changes else not is_draft,
            override_method=override_method,
            file_name_map=file_name_map,
            draft_settings=draft_settings,
            config_token=config_token,
        )
        if isinstance(ret, str):
            return ret, 1
        return f"Configuration for {variables['SERVER_NAME'].split(' ')[0]} has been generated.", 0

    def edit_service(
        self,
        old_server_name: str,
        variables: dict,
        *,
        check_changes: bool = True,
        is_draft: bool = False,
        override_method: str = "ui",
        file_name_map: Optional[dict[str, str]] = None,
        draft_settings: Optional[Dict[str, Optional[bool]]] = None,
        custom_config_changes: Optional[List[Dict[str, Any]]] = None,
        config_token: Optional[str] = None,
    ) -> Tuple[str, int]:
        """Edits a service

        Parameters
        ----------
        old_server_name : str
            The old server name
        variables : dict
            The settings to change for the service

        Returns
        -------
        str
            the confirmation message
        """
        if config_token is None:
            config_token = self.__db.get_config_token()
        services = self.get_services(methods=False, with_drafts=True)
        changed_server_name = old_server_name != variables["SERVER_NAME"]
        server_name_splitted = variables["SERVER_NAME"].split()
        old_server_name_splitted = old_server_name.split()
        # A service is identified by its first server name only: the other services' names never select it.
        conflict = server_name_conflict(services, variables["SERVER_NAME"], ignore=old_server_name_splitted[0])
        if conflict:
            return conflict, 1
        services = [service for service in services if service["SERVER_NAME"].split(" ")[0] != old_server_name_splitted[0]]

        services.append(variables | {"IS_DRAFT": "yes" if is_draft else "no"})
        config = self.get_config(global_only=True, methods=False)

        if changed_server_name and server_name_splitted[0] != old_server_name_splitted[0]:
            for k in config.copy():
                if k.startswith(f"{old_server_name_splitted[0]}_"):
                    config.pop(k)

        rename = None
        if changed_server_name and server_name_splitted[0] != old_server_name_splitted[0]:
            rename = (old_server_name_splitted[0], server_name_splitted[0])

        ret = self.gen_conf(
            config,
            services,
            check_changes=check_changes,
            changed_service=server_name_splitted[0],
            override_method=override_method,
            file_name_map=file_name_map,
            draft_settings=draft_settings,
            rename=rename,
            custom_config_changes=custom_config_changes,
            config_token=config_token,
        )
        if isinstance(ret, str):
            return ret, 1
        return f"Configuration for {old_server_name_splitted[0]} has been edited.", 0

    def edit_global_conf(
        self,
        variables: dict,
        *,
        check_changes: bool = True,
        override_method: str = "ui",
        file_name_map: Optional[dict[str, str]] = None,
        draft_settings: Optional[Dict[str, Optional[bool]]] = None,
        config_token: Optional[str] = None,
    ) -> Tuple[str, int]:
        """Edits the global conf

        Parameters
        ----------
        variables : dict
            The settings to change for the conf

        Returns
        -------
        str
            the confirmation message
        """
        if config_token is None:
            config_token = self.__db.get_config_token()
        ret = self.gen_conf(
            variables,
            self.get_services(methods=False, with_drafts=True),
            check_changes=check_changes,
            override_method=override_method,
            file_name_map=file_name_map,
            draft_settings=draft_settings,
            config_token=config_token,
        )
        if isinstance(ret, str):
            return ret, 1
        return "The global settings have been edited.", 0

    def delete_service(self, service_name: str, *, check_changes: bool = True, override_method: str = "ui") -> Tuple[str, int]:
        """Deletes a service

        Parameters
        ----------
        service_name : str
            The name of the service to edit

        Returns
        -------
        str
            The confirmation message

        Raises
        ------
        Exception
            raises this if the service_name given isn't found
        """
        service_name = service_name.split(" ")[0]
        token = self.__db.get_config_token()
        full_env = self.get_config(global_only=True, methods=False)
        services = self.get_services(methods=False, with_drafts=True)
        new_services = []
        found = False

        for service in services:
            if service["SERVER_NAME"].split(" ")[0] == service_name:
                found = True
            else:
                new_services.append(service)

        if not found:
            return f"Can't delete missing {service_name} configuration.", 1

        full_env["SERVER_NAME"] = " ".join([s for s in full_env["SERVER_NAME"].split() if s != service_name])

        new_env = full_env.copy()

        for k in full_env:
            if k.startswith(service_name):
                new_env.pop(k)

                for service in new_services:
                    if k in service:
                        service.pop(k)

        ret = self.gen_conf(new_env, new_services, check_changes=check_changes, override_method=override_method, config_token=token)
        if isinstance(ret, str):
            return ret, 1
        return f"Configuration for {service_name} has been deleted.", 0
