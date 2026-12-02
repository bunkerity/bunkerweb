# Ask which DNS providers to use (several allowed, plus a custom list) and set DNS_RESOLVERS_INPUT to their IPs
# in list order, then the custom IPs, without duplicates. Nothing ticked re-asks; cancel keeps the default selection;
# cancelling the custom input drops Custom.
_ask_dns_resolvers() {
    local _sel _tag _custom _ips _words
    while true; do
        if ! _sel=$(tui_checklist "DNS Resolvers" \
            "Select the DNS providers BunkerWeb resolves names with:" \
            "dns4eu cloudflare" \
            dns4eu "DNS4EU (European public resolver)" \
            quad9 "Quad9 (does not serve users in France)" \
            cloudflare "Cloudflare" \
            google "Google" \
            custom "Custom (enter your own resolver IPs)"); then
            DNS_RESOLVERS_INPUT="$DNS_DEFAULT_RESOLVERS"
            return 0
        fi
        if [ -z "$_sel" ]; then
            tui_msgbox "DNS Resolvers" "Select at least one DNS provider."
            continue
        fi
        _ips=""
        # No `read` loop here: the plain-read tui_input below must keep the real stdin.
        for _tag in $_sel; do
            case "$_tag" in
                dns4eu)     _ips="${_ips:+$_ips }$DNS_DNS4EU_IPS" ;;
                quad9)      _ips="${_ips:+$_ips }$DNS_QUAD9_IPS" ;;
                cloudflare) _ips="${_ips:+$_ips }$DNS_CLOUDFLARE_IPS" ;;
                google)     _ips="${_ips:+$_ips }$DNS_GOOGLE_IPS" ;;
                custom)
                    while true; do
                        # Cancel drops Custom; an empty or blank answer asks again.
                        _custom=$(tui_input "DNS Resolvers" \
                            "Space-separated DNS resolver IPs:" "") || { _custom=""; break; }
                        [ -n "${_custom//[[:space:]]/}" ] && break
                        tui_msgbox "DNS Resolvers" \
                            "DNS resolvers cannot be empty. Please enter at least one resolver."
                    done
                    _ips="${_ips:+$_ips }$_custom"
                    ;;
            esac
        done
        # Custom cancelled and nothing else ticked: ask again.
        [ -n "${_ips//[[:space:]]/}" ] || continue
        # settings.json rejects a leading space and repeated entries: split on blanks, keep the first occurrence.
        read -ra _words <<< "$_ips"
        _ips=""
        for _tag in "${_words[@]}"; do
            case " $_ips " in *" $_tag "*) ;; *) _ips="${_ips:+$_ips }$_tag" ;; esac
        done
        DNS_RESOLVERS_INPUT="$_ips"
        return 0
    done
}

ask_user_preferences() {
    # Docker mode — same step sequence as the Linux path: installation type,
    # per-type configuration, then the shared configuration recap. The stack is
    # generated/started later by docker_install_flow(), after the confirm
    # screen, mirroring how the Linux phases run after the same confirm.
    if [ "$DOCKER_MODE" = "yes" ]; then
        # An existing stack already told us its topology (_docker_check_existing_stack,
        # run from main before this point) — never make the operator restate it.
        if [ "$INTERACTIVE_MODE" = "yes" ] && [ "$DOCKER_STACK_DETECTED" != "yes" ]; then
            echo
            print_step "Configuration Options"
            echo
            _ask_install_type
        fi
        ask_docker_preferences
        [ "$INTERACTIVE_MODE" = "yes" ] && present_configuration_summary
        return 0
    fi

    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        echo
        print_step "Configuration Options"
        echo

        # Ask about installation type (Linux platform).
        _ask_install_type

        if [[ "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "scheduler" ]]; then
            if [ -z "$BUNKERWEB_INSTANCES_INPUT" ]; then
                tui_section "🔗 BunkerWeb Instances Configuration"
                BUNKERWEB_INSTANCES_INPUT=$(tui_input "BunkerWeb Instances" \
                    "Space-separated list of BunkerWeb workers (IPs or hostnames).\nExample: 192.168.1.10 192.168.1.11\nLeave empty to add workers later." \
                    "") || BUNKERWEB_INSTANCES_INPUT=""
                if [ -z "$BUNKERWEB_INSTANCES_INPUT" ]; then
                    print_warning "No instances configured. You can add workers later."
                    print_status "See: https://docs.bunkerweb.io/1.6/advanced/#3-manage-workers"
                fi
            fi
        fi

        if [ "$INSTALL_TYPE" = "manager" ] && [ -z "$MANAGER_IP_INPUT" ]; then
            local detected_ip=""
            tui_section "🌐 Manager API Binding" \
                "The manager listens on 0.0.0.0 but only whitelists explicit local IPs."
            detected_ip=$(get_primary_ipv4)
            if [ -n "$detected_ip" ]; then
                if tui_yesno "Manager API Binding" \
                    "Whitelist detected IP $detected_ip for API access?" "yes"; then
                    MANAGER_IP_INPUT="$detected_ip"
                else
                    tui_section "✍️  Manual Manager IP Entry"
                    prompt_for_local_ipv4 MANAGER_IP_INPUT || {
                        print_error "Manager IP is required."; exit 1; }
                fi
            else
                print_warning "Unable to detect a local IPv4 automatically."
                tui_section "✍️  Manual Manager IP Entry"
                prompt_for_local_ipv4 MANAGER_IP_INPUT || {
                    print_error "Manager IP is required."; exit 1; }
            fi
        fi

        if [ "$INSTALL_TYPE" = "worker" ] && [ -z "$MANAGER_IP_INPUT" ]; then
            tui_section "🛡️  Manager API Access" \
                "Provide the IP(s) of the manager/scheduler that controls this worker."
            while true; do
                MANAGER_IP_INPUT=$(tui_input "Manager API Access" \
                    "Enter manager IP address(es) (space-separated):" "") || {
                    print_error "Manager IP is required for worker installs."; exit 1; }
                if [ -n "$MANAGER_IP_INPUT" ]; then
                    break
                fi
                tui_msgbox "Manager API Access" \
                    "This field cannot be empty for Worker installations."
            done
        fi

        # Ask about custom DNS resolvers for full, manager, or worker installations
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "worker" ]] && [ -z "$DNS_RESOLVERS_INPUT" ]; then
            tui_section "🔍 DNS Resolvers Configuration" \
                "Default: $DNS_DEFAULT_RESOLVERS (DNS4EU and Cloudflare)"
            _ask_dns_resolvers
        fi

        # Ask about internal API HTTPS communication for full, manager, or worker installations
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "worker" ]] && [ -z "$API_LISTEN_HTTPS_INPUT" ]; then
            tui_section "🔒 Internal API HTTPS Communication" \
                "Scheduler/manager can talk to workers over HTTPS instead of HTTP. Default: HTTP."
            if tui_yesno "Internal API HTTPS" \
                "Enable HTTPS for internal API communication?" "no"; then
                API_LISTEN_HTTPS_INPUT="yes"
            else
                API_LISTEN_HTTPS_INPUT="no"
            fi
        fi

        # Full-mode UI exposure: behind BunkerWeb (default) or direct. Asked BEFORE the wizard
        # prompt — the wizard configures the UI as a USE_UI reverse-proxy behind BunkerWeb and
        # needs UI_HOST, so direct mode is incompatible with it and forces it off below.
        if [ "$INSTALL_TYPE" = "full" ] && [ "${SERVICE_UI:-yes}" != "no" ] && [ -z "$UI_REVERSE_PROXY_INPUT" ]; then
            tui_section "🌐 Web UI Exposure"
            _tui_explain "Behind BunkerWeb (recommended): the UI is reverse-proxied through the
