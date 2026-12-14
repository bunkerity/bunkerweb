"""FIX-DRY-SAVE: two saves of the wave-28 dry run that ended without a clear message.

* D-05: the New service dialog on /services posts with `fetch`, which follows the route's redirect. The
  refusal of a taken name was flashed on the redirect's target, so the page the fetch loaded (and the
  browser then threw away) consumed it, and the dialog went on to open an empty `/services/new`. The
  dialog now refuses a name the page already knows, and the route answers an XHR with a 409 and the
  message instead of a redirect.
* D-06: a custom config the scheduler cannot apply showed on the page the user acted on as
  "Created ...", and the refusal only on the next page. The loading page now waits (bounded) for the
  scheduler to say how the change ended.

Harness: `test_save_path.env` (D-06) and `test_service_config_page.route_app` (D-05).
"""

import shutil
import subprocess
from pathlib import Path
from time import time
from unittest.mock import Mock

import pytest

from test_save_path import _stored, env as _env
from test_service_config_page import MODULE as SERVICES, route_app as _route_app

# Re-exported under their own names so pytest finds them here (a plain import of a fixture trips F811 at every use).
env = _env
route_app = _route_app

REPO = Path(__file__).resolve().parents[3]
SERVICE_NEW_JS = REPO / "src/ui/app/static/js/pages/service-new.js"

NGINX_REFUSAL = 'bunkerweb - config check failed: nginx: [emerg] unknown directive "x" in /etc/bunkerweb/configs/server-http/a.example.com/bad.conf:1'


# --------------------------------------------------------------------------------------------
# D-06: the loading page waits for the scheduler's verdict
# --------------------------------------------------------------------------------------------
def _saved(env, **metadata):
    """The state right after a save task wrote the config: the task is done, the scheduler has not answered."""
    env.api.get_metadata.return_value = metadata
    env.data.update({"RELOADING": False, "LAST_RELOAD": time() - 3, "CONFIG_CHANGED": True})


def test_the_poll_waits_while_the_scheduler_has_not_answered(env):
    _saved(env, custom_configs_changed=True)

    assert env.module.reloading_state() is True


def test_the_poll_ends_when_the_scheduler_applied_the_change(env):
    _saved(env, custom_configs_changed=False)

    assert env.module.reloading_state() is False


def test_the_poll_ends_when_the_scheduler_refused_the_change(env):
    # A refused config keeps the *_changed flags raised, so only the failover message says it is over.
    _saved(env, custom_configs_changed=True, failover=True, failover_message=NGINX_REFUSAL)

    assert env.module.reloading_state() is False
    assert _stored(env).get("SETTLING_SINCE") is None


def test_a_failover_without_nginx_output_is_not_a_verdict(env):
    _saved(env, custom_configs_changed=True, failover=True, failover_message="  ")

    assert env.module.reloading_state() is True


def test_the_wait_is_bounded_and_the_page_says_the_change_is_still_being_applied(env, monkeypatch):
    _saved(env, custom_configs_changed=True)
    env.data.update({"LAST_RELOAD": time() - 40, "SETTLING_SINCE": time() - 30})
    flash = Mock()
    monkeypatch.setattr(env.module, "flash", flash)

    assert env.module.reloading_state() is False
    flash.assert_called_once()
    message, category = flash.call_args.args[:2]
    assert category == "warning" and "applying" in message.lower(), flash.call_args
    assert _stored(env)["CONFIG_CHANGED"] is True, "the verdict still has to reach the next page"


def test_a_save_that_changed_nothing_does_not_wait(env):
    _saved(env, custom_configs_changed=True)
    env.data["CONFIG_CHANGED"] = False

    assert env.module.reloading_state() is False


# --------------------------------------------------------------------------------------------
# D-05: a taken name in the New service dialog
# --------------------------------------------------------------------------------------------
def _post_new(app, headers=None, name="app.example.com"):
    with app.test_request_context(
        "/services/new", method="POST", data={"csrf_token": "x", "SERVER_NAME": name, "IS_DRAFT": "yes", "USE_TEMPLATE": "low"}, headers=headers or {}
    ):
        return SERVICES.services_service_page.__wrapped__("new")


def test_an_xhr_post_for_a_taken_name_gets_the_refusal_not_a_redirect(route_app):
    app, executor = route_app

    response = _post_new(app, {"X-Requested-With": "XMLHttpRequest"})

    assert not executor.submit.called
    body, status = response  # a `(jsonify(...), 409)` tuple, not a redirect
    assert status == 409
    assert body.get_json()["message"] == "[services.flash.service_already_exists]"


def test_a_form_post_for_a_taken_name_still_goes_back_to_the_form(route_app):
    app, executor = route_app

    response = _post_new(app)

    assert not executor.submit.called
    assert response.status_code == 302 and response.location.endswith("/services/new")


def test_the_wizard_page_hands_the_script_every_taken_name(monkeypatch):
    from flask import Flask

    api = Mock()
    api.get_services.return_value = [{"id": "app.example.com"}, {"id": "www.example.com"}]
    api.get_templates.return_value = {}
    api.get_upstreams.return_value = {"upstreams": []}
    api.get_redirects.return_value = {"redirects": []}
    api.get_certificates.return_value = {"certificates": []}
    rendered = {}
    monkeypatch.setattr(SERVICES, "API_CLIENT", api)
    monkeypatch.setattr(SERVICES, "render_template", lambda template, **context: rendered.update(context) or "")

    with Flask(__name__).test_request_context("/services/new"):
        SERVICES.render_service_new()

    assert rendered["wizard"]["taken"] == ["app.example.com", "www.example.com"]


def _node(body):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed to exercise the server-name check")
    source = SERVICE_NEW_JS.read_text(encoding="utf-8")
    start = source.index("window.bwServiceNameProblem")
    end = source.index("// The wizard itself.")
    script = "const assert = require('node:assert/strict');\nconst window = {};\n"
    script += "const t = (key, fallback, options) => key + (options ? JSON.stringify(options) : '');\n"
    script += source[start:end] + "\nconst check = window.bwServiceNameProblem;\n" + body
    result = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_wizard_refuses_a_name_that_is_already_a_service():
    _node("""
const taken = new Set(['app.example.com']);
assert.equal(check(['app.example.com'], t, taken), 'services.new.error_taken{"name":"app.example.com"}');
assert.equal(check(['new.example.com', 'app.example.com'], t, taken), 'services.new.error_taken{"name":"app.example.com"}');
assert.equal(check(['new.example.com'], t, taken), '');
assert.equal(check(['app.example.com'], t), '', 'no list, no refusal');
""")


def test_the_wizard_reads_the_taken_names_and_shows_a_server_refusal():
    html = (REPO / "src/ui/app/templates/service_new.html").read_text(encoding="utf-8")
    assert 'id="sn-data"' in html
    script = SERVICE_NEW_JS.read_text(encoding="utf-8")
    assert "X-Requested-With" in script and "data.taken" in script and '"stale"' in script
