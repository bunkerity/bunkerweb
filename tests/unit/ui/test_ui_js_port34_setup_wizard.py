"""The setup wizard keeps invalid step 2 fields blocking and says so when the save is refused, without wiping what was typed.

Two defects of the wizard's script, one of them already gone from 1.7:

* A step 2 field its pattern refused (a server name, a path) used to be waved through when the server name was unique: the DNS answer
  overwrote the verdict. 1.7 returns before the DNS check; the first test pins it, with the field's pane folded.
* A save the server refused (a WAF 403, a 413) used to leave the spinner up for good. 1.7 says so with a toast, but then reloaded the page
  2.5 s later, which empties the form the user had just filled in; the reload now only follows a request that never got an answer.

Runs the real code, cut out of ``setup.js``, over a ``domino`` document (``_ui_js_port34_driver.py``; skipped without node and domino).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

STEP_NAVIGATION = {
    "chunks": [
        ["\n  const openAccordion = ", "\n  };\n"],
        ["\n  const revealField = ", "\n  };\n"],
        ["\n  const patternAccepts = ", "\n  };\n"],
        ["\n  const validateCurrentStepInputs = ", "\n  };\n"],
        ["\n  const handleStepNavigation = ", "\n  };\n"],
    ],
    "html": """
<div id="navs-steps-2">
  <button class="sw-acc-head" data-acc="general"></button><div class="sw-acc-body" data-pane="general"></div>
  <button class="sw-acc-head" data-acc="advanced"></button>
  <div class="sw-acc-body" data-pane="advanced" hidden>
    <input id="PATHISH" class="plugin-setting" pattern="^/[a-z]*$" value="not a path">
  </div>
</div>""",
    "pre": """
const navigated = []; const dnsChecks = [];
const uiUser = true; const uiReverseProxy = false; let currentStep = 2;
const setFeedback = () => {}; const translate = (key, fallback) => fallback;
const checkDNS = async () => { dnsChecks.push(1); return true; }; // a unique server name
const getServerName = () => "x.example.com";
const navigateToStep = (n) => navigated.push(n);
""",
    "call": """
await handleStepNavigation(true);
return { navigated, dnsChecks: dnsChecks.length, opened: !$(".sw-acc-body[data-pane=advanced]").prop("hidden"),
         invalid: $("#PATHISH").hasClass("is-invalid") };
""",
}


@needs_dom
def test_invalid_field_blocks_step_2_even_when_the_server_name_is_unique(tmp_path):
    out = run_chunks(tmp_path, "setup.js", STEP_NAVIGATION)
    assert out["error"] is None
    result = out["result"]
    assert result["invalid"] is True
    assert result["navigated"] == [], "an invalid field must stop the wizard"
    assert result["dnsChecks"] == 0, "no DNS answer is needed to refuse a field the pattern refused"
    assert result["opened"] is True, "the folded pane that holds the invalid field must open"


@needs_dom
def test_custom_ssl_without_a_pair_opens_the_folded_pane_and_focuses_the_field(tmp_path):
    spec = {
        **STEP_NAVIGATION,
        "html": """
<div id="navs-steps-2">
  <button class="sw-acc-head" data-acc="advanced"></button>
  <div class="sw-acc-body" data-pane="advanced" hidden>
    <input id="USE_CUSTOM_SSL" type="checkbox" checked>
    <input id="CUSTOM_SSL_CERT" class="plugin-setting"><input id="CUSTOM_SSL_KEY" class="plugin-setting">
  </div>
</div>""",
        "call": """
const focused = [];
for (const id of ["CUSTOM_SSL_CERT", "CUSTOM_SSL_KEY"]) $("#" + id).on("focus", () => focused.push(id));
await handleStepNavigation(true);
return { navigated, opened: !$(".sw-acc-body").prop("hidden"), invalid: $("#CUSTOM_SSL_CERT").hasClass("is-invalid"), focused };
""",
    }
    out = run_chunks(tmp_path, "setup.js", spec)
    assert out["error"] is None
    result = out["result"]
    assert result["navigated"] == []
    assert result["opened"] is True
    assert result["invalid"] is True
    assert result["focused"] == ["CUSTOM_SSL_CERT"], "the first refused field takes the focus, like every other step 2 refusal"


# the save request, with the fixtures it needs: `fetch` answers `response` (or fails), timers are collected and run by `call`
SAVE_REQUEST = {
    "chunks": [["\n    const setupFailed = ", "\n      });\n"]],
    "html": '<div id="feedback-toast" class="toast"><div class="toast-header"><span></span></div><div class="toast-body"></div></div>'
    '<div id="feedback-toast-container"></div>',
    "pre": """
let toastNum = 0; const reloads = []; const timers = []; const modal = [];
const setTimeout = (fn, ms) => timers.push([fn, ms]);
const location = { reload: () => reloads.push(1) };
$.fn.modal = function (action) { modal.push(action); return this; };
$.fn.toast = function () { return this; };
const redirect = "/after"; const formData = {};
""",
}


def save_call(response):
    return f"""
const answer = {response};
const fetch = () => (answer.fail ? Promise.reject(new Error("network")) : Promise.resolve(answer));
"""


def run_save(tmp_path, response):
    spec = {**SAVE_REQUEST, "pre": SAVE_REQUEST["pre"] + save_call(response)}
    # the chunk is cut out whole, but `fetch` is only declared in `pre`, which runs first
    spec["chunks"] = [["\n    const setupFailed = ", "\n      });\n"]]
    spec["call"] = """
await new Promise((resolve) => setImmediate(resolve));
timers.forEach(([fn]) => fn());
return { reloads: reloads.length, modal, toast: $("#feedback-toast-container .toast-body").text(), delays: timers.map((x) => x[1]) };
"""
    return run_chunks(tmp_path, "setup.js", spec)


@needs_dom
def test_a_refused_save_reports_the_error_and_keeps_the_form(tmp_path):
    out = run_save(tmp_path, "{ ok: false, status: 403 }")
    assert out["error"] is None
    result = out["result"]
    assert "hide" in result["modal"]
    assert result["toast"] == "Error while setting up web UI. Please try again."
    assert result["reloads"] == 0, "a refusal must not reload the page: the user would retype everything"


@needs_dom
def test_a_save_that_got_no_answer_still_reloads(tmp_path):
    out = run_save(tmp_path, "{ fail: true }")
    assert out["error"] is None
    result = out["result"]
    assert result["toast"] == "Error while setting up web UI. Please try again."
    assert result["reloads"] == 1


@needs_dom
def test_a_gateway_error_still_goes_to_the_loading_page(tmp_path):
    out = run_save(tmp_path, "{ ok: false, status: 504 }")
    assert out["error"] is None
    result = out["result"]
    assert result["toast"] == "", "BunkerWeb stopped listening, the setup carries on: no error toast"
    assert result["reloads"] == 0