WAF on ports 80/443, inherits its protections + TLS, and the setup wizard
runs at https://<your-domain>/setup.
Direct: the UI listens on its own port 7000, bypassing BunkerWeb — the
wizard is disabled, an admin user is created now, and you reach the UI on
its own IP:7000. Use only on a trusted/firewalled network, with HTTPS."
            if tui_yesno "Web UI Exposure" \
                "🌐 Place the Web UI behind BunkerWeb (reverse-proxied)?" "yes"; then
                UI_REVERSE_PROXY_INPUT="yes"
            else
                UI_REVERSE_PROXY_INPUT="no"
            fi
        fi

        # Direct UI is incompatible with the wizard (which puts the UI behind BunkerWeb): force off.
        if [ "$INSTALL_TYPE" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ]; then
            if [ "$ENABLE_WIZARD" = "yes" ]; then
                tui_msgbox "Setup Wizard Disabled" \
                    "Direct Web UI exposure is incompatible with the setup wizard (the wizard configures the UI behind BunkerWeb). The wizard will be disabled and an admin user created now."
            fi
            ENABLE_WIZARD="no"
        fi

        # Direct full-mode UI → choose the listen IP and self-signed HTTPS.
        if [ "$INSTALL_TYPE" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ] && [ "${SERVICE_UI:-yes}" != "no" ]; then
            if [ -z "$UI_LISTEN_ADDR_INPUT" ]; then
                local _ui_default_ip
                _ui_default_ip=$(get_primary_ipv4)
                if [ -z "$_ui_default_ip" ]; then _ui_default_ip="0.0.0.0"; fi
                tui_section "🌐 Web UI Listen Address"
                _tui_explain "IPv4 the Web UI binds to for direct access.
  • <primary IP>  — reachable on your main interface (recommended; firewall it)
  • 0.0.0.0       — every interface (only if firewalled)
  • 127.0.0.1     — local only (reach via SSH tunnel)"
                local _ui_ip_in
                while true; do
                    _ui_ip_in=$(tui_input "Web UI Listen Address" \
                        "IPv4 to bind the Web UI to:" "$_ui_default_ip") || _ui_ip_in="$_ui_default_ip"
                    _ui_ip_in=${_ui_ip_in:-$_ui_default_ip}
                    if validate_ipv4 "$_ui_ip_in"; then
                        UI_LISTEN_ADDR_INPUT="$_ui_ip_in"
                        break
                    fi
                    tui_msgbox "Web UI Listen Address" "Invalid IPv4 address. Try again."
                done
            fi
            if [ -z "$UI_LISTEN_PORT_INPUT" ]; then
                tui_section "🌐 Web UI Listen Port"
                local _ui_port_in
                while true; do
                    _ui_port_in=$(tui_input "Web UI Listen Port" \
                        "TCP port for the Web UI:" "7000") || _ui_port_in="7000"
                    _ui_port_in=${_ui_port_in:-7000}
                    if validate_port "$_ui_port_in"; then
                        UI_LISTEN_PORT_INPUT="$_ui_port_in"
                        break
                    fi
                    tui_msgbox "Web UI Listen Port" "Invalid port (1-65535). Try again."
                done
            fi
            if [ -z "$UI_SELFSIGNED_INPUT" ]; then
                tui_section "🔒 Web UI HTTPS (self-signed)"
                _tui_explain "The UI is exposed directly (not behind BunkerWeb), so protect it with
