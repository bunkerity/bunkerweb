"""Per-plugin service counts for the global compose shelf (design settings-split.js: Active, Overridden, Inherit services).

Display only: nothing here feeds a save. ``service_plugin_stats`` reads one effective multi-service snapshot
(``GET /global_settings?full=true&methods=true&global_only=false``) and says, for every plugin and every real
service, whether the plugin runs, and whether the service stored its own values for it.
"""

from typing import Any, Callable, Dict, Iterable, Mapping, Set

from app.utils import get_filtered_settings

# The reserved pseudo-service that answers unmatched requests: it is not a service anyone configured.
_DEFAULT_SERVER = "default-server"


class _ServiceView:
    """The snapshot as one service reads it: its own ``<svc>_KEY`` row first, then the global one.

    ``is_plugin_active`` only calls ``.get(key, default)``, so this is all it needs and no per-service dict is built.
    """

    __slots__ = ("_config", "_prefix")

    def __init__(self, config: Mapping[str, Any], service: str):
        self._config = config
        self._prefix = f"{service}_"

    def get(self, key: str, default: Any = None) -> Any:
        entry = self._config.get(self._prefix + key)
        if entry is None:
            entry = self._config.get(key)
        return default if entry is None else entry


def _owner(key: str, services: Set[str]) -> str:
    """The service a ``<service>_<SETTING>`` key belongs to, or "".

    Service names may hold ``_``, so every ``_`` position is tried instead of splitting on the first one.
    """
    owner = ""
    position = key.find("_")
    while position != -1:
        if key[:position] in services:
            owner = key[:position]  # the longest wins: `a` and `a_b` can both be services
        position = key.find("_", position + 1)
    return owner


def _setting_of(plugin_keys: Set[str], setting: str) -> str:
    """The plugin setting a stored key stands for (``REVERSE_PROXY_HOST_3`` is ``REVERSE_PROXY_HOST``), or ""."""
    if setting in plugin_keys:
        return setting
    base, _, suffix = setting.rpartition("_")
    return base if suffix.isdigit() and base in plugin_keys else ""


def service_plugin_stats(
    config: Mapping[str, Any],
    plugins: Mapping[str, Mapping[str, Any]],
    *,
    is_active: Callable[[str, str, Any], bool],
    services: Iterable[str] = (),
) -> Dict[str, Dict[str, Any]]:
    """``{plugin_id: {"multisite": bool, "total", "active", "overridden", "inherit"}}``.

    * a plugin with no multisite setting is ``{"multisite": False}``: no service can override it;
    * *overridden* = the service stored a row of its own (``global`` false, method not ``default``) for one of the plugin's
      settings. A template overlay carries method ``default``, so it never counts as the service's own value;
    * *active* = ``is_active`` over the service's effective view. An attachment-backed plugin (redirect, reverse proxy,
      workflows) can be live without a setting, which this does not see.
    """
    names = [name for name in (list(services) or str(config.get("SERVER_NAME", {}).get("value", "")).split()) if name and name != _DEFAULT_SERVER]
    roster = set(names)
    multisite = {plugin_id: set(get_filtered_settings(data.get("settings") or {}, False)) for plugin_id, data in plugins.items()}
    overridden: Dict[str, Set[str]] = {plugin_id: set() for plugin_id in plugins}

    if roster:
        for key, entry in config.items():
            if not isinstance(entry, Mapping) or entry.get("global", True) or entry.get("method", "default") == "default":
                continue
            service = _owner(key, roster)
            if not service:
                continue
            setting = key[len(service) + 1 :]
            for plugin_id, keys in multisite.items():
                if _setting_of(keys, setting):
                    overridden[plugin_id].add(service)

    stats: Dict[str, Dict[str, Any]] = {}
    for plugin_id, data in plugins.items():
        if not multisite[plugin_id]:
            stats[plugin_id] = {"multisite": False}
            continue
        active = sum(1 for service in names if is_active(plugin_id, data.get("name", plugin_id), _ServiceView(config, service)))
        own = len(overridden[plugin_id])
        stats[plugin_id] = {"multisite": True, "total": len(names), "active": active, "overridden": own, "inherit": len(names) - own}
    return stats
