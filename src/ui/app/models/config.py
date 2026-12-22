#!/usr/bin/env python3

from concurrent.futures import ThreadPoolExecutor
from os import getenv, sep
from json import loads as json_loads
from pathlib import Path
from re import DOTALL, error as RegexError, search as re_search
from typing import Dict, List, Literal, Optional, Set, Tuple, Union

from common_utils import normalize_check_value, normalize_list_value, normalize_select_value, split_templates, trim_scalar_value  # type: ignore
from resource_group_resolver import value_for_validation  # type: ignore
from unit_parser import normalize_unit  # type: ignore

from app.api_client import ApiClientError, ApiUnavailableError
from app.i18n import translated
from app.utils import flash, get_blacklisted_settings, is_editable_method


def original_name_missing() -> str:
    """Refused by `Config.edit_service`, and by the service routes before the save is queued: an edit that does not say which service it edits."""
    return translated("services.flash.original_name_missing") or "The service was not saved because its original name was not provided."


def service_exists_message(name: str) -> str:
    return translated("services.flash.service_already_exists", service=name) or f"Service {name} already exists."


def is_service_exists_refusal(message: str) -> bool:
    """Whether `message` is `service_exists_message` for some name, in whatever language it was worded.

    `update_service` flashes that refusal as a warning rather than an error, and only the text says which refusal it is: the name is
    swapped for a marker to learn the sentence's frame in the current language, then the message has to fit it.
    """
    prefix, _, suffix = service_exists_message("\0").partition("\0")
    return len(message) > len(prefix) + len(suffix) and message.startswith(prefix) and message.endswith(suffix)


def server_name_conflict(services: list[dict], server_name: str, ignore: Optional[str] = None) -> Optional[str]:
    """Check every declared name, identifying a service only by its primary name."""
    names = server_name.split()
    for service in services:
        used = service["SERVER_NAME"].split()
        if not used or used[0] == ignore:
            continue
        if any(name in used for name in names):
            return service_exists_message(used[0])
    return None


def service_prefix_conflict(services: list[dict], server_name: str) -> Optional[str]:
    """Error message when the service ID (first server name) and an existing one overlap as `<id>_` setting prefixes (`app` / `app_api`)."""
    name = next(iter(server_name.split()), "")
    if not name:
        return None
    for service in services:
        other = next(iter(service["SERVER_NAME"].split()), "")
        if other and other != name and (name.startswith(f"{other}_") or other.startswith(f"{name}_")):
            return translated("services.flash.service_prefix_conflict", name=name, other=other) or f"Service IDs {name} and {other} share a settings prefix"
    return None


