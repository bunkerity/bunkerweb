# Hard-fail when the resolved NGINX version is not installable from the configured
# repositories. Installing a mismatched NGINX would silently break BunkerWeb's
# bundled dynamic modules, so refuse rather than degrade.
_nginx_version_unavailable() {
    print_error "NGINX $NGINX_VERSION (required by BunkerWeb $BUNKERWEB_VERSION) is not available in this distribution's package repositories."
    print_error "BunkerWeb $BUNKERWEB_VERSION is likely too old for $DISTRO_ID $DISTRO_VERSION, whose repo only ships a newer NGINX. Its bundled NGINX modules will not load against a mismatched NGINX."
    print_error "Fix: install a recent BunkerWeb version (omit --version for the bundled default $DEFAULT_BUNKERWEB_VERSION), or use the Docker deployment, which bundles the matching NGINX."
    exit 1
}

install_nginx_debian() {
    print_step "Installing NGINX on Debian/Ubuntu"

    run_cmd apt update
    run_cmd apt install -y curl gnupg2 ca-certificates lsb-release

    if [ "$DISTRO_ID" = "debian" ]; then
        run_cmd apt install -y debian-archive-keyring
    elif [ "$DISTRO_ID" = "ubuntu" ]; then
        run_cmd apt install -y ubuntu-keyring
    fi

    # NGINX repo: stage key to tempfile (no `pipefail`; `curl | gpg | tee` would silently produce
    # an empty keyring on failure → cryptic NO_PUBKEY error later).
    local _nkey_tmp
    _nkey_tmp=$(mktemp /tmp/bw-nginx-key.XXXXXX) || {
        print_error "Could not create tempfile for the NGINX signing key."
        exit 1
    }
    if ! curl --proto '=https' --tlsv1.2 --fail --silent --show-error \
              --connect-timeout 10 --max-time 30 -L \
              -o "$_nkey_tmp" https://nginx.org/keys/nginx_signing.key; then
        print_error "Failed to download NGINX signing key from https://nginx.org/keys/nginx_signing.key"
        rm -f "$_nkey_tmp"
        exit 1
    fi
    if ! gpg --dearmor < "$_nkey_tmp" > /usr/share/keyrings/nginx-archive-keyring.gpg; then
        print_error "Failed to dearmor the NGINX signing key (key may be malformed)."
        rm -f "$_nkey_tmp" /usr/share/keyrings/nginx-archive-keyring.gpg
        exit 1
    fi
    rm -f "$_nkey_tmp"
    chmod 644 /usr/share/keyrings/nginx-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] http://nginx.org/packages/$DISTRO_ID $DISTRO_CODENAME nginx" > /etc/apt/sources.list.d/nginx.list

    run_cmd apt update
    # Refuse to proceed if the exact pinned version isn't in the nginx.org pool
    # (very old versions get pruned) rather than letting apt error out cryptically.
    # madison columns are ' | '-separated, so anchor with surrounding spaces to
    # match the version field exactly (no substring collision, e.g. 1.28.0 vs 1.28.01).
    apt-cache madison nginx 2>/dev/null | grep -qF " $NGINX_VERSION " || _nginx_version_unavailable
    run_cmd apt install -y "nginx=$NGINX_VERSION"

    # Hold to prevent upgrades.
    run_cmd apt-mark hold nginx

    print_status "NGINX $NGINX_VERSION installed successfully"
}

install_nginx_fedora() {
    print_step "Installing NGINX on Fedora"

    run_cmd dnf install -y 'dnf-command(versionlock)'

    if ! dnf info "nginx-$NGINX_VERSION" >/dev/null 2>&1; then
        print_status "Enabling updates-testing repository"
        run_cmd dnf config-manager setopt updates-testing.enabled=1
        # Fedora repos carry only the current NGINX, so an older pin can be
        # genuinely absent even with updates-testing — refuse rather than guess.
        dnf info "nginx-$NGINX_VERSION" >/dev/null 2>&1 || _nginx_version_unavailable
    fi

    run_cmd dnf install -y "nginx-$NGINX_VERSION"
    run_cmd dnf versionlock add nginx

    print_status "NGINX $NGINX_VERSION installed successfully"
}

