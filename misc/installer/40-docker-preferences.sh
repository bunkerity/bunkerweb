# --- ask_docker_preferences helpers --------------------------------------
# Each helper is a no-op when its target value is already set (by a CLI flag);
# under --yes it fills a safe default or aborts when a value cannot be defaulted.

# Image tag — all types. derive_docker_image_tag always maps '~' → '-' so a
# Debian-style version (1.6.10~rc7) becomes a valid Docker Hub tag (1.6.10-rc7),
# whether it came from --image-tag, the interactive prompt, or BUNKERWEB_VERSION.
_docker_ask_image_tag() {
    local _default_tag
    _default_tag=$(derive_docker_image_tag "$BUNKERWEB_VERSION")
    if [ "$DOCKER_STACK_DETECTED" = "yes" ] \
        && { [ "$DOCKER_SYSLOG_EXPLICIT" = "yes" ] || [ -n "$DOCKER_CROWDSEC_FLAG$DOCKER_SETTINGS_CHANGE" ]; } \
        && [ "$DOCKER_IMAGE_TAG_EXPLICIT" != "yes" ] \
        && [ "$BUNKERWEB_VERSION_EXPLICIT" != "yes" ] \
        && [ -n "$DOCKER_INSTALLED_TAG" ]; then
        # A service-only reconfiguration must not inherit the installer's
        # current default tag or ask an unnecessary image-tag question.
        DOCKER_IMAGE_TAG="$DOCKER_INSTALLED_TAG"
    elif [ -n "$DOCKER_IMAGE_TAG" ]; then
        # Flag-provided — still normalize '~' → '-'.
        DOCKER_IMAGE_TAG=$(derive_docker_image_tag "$DOCKER_IMAGE_TAG")
    elif [ "$INTERACTIVE_MODE" != "yes" ]; then
        DOCKER_IMAGE_TAG="$_default_tag"
    else
        tui_section "🏷️  BunkerWeb Image Tag"
        while true; do
            DOCKER_IMAGE_TAG=$(tui_input "Image Tag" \
                "Docker Hub tag for the BunkerWeb images:" "$_default_tag") \
                || DOCKER_IMAGE_TAG="$_default_tag"
            [ -z "$DOCKER_IMAGE_TAG" ] && DOCKER_IMAGE_TAG="$_default_tag"
            # Normalize '~' → '-' before validating so a typed Debian-style version works.
            DOCKER_IMAGE_TAG=$(derive_docker_image_tag "$DOCKER_IMAGE_TAG")
            validate_docker_image_tag "$DOCKER_IMAGE_TAG" && break
            tui_msgbox "Invalid Tag" "Image tags allow letters, digits, '.', '_' and '-' only."
            DOCKER_IMAGE_TAG=""
        done
    fi
    # The 'dev' channel has no public Docker Hub image (dev CI builds are not pushed),
    # so a derived 'dev' tag yields a compose stack that fails to pull. Warn the user.
    if [ "$DOCKER_IMAGE_TAG" = "dev" ]; then
        print_warning "No public 'bunkerity/bunkerweb:dev' image is published; 'docker compose' will fail to pull it."
        print_warning "Pass --image-tag <published-tag> (e.g. latest, testing or a version), or build the dev image locally first."
    fi
}

# Web UI admin username + password — full/manager/ui.
_docker_ask_admin() {
    [ "${UI_ADMIN_CREATE:-}" != no ] || return 0
    if [ -z "$UI_ADMIN_USERNAME_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_section "👤 Web UI Admin Account"
            while true; do
                UI_ADMIN_USERNAME_INPUT=$(tui_input "Admin Username" \
                    "Username for the first Web UI admin:" "admin") \
                    || UI_ADMIN_USERNAME_INPUT="admin"
                [ -z "$UI_ADMIN_USERNAME_INPUT" ] && UI_ADMIN_USERNAME_INPUT="admin"
                validate_ui_admin_username "$UI_ADMIN_USERNAME_INPUT" && break
                tui_msgbox "Invalid Username" "Use letters, digits, '.', '_' and '-' (1–64 chars)."
                UI_ADMIN_USERNAME_INPUT=""
            done
        else
            UI_ADMIN_USERNAME_INPUT="admin"
        fi
    fi
    if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            while true; do
                UI_ADMIN_PASSWORD_INPUT=$(tui_password "Admin Password" \
                    "Web UI admin password (leave empty to auto-generate):") \
                    || UI_ADMIN_PASSWORD_INPUT=""
                if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
                    UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
                    break
                fi
                if validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT" \
                    && validate_docker_env_value "$UI_ADMIN_PASSWORD_INPUT"; then
                    break
                fi
                tui_msgbox "Invalid Password" "Need 8+ chars with a lowercase, uppercase, digit and special character — and no '\$', quote, backslash, ' #' (a space then #) or leading/trailing space."
                UI_ADMIN_PASSWORD_INPUT=""
            done
        else
            UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        fi
    fi
}

# The bundled database password goes into DATABASE_URI, so on top of the DB and .env
# rules it may hold URI-unreserved characters only (@ : / ? # % ... would break the URI).
validate_docker_db_password() {
    validate_db_password "$1" && validate_docker_env_value "$1" && [[ "$1" =~ ^[A-Za-z0-9._~-]+$ ]]
}

# 'bunkerweb' user password of the bundled database (MariaDB, MySQL or PostgreSQL) —
# full/manager. A re-run keeps the stored one: the data volume already holds it.
_docker_ask_db_password() {
    local _label
    _label=$(_docker_db_label)
    if [ -n "$DOCKER_DB_PASSWORD_GENERATED" ]; then
        if [ -n "$DB_PASSWORD_INPUT" ] && [ "$DB_PASSWORD_INPUT" != "$DOCKER_DB_PASSWORD_GENERATED" ]; then
            print_warning "Ignoring --db-password: the existing ${_label} data volume already holds the password stored in $DOCKER_ENV_FILE."
        fi
        return 0
    fi
    if [ -n "$DB_PASSWORD_INPUT" ]; then
        if ! validate_docker_db_password "$DB_PASSWORD_INPUT"; then
            print_error "The ${_label} password must be 8+ characters from letters, digits and . _ ~ - only (it is embedded in DATABASE_URI)."
            exit 1
        fi
        DOCKER_DB_PASSWORD_GENERATED="$DB_PASSWORD_INPUT"
        return 0
    fi
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        DOCKER_DB_PASSWORD_GENERATED=$(generate_secret 32) || secret_generation_failed
        return 0
    fi
    while true; do
        DOCKER_DB_PASSWORD_GENERATED=$(tui_password "Database Password" \
            "${_label} password for the 'bunkerweb' user (leave empty to auto-generate):") \
            || DOCKER_DB_PASSWORD_GENERATED=""
        if [ -z "$DOCKER_DB_PASSWORD_GENERATED" ]; then
            DOCKER_DB_PASSWORD_GENERATED=$(generate_secret 32) || secret_generation_failed
            break
        fi
        if validate_docker_db_password "$DOCKER_DB_PASSWORD_GENERATED"; then
            break
        fi
        tui_msgbox "Invalid Password" "Need 8+ chars from letters, digits and . _ ~ - only (the password is embedded in DATABASE_URI)."
        DOCKER_DB_PASSWORD_GENERATED=""
    done
}

# True when this run gave the --db-* option that sets $1 (its default value does not count).
_docker_db_flag_was_given() {
    local _i
    for _i in "${!_BW_EXPLICIT_VARS[@]}"; do
        [ "${_BW_EXPLICIT_VARS[$_i]}" = "$1" ] && return 0
    done
    return 1
}

# Every option that describes a connection to an existing server (--db-skip-probe, which
# does nothing in Docker, is not one).
_DOCKER_DB_OPTION_VARS=(DB_EXTERNAL_ENGINE DB_HOST_INPUT DB_PORT_INPUT DB_SSL_INPUT DB_SSL_VERIFY_INPUT DB_NAME_INPUT DB_USER_INPUT DB_PASSWORD_INPUT)

# The options, as the operator gave them (a flag or a BW_* variable), that set one of the
# variables in $@, each once and separated by commas.
_docker_db_options_given() {
    local _i _v _names=""
    for _i in "${!_BW_EXPLICIT_VARS[@]}"; do
        for _v in "$@"; do
            [ "${_BW_EXPLICIT_VARS[$_i]}" = "$_v" ] || continue
            case ", $_names, " in *", ${_BW_EXPLICIT_FLAGS[$_i]}, "*) ;; *) _names="${_names:+$_names, }${_BW_EXPLICIT_FLAGS[$_i]}" ;; esac
        done
    done
    printf '%s' "$_names"
}

# Options that describe an existing server: they mean nothing to a bundled container.
_docker_db_connection_flags_given() {
    [ -n "$DB_EXTERNAL_ENGINE$DB_HOST_INPUT$DB_PORT_INPUT$DB_SSL_INPUT$DB_SSL_VERIFY_INPUT" ]
}

# Database choice of a full/manager stack: the engine, then its password (bundled) or its
# connection (external). An existing stack already settled the engine (_docker_guard_db_engine).
_docker_ask_database() {
    if [ -z "$DOCKER_DB_ENGINE" ]; then
        _docker_pick_db_engine
    fi
    if [ "$DOCKER_DB_ENGINE" = "external" ]; then
        _docker_ask_external_database
        return 0
    fi
    _docker_check_bundled_options
    _docker_ask_db_password
}

