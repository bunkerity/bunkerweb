"""The visible leftovers of the 2026-11-20 demo dry run (FIX-DRY2-UI): French copy and decimals, table widths.

The browser helpers run under node; the rest pins the source the fixes live in, since no unit test can lay a table out.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
JS = APP / "static" / "js"
CSS = APP / "static" / "css"
NODE = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _node(lang: str, body: str):
    script = f"""
      global.window = {{}};
      global.document = {{ documentElement: {{ lang: {lang!r} }} }};
      require({str(JS / "components" / "chart-locale.js")!r});
      {body}
    """
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)


@NODE
def test_a_share_keeps_one_decimal_in_the_ui_language():
    en = _node("en", "console.log(JSON.stringify(window.bwChartLocale.fixed(60.24)));")
    fr = _node("fr", "console.log(JSON.stringify(window.bwChartLocale.fixed(60.24)));")

    assert (en, fr) == ("60.2", "60,2")
    # A whole number still shows its decimal, like the toFixed(1) it replaces.
    assert _node("fr", "console.log(JSON.stringify(window.bwChartLocale.fixed(100)));") == "100,0"


@NODE
def test_a_relative_time_reads_in_the_ui_language_not_in_english_letters():
    fr = _node("fr", "const l = window.bwChartLocale; console.log(JSON.stringify([l.ago(90), l.ago(3 * 3600), l.ago(2 * 86400)]));")

    assert all("ago" not in text and re.search(r"\d", text) for text in fr), fr
    assert fr[0].replace("\xa0", " ").startswith("il y a 1 min")
    assert _node("en", "console.log(JSON.stringify(window.bwChartLocale.ago(90)));") == "1 min. ago"


def test_the_reports_page_no_longer_hardcodes_english_relative_times():
    source = (JS / "pages" / "reports-overview.js").read_text(encoding="utf-8")

    assert "m ago" not in source and "h ago" not in source and "d ago" not in source


def test_the_reports_chart_menu_comes_from_the_catalog():
    source = (JS / "pages" / "reports-overview.js").read_text(encoding="utf-8")
    english = json.loads((APP / "static" / "locales" / "en.json").read_text(encoding="utf-8"))

    for key in ("menu", "export_svg", "export_png", "export_csv"):
        assert f'"charts.toolbar.{key}"' in source
        assert english["charts"]["toolbar"][key]
    french = json.loads((APP / "static" / "locales" / "fr.json").read_text(encoding="utf-8"))
    assert french["charts"]["toolbar"]["export_svg"] != english["charts"]["toolbar"]["export_svg"]


def test_the_service_last_update_follows_the_ui_language_not_the_browser():
    source = (JS / "pages" / "service-resources.js").read_text(encoding="utf-8")

    assert "toLocaleString(undefined" not in source
    assert "document.documentElement.lang" in source.split("data-svcc-time", 1)[1][:300]


def test_the_home_numbers_use_the_ui_decimal_mark():
    html = (APP / "templates" / "home.html").read_text(encoding="utf-8")

    assert "human_readable_number" not in html
    assert 'decimalformat("0.0")' in html
    source = (JS / "pages" / "home.js").read_text(encoding="utf-8")
    assert ".toFixed(1)" not in source


def test_non_english_tabs_are_not_title_cased():
    sheet = (CSS / "overrides" / "components.css").read_text(encoding="utf-8")

    assert ":root:not(:lang(en)) .nav-tabs .nav-link" in sheet
    assert re.search(r":root:not\(:lang\(en\)\) \.nav-pills \.nav-link \{\s*text-transform: none;", sheet)


@pytest.mark.parametrize("sheet", ["pages/groups.css", "pages/certificates.css"])
def test_the_resource_tables_keep_their_row_actions_inside_the_card(sheet):
    """Default cell padding put the last action buttons of /certificates and /groups past the card edge at 1440px."""
    text = (CSS / sheet).read_text(encoding="utf-8")

    assert re.search(r"padding-inline: 0\.875rem;", text)


def test_redirects_services_column_is_not_covered_by_the_sticky_actions():
    text = (CSS / "pages" / "groups.css").read_text(encoding="utf-8")

    # At 1280px the description column gives way entirely; above it the clipped columns are narrow enough to fit.
    assert re.search(r"@media \(max-width: 1399\.98px\) \{\s*\.redirects-table th:nth-child\(2\),\s*\.redirects-table td\.res-desc \{\s*display: none;", text)
