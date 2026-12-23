from datetime import datetime, timedelta
from itertools import chain
from os import environ, getenv

# from secrets import choice
# from string import ascii_letters, digits
from re import compile as re_compile, escape, match
from time import sleep
from urllib.parse import urlsplit

from flask import Blueprint, Response, redirect, render_template, request, url_for
from flask_login import current_user

# from app.models.totp import totp as TOTP

from default_server import DEFAULT_SERVER_ID, DEFAULT_SERVER_RESERVED_MESSAGE, is_default_server  # type: ignore

from app.dependencies import API_CLIENT, BW_CONFIG, DATA
from app.i18n import translated
from app.api_client import ApiClientError, ApiUnavailableError
from app.utils import (
    flash,
    LOGGER,
    MAX_PASSWORD_BYTES,
    USER_PASSWORD_RX,
    gen_password_hash,
    is_readonly_request,
    password_exceeds_bcrypt_limit,
    _sanitize_internal_next,
)

from app.routes.utils import REVERSE_PROXY_PATH, can_view_secrets, handle_error

setup = Blueprint("setup", __name__)

# Reasons the app can redirect here with, mapped to the i18n key the page renders. Looked up,
# never echoed: whatever is in the query string must not reach the page. `session_expired` reuses
# the login catalog entry on purpose -- the sentence is the same one, and a second key would have
# to be translated in all 20 locales to say exactly what `login.notice_session_expired` says.
SETUP_NOTICES = {
    "session_expired": "login.notice_session_expired",
}

# The key travels as `Authorization: Bearer <key>` to the license server, so it must be an RFC 6750
# token: no spaces, quotes or punctuation beyond these. `\/` and `\-` keep the class valid both for
# Python and for the browser, which compiles `pattern=` with the `v` flag.
LICENSE_KEY_PATTERN = r"^[A-Za-z0-9._~+\/\-]+=*$"
# Deliberately loose, the browser's `type="email"` does the real check: one @, no spaces.
ADMIN_EMAIL_RX = re_compile(r"^[^@\s]+@[^@\s]+$")


def _default_server_name(host_header: str) -> str:
    """Server name the wizard proposes from the Host header: the host without its port, a bracketed IPv6 literal included."""
    try:
        server_name = urlsplit("//" + host_header).hostname or "www.example.com"
    except ValueError:
        server_name = ""
    return server_name


