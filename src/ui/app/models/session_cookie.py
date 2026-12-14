# Session key set at login: True when the user ticked "remember me" (or ALWAYS_REMEMBER is on)
REMEMBER_ME_KEY = "remember_me"


def remember_me_decides_cookie(interface) -> None:
    """Make a flask-session interface send a browser-session cookie for a login that was not remembered.

    Every UI session is permanent server-side (a sliding store entry), so the cookie would always carry an Expires.
    No marker (a session stored before the marker existed, or a PRO SSO login, which sets session.permanent and never
    writes it) keeps the cookie the interface always gave.
    """
    get_expiration_time = interface.get_expiration_time

    def _get_expiration_time(flask_app, flask_session):
        if flask_session.get(REMEMBER_ME_KEY) is False:
            return None
        return get_expiration_time(flask_app, flask_session)

    interface.get_expiration_time = _get_expiration_time