# A bundled container is wired automatically: refuse what would be silently dropped.
_docker_check_bundled_options() {
    if _docker_db_connection_flags_given || [ "$DOCKER_DATABASE_URI_EXPLICIT" = "yes" ] \
        || _docker_db_flag_was_given DB_NAME_INPUT || _docker_db_flag_was_given DB_USER_INPUT; then
        print_error "--database-uri and the --db-engine/--db-host/--db-port/--db-name/--db-user/--db-ssl* options describe an existing server."
        print_error "They only apply with --database external; the bundled $(_docker_db_label) container is created with database 'db' and user 'bunkerweb'."
        exit 1
    fi
}

# The database options that cannot be honoured, refused before the first prompt and before a re-run
# at the installed version exits "already running" (which would drop them without a word).
_docker_check_db_options() {
    _docker_validate_db_options
    case "$INSTALL_TYPE" in full|manager) ;; *) return 0 ;; esac
    case "${DOCKER_DB_ENGINE:-$(_docker_requested_db_engine)}" in
        external)
            _docker_check_external_options
            # Unattended, connection options that replace a stored URI are complete or refused here: no prompt completes them.
            if [ "$INTERACTIVE_MODE" != "yes" ] && _docker_db_replacement_given; then _docker_require_external_connection; fi
            ;;
        mariadb|mysql|postgresql) _docker_check_bundled_options ;;
    esac
}

# 0 when this run gives connection options (not only name/user/password) to a stack that already stores a DATABASE_URI.
_docker_db_replacement_given() {
    [ -n "$DOCKER_DATABASE_URI" ] && [ "$DOCKER_DATABASE_URI_EXPLICIT" != "yes" ] && _docker_db_connection_flags_given
}

# 0 when this run gives a DATABASE_URI other than the stored one: a different --database-uri, or complete --db-* options
# that build a different one. Giving the stored connection again is no change. The option checks have already run.
_docker_db_replacement_requested() {
    [ -n "${DOCKER_DATABASE_URI_STORED:-}" ] || return 1
    case "$INSTALL_TYPE" in
        full|manager) [ "$(_docker_db_engine)" = "external" ] || return 1 ;;
        scheduler|ui|api) ;;
        *) return 1 ;;
    esac
    if [ "$DOCKER_DATABASE_URI_EXPLICIT" = "yes" ]; then
        [ "$DOCKER_DATABASE_URI" != "$DOCKER_DATABASE_URI_STORED" ]
        return
    fi
    _docker_db_connection_flags_given || return 1
    [ "$(build_external_db_dsn 2>/dev/null)" != "$DOCKER_DATABASE_URI_STORED" ]
}

# The options an external connection cannot be built without (the others have defaults).
_docker_require_external_connection() {
    local _missing=()
    [ -z "$DB_EXTERNAL_ENGINE" ] && _missing+=(--db-engine)
    [ -z "$DB_HOST_INPUT" ] && _missing+=(--db-host)
    [ -z "$DB_PASSWORD_INPUT" ] && _missing+=(--db-password)
    [ "${#_missing[@]}" -gt 0 ] || return 0
    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        print_error "A re-run at the installed version asks nothing more, so replacing the stored DATABASE_URI requires --database-uri, or: ${_missing[*]}"
    else
        print_error "--database external in non-interactive mode requires --database-uri, or: ${_missing[*]}"
    fi
    exit 1
}

# Engine of a fresh full/manager stack: --database (or --database-uri, which means external),
# else MariaDB; the interactive prompt offers all four with MariaDB preselected.
_docker_pick_db_engine() {
    local _req
    _req=$(_docker_requested_db_engine)
    case "$_req" in
        mariadb|mysql|postgresql|external) DOCKER_DB_ENGINE="$_req"; return 0 ;;
        none) _docker_refuse_sqlite ;;
        "") ;;
        *) print_error "Unknown database engine '$_req'."; exit 1 ;;
    esac
    DOCKER_DB_ENGINE="mariadb"
    [ "$INTERACTIVE_MODE" = "yes" ] || return 0
    tui_section "🗄️  Database"
    DOCKER_DB_ENGINE=$(tui_menu "Database" \
"BunkerWeb stores configuration, services and jobs in a database.
The scheduler, the Web UI and autoconf run in separate containers, so a
database server is required (SQLite is not available with Docker).
Pick \"external\" to plug BunkerWeb into a server you already operate." \
        "mariadb" \
        "mariadb"    "MariaDB (bundled container, default)" \
        "mysql"      "MySQL (bundled container)" \
        "postgresql" "PostgreSQL (bundled container)" \
        "external"   "Connect to an existing external database") \
        || DOCKER_DB_ENGINE="mariadb"
}

# Options that cannot go with the URI this run keeps: an explicit --database-uri already holds the host, port,
# database, user, password and SSL settings, and a stored one is only replaced as a whole.
_docker_check_external_options() {
    local _given
    if [ "$DOCKER_DATABASE_URI_EXPLICIT" = "yes" ]; then
        _given=$(_docker_db_options_given "${_DOCKER_DB_OPTION_VARS[@]}")
        if [ -n "$_given" ]; then
            print_error "--database-uri cannot be combined with ${_given}: the URI already carries the host, port, database name, user, password and SSL settings. Give either the URI or those options, not both."
            exit 1
        fi
    elif [ -n "$DOCKER_DATABASE_URI" ] && ! _docker_db_connection_flags_given; then
        _given=$(_docker_db_options_given DB_NAME_INPUT DB_USER_INPUT DB_PASSWORD_INPUT)
        if [ -n "$_given" ]; then
            print_error "${_given} cannot change the stored DATABASE_URI of $DOCKER_ENV_FILE on its own, it would be ignored."
            print_error "Give a whole --database-uri, or --db-engine --db-host --db-password (and any of --db-port/--db-name/--db-user/--db-ssl*) to build a new one."
            exit 1
        fi
    fi
}

# External database of a full/manager stack: --database-uri as given, or a DATABASE_URI built
# from the --db-* options (prompted for interactively) by the same code as the Linux install.
# The host is not probed from here: the containers may reach the server by a name or a network
# this host does not see, so the scheduler reports a wrong connection when it boots.
_docker_ask_external_database() {
    local _stored="$DOCKER_DATABASE_URI"
    _docker_check_external_options
    [ "$DOCKER_DATABASE_URI_EXPLICIT" = "yes" ] && return 0
    # A re-run keeps the stored URI unless the connection options replace it as a whole.
    if [ -n "$_stored" ] && ! _docker_db_connection_flags_given; then
        return 0
    fi
    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        _ask_external_database
    else
        _docker_require_external_connection
    fi
    [ -z "$_stored" ] || print_warning "The --db-* options build a new DATABASE_URI that replaces the stored DATABASE_URI of $DOCKER_ENV_FILE."
    DOCKER_DATABASE_URI=$(build_external_db_dsn) || {
        print_error "Could not build the external DATABASE_URI."
        exit 1
    }
    case "$DB_HOST_INPUT" in
        127.*|localhost|\[::1\])
            print_warning "Database host '${DB_HOST_INPUT}' is the container itself from inside the stack; use an address the containers can reach."
            ;;
    esac
}

# A re-run keeps the engine the stack was installed with: its data lives in that engine and the
# installer never migrates it. A stack from before the choice recorded nothing, so it is MariaDB.
_docker_guard_db_engine() {
    _docker_refuse_sqlite
    case "$INSTALL_TYPE" in full|manager) ;; *) return 0 ;; esac
    local _installed="" _requested
    case "$_BW_RECORDED_TYPE" in
        full|manager) _installed="${DOCKER_DB_ENGINE_INSTALLED:-mariadb}" ;;
        scheduler|ui|api)
            # --force-type-change from a headless type: its shared database is the stored URI.
            if [ -n "$DOCKER_DATABASE_URI" ] && [ "$DOCKER_DATABASE_URI_EXPLICIT" != "yes" ]; then _installed="external"; fi
            ;;
    esac
    [ -n "$_installed" ] || return 0
    _requested=$(_docker_requested_db_engine)
    if [ -n "$_requested" ] && [ "$_requested" != "$_installed" ]; then
        print_error "Database engine mismatch: the stack in $DOCKER_PROJECT_DIR uses $(_docker_db_label "$_installed"), but you asked for $(_docker_db_label "$_requested")."
        print_error "The installer never migrates data: the new database would start empty and the existing one would be left behind."
        print_error "To switch by hand, leave this stack and its volumes untouched until the new one works:"
        print_error "  1. Back up, from this directory: docker compose exec -T bw-scheduler bwcli plugin backup save (a dump for $(_docker_db_label "$_installed") only, it cannot be restored on another engine)."
        print_error "  2. Install the new engine from a directory whose Compose project name is different from $(_docker_project_name) (--compose-dir /opt/bunkerweb-new --database ${_requested}). The project name is the directory name in lowercase, any other character than a-z, 0-9, _ and - replaced by '-', so /one/BunkerWeb-New and /two/bunkerweb-new are one project and share bw-data. The installer refuses a project whose database volume already exists. Never move .env and docker-compose.yml aside to reinstall here."
        print_error "  3. Both stacks publish the same ports: give the new one other --http-port/--https-port/--ui-port, or run docker compose stop here first (docker compose down keeps its named volumes too)."
        print_error "  4. Move the data yourself: recreate your services, settings and custom configs in the Web UI or API of the new stack."
        print_error "  5. Once the new stack works, remove this one with docker compose down -v. The -v deletes its volumes for good."
        print_error "Nothing was changed. Drop the database options to keep $(_docker_db_label "$_installed")."
        exit 1
    fi
    DOCKER_DB_ENGINE="$_installed"
}

