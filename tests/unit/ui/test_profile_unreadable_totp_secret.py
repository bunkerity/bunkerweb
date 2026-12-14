"""``/profile`` drops an enrolment secret the current TOTP keys cannot read instead of failing with a 500 (dev 8e192b322).

The candidate secret waits in the session between the page and ``/profile/totp-enable``. If the UI restarted with other TOTP keys in
between, ``TOTP.get_totp_pretty_key`` raises (passlib: ``KeyError`` on an unknown key tag) and the page answered 500 on every load
until the session was cleared. The page now starts the enrolment over.

Route module loaded with its container-only dependencies stubbed, like ``test_totp_enrolment.py``.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask

ROUTE_PATH = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "profile.py"


def _stub(name, **attributes):
    module = ModuleType(name)
    module.__path__ = []
    for key, value in attributes.items():
        setattr(module, key, value)
    return module


@pytest.fixture(scope="module")
def route_module():
    client = Mock()
    stubs = {
        "app.dependencies": _stub("app.dependencies", API_CLIENT=client, DATA={}, BW_CONFIG=Mock(), BW_INSTANCES_UTILS=Mock(), LOGGER=Mock()),
        "user_agents": _stub("user_agents", parse=Mock()),
        "qrcode": _stub("qrcode", make=Mock()),
        "qrcode.main": _stub("qrcode.main", QRCode=Mock()),
        "qrcode.image": _stub("qrcode.image"),
        "qrcode.image.pil": _stub("qrcode.image.pil", PilImage=Mock()),
        "app.models.totp": _stub("app.models.totp", totp=Mock()),
        "app.models.webauthn": _stub(
            "app.models.webauthn",
            webauthn=Mock(),
            WebauthnCeremonyError=type("WebauthnCeremonyError", (Exception,), {}),
            WebauthnDisabledError=type("WebauthnDisabledError", (Exception,), {}),
        ),
    }
    module_name = "app.routes._profile_unreadable_secret_test"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**stubs, module_name: module}):
        spec.loader.exec_module(module)
        yield module, client


@pytest.fixture
def page(route_module, monkeypatch):
    module, client = route_module
    client.reset_mock(return_value=True, side_effect=True)
    client.readonly = False

    def read(secret):
        if not secret:
            return ""
        if secret == "STALE":
            raise KeyError("2")  # a key tag the current keys lack
        return f"pretty:{secret}"

    totp = SimpleNamespace(
        generate_totp_secret=lambda: "SECRET",
        generate_qrcode=lambda username, secret: f"qr-for:{secret}",
        get_totp_pretty_key=read,
    )
    session, rendered = {}, []
    monkeypatch.setattr(module, "session", session)
    monkeypatch.setattr(module, "TOTP", totp)
    monkeypatch.setattr(module, "WEBAUTHN", SimpleNamespace(enabled=False))
    monkeypatch.setattr(module, "get_last_sessions", lambda *a, **k: ([], 0))
    monkeypatch.setattr(module, "render_template", lambda name, **kwargs: rendered.append(kwargs) or "")
    app = Flask(__name__)
    app.secret_key = "test"

    def render(totp_secret=None):
        monkeypatch.setattr(
            module,
            "current_user",
            SimpleNamespace(totp_secret=totp_secret, get_id=lambda: "alice", list_recovery_codes=["r1"] if totp_secret else []),
        )
        with app.test_request_context("/profile"):
            module.profile_page.__wrapped__()
        return rendered[-1]

    return SimpleNamespace(session=session, render=render)


def test_an_enrolment_secret_the_keys_cannot_read_is_replaced(page):
    page.session.update({"tmp_totp_secret": "STALE", "tmp_totp_user": "alice"})

    context = page.render()

    assert context["totp_secret"] == "pretty:SECRET"
    assert context["totp_qr_image"] == "qr-for:SECRET"
    assert page.session["tmp_totp_secret"] == "SECRET"


def test_an_unreadable_leftover_is_dropped_when_two_factor_is_already_on(page):
    page.session.update({"tmp_totp_secret": "STALE", "tmp_totp_user": "alice"})

    context = page.render(totp_secret="S")

    assert context["totp_secret"] == ""
    assert "tmp_totp_secret" not in page.session


def test_a_readable_secret_is_kept(page):
    page.session.update({"tmp_totp_secret": "GOOD", "tmp_totp_user": "alice"})

    context = page.render()

    assert context["totp_secret"] == "pretty:GOOD"
    assert page.session["tmp_totp_secret"] == "GOOD"
