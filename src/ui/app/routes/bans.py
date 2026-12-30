from collections import Counter, defaultdict
from contextlib import suppress
from datetime import datetime
from io import BytesIO, StringIO
from json import JSONDecodeError, loads
from math import floor
from time import time
from traceback import format_exc
from html import escape, unescape

from flask import Blueprint, Response, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from common_utils import parse_duration_int  # type: ignore
from db_methods.bans import KIND_BAN, KIND_LEASE, ban_kind  # type: ignore
from ip_identity import normalize_ip  # type: ignore

from app.api_client import ApiClientError, ApiUnavailableError
from app.models.instance import encode_search_panes
from app.dependencies import API_CLIENT, BW_CONFIG, BW_INSTANCES_UTILS
from app.i18n import localized_duration, translated
from app.utils import LOGGER, RESERVED_SERVICE_NAMES, csv_safe, csv_writer, flash, is_readonly_request

from app.routes.utils import (
    cors_required,
    get_default_ban_time,
    get_remain,
    handle_error,
    parse_search_panes_dict,
)

bans = Blueprint("bans", __name__)


# Reasons whose ``reason_data`` the Reason column turns into a sentence
# (``static/js/components/security-reason.js``). Everything else is left with its bare reason
# token, so shipping its payload would be bytes nothing reads on every table draw.
_SENTENCE_REASONS = frozenset({"antibot", "crowdsec", "workflows"})


# Column order shared between the table and exports — must stay in sync with bans.js
_BAN_COLUMNS = (
    "date",  # 0
    "ip",  # 1
    "country",  # 2
    "reason",  # 3
    "scope",  # 4
    "service",  # 5
    "end_date",  # 6
    "time_left",  # 7
    "actions",  # 8
)


def _identity(ban):
    """(ip, scope, service): the key a ban lives under. A global ban has no service."""
    scope = ban.get("ban_scope") or "global"
    ip = str(ban.get("ip", ""))
    with suppress(ValueError):
        ip = normalize_ip(ip)  # a ban an older version stored under another spelling is the same ban
    return ip, scope, (ban.get("service") or "") if scope == "service" else ""


def _merge_runtime_leases(bans_list):
    """Add the CrowdSec leases the instances enforce and the database has not learned yet.

    `sync-bans` learns once a minute, so a 30-second lease can live and expire before it is a row. The
    runtime view (`GET /bans/instances`) is the only place such a lease exists. Only leases are added:
    an explicit ban is the operator's decision and always starts in the database. A lease the database
    already holds keeps its durable row. Returns the merged list and how many leases were added.
    """
    try:
        view = API_CLIENT.get_instance_bans()
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.debug(format_exc())
        LOGGER.warning(f"Couldn't get the live bans from the instances: {e}")
        return bans_list, 0

    known = {_identity(ban) for ban in bans_list}
    added = {}
    for reply in (view or {}).values():
        rows = reply.get("data") if isinstance(reply, dict) else None
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or ban_kind(row) != KIND_LEASE or _identity(row) in known:
                continue
            key = _identity(row)
            # Instances promote on their own: the same lease can be on several, keep the longest-lived
            if key not in added or (row.get("exp") or 0) > (added[key].get("exp") or 0):
                added[key] = {**row, "kind": KIND_LEASE}
    return bans_list + list(added.values()), len(added)


def _lease_refresh_enabled():
    """Whether any service turns CrowdSec bans into leases (`CROWDSEC_BAN_REFRESH` above 0)."""
    try:
        config = BW_CONFIG.get_config(global_only=False, methods=False, full=True, filtered_settings=("CROWDSEC_BAN_REFRESH",))
    except (ApiClientError, ApiUnavailableError, KeyError):
        LOGGER.debug(format_exc())
        return False
    for key, value in config.items():
        if key == "CROWDSEC_BAN_REFRESH" or key.endswith("_CROWDSEC_BAN_REFRESH"):
            with suppress(ValueError, TypeError):
                if parse_duration_int(value) > 0:
                    return True
    return False


def _collect_all_bans(runtime_leases=False):
    """Every ban the operator has decided on, enriched with `remain`/`start_date`/`end_date` for
    display. Returns the raw (unfiltered) list.

    `runtime_leases` also merges the CrowdSec leases only the instances know yet
    (`_merge_runtime_leases`); it costs one call per instance, so it is asked for, never assumed.

    Read from the database through the API. It used to scan Redis and fan out to the instances,
    dedup the two, and hope one of them still had the ban: a restarted instance enumerates an empty
    shared dict, and under Redis it only re-materializes a ban when a request from that IP arrives.
    """
    try:
        bans_list = API_CLIENT.get_bans()
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.debug(format_exc())
        LOGGER.error(f"Couldn't get bans from the API: {e}")
        return []

    if runtime_leases:
        bans_list, _ = _merge_runtime_leases(bans_list)

    timestamp_now = time()

    for ban in bans_list:
        ban["kind"] = ban.get("kind") or ban_kind(ban)
        exp = ban.pop("exp", 0)
        if exp == 0 or ban.get("permanent", False):
            ban["remain"] = "permanent"
            ban["permanent"] = True
            ban["end_date"] = "permanent"
        else:
            remain = ("unknown", "unknown") if exp <= 0 else get_remain(exp)
            # get_remain counts minutes upward: a ban under one minute left, which every 30-second
            # CrowdSec lease is, came back as "" and the Time Left cell was empty
            ban["remain"] = remain[0] or "less than a minute"
            ban["start_date"] = datetime.fromtimestamp(floor(ban["date"])).astimezone().isoformat()
            ban["end_date"] = datetime.fromtimestamp(floor(timestamp_now + exp)).astimezone().isoformat()
        # Preserve `exp` for end_date pane filters that still need it
        ban["exp"] = exp

    return bans_list


def _to_float(value, default=0.0):
    try:
        if isinstance(value, (int, float)):
            return float(value)
        if value is None:
            return float(default)
        return float(str(value))
    except Exception:
        return float(default)


