"""``POST /plugins/upload`` extracts every archive into a scratch directory of its own.

The scratch directory used to be ``TMP_UI_ROOT/<plugin id>``, emptied and refilled by each request: two requests
carrying the same plugin id shared it, so each could package the other's files (an installed plugin made of two
archives), and the directory stayed on disk after the request.

Router functions are called directly against a ``Mock`` db, as ``test_plugins_toggle.py`` does.
"""

import importlib.util
import sys
import threading
from io import BytesIO
from pathlib import Path
from tarfile import TarInfo, open as tar_open
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[3]


class _Router:
    def __init__(self, **_kwargs):
        pass

    def _passthrough(self, *_args, **_kwargs):
        return lambda function: function

    get = put = post = patch = delete = _passthrough


class _Response:
    def __init__(self, *, status_code, content):
        self.status_code = status_code
        self.content = content


def _load_router():
    names = {
        "fastapi": ModuleType("fastapi"),
        "fastapi.responses": ModuleType("fastapi.responses"),
        "bw_upload": ModuleType("bw_upload"),
        "bw_upload.routers": ModuleType("bw_upload.routers"),
        "bw_upload.auth": ModuleType("bw_upload.auth"),
        "bw_upload.auth.guard": ModuleType("bw_upload.auth.guard"),
        "bw_upload.schemas": ModuleType("bw_upload.schemas"),
        "bw_upload.utils": ModuleType("bw_upload.utils"),
    }
    names["fastapi"].APIRouter = _Router
    names["fastapi"].Depends = lambda dependency: dependency
    names["fastapi"].File = lambda *a, **k: None
    names["fastapi"].Form = lambda *a, **k: None
    names["fastapi"].UploadFile = object
    names["fastapi"].Request = object
    names["fastapi.responses"].JSONResponse = _Response
    for package in ("bw_upload", "bw_upload.routers", "bw_upload.auth"):
        names[package].__path__ = []
    names["bw_upload.auth.guard"].guard = object()
    names["bw_upload.schemas"].PluginEnabledRequest = object
    names["bw_upload.schemas"].UpdateExternalPluginsRequest = object
    names["bw_upload.utils"].get_db = Mock()
    with patch.dict(sys.modules, names):
        path = ROOT / "src" / "api" / "app" / "routers" / "plugins.py"
        spec = importlib.util.spec_from_file_location("bw_upload.routers.plugins", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


ROUTER = _load_router()


def _tar(marker: str) -> bytes:
    files = {"bundle/plugin.json": b'{"id": "demo-plugin", "name": "Demo", "version": "1.0"}', f"bundle/ui/{marker}.html": marker.encode()}
    output = BytesIO()
    with tar_open(fileobj=output, mode="w:gz") as tar:
        for name, content in files.items():
            member = TarInfo(name)
            member.size = len(content)
            tar.addfile(member, BytesIO(content))
    return output.getvalue()


def _zip(marker: str) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("bundle/plugin.json", '{"id": "demo-plugin", "name": "Demo", "version": "1.0"}')
        archive.writestr(f"bundle/ui/{marker}.html", marker)
    return output.getvalue()


def _upload(name: str, data: bytes):
    return SimpleNamespace(filename=name, file=BytesIO(data))


def _names(blob: bytes) -> set:
    with tar_open(fileobj=BytesIO(blob), mode="r:gz") as tar:
        return {member.name for member in tar.getmembers() if member.isfile()}


@pytest.fixture
def env(monkeypatch, tmp_path):
    db = Mock()
    db.get_plugins.side_effect = lambda **kwargs: [] if kwargs.get("_type") == "all" else [{"id": "demo-plugin"}]
    db.update_external_plugins.return_value = ""
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    root = tmp_path / "ui"
    monkeypatch.setattr(ROUTER, "TMP_UI_ROOT", root)
    return SimpleNamespace(db=db, root=root)


@pytest.mark.parametrize("make, name", [(_tar, "plugin.tar.gz"), (_zip, "plugin.zip")])
def test_a_plugin_is_installed_from_its_own_archive(env, make, name):
    response = ROUTER.upload_plugins([_upload(name, make("only"))], "ui", False)

    assert response.status_code == 201, response.content
    item = env.db.update_external_plugins.call_args.args[0][0]
    assert _names(item["data"]) == {"demo-plugin/plugin.json", "demo-plugin/ui/only.html"}


@pytest.mark.parametrize("make, name", [(_tar, "plugin.tar.gz"), (_zip, "plugin.zip")])
def test_two_uploads_of_one_plugin_id_do_not_mix_their_files(env, make, name):
    # Both requests finish unpacking before either packages: a shared directory then holds one of them
    # only, or both. A request that serialises on a lock never reaches the barrier together, so the wait
    # is bounded and its timeout is not an error.
    unpacked = threading.Barrier(2)
    attribute = "_extract_plugin_from_zip" if name.endswith(".zip") else "_extract_plugin_from_tar"
    real_extract = getattr(ROUTER, attribute)

    def extract_then_meet(archive, root, dest):
        real_extract(archive, root, dest)
        try:
            unpacked.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass

    results = {}
    with patch.object(ROUTER, attribute, extract_then_meet):

        def request(marker):
            results[marker] = ROUTER.upload_plugins([_upload(name, make(marker))], "ui", False)

        threads = [threading.Thread(target=request, args=(marker,)) for marker in ("alpha", "bravo")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

    assert {marker: response.status_code for marker, response in results.items()} == {"alpha": 201, "bravo": 201}
    installed = [_names(call.args[0][0]["data"]) for call in env.db.update_external_plugins.call_args_list]
    assert sorted(installed, key=sorted) == [
        {"demo-plugin/plugin.json", "demo-plugin/ui/alpha.html"},
        {"demo-plugin/plugin.json", "demo-plugin/ui/bravo.html"},
    ]


@pytest.mark.parametrize("make, name", [(_tar, "plugin.tar.gz"), (_zip, "plugin.zip")])
def test_nothing_stays_in_the_scratch_root_after_a_request(env, make, name):
    ROUTER.upload_plugins([_upload(name, make("only"))], "ui", False)

    assert list(env.root.iterdir()) == []


def test_nothing_stays_in_the_scratch_root_when_the_database_refuses(env):
    env.db.update_external_plugins.return_value = "refused"

    response = ROUTER.upload_plugins([_upload("plugin.tar.gz", _tar("only"))], "ui", False)

    assert response.status_code == 400
    assert list(env.root.iterdir()) == []


def test_nothing_stays_in_the_scratch_root_when_packaging_raises(env):
    with patch.object(ROUTER, "create_plugin_tar_gz", side_effect=OSError("disk full")):
        response = ROUTER.upload_plugins([_upload("plugin.tar.gz", _tar("only"))], "ui", False)

    assert response.status_code == 400
    assert list(env.root.iterdir()) == []


def test_the_scratch_directory_is_private_to_the_request(env):
    modes = []
    real_extract = ROUTER._extract_plugin_from_tar

    def spy(archive, root, dest):
        modes.append(dest.stat().st_mode & 0o777)
        real_extract(archive, root, dest)

    with patch.object(ROUTER, "_extract_plugin_from_tar", spy):
        ROUTER.upload_plugins([_upload("plugin.tar.gz", _tar("only"))], "ui", False)

    assert modes == [0o700]
