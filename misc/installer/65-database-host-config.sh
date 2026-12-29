# Write DATABASE_URI once to variables.env — scheduler/UI/API all source it before their own env files.
apply_db_config() {
    local dsn="$1"
    local target

    if [ -z "$dsn" ]; then
        return
    fi

    target=/etc/bunkerweb/variables.env
    write_default_variables_env_template "$target"
    set_config_kv "$target" "DATABASE_URI" "$dsn"
}

# Write UI_HOST + MULTISITE to variables.env — required by default-server-http/ui.conf
# (`{%- if UI_HOST != "" %}` gate); without UI_HOST the wizard/login pages are unreachable.
# MULTISITE=yes must accompany it: postinstall.sh:189 only writes wizard defaults
# when variables.env is missing/IS_LOADING=yes, and we pre-create the file.
# Scheme: http (gunicorn default); https when UI_SELFSIGNED_INPUT=yes.
apply_ui_host_config() {
    local target=/etc/bunkerweb/variables.env
    write_default_variables_env_template "$target"
    set_config_kv "$target" "MULTISITE" "yes"

    if [ "${UI_REVERSE_PROXY_INPUT:-yes}" = "no" ]; then
        # Direct exposure: the UI listens on its own port and is NOT reverse-proxied by
        # BunkerWeb. Leave UI_HOST empty so default-server-http/ui.conf does not proxy it.
        local ui_env=/etc/bunkerweb/ui.env
        write_default_ui_env_template "$ui_env"
        # Direct listener bind: explicit --ui-listen-ip, else the detected primary IPv4,
        # else 0.0.0.0 as a last resort. (Behind mode leaves it on loopback for proxying.)
        local _ui_bind="$UI_LISTEN_ADDR_INPUT"
        if [ -z "$_ui_bind" ]; then _ui_bind=$(get_primary_ipv4); fi
        if [ -z "$_ui_bind" ]; then _ui_bind="0.0.0.0"; fi
        set_config_kv "$ui_env" "LISTEN_ADDR" "$_ui_bind"
        UI_LISTEN_ADDR_INPUT="$_ui_bind"
        if [ -n "$UI_LISTEN_PORT_INPUT" ]; then set_config_kv "$ui_env" "LISTEN_PORT" "$UI_LISTEN_PORT_INPUT"; fi
        # Exposed outside the WAF → default to HTTPS on the listener unless opted out.
        if [ -z "$UI_SELFSIGNED_INPUT" ]; then UI_SELFSIGNED_INPUT="yes"; fi
        if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
            setup_ui_selfsigned_tls
        fi
        print_warning "Web UI is exposed directly on port 7000 (not behind BunkerWeb)."
        print_warning "Restrict that port with a firewall to trusted networks."
    else
        # Behind BunkerWeb (default): reverse-proxied via the WAF listener.
        local scheme="http"
        if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then scheme="https"; fi
        set_config_kv "$target" "UI_HOST" "${scheme}://127.0.0.1:7000"
    fi
}

