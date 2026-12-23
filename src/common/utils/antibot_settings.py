#!/usr/bin/env python3
"""Which settings an antibot challenge provider cannot run without.

Pure, so the write paths (API ``PUT /global_settings/config``, ``PATCH /global_settings``, the services
routes) judge a configuration with the rule ``antibot.lua`` applies per request
(``provider_configured``). The two must agree: a configuration this module accepts and the plugin denies
is a saved service that answers 403 to everyone.
"""

from typing import Any, Dict, List, Mapping, Optional, Sequence, Set

from default_server import is_reserved_default_server  # type: ignore

ANTIBOT_PROVIDERS = ("recaptcha", "hcaptcha", "turnstile", "mcaptcha", "capjs")

ANTIBOT_SETTINGS = frozenset(
    {"USE_ANTIBOT", "ANTIBOT_RECAPTCHA_SCORE", "ANTIBOT_RECAPTCHA_CLASSIC", "ANTIBOT_RECAPTCHA_PROJECT_ID", "ANTIBOT_RECAPTCHA_API_KEY"}
    | {f"ANTIBOT_{provider.upper()}_{kind}" for provider in ANTIBOT_PROVIDERS for kind in ("SITEKEY", "SECRET")}
    | {"ANTIBOT_MCAPTCHA_URL", "ANTIBOT_CAPJS_FRONTEND_URL"}
)