install_nginx_rhel() {
    print_step "Installing NGINX on RHEL"

    run_cmd dnf install -y 'dnf-command(versionlock)'

    cat > /etc/yum.repos.d/nginx.repo << EOF
[nginx-stable]
name=nginx stable repo
baseurl=https://nginx.org/packages/rhel/\$releasever/\$basearch/
gpgcheck=1
enabled=1
gpgkey=https://nginx.org/keys/nginx_signing.key
module_hotfixes=true

[nginx-mainline]
name=nginx mainline repo
baseurl=https://nginx.org/packages/mainline/rhel/\$releasever/\$basearch/
gpgcheck=1
enabled=0
gpgkey=https://nginx.org/keys/nginx_signing.key
module_hotfixes=true
EOF

    # Remove any distro/AppStream nginx and conflicting modules first: their RPMs are
    # pinned to the distro nginx version and block the nginx.org package install.
    # Also disable the modular stream so AppStream filtering can't re-block the install
    # (belt-and-suspenders alongside module_hotfixes=true in the repo above).
    dnf -y module disable nginx >/dev/null 2>&1 || true
    dnf remove -y nginx nginx-mod-stream nginx-mod-http-image-filter nginx-mod-http-perl nginx-mod-http-xslt-filter nginx-mod-mail 2>/dev/null || true

    # Refuse if the pinned version isn't resolvable from the nginx.org repo metadata.
    dnf info "nginx-$NGINX_VERSION" >/dev/null 2>&1 || _nginx_version_unavailable
    run_cmd dnf install -y "nginx-$NGINX_VERSION"
    run_cmd dnf versionlock add nginx

    print_status "NGINX $NGINX_VERSION installed successfully"
}

install_bunkerweb_repository() (
    local repo_tmp
    repo_tmp=$(mktemp -d /tmp/bunkerweb-repo.XXXXXX) || {
        print_error "Could not create a private directory for the BunkerWeb repository setup."
        exit 1
    }
    trap 'rm -rf -- "$repo_tmp"' EXIT
    trap 'exit 1' HUP INT TERM

    # Keep download and execution inside the same private directory, including on failure.
    run_cmd curl --proto '=https' --tlsv1.2 --fail --silent --show-error \
                 --connect-timeout 10 --max-time 60 -L \
                 "https://repo.bunkerweb.io/install/script.$1.sh" -o "$repo_tmp/install.sh"
    run_cmd bash "$repo_tmp/install.sh"
)

install_bunkerweb_debian() {
    print_step "Installing BunkerWeb on Debian/Ubuntu"

    if [ "$ENABLE_WIZARD" = "no" ]; then
        export UI_WIZARD=no
    fi

    install_bunkerweb_repository deb

    run_cmd apt update
    run_cmd apt install -y --allow-downgrades "bunkerweb=$BUNKERWEB_VERSION"

    run_cmd apt-mark hold bunkerweb

    print_status "BunkerWeb $BUNKERWEB_VERSION installed successfully"
}

