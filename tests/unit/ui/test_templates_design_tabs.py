"""Templates list and template editor tab layout (design of 2026-11-17).

The list page splits installed templates and the catalogue into Installed / Available tabs and
filters cards by a type the template derives itself; the editor splits Compose into five tabs
whose panes all stay inside the one form. These tests pin the markup contracts the page scripts
(templates.js, template_edit.js) rely on.
"""

import re
from pathlib import Path

from conftest import english
from test_templates_gallery import _base_context, _render_dashboard_page, _two_template_context

TEMPLATES = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "templates"


def _catalog_context(**overrides):
    item = {
        "id": "cat-a",
        "name": "Catalogue A",
        "description": "",
        "state": "available",
        "compatible": True,
        "homepage": "",
        "diff": None,
        "managed_by": None,
        "confirm": "x",
        "bw_version": "1.7.0",
    }
    return _two_template_context(
        catalog_enabled=True,
        catalog_available=True,
        catalog_items=[item],
        catalog_stale=False,
        catalog_tag="v1",
        template_users={},
        user_admin=True,
        **overrides,
    )


def test_list_tabs_point_at_rendered_panes_and_count_their_cards():
    html = _render_dashboard_page("templates.html", **_catalog_context())
    controls = re.findall(r'data-tpl-tab="([a-z]+)"', html)
    assert controls == ["installed", "available"]
    for pane in ("tpl-pane-installed", "tpl-pane-available"):
        assert f'aria-controls="{pane}"' in html
        assert f'id="{pane}"' in html
    assert re.search(r'data-tpl-count="installed">2<', html)
    assert re.search(r'data-tpl-count="available">1<', html)
    # Installed opens first; the catalogue pane starts hidden.
    available = html.split('id="tpl-pane-available"', 1)[1].split(">", 1)[0]
    assert "hidden" in available
    # The catalogue keeps its layer warning: installing changes a templated service's result.
    assert english("templates.catalog.layer_warning") in html


def test_list_without_catalogue_has_no_available_tab():
    html = _render_dashboard_page("templates.html", **_two_template_context(catalog_enabled=False))
    assert 'data-tpl-tab="available"' not in html
    assert 'id="tpl-pane-available"' not in html
    assert 'value="community"' not in html


def test_every_card_carries_a_type_the_filter_offers():
    context = _base_context(
        templates={
            "low": {"id": "low", "name": "Low", "plugin_id": None, "method": "manual"},
            "mine": {"id": "mine", "name": "Mine", "plugin_id": None, "method": "ui"},
            "wp": {"id": "wp", "name": "WP", "plugin_id": "wordpress", "method": "ui"},
        },
        template_usage={},
        template_badges={},
    )
    html = _render_dashboard_page("templates.html", **context)
    types = dict(re.findall(r'data-template-id="([a-z]+)"\s+data-template-title="[^"]*"\s+data-template-view-url="[^"]*"\s+data-tpl-type="([a-z]+)"', html))
    assert types == {"low": "core", "mine": "custom", "wp": "plugin"}
    offered = set(re.findall(r'<option value="([a-z]+)">', html.split('id="templates-type-filter"', 1)[1].split("</select>", 1)[0]))
    assert set(types.values()) <= offered


def test_editor_tabs_each_control_a_pane_inside_the_page():
    source = (TEMPLATES / "template_edit.html").read_text(encoding="utf-8")
    keys = re.findall(r'\("([a-z]+)", "bx-[a-z-]+", _\("template\.editor\.', source)
    # ID and Name moved out of a General tab into the header block above the tabs (wave 29, TE-1).
    assert keys == ["settings", "configs", "steps", "review"]
    for key in keys:
        assert f'id="tpe-pane-{key}"' in source, key
        assert f'data-tpe-pane="{key}"' in source, key
    # Settings, configs and steps keep the containers template_edit.js fills.
    for container in ('id="settings-list"', 'id="configs-list"', 'id="steps-list"', 'id="summary-settings-count"'):
        assert container in source, container
    # Every Review "Edit" button reaches a real tab.
    assert set(re.findall(r'data-tpe-goto="([a-z]+)"', source)) <= set(keys)


def test_editor_mode_switch_says_compose_and_raw():
    source = (TEMPLATES / "template_edit.html").read_text(encoding="utf-8")
    switch = source.split('class="tpe-switch"', 1)[1].split("</div>", 1)[0]
    assert '_("mode.compose")' in switch and '_("mode.raw")' in switch
    assert "mode.easy" not in source
    assert 'data-bs-target="#navs-modes-easy"' in switch and 'data-bs-target="#navs-modes-raw"' in switch
    # The dashboard shell's own pills would print a second, differently worded switch.
    assert "{% block page_head %}{% endblock %}" in source
    # The page head's Save submits the form it sits outside of.
    assert re.search(r'id="save-template-btn"\s+form="template-form"', source)
