"""Shared chart pieces: the pie card, the ranked list and the dialog table.

The pure helpers (slice aggregation, scale rounding, search + paging) run under node; the macros are rendered
with Jinja to pin the mount points their scripts look for.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

APP = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
JS = APP / "static" / "js" / "components"
NODE = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _node(body: str):
    script = f"global.window = {{}};\n{body}"
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)


def _render(source: str) -> str:
    env = Environment(loader=FileSystemLoader(APP / "templates"), autoescape=True)
    env.globals["_"] = lambda key, **params: f"[{key}{json.dumps(params, sort_keys=True) if params else ''}]"
    return env.from_string(source).render()


# --- pie card ----------------------------------------------------------------------------------------------------------------------------


@NODE
def test_a_pie_keeps_the_largest_slices_and_folds_the_rest_into_others():
    out = _node(f"""
      require({str(JS / "pie-card.js")!r});
      const labels = ["a", "b", "Other", "c", "d", "e", "f", "g"];
      const series = [10, 70, 4, 30, 20, 5, 3, 1];
      console.log(JSON.stringify(window.BWPieCard.aggregate(labels, series, 5)));
    """)

    assert out["labels"] == ["b", "c", "d", "a", "e", "others"]
    # f (3) + g (1) are past the fifth slice, "Other" (4) was already a remainder.
    assert out["series"] == [70, 30, 20, 10, 5, 8]
    assert out["others"] is True
    assert out["slots"][-1] == 10


@NODE
def test_a_short_pie_has_no_others_slice():
    out = _node(f"""
      require({str(JS / "pie-card.js")!r});
      console.log(JSON.stringify(window.BWPieCard.aggregate(["x", "y"], [1, 2], 5)));
    """)

    assert out == {"labels": ["y", "x"], "series": [2, 1], "slots": [9, 7], "others": False}


# --- ranked list ------------------------------------------------------------------------------------------------------------------------


@NODE
@pytest.mark.parametrize(("value", "top"), [(0, 1), (7, 10), (13, 20), (24, 25), (40, 50), (100, 100), (1234, 2000)])
def test_the_ranked_scale_ends_on_a_round_number(value, top):
    out = _node(f"""
      require({str(JS / "top-table.js")!r});
      console.log(JSON.stringify(window.BWTopTable.scaleMax({value})));
    """)

    assert out == top


def test_the_ranked_list_card_ships_its_mount_points():
    html = _render('{% from "components/ranked-list.html" import ranked_list %}' '{{ ranked_list(id="top-ips", title="Top IPs", n=5) }}')

    assert 'id="top-ips"' in html
    assert "data-rank-body" in html
    assert "data-rank-topn" in html
    assert "data-rank-detail" in html
    for choice in (3, 5, 10):
        assert f'<option value="{choice}"' in html
        assert f"[charts.rank.top_n{{&#34;n&#34;: {choice}}}]" in html
    assert '<option value="5" selected>' in html


def test_the_ranked_list_card_can_drop_details():
    html = _render('{% from "components/ranked-list.html" import ranked_list %}' '{{ ranked_list(id="r", title="R", details=false) }}')

    assert "data-rank-detail" not in html


# --- donut macro ------------------------------------------------------------------------------------------------------------------------


def test_the_pie_card_shell_hides_details_until_others_shows():
    html = _render('{% from "components/chart-donut.html" import chart_donut %}' '{{ chart_donut(id="reasons", title="Reasons", pie=true, series=[1]) }}')

    assert 'class="card bw-pie-card"' in html
    assert 'class="bw-pie-well"' in html
    assert 'id="reasons" class="bw-pie-chart" role="img" aria-label="Reasons"' in html
    detail = html.split('data-pie-detail="reasons"', 1)[1].split(">", 1)[0]
    assert "hidden" in detail
    assert 'id="reasons-data"' in html


def test_the_plain_donut_keeps_its_mount_point_and_data():
    html = _render('{% from "components/chart-donut.html" import chart_donut %}' '{{ chart_donut(id="ips", title="IPs", title_key="k.ips") }}')

    assert "bw-pie" not in html
    assert 'id="ips" class="w-100" role="img" aria-label="[k.ips]"' in html
    assert '<script type="application/json" id="ips-data">' in html


def test_chart_data_islands_are_json_scripts_not_readable_text():
    """A visually-hidden node is still read by a screen reader and copied by select-all: raw JSON must not live in one."""
    html = _render(
        '{% from "components/chart-area.html" import chart_area %}{% from "components/chart-donut.html" import chart_donut %}'
        '{% from "components/geo-map.html" import geo_map %}'
        '{{ chart_area(id="a", title="A") }}{{ chart_donut(id="d", title="D", pie=true) }}{{ geo_map(id="g", title="G") }}'
    )

    for island in ("a-data", "d-data", "g-data"):
        assert f'<script type="application/json" id="{island}">' in html
    assert "visually-hidden" not in html


def test_no_template_leaves_json_in_a_visually_hidden_node():
    offenders = []
    for path in sorted((APP / "templates").rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r'class="visually-hidden"[^>]*>\s*(\{\{[^<]*tojson[^<]*\}\}|\{\})\s*</', text):
            offenders.append(f"{path.relative_to(APP)}: {match.group(0)[:80]}")

    assert offenders == []


# --- dialog table -----------------------------------------------------------------------------------------------------------------------


@NODE
def test_the_dialog_table_searches_then_pages():
    out = _node(f"""
      require({str(JS / "modal-table.js")!r});
      const rows = Array.from({{ length: 23 }}, (_, i) => ({{ label: i % 2 ? "odd " + i : "even " + i }}));
      const search = (row) => row.label;
      const M = window.BWModalTable;
      console.log(JSON.stringify({{
        first: M.slice(rows, {{ page: 0, size: 10, search }}),
        last: M.slice(rows, {{ page: 99, size: 10, search }}),
        odd: M.slice(rows, {{ query: " ODD ", page: 1, size: 10, search }}),
        none: M.slice(rows, {{ query: "zzz", page: 3, size: 10, search }}),
      }}));
    """)

    assert (out["first"]["total"], out["first"]["from"], out["first"]["to"], len(out["first"]["rows"])) == (23, 0, 10, 10)
    # A page past the end is clamped to the last one.
    assert (out["last"]["page"], out["last"]["from"], out["last"]["to"], out["last"]["pages"]) == (2, 20, 23, 3)
    assert (out["odd"]["total"], out["odd"]["page"], len(out["odd"]["rows"])) == (11, 1, 1)
    assert out["odd"]["rows"][0]["label"] == "odd 21"
    assert (out["none"]["total"], out["none"]["page"], out["none"]["rows"]) == (0, 0, [])
