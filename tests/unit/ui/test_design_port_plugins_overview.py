"""Plugins overview, design port P-PLUGINS-OVERVIEW (rows PL-1 menu + file, PL-2 UI half).

The design replaces the "Add plugin(s)" button by one **Upload** button that opens a menu: *From a file* (the drop zone
that already exists, request unchanged) and *From a URL*. Installing from a URL needs a server-side fetch with SSRF guards
that does not exist (backend item B2), so the URL entry is shown greyed with its reason and posts nothing. A catalogue
that is reachable also gets the design's *Browse marketplace* button.

PL-2: the card's global state already comes from the shelf (core) or the installed flag (the rest); no text on the page
may promise that disabling a plugin stops its jobs (backend item B7, unverified).
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from conftest import english  # noqa: E402
from test_plugins_marketplace import ALL_PLUGINS, CONFIG, _catalog_item, _render  # noqa: E402

ROOT = Path(__file__).resolve().parents[2].parent
APP = ROOT / "src/ui/app"
SHEET = APP / "static/css/pages/plugins-overview.css"
TEMPLATE = (APP / "templates/plugins.html").read_text(encoding="utf-8")


def _page(**context):
    return _render(plugins=ALL_PLUGINS, config=CONFIG, **context)


def _menu(html):
    start = html.index('id="plugins-upload-menu"')
    return html[start : html.index("</ul>", start)]


def _tag_around(html, needle):
    """The opening tag that holds `needle`."""
    at = html.index(needle)
    return html[html.rindex("<", 0, at) : html.index(">", at) + 1]


def test_the_head_has_one_upload_button_that_opens_a_menu():
    html = _page()
    button = _tag_around(html, 'id="plugins-upload-btn"')
    assert 'data-bs-toggle="dropdown"' in button
    assert 'aria-expanded="false"' in button
    assert 'aria-haspopup="menu"' in button
    assert english("plugins.upload.menu") in html[html.index('id="plugins-upload-btn"') :][:600]
    # the old primary "Add plugin(s)" button is gone: the menu is the one entry point
    assert english("button.add_plugin_plural") not in html[: html.index('id="plugin-toolbar"')]


def test_from_a_file_opens_the_existing_modal_and_the_request_is_unchanged():
    html = _page()
    item = _tag_around(_menu(html), 'id="open-add-plugins"')
    assert 'data-bs-toggle="modal"' in item and 'data-bs-target="#modal-add-plugins"' in item
    assert english("plugins.upload.from_file") in _menu(html)
    modal = html[html.index('id="modal-add-plugins"') :]
    form = _tag_around(modal, 'id="form-add-plugins"')
    assert 'action="/plugins/refresh"' in form and 'method="POST"' in form
    assert 'accept=".zip,.tar.gz,.tar.xz"' in modal
    assert "multiple" in _tag_around(modal, 'id="file-input"')


def test_the_file_upload_script_still_posts_the_same_request():
    script = (APP / "static/js/pages/plugins-grid.js").read_text(encoding="utf-8")
    assert 'formData.append("file", file);' in script
    assert 'formData.append("csrf_token", $("#csrf_token").val());' in script
    assert '.replace(/\\/$/, "") + "/upload"' in script
    assert "fetch(" not in script and "https://" not in script.split("// Drag-and-drop upload", 1)[1]


def test_from_a_url_is_greyed_with_its_reason_and_posts_nothing():
    html = _page()
    menu = _menu(html)
    item = _tag_around(menu, "data-plugins-upload-url")
    assert 'aria-disabled="true"' in item
    # focusable (no `disabled`, no tabindex=-1): a keyboard user reaches it and hears the reason
    assert " disabled" not in item and 'tabindex="-1"' not in item
    assert 'type="button"' in item
    for wired in ("data-bs-toggle", "data-bs-target", "href=", "formaction", "<form", "<input"):
        assert wired not in item, wired
    assert "<form" not in menu and "<input" not in menu
    found = re.search(r'aria-describedby="([^"]+)"', item)
    assert found, item
    reason_id = found.group(1)
    reason = menu[menu.index(f'id="{reason_id}"') :][:400]
    assert english("plugins.upload.url_unavailable") in reason
    assert english("plugins.upload.from_url") in menu


def test_no_url_field_is_rendered_anywhere():
    html = _page()
    assert 'type="url"' not in html
    assert 'name="url"' not in html


def test_a_read_only_page_or_a_non_admin_has_no_upload_menu():
    for context in ({"is_readonly": True}, {"user_admin": False}):
        html = _page(**context)
        assert "plugins-upload-btn" not in html
        assert "modal-add-plugins" not in html


def test_browse_marketplace_is_offered_only_with_a_reachable_catalogue():
    without = _page()
    assert "plugins-browse-marketplace" not in without
    with_catalog = _page(catalog_enabled=True, catalog_available=True, catalog_stale=False, catalog_tag="v1", catalog_items=[_catalog_item("available")])
    link = _tag_around(with_catalog, 'id="plugins-browse-marketplace"')
    assert 'href="#plugin-catalog-grid"' in link
    assert 'id="plugin-catalog-grid"' in with_catalog
    assert english("plugins.upload.browse_marketplace") in with_catalog


def test_no_text_promises_that_disabling_a_plugin_stops_its_jobs():
    """PL-2 / B7: whether a global disable skips the plugin's scheduler jobs is not verified."""
    html = _page()
    text = re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text).lower()
    assert "job" not in text
    assert "stops" not in text


def test_the_overview_rules_live_in_their_own_sheet_with_logical_properties_only():
    assert SHEET.is_file()
    assert "css/pages/plugins-overview.css" in TEMPLATE
    css = SHEET.read_text(encoding="utf-8")
    physical = re.findall(r"(?<![-\w])(?:margin|padding|border)-(?:left|right)\b|(?<![-\w])(?:left|right)\s*:|text-align\s*:\s*(?:left|right)", css)
    assert physical == []
    # a lane-owned sheet: the plugin page rules of plugins.css belong to another lane
    assert "plugins-upload" in css and "is-unavailable" in css


def test_the_sheet_uses_theme_tokens_and_declares_no_motion():
    """Light, dark and the contrast settings come from the tokens (no hard-coded colour); nothing animates, so reduced motion has nothing to switch off."""
    css = SHEET.read_text(encoding="utf-8")
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", css) == []
    assert "var(--bw-fg-2)" in css
    assert "transition" not in css and "animation" not in css
