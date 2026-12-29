"""The template selector of the service page, rendered from the real templates (BW-2924).

``service_settings.html`` extends the dashboard, so the selector card, the hidden fields and the confirmation modal are cut out of
the real file and rendered alone; the Easy notice, the Advanced pane and the Raw pane are rendered whole.
"""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from app.html_pattern import v_safe_pattern
from app.utils import is_editable_method
from test_raw_defaults_submit_dom import Fields
from test_raw_mode_skips_unchanged_defaults import _render, _setting

ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = ROOT / "src/ui/app/templates"
ENV = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
ENV.filters["v_safe_pattern"] = v_safe_pattern

TEMPLATES_KNOWN = {"low": {"dom_id": "low"}, "medium": {"dom_id": "medium"}, "high": {"dom_id": "high"}, "ui": {"dom_id": "ui"}}


def _between(path, start, end):
    source = (TEMPLATES / path).read_text()
    return source[source.index(start) : source.index(end)]  # noqa: E203


class Tags(HTMLParser):
    """Every start tag of a fragment, with its attributes and the text up to the next tag."""

    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append({"tag": tag, **dict(attrs)})

    def by_id(self, element_id):
        return next(tag for tag in self.tags if tag.get("id") == element_id)

    def options(self):
        return [(tag.get("value"), "selected" in tag) for tag in self.tags if tag["tag"] == "option"]


def _page_fragment(**context):
    """The hidden fields and the selector card of ``service_settings.html``."""
    source = _between("service_settings.html", "{% set service_method", '<div class="tab-content')
    defaults = {
        "current_endpoint": "app.example.com",
        "clone": False,
        "config": {},
        "mode": "easy",
        "current_template": "",
        "stored_template": "",
        "template_values": {},
        "templates": TEMPLATES_KNOWN,
        "is_readonly": False,
        "is_editable_method": is_editable_method,
        "url_for": lambda *args, **kwargs: "/services",
    }
    return Tags(ENV.from_string(source).render(defaults | context))


def _modal_fragment():
    return Tags(
        ENV.from_string(_between("service_settings.html", '<div class="modal fade"\n         id="modal-template-change"', '<div id="feedback-toast"')).render()
    )


# --------------------------------------------------------------------------------------
# the selector and its fields
# --------------------------------------------------------------------------------------
def test_the_selector_lists_no_template_then_every_template_of_the_easy_cards_in_order():
    page = _page_fragment(current_template="medium", stored_template="medium", config={"USE_TEMPLATE": {"value": "medium", "method": "ui"}})
    assert page.options() == [("", False), ("low", False), ("medium", True), ("high", False)]


def test_a_template_the_page_does_not_know_is_still_shown_as_selected():
    page = _page_fragment(current_template="legacy", stored_template="legacy", config={"USE_TEMPLATE": {"value": "legacy", "method": "ui"}})
    assert page.options()[-1] == ("legacy", True)


def test_no_template_is_the_selected_option_of_a_templateless_service():
    assert _page_fragment().options()[0] == ("", True)


def test_the_selector_is_labelled_described_and_keyboard_operable():
    page = _page_fragment()
    select = page.by_id("template-selector")
    assert select["tag"] == "select" and select["aria-describedby"] == "template-selector-help"
    assert "disabled" not in select
    assert page.by_id("template-selector-help").get("data-i18n") == "form.help.service_template"
    labels = [tag for tag in page.tags if tag["tag"] == "label" and tag.get("for") == "template-selector"]
    assert len(labels) == 1 and labels[0]["data-i18n"] == "form.label.service_template"


@pytest.mark.parametrize("method", ["autoconf", "scheduler", "default"])
def test_the_selector_is_disabled_with_the_reason_when_the_template_is_managed_elsewhere(method):
    """Same rule as the Easy cards: a template that is not stored by the UI or the API (a label, the global setting) is locked."""
    config = {"USE_TEMPLATE": {"value": "low", "method": method}}
    page = _page_fragment(current_template="low", stored_template="low", config=config)
    assert "disabled" in page.by_id("template-selector")
    reason = next(tag for tag in page.tags if tag.get("data-i18n") == "tooltip.template_selector_locked")
    assert json.loads(reason["data-i18n-options"]) == {"method": method}
    assert f"managed by {method}" in reason["data-bs-original-title"]


