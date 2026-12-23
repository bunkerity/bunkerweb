"""Every ``get_*`` method of the scheduler's API client, fed what the real route answers.

The client and the routers were tested apart, and `GET /cache` drifted from the shape its caller read.
"""

import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import test_biscuit_run_limit  # noqa: F401  (bootstrap: keypair, version, key file)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth.guard import guard  # noqa: E402
from app.deps import get_api_for_hostname  # noqa: E402
from app.routers import configs, global_settings, instances, jobs, metadata, plugins  # noqa: E402

sys.path.append(str(Path(__file__).resolve().parents[3] / "src" / "scheduler"))

from api_client import SchedulerApiClient  # type: ignore  # noqa: E402

WHEN = datetime(2026, 12, 22, 12, 0).astimezone()


class FakeDB:
    def get_config(self, **_kwargs):
        return {"SERVER_NAME": "app.example.com"}

    def get_instances(self, **_kwargs):
        return [{"hostname": "bw", "creation_date": WHEN, "last_seen": None}]

    def get_metadata(self):
        return {"custom_configs_changed": True, "last_custom_configs_change": WHEN, "plugins_config_changed": {"gzip": WHEN}}

    def get_custom_configs(self, **_kwargs):
        return [{"service_id": None, "type": "http", "name": "a", "data": b"# a", "method": "manual"}]

    def get_plugins(self, **_kwargs):
        return [{"id": "demo", "data": BytesIO(b"tarball").getvalue(), "settings": {}}]

    def get_last_job_run(self, name):
        return {"success": True, "start_date": None, "end_date": None, "error": None}


def _client(monkeypatch) -> SchedulerApiClient:
    db = FakeDB()
    app = FastAPI()
    for module in (global_settings, instances, metadata, configs, plugins, jobs):
        monkeypatch.setattr(module, "get_db", lambda *a, **k: db)
        app.include_router(module.router)
    app.dependency_overrides[guard] = lambda: None
    monkeypatch.setattr(global_settings, "secret_setting_ids", lambda _db: frozenset())
    health = SimpleNamespace(request=lambda *a, **k: (True, "", 200, {"status": "success", "msg": "loading", "boot": "marker"}))
    app.dependency_overrides[get_api_for_hostname] = lambda: health

    server = TestClient(app)
    client = SchedulerApiClient("http://testserver", "token")

    def request(method, url, timeout=None, **kwargs):
        return server.request(method, url, **kwargs)

    client.session.request = request
    return client


def test_every_get_method_reads_the_real_answer(monkeypatch):
    client = _client(monkeypatch)
    expected = {
        "get_config": lambda: client.get_config()["SERVER_NAME"] == "app.example.com",
        "get_instances": lambda: client.get_instances()[0]["hostname"] == "bw",
        "get_instance_health": lambda: client.get_instance_health("bw") == ("loading", "marker"),
        "get_metadata": lambda: client.get_metadata()["plugins_config_changed"] == {"gzip": WHEN.isoformat()},
        "get_custom_configs": lambda: [(c["service_id"], c["data"]) for c in client.get_custom_configs()] == [(None, b"# a")],
        "get_plugins": lambda: client.get_plugins(with_data=True)[0]["data"] == b"tarball",
        "get_last_job_run": lambda: client.get_last_job_run("push-configs")["success"] is True,
    }

    assert set(expected) == {name for name in vars(SchedulerApiClient) if name.startswith("get_")}, "a get_* method has no real-route check"
    for name, check in expected.items():
        assert check(), name
