"""Jobs table and history must display identifiers as literal text."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

MARKER = "<b>x</b>"


@needs_dom
def test_plugin_chip_is_text(tmp_path):
    spec = {
        "chunks": [["const jobs_config = ", "\n  };"]],
        "pre": "const layout = {}, DataTable = {render: {select: () => null}};",
        "call": """
            const {render} = jobs_config.dataTableOptions.columnDefs.find(c => c.targets === 3);
            $("body").html(render(payload, "display"));
            return ["filter", "sort", "type"].map(type => render(payload, type));
        """,
        "root": ".plugin-chip",
    }
    out = run_chunks(tmp_path, "jobs.js", spec, MARKER)
    assert out["error"] is None
    assert out["text"] == MARKER
    assert out["result"] == [MARKER] * 3


@needs_dom
@pytest.mark.parametrize("field", ["job", "plugin"])
def test_history_identifiers_are_text(tmp_path, field):
    spec = {
        "chunks": [['$(document).on("click", ".show-history"', "\n  });"]],
        "html": '<button class="show-history"></button><div id="modal-job-history"><div class="modal-title"></div><div class="modal-body"></div></div>',
        "pre": f'const field = "{field}";',
        "call": """
            const job = field === "job" ? payload : "backup";
            const plugin = field === "plugin" ? payload : "core";
            $("<div>").attr("id", `job-${job}-${plugin}-history`).text("history").appendTo("body");
            $(".show-history").attr("data-job", job).attr("data-plugin", plugin).trigger("click");
            return $(".modal-body").text();
        """,
        "root": ".modal-title",
    }
    out = run_chunks(tmp_path, "jobs.js", spec, MARKER)
    assert out["error"] is None
    assert MARKER in out["text"]
    assert out["result"] == "history"
