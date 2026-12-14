"""Kit-wide polish rules that every page relies on: a visually hidden data table never widens a phone
page, the modal close button stays inside its dialog, name chips are plain pills, disabled buttons
stay visible in dark mode, a long switch id wraps instead of being cut, a plugin page with one setting
says "1 setting", and the phone account menu keeps Help and News reachable."""

import re

from _css import STATIC, overrides_css

TEMPLATES = STATIC.parent / "templates"
CSS = overrides_css()


def _rules(selector_pattern: str) -> list:
    """Bodies of every rule whose selector list matches `selector_pattern`, in cascade order."""
    bodies = [body for _, body in re.findall(r"(?:^|(?<=}))\s*([^{}]*" + selector_pattern + r"[^{}]*)\{([^}]*)\}", CSS, flags=re.S)]
    assert bodies, f"no rule for {selector_pattern}"
    return bodies


def _rule(selector_pattern: str) -> str:
    """Body of the last rule whose selector list matches `selector_pattern`."""
    return _rules(selector_pattern)[-1]


def test_visually_hidden_tables_are_fixed_so_they_never_widen_the_page():
    body = _rule(r"table\.visually-hidden,\s*\.visually-hidden table\s*")
    assert "position: fixed !important" in body
    assert "max-height: 1px" in body


def test_modal_close_button_is_not_pushed_outside_the_dialog():
    assert "transform: none" in _rule(r"\.modal \.btn-close:active\s*")
    assert "position: static" in _rule(r"\.modal \.modal-header \.btn-close\s*")


def test_service_name_chip_is_a_borderless_pill():
    bodies = _rules(r"(?<![\w-])\.svc-code\s*")
    assert any("border: 0" in body and "border-radius: 50rem" in body for body in bodies)


def test_disabled_buttons_keep_their_dark_mode_colours():
    assert "background-color: #6ac1e0 !important" in _rule(r"\.dark-style \.btn-primary\.disabled\s*")  # light-blue primary in dark (wave 29)
    assert "--bs-secondary-text-emphasis" in _rule(r"\.dark-style \.btn-outline-secondary\.disabled\s*")


def test_switch_label_wraps_a_long_setting_id():
    body = _rule(r"(?<![\w-])\.setting-checkbox-label\s*")
    assert "white-space: normal" in body
    assert "overflow-wrap: anywhere" in body


def test_plugin_settings_page_breaks_a_long_switch_id_after_its_underscores():
    script = (STATIC / "js" / "components" / "plugin-settings-nav.js").read_text(encoding="utf-8")
    assert re.search(r'querySelectorAll\("\.setting-checkbox-label"\)[\s\S]{0,400}split\("_"\)[\s\S]{0,300}createElement\("wbr"\)', script)


def test_plugin_settings_count_has_a_singular_form():
    script = (STATIC / "js" / "components" / "plugin-settings-nav.js").read_text(encoding="utf-8")
    assert re.search(r"all\.length === 1[\s\S]{0,120}t\(\"settings_page\.count_one\", \"\{\{count\}\} setting\"", script)


def test_phone_account_menu_keeps_help_and_news_reachable():
    navbar = (TEMPLATES / "navbar.html").read_text(encoding="utf-8")
    menu = navbar[navbar.index("bw-account-menu") :]
    phone_items = re.findall(r'<li role="presentation" class="d-sm-none">([\s\S]*?)</li>', menu)
    assert any("navbar.link.documentation" in item and "docs-link" in item for item in phone_items)
    assert any('data-bs-target="#side-offcanvas-news"' in item for item in phone_items)


def test_home_charts_print_a_dozen_flat_labels_at_most():
    """A week of hourly buckets printed 168 rotated labels on the selected-range chart."""
    dashboard = (STATIC / "js" / "pages" / "home-dashboard.js").read_text(encoding="utf-8")
    chart = dashboard[dashboard.index("function renderChart(") :]
    assert re.search(r"const tickAmount =\s*Math\.min\([\s\S]{0,160}\b12,\s*\)", chart), "at most 12 ticks"
    # A datetime axis: on a category axis a day printed twice (wave 28 D-11). The label rule follows the span,
    # so a range change renews it together with the tick cap.
    assert re.search(r'xaxis: \{\s*type: "datetime",\s*tickAmount,\s*labels: \{[^}]*rotate: 0,\s*hideOverlappingLabels: true', chart)
    assert "categories" not in chart
    assert "xaxis: { tickAmount, labels: { formatter: axisLabel } }" in chart, "a range change must keep the tick cap"

    home = (STATIC / "js" / "pages" / "home.js").read_text(encoding="utf-8")
    blocking = home[home.index("function renderBlockingStatus(") :]
    assert "rotate: 0," in blocking and "rotate: -30" not in blocking
    # The card header names this chart; a second inner title repeated "Blocked requests over time".
    assert "dashboard.chart.blocking_status.subtitle" not in blocking
