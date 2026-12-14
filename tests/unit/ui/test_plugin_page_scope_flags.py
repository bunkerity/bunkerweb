"""Plugin page, design port part A: equal-height cards and the per-user flag-or-code preference.

PL-6: every card of the metrics grid fills its column, so cards of one row share a height. PL-5: the scope
select needs per-service metrics the plugin page does not have (see the P-PLUGIN-PAGE report); the page must
not grow a select that changes nothing. The bad behavior history country filter draws its cell through
``BWCountryFlag.html()`` so it follows the Profile preference (``data-cc-style``).
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src/ui/app"
PAGE_JS = UI / "static/js/pages/plugin_page.js"
FLAG_JS = UI / "static/js/components/country-flag.js"
CSS = UI / "static/css/pages/plugins.css"


def _render(pre_render):
    env = Environment(
        loader=ChoiceLoader(
            [DictLoader({"dashboard.html": "{% block content %}{% endblock %}{% block scripts %}{% endblock %}"}), FileSystemLoader(UI / "templates")]
        ),
        autoescape=True,
    )
    env.globals.update(url_for=lambda endpoint, **kw: f"/static/{kw['filename']}" if endpoint == "static" else f"/{endpoint}")
    return env.get_template("plugin_page.html").render(
        plugin={"id": "badbehavior", "name": "Bad behavior", "type": "core", "version": "1.0", "settings": {"X": {}}},
        plugin_text=lambda _id, _key, fallback: fallback,
        human_readable_number=lambda value: value,
        is_used=True,
        is_metrics=True,
        plugin_page="",
        pre_render={"status": "ok", "data": pre_render},
        script_nonce="n",
        style_nonce="n",
    )


CARDS = {
    "ping_service": {"value": "up", "title": "Service"},
    "info_version": {"value": "1.2", "title": "Version"},
    "date_last_run": {"value": "2026-12-14", "title": "Last run"},
    "count_blocked": {"value": 3, "title": "Blocked"},
    "top_ips": {"data": {"ip": ["1.2.3.4"], "count": [1]}},
    "list_wide": {"data": {"a": ["x"], "b": [1], "c": [2]}},
}


def test_every_card_of_the_grid_fills_its_column():
    html = _render(CARDS)
    row = html[html.index('<div class="row') :]
    assert "bw-pp-grid" in row.split(">", 1)[0]
    for marker in ("bx bx-up-arrow-circle", "bx bx-info-circle", "bx bx-calendar"):
        card = row[: row.index(marker)].rsplit('<div class="card', 1)[1].split(">", 1)[0]
        assert "h-100" in card, f"card holding {marker} does not fill its column: {card}"


def test_page_loads_the_shared_country_flag_helper_before_its_script():
    html = _render(CARDS)
    flag, page = html.index("js/components/country-flag.js"), html.index("js/pages/plugin_page.js")
    assert flag < page


def test_no_scope_select_without_per_service_metrics():
    # PL-5 is reported not buildable: a select that changes nothing would fake the data.
    assert "pp-scope" not in _render(CARDS)


def test_the_grid_rule_lives_in_the_page_sheet_with_logical_properties_only():
    css = CSS.read_text(encoding="utf-8")
    block = re.search(r"\.bw-pp-grid[^{]*\{[^}]*\}", css)
    assert block, "no .bw-pp-grid rule in plugins.css"
    assert not re.search(r"\b(left|right|margin-left|margin-right|padding-left|padding-right)\b\s*:", block.group(0))


@pytest.mark.skipif(shutil.which("node") is None, reason="node is needed to run the page script")
def test_history_country_cell_goes_through_the_shared_flag_helper():
    script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
let captured;
const table = {id: 'table-list-bad-behavior-history', dataset: {}};
const headers = ['date', 'country'].map((c) => ({attr: () => c}));
function wrap(sel) {
  const o = {
    length: 1,
    each(fn) { if (sel === 'table[data-table-key]') fn.call(table); else if (sel === 'thead th') headers.forEach((th, i) => fn.call(th, i)); return o; },
    ready(fn) { fn(); return o; }, on() { return o; }, removeClass() { return o; }, addClass() { return o; },
    val() { return sel === '#base_flags_url' ? '/static/img/flags' : '5'; },
    data(k) { return k === 'table-key' ? 'list_bad_behavior_history' : undefined; },
    attr() { return ""; },
    find(s) { const f = wrap('thead th'); f.length = 2; return f; },
    text() { return ''; },
  };
  if (/^#table-.*-(order|types)$/.test(sel)) o.length = 0;
  return o;
}
const sandbox = {window: {}, document: {adoptedStyleSheets: []}, console};
sandbox.window = sandbox;
sandbox.jQuery = sandbox.$ = (sel) => {
  if (sel === table) { const o = wrap('table'); o.find = () => { const f = wrap('thead th'); f.length = 2; return f; }; return o; }
  if (sel && sel.attr && !sel.id) return {attr: () => sel.attr()};
  return wrap(sel);
};
sandbox.$.fn = {DataTable: function () {}};
sandbox.initializeDataTable = (opts) => { captured = opts; };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), sandbox);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), sandbox);
setTimeout(() => {
  const def = captured.dataTableOptions.columnDefs.find((d) => d.render);
  const cell = def.render('FR', 'display');
  assert.match(cell, /bw-cc-flag/);
  assert.match(cell, /bw-cc-code/);
  assert.match(cell, /\/static\/img\/flags\/fr\.svg/);
  assert.match(def.render('unknown', 'display'), /zz\.svg/);
  assert.equal(def.render('FR', 'sort'), 'FR');
}, 20);
"""
    result = subprocess.run([shutil.which("node"), "-e", script, str(FLAG_JS), str(PAGE_JS)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
