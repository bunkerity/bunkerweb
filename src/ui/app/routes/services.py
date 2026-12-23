import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import escape
from io import BytesIO, StringIO
from functools import lru_cache
from itertools import chain
from json import dumps, loads
from os import getenv
from time import time
from types import SimpleNamespace
from typing import Any, Collection, Dict, List, Optional, Set, Tuple
from flask import Blueprint, Response, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import login_required
from regex import search, sub

from common_utils import split_templates  # type: ignore
from default_server import (  # type: ignore
    DEFAULT_SERVER_ID,
    DEFAULT_SERVER_PLUGINS,
    DEFAULT_SERVER_RESERVED_MESSAGE,
    DEFAULT_SERVER_SERVER_TYPE_MESSAGE,
    DEFAULT_SERVER_STREAM_PORTS_SETTING,
    DEFAULT_SERVER_STREAM_SSL_PORTS_SETTING,
    default_server_stream_refusal,
    is_default_server,
    is_reserved_default_server,
)
from ports import collect_ports  # type: ignore
from service_classification import MODE_REDIRECT_ONLY, MODE_STANDARD, SERVICE_MODE_SETTING  # type: ignore

from app.dependencies import API_CLIENT, BW_CONFIG, CORE_PLUGINS_PATH, DATA
from app.api_client import ApiClientError, ApiUnavailableError
from app.i18n import plugin_text, translated
from app.models.config import is_service_exists_refusal, original_name_missing
from app.models.plugin_activation import is_plugin_active_for_service
from app.models.secret_settings import redact_secrets, restore_secrets, secret_setting_names
from app.models.save_scope import control_keys, restore_unowned_settings, templates_unchanged
from app.models.service_easy import easy_context
from app.models.service_new import create_service_sequence, finish_tab, layers_in_catalog, parse_request as parse_new_service, wizard_data
from app.raw_drafts import (
    RAW_DRAFT_SETTINGS,
    RAW_PRESENT_SETTINGS,
    STRUCTURAL_SETTINGS,
    REDACTED_ENV_PREFIX,
    RawDraftSettingsError,
    draft_edits_discarded,
    draft_state_changes,
    drafted_settings,
    env_setting_line,
    existing_draft_keys,
    freeze_draft_edits,
    locked_draft_change,
    metadata_raw_only,
    parse_raw_draft_settings,
)
from app.models.service_attachments import (
    attached_ids,
    failed_families,
    get_service_attachments,
    resource_conflict_context,
    template_overlap_context,
)

from app.routes.configs import EXPORT_FORMAT_VERSION, apply_imported_configs, flash_import_results, parse_configs_export
from app.routes.utils import (
    CUSTOM_CONF_RX,
    cors_required,
    extract_file_setting_names,
    flash_from_task,
    handle_error,
    mask_secrets,
    mask_template,
    parse_search_panes_dict,
    reset_cleared_settings,
    secret_ids,
    verify_data_in_form,
    wait_applying,
    submit_config_task,
)
from app.utils import (
    LOGGER,
    csv_safe,
    csv_writer,
    _SYNTHESIZED_ALWAYS_ON,
    flash,
    can_delete_service,
    get_activation_map,
    get_blacklisted_settings,
    is_editable_method,
    is_readonly_request,
    is_ui_api_method,
    plugin_settings_body,
    plugin_settings_body_script,
)

services = Blueprint("services", __name__)

# The templates BunkerWeb ships; each has a name and a description in the catalog (`templates.name.<id>`).
CORE_TEMPLATES = ("low", "medium", "high", "api")

ZIP_ALLOWED_MEMBERS = frozenset({"services_export.env", "configs_export.json"})
ZIP_MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024  # 20 MB aggregate cap guards against zip bombs.

# Settings that identify THIS service's own certificate/domain, so cloning must never carry them
# onto the new one (QA-UI N-M3): SELF_SIGNED_SSL_SUBJ is a literal `/CN=.../` string, not derived
# from the clone's own SERVER_NAME, so copying it verbatim baked the SOURCE's domain into the
# clone's self-signed cert. CUSTOM_SSL_CERT(_DATA)/CUSTOM_SSL_KEY(_DATA) are the source's actual
# certificate/private key (a path or the file content) -- copying those would serve the clone
# under a hostname the certificate was never issued for, sharing the same private key besides.
CLONE_EXCLUDED_SETTINGS = frozenset(
    {
        "SERVER_NAME",
        "OLD_SERVER_NAME",
        "IS_DRAFT",
        "USE_UI",
        "SELF_SIGNED_SSL_SUBJ",
        "CUSTOM_SSL_CERT",
        "CUSTOM_SSL_KEY",
        "CUSTOM_SSL_CERT_DATA",
        "CUSTOM_SSL_KEY_DATA",
    }
)


def _submit_service_task(task, *args, **kwargs):
    """`submit_config_task`, plus: a task that raises does not leave `CONFIG_CHANGED` set.

    `submit_config_task` already flashes the error and clears the loading state, but `main.py` reads a set
    `CONFIG_CHANGED` as "The last changes have been applied successfully." on the next page, which
    announced a failed service operation as applied.
    """

    def failed(done):
        if done.cancelled() or done.exception():
            DATA.update({"CONFIG_CHANGED": False})

    future = submit_config_task(task, *args, **kwargs)
    future.add_done_callback(failed)
    return future


def config_token_before_save() -> Tuple[Optional[str], Optional[Any]]:
    """``(token, None)``, or ``(None, response)`` when the token cannot be read and the save must not start.

    Called by a POST handler before its first read of the configuration: the save is refused as stale when another change
    landed after this token, instead of overwriting it from the snapshot the handler builds next.
    """
    try:
        return API_CLIENT.get_config_token(), None
    except (ApiClientError, ApiUnavailableError):
        return None, handle_error(translated("services.flash.could_not_fetch_services_configuration") or "Could not fetch services configuration.", "services")


def refuse_edit_without_original_name(service: str, variables: Dict[str, str]) -> Optional[Any]:
    """The refusal response for an edit that does not say which service it edits, ``None`` otherwise.

    Said before anything is queued: ``update_service`` could only refuse it after reading the configuration, and every write of the request
    would be keyed on a name that does not exist.
    """
    if service != "new" and not variables.get("OLD_SERVER_NAME", "").split():
        return handle_error(original_name_missing(), "services")
    return None


def _configs_list_to_dict(configs_list):
    result = {}
    for c in configs_list:
        sid = c.get("service") or None
        sid = None if sid in ("global", "") else sid
        key = (f"{sid}_" if sid else "") + f"{c['type']}_{c['name']}"
        entry = dict(c)
        entry["service_id"] = sid
        entry.pop("service", None)
        if "data" in entry and isinstance(entry["data"], str):
            entry["data"] = entry["data"].encode("utf-8")
        result[key] = entry
    return result


def parse_services_export(content: str, file_settings: Collection[str] = frozenset()) -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    """Read back what `services_service_export` writes: one `<service>_<SETTING>=<value>` entry per line, except that the value of
    a ``file`` setting (``file_settings``) runs on over the next lines, up to the next entry or comment."""
    services_map: Dict[str, Dict[str, str]] = {}
    errors: List[str] = []
    lines = content.splitlines()

    # A service name may hold `_`: the `<service>_SERVER_NAME` lines say where each name ends. Longest first, `my` before `my_app`.
    names = set()
    for line in lines:
        key, separator, value = line.strip().partition("_SERVER_NAME=")
        if separator and value.split()[:1] == [key]:
            names.add(key)
    ordered = sorted(names, key=len, reverse=True)

    def split(line: str) -> Optional[Tuple[str, str, str]]:
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or "_" not in key:
            return None
        service_id = next((name for name in ordered if key.startswith(f"{name}_")), key.split("_", 1)[0])
        setting = key[len(service_id) + 1 :]
        return (service_id, setting, value) if service_id and setting else None

    block: Optional[Tuple[str, str, List[str]]] = None  # the file value being read: service, setting, lines

    def close_block() -> None:
        nonlocal block
        if block:
            service_id, setting, values = block
            text = "\n".join(values).strip()
            # The empty line after the value is its own final newline (PEM), or the separator between two services: both harmless.
            services_map[service_id][setting] = text + "\n" if text and values[-1] == "" else text
            block = None

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        entry = None if line.startswith("#") else split(line)
        if block:
            # Only an entry or a comment ends the value: base64 has no `_`, so none of its lines reads as `<service>_<SETTING>=`.
            if not line.startswith("#") and not entry:
                block[2].append(line)
                continue
            close_block()
        if not line or line.startswith("#"):
            continue
        if not entry:
            if "=" not in line:
                errors.append(f"Line {line_number} is not a valid key/value pair.")
            elif "_" not in line.split("=", 1)[0]:
                errors.append(f"Line {line_number} is missing a service prefix.")
            else:
                errors.append(f"Line {line_number} has an invalid key: {line.split('=', 1)[0].strip()}.")
            continue
        service_id, setting, value = entry
        services_map.setdefault(service_id, {})[setting] = value.strip()
        if sub(r"_\d+$", "", setting) in file_settings:
            block = (service_id, setting, [value.strip()])
    close_block()

    return services_map, errors


@services.route("/services", methods=["GET"])
@login_required
def services_page():
    try:
        services_list = API_CLIENT.get_services(with_drafts=True)
    except (ApiClientError, ApiUnavailableError):
        flash(translated("services.flash.could_not_fetch_services_api") or "Could not fetch services from the API.", "error")
        services_list = []

    services_with_configs: List[str] = []
    try:
        api_configs = API_CLIENT.get_configs(with_drafts=True, with_data=False)
    except (ApiClientError, ApiUnavailableError):
        flash(translated("services.flash.could_not_fetch_custom_configurations_api") or "Could not fetch custom configurations from the API.", "error")
        api_configs = []

    seen_service_ids = set()
    for config in api_configs:
        service_id = config.get("service") or None
        if service_id in ("global", ""):
            service_id = None
        if not service_id:
            continue
        if config.get("template") or not is_editable_method(config.get("method")):
            continue
        seen_service_ids.add(service_id)
    services_with_configs = sorted(seen_service_ids)

    # The reserved default server is a multisite-only feature (PO ruling 2026-09-06). The API hides
    # its row in single-site mode, so there is nothing to pin here -- one sentence saying why is what
    # replaces it, rather than leaving the operator to wonder where the page went. Defaults to
    # "multisite" when the API cannot answer: a wrong explainer is worse than none.
    try:
        single_site = BW_CONFIG.get_config(global_only=True, methods=False, filtered_settings=("MULTISITE",)).get("MULTISITE") != "yes"
    except Exception:  # nosec B110 - the page renders without the notice rather than not at all
        single_site = False

    return render_template(
        "services.html",
        single_site=single_site,
        services=services_list,
        services_with_configs=services_with_configs,
        # Advisory: services that would qualify as `redirect_only` and, once redirect-only billing
        # goes live, stop consuming a PRO slot -- `EXEMPTION_ENABLED` is still False, so today the
        # declaration changes no number at all. It changes NOTHING else about them either: a
        # redirect-only service is a full service everywhere except that one count (PO ruling
        # 2026-09-10).
        redirect_candidates=_redirect_candidate_names(),
        # The Upstream and Certificate cells of the list (design SV1), read once with the page.
        service_links=_service_resource_links(),
    )


# The data columns of the services table, in the order DataTables sends them. Two non-data
# columns sit in front of these in the DOM (the details-control and the select checkbox), which is
# why `order[0][column]` has to be shifted by two before it means anything here.
_SERVICE_COLUMNS = ("name", "type", "method", "security_mode", "template", "creation_date", "last_update")

# How long a "recent" bucket is, for the created/updated SearchPanes. Same buckets the client-side
# panes used, kept identical so the filter means the same thing after the table moved server-side.
_DATE_BUCKETS = (("last_24h", 86400), ("last_7d", 604800), ("last_30d", 2592000))


def _local_iso(value) -> str:
    """A timestamp as local-offset ISO, or "" — never a crash on one malformed date.

    The API answers naive UTC, and a browser reads an ISO string with no offset as *local* time:
    handing `2026-08-19T06:00:00` straight to the page shifts every date by the viewer's offset.
    This is the same normalisation the `to_iso` Jinja filter did while the rows were still
    rendered server-side, moved to where the rows are built now.
    """
    if not value:
        return ""
    try:
        moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except ValueError:
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().isoformat()


def _reserved_default_server(service: str) -> bool:
    """Is ``service`` the RESERVED default server row -- id and method both?

    A row an operator created under that name before 1.7 reserved it is an ordinary service that
    must keep its rename and its delete: those two are the only way back from a site `http.conf`
    already dropped from its roster by name.

    Fails CLOSED when the API cannot answer -- the failure that direction prevents (the default
    server silently forked into a second, billable service, or a refusal quietly not applying) is
    not something to trade for a save going through during an API hiccup. Three callers today, each
    paying a `GET /services` round-trip: the settings-page save (the rename refusal only --
    SERVER_TYPE and the stream-port refusal are id-only, see the save handler's own comment on why),
    the settings-page render (curated shelf / no attachable-resources band) and the plugin page
    (curated-subset refusal).
    """
    if not is_default_server(service):
        return False
    try:
        return any(is_reserved_default_server(row) for row in API_CLIENT.get_services(with_drafts=True))
    except (ApiClientError, ApiUnavailableError):
        return True


# What a clone must NOT inherit from the service it was cloned from, and the value it starts at.
#
#   * SERVER_NAME -- the clone needs its own hostname; keeping the source's would rename it.
#   * USE_UI -- the `ui` plugin's activation key. A clone is not the UI's own service.
#   * SERVICE_MODE -- a control key AND blacklisted, so the form posts it back but `check_variables`
#     refuses any value that DIFFERS from `db_config` (models/config.py, the blacklist branch pops
#     the key and reports "Variable SERVICE_MODE is not editable"). On the "new" page `db_config` is
#     the GLOBAL settings, where SERVICE_MODE is the plain default -- so carrying a cloned
#     `redirect_only` over answers a perfectly ordinary save with a refusal the operator did nothing
#     to earn. A clone starts standard and is declared explicitly afterwards, like every service.
#
# `clone: False` on each: the flag drives the "differs from the source" highlight, and a value the
# page reset is not something the operator changed.
_CLONE_RESET: Tuple[Tuple[str, str], ...] = (("SERVER_NAME", ""), ("USE_UI", "no"), (SERVICE_MODE_SETTING, MODE_STANDARD))


_CLONE_RESET_KEYS = frozenset(key for key, _ in _CLONE_RESET)


def neutralize_clone(db_config: Dict[str, Any]) -> Dict[str, Any]:
    """Reset the keys a cloned service must not inherit. Mutates and returns ``db_config``."""
    for key, value in _CLONE_RESET:
        if key in db_config:
            db_config[key].update({"value": value, "clone": False})
    return db_config


def _redirect_candidate_names() -> List[str]:
    """The services that would qualify as `redirect_only`, for the list's advisory badge.

    Read ONCE per page load, on the GET, and handed to `services.js` in the document -- NOT from
    `/services/fetch`. The table is `serverSide`, so that endpoint runs on every draw: every search
    keystroke, every sort, every page change. The audit is a whole-fleet read (a config snapshot,
    the custom configs, and the four resource families), and putting it there would have undone
    what perf Lot D spent a chantier buying back on exactly this page. The badge is advisory and a
    page reload refreshes it, which is the right trade for a saving that is not urgent.

    Degrades to no badges rather than to an error. A service missing from the list is simply not
    badged -- which is also what a service already declared `redirect_only` gets, since the
    endpoint skips those: there is nothing left to convert.
    """
    try:
        return sorted(str(row["service"]) for row in API_CLIENT.get_redirect_candidates() if row.get("service") and row.get("would_qualify"))
    except Exception as e:  # noqa: B902
        # Deliberately broader than the two API errors: the badge is advisory, so an audit that
        # cannot be read costs the badges and never the page.
        LOGGER.warning(f"Could not fetch redirect-only candidates: {e}")
        return []


# The API clamps a resource list to 500 rows and reports the unpaged `total`.
_RESOURCE_PAGE = 500


def _resource_rows(read, key: str) -> List[Dict[str, Any]]:
    """Every row of one resource family, paged past the 500-row clamp."""
    rows: List[Dict[str, Any]] = []
    offset = 0
    while True:
        page = read(offset=offset, limit=_RESOURCE_PAGE)
        items = page.get(key) or []
        rows.extend(items)
        offset += len(items)
        if not items or offset >= int(page.get("total") or 0):
            return rows


def _service_resource_links() -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """``{service: {"upstreams": [{id, name}], "certificates": [{id, name}]}}`` for the list's two link columns.

    Read ONCE per page load, on the GET, and handed to `services.js` in the document -- never from
    `/services/fetch`, which the `serverSide` table runs on every draw (see `_redirect_candidate_names`).
    A family that cannot be read costs its column, never the page.
    """
    links: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    families = (
        ("upstreams", API_CLIENT.get_upstreams, "upstreams", "services"),
        ("certificates", API_CLIENT.get_certificates, "certificates", "attachments"),
    )
    for family, read, rows_key, attached_key in families:
        try:
            rows = _resource_rows(read, rows_key)
        except Exception as e:  # noqa: B902
            LOGGER.warning(f"Could not fetch the {family} for the services list: {e}")
            continue
        for row in rows:
            for entry in row.get(attached_key) or ():
                service = entry.get("service_id") if isinstance(entry, dict) else entry
                if not service:
                    continue
                bucket = links.setdefault(str(service), {"upstreams": [], "certificates": []})
                item = {"id": row.get("id"), "name": row.get("name")}
                if item not in bucket[family]:
                    bucket[family].append(item)
    return links