def _filter_and_sort_bans(all_bans, search_value, search_panes, order_column_index, order_direction):
    """Apply the same filtering + sorting logic as `/bans/fetch`, returning the
    full filtered list (no pagination)."""

    def filter_by_search_panes(items):
        filtered = items
        for field, selected_values in search_panes.items():
            if not selected_values:
                continue
            if field == "date":
                now = time()

                def date_filter(ban):
                    ban_date = ban.get("date", 0)
                    for val in selected_values:
                        if val == "last_24h" and now - ban_date < 86400:
                            return True
                        if val == "last_7d" and now - ban_date < 604800:
                            return True
                        if val == "last_30d" and now - ban_date < 2592000:
                            return True
                        if val == "older_30d" and now - ban_date >= 2592000:
                            return True
                    return False

                filtered = list(filter(date_filter, filtered))
            elif field == "scope":

                def scope_filter(ban):
                    return ban.get("ban_scope") in selected_values

                filtered = list(filter(scope_filter, filtered))
            elif field == "end_date":

                def end_date_filter(ban):
                    if ban.get("permanent", False) and "future_30d" in selected_values:
                        return True
                    exp = ban.get("exp", 0)
                    if ban.get("permanent", False):
                        return "permanent" in selected_values
                    for val in selected_values:
                        if val == "permanent" and ban.get("permanent", False):
                            return True
                        if val == "next_24h" and exp < 86400:
                            return True
                        if val == "next_7d" and exp < 604800:
                            return True
                        if val == "next_30d" and exp < 2592000:
                            return True
                        if val == "future_30d" and exp >= 2592000:
                            return True
                    return False

                filtered = list(filter(end_date_filter, filtered))
            elif field == "service":

                def service_filter(ban):
                    ban_service = ban.get("service")
                    if ban.get("ban_scope") == "global" or ban_service in (None, ""):
                        ban_service = "_"
                    return str(ban_service) in selected_values

                filtered = list(filter(service_filter, filtered))
            else:
                filtered = [b for b in filtered if str(b.get(field, "N/A")) in selected_values]
        return filtered

    def global_search_filter(ban):
        if search_value == "permanent" and ban.get("permanent", False):
            return True
        return any(search_value in str(ban.get(col, "")).lower() for col in _BAN_COLUMNS)

    filtered_bans = list(filter(global_search_filter, all_bans)) if search_value else list(all_bans)
    filtered_bans = list(filter_by_search_panes(filtered_bans))

    if 0 <= order_column_index < len(_BAN_COLUMNS):
        sort_key = _BAN_COLUMNS[order_column_index]
        if sort_key == "time_left":
            # By remaining seconds (`exp`), permanent bans last in both directions: no ban carries a `time_left` key.
            filtered_bans.sort(
                key=lambda x: float("-inf" if order_direction == "desc" else "inf") if x.get("permanent", False) else _to_float(x.get("exp", 0)),
                reverse=(order_direction == "desc"),
            )
        elif sort_key == "end_date":
            filtered_bans.sort(
                key=lambda x: ("0" if order_direction == "desc" else "z") if x.get("permanent", False) else x.get(sort_key, ""),
                reverse=(order_direction == "desc"),
            )
        elif sort_key == "date":
            filtered_bans.sort(key=lambda x: _to_float(x.get("date", 0.0), 0.0), reverse=(order_direction == "desc"))
        else:
            filtered_bans.sort(key=lambda x: x.get(sort_key, ""), reverse=(order_direction == "desc"))

    return filtered_bans


def _get_filtered_bans(source):
    return _filter_and_sort_bans(
        _collect_all_bans(),
        source.get("search", "").lower(),
        parse_search_panes_dict(source),
        0,
        "desc",
    )


def _get_filtered_report_bans(source):
    if not BW_INSTANCES_UTILS:
        return [], 0

    try:
        config = BW_CONFIG.get_config(methods=False, with_drafts=True) if BW_CONFIG else {}
    except Exception:
        config = {}

    result = BW_INSTANCES_UTILS.get_reports_query(
        start=0,
        length=-1,
        search=source.get("search", "").lower(),
        order_column="date",
        order_dir="desc",
        search_panes=encode_search_panes(parse_search_panes_dict(source)),
        count_only=False,
        include_pane_counts=False,
    )

    targets = []
    seen = set()
    skipped = 0
    for report in result.get("data", []):
        # A report row is no longer proof of a block. Antibot records one for every challenge page
        # it serves, CrowdSec for a served AppSec challenge or captcha, workflows for a redirect --
        # all rows the operator asked to *see* in Reports, none of them a client that was stopped.
        # Without this skip, one click on "Ban all matching reports" from an unfiltered Reports page
        # bans every visitor who was merely shown a captcha, which is the opposite of the intent and
        # is an outage on a feature that is on by default. Keyed on the remediation the plugin
        # recorded rather than on the reason token, so a future plugin that challenges instead of
        # blocking inherits this without editing the file. Mirrors the same guard in
        # ``bunkernet:log()`` (src/common/core/bunkernet/bunkernet.lua), which had the same problem.
        # isinstance and not `(… or {}).get(…)`: ``data`` is whatever JSON the plugin stored, and
        # badbehavior's is an *array* of per-IP increment records (``badbehavior.lua``), which the
        # ban replay carries into the report. ``[].get`` raises AttributeError, and this runs inside
        # a route with no try around it -- a 500 on the very button this guard exists to protect,
        # on a plugin that is on by default. ``security-reason.js`` guards the same shape with
        # ``typeof verdict !== "object"``; the Lua twin gets it free because indexing a Lua array
        # with ``.action`` is nil. Python has no such mercy.
        data = report.get("data")
        if isinstance(data, dict) and str(data.get("action") or "").lower() in ("challenge", "captcha", "redirect"):
            skipped += 1
            continue
        ip = report.get("ip")
        server_name = str(report.get("server_name") or "_")
        ban_scope = "global" if server_name == "_" else "service"
        service = "" if ban_scope == "global" else server_name
        key = (ip, ban_scope, service)
        if key in seen:
            continue
        seen.add(key)
        targets.append(
            {
                "ip": ip,
                "reason": report.get("reason") or "ui",
                "ban_scope": ban_scope,
                "service": service,
                "exp": get_default_ban_time(config, server_name),
            }
        )

    # The caller flashes this: banning fewer IPs than the page lists is correct but surprising, and
    # a silent difference between "1000 reports" and "40 bans" reads as a bug.
    return targets, skipped


@bans.route("/bans", methods=["GET"])
@login_required
def bans_page():
    # Get list of services for the service dropdown in the UI
    services = BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",))["SERVER_NAME"]
    if isinstance(services, str):
        services = services.split()

    return render_template("bans.html", services=services)


_BANS_STATS_TOP_REASONS = 5
# The "Detail" dialog of the reason card asks for the whole ranked list (detail=1); the cap keeps the payload bounded.
_BANS_STATS_DETAIL_REASONS = 200
# `bw_bans.origin` records who wrote the ban: "api" (the UI and the API, one door) and "bwcli" are a
# person; "instance" and "redis" are a plugin on an instance, learned by sync-bans. A reason is free text
# the person types, so it says nothing about who banned.
_MANUAL_ORIGINS = frozenset({"api", "bwcli"})
# Only for a ban that carries no origin (a CrowdSec lease only the instances know, an API that predates it):
# the reasons the add-ban form and the CLI fill in by default.
_MANUAL_REASONS = frozenset({"ui", "manual"})


