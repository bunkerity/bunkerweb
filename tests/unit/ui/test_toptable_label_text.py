"""Rank cards must show a label as text: a certificate issuer, a report ASN organisation and a plugin name are external data.

The three page builders (``certificates.js`` issuers, ``reports-overview.js`` ASNs, ``timings.js`` slowest plugins) hand the raw value to
``BWTopTable`` as ``label``. This runs each real builder, cut out of its page script, over the real ``top-table.js`` and
``modal-table.js`` with the vendored jQuery over a ``domino`` document, opens the card's Details dialog, and counts the elements
the label would have created. Neither component parses a label as HTML today; this keeps it that way.

Skipped when node or ``domino`` is absent: point ``BW_TEST_DOMINO`` at a ``domino`` package.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import COMPONENTS, needs_dom, run_chunks  # noqa: E402

PAYLOADS = [
    "a<img src=x onerror=window.pwned=1>b",
    "a<script>window.vfprobe=1;<!--x",
    'a"><svg onload=1>',
]

SCRIPTS = [str(COMPONENTS / "modal-table.js"), str(COMPONENTS / "top-table.js")]
SETUP = "globalThis.$ = $; globalThis.bootstrap = bootstrap; globalThis.Node = window.Node; "
OPEN = '$("[data-rank-detail], button").trigger("click"); '
CARD = '<div id="{id}"><div data-rank-body></div><select data-rank-topn><option value="5"></option></select><button data-rank-detail></button></div>'

CASES = {
    "timings.js": {
        "chunks": [["\n  // Slowest plugins", "\n  }\n"]],
        "pre": SETUP
        + "document.body.innerHTML = '"
        + CARD.format(id="timings-slowest")
        + '<script type="application/json" id="timings-slowest-data"></script>\';'
        + 'document.getElementById("timings-slowest-data").textContent = JSON.stringify([[payload, 0.001]]);',
        "call": '$("#timings-slowest-data").remove(); ' + OPEN,
    },
    "certificates.js": {
        "chunks": [["  const issuersHost", "    });\n  }\n  // Expiry"]],
        "pre": SETUP
        + 'const translate = (key, fallback) => fallback; document.body.innerHTML = \'<div id="certificates-issuers"></div><input id="certificates-issuers-data">\';'
        + 'document.getElementById("certificates-issuers-data").value = JSON.stringify([[payload, 2]]);',
        "call": '$("#certificates-issuers-data").remove(); ' + OPEN,
    },
    "reports-overview.js": {
        "chunks": [["    const byOrg = {};", "      });\n    }\n"]],
        "pre": SETUP
        + "const data = { offenders: [{ asn_org: payload, blocks: 3 }] }; const emptyStateNode = () => document.createElement('div');"
        + "document.body.innerHTML = '"
        + CARD.format(id="reports-top-asns-card")
        + "';",
        "call": OPEN,
    },
}


@needs_dom
@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.parametrize("page", sorted(CASES))
def test_the_rank_label_is_text_not_markup(tmp_path, page, payload):
    spec = {**CASES[page], "html": "", "scripts": SCRIPTS}
    out = run_chunks(tmp_path, page, spec, payload)
    assert out["error"] is None
    assert out["injected"] == 0, "the label was parsed as markup"
    assert payload in out["text"], "the label must be shown verbatim as text"
