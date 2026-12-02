"""A setting's reset button restores the global value in every language, not only where the tooltip says "global".

The button carries its tooltip as ``data-bs-original-title`` (the server's translation of ``tooltip.button.reset_global`` or
``tooltip.button.reset_default``), and the handler told the two apart with ``.includes("global")``. In Chinese, Arabic, Russian,
Korean, Turkish and nine other catalogs the word is not in the sentence, so the button reset to the default instead of the
value the service inherits. The handler now compares the tooltip with the page's own translation of the global key.

Runs the real handler, cut out of ``settings-widgets.js``, over a ``domino`` document (``_ui_js_port34_driver.py``; skipped without
node and domino).
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

LOCALES = Path(__file__).resolve().parents[3] / "src/ui/app/static/locales"

SPEC = {
    "chunks": [['\n  // Reset setting handler\n  $(document).on("click", ".reset-setting"', "\n  });\n"]],
    # the service inherits "yes" from the global settings, the plugin's default is "no"
    "pre": "const highlightSettings = () => {};",
    "call": '$(".reset-setting").trigger("click"); return $("#field").prop("checked");',
}


def page(tooltip):
    return (
        '<div class="col-12"><div><input id="field" type="checkbox" class="plugin-setting" data-original="yes" data-default="no">'
        f'<button type="button" class="reset-setting" data-bs-original-title="{tooltip}"></button></div></div>'
    )


def catalog(language):
    messages = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))
    return {key: messages["tooltip"]["button"][key.rsplit(".", 1)[1]] for key in ("tooltip.button.reset_global", "tooltip.button.reset_default")}


# the languages whose "reset to global" sentence has no "global" in it, plus two that do
@needs_dom
@pytest.mark.parametrize("language", ["en", "fr", "zh", "ru", "ar", "ko", "tr", "hi"])
def test_reset_to_global_value_in_every_language(tmp_path, language):
    messages = catalog(language)
    spec = {**SPEC, "catalog": messages, "html": page(messages["tooltip.button.reset_global"])}
    out = run_chunks(tmp_path, "../components/settings-widgets.js", spec)
    assert out["error"] is None
    assert out["result"] is True, "the button said 'reset to global value': the field must take the inherited value"


@needs_dom
@pytest.mark.parametrize("language", ["en", "zh", "ru"])
def test_reset_to_default_value_still_resets_to_the_default(tmp_path, language):
    messages = catalog(language)
    spec = {**SPEC, "catalog": messages, "html": page(messages["tooltip.button.reset_default"])}
    out = run_chunks(tmp_path, "../components/settings-widgets.js", spec)
    assert out["error"] is None
    assert out["result"] is False
