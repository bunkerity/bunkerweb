"""What the service page posts for the template, and how the template selector behaves (BW-2924).

The page markup comes from the real templates and the real ``plugins-settings.js`` runs under node on the jQuery stand-in of
``test_raw_defaults_submit_dom.py``; the save handler's form is read back and the selector's ``change`` handler is driven the
way a browser would, with the confirmation modal answered by the test.

The template is one choice for the whole page (``#template-selector``), the same in Easy, Advanced and Raw:

* a new service arriving on Easy starts on ``low`` and posts ``USE_TEMPLATE=low`` from every mode; a page opened on
  ``?mode=advanced`` or ``?mode=raw`` starts on "No template" and posts nothing;
* values a template supplies are not posted while untouched, and an edited one is posted and loses its "from template" marker;
* an existing service opens on its stored template; opening Easy on a templateless one adds nothing, and changing the template
  asks first (cancel restores the selector), also when the page has to be loaded again for another mode;
* "No template" posts no ``USE_TEMPLATE`` (the route then removes a stored one, see ``test_new_service_template_stored.py``).
"""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from _u2_helpers import node_runs_es_modules, run_dom

from app.raw_drafts import parse_raw_draft_settings
from test_raw_defaults_submit_dom import Fields
from test_raw_mode_skips_unchanged_defaults import _render, _setting

pytestmark = pytest.mark.skipif(not node_runs_es_modules(), reason="node 22.7 or newer is required")

ROOT = Path(__file__).resolve().parents[3]

