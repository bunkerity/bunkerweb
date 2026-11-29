"""Whitelist ModSecurity bypass rules (9800000 / 9800001) in per-service and global CRS templates.

In libModSecurity v3, non-disruptive ``ctl:ruleEngine=Off`` runs before the disruptive ``allow``
action on the same rule, which causes ``allow`` to be skipped ("SecRuleEngine is not On") and
leaves remaining phase 1 CRS rules executing and logging. Keeping ``allow`` alone on 9800000
stops phase 1 and later phases in ``On`` mode, while 9800001 acts as a ``ctl:ruleEngine=Off``
fallback when ``SecRuleEngine`` is ``DetectionOnly`` (where ``allow`` does not run).
"""

import logging
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
CORE = ROOT / "src" / "common" / "core"
SETTINGS = ROOT / "src" / "common" / "settings.json"

_GEN = str(ROOT / "src" / "common" / "gen")
if _GEN not in sys.path:
    sys.path.append(_GEN)


@pytest.fixture(scope="module")
def render():
    """Render templates via Configurator + Templator and return ``{relative_path: text}``."""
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
        count = 0

        def _render(**variables):
            nonlocal count
            config = Configurator(str(SETTINGS), str(CORE), str(plugins), str(pro_plugins), dict(variables), logging.getLogger("modsec")).get_config(None)
            output = sandbox / f"out{count}"
            count += 1
            output.mkdir()
            T.Templator(str(CONFS), str(CORE), str(plugins), str(pro_plugins), str(output), "/etc/nginx", config, config.copy(), config.copy()).render()
            return {str(path.relative_to(output)).replace("\\", "/"): path.read_text() for path in sorted(output.rglob("*")) if path.is_file()}

        try:
            yield _render
        finally:
            T.sep = original_sep


def service_rules(tree: dict) -> str:
    return next(text for name, text in tree.items() if name.endswith("server-http/modsecurity-rules.conf.modsec"))


def global_rules(tree: dict) -> str:
    return tree["http/modsecurity-rules-global-crs.conf.modsec"]


def rule_line(text: str, rule_id: int) -> str:
    for line in text.splitlines():
        if f"id:{rule_id}" in line:
            return line
    raise AssertionError(f"Rule {rule_id} not found")


class TestPerServiceWhitelistBypassRule:
    def test_allow_rule_does_not_combine_ctl_rule_engine_off(self, render):
        text = service_rules(render(MULTISITE="no", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_WHITELIST="yes"))
        line_allow = rule_line(text, 9800000)
        line_fallback = rule_line(text, 9800001)
        assert line_allow == 'SecRule ENV:is_whitelisted "yes" "id:9800000,phase:1,allow,nolog"'
        assert line_fallback == 'SecRule ENV:is_whitelisted "yes" "id:9800001,phase:1,pass,nolog,ctl:ruleEngine=Off"'
        assert text.index("id:9800000") < text.index("id:9800001") < text.index("coreruleset-v4/rules/*.conf")

    def test_detection_only_keeps_fallback_rule(self, render):
        text = service_rules(render(MULTISITE="no", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", SECURITY_MODE="detect", USE_WHITELIST="yes"))
        assert "SecRuleEngine DetectionOnly" in text
        assert rule_line(text, 9800000) == 'SecRule ENV:is_whitelisted "yes" "id:9800000,phase:1,allow,nolog"'
        assert rule_line(text, 9800001) == 'SecRule ENV:is_whitelisted "yes" "id:9800001,phase:1,pass,nolog,ctl:ruleEngine=Off"'

    def test_omits_whitelist_rules_when_whitelist_disabled(self, render):
        text = service_rules(render(MULTISITE="no", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_WHITELIST="no"))
        assert "id:9800000" not in text
        assert "id:9800001" not in text

    def test_omits_whitelist_rules_when_crs_disabled(self, render):
        text = service_rules(render(MULTISITE="no", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_MODSECURITY_CRS="no", USE_WHITELIST="yes"))
        assert "id:9800000" not in text
        assert "id:9800001" not in text


class TestGlobalCrsWhitelistBypassRule:
    def test_allow_rule_does_not_combine_ctl_rule_engine_off(self, render):
        text = global_rules(render(MULTISITE="yes", SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS="yes"))
        line_allow = rule_line(text, 9800000)
        line_fallback = rule_line(text, 9800001)
        assert line_allow == 'SecRule ENV:is_whitelisted "yes" "id:9800000,phase:1,allow,nolog"'
        assert line_fallback == 'SecRule ENV:is_whitelisted "yes" "id:9800001,phase:1,pass,nolog,ctl:ruleEngine=Off"'
        assert text.index("id:9800000") < text.index("id:9800001") < text.index("coreruleset-v4/rules/*.conf")