# SQLAlchemy DSN for the external engine. Output matches DB_STRING_RX at src/common/db/Database.py:111.
build_external_db_dsn() {
    local engine="${DB_EXTERNAL_ENGINE:-mariadb}"
    local host="${DB_HOST_INPUT:-127.0.0.1}"
    local port="${DB_PORT_INPUT:-$(default_db_port "$engine")}"

    # Validate required fields up front so the operator sees the real reason
    # before we attempt to URL-encode anything.
    if [ -z "$DB_USER_INPUT" ]; then
        print_error "External DB user is empty (set --db-user or DB_USER_INPUT)."
        return 1
    fi
    if [ -z "$DB_PASSWORD_INPUT" ]; then
        print_error "External DB password is empty (set --db-password or DB_PASSWORD_INPUT)."
        return 1
    fi
    if [ -z "$DB_NAME_INPUT" ]; then
        print_error "External DB name is empty (set --db-name or DB_NAME_INPUT)."
        return 1
    fi
    if [ -z "$host" ]; then
        print_error "External DB host is empty (set --db-host or DB_HOST_INPUT)."
        return 1
    fi
    if [ -z "$port" ]; then
        print_error "External DB port is empty and no default known for engine '${engine}'."
        return 1
    fi

    local user_enc pass_enc db_enc
    # Propagate urlencode_dsn_part failures — half-built DSN with empty user/pass is worse than aborting.
    user_enc=$(urlencode_dsn_part "${DB_USER_INPUT}") || return 1
    pass_enc=$(urlencode_dsn_part "${DB_PASSWORD_INPUT}") || return 1
    db_enc=$(urlencode_dsn_part "${DB_NAME_INPUT}") || return 1

    local scheme query=""
    case "$engine" in
        mariadb)    scheme="mariadb+pymysql" ;;
        mysql)      scheme="mysql+pymysql" ;;
        postgresql) scheme="postgresql+psycopg" ;;
        *)
            print_error "build_external_db_dsn: unsupported engine '${engine}' (expected mariadb / mysql / postgresql)."
            return 1
            ;;
    esac

    if [ "$DB_SSL_INPUT" = "yes" ]; then
        case "$engine" in
            mariadb|mysql)
                if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                    query="?ssl=true&ssl_verify_cert=false"
                else
                    query="?ssl=true&ssl_verify_cert=true"
                fi
                ;;
            postgresql)
                if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                    query="?sslmode=require"
                else
                    query="?sslmode=verify-full"
                fi
                ;;
        esac
    fi

    printf '%s://%s:%s@%s:%s/%s%s' \
        "$scheme" "$user_enc" "$pass_enc" "$host" "$port" "$db_enc" "$query"
}

# Connectivity probe via native CLI. 0 = success or client missing, 1 = probe failed.
# Secret handling: password via 0600 option file (--defaults-extra-file / PGPASSFILE);
# never in argv or env. Files shredded after use.
check_external_db() {
    local engine="${DB_EXTERNAL_ENGINE:-mariadb}"
    local host="${DB_HOST_INPUT:-127.0.0.1}"
    local port="${DB_PORT_INPUT:-$(default_db_port "$engine")}"
    local _bin _rc=0 _tmp

    case "$engine" in
        mariadb|mysql)
            if command -v mariadb >/dev/null 2>&1; then
                _bin=mariadb
            elif command -v mysql >/dev/null 2>&1; then
                _bin=mysql
            else
                print_warning "${engine} client not installed locally — skipping connectivity probe."
                return 0
            fi
            # Register-on-create (0600) so SIGINT cleanup via EXIT trap still wipes it.
            _tmp=$(_bw_mk_secret_tmpfile /tmp/bw-db-probe.XXXXXX) || return 1
            # Unquoted value in [client] — pymysql/mysql parse fine; validate_db_password rejected ' " \ `.
            {
                printf '[client]\n'
                printf 'user=%s\n' "$DB_USER_INPUT"
                printf 'password=%s\n' "$DB_PASSWORD_INPUT"
            } > "$_tmp"
            "$_bin" --defaults-extra-file="$_tmp" \
                -h "$host" -P "$port" \
                --connect-timeout=5 \
                -e "SELECT 1" "$DB_NAME_INPUT" >/dev/null 2>&1 || _rc=1
            _bw_shred "$_tmp"
            ;;
        postgresql)
            if ! command -v psql >/dev/null 2>&1; then
                print_warning "psql client not installed locally — skipping connectivity probe."
                return 0
            fi
            local _enc_user _enc_db _probe_uri
            _enc_user=$(urlencode_dsn_part "$DB_USER_INPUT") || return 1
            _enc_db=$(urlencode_dsn_part "$DB_NAME_INPUT") || return 1
            _probe_uri="postgresql://${_enc_user}@${host}:${port}/${_enc_db}"
            if [ "$DB_SSL_INPUT" = "yes" ]; then
                if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                    _probe_uri+="?sslmode=require"
                else
                    _probe_uri+="?sslmode=verify-full"
                fi
            fi
            # PGPASSFILE = host:port:database:user:password.
            # libpq strips brackets from IPv6 URIs BEFORE PGPASSFILE match — write unbracketed
            # else psql falls through to an interactive prompt and hangs under --yes.
            _tmp=$(_bw_mk_secret_tmpfile /tmp/bw-pgpass.XXXXXX) || return 1
            local _pgpass_host="$host"
            if [[ "$_pgpass_host" == \[*\] ]]; then
                _pgpass_host="${_pgpass_host#[}"
                _pgpass_host="${_pgpass_host%]}"
            fi
            printf '%s:%s:%s:%s:%s\n' "$_pgpass_host" "$port" "$DB_NAME_INPUT" "$DB_USER_INPUT" "$DB_PASSWORD_INPUT" > "$_tmp"
            PGPASSFILE="$_tmp" PGCONNECT_TIMEOUT=5 \
                psql "$_probe_uri" -tAc "SELECT 1" >/dev/null 2>&1 || _rc=1
            _bw_shred "$_tmp"
            ;;
        *)
            return 0
            ;;
    esac

    return "$_rc"
}