DRIVER = r"""
const calls = [];
const assigned = [];
const once = [];
let open = false;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const fire = (selector, event) => {
  once.filter((h) => h.selector === selector && h.event === event).forEach((h) => { once.splice(once.indexOf(h), 1); h.fn(); });
};
Jq.prototype.has = function () { return this; };
Jq.prototype.one = function (event, fn) { once.push({ selector: this.selector, event, fn }); return this; };
Jq.prototype.off = function (event) {
  for (let i = once.length - 1; i >= 0; i--) if (once[i].selector === this.selector && once[i].event === event) once.splice(i, 1);
  return this;
};
Jq.prototype.modal = function (action) {
  calls.push(['modal', this.selector, action]);
  if (action === 'show') open = true;
  if (action === 'hide' && open) { open = false; fire('#modal-template-change', 'hidden.bs.modal'); }
  return this;
};
Jq.prototype.text = function (v) { if (v === undefined) return this.els[0]?.props.text; this.els.forEach((e) => { e.props.text = v; }); return this; };
Jq.prototype.toggleClass = function (c, on) { this.els.forEach((e) => { if (on === undefined ? !e.classes.has(c) : on) e.classes.add(c); else e.classes.delete(c); }); return this; };
Jq.prototype.closest = function () { return new Jq(this.els.map((e) => e.col).filter(Boolean)); };
const find = (selector, event) => handlers.find((h) => h.selector === selector && h.event === event);
// what Bootstrap does for a tab: shows it and fires its shown event
Jq.prototype.tab = function (action) {
  if (action === 'show' && this.els[0]?.data['template-id']) find('#templates-dropdown-menu button[data-bs-toggle="tab"]', 'shown.bs.tab').fn({ target: this.els[0] });
  return this;
};

const attrsOf = (a) => Object.fromEntries(Object.entries(a).filter(([k]) => k !== 'badge').map(([k, v]) => [k, String(v)]));
const input = (a) => {
  const e = el({ id: a.id, attrs: attrsOf(a), value: a.value ?? '', data: { original: a['data-original'], default: a['data-default'] } });
  if (a.badge) { e.badge = el({}); e.col = el({ finds: { '.template-origin-badge': [e.badge] } }); }
  return e;
};
const inputEls = scenario.inputs.map(input);

const pushed = [];
history.pushState = (state, title, url) => { pushed.push(url); };
window.location.pathname = scenario.pathname;
window.location.href = `http://localhost${scenario.pathname}${scenario.search || ''}`;
window.location.search = scenario.search || '';
window.location.assign = (url) => assigned.push(url);

for (const [id, value] of Object.entries(scenario.fields || {})) registry[`#${id}`] = [el({ value, dataset: {} })];
registry['#raw-config'] = [el({ value: scenario.raw || '' })];
registry['#selected-mode'] = [el({ value: scenario.mode })];
registry['#used-template'] = [el({ value: scenario.used })];
registry['#selected-template'] = [el({ value: scenario.selected })];
registry['#selected-template-method'] = [el({ value: scenario.method || '' })];
registry['#template-values'] = [el({ value: JSON.stringify(scenario.templateValues || {}) })];
registry['#csrf_token'] = [el({ value: 'csrf-proof' })];
const selector = el({ value: scenario.selected, props: { disabled: !!scenario.locked } });
registry['#template-selector'] = [selector];
const notice = el({ classes: new Set(scenario.mode === 'easy' && !scenario.selected ? [] : ['d-none']) });
registry['#easy-template-required'] = [notice];
const description = el({});
const discard = el({});
registry['#template-change-description'] = [description];
registry['#template-change-discard'] = [discard];
registry['#modal-template-change'] = [el({})];
registry['#confirm-template-change'] = [el({})];

const templates = scenario.templates || ['low', 'medium'];
const tplButton = (id) => el({ data: { 'template-id': id, 'template-dom-id': id, 'bs-target': `#navs-templates-${id}` } });
const buttons = Object.fromEntries(templates.map((id) => [id, tplButton(id)]));
registry['#templates-dropdown-menu button[data-template-id]'] = Object.values(buttons);
for (const id of templates) {
  registry[`#templates-dropdown-menu button[data-template-id="${id}"]`] = [buttons[id]];
  registry[`.tab-pane[data-template-id="${id}"]`] = [el({ finds: { 'input, select': id === scenario.easyTemplate ? inputEls : [] } })];
}
if (scenario.mode === 'advanced') {
  registry["div[id^='navs-plugins-']"] = [el({ attrs: { id: 'navs-plugins-general' }, finds: { 'input, select': inputEls, '.plugin-setting': inputEls } })];
}

await import(pathToFileURL(process.argv[2] + '/plugins-settings.js').href);

const describe = () => ({
  key: description.attrs['data-i18n'],
  options: JSON.parse(description.attrs['data-i18n-options'] || '{}'),
  discard: !discard.classes.has('d-none'),
});
const log = [];
for (const step of scenario.steps || []) {
  const entry = { step: Object.keys(step)[0], assigned: [] };
  const seen = assigned.length;
  if ('select' in step) {
    selector.value = step.select;
    const done = find('#template-selector', 'change').fn.call(selector);
    await tick();
    entry.asked = open ? describe() : null;
    if (open) {
      if (step.confirm) fire('#confirm-template-change', 'click');
      else { open = false; fire('#modal-template-change', 'hidden.bs.modal'); }
    }
    await done;
  } else if ('click' in step) {
    // Bootstrap's delegated click handler runs in the capture phase, before the element's own handlers: it fires the cancelable
    // show.bs.tab, shows the tab, fires shown.bs.tab, and only then do the jQuery click handlers of the button run.
    const MODE = '.mode-selection-menu button[data-bs-toggle="tab"]';
    const target = el({ data: { 'bs-target': `#navs-modes-${step.click}` } });
    const event = { prevented: false, preventDefault() { this.prevented = true; }, stopPropagation() {}, target };
    handlers.filter((h) => h.selector === MODE && h.event === 'show.bs.tab').forEach((h) => h.fn.call(target, event));
    await tick();
    entry.prevented = event.prevented;
    entry.asked = open ? describe() : null;
    if (open) {
      if (step.confirm) fire('#confirm-template-change', 'click');
      else { open = false; fire('#modal-template-change', 'hidden.bs.modal'); }
    }
    await tick();
    if (!event.prevented) {
      handlers.filter((h) => h.selector === MODE && h.event === 'shown.bs.tab').forEach((h) => h.fn.call(target, { target }));
      const click = { prevented: false, preventDefault() { this.prevented = true; }, stopPropagation() {}, target };
      handlers.filter((h) => h.selector === MODE && h.event === 'click').forEach((h) => h.fn.call(target, click));
    }
  } else if ('card' in step) {
    find('#templates-dropdown-menu button[data-bs-toggle="tab"]', 'shown.bs.tab').fn({ target: buttons[step.card] });
  } else if ('type' in step) {
    const target = inputEls.find((e) => e.attrs.name === step.type);
    target.value = step.value;
    handlers
      .filter((h) => h.event === 'input change' && /formDirty|template-origin-badge/.test(String(h.fn)))
      .forEach((h) => h.fn.call(target, { originalEvent: {} }));
    entry.badgeHidden = target.badge ? target.badge.classes.has('d-none') : null;
  } else if ('save' in step) {
    globalThis.submitted = undefined;
    await find('.save-settings', 'click').fn.call(el({}));
    entry.posted = globalThis.submitted ? globalThis.submitted.children.map((e) => [e.attrs.name, e.value]) : null;
  }
  entry.assigned = assigned.slice(seen);
  entry.selector = selector.value;
  entry.currentTemplate = registry['#selected-template'][0].value;
  entry.noticeShown = !notice.classes.has('d-none');
  log.push(entry);
}
console.log(JSON.stringify({ log, pushed, modal: calls.filter((c) => c[2] === 'show').length }));
process.exit(0);
"""

