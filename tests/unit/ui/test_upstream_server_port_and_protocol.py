"""Upstream editor, design port DB-06: server address and port in two fields, one segmented protocol picker.

The API keeps one ``host`` string per pool member (``10.0.4.17:8080``, ``[2001:db8::1]:443``). The editor shows an address and
a port, so the route joins them on the way in and the page script splits the stored value on the way out; these tests pin that
the pair round-trips to the very string the API holds. The picker has five choices (HTTP, HTTPS, gRPC, gRPCs and the stream
pool the design left out) and maps them onto the model's ``protocol`` plus ``backend_ssl`` pair.

The JS parts run the real functions cut out of ``upstreams.js`` over a ``domino`` document (skipped without node and domino, see
``_ui_js_port34_driver.py``).
"""

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from flask import Flask

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402
from test_attachable_form_patterns import UPSTREAM_DB, _v_flag_hazards  # noqa: E402
from test_ui_upstreams import _server_form  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = (ROOT / "src/ui/app/templates/upstreams.html").read_text(encoding="utf-8")
SCRIPT = (ROOT / "src/ui/app/static/js/pages/upstreams.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def upstreams_route():
    """The route module over a mocked API client (the harness of test_ui_upstreams.py, which cannot be imported as a fixture)."""
    client = Mock()
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = client
    app_utils = ModuleType("app.utils")
    app_utils.flash = Mock()
    app_utils.is_readonly_request = lambda api_readonly: api_readonly
    module_name = "app.routes._upstreams_port_test"
    spec = importlib.util.spec_from_file_location(module_name, ROOT / "src/ui/app/routes/upstreams.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "app.utils": app_utils, module_name: module}):
        spec.loader.exec_module(module)
        yield module, client, app_utils.flash


@pytest.fixture
def route_app(upstreams_route):
    module, client, flash = upstreams_route
    client.reset_mock(return_value=True, side_effect=True)
    flash.reset_mock()
    client.readonly = False
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(module.upstreams)
    return module, client, flash, app


def _split_form(addresses, ports, **overrides):
    form = _server_form(addresses, **overrides)
    form["server_port"] = ports
    return form


# ---------------------------------------------------------------------------------------------------------------- route


@pytest.mark.parametrize(
    "addresses,ports,hosts",
    [
        (["10.0.4.17"], ["8080"], ["10.0.4.17:8080"]),
        (["[2001:db8::1]"], ["443"], ["[2001:db8::1]:443"]),
        (["app.internal"], [""], ["app.internal"]),
        (["10.0.4.17", "[::1]", "api-2.internal"], ["8080", "", " 9000 "], ["10.0.4.17:8080", "[::1]", "api-2.internal:9000"]),
    ],
)
def test_create_joins_the_address_and_the_port_into_one_host(route_app, addresses, ports, hosts):
    module, client, _, app = route_app
    with app.test_request_context("/upstreams/create", method="POST", data=_split_form(addresses, ports) | {"name": "web_pool"}):
        module.upstreams_create.__wrapped__()
    assert [server["host"] for server in client.create_upstream.call_args.kwargs["servers"]] == hosts


def test_update_joins_the_address_and_the_port_too(route_app):
    module, client, _, app = route_app
    data = _split_form(["10.0.4.17", "[2001:db8::1]"], ["8080", "443"]) | {"upstream_id": "up-1"}
    with app.test_request_context("/upstreams/update", method="POST", data=data):
        module.upstreams_update.__wrapped__()
    assert [server["host"] for server in client.update_upstream.call_args.kwargs["servers"]] == ["10.0.4.17:8080", "[2001:db8::1]:443"]


def test_a_combined_host_without_a_port_field_still_goes_through_unchanged(route_app):
    """The Services > Attachments editor and old drafts post one ``host:port`` and no ``server_port``."""
    module, client, _, app = route_app
    with app.test_request_context("/upstreams/create", method="POST", data=_server_form(["10.0.0.1:8080"]) | {"name": "web_pool"}):
        module.upstreams_create.__wrapped__()
    assert client.create_upstream.call_args.kwargs["servers"][0]["host"] == "10.0.0.1:8080"


@pytest.mark.parametrize("port", ["0", "65536", "99999", "abc", "80.5", "-1", "٨٠"])
def test_a_port_that_is_not_1_to_65535_is_refused_before_the_api(route_app, port):
    module, client, flash, app = route_app
    with app.test_request_context("/upstreams/create", method="POST", data=_split_form(["10.0.0.1"], [port]) | {"name": "web_pool"}):
        module.upstreams_create.__wrapped__()
    client.create_upstream.assert_not_called()
    assert "port" in flash.call_args.args[0].lower() and flash.call_args.args[1] == "error"


def test_a_row_with_a_port_but_no_address_is_an_unused_slot(route_app):
    module, client, _, app = route_app
    with app.test_request_context("/upstreams/create", method="POST", data=_split_form(["10.0.0.1", ""], ["8080", "9000"]) | {"name": "web_pool"}):
        module.upstreams_create.__wrapped__()
    assert [server["host"] for server in client.create_upstream.call_args.kwargs["servers"]] == ["10.0.0.1:8080"]


@pytest.mark.parametrize(
    "protocol,backend_ssl,expected",
    [
        ("http", None, ("http", False)),
        ("http", "yes", ("http", True)),
        ("grpc", None, ("grpc", False)),
        ("grpc", "yes", ("grpc", True)),
        ("stream", None, ("stream", False)),
        ("stream", "no", ("stream", False)),
    ],
)
def test_the_protocol_and_backend_ssl_pair_reaches_the_api_as_posted(route_app, protocol, backend_ssl, expected):
    module, client, _, app = route_app
    data = _server_form(["10.0.0.1"]) | {"name": "web_pool", "protocol": protocol}
    if backend_ssl is not None:
        data["backend_ssl"] = backend_ssl
    with app.test_request_context("/upstreams/create", method="POST", data=data):
        module.upstreams_create.__wrapped__()
    payload = client.create_upstream.call_args.kwargs
    assert (payload["protocol"], payload["backend_ssl"]) == expected


def test_the_address_pattern_takes_a_host_and_refuses_a_port(upstreams_route):
    module = upstreams_route[0]
    pattern = module.SERVER_ADDRESS_PATTERN
    for good in ("10.0.4.17", "app.internal", "[2001:db8::1]", "a-b.example", "backend"):
        assert re.fullmatch(pattern, good), good
    for bad in ("10.0.4.17:8080", "[::1]:443", "http://x", "-x", "x y", "x:"):
        assert not re.fullmatch(pattern, bad), bad


def test_the_address_pattern_agrees_with_the_api_rule_for_a_host_without_a_port(upstreams_route):
    pattern = upstreams_route[0].SERVER_ADDRESS_PATTERN
    assert not _v_flag_hazards(pattern), "the browser compiles `pattern` with the v flag and silently skips an invalid one"
    for sample in ("10.0.4.17", "app.internal", "[2001:db8::1]", "[::1]", "a-b.example", "backend", "-x", "x-", "x y", "a_b", "", "[]", "[zz]"):
        assert bool(re.fullmatch(pattern, sample)) == bool(re.fullmatch(UPSTREAM_DB["UPSTREAM_SERVER_RE"], sample)), sample


# -------------------------------------------------------------------------------------------------------------- template


def test_the_editor_row_carries_an_address_and_a_port_field():
    row = TEMPLATE[TEMPLATE.index("macro server_row()") : TEMPLATE.index("endmacro", TEMPLATE.index("macro server_row()"))]
    assert 'name="server_host"' in row and 'name="server_port"' in row
    assert "server_address_pattern" in row and "server_pattern" not in row.replace("server_address_pattern", "")
    head = TEMPLATE[TEMPLATE.index("upstream-server-head") : TEMPLATE.index('id="{{ prefix }}-servers"')]
    assert head.count("<span") == 7, "one heading per column: address, port, weight, max fails, fail timeout, role, actions"


def _render_pool_fields(module):
    """The `pool_fields` macro (and the `server_row` it calls), cut out of the page and rendered with the route's own constants."""
    from jinja2 import Environment, FileSystemLoader

    start = TEMPLATE.index("{% macro server_row()")
    end = TEMPLATE.index("{%- endmacro %}", TEMPLATE.index("{% macro pool_fields(prefix)")) + len("{%- endmacro %}")
    env = Environment(loader=FileSystemLoader(ROOT / "src/ui/app/templates"), autoescape=True)
    env.globals["_"] = lambda key, **_: key
    page = env.from_string('{% from "components/modal.html" import modal_section_head %}' + TEMPLATE[start:end] + "{{ pool_fields('up') }}")
    return page.render(
        protocols=module.PROTOCOLS,
        protocol_choices=module.PROTOCOL_CHOICES,
        methods=module.METHODS,
        name_pattern=module.NAME_PATTERN,
        server_address_pattern=module.SERVER_ADDRESS_PATTERN,
        fail_timeout_pattern=module.FAIL_TIMEOUT_PATTERN,
    )


def test_the_protocol_is_a_segmented_picker_with_the_five_choices(upstreams_route):
    html = _render_pool_fields(upstreams_route[0])
    assert re.findall(r'data-upstream-proto-choice="([^"]+)"', html) == ["http", "https", "grpc", "grpcs", "stream"]
    assert 'role="radiogroup"' in html and html.count('role="radio"') == 5
    assert html.count('aria-checked="true"') == 1 and html.count('tabindex="0"') == 1, "one choice is in the tab order"
    # the two fields the route reads are hidden inputs the picker writes; no select or checkbox is left to disagree with them
    assert re.search(r'<input[^>]*type="hidden"[^>]*name="protocol"[^>]*value="http"', html)
    assert re.search(r'<input[^>]*type="hidden"[^>]*name="backend_ssl"[^>]*value="no"', html)
    assert 'name="protocol"' in html and "<select" in html and not re.search(r'<select[^>]*name="protocol"', html)
    assert 'type="checkbox"' not in html


def test_every_protocol_choice_has_one_tls_note_and_only_the_first_shows(upstreams_route):
    html = _render_pool_fields(upstreams_route[0])
    notes = re.findall(r'<span data-upstream-proto-note="(\w+)"( hidden)?>(upstreams\.tls_state\.\w+)</span>', html)
    assert [(choice, hidden, key) for choice, hidden, key in notes] == [
        ("http", "", "upstreams.tls_state.http"),
        ("https", " hidden", "upstreams.tls_state.https"),
        ("grpc", " hidden", "upstreams.tls_state.grpc"),
        ("grpcs", " hidden", "upstreams.tls_state.grpcs"),
        ("stream", " hidden", "upstreams.tls_state.stream"),
    ]


def test_the_server_row_posts_address_port_and_the_four_other_fields(upstreams_route):
    html = _render_pool_fields(upstreams_route[0])
    names = re.findall(r'<(?:input|select)[^>]*name="(server_\w+)"', html)
    assert names == ["server_host", "server_port", "server_weight", "server_max_fails", "server_fail_timeout", "server_role"]
    assert re.search(r'name="server_port"[^>]*max="65535"|max="65535"[^>]*name="server_port"', html)


def test_the_picker_labels_and_notes_exist_in_the_english_catalog():
    import json

    en = json.loads((ROOT / "src/ui/app/static/locales/en.json").read_text(encoding="utf-8"))["upstreams"]
    for choice in ("http", "https", "grpc", "grpcs", "stream"):
        assert en["protocols"][choice] and en["tls_state"][choice]
    assert en["server_address"] and en["server_port"] and en["server_address_help"] and en["flash"]["port_must_be_valid"]


def test_the_list_filters_and_the_stream_protocol_stay():
    assert 'id="upstreams-protocol-filter"' in TEMPLATE and 'id="upstreams-tls-filter"' in TEMPLATE
    assert "for value in protocols" in TEMPLATE


# ----------------------------------------------------------------------------------------------------------------- script

SPLIT = ["function bwSplitServerHost(", "\n}\n"]
CHOICE = ["function bwUpstreamProtocolChoice(", "\n}\n"]
FIELDS = ["function bwUpstreamChoiceFields(", "\n}\n"]
PICKER = ["function bwWireProtocolPicker(", "\n}\n"]
FILL = ["\n  function fillServerRow(", "\n  }\n"]


@needs_dom
@pytest.mark.parametrize(
    "host,parts",
    [
        ("10.0.4.17:8080", ["10.0.4.17", "8080"]),
        ("[2001:db8::1]:443", ["[2001:db8::1]", "443"]),
        ("[2001:db8::1]", ["[2001:db8::1]", ""]),
        ("app.internal", ["app.internal", ""]),
        ("", ["", ""]),
        ("2001:db8::1", ["2001:db8::1", ""]),  # a bare IPv6 is not a host:port: leave it whole in the address field
    ],
)
def test_the_stored_host_splits_into_address_and_port(tmp_path, host, parts):
    out = run_chunks(tmp_path, "upstreams.js", {"chunks": [SPLIT], "call": "return bwSplitServerHost(payload);"}, payload=host)
    assert out["error"] is None
    assert out["result"] == parts


@needs_dom
def test_the_split_round_trips_to_the_string_the_api_holds(tmp_path):
    """address + ":" + port, exactly as the route joins them, gives back every stored host."""
    hosts = ["10.0.4.17:8080", "[2001:db8::1]:443", "api-1.internal:8443", "app.internal", "[::1]"]
    call = "return JSON.parse(payload).map((host) => { const [a, p] = bwSplitServerHost(host); return p ? a + ':' + p : a; });"
    import json

    out = run_chunks(tmp_path, "upstreams.js", {"chunks": [SPLIT], "call": call}, payload=json.dumps(hosts))
    assert out["error"] is None
    assert out["result"] == hosts


@needs_dom
def test_the_edit_modal_fills_the_two_fields_from_the_stored_host(tmp_path):
    html = """<div class="upstream-server-row"><input name="server_host"><input name="server_port"><input name="server_weight">
<input name="server_max_fails"><input name="server_fail_timeout"><select name="server_role"><option value="primary"></option><option value="backup"></option><option value="down"></option></select></div>"""
    call = """
const row = document.querySelector(".upstream-server-row");
fillServerRow(row, { host: "[2001:db8::1]:443", weight: 3, backup: true });
return ["server_host", "server_port", "server_weight", "server_role"].map((n) => row.querySelector(`[name=${n}]`).value);
"""
    out = run_chunks(tmp_path, "upstreams.js", {"html": html, "chunks": [SPLIT, FILL], "call": call})
    assert out["error"] is None
    assert out["result"] == ["[2001:db8::1]", "443", "3", "backup"]


@needs_dom
@pytest.mark.parametrize(
    "protocol,backend_ssl,choice",
    [
        ("http", False, "http"),
        ("http", True, "https"),
        ("grpc", False, "grpc"),
        ("grpc", True, "grpcs"),
        ("stream", False, "stream"),
        ("stream", True, "stream"),
        (None, False, "http"),
        ("", True, "https"),
    ],
)
def test_protocol_and_backend_ssl_map_to_one_choice_and_back(tmp_path, protocol, backend_ssl, choice):
    import json

    call = "const [p, s] = JSON.parse(payload); const c = bwUpstreamProtocolChoice(p, s); return [c, bwUpstreamChoiceFields(c)];"
    out = run_chunks(tmp_path, "upstreams.js", {"chunks": [CHOICE, FIELDS], "call": call}, payload=json.dumps([protocol, backend_ssl]))
    assert out["error"] is None
    picked, fields = out["result"]
    assert picked == choice
    expected_protocol = {"http": "http", "https": "http", "grpc": "grpc", "grpcs": "grpc", "stream": "stream"}[choice]
    assert fields == {"protocol": expected_protocol, "backendSsl": choice in ("https", "grpcs")}


PICKER_HTML = """<div id="root">
<div role="radiogroup" data-upstream-proto>
  <button type="button" role="radio" data-upstream-proto-choice="http"></button>
  <button type="button" role="radio" data-upstream-proto-choice="https"></button>
  <button type="button" role="radio" data-upstream-proto-choice="grpc"></button>
  <button type="button" role="radio" data-upstream-proto-choice="grpcs"></button>
  <button type="button" role="radio" data-upstream-proto-choice="stream"></button>
</div>
<input type="hidden" name="protocol" value="http"><input type="hidden" name="backend_ssl" value="no">
<p data-upstream-proto-note="http"></p><p data-upstream-proto-note="https" hidden></p><p data-upstream-proto-note="grpc" hidden></p>
<p data-upstream-proto-note="grpcs" hidden></p><p data-upstream-proto-note="stream" hidden></p>
</div>"""

PICKER_STATE = """
const root = document.getElementById("root");
const state = () => ({
  protocol: root.querySelector("[name=protocol]").value,
  ssl: root.querySelector("[name=backend_ssl]").value,
  checked: [...root.querySelectorAll("[role=radio]")].filter((b) => b.getAttribute("aria-checked") === "true").map((b) => b.getAttribute("data-upstream-proto-choice")),
  tabbable: [...root.querySelectorAll("[role=radio]")].filter((b) => b.getAttribute("tabindex") === "0").map((b) => b.getAttribute("data-upstream-proto-choice")),
  notes: [...root.querySelectorAll("[data-upstream-proto-note]")].filter((n) => !n.hidden).map((n) => n.getAttribute("data-upstream-proto-note")),
});
const click = (choice) => root.querySelector(`[data-upstream-proto-choice=${choice}]`).click();
"""


@needs_dom
def test_the_picker_writes_protocol_and_backend_ssl_and_shows_one_note(tmp_path):
    call = """
const seen = [];
root.querySelector("[name=protocol]").addEventListener("change", () => seen.push(state().protocol));
bwWireProtocolPicker(root);
const steps = [state()];
for (const choice of ["https", "grpcs", "grpc", "stream", "http"]) { click(choice); steps.push(state()); }
return { steps, seen };
"""
    out = run_chunks(tmp_path, "upstreams.js", {"html": PICKER_HTML, "chunks": [CHOICE, FIELDS, PICKER], "pre": PICKER_STATE, "call": call})
    assert out["error"] is None
    got = [(s["protocol"], s["ssl"], s["checked"], s["tabbable"], s["notes"]) for s in out["result"]["steps"]]
    assert got == [
        ("http", "no", ["http"], ["http"], ["http"]),
        ("http", "yes", ["https"], ["https"], ["https"]),
        ("grpc", "yes", ["grpcs"], ["grpcs"], ["grpcs"]),
        ("grpc", "no", ["grpc"], ["grpc"], ["grpc"]),
        ("stream", "no", ["stream"], ["stream"], ["stream"]),
        ("http", "no", ["http"], ["http"], ["http"]),
    ]
    # the page's own listener (hide the services a protocol cannot serve) hears the change on the hidden protocol field
    assert out["result"]["seen"] == ["http", "grpc", "grpc", "stream", "http"], "a click that keeps the protocol still tells the page"


@needs_dom
def test_the_picker_reads_a_stored_pool_and_a_restored_draft(tmp_path):
    call = """
root.querySelector("[name=protocol]").value = "grpc";
root.querySelector("[name=backend_ssl]").value = "yes";
const sync = bwWireProtocolPicker(root);
const first = state();
root.querySelector("[name=protocol]").value = "stream";
root.querySelector("[name=backend_ssl]").value = "yes";
sync();
return [first, state()];
"""
    out = run_chunks(tmp_path, "upstreams.js", {"html": PICKER_HTML, "chunks": [CHOICE, FIELDS, PICKER], "pre": PICKER_STATE, "call": call})
    assert out["error"] is None
    first, second = out["result"]
    assert (first["checked"], first["notes"]) == (["grpcs"], ["grpcs"])
    # opening a stored stream pool must not rewrite its backend_ssl: only a click does
    assert (second["checked"], second["notes"], second["ssl"]) == (["stream"], ["stream"], "yes")


@needs_dom
def test_the_picker_moves_with_the_arrow_keys_and_flips_in_a_right_to_left_page(tmp_path):
    call = """
bwWireProtocolPicker(root);
const press = (key) => {
  const target = root.querySelector("[role=radio][tabindex='0']") || root.querySelector("[role=radio]");
  const event = new window.Event("keydown", { bubbles: true, cancelable: true }); // domino has no KeyboardEvent
  event.key = key;
  target.dispatchEvent(event);
  return state().checked[0];
};
const ltr = ["ArrowRight", "ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp", "End", "Home"].map(press);
document.documentElement.dir = "rtl";
const rtl = ["ArrowLeft", "ArrowRight"].map(press);
return { ltr, rtl };
"""
    out = run_chunks(tmp_path, "upstreams.js", {"html": PICKER_HTML, "chunks": [CHOICE, FIELDS, PICKER], "pre": PICKER_STATE, "call": call})
    assert out["error"] is None
    assert out["result"]["ltr"] == ["https", "grpc", "https", "grpc", "https", "stream", "http"]
    assert out["result"]["rtl"] == ["https", "http"]