HTTPS on its own listener using a self-signed certificate (gunicorn-native TLS).

  Cert: /var/lib/bunkerweb/ui-tls/cert.pem
  Key:  /var/lib/bunkerweb/ui-tls/key.pem"
                if tui_yesno "Web UI Self-signed HTTPS" \
                    "🔒 Enable self-signed HTTPS on the Web UI listener?" "yes"; then
                    UI_SELFSIGNED_INPUT="yes"
                else
                    UI_SELFSIGNED_INPUT="no"
                fi
            fi
        fi

        # Ask about setup wizard
        if [ "$INSTALL_TYPE" = "manager" ]; then
            if [ "$ENABLE_WIZARD" = "yes" ]; then
                tui_msgbox "Setup Wizard Not Available" \
                    "Manager installations are not compatible with the setup wizard; it will be disabled. The UI can still be started normally."
            fi
            ENABLE_WIZARD="no"
        elif [ -z "$ENABLE_WIZARD" ]; then
            if [ "$INSTALL_TYPE" = "worker" ] || [ "$INSTALL_TYPE" = "scheduler" ] || [ "$INSTALL_TYPE" = "api" ]; then
                ENABLE_WIZARD="no"
            else
                tui_section "🧙 BunkerWeb Setup Wizard" \
                    "Web-based interface to complete initial configuration and access management."
                _tui_explain "The BunkerWeb setup wizard provides a web-based interface to:
  • Complete initial configuration easily
  • Set up your first protected service
  • Configure SSL/TLS certificates
  • Access the management interface"
                if tui_yesno "BunkerWeb Setup Wizard" \
                    "🧙 Enable the setup wizard?" "yes"; then
                    ENABLE_WIZARD="yes"
                else
                    ENABLE_WIZARD="no"
                fi
            fi
        fi

        if [ "$INSTALL_TYPE" = "manager" ] && [ -z "$SERVICE_UI" ]; then
            tui_section "🖥  Manager Web UI" \
                "Wizard is disabled in manager mode, but the Web UI service can still run."
            if tui_yesno "Manager Web UI" \
                "Start the Web UI service after installation?" "yes"; then
                export SERVICE_UI="yes"
            else
                export SERVICE_UI="no"
            fi
        fi

        # UI admin prompt: wizard ON → default No (wizard collects); wizard OFF → default Yes (otherwise no login).
        # Manager forces wizard OFF earlier → defaults Yes.
        local _ui_admin_eligible="no"
        if [ "$INSTALL_TYPE" = "manager" ] && [ "${SERVICE_UI:-yes}" != "no" ]; then
            _ui_admin_eligible="yes"
        elif [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "ui" || -z "$INSTALL_TYPE" ]]; then
            _ui_admin_eligible="yes"
        fi

        if [ "$_ui_admin_eligible" = "yes" ] && [ -z "$UI_ADMIN_CREATE" ]; then
            tui_section "👤 Web UI Admin User"
            # Long explanation in its own box (gum confirm crops at one term width); keep tui_yesno short.
            local _admin_q _admin_default _admin_body
            if [ "$INSTALL_TYPE" = "manager" ]; then
                _admin_body="The setup wizard is disabled in manager mode.
The installer can create the first admin user now and write
the credentials into /etc/bunkerweb/ui.env.

Note: the Web UI listens on 127.0.0.1:7000 by default —
keep it behind a reverse proxy or SSH tunnel for remote access."
                _admin_q="👤 Create the Web UI admin user now?"
                _admin_default="yes"
            elif [ "$ENABLE_WIZARD" = "yes" ]; then
                _admin_body="The setup wizard is enabled and will collect an admin user
on first boot of the Web UI.

You can also pre-create the admin user here — doing so
SKIPS the wizard's admin step and lands the credentials
directly in /etc/bunkerweb/ui.env."
                _admin_q="👤 Pre-create the Web UI admin user now (skip the wizard's admin step)?"
                _admin_default="no"
            else
                _admin_body="You disabled the setup wizard.
The installer can create the first admin user now and
write the credentials into /etc/bunkerweb/ui.env so the
UI is usable on first boot."
                _admin_q="👤 Create the Web UI admin user now?"
                _admin_default="yes"
            fi
            _tui_explain "$_admin_body"
            if tui_yesno "Web UI Admin User" "$_admin_q" "$_admin_default"; then
                UI_ADMIN_CREATE="yes"
            else
                UI_ADMIN_CREATE="no"
            fi

            if [ "$UI_ADMIN_CREATE" = "yes" ]; then
                if [ -z "$UI_ADMIN_USERNAME_INPUT" ]; then
                    local _admin_user_in
                    while true; do
                        _admin_user_in=$(tui_input "Web UI Admin User" \
                            "Username (letters, digits, '.', '_', '-'; max 64 chars):" "admin") \
                            || _admin_user_in="admin"
                        _admin_user_in=${_admin_user_in:-admin}
                        if validate_ui_admin_username "$_admin_user_in"; then
                            UI_ADMIN_USERNAME_INPUT="$_admin_user_in"
                            break
                        fi
                        tui_msgbox "Web UI Admin User" \
                            "Invalid username. Allowed: letters, digits, '.', '_', '-' (1..64 chars)."
                    done
                fi

                if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
                    local _pw_rc _pw_confirm
                    _tui_explain "Password rules:
  • 8+ characters
  • at least one lowercase, one uppercase, one digit, one special
