from typing import Dict, Iterable, Optional


def service_prefix_conflict(name: str, others: Iterable[str]) -> Optional[str]:
    """Return the id in `others` whose `<id>_` settings prefix overlaps `name`'s, or None.

    Multisite settings are stored as `<service>_<SETTING>`, so with `app` and `app_api` the keys of one read as keys
    of the other and each service would run with the other's settings. Refused in both orders. An id never conflicts
    with itself.
    """
    for other in others:
        if other != name and (name.startswith(f"{other}_") or other.startswith(f"{name}_")):
            return other
    return None


def new_service_prefix_conflicts(stored: Iterable[str], wanted: Iterable[str]) -> Dict[str, str]:
    """Map each id `wanted` adds to the id it clashes with.

    Only the added ids are judged, never the whole roster: two siblings that already clash must not block an
    unrelated save.
    """
    wanted = list(wanted)
    stored = set(stored)
    conflicts = {}
    for name in wanted:
        if name not in stored and (other := service_prefix_conflict(name, wanted)):
            conflicts[name] = other
    return conflicts