install_bunkerweb_rpm() {
    print_step "Installing BunkerWeb on $DISTRO_ID"

    # Offer EPEL on RHEL-family distros before installing BunkerWeb.
    if is_rhel_family && ! rpm -q epel-release >/dev/null 2>&1; then
        if [ "$INSTALL_EPEL" = "yes" ]; then
            print_step "Installing EPEL repository (epel-release)"
            run_cmd dnf install -y epel-release
        elif [ "$INSTALL_EPEL" = "no" ]; then
            print_warning "EPEL repository not installed; continuing without epel-release."
        elif [ "$INTERACTIVE_MODE" = "yes" ]; then
            print_warning "EPEL repository is not installed."
            if tui_yesno "EPEL Repository" \
                "The EPEL repository is not installed. Install epel-release now?" "no"; then
                INSTALL_EPEL="yes"
                print_step "Installing EPEL repository (epel-release)"
                run_cmd dnf install -y epel-release
            else
                INSTALL_EPEL="no"
            fi
        else
            INSTALL_EPEL="no"
            print_warning "EPEL repository not installed; skipping epel-release in non-interactive mode."
        fi
    fi

    if [ "$ENABLE_WIZARD" = "no" ]; then
        export UI_WIZARD=no
    fi

    install_bunkerweb_repository rpm

    run_cmd dnf makecache
    run_cmd dnf install -y "bunkerweb-$BUNKERWEB_VERSION"
    run_cmd dnf versionlock add bunkerweb

    print_status "BunkerWeb $BUNKERWEB_VERSION installed successfully"
}

install_crowdsec() {
    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}CrowdSec Security Engine Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing CrowdSec security engine"

    # Check for the gpg binary (provided by the gnupg/gnupg2 package depending on distro);
    # `command -v gnupg2` never resolves since gnupg2 is a package name, not an executable.
    for dep in curl gpg; do
        if ! command -v "$dep" >/dev/null 2>&1; then
            print_status "Installing missing dependency: $dep"
            case "$DISTRO_ID" in
                "debian"|"ubuntu")
                    dep_pkg="$dep"; [ "$dep" = "gpg" ] && dep_pkg="gnupg"
                    run_cmd apt update
                    run_cmd apt install -y "$dep_pkg"
                    ;;
                "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
                    dep_pkg="$dep"; [ "$dep" = "gpg" ] && dep_pkg="gnupg2"
                    run_cmd dnf install -y "$dep_pkg"
                    ;;
                *)
                    print_warning "Automatic install not supported on $DISTRO_ID"
                    ;;
            esac
        fi
    done

    # ca-certificates has no binary, so probe the package, not `command -v`.
    case "$DISTRO_ID" in
        "debian"|"ubuntu") dpkg -s ca-certificates >/dev/null 2>&1 || { run_cmd apt update; run_cmd apt install -y ca-certificates; } ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos") rpm -q ca-certificates >/dev/null 2>&1 || run_cmd dnf install -y ca-certificates ;;
    esac

    echo -e "${YELLOW}--- Step 1: Add CrowdSec repository and install engine ---${NC}"
    print_step "Adding CrowdSec repository and installing engine"
    # Tempfile + exec (not `curl … | sh`): pipefail isn't set so --fail errors wouldn't propagate,
    # and an HTML 4xx/5xx body would otherwise execute as shell.
    local _csc_install
    _csc_install=$(mktemp /tmp/bw-crowdsec-install.XXXXXX) || {
        print_error "Could not create tempfile for CrowdSec install script."
        return 1
    }
    if ! curl --proto '=https' --tlsv1.2 --fail --silent --show-error \
              --connect-timeout 10 --max-time 60 -L \
              -o "$_csc_install" https://install.crowdsec.net; then
        print_error "Failed to download CrowdSec install script from https://install.crowdsec.net"
        rm -f "$_csc_install"
        return 1
    fi
    run_cmd sh "$_csc_install"
    rm -f "$_csc_install"
    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            # Stop Ubuntu Pro/ESM from shadowing the upstream CrowdSec engine: the ESM
            # build is outdated and its hub index lacks the bunkerity/bunkerweb collection.
            cat > /etc/apt/preferences.d/99-bunkerweb-crowdsec.pref <<'EOF'
