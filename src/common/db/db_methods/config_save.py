#!/usr/bin/env python3
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import chain
from functools import wraps
from hashlib import sha256
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union

from model import (  # type: ignore
    Custom_configs,
    Global_values,
    Jobs_cache,
    Metadata,
    Multiselects,
    Plugins,
    ResourceAttachments,
    Selects,
    Services,
    Services_settings,
    Settings,
    Template_settings,
    Templates,
)

from common_utils import merge_template_settings, split_templates  # type: ignore

from location_claims import FAMILY_SWITCHES, LOCATION_FAMILIES, LOCATION_TRIGGERS, colliding_template_slots, inline_family_conflict  # type: ignore
from default_server import DEFAULT_SERVER_ID, is_reserved_default_server  # type: ignore
from redirect_resolver import config_servers, scan_prefixes  # type: ignore
from resource_group_resolver import is_rule_key, kind_for_key, validate_resource_group_refs  # type: ignore
from ports import list_moved, port_list_setting  # type: ignore

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from .common import (
    EDITABLE_METHODS,
    SAVE_REFUSAL_PREFIX,
    STALE_CONFIG_ERROR,
    DatabaseMixinBase,
    canonicalize_setting_value,
    delete_service_rows,
    lock_refused,
    lock_services,
    refuses_on_lock_loss,
    retry_on_snapshot_restart,
    retry_on_transient_db_errors,
    savepoint_scope,
    tolerate_old_schema,
    transaction_lost,
)
from .services import SERVICE_LOCK_ERROR
from .config_read import InheritedValue, may_collate_to
from .locations import (
    TransactionLocationConfig,
    location_settings_changed,
    location_write_session,
    missing_table,
    saved_location_conflict,
    server_type_attachment_conflict,
)


@dataclass
class _SaveConfigContext:
    """Shared, phase-populated state threaded through the save_config helpers.

    Mirrors the variables the original nested closures captured from the
    enclosing save_config scope. ``config`` and ``db_config`` are the *same*
    dict objects save_config works on (config is mutated in place by the
    reconciliation phase via ``pop``, exactly like before). ``template``,
    ``drafts`` and the lookup dicts are filled in as the corresponding phases
    run, matching the point where the original code defined them.
    """

    config: Dict[str, Any]
    db_config: Dict[str, Any]
    method: str
    normalized_file_names: Dict[str, str]
    # NOTE: typed Any on purpose — the original multisite template-collection loop
    # rebinds the enclosing ``template`` variable to the last Template_settings row
    # (see _sc_collect_multisite_data); that behavior is preserved verbatim.
    template: Any = ""
    drafts: Set[str] = field(default_factory=set)
    settings_dict: Dict[str, dict] = field(default_factory=dict)
    existing_service_settings_dict: Dict[Tuple[str, str, int], dict] = field(default_factory=dict)
    templates: Dict[Any, Dict[Tuple[str, int], Any]] = field(default_factory=dict)
    # Raw environment/variables keys explicitly declared by the caller (e.g.
    # Configurator.explicit_keys), service-prefixed and suffixed forms included. Only
    # consulted when method == "scheduler": a scheduler pass may overwrite a ui/api-owned
    # row only for keys in this set. Empty means the scheduler never touches ui/api rows
    # (the incoming config is treated as default-filled, not user-declared).
    explicit_keys: frozenset = field(default_factory=frozenset)
    # RAW-editor setting-draft states keyed like the config (``KEY`` or ``<service>_KEY``):
    # True drafts the row, False activates it, None deletes a drafted row. Empty for every other
    # caller, which then never sees a drafted row at all -- see _draft_intent.
    draft_settings: Dict[str, Optional[bool]] = field(default_factory=dict)
    # ``Services`` rows this save holds a row lock on (see ``_sc_lock_services``).
    locked_services: Set[str] = field(default_factory=set)
    # Set once the one statement that locks the services of the save has run: a row the save needs after that is a divergence
    # from the dry run, never locked late (see ``_UncoveredServiceLock``).
    services_lock_closed: bool = False
    # setting id -> plugin id, read on first use (see ``_sc_plugin_id``).
    plugin_ids: Optional[Dict[str, str]] = None
    # Set by the rename, draft and hard-delete steps; the flag row is written once, after the last Services row is locked.
    custom_configs_changed: bool = False
    # The fleet's members of each port list, ``{group: {key: value}}``, read once per pass by ``_sc_collect_multisite_data``
    # instead of once per service and group (see ``_moved_port_groups``). ``None`` until that has run.
    fleet_port_lists: Optional[Dict[str, Dict[str, Any]]] = None
    # The global values in force before this save and after it, ``{(setting id, suffix): value}`` (``_sc_resolve_globals``).
    globals_before: Dict[Tuple[str, int], str] = field(default_factory=dict)
    globals_after: Dict[Tuple[str, int], str] = field(default_factory=dict)
    # ``{service: {(setting id, suffix): value}}`` of the stored non-draft rows. Filled by ``_sc_collect_multisite_data``.
    stored_by_service: Dict[str, Dict[Tuple[str, int], str]] = field(default_factory=dict)
    # Keys the cleanup pass removes, ``{(service id, setting id, suffix)}``.
    removed_rows: Set[Tuple[str, str, int]] = field(default_factory=set)
    # A scheduler save that declares the operator's keys: every other key is a copy Configurator expanded.
    explicit_only: bool = False
    # Setting ids of plugins that stay in the database (method other than "manual") but whose keys this scheduler payload does not
    # carry: their files are not restored yet, so the Configurator dropped their variables as unknown. Empty for every other caller.
    unrestored_setting_ids: Set[str] = field(default_factory=set)
    # A partial save: the keys the caller posted. ``config`` then also holds the stored global rows, as context for decisions
    # (the active template, the anchored slots of a multiple setting); only a posted key is ever written. ``None`` otherwise.
    posted_keys: Optional[frozenset] = None


# Attempts of one save, the first included, when its write pass needs a ``Services`` row the one-statement lock did not cover.
_SERVICE_LOCK_ATTEMPTS = 3


class _UncoveredServiceLock(Exception):
    """The write pass needs a ``Services`` row the lock taken before the first write did not cover.

    The dry run that names the rows to lock reads the state stored when it ran, and a plugin template default (or a row another
    writer committed) can change before the write pass. Locking the row then would take it after the first write and out of
    id order, the order ``create_certificate`` and the other writers invert. The save rolls back and starts again instead.
    """

    def __init__(self, services: Set[str]):
        super().__init__(f"Services row(s) {sorted(services)} not covered by the lock taken before the first write")
        self.services = services


def _retry_on_uncovered_service_lock(save: Any) -> Any:
    """Run a save again from its dry run, twice at most, when its write pass met a service row the first lock missed; then refuse."""

    @wraps(save)
    def wrapper(self, *args, **kwargs):
        for attempt in range(1, _SERVICE_LOCK_ATTEMPTS + 1):
            try:
                return save(self, *args, **kwargs)
            except _UncoveredServiceLock as exc:
                self.logger.warning(f"Config save attempt {attempt}/{_SERVICE_LOCK_ATTEMPTS} rolled back: {exc}")
        return SERVICE_LOCK_ERROR

    return wrapper


# Keys that shape the roster or the database itself; a draft of one would mean nothing. Same set
# as 1.6.15 (Database.py `protected_draft_setting_ids`).
PROTECTED_DRAFT_SETTINGS = frozenset({"SERVER_NAME", "MULTISITE", "IS_DRAFT", "USE_TEMPLATE", "DATABASE_URI"})


def _draft_intent(ctx: "_SaveConfigContext", full_key: str, setting_id: str, row_is_draft: bool) -> Tuple[Optional[str], bool, Optional[bool]]:
    """What a save does with the setting-draft state of one key: ``(action, desired, explicit)``.

    ``action`` is ``"delete"`` (the map says None and the row is a draft), ``"skip"`` (leave the key
    alone: None on a non-draft row, or a drafted row the caller sent no state for) or None
    (process the key normally, persisting ``desired``). A drafted row is opaque to any save that
    does not address it explicitly: the composition editor, the API and the scheduler post the
    EFFECTIVE value back, and that must neither rewrite nor activate the retained draft.
    """
    explicit = None if setting_id in PROTECTED_DRAFT_SETTINGS else ctx.draft_settings.get(full_key)
    if explicit is None and setting_id not in PROTECTED_DRAFT_SETTINGS and full_key in ctx.draft_settings:
        return ("delete" if row_is_draft else "skip"), False, None
    if row_is_draft and explicit is None:
        return "skip", True, None
    return None, bool(explicit), explicit


# The settings a location is rendered from: the triggers, the paths and their switches.
_LOCATION_SETTINGS = frozenset((*LOCATION_TRIGGERS, *(path for _, path in LOCATION_FAMILIES.values() if path), *FAMILY_SWITCHES.values()))


def _split_suffix(suffix_rx, key: str) -> Tuple[str, int]:
    if not suffix_rx.search(key):
        return key, 0
    base, suffix = key.rsplit("_", 1)
    return base, int(suffix)


def _is_reserved(service: Any) -> bool:
    """Is this ``bw_services`` ROW the reserved default server -- id AND method?

    The three deletion-ownership lists below all used to test the id alone, which also caught an
    operator's own service that took the name before 1.7 reserved it. That row has no ``server{}``
    block any more (``http.conf`` drops the id by name, whatever the method) and the seeding refuses
    to adopt it, so renaming or deleting it is the only recovery the product offers -- and excluding
    it here made both the API and the UI answer success while the row survived.
    """
    return is_reserved_default_server({"id": service.id, "method": service.method})


def _may_remove(ctx_method: str, row_method: str) -> bool:
    """May a save running under ``ctx_method`` take a ``row_method``-owned service off the
    roster? DELETION ownership, deliberately narrower than ``EDITABLE_METHODS`` -- widening it
    would make the undeletable wizard service deletable by a save that simply omits it. Shared
    by the removal list and the rename detection so the two can never drift apart."""
    return row_method == ctx_method or (row_method in ("ui", "api") and ctx_method in ("ui", "api"))


def _scheduler_can_override(ctx: _SaveConfigContext, full_key: str, incoming_value: Any) -> bool:
    """Whether a scheduler-method pass may overwrite a ui/api-owned row for ``full_key``.

    Only keys explicitly declared in the environment (``ctx.explicit_keys``) qualify, so a
    default-filled scheduler pass never clobbers UI/API customizations. The Linux dummy
    variables.env ships ``SERVER_NAME=`` — an explicitly-declared but EMPTY SERVER_NAME must
    not clobber a ui/api-owned service list.
    """
    if full_key not in ctx.explicit_keys:
        return False
    if full_key == "SERVER_NAME" and not str(incoming_value).strip():
        return False
    return True


def _log_ownership_refusal(logger, ctx: _SaveConfigContext, target: str, owner_method: Optional[str]) -> None:
    """Report a write dropped purely because the incoming method may not overwrite the row's.

    That refusal used to be entirely silent: the caller got an empty changed-plugins set and no
    way to tell its write had been dropped, which is how `PATCH /global_settings` answered 200
    "success" having written nothing.

    A SCHEDULER refusal is not that -- it is `_scheduler_can_override` doing its job, and it is
    the steady state, not an incident. Configurator default-fills every setting before applying
    the environment, so every ui/api-customised row is refused on every scheduler pass; at WARNING
    that is one line per customised setting per service per save. Hence debug for scheduler,
    warning for the callers that actually asked for a specific write and did not get it.
    """
    # method-decision: deliberate: picks a log level, owns nothing. See the docstring above for why scheduler is quieter.
    message = f"Refusing to overwrite {target} (owned by method {owner_method}) with method {ctx.method}: value left unchanged"
    if ctx.method == "scheduler":
        logger.debug(message)
    else:
        logger.warning(message)


def _get_setting_file_name(
    ctx: _SaveConfigContext,
    setting_type: str,
    original_key: str,
    value_changed: bool,
    current_file_name: str = "",
) -> Tuple[Optional[str], bool]:
    if setting_type != "file":
        return None, False

    if original_key in ctx.normalized_file_names:
        file_name = ctx.normalized_file_names[original_key]
        return file_name or None, file_name != current_file_name

    # If value was edited without a file name metadata, clear stale file references.
    if value_changed and current_file_name:
        return None, True

    return None, False


def _is_default_value(
    ctx: _SaveConfigContext,
    val: str,
    key: str,
    setting: dict,
    template_default: Optional[str] = None,
    suffix: int = 0,
    is_global: bool = False,
) -> bool:
    """
    Determines whether the provided value is considered the default value.
    This function checks the value 'val' against an expected default based on several conditions:
    1. If a 'template_default' is provided (i.e., not None), then the expected default is
        this template value, and the function returns True only if 'val' exactly matches it.
    2. If 'template_default' is None:
        - If the configuration key 'key' is not present in both 'config' and 'db_config',
          then the expected default is defined by setting["default"].
        - Otherwise, the expected default should be one of the values associated with 'key'
          in either 'config' or 'db_config'.
    """
    if template_default is not None:
        return val == template_default

    if (is_global and not suffix) or (key not in ctx.config and key not in ctx.db_config):
        return val == setting["default"]

    if is_global:
        return False

    # Acceptable values are the ones from either config or db_config.
    return (
        val in (ctx.config.get(key), ctx.db_config.get(key)) if not suffix else val in (ctx.config.get(f"{key}_{suffix}"), ctx.db_config.get(f"{key}_{suffix}"))
    )


def _check_value(
    ctx: _SaveConfigContext,
    key: str,
    value: str,
    setting: dict,
    template_default: Optional[str],
    suffix: int,
    is_global: bool = False,
) -> bool:
    """
    Determine if a configuration value should be considered default.

    Immediately returns False for the key "SERVER_NAME". For non-suffix values, if a template default
    is provided, the value must match it; otherwise, the value must satisfy is_default_value using the
    original key. For suffix values, if the base value (using key) is not default, the check passes;
    otherwise, the suffix value must also be default (using original_key).
    """
    if key == "SERVER_NAME":
        return False

    return _is_default_value(ctx, value, key, setting, template_default, suffix, is_global)


def _canonicalize_stored_value(
    setting_type: Optional[str],
    value: Any,
    separator: Optional[str] = " ",
    options: Optional[List[str]] = None,
    case_insensitive: bool = False,
) -> Any:
    """Canonicalize a value to its stored form by setting type (mirrors
    ``Configurator.__normalize_value``): trim -> check yes/no -> size/duration NGINX unit
    form -> select/multiselect casefold to declared option casing (when ``case_insensitive``)
    -> multivalue/multiselect trimmed items. Invalid size/duration values are left unchanged
    so the stored value stays whatever was provided. Other types untouched."""
    canonical = canonicalize_setting_value(setting_type, value, separator, options, case_insensitive)
    return value if canonical is None else canonical


def _compute_anchored_slots(ctx: "_SaveConfigContext", cfg: Dict[str, str], template_settings: Dict[Tuple[str, int], Any], suffix_rx) -> set:
    """Multiple-group slots kept alive by a member the user actually set.

    A slot ``(group, suffix>=1)`` is *anchored* when at least one of its members in the incoming
    config differs from its template-or-plugin default. ``get_config`` re-materialises every member
    of a detected slot at its default, so the scheduler round-trip re-ingests those default
    siblings; an anchored slot survives on its non-default member's row, which makes the default
    siblings spurious -- and persisting them renders the field disabled in the Web UI even though
    the value was never touched. A slot with no anchor is a user-declared all-default slot and must
    be kept, or it would vanish.
    """
    anchored = set()
    for anchor_key, anchor_value in cfg.items():
        anchor_suffix = 0
        anchor_base = anchor_key
        if suffix_rx.search(anchor_base):
            anchor_suffix = int(anchor_base.split("_")[-1])
            anchor_base = anchor_base[: -len(str(anchor_suffix)) - 1]
        if anchor_suffix == 0:
            continue
        anchor_setting = ctx.settings_dict.get(anchor_base)
        if not anchor_setting or not anchor_setting.get("multiple"):
            continue
        # ``template_settings`` is the service's layers already folded last-wins, so the
        # anchor is compared against the value that will actually be in effect. Resolving one
        # layer here would call a member "non-default" against a default a later layer overrides.
        anchor_default = template_settings.get((anchor_base, anchor_suffix))
        if anchor_default is None:
            anchor_default = anchor_setting["default"]
        if anchor_value != anchor_default:
            anchored.add((anchor_setting["multiple"], anchor_suffix))
    return anchored


