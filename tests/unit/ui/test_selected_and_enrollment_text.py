"""Bulk confirmation values and copied enrollment arguments must round-trip literally."""

import shlex
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import COMPONENTS, needs_dom, run_chunks  # noqa: E402


@needs_dom
@pytest.mark.parametrize("columns", [False, True])
def test_selected_service_matches_hidden_value(tmp_path, columns):
    name = "a<img>b&amp;c"
    spec = {
        "html": '<div data-selected-host><input type="hidden" data-selected-input></div>',
        "chunks": [["  const typeOf = ", '"online";'], ["  const serviceRows = ", "\n    });\n"]],
        "pre": """
            const selectedServices = new Map([[payload, "draft"]]), idFor = n => n;
            const renderType = () => "<span>Draft</span>";
            const Event = window.Event;
            class DOMParser {
                parseFromString(s) {
                    const body = document.createElement("div");
                    body.innerHTML = s;
                    return {body};
                }
            }
            const proto = window.Element.prototype;
            if (!proto.append) proto.append = function(node) { this.appendChild(node); };
            if (!document.body.dataset) Object.defineProperty(proto, "dataset", {
                get() { return this._data ||= {}; }
            });
        """
        + (COMPONENTS / "selected-list.js").read_text(),
        "call": (
            'window.BWSelectedList.render("div", serviceRows([payload]), {idKey:"name", hiddenMode:"csv", columns:[{key:"name"},{key:"type"}]});'
            if columns
            else 'window.BWSelectedList.render("div", [{id:payload}], {hiddenMode:"csv"});'
        )
        + 'return $("input").val();',
    }
    out = run_chunks(tmp_path, "services.js", spec, name)
    assert out["error"] is None
    assert out["injected"] == 0
    assert out["result"] == name
    assert out["text"] == name + ("Draft" if columns else "")


@needs_dom
@pytest.mark.parametrize("target", ["docker", "linux"])
def test_enrollment_shell_arguments(tmp_path, target):
    name = "team's test 50%"
    spec = {
        "html": '<textarea id="enroll-docker"></textarea><textarea id="enroll-linux"></textarea>',
        "chunks": [['        const code = data.code || "";', '        $("#modal-enroll-instance").modal("show");']],
        "pre": 'const data = {code:"sample"}, instance = payload; $.fn.modal = () => {};',
        "call": 'return [$("#enroll-docker").val(), $("#enroll-linux").val()];',
    }
    out = run_chunks(tmp_path, "instances.js", spec, name)
    assert out["error"] is None
    docker, linux = out["result"]
    hostname = "INSTANCE_ENROLLMENT_HOSTNAME=" + name
    if target == "docker":
        assert hostname in shlex.split(docker)
        return
    assert shlex.split(linux.split(" >> ")[0]) == ["printf", "%s\\n", "API_URL=<control-plane-api-url>", hostname, "INSTANCE_ENROLLMENT_CODE=sample"]