# A real login over TCP with the credentials the bootstrap just created, the way the scheduler will connect.
# check_external_db reads DB_EXTERNAL_ENGINE, DB_HOST_INPUT, DB_PORT_INPUT and DB_SSL_INPUT: scoped to this call.
# Retries for a few seconds, a server that was just restarted or reloaded answers late. 0 also when the client is missing.
_local_db_login_ok() {
    local DB_EXTERNAL_ENGINE="$1" DB_HOST_INPUT="127.0.0.1" DB_PORT_INPUT="$2" DB_SSL_INPUT="no" _try
    for _try in 1 2 3 4 5; do
        check_external_db && return 0
        sleep 1
    done
    return 1
}

# Local MariaDB + BunkerWeb-ready database/user.
install_mariadb() {
    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}MariaDB Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing MariaDB"

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            run_cmd apt update
            run_cmd apt install -y mariadb-server
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            run_cmd dnf install -y mariadb-server
            ;;
        *)
            print_warning "MariaDB auto-install not supported on $DISTRO_ID. Skipping."
            return 1
            ;;
    esac

    # BunkerWeb tuning: max_allowed_packet=64M, bind loopback.
    local conf_dir conf_file
    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            conf_dir=/etc/mysql/mariadb.conf.d
            ;;
        *)
            conf_dir=/etc/my.cnf.d
            ;;
    esac
    if [ ! -d "$conf_dir" ]; then
        mkdir -p "$conf_dir"
    fi
    conf_file="$conf_dir/99-bunkerweb.cnf"
    cat > "$conf_file" <<'EOF'
[mysqld]
bind-address = 127.0.0.1
max_allowed_packet = 64M
EOF
    chmod 644 "$conf_file"

    run_cmd systemctl enable --now mariadb

    # Wait briefly for the socket to come up.
    local _wait
    for _wait in 1 2 3 4 5; do
        if mariadb -u root -e 'SELECT 1' >/dev/null 2>&1 \
           || mysql -u root -e 'SELECT 1' >/dev/null 2>&1; then
            break
        fi
        sleep 1
    done

    if [ -z "$DB_PASSWORD_INPUT" ]; then
        DB_PASSWORD_INPUT=$(generate_secret 32) || secret_generation_failed
        DB_PASSWORD_GENERATED="$DB_PASSWORD_INPUT"
    fi

    local mariadb_bin
    if command -v mariadb >/dev/null 2>&1; then
        mariadb_bin=mariadb
    else
        mariadb_bin=mysql
    fi

    print_status "Bootstrapping MariaDB database and user"
    "$mariadb_bin" -u root <<SQL || { print_error "The MariaDB bootstrap (database, user, grants) failed."; return 1; }