@setup.route("/setup", methods=["GET", "POST"])
def setup_page():
    try:
        db_config = BW_CONFIG.get_config(
            methods=False,
            filtered_settings=(
                "SERVER_NAME",
                "MULTISITE",
                "USE_UI",
                "UI_HOST",
                "REVERSE_PROXY_URL",
                "AUTO_LETS_ENCRYPT",
                "USE_LETS_ENCRYPT_STAGING",
                "EMAIL_LETS_ENCRYPT",
                "LETS_ENCRYPT_SERVER",
                "LETS_ENCRYPT_ZEROSSL_API_KEY",
                "LETS_ENCRYPT_ZEROSSL_API_RETRY",
                "LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY",
                "LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT",
                "LETS_ENCRYPT_ZEROSSL_API_MAX_TIME",
                "LETS_ENCRYPT_CHALLENGE",
                "LETS_ENCRYPT_PROFILE",
                "LETS_ENCRYPT_CUSTOM_PROFILE",
                "LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES",
                "LETS_ENCRYPT_DNS_PROVIDER",
                "LETS_ENCRYPT_DNS_PROPAGATION",
                "USE_LETS_ENCRYPT_WILDCARD",
                "LETS_ENCRYPT_DNS_CREDENTIAL_ITEM",
                "USE_CUSTOM_SSL",
                "CUSTOM_SSL_CERT_PRIORITY",
                "CUSTOM_SSL_CERT",
                "CUSTOM_SSL_KEY",
                "CUSTOM_SSL_CERT_DATA",
                "CUSTOM_SSL_KEY_DATA",
                "PRO_LICENSE_KEY",
                "USE_REAL_IP",
                "USE_PROXY_PROTOCOL",
                "REAL_IP_FROM",
                "REAL_IP_HEADER",
                "REAL_IP_RECURSIVE",
                "REAL_IP_FROM_URLS",
            ),
        )
    except Exception:
        LOGGER.warning("Could not fetch config for setup page.")
        db_config = {"SERVER_NAME": ""}

    try:
        admin_user = API_CLIENT.get_admin_user()
    except (ApiClientError, ApiUnavailableError):
        admin_user = None
    pro_license_key = db_config.get("PRO_LICENSE_KEY", getenv("PRO_LICENSE_KEY", ""))

    # Separate call, and a full one: USE_UI is inherited from the service's template rather than
    # stored, so it only appears in the effective configuration (see setup_loading()). Kept apart
    # from db_config above, which stays partial on purpose so the getenv() fallbacks below still
    # prefill the form.
    try:
        ui_config = BW_CONFIG.get_config(methods=False, full=True, filtered_settings=("SERVER_NAME", "USE_UI", "REVERSE_PROXY_URL"))
    except Exception:
        LOGGER.warning("Could not fetch the effective config for setup page.")
        ui_config = db_config

    ui_reverse_proxy = None
    ui_reverse_proxy_url = None
    for server_name in ui_config.get("SERVER_NAME", "").split():
        if server_name and ui_config.get(f"{server_name}_USE_UI", ui_config.get("USE_UI", "no")) == "yes":
            ui_reverse_proxy = server_name
            ui_reverse_proxy_url = ui_config.get(f"{server_name}_REVERSE_PROXY_URL", ui_config.get("REVERSE_PROXY_URL", "/"))
            break

    # Setup fully complete (admin + service exist)
    if admin_user and ui_reverse_proxy:
        if current_user.is_authenticated:
            return redirect(url_for("home.home_page"))
        return redirect(url_for("login.login_page"), 303)

    # Admin exists (e.g. created via env vars) but no service configured — require login
    if admin_user and not ui_reverse_proxy:
        if not current_user.is_authenticated:
            return redirect(url_for("login.login_page", next=url_for("setup.setup_page")))

    # No admin + authenticated edge case
    if not admin_user and current_user.is_authenticated:
        return redirect(url_for("home.home_page"))

    # The wizard pre-fills the stored credentials (license key, certificate key, DNS and ZeroSSL secrets): only a user who can save them gets it
    # (a POST from such a session is refused below with the usual permission message)
    if request.method == "GET" and current_user.is_authenticated and not can_view_secrets():
        return redirect(url_for("home.home_page"))

    if request.method == "POST":
        if API_CLIENT.readonly:
            return handle_error(translated("flash.database_read_only_mode") or "Database is in read-only mode", "setup")
        # The wizard has no `@login_required`, and for the anonymous first install that is the
        # whole point -- there is no session to hold a permission. But the branch above only
        # bounces an ANONYMOUS caller to the login page when an admin already exists and no UI
        # service does; an AUTHENTICATED one falls straight through to here, where the POST edits
        # the global config and creates a service. Guarded on `is_authenticated` so the first
        # install is untouched and only a real session is asked for `write`.
        if current_user.is_authenticated and is_readonly_request(API_CLIENT.readonly):
            return handle_error(translated("flash.do_not_have_write_permission") or "You do not have the write permission", "setup")

        required_keys = ["theme"]
        if not ui_reverse_proxy:
            required_keys.extend(
                [
                    "server_name",
                    "ui_host",
                    "ui_url",
                    "auto_lets_encrypt",
                    "lets_encrypt_staging",
                    "lets_encrypt_wildcard",
                    "email_lets_encrypt",
                    "lets_encrypt_server",
                    "lets_encrypt_zerossl_api_key",
                    "lets_encrypt_zerossl_api_retry",
                    "lets_encrypt_zerossl_api_retry_delay",
                    "lets_encrypt_zerossl_api_connect_timeout",
                    "lets_encrypt_zerossl_api_max_time",
                    "lets_encrypt_challenge",
                    "lets_encrypt_dns_provider",
                    "lets_encrypt_dns_propagation",
                    "lets_encrypt_dns_credential_items",
                    "use_custom_ssl",
                    "custom_ssl_cert_priority",
                    "custom_ssl_cert",
                    "custom_ssl_key",
                    "custom_ssl_cert_data",
                    "custom_ssl_key_data",
                ]
            )
        if not admin_user:
            required_keys.extend(
                ["admin_username", "admin_email", "admin_password", "admin_password_check"]
            )  # TODO: add "2fa_code" back when TOTP is implemented in setup wizard

        if not any(key in request.form for key in required_keys):
            return handle_error(
                translated("setup.flash.missing_either_one_following_parameters", value=", ".join(required_keys))
                or f"Missing either one of the following parameters: {', '.join(required_keys)}.",
                "setup",
            )

        new_license_key = request.form.get("pro_license_key", "").strip()
        if not pro_license_key and new_license_key:
            if not match(LICENSE_KEY_PATTERN, new_license_key):
                return handle_error(translated("setup.flash.license_key_invalid") or "The PRO license key is not valid.", "setup")
            global_config = BW_CONFIG.get_config(global_only=True, methods=False)
            operation, error = BW_CONFIG.edit_global_conf(global_config | {"PRO_LICENSE_KEY": new_license_key}, check_changes=False)
            if error:
                LOGGER.error(f"The PRO license key was not saved: {operation}")
                return handle_error(
                    translated("pro.flash.license_key_not_updated_refused") or "The PRO license key was not updated: the value was refused.", "setup"
                )

        if not admin_user:
            if len(request.form["admin_username"]) > 256:
                return handle_error(
                    translated("setup.flash.admin_username_too_long_must_less") or "The admin username is too long. It must be less than 256 characters.",
                    "setup",
                )
            elif len(request.form["admin_email"]) > 256:
                return handle_error(
                    translated("setup.flash.admin_email_too_long_must_less") or "The admin email is too long. It must be less than 256 characters.", "setup"
                )
            elif request.form["admin_email"] and not ADMIN_EMAIL_RX.match(request.form["admin_email"]):
                return handle_error(translated("setup.flash.admin_email_invalid") or "The admin email is not a valid email address.", "setup")
            elif request.form["admin_password"] != request.form["admin_password_check"]:
                return handle_error(translated("setup.flash.passwords_do_not_match") or "The passwords do not match.", "setup")
            elif not USER_PASSWORD_RX.match(request.form["admin_password"]):
                return handle_error(
                    translated("setup.flash.admin_password_not_strong_enough_must")
                    or "The admin password is not strong enough. It must contain at least 8 characters, including at least 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character (#@?!$%^&*-).",
                    "setup",
                )
            elif password_exceeds_bcrypt_limit(request.form["admin_password"]):
                LOGGER.warning(
                    f"Rejected admin password during setup: it is {len(request.form['admin_password'].encode('utf-8'))} bytes, "
                    f"over bcrypt's {MAX_PASSWORD_BYTES}-byte limit."
                )
                return handle_error(
                    translated("setup.flash.admin_password_too_long_must_not", MAX_PASSWORD_BYTES=MAX_PASSWORD_BYTES)
                    or f"The admin password is too long. It must not exceed {MAX_PASSWORD_BYTES} bytes (bcrypt's hard limit); "
                    "accented or emoji characters count as several bytes each.",
                    "setup",
                )

            totp_secret = None
            totp_recovery_codes = None

            # if request.form["2fa_code"]: # TODO: uncomment when TOTP is implemented in setup wizard
            #     totp_secret = session.pop("tmp_totp_secret", "")
            #     if not TOTP.verify_totp(request.form["2fa_code"], totp_secret=totp_secret, user=current_user):
            #         return handle_error("The totp token is invalid.", "setup")

            #     totp_recovery_codes = TOTP.generate_recovery_codes()

            try:
                API_CLIENT.create_user(
                    request.form["admin_username"],
                    gen_password_hash(request.form["admin_password"]).decode("utf-8"),
                    roles=["admin"],
                    email=request.form["admin_email"] or None,
                    theme=request.form.get("theme", "light"),
                    language=request.form.get("language", "en"),
                    totp_secret=totp_secret,
                    totp_recovery_codes=totp_recovery_codes,
                    method="wizard",
                    admin=True,
                )
            except (ApiClientError, ApiUnavailableError) as e:
                return handle_error(
                    translated("setup.flash.couldn_t_create_admin_user", message=e.message) or f"Couldn't create the admin user: {e.message}",
                    "setup",
                    False,
                    "error",
                )

            flash(translated("setup.flash.admin_user_created_successfully") or "The admin user was created successfully", save=False)

        if not ui_reverse_proxy:
            # A blank name would create the service with an empty `server_name`, which nginx refuses the whole configuration for.
            if not request.form["server_name"].strip():
                return handle_error(translated("setup.flash.hostname_empty") or "The hostname can't be empty.", "setup")

            # The wizard accepts a space-separated list: the first name identifies the service.
            requested_names = request.form["server_name"].split()
            requested_server_name = " ".join(requested_names)

            # Third create surface with no reserved-id refusal (routes/services.py and the API's
            # POST /services both have one -- DS-B4 handoff item 1). The "already in use" check
            # right below catches the collision only incidentally, and only once the reserved row
            # is actually in the roster it reads (`db_config`), which single-site never has.
            if any(is_default_server(requested_name) for requested_name in requested_names):
                return handle_error(
                    translated("services.flash.default_server_reserved", default_server_id=DEFAULT_SERVER_ID) or DEFAULT_SERVER_RESERVED_MESSAGE, "setup"
                )

            server_names = db_config["SERVER_NAME"].split()
            for requested_name in requested_names:
                if requested_name in server_names or any(
                    requested_name in db_config.get(f"{server_name}_SERVER_NAME", "").split() for server_name in server_names
                ):
                    return handle_error(
                        translated("setup.flash.hostname_already_use", value=requested_name) or f"The hostname {requested_name} is already in use.",
                        "setup",
                    )

            if not REVERSE_PROXY_PATH.match(request.form["ui_host"]):
                return handle_error(translated("setup.flash.hostname_not_valid") or "The hostname is not valid.", "setup")

            base_config = {
                "SERVER_NAME": requested_server_name,
                "USE_UI": "yes",
                "USE_TEMPLATE": "ui",
            }

            config = {
                "USE_REVERSE_PROXY": "yes",
                "REVERSE_PROXY_HOST": request.form["ui_host"],
                "REVERSE_PROXY_URL": request.form["ui_url"] or "/",
                "AUTO_LETS_ENCRYPT": request.form.get("auto_lets_encrypt", "no"),
                "USE_LETS_ENCRYPT_STAGING": request.form["lets_encrypt_staging"],
                "USE_LETS_ENCRYPT_WILDCARD": request.form["lets_encrypt_wildcard"],
                "EMAIL_LETS_ENCRYPT": request.form["email_lets_encrypt"],
                "LETS_ENCRYPT_SERVER": request.form.get("lets_encrypt_server", "letsencrypt"),
                "LETS_ENCRYPT_ZEROSSL_API_KEY": request.form.get("lets_encrypt_zerossl_api_key", ""),
                "LETS_ENCRYPT_ZEROSSL_API_RETRY": request.form.get("lets_encrypt_zerossl_api_retry", "3"),
                "LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY": request.form.get("lets_encrypt_zerossl_api_retry_delay", "2"),
                "LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT": request.form.get("lets_encrypt_zerossl_api_connect_timeout", "5"),
                "LETS_ENCRYPT_ZEROSSL_API_MAX_TIME": request.form.get("lets_encrypt_zerossl_api_max_time", "20"),
                "LETS_ENCRYPT_CHALLENGE": request.form["lets_encrypt_challenge"],
                "LETS_ENCRYPT_PROFILE": request.form["lets_encrypt_profile"],
                "LETS_ENCRYPT_CUSTOM_PROFILE": request.form["lets_encrypt_custom_profile"],
                "LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES": request.form.get("lets_encrypt_disable_public_suffixes", "yes"),
                "LETS_ENCRYPT_DNS_PROVIDER": request.form["lets_encrypt_dns_provider"],
                "LETS_ENCRYPT_DNS_PROPAGATION": request.form["lets_encrypt_dns_propagation"],
                "USE_REAL_IP": request.form.get("use_real_ip", "no"),
                "USE_PROXY_PROTOCOL": request.form.get("use_proxy_protocol", "no"),
                "REAL_IP_FROM": request.form.get("real_ip_from", "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"),
                "REAL_IP_HEADER": request.form.get("real_ip_header", "X-Forwarded-For"),
                "REAL_IP_RECURSIVE": request.form.get("real_ip_recursive", "yes"),
                "REAL_IP_FROM_URLS": request.form.get("real_ip_from_urls", ""),
            }

            lets_encrypt_dns_credential_items = request.form.getlist("lets_encrypt_dns_credential_items")
            for x in range(len(lets_encrypt_dns_credential_items)):
                if lets_encrypt_dns_credential_items[x]:
                    config["LETS_ENCRYPT_DNS_CREDENTIAL_ITEM" + (f"_{x}" if x else "")] = lets_encrypt_dns_credential_items[x]

            if request.form.get("auto_lets_encrypt", "no") == "no":
                if request.form.get("use_custom_ssl", "no") == "yes":
                    if not all(
                        [
                            bool(request.form.get("custom_ssl_cert", "")),
                            bool(request.form.get("custom_ssl_key", "")),
                        ]
                    ) and not all(
                        [
                            bool(request.form.get("custom_ssl_cert_data", "")),
                            bool(request.form.get("custom_ssl_key_data", "")),
                        ]
                    ):
                        return handle_error(
                            translated("setup.flash.when_using_custom_ssl_certificate_must")
                            or "When using a custom SSL certificate, you must set both the certificate and the key.",
                            "setup",
                        )

                    config.update(
                        {
                            "USE_CUSTOM_SSL": "yes",
                            "CUSTOM_SSL_CERT_PRIORITY": request.form.get("custom_ssl_cert_priority", "file"),
                            "CUSTOM_SSL_CERT": request.form.get("custom_ssl_cert", ""),
                            "CUSTOM_SSL_KEY": request.form.get("custom_ssl_key", ""),
                            "CUSTOM_SSL_CERT_DATA": request.form.get("custom_ssl_cert_data", ""),
                            "CUSTOM_SSL_KEY_DATA": request.form.get("custom_ssl_key_data", ""),
                        }
                    )

            if db_config.get("MULTISITE", "no") != "yes":
                global_config = BW_CONFIG.get_config(global_only=True, methods=False)
                operation, error = BW_CONFIG.edit_global_conf(global_config | {"MULTISITE": "yes"}, check_changes=False)
                if error:
                    return handle_error(
                        translated("setup.flash.couldn_t_create_new_service", operation=operation) or f"Couldn't create the new service: {operation}",
                        "setup",
                        False,
                        "error",
                    )

            LOGGER.debug(f"Creating new service with base_config: {base_config} and config keys: {list(config)}")

            operation, error = BW_CONFIG.new_service(base_config, override_method="wizard", check_changes=False)
            if error:
                return handle_error(
                    translated("setup.flash.couldn_t_create_new_service", operation=operation) or f"Couldn't create the new service: {operation}",
                    "setup",
                    False,
                    "error",
                )

            operation, error = BW_CONFIG.edit_service(requested_server_name, config | base_config, check_changes=False)
            if error:
                return handle_error(
                    translated("setup.flash.couldn_t_edit_new_service", operation=operation) or f"Couldn't edit the new service: {operation}",
                    "setup",
                    False,
                    "error",
                )

            try:
                API_CLIENT.checked_changes(["config", "custom_configs"], plugins_changes="all", value=True)
            except (ApiClientError, ApiUnavailableError) as e:
                LOGGER.error(f"Error while applying changes: {e.message}, you may need to reload the application")

        return Response(status=200)

    # session["tmp_totp_secret"] = TOTP.generate_totp_secret() # TODO: uncomment when TOTP is implemented in setup wizard
    # totp_qr_image = TOTP.generate_qrcode(current_user.get_id(), session["tmp_totp_secret"])

    lets_encrypt_dns_credential_items = [
        value for key, value in chain(db_config.items(), environ.items()) if key.startswith("LETS_ENCRYPT_DNS_CREDENTIAL_ITEM")
    ]

    server_name = _default_server_name(request.headers.get("Host", ""))

    notice = SETUP_NOTICES.get(request.args.get("reason", ""))

    return render_template(
        "setup.html",
        notice=notice,
        setup_license_key_pattern=LICENSE_KEY_PATTERN,
        plugins_settings=BW_CONFIG.get_plugins_settings(),
        server_name=server_name,
        ui_user=admin_user,
        ui_reverse_proxy=ui_reverse_proxy,
        ui_reverse_proxy_url=ui_reverse_proxy_url,
        username=getenv("ADMIN_USERNAME", ""),
        password=getenv("ADMIN_PASSWORD", ""),
        ui_host=db_config.get("UI_HOST", getenv("UI_HOST", "")),
        auto_lets_encrypt=db_config.get("AUTO_LETS_ENCRYPT", getenv("AUTO_LETS_ENCRYPT", "no")),
        lets_encrypt_staging=db_config.get("USE_LETS_ENCRYPT_STAGING", getenv("USE_LETS_ENCRYPT_STAGING", "no")),
        lets_encrypt_wildcard=db_config.get("USE_LETS_ENCRYPT_WILDCARD", getenv("USE_LETS_ENCRYPT_WILDCARD", "no")),
        email_lets_encrypt=db_config.get("EMAIL_LETS_ENCRYPT", getenv("EMAIL_LETS_ENCRYPT", "")),
        lets_encrypt_server=db_config.get("LETS_ENCRYPT_SERVER", getenv("LETS_ENCRYPT_SERVER", "letsencrypt")),
        lets_encrypt_zerossl_api_key=db_config.get("LETS_ENCRYPT_ZEROSSL_API_KEY", getenv("LETS_ENCRYPT_ZEROSSL_API_KEY", "")),
        lets_encrypt_zerossl_api_retry=db_config.get("LETS_ENCRYPT_ZEROSSL_API_RETRY", getenv("LETS_ENCRYPT_ZEROSSL_API_RETRY", "3")),
        lets_encrypt_zerossl_api_retry_delay=db_config.get("LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY", getenv("LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY", "2")),
        lets_encrypt_zerossl_api_connect_timeout=db_config.get(
            "LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT", getenv("LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT", "5")
        ),
        lets_encrypt_zerossl_api_max_time=db_config.get("LETS_ENCRYPT_ZEROSSL_API_MAX_TIME", getenv("LETS_ENCRYPT_ZEROSSL_API_MAX_TIME", "20")),
        lets_encrypt_challenge=db_config.get("LETS_ENCRYPT_CHALLENGE", getenv("LETS_ENCRYPT_CHALLENGE", "http")),
        lets_encrypt_profile=db_config.get("LETS_ENCRYPT_PROFILE", getenv("LETS_ENCRYPT_PROFILE", "classic")),
        lets_encrypt_custom_profile=db_config.get("LETS_ENCRYPT_CUSTOM_PROFILE", getenv("LETS_ENCRYPT_CUSTOM_PROFILE", "")),
        lets_encrypt_disable_public_suffixes=db_config.get("LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES", getenv("LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES", "yes")),
        lets_encrypt_dns_provider=db_config.get("LETS_ENCRYPT_DNS_PROVIDER", getenv("LETS_ENCRYPT_DNS_PROVIDER", "")),
        lets_encrypt_dns_propagation=db_config.get("LETS_ENCRYPT_DNS_PROPAGATION", getenv("LETS_ENCRYPT_DNS_PROPAGATION", "default")),
        lets_encrypt_dns_credential_items=lets_encrypt_dns_credential_items,
        use_custom_ssl=db_config.get("USE_CUSTOM_SSL", getenv("USE_CUSTOM_SSL", "no")),
        custom_ssl_cert_priority=db_config.get("CUSTOM_SSL_CERT_PRIORITY", getenv("CUSTOM_SSL_CERT_PRIORITY", "file")),
        custom_ssl_cert=db_config.get("CUSTOM_SSL_CERT", getenv("CUSTOM_SSL_CERT", "")),
        custom_ssl_key=db_config.get("CUSTOM_SSL_KEY", getenv("CUSTOM_SSL_KEY", "")),
        custom_ssl_cert_data=db_config.get("CUSTOM_SSL_CERT_DATA", getenv("CUSTOM_SSL_CERT_DATA", "")),
        custom_ssl_key_data=db_config.get("CUSTOM_SSL_KEY_DATA", getenv("CUSTOM_SSL_KEY_DATA", "")),
        pro_license_key=db_config.get("PRO_LICENSE_KEY", getenv("PRO_LICENSE_KEY", "")),
        use_real_ip=db_config.get("USE_REAL_IP", getenv("USE_REAL_IP", "no")),
        use_proxy_protocol=db_config.get("USE_PROXY_PROTOCOL", getenv("USE_PROXY_PROTOCOL", "no")),
        real_ip_from=db_config.get("REAL_IP_FROM", getenv("REAL_IP_FROM", "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8")),
        real_ip_header=db_config.get("REAL_IP_HEADER", getenv("REAL_IP_HEADER", "X-Forwarded-For")),
        real_ip_recursive=db_config.get("REAL_IP_RECURSIVE", getenv("REAL_IP_RECURSIVE", "yes")),
        real_ip_from_urls=db_config.get("REAL_IP_FROM_URLS", getenv("REAL_IP_FROM_URLS", "")),
        # totp_qr_image=totp_qr_image,
        # totp_secret=TOTP.get_totp_pretty_key(session.get("tmp_totp_secret", "")),
    )


