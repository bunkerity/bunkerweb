"""`/support/logs` is bounded: the redaction runs inside the request, so a large log directory must not hold a worker for minutes.

Each file keeps its last whole lines within an even share of `LOGS_EXPORT_CAP`, says so on its first line, and never starts
with the indented tail of a value whose key was cut off (the redaction keys on that line).
"""

import importlib.util
import sys
from io import BytesIO
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

pytest.importorskip("flask")
pytest.importorskip("app.support_bundle")
pytest.importorskip("support_common")

from flask import Flask  # noqa: E402

ROUTE_PATH = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "support.py"


@pytest.fixture
def module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.BW_CONFIG.get_config.return_value = {"SERVER_NAME": "www.customer-site.org"}
    module_name = "app.routes._support_logs_cap_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    loaded = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, module_name: loaded}):
        spec.loader.exec_module(loaded)
        yield loaded


def _download(module, logs):
    app = Flask(__name__)
    app.add_url_rule("/support/logs", view_func=module.support_logs.__wrapped__)
    real_path = module.Path
    with patch.object(module, "Path", lambda *parts: logs if parts[:1] == ("/",) else real_path(*parts)), patch.object(
        module, "current_user", SimpleNamespace(admin=True, list_permissions={"read", "write"}), create=True
    ):
        response = app.test_client().get("/support/logs")
    assert response.status_code == 200
    with ZipFile(BytesIO(response.get_data())) as bundle:
        return {member: bundle.read(member).decode() for member in bundle.namelist()}


def test_each_file_keeps_its_share_of_the_cap(module, tmp_path, monkeypatch):
    monkeypatch.setattr(module, "LOGS_EXPORT_CAP", 2000)
    monkeypatch.setattr(module, "LOGS_MIN_FILE_CAP", 100)
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "big.log").write_text("".join(f"line {number:04d} of the big log\n" for number in range(500)), encoding="utf-8")
    (logs / "small.log").write_text("only line\n", encoding="utf-8")
    members = _download(module, logs)
    assert set(members) == {"big.log", "small.log"}
    assert members["small.log"] == "only line\n"
    big = members["big.log"]
    header, _, body = big.partition("\n")
    assert header.startswith("# big.log: last ") and "the start of the file was left out" in header
    assert len(body.encode()) <= 1000 and "line 0499 of the big log" in body and "line 0000 " not in body


def test_a_cut_never_starts_inside_a_block_scalar(module, tmp_path, monkeypatch):
    monkeypatch.setattr(module, "LOGS_EXPORT_CAP", 200)
    monkeypatch.setattr(module, "LOGS_MIN_FILE_CAP", 200)
    logs = tmp_path / "logs"
    logs.mkdir()
    secret = "password: |\n" + "".join(f"  sentinel-secret-{number:03d}\n" for number in range(40))
    (logs / "ui.log").write_text("x" * 400 + "\n" + secret + "after: kept\n", encoding="utf-8")
    body = _download(module, logs)["ui.log"]
    assert "sentinel" not in body and "after: kept" in body
