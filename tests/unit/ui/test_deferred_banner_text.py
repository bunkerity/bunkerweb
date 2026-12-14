"""The warning banner raised for a deferred push-configs run (`src/ui/main.py`, key `flash.configuration_pending_instance`).

A run whose stored error starts with `deferred: ` covers more than "no instance is reachable" (a refused cache push or a
failed cache round is recorded the same way), so the fixed banner text must not name a cause: the reason is on the Jobs page.
"""

import json
import re
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[3] / "src" / "ui"
LOCALES = UI / "app" / "static" / "locales"
KEY = "flash.configuration_pending_instance"
OLD_CLAIM = "waiting for an instance"


def _banner(lang):
    value = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    for part in KEY.split("."):
        value = value[part]
    return value


def test_the_english_banner_makes_no_claim_about_the_cause():
    text = _banner("en")
    assert "deferred" in text and "retried automatically" in text
    assert OLD_CLAIM not in text and "come up" not in text


def test_the_python_fallback_matches_the_english_catalog():
    source = (UI / "main.py").read_text(encoding="utf-8")
    match = re.search(r'translated\("' + re.escape(KEY) + r'"\)\s+or "([^"]+)"', source)
    assert match, "fallback string of the deferred banner not found in main.py"
    assert match.group(1) == _banner("en")


@pytest.mark.parametrize("lang", sorted(p.stem for p in LOCALES.glob("*.json") if p.stem != "en"))
def test_every_translated_catalog_differs_from_english(lang):
    assert _banner(lang) != _banner("en"), f"{lang} still holds English"


def test_the_compiled_english_catalog_carries_the_neutral_text():
    po = (UI / "translations" / "en" / "LC_MESSAGES" / "messages.po").read_text(encoding="utf-8")
    assert f'msgid "{KEY}"\nmsgstr "{_banner("en")}"' in po
    assert OLD_CLAIM not in po.split(f'msgid "{KEY}"')[1].split("\n\n")[0]
