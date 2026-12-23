#!/usr/bin/env python3
from datetime import datetime
from re import compile as re_compile
from typing import Any, Dict, List, Optional, Set, Tuple

from model import (
    METHODS_ENUM,
    Global_values,
    Metadata,
    Multiselects,
    Plugins,
    Selects,
    Services_settings,
    Settings,
    Template_custom_configs,
    Template_settings,
    Template_steps,
    Templates,
)  # type: ignore

from common_utils import bytes_hash, merge_template_settings, split_templates  # type: ignore
from location_claims import inline_family_conflict  # type: ignore
from redirect_resolver import config_servers, scan_prefixes  # type: ignore
from resource_group_resolver import is_rule_key, kind_for_key, validate_resource_group_refs  # type: ignore

from sqlalchemy import case, delete, select, update
from sqlalchemy.exc import OperationalError, ProgrammingError

from .common import DatabaseMixinBase, canonicalize_setting_value, lock_refused, refuses_on_lock_loss, savepoint_scope, tolerate_old_schema, transaction_lost
from .locations import TransactionLocationConfig, location_write_session, saved_location_conflict

# What a NEW template id may be. An id is a layer of USE_TEMPLATE, a multivalue split on a literal
# " " (common_utils.split_templates), so `bad id!` was stored and could never be applied: it read
# as the two layers `bad` and `id!` (QA-UI H14). It is also a UI path segment (/templates/<id>).
# Checked on creation only -- ids stored before the rule existed keep working everywhere else.
# The API router and the UI template editor (static/js/pages/template_edit.js) mirror it.
TEMPLATE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,255}$"
TEMPLATE_ID_RX = re_compile(TEMPLATE_ID_PATTERN)
TEMPLATE_ID_RULE = "Template ids may only contain letters, digits, dots, hyphens and underscores, and must start with a letter or a digit"


def template_references(session, template_ids) -> Dict[str, str]:
    """Where each of ``template_ids`` is still named by a ``USE_TEMPLATE`` row: ``"global"`` or ``"service"`` (global first), absent when unused.

    Membership in the ordered list, not equality: a service on ``low high`` does not match the literal ``low``. Filtered in
    Python rather than SQL on purpose, a token match in SQL means ``LIKE '% x %'`` with separator padding, a portability
    footgun across the four engines that also matches substrings of longer ids. The row set is bounded by the service count.
    The one check ``delete_template`` and the plugin synchronisation share; both run it under the location lock.
    """
    wanted = set(template_ids)
    found: Dict[str, str] = {}
    for kind, model in (("global", Global_values), ("service", Services_settings)):
        for value in session.scalars(select(model.value).filter_by(setting_id="USE_TEMPLATE")):
            for layer in split_templates(value):
                if layer in wanted:
                    found.setdefault(layer, kind)
    return found


def template_owner(template: Templates) -> Optional[str]:
    """Who manages a template other than the web UI and the API, or None when they do.

    A plugin-owned template is re-seeded from the plugin's files: at every scheduler boot for a
    core plugin (``init_tables``), at every plugin sync for an external one. An edit or a delete
    was therefore accepted and then silently undone -- and an edited external template even kept
    its new name and ``method="ui"`` while its content reverted (measured, CAT-C2). A template
    another method wrote (``scheduler``, ``autoconf``) belongs to that source the same way.
    """
    if template.plugin_id:
        return f"plugin {template.plugin_id}"
    if template.method != "ui":
        return template.method
    return None


