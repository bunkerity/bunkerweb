from datetime import datetime
from os import getenv
from secrets import token_urlsafe

from bcrypt import checkpw
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for
from flask_babel import force_locale
from flask_login import current_user, login_user
from markupsafe import Markup

from app import login_throttle
from app.dependencies import API_CLIENT
from app.api_client import ApiClientError, ApiUnavailableError
from app.i18n import translated
from app.lang_config import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGE_CODES, babel_locale
from app.routes.preferences import dismissed_notices
from app.routes.utils import cors_required
from app.utils import BISCUIT_PRIVATE_KEY_FILE, LOGGER, LOGIN_NOTICES, MAX_PASSWORD_BYTES, flash, gen_password_hash, loggable_username, _sanitize_internal_next
from app.models.biscuit import BiscuitTokenFactory, PrivateKey
from app.models.models import UiUsers
from app.models.session_cookie import REMEMBER_ME_KEY
from app.models.webauthn import WebauthnCeremonyError, WebauthnDisabledError, webauthn as WEBAUTHN

login = Blueprint("login", __name__)

# Deliberately identical for every passkey failure: telling "unknown credential" apart from "bad
# signature" would leak whether an account exists.
GENERIC_PASSKEY_ERROR = "Couldn't sign you in with a passkey, please try again"

# A valid bcrypt hash nothing will ever match, so an unknown username still pays bcrypt's cost
# before the login route answers. Without it, `checkpw` is skipped entirely for a nonexistent
# username (Python's `and` short-circuits on `user_data` being falsy) and the response comes back
# far faster than for a real username with a wrong password -- a timing oracle independent of, and
# left standing by, the response-body fix below (security, 2026-09-25).
_DUMMY_PASSWORD_HASH = gen_password_hash(token_urlsafe(32)).decode("utf-8")


def _safe_next() -> str:
    """Resolve the post-login redirect target, fail-closed to home."""
    raw_next = request.args.get("next") or request.form.get("next") or ""
    # Support nested ?next= chaining
    if "?next=" in raw_next:
        raw_next = raw_next.split("?next=")[-1]

    try:
        return _sanitize_internal_next(raw_next, url_for("home.home_page"))
    except ValueError:
        return url_for("home.home_page")


def _establish_session(ui_user: UiUsers, user_data: dict, *, mfa_done: bool, remember_me: bool) -> bool:
    """Log the user in and build a fresh, fully-populated session.

    Shared by the password flow and the passwordless passkey flow so the session regeneration,
    session-id bookkeeping, remember-me handling and Biscuit token minting can't drift apart.

    `mfa_done` marks strong authentication as already complete: true for a passkey assertion, whose
    user verification happens inside the ceremony, false after a password, which may still owe a
    second factor.
    """
    # Regenerate the session to mitigate session fixation
    session.clear()  # Clear the current session
    current_app.session_interface.regenerate(session)  # Regenerate the session ID

    # log the user in
    session["creation_date"] = datetime.now().astimezone()
    session["ip"] = request.remote_addr
    session["user_agent"] = request.headers.get("User-Agent")
    session["mfa_validated"] = mfa_done
    session["flash_messages"] = []
    current_app.session_interface.regenerate(session)  # now non-empty -> sid actually rotates
    session.modified = True

    try:
        session["session_id"] = API_CLIENT.mark_user_login(ui_user.username, session["ip"], session["user_agent"])
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.error(f"Couldn't mark the user login: {e.message}")

    if remember_me:
        session.permanent = True
    # Read by the session cookie (models/session_cookie.py): only a remembered login gets a cookie that outlives the browser.
    # The server-side session is permanent either way, so its lifetime and Flask-Login session protection are unchanged.
    session[REMEMBER_ME_KEY] = remember_me

    # No remember= on purpose: the Flask-Login remember cookie is disabled (see main.py).
    # "Remember me" is REMEMBER_ME_KEY above, i.e. a persistent browser cookie.
    if not login_user(ui_user):
        return False

    # Generate and add Biscuit token to session
    try:
        if BISCUIT_PRIVATE_KEY_FILE.exists():
            private_key = PrivateKey(BISCUIT_PRIVATE_KEY_FILE.read_text().strip())
            token_factory = BiscuitTokenFactory(private_key)
            role = "super_admin" if user_data.get("admin") else (user_data.get("roles") or ["user"])[0]
            session["biscuit_token"] = token_factory.create_token_for_role(role, ui_user.username).to_base64()
        else:
            LOGGER.warning("BISCUIT_PRIVATE_KEY_PATH not configured, skipping Biscuit token generation")
    except Exception as e:
        LOGGER.error(f"Failed to create Biscuit token: {e}")

    return True


