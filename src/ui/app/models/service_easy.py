"""What the Easy mode of a service page shows: the steps of the service's templates, and where each value comes from.

Easy is the guided view of a service. It is built from the ``steps`` of the templates in the service's ``USE_TEMPLATE`` list and
reads the values the page already holds (``config``, the service with its methods). It adds no storage: an edit is saved as an
ordinary service override through the page's normal save, and "Reset to template" is that same save with the value the layers
give (a value equal to the one the layers give is not stored as an override, see ``config_save._is_default_value``).

THE RULE FOR SEVERAL TEMPLATES lives in ``layer_value`` and nowhere else (product-owner card BW-2615 is still open on it, so it
has to stay one function): layers apply in ladder order and the LAST one that sets a setting wins; a value the administrator set by
hand on the service (a row of the service itself) wins over every layer. The picker shows the steps of one template at a time; a
setting that two templates both set is shown in each, with who wins. Only this module decides who wins: the template and the
script read its answer.
"""

from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

from regex import search

from common_utils import split_templates  # type: ignore

from app.html_pattern import checks_bare_regex
from app.utils import is_editable_method

# The page owns these: a template may carry them, Easy must never offer them.
PAGE_KEYS: FrozenSet[str] = frozenset({"SERVER_NAME", "USE_TEMPLATE", "IS_DRAFT"})

REASON_NO_TEMPLATE = "no_template"
REASON_NO_STEPS = "no_steps"


def ladder(value: Any, templates: Dict[str, Dict[str, Any]]) -> List[str]:
    """The service's template layers in ladder order, one entry per template, the template known to the catalog only.

    A template listed twice applies at its LAST position (``a b a`` puts ``a`` on top of ``b``), so that is the one kept.
    """
    known = [template_id for template_id in split_templates(value) if template_id in templates]
    return [template_id for index, template_id in enumerate(known) if template_id not in known[index + 1 :]]  # noqa: E203


def layer_value(layers: Iterable[str], templates: Dict[str, Dict[str, Any]], key: str) -> Optional[Tuple[str, str]]:
    """THE RULE: ``(template id, value)`` of the layer that wins for ``key``, or None when no layer sets it. The last layer wins."""
    winner: Optional[Tuple[str, str]] = None
    for template_id in layers:
        settings = templates.get(template_id, {}).get("settings") or {}
        if key in settings:
            winner = (template_id, str(settings[key]))
    return winner


def layers_setting(layers: Iterable[str], templates: Dict[str, Dict[str, Any]], key: str) -> List[Tuple[str, str]]:
    """Every layer that sets ``key``, in ladder order (the last one is ``layer_value``)."""
    return [(template_id, str(settings[key])) for template_id in layers if key in (settings := templates.get(template_id, {}).get("settings") or {})]


