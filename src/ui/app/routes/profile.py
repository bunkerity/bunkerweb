from contextlib import suppress
from datetime import datetime
from typing import Dict, Generator, Optional, Tuple, Union
from flask import Blueprint, Response, current_app, jsonify, redirect, render_template, request, stream_with_context, url_for, session
from flask_login import current_user, login_required
from user_agents import parse

from app import login_throttle
from app.models.totp import totp as TOTP
from app.models.webauthn import WebauthnCeremonyError, WebauthnDisabledError, webauthn as WEBAUTHN

from app.dependencies import API_CLIENT
from app.i18n import translated
from app.api_client import ApiClientError, ApiUnavailableError
from app.utils import LOGGER, MAX_PASSWORD_BYTES, USER_PASSWORD_RX, flash, gen_password_hash, password_exceeds_bcrypt_limit, revoke_sessions

from app.routes.preferences import SESSION_KEYS as PREFERENCE_SESSION_KEYS, THEME_MODE_KEY, ui_display
from app.routes.utils import cors_required, handle_error, verify_data_in_form

profile = Blueprint("profile", __name__)

# The enrolment secret is a *candidate*: minted for the QR code, promoted to the user's real secret
# only once they prove they scanned it. Two properties have to hold at once, and the original code
# held neither.
#
# **It must survive re-rendering the page.** `/profile` used to mint a new secret on every GET, so
# any second render — a second tab, a refresh, a reload the product issues itself — silently
# replaced the secret behind the QR the user was already looking at. The code from their
# authenticator app was then checked against a secret that had never been displayed, and enrolment
# could not be completed at all. Minting only when there is no candidate makes the flow immune to
# any number of concurrent loads, which is the property that matters; "it works once the extra
# render is gone" is not the same thing and would break again the next time something re-rendered.
#
# **It must not be supplied by the client.** The enrolment form posts `secret_token`, and verifying
# against *that* would be the small fix — and would let anyone who can get a user to submit a
# crafted form enrol a secret of the attacker's choosing, which is an account takeover dressed as a
# convenience. The candidate is only ever read back out of the server-side session, keyed to the
# user it was minted for so a session that outlives a user change cannot hand the next one a
# foreign secret.


def _current_password_error(password: str) -> Optional[Tuple[str, int]]:
    """``None`` when ``password`` is the current user's, else ``(message, HTTP status)`` to refuse with.

    The current-password prompts of this page are a password oracle for whoever holds a session, so they share
    the login throttle: a wrong password counts for the username and the client IP, and a lock refuses the check
    (right password included) with the same message the login form gives. A right password clears nothing: only a
    complete login does.
    """
    username = current_user.get_id()
    refused = login_throttle.refusal(API_CLIENT, username, request.remote_addr)
    if refused:
        return refused.message, refused.status
    if current_user.check_password(password):
        return None
    login_throttle.record_failure(API_CLIENT, username, request.remote_addr)
    return translated("profile.flash.current_password_incorrect") or "The current password is incorrect.", 403


def _stored_totp_candidate() -> str:
    """The enrolment secret currently in flight for this user, or `""` when there is none."""
    if session.get("tmp_totp_user") != current_user.get_id():
        return ""
    return session.get("tmp_totp_secret", "")


def _issue_totp_candidate() -> str:
    """The secret to put behind the QR code — the one already in flight, or a fresh one."""
    secret = _stored_totp_candidate()
    if not secret:
        secret = TOTP.generate_totp_secret()
        session["tmp_totp_secret"] = secret
        session["tmp_totp_user"] = current_user.get_id()
    return secret


def _discard_totp_candidate() -> str:
    """Consume the candidate so the next enrolment starts from a fresh secret."""
    secret = _stored_totp_candidate()
    session.pop("tmp_totp_secret", None)
    session.pop("tmp_totp_user", None)
    return secret


def _list_credentials() -> list:
    """The current user's registered WebAuthn credentials, empty when the API is unreachable."""
    if not WEBAUTHN.enabled:
        return []
    try:
        return API_CLIENT.get_user_webauthn_credentials(current_user.get_id())
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.error(f"Couldn't list the passkeys: {e.message}")
        return []


