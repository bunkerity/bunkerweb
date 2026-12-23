""" "Copy Raw Data" in the report details fallback must work under the UI's Content-Security-Policy.

The policy carries a script nonce, so the browser never runs an ``on*`` attribute. ``domino`` does run them: the DOM test strips
them before it clicks, which is what the browser does. It is skipped when node or ``domino`` is absent (``BW_TEST_DOMINO``); a
skip is not a pass. The static half has no such need and always runs.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import ROOT, needs_dom, run_chunks  # noqa: E402

SPEC = {
    "chunks": [
        ["\n  function escapeHtml(text) {", "\n  }\n"],
        ["\n  // Function to create raw data fallback display", "\n  // Function to format security report data"],
    ],
    "pre": (
        "let copied = null; const setTimeout = () => {};"
        " const navigator = { clipboard: { writeText: (text) => { copied = text; return Promise.resolve(); } } };"
    ),
    "call": """
        $("body").html('<div id="dataModal"></div><div id="dataContent"></div>');
        $("#dataModal").data("raw-data", { error: "boom" });
        $("#dataContent").html(createRawDataFallback({ error: "boom" }));
        document.querySelectorAll("*").forEach((el) =>
            Array.from(el.attributes).filter((a) => a.name.startsWith("on")).forEach((a) => el.removeAttribute(a.name)));
        $(".raw-data-container button span").first().trigger("click");
        await Promise.resolve();
        return { copied, button: $(".raw-data-container button").text().trim() };
    """,
}


@needs_dom
def test_copy_raw_data_button_copies_under_the_csp(tmp_path):
    out = run_chunks(tmp_path, "reports.js", SPEC)
    assert out["error"] is None
    assert out["result"] == {"copied": '{\n  "error": "boom"\n}', "button": "Copied!"}


def test_no_inline_event_handler_in_ui_scripts_and_templates():
    handler = re.compile(r"""\son(?:click|dblclick|change|input|submit|error|load|key[a-z]+|mouse[a-z]+|focus|blur)\s*=\s*["'`$\\{]""")
    app = ROOT / "src/ui/app"
    files = [*(app / "static/js").rglob("*.js"), *(app / "templates").rglob("*.html")]
    assert files
    offenders = [f"{path.relative_to(ROOT)}: {match.group().strip()}" for path in files for match in handler.finditer(path.read_text(encoding="utf-8"))]
    assert not offenders, "the Content-Security-Policy blocks inline event handlers: attach them in script"
