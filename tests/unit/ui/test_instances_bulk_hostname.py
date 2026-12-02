"""Bulk actions on the Instances page must submit the instance hostname, and nothing else.

The hostname cell also holds the enrollment and TLS badges, so reading the cell text sent
``web-1.example.com Enrolled Pinned`` for an enrolled, pinned instance. Every row's action buttons carry the
hostname in ``data-instance``: that is the value to read. The delete modal then looks the status badge up by the
element id the template renders, ``status-<hostname>``, dots included.

The functions are cut out of ``instances.js`` and run with the vendored jQuery over a ``domino`` document
(``BW_TEST_DOMINO``); skipped when node or ``domino`` is absent.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

HOSTNAME = "web-1.example.com"

ROW = (
    "<tr><td></td><td></td>"
    f'<td>{HOSTNAME} <span class="badge">Enrolled</span> <span class="badge">Pinned</span></td>'
    "<td>web</td><td>ui</td><td></td>"
    f'<td class="actions-col"><button class="ping-instance" data-instance="{HOSTNAME}"></button></td></tr>'
)

SPEC = {
    "chunks": [
        ["\n  // Function to get selected instance hostnames\n", "\n    return instances;\n  };\n"],
        ["\n  const setupDeletionModal = ", "\n  };\n"],
    ],
    "html": (
        f'<table id="instances"><tbody>{ROW}</tbody></table>'
        '<div id="modal-delete-instances"><div class="alert"></div></div><div id="selected-instances"></div>'
        '<input id="selected-instances-input">'
        # the id the template renders for the hostname: dots kept
        f'<span id="status-{HOSTNAME}" class="status-chip">Up</span>'
    ),
    # a DataTable whose only selected row is the one in the page
    "pre": (
        "$.fn.dataTable = { isDataTable: () => true };"
        '$.fn.DataTable = function () { return { rows: () => ({ nodes: () => ({ to$: () => $("#instances tbody tr") }) }) }; };'
    ),
    "call": "const selected = getSelectedInstances(); setupDeletionModal(selected); "
    'return { selected, input: $("#selected-instances-input").val(), status: $("#selected-instances .status-chip").length };',
    "root": "#selected-instances",
}


@needs_dom
def test_bulk_actions_read_the_hostname_from_data_instance(tmp_path):
    out = run_chunks(tmp_path, "instances.js", SPEC)
    assert out["error"] is None
    assert out["result"]["selected"] == [HOSTNAME], "the badges of an enrolled, pinned row leaked into the hostname"
    assert out["result"]["input"] == HOSTNAME


@needs_dom
def test_the_delete_modal_finds_the_status_of_a_hostname_with_dots(tmp_path):
    out = run_chunks(tmp_path, "instances.js", SPEC)
    assert out["error"] is None
    assert out["result"]["status"] == 1, "the status badge element id keeps the dots; the lookup must too"
