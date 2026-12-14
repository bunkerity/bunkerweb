"""SearchPanes renders an option's ``label`` as HTML: a service or template name must reach it escaped (dev 108a3cd2a).

``SERVER_NAME`` accepts ``<``, ``>``, ``=`` and ``"``, so a service can be named ``a<img src=x onerror=...>b``. The Cache and
Custom configs pages passed the name (and the template id, on the configs page) as the raw ``label`` of their filter pane, which
parsed it as markup. This runs the real option builders, cut out of the page scripts, with the vendored jQuery over a ``domino``
document, then does what SearchPanes does: sets each label as HTML and reads the DOM back.

Skipped when node or ``domino`` is absent: point ``BW_TEST_DOMINO`` at a ``domino`` package.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

PAYLOADS = [
    "a<img src=x onerror=window.pwned=1>b",
    "a<script>window.vfprobe=1;<!--x",
    'a"><svg onload=1>',
]

# the labels SearchPanes would insert, inserted the same way: as HTML
RENDER = '$("body").empty(); for (const o of options) { $("<div>").html(o.label).appendTo("body"); }'

CASES = {
    "cache.js": {
        "chunks": [["\n  const servicesSearchPanesOptions = [", "\n  });\n"]],
        "pre": "const services = [payload];",
        "call": "const options = servicesSearchPanesOptions.slice(1); " + RENDER,
    },
    "configs.js-services": {
        "chunks": [["\n  const servicesSearchPanesOptions = [", "\n  });\n"], ["\n  templates.forEach", "\n  });\n"]],
        "pre": "const services = [payload]; const templates = [];",
        "call": "const options = servicesSearchPanesOptions.slice(1); " + RENDER,
    },
    "configs.js-templates": {
        "chunks": [["\n  const servicesSearchPanesOptions = [", "\n  });\n"], ["\n  templates.forEach", "\n  });\n"]],
        "pre": "const services = []; const templates = [payload];",
        "call": "const options = templatesSearchPanesOptions.slice(1); " + RENDER,
    },
}


@needs_dom
@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.parametrize("case", sorted(CASES))
def test_the_pane_label_is_text_not_markup(tmp_path, case, payload):
    spec = {**CASES[case], "html": ""}
    page = "cache.js" if case == "cache.js" else "configs.js"
    out = run_chunks(tmp_path, page, spec, payload)
    assert out["error"] is None
    assert out["injected"] == 0, "the name was parsed as markup"
    assert payload in out["text"], "the name must be shown verbatim as text"
