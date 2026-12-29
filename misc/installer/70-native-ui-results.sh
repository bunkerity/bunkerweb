# UI admin via ui.env. gunicorn pre-fork reads ADMIN_USERNAME/PASSWORD on first start;
# OVERRIDE_ADMIN_CREDS=yes → idempotent across re-runs.
create_ui_admin_user() {
    local ui_env=/etc/bunkerweb/ui.env

    if [ -z "$UI_ADMIN_USERNAME_INPUT" ]; then
        UI_ADMIN_USERNAME_INPUT="admin"
    fi

    if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
        UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        UI_ADMIN_PASSWORD_GENERATED="$UI_ADMIN_PASSWORD_INPUT"
    fi

    if ! validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT"; then
        print_warning "Provided admin password does not meet the BunkerWeb rules; auto-generating one instead."
        UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        UI_ADMIN_PASSWORD_GENERATED="$UI_ADMIN_PASSWORD_INPUT"
    fi

    write_default_ui_env_template "$ui_env"
    set_config_kv "$ui_env" "OVERRIDE_ADMIN_CREDS" "yes"
    set_config_kv "$ui_env" "ADMIN_USERNAME" "$UI_ADMIN_USERNAME_INPUT"
    set_config_kv "$ui_env" "ADMIN_PASSWORD" "$UI_ADMIN_PASSWORD_INPUT"

    print_status "Web UI admin user provisioned (${UI_ADMIN_USERNAME_INPUT})"
}

# Self-signed cert + gunicorn-native TLS on the manager UI listener.
setup_ui_selfsigned_tls() {
    local tls_dir=/var/lib/bunkerweb/ui-tls
    local cert="$tls_dir/cert.pem"
    local key="$tls_dir/key.pem"
    local ui_env=/etc/bunkerweb/ui.env
    local fqdn short cn primary_ip san

    # CN DN-safe; DNS SANs match RFC 1035 (alnum/dot/dash).
    fqdn=$(hostname -f 2>/dev/null || true)
    short=$(hostname 2>/dev/null || true)
    fqdn=${fqdn//[^A-Za-z0-9.-]/}
    short=${short//[^A-Za-z0-9.-]/}
    cn="${fqdn:-${short:-bunkerweb-manager}}"

    primary_ip=$(get_primary_ipv4)

    # SAN covers all plausible operator-facing addrs.
    san="DNS:${cn},DNS:localhost,IP:127.0.0.1,IP:::1"
    if [ -n "$short" ] && [ "$short" != "$cn" ]; then
        san="${san},DNS:${short}"
    fi
    if [ -n "$primary_ip" ] && [ "$primary_ip" != "127.0.0.1" ]; then
        san="${san},IP:${primary_ip}"
    fi

    if ! command -v openssl >/dev/null 2>&1; then
        case "$DISTRO_ID" in
            "debian"|"ubuntu") run_cmd apt install -y openssl ;;
            "fedora"|"rhel"|"rocky"|"almalinux"|"centos") run_cmd dnf install -y openssl ;;
        esac
    fi

    mkdir -p "$tls_dir"
    chmod 750 "$tls_dir"
    chown root:nginx "$tls_dir" 2>/dev/null || true

    print_step "Generating self-signed TLS certificate (CN=${cn}, SAN=${san})"
    # RSA 3072 per NIST SP 800-57 (2048 sunsets 2030; 3072 = 128-bit security, OpenSSL ≥ 1.0.2).
    run_cmd openssl req -x509 -nodes -newkey rsa:3072 -days 365 \
        -subj "/CN=${cn}" \
        -addext "subjectAltName=${san}" \
        -addext "basicConstraints=critical,CA:FALSE" \
        -addext "keyUsage=critical,digitalSignature,keyEncipherment" \
        -addext "extendedKeyUsage=serverAuth" \
        -keyout "$key" \
        -out "$cert"

    chown root:nginx "$cert" "$key" 2>/dev/null || true
    chmod 640 "$cert" "$key" 2>/dev/null || true

    write_default_ui_env_template "$ui_env"
    set_config_kv "$ui_env" "UI_SSL_ENABLED" "yes"
    set_config_kv "$ui_env" "UI_SSL_CERTFILE" "$cert"
    set_config_kv "$ui_env" "UI_SSL_KEYFILE" "$key"

    print_status "Self-signed HTTPS enabled for the manager Web UI"
}