# Exclude the outdated Ubuntu Pro/ESM crowdsec build (esm.ubuntu.com) so apt
# resolves the upstream CrowdSec repository instead. The ESM engine ships an
# outdated hub index that does not know the bunkerity/bunkerweb collection.
# Kept in place so future 'apt upgrade crowdsec'/unattended-upgrades stay upstream.
Package: crowdsec*
Pin: origin "esm.ubuntu.com"
Pin-Priority: -1
EOF
            chmod 644 /etc/apt/preferences.d/99-bunkerweb-crowdsec.pref
            run_cmd apt install -y crowdsec
            # Record which engine/origin apt selected (helps diagnose repo-priority issues).
            print_status "Resolved CrowdSec package candidate:"
            apt-cache policy crowdsec 2>/dev/null | sed 's/^/  /' || true
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            run_cmd dnf install -y crowdsec
            ;;
        *)
            print_error "Unsupported distribution: $DISTRO_ID"
            return
            ;;
    esac
    print_status "CrowdSec engine installed"

    echo -e "${YELLOW}--- Step 2: Configure log acquisition for BunkerWeb ---${NC}"
    print_step "Configuring CrowdSec to parse BunkerWeb logs"
    # Use acquis.d/bunkerweb.yaml (idempotent overwrite) rather than appending to acquis.yaml.
    # CrowdSec auto-loads every *.yaml under acquis.d.
    ACQ_DIR="/etc/crowdsec/acquis.d"
    ACQ_FILE="${ACQ_DIR}/bunkerweb.yaml"
    ACQ_CONTENT="filenames:
  - /var/log/bunkerweb/access.log
  - /var/log/bunkerweb/error.log
  - /var/log/bunkerweb/modsec_audit.log
labels:
  type: bunkerweb
"
    mkdir -p "$ACQ_DIR"
    echo "$ACQ_CONTENT" > "$ACQ_FILE"
    print_status "Wrote BunkerWeb acquisition config to: $ACQ_FILE"
    # Comment out legacy stanzas in shared acquis.yaml (kept, not deleted — recoverable from backup).
    local _legacy="/etc/crowdsec/acquis.yaml"
    if [ -f "$_legacy" ] && grep -q '/var/log/bunkerweb/' "$_legacy"; then
        cp "$_legacy" "${_legacy}.bw-install.bak"
        print_status "Legacy bunkerweb stanza detected in $_legacy; a backup was saved to ${_legacy}.bw-install.bak"
        print_warning "Edit $_legacy and remove the bunkerweb block — it is now superseded by $ACQ_FILE."
    fi

    echo -e "${YELLOW}--- Step 3: Update hub and install core collections/parsers ---${NC}"
    print_step "Updating hub and installing detection collections/parsers"
    cscli hub update
    if ! cscli collections install bunkerity/bunkerweb; then
        print_error "Failed to install the 'bunkerity/bunkerweb' CrowdSec collection."
        print_error "The installed CrowdSec engine is too old to know this collection."
        if [ "$DISTRO_FAMILY" = "debian" ] && apt-cache policy crowdsec 2>/dev/null | grep -q 'esm\.ubuntu\.com'; then
            print_error "The engine was installed from Ubuntu Pro/ESM (esm.ubuntu.com), which ships an outdated build."
        fi
        print_warning "To fix it:"
        print_warning "  1. Remove the current engine:  sudo apt remove --purge crowdsec"
        print_warning "  2. Make the upstream CrowdSec repo win over ESM (disable Ubuntu Pro/ESM"
        print_warning "     during install, or keep the apt pin this installer wrote)."
        print_warning "  3. Reinstall:                  sudo apt update && sudo apt install crowdsec"
        print_warning "  4. Re-sync and install:        sudo cscli hub update \\"
        print_warning "                                 && sudo cscli collections install bunkerity/bunkerweb"
        return 1
    fi
    cscli parsers install crowdsecurity/geoip-enrich

    # AppSec installation if chosen
    if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
        echo -e "${YELLOW}--- Step 4: Install and configure CrowdSec AppSec Component ---${NC}"
        print_step "Installing and configuring CrowdSec AppSec Component"
        APPSEC_ACQ_FILE="/etc/crowdsec/acquis.d/appsec.yaml"
        APPSEC_ACQ_CONTENT="appsec_config: crowdsecurity/appsec-default
