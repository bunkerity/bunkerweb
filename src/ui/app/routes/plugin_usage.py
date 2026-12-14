from re import compile as re_compile
from typing import Any, Dict, Iterable, List, Optional, Tuple

from default_server import is_reserved_default_server  # type: ignore
from flask import Blueprint, render_template, request, url_for
from flask_login import login_required

from app.api_client import ApiClientError, ApiUnavailableError
from app.dependencies import API_CLIENT, BW_CONFIG
from app.i18n import plugin_text, translated
from app.utils import flash, get_activation_map, is_plugin_active

plugin_usage = Blueprint("plugin_usage", __name__)

# The page answers one question per plugin and service: does the service run the plugin, and does it
# follow the global values or hold its own? It is read-only: one settings read and one services read per
# request, however many services there are, and the rows are cut into pages here, not in the browser.

PER_PAGE_CHOICES = (10, 25, 50, 100)
DEFAULT_PER_PAGE = 25
TABS = ("services", "global")
SETTINGS_FILTERS = ("over", "inherit")
ONOFF_FILTERS = ("own", "global")
STATE_FILTERS = ("on", "off")
SORTS = ("service", "settings", "onoff", "state")
GLOBAL_TYPE_FILTERS = ("core", "pro", "community", "external")
GLOBAL_STATE_FILTERS = ("on", "off", "always")
GLOBAL_OVER_FILTERS = ("over", "inherit", "global")

# Keys that name or control a service rather than configure a plugin: a stored row for one of them
# does not make the service "override" the plugin that happens to declare it (every service stores
# its own SERVER_NAME).
NOT_A_PLUGIN_VALUE = frozenset({"SERVER_NAME", "IS_DRAFT", "USE_TEMPLATE"})

_SUFFIX = re_compile(r"^(.*)_\d+$")


def tier_of(plugin_data: dict) -> str:
    """The tier the Plugins overview draws: core, pro, external, else community (installed through the UI or the catalogue)."""
    plugin_type = plugin_data.get("type", "core")
    return plugin_type if plugin_type in ("core", "pro", "external") else "community"


def activation_of(plugin_id: str, name: str, settings: dict) -> Tuple[Tuple[str, ...], bool]:
    """``(switch keys, always on)`` of a plugin, by the same three tiers as `is_plugin_active`.

    A plugin with no manifest declaration and no ``USE_<ID>`` / ``USE_<NAME>`` setting has no switch at all, so nothing can
    turn it off: it counts as always on here, where `is_plugin_active` would read it as off.
    """
    declaration = get_activation_map().get(plugin_id)
    if declaration == "always":
        return (), True
    if isinstance(declaration, dict):
        return tuple(declaration), False
    keys = tuple(key for key in (f"USE_{plugin_id.upper()}", f"USE_{name.replace(' ', '_').upper()}") if key in settings)
    return (keys, False) if keys else ((), True)


def plugin_catalog(plugins_data: Any) -> List[dict]:
    """One descriptor per plugin that declares a setting, sorted by display name."""
    catalog = []
    if not isinstance(plugins_data, dict):
        return catalog
    for plugin_id, data in plugins_data.items():
        settings = (data or {}).get("settings") or {}
        if not settings:
            continue
        raw_name = data.get("name") or plugin_id
        keys, always = activation_of(plugin_id, raw_name, settings)
        icon = data.get("icon")
        catalog.append(
            {
                "id": plugin_id,
                "name": plugin_text(plugin_id, "meta.name", raw_name),
                "raw_name": raw_name,
                "tier": tier_of(data),
                "icon": icon if isinstance(icon, str) and icon.startswith("bx") else "bx-plug",
                "settings": settings,
                "installed": data.get("enabled", True) is not False,
                "per_service": any(setting.get("context") == "multisite" for setting in settings.values()),
                "keys": keys,
                "always": always,
            }
        )
    return sorted(catalog, key=lambda plugin: plugin["name"].lower())


def effective_value(config: dict, service: Optional[str], key: str, settings: dict) -> Optional[str]:
    """What a scope runs with: its own entry, else the global one, else the plugin's default (None when it declares none).

    `config` is the reduced read (`full=False`): a key at its default is absent, and a service entry may be a copy of
    the global value or the one a template supplies, both of which are already the value in force.
    """
    for name in ((f"{service}_{key}",) if service else ()) + (key,):
        entry = config.get(name)
        if isinstance(entry, dict):
            return str(entry.get("value", ""))
    if key in settings:
        return str((settings[key] or {}).get("default", ""))
    return None


def is_active(plugin: dict, config: dict, service: Optional[str]) -> bool:
    if not plugin["installed"]:
        return False
    if plugin["always"]:
        return True
    # A declared switch the plugin has no setting for, and the config never mentions, is left out: `is_plugin_active`
    # then reads it at its declared inactive value instead of at an empty string it was never given.
    values = {key: effective_value(config, service, key, plugin["settings"]) for key in plugin["keys"]}
    return is_plugin_active(plugin["id"], plugin["raw_name"], {key: {"value": value} for key, value in values.items() if value is not None})


