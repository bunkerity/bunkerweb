import unittest
from importlib import import_module
from os import environ
from pathlib import Path

from jinja2 import Template

REPO_ROOT = Path(__file__).resolve().parents[2]
# MODSEC_CRS_TEMPLATE lets a reviewer point the test at a copy of the template from another revision.
TEMPLATE_PATH = Path(environ.get("MODSEC_CRS_TEMPLATE", REPO_ROOT / "src/common/core/ui/confs/http/ui.modsec-crs"))


def has_variable(all_vars: dict, variable: str, value: str) -> bool:
    """Mirror of Templator.has_variable (src/common/gen/Templator.py)."""
    if all_vars.get(variable) == value:
        return True
    if all_vars.get("MULTISITE", "no") == "yes":
        return any(all_vars.get(f"{name}_{variable}") == value for name in all_vars.get("SERVER_NAME", "").split())
    return False


def render(services: dict) -> str:
    """services maps a service id to (USE_UI, SERVER_NAME)."""
    all_vars = {"MULTISITE": "yes", "SERVER_NAME": " ".join(services)}
    for service_id, (use_ui, names) in services.items():
        all_vars[f"{service_id}_USE_UI"] = use_ui
        all_vars[f"{service_id}_SERVER_NAME"] = names
    return Template(TEMPLATE_PATH.read_text()).render(
        all=all_vars, SERVER_NAME=all_vars["SERVER_NAME"], MULTISITE="yes", has_variable=has_variable, **{"import": import_module}
    )


def host_rules(rendered: str) -> list:
    """Every Host rule as one statement: its line plus the continuation line that carries the rule id and actions."""
    lines = rendered.splitlines()
    return [line + (lines[i + 1] if line.endswith("\\") else "") for i, line in enumerate(lines) if line.startswith("SecRule REQUEST_HEADERS:Host")]


class UiModsecCrsHostsTest(unittest.TestCase):
    def assert_ip_rules_only(self, ip_rules: list):
        """An IP name reaches exactly two Host rules, both IP-only: the IP host marker (9802118) and the IP link of 9802111.

        It never reaches the DNS-name marker (9802117) or the DNS-name link of the other rules.
        """
        self.assertEqual(len(ip_rules), 2, ip_rules)
        markers = [rule for rule in ip_rules if "id:9802118," in rule]
        links = [rule for rule in ip_rules if "id:" not in rule]
        self.assertEqual((len(markers), len(links)), (1, 1), ip_rules)
        self.assertIn("setvar:tx.bw_ui_any_host=1", markers[0])
        for rule in ip_rules:
            self.assertNotIn("app", rule)

    def test_every_server_name_of_a_ui_service_is_listed(self):
        rules = host_rules(render({"app.example.com": ("yes", "app.example.com UI.Example.com"), "other.com": ("no", "other.com")}))

        self.assertTrue(rules)
        for rule in rules:
            self.assertIn("app\\.example\\.com|ui\\.example\\.com", rule)
            self.assertNotIn("other", rule)

    def test_ip_names_go_to_the_ip_rule_only(self):
        rules = host_rules(render({"app.example.com": ("yes", "app.example.com 10.0.0.5")}))

        ip_rules = [rule for rule in rules if "10\\.0\\.0\\.5" in rule]
        self.assert_ip_rules_only(ip_rules)
        for rule in rules:
            if rule not in ip_rules:
                self.assertIn("app\\.example\\.com", rule)
                self.assertNotIn("10", rule)

    def test_non_ui_service_names_are_ignored(self):
        self.assertEqual(host_rules(render({"other.com": ("no", "other.com www.other.com")})), [])

    def test_a_bare_ipv6_name_is_matched_bracketed_in_the_ip_rule(self):
        rules = host_rules(render({"app.example.com": ("yes", "app.example.com 2001:db8::1")}))

        ip_rules = [rule for rule in rules if "2001:db8::1" in rule]
        self.assert_ip_rules_only(ip_rules)
        for rule in ip_rules:
            self.assertIn("\\[2001:db8::1\\]", rule)
        for rule in rules:
            if rule not in ip_rules:
                self.assertNotIn("2001", rule)


if __name__ == "__main__":
    unittest.main()