def _is_manual(ban):
    origin = str(ban.get("origin") or "").lower()
    if origin:
        return origin in _MANUAL_ORIGINS
    return str(ban.get("reason") or "").lower() in _MANUAL_REASONS


@bans.route("/bans/stats", methods=["POST"])
@login_required
@cors_required
def bans_stats():
    """Summary tiles + "bans by reason" breakdown for the bans dashboard header."""
    # Same flag as bans_fetch: the tiles must count what the table shows, runtime-only CrowdSec leases included.
    runtime = request.form.get("runtime_leases") == "1"
    try:
        all_bans = _collect_all_bans(runtime_leases=True) if runtime else _collect_all_bans()
    except BaseException as e:
        LOGGER.debug(format_exc())
        LOGGER.error(f"Couldn't get bans from redis: {e}")
        all_bans = []

    active = len(all_bans)
    expiring_1h = sum(1 for ban in all_bans if not ban.get("permanent", False) and 0 < ban.get("exp", 0) <= 3600)
    countries = len({ban.get("country") for ban in all_bans if ban.get("country")})
    permanent = sum(1 for ban in all_bans if ban.get("permanent", False))

    global_scope = sum(1 for ban in all_bans if ban.get("ban_scope", "global") != "service")
    manual = sum(1 for ban in all_bans if _is_manual(ban))
    ipv6 = sum(1 for ban in all_bans if ":" in str(ban.get("ip") or ""))

    reason_counts = Counter(str(ban.get("reason") or "unknown") for ban in all_bans)
    limit = _BANS_STATS_DETAIL_REASONS if request.form.get("detail") == "1" else _BANS_STATS_TOP_REASONS
    reason_breakdown = [
        {"reason": reason, "count": count, "pct": round(count / active * 100) if active else 0} for reason, count in reason_counts.most_common(limit)
    ]
    # Bounded by the number of country codes; an IP GeoIP placed nowhere has an empty country and is left out.
    country_breakdown = [
        {"country": country, "count": count} for country, count in Counter(str(ban["country"]) for ban in all_bans if ban.get("country")).most_common()
    ]

    time_left = dict.fromkeys(("le_1h", "le_24h", "le_7d", "gt_7d", "permanent"), 0)
    for ban in all_bans:
        exp = ban.get("exp", 0) or 0
        if ban.get("permanent", False):
            time_left["permanent"] += 1
        elif exp <= 3600:
            time_left["le_1h"] += 1
        elif exp <= 86400:
            time_left["le_24h"] += 1
        elif exp <= 604800:
            time_left["le_7d"] += 1
        else:
            time_left["gt_7d"] += 1

    return jsonify(
        {
            "active": active,
            "expiring_1h": expiring_1h,
            "countries": countries,
            "permanent": permanent,
            "global_scope": global_scope,
            "manual": manual,
            "ipv4": active - ipv6,
            "ipv6": ipv6,
            "reason_breakdown": reason_breakdown,
            "country_breakdown": country_breakdown,
            "time_left": time_left,
        }
    )


@bans.route("/bans/timeseries", methods=["POST"])
@login_required
@cors_required
def bans_timeseries():
    """Picker-driven "active bans per interval" series for the panel under the KPI header.

    Same start/end/bucket parsing and the same 400 (bad range) / 503 (API down) mapping as
    ``home_dashboard`` (routes/home.py) -- the panel renders an empty chart rather than
    breaking the page when the API is unreachable.
    """
    try:
        end = int(request.form.get("end") or datetime.now().timestamp())
        start = int(request.form.get("start") or (end - 86400))
        bucket = request.form.get("bucket", "hour")
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Invalid start/end"}), 400

    try:
        timeseries = API_CLIENT.get_bans_timeseries(start=start, end=end, bucket=bucket)
    except ApiClientError as e:
        if e.status_code == 400:
            LOGGER.warning(f"Bans API rejected the timeseries request ({e})")
            return jsonify({"status": "error", "message": str(e) or "Invalid range"}), 400
        LOGGER.warning(f"Bans API unavailable ({e}); the bans timeline will show an empty state")
        return jsonify({"status": "error", "message": "Bans service unavailable"}), 503
    except ApiUnavailableError as e:
        LOGGER.warning(f"Bans API unavailable ({e}); the bans timeline will show an empty state")
        return jsonify({"status": "error", "message": "Bans service unavailable"}), 503

    return jsonify({"status": "success", "timeseries": timeseries})


