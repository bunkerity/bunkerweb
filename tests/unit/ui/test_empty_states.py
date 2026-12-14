"""Empty states: the ``empty_state`` macro and its client-side twin ``BWEmptyState``.

Both must emit the same anatomy (icon in a circle, title, text, actions) so one stylesheet,
``css/overrides/states.css``, styles a server-rendered and a script-built empty state alike.
The JS half also carries the one rule that matters for real data: a zero is a value, not "no
data", so ``isEmpty(0)`` must stay false and a KPI that measured zero never reads "?".
"""

from json import loads
from pathlib import Path
from shutil import which
from subprocess import run

import pytest
from jinja2 import Environment, FileSystemLoader

APP = Path(__file__).resolve().parents[3] / "src/ui/app"
TEMPLATES = APP / "templates"
EMPTY_STATES_JS = APP / "static/js/components/empty-states.js"
STATES_CSS = APP / "static/css/overrides/states.css"


def _render(call):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals["_"] = lambda key: f"[{key}]"
    return env.from_string('{% from "components/empty-state.html" import empty_state %}' + call).render()


def test_macro_renders_the_icon_circle_title_text_and_full_size_actions():
    html = _render(
        '{{ empty_state(id="x", title="No bans yet", message="Bans appear here.", icon="bx-block",'
        ' action_label="Ban an IP", action_icon="bx-plus", action_id="x-act") }}'
    )

    assert '<span class="bw-empty-icon" aria-hidden="true"><i class="bx bx-block"></i></span>' in html
    assert '<p class="bw-empty-title">No bans yet</p>' in html
    assert '<p class="bw-empty-text">Bans appear here.</p>' in html
    assert '<div class="bw-empty-act">' in html
    assert 'id="x-act"' in html
    # Design: empty-state actions are full-size (40px) buttons, not btn-sm.
    assert "btn-sm" not in html


def test_macro_keeps_its_state_defaults_and_roles():
    assert "[status.no_data]" in _render("{{ empty_state() }}")
    error = _render('{{ empty_state(state="error") }}')
    assert 'role="alert"' in error and "bx-error-circle" in error and "[status.error_loading_data]" in error
    loading = _render('{{ empty_state(state="loading", size="sm") }}')
    assert 'role="status"' in loading and "spinner-border spinner-border-sm" in loading
    assert "bw-empty-icon" not in _render('{{ empty_state(icon="none") }}')


def test_states_part_has_no_nested_import_and_styles_every_anatomy_class():
    css = STATES_CSS.read_text(encoding="utf-8")
    assert "@import" not in css and "@charset" not in css
    for selector in (".bw-empty-icon", ".bw-empty-title", ".bw-empty-text", ".bw-empty-act", ".bw-empty-center", ".bw-empty-hidden"):
        assert selector in css


HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const sandbox = { window: {}, console };
sandbox.t = (key, fallback) => (key === "known.key" ? "Translated" : fallback);
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[process.argv.length - 1], "utf8"), sandbox);
const S = sandbox.window.BWEmptyState;
const cases = [null, undefined, "", NaN, [], {}, 0, [0], { a: 0 }, "x", false];
console.log(JSON.stringify({
  isEmpty: cases.map((c) => S.isEmpty(c)),
  plain: S.html({}),
  escaped: S.html({ title: "<img src=x onerror=alert(1)>", message: '"quoted"' }),
  chart: S.html({ kind: "chart" }),
  keyed: S.html({ titleKey: "known.key", title: "Fallback" }),
  error: S.html({ state: "error" }),
  action: S.html({ action: { label: "New config", icon: "bx-plus", href: "/configs/new", id: "go" } }),
}));
"""


@pytest.fixture(scope="module")
def js():
    if not which("node"):
        pytest.skip("node is not installed")
    result = run(["node", "-e", HARNESS, str(EMPTY_STATES_JS)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    return loads(result.stdout)


def test_is_empty_never_treats_a_real_zero_as_no_data(js):
    # null, undefined, "", NaN, [], {} are "no data"; 0, [0], {a: 0}, "x", false are data.
    assert js["isEmpty"] == [True, True, True, True, True, True, False, False, False, False, False]


def test_html_matches_the_macro_anatomy(js):
    plain = js["plain"]
    assert plain.startswith('<div class="bw-empty is-empty text-center" data-state="empty" role="status">')
    assert '<span class="bw-empty-icon" aria-hidden="true"><i class="bx bx-folder-open"></i></span>' in plain
    assert '<p class="bw-empty-title">No data</p>' in plain


def test_html_escapes_every_text(js):
    assert "<img" not in js["escaped"]
    assert "&lt;img src=x onerror=alert(1)&gt;" in js["escaped"]
    assert "&quot;quoted&quot;" in js["escaped"]


def test_html_kind_key_state_and_action(js):
    assert '<p class="bw-empty-text">The chart fills in once traffic is recorded.</p>' in js["chart"]
    assert '<p class="bw-empty-title">Translated</p>' in js["keyed"]
    assert 'role="alert"' in js["error"] and "bx-error-circle" in js["error"]
    assert (
        '<div class="bw-empty-act"><a id="go" class="btn btn-primary" role="button" href="/configs/new">'
        '<i class="bx bx-plus" aria-hidden="true"></i><span>New config</span></a></div>'
    ) in js["action"]
