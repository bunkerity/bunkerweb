"""Render-level tests for the home dashboard upgrade (Phase 2): the welcome header +
range-picker, the picker-driven trend tile + area chart mount points, the server-rendered
"Top reasons for blocks" card, and the "Getting started" checklist that hides once every
item is done. Mirrors ``test_reports_components.py``'s render-through-a-bare-Jinja-env
style (no Flask app/request needed for template-only assertions) and its
``_resolves_in_locale`` i18n-resolution helper.
"""

import json
from pathlib import Path
from types import SimpleNamespace

from babel.numbers import format_decimal
from conftest import english  # what a converted template renders for a key
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

from app.utils import human_readable_number

TEMPLATES = Path(__file__).parents[3] / "src" / "ui" / "app" / "templates"
STATIC = TEMPLATES.parent / "static"
LOCALE = json.loads((STATIC / "locales" / "en.json").read_text(encoding="utf-8"))


def _resolves_in_locale(locale, dotted_key):
    node = locale
    for part in dotted_key.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def _base_context(**overrides):
    context = dict(
        columns_preferences_defaults={"reports": {}},
        columns_preferences={},
        is_readonly=True,
        user_readonly=False,
        theme="light",
        script_nonce="nonce",
        style_nonce="nonce",
        current_user=SimpleNamespace(get_id=lambda: "admin"),
        is_pro_version=False,
        pro_diamond_url="/diamond.png",
        memory_info={"total_gb": 8.0, "used_gb": 4.0, "used_percent": 50.0, "available_gb": 4.0, "memory_state": "medium"},
        instances=[],
        services=[],
        plugins={},
        request_errors={},
        request_countries={},
        request_ips={},
        blocked_unique_ips=0,
        time_buckets={},
        home_stats_days=7,
        is_initialized=False,
        first_config_saved=False,
        jobs_count=0,
        jobs_failed=False,
        bans_active=0,
        top_reasons=[],
    )
    context.update(overrides)
    return context


def _render_home(**overrides):
    env = Environment(
        loader=ChoiceLoader(
            [
                DictLoader({"dashboard.html": "{% block content %}{% endblock %}"}),
                FileSystemLoader(TEMPLATES),
            ]
        ),
        autoescape=True,
    )
    env.globals.update(
        csrf_token=lambda: "test-token",
        url_for=lambda endpoint, **_kwargs: f"/{endpoint}",
        isinstance=isinstance,
        is_ui_api_method=lambda _method: True,
        human_readable_number=human_readable_number,
    )
    env.filters["to_iso"] = lambda value: value
    env.filters["decimalformat"] = lambda value, fmt=None: format_decimal(value, fmt, locale="en")
    return env.get_template("home.html").render(**_base_context(**overrides))


# ── Welcome header + range picker ───────────────────────────────────────────────────


def test_home_page_renders_welcome_header_and_range_picker():
    html = _render_home()

    # The page title is the page name, as in the menu ("Home"), not a greeting.
    title = html.split("<h1", 1)[1].split("</h1>", 1)[0]
    assert english("navigation.home") in title
    assert english("dashboard.welcome.greeting") not in html
    assert 'id="home-range"' in html
    for preset_key in ("range_picker.1h", "range_picker.24h", "range_picker.7d", "range_picker.30d"):
        assert _resolves_in_locale(LOCALE, preset_key), preset_key

    # active="7d" (the honest range-picker split -- only the new chart/trend tile are
    # picker-driven, the legacy widgets below stay a fixed 7-day aggregate).
    range_picker_block = html.split('id="home-range"', 1)[1].split("</div>", 1)[0]
    seven_day_button = range_picker_block.split('data-range="7d"', 1)[1].split("</button>", 1)[0]
    assert 'aria-pressed="true"' in seven_day_button