# --database / --db-* on the types that own no bundled database. Scheduler, UI and API connect
# to an existing server through --database-uri; a worker has no database at all.
_docker_validate_db_options() {
    local _given
    # Before any question: a SQLite URI (flag, BW_DATABASE_URI or the stored .env) is refused for every type.
    _docker_refuse_sqlite
    _given=$(_docker_db_options_given "${_DOCKER_DB_OPTION_VARS[@]}")
    case "$INSTALL_TYPE" in
        worker)
            if [ -n "$DB_INSTALL" ] || [ -n "$_given" ]; then
                print_error "--database and the --db-* options do not apply to a Docker worker: it owns no database.${_given:+ Remove: ${_given}.}"
                exit 1
            fi
            ;;
        scheduler|ui|api)
            if { [ -n "$DB_INSTALL" ] && [ "$DB_INSTALL" != "external" ]; } || [ -n "$_given" ]; then
                print_error "A Docker ${INSTALL_TYPE} connects to an existing database: give it with --database-uri (--database and --db-* do not apply).${_given:+ Remove: ${_given}.}"
                exit 1
            fi
            ;;
    esac
}


# Shared API token — manager/worker/scheduler. MUST be identical on every host,
# so it is operator-provided (never auto-generated for these types).
_docker_ask_shared_token() {
    [ -n "$DOCKER_API_TOKEN_GENERATED" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_error "--api-token is required for a non-interactive --docker ${INSTALL_TYPE} install."
        print_error "The token must be IDENTICAL on the manager and every worker/scheduler host."
        exit 1
    fi
    tui_section "🔑 Shared API Token" \
        "Authenticates the manager↔worker API. Use the SAME value on every host of this cluster."
    while true; do
        DOCKER_API_TOKEN_GENERATED=$(tui_password "Shared API Token" \
            "API token shared across the manager and all workers:") \
            || DOCKER_API_TOKEN_GENERATED=""
        if [ -z "$DOCKER_API_TOKEN_GENERATED" ]; then
            tui_msgbox "Token Required" "A shared API token is mandatory for manager/worker/scheduler installs."
            continue
        fi
        validate_docker_env_value "$DOCKER_API_TOKEN_GENERATED" && break
        tui_msgbox "Invalid Token" "The token must not contain '\$', a single quote or a backslash."
        DOCKER_API_TOKEN_GENERATED=""
    done
}

# Remote worker IPs (BUNKERWEB_INSTANCES) — manager/scheduler. May be empty.
_docker_ask_instances() {
    [ -n "$BUNKERWEB_INSTANCES_INPUT" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_warning "No worker instances configured (--instances); add them later via the scheduler."
        return 0
    fi
    tui_section "🔗 Remote Worker Instances" \
        "Space-separated IPs/hostnames of the BunkerWeb worker hosts this ${INSTALL_TYPE} controls."
    BUNKERWEB_INSTANCES_INPUT=$(tui_input "Worker Instances" \
        "Worker IPs/hostnames (space-separated, leave empty to add later):" "") \
        || BUNKERWEB_INSTANCES_INPUT=""
}

# Manager IP(s) for a worker — required (the worker whitelists them).
_docker_ask_manager_ip() {
    [ -n "$MANAGER_IP_INPUT" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_error "--manager-ip is required for a non-interactive --docker worker install."
        exit 1
    fi
    tui_section "🛡️  Manager API Access" \
        "IP(s) of the manager/scheduler allowed to push configuration to this worker."
    while true; do
        MANAGER_IP_INPUT=$(tui_input "Manager IP" \
            "Manager IP address(es) (space-separated):" "") \
            || MANAGER_IP_INPUT=""
        [ -n "$MANAGER_IP_INPUT" ] && break
        tui_msgbox "Manager IP Required" "A worker must know the IP of its manager."
    done
}

# External DATABASE_URI — scheduler/ui/api (they share one database).
_docker_ask_database_uri() {
    [ -n "$DOCKER_DATABASE_URI" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_error "--database-uri is required for a non-interactive --docker ${INSTALL_TYPE} install."
        exit 1
    fi
    tui_section "🗄️  Shared Database" \
        "This ${INSTALL_TYPE} container connects to the database shared by the rest of the deployment."
    while true; do
        DOCKER_DATABASE_URI=$(tui_input "Database URI" \
            "DATABASE_URI of the shared database (e.g. mariadb+pymysql://bunkerweb:pass@10.0.0.5:3306/db):" "") \
            || DOCKER_DATABASE_URI=""
        if [ -z "$DOCKER_DATABASE_URI" ]; then
            tui_msgbox "URI Required" "A DATABASE_URI is mandatory for this type."
            continue
        fi
        validate_docker_env_value "$DOCKER_DATABASE_URI" && break
        tui_msgbox "Invalid URI" "The URI must not contain '\$', a single quote or a backslash (avoid those in the DB password)."
        DOCKER_DATABASE_URI=""
    done
}

# FastAPI admin credentials — api type.
_docker_ask_api_creds() {
    if [ -z "$API_USERNAME_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_section "👤 FastAPI Admin Account"
            while true; do
                API_USERNAME_INPUT=$(tui_input "API Username" \
                    "Username for the FastAPI admin:" "admin") || API_USERNAME_INPUT="admin"
                [ -z "$API_USERNAME_INPUT" ] && API_USERNAME_INPUT="admin"
                validate_ui_admin_username "$API_USERNAME_INPUT" \
                    && validate_docker_env_value "$API_USERNAME_INPUT" && break
                tui_msgbox "Invalid Username" "Use letters, digits, '.', '_' and '-' (1–64 chars)."
                API_USERNAME_INPUT=""
            done
        else
            API_USERNAME_INPUT="admin"
        fi
    fi
    if [ -z "$API_PASSWORD_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            while true; do
                API_PASSWORD_INPUT=$(tui_password "API Password" \
                    "FastAPI admin password (leave empty to auto-generate):") \
                    || API_PASSWORD_INPUT=""
                if [ -z "$API_PASSWORD_INPUT" ]; then
                    API_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
                    break
                fi
                if validate_ui_admin_password "$API_PASSWORD_INPUT" \
                    && validate_docker_env_value "$API_PASSWORD_INPUT"; then
                    break
                fi
                tui_msgbox "Invalid Password" "Need 8+ chars with a lowercase, uppercase, digit and special character — and no '\$', quote, backslash, ' #' (a space then #) or leading/trailing space."
                API_PASSWORD_INPUT=""
            done
        else
            API_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        fi
    fi
}

# Returns 1 only when the web UI certainly drops every key of $1 (src/ui/utils/gunicorn.conf.py, TOTP
# steps 2 and 3); in any doubt it returns 0 and the value is kept, because replacing a working key breaks
# existing two-factor enrolments. The UI strips the value, then parses it as JSON: a dict or list yields
# keys only from string values, anything else that parses (number, true, false, null, NaN, Infinity) yields
# none; a value that is not valid JSON is split with str.split() (Unicode whitespace). Keys of any other
# length than 43 are dropped. Decision, in order:
#   - exactly a JSON number                          -> certain reject (a 43-digit key is an int)
#   - a byte outside printable ASCII and whitespace  -> uncertain, keep (Python splits on U+00A0, U+0085,
#                                                       \x1c-\x1f ... and bash does not)
#   - starts with [ or { after trimming              -> uncertain, keep (JSON or not, we do not parse it)
#   - else split on ASCII whitespace: no token of exactly 43 characters -> certain reject, else keep
# _docker_env_last_assignments refuses a quote in a .env value, so a loaded value is never a JSON string.
# A value that parses as JSON and is not a number or a dict/list is shorter than 43 characters, so the
# length rule rejects it as the UI does. No python3 or jq: a shell test is enough.
_docker_totp_keys_usable() {
    local LC_ALL=C _v="$1" _k
    local -a _keys
    _v="${_v#"${_v%%[![:space:]]*}"}"
    _v="${_v%"${_v##*[![:space:]]}"}"
    [[ "$_v" =~ ^-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$ ]] && return 1
    [[ "$_v" =~ [^[:print:][:space:]] ]] && return 0
    case "$_v" in
        '['*|'{'*) return 0 ;;
    esac
    IFS=$' \t\n\v\f\r' read -r -d '' -a _keys <<< "$_v" || true
    for _k in "${_keys[@]}"; do
        [ "${#_k}" -eq 43 ] && return 0
    done
    return 1
}

# 0 when this install type writes TOTP_ENCRYPTION_KEYS and the value loaded from an existing .env is
# one the web UI would drop (an empty value is not repaired: the UI keeps its own keys then).
_docker_totp_key_needs_repair() {
    case "$INSTALL_TYPE" in full|manager|ui) ;; *) return 1 ;; esac
    [ -n "$DOCKER_TOTP_KEY_GENERATED" ] && ! _docker_totp_keys_usable "$DOCKER_TOTP_KEY_GENERATED"
}

# Fill DOCKER_TOTP_KEY_GENERATED (full/manager/ui) with a 43-character key. A value loaded from
# an existing .env that the web UI would drop is replaced: the UI would generate random keys
# at every start and two-factor would break whenever bw-ui is recreated. A drawn key must be 43
# characters of [A-Za-z0-9] and must not read as a JSON number (digits, or digits with an exponent):
# otherwise it is drawn again.
_docker_ensure_totp_key() {
    local _i
    if [ -n "$DOCKER_TOTP_KEY_GENERATED" ] && ! _docker_totp_keys_usable "$DOCKER_TOTP_KEY_GENERATED"; then
        print_warning "The TOTP_ENCRYPTION_KEYS of the existing .env was not usable by the web UI (it needs keys of exactly 43 characters), so a new one was written. Users with two-factor enabled log in once with a recovery code and enrol again."
        DOCKER_TOTP_KEY_GENERATED=""
    fi
    for _i in 1 2 3 4 5; do
        [ -z "$DOCKER_TOTP_KEY_GENERATED" ] || break
        DOCKER_TOTP_KEY_GENERATED=$(generate_secret 43) || secret_generation_failed
        [[ "$DOCKER_TOTP_KEY_GENERATED" =~ ^[A-Za-z0-9]{43}$ && ! "$DOCKER_TOTP_KEY_GENERATED" =~ ^[0-9]+([eE][0-9]+)?$ ]] || DOCKER_TOTP_KEY_GENERATED=""
    done
    [ -n "$DOCKER_TOTP_KEY_GENERATED" ] || secret_generation_failed
    return 0
}

# Pre-load secrets from an existing .env so a re-run keeps the values tied to
# persistent state (the database password baked into the bw-data volume, the
# TOTP key that decrypts stored 2FA secrets, the Flask session secret, ...)
# instead of rotating them. Only fills globals that are still empty — an
# explicit CLI flag always wins.
_DOCKER_ENV_LOADED="no"
_docker_load_existing_env() {
    [ -f "$DOCKER_ENV_FILE" ] || return 0
    # Idempotent: _docker_check_existing_stack calls this early (so the install
    # type is known before the menu) and ask_docker_preferences calls it again.
    [ "$_DOCKER_ENV_LOADED" = "yes" ] && return 0
    _DOCKER_ENV_LOADED="yes"
    local _key="" _retained="" _has_key=no
    local _loaded="no" _pair _k _v _assignments _pw_mariadb="" _pw_mysql="" _pw_postgresql="" _pw=""
    _assignments=$(_docker_env_last_assignments "$DOCKER_ENV_FILE") || exit 1
    while IFS= read -r _pair || [ -n "$_pair" ]; do
        case "$_pair" in ''|'#'*) continue ;; esac
        _k=${_pair%%=*}
        _v=${_pair#*=}
        case "$_k" in
            # Kept apart until the whole file is read: the recorded engine, wherever BW_DB_ENGINE sits, picks one.
            MARIADB_PASSWORD)     _pw_mariadb="$_v" ;;
            MYSQL_PASSWORD)       _pw_mysql="$_v" ;;
            POSTGRES_PASSWORD)    _pw_postgresql="$_v" ;;
            # Absent on a stack generated before the engine choice: that stack is MariaDB.
            BW_DB_ENGINE)         case "$_v" in
                                      mysql|postgresql|external) DOCKER_DB_ENGINE_INSTALLED="$_v" ;;
                                      *) print_error "Unsupported BW_DB_ENGINE '${_v}' in $DOCKER_ENV_FILE (expected mysql, postgresql or external)."; exit 1 ;;
                                  esac ;;
            TOTP_ENCRYPTION_KEYS) [ -z "$DOCKER_TOTP_KEY_GENERATED" ]     && { DOCKER_TOTP_KEY_GENERATED="$_v";     _loaded="yes"; } ;;
            FLASK_SECRET)         [ -z "$DOCKER_FLASK_SECRET_GENERATED" ] && { DOCKER_FLASK_SECRET_GENERATED="$_v"; _loaded="yes"; } ;;
            API_TOKEN)
                if [ -z "$DOCKER_API_TOKEN_GENERATED" ]; then
                    DOCKER_API_TOKEN_GENERATED="$_v"
                    _loaded=yes
                elif [ "$DOCKER_API_TOKEN_GENERATED" != "$_v" ]; then
                    DOCKER_SETTINGS_CHANGE="Docker settings"
                fi ;;
            ADMIN_USERNAME)       [ -z "$UI_ADMIN_USERNAME_INPUT" ]       && { UI_ADMIN_USERNAME_INPUT="$_v";       _loaded="yes"; } ;;
            ADMIN_PASSWORD)       [ -z "$UI_ADMIN_PASSWORD_INPUT" ]       && { UI_ADMIN_PASSWORD_INPUT="$_v";       _loaded="yes"; } ;;
            API_USERNAME)         [ -z "$API_USERNAME_INPUT" ]           && { API_USERNAME_INPUT="$_v";            _loaded="yes"; } ;;
            API_PASSWORD)         [ -z "$API_PASSWORD_INPUT" ]           && { API_PASSWORD_INPUT="$_v";            _loaded="yes"; } ;;
            DATABASE_URI)         DOCKER_DATABASE_URI_STORED="$_v"
                                  [ -z "$DOCKER_DATABASE_URI" ]          && { DOCKER_DATABASE_URI="$_v";           _loaded="yes"; } ;;
            # Host ports — reused so an upgrade never silently moves a stack
            # back to the default ports. Only possible because these globals now
            # start empty; see the declaration block.
            HTTP_PORT)            [ -z "$DOCKER_HTTP_PORT" ]             && DOCKER_HTTP_PORT="$_v" ;;
            HTTPS_PORT)           [ -z "$DOCKER_HTTPS_PORT" ]            && DOCKER_HTTPS_PORT="$_v" ;;
            UI_PORT)              [ -z "$DOCKER_UI_PORT" ]               && DOCKER_UI_PORT="$_v" ;;
            API_PORT)             [ -z "$DOCKER_API_PORT" ]              && DOCKER_API_PORT="$_v" ;;
            FASTAPI_PORT)         [ -z "$DOCKER_FASTAPI_PORT" ]          && DOCKER_FASTAPI_PORT="$_v" ;;
            BUNKERWEB_INSTANCES)  [ -z "$BUNKERWEB_INSTANCES_INPUT" ]    && BUNKERWEB_INSTANCES_INPUT="$_v" ;;
            API_WHITELIST_IP)     DOCKER_LOADED_WHITELIST="$_v" ;;
            # The project name owns every volume and network of the stack. Pin
            # it verbatim; _docker_project_name must never recompute it.
            COMPOSE_PROJECT_NAME) [ -z "$DOCKER_PROJECT_NAME" ]          && DOCKER_PROJECT_NAME="$_v" ;;
            # Bookkeeping written by previous runs of this script.
            BW_TAG)               DOCKER_INSTALLED_TAG="$_v" ;;
            BW_INSTALL_FASTAPI|_BW_FASTAPI_BIND|BW_INSTALL_UI_DIRECT|_BW_UI_BIND|BW_INSTALL_WIZARD|BW_INSTALL_UI_ADMIN|OVERRIDE_ADMIN_CREDS|\
            BW_INSTALL_REDIS|_BW_REDIS_*|BW_INSTALL_DNS|BW_INSTALL_API_HTTPS)
                if [ "$DOCKER_STACK_DETECTED" = yes ]; then DOCKER_SAVED[$_k]="$_v"; fi ;;
            BW_INSTALL_CROWDSEC)  DOCKER_CROWDSEC_SAVED="$_v" ;;
            BW_INSTALL_CROWDSEC_APPSEC) DOCKER_APPSEC_SAVED="$_v" ;;
            CROWDSEC_API_KEY)     _key="$_v"; _has_key=yes ;;
            _BW_CROWDSEC_API_KEY) _retained="$_v" ;;
            CROWDSEC_*|USE_CROWDSEC) DOCKER_CROWDSEC_CUSTOM=yes ;;
            BW_INSTALL_SYSLOG)   case "$_v" in yes|no) DOCKER_SYSLOG_SAVED="$_v" ;; *) print_warning "Ignoring invalid BW_INSTALL_SYSLOG in $DOCKER_ENV_FILE." ;; esac ;;
            _BW_COMPOSE_SHA256)   _BW_RECORDED_COMPOSE_SHA256="$_v" ;;
            _BW_SYSLOG_SHA256)    _BW_RECORDED_SYSLOG_SHA256="$_v" ;;
        esac
    done <<< "$_assignments"

    if [ "${DOCKER_STACK_DETECTED:-no}" = yes ]; then
        case "$DOCKER_CROWDSEC_SAVED:$DOCKER_APPSEC_SAVED" in
            yes:yes|yes:no)
                if [ -z "$_key" ]; then
                    print_error "Restore CROWDSEC_API_KEY in $DOCKER_ENV_FILE. The existing CrowdSec bouncer needs its original key."
                    exit 1
                fi
                CROWDSEC_API_KEY="$_key"
                ;;
            no:no) CROWDSEC_API_KEY="$_retained" ;;
            *) print_error "Invalid CrowdSec installation markers in $DOCKER_ENV_FILE."; exit 1 ;;
        esac
    fi
    if [ "$_has_key" = yes ] && [ "$DOCKER_CROWDSEC_SAVED" != yes ]; then DOCKER_CROWDSEC_CUSTOM=yes; fi

    # The database password of the recorded engine (a stack from before the choice is MariaDB). A variable of
    # another engine, left by an operator or an earlier switch, never replaces it; the re-run carries it over.
    case "${DOCKER_DB_ENGINE_INSTALLED:-mariadb}" in
        mariadb)    _pw="$_pw_mariadb" ;;
        mysql)      _pw="$_pw_mysql" ;;
        postgresql) _pw="$_pw_postgresql" ;;
    esac
    if [ -n "$_pw" ] && [ -z "$DOCKER_DB_PASSWORD_GENERATED" ]; then
        DOCKER_DB_PASSWORD_GENERATED="$_pw"
        _loaded="yes"
    fi

    # MANAGER_IP_INPUT is never stored verbatim — only the composed worker
    # whitelist is (render_docker_env writes "127.0.0.0/8 ${MANAGER_IP_INPUT}").
    # Recover it by stripping that known literal prefix, otherwise a
    # non-interactive worker re-run dies in _docker_ask_manager_ip on
    # "--manager-ip is required", which makes worker upgrades impossible.
    # A hand-edited whitelist simply leaves it empty, so the existing prompt or
    # hard error still fires — a loud failure, never silent corruption.
    if [ "$INSTALL_TYPE" = "worker" ] && [ -z "$MANAGER_IP_INPUT" ] && [ -n "$DOCKER_LOADED_WHITELIST" ]; then
        case "$DOCKER_LOADED_WHITELIST" in
            "127.0.0.0/8 "*) MANAGER_IP_INPUT="${DOCKER_LOADED_WHITELIST#127.0.0.0/8 }" ;;
        esac
    fi

    if [ "$_loaded" = "yes" ]; then
        print_warning "Reusing existing secrets from $DOCKER_ENV_FILE so a re-run keeps the DB/UI/2FA values that persisted data depends on."
        print_warning "Delete that file first if you intend to rotate them."
    fi
    return 0
}