@pytest.mark.parametrize("method", ["ui", "api", "wizard"])
def test_the_selector_stays_enabled_for_an_editable_method(method):
    config = {"USE_TEMPLATE": {"value": "low", "method": method}}
    assert "disabled" not in _page_fragment(current_template="low", stored_template="low", config=config).by_id("template-selector")


def test_a_templateless_service_is_not_locked_whatever_its_method():
    config = {"USE_TEMPLATE": {"value": "", "method": "autoconf"}}
    assert "disabled" not in _page_fragment(config=config).by_id("template-selector")


def test_the_selector_is_disabled_in_readonly_mode():
    assert "disabled" in _page_fragment(is_readonly=True).by_id("template-selector")


def test_the_page_carries_the_stored_and_the_selected_template_apart():
    """``used-template`` is what the service has, ``selected-template`` what the page shows (they differ once the URL asks for another)."""
    page = _page_fragment(current_template="medium", stored_template="low", config={"USE_TEMPLATE": {"value": "low", "method": "ui"}})
    assert page.by_id("used-template")["value"] == "low"
    assert page.by_id("selected-template")["value"] == "medium"


def test_the_values_of_the_selected_template_travel_with_the_page():
    page = _page_fragment(current_template="low", template_values={"SECURITY_MODE": "detect"})
    assert json.loads(page.by_id("template-values")["value"]) == {"SECURITY_MODE": "detect"}
    assert json.loads(_page_fragment().by_id("template-values")["value"]) == {}


# --------------------------------------------------------------------------------------
# the confirmation modal
# --------------------------------------------------------------------------------------
def test_the_confirmation_modal_is_a_labelled_dialog_with_cancel_and_confirm():
    modal = _modal_fragment()
    root = modal.by_id("modal-template-change")
    assert root["role"] == "dialog" and root["aria-labelledby"] == "template-change-title" and root["aria-describedby"] == "template-change-description"
    assert root["data-bs-backdrop"] == "static" and root["aria-hidden"] == "true"
    assert modal.by_id("template-change-title")["data-i18n"] == "modal.title.template_change"
    cancel = [tag for tag in modal.tags if tag["tag"] == "button" and tag.get("data-bs-dismiss") == "modal" and tag.get("data-i18n") == "button.cancel"]
    assert len(cancel) == 1 and "btn-outline-secondary" in cancel[0]["class"]
    assert "btn-primary" in modal.by_id("confirm-template-change")["class"]
    assert "d-none" in modal.by_id("template-change-discard")["class"], "the discard warning is hidden until a reload would lose typed values"


def test_the_page_has_no_inline_script_or_handler():
    source = (TEMPLATES / "service_settings.html").read_text()
    assert not re.search(r"<script(?![^>]*\bsrc=)", source), "only external, nonce-d scripts"
    assert not re.search(r"\son(click|change|input|submit)=", source)


# --------------------------------------------------------------------------------------
# the Easy notice
# --------------------------------------------------------------------------------------
def _easy_notice(**context):
    source = _between("models/plugins_settings_easy.html", "{% set no_template_selected", '<div class="card p-1 mb-4 sticky-card">')
    return Tags(ENV.from_string(source).render({"templates": TEMPLATES_KNOWN} | context))


@pytest.mark.parametrize("current", ["", "ui", "unknown"])
def test_easy_shows_the_notice_when_no_template_is_selected(current):
    notice = _easy_notice(current_template=current).by_id("easy-template-required")
    assert "d-none" not in notice["class"] and notice["role"] == "status"


def test_easy_hides_the_notice_when_a_template_is_selected():
    assert "d-none" in _easy_notice(current_template="low").by_id("easy-template-required")["class"]


