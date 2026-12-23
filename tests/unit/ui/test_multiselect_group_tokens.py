"""A ``@group`` token in a multiselect setting must survive opening and saving its page."""

import json
import sys
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import ROOT, needs_dom, run_chunks  # noqa: E402

TEMPLATES = ROOT / "src/ui/app/templates"
OPTIONS = [{"id": name, "label": name, "value": name} for name in ("@EU", "FR", "DE")]


@needs_dom
@pytest.mark.parametrize("chips", [False, True])
@pytest.mark.parametrize("value", ["@MyGroup", "@MyGroup FR", "@EU @my-group"])
def test_group_token_survives_page_load(tmp_path, value, chips):
    environment = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    environment.globals.update(_=lambda key, **kwargs: key, setting_text=lambda *args: args[-1])
    html = environment.get_template("models/multiselect_setting.html").render(
        setting="BLACKLIST_COUNTRY",
        setting_data={"id": "country-blacklist", "multiselect": OPTIONS, "separator": " "},
        setting_value=value,
        setting_default="",
        setting_method="api",
        setting_id_prefix="setting-country-",
        setting_id_suffix="",
        disabled=False,
        multiselect_chips=chips,
    )
    spec = {
        "html": html,
        "chunks": [
            ["  const renderMultiselectChips = ", "  // Filter multiselect options"],
            ["  const initMultiselects = (root) => {", "\n  };\n"],
        ],
        # domino has no ``dataset``, which the init marker is written to.
        "pre": "bootstrap.Dropdown = function () {}; bootstrap.Dropdown.getInstance = () => null; bootstrap.Tooltip = function () {}; bootstrap.Tooltip.getInstance = () => null; const escapeAttr = (s) => s; Object.defineProperty(window.Element.prototype, 'dataset', { get() { return (this._d ||= {}); } });",
        "call": 'initMultiselects(document); return $(\'input[type="hidden"][name="BLACKLIST_COUNTRY"]\').val();',
    }
    out = run_chunks(tmp_path, "../components/settings-widgets.js", spec, json.dumps(value))
    assert out["error"] is None
    assert sorted(out["result"].split()) == sorted(value.split())
