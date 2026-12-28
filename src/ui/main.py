#!/usr/bin/env python3
from contextlib import suppress
from atexit import register
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from importlib.util import module_from_spec, spec_from_file_location
from ipaddress import ip_address
from itertools import chain
from json import dumps, loads
from operator import itemgetter
from os import getenv, getpid, sep
from os.path import abspath, join
from re import fullmatch, split as resplit
from secrets import token_urlsafe
from signal import SIGINT, signal, SIGTERM
from sys import path as sys_path, modules as sys_modules
from threading import Lock
from time import time
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from app.models.safe_session_cache import SafeFileSystemCache
from flask import Blueprint, Flask, Response, before_render_template, g, jsonify, make_response, redirect, render_template, request, session, url_for

try:
    from flask_compress import Compress
except ModuleNotFoundError as e:  # Alpine's python3 is built without _zstd; Flask-Compress imports it on 3.14+ and the UI only uses br and gzip
    if e.name != "_zstd":
        raise
    from types import ModuleType

    # Stub only while Flask-Compress loads, so later importers (urllib3) still see zstd as unavailable
    sys_modules["compression.zstd"] = ModuleType("compression.zstd")
    try:
        from flask_compress import Compress
    finally:
        del sys_modules["compression.zstd"]
from markupsafe import Markup
from flask_login import current_user, LoginManager, login_required, logout_user
from flask_session import Session
from flask_wtf.csrf import CSRFProtect, CSRFError
from jinja2 import ChoiceLoader, FileSystemLoader
from werkzeug.routing.exceptions import BuildError

from common_utils import get_version, is_newer_version_available  # type: ignore
from reload_outcome import parse_failover_message  # type: ignore

from app.html_pattern import v_safe_pattern
from app.models.biscuit import BiscuitMiddleware, _internal_error_response
from app.models.reverse_proxied import ReverseProxied
from app.models.session_cookie import use_per_request_cookie

from app.dependencies import BW_CONFIG, DATA, DB, CORE_PLUGINS_PATH, EXTERNAL_PLUGINS_PATH, PRO_PLUGINS_PATH, safe_reload_plugins
from app.models.models import AnonymousUser
from app.utils import (
    BISCUIT_PUBLIC_KEY_FILE,
    COLUMNS_PREFERENCES_DEFAULTS,
    LIB_DIR,
    LOGGER,
    is_static_path,
    _sanitize_internal_next,
    flash,
    get_blacklisted_settings,
    get_filtered_settings,
    get_latest_stable_release,
    can_delete_service,
    get_multiples,
    handle_stop,
    human_readable_number,
    is_editable_method,
    is_plugin_active,
    is_session_revoked,
    is_ui_api_method,
    stop,
    restart_workers,
)
from app.lang_config import SUPPORTED_LANGUAGES
from app.support_bundle import read_plugin_version

from app.routes.about import about
from app.raw_drafts import REDACTED_ENV_PREFIX, REDACTED_FORM_FIELD, env_setting_line
from app.routes.bans import bans
from app.routes.cache import cache
from app.routes.configs import configs
from app.routes.crowdsec import crowdsec
from app.routes.global_settings import global_settings
from app.routes.home import home
from app.routes.instances import instances
from app.routes.jobs import jobs
from app.routes.login import login
from app.routes.logout import logout, logout_page
from app.routes.logs import _list_log_files, logs
from app.routes.plugins import plugins
from app.routes.pro import pro
from app.routes.profile import profile
from app.routes.reports import reports
from app.routes.services import services
from app.routes.setup import setup
from app.routes.totp import totp
from app.routes.support import support
from app.routes.templates import templates as templates_bp
from app.routes.utils import (
    active_config_tasks,
    get_redis_client as get_ui_redis_client,
    mask_render_context,
    session_storage_due,
)

BLUEPRINTS = (
    about,
    services,
    profile,
    jobs,
    reports,
    crowdsec,
    totp,
    home,
    logout,
    instances,
    plugins,
    global_settings,
    pro,
    cache,
    logs,
    login,
    configs,
    templates_bp,
    bans,
    setup,
    support,
)

signal(SIGINT, handle_stop)
signal(SIGTERM, handle_stop)

HOOKS = {
    "before_request": {
        "key": "BEFORE_REQUEST_HOOKS",
        "log_prefix": "Before-request",
    },
    "after_request": {
        "key": "AFTER_REQUEST_HOOKS",
        "log_prefix": "After-request",
    },
    "teardown_request": {
        "key": "TEARDOWN_REQUEST_HOOKS",
        "log_prefix": "Teardown-request",
    },
    "context_processor": {
        "key": "CONTEXT_PROCESSOR_HOOKS",
        "log_prefix": "Context-processor",
    },
    # New: per-request JavaScript providers from plugins
    # A hook function named `scripts` in a plugin's ui/hooks.py can return:
    # { "src": ["/path.js", {"src": "/mod.js", "type": "module"}], "inline": "console.log('hi')" }
    # These are aggregated and exposed as `extra_scripts` and `custom_js` in templates.
    "scripts": {
        "key": "SCRIPTS_HOOKS",
        "log_prefix": "Scripts",
    },
    # New: per-request CSS providers from plugins
    # A hook function named `styles` in a plugin's ui/hooks.py can return:
    # { "href": ["/path.css", {"href": "/print.css", "media": "print"}], "inline": ".x{display:none}" }
    # These are aggregated and exposed as `extra_styles` and `custom_css` in templates.
    "styles": {
        "key": "STYLES_HOOKS",
        "log_prefix": "Styles",
    },
}

DB_CHECK_MIN_INTERVAL_SECONDS = 2.0
DB_CHECK_STALE_INTERVAL_SECONDS = 30.0
DB_CHECK_LAST_RUN_KEY = "DB_STATE_CHECK_LAST_RUN"
DB_CHECK_RUNNING_KEY = "DB_STATE_CHECK_RUNNING"

# Flask serves app/static/* at the URL root (static_url_path="/"); before_request short-circuits these.
# Shared thread pool executors for background tasks to prevent thread spawning on every request
_db_check_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="bw-ui-db-check")
_periodic_tasks_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bw-ui-periodic")
_user_access_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="bw-ui-access")
_config_tasks_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bw-ui-config")

_db_check_lock = Lock()
_db_check_future = None
_db_check_next_allowed = 0.0

_SESSION_CLEANUP_INTERVAL_SECONDS = 3600.0
_session_cleanup_last_run = 0.0

_restart_workers_lock = Lock()
_restart_workers_future = None
_restart_workers_next_allowed = 0.0
RESTART_WORKERS_MIN_INTERVAL_SECONDS = 10.0
BW_VERSION = get_version()


def _static_cache_control(version_arg: str | None, version: str) -> str | None:
    if version_arg == version:
        return "public, max-age=31536000, immutable"
    return None


def _shutdown_executors():
    """Shutdown all thread pool executors on application exit."""
    _db_check_executor.shutdown(wait=False)
    _periodic_tasks_executor.shutdown(wait=False)
    _user_access_executor.shutdown(wait=False)
    _config_tasks_executor.shutdown(wait=False)
    with suppress(Exception):
        DB.close()


register(_shutdown_executors)


SIZE_MULTIPLIERS = {
    "": 1,
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "ki": 1024,
    "kib": 1024,
    "m": 1024**2,
    "mb": 1024**2,
    "mi": 1024**2,
    "mib": 1024**2,
    "g": 1024**3,
    "gb": 1024**3,
    "gi": 1024**3,
    "gib": 1024**3,
    "t": 1024**4,
    "tb": 1024**4,
    "ti": 1024**4,
    "tib": 1024**4,
}


def parse_size_to_bytes(size: str) -> int:
    """
    Parse a size string to bytes.

    Examples:
    - "52428800"
    - "50M", "50MB", "50 MiB"
    - "1G", "1GiB"
    """
    match = fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*", size)
    if not match:
        raise ValueError("invalid format")

    value = float(match.group(1))
    unit = match.group(2).lower()
    multiplier = SIZE_MULTIPLIERS.get(unit)
    if multiplier is None:
        raise ValueError("invalid unit")

    bytes_value = int(value * multiplier)
    if bytes_value <= 0:
        raise ValueError("non-positive size")
    return bytes_value


def should_replace_blueprint(existing, new):
    """Tell whether `new` takes the place of the already registered blueprint `existing` of the same name.

    plugin_priority arbitrates between sources: PRO plugin (2) over external plugin (1) over core plugin and the
    built-in UI blueprints (0). Equal priorities only replace each other when both were loaded from a plugin
    folder (`import_path` is set by refresh_app_context): that is a reload of the plugin after an update, and the
    caller picks one blueprint per name, so the new one is the current one. A built-in UI blueprint is never
    replaced at its own priority.
    """
    existing_priority = getattr(existing, "plugin_priority", 0)
    new_priority = getattr(new, "plugin_priority", 0)
    if new_priority != existing_priority:
        return new_priority > existing_priority
    return hasattr(existing, "import_path") and hasattr(new, "import_path")