@bans.route("/bans/fetch", methods=["POST"])
@login_required
@cors_required
def bans_fetch():
    try:
        bans = _collect_all_bans(runtime_leases=True) if request.form.get("runtime_leases") == "1" else _collect_all_bans()
    except BaseException as e:
        LOGGER.debug(format_exc())
        LOGGER.error(f"Couldn't get bans from redis: {e}")
        flash(translated("bans.flash.redis_fetch_failed") or "Failed to fetch bans from Redis, see logs for more information.", "error")
        bans = []

    # DataTables parameters
    draw = int(request.form.get("draw", 1))
    start = max(0, int(request.form.get("start", 0)))
    length = max(1, min(int(request.form.get("length", 10)), 1000))
    search_value = request.form.get("search[value]", "").lower()
    # DataTables includes two leading non-data columns (details-control and select)
    # Adjust incoming index to align with backend data columns
    try:
        order_column_index_dt = int(request.form.get("order[0][column]", 0))
    except Exception:
        order_column_index_dt = 0
    order_column_index = max(order_column_index_dt - 2, 0)
    order_direction = request.form.get("order[0][dir]", "desc")
    search_panes = parse_search_panes_dict(request.form)

    # Local alias kept for the formatter / pane-counts code below
    columns = list(_BAN_COLUMNS)

    # Helper: format a ban for DataTable row
    def format_ban(ban):
        # Defensive: some bans may lack some fields
        return {
            # Offset-aware, like `start_date`/`end_date` in `_collect_all_bans`: a naive ISO string is
            # read by the browser as ITS local time, so the column was shifted by the viewer's UTC
            # offset whenever the UI container's clock (UTC) and the browser's zone differ.
            "date": datetime.fromtimestamp(floor(ban.get("date", 0))).astimezone().isoformat() if ban.get("date") else "N/A",
            "ip": escape(str(ban.get("ip", "N/A"))),
            "country": escape(str(ban.get("country", "N/A"))),
            "reason": escape(str(ban.get("reason", "N/A"))),
            # The verdict the banning plugin recorded, passed through as the dict the DB returns.
            # Not escaped here: the Reason column renders it through the shared
            # `formatSecurityReason` helper, which escapes every value it interpolates exactly
            # once — escaping it twice would print `&#39;` at the user.
            # Sent only for the reasons that helper renders. It ignores every other one, and a
            # badbehavior ban's reason_data is the whole per-IP increment list — shipping that on
            # every draw, for up to 1000 rows a page, would be payload nothing reads.
            "reason_data": (ban.get("reason_data") or {}) if str(ban.get("reason") or "").lower() in _SENTENCE_REASONS else {},
            "kind": KIND_LEASE if ban.get("kind") == KIND_LEASE else KIND_BAN,
            "scope": escape(str(ban.get("ban_scope", "global"))),
            "service": escape(str(ban.get("service") or "_")),
            "end_date": "permanent" if ban.get("permanent", False) else escape(str(ban.get("end_date", "N/A"))),
            "time_left": "permanent" if ban.get("permanent", False) else escape(str(ban.get("remain", "N/A"))),
            # The seconds behind `time_left`, so the browser words the duration in the page's language
            "remaining": 0 if ban.get("permanent", False) else int(ban.get("exp") or 0),
            "permanent": bool(ban.get("permanent", False)),
            "actions": "",  # Actions column for buttons
        }

    filtered_bans = _filter_and_sort_bans(bans, search_value, search_panes, order_column_index, order_direction)

    paginated_bans = filtered_bans if length == -1 else filtered_bans[start : start + length]  # noqa: E203

    # Format for DataTable
    formatted_bans = [format_ban(ban) for ban in paginated_bans]

    # Calculate pane counts (for SearchPanes)
    pane_counts = defaultdict(lambda: defaultdict(lambda: {"total": 0, "count": 0}))

    # Use IP+scope+service as unique ID for bans
    def ban_id(ban):
        service = ban.get("service")
        # Normalize service to "_" for global bans or when service is None
        if ban.get("ban_scope") == "global" or service is None:
            service = "_"
        return f"{ban.get('ip','')}|{ban.get('ban_scope','')}|{service}"  # noqa: E231

    filtered_ids = {ban_id(ban) for ban in filtered_bans}
    for ban in bans:
        for field in columns[1:]:  # skip date
            value = ban.get(field, "N/A")
            # Special handling for service field to normalize global bans
            if field == "service":
                if ban.get("ban_scope") == "global" or value in (None, ""):
                    value = "_"
            if isinstance(value, (dict, list)):
                value = str(value)
            pane_counts[field][value]["total"] += 1
            if ban_id(ban) in filtered_ids:
                pane_counts[field][value]["count"] += 1

    # Prepare SearchPanes options (special formatting for date, country, scope, service, and end_date)
    base_flags_url = url_for("static", filename="img/flags")
    search_panes_options = {}

    # Special handling for date searchpane options
    search_panes_options["date"] = [
        {
            "label": '<span data-i18n="searchpane.last_24h">Last 24 hours</span>',
            "value": "last_24h",
            "total": sum(1 for ban in bans if time() - ban.get("date", 0) < 86400),
            "count": sum(1 for ban in filtered_bans if time() - ban.get("date", 0) < 86400),
        },
        {
            "label": '<span data-i18n="searchpane.last_7d">Last 7 days</span>',
            "value": "last_7d",
            "total": sum(1 for ban in bans if time() - ban.get("date", 0) < 604800),
            "count": sum(1 for ban in filtered_bans if time() - ban.get("date", 0) < 604800),
        },
        {
            "label": '<span data-i18n="searchpane.last_30d">Last 30 days</span>',
            "value": "last_30d",
            "total": sum(1 for ban in bans if time() - ban.get("date", 0) < 2592000),
            "count": sum(1 for ban in filtered_bans if time() - ban.get("date", 0) < 2592000),
        },
        {
            "label": '<span data-i18n="searchpane.older_30d">More than 30 days</span>',
            "value": "older_30d",
            "total": sum(1 for ban in bans if time() - ban.get("date", 0) >= 2592000),
            "count": sum(1 for ban in filtered_bans if time() - ban.get("date", 0) >= 2592000),
        },
    ]

    # Special handling for country searchpane options
    search_panes_options["country"] = []
    for code, counts in pane_counts["country"].items():
        str_code = str(code)
        country_code = str_code.lower()
        # An IP the GeoIP lookup found nothing for is stored with an EMPTY country, not "unknown":
        # without it here the pane asked for `/img/flags/.svg` and labelled the row "— ."
        is_unknown = str_code.lower() in ("", "none", "unknown", "local", "n/a")
        flag_code = "zz" if is_unknown else country_code
        # Show both the alpha-2 code and the translated country name so users can search by either
        code_text = "N/A" if is_unknown else str_code.upper()
        i18n_key = "not_applicable" if is_unknown else str_code.upper()
        fallback_name = "N/A" if is_unknown else str_code
        search_panes_options["country"].append(
            {
                "label": f'<img src="{base_flags_url}/{flag_code}.svg" class="border border-1 p-0 me-1" height="17" />&nbsp;－&nbsp;<span class="me-1"><code>{code_text}</code></span><span data-i18n="country.{i18n_key}">{fallback_name}</span>',
                "value": str_code,
                "total": counts["total"],
                "count": counts["count"],
            }
        )

    # Special handling for scope searchpane options
    search_panes_options["scope"] = [
        {
            "label": '<i class="bx bx-xs bx-globe"></i> <span data-i18n="scope.global">Global</span>',
            "value": "global",
            "total": sum(1 for ban in bans if ban.get("ban_scope") == "global"),
            "count": sum(1 for ban in filtered_bans if ban.get("ban_scope") == "global"),
        },
        {
            "label": '<i class="bx bx-xs bx-server"></i> <span data-i18n="scope.service_specific">Service</span>',
            "value": "service",
            "total": sum(1 for ban in bans if ban.get("ban_scope") == "service"),
            "count": sum(1 for ban in filtered_bans if ban.get("ban_scope") == "service"),
        },
    ]

    # Special handling for service searchpane options
    search_panes_options["service"] = []
    for name, counts in pane_counts["service"].items():
        # "_" is where `service_filter` and the pane counts above file every GLOBAL ban (and a
        # service ban with no service), and the table row renders a global ban as "Global".
        # Labelling this entry "default server" put global bans under a service they never target.
        display_name = '<span data-i18n="scope.global">Global</span>' if (not name or name == "_") else escape(str(name))
        search_panes_options["service"].append(
            {
                "label": display_name,
                "value": str(name),
                "total": counts["total"],
                "count": counts["count"],
            }
        )

    # Special handling for end_date searchpane options
    search_panes_options["end_date"] = [
        {
            "label": '<span data-i18n="searchpane.permanent">Permanent</span>',
            "value": "permanent",
            "total": sum(1 for ban in bans if ban.get("permanent", False) or ban.get("exp", 0) == 0),
            "count": sum(1 for ban in filtered_bans if ban.get("permanent", False) or ban.get("exp", 0) == 0),
        },
        {
            "label": '<span data-i18n="searchpane.next_24h">Next 24 hours</span>',
            "value": "next_24h",
            "total": sum(1 for ban in bans if not ban.get("permanent", False) and ban.get("exp", 0) < 86400),
            "count": sum(1 for ban in filtered_bans if not ban.get("permanent", False) and ban.get("exp", 0) < 86400),
        },
        {
            "label": '<span data-i18n="searchpane.next_7d">Next 7 days</span>',
            "value": "next_7d",
            "total": sum(1 for ban in bans if not ban.get("permanent", False) and ban.get("exp", 0) < 604800),
            "count": sum(1 for ban in filtered_bans if not ban.get("permanent", False) and ban.get("exp", 0) < 604800),
        },
        {
            "label": '<span data-i18n="searchpane.next_30d">Next 30 days</span>',
            "value": "next_30d",
            "total": sum(1 for ban in bans if not ban.get("permanent", False) and ban.get("exp", 0) < 2592000),
            "count": sum(1 for ban in filtered_bans if not ban.get("permanent", False) and ban.get("exp", 0) < 2592000),
        },
        {
            "label": '<span data-i18n="searchpane.future_30d">More than 30 days</span>',
            "value": "future_30d",
            "total": sum(1 for ban in bans if ban.get("permanent", False) or ban.get("exp", 0) >= 2592000),
            "count": sum(1 for ban in filtered_bans if ban.get("permanent", False) or ban.get("exp", 0) >= 2592000),
        },
    ]

    # Add any remaining fields from pane_counts
    for field, values in pane_counts.items():
        if field not in search_panes_options:
            search_panes_options[field] = [
                {
                    "label": escape(str(value)),
                    "value": str(value),
                    "total": counts["total"],
                    "count": counts["count"],
                }
                for value, counts in values.items()
            ]

    # Response
    return jsonify(
        {
            "draw": draw,
            "recordsTotal": len(bans),
            "recordsFiltered": len(filtered_bans),
            "data": formatted_bans,
            "searchPanes": {"options": search_panes_options},
        }
    )