def _service_mode_context(service: str, config: Dict[str, Any]) -> Dict[str, Any]:
    """What the settings page needs to offer -- or refuse -- an explicit mode conversion.

    ``blocking_reasons`` comes from the API's candidate audit, i.e. from the SAME `explain()` call
    the conversion endpoint will make, so the modal cannot promise a conversion the write path then
    refuses. They are shown VERBATIM: they are already human-readable sentences naming the setting,
    the snippet count or the attachment type that forbids the declaration.

    The audit is a WHOLE-FLEET read and this asks it about one service, so it costs one such read
    per settings-page render. Affordable here, and deliberately NOT on `/services/fetch`, which the
    `serverSide` table runs on every draw -- see `_redirect_candidate_names`.

    Empty dict in two different cases, and the card renders not at all in both:

    * the audit could not be read (a degraded API) -- a button whose outcome is unknown is worse
      than no button;
    * the service is absent from the audit, which for a `standard` service means it is a DRAFT (the
      audit lists `with_drafts=False`: a draft is never counted either way, so offering to convert
      one would be offering a saving that does not exist). The API still converts a draft if asked
      directly -- it judges the service's real settings -- so this is a UI choice, not a rule.
    """
    current = (config.get(SERVICE_MODE_SETTING) or {}).get("value") or MODE_STANDARD
    if current == MODE_REDIRECT_ONLY:
        # Always allowed: an ordinary service carries no capability restriction, so there is
        # nothing to refuse and nothing to explain.
        return {"current": MODE_REDIRECT_ONLY, "target": MODE_STANDARD, "blocking_reasons": []}
    try:
        rows = list(API_CLIENT.get_redirect_candidates())
    except Exception as e:  # noqa: B902
        # Broad on purpose, like `_redirect_candidates`: the card is an optional action, and an
        # audit that cannot be read must cost the card, never the settings page it sits on.
        LOGGER.warning(f"Could not fetch the redirect-only audit for {service}: {e}")
        return {}
    row = next((item for item in rows if item.get("service") == service), None)
    if row is None:
        return {}
    return {
        "current": MODE_STANDARD,
        "target": MODE_REDIRECT_ONLY,
        "blocking_reasons": [explain_mode_reason(str(reason)) for reason in row.get("blocking_reasons") or []],
    }


# The audit's `explain()` (common/utils/service_classification.py) answers in fixed English
# sentences meant for logs. Each known shape is re-said through the catalog; anything else is shown
# as sent, so a new reason is never hidden.
_MODE_REASONS: Tuple[Tuple[str, str, str], ...] = (
    (
        r"^setting (?P<setting>\S+) is not on redirect-only allowlist v\d+$",
        "service.mode.reason.not_allowed",
        "{setting} cannot be set on a redirect-only service.",
    ),
    (
        r"^setting (?P<setting>\S+)='(?P<value>.*)' is only allowed as (?P<allowed>\S+)$",
        "service.mode.reason.only_value",
        "{setting} is set to {value}; a redirect-only service needs {allowed}.",
    ),
    (
        r"^setting (?P<setting>\S+) is absent and defaults to '(?P<value>.*)', which is not on redirect-only allowlist v\d+$",
        "service.mode.reason.default_not_allowed",
        "{setting} defaults to {value}, which a redirect-only service cannot use.",
    ),
    (
        r"^setting (?P<setting>\S+) is absent and defaults to '(?P<value>.*)', which is only allowed as (?P<allowed>\S+)$",
        "service.mode.reason.only_value",
        "{setting} is set to {value}; a redirect-only service needs {allowed}.",
    ),
    (r"^no REDIRECT_TO target set$", "service.mode.reason.no_target", "No redirect target is set (REDIRECT_TO)."),
    (r"^(?P<count>\d+) custom config\(s\) attached$", "service.mode.reason.custom_configs", "Custom configurations attached: {count}."),
    # One whole sentence per attachable type the classifier can refuse; the generic one quotes an id this build does not know.
    (
        r"^resource attachment of type 'upstream' is not allowed$",
        "service.mode.reason.attachment_upstream",
        "An attached upstream is not allowed on a redirect-only service.",
    ),
    (
        r"^resource attachment of type 'workflow' is not allowed$",
        "service.mode.reason.attachment_workflow",
        "An attached workflow is not allowed on a redirect-only service.",
    ),
    (
        r"^resource attachment of type '(?P<kind>[^']+)' is not allowed$",
        "service.mode.reason.attachment_other",
        "An attached resource of type “{kind}” is not allowed on a redirect-only service.",
    ),
)


def explain_mode_reason(reason: str) -> str:
    """One `explain()` sentence, said through the catalog when its shape is known."""
    for pattern, key, english in _MODE_REASONS:
        match = search(pattern, reason)
        if match:
            values = {name: value.replace("|", " / ") for name, value in match.groupdict().items()}
            return translated(key, **values) or english.format(**values)
    return reason


def _service_rows(services_list) -> List[Dict[str, Any]]:
    """One flat dict per service, holding the facts a row is built from and nothing else.

    The markup is not built here. `services.js` renders each column from these fields, so a row on
    the wire is a few hundred bytes instead of the ~5 KB of near-identical HTML the template used
    to emit — which is the whole point of moving the table server-side.
    """
    return [
        {
            "name": service["id"],
            "type": "draft" if service.get("is_draft") else "online",
            # The reserved default server is seeded with the `wizard` method (a value reused to avoid
            # a methods enum migration), but no wizard ever ran for it: show it as built in.
            "method": "default" if is_reserved_default_server(service) else (service.get("method") or ""),
            "security_mode": service.get("security_mode") or "block",
            "template": service.get("template") or "",
            "creation_date": _local_iso(service.get("creation_date")),
            "last_update": _local_iso(service.get("last_update")),
            "deletable": can_delete_service(service),
            # Pins the row and swaps its name for the "Default server" label + explainer in
            # services.js. A boolean rather than a name comparison in the client, so the
            # reserved id stays a server-side fact. Id AND method: a service an operator created
            # under the reserved name is an ordinary row that must stay deletable and renamable,
            # so it must not be pinned and relabelled as the default server.
            "reserved": is_reserved_default_server(service),
            # Only when this service moved off the fleet's HTTPS listener; empty otherwise, so
            # a deployment that does not use per-service ports adds nothing to the row.
            "link_port": service.get("link_port") or "",
        }
        for service in services_list
    ]


def _matches_date_bucket(value, selected) -> bool:
    """Whether a row's timestamp falls in any of the selected age buckets."""
    if not value:
        return False
    try:
        moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - moment).total_seconds()
    for name, window in _DATE_BUCKETS:
        if name in selected and age < window:
            return True
    return "older_30d" in selected and age >= 2592000


def _filter_and_sort_services(rows, search_value, search_panes, order_column_index, order_direction):
    """The full filtered, sorted list — no pagination.

    Split out from the endpoint because the CSV and Excel exports have to apply exactly the same
    filter. A `serverSide` table only holds the page it is showing, so DataTables' own export
    buttons would otherwise write ten rows and call it the file, silently.
    """
    filtered = rows

    for field, selected in search_panes.items():
        if not selected:
            continue
        if field in ("creation_date", "last_update"):
            filtered = [row for row in filtered if _matches_date_bucket(row.get(field), selected)]
        elif field == "template":
            # An empty template is a real state ("no template"), and the pane names it explicitly.
            filtered = [row for row in filtered if (row.get("template") or "none") in selected]
        else:
            filtered = [row for row in filtered if str(row.get(field, "")) in selected]

    if search_value:
        needle = search_value.lower()
        filtered = [row for row in filtered if any(needle in str(row.get(field, "")).lower() for field in _SERVICE_COLUMNS)]

    try:
        key = _SERVICE_COLUMNS[order_column_index]
    except IndexError:
        key = _SERVICE_COLUMNS[0]

    def sort_key(row):
        value = row.get(key)
        if key in ("creation_date", "last_update"):
            # A service with no timestamp sorts as the oldest rather than blowing up the compare.
            return str(value or "")
        return str(value or "").lower()

    ordered = sorted(filtered, key=sort_key, reverse=order_direction == "desc")
    # The reserved default server is PINNED first, whatever the column and direction: it is not one
    # service among the operator's, it is the block the others fall through to, and burying it on
    # page 7 of a name-sorted table is how an operator concludes there is nowhere to configure it.
    return sorted(ordered, key=lambda row: not row.get("reserved"))


def _service_pane_options(rows, filtered):
    """SearchPanes counts, computed over every service rather than the page being shown.

    `total` counts the whole set and `count` the current selection — the two numbers DataTables
    shows side by side. Client-side panes derived these from the rendered cells; with the rows
    gone from the document they have to come from here.
    """
    filtered_names = {row["name"] for row in filtered}
    counts = defaultdict(lambda: defaultdict(lambda: {"total": 0, "count": 0}))

    for row in rows:
        selected = row["name"] in filtered_names
        for field in ("type", "method", "security_mode"):
            bucket = counts[field][str(row.get(field, ""))]
            bucket["total"] += 1
            bucket["count"] += 1 if selected else 0
        template = counts["template"][row.get("template") or "none"]
        template["total"] += 1
        template["count"] += 1 if selected else 0

    def date_pane(field):
        return [
            {
                "label": f'<span data-i18n="searchpane.{name}">{name}</span>',
                "value": name,
                "total": sum(1 for row in rows if _matches_date_bucket(row.get(field), (name,))),
                "count": sum(1 for row in filtered if _matches_date_bucket(row.get(field), (name,))),
            }
            for name, _ in _DATE_BUCKETS + (("older_30d", 0),)
        ]

    labels = {
        "type": {
            "online": '<i class="bx bx-xs bx-globe"></i>&nbsp;<span data-i18n="status.online">Online</span>',
            "draft": '<i class="bx bx-xs bx-file-blank"></i>&nbsp;<span data-i18n="status.draft">Draft</span>',
        },
        "security_mode": {
            "block": '<i class="bx bx-xs bx-shield-alt-2"></i>&nbsp;<span data-i18n="security_mode.block">Block</span>',
            "detect": '<i class="bx bx-xs bx-show"></i>&nbsp;<span data-i18n="security_mode.detect">Detect</span>',
        },
        "template": {"none": '<span data-i18n="badge.no_template">No template</span>'},
    }

    options = {}
    for field in ("type", "method", "security_mode", "template"):
        options[field] = [
            {
                "label": labels.get(field, {}).get(value, escape(str(value))),
                "value": value,
                "total": bucket["total"],
                "count": bucket["count"],
            }
            for value, bucket in counts[field].items()
        ]
    options["creation_date"] = date_pane("creation_date")
    options["last_update"] = date_pane("last_update")
    return options


@services.route("/services/fetch", methods=["POST"])
@login_required
@cors_required
def services_fetch():
    """One page of the services table, for DataTables in `serverSide` mode.

    The page used to ship all 501 rows in its HTML — 868 KB of the 1089 KB document and 10 711 DOM
    nodes, of which DataTables kept ten and discarded the rest. Compression hides that on the wire
    (1089 KB gzips to 31 KB, because the rows are near-identical) but not on the main thread, where
    it measured 260 ms of table initialisation. This endpoint is the fix for that half.
    """
    try:
        services_list = API_CLIENT.get_services(with_drafts=True)
    except Exception as e:
        # Deliberately broader than the two API errors the page-render path catches: this endpoint
        # is polled by the table, and its only failure state is a spinner that never stops. An
        # empty result at least renders the table's own "no services" message.
        LOGGER.error(f"Could not fetch services from the API for the services table: {e}")
        services_list = []

    rows = _service_rows(services_list)

    draw = int(request.form.get("draw", 1))
    start = max(0, int(request.form.get("start", 0)))
    length = int(request.form.get("length", 10))
    search_value = request.form.get("search[value]", "")
    try:
        order_column_index = max(int(request.form.get("order[0][column]", 2)) - 2, 0)
    except ValueError:
        order_column_index = 0
    order_direction = request.form.get("order[0][dir]", "asc")
    search_panes = parse_search_panes_dict(request.form)

    filtered = _filter_and_sort_services(rows, search_value, search_panes, order_column_index, order_direction)
    page = filtered if length == -1 else filtered[start : start + max(1, length)]  # noqa: E203

    return jsonify(
        {
            "draw": draw,
            "recordsTotal": len(rows),
            "recordsFiltered": len(filtered),
            "data": page,
            "searchPanes": {"options": _service_pane_options(rows, filtered)},
        }
    )


# The columns the export writes, matching what the table shows: the details-control, the select
# checkbox and the actions cell are not data and are excluded, exactly as the DataTables export
# buttons excluded them before the table moved server-side.
_SERVICE_EXPORT_HEADERS = ("Name", "Type", "Method", "Security Mode", "Template", "Created", "Last Update")
_SERVICE_EXPORT_FIELDS = ("name", "type", "method", "security_mode", "template", "creation_date", "last_update")


def _services_export_rows() -> List[Dict[str, Any]]:
    """Every row the current filter selects — not just the page the table is showing.

    This is the whole reason the exports moved server-side. DataTables' own `csv`/`excel` buttons
    write what the table holds, and a `serverSide` table holds one page: they would have produced a
    ten-row file with no error and no sign that 491 services were missing.
    """
    services_list = API_CLIENT.get_services(with_drafts=True)
    rows = _service_rows(services_list)

    search_value = request.args.get("search", "")
    order_direction = request.args.get("order_dir", "asc").strip().lower()
    if order_direction not in ("asc", "desc"):
        order_direction = "asc"
    order_column = request.args.get("order_column", "name").strip().lower()
    try:
        order_column_index = _SERVICE_COLUMNS.index(order_column)
    except ValueError:
        order_column_index = 0

    filtered = _filter_and_sort_services(rows, search_value, parse_search_panes_dict(request.args), order_column_index, order_direction)

    return [
        {
            "name": row["name"],
            "type": row["type"],
            "method": row["method"],
            "security_mode": row["security_mode"],
            # The table renders an empty template as a "No template" badge; a blank cell in a
            # spreadsheet reads as missing data rather than as a deliberate state.
            "template": row["template"] or "none",
            "creation_date": _export_timestamp(row.get("creation_date")),
            "last_update": _export_timestamp(row.get("last_update")),
        }
        for row in filtered
    ]


def _export_timestamp(value) -> str:
    """The row's timestamp as the spreadsheet should read it — "N/A" rather than an empty cell,
    which a reader takes for missing data instead of for a service that has never been updated."""
    return _local_iso(value) or "N/A"


@services.route("/services/export/csv", methods=["GET"])
@login_required
def services_export_csv():
    """The filtered service list as CSV — every row, not the page on screen."""
    try:
        rows = _services_export_rows()
    except Exception as e:
        LOGGER.error(f"Error collecting services for CSV export: {e}")
        return jsonify({"error": "Failed to export services"}), 500

    output = StringIO()
    # `csv_writer`, not `csv.writer`: a server name is user-controlled and one starting with `=`
    # is a formula to a spreadsheet (CWE-1236).
    writer = csv_writer(output)
    writer.writerow(_SERVICE_EXPORT_HEADERS)
    for row in rows:
        writer.writerow([row[field] for field in _SERVICE_EXPORT_FIELDS])

    output.seek(0)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=bunkerweb_services_{timestamp}.csv"},
    )


@services.route("/services/export/excel", methods=["GET"])
@login_required
def services_export_excel():
    """The filtered service list as XLSX — every row, not the page on screen."""
    try:
        rows = _services_export_rows()
    except Exception as e:
        LOGGER.error(f"Error collecting services for Excel export: {e}")
        return jsonify({"error": "Failed to export services"}), 500

    # Imported here rather than at module scope: openpyxl is only needed by this one endpoint, and
    # six unit-test modules load this file for unrelated routes. A top-level import makes every one
    # of them carry a dependency the unit venv does not have.
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Services"

    sheet.append(list(_SERVICE_EXPORT_HEADERS))
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")

    for row in rows:
        # openpyxl does no escaping of its own, so each cell goes through the same formula guard.
        sheet.append([csv_safe(row[field]) for field in _SERVICE_EXPORT_FIELDS])

    for column in sheet.columns:
        width = max((len(str(cell.value)) for cell in column if cell.value), default=0)
        sheet.column_dimensions[column[0].column_letter].width = min(width + 2, 50)

    output = BytesIO()
    workbook.save(output)
    output.seek(0)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"bunkerweb_services_{timestamp}.xlsx",
    )


@services.route("/services/", methods=["GET"])
@login_required
def services_redirect():
    return redirect(url_for("services.services_page"))


@services.route("/services/convert", methods=["POST"])
@login_required
def services_convert():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "services")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "services")

    invalid = verify_data_in_form(
        data={"services": None},
        err_message=translated("services.flash.missing_services_parameter_services_convert") or "Missing services parameter on /services/convert.",
        redirect_url="services",
        next=True,
    )
    if invalid is not True:
        return invalid
    invalid = verify_data_in_form(
        data={"convert_to": None},
        err_message=translated("services.flash.missing_convert_parameter_services_convert") or "Missing convert_to parameter on /services/convert.",
        redirect_url="services",
        next=True,
    )
    if invalid is not True:
        return invalid

    services = [s for s in request.form["services"].split(",") if s.strip()]
    if not services:
        return handle_error(translated("services.flash.no_services_selected") or "No services selected.", "services", True)

    convert_to = request.form["convert_to"]
    if convert_to not in ("online", "draft"):
        return handle_error(translated("flash.invalid_convert_parameter") or "Invalid convert_to parameter.", "services", True)
    DATA.load_from_file()

    def convert_services(services: List[str], convert_to: str):
        wait_applying()

        token = API_CLIENT.get_config_token()
        db_services = API_CLIENT.get_services(with_drafts=True)
        services_to_convert = set()
        non_editable_services = set()
        non_convertible_services = set()

        for db_service in db_services:
            if db_service["id"] in services:
                # By id, not by method. `wizard` already fails the check below, but that is a
                # consequence of the method chosen to avoid a `methods_enum` migration, not the
                # reason -- and drafting the reserved row is deletion by another name: it drops out
                # of SERVER_NAME, the default server falls back to the global-only rendering, and
                # every setting on its page stops applying with no error anywhere.
                if is_reserved_default_server(db_service):
                    non_editable_services.add(db_service["id"])
                    continue
                if not is_ui_api_method(db_service["method"]):
                    non_editable_services.add(db_service["id"])
                    continue
                if db_service["is_draft"] == (convert_to == "draft"):
                    non_convertible_services.add(db_service["id"])
                    continue
                services_to_convert.add(db_service["id"])

        for non_editable_service in non_editable_services:
            flash_from_task(
                DATA,
                {
                    "content": translated("services.flash.service_not_ui_api_service_will", non_editable_service=non_editable_service)
                    or f"Service {non_editable_service} is not a UI/API service and will not be converted.",
                    "type": "error",
                },
            )

        for non_convertible_service in non_convertible_services:
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        (
                            "services.flash.service_already_draft_will_not_converted"
                            if convert_to == "draft"
                            else "services.flash.service_already_online_will_not_converted"
                        ),
                        non_convertible_service=non_convertible_service,
                    )
                    or f"Service {non_convertible_service} is already a {convert_to} service and will not be converted.",
                    "type": "error",
                },
            )

        if not services_to_convert:
            flash_from_task(
                DATA,
                {
                    "content": translated("services.flash.all_selected_services_could_not_found")
                    or "All selected services could not be found, are not UI/API services or are already converted.",
                    "type": "error",
                },
            )
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        db_config = BW_CONFIG.get_config(with_drafts=True, methods=False)
        for service in services_to_convert:
            db_config[f"{service}_IS_DRAFT"] = "yes" if convert_to == "draft" else "no"

        try:
            API_CLIENT.save_config(db_config, "ui", changed=True, config_token=token)
        except Exception as e:
            flash_from_task(DATA, {"content": str(e), "type": "error"})
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return
        flash_from_task(
            DATA,
            {
                "content": translated(
                    "services.flash.converted_services_draft" if convert_to == "draft" else "services.flash.converted_services_online",
                    names=", ".join(services_to_convert),
                )
                or f"Converted to \"{convert_to.title()}\" services: {', '.join(services_to_convert)}",
                "type": "success",
            },
        )
        DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    _submit_service_task(convert_services, services, convert_to)

    # The service page's own "Move to draft" / "Put online" lands back on that service. Built from
    # the posted id, never from a posted URL, so this cannot be turned into an open redirect.
    back = (
        url_for("services.services_service_page", service=services[0])
        if request.form.get("return_to") == "service" and len(services) == 1
        else url_for("services.services_page")
    )

    return redirect(
        url_for(
            "loading",
            next=back,
            message=translated(
                (
                    ("loading.services.convert_draft_other" if len(services) > 1 else "loading.services.convert_draft_one")
                    if convert_to == "draft"
                    else ("loading.services.convert_online_other" if len(services) > 1 else "loading.services.convert_online_one")
                ),
                services=", ".join(services),
            )
            or f"Converting service{'s' if len(services) > 1 else ''} {', '.join(services)} to {convert_to}",
        )
    )