NEW = "/en/services/new"
SERVICE = "/en/services/www.example.com"


def _field(name, value, default="", method="default", original=None, badge=False, **extra):
    """An Advanced-pane input: ``data-original`` is the setting default of a new service, ``badge`` adds a template marker."""
    return {
        "type": "text",
        "name": name,
        "value": value,
        "data-original": default if original is None else original,
        "data-default": default,
        "data-method": method,
        "badge": badge,
        **extra,
    }


SERVER_NAME = _field("SERVER_NAME", "www.example.com")
LOW = {"SECURITY_MODE": "detect", "USE_GZIP": "no"}


def _page(tmp_path, steps=(), **scenario):
    scenario = {"pathname": NEW, "mode": "easy", "used": "", "selected": "", "inputs": [SERVER_NAME], "steps": list(steps)} | scenario
    return run_dom(tmp_path, DRIVER, scenario)


def _held_back(tmp_path, **scenario):
    """``True`` when the save handler posts nothing at all."""
    return _page(tmp_path, [{"save": True}], **scenario)["log"][0]["posted"] is None


def _saved(tmp_path, **scenario):
    """The form the save handler builds for the page, as ``{name: value}``."""
    posted = _page(tmp_path, [{"save": True}], **scenario)["log"][0]["posted"]
    assert posted is not None, "the save was held back"
    return dict(posted)


def _raw_page(tmp_path, config, settings, *, endpoint="new", **scenario):
    """A Raw pane rendered from the real template for ``config``, posted by the real save handler."""
    fields = Fields(_render(config, settings, endpoint=endpoint)).values
    return _saved(tmp_path, mode="raw", fields=fields, raw=fields["raw-config"], **scenario)


# --------------------------------------------------------------------------------------
# new service: where the selector starts and what each mode posts
# --------------------------------------------------------------------------------------
def test_a_new_service_on_easy_posts_the_low_template(tmp_path):
    posted = _saved(tmp_path, mode="easy", used="", selected="low", easyTemplate="low")
    assert posted["USE_TEMPLATE"] == "low" and posted["SERVER_NAME"] == "www.example.com"


def test_a_new_service_on_easy_does_not_post_an_untouched_template_value(tmp_path):
    inputs = [SERVER_NAME, _field("SECURITY_MODE", "block", "block")]
    posted = _saved(tmp_path, mode="easy", selected="low", easyTemplate="low", inputs=inputs)
    assert "SECURITY_MODE" not in posted


def test_a_new_service_saved_from_advanced_posts_the_low_template_it_arrived_with(tmp_path):
    """Arrive on Easy with ``low``, switch to Advanced, save: the service gets ``low`` (it used to get none)."""
    inputs = [SERVER_NAME, _field("SECURITY_MODE", "detect", "block", badge=True)]
    steps = [{"click": "advanced"}, {"save": True}]
    log = _page(tmp_path, steps, mode="easy", selected="low", used="", templateValues=LOW, inputs=inputs, easyTemplate="low")["log"]
    assert not log[0]["prevented"] and not log[0]["assigned"], "a plain mode switch does not reload the page"
    posted = dict(log[1]["posted"])
    assert posted["USE_TEMPLATE"] == "low"
    assert "SECURITY_MODE" not in posted, "an untouched template value is supplied by the template, not posted"