# Fill the standalone-deploy port defaults for whatever _docker_load_existing_env
# did not reuse and no --*-port flag set. Must run after that reload.
_docker_default_ports() {
    [ -z "$DOCKER_HTTP_PORT" ]    && DOCKER_HTTP_PORT="80"
    [ -z "$DOCKER_HTTPS_PORT" ]   && DOCKER_HTTPS_PORT="443"
    [ -z "$DOCKER_API_PORT" ]     && DOCKER_API_PORT="5000"
    [ -z "$DOCKER_UI_PORT" ]      && DOCKER_UI_PORT="7000"
    [ -z "$DOCKER_FASTAPI_PORT" ] && DOCKER_FASTAPI_PORT="8888"
    return 0
}

# Resolve DOCKER_PROJECT_DIR and the two file paths derived from it. Idempotent:
# main() calls it before the install-type menu so _docker_check_existing_stack
# can see an existing stack, and ask_docker_preferences calls it again.
_docker_resolve_project_dir() {
    if [ -n "$DOCKER_COMPOSE_FILE" ]; then
        [ -n "$DOCKER_SYSLOG_FILE" ] || DOCKER_SYSLOG_FILE="$DOCKER_PROJECT_DIR/syslog-ng.conf"
        return 0
    fi
    # Compose directory — current working directory unless --compose-dir set it.
    if [ -z "$DOCKER_PROJECT_DIR" ]; then
        DOCKER_PROJECT_DIR=$(pwd -P)
    elif [ ! -e "$DOCKER_PROJECT_DIR" ]; then
        # Creating a new directory must wait until the Compose version check has passed.
        DOCKER_PROJECT_DIR=$(realpath -m -- "$DOCKER_PROJECT_DIR") || exit 1
    else
        DOCKER_PROJECT_DIR=$(cd "$DOCKER_PROJECT_DIR" 2>/dev/null && pwd -P) || {
            print_error "Compose directory is not accessible: $DOCKER_PROJECT_DIR"
            exit 1
        }
    fi
    DOCKER_COMPOSE_FILE="$DOCKER_PROJECT_DIR/docker-compose.yml"
    DOCKER_ENV_FILE="$DOCKER_PROJECT_DIR/.env"
    DOCKER_SYSLOG_FILE="$DOCKER_PROJECT_DIR/syslog-ng.conf"
    if [ "$DOCKER_PROJECT_DIR" = "/root" ]; then
        print_warning "Compose files will be written to /root — consider re-running from a dedicated directory (e.g. --compose-dir /opt/bunkerweb-docker)."
    fi
    return 0
}

