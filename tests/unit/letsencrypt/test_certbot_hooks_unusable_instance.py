"""The certbot hooks serve the healthy instances when one instance row holds a port nothing can be reached on.

`API.from_instance` raises `ValueError` for a stored `5000x` or `70000` (1.6.18 wrote both). The hooks built the client
inside the instance loop, so the exception reached the catch-all: the instances after the bad row never got the challenge,
the certificates or the reload, and the hook exited 1. They now log the row and go on; the exit status stays 0 when every
usable instance answered.

Real `API` and `ApiCaller`; only `Database` and the logger are stubs, and `API.request` records what would be sent.
"""

import os
import sys
from pathlib import Path
from runpy import run_path
from types import ModuleType
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(os.environ.get("BW_C2_SOURCE_ROOT", Path(__file__).resolve().parents[3]))
JOBS = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs"
for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils", ROOT / "src" / "deps" / "python"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import API as api_module  # noqa: E402
import ApiCaller as api_caller_module  # noqa: E402

ROWS = [
    {"hostname": "bw-first", "port": 5000},
    {"hostname": "bw-bad", "port": 70000},
    {"hostname": "bw-text", "port": "5000x"},
    {"hostname": "bw-last", "port": 5000},
]


def run_hook(name, monkeypatch, tmp_path):
    sent = []
    logger = MagicMock()

    def request(self, method, url, **kwargs):
        sent.append((self.endpoint, method, url))
        return True, "", 200, {"status": "success"}

    database = MagicMock()
    database.get_instances.return_value = ROWS
    database.get_non_default_settings.return_value = {"SERVER_NAME": "a.example.com"}
    for module_name, attribute, value in (("Database", "Database", MagicMock(return_value=database)), ("logger", "getLogger", MagicMock(return_value=logger))):
        stub = ModuleType(module_name)
        setattr(stub, attribute, value)
        monkeypatch.setitem(sys.modules, module_name, stub)
    monkeypatch.setitem(sys.modules, "API", api_module)
    monkeypatch.setitem(sys.modules, "ApiCaller", api_caller_module)
    monkeypatch.setattr(api_module.API, "request", request)
    monkeypatch.setattr(api_caller_module, "sleep", lambda *_: None)
    with patch("tarfile.TarFile.add"), patch.dict("os.environ", {"CERTBOT_TOKEN": "tok", "RENEWED_DOMAINS": "a.example.com"}), patch(
        "sys.path", list(sys.path)
    ):
        with pytest.raises(SystemExit) as exc:
            run_path(str(JOBS / name), run_name="__main__")
    return exc.value.code, sent, logger


@pytest.mark.parametrize(
    "hook,path",
    [("certbot-auth.py", "/lets-encrypt/challenge"), ("certbot-cleanup.py", "/lets-encrypt/challenge"), ("certbot-deploy.py", "/lets-encrypt/certificates")],
)
def test_the_healthy_instances_on_both_sides_of_a_bad_row_are_served(hook, path, monkeypatch, tmp_path):
    code, sent, logger = run_hook(hook, monkeypatch, tmp_path)

    served = [endpoint for endpoint, _method, url in sent if url.lstrip("/") == path.lstrip("/")]
    assert served == ["http://bw-first:5000/", "http://bw-last:5000/"]
    assert code == 0
    skipped = " ".join(call.args[0] for call in logger.warning.call_args_list + logger.error.call_args_list)
    assert "bw-bad" in skipped and "bw-text" in skipped
    assert not any("Exception while running" in call.args[0] for call in logger.error.call_args_list)


def test_the_deploy_hook_reloads_only_the_instances_it_reached(monkeypatch, tmp_path):
    _code, sent, _logger = run_hook("certbot-deploy.py", monkeypatch, tmp_path)

    assert [endpoint for endpoint, _method, url in sent if url.lstrip("/").startswith("reload")] == ["http://bw-first:5000/", "http://bw-last:5000/"]