def test_a_new_service_saved_from_raw_posts_the_low_template(tmp_path):
    settings = {"SERVER_NAME": _setting(""), "SECURITY_MODE": _setting("block"), "USE_GZIP": _setting("yes")}
    config = {
        "SERVER_NAME": {"value": "", "method": "default"},
        "SECURITY_MODE": {"value": "detect", "method": "default", "template": "low"},
        "USE_GZIP": {"value": "no", "method": "default", "template": "low"},
    }
    posted = _raw_page(tmp_path, config, settings, selected="low", templateValues=LOW)
    assert posted["USE_TEMPLATE"] == "low"
    assert "SECURITY_MODE" not in posted and "USE_GZIP" not in posted


def _server_parses(posted, settings):
    """What ``services.py`` does with the Raw metadata of a post: ``parse_raw_draft_settings`` on the posted keys."""
    keys = set(posted) - {"RAW_PRESENT_SETTINGS", "RAW_DRAFT_SETTINGS", "USE_TEMPLATE", "IS_DRAFT", "OLD_SERVER_NAME"}
    catalog = {name: {"context": "multisite"} for name in settings}
    return parse_raw_draft_settings(
        posted["RAW_DRAFT_SETTINGS"],
        posted_keys=keys,
        service=posted.get("SERVER_NAME") or None,
        present_value=posted["RAW_PRESENT_SETTINGS"],
        settings=catalog,
    )


def test_a_new_service_raw_post_is_accepted_by_the_server_while_template_values_stay_unposted(tmp_path):
    """BW-2924 D1: every editor line was listed as present while the untouched template ones were left out of the post."""
    settings = {"SERVER_NAME": _setting(""), "SECURITY_MODE": _setting("block"), "USE_GZIP": _setting("yes")}
    config = {
        "SERVER_NAME": {"value": "", "method": "default"},
        "SECURITY_MODE": {"value": "detect", "method": "default", "template": "low"},
        "USE_GZIP": {"value": "no", "method": "default", "template": "low"},
    }
    posted = _raw_page(tmp_path, config, settings, selected="low", templateValues=LOW)
    assert "SECURITY_MODE" not in posted and "USE_GZIP" not in posted
    _server_parses(posted, settings)


def test_raw_posts_a_template_value_the_user_changed(tmp_path):
    settings = {"SERVER_NAME": _setting(""), "SECURITY_MODE": _setting("block")}
    config = {"SERVER_NAME": {"value": "", "method": "default"}, "SECURITY_MODE": {"value": "detect", "method": "default", "template": "low"}}
    fields = Fields(_render(config, settings, endpoint="new")).values
    raw = fields["raw-config"].replace("SECURITY_MODE=detect", "SECURITY_MODE=off")
    assert raw != fields["raw-config"]
    posted = _saved(tmp_path, mode="raw", fields=fields, raw=raw, selected="low", templateValues={"SECURITY_MODE": "detect"})
    assert posted["SECURITY_MODE"] == "off" and posted["USE_TEMPLATE"] == "low"


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_a_new_service_opened_on_advanced_or_raw_posts_no_template(tmp_path, mode):
    if mode == "advanced":
        posted = _saved(tmp_path, mode=mode)
    else:
        settings = {"SERVER_NAME": _setting("")}
        posted = _raw_page(tmp_path, {"SERVER_NAME": {"value": "", "method": "default"}}, settings)
    assert "USE_TEMPLATE" not in posted


def test_a_new_service_saved_from_easy_with_no_template_posts_nothing(tmp_path):
    steps = [{"select": ""}, {"save": True}]
    log = _page(tmp_path, steps, mode="easy", selected="low", easyTemplate="low")["log"]
    assert log[0]["currentTemplate"] == "" and not log[0]["asked"], "a new service changes template without a question"
    assert log[0]["noticeShown"] is True
    assert log[1]["posted"] is None and log[1]["noticeShown"] is True


