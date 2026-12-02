"""The log routes are administrator-only (dev 37d889dd8, ported to 1.7's permission system).

Retained log files can hold credentials written by older versions, and the anonymizer of the support
download cannot recognise every one of them. A reader (and a plain writer) is refused with the same
403 page the Biscuit middleware renders; the administrator still gets every log. The Logs menu entry,
the failover-banner link and the support page's "Download logs" card are hidden for everyone else.

Same loader idiom as `test_logs.py` (logs) and `test_support_downloads.py` (support).
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask

SRC = Path(__file__).resolve().parents[3] / "src" / "ui"


def _load(name, filename, stubs=None):
    spec = importlib.util.spec_from_file_location(name, SRC / "app" / "routes" / filename)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**(stubs or {}), name: module}):
        spec.loader.exec_module(module)
    return module


@pytest.fixture
def logs_module(tmp_path, monkeypatch):
    module = _load("logs_reader_access_test", "logs.py")
    monkeypatch.setattr(module, "LOGS_PATH", tmp_path)
    monkeypatch.setattr(module, "STREAM_MAX_SECONDS", -1)
    monkeypatch.setattr(module, "_active_streams", 0)
    (tmp_path / "error.log").write_text("[2024-01-01 00:00:02 +0000] [error] boom password=hunter2\n", encoding="utf-8")
    return module


@pytest.fixture
def support_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    return _load("support_reader_access_test", "support.py", {"app.dependencies": dependencies})


def _call(module, view, path, user):
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    # `raising=False` so the unfixed module (which has no `current_user`) still runs and the test fails on the assertion
    module.current_user = user
    # The refusal page needs the template machinery: only its status and message matter here
    biscuit = ModuleType("app.models.biscuit")
    biscuit.render_error_page = lambda code, message=None: (message or "", code)
    module.render_error_page = biscuit.render_error_page
    with patch.dict(sys.modules, {"app.models.biscuit": biscuit}), app.test_request_context(path):
        return getattr(module, view).__wrapped__()


def _status(response):
    return response[1] if isinstance(response, tuple) else response.status_code


READER = SimpleNamespace(admin=False, list_permissions={"read"}, is_authenticated=True)
WRITER = SimpleNamespace(admin=False, list_permissions={"read", "write"}, is_authenticated=True)
ADMIN = SimpleNamespace(admin=True, list_permissions={"read", "write"}, is_authenticated=True)

LOG_ROUTES = [
    ("logs_page", "/logs?file=error.log"),
    ("download_log", "/logs/download?file=error.log"),
    ("stream_logs", "/logs/stream?file=error.log"),
    ("stream_multi", "/logs/stream/multi?sources=error.log"),
]


@pytest.mark.parametrize("view,path", LOG_ROUTES)
@pytest.mark.parametrize("user", [READER, WRITER], ids=["reader", "writer"])
def test_a_non_administrator_is_refused_every_log_route(logs_module, view, path, user):
    response = _call(logs_module, view, path, user)

    assert _status(response) == 403, f"{path} served a log to a non-administrator"
    assert "hunter2" not in str(response[0] if isinstance(response, tuple) else response.get_data(as_text=True))


def test_the_administrator_still_downloads_a_log(logs_module):
    response = _call(logs_module, "download_log", "/logs/download?file=error.log", ADMIN)

    assert response.status_code == 200
    response.direct_passthrough = False
    assert b"hunter2" in response.get_data()
    # A credential-bearing file must not be kept by a shared cache or the browser's disk cache
    assert response.headers["Cache-Control"] == "no-store"


def test_the_live_stream_is_not_cacheable(logs_module):
    response = _call(logs_module, "stream_logs", "/logs/stream?file=error.log", ADMIN)

    assert response.headers["Cache-Control"] == "no-store"


def test_a_non_administrator_cannot_download_the_support_logs(support_module):
    for user in (READER, WRITER):
        response = _call(support_module, "support_logs", "/support/logs", user)
        assert _status(response) == 403


def test_the_support_logs_download_is_not_cacheable(support_module, tmp_path, monkeypatch):
    (tmp_path / "error.log").write_text("boom\n", encoding="utf-8")
    monkeypatch.setattr(support_module, "Path", lambda *parts: tmp_path)
    monkeypatch.setattr(support_module, "service_domains", lambda: set())

    response = _call(support_module, "support_logs", "/support/logs", ADMIN)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"


def test_the_support_config_stays_masked_and_open_to_a_writer(support_module):
    """Unchanged by this lane (H16): the export is masked and needs `write`, not the owner flag."""
    support_module.BW_CONFIG.get_plugins_settings.return_value = {"API_TOKEN": {"type": "password"}}
    support_module.BW_CONFIG.get_config.return_value = {"API_TOKEN": {"value": "tok-secret", "method": "ui"}}

    response = _call(support_module, "support_config", "/support/config", WRITER)

    response.direct_passthrough = False
    assert response.status_code == 200
    assert b"tok-secret" not in response.get_data()


def test_the_support_page_shows_the_logs_card_to_administrators_only():
    source = (SRC / "app" / "templates" / "support.html").read_text(encoding="utf-8")
    card = source.index("download_logs.title")

    assert "{% if user_admin %}" in source[source.rindex('<div class="col-6', 0, card) - 400 : card]


def test_the_menu_and_the_failover_banner_do_not_point_a_non_administrator_at_the_logs():
    menu = (SRC / "app" / "templates" / "menu.html").read_text(encoding="utf-8")
    main = (SRC / "main.py").read_text(encoding="utf-8")

    assert "endpoint != 'logs' or current_user.admin" in menu
    assert "if current_user.admin:" in main[main.index("logs_args = {}") - 400 : main.index("logs_args = {}")]
