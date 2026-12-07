"""BW-2785: the Let's Encrypt delete modal must not keep a cancelled single target.

The confirm button outlives the modal and jQuery keeps its ``.data()`` between openings. A single
delete that was cancelled left ``cert-name`` behind, and the click handler prefers it over
``cert-names``, so confirming a later bulk delete removed the cancelled certificate instead.
"""

import json
import re
from pathlib import Path
from shutil import which
from subprocess import run

import pytest

MAIN_JS = Path(__file__).resolve().parents[3] / "src/common/core/letsencrypt/ui/blueprints/static/js/main.js"

pytestmark = pytest.mark.skipif(which("node") is None, reason="node is required")

DRIVER = r"""
const store = {};
const camel = (key) => key.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
const button = {
  data(key, value) { if (value === undefined) return store[camel(key)]; store[camel(key)] = value; return button; },
  removeData(keys) { for (const key of keys.split(" ")) delete store[camel(key)]; return button; },
};
const body = { empty() { return body; }, html() { return body; } };
const $ = (selector) => (selector === "#confirmDeleteCertBtn" ? button : body);
const sanitizeHtml = (html) => html;
const sanitizeText = (text) => text;
%s
const open = (domains) => setupDeleteCertModal(domains.map((domain) => ({ domain })));
const out = [];
for (const step of JSON.parse(process.argv[2])) {
  open(step);
  out.push({ certName: button.data("cert-name"), certNames: button.data("cert-names") });
}
console.log(JSON.stringify(out));
"""


def open_modal(tmp_path, *openings):
    source = MAIN_JS.read_text()
    match = re.search(r"const setupDeleteCertModal = \(certs\) => \{.*?\n    \};\n", source, re.S)
    assert match, "setupDeleteCertModal not found"
    script = tmp_path / "modal.js"
    script.write_text(DRIVER % match.group(0))
    done = run(["node", str(script), json.dumps(openings)], capture_output=True, text=True, timeout=15, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_bulk_delete_after_a_cancelled_single_delete_targets_the_selection(tmp_path):
    single, bulk = open_modal(tmp_path, ["cancelled.example.com"], ["a.example.com", "b.example.com"])
    assert single == {"certName": "cancelled.example.com"}
    assert bulk == {"certNames": ["a.example.com", "b.example.com"]}


def test_single_delete_after_a_cancelled_bulk_delete_targets_the_single_certificate(tmp_path):
    _, single = open_modal(tmp_path, ["a.example.com", "b.example.com"], ["only.example.com"])
    assert single == {"certName": "only.example.com"}
