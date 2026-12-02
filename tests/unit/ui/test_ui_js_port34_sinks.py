"""Two more places a name from the URL or from a service reached a selector or an attribute unescaped.

* ``services.js`` builds each row's action buttons as an HTML string and writes a service name into single-quoted attributes
  (``data-i18n-options='{"name": "..."}'``). ``escapeAttr`` escaped ``&``, ``"``, ``<`` and ``>`` but not ``'``, and SERVER_NAME accepts
  a quote, so a service named ``a'onmouseover=alert(1)//`` ended the attribute and started an event handler.
* ``cache.js`` selected the search-pane option named by the query string (``?service=...``) with ``span[title='<value>']``, which throws on a
  quote or a bracket and stops the rest of the page script (the delete dialog never wires up).

Runs the real code, cut out of the page scripts, over a ``domino`` document (``_ui_js_port34_driver.py``; skipped without node and domino).
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

NAMES = ["a'onmouseover=alert(1)//", 'a"onmouseover=alert(1)//', "a<img src=x>b", "plain.example.com"]

ROW_ACTIONS = {
    "chunks": [
        ["\n  const escapeAttr = ", "\n\n"],
        ["?\n  const i18nOptions = ", ";\n"],
        ["\n  function renderRowActions(row) {", "\n  }\n"],
    ],
    "pre": 'const isReadOnly = false; const userReadOnly = false; const servicesUrl = "/services"; const templatesUrl = "/templates";',
}


@needs_dom
@pytest.mark.parametrize("name", NAMES)
def test_a_service_name_cannot_open_an_attribute_in_the_row_actions(tmp_path, name):
    spec = {
        **ROW_ACTIONS,
        "call": """
const out = renderRowActions({ name: payload, type: "online", method: "ui", deletable: true });
const holder = document.createElement("div");
holder.innerHTML = out;
const attributes = [];
holder.querySelectorAll("*").forEach((el) => Array.from(el.attributes).forEach((a) => attributes.push(a.name)));
const options = Array.from(holder.querySelectorAll("[data-i18n-options]"))
  .map((el) => JSON.parse(el.getAttribute("data-i18n-options")))
  .map((o) => o.name ?? o.service);
return { attributes, options };
""",
    }
    out = run_chunks(tmp_path, "services.js", spec, name)
    assert out["error"] is None
    result = out["result"]
    assert not [a for a in result["attributes"] if a.startswith("on")], "the name started an event handler"
    assert result["options"] and set(result["options"]) == {name}, "the name must come back out of the attribute as valid JSON, unchanged"


PANE_SELECTION = {
    # the old statements, then the helper that replaced them: whichever the page script holds
    "chunks": [
        [
            "?\n  $(`#DataTables_Table_0 span[title='${cacheJobNameSelection}']`)",
            "\n  $(`#DataTables_Table_2 span[title='${cacheServiceSelection}']`).trigger(\n    \"click\",\n  );\n",
        ],
        ["?\n  const selectPaneOption = ", "\n  selectPaneOption(2, cacheServiceSelection);\n"],
    ],
    "html": "".join(f'<div id="DataTables_Table_{i}"><span title="a\'b[c]"></span><span title="other"></span></div>' for i in range(3)),
    "pre": """
const cacheJobNameSelection = "a'b[c]", cachePluginSelection = "a'b[c]", cacheServiceSelection = "a'b[c]";
const clicked = [];
$(document).on("click", "span", (e) => clicked.push(e.target.parentNode.id));
""",
    "call": "return clicked;",
}


@needs_dom
def test_a_quote_in_the_selected_pane_option_does_not_stop_the_cache_page(tmp_path):
    out = run_chunks(tmp_path, "cache.js", PANE_SELECTION)
    assert out["error"] is None
    assert sorted(out["result"]) == ["DataTables_Table_0", "DataTables_Table_1", "DataTables_Table_2"]


@needs_dom
def test_an_empty_selection_clicks_nothing(tmp_path):
    spec = {**PANE_SELECTION, "pre": PANE_SELECTION["pre"].replace('"a\'b[c]"', '""')}
    out = run_chunks(tmp_path, "cache.js", spec)
    assert out["error"] is None
    assert out["result"] == []
