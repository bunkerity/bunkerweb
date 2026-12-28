"""The UI waits for its API however long it takes, and says what it waits for without filling the log.

On a first install the API can need more than a minute (database initialisation, migrations). The UI used to give up,
write ``ui.error`` and serve its error page until somebody restarted it. The real ``on_starting`` hook runs here with the
real ``BaseApiClient``; only the HTTP transport, the clock and the container paths are replaced.
"""

import json
import logging
import os
import runpy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest
import requests

CONF = Path(__file__).resolve().parents[3] / "src/ui/utils/gunicorn.conf.py"
API = "http://api.invalid:8888"


class _GaveUp(Exception):
    """Stops a wait that no longer ends: the fake API is always ready well before this."""


class _Clock:
    now = 0.0

    def sleep(self, seconds):
        self.now += seconds
        if self.now > 7200:
            raise _GaveUp


def _response(status, body):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


def _start(tmp_path, monkeypatch, *, broken, ready_at, path="/metadata"):
    """Run ``on_starting`` against an API whose ``path`` fails as ``broken`` until ``ready_at`` seconds."""
    monkeypatch.setattr(sys, "path", sys.path.copy())
    deps = ModuleType("app.dependencies")  # the real one would build the API client at import time
    deps.reload_plugins = Mock()
    monkeypatch.setitem(sys.modules, "app.dependencies", deps)
    passlib, passlib_totp = ModuleType("passlib"), ModuleType("passlib.totp")  # not in the unit venv
    passlib.__path__ = []
    passlib_totp.generate_secret = lambda: os.urandom(32).hex()[:43]
    monkeypatch.setitem(sys.modules, "passlib", passlib)
    monkeypatch.setitem(sys.modules, "passlib.totp", passlib_totp)
    for name in ("ADMIN_USERNAME", "ADMIN_PASSWORD", "USE_REDIS", "TOTP_ENCRYPTION_KEYS", "TOTP_SECRETS", "BISCUIT_PUBLIC_KEY", "BISCUIT_PRIVATE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(os.environ, "UI_SESSION_BACKEND", "")  # restored at teardown: the hook sets it
    monkeypatch.setenv("API_URL", API)

    clock = _Clock()

    def request(_session, _method, url, **_kwargs):
        route = url.removeprefix(API)
        down = clock.now < ready_at
        if down and broken == "unreachable":
            raise requests.exceptions.ConnectionError("connection refused")
        if down and route == path:
            if broken == "uninitialized":
                return _response(200, {"metadata": {"is_initialized": False}})
            return _response(broken, {"status": "error", "message": f"refused with {broken}"})
        if route == "/users":
            return _response(404, {"message": "no admin"})
        return _response(200, {"metadata": {"is_initialized": True, "first_config_saved": True}, "settings": {}, "readonly": False})

    monkeypatch.setattr(requests.Session, "request", request)

    start = datetime(2026, 1, 1, tzinfo=timezone.utc)

    class _Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return start + timedelta(seconds=clock.now)

    on_starting = runpy.run_path(str(CONF))["on_starting"]
    paths = {name: tmp_path / name for name in ("TMP_DIR", "TMP_UI_DIR", "RUN_DIR", "LIB_DIR", "UI_WORKER_TMP_DIR", "UI_SESSIONS_CACHE")}
    paths.update({name: tmp_path / name for name in on_starting.__globals__ if name.startswith(("FLASK_SECRET", "TOTP_", "BISCUIT_")) and "_FILE" in name})
    paths.update(ERROR_FILE=paths["TMP_DIR"] / "ui.error", UI_DATA_FILE=paths["TMP_DIR"] / "ui_data.json", TMP_PID_FILE=tmp_path / "tmp-ui.pid")
    on_starting.__globals__.update(  # run_path returns a copy; the hook keeps the original globals mapping
        paths,
        worker_tmp_dir="/missing-shm",
        handle_docker_secrets=lambda: {},
        get_latest_stable_release=lambda: "1.0.0",
        sleep=clock.sleep,
        monotonic=lambda: clock.now,
        datetime=_Now,
    )
    try:
        on_starting(None)
    except (SystemExit, _GaveUp):
        pass
    error_file = paths["ERROR_FILE"]
    return clock, error_file.read_text(encoding="utf-8") if error_file.is_file() else ""


@pytest.mark.parametrize("broken", ["unreachable", "uninitialized", 401, 403, 503])
def test_the_ui_starts_when_the_api_is_ready_after_ten_minutes(tmp_path, monkeypatch, caplog, broken):
    caplog.set_level("INFO")

    clock, error = _start(tmp_path, monkeypatch, broken=broken, ready_at=600)

    assert error == ""
    assert "UI is ready" in caplog.messages
    assert 600 <= clock.now <= 610
    errors = [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR]
    assert errors and all("API_URL" in line and "API_TOKEN" in line and API in line for line in errors)


def test_the_wait_log_is_bounded_and_carries_the_last_cause(tmp_path, monkeypatch, caplog):
    caplog.set_level("INFO")

    _start(tmp_path, monkeypatch, broken=401, ready_at=3600)

    waiting = [record for record in caplog.records if "aiting for the API" in record.getMessage()]
    assert 5 <= len(waiting) <= 25
    assert all("HTTP 401: refused with 401" in record.getMessage() for record in waiting)
    assert [record.levelno for record in waiting[:6]] == [logging.INFO] * 6 and waiting[6].levelno == logging.ERROR
    assert not [record for record in caplog.records if record.name == "UI.STARTUP"], "one line per refused probe"


def test_an_api_that_goes_away_before_the_admin_lookup_is_waited_for_too(tmp_path, monkeypatch, caplog):
    caplog.set_level("INFO")

    _, error = _start(tmp_path, monkeypatch, broken=503, ready_at=600, path="/users")

    assert error == ""
    assert "UI is ready" in caplog.messages