# --------------------------------------------------------------------------------------
# Advanced and Raw
# --------------------------------------------------------------------------------------
def _setting_data(setting_id, default=""):
    return {"id": setting_id, "label": setting_id, "default": default, "type": "text", "regex": ".*", "context": "multisite", "help": "h", "name": setting_id}


def _advanced(config, endpoint="new"):
    settings = {
        "SECURITY_MODE": _setting_data("security-mode", "block"),
        "USE_GZIP": _setting_data("use-gzip", "yes"),
        "USE_TEMPLATE": _setting_data("use-template", ""),
    }
    plugin = {"id": "general", "name": "General", "description": "d", "type": "core", "page": False, "settings": settings, "order": 1}
    return ENV.get_template("models/plugins_settings.html").render(
        config=config,
        plugins={"general": plugin},
        get_filtered_settings=lambda plugin_settings, *_: plugin_settings,
        get_multiples=lambda *_: {},
        is_editable_method=lambda method, allow_default=False: True,
        blacklisted_settings=[],
        current_endpoint=endpoint,
        csrf_token=lambda: "token",
        clone=False,
        type="all",
        is_readonly=False,
        user_readonly=False,
        plugin_types={"core": {"icon": "i", "text-class": "", "title-class": ""}},
        pro_diamond_url="/pro.svg",
        is_plugin_active=lambda *args, **kwargs: True,
        is_draft="no",
        service_method="ui",
        is_pro_version=False,
        request=type("Request", (), {"is_secure": True})(),
        url_for=lambda *args, **kwargs: "/x",
        templates={},
        mode="advanced",
        draft_config=None,
    )


OVERLAID = {
    "SECURITY_MODE": {"value": "detect", "method": "default", "global": False, "template": "low"},
    "USE_GZIP": {"value": "yes", "method": "default", "global": False},
}


def _inputs(html):
    return {tag["name"]: tag for tag in Tags(html).tags if tag["tag"] in ("input", "select") and tag.get("name")}


def test_advanced_shows_the_template_value_with_a_marker_and_the_default_without():
    html = _advanced(OVERLAID)
    inputs = _inputs(html)
    assert inputs["SECURITY_MODE"]["value"] == "detect" and inputs["USE_GZIP"]["value"] == "yes"
    assert html.count("template-origin-badge") == 1
    assert 'aria-label="From template: low"' in html and 'role="img"' in html


def test_advanced_shows_no_marker_without_a_template():
    config = {"SECURITY_MODE": {"value": "block", "method": "default"}, "USE_GZIP": {"value": "yes", "method": "default"}}
    assert "template-origin-badge" not in _advanced(config)


@pytest.mark.parametrize("endpoint,present", [("new", False), ("app.example.com", False), ("global-config", True), ("global-settings", True)])
def test_advanced_shows_the_template_field_only_on_the_global_pages(endpoint, present):
    """On a service the selector is the only control of the template, so the page has no second field for it."""
    assert ("USE_TEMPLATE" in _inputs(_advanced(OVERLAID, endpoint))) is present


@pytest.mark.parametrize("endpoint,present", [("new", False), ("app.example.com", False), ("global-config", True)])
def test_raw_shows_the_template_line_only_on_the_global_pages(endpoint, present):
    settings = {"SERVER_NAME": _setting(""), "USE_TEMPLATE": _setting("")}
    config = {"SERVER_NAME": {"value": "", "method": "default"}, "USE_TEMPLATE": {"value": "low", "method": "ui"}}
    assert ("USE_TEMPLATE=" in Fields(_render(config, settings, endpoint=endpoint)).values["raw-config"]) is present


def test_raw_shows_the_value_of_the_template_for_a_setting_it_sets():
    settings = {"SERVER_NAME": _setting(""), "SECURITY_MODE": _setting("block")}
    config = {"SERVER_NAME": {"value": "", "method": "default"}, "SECURITY_MODE": {"value": "detect", "method": "default", "template": "low"}}
    assert "SECURITY_MODE=detect" in Fields(_render(config, settings, endpoint="new")).values["raw-config"]
