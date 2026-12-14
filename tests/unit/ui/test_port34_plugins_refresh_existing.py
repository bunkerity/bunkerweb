"""Dev 6f1a59575 on 1.7: `/plugins/refresh` stores only the uploaded plugins that do not exist yet.

The task dropped each already-installed plugin from `new_plugins` through `new_plugins_ids.index(...)` but never
shrank the ids list, so after the first deletion the two lists no longer lined up: a later duplicate removed
the wrong plugin, and a brand-new plugin was refused while an existing one was uploaded over.
"""

import importlib.util
import json
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest
from flask import Flask

ROUTE_PATH = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "plugins.py"
PLUGIN_JSON = {"id": "plug-a", "name": "Plug", "description": "d", "version": "1.0", "stream": "no", "settings": {}}


@pytest.fixture(scope="module")
def route_module():
    client = Mock()
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = client
    dependencies.DATA = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.BW_INSTANCES_UTILS = Mock()
    dependencies.LOGGER = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DB = Mock()
    dependencies.PLUGIN_API = Mock()
    dependencies.CORE_PLUGINS_PATH = Path("/tmp/_core")
    dependencies.EXTERNAL_PLUGINS_PATH = Path("/tmp/_ext")
    dependencies.PRO_PLUGINS_PATH = Path("/tmp/_pro")
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    module_name = "app.routes._plugins_refresh_existing_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
        yield module, client


def _zip(plugin_id):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("plugin.json", json.dumps(PLUGIN_JSON | {"id": plugin_id}))
    return buffer.getvalue()


@pytest.mark.parametrize("stored", [["plug-a", "plug-b"], ["plug-b", "plug-a"], ["plug-b", "plug-c"], ["plug-c", "plug-a"], ["plug-c", "plug-b"]])
def test_refresh_stores_only_the_plugins_that_do_not_exist_yet(route_module, monkeypatch, tmp_path, stored):
    module, client = route_module
    client.reset_mock(return_value=True, side_effect=True)
    client.readonly = False
    client.upload_plugins.return_value = {"created": [], "errors": []}
    uploaded = {"plug-a", "plug-b", "plug-c"}
    flashed = []
    tasks = []
    monkeypatch.setattr(module, "current_user", SimpleNamespace(admin=True, get_id=lambda: "admin"))
    monkeypatch.setattr(module, "TMP_DIR", tmp_path)
    monkeypatch.setattr(module, "translated", lambda key, **variables: "", raising=False)
    monkeypatch.setattr(module, "wait_applying", lambda *a, **k: None)
    monkeypatch.setattr(module, "submit_config_task", tasks.append)
    monkeypatch.setattr(module, "flash_from_task", lambda data, flash: flashed.append(flash["content"]))
    monkeypatch.setattr(module, "DATA", MagicMock())
    monkeypatch.setattr(module, "BW_CONFIG", Mock(get_plugins=Mock(return_value={plugin_id: {} for plugin_id in stored})))
    app = Flask(__name__)
    app.secret_key = "test"
    app.add_url_rule("/loading", "loading", lambda: "")
    app.add_url_rule("/plugins", "plugins.plugins_page", lambda: "")

    with app.test_request_context("/plugins/upload"):
        staging = module._pending_upload_dir()
    staging.mkdir(parents=True)
    for plugin_id in sorted(uploaded):
        (staging / f"{plugin_id}.zip").write_bytes(_zip(plugin_id))

    with app.test_request_context("/plugins/refresh", method="POST", data={"csrf_token": "x"}):
        module.plugins_refresh.__wrapped__()
    assert len(tasks) == 1, flashed
    tasks[0]()

    sent = sorted(Path(entry[1][0]).name.removesuffix(".tar.gz") for entry in client.upload_plugins.call_args.args[0])
    assert sent == sorted(uploaded - set(stored))
    assert all(f"Plugin {plugin_id} already exists" in flashed for plugin_id in stored)
