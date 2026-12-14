"""Sidebar and breadcrumb follow the reviewed design (wave 29, lane DB-01).

* S1 (decision D2): Global Settings is its own top-level entry between Instances and Services; Plugins is
  a single link with no child.
* S4: the breadcrumb root is the name of the sidebar group the page belongs to. Two renderers draw a
  breadcrumb: the `page_head` macro (a literal root per page) and the shell's `breadcrumb.html` (derived
  from the first path segment). Both are pinned against the groups `menu.html` declares, so the sidebar
  stays the single source of truth.
* S2 (count badges) is deliberately not built: neither the instance nor the service count is in the
  per-request context (`main.py` reads `metadata`, which carries no counts), so a badge would cost an API
  read on every page render. `test_no_count_badge_without_a_count_in_context` pins that nothing invents one.
"""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from jinja2 import ChainableUndefined, ChoiceLoader, DictLoader, Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "templates"
MENU = (TEMPLATES / "menu.html").read_text(encoding="utf-8")

ROUTES = {
    "home": "/home",
    "instances": "/instances",
    "services": "/services",
    "global_settings": "/global-settings",
    "plugins": "/plugins",
}


def _url_for(endpoint, **kwargs):
    return ROUTES.get(endpoint) or "/" + "/".join([endpoint, *(str(v) for v in kwargs.values())])


def _render_menu(path, plugins=None, **context):
    env = Environment(
        loader=ChoiceLoader([DictLoader({"base.html": "{% block head %}{% endblock %}{% block page %}{% endblock %}"}), FileSystemLoader(TEMPLATES)]),
        autoescape=True,
        undefined=ChainableUndefined,
    )
    env.globals.update(url_for=_url_for, endpoint_exists=lambda endpoint: False, request=SimpleNamespace(path=path))
    return env.get_template("menu.html").render(
        theme="light",
        bw_version="1.7.0",
        current_endpoint=path.rstrip("/").split("/")[-1],
        plugins=plugins or {},
        extra_pages=[],
        is_pro_version=False,
        pro_diamond_url="/d.svg",
        **context,
    )


def _menu_groups():
    """`{header: [endpoint, ...]}` read off `menu.html` the way `test_i18n_migration` reads it."""
    groups, header = {}, None
    for line in MENU.split("] %}")[0].splitlines():
        found = re.search(r'\{"header": "([a-z]+)"', line)
        if found:
            header = found.group(1)
            groups[header] = []
        item = re.match(r'^\s+"([a-z-]+)": \{', line)
        if item and header and item.group(1) != "insights":
            groups[header].append(item.group(1))
    return groups


def _group_of(endpoint):
    return next((header for header, items in _menu_groups().items() if endpoint in items), None)


def _entries(html):
    """Top-level `.menu-item` entries as `(label, href, active)` in document order."""
    return [
        (re.sub(r"<[^>]+>", "", m.group(3)).strip(), m.group(2), "active" in m.group(1).split())
        for m in re.finditer(r'<li class="menu-item([^"]*)">\s*<a href="([^"]*)"[^>]*>(.*?)</a>', html, re.DOTALL)
    ]


# ---------------------------------------------------------------------------- S1
def test_global_settings_is_a_top_level_entry_between_instances_and_services():
    overview = _menu_groups()["overview"]

    assert overview.index("instances") + 1 == overview.index("global-settings") == overview.index("services") - 1

    labels = [label for label, _, _ in _entries(_render_menu("/home"))]
    assert labels[labels.index("Instances") + 1 : labels.index("Services")] == ["Global Settings"]


@pytest.mark.parametrize("path", ["/global-settings", "/global-settings/plugins/general"])
def test_global_settings_is_active_on_its_pages_and_nothing_else_is(path):
    active = [(label, href) for label, href, is_active in _entries(_render_menu(path)) if is_active]

    assert active == [("Global Settings", "/global-settings")]
    html = _render_menu(path)
    assert html.count('aria-current="page"') == 1


def test_plugins_is_a_single_link_with_no_global_settings_child():
    html = _render_menu("/plugins")

    assert 'data-menu-parent="plugins"' not in html
    assert 'id="menu-sub-plugins"' not in html
    entries = {label: (href, active) for label, href, active in _entries(html)}
    assert entries["Plugins"] == ("/plugins", True)
    assert entries["Global Settings"][1] is False


def test_the_plugins_entry_is_not_active_on_a_plugin_page():
    """`/plugins/<id>` belongs to the Plugin insights list (or to no entry), not to the overview."""
    entries = {label: active for label, _, active in _entries(_render_menu("/plugins/antibot"))}

    assert entries["Plugins"] is False