def _bans_export_rows():
    """Collect, filter, and sort bans using the request's search/searchPanes/order
    parameters and return them as plain dict rows ready to be written to CSV/XLSX."""
    bans = _collect_all_bans(runtime_leases=True) if request.args.get("runtime_leases") == "1" else _collect_all_bans()

    search_value = request.args.get("search", "").lower()
    order_column = request.args.get("order_column", "date").strip().lower()
    order_dir = request.args.get("order_dir", "desc").strip().lower()
    if order_dir not in ("asc", "desc"):
        order_dir = "desc"
    try:
        order_column_index = _BAN_COLUMNS.index(order_column)
    except ValueError:
        order_column_index = 0

    search_panes = parse_search_panes_dict(request.args)
    filtered_bans = _filter_and_sort_bans(bans, search_value, search_panes, order_column_index, order_dir)

    rows = []
    for ban in filtered_bans:
        date_value = "N/A"
        ban_date = ban.get("date")
        if ban_date:
            with suppress(Exception):
                date_value = datetime.fromtimestamp(floor(ban_date)).astimezone().isoformat()

        ban_scope = ban.get("ban_scope") or "global"
        service = ban.get("service") or "_"
        if ban_scope == "global" or service in (None, ""):
            service = "_"

        if ban.get("permanent", False):
            end_date = "permanent"
            time_left = "permanent"
        else:
            end_date = unescape(str(ban.get("end_date", "N/A")))
            # `exp` is the seconds left; English keeps the server text, another language gets it reworded.
            time_left = localized_duration(ban.get("exp"), unescape(str(ban.get("remain", "N/A"))))

        rows.append(
            {
                "date": date_value,
                "ip": str(ban.get("ip", "N/A")),
                "country": str(ban.get("country", "N/A")),
                "reason": str(ban.get("reason", "N/A")),
                "scope": ban_scope,
                "service": service,
                "end_date": end_date,
                "time_left": time_left,
                "kind": KIND_LEASE if ban.get("kind") == KIND_LEASE else KIND_BAN,
            }
        )
    return rows


_BAN_EXPORT_HEADERS = (
    "Date",
    "IP Address",
    "Country",
    "Reason",
    "Scope",
    "Service",
    "End Date",
    "Time Left",
    "Kind",
)
_BAN_EXPORT_FIELDS = ("date", "ip", "country", "reason", "scope", "service", "end_date", "time_left", "kind")


@bans.route("/bans/export/csv", methods=["GET"])
@login_required
def bans_export_csv():
    """Export the current filtered+sorted ban list as CSV (all columns, all rows)."""
    try:
        rows = _bans_export_rows()
    except Exception as e:
        LOGGER.error(f"Error collecting bans for CSV export: {e}")
        LOGGER.debug(format_exc())
        return jsonify({"error": "Failed to export bans"}), 500

    output = StringIO()
    writer = csv_writer(output)
    writer.writerow(_BAN_EXPORT_HEADERS)
    for row in rows:
        writer.writerow([row[field] for field in _BAN_EXPORT_FIELDS])

    output.seek(0)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=bunkerweb_bans_{timestamp}.csv"},
    )


@bans.route("/bans/export/excel", methods=["GET"])
@login_required
def bans_export_excel():
    """Export the current filtered+sorted ban list as XLSX (all columns, all rows)."""
    try:
        rows = _bans_export_rows()
    except Exception as e:
        LOGGER.error(f"Error collecting bans for Excel export: {e}")
        LOGGER.debug(format_exc())
        return jsonify({"error": "Failed to export bans"}), 500

    # openpyxl is imported here, not at module scope: it pulls 311 modules and ~120 ms of import
    # time (measured in the UI image, 2026-08-19; 110-210 ms across runs), and this blueprint is
    # registered at startup, so at module scope every UI worker pays that boot cost for an export
    # almost nobody runs.
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Bans"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")

    ws.append(list(_BAN_EXPORT_HEADERS))
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill

    for row in rows:
        ws.append([csv_safe(row[field]) for field in _BAN_EXPORT_FIELDS])

    for column in ws.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            with suppress(Exception):
                if cell.value:
                    max_length = max(max_length, len(str(cell.value)))
        ws.column_dimensions[column_letter].width = min(max_length + 2, 50)

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"bunkerweb_bans_{timestamp}.xlsx",
    )