class DatabaseTemplatesMixin(DatabaseMixinBase):
    """Service template management."""

    def get_templates(self, plugin: Optional[str] = None) -> Dict[str, dict]:
        """Get templates."""
        with self._db_session() as session:
            query = select(
                Templates.id,
                Templates.plugin_id,
                Templates.name,
                Templates.method,
                Templates.creation_date,
                Templates.last_update,
            ).order_by(
                case(
                    (Templates.id == "low", 1),
                    (Templates.id == "medium", 2),
                    (Templates.id == "high", 3),
                    else_=4,
                ),
                Templates.name,
            )

            if plugin:
                query = query.filter_by(plugin_id=plugin)

            templates = {}
            for template in session.execute(query).all():
                templates[template.id] = {
                    "plugin_id": template.plugin_id,
                    "name": template.name,
                    "method": template.method,
                    "creation_date": template.creation_date,
                    "last_update": template.last_update,
                    "settings": {},
                    "configs": {},
                    "steps": [],
                }

                steps_settings = {}
                for setting in session.execute(
                    select(
                        Template_settings.setting_id,
                        Template_settings.step_id,
                        Template_settings.default,
                        Template_settings.suffix,
                    )
                    .filter_by(template_id=template.id)
                    .order_by(Template_settings.order)
                ):
                    key = f"{setting.setting_id}_{setting.suffix}" if setting.suffix else setting.setting_id
                    templates[template.id]["settings"][key] = self._empty_if_none(setting.default)

                    if setting.step_id:
                        if setting.step_id not in steps_settings:
                            steps_settings[setting.step_id] = []
                        steps_settings[setting.step_id].append(key)

                steps_configs = {}
                for config in session.execute(
                    select(
                        Template_custom_configs.step_id,
                        Template_custom_configs.type,
                        Template_custom_configs.name,
                        Template_custom_configs.data,
                    )
                    .filter_by(template_id=template.id)
                    .order_by(Template_custom_configs.order)
                ):
                    key = f"{config.type}/{config.name}.conf"
                    templates[template.id]["configs"][key] = config.data.decode("utf-8")

                    if config.step_id:
                        if config.step_id not in steps_configs:
                            steps_configs[config.step_id] = []
                        steps_configs[config.step_id].append(key)

                for step in session.execute(
                    select(Template_steps.id, Template_steps.title, Template_steps.subtitle).filter_by(template_id=template.id).order_by(Template_steps.id)
                ):
                    step_data = {
                        "title": step.title,
                        "subtitle": self._empty_if_none(step.subtitle),
                    }
                    if step.id in steps_settings:
                        step_data["settings"] = steps_settings[step.id]
                    if step.id in steps_configs:
                        step_data["configs"] = steps_configs[step.id]
                    templates[template.id]["steps"].append(step_data)

            return templates

    def get_template_details(self, template_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a template with full metadata for edition."""
        with self._db_session() as session:
            return self._template_details(session, template_id)

    def _template_details(self, session, template_id: str) -> Optional[Dict[str, Any]]:
        """``get_template_details`` on the caller's session, for a writer that already holds the lock."""
        template = session.scalars(select(Templates).filter_by(id=template_id).limit(1)).first()
        if not template:
            return None

        steps: List[Dict[str, Any]] = []
        step_lookup: Dict[int, Dict[str, Any]] = {}
        for step in session.execute(
            select(Template_steps.id, Template_steps.title, Template_steps.subtitle).filter_by(template_id=template_id).order_by(Template_steps.id)
        ):
            data = {
                "id": step.id,
                "title": step.title,
                "subtitle": self._empty_if_none(step.subtitle),
                "settings": [],
                "configs": [],
            }
            steps.append(data)
            step_lookup[step.id] = data

        settings_payload: List[Dict[str, Any]] = []
        for setting in session.execute(
            select(
                Template_settings.setting_id,
                Template_settings.step_id,
                Template_settings.default,
                Template_settings.suffix,
                Template_settings.order,
            )
            .filter_by(template_id=template_id)
            .order_by(Template_settings.order)
        ):
            key = f"{setting.setting_id}_{setting.suffix}" if setting.suffix else setting.setting_id
            payload = {
                "key": key,
                "setting_id": setting.setting_id,
                "suffix": setting.suffix or 0,
                "default": self._empty_if_none(setting.default),
                "step_id": setting.step_id,
                "order": setting.order,
            }
            settings_payload.append(payload)
            if setting.step_id in step_lookup:
                step_lookup[setting.step_id]["settings"].append(key)

        configs_payload: List[Dict[str, Any]] = []
        for config in session.execute(
            select(
                Template_custom_configs.type,
                Template_custom_configs.name,
                Template_custom_configs.step_id,
                Template_custom_configs.data,
                Template_custom_configs.order,
            )
            .filter_by(template_id=template_id)
            .order_by(Template_custom_configs.order)
        ):
            key = f"{config.type}/{config.name}.conf"
            payload = {
                "key": key,
                "type": config.type,
                "name": config.name,
                "step_id": config.step_id,
                "data": config.data.decode("utf-8", errors="replace"),
                "order": config.order,
            }
            configs_payload.append(payload)
            if config.step_id in step_lookup:
                step_lookup[config.step_id]["configs"].append(key)

        return {
            "id": template.id,
            "name": template.name,
            "plugin_id": template.plugin_id,
            "method": template.method,
            "creation_date": template.creation_date,
            "last_update": template.last_update,
            "steps": steps,
            "settings": settings_payload,
            "configs": configs_payload,
        }

    @staticmethod
    def _template_is_used(session, template_id: str) -> bool:
        """Whether any global value, service value or the setting's own default names the template.

        Membership in the ordered list, not equality, as in ``delete_template``. Drafts count and so
        does an id that has no row yet: a ``USE_TEMPLATE`` may name a template that is created later.
        """
        rows = (
            session.scalars(select(Global_values.value).filter_by(setting_id="USE_TEMPLATE")),
            session.scalars(select(Services_settings.value).filter_by(setting_id="USE_TEMPLATE")),
            session.scalars(select(Settings.default).filter_by(id="USE_TEMPLATE")),
        )
        return any(template_id in split_templates(value) for values in rows for value in values)

    def _template_location_conflict(self, session, template_id: str) -> str:
        """Refuse, before commit, a template whose rows make a service using it claim a taken path.

        The services inherit the template's settings, so the same check a settings save runs applies
        here: the generator's own expansion over the stored and the template-resolved config, read on
        this session once the template rows are flushed. A template nobody uses claims nothing.

        Inline settings can collide with each other with no attached resource involved (the template
        adds ``REDIRECT_FROM=/`` to a service that already proxies ``/``), a case the expansion never
        sees. ``inline_family_conflict`` covers it on the template-resolved config of each service
        that uses this template, so a dormant collision of a service that does not is never blamed
        on this edit.
        """
        if not self._template_is_used(session, template_id):
            return ""
        session.flush()
        pending = TransactionLocationConfig(self, session)
        if error := saved_location_conflict(self, session, pending) or self._template_inline_conflict(pending, template_id):
            session.rollback()
            self.logger.warning(error)
            return error
        return ""

    @staticmethod
    def _template_inline_conflict(pending: TransactionLocationConfig, template_id: str) -> str:
        """``inline_family_conflict`` on every service the edit can change.

        A layer reaches a service in exactly two ways (``get_config``): through the global list, which
        writes unprefixed keys that every service inherits unless it overrides them, whatever its own
        ``USE_TEMPLATE`` says (an empty or different list only changes which prefixed layers it adds);
        or through the service's own list, which writes ``<service>_`` keys. So a template in the
        global list affects every service, and one that is not affects the services that name it.
        The check runs on the resolved config, where an override has already won.
        """
        effective = pending.snapshots[1]
        multisite = effective.get("MULTISITE") == "yes"
        for_every_service = template_id in split_templates(effective.get("USE_TEMPLATE", ""))
        for server in config_servers(effective):
            if not (for_every_service or (multisite and template_id in split_templates(effective.get(f"{server}_USE_TEMPLATE", "")))):
                continue
            if error := inline_family_conflict(effective, server, scan_prefixes(server, multisite)):
                return error
        return ""

    def get_template_settings(self, template_id: str) -> Dict[str, Any]:
        """Merged settings of one or several templates.

        ``template_id`` is a raw ``USE_TEMPLATE`` value, so it may name several templates
        separated with spaces. They are applied in order and a later one overrides an earlier
        one (last-wins); a single id behaves exactly as it always did. Unknown ids contribute
        nothing -- use ``resolve_template_settings`` when you need to know about them.
        """
        return self.resolve_template_settings(template_id)[0]

    def resolve_template_settings(self, template_id: str) -> Tuple[Dict[str, Any], List[str]]:
        """``(merged_settings, unknown_ids)`` for a raw ``USE_TEMPLATE`` value.

        The unknown half exists because ``{}`` is ambiguous: a template that defines no
        settings and a template that does not exist return the same thing. With a single id a
        typo just meant "no template"; with a list it silently drops one layer out of N, so the
        callers that can report it (generation, the UI save, the API) need to be able to tell
        the two apart. Order in ``unknown_ids`` follows the declared order, so a caller can
        report the offending position.
        """
        template_ids = split_templates(template_id)
        if not template_ids:
            return {}, []

        with self._db_session() as session:
            # One query for every layer, then folded in DECLARED order below -- the query's own
            # row order groups by nothing in particular and must not be relied on for precedence.
            per_template: Dict[str, Dict[str, Any]] = {}
            for setting in session.execute(
                select(
                    Template_settings.template_id,
                    Template_settings.setting_id,
                    Template_settings.default,
                    Template_settings.suffix,
                )
                .filter(Template_settings.template_id.in_(set(template_ids)))
                .order_by(Template_settings.order)
            ):
                key = f"{setting.setting_id}_{setting.suffix}" if setting.suffix else setting.setting_id
                per_template.setdefault(setting.template_id, {})[key] = self._empty_if_none(setting.default)

            # A template row with no settings is still a KNOWN template: probe the table itself
            # rather than inferring existence from `per_template`, or an empty template would be
            # reported as a typo.
            known = {row.id for row in session.execute(select(Templates.id).filter(Templates.id.in_(set(template_ids))))}

        unknown = [template_id_ for template_id_ in template_ids if template_id_ not in known]
        return merge_template_settings(per_template, template_ids), unknown

    def unknown_template_layers(self, template_id: str) -> List[Tuple[int, str]]:
        """``[(1-based position, id)]`` for every layer of a ``USE_TEMPLATE`` value that does not exist.

        The save-path counterpart of the generator's warning. ``USE_TEMPLATE``'s regex is
        ``^.*$`` -- it has to be, the ids are user-created -- so a typo clears every lexical gate
        and is only noticed at generation time, where it silently drops ONE LAYER OF N. Callers
        that validate a submitted payload (the API routers) refuse it instead, naming the id and
        its position; generation still warns and continues, because refusing to generate over a
        typo would take a fleet down.

        Positions come from enumerating the DECLARED list, never ``list.index()``: a repeated
        unknown id would otherwise be blamed on its first occurrence twice.
        """
        template_ids = split_templates(template_id)
        if not template_ids:
            return []
        unknown = set(self.resolve_template_settings(template_id)[1])
        return [(position, layer) for position, layer in enumerate(template_ids, start=1) if layer in unknown]

    def _prepare_template_entities(
        self,
        session,
        template_id: str,
        settings: Dict[str, Any],
        steps: List[Dict[str, Any]],
        configs: Optional[List[Dict[str, Any]]],
    ) -> Tuple[Optional[str], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Validate the incoming template payload and prepare ORM-ready entity dictionaries."""

        if not steps:
            return "A template must contain at least one step", [], [], []

        normalized_settings: Dict[str, str] = {}
        for raw_key, raw_value in settings.items():
            if not isinstance(raw_key, str) or not raw_key.strip():
                return "Template settings keys must be non-empty strings", [], [], []
            normalized_settings[raw_key.strip()] = "" if raw_value is None else str(raw_value)

        step_entities: List[Dict[str, Any]] = []
        step_assignments: Dict[str, int] = {}
        ordered_setting_keys: List[str] = []
        config_step_map: Dict[str, int] = {}

        for index, step in enumerate(steps, start=1):
            title = str(step.get("title", "")).strip()
            if not title:
                return f"Step {index} must have a title", [], [], []

            subtitle_value = step.get("subtitle")
            subtitle = None
            if subtitle_value is not None:
                subtitle = str(subtitle_value).strip() or None

            step_entities.append(
                {
                    "id": index,
                    "template_id": template_id,
                    "title": title,
                    "subtitle": subtitle,
                }
            )

            step_settings = step.get("settings") or []
            if not isinstance(step_settings, list):
                return f"Step {index} settings must be a list", [], [], []

            for setting_ref_raw in step_settings:
                if not isinstance(setting_ref_raw, str):
                    return (
                        f"Step {index} contains an invalid setting reference",
                        [],
                        [],
                        [],
                    )
                setting_ref = setting_ref_raw.strip()
                if setting_ref not in normalized_settings:
                    return (
                        f"Step {index} references unknown setting {setting_ref}",
                        [],
                        [],
                        [],
                    )
                if setting_ref in step_assignments:
                    return (
                        f"Setting {setting_ref} is assigned to multiple steps",
                        [],
                        [],
                        [],
                    )
                step_assignments[setting_ref] = index
                ordered_setting_keys.append(setting_ref)

            step_configs = step.get("configs") or []
            if step_configs is None:
                step_configs = []
            if not isinstance(step_configs, list):
                return f"Step {index} configs must be a list", [], [], []

            for config_ref_raw in step_configs:
                if not isinstance(config_ref_raw, str):
                    return (
                        f"Step {index} contains an invalid config reference",
                        [],
                        [],
                        [],
                    )
                normalized_ref = self._normalize_template_config_reference(config_ref_raw)
                if not normalized_ref:
                    return (
                        f"Step {index} contains an invalid config reference",
                        [],
                        [],
                        [],
                    )
                if normalized_ref in config_step_map:
                    return (
                        f"Config {normalized_ref} is assigned to multiple steps",
                        [],
                        [],
                        [],
                    )
                config_step_map[normalized_ref] = index

        missing_settings = [key for key in normalized_settings.keys() if key not in step_assignments]
        if missing_settings:
            return (
                f"Settings {', '.join(missing_settings)} are not assigned to any step",
                [],
                [],
                [],
            )

        base_setting_ids: Set[str] = set()
        setting_entities: List[Dict[str, Any]] = []
        for order, setting_key in enumerate(ordered_setting_keys, start=1):
            setting_id, suffix = self._split_setting_key(setting_key)
            if setting_id in self.RESTRICTED_TEMPLATE_SETTINGS:
                return f"Setting {setting_id} cannot be part of a template", [], [], []
            base_setting_ids.add(setting_id)
            setting_entities.append(
                {
                    "template_id": template_id,
                    "setting_id": setting_id,
                    "suffix": suffix,
                    "step_id": step_assignments[setting_key],
                    "default": self._empty_if_none(normalized_settings[setting_key]),
                    "order": order,
                }
            )

        if base_setting_ids:
            setting_meta = {
                row[0]: (row[1], row[2], row[3], row[4])
                for row in session.execute(
                    select(
                        Settings.id,
                        Settings.type,
                        Settings.separator,
                        Settings.case_insensitive,
                        Settings.context,
                    ).filter(Settings.id.in_(base_setting_ids))
                )
            }
            missing_base_ids = sorted(base_setting_ids - set(setting_meta))
            if missing_base_ids:
                return f"Unknown settings: {', '.join(missing_base_ids)}", [], [], []
            select_options: Dict[str, List[str]] = {}
            for row in session.execute(select(Selects.setting_id, Selects.value).filter(Selects.setting_id.in_(base_setting_ids)).order_by(Selects.order)):
                select_options.setdefault(row.setting_id, []).append(row.value or "")
            for row in session.execute(
                select(Multiselects.setting_id, Multiselects.value).filter(Multiselects.setting_id.in_(base_setting_ids)).order_by(Multiselects.order)
            ):
                select_options.setdefault(row.setting_id, []).append(row.value or "")
            # Canonicalize defaults to their stored form (boolean aliases -> yes/no,
            # size/duration -> NGINX unit form, list items trimmed, select casefolded when
            # opt-in), like every other settings ingestion boundary, so template defaults
            # are stored canonical.
            for entity in setting_entities:
                meta = setting_meta.get(entity["setting_id"])
                if not meta:
                    continue
                stype, separator, case_insensitive, context = meta
                success, err = self.is_valid_setting(
                    f"{entity['setting_id']}_{entity['suffix']}" if entity["suffix"] else entity["setting_id"],
                    value=entity["default"],
                    multisite=context == "multisite",
                    session=session,
                )
                if not success:
                    return f"Invalid value for setting {entity['setting_id']}: {err}", [], [], []
                entity["default"] = canonicalize_setting_value(
                    stype,
                    entity["default"],
                    separator,
                    select_options.get(entity["setting_id"], []),
                    case_insensitive,
                )

        semantic_config = {
            f"{entity['setting_id']}_{entity['suffix']}" if entity["suffix"] else entity["setting_id"]: entity["default"] for entity in setting_entities
        }
        if any(isinstance(value, str) and "@" in value and (kind_for_key(key) or is_rule_key(key)) for key, value in semantic_config.items()):
            try:
                # A savepoint: a plain rollback would end the transaction that holds the location lock.
                with savepoint_scope(session):
                    group_index = self._get_resource_group_index(session)
            except (ProgrammingError, OperationalError) as exc:
                # A refused lock goes to the refusal boundary of the writer, not into a log line: the transaction may be gone.
                if lock_refused(exc) or transaction_lost(exc):
                    raise
                self.logger.warning(f"Could not load resource groups while validating template: {exc}")
                group_index = {}
            if error := validate_resource_group_refs(semantic_config, group_index):
                self.logger.warning(error)
                return error, [], [], []

        configs = configs or []
        config_map: Dict[str, Tuple[Dict[str, Any], int]] = {}
        for index, config in enumerate(configs):
            if not isinstance(config, dict):
                return "Config entries must be objects", [], [], []
            raw_type = str(config.get("type", "")).strip()
            normalized_type = raw_type.replace("-", "_").lower()
            raw_name = str(config.get("name", "")).strip()
            normalized_ref = self._normalize_template_config_reference(f"{normalized_type}/{raw_name}")
            if not normalized_ref:
                return f"Invalid config definition at index {index + 1}", [], [], []
            ref = normalized_ref
            if ref in config_map:
                return f"Duplicate config {ref}", [], [], []
            data_raw = config.get("data", "")
            data_str = data_raw if isinstance(data_raw, str) else str(data_raw)
            cfg_type, cfg_name_conf = ref.split("/", 1)
            cfg_name = cfg_name_conf.replace(".conf", "")
            config_map[ref] = (
                config | {"type": cfg_type, "name": cfg_name, "data": data_str},
                index,
            )

        for ref in config_step_map:
            if ref not in config_map:
                return f"Step references unknown config {ref}", [], [], []

        for ref in config_map:
            if ref not in config_step_map:
                return f"Config {ref} is not assigned to any step", [], [], []

        ordered_configs: List[Tuple[int, int, str]] = []
        for ref, (config, original_index) in config_map.items():
            provided_order = config.get("order")
            sort_key = provided_order if isinstance(provided_order, int) else original_index
            ordered_configs.append((sort_key, original_index, ref))

        ordered_configs.sort()

        config_entities: List[Dict[str, Any]] = []
        for order, (_, _, ref) in enumerate(ordered_configs, start=1):
            config, _ = config_map[ref]
            data_bytes = config["data"].encode("utf-8")
            checksum = bytes_hash(data_bytes, algorithm="sha256")
            cfg_type, cfg_name_conf = ref.split("/", 1)
            cfg_name = cfg_name_conf.replace(".conf", "")
            config_entities.append(
                {
                    "template_id": template_id,
                    "step_id": config_step_map[ref],
                    "type": cfg_type,
                    "name": cfg_name,
                    "data": data_bytes,
                    "checksum": checksum,
                    "order": order,
                }
            )

        return None, step_entities, setting_entities, config_entities

    @refuses_on_lock_loss
    def create_template(
        self,
        template_id: str,
        *,
        plugin_id: Optional[str] = None,
        name: str,
        settings: Dict[str, Any],
        steps: List[Dict[str, Any]],
        configs: Optional[List[Dict[str, Any]]] = None,
        method: str = "ui",
    ) -> str:
        """Create a new template."""

        # Under the location lock: the template's @group references are validated here and must
        # still hold at commit, so no group delete or entry rewrite may interleave.
        with location_write_session(self) as (session, lock_error):
            if lock_error:
                return lock_error

            template_id = template_id.strip()
            if not template_id:
                return "Template id is required"
            if not TEMPLATE_ID_RX.fullmatch(template_id):
                return TEMPLATE_ID_RULE

            normalized_name = name.strip()
            if not normalized_name:
                return "Template name cannot be empty"
            if method not in METHODS_ENUM.enums:
                return f"Invalid template method, expected one of {', '.join(METHODS_ENUM.enums)}"

            normalized_plugin = None
            if isinstance(plugin_id, str):
                normalized_value = plugin_id.strip()
                normalized_plugin = normalized_value or None

            if session.execute(select(Templates.id).filter_by(id=template_id).limit(1)).first():
                return f"Template {template_id} already exists"

            if session.execute(select(Templates.id).filter(Templates.name == normalized_name).limit(1)).first():
                return f"Template name {normalized_name} already exists"

            if normalized_plugin:
                if session.execute(select(Plugins.id).filter_by(id=normalized_plugin).limit(1)).first() is None:
                    return f"Plugin {normalized_plugin} does not exist"

            error, step_entities, setting_entities, config_entities = self._prepare_template_entities(session, template_id, settings, steps, configs)
            if error:
                return error

            current_time = datetime.now().astimezone()
            session.add(
                Templates(
                    id=template_id,
                    plugin_id=normalized_plugin,
                    name=normalized_name,
                    method=method or "ui",
                    creation_date=current_time,
                    last_update=current_time,
                )
            )

            for step in step_entities:
                session.add(Template_steps(**step))

            for setting in setting_entities:
                session.add(Template_settings(**setting))

            for config_row in config_entities:
                config_row["type"] = config_row["type"].strip().replace("-", "_").lower()
                session.add(Template_custom_configs(**config_row))

            try:
                if error := self._template_location_conflict(session, template_id):
                    return error
                session.commit()
            except BaseException as e:
                if lock_refused(e):
                    raise
                return f"An error occurred while creating template {template_id}.\n{e}"

        return ""

    @refuses_on_lock_loss
    def update_template(
        self,
        template_id: str,
        *,
        plugin_id: Optional[str] = None,
        name: Optional[str] = None,
        settings: Optional[Dict[str, Any]] = None,
        steps: Optional[List[Dict[str, Any]]] = None,
        configs: Optional[List[Dict[str, Any]]] = None,
        method: str = "ui",
    ) -> str:
        """Update an existing template.

        ``method`` is who is asking, as in ``create_template``. Only the web UI and the API (``ui``)
        may change a ``ui`` template, and a template another method wrote only that method: the
        URL-install job (``scheduler``) updates the templates it installed. A plugin-owned template
        is refused to everyone.
        """

        # Same lock as create_template, for the same reason.
        with location_write_session(self) as (session, lock_error):
            if lock_error:
                return lock_error

            template = session.scalars(select(Templates).filter_by(id=template_id).limit(1)).first()
            if template is None:
                return "Template not found"

            if (owner := template_owner(template) or "ui") != method:
                return f"Template {template_id} is managed by {owner} and cannot be changed"

            # What an omitted settings, steps or configs argument keeps is read here, under the lock:
            # read before it, a concurrent edit of this template was overwritten with the older rows.
            current_details = self._template_details(session, template_id) or {}
            current_settings = {item["key"]: item.get("default", "") for item in current_details.get("settings", [])}
            current_steps = [
                {
                    "title": step.get("title", ""),
                    "subtitle": step.get("subtitle"),
                    "settings": step.get("settings", []),
                    "configs": step.get("configs", []),
                }
                for step in current_details.get("steps", [])
            ]
            current_configs = [
                {
                    "type": cfg.get("type", ""),
                    "name": cfg.get("name", ""),
                    "data": cfg.get("data", ""),
                    "order": cfg.get("order"),
                }
                for cfg in current_details.get("configs", [])
            ]

            effective_settings = settings if settings is not None else current_settings
            effective_steps = steps if steps is not None else current_steps
            effective_configs = configs if configs is not None else current_configs

            if plugin_id is not None:
                normalized_plugin = None
                if isinstance(plugin_id, str):
                    normalized_value = plugin_id.strip()
                    normalized_plugin = normalized_value or None
                else:
                    normalized_plugin = str(plugin_id) or None

                if normalized_plugin != template.plugin_id:
                    if normalized_plugin and session.execute(select(Plugins.id).filter_by(id=normalized_plugin).limit(1)).first() is None:
                        return f"Plugin {normalized_plugin} does not exist"
                    template.plugin_id = normalized_plugin

            if name is not None:
                normalized_name = name.strip()
                if not normalized_name:
                    return "Template name cannot be empty"
                conflict = session.execute(select(Templates.id).filter(Templates.name == normalized_name, Templates.id != template_id).limit(1)).first()
                if conflict:
                    return f"Template name {normalized_name} already exists"

                template.name = normalized_name

            template.last_update = datetime.now().astimezone()

            error, step_entities, setting_entities, config_entities = self._prepare_template_entities(
                session,
                template_id,
                effective_settings,
                effective_steps,
                effective_configs,
            )
            if error:
                return error

            session.execute(delete(Template_custom_configs).filter_by(template_id=template_id).execution_options(synchronize_session=False))
            session.execute(delete(Template_settings).filter_by(template_id=template_id).execution_options(synchronize_session=False))
            session.execute(delete(Template_steps).filter_by(template_id=template_id).execution_options(synchronize_session=False))

            for step in step_entities:
                session.add(Template_steps(**step))

            for setting in setting_entities:
                session.add(Template_settings(**setting))

            for config_row in config_entities:
                config_row["type"] = config_row["type"].strip().replace("-", "_").lower()
                session.add(Template_custom_configs(**config_row))

            # The timestamp must move with the flag -- see the note in config_save.py: the
            # scheduler and the job that acknowledges a change both key off it.
            session.execute(
                update(Plugins)
                .filter(Plugins.id.in_(set(plugin.id for plugin in session.execute(select(Plugins.id)).all())))
                .values({Plugins.config_changed: True, Plugins.last_config_change: datetime.now().astimezone()})
                .execution_options(synchronize_session=False)
            )

            with tolerate_old_schema(session):
                metadata = session.get(Metadata, 1)
                if metadata is not None:
                    metadata.custom_configs_changed = True
                    metadata.last_custom_configs_change = datetime.now().astimezone()

            try:
                if error := self._template_location_conflict(session, template_id):
                    return error
                session.commit()
            except BaseException as e:
                if lock_refused(e):
                    raise
                return f"An error occurred while updating template {template_id}.\n{e}"

        return ""

    @refuses_on_lock_loss
    def delete_template(self, template_id: str) -> str:
        """Delete a template when it is not referenced by any configuration."""

        # Under the location lock, like the settings save that can start using the template.
        with location_write_session(self) as (session, lock_error):
            if lock_error:
                return lock_error

            template = session.scalars(select(Templates).filter_by(id=template_id).limit(1)).first()
            if template is None:
                return "Template not found"

            # Plugin-owned only: the plugin re-seeds it, so the delete would not stick. A template
            # another method wrote is left to that method -- the URL-install job removes its own.
            if template.plugin_id:
                return f"Template {template_id} is managed by plugin {template.plugin_id} and cannot be deleted"

            # Membership, not equality (see `template_references`): a service on "low high" does not match the literal "low".
            match template_references(session, [template_id]).get(template_id):
                case "global":
                    return "Template is currently used by the global settings"
                case "service":
                    return "Template is currently used by a service"

            session.delete(template)
            # The timestamp must move with the flag -- see the note in config_save.py: the
            # scheduler and the job that acknowledges a change both key off it.
            session.execute(
                update(Plugins)
                .filter(Plugins.id.in_(set(plugin.id for plugin in session.execute(select(Plugins.id)).all())))
                .values({Plugins.config_changed: True, Plugins.last_config_change: datetime.now().astimezone()})
                .execution_options(synchronize_session=False)
            )

            with tolerate_old_schema(session):
                metadata = session.get(Metadata, 1)
                if metadata is not None:
                    metadata.custom_configs_changed = True
                    metadata.last_custom_configs_change = datetime.now().astimezone()

            try:
                session.commit()
            except BaseException as e:
                if lock_refused(e):
                    raise
                return f"An error occurred while deleting template {template_id}.\n{e}"

        return ""