# ---------------------------------------------------------------------------- S2
def test_no_count_badge_without_a_count_in_context():
    """S2 is not built: no `badge-mini` may be drawn on Instances or Services (only the Plugin
    insights parent carries one, and only when a plugin page exists)."""
    html = _render_menu("/home")

    assert "badge-mini" not in html
    assert "999+" not in html


# ---------------------------------------------------------------------------- S4
def _shell_crumbs(path, **kwargs):
    html = _render_breadcrumb(path, **kwargs)
    return [
        (re.sub(r"<[^>]+>", "", item).strip(), (re.search(r'href="([^"]*)"', item) or [None, None])[1])
        for item in re.findall(r'<li class="breadcrumb-item.*?</li>', html, re.DOTALL)
    ]


def _render_breadcrumb(path, current_endpoint=None, known=()):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals.update(url_for=lambda endpoint, **kw: "/" + endpoint, endpoint_exists=lambda endpoint: endpoint in known)
    return env.get_template("breadcrumb.html").render(
        request=SimpleNamespace(path=path),
        current_endpoint=current_endpoint or path.rstrip("/").split("/")[-1],
        breadcrumbs_url=path,
        extra_pages=[],
    )


@pytest.mark.parametrize(
    "path,root",
    [
        ("/crowdsec", "Overview"),
        ("/services/www.example.com", "Overview"),
        ("/global-settings", "Overview"),
        ("/configs/new", "Configure"),
        ("/plugins", "Configure"),
        ("/cache/www.example.com/antibot/job", "Operate"),
        ("/profile", "System"),
    ],
)
def test_the_shell_breadcrumb_roots_at_the_sidebar_group(path, root):
    crumbs = _shell_crumbs(path, known=("configs", "cache", "services", "plugins", "profile", "crowdsec", "global-settings"))

    assert crumbs[0] == (root, None)
    assert len(crumbs) >= 2


def test_a_page_outside_the_sidebar_gets_no_root_rather_than_a_wrong_one():
    crumbs = _shell_crumbs("/some-extra-page")

    assert [text for text, _ in crumbs] == ["some-extra-page"]


def test_the_shell_group_map_matches_the_sidebar():
    """Every sidebar endpoint resolves in `breadcrumb.html` to the group `menu.html` files it under."""
    for header, endpoints in _menu_groups().items():
        for endpoint in endpoints:
            crumbs = _shell_crumbs("/" + endpoint)
            assert crumbs[0] == (header.title(), None), f"/{endpoint} should root at {header}, got {crumbs[0]}"


def test_every_page_head_root_is_the_group_of_its_page():
    """The `page_head` macro takes a literal root per page. Whenever the page's own crumb names a sidebar
    entry, the root must be that entry's group (a plugin page is the one deliberate exception, below)."""
    checked = 0
    pattern = re.compile(
        r'breadcrumb=\[?\(?\[?\("([A-Za-z ]+)", "navigation\.([a-z_]+)", (?:none|[^)]*)\),\s*\("[^"]*", "(?:navigation|breadcrumb)\.([a-z_]+)"'
    )
    for template in sorted(TEMPLATES.glob("*.html")):
        for root, root_key, page_key in pattern.findall(template.read_text(encoding="utf-8")):
            endpoint = page_key.replace("_", "-")
            group = _group_of(endpoint)
            if group is None or root_key in ("plugins",):
                continue
            checked += 1
            assert root_key == group, f"{template.name}: root {root!r} but the sidebar files {endpoint} under {group}"
    assert checked >= 20


def test_global_settings_pages_root_at_overview():
    for name in ("global_settings.html", "plugin_settings_page.html"):
        source = (TEMPLATES / name).read_text(encoding="utf-8")
        assert '("Plugins", "navigation.plugins", url_for(\'plugins.plugins_page\'))' not in source, name
        assert '("Overview", "navigation.overview", none)' in source, name


def test_a_service_settings_page_roots_at_overview():
    for name in ("plugin_settings_page.html", "template_settings_page.html"):
        source = (TEMPLATES / name).read_text(encoding="utf-8")
        assert "navigation.overview" in source, name


def test_a_plugin_page_roots_at_the_group_its_sidebar_entry_sits_in():
    """Reached from two places: an insight (Overview › Plugin insights) or the Plugins overview (Configure).
    The root follows the entry the sidebar highlights, so the same page never carries a wrong group."""
    source = (TEMPLATES / "plugin_page.html").read_text(encoding="utf-8")

    assert "plugin_in_insights" in source
    assert '"navigation.overview"' in source and '"navigation.configure"' in source