def _api_ban(ip: str, exp, reason: str, service: str, ban_scope: str) -> str:
    """Ban through the API, which persists the ban before fanning it out to the instances.

    Returns "" on success or the error to surface. The UI never talks to the instances directly:
    the durable row is what survives a restart, and it is also what lets a later convergence pass
    re-push a ban to an instance that was unreachable now.
    """
    payload = {"ip": ip, "exp": int(exp or 0), "reason": reason}
    if ban_scope == "service" and service:
        payload["service"] = service
    try:
        API_CLIENT.ban([payload])
    except (ApiClientError, ApiUnavailableError) as e:
        return str(e)
    return ""


def _crowdsec_admin_only() -> str:
    return translated("bans.flash.unban_crowdsec_admin_only") or "CrowdSec decision removal is restricted to administrators"


def _api_unban(ip: str, service, ban_scope: str) -> str:
    """Unban through the API (durable revoke + fan-out). Returns "" on success."""
    payload = {"ip": ip}
    if ban_scope == "service" and service:
        payload["service"] = service
    try:
        API_CLIENT.unban([payload])
    except ApiClientError as e:
        if e.status_code == 409:
            if not current_user.admin:
                return _crowdsec_admin_only()
            # The API answers a CrowdSec ban with its preview, which this form flow cannot show
            return translated("bans.flash.unban_crowdsec_needs_review") or (
                "this IP is blocked by a CrowdSec ban. Unban it from its row in the table, which shows the CrowdSec decisions that will be deleted."
            )
        return str(e)
    except ApiUnavailableError as e:
        return str(e)
    return ""


@bans.route("/bans/ban", methods=["POST"])
@login_required
def bans_ban():
    # Check database state
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "bans")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "bans")

    selection_mode = request.form.get("selection_mode", "explicit")
    if selection_mode == "filtered":
        if request.form.get("source") != "reports":
            return handle_error(translated("bans.flash.invalid_filtered_ban_source") or "Invalid filtered ban source.", "bans", True)
        bans, skipped_challenges = _get_filtered_report_bans(request.form)
        if skipped_challenges:
            flash(
                translated("bans.flash.skipped_challenged", count=skipped_challenges)
                or f"Skipped {skipped_challenges} report(s) whose client was challenged or redirected rather than blocked.",
                "info",
            )
    elif selection_mode == "explicit":
        raw_bans = request.form.get("bans", "")
        if not raw_bans:
            return handle_error(translated("bans.flash.no_bans") or "No bans.", "bans", True)
        try:
            bans = loads(raw_bans)
        except JSONDecodeError:
            return handle_error(translated("bans.flash.invalid_bans_parameter_bans_ban") or "Invalid bans parameter on /bans/ban.", "bans", True)
    else:
        return handle_error(translated("bans.flash.invalid_ban_selection_mode") or "Invalid ban selection mode.", "bans", True)

    if not bans:
        return handle_error(translated("bans.flash.no_matching_reports") or "No matching reports.", "bans", True)

    for ban in bans:
        # Validate ban structure
        if not isinstance(ban, dict) or "ip" not in ban:
            continue

        # Extract and normalize ban parameters
        ip = ban.get("ip", "")
        reason = ban.get("reason", "ui")
        ban_scope = ban.get("ban_scope", "global")
        if ban_scope not in ("global", "service"):  # only two valid scopes; clamp anything else
            ban_scope = "global"
        service = ban.get("service", "")

        # Validate IP address
        try:
            ip = normalize_ip(ip)  # one address is one ban, whatever its spelling
        except ValueError:
            flash(translated("bans.flash.invalid_ip", ip=ip) or f"Invalid IP address: {ip}", "error")
            continue

        # Check for permanent ban
        if ban.get("end_date") == "0" or ban.get("exp") == 0:
            ban_end = 0
        else:
            ban_end = ban.get("exp", 0)

        # Validate service name for service-specific bans
        if ban_scope == "service":
            if not service or service in RESERVED_SERVICE_NAMES:
                ban_scope = "global"
                service = "unknown"

        # Persist the ban and propagate it to the connected BunkerWeb instances
        resp = _api_ban(ip, ban_end, reason, service, ban_scope)
        if resp:
            LOGGER.error(f"Failed to ban {ip}: {resp}")
            flash(translated("bans.flash.ban_failed", ip=ip, error=resp) or f"Failed to ban {ip}: {resp}", "error")
        else:
            LOGGER.info(f"Banned {ip}")
            flash(translated("bans.flash.ban_success", ip=ip) or f"Banned {ip} successfully.", "success")

    return redirect(
        url_for(
            "loading",
            next=url_for("bans.bans_page"),
            message=translated("loading.bans.ban_other" if len(bans) > 1 else "loading.bans.ban_one", count=len(bans))
            or f"Banning {len(bans)} IP{'s' if len(bans) > 1 else ''}",
        )
    )


@bans.route("/bans/unban", methods=["POST"])
@login_required
def bans_unban():
    # Check database state
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "bans")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "bans")

    selection_mode = request.form.get("selection_mode", "explicit")
    if selection_mode == "filtered":
        if request.form.get("source") != "bans":
            return handle_error(translated("bans.flash.invalid_filtered_unban_source") or "Invalid filtered unban source.", "bans", True)
        unbans = [
            {
                "ip": ban.get("ip"),
                "ban_scope": ban.get("ban_scope", "global"),
                "service": ban.get("service"),
            }
            for ban in _get_filtered_bans(request.form)
        ]
    elif selection_mode == "explicit":
        raw_unbans = request.form.get("ips", "")
        if not raw_unbans:
            return handle_error(translated("bans.flash.no_bans") or "No bans.", "bans", True)
        try:
            unbans = loads(raw_unbans)
        except JSONDecodeError:
            return handle_error(translated("bans.flash.invalid_ips_parameter_bans_unban") or "Invalid ips parameter on /bans/unban.", "bans", True)
    else:
        return handle_error(translated("bans.flash.invalid_unban_selection_mode") or "Invalid unban selection mode.", "bans", True)

    if not unbans:
        return handle_error(translated("bans.flash.no_matching_bans") or "No matching bans.", "bans", True)

    for unban in unbans:
        # Validate unban structure
        if "ip" not in unban:
            continue

        # Extract and normalize unban parameters
        ip = unban.get("ip")
        ban_scope = unban.get("ban_scope", "global")
        service = unban.get("service")

        # Validate IP address
        try:
            ip = normalize_ip(ip)  # one address is one ban, whatever its spelling
        except ValueError:
            flash(translated("bans.flash.invalid_ip", ip=str(ip)) or f"Invalid IP address: {ip}", "error")
            continue

        # Normalize Web UI and default services to global scope
        if service in RESERVED_SERVICE_NAMES:
            ban_scope = "global"
            service = None

        # Revoke the ban durably, then propagate the unban to the instances
        resp = _api_unban(ip, service, ban_scope)
        if resp:
            LOGGER.error(f"Failed to unban {ip}: {resp}")
            flash(translated("bans.flash.unban_failed", ip=ip, error=resp) or f"Failed to unban {ip}: {resp}", "error")
        else:
            LOGGER.info(f"Unbanned {ip}")
            flash(translated("bans.flash.unban_success", ip=ip) or f"Unbanned {ip} successfully.", "success")

    return redirect(
        url_for(
            "loading",
            next=url_for("bans.bans_page"),
            message=translated("loading.bans.unban_other" if len(unbans) > 1 else "loading.bans.unban_one", count=len(unbans))
            or f"Unbanning {len(unbans)} IP{'s' if len(unbans) > 1 else ''}",
        )
    )


