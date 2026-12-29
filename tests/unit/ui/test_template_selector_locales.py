"""The strings of the template selector exist in every locale of the web UI (BW-2924).

English is the source. Every other file must parse, hold the same keys and keep the interpolation names the page passes
(``{{previous}}``, ``{{next}}``, ``{{method}}``). The keys of the modal the design replaced must be gone, and every key the
selector markup and script use must exist.
"""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LOCALES = ROOT / "src/ui/app/static/locales"
FILES = sorted(LOCALES.glob("*.json"))

SELECTOR_KEYS = [
    "form.label.service_template",
    "form.label.no_template",
    "form.help.service_template",
    "tooltip.template_selector_locked",
    "modal.title.template_change",
    "modal.body.template_change",
    "modal.body.template_change_none",
    "modal.body.template_change_discard",
    "modal.body.template_reload",
    "modal.button.template_change_confirm",
    "status.template_required",
]
REMOVED_KEYS = [
    "button.template_choice_change",
    "modal.body.template_choice",
    "modal.button.template_choice_keep",
    "modal.button.template_choice_none",
    "modal.title.template_choice",
    "status.template_choice_keep",
    "status.template_choice_none",
]


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _get(data, dotted):
    for part in dotted.split("."):
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def _placeholders(text):
    return sorted(re.findall(r"{{\s*(\w+)\s*}}", text))


def test_the_locale_set_is_the_one_the_page_ships():
    assert len(FILES) >= 20 and "en" in {path.stem for path in FILES}


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_every_locale_holds_the_selector_keys_with_the_same_placeholders(path):
    english, data = _load(LOCALES / "en.json"), _load(path)
    for key in SELECTOR_KEYS:
        value = _get(data, key)
        assert isinstance(value, str) and value.strip(), f"{path.name}: {key}"
        assert _placeholders(value) == _placeholders(_get(english, key)), f"{path.name}: {key}"


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_no_locale_keeps_a_key_of_the_replaced_modal(path):
    data = _load(path)
    assert [key for key in REMOVED_KEYS if _get(data, key) is not None] == []


def test_the_english_texts_name_the_old_and_the_new_template():
    english = _load(LOCALES / "en.json")
    assert _placeholders(_get(english, "modal.body.template_change")) == ["next", "next", "previous"]
    assert _placeholders(_get(english, "modal.body.template_change_none")) == ["previous"]
    assert _placeholders(_get(english, "modal.body.template_reload")) == ["next"]
    assert _placeholders(_get(english, "tooltip.template_selector_locked")) == ["method"]


def test_every_key_the_selector_uses_exists_in_english():
    english = _load(LOCALES / "en.json")
    used = set()
    for name in ("service_settings.html", "models/plugins_settings_easy.html"):
        source = (ROOT / "src/ui/app/templates" / name).read_text(encoding="utf-8")
        used |= set(re.findall(r'data-i18n="((?:form|modal|tooltip|status)\.[\w.]*template[\w.]*)"', source))
    script = (ROOT / "src/ui/app/static/js/plugins-settings.js").read_text(encoding="utf-8")
    used |= set(re.findall(r'"((?:form|modal|tooltip|status)\.[\w.]*template[\w.]*)"', script))
    missing = sorted(key for key in used if _get(english, key) is None)
    assert missing == []
    assert set(SELECTOR_KEYS) <= used | {
        "modal.body.template_change",
        "modal.body.template_change_none",
        "modal.body.template_reload",
    }, "a listed key is no longer used"


def test_the_script_and_templates_name_no_key_of_the_replaced_modal():
    for name in ("src/ui/app/static/js/plugins-settings.js", "src/ui/app/templates/service_settings.html"):
        source = (ROOT / name).read_text(encoding="utf-8")
        assert not re.search(r"template_choice|template-choice", source), name
