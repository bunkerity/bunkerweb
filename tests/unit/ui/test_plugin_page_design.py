"""Plugin page look: head card, KPI tiles, ranked tops and the External tier.

`plugin_page.html` draws a plugin's own metrics from its `pre_render` payload. A two-column top
(label, count) becomes a ranked-list card whose data plugin_page.js mounts; anything else keeps
the DataTables table. Rendered with a standalone Jinja env, like `test_plugins_marketplace.py`.
"""

import json
import re
from pathlib import Path

from conftest import english  # what a converted template renders for a key
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "templates"
PAGE_JS = TEMPLATES.parent / "static" / "js" / "pages" / "plugin_page.js"


def _render(plugin=None, pre_render=None, **context):
    env = Environment(
        loader=ChoiceLoader(
            [DictLoader({"dashboard.html": "{% block content %}{% endblock %}{% block scripts %}{% endblock %}"}), FileSystemLoader(TEMPLATES)]
        ),
        autoescape=True,
    )
    env.globals.update(url_for=lambda endpoint, **kw: f"/static/{kw['filename']}" if endpoint == "static" else f"/{endpoint}")
    base = dict(
        plugin=plugin or {"id": "badbehavior", "name": "Bad behavior", "type": "core", "version": "1.0", "settings": {"USE_BAD_BEHAVIOR": {}}},
        plugin_types={"core": {}, "external": {}, "pro": {}, "ui": {}},
        plugin_text=lambda _id, _key, fallback: fallback,
        human_readable_number=lambda value: f"{value:,}" if isinstance(value, int) else value,
        bw_version="1.7.0~alpha",
        language="en",
        pro_diamond_url="/pro.svg",
        is_used=True,
        is_metrics=True,
        plugin_page="",
        pre_render={"status": "ok", "data": pre_render or {}},
        script_nonce="n",
        style_nonce="n",
    )
    base.update(context)
    return env.get_template("plugin_page.html").render(**base)


def test_head_card_shows_tier_state_and_both_ways_out():
    html = _render()
    head = html[html.index("bw-pp-head") : html.index("bw-pp-head-actions") + 1200]
    assert 'data-tier-chip="core"' in head and english("plugin.type.core") in head
    assert english("plugins.marketplace.enabled") in head and "v1.0" in head
    assert 'href="/global_settings.global_settings_plugin_page"' in head
    assert "docs-link" in head and english("support.card.docs.title") in head


def test_disabled_plugin_and_external_tier_in_the_head_card():
    plugin = {"id": "myext", "name": "My Ext", "type": "external", "version": "2", "settings": {}}
    html = _render(plugin=plugin, is_used=False)
    assert 'data-tier-chip="external"' in html and "tag-chip ext" in html and "bx-link-external" in html
    assert english("plugins.marketplace.disabled") in html
    assert "global_settings_plugin_page" not in html  # nothing to configure: no Global settings button


def test_two_column_top_is_a_ranked_list_with_its_data():
    data = {"top_bad_behavior_ips": {"col-size": "col-12 col-md-4", "data": {"ip": ["1.2.3.4", "5.6.7.8"], "count": [7, 3]}}}
    html = _render(pre_render=data)
    assert 'id="rank-top-bad-behavior-ips"' in html and "bw-rank-card" in html and "data-rank-topn" in html
    match = re.search(r'<div id="rank-top-bad-behavior-ips-data"[^>]*data-rank-label="ip"[^>]*data-rank-value="count"[^>]*>(.*?)</div>', html, re.S)
    assert match, "the ranked card has no data div naming its two columns"
    assert json.loads(match.group(1).replace("&#34;", '"')) == {"ip": ["1.2.3.4", "5.6.7.8"], "count": [7, 3]}
    assert 'data-table-key="top_bad_behavior_ips"' not in html


def test_an_empty_top_is_still_a_ranked_card_for_the_empty_state():
    html = _render(pre_render={"top_bad_behavior_urls": {"data": {}}})
    assert 'id="rank-top-bad-behavior-urls"' in html
    assert 'data-rank-label=""' in html


def test_a_wider_top_keeps_the_table():
    data = {"top_three": {"data": {"a": ["x"], "b": [1], "c": [2]}}}
    html = _render(pre_render=data)
    assert 'data-table-key="top_three"' in html and "rank-top-three" not in html


def test_counter_is_a_kpi_tile():
    html = _render(pre_render={"counter_failed_challenges": {"title": "Failed challenges", "value": 1234, "subtitle": "last 24h"}})
    assert "bw-kpi-tile" in html and "Failed challenges" in html and "1,234" in html and "last 24h" in html


def test_page_loads_the_shared_chart_pieces_and_only_inits_plugin_tables():
    html = _render()
    for script in ("modal-table.js", "top-table.js", "empty-states.js"):
        assert f"js/components/{script}" in html
    js = PAGE_JS.read_text(encoding="utf-8")
    # The ranked list keeps a visually hidden <table class="table">: a bare ".table" loop would hand it to DataTables.
    assert '$("table[data-table-key]").each' in js and '$(".table").each' not in js
    assert "BWTopTable.mount" in js and "BWEmptyState.render" in js
