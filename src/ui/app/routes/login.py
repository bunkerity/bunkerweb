from datetime import datetime
from os import getenv

from flask import Blueprint, current_app, make_response, redirect, render_template, request, session, url_for
from markupsafe import Markup
from flask_login import current_user, login_user

from app import login_throttle
from app.dependencies import DB
from app.utils import BISCUIT_PRIVATE_KEY_FILE, LOGGER, check_password, flash, loggable_username, _sanitize_internal_next
from app.models.biscuit import BiscuitTokenFactory, PrivateKey
from app.models.session_cookie import REMEMBER_ME_KEY

login = Blueprint("login", __name__)

# Verified instead of a stored hash when the username is unknown, so a failed login costs one cost-13 bcrypt check
# either way (same constant as the API, src/api/app/auth/guard.py).
DUMMY_PASSWORD_HASH = b"$2b$13$tvTjiRNUOvSz/mQh0av.6epeYmbZgQa5sk3qnKChgsb3LwtfavBL."

# Reasons the app can redirect here with, mapped to what the user is told.
LOGIN_NOTICES = {
    "session_expired": "Your session ended before your change could be saved, so nothing was changed. Log in and try again.",
}


@login.route("/login", methods=["GET", "POST"])
def login_page():
    admin_user = DB.get_ui_user()
    if not admin_user:
        # Looked up, never echoed: whatever is in the query string must not reach the page.
        reason = request.args.get("reason", "")
        return redirect(url_for("setup.setup_page", reason=reason) if reason in LOGIN_NOTICES else url_for("setup.setup_page"))
    elif current_user.is_authenticated:  # type: ignore
        return redirect(url_for("home.home_page"))

    fail = False
    locked = ""
    if request.method == "POST" and "username" in request.form and "password" in request.form:
        LOGGER.warning(f"Login attempt from {request.remote_addr} with username {loggable_username(request.form['username'])}")

        # Checked before the password, and answered the same whether or not the username exists
        locked = login_throttle.locked_message(DB, request.form["username"], request.remote_addr)
        ui_user = None if locked else DB.get_ui_user(username=request.form["username"])
        if not locked and not (ui_user and ui_user.username == request.form["username"]):
            # Unknown user: spend the same bcrypt work as a wrong password so the answer time does not tell them apart
            check_password(request.form["password"], DUMMY_PASSWORD_HASH)
        if ui_user and ui_user.username == request.form["username"] and ui_user.check_password(request.form["password"]):
            # Rotate the session id to prevent session fixation (CWE-384). flask_session's
            # regenerate() only rotates a *non-empty* session (it guards on `if session:`),
            # so seed the new authenticated state first, then rotate -- otherwise clearing
            # first leaves the session falsy and the rotation silently no-ops.
            session.clear()  # drop any anonymous (attacker-plantable) session contents
            session["creation_date"] = datetime.now().astimezone()
            session["ip"] = request.remote_addr
            session["user_agent"] = request.headers.get("User-Agent")
            session["totp_validated"] = False
            session["flash_messages"] = []
            current_app.session_interface.regenerate(session)  # now non-empty -> sid actually rotates
            session.modified = True

            ret = DB.mark_ui_user_login(ui_user.username, session["creation_date"], session["ip"], session["user_agent"])
            if isinstance(ret, str):
                LOGGER.error(f"Couldn't mark the user login: {ret}")
            else:
                session["session_id"] = ret

            always_remember = getenv("ALWAYS_REMEMBER", "no").lower() == "yes"
            remember_me = always_remember or request.form.get("remember-me") == "on"
            if remember_me:
                if always_remember:
                    LOGGER.info("ALWAYS_REMEMBER is set to yes, so the sessions will always be remembered")
                session.permanent = True
            # Read by the session cookie (models/session_cookie.py): only a remembered login gets a cookie that outlives the browser.
            # The server-side session is permanent either way, so its lifetime and Flask-Login session protection are unchanged.
            session[REMEMBER_ME_KEY] = remember_me

            # No remember= on purpose: the Flask-Login remember cookie is disabled (see main.py).
            # "Remember me" is REMEMBER_ME_KEY above, i.e. a persistent browser cookie.
            if not login_user(ui_user):
                flash("Couldn't log you in, please try again", "error", save=False)
                return (render_template("login.html", error="Couldn't log you in, please try again"),)

            # Generate and add Biscuit token to session
            try:
                if BISCUIT_PRIVATE_KEY_FILE.exists():
                    private_key = PrivateKey(BISCUIT_PRIVATE_KEY_FILE.read_text().strip())
                    token_factory = BiscuitTokenFactory(private_key)
                    role = "super_admin" if ui_user.admin else [role.role_name for role in ui_user.roles][0]  # For now we shall only have one role per user
                    session["biscuit_token"] = token_factory.create_token_for_role(role, ui_user.username).to_base64()
                else:
                    LOGGER.warning("BISCUIT_PRIVATE_KEY_PATH not configured, skipping Biscuit token generation")
            except Exception as e:
                LOGGER.error(f"Failed to create Biscuit token: {e}")

            # Persist the theme the user explicitly chose on the login page (or
            # carried over from the setup wizard). Falls back to the saved value
            # when absent or invalid, so an OS-resolved theme never clobbers it.
            submitted_theme = request.form.get("theme", "")
            user_data = {
                "username": current_user.get_id(),
                "password": current_user.password.encode("utf-8"),
                "email": current_user.email,
                "totp_secret": current_user.totp_secret,
                "method": current_user.method,
                "theme": submitted_theme if submitted_theme in ("dark", "light") else current_user.theme,
                "language": request.form.get("language", "en"),
            }

            ret = DB.update_ui_user(**user_data, old_username=current_user.get_id())
            if ret:
                LOGGER.error(f"Couldn't update the user {current_user.get_id()}: {ret}")

            # With a second factor the counter is cleared once that is passed (totp.py): clearing it here would
            # give someone who knows the password a fresh set of guesses at every code.
            if not ui_user.totp_secret:
                login_throttle.reset(DB, ui_user.username)

            LOGGER.info(f"User {ui_user.username} logged in successfully" + (" with remember me" if request.form.get("remember-me") == "on" else ""))

            if not ui_user.totp_secret:
                flash(
                    Markup('Please enable two-factor authentication to secure your account <a href="{}">here</a>').format(
                        url_for("profile.profile_page", _anchor="security")
                    ),
                    "warning",
                )

            # Internal redirect target
            raw_next = request.args.get("next") or ""
            # Support nested ?next= chaining
            if "?next=" in raw_next:
                raw_next = raw_next.split("?next=")[-1]

            try:
                safe_next = _sanitize_internal_next(raw_next, url_for("home.home_page"))
            except ValueError:
                safe_next = url_for("home.home_page")

            return redirect(url_for("loading", next=safe_next))
        else:
            if not locked:
                login_throttle.record_failure(DB, request.form["username"], request.remote_addr)
            error = f"Invalid username or password. {locked}" if locked else "Invalid username or password"
            flash(error, "error", save=False)
            fail = True

    kwargs = {
        "is_totp": bool(current_user.totp_secret),
    } | ({"error": error} if fail else {})

    # Looked up, never echoed: whatever is in the query string must not reach the page.
    notice = LOGIN_NOTICES.get(request.args.get("reason", ""))
    if notice:
        kwargs["notice"] = notice

    response = make_response(render_template("login.html", **kwargs), 429 if locked else 401 if fail else 200)
    if locked:
        response.headers["Retry-After"] = "60"
    return response