# Read the install type back out of the .env header that render_docker_env
# writes ("# BunkerWeb Docker stack (<type>) — generated by install-bunkerweb.sh").
# Echoes the type, or nothing when the marker is absent. That marker is the
# "this script generated this stack" gate: without it the directory belongs to
# somebody else and _docker_check_existing keeps its clobber protection.
_docker_marker_type() {
    [ -f "$DOCKER_ENV_FILE" ] || return 1
    head -n1 "$DOCKER_ENV_FILE" 2>/dev/null | sed -n \
        's/^# BunkerWeb Docker stack (\(full\|manager\|worker\|scheduler\|ui\|api\)).*generated by install-bunkerweb\.sh.*$/\1/p'
}

# Service that always exists for a given install type, used to read the version
# actually running rather than trusting the tag recorded in .env.
_docker_probe_service() {
    case "$INSTALL_TYPE" in
        full|manager|scheduler) printf 'bw-scheduler' ;;
        worker)                 printf 'bunkerweb' ;;
        ui)                     printf 'bw-ui' ;;
        api)                    printf 'bw-api' ;;
    esac
}

# Version reported by the running stack. BW_TAG cannot answer this: latest /
# testing / dev float, and an interrupted `up -d` leaves a new BW_TAG over a
# half-recreated stack. Falls back to the recorded tag when nothing is running.
_docker_installed_version() {
    local _svc _v
    _svc=$(_docker_probe_service)
    [ -n "$_svc" ] || return 1
    if _docker_compose ps --services --status running 2>/dev/null | grep -qx "$_svc"; then
        _v=$(_docker_compose exec -T "$_svc" cat /usr/share/bunkerweb/VERSION 2>/dev/null | tr -d '[:space:]')
        if [ -n "$_v" ]; then
            DOCKER_INSTALLED_VERSION="$_v"
            print_status "Detected running BunkerWeb version: ${_v} (read from the ${_svc} container)"
            return 0
        fi
    fi
    DOCKER_INSTALLED_VERSION="$DOCKER_INSTALLED_TAG"
    print_status "Stack is not running — using the image tag recorded in .env: ${DOCKER_INSTALLED_TAG:-unknown}"
    return 0
}

# Detect a stack this script generated in DOCKER_PROJECT_DIR and adopt its
# topology. Runs from main() BEFORE the interactive install-type menu, so the
# operator is never asked to re-state a topology we can read off disk.
# The version comparison happens later, in _docker_resolve_upgrade_scenario,
# once the target tag is known.
_docker_check_existing_stack() {
    _docker_resolve_project_dir
    [ -f "$DOCKER_COMPOSE_FILE" ] && [ -f "$DOCKER_ENV_FILE" ] || return 0

    _BW_RECORDED_TYPE=$(_docker_marker_type)
    if [ -z "$_BW_RECORDED_TYPE" ]; then
        # Compose files that are not ours — leave them to _docker_check_existing.
        return 0
    fi

    DOCKER_STACK_DETECTED="yes"
    print_status "Detected an existing BunkerWeb Docker stack in $DOCKER_PROJECT_DIR"
    print_status "Detected install type: $(_install_type_label "$_BW_RECORDED_TYPE")"

    # Reconcile the operator's --type flag against what is on disk, mirroring
    # the Linux guard in check_existing_installation.
    if [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "$_BW_RECORDED_TYPE" ]; then
        if [ "$FORCE_TYPE_CHANGE" != "yes" ]; then
            print_error "Install type mismatch: the stack in $DOCKER_PROJECT_DIR is $(_install_type_label "$_BW_RECORDED_TYPE"), but you passed --${INSTALL_TYPE}."
            print_error "Changing install type on upgrade is destructive. Pass --force-type-change to confirm, or drop the --${INSTALL_TYPE} flag to upgrade in place."
            exit 1
        fi
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            if ! tui_yesno "Install Type Change" \
"You passed --force-type-change.
Existing stack: $(_install_type_label "$_BW_RECORDED_TYPE")
Requested:      $(_install_type_label "$INSTALL_TYPE")

The running containers are replaced with a different topology. Named
volumes the new topology does not use are left behind, not migrated.

Proceed with topology change?" "no"; then
                print_status "Topology change cancelled."
                exit 0
            fi
        fi
        print_warning "Install type change on upgrade: $(_install_type_label "$_BW_RECORDED_TYPE") -> $(_install_type_label "$INSTALL_TYPE") (--force-type-change)."
    else
        INSTALL_TYPE="$_BW_RECORDED_TYPE"
    fi

    # Autoconf variant is not recorded in .env — read it off the compose file,
    # which is the thing that actually defines the stack.
    if [ -z "$DOCKER_AUTOCONF" ]; then
        if grep -q '^  bw-autoconf:' "$DOCKER_COMPOSE_FILE" 2>/dev/null; then
            DOCKER_AUTOCONF="yes"
        else
            DOCKER_AUTOCONF="no"
        fi
    fi

    _docker_load_existing_env
    _docker_default_ports
    _docker_guard_db_engine
    # Before the first Compose call (the version probe of the upgrade decision is one): an exported project name
    # must not send this run to another project than the one the stack runs under.
    _docker_refuse_stack_of_another_project
    return 0
}

_docker_check_crowdsec_version() {
    [ "$CROWDSEC_INSTALL" = yes ] || return 0
    local _version _core
    _version=$(docker compose version --short 2>/dev/null) || _version=""
    _core=${_version#v}
    if ! [[ "$_core" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+].*)?$ ]] || _docker_is_downgrade 2.23.1 "${_core%%+*}"; then
        print_error "CrowdSec requires Docker Compose 2.23.1 or later for inline configs (found ${_version:-unknown})."
        exit 1
    fi
}

