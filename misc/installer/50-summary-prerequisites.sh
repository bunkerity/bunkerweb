# Build the config recap once and route it via the active TUI tier: gum
# panel/pager, whiptail msgbox, or plain stdout. Shared by the Linux and Docker
# preference flows so both show the same recap step before the confirm screen.
present_configuration_summary() {
    local _summary
    _summary=$(_build_configuration_summary)
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        _present_summary_gum "$_summary"
    elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        tui_msgbox "Configuration Summary" "$_summary"
    else
        echo
        print_status "Configuration summary:"
        echo "$_summary"
        echo
    fi
}

# Render summary via gum. Body text inherits terminal default for cross-theme contrast.
# Print inline (no pager): the recap is informational and scrolls in the normal
# buffer; the `gum confirm` that follows is the single interaction gate. A pager
# here would grab the alt screen and only exit on q/esc — on consoles where input
# never reaches bubbletea it hangs, and it reads as "stuck" even when it works.
_present_summary_gum() {
    local _summary="$1"
    local _box_w
    _box_w=$(_tui_box_width)

    local _title
    _title=$(gum style --bold --foreground "#2eac68" "Configuration Summary")
    local _styled
    _styled=$(gum style \
        --border rounded --padding "0 1" \
        --border-foreground "#2eac68" \
        --width "$_box_w" \
        --margin "1 0" \
        "$(printf '%s\n%s' "$_title" "$_summary")")

    printf '%s\n' "$_styled"
}

