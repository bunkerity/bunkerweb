"""One instance row with an unusable API port must not stop a job from serving the other instances (BW-2919).

`sync-bans`, `scrape-persist-reports` and `bunkernet-stats` built one client per row with `API.from_instance`, so the first
bad row raised and no instance was asked at all.
"""

import runpy
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest
from API import API  # type: ignore # noqa: F401  (the real one, loaded before `logger` is stubbed)

CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"


def _row(hostname, port):
    return {"hostname": hostname, "port": port, "https_port": 5443, "listen_https": False, "server_name": "bwapi", "status": "up"}


@pytest.mark.parametrize(
    "job, path",
    [
        ("jobs/jobs/sync-bans.py", "/bans"),
        ("metrics/jobs/scrape-persist-reports.py", "/metrics/requests/query?start=0&length=-1&count_only=false"),
        ("bunkernet/jobs/bunkernet-stats.py", "/bunkernet/ping"),
    ],
)
def test_the_healthy_instances_are_still_asked(monkeypatch, job, path):
    db = Mock()
    db.get_metadata.return_value = {"scheduler_first_start": False}
    db.get_instances.return_value = [_row("bw-bad", "5000x"), _row("bw-1", 5000)]
    db.get_job_cache_file.return_value = b"an-instance-id"
    db.get_bans.return_value = []
    db.learn_bans.return_value = ([], [])
    db.purge_bans.return_value = ""
    db.ext.return_value.upsert_stats.return_value = ""
    asked = []

    class Caller:
        def __init__(self, apis):
            self.apis = apis

        def send_to_apis(self, method, requested, **kwargs):
            asked.extend((api.endpoint, requested) for api in self.apis)
            return True, {}

    stubs = {name: ModuleType(name) for name in ("ApiCaller", "logger", "jobs")}
    stubs["ApiCaller"].ApiCaller = Caller
    stubs["logger"].getLogger = lambda _name: Mock()
    stubs["jobs"].Job = lambda *_: Mock(db=db)
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)
    for key, value in {"METRICS_PERSIST_TO_DB": "yes", "MULTISITE": "no", "USE_METRICS": "yes", "USE_REDIS": "no", "USE_BUNKERNET_STATS": "yes"}.items():
        monkeypatch.setenv(key, value)

    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(CORE / job), run_name="__main__")

    assert result.value.code == 0
    assert asked == [("http://bw-1:5000/", path)]