class DynamicFlask(Flask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # blueprint name -> (url rules, view function endpoints) added while registering it
        self._blueprint_owned = {}

    def create_global_jinja_loader(self):
        """
        Override Flask's default template loader creation so that
        blueprint template folders (especially plugins) take precedence
        over the application's global template folder.
        """
        LOGGER.debug("Creating global jinja loader with custom blueprint priority handling")
        # Collect loaders from each blueprint in descending order of 'plugin_priority'
        # (or zero if not set).
        blueprint_loaders = []
        for name, bp in self.blueprints.items():
            if bp.template_folder is not None:
                # If the blueprint doesn't provide a custom loader,
                # create a FileSystemLoader pointed at its template folder.
                loader = bp.jinja_loader
                if loader is None:
                    template_path = abspath(bp.template_folder)
                    loader = FileSystemLoader(template_path)
                    LOGGER.debug(f"Created FileSystemLoader for blueprint '{name}' with path: {template_path}")
                else:
                    LOGGER.debug(f"Using existing jinja_loader for blueprint '{name}'")
                # Priority: higher means we want it searched first.
                priority = getattr(bp, "plugin_priority", 0)
                LOGGER.debug(f"Blueprint '{name}' has plugin_priority: {priority}")
                blueprint_loaders.append((priority, loader))

        # Sort blueprint loaders descending by priority
        blueprint_loaders.sort(key=itemgetter(0), reverse=True)
        loaders_in_order = [ldr for (_prio, ldr) in blueprint_loaders]
        LOGGER.debug(f"Blueprint loaders sorted by priority: {[p for p, _ in blueprint_loaders]}")

        # Finally, add the app's own jinja_loader (which handles the global templates folder)
        # at the end. This ensures plugin templates overshadow global templates if names clash.
        if self.jinja_loader is not None:
            loaders_in_order.append(self.jinja_loader)
            LOGGER.debug("App's jinja_loader appended to the end of loaders list")

        final_loader = ChoiceLoader(loaders_in_order)
        LOGGER.debug("Global jinja loader created successfully")
        return final_loader

    def _remove_blueprint(self, name):
        """Drop a registered blueprint with the URL rules, view functions and per-blueprint handlers it added."""
        prefix = f"{name}."
        del self.blueprints[name]
        # A blueprint can also add rules outside its own namespace from a record_once callback (a bare `/<name>` alias
        # whose endpoint is the plain blueprint name), so drop what its registration recorded, not only `<name>.*`.
        owned_rules, owned_endpoints = self._blueprint_owned.pop(name, ([], set()))
        owned_rule_ids = {id(rule) for rule in owned_rules}
        by_endpoint = self.url_map._rules_by_endpoint
        for endpoint in list(by_endpoint):
            by_endpoint[endpoint] = [rule for rule in by_endpoint[endpoint] if id(rule) not in owned_rule_ids and not endpoint.startswith(prefix)]
            if not by_endpoint[endpoint]:
                del by_endpoint[endpoint]
        # Werkzeug has no way to remove a rule from its matcher, so rebuild it from the rules that are left
        # (a stale rule would still match and send the request to a view function that no longer exists).
        self.url_map._matcher = type(self.url_map._matcher)(self.url_map.merge_slashes)
        for rule in self.url_map.iter_rules():
            if not rule.build_only:
                self.url_map._matcher.add(rule)
        self.url_map._remap = True
        for endpoint in [endpoint for endpoint in self.view_functions if endpoint in owned_endpoints or endpoint.startswith(prefix)]:
            del self.view_functions[endpoint]
        # Flask appends a blueprint's handlers to these on every registration, so a replacement would run them twice
        for handlers in (
            self.before_request_funcs,
            self.after_request_funcs,
            self.teardown_request_funcs,
            self.url_default_functions,
            self.url_value_preprocessors,
            self.template_context_processors,
            self.error_handler_spec,
        ):
            for key in [key for key in handlers if key == name or (isinstance(key, str) and key.startswith(prefix))]:
                del handlers[key]

    def register_blueprint(self, blueprint, **options):
        # Check if a blueprint with this name is already registered.
        if blueprint.name in self.blueprints:
            existing_bp = self.blueprints[blueprint.name]
            if should_replace_blueprint(existing_bp, blueprint):
                LOGGER.debug(
                    f"Replacing blueprint '{blueprint.name}': priority {getattr(blueprint, 'plugin_priority', 0)} over {getattr(existing_bp, 'plugin_priority', 0)}"
                )
                self._remove_blueprint(blueprint.name)
            else:
                LOGGER.debug(
                    f"Skipping blueprint '{blueprint.name}' with priority {getattr(blueprint, 'plugin_priority', 0)} "
                    f"(existing priority {getattr(existing_bp, 'plugin_priority', 0)})"
                )
                return  # Do not register a lower-priority blueprint, nor an equal-priority one that is not a reload of a plugin.

        # Allow registration even after first request by temporarily resetting the flag.
        original_got_first = self._got_first_request
        self._got_first_request = False
        rules_before = {id(rule) for rule in self.url_map.iter_rules()}
        endpoints_before = set(self.view_functions)
        try:
            result = super().register_blueprint(blueprint, **options)
        finally:
            self._got_first_request = original_got_first
            self._blueprint_owned[blueprint.name] = (
                [rule for rule in self.url_map.iter_rules() if id(rule) not in rules_before],
                set(self.view_functions) - endpoints_before,
            )
        return result


def register_plugin_blueprints(app, blueprint_registry):
    """Register the blueprints picked by refresh_app_context, replacing the ones already registered when the priority allows it."""
    for bp_name, bp in blueprint_registry.items():
        # Check if we should replace existing blueprint (DynamicFlask.register_blueprint removes the old one)
        if bp_name in app.blueprints and not should_replace_blueprint(app.blueprints[bp_name], bp):
            LOGGER.debug(
                f"Skipping registration for '{bp_name}' (priority {getattr(bp, 'plugin_priority', 0)}, existing {getattr(app.blueprints[bp_name], 'plugin_priority', 0)})"
            )
            continue

        # Register the blueprint
        app.register_blueprint(bp)
        LOGGER.debug(f"Registered blueprint '{bp_name}' with priority {getattr(bp, 'plugin_priority', 0)}")

        # Add to extra pages if it has a root route
        for rule in app.url_map.iter_rules():
            if rule.endpoint.startswith(f"{bp_name}.") and str(rule) == f"/{bp_name}" and bp_name not in app.config["EXTRA_PAGES"]:
                app.config["EXTRA_PAGES"].append(bp_name)
                break

    # Reset Jinja2 environment to apply template changes
    app.jinja_env.cache = {}
    app.jinja_env.loader = app.create_global_jinja_loader()


def extra_page_menu_entries():
    """Sidebar entries that plugin blueprints declare for their page.

    A blueprint whose name differs from its plugin id sets `menu_entry = {"plugin": <plugin id>, "label": <text>, "i18n": <key>}`
    (`i18n` optional). The sidebar then shows `label` with the plugin's icon, like the breadcrumb of that page.
    """
    entries = {}
    for page in app.config["EXTRA_PAGES"]:
        entry = getattr(app.blueprints.get(page), "menu_entry", None)
        if not isinstance(entry, dict):
            continue
        plugin, label = entry.get("plugin"), entry.get("label")
        if isinstance(plugin, str) and plugin and isinstance(label, str) and label and isinstance(entry.get("i18n", ""), str):
            entries[page] = entry
    return entries


def deny_plugin_requests(module_name):
    """When a plugin's hooks fail to load, deny every request instead of serving without them: they may be an authorization check."""

    def fail_closed_before_request():
        LOGGER.error(f"Hooks of plugin module {module_name} failed to load, denying the request")
        return _internal_error_response()

    # Distinct module name so the dedupe of refresh_app_context keeps one stub per plugin
    fail_closed_before_request.__module__ = module_name
    app.config.setdefault(HOOKS["before_request"]["key"], []).append(fail_closed_before_request)


def refresh_app_context():
    """Refresh Flask app context by loading hooks and blueprints from plugins."""
    worker_pid = str(getpid())
    LOGGER.debug(f"Worker {worker_pid} refreshing context")
    DATA.load_from_file()

    # Initialize tracking structures if they don't exist
    if not hasattr(app, "original_blueprints"):
        app.original_blueprints = {bp.name: bp for bp in BLUEPRINTS}
    if not hasattr(app, "hook_sys_paths"):
        app.hook_sys_paths = {}
    if not hasattr(app, "plugin_sys_paths"):
        app.plugin_sys_paths = {}

    # Reset hooks
    for hook_info in HOOKS.values():
        app.config[hook_info["key"]] = []

    # Find all python files in ui directories (sorted for deterministic load order)
    core_ui_py_files = sorted(CORE_PLUGINS_PATH.glob("*/ui/hooks.py"))
    external_ui_py_files = sorted(EXTERNAL_PLUGINS_PATH.glob("*/ui/hooks.py"))
    pro_ui_py_files = sorted(PRO_PLUGINS_PATH.glob("*/ui/hooks.py"))
    core_bp_dirs = sorted(CORE_PLUGINS_PATH.glob("*/ui/blueprints"))
    external_bp_dirs = sorted(EXTERNAL_PLUGINS_PATH.glob("*/ui/blueprints"))
    pro_bp_dirs = sorted(PRO_PLUGINS_PATH.glob("*/ui/blueprints"))

    # Track active plugin paths and blueprints
    active_plugin_paths = set()
    active_hook_modules = set()
    plugin_blueprints = set()
    blueprint_registry = {}

    # --- LOAD HOOKS ---
    for py_file in chain(core_ui_py_files, external_ui_py_files, pro_ui_py_files):
        if not py_file.is_file():
            continue

        active_plugin_paths.add(py_file.parent.parent.parent)
        # Namespace the module name with the plugin directory to avoid collisions
        plugin_root = py_file.parents[1] if len(py_file.parents) >= 2 else py_file.parent
        module_name = f"bw_ui_hooks_{plugin_root.name}_{py_file.stem}"
        active_hook_modules.add(module_name)
        hook_dir = str(py_file.parent)

        try:
            proxy_file = py_file.parent / "hooks_proxy.py"
            target_file = proxy_file if proxy_file.exists() else py_file

            # Prepend plugin hook dir to sys.path for correct import resolution
            added_to_path = False
            if hook_dir not in sys_path:
                sys_path.insert(0, hook_dir)
                added_to_path = True
                app.hook_sys_paths[module_name] = hook_dir

            # Ensure we don't keep stale modules with the same dynamic name around
            if module_name in sys_modules:
                del sys_modules[module_name]

            # Also isolate a preloaded top-level "hooks" to avoid proxy importing the wrong one
            prev_hooks_mod = sys_modules.pop("hooks", None)

            spec = spec_from_file_location(module_name, target_file)
            if not spec or not spec.loader:
                LOGGER.warning(f"Could not load spec for file: {target_file}")
                # Restore any prior 'hooks' module
                if prev_hooks_mod is not None:
                    sys_modules["hooks"] = prev_hooks_mod
                deny_plugin_requests(module_name)
                continue

            hook_module = module_from_spec(spec)
            try:
                spec.loader.exec_module(hook_module)
            except Exception as exec_err:
                LOGGER.warning(f"Error executing module {target_file}: {exec_err}")
                # Restore any prior 'hooks' module
                if prev_hooks_mod is not None:
                    sys_modules["hooks"] = prev_hooks_mod
                else:
                    # Ensure we don't keep a plugin-specific 'hooks' leaked
                    sys_modules.pop("hooks", None)
                deny_plugin_requests(module_name)
                continue

            # Restore any prior 'hooks' module (avoid leaking current plugin 'hooks' globally)
            if prev_hooks_mod is not None:
                sys_modules["hooks"] = prev_hooks_mod
            else:
                sys_modules.pop("hooks", None)

            for hook_type, hook_info in HOOKS.items():
                if hasattr(hook_module, hook_type) and callable(getattr(hook_module, hook_type)):
                    hook_function = getattr(hook_module, hook_type)
                    app.config.setdefault(hook_info["key"], []).append(hook_function)
                    LOGGER.debug(f"{hook_info['log_prefix']} hook '{hook_type}' from {py_file} loaded")

            # Remove the path we added
            if added_to_path and hook_dir in sys_path:
                sys_path.remove(hook_dir)
                app.hook_sys_paths.pop(module_name, None)
        except Exception as exc:
            LOGGER.error(f"Error loading potential hooks from {py_file}: {exc}")
            deny_plugin_requests(module_name)
            # Best-effort cleanup of 'hooks'
            with suppress(Exception):
                if "hooks" in sys_modules:
                    del sys_modules["hooks"]

    # --- CLEAN UP OBSOLETE HOOK PATHS ---
    for module_name, hook_dir in list(app.hook_sys_paths.items()):
        if module_name not in active_hook_modules and hook_dir in sys_path:
            sys_path.remove(hook_dir)
            del app.hook_sys_paths[module_name]
            LOGGER.debug(f"Removed {hook_dir} from sys.path for obsolete hook {module_name}")

    # Dedupe all hook lists by (module, qualname) to avoid duplicates across refreshes
    for hook_info in HOOKS.values():
        key = hook_info["key"]
        dedup, seen = [], set()
        for fn in app.config.get(key, []):
            ident = (getattr(fn, "__module__", ""), getattr(fn, "__qualname__", getattr(fn, "__name__", "")))
            if ident in seen:
                continue
            seen.add(ident)
            dedup.append(fn)
        app.config[key] = dedup

    # --- LOAD BLUEPRINTS ---
    base_pro = str(PRO_PLUGINS_PATH.resolve())
    base_ext = str(EXTERNAL_PLUGINS_PATH.resolve())
    # base_core not needed explicitly for detection, default priority is 0

    for bp_dir in chain(pro_bp_dirs, external_bp_dirs, core_bp_dirs):
        if not bp_dir.is_dir():
            continue

        active_plugin_paths.add(bp_dir.parent.parent.parent)
        blueprint_dir = str(bp_dir)

        # Compute priority based on directory location: pro (2) > external (1) > core (0)
        dir_str = str(bp_dir.resolve())
        priority = 2 if dir_str.startswith(base_pro) else (1 if dir_str.startswith(base_ext) else 0)

        # Prepend for correct import precedence during this load
        added_to_path = False
        if blueprint_dir not in sys_path:
            sys_path.insert(0, blueprint_dir)
            added_to_path = True

        for bp_file in bp_dir.glob("*.py"):
            if bp_file.name.endswith("_proxy.py"):
                continue

            try:
                proxy_file = bp_file.parent / f"{bp_file.stem}_proxy.py"
                # Namespace module name with plugin directory to avoid collisions
                plugin_root = bp_dir.parents[1] if len(bp_dir.parents) >= 2 else bp_dir.parent
                module_name = f"bw_ui_blueprint_{plugin_root.name}_{bp_file.stem}"
                target_file = proxy_file if proxy_file.exists() else bp_file

                # Clear stale dynamic module if present
                if module_name in sys_modules:
                    del sys_modules[module_name]

                spec = spec_from_file_location(module_name, target_file)
                if not spec or not spec.loader:
                    continue

                bp_module = module_from_spec(spec)
                spec.loader.exec_module(bp_module)

                bp_name = bp_file.stem
                if hasattr(bp_module, bp_name):
                    bp = getattr(bp_module, bp_name)
                    if isinstance(bp, Blueprint) or (
                        hasattr(bp, "name")
                        and hasattr(bp, "route")
                        and callable(getattr(bp, "route"))
                        and hasattr(bp, "register")
                        and callable(getattr(bp, "register"))
                    ):
                        plugin_blueprints.add(bp_name)

                        bp.plugin_priority = priority
                        bp.plugin_version = read_plugin_version(plugin_root)
                        bp.import_path = blueprint_dir
                        app.plugin_sys_paths[bp_name] = blueprint_dir

                        if bp.template_folder:
                            bp.template_folder = abspath(bp.template_folder)

                        if bp_name not in blueprint_registry or bp.plugin_priority > getattr(blueprint_registry[bp_name], "plugin_priority", 0):
                            blueprint_registry[bp_name] = bp
                            LOGGER.debug(f"Blueprint '{bp_name}' from {bp_file} registered with priority {bp.plugin_priority}")
                    else:
                        LOGGER.warning(f"Object '{bp_name}' in {bp_file} is not a valid Blueprint")
                else:
                    LOGGER.debug(f"No blueprint named '{bp_name}' found in {bp_file}")
            except Exception as exc:
                LOGGER.error(f"Error loading blueprint from {bp_file}: {exc}")

        # Remove the path we added
        if added_to_path and blueprint_dir in sys_path:
            sys_path.remove(blueprint_dir)

    # --- HANDLE BLUEPRINT CHANGES ---
    # Remove blueprints for deleted plugins
    for bp_name in list(app.blueprints.keys()):
        if bp_name not in plugin_blueprints and bp_name not in app.original_blueprints:
            # Clean up sys.path
            if bp_name in app.plugin_sys_paths and app.plugin_sys_paths[bp_name] in sys_path:
                sys_path.remove(app.plugin_sys_paths[bp_name])
                del app.plugin_sys_paths[bp_name]

            # Remove extra pages before the blueprint's rules are dropped.
            for rule in list(app.url_map.iter_rules()):
                if rule.endpoint.startswith(f"{bp_name}."):
                    if str(rule) == f"/{bp_name}" and bp_name in app.config["EXTRA_PAGES"]:
                        app.config["EXTRA_PAGES"].remove(bp_name)

            app._remove_blueprint(bp_name)

            LOGGER.debug(f"Blueprint '{bp_name}' was completely removed")

    # Restore original blueprints if missing
    for bp_name, bp in app.original_blueprints.items():
        if bp_name not in app.blueprints:
            app.register_blueprint(bp)
            LOGGER.debug(f"Re-registered original blueprint '{bp_name}'")

    register_plugin_blueprints(app, blueprint_registry)

    # Remove other legacy flags
    if "NEEDS_CONTEXT_REFRESH" in DATA:
        del DATA["NEEDS_CONTEXT_REFRESH"]

    LOGGER.debug(f"Worker {worker_pid} completed context refresh")


# Flask app
app = DynamicFlask(__name__, static_url_path="/", static_folder="app/static", template_folder="app/templates")
app.logger = LOGGER

with app.app_context():
    PROXY_NUMBERS = int(getenv("PROXY_NUMBERS", "1"))
    app.wsgi_app = ReverseProxied(app.wsgi_app, x_for=PROXY_NUMBERS, x_proto=PROXY_NUMBERS, x_host=PROXY_NUMBERS, x_prefix=PROXY_NUMBERS)

    if not LIB_DIR.joinpath(".flask_secret").is_file():
        LOGGER.error("The .flask_secret file is missing, exiting ...")
        stop(1)
    FLASK_SECRET = LIB_DIR.joinpath(".flask_secret").read_text(encoding="utf-8").strip()

    app.config["BISCUIT_PUBLIC_KEY_PATH"] = BISCUIT_PUBLIC_KEY_FILE.as_posix()

    app.config["CHECK_PRIVATE_IP"] = getenv("CHECK_PRIVATE_IP", "yes").lower() == "yes"
    app.config["SECRET_KEY"] = FLASK_SECRET

    # Host header allowlist (defense-in-depth). Space/comma separated list of allowed
    # Host values (wildcards like "*.example.com" supported). Empty = disabled/permissive.
    _raw_allowed_hosts = getenv("UI_ALLOWED_HOSTS", "").strip()
    app.config["ALLOWED_HOSTS"] = [h for h in resplit(r"[\s,]+", _raw_allowed_hosts) if h] if _raw_allowed_hosts else []
    if app.config["ALLOWED_HOSTS"]:
        LOGGER.info(f"UI Host header allowlist enabled: {app.config['ALLOWED_HOSTS']}")

    app.config["SESSION_COOKIE_PATH"] = "/"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    # Strict defaults; the session interface below picks the real name and Secure flag per request
    app.config["SESSION_COOKIE_NAME"] = "__Host-bw_ui_session"
    app.config["SESSION_COOKIE_SECURE"] = True

    # The Flask-Login remember cookie is disabled. It carried only the username, HMAC'd with a
    # static secret, for 365 days, touched no server-side state, and so outlived logout, password
    # change and session revocation. "Remember me" is now session.permanent (login.py), bounded by
    # SESSION_LIFETIME_HOURS / SESSION_ABSOLUTE_HOURS and revocable like any other session.
    # Pointing REMEMBER_COOKIE_NAME at a name no browser will ever send keeps has_cookie in
    # flask_login's _load_user permanently False, so a legacy token already sitting in a browser is
    # dead on the first request after upgrade rather than getting one free authenticated request.
    # The name deliberately has no __Host- prefix: strong session protection can still emit a
    # deletion header for it, which is inert unprefixed but would be rejected outright by the UA
    # if prefixed.
    app.config["REMEMBER_COOKIE_NAME"] = "bw_ui_remember_disabled"

    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 86400
    default_max_content_length = 50 * 1024 * 1024  # 50 MB
    raw_max_content_length = getenv("UI_MAX_CONTENT_LENGTH", getenv("MAX_CONTENT_LENGTH", str(default_max_content_length)))
    try:
        max_content_length = parse_size_to_bytes(raw_max_content_length)
    except ValueError:
        max_content_length = default_max_content_length
        LOGGER.warning(f"Invalid MAX_CONTENT_LENGTH value ({raw_max_content_length}), defaulting to {default_max_content_length} bytes (50 MB)")
    app.config["MAX_CONTENT_LENGTH"] = max_content_length

    # Session management
    try:
        session_lifetime_hours = float(getenv("SESSION_LIFETIME_HOURS", "12"))
    except ValueError:
        session_lifetime_hours = 12.0
        LOGGER.warning("Invalid SESSION_LIFETIME_HOURS, defaulting to 12h")

    try:
        session_absolute_hours = float(getenv("SESSION_ABSOLUTE_HOURS", "168"))
    except ValueError:
        session_absolute_hours = 168.0
        LOGGER.warning("Invalid SESSION_ABSOLUTE_HOURS, defaulting to 168h (7 days)")
    if session_absolute_hours < session_lifetime_hours:
        LOGGER.warning(
            "SESSION_ABSOLUTE_HOURS (%s) is lower than SESSION_LIFETIME_HOURS (%s); clamping to the latter", session_absolute_hours, session_lifetime_hours
        )
        session_absolute_hours = session_lifetime_hours

    try:
        session_rolling_hours = float(getenv("SESSION_ROLLING_HOURS", "0"))
    except ValueError:
        session_rolling_hours = 0.0
        LOGGER.warning("Invalid SESSION_ROLLING_HOURS, defaulting to 0 (disabled)")
    if session_rolling_hours < 0:
        session_rolling_hours = 0.0

    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=session_lifetime_hours)
    app.config["SESSION_REFRESH_EACH_REQUEST"] = True
    app.config["SESSION_ABSOLUTE_SECONDS"] = int(session_absolute_hours * 3600)
    app.config["SESSION_ROLLING_SECONDS"] = int(session_rolling_hours * 3600)
    app.config["SESSION_ID_LENGTH"] = 64

    session_cache_dir = LIB_DIR.joinpath("ui_sessions_cache")
    session_timeout = int(app.config["PERMANENT_SESSION_LIFETIME"].total_seconds())

    # Same helper the routes use, so the worker ends up with one memoised client and one
    # connection pool instead of a session pool plus a per-request one.
    redis_client = get_ui_redis_client()
    session_fallback_cache = None
    if redis_client:
        LOGGER.debug("Using Redis as session backend")
        app.config["SESSION_TYPE"] = "redis"
        app.config["SESSION_REDIS"] = redis_client
        app.config["SESSION_KEY_PREFIX"] = "bunkerweb_ui_session:"
        session_fallback_cache = SafeFileSystemCache(cache_dir=session_cache_dir, threshold=0, default_timeout=session_timeout)
    else:
        # get_redis_client returns None for both "disabled" and "unreachable"; only the second
        # is worth a WARNING, because this worker is now pinned to file sessions for its life.
        if BW_CONFIG.get_config(global_only=True, methods=False, filtered_settings=("USE_REDIS",)).get("USE_REDIS", "no") == "yes":
            LOGGER.warning("Redis configured but unavailable for sessions, falling back to FileSystemCache")
        LOGGER.debug("Using FileSystemCache as session backend")
        app.config["SESSION_TYPE"] = "cachelib"
        app.config["SESSION_CACHELIB"] = SafeFileSystemCache(cache_dir=session_cache_dir, threshold=0, default_timeout=session_timeout)
    sess = Session()
    sess.init_app(app)

    app.config.update(
        COMPRESS_ALGORITHM=["br", "gzip"],
        # Static files are streamed responses and use this list; its default has no gzip.
        COMPRESS_ALGORITHM_STREAMING=["br", "gzip"],
        COMPRESS_BR_LEVEL=4,
        COMPRESS_LEVEL=6,
        COMPRESS_MIN_SIZE=1024,
        # Do not compress authenticated HTML: it carries CSRF tokens and echoed user input.
        COMPRESS_MIMETYPES=[
            "text/css",
            "text/javascript",
            "application/javascript",
            "application/json",
            "application/geo+json",
            "image/svg+xml",
            "font/woff",
            "font/woff2",
            "font/ttf",
            "application/vnd.ms-fontobject",
            "text/plain",
        ],
    )
    Compress(app)

    # Flask-Session picks the backend from SESSION_TYPE and never revisits it, so a Redis that
    # dies or fills up after this point makes every request raise. Same parameters as the
    # interface it replaces, plus the local cache it falls back to.
    if session_fallback_cache is not None:
        # Imported here rather than at module scope so booting the UI never hard-depends on the
        # redis package, the same way common_utils treats it. This branch only runs once a Redis
        # client exists.
        from app.models.resilient_session import ResilientRedisSessionInterface

        app.session_interface = ResilientRedisSessionInterface(
            app,
            client=redis_client,
            fallback=session_fallback_cache,
            logger=LOGGER,
            key_prefix=app.config["SESSION_KEY_PREFIX"],
            use_signer=app.config.get("SESSION_USE_SIGNER", False),
            permanent=app.config.get("SESSION_PERMANENT", True),
            sid_length=app.config["SESSION_ID_LENGTH"],
            serialization_format=app.config.get("SESSION_SERIALIZATION_FORMAT", "msgpack"),
        )

    # SESSION_REFRESH_EACH_REQUEST makes flask-session's should_set_storage return True on
    # every request, so an untouched session is rewritten to the store even for a static
    # asset. Throttle the expiry-only refreshes; a modified session still writes at once,
    # which leaves login, logout and _rotate_session_id untouched.
    _session_lifetime_seconds = app.config["PERMANENT_SESSION_LIFETIME"].total_seconds()

    def _throttled_should_set_storage(flask_app, flask_session) -> bool:
        return session_storage_due(flask_session, _session_lifetime_seconds)

    app.session_interface.should_set_storage = _throttled_should_set_storage

    # Reached through BunkerWeb and directly over HTTP, the same worker needs both cookie flavours
    use_per_request_cookie(app.session_interface)

    biscuit = BiscuitMiddleware(app)

    login_manager = LoginManager()
    login_manager.session_protection = "strong"
    login_manager.init_app(app)
    login_manager.login_view = "login.login_page"
    login_manager.anonymous_user = AnonymousUser

    # CSRF protection
    app.config["WTF_CSRF_METHODS"] = ("POST",)
    app.config["WTF_CSRF_SSL_STRICT"] = False
    # Align the CSRF token lifetime with the session so a form left open is not rejected before the session expires
    app.config["WTF_CSRF_TIME_LIMIT"] = int(app.config["PERMANENT_SESSION_LIFETIME"].total_seconds())
    csrf = CSRFProtect()
    csrf.init_app(app)

    def lift_form_field_limit():
        # Flask caps a single non-file form field at 500 kB, below MAX_CONTENT_LENGTH (Easy Resolve posts more).
        # Only signed-in users get the larger cap, so the login form keeps the default.
        if request.method == "POST" and current_user.is_authenticated:
            request.max_form_memory_size = app.config["MAX_CONTENT_LENGTH"]

    # Must run before CSRFProtect's hook, which parses the form
    app.before_request_funcs.setdefault(None, []).insert(0, lift_form_field_limit)

    app.config["EXTRA_PAGES"] = ["crowdsec"]

    def custom_url_for(endpoint, **values):
        if endpoint:
            try:
                # A directory base (img/flags) gets file names appended in JS, so it must stay query-free
                if endpoint == "static" and not app.debug and "." in values.get("filename", "").rstrip("/").rsplit("/", 1)[-1]:
                    values.setdefault("v", BW_VERSION)
                if endpoint not in ("static", "index", "loading", "check", "check_reloading") and not endpoint.endswith("_page"):
                    return url_for(f"{endpoint}.{endpoint}_page", **values)
                return url_for(endpoint, **values)
            except BuildError as e:
                LOGGER.debug(f"Couldn't build the URL for {endpoint}: {e}")
        return "#"

    app.jinja_env.filters["v_safe_pattern"] = v_safe_pattern

    # Declare functions for jinja2
    app.jinja_env.globals.update(
        get_multiples=get_multiples,
        get_filtered_settings=get_filtered_settings,
        env_setting_line=env_setting_line,
        redacted_env_prefix=REDACTED_ENV_PREFIX,
        redacted_form_field=REDACTED_FORM_FIELD,
        get_blacklisted_settings=get_blacklisted_settings,
        get_plugins_settings=BW_CONFIG.get_plugins_settings,
        human_readable_number=human_readable_number,
        is_editable_method=is_editable_method,
        url_for=custom_url_for,
        is_plugin_active=is_plugin_active,
        is_ui_api_method=is_ui_api_method,
        can_delete_service=can_delete_service,
    )

    app.config.update({hook_info["key"]: [] for hook_info in HOOKS.values()})

    DATA.load_from_file()
    DATA.update({"FORCE_RELOAD_PLUGIN": False, "IS_RELOADING_PLUGINS": False})
    refresh_app_context()


