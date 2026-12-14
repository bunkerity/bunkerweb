"""Database-backed generator inputs and their location resource expansion."""

from typing import Any

from redirect_resolver import expand_service_redirects  # type: ignore
from upstream_resolver import expand_service_upstreams  # type: ignore


def read_database_config(db: Any) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Return the stored, effective, and default generator configs, in that order."""
    config = db.get_non_default_settings() | {"DATABASE_URI": db.database_uri}
    settings = db.get_config(methods=True) | {"DATABASE_URI": {"default": "sqlite:////var/lib/bunkerweb/db.sqlite3", "value": db.database_uri}}
    return config, {key: data["value"] for key, data in settings.items()}, {key: data["default"] for key, data in settings.items()}


def expand_location_resources(config: dict[str, Any], full_config: dict[str, Any], db: Any, logger: Any = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Expand redirects in both snapshots before checking upstream locations in either."""
    config = expand_service_redirects(config, db, logger)
    full_config = expand_service_redirects(full_config, db, logger)
    return expand_service_upstreams(config, db, logger), expand_service_upstreams(full_config, db, logger)
