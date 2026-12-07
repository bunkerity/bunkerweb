"""``remember me`` decides whether the UI session cookie outlives the browser.

The login runs through the real server-side session interfaces (flask-session cachelib, and the resilient Redis one
healthy and with Redis down) with the UI's per-request cookie mixin, not the harness's cookie session: only those set
``Expires`` from the session and keep a store entry whose TTL and ``_permanent`` flag can be read back.

Rule under test: only an explicit ``remember_me = False`` (a fresh unticked login) gives a browser-session cookie. A
session with no marker (stored before the upgrade, or signed in by PRO SSO, which sets ``session.permanent`` and
never writes the marker) keeps the cookie the interface always gave it.
"""

import pytest

from _real_session import BACKENDS, LIFETIME, install_real_session_interface
from _ui_routes_helpers import FakeUser

from app.models.session_cookie import DIRECT_COOKIE_NAME, REMEMBER_ME_KEY

FORM = {"username": "alice", "password": "Correct-Horse1!"}


@pytest.fixture(params=BACKENDS)
def login(request, h, tmp_path, monkeypatch):
    monkeypatch.setattr(h.routes.login, "BISCUIT_PRIVATE_KEY_FILE", tmp_path / "missing.key")
    user = FakeUser("alice", language="en")
    h.db.get_ui_user.side_effect = lambda username=None: (user if username in (None, "alice") else None)
    h.db.mark_ui_user_login.return_value = 41
    h.db.update_ui_user.return_value = ""
    h.users["alice"] = user
    monkeypatch.delenv("ALWAYS_REMEMBER", raising=False)
    interface = install_real_session_interface(h.app, monkeypatch, request.param)
    # every write the interface makes: (the session's data, its store TTL)
    interface.writes = []
    original = interface._upsert_session

    def record(lifetime, session, store_id):
        interface.writes.append((dict(session), lifetime))
        return original(lifetime, session, store_id)

    monkeypatch.setattr(interface, "_upsert_session", record)
    return interface


def _session_cookies(response):
    return [value.lower() for value in response.headers.getlist("Set-Cookie") if value.startswith(f"{DIRECT_COOKIE_NAME}=")]


def _session_cookie(response):
    cookies = _session_cookies(response)
    assert len(cookies) == 1, response.headers.getlist("Set-Cookie")
    return cookies[0]


def _persistent(cookie):
    return "expires=" in cookie or "max-age=" in cookie


def _save_with(client, marker):
    """Store an authenticated session carrying ``marker`` (or no marker at all), then answer a request that saves it again."""
    with client.session_transaction() as sess:
        sess["_user_id"] = "alice"
        sess["totp_validated"] = True
        if marker is not None:
            sess[REMEMBER_ME_KEY] = marker
    return client.get("/login")  # authenticated visitors are redirected; the session is saved and the cookie refreshed


# ── what a login produces ───────────────────────────────────────────────────────────────


def test_a_login_without_remember_me_gets_a_browser_session_cookie(login, h):
    client = h.client(None)
    client.get("/login")  # an anonymous session first

    response = client.post("/login", data=FORM)

    assert response.status_code == 302
    assert not _persistent(_session_cookie(response))


def test_remember_me_gets_the_persistent_cookie(login, h):
    response = h.client(None).post("/login", data=FORM | {"remember-me": "on"})

    assert _persistent(_session_cookie(response))


def test_always_remember_gets_the_persistent_cookie(login, h, monkeypatch):
    monkeypatch.setenv("ALWAYS_REMEMBER", "yes")

    response = h.client(None).post("/login", data=FORM)

    assert _persistent(_session_cookie(response))


def test_an_unticked_box_with_always_remember_off_stays_a_browser_session(login, h, monkeypatch):
    monkeypatch.setenv("ALWAYS_REMEMBER", "no")

    response = h.client(None).post("/login", data=FORM | {"remember-me": "off"})

    assert not _persistent(_session_cookie(response))


def test_later_requests_keep_the_kind_of_cookie_the_login_chose(login, h):
    """The cookie is re-sent on each request while the session slides: a browser session must not turn persistent."""
    forgotten, remembered = h.client(None), h.client(None)
    forgotten.post("/login", data=FORM)
    remembered.post("/login", data=FORM | {"remember-me": "on"})

    for client, persistent in ((forgotten, False), (remembered, True)):
        cookies = _session_cookies(client.get("/login"))
        assert cookies and all(_persistent(c) is persistent for c in cookies)


# ── the server side does not change with the cookie ─────────────────────────────────────


@pytest.mark.parametrize("form", [FORM, FORM | {"remember-me": "on"}], ids=["unticked", "ticked"])
def test_the_server_side_session_stays_permanent_with_the_same_ttl(login, h, form):
    """Only the browser cookie changes. The stored session stays permanent and keeps the 12h sliding TTL for both kinds of login."""
    h.client(None).post("/login", data=form)

    logged_in = [(data, lifetime) for data, lifetime in login.writes if "_user_id" in data]
    assert logged_in, login.writes
    for data, lifetime in logged_in:
        assert data["_permanent"] is True
        assert lifetime == LIFETIME


def test_the_session_records_which_kind_of_login_it_was(login, h):
    plain, remembered = h.client(None), h.client(None)
    plain.post("/login", data=FORM)
    remembered.post("/login", data=FORM | {"remember-me": "on"})

    with plain.session_transaction() as sess:
        assert sess[REMEMBER_ME_KEY] is False
    with remembered.session_transaction() as sess:
        assert sess[REMEMBER_ME_KEY] is True


# ── a session without the marker keeps today's cookie ───────────────────────────────────


def test_a_session_without_the_marker_keeps_its_expiry(login, h):
    """Stored before the upgrade, or signed in by PRO SSO: nothing wrote the marker, so the cookie is what it always was."""
    response = _save_with(h.client(None), None)

    assert _persistent(_session_cookie(response))


def test_a_session_without_the_marker_keeps_its_expiry_under_always_remember(login, h, monkeypatch):
    monkeypatch.setenv("ALWAYS_REMEMBER", "yes")

    response = _save_with(h.client(None), None)

    assert _persistent(_session_cookie(response))


def test_a_session_without_the_marker_follows_session_permanent(login, h):
    """No marker means the interface's own rule: a session that is not permanent gets no expiry, exactly as before."""
    client = h.client(None)
    with client.session_transaction() as sess:
        sess["_user_id"] = "alice"
        sess["totp_validated"] = True
        sess.permanent = False

    assert not _persistent(_session_cookie(client.get("/login")))


def test_an_explicit_false_drops_the_expiry(login, h):
    assert not _persistent(_session_cookie(_save_with(h.client(None), False)))


def test_an_explicit_true_keeps_the_expiry(login, h):
    assert _persistent(_session_cookie(_save_with(h.client(None), True)))
