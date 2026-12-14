"""Home map Details dialog (design port B, row H7, Details table only): the country cell follows the Countries preference.

The design's Details dialog prints each country with its flag, and the Profile preference (flag or ISO code) must reach it like every
other table. ``home.js`` builds the cell with ``BWCountryFlag.html()``; this cuts the real ``openMapDetail`` out of the page script and
runs it over the real ``country-flag.js`` and ``modal-table.js`` on a ``domino`` document. Trend and top ASN per country have no
backend and are not in the table.

Skipped when node or ``domino`` is absent: point ``BW_TEST_DOMINO`` at a ``domino`` package.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import COMPONENTS, ROOT, needs_dom, run_chunks  # noqa: E402

TEMPLATES = ROOT / "src/ui/app/templates"
SCRIPTS = [str(COMPONENTS / "country-flag.js"), str(COMPONENTS / "modal-table.js")]
PRE = (
    "const E = window.Element.prototype; if (!E.append) E.append = function (...n) { n.forEach((x) => this.appendChild(x)); };"
    "globalThis.$ = $; globalThis.bootstrap = bootstrap; globalThis.Node = window.Node;"
    "const formatNumber = (n) => String(n);"
    "window.bwChartLocale = { number: (n) => String(n) };"
    "const requestsMapData = { CN: { blocked: 30 }, US: { blocked: 10 }, ZZ: { blocked: 0 } };"
    "const countryNames = { CN: payload, US: 'United States' };"
)
CALL = (
    "openMapDetail();"
    "const rows = [...document.querySelectorAll('#bw-modal-table tbody tr')];"
    "return rows.map((tr) => { const c = tr.querySelector('[data-country]');"
    " return { country: c && c.getAttribute('data-country'), flag: !!(c && c.querySelector('img.bw-cc-flag')),"
    " chip: c && c.querySelector('.bw-cc-code') && c.querySelector('.bw-cc-code').textContent, text: tr.textContent }; });"
)


def _run(tmp_path, payload="China"):
    spec = {"chunks": [["  // Map Details:", "\n    });\n  }\n"]], "scripts": SCRIPTS, "pre": PRE, "call": CALL}
    return run_chunks(tmp_path, "home.js", spec, payload)


def test_home_page_loads_the_country_flag_component_before_home_js():
    source = (TEMPLATES / "home.html").read_text(encoding="utf-8")

    assert "js/components/country-flag.js" in source
    assert source.index("js/components/country-flag.js") < source.index("filename='js/pages/home.js'")


@needs_dom
def test_each_details_row_carries_the_country_mark(tmp_path):
    out = _run(tmp_path)

    assert out["error"] is None
    rows = out["result"]
    assert [r["country"] for r in rows] == ["CN", "US"], "ranked by blocked count, countries without blocks left out"
    assert all(r["flag"] for r in rows), "the flag mark is rendered, the preference hides one of the two marks"
    assert [r["chip"] for r in rows] == ["CN", "US"], "the ISO chip is rendered for the Code preference"
    assert "China" in rows[0]["text"] and "United States" in rows[1]["text"]


@needs_dom
@pytest.mark.parametrize("payload", ["a<img src=x onerror=window.pwned=1>b", 'a"><svg onload=1>'])
def test_the_country_name_is_text_not_markup(tmp_path, payload):
    out = _run(tmp_path, payload)

    assert out["error"] is None
    assert out["injected"] == 2, "only the two flag images, nothing the name could add"
    assert payload in out["result"][0]["text"]
