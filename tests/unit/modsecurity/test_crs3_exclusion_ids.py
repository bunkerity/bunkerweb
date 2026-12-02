"""The shipped CRS exclusions only name rule ids that some shipped rule still defines.

BunkerWeb moved its own ModSecurity rules (the body parser rules ``200002``..``200006`` among them) to the ``98xxxxx``
ledger. The WordPress, Nextcloud and XenForo exclusion files of CRS v3 remove those rules by number with
``ctl:ruleRemoveById``. A ``ctl`` that names an id no loaded rule carries is silently a no-op, so the application
exclusions stopped relaxing the body parser denials without any error.

``misc/patch.sh`` carries the renumbering into the vendored files (as it carries the anomaly score hooks), and this
test pins the result: every single id removed or retargeted by a ``ctl`` of a shipped CRS rule file is defined by a
rule of the CRS itself or of BunkerWeb's own confs.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "src" / "common" / "core"
MODSEC_FILES = CORE / "modsecurity" / "files"
RULE_FILES = sorted(MODSEC_FILES.glob("coreruleset-v*/rules/*.conf"))
PATCH_SCRIPT = CORE / "modsecurity" / "misc" / "patch.sh"

DEFINED = re.compile(r"\bid:\s*'?(\d+)")
REFERENCED = re.compile(r"\bctl:ruleRemove(?:Target)?ById=(\d+)(?![\d-])")
# Rules that used to be named by id in the CRS application exclusions and now carry another number.
RENUMBERED = {
    "200002": "9800200",
    "200003": "9800201",
    "200004": "9800202",
    "200005": "9800203",
    "200006": "9800204",
}


def defined_ids() -> set[str]:
    found: set[str] = set()
    for path in [*RULE_FILES, *(p for p in CORE.glob("*/confs/**/*") if p.is_file())]:
        found |= set(DEFINED.findall(path.read_text(encoding="utf-8", errors="replace")))
    return found


def test_the_scan_sees_the_crs_exclusion_files():
    names = {path.name for path in RULE_FILES}
    assert {
        "REQUEST-903.9002-WORDPRESS-EXCLUSION-RULES.conf",
        "REQUEST-903.9003-NEXTCLOUD-EXCLUSION-RULES.conf",
        "REQUEST-903.9006-XENFORO-EXCLUSION-RULES.conf",
    } <= names
    # the ids a v3 exclusion has to reach are defined by BunkerWeb's own body parser rules
    assert set(RENUMBERED.values()) <= defined_ids()


@pytest.mark.parametrize("path", RULE_FILES, ids=lambda p: f"{p.parent.parent.name}/{p.name}")
def test_every_ctl_names_a_rule_that_is_shipped(path):
    defined = defined_ids()
    # a commented-out example is not a directive
    text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
    dangling = sorted({rule_id for rule_id in REFERENCED.findall(text) if rule_id not in defined})
    hints = {rule_id: RENUMBERED[rule_id] for rule_id in dangling if rule_id in RENUMBERED}
    assert dangling == [], f"{path.name} removes rule ids no shipped rule defines: {dangling} (renumbered since: {hints})"


def test_the_patch_script_renumbers_the_exclusions_on_every_crs_update():
    """``misc/crs.sh`` re-clones the CRS and runs ``patch.sh`` on it: the fix has to live there, or the next update undoes it."""
    script = PATCH_SCRIPT.read_text(encoding="utf-8")
    for old, new in RENUMBERED.items():
        assert old in script and new in script, f"patch.sh does not map {old} -> {new}"