@services.route("/services/<string:service>/mode", methods=["POST"])
@login_required
def services_mode_convert(service: str):
    """Declare ONE service `standard` or `redirect_only`, explicitly.

    Deliberately not a row on the settings shelf: SERVICE_MODE is a commercial classification, not
    a knob (it is blacklisted from the generic form for that reason), and the ADR asks for an
    explicit action rather than a setting that a save can flip by accident.

    Mirrors `services_convert` -- same executor, same loading page, same reload accounting -- but
    single-service and mode-scoped, and it goes through the API's convert endpoint rather than
    writing the row itself: that endpoint owns the refusal, judged by the SHARED classifier on the
    real persisted config plus this service's real snippets and attached resources. A UI that wrote
    the row directly would be a second, weaker copy of that rule.

    What it does NOT do: touch any other setting, or any non-PRO count. A `redirect_only` service
    is a full service everywhere except the PRO billable count (PO ruling 2026-09-10) -- it stays
    in the roster, keeps its own page, its metrics and its quotas.
    """
    # BOTH halves, unlike `services_convert`/`services_delete`, which only check the database.
    # `is_readonly_request` (app/utils.py) also covers a user without the `write` permission, and it
    # is what the settings page dims the button on -- a state-changing action reachable by POST from
    # a user the page told "you cannot write" is not a dim, it is a hole. Closing the two older
    # routes' version of the same gap is not this lane's change.
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "services")
    if is_readonly_request(API_CLIENT.readonly):
        # Split from the check above on purpose: the database is fine here, the permission is not,
        # and one message for both sends an operator looking at the wrong thing.
        return handle_error(
            translated("services.flash.do_not_have_permission_change_service") or "You do not have the permission to change a service's mode", "services"
        )

    # The return value is load-bearing: `verify_data_in_form` RETURNS a Response, it does not
    # abort (routes/utils.py:74-93). Discarding it -- which the two older sibling routes do -- lets
    # a payload with no `mode` fall through to `request.form["mode"]` and raise a bare 400 page,
    # so the `err_message` right below would never reach anyone.
    invalid = verify_data_in_form(
        data={"mode": None},
        err_message=translated("services.flash.missing_mode_parameter_services_mode", service=service)
        or f"Missing mode parameter on /services/{service}/mode.",
        redirect_url="services",
        next=True,
    )
    if invalid is not True:
        return invalid

    mode = request.form["mode"]
    if mode not in (MODE_STANDARD, MODE_REDIRECT_ONLY):
        return handle_error(translated("services.flash.invalid_mode_parameter") or "Invalid mode parameter.", "services", True)

    # Same refusal as the API's, said here so the operator gets it on the page they clicked from
    # rather than as a 403 body. The reserved default server is the block that answers requests
    # matching no service: it is neither billed nor exemptible, so it has no mode to declare.
    if _reserved_default_server(service):
        return handle_error(
            translated("services.flash.default_server_reserved", default_server_id=DEFAULT_SERVER_ID) or DEFAULT_SERVER_RESERVED_MESSAGE, "services", True
        )

    DATA.load_from_file()

    def convert_mode(service: str, mode: str):
        wait_applying()
        try:
            API_CLIENT.convert_service(service, mode=mode)
        except (ApiClientError, ApiUnavailableError) as e:
            # A 409 body carries the classifier's reasons; `base_api_client` surfaces its message.
            # The modal has already shown the reasons it knew about, so this is the race -- the
            # configuration changed between the page render and the click.
            flash_from_task(DATA, {"content": getattr(e, "message", None) or str(e), "type": "error"})
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return
        flash_from_task(
            DATA,
            {
                "content": translated(
                    "services.flash.service_now_declared_redirect_only" if mode == MODE_REDIRECT_ONLY else "services.flash.service_now_declared_standard",
                    service=service,
                )
                or f'Service {service} is now declared "{mode}".',
                "type": "success",
            },
        )
        DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    _submit_service_task(convert_mode, service, mode)

    return redirect(
        url_for(
            "loading",
            next=url_for("services.services_service_page", service=service),
            message=translated(
                "loading.services.declare_redirect_only" if mode == MODE_REDIRECT_ONLY else "loading.services.declare_standard",
                service=service,
            )
            or f"Declaring service {service} {mode}",
        )
    )


@services.route("/services/delete", methods=["POST"])
@login_required
def services_delete():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "services")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "services")

    invalid = verify_data_in_form(
        data={"services": None},
        err_message=translated("services.flash.missing_services_parameter_services_delete") or "Missing services parameter on /services/delete.",
        redirect_url="services",
        next=True,
    )
    if invalid is not True:
        return invalid
    services = [s for s in request.form["services"].split(",") if s.strip()]
    if not services:
        return handle_error(translated("services.flash.no_services_selected") or "No services selected.", "services", True)
    DATA.load_from_file()

    def delete_services(services: List[str]):
        wait_applying()

        token = API_CLIENT.get_config_token()
        db_config = BW_CONFIG.get_config(methods=False, with_drafts=True)
        db_services = API_CLIENT.get_services(with_drafts=True)
        all_drafts = True
        services_to_delete = set()
        # Drafted autoconf services are hard-deleted via the API (DELETE /services/<id> routes them
        # to a method-agnostic delete); save_config(method="ui") would otherwise skip them.
        autoconf_drafts_to_delete = set()
        non_deletable_services = set()

        non_deletable_reasons: Dict[str, str] = {}
        for db_service in db_services:
            if db_service["id"] in services:
                if not can_delete_service(db_service):
                    non_deletable_services.add(db_service["id"])
                    if is_reserved_default_server(db_service):
                        non_deletable_reasons[db_service["id"]] = "services.flash.service_will_not_deleted_reserved"
                    elif db_service["method"] == "autoconf":
                        non_deletable_reasons[db_service["id"]] = "services.flash.service_will_not_deleted_autoconf"
                    else:
                        non_deletable_reasons[db_service["id"]] = "services.flash.service_will_not_deleted"
                    continue
                if not db_service["is_draft"]:
                    all_drafts = False
                services_to_delete.add(db_service["id"])
                if db_service["method"] == "autoconf" and db_service["is_draft"]:
                    autoconf_drafts_to_delete.add(db_service["id"])

        for non_deletable_service in non_deletable_services:
            # One whole sentence per reason: the reason is part of the translation, never interpolated.
            reason_key = non_deletable_reasons.get(non_deletable_service, "services.flash.service_will_not_deleted")
            flash_from_task(
                DATA,
                {
                    "content": translated(reason_key, non_deletable_service=non_deletable_service)
                    or f"Service {non_deletable_service} is not a UI/API service and will not be deleted.",
                    "type": "error",
                },
            )

        if not services_to_delete:
            flash_from_task(
                DATA,
                {
                    "content": translated("services.flash.all_selected_services_could_not_found_2")
                    or "All selected services could not be found or are not UI/API services.",
                    "type": "error",
                },
            )
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        db_config["SERVER_NAME"] = " ".join([service["id"] for service in db_services if service["id"] not in services_to_delete])
        new_env = db_config.copy()

        for setting in db_config:
            for service in services_to_delete:
                if setting.startswith(f"{service}_"):
                    del new_env[setting]

        ret = BW_CONFIG.gen_conf(new_env, [], check_changes=not all_drafts, config_token=token)
        if isinstance(ret, str):
            flash_from_task(DATA, {"content": ret, "type": "error"})
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return

        # After the guarded save, never before: a save refused as stale (another change landed first) must not have deleted anything.
        for service_id in autoconf_drafts_to_delete:
            try:
                API_CLIENT.delete_service(service_id)
            except (ApiClientError, ApiUnavailableError) as e:
                flash_from_task(
                    DATA,
                    {
                        "content": translated("services.flash.failed_delete_drafted_autoconf_service", service_id=service_id, message=e.message)
                        or f"Failed to delete drafted autoconf service {service_id}: {e.message}",
                        "type": "error",
                    },
                )
                DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
                return
        deleted_names = ", ".join(services_to_delete)
        if len(services_to_delete) > 1:
            flash_from_task(
                DATA,
                {"content": translated("services.flash.services_deleted", services=deleted_names) or f"Deleted services: {deleted_names}", "type": "success"},
            )
        else:
            flash_from_task(
                DATA,
                {"content": translated("services.flash.service_deleted", services=deleted_names) or f"Deleted service: {deleted_names}", "type": "success"},
            )
        DATA["RELOADING"] = False

    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    _submit_service_task(delete_services, services)

    return redirect(
        url_for(
            "loading",
            next=url_for("services.services_page"),
            message=translated(
                "loading.services.delete_other" if len(services) > 1 else "loading.services.delete_one",
                services=", ".join(services),
            )
            or f"Deleting service{'s' if len(services) > 1 else ''} {', '.join(services)}",
        )
    )


def build_service_attachments(service: str) -> dict:
    """Resources attached to ``service``, or empty entries for the "new" page.

    Kept as a named function rather than inlined so the route stays testable without
    a Flask request context.
    """
    return get_service_attachments(API_CLIENT, "" if service == "new" else service)


# One whole sentence per family: the noun is part of the translation, never interpolated.
_FETCH_FAILED_KEYS = {
    "upstream": "services.flash.could_not_fetch_attached_upstreams",
    "certificate": "services.flash.could_not_fetch_attached_certificates",
    "redirect": "services.flash.could_not_fetch_attached_redirects",
    "workflow": "services.flash.could_not_fetch_attached_workflows",
}
_DETACH_METHODS = {
    "upstream": "detach_upstream",
    "certificate": "detach_certificate",
    "redirect": "detach_redirect",
    "workflow": "detach_workflow",
}


def detach_service_resource(service: str, family: str, resource_id: str, match_path: str = ""):
    """Detach one resource from one service.

    ``family`` is validated against the known map rather than interpolated into a
    method name, so a crafted form field cannot reach an arbitrary client method.
    """
    if family not in _DETACH_METHODS:
        raise ValueError(f"Unknown resource family {family!r}")
    if API_CLIENT.readonly:
        raise PermissionError("The API is in read-only mode")
    if is_readonly_request(API_CLIENT.readonly):
        raise PermissionError("You do not have the write permission")

    method = getattr(API_CLIENT, _DETACH_METHODS[family])
    if family == "upstream":
        return method(resource_id, service, match_path=match_path)
    return method(resource_id, service)


@services.route("/services/<string:service>/resources/detach", methods=["POST"])
@login_required
def services_resource_detach(service: str):
    family = request.form.get("family", "")
    # One id per detach button; the redirects card's bulk action posts several, each detached in turn.
    # The first refusal stops the run and is the one flashed: what was detached before it stays detached.
    resource_ids = request.form.getlist("resource_id") or [""]
    match_path = request.form.get("match_path", "")

    try:
        for resource_id in resource_ids:
            detach_service_resource(service, family, resource_id, match_path)
        flash(translated("services.flash.resource_detached", service=service) or f"Detached the {family} from {service}.", "success")
    except PermissionError as exc:
        # The helper raises one of two reasons -- read-only database, or a session without the
        # `write` permission -- so carry its message instead of naming only the first.
        flash(translated("services.flash.resource_detach_refused", error=str(exc)) or f"Cannot detach: {exc}", "error")
    except ValueError:
        flash(translated("services.flash.resource_unknown_family") or "Unknown resource type.", "error")
    except (ApiClientError, ApiUnavailableError) as exc:
        flash(translated("services.flash.resource_detach_failed", error=exc.message) or f"Could not detach: {exc.message}", "error")

    return redirect(url_for("services.services_service_page", service=service))


_ATTACH_METHODS = {
    "upstream": "attach_upstream",
    "certificate": "attach_certificate",
    "redirect": "attach_redirect",
    "workflow": "attach_workflow",
}


def attach_service_resource(service: str, family: str, resource_id: str, *, match_path: str = "/", primary: bool = False):
    """Attach one resource to one service.

    The API owns the conflict rules -- overlapping upstream match_path, colliding
    redirect paths, and demoting a previous primary certificate -- so this helper does
    not duplicate them; it surfaces the API's error instead.
    """
    if family not in _ATTACH_METHODS:
        raise ValueError(f"Unknown resource family {family!r}")
    if API_CLIENT.readonly:
        raise PermissionError("The API is in read-only mode")
    if is_readonly_request(API_CLIENT.readonly):
        raise PermissionError("You do not have the write permission")

    method = getattr(API_CLIENT, _ATTACH_METHODS[family])
    if family == "upstream":
        return method(resource_id, service, match_path=match_path or "/")
    if family == "certificate":
        return method(resource_id, service, primary=primary)
    return method(resource_id, service)


@services.route("/services/<string:service>/resources/attach", methods=["POST"])
@login_required
def services_resource_attach(service: str):
    family = request.form.get("family", "")
    resource_id = request.form.get("resource_id", "")
    match_path = request.form.get("match_path", "/")
    primary = request.form.get("primary", "no") == "yes"

    try:
        attach_service_resource(service, family, resource_id, match_path=match_path, primary=primary)
        flash(translated("services.flash.resource_attached", service=service) or f"Attached the {family} to {service}.", "success")
    except PermissionError as exc:
        # The helper raises one of two reasons -- read-only database, or a session without the
        # `write` permission -- so carry its message instead of naming only the first.
        flash(translated("services.flash.resource_attach_refused", error=str(exc)) or f"Cannot attach: {exc}", "error")
    except ValueError:
        flash(translated("services.flash.resource_unknown_family") or "Unknown resource type.", "error")
    except (ApiClientError, ApiUnavailableError) as exc:
        flash(translated("services.flash.resource_attach_failed", error=exc.message) or f"Could not attach: {exc.message}", "error")

    return redirect(url_for("services.services_service_page", service=service))


def resolve_plugin(plugin: str, plugins_data: Dict[str, dict]) -> Optional[dict]:
    """Look up a plugin id by membership in the real, installed plugin set.

    Strictly tighter than any regex: PLUGIN_NAME_RX's 4-64 character range rejected the real
    core plugin ids "db", "ui", "php", "pro" and "ssl" outright. A dict lookup accepts exactly
    the ids that exist and nothing else -- no traversal payload or malformed id is ever a
    member of `plugins_data`, and there is no length limit to get wrong.
    """
    return plugins_data.get(plugin)


def plugin_picker_options(plugins_data: Dict[str, dict], *, service_scope: bool, allowed: Optional[Set[str]] = None) -> List[dict]:
    """The plugins the settings page's plugin selector offers, sorted by name.

    Only plugins with something to edit at this scope are listed (any declared setting globally,
    a multisite one for a service), because choosing an entry navigates to that plugin's own page
    and a page with no field would be an empty shell. Data only: the selector navigates, it posts nothing.
    """
    options = []
    if not isinstance(plugins_data, dict):
        return options
    for plugin_id, data in plugins_data.items():
        settings = data.get("settings") or {}
        if allowed is not None and plugin_id not in allowed:
            continue
        if not any(not service_scope or setting.get("context") == "multisite" for setting in settings.values()):
            continue
        options.append({"id": plugin_id, "name": plugin_text(plugin_id, "meta.name", data.get("name") or plugin_id), "type": data.get("type", "core")})
    return sorted(options, key=lambda option: option["name"].lower())


def resolve_template(template: str, templates_data: Dict[str, dict]) -> Optional[dict]:
    """Look up a template id by membership in the real, installed template set.

    Same rule and the same reason as resolve_plugin: `template` is a raw URL path segment, and
    flash.html/sidebar-notifications.html render flashes with |safe, so it must never be
    regex-validated and then interpolated into one. A dict lookup accepts exactly the ids that
    exist; the caller logs the raw value and flashes a constant instead.
    """
    return templates_data.get(template)


def _base_setting_name(key: str) -> str:
    """Strip a trailing numeric multiple-suffix: "PROXY_HOST_2" -> "PROXY_HOST".

    Same rule as app/models/save_scope.py's `_in_scope`, which needs it to match a `multiple`
    setting's suffixed db_config key back to its plugin.json base name -- kept in sync by hand
    since the two live in different modules.
    """
    return key.rsplit("_", 1)[0] if search(r"_\d+$", key) else key


SAVE_MODES: Tuple[str, ...] = ("easy", "advanced", "raw", "compose")