def _blank(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip()


def _is_number(value: Any) -> bool:
    try:
        float(str(value).strip())
    except ValueError:
        return False
    return bool(str(value).strip())


def missing_provider_settings(values: Mapping[str, Any]) -> List[str]:
    """Names of the settings the selected provider needs and ``values`` lacks, ``[]`` when complete or no provider needs keys."""
    mode = str(values.get("USE_ANTIBOT", "")).strip()
    if mode not in ANTIBOT_PROVIDERS:
        return []
    prefix = f"ANTIBOT_{mode.upper()}_"
    invalid: List[str] = []

    def required(name: str) -> None:
        if _blank(values.get(name)):
            invalid.append(name)

    required(prefix + "SITEKEY")
    if mode == "recaptcha":
        if not _is_number(values.get("ANTIBOT_RECAPTCHA_SCORE")):
            invalid.append("ANTIBOT_RECAPTCHA_SCORE")
        classic = values.get("ANTIBOT_RECAPTCHA_CLASSIC")
        if classic == "yes":
            required(prefix + "SECRET")
        elif classic == "no":
            required("ANTIBOT_RECAPTCHA_PROJECT_ID")
            required("ANTIBOT_RECAPTCHA_API_KEY")
        else:
            invalid.append("ANTIBOT_RECAPTCHA_CLASSIC")
    else:
        required(prefix + "SECRET")
        if mode == "mcaptcha":
            required("ANTIBOT_MCAPTCHA_URL")
        elif mode == "capjs":
            required("ANTIBOT_CAPJS_FRONTEND_URL")
    return invalid


def effective_antibot_settings(
    config: Mapping[str, Any],
    service: str,
    defaults: Mapping[str, Any],
    template_settings: Optional[Mapping[str, Any]] = None,
    global_template_settings: Optional[Mapping[str, Any]] = None,
) -> Dict[str, str]:
    """The antibot values ``service`` ends up with.

    Precedence, strongest first: the service's own key, its template layers, the global key, the global
    template layers, the declared default. ``config`` is a (possibly non-default-only) prefixed
    configuration, ``defaults`` the declared defaults.
    """
    values: Dict[str, str] = {}
    for key in ANTIBOT_SETTINGS:
        for source, name in (
            (config, f"{service}_{key}"),
            (template_settings or {}, key),
            (config, key),
            (global_template_settings or {}, key),
            (defaults, key),
        ):
            if name in source:
                values[key] = "" if source[name] is None else str(source[name])
                break
        else:
            values[key] = ""
    return values


ANTIBOT_SUFFIXES = tuple(f"_{name}" for name in ANTIBOT_SETTINGS if name != "USE_ANTIBOT") + ("_USE_TEMPLATE", "_IS_DRAFT")


def touches_antibot(config: Mapping[str, Any]) -> bool:
    """Whether a payload can change the answer to "does this service still have what its challenge provider needs?".

    Matched on the SUFFIX, like ``_touches_http01``: a service-prefixed key counts too. A template change
    counts because a template can carry the provider or its keys. Selecting something that is not a keyed
    provider (``USE_ANTIBOT=no``, ``captcha``) only removes a requirement, so it does not count.
    """
    for key, value in config.items():
        if key == "USE_ANTIBOT" or key.endswith("_USE_ANTIBOT"):
            if str(value).strip() in ANTIBOT_PROVIDERS:
                return True
        elif key in ANTIBOT_SETTINGS or key == "USE_TEMPLATE" or key.endswith(ANTIBOT_SUFFIXES):
            return True
    return False


def _effective(db, config: Mapping[str, Any], service: str, defaults: Mapping[str, Any]) -> Dict[str, str]:
    def layers(key: str) -> Dict[str, Any]:
        return db.get_template_settings(str(config[key])) if config.get(key) else {}

    return effective_antibot_settings(config, service, defaults, layers(f"{service}_USE_TEMPLATE"), layers("USE_TEMPLATE"))


_ANTIBOT_KEY_SUFFIXES = tuple(f"_{name}" for name in ANTIBOT_SETTINGS)


def _is_antibot_key(key: str) -> bool:
    """A provider setting, global or service-prefixed. The control keys (``SERVER_NAME``, ``IS_DRAFT``, ``USE_TEMPLATE``) are not: setting drafts never apply to them."""
    return key in ANTIBOT_SETTINGS or key.endswith(_ANTIBOT_KEY_SUFFIXES)


def drafted_antibot_keys(db) -> Set[str]:
    """The antibot rows kept as RAW-editor setting drafts: stored, never rendered.

    ``get_non_default_settings`` leaves them out unless ``with_setting_drafts`` asks, so the snapshots the
    write paths read hold what is applied today and nothing else.
    """
    rows = db.get_non_default_settings(methods=True, with_drafts=True, with_setting_drafts=True, filtered_settings=tuple(ANTIBOT_SETTINGS))
    return {key for key, row in rows.items() if _is_antibot_key(key) and isinstance(row, Mapping) and row.get("is_draft")}


def applied_antibot_config(
    config: Mapping[str, Any],
    drafted: Set[str],
    draft_settings: Optional[Mapping[str, Optional[bool]]] = None,
    stored: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """``config`` as ``Database.save_config`` will apply it, for the keys the antibot gate reads.

    Mirrors ``_draft_intent`` there. A drafted row that the save does not address (no entry in
    ``draft_settings``) is skipped: the posted value is not written and the row stays a draft. ``True`` stores
    the value as a draft, so it is not applied. ``None`` deletes a drafted row, and on a live row means "leave
    it alone": its stored value stays, and cleanup never deletes a live row the map names, even when the payload
    omits it. ``False`` activates the draft with the posted value, which is the only state that applies it.
    """
    draft_settings = draft_settings or {}
    stored = stored or {}
    applied: Dict[str, Any] = {}
    for key, value in config.items():
        if not _is_antibot_key(key):
            applied[key] = value
            continue
        if key in draft_settings:
            state = draft_settings[key]
            if state is True:
                continue
            if state is None:
                if key not in drafted and key in stored:
                    applied[key] = stored[key]
                continue
        elif key in drafted:
            continue
        applied[key] = value
    for key in draft_settings:
        if _is_antibot_key(key) and key not in config and key in stored and key not in drafted:
            applied[key] = stored[key]
    return applied


# The methods whose global rows a save may delete: ``db_methods.common.EDITABLE_METHODS``, pinned equal by a test.
_EDITABLE_METHODS = frozenset({"ui", "api", "wizard"})
_GLOBAL_READ = tuple(ANTIBOT_SETTINGS) + ("USE_TEMPLATE",)


def _removable_methods(save_method: Optional[str]) -> Set[str]:
    """The methods whose setting rows a full-replace save under ``save_method`` deletes when its payload omits them."""
    if not save_method:
        return set()
    return set(_EDITABLE_METHODS) if save_method in _EDITABLE_METHODS else {save_method}


def _is_gate_key(key: str) -> bool:
    """A stored key the gate reads: a provider setting or a template selection, global or service-prefixed."""
    return _is_antibot_key(key) or key == "USE_TEMPLATE" or key.endswith("_USE_TEMPLATE")


def drops_antibot_settings(config: Mapping[str, Any], stored: Mapping[str, Any]) -> bool:
    """Whether a full-replace payload omits a stored setting the gate reads.

    Such a payload need not name a provider: the save may delete the key while another component's row keeps one.
    """
    return any(key not in config and _is_gate_key(key) for key in stored)


def _with_surviving_rows(db, config: Mapping[str, Any], server_names: Sequence[str], save_method: str):
    """``(config, server_names)`` with what a full-replace save cannot remove: another component's rows and services."""
    removable = _removable_methods(save_method)
    rows = db.get_non_default_settings(methods=True, with_drafts=True, filtered_settings=_GLOBAL_READ)
    names = list(server_names)
    for service in db.get_services(with_drafts=True):
        # Deletion ownership of a service (``config_save._may_remove``) is narrower than that of its settings: no wizard.
        owner = service.get("method")
        # The reserved default server does not run ``antibot``.
        if service["id"] in names or service.get("is_draft") or is_reserved_default_server(service):
            continue
        if owner != save_method and not {owner, save_method} <= {"ui", "api"}:
            names.append(service["id"])
    prefixes = tuple(f"{name}_" for name in names)
    surviving = {
        key: row["value"]
        for key, row in rows.items()
        # A global row under a service prefix is the read's copy of a global value, not a row of the service.
        if _is_gate_key(key) and row.get("method") not in removable and not (row.get("global") is True and key.startswith(prefixes))
    }
    return {**surviving, **config, "SERVER_NAME": " ".join(names)}, names


def own_stored_config(db) -> Dict[str, Any]:
    """The stored configuration as rows, without the copies a multisite read makes of the global values.

    ``get_non_default_settings`` materialises every inherited global value under each service's prefix, so the flat
    snapshot of ``PATCH /global_settings`` still says ``app_ANTIBOT_HCAPTCHA_SECRET: secret`` after the save blanks
    the global ``ANTIBOT_HCAPTCHA_SECRET`` and would hide the break. A copy is a global row under a service prefix;
    a service's own row is not global.
    """
    rows = db.get_non_default_settings(methods=True, with_drafts=True)
    roster = str((rows.get("SERVER_NAME") or {}).get("value", "") or "").split()
    prefixes = tuple(f"{service}_" for service in roster)
    return {key: row["value"] for key, row in rows.items() if not (row.get("global") is True and prefixes and key.startswith(prefixes))}


def _global_layers(db, save_method: Optional[str], draft_settings: Mapping[str, Optional[bool]]):
    """``(declared, stored, kept)`` global values, three layers that must not be confused.

    * ``declared``: the defaults of the settings, with no stored row, template or inheritance on top.
    * ``stored``: the global rows that exist today. The comparison with what a service has TODAY reads these.
    * ``kept``: the stored rows that still exist once the save is done. A save that replaces the global
      configuration (``save_method``, the complete desired state: ``Database.save_config`` cleanup) deletes the editable-method
      rows its payload omits, so those are NOT kept; another component's rows stay. ``save_method=None`` is a save
      that leaves unnamed globals alone (``PATCH``, the services routes). The draft map decides a row it names:
      ``None`` leaves the live row alone, ``True`` turns it into a draft (not applied), ``False`` applies the
      payload's value, which is in ``config`` whenever it exists.
    """
    declared = {key: "" if value is None else str(value) for key, value in db.get_setting_defaults(tuple(ANTIBOT_SETTINGS)).items()}
    rows = db.get_non_default_settings(global_only=True, methods=True, filtered_settings=_GLOBAL_READ)
    stored = {key: str(row["value"]) for key, row in rows.items() if key in _GLOBAL_READ and not row.get("is_draft")}
    removable = _removable_methods(save_method)
    kept = {key: value for key, value in stored.items() if (draft_settings[key] is None if key in draft_settings else rows[key].get("method") not in removable)}
    return declared, stored, kept


def antibot_refusals_for(
    db,
    config: Mapping[str, Any],
    server_names: Sequence[str],
    stored: Optional[Mapping[str, Any]] = None,
    draft_settings: Optional[Mapping[str, Optional[bool]]] = None,
    save_method: Optional[str] = None,
) -> Dict[str, str]:
    """``{service: why}`` for each named online service whose challenge provider would lack settings it needs.

    Judged on the merged ``config`` a write path is ABOUT TO PERSIST, with the inheritance the renderer
    applies, and only on what the save will APPLY: a value aimed at a row kept as a setting draft is left out
    (see ``applied_antibot_config``). A global value is inherited only if it is in ``config`` or is a stored row
    the save keeps (``_global_layers``): one the save is about to delete no longer counts, and a template
    layer or a declared default stands in for nothing it replaced. A service is only refused when its effective
    antibot settings DIFFER from what ``stored`` gives it today: a configuration that was already incomplete keeps
    saving (settings compatibility), and only the change that introduces or keeps editing the gap is refused. A
    service that ``stored`` does not know is compared with the stored services this save no longer lists: the UI
    saves a rename as the new name with its keys and the old one gone, so a service whose effective settings equal
    a vanished one's was renamed, not changed. ``stored=None`` judges every named service as new. Drafts are not
    served, so they are not judged.
    """
    refusals: Dict[str, str] = {}
    # A full-replace payload is not the whole result when the save cannot remove everything it leaves out.
    if save_method and stored is not None and drops_antibot_settings(config, stored):
        config, server_names = _with_surviving_rows(db, config, server_names, save_method)
    # The declared default of USE_ANTIBOT is "no", so a provider can only come from a USE_ANTIBOT value or
    # from a template layer: without either there is nothing to judge, and no database read to pay for.
    if not any(
        (key == "USE_ANTIBOT" or key.endswith("_USE_ANTIBOT"))
        and str(value).strip() in ANTIBOT_PROVIDERS
        or key == "USE_TEMPLATE"
        or key.endswith("_USE_TEMPLATE")
        for key, value in config.items()
        if value
    ):
        return refusals
    draft_settings = draft_settings or {}
    config = applied_antibot_config(config, drafted_antibot_keys(db), draft_settings, stored)
    layers: Optional[tuple] = None
    stored_services = set(str(stored.get("SERVER_NAME", "")).split()) if stored is not None else set()
    vanished = sorted(stored_services - set(str(config.get("SERVER_NAME", "")).split()))
    for service in server_names:
        if str(config.get(f"{service}_IS_DRAFT", "no")).strip() == "yes":
            continue
        if layers is None:
            declared, stored_globals, kept_globals = _global_layers(db, save_method, draft_settings)
            # "after the save" and "today" differ only in the global rows underneath; ``declared`` is shared.
            after = {**kept_globals, **config}
            layers = (declared, after, {**stored_globals, **(stored or {})})
        declared, after, today = layers
        now = _effective(db, after, service, declared)
        missing = missing_provider_settings(now)
        if not missing:
            continue
        if stored is not None and any(
            str(stored.get(f"{origin}_IS_DRAFT", "no")).strip() != "yes" and _effective(db, today, origin, declared) == now
            for origin in ([service] if service in stored_services else vanished)
        ):
            continue
        refusals[service] = f"Service {service} requires valid {now['USE_ANTIBOT'].upper()} settings: {', '.join(missing)}."
    return refusals
