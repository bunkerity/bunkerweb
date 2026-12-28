"""CRS 4.31+ must keep inspecting with a configuration rendered for an older CRS 4.

The CRS files ship with the instance, the rendered configuration comes from the scheduler and stays on the instance.
CRS 4.31+ expects ``|METHOD|`` entries, an older render wrote a list separated by spaces. A BunkerWeb rules file in the CRS
folder, which such a configuration already includes, adds the piped entry. The rules are read from that file and applied
here the way libModSecurity applies them (macro expansion in ``@rx``, then ``@within`` in 911100 / 920430).
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODSEC = ROOT / "src" / "common" / "core" / "modsecurity"
NAME = "REQUEST-900-BUNKERWEB-LIST-FORMAT.conf"
SOURCE = MODSEC / "misc" / NAME
VENDORED = MODSEC / "files" / "coreruleset-v4" / "rules" / NAME

RULE = re.compile(r'^SecRule TX:(\w+) "@rx (.+?)" \\\n\s+"id:(\d+),phase:1,pass,t:none,nolog,setvar:\'tx\.\1=(.+?)\'"$', re.MULTILINE)


def apply_guard(variable: str, value: str, request: str) -> str:
    """The list after the guard's rule for ``variable``, on a request whose method or protocol is ``request``."""
    rules = {name: (operand, setvar) for name, operand, _, setvar in RULE.findall(VENDORED.read_text(encoding="utf-8"))}
    operand, setvar = rules[variable]
    macro = "%{REQUEST_METHOD}" if variable == "allowed_methods" else "%{REQUEST_PROTOCOL}"
    if not re.search(operand.replace(macro, request), value):
        return value
    return setvar.replace("%{tx." + variable + "}", value).replace(macro, request)


@pytest.mark.parametrize(
    "variable,value,request_value,allowed",
    [
        # the list an older BunkerWeb rendered, and an old one of a user
        ("allowed_methods", "GET POST HEAD", "GET", True),
        ("allowed_methods", "GET POST HEAD", "HEAD", True),
        ("allowed_methods", "GET", "GET", True),
        ("allowed_methods", "GET POST HEAD", "PUT", False),
        # already in the CRS 4.31+ form: left as it is
        ("allowed_methods", "|GET| |POST|", "GET", True),
        ("allowed_methods", "|GET| |POST|", "PUT", False),
        # a bare word appended to either form
        ("allowed_methods", "|GET| |POST| PROPFIND", "PROPFIND", True),
        ("allowed_methods", "GET POST |PROPFIND|", "GET", True),
        ("allowed_http_versions", "HTTP/1.1 HTTP/2.0", "HTTP/2.0", True),
        ("allowed_http_versions", "HTTP/1.1", "HTTP/2.0", False),
        ("allowed_http_versions", "|HTTP/1.1|", "HTTP/2.0", False),
        ("allowed_http_versions", "|HTTP/1.1|", "HTTP/1.1", True),
    ],
)
def test_the_guard_keeps_the_meaning_of_a_list_in_both_formats(variable, value, request_value, allowed):
    result = apply_guard(variable, value, request_value)
    assert (f"|{request_value}|" in result) is allowed
    if "|" in value and not re.search(rf"(?<!\S){re.escape(request_value)}(?!\S)", value):
        assert result == value


def test_the_guard_runs_before_the_rules_that_read_the_lists():
    rules = sorted(path.name for path in VENDORED.parent.glob("*.conf"))
    assert rules.index(NAME) < rules.index("REQUEST-901-INITIALIZATION.conf")
    for template in ("server-http/modsecurity-rules.conf.modsec", "http/modsecurity-rules-global-crs.conf.modsec"):
        assert "files/coreruleset-v4/rules/*.conf" in (MODSEC / "confs" / template).read_text(encoding="utf-8")


@pytest.mark.parametrize("argument,copied", [("4", True), ("3", False), ("plugin", False)])
def test_the_patch_script_brings_the_guard_back_on_every_crs_4_update(tmp_path, argument, copied):
    rules = tmp_path / ("plugin" if argument == "plugin" else f"files/coreruleset-v{argument}/rules")
    rules.mkdir(parents=True)
    subprocess.run([shutil.which("bash"), str(MODSEC / "misc" / "patch.sh"), argument], cwd=tmp_path, check=True, capture_output=True)
    assert (rules / NAME).is_file() is copied
    if copied:
        assert (rules / NAME).read_bytes() == SOURCE.read_bytes() == VENDORED.read_bytes()