# Build config recap string with dot-padded fields. No I/O. UTF-8 glyphs safe — tui_init forces UTF-8.
_build_configuration_summary() {
    local out=""
    # Render a section divider: "── Section ──────────────────────"
    _section() {
        local title="$1" pad_len pad
        pad_len=$(( 70 - ${#title} - 4 ))
        [ "$pad_len" -lt 4 ] && pad_len=4
        pad=$(printf '%*s' "$pad_len" "")
        pad="${pad// /─}"
        out+=$'\n'"── ${title} ${pad}"$'\n'
    }
    # Aligned field: "  Label .......... Value"
    _field() {
        local label="$1" value="$2" pad_len pad
        pad_len=$(( 26 - ${#label} ))
        [ "$pad_len" -lt 2 ] && pad_len=2
        pad=$(printf '%*s' "$pad_len" "")
        pad="${pad// /.}"
        out+="  ${label} ${pad} ${value}"$'\n'
    }

    # Docker mode — its own recap (no host-package fields, never any secrets).
    if [ "$DOCKER_MODE" = "yes" ]; then
        _section "Core"
        _field "Deployment platform" "Docker (compose stack)"
        _field "Installation type"   "$INSTALL_TYPE"
        _field "Image tag"           "${DOCKER_IMAGE_TAG:-$(derive_docker_image_tag "$BUNKERWEB_VERSION")}"
        [ "$INSTALL_TYPE" = "full" ] && \
            _field "Autoconf integration" "$([ "$DOCKER_AUTOCONF" = "yes" ] && echo "Enabled" || echo "Disabled")"
        [ "$INSTALL_TYPE" = "full" ] && \
            _field "Local Web UI logs" "$([ "$DOCKER_SYSLOG" = "yes" ] && echo "Enabled (persistent bw-logs)" || echo "Disabled")"
        [ "$INSTALL_TYPE" = full ] && _field "CrowdSec" "$CROWDSEC_INSTALL (AppSec: $CROWDSEC_APPSEC_INSTALL)"
        _field "Compose directory"   "${DOCKER_PROJECT_DIR:-$(pwd -P)}"

        _section "Topology"
        case "$INSTALL_TYPE" in
            full)      _field "Services" "bunkerweb, bw-scheduler, bw-ui$([ "$(_docker_db_engine)" = "external" ] || echo ", bw-db")$(_docker_redis_service)$([ "$DOCKER_SYSLOG" = "yes" ] && echo ", bw-syslog")"
                       [ "$CROWDSEC_INSTALL" = yes ] && _field "" "+ crowdsec"
                       [ "$DOCKER_AUTOCONF" = "yes" ] && _field "" "+ bw-autoconf, bw-docker"
                       _field "Database" "$(_docker_db_summary)" ;;
            manager)   _field "Services" "bw-scheduler, bw-ui$([ "$(_docker_db_engine)" = "external" ] || echo ", bw-db")$(_docker_redis_service)"
                       _field "Database" "$(_docker_db_summary)"
                       _field "Worker instances" "${BUNKERWEB_INSTANCES_INPUT:-<none yet>}" ;;
            worker)    _field "Services" "bunkerweb (ports $DOCKER_HTTP_PORT/$DOCKER_HTTPS_PORT/$DOCKER_API_PORT)"
                       _field "Manager IP(s)" "${MANAGER_IP_INPUT}" ;;
            scheduler) _field "Services" "bw-scheduler, redis"
                       _field "Database" "external (DATABASE_URI)"
                       _field "Worker instances" "${BUNKERWEB_INSTANCES_INPUT:-<none yet>}" ;;
            ui)        _field "Services" "bw-ui"
                       _field "Database" "external (DATABASE_URI)" ;;
            api)       _field "Services" "bw-api"
                       _field "Database" "external (DATABASE_URI)" ;;
        esac

        case "$INSTALL_TYPE" in full|manager) _field "Redis" "$(_docker_redis_summary)" ;; esac
        [ -z "$DNS_RESOLVERS_INPUT" ] || _field "Docker DNS upstreams" "$DNS_RESOLVERS_INPUT"
        [ "$API_LISTEN_HTTPS_INPUT" != yes ] || _field "Internal API" "HTTPS (5443)"
        if [ "$SERVICE_API" = yes ]; then _field "bw-api (HTTP)" "${API_LISTEN_ADDR_INPUT:-all interfaces}:$DOCKER_FASTAPI_PORT"; fi
        if [[ "$INSTALL_TYPE" = manager || "$INSTALL_TYPE" = ui || "$UI_REVERSE_PROXY_INPUT" = no ]]; then
            _field "Web UI (HTTP)" "${UI_LISTEN_ADDR_INPUT:-all interfaces}:$DOCKER_UI_PORT"
        elif [ "$INSTALL_TYPE" = full ]; then
            _field "Web UI setup proxy" "$ENABLE_WIZARD"
        fi

        _section "Credentials"
        case "$INSTALL_TYPE" in
            full|manager|ui) _field "Web UI admin user" "${UI_ADMIN_USERNAME_INPUT:-not provisioned}" ;;
        esac
        if [ "$SERVICE_API" = yes ]; then _field "FastAPI admin user" "$API_USERNAME_INPUT"; fi
        _field "Secrets" "generated/collected — written only to the 0600 .env file"

        printf '%s' "$out"
        return 0
    fi

    # ── Core ──
    _section "Core"
    _field "BunkerWeb version" "$BUNKERWEB_VERSION"
    local _type_label
    case "$INSTALL_TYPE" in
        "full"|"") _type_label="Full Stack" ;;
        "manager")   _type_label="Manager" ;;
        "worker")    _type_label="Worker" ;;
        "scheduler") _type_label="Scheduler Only" ;;
        "ui")        _type_label="Web UI Only" ;;
        "api")       _type_label="API Only" ;;
    esac
    _field "Installation type" "$_type_label"
    _field "Operating system"  "$DISTRO_ID $DISTRO_VERSION"
    _field "Architecture"      "${SYSTEM_ARCH:-unknown}"
    _field "NGINX version"     "$NGINX_VERSION"

    # ── Networking ──
    if [ -n "$BUNKERWEB_INSTANCES_INPUT" ] \
        || [ -n "$MANAGER_IP_INPUT" ] \
        || [ -n "$DNS_RESOLVERS_INPUT" ] \
        || [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        _section "Networking"
        if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
            _field "BunkerWeb instances" "$BUNKERWEB_INSTANCES_INPUT"
        fi
        if [ -n "$MANAGER_IP_INPUT" ]; then
            _field "Internal Lua API whitelist" "$MANAGER_IP_INPUT"
        fi
        if [ -n "$DNS_RESOLVERS_INPUT" ]; then
            _field "DNS resolvers" "$DNS_RESOLVERS_INPUT"
        fi
        if [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
            _field "Internal Lua API HTTPS" "Enabled"
        fi
    fi

    # ── Services ──
    _section "Services"
    # Wizard applies only to full/ui (mode running NGINX). Manager forces wizard off; worker/scheduler/api have no UI surface.
    case "${INSTALL_TYPE:-full}" in
        manager)
            _field "Web UI service" "$([ "${SERVICE_UI:-yes}" = "no" ] && echo "Disabled" || echo "Enabled")"
            _field "Setup wizard"   "Disabled (manager mode)"
            ;;
        full|ui|"")
            _field "Setup wizard" "$([ "$ENABLE_WIZARD" = "yes" ] && echo "Enabled" || echo "Disabled")"
            ;;
        worker|scheduler|api)
            _field "Setup wizard" "n/a (this mode)"
            ;;
    esac
    if [[ "$INSTALL_TYPE" = "worker" || "$INSTALL_TYPE" = "scheduler" || "$INSTALL_TYPE" = "ui" ]]; then
        _field "FastAPI service" "n/a (this mode)"
    elif [ "${SERVICE_API:-no}" = "yes" ] || [ "$INSTALL_TYPE" = "api" ]; then
        _field "FastAPI service" "Enabled (port 8888)"
    else
        _field "FastAPI service" "Disabled"
    fi

    # ── Security ──
    _section "Security"
    if [ "$INSTALL_TYPE" = "manager" ] || [ "$INSTALL_TYPE" = "worker" ] || [ "$INSTALL_TYPE" = "api" ]; then
        _field "CrowdSec" "n/a (this mode)"
    elif [ "$CROWDSEC_INSTALL" = "yes" ]; then
        if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
            _field "CrowdSec" "Will install (with AppSec)"
        else
            _field "CrowdSec" "Will install (no AppSec)"
        fi
    else
        _field "CrowdSec" "Not installed"
    fi

    # ── Storage ──
    _section "Storage"
    if [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && -n "$INSTALL_TYPE" ]]; then
        _field "Database" "n/a (this mode)"
        _field "Redis"    "n/a (this mode)"
    else
        case "$DB_INSTALL" in
            "mariadb")    _field "Database" "MariaDB (local, db=${DB_NAME_INPUT}, user=${DB_USER_INPUT})" ;;
            "postgresql") _field "Database" "PostgreSQL (local, db=${DB_NAME_INPUT}, user=${DB_USER_INPUT})" ;;
            "external")
                local _engine_label="${DB_EXTERNAL_ENGINE:-mariadb}"
                local _ssl_label=""
                if [ "$DB_SSL_INPUT" = "yes" ]; then
                    if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                        _ssl_label=", SSL (no verify)"
                    else
                        _ssl_label=", SSL"
                    fi
                fi
                _field "Database" "${_engine_label} (external, ${DB_HOST_INPUT:-?}:${DB_PORT_INPUT:-?}/${DB_NAME_INPUT}${_ssl_label})"
                ;;
            ""|"none")    _field "Database" "SQLite (set DATABASE_URI later for production)" ;;
        esac
        if [ "$REDIS_INSTALL" = "yes" ]; then
            local _flavor_label
            case "${REDIS_FLAVOR:-redis}" in
                valkey) _flavor_label="Valkey" ;;
                redis|*) _flavor_label="Redis" ;;
            esac
            if [ "$INSTALL_TYPE" = "manager" ]; then
                _field "$_flavor_label" "Local, bind ${REDIS_BIND_INPUT:-0.0.0.0}"
            else
                _field "$_flavor_label" "Local, default config"
            fi
            # States: opted out / interactive auto-gen / interactive typed /
            # non-interactive auto-gen (bind ≠ loopback, settled at apply time).
            if [ "$REDIS_AUTOPASS" = "no" ]; then
                _field "Redis password" "None (REQUIREPASS not set)"
            elif [ -n "$REDIS_PASSWORD_GENERATED" ]; then
                _field "Redis password" "Auto-generated (REQUIREPASS)"
            elif [ -n "$REDIS_REQUIREPASS_LOCAL" ]; then
                _field "Redis password" "Set (provided)"
            elif [ "${REDIS_BIND_INPUT:-127.0.0.1}" != "127.0.0.1" ]; then
                _field "Redis password" "Auto-generated (REQUIREPASS)"
            fi
            if [ -n "$REDIS_MAXMEMORY_MB" ]; then
                if [ "$REDIS_MAXMEMORY_MB" = "0" ]; then
                    _field "Memory cap" "Unlimited (NOT recommended)"
                else
                    _field "Memory cap" "${REDIS_MAXMEMORY_MB} MB (${REDIS_MAXMEMORY_POLICY:-volatile-lru})"
                fi
            fi
        elif [ -n "$REDIS_HOST_INPUT" ]; then
            _field "Redis" "Existing — $REDIS_HOST_INPUT:${REDIS_PORT_INPUT:-6379}"
        else
            _field "Redis" "Not installed (in-memory only)"
        fi
    fi

    # ── Web UI ── always render when UI is in scope so "no" answers stay visible in the recap.
    local _ui_in_scope="no"
    case "$INSTALL_TYPE" in
        manager) [ "${SERVICE_UI:-yes}" != "no" ] && _ui_in_scope="yes" ;;
        full|ui|"") _ui_in_scope="yes" ;;
    esac
    if [ "$_ui_in_scope" = "yes" ]; then
        _section "Web UI"
        case "$UI_ADMIN_CREATE" in
            yes) _field "Admin user" "Will be created (${UI_ADMIN_USERNAME_INPUT:-admin})" ;;
            no)
                if [ "$ENABLE_WIZARD" = "yes" ]; then
                    _field "Admin user" "Wizard will collect on first boot"
                else
                    _field "Admin user" "Not pre-created — UI will be unloggable until you set ADMIN_USERNAME/PASSWORD in /etc/bunkerweb/ui.env"
                fi
                ;;
            *) _field "Admin user" "Not configured" ;;
        esac
        if [ "$INSTALL_TYPE" = "full" ]; then
            if [ "${UI_REVERSE_PROXY_INPUT:-yes}" = "no" ]; then
                _field "Exposure" "Direct (not behind BunkerWeb)"
                _field "UI listen" "${UI_LISTEN_ADDR_INPUT:-auto (primary IP)}:${UI_LISTEN_PORT_INPUT:-7000}"
                case "$UI_SELFSIGNED_INPUT" in
                    no) _field "HTTPS" "Plain HTTP listener" ;;
                    *)  _field "HTTPS" "Self-signed cert (gunicorn TLS)" ;;
                esac
            else
                _field "Exposure" "Behind BunkerWeb (reverse-proxied)"
            fi
            if [ -n "$API_LISTEN_ADDR_INPUT" ] || [ -n "$API_LISTEN_PORT_INPUT" ]; then
                _field "API listen" "${API_LISTEN_ADDR_INPUT:-127.0.0.1}:${API_LISTEN_PORT_INPUT:-8888}"
            fi
        fi
        if [ "$INSTALL_TYPE" = "manager" ]; then
            case "$UI_SELFSIGNED_INPUT" in
                yes) _field "HTTPS" "Self-signed cert (gunicorn TLS)" ;;
                no)  _field "HTTPS" "Plain HTTP listener (127.0.0.1:7000)" ;;
                *)   _field "HTTPS" "Default (plain HTTP listener)" ;;
            esac
        fi
    fi

    # Strip leading/trailing newline (dialogs render empty lines otherwise).
    out="${out#$'\n'}"
    printf '%s' "${out%$'\n'}"
}