def _compute_template_slots(ctx: "_SaveConfigContext", template_ids: List[str]) -> set:
    """Slots kept alive by a template that defines any member at that suffix.

    ``get_config`` rebuilds such a slot from ``Template_settings`` with no row of its own, so its
    default members must not be persisted either. Keyed per ``(group, suffix)`` so the partial case
    works too: a template's ``HOST_1`` keeps its sibling ``TIMEOUT_1``'s slot alive.

    UNION across the service's layers, not a last-wins fold: liveness is "does ANY layer define
    any member at this suffix". A fold would answer with the last layer only, so a slot supplied
    by an earlier layer would be treated as dead and its default members persisted as real rows
    -- which disables the field in the Web UI even though nobody ever typed in it.
    """
    slots = set()
    for template_id in template_ids:
        for member_id, member_suffix in ctx.templates.get(template_id) or {}:
            if member_suffix and member_suffix > 0:
                member_setting = ctx.settings_dict.get(member_id)
                if member_setting and member_setting.get("multiple"):
                    slots.add((member_setting["multiple"], member_suffix))
    return slots


def _fleet_port_lists(ctx: _SaveConfigContext) -> Dict[str, Dict[str, Any]]:
    """Every ``db_config`` / ``config`` key that is a member of a port list, grouped by list (incoming wins per key).

    One walk over both dicts. ``_moved_port_groups`` used to repeat that walk for every group of every service, which made a
    save quadratic in the number of services (a 50-service save spent a seventh of its time there).
    """
    fleets: Dict[str, Dict[str, Any]] = {}
    for source in (ctx.db_config, ctx.config):
        for key, value in source.items():
            group = port_list_setting(key)
            if group is not None:
                fleets.setdefault(group, {})[key] = value
    return fleets


def _moved_port_groups(ctx: _SaveConfigContext, service_config: Dict[str, Any]) -> Set[str]:
    """The port lists this service is actually MOVING, out of what it posted.

    A port list is atomic: a service listens on the list it declares, and
    ``ports.drop_inherited_ports`` reads the presence of any member as "this whole list is mine".
    Deciding member by member — which is what ``_is_default_value`` does for every other setting —
    breaks that in both directions:

    * a form that posts the fleet's list back unchanged had its base dropped (it equals the
      declared default) while a repetition survived (it does not), leaving a one-member row that
      says "this service listens on 8081 only". The fleet's main port then disappeared from a
      service that asked for nothing. The base is only recognisable as "the fleet's value" through
      the DECLARED DEFAULT when no global row exists, which is exactly what a snapshot of the
      non-default settings (``routers/services.py:62``) does not carry.
    * a form that changes one repetition had the unchanged base dropped, so the service declared
      the repetition alone and lost the base it had just been shown.
    * undoing a move left the member that sits on the fleet's own value behind, because that value
      never CHANGES and the update branch can only delete a row that changed. One stale row is a
      whole declaration, so the service that had just been put back on the fleet's ports kept only
      the first of them.

    So the unit of decision is the group: if any posted member differs from the fleet's effective
    value for that member, the service is moving that list and every posted member is persisted,
    default-valued ones included. If none differs, the service is restating what it already
    inherits and the group is REMOVED — no row is written and any row still standing is deleted, so
    the service goes back to tracking the fleet like every other multisite setting a form posts back
    unchanged. The caller routes the "none differs" verdict through the spurious-sibling branch for
    exactly that reason: it deletes on method compatibility alone, without needing a changed value.

    The comparison is between LISTS, through ``ports.list_moved`` — the same function the http-01
    gate and the request-time authority use, so the lot carries ONE definition of "moved". Deciding
    member by member instead read "not moved" whenever the posted keys were a SUBSET of the fleet's
    and each posted member happened to match, which is a different question entirely:

    * a service really moved to ``HTTP_PORT=9000`` keeps its row until the fleet later converges
      onto 9000 and adds ``HTTP_PORT_1=9001``. The next unrelated ``PATCH /services`` re-posts the
      full snapshot, the per-member check finds 9000 == 9000 and deletes the row, and the service
      silently gains 9001 — a listener nobody asked for.
    * the documented way to shorten a list is an empty ``_N``. Re-post the service without it and
      the per-member check sees only ``HTTP_PORT=8080``, matching the fleet's base, and undoes the
      shortening.

    Both are "fewer members than the fleet, all of them equal", which as a LIST is a move and as a
    bag of members is not. ``collect_ports`` sorts by suffix on both sides, so the ordered compare
    is safe whatever order the keys arrive in.

    The fleet's list is the union of the port keys present in ``db_config`` and in the incoming
    config (incoming wins per key), plus the DECLARED default for the base member — the part that
    has no row when the fleet never moved off it. ``db_config`` is populated for
    ``method='autoconf'`` only, and is the only source of the fleet's list there, because
    ``Config.__get_full_env`` emits no globals.
    """
    moved: Set[str] = set()
    fleets = ctx.fleet_port_lists if ctx.fleet_port_lists is not None else _fleet_port_lists(ctx)
    for group in {port_list_setting(key) for key in service_config} - {None}:
        setting = ctx.settings_dict.get(group)
        if setting is None:
            continue
        fleet = dict(fleets.get(group, {}))
        # The base is the one member that can be absent from both sources and still be the fleet's:
        # `save_config` writes no row for a value equal to the declared default.
        fleet.setdefault(group, setting["default"])
        if list_moved(service_config, fleet, group):
            moved.add(group)
    return moved


def _slot_flags(setting: dict, suffix: int, value: str, template_setting_default: Optional[str], alive_slots: set) -> Tuple[bool, bool]:
    """``(is_spurious_default_sibling, is_anchorless_multiple_member)`` for a suffixed group member.

    ``alive_slots`` are the slots kept alive by an anchor row or by a template.

    * spurious   -- a default-valued member of a kept-alive slot: drop it, the slot survives via its
      anchor member or its template and the field stays editable.
    * anchorless -- a member of a slot kept alive by nothing: persist it even at its default, else
      the whole user-declared all-default slot would vanish.
    """
    group = setting.get("multiple")
    if suffix <= 0 or group is None:
        return False, False
    slot_default = template_setting_default if template_setting_default is not None else setting["default"]
    alive = (group, suffix) in alive_slots
    return (value == slot_default and alive), (not alive)


def _colliding_template_keys(cfg: Dict[str, str], stored: Dict[str, str], template_settings: Dict[Tuple[str, int], Any], groups: Dict[str, Any]) -> set:
    """The keys whose template slot the read path drops (``colliding_template_slots``): blank is what they inherit.

    Judged on the posted keys and again with the ``stored`` rows over them, which is what the caller read: the save that
    removes the colliding rule still carries the blank of that read, and storing it would keep the slot empty for good.
    A value that is blank or the template's own is such an echo, not the user's.
    """
    collided = set()
    for config in (cfg, cfg | stored):
        values = config.copy()
        template_keys = set()
        for (setting_id, suffix), default in template_settings.items():
            key = f"{setting_id}_{suffix}" if suffix else setting_id
            if values.get(key) in (None, "", default):
                values[key] = default or ""
                template_keys.add(key)
        collided.update(colliding_template_slots(values, [], template_keys, values.keys() - template_keys, groups))
    return collided


class _TemplateContract:
    """What one service inherits under a template, before and after this save, and which posted values are only that.

    The precedence ``get_config`` reads with: the service's own value, the template selected on the service, the value set
    globally, the template selected globally, the plugin default. ``None`` as a service template means it inherits the global one.
    """

    def __init__(self, ctx: _SaveConfigContext, server_name: str, service_config: Dict[str, str], suffix_rx, own_after: Optional[str]):
        self.ctx = ctx
        self.server_name = server_name
        stored = ctx.stored_by_service.get(server_name, {})
        self.own_before = stored.get(("USE_TEMPLATE", 0))
        self.own_after = own_after

        rows_after = {
            (key, suffix): value
            for (key, suffix), value in stored.items()
            if (server_name, key, suffix) not in ctx.removed_rows and not self._undeclared_scheduler_row(key, suffix)
        }
        for original_key, value in service_config.items():
            key, suffix = _split_suffix(suffix_rx, original_key)
            if key not in _LOCATION_SETTINGS:
                continue
            row = ctx.existing_service_settings_dict.get((server_name, key, suffix))
            if ctx.explicit_only:
                declared = f"{server_name}_{original_key}" in ctx.explicit_keys
            else:
                declared = not isinstance(value, InheritedValue) and value != self.resolve(own_after, ctx.globals_after, key, suffix)[0]
                declared = declared and not self._read_back(row, key, suffix, value)
            if declared:
                rows_after[(key, suffix)] = value
            elif row and value != row["value"]:
                rows_after.pop((key, suffix), None)

        self.before = self._inherited(self.own_before, ctx.globals_before, stored)
        self.after = self._inherited(self.own_after, ctx.globals_after, rows_after)

    def _undeclared_scheduler_row(self, key: str, suffix: int) -> bool:
        full_key = f"{self.server_name}_{key}" + (f"_{suffix}" if suffix else "")
        row = self.ctx.existing_service_settings_dict.get((self.server_name, key, suffix))
        return bool(self.ctx.explicit_only and row and row["method"] == "scheduler" and full_key not in self.ctx.explicit_keys)

    def _read_back(self, row: Optional[dict], key: str, suffix: int, value: str) -> bool:
        """The Web UI posts what it read: a value the service had without a row is not a new one."""
        if self.ctx.method not in ("ui", "wizard") or row or self.own_before != self.own_after:
            return False
        return value == self.resolve(self.own_before, self.ctx.globals_before, key, suffix)[0]

    def layers(self, own: Optional[str], stored: Dict[Tuple[str, int], str]) -> Dict[Tuple[str, int], Any]:
        """The merged settings of the template in force."""
        value = own if own is not None else stored.get(("USE_TEMPLATE", 0), "")
        return merge_template_settings(self.ctx.templates, split_templates(value))

    def resolve(self, own: Optional[str], stored: Dict[Tuple[str, int], str], key: str, suffix: int) -> Tuple[str, bool]:
        """``(value, from a template)`` of a service without a value of its own."""
        layers = self.layers(own, stored)
        if own is not None and (key, suffix) in layers:
            return layers[(key, suffix)] or "", True
        if (key, suffix) in stored:
            return stored[(key, suffix)], False
        if own is None and (key, suffix) in layers:
            return layers[(key, suffix)] or "", True
        return self.ctx.settings_dict.get(key, {}).get("default", ""), False

    def _inherited(self, own: Optional[str], stored: Dict[Tuple[str, int], str], rows: Dict[Tuple[str, int], str]):
        """``inherited(key, suffix)``, a template slot the read path drops being blank."""
        groups = {key: setting["multiple"] for key, setting in self.ctx.settings_dict.items()}
        location_groups = {groups.get(path) for _, path in LOCATION_FAMILIES.values() if path} - {None}
        keys = set(chain(rows, stored, self.layers(own, stored)))
        values, template_keys, user_keys = {}, set(), set()
        for key, suffix in (key for key in keys if key[0] in _LOCATION_SETTINGS or groups.get(key[0]) in location_groups):
            name = f"{key}_{suffix}" if suffix else key
            if (key, suffix) in rows:
                values[name], from_template = rows[(key, suffix)], False
            else:
                values[name], from_template = self.resolve(own, stored, key, suffix)
            if from_template:
                template_keys.add(name)
            elif (key, suffix) in rows or (key, suffix) in stored:
                user_keys.add(name)
        dropped = colliding_template_slots(values, [], template_keys, user_keys, groups)

        def inherited(key: str, suffix: int) -> str:
            if (f"{key}_{suffix}" if suffix else key) in dropped:
                return self.ctx.settings_dict.get(key, {}).get("default", "")
            return self.resolve(own, stored, key, suffix)[0]

        return inherited

    def is_default(self, original_key: str, key: str, suffix: int, value: str, posted: Any) -> bool:
        """Whether this posted value is no value of the service: nothing to store, and a row of it can go."""
        ctx = self.ctx
        if key == "SERVER_NAME":
            return False
        full_key = f"{self.server_name}_{original_key}"
        if isinstance(posted, InheritedValue) or (ctx.explicit_only and full_key not in ctx.explicit_keys):
            return True
        # What the environment declares on a service stays, the inherited value included: a later global value must not reach it.
        # So do autoconf labels: a label stays until it is removed.
        if ctx.explicit_only or ctx.method == "autoconf":
            return False
        # Naming the global template on a service selects it there, where it comes before the values set globally.
        if key == "USE_TEMPLATE" and value and self.own_after == value:
            return False
        if value == self.after(key, suffix):
            return True
        # The Web UI posts every service's current values: one it already had without a row is not new. On a template
        # change its form still carries the inherited global values, but no template value.
        if ctx.method not in ("ui", "wizard") or (self.server_name, key, suffix) in ctx.existing_service_settings_dict or value != self.before(key, suffix):
            return False
        return self.own_before == self.own_after or (
            (key, suffix) in ctx.globals_before and not self.resolve(self.own_before, ctx.globals_before, key, suffix)[1]
        )