labels:
  type: appsec
listen_addr: 127.0.0.1:7422
source: appsec
"
        mkdir -p /etc/crowdsec/acquis.d
        echo "$APPSEC_ACQ_CONTENT" > "$APPSEC_ACQ_FILE"
        print_status "Created AppSec acquisition file: $APPSEC_ACQ_FILE"
        cscli collections install crowdsecurity/appsec-virtual-patching
        cscli collections install crowdsecurity/appsec-generic-rules
        print_status "Installed AppSec collections"
    fi

    echo -e "${YELLOW}--- Step 5: Register BunkerWeb bouncer(s) and retrieve API key ---${NC}"
    print_step "Registering BunkerWeb bouncer with CrowdSec"
    local _csc_err
    # Explicit template for portability.
    _csc_err=$(mktemp /tmp/bw-cscli-err.XXXXXX) || {
        print_warning "Could not create tempfile for cscli stderr capture; continuing without it."
        _csc_err=""
    }
    if [ -n "$_csc_err" ]; then
        BOUNCER_KEY=$(cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6 --output raw 2>"$_csc_err") || true
    else
        BOUNCER_KEY=$(cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6 --output raw 2>/dev/null) || true
    fi
    if [ -z "$BOUNCER_KEY" ]; then
        print_warning "Failed to register bouncer with CrowdSec."
        [ -s "$_csc_err" ] && sed 's/^/  cscli: /' "$_csc_err"
        print_warning "Register it manually after install: cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6"
    else
        print_status "Bouncer registered successfully"
    fi
    rm -f "$_csc_err"

    if [ -n "$BOUNCER_KEY" ]; then
        CROWDSEC_API_KEY="$BOUNCER_KEY"
    fi

    echo
    echo -e "${GREEN}CrowdSec installed successfully${NC}"
    echo "See BunkerWeb docs for more: https://docs.bunkerweb.io/1.6/features/#crowdsec"
    echo -e "${BLUE}========================================${NC}"
}

# Try installing the chosen Redis-compatible package; fall back to redis if valkey is missing.
# Sets REDIS_FLAVOR (resolved to "redis" or "valkey") on the way out.
_install_redis_package() {
    local desired="${REDIS_FLAVOR:-redis}"
    local installed=""

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            run_cmd apt update
            if [ "$desired" = "valkey" ]; then
                if apt-cache show valkey-server >/dev/null 2>&1; then
                    if apt install -y valkey-server; then
                        installed="valkey-server"
                    fi
                fi
                if [ -z "$installed" ]; then
                    print_warning "Valkey not available in your apt repos — falling back to redis-server."
                    REDIS_FLAVOR="redis"
                    run_cmd apt install -y redis-server
                fi
            else
                run_cmd apt install -y redis-server
            fi
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            if [ "$desired" = "valkey" ]; then
                if dnf info valkey >/dev/null 2>&1; then
                    if dnf install -y valkey; then
                        installed="valkey"
                    fi
                fi
                if [ -z "$installed" ]; then
                    print_warning "Valkey not available in your dnf repos — falling back to redis."
                    REDIS_FLAVOR="redis"
                    run_cmd dnf install -y redis
                fi
            else
                run_cmd dnf install -y redis
            fi
            ;;
        *)
            print_error "Unsupported distribution: $DISTRO_ID"
            return 1
            ;;
    esac

    return 0
}