@before_render_template.connect_via(app)
def mask_secrets_for_readers(_app, template, context, **extra):
    # The one place that keeps the stored value of a secret setting out of every page a user without `write` receives
    mask_render_context(context)


@app.context_processor
def inject_variables():
    app_env = getattr(g, "_env", {}).copy()
    for hook in app.config["CONTEXT_PROCESSOR_HOOKS"]:
        try:
            resp = hook()
            if resp:
                app_env = {**app_env, **resp}
        except Exception:
            LOGGER.exception("Error in context_processor hook")

    # Aggregate JavaScript from plugin `scripts` hooks
    extra_scripts = list(app_env.get("extra_scripts", []))
    custom_js = []

    for hook in app.config.get("SCRIPTS_HOOKS", []):
        try:
            payload = hook()
            if not payload:
                continue
            # Collect external script URLs or mappings
            srcs = payload.get("src") if isinstance(payload, dict) else None
            if isinstance(srcs, (list, tuple)):
                for s in srcs:
                    extra_scripts.append(s)
            elif isinstance(srcs, str):
                extra_scripts.append(srcs)

            # Collect inline JS (string or list)
            inline = payload.get("inline") if isinstance(payload, dict) else None
            if isinstance(inline, str):
                custom_js.append(inline)
            elif isinstance(inline, (list, tuple)):
                for chunk in inline:
                    if chunk:
                        custom_js.append(chunk)
        except Exception:
            LOGGER.exception("Error in scripts hook")

    # Aggregate CSS from plugin `styles` hooks
    extra_styles = list(app_env.get("extra_styles", []))
    custom_css = []

    for hook in app.config.get("STYLES_HOOKS", []):
        try:
            payload = hook()
            if not payload:
                continue
            # Collect external stylesheet URLs or mappings
            hrefs = payload.get("href") if isinstance(payload, dict) else None
            if isinstance(hrefs, (list, tuple)):
                for h in hrefs:
                    extra_styles.append(h)
            elif isinstance(hrefs, str):
                extra_styles.append(hrefs)

            # Collect inline CSS (string or list)
            inline = payload.get("inline") if isinstance(payload, dict) else None
            if isinstance(inline, str):
                custom_css.append(inline)
            elif isinstance(inline, (list, tuple)):
                for chunk in inline:
                    if chunk:
                        custom_css.append(chunk)
        except Exception:
            LOGGER.exception("Error in styles hook")

    # Always provide keys for templates
    app_env["extra_scripts"] = extra_scripts
    app_env["custom_js"] = custom_js
    app_env["extra_styles"] = extra_styles
    app_env["custom_css"] = custom_css

    g._env = app_env

    return app_env


