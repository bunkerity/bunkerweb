"""Rule 9800000, the ModSecurity kill switch of whitelisted clients (GitHub #4248), through the real Configurator and Templator.

libModSecurity 3.0.17 runs the non-disruptive actions of a rule (``ctl``) before its disruptive one (``allow``) and executes a
disruptive action only while the engine is ``On``. So ``allow,ctl:ruleEngine=Off`` switched the engine off and then dropped the
``allow``: the rest of phase 1 still ran and logged for whitelisted clients. A bare ``allow`` fixes ``On`` but does nothing in
``DetectionOnly``. The rule now is ``pass,ctl:ruleEngine=Off,skipAfter:BW_WHITELIST_END``: ``ctl`` disables phases 2 to 5 and
``skipAfter`` (not disruptive, so it also runs in ``DetectionOnly``) jumps over the rest of phase 1 to a marker emitted after the
last rule file of the template. Measured on the real engine in ``.cache/rc2-1619/L44/``.
"""

import logging
import re
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
CORE = ROOT / "src" / "common" / "core"
SETTINGS = ROOT / "src" / "common" / "settings.json"

RULE = 'SecRule ENV:is_whitelisted "yes" "id:9800000,phase:1,pass,nolog,ctl:ruleEngine=Off,skipAfter:BW_WHITELIST_END"'
MARKER = "SecMarker BW_WHITELIST_END"


@pytest.fixture(scope="module")
def render():
    """``render(**variables)`` -> ``{relative path: text}`` of every file the Templator writes, memoised."""
    import Templator as T  # type: ignore
    from Configurator import Configurator  # type: ignore

    with tempfile.TemporaryDirectory() as root:
        sandbox = Path(root)
        original_sep = T.sep
        T.sep = str(sandbox)
        plugins = sandbox / "plugins"
        plugins.mkdir()
        pro_plugins = sandbox / "pro-plugins"
        pro_plugins.mkdir()
        cache = {}

        def _render(**variables):
            key = tuple(sorted(variables.items()))
            if key not in cache:
                config = Configurator(str(SETTINGS), str(CORE), str(plugins), str(pro_plugins), dict(variables), logging.getLogger("whitelist")).get_config(
                    None
                )
                output = sandbox / f"out{len(cache)}"
                output.mkdir()
                T.Templator(str(CONFS), str(CORE), str(plugins), str(pro_plugins), str(output), "/etc/nginx", config, config.copy(), config.copy()).render()
                cache[key] = {str(path.relative_to(output)): path.read_text() for path in sorted(output.rglob("*")) if path.is_file()}
            return cache[key]

        try:
            yield _render
        finally:
            T.sep = original_sep


def service_rules(tree: dict) -> str:
    return next(text for name, text in tree.items() if name.endswith("server-http/modsecurity-rules.conf.modsec"))


def global_rules(tree: dict) -> str:
    return tree["http/modsecurity-rules-global-crs.conf.modsec"]


def directives(text: str) -> list:
    return [line for line in text.splitlines() if line and not line.startswith("#")]


def assert_kill_switch(text: str) -> None:
    lines = directives(text)
    assert lines.count(RULE) == 1
    assert lines.count(MARKER) == 1
    switch, marker = lines.index(RULE), lines.index(MARKER)
    crs = next(i for i, line in enumerate(lines) if line.startswith("include") and "coreruleset-v" in line)
    # the marker closes the whole rule set: nothing that evaluates a rule may come after it
    assert switch < crs < marker
    assert not [line for line in lines[marker:][1:] if re.match(r"(SecRule|SecAction)\b|include\b", line)]
    # a bare allow is what #4248 removed: it never reaches the rest of phase 1 in DetectionOnly and loses to the ctl in On
    assert not re.search(r"id:9800000[^\"]*\ballow\b", text)
    assert "id:9800001" not in text


@pytest.mark.parametrize("security_mode, engine", [("block", "SecRuleEngine On"), ("detect", "SecRuleEngine DetectionOnly")])
class TestPerService:
    def test_rule_and_marker(self, render, security_mode, engine):
        text = service_rules(render(MULTISITE="no", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_WHITELIST="yes", SECURITY_MODE=security_mode))
        assert engine in text
        assert_kill_switch(text)


@pytest.mark.parametrize("security_mode, engine", [("block", "SecRuleEngine On"), ("detect", "SecRuleEngine DetectionOnly")])
class TestGlobalCrs:
    def test_rule_and_marker(self, render, security_mode, engine):
        text = global_rules(
            render(
                MULTISITE="yes",
                SERVER_NAME="www.example.com",
                USE_MODSECURITY="yes",
                USE_MODSECURITY_GLOBAL_CRS="yes",
                USE_WHITELIST="yes",
                SECURITY_MODE=security_mode,
            )
        )
        assert engine in text
        assert_kill_switch(text)


class TestDisabled:
    def test_no_whitelist_no_per_service_rule_and_no_marker(self, render):
        text = service_rules(render(MULTISITE="no", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_WHITELIST="no"))
        assert "id:9800000" not in text
        assert "BW_WHITELIST_END" not in text

    def test_no_crs_no_per_service_rule_and_no_marker(self, render):
        text = service_rules(render(MULTISITE="no", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_MODSECURITY_CRS="no", USE_WHITELIST="yes"))
        assert "id:9800000" not in text
        assert "BW_WHITELIST_END" not in text
