"""Wave 29 lane DB-03: the profile page (P1 preferences, P3 sessions, P4 recovery codes, setup key grouping, danger zone).

Two halves. The template is rendered over a stub shell, the way ``test_design_port_b_certificates.py`` does it. The ``/profile/revoke-session`` route
runs with its container-only dependencies stubbed, the way ``test_session_rows_closed.py`` does it.
"""

import os
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import test_webauthn_routes
from flask import session
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape

from test_webauthn_routes import _load, _make_app, _User

UI = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
# A tree holding the pre-change app/templates and app/routes/profile.py, to prove these tests fail without the change.
if os.environ.get("BW_TEST_UI_ROOT"):
    UI = Path(os.environ["BW_TEST_UI_ROOT"]) / "app"
    test_webauthn_routes.UI_ROOT = Path(os.environ["BW_TEST_UI_ROOT"])
SHELL = "{% block head %}{% endblock %}{% block page_head %}{% endblock %}{% block content %}{% endblock %}{% block scripts %}{% endblock %}"

LANGUAGES = [{"code": "en", "name": "English", "flag": "gb.svg"}, {"code": "fr", "name": "Français", "flag": "fr.svg"}]


def _sessions():
    when = datetime(2026, 12, 1, 10, 0).astimezone().isoformat(timespec="seconds")
    return [
        {
            "id": None,
            "current": True,
            "browser": "Firefox 140",
            "os": "Linux",
            "device": "Other",
            "ip": "10.0.0.1",
            "creation_date": when,
            "last_activity": when,
        },
        {
            "id": 41,
            "current": False,
            "browser": "Chrome 120",
            "os": "Windows 11",
            "device": "PC",
            "ip": "10.0.0.2",
            "creation_date": when,
            "last_activity": when,
        },
    ]


def render(**overrides):
    environment = Environment(loader=ChoiceLoader([DictLoader({"dashboard.html": SHELL}), FileSystemLoader(UI / "templates")]), autoescape=select_autoescape())
    environment.globals.update(
        csrf_token=lambda: "csrf",
        url_for=lambda endpoint, **values: f"/static/{values['filename']}" if endpoint == "static" else f"/{endpoint}",
        _=lambda key, **kwargs: key,
    )
    environment.filters["v_safe_pattern"] = lambda value: value
    user = SimpleNamespace(get_id=lambda: "alice", email="a@example.com", list_roles=["admin"], admin=False)
    context = {
        "current_user": user,
        "request": SimpleNamespace(is_secure=True),
        "theme": "light",
        "theme_mode": "light",
        "language": "fr",
        "supported_languages": LANGUAGES,
        "ui_display": {"country_style": "flag", "editor_theme": "auto"},
        "is_totp": False,
        "totp_qr_image": "data:image/png;base64,AA==",
        "totp_secret": "ABCDEFGHIJKLMNOP",
        "totp_recovery_codes": ["aaaa-bbbb-cccc", "dddd-eeee-ffff"],
        "is_recovery_refreshed": False,
        "last_sessions": _sessions(),
        "total_sessions": 2,
        "webauthn_enabled": False,
        "webauthn_credentials": [],
        "is_readonly": False,
        "db_readonly": False,
        "script_nonce": "n",
        "style_nonce": "n",
    }
    context.update(overrides)
    return environment.get_template("profile.html").render(**context)


def group(html, name):
    """The buttons of one radio group, as ``{value: (checked, tabindex)}``."""
    found = re.findall(r'<button[^>]*data-pf-pref="%s"[^>]*>' % name, html)
    return {
        re.search(r'data-pf-value="(\w+)"', tag).group(1): (re.search(r'aria-checked="(\w+)"', tag).group(1), re.search(r'tabindex="(-?\d)"', tag).group(1))
        for tag in found
    }


# --- P1: the preferences card -----------------------------------------------------------------------------------------


def test_the_card_has_the_four_settings_and_keeps_the_theme_form():
    html = render()
    for key in ("profile.pref.theme", "profile.pref.editor", "profile.pref.language", "profile.pref.countries"):
        assert key in html
    assert 'id="theme-toggle"' in html and 'value="system"' in html


def test_the_editor_choice_defaults_to_auto_and_holds_the_only_tab_stop():
    assert group(render(), "editor_theme") == {"auto": ("true", "0"), "light": ("false", "-1"), "dark": ("false", "-1")}


def test_the_stored_country_style_is_the_checked_one():
    assert group(render(ui_display={"country_style": "code", "editor_theme": "dark"}), "country_style") == {"code": ("true", "0"), "flag": ("false", "-1")}
    assert group(render(ui_display={"country_style": "code", "editor_theme": "dark"}), "editor_theme")["dark"] == ("true", "0")