# RHEL database-client warning. Gated on INTERACTIVE_MODE — previously blocked unattended installs via `read`.
show_rhel_database_warning() {
    if [ "$DISTRO_FAMILY" = "rhel" ]; then
        local msg="If you plan to use an external database (recommended for production), \
install the appropriate database client first:

  • MariaDB:    dnf install mariadb
  • MySQL:      dnf install mysql
  • PostgreSQL: dnf install postgresql

This is required for the BunkerWeb Scheduler to connect to your database."
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_msgbox "RHEL-based systems — Database client" "$msg"
        else
            print_warning "Important information for RHEL-based systems:"
            echo
            echo "$msg"
            echo
            print_status "Continuing installation..."
        fi
    fi
}

# Debian/Ubuntu ship a fixed PostgreSQL client major; newer servers need PGDG for backups.
show_debian_database_warning() {
    if [ "$DISTRO_FAMILY" = "debian" ]; then
        local client_major
        local pgdg_url="https://www.postgresql.org/download/linux/ubuntu/"
        if [ "$DISTRO_ID" = "debian" ]; then
            pgdg_url="https://www.postgresql.org/download/linux/debian/"
        fi
        case "$DISTRO_ID:$DISTRO_VERSION" in
            debian:12) client_major=15 ;;
            debian:13) client_major=17 ;;
            ubuntu:22.04) client_major=14 ;;
            ubuntu:24.04) client_major=16 ;;
            ubuntu:26.04) client_major=18 ;;
            *) client_major="(distribution default)" ;;
        esac
        local msg="Your distribution's postgresql-client package ships PostgreSQL ${client_major}.