def test_home_page_loads_flatpickr_before_range_picker_js():
    source = (TEMPLATES / "home.html").read_text(encoding="utf-8")

    assert "libs/flatpickr/flatpickr.min.css" in source
    assert "libs/flatpickr/flatpickr.min.js" in source
    assert "js/components/range-picker.js" in source
    assert "js/pages/home-dashboard.js" in source
    assert source.index("libs/flatpickr/flatpickr.min.js") < source.index("js/components/range-picker.js")
    assert source.index("js/components/range-picker.js") < source.index("js/pages/home-dashboard.js")
    # ApexCharts must also precede the script that builds the picker-driven chart.
    assert source.index("libs/apexcharts/apexcharts.min.js") < source.index("js/pages/home-dashboard.js")
    # home.js (the untouched legacy chart script) must be left alone.
    assert "js/pages/home.js" in source


# ── Mini-tile row + picker-driven trend tile / chart mount points ──────────────────


def test_home_page_renders_trend_chip_and_timeseries_chart_mounts():
    """The blocked-requests trend is a chip in the status band, not a KPI tile.

    It was `#home-tile-trend` carrying `bw-kpi-value` until the home-kit reskin
    (`4b3fda4e3`) folded the headline into the status band as `#home-blocked-trend`
    (home.html:105-115). Either way the template's job is unchanged: ship the mount point and
    its i18n key, because home-dashboard.js writes the value from the range picker.
    """
    html = _render_home()

    assert 'id="home-blocked-trend"' in html
    trend_chip = html.split('id="home-blocked-trend"', 1)[1].split("</span>", 1)[0]
    assert english("dashboard.status.trend_vs_prev") in trend_chip
    assert 'id="home-timeseries-chart"' in html
    # chart-area.html emits the hidden `<id>-data` div the chart script reads its series from.
    assert 'id="home-timeseries-chart-data"' in html

    for i18n_key in ("dashboard.status.trend_vs_prev", "dashboard.tile.bans_active", "dashboard.tile.jobs", "dashboard.chart.timeseries.title"):
        assert english(i18n_key) in html, i18n_key
        assert _resolves_in_locale(LOCALE, i18n_key), i18n_key


def test_home_page_mini_tiles_render_honest_values():
    html = _render_home(bans_active=42, jobs_count=5, blocked_unique_ips=7)

    assert human_readable_number(42) in html
    assert ">5<" in html or "5</span>" in html


def test_home_page_renders_a_danger_alert_when_a_job_failed():
    html = _render_home(jobs_failed=True)

    assert 'class="alert alert-danger' in html
    assert 'role="alert"' in html
    assert "One or more jobs failed on their last run." in html
    assert "alert-dismissible fade show" in html
    assert 'data-bs-dismiss="alert"' in html


# ── "Top reasons for blocks" card ───────────────────────────────────────────────────


def test_home_page_top_reasons_card_is_a_client_filled_mount():
    """The card is a mount point now, not a server-rendered table.

    Two tests used to live here, asserting the rows (`modsecurity`, `75.0%`) and the
    `status.no_data` empty state came out of Jinja. Both moved into the browser: home.js fetches
    /home/metrics and hands the rows to the ranked list (top-table.js), which sets every label as
    text -- deliberately, because reason strings are untrusted and must never reach innerHTML --
    and shows the shared empty state when the list is empty. So the template owes exactly three
    things, and passing `top_reasons` into it must change nothing.
    """
    html = _render_home(top_reasons=[{"reason": "modsecurity", "count": 30, "pct": 75.0}])

    assert english("dashboard.card.top_reasons.title") in html
    assert _resolves_in_locale(LOCALE, "dashboard.card.top_reasons.title")
    # The async wrapper home.js hides the spinner on, and the empty ranked-list body it fills.
    assert 'id="requests-reasons-async"' in html
    card = html.split('id="home-card-top-reasons"', 1)[1]
    assert "<div data-rank-body></div>" in card
    # The card renders no row data at all -- if this leaks server-side again, the untrusted
    # reason string is back in a Jinja context instead of behind createTextNode.
    assert "modsecurity" not in html
    assert "75.0%" not in html
    # Both i18n keys the JS writes must still exist for it to resolve.
    assert _resolves_in_locale(LOCALE, "status.no_data")