def test_the_flag_is_what_a_new_account_sees():
    assert group(render(), "country_style")["flag"] == ("true", "0")


def test_the_language_select_lists_the_supported_languages_and_selects_the_current_one():
    html = render()
    select = re.search(r'<select[^>]*id="pf-language".*?</select>', html, re.S).group(0)
    assert re.findall(r'<option[^>]*value="(\w+)"', select) == ["en", "fr"]
    assert re.search(r'<option[^>]*value="fr"[^>]*selected', select)


def test_the_example_cell_waits_for_country_flag_js_and_the_script_is_loaded():
    html = render()
    assert 'id="pf-cc-example"' in html and 'data-flag-base="/static/img/flags"' in html
    assert "js/components/country-flag.js" in html


# --- P3: sessions -------------------------------------------------------------------------------------------------------


def test_device_system_and_browser_have_their_own_columns():
    html = render()
    heads = re.findall(r'<th scope="col"[^>]*>(.*?)</th>', re.search(r"<thead>.*?</thead>", html, re.S).group(0))
    assert heads == [
        "profile.session.device",
        "profile.session.os",
        "profile.session.browser",
        "profile.session.ip_address",
        "profile.session.creation_date",
        "profile.session.last_activity",
        "profile.session.actions",
    ]
    body = re.search(r'<tbody id="sessions-page-content">.*?</tbody>', html, re.S).group(0)
    assert all(len(re.findall(r"<td", row)) == 7 for row in body.split("<tr")[1:])


def test_only_another_device_can_be_revoked():
    html = render()
    assert html.count("data-sess-revoke=") == 1
    assert 'data-sess-revoke="41"' in html
    assert 'data-bs-target="#revoke-session-confirm"' in html


def test_a_session_without_a_row_id_offers_no_revoke():
    sessions = _sessions()
    sessions[1]["id"] = None
    assert "data-sess-revoke=" not in render(last_sessions=sessions)


def test_the_revoke_dialog_posts_the_id_and_the_current_password():
    html = render()
    form = re.search(r'<form method="POST" action="/profile/revoke-session">.*?</form>', html, re.S).group(0)
    assert 'name="session_id"' in form and 'name="password"' in form and 'name="csrf_token"' in form


def test_a_read_only_database_disables_the_revoke_button():
    html = render(is_readonly=True)
    assert re.search(r'<button[^>]*data-sess-revoke="41"[^>]*disabled', html)


# --- delete account -----------------------------------------------------------------------------------------------------


def _danger(html):
    return re.search(r"<!-- Danger zone -->.*?<!-- /Danger zone -->", html, re.S).group(0)


def test_the_owner_sees_delete_account_greyed_with_the_reason():
    owner = SimpleNamespace(get_id=lambda: "root", email="", list_roles=[], admin=True)
    zone = _danger(render(current_user=owner))
    assert re.search(r'<button[^>]*id="pf-delete-account"[^>]*disabled', zone)
    assert "profile.danger.owner_reason" in zone and "profile.danger.unavailable_reason" not in zone


def test_another_account_is_told_deleting_is_not_available_yet():
    zone = _danger(render())
    assert re.search(r'<button[^>]*id="pf-delete-account"[^>]*disabled', zone)
    assert "profile.danger.unavailable_reason" in zone and "profile.danger.owner_reason" not in zone


# --- setup key and recovery codes ------------------------------------------------------------------------------------


def test_the_setup_key_is_grouped_by_four():
    assert 'value="ABCD EFGH IJKL MNOP"' in render()


def test_a_key_shorter_than_four_stays_whole():
    assert 'value="AB"' in render(totp_secret="AB")


def _modal(html):
    return (
        re.search(r'id="profile-recovery-codes".*?</div>\s*</div>\s*</div>', html, re.S).group(0)
        if False
        else html[html.index('id="profile-recovery-codes"') :]
    )


def test_fresh_recovery_codes_are_masked_with_reveal_and_download():
    html = render(is_recovery_refreshed=True, is_totp=True)
    block = _modal(html)
    assert 'data-code="aaaa-bbbb-cccc"' in block and ">••••-••••-••••<" in block
    assert ">aaaa-bbbb-cccc<" not in block, "the code must not be readable in the text before Show"
    assert "data-recovery-reveal=" in block
    assert 'data-recovery-filename="bunkerweb-recovery-codes.txt"' in block