def get_last_sessions(page: int, per_page: int) -> Tuple[Generator[Dict[str, Union[str, bool]], None, None], int]:
    db_sessions = API_CLIENT.get_user_sessions(current_user.username, session.get("session_id"))
    # A session idle for longer than its lifetime has expired from the store, and no request ever
    # closes its row: last_activity is refreshed on every request, so such a row is dead (N-M2).
    # Naive values are read as local time, like _fmt_dt below does.
    cutoff = datetime.now().astimezone() - current_app.config["PERMANENT_SESSION_LIFETIME"]

    def _live(db_session: dict) -> bool:
        with suppress(Exception):
            return db_session["id"] == session.get("session_id") or datetime.fromisoformat(db_session["last_activity"]).astimezone() >= cutoff
        return True

    db_sessions = [db_session for db_session in db_sessions if _live(db_session)]
    total_sessions = len(db_sessions)
    if "session_id" not in session:
        total_sessions += 1

    if total_sessions <= per_page:
        per_page = total_sessions
        page = 1
    elif total_sessions <= (page - 1) * per_page:
        page = total_sessions // per_page

    def session_generator(page: int, per_page: int):
        additional_sessions = []
        if page == 1 and "session_id" not in session and per_page > 1:
            per_page -= 1
            additional_sessions.append(session)

        for db_session in additional_sessions + db_sessions[(page - 1) * per_page : page * per_page]:  # noqa: E203
            # Support both DB session dicts and the current Flask session object which may miss some keys
            ua_raw = db_session.get("user_agent", "") if isinstance(db_session, dict) else str(db_session.get("user_agent", ""))
            ua_data = parse(ua_raw or "")

            # ISO 8601 with its offset: the page formats it in the browser's locale and time zone
            # (bwFormatDateTime), like every other date of the UI, instead of the server's zone.
            def _fmt_dt(dt_val):
                with suppress(Exception):
                    if isinstance(dt_val, str):
                        dt_val = datetime.fromisoformat(dt_val)
                    if isinstance(dt_val, datetime):
                        return dt_val.astimezone().isoformat(timespec="seconds")
                return datetime.now().astimezone().isoformat(timespec="seconds")

            creation_dt = db_session.get("creation_date") if isinstance(db_session, dict) else None
            last_activity_dt = db_session.get("last_activity") if isinstance(db_session, dict) else None

            yield {
                # The row id lets the owner revoke this one session; the current session cannot be revoked here (logout does that).
                "id": db_session.get("id") if isinstance(db_session, dict) else None,
                "current": (
                    db_session.get("id") == session.get("session_id") if isinstance(db_session, dict) and "session_id" in session else "id" not in db_session
                ),
                "browser": ua_data.get_browser(),
                "os": ua_data.get_os(),
                "device": ua_data.get_device(),
                "ip": (db_session.get("ip") if isinstance(db_session, dict) else session.get("ip", "-")) or "-",
                "creation_date": _fmt_dt(creation_dt),
                "last_activity": (
                    _fmt_dt(last_activity_dt)
                    if isinstance(db_session, dict) and "id" in db_session
                    else datetime.now().astimezone().isoformat(timespec="seconds")
                ),
            }

    return session_generator(page, per_page), total_sessions


@profile.route("/profile", methods=["GET"])
@login_required
def profile_page():
    totp_qr_image = ""
    # An enrolment secret kept in the session may have been encrypted under keys the UI no longer holds (restart with new TOTP keys): start over instead of failing
    stored_candidate = _stored_totp_candidate()
    if stored_candidate:
        try:
            TOTP.get_totp_pretty_key(stored_candidate)
        except (KeyError, ValueError, TypeError):
            _discard_totp_candidate()
    if not bool(current_user.totp_secret):
        totp_qr_image = TOTP.generate_qrcode(current_user.get_id(), _issue_totp_candidate())

    last_sessions, total_sessions = get_last_sessions(1, 3)

    return render_template(
        "profile.html",
        is_totp=bool(current_user.totp_secret),
        totp_qr_image=totp_qr_image,
        totp_recovery_codes=session.pop("decrypted_recovery_codes", current_user.list_recovery_codes),
        is_recovery_refreshed=session.pop("totp_refreshed", False),
        totp_secret=TOTP.get_totp_pretty_key(_stored_totp_candidate()),
        last_sessions=last_sessions,
        total_sessions=total_sessions,
        webauthn_enabled=WEBAUTHN.enabled,
        webauthn_credentials=_list_credentials(),
        ui_display=ui_display(current_user.get_id()),
    )