def resolve_save_mode(mode: Optional[str], default: str) -> str:
    """Normalise the client-supplied `mode` down to what the SAVE path understands.

    `mode` is an ordinary query argument, not a route segment. A bookmark, a stale tab or a Back
    navigation can therefore hand this route any string at all, so the fallback must be the
    branch that cannot destroy an unexpected payload: `Database.save_config` deletes any in-scope
    key the form did not post (db_methods/config_save.py:592), so the cost of guessing wrong is
    measured in deleted rows.

    THE FALLBACK IS NOT THE PAGE'S DEFAULT PANE, AND SINCE T7 IT IS DELIBERATELY NOT. Compose is
    what both pages now render by default, but the compose pane is a real `<form>` whose action
    carries `?mode=compose` literally (models/compose_pane.html), so a compose payload always
    says so and never needs the fallback. Resolving an ABSENT mode to `compose` would hand some
    other, partial payload the shelf's full scope. `easy` (service) and `advanced` (global) both
    stay preserving -- easy re-injects every stored value indiscriminately (see update_service),
    advanced declares no scope at all -- so falling through to them destroys nothing whatever
    posted.

    Since S3.5 every pane states its own mode, so the fallback is a guard rather than a live
    path (the Easy pane of a service posts to `?mode=easy` as well, models/service_easy_pane.html,
    so `easy` is a pane the page renders and the fallback is still never what it posts): the pills are LINKS carrying `?mode=raw` / no mode at all (models/mode_pills.html) and
    the raw editor posts to `window.location.href`. That is not cosmetic. Between T7 and S3.5 no
    code emitted `mode=raw` at all, so a raw save silently ran the `easy` branch -- whose
    re-injection put back every key the raw text no longer contained, making a DELETED LINE a
    no-op, and which skips the multisite `<server_name>_` prefix strip below. Anything that makes
    the pane on screen and the branch here disagree reopens that.

    routes/templates.py's own VIEW_MODES is a different feature that happens to share the
    chrome; it is not routed through here.
    """
    return mode if mode in SAVE_MODES else default


def shelf_plugin_scope(
    plugin_id: str,
    plugin_data: dict,
    db_config: Dict[str, Dict[str, Any]],
    *,
    global_page: bool,
    is_pro_version: bool,
    blacklisted: Set[str],
    is_stream: bool = False,
    activation_map: Optional[Dict[str, Any]] = None,
) -> Set[str]:
    """The activation keys ONE compose-shelf row renders as an enabled, postable control.

    THIS IS THE CONTRACT THE SHELF MARKUP HAS TO HONOUR, and it is deliberately expressed as
    "what does the row post", never as "what does the activation map declare". A disabled input
    posts nothing, an unchecked checkbox posts nothing, and an in-scope key that is not posted
    has its row DELETED (db_methods/config_save.py:592) -- so over-claiming destroys data while
    under-claiming merely preserves it.

    All-or-nothing per plugin, because a shelf row carries ONE control for the whole plugin:
    either it renders enabled and posts every key returned here (ON with the new value, OFF with
    the declared inactive value, siblings with their currently resolved value -- see the
    USE_LIMIT_REQ/USE_LIMIT_CONN case below), or it renders no postable control and this returns
    an empty set. There is no half state to drift into.

    Empty -- no control, nothing owned -- when any of these holds:

    * ``extensions.activation: "always"``, or the synthesized always-on ``general``: the row says
      "Always on" and has no switch.
    * A declared activation key of `global` context on a service page. That also covers "the
      settings-driven loop renders no row for this plugin at all" -- the test the deleted advanced
      pane used to make before rendering a plugin's nav entry:
      a plugin with zero multisite settings cannot have a multisite activation key, so the per-key
      filter below is the same test as a `get_filtered_settings` emptiness check -- mutation-checked
      as equivalent, and `.get("context")` here does not raise on the malformed manifest that
      `get_filtered_settings`' `data["context"]` would. `backup` and `redis` are the live cases, and
      `models/config.py:61` would silently drop such a key from a service payload anyway.
    * A PRO plugin without an active licence, or a `stream: no` plugin on a stream service
      (`plugin_data["stream"]` has THREE values: yes / no / partial -- only the literal "no" is
      excluded).
    * A declared activation key that is blacklisted, or absent from the plugin's own settings, or
      whose stored method is not UI-editable and is not a global the service may override (the
      same formula as `postable_scope._passes`).
    * A declared activation key that is `multiple` or `multiselect`. Locked with the PO: those
      rows get a count and a chevron, never a switch, so they post nothing. Two live cases, both
      of which would be silent data loss if claimed: `country`'s BLACKLIST_COUNTRY /
      WHITELIST_COUNTRY are `multiselect`, and `redirect`'s REDIRECT_TO is `"multiple":
      "redirect"` -- and `_in_scope` base-matches (save_scope.py:39-40), so claiming REDIRECT_TO
      would drag every stored REDIRECT_TO_<n> into scope for a row that posts none of them.
      Excluding the key at source is why the compose save needs no `preserve_suffixed`.
    * A declared activation key of type `text`. The shelf gives these an OPENER, not a control --
      there is no switch that can author an HTML block or a PHP socket path -- so the row posts
      nothing and must own nothing. `inject`'s INJECT_BODY / INJECT_HEAD and `php`'s REMOTE_PHP /
      LOCAL_PHP are the four live cases. Round-tripping their stored value through a hidden input
      to keep them in scope is NOT a safe alternative: `Config.check_variables` normalises CRLF
      and `edit_service` runs `trim_scalar_value` (common_utils.py:163; `text` is not in
      `NO_TRIM_TYPES`), so a multi-line or trailing-newline global -- the normal shape for an HTML
      block -- comes back changed, `_is_default_value` no longer matches the global, and
      config_save materialises a real `ui` row that permanently decouples the service from it.
      Claiming them deletes; round-tripping them corrupts; excluding them does neither.

    Multi-key: `limit` declares {USE_LIMIT_REQ: "no", USE_LIMIT_CONN: "no"}, both `check`,
    both defaulting to "yes". "ON writes the first key" is only safe when the siblings are OUT of
    scope, and OFF needs them IN -- so both are returned, and the row must post BOTH on every
    save. Posting USE_LIMIT_REQ alone would leave USE_LIMIT_CONN in scope and unposted, delete its
    row, fall back to its "yes" default and silently turn the connection limiter ON.
    """
    declaration = (get_activation_map() if activation_map is None else activation_map).get(plugin_id)

    # No switch at all -- nothing rendered, nothing posted, nothing owned.
    if plugin_id in _SYNTHESIZED_ALWAYS_ON or declaration == "always":
        return set()

    settings = plugin_data.get("settings") or {}
    if plugin_data.get("type") == "pro" and not is_pro_version:
        return set()
    if not global_page and is_stream and plugin_data.get("stream") == "no":
        return set()

    if isinstance(declaration, dict):
        keys = set(declaration)
    else:
        # Tier 3, the naming convention every plugin that declares no manifest relies on. Same
        # USE_<ID>-then-USE_<NAME> order as is_plugin_active (app/utils.py:372), but resolved
        # against the plugin's DECLARED settings rather than the stored config: the shelf needs a
        # setting to render a control from, and a key with no declaration has no type, no legal
        # values and no inactive value.
        plugin_name_formatted = str(plugin_data.get("name", "")).replace(" ", "_").upper()
        candidate = next((key for key in (f"USE_{plugin_id.upper()}", f"USE_{plugin_name_formatted}") if key in settings), None)
        if candidate is None:
            return set()
        keys = {candidate}

    for key in keys:
        setting_data = settings.get(key)
        if setting_data is None or key in blacklisted:
            return set()
        if not global_page and setting_data.get("context") != "multisite":
            return set()
        if setting_data.get("multiple") or setting_data.get("type") in ("multiselect", "multivalue", "text"):
            return set()
        entry = db_config.get(key) or {}
        if not is_editable_method(entry.get("method", "default"), allow_default=True) and (global_page or not entry.get("global")):
            return set()

    return keys


def postable_shelf_scope(
    plugins_data: Dict[str, dict],
    db_config: Dict[str, Dict[str, Any]],
    *,
    global_page: bool,
    is_pro_version: bool,
    blacklisted: Set[str],
    is_readonly: bool = False,
    activation_map: Optional[Dict[str, Any]] = None,
) -> Set[str]:
    """Every key the compose shelf posts on this page: the union of `shelf_plugin_scope`.

    `is_readonly` disables every control at once, so the whole page posts nothing and owns
    nothing -- checked here rather than per plugin, exactly as `postable_scope` does.
    """
    if is_readonly:
        return set()

    # models/config.py:61 keys a service's server type off SERVER_TYPE; a stream service renders
    # no usable control for an http-only plugin. Global scope has no single server type.
    is_stream = not global_page and (db_config.get("SERVER_TYPE") or {}).get("value", "http") == "stream"
    if activation_map is None:
        activation_map = get_activation_map()

    scope: Set[str] = set()
    for plugin_id, plugin_data in plugins_data.items():
        scope |= shelf_plugin_scope(
            plugin_id,
            plugin_data,
            db_config,
            global_page=global_page,
            is_pro_version=is_pro_version,
            blacklisted=blacklisted,
            is_stream=is_stream,
            activation_map=activation_map,
        )
    return scope


def postable_scope(
    plugin_data: dict,
    db_config: Dict[str, Dict[str, Any]],
    *,
    global_page: bool,
    is_pro_version: bool,
    blacklisted: Set[str],
    is_readonly: bool = False,
) -> Set[str]:
    """The keys this page's form can actually submit, and is therefore authoritative for.

    Mirrors the `disabled` computation in models/plugin_settings_body.html. A disabled input posts
    nothing, and an in-scope key that is not posted has its row deleted
    (db_methods/config_save.py:592) -- so claiming authority over a key the form cannot send is a
    silent data-destroying bug, not a harmless over-claim.

    `is_readonly` mirrors the template's own top-of-body `is_readonly` branch, which disables
    every field regardless of method or PRO status -- so it is checked first, right beside the
    PRO short-circuit. A `multiple` setting is evaluated on each suffixed row's own stored entry
    (method/global), never the base/suffix-0 row, because that is what the template does in its
    multiples loop -- a plugin.json only names the base, but "PROXY_HOST_2" can be disabled while
    "PROXY_HOST" (suffix 0) is not, or vice versa.

    Deliberately conservative: when in doubt a key is left OUT of scope, which preserves it.
    """
    if is_readonly:
        return set()
    if plugin_data.get("type") == "pro" and not is_pro_version:
        return set()

    settings = plugin_data.get("settings") or {}

    def _passes(base_key: str, data: dict, entry: Dict[str, Any]) -> bool:
        if base_key in blacklisted:
            return False
        if not global_page and data.get("context") != "multisite":
            return False
        method = entry.get("method", "default")
        disabled = not is_editable_method(method, allow_default=True) and (global_page or not entry.get("global"))
        return not disabled

    scope: Set[str] = set()
    seen_bases: Set[str] = set()
    for key, entry in db_config.items():
        base = _base_setting_name(key)
        data = settings.get(base)
        if data is None:
            continue
        seen_bases.add(base)
        if _passes(base, data, entry):
            scope.add(key)

    # A declared setting with no stored row at all (suffixed or not) has no method to be
    # disabled by -- default it to "default" (editable) and keep it, same conservative-when-in-
    # doubt contract as before: a key that was never written cannot be deleted.
    for key, data in settings.items():
        if key in seen_bases:
            continue
        if _passes(key, data, {}):
            scope.add(key)

    return scope


def postable_template_scope(
    template_data: dict,
    db_config: Dict[str, Dict[str, Any]],
    *,
    blacklisted: Set[str],
    is_readonly: bool = False,
    template_editable: bool = True,
) -> Set[str]:
    """The keys this page's form can actually submit, and is therefore authoritative for.

    Mirrors the `disabled` computation in the stepper markup (models/template_steps_body.html,
    extracted out of the since-deleted easy pane). A disabled input posts nothing, and an
    in-scope key that is not posted has its row deleted (db_methods/config_save.py:592) -- so
    claiming authority over a key the form cannot send is silent data destruction, not a
    harmless over-claim. Deliberately conservative: when in doubt a key is left OUT, which
    preserves it.

    `is_readonly` and `template_editable` mirror the two branches that suppress every field at
    once: the template's own `{% if is_readonly %}{% set disabled = true %}`, and the
    "template in use" notice that renders *instead of* the stepper when the service already
    uses another template it may not edit.

    Candidates are exactly the keys named by a step -- not `template_data["settings"]`, not a
    plugin manifest, and NOT a stored key merely sharing a base name with one. The stepper is a
    flat `{% for setting in step["settings"] %}` emitting one `name="{{ setting }}"` input per
    step-named key (models/template_steps_body.html:115); unlike the per-plugin body
    (models/plugin_settings_body.html:122) it has no `get_multiples` loop, so a stored
    REVERSE_PROXY_HOST_1 is never rendered and never posted even when a step names the base.
    Claiming it here would delete it. A step's list may name a suffixed key directly
    (db_methods/templates.py:82 builds those) -- then and only then is that row in scope, and it
    is judged on its own stored entry.

    That is not sufficient on its own: save_scope.py:39-40 base-matches, so declaring the base
    pulls every stored suffix back into scope whatever this function returns. update_service
    re-injects those rows for `mode == "template"`; the two must stay together.

    There is deliberately no `multisite` context filter and no PRO check -- the stepper has
    neither, and adding one would drop a key the form does post.

    CUSTOM_CONF_* keys are never in scope: update_service strips them from `variables` before
    restore_unowned_settings runs, and they have no db_config rows.
    """
    if is_readonly or not template_editable:
        return set()

    scope: Set[str] = set()
    for step in template_data.get("steps") or []:
        for setting in step.get("settings") or []:
            if setting in blacklisted:
                continue
            # A step-named key with no stored row at all has no method to be disabled by --
            # "default" is editable under allow_default, and a key that was never written
            # cannot be deleted anyway.
            entry = db_config.get(setting) or {}
            method = entry.get("method", "default")
            if is_editable_method(method, allow_default=True) or entry.get("global"):
                scope.add(setting)

    return scope


