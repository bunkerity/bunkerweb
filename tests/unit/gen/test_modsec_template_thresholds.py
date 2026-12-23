"""A level template (low, medium, high) never overrides a CRS value that another configuration set.

Its ``modsec`` config runs after every other one of its file, so it may only replace a value that is still unset or still
the CRS default, and only when the core did not note before the CRS that a configuration had already set it.

With global CRS the server-level rules, the template among them, run before the whole http-level file: nginx appends the
parent rules after the child ones. There the values are still unset, whatever the http-level configurations set later.
"""

import re
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"
CONFS = CORE / "modsecurity" / "confs"
CRS_INCLUDE = "include /usr/share/bunkerweb/core/modsecurity/files/coreruleset-"

INBOUND, OUTBOUND, DETECTION = "inbound_anomaly_score_threshold", "outbound_anomaly_score_threshold", "detection_paranoia_level"
# variable -> marker the core sets when a configuration set it before the CRS
MARKERS = {INBOUND: "bw_set_inbound_threshold", OUTBOUND: "bw_set_outbound_threshold", DETECTION: "bw_set_detection_paranoia_level"}
CRS_DEFAULTS = {INBOUND: "5", OUTBOUND: "4", DETECTION: "1"}
# what each level changes; medium and high thresholds are the CRS defaults, so there is nothing to set for those
LEVELS = {"low": {INBOUND: "6", OUTBOUND: "5"}, "medium": {}, "high": {DETECTION: "2"}}


def user_includes_end(text: str) -> int:
    return max(found.end() for found in re.finditer(r"^include \S*modsec-crs\S*$", text, re.M))


def test_the_core_notes_set_values_between_the_user_includes_and_the_crs():
    text = (CONFS / "server-http" / "modsecurity-rules.conf.modsec").read_text(encoding="utf-8")
    for variable, marker in MARKERS.items():
        rule = re.search(rf'^SecRule &TX:{variable} "!@eq 0" .*setvar:tx\.{marker}=1"$', text, re.M)
        assert rule, f"nothing notes that {variable} is set"
        assert user_includes_end(text) < rule.start() < text.index(CRS_INCLUDE), f"the note for {variable} must follow the user includes and precede the CRS"


def test_global_crs_never_leaves_the_detection_level_of_high_under_the_blocking_one():
    """``high`` sets detection level 2 before the CRS there: a blocking level of 3 would have rule 901500 deny every request."""
    text = (CONFS / "http" / "modsecurity-rules-global-crs.conf.modsec").read_text(encoding="utf-8")
    guard = re.search(
        r'^SecRule TX:detection_paranoia_level "@eq 2" "id:9800023,.*chain"\n'
        r'  SecRule TX:blocking_paranoia_level\|TX:paranoia_level "@gt 2" "setvar:tx\.detection_paranoia_level=%\{MATCHED_VAR\}"$',
        text,
        re.M,
    )
    assert guard
    assert user_includes_end(text) < guard.start() < text.index(CRS_INCLUDE)


def apply_template(level: str, tx: dict) -> dict:
    """Just enough ModSecurity for these files: (chained) SecRules over TX variables and their counts."""
    text = (CORE / "templates" / "templates" / level / "configs" / "modsec" / "anomaly_score.conf").read_text(encoding="utf-8")
    tx, alive = dict(tx), True
    for line in text.replace("\\\n", " ").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        rule = re.match(r'SecRule (\S+) "@(eq|rx) ([^"]+)"\s+"(.*)"$', line.strip())
        assert rule, f"{level}: the test cannot evaluate {line!r}"
        targets, operator, argument, actions = rule.groups()
        values = []
        for target in targets.split("|"):
            name = target.split(":", 1)[1]
            if target.startswith("&"):
                values.append(str(int(name in tx)))
            elif name in tx:
                values.append(tx[name])
        matched = alive and any(value == argument if operator == "eq" else bool(re.search(argument, value)) for value in values)
        if matched:
            tx.update(re.findall(r"setvar:tx\.(\w+)=(\d+)", actions))
        alive = matched if re.search(r"\bchain$", actions) else True
    return {name: value for name, value in tx.items() if name in MARKERS}


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("start", [{}, CRS_DEFAULTS], ids=["unset", "crs default"])
def test_a_template_replaces_what_no_configuration_set(level, start):
    assert apply_template(level, start) == {**start, **LEVELS[level]}


@pytest.mark.parametrize("level", LEVELS)
def test_a_template_keeps_a_crs_default_that_a_configuration_set(level):
    noted = {marker: "1" for marker in MARKERS.values()}
    assert apply_template(level, {**CRS_DEFAULTS, **noted}) == CRS_DEFAULTS


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("value", ["3", "50"])
def test_a_template_keeps_any_other_value(level, value):
    """Set after the CRS, so not noted: a value that is not the CRS default stays."""
    start = {name: value for name in MARKERS}
    assert apply_template(level, start) == start


@pytest.mark.parametrize("version", ["3", "4"])
def test_the_crs_defaults_are_what_medium_and_high_rely_on(version):
    text = (CORE / "modsecurity" / "files" / f"coreruleset-v{version}" / "rules" / "REQUEST-901-INITIALIZATION.conf").read_text(encoding="utf-8")
    assert "setvar:'tx.inbound_anomaly_score_threshold=5'" in text
    assert "setvar:'tx.outbound_anomaly_score_threshold=4'" in text
