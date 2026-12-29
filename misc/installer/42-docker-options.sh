# Validate after the stack marker has supplied the install type, before the same-version exit.
_docker_option_error() {
    print_error "$1"
    exit 1
}

_docker_resolve_options() {
    local flag types redis="" bundled="" external="" disabled="" prompt=no api_port="" policy="" select_bundle=no
    if [ "$INTERACTIVE_MODE" = yes ] && [ "$DRY_RUN" != yes ] && [ "$DOCKER_STACK_DETECTED" != yes ]; then prompt=yes; fi
    if [ -n "$REDIS_PASSWORD_INPUT" ]; then external=BW_REDIS_PASSWORD; fi
    for flag in "${DOCKER_FLAGS[@]}"; do
        types=""
        case "$flag" in
            --epel) _docker_option_error "--epel installs host packages and cannot be used with --docker." ;;
            --restart-install) _docker_option_error "--restart-install resets Linux checkpoints. Docker reuses the stack .env on a re-run." ;;
            --autoconf|--no-autoconf)
                if [ "$flag" = --autoconf ]; then types=full; fi
                if [ "$INSTALL_TYPE" = full ] && [ "$DOCKER_STACK_DETECTED" = yes ]; then
                    local installed=no
                    if grep -q '^  bw-autoconf:' "$DOCKER_COMPOSE_FILE"; then installed=yes; fi
                    if [ "$DOCKER_AUTOCONF" != "$installed" ]; then
                        _docker_option_error "$flag cannot switch an existing Docker stack between standard and autoconf. Use a separate Compose directory."
                    fi
                fi ;;
            --syslog) types=full ;;
            --http-port|--https-port|--dns-resolvers) types="full worker" ;;
            --api-port) types=worker; api_port="$DOCKER_API_PORT" ;;
            --manager-ip) types=worker ;;
            --api-https|--no-api-https) types="full manager worker" ;;
            --instances) types="manager scheduler" ;;
            --ui-port) types="full manager ui" ;;
            --fastapi-port) types="full api" ;;
            --ui-admin-user|--ui-admin-password) types="full manager ui" ;;
            --api-token)
                case "$INSTALL_TYPE" in
                    ui|api) print_warning "--api-token is not used by a Docker $INSTALL_TYPE stack."; continue ;;
                esac ;;
            --server-ip)
                case "$INSTALL_TYPE" in
                    worker|scheduler) print_warning "--server-ip is not used because a Docker $INSTALL_TYPE has no post-install URL." ;;
                esac ;;
            --backup-dir)
                if _skip_backup_for_type; then print_warning "--backup-dir is not used because a Docker $INSTALL_TYPE has no scheduler backup."; fi ;;
            --redis-no-password)
                if [ "$INSTALL_TYPE" != full ]; then _docker_option_error "--redis-no-password is only valid for a private full stack. Manager Redis requires authentication."; fi
                bundled="$flag" ;;
            --redis|--redis-*|--no-redis)
                types="full manager"
                case "$flag" in
                    --redis-bind)
                        types=manager; bundled="$flag"
                        if [ "${DOCKER_SAVED[BW_INSTALL_REDIS]:-}" = off ]; then select_bundle=yes; fi ;;
                    --redis-maxmemory-policy) policy="$REDIS_MAXMEMORY_POLICY"; bundled="$flag" ;;
                    --redis|--redis-flavor) bundled="$flag"; select_bundle=yes ;;
                    --redis-maxmemory) bundled="$flag" ;;
                    --no-redis) disabled="$flag" ;;
                    *) external="$flag" ;;
                esac ;;
        esac
        if [ -n "$types" ] && [[ " $types " != *" $INSTALL_TYPE "* ]]; then
            _docker_option_error "$flag does not apply to a Docker $INSTALL_TYPE stack. Supported Docker types: $types."
        fi
        case "$flag" in
            --dns-resolvers|--api-https|--no-api-https|--api-port|--http-port|--https-port|--instances|--manager-ip|--ui-port|--fastapi-port|--ui-admin-user|--ui-admin-password)
                DOCKER_SETTINGS_CHANGE="Docker settings" ;;
        esac
    done
    if [ -n "${BW_UI_ADMIN_PASSWORD:-}" ]; then
        case "$INSTALL_TYPE" in
            full|manager|ui) DOCKER_SETTINGS_CHANGE="Docker settings" ;;
            *) _docker_option_error "BW_UI_ADMIN_PASSWORD requires a Docker stack with a Web UI." ;;
        esac
    fi
    if [ "$INSTALL_TYPE" = worker ] && [ "$DOCKER_DATABASE_URI_EXPLICIT" = yes ]; then
        _docker_option_error "--database-uri does not apply to a Docker worker. It owns no database."
    fi
    if [ "$DOCKER_IMAGE_TAG_EXPLICIT" = yes ] && [ "$BUNKERWEB_VERSION_EXPLICIT" = yes ] &&
        [ "$(derive_docker_image_tag "$BUNKERWEB_VERSION")" != "$(derive_docker_image_tag "$DOCKER_IMAGE_TAG")" ]; then
        _docker_option_error "--version and --image-tag select different Docker images."
    fi
    if [ -n "$external$bundled$disabled" ]; then
        DOCKER_REDIS_REQUESTED=yes
        DOCKER_SETTINGS_CHANGE="Docker settings"
        if [ -n "$disabled" ] && [ -n "$external$bundled" ]; then
            _docker_option_error "--no-redis cannot be combined with Redis settings."
        elif [ -n "$external" ] && [ -n "$bundled" ]; then
            _docker_option_error "$bundled configures the bundled service, but $external requires an external Redis server."
        elif [ -n "$disabled" ]; then redis=off
        elif [ -n "$external" ]; then redis=external
        elif [[ "$select_bundle" = no && "${DOCKER_SAVED[BW_INSTALL_REDIS]:-}" =~ ^(external|off)$ ]]; then
            _docker_option_error "$bundled needs a bundled service. Add --redis to replace the saved Redis choice."
        else redis=bundled
        fi
    fi
    case "$INSTALL_TYPE" in
        full|manager) _docker_resolve_redis "$redis" "$policy" "$prompt" ;;
        *)
            [ -z "$redis" ] || _docker_option_error "BW_REDIS_PASSWORD requires a full or manager Docker stack."
            if [ "$INSTALL_TYPE" = scheduler ]; then
                print_warning "Scheduler-only Redis is private. Remote workers cannot reach the Compose service 'redis'. Use a manager with --redis-host or --redis-bind."
            fi ;;
    esac
    case "$INSTALL_TYPE" in
        full|worker) _docker_resolve_dns "$prompt" ;;
    esac
    case "$INSTALL_TYPE" in
        full|manager|worker)
            local previous="${DOCKER_SAVED[BW_INSTALL_API_HTTPS]:-no}"
            if [ "$prompt" = yes ] && [ -z "$API_LISTEN_HTTPS_INPUT" ] &&
                tui_yesno "Internal API HTTPS" "Enable HTTPS for internal API communication?" "no"; then
                API_LISTEN_HTTPS_INPUT=yes
            fi
            API_LISTEN_HTTPS_INPUT="${API_LISTEN_HTTPS_INPUT:-$previous}"
            case "$API_LISTEN_HTTPS_INPUT" in yes|no) ;; *) _docker_option_error "Invalid BW_INSTALL_API_HTTPS in .env." ;; esac
            if [ "$INSTALL_TYPE" = worker ] && [ -z "$api_port" ]; then
                # Preserve a custom published port when switching protocols.
                case "$previous:$API_LISTEN_HTTPS_INPUT:$DOCKER_API_PORT" in
                    no:yes:5000) DOCKER_API_PORT=5443 ;;
                    yes:no:5443) DOCKER_API_PORT=5000 ;;
                esac
            fi
            if [ "$API_LISTEN_HTTPS_INPUT" = yes ]; then
                print_warning "Enable --api-https on both manager and workers. Port 5443 can serve HTTP during certificate bootstrap. Restrict access to trusted peers."
            fi ;;
    esac
}