def update_service(
    service: str,
    variables: Dict[str, str],
    is_draft: bool,
    mode: str,
    clone: str,
    file_setting_names: Dict[str, str],
    *,
    scope: Optional[Set[str]] = None,
    draft_settings: Optional[Dict[str, Optional[bool]]] = None,
    config_token: Optional[str] = None,
):
    """Save one service. ``draft_settings`` is the RAW editor's setting-draft map, keyed
    ``<service>_<KEY>`` under the name this save leaves the service with (app/raw_drafts.py), and
    None for every other pane. ``config_token`` is the ``get_config_token()`` the route read before its
    first query: the save is refused when another change landed since."""
    wait_applying()

    # Drafts a non-RAW clone carries over as drafts; keyed bare until the new name is known.
    cloned_drafts: Dict[str, bool] = {}
    if clone and service == "new" and draft_settings is None:
        clone_drafts = drafted_settings(API_CLIENT.get_service(clone, full=True, methods=True, with_drafts=True, with_setting_drafts=True))
        for key, metadata in clone_drafts.items():
            if key in _CLONE_RESET_KEYS:
                continue
            variables[key] = metadata.get("value", "")
            cloned_drafts[key] = True

    clone_source: Dict[str, Any] = {}
    clone_drafted: Dict[str, Any] = {}
    if clone and service == "new":
        cloned_service_config = {k: v for k, v in API_CLIENT.get_service(clone, full=True, methods=False, with_drafts=True).items()}
        clone_prefix = f"{clone}_"
        clone_source = {key.removeprefix(clone_prefix): value for key, value in cloned_service_config.items()}
        # The RAW page renders the SOURCE's retained drafts, and the new service has none of its own yet.
        if draft_settings is not None:
            clone_drafted = drafted_settings(API_CLIENT.get_service(clone, full=True, methods=True, with_drafts=True, with_setting_drafts=True))

        for key, value in cloned_service_config.items():
            # Strip the clone service prefix from keys so they are recognized as valid setting names
            stripped_key = key.removeprefix(clone_prefix)
            if stripped_key in variables or stripped_key in CLONE_EXCLUDED_SETTINGS:
                continue

            variables[stripped_key] = value

    # Edit check fields and remove already existing ones
    if service != "new":
        db_config = API_CLIENT.get_service(service, full=True, methods=True, with_drafts=True)
    else:
        db_config = API_CLIENT.get_global_settings(full=True, methods=True)

    # The same service with its RAW-editor setting drafts in it: `db_config` holds only the
    # effective values those drafts leave in place. A new service has none of its own.
    draft_config = API_CLIENT.get_service(service, full=True, methods=True, with_drafts=True, with_setting_drafts=True) if service != "new" else {}
    drafted = drafted_settings(draft_config)

    # The pages render a stored secret as a placeholder (models/secret_settings.py): one posted back
    # untouched means "keep it". Swapped back before anything compares, against what the page was
    # rendered from -- the clone SOURCE on /services/new?clone=, else the stored config.
    # The RAW page renders a draft's retained value, so a placeholder there restores from the draft.
    variables = restore_secrets(
        variables,
        clone_source or db_config,
        secret_setting_names(BW_CONFIG.get_plugins_settings()),
        (clone_drafted or drafted) if draft_settings is not None else {},
    )

    service_method = db_config.get("SERVER_NAME", {}).get("method", "ui") if service != "new" else "ui"
    override_method = service_method if is_editable_method(service_method) else "ui"

    was_draft = db_config.get("IS_DRAFT", {"value": "no"})["value"] == "yes"

    old_server_name = variables.pop("OLD_SERVER_NAME", "")
    db_custom_configs = {}
    all_custom_configs = _configs_list_to_dict(API_CLIENT.get_configs(with_drafts=True, with_data=True))
    removed_custom_configs: set[str] = set()
    new_configs = set()
    configs_changed = False

    if mode in ("easy", "template"):
        db_templates = API_CLIENT.get_templates()
        db_custom_configs = all_custom_configs.copy()

        for variable, value in variables.copy().items():
            conf_match = CUSTOM_CONF_RX.match(variable)
            if conf_match:
                del variables[variable]
                key = f"{conf_match['type'].lower()}_{conf_match['name']}"
                if value == db_templates.get(f"{key}.conf"):
                    if db_custom_configs.pop(f"{service}_{key}", None):
                        configs_changed = True
                    continue
                value = value.replace("\r\n", "\n").strip().encode("utf-8")

                new_configs.add(key)
                db_custom_config = db_custom_configs.get(f"{service}_{key}", {"data": None, "method": override_method, "is_draft": False})

                # Membership, not equality: USE_TEMPLATE is an ORDERED LIST while
                # `db_custom_config["template"]` is the SINGLE layer the config came from
                # (db_methods/custom_configs.py). Comparing the two whole-value made every
                # template-provided custom config on a multi-template service unequal, so each
                # one raised the "created via the default method" error and was skipped.
                # `None not in []` matches the old `None != ""` for a real row, so one template
                # and no template both behave exactly as before.
                if not is_editable_method(db_custom_config["method"]) and db_custom_config["template"] not in split_templates(
                    variables.get("USE_TEMPLATE", "")
                ):
                    flash_from_task(
                        DATA,
                        {
                            "content": (
                                translated("services.flash.template_custom_config_cannot_edited_because", key=key, value=db_custom_config["method"])
                                or f"The template Custom config {key} cannot be edited because it has been created via the {db_custom_config['method']} method."
                            ),
                            "type": "error",
                        },
                    )
                    continue
                # `data` is None on the default dict above, which is reached whenever the lookup
                # misses. Two ways for it to miss, both live:
                #  * the config belongs to a template the service does not use -- the overlay is
                #    materialised only for the service's own USE_TEMPLATE
                #    (db_methods/custom_configs.py:218-221), and the per-template page can be
                #    opened for any template, so this is the common one;
                #  * the type carries an underscore -- custom_configs.py:222 keys the overlay
                #    hyphenated ({svc}_modsec-crs_api) while the key built above is underscored,
                #    and the shipped `api` template ships modsec-crs/api.conf.
                # Either way this line raises AttributeError today, inside a worker thread where
                # it would strand DATA["RELOADING"]. The key-format mismatch is out of scope here.
                elif value == (db_custom_config["data"] or b"").strip():
                    continue

                configs_changed = True
                db_custom_configs[f"{service}_{key}"] = {
                    "service_id": variables.get("SERVER_NAME", old_server_name).split(" ")[0],
                    "type": conf_match["type"].lower(),
                    "name": conf_match["name"],
                    "data": value,
                    "method": override_method,
                    "is_draft": db_custom_config.get("is_draft", False),
                }

        # Easy mode's second restore layer, deliberately NOT extended to the template page:
        # restore_unowned_settings (below) covers it with a declared scope instead. Do not
        # unify the two -- this one re-injects indiscriminately, which also stops a legitimate
        # clear of a ui-method setting from going through.
        if mode == "easy" and service != "new":
            for setting, value in db_config.items():
                if setting not in variables:
                    variables[setting] = value["value"]

        for db_custom_config, data in db_custom_configs.copy().items():
            if data["method"] == "default" and data["template"]:
                LOGGER.debug(f"Removing default custom config {db_custom_config} because it is not used anymore.")
                removed_custom_configs.add(db_custom_config)
                del db_custom_configs[db_custom_config]
                continue

            if db_custom_config.startswith(f"{service}_") and db_custom_config.replace(f"{service}_", "", 1) not in new_configs and data["template"]:
                LOGGER.debug(f"Removing custom config {db_custom_config} because it is not used anymore.")
                configs_changed = True
                removed_custom_configs.add(db_custom_config)
                del db_custom_configs[db_custom_config]
                continue

            db_custom_configs[db_custom_config] = {
                "service_id": data["service_id"],
                "type": data["type"],
                "name": data["name"],
                "data": data["data"],
                "method": data["method"],
                "is_draft": data.get("is_draft", False),
            }
            if "checksum" in data:
                db_custom_configs[db_custom_config]["checksum"] = data["checksum"]

    for db_custom_config, data in all_custom_configs.items():
        if data.get("method") == "default" and data.get("template"):
            removed_custom_configs.add(db_custom_config)

    # Which stored settings must survive this save -- see app/models/save_scope.py.
    # `scope=None` keeps the historical method-based behaviour; the per-plugin and
    # per-template pages (S3.2, S3.3) pass the key set they own instead.
    # `restore_skip` is the blacklist plus exactly the keys this page must post itself -- one
    # definition, so a control key added to the shelf cannot be left out of the skip set (or
    # vice versa) and quietly start being restored instead of posted.
    restore_skip = get_blacklisted_settings() | set(control_keys())
    if service != "new" and mode != "easy":
        # USE_TEMPLATE is an ORDERED LIST. The comparison lives in save_scope.templates_unchanged
        # next to the flag it feeds -- read its docstring before touching it: it is deliberately
        # an exact ORDERED compare, and every "smarter" variant is the data-loss path.
        old_template = db_config.get("USE_TEMPLATE", {}).get("value", "")
        new_template = variables.get("USE_TEMPLATE", "")
        variables = restore_unowned_settings(
            variables,
            db_config,
            scope=scope,
            restore_skip=restore_skip,
            template_unchanged=templates_unchanged(old_template, new_template),
            # The stepper has no multiples cloner -- one input per step-named key
            # (models/template_steps_body.html:115 vs models/plugin_settings_body.html:122) -- so
            # a stored REVERSE_PROXY_HOST_1 is never posted, while save_scope.py:39-40
            # base-matches it into the scope declared for REVERSE_PROXY_HOST and would DELETE it.
            # The compose shelf needs no such flag: shelf_plugin_scope drops `multiple`
            # activation keys at source, so no suffix is ever base-matched into its scope.
            preserve_suffixed=mode == "template",
        )

    discarded_draft_edits = set()
    draft_target = (variables.get("SERVER_NAME", "").split() or [old_server_name.split()[0] if old_server_name.split() else service])[0]
    if draft_settings is None:
        discarded_draft_edits = freeze_draft_edits(variables, drafted, db_config)
    elif error := locked_draft_change(draft_settings, draft_config, lambda key: key.removeprefix(f"{draft_target}_")):
        flash_from_task(DATA, {"content": error, "type": "error"})
        DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
        return
    draft_state_changed = any(
        draft_state_changes(desired, draft_config.get(key.removeprefix(f"{draft_target}_"))) for key, desired in (draft_settings or {}).items()
    )

    if mode == "easy" and not BW_CONFIG._Config__ignore_regex_check:
        # An emptied field the setting cannot hold empty takes its default, like typing the default would.
        # Without it check_variables refuses the empty value and the field falls back to the stored (template) one.
        reset_cleared_settings(variables, BW_CONFIG.get_plugins_settings())

    variables_to_check = variables.copy()
    has_file_name_changes = False

    for variable, value in variables.items():
        # The RAW editor posts a draft's retained value, so that is what "unchanged" means for it.
        baseline = (drafted.get(variable) if draft_settings is not None else None) or db_config.get(variable, {"value": None})
        if value == baseline["value"]:
            del variables_to_check[variable]

    for setting_name, file_name in file_setting_names.items():
        current_file_name = str(db_config.get(setting_name, {}).get("file_name", "") or "").strip()
        if file_name != current_file_name:
            has_file_name_changes = True
            break

    # check_variables reports every refusal -- blacklisted, invalid, not editable, unknown
    # template layer, newline, regex failure, empty greylist -- whether the key ends up reverted
    # to its stored value or dropped outright, and a refusal count is exactly what decides
    # whether this save gets an unconditional "success" or a "some values were refused" warning.
    # `refused` is a plain list this call alone appends to, not DATA["TO_FLASH"]: that queue is
    # reset from disk by check_variables's own `load_from_file()` call (models/config.py:183,
    # UIData.load_from_file replaces the list wholesale), so a length taken before the call and
    # one taken after can belong to two different list objects -- comparing them over- or
    # under-counts depending on what happened to be on disk. A value compare has its own false
    # positive besides: check_variables canonicalizes a *valid* value (trim, list rejoin, case),
    # so a legitimate no-op edit can come back equal to the stored value with nothing refused at
    # all (global_settings.py:78-81 documents the same canonicalization fact for its own,
    # unrelated comparison).
    refused: List[str] = []
    variables = BW_CONFIG.check_variables(variables, db_config, variables_to_check, new=service == "new", threaded=True, refused=refused)
    refused_count = len(refused)
    # Same shape as global_settings.py's own `changed_variables`: check_variables canonicalizes
    # or reverts a refused key to its stored value instead of dropping it, so `variables_to_check`
    # alone (what was POSTED) cannot say whether anything actually changed after the check ran.
    changed_variables = {key: value for key, value in variables.items() if key in variables_to_check and value != db_config.get(key, {}).get("value")}

    no_removed_settings = True
    blacklist = get_blacklisted_settings()
    for setting in db_config:
        if setting not in blacklist and setting not in variables:
            no_removed_settings = False
            break

    if (
        no_removed_settings
        and service != "new"
        and was_draft == is_draft
        and not variables_to_check
        and not draft_state_changed
        and not configs_changed
        and not has_file_name_changes
    ):
        draft_notice = f" {draft_edits_discarded()}" if discarded_draft_edits else ""
        flash_from_task(
            DATA,
            {
                "content": (
                    translated(
                        (
                            "services.flash.service_not_edited_because_no_values_or_configs"
                            if mode in ("easy", "template")
                            else "services.flash.service_not_edited_because_no_values"
                        ),
                        service=service,
                    )
                    or f"The service {service} was not edited because no values{' or custom configs' if mode in ('easy', 'template') else ''} were changed."
                )
                + draft_notice,
                "type": "warning",
            },
        )
        DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
        return

    # Posted, then refused -- and nothing else changed (QA-UI M15, service-settings half:
    # global_settings.py:111-118 fixes the same shape for the global-settings save). The check
    # above looks at what was POSTED, so it let this through, and the save used to end on
    # "Configuration successfully saved..., but 1 value(s) were refused." plus "The Scheduler
    # will attempt to apply the changes." for a save that stored nothing.
    if (
        refused_count
        and not changed_variables
        and no_removed_settings
        and service != "new"
        and was_draft == is_draft
        and not configs_changed
        and not has_file_name_changes
    ):
        flash_from_task(
            DATA,
            {
                "content": translated("services.flash.service_not_saved_every_changed_value", service=service)
                or f"The service {service} was not saved: every changed value was refused.",
                "type": "error",
            },
        )
        DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
        return

    if "SERVER_NAME" not in variables:
        if service == "new":
            # The route refuses a creation that posts no name before this task is queued, so a
            # new service reaches here only when `check_variables` DROPPED the posted name
            # (invalid, already in use) -- and it has already said why. Adding "the server name
            # was not provided" on top told the operator the opposite of what happened (QA H6).
            DATA.update({"RELOADING": False, "CONFIG_CHANGED": False})
            return
        variables["SERVER_NAME"] = old_server_name

    operation = None
    error = None

    # Build the final custom config map taking into account removals and additions
    new_server_name = variables.get("SERVER_NAME", "").split(" ")[0]
    old_server_name_splitted = old_server_name.split()
    old_server_id = old_server_name_splitted[0] if old_server_name_splitted and old_server_name_splitted[0] else service
    renamed_service = service != "new" and new_server_name and new_server_name != old_server_id
    # Snapshot BEFORE the re-key loop below, which sets `configs_changed` on a rename whether or not
    # the operator touched a config. Only this value answers "did this submission carry config work
    # of its own", which is what the refused-rename warning further down has to report on.
    submitted_config_changes = configs_changed

    final_custom_configs: dict[str, dict] = {}
    for key, data in all_custom_configs.items():
        if key in removed_custom_configs:
            continue

        # If this config belongs to the service being renamed, rewrite it
        if renamed_service and key.startswith(f"{old_server_id}_"):
            new_key = key.replace(f"{old_server_id}_", f"{new_server_name}_", 1)
            final_custom_configs[new_key] = data | {"service_id": new_server_name}
            configs_changed = True
            continue

        final_custom_configs[key] = data

    # Apply changes from the current edit session (db_custom_configs overrides base)
    for key, data in db_custom_configs.items():
        target_key = key
        target_data = data
        if renamed_service and key.startswith(f"{service}_"):
            target_key = key.replace(f"{service}_", f"{new_server_name}_", 1)
            target_data = data | {"service_id": new_server_name}
            configs_changed = True
        final_custom_configs[target_key] = target_data

    if cloned_drafts:
        draft_settings = {f"{new_server_name}_{key}": state for key, state in cloned_drafts.items()}

    if service == "new":
        old_server_name = variables["SERVER_NAME"]
        operation, error = BW_CONFIG.new_service(
            variables,
            is_draft=is_draft,
            override_method=override_method,
            file_name_map=file_setting_names,
            draft_settings=draft_settings,
            config_token=config_token,
        )
    else:
        operation, error = BW_CONFIG.edit_service(
            old_server_name,
            variables,
            check_changes=(was_draft != is_draft or not is_draft),
            is_draft=is_draft,
            override_method=override_method,
            file_name_map=file_setting_names,
            draft_settings=draft_settings,
            config_token=config_token,
        )

    # Save custom configs after the service edit so the new service id exists, and only when that edit was not refused, for
    # whatever reason (stale token, a conflict, a validation or lock refusal, an API error): a refused save writes nothing, and the page
    # says so, so configs written beside that message would be a lie. For a refused RENAME there is a second reason: `PUT /configs/bulk`
    # replaces every row of the submitted method from a payload already re-keyed to the new name, while the database still holds the
    # OLD service. On SQLite, where the foreign-keys pragma is off, the real rows are deleted and re-inserted against a service that
    # was never created, invisible from then on; and when the refusal is "that name already exists" the target service DOES exist,
    # so on every engine the configs are quietly re-homed onto somebody else's service.
    config_save_failed = False
    if (new_configs or configs_changed) and not error:
        # One path for every submission, rename included. The rename used to take a private
        # per-config create/update loop here, to work around `save_config` hard-deleting the
        # renamed service and its `bw_custom_configs` rows with it. The shared layer now renames
        # the row instead (`db_methods/config_save.py`, `_sc_apply_service_rename`), so that loop
        # bought nothing and cost two things: the `create` answered "already exists" for every
        # surviving config, and the `update` fallback then hit the API's "No values were changed"
        # 400 for any config this submission did not actually change -- which flashed an error on
        # a rename that had fully succeeded and `break`ed out of the loop, silently dropping every
        # remaining entry, including edits made in the same form post.
        serializable_configs = []
        for cfg in final_custom_configs.values():
            cfg_copy = cfg.copy()
            if isinstance(cfg_copy.get("data"), bytes):
                cfg_copy["data"] = cfg_copy["data"].decode("utf-8", errors="replace")
            serializable_configs.append(cfg_copy)
        # The payload is a snapshot of every service's configs read before this save: the API replaces only the rows of the
        # services named here, so a config created for another service in between is neither deleted nor overwritten by the stale copy.
        # The destination only. The retired name was in this scope for configs still keyed to it, but the service edit above is a
        # transaction of its own that has finished by now: a rename re-keyed the rows to the new name (`_sc_apply_service_rename`), and
        # when it was not paired as one the old service was deleted with its rows (`delete_service_rows`), the payload (re-keyed to the
        # new name) carrying the copies. Nothing is left under the retired name that this write has to replace, and the name may
        # belong to another service by now, whose configs a scope that still named it would delete.
        scoped_services = {new_server_name} - {"", "new"}
        try:
            saved = API_CLIENT.bulk_save_configs(
                serializable_configs,
                override_method,
                changed=service != "new" and (was_draft != is_draft or not is_draft),
                services=scoped_services,
            )
            # The configs ARE saved; the API only answers with a message when it has something
            # to report about them (a referenced service that does not exist). Swallowing it
            # left the operator with a green "saved" and a config that matches nothing.
            if message := (saved or {}).get("message"):
                flash_from_task(DATA, {"content": message, "type": "warning"})
        except Exception as e:
            config_save_failed = True
            flash_from_task(
                DATA,
                {
                    "content": translated("flash.error_occurred_while_saving_custom_configs", e=e) or f"An error occurred while saving the custom configs: {e}",
                    "type": "error",
                },
            )
        skipped_config_changes = False
    else:
        # Reached with nothing to save, or with the settings step refused. The extra word is for a refused RENAME only, and only if
        # the submission carried config work of its own: on a rename `configs_changed` is also set by the re-key loop, so testing it
        # here would warn about dropped configs on every refused rename, including the ones that posted no config at all. Any other
        # refusal is flashed below in its own words and says nothing was saved.
        skipped_config_changes = submitted_config_changes and bool(error) and bool(renamed_service)

    if is_service_exists_refusal(operation):
        # `models/config.py` words this refusal itself, in the language of the request: only its kind (a warning) is decided here.
        flash_from_task(DATA, {"content": operation, "type": "warning"})
        operation = None
    elif config_save_failed and not error:
        # The error is flashed already. The service edit stands, but its custom configs did not land: neither
        # "saved" nor "applied" is true, so say neither.
        operation = None
        DATA["CONFIG_CHANGED"] = False
    elif not error:
        server_name = variables["SERVER_NAME"].split(" ")[0]
        if refused_count:
            if service == "new":
                operation = (
                    translated("services.flash.configuration_created_with_refusals", service=server_name, refused_count=refused_count)
                    or f"Configuration created for service {server_name}, but {refused_count} values were refused."
                )
            else:
                operation = (
                    translated("services.flash.configuration_saved_with_refusals", service=server_name, refused_count=refused_count)
                    or f"Configuration saved for service {server_name}, but {refused_count} values were refused."
                )
        else:
            if service == "new":
                operation = (
                    translated("services.flash.configuration_created", service=server_name) or f"Configuration successfully created for service {server_name}."
                )
            else:
                operation = (
                    translated("services.flash.configuration_saved", service=server_name) or f"Configuration successfully saved for service {server_name}."
                )

    if operation:
        if error:
            flash_from_task(DATA, {"content": operation, "type": "error"})
        else:
            flash_from_task(DATA, {"content": operation, "type": "warning" if refused_count else "success"})
            if discarded_draft_edits:
                flash_from_task(DATA, {"content": draft_edits_discarded(), "type": "warning"})
            flash_from_task(
                DATA,
                {
                    "content": translated("flash.scheduler_will_attempt_apply_changes") or "The Scheduler will attempt to apply the changes.",
                    "type": "success",
                    "save": False,
                },
            )

    if skipped_config_changes:
        # After the refusal, not before it: the operator reads the cause, then its consequence.
        flash_from_task(
            DATA,
            {
                "content": translated("services.flash.custom_configs_not_saved_because_rename")
                or "The custom configs were not saved because the rename was refused.",
                "type": "warning",
            },
        )

    DATA["RELOADING"] = False


