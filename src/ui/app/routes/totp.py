from flask import Blueprint, current_app, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app import login_throttle
from app.dependencies import DB
from app.models.totp import totp as TOTP
from app.routes.utils import flash, handle_error, verify_data_in_form
from app.utils import LOGGER, _sanitize_internal_next

totp = Blueprint("totp", __name__)


@totp.route("/totp", methods=["GET", "POST"])
@login_required
def totp_page():
    if request.method == "POST":
        verify_data_in_form(data={"totp_token": None}, err_message="No token provided on /totp.", redirect_url="totp")

        # A wrong code or recovery code counts like a wrong password: same keys, same lock
        username = current_user.get_id()
        locked = login_throttle.locked_message(DB, username, request.remote_addr)
        if locked:
            return handle_error(locked, "totp")

        if not TOTP.verify_totp(request.form["totp_token"], user=current_user):
            recovery_code = TOTP.verify_recovery_code(request.form["totp_token"], user=current_user)
            if not recovery_code:
                login_throttle.record_failure(DB, username, request.remote_addr)
                return handle_error("The token is invalid.", "totp")
            # A refused write can be the moment the database is found read-only: like a TOTP code,
            # a valid recovery code then keeps the login available without being consumed.
            if DB.use_ui_user_recovery_code(username, recovery_code) and not DB.readonly:
                login_throttle.record_failure(DB, username, request.remote_addr)
                return handle_error("The token is invalid.", "totp")
            if DB.readonly:
                LOGGER.warning("Database is read-only, recovery code accepted without being consumed")
                flash("The database is read-only, the recovery code you used stays valid.", "warning")
            else:
                flash(f"You've used one of your recovery codes. You have {len(current_user.list_recovery_codes)} left.")

        login_throttle.reset(DB, username)
        session["totp_validated"] = True
        # Half-authenticated -> fully authenticated: renew the id and drop the old store entry (OWASP session renewal).
        # The session holds the login state, so it is never empty here and flask-session's regenerate() really rotates.
        current_app.session_interface.regenerate(session)
        session.modified = True
        try:
            safe_next = _sanitize_internal_next(request.form.get("next"), url_for("home.home_page"))
        except ValueError:
            safe_next = url_for("home.home_page")
        return redirect(url_for("loading", next=safe_next, message="Validating TOTP token."))

    if not bool(current_user.totp_secret) or session.get("totp_validated", False):
        return redirect(url_for("home.home_page"))

    return render_template("totp.html")
