"""Server-rendered fallbacks must equal the English translation, and the home map must not call an undefined control."""

import ast
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from jinja2 import Environment

UI = Path(__file__).resolve().parents[2] / "src" / "ui" / "app"
LOCALES = sorted((UI / "static" / "locales").glob("*.json"))
EN = json.loads((UI / "static" / "locales" / "en.json").read_text(encoding="utf-8"))
TEMPLATES = UI / "templates"


def read(rel: str) -> str:
    return (TEMPLATES / rel).read_text(encoding="utf-8")


class LabelFallbacks(unittest.TestCase):
    def test_home_js_has_no_undefined_info_control(self):
        js = (UI / "static" / "js" / "pages" / "home.js").read_text(encoding="utf-8")
        assert not re.search(r"\binfo\.update\(", js)

    def test_templates_delete_modal_has_own_wording(self):
        html = read("templates.html")
        js = (UI / "static" / "js" / "pages" / "templates.js").read_text(encoding="utf-8")
        assert "modal.body.delete_confirmation_alert" not in html
        assert "modal.body.delete_confirmation_alert" not in js
        for key in ("confirm_templates_deletion_alert", "confirm_templates_deletion_alert_plural"):
            assert "template" in EN["modal"]["body"][key]
            assert key in js

    def test_templates_delete_keys_in_every_locale(self):
        for locale in LOCALES:
            with self.subTest(locale=locale.stem):
                body = json.loads(locale.read_text(encoding="utf-8"))["modal"]["body"]
                assert body["confirm_templates_deletion_alert"] and body["confirm_templates_deletion_alert_plural"]

    def test_jobs_interval_fallback_matches_en(self):
        html = read("jobs.html")
        tpl = Environment().from_string(re.search(r"<span data-i18n=\"interval\.[^>]*>.*?</span>", html).group(0))
        for every, label in EN["interval"].items():
            out = tpl.render(job_data={"every": every})
            assert f">{label}<" in out, (every, out)

    def test_plugin_type_fallback_matches_en(self):
        html = read("plugins.html")
        tpl = Environment().from_string(re.search(r"<span data-i18n=\"plugin\.type\.[^>]*>.*?</span>", html).group(0))
        for ptype, label in EN["plugin"]["type"].items():
            if ptype == "all":
                continue
            out = tpl.render(plugin_data={"type": ptype})
            assert f">{label}<" in out, (ptype, out)

    def test_status_and_pro_fallbacks_match_en(self):
        easy = " ".join(read("models/plugins_settings_easy.html").split())
        assert ' This service currently uses the "{{ selected_template }}" template which is managed via "{{ template_method }}". ' in easy
        pro = " ".join(read("pro.html").split())
        assert "{{ online_services }} Online Service(s) / {{ pro_services }} PRO Service(s)" in pro
        assert "{{ draft_services }} Draft service(s)" in pro

    def test_breadcrumb_fallback_uses_english_labels(self):
        html = read("breadcrumb.html")
        names = {m.group(1) for m in re.finditer(r'"(\w+)": "([^"]+)"', html)}
        assert {"crowdsec", "global_config", "more"} <= names
        for key, label in re.findall(r'"(\w+)": "([^"]+)"', html):
            assert EN["breadcrumb"][key].strip() == label

    def test_plugin_breadcrumbs_use_display_names_and_keep_urls(self):
        tpl = Environment().from_string(read("breadcrumb.html"))
        html = tpl.render(
            request=SimpleNamespace(path="/example_plugin/activity"),
            current_endpoint="activity",
            extra_pages=["example_plugin"],
            plugins={"example_plugin": {"name": "Example Plugin"}},
            breadcrumbs_url="/example_plugin/activity",
            url_for=lambda name: "/example_plugin" if name == "example-plugin" else "#",
            plugin_breadcrumbs={"activity": ("Activity Log", "example.activity")},
        )
        assert re.search(r'href="/example_plugin"\s*>Example Plugin</a>', html)
        assert re.search(r'href="/example_plugin/activity"\s+data-i18n="example.activity">Activity Log</a>', html)

    def test_plugin_directory_uses_manifest_name_for_detail_page(self):
        tpl = Environment().from_string(read("breadcrumb.html"))
        html = tpl.render(
            request=SimpleNamespace(path="/plugins/example_plugin"),
            current_endpoint="example_plugin",
            extra_pages=[],
            plugins={"example_plugin": {"name": "Example Plugin"}},
            breadcrumbs_url="/plugins/example_plugin",
            url_for=lambda name: "/plugins" if name == "plugins" else "#",
        )
        assert re.search(r'href="/plugins/example_plugin"\s*>Example Plugin</a>', html)

    def render_menu(self, extra_page_menu=None):
        from jinja2 import FileSystemLoader

        env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
        context = dict(
            url_for=lambda name, **kwargs: "/" + name,
            csrf_token=lambda: "token",
            current_user=SimpleNamespace(admin=True),
            request=SimpleNamespace(path="/openidc_config"),
            current_endpoint="openidc_config",
            theme="light",
            language="en",
            supported_languages=[{"code": "en", "name": "English", "flag": "en.svg"}],
            is_pro_version=True,
            pro_diamond_url="/diamond.svg",
            extra_pages=["monitoring", "openidc_config"],
            plugins={
                "monitoring": {"name": "Monitoring", "type": "pro", "page": True},
                "openidc": {"name": "OpenID Connect", "type": "pro", "page": False},
            },
        )
        if extra_page_menu is not None:
            context["extra_page_menu"] = extra_page_menu
        return env.get_template("menu.html").render(**context)

    @staticmethod
    def extra_entries(html):
        section = html.split('id="extraPagesCollapse"', 1)[1].split("<!-- Plugins Pages -->", 1)[0]
        return {m.group(1): " ".join(m.group(0).split()) for m in re.finditer(r'<li class="menu-item[^"]*"[^>]*>\s*<a href="/(\w+)".*?</li>', section, re.S)}

    def test_extra_page_menu_entry_uses_declared_label_and_plugin_icon(self):
        entry = {"plugin": "openidc", "label": "OIDC Access Control", "i18n": "openidc_config.title"}
        entries = self.extra_entries(self.render_menu({"openidc_config": entry}))
        assert 'data-i18n="openidc_config.title"' in entries["openidc_config"]
        assert ">OIDC Access Control<" in entries["openidc_config"].replace("> ", ">").replace(" <", "<")
        assert 'src="/diamond.svg"' in entries["openidc_config"]
        assert "bx-extension" not in entries["openidc_config"]
        assert "Openidc Config" not in entries["openidc_config"]
        assert entries["openidc_config"].startswith('<li class="menu-item active"')

    def test_sidebar_ignores_malformed_blueprint_menu_entries(self):
        main = UI.parent / "main.py"
        tree = ast.parse(main.read_text(encoding="utf-8"))
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "extra_page_menu_entries")
        blueprint = SimpleNamespace()
        namespace = {"app": SimpleNamespace(config={"EXTRA_PAGES": ["openidc_config"]}, blueprints={"openidc_config": blueprint})}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(main), "exec"), namespace)
        collect = namespace["extra_page_menu_entries"]
        fallback = self.extra_entries(self.render_menu())["openidc_config"]
        for entry in (
            {"plugin": ["openidc"], "label": "Declared"},
            {"plugin": "", "label": "Declared"},
            {"plugin": "openidc", "label": ["Declared"]},
            {"plugin": "openidc", "label": ""},
            {"plugin": "openidc", "label": "Declared", "i18n": None},
            {"plugin": "openidc", "label": "Declared", "i18n": ["openidc_config.title"]},
        ):
            with self.subTest(entry=entry):
                blueprint.menu_entry = entry
                rendered = self.extra_entries(self.render_menu(collect()))
                assert rendered["openidc_config"] == fallback

        blueprint.menu_entry = {"plugin": "openidc", "label": "Declared"}
        rendered = self.extra_entries(self.render_menu(collect()))["openidc_config"]
        assert "Declared" in rendered and 'src="/diamond.svg"' in rendered

    def test_extra_page_menu_entry_leaves_other_entries_untouched(self):
        entry = {"plugin": "openidc", "label": "OIDC Access Control", "i18n": "openidc_config.title"}
        without = self.extra_entries(self.render_menu())
        with_entry = self.extra_entries(self.render_menu({"openidc_config": entry}))
        assert with_entry["monitoring"] == without["monitoring"]
        # A core without the data (or a plugin that declares none) keeps today's generic entry.
        assert "bx-extension" in without["openidc_config"] and "Openidc Config" in without["openidc_config"]

    def test_breadcrumb_renders_english_text_for_i18n_segments(self):
        tpl = Environment().from_string(read("breadcrumb.html"))
        endpoints = {"home", "bans", "global-settings", "crowdsec", "plugins", "pro"}

        def url_for(name, **kwargs):
            return "/" + name if name in endpoints else "#"

        for path, endpoint, expected in (
            ("/home", "home", "Home"),
            ("/bans", "bans", "Bans"),
            ("/global-settings", "global-settings", "Global Settings"),
            ("/crowdsec", "crowdsec", "CrowdSec"),
            ("/pro", "pro", "Pro"),
        ):
            with self.subTest(path=path):
                out = tpl.render(request=SimpleNamespace(path=path), url_for=url_for, current_endpoint=endpoint, extra_pages=[], breadcrumbs_url="/" + endpoint)
                m = re.search(r'data-i18n="breadcrumb\.(\w+)"[^>]*>([^<]*)</a>', out)
                assert m, out
                assert m.group(2) == expected == EN["breadcrumb"][m.group(1)].strip(), out


if __name__ == "__main__":
    unittest.main()
