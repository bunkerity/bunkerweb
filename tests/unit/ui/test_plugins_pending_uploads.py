"""Dev e625a471b on 1.7: pending plugin uploads survive page reads and belong to one administrator.

Three defects of the shared `TMP_DIR/ui` staging folder:

* opening `/plugins` or a plugin page emptied it (`rmtree`), taking another administrator's pending
  upload and another request's extracted page or action with it;
* `/plugins/refresh` consumed every pending file, whoever uploaded it;
* an upload was extracted and packaged under `file.split(".")[0]`, so `release-1.8.zip` and
  `release-1.9.zip` shared one folder and the second plugin overwrote the first.
"""

import importlib.util
import json
import sys
import tarfile
import zipfile
from io import BytesIO
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest
from flask import Flask, session

ROUTE_PATH = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "plugins.py"
PLUGIN_JSON = {"id": "myplugin", "name": "Plug", "description": "d", "version": "1.0", "stream": "no", "settings": {}}


@pytest.fixture(scope="module")
def route_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.DATA = MagicMock()
    dependencies.BW_CONFIG = Mock()
    dependencies.BW_INSTANCES_UTILS = Mock()
    dependencies.LOGGER = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DB = Mock()
    dependencies.PLUGIN_API = Mock()
    dependencies.CORE_PLUGINS_PATH = Path("/nonexistent/_core")
    dependencies.EXTERNAL_PLUGINS_PATH = Path("/nonexistent/_ext")
    dependencies.PRO_PLUGINS_PATH = Path("/nonexistent/_pro")
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    module_name = "app.routes._plugins_pending_uploads_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def env(route_module, tmp_path, monkeypatch):
    user = SimpleNamespace(admin=True, get_id=lambda: "alice")
    tasks = []
    (tmp_path / "ui").mkdir()  # what a first visit to /plugins used to create
    monkeypatch.setattr(route_module, "TMP_DIR", tmp_path)
    monkeypatch.setattr(route_module, "current_user", user)
    monkeypatch.setattr(route_module, "translated", lambda key, **variables: "", raising=False)
    monkeypatch.setattr(route_module, "wait_applying", lambda *a, **k: None)
    monkeypatch.setattr(route_module, "submit_config_task", tasks.append)
    monkeypatch.setattr(route_module, "flash_from_task", lambda data, flash: None)
    monkeypatch.setattr(route_module, "DATA", MagicMock())
    monkeypatch.setattr(route_module, "render_template", lambda name, **context: "rendered")
    monkeypatch.setattr(route_module, "BW_CONFIG", Mock(get_plugins=Mock(return_value={})))
    client = route_module.API_CLIENT
    client.reset_mock(return_value=True, side_effect=True)
    client.readonly = False
    client.upload_plugins.return_value = {"created": [], "errors": []}
    client.get_plugin_page.return_value = None
    app = Flask(__name__)
    app.secret_key = "test"
    app.add_url_rule("/loading", "loading", lambda: "")
    app.add_url_rule("/plugins", "plugins.plugins_page", lambda: "")
    return SimpleNamespace(module=route_module, tmp=tmp_path, user=user, tasks=tasks, client=client, app=app)


def _zip(files):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _as(env, login, session_id="s1"):
    env.user.get_id = lambda: login
    return session_id


def _upload(env, name, payload, login="alice"):
    session_id = _as(env, login)
    with env.app.test_request_context("/plugins/upload", method="POST", data={"file": (BytesIO(payload), name)}, content_type="multipart/form-data"):
        session["session_id"] = session_id
        return env.module.upload_plugin.__wrapped__()


def _refresh(env, login="alice"):
    session_id = _as(env, login)
    with env.app.test_request_context("/plugins/refresh", method="POST", data={"csrf_token": "x"}):
        session["session_id"] = session_id
        env.module.plugins_refresh.__wrapped__()
    while env.tasks:
        env.tasks.pop()()


def _stored(env):
    """(archive root, plugin id) of every plugin handed to the API."""
    stored = []
    for call in env.client.upload_plugins.call_args_list:
        for _field, (_name, data, _mime) in call.args[0]:
            with tarfile.open(fileobj=BytesIO(data.getvalue())) as packed:
                roots = {member.split("/")[0] for member in packed.getnames()}
                (root,) = roots
                stored.append((root, json.loads(packed.extractfile(f"{root}/plugin.json").read())["id"]))
    return sorted(stored)


def test_reading_plugin_pages_preserves_pending_uploads_and_other_requests(env):
    root = env.tmp / "ui"
    pending = root / "pending.zip"
    in_use = root / "page" / "other-request" / "template.html"
    for path in (pending, in_use):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("pending")

    with env.app.test_request_context("/plugins", method="GET"):
        env.module.plugins_page.__wrapped__()
    with env.app.test_request_context("/plugins/missing", method="GET"):
        env.module.custom_plugin_page.__wrapped__("missing")

    assert pending.read_text() == "pending"
    assert in_use.read_text() == "pending"


def test_one_admin_cannot_refresh_another_admins_pending_upload(env):
    assert _upload(env, "demo.zip", _zip({"plugin.json": json.dumps(PLUGIN_JSON)}), login="alice")[1] == 201

    _refresh(env, login="bob")
    env.client.upload_plugins.assert_not_called()

    _refresh(env, login="alice")
    assert _stored(env) == [("myplugin", "myplugin")]


def test_a_versioned_upload_is_packaged_under_its_declared_id(env):
    payload = _zip({"plugin.json": json.dumps(PLUGIN_JSON), "myplugin.lua": "return {}"})
    assert _upload(env, "release-1.9.zip", payload)[1] == 201

    _refresh(env)

    assert _stored(env) == [("myplugin", "myplugin")]
    assert not [path for path in env.tmp.rglob("*") if path.is_file()]


def test_versioned_uploads_sharing_a_name_stem_stay_separate_plugins(env):
    for version, plugin_id in (("1.8", "plug-one"), ("1.9", "plug-two")):
        assert _upload(env, f"release-{version}.zip", _zip({"plugin.json": json.dumps(PLUGIN_JSON | {"id": plugin_id})}))[1] == 201

    _refresh(env)

    assert _stored(env) == [("plug-one", "plug-one"), ("plug-two", "plug-two")]