# Manager UI hardening + explicit start. Called after configure_manager_api_defaults.
start_manager_ui() {
    if [ "${SERVICE_UI:-yes}" = "no" ]; then
        return
    fi

    if [ "$UI_ADMIN_CREATE" = "yes" ]; then
        create_ui_admin_user
    fi

    if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        setup_ui_selfsigned_tls
    fi

    run_cmd systemctl enable --now bunkerweb-ui
    # Restart if hardening landed after a previous start.
    if [ "$UI_ADMIN_CREATE" = "yes" ] || [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        run_cmd systemctl restart bunkerweb-ui
    fi
}

get_current_bunkerweb_version() {
    local _version=""
    if [ -f /usr/share/bunkerweb/VERSION ]; then
        _version=$(cat /usr/share/bunkerweb/VERSION 2>/dev/null || true)
    fi
    printf '%s' "${_version:-${BUNKERWEB_VERSION:-unknown}}"
}

get_installed_nginx_version() {
    local _raw="" _version=""
    if command -v nginx >/dev/null 2>&1; then
        _raw=$(nginx -v 2>&1 || true)
        _version="${_raw#nginx version: nginx/}"
        if [ -n "$_version" ] && [ "$_version" != "$_raw" ]; then
            printf '%s' "$_version"
            return 0
        fi
    fi

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            if command -v dpkg-query >/dev/null 2>&1; then
                _version=$(dpkg-query -W -f='${Version}' nginx 2>/dev/null || true)
            fi
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            if command -v rpm >/dev/null 2>&1; then
                if rpm -q nginx >/dev/null 2>&1; then
                    _version=$(rpm -q --qf '%{VERSION}-%{RELEASE}' nginx 2>/dev/null || true)
                fi
            fi
            ;;
    esac

    printf '%s' "${_version:-unknown}"
}

show_final_info() {
    local _current_bw_version="" _nginx_version=""

    echo
    echo "========================================="
    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        _current_bw_version=$(get_current_bunkerweb_version)
        _nginx_version=$(get_installed_nginx_version)

        echo -e "${GREEN}BunkerWeb Upgrade Complete!${NC}"
    else
        echo -e "${GREEN}BunkerWeb Installation Complete!${NC}"
    fi
    echo "========================================="
    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        echo
        echo "Upgrade summary:"
        echo "  - Previous BunkerWeb version: ${INSTALLED_VERSION:-unknown}"
        echo "  - New BunkerWeb version: ${_current_bw_version:-unknown}"
        echo "  - Current NGINX version: ${_nginx_version:-unknown}"
    fi
    echo
    echo "Services status:"

    systemctl status bunkerweb --no-pager -l || true
    systemctl status bunkerweb-scheduler --no-pager -l || true
    if systemctl cat bunkerweb-api.service >/dev/null 2>&1; then
        systemctl status bunkerweb-api --no-pager -l || true
    fi
    if [ "$ENABLE_WIZARD" = "yes" ]; then
        systemctl status bunkerweb-ui --no-pager -l || true
    fi

    echo
    echo "Configuration:"
    echo "  - Main config: /etc/bunkerweb/variables.env"

    if [ "$ENABLE_WIZARD" = "yes" ]; then
        echo "  - UI config: /etc/bunkerweb/ui.env"
    fi

    echo "  - Scheduler config: /etc/bunkerweb/scheduler.env"

    if [ "${SERVICE_API:-no}" = "yes" ] || systemctl cat bunkerweb-api.service >/dev/null 2>&1; then
        echo "  - API config: /etc/bunkerweb/api.env"
    fi
    echo "  - Logs: /var/log/bunkerweb/"
    echo

    # Honour --server-ip; otherwise auto-detect (never prompts).
    resolve_display_server_ip
    local _server_ip="${RESOLVED_SERVER_IP:-your-server-ip}"
    local _ui_scheme="http" _ui_host="$_server_ip"
    if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        _ui_scheme="https"
        # Manager keeps the UI on loopback; a direct full UI is reachable on the server IP.
        if [ "$INSTALL_TYPE" = "manager" ]; then _ui_host="127.0.0.1"; fi
    fi
    case "$INSTALL_TYPE" in
        "manager")
            echo "Next steps:"
            if [ -n "$DB_DSN_GENERATED" ]; then
                echo "  1. Database is already configured (see credentials block below)."
            else
                echo "  1. Configure database connection in /etc/bunkerweb/variables.env"
                echo "     Set DATABASE_URI (e.g., sqlite:///var/lib/bunkerweb/db.sqlite3)"
            fi
            echo "  2. Verify BUNKERWEB_INSTANCES is set to: $BUNKERWEB_INSTANCES_INPUT"
            if [ "${SERVICE_UI:-yes}" != "no" ]; then
                echo "  3. Access the Web UI at: ${_ui_scheme}://${_ui_host}:7000"
                if [ "$UI_SELFSIGNED_INPUT" = "yes" ] || [ "${REDIS_INSTALL}" = "yes" ]; then
                    echo "     (UI is local-only by default; tunnel SSH or place a reverse proxy in front for remote access.)"
                fi
                echo "  4. Use the UI to manage your BunkerWeb workers"
            else
                echo "     (UI service start was deferred via --no-ui-service / SERVICE_UI=no.)"
                echo "  3. Start the Web UI: systemctl start bunkerweb-ui"
                echo "  4. Access the UI at: ${_ui_scheme}://${_ui_host}:7000"
            fi
            echo
            echo "📝 Manager mode information:"
            echo "  • The scheduler orchestrates configuration across all workers"
            echo "  • Workers must have their API accessible on port 5000 (default)"
            echo "  • Ensure workers whitelist this manager's IP: $MANAGER_IP_INPUT"
            echo "  • Use multisite mode: MULTISITE=yes for multiple services"
            if [ "$REDIS_INSTALL" = "yes" ]; then
                echo "  • ${REDIS_FLAVOR:-redis} is configured: metrics and bans persist across restarts and are shared between workers"
            fi
            ;;
        "worker")
            echo "Next steps:"
            echo "  1. Verify this worker's API is accessible from the manager"
            echo "     Default API port: 5000 (configured via API_HTTP_PORT)"
            echo "  2. Ensure firewall allows connections from: $MANAGER_IP_INPUT"
            echo "  3. Configuration will be pushed automatically from the manager"
            echo
            echo "📝 Worker mode information:"
            echo "  • This instance is managed remotely by the scheduler"
            echo "  • API_WHITELIST_IP is configured to allow: $MANAGER_IP_INPUT"
            echo "  • API listens on: 0.0.0.0:5000 (whitelisting enforces access control)"
            echo "  • Local config changes in /etc/bunkerweb/variables.env may be overwritten"
            echo "  • Check logs: journalctl -u bunkerweb -f"
            ;;
        "scheduler")
            echo "Next steps:"
            echo "  1. Configure database connection in /etc/bunkerweb/variables.env"
            echo "     Set DATABASE_URI (canonical location; sourced by every component)"
            echo "  2. Verify BUNKERWEB_INSTANCES is set to: $BUNKERWEB_INSTANCES_INPUT"
            echo "  3. Restart scheduler: systemctl restart bunkerweb-scheduler"
            echo "  4. Use 'bwcli' commands to manage the cluster"
            echo
            echo "📝 Scheduler-only mode information:"
            echo "  • Workers' internal Lua API listens on port 5000 (set via API_HTTP_PORT)"
            echo "  • Install the Web UI separately for graphical management"
            echo "  • All instances must share the same database backend"
            ;;
        "ui")
            echo "Next steps:"
            echo "  1. Configure database connection in /etc/bunkerweb/variables.env"
            echo "     Set DATABASE_URI to the same database as your scheduler"
            echo "  2. Restart the UI: systemctl restart bunkerweb-ui"
            echo "  3. Access the Web UI at: http://${_server_ip}:7000"
            echo
            echo "📝 UI-only mode information:"
            echo "  • The UI must connect to the same database as the scheduler"
            echo "  • Requires an existing scheduler instance managing workers"
            echo "  • Default UI port: 7000"
            ;;
        "api")
            echo "Next steps:"
            echo "  1. Configure API listener in /etc/bunkerweb/api.env"
            echo "     LISTEN_ADDR (default 127.0.0.1) and LISTEN_PORT (default 8888)"
            echo "  2. Configure database connection in /etc/bunkerweb/variables.env"
            echo "     Set DATABASE_URI to the same database as your scheduler"
            echo "  3. Restart the API: systemctl restart bunkerweb-api"
            echo "  4. The API will be available at: http://${_server_ip}:8888"
            echo "     (Default LISTEN_ADDR is 127.0.0.1 — change to 0.0.0.0 in api.env"
            echo "      to expose externally; configure firewall accordingly.)"
            echo
            echo "📝 API-only mode information:"
            echo "  • The API service provides programmatic access to BunkerWeb"
            echo "  • Must connect to the same database as scheduler/UI"
            echo "  • Default API port: 8888 (FastAPI service, not internal Lua API)"
            echo "  • Configure API_TOKEN in api.env for bearer-token authentication"
            ;;
        "full"|*)
            if [ "$ENABLE_WIZARD" = "yes" ]; then
                echo "Next steps:"
                echo "  1. Access the setup wizard at: https://${_server_ip}/setup"
                echo "  2. Follow the configuration wizard to complete setup"
                echo
                echo "📝 Setup wizard information:"
                echo "  • The wizard guides you through initial configuration"
                echo "  • Configure your first protected service"
                echo "  • Set up SSL/TLS certificates automatically"
                echo "  • Access the management UI after completion"
            else
                echo "Next steps:"
                echo "  1. Edit /etc/bunkerweb/variables.env to configure BunkerWeb"
                echo "  2. Add your server settings and protected services"
                echo "  3. Restart services: systemctl restart bunkerweb bunkerweb-scheduler"
                echo
                echo "📝 Manual configuration:"
                if [ -n "$DB_DSN_GENERATED" ]; then
                    case "$DB_INSTALL" in
                        "mariadb")    echo "  • Database: MariaDB (auto-installed; credentials below)" ;;
                        "postgresql") echo "  • Database: PostgreSQL (auto-installed; credentials below)" ;;
                    esac
                else
                    echo "  • Default database: SQLite (upgrade to MariaDB/PostgreSQL for production)"
                fi
                echo "  • Use 'bwcli' for command-line management"
                echo "  • Check logs: journalctl -u bunkerweb -f"
                if [ "${UI_REVERSE_PROXY_INPUT:-yes}" = "no" ]; then
                    local _ui_disp="${UI_LISTEN_ADDR_INPUT:-$_server_ip}"
                    if [ "$_ui_disp" = "0.0.0.0" ] || [ -z "$_ui_disp" ]; then _ui_disp="$_server_ip"; fi
                    echo "  • Web UI exposed directly (not behind BunkerWeb): ${_ui_scheme}://${_ui_disp}:${UI_LISTEN_PORT_INPUT:-7000}"
                    echo "    ⚠ Restrict port ${UI_LISTEN_PORT_INPUT:-7000} with a firewall to trusted networks."
                else
                    echo "  • Access the Web UI through BunkerWeb (recommended): once a server name/domain"
                    echo "    is configured, browse to https://<your-BunkerWeb-FQDN>/ — the UI is reverse-"
                    echo "    proxied by BunkerWeb, so there is no need to expose port 7000 directly."
                fi
                if [ "$REDIS_INSTALL" = "yes" ]; then
                    echo "  • ${REDIS_FLAVOR:-redis} is configured: metrics and bans persist across restarts and are shared between workers"
                fi
            fi
            ;;
    esac
    case "$INSTALL_TYPE" in
        "worker"|"scheduler") ;;
        *) print_server_ip_note ;;
    esac
    echo

    # RHEL DB-client hints — only when no DB auto-installed.
    if [ "$DISTRO_FAMILY" = "rhel" ] && [ -z "$DB_DSN_GENERATED" ]; then
        echo "💾 Database clients for external databases:"
        echo "  • MariaDB: dnf install mariadb"
        echo "  • MySQL: dnf install mysql"
        echo "  • PostgreSQL: dnf install postgresql"
        echo
    fi

    # Auto-installed credentials (printed once — save now if needed)
    if [ -n "$DB_DSN_GENERATED" ]; then
        local _db_engine _db_port
        case "$DB_INSTALL" in
            "mariadb")    _db_engine="MariaDB";    _db_port="3306" ;;
            "postgresql") _db_engine="PostgreSQL"; _db_port="5432" ;;
            *)            _db_engine="?";          _db_port="?" ;;
        esac
        # Restore saved stdout fd under --quiet so auto-gen passwords reach the operator.
        {
        echo "💾 Database (auto-installed):"
        echo "  Engine:   ${_db_engine}"
        echo "  Host:     127.0.0.1:${_db_port}"
        echo "  Database: ${DB_NAME_INPUT}"
        echo "  User:     ${DB_USER_INPUT}"
        if [ -n "$DB_PASSWORD_GENERATED" ]; then
            echo "  Password: ${DB_PASSWORD_GENERATED}"
            echo "  ⚠️  This password is stored in /etc/bunkerweb/variables.env. Save it now if you need it elsewhere."
            echo "       Retrieve later with: sudo grep ^DATABASE_URI /etc/bunkerweb/variables.env"
        else
            echo "  Password: (the value you provided)"
        fi
        echo "  DSN:      written to /etc/bunkerweb/variables.env"
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    if [ -n "$UI_ADMIN_PASSWORD_GENERATED" ] || [ "$UI_ADMIN_CREATE" = "yes" ]; then
        {
        echo "👤 Web UI admin user:"
        echo "  Username: ${UI_ADMIN_USERNAME_INPUT:-admin}"
        if [ -n "$UI_ADMIN_PASSWORD_GENERATED" ]; then
            echo "  Password: ${UI_ADMIN_PASSWORD_GENERATED}"
            echo "  ⚠️  Save this password now."
        else
            echo "  Password: (the value you provided)"
        fi
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        {
        echo "🔒 Web UI HTTPS (self-signed):"
        echo "  URL:  https://127.0.0.1:7000/   (accept the self-signed warning in your browser)"
        echo "  Cert: /var/lib/bunkerweb/ui-tls/cert.pem"
        echo "  Key:  /var/lib/bunkerweb/ui-tls/key.pem"
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    if [ -n "$REDIS_REQUIREPASS_LOCAL" ]; then
        {
        echo "🔑 ${REDIS_FLAVOR:-redis} REQUIREPASS:"
        if [ -n "$REDIS_PASSWORD_GENERATED" ]; then
            echo "  Password: ${REDIS_PASSWORD_GENERATED}   (auto-generated)"
            echo "  Stored in the ${REDIS_FLAVOR:-redis} config and in /etc/bunkerweb/variables.env."
            echo "  ⚠️  Save it now and restrict port 6379 to your worker subnet."
        else
            echo "  Password: (the value you provided)"
            echo "  Stored in the ${REDIS_FLAVOR:-redis} config and in /etc/bunkerweb/variables.env."
            echo "  ⚠️  Restrict port 6379 to your worker subnet."
        fi
        echo "       Example (ufw): sudo ufw allow from 10.0.0.0/24 to any port 6379"
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    echo "📚 Resources:"
    echo "  • Documentation: https://docs.bunkerweb.io/1.6/"
    echo "  • Community support: https://discord.bunkerity.com"
    echo "  • Commercial support: https://panel.bunkerweb.io/store/support"
    echo "========================================="
}
