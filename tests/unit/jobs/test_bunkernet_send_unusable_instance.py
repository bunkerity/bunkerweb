"""`bunkernet-send.py` asks every healthy instance for its reports when one instance row holds an unusable port.

The client list was a comprehension over `API.from_instance`, which raises `ValueError` for a stored `5000x` or `70000`:
the job ended before it asked any instance. Real `API`; the `ApiCaller` records which clients it was given.
"""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

from _other_jobs_helpers import ROOT, Cache, load_job

for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import API as api_module  # noqa: E402

JOB = "bunkernet/jobs/bunkernet-send.py"
ROWS = [
    {"hostname": "bw-first", "port": 5000},
    {"hostname": "bw-bad", "port": 70000},
    {"hostname": "bw-text", "port": "5000x"},
    {"hostname": "bw-last", "port": 5000},
]


def test_the_instances_on_both_sides_of_a_bad_row_are_asked_for_their_reports(monkeypatch, tmp_path):
    cache = Cache(tmp_path / "cache")
    cache.cache_file("instance.id", b"instance-id")
    cache.db.get_metadata.return_value = {"scheduler_first_start": False}
    cache.db.get_instances.return_value = ROWS
    given = []

    def caller(apis):
        given.append([api.endpoint for api in apis])
        return SimpleNamespace(send_to_apis=lambda *_a, **_k: (True, {}))

    monkeypatch.setitem(sys.modules, "bunkernet", SimpleNamespace(send_reports=Mock(return_value=(True, 200, {}))))
    monkeypatch.setitem(sys.modules, "API", api_module)
    monkeypatch.setitem(sys.modules, "ApiCaller", SimpleNamespace(ApiCaller=caller))

    load_job(monkeypatch, tmp_path, JOB, env={}, cache=cache)

    assert given == [["http://bw-first:5000/", "http://bw-last:5000/"]]
