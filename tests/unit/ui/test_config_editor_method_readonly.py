"""The custom-config editor is read-only exactly when the page itself disables Save.

``config_edit.html`` enables the form for templated configs and for the ``ui``, ``api`` and ``wizard`` methods
(``is_editable_method``). The page script used to lock the ACE editor for every method but ``ui``, so a config created by
the API or the wizard showed an enabled Save and rename next to a frozen text area. This runs the real ``config_edit.js``
under node over a small jQuery stand-in and reads back whether the editor was made read-only.
"""

import pytest
from _u2_helpers import JS, node_runs_es_modules, run_dom

pytestmark = pytest.mark.skipif(not node_runs_es_modules(), reason="node 22.7 or newer is required")

DRIVER = r"""
const reg = (id, value) => { registry[id] = [el({ value })]; };
reg("#is-read-only", "False");
reg("#selected-service", "global");
reg("#selected-type", "HTTP");
reg("#use-modsecurity-global-crs", "no");
reg("#global-crs-service-scoped-modsec-crs-error", "");
reg("#config-name", "demo");
reg("#config-is-draft", "no");
reg("#theme", "light");
registry["#config-value"] = [el({ attrs: { "data-template": scenario.template }, data: { method: scenario.method, language: "NGINX" } })];
const calls = [];
const editor = new Proxy({}, {
  get: (t, k) => (k === "setReadOnly" ? (v) => calls.push(v) : k === "session" || k === "renderer" || k === "commands"
    ? new Proxy({}, { get: () => () => {} }) : () => {}),
});
globalThis.ace = { edit: () => editor };
// The stand-in cannot serve the toolbar code that follows the editor set-up, which is not under test.
await import(pathToFileURL(process.argv[2] + "/pages/config_edit.js").href).catch(() => {});
console.log(JSON.stringify({ readOnly: calls.includes(true) }));
process.exit(0);
"""


@pytest.mark.parametrize(
    "method,template,read_only",
    [
        ("ui", "", False),
        ("api", "", False),
        ("wizard", "", False),
        ("scheduler", "", True),
        ("default", "", True),
        ("scheduler", "web", False),
    ],
)
def test_editor_read_only_follows_editable_methods(tmp_path, method, template, read_only):
    assert run_dom(tmp_path, DRIVER, {"method": method, "template": template}, JS)["readOnly"] is read_only
