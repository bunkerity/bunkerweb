"""Reports and Threatmap after the 2026-11-17 design port.

Covers the logic the port added: the Rules share slices (run under node, like the choropleth
bands in ``test_ui_threatmap.py``), the threatmap pause/resume hooks, and the laptop layout
rule that stacks the threatmap lists.
"""

import json
import re
import shutil
import subprocess

import pytest

from test_ui_threatmap import STATIC, _render, page  # noqa: F401  (page is a fixture)

PATTERNS_JS = STATIC / "js" / "pages" / "reports-patterns.js"
THREATMAP_JS = STATIC / "js" / "pages" / "threatmap.js"
THREATMAP_CSS = STATIC / "css" / "pages" / "threatmap.css"


def _segments(rules, max_named):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available")
    source = PATTERNS_JS.read_text(encoding="utf-8")
    match = re.search(r"function shareSegments\(rules, max\) \{.*?\n  \}", source, re.S)
    assert match, "shareSegments not found — the extraction regex needs updating"
    script = (
        "function t(key, fallback) { return fallback; }\n"
        + match.group(0)
        + "\nconsole.log(JSON.stringify(shareSegments(%s, %d)));" % (json.dumps(rules), max_named)
    )
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_rules_share_sorts_and_folds_the_tail_into_others():
    rules = [{"rule_id": str(900000 + i), "count": c} for i, c in enumerate([5, 48, 31, 18, 2])]
    segments = _segments(rules, 3)

    assert [s["label"] for s in segments] == ["CRS 900001", "CRS 900002", "CRS 900003", "others"]
    assert segments[-1]["count"] == 7 and segments[-1]["others"] is True
    assert abs(sum(s["pct"] for s in segments) - 100) < 1e-9


def test_rules_share_has_no_others_slice_when_everything_fits():
    segments = _segments([{"rule_id": "942100", "count": 3}, {"rule_id": "932100", "count": 1}], 6)

    assert [s["label"] for s in segments] == ["CRS 942100", "CRS 932100"]
    assert not any(s.get("others") for s in segments)


def test_rules_share_is_empty_without_fires():
    """No fires is "no data", not a bar of zero-width segments."""
    assert _segments([], 6) == []
    assert _segments([{"rule_id": "942100", "count": 0}], 6) == []


def test_threatmap_ships_the_pause_toggle_and_the_live_badge(page):  # noqa: F811
    html = _render(page)
    script = THREATMAP_JS.read_text(encoding="utf-8")

    for element_id in ("threatmap-live-toggle", "threatmap-live-status", "threatmap-live-badge"):
        assert f'id="{element_id}"' in html, element_id
        assert element_id in script, element_id
    assert 'aria-pressed="true"' in html
    # A paused board must not raise the "stopped updating" banner on itself.
    assert re.search(r"var stale =\s+live &&", script)
    # Neither the poll nor the arcs run while paused.
    assert "if (live && document.visibilityState" in script
    assert "if (!live || document.visibilityState" in script


def test_threatmap_empty_window_keeps_the_map_outline(page):  # noqa: F811
    """The empty state is an overlay inside the map card, not a card that replaces the map."""
    html = _render(page)
    wrap = html.split('class="threatmap-map-wrap"', 1)[1].split('id="threatmap-legend"', 1)[0]

    assert 'id="threatmap-map"' in wrap
    assert 'id="threatmap-empty"' in wrap and "bw-empty-overlay" in wrap


def test_reports_panes_sit_in_a_tab_content_parent():
    """Bootstrap hides an inactive .tab-pane only under .tab-content; without it every closed tab
    stayed in the flow as an invisible block and pushed the open one down the page."""
    source = (STATIC.parent / "templates" / "reports.html").read_text(encoding="utf-8")
    first_pane = source.index('tab_pane(id="overview"')

    assert 'class="tab-content' in source[:first_pane]


def test_threatmap_lists_stack_on_a_laptop():
    css = THREATMAP_CSS.read_text(encoding="utf-8")
    rule = css.split("@media (max-width: 1600px)", 1)[1].split("}", 1)[0]

    assert ".threatmap-lists" in rule
    assert "grid-template-columns: minmax(0, 1fr)" in rule
