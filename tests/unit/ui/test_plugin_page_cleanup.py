"""A plugin page or action must only ever delete what it extracted into the UI scratch dir.

`custom_plugin_page` and `run_action` clean up after themselves with `rmtree`. The guard was a negative
test (`not startswith(EXTERNAL or PRO path)`), so a plugin found on disk under any other root -- every
core plugin -- had its own `ui/` (or its whole directory) deleted by an admin opening the page, or by
any POST to it. Only a directory extracted from the API blob under `TMP_DIR` may be removed.

The route module is loaded the way `test_plugins_upload_invalid_archive.py` does, with the filesystem
roots and `TMP_DIR` pointed at temporary directories, so nothing here needs Docker.
"""

import importlib.util
import sys
from io import BytesIO
from pathlib import Path
from tarfile import TarInfo, open as tar_open
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask

ROUTE_PATH = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "plugins.py"

PRE_RENDER = "def pre_render(**kwargs):\n    return {}\n"
ACTION = "def demo(**kwargs):\n    return {'ok': True}\n"
BROKEN = "def demo(:\n"
TEMPLATE = "<p>demo</p>"


@pytest.fixture(scope="module")
def route_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.DATA = {}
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
    module_name = "app.routes._plugin_page_cleanup_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def env(route_module, tmp_path, monkeypatch):
    """Three empty plugin roots and a scratch dir, all under `tmp_path`, wired into the route module."""
    roots = {name: tmp_path / "plugins" / name for name in ("core", "ext", "pro")}
    for root in roots.values():
        root.mkdir(parents=True)
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    monkeypatch.setattr(route_module, "CORE_PLUGINS_PATH", roots["core"])
    monkeypatch.setattr(route_module, "EXTERNAL_PLUGINS_PATH", roots["ext"])
    monkeypatch.setattr(route_module, "PRO_PLUGINS_PATH", roots["pro"])
    monkeypatch.setattr(route_module, "TMP_DIR", scratch)
    monkeypatch.setattr(route_module, "current_user", SimpleNamespace(admin=True))
    monkeypatch.setattr(route_module, "is_plugin_active", lambda *_a, **_k: True)
    monkeypatch.setattr(route_module, "translated", lambda key, **variables: f"<{key}>", raising=False)
    rendered = []
    monkeypatch.setattr(route_module, "render_template", lambda name, **context: rendered.append((name, context)) or "rendered")
    route_module.BW_CONFIG.get_plugins.return_value = {"demo": {"name": "Demo", "type": "core"}}
    route_module.BW_CONFIG.get_config.return_value = {"USE_METRICS": "yes"}
    route_module.API_CLIENT.get_plugin_page.reset_mock(return_value=True, side_effect=True)

    app = Flask(__name__)
    app.secret_key = "test"
    return SimpleNamespace(module=route_module, roots=roots, scratch=scratch, rendered=rendered, app=app)


def _install(env, root_name, actions, template=TEMPLATE):
    ui = env.roots[root_name] / "demo" / "ui"
    ui.mkdir(parents=True)
    (ui / "actions.py").write_text(actions, encoding="utf-8")
    if template is not None:
        (ui / "template.html").write_text(template, encoding="utf-8")
    return ui


def _page_blob(actions, template=TEMPLATE) -> bytes:
    buf = BytesIO()
    with tar_open(fileobj=buf, mode="w:gz") as tar:
        for name, content in {"ui/actions.py": actions, "ui/template.html": template}.items():
            data = content.encode()
            info = TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, BytesIO(data))
    return buf.getvalue()


def _get_page(env):
    with env.app.test_request_context("/plugins/demo", method="GET"):
        return env.module.custom_plugin_page.__wrapped__("demo")


def _post_action(env):
    with env.app.test_request_context("/plugins/demo", method="POST", json={}):
        return env.module.run_action("demo")


@pytest.mark.parametrize("root_name", ["core", "ext", "pro"])
def test_plugin_page_get_keeps_on_disk_plugin_dir(env, root_name):
    ui = _install(env, root_name, PRE_RENDER)

    _get_page(env)

    assert env.rendered[-1][1]["plugin_page"] == TEMPLATE
    assert (ui / "template.html").is_file()
    assert (ui / "actions.py").is_file()


def test_plugin_page_get_still_removes_the_page_extracted_to_the_scratch_dir(env):
    env.module.API_CLIENT.get_plugin_page.return_value = _page_blob(PRE_RENDER)

    _get_page(env)

    assert env.rendered[-1][1]["plugin_page"] == TEMPLATE
    assert list(env.scratch.iterdir()) == []


@pytest.mark.parametrize("root_name", ["core", "ext", "pro"])
@pytest.mark.parametrize("actions", [ACTION, BROKEN], ids=["runs", "import-fails"])
def test_plugin_action_post_keeps_on_disk_plugin_dir(env, root_name, actions):
    ui = _install(env, root_name, actions)

    _post_action(env)

    assert (ui / "actions.py").is_file()
    assert (ui / "template.html").is_file()


@pytest.mark.parametrize("actions", [ACTION, BROKEN], ids=["runs", "import-fails"])
def test_plugin_action_post_still_removes_the_action_extracted_to_the_scratch_dir(env, actions):
    env.module.API_CLIENT.get_plugin_page.return_value = _page_blob(actions)

    _post_action(env)

    assert list(env.scratch.iterdir()) == []