def test_the_recovery_macro_keeps_its_plain_form_for_other_callers():
    environment = Environment(loader=FileSystemLoader(UI / "templates"), autoescape=select_autoescape())
    environment.globals["_"] = lambda key, **kwargs: key
    macro = environment.from_string(
        '{% from "components/recovery-code.html" import recovery_code %}{{ recovery_code(codes=["aaaa-bbbb-cccc"], id="x") }}'
    ).render()
    assert ">aaaa-bbbb-cccc<" in macro and "data-recovery-reveal" not in macro and "data-recovery-download" not in macro
    assert 'data-recovery-copy-target="x"' in macro


# --- /profile/revoke-session --------------------------------------------------------------------------------------------


@pytest.fixture
def api():
    client = Mock()
    client.readonly = False
    client.get_user_sessions.return_value = [{"id": 1}, {"id": 41}, {"id": 42}]
    return client


def _revoke(api, form, *, current_id=1, password_error=None, revoke_error=""):
    module = _load("profile", api)
    app = _make_app(module, "profile", user=_User())
    seen = SimpleNamespace(errors=[], flashes=[], revoked=Mock(return_value=revoke_error))
    with app.test_request_context("/profile/revoke-session", method="POST", data=form):
        session["session_id"] = current_id
        with patch.multiple(
            module,
            _current_password_error=lambda password: password_error,
            handle_error=lambda message, *a, **k: seen.errors.append(message) or "refused",
            flash=lambda message, *a, **k: seen.flashes.append(message),
            revoke_sessions=seen.revoked,
            translated=lambda key, **kwargs: None,
            current_user=SimpleNamespace(username="alice", get_id=lambda: "alice"),
        ):
            seen.result = module.revoke_one_session.__wrapped__()
    return seen


def test_another_session_of_the_account_is_revoked_then_its_row_deleted(api):
    seen = _revoke(api, {"session_id": "41", "password": "pw"})

    seen.revoked.assert_called_once_with([41])
    api.delete_user_session.assert_called_once_with("alice", 41)
    assert seen.flashes and not seen.errors
    assert api.method_calls.index(("delete_user_session", ("alice", 41), {})) > api.method_calls.index(("get_user_sessions", ("alice",), {}))


@pytest.mark.parametrize("target", ["1", "999", "abc", ""])
def test_the_current_session_and_foreign_ids_are_refused(api, target):
    seen = _revoke(api, {"session_id": target, "password": "pw"})

    assert seen.errors
    seen.revoked.assert_not_called()
    api.delete_user_session.assert_not_called()


def test_a_wrong_password_revokes_nothing(api):
    seen = _revoke(api, {"session_id": "41", "password": "bad"}, password_error=("The current password is incorrect.", 403))

    assert seen.errors == ["The current password is incorrect."]
    seen.revoked.assert_not_called()
    api.delete_user_session.assert_not_called()


def test_a_failed_revocation_leaves_the_row_in_place(api):
    seen = _revoke(api, {"session_id": "41", "password": "pw"}, revoke_error="no backend")

    assert seen.errors and "no backend" in seen.errors[0]
    api.delete_user_session.assert_not_called()


def test_a_read_only_database_refuses_before_anything_else(api):
    api.readonly = True
    seen = _revoke(api, {"session_id": "41", "password": "pw"})

    assert seen.errors
    seen.revoked.assert_not_called()


def test_the_route_is_login_protected_and_a_get_is_not_routed():
    source = (UI / "routes" / "profile.py").read_text(encoding="utf-8")
    block = source[: source.index("def revoke_one_session(")].rsplit("@profile.route", 1)[-1]
    assert block.count("@login_required") == 1 and 'methods=["POST"]' in block


def test_the_session_list_names_each_row_so_the_page_can_revoke_it(api):
    module = _load("profile", api)
    module.parse = lambda ua: SimpleNamespace(get_browser=lambda: "B", get_os=lambda: "O", get_device=lambda: "D")
    now = datetime.now().astimezone().isoformat()
    api.get_user_sessions.return_value = [
        {"id": 1, "ip": "1", "user_agent": "", "creation_date": now, "last_activity": now},
        {"id": 41, "ip": "2", "user_agent": "", "creation_date": now, "last_activity": now},
    ]
    app = _make_app(module, "profile")
    app.config["PERMANENT_SESSION_LIFETIME"] = __import__("datetime").timedelta(hours=12)
    with app.test_request_context("/profile"):
        session["session_id"] = 1
        with patch.object(module, "current_user", SimpleNamespace(username="alice")):
            rows = list(module.get_last_sessions(1, 10)[0])

    assert [(row["id"], row["current"]) for row in rows] == [(1, True), (41, False)]