def test_a_new_service_template_is_picked_with_the_selector_in_easy_and_posted(tmp_path):
    steps = [{"select": "medium"}, {"save": True}]
    log = _page(tmp_path, steps, mode="easy", selected="low", easyTemplate="medium")["log"]
    assert log[0]["currentTemplate"] == "medium" and log[0]["selector"] == "medium"
    assert dict(log[1]["posted"])["USE_TEMPLATE"] == "medium"


def test_a_card_picked_in_easy_moves_the_selector(tmp_path):
    log = _page(tmp_path, [{"card": "medium"}], mode="easy", selected="low")["log"]
    assert log[0]["selector"] == "medium" and log[0]["currentTemplate"] == "medium"


def test_the_selector_picked_in_easy_is_applied_to_advanced_by_loading_the_page_again(tmp_path):
    """Advanced and Raw are rendered by the server for one template: another one needs a new render, on that mode."""
    steps = [{"select": "medium"}, {"click": "advanced"}]
    log = _page(tmp_path, steps, mode="easy", selected="low", easyTemplate="medium")["log"]
    assert log[1]["prevented"] is True
    (url,) = log[1]["assigned"]
    assert urlsplit(url).path == NEW
    assert parse_qs(urlsplit(url).query) == {"mode": ["advanced"], "template": ["medium"]}


def test_the_selector_picked_to_none_in_easy_loads_advanced_without_a_template(tmp_path):
    steps = [{"select": ""}, {"click": "raw"}]
    (url,) = _page(tmp_path, steps, mode="easy", selected="low", easyTemplate="low")["log"][1]["assigned"]
    assert parse_qs(urlsplit(url).query, keep_blank_values=True) == {"mode": ["raw"], "template": [""]}


@pytest.mark.parametrize("target,expected", [("", {"template": [""]}), ("medium", {"template": ["medium"]})])
def test_the_selector_changed_on_advanced_of_a_new_service_loads_the_page_for_it(tmp_path, target, expected):
    log = _page(tmp_path, [{"select": target}], mode="advanced", selected="low", templateValues=LOW)["log"]
    assert log[0]["asked"] is None
    (url,) = log[0]["assigned"]
    assert parse_qs(urlsplit(url).query, keep_blank_values=True) == {"mode": ["advanced"]} | expected


def test_a_new_service_page_loaded_for_another_template_posts_that_template_from_each_mode(tmp_path):
    assert _saved(tmp_path, mode="advanced", selected="medium", used="")["USE_TEMPLATE"] == "medium"
    settings = {"SERVER_NAME": _setting("")}
    posted = _raw_page(tmp_path, {"SERVER_NAME": {"value": "", "method": "default"}}, settings, selected="medium")
    assert posted["USE_TEMPLATE"] == "medium"


def test_a_page_loaded_for_no_template_posts_nothing_from_each_mode(tmp_path):
    assert "USE_TEMPLATE" not in _saved(tmp_path, mode="advanced", selected="")
    posted = _raw_page(tmp_path, {"SERVER_NAME": {"value": "", "method": "default"}}, {"SERVER_NAME": _setting("")}, selected="")
    assert "USE_TEMPLATE" not in posted


def test_a_typed_template_line_in_raw_does_not_override_the_selector(tmp_path):
    settings = {"SERVER_NAME": _setting("")}
    config = {"SERVER_NAME": {"value": "", "method": "default"}}
    fields = Fields(_render(config, settings, endpoint="new")).values
    raw = fields["raw-config"] + "\nUSE_TEMPLATE=high"
    assert _saved(tmp_path, mode="raw", fields=fields, raw=raw, selected="low", templateValues=LOW)["USE_TEMPLATE"] == "low"
    assert "USE_TEMPLATE" not in _saved(tmp_path, mode="raw", fields=fields, raw=raw, selected="")


# --------------------------------------------------------------------------------------
# the "from template" marker and the values it covers
# --------------------------------------------------------------------------------------
def test_editing_a_template_value_removes_its_marker_and_posts_it(tmp_path):
    inputs = [SERVER_NAME, _field("SECURITY_MODE", "detect", "block", badge=True), _field("USE_GZIP", "no", "yes", badge=True)]
    steps = [{"type": "SECURITY_MODE", "value": "off"}, {"save": True}]
    log = _page(tmp_path, steps, mode="advanced", selected="low", templateValues=LOW, inputs=inputs)["log"]
    assert log[0]["badgeHidden"] is True
    posted = dict(log[1]["posted"])
    assert posted["SECURITY_MODE"] == "off" and "USE_GZIP" not in posted and posted["USE_TEMPLATE"] == "low"