Leave empty to auto-generate a strong random password."
                    while true; do
                        UI_ADMIN_PASSWORD_INPUT=$(tui_password "Web UI Admin Password" \
                            "🔑 Enter password (or leave empty to auto-generate):")
                        _pw_rc=$?
                        if [ "$_pw_rc" -ne 0 ]; then
                            # ESC/Cancel: don't silently coerce to auto-generate; ask explicitly.
                            UI_ADMIN_PASSWORD_INPUT=""
                            if tui_yesno "Web UI Admin Password" \
                                "Cancel password entry and auto-generate a random one instead?" "yes"; then
                                break
                            fi
                            continue
                        fi
                        if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
                            # Empty → auto-generate.
                            break
                        fi
                        if ! validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT"; then
                            tui_msgbox "Web UI Admin Password" \
                                "Password does not meet the rules. Try again, or leave empty to auto-generate."
                            UI_ADMIN_PASSWORD_INPUT=""
                            continue
                        fi
                        _pw_confirm=$(tui_password "Web UI Admin Password (confirm)" \
                            "Re-type the password:") || _pw_confirm=""
                        if [ "$UI_ADMIN_PASSWORD_INPUT" != "$_pw_confirm" ]; then
                            tui_msgbox "Web UI Admin Password" \
                                "Passwords don't match. Try again."
                            UI_ADMIN_PASSWORD_INPUT=""
                            continue
                        fi
                        break
                    done
                fi
            fi
        fi

        # Manager-mode UI hardening: opt-in self-signed HTTPS.
        if [ "$INSTALL_TYPE" = "manager" ] && [ "${SERVICE_UI:-yes}" != "no" ] && [ -z "$UI_SELFSIGNED_INPUT" ]; then
            tui_section "🔒 Manager Web UI HTTPS (self-signed)"
            _tui_explain "Enable HTTPS on the local Web UI listener with a self-signed certificate.
This is gunicorn-native TLS — no BunkerWeb in front needed.

  Cert: /var/lib/bunkerweb/ui-tls/cert.pem
  Key:  /var/lib/bunkerweb/ui-tls/key.pem
  CN:   \$(hostname -f)
  Validity: 365 days   RSA 2048"
            if tui_yesno "Web UI Self-signed HTTPS" \
                "🔒 Enable self-signed HTTPS on the Web UI listener?" "yes"; then
                UI_SELFSIGNED_INPUT="yes"
            else
                UI_SELFSIGNED_INPUT="no"
            fi
        fi

        # Ask about CrowdSec installation
        if [[ "$INSTALL_TYPE" != "worker" && "$INSTALL_TYPE" != "scheduler" && "$INSTALL_TYPE" != "ui" && "$INSTALL_TYPE" != "manager" && "$INSTALL_TYPE" != "api" ]]; then
            if [ -z "$CROWDSEC_INSTALL" ] || [ "$CROWDSEC_INSTALL" = "no" ]; then
                tui_section "🦙 CrowdSec Intrusion Prevention"
                _tui_explain "CrowdSec is a community-powered, open-source intrusion prevention
engine that analyses logs in real time to detect, block, and share
intelligence on malicious IPs. It integrates with BunkerWeb for
automated threat remediation."
                if tui_yesno "CrowdSec" \
                    "🦙 Install and configure CrowdSec?" "yes"; then
                    CROWDSEC_INSTALL="yes"
                else
                    CROWDSEC_INSTALL="no"
                fi
            fi
        else
            # N/A for manager/worker/scheduler/ui-only/api-only.
            CROWDSEC_INSTALL="no"
        fi

        # API service prompt (skipped for worker/scheduler/ui-only/api-only).
        if [[ "$INSTALL_TYPE" != "worker" && "$INSTALL_TYPE" != "scheduler" && "$INSTALL_TYPE" != "ui" && "$INSTALL_TYPE" != "api" ]] && [ -z "$SERVICE_API" ]; then
            tui_section "🧩 BunkerWeb API Service"
            _tui_explain "The BunkerWeb API provides a programmatic interface (FastAPI) to
