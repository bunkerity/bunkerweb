"""components/modal.html `modal_section_head`: a heading inside a modal body with an optional add button."""

from pathlib import Path

from _css import overrides_css
from jinja2 import Environment, FileSystemLoader

TEMPLATES = Path(__file__).parents[3] / "src" / "ui" / "app" / "templates"


def _render(call):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    return env.from_string('{% from "components/modal.html" import modal_section_head %}' + call).render()


def test_heading_with_add_button():
    html = _render('{{ modal_section_head(title_key=none, title="Servers", icon="bx-server", heading_id="srv-h", add_label="Add server", add_id="srv-add") }}')
    assert 'class="bw-modal-section-head"' in html
    assert '<h6 class="bw-modal-section-title" id="srv-h">' in html
    assert '<i class="bx bx-server" aria-hidden="true"></i><span>Servers</span>' in html
    assert 'type="button"' in html and 'id="srv-add"' in html
    assert 'class="btn btn-light bw-modal-section-add"' in html
    assert "<span>Add server</span>" in html


def test_heading_alone_renders_no_button_and_escapes_text():
    html = _render('{{ modal_section_head(title_key=none, title="<b>Kinds</b>") }}')
    assert "<button" not in html
    assert "<i " not in html
    assert "&lt;b&gt;Kinds&lt;/b&gt;" in html


def test_the_classes_it_emits_are_styled():
    css = overrides_css()
    for selector in (".bw-modal-section-head {", ".bw-modal-section-title {", ".bw-modal-section-head .bw-modal-section-add {"):
        assert selector in css
