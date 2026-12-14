"""Shared DataTables chrome: every list table gets the same footer and the split toolbar.

`bwNormalizeTableLayout` rewrites the page's own `layout` before DataTables reads it: the footer
features (`info`, `pageLength`, `paging`) leave whatever slot the page put them in and land in the
standard footer, and a toolbar with the search on the right is mirrored so search and Filters read
first. A layout without any footer feature is not a list table and stays as written.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[3] / "src/ui/app/static/js"


def _run(body):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed to exercise the layout normaliser")
    source = (JS / "dataTableInit.js").read_text(encoding="utf-8")
    start = source.index("const BW_TABLE_PAGE_SIZES")
    loader = source.index("(function bwLoadRowActions()")
    helpers = source.index("const BW_FOOTER_FEATURES")
    end = source.index("function collectDataTableSearchPaneEntries(")
    script = "const assert = require('node:assert/strict');\n"
    script += source[start:loader] + source[helpers:end] + body
    result = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_small_tables_get_the_full_footer_and_the_split_toolbar():
    # services.js under 11 rows: info only, no pager; search + Filters on the right.
    _run("""
const options = {layout: {
  top1: {searchPanes: {columns: [3]}},
  topStart: {buttons: ['colvis']},
  topEnd: {search: true, buttons: [{extend: 'toggle_filters'}]},
  bottomStart: {info: true},
  bottomEnd: {},
}};
const applied = bwNormalizeTableLayout(options);
assert.deepEqual(applied, {footer: true, split: true});
assert.deepEqual(options.layout.bottomStart, {info: true, pageLength: {menu: [10, 25, 50, 100, 500, 1000]}});
assert.deepEqual(Object.keys(options.layout.bottomEnd), ['paging']);
assert.equal(options.layout.bottomEnd.paging.firstLast, true);
assert.deepEqual(options.layout.topStart, {search: true, buttons: [{extend: 'toggle_filters'}]});
assert.deepEqual(options.layout.topEnd, {buttons: ['colvis']});
assert.deepEqual(options.layout.top1, {searchPanes: {columns: [3]}}, 'other slots are kept');
""")


def test_string_and_array_slots_are_moved_and_bad_page_lengths_reset():
    # workflows.js writes the footer as names; plugin_page.js puts pageLength at the top.
    _run("""
const options = {pageLength: 7, layout: {
  topStart: {pageLength: {menu: [5, 7]}, buttons: ['copy']},
  bottomStart: ['pageLength', 'info'],
  bottomEnd: 'paging',
}};
assert.deepEqual(bwNormalizeTableLayout(options), {footer: true, split: false});
assert.deepEqual(options.layout.topStart, {buttons: ['copy']});
assert.equal(options.layout.bottomStart.info, true);
assert.ok(options.layout.bottomEnd.paging);
assert.equal(options.pageLength, 10, 'a size the menu does not offer falls back to 10');
const kept = {pageLength: 25, layout: {bottomStart: {info: true}}};
bwNormalizeTableLayout(kept);
assert.equal(kept.pageLength, 25);
""")


def test_a_layout_without_footer_features_is_left_alone():
    _run("""
const layout = {topStart: {buttons: ['copy']}, topEnd: null, bottomStart: null};
const options = {layout: JSON.parse(JSON.stringify(layout))};
assert.deepEqual(bwNormalizeTableLayout(options), {footer: false, split: false});
assert.deepEqual(options.layout, layout);
assert.deepEqual(bwNormalizeTableLayout({}), {footer: false, split: false});
""")