def _user_from_auth_data(user_data: dict) -> UiUsers:
    return UiUsers(
        username=user_data["username"],
        email=user_data.get("email"),
        password=user_data.get("password") or "",
        method=user_data.get("method", "manual"),
        admin=user_data.get("admin", False),
        theme=user_data.get("theme", "light"),
        language=user_data.get("language", "en"),
        totp_secret=user_data.get("totp_secret"),
    )


def _remember_me_requested() -> bool:
    always_remember = getenv("ALWAYS_REMEMBER", "no").lower() == "yes"
    if always_remember:
        LOGGER.info("ALWAYS_REMEMBER is set to yes, so the sessions will always be remembered")
        return True
    return request.form.get("remember-me") == "on"


@login.route("/login", methods=["GET", "POST"])
def login_page():
    try:
        admin_user = API_CLIENT.get_admin_user(auth=True)
    except (ApiClientError, ApiUnavailableError):
        admin_user = None

    if not admin_user:
        # Looked up, never echoed: whatever is in the query string must not reach the page.
        reason = request.args.get("reason", "")
        return redirect(url_for("setup.setup_page", reason=reason) if reason in LOGIN_NOTICES else url_for("setup.setup_page"))
    elif current_user.is_authenticated:  # type: ignore
        return redirect(url_for("home.home_page"))

    # /logout's own `Clear-Site-Data: "cookies"` header wipes any session write made on that
    # SAME response before this redirect is ever followed, so the language the user was just
    # seeing cannot travel as a session key -- it rides in the URL instead, like `reason` does.
    # Only for a request that has not already picked one this page load (a failed-login POST
    # resubmit, or `/set_language` from the selector, both write this key themselves). This only
    # keeps the pick for the next request: this one already rendered in it, because
    # `resolve_locale` reads the same hint (Q6-M2).
    lang_hint = request.args.get("lang", "")
    if lang_hint in SUPPORTED_LANGUAGE_CODES and "language" not in session:
        session["language"] = lang_hint

    fail = False
    refused = None
    error = ""
    if request.method == "POST" and "username" in request.form and "password" in request.form:
        LOGGER.warning(f"Login attempt from {request.remote_addr} with username {loggable_username(request.form['username'])}")

        # Checked before the user is looked up or the password is hashed, and answered the same whether or not
        # the username exists: a lock is kept for an unknown username as much as for a known one.
        refused = login_throttle.refusal(API_CLIENT, request.form["username"], request.remote_addr)

        user_data = None
        try:
            if not refused:
                user_data = API_CLIENT.get_user_for_auth(request.form["username"])
        except (ApiClientError, ApiUnavailableError):
            # `get_user_for_auth` raises on an unknown username (the API 404s) instead of
            # returning None; uncaught, that reached the client as a bare 500 -- a response
            # distinguishable from the "wrong password" branch below, and so a username oracle.
            # Treated the same as "no such user" from here on.
            user_data = None

        password_matches = False
        if not refused:
            password_hash = (user_data or {}).get("password") or _DUMMY_PASSWORD_HASH
            password_bytes = request.form["password"].encode("utf-8")
            password_matches = checkpw(password_bytes[:MAX_PASSWORD_BYTES], password_hash.encode("utf-8")) and len(password_bytes) <= MAX_PASSWORD_BYTES

        if user_data and user_data["username"] == request.form["username"] and password_matches:
            ui_user = _user_from_auth_data(user_data)

            # An explicit, not-yet-saved language pick made on the (anonymous) login page —
            # `/set_language` is the only writer of this session key, so its presence is the sole
            # signal the user actually touched the selector. Read it before `_establish_session`
            # clears the session; anything else (the form's hidden default, an Accept-Language
            # guess) must not overwrite the user's stored preference (H11).
            picked_language = session.get("language")

            if not _establish_session(ui_user, user_data, mfa_done=False, remember_me=_remember_me_requested()):
                flash(translated("login.flash.couldn_t_log_please_try_again") or "Couldn't log you in, please try again", "error", save=False)
                return render_template("login.html", error="Couldn't log you in, please try again")

            login_user_data = {
                "password": user_data["password"],
                "email": user_data.get("email"),
                "totp_secret": user_data.get("totp_secret"),
                "method": user_data.get("method", "manual"),
                "theme": request.form.get("theme", "light"),
            }
            if picked_language in SUPPORTED_LANGUAGE_CODES:
                login_user_data["language"] = picked_language
                # The session no longer carries the pick, so the locale of everything translated for
                # the rest of this request (the MFA reminder below) comes from the logged-in user (M19).
                ui_user.language = picked_language

            try:
                API_CLIENT.update_user(current_user.get_id(), **login_user_data)
            except (ApiClientError, ApiUnavailableError) as e:
                LOGGER.error(f"Couldn't update the user {current_user.get_id()}: {e.message}")

            # With a second factor the count is cleared once that is passed (totp.py): clearing it here would give
            # someone who knows the password a fresh set of guesses at every code.
            if not user_data.get("totp_secret") and not user_data.get("webauthn_credentials_count"):
                login_throttle.reset(API_CLIENT, ui_user.username)

            LOGGER.info(f"User {ui_user.username} logged in successfully" + (" with remember me" if request.form.get("remember-me") == "on" else ""))

            # The 2FA reminder repeats on EVERY login until it is set up, with no way to say
            # "I know" -- an interface on an isolated network behind a bastion is a legitimate
            # reason not to (#3820). Dismissing is per user and does not disable anything: the
            # MFA state stays visible in the profile and in the guided walkthrough.
            if not user_data.get("totp_secret") and not user_data.get("webauthn_credentials_count"):
                if not dismissed_notices(ui_user.username).get("mfa"):
                    # This request's locale was resolved before `login_user`, from Accept-Language in
                    # a fresh browser, and Flask-Babel caches it: speak the user's own language (Q6-M3).
                    language = ui_user.language if ui_user.language in SUPPORTED_LANGUAGE_CODES else DEFAULT_LANGUAGE
                    with force_locale(babel_locale(language)):
                        dismiss_label = translated("notice.dismiss_mfa") or "Don't remind me again"
                        profile_url = url_for("profile.profile_page", _anchor="security")
                        mfa_message = translated("notice.enable_mfa", url=profile_url) or (
                            f'Please enable two-factor authentication to secure your account <a href="{profile_url}">here</a>'
                        )
                    # The catalog string carries its own link; the catalogs ship with the UI, so it is
                    # trusted markup (flash() escapes anything that is not `Markup`). The dismiss link
                    # goes on its own line: after the message's own "here" link the two read as one.
                    flash(
                        Markup('{}<br /><a href="#" class="alert-link" data-dismiss-notice="mfa">{}</a>').format(Markup(mfa_message), dismiss_label),
                        "warning",
                    )

            # Only when no second factor is owed: otherwise the next stop is the TOTP prompt, not
            # the loading page, and "signed in" would be premature.
            # Same locale reasoning as the MFA reminder above.
            if not user_data.get("totp_secret") and not user_data.get("webauthn_credentials_count"):
                language = ui_user.language if ui_user.language in SUPPORTED_LANGUAGE_CODES else DEFAULT_LANGUAGE
                with force_locale(babel_locale(language)):
                    signed_in = translated("loading.login.signed_in") or "Signed in. Redirecting..."
                return redirect(url_for("loading", next=_safe_next(), message=signed_in))
            return redirect(url_for("loading", next=_safe_next()))
        else:
            invalid = translated("login.flash.invalid_username_password") or "Invalid username or password"
            if refused is None:
                login_throttle.record_failure(API_CLIENT, request.form["username"], request.remote_addr)
                error = invalid
            else:
                # 429: still the generic message, plus the wait. 503: the throttle could not answer, so say that.
                error = f"{invalid}. {refused.message}" if refused.status == 429 else refused.message
            flash(error, "error", save=False)
            fail = True

    kwargs = {
        "is_totp": bool(current_user.totp_secret),
        "webauthn_enabled": WEBAUTHN.enabled,
    } | ({"error": error} if fail else {})

    notice = LOGIN_NOTICES.get(request.args.get("reason", ""))
    if notice:
        kwargs["notice"] = notice

    headers = {"Retry-After": "60"} if refused and refused.status == 429 else {}
    return render_template("login.html", **kwargs), refused.status if refused else 401 if fail else 200, headers