def inject_template_dom_ids(templates_data: Dict[str, dict]) -> Dict[str, dict]:
    """Give every template a DOM-safe, unique `dom_id` -- the API payload carries none.

    Mutates in place and returns the same dict. Shared by the service page and the per-template
    page: the stepper's ids (`navs-steps-<dom_id>-<n>`) and the JS that keys off them come from
    here, so a route that skips this renders a stepper whose navigation silently no-ops. Run it
    over the *whole* templates map before narrowing to one entry, or the dedupe suffix can
    differ between the two pages.
    """
    used_dom_ids = set()

    for template_id, template_data in templates_data.items():
        dom_id = sub(r"[^0-9A-Za-z_-]+", "-", template_id).strip("-")
        if not dom_id:
            dom_id = "template"

        base_dom_id = dom_id
        suffix = 2
        while dom_id in used_dom_ids:
            dom_id = f"{base_dom_id}-{suffix}"
            suffix += 1

        used_dom_ids.add(dom_id)
        template_data["dom_id"] = dom_id

    return templates_data


@lru_cache(maxsize=1)
def core_plugin_order() -> Dict[str, List[str]]:
    """`core/order.json`, the `{phase: [plugin ids]}` map the request-path strip fills pass 2 from.

    Cached: it is a shipped file that only changes with the image, and the strip reads it on every
    service page render. Missing or unreadable is not an error -- the partial documents `{}` as a
    supported value (a service whose `PLUGINS_ORDER_<PHASE>` was overridden with a partial list then
    shows the remainder in the unordered group instead of in the middle; nothing is ever dropped).
    """
    try:
        order = loads((CORE_PLUGINS_PATH / "order.json").read_text(encoding="utf-8"))
    except BaseException as e:  # noqa: B036 -- a strip that cannot be ordered must not 500 the page
        LOGGER.debug(f"Could not read the core plugin order: {e}")
        return {}
    return order if isinstance(order, dict) else {}


# The per-service `PLUGINS_ORDER_<PHASE>` settings the Execution order tab edits, with the
# `order.json` phase each one orders. Only the multisite ones: the global phases (init, timer...)
# cannot differ per service. `LOG_DEFAULT` orders the default server's log phase only.
_ORDER_PHASES_HTTP: Tuple[Tuple[str, str], ...] = (
    ("SET", "set"),
    ("ACCESS", "access"),
    ("SSL_CERTIFICATE", "ssl_certificate"),
    ("HEADER", "headers"),
    ("LOG", "log"),
)
_ORDER_PHASES_STREAM: Tuple[Tuple[str, str], ...] = (
    ("PREREAD", "preread"),
    ("SSL_CERTIFICATE", "ssl_certificate"),
    ("LOG_STREAM", "log_stream"),
)


def execution_order_context(
    db_config: Dict[str, Any],
    settings: Dict[str, Any],
    plugins: Dict[str, Any],
    plugin_order: Dict[str, List[str]],
    attachments: Dict[str, Any],
    *,
    is_stream: bool,
) -> List[Dict[str, Any]]:
    """What the Execution order tab shows and edits, one entry per phase.

    The runtime orders a phase in three passes (bw/lua/bunkerweb/helpers.lua `order_plugins`): the
    ids of the `PLUGINS_ORDER_<PHASE>` setting, then the `order.json` ones not taken yet, then any
    other plugin of the phase alphabetically. The tab edits pass 1 only. Its candidates are the ids
    the setting, its default and `order.json` name for the phase: an external plugin that implements
    the phase without being named anywhere still runs (pass 3) but cannot be listed, since only its
    Lua says it implements the phase.

    Nothing here posts: the tab writes one `PLUGINS_ORDER_<PHASE>` input into the compose form, and
    only for a phase the operator changed.
    """
    phases = []
    for suffix, phase in _ORDER_PHASES_STREAM if is_stream else _ORDER_PHASES_HTTP:
        key = f"PLUGINS_ORDER_{suffix}"
        definition = settings.get(key) or {}
        entry = db_config.get(key) or {}
        default = split_templates(definition.get("default", ""))
        value = split_templates(entry.get("value", definition.get("default", "")) or "")
        candidates = []
        for plugin_id in dict.fromkeys([*value, *default, *(plugin_order.get(phase) or [])]):
            data = plugins.get(plugin_id) or {}
            candidates.append(
                {
                    "id": plugin_id,
                    "name": plugin_text(plugin_id, "meta.name", data.get("name") or plugin_id),
                    "description": plugin_text(plugin_id, "meta.description", data.get("description") or ""),
                    "installed": bool(data),
                    "active": bool(data) and is_plugin_active_for_service(plugin_id, data.get("name", ""), db_config, attachments),
                }
            )
        phases.append(
            {
                "key": key,
                "phase": phase,
                "suffix": suffix,
                "value": value,
                "default": default,
                "candidates": candidates,
                "locked": not is_editable_method(entry.get("method", "default"), allow_default=True) and not entry.get("global"),
            }
        )
    return phases


def service_header_context(service: str, rows: List[Dict[str, Any]], db_config: Dict[str, Any]) -> Dict[str, Any]:
    """The header card of a service page: what the services list says about this one service.

    Empty for /services/new. Falls back to the service's own settings when the list could not be
    read, so the card still says Online/Draft and Block/Detect.
    """
    if not service:
        return {}
    # The card is optional: an answer that is not a list of rows costs it its list half, never the page.
    row = next((item for item in rows if isinstance(item, dict) and item.get("id") == service), None) if isinstance(rows, list) else None
    row = row or {}
    method = row.get("method") or (db_config.get("SERVER_NAME") or {}).get("method") or "ui"
    return {
        "is_draft": bool(row["is_draft"]) if "is_draft" in row else (db_config.get("IS_DRAFT") or {}).get("value") == "yes",
        "security_mode": row.get("security_mode") or (db_config.get("SECURITY_MODE") or {}).get("value") or "block",
        "method": "default" if is_reserved_default_server(row) else method,
        "last_update": _local_iso(row.get("last_update")),
        # Same gate as the list's bulk conversion (convert_services): only a UI or API service can
        # be moved to draft or put online from here, and never the reserved default server.
        "convertible": bool(row) and is_ui_api_method(row.get("method") or "") and not is_reserved_default_server(row),
    }


def draft_service_names(rows: List[Dict[str, Any]]) -> List[str]:
    """The ids of the services the list reports as drafts, for the header's service picker."""
    if not isinstance(rows, list):
        return []
    return sorted(str(row["id"]) for row in rows if isinstance(row, dict) and row.get("id") and row.get("is_draft"))


def _core_template_text(template_id: str, kind: str, fallback: str) -> str:
    return translated(f"templates.name.{template_id}" if kind == "name" else f"services.new.template_desc.{template_id}") or fallback


def render_service_new():
    """GET /services/new: the wizard. Everything it offers is read here, once; a list the API cannot give is named, not shown empty."""
    unavailable: List[str] = []

    def read(family: str, getter, *args, **kwargs):
        try:
            return getter(*args, **kwargs)
        except (ApiClientError, ApiUnavailableError):
            unavailable.append(family)
            return None

    catalog = read("templates", API_CLIENT.get_templates) or {}
    upstream_rows = read("upstreams", API_CLIENT.get_upstreams, limit=500)
    redirect_rows = read("redirects", API_CLIENT.get_redirects, limit=500)
    certificate_rows = read("certificates", API_CLIENT.get_certificates, limit=500)
    service_rows = read("services", API_CLIENT.get_services, with_drafts=True) or []

    def name_of(template_id: str, data: Dict[str, Any]) -> str:
        if template_id in CORE_TEMPLATES:
            return _core_template_text(template_id, "name", template_id)
        return str(data.get("name") or template_id)

    def desc_of(template_id: str, data: Dict[str, Any]) -> str:
        if template_id in CORE_TEMPLATES:
            return _core_template_text(template_id, "desc", "")
        return "" if not data.get("plugin_id") else str(plugin_text(data["plugin_id"], f"templates.{template_id}.name", data.get("name") or ""))

    # "Use template" on the templates page, and a link with ?template=a b: the first layer(s), shown and removable. Never a layer nobody saw.
    start = layers_in_catalog(" ".join(request.args.getlist("template")), catalog)
    return render_template(
        "service_new.html",
        wizard=wizard_data(
            templates=catalog,
            upstreams=upstream_rows,
            redirects=redirect_rows,
            certificates=certificate_rows,
            taken=[row["id"] for row in service_rows if isinstance(row, dict) and row.get("id")],
            start_layers=start,
            name_of=name_of,
            desc_of=desc_of,
            unavailable=unavailable,
        ),
    )


def _pem_refusal_of(certificate: bytes, private_key: bytes) -> str:
    from app.routes.certificates import _pem_refusal

    return _pem_refusal(
        SimpleNamespace(stream=BytesIO(certificate), filename="certificate.pem"), SimpleNamespace(stream=BytesIO(private_key), filename="private-key.pem")
    )


def _lands_in_easy(layers: List[str]) -> bool:
    """Would the page of a service with these layers open in Easy? Asked of the same function that decides it there."""
    if not layers:
        return False
    try:
        templates = API_CLIENT.get_templates()
        settings = BW_CONFIG.get_plugins_settings()
        return bool(
            easy_context(
                {"USE_TEMPLATE": {"value": " ".join(layers), "method": "ui"}},
                templates,
                settings,
                skip=get_blacklisted_settings() | set(control_keys()),
            )["available"]
        )
    except Exception as e:  # noqa: B902 -- Easy is the nicer landing, Compose is always right
        LOGGER.warning(f"Could not tell whether the new service opens in Easy: {e}")
        return False


@services.route("/services/new/create", methods=["POST"])
@login_required
@cors_required
def services_new_create():
    """The wizard's create call: the sequence of models/service_new.py, answered as JSON the page words.

    200 with ``outcome`` complete or partial (the draft exists), 4xx/5xx with ``outcome: none`` (nothing was created).
    """

    def refused(code: str, message: str, status: int):
        return jsonify({"outcome": "none", "refusal": code, "message": message}), status

    if API_CLIENT.readonly:
        return refused("readonly", translated("flash.database_read_only_mode") or "Database is in read-only mode", 403)
    if is_readonly_request(API_CLIENT.readonly):
        return refused("readonly", translated("flash.do_not_have_write_permission") or "You do not have the write permission", 403)

    parsed, problem = parse_new_service(request.get_json(silent=True))
    if parsed is None:
        return refused("invalid", problem, 400)
    if any(is_default_server(name) for name in parsed["names"]):
        return refused(
            "invalid", translated("services.flash.default_server_reserved", default_server_id=DEFAULT_SERVER_ID) or DEFAULT_SERVER_RESERVED_MESSAGE, 400
        )

    result = create_service_sequence(API_CLIENT, parsed, pem_refusal=_pem_refusal_of)
    if result["outcome"] == "none":
        status = {"stale": 409, "invalid": 400, "api": 400, "unavailable": 503}.get(result["refusal"], 400)
        return jsonify(result), status

    # The service exists: where to go. Complete: its page, in Easy when the layers have steps (Compose otherwise), with `created=1`
    # so the page says it is a draft and where "Put online" is. Partial: the tab that finishes the first step left undone.
    service = result["service"]
    if result["outcome"] == "complete":
        arguments = {"created": 1}
        if _lands_in_easy(parsed["templates"]):
            arguments["mode"] = "easy"
        result["next"] = url_for("services.services_service_page", service=service, **arguments)
    else:
        tab = finish_tab(result["todo"])
        result["next"] = url_for("services.services_service_page", service=service, created=1) + (f"#{tab}" if tab else "")
    return jsonify(result)