# Path to redis/valkey config file (empty if not found).
_locate_redis_conf() {
    local flavor="${REDIS_FLAVOR:-redis}"
    local candidates=()

    if [ "$flavor" = "valkey" ]; then
        candidates=(
            /etc/valkey/valkey.conf
            /usr/local/etc/valkey/valkey.conf
            /etc/redis/redis.conf
            /etc/redis.conf
            /usr/local/etc/redis.conf
        )
    else
        candidates=(
            /etc/redis/redis.conf
            /etc/redis.conf
            /usr/local/etc/redis.conf
            /etc/valkey/valkey.conf
        )
    fi

    for path in "${candidates[@]}"; do
        if [ -f "$path" ]; then
            echo "$path"
            return 0
        fi
    done

    echo ""
    return 1
}

# systemd unit name for the installed flavor.
_locate_redis_service() {
    local flavor="${REDIS_FLAVOR:-redis}"
    local order=()

    if [ "$flavor" = "valkey" ]; then
        order=(valkey-server valkey redis-server redis)
    else
        order=(redis-server redis valkey-server valkey)
    fi

    for candidate in "${order[@]}"; do
        if systemctl list-unit-files --type=service --all 2>/dev/null | grep -q "^${candidate}\.service"; then
            echo "$candidate"
            return 0
        fi
    done

    echo ""
    return 1
}

# Idempotent directive rewrite (replace all matches case-insensitive, else append).
_redis_conf_set() {
    local conf="$1"
    local directive="$2"
    local value="$3"
    local tmp

    if [ ! -f "$conf" ]; then
        return 1
    fi

    # Register-on-create (0600); explicit template for portability.
    tmp=$(_bw_mk_secret_tmpfile /tmp/bw-redis-conf.XXXXXX) || return 1
    # Strip every existing matching line (commented or not).
    awk -v d="$directive" 'BEGIN{IGNORECASE=1} {
        line=$0
        sub(/^[ \t]+/, "", line)
        sub(/^#+[ \t]*/, "", line)
        n=length(d)
        if (tolower(substr(line,1,n)) == tolower(d) && substr(line,n+1,1) ~ /[ \t]/) next
        print
    }' "$conf" > "$tmp"
    printf '%s %s\n' "$directive" "$value" >> "$tmp"
    cat "$tmp" > "$conf"
    _bw_shred "$tmp"
}

