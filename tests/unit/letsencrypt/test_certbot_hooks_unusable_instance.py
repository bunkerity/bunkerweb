"""The certbot hooks serve the healthy instances when one instance row holds a port nothing can be reached on.

`API.from_instance` raises `ValueError` for a stored `5000x` or `70000`. The hooks built the client inside the instance
loop, so the exception reached the catch-all: the instances after the bad row never got the challenge and the hook
failed. They now log the row and go on; the exit status stays 0 when every usable instance answered.

Real `API`; only `Database` and the logger are stubs, and `API.request` records what would be sent.
"""

import sys
from pathlib import Path
from runpy import run_path
from types import ModuleType
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
JOBS = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs"
for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import API as api_module  # noqa: E402

ROWS = [
    {"hostname": "bw-first", "port": 5000},
    {"hostname": "bw-bad", "port": 70000},
    {"hostname": "bw-text", "port": "5000x"},
    {"hostname": "bw-last", "port": 5000},
]


def run_hook(name, monkeypatch):
    sent = []
    logger = MagicMock()

    def request(self, method, url, **kwargs):
        sent.append((self.endpoint, method, url))
        return True, "", 200, {"status": "success"}

    database = MagicMock()
    database.get_instances.return_value = ROWS
    for module_name, attribute, value in (("Database", "Database", MagicMock(return_value=database)), ("logger", "getLogger", MagicMock(return_value=logger))):
        stub = ModuleType(module_name)
        setattr(stub, attribute, value)
        monkeypatch.setitem(sys.modules, module_name, stub)
    monkeypatch.setitem(sys.modules, "API", api_module)
    monkeypatch.setattr(api_module.API, "request", request)
    monkeypatch.setenv("CERTBOT_TOKEN", "tok")
    with pytest.raises(SystemExit) as exc:
        run_path(str(JOBS / name), run_name="__main__")
    return exc.value.code, sent, logger


@pytest.mark.parametrize("hook", ["certbot-auth.py", "certbot-cleanup.py"])
def test_the_healthy_instances_on_both_sides_of_a_bad_row_are_served(hook, monkeypatch):
    code, sent, logger = run_hook(hook, monkeypatch)

    assert [endpoint for endpoint, _method, _url in sent] == ["http://bw-first:5000/", "http://bw-last:5000/"]
    assert code == 0
    skipped = " ".join(call.args[0] for call in logger.warning.call_args_list + logger.error.call_args_list)
    assert "bw-bad" in skipped and "bw-text" in skipped
