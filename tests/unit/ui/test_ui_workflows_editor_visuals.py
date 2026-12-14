"""Source-level contracts for the workflow attachment dialog and editor card markup.

These catch markup drift; rendered behavior still requires browser verification.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
OVERVIEW = (ROOT / "templates" / "workflows.html").read_text(encoding="utf-8")
OVERVIEW_JS = (ROOT / "static" / "js" / "pages" / "workflows.js").read_text(encoding="utf-8")
EDITOR_JS = (ROOT / "static" / "js" / "pages" / "workflow_editor.js").read_text(encoding="utf-8")
CATALOG = json.loads((ROOT / "static" / "locales" / "en.json").read_text(encoding="utf-8"))


def _key(path):
    node = CATALOG
    for part in path.split("."):
        node = node[part]
    return node


def test_the_overview_filters_by_attachment_state_and_keeps_the_exact_service_filter():
    assert 'id="workflows-attachment-filter"' in OVERVIEW
    assert 'id="workflows-service-filter"' in OVERVIEW
    assert 'value="attached"' in OVERVIEW and 'value="none"' in OVERVIEW
    assert "data-truncated" in OVERVIEW and "workflows.truncated" in OVERVIEW


def test_service_names_and_detach_live_in_a_dialog_not_in_the_cell():
    row = OVERVIEW[OVERVIEW.index("{% for flow in workflows %}") : OVERVIEW.index("{% else %}", OVERVIEW.index("{% for flow in workflows %}"))]
    assert "workflow-services" in row
    assert "/detach" not in row, "the inline detach form moved into the dialog"
    dialog = OVERVIEW[OVERVIEW.index('id="workflow-services-modal"') :]
    dialog = dialog[: dialog.index("{% endcall %}")]
    assert 'action="{{ workflows_url }}/detach"' in dialog
    for field in ("csrf_token", "workflow_id", "service_id"):
        assert f'name="{field}"' in dialog
    assert "workflow-detach" in OVERVIEW_JS and ".submit()" in OVERVIEW_JS


def test_the_export_keeps_service_names_when_the_cell_shows_a_count():
    assert 'orthogonal: "export"' in OVERVIEW_JS and 'type !== "export"' in OVERVIEW_JS


def test_the_editor_card_has_one_tool_group_and_no_repeated_footer():
    assert "bw-flow-foot" not in EDITOR_JS
    assert "consequenceBadge(rule)" in EDITOR_JS
    # grip, up, down, separator, More and expand all sit in the one group the head renders
    head = EDITOR_JS[EDITOR_JS.index("function ruleNode") :]
    assert head.count('class="bw-flow-tools"') == 1


def test_the_summary_highlight_comes_from_rule_data_not_from_the_english_text():
    body = EDITOR_JS[EDITOR_JS.index("function summaryHtml") : EDITOR_JS.index("function paintSummary")]
    assert "STATE.summaries" not in body, "summaryHtml builds from the rule, never from the server prose"
    assert not re.search(r"\.(split|replace|match|indexOf)\(", body)


def test_every_new_translation_key_the_editor_asks_for_is_in_the_catalog():
    wanted = set(re.findall(r'translate\(\s*"(workflows\.(?:sum|conseq|menu|act_settings|aria\.ruleTools)[A-Za-z_.]*)"', EDITOR_JS))
    wanted |= {"workflows.sum.leaf.ip", "workflows.sum.leaf.country", "workflows.sum.leaf.asn", "workflows.sum.leaf.method"}
    assert len(wanted) >= 15
    for key in sorted(wanted):
        assert isinstance(_key(key), str), key
    for key in (
        "workflows.port.attachment",
        "workflows.port.services_count",
        "workflows.port.services_open",
        "workflows.port.services_title",
        "workflows.port.services_none",
    ):
        assert isinstance(_key(key), str), key


def _render_overview(workflows, readonly=False):
    """Render workflows.html for real, with the dashboard shell stubbed to its two blocks."""
    from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

    env = Environment(
        loader=ChoiceLoader(
            [
                DictLoader({"dashboard.html": "{% block content %}{% endblock %}{% block scripts %}{% endblock %}"}),
                FileSystemLoader(str(ROOT / "templates")),
            ]
        ),
        extensions=["jinja2.ext.do"],
    )
    env.globals.update(
        _=lambda key, **kwargs: key,
        url_for=lambda endpoint, **kwargs: "/workflows" if endpoint.startswith("workflows") else "/static/" + kwargs.get("filename", ""),
        csrf_token=lambda: "token",
        rtl_sheet=lambda name: name,
    )
    return env.get_template("workflows.html").render(
        workflows=workflows, total=len(workflows), truncated=False, services=[], readonly=readonly, script_nonce="n", style_nonce="n"
    )


def _row(html, workflow_id):
    start = html.index(f'data-workflow-id="{workflow_id}"')
    return html[start : html.index("</tr>", start)]


FLOW = {"rules_count": 1, "enabled_rules_count": 1, "creation_date": "2026-11-17", "last_update": "2026-11-17", "description": ""}


def test_an_attached_workflow_cannot_be_confirmed_for_delete_and_says_why():
    html = _render_overview([dict(FLOW, id="a", name="attached", services=["app.example.com"]), dict(FLOW, id="b", name="loose", services=[])])
    attached, loose = _row(html, "a"), _row(html, "b")
    # The reason rides on a wrapper span: a disabled button shows no tooltip.
    wrapper = attached[attached.index('data-bs-original-title="resources.delete_attached_tip"') :]
    assert "workflow-delete" in wrapper[: wrapper.index("</span>")]
    assert re.search(r'class="[^"]*workflow-delete[^"]*"[^>]*\bdisabled\b', attached)
    assert not re.search(r'class="[^"]*workflow-delete[^"]*"[^>]*\bdisabled\b', loose)
    assert "resources.delete_attached_tip" not in loose
    # Unattached: the services chip is the shortcut to the attach dialog the row menu already opens.
    assert re.search(r'class="wfs-chip is-none workflow-attach"', loose)
    assert "workflow-services" in attached and "workflow-services" not in loose


def test_a_read_only_list_offers_no_attach_shortcut():
    html = _render_overview([dict(FLOW, id="b", name="loose", services=[])], readonly=True)
    row = _row(html, "b")
    assert "workflow-attach" not in row.split("dropdown-menu")[0]
    assert '<span class="wfs-chip is-none"' in row


def test_no_workflow_renders_a_page_level_empty_state_with_its_action():
    html = _render_overview([])
    assert "bw-empty is-empty is-lg" in html and 'id="workflows-empty-new"' in html
    assert 'id="workflows-search"' not in html, "nothing to search on an empty page"
    assert 'id="workflows-empty-new"' not in _render_overview([], readonly=True)
    assert 'getElementById("workflows-empty-new")' in OVERVIEW_JS


def test_delete_sits_on_the_list_card_and_stays_in_the_canvas_menu():
    head = EDITOR_JS[EDITOR_JS.index("function ruleNode") : EDITOR_JS.index("var head =", EDITOR_JS.index("function ruleNode"))]
    assert 'data-wf-act="delete" data-wf-rule-id="' in head
    menu = EDITOR_JS[EDITOR_JS.index("function ruleMenu") : EDITOR_JS.index("function opMenu")]
    assert 'STATE.view === "canvas"' in menu[: menu.index('data-wf-act="delete"')]
    assert "actHost ? actHost.dataset.rule : ruleAction.dataset.wfRuleId" in EDITOR_JS


def test_only_a_disabled_rule_carries_a_consequence_badge():
    badge = EDITOR_JS[EDITOR_JS.index("function consequenceBadge") : EDITOR_JS.index("function gateBadge")]
    assert 'if (rule.enabled) return "";' in badge


def test_first_and_last_rule_replace_back_to_top():
    editor = (ROOT / "templates" / "workflow_editor.html").read_text(encoding="utf-8")
    assert 'id="wf-top"' not in editor and "wf-top" not in EDITOR_JS
    assert 'data-wf-scroll="first"' in editor and 'data-wf-scroll="last"' in editor
    assert "[data-wf-scroll]" in EDITOR_JS


def test_condition_groups_expose_their_operator_for_the_logic_colours():
    group = EDITOR_JS[EDITOR_JS.index("function group(") : EDITOR_JS.index("function gate(")]
    assert "data-op=" in group and "esc(node.op)" in group


def test_the_tester_drawer_opens_at_the_top_and_brings_the_result_into_view():
    """Wave 28 D-13: a reopened offcanvas keeps its scroll position, and the result card sits under the whole
    form, so after Run test the answer was below the fold."""
    assert re.search(r'addEventListener\(\s*"shown\.bs\.offcanvas"[\s\S]{0,300}scrollTop\s*=\s*0', EDITOR_JS)
    assert re.search(r'new MutationObserver\([\s\S]{0,300}scrollIntoView\(\{\s*block:\s*"nearest"', EDITOR_JS)
    assert "observe(result, { childList: true })" in EDITOR_JS
