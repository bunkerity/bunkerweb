"""``PLUGIN_LOGIN``: a web UI session for a user whose identity a plugin has verified itself.

The plugin is trusted for the identity and for nothing else. The session is the one a password sign-in opens
(``routes/login.py:_establish_session``), every rule of that route which is not about the password applies, and the local
second factor stays due: there is no argument to skip it.
"""

from os import getenv
from sys import _getframe

from flask import current_app, request, session
from flask_login import current_user

from app.api_client import ApiClientError, ApiUnavailableError
from app.plugin_api import _caller_plugin


class PluginLogin:
    def sign_in(self, username: str, *, remember_me: bool = False) -> bool:
        """Sign ``username`` in; ``False`` (and no session) when there is no such user or the sign-in is not allowed.

        A verified identity neither depends on the password lock nor clears failed password attempts.
        The second-factor page still checks its own throttle.

        The user takes effect from the next request: answer with a redirect. ``current_user`` stays anonymous until
        then, so nothing of this request runs as that user before the gates of a request (second factor, plugin
        permission hooks) have seen the session.
        """
        # Not at module level: the login route imports `app.dependencies`, which imports this module
        from app.dependencies import API_CLIENT
        from app.lang_config import SUPPORTED_LANGUAGE_CODES
        from app.routes.login import _establish_session, _remind_mfa, _user_from_auth_data
        from app.utils import LOGGER, loggable_username

        plugin = _caller_plugin(_getframe(1))
        if not isinstance(username, str) or not username:
            return False
        name = loggable_username(username)

        def refused(reason: str) -> bool:
            LOGGER.warning(f"Refused the sign-in of user {name} by plugin {plugin} from {request.remote_addr}: {reason}")
            return False

        if current_user.is_authenticated:
            return refused("a user is already signed in")

        try:
            if not API_CLIENT.get_admin_user():
                return refused("the web UI is not set up")
            user_data = API_CLIENT.get_user_for_auth(username)
        except (ApiClientError, ApiUnavailableError) as e:
            return refused(f"the user could not be read ({e.message})")

        # Exact match: a case-insensitive database collation finds "Admin" for "admin"
        if not user_data or user_data.get("username") != username:
            return refused("no such user")

        ui_user = _user_from_auth_data(user_data)
        # Read before `_establish_session` clears the session: a language picked on the login page
        picked_language = session.get("language")
        remember_me = remember_me or getenv("ALWAYS_REMEMBER", "no").lower() == "yes"

        if not _establish_session(ui_user, user_data, mfa_done=False, remember_me=remember_me):
            session.clear()
            return refused("the session could not be opened")

        try:
            if picked_language in SUPPORTED_LANGUAGE_CODES:
                ui_user.language = picked_language
                try:
                    API_CLIENT.update_user(
                        username,
                        password=user_data.get("password"),
                        email=user_data.get("email"),
                        totp_secret=user_data.get("totp_secret"),
                        method=user_data.get("method", "manual"),
                        language=picked_language,
                    )
                except (ApiClientError, ApiUnavailableError) as e:
                    LOGGER.error(f"Couldn't update the user {name}: {e.message}")

            LOGGER.info(f"User {name} signed in through plugin {plugin} from {request.remote_addr}")

            if not user_data.get("totp_secret") and not user_data.get("webauthn_credentials_count"):
                _remind_mfa(ui_user)
        finally:
            # The gates of this request ran for an anonymous visitor: it must not go on as the user, whatever happened above
            current_app.login_manager._update_request_context_with_user()
        return True
