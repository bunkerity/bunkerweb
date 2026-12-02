"""The template editor says whether the WAF or an expired session stopped a save.

A save that BunkerWeb's ModSecurity refuses comes back as an HTML 403 page, not the JSON the editor expects, and a session that was
invalidated comes back as an HTML 403 that still carries the logout ``Location: .../login``. ``submitForm`` read neither: both fell
through to "Something went wrong. Please try again.", so a user whose template text tripped a CRS rule retried forever and one whose
session was gone never learned to log in. The editor now names the cause (and, for the WAF, the endpoint and the time to look up in
the error log).

Runs the real ``submitForm``, cut out of ``template_edit.js``, over a ``domino`` document with a stubbed ``fetch``
(``_ui_js_port34_driver.py``; skipped without node and domino).
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

SPEC = {
    "chunks": [["\nconst submitForm = async (event) => {", "\n};\n"]],
    "pre": """
const feedback = []; const state = { isSaving: false };
const ctx = { editorMode: "edit", csrfToken: "tok", routes: { update: "https://bw.test/templates/a'b&c/edit", list: "/templates" } };
const clearFeedback = () => {}; const revealEditorErrors = () => {}; const setSaving = () => {};
const collectActivePayload = () => ({ isValid: true, errors: [], payload: {} });
const showFeedback = (type, message) => feedback.push([type, message]);
// the catalog is not loaded: the English fallback with its {{placeholders}} filled
const translate = (key, fallback, options = {}) => String(fallback).replace(/{{(\\w+)}}/g, (_, name) => options[name]);
const respond = (status, headers, body, ok = status < 400) => ({
  ok, status,
  headers: { get: (name) => headers[name.toLowerCase()] ?? null },
  json: async () => { if (body === undefined) throw new SyntaxError("not json"); return body; },
});
""",
}


def run_save(tmp_path, response):
    spec = {
        **SPEC,
        "pre": SPEC["pre"] + f"\nconst fetch = async () => {response};",
        "call": "await submitForm({ preventDefault() {} }); return feedback;",
    }
    return run_chunks(tmp_path, "template_edit.js", spec)


def one_message(out):
    assert out["error"] is None
    assert len(out["result"]) == 1
    assert out["result"][0][0] == "danger"
    return out["result"][0][1]


@needs_dom
def test_waf_block_is_named_with_the_endpoint_and_the_time(tmp_path):
    out = run_save(tmp_path, 'respond(403, { "content-type": "text/html" }, undefined)')
    message = one_message(out)
    assert "ModSecurity" in message
    assert "HTTP 403 on /templates/abc/edit at 20" in message, "the path is shown with the markup characters removed"
    assert "'" not in message and "&" not in message


@needs_dom
def test_invalidated_session_asks_to_log_in_again(tmp_path):
    out = run_save(tmp_path, 'respond(403, { "content-type": "text/html; charset=utf-8", location: "https://bw.test/login" }, undefined)')
    assert one_message(out) == "Your session expired or was invalidated. Please log in again before saving."


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        # the editor's own JSON refusal keeps its message, even on a 403
        ('respond(403, { "content-type": "application/json" }, { status: "error", message: "User is read-only" })', "User is read-only"),
        ('respond(400, { "content-type": "application/json" }, { status: "error", message: "Bad id" })', "Bad id"),
        # anything else the editor cannot read stays the generic message
        ('respond(500, { "content-type": "text/html" }, undefined)', "Something went wrong. Please try again."),
        ('respond(403, { "content-type": "application/json" }, {})', "Something went wrong. Please try again."),
    ],
)
@needs_dom
def test_other_refusals_keep_their_message(tmp_path, response, expected):
    assert one_message(run_save(tmp_path, response)) == expected
