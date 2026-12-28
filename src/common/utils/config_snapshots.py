"""Database-backed generator inputs and their location resource expansion."""

from typing import Any

from ports import port_list_setting  # type: ignore
from redirect_resolver import expand_service_redirects  # type: ignore
from upstream_resolver import expand_service_upstreams  # type: ignore


def _template_names(settings: dict[str, Any]) -> dict[str, Any]:
    """The template values the generator reads by name: they are not stored rows, so ``is defined`` and ``| default`` miss them.

    A block reads the global names overridden by its own, so a service that does not run with a global template value needs a
    name of its own, or that value would reach it.
    """
    named = {key for key, data in settings.items() if data.get("template")}
    named |= {
        scoped
        for server in str(settings.get("SERVER_NAME", {}).get("value", "")).split()
        for key in named
        if port_list_setting(key) is None and (scoped := f"{server}_{key}") in settings
    }
    return {key: settings[key]["value"] for key in named}


def read_database_config(db: Any, *, for_render: bool = False) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Return the stored, effective, and default generator configs, in that order.

    ``for_render`` also names the template values in the first one. The save guards leave it off: they claim what is stored too.
    """
    config = db.get_non_default_settings() | {"DATABASE_URI": db.database_uri}
    settings = db.get_config(methods=True) | {"DATABASE_URI": {"default": "sqlite:////var/lib/bunkerweb/db.sqlite3", "value": db.database_uri}}
    if for_render:
        config |= _template_names(settings)
    return config, {key: data["value"] for key, data in settings.items()}, {key: data["default"] for key, data in settings.items()}


def expand_location_resources(config: dict[str, Any], full_config: dict[str, Any], db: Any, logger: Any = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Expand redirects in both snapshots before checking upstream locations in either."""
    config = expand_service_redirects(config, db, logger)
    full_config = expand_service_redirects(full_config, db, logger)
    return expand_service_upstreams(config, db, logger), expand_service_upstreams(full_config, db, logger)