If your external PostgreSQL server has a newer major version, scheduled backups and
bwcli plugin backup save fail with a server version mismatch from pg_dump.
Install a matching postgresql-client-<N> from the official PGDG repository manually.
Set PG_MAJOR below to your server's major version (18 is an example):

sudo apt install curl ca-certificates
sudo install -d /usr/share/postgresql-common/pgdg
sudo curl -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc --fail https://www.postgresql.org/media/keys/ACCC4CF8.asc
. /etc/os-release
sudo tee /etc/apt/sources.list.d/pgdg.sources > /dev/null <<EOF
Types: deb
URIs: https://apt.postgresql.org/pub/repos/apt
Suites: \${VERSION_CODENAME}-pgdg
Architectures: \$(dpkg --print-architecture)
Components: main
Signed-By: /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
EOF
sudo apt update
PG_MAJOR=18
sudo apt install \"postgresql-client-\${PG_MAJOR}\"
pg_dump --version

Check that pg_dump --version reports the matching client before running backups.
Repository instructions: ${pgdg_url}"
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_msgbox "Debian/Ubuntu PostgreSQL Backup Client" "$msg"
        else
            print_warning "Important information for Debian/Ubuntu PostgreSQL backups:"
            echo
            echo "$msg"
            echo
            print_status "Continuing installation..."
        fi
    fi
}