CREATE DATABASE IF NOT EXISTS \`${DB_NAME_INPUT}\` CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS '${DB_USER_INPUT}'@'127.0.0.1' IDENTIFIED BY '${DB_PASSWORD_INPUT}';
ALTER USER '${DB_USER_INPUT}'@'127.0.0.1' IDENTIFIED BY '${DB_PASSWORD_INPUT}';
GRANT ALL PRIVILEGES ON \`${DB_NAME_INPUT}\`.* TO '${DB_USER_INPUT}'@'127.0.0.1';
FLUSH PRIVILEGES;
SQL

    # URL-encode every credential / identifier component so passwords containing
    # @, /, :, % … don't break the SQLAlchemy DSN parser. validate_db_password
    # already blocks ' " \ ` but the DSN reserved set is broader.
    local _du _dp _dn
    _du=$(urlencode_dsn_part "$DB_USER_INPUT") || return 1
    _dp=$(urlencode_dsn_part "$DB_PASSWORD_INPUT") || return 1
    _dn=$(urlencode_dsn_part "$DB_NAME_INPUT") || return 1
    DB_DSN_GENERATED="mariadb+pymysql://${_du}:${_dp}@127.0.0.1:3306/${_dn}"

    # Pick up our snippet.
    run_cmd systemctl restart mariadb

    # The SQL above exiting 0 is not the proof: log in with the new credentials, as the scheduler will.
    if ! _local_db_login_ok mariadb 3306; then
        print_error "MariaDB is installed, but the user ${DB_USER_INPUT} cannot log in to ${DB_NAME_INPUT} on 127.0.0.1:3306."
        return 1
    fi

    echo
    echo -e "${GREEN}MariaDB installed and bootstrapped${NC}"
    echo -e "${BLUE}========================================${NC}"
    return 0
}

# Replace $2 with the content of $1 without ever exposing a truncated $2: the copy is written to a temp file in the same
# directory (same filesystem, so the rename is atomic), given $2's owner, group, mode and, when SELinux is on, its exact
# context, then renamed over it. Any failure, a context that cannot be copied included, leaves $2 untouched and removes the temp file.
_atomic_replace_file() {
    local src="$1" dest="$2" _new _selinux=0
    if command -v selinuxenabled >/dev/null 2>&1; then
        selinuxenabled && _selinux=1
    elif command -v getenforce >/dev/null 2>&1 && [ "$(getenforce 2>/dev/null)" != "Disabled" ]; then
        _selinux=1
    fi
    _new=$(mktemp "${dest}.bw-new.XXXXXX") || return 1
    if cat "$src" > "$_new" \
        && chown --reference="$dest" "$_new" \
        && chmod --reference="$dest" "$_new"; then
        if [ "$_selinux" = 1 ]; then
            # No restorecon afterwards: it would swap a custom label for the policy default.
            local _ctx_dest="" _ctx_new=""
            if chcon --reference="$dest" "$_new" 2>/dev/null; then
                _ctx_dest=$(stat -c %C "$dest" 2>/dev/null) || _ctx_dest=""
                _ctx_new=$(stat -c %C "$_new" 2>/dev/null) || _ctx_new=""
            fi
            # Both reads must succeed and give a user:role:type[:level] label, else two failed reads would compare equal.
            case "$_ctx_dest" in ?*:?*:?*) ;; *) _ctx_dest="" ;; esac
            if [ -z "$_ctx_dest" ] || [ "$_ctx_dest" != "$_ctx_new" ]; then
                rm -f "$_new"
                print_error "SELinux is enabled and the context of $dest could not be read and copied to its replacement."
                return 1
            fi
        fi
        if mv -f "$_new" "$dest"; then
            return 0
        fi
    fi
    rm -f "$_new"
    return 1
}