@login_manager.user_loader
def load_user(username):
    ui_user = DB.get_ui_user(username=username)
    if not ui_user:
        LOGGER.warning(f"Couldn't get the user {username} from the database.")
        return None

    ui_user.list_roles = [role.role_name for role in ui_user.roles]
    ui_user.list_permissions = []
    for role in ui_user.list_roles:
        ui_user.list_permissions.extend(DB.get_ui_role_permissions(role))
    ui_user.list_permissions = set(ui_user.list_permissions)

    if ui_user.totp_secret:
        ui_user.list_recovery_codes = [recovery_code.code for recovery_code in ui_user.recovery_codes]

        if (
            "totp-disable" not in request.path
            and "totp-refresh" not in request.path
            and session.get("totp_validated", False)
            and not ui_user.list_recovery_codes
        ):
            flash(
                Markup("""The two-factor authentication is enabled but no recovery codes are available, please refresh them:
<div class="mt-2 pt-2 border-top border-white">
    <a role='button' class='btn btn-sm btn-dark d-flex align-items-center' aria-pressed='true' href='{}'>here</a>
</div>""").format(url_for("profile.profile_page")),
                "error",
                save=False,
            )

    return ui_user


@app.errorhandler(CSRFError)
def handle_csrf_error(_):
    """
    It takes a CSRFError exception as an argument, and returns a Flask response

    :param e: The exception object
    :return: A template with the error message and a 401 status code.
    """
    LOGGER.debug(format_exc())
    try:
        user_id = current_user.get_id()
    except (AssertionError, RuntimeError):
        user_id = "unknown"
    LOGGER.error(f"CSRF token is missing or invalid for {request.path} by {user_id}")
    response = logout_page()
    response.status_code = 303
    if not DB.get_ui_user():
        # No admin exists yet (e.g. mid-setup-wizard): there is no usable login page for
        # this reason to land on, so hand it to /setup directly instead.
        response.headers["Location"] = url_for("setup.setup_page", reason="session_expired")
    elif request.method == "POST":
        # A submitted form dies here rather than at the login check, because the CSRF
        # token lives in the session that just went away. logout_page() clears the
        # session and the response tells the browser to drop its cookies, so a flash
        # would not survive: the reason has to travel in the URL.
        response.headers["Location"] = url_for("login.login_page", reason="session_expired")
    return response