# Echo the base NGINX version (no distro suffix) that BunkerWeb $BUNKERWEB_VERSION
# was built against, applying the Fedora exceptions. Versions not in the dictionary
# (current-default line, pre-1.6, or newer-than-this-script) fall back to
# $DEFAULT_NGINX_VERSION. Safe under `set -e` (ends in printf).
resolve_nginx_version() {
    local _bw="${BUNKERWEB_VERSION#v}"   # tolerate a leading 'v'
    # The first four 1.6.18 release candidates predate the 1.30.7 bump.
    if [[ "$_bw" == 1.6.18[~-]rc[1-4] ]]; then
        printf '%s' '1.30.6'
        return
    fi
    _bw="${_bw%%[~-]*}"                  # 1.6.12~rc2 -> 1.6.12 ; 1.6.10-rc5 -> 1.6.10
    local _base="${_NGINX_VERSION_BY_BW[$_bw]:-$DEFAULT_NGINX_VERSION}"
    if [ "$DISTRO_ID" = "fedora" ] && [ -n "${_NGINX_VERSION_BY_BW_FEDORA[$_bw]:-}" ]; then
        _base="${_NGINX_VERSION_BY_BW_FEDORA[$_bw]}"
    fi
    if [ "$DISTRO_ID" = "fedora" ] && [ "$DISTRO_VERSION" = "43" ] && [ -n "${_NGINX_VERSION_BY_BW_FEDORA_43[$_bw]:-}" ]; then
        _base="${_NGINX_VERSION_BY_BW_FEDORA_43[$_bw]}"
    fi
    printf '%s' "$_base"
}