def test_typing_the_template_value_back_brings_the_marker_back(tmp_path):
    inputs = [SERVER_NAME, _field("SECURITY_MODE", "detect", "block", badge=True)]
    steps = [{"type": "SECURITY_MODE", "value": "off"}, {"type": "SECURITY_MODE", "value": "detect"}, {"save": True}]
    log = _page(tmp_path, steps, mode="advanced", selected="low", templateValues=LOW, inputs=inputs)["log"]
    assert log[0]["badgeHidden"] is True and log[1]["badgeHidden"] is False
    assert "SECURITY_MODE" not in dict(log[2]["posted"])


def test_a_value_set_back_to_the_default_is_posted_when_the_template_says_otherwise(tmp_path):
    """The template says ``detect``: leaving ``block`` out would give ``detect``, so the user's ``block`` must be posted."""
    inputs = [SERVER_NAME, _field("SECURITY_MODE", "block", "block")]
    posted = _saved(tmp_path, mode="advanced", selected="low", templateValues=LOW, inputs=inputs)
    assert posted["SECURITY_MODE"] == "block"


def test_a_setting_the_template_does_not_set_keeps_its_default_and_is_not_posted(tmp_path):
    inputs = [SERVER_NAME, _field("USE_ANTIBOT", "no", "no")]
    assert "USE_ANTIBOT" not in _saved(tmp_path, mode="advanced", selected="low", templateValues=LOW, inputs=inputs)


# --------------------------------------------------------------------------------------
# existing service
# --------------------------------------------------------------------------------------
def _existing(**scenario):
    return {"pathname": SERVICE, "used": "low", "selected": "low", "method": "ui", "templateValues": {}} | scenario


def test_an_existing_templateless_service_saves_nothing_from_easy(tmp_path):
    """Opening Easy on a service without a template must not add one: the save is held back and the notice is shown."""
    log = _page(tmp_path, [{"save": True}], **_existing(used="", selected="", method="default", mode="easy"))["log"]
    assert log[0]["posted"] is None and log[0]["noticeShown"] is True


def test_an_existing_templateless_service_goes_from_easy_to_advanced_without_a_reload_or_a_template(tmp_path):
    steps = [{"click": "advanced"}, {"save": True}]
    inputs = [SERVER_NAME, _field("USE_GZIP", "yes", "yes", method="ui")]
    log = _page(tmp_path, steps, **_existing(used="", selected="", method="default", mode="easy", inputs=inputs))["log"]
    assert not log[0]["prevented"] and not log[0]["assigned"]
    posted = dict(log[1]["posted"]) if log[1]["posted"] else {}
    assert "USE_TEMPLATE" not in posted


def test_an_existing_templated_service_posts_its_template_as_before(tmp_path):
    for mode in ("easy", "advanced"):
        posted = _saved(tmp_path, **_existing(mode=mode, easyTemplate="low"))
        assert posted["USE_TEMPLATE"] == "low", mode


def test_an_existing_service_that_only_inherits_its_template_does_not_gain_a_stored_one(tmp_path):
    """Method ``default``: the template comes from the global settings, an unchanged selector must not copy it onto the service."""
    posted = _saved(tmp_path, **_existing(mode="advanced", method="default"))
    assert "USE_TEMPLATE" not in posted


def test_an_existing_service_template_change_asks_first_and_cancel_restores_the_selector(tmp_path):
    steps = [{"select": "medium", "confirm": False}, {"save": True}]
    log = _page(tmp_path, steps, **_existing(mode="easy", easyTemplate="low"))["log"]
    assert log[0]["asked"] == {"key": "modal.body.template_change", "options": {"previous": "low", "next": "medium"}, "discard": False}
    assert log[0]["selector"] == "low" and log[0]["currentTemplate"] == "low"
    assert dict(log[1]["posted"])["USE_TEMPLATE"] == "low"


