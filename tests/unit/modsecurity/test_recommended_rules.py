"""Every rule of the vendored ``modsecurity.conf-recommended`` is accounted for.

BunkerWeb does not include that file: its templates carry their own copies of the rules it wants. A ModSecurity bump
can therefore add a recommended rule, or a new internal error flag for rule ``200005``, that nobody sees. These tests
fail on either one until somebody says where BunkerWeb has it, or why it does not.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODSECURITY = ROOT / "src/deps/src/modsecurity"
CONFS = ROOT / "src/common/core/modsecurity/confs"
SERVICE = "server-http/modsecurity-rules.conf.modsec"
GLOBAL_SERVER = "server-http/modsecurity-rules-global-crs.conf.modsec"
GLOBAL_HTTP = "http/modsecurity-rules-global-crs.conf.modsec"
BODY = (SERVICE, GLOBAL_SERVER)
MULTIPART = (SERVICE, GLOBAL_HTTP)

# upstream id -> ((BunkerWeb ids, templates that must define them) or None, why it is not carried or what differs)
UPSTREAM = {
    "200000": (((9800010,), MULTIPART), "XML body processor"),
    "200001": (((9800011,), MULTIPART), "JSON body processor"),
    "200002": (((9800200, 9800203), BODY), "body parse error; 9800203 is its form under ProcessPartial"),
    "200003": (((9800201,), MULTIPART), "multipart strict validation"),
    "200004": (((9800202,), MULTIPART), "multipart unmatched boundary"),
    "200005": (((9800204,), MULTIPART), "only the multipart file name mismatch flag; the PCRE flags do not block"),
    "200007": (None, "not carried: BunkerWeb puts no limit of its own on the number of arguments"),
    "200009": (None, "not carried, BW-3339"),
    "200016": (((9800205,), MULTIPART), "filename parameter inside a quoted part name"),
    "200017": (None, "not carried: NGINX itself refuses a request target without a path"),
}
# The TX:MSC_* flags libModSecurity raises, which upstream rule 200005 blocks on as one family.
FLAGS = {"MSC_MULTIPART_FILENAME_MISMATCH", "MSC_PCRE_ERROR", "MSC_PCRE_LIMITS_EXCEEDED"}


def directives(path: Path):
    """Every SecRule/SecAction as one logical line (continuations joined, comments dropped)."""
    text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
    return [line.strip() for line in re.sub(r"\\\n\s*", " ", text).splitlines() if re.match(r"\s*(?:SecRule|SecAction)\b", line)]


def rule_with_id(path: Path, rule_id) -> str:
    found = [line for line in directives(path) if re.search(rf"\bid:\s*'?{rule_id}\b", line)]
    # a rule may be written once per branch of a Jinja condition
    assert found, f"{path.relative_to(CONFS)} does not define rule {rule_id}"
    return found[0]


def test_every_recommended_rule_is_accounted_for():
    recommended = {match for line in directives(MODSECURITY / "modsecurity.conf-recommended") for match in re.findall(r"\bid:\s*'?(\d+)", line)}
    unknown, gone = sorted(recommended - set(UPSTREAM)), sorted(set(UPSTREAM) - recommended)
    assert not unknown, (
        f"ModSecurity's recommended configuration has rules BunkerWeb has never looked at: {unknown}. "
        "BunkerWeb does not include that file: add each rule to the templates, or decide not to, then record it in UPSTREAM."
    )
    assert not gone, f"UPSTREAM lists rules the vendored modsecurity.conf-recommended no longer has: {gone}. Review BunkerWeb's copy of each."


def test_every_internal_error_flag_is_known():
    found = {flag for path in (MODSECURITY / "src").rglob("*.cc") for flag in re.findall(r'"(MSC_[A-Z_]+)"', path.read_text(errors="replace"))}
    assert found == FLAGS, f"the TX:MSC_* flags of libModSecurity changed (upstream rule 200005 blocks on all of them): {sorted(found ^ FLAGS)}"


@pytest.mark.parametrize("upstream", [rule for rule, (carried, _) in UPSTREAM.items() if carried])
def test_a_carried_rule_is_defined_in_its_templates(upstream):
    ids, templates = UPSTREAM[upstream][0]
    for template in templates:
        for rule_id in ids:
            rule_with_id(CONFS / template, rule_id)


@pytest.mark.parametrize("template", MULTIPART)
def test_differing_file_names_are_refused_and_filename_star_alone_is_not(template):
    """libModSecurity 3.0.19 reads ``filename*`` and puts both names in ``FILES``: only two different names are refused
    by this rule (.NET clients send both, with the same value). The other bad forms are multipart strict errors."""
    assert rule_with_id(CONFS / template, 9800204).startswith('SecRule TX:MSC_MULTIPART_FILENAME_MISMATCH "!@streq 0" ')