manage instances, perform actions (reload/stop), and integrate with
external systems. Optional, disabled by default on Linux."
            if tui_yesno "BunkerWeb API Service" \
                "🧩 Enable the API service?" "no"; then
                SERVICE_API=yes
            else
                SERVICE_API=no
            fi
        elif [[ "$INSTALL_TYPE" = "worker" || "$INSTALL_TYPE" = "scheduler" || "$INSTALL_TYPE" = "ui" || "$INSTALL_TYPE" = "api" ]]; then
            SERVICE_API=no
        fi

        # API listen address/port — when the bunkerweb-api service runs (full + API, or --api-only),
        # let the operator bind it. Defaults 127.0.0.1:8888 (local; behind BunkerWeb / SSH tunnel).
        if { [ "$INSTALL_TYPE" = "full" ] && [ "${SERVICE_API:-no}" = "yes" ]; } || [ "$INSTALL_TYPE" = "api" ]; then
            if [ -z "$API_LISTEN_ADDR_INPUT" ]; then
                tui_section "🔌 API Listen Address"
                _tui_explain "IPv4 the bunkerweb-api (FastAPI) service binds to.
  • 127.0.0.1            — local only (default; reach via SSH tunnel or a BunkerWeb reverse_proxy)
  • <primary IP> / 0.0.0.0 — expose directly (firewall the port if you do)"
                local _api_ip_in
                while true; do
                    _api_ip_in=$(tui_input "API Listen Address" \
                        "IPv4 to bind the API to:" "127.0.0.1") || _api_ip_in="127.0.0.1"
                    _api_ip_in=${_api_ip_in:-127.0.0.1}
                    if validate_ipv4 "$_api_ip_in"; then
                        API_LISTEN_ADDR_INPUT="$_api_ip_in"
                        break
                    fi
                    tui_msgbox "API Listen Address" "Invalid IPv4 address. Try again."
                done
            fi
            if [ -z "$API_LISTEN_PORT_INPUT" ]; then
                tui_section "🔌 API Listen Port"
                local _api_port_in
                while true; do
                    _api_port_in=$(tui_input "API Listen Port" \
                        "TCP port for the API:" "8888") || _api_port_in="8888"
                    _api_port_in=${_api_port_in:-8888}
                    if validate_port "$_api_port_in"; then
                        API_LISTEN_PORT_INPUT="$_api_port_in"
                        break
                    fi
                    tui_msgbox "API Listen Port" "Invalid port (1-65535). Try again."
                done
            fi
        fi

        # AppSec — only if CrowdSec is chosen.
        if [ "$CROWDSEC_INSTALL" = "yes" ]; then
            tui_section "🛡️ CrowdSec Application Security (AppSec)"
            _tui_explain "The CrowdSec Application Security Component (AppSec) adds advanced
application security, turning CrowdSec into a full WAF. Optional,
installs alongside CrowdSec, and integrates seamlessly with the engine."
            if tui_yesno "CrowdSec AppSec" \
                "🛡️  Install and configure the AppSec Component?" "yes"; then
                CROWDSEC_APPSEC_INSTALL="yes"
            else
                CROWDSEC_APPSEC_INSTALL="no"
            fi
        fi

        # Ask about Redis configuration
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || -z "$INSTALL_TYPE" ]]; then
            if [ -z "$REDIS_INSTALL" ] || [ "$REDIS_INSTALL" = "no" ]; then
                tui_section "🧠 Redis (HA persistence + worker sync)"
                _tui_explain "Redis/Valkey makes BunkerWeb production-ready:
  • Persists metrics and bans across restarts
  • Synchronises bans/reports between workers in HA setups
  • Stores UI session data so users survive a UI restart

