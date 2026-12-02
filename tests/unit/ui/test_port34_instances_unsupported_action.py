"""Dev 621a0c345 on 1.7: `/instances/<action>` refuses an action outside ping, reload, stop and delete with a 404.

The route took any word in the path. An unsupported one (`restart`, `start`, ...) went past the gates, was
looked up in the per-action message tables (a KeyError, so a 500) or reached the instance, instead of being
refused before anything is touched.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask

ROUTE_PATH = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "instances.py"


class _Data(dict):
    load_from_file = Mock()


@pytest.fixture
def route_app(monkeypatch):
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock(readonly=False)
    dependencies.BW_CONFIG = Mock()
    dependencies.BW_INSTANCES_UTILS = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DATA = _Data()
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()

    module_name = "app.routes._instances_unsupported_action_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}):
        spec.loader.exec_module(module)
        module.submit_config_task = dependencies.CONFIG_TASKS_EXECUTOR.submit

        monkeypatch.setattr(module, "verify_data_in_form", lambda **_kwargs: True)
        from_hostname = Mock(return_value=SimpleNamespace(ping=Mock(return_value="pong")))
        monkeypatch.setattr(module.Instance, "from_hostname", from_hostname)
        module.API_CLIENT.get_instances.return_value = [{"hostname": "bw-1", "method": "ui"}]

        app = Flask(__name__)
        app.secret_key = "test"  # nosec B105 - unit test
        app.add_url_rule("/instances/<string:action>", view_func=module.instances_action.__wrapped__, methods=["POST"])
        app.add_url_rule("/instances", endpoint="instances.instances_page", view_func=lambda: "instances")
        app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "loading")
        app.module = module
        app.from_hostname = from_hostname
        yield app


@pytest.mark.parametrize("action", ["restart", "start", "bans", "reports", "metrics_redis"])
def test_an_unsupported_instance_action_is_a_404_and_runs_nothing(route_app, action):
    with patch("app.utils.current_user", SimpleNamespace(list_permissions=["read", "write"])), route_app.test_client() as client:
        response = client.post(f"/instances/{action}", data={"instances": "bw-1"})

    assert response.status_code == 404
    route_app.from_hostname.assert_not_called()
    assert not route_app.module.submit_config_task.called
    assert not route_app.module.API_CLIENT.delete_instances.called


def test_ping_still_answers(route_app):
    with patch("app.utils.current_user", SimpleNamespace(list_permissions=["read"])), route_app.test_client() as client:
        response = client.post("/instances/ping", data={"instances": "bw-1"})

    assert response.status_code == 200
    assert response.get_json() == {"succeed": ["bw-1"], "failed": []}
