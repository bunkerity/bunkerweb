"""Bans dashboard header (Phase 1B): the new ``POST /bans/stats`` route and the
``bans.html`` tiles/reason-card/alert it feeds.

Route tests follow the module-loader pattern established by ``test_reports_dashboard.py``:
``app.dependencies`` (plus ``openpyxl``/``qrcode``, unavailable in the pared-down unit-test
venv) is stubbed before loading ``bans.py`` so real container-only state never boots.
``_collect_all_bans`` is monkeypatched directly -- it's already exercised by ``bans_fetch``
elsewhere, this route only needs to prove it aggregates that data correctly.

Render tests follow ``test_reports_components.py``'s standalone-Jinja-env pattern.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

from conftest import english  # what a converted template renders for a key
import pytest
from flask import Flask
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "templates"
STATIC = TEMPLATES.parent / "static"


@pytest.fixture(scope="module")
def bans_route():
    """Load bans.py's route module without booting container-only app.dependencies state."""
    client = Mock()
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = client
    dependencies.BW_CONFIG = None
    dependencies.BW_INSTANCES_UTILS = None
    openpyxl = ModuleType("openpyxl")
    openpyxl.Workbook = Mock()
    openpyxl_styles = ModuleType("openpyxl.styles")
    openpyxl_styles.Font = Mock()
    openpyxl_styles.PatternFill = Mock()
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    module_name = "app.routes._bans_stats_test"
    route_path = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "bans.py"
    spec = importlib.util.spec_from_file_location(module_name, route_path)
    module = importlib.util.module_from_spec(spec)
    stubs = {
        "app.dependencies": dependencies,
        "openpyxl": openpyxl,
        "openpyxl.styles": openpyxl_styles,
        "qrcode": qrcode,
        "qrcode.main": qrcode_main,
        module_name: module,
    }
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def route_app(bans_route):
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(bans_route.bans)
    return bans_route, app


def _call_stats(module, app, monkeypatch, bans_list):
    monkeypatch.setattr(module, "_collect_all_bans", lambda: bans_list)
    with app.test_request_context("/bans/stats", method="POST"):
        return module.bans_stats.__wrapped__.__wrapped__()


def test_stats_counts_active_expiring_countries_permanent(route_app, monkeypatch):
    module, app = route_app
    bans_list = [
        {"reason": "manual", "exp": 1800, "permanent": False, "country": "US"},  # expiring <= 1h
        {"reason": "manual", "exp": 3600, "permanent": False, "country": "US"},  # exactly 1h, still counts
        {"reason": "manual", "exp": 7200, "permanent": False, "country": "DE"},  # not expiring soon
        {"reason": "manual", "exp": 0, "permanent": True, "country": "CN"},  # permanent
        {"reason": "manual", "exp": 0, "permanent": True, "country": None},  # permanent, no country
    ]

    response = _call_stats(module, app, monkeypatch, bans_list)
    data = response.get_json()

    assert data["active"] == 5
    assert data["expiring_1h"] == 2
    assert data["countries"] == 3  # US, DE, CN -- None is dropped
    assert data["permanent"] == 2


def test_stats_reason_breakdown_top_n_and_pct(route_app, monkeypatch):
    module, app = route_app
    # 4 CRS, 3 manual, 2 dnsbl, 1 antibot -- 10 total, 4 distinct reasons (under top-5 cap).
    bans_list = (
        [{"reason": "CRS", "exp": 0, "permanent": True, "country": "US"}] * 4
        + [{"reason": "manual", "exp": 0, "permanent": True, "country": "US"}] * 3
        + [{"reason": "dnsbl", "exp": 0, "permanent": True, "country": "US"}] * 2
        + [{"reason": "antibot", "exp": 0, "permanent": True, "country": "US"}] * 1
    )

    response = _call_stats(module, app, monkeypatch, bans_list)
    data = response.get_json()

    assert data["reason_breakdown"] == [
        {"reason": "CRS", "count": 4, "pct": 40},
        {"reason": "manual", "count": 3, "pct": 30},
        {"reason": "dnsbl", "count": 2, "pct": 20},
        {"reason": "antibot", "count": 1, "pct": 10},
    ]


def test_stats_reason_breakdown_capped_at_top_5(route_app, monkeypatch):
    module, app = route_app
    bans_list = [{"reason": f"reason-{i}", "exp": 0, "permanent": True, "country": "US"} for i in range(7)]

    response = _call_stats(module, app, monkeypatch, bans_list)
    data = response.get_json()

    assert len(data["reason_breakdown"]) == 5