# Local PostgreSQL + BunkerWeb-ready database/user.
install_postgresql() {
    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}PostgreSQL Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing PostgreSQL"

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            run_cmd apt update
            run_cmd apt install -y postgresql
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            run_cmd dnf install -y postgresql-server postgresql-contrib
            if [ ! -d /var/lib/pgsql/data/base ]; then
                run_cmd postgresql-setup --initdb
            fi
            ;;
        *)
            print_warning "PostgreSQL auto-install not supported on $DISTRO_ID. Skipping."
            return 1
            ;;
    esac

    run_cmd systemctl enable --now postgresql

    # Wait for the socket.
    local _wait
    for _wait in 1 2 3 4 5; do
        if sudo -u postgres psql -tAc 'SELECT 1' >/dev/null 2>&1; then
            break
        fi
        sleep 1
    done

    if [ -z "$DB_PASSWORD_INPUT" ]; then
        DB_PASSWORD_INPUT=$(generate_secret 32) || secret_generation_failed
        DB_PASSWORD_GENERATED="$DB_PASSWORD_INPUT"
    fi

    print_status "Bootstrapping PostgreSQL database and role"

    # Idempotent role. Password-bearing statements via stdin (not `psql -c`) — plaintext stays out of argv.
    # USER/NAME validated to [A-Za-z_][A-Za-z0-9_]*; pw rejects ' " \ ` → safe to single-quote.
    local user_exists db_exists
    user_exists=$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='${DB_USER_INPUT}'" 2>/dev/null || true)
    if [ "$user_exists" != "1" ]; then
        sudo -u postgres psql <<SQL || { print_error "Creating the PostgreSQL role ${DB_USER_INPUT} failed."; return 1; }
CREATE ROLE "${DB_USER_INPUT}" LOGIN PASSWORD '${DB_PASSWORD_INPUT}';
SQL
    else
        sudo -u postgres psql <<SQL || { print_error "Updating the PostgreSQL role ${DB_USER_INPUT} failed."; return 1; }
ALTER ROLE "${DB_USER_INPUT}" WITH LOGIN PASSWORD '${DB_PASSWORD_INPUT}';
SQL
    fi

    db_exists=$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME_INPUT}'" 2>/dev/null || true)
    if [ "$db_exists" != "1" ]; then
        sudo -u postgres psql -c "CREATE DATABASE \"${DB_NAME_INPUT}\" OWNER \"${DB_USER_INPUT}\";" \
            || { print_error "Creating the PostgreSQL database ${DB_NAME_INPUT} failed."; return 1; }
    fi

    # PostgreSQL applies the FIRST pg_hba.conf line that matches. The RHEL family ships
    # `host all all 127.0.0.1/32 ident`, so a rule appended at the end never applies and the scheduler, the UI and the
    # API cannot log in. When the real login fails, put our rule before the first host line instead.
    if ! _local_db_login_ok postgresql 5432; then
        local pg_hba _method _hba_tmp
        pg_hba=$(sudo -u postgres psql -tAc 'SHOW hba_file' 2>/dev/null || true)
        if [ -z "$pg_hba" ] || [ ! -f "$pg_hba" ]; then
            print_error "PostgreSQL refuses ${DB_USER_INPUT} on 127.0.0.1 and its pg_hba.conf could not be located."
            return 1
        fi
        # The role password was hashed with the current password_encryption: the rule must use the matching method.
        _method=md5
        [ "$(sudo -u postgres psql -tAc 'SHOW password_encryption' 2>/dev/null || true)" = "scram-sha-256" ] && _method=scram-sha-256
        _hba_tmp=$(mktemp) || return 1
        awk -v rule="$(printf 'host    %s    %s    127.0.0.1/32    %s' "$DB_NAME_INPUT" "$DB_USER_INPUT" "$_method")" '
            !done && /^host/ { print rule; done = 1 }
            { print }
            END { if (!done) print rule }
        ' "$pg_hba" > "$_hba_tmp" || { rm -f "$_hba_tmp"; return 1; }
        if ! _atomic_replace_file "$_hba_tmp" "$pg_hba"; then
            rm -f "$_hba_tmp"
            print_error "Could not update ${pg_hba}; the file is unchanged."
            return 1
        fi
        rm -f "$_hba_tmp"
        run_cmd systemctl reload postgresql
        if ! _local_db_login_ok postgresql 5432; then
            print_error "PostgreSQL is installed, but the user ${DB_USER_INPUT} still cannot log in to ${DB_NAME_INPUT} on 127.0.0.1:5432 (see ${pg_hba})."
            return 1
        fi
    fi

    local _du _dp _dn
    _du=$(urlencode_dsn_part "$DB_USER_INPUT") || return 1
    _dp=$(urlencode_dsn_part "$DB_PASSWORD_INPUT") || return 1
    _dn=$(urlencode_dsn_part "$DB_NAME_INPUT") || return 1
    DB_DSN_GENERATED="postgresql+psycopg://${_du}:${_dp}@127.0.0.1:5432/${_dn}"

    echo
    echo -e "${GREEN}PostgreSQL installed and bootstrapped${NC}"
    echo -e "${BLUE}========================================${NC}"
    return 0
}

