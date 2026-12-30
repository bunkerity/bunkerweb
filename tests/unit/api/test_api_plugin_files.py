"""The API's own copy of the PRO/external plugins, and the loader that mounts their routers from it.

Real ``Database`` rows and real plugin archives: what is checked is that a stored plugin is served, an altered, foreign or
untrusted one is not, and a removed one is gone from the next generation.
"""

import importlib.util
import runpy
import sys
from errno import EIO, ENOSPC
from hashlib import sha256
from io import BytesIO
from json import dumps
from pathlib import Path
from tarfile import TarFile, TarInfo, open as tar_open
from time import monotonic, sleep
from types import ModuleType
from unittest.mock import MagicMock, Mock

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

import plugin_extensions  # type: ignore
from common_utils import create_plugin_tar_gz  # type: ignore
from fixtures.seed import make_external_plugin, seed_minimal

API_APP = Path(__file__).resolve().parents[3] / "src" / "api" / "app"
ROUTER = """from fastapi import APIRouter

router = APIRouter()


@router.get("/hello")
def hello():
    return {"version": %r}
"""


def _guard(authorization: str = Header(default="")):
    if authorization != "Bearer token":
        raise HTTPException(status_code=401)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def api(monkeypatch, tmp_path):
    """``plugin_files`` and ``plugin_loader`` under a stub package, with a bearer check as the guard."""
    before = set(sys.modules)
    # _serve() empties every bw_ext_* entry to act as a new worker. Those of earlier tests are put back afterwards: their
    # tables stay on Base.metadata, so a second import of the same models is refused.
    earlier = {name: module for name, module in sys.modules.items() if name.startswith("bw_ext_")}
    for name in ("bw_pf", "bw_pf.routers", "bw_pf.auth", "bw_pf.auth.guard", "bw_pf.rate_limit", "bw_pf.utils"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
        sys.modules[name].__path__ = []
    sys.modules["bw_pf.auth.guard"].guard = _guard
    sys.modules["bw_pf.rate_limit"].limiter_dep_dynamic = lambda: __import__("fastapi").Depends(lambda: None)
    sys.modules["bw_pf.utils"].LOGGER = Mock()
    files = _load("bw_pf.plugin_files", API_APP / "plugin_files.py")
    sys.modules["bw_pf"].plugin_files = files
    loader = _load("bw_pf.routers.plugin_loader", API_APP / "routers" / "plugin_loader.py")
    monkeypatch.setattr(plugin_extensions, "CORE_PLUGINS_PATH", str(tmp_path / "no-core"))
    monkeypatch.setattr(files, "CORE_PLUGINS_PATH", str(tmp_path / "no-core"))
    monkeypatch.setattr(files.use_current, "__defaults__", (tmp_path / "files",))
    monkeypatch.delenv("PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL", raising=False)

    yield Mock(files=files, loader=loader, base=tmp_path / "files", logger=Mock(), sources=tmp_path / "sources")

    plugin_extensions.set_extension_roots(None)
    for name in set(sys.modules) - before:
        if name.startswith(("bw_ext_", "bw_pf")):
            del sys.modules[name]
    sys.modules.update(earlier)


def _archive(api, plugin_id, version="1", *, manifest_id=None, extensions=True):
    folder = api.sources / f"{plugin_id}-{version}" / plugin_id
    (folder / "api").mkdir(parents=True)
    manifest = {"id": manifest_id or plugin_id, "name": plugin_id, "version": version, "settings": {}}
    if extensions:
        manifest["extensions"] = {"api": {"module": "api/router.py"}}
    (folder / "plugin.json").write_text(dumps(manifest), encoding="utf-8")
    (folder / "api" / "router.py").write_text(ROUTER % version, encoding="utf-8")
    # A mode that extraction would change on its own: the checksum of the gate covers modes
    (folder / "api" / "router.py").chmod(0o440)
    return create_plugin_tar_gz(folder, arc_root=plugin_id).getvalue()


def _store(db, plugins, plugin_type="pro"):
    rows = [make_external_plugin(plugin_id, data=data, checksum=sha256(data).hexdigest()) | {"name": plugin_id} for plugin_id, data in plugins.items()]
    assert db.update_external_plugins(rows, _type=plugin_type) == ""


def _serve(api, db, monkeypatch):
    """What a new worker does: publish (the master), then build the app and load the routers."""
    api.files.publish(db, api.logger, api.base)
    sys.modules["bw_pf.utils"].get_db = lambda log=True: db
    for name in [name for name in sys.modules if name.startswith("bw_ext_")]:
        del sys.modules[name]
    app = FastAPI()
    api.loader.discover_plugin_routers(app)
    return TestClient(app)


def _get(client, plugin_id, token="Bearer token"):
    return client.get(f"/{plugin_id}/hello", headers={"Authorization": token})


def _watch_twice(api, db, monkeypatch, *, after_backoff=False):
    """Run two polls synchronously. Keep the real shared reload marker and never signal a process."""
    with monkeypatch.context() as patch:
        sent = Mock()
        if after_backoff:
            patch.setattr(api.files, "time", Mock(return_value=api.files.time() + api.files.RETRY_SECONDS + 1))
        patch.setattr(api.files, "kill", sent)
        patch.setattr(api.files, "getppid", api.files.getpid)
        patch.setattr(api.files, "Thread", lambda target, **kw: Mock(start=target))
        patch.setattr(api.files, "Event", lambda: Mock(wait=Mock(side_effect=[False, False, True])))
        assert api.files.start_watcher(lambda log: db, api.logger, api.base) is not None
        api.logger.debug.assert_not_called()
        return sent.call_count


def test_one_failed_checksum_read_requests_recovery_without_a_second_lookup(api, db, monkeypatch):
    seed_minimal(db)
    _store(db, {"sample": _archive(api, "sample")})
    checksum = plugin_extensions._stored_plugin_checksum(db, "sample")
    lookup = Mock(side_effect=[OSError(EIO, "database unavailable"), checksum])
    monkeypatch.setattr(plugin_extensions, "_stored_plugin_checksum", lookup)

    assert _get(_serve(api, db, monkeypatch), "sample").status_code == 404
    assert _watch_twice(api, db, monkeypatch) == 1
    lookup.assert_called_once_with(db, "sample")
    assert _get(_serve(api, db, monkeypatch), "sample").status_code == 200
    assert _watch_twice(api, db, monkeypatch, after_backoff=True) == 0


def _fail_manifest_read(monkeypatch):
    read = Path.read_text

    def read_manifest(path, **kwargs):
        if path.name == "plugin.json":
            raise OSError(EIO, "I/O error")
        return read(path, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_manifest)


@pytest.mark.parametrize("failure", ["chmod", "tar", "manifest"])
def test_transient_extraction_failure_retries_without_a_database_change(api, db, monkeypatch, failure):
    seed_minimal(db)
    _store(db, {"sample": _archive(api, "sample")})
    with monkeypatch.context() as patch:
        if failure == "chmod":
            patch.setattr(api.files, "chmod", Mock(side_effect=OSError(EIO, "I/O error")))
        elif failure == "tar":
            # safe_tar_extractall wraps a member write failure in ValueError.
            patch.setattr(TarFile, "extract", Mock(side_effect=OSError(ENOSPC, "disk full")))
        else:
            _fail_manifest_read(patch)
        assert _get(_serve(api, db, monkeypatch), "sample").status_code == 404

    assert api.files.current(api.base)["fingerprint"] == ""
    assert _watch_twice(api, db, monkeypatch) == 1
    assert _get(_serve(api, db, monkeypatch), "sample").status_code == 200
    assert _watch_twice(api, db, monkeypatch, after_backoff=True) == 0


@pytest.mark.parametrize("failure", ["current", "directory", "manifest", "import"])
def test_worker_file_read_failure_requests_recovery(api, db, monkeypatch, failure):
    seed_minimal(db)
    _store(db, {"sample": _archive(api, "sample")})
    api.files.publish(db, api.logger, api.base)
    monkeypatch.setattr(sys.modules["bw_pf.utils"], "get_db", lambda log: db, raising=False)
    if failure == "current":
        monkeypatch.setattr(api.files, "current", lambda base: None)
    elif failure == "directory":
        generation = api.base / api.files.current(api.base)["generation"]
        generation.rename(api.base / "unavailable")
    elif failure == "manifest":
        _fail_manifest_read(monkeypatch)
    else:
        monkeypatch.setattr(plugin_extensions, "import_plugin_submodule", Mock(side_effect=OSError(EIO, "I/O error")))
    app = FastAPI()
    api.loader.discover_plugin_routers(app)
    assert _get(TestClient(app), "sample").status_code == 404
    assert _watch_twice(api, db, monkeypatch) == 1


def test_invalid_archive_does_not_trigger_a_reload_loop(api, db, monkeypatch):
    seed_minimal(db)
    _store(db, {"sample": b"not an archive"})
    assert _get(_serve(api, db, monkeypatch), "sample").status_code == 404
    assert _watch_twice(api, db, monkeypatch) == 0


@pytest.mark.parametrize("failure", ["publish", "connect"])
def test_master_failure_retries_even_with_a_matching_previous_generation(api, db, monkeypatch, failure):
    seed_minimal(db)
    api.files.publish(db, api.logger, api.base)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    for name in ("app.models.api_database", "app.utils", "biscuit_auth", "logger"):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    monkeypatch.setitem(sys.modules, "app.plugin_files", api.files)
    for func in (api.files.current, api.files.publish, api.files.publish_empty):
        monkeypatch.setattr(func, "__defaults__", (api.base,))
    reload = runpy.run_path(str(API_APP.parent / "utils" / "gunicorn.conf.py"))["on_reload"]
    factory = reload.__globals__["APIDatabase"]
    if failure == "connect":
        factory.side_effect = OSError(EIO, "database unavailable")
    else:
        factory.return_value.get_plugins.side_effect = OSError(EIO, "database unavailable")
    previous = api.files.current(api.base)
    reload(None)
    assert api.files.current(api.base) == previous
    api.files.use_current()
    assert _watch_twice(api, db, monkeypatch) == 1
    api.files.publish(db, api.logger, api.base)
    api.files.use_current()
    assert _watch_twice(api, db, monkeypatch, after_backoff=True) == 0


def test_a_stored_pro_router_is_served_updated_and_removed(api, db, monkeypatch):
    seed_minimal(db)
    assert _get(_serve(api, db, monkeypatch), "sample").status_code == 404

    _store(db, {"sample": _archive(api, "sample", "1")})
    client = _serve(api, db, monkeypatch)
    assert _get(client, "sample").json() == {"version": "1"}
    # The guard is injected at mount time
    assert _get(client, "sample", token="Bearer other").status_code == 401

    _store(db, {"sample": _archive(api, "sample", "2")})
    assert _get(_serve(api, db, monkeypatch), "sample").json() == {"version": "2"}

    assert db.delete_plugin("sample", "manual") == ""
    assert _get(_serve(api, db, monkeypatch), "sample").status_code == 404


def test_files_are_private_and_only_extension_plugins_are_kept(api, db, monkeypatch):
    seed_minimal(db)
    _store(db, {"sample": _archive(api, "sample"), "plain": _archive(api, "plain", extensions=False)})
    api.files.publish(db, api.logger, api.base)
    generation = api.base / api.files.current(api.base)["generation"]

    assert api.base.stat().st_mode & 0o777 == 0o700
    assert [path.name for path in (generation / "pro").iterdir()] == ["sample"]
    assert not any(path.stat().st_mode & 0o022 for path in generation.rglob("*"))


def test_an_untrusted_external_plugin_is_neither_extracted_nor_served(api, db, monkeypatch):
    seed_minimal(db)
    _store(db, {"outsider": _archive(api, "outsider")}, "external")
    client = _serve(api, db, monkeypatch)

    assert _get(client, "outsider").status_code == 404
    assert api.files.current(api.base)["roots"] == []
    assert not list(api.base.rglob("router.py"))

    monkeypatch.setenv("PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL", "yes")
    assert _get(_serve(api, db, monkeypatch), "outsider").status_code == 200


def test_a_plugin_claiming_another_id_is_refused(api, db, monkeypatch):
    seed_minimal(db)
    _store(db, {"sample": _archive(api, "sample", manifest_id="other")})
    client = _serve(api, db, monkeypatch)

    assert _get(client, "sample").status_code == 404
    assert _get(client, "other").status_code == 404
    assert _watch_twice(api, db, monkeypatch) == 0


def test_an_archive_member_cannot_leave_its_folder(api, db, monkeypatch):
    seed_minimal(db)
    data = BytesIO()
    with tar_open(fileobj=data, mode="w:gz") as tar:
        member = TarInfo("../../escaped.py")
        member.size = 1
        tar.addfile(member, BytesIO(b"x"))
    _store(db, {"sample": data.getvalue()})
    api.files.publish(db, api.logger, api.base)

    assert api.files.current(api.base)["roots"] == []
    assert not list(api.base.parent.rglob("escaped.py"))
    api.files.use_current()
    assert _watch_twice(api, db, monkeypatch) == 0


def test_files_changed_after_extraction_are_not_imported(api, db, monkeypatch):
    seed_minimal(db)
    _store(db, {"sample": _archive(api, "sample")})
    api.files.publish(db, api.logger, api.base)
    router = next(api.base.rglob("router.py"))
    router.chmod(0o640)
    router.write_text("raise SystemExit('tampered')", encoding="utf-8")

    sys.modules["bw_pf.utils"].get_db = lambda log=True: db
    app = FastAPI()
    api.loader.discover_plugin_routers(app)
    assert _get(TestClient(app), "sample").status_code == 404
    assert api.files._incomplete is False  # nothing a new worker would fix
    assert _watch_twice(api, db, monkeypatch) == 0


def test_reload_is_asked_once_per_stored_state(api, monkeypatch):
    api.base.mkdir()
    sent = []
    monkeypatch.setattr(api.files, "kill", lambda pid, sig: sent.append(pid))
    api.files.request_reload("a", api.base)
    api.files.request_reload("a", api.base)
    api.files.request_reload("b", api.base)
    assert len(sent) == 2

    now = api.files.time()
    monkeypatch.setattr(api.files, "time", lambda: now + api.files.RETRY_SECONDS + 1)
    api.files.request_reload("b", api.base)
    assert len(sent) == 3


def test_no_watcher_outside_the_master_that_published(api, db, monkeypatch):
    seed_minimal(db)
    api.files.publish(db, api.logger, api.base)
    api.files.use_current(api.base)
    # Published by this process, whose parent is not it: nothing to signal
    assert api.files.start_watcher(lambda log: db, api.logger, api.base) is None


def test_a_worker_asks_for_new_workers_when_the_stored_plugins_change(api, db, monkeypatch):
    seed_minimal(db)
    api.files.publish(db, api.logger, api.base)
    master = api.files.current(api.base)["master"]
    monkeypatch.setattr(api.files, "getppid", lambda: master)
    monkeypatch.setattr(api.files, "POLL_SECONDS", 0.01)
    asked = []
    monkeypatch.setattr(api.files, "request_reload", lambda target, base: asked.append(target))
    api.files.use_current(api.base)
    stop = api.files.start_watcher(lambda log: db, api.logger, api.base)
    try:
        sleep(0.1)
        assert asked == []
        _store(db, {"sample": _archive(api, "sample")})
        end = monotonic() + 5
        while not asked and monotonic() < end:
            sleep(0.01)
        assert asked
    finally:
        stop.set()


def test_a_forged_pointer_cannot_skip_the_checksum_gate(api, db):
    seed_minimal(db)
    api.files.publish(db, api.logger, api.base)
    _archive(api, "planted")
    pointer = api.files.current(api.base)
    pointer["roots"] = [["core", str(api.sources / "planted-1")], ["pro", str(api.sources / "planted-1")], ["pro", "gen-x/../../sources/planted-1"]]
    (api.base / "current").write_text(dumps(pointer), encoding="utf-8")

    api.files.use_current(api.base)

    assert plugin_extensions.iter_extension_plugins() == []