def test_stats_empty_when_no_bans(route_app, monkeypatch):
    module, app = route_app

    response = _call_stats(module, app, monkeypatch, [])
    data = response.get_json()

    assert data == {
        "active": 0,
        "expiring_1h": 0,
        "countries": 0,
        "permanent": 0,
        "global_scope": 0,
        "manual": 0,
        "ipv4": 0,
        "ipv6": 0,
        "reason_breakdown": [],
        "country_breakdown": [],
        "time_left": {"le_1h": 0, "le_24h": 0, "le_7d": 0, "gt_7d": 0, "permanent": 0},
    }


def test_stats_scope_manual_ip_family_countries_and_time_left(route_app, monkeypatch):
    module, app = route_app
    bans_list = [
        {"ip": "1.2.3.4", "reason": "ui", "ban_scope": "global", "country": "FR", "exp": 600, "permanent": False},
        {"ip": "2001:db8::1", "reason": "manual", "ban_scope": "service", "service": "a.example", "country": "FR", "exp": 7200, "permanent": False},
        {"ip": "5.6.7.8", "reason": "antibot", "ban_scope": "global", "country": "US", "exp": 3 * 86400, "permanent": False},
        {"ip": "9.9.9.9", "reason": "badbehavior", "ban_scope": "service", "service": "a.example", "country": "", "exp": 30 * 86400, "permanent": False},
        {"ip": "8.8.8.8", "reason": "crowdsec", "country": "US", "exp": 0, "permanent": True},
    ]

    data = _call_stats(module, app, monkeypatch, bans_list).get_json()

    assert data["global_scope"] == 3  # a ban with no scope is global
    assert data["manual"] == 2
    assert (data["ipv4"], data["ipv6"]) == (4, 1)
    assert data["country_breakdown"] == [{"country": "FR", "count": 2}, {"country": "US", "count": 2}]
    assert data["time_left"] == {"le_1h": 1, "le_24h": 1, "le_7d": 1, "gt_7d": 1, "permanent": 1}


def _stats_with_form(module, app, monkeypatch, collect, **form):
    monkeypatch.setattr(module, "_collect_all_bans", collect)
    with app.test_request_context("/bans/stats", method="POST", data=form):
        return module.bans_stats.__wrapped__.__wrapped__().get_json()


def test_stats_merge_runtime_leases_only_when_asked(route_app, monkeypatch):
    module, app = route_app
    seen = []

    def collect(**kwargs):
        seen.append(bool(kwargs.get("runtime_leases")))
        return []

    _stats_with_form(module, app, monkeypatch, collect)
    _stats_with_form(module, app, monkeypatch, collect, runtime_leases="1")
    assert seen == [False, True]


def test_a_runtime_only_lease_is_counted_by_the_tiles_and_the_reason_card(route_app, monkeypatch):
    module, app = route_app
    stored = {"reason": "manual", "exp": 0, "permanent": True, "country": "US"}
    lease = {"reason": "crowdsec", "exp": 20, "permanent": False, "country": "FR", "kind": "lease"}

    def collect(**kwargs):
        return [stored, lease] if kwargs.get("runtime_leases") else [stored]

    body = _stats_with_form(module, app, monkeypatch, collect, runtime_leases="1")
    assert body["active"] == 2 and body["countries"] == 2 and body["expiring_1h"] == 1
    assert {r["reason"] for r in body["reason_breakdown"]} == {"manual", "crowdsec"}


def test_stats_collect_all_bans_exception_returns_empty_not_500(route_app, monkeypatch):
    module, app = route_app

    def _boom():
        raise RuntimeError("redis unreachable")

    monkeypatch.setattr(module, "_collect_all_bans", _boom)
    with app.test_request_context("/bans/stats", method="POST"):
        response = module.bans_stats.__wrapped__.__wrapped__()

    assert response.status_code == 200
    assert response.get_json()["active"] == 0


# --------------------------------------------------------------------------------------
# Render tests
# --------------------------------------------------------------------------------------


def _render_dashboard_page(template, **context):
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
    )
    return env.get_template(template).render(**context)


def _resolves_in_locale(locale, dotted_key):
    node = locale
    for part in dotted_key.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def _render_bans(**overrides):
    context = {
        "services": ["app1.example.com"],
        "columns_preferences_defaults": {"bans": {}},
        "columns_preferences": {},
        "is_readonly": True,
        "theme": "light",
        "script_nonce": "nonce",
        "style_nonce": "nonce",
        "config": {"USE_REDIS": {"value": "no", "method": "default"}},
    }
    context.update(overrides)
    return _render_dashboard_page("bans.html", **context)