# Dispatch to MariaDB/Postgres/external installer and write DSN.
install_database() {
    case "$DB_INSTALL" in
        "mariadb"|"postgresql")
            # install_mariadb / install_postgresql — dispatched by the value itself.
            if "install_${DB_INSTALL}"; then
                apply_db_config "$DB_DSN_GENERATED"
            else
                print_warning "Falling back to SQLite — set DATABASE_URI manually if you need a different DB."
                DB_INSTALL="none"
            fi
            ;;
        "external")
            echo
            echo -e "${BLUE}========================================${NC}"
            echo -e "${BLUE}External Database${NC}"
            echo -e "${BLUE}========================================${NC}"
            echo

            DB_DSN_GENERATED=$(build_external_db_dsn) || {
                print_error "Could not build external database DSN — aborting."
                exit 1
            }

            if [ "$DB_SKIP_PROBE" = "yes" ]; then
                print_status "Skipping external DB connectivity probe (--db-skip-probe)."
            else
                print_step "Probing connectivity to ${DB_EXTERNAL_ENGINE} at ${DB_HOST_INPUT}:${DB_PORT_INPUT}"
                if check_external_db; then
                    print_status "External database reachable."
                else
                    print_warning "Could not reach the database with the provided credentials."
                    if [ "$INTERACTIVE_MODE" = "yes" ]; then
                        _tui_explain "Connectivity probe failed. The credentials may still be correct:
  • the engine client (mariadb / psql) might be missing on this host
  • a firewall may block the probe but not the scheduler
  • the DB may not yet be reachable from this network segment

The DSN will be written either way; the scheduler will surface the
real connection error on first boot if the credentials are wrong."
                        if ! tui_yesno "External Database — Continue?" \
                            "🌐 Write the DSN to /etc/bunkerweb/variables.env anyway?" "no"; then
                            print_error "Aborting at user request."
                            exit 1
                        fi
                    else
                        print_error "Non-interactive mode: external DB probe failed and --db-skip-probe was not set."
                        print_error "Either fix the credentials, install the engine client on this host,"
                        print_error "or re-run with --db-skip-probe to assert the DSN is correct."
                        exit 1
                    fi
                fi
            fi

            apply_db_config "$DB_DSN_GENERATED"
            echo -e "${GREEN}External database wired into /etc/bunkerweb/variables.env${NC}"
            echo -e "${BLUE}========================================${NC}"
            ;;
        *)
            : # nothing to do
            ;;
    esac
}
