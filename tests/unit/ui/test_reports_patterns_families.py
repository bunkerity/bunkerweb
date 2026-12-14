"""Reports > Attack patterns: a CRS rule id maps to its family by id range.

The dry-run of 2026-11-17 saw 930xxx (traversal/LFI) and 941xxx (XSS) rules listed with no category and the
Attack families table hold a single row (SQL injection, 100 %). Only 942 and 932 were known.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PAGES = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "static" / "js" / "pages"
NODE = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _node(body: str):
    script = f"""
global.window = {{}};
global.$ = () => ({{ ready() {{}} }});
global.document = {{}};
require({str(PAGES / "reports-patterns.js")!r});
const P = window.BWReportsPatterns;
{body}
"""
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


# Every file of CRS 4 (rules/REQUEST-9xx, RESPONSE-9xx) and the family it belongs to.
CRS4 = {
    "911100": "method",
    "913100": "scanner",
    "920350": "protocol",
    "921110": "protocol",
    "922100": "protocol",
    "930100": "lfi",
    "930110": "lfi",
    "931130": "rfi",
    "932100": "rce",
    "933100": "php",
    "934100": "generic",
    "941100": "xss",
    "941110": "xss",
    "941160": "xss",
    "941390": "xss",
    "942100": "sqli",
    "943100": "session",
    "944100": "java",
    "950100": "leakage",
    "951110": "leakage",
    "952100": "leakage",
    "953100": "leakage",
    "954100": "leakage",
    "949110": "anomaly",
    "959100": "anomaly",
    "980130": "anomaly",
}


@NODE
def test_every_crs4_family_is_mapped_by_its_id_range():
    out = _node(f"console.log(JSON.stringify(Object.keys({json.dumps(CRS4)}).map((id) => [id, P.familyFor(id)])));")

    assert {rule: family for rule, family in out} == CRS4


@NODE
def test_any_id_in_a_range_maps_not_only_the_listed_ones():
    out = _node("""console.log(JSON.stringify(["930999", "941999", "942001", 930120].map((id) => P.familyFor(id))));""")

    assert out == ["lfi", "xss", "sqli", "lfi"]


@NODE
def test_unknown_or_hostile_ids_have_no_family():
    # a CRS plugin id (7 digits), custom rules, the init/exception files, and keys that resolve on a plain object's prototype
    out = _node("""console.log(JSON.stringify(["9501100", "1000", "901001", "905100", "constructor", "__proto__", "", null].map((id) => P.familyFor(id))));""")

    assert out == [None] * 8


@NODE
def test_tally_counts_every_family_and_leaves_the_anomaly_score_out_of_the_attack_total():
    out = _node("""
      const rules = [
        { rule_id: "949110", count: 400 },
        { rule_id: "942100", count: 348 },
        { rule_id: "930100", count: 120 },
        { rule_id: "930110", count: 80 },
        { rule_id: "941100", count: 60 },
        { rule_id: "941390", count: 40 },
        { rule_id: "9501100", count: 5 },
      ];
      console.log(JSON.stringify(P.tally(rules)));
    """)

    assert out["counts"] == {"sqli": 348, "lfi": 200, "xss": 100}
    # the anomaly evaluation fires once more per blocked request: it is not an attack and would swamp the shares
    assert "anomaly" not in out["counts"]
    # the share of a family is read against the fires of known attack families and unknown rules alike
    assert out["total"] == 348 + 200 + 100 + 5


@NODE
def test_the_attack_families_table_and_the_tiles_read_one_tally():
    out = _node("""
      const rules = [
        { rule_id: "942100", count: 7 },
        { rule_id: "932100", count: 3 },
        { rule_id: "941100", count: 2 },
      ];
      const tally = P.tally(rules);
      console.log(JSON.stringify({ tally, labels: Object.keys(tally.counts).map((f) => P.familyLabel(f)) }));
    """)

    assert out["tally"]["counts"] == {"sqli": 7, "rce": 3, "xss": 2}
    assert out["labels"] == ["SQL injection", "RCE / command", "Cross-site scripting (XSS)"]


@NODE
def test_every_family_has_a_label_and_a_key():
    out = _node("""console.log(JSON.stringify(P.familyKeys().map((f) => [f, P.familyLabel(f)])));""")

    families = {family for family in CRS4.values()}
    assert {family for family, _ in out} == families
    for family, label in out:
        assert label and label != family, family