@profile.route("/profile/sessions", methods=["GET"])
@login_required
@cors_required
def get_sessions():
    page = request.args.get("page", 1, type=int)

    if page < 1:
        return Response("Invalid page number", status=400)

    session_generator = get_last_sessions(page, 3)[0]

    def generate_stream():
        yield "["
        first = True
        for session_data in session_generator:
            if not first:
                yield ","
            first = False
            yield jsonify(session_data).get_data(as_text=True)
        yield "]"

    return Response(stream_with_context(generate_stream()), content_type="application/json")


@profile.route("/profile/totp-refresh", methods=["POST"])
@login_required
def totp_refresh():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    if not bool(current_user.totp_secret):
        return handle_error(translated("profile.flash.two_factor_authentication_not_enabled") or "Two-factor authentication is not enabled.", "profile")

    invalid = verify_data_in_form(
        data={"password": None},
        err_message=translated("profile.flash.missing_current_password_parameter_profile_totp")
        or "Missing current password parameter on /profile/totp-refresh.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    password_error = _current_password_error(request.form["password"])
    if password_error:
        return handle_error(password_error[0], "profile")

    totp_recovery_codes = TOTP.generate_recovery_codes()

    try:
        API_CLIENT.refresh_recovery_codes(current_user.get_id(), totp_recovery_codes)
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(
            translated("profile.flash.couldn_t_refresh_recovery_codes", message=e.message) or f"Couldn't refresh the recovery codes: {e.message}", "profile"
        )

    session["totp_refreshed"] = True
    session["decrypted_recovery_codes"] = totp_recovery_codes

    flash(
        translated("profile.flash.recovery_codes_have_successfully_refreshed_old")
        or "The recovery codes have been successfully refreshed. The old ones are no longer valid."
    )
    return redirect(url_for("profile.profile_page") + "#security")


@profile.route("/profile/totp-disable", methods=["POST"])
@login_required
def totp_disable():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    if not bool(current_user.totp_secret):
        return handle_error(translated("profile.flash.two_factor_authentication_not_enabled") or "Two-factor authentication is not enabled.", "profile")

    invalid = verify_data_in_form(
        data={"password": None},
        err_message=translated("profile.flash.missing_current_password_parameter_profile_totp_2")
        or "Missing current password parameter on /profile/totp-disable.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    password_error = _current_password_error(request.form["password"])
    if password_error:
        return handle_error(password_error[0], "profile")

    invalid = verify_data_in_form(
        data={"totp_token": None},
        err_message=translated("profile.flash.missing_totp_token_parameter_profile_totp") or "Missing totp token parameter on /profile/totp-enable.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    # No candidate is in flight here — TOTP is already enabled — so this checks the *enrolled*
    # secret. Passing None says that outright; the old `session.get("tmp_totp_secret", "")` reached
    # the same place only because `verify_totp` falls back to the user's secret on an empty one.
    if not TOTP.verify_totp(request.form["totp_token"], totp_secret=None, user=current_user) and not TOTP.verify_recovery_code(
        request.form["totp_token"], user=current_user
    ):
        return handle_error(translated("totp.flash.token_invalid") or "The token is invalid.", "profile")

    try:
        API_CLIENT.update_user(
            current_user.get_id(),
            totp_secret=None,
            theme=current_user.theme,
            method=current_user.method,
            language=current_user.language,
        )
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(
            translated("profile.flash.couldn_t_disable_two_factor_authentication", message=e.message)
            or f"Couldn't disable the two-factor authentication: {e.message}",
            "profile",
        )

    session["mfa_validated"] = False

    flash(translated("profile.flash.two_factor_authentication_has_successfully_disabled") or "The two-factor authentication has been successfully disabled.")
    return redirect(url_for("profile.profile_page") + "#security")


@profile.route("/profile/totp-enable", methods=["POST"])
@login_required
def totp_enable():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    if bool(current_user.totp_secret):
        return handle_error(translated("profile.flash.two_factor_authentication_already_enabled") or "Two-factor authentication is already enabled.", "profile")

    invalid = verify_data_in_form(
        data={"password": None},
        err_message=translated("profile.flash.missing_current_password_parameter_profile_totp_3")
        or "Missing current password parameter on /profile/totp-enable.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid
    invalid = verify_data_in_form(
        data={"totp_token": None},
        err_message=translated("profile.flash.missing_totp_token_parameter_profile_totp") or "Missing totp token parameter on /profile/totp-enable.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    password_error = _current_password_error(request.form["password"])
    if password_error:
        return handle_error(password_error[0], "profile")

    candidate = _stored_totp_candidate()
    if not candidate:
        # Nothing in flight: the session was cleared, or this POST never had a matching render.
        # Saying so beats falling through to `verify_totp`, which would treat an empty secret as
        # "check the enrolled one" and look up a secret that does not exist yet.
        return handle_error(
            translated("profile.flash.two_factor_enrolment_expired_reload_page")
            or "The two-factor enrolment expired. Reload the page and scan the new QR code.",
            "profile",
        )

    if not TOTP.verify_totp(request.form["totp_token"], totp_secret=candidate, user=current_user) and not TOTP.verify_recovery_code(
        request.form["totp_token"], user=current_user
    ):
        return handle_error(translated("totp.flash.token_invalid") or "The token is invalid.", "profile")

    totp_recovery_codes = TOTP.generate_recovery_codes()
    totp_secret = _discard_totp_candidate()

    try:
        API_CLIENT.update_user(
            current_user.get_id(),
            totp_secret=totp_secret,
            theme=current_user.theme,
            totp_recovery_codes=totp_recovery_codes,
            method=current_user.method,
            language=current_user.language,
        )
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(
            translated("profile.flash.couldn_t_enable_two_factor_authentication", message=e.message)
            or f"Couldn't enable the two-factor authentication: {e.message}",
            "profile",
        )

    session["mfa_validated"] = True
    session["totp_refreshed"] = True
    session["decrypted_recovery_codes"] = totp_recovery_codes

    flash(translated("profile.flash.two_factor_authentication_has_successfully_enabled") or "The two-factor authentication has been successfully enabled.")
    return redirect(url_for("profile.profile_page") + "#security")


@profile.route("/profile/edit", methods=["POST"])
@login_required
def edit_profile():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    user_data = {
        "username": current_user.get_id(),
        "email": current_user.email,
        "totp_secret": current_user.totp_secret,
        "method": current_user.method,
        "theme": current_user.theme,
        "language": current_user.language,
    }

    if "username" in request.form:
        invalid = verify_data_in_form(
            data={"password": None},
            err_message=translated("profile.flash.missing_current_password_parameter_profile_edit") or "Missing current password parameter on /profile/edit.",
            redirect_url="profile",
        )
        if invalid is not True:
            return invalid

        password_error = _current_password_error(request.form["password"])
        if password_error:
            return handle_error(password_error[0], "profile")

        invalid = verify_data_in_form(
            data={"email": None},
            err_message=translated("profile.flash.missing_email_parameter_profile_edit") or "Missing email parameter on /profile/edit.",
            redirect_url="profile",
        )
        if invalid is not True:
            return invalid

        # An EMPTY field is a change too: it clears the address. The old `request.form["email"] and`
        # gate skipped it and then reported "successfully updated" with the address still stored
        # (QA-UI M16). Cleared as "", not None: the users API skips a None field on PATCH.
        if request.form["email"] != (current_user.email or ""):
            if len(request.form["email"]) > 256:
                return handle_error(
                    translated("profile.flash.email_too_long_must_less_than") or "The email is too long. It must be less than 256 characters.", "profile"
                )
            user_data["email"] = request.form["email"]

        if request.form["username"] and request.form["username"] != current_user.get_id():
            if len(request.form["username"]) > 256:
                return handle_error(
                    translated("profile.flash.username_too_long_must_less_than") or "The username is too long. It must be less than 256 characters.", "profile"
                )
            user_data["username"] = request.form["username"]

        if request.form["email"] == (current_user.email or "") and request.form["username"] == current_user.get_id():
            return handle_error(
                translated("profile.flash.username_email_are_same_current_ones") or "The username and email are the same as the current ones.", "profile"
            )
    elif "new_password" in request.form:
        invalid = verify_data_in_form(
            data={"password": None},
            err_message=translated("profile.flash.missing_current_password_parameter_profile_edit") or "Missing current password parameter on /profile/edit.",
            redirect_url="profile",
        )
        if invalid is not True:
            return invalid

        password_error = _current_password_error(request.form["password"])
        if password_error:
            return handle_error(password_error[0], "profile")

        invalid = verify_data_in_form(
            data={"new_password_confirm": None},
            err_message=translated("profile.flash.missing_new_password_confirm_parameter_profile")
            or "Missing new password confirm parameter on /profile/edit.",
            redirect_url="profile",
        )
        if invalid is not True:
            return invalid

        if request.form["new_password"] != request.form["new_password_confirm"]:
            return handle_error(
                translated("profile.flash.passwords_do_not_match_confirm_password") or "The passwords do not match the confirm password.", "profile"
            )
        elif not USER_PASSWORD_RX.match(request.form["new_password"]):
            return handle_error(
                translated("profile.flash.new_password_not_strong_enough_must")
                or "The new password is not strong enough. It must contain at least 8 characters, including at least 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character (#@?!$%^&*-).",
                "profile",
            )
        elif password_exceeds_bcrypt_limit(request.form["new_password"]):
            LOGGER.warning(
                f"Rejected password change for user {current_user.get_id()}: new password is "
                f"{len(request.form['new_password'].encode('utf-8'))} bytes, over bcrypt's {MAX_PASSWORD_BYTES}-byte limit."
            )
            return handle_error(
                translated("profile.flash.new_password_too_long_must_not", MAX_PASSWORD_BYTES=MAX_PASSWORD_BYTES)
                or f"The new password is too long. It must not exceed {MAX_PASSWORD_BYTES} bytes (bcrypt's hard limit); "
                "accented or emoji characters count as several bytes each.",
                "profile",
            )
        elif current_user.check_password(request.form["new_password"]):
            return handle_error(translated("profile.flash.new_password_same_current_one") or "The new password is the same as the current one.", "profile")

        user_data["password"] = gen_password_hash(request.form["new_password"])
    elif "theme" in request.form:
        # The form posts the MODE (#3820). "system" is stored as a per-user preference and
        # leaves bw_ui_users.theme alone -- the column keeps the last resolved light|dark so
        # the server-rendered first paint stays correct and THEMES_ENUM never has to grow a
        # third value (which would be an Alembic revision on four dialects for a comfort
        # setting). The browser writes the freshly resolved value through POST /set_theme.
        if request.form["theme"] not in ("dark", "light", "system"):
            return handle_error(translated("profile.flash.theme_invalid") or "The theme is invalid.", "profile")

        theme_mode = request.form["theme"]
        if theme_mode == "system":
            try:
                API_CLIENT.update_user_preferences(current_user.get_id(), THEME_MODE_KEY, {"mode": "system"})
            except (ApiClientError, ApiUnavailableError) as e:
                return handle_error(
                    translated("profile.flash.couldn_t_update_user", value=current_user.get_id(), message=e.message)
                    or f"Couldn't update the {current_user.get_id()} user: {e.message}",
                    "profile",
                )
            session.pop(PREFERENCE_SESSION_KEYS[THEME_MODE_KEY], None)
            # Same confirmation every other branch gives: the column is deliberately left
            # holding the last resolved value, but from the user's side the profile did change.
            flash(translated("profile.flash.profile_has_successfully_updated") or "The profile has been successfully updated.")
            return redirect(url_for("profile.profile_page"))

        user_data["theme"] = theme_mode
        try:
            API_CLIENT.update_user_preferences(current_user.get_id(), THEME_MODE_KEY, {"mode": theme_mode})
        except (ApiClientError, ApiUnavailableError) as e:
            return handle_error(
                translated("profile.flash.couldn_t_update_user", value=current_user.get_id(), message=e.message)
                or f"Couldn't update the {current_user.get_id()} user: {e.message}",
                "profile",
            )
        session.pop(PREFERENCE_SESSION_KEYS[THEME_MODE_KEY], None)
    else:
        return handle_error(translated("profile.flash.no_fields_updated") or "No fields were updated.", "profile")

    try:
        api_data = {k: (v.decode("utf-8") if isinstance(v, bytes) else v) for k, v in user_data.items()}
        API_CLIENT.update_user(api_data.pop("username"), **api_data, old_username=current_user.get_id())
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(
            translated("profile.flash.couldn_t_update_user", value=current_user.get_id(), message=e.message)
            or f"Couldn't update the {current_user.get_id()} user: {e.message}",
            "profile",
        )

    if user_data["email"] != current_user.email and user_data["username"] == current_user.get_id():
        # Only the address changed: say so, so the save reads as done (the generic line names no field).
        flash(translated("profile.flash.email_updated") or "Your email address has been saved.")
    else:
        flash(translated("profile.flash.profile_has_successfully_updated") or "The profile has been successfully updated.")

    if "new_password" in request.form:
        # A password change has to take the user's other sessions with it. Without this, someone who
        # changed their password *because* they believed it had leaked kept every session an attacker
        # already held -- live for up to SESSION_ABSOLUTE_HOURS -- behind a success message that said
        # nothing had survived.
        try:
            other_ids = [
                db_session["id"] for db_session in API_CLIENT.get_user_sessions(current_user.username) if db_session["id"] != session.get("session_id")
            ]
            err = revoke_sessions(other_ids)
        except (ApiClientError, ApiUnavailableError) as e:
            err = e.message

        if err:
            # Deliberate divergence from dev 9603eeb84, which logs and continues. Keep both halves:
            #  * the log line reaches an operator who is not watching, while the only person who can
            #    act -- log out everywhere, rotate again, call support -- is the user, and they would
            #    otherwise be looking at an unqualified success message;
            #  * the redirect goes to /profile rather than /logout because logout.py calls
            #    session.clear(), which destroys Flask's _flashes *and* our own
            #    session["flash_messages"] -- a warning flashed on the way out is never rendered
            #    (measured: .cache/results-2026-08-20/flash-survives-logout.py). /profile is also
            #    where "Wipe other sessions" is, i.e. the action this warning asks for.
            # The password change itself stands either way; it already succeeded above.
            LOGGER.error(f"Couldn't revoke the other sessions after the password change: {err}")
            flash(
                translated("profile.flash.password_changed_but_other_sessions_could")
                or "Your password was changed, but your other sessions could not be revoked. "
                'Use "Wipe other sessions" below and check the list of active sessions.',
                "error",
            )
            # Returning here also means the session rows are deliberately NOT deleted. It is the
            # revocation that stops a session, not the row: deleting the rows now would remove the
            # list the user needs in order to act, while ending exactly nothing. Not an omission.
            return redirect(url_for("profile.profile_page") + "#sessions")

        try:
            API_CLIENT.delete_user_sessions(current_user.username, keep_session_id=session.get("session_id"))
        except (ApiClientError, ApiUnavailableError) as e:
            # They are revoked already, so what is left stale is the session *list*, not a usable
            # session. Worth a log line, not worth stranding the user after a successful change.
            LOGGER.error(f"Couldn't delete the other session rows after the password change: {e.message}")

        # The success flash above cannot survive logout_page()'s session.clear(), so the only
        # acknowledgement the user would otherwise get is silence on the login page. The reason
        # rides out in the URL instead and login.py renders it -- see LOGIN_NOTICES.
        return redirect(url_for("logout.logout_page", reason="password_changed"))

    return redirect(url_for("profile.profile_page"))


@profile.route("/profile/wipe-other-sessions", methods=["POST"])
@login_required
def wipe_old_sessions():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    invalid = verify_data_in_form(
        data={"password": None},
        err_message=translated("profile.flash.missing_current_password_parameter_profile_wipe")
        or "Missing current password parameter on /profile/wipe-other-sessions.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    password_error = _current_password_error(request.form["password"])
    if password_error:
        return handle_error(password_error[0], "profile")

    try:
        other_ids = [db_session["id"] for db_session in API_CLIENT.get_user_sessions(current_user.username) if db_session["id"] != session.get("session_id")]
        # Revoke before deleting: the ids come from the rows we are about to remove, and a failure
        # here must abort rather than leave sessions deleted server-side but still presentable.
        err = revoke_sessions(other_ids)
        if err:
            return handle_error(translated("profile.flash.couldn_t_revoke_other_sessions", err=err) or f"Couldn't revoke the other sessions: {err}", "profile")
        API_CLIENT.delete_user_sessions(current_user.username, keep_session_id=session.get("session_id"))
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(
            translated("profile.flash.couldn_t_wipe_other_sessions", message=e.message) or f"Couldn't wipe the other sessions: {e.message}", "profile"
        )

    flash(translated("profile.flash.other_sessions_have_successfully_wiped") or "The other sessions have been successfully wiped.")
    return redirect(url_for("profile.profile_page") + "#sessions")


@profile.route("/profile/revoke-session", methods=["POST"])
@login_required
def revoke_one_session():
    """Sign one other device out. Same gate as "wipe other sessions": the current password."""
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    invalid = verify_data_in_form(
        data={"password": None, "session_id": None},
        err_message=translated("profile.flash.missing_parameters_profile_revoke_session") or "Missing parameters on /profile/revoke-session.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    password_error = _current_password_error(request.form["password"])
    if password_error:
        return handle_error(password_error[0], "profile")

    try:
        target = int(request.form["session_id"])
    except ValueError:
        target = None
    if target is None or target == session.get("session_id"):
        return handle_error(translated("profile.flash.session_not_found") or "That session does not exist or is the one you are using.", "profile")

    try:
        # Scoped to the account: an id that is not one of this user's rows is refused, whatever the form says.
        if target not in {db_session["id"] for db_session in API_CLIENT.get_user_sessions(current_user.username)}:
            return handle_error(translated("profile.flash.session_not_found") or "That session does not exist or is the one you are using.", "profile")
        # Revoke before deleting, as for the wipe: a failed revocation must leave the row in place.
        err = revoke_sessions([target])
        if err:
            return handle_error(translated("profile.flash.couldn_t_revoke_session", err=err) or f"Couldn't revoke the session: {err}", "profile")
        API_CLIENT.delete_user_session(current_user.username, target)
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(translated("profile.flash.couldn_t_revoke_session", err=e.message) or f"Couldn't revoke the session: {e.message}", "profile")

    flash(translated("profile.flash.session_has_successfully_revoked") or "The session has been successfully revoked.")
    return redirect(url_for("profile.profile_page") + "#sessions")


# ── Passkeys and security keys ──────────────────────────────────────
#
# Enrollment is gated on the current password, the same inline re-authentication every other
# sensitive action on this page uses.


@profile.route("/profile/webauthn/register/options", methods=["POST"])
@login_required
@cors_required
def webauthn_register_options():
    if API_CLIENT.readonly:
        return jsonify({"message": "Database is in read-only mode"}), 403

    password_error = _current_password_error((request.get_json(silent=True) or {}).get("password", ""))
    if password_error:
        return jsonify({"message": password_error[0]}), password_error[1]

    try:
        options, user_handle = WEBAUTHN.registration_options(current_user.get_id(), _list_credentials())
    except WebauthnDisabledError:
        return jsonify({"message": "WebAuthn is not configured"}), 404

    # Kept server-side: the handle must be the one we issued, not one the browser echoes back.
    session["webauthn_pending_handle"] = user_handle

    return current_app.response_class(options, mimetype="application/json")


@profile.route("/profile/webauthn/register/verify", methods=["POST"])
@login_required
@cors_required
def webauthn_register_verify():
    if API_CLIENT.readonly:
        return jsonify({"message": "Database is in read-only mode"}), 403

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("credential"), dict):
        return jsonify({"message": "Malformed registration response"}), 400

    user_handle = session.pop("webauthn_pending_handle", None)
    if not user_handle:
        return jsonify({"message": "No pending registration"}), 400

    name = (payload.get("name") or "").strip()[:256] or "Passkey"

    try:
        verified = WEBAUTHN.verify_registration(payload["credential"])
    except WebauthnDisabledError:
        return jsonify({"message": "WebAuthn is not configured"}), 404
    except WebauthnCeremonyError as e:
        WEBAUTHN.log_failure(str(e))
        return jsonify({"message": "Couldn't register this passkey, please try again"}), 400

    transports = (payload["credential"].get("response") or {}).get("transports") or None

    try:
        API_CLIENT.create_user_webauthn_credential(current_user.get_id(), user_handle=user_handle, name=name, transports=transports, **verified)
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.error(f"Couldn't save the passkey: {e.message}")
        return jsonify({"message": f"Couldn't save this passkey: {e.message}"}), 400

    # Enrolling from an authenticated session proves the same thing the second factor would.
    session["mfa_validated"] = True

    LOGGER.info(f"User {current_user.get_id()} registered a new passkey ({name})")
    flash(translated("profile.flash.passkey_has_successfully_registered") or "The passkey has been successfully registered.")
    return jsonify({"redirect": url_for("profile.profile_page") + "#security"})


@profile.route("/profile/webauthn/rename", methods=["POST"])
@login_required
def webauthn_rename():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    invalid = verify_data_in_form(
        data={"credential_id": None, "name": None},
        err_message=translated("profile.flash.missing_parameters_profile_webauthn_rename") or "Missing parameters on /profile/webauthn/rename.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    name = request.form["name"].strip()[:256]
    if not name:
        return handle_error(translated("profile.flash.passkey_name_cannot_empty") or "The passkey name cannot be empty.", "profile")

    try:
        API_CLIENT.update_user_webauthn_credential(current_user.get_id(), request.form["credential_id"], name=name)
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(translated("profile.flash.couldn_t_rename_passkey", message=e.message) or f"Couldn't rename the passkey: {e.message}", "profile")

    flash(translated("profile.flash.passkey_has_successfully_renamed") or "The passkey has been successfully renamed.")
    return redirect(url_for("profile.profile_page") + "#security")


@profile.route("/profile/webauthn/delete", methods=["POST"])
@login_required
def webauthn_delete():
    if API_CLIENT.readonly:
        return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "profile")

    invalid = verify_data_in_form(
        data={"credential_id": None, "password": None},
        err_message=translated("profile.flash.missing_parameters_profile_webauthn_delete") or "Missing parameters on /profile/webauthn/delete.",
        redirect_url="profile",
    )
    if invalid is not True:
        return invalid

    password_error = _current_password_error(request.form["password"])
    if password_error:
        return handle_error(password_error[0], "profile")

    try:
        API_CLIENT.delete_user_webauthn_credential(current_user.get_id(), request.form["credential_id"])
    except (ApiClientError, ApiUnavailableError) as e:
        return handle_error(translated("profile.flash.couldn_t_delete_passkey", message=e.message) or f"Couldn't delete the passkey: {e.message}", "profile")

    flash(translated("profile.flash.passkey_has_successfully_deleted") or "The passkey has been successfully deleted.")
    return redirect(url_for("profile.profile_page") + "#security")