class DatabaseConfigSaveMixin(DatabaseMixinBase):
    """Whole-configuration persistence (save_config)."""

    @staticmethod
    def _config_token_of(session) -> str:
        """Return a digest of every row a ui/api save may delete or rewrite: the services and the settings of the editable methods."""
        digest = sha256()
        for query in (
            select(Services.id, Services.method, Services.is_draft).where(Services.method.in_(EDITABLE_METHODS)).order_by(Services.id),
            select(
                Services_settings.service_id,
                Services_settings.setting_id,
                Services_settings.suffix,
                Services_settings.value,
                Services_settings.file_name,
                Services_settings.method,
                Services_settings.is_draft,
            )
            .where(Services_settings.method.in_(EDITABLE_METHODS))
            .order_by(Services_settings.service_id, Services_settings.setting_id, Services_settings.suffix),
            select(
                Global_values.setting_id,
                Global_values.suffix,
                Global_values.value,
                Global_values.file_name,
                Global_values.method,
                Global_values.is_draft,
            )
            .where(Global_values.method.in_(EDITABLE_METHODS))
            .order_by(Global_values.setting_id, Global_values.suffix),
        ):
            for row in session.execute(query):
                digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
            digest.update(b"\x00")
        return digest.hexdigest()

    @retry_on_transient_db_errors
    def get_config_token(self) -> str:
        """Return the version of the configuration a ui/api caller is about to read.

        Read it BEFORE the snapshot the save is built from, and hand it to ``save_config(config_token=...)``: the
        save is refused when the stored configuration no longer matches it. A change committed between the token
        and the snapshot only makes the save refuse needlessly, never apply a stale one. The token covers the rows
        owned by ui, api and wizard (what such a save can delete or rewrite); scheduler, autoconf and manual rows,
        custom configs and the job cache do not move it.
        """
        with self._db_session() as session:
            return self._config_token_of(session)

    @refuses_on_lock_loss
    @retry_on_snapshot_restart
    @_retry_on_uncovered_service_lock
    def save_config(
        self,
        config: Dict[str, Any],
        method: str,
        changed: Optional[bool] = True,
        file_names: Optional[Dict[str, str]] = None,
        *,
        skip_service_management: bool = False,
        disable_cleanup: bool = False,
        explicit_keys: Optional[Set[str]] = None,
        draft_settings: Optional[Dict[str, Optional[bool]]] = None,
        retry_on_conflict: bool = True,
        refuse_unknown_templates: Optional[bool] = None,
        partial: bool = False,
        config_token: Optional[str] = None,
    ) -> Union[str, Set[str]]:
        """Save the config in the database.

        Args:
            config_token: The ``get_config_token()`` read before the snapshot ``config`` was built from. When given, the save
                          returns ``STALE_CONFIG_MESSAGE`` without writing anything if the ui/api-owned rows changed since
                          (checked under the location write lock every save takes first): a snapshot older than the stored
                          configuration would delete a service created in between, with its custom configs and job cache,
                          and revert what another save changed. Callers that send a deliberate full replacement (scheduler,
                          autoconf, bwcli, restores) pass none and are unaffected.
            partial: ``config`` holds only the keys the caller changes, not the whole configuration. The stored
                     non-draft global rows are layered under it as read-only context, read inside the save's own
                     transaction (every save holds the location write lock, so the context cannot move under it), so
                     each key is decided with its template and multiple-setting slot context. Only the keys in
                     ``config`` are written: a global row missing from it is kept, not deleted, and an empty ``config``
                     saves nothing. For global-only callers: pair it with ``skip_service_management``.
            refuse_unknown_templates: Whether a changed ``USE_TEMPLATE`` naming a template that does
                                      not exist is refused, under the location lock, so a concurrent
                                      ``delete_template`` cannot leave a dangling reference. ``None``
                                      keeps the default rule: refused for the web UI and the API
                                      (``ui``, ``api``), accepted for the others (the scheduler and
                                      autoconf read the environment, where a template an external
                                      plugin ships is named before the plugin is installed). ``True``
                                      refuses for any method, ``False`` never refuses.
            explicit_keys: Raw environment/variables keys explicitly declared by the
                           caller (e.g. Configurator.explicit_keys), service-prefixed
                           and suffixed forms included. Only consulted when
                           method == "scheduler": a scheduler pass may overwrite a
                           ui/api-owned row only for keys in this set. None or empty
                           means the scheduler never touches ui/api-owned rows (the
                           incoming config is treated as default-filled, not
                           user-declared).
            skip_service_management: When True, the entire service-management block is
                                     skipped — service settings cleanup, the SERVER_NAME
                                     reconciliation that adds/draftifies/deletes Services
                                     rows, and the multisite per-service settings pass.
                                     Use this when the caller only intends to update
                                     global settings and must not touch any service rows.
                                     The historical name was ``global_only`` which was
                                     misleading: it does not restrict input to global
                                     settings, it only disables the service-management
                                     side-effects.
            draft_settings: RAW-editor setting-draft states keyed by the unprefixed global
                            setting id or the full ``<service>_<setting>`` key. ``True``
                            drafts the row (stored, never rendered), ``False`` activates it,
                            ``None`` deletes an existing draft row. Absent keys keep their
                            state, and a drafted row is left untouched by a save that does not
                            address it here.
            retry_on_conflict: Recompute and save once more when the flush hits a unique
                               violation because another writer inserted the same rows
                               between our read and our flush. Set False on the retry
                               itself so a genuine conflict cannot loop.
        """
        to_put = []
        to_update = []
        to_delete = []
        conflict = None
        changed_plugins = set()
        changed_services = False
        service_template_change = False

        normalized_file_names = {k: ("" if v is None else v.strip()) for k, v in (file_names or {}).items()}

        # A value that opens a PEM block and never closes it is a multi-line setting that lost
        # everything past its first line on the way through a variables file, never something an
        # operator declared. Saving it replaces a working certificate with its own header and
        # hands the setting to whichever method is writing, so drop those keys entirely and keep
        # what is already stored.
        truncated_pem_keys = {k for k, v in config.items() if isinstance(v, str) and "-----BEGIN" in v and "-----END" not in v}
        if truncated_pem_keys:
            self.logger.error(f"Ignoring truncated PEM value for {', '.join(sorted(truncated_pem_keys))}, keeping the stored one")
            config = {k: v for k, v in config.items() if k not in truncated_pem_keys}
            explicit_keys = {k for k in explicit_keys if k not in truncated_pem_keys} if explicit_keys else explicit_keys

        # The passes below pop as they go (DATABASE_URI, then every `<service>_IS_DRAFT` marker),
        # so they drain whatever dict they are handed. Two things went wrong with that: the
        # conflict retry replayed the drained dict and published services the caller had marked as
        # drafts, and a caller that keeps its payload (autoconf hands over its long-lived config)
        # saw it come back short and read the difference as a configuration change on the next
        # pass. Drain a copy and leave the caller's dict, which is also what the retry replays.
        # Shallow on purpose: this carries every setting of every service, and only its own keys
        # are ever removed, never a value mutated in place.
        retry_config = config
        config = config.copy()

        with location_write_session(self) as (session, lock_error):
            if lock_error:
                return lock_error

            # Compared under the lock every save takes first, before anything is read or written: a save that committed while this one
            # waited is seen, and refusing here leaves no partial effect behind. PATCH /global_settings (partial) and every other
            # writer hold the same lock, so none can commit between this compare and the commit below.
            if config_token is not None and self._config_token_of(session) != config_token:
                return STALE_CONFIG_ERROR

            # Cleanup can expose an inherited location even when the payload has no location keys.
            # Read stored settings on this session, once the lock is held.
            stored_values = TransactionLocationConfig(self, session).get_non_default_settings(with_drafts=True)
            ctx = _SaveConfigContext(
                config=config,
                db_config=stored_values if method == "autoconf" else {},
                method=method,
                normalized_file_names=normalized_file_names,
                explicit_keys=frozenset(explicit_keys or ()),
                explicit_only=method == "scheduler" and explicit_keys is not None,
                draft_settings={k: v for k, v in (draft_settings or {}).items() if isinstance(k, str) and (v is None or isinstance(v, bool))},
            )

            self.logger.debug(f"Saving config for method {method}")

            # The Web UI and the API refuse a shared name before they save; the other writers cannot be refused.
            if method not in ("ui", "api") and not skip_service_management:
                self._warn_shared_server_names(config)

            stored_services = session.execute(select(Services.id, Services.method, Services.is_draft)).all()
            stored_service_ids = {service.id for service in stored_services}
            service_ids = set(str(config.get("SERVER_NAME", "")).split()) | stored_service_ids
            # Services this save may write, found while it validates: the ones whose values change, below.
            touched_services: Set[str] = set()
            # Only values this save actually changes. Callers hand us the MERGED config (autoconf
            # and the scheduler always do), so validating all of it would let one pre-existing
            # illegal row — and the DB is known to hold some — refuse every future save, forever.
            # That also contradicts the rule the API routers state verbatim (services.py,
            # global_settings.py): never validate the merged snapshot. Comparing against what is
            # actually stored still closes the PUT /global_settings/config bypass, and costs one
            # config read instead of one validation round trip per key.
            known_templates: Optional[Set[str]] = None
            # Filled by the first validation; local, so a retried save reads it again.
            settings_cache: Dict[str, Settings] = {}
            refuse_templates = method in ("ui", "api") if refuse_unknown_templates is None else refuse_unknown_templates
            for key, value in config.items():
                if key == "DATABASE_URI":
                    continue
                normalized = "" if value is None else str(value)
                previous = stored_values.get(key)
                if previous is not None and normalized == str(previous):
                    continue
                touching = {service_id for service_id in stored_service_ids if key.startswith(f"{service_id}_")}
                touched_services |= touching
                is_service_setting = bool(touching) or any(key.startswith(f"{service_id}_") for service_id in service_ids)
                success, error = self.is_valid_setting(
                    key,
                    value=normalized,
                    multisite=is_service_setting,
                    session=session,
                    extra_services=list(service_ids),
                    settings_cache=settings_cache,
                )
                if not success:
                    return f"Invalid setting {key}: {error}"

                # USE_TEMPLATE's regex is `^.*$` (the ids are user-created), so only a lookup can tell a
                # typo from a template. Read on this session, under the lock, so a `delete_template`
                # cannot land between this check and the commit. Same wording as the API routers.
                # By default only a person's edit (UI, API) is refused: the scheduler and autoconf read the
                # environment, where a template an external plugin ships is named before the plugin
                # is installed. Refusing there would fail the first-boot save; the Configurator only
                # warns, and generation drops the unknown layer until the plugin lands. A caller that
                # checked the reference before the save (``PUT /global_settings/config``) asks for the
                # refusal under the lock for its own method with ``refuse_unknown_templates=True``.
                if refuse_templates and (key == "USE_TEMPLATE" or key.endswith("_USE_TEMPLATE")):
                    if known_templates is None:
                        known_templates = set(session.scalars(select(Templates.id)))
                    if unknown := [(position, layer) for position, layer in enumerate(split_templates(normalized), start=1) if layer not in known_templates]:
                        return f"Invalid setting {key}: " + ", ".join(f'unknown template "{layer}" at position {position}' for position, layer in unknown)

            if partial:
                if not (config or ctx.draft_settings):
                    return changed_plugins
                # Layered after the validation above, which judged the posted keys only. From here ``config`` is
                # context for decisions; every write goes through ``ctx.posted_keys``.
                ctx.posted_keys = frozenset(config)
                stored_rows = {
                    (f"{row.setting_id}_{row.suffix}" if row.suffix else row.setting_id): row.value
                    for row in session.execute(select(Global_values.setting_id, Global_values.suffix, Global_values.value).filter_by(is_draft=False))
                    if row.value is not None
                }
                config.update({key: value for key, value in stored_rows.items() if key not in ctx.posted_keys})

            # ``K`` and a declared ``K_0`` name one row (Configurator also expands the base form): ``_0`` writes it.
            if shadowed := {key[:-2] for key in config if key.endswith("_0") and key[:-2] in config and (method == "autoconf" or key in ctx.explicit_keys)}:
                multiple = set(session.scalars(select(Settings.id).where(Settings.multiple.isnot(None))))
                for key in shadowed:
                    if not any(key == setting_id or key.endswith(f"_{setting_id}") for setting_id in multiple):
                        continue
                    replaced = (config.pop(key, None), config[f"{key}_0"])
                    if key in multiple and ctx.explicit_only:
                        # A service's undeclared copy of a global value goes with it: left alone it matches no global and is stored.
                        for copy in (f"{service}_{key}" for service in str(config.get("SERVER_NAME", "")).split()):
                            if copy not in ctx.explicit_keys and config.get(copy) in replaced:
                                del config[copy]

            # As early as the save's own validation allows, and BEFORE every validator that reads
            # the database keyed by service id: a rename is applied as an UPDATE of
            # `bw_services.id`, so everything after it sees a service that has always had the new
            # name (see `_sc_apply_service_rename` for the heuristic and its limits). Placing it
            # after `server_type_attachment_conflict` or the location-namespace checks below would
            # let a rename walk straight past them -- both are keyed by
            # `bw_resource_attachments.service_id`, which still held the OLD id, so a PATCH that
            # renames AND flips SERVER_TYPE to stream, or that claims a path an attached redirect
            # already serves, validated clean and then had the attachment carried onto it.
            # Nothing is committed until the end of the block, so every `return` below -- a
            # validator's error string, a data-loss guard's refusal -- rolls this back with the
            # rest of the save. The compatibility fallback for missing resource tables uses a
            # savepoint so the rename and the location lock survive until the outer transaction ends.
            #
            # The Services rows this save may write are locked here, once, in id order, before the first
            # write of any kind (the rename below is the first): attach, the workflow save and the service
            # delete all take a service and then the rows hanging off it, so a save that wrote a flag row
            # or an attachment first and the service last inverted them. Everything it may write: the
            # services whose values change, and the ones that dropped out of SERVER_NAME (rename, draft
            # or hard delete) and the ones the settings pass and the draft reconciliation will write, found by running
            # those passes on the stored state first (``_sc_predict_service_writes``). The top-ups below only fire
            # if that prediction missed a row; they are a safety net, not part of the order.
            if not skip_service_management:
                named = set(str(config.get("SERVER_NAME", "")).split())
                removable = {
                    service.id for service in stored_services if service.id not in named and not _is_reserved(service) and _may_remove(method, service.method)
                }
                touched_services |= removable
                # The rest is only known by running the passes that write the rows: read, before the first write.
                touched_services |= self._sc_predict_service_writes(session, ctx, stored_services, removable)
            self._sc_lock_services(session, ctx, touched_services)
            ctx.services_lock_closed = True

            if self._sc_apply_service_rename(session, ctx, skip_service_management):
                changed_services = True

            if error := server_type_attachment_conflict(session, config):
                return error

            if any(isinstance(value, str) and "@" in value and (kind_for_key(key) or is_rule_key(key)) for key, value in config.items()):
                try:
                    with savepoint_scope(session):
                        group_index = self._get_resource_group_index(session)
                except (ProgrammingError, OperationalError) as exc:
                    # A refused lock goes to the refusal boundary (and the 1020 retry), not out as raw driver text.
                    if lock_refused(exc) or transaction_lost(exc):
                        raise
                    if not missing_table(exc):
                        return str(exc)
                    self.logger.warning(f"Could not load resource groups while validating config: {exc}")
                    group_index = {}

                if error := validate_resource_group_refs(config, group_index):
                    self.logger.warning(error)
                    return error

            # reverseproxy, grpc, redirect and php all render a `location` into the same server,
            # and NGINX refuses two locations with the same URI. An incoming inline rule of any of
            # them must therefore not land on a path an attached resource already serves — the
            # mirror of the check the redirects and upstreams mixins run on the resource side —
            # and must not land on a path the SAME config claims a second time either, which is
            # the case no check saw: two families defaulting to `/`, or two suffixes of one
            # family, went in clean and came out of the templates as `duplicate location "/"`,
            # an [emerg] that refuses the whole reload.
            #
            # The self-collision half is dict-local: it catches a collision only when ONE save
            # carries both claims — the scheduler's env, one service's Docker labels or Ingress
            # annotations (Autoconf funnels those through here too), and the full-snapshot saves
            # `routers/services.py` and `routers/global_settings.py` send. It does NOT catch two
            # claims arriving in two different saves: `autoconf/Config.py` seeds its dict with
            # SERVER_NAME/MULTISITE and the annotations alone, so the k8s shape documented in
            # `tests/core/cors.yml` and `tests/core/mtls.yml` — an unsuffixed REVERSE_PROXY_HOST
            # from the scheduler env colliding with the ingress path the controller saves later —
            # is invisible to it. Catching that needs the stored config, not this dict.
            if any(isinstance(key, str) and any(trigger in key for trigger in LOCATION_TRIGGERS) for key in config):
                multisite = str(config.get("MULTISITE", "no")) == "yes"
                for server in config_servers(config):
                    prefixes = scan_prefixes(server, multisite)
                    if error := inline_family_conflict(config, server, prefixes):
                        self.logger.warning(error)
                        return error

            drafted_service_ids = self._sc_compute_drafted_service_ids(session, ctx, skip_service_management, disable_cleanup)

            # A scheduler that starts before the files of a plugin it keeps in the database are restored (a stateless pod) saves a
            # config without that plugin's keys: the Configurator drops its variables as unknown and default-fills nothing for it.
            # That is not the operator removing them, so the values the scheduler stored for those settings stay. Once the files
            # are back the keys are known again and a removed variable is pruned as usual.
            if method == "scheduler":
                ctx.unrestored_setting_ids = {
                    row.id for row in session.execute(select(Settings.id).join(Plugins, Settings.plugin_id == Plugins.id).filter(Plugins.method != "manual"))
                } - set(config)

            if partial:
                # A partial save names what it changes: absence from the payload is never a removal.
                refused, global_settings_to_delete, ret_changed_services = False, [], False
            else:
                refused, global_settings_to_delete, ret_changed_services = self._sc_cleanup_global_settings(session, ctx, changed_plugins)
            if ret_changed_services:
                changed_services = True
            if refused:
                # Scheduler 100%-wipe data-loss guard tripped. A sentence, never a set: every caller reads a set as success.
                return refused

            (
                refused,
                service_settings_to_delete,
                ret_changed_services,
                ret_service_template_change,
            ) = self._sc_cleanup_service_settings(
                session,
                ctx,
                skip_service_management,
                drafted_service_ids,
                changed_plugins,
            )
            if ret_changed_services:
                changed_services = True
            if ret_service_template_change:
                service_template_change = True
            if refused:
                # ui/api whole-service-wipe data-loss guard tripped.
                return refused

            if config:
                config.pop("DATABASE_URI", None)

                ctx.template = config.get("USE_TEMPLATE", "")

                if not skip_service_management:
                    (
                        refused,
                        services,
                        db_ids,
                        drafts,
                        ret_changed_services,
                        ret_service_template_change,
                    ) = self._sc_reconcile_services(session, ctx, disable_cleanup, to_put, to_update)
                    if ret_changed_services:
                        changed_services = True
                    if ret_service_template_change:
                        service_template_change = True
                    if refused:
                        # Empty-SERVER_NAME data-loss guards tripped. The autoconf one stays a set (``True``): the controller
                        # retries a refused save for as long as the foreign service exists.
                        return refused if isinstance(refused, str) else changed_plugins
                    ctx.drafts = drafts

                if not skip_service_management and config.get("MULTISITE", "no") == "yes":
                    self.logger.debug("Checking if the multisite settings have changed")

                    service_configs, global_config = self._sc_split_multisite_config(ctx, services, db_ids)

                    self._sc_collect_multisite_data(session, ctx)
                    ctx.removed_rows = {(row.service_id, row.setting_id, row.suffix or 0) for row in service_settings_to_delete}
                    # Global settings stay in THIS thread: `session` is the `scoped_session` registry, so touching it from a
                    # pool thread hands that thread a *different* Session: it opened a transaction on `bw_global_values` that
                    # nothing ever closed -- `_db_session`'s `finally` only removes the calling thread's -- and the pool thread
                    # was left `idle in transaction` holding the lock until the connection was recycled, blocking every later DDL
                    # on that table (the unit matrix deadlocked on `DROP TABLE bw_global_values`, and a long-lived scheduler/API
                    # process holds the same lock in production). Sessions are not thread-safe anyway. They go FIRST: what a
                    # service inherits depends on what this save leaves in them.
                    results = [self._sc_process_global_settings(session, ctx, global_config)]
                    self._sc_resolve_globals(session, ctx, results[0], global_settings_to_delete)

                    # Use ThreadPoolExecutor to process services in parallel. Only the per-service
                    # pass goes in there: it takes its inputs from `ctx`, which
                    # `_sc_collect_multisite_data` filled above, and touches no database at all.
                    # It is not side-effect free -- it writes the shared `db_ids` dict from the pool
                    # threads (see `_sc_process_service`) -- but that is a plain dict, not a session.
                    with ThreadPoolExecutor() as executor:
                        futures = {
                            executor.submit(
                                self._sc_process_service,
                                ctx,
                                service_name,
                                service_config,
                                db_ids,
                            ): service_name
                            for service_name, service_config in service_configs.items()
                        }

                        # Collect results from threads
                        for future in as_completed(futures):
                            try:
                                results.append(future.result())
                            except Exception as e:
                                # Committing the other services would answer success for a save that lost this one.
                                error = f"An error occurred while saving the settings of service {futures[future]}, nothing was written: {e}"
                                self.logger.error(error)
                                return error

                    for (
                        ret_to_put,
                        ret_to_update,
                        ret_to_delete,
                        ret_changed_plugins,
                        ret_changed_services,
                        ret_service_template_change,
                    ) in results:
                        to_put.extend(ret_to_put)
                        to_update.extend(ret_to_update)
                        to_delete.extend(ret_to_delete)
                        changed_plugins.update(ret_changed_plugins)
                        if not changed_services:
                            changed_services = ret_changed_services
                        if not service_template_change:
                            service_template_change = ret_service_template_change

                else:
                    ret_changed_services, ret_service_template_change = self._sc_apply_non_multisite_config(
                        session,
                        ctx,
                        skip_service_management,
                        to_put,
                        to_update,
                        to_delete,
                        changed_plugins,
                    )
                    if ret_changed_services:
                        changed_services = True
                    if ret_service_template_change:
                        service_template_change = True

            self._sc_delete_absent_drafts(session, ctx, to_delete, changed_plugins)

            # A no-op unless the state moved since `_sc_predict_service_writes` ran (a plugin template default, a row another
            # writer committed): the updates below write `Services.last_update` after the flag rows, so a service the first lock
            # did not cover would be locked now, out of id order. `_sc_lock_services` rolls back instead and the save runs again.
            self._sc_lock_services(session, ctx, {item["filter"]["id"] for item in to_update if item["model"] is Services} & stored_service_ids)

            # The flag row the rename, draft and delete steps raise: written here, after every Services row is held.
            if ctx.custom_configs_changed:
                session.execute(
                    update(Metadata)
                    .filter_by(id=1)
                    .values({Metadata.custom_configs_changed: True, Metadata.last_custom_configs_change: datetime.now().astimezone()})
                )

            if changed_services:
                changed_plugins = set(plugin.id for plugin in session.execute(select(Plugins.id)).all())

            if changed:
                # Only a missing table or column (an older schema) is tolerated, inside a savepoint; any other error, a refused
                # lock included, goes out: swallowed, PostgreSQL leaves the transaction aborted for the statements that follow.
                with tolerate_old_schema(session):
                    metadata = session.get(Metadata, 1)
                    if metadata is not None:
                        if not metadata.first_config_saved:
                            metadata.first_config_saved = True
                        if service_template_change:
                            metadata.custom_configs_changed = True
                            metadata.last_custom_configs_change = datetime.now().astimezone()

                    if changed_plugins:
                        # `last_config_change` must move with the flag. `get_metadata` exports
                        # this as `{plugin_id: last_config_change}` and the scheduler compares
                        # that map against the previous poll to decide whether a change is new
                        # -- so a flag raised without a fresh timestamp is indistinguishable
                        # from the one before it, and whoever acknowledges the change cannot
                        # tell "the change I applied" from "one that landed while I worked".
                        session.execute(
                            update(Plugins)
                            .filter(Plugins.id.in_(changed_plugins))
                            .values({Plugins.config_changed: True, Plugins.last_config_change: datetime.now().astimezone()})
                            .execution_options(synchronize_session=False)
                        )

            try:
                # Apply collected deletions
                for delete_item in to_delete:
                    session.execute(delete(delete_item["model"]).filter_by(**delete_item["filter"]).execution_options(synchronize_session=False))

                # Apply collected updates
                for update_item in to_update:
                    session.execute(
                        update(update_item["model"])
                        .filter_by(**update_item["filter"])
                        .values(update_item["values"])
                        .execution_options(synchronize_session=False)
                    )

                # Add new objects
                session.add_all(to_put)

                # Delete old global settings
                for global_setting in global_settings_to_delete:
                    session.delete(global_setting)

                # Delete old service settings
                for service_setting in service_settings_to_delete:
                    session.delete(service_setting)

                # A save can expose an inherited claim by removing an override it never sent.
                location_candidates = {
                    (row.setting_id, row.suffix)
                    for row in chain(to_put, global_settings_to_delete, service_settings_to_delete)
                    if isinstance(row, (Global_values, Services_settings))
                }
                location_candidates.update(
                    (item["filter"]["setting_id"], item["filter"]["suffix"])
                    for item in chain(to_update, to_delete)
                    if item["model"] in (Global_values, Services_settings)
                )
                if changed_services or location_settings_changed(session, location_candidates):
                    session.flush()
                    if error := saved_location_conflict(self, session):
                        session.rollback()
                        self.logger.warning(error)
                        return error

                session.commit()
            except IntegrityError as e:
                session.rollback()
                if not retry_on_conflict:
                    return str(e)
                conflict = str(e)
            except BaseException as e:
                if lock_refused(e):
                    raise
                session.rollback()
                return str(e)

        if conflict is not None:
            # Another writer inserted rows we had read as missing, between our read and our flush --
            # the scheduler's first-run save against autoconf applying its initial configuration on
            # a fresh database is the common one. Dropping the batch loses every setting the other
            # writer does not send: they stay at their defaults, and the per-service rows a later
            # save materialises from them then shadow the globals. Recompute against the committed
            # state instead. Outside the session block: retrying inside it would nest one scoped
            # session in another.
            self.logger.debug(f"Concurrent write while saving the config ({conflict}), recomputing and retrying once ...")
            return self.save_config(
                retry_config,
                method,
                changed,
                file_names,
                skip_service_management=skip_service_management,
                disable_cleanup=disable_cleanup,
                explicit_keys=explicit_keys,
                draft_settings=draft_settings,
                retry_on_conflict=False,
                refuse_unknown_templates=refuse_unknown_templates,
                partial=partial,
                config_token=config_token,
            )

        # Second seeding trigger for the reserved `default-server` row. The API lifespan is the
        # first, and it decides on the MULTISITE value the database holds AT THAT MOMENT -- which on
        # a fresh install is "never written" and on a long-lived single-site install is "no".
        # Neither is final: THIS is the call that writes MULTISITE at all, and an operator can flip
        # it to `yes` years later, from the global settings page, with nothing restarting the API
        # afterwards. Without this the row (and the whole Default server page) would appear only at
        # the next API boot. `seed_default_server_service` owns the multisite decision and returns on
        # a primary-key hit, so this is one SELECT per save and a no-op everywhere else.
        #
        # Outside the session block, like the retry above and for the same reason: it opens a scoped
        # session of its own.
        #
        # `skip_service_management` is deliberately NOT honoured here. It means "do not reconcile the
        # roster from SERVER_NAME"; the global-settings save that flips MULTISITE is exactly that
        # kind of save, and it is the one this exists for.
        error = self.seed_default_server_service()
        if error:
            self.logger.warning(f"Unable to seed the reserved default-server service: {error}")

        return changed_plugins

    @staticmethod
    def _sc_lock_services(session, ctx: _SaveConfigContext, service_ids) -> None:
        """Lock the stored services of ``service_ids`` this save does not hold yet: one statement, id order, none when nothing is new.

        Only the call that closes the set before the first write may lock: a row the save needs afterwards raises
        ``_UncoveredServiceLock`` (the transaction is rolled back first) and the save runs again from its dry run.
        """
        if new := set(service_ids) - ctx.locked_services:
            if ctx.services_lock_closed:
                session.rollback()
                raise _UncoveredServiceLock(new)
            lock_services(session, new)
            ctx.locked_services |= new

    def _sc_predict_service_writes(self, session, ctx: _SaveConfigContext, stored_services, removable: Set[str]) -> Set[str]:
        """Stored services whose row a save will write besides the ones it removes: the full set, before the first write.

        A save writes ``Services`` rows in two places the validation cannot see: the draft reconciliation (a draft that stops
        being one, a service that becomes one) and the settings pass (``Services.last_update`` of every service that gains or
        changes a setting row, which depends on defaults, templates and rows the service never had). Both only read the stored
        state and the incoming config, so this runs them on a scratch context before anything is written, and
        the caller locks the result together with everything else in one statement. The rename is the one write that moves
        state (a service called ``new`` appears); it only touches rows already in ``removable``, and a service that has no
        stored row yet is not in the result.
        """
        services = ctx.config.get("SERVER_NAME", [])
        if isinstance(services, str):
            services = services.strip().split()
        services = [service for service in services if service]
        config = ctx.config.copy()
        config.pop("DATABASE_URI", None)
        if not config:
            return set()

        stored_ids = {service.id for service in stored_services}
        db_ids: Dict[str, dict] = {service.id: {"method": service.method, "is_draft": service.is_draft} for service in stored_services}
        drafts = {service for service in services if config.pop(f"{service}_IS_DRAFT", "no") == "yes"}
        if any(is_reserved_default_server({"id": service.id, "method": service.method}) for service in stored_services):
            drafts.discard(DEFAULT_SERVER_ID)
        db_drafts = {service.id for service in stored_services if service.is_draft}

        def editable(method: str) -> bool:
            return method == ctx.method or (method in EDITABLE_METHODS and ctx.method in EDITABLE_METHODS)

        # Same two rules as `_sc_reconcile_services`: drafts that stop being drafts, services that become drafts.
        predicted = {
            service.id
            for service in stored_services
            if service.is_draft and editable(service.method) and service.id not in drafts and service.id not in removable
        }
        for draft in drafts:
            if draft not in db_drafts:
                if draft not in db_ids:
                    db_ids[draft] = {"method": ctx.method, "is_draft": True}
                elif editable(db_ids[draft]["method"]):
                    predicted.add(draft)

        if config.get("MULTISITE", "no") == "yes":
            scratch = replace(ctx, config=config, drafts=drafts, template=config.get("USE_TEMPLATE", ""), fleet_port_lists=None)
            self._sc_collect_multisite_data(session, scratch)
            service_configs, global_config = self._sc_split_multisite_config(scratch, services, db_ids)
            _, cleaned_up, _ = self._sc_cleanup_global_settings(session, scratch, set())
            self._sc_resolve_globals(session, scratch, self._sc_process_global_settings(session, scratch, global_config), cleaned_up)
            for service_name, service_config in service_configs.items():
                _, to_update, *_ = self._sc_process_service(scratch, service_name, service_config, db_ids)
                predicted.update(item["filter"]["id"] for item in to_update if item["model"] is Services)
        return predicted & stored_ids

    def _sc_apply_service_rename(self, session, ctx: _SaveConfigContext, skip_service_management: bool) -> Optional[Tuple[str, str]]:
        """save_config phase: a one-in / one-out SERVER_NAME change is a RENAME, not a delete
        plus a create. Returns ``(old, new)`` when one was applied, else ``None``.

        A save carries a *set* of names, so a rename is indistinguishable from "delete a,
        create b" at the payload level: the old id simply drops out of SERVER_NAME. Taken
        literally that sends the old id down the removal path below, which hard-deletes the row
        and every child hanging off it -- ``bw_custom_configs`` above all. The
        ``onupdate="cascade"`` written on all four FKs to ``bw_services.id``
        (``model.py:214,258,439,769``) had therefore never fired once, because nothing ever
        UPDATEd that key. Only the UI hid the loss, behind a private re-key of its own
        (the ``renamed_service`` per-config re-save in ``ui/app/routes/services.py``'s
        ``update_service``, deleted once this fix made it dead weight); the API and autoconf lost
        the configs.

        HEURISTIC, AND ITS LIMIT: under method ``ui``, ``api`` or ``scheduler`` only, exactly ONE
        dropped id and exactly ONE added id, with the dropped row owned by this method
        (``_may_remove``, the same rule the removal list applies), is the only unambiguous signal. Two dropped and two added cannot be paired,
        so two renames in one save still delete+insert and still lose the configs; a drop with
        no add, or an add with no drop, is untouched. The accepted false positive is the
        mirror image: a genuine "delete a, create b" sent as ONE save now carries a's settings
        and custom configs onto b instead of starting b empty. The two curated front doors
        (`PATCH /services/{s}` and the UI service editor) send a full snapshot and change one
        name at a time, the operator sees a warning-free INFO line naming both ids, and the
        alternative is proven data loss on every API rename.

        Two exposures this accepts rather than solves, both on the false-positive side:
        `PUT /global_settings/config` (`api/app/routers/global_settings.py:200`) hands a
        CALLER-SUPPLIED `method` and a caller-supplied whole config straight to `save_config`, so
        the pairing is reachable from a raw config push that was never a rename; and `scheduler`
        is in the set although a templated `variables.env` is machine-rebuilt in the same way
        autoconf's state is. In both cases the carried-over `bw_resource_attachments` -- the
        certificate, the upstream pools, the attached redirects -- is the part that matters, and
        nothing re-derives it the way `save_custom_configs` re-derives the configs. Accepted for
        1.7 because the alternative is the proven loss; the surrogate service id (1.8) removes the
        pairing and with it both exposures.

        Runs before the settings cleanup and before the removal path so the rest of the save
        sees a database in which the service has simply always been called ``new``: nothing
        downstream needs to know a rename happened, and every data-loss guard keeps its
        meaning (the ui/api whole-wipe guard now even covers the renamed service). The DML is
        rolled back with the rest of the save if one of those guards refuses it -- the session
        is only committed at the very end.
        """
        # `autoconf` is deliberately OUT. It rebuilds the whole SERVER_NAME set from cluster state
        # on every reconcile (`src/autoconf/Config.py`), so one-dropped-one-added is ordinary churn
        # -- two unrelated ingress edits landing in the same pass, a blue/green swap, a Helm release
        # rename -- and carries no rename intent at all. Reading it as a rename would move the old
        # service's `bw_resource_attachments` (its certificate, its upstream pools, its redirects)
        # onto an unrelated new service, and would silently defeat `AUTOCONF_DISABLE_CLEANUP`, whose
        # entire contract is "never remove a service that dropped out, draft it". Autoconf therefore
        # keeps its existing draft-or-delete behaviour byte for byte. The cost -- a ui/api-made
        # custom config on an autoconf-managed service still dies when the ingress is renamed -- is
        # the price of not having a surrogate service id, and is noted for 1.8.
        if skip_service_management or ctx.method not in ("ui", "api", "scheduler"):
            return None

        services = ctx.config.get("SERVER_NAME", [])
        if isinstance(services, str):
            services = services.strip().split()
        services = [service for service in services if service]
        if not services:
            return None

        db_services = session.execute(select(Services.id, Services.method)).all()
        if not db_services:
            return None

        db_ids = {service.id for service in db_services}
        dropped = [
            service.id for service in db_services if not _is_reserved(service) and _may_remove(ctx.method, service.method) and service.id not in services
        ]
        # The reserved default server is never *created* by a save either -- seed_default_server_service
        # owns that row -- so it can never be the new half of a pair.
        added = [service for service in services if service not in db_ids and service != DEFAULT_SERVER_ID]
        if len(dropped) != 1 or len(added) != 1:
            return None

        old, new = dropped[0], added[0]
        current_time = datetime.now().astimezone()
        session.execute(
            update(Services).filter_by(id=old).values({Services.id: new, Services.last_update: current_time}).execution_options(synchronize_session=False)
        )
        # SQLite runs with the foreign_keys pragma OFF (that is why `delete_service_rows`
        # deletes the children by hand), so ON UPDATE CASCADE only fires on PostgreSQL and
        # MariaDB. Re-key the four children explicitly, AFTER the parent so the new id already
        # exists on the engines that do enforce the FK; there the cascade has already moved the
        # rows and these statements match nothing.
        for model in (Services_settings, Custom_configs, Jobs_cache, ResourceAttachments):
            session.execute(update(model).filter_by(service_id=old).values({model.service_id: new}).execution_options(synchronize_session=False))
        ctx.custom_configs_changed = True
        self.logger.info(f"Service {old} renamed to {new}; its settings, custom configs, job caches and attached resources follow the new name")
        return old, new

    def _sc_compute_drafted_service_ids(
        self,
        session,
        ctx: _SaveConfigContext,
        skip_service_management: bool,
        disable_cleanup: bool,
    ) -> Set[str]:
        """save_config phase: drafted-service-id precomputation (no session writes)."""
        # When the autoconf disable_cleanup flag is on, precompute the set of existing
        # autoconf services missing from the incoming SERVER_NAME so the services_settings
        # cleanup pass below leaves their rows in place (the service itself will be flipped
        # to is_draft=True further down instead of being deleted).
        # method-decision: deliberate: AUTOCONF_DISABLE_CLEANUP is an autoconf-only flag; no other method drafts on teardown.
        drafted_service_ids: Set[str] = set()
        if disable_cleanup and ctx.method == "autoconf" and not skip_service_management:
            server_name_value = ctx.config.get("SERVER_NAME", "")
            if isinstance(server_name_value, str):
                incoming_service_ids = {s for s in server_name_value.strip().split() if s}
            elif isinstance(server_name_value, list):
                incoming_service_ids = {s for s in server_name_value if s}
            else:
                incoming_service_ids = set()
            # method-decision: deliberate: the rows being spared are autoconf's own, by definition of the flag above.
            existing_autoconf_services = session.execute(select(Services.id).filter_by(method="autoconf")).all()
            drafted_service_ids = {row.id for row in existing_autoconf_services if row.id not in incoming_service_ids}
        return drafted_service_ids

    def _sc_cleanup_global_settings(self, session, ctx: _SaveConfigContext, changed_plugins: Set[str]) -> Tuple[str, List[Any], bool]:
        """save_config phase: global settings cleanup collection.

        Returns ``(refused, global_settings_to_delete, changed_services)``.
        ``refused`` is the refusal sentence when the scheduler 100%-wipe data-loss guard trips (else ``""``);
        save_config must then return it. Mutates ``changed_plugins`` in place.
        """
        changed_services = False

        self.logger.debug(f"Cleaning up {ctx.method} old global settings")
        # Collect global settings to delete
        global_settings_to_delete = []
        global_method_total = 0
        # Same rule as the service-settings cleanup below: the editable methods own one another's
        # rows, so cleanup uses the same set the write path does, and every other caller keeps the
        # exact match. The wizard writes global settings too (setup.py:289 hands base_config to
        # new_service(override_method="wizard")), so without this a global setting the wizard wrote
        # could be overwritten from the UI but never cleared -- the save reported success and the
        # old value stayed.
        # The scheduler wipe guard below is unaffected: it only fires for ctx.method == "scheduler",
        # which is not in EDITABLE_METHODS, so global_method_total is still an exact-match count there.
        cleanup_methods = EDITABLE_METHODS if ctx.method in EDITABLE_METHODS else {ctx.method}
        for db_global_config in session.scalars(select(Global_values).filter(Global_values.method.in_(cleanup_methods))).all():
            key = db_global_config.setting_id
            if db_global_config.suffix:
                key = f"{key}_{db_global_config.suffix}"

            # A drafted row is never in an effective-config payload, so absence cannot mean
            # deletion for it; a key the draft map addresses is handled by the settings pass.
            # Neither counts toward the wipe guard below.
            if db_global_config.is_draft or key in ctx.draft_settings:
                continue
            # The plugin's files are not restored yet: its value is not the operator's removal (see ``unrestored_setting_ids``).
            if db_global_config.setting_id in ctx.unrestored_setting_ids:
                continue
            global_method_total += 1

            try:
                # Check if the setting should be deleted based on key presence
                should_delete = key not in ctx.config and (db_global_config.suffix or f"{key}_0" not in ctx.config)

                if should_delete:
                    global_settings_to_delete.append(db_global_config)
                    # Get plugin ID with safer query and null checking
                    if plugin_id := self._sc_plugin_id(session, ctx, db_global_config.setting_id):
                        changed_plugins.add(plugin_id)

                    # Handle special SERVER_NAME case
                    if key == "SERVER_NAME":
                        changed_services = True
            except Exception as e:
                self.logger.warning(f"Error processing global config {db_global_config.setting_id}: {e}")
                continue

        # Data-loss guard (mirror of the SERVER_NAME guard below): refuse the cleanup pass
        # when it would wipe every single existing global value for this method. A 100% wipe
        # is almost always a transient state issue — an empty or partially-loaded variables.env
        # at scheduler startup, a race with the plugin download jobs, or a caller that forgot
        # to include the current config in its payload — rather than a legitimate intent to
        # purge everything. Callers that really want to clear all scheduler-method globals
        # can do so explicitly by deleting individual rows or using the admin API.
        # method-decision: deliberate. Scheduler-only, and not an EDITABLE_METHODS question at all: it exists for the
        # variables.env / environment race at scheduler startup, where a transient empty environment
        # would otherwise delete every config-as-code row. No other method has that failure mode.
        if ctx.method == "scheduler" and global_method_total > 0 and len(global_settings_to_delete) == global_method_total:
            self.logger.warning(
                f"Refusing to delete all {global_method_total} scheduler-method global setting(s) via "
                f"save_config — the incoming config would wipe every existing row for method {ctx.method!r}. "
                f"This almost always indicates a transient variables.env or environment race at scheduler "
                f"startup. Aborting save_config to prevent data loss."
            )
            return (
                f"{SAVE_REFUSAL_PREFIX}it would delete all {global_method_total} global settings declared by the scheduler",
                global_settings_to_delete,
                changed_services,
            )

        return "", global_settings_to_delete, changed_services

    def _sc_cleanup_service_settings(
        self,
        session,
        ctx: _SaveConfigContext,
        skip_service_management: bool,
        drafted_service_ids: Set[str],
        changed_plugins: Set[str],
    ) -> Tuple[str, List[Any], bool, bool]:
        """save_config phase: per-service settings cleanup collection.

        Returns ``(refused, service_settings_to_delete, changed_services, service_template_change)``.
        ``refused`` is the refusal sentence when the ui/api whole-service-wipe data-loss guard trips (else ``""``);
        save_config must then return it. Mutates ``changed_plugins`` in place.
        """
        changed_services = False
        service_template_change = False

        self.logger.debug(f"Cleaning up {ctx.method} old services settings")
        # Collect service settings to delete (skip entirely when skip_service_management to avoid deleting service settings)
        service_settings_to_delete = []
        # Track per-service totals so we can detect would-wipe-the-whole-service deletions below.
        service_method_total: Dict[str, int] = defaultdict(int)
        service_method_to_delete: Dict[str, int] = defaultdict(int)
        # Which rows this save may CLEAN UP. The editable methods own one another's rows -- that is
        # what _is_method_compatible has always said, and 33f42592d added "wizard" to the set -- so
        # cleanup has to use the same set the write path does. Matching only ctx.method meant a save
        # could WRITE a sibling method's row but never CLEAR one: unchecking a setting on a
        # wizard-created service reported success and silently kept the old value, and because a UI
        # write does not migrate the row's method it never healed on a later edit either.
        # scheduler and autoconf are deliberately NOT in EDITABLE_METHODS: config-as-code rows stay
        # owned by the method that declared them, so an exact match is kept for every other caller.
        cleanup_methods = EDITABLE_METHODS if ctx.method in EDITABLE_METHODS else {ctx.method}
        for db_service_config in (
            [] if skip_service_management else session.scalars(select(Services_settings).filter(Services_settings.method.in_(cleanup_methods))).all()
        ):
            # Preserve settings of services about to be drafted by the autoconf disable_cleanup path
            # so they can be re-published when the orchestration object returns.
            if db_service_config.service_id in drafted_service_ids:
                continue
            key = f"{db_service_config.service_id}_{db_service_config.setting_id}"
            if db_service_config.suffix:
                key = f"{key}_{db_service_config.suffix}"

            # Same guard as the global cleanup: a composition save never deletes a setting draft.
            if db_service_config.is_draft or key in ctx.draft_settings:
                continue
            if db_service_config.setting_id in ctx.unrestored_setting_ids:
                continue
            service_method_total[db_service_config.service_id] += 1

            try:
                # Check if the setting should be deleted based on key presence
                should_delete = key not in ctx.config and (db_service_config.suffix or f"{key}_0" not in ctx.config)

                if should_delete:
                    service_settings_to_delete.append(db_service_config)
                    service_method_to_delete[db_service_config.service_id] += 1
                    # Get plugin ID with safer query and null checking
                    if plugin_id := self._sc_plugin_id(session, ctx, db_service_config.setting_id):
                        changed_plugins.add(plugin_id)

                    # Handle special SERVER_NAME case
                    if key in (
                        "SERVER_NAME",
                        f"{db_service_config.service_id}_SERVER_NAME",
                    ):
                        changed_services = True
                    elif key in (
                        "USE_TEMPLATE",
                        f"{db_service_config.service_id}_USE_TEMPLATE",
                    ):
                        service_template_change = True
            except Exception as e:
                self.logger.warning(f"Error processing service config {db_service_config.setting_id}: {e}")
                continue

        # Data-loss guard (mirror of the scheduler global guard above): refuse the cleanup
        # when a ui/api save_config would wipe every method-owned row of an existing service
        # while the service itself is still listed in SERVER_NAME. A 100% wipe with the
        # service still alive almost always means the caller submitted an incomplete config
        # (Advanced-mode form post missing keys, JS form rebuild race, plugin tab that failed
        # to render). Genuine service deletion drops the id from SERVER_NAME and flows
        # through the removal path further down, so this guard never blocks legitimate deletes.
        # method-decision: deliberate. ("ui", "api") and not EDITABLE_METHODS, while the cleanup select above uses
        # the wider set: this guard is pinned to that loop, which only ever yields rows the caller
        # may clean up, so the only thing "wizard" would add here is guarding the setup wizard's own
        # single, server-built save. No user action is silently discarded either way, and the wizard
        # save path is exactly where this port has already regressed once today. Asymmetric on
        # purpose -- do not "complete" it without a ruling. (manager, 12:18 CEST)
        if ctx.method in ("ui", "api") and service_method_to_delete and not skip_service_management:
            incoming_server_name = ctx.config.get("SERVER_NAME", "")
            if isinstance(incoming_server_name, str):
                incoming_service_ids = {s for s in incoming_server_name.strip().split() if s}
            elif isinstance(incoming_server_name, list):
                incoming_service_ids = {s for s in incoming_server_name if s}
            else:
                incoming_service_ids = set()

            refused_service_ids = sorted(
                sid
                for sid, total in service_method_total.items()
                if total > 0 and service_method_to_delete.get(sid, 0) == total and sid in incoming_service_ids
            )
            if refused_service_ids:
                self.logger.warning(
                    f"Refusing save_config: incoming method={ctx.method!r} payload would wipe every "
                    f"{ctx.method}-method setting row for service(s) {refused_service_ids} while the "
                    f"service(s) are still present in SERVER_NAME. This indicates the caller "
                    f"submitted an incomplete config (e.g. an Advanced-mode form post missing keys). "
                    f"Aborting save_config to prevent data loss."
                )
                return (
                    f"{SAVE_REFUSAL_PREFIX}it would delete every {ctx.method} setting of the service(s) {', '.join(refused_service_ids)}, still in SERVER_NAME",
                    service_settings_to_delete,
                    changed_services,
                    service_template_change,
                )

        return (
            "",
            service_settings_to_delete,
            changed_services,
            service_template_change,
        )

    def _sc_reconcile_services(
        self,
        session,
        ctx: _SaveConfigContext,
        disable_cleanup: bool,
        to_put: List[Any],
        to_update: List[Any],
    ) -> Tuple[bool, List[str], Dict[str, dict], Set[str], bool, bool]:
        """save_config phase: SERVER_NAME service reconciliation (add/draftify/delete).

        Returns ``(refused, services, db_ids, drafts, changed_services, service_template_change)``.
        ``refused`` is set when one of the empty-SERVER_NAME data-loss guards trips: the refusal sentence, which
        save_config returns, or ``True`` for the autoconf guard, where it returns ``changed_plugins``. Appends to ``to_put``/``to_update`` in place, like the original.
        """
        changed_services = False
        service_template_change = False

        self.logger.debug("Checking if the services have changed")
        db_services = session.execute(select(Services.id, Services.method, Services.is_draft)).all()
        db_ids: Dict[str, dict] = {service.id: {"method": service.method, "is_draft": service.is_draft} for service in db_services}
        missing_ids = []
        services = ctx.config.get("SERVER_NAME", [])

        if isinstance(services, str):
            services = services.strip().split()

        services = [service for service in services if service]  # Clean up empty strings

        # method-decision: deliberate: same flag, same reason.
        # Only meaningful for the autoconf method.
        disable_cleanup = disable_cleanup and ctx.method == "autoconf"

        if db_services:
            # Guard: if an empty services list is received but DB has services for this method,
            # abort the entire save_config to prevent catastrophic data loss.
            # For autoconf: only guard when existing DB services were created by a *different*
            # method (ui/api/manual). If every existing service was itself created by autoconf,
            # an empty SERVER_NAME is a legitimate "all ingresses removed" signal and clearing
            # those services is the correct behaviour. Without this relaxation, tearing down
            # the last Ingress and re-applying a new one gets stuck with stale services in the DB.
            # For other methods: protects against callers that omit SERVER_NAME entirely
            # (e.g. a global-only config update that forgot to set skip_service_management=True).
            # method-decision: deliberate: DELETION ownership, not edit ownership -- this decides whose services an empty
            # SERVER_NAME may remove. "wizard" stays out because the wizard service cannot be deleted
            # at all (api/app/routers/services.py:240, 403). The autoconf branches below are autoconf's
            # ingress-teardown semantics, covered by the same token.
            # `_is_reserved` on all three lists below: the reserved `default-server` row is
            # PERMANENT (conception option (b), PO ruling 3) and it is seeded with method "wizard",
            # which puts it in the way of two different branches.
            #   * `foreign_services` -- anything not autoconf/scheduler. A permanent wizard row makes
            #     it permanently non-empty, so autoconf's legitimate "last ingress removed" teardown
            #     ("SERVER_NAME" empty) would abandon the whole save in EVERY autoconf deployment.
            #   * `method_services` / `missing_ids` -- deletion ownership. The reserved row is never
            #     deletable by a save that omits it, whatever method is saving.
            #
            # All three test the ROW (id AND method), not the id (DS-B4, PO ruling 4 of 2026-09-06).
            # An operator's own service that took the name before 1.7 reserved it is a real service:
            # excluding it here made `DELETE /services/default-server` and the UI bulk delete answer
            # 200 while the row survived, which is the recovery path the ruling exists to open. It
            # also has to count as a foreign service, or autoconf's empty-`SERVER_NAME` teardown
            # would delete somebody's `ui` row on the strength of its name.
            method_services = [s for s in db_services if not _is_reserved(s) and _may_remove(ctx.method, s.method)]
            if not services and method_services and (ctx.method == "autoconf" or "SERVER_NAME" not in ctx.config):
                if ctx.method == "autoconf":
                    foreign_services = [s for s in db_services if not _is_reserved(s) and s.method not in ("autoconf", "scheduler")]
                    if not foreign_services:
                        self.logger.debug(
                            f"Received empty SERVER_NAME for autoconf and all {len(method_services)} existing service(s) are autoconf-owned; "
                            "proceeding with removal"
                        )
                        missing_ids = [service.id for service in method_services]
                    else:
                        self.logger.warning(
                            f"Received empty SERVER_NAME for method 'autoconf' but database has {len(foreign_services)} non-autoconf service(s), "
                            "skipping entire config save to prevent data loss"
                        )
                        return (
                            True,
                            services,
                            db_ids,
                            set(),
                            changed_services,
                            service_template_change,
                        )
                else:
                    self.logger.warning(
                        f"Received empty SERVER_NAME for method '{ctx.method}' but database has {len(method_services)} existing service(s), "
                        "skipping entire config save to prevent data loss"
                    )
                    return (
                        f"{SAVE_REFUSAL_PREFIX}SERVER_NAME is missing and {len(method_services)} services exist",
                        services,
                        db_ids,
                        set(),
                        changed_services,
                        service_template_change,
                    )
            else:
                missing_ids = [
                    service.id
                    for service in db_services
                    # method-decision: deliberate: DELETION ownership again -- the removal path. Same reason as above: widening this
                    # would make the undeletable wizard service deletable through a save that omits it.
                    # The reserved default-server row is excluded outright: it is never deleted by a
                    # save that omits it, whatever method saves. By ROW, not by id -- see the
                    # method_services comment above.
                    if not _is_reserved(service) and _may_remove(ctx.method, service.method) and service.id not in services
                ]

            if missing_ids:
                # Already held (they dropped out of SERVER_NAME, which `save_config` locks on); a no-op unless that changes.
                self._sc_lock_services(session, ctx, missing_ids)
                # When AUTOCONF_DISABLE_CLEANUP is on, convert removed autoconf services to draft
                # instead of hard-deleting them so that settings / custom configs / job caches
                # survive and the service can be republished by bringing the orchestration object
                # back. Services owned by other methods (shouldn't happen when method=autoconf but
                # kept defensively) still follow the legacy cascade-delete path.
                draftable_ids = [sid for sid in missing_ids if db_ids.get(sid, {}).get("method") == "autoconf"] if disable_cleanup else []
                hard_delete_ids = [sid for sid in missing_ids if sid not in draftable_ids]

                if draftable_ids:
                    self.logger.debug(f"Converting {len(draftable_ids)} autoconf services to draft instead of deleting them")
                    session.execute(
                        update(Services)
                        .filter(Services.id.in_(draftable_ids))
                        .values(
                            {
                                Services.is_draft: True,
                                Services.last_update: datetime.now().astimezone(),
                            }
                        )
                        .execution_options(synchronize_session=False)
                    )
                    session.execute(
                        update(Custom_configs)
                        .filter(Custom_configs.service_id.in_(draftable_ids))
                        .values({Custom_configs.is_draft: True})
                        .execution_options(synchronize_session=False)
                    )
                    ctx.custom_configs_changed = True
                    changed_services = True
                    if any(ctx.config.get(f"{sid}_USE_TEMPLATE", "") for sid in draftable_ids):
                        service_template_change = True

                if hard_delete_ids:
                    # Whatever brought these ids here -- a deliberate DELETE /services/{s}, an
                    # autoconf teardown, or a rename `_sc_apply_service_rename` could not pair (two
                    # renames in one save, a concurrent writer adding a second id) -- their custom
                    # configs go with them. Deliberate or not, that is a destructive write worth one
                    # line: it used to be entirely silent, and the un-pairable rename is the case
                    # where the operator did not ask for it at all.
                    doomed_configs = session.scalar(select(func.count()).select_from(Custom_configs).where(Custom_configs.service_id.in_(hard_delete_ids))) or 0
                    if doomed_configs:
                        self.logger.warning(
                            f"Removing {len(hard_delete_ids)} service(s) {sorted(hard_delete_ids)} also destroys "
                            f"{doomed_configs} custom config(s) attached to them"
                        )
                    self.logger.debug(f"Removing {len(hard_delete_ids)} services that are no longer in the list")
                    delete_service_rows(session, hard_delete_ids, locked=True)
                    ctx.custom_configs_changed = True
                    changed_services = True
                    if any(ctx.config.get(f"{sid}_USE_TEMPLATE", "") for sid in hard_delete_ids):
                        service_template_change = True

        self.logger.debug("Checking if the drafts have changed")
        drafts = {service for service in services if ctx.config.pop(f"{service}_IS_DRAFT", "no") == "yes"}
        # The reserved default server is never drafted, whatever the method saving. A draft row drops
        # out of SERVER_NAME, so the block silently falls back to the global-only rendering and every
        # setting on its page stops applying with no error anywhere -- the API calls that "deletion by
        # another name" and refuses it, and the UI convert refuses it too. Discarded from the SET
        # rather than skipped in the loop below, because this set becomes `ctx.drafts` and is read
        # again where a service absent from `db_ids` is created with `is_draft=name in ctx.drafts`.
        # Stated explicitly rather than left to the `wizard` method the row happens to be seeded
        # with, for the reason `can_delete_service` states -- but on the ROW, so an operator's own
        # service that took the name can still be drafted (DS-B4, PO ruling 4): without that,
        # `POST /services/<id>/convert?convert_to=draft` on such a row answered 200 and changed
        # nothing.
        if any(is_reserved_default_server({"id": service.id, "method": service.method}) for service in db_services):
            drafts.discard(DEFAULT_SERVER_ID)
        db_drafts = {service.id for service in db_services if service.is_draft}

        if db_drafts:
            missing_drafts = [
                service.id
                for service in db_services
                if service.is_draft
                and (service.method == ctx.method or (service.method in EDITABLE_METHODS and ctx.method in EDITABLE_METHODS))
                and service.id not in drafts
                and service.id not in missing_ids
            ]

            if missing_drafts:
                self.logger.debug(f"Removing {len(missing_drafts)} drafts that are no longer in the list")
                # Already held through `_sc_predict_service_writes`; a no-op unless that missed one (safety net).
                self._sc_lock_services(session, ctx, missing_drafts)
                # Update services to remove draft status
                session.execute(
                    update(Services).filter(Services.id.in_(missing_drafts)).values({Services.is_draft: False}).execution_options(synchronize_session=False)
                )
                changed_services = True

        for draft in drafts:
            if draft not in db_drafts:
                current_time = datetime.now().astimezone()
                if draft not in db_ids:
                    self.logger.debug(f"Adding draft {draft}")
                    to_put.append(
                        Services(
                            id=draft,
                            method=ctx.method,
                            is_draft=True,
                            creation_date=current_time,
                            last_update=current_time,
                        )
                    )
                    db_ids[draft] = {"method": ctx.method, "is_draft": True}
                elif db_ids[draft]["method"] == ctx.method or (db_ids[draft]["method"] in EDITABLE_METHODS and ctx.method in EDITABLE_METHODS):
                    self.logger.debug(f"Updating draft {draft}")
                    to_update.append(
                        {
                            "model": Services,
                            "filter": {"id": draft},
                            "values": {"is_draft": True, "last_update": current_time},
                        }
                    )
                    changed_services = True

        return (
            False,
            services,
            db_ids,
            drafts,
            changed_services,
            service_template_change,
        )

    def _sc_split_multisite_config(
        self, ctx: _SaveConfigContext, services: List[str], db_ids: Dict[str, dict]
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """save_config phase: split the flat config into per-service configs and a global config."""
        service_configs = defaultdict(dict)
        global_config = {}

        services_set = set(services)
        # Supplement with DB-resident, non-draft services so that
        # multisite-prefixed keys for services created out-of-band
        # (UI/API/autoconf) aren't mis-classified as global settings
        # when the caller's SERVER_NAME payload hasn't yet been rebuilt
        # to include them. Mirrors the DB-supplement done in
        # Configurator.get_config() (with_drafts=False).
        services_set.update(sid for sid, meta in db_ids.items() if not meta.get("is_draft"))

        for key, value in ctx.config.items():
            matched = False
            underscore_pos = 0
            while True:
                underscore_pos = key.find("_", underscore_pos)
                if underscore_pos == -1:
                    break
                potential_service = key[:underscore_pos]
                if potential_service in services_set:
                    stripped_key = key[underscore_pos + 1 :]  # noqa: E203
                    service_configs[potential_service][stripped_key] = value
                    matched = True
                    break
                underscore_pos += 1
            if not matched:
                global_config[key] = value

        return service_configs, global_config

    @staticmethod
    def _sc_plugin_id(session, ctx: _SaveConfigContext, setting_id: str) -> Optional[str]:
        if ctx.plugin_ids is None:
            ctx.plugin_ids = dict(session.execute(select(Settings.id, Settings.plugin_id)).all())
        if setting_id in ctx.plugin_ids:
            return ctx.plugin_ids[setting_id]
        return session.execute(select(Settings.plugin_id).filter_by(id=setting_id).limit(1)).scalar()

    @staticmethod
    def _sc_stored_globals(session, setting_ids) -> Tuple[Dict[Tuple[str, Optional[int]], Any], Callable[[str, int], Any]]:
        """Read the stored global rows once, for a pass that writes none before it ends: ``(rows, lookup)``.

        MariaDB and MySQL compare ``setting_id`` by collation (case, accents, trailing spaces). For a key, or once a stored row,
        that is not spelt like a setting id, only the server knows what matches, so ``lookup`` still asks it.
        """
        query = select(
            Global_values.setting_id, Global_values.suffix, Global_values.value, Global_values.file_name, Global_values.method, Global_values.is_draft
        )
        rows = {(row.setting_id, row.suffix): row for row in session.execute(query)}
        exact = all(setting_id in setting_ids for setting_id, _ in rows)

        def lookup(setting_id: str, suffix: int) -> Any:
            if exact and setting_id in setting_ids:
                return rows.get((setting_id, suffix))
            return session.execute(query.filter_by(setting_id=setting_id, suffix=suffix).limit(1)).first()

        return rows, lookup

    @staticmethod
    def _sc_load_select_options(session) -> Dict[str, List[str]]:
        """Map setting_id -> flat list of canonical option values (select + multiselect),
        used to casefold-canonicalize case-insensitive selects on store (A3)."""
        options: Dict[str, List[str]] = {}
        sel_q = select(Selects.setting_id, Selects.value).order_by(Selects.order)
        msel_q = select(Multiselects.setting_id, Multiselects.value).order_by(Multiselects.order)
        for row in session.execute(sel_q):
            options.setdefault(row.setting_id, []).append(row.value or "")
        for row in session.execute(msel_q):
            options.setdefault(row.setting_id, []).append(row.value or "")
        return options

    def _sc_collect_multisite_data(self, session, ctx: _SaveConfigContext) -> None:
        """save_config phase: collect the settings/service-settings/template lookup dicts used by the
        multisite worker threads, storing them on ``ctx`` (read-only afterwards)."""
        # Collect necessary data before threading
        settings_data = session.execute(
            select(
                Settings.id,
                Settings.default,
                Settings.plugin_id,
                Settings.type,
                Settings.separator,
                Settings.case_insensitive,
                Settings.multiple,
            )
        ).all()
        select_options = self._sc_load_select_options(session)
        ctx.settings_dict = {
            s.id: {
                "default": self._empty_if_none(s.default),
                "plugin_id": s.plugin_id,
                "type": s.type,
                "separator": s.separator,
                "case_insensitive": s.case_insensitive,
                "options": select_options.get(s.id),
                # The multiple-group name, or None. The slot helpers use it to tell which suffixed
                # keys belong to the same group.
                "multiple": s.multiple,
            }
            for s in settings_data
        }

        # Collect existing service settings
        existing_service_settings = session.execute(
            select(
                Services_settings.service_id,
                Services_settings.setting_id,
                Services_settings.suffix,
                Services_settings.value,
                Services_settings.file_name,
                Services_settings.method,
                Services_settings.is_draft,
            )
        ).all()
        ctx.existing_service_settings_dict = {
            (s.service_id, s.setting_id, s.suffix or 0): {
                "value": self._empty_if_none(s.value),
                "file_name": self._empty_if_none(s.file_name),
                "method": s.method,
                "is_draft": bool(s.is_draft),
            }
            for s in existing_service_settings
        }

        ctx.stored_by_service = {}
        for (service_id, setting_id, suffix), row in ctx.existing_service_settings_dict.items():
            if not row["is_draft"]:
                ctx.stored_by_service.setdefault(service_id, {})[(setting_id, suffix)] = row["value"]

        # Collect template settings. The loop variable is deliberately NOT named ``template``: it
        # used to be, and rebinding it left ``ctx.template`` holding the last Template_settings Row
        # instead of the USE_TEMPLATE id. The core templates (low/medium/high/ui) always seed rows,
        # so that happened on every multisite save. A Row is truthy and matches no lookup, so
        # ``service_config.get("USE_TEMPLATE", ctx.template)`` stopped falling back to the global
        # template -- services without their own USE_TEMPLATE lost its defaults -- and
        # ``if ctx.template:`` in _sc_process_global_settings became always-true, setting
        # local_service_template_change for every setting on every save.
        # Fixed upstream in origin/dev 907b3aa93; the previous refactor preserved the defect on
        # purpose and said so, which is why this is a rename rather than an investigation.
        templates = {}
        for template_row in session.execute(
            select(
                Template_settings.template_id,
                Template_settings.setting_id,
                Template_settings.suffix,
                Template_settings.default,
            ).order_by(Template_settings.order)
        ):
            if template_row.template_id not in templates:
                templates[template_row.template_id] = {}
            templates[template_row.template_id][(template_row.setting_id, template_row.suffix or 0)] = template_row.default
        ctx.templates = templates
        ctx.fleet_port_lists = _fleet_port_lists(ctx)

    def _sc_resolve_globals(self, session, ctx: _SaveConfigContext, global_results, cleaned_up: List[Any]) -> None:
        """Fill ``ctx.globals_before`` and ``ctx.globals_after`` from the stored rows and what the global pass and the cleanup do to them."""
        stored = {
            (row.setting_id, row.suffix or 0): (self._empty_if_none(row.value), bool(row.is_draft))
            for row in session.execute(select(Global_values.setting_id, Global_values.suffix, Global_values.value, Global_values.is_draft))
        }
        ctx.globals_before = {key: value for key, (value, is_draft) in stored.items() if not is_draft}

        to_put, to_update, to_delete = global_results[:3]
        for row in cleaned_up:
            stored.pop((row.setting_id, row.suffix or 0), None)
        for item in to_delete:
            stored.pop((item["filter"]["setting_id"], item["filter"]["suffix"]), None)
        for row in to_put:
            stored[(row.setting_id, row.suffix or 0)] = (row.value, bool(row.is_draft))
        for item in to_update:
            key = (item["filter"]["setting_id"], item["filter"]["suffix"])
            value, is_draft = stored[key]
            stored[key] = (item["values"].get("value", value), item["values"].get("is_draft", is_draft))
        ctx.globals_after = {key: value for key, (value, is_draft) in stored.items() if not is_draft}

    def _sc_template_contract(self, ctx: _SaveConfigContext, server_name: str, service_config: Dict[str, str]) -> Optional[_TemplateContract]:
        """The contract of a service a template applies to, or applied to before this save; None for the others."""
        row = ctx.existing_service_settings_dict.get((server_name, "USE_TEMPLATE", 0))
        row = None if row and row["is_draft"] else row
        posted = service_config.get("USE_TEMPLATE")
        full_key = f"{server_name}_USE_TEMPLATE"
        before = row["value"] if row else None
        if row and not self._methods_are_compatible(ctx.method, row["method"], allow_scheduler_override=_scheduler_can_override(ctx, full_key, posted)):
            own_after = before
        elif posted is None:
            own_after = None if (server_name, "USE_TEMPLATE", 0) in ctx.removed_rows else before
        elif full_key in ctx.explicit_keys:
            own_after = posted  # declared, by the environment or by the API client
        elif isinstance(posted, InheritedValue):
            own_after = before
        elif ctx.explicit_only:
            own_after = None
        elif row or (ctx.method == "autoconf" and posted):
            own_after = posted  # a change of its own choice, never a value only read back
        else:
            inherited = [ctx.globals_after.get(("USE_TEMPLATE", 0), "")]
            if ctx.method in EDITABLE_METHODS:
                inherited.append(ctx.globals_before.get(("USE_TEMPLATE", 0), ""))
            own_after = None if posted in inherited else posted

        if not (before or own_after or ctx.globals_before.get(("USE_TEMPLATE", 0)) or ctx.globals_after.get(("USE_TEMPLATE", 0))):
            return None
        return _TemplateContract(ctx, server_name, service_config, self.SUFFIX_RX, own_after)

    def _sc_process_service(
        self,
        ctx: _SaveConfigContext,
        server_name: str,
        service_config: Dict[str, str],
        db_ids: Dict[str, dict],
    ):
        """save_config worker (runs in ThreadPoolExecutor threads): per-service multisite settings pass.

        Verbatim body of the original nested ``process_service`` closure, with the
        captured variables read from ``ctx`` instead. Returns the same 6-tuple.
        """
        local_to_put = []
        local_to_update = []
        local_to_delete = []
        local_changed_plugins = set()
        local_changed_services = False
        local_service_template_change = False

        # USE_TEMPLATE is an ORDERED LIST; fold it once per service instead of per key.
        contract = self._sc_template_contract(ctx, server_name, service_config)
        service_template = service_config.get("USE_TEMPLATE", ctx.template)
        if contract:
            service_template = contract.own_after if contract.own_after is not None else ctx.globals_after.get(("USE_TEMPLATE", 0), "")
        service_template_ids = split_templates(service_template)
        service_template_settings = merge_template_settings(ctx.templates, service_template_ids)
        if contract:
            service_template_settings = {key: contract.after(*key) for key in service_template_settings}
        alive_slots = _compute_anchored_slots(ctx, service_config, service_template_settings, self.SUFFIX_RX) | _compute_template_slots(
            ctx, service_template_ids
        )
        # Port lists are decided per GROUP, not per member -- see _moved_port_groups.
        moved_ports = _moved_port_groups(ctx, service_config)

        for original_key, value in service_config.items():
            posted = value
            suffix = 0
            key = deepcopy(original_key)
            if self.SUFFIX_RX.search(key):
                suffix = int(key.split("_")[-1])
                key = key[: -len(str(suffix)) - 1]

            setting = ctx.settings_dict.get(key)
            if not setting:
                self.logger.debug(f"Setting {key} does not exist")
                continue

            value = _canonicalize_stored_value(
                setting["type"],
                value,
                setting.get("separator"),
                setting.get("options"),
                setting.get("case_insensitive", False),
            )

            if server_name not in db_ids:
                self.logger.debug(f"Adding service {server_name}")
                current_time = datetime.now().astimezone()
                local_to_put.append(
                    Services(
                        id=server_name,
                        method=ctx.method,
                        is_draft=server_name in ctx.drafts,
                        creation_date=current_time,
                        last_update=current_time,
                    )
                )
                db_ids[server_name] = {
                    "method": ctx.method,
                    "is_draft": server_name in ctx.drafts,
                }
                if server_name not in ctx.drafts:
                    local_changed_services = True

            service_setting = ctx.existing_service_settings_dict.get((server_name, key, suffix))
            full_key = f"{server_name}_{original_key}"
            method_can_update = bool(
                service_setting
                and self._methods_are_compatible(
                    ctx.method,
                    service_setting["method"],
                    allow_scheduler_override=_scheduler_can_override(ctx, full_key, value),
                )
            )
            draft_action, desired_is_draft, explicit_draft = _draft_intent(ctx, full_key, key, bool(service_setting and service_setting["is_draft"]))
            if draft_action == "delete" and method_can_update:
                local_to_delete.append({"model": Services_settings, "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix}})
                local_changed_plugins.add(setting["plugin_id"])
            if draft_action:
                continue
            current_file_name = service_setting["file_name"] if service_setting else ""
            value_changed = bool(service_setting and service_setting["value"] != value)
            should_update_value = (
                # method-decision: deliberate: the compatible-methods half is delegated to _methods_are_compatible
                # (that is the EDITABLE_METHODS decision). The clause below it is autoconf's
                # own escalation: autoconf adopts a row another method owns, which no other
                # method may do.
                value_changed
                and method_can_update
            ) or (bool(service_setting) and ctx.method == "autoconf" and service_setting["method"] != "autoconf")
            state_changed = bool(explicit_draft is not None and method_can_update and desired_is_draft != service_setting["is_draft"])
            target_file_name, file_name_changed = _get_setting_file_name(ctx, setting["type"], original_key, value_changed, current_file_name)

            template_setting_default = None
            if service_template:
                # The merged (last-wins) default, so "value equals its default -> no row" is
                # decided against the value the overlay will actually serve back.
                template_setting_default = service_template_settings.get((key, suffix))
                local_service_template_change = True
            if contract:
                template_setting_default = contract.after(key, suffix)

            is_spurious_default_sibling, is_anchorless_multiple_member = _slot_flags(setting, suffix, value, template_setting_default, alive_slots)

            if contract and ctx.explicit_only and full_key in ctx.explicit_keys:
                is_spurious_default_sibling = False

            # A port list is decided as a GROUP (see _moved_port_groups), never member by member:
            # the list a service declares is the whole list it listens on, so persisting some of
            # what was posted and dropping the rest changes which sockets it ends up bound to.
            # Moving -> every posted member is persisted, default-valued ones included.
            # Restating the fleet's list -> every member is REMOVED, existing rows included, so the
            # service goes back to tracking the fleet like every other multisite setting a form
            # posts back unchanged.
            #
            # The removal half routes through the spurious-sibling branch below rather than through
            # `drop_as_default`, and it has to: `drop_as_default` can only delete a row that also
            # passes `should_update_value`, which needs `value_changed`. A member sitting on the
            # fleet's own value never changes, so undoing a move left exactly that row behind --
            # and its bare presence is what `drop_inherited_ports` reads as "this whole list is
            # mine", taking the rest of the fleet's ports away from the service that had just been
            # put back on them. The spurious branch deletes on method compatibility alone.
            port_group = port_list_setting(original_key)
            if port_group is not None:
                is_spurious_default_sibling = port_group not in moved_ports
                drop_as_default = is_spurious_default_sibling
            else:
                # A member of an ANCHORLESS slot is persisted even at its default value: dropping
                # it would make the whole user-declared all-default slot vanish.
                if contract:
                    drop_as_default = contract.is_default(original_key, key, suffix, value, posted) and not is_anchorless_multiple_member
                else:
                    drop_as_default = _check_value(ctx, key, value, setting, template_setting_default, suffix) and not is_anchorless_multiple_member
            # A draft is kept whatever its value: "equal to the default" is exactly what drafting a
            # never-set line stores, and dropping it would lose the draft.
            if desired_is_draft:
                is_spurious_default_sibling = drop_as_default = False
            # A default-valued sibling of a slot that stays alive on its own (an anchor member, or a
            # template defining the slot) is round-trip material, not user intent: drop it, and clear
            # any stale row, so the field stays editable in the UI. The slot itself survives.
            if is_spurious_default_sibling:
                if service_setting and self._methods_are_compatible(
                    ctx.method,
                    service_setting["method"],
                    allow_scheduler_override=_scheduler_can_override(ctx, f"{server_name}_{original_key}", value),
                ):
                    self.logger.debug(f"Removing spurious default multiple-group setting {key}_{suffix} for service {server_name}")
                    local_to_delete.append({"model": Services_settings, "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix}})
                    # Known nit, left as is: a row deleted while its VALUE did not change marks
                    # neither the plugin nor `Services.last_update` -- the branch `continue`s below
                    # before both. For a PORT row that IS a rendering difference and not a no-op:
                    # presence is the declaration, so removing the row hands the service back the
                    # fleet's whole list, which is exactly the state change nothing here signals.
                    # It is not silent in practice, because every path that reaches this deletion
                    # also changes something else in the same save (a port row is only dropped when
                    # the service stopped moving that list, which is a value change on some other
                    # member) -- but the guard is wrong on its own terms and would be the first
                    # thing to fix if a save ever managed to reach it alone.
                    if value_changed:
                        local_changed_plugins.add(setting["plugin_id"])
                continue

            # Determine if we need to add, update, or delete
            if not service_setting:
                if drop_as_default:
                    continue

                self.logger.debug(f"Adding setting {key} for service {server_name}")
                local_changed_plugins.add(setting["plugin_id"])
                local_to_put.append(
                    Services_settings(
                        service_id=server_name,
                        setting_id=key,
                        value=str.__str__(value),  # an InheritedValue kept as a member of an anchorless slot is stored as a plain string
                        file_name=target_file_name if setting["type"] == "file" else None,
                        suffix=suffix,
                        method=ctx.method,
                        is_draft=desired_is_draft,
                    )
                )
                # Update Services.last_update
                local_to_update.append(
                    {
                        "model": Services,
                        "filter": {"id": server_name},
                        "values": {"last_update": datetime.now().astimezone()},
                    }
                )
                if key == "SERVER_NAME":
                    local_changed_services = True
            elif should_update_value or file_name_changed or state_changed:
                if should_update_value or state_changed:
                    local_changed_plugins.add(setting["plugin_id"])

                # Editing a value back down to its default removes the row, defaults being implicit
                # -- except for a member of an anchorless slot, where removing the last rows would
                # vanish the whole user-declared slot; persist the default instead.
                if (should_update_value or state_changed) and drop_as_default:
                    self.logger.debug(f"Removing setting {key} for service {server_name}")
                    local_to_delete.append(
                        {
                            "model": Services_settings,
                            "filter": {
                                "service_id": server_name,
                                "setting_id": key,
                                "suffix": suffix,
                            },
                        }
                    )
                    continue

                self.logger.debug(f"Updating setting {key} for service {server_name}")
                setting_values = {
                    "value": self._empty_if_none(value),
                    "method": ctx.method,
                }
                if state_changed:
                    setting_values["is_draft"] = desired_is_draft
                if setting["type"] == "file" and (file_name_changed or value_changed):
                    setting_values["file_name"] = target_file_name
                local_to_update.extend(
                    [
                        {
                            "model": Services_settings,
                            "filter": {
                                "service_id": server_name,
                                "setting_id": key,
                                "suffix": suffix,
                            },
                            "values": setting_values,
                        },
                        {
                            "model": Services,
                            "filter": {"id": server_name},
                            "values": {"last_update": datetime.now().astimezone()},
                        },
                    ]
                )
                if key == "SERVER_NAME":
                    local_changed_services = True
            elif (
                contract
                and ctx.explicit_only
                and full_key not in ctx.explicit_keys
                and key != "SERVER_NAME"
                and not suffix
                and service_setting["method"] == "scheduler"
                and not desired_is_draft
            ):
                # A copy an earlier version stored, or a value the operator no longer declares: left in place it shadows
                # what the service inherits and locks the field for the API and the UI.
                self.logger.debug(f"Removing inherited setting {key} for service {server_name}")
                local_changed_plugins.add(setting["plugin_id"])
                local_to_delete.append({"model": Services_settings, "filter": {"service_id": server_name, "setting_id": key, "suffix": suffix}})
                local_to_update.append({"model": Services, "filter": {"id": server_name}, "values": {"last_update": datetime.now().astimezone()}})
            elif value_changed:
                # Refused on ownership grounds only: had the methods been compatible,
                # should_update_value would be true. Never reached for autoconf (always
                # compatible) nor on the no-change path.
                _log_ownership_refusal(self.logger, ctx, f"setting {key} of service {server_name}", service_setting["method"])

        return (
            local_to_put,
            local_to_update,
            local_to_delete,
            local_changed_plugins,
            local_changed_services,
            local_service_template_change,
        )

    def _sc_process_global_settings(self, session, ctx: _SaveConfigContext, global_config: Dict[str, str]):
        """save_config worker (runs in the CALLING thread): multisite global settings pass.

        Verbatim body of the original nested ``process_global_settings`` closure, with the
        captured variables read from ``ctx`` and the *same* scoped session passed in
        explicitly (the closure used to capture it). Returns the same 6-tuple.

        Do not submit this to the executor: ``session`` is the ``scoped_session`` registry and a
        pool thread would get a Session of its own that nobody removes, left ``idle in
        transaction`` on ``bw_global_values``. See the call site in ``save_config``.
        """
        local_to_put = []
        local_to_update = []
        local_to_delete = []
        local_changed_plugins = set()
        local_service_template_change = False

        global_template_ids = split_templates(ctx.template)
        global_template_settings = merge_template_settings(ctx.templates, global_template_ids)
        alive_slots = _compute_anchored_slots(ctx, global_config, global_template_settings, self.SUFFIX_RX) | _compute_template_slots(ctx, global_template_ids)

        _, stored_global = self._sc_stored_globals(session, ctx.settings_dict)

        for original_key, value in global_config.items():
            suffix = 0
            key = deepcopy(original_key)
            if self.SUFFIX_RX.search(key):
                suffix = int(key.split("_")[-1])
                key = key[: -len(str(suffix)) - 1]

            setting = ctx.settings_dict.get(key)
            if not setting:
                self.logger.debug(f"Setting {key} does not exist")
                continue

            value = _canonicalize_stored_value(
                setting["type"],
                value,
                setting.get("separator"),
                setting.get("options"),
                setting.get("case_insensitive", False),
            )

            global_value = stored_global(key, suffix)
            method_can_update = bool(
                global_value
                and self._methods_are_compatible(
                    ctx.method,
                    global_value.method,
                    allow_scheduler_override=_scheduler_can_override(ctx, original_key, value),
                )
            )
            draft_action, desired_is_draft, explicit_draft = _draft_intent(ctx, original_key, key, bool(global_value and global_value.is_draft))
            if draft_action == "delete" and method_can_update:
                local_to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                local_changed_plugins.add(setting["plugin_id"])
            if draft_action:
                continue
            current_file_name = self._empty_if_none(global_value.file_name) if global_value else ""
            value_changed = bool(global_value and global_value.value != value)
            should_update_value = (
                # method-decision: deliberate: the compatible-methods half is delegated to _methods_are_compatible
                # (that is the EDITABLE_METHODS decision). The clause below it is autoconf's
                # own escalation: autoconf adopts a row another method owns, which no other
                # method may do.
                value_changed
                and method_can_update
            ) or (bool(global_value) and ctx.method == "autoconf" and global_value.method != "autoconf")
            state_changed = bool(explicit_draft is not None and method_can_update and desired_is_draft != bool(global_value.is_draft))
            target_file_name, file_name_changed = _get_setting_file_name(ctx, setting["type"], original_key, value_changed, current_file_name)

            template_setting_default = None
            if ctx.template:
                template_setting_default = global_template_settings.get((key, suffix))
                local_service_template_change = True

            is_spurious_default_sibling, is_anchorless_multiple_member = _slot_flags(setting, suffix, value, template_setting_default, alive_slots)
            # Same rule as the per-service pass, on the global settings page; a draft is kept whatever its value.
            if is_spurious_default_sibling and not desired_is_draft:
                if global_value and self._methods_are_compatible(
                    ctx.method,
                    global_value.method,
                    allow_scheduler_override=_scheduler_can_override(ctx, original_key, value),
                ):
                    self.logger.debug(f"Removing spurious default global multiple-group setting {key}_{suffix}")
                    local_to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                    if value_changed:
                        local_changed_plugins.add(setting["plugin_id"])
                continue

            if not global_value:
                # A member of an ANCHORLESS slot is persisted even at its default value, else the
                # whole user-declared all-default slot would never materialise.
                if (
                    _check_value(ctx, key, value, setting, template_setting_default, suffix, True)
                    and not is_anchorless_multiple_member
                    and not desired_is_draft
                ):
                    continue

                self.logger.debug(f"Adding global setting {key}")
                local_changed_plugins.add(setting["plugin_id"])
                local_to_put.append(
                    Global_values(
                        setting_id=key,
                        value=value,
                        file_name=target_file_name if setting["type"] == "file" else None,
                        suffix=suffix,
                        method=ctx.method,
                        is_draft=desired_is_draft,
                    )
                )
            elif should_update_value or file_name_changed or state_changed:
                if should_update_value or state_changed:
                    local_changed_plugins.add(setting["plugin_id"])

                # Editing back down to the default removes the row -- except for a member of an
                # anchorless slot, where that would vanish the whole user-declared slot.
                if (
                    (should_update_value or state_changed)
                    and _check_value(ctx, key, value, setting, template_setting_default, suffix, True)
                    and not is_anchorless_multiple_member
                    and not desired_is_draft
                ):
                    self.logger.debug(f"Removing global setting {key}")
                    local_to_delete.append(
                        {
                            "model": Global_values,
                            "filter": {"setting_id": key, "suffix": suffix},
                        }
                    )
                    continue

                self.logger.debug(f"Updating global setting {key}")
                setting_values = {
                    "value": self._empty_if_none(value),
                    "method": ctx.method,
                }
                if state_changed:
                    setting_values["is_draft"] = desired_is_draft
                if setting["type"] == "file" and (file_name_changed or value_changed):
                    setting_values["file_name"] = target_file_name
                local_to_update.append(
                    {
                        "model": Global_values,
                        "filter": {"setting_id": key, "suffix": suffix},
                        "values": setting_values,
                    }
                )
            elif value_changed:
                # Same ownership refusal as in the per-service pass — see _log_ownership_refusal.
                _log_ownership_refusal(self.logger, ctx, f"global setting {key}", global_value.method)

        return (
            local_to_put,
            local_to_update,
            local_to_delete,
            local_changed_plugins,
            False,
            local_service_template_change,
        )

    def _sc_apply_non_multisite_config(
        self,
        session,
        ctx: _SaveConfigContext,
        skip_service_management: bool,
        to_put: List[Any],
        to_update: List[Any],
        to_delete: List[Any],
        changed_plugins: Set[str],
    ) -> Tuple[bool, bool]:
        """save_config phase: non-multisite settings pass.

        Returns ``(changed_services, service_template_change)``. Appends to
        ``to_put``/``to_update``/``to_delete`` and mutates ``changed_plugins``
        in place, like the original inline block.
        """
        changed_services = False
        service_template_change = False

        # Non-multisite configuration
        self.logger.debug("Checking if non-multisite settings have changed")

        # USE_TEMPLATE is an ORDERED LIST -- fold its layers once, last-wins, exactly like the
        # multisite branch (_sc_process_service, _sc_process_global_settings). Every lookup below
        # used to filter on the RAW value, which matches nothing as soon as a second layer is
        # present: the template default silently fell back to the PLUGIN default, so an explicit
        # value equal to that default was dropped (the template then won at read time), clearing a
        # template-supplied list re-inherited the old one, and the template's own values were
        # written into bw_global_values as operator-set rows.
        nm_template_ids = split_templates(ctx.template)
        nm_template_layers: Dict[str, Dict[Tuple[str, int], Any]] = {}
        if nm_template_ids:
            for ts in session.execute(
                select(Template_settings.template_id, Template_settings.setting_id, Template_settings.suffix, Template_settings.default)
                .filter(Template_settings.template_id.in_(nm_template_ids))
                .order_by(Template_settings.order)
            ):
                nm_template_layers.setdefault(ts.template_id, {})[(ts.setting_id, ts.suffix or 0)] = ts.default
        nm_template_defaults = merge_template_settings(nm_template_layers, nm_template_ids)

        if not skip_service_management:
            server_name = ctx.config.get("SERVER_NAME", None)
            if ctx.template and server_name is None:
                # `Template_settings.value` does not exist -- the table stores the value in
                # `default` -- so this raised AttributeError whenever a non-multisite config set
                # USE_TEMPLATE without a SERVER_NAME. Still a plain string and not a Row: the
                # result is split on " " a few lines down.
                server_name = nm_template_defaults.get(("SERVER_NAME", 0))

            if server_name is None or server_name:
                server_name = server_name or "www.example.com"
                first_server = server_name.split(" ")[0]

                if not session.execute(select(Services.id).filter_by(id=first_server).limit(1)).first():
                    self.logger.debug(f"Adding service {first_server}")
                    current_time = datetime.now().astimezone()
                    to_put.append(
                        Services(
                            id=first_server,
                            method=ctx.method,
                            is_draft=first_server in ctx.drafts,
                            creation_date=current_time,
                            last_update=current_time,
                        )
                    )
                    changed_services = True

        # Anchor-awareness for multiple-group slots, mirroring _compute_anchored_slots in the
        # multisite branch. This pass has no ctx.settings_dict, so the data is read here directly.
        # A slot whose members are ALL at their default has no anchor row, so its default members
        # must still be persisted or the whole user-declared slot vanishes.
        # Assumes multiple-setting defaults are non-NULL strings (true for every core plugin); a
        # NULL default would need _empty_if_none normalisation to match the per-key check below.
        setting_query = select(
            Settings.id, Settings.default, Settings.multiple, Settings.plugin_id, Settings.type, Settings.separator, Settings.case_insensitive
        )
        nm_settings = {s.id: s for s in session.execute(setting_query)}
        nm_multiple = {s.id: (self._empty_if_none(s.default), s.multiple) for s in nm_settings.values()}
        nm_options = self._sc_load_select_options(session)
        nm_template_slots = set()  # (group, suffix) kept alive by the template -> must not be persisted
        for ts_setting_id, ts_suffix in nm_template_defaults:
            if ts_suffix > 0 and nm_multiple.get(ts_setting_id, (None, None))[1]:
                nm_template_slots.add((nm_multiple[ts_setting_id][1], ts_suffix))
        nm_anchored_slots = set()
        for anchor_key, anchor_value in ctx.config.items():
            anchor_suffix = 0
            anchor_base = anchor_key
            if self.SUFFIX_RX.search(anchor_base):
                anchor_suffix = int(anchor_base.split("_")[-1])
                anchor_base = anchor_base[: -len(str(anchor_suffix)) - 1]
            if anchor_suffix == 0 or anchor_base not in nm_multiple or not nm_multiple[anchor_base][1]:
                continue
            anchor_default = nm_template_defaults.get((anchor_base, anchor_suffix), nm_multiple[anchor_base][0])
            if anchor_value != anchor_default:
                nm_anchored_slots.add((nm_multiple[anchor_base][1], anchor_suffix))

        nm_globals, nm_global = self._sc_stored_globals(session, nm_settings)
        stored_globals = {
            (f"{row.setting_id}_{row.suffix}" if row.suffix else row.setting_id): row.value or "" for row in nm_globals.values() if not row.is_draft
        }
        collided = _colliding_template_keys(ctx.config, stored_globals, nm_template_defaults, {key: group for key, (_, group) in nm_multiple.items()})

        for original_key, value in ctx.config.items():
            if ctx.posted_keys is not None and original_key not in ctx.posted_keys:
                continue  # stored context only, never written
            key = deepcopy(original_key)
            suffix = 0
            if self.SUFFIX_RX.search(key):
                suffix = int(key.split("_")[-1])
                key = key[: -len(str(suffix)) - 1]

            setting = nm_settings.get(key)
            if not setting and may_collate_to(key, nm_settings):
                setting = session.execute(setting_query.filter_by(id=key).limit(1)).first()

            if not setting:
                continue

            options = nm_options.get(key) if setting.type in ("select", "multiselect") else None

            value = _canonicalize_stored_value(
                setting.type,
                value,
                setting.separator,
                options,
                setting.case_insensitive,
            )

            global_value = nm_global(key, suffix)
            method_can_update = bool(
                global_value
                and self._methods_are_compatible(
                    ctx.method,
                    global_value.method,
                    allow_scheduler_override=_scheduler_can_override(ctx, original_key, value),
                )
            )
            draft_action, desired_is_draft, explicit_draft = _draft_intent(ctx, original_key, key, bool(global_value and global_value.is_draft))
            if draft_action == "delete" and method_can_update:
                to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                changed_plugins.add(setting.plugin_id)
            if draft_action:
                continue
            # The blank of a template slot the read path drops is not a value the user set.
            if original_key in collided and original_key not in ctx.explicit_keys and value == setting.default and not desired_is_draft:
                # Only a scheduler row is removed: a blank the user stored is a choice, their rows stay.
                if global_value and ctx.method == "scheduler" and method_can_update:
                    to_delete.append({"model": Global_values, "filter": {"setting_id": key, "suffix": suffix}})
                if not global_value or ctx.method == "scheduler":
                    continue
            current_file_name = self._empty_if_none(global_value.file_name) if global_value else ""
            value_changed = bool(global_value and global_value.value != value)
            should_update_value = method_can_update and value_changed
            state_changed = bool(explicit_draft is not None and method_can_update and desired_is_draft != bool(global_value.is_draft))
            target_file_name, file_name_changed = _get_setting_file_name(ctx, setting.type, original_key, value_changed, current_file_name)

            if ctx.template:
                service_template_change = True

            nm_mult = nm_multiple.get(key, (None, None))[1]
            nm_is_anchorless = suffix > 0 and nm_mult is not None and (nm_mult, suffix) not in nm_anchored_slots and (nm_mult, suffix) not in nm_template_slots
            # Membership, not `.get(...) or`: Template_settings.default is nullable, and a
            # declared NULL/"" layer value must beat the plugin default like any other.
            nm_default = nm_template_defaults[(key, suffix)] if (key, suffix) in nm_template_defaults else setting.default

            if not global_value:
                # An anchorless slot's default member must be persisted, else the whole slot vanishes.
                if value == nm_default and not nm_is_anchorless and not desired_is_draft:
                    continue

                self.logger.debug(f"Adding global setting {key}")
                changed_plugins.add(setting.plugin_id)
                to_put.append(
                    Global_values(
                        setting_id=key,
                        value=value,
                        file_name=target_file_name if setting.type == "file" else None,
                        suffix=suffix,
                        method=ctx.method,
                        is_draft=desired_is_draft,
                    )
                )
            elif should_update_value or file_name_changed or state_changed:
                if should_update_value or state_changed:
                    changed_plugins.add(setting.plugin_id)

                if (should_update_value or state_changed) and value == nm_default and not nm_is_anchorless and not desired_is_draft:
                    self.logger.debug(f"Removing global setting {key}")
                    to_delete.append(
                        {
                            "model": Global_values,
                            "filter": {"setting_id": key, "suffix": suffix},
                        }
                    )
                    continue

                self.logger.debug(f"Updating global setting {key}")
                setting_values = {
                    "value": self._empty_if_none(value),
                    "method": ctx.method,
                }
                if state_changed:
                    setting_values["is_draft"] = desired_is_draft
                if setting.type == "file" and (file_name_changed or value_changed):
                    setting_values["file_name"] = target_file_name
                to_update.append(
                    {
                        "model": Global_values,
                        "filter": {"setting_id": key, "suffix": suffix},
                        "values": setting_values,
                    }
                )
            elif value_changed:
                # Same ownership refusal as in the multisite passes — see _log_ownership_refusal.
                # This is the pass PATCH /global_settings lands in (skip_service_management=True),
                # so it is the one that backs that endpoint's 409.
                _log_ownership_refusal(self.logger, ctx, f"global setting {key}", global_value.method)

        return changed_services, service_template_change

    def _sc_delete_absent_drafts(self, session, ctx: _SaveConfigContext, to_delete: List[Any], changed_plugins: Set[str]) -> None:
        """save_config phase: honour ``None`` states for drafted rows the payload no longer carries.

        Removing a drafted line from the RAW editor posts no value for it, only ``None`` in the
        draft map, so the settings passes above never see the key. True/False states always ride
        along with their posted value and are handled there.
        """
        deletions = {key for key, state in ctx.draft_settings.items() if state is None}
        if not deletions:
            return

        for model, key_of in (
            (Global_values, lambda row: row.setting_id),
            (Services_settings, lambda row: f"{row.service_id}_{row.setting_id}"),
        ):
            for row in session.scalars(select(model).filter(model.is_draft == True)).all():  # noqa: E712
                row_key = key_of(row) + (f"_{row.suffix}" if row.suffix else "")
                if row_key not in deletions or row.setting_id in PROTECTED_DRAFT_SETTINGS:
                    continue
                if not self._methods_are_compatible(ctx.method, row.method, allow_scheduler_override=_scheduler_can_override(ctx, row_key, row.value)):
                    continue
                row_filter = {"setting_id": row.setting_id, "suffix": row.suffix}
                if model is Services_settings:
                    row_filter["service_id"] = row.service_id
                to_delete.append({"model": model, "filter": row_filter})
                changed_plugins.add(self._sc_plugin_id(session, ctx, row.setting_id))