def test_bans_page_renders_four_stat_tiles_per_tab():
    html = _render_bans()
    active, trends = html.split('id="bans-tabs-pane-active"', 1)[1], html.split('id="bans-tabs-pane-trends"', 1)[1].split('id="bans-tabs-pane-active"', 1)[0]

    for tile_id in ("bans-tile-active", "bans-tile-expiring", "bans-tile-global", "bans-tile-manual"):
        assert f'id="{tile_id}"' in active, tile_id
    for tile_id in ("bans-tile-countries", "bans-tile-top-reason", "bans-tile-single", "bans-tile-permanent"):
        assert f'id="{tile_id}"' in trends, tile_id
    assert html.count("bw-kpi-value") == 8


def test_bans_page_keeps_existing_table_and_toolbar_intact():
    html = _render_bans()

    # The DataTable/toolbar block (bans_fetch/_BAN_COLUMNS consumer) must still be present,
    # untouched, inside the col-lg-8 column.
    assert 'id="base_flags_url"' in html
    assert 'id="bans"' in html  # table_toolbar(id="bans", ...)


def test_bans_page_renders_reason_breakdown_card_mount():
    html = _render_bans()

    assert 'id="bans-reason-breakdown"' in html
    assert english("bans.stats.card.by_reason") in html


def test_bans_page_never_warns_about_non_persisted_bans():
    # Bans live in bw_bans and are restored to the instances by the sync-bans job, so the old
    # "they expire on restart unless USE_REDIS is enabled" warning is now false either way.
    for use_redis in ("no", "yes"):
        html = _render_bans(config={"USE_REDIS": {"value": use_redis}})
        assert 'data-i18n="bans.stats.alert.title"' not in html
        assert "<code>USE_REDIS</code>" not in html


def test_bans_stats_i18n_keys_resolve_in_en_json():
    html = _render_bans(config={"USE_REDIS": {"value": "no"}})
    locale = json.loads((STATIC / "locales" / "en.json").read_text(encoding="utf-8"))

    expected_keys = [
        "bans.stats.tile.active",
        "bans.stats.tile.active_caption",
        "bans.stats.tile.expiring",
        "bans.stats.tile.expiring_caption",
        "bans.stats.tile.countries",
        "bans.stats.tile.permanent",
        "bans.stats.card.by_reason",
    ]
    for key in expected_keys:
        assert english(key) in html, key
        assert _resolves_in_locale(locale, key), key


def test_stats_manual_counts_bans_a_person_added_whatever_the_reason_text(route_app, monkeypatch):
    # The dry-run seed: an admin typed these reasons, so none of them is the form's default "ui".
    module, app = route_app
    bans_list = [
        {"ip": "208.67.222.222", "reason": "demo: manual permanent ban", "origin": "api", "exp": 0, "permanent": True},
        {"ip": "94.140.14.14", "reason": "demo: manual 30-minute ban", "origin": "api", "exp": 1800, "permanent": False},
        {"ip": "223.5.5.5", "reason": "demo: service-scoped ban", "origin": "api", "ban_scope": "service", "exp": 0, "permanent": True},
        {"ip": "1.1.1.1", "reason": "abuse reported by the SOC", "origin": "bwcli", "exp": 600, "permanent": False},
        # a plugin banned these, even when the reason reads "manual" or "ui"
        {"ip": "2.2.2.2", "reason": "antibot", "origin": "instance", "exp": 600, "permanent": False},
        {"ip": "3.3.3.3", "reason": "manual", "origin": "redis", "exp": 600, "permanent": False},
        # no origin: the reason decides
        {"ip": "4.4.4.4", "reason": "ui", "exp": 600, "permanent": False},
        {"ip": "5.5.5.5", "reason": "crowdsec", "exp": 600, "permanent": False},
    ]

    data = _call_stats(module, app, monkeypatch, bans_list).get_json()

    assert data["manual"] == 5


def test_stats_manual_reads_the_origin_through_collect_all_bans(route_app, monkeypatch):
    # the whole UI chain below the API: client rows -> _collect_all_bans (enrichment) -> /bans/stats
    module, app = route_app
    rows = [
        {"ip": "208.67.222.222", "reason": "demo: manual permanent ban", "origin": "api", "date": 1704067200, "exp": 0, "permanent": True},
        {"ip": "9.9.9.9", "reason": "badbehavior", "origin": "instance", "date": 1704067200, "exp": 600, "permanent": False},
    ]
    monkeypatch.setattr(module.API_CLIENT, "get_bans", lambda: rows)

    with app.test_request_context("/bans/stats", method="POST"):
        data = module.bans_stats.__wrapped__.__wrapped__().get_json()

    assert (data["active"], data["manual"]) == (2, 1)
