"""`bunkernet-send.py` asks every healthy instance for its reports when one instance row holds an unusable port.

The client list was a comprehension over `API.from_instance`, which raises `ValueError` for a stored `5000x` or `70000`:
the job ended before it asked any instance. Real `API`; the `ApiCaller` records which clients it was given.
"""

import os
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import API as api_module  # noqa: E402

JOB = ROOT / "src" / "common" / "core" / "bunkernet" / "jobs" / "bunkernet-send.py"
ROWS = [
    {"hostname": "bw-first", "port": 5000},
    {"hostname": "bw-bad", "port": 70000},
    {"hostname": "bw-text", "port": "5000x"},
    {"hostname": "bw-last", "port": 5000},
]


class Cache:
    def __init__(self):
        self.data = {("", "instance.id"): b"instance-id"}
        self.db = Mock()

    def cache_file(self, name, data):
        self.data["", name] = data
        return True, ""

    def get_cache(self, name, **_kwargs):
        return self.data.get(("", name))

    def del_cache(self, name):
        self.data.pop(("", name), None)
        return True, ""


def test_the_instances_on_both_sides_of_a_bad_row_are_asked_for_their_reports(monkeypatch):
    cache = Cache()
    cache.db.get_metadata.return_value = {"scheduler_first_start": False}
    cache.db.get_instances.return_value = ROWS
    logger = Mock()
    given = []

    def caller(apis):
        given.append([api.endpoint for api in apis])
        return SimpleNamespace(send_to_apis=lambda *_a, **_k: (True, {}))

    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *_a: cache))
    monkeypatch.setitem(sys.modules, "logger", SimpleNamespace(getLogger=lambda *_a: logger))
    monkeypatch.setitem(sys.modules, "bunkernet", SimpleNamespace(send_reports=Mock(return_value=(True, 200, {}))))
    monkeypatch.setitem(sys.modules, "API", api_module)
    monkeypatch.setitem(sys.modules, "ApiCaller", SimpleNamespace(ApiCaller=caller))

    with patch.dict(os.environ, {}, clear=True), pytest.raises(SystemExit):
        runpy.run_path(str(JOB))

    assert given == [["http://bw-first:5000/", "http://bw-last:5000/"]]
    skipped = " ".join(call.args[0] for call in logger.warning.call_args_list)
    assert "bw-bad" in skipped and "bw-text" in skipped