# ── "Getting started" checklist -- flips per item, hides once all done ─────────────


def test_home_no_longer_renders_a_hardcoded_getting_started_checklist():
    """The four-entry static card is gone: no persistence, no links, and identical for every
    role -- it told a `reader` to activate PRO, which a reader cannot do. Its replacement
    follows the user across pages (models/onboarding_drawer.html), so re-adding a per-page
    copy would put two disagreeing checklists in front of the same operator."""
    html = _render_home(is_initialized=False, first_config_saved=False, services=[], is_pro_version=False)

    assert 'data-i18n="onboarding.title"' not in html
    assert 'data-i18n="onboarding.item.install"' not in html
    assert "checklist" not in html


def test_home_page_checklist_hidden_once_everything_is_done():
    html = _render_home(
        is_initialized=True,
        first_config_saved=True,
        services=[{"id": "svc1", "is_draft": False}],
        is_pro_version=True,
    )

    assert 'data-i18n="onboarding.title"' not in html


# ── Existing widgets stay untouched, just relabeled ─────────────────────────────────


def test_home_page_existing_widgets_still_render_and_are_relabeled_last_days():
    html = _render_home(home_stats_days=7)

    # The legacy period-floating badge is gone (replaced by the welcome header + picker).
    assert "home-period-floating" not in html
    # A plain "last N days" caption now precedes the untouched legacy block.
    assert english("dashboard.window.last_days", days=7) in html
    assert "Last 7 days" in html
    # The untouched widgets (donuts, geo-map, blocking-status chart, news) are all
    # still present and unmodified.
    assert 'id="requests-stats"' in html
    assert 'id="requests-map"' in html
    assert 'id="requests-blocking"' in html
    assert english("dashboard.card.news.title") in html


def test_home_page_charts_follow_the_design_layout():
    """Top IPs and top reasons are ranked lists, the status distribution a stacked bar mount,
    the blocking timeline sits above the map, and the map card carries a Details button that
    stays hidden until home.js has countries to list."""
    html = _render_home()

    for card in ("home-card-top-ips", "home-card-top-reasons"):
        body = html.split(f'id="{card}"', 1)[1]
        assert "bw-rank-card" in body.split(">", 1)[0], card
        assert "data-rank-topn" in body and "<div data-rank-body></div>" in body, card
    assert 'id="requests-ips-data"' in html
    assert '<div id="requests-stats" class="home-stack"></div>' in html
    assert html.index('id="requests-blocking"') < html.index('id="requests-map"')

    map_card = html.split('id="home-card-world-map"', 1)[1].split('id="requests-map"', 1)[0]
    detail = map_card.split("data-map-detail", 1)[1].split(">", 1)[0]
    assert "hidden" in detail
    assert "url_for" not in map_card and "/threatmap" in map_card


def test_home_page_loads_the_shared_chart_components_before_home_js():
    source = (TEMPLATES / "home.html").read_text(encoding="utf-8")

    for script in ("js/components/modal-table.js", "js/components/top-table.js", "js/components/empty-states.js"):
        assert script in source, script
        assert source.index(script) < source.index("filename='js/pages/home.js'"), script


def test_home_page_shows_the_community_plan_with_a_link_to_pro_plans():
    html = _render_home(is_pro_version=False)
    band = html.split('class="sb-col sb-plan"', 1)[1].split('class="sb-divider"', 1)[0]

    assert english("navigation.edition_community") in band
    assert "FREE" not in band
    assert '<a class="sb-link" href="/pro">' in band


def test_home_page_source_never_touches_reports_files():
    """File-ownership guard: this phase must not have edited the reports dashboard
    (owned by a different track)."""
    source = (TEMPLATES / "home.html").read_text(encoding="utf-8")
    assert "reports-overview.js" not in source
    assert "reports.html" not in source