install_redis() {
    local label conf service redis_started="no"
    label="${REDIS_FLAVOR:-redis}"

    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}${label^} Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing ${label}"

    if ! _install_redis_package; then
        return
    fi

    label="${REDIS_FLAVOR:-redis}"

    # Refresh systemd's unit view BEFORE locating the unit — the dpkg
    # postinst may have failed to reach systemd (deb-systemd-invoke
    # "Could not execute systemctl"), leaving the just-installed unit
    # unregistered. Must run before _locate_redis_service, not inside
    # start_optional_service (which is skipped when the locator fails).
    systemctl daemon-reload 2>/dev/null || true
    service=$(_locate_redis_service || true)
    if [ -n "$service" ]; then
        # Optional daemon — a start failure must not abort the install.
        if start_optional_service "$service" "${label^}"; then
            redis_started="yes"
            print_status "${label^} service enabled and started ($service)"
        fi
    else
        print_warning "${label^} service name not found; start it manually if needed."
    fi

    # Apply bind / requirepass / protected-mode from user choices.
    conf=$(_locate_redis_conf || true)
    if [ -z "$conf" ]; then
        print_warning "Could not locate the ${label} config file; bind/password configuration skipped."
    else
        local bind_addr password_set=""
        bind_addr="${REDIS_BIND_INPUT:-127.0.0.1}"

        # Auto-gen password if user opted in and bind ≠ loopback.
        # Non-interactive fallback only — the interactive prompt sets
        # REDIS_REQUIREPASS_LOCAL itself (and its own REDIS_PASSWORD_GENERATED).
        if [ "$bind_addr" != "127.0.0.1" ] && [ -z "$REDIS_REQUIREPASS_LOCAL" ] && [ "$REDIS_AUTOPASS" = "yes" ]; then
            REDIS_REQUIREPASS_LOCAL=$(generate_secret 32) || secret_generation_failed
            REDIS_PASSWORD_GENERATED="$REDIS_REQUIREPASS_LOCAL"
        fi

        _redis_conf_set "$conf" "bind" "$bind_addr"

        if [ -n "$REDIS_REQUIREPASS_LOCAL" ]; then
            _redis_conf_set "$conf" "requirepass" "$REDIS_REQUIREPASS_LOCAL"
            _redis_conf_set "$conf" "protected-mode" "no"
            password_set="yes"
        fi

        # Memory cap + eviction. "0" = keep distro defaults, skip writes.
        local memory_summary=""
        if [ -n "$REDIS_MAXMEMORY_MB" ] && [ "$REDIS_MAXMEMORY_MB" != "0" ]; then
            _redis_conf_set "$conf" "maxmemory" "${REDIS_MAXMEMORY_MB}mb"
            _redis_conf_set "$conf" "maxmemory-policy" "${REDIS_MAXMEMORY_POLICY:-volatile-lru}"
            memory_summary=" maxmemory=${REDIS_MAXMEMORY_MB}mb policy=${REDIS_MAXMEMORY_POLICY:-volatile-lru}"
        fi

        chmod 640 "$conf" 2>/dev/null || true
        print_status "Configured ${label} bind=${bind_addr}${password_set:+ (REQUIREPASS set)}${memory_summary} in ${conf}"

        # Restart to pick up new bind/password.
        if [ -n "$service" ]; then
            echo -e "${BLUE}[CMD]${NC} systemctl restart $service"
            if systemctl restart "$service"; then
                redis_started="yes"
            else
                redis_started="no"
                print_warning "${label^} service ($service) failed to restart after configuration."
                _dump_service_diagnostics "$service"
            fi
        fi
    fi

    # BunkerWeb client target: 0.0.0.0 bind → manager's primary IPv4; else bind addr.
    if [ -z "$REDIS_HOST_INPUT" ]; then
        if [ "${REDIS_BIND_INPUT:-127.0.0.1}" = "0.0.0.0" ]; then
            local primary_ip
            primary_ip=$(get_primary_ipv4)
            REDIS_HOST_INPUT="${primary_ip:-127.0.0.1}"
        else
            REDIS_HOST_INPUT="${REDIS_BIND_INPUT:-127.0.0.1}"
        fi
    fi

    # Push auto-gen password into BunkerWeb client config.
    if [ -n "$REDIS_REQUIREPASS_LOCAL" ] && [ -z "$REDIS_PASSWORD_INPUT" ]; then
        REDIS_PASSWORD_INPUT="$REDIS_REQUIREPASS_LOCAL"
    fi

    echo
    if [ "$redis_started" = "yes" ]; then
        echo -e "${GREEN}${label^} installed and configured successfully${NC}"
        echo "Used by BunkerWeb to persist metrics and bans across restarts and to sync state between workers."
        echo "See BunkerWeb docs for more: https://docs.bunkerweb.io/1.6/features/#redis"
    else
        # Optional daemon down — install continues. BunkerWeb still runs without
        # Redis (in-memory only); USE_REDIS=yes points at a server not yet up.
        print_warning "${label^} is installed and configured but the local server is NOT running."
        print_warning "BunkerWeb is set to use it (USE_REDIS=yes), but until it is started:"
        print_warning "  - bans and rate-limit counters are NOT shared between workers/instances"
        print_warning "  - that state is lost on every reload/restart (no HA persistence)"
        print_warning "Start it manually to close this gap:"
        if [ -n "$service" ]; then
            print_warning "  systemctl status $service    # see why it failed"
            print_warning "  journalctl -xeu $service     # full error log"
            print_warning "  systemctl start $service     # start once fixed"
        else
            print_warning "  check the local ${label} service status and start it manually"
        fi
    fi
    echo -e "${BLUE}========================================${NC}"
}