_docker_resolve_crowdsec() {
    if [ "$INSTALL_TYPE" != full ]; then
        if [ -n "$DOCKER_CROWDSEC_FLAG" ] || [ "$DOCKER_CROWDSEC_SAVED" = yes ]; then
            print_error "CrowdSec options (--crowdsec, --crowdsec-appsec, --no-crowdsec) require a Full Docker installation."
            exit 1
        fi
        return 0
    fi
    if [ -n "$DOCKER_CROWDSEC_FLAG" ]; then
        CROWDSEC_APPSEC_INSTALL=no
        if [ "$DOCKER_CROWDSEC_FLAG" = --crowdsec-appsec ]; then CROWDSEC_APPSEC_INSTALL=yes; fi
    elif [ "$DOCKER_STACK_DETECTED" = yes ]; then
        CROWDSEC_INSTALL="$DOCKER_CROWDSEC_SAVED"
        CROWDSEC_APPSEC_INSTALL="$DOCKER_APPSEC_SAVED"
    elif [ "$INTERACTIVE_MODE" = yes ] && [ "$DRY_RUN" != yes ] && [ "$DOCKER_SYSLOG" != no ]; then
        _ask_crowdsec
        if [ "$CROWDSEC_INSTALL" = yes ]; then _ask_crowdsec_appsec; fi
    fi
    if [ "$CROWDSEC_INSTALL" = yes ]; then
        if [ "$DOCKER_SYSLOG" = no ]; then
            print_error "CrowdSec requires local log collection. Drop --no-syslog or disable CrowdSec with --no-crowdsec."
            exit 1
        fi
        if [ "$DOCKER_NEED_INSTALL" != yes ] && [ "$DRY_RUN" != yes ]; then _docker_check_crowdsec_version; fi
        if [ "$DOCKER_SYSLOG" != yes ] && [ "$DOCKER_SYSLOG_SAVED" != yes ]; then
            print_status "Enabling local log collection (bw-syslog) for CrowdSec."
        fi
        DOCKER_SYSLOG=yes
        DOCKER_SYSLOG_EXPLICIT=yes
    fi
    [ "$CROWDSEC_INSTALL" = yes ] || [ -n "$DOCKER_CROWDSEC_FLAG" ] || return 0
    if [ "$DOCKER_CROWDSEC_CUSTOM" = yes ]; then
        print_error "Found custom CrowdSec settings in $DOCKER_ENV_FILE. Manage CrowdSec manually or move those settings first."
        exit 1
    fi
    [ "$DOCKER_STACK_DETECTED" = yes ] || return 0
    # A missing service must not be reported as enabled, even on a dry run or same-version exit.
    if [ "$DOCKER_CROWDSEC_SAVED" = yes ] && ! grep -q '^  crowdsec:$' "$DOCKER_COMPOSE_FILE"; then
        print_error "The saved CrowdSec service is missing from docker-compose.yml. Restore the generated file before continuing."
        exit 1
    fi
}

_docker_syslog_container_is_managed() {
    _docker_container_is_managed "$1" syslog
}

# A manually managed service can have the same Compose service name.
_docker_container_is_managed() {
    local _id="${1:-}" _component="$2" _project _labels _topology
    [ -n "$_id" ] || return 1
    _project=$(_docker_project_name)
    _labels=$(docker inspect -f '{{index .Config.Labels "com.bunkerweb.installer"}}|{{index .Config.Labels "io.bunkerweb.installer.component"}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|{{.Config.Image}}' "$_id" 2>/dev/null) || return 1
    case "$_component" in
        syslog) [ "$_labels" = "install-bunkerweb.sh|syslog|$_project|bw-syslog|balabit/syslog-ng:4.10.2" ] || return 1 ;;
        crowdsec) [ "$_labels" = "install-bunkerweb.sh|crowdsec|$_project|crowdsec|crowdsecurity/crowdsec:v1.8.0" ] || return 1 ;;
        *) return 1 ;;
    esac
    _topology=$(docker inspect -f '{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Destination}}|{{.RW}};{{end}}{{range $name, $_ := .NetworkSettings.Networks}}{{$name}};{{end}}{{if .HostConfig.PortBindings}}PORT_BINDINGS;{{end}}' "$_id" 2>/dev/null) || return 1
    if [ "$_component" = crowdsec ]; then
        case ";$_topology;" in *";volume|${_project}_bw-logs|/var/log/bunkerweb|false;"*) ;; *) return 1 ;; esac
        case ";$_topology;" in *";volume|${_project}_crowdsec-data|/var/lib/crowdsec/data|true;"*) ;; *) return 1 ;; esac
        case ";$_topology;" in *";volume|${_project}_crowdsec-config|/etc/crowdsec|true;"*) ;; *) return 1 ;; esac
    else
        case ";$_topology;" in *";volume|${_project}_bw-logs|/var/log/bunkerweb|true;"*) ;; *) return 1 ;; esac
        case ";$_topology;" in *";bind||/etc/syslog-ng/syslog-ng.conf|false;"*) ;; *) return 1 ;; esac
    fi
    case ";$_topology;" in *";${_project}_bw-universe;"*) ;; *) return 1 ;; esac
    case "$_topology" in *";PORT_BINDINGS;"*) return 1 ;; esac
}

_docker_crowdsec_containers() {
    docker ps -aq --filter "label=com.docker.compose.project=$(_docker_project_name)" \
        --filter "label=com.docker.compose.service=crowdsec"
}

_docker_syslog_compose_is_managed() {
    [ -f "$DOCKER_COMPOSE_FILE" ] || return 1
    awk '
        /^  bw-syslog:$/ { in_service=1; saw_service=1; next }
        in_service && /^  [^ ]/ { in_service=0 }
        in_service && /^    image: balabit\/syslog-ng:4\.10\.2$/ { saw_image=1 }
        in_service && /^      com\.bunkerweb\.installer: "install-bunkerweb\.sh"$/ { saw_installer=1 }
        in_service && /^      io\.bunkerweb\.installer\.component: "syslog"$/ { saw_component=1 }
        in_service && /^      - bw-logs:\/var\/log\/bunkerweb$/ { saw_logs=1 }
        in_service && /^      - \.\/syslog-ng\.conf:\/etc\/syslog-ng\/syslog-ng\.conf:ro$/ { saw_config=1 }
        in_service && /^      - bw-universe$/ { saw_network=1 }
        in_service && /^    ports:/ { saw_ports=1 }
        END { exit !(saw_service && saw_image && saw_installer && saw_component && saw_logs && saw_config && saw_network && !saw_ports) }
    ' "$DOCKER_COMPOSE_FILE"
}

_docker_find_syslog_container() {
    local _project _id
    _project=$(_docker_project_name)
    while IFS= read -r _id; do
        [ -n "$_id" ] || continue
        if _docker_syslog_container_is_managed "$_id"; then
            printf '%s' "$_id"
            return 0
        fi
    done < <(docker ps -aq \
        --filter "label=com.docker.compose.project=$_project" \
        --filter "label=com.docker.compose.service=bw-syslog" 2>/dev/null)
}

