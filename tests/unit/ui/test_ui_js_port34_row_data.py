"""Bulk unban, duration change and config or cache delete act on the selected rows, not on whatever cell sits at a position.

The column picker removes a hidden column's cells from the row, so every later cell moves one place left: ``td:eq(3)`` was the IP
address and, with the Date column hidden, became the country. ``bans.js`` and ``cache.js`` read the cells by position (and
``bans.js`` compared the scope cell's text with the translated word "Global"), so unbanning or deleting after hiding a column sent the
wrong IP, the wrong scope or the wrong file. They now read the row's data, which does not move. ``configs.js`` reads a JSON array by
the row's ``data-config-index`` and never depended on a cell, which the third test pins.

Runs the real functions, cut out of the page scripts, over a ``domino`` document with a stubbed DataTable (see
``_ui_js_port34_driver.py``; skipped without node and domino).
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import PAGES, needs_dom, run_chunks  # noqa: E402

# a stubbed DataTable over `trs` (rows as the DOM holds them) and `rowsData` (what DataTables holds for each); `rows().every()` is the
# data-driven API, `rows().nodes().to$()` the DOM-driven one the old code used
DATATABLE_STUB = """
$.fn.dataTable = { isDataTable: () => true };
$.fn.DataTable = function () {
  return {
    rows: () => ({
      nodes: () => ({ to$: () => $(trs) }),
      every: (fn) => rowsData.forEach((data, i) => fn.call({ data: () => data, node: () => trs[i] })),
    }),
    row: (node) => ({ data: () => rowsData[trs.indexOf(node)] }),
  };
};
"""

BANS_PRE = """
// what /bans/fetch sends: `service` and `ip` are escaped by the server
const rowsData = [
  { ip: "1.2.3.4", scope: "service", service: "a&lt;b&amp;c", time_left: "3 hours", remaining: 10800, permanent: false, kind: "ban" },
  { ip: "5.6.7.8", scope: "service", service: "_", time_left: "2 hours", remaining: 7200, permanent: false, kind: "ban" },
  { ip: "9.9.9.9", scope: "global", service: "_", time_left: "permanent", remaining: 0, permanent: true, kind: "crowdsec_lease" },
];
// the Date column (2) is hidden: its cells are gone, the others moved one place left
const trs = rowsData.map((r) =>
  $(`<tr><td></td><td></td><td><span>FR</span></td><td>${r.ip}</td><td>reason</td><td><span>${r.scope === "global" ? "Global" : "Service"}</span></td>`
    + `<td><span>${r.scope === "global" ? "Global" : r.service}</span></td><td>end</td><td>${r.time_left}</td><td></td></tr>`)[0]);
""" + DATATABLE_STUB

BANS_SPEC = {
    "scripts": [str(PAGES / "bans-time-left.js")],
    "chunks": [
        ["?\n  const decodeEntities = ", "\n  };\n"],
        ["?\n  const banFromRowData = ", "\n  };\n"],
        ["\n  const getSelectedBans = ", "\n  };\n"],
    ],
    "pre": BANS_PRE,
    "call": "return getSelectedBans();",
}


@needs_dom
def test_bans_selection_survives_a_hidden_column(tmp_path):
    out = run_chunks(tmp_path, "bans.js", BANS_SPEC)
    assert out["error"] is None
    picked = [(b["ip"], b["ban_scope"], b["service"], b["kind"]) for b in out["result"]]
    assert picked == [
        ("1.2.3.4", "service", "a<b&c", "ban"),  # the true name, not the escaped text the server sent
        ("5.6.7.8", "service", None, "ban"),  # a service ban with no name is the default server: no name is sent
        ("9.9.9.9", "global", None, "crowdsec_lease"),
    ]
    assert out["result"][0]["time_remaining"] == "3 hours"
    assert out["result"][2]["time_remaining"] == "Permanent"


CACHE_PRE = """
const rowsData = [
  ["", "", '<a href="/cache/x">file.pem</a>', "job-a", "plugin-a", '<a href="/services/s1">s1</a>', "2026-01-01"],
  ["", "", '<a href="/cache/y">other.json</a>', "job-b", "plugin-b", '<span class="svc-scope cache-scope-global" data-scope="global">Global</span>', "2026-01-02"],
];
// the Job name column (3) is hidden
const trs = rowsData.map((r) => $(`<tr><td></td><td></td><td>${r[2]}</td><td>${r[4]}</td><td>${r[5]}</td><td>${r[6]}</td></tr>`)[0]);
""" + DATATABLE_STUB

CACHE_SPEC = {
    "chunks": [
        ["?\n  const cacheFileFromRowData = ", "\n  };\n"],
        ["\n  const getSelectedCacheFiles = ", "\n  };\n"],
    ],
    "pre": CACHE_PRE,
    "call": "return getSelectedCacheFiles();",
}


@needs_dom
def test_cache_selection_survives_a_hidden_column(tmp_path):
    out = run_chunks(tmp_path, "cache.js", CACHE_SPEC)
    assert out["error"] is None
    picked = [(c["fileName"], c["jobName"], c["plugin"], c["service"]) for c in out["result"]]
    assert picked == [("file.pem", "job-a", "plugin-a", "s1"), ("other.json", "job-b", "plugin-b", "global")]


@needs_dom
def test_configs_selection_never_depended_on_a_cell(tmp_path):
    spec = {
        "chunks": [["\n  const rowConfig = ", "];\n"], ["\n  const getSelectedConfigs = ", "\n  };\n"]],
        "pre": """
const configsData = [{ name: "c1", type: "http", service: "s1" }, { name: "c2", type: "server-http", service: "global" }];
// no cell at all: the selection comes from the row's data-config-index
const trs = configsData.map((_, i) => Object.assign($("<tr>")[0], { dataset: { configIndex: String(i) } }));
const rowsData = configsData;
"""
        + DATATABLE_STUB,
        "call": "return getSelectedConfigs();",
    }
    out = run_chunks(tmp_path, "configs.js", spec)
    assert out["error"] is None
    assert [(c["name"], c["type"], c["service"]) for c in out["result"]] == [("c1", "HTTP", "s1"), ("c2", "SERVER-HTTP", "global")]


@pytest.mark.parametrize("page", ["bans.js", "cache.js", "configs.js"])
def test_selected_rows_are_not_read_by_cell_position(page):
    source = (PAGES / page).read_text(encoding="utf-8")
    assert "td:eq(" not in source, "a cell is read by its position: a hidden column moves it, read the row's data"
