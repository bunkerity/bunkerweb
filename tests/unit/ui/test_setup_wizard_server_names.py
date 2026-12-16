"""The setup wizard posts every server name typed, as typed.

``setup.js`` used to post ``encodeURIComponent(value.split(" ")[0])``: the other names were dropped without a word and a
non-ASCII name reached the server percent-encoded. The first name still builds the check and redirect URLs. This runs the
real ``setup.js`` under node over a small jQuery stand-in, jumps to the last step and reads the posted form back.
"""

import pytest
from _u2_helpers import JS, node_runs_es_modules, run_dom

pytestmark = pytest.mark.skipif(not node_runs_es_modules(), reason="node 22.7 or newer is required")

DRIVER = r"""
process.on("unhandledRejection", () => {}); // the stand-in has no step tabs, so the navigation helper may throw after it moved on
const reg = (id, value) => { registry[id] = [el({ value })]; };
reg("#ui_user", "yes");
reg("#SERVER_NAME", scenario.serverName);
reg("#REVERSE_PROXY_URL", "/");
reg("#LETS_ENCRYPT_DNS_CREDENTIAL_ITEMS", "");
Jq.prototype.on = function (event, ...rest) {
  handlers.push({ selector: typeof rest[0] === "string" ? rest[0] : this.selector, event, fn: rest[rest.length - 1] });
  return this;
};
let body = null;
globalThis.fetch = (url, options) => { body = options && options.body; return new Promise(() => {}); };
await import(pathToFileURL(process.argv[2] + "/pages/setup.js").href);
const step = handlers.find((h) => h.selector === ".next-step, .previous-step" && h.event === "click");
const save = handlers.find((h) => h.selector === ".save-settings" && h.event === "click");
if (!step || !save) throw new Error("missing wizard handlers");
// confirm-dns is the "proceed anyway" button: it moves one step forward without validating the step
for (let i = 0; i < 3; i++) {
  step.fn.call(el({ id: "confirm-dns", classes: new Set(["next-step"]) }), { preventDefault() {} });
  await new Promise((resolve) => setTimeout(resolve, 0));
}
save.fn.call(el({}), { preventDefault() {} });
if (!body) throw new Error("the wizard posted nothing");
console.log(JSON.stringify({ server_name: body.get("server_name") }));
process.exit(0);
"""


@pytest.mark.parametrize(
    "typed,posted",
    [
        ("app.example.com", "app.example.com"),
        ("  app.example.com   www.app.example.com ", "app.example.com www.app.example.com"),
        ("é.example.com", "é.example.com"),
    ],
)
def test_wizard_posts_every_server_name_unencoded(tmp_path, typed, posted):
    assert run_dom(tmp_path, DRIVER, {"serverName": typed}, JS)["server_name"] == posted