def update_latest_stable_release():
    latest_release = get_latest_stable_release()
    if latest_release:
        DATA["LATEST_VERSION"] = latest_release


def check_database_state(request_method: str, request_path: str):
    DATA.load_from_file()
    if (
        DB.database_uri
        and DB.readonly
        and (datetime.now().astimezone() - datetime.fromisoformat(DATA.get("LAST_DATABASE_RETRY", "1970-01-01T00:00:00")).astimezone() > timedelta(minutes=1))
    ):
        failed = False
        try:
            DB.retry_connection(pool_timeout=1)
            DB.retry_connection(log=False)
            LOGGER.info("The database is no longer read-only, defaulting to read-write mode")
        except BaseException:
            failed = True
            try:
                DB.retry_connection(readonly=True, pool_timeout=1)
                DB.retry_connection(readonly=True, log=False)
            except BaseException:
                if DB.database_uri_readonly:
                    with suppress(BaseException):
                        DB.retry_connection(fallback=True, pool_timeout=1)
                        DB.retry_connection(fallback=True, log=False)
        DATA.update(
            {
                "READONLY_MODE": failed,
                "LAST_DATABASE_RETRY": DB.last_connection_retry.isoformat() if DB.last_connection_retry else datetime.now().astimezone().isoformat(),
            }
        )
    elif (
        DB.database_uri
        and not DATA.get("READONLY_MODE", False)
        and request_method == "POST"
        and not ("/totp" in request_path or "/login" in request_path or request_path.startswith("/plugins/upload"))
    ):
        try:
            DB.test_write()
            DATA["READONLY_MODE"] = False
        except BaseException:
            DATA.update(
                {
                    "READONLY_MODE": True,
                    "LAST_DATABASE_RETRY": DB.last_connection_retry.isoformat() if DB.last_connection_retry else datetime.now().astimezone().isoformat(),
                }
            )
    else:
        try:
            DB.test_read()
        except BaseException:
            DATA["LAST_DATABASE_RETRY"] = DB.last_connection_retry.isoformat() if DB.last_connection_retry else datetime.now().astimezone().isoformat()


def schedule_database_state_check(request_method: str, request_path: str):
    global _db_check_future, _db_check_next_allowed
    now = time()
    with _db_check_lock:
        if now < _db_check_next_allowed:
            return
        if _db_check_future and not _db_check_future.done():
            return

        DATA.load_from_file()
        last_run_raw = DATA.get(DB_CHECK_LAST_RUN_KEY)
        last_run_ts = 0.0
        if isinstance(last_run_raw, (int, float)):
            last_run_ts = float(last_run_raw)
        elif isinstance(last_run_raw, str):
            with suppress(ValueError):
                last_run_ts = datetime.fromisoformat(last_run_raw).timestamp()

        running = bool(DATA.get(DB_CHECK_RUNNING_KEY, False))
        if running:
            if last_run_ts and now - last_run_ts >= DB_CHECK_STALE_INTERVAL_SECONDS:
                DATA[DB_CHECK_RUNNING_KEY] = False
                running = False
            else:
                return

        if last_run_ts and now - last_run_ts < DB_CHECK_MIN_INTERVAL_SECONDS:
            return

        run_started_iso = datetime.now().astimezone().isoformat()
        DATA.update(
            {
                DB_CHECK_RUNNING_KEY: True,
                DB_CHECK_LAST_RUN_KEY: run_started_iso,
            }
        )

        def _run_check():
            try:
                check_database_state(request_method, request_path)
            except BaseException:
                LOGGER.exception("Unexpected error while checking database state")
            finally:
                finished_iso = datetime.now().astimezone().isoformat()
                with _db_check_lock:
                    DATA.load_from_file()
                    DATA.update(
                        {
                            DB_CHECK_RUNNING_KEY: False,
                            DB_CHECK_LAST_RUN_KEY: finished_iso,
                        }
                    )

        _db_check_future = _db_check_executor.submit(_run_check)
        _db_check_next_allowed = now + DB_CHECK_MIN_INTERVAL_SECONDS


def schedule_restart_workers():
    global _restart_workers_future, _restart_workers_next_allowed
    with _restart_workers_lock:
        now = time()
        if now < _restart_workers_next_allowed:
            return
        if _restart_workers_future and not _restart_workers_future.done():
            return
        _restart_workers_future = _periodic_tasks_executor.submit(restart_workers)
        _restart_workers_next_allowed = now + RESTART_WORKERS_MIN_INTERVAL_SECONDS