# Resolve the persisted/default state before the version decision. Explicit
# flags are the only way to change an existing stack; a fresh interactive Full
# install defaults to yes, while unattended fresh installs default to no.
_docker_resolve_syslog() {
    if [ "$INSTALL_TYPE" != "full" ]; then
        if [ "$DOCKER_SYSLOG_EXPLICIT" = "yes" ] && [ "$DOCKER_SYSLOG" = "yes" ]; then
            print_error "--syslog only applies to Full Docker installations (standard or autoconf)."
            exit 1
        fi
        DOCKER_SYSLOG="no"
        return 0
    fi

    DOCKER_SYSLOG_CONFIG_PRESERVE="no"
    DOCKER_SYSLOG_CHANGED="no"
    DOCKER_SYSLOG_STALE="no"
    DOCKER_SYSLOG_COMPOSE_MANAGED="no"
    DOCKER_SYSLOG_CONTAINER_ID=""
    DOCKER_SYSLOG_PREVIOUS="no"
    if [ "$DOCKER_STACK_DETECTED" = "yes" ]; then
        local _managed_service="no" _container_id=""
        if _docker_syslog_compose_is_managed; then
            _managed_service="yes"
            DOCKER_SYSLOG_COMPOSE_MANAGED="yes"
        fi
        _container_id=$(_docker_find_syslog_container)
        [ -n "$_container_id" ] && DOCKER_SYSLOG_CONTAINER_ID="$_container_id"
        if [ -n "${DOCKER_SYSLOG_SAVED:-}" ]; then
            # A valid BW_INSTALL_SYSLOG value is authoritative. Topology is
            # drift evidence only; it cannot turn a stored "no" into "yes".
            DOCKER_SYSLOG_PREVIOUS="$DOCKER_SYSLOG_SAVED"
            if [ "$DOCKER_SYSLOG_PREVIOUS" = "no" ] && { [ "$_managed_service" = "yes" ] || [ -n "$_container_id" ]; }; then
                DOCKER_SYSLOG_STALE="yes"
            elif [ "$DOCKER_SYSLOG_PREVIOUS" = "yes" ] && [ "$_managed_service" != "yes" ]; then
                DOCKER_SYSLOG_STALE="yes"
            fi
        elif [ "$_managed_service" = "yes" ] || [ -n "$_container_id" ]; then
            # Legacy stacks without metadata are adopted only from the exact
            # generated topology/ownership markers above.
            DOCKER_SYSLOG_PREVIOUS="yes"
        fi
        if [ "$DOCKER_SYSLOG_EXPLICIT" = "yes" ]; then
            : # --syslog/--no-syslog already set the desired value.
        else
            DOCKER_SYSLOG="$DOCKER_SYSLOG_PREVIOUS"
        fi
    elif [ "$DOCKER_SYSLOG_EXPLICIT" != "yes" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_section "📝 Local Web UI Log Collection" \
                "The Web UI Logs page can read component and BunkerWeb logs from a persistent local volume."
            if tui_yesno "Local Log Collection" \
                "Enable local log collection for the Web UI? (adds bw-syslog and keeps Docker stderr logs too)" "yes"; then
                DOCKER_SYSLOG="yes"
            else
                DOCKER_SYSLOG="no"
            fi
        else
            DOCKER_SYSLOG="no"
        fi
    fi

    if [ "$DOCKER_STACK_DETECTED" = "yes" ] && { [ "$DOCKER_SYSLOG_PREVIOUS" != "$DOCKER_SYSLOG" ] || [ "$DOCKER_SYSLOG_STALE" = "yes" ]; }; then
        DOCKER_SYSLOG_CHANGED="yes"
    fi
    if [ "$DOCKER_SYSLOG" = "yes" ] || [ "$DOCKER_SYSLOG_PREVIOUS" = "yes" ]; then
        if [ -L "$DOCKER_SYSLOG_FILE" ] && [ ! -e "$DOCKER_SYSLOG_FILE" ]; then
            print_error "Refusing to use broken symlinked syslog-ng.conf."
            exit 1
        fi
        if [ -e "$DOCKER_SYSLOG_FILE" ] && [ ! -f "$DOCKER_SYSLOG_FILE" ] && [ ! -L "$DOCKER_SYSLOG_FILE" ]; then
            print_error "Refusing to use non-regular syslog-ng.conf (directory, device, or FIFO)."
            exit 1
        fi
    fi
    if [ "$DOCKER_SYSLOG" = "yes" ]; then
        _docker_prepare_syslog_config || exit 1
    elif { [ "$DOCKER_SYSLOG_PREVIOUS" = "yes" ] || [ "$DOCKER_SYSLOG_STALE" = "yes" ]; } \
        && { [ -f "$DOCKER_SYSLOG_FILE" ] || [ -L "$DOCKER_SYSLOG_FILE" ]; }; then
        DOCKER_SYSLOG_CONFIG_PRESERVE="yes"
    fi
}

# Disabling syslog must not sweep up unrelated containers. The generated
# collector carries an installer label and is removed only after the new stack
# is ready; the named bw-logs volume is intentionally left untouched.
_docker_remove_managed_syslog() {
    { [ "$DOCKER_SYSLOG_PREVIOUS" = "yes" ] || [ "$DOCKER_SYSLOG_STALE" = "yes" ]; } \
        && [ "$DOCKER_SYSLOG" = "no" ] || return 0
    local _id="${DOCKER_SYSLOG_CONTAINER_ID:-}"
    [ -n "$_id" ] || _id=$(_docker_find_syslog_container)
    [ -n "$_id" ] || return 0
    if ! _docker_syslog_container_is_managed "$_id"; then
        print_warning "The previous bw-syslog container is not installer-owned; leaving it untouched."
        return 0
    fi
    if docker rm -f "$_id" >/dev/null; then
        print_status "Removed the installer-owned bw-syslog container; kept the bw-logs volume."
    else
        print_warning "Could not remove the installer-owned bw-syslog container; leaving it for manual cleanup."
        return 1
    fi
}

# Decide whether this run is an upgrade, a no-op, or a refusal. Called once the
# target tag is resolved. Sets UPGRADE_SCENARIO=yes for the upgrade case.
_docker_resolve_upgrade_scenario() {
    [ "$DOCKER_STACK_DETECTED" = "yes" ] || return 0

    _docker_installed_version
    # Compare against the resolved TAG, not BUNKERWEB_VERSION: --image-tag can
    # be given on its own, in which case BUNKERWEB_VERSION still holds the
    # script's default and would name the wrong target. Both sides go through
    # derive_docker_image_tag so a Debian-style 1.6.15~rc1 and the Docker Hub
    # 1.6.15-rc1 compare equal.
    local _from="$DOCKER_INSTALLED_VERSION" _to="$DOCKER_IMAGE_TAG"
    local _from_tag
    _from_tag=$(derive_docker_image_tag "$_from")

    local _change="${DOCKER_SETTINGS_CHANGE:-}" _keep_tag=no
    if [ "$DOCKER_SYSLOG_CHANGED" = yes ]; then _change="local log collection"; fi
    # Repeat an explicit request even when .env already changed: a timed-out disable still has its container.
    if [ -n "${DOCKER_CROWDSEC_FLAG:-}" ]; then _change="CrowdSec"; fi
    if [ "$DOCKER_IMAGE_TAG_EXPLICIT" != yes ] && [ "$BUNKERWEB_VERSION_EXPLICIT" != yes ]; then
        _keep_tag=yes
    elif [ -n "${DOCKER_CROWDSEC_FLAG:-}${DOCKER_SETTINGS_CHANGE:-}" ] && [ "$_to" = "$DOCKER_INSTALLED_TAG" ] && _docker_tag_is_floating "$_to"; then
        _keep_tag=yes
    fi
    if [ -n "$_change" ] && [ "$_keep_tag" = yes ]; then
        # A service toggle follows the existing recorded tag, including a
        # floating alias, and never pulls a newer BunkerWeb image implicitly.
        if [ -n "$DOCKER_INSTALLED_TAG" ]; then
            DOCKER_IMAGE_TAG="$DOCKER_INSTALLED_TAG"
        else
            DOCKER_IMAGE_TAG="$_from_tag"
        fi
        DOCKER_PULL="no"
        DOCKER_RECONFIGURATION="yes"
        print_status "Applying the requested $_change change without changing the BunkerWeb image tag."
        return 0
    fi

    # A downgrade is terminal, not merely risky: the scheduler entrypoint looks
    # the Alembic revision up from the version stored in the DB and exits 1 when
    # no matching migration exists, which restart:unless-stopped turns into a
    # crash loop. There is no downgrade migration to undo it, so the script
    # refuses outright — rollback goes through the documented restore path.
    if _docker_is_downgrade "$_from" "$_to"; then
        print_error "Refusing to downgrade: the stack runs ${_from}, and ${_to} is older."
        print_error "BunkerWeb has no downgrade migration — the scheduler would fail to start and restart in a loop."
        print_error "To roll back, restore a backup FIRST and redeploy the older tag afterwards:"
        print_error "  https://docs.bunkerweb.io/1.6/upgrading#rollback"
        exit 1
    fi

    # dev / testing store their version verbatim and skip Alembic entirely, so
    # leaving that channel does not migrate the schema. Say so plainly.
    case "$_from" in
        dev|testing)
            print_warning "The stack currently runs the '${_from}' channel, which does not run schema migrations."
            print_warning "Moving to ${_to} will NOT migrate the database schema; verify the result before relying on it."
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                tui_yesno "Pre-release Channel" \
                    "The running stack is on the '${_from}' channel.\n\nUpgrading from it does not run a schema migration.\n\nContinue anyway?" "no" \
                    || { print_status "Upgrade cancelled."; exit 0; }
            fi
            ;;
    esac

    if [ "$_from_tag" = "$_to" ] && ! _docker_tag_is_floating "$DOCKER_IMAGE_TAG"; then
        # Connection options that cannot replace the stored DATABASE_URI as they stand never end in "already running"
        # (an interactive run gets here before any prompt could complete them).
        if _docker_db_replacement_given; then _docker_require_external_connection; fi
        if _docker_db_replacement_requested; then DOCKER_DB_REPLACED="yes"; fi
        if [ -n "$_change" ]; then
            DOCKER_PULL="no"
            DOCKER_RECONFIGURATION="yes"
            print_status "BunkerWeb ${_from} is already running in $DOCKER_PROJECT_DIR; applying the requested $_change change."
            return 0
        fi
        if [ "$DOCKER_DB_REPLACED" = "yes" ]; then
            # Same version, another database connection: the same path as the TOTP key repair. The new URI is written
            # to .env (--db-* options build it later, in _docker_ask_external_database, with its own warning) and
            # `up -d --pull never` recreates the services whose environment changed; no image is pulled.
            if [ "$DOCKER_DATABASE_URI_EXPLICIT" = "yes" ]; then
                print_warning "The --database-uri replaces the stored DATABASE_URI of $DOCKER_ENV_FILE."
            fi
            DOCKER_PULL="no"
            DOCKER_RECONFIGURATION="yes"
            print_status "BunkerWeb ${_from} is already running in $DOCKER_PROJECT_DIR; applying the new database connection."
            return 0
        fi
        if _docker_totp_key_needs_repair; then
            # Same version, but the key of the .env is one the web UI drops. Write the new key and
            # recreate through the reconfiguration path: `up -d --pull never` recreates the
            # services whose environment changed (bw-ui) and no image is pulled.
            _docker_ensure_totp_key
            DOCKER_PULL="no"
            DOCKER_RECONFIGURATION="yes"
            print_status "BunkerWeb ${_from} is already running in $DOCKER_PROJECT_DIR; applying the new TOTP_ENCRYPTION_KEYS."
            return 0
        fi
        print_status "BunkerWeb ${_from} is already running in $DOCKER_PROJECT_DIR."
        _docker_compose ps
        exit 0
    fi

    if _docker_tag_is_floating "$DOCKER_IMAGE_TAG"; then
        # The tag string cannot tell us whether the published image moved, so
        # never claim "up to date" — offer to pull and let the digest decide.
        print_status "Image tag '${DOCKER_IMAGE_TAG}' is a floating alias; re-pulling to pick up any newer build."
    fi

    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        if ! tui_yesno "Upgrade BunkerWeb" \
            "Upgrade the stack in ${DOCKER_PROJECT_DIR}?\n\nFrom: ${_from}\nTo:   ${_to}\n\nProceed?" "yes"; then
            print_status "Upgrade cancelled."
            exit 0
        fi
    fi
    UPGRADE_SCENARIO="yes"
    print_status "Upgrade mode: ${_from} -> ${_to}"
    return 0
}

