#!/usr/bin/env python3
"""Resource group management (DB layer).

A *resource group* is a named, reusable collection of typed security primitives
(IP/CIDR, country, ASN, rDNS, user-agent, URI) with an optional per-entry
comment, referenced from list settings via an ``@name`` token. Modeled on the
Templates feature: ``method``/``plugin_id`` mark core (immutable, seeded) vs
user-owned (editable) groups. Phase 1 only creates user groups (``method="ui"``);
core seeding lands later, hence the immutability guard here already refuses to
mutate non-editable groups.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from model import (
    Global_values,
    Plugins,
    ResourceGroup_entries,
    ResourceGroupUsages,
    ResourceGroups,
    Services_settings,
    Settings,
    Template_settings,
    Templates,
)  # type: ignore

from resource_group_resolver import RESOURCE_LIST_SETTINGS, RULE_SETTINGS, group_token_kinds  # type: ignore
from resource_validation import (  # type: ignore
    RESOURCE_GROUP_MAX_COMMENT_LENGTH,
    RESOURCE_GROUP_MAX_DESCRIPTION_LENGTH,
    RESOURCE_GROUP_MAX_ENTRIES,
    RESOURCE_GROUP_MAX_VALUE_LENGTH,
    RESOURCE_KINDS,
    validate_resource_group_alias,
    validate_resource_value,
)

from sqlalchemy import delete, select, update

from .common import EDITABLE_METHODS as _EDITABLE_METHODS, DatabaseMixinBase, lock_refused, refuses_on_lock_loss, write_session  # noqa: F401
from .locations import _LOCATION_LOCK_ERROR, location_write_session


class DatabaseResourceGroupsMixin(DatabaseMixinBase):
    """Reusable resource group management."""

    @staticmethod
    def _get_resource_group_index(session, *, by: str = "name") -> Dict[str, Dict[str, List[str]]]:
        """Build the live group/kind index inside the caller's transaction.

        Keyed by alias for the ``@name`` token expansion in list settings, or by id for
        consumers that reference a group structurally — a workflow rule stores the id so a
        rename cannot silently repoint a security rule at another group.
        """
        index: Dict[str, Dict[str, List[str]]] = {}
        for row in session.execute(
            select(
                ResourceGroups.id,
                ResourceGroups.name,
                ResourceGroup_entries.kind,
                ResourceGroup_entries.value,
            )
            .outerjoin(
                ResourceGroup_entries,
                ResourceGroup_entries.group_id == ResourceGroups.id,
            )
            .order_by(ResourceGroups.name, ResourceGroup_entries.order)
        ):
            group = index.setdefault(row.id if by == "id" else row.name, {})
            if row.kind is not None:
                group.setdefault(row.kind, []).append(row.value)
        return index

    def get_resource_groups(self, plugin: Optional[str] = None) -> Dict[str, dict]:
        """Get all resource groups keyed by id, each with its ordered entries."""
        with self._db_session() as session:
            query = select(
                ResourceGroups.id,
                ResourceGroups.name,
                ResourceGroups.description,
                ResourceGroups.method,
                ResourceGroups.plugin_id,
                ResourceGroups.creation_date,
                ResourceGroups.last_update,
            ).order_by(ResourceGroups.name)
            if plugin:
                query = query.filter_by(plugin_id=plugin)

            groups: Dict[str, dict] = {}
            for group in session.execute(query):
                groups[group.id] = {
                    "name": group.name,
                    "description": self._empty_if_none(group.description),
                    "method": group.method,
                    "plugin_id": group.plugin_id,
                    "creation_date": group.creation_date,
                    "last_update": group.last_update,
                    "entries": [],
                }

            if groups:
                for entry in session.execute(
                    select(
                        ResourceGroup_entries.group_id,
                        ResourceGroup_entries.kind,
                        ResourceGroup_entries.value,
                        ResourceGroup_entries.comment,
                        ResourceGroup_entries.order,
                    ).order_by(ResourceGroup_entries.group_id, ResourceGroup_entries.order)
                ):
                    if entry.group_id in groups:
                        groups[entry.group_id]["entries"].append(
                            {
                                "kind": entry.kind,
                                "value": entry.value,
                                "comment": self._empty_if_none(entry.comment),
                                "order": entry.order,
                            }
                        )

            return groups

    def get_resource_group_details(self, group_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a single resource group with its ordered entries, or None."""
        with self._db_session() as session:
            group = session.scalars(select(ResourceGroups).filter_by(id=group_id).limit(1)).first()
            if not group:
                return None

            entries: List[Dict[str, Any]] = [
                {
                    "kind": entry.kind,
                    "value": entry.value,
                    "comment": self._empty_if_none(entry.comment),
                    "order": entry.order,
                }
                for entry in session.execute(
                    select(
                        ResourceGroup_entries.kind,
                        ResourceGroup_entries.value,
                        ResourceGroup_entries.comment,
                        ResourceGroup_entries.order,
                    )
                    .filter_by(group_id=group_id)
                    .order_by(ResourceGroup_entries.order)
                )
            ]

            return {
                "id": group.id,
                "name": group.name,
                "description": self._empty_if_none(group.description),
                "method": group.method,
                "plugin_id": group.plugin_id,
                "creation_date": group.creation_date,
                "last_update": group.last_update,
                "entries": entries,
            }

    @staticmethod
    def _get_resource_group_references(session, groups: Dict[str, str], *, with_kinds: bool = False) -> Dict[str, List[Dict[str, Any]]]:
        """Return setting rows that reference the supplied ``{id: name}`` groups.

        ``with_kinds`` adds the resource kinds each reference needs from the group (``kinds``):
        for a rule that is read from the terms holding the token, so it is not the setting's.
        """
        references: Dict[str, List[Dict[str, Any]]] = {group_id: [] for group_id in groups}
        if not groups:
            return references
        tokens = {group_id: f"@{name}" for group_id, name in groups.items()}
        # The composite rule families carry their @tokens inside a term (``ip:@office``), so
        # they are scanned here too -- and through group_token_kinds(), because splitting a rule on
        # whitespace finds no bare token and a group referenced only by a rule would look
        # unreferenced (and be deletable out from under it).
        compatible_settings = tuple(RESOURCE_LIST_SETTINGS) + tuple(RULE_SETTINGS)

        global_rows = session.execute(
            select(
                Global_values.value,
                Global_values.setting_id,
                Global_values.suffix,
                Global_values.method,
                Settings.plugin_id,
            )
            .join(Settings, Settings.id == Global_values.setting_id)
            .where(Global_values.value.like("%@%"), Settings.id.in_(compatible_settings))
        )
        service_rows = session.execute(
            select(
                Services_settings.value,
                Services_settings.setting_id,
                Services_settings.suffix,
                Services_settings.method,
                Settings.plugin_id,
                Services_settings.service_id,
            )
            .join(Settings, Settings.id == Services_settings.setting_id)
            .where(
                Services_settings.value.like("%@%"),
                Settings.id.in_(compatible_settings),
            )
        )
        template_rows = session.execute(
            select(
                Template_settings.default,
                Template_settings.setting_id,
                Template_settings.suffix,
                Settings.plugin_id,
                Templates.id.label("template_id"),
                Templates.name.label("template_name"),
                Templates.method,
            )
            .join(Settings, Settings.id == Template_settings.setting_id)
            .join(Templates, Templates.id == Template_settings.template_id)
            .where(
                Template_settings.default.like("%@%"),
                Settings.id.in_(compatible_settings),
            )
        )

        for row in global_rows:
            row_kinds = group_token_kinds(row.setting_id, row.value)
            for group_id, token in tokens.items():
                if token in row_kinds:
                    references[group_id].append(
                        {
                            "scope": "global",
                            "service_id": None,
                            "setting_id": row.setting_id,
                            "suffix": row.suffix or 0,
                            "method": row.method,
                            "plugin_id": row.plugin_id,
                            **({"kinds": row_kinds[token]} if with_kinds else {}),
                        }
                    )
        for row in service_rows:
            row_kinds = group_token_kinds(row.setting_id, row.value)
            for group_id, token in tokens.items():
                if token in row_kinds:
                    references[group_id].append(
                        {
                            "scope": "service",
                            "service_id": row.service_id,
                            "setting_id": row.setting_id,
                            "suffix": row.suffix or 0,
                            "method": row.method,
                            "plugin_id": row.plugin_id,
                            **({"kinds": row_kinds[token]} if with_kinds else {}),
                        }
                    )
        for row in template_rows:
            row_kinds = group_token_kinds(row.setting_id, row.default)
            for group_id, token in tokens.items():
                if token in row_kinds:
                    references[group_id].append(
                        {
                            "scope": "template",
                            "service_id": None,
                            "template_id": row.template_id,
                            "template_name": row.template_name,
                            "setting_id": row.setting_id,
                            "suffix": row.suffix or 0,
                            "method": row.method,
                            "plugin_id": row.plugin_id,
                            **({"kinds": row_kinds[token]} if with_kinds else {}),
                        }
                    )

        for group_references in references.values():
            group_references.sort(
                key=lambda ref: (
                    ref["scope"],
                    ref.get("service_id") or ref.get("template_id") or "",
                    ref["setting_id"],
                    ref["suffix"],
                )
            )
        return references

    def get_resource_group_references(self, group_id: Optional[str] = None) -> Dict[str, List[Dict[str, Any]]]:
        """Return references for one group, or for every group when no id is supplied."""
        with self._db_session() as session:
            query = select(ResourceGroups.id, ResourceGroups.name)
            if group_id is not None:
                query = query.filter_by(id=group_id)
            groups = {group.id: group.name for group in session.execute(query)}
            return self._get_resource_group_references(session, groups)

    @staticmethod
    def _get_resource_group_usages(session, group_ids: List[str]) -> Dict[str, List[Dict[str, str]]]:
        """Structural references declared by plugins, keyed by group id.

        The complement of ``_get_resource_group_references``: that one scans ``@name``
        tokens in setting values, this one reads what a plugin registered when it stored a
        document holding the group's id (a workflow rule tree). Neither sees the other's
        references, so both are consulted before a group may be deleted.
        """
        usages: Dict[str, List[Dict[str, str]]] = {group_id: [] for group_id in group_ids}
        if not group_ids:
            return usages
        for row in session.execute(
            select(ResourceGroupUsages.group_id, ResourceGroupUsages.plugin_id, ResourceGroupUsages.consumer_type, ResourceGroupUsages.consumer_id)
            .where(ResourceGroupUsages.group_id.in_(group_ids))
            .order_by(ResourceGroupUsages.plugin_id, ResourceGroupUsages.consumer_type, ResourceGroupUsages.consumer_id)
        ):
            usages[row.group_id].append({"plugin_id": row.plugin_id, "consumer_type": row.consumer_type, "consumer_id": row.consumer_id})
        return usages

    def get_resource_group_usages(self, group_id: Optional[str] = None) -> Dict[str, List[Dict[str, str]]]:
        """Return plugin usages for one group, or for every group when no id is supplied."""
        with self._db_session() as session:
            query = select(ResourceGroups.id)
            if group_id is not None:
                query = query.filter_by(id=group_id)
            return self._get_resource_group_usages(session, list(session.scalars(query).all()))

    @staticmethod
    def _flag_group_consumers_config_changed(session, group_id: str) -> None:
        """Mark every plugin holding a document that references this group for recompilation.

        A group edit changes what those plugins render even though none of their own rows
        moved, so without this the new entries would sit in the database until some
        unrelated change happened to trigger a generation.
        """
        plugin_ids = list(session.scalars(select(ResourceGroupUsages.plugin_id).where(ResourceGroupUsages.group_id == group_id).distinct()).all())
        if plugin_ids:
            session.execute(update(Plugins).where(Plugins.id.in_(plugin_ids)).values(config_changed=True, last_config_change=datetime.now().astimezone()))

    def _prepare_group_entries(self, entries: Optional[List[Dict[str, Any]]]) -> Tuple[Optional[str], List[Dict[str, Any]]]:
        """Validate/normalize the incoming entries, dedupe on (kind, value), assign order."""
        if entries is None:
            entries = []
        if not isinstance(entries, list):
            return "Resource group entries must be a list", []
        if len(entries) > RESOURCE_GROUP_MAX_ENTRIES:
            return (
                f"A resource group cannot contain more than {RESOURCE_GROUP_MAX_ENTRIES} entries",
                [],
            )

        seen: set = set()
        prepared: List[Dict[str, Any]] = []
        order = 0
        for raw in entries:
            if not isinstance(raw, dict):
                return "Each resource group entry must be an object", []
            kind = str(raw.get("kind", "")).strip().lower()
            if kind not in RESOURCE_KINDS:
                return f"Invalid entry kind: {kind!r}", []
            raw_value = raw.get("value")
            value = "" if raw_value is None else str(raw_value)
            if len(value) > RESOURCE_GROUP_MAX_VALUE_LENGTH:
                return (
                    f"Resource group entry values cannot exceed {RESOURCE_GROUP_MAX_VALUE_LENGTH} characters",
                    [],
                )
            ok, normalized = validate_resource_value(kind, value)
            if not ok:
                return f"Invalid {kind} value: {value.strip()!r}", []
            dedupe_key = (kind, normalized)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            comment_raw = raw.get("comment")
            comment = None
            if comment_raw is not None:
                comment_value = str(comment_raw)
                if len(comment_value) > RESOURCE_GROUP_MAX_COMMENT_LENGTH:
                    return (
                        f"Resource group entry comments cannot exceed {RESOURCE_GROUP_MAX_COMMENT_LENGTH} characters",
                        [],
                    )
                comment = comment_value.strip() or None
            order += 1
            prepared.append({"kind": kind, "value": normalized, "comment": comment, "order": order})

        return None, prepared

    @refuses_on_lock_loss
    def create_resource_group(
        self,
        group_id: str,
        *,
        name: str,
        description: Optional[str] = "",
        entries: Optional[List[Dict[str, Any]]] = None,
        method: str = "ui",
        plugin_id: Optional[str] = None,
    ) -> str:
        """Create a new resource group. Returns an error string ("" on success)."""
        with write_session(self, _LOCATION_LOCK_ERROR) as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            group_id = group_id.strip()
            if not group_id:
                return "Resource group id is required"
            if alias_error := validate_resource_group_alias(group_id, allow_reserved=method not in _EDITABLE_METHODS):
                return f"Resource group id {alias_error}"

            normalized_name = name.strip()
            if not normalized_name:
                return "Resource group name cannot be empty"
            if alias_error := validate_resource_group_alias(normalized_name, allow_reserved=method not in _EDITABLE_METHODS):
                return f"Resource group alias {alias_error}"

            normalized_description = "" if description is None else str(description)
            if len(normalized_description) > RESOURCE_GROUP_MAX_DESCRIPTION_LENGTH:
                return f"Resource group descriptions cannot exceed {RESOURCE_GROUP_MAX_DESCRIPTION_LENGTH} characters"

            normalized_plugin = None
            if isinstance(plugin_id, str):
                normalized_plugin = plugin_id.strip() or None

            if session.execute(select(ResourceGroups.id).filter_by(id=group_id).limit(1)).first():
                return f"Resource group {group_id} already exists"

            if session.execute(select(ResourceGroups.id).filter(ResourceGroups.name == normalized_name).limit(1)).first():
                return f"Resource group name {normalized_name} already exists"

            if normalized_plugin and session.execute(select(Plugins.id).filter_by(id=normalized_plugin).limit(1)).first() is None:
                return f"Plugin {normalized_plugin} does not exist"

            error, entry_entities = self._prepare_group_entries(entries)
            if error:
                return error

            current_time = datetime.now().astimezone()
            session.add(
                ResourceGroups(
                    id=group_id,
                    name=normalized_name,
                    description=normalized_description,
                    method=method or "ui",
                    plugin_id=normalized_plugin,
                    creation_date=current_time,
                    last_update=current_time,
                )
            )
            for entry in entry_entities:
                session.add(ResourceGroup_entries(group_id=group_id, **entry))

            try:
                session.commit()
            except BaseException as e:
                if lock_refused(e):
                    raise
                return f"An error occurred while creating resource group {group_id}.\n{e}"

        return ""

    @refuses_on_lock_loss
    def update_resource_group(
        self,
        group_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        entries: Optional[List[Dict[str, Any]]] = None,
        plugin_id: Optional[str] = None,
    ) -> str:
        """Update an existing (editable) resource group. Returns an error string ("" on success)."""
        # Under the location lock: the entries a template or a settings save validated against
        # must not be rewritten between its check and its commit.
        with location_write_session(self) as (session, lock_error):
            if lock_error:
                return lock_error

            group = session.scalars(select(ResourceGroups).filter_by(id=group_id).limit(1)).first()
            if group is None:
                return "Resource group not found"
            if group.method not in _EDITABLE_METHODS:
                return "This resource group is provided by BunkerWeb and cannot be modified"

            if entries is not None:
                # An entry rewrite flags the plugins whose documents reference the group. Take those plugin rows
                # first, exclusively, in id order, before the group row: a workflow save locks the plugin row
                # before it inserts a usage (which takes the group row), so this is the same order, and the flag
                # `UPDATE` below never has to upgrade a shared lock.
                consumers = sorted(set(session.scalars(select(ResourceGroupUsages.plugin_id).where(ResourceGroupUsages.group_id == group_id)).all()))
                if consumers:
                    session.execute(select(Plugins.id).where(Plugins.id.in_(consumers)).order_by(Plugins.id).with_for_update())

            if plugin_id is not None:
                normalized_plugin = (plugin_id.strip() or None) if isinstance(plugin_id, str) else (str(plugin_id) or None)
                if normalized_plugin != group.plugin_id:
                    if normalized_plugin and session.execute(select(Plugins.id).filter_by(id=normalized_plugin).limit(1)).first() is None:
                        return f"Plugin {normalized_plugin} does not exist"
                    group.plugin_id = normalized_plugin

            if name is not None:
                normalized_name = name.strip()
                if not normalized_name:
                    return "Resource group name cannot be empty"
                if normalized_name != group.name:
                    return "Resource group aliases cannot be modified; clone the group with a new alias instead"

            if description is not None:
                normalized_description = str(description)
                if len(normalized_description) > RESOURCE_GROUP_MAX_DESCRIPTION_LENGTH:
                    return f"Resource group descriptions cannot exceed {RESOURCE_GROUP_MAX_DESCRIPTION_LENGTH} characters"
                group.description = normalized_description

            group.method = "ui"
            group.last_update = datetime.now().astimezone()

            if entries is not None:
                error, entry_entities = self._prepare_group_entries(entries)
                if error:
                    return error
                references = self._get_resource_group_references(session, {group.id: group.name}, with_kinds=True)[group.id]
                required_kinds = {kind for reference in references for kind in reference["kinds"]}
                available_kinds = {entry["kind"] for entry in entry_entities}
                if missing_kinds := required_kinds - available_kinds:
                    kinds = ", ".join(sorted(missing_kinds))
                    return f"Resource group @{group.name} must keep {kinds} entries while referenced by settings of that type"

                session.execute(delete(ResourceGroup_entries).filter_by(group_id=group_id).execution_options(synchronize_session=False))
                for entry in entry_entities:
                    session.add(ResourceGroup_entries(group_id=group_id, **entry))
                self._flag_group_consumers_config_changed(session, group_id)

            try:
                session.commit()
            except BaseException as e:
                if lock_refused(e):
                    raise
                return f"An error occurred while updating resource group {group_id}.\n{e}"

        return ""

    @refuses_on_lock_loss
    def delete_resource_group(self, group_id: str) -> str:
        """Delete an (editable) resource group when no setting references its @name."""
        # Under the location lock, like the settings save that can start referencing the group.
        with location_write_session(self) as (session, lock_error):
            if lock_error:
                return lock_error

            group = session.scalars(select(ResourceGroups).filter_by(id=group_id).limit(1)).first()
            if group is None:
                return "Resource group not found"
            if group.method not in _EDITABLE_METHODS:
                return "This resource group is provided by BunkerWeb and cannot be deleted"

            if self._get_resource_group_references(session, {group.id: group.name})[group.id]:
                return f"Resource group {group.name} is currently referenced by a setting"

            if usages := self._get_resource_group_usages(session, [group.id])[group.id]:
                # Name the consumers: "referenced somewhere" is not actionable when the
                # reference lives inside a plugin document the operator cannot grep for.
                consumers = ", ".join(sorted({f"{usage['plugin_id']}/{usage['consumer_type']}" for usage in usages}))
                return f"Resource group {group.name} is used by {len(usages)} object(s) ({consumers})"

            session.delete(group)

            try:
                session.commit()
            except BaseException as e:
                if lock_refused(e):
                    raise
                return f"An error occurred while deleting resource group {group_id}.\n{e}"

        return ""

    def clone_resource_group(self, src_id: str, new_id: str, *, name: str) -> str:
        """Clone any resource group (core or user) into a new editable (method="ui") group.

        This is how a core/immutable group is "adapted": the copy is user-owned, so the
        original stays pristine. Reuses create_resource_group for all validation.
        """
        src = self.get_resource_group_details(src_id)
        if not src:
            return "Resource group not found"
        return self.create_resource_group(
            new_id,
            name=name,
            description=src.get("description", ""),
            entries=src.get("entries", []),
            method="ui",
            plugin_id=None,
        )