@bans.route("/bans/runtime_leases", methods=["POST"])
@login_required
@cors_required
def bans_runtime_leases():
    """Once the page is up: do the instances hold CrowdSec leases the table does not show yet?

    A separate request so the page itself never waits for the instances. `enabled` tells the script to merge
    the runtime view into every later draw; `count` is how many leases that would add right now.
    """
    if not _lease_refresh_enabled():
        return jsonify({"status": "success", "enabled": False, "count": 0})
    try:
        stored = API_CLIENT.get_bans()
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.debug(format_exc())
        LOGGER.error(f"Couldn't get bans from the API: {e}")
        stored = []
    _, count = _merge_runtime_leases(stored)
    return jsonify({"status": "success", "enabled": True, "count": count})


def _json(body, status):
    response = jsonify(body)
    response.status_code = status
    return response


def _json_error(message, status):
    return _json({"status": "error", "message": message}, status)


@bans.route("/bans/crowdsec_unban", methods=["POST"])
@login_required
@cors_required
def bans_crowdsec_unban():
    """Unban through the API and hand the answer to the browser as it is.

    A CrowdSec ban cannot be removed in one step: the API answers 409 with the decisions it is about to
    delete, and the same request is sent again with `remove_crowdsec_decisions`, `confirmed` and
    `decision_keys` once the operator reviewed them. The body of 409, 403 and 502 is the point, so the
    status is kept. Explicit bans keep the form route (`/bans/unban`).
    """
    if API_CLIENT.readonly:
        return _json_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", 403)
    if is_readonly_request(API_CLIENT.readonly):
        return _json_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", 403)

    body = request.get_json(silent=True)
    items = body.get("unbans") if isinstance(body, dict) else None
    if not isinstance(items, list) or not items:
        return _json_error(translated("bans.flash.no_bans") or "No bans.", 400)

    payloads = []
    for item in items:
        if not isinstance(item, dict) or "ip" not in item:
            return _json_error(translated("bans.flash.invalid_ips_parameter_bans_unban") or "Invalid ips parameter on /bans/unban.", 400)
        ip = item["ip"]
        try:
            ip = normalize_ip(ip)  # one address is one ban, whatever its spelling
        except ValueError:
            return _json_error(translated("bans.flash.invalid_ip", ip=str(ip)) or f"Invalid IP address: {ip}", 400)
        payload = {"ip": ip}
        service = item.get("service")
        if item.get("ban_scope") == "service" and service and service not in RESERVED_SERVICE_NAMES:
            payload["service"] = service
        for flag in ("remove_crowdsec_decisions", "confirmed"):
            if flag in item:
                payload[flag] = bool(item[flag])
        if "decision_keys" in item:
            keys = item["decision_keys"]
            if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
                return _json_error(translated("bans.flash.invalid_ips_parameter_bans_unban") or "Invalid ips parameter on /bans/unban.", 400)
            payload["decision_keys"] = keys
        payloads.append(payload)

    # As on 1.6, the CrowdSec decisions (their preview and their removal) are for super administrators (`admin`, not an
    # assigned admin role). The UI reaches the API with the admin API_TOKEN, so the API cannot tell who is asking.
    super_admin = bool(current_user.admin)
    if not super_admin and any(p.get("remove_crowdsec_decisions") or p.get("confirmed") or "decision_keys" in p for p in payloads):
        return _json_error(_crowdsec_admin_only(), 403)

    try:
        status, answer = API_CLIENT.unban_crowdsec(payloads)
    except ApiClientError as e:
        return _json_error(str(e), e.status_code or 400)
    except ApiUnavailableError as e:
        return _json_error(str(e), 502)

    message = answer.get("message") if isinstance(answer.get("message"), str) else ""
    if status == 200:
        return jsonify({"status": "success", "results": answer.get("results", [])})
    if not super_admin and ("preview" in answer or "previews" in answer):
        return _json_error(_crowdsec_admin_only(), 403)
    if status == 403:
        return _json(
            {
                "status": "error",
                "missing_permission": "crowdsec_delete",
                "message": translated("bans.flash.unban_crowdsec_forbidden")
                or "Permission denied. Unbanning a CrowdSec ban needs ban_delete and crowdsec_delete on every CrowdSec connection involved.",
            },
            403,
        )
    reply = {"status": "error", "message": message}
    for key in ("preview", "previews", "results"):
        if key in answer:
            reply[key] = answer[key]
    return _json(reply, status)


