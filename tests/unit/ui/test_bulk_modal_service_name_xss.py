"""Names an operator or a protected service controls must reach the bulk-action modals as text, never as markup.

``SERVER_NAME`` accepts ``<``, ``>``, ``=``, ``!``, ``(`` and ``"`` (its pattern only rejects whitespace, ``+``, ``/``, ``:`` and
uppercase), so a service can be named ``a<img src=x onerror=...>b`` or ``a!b``. ``bans.js`` (the service shown beside a ban in the
unban and update-duration lists) and ``instances.js`` (the delete list) built their list rows with a template literal, so the name
was parsed as HTML, and ``instances.js`` / ``services.js`` looked the status badge up with an ``#id`` selector built from the name,
which throws on such a name and leaves the dialog unopened. ``services.js`` shows its lists through ``BWSelectedList``.

The DOM half runs the real functions, cut out of the page scripts by name, with the vendored jQuery over a ``domino`` document, and
reads the modal DOM back. It is skipped when node or ``domino`` is absent: point ``BW_TEST_DOMINO`` at a ``domino`` package, or run
``npm install domino`` in the repository root. The static half has no such need and always runs.
"""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import PAGES, needs_dom, run_chunks  # noqa: E402

# an event handler, the script + HTML comment tail, and a name that is a syntax error as a jQuery selector
PAYLOADS = [
    "a<img src=x onerror=window.pwned=1>b",
    "a<script>window.vfprobe=1;<!--x",
    "a!b(c)[d]",
]

BAN_PRE = 'const ban = { ip: "1.2.3.4", ban_scope: "service", service: payload, time_remaining: "1h" }; const appendDataTableParamsInputs = () => {}; const setupCrowdsecUnban = () => {};'
SERVICES_PRE = (
    'const idFor = (n) => String(n).replace(/[.:]/g, "-"); const selectedServices = new Map();'
    ' const renderType = (type, name) => `<span id="type-${name}" data-value="${type}">${type}</span>`;'
)

# (page, id, spec): `call` runs after the cut-out chunks; `root` is where the names must land
CASES = [
    (
        "bans.js",
        "bans-unban",
        {
            "chunks": [["\n  const setupUnbanModal = ", "\n  };\n"]],
            "html": '<div id="selected-ips-unban"></div><div id="modal-unban-ips"><form></form><div class="alert"></div></div><input id="selected-ips-input-unban">',
            "pre": BAN_PRE,
            "call": "setupUnbanModal([ban]);",
            "root": "#selected-ips-unban",
        },
    ),
    (
        "bans.js",
        "bans-duration",
        {
            "chunks": [["\n  const setupUpdateDurationModal = ", "\n  };\n"]],
            "html": '<div id="selected-ips-update-duration"></div><div id="modal-update-duration"><div class="alert"></div></div><input id="selected-ips-input-update-duration"><input id="custom-end-date">',
            "pre": BAN_PRE + ' document.getElementById("custom-end-date")._flatpickr = {};',
            "call": "setupUpdateDurationModal([ban]);",
            "root": "#selected-ips-update-duration",
        },
    ),
    (
        "instances.js",
        "instances-delete",
        {
            "chunks": [["\n  const setupDeletionModal = ", "\n  };\n"]],
            "html": '<div id="modal-delete-instances"><div class="alert"></div></div><div id="selected-instances"></div><input id="selected-instances-input">',
            "pre": BAN_PRE,
            "call": "setupDeletionModal([payload]);",
            "root": "#selected-instances",
        },
    ),
    (
        "services.js",
        "services-confirm-list",
        {
            "chunks": [
                ["\n  const typeOf = ", '"online";\n'],
                ["\n  const serviceRows = ", "\n    });\n"],
            ],
            "html": "",
            "pre": SERVICES_PRE,
            "call": "const rows = serviceRows([payload]); $('body').text(rows.map((r) => r.name).join());",
            "root": "body",
        },
    ),
]


@needs_dom
@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.parametrize(("page", "spec"), [(c[0], c[2]) for c in CASES], ids=[c[1] for c in CASES])
def test_name_is_inserted_as_text(tmp_path, page, spec, payload):
    out = run_chunks(tmp_path, page, spec, payload)
    assert out["error"] is None
    assert out["injected"] == 0, "the name was parsed as markup"
    assert payload in out["text"], "the name must be shown verbatim as text"


# the page scripts that build a modal row from a name: no `${...}` of a user-controlled value inside a markup template
USER_VALUES = re.compile(r">\s*\$\{\s*(?:ban\.(?:ip|service|time_remaining)|instance|scopeText|serviceText)\s*\}|^\s*\$\{scopeText\}", re.M)
STATUS_LOOKUP = re.compile(r"""\$\(\s*["']#status-["']\s*\+""")


@pytest.mark.parametrize("page", ["bans.js", "instances.js"])
def test_no_name_is_interpolated_into_modal_markup(page):
    source = (PAGES / page).read_text(encoding="utf-8")
    assert not USER_VALUES.findall(source), "a name is interpolated into a markup template: insert it with .text()"
    assert not STATUS_LOOKUP.findall(source), "a name is concatenated into an #id selector: use document.getElementById"


def test_services_confirm_list_has_no_name_selector():
    source = (PAGES / "services.js").read_text(encoding="utf-8")
    assert "$(`#type-${" not in source, "a service name is built into an #id selector: use document.getElementById"