check_supported_os() {
    local major_version
    local _nginx_base
    _nginx_base="$(resolve_nginx_version)"
    case "$DISTRO_ID" in
        "debian")
            if [[ "$DISTRO_VERSION" != "12" && "$DISTRO_VERSION" != "13" ]]; then
                print_warning "Only Debian 12 (Bookworm) and 13 (Trixie) are officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only Debian 12 (Bookworm) and 13 (Trixie) are officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="${_nginx_base}-1~$DISTRO_CODENAME"
            ;;
        "ubuntu")
            if [[ "$DISTRO_VERSION" != "22.04" && "$DISTRO_VERSION" != "24.04" && "$DISTRO_VERSION" != "26.04" ]]; then
                print_warning "Only Ubuntu 22.04 (Jammy), 24.04 (Noble) and 26.04 (Resolute Raccoon) are officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only Ubuntu 22.04 (Jammy), 24.04 (Noble) and 26.04 (Resolute Raccoon) are officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="${_nginx_base}-1~$DISTRO_CODENAME"
            ;;
        "fedora")
            if [[ "$DISTRO_VERSION" != "44" && "$DISTRO_VERSION" != "45" ]]; then
                print_warning "Only Fedora 44 and 45 are officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only Fedora 44 and 45 are officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="$_nginx_base"
            ;;
        "rhel"|"rocky"|"almalinux"|"centos")
            major_version=$(echo "$DISTRO_VERSION" | cut -d. -f1)
            if [[ "$major_version" != "8" && "$major_version" != "9" && "$major_version" != "10" ]]; then
                print_warning "Only RHEL, CentOS, Rocky Linux, and AlmaLinux 8, 9, and 10 are officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only RHEL, CentOS, Rocky Linux, and AlmaLinux 8, 9, and 10 are officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="$_nginx_base"
            ;;
        *)
            print_error "Unsupported operating system: $DISTRO_ID"
            print_error "Supported distributions: Debian 12/13, Ubuntu 22.04/24.04/26.04, Fedora 44/45, RHEL/CentOS/Rocky/AlmaLinux 8/9/10"
            exit 1
            ;;
    esac
}

check_ports() {
    # On an upgrade the ports are bound by the stack being upgraded, so the
    # "conflict" is our own listener. Warning about it — and, interactively,
    # offering to abort with a default of "no" — would be pure noise.
    if [ "$UPGRADE_SCENARIO" = "yes" ] || [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
        return 0
    fi
    if [[ "$INSTALL_TYPE" == "full" || "$INSTALL_TYPE" == "worker" || "$DOCKER_MODE" == "yes" || -z "$INSTALL_TYPE" ]]; then
        if command -v ss >/dev/null 2>&1; then
            local _pc_rows
            _pc_rows=$(ss -tulpn 2>/dev/null | awk '/:(80|443) /{print}' | head -3)
            if [ -n "$_pc_rows" ]; then
                print_warning "Port 80 or 443 already bound. Common conflict: Apache (httpd) or another reverse proxy."
                printf '%s\n' "$_pc_rows" | sed 's/^/  /'
                print_warning "Identify it with: ss -tulpn 'sport = :80 or sport = :443'  (or: lsof -i :80 -i :443)"
                print_warning "Stop the conflicting service before proceeding."
                if [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Port Conflict Detected" \
                        "Port 80 or 443 is already in use (commonly Apache (httpd) or another reverse proxy).\nStop the conflicting service first, then re-run.\n\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
        fi
    fi
}

# Install Docker Engine + the Compose plugin via Docker's official convenience
# script (https://get.docker.com). Per Docker's documented good practice the
# script is downloaded to a file first so it can be inspected, then run.
_install_docker_convenience() {
    print_step "🐳 Installing Docker via the official convenience script (https://get.docker.com)"
    local script
    script=$(mktemp /tmp/get-docker.XXXXXX.sh) || {
        print_error "Cannot create a temporary file for the Docker install script."
        exit 1
    }
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL https://get.docker.com -o "$script" || {
            rm -f "$script"
            print_error "Failed to download the Docker convenience script from https://get.docker.com"
            exit 1
        }
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$script" https://get.docker.com || {
            rm -f "$script"
            print_error "Failed to download the Docker convenience script from https://get.docker.com"
            exit 1
        }
    else
        rm -f "$script"
        print_error "Neither curl nor wget is available to download the Docker convenience script."
        print_error "Install Docker manually: https://docs.docker.com/engine/install/"
        exit 1
    fi
    print_status "Downloaded the Docker convenience script to $script (inspect it if you wish)."
    if ! sh "$script"; then
        rm -f "$script"
        print_error "The Docker convenience script failed."
        exit 1
    fi
    rm -f "$script"
    # The script enables the daemon on systemd hosts; make sure it is running.
    if command -v systemctl >/dev/null 2>&1; then
        systemctl enable --now docker >/dev/null 2>&1 || true
    fi
    print_status "Docker installed."
}