def _delete_session_store_entry(sid: str) -> None:
    """Best-effort delete of a session store entry (Redis key or filesystem cache)."""
    if not sid:
        return
    interface = app.session_interface
    try:
        # The interface's own delete already covers whichever store backs it, including the
        # local one a failing Redis falls back to.
        interface._delete_session(interface._get_store_id(sid))
    except Exception:
        LOGGER.exception("Failed to delete session store entry during rotation/expiry")


def _rotate_session_id() -> None:
    """Mirror lua-resty-session rolling_timeout: generate a fresh session ID and drop the old store entry."""
    interface = app.session_interface
    regenerate = getattr(interface, "regenerate", None)
    if callable(regenerate):
        try:
            regenerate(session)
            session.modified = True
            return
        except Exception:
            LOGGER.exception("Failed to regenerate session id via session_interface; falling back to manual rotation")

    old_sid = getattr(session, "sid", None)
    new_sid = token_urlsafe(app.config.get("SESSION_ID_LENGTH", 64))
    _delete_session_store_entry(old_sid)
    try:
        session.sid = new_sid  # type: ignore[attr-defined]
    except Exception:
        LOGGER.exception("Failed to assign new session id during rotation; aborting rotation")
        return
    session.modified = True


def _enforce_session_lifetime() -> bool:
    """Mirror lua-resty-session absolute/rolling timeouts. Returns True if the session was invalidated."""
    if not current_user.is_authenticated:
        return False

    creation_date = session.get("creation_date")
    if not isinstance(creation_date, datetime):
        return False

    now = datetime.now().astimezone()
    absolute_seconds = app.config.get("SESSION_ABSOLUTE_SECONDS", 0)
    if absolute_seconds > 0 and (now - creation_date).total_seconds() > absolute_seconds:
        LOGGER.info("UI session for user %s exceeded SESSION_ABSOLUTE_HOURS, forcing logout", current_user.get_id())
        old_sid = getattr(session, "sid", None)
        logout_user()
        session.clear()
        _delete_session_store_entry(old_sid)
        return True

    rolling_seconds = app.config.get("SESSION_ROLLING_SECONDS", 0)
    if rolling_seconds > 0:
        last_rotated_at = session.get("last_rotated_at", creation_date)
        if isinstance(last_rotated_at, datetime) and (now - last_rotated_at).total_seconds() > rolling_seconds:
            _rotate_session_id()
            session["last_rotated_at"] = now
            session.permanent = True  # ensure the new id inherits the sliding TTL

    return False


def _host_allowed(host: str, allowed: list) -> bool:
    """Return True if the request Host matches the configured allowlist.

    Supports exact matches and "*.example.com" wildcards (which also match the bare
    domain). The port, if present, is ignored for comparison.
    """
    if not host:
        return False
    hostname = host.split(":", 1)[0].strip().lower()
    for entry in allowed:
        e = entry.strip().lower()
        if not e:
            continue
        if e == "*":
            return True
        e = e.split(":", 1)[0]
        if e.startswith("*."):
            base = e[2:]
            if hostname == base or hostname.endswith("." + base):
                return True
        elif hostname == e:
            return True
    return False


def _failover_message_html(text: str) -> Markup:
    """The stored failover state as banner HTML: one block per instance, one element per line, everything escaped.

    Text that is not in the per-host format (written by an older scheduler) is shown as it is.
    """
    entries = parse_failover_message(text)
    if not entries:
        return Markup("<p class='p-0 m-0 fst-italic flash-failover-message'>{}</p>").format(text)
    blocks = []
    for host, message in entries.items():
        first, *rest = message.split("\n")
        lines = [f"{host} - {first}", *rest]
        blocks.append(
            Markup("<div class='mb-1'>{}</div>").format(
                Markup("").join(Markup("<span class='d-block fst-italic'>{}</span>").format(line) for line in lines if line.strip())
            )
        )
    return Markup("<div class='flash-failover-message'>{}</div>").format(Markup("").join(blocks))


@app.before_request
def before_request():
    # Skip the per-request lifecycle (UIData lock, CSP nonce, get_metadata) for static assets;
    # returning None lets the static view still serve the file (after_request supplies the nonce).
    if is_static_path(request.path):
        return

    # Defense-in-depth: reject unexpected Host headers when an allowlist is configured.
    allowed_hosts = app.config.get("ALLOWED_HOSTS") or []
    if allowed_hosts and not _host_allowed(request.host, allowed_hosts):
        LOGGER.warning(f"Blocking UI request with disallowed Host header: {request.host!r}")
        return make_response(jsonify({"message": "Invalid host"}), 400)

    DATA.load_from_file()
    if DATA.get("SERVER_STOPPING", False):
        response = make_response(jsonify({"message": "Server is shutting down, try again later."}), 503)
        response.headers["Retry-After"] = 30  # Clients should retry after 30 seconds # type: ignore
        return response

    metadata = None
    g.script_nonce = token_urlsafe(32)

    if not is_static_path(request.path):
        metadata = DB.get_metadata()

        # Plugin reload trigger
        if not DATA.get("RELOADING", False) and metadata.get("reload_ui_plugins", False):
            if DB.readonly:
                LOGGER.warning("reload_ui_plugins is set but database is read-only, skipping plugin reload to prevent infinite loop")
            else:
                # The flag is cleared before the plugins are read, so new workers after the SIGHUP see it cleared;
                # None means another worker is mid-reload and the flag stays set so the update is not lost
                err = safe_reload_plugins()
                if err:
                    LOGGER.error(f"Plugin reload failed: {err}, skipping worker restart to prevent loop")
                elif err is not None:
                    schedule_restart_workers()

        if datetime.now().astimezone() - datetime.fromisoformat(DATA.get("LATEST_VERSION_LAST_CHECK", "1970-01-01T00:00:00")).astimezone() > timedelta(hours=1):
            DATA["LATEST_VERSION_LAST_CHECK"] = datetime.now().astimezone().isoformat()
            _periodic_tasks_executor.submit(update_latest_stable_release)

        # Periodic expired session file cleanup (FileSystemCache only, where _prune is disabled via threshold=0).
        # Covers the Redis fallback cache too, which fills up during an outage and prunes no more than the other.
        session_file_cache = (
            app.config["SESSION_CACHELIB"] if app.config.get("SESSION_TYPE") == "cachelib" else getattr(app.session_interface, "fallback", None)
        )
        if session_file_cache is not None:
            global _session_cleanup_last_run
            now_ts = time()
            if now_ts - _session_cleanup_last_run > _SESSION_CLEANUP_INTERVAL_SECONDS:
                _session_cleanup_last_run = now_ts
                _periodic_tasks_executor.submit(session_file_cache._remove_expired, now_ts)

        schedule_database_state_check(request.method, request.path)

        DB.readonly = DATA.get("READONLY_MODE", DB.readonly) or not DB.database_uri

        if not request.path.startswith(("/check", "/loading", "/login", "/totp")) and DB.readonly and current_user.is_authenticated:
            flash("Database connection is in read-only mode : no modifications possible.", "error", save=False)

        if current_user.is_authenticated:
            passed = True

            # Ensure essential session fields are present for consistent UI behavior
            if "creation_date" not in session:
                session["creation_date"] = datetime.now().astimezone()
            if "ip" not in session:
                session["ip"] = request.remote_addr
            if "user_agent" not in session:
                session["user_agent"] = request.headers.get("User-Agent")
            if "last_rotated_at" not in session:
                session["last_rotated_at"] = session["creation_date"]

            # Enforce absolute and rolling session lifetimes (mirrors lua-resty-session)
            if _enforce_session_lifetime():
                return redirect(url_for("login.login_page"))

            # Case not login page, keep on 2FA before any other access
            if not session.get("totp_validated", False) and bool(current_user.totp_secret) and request.endpoint != "totp.totp_page":
                if not request.path.endswith("/login"):
                    raw_next = request.values.get("next")
                    try:
                        safe_next = _sanitize_internal_next(raw_next, url_for("home.home_page"))
                    except ValueError:
                        safe_next = url_for("home.home_page")

                    return redirect(url_for("totp.totp_page", next=safe_next))
                passed = False
            elif (app.config["CHECK_PRIVATE_IP"] or not ip_address(request.remote_addr).is_private) and session["ip"] != request.remote_addr:
                LOGGER.warning(f"User {current_user.get_id()} tried to access his session with a different IP address.")
                passed = False
            elif session["user_agent"] != request.headers.get("User-Agent"):
                LOGGER.warning(f"User {current_user.get_id()} tried to access his session with a different User-Agent.")
                passed = False
            elif "session_id" in session and is_session_revoked(session["session_id"]):
                LOGGER.warning(f"User {current_user.get_id()} tried to access a revoked session.")
                passed = False

            if not passed:
                return logout_page(), 403

    current_endpoint = request.path.split("/")[-1]
    theme_value = current_user.theme if current_user.is_authenticated else "dark"
    language_value = current_user.language if current_user.is_authenticated else "en"
    base_env = dict(
        current_endpoint=current_endpoint,
        script_nonce=g.script_nonce,
        supported_languages=SUPPORTED_LANGUAGES,
        theme=theme_value,
        language=language_value,
    )

    if request.path.startswith(("/check", "/setup", "/loading", "/login", "/totp")):
        g._env = base_env
    else:
        if not metadata:
            metadata = DB.get_metadata()

        changes_ongoing = any(
            v
            for k, v in metadata.items()
            if k in ("custom_configs_changed", "external_plugins_changed", "pro_plugins_changed", "plugins_config_changed", "instances_changed")
        )

        if not changes_ongoing and DATA.get("PRO_LOADING"):
            DATA["PRO_LOADING"] = False

        if not request.path.startswith("/loading") and current_user.is_authenticated:
            if not changes_ongoing and metadata["failover"]:
                logs_link = Markup("")
                if current_user.admin:
                    # Preselect error.log only when the Logs page lists it, otherwise the link would 404
                    logs_args = {}
                    with suppress(OSError):
                        if "error.log" in _list_log_files()["main"]:
                            logs_args["file"] = "error.log"
                    logs_link = Markup(
                        " Please check <a href='{}' class='text-reset text-decoration-underline'>BunkerWeb's logs</a> for more information."
                    ).format(url_for("logs.logs_page", **logs_args))
                flash(
                    Markup(
                        "<p class='p-0 m-0 fst-italic'>The last changes could not be applied to every instance. They were applied to some instances only (or none); the previous configuration still runs on instances that rejected the changes.{}</p>"
                    ).format(logs_link),
                    "error",
                    save=False,
                )
                flash(
                    Markup("""<div class='d-flex flex-column'>
                        <h6 class='fw-bold mb-1'>Failover Message:</h6>
                        {}
                    </div>""").format(_failover_message_html(metadata["failover_message"] or "")),
                    "error",
                    save=False,
                )
            elif not changes_ongoing and not metadata["failover"] and DATA.get("CONFIG_CHANGED", False):
                flash("The last changes have been applied successfully.")
                DATA["CONFIG_CHANGED"] = False

        # Determine if this is a CORS or AJAX request
        fetch_mode = request.headers.get("Sec-Fetch-Mode")
        x_requested_with = request.headers.get("X-Requested-With")
        is_cors = fetch_mode == "cors" or (x_requested_with and x_requested_with.lower() == "xmlhttprequest")

        # Default to the scheduler-computed flag; refined to a live count below on real page requests.
        pro_overlapped = metadata["pro_overlapped"]

        if not is_cors and current_user.is_authenticated:
            seen = set()
            for f in DATA.get("TO_FLASH", []):
                content = f["content"]
                if content in seen:
                    continue
                seen.add(content)
                flash(content, f["type"], save=f.get("save", True))
            DATA["TO_FLASH"] = []

            # Live, every-request overlap check — the metadata flag is only refreshed daily by the scheduler.
            if metadata["is_pro"] and metadata["pro_services"]:
                pro_overlapped = len(DB.get_services()) > metadata["pro_services"]
                if pro_overlapped and current_endpoint != "pro":
                    flash(
                        "You have more services than allowed by your pro license. "
                        "Upgrade your license or move some services to draft mode to unlock your pro license.",
                        "pro",
                        i18n_key="flash.pro_services_exceeded",
                        save=False,  # transient toast; keep it out of the notification history
                    )

        data = dict(
            current_endpoint=current_endpoint,
            script_nonce=g.script_nonce,
            bw_version=metadata["version"],
            latest_version=DATA.get("LATEST_VERSION", "unknown"),
            new_version_available=is_newer_version_available(metadata["version"], DATA.get("LATEST_VERSION", "unknown")),
            is_pro_version=metadata["is_pro"],
            pro_status=metadata["pro_status"],
            pro_services=metadata["pro_services"],
            pro_expire=metadata["pro_expire"].strftime("%Y/%m/%d") if isinstance(metadata["pro_expire"], datetime) else "Unknown",
            pro_overlapped=pro_overlapped,
            plugins=BW_CONFIG.get_plugins(metadata=metadata),
            flash_messages=session.get("flash_messages", []),
            is_readonly=DATA.get("READONLY_MODE", False) or ("write" not in current_user.list_permissions and not request.path.startswith("/profile")),
            db_readonly=DATA.get("READONLY_MODE", False),
            user_readonly="write" not in current_user.list_permissions,
            user_admin=current_user.admin,
            theme=theme_value,
            language=language_value,
            supported_languages=SUPPORTED_LANGUAGES,
            columns_preferences_defaults=COLUMNS_PREFERENCES_DEFAULTS,
            extra_pages=app.config["EXTRA_PAGES"],
            extra_page_menu=extra_page_menu_entries(),
            extra_scripts=DATA.get("EXTRA_SCRIPTS", []),
            extra_styles=DATA.get("EXTRA_STYLES", []),
            # Clear here on purpose: masked at render time (mask_secrets_for_readers), from the user a late authentication hook may have signed in
            config=DB.get_config(global_only=True, methods=True),
        )

        if current_endpoint in COLUMNS_PREFERENCES_DEFAULTS:
            data["columns_preferences"] = DB.get_ui_user_columns_preferences(current_user.get_id(), current_endpoint)

        g._env = data

    # A hook that raises denies the request: it may be an authorization check
    for hook in app.config["BEFORE_REQUEST_HOOKS"]:
        try:
            resp = hook()
        except Exception:
            LOGGER.exception("Error in before_request hook")
            return _internal_error_response()
        if resp:
            return resp