_docker_check_instance_scheme() {
    [ "$INSTALL_TYPE" = manager ] || return 0
    if [ "$API_LISTEN_HTTPS_INPUT" = yes ] &&
        [[ "${BUNKERWEB_INSTANCES_INPUT,,}" =~ (^|[[:space:]])http:// ]]; then
        _docker_option_error "--api-https conflicts with an explicit http:// endpoint in --instances. Use a hostname, IP or https:// URL."
    elif [ "$API_LISTEN_HTTPS_INPUT" = no ] && [[ " ${DOCKER_FLAGS[*]} " = *" --no-api-https "* ]] &&
        [[ "${BUNKERWEB_INSTANCES_INPUT,,}" =~ (^|[[:space:]])https:// ]]; then
        _docker_option_error "--no-api-https conflicts with an https:// endpoint. Pass --instances with hostnames, IP addresses or http:// URLs."
    fi
}

_docker_resolve_dns() {
    local ip addresses=()
    if [ "$1" = yes ] && [ -z "$DNS_RESOLVERS_INPUT" ] &&
        tui_yesno "DNS Resolvers" "Choose upstream DNS resolvers for the BunkerWeb container?" "no"; then
        _ask_dns_resolvers
    fi
    DNS_RESOLVERS_INPUT="${DNS_RESOLVERS_INPUT:-${DOCKER_SAVED[BW_INSTALL_DNS]:-}}"
    [ -n "$DNS_RESOLVERS_INPUT" ] || return 0
    if [ "$DNS_RESOLVERS_INPUT" = default ]; then DNS_RESOLVERS_INPUT=""; return 0; fi
    validate_docker_env_value "$DNS_RESOLVERS_INPUT" || _docker_option_error "Invalid --dns-resolvers list."
    read -ra addresses <<< "$DNS_RESOLVERS_INPUT"
    for ip in "${addresses[@]}"; do
        if ! validate_ipv4 "$ip" || [[ "$ip" =~ (^|\.)0[0-9] || "$ip" == 127.0.0.11 ]]; then
            _docker_option_error "--dns-resolvers requires space-separated upstream IPv4 addresses. Use 'default' to restore Docker DNS."
        fi
    done
    DNS_RESOLVERS_INPUT="${addresses[*]}"
}

_docker_resolve_redis() {
    local choice="$1" policy="$2" prompt="$3" saved="${DOCKER_SAVED[BW_INSTALL_REDIS]:-}"
    case "$saved" in redis|valkey|off|external|"") ;; *) _docker_option_error "Invalid BW_INSTALL_REDIS in .env." ;; esac
    if [ "$DOCKER_STACK_DETECTED" = yes ] && [ -z "$saved" ] &&
        { [ -n "${DOCKER_SAVED[_BW_REDIS_PASSWORD]+set}${DOCKER_SAVED[_BW_REDIS_MAXMEMORY]+set}" ] ||
          grep -Eq '^      (USE_REDIS: "no"|REDIS_HOST: "[$]\{_BW_REDIS_HOST)' "$DOCKER_COMPOSE_FILE"; }; then
        _docker_option_error "Missing BW_INSTALL_REDIS in .env. Restore the saved Redis settings before continuing."
    fi
    if [ "$prompt" = yes ] && [ -z "$choice" ]; then
        choice=$(tui_menu "Redis Integration" "Choose a Redis server for BunkerWeb:" redis \
            redis "Bundled Redis" valkey "Bundled Valkey" external "Existing Redis server" off "Disable Redis") || exit 1
        if [ "$choice" = external ]; then _ask_existing_redis ""; fi
    fi
    if [ -z "$choice" ]; then
        choice="$saved"
        if [ -z "$choice" ] && [ "$INSTALL_TYPE" = manager ]; then
            if [ "$DOCKER_STACK_DETECTED" = yes ]; then
                print_warning "Keeping the private Redis service. Remote workers cannot reach 'redis'. Use --redis-bind IP, --redis-host HOST or --no-redis."
            else
                choice=redis
            fi
        fi
    fi
    if [ "$choice" = bundled ]; then
        choice="${REDIS_FLAVOR:-redis}"
        if [ -z "$REDIS_FLAVOR" ] && [ "$saved" = valkey ]; then choice=valkey; fi
    fi
    DOCKER_REDIS="$choice"
    if [ "$DOCKER_STACK_DETECTED" = yes ] && [[ "$choice" = valkey && "$saved" != valkey || "$choice" = redis && "$saved" = valkey ]]; then
        print_warning "Redis and Valkey use separate data volumes. Switching keeps the previous volume without migrating its contents."
    fi
    case "$choice" in
        ""|off) return 0 ;;
        external)
            if [ "$saved" = external ]; then
                REDIS_HOST_INPUT="${REDIS_HOST_INPUT:-${DOCKER_SAVED[_BW_REDIS_HOST]:-}}"
                # Never send saved credentials to a newly selected host.
                if [ "$REDIS_HOST_INPUT" = "${DOCKER_SAVED[_BW_REDIS_HOST]:-}" ]; then
                    REDIS_PORT_INPUT="${REDIS_PORT_INPUT:-${DOCKER_SAVED[_BW_REDIS_PORT]:-}}"
                    REDIS_DATABASE_INPUT="${REDIS_DATABASE_INPUT:-${DOCKER_SAVED[_BW_REDIS_DATABASE]:-}}"
                    REDIS_USERNAME_INPUT="${REDIS_USERNAME_INPUT:-${DOCKER_SAVED[_BW_REDIS_USERNAME]:-}}"
                    REDIS_PASSWORD_INPUT="${REDIS_PASSWORD_INPUT:-${DOCKER_SAVED[_BW_REDIS_PASSWORD]:-}}"
                    REDIS_SSL_INPUT="${REDIS_SSL_INPUT:-${DOCKER_SAVED[_BW_REDIS_SSL]:-}}"
                    REDIS_SSL_VERIFY_INPUT="${REDIS_SSL_VERIFY_INPUT:-${DOCKER_SAVED[_BW_REDIS_SSL_VERIFY]:-}}"
                fi
            fi
            REDIS_PORT_INPUT=${REDIS_PORT_INPUT:-6379}
            REDIS_DATABASE_INPUT=${REDIS_DATABASE_INPUT:-0}
            REDIS_SSL_INPUT=${REDIS_SSL_INPUT:-no}
            REDIS_SSL_VERIFY_INPUT=${REDIS_SSL_VERIFY_INPUT:-no}
            [[ "$REDIS_HOST_INPUT" =~ ^[A-Za-z0-9_.-]+$ ]] || _docker_option_error "External Redis requires --redis-host with a hostname or IPv4 address."
            validate_port "$REDIS_PORT_INPUT" || _docker_option_error "Invalid --redis-port."
            [[ "$REDIS_DATABASE_INPUT" =~ ^[0-9]+$ ]] || _docker_option_error "--redis-database must be a non-negative integer."
            if ! validate_docker_env_value "$REDIS_USERNAME_INPUT" || ! validate_docker_env_value "$REDIS_PASSWORD_INPUT"; then
                _docker_option_error "Redis username or password cannot be represented safely in Docker .env."
            fi
            case "$REDIS_SSL_INPUT:$REDIS_SSL_VERIFY_INPUT" in
                yes:yes|yes:no|no:no) ;;
                *) _docker_option_error "--redis-ssl-verify requires --redis-ssl. Check the Redis TLS settings." ;;
            esac
            return 0 ;;
    esac
    REDIS_MAXMEMORY_MB="${REDIS_MAXMEMORY_MB:-${DOCKER_SAVED[_BW_REDIS_MAXMEMORY]:-256}}"
    REDIS_MAXMEMORY_POLICY="${policy:-${DOCKER_SAVED[_BW_REDIS_POLICY]:-volatile-lru}}"
    [[ "$REDIS_MAXMEMORY_MB" =~ ^[0-9]+$ ]] || _docker_option_error "Invalid --redis-maxmemory in .env."
    case "$REDIS_MAXMEMORY_POLICY" in
        noeviction|allkeys-lru|allkeys-lfu|allkeys-random|volatile-lru|volatile-lfu|volatile-random|volatile-ttl) ;;
        *) _docker_option_error "Invalid --redis-maxmemory-policy in .env." ;;
    esac
    [ "$INSTALL_TYPE" = manager ] || return 0
    REDIS_BIND_INPUT="${REDIS_BIND_INPUT:-${DOCKER_SAVED[_BW_REDIS_BIND]:-}}"
    if [[ "$saved" = redis || "$saved" = valkey ]] && [ -z "$REDIS_BIND_INPUT" ]; then
        _docker_option_error "Restore the manager Redis bind address in .env or supply --redis-bind."
    fi
    if [ -z "$REDIS_BIND_INPUT" ]; then
        REDIS_BIND_INPUT=$(get_primary_ipv4)
        if ! is_private_ipv4 "$REDIS_BIND_INPUT"; then
            REDIS_BIND_INPUT=""
            if [ "$DOCKER_REDIS_REQUESTED" = yes ]; then
                _docker_option_error "No private primary IPv4 detected. Specify --redis-bind IP to publish bundled Redis without TLS."
            elif [ "$prompt" != yes ]; then
                DOCKER_REDIS=off
                print_warning "Redis disabled because no private primary IPv4 was detected. Use --redis-bind IP to publish Redis without TLS or --redis-host HOST for an external server."
                return 0
            fi
        fi
        if [ "$prompt" = yes ]; then
            REDIS_BIND_INPUT=$(tui_input "Redis Bind Address" "Local IPv4 address reachable by workers:" "$REDIS_BIND_INPUT") || exit 1
        fi
    fi
    REDIS_HOST_INPUT="$REDIS_BIND_INPUT"
    if [ "$REDIS_BIND_INPUT" = 0.0.0.0 ]; then
        REDIS_HOST_INPUT="${DOCKER_SAVED[_BW_REDIS_HOST]:-}"
        if [ "${DOCKER_SAVED[_BW_REDIS_BIND]:-}" != 0.0.0.0 ]; then REDIS_HOST_INPUT=$(get_primary_ipv4); fi
    fi
    if ! validate_ipv4 "$REDIS_HOST_INPUT" || [[ "$REDIS_HOST_INPUT" == 127.* || "$REDIS_HOST_INPUT" == 0.* || "$REDIS_HOST_INPUT" =~ (^|\.)0[0-9] ]]; then
        _docker_option_error "Provide --redis-bind with a local IPv4 address reachable by workers."
    fi
    print_warning "Manager Redis publishes TCP ${REDIS_BIND_INPUT}:6379 with a password but without TLS. Restrict it to trusted workers."
    if [[ "$saved" = redis || "$saved" = valkey ]]; then
        REDIS_PASSWORD_INPUT="${DOCKER_SAVED[_BW_REDIS_PASSWORD]:-}"
        [[ "$REDIS_PASSWORD_INPUT" =~ ^[A-Za-z0-9]{48}$ ]] || _docker_option_error "Restore the generated manager Redis password in .env before continuing."
    elif [ "$DRY_RUN" != yes ]; then
        REDIS_PASSWORD_INPUT=$(generate_secret 48) || secret_generation_failed
    fi
}

_docker_redis_service() {
    case "$DOCKER_REDIS" in external|off) ;; *) printf ', redis' ;; esac
}

_docker_redis_summary() {
    case "$DOCKER_REDIS" in
        external) printf 'external %s:%s (TLS: %s)' "$REDIS_HOST_INPUT" "$REDIS_PORT_INPUT" "$REDIS_SSL_INPUT" ;;
        off) printf 'disabled' ;;
        *) printf '%s (bundled%s)' "${DOCKER_REDIS:-redis}" "${REDIS_BIND_INPUT:+, $REDIS_BIND_INPUT:6379}" ;;
    esac
}
