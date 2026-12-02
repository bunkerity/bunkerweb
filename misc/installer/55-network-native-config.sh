# Loose 4-octet IPv4 shape check (does NOT range-check 0-255 — matches the prior
# inline `=~` guards exactly). Used to filter parsed `ip`/`hostname` output.
_looks_like_ipv4() {
    [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]
}

# Private (RFC1918) IPv4 check.
is_private_ipv4() {
    local ip="$1"
    local o1 o2 _o3 _o4

    if [[ ! $ip =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
        return 1
    fi

    IFS='.' read -r o1 o2 _o3 _o4 <<< "$ip"

    if [ "$o1" -eq 10 ]; then
        return 0
    elif [ "$o1" -eq 172 ] && [ "$o2" -ge 16 ] && [ "$o2" -le 31 ]; then
        return 0
    elif [ "$o1" -eq 192 ] && [ "$o2" -eq 168 ]; then
        return 0
    fi

    return 1
}

# Reject 127.0.0.0/8 + 169.254.0.0/16 — last-resort filter for cloud public-IPv4 pickup.
is_loopback_or_link_local_ipv4() {
    local ip="$1"
    local o1 o2 _o3 _o4

    if [[ ! $ip =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
        return 1
    fi

    IFS='.' read -r o1 o2 _o3 _o4 <<< "$ip"

    if [ "$o1" -eq 127 ]; then
        return 0
    elif [ "$o1" -eq 169 ] && [ "$o2" -eq 254 ]; then
        return 0
    fi

    return 1
}

# Split "$1" on whitespace into the array named "$2". Unlike `for w in $x`, never glob-expands.
_split_words() {
    local -n __words="$2"
    local IFS=$' \t\n'
    read -rd '' -a __words <<< "$1" || true
}

# First IPv4 from a whitespace-separated list.
extract_first_ipv4() {
    local token
    local -a tokens

    _split_words "$1" tokens
    for token in "${tokens[@]}"; do
        if [[ $token =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
            echo "$token"
            return 0
        fi
    done

    # Always return 0 — caller detects empty stdout. Non-zero would kill the script under `set -e`.
    echo ""
    return 0
}

# Valid IPv4 dotted-quad with octets 0-255 (accepts 0.0.0.0 and 127.0.0.1). 0 = ok, 1 = invalid.
validate_ipv4() {
    local ip="$1" p
    [[ "$ip" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || return 1
    local IFS=.
    for p in $ip; do
        if [ "$((10#$p))" -gt 255 ]; then
            return 1
        fi
    done
    return 0
}

# Valid TCP port 1-65535 (base-10, tolerates leading zeros). 0 = ok, 1 = invalid.
validate_port() {
    local p="$1"
    [[ "$p" =~ ^[0-9]+$ ]] || return 1
    local n=$((10#$p))
    [ "$n" -ge 1 ] && [ "$n" -le 65535 ]
}

# Prompt for a local IPv4. 0 = set, 1 = cancel (caller decides if fatal).
prompt_for_local_ipv4() {
    local -n __target_var="$1"
    local answer=""
    local ip=""

    while true; do
        if ! answer=$(tui_input "Local IPv4 Address" \
            "Enter the local IPv4 address to use:" ""); then
            return 1
        fi
        ip=$(extract_first_ipv4 "$answer")
        if [ -n "$ip" ]; then
            __target_var="$ip"
            return 0
        fi
        tui_msgbox "Local IPv4 Address" "Invalid IPv4 address. Please try again."
    done
}

# Primary IPv4 from local routing/interface info — no external queries.
get_primary_ipv4() {
    local primary_ip=""
    local route_output=""
    local host_output=""
    local addr_output=""
    local prev=""
    local token=""
    local -a tokens
    local line=""
    local candidate=""
    local iface=""
    local have_ip=no
    command -v ip >/dev/null 2>&1 && have_ip=yes

    # Ask the kernel for the source addr it'd use to reach TEST-NET-1 (RFC 5737, 192.0.2.0/24, reserved).
    # Pure routing lookup — no packet sent. Honours policy routing/VRFs.
    if [ "$have_ip" = yes ]; then
        route_output=$(ip -4 route get 192.0.2.1 2>/dev/null || true)
        if [ -n "$route_output" ]; then
            prev=""
            _split_words "$route_output" tokens
            for token in "${tokens[@]}"; do
                if [ "$prev" = "src" ]; then
                    candidate="$token"
                    if _looks_like_ipv4 "$candidate" && ! is_loopback_or_link_local_ipv4 "$candidate"; then
                        echo "$candidate"
                        return 0
                    fi
                fi
                prev="$token"
            done
        fi
    fi

    if [ "$have_ip" = yes ]; then
        route_output=$(ip -4 route show default 2>/dev/null || true)
        if [ -z "$route_output" ]; then
            route_output=$(ip route show default 2>/dev/null || true)
        fi
        if [ -n "$route_output" ]; then
            prev=""
            _split_words "$route_output" tokens
            for token in "${tokens[@]}"; do
                if [ "$prev" = "src" ]; then
                    candidate="$token"
                    if is_private_ipv4 "$candidate"; then
                        primary_ip="$candidate"
                        break
                    fi
                fi
                prev="$token"
            done
        fi
    fi

    # `hostname -I` carries no interface names, so it cannot skip bridges: only without `ip`.
    if [ -z "$primary_ip" ] && [ "$have_ip" = no ] && command -v hostname >/dev/null 2>&1; then
        host_output=$(hostname -I 2>/dev/null || true)
        if [ -n "$host_output" ]; then
            _split_words "$host_output" tokens
            for token in "${tokens[@]}"; do
                if _looks_like_ipv4 "$token" && is_private_ipv4 "$token"; then
                    primary_ip="$token"
                    break
                fi
            done
        fi
    fi

    if [ -z "$primary_ip" ] && [ "$have_ip" = yes ]; then
        addr_output=$(ip -4 addr show scope global 2>/dev/null || true)
        if [ -n "$addr_output" ]; then
            while IFS= read -r line; do
                case "$line" in
                    *inet\ *)
                        iface=${line##* }
                        line=${line#*inet }
                        candidate=${line%%/*}
                        if _looks_like_ipv4 "$candidate" && is_private_ipv4 "$candidate" && ! is_virtual_interface "$iface"; then
                            primary_ip="$candidate"
                            break
                        fi
                        ;;
                esac
            done <<< "$addr_output"
        fi
    fi

    # Fallback: no RFC1918 — accept any non-loopback/non-link-local (cloud public-only VMs).
    if [ -z "$primary_ip" ] && [ "$have_ip" = yes ]; then
        prev=""
        route_output=$(ip -4 route show default 2>/dev/null || true)
        if [ -z "$route_output" ]; then
            route_output=$(ip route show default 2>/dev/null || true)
        fi
        if [ -n "$route_output" ]; then
            _split_words "$route_output" tokens
            for token in "${tokens[@]}"; do
                if [ "$prev" = "src" ]; then
                    candidate="$token"
                    if _looks_like_ipv4 "$candidate" && ! is_loopback_or_link_local_ipv4 "$candidate"; then
                        primary_ip="$candidate"
                        break
                    fi
                fi
                prev="$token"
            done
        fi

        if [ -z "$primary_ip" ]; then
            addr_output=$(ip -4 addr show scope global 2>/dev/null || true)
            if [ -n "$addr_output" ]; then
                while IFS= read -r line; do
                    case "$line" in
                        *inet\ *)
                            iface=${line##* }
                            line=${line#*inet }
                            candidate=${line%%/*}
                            if _looks_like_ipv4 "$candidate" && ! is_loopback_or_link_local_ipv4 "$candidate" && ! is_virtual_interface "$iface"; then
                                primary_ip="$candidate"
                                break
                            fi
                            ;;
                    esac
                done <<< "$addr_output"
            fi
        fi
    fi

    if [ -z "$primary_ip" ] && [ "$have_ip" = no ] && command -v hostname >/dev/null 2>&1; then
        host_output=$(hostname -I 2>/dev/null || true)
        if [ -n "$host_output" ]; then
            _split_words "$host_output" tokens
            for token in "${tokens[@]}"; do
                if _looks_like_ipv4 "$token" && ! is_loopback_or_link_local_ipv4 "$token"; then
                    primary_ip="$token"
                    break
                fi
            done
        fi
    fi

    echo "$primary_ip"
}

# Container and virtual bridge interfaces: no client reaches the host through them, so get_primary_ipv4's
# fallbacks skip them.
is_virtual_interface() {
    case "$1" in
        docker*|br-*|veth*|virbr*|cni*|flannel*|cali*|vxlan*|podman*|lxdbr*|incusbr*|lxc*|kube-ipvs*|kube-bridge*|cilium_*|tunl*|weave*|nodelocaldns*|vmnet*|vboxnet*) return 0 ;;
    esac
    return 1
}

# Static note under the summary URLs: which address they use and what to do when it is the wrong one.
# Fresh first install only. Silent with --server-ip, after an upgrade, on a Docker reconfiguration and on the
# native "already installed, show status" screen (INSTALLED_VERSION is set only by check_existing_installation,
# which neither a fresh nor a resumed install reaches with a VERSION file). Call after resolve_display_server_ip.
print_server_ip_note() {
    [ -z "${SERVER_IP_INPUT:-}" ] || return 0
    [ "${UPGRADE_SCENARIO:-no}" != "yes" ] || return 0
    [ "${DOCKER_RECONFIGURATION:-no}" != "yes" ] || return 0
    [ -z "${INSTALLED_VERSION:-}" ] || return 0
    echo
    if [ -n "${RESOLVED_SERVER_IP:-}" ]; then
        echo "  ℹ️  These URLs use ${RESOLVED_SERVER_IP}. If clients reach this server through another address (NAT, several interfaces),"
        echo "     use that one, or rerun the installer with --server-ip <address>."
    else
        echo "  ℹ️  Replace your-server-ip with the address clients use to reach this server,"
        echo "     or rerun the installer with --server-ip <address>."
    fi
}

# Decide IP for post-install "Next steps" URLs. Never prompts. Precedence:
#   1. --server-ip / $SERVER_IP_INPUT (IPv4, else FQDN)
#   2. Kernel primary IPv4 (empty → callers print a placeholder)
# Output in $RESOLVED_SERVER_IP.
resolve_display_server_ip() {
    RESOLVED_SERVER_IP=""

    local provided raw_input="${SERVER_IP_INPUT:-}"
    provided=$(extract_first_ipv4 "$raw_input")
    if [ -n "$provided" ]; then
        RESOLVED_SERVER_IP="$provided"
        return 0
    fi
    # Non-IPv4 input (e.g. FQDN) — accept after trim when it looks like a host name.
    if [ -n "$raw_input" ]; then
        local _trimmed="${raw_input#"${raw_input%%[![:space:]]*}"}"
        _trimmed="${_trimmed%"${_trimmed##*[![:space:]]}"}"
        if [[ $_trimmed =~ ^[A-Za-z0-9.-]{1,253}$ ]]; then
            RESOLVED_SERVER_IP="$_trimmed"
            return 0
        fi
        # The value stays out of the message: print_warning runs `echo -e`, which would act on escapes in it.
        print_warning "--server-ip / SERVER_IP_INPUT is not a valid IPv4 address or host name (1-253 characters of A-Z a-z 0-9 . -); using auto-detection."
    fi

    RESOLVED_SERVER_IP=$(get_primary_ipv4)
    return 0
}

should_apply_redis_config() {
    if [ "$REDIS_INSTALL" = "yes" ] || [ -n "$REDIS_HOST_INPUT" ] || [ -n "$REDIS_PORT_INPUT" ] || [ -n "$REDIS_DATABASE_INPUT" ] || [ -n "$REDIS_USERNAME_INPUT" ] || [ -n "$REDIS_PASSWORD_INPUT" ] || [ -n "$REDIS_SSL_INPUT" ] || [ -n "$REDIS_SSL_VERIFY_INPUT" ]; then
        return 0
    fi
    return 1
}

apply_redis_config() {
    local config_file="$1"
    local redis_host="${REDIS_HOST_INPUT:-}"
    local redis_port="${REDIS_PORT_INPUT:-6379}"
    local redis_db="${REDIS_DATABASE_INPUT:-0}"

    if [ -z "$redis_host" ]; then
        redis_host="127.0.0.1"
    fi

    set_config_kv "$config_file" "USE_REDIS" "yes"
    set_config_kv "$config_file" "REDIS_HOST" "$redis_host"
    set_config_kv "$config_file" "REDIS_PORT" "$redis_port"
    set_config_kv "$config_file" "REDIS_DATABASE" "$redis_db"
    if [ -n "$REDIS_USERNAME_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_USERNAME" "$REDIS_USERNAME_INPUT"
    fi
    if [ -n "$REDIS_PASSWORD_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_PASSWORD" "$REDIS_PASSWORD_INPUT"
    fi
    if [ -n "$REDIS_SSL_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_SSL" "$REDIS_SSL_INPUT"
    fi
    if [ -n "$REDIS_SSL_VERIFY_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_SSL_VERIFY" "$REDIS_SSL_VERIFY_INPUT"
    fi
}

should_apply_crowdsec_config() {
    if [ "$CROWDSEC_INSTALL" = "yes" ]; then
        return 0
    fi
    return 1
}

apply_crowdsec_config() {
    local config_file="$1"

    set_config_kv "$config_file" "USE_CROWDSEC" "yes"
    set_config_kv "$config_file" "CROWDSEC_API" "http://127.0.0.1:8080"
    if [ -n "$CROWDSEC_API_KEY" ]; then
        set_config_kv "$config_file" "CROWDSEC_API_KEY" "$CROWDSEC_API_KEY"
    fi
    if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
        set_config_kv "$config_file" "CROWDSEC_APPSEC_URL" "http://127.0.0.1:7422"
    fi
}

apply_optional_integrations() {
    local config_file="$1"
    local needs_reload_var="$2"
    # `_changes` must not collide with caller var: bash `local -n` resolves in current scope first,
    # so a `local needs_reload` here would shadow the caller's `needs_reload` (used by configure_full_config).
    local _changes=false

    if should_apply_redis_config; then
        print_status "Applying Redis configuration"
        apply_redis_config "$config_file"
        _changes=true
    fi

    if should_apply_crowdsec_config; then
        print_status "Applying CrowdSec configuration"
        apply_crowdsec_config "$config_file"
        _changes=true
    fi

    # Propagate change flag via nameref (`__aoi_target` unique to avoid local-scope collision).
    if [ -n "$needs_reload_var" ] && [ "$_changes" = true ]; then
        local -n __aoi_target="$needs_reload_var"
        __aoi_target=true
    fi
}

# Ensure manager installations expose the API and only whitelist the local host IP
configure_manager_api_defaults() {
    local config_file="/etc/bunkerweb/variables.env"
    local whitelist_ip
    local provided_ip

    provided_ip=$(extract_first_ipv4 "$MANAGER_IP_INPUT")

    if [ -n "$provided_ip" ]; then
        whitelist_ip="$provided_ip"
    else
        whitelist_ip=$(get_primary_ipv4)
    fi

    if [ -z "$whitelist_ip" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            print_warning "Unable to detect a local network IP automatically."
            prompt_for_local_ipv4 whitelist_ip || {
                print_error "A local network IP is required for the manager API whitelist."
                exit 1
            }
            MANAGER_IP_INPUT="$whitelist_ip"
        else
            print_error "Unable to detect a local network IP. Provide it with --manager-ip <IP>."
            exit 1
        fi
    fi

    whitelist_ip="127.0.0.0/8 $whitelist_ip"
    whitelist_ip=$(printf '%s\n' "$whitelist_ip" | xargs)

    if [ -z "$provided_ip" ]; then
        MANAGER_IP_INPUT="$whitelist_ip"
    fi

    print_status "Applying manager API defaults (listen on 0.0.0.0, whitelist local IP $whitelist_ip)"

    # Template (no-op if file exists) + manager overrides via set_config_kv.
    write_default_variables_env_template "$config_file"

    set_config_kv "$config_file" "SERVER_NAME" ""
    if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
        set_config_kv "$config_file" "BUNKERWEB_INSTANCES" "$BUNKERWEB_INSTANCES_INPUT"
    else
        set_config_kv "$config_file" "BUNKERWEB_INSTANCES" ""
    fi
    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        set_config_kv "$config_file" "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
    fi
    set_config_kv "$config_file" "HTTP_PORT" "80"
    set_config_kv "$config_file" "HTTPS_PORT" "443"
    set_config_kv "$config_file" "API_LISTEN_IP" "0.0.0.0"
    set_config_kv "$config_file" "API_WHITELIST_IP" "$whitelist_ip"
    if [ -n "$API_LISTEN_HTTPS_INPUT" ] && [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        set_config_kv "$config_file" "API_LISTEN_HTTPS" "yes"
    fi
    set_config_kv "$config_file" "API_TOKEN" ""
    # MULTISITE=yes whenever UI runs. Manager UI hardening: SERVICE_UI=no defers start
    # until admin/TLS provisioning; start_manager_ui re-enables. UI still runs → write yes here.
    if [ "${SERVICE_UI:-yes}" != "no" ] || [ "${MANAGER_UI_DEFERRED:-no}" = "yes" ]; then
        set_config_kv "$config_file" "MULTISITE" "yes"
    fi
    apply_optional_integrations "$config_file"

    print_status "Enabling and starting BunkerWeb Scheduler with configured settings..."
    run_cmd systemctl enable --now bunkerweb-scheduler
    sleep 2
    systemctl status bunkerweb-scheduler --no-pager -l || print_warning "BunkerWeb Scheduler may not be running"
}

# Worker installations: whitelist manager/scheduler IPs.
configure_worker_api_whitelist() {
    local config_file="/etc/bunkerweb/variables.env"
    local whitelist_value

    if [ -z "$MANAGER_IP_INPUT" ]; then
        print_warning "Manager IP not provided; please whitelist it manually in $config_file."
        return
    fi

    whitelist_value="127.0.0.0/8 $MANAGER_IP_INPUT"
    whitelist_value=$(printf '%s\n' "$whitelist_value" | xargs)

    print_status "Applying worker API whitelist: $whitelist_value"

    ensure_config_file "$config_file"

    set_config_kv "$config_file" "API_LISTEN_IP" "0.0.0.0"
    set_config_kv "$config_file" "API_WHITELIST_IP" "$whitelist_value"

    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        print_status "Configuring custom DNS resolvers: $DNS_RESOLVERS_INPUT"
        set_config_kv "$config_file" "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
    fi

    if [ -n "$API_LISTEN_HTTPS_INPUT" ] && [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        print_status "Configuring internal API HTTPS communication"
        set_config_kv "$config_file" "API_LISTEN_HTTPS" "yes"
    fi

    print_status "Enabling and starting BunkerWeb with configured settings..."
    run_cmd systemctl enable --now bunkerweb
    sleep 2
    systemctl status bunkerweb --no-pager -l || print_warning "BunkerWeb may not be running"
}

# Full install: DNS resolvers, API HTTPS, multisite.
configure_full_config() {
    local config_file="/etc/bunkerweb/variables.env"
    local needs_reload=false

    # Idempotent template (preserves user edits on re-run).
    write_default_variables_env_template "$config_file"
    ensure_config_file "$config_file"

    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        print_status "Configuring custom DNS resolvers: $DNS_RESOLVERS_INPUT"
        set_config_kv "$config_file" "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
        needs_reload=true
    fi

    if [ -n "$API_LISTEN_HTTPS_INPUT" ] && [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        print_status "Configuring internal API HTTPS communication"
        set_config_kv "$config_file" "API_LISTEN_HTTPS" "yes"
        needs_reload=true
    fi

    if [ "$ENABLE_WIZARD" = "yes" ] || [ "${SERVICE_UI:-no}" = "yes" ]; then
        set_config_kv "$config_file" "MULTISITE" "yes"
        needs_reload=true
    fi

    apply_optional_integrations "$config_file" "needs_reload"

    # A local/external DB defers bunkerweb + scheduler start in main(); without a reload
    # trigger here they would never come up (e.g. --yes --no-wizard --full --db mariadb).
    if [[ "$DB_INSTALL" =~ ^(mariadb|postgresql|external)$ ]]; then
        needs_reload=true
    fi

    # Restart-or-start: `enable --now` is a no-op when active, so post-postinst changes
    # (MULTISITE, DNS_RESOLVERS) wouldn't apply otherwise.
    # Order: scheduler before bunkerweb (scheduler renders templates first).
    if [ "$needs_reload" = true ]; then
        print_status "Enabling and (re)starting services with configured settings..."
        # Order: scheduler before bunkerweb (scheduler renders templates first).
        svc_restart_or_start bunkerweb-scheduler
        svc_restart_or_start bunkerweb
        if [ "$FULL_API_DEFERRED" = "yes" ]; then
            svc_restart_or_start bunkerweb-api
        fi
    fi
}