def _definition(settings: Dict[str, Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
    """The plugin setting behind a key; a numbered key (``REVERSE_PROXY_HOST_1``) is read through its base."""
    found = settings.get(key)
    if found is None and search(r"_\d+$", key):
        found = settings.get(key.rsplit("_", 1)[0])
    return found


def _tag(field: Dict[str, Any], template_id: str, names: Dict[str, str]) -> Dict[str, Any]:
    """The provenance badge a field carries in the view of ``template_id`` when the administrator has NOT changed it.

    ``set``: only this template sets it. ``wins``: this template sets it and wins over the ones listed. ``later``: this template
    sets it but a later layer wins (``by`` is that layer). ``other``: this template lists it in a step without setting it, another
    layer does. ``default``: no layer sets it.
    """
    layers = [item for item in field["layers"] if item["id"] != template_id]
    sets_here = any(item["id"] == template_id for item in field["layers"])
    if not field["layers"]:
        return {"kind": "default", "names": []}
    if not sets_here:
        return {"kind": "other", "names": [names[field["winner"]]]}
    if not layers:
        return {"kind": "set", "names": [names[template_id]]}
    if field["winner"] == template_id:
        return {"kind": "wins", "names": [names[item["id"]] for item in layers]}
    return {"kind": "later", "names": [names[field["winner"]]]}


def _field(key: str, definition: Dict[str, Any], config: Dict[str, Any], layers: List[str], templates: Dict[str, Any], read_only: bool) -> Dict[str, Any]:
    entry = config.get(key) or {}
    layer = layer_value(layers, templates, key)
    base = layer[1] if layer else str(definition.get("default", ""))
    value = str(entry.get("value", base)) if entry else base
    method = entry.get("method", "default")
    # A row of the service itself: any method but "default" on a value the service owns (a global value is not an override).
    own = bool(entry) and method != "default" and not entry.get("global")
    field_type = definition.get("type", "text")
    return {
        "key": key,
        "label": definition.get("label", key),
        "help": definition.get("help", ""),
        "type": field_type,
        "options": list(definition.get("select") or []),
        "separator": definition.get("separator", " "),
        "regex": definition.get("regex", "") if checks_bare_regex(key) else "",
        "value": value,
        "base": base,
        "winner": layer[0] if layer else None,
        "layers": [{"id": template_id, "value": layer_set} for template_id, layer_set in layers_setting(layers, templates, key)],
        "own": own,
        "changed": bool(layer) and own and value != base,
        # Whether "Reset to template" has a meaning: some layer sets it, and the value on screen is the service's own or the
        # layers' (a value that comes from somewhere else, say the global settings, is not the service's to reset).
        "resettable": bool(layer) and (own or value == base),
        "method": method,
        # The page's own rule for a locked field (models/plugin_setting_field.html): not editable by the UI and not inherited.
        "locked": read_only or (not is_editable_method(method, allow_default=True) and not entry.get("global")),
        # A file setting is a whole document: it has its own editor in Compose and Raw.
        "file": field_type == "file",
    }


def easy_context(
    config: Dict[str, Dict[str, Any]],
    templates: Dict[str, Dict[str, Any]],
    settings: Dict[str, Dict[str, Any]],
    *,
    skip: Iterable[str] = (),
    read_only: bool = False,
) -> Dict[str, Any]:
    """Everything the Easy pane renders, or the reason it cannot be offered.

    ``config`` is the service as ``API_CLIENT.get_service(full=True, methods=True)`` returns it, ``templates`` the template catalog
    (``API_CLIENT.get_templates()``), ``settings`` the plugin settings definitions. ``skip`` is what the page owns and Easy must
    not offer (the blacklisted settings and the control keys).

    ``available`` is False when the service has no template, or when none of its templates has a step to show; ``reason`` then names
    which. Otherwise ``templates`` lists the templates that have steps, in ladder order, each with its ``steps``; a step lists
    ``fields`` (key plus the badge that field carries in that template's view) and ``configs`` (custom configs the step carries,
    which Easy does not edit). A template's own settings that none of its steps lists are shown last as one more step (``free``).
    """
    refused = PAGE_KEYS | frozenset(skip)
    layers = ladder(config.get("USE_TEMPLATE", {}).get("value", ""), templates)
    if not layers:
        return {"available": False, "reason": REASON_NO_TEMPLATE, "templates": [], "fields": {}, "initial": ""}

    names = {template_id: str(templates[template_id].get("name") or template_id) for template_id in layers}
    fields: Dict[str, Dict[str, Any]] = {}

    def field_of(key: str) -> Optional[Dict[str, Any]]:
        if key in refused:
            return None
        if key not in fields:
            definition = _definition(settings, key)
            if definition is None:
                return None
            fields[key] = _field(key, definition, config, layers, templates, read_only)
        return fields[key]

    shown: List[Dict[str, Any]] = []
    for template_id in layers:
        data = templates[template_id]
        steps: List[Dict[str, Any]] = []
        listed = set()
        for index, step in enumerate(data.get("steps") or []):
            keys = list(dict.fromkeys(step.get("settings") or []))
            listed.update(keys)
            rows = []
            for key in keys:
                field = field_of(key)
                if field is not None:
                    rows.append({"key": key, "tag": _tag(field, template_id, names)})
            configs = list(step.get("configs") or [])
            if rows or configs:
                steps.append(
                    {"index": index, "free": False, "title": step.get("title", ""), "subtitle": step.get("subtitle", ""), "fields": rows, "configs": configs}
                )
        free_rows = []
        for key in (data.get("settings") or {}).keys():
            if key in listed:
                continue
            field = field_of(key)
            if field is not None:
                free_rows.append({"key": key, "tag": _tag(field, template_id, names)})
        if free_rows and steps:
            steps.append({"index": len(data.get("steps") or []), "free": True, "title": "", "subtitle": "", "fields": free_rows, "configs": []})
        if steps:
            shown.append(
                {"id": template_id, "name": names[template_id], "dom_id": data.get("dom_id", template_id), "plugin_id": data.get("plugin_id"), "steps": steps}
            )

    if not shown:
        return {"available": False, "reason": REASON_NO_STEPS, "templates": [], "fields": {}, "initial": ""}
    return {"available": True, "reason": "", "templates": shown, "fields": fields, "initial": shown[0]["id"], "read_only": read_only}