# ── Passwordless login ──────────────────────────────────────────────
#
# The options endpoint takes no username: the authenticator picks a discoverable credential on its
# own, so there is nothing here to enumerate accounts with.


@login.route("/login/webauthn/options", methods=["POST"])
@cors_required
def login_webauthn_options():
    if current_user.is_authenticated:  # type: ignore
        return jsonify({"message": "Already authenticated"}), 400

    try:
        return current_app.response_class(WEBAUTHN.authentication_options(), mimetype="application/json")
    except WebauthnDisabledError:
        return jsonify({"message": "WebAuthn is not configured"}), 404


@login.route("/login/webauthn/verify", methods=["POST"])
@cors_required
def login_webauthn_verify():
    if current_user.is_authenticated:  # type: ignore
        return jsonify({"message": "Already authenticated"}), 400

    if not WEBAUTHN.enabled:
        return jsonify({"message": "WebAuthn is not configured"}), 404

    credential = request.get_json(silent=True)
    if not isinstance(credential, dict):
        return jsonify({"message": GENERIC_PASSKEY_ERROR}), 401

    # The redirect target and remember-me flag ride along in the JSON body; read them before the
    # session is cleared below.
    remember_me = getenv("ALWAYS_REMEMBER", "no").lower() == "yes" or bool(credential.pop("remember_me", False))
    raw_next = credential.pop("next", "") or ""
    try:
        safe_next = _sanitize_internal_next(raw_next, url_for("home.home_page"))
    except ValueError:
        safe_next = url_for("home.home_page")

    LOGGER.warning(f"Passkey login attempt from {request.remote_addr}")

    try:
        credential_id = WEBAUTHN.credential_id_from_response(credential)

        stored = API_CLIENT.resolve_webauthn_credential(credential_id)
        if not stored:
            raise WebauthnCeremonyError(f"Unknown credential {credential_id}")

        # A discoverable credential reports the handle it was created with; it must match the one
        # stored for that credential, otherwise the assertion belongs to a different account.
        reported_handle = WEBAUTHN.user_handle_from_response(credential)
        if reported_handle and reported_handle != stored["user_handle"]:
            raise WebauthnCeremonyError("User handle mismatch")

        new_sign_count = WEBAUTHN.verify_authentication(credential, stored, require_user_verification=True)

        user_data = API_CLIENT.get_user_for_auth(stored["username"])
        if not user_data:
            raise WebauthnCeremonyError(f"Credential {credential_id} points at missing user {stored['username']}")
    except WebauthnCeremonyError as e:
        WEBAUTHN.log_failure(str(e))
        return jsonify({"message": GENERIC_PASSKEY_ERROR}), 401
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.error(f"Couldn't verify the passkey: {e.message}")
        return jsonify({"message": GENERIC_PASSKEY_ERROR}), 401

    ui_user = _user_from_auth_data(user_data)

    # A verified assertion with user verification is a complete authentication on its own: the
    # authenticator checked the user locally, so no password and no TOTP prompt follow.
    if not _establish_session(ui_user, user_data, mfa_done=True, remember_me=remember_me):
        return jsonify({"message": GENERIC_PASSKEY_ERROR}), 401

    # Persisted only after the ceremony verified, never before.
    try:
        API_CLIENT.update_user_webauthn_credential(
            stored["username"], credential_id, sign_count=new_sign_count, last_used=datetime.now().astimezone().isoformat()
        )
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.error(f"Couldn't update the passkey usage: {e.message}")

    # A passkey is a complete login: forget the failed password guesses of that username. It is neither counted
    # nor locked on failure -- an assertion is possession, not a guessable secret.
    login_throttle.reset(API_CLIENT, ui_user.username)

    LOGGER.info(f"User {ui_user.username} logged in successfully with a passkey")

    return jsonify({"redirect": url_for("loading", next=safe_next)})