@services.route("/services/<string:service>", methods=["GET", "POST"])
@login_required
def services_service_page(service: str):
    token = None
    if request.method == "POST":
        # Before the first query of the save, so a change that lands while this one is prepared makes the save refuse instead of being overwritten.
        try:
            token = API_CLIENT.get_config_token()
        except (ApiClientError, ApiUnavailableError):
            return handle_error(translated("services.flash.could_not_fetch_services_configuration") or "Could not fetch services configuration.", "services")
    try:
        services = BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",))["SERVER_NAME"].split()
    except Exception:
        flash(translated("services.flash.could_not_fetch_services_configuration") or "Could not fetch services configuration.", "error")
        services = []
    service_exists = service in services

    if service != "new" and not service_exists:
        flash(translated("flash.service_does_not_exist", service=service) or f"Service {service} does not exist.", "error")
        return redirect(url_for("services.services_page"))

    if request.method == "POST":
        if API_CLIENT.readonly:
            return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "services")
        # Same reason as the global settings page: the `is_readonly` handed to `postable_shelf_scope`
        # below only applies in `compose` mode on an EXISTING service. `easy`/`advanced`/`raw`, and
        # every save of "new", keep `scope=None`, so without this a session without `write` creates
        # and edits services at will.
        if is_readonly_request(API_CLIENT.readonly):
            return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "services")

        DATA.load_from_file()

        # Check variables
        variables = request.form.to_dict().copy()
        del variables["csrf_token"]
        file_setting_names = extract_file_setting_names(variables)

        # Resolved centrally against this page's own GET default, so an unrecognised `mode` saves
        # the way the pane it renders posts. See resolve_save_mode.
        mode = resolve_save_mode(request.args.get("mode"), "easy")
        clone = request.args.get("clone", "")

        # Setting drafts travel as two JSON lists the RAW editor posts beside its values; any
        # other pane posting them is refused rather than silently drafting keys it never showed.
        # A RAW post without them changes no draft state, like every other pane.
        raw_draft_value = variables.pop(RAW_DRAFT_SETTINGS, None)
        raw_present_value = variables.pop(RAW_PRESENT_SETTINGS, None)
        if mode != "raw" and (raw_draft_value is not None or raw_present_value is not None):
            return handle_error(metadata_raw_only(), "services")

        draft_settings = None
        if mode == "raw":
            server_name = variables.get("SERVER_NAME", variables.get("OLD_SERVER_NAME", "")).split(" ")[0]
            for variable, value in variables.copy().items():
                if variable.endswith("_SERVER_NAME") and variable != "OLD_SERVER_NAME":
                    server_name = value.split(" ")[0]
            for variable in variables.copy():
                if variable.startswith(f"{server_name}_"):
                    variables[variable.replace(f"{server_name}_", "", 1)] = variables.pop(variable)

            # Keyed under the name the save leaves the service with, which is what save_config
            # sees once a rename has been applied in place (config_save._sc_apply_service_rename).
            draft_target = (variables.get("SERVER_NAME", "").split() or [service if service != "new" else ""])[0]
            draft_source = clone if service == "new" else service
            if draft_target and (raw_draft_value is not None or raw_present_value is not None):
                try:
                    saved_drafts = (
                        API_CLIENT.get_service(draft_source, full=True, methods=True, with_drafts=True, with_setting_drafts=True) if draft_source else {}
                    )
                    draft_settings = parse_raw_draft_settings(
                        raw_draft_value,
                        posted_keys=set(variables),
                        service=draft_target,
                        present_value=raw_present_value,
                        existing_draft_keys=existing_draft_keys(saved_drafts),
                        settings=BW_CONFIG.get_plugins_settings(),
                    )
                except (ApiClientError, ApiUnavailableError):
                    return handle_error(translated("services.flash.could_not_fetch_service_api") or "Could not fetch service from the API.", "services")
                except RawDraftSettingsError as error:
                    return handle_error(str(error), "services")

        is_draft = variables.pop("IS_DRAFT", "no") == "yes"

        # Only the compose shelf declares a scope, because only it renders a form that posts a
        # KNOWN subset. `easy`, `advanced` and `raw` keep the historical `scope=None` -- the
        # method-based restore for the first two, "this payload is the complete desired state"
        # for raw. Declaring a scope for a pane that does not render the shelf pairs a partial
        # payload with authority to delete what it never posted. A new service has no stored rows
        # to protect either (update_service skips the restore for it entirely, and db_config
        # would be the GLOBAL config there).
        scope = None
        if mode == "compose" and service != "new":
            try:
                scope_config = API_CLIENT.get_service(service, full=True, methods=True, with_drafts=True)
            except (ApiClientError, ApiUnavailableError):
                return handle_error(translated("services.flash.could_not_fetch_service_api") or "Could not fetch service from the API.", "services")
            try:
                metadata = API_CLIENT.get_metadata()
            except (ApiClientError, ApiUnavailableError):
                metadata = {}
            scope = postable_shelf_scope(
                BW_CONFIG.get_plugins(),
                scope_config,
                global_page=False,
                is_pro_version=metadata.get("is_pro", False),
                blacklisted=get_blacklisted_settings(),
                is_readonly=is_readonly_request(API_CLIENT.readonly),
            )

        # The stream default server's port list, refused here as well as in the API services router
        # (the approved gate asks for both). This page does NOT save through that router --
        # `update_service` goes to `BW_CONFIG.edit_service` -> `save_config` -- so without this the
        # page the operator is told to configure the default server on would accept a port a stream
        # service already listens on, save it, and have it dropped at generation time with the
        # reason in a log nobody is reading. Judged on the merge, because the port and the service
        # that owns it can be saved in different requests.
        # The name this payload asks for, read the way the pane that posted it is read (`raw`
        # re-keys on its own `server_name` above). Empty when the payload carries none, which every
        # curated save does.
        posted_name = (server_name if mode == "raw" else variables.get("SERVER_NAME", "")).split(" ")[0].strip()

        # Nothing may TAKE the reserved id. `POST /services` refuses it (api/app/routers/services.py)
        # and this page creates services too, with no such refusal: in multisite the collision was
        # caught only incidentally, by `models/config.py`'s "already exists" check, which depends on
        # the reserved row being in the roster -- and in single-site it is not.
        if service == "new" and is_default_server(posted_name):
            return handle_error(
                translated("services.flash.default_server_reserved", default_server_id=DEFAULT_SERVER_ID) or DEFAULT_SERVER_RESERVED_MESSAGE, "services"
            )

        # Refused HERE rather than in the queued task: the task runs without a request, so it
        # cannot translate, and the operator would first be shown "Creating configuration for
        # service ..." for a service that was never going to exist. The form marks the field
        # `required`, so only a hand-made POST gets this far.
        if service == "new" and not variables.get("SERVER_NAME", "").strip():
            return handle_error(
                translated("services.flash.server_name_missing") or "The service was not created because the server name was not provided.", "services"
            )

        # A name that is already taken is refused HERE, before anything is queued: the task would
        # refuse it too, but only after a detour through /loading that ended on the EXISTING
        # service with a success banner beside the refusal. Back to the form, with the reason.
        if service == "new" and posted_name in services:
            # The New service dialog posts with `fetch`, which follows a redirect and so loads the form itself:
            # the flash below is shown to that discarded response and the user lands on an empty form, told
            # nothing. It gets the message back instead and shows it in the dialog (the page already refuses
            # the names it knows; this is the race, and a name created in another tab).
            if request.headers.get("X-Requested-With", "").lower() == "xmlhttprequest":
                return (
                    jsonify({"message": translated("services.flash.service_already_exists", service=posted_name) or f"Service {posted_name} already exists."}),
                    409,
                )
            flash(translated("services.flash.service_already_exists", service=posted_name) or f"Service {posted_name} already exists.", "error")
            return redirect(url_for("services.services_service_page", service="new", **({"clone": clone} if clone else {})))

        # The raw editor posts one hidden input per line, so a key typed twice arrives twice, and
        # `to_dict()` keeps only the FIRST value: the line the operator just added was dropped
        # without a word, and the save ended on "no values were changed". Name the keys instead.
        if mode == "raw":
            repeated = sorted(
                key for key in request.form if key not in ("csrf_token", RAW_DRAFT_SETTINGS, RAW_PRESENT_SETTINGS) and len(set(request.form.getlist(key))) > 1
            )
            if repeated:
                flash(
                    translated("services.flash.raw_repeated_settings", settings=", ".join(repeated))
                    or f"Nothing was saved: these settings are set more than once with different values: {', '.join(repeated)}. Keep one line for each.",
                    "error",
                )
                return redirect(url_for("services.services_service_page", service=service, **request.args.to_dict()))

        # Id ONLY here, on purpose -- mirrors the API's own PATCH gate (api/app/routers/services.py,
        # the `is_default_server(target)` block below its rename handling). Inertness is decided by
        # the id at RENDER time, whatever the row's method: `http.conf`/`stream.conf` drop the id
        # from the roster by name (`reject("equalto", default_server_id)`), and
        # `default_server_stream_listeners` (default_server.py) reads the reserved service's stream
        # config keyed on `service_configs[DEFAULT_SERVER_ID]` -- also by id. A stored SERVER_TYPE or
        # a stream port on THIS id is therefore stored-and-inert (or opens the catch-all listener
        # unexpectedly) whether the row is the seeded reserved one or an operator's own pre-1.7
        # service that merely took the name -- so both are refused the same way. Only rename/delete/
        # draft are method-aware: those are about WHO may recover the row, not about what the render
        # path does with it.
        if is_default_server(service):
            # Refused, not ignored: the reserved id never reaches either roster loop, so a stored
            # SERVER_TYPE would show on the page and switch nothing.
            if "SERVER_TYPE" in variables:
                return handle_error(
                    translated("services.flash.default_server_type_refused", default_server_id=DEFAULT_SERVER_ID) or DEFAULT_SERVER_SERVER_TYPE_MESSAGE,
                    "services",
                )
            # The rename refusal the API has had since DS-B (api/app/routers/services.py), missing
            # here. This page does NOT save through that router -- `update_service` goes to
            # `BW_CONFIG.edit_service` -> `save_config` -- and a posted SERVER_NAME re-keys the whole
            # payload (`mode == "raw"` above) and then reaches `edit_service`, which pops every
            # `default-server*` key and appends the payload under the new name. `save_config` keeps
            # the reserved row regardless, so the result is not a rename at all: the default server
            # is FORKED into a second, billable service while the operator believes they moved it.
            # Method-aware (unlike the two refusals above): an operator's own pre-1.7 row keeps its
            # rename, since it is a real service and the only way back from a roster `http.conf`
            # already dropped it from by name.
            if posted_name and posted_name != service and _reserved_default_server(service):
                return handle_error(
                    translated("services.flash.default_server_reserved", default_server_id=DEFAULT_SERVER_ID) or DEFAULT_SERVER_RESERVED_MESSAGE, "services"
                )
            try:
                merged = BW_CONFIG.get_config(methods=False, with_drafts=True) | {f"{service}_{key}": value for key, value in variables.items()}
            except Exception:  # nosec B110 - a config the API cannot serve is reported by the save itself
                merged = {}
            # Both lists: an SSL port the port list does not contain is refused the same way a
            # colliding port is, and the page submits the two fields together.
            declared = collect_ports(variables, DEFAULT_SERVER_STREAM_PORTS_SETTING) + collect_ports(variables, DEFAULT_SERVER_STREAM_SSL_PORTS_SETTING)
            refusal = default_server_stream_refusal(merged, declared) if merged else None
            if refusal:
                return handle_error(refusal, "services")

        if refusal := refuse_edit_without_original_name(service, variables):
            return refusal

        DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
        _submit_service_task(
            update_service, service, variables.copy(), is_draft, mode, clone, file_setting_names, scope=scope, draft_settings=draft_settings, config_token=token
        )

        new_service = False
        if service == "new":
            if "SERVER_NAME" not in variables:
                return redirect(url_for("loading", next=url_for("services.services_page")))
            new_service = True
            service = variables["SERVER_NAME"].split(" ")[0]

        arguments = {}
        # Which PANE to come back to, which is not the same question as which save path ran: the
        # user is still looking at whichever tab they submitted from. Keyed off the raw argument
        # so this stays a display decision, and compared against `compose` because that is this
        # page's GET default -- omitting the argument lands back on it.
        requested_mode = request.args.get("mode", "compose")
        if requested_mode != "compose":
            arguments["mode"] = requested_mode
        if request.args.get("type", "all") != "all":
            arguments["type"] = request.args["type"]

        return redirect(
            url_for(
                "loading",
                next=(
                    url_for(
                        "services.services_service_page",
                        service=service,
                    )
                    + f"?{'&'.join([f'{k}={v}' for k, v in arguments.items()])}"
                    if new_service
                    or variables.get("SERVER_NAME", variables.get("OLD_SERVER_NAME", "")).split(" ")[0] == variables.get("OLD_SERVER_NAME", "").split(" ")[0]
                    else url_for("services.services_page")
                ),
                message=translated(
                    (
                        ("loading.services.create_config_draft" if is_draft else "loading.services.create_config")
                        if new_service
                        else ("loading.services.save_config_draft" if is_draft else "loading.services.save_config")
                    ),
                    service=service,
                )
                or f"{'Creating' if new_service else 'Saving'} configuration for {'draft ' if is_draft else ''}service {service}",
            )
        )

    # A new service is a four-step page (models/service_new.py); only a clone still opens the compose form.
    if service == "new" and not request.args.get("clone"):
        return render_service_new()

    # Compose is this page's default pane since S3.4's chrome slice. The SAVE default stays
    # `easy` on purpose -- see resolve_save_mode.
    mode = request.args.get("mode", "compose")
    search_type = request.args.get("type", "all")
    template = request.args.get("template", "low")

    try:
        db_templates = API_CLIENT.get_templates()
    except (ApiClientError, ApiUnavailableError):
        flash(translated("services.flash.could_not_fetch_templates_api") or "Could not fetch templates from the API.", "error")
        db_templates = {}

    inject_template_dom_ids(db_templates)

    try:
        db_custom_configs = _configs_list_to_dict(API_CLIENT.get_configs(with_drafts=True, with_data=True))
    except (ApiClientError, ApiUnavailableError):
        flash(translated("services.flash.could_not_fetch_custom_configs_api") or "Could not fetch custom configs from the API.", "error")
        db_custom_configs = {}

    clone = None
    if service == "new":
        clone = request.args.get("clone", "")
        try:
            db_config = API_CLIENT.get_global_settings(full=True, methods=True)
        except (ApiClientError, ApiUnavailableError):
            flash(translated("flash.could_not_fetch_global_settings_api") or "Could not fetch global settings from the API.", "error")
            db_config = {}

        if clone:
            try:
                clone_service_data = API_CLIENT.get_service(clone, full=True, methods=True, with_drafts=True)
            except (ApiClientError, ApiUnavailableError):
                flash(translated("services.flash.could_not_fetch_service_cloning", clone=clone) or f"Could not fetch service {clone} for cloning.", "error")
                clone_service_data = {}

            for key, setting in clone_service_data.items():
                original_value = db_config.get(key, {}).get("value")
                db_config[key] = setting | {"clone": original_value != setting.get("value")}
            neutralize_clone(db_config)
            for key, value in list(db_custom_configs.items()):
                if key.startswith(f"{clone}_"):
                    db_custom_configs[key.replace(f"{clone}_", f"{service}_", 1)] = value
    else:
        try:
            db_config = API_CLIENT.get_service(service, full=True, methods=True, with_drafts=True)
        except (ApiClientError, ApiUnavailableError):
            flash(translated("services.flash.could_not_fetch_service_api_2", service=service) or f"Could not fetch service {service} from the API.", "error")
            db_config = {}

    # The RAW pane shows setting drafts with their retained value over the same snapshot the
    # compose pane renders (for a clone: already neutralised), so a RAW save of a clone carries
    # the source's drafts over. A new service has no drafts of its own.
    raw_draft_source = clone if service == "new" else service
    try:
        source_drafts = (
            drafted_settings(API_CLIENT.get_service(raw_draft_source, full=True, methods=True, with_drafts=True, with_setting_drafts=True))
            if raw_draft_source
            else {}
        )
    except (ApiClientError, ApiUnavailableError):
        # Fail closed: the effective values alone would make a RAW save clobber a retained draft.
        return handle_error(
            translated("services.flash.could_not_fetch_service_api_2", service=raw_draft_source) or f"Could not fetch service {raw_draft_source} from the API.",
            "services",
        )
    raw_draft_config = db_config | {key: value for key, value in source_drafts.items() if not (clone and key in _CLONE_RESET_KEYS)}

    attachments = build_service_attachments(service)

    # The band only knows what is already attached; the attach picker needs the
    # unattached candidates too, per family, so it fans out to the same four getters.
    attach_candidates: dict = {}
    if service != "new":
        for family, (getter, rows_key) in (
            ("upstream", ("get_upstreams", "upstreams")),
            ("certificate", ("get_certificates", "certificates")),
            ("redirect", ("get_redirects", "redirects")),
            ("workflow", ("get_workflows", "workflows")),
        ):
            try:
                payload = getattr(API_CLIENT, getter)(limit=500)
            except (ApiClientError, ApiUnavailableError):
                attach_candidates[family] = []
                continue
            rows = payload.get(rows_key, [])
            if family == "upstream":
                # An upstream pool can be attached to the same service at more than one
                # path, so an already-attached pool must stay a candidate -- unlike the
                # other families, which only ever attach once.
                attach_candidates[family] = rows
            else:
                already = attached_ids(attachments, family)
                attach_candidates[family] = [row for row in rows if row.get("id") not in already]

    for family in failed_families(attachments):
        flash(translated(_FETCH_FAILED_KEYS[family]) or f"Could not fetch attached {family}s for this service.", "error")

    service_id = "" if service == "new" else service
    default_server = _reserved_default_server(service_id)

    # Easy mode (models/service_easy.py): the steps of the service's templates. None where there is nothing to guide: a
    # new service has no layers yet and the reserved default server has no templates. An Easy URL that cannot be served
    # opens Compose, with the reason shown next to the pill.
    easy = None
    if service_id and not default_server:
        try:
            # Built from the same values the page renders, so masked the same way: the render hook only knows `config`
            # and `templates`, and the Easy context copies their values into its fields and layers.
            plugins_settings = BW_CONFIG.get_plugins_settings()
            ids = secret_ids(plugins_settings)
            easy = easy_context(
                mask_secrets(redact_secrets(db_config, secret_setting_names(plugins_settings)), ids=ids),
                {template_id: mask_template(template, ids=ids) for template_id, template in db_templates.items()},
                plugins_settings,
                skip=get_blacklisted_settings() | set(control_keys()),
                read_only=is_readonly_request(API_CLIENT.readonly),
            )
        except Exception as e:  # noqa: B902 -- the mode is optional, the page is not
            LOGGER.warning(f"Could not build the Easy mode of {service_id}: {e}")
    if mode == "easy" and not (easy and easy["available"]):
        mode = "compose"

    # Header card: the services list's own row for this service (status, mode, method, last update).
    try:
        service_list_rows = API_CLIENT.get_services(with_drafts=True) if service_id else []
    except (ApiClientError, ApiUnavailableError):
        service_list_rows = []
    is_stream = (db_config.get("SERVER_TYPE") or {}).get("value", "http") == "stream"
    try:
        execution_order = (
            execution_order_context(db_config, BW_CONFIG.get_settings(), BW_CONFIG.get_plugins(), core_plugin_order(), attachments, is_stream=is_stream)
            if service_id and not default_server
            else []
        )
    except Exception as e:  # noqa: B902 -- the tab is optional, the page is not
        LOGGER.warning(f"Could not build the execution order of {service_id}: {e}")
        execution_order = []

    return render_template(
        "service_settings.html",
        # Secrets as a placeholder, restored by update_service -- the two always go together.
        config=redact_secrets(db_config, secret_setting_names(BW_CONFIG.get_plugins_settings())),
        raw_draft_config=redact_secrets(raw_draft_config, secret_setting_names(BW_CONFIG.get_plugins_settings())),
        raw_draft_control_keys=sorted(STRUCTURAL_SETTINGS),
        templates=db_templates,
        configs=db_custom_configs,
        clone=clone,
        mode=mode,
        easy=easy,
        just_created=request.args.get("created") == "1",
        type=search_type,
        current_template=template,
        attachments=attachments,
        attach_candidates=attach_candidates,
        service_id=service_id,
        # The explicit `standard` <-> `redirect_only` declaration (ADR open item 3). Empty on the
        # "new" page and on the reserved default server: neither has a mode to declare.
        service_mode=_service_mode_context(service_id, db_config) if service_id and not default_server else {},
        # The compose shelf's required context (models/compose_shelf.html documents why none of
        # it is defaulted): the scope function ITSELF, so the row's markup and the save path can
        # never derive it differently, and the activation map read once here rather than per row
        # -- `is_plugin_active` re-reads it internally and returns {} on a scan failure, which
        # would silently drop every plugin to the USE_<ID> convention.
        shelf_plugin_scope=shelf_plugin_scope,
        activation_map=get_activation_map(),
        control_keys=control_keys,
        global_page=False,
        # What the attach dialog needs to refuse a conflict before the API does; `db_config` adds
        # the inline half of the location namespace (app/models/service_attachments.py).
        resource_conflicts=resource_conflict_context(attachments, service_id, db_config),
        # What the LAYER picker needs to preview an override before the save: how many settings
        # each pair of templates shares. Symmetric, so it covers every order the user can build
        # client-side (app/models/service_attachments.py explains why counts and not key sets).
        template_overlaps=template_overlap_context(db_templates),
        plugin_order=core_plugin_order(),
        # The reserved default server: no attachable-resources band (nothing to attach to a block
        # with no hostname) and a shelf narrowed to the curated subset. `None` everywhere else, and
        # the shelf reads a falsy `allowed_plugins` as "no allowlist".
        default_server=default_server,
        allowed_plugins=DEFAULT_SERVER_PLUGINS if default_server else None,
        service_header=service_header_context(service_id, service_list_rows, db_config),
        # The picker marks these as drafts; same rows as the header card, nothing extra is fetched.
        service_draft_names=draft_service_names(service_list_rows),
        # The header's service picker navigates between services; on /services/new the same list
        # lets the browser refuse a taken name before the form is sent.
        service_names=sorted(services),
        execution_order=execution_order,
        # /services/new checks the name in the browser against the SAME regex `check_variables`
        # applies on save, so a refusal keeps the form instead of costing the operator every
        # field they filled in (QA H6). Empty -- no browser check -- where the save would not
        # check it either.
        server_name_regex=(
            BW_CONFIG.get_settings().get("SERVER_NAME", {}).get("regex", "") if service == "new" and getenv("IGNORE_REGEX_CHECK", "no").lower() != "yes" else ""
        ),
    )