def mark_user_access(user, session_id):
    if user and "write" not in user.list_permissions or DB.readonly:
        return

    ret = DB.mark_ui_user_access(session_id, datetime.now().astimezone())
    if ret:
        LOGGER.error(f"Couldn't mark the user access: {ret}")
    LOGGER.debug(f"Marked the user access for session {session_id}")


@app.after_request
def set_security_headers(response):
    """Set the security headers."""
    # Ensure script_nonce is available even if before_request didn't complete
    # (e.g., when CSRF validation fails before our before_request runs)
    script_nonce = getattr(g, "script_nonce", None) or token_urlsafe(32)

    # * Content-Security-Policy header to prevent XSS attacks
    response.headers["Content-Security-Policy"] = (
        "object-src 'none';"
        + " frame-ancestors 'self';"
        + " default-src https: http: 'self' https://www.bunkerweb.io https://assets.bunkerity.com https://bunkerity.us1.list-manage.com https://api.github.com;"
        + f" script-src https: http: 'self' 'nonce-{script_nonce}' 'strict-dynamic' 'unsafe-inline';"
        + " style-src 'self' 'unsafe-inline';"
        + " img-src 'self' data: blob: https://www.bunkerweb.io https://assets.bunkerity.com https://*.tile.openstreetmap.org;"
        + " font-src 'self' data:;"
        + " base-uri 'self';"
        + " block-all-mixed-content;"
        + (
            " connect-src *;"
            if request.path.startswith(("/check", "/setup"))
            else " connect-src https: http: 'self' https://api.github.com/repos/bunkerity/bunkerweb https://www.bunkerweb.io/api/posts/0/3;"
        )
    )

    if request.headers.get("X-Forwarded-Proto") == "https":
        if not request.path.startswith("/setup/loading"):
            response.headers["Content-Security-Policy"] += " upgrade-insecure-requests;"

        # * Strict-Transport-Security header to force HTTPS if accessed via a reverse proxy
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"

    # * X-Frames-Options header to prevent clickjacking
    response.headers["X-Frame-Options"] = "DENY"

    # * X-Content-Type-Options header to prevent MIME sniffing
    response.headers["X-Content-Type-Options"] = "nosniff"

    # * Referrer-Policy header to prevent leaking of sensitive data
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    # * Permissions-Policy header to prevent unwanted behavior
    # Must stay byte-identical to the PERMISSIONS_POLICY default in src/common/core/headers/plugin.json.
    response.headers["Permissions-Policy"] = (
        "accelerometer=(), ambient-light-sensor=(), aria-notify=(), attribution-reporting=(), autoplay=(), bluetooth=(), camera=(), captured-surface-control=(), ch-device-memory=(), ch-downlink=(), ch-dpr=(), ch-ect=(), ch-prefers-color-scheme=(), ch-prefers-reduced-motion=(), ch-prefers-reduced-transparency=(), ch-rtt=(), ch-save-data=(), ch-ua-arch=(), ch-ua-bitness=(), ch-ua-form-factors=(), ch-ua-full-version-list=(), ch-ua-full-version=(), ch-ua-high-entropy-values=(), ch-ua-mobile=(), ch-ua-model=(), ch-ua-platform-version=(), ch-ua-platform=(), ch-ua-wow64=(), ch-ua=(), ch-viewport-height=(), ch-viewport-width=(), ch-width=(), compute-pressure=(), cross-origin-isolated=(), cross-origin-storage=(), deferred-fetch-minimal=(), deferred-fetch=(), device-attributes=(), digital-credentials-create=(), digital-credentials-get=(), display-capture=(), encrypted-media=(), execution-while-not-rendered=(), execution-while-out-of-viewport=(), focus-without-user-activation=(), fullscreen=(), gamepad=(), geolocation=(), gyroscope=(), haptics=(), hid=(), identity-credentials-get=(), idle-detection=(), interest-cohort=(), keyboard-map=(), language-detector=(), language-model=(), local-fonts=(), local-network-access=(), local-network=(), loopback-network=(), magnetometer=(), manual-text=(), media-playback-while-not-visible=(), microphone=(), midi=(), monetization=(), on-device-speech-recognition=(), otp-credentials=(), payment=(), picture-in-picture=(), private-state-token-issuance=(), private-state-token-redemption=(), proofreader=(), publickey-credentials-create=(), publickey-credentials-get=(), publickey-credentials-remote-client-data-json=(), rewriter=(), screen-wake-lock=(), semantic-embedder=(), serial=(), speaker-selection=(), storage-access=(), summarizer=(), tool-composition=(), translator=(), unbounded-element=(), unload=(), usb=(), vertical-scroll=(), web-app-installation=(), web-share=(), webnn=(), window-management=(), writer=(), xr-spatial-tracking=()"
    )

    # * X-Robots-Tag header to stay out of search indexes: robots.txt stops crawling, not the
    # indexing of a URL discovered elsewhere.
    response.headers["X-Robots-Tag"] = "noindex, nofollow"

    # * Cross-origin headers to sever the opener relationship and refuse cross-origin embedding.
    # COEP is left out on purpose: it would break the third-party resources the CSP allows.
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"

    # * Cache-Control to keep authenticated pages out of the browser cache, so the back button
    # cannot render the panel after a logout. Static assets keep theirs, and a route that already
    # set its own value wins.
    cache_control = _static_cache_control(request.args.get("v"), BW_VERSION) if is_static_path(request.path) else None
    if cache_control:
        response.headers["Cache-Control"] = cache_control
    elif not is_static_path(request.path):
        response.headers.setdefault("Cache-Control", "no-store")

    for hook in app.config["AFTER_REQUEST_HOOKS"]:
        try:
            resp = hook(response)
            if resp is not None:
                response = resp
        except Exception:
            LOGGER.exception("Error in after_request hook")

    # Evict a pre-upgrade Flask-Login remember token still sitting in a browser. It is already
    # inert (REMEMBER_COOKIE_NAME points at a sentinel), so this is hygiene, not the fix itself.
    # Done directly rather than through flask_login's _clear_cookie, which now targets the
    # sentinel name and so cannot reach these two, and which omits secure= -- werkzeug's
    # delete_cookie defaults it to False and a __Host- deletion without Secure is rejected by
    # the UA. Skipped on static paths so no Set-Cookie lands on a cacheable response.
    # ponytail: hard-coded name list; drop this block once no issued token can still be live.
    if not is_static_path(request.path):
        for legacy_cookie in ("__Host-bw_ui_remember_token", "bw_ui_remember_token"):
            if legacy_cookie in request.cookies:
                response.delete_cookie(legacy_cookie, path="/", secure=legacy_cookie.startswith("__Host-"))

    return response