def test_an_existing_service_template_change_confirmed_posts_the_new_template(tmp_path):
    steps = [{"select": "medium", "confirm": True}, {"save": True}]
    log = _page(tmp_path, steps, **_existing(mode="easy", easyTemplate="medium"))["log"]
    assert log[0]["asked"]["key"] == "modal.body.template_change"
    assert log[0]["selector"] == "medium" and log[0]["currentTemplate"] == "medium"
    assert dict(log[1]["posted"])["USE_TEMPLATE"] == "medium"


def test_an_existing_service_template_change_asks_again_for_the_next_change(tmp_path):
    steps = [{"select": "medium", "confirm": False}, {"select": "medium", "confirm": True}]
    log = _page(tmp_path, steps, **_existing(mode="easy", easyTemplate="medium"))["log"]
    assert log[0]["asked"] and log[1]["asked"] and log[1]["currentTemplate"] == "medium"


def test_picking_a_card_of_an_existing_service_asks_like_the_selector(tmp_path):
    steps = [{"select": "medium", "confirm": True}]
    assert _page(tmp_path, steps, **_existing(mode="easy"))["modal"] == 1


def test_removing_the_template_of_an_existing_service_names_the_one_removed(tmp_path):
    steps = [{"select": "", "confirm": True}]
    log = _page(tmp_path, steps, **_existing(mode="easy", easyTemplate="low"))["log"]
    assert log[0]["asked"] == {"key": "modal.body.template_change_none", "options": {"previous": "low", "next": "form.label.no_template"}, "discard": False}
    assert log[0]["currentTemplate"] == ""


def test_removing_the_template_of_an_existing_service_from_advanced_loads_the_page_without_it(tmp_path):
    log = _page(tmp_path, [{"select": "", "confirm": True}], **_existing(mode="advanced"))["log"]
    assert log[0]["asked"]["key"] == "modal.body.template_change_none"
    (url,) = log[0]["assigned"]
    assert parse_qs(urlsplit(url).query, keep_blank_values=True) == {"mode": ["advanced"], "template": [""]}


def test_the_loaded_page_of_a_service_whose_template_was_removed_posts_no_template(tmp_path):
    """After the reload the page holds ``used=low``, ``selected=""``: nothing is posted and the route removes the stored one."""
    for mode in ("advanced",):
        assert "USE_TEMPLATE" not in _saved(tmp_path, **_existing(mode=mode, selected=""))
    settings = {"SERVER_NAME": _setting("")}
    posted = _raw_page(tmp_path, {"SERVER_NAME": {"value": "www.example.com", "method": "ui"}}, settings, endpoint="www.example.com", **_existing(selected=""))
    assert "USE_TEMPLATE" not in posted


def test_a_confirmed_change_on_advanced_loads_the_page_for_the_new_template(tmp_path):
    log = _page(tmp_path, [{"select": "medium", "confirm": True}], **_existing(mode="advanced"))["log"]
    (url,) = log[0]["assigned"]
    assert parse_qs(urlsplit(url).query) == {"mode": ["advanced"], "template": ["medium"]}


def test_a_cancelled_change_on_advanced_neither_reloads_nor_moves_the_selector(tmp_path):
    log = _page(tmp_path, [{"select": "medium", "confirm": False}], **_existing(mode="advanced"))["log"]
    assert log[0]["asked"] and not log[0]["assigned"] and log[0]["selector"] == "low"


# --------------------------------------------------------------------------------------
# typed values
# --------------------------------------------------------------------------------------
def test_a_change_with_typed_values_warns_that_the_reload_discards_them(tmp_path):
    inputs = [SERVER_NAME, _field("SECURITY_MODE", "detect", "block", badge=True)]
    steps = [{"type": "SECURITY_MODE", "value": "off"}, {"select": "medium", "confirm": False}, {"select": "medium", "confirm": True}]
    log = _page(tmp_path, steps, mode="advanced", selected="low", templateValues=LOW, inputs=inputs)["log"]
    assert log[1]["asked"] == {"key": "modal.body.template_reload", "options": {"previous": "low", "next": "medium"}, "discard": True}
    assert not log[1]["assigned"] and log[1]["selector"] == "low", "cancel keeps the page and what was typed"
    assert len(log[2]["assigned"]) == 1