@bans.route("/bans/update_duration", methods=["POST"])
@login_required
def bans_update_duration():
    # Check database state
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "bans")
    if is_readonly_request(API_CLIENT.readonly):
        return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "bans")

    selection_mode = request.form.get("selection_mode", "explicit")
    if selection_mode == "filtered":
        if request.form.get("source") != "bans":
            return handle_error(translated("bans.flash.invalid_filtered_duration_source") or "Invalid filtered duration source.", "bans", True)
        duration = request.form.get("duration", "")
        updates = [
            {
                "ip": ban.get("ip"),
                "duration": duration,
                "ban_scope": ban.get("ban_scope", "global"),
                "service": ban.get("service"),
                "custom_exp": request.form.get("custom_exp"),
                "end_date": request.form.get("end_date"),
            }
            for ban in _get_filtered_bans(request.form)
        ]
    elif selection_mode == "explicit":
        raw_updates = request.form.get("updates", "")
        if not raw_updates:
            return handle_error(translated("bans.flash.no_updates") or "No updates.", "bans", True)
        try:
            updates = loads(raw_updates)
        except JSONDecodeError:
            return handle_error(
                translated("bans.flash.invalid_updates_parameter_bans_update_duration") or "Invalid updates parameter on /bans/update_duration.", "bans", True
            )
    else:
        return handle_error(translated("bans.flash.invalid_duration_selection_mode") or "Invalid duration selection mode.", "bans", True)

    if not updates:
        return handle_error(translated("bans.flash.no_matching_bans") or "No matching bans.", "bans", True)

    # Fetch the stored bans to keep each one's original reason across the duration change
    known_bans = {}
    try:
        for ban in API_CLIENT.get_bans():
            ban_key = f"{ban.get('ip')}|{ban.get('ban_scope', 'global')}|{ban.get('service', '_') if ban.get('ban_scope') == 'service' else '_'}"
            known_bans[ban_key] = ban
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.error(f"Couldn't read the existing bans, durations will be updated with the default reason: {e}")

    for update in updates:
        # Validate update structure
        if not isinstance(update, dict) or "ip" not in update or "duration" not in update:
            continue

        # Extract and normalize update parameters
        ip = update.get("ip", "")
        duration = update.get("duration", "")
        ban_scope = update.get("ban_scope", "global")
        service = update.get("service", "")

        if duration not in ("keep", "permanent", "1h", "24h", "1w", "custom"):
            flash(translated("bans.flash.invalid_duration", duration=str(duration)) or f"Invalid ban duration: {duration}", "error")
            continue

        # Validate IP address
        try:
            ip = normalize_ip(ip)  # one address is one ban, whatever its spelling
        except ValueError:
            flash(translated("bans.flash.invalid_ip", ip=ip) or f"Invalid IP address: {ip}", "error")
            continue

        # Calculate new expiration time based on duration ("keep" is resolved below, from the stored ban)
        new_exp = None
        if duration == "permanent":
            new_exp = 0
        elif duration == "1h":
            new_exp = 3600
        elif duration == "24h":
            new_exp = 86400
        elif duration == "1w":
            new_exp = 604800
        elif duration == "custom":
            # `end_date` is authoritative when present: bans.js sends both fields, but it
            # pre-clamps `custom_exp` with `Math.max(0, ...)`, so a past date and a genuinely
            # zero-length one are indistinguishable by the time `custom_exp` alone reaches here.
            # `exp == 0` is the sentinel this route uses for a PERMANENT ban a few lines up, so
            # trusting the clamped value would silently turn a past custom date into one.
            custom_end_date = update.get("end_date")
            if custom_end_date:
                try:
                    end_dt = datetime.fromisoformat(custom_end_date)
                    if end_dt.tzinfo is None:
                        end_dt = end_dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
                    remaining = end_dt.timestamp() - time()
                except (TypeError, ValueError):
                    flash(translated("bans.flash.invalid_custom_end_date", ip=ip) or f"Invalid custom ban end date for {ip}", "error")
                    continue
                if remaining <= 0:
                    flash(
                        translated("bans.flash.custom_end_date_in_past", ip=ip) or f"The custom ban end date for {ip} must be in the future",
                        "error",
                    )
                    continue
                new_exp = int(remaining)
            else:
                custom_exp = update.get("custom_exp", None)
                if custom_exp is not None:
                    try:
                        new_exp = int(custom_exp)
                    except (TypeError, ValueError):
                        flash(translated("bans.flash.invalid_custom_duration", ip=ip) or f"Invalid custom ban duration for {ip}", "error")
                        continue
                    if new_exp <= 0:
                        flash(
                            translated("bans.flash.custom_end_date_in_past", ip=ip) or f"The custom ban end date for {ip} must be in the future",
                            "error",
                        )
                        continue
                else:
                    flash(translated("bans.flash.missing_custom_end_date", ip=ip) or f"Missing custom ban end date for {ip}", "error")
                    continue

        # Validate service name for service-specific bans
        if ban_scope == "service":
            if not service or service in RESERVED_SERVICE_NAMES:
                ban_scope = "global"
                service = "unknown"

        # Fetch existing ban data first to preserve original reason
        original_reason = "ui"  # Default fallback
        ban_key = f"{ip}|{ban_scope}|{service if ban_scope == 'service' else '_'}"
        known = known_bans.get(ban_key)
        if known:
            original_reason = known.get("reason", "ui")

        # The Edit dialog sends a new reason; there is no PATCH, so editing is a re-ban of the same identity
        new_reason = update.get("reason")
        if new_reason is not None:
            new_reason = str(new_reason).strip()[:256]
            # A CrowdSec lease is renewed from its decision: re-banning it would turn it into a manual ban
            if known and ban_kind(known) == KIND_LEASE:
                flash(translated("bans.flash.edit_lease_refused", ip=ip) or f"{ip} is a CrowdSec lease and cannot be edited.", "error")
                continue

        if duration == "keep":
            # The expiry stays what it is: re-ban with the time it has left, or 0 if it is permanent
            if not known:
                flash(translated("bans.flash.ban_not_found", ip=ip) or f"No active ban found for {ip}.", "error")
                continue
            if known.get("permanent", False):
                new_exp = 0
            else:
                new_exp = int(known.get("exp", 0) or 0)
                if new_exp <= 0:  # expired since the page loaded; 0 would make it permanent
                    flash(translated("bans.flash.ban_not_found", ip=ip) or f"No active ban found for {ip}.", "error")
                    continue

        # Re-ban with the new expiry, keeping the original reason unless a new one was given
        ban_resp = _api_ban(ip, new_exp, new_reason or original_reason, service, ban_scope)
        if ban_resp:
            LOGGER.error(f"Failed to update ban duration for {ip}: {ban_resp}")
            flash(translated("bans.flash.update_duration_failed", ip=ip, error=ban_resp) or f"Failed to update ban duration for {ip}: {ban_resp}", "error")
        else:
            LOGGER.info(f"Updated ban duration for {ip}")
            flash(translated("bans.flash.update_duration_success", ip=ip) or f"Updated ban duration for {ip} successfully.", "success")

    return redirect(
        url_for(
            "loading",
            next=url_for("bans.bans_page"),
            message=translated("loading.bans.update_duration_other" if len(updates) > 1 else "loading.bans.update_duration_one", count=len(updates))
            or f"Updating duration for {len(updates)} ban{'s' if len(updates) > 1 else ''}",
        )
    )