# Verify an already-present Docker can run a compose stack. Hard-fails with
# actionable hints on a v1-only compose or an unreachable daemon. Read-only —
# safe to call before the confirm screen.
_docker_verify_runtime() {
    # Compose v2 is the Go plugin invoked as 'docker compose'. The standalone
    # Python 'docker-compose' (v1) is end-of-life and unsupported here.
    if ! docker compose version >/dev/null 2>&1; then
        print_error "The Docker Compose v2 plugin is not available ('docker compose')."
        if command -v docker-compose >/dev/null 2>&1; then
            print_error "Found the legacy v1 'docker-compose' — it is end-of-life and not supported."
        fi
        print_error "Install the Compose v2 plugin: https://docs.docker.com/compose/install/"
        exit 1
    fi

    # Daemon reachability — catches a stopped daemon or a permission problem.
    if ! docker info >/dev/null 2>&1; then
        print_error "Cannot talk to the Docker daemon."
        print_error "Start it ('systemctl start docker') and ensure this user may reach the socket."
        exit 1
    fi

    print_status "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null || echo '?') / $(docker compose version --short 2>/dev/null || echo 'compose v2') detected."

    # The installer runs as root, but the operator usually drives 'docker compose'
    # later as their normal user — warn if that user lacks docker-group access.
    if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ]; then
        if ! id -nG "$SUDO_USER" 2>/dev/null | tr ' ' '\n' | grep -qx docker; then
            print_warning "User '$SUDO_USER' is not in the 'docker' group; they will need sudo to manage this stack."
            print_warning "Grant access with: usermod -aG docker $SUDO_USER  (then re-login)."
        fi
    fi

    # A host-package BunkerWeb install would fight this stack over ports 80/443.
    if [ -f /usr/share/bunkerweb/VERSION ]; then
        print_warning "An existing host-package BunkerWeb install was detected (/usr/share/bunkerweb/VERSION)."
        print_warning "Stop it before starting the Docker stack: systemctl stop bunkerweb bunkerweb-scheduler bunkerweb-ui"
    fi
}

# Early host-capability gate (runs BEFORE the confirm screen, like
# check_supported_os). It only CHECKS and, if Docker is missing, records the
# operator's consent to install it later — it never mutates the system here.
# The deferred install happens in _docker_ensure_runtime() after the confirm.
check_docker_prereqs() {
    print_step "🐳 Checking Docker prerequisites"

    if command -v docker >/dev/null 2>&1; then
        _docker_verify_runtime
        return 0
    fi

    # Docker missing — decide WHETHER to install it; defer the install itself.
    if [ "$DOCKER_AUTO_INSTALL" = "yes" ]; then
        DOCKER_NEED_INSTALL="yes"
        print_status "Docker is not installed — it will be installed after you confirm the configuration."
    elif [ "$INTERACTIVE_MODE" = "yes" ]; then
        if tui_yesno "Install Docker?" \
            "Docker is not installed.\nInstall it via Docker's official convenience script (https://get.docker.com) once you confirm the configuration?" "yes"; then
            DOCKER_NEED_INSTALL="yes"
        else
            print_error "Docker is required for the Docker deployment path."
            print_error "Install Docker Engine: https://docs.docker.com/engine/install/"
            exit 1
        fi
    else
        print_error "Docker is not installed."
        print_error "Re-run with --install-docker to install it automatically,"
        print_error "or install Docker Engine first: https://docs.docker.com/engine/install/"
        exit 1
    fi
    # Compose/daemon checks cannot run until Docker exists — _docker_ensure_runtime().
}

# Perform any deferred Docker install, then verify the runtime. This is the
# FIRST step of docker_install_flow(), i.e. the first thing that runs AFTER the
# operator confirmed the configuration — no system mutation happens before it.
_docker_ensure_runtime() {
    if [ "$DOCKER_NEED_INSTALL" = "yes" ]; then
        _install_docker_convenience
        if ! command -v docker >/dev/null 2>&1; then
            print_error "Docker is still not available after the install attempt."
            exit 1
        fi
        _docker_verify_runtime
    fi
}
