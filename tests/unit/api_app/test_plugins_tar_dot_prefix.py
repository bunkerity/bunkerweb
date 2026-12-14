"""Dev 0f5a31567 on 1.7: ``POST /plugins/upload`` accepts tar archives whose members start with ``./``.

``tar -czf plugin.tar.gz .`` and ``tar -czf plugin.tar.gz ./bundle`` store ``./plugin.json`` and ``./bundle/plugin.json``.
The root was derived through ``Path``, which drops the ``./``, and the manifest was then looked up by exact name, so the
archive was refused with "Invalid plugin.json location".

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_plugins_tar_dot_prefix.py
"""

import json
from hashlib import sha256
from io import BytesIO
from tarfile import TarInfo, open as tar_open
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402,F401  (bootstrap: the guard loads its public key once, at import)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.plugins as plugins_mod  # noqa: E402

ADMIN_TOKEN = "admin-secret-token"


def _tar(root, *, name="plugin.json", extra=()):
    files = {name: json.dumps({"id": "demo", "name": "Demo", "version": "1.0"}).encode(), "ui/index.html": b"plugin page"}
    output = BytesIO()
    with tar_open(fileobj=output, mode="w:gz") as tar:
        for member_name, content in files.items():
            member = TarInfo(f"{root}/{member_name}" if root else member_name)
            member.size = len(content)
            tar.addfile(member, BytesIO(content))
        for member_name in extra:
            member = TarInfo(member_name)
            member.size = 1
            tar.addfile(member, BytesIO(b"x"))
    return output.getvalue()


@pytest.fixture
def client(monkeypatch, tmp_path):
    db = Mock()
    # The inventory read before the upload, then the read that confirms the plugin was stored.
    db.get_plugins.side_effect = [[], [{"id": "demo"}]]
    db.update_external_plugins.return_value = ""
    monkeypatch.setattr(plugins_mod, "get_db", lambda: db)
    monkeypatch.setattr(plugins_mod, "TMP_UI_ROOT", tmp_path / "plugins")
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    app = FastAPI()
    app.include_router(plugins_mod.router)
    client = TestClient(app, client=("127.0.0.1", 50000), headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    client.db = db
    return client


def _upload(client, data):
    return client.post("/plugins/upload", files={"files": ("plugin.tar.gz", data)})


@pytest.mark.parametrize("root", ["bundle", "./bundle", ".", ""])
def test_a_tar_member_prefix_does_not_matter(client, root):
    response = _upload(client, _tar(root))

    assert response.status_code == 201, response.text
    assert response.json() == {"status": "success", "created": ["demo"]}
    item = client.db.update_external_plugins.call_args.args[0][0]
    assert item["page"] is True and item["checksum"] == sha256(item["data"]).hexdigest()
    with tar_open(fileobj=BytesIO(item["data"]), mode="r:gz") as tar:
        assert tar.extractfile("demo/ui/index.html").read() == b"plugin page"


def test_a_file_that_merely_ends_in_plugin_json_is_not_a_manifest(client):
    response = _upload(client, _tar("bundle", name="myplugin.json"))

    assert response.status_code == 400
    assert "plugin.json not found" in response.json()["errors"][0]["error"]
    client.db.update_external_plugins.assert_not_called()


def test_a_manifest_outside_the_archive_is_ignored(client):
    response = _upload(client, _tar("bundle", extra=["../outside/plugin.json", "/abs/plugin.json"]))

    assert response.status_code == 201, response.text
    assert client.db.update_external_plugins.call_count == 1