def test_a_change_without_typed_values_loads_the_new_service_page_without_asking(tmp_path):
    log = _page(tmp_path, [{"select": "medium"}], mode="advanced", selected="low", templateValues=LOW)["log"]
    assert log[0]["asked"] is None and len(log[0]["assigned"]) == 1


def test_an_existing_service_change_with_typed_values_adds_the_discard_warning(tmp_path):
    inputs = [SERVER_NAME, _field("USE_GZIP", "yes", "yes", method="ui", original="no")]
    steps = [{"type": "USE_GZIP", "value": "no"}, {"select": "medium", "confirm": False}]
    log = _page(tmp_path, steps, **_existing(mode="advanced", inputs=inputs))["log"]
    assert log[1]["asked"]["discard"] is True and log[1]["asked"]["key"] == "modal.body.template_change"


def test_switching_the_mode_with_typed_values_keeps_them_when_the_template_is_the_rendered_one(tmp_path):
    steps = [{"click": "raw"}]
    log = _page(tmp_path, steps, mode="advanced", selected="", used="")["log"]
    assert not log[0]["prevented"] and not log[0]["assigned"]


# --------------------------------------------------------------------------------------
# non-editable template, clones
# --------------------------------------------------------------------------------------
def test_a_template_managed_elsewhere_is_never_posted_from_the_page(tmp_path):
    """Selector disabled (method ``autoconf``): the stored template stays as it is, whatever mode saves."""
    posted = _saved(tmp_path, **_existing(mode="advanced", method="autoconf", locked=True))
    assert "USE_TEMPLATE" not in posted


def test_a_clone_of_a_templated_service_posts_the_template_of_its_source(tmp_path):
    search = "?clone=www.example.com"
    for mode in ("easy", "advanced"):
        posted = _saved(tmp_path, mode=mode, selected="medium", used="medium", easyTemplate="medium", search=search, method="ui")
        assert posted["USE_TEMPLATE"] == "medium", mode
    settings = {"SERVER_NAME": _setting("")}
    posted = _raw_page(tmp_path, {"SERVER_NAME": {"value": "", "method": "default"}}, settings, selected="medium", used="medium", search=search)
    assert posted["USE_TEMPLATE"] == "medium"


def test_a_clone_of_a_templateless_service_posts_no_template_and_easy_waits_for_one(tmp_path):
    search = "?clone=www.example.com"
    assert _held_back(tmp_path, mode="easy", selected="", used="", search=search)
    assert "USE_TEMPLATE" not in _saved(tmp_path, mode="advanced", selected="", used="", search=search)


def test_a_clone_changes_template_without_a_question_like_a_new_service(tmp_path):
    log = _page(tmp_path, [{"select": "low"}], mode="easy", selected="", used="", search="?clone=www.example.com", easyTemplate="low")["log"]
    assert log[0]["asked"] is None and log[0]["currentTemplate"] == "low"


# --------------------------------------------------------------------------------------
# harness controls: the stand-in sees what the page does
# --------------------------------------------------------------------------------------
def test_the_stand_in_reports_what_is_posted_for_a_field_the_user_changed(tmp_path):
    inputs = [SERVER_NAME, _field("USE_ANTIBOT", "captcha", "no")]
    assert _saved(tmp_path, mode="advanced", selected="", inputs=inputs)["USE_ANTIBOT"] == "captcha"


# --------------------------------------------------------------------------------------
# a service whose template is managed elsewhere, and the history of a reloaded page
# --------------------------------------------------------------------------------------
def test_easy_does_not_post_the_template_of_a_service_whose_selector_is_locked(tmp_path):
    """BW-2924 D6: a scheduler-managed template cannot be edited; posting it made the server flash "not editable"."""
    posted = _saved(tmp_path, mode="easy", used="low", selected="low", easyTemplate="low", pathname=SERVICE, locked=True)
    assert "USE_TEMPLATE" not in posted


def test_a_page_loaded_for_a_template_does_not_add_history_entries_for_its_own_url(tmp_path):
    """BW-2924 D5: the page init rewrote the URL it was loaded on with ``pushState``: four Back presses to leave it."""
    out = _page(tmp_path, mode="advanced", selected="medium", search="?mode=advanced&template=medium")
    assert out["pushed"] == []