# Collect every Docker-mode setting: install type, image tag, autoconf variant,
# per-type credentials / remote IPs / shared secrets. Called by
# docker_install_flow() for both interactive and non-interactive (--yes) runs.
ask_docker_preferences() {
    # Idempotent — main() already ran this so the upgrade check could see the
    # stack before the interactive install-type menu.
    _docker_resolve_project_dir

    # Re-run idempotency — adopt secrets, ports and the project name from an
    # existing .env before prompting.
    _docker_load_existing_env
    _docker_default_ports

    # Install type — picked by the shared install-type menu in
    # ask_user_preferences (interactive) or a --full/--manager/... flag;
    # defaults to full for a non-interactive run with no type flag.
    [ -z "$INSTALL_TYPE" ] && INSTALL_TYPE="full"
    case "$INSTALL_TYPE" in
        full|manager|worker|scheduler|ui|api) : ;;
        *) print_error "Unsupported install type for Docker mode: '$INSTALL_TYPE'."; exit 1 ;;
    esac

    # Refuse a database option that cannot be honoured now: the same-version exit below would drop it.
    _docker_check_db_options
    _docker_resolve_options

    _docker_ask_image_tag
    _docker_resolve_crowdsec
    _docker_resolve_syslog

    # Now the target tag is known, decide upgrade vs no-op vs refusal. Exits on
    # a same-version run, a downgrade, or a declined confirmation.
    _docker_resolve_upgrade_scenario

    # Autoconf integration — only meaningful for the full stack.
    if [ "$INSTALL_TYPE" = "full" ]; then
        if [ -z "$DOCKER_AUTOCONF" ]; then
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                tui_section "🐳 Docker Autoconf Integration" \
                    "Autoconf configures BunkerWeb automatically from labels on your other containers."
                if tui_yesno "Autoconf Integration" \
                    "Enable the autoconf integration? (adds bw-autoconf + a Docker socket proxy)" "no"; then
                    DOCKER_AUTOCONF="yes"
                else
                    DOCKER_AUTOCONF="no"
                fi
            else
                DOCKER_AUTOCONF="no"
            fi
        fi
    else
        DOCKER_AUTOCONF="no"
    fi

    # Per-type input collection.
    case "$INSTALL_TYPE" in
        full)
            _docker_ask_admin
            if [ "$SERVICE_API" = yes ]; then _docker_ask_api_creds; fi
            _docker_ask_database
            ;;
        manager)
            _docker_ask_instances
            _docker_ask_admin
            _docker_ask_database
            _docker_ask_shared_token
            ;;
        worker)
            _docker_ask_manager_ip
            _docker_ask_shared_token
            ;;
        scheduler)
            _docker_ask_instances
            _docker_ask_database_uri
            _docker_ask_shared_token
            ;;
        ui)
            _docker_ask_admin
            _docker_ask_database_uri
            ;;
        api)
            _docker_ask_api_creds
            _docker_ask_database_uri
            ;;
    esac

    _docker_check_instance_scheme
    # A URI typed at a prompt was not seen by the check above.
    _docker_refuse_sqlite

    # Validate flag-provided values that may have skipped the interactive guards.
    if ! validate_docker_image_tag "$DOCKER_IMAGE_TAG"; then
        print_error "Invalid image tag '$DOCKER_IMAGE_TAG' (letters/digits/'.'/'_'/'-', first char alphanumeric or '_')."
        exit 1
    fi
    if [ -n "$UI_ADMIN_USERNAME_INPUT" ] && ! validate_ui_admin_username "$UI_ADMIN_USERNAME_INPUT"; then
        print_error "Invalid admin username '$UI_ADMIN_USERNAME_INPUT'."
        exit 1
    fi
    # Compose trims an unquoted value anyway: do it here for the two host lists, where edge blanks are harmless,
    # so that only the secrets and URIs are refused for them.
    BUNKERWEB_INSTANCES_INPUT=$(printf '%s' "$BUNKERWEB_INSTANCES_INPUT" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')
    MANAGER_IP_INPUT=$(printf '%s' "$MANAGER_IP_INPUT" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')
    # Every operator-supplied string that lands in the .env file must be safe.
    local _v
    for _v in "$UI_ADMIN_PASSWORD_INPUT" "$DOCKER_DB_PASSWORD_GENERATED" \
              "$DOCKER_API_TOKEN_GENERATED" "$DOCKER_DATABASE_URI" \
              "$API_USERNAME_INPUT" "$API_PASSWORD_INPUT" \
              "$BUNKERWEB_INSTANCES_INPUT" "$MANAGER_IP_INPUT"; do
        if [ -n "$_v" ] && ! validate_docker_env_value "$_v"; then
            print_error "A supplied value contains a '\$', a quote, a backslash, a carriage return or ' #' (a space then #), or starts or ends with a space, which the Docker .env file cannot carry safely."
            exit 1
        fi
    done

    # Infrastructure secrets — generated only for the types that need them, and
    # only when still empty (a value reused from an existing .env via
    # _docker_load_existing_env is kept, so a re-run does not rotate it).
    case "$INSTALL_TYPE" in
        full|manager|ui)
            _docker_ensure_totp_key
            [ -z "$DOCKER_FLASK_SECRET_GENERATED" ] && { DOCKER_FLASK_SECRET_GENERATED=$(generate_secret 48) || secret_generation_failed; }
            ;;
    esac
    # API_TOKEN: full generates its own (single host); manager/worker/scheduler
    # already have the operator-provided shared token; ui/api do not use one.
    if [ "$INSTALL_TYPE" = "full" ] && [ -z "$DOCKER_API_TOKEN_GENERATED" ]; then
        DOCKER_API_TOKEN_GENERATED=$(generate_secret 48) || secret_generation_failed
    fi
    if [ "$CROWDSEC_INSTALL" = yes ] && [ -z "$CROWDSEC_API_KEY" ]; then
        CROWDSEC_API_KEY=$(generate_secret 48) || secret_generation_failed
    fi
    if [ "$DOCKER_NEED_INSTALL" != yes ]; then _docker_create_project_dir; fi
}

_docker_create_project_dir() {
    [ -d "$DOCKER_PROJECT_DIR" ] || mkdir -p -- "$DOCKER_PROJECT_DIR" || {
        print_error "Cannot create compose directory: $DOCKER_PROJECT_DIR"
        exit 1
    }
}

# Step 0 of the install — choose the deployment platform (Linux host packages
# vs Docker compose stack) BEFORE any host-capability gate, so a distro that is
# unsupported for host packages can still be used for a Docker deployment.
ask_deployment_platform() {
    [ "$DOCKER_MODE" = "yes" ] && return 0          # --docker already chose it
    # A host-package install is unambiguously Linux (Docker mode never writes host
    # packages). On a reinstall/upgrade, don't re-ask Linux-vs-Docker — keep the
    # Linux deployment already present; check_existing_installation() then drives
    # the upgrade / already-installed path.
    if [ -f "$_BW_VERSION_FILE" ]; then
        [ "$INTERACTIVE_MODE" = "yes" ] && \
            print_status "Existing Linux installation detected — keeping the Linux deployment."
        return 0
    fi
    [ "$INTERACTIVE_MODE" != "yes" ] && return 0    # non-interactive: --docker, else Linux
    local _platform=""
    echo
    print_step "Deployment Platform"
    echo
    tui_section "🚀 Deployment Platform" "Choose how BunkerWeb will run on this host."
    _platform=$(tui_menu "Deployment Platform" \
        "How do you want to deploy BunkerWeb?" \
        "linux" \
        "linux"  "Linux — install BunkerWeb as host packages (systemd services)" \
        "docker" "Docker — generate a docker-compose stack and run containers") \
        || { print_error "Installation cancelled."; exit 1; }
    if [ "$_platform" = "docker" ]; then DOCKER_MODE="yes"; fi
}

# Prompt for the install type unless already set via a CLI flag. Shared by the
# Docker and Linux questionnaire paths (kept identical — a drift here would offer
# different topologies per platform).
_ask_install_type() {
    [ -n "$INSTALL_TYPE" ] && return 0
    tui_section "📦 Installation Type" "Choose the type of installation based on your needs."
    INSTALL_TYPE=$(tui_menu "Installation Type" \
        "Choose the type of installation based on your needs:" \
        "full" \
        "full"      "Full Stack (default) — BunkerWeb + Scheduler + UI" \
        "manager"   "Manager — Scheduler and UI to manage remote workers" \
        "worker"    "Worker — only the BunkerWeb instance, managed remotely" \
        "scheduler" "Scheduler only" \
        "ui"        "Web UI only" \
        "api"       "API service only") || { print_error "Installation cancelled."; exit 1; }
}