@services.route("/services/<string:service>/plugins/<string:plugin>", methods=["GET", "POST"])
@login_required
def services_plugin_page(service: str, plugin: str):
    """One plugin's settings for one service.

    Renders the plugin's own declared settings only -- it loads no plugin code, which is what
    keeps this out of the threat model that governs plugin-supplied pages (S4).
    """
    token = None
    if request.method == "POST":
        token, refusal = config_token_before_save()
        if refusal:
            return refusal
    # `plugin` is a raw URL path segment -- resolve it by membership in the real plugin set
    # before doing anything else, and never interpolate it into a flash message:
    # flash.html/sidebar-notifications.html render flashes with |safe, so an unvalidated value
    # here is a reflected injection on the trusted UI origin. Membership is strictly tighter
    # than a regex (see resolve_plugin) and the warning below carries the raw value instead.
    all_plugins = BW_CONFIG.get_plugins()
    plugin_data = resolve_plugin(plugin, all_plugins)
    if not plugin_data:
        LOGGER.warning(f"Plugin not found on the service plugin page: {plugin!r}")
        return handle_error(translated("flash.plugin_not_found") or "Plugin not found", "services")

    # The reserved default server exposes a curated subset (utils/default_server.py). The shelf
    # already hides the rest, and this closes the direct URL: a page that saved settings the default
    # server block never renders would be a form that silently does nothing.
    if _reserved_default_server(service) and plugin not in DEFAULT_SERVER_PLUGINS:
        LOGGER.warning(f"Plugin {plugin!r} is not part of the default server subset")
        return handle_error(translated("services.flash.plugin_does_not_apply_default_server") or "This plugin does not apply to the default server", "services")

    try:
        db_config = API_CLIENT.get_service(service, full=True, methods=True, with_drafts=True)
    except (ApiClientError, ApiUnavailableError):
        LOGGER.warning(f"Could not fetch service from the API on the service plugin page: {service!r}")
        return handle_error(translated("services.flash.could_not_fetch_service_api") or "Could not fetch service from the API.", "services")
    if not db_config:
        LOGGER.warning(f"Service not found on the service plugin page: {service!r}")
        return handle_error(translated("services.flash.service_not_found") or "Service not found", "services")

    if request.method == "POST":
        if API_CLIENT.readonly:
            return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "services")
        # Same as the global plugin page: the empty scope below suppresses DELETIONS only
        # (`restore_unowned_settings`, models/save_scope.py:155, only ever ADDS stored keys back),
        # so every posted value still reached `update_service`. `IS_DRAFT` never touches the scope
        # at all -- it is popped below and passed positionally -- so without this gate a forged
        # POST from a session without `write` could take a live service offline.
        if is_readonly_request(API_CLIENT.readonly):
            return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "services")

        DATA.load_from_file()
        variables = request.form.to_dict().copy()
        del variables["csrf_token"]
        file_setting_names = extract_file_setting_names(variables)
        is_draft = variables.pop("IS_DRAFT", "no") == "yes"

        try:
            metadata = API_CLIENT.get_metadata()
        except (ApiClientError, ApiUnavailableError):
            metadata = {}

        # One helper, four call sites -- see app/utils.py:is_readonly_request. The API's own
        # readonly state is already ruled out by the early return above, so in practice this is
        # the transient-user-permission-load-error case.
        is_readonly = is_readonly_request(API_CLIENT.readonly)

        if refusal := refuse_edit_without_original_name(service, variables):
            return refusal

        DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
        _submit_service_task(
            update_service,
            service,
            variables.copy(),
            is_draft,
            "compose",
            "",
            file_setting_names,
            scope=postable_scope(
                plugin_data,
                db_config,
                global_page=False,
                is_pro_version=metadata.get("is_pro", False),
                blacklisted=get_blacklisted_settings(),
                is_readonly=is_readonly,
            ),
            config_token=token,
        )

        return redirect(
            url_for(
                "loading",
                # A rename makes this page's own URL dead (the path param still names the
                # pre-rename service, so the GET would flash "Service not found" next to the
                # success message). Same post-rename destination as the legacy page, :952-960.
                next=(
                    url_for("services.services_plugin_page", service=service, plugin=plugin)
                    if variables.get("SERVER_NAME", service).split(" ")[0] == service
                    else url_for("services.services_page")
                ),
                message=translated("loading.services.save_plugin", plugin=plugin_data["name"], service=service)
                or f"Saving {plugin_data['name']} settings for service {service}",
            )
        )

    return render_template(
        "plugin_settings_page.html",
        plugin=plugin,
        plugin_data=plugin_data | {"id": plugin},
        config=redact_secrets(db_config, secret_setting_names(BW_CONFIG.get_plugins_settings())),
        service_id=service,
        clone=None,
        plugin_picker=plugin_picker_options(all_plugins, service_scope=True, allowed=DEFAULT_SERVER_PLUGINS if _reserved_default_server(service) else None),
        # A purpose-built body for this plugin, or None for the generic grid. GET only -- the
        # POST arm above is untouched on purpose: an override body changes the LAYOUT, never the
        # save path, so `postable_scope` stays the single authority for what this form owns.
        settings_body=plugin_settings_body(plugin),
        settings_body_script=plugin_settings_body_script(plugin),
    )


@services.route("/services/<string:service>/templates/<string:template>", methods=["GET", "POST"])
@login_required
def services_template_page(service: str, template: str):
    """One template's guided steps for one service.

    Renders the template's own declared steps only, and declares the key set they can post
    (postable_template_scope) so a save cannot reach a setting this page never showed.
    """
    token = None
    if request.method == "POST":
        token, refusal = config_token_before_save()
        if refusal:
            return refusal
    try:
        db_templates = API_CLIENT.get_templates()
    except (ApiClientError, ApiUnavailableError):
        LOGGER.warning("Could not fetch templates from the API on the service template page.")
        return handle_error(translated("services.flash.could_not_fetch_templates_api") or "Could not fetch templates from the API.", "services")

    # `template` is a raw URL path segment -- resolve it by membership before anything else and
    # never interpolate it into a flash message (flashes render with |safe). See resolve_template.
    template_data = resolve_template(template, db_templates)
    if not template_data:
        LOGGER.warning(f"Template not found on the service template page: {template!r}")
        return handle_error(translated("services.flash.template_not_found") or "Template not found", "services")

    try:
        db_config = API_CLIENT.get_service(service, full=True, methods=True, with_drafts=True)
    except (ApiClientError, ApiUnavailableError):
        LOGGER.warning(f"Could not fetch service from the API on the service template page: {service!r}")
        return handle_error(translated("services.flash.could_not_fetch_service_api") or "Could not fetch service from the API.", "services")
    if not db_config:
        LOGGER.warning(f"Service not found on the service template page: {service!r}")
        return handle_error(translated("services.flash.service_not_found") or "Service not found", "services")

    template_method = db_config.get("USE_TEMPLATE", {}).get("method", "ui")
    selected_template = db_config.get("USE_TEMPLATE", {}).get("value", "")
    # models/template_steps_body.html:48 -- a service locked to another template renders the
    # "template in use" notice instead of any field, so the form posts nothing at all.
    # Membership: `selected_template` is an ORDERED LIST. Whole-value equality made every
    # attached layer's page render the "template in use" notice instead of its fields on any
    # service whose USE_TEMPLATE row carries a non-editable method (scheduler/autoconf -- i.e.
    # every env-var- or label-driven install), so the form posted nothing at all.
    template_editable = is_editable_method(template_method) or not selected_template or template in split_templates(selected_template)

    if request.method == "POST":
        if API_CLIENT.readonly:
            return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "services")
        # Same as the global plugin page: the empty scope below suppresses DELETIONS only
        # (`restore_unowned_settings`, models/save_scope.py:155, only ever ADDS stored keys back),
        # so every posted value still reached `update_service`. `IS_DRAFT` never touches the scope
        # at all -- it is popped below and passed positionally -- so without this gate a forged
        # POST from a session without `write` could take a live service offline.
        if is_readonly_request(API_CLIENT.readonly):
            return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "services")

        DATA.load_from_file()
        variables = request.form.to_dict().copy()
        del variables["csrf_token"]
        file_setting_names = extract_file_setting_names(variables)
        is_draft = variables.pop("IS_DRAFT", "no") == "yes"

        # One helper, four call sites -- see app/utils.py:is_readonly_request. The API's own
        # readonly state is already ruled out by the early return above, so in practice this is
        # the transient-user-permission-load-error case.
        is_readonly = is_readonly_request(API_CLIENT.readonly)

        if refusal := refuse_edit_without_original_name(service, variables):
            return refusal

        DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
        _submit_service_task(
            update_service,
            service,
            variables.copy(),
            is_draft,
            "template",
            "",
            file_setting_names,
            scope=postable_template_scope(
                template_data,
                db_config,
                blacklisted=get_blacklisted_settings(),
                is_readonly=is_readonly,
                template_editable=template_editable,
            ),
            config_token=token,
        )

        return redirect(
            url_for(
                "loading",
                # `low` step 1 renders SERVER_NAME as an editable, required field, so a rename
                # is a supported save here and it makes this page's own URL dead. Same
                # post-rename destination as the legacy page, :952-960.
                next=(
                    url_for("services.services_template_page", service=service, template=template)
                    if variables.get("SERVER_NAME", service).split(" ")[0] == service
                    else url_for("services.services_page")
                ),
                message=translated("loading.services.save_template", service=service) or f"Saving template settings for service {service}",
            )
        )

    # dom_ids are derived across the whole map, then the page keeps the single pane it renders.
    inject_template_dom_ids(db_templates)

    try:
        db_custom_configs = _configs_list_to_dict(API_CLIENT.get_configs(with_drafts=True, with_data=True))
    except (ApiClientError, ApiUnavailableError):
        flash(translated("services.flash.could_not_fetch_custom_configs_api") or "Could not fetch custom configs from the API.", "error")
        db_custom_configs = {}

    # service_settings.html:5-8 sets these four with {% set %}; this page does not go through it.
    return render_template(
        "template_settings_page.html",
        config=redact_secrets(db_config, secret_setting_names(BW_CONFIG.get_plugins_settings())),
        templates={template: template_data},
        configs=db_custom_configs,
        service_id=service,
        clone=None,
        is_draft=db_config.get("IS_DRAFT", {}).get("value", "no"),
        service_method=db_config.get("SERVER_NAME", {}).get("method", "ui"),
        template_method=template_method,
        selected_template=selected_template,
    )


@services.route("/services/export", methods=["GET"])
@login_required
def services_service_export():
    services = request.args.get("services", "").split(",")
    if not services:
        return handle_error(translated("services.flash.no_services_selected") or "No services selected.", "services", True)

    include_configs = request.args.get("include_configs", "").lower() in ("1", "yes", "true", "on")

    # A reader's export carries no credential: a masked line is a comment, so the file can never be imported as the secret
    db_config = mask_secrets(BW_CONFIG.get_config(methods=False, with_drafts=True), flat=True)

    # A service name may hold `_`: a key belongs to the longest name it starts with, among all of them and not the selected ones only.
    names = sorted(db_config["SERVER_NAME"].split(), key=len, reverse=True)
    owners = {setting: next((name for name in names if setting.startswith(f"{name}_")), None) for setting in db_config}

    def export_service(service: str) -> List[str]:
        if service not in names:
            return [f"# Configuration for {service} not found\n\n"]

        lines = [f"# Configuration for {service}\n"]
        for setting in db_config:
            if owners[setting] == service:
                lines.append(env_setting_line(setting, db_config[setting]) + "\n")
        lines.append("\n")
        return lines

    with ThreadPoolExecutor() as executor:
        futures = executor.map(export_service, services)
        env_lines = list(chain.from_iterable(futures))

    if not env_lines:
        return handle_error(translated("services.flash.no_services_export") or "No services to export.", "services", True)

    env_bytes = "".join(env_lines).encode("utf-8")

    if not include_configs:
        return send_file(BytesIO(env_bytes), mimetype="text/plain", as_attachment=True, download_name="services_export.env")

    selected_services = {service for service in services if service}
    try:
        db_configs = API_CLIENT.get_configs(with_drafts=True, with_data=True)
    except (ApiClientError, ApiUnavailableError):
        return handle_error(
            translated("services.flash.could_not_fetch_custom_configurations_api") or "Could not fetch custom configurations from the API.", "services", True
        )
    configs_payload: List[Dict] = []
    for db_config_row in db_configs:
        service_id = db_config_row.get("service") or None
        if service_id in ("global", ""):
            service_id = None
        if service_id not in selected_services:
            continue
        raw_data = db_config_row.get("data", b"") or b""
        if isinstance(raw_data, bytes):
            try:
                data_str = raw_data.decode("utf-8")
            except UnicodeDecodeError:
                data_str = raw_data.decode("utf-8", errors="replace")
        else:
            data_str = str(raw_data)
        configs_payload.append(
            {
                "service_id": service_id,
                "type": db_config_row["type"].strip().replace("-", "_").lower(),
                "name": db_config_row["name"],
                "data": data_str,
                "is_draft": bool(db_config_row.get("is_draft", False)),
            }
        )

    configs_doc = {
        "version": EXPORT_FORMAT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "configs": configs_payload,
    }

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr("services_export.env", env_bytes)
        zip_file.writestr("configs_export.json", dumps(configs_doc, indent=2, ensure_ascii=False))
    zip_buffer.seek(0)
    return send_file(zip_buffer, mimetype="application/zip", as_attachment=True, download_name="services_export.zip")


@services.route("/services/import", methods=["POST"])
@login_required
def services_service_import():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "services")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "services")

    services_file = request.files.get("services_file")
    if not services_file or not services_file.filename:
        return handle_error(translated("services.flash.no_services_file_uploaded") or "No services file uploaded.", "services", True)

    raw_bytes = services_file.read()
    is_zip = raw_bytes.startswith(b"PK\x03\x04") or (services_file.filename or "").lower().endswith(".zip")

    env_content: Optional[str] = None
    parsed_configs: List[Dict] = []
    configs_parse_errors: List[str] = []

    if is_zip:
        try:
            zip_buffer = BytesIO(raw_bytes)
            with zipfile.ZipFile(zip_buffer, "r") as zip_file:
                entries = {zinfo.filename: zinfo for zinfo in zip_file.infolist() if zinfo.filename in ZIP_ALLOWED_MEMBERS}
                if not entries:
                    return handle_error(
                        translated("services.flash.uploaded_archive_must_contain_services_export")
                        or "The uploaded archive must contain services_export.env and/or configs_export.json.",
                        "services",
                        True,
                    )
                total_uncompressed = sum(zinfo.file_size for zinfo in entries.values())
                if total_uncompressed > ZIP_MAX_UNCOMPRESSED_BYTES or any(zinfo.file_size > ZIP_MAX_UNCOMPRESSED_BYTES for zinfo in entries.values()):
                    return handle_error(
                        translated("services.flash.refusing_extract_archive_uncompressed_size_exceeds")
                        or "Refusing to extract the archive: uncompressed size exceeds the safety limit.",
                        "services",
                        True,
                    )
                env_zinfo = entries.get("services_export.env")
                if env_zinfo is not None:
                    try:
                        env_content = zip_file.read(env_zinfo).decode("utf-8")
                    except UnicodeDecodeError:
                        return handle_error(
                            translated("services.flash.invalid_encoding_services_export_env_inside")
                            or "Invalid encoding for services_export.env inside the archive.",
                            "services",
                            True,
                        )
                json_zinfo = entries.get("configs_export.json")
                if json_zinfo is not None:
                    try:
                        configs_raw = zip_file.read(json_zinfo).decode("utf-8")
                    except UnicodeDecodeError:
                        return handle_error(
                            translated("services.flash.invalid_encoding_configs_export_json_inside")
                            or "Invalid encoding for configs_export.json inside the archive.",
                            "services",
                            True,
                        )
                    parsed_configs, configs_parse_errors = parse_configs_export(configs_raw)
        except zipfile.BadZipFile:
            return handle_error(
                translated("services.flash.uploaded_file_not_valid_zip_archive") or "Uploaded file is not a valid zip archive.", "services", True
            )
    else:
        try:
            env_content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return handle_error(
                translated("services.flash.invalid_file_encoding_please_upload_utf") or "Invalid file encoding. Please upload a UTF-8 file.", "services", True
            )

    services_map: Dict[str, Dict[str, str]] = {}
    parse_errors: List[str] = []
    if env_content:
        if any(line.lstrip().startswith(REDACTED_ENV_PREFIX) for line in env_content.splitlines()):
            return handle_error(
                translated("services.flash.export_redacted_cannot_be_imported") or "The export contains redacted settings and cannot be imported.",
                "services",
                True,
            )
        file_settings = {name for name, data in BW_CONFIG.get_plugins_settings().items() if data.get("type") == "file"}
        services_map, parse_errors = parse_services_export(env_content, file_settings)

    if not services_map and not parsed_configs and not configs_parse_errors:
        return handle_error(
            translated("services.flash.no_services_custom_configurations_found_import") or "No services or custom configurations found in the import file.",
            "services",
            True,
        )

    overwrite_configs = request.form.get("overwrite_configs", "no") == "yes"

    DATA.load_from_file()

    def import_services(
        services_map: Dict[str, Dict[str, str]],
        parse_errors: List[str],
        parsed_configs: List[Dict],
        configs_parse_errors: List[str],
        overwrite_configs: bool,
    ):
        wait_applying()

        for error in parse_errors:
            flash_from_task(DATA, {"content": translated("flash.import_warning", error=error) or f"Import warning: {error}", "type": "error"})

        existing_services = {service["id"] for service in API_CLIENT.get_services(with_drafts=True)}
        base_config = API_CLIENT.get_global_settings(full=True, methods=True)
        created = []
        skipped = []
        failed = []

        for service_id, variables in services_map.items():
            service_variables = variables.copy()
            is_draft = service_variables.pop("IS_DRAFT", "no") == "yes"

            if service_id in existing_services:
                skipped.append(service_id)
                continue

            server_name = service_variables.get("SERVER_NAME", "").strip()
            if not server_name:
                failed.append(f"{service_id} (missing SERVER_NAME)")
                continue

            service_variables = BW_CONFIG.check_variables(service_variables, base_config, service_variables.copy(), new=True, threaded=True)
            server_name = service_variables.get("SERVER_NAME", "").strip()
            if not server_name:
                failed.append(f"{service_id} (invalid SERVER_NAME)")
                continue

            operation, error = BW_CONFIG.new_service(service_variables, is_draft=is_draft, override_method="ui", check_changes=not is_draft)
            if error:
                failed.append(service_id)
                flash_from_task(DATA, {"content": operation, "type": "error"})
                continue

            created.append(server_name.split(" ")[0])

        if created:
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        "services.flash.imported_services" if len(created) > 1 else "services.flash.imported_service", names=", ".join(created)
                    )
                    or f"Imported service{'s' if len(created) > 1 else ''}: {', '.join(created)}",
                    "type": "success",
                },
            )
        if skipped:
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        "services.flash.skipped_existing_services" if len(skipped) > 1 else "services.flash.skipped_existing_service", names=", ".join(skipped)
                    )
                    or f"Skipped existing service{'s' if len(skipped) > 1 else ''}: {', '.join(skipped)}",
                    "type": "warning",
                },
            )
        if failed:
            flash_from_task(
                DATA,
                {
                    "content": translated(
                        "services.flash.failed_import_services" if len(failed) > 1 else "services.flash.failed_import_service", names=", ".join(failed)
                    )
                    or f"Failed to import service{'s' if len(failed) > 1 else ''}: {', '.join(failed)}",
                    "type": "error",
                },
            )

        configs_results = None
        if parsed_configs or configs_parse_errors:
            # Let the scheduler observe the new services before we reference them by service_id.
            wait_applying()
            configs_results = apply_imported_configs(parsed_configs, overwrite_configs, configs_parse_errors)
            flash_import_results(configs_results)

        config_changed = bool(created) or bool(configs_results and (configs_results["created"] or configs_results["overwritten"]))
        DATA.update({"RELOADING": False, "CONFIG_CHANGED": config_changed})

    DATA.update({"RELOADING": True, "LAST_RELOAD": time(), "CONFIG_CHANGED": True})
    _submit_service_task(
        import_services,
        services_map,
        parse_errors,
        parsed_configs,
        configs_parse_errors,
        overwrite_configs,
    )

    message = (
        (translated("loading.services.import_with_configs") or "Importing services and custom configurations")
        if parsed_configs or configs_parse_errors
        else (translated("loading.services.import") or "Importing services")
    )
    return redirect(
        url_for(
            "loading",
            next=url_for("services.services_page"),
            message=message,
        )
    )