class Config:
    def __init__(self, db=None, *, data, api_client) -> None:
        self.__settings = json_loads(Path(sep, "usr", "share", "bunkerweb", "settings.json").read_text(encoding="utf-8"))
        self.__api_client = api_client
        self.__data = data
        self.__ignore_regex_check = getenv("IGNORE_REGEX_CHECK", "no").lower() == "yes"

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
        config_token: Optional[str] = None,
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
        conf["DATABASE_URI"] = getenv("DATABASE_URI", "")

        try:
            kwargs = {} if config_token is None else {"config_token": config_token}
            resp = self.__api_client.save_config(conf, override_method, changed=check_changes, draft_settings=draft_settings, **kwargs)
        except (ApiClientError, ApiUnavailableError) as e:
            return str(e)
        return set(resp.get("changed_plugins", []))

    def get_plugins_settings(self) -> dict:
        return {
            **{k: v for x in self.get_plugins().values() for k, v in x["settings"].items()},
            **self.__settings,
        }

    def get_plugins(self, *, _type: Literal["all", "external", "ui", "pro"] = "all", with_data: bool = False, with_settings: bool = True) -> dict:
        db_plugins = self.__api_client.get_plugins(type=_type, with_data=with_data, with_settings=with_settings)

        plugins = {"general": {}}

        # Keyed by id, and the id stays *in* each record: `.pop()` here edited the API client's
        # own response in place, so a second call inside one request (a plugin page resolving
        # its plugin after the shared context already listed them) got records with no id at all.
        for plugin in db_plugins:
            plugins[plugin["id"]] = {key: value for key, value in plugin.items() if key != "id"}

        return plugins

    def get_settings(self) -> dict:
        return self.__settings

    def get_config(
        self,
        global_only: bool = False,
        methods: bool = True,
        with_drafts: bool = False,
        filtered_settings: Optional[Union[List[str], Set[str], Tuple[str]]] = None,
        full: bool = False,
        with_setting_drafts: bool = False,
    ) -> dict:
        """Get the nginx variables env file and returns it as a dict

        `full` asks the API for the *effective* configuration instead of the stored one: defaults
        and, above all, the values a service inherits from its template. A setting left at its
        template's value is not written to the database, so without it a caller reading such a
        setting back sees nothing at all.

        Returns
        -------
        dict
            The nginx variables env file as a dict
        """
        return self.__api_client.get_global_settings(
            full=full,
            methods=methods,
            with_drafts=with_drafts,
            filtered_settings=filtered_settings,
            global_only=global_only,
            with_setting_drafts=with_setting_drafts,
        )

    def get_services(self, methods: bool = True, with_drafts: bool = False) -> list[dict]:
        """Get nginx's services

        Returns
        -------
        list
            The services
        """
        config = self.__api_client.get_global_settings(methods=methods, with_drafts=with_drafts, global_only=False)
        service_names = config["SERVER_NAME"]["value"].split() if methods else config["SERVER_NAME"].split()
        services = []
        for service in service_names:
            service_settings = []
            tmp_config = config.copy()

            for key, value in config.items():
                if key.startswith(f"{service}_"):
                    setting = key.replace(f"{service}_", "", 1)
                    service_settings.append(setting)
                    tmp_config[setting] = tmp_config.pop(key)
                elif any(key.startswith(f"{s}_") for s in service_names):
                    tmp_config.pop(key, None)
                elif key not in service_settings:
                    tmp_config[key] = (
                        {
                            "value": value.get("value", ""),
                            "global": value.get("global", False),
                            "method": value.get("method", "default"),
                            "default": value.get("default", ""),
                            "template": value.get("template"),
                        }
                        if methods
                        else value
                    )

            services.append(tmp_config)

        return services

    def check_variables(
        self,
        variables: dict,
        config: dict,
        to_check: dict,
        *,
        global_config: bool = False,
        new: bool = False,
        threaded: bool = False,
        refused: Optional[List[str]] = None,
    ) -> dict:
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

        Error messages are either flashed immediately or persisted for the next page (threaded).
        `refused`, if given, also collects the messages from this call for its caller.
        """
        self.__data.load_from_file()
        plugins_settings = self.get_plugins_settings()
        blacklisted_settings = get_blacklisted_settings(global_config)

        def report_error(message: str) -> None:
            if refused is not None:
                refused.append(message)
            if threaded:
                self.__data.enqueue_flash({"content": message, "type": "error"})
            else:
                flash(message, "error", save=False)

        def reject_value(key: str) -> None:
            """Reject an invalid *value* without deleting the setting.

            What this function returns is the caller's complete desired state: a key missing
            from it has its row DELETED (db_methods/config_save.py:592). So dropping a key
            here turns "you submitted an invalid value" into "your setting is gone" -- e.g. an
            emptied multiselect posts "", no client gate gets to reject it (the hidden input
            carries no pattern, and type=hidden is barred from constraint validation), the
            regex below rejects it, and the stored SSL_PROTOCOLS=TLSv1.3 row dies, silently
            reverting the service to the global value. Restoring the stored value instead
            reverts the field, which is what a rejected edit should do; report_error has
            already told the user why.

            Only for an existing target: on `new` there is nothing stored to fall back on and
            `config` is the GLOBAL config (routes/services.py:576-579, routes/services.py:1425),
            so restoring from it would silently seed a brand-new service with a global value
            nobody asked for.
            """
            if not new and key in config:
                variables[key] = config[key]["value"]
            else:
                variables.pop(key, None)

        # Lazily fetched, and only when a USE_TEMPLATE edit is actually being checked, so an
        # ordinary save costs no extra API call. `False` = probed and unavailable, which is
        # distinct from `None` = not probed yet.
        known_templates: Union[Set[str], bool, None] = None

        def unknown_template_layers(raw: str) -> List[str]:
            """``['"typo" at position 2']`` for every layer of a USE_TEMPLATE value that does not exist.

            USE_TEMPLATE is an ORDERED LIST and its regex is ``^.*$`` (the ids are user-created),
            so a typo clears the lexical gate below and is only noticed at generation time, where
            it silently drops ONE LAYER OF N. Mirrors Database.unknown_template_layers, which the
            API routers use -- the UI reaches the same fact through the API instead, having no DB
            access of its own.

            Positions enumerate the DECLARED list rather than using ``.index()``, so a repeated
            unknown id is not blamed on its first occurrence twice.
            """
            nonlocal known_templates
            layers = split_templates(raw)
            if not layers:
                return []
            if known_templates is None:
                try:
                    known_templates = set(self.__api_client.get_templates() or {})
                except (ApiClientError, ApiUnavailableError):
                    # Cannot prove a layer is unknown, so do not reject: a false rejection
                    # reverts a legitimate edit, while a missed one is still reported per
                    # position at generation time.
                    known_templates = False
            if known_templates is False:
                return []
            return [
                translated("config_check.flash.template_layer_position", layer=layer, position=position) or f'"{layer}" at position {position}'
                for position, layer in enumerate(layers, start=1)
                if layer not in known_templates
            ]

        # Iterate over a copy of the items to safely modify the dictionary.
        for key, value in to_check.items():
            # Remove blacklisted variables.
            if key in blacklisted_settings:
                report_error(translated("config_check.flash.variable_not_editable_ignored", key=key) or f"Variable {key} is not editable, ignoring it.")
                variables.pop(key, None)
                continue

            # Determine the base setting key.
            setting = key
            if key not in plugins_settings:
                if "_" not in key:
                    report_error(translated("config_check.flash.variable_not_valid", key=key) or f"Variable {key} is not valid.")
                    variables.pop(key, None)
                    continue

                setting, suffix = key.rsplit("_", 1)
                if setting not in plugins_settings or "multiple" not in plugins_settings[setting] or not suffix.isdigit():
                    report_error(translated("config_check.flash.variable_not_valid", key=key) or f"Variable {key} is not valid.")
                    variables.pop(key, None)
                    continue

            # Check if the variable is not editable because it is managed externally.
            if (
                not new
                and setting != "IS_DRAFT"
                and key in config
                and ((global_config or not config[key].get("global", False)) and not is_editable_method(config[key].get("method"), allow_default=True))
            ):
                report_error(
                    translated("config_check.flash.variable_managed_by", key=key, method=config[key]["method"])
                    or f"Variable {key} is not editable as it is managed by the {config[key]['method']}, ignoring it."
                )
                variables.pop(key, None)
                continue

            # Only the global SERVER_NAME may be empty (no service yet): a service always needs a name, and an
            # empty one renders `server_name ;`, which makes nginx refuse the whole configuration.
            if setting == "SERVER_NAME" and not global_config and not str(value).strip():
                report_error(translated("config_check.flash.server_name_empty") or "The server name of a service can't be empty.")
                variables.pop(key, None)
                continue

            # Canonicalize the value to its stored form (trim, boolean aliases -> yes/no,
            # size/duration -> NGINX unit form, list items trimmed) so it validates and
            # the value persisted via the API is canonical. Trim/canonicalization are
            # no-ops on the excluded types, so writing the value back is always safe.
            stype = plugins_settings[setting].get("type")
            value = trim_scalar_value(stype, value)
            if stype == "check":
                value = normalize_check_value(value)
            elif stype in ("size", "duration") and value:
                # The parser is authoritative for size/duration (the regex cannot encode
                # NGINX's unit-order rule), so an unparseable value is rejected here.
                # An empty value skips it: the setting's own regex below says whether "" is allowed
                # (an unset size/duration, e.g. GRPC_NEXT_UPSTREAM_TIMEOUT, is the default).
                canonical = normalize_unit(stype, value)
                if canonical is None:
                    if not self.__ignore_regex_check:
                        report_error(translated("config_check.flash.variable_not_valid", key=key) or f"Variable {key} is not valid.")
                        reject_value(key)
                        continue
                else:
                    value = canonical
            elif stype == "select":
                value = normalize_select_value(
                    value, plugins_settings[setting].get("select", []), case_insensitive=plugins_settings[setting].get("case_insensitive", False)
                )
            elif stype in ("multiselect", "multivalue"):
                separator = plugins_settings[setting].get("separator", " ")
                value = normalize_list_value(value, separator)
                if stype == "multiselect":
                    options = [o.get("value", "") for o in plugins_settings[setting].get("multiselect", []) if isinstance(o, dict)]
                    value = normalize_select_value(
                        value, options, multi=True, separator=separator, case_insensitive=plugins_settings[setting].get("case_insensitive", False)
                    )
            # Referential check, after canonicalization so the layers are already split cleanly.
            # `reject_value`, never `pop`: dropping USE_TEMPLATE deletes the row and DETACHES
            # every template from the service (save_scope.py documents why it is in restore_skip)
            # -- far worse than the typo being rejected. Reverting to the stored value is what a
            # refused edit should do, and report_error has already said why.
            if key == "USE_TEMPLATE":
                unknown = unknown_template_layers(value)
                if unknown:
                    report_error(
                        translated("config_check.flash.template_unknown", key=key, templates=", ".join(unknown))
                        or f"Variable {key} names unknown templates: {', '.join(unknown)}, ignoring the change."
                    )
                    reject_value(key)
                    continue

            if key in variables:
                variables[key] = value

            # variables.env is line-oriented: a value carrying its own newline declares a second
            # setting when the file is read back. `file` settings hold PEM data and are exempt; a
            # trailing newline stays valid (a Kubernetes ConfigMap block scalar always leaves one).
            # `reject_value`, not `pop`: a refused edit reverts to the stored value here.
            if plugins_settings[setting].get("type") != "file":
                stripped_value = value.rstrip("\r\n")
                if "\n" in stripped_value or "\r" in stripped_value:
                    report_error(translated("config_check.flash.value_has_newline", key=key) or f"Value of {key} contains a newline.")
                    reject_value(key)
                    continue

            # Validate the variable's value against the regex pattern.
            # `value_for_validation` strips the `@group` tokens of a resource-list setting first,
            # exactly like Configurator.__check_var and db config_read.check_setting do: a list
            # setting's regex only describes literal items, so leaving the tokens in rejects the
            # very value this UI's own resource-group picker inserts. The tokens themselves are
            # validated separately (validate_resource_group_refs), and the stored value keeps them.
            try:
                regex_flags = DOTALL if plugins_settings[setting].get("type") == "file" else 0
                if not self.__ignore_regex_check and re_search(plugins_settings[setting]["regex"], value_for_validation(setting, value), regex_flags) is None:
                    report_error(translated("config_check.flash.variable_not_valid", key=key) or f"Variable {key} is not valid.")
                    reject_value(key)
            except RegexError as e:
                regex = plugins_settings[setting]["regex"]
                report_error(
                    translated("config_check.flash.invalid_regex", setting=setting, regex=regex, error=e)
                    or f"Invalid regex for setting {setting}: {regex}. Ignoring regex check: {e}"
                )
                reject_value(key)

        # Cross-key rule, so it runs once after the per-key loop, on the save's complete desired
        # state. An ENABLED greylist with no entries denies EVERY request: nothing matches, so
        # greylist.lua:209 falls through to `self:ret(true, "not in greylist", get_deny_status())`,
        # and `preread` (:212) routes stream traffic through the same access(), so L4 goes dark too.
        # Turning USE_GREYLIST on is one click on the compose shelf and nothing warns, which is why
        # this is refused server-side rather than explained in a tooltip. Only the *flip* is
        # refused: an already-enabled scope is never re-checked here (both save paths strip
        # unchanged keys from `to_check`), so this can never block an unrelated edit. `reject_value`
        # reverts just this key -- every other greylist edit in the same save is kept, which is what
        # lets the user add entries and enable in two saves.
        if "USE_GREYLIST" in to_check and variables.get("USE_GREYLIST") == "yes":
            # Derived, not hardcoded: `multivalue` is exactly the ten entry lists (the five direct
            # ones plus their `_URLS` downloader variants) and excludes GREYLIST_RDNS_GLOBAL, which
            # is a `check` and feeds no entry. A greylist setting added later is covered for free.
            entry_keys = [k for k, data in plugins_settings.items() if k.startswith("GREYLIST_") and data.get("type") == "multivalue"]
            # An entry stored on the scope counts even when this save does not post it.
            if entry_keys and not any(str(variables.get(k, config.get(k, {}).get("value", "")) or "").strip() for k in entry_keys):
                report_error(
                    translated("config_check.flash.greylist_without_entries")
                    or (
                        "USE_GREYLIST was not enabled: a greylist with no entries denies every request, "
                        "including yours. Add at least one GREYLIST_IP, GREYLIST_RDNS, GREYLIST_ASN, "
                        "GREYLIST_USER_AGENT or GREYLIST_URI value (or a *_URLS source to download one) "
                        "and save, then enable the greylist."
                    )
                )
                reject_value("USE_GREYLIST")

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
            config_token = self.__api_client.get_config_token()
        services = self.get_services(methods=False, with_drafts=True)
        conflict = server_name_conflict(services, variables["SERVER_NAME"])
        if conflict:
            return conflict, 1
        conflict = service_prefix_conflict(services, variables["SERVER_NAME"])
        if conflict:
            return conflict, 1

        services.append(variables | {"IS_DRAFT": "yes" if is_draft else "no"})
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
        if not old_server_name.split():
            return original_name_missing(), 1
        if config_token is None:
            config_token = self.__api_client.get_config_token()
        services = self.get_services(methods=False, with_drafts=True)
        server_name_splitted = variables["SERVER_NAME"].split()
        old_server_name_splitted = old_server_name.split()
        renamed = server_name_splitted[0] != old_server_name_splitted[0]
        conflict = server_name_conflict(services, variables["SERVER_NAME"], ignore=old_server_name_splitted[0])
        if conflict:
            return conflict, 1
        services = [service for service in services if service["SERVER_NAME"].split()[0] != old_server_name_splitted[0]]
        if renamed:
            conflict = service_prefix_conflict(services, variables["SERVER_NAME"])
            if conflict:
                return conflict, 1

        services.append(variables | {"IS_DRAFT": "yes" if is_draft else "no"})
        config = self.get_config(global_only=True, methods=False)

        if renamed:
            for k in config.copy():
                if k.startswith(f"{old_server_name_splitted[0]}_"):
                    config.pop(k)

        ret = self.gen_conf(
            config,
            services,
            check_changes=check_changes,
            changed_service=server_name_splitted[0],
            override_method=override_method,
            file_name_map=file_name_map,
            draft_settings=draft_settings,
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
            config_token = self.__api_client.get_config_token()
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
        token = self.__api_client.get_config_token()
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
            if k.startswith(f"{service_name}_"):
                new_env.pop(k)

                for service in new_services:
                    if k in service:
                        service.pop(k)

        ret = self.gen_conf(new_env, new_services, check_changes=check_changes, override_method=override_method, config_token=token)
        if isinstance(ret, str):
            return ret, 1
        return f"Configuration for {service_name} has been deleted.", 0