Without Redis this state is lost on restart and not shared between
instances. For HA, Redis Sentinel can also be used for automatic
failover. You can install Redis locally or point to an existing server."
                if tui_yesno "Redis Integration" \
                    "🧠 Enable Redis integration?" "no"; then
                    REDIS_INSTALL="yes"
                else
                    REDIS_INSTALL="no"
                fi
            fi

            if [ "$REDIS_INSTALL" = "yes" ]; then
                tui_section "🗄️  Redis Instance"
                if tui_yesno "Redis Instance" \
                    "Install Redis locally on this host?\n(Choose No to connect to an existing Redis server.)" "yes"; then
                    REDIS_INSTALL="yes"
                else
                    REDIS_INSTALL="no"
                fi

                # Local install: pick redis or valkey (wire-compatible).
                if [ "$REDIS_INSTALL" = "yes" ] && [ -z "$REDIS_FLAVOR" ]; then
                    tui_section "🔀 Server: Redis or Valkey"
                    REDIS_FLAVOR=$(tui_menu "Redis or Valkey" \
"Both speak the same wire protocol — BunkerWeb works with either.
If the chosen package is missing from your distro repos, the installer \
will warn and fall back to the other one." \
                        "redis" \
                        "redis"  "redis  (widest distro coverage; default)" \
                        "valkey" "valkey (open-source fork under the Linux Foundation)") || REDIS_FLAVOR="redis"
                fi

                # Manager: pick Redis bind interface for workers; full stack stays on 127.0.0.1.
                if [ "$REDIS_INSTALL" = "yes" ] && [ "$INSTALL_TYPE" = "manager" ] && [ -z "$REDIS_BIND_INPUT" ]; then
                    tui_section "🌐 Redis Bind Address"
                    REDIS_BIND_INPUT=$(tui_input "Redis Bind Address" \
"Workers connect to this Redis from the network.
  • 0.0.0.0     — accept on every interface (HA default; needs firewall + password)
  • 10.x.y.z    — pin to a specific private interface (recommended for VPC/LAN)
  • 127.0.0.1   — local only; workers will NOT reach it" \
                        "0.0.0.0") || REDIS_BIND_INPUT="0.0.0.0"
                    REDIS_BIND_INPUT=${REDIS_BIND_INPUT:-0.0.0.0}

                    if [ "$REDIS_BIND_INPUT" = "0.0.0.0" ]; then
                        print_warning "Redis will accept connections from every network interface."
                        print_warning "Strongly recommended: firewall port 6379 to your worker subnet, and set a Redis password."
                    fi

                fi

                # Local Redis password (REQUIREPASS): opt-in gate, then a
                # DB/UI-style prompt — type a password or leave empty to
                # auto-generate. Runs for every local install (full + manager).
                if [ "$REDIS_INSTALL" = "yes" ] && [ "$REDIS_AUTOPASS" != "no" ] && [ -z "$REDIS_REQUIREPASS_LOCAL" ]; then
                    tui_section "🔑 Redis Password"
                    local _redis_flavor_label="${REDIS_FLAVOR:-redis}"
                    local _redis_pw_default="yes"
                    # Loopback-only Redis is unreachable from the network → password optional.
                    [ "${REDIS_BIND_INPUT:-127.0.0.1}" = "127.0.0.1" ] && _redis_pw_default="no"
                    _tui_explain "Protecting ${_redis_flavor_label} with a password (REQUIREPASS) is
strongly recommended whenever it is reachable from the network.
Leave the password empty to auto-generate a strong random one
(printed at the end of install)."
                    if tui_yesno "Redis Password" \
                        "🔑 Protect the local ${_redis_flavor_label} server with a password?" "$_redis_pw_default"; then
                        REDIS_AUTOPASS="yes"
                        local _redis_pw_rc _redis_pw_confirm
                        while true; do
                            REDIS_REQUIREPASS_LOCAL=$(tui_password "Redis Password" \
                                "🔑 Enter password (or leave empty to auto-generate):")
                            _redis_pw_rc=$?
                            if [ "$_redis_pw_rc" -ne 0 ]; then
                                # ESC/Cancel: don't silently coerce; ask explicitly.
                                REDIS_REQUIREPASS_LOCAL=""
                                if tui_yesno "Redis Password" \
                                    "Cancel password entry and auto-generate a random one instead?" "yes"; then
                                    break
                                fi
                                continue
                            fi
                            if [ -z "$REDIS_REQUIREPASS_LOCAL" ]; then
                                # Empty → auto-generate after the loop.
                                break
                            fi
                            if ! validate_redis_password "$REDIS_REQUIREPASS_LOCAL"; then
                                tui_msgbox "Redis Password" \
                                    "Password must be 8+ characters with no whitespace, quotes, backslash, backtick or '#'. Try again, or leave empty to auto-generate."
                                REDIS_REQUIREPASS_LOCAL=""
                                continue
                            fi
                            _redis_pw_confirm=$(tui_password "Redis Password (confirm)" \
                                "Re-type the password:") || _redis_pw_confirm=""
                            if [ "$REDIS_REQUIREPASS_LOCAL" != "$_redis_pw_confirm" ]; then
                                tui_msgbox "Redis Password" "Passwords don't match. Try again."
                                REDIS_REQUIREPASS_LOCAL=""
                                continue
                            fi
                            break
                        done
                        # Empty after the loop → auto-generate now (works for loopback too).
                        if [ -z "$REDIS_REQUIREPASS_LOCAL" ]; then
                            REDIS_REQUIREPASS_LOCAL=$(generate_secret 32) || secret_generation_failed
                            REDIS_PASSWORD_GENERATED="$REDIS_REQUIREPASS_LOCAL"
                        fi
                    else
                        REDIS_AUTOPASS="no"
                    fi
                fi

                # Memory cap (manager + full-stack). Default noeviction rejects writes when full;
                # bounded + volatile-lru evicts transient WAF counters, preserves bans/sessions.
                if [ "$REDIS_INSTALL" = "yes" ] && [ -z "$REDIS_MAXMEMORY_MB" ]; then
                    # Human-readable flavor label.
                    local _flavor_label
                    case "${REDIS_FLAVOR:-redis}" in
                        valkey) _flavor_label="Valkey" ;;
                        redis|*) _flavor_label="Redis" ;;
                    esac
                    tui_section "🧠 ${_flavor_label} Memory Cap"
                    local _mem_choice
                    _mem_choice=$(tui_menu "${_flavor_label} Memory Cap" \
"Without a cap, ${_flavor_label} grows until the kernel OOM-kills it.
The installer will apply maxmemory-policy=volatile-lru — evicts the least-recently-used \
keys with TTL first, preserving permanent bans and active sessions." \
                        "256" \
                        "128"        "128 MB    — small/dev VMs (≤ 2 GB RAM)" \
                        "256"        "256 MB    — recommended for most installs (4–8 GB)" \
                        "512"        "512 MB    — high-traffic / dedicated nodes (8 GB+)" \
                        "custom"     "Custom    — enter your own value in MB" \
                        "unlimited"  "Unlimited — keep distro defaults (NOT recommended)") \
                        || _mem_choice="256"
                    case "$_mem_choice" in
                        128|256|512) REDIS_MAXMEMORY_MB="$_mem_choice" ;;
                        custom)
                            while true; do
                                local _custom_mb
                                _custom_mb=$(tui_input "${_flavor_label} Memory Cap" \
                                    "Memory cap in MB (e.g. 1024):" "1024") || _custom_mb=""
                                if [[ "$_custom_mb" =~ ^[1-9][0-9]*$ ]]; then
                                    REDIS_MAXMEMORY_MB="$_custom_mb"
                                    break
                                fi
                                tui_msgbox "${_flavor_label} Memory Cap" \
                                    "Please enter a positive integer (MB)."
                            done
                            ;;
                        unlimited)
                            REDIS_MAXMEMORY_MB="0"
                            print_warning "Skipping memory cap — ${_flavor_label} may consume all system RAM under load."
                            ;;
                    esac
                fi

                if [ "$REDIS_INSTALL" = "no" ]; then
                    tui_section "✍️  Existing Redis Configuration" \
                        "Provide connection details for your existing Redis server."
                    REDIS_HOST_INPUT=$(tui_input "Existing Redis — Host" "Redis host:" "127.0.0.1") || REDIS_HOST_INPUT=""
                    REDIS_HOST_INPUT=${REDIS_HOST_INPUT:-127.0.0.1}
                    REDIS_PORT_INPUT=$(tui_input "Existing Redis — Port" "Redis port:" "6379") || REDIS_PORT_INPUT=""
                    REDIS_PORT_INPUT=${REDIS_PORT_INPUT:-6379}
                    REDIS_DATABASE_INPUT=$(tui_input "Existing Redis — Database" "Redis database number:" "0") || REDIS_DATABASE_INPUT=""
                    REDIS_DATABASE_INPUT=${REDIS_DATABASE_INPUT:-0}
                    REDIS_USERNAME_INPUT=$(tui_input "Existing Redis — Username" "Redis username (optional):" "") || REDIS_USERNAME_INPUT=""
                    # Distinguish ESC/Cancel from "no password" — accidental cancel must not silently empty REQUIREPASS.
                    while true; do
                        local _redis_pw_rc
                        REDIS_PASSWORD_INPUT=$(tui_password "Existing Redis — Password" \
                            "Redis password (leave empty if the server requires none):")
                        _redis_pw_rc=$?
                        if [ "$_redis_pw_rc" -ne 0 ]; then
                            REDIS_PASSWORD_INPUT=""
                            if tui_yesno "Existing Redis — Password" \
                                "Connect to the Redis server WITHOUT a password?" "no"; then
                                break
                            fi
                            continue
                        fi
                        break
                    done
                    if tui_yesno "Existing Redis — SSL" "Use SSL/TLS for Redis connection?" "no"; then
                        REDIS_SSL_INPUT="yes"
                    else
                        REDIS_SSL_INPUT="no"
                    fi
                    if [ "$REDIS_SSL_INPUT" = "yes" ]; then
                        if tui_yesno "Existing Redis — SSL Verify" \
                            "Verify Redis SSL certificate?" "yes"; then
                            REDIS_SSL_VERIFY_INPUT="yes"
                        else
                            REDIS_SSL_VERIFY_INPUT="no"
                        fi
                    fi
                fi
            fi
        else
            # Redis: full/manager only.
            REDIS_INSTALL="no"
        fi

        # Database auto-install (full + manager).
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || -z "$INSTALL_TYPE" ]]; then
            if [ -z "$DB_INSTALL" ]; then
                tui_section "🗄️  Database"
                DB_INSTALL=$(tui_menu "Database" \
"BunkerWeb stores configuration, services and jobs in a database.
SQLite is safe for single-node trials but not recommended for HA \
or any setup with more than one BunkerWeb instance.
Pick \"external\" to plug BunkerWeb into a remote database you already operate." \
                    "mariadb" \
                    "mariadb"    "MariaDB (local, recommended)" \
                    "postgresql" "PostgreSQL (local)" \
                    "external"   "Connect to an existing external database" \
                    "none"       "Skip (keep SQLite or set DATABASE_URI manually later)") \
                    || DB_INSTALL="mariadb"
            fi

            if [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ]; then
                local _db_answer
                tui_section "✍️  Database Configuration"
                while true; do
                    _db_answer=$(tui_input "Database — Name" \
                        "Database name (letters, digits, underscore; starts with letter or _):" \
                        "$DB_NAME_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_NAME_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_NAME_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "Database — Name" "Invalid identifier. Use letters/digits/underscore only (max 63 chars)."
                done
                while true; do
                    _db_answer=$(tui_input "Database — User" \
                        "Database user (letters, digits, underscore; starts with letter or _):" \
                        "$DB_USER_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_USER_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_USER_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "Database — User" "Invalid identifier. Use letters/digits/underscore only (max 63 chars)."
                done
                if [ -z "$DB_PASSWORD_INPUT" ]; then
                    # Same UX as UI admin: empty → auto-gen, else validate + confirm.
                    local _db_pw_rc _db_pw_confirm
                    _tui_explain "Database password rules:
  • 8+ characters
  • no quotes (' or \")
  • no backslash (\\)
  • no backtick (\`)
Leave empty to auto-generate a strong random password (printed at
the end of install)."
                    while true; do
                        DB_PASSWORD_INPUT=$(tui_password "Database — Password" \
                            "🔑 Enter password (or leave empty to auto-generate):")
                        _db_pw_rc=$?
                        if [ "$_db_pw_rc" -ne 0 ]; then
                            # ESC/Cancel: ask explicitly (same as admin prompt).
                            DB_PASSWORD_INPUT=""
                            if tui_yesno "Database — Password" \
                                "Cancel password entry and auto-generate a random one instead?" "yes"; then
                                break
                            fi
                            continue
                        fi
                        if [ -z "$DB_PASSWORD_INPUT" ]; then
                            # Empty → auto-gen in install_mariadb/install_postgresql.
                            break
                        fi
                        if ! validate_db_password "$DB_PASSWORD_INPUT"; then
                            tui_msgbox "Database — Password" \
                                "Password does not meet the rules. Try again, or leave empty to auto-generate."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        _db_pw_confirm=$(tui_password "Database — Password (confirm)" \
                            "Re-type the password:") || _db_pw_confirm=""
                        if [ "$DB_PASSWORD_INPUT" != "$_db_pw_confirm" ]; then
                            tui_msgbox "Database — Password" "Passwords don't match. Try again."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        break
                    done
                fi
            elif [ "$DB_INSTALL" = "external" ]; then
                tui_section "🌐 External Database"
                if [ -z "$DB_EXTERNAL_ENGINE" ]; then
                    DB_EXTERNAL_ENGINE=$(tui_menu "External Database — Engine" \
"Pick the engine that matches your existing server.
BunkerWeb supports MariaDB, MySQL and PostgreSQL." \
                        "mariadb" \
                        "mariadb"    "MariaDB (mariadb+pymysql)" \
                        "mysql"      "MySQL (mysql+pymysql)" \
                        "postgresql" "PostgreSQL (postgresql+psycopg)") \
                        || DB_EXTERNAL_ENGINE="mariadb"
                fi

                local _db_answer
                while true; do
                    _db_answer=$(tui_input "External Database — Host" \
                        "Database host (FQDN or IP):" "${DB_HOST_INPUT:-127.0.0.1}") || _db_answer=""
                    _db_answer=${_db_answer:-${DB_HOST_INPUT:-127.0.0.1}}
                    if validate_db_host "$_db_answer"; then
                        DB_HOST_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "External Database — Host" \
                        "Invalid hostname. Allowed: letters, digits, dot, hyphen, colon (IPv6), square brackets."
                done

                local _default_port
                _default_port=$(default_db_port "$DB_EXTERNAL_ENGINE")
                _db_answer=$(tui_input "External Database — Port" \
                    "Database port:" "${DB_PORT_INPUT:-$_default_port}") || _db_answer=""
                DB_PORT_INPUT=${_db_answer:-${DB_PORT_INPUT:-$_default_port}}
                if ! [[ "$DB_PORT_INPUT" =~ ^[1-9][0-9]{0,4}$ ]] || [ "$DB_PORT_INPUT" -gt 65535 ]; then
                    print_warning "Invalid port '${DB_PORT_INPUT}', falling back to default ${_default_port}."
                    DB_PORT_INPUT="$_default_port"
                fi

                while true; do
                    _db_answer=$(tui_input "External Database — Name" \
                        "Database name (must already exist):" "$DB_NAME_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_NAME_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_NAME_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "External Database — Name" \
                        "Invalid identifier. Letters/digits/underscore only (starts with letter or _, max 63 chars)."
                done

                while true; do
                    _db_answer=$(tui_input "External Database — User" \
                        "Database user (must have privileges on the database above):" "$DB_USER_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_USER_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_USER_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "External Database — User" \
                        "Invalid identifier. Letters/digits/underscore only (starts with letter or _, max 63 chars)."
                done

                if [ -z "$DB_PASSWORD_INPUT" ]; then
                    local _db_pw_confirm _db_pw_rc
                    _tui_explain "Password for the database user above.

Rules:
  • 8+ characters
  • no quotes (' or \")
  • no backslash (\\)
  • no backtick (\`)"
                    while true; do
                        DB_PASSWORD_INPUT=$(tui_password "External Database — Password" \
                            "🔑 Enter the database password:")
                        _db_pw_rc=$?
                        if [ "$_db_pw_rc" -ne 0 ]; then
                            DB_PASSWORD_INPUT=""
                            tui_msgbox "External Database — Password" \
                                "A password is required for an external database."
                            continue
                        fi
                        if ! validate_db_password "$DB_PASSWORD_INPUT"; then
                            tui_msgbox "External Database — Password" \
                                "Password does not meet the rules. Try again."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        _db_pw_confirm=$(tui_password "External Database — Password (confirm)" \
                            "Re-type the password:") || _db_pw_confirm=""
                        if [ "$DB_PASSWORD_INPUT" != "$_db_pw_confirm" ]; then
                            tui_msgbox "External Database — Password" \
                                "Passwords don't match. Try again."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        break
                    done
                fi

                if [ -z "$DB_SSL_INPUT" ]; then
                    if tui_yesno "External Database — SSL" \
                        "Use SSL/TLS for the database connection?" "no"; then
                        DB_SSL_INPUT="yes"
                    else
                        DB_SSL_INPUT="no"
                    fi
                fi
                if [ "$DB_SSL_INPUT" = "yes" ] && [ -z "$DB_SSL_VERIFY_INPUT" ]; then
                    if tui_yesno "External Database — SSL Verify" \
                        "Verify the database server certificate?" "yes"; then
                        DB_SSL_VERIFY_INPUT="yes"
                    else
                        DB_SSL_VERIFY_INPUT="no"
                    fi
                fi
            fi
        else
            DB_INSTALL="none"
        fi

        present_configuration_summary
    fi
}