def _setting_base(key: str, owner: Dict[str, str]) -> Optional[str]:
    if key in owner:
        return key
    match = _SUFFIX.match(key)
    return match.group(1) if match and match.group(1) in owner else None


def own_settings(config: dict, services: Iterable[str], catalog: List[dict]) -> Dict[str, Dict[str, set]]:
    """``{service: {plugin id: {setting ids}}}`` for the values a service stored itself.

    A stored service row is `global: False` with a method other than the synthetic ``default`` and no template
    behind it; the global copy a service inherits and the value a template supplies are not its own.
    """
    owner = {setting: plugin["id"] for plugin in catalog for setting in plugin["settings"]}
    longest_first = sorted(services, key=len, reverse=True)
    found: Dict[str, Dict[str, set]] = {}
    for key, entry in config.items():
        if not isinstance(entry, dict) or entry.get("global") or entry.get("template") or entry.get("method", "default") == "default":
            continue
        service = next((name for name in longest_first if key.startswith(f"{name}_")), None)
        if service is None:
            continue
        base = _setting_base(key[len(service) + 1 :], owner)
        if base is None or base in NOT_A_PLUGIN_VALUE:
            continue
        found.setdefault(service, {}).setdefault(owner[base], set()).add(base)
    return found


def build_usage(catalog: List[dict], config: dict, services: List[str]) -> Dict[str, dict]:
    """Per plugin: its global state, one use per service (own values, own on/off, running) and the counts."""
    owned = own_settings(config, services, catalog)
    usage = {}
    for plugin in catalog:
        if plugin["always"]:
            state = "always"
        else:
            state = "on" if is_active(plugin, config, None) else "off"
        uses = []
        if plugin["per_service"]:
            for service in services:
                stored = owned.get(service, {}).get(plugin["id"], set())
                uses.append(
                    {
                        "service": service,
                        "over": bool(stored),
                        "own": any(key in stored for key in plugin["keys"]),
                        "on": is_active(plugin, config, service),
                    }
                )
        over = sum(1 for use in uses if use["over"])
        active = sum(1 for use in uses if use["on"]) if plugin["per_service"] else (len(services) if state != "off" else 0)
        usage[plugin["id"]] = {
            "state": state,
            "uses": uses,
            "total": len(services),
            "over": over,
            "inherit": len(uses) - over,
            "own": sum(1 for use in uses if use["own"]),
            "active": active,
            "disabled": len(services) - active,
        }
    return usage


def _choice(value: Optional[str], allowed: Iterable[str]) -> str:
    return value if value and value in allowed else ""


def _positive(value: Optional[str], default: int) -> int:
    try:
        return max(1, int(value or default))
    except ValueError:
        return default


def parse_query(args, catalog: List[dict]) -> dict:
    """The page's query string, each value held to what the page can render (an unknown one reads as unset)."""
    ids = [plugin["id"] for plugin in catalog]
    per_page = _positive(args.get("per_page"), DEFAULT_PER_PAGE)
    return {
        "tab": args.get("tab") if args.get("tab") in TABS else "services",
        "plugin": args.get("plugin") if args.get("plugin") in ids else "",
        "q": (args.get("q") or "").strip()[:200],
        "settings": _choice(args.get("settings"), SETTINGS_FILTERS),
        "onoff": _choice(args.get("onoff"), ONOFF_FILTERS),
        "state": _choice(args.get("state"), STATE_FILTERS),
        "type": _choice(args.get("type"), GLOBAL_TYPE_FILTERS),
        "gstate": _choice(args.get("gstate"), GLOBAL_STATE_FILTERS),
        "over": _choice(args.get("over"), GLOBAL_OVER_FILTERS),
        "sort": args.get("sort") if args.get("sort") in SORTS else "service",
        "dir": "desc" if args.get("dir") == "desc" else "asc",
        "per_page": per_page if per_page in PER_PAGE_CHOICES else DEFAULT_PER_PAGE,
        "page": _positive(args.get("page"), 1),
    }


def default_plugin(catalog: List[dict]) -> str:
    """The plugin the page opens on: Antibot like the design, else the first one that can be set per service."""
    per_service = [plugin["id"] for plugin in catalog if plugin["per_service"]]
    return "antibot" if "antibot" in per_service else (per_service or [plugin["id"] for plugin in catalog] or [""])[0]


