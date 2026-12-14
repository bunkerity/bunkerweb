"""Bans page: the Time left cell is written in the language of the page.

The server sends the remaining seconds with the English text it builds (`get_remain`). In French the
dry-run of 2026-11-17 read "3 hours and 43 minutes" under a French header: only short values looked right,
because "minutes" is spelled the same.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
HELPER = APP / "static" / "js" / "pages" / "bans-time-left.js"
NODE = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _node(body: str):
    script = f"""
global.window = {{}};
global.document = {{ documentElement: {{ lang: "en" }} }};
require({str(HELPER)!r});
const T = window.BWBansTimeLeft;
{body}
"""
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr
    # French puts a no-break space between a number and its unit: right in the page, awkward to type here
    return json.loads(run.stdout.replace("\\u00a0", " ").replace("\u00a0", " "))


@NODE
def test_a_long_duration_is_french_on_a_french_page():
    out = _node("""console.log(JSON.stringify(T.text({ time_left: "3 hours and 43 minutes", remaining: 13380 }, "fr")));""")

    assert out == "3 heures et 43 minutes"


@NODE
def test_every_unit_is_translated_not_only_the_hours():
    out = _node("""console.log(JSON.stringify(T.text({ time_left: "x", remaining: 365 * 86400 + 2 * 30 * 86400 + 86400 + 3600 + 60 }, "fr")));""")

    assert out == "1 an, 2 mois, 1 jour, 1 heure et 1 minute"


@NODE
def test_a_ban_under_a_minute_is_french_too():
    out = _node("""console.log(JSON.stringify(T.text({ time_left: "less than a minute", remaining: 30 }, "fr")));""")

    assert out == "30 secondes"


@NODE
def test_english_keeps_the_text_the_server_built():
    out = _node("""console.log(JSON.stringify([
      T.text({ time_left: "1 day 3 hours and 4 minutes", remaining: 97440 }, "en"),
      T.text({ time_left: "1 day 3 hours and 4 minutes", remaining: 97440 }, "en-GB"),
    ]));""")

    assert out == ["1 day 3 hours and 4 minutes"] * 2


@NODE
def test_a_row_without_a_usable_remaining_time_keeps_the_server_text():
    out = _node("""console.log(JSON.stringify([
      T.text({ time_left: "unknown" }, "fr"),
      T.text({ time_left: "unknown", remaining: 0 }, "fr"),
      T.text({ time_left: "unknown", remaining: "soon" }, "fr"),
      T.text({ time_left: "permanent", permanent: true, remaining: 0 }, "fr"),
    ]));""")

    assert out == ["unknown", "unknown", "unknown", "permanent"]


@NODE
def test_the_page_language_is_read_from_the_html_lang_attribute():
    out = _node("""document.documentElement.lang = "de"; console.log(JSON.stringify(T.text({ time_left: "x", remaining: 7200 })));""")

    assert out == "2 Stunden"


def test_the_bans_page_loads_the_helper_before_the_page_script():
    template = (APP / "templates" / "bans.html").read_text(encoding="utf-8")

    assert "js/pages/bans-time-left.js" in template
    assert template.index("js/pages/bans-time-left.js") < template.index("js/pages/bans.js")


def test_the_page_script_formats_the_cell_and_the_dialog_text_through_the_helper():
    page = (APP / "static" / "js" / "pages" / "bans.js").read_text(encoding="utf-8")

    assert page.count("BWBansTimeLeft.text(") >= 3  # the column, and the two row action buttons