@setup.route("/setup/loading", methods=["GET"])
def setup_loading():
    DATA.load_from_file()

    try:
        # full=True: the wizard's own service carries USE_TEMPLATE=ui and takes USE_UI from that
        # template, which is never stored as a setting of its own. Reading the stored config here
        # therefore never sees a UI service and this page redirects to itself forever.
        db_config = BW_CONFIG.get_config(methods=False, full=True, filtered_settings=("SERVER_NAME", "USE_UI", "REVERSE_PROXY_URL"))
    except Exception:
        LOGGER.warning("Could not fetch config for setup loading page.")
        db_config = {"SERVER_NAME": ""}

    ui_service = {}

    try:
        ui_admin = API_CLIENT.get_admin_user()
    except (ApiClientError, ApiUnavailableError):
        ui_admin = None
    admin_creation_date = None
    if ui_admin and ui_admin.get("creation_date"):
        cd = ui_admin["creation_date"]
        admin_creation_date = datetime.fromisoformat(cd) if isinstance(cd, str) else cd
    admin_old_enough = admin_creation_date is not None and admin_creation_date < datetime.now().astimezone() - timedelta(minutes=5)

    for server_name in db_config["SERVER_NAME"].split():
        if server_name and db_config.get(f"{server_name}_USE_UI", "no") == "yes":
            if admin_old_enough:
                return redirect(url_for("login.login_page"), 303)
            ui_service = {"server_name": server_name, "url": db_config.get(f"{server_name}_REVERSE_PROXY_URL", "/")}
            break

    if not ui_service:
        sleep(1)
        return redirect(url_for("setup.setup_loading"))

    ui_service["url"] = ui_service.get("url") or "/"
    if not ui_service["url"].startswith("/"):
        ui_service["url"] = f"/{ui_service['url']}"
    if not ui_service["url"].endswith("/"):
        ui_service["url"] = f"{ui_service['url']}/"

    target_endpoint = request.args.get("target_endpoint", "")
    if target_endpoint and not match(
        rf"^https://{escape(ui_service['server_name'])}{escape(ui_service['url'])}/check$".replace("//check", "/check"), target_endpoint
    ):
        return Response(status=400)

    # Support an optional next parameter but sanitize (falls back to login)
    default_next = f"{ui_service['url']}login"
    requested_next = request.args.get("next")
    try:
        safe_next = _sanitize_internal_next(requested_next, default_next)
    except Exception:
        safe_next = default_next

    return render_template(
        "loading.html",
        message="Setting up Web UI...",
        target_endpoint=target_endpoint,
        next=safe_next,
    )