def filter_uses(uses: List[dict], query: dict) -> List[dict]:
    needle = query["q"].lower()
    rows = [
        use
        for use in uses
        if (not needle or needle in use["service"].lower())
        and (not query["settings"] or (query["settings"] == "over") == use["over"])
        and (not query["onoff"] or (query["onoff"] == "own") == use["own"])
        and (not query["state"] or (query["state"] == "on") == use["on"])
    ]
    descending = query["dir"] == "desc"
    # Service name breaks every tie, in the direction asked for, so a page boundary never moves between two draws.
    rank = {
        "service": lambda use: (use["service"].lower(),),
        "settings": lambda use: (not use["over"], use["service"].lower()),
        "onoff": lambda use: (not use["own"], use["service"].lower()),
        "state": lambda use: (use["on"], use["service"].lower()),
    }[query["sort"]]
    return sorted(rows, key=rank, reverse=descending)


def filter_plugins(catalog: List[dict], usage: Dict[str, dict], query: dict) -> List[dict]:
    needle = query["q"].lower()
    rows = []
    for plugin in catalog:
        stats = usage[plugin["id"]]
        global_only = not plugin["per_service"]
        if needle and needle not in plugin["name"].lower() and needle not in plugin["id"].lower():
            continue
        if query["type"] and plugin["tier"] != query["type"]:
            continue
        if query["gstate"] and stats["state"] != query["gstate"]:
            continue
        if query["over"] == "global" and not global_only:
            continue
        if query["over"] == "over" and (global_only or not stats["over"]):
            continue
        if query["over"] == "inherit" and (global_only or stats["over"]):
            continue
        rows.append(plugin)
    return rows


def paginate(rows: list, page: int, per_page: int) -> Tuple[list, int, int]:
    """``(the page's rows, the page number kept in range, the number of pages)``."""
    pages = max(1, -(-len(rows) // per_page))
    page = min(page, pages)
    return rows[(page - 1) * per_page : page * per_page], page, pages


def make_href(state: dict):
    """A link to this page with `changes` applied to the current query; a value at its default is left out."""
    defaults = {"tab": "services", "sort": "service", "dir": "asc", "per_page": DEFAULT_PER_PAGE, "page": 1}

    def href(**changes) -> str:
        merged = state | changes
        return url_for(
            "plugin_usage.plugin_usage_page", **{key: value for key, value in merged.items() if value not in ("", None) and defaults.get(key) != value}
        )

    return href


def template_layers(config: dict, service: str) -> List[str]:
    entry = config.get(f"{service}_USE_TEMPLATE")
    return str(entry.get("value", "")).split() if isinstance(entry, dict) else []


@plugin_usage.route("/plugin-usage", methods=["GET"])
@login_required
def plugin_usage_page():
    catalog = plugin_catalog(BW_CONFIG.get_plugins())
    config: dict = {}
    services: List[dict] = []
    try:
        config = API_CLIENT.get_global_settings(full=False, methods=True, with_drafts=True, global_only=False)
        services = API_CLIENT.get_services(with_drafts=True)
    except (ApiClientError, ApiUnavailableError):
        flash(translated("plugin_usage.flash.fetch_failed") or "Could not load the services and their settings from the API.", "error")
        config, services = {}, []

    # The reserved default server runs a curated subset of plugins and is not one of the operator's services.
    rows = [row for row in services if row.get("id") and not is_reserved_default_server(row)]
    ids = [row["id"] for row in rows]
    drafts = {row["id"] for row in rows if row.get("is_draft")}
    usage = build_usage(catalog, config, ids)

    query = parse_query(request.args, catalog)
    selected_id = query["plugin"] or default_plugin(catalog)
    query["plugin"] = selected_id
    selected = next((plugin for plugin in catalog if plugin["id"] == selected_id), None)
    href = make_href(query)

    context: Dict[str, Any] = {
        "query": query,
        "href": href,
        "per_page_choices": PER_PAGE_CHOICES,
        "usage_plugins": catalog,  # never `plugins`: before_request gives every page that name as the installed-plugin dict the sidebar loops over
        "usage": usage,
        "service_count": len(ids),
        "selected": selected,
        "selected_usage": usage.get(selected_id),
    }
    if query["tab"] == "global":
        matches = filter_plugins(catalog, usage, query)
        page_rows, page, pages = paginate(matches, query["page"], query["per_page"])
        context.update(
            rows=page_rows,
            total=len(matches),
            enabled_count=sum(1 for plugin in catalog if usage[plugin["id"]]["state"] != "off"),
            disabled_count=sum(1 for plugin in catalog if usage[plugin["id"]]["state"] == "off"),
        )
    else:
        uses = filter_uses(usage[selected_id]["uses"], query) if selected else []
        page_rows, page, pages = paginate(uses, query["page"], query["per_page"])
        context.update(
            rows=[{**use, "draft": use["service"] in drafts, "templates": template_layers(config, use["service"])} for use in page_rows], total=len(uses)
        )
    query["page"] = page
    context.update(page=page, pages=pages, first=(page - 1) * query["per_page"] + 1 if context["total"] else 0)
    context["last"] = context["first"] + len(page_rows) - 1 if context["total"] else 0
    return render_template("plugin_usage.html", **context)
