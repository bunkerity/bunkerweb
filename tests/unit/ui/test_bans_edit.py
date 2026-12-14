"""Edit ban (reason + expiration) on /bans.

There is no PATCH for a ban: the Edit dialog posts one update to `/bans/update_duration` with a
`reason` and a duration, and "keep" reuses the time the stored ban has left. A CrowdSec lease is
renewed from its decision, so editing one would turn it into a manual ban: refused.

Route loading follows `test_bans_custom_duration_past_date.py`.
"""

import importlib.util
import re
import sys
from json import dumps
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from flask import Flask, get_flashed_messages

ROOT = Path(__file__).resolve().parents[3]
UI_APP = ROOT / "src" / "ui" / "app"


@pytest.fixture(scope="module")
def bans_route():
    client = Mock()
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = client
    dependencies.BW_CONFIG = None
    dependencies.BW_INSTANCES_UTILS = None
    openpyxl = ModuleType("openpyxl")
    openpyxl.Workbook = Mock()
    openpyxl_styles = ModuleType("openpyxl.styles")
    openpyxl_styles.Font = Mock()
    openpyxl_styles.PatternFill = Mock()
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()

    module_name = "app.routes._bans_edit_test"
    spec = importlib.util.spec_from_file_location(module_name, UI_APP / "routes" / "bans.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {
        "app.dependencies": dependencies,
        "openpyxl": openpyxl,
        "openpyxl.styles": openpyxl_styles,
        "qrcode": qrcode,
        "qrcode.main": qrcode_main,
        module_name: module,
    }
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def route_app(bans_route, monkeypatch):
    monkeypatch.setattr(bans_route, "is_readonly_request", lambda api_readonly: api_readonly)
    monkeypatch.setattr(bans_route, "translated", lambda key, **variables: None)
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(bans_route.bans)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return bans_route, app


def _edit(module, app, stored, update):
    module.API_CLIENT.readonly = False
    module.API_CLIENT.get_bans.return_value = stored
    module.API_CLIENT.ban.reset_mock()
    with app.test_request_context("/bans/update_duration", method="POST", data={"selection_mode": "explicit", "updates": dumps([update])}):
        module.bans_update_duration.__wrapped__()
        return get_flashed_messages(with_categories=True)


def _stored(**overrides):
    return {"ip": "1.2.3.4", "ban_scope": "global", "service": "unknown", "reason": "ui", "exp": 1800, "permanent": False, "reason_data": {}, **overrides}


def test_a_new_reason_keeps_the_time_the_ban_has_left(route_app):
    module, app = route_app

    _edit(module, app, [_stored()], {"ip": "1.2.3.4", "ban_scope": "global", "service": None, "duration": "keep", "reason": "  scanner  "})

    module.API_CLIENT.ban.assert_called_once()
    (payload,), _ = module.API_CLIENT.ban.call_args
    assert payload == [{"ip": "1.2.3.4", "exp": 1800, "reason": "scanner"}]


def test_keeping_a_permanent_ban_keeps_it_permanent(route_app):
    module, app = route_app

    _edit(module, app, [_stored(exp=0, permanent=True)], {"ip": "1.2.3.4", "ban_scope": "global", "duration": "keep", "reason": "x"})

    (payload,), _ = module.API_CLIENT.ban.call_args
    assert payload[0]["exp"] == 0


def test_a_new_duration_keeps_the_new_reason(route_app):
    module, app = route_app

    _edit(module, app, [_stored()], {"ip": "1.2.3.4", "ban_scope": "global", "duration": "24h", "reason": "manual"})

    (payload,), _ = module.API_CLIENT.ban.call_args
    assert payload[0] == {"ip": "1.2.3.4", "exp": 86400, "reason": "manual"}


@pytest.mark.parametrize("stored", [[], [_stored(exp=0, permanent=False)]], ids=["gone", "expired-since-load"])
def test_keep_on_a_ban_that_is_not_active_is_refused_not_made_permanent(route_app, stored):
    module, app = route_app

    messages = _edit(module, app, stored, {"ip": "1.2.3.4", "ban_scope": "global", "duration": "keep", "reason": "x"})

    module.API_CLIENT.ban.assert_not_called()
    assert messages and messages[0][0] == "error"


def test_a_crowdsec_lease_cannot_be_edited(route_app):
    module, app = route_app
    lease = _stored(reason="crowdsec", reason_data={"lease": True, "lease_id": "abc"})

    messages = _edit(module, app, [lease], {"ip": "1.2.3.4", "ban_scope": "global", "duration": "24h", "reason": "mine now"})

    module.API_CLIENT.ban.assert_not_called()
    assert messages and messages[0][0] == "error"


def test_the_row_offers_no_edit_on_a_lease_and_the_dialog_posts_to_update_duration():
    script = (UI_APP / "static" / "js" / "pages" / "bans.js").read_text(encoding="utf-8")
    template = (UI_APP / "templates" / "bans.html").read_text(encoding="utf-8")

    assert re.search(r'row\.kind === "crowdsec_lease"\s*\?\s*""\s*:\s*`<button type="button"\s+class="icon-btn edit-ban-single', script)
    modal = template.split('id="modal-edit-ban"', 1)[1]
    assert '/update_duration" method="POST"' in modal.split("</form>", 1)[0]
    assert '<option value="keep" selected>' in modal