@app.teardown_request
def teardown_request(teardown):
    with suppress(AssertionError, RuntimeError):
        if not is_static_path(request.path) and current_user.is_authenticated and "session_id" in session:
            _user_access_executor.submit(mark_user_access, current_user, session["session_id"])

    for hook in app.config["TEARDOWN_REQUEST_HOOKS"]:
        try:
            hook(teardown)
        except Exception:
            LOGGER.exception("Error in teardown_request hook")


### * MISC ROUTES * ###


@app.route("/", strict_slashes=False, methods=["GET"])
def index():
    if DB.get_ui_user():
        if current_user.is_authenticated:  # type: ignore
            return redirect(url_for("home.home_page"))
        return redirect(url_for("login.login_page"), 303)
    return redirect(url_for("setup.setup_page"), 303)


@app.route("/loading", methods=["GET"])
@login_required
def loading():
    home_url = url_for("home.home_page")

    raw_next = request.values.get("next")
    try:
        next_url = _sanitize_internal_next(raw_next, home_url)
    except ValueError:
        return Response(status=400)

    return render_template("loading.html", message=request.values.get("message", "Loading..."), next=next_url)


@app.route("/check", methods=["GET"])
def check():
    # deepcode ignore TooPermissiveCors: We need to allow all origins for the wizard
    return Response(status=200, headers={"Access-Control-Allow-Origin": "*"}, response=dumps({"message": "ok"}), content_type="application/json")


@app.route("/.well-known/security.txt", methods=["GET"])
def security_txt():
    # Expires is mandatory and must stay fresh, so it is generated per request instead of
    # being shipped as a static file like robots.txt.
    expires = (datetime.now().astimezone() + timedelta(days=365)).replace(microsecond=0).isoformat()
    fields = [
        "Contact: mailto:security@bunkerity.com",
        "Contact: https://github.com/bunkerity/bunkerweb/security/advisories/new",
        f"Expires: {expires}",
        "Acknowledgments: https://github.com/bunkerity/bunkerweb/security/advisories",
        "Preferred-Languages: en, fr",
        "Policy: https://github.com/bunkerity/bunkerweb/blob/master/.github/SECURITY.md",
    ]

    # Canonical is derived from the request, so it is only emitted once the Host header has been
    # vetted against a real allowlist: this path skips the before_request check, and "*" vets nothing.
    allowed_hosts = app.config.get("ALLOWED_HOSTS") or []
    if allowed_hosts and "*" not in allowed_hosts and _host_allowed(request.host, allowed_hosts):
        fields.append(f"Canonical: {url_for('security_txt', _external=True)}")

    return Response(content_type="text/plain; charset=utf-8", response="\n".join(fields) + "\n")


@app.route("/security.txt", methods=["GET"])
def security_txt_redirect():
    return redirect(url_for("security_txt"), 301)


@app.route("/.well-known/change-password", methods=["GET"])
def change_password_redirect():
    # Not permanent on purpose: the page holding the password form may move.
    return redirect(url_for("profile.profile_page"))


if getenv("ENABLE_HEALTHCHECK", "no").lower() == "yes":

    @app.route("/healthcheck", methods=["GET"])
    def healthcheck():
        """Simple healthcheck endpoint that returns 200 OK with basic status information"""
        health_data = {
            "status": "healthy",
            "timestamp": datetime.now().astimezone().isoformat(),
            "service": "bunkerweb-ui",
        }

        return Response(status=200, response=dumps(health_data), content_type="application/json")


@app.route("/check_reloading", methods=["GET"])
@login_required
def check_reloading():
    DATA.load_from_file()
    current_time = time()
    tasks_active = active_config_tasks() > 0

    db_metadata = DB.get_metadata()
    if (
        not any(
            v
            for k, v in db_metadata.items()
            if k in ("custom_configs_changed", "external_plugins_changed", "pro_plugins_changed", "plugins_config_changed", "instances_changed")
        )
        and DATA.get("LAST_RELOAD", 0) + 2 < current_time
        and not tasks_active
    ):
        DATA["RELOADING"] = False
    elif tasks_active and not DATA.get("RELOADING", False):
        # a finished task body cleared RELOADING while another save has not committed yet
        DATA["RELOADING"] = True

    if not DATA.get("RELOADING", False) or DATA.get("LAST_RELOAD", 0) + 60 < current_time:
        if DATA.get("RELOADING", False):
            LOGGER.warning("Reloading took too long, forcing the state to be reloaded")
            flash("Forced the status to be reloaded", "error", save=False)
            DATA["RELOADING"] = False

    return jsonify({"reloading": DATA.get("RELOADING", False)})


@app.route("/set_theme", methods=["POST"])
@login_required
def set_theme():
    if DB.readonly:
        return Response(status=423, response=dumps({"message": "Database is in read-only mode"}), content_type="application/json")
    elif request.form["theme"] not in ("dark", "light"):
        return Response(status=400, response=dumps({"message": "Bad request"}), content_type="application/json")

    user_data = {
        "username": current_user.get_id(),
        "password": current_user.password.encode("utf-8"),
        "email": current_user.email,
        "totp_secret": current_user.totp_secret,
        "method": current_user.method,
        "theme": request.form["theme"],
        "language": current_user.language,
    }

    ret = DB.update_ui_user(**user_data, old_username=current_user.get_id())
    if ret:
        LOGGER.error(f"Couldn't update the user {current_user.get_id()}: {ret}")
        return Response(status=500, response=dumps({"message": "Internal server error"}), content_type="application/json")

    return Response(status=200, response=dumps({"message": "ok"}), content_type="application/json")


@app.route("/set_language", methods=["POST"])
@login_required
def set_language():
    allowed_languages = {lang["code"] for lang in SUPPORTED_LANGUAGES}
    lang = request.form["language"].lower()
    if DB.readonly:
        return Response(status=423, response=dumps({"message": "Database is in read-only mode"}), content_type="application/json")
    elif lang not in allowed_languages:
        return Response(status=400, response=dumps({"message": "Bad request"}), content_type="application/json")

    user_data = {
        "username": current_user.get_id(),
        "password": current_user.password.encode("utf-8"),
        "email": current_user.email,
        "totp_secret": current_user.totp_secret,
        "method": current_user.method,
        "theme": current_user.theme,
        "language": lang,
    }

    ret = DB.update_ui_user(**user_data, old_username=current_user.get_id())
    if ret:
        LOGGER.error(f"Couldn't update the user {current_user.get_id()}: {ret}")
        return Response(status=500, response=dumps({"message": "Internal server error"}), content_type="application/json")

    return Response(status=200, response=dumps({"message": "ok"}), content_type="application/json")


@app.route("/set_columns_preferences", methods=["POST"])
@login_required
def set_columns_preferences():
    table_name = request.form.get("table_name")
    columns_preferences = request.form.get("columns_preferences", "{}")

    try:
        columns_preferences = loads(columns_preferences)
    except BaseException:
        return Response(status=400, response=dumps({"message": "Bad request"}), content_type="application/json")

    if (
        DB.readonly
        or table_name not in COLUMNS_PREFERENCES_DEFAULTS
        or any(column not in COLUMNS_PREFERENCES_DEFAULTS[table_name] for column in columns_preferences)
    ):
        return Response(status=400, response=dumps({"message": "Bad request"}), content_type="application/json")

    ret = DB.update_ui_user_columns_preferences(current_user.get_id(), table_name, columns_preferences)
    if ret:
        LOGGER.error(f"Couldn't update the user {current_user.get_id()}'s columns preferences: {ret}")
        return Response(status=500, response=dumps({"message": "Internal server error"}), content_type="application/json")

    return Response(status=200, response=dumps({"message": "ok"}), content_type="application/json")


@app.route("/clear_notifications", methods=["POST"])
@login_required
def clear_notifications():
    session["flash_messages"] = []
    session.modified = True
    return Response(status=200, response=dumps({"message": "ok"}), content_type="application/json")


for blueprint in BLUEPRINTS:
    app.register_blueprint(blueprint)
