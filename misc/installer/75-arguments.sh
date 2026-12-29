usage() {
    echo "BunkerWeb Easy Install Script"
    echo
    echo "Usage: $0 [OPTIONS]"
    echo
    echo "Options:"
    echo "  -v, --version VERSION    BunkerWeb version to install (default: ${DEFAULT_BUNKERWEB_VERSION})"
    echo "  -w, --enable-wizard      Enable the setup wizard (default in interactive mode)"
    echo "  -n, --no-wizard          Disable the setup wizard"
    echo "  -y, --yes                Non-interactive mode, use defaults"
    echo "      --tui                Force a TUI (gum or whiptail). Hard fail if neither can be installed."
    echo "      --no-tui             Disable all TUI layers and use the legacy plain-read prompts."
    echo "      --api, --enable-api  Enable the FastAPI service (bunkerweb-api.service, port 8888;"
    echo "                           disabled by default on Linux). Distinct from the internal Lua"
    echo "                           API used between scheduler and workers (see --api-https)."
    echo "      --no-api             Explicitly disable the API service"
    echo "  -f, --force              Force installation on unsupported OS versions"
    echo "      --force-type-change  Allow --type X to differ from the detected install type"
    echo "                           on upgrade (use for intentional HA migrations only)"
    echo "  -q, --quiet              Silent installation (suppress output; implies --yes)"
    echo "  -h, --help               Show this help message"
    echo "      --dry-run            Show what would be installed without doing it"
    echo "      --restart-install    Discard any saved state from an interrupted run and start fresh"
    echo
    echo "Installation types (apply to both Linux and Docker):"
    echo "  --full                   Full stack installation (default)"
    echo "  --manager                Manager installation (Scheduler + UI)"
    echo "  --worker                 Worker installation (BunkerWeb only)"
    echo "  --scheduler-only         Scheduler only installation"
    echo "  --ui-only                Web UI only installation"
    echo "  --api-only               FastAPI service only installation (port 8888)"
    echo
    echo "Deployment platform:"
    echo "  --docker                 Deploy as a docker-compose stack instead of host packages"
    echo "                           (combine with an install type, e.g. --docker --manager)"
    echo
    echo "Docker mode options (with --docker):"
    echo "  Re-running against a directory that already holds a stack this script"
    echo "  generated upgrades it in place: the install type, ports, secrets and"
    echo "  project name are recovered from .env, the database is backed up first"
    echo "  (--backup-dir / --no-auto-backup), and only the image tag moves."
    echo "  --autoconf               Add the autoconf integration (full type only)"
    echo "  --no-autoconf            Do not add the autoconf integration (default)"
    echo "  --image-tag TAG          Docker Hub image tag (default: derived from --version)"
    echo "  --compose-dir PATH       Directory for docker-compose.yml + .env (default: current dir)"
    echo "  --syslog                 (Docker Full only) collect local Web UI logs; interactive default: yes"
    echo "  --no-syslog              (Docker Full only) disable local Web UI log collection"
    echo "  CrowdSec requires Docker Full, Compose 2.23.1 or later and enables --syslog."
    echo "  Fresh interactive installs offer CrowdSec and AppSec (default yes to both)."
    echo "  With --yes both default to off. Re-runs keep the saved choice."
    echo "  --overwrite-compose      Back up and overwrite existing compose files without prompting;"
    echo "                           on an upgrade, regenerate docker-compose.yml even if it was edited"
    echo "  --install-docker         Install Docker via the official convenience script if missing"
    echo "  --no-pull                Skip 'docker compose pull' before starting the stack"
    echo "  --docker-wait-timeout N  Seconds to wait for the stack to become ready (default: 600)"
    echo "  --http-port N            Host HTTP port      (default: 80;   bunkerweb)"
    echo "  --https-port N           Host HTTPS/QUIC port (default: 443; bunkerweb)"
    echo "  --api-port N             Worker API host port (5000, or 5443 with --api-https)"
    echo "  --ui-port N              Host Web UI port (7000, alias --ui-listen-port, direct/manager/ui)"
    echo "  --fastapi-port N         Host FastAPI port (8888, alias --api-listen-port, full --api/api-only)"
    echo "  --api                    Add bw-api to a full stack on 127.0.0.1 (--api-listen-ip to change)"
    echo "  --ui-direct              Publish HTTP on 127.0.0.1 (--ui-listen-ip to change). No setup proxy."
    echo "                           Manager, UI-only and API-only keep all interfaces unless an IP is set."
    echo "  --no-wizard              Disable the full stack's default setup proxy. Direct UI still has /setup."
    echo "  --no-ui-admin            Omit admin credentials. Secure access before anyone can claim setup."
    echo "  --ui-https-selfsigned    Linux only. The Docker startup server requires HTTP."
    echo "                           (remap these to run several stacks on one host)"
    echo "  --api-token TOKEN        Shared API token (required for non-interactive"
    echo "                           --docker manager/worker/scheduler — same on every host)"
    echo "  --database-uri URI       External DATABASE_URI (required for non-interactive"
    echo "                           --docker scheduler/ui/api types; on full/manager it means"
    echo "                           --database external). Never SQLite, and never together with"
    echo "                           --db-engine/--db-host/--db-port/--db-name/--db-user/--db-password."
    echo "  Database of a Docker full/manager stack (see 'Database' below for the --db-* options):"
    echo "  --database ENGINE        mariadb (default), mysql or postgresql: a bundled bw-db container;"
    echo "                           external: no container, connect to an existing server through"
    echo "                           --database-uri or --db-engine/--db-host/--db-password."
    echo "                           none (SQLite) is not available with --docker, nor is a sqlite:// URI."
    echo "                           A re-run keeps the installed engine; asking for another one"
    echo "                           stops without changes."
    echo
    echo "Security integrations:"
    echo "  --crowdsec               Install and configure CrowdSec"
    echo "  --no-crowdsec            Skip CrowdSec or disable it on Docker Full (keeps volumes)"
    echo "  --crowdsec-appsec        Install CrowdSec with AppSec component"
    echo "  Docker full stacks bundle Redis by default. New Docker managers publish TCP 6379"
    echo "  by default only on a private primary IPv4. Otherwise unattended installs skip"
    echo "  Redis. To request bundled Redis, pass --redis-bind IP or enter an address"
    echo "  when prompted. Redis uses a generated password without TLS on managers."
    echo "  Allow only trusted workers. Use --redis-host HOST and BW_REDIS_PASSWORD"
    echo "  for an external server to avoid exposing a password on the command line."
    echo "  --redis                  Install and configure Redis (or Valkey, see --redis-flavor)"
    echo "  --no-redis               Skip Redis installation"
    echo "  --redis-flavor FLAVOR    Local install flavor: redis (default) or valkey"
    echo
    echo "Database (full + manager):"
    echo "  --database ENGINE        DB strategy: mariadb, postgresql (local install),"
    echo "                           external (connect to an existing remote DB), or none (SQLite);"
    echo "                           with --docker: mariadb, mysql, postgresql or external (see above)"
    echo "  --db-engine ENGINE       External-DB engine: mariadb, mysql, or postgresql"
    echo "  --db-host HOST           External DB host (FQDN or IP)"
    echo "  --db-port PORT           External DB TCP port (default per engine: 3306 / 5432)"
    echo "  --db-name NAME           Database name (default: ${DB_NAME_INPUT})"
    echo "  --db-user USER           Database user (default: ${DB_USER_INPUT})"
    echo "  --db-password PASS       Database password (default: auto-generated for local install,"
    echo "                           required for --database external; rules: 8+ chars, no quotes/backslash/backtick)"
    echo "  --db-ssl                 Use SSL/TLS for the external DB connection"
    echo "  --db-no-ssl              Do not use SSL/TLS for the external DB connection"
    echo "  --db-ssl-verify          Verify the external DB server certificate"
    echo "  --db-no-ssl-verify       Skip server certificate verification (ssl=true but verify=false)"
    echo "  --db-skip-probe          Do not probe external DB connectivity from this host"
    echo "                           (operator asserts DSN is correct — useful when the engine"
    echo "                           client is not installed locally or the DB is only reachable"
    echo "                           from the scheduler's network; --docker never probes)"
    echo
    echo "Web UI admin user (full + manager + ui-only):"
    echo "  --ui-admin-user NAME     Create the first Web UI admin user with this name"
    echo "  --ui-admin-password PASS Password for --ui-admin-user (default: auto-generated;"
    echo "                           rules: 8+ chars, one lowercase, one uppercase, one digit, one special)"
    echo "  --no-ui-admin            Skip the admin-user creation prompt"
    echo
    echo "Secrets via environment (safer than the flags above — not visible in ps/argv or"
    echo "set -x traces; the matching CLI flag still wins when both are provided):"
    echo "  BW_DB_PASSWORD           same as --db-password"
    echo "  BW_UI_ADMIN_PASSWORD     same as --ui-admin-password"
    echo "  BW_REDIS_PASSWORD        same as --redis-password"
    echo "  BW_API_TOKEN             same as --api-token"
    echo "  BW_DATABASE_URI          same as --database-uri"
    echo
    echo "Web UI exposure & HTTPS:"
    echo "  --ui-direct              (full) Expose the Web UI directly on port 7000 instead of"
    echo "                           reverse-proxying it behind BunkerWeb (default: behind)"
    echo "  --ui-reverse-proxy       (full) Force the UI behind BunkerWeb (the default)"
    echo "  --ui-listen-ip IP        (full + --ui-direct) UI IPv4 (Linux: primary IP, Docker: 127.0.0.1)"
    echo "  --ui-listen-port N       (full + --ui-direct) TCP port for the UI (default: 7000)"
    echo "  --ui-https-selfsigned    Linux self-signed HTTPS on the UI listener: --manager, or --full"
    echo "                           with --ui-direct (default ON for --full --ui-direct)"
    echo "  --no-ui-https-selfsigned Disable self-signed HTTPS on the UI listener"
    echo "  --api-listen-ip IP       IPv4 the bunkerweb-api (FastAPI) binds to (default: 127.0.0.1;"
    echo "                           set a reachable IP to expose the API outside BunkerWeb)"
    echo "  --api-listen-port N      TCP port for the bunkerweb-api (FastAPI) (default: 8888)"
    echo
    echo "Advanced options:"
    echo "  --instances \"IP1 IP2\"    Space-separated list of BunkerWeb instances"
    echo "                           (optional for --manager and --scheduler-only)"
    echo "  --manager-ip IPs         Manager/Scheduler IPs to whitelist (required for --worker in non-interactive mode, overrides auto-detect for --manager)"
    echo "  --server-ip IP|FQDN      Override the detected host in post-install URLs with an IPv4 address or host name (1-253 chars of A-Z a-z 0-9 . -)"
    echo "  --dns-resolvers \"IP1 IP2\"  Custom DNS resolver IPs (for --full, --manager, --worker)"
    echo "                           With Docker, set upstream IPv4 addresses on full or worker, or default to reset."
    echo "  --api-https              Enable HTTPS for the internal Lua API (port 5443, scheduler↔worker;"
    echo "                           default: HTTP only). Unrelated to the FastAPI service (--api)."
    echo "  --no-api-https           Restore HTTP for the Docker internal API (full, manager, worker)"
    echo "                           On managers, replace https:// URLs in --instances with hostnames, IPs or http:// URLs."
    echo "  --backup-dir PATH        Directory to store automatic backup before upgrade"
    echo "  --no-auto-backup         Skip automatic backup (you MUST have done it manually)"
    echo "  --redis-host HOST        Redis host for existing server"
    echo "  --redis-port PORT        Redis port for existing server"
    echo "  --redis-database DB      Redis database number"
    echo "  --redis-username USER    Redis username"
    echo "  --redis-password PASS    Redis password"
    echo "  --redis-bind IP          Manager Redis bind address (Linux default prompt: 0.0.0.0)"
    echo "  --redis-no-password      Skip the auto-generated REQUIREPASS when binding ≠ loopback"
    echo "  --redis-maxmemory MB     Memory cap in MB (e.g. 128, 256, 512, 1024); 0/unlimited keeps distro default"
    echo "  --redis-maxmemory-policy POLICY  Eviction policy (default volatile-lru). Other valid: allkeys-lru, volatile-ttl, noeviction, ..."
    echo "  --redis-ssl              Enable SSL/TLS for Redis connection"
    echo "  --redis-no-ssl           Disable SSL/TLS for Redis connection"
    echo "  --redis-ssl-verify       Verify Redis SSL certificate"
    echo "  --redis-no-ssl-verify    Do not verify Redis SSL certificate"
    echo "  --epel                   Install epel-release on RHEL-family distros if missing"
    echo "  --no-epel                Do not install epel-release on RHEL-family distros"
    echo
    echo "Examples:"
    echo "  $0                       # Interactive installation"
    echo "  $0 --no-wizard           # Install without setup wizard"
    echo "  $0 --version 1.6.0       # Install specific version"
    echo "  $0 --yes                 # Non-interactive with defaults"
    echo "  $0 --force               # Force install on unsupported OS"
    echo "  $0 --manager --instances \"192.168.1.10 192.168.1.11\""
    echo "                           # Manager setup with worker instances"
    echo "  $0 --worker --manager-ip 10.20.30.40"
    echo "                           # Worker installation with manager IP"
    echo "  $0 --dns-resolvers \"1.1.1.1 1.0.0.1\""
    echo "                           # Use Cloudflare DNS resolvers"
    echo "  $0 --manager --instances \"192.168.1.10 192.168.1.11\" --api-https"
    echo "                           # Manager with workers over HTTPS"
    echo "  $0 --crowdsec-appsec     # Full installation with CrowdSec AppSec"
    echo "  $0 --quiet --yes         # Silent non-interactive installation"
    echo "  $0 --dry-run             # Preview installation without executing"
    echo "  $0 --docker              # Generate and run a full Docker compose stack"
    echo "  $0 --docker --full --autoconf --yes"
    echo "                           # Non-interactive Docker full stack with autoconf"
    echo "  $0 --docker --manager --yes --api-token T --instances \"10.0.0.11 10.0.0.12\""
    echo "                           # Docker manager managing two remote workers"
    echo "  $0 --docker --worker --yes --api-token T --manager-ip 10.0.0.5"
    echo "                           # Docker worker managed by the manager at 10.0.0.5"
    echo "  $0 --docker --yes --database postgresql"
    echo "                           # Docker full stack on a bundled PostgreSQL container"
    echo "  $0 --docker --yes --database external --db-engine mariadb --db-host db.example.com --db-password PASS"
    echo "                           # Docker full stack on an existing MariaDB server"
    echo
}

# Parse command line arguments
# Guard a value-taking flag: $1=flag, $2=its value, $3=noun for the error message.
# Rejects an empty value or a following option (so `--db-password --quiet` cannot
# silently swallow the next flag as its value).
require_value() {
    if [ -z "$2" ] || [[ "$2" == -* ]]; then
        print_error "Missing ${3:-value} after $1"
        exit 1
    fi
}

while [[ $# -gt 0 ]]; do
    DOCKER_FLAGS+=("$1")
    # Remember repeated port choices even when --docker follows the listener flags.
    case "$1" in
        --ui-port|--ui-listen-port)
            if [ "${DOCKER_UI_PORT:-${UI_LISTEN_PORT_INPUT:-$2}}" != "$2" ]; then DOCKER_LISTENER_CONFLICT="--ui-port / --ui-listen-port"; fi ;;
        --fastapi-port|--api-listen-port)
            if [ "${DOCKER_FASTAPI_PORT:-${API_LISTEN_PORT_INPUT:-$2}}" != "$2" ]; then DOCKER_LISTENER_CONFLICT="--fastapi-port / --api-listen-port"; fi ;;
    esac
    case $1 in
        -v|--version)
            require_value "$1" "$2" "version"
            BUNKERWEB_VERSION="$2"
            BUNKERWEB_VERSION_EXPLICIT="yes"
            _bw_explicit "$1" BUNKERWEB_VERSION
            shift 2
            ;;
        -w|--enable-wizard)
            ENABLE_WIZARD="yes"
            _bw_explicit "$1" ENABLE_WIZARD
            shift
            ;;
        -n|--no-wizard)
            ENABLE_WIZARD="no"
            _bw_explicit "$1" ENABLE_WIZARD
            shift
            ;;
        -y|--yes)
            INTERACTIVE_MODE="no"
            # Default wizard ON unless --no-wizard appeared earlier (unconditional set would overwrite it).
            if [ -z "$ENABLE_WIZARD" ]; then
                ENABLE_WIZARD="yes"
            fi
            shift
            ;;
        --tui)
            USE_TUI="yes"
            shift
            ;;
        --no-tui)
            USE_TUI="no"
            shift
            ;;
        -f|--force)
            FORCE_INSTALL="yes"
            shift
            ;;
        --force-type-change)
            FORCE_TYPE_CHANGE="yes"
            shift
            ;;
        --restart-install)
            RESTART_INSTALL="yes"
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --full|--manager|--worker|--scheduler-only|--ui-only|--api-only)
            # All six set INSTALL_TYPE; reject duplicates like `--manager --worker`
            # (silent last-wins would let a typo install the wrong topology).
            # These apply to BOTH platforms — pair with --docker for a container deploy.
            if [ -n "${_INSTALL_TYPE_FLAG:-}" ] && [ "$_INSTALL_TYPE_FLAG" != "$1" ]; then
                print_error "Conflicting install-type flags: $_INSTALL_TYPE_FLAG and $1 (only one allowed)."
                exit 1
            fi
            case "$1" in
                --full)           INSTALL_TYPE="full"      ;;
                --manager)        INSTALL_TYPE="manager"   ;;
                --worker)         INSTALL_TYPE="worker"    ;;
                --scheduler-only) INSTALL_TYPE="scheduler" ;;
                --ui-only)        INSTALL_TYPE="ui"        ;;
                --api-only)       INSTALL_TYPE="api"       ;;
            esac
            _INSTALL_TYPE_FLAG="$1"
            _bw_explicit "$1" INSTALL_TYPE
            shift
            ;;
        --docker)
            # Deployment platform, orthogonal to the install type — does NOT
            # touch INSTALL_TYPE, so `--docker --manager` is valid.
            DOCKER_MODE="yes"
            shift
            ;;
        --autoconf)
            DOCKER_AUTOCONF="yes"
            shift
            ;;
        --no-autoconf)
            DOCKER_AUTOCONF="no"
            shift
            ;;
        --image-tag)
            require_value "$1" "$2" "tag"
            DOCKER_IMAGE_TAG="$2"
            DOCKER_IMAGE_TAG_EXPLICIT="yes"
            shift 2
            ;;
        --syslog)
            DOCKER_SYSLOG="yes"
            DOCKER_SYSLOG_EXPLICIT="yes"
            shift
            ;;
        --no-syslog)
            DOCKER_SYSLOG="no"
            DOCKER_SYSLOG_EXPLICIT="yes"
            shift
            ;;
        --compose-dir)
            require_value "$1" "$2" "path"
            DOCKER_PROJECT_DIR="$2"
            shift 2
            ;;
        --overwrite-compose)
            DOCKER_OVERWRITE_EXISTING="yes"
            shift
            ;;
        --install-docker)
            DOCKER_AUTO_INSTALL="yes"
            shift
            ;;
        --no-pull)
            DOCKER_PULL="no"
            DOCKER_PULL_EXPLICIT="yes"
            shift
            ;;
        --docker-wait-timeout)
            if [ -z "$2" ] || [[ ! "$2" =~ ^[0-9]+$ ]]; then
                print_error "$1 requires a positive integer (seconds)"
                exit 1
            fi
            DOCKER_WAIT_TIMEOUT="$2"
            shift 2
            ;;
        --api-token)
            # Shared API token for distributed docker installs (manager/worker/
            # scheduler) — must be identical on every host of the cluster.
            require_value "$1" "$2" "token"
            DOCKER_API_TOKEN_GENERATED="$2"
            shift 2
            ;;
        --database-uri)
            # External DATABASE_URI for docker scheduler/ui/api types.
            require_value "$1" "$2" "URI"
            DOCKER_DATABASE_URI="$2"
            shift 2
            ;;
        --http-port|--https-port|--api-port|--ui-port|--fastapi-port)
            # Host ports for the generated docker stack — let several stacks
            # (e.g. a manager + workers) co-exist on one host.
            if [ -z "$2" ] || [[ ! "$2" =~ ^[0-9]+$ ]] || [ "$2" -lt 1 ] || [ "$2" -gt 65535 ]; then
                print_error "$1 requires a port number between 1 and 65535"
                exit 1
            fi
            case "$1" in
                --http-port)    DOCKER_HTTP_PORT="$2"    ;;
                --https-port)   DOCKER_HTTPS_PORT="$2"   ;;
                --api-port)     DOCKER_API_PORT="$2"     ;;
                --ui-port)      DOCKER_UI_PORT="$2"      ;;
                --fastapi-port) DOCKER_FASTAPI_PORT="$2" ;;
            esac
            shift 2
            ;;
        --crowdsec)
            DOCKER_CROWDSEC_FLAG="$1"
            CROWDSEC_INSTALL="yes"
            _bw_explicit "$1" CROWDSEC_INSTALL
            shift
            ;;
        --no-crowdsec)
            DOCKER_CROWDSEC_FLAG="$1"
            CROWDSEC_INSTALL="no"
            _bw_explicit "$1" CROWDSEC_INSTALL
            shift
            ;;
        --crowdsec-appsec)
            DOCKER_CROWDSEC_FLAG="$1"
            CROWDSEC_INSTALL="yes"
            CROWDSEC_APPSEC_INSTALL="yes"
            _bw_implied "$1" CROWDSEC_INSTALL "CrowdSec"
            _bw_explicit "$1" CROWDSEC_APPSEC_INSTALL
            shift
            ;;
        --redis)
            REDIS_INSTALL="yes"
            _bw_explicit "$1" REDIS_INSTALL
            shift
            ;;
        --no-redis)
            REDIS_INSTALL="no"
            _bw_explicit "$1" REDIS_INSTALL
            shift
            ;;
        --redis-host)
            require_value "$1" "$2" "host value"
            REDIS_HOST_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_HOST_INPUT
            shift 2
            ;;
        --redis-port)
            require_value "$1" "$2" "port value"
            if ! validate_port "$2"; then
                print_error "--redis-port must be a TCP port (1-65535)"
                exit 1
            fi
            REDIS_PORT_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_PORT_INPUT
            shift 2
            ;;
        --redis-database)
            require_value "$1" "$2" "database number"
            REDIS_DATABASE_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_DATABASE_INPUT
            shift 2
            ;;
        --redis-username)
            require_value "$1" "$2" "username value"
            REDIS_USERNAME_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_USERNAME_INPUT
            shift 2
            ;;
        --redis-password)
            require_value "$1" "$2" "password value"
            REDIS_PASSWORD_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_PASSWORD_INPUT
            shift 2
            ;;
        --redis-ssl)
            REDIS_SSL_INPUT="yes"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_INPUT
            shift
            ;;
        --redis-no-ssl)
            REDIS_SSL_INPUT="no"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_INPUT
            shift
            ;;
        --redis-ssl-verify)
            REDIS_SSL_VERIFY_INPUT="yes"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_VERIFY_INPUT
            shift
            ;;
        --redis-no-ssl-verify)
            REDIS_SSL_VERIFY_INPUT="no"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_VERIFY_INPUT
            shift
            ;;
        --redis-flavor)
            case "$2" in
                redis|valkey) REDIS_FLAVOR="$2" ;;
                *) print_error "--redis-flavor must be 'redis' or 'valkey'"; exit 1 ;;
            esac
            _bw_explicit "$1" REDIS_FLAVOR
            shift 2
            ;;
        --redis-bind)
            require_value "$1" "$2" "bind address"
            REDIS_BIND_INPUT="$2"
            _bw_explicit "$1" REDIS_BIND_INPUT
            shift 2
            ;;
        --redis-no-password)
            REDIS_AUTOPASS="no"
            _bw_explicit "$1" REDIS_AUTOPASS
            shift
            ;;
        --redis-maxmemory)
            # Accept "0", "unlimited", "256", or "256mb" (case-insensitive); store as MB integer.
            case "$2" in
                0|none|unlimited|skip)
                    REDIS_MAXMEMORY_MB="0"
                    ;;
                *)
                    _mm_value="${2%[mM][bB]}"
                    if [[ "$_mm_value" =~ ^[1-9][0-9]*$ ]]; then
                        REDIS_MAXMEMORY_MB="$_mm_value"
                    else
                        print_error "--redis-maxmemory must be a positive integer in MB (e.g. 256, 1024) or 0/unlimited"
                        exit 1
                    fi
                    ;;
            esac
            _bw_explicit "$1" REDIS_MAXMEMORY_MB
            shift 2
            ;;
        --redis-maxmemory-policy)
            case "$2" in
                noeviction|allkeys-lru|allkeys-lfu|allkeys-random|volatile-lru|volatile-lfu|volatile-random|volatile-ttl)
                    REDIS_MAXMEMORY_POLICY="$2"
                    ;;
                *)
                    print_error "--redis-maxmemory-policy must be a valid Redis/Valkey eviction policy"
                    exit 1
                    ;;
            esac
            _bw_explicit "$1" REDIS_MAXMEMORY_POLICY
            shift 2
            ;;
        --database)
            case "$2" in
                mariadb|MariaDB)       DB_INSTALL="mariadb" ;;
                mysql|MySQL)           DB_INSTALL="mysql" ;; # --docker only, refused for a Linux install below
                postgresql|postgres|PostgreSQL) DB_INSTALL="postgresql" ;;
                external|existing|remote) DB_INSTALL="external" ;;
                none|skip|sqlite|SQLite) DB_INSTALL="none" ;;
                *) print_error "--database must be one of: mariadb, mysql (--docker only), postgresql, external, none (not with --docker)"; exit 1 ;;
            esac
            _bw_explicit "$1" DB_INSTALL
            shift 2
            ;;
        --db-engine)
            require_value "$1" "$2" "engine value"
            case "$2" in
                mariadb|MariaDB)               DB_EXTERNAL_ENGINE="mariadb" ;;
                mysql|MySQL)                   DB_EXTERNAL_ENGINE="mysql" ;;
                postgresql|postgres|PostgreSQL) DB_EXTERNAL_ENGINE="postgresql" ;;
                *) print_error "--db-engine must be one of: mariadb, mysql, postgresql"; exit 1 ;;
            esac
            # Implies external mode unless the user explicitly picked something else.
            if [ -z "$DB_INSTALL" ]; then
                DB_INSTALL="external"
                _bw_implied "$1" DB_INSTALL "an external database"
            fi
            _bw_explicit "$1" DB_EXTERNAL_ENGINE
            shift 2
            ;;
        --db-host)
            require_value "$1" "$2" "host value"
            if ! validate_db_host "$2"; then
                print_error "--db-host '$2' contains characters that would break the DSN. Allowed: letters, digits, dot, hyphen, colon (IPv6), square brackets (IPv6 literal)."
                exit 1
            fi
            DB_HOST_INPUT="$2"
            if [ -z "$DB_INSTALL" ]; then
                DB_INSTALL="external"
                _bw_implied "$1" DB_INSTALL "an external database"
            fi
            _bw_explicit "$1" DB_HOST_INPUT
            shift 2
            ;;
        --db-port)
            require_value "$1" "$2" "port value"
            if ! validate_port "$2"; then
                print_error "--db-port must be a TCP port (1-65535)"
                exit 1
            fi
            DB_PORT_INPUT="$2"
            if [ -z "$DB_INSTALL" ]; then
                DB_INSTALL="external"
                _bw_implied "$1" DB_INSTALL "an external database"
            fi
            _bw_explicit "$1" DB_PORT_INPUT
            shift 2
            ;;
        --db-ssl)
            DB_SSL_INPUT="yes"
            _bw_explicit "$1" DB_SSL_INPUT
            shift
            ;;
        --db-no-ssl)
            DB_SSL_INPUT="no"
            _bw_explicit "$1" DB_SSL_INPUT
            shift
            ;;
        --db-ssl-verify)
            DB_SSL_VERIFY_INPUT="yes"
            _bw_explicit "$1" DB_SSL_VERIFY_INPUT
            shift
            ;;
        --db-no-ssl-verify)
            DB_SSL_VERIFY_INPUT="no"
            print_warning "TLS server certificate verification DISABLED for the database connection."
            print_warning "Use --db-ssl-verify in production — the channel is vulnerable to MitM without it."
            _bw_explicit "$1" DB_SSL_VERIFY_INPUT
            shift
            ;;
        --db-skip-probe)
            DB_SKIP_PROBE="yes"
            _bw_explicit "$1" DB_SKIP_PROBE
            shift
            ;;
        --db-name)
            require_value "$1" "$2" "database name"
            if ! validate_db_identifier "$2"; then
                print_error "--db-name '$2' must match ^[A-Za-z_][A-Za-z0-9_]*$ (max 63 chars). SQL identifiers cannot contain spaces, quotes or shell metacharacters."
                exit 1
            fi
            DB_NAME_INPUT="$2"
            _bw_explicit "$1" DB_NAME_INPUT
            shift 2
            ;;
        --db-user)
            require_value "$1" "$2" "database user"
            if ! validate_db_identifier "$2"; then
                print_error "--db-user '$2' must match ^[A-Za-z_][A-Za-z0-9_]*$ (max 63 chars)."
                exit 1
            fi
            DB_USER_INPUT="$2"
            _bw_explicit "$1" DB_USER_INPUT
            shift 2
            ;;
        --db-password)
            require_value "$1" "$2" "password value"
            DB_PASSWORD_INPUT="$2"
            if ! validate_db_password "$DB_PASSWORD_INPUT"; then
                print_error "--db-password fails validation: 8+ chars, no quotes/backslashes, single line."
                exit 1
            fi
            _bw_explicit "$1" DB_PASSWORD_INPUT
            shift 2
            ;;
        --ui-admin-user)
            require_value "$1" "$2" "username value"
            if ! validate_ui_admin_username "$2"; then
                print_error "--ui-admin-user '$2' must match ^[A-Za-z0-9._-]+$ (max 64 chars)."
                exit 1
            fi
            UI_ADMIN_USERNAME_INPUT="$2"
            UI_ADMIN_CREATE="yes"
            _bw_implied "$1" UI_ADMIN_CREATE "a web UI admin account"
            _bw_explicit "$1" UI_ADMIN_USERNAME_INPUT
            shift 2
            ;;
        --ui-admin-password)
            require_value "$1" "$2" "password value"
            UI_ADMIN_PASSWORD_INPUT="$2"
            UI_ADMIN_CREATE="yes"
            if ! validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT"; then
                print_error "--ui-admin-password fails BunkerWeb rules: 8+ chars, one lowercase, one uppercase, one digit, one special, single line."
                exit 1
            fi
            _bw_implied "$1" UI_ADMIN_CREATE "a web UI admin account"
            _bw_explicit "$1" UI_ADMIN_PASSWORD_INPUT
            shift 2
            ;;
        --no-ui-admin)
            UI_ADMIN_CREATE="no"
            _bw_explicit "$1" UI_ADMIN_CREATE
            shift
            ;;
        --ui-https-selfsigned)
            UI_SELFSIGNED_INPUT="yes"
            _bw_explicit "$1" UI_SELFSIGNED_INPUT
            shift
            ;;
        --no-ui-https-selfsigned)
            UI_SELFSIGNED_INPUT="no"
            _bw_explicit "$1" UI_SELFSIGNED_INPUT
            shift
            ;;
        --ui-direct|--no-ui-reverse-proxy)
            # full only: expose the UI on its own port instead of behind BunkerWeb.
            UI_REVERSE_PROXY_INPUT="no"
            _bw_explicit "$1" UI_REVERSE_PROXY_INPUT
            shift
            ;;
        --ui-reverse-proxy)
            UI_REVERSE_PROXY_INPUT="yes"
            _bw_explicit "$1" UI_REVERSE_PROXY_INPUT
            shift
            ;;
        --ui-listen-ip)
            # full + --ui-direct: IPv4 the UI gunicorn listener binds to.
            require_value "$1" "$2" "IPv4"
            if ! validate_ipv4 "$2"; then
                print_error "$1 requires a valid IPv4 address (e.g. 10.0.0.5, 0.0.0.0)"
                exit 1
            fi
            UI_LISTEN_ADDR_INPUT="$2"
            _bw_explicit "$1" UI_LISTEN_ADDR_INPUT
            shift 2
            ;;
        --api-listen-ip)
            # IPv4 the bunkerweb-api (FastAPI) listener binds to.
            require_value "$1" "$2" "IPv4"
            if ! validate_ipv4 "$2"; then
                print_error "$1 requires a valid IPv4 address (e.g. 10.0.0.5, 0.0.0.0)"
                exit 1
            fi
            API_LISTEN_ADDR_INPUT="$2"
            _bw_explicit "$1" API_LISTEN_ADDR_INPUT
            shift 2
            ;;
        --ui-listen-port)
            require_value "$1" "$2" "port"
            if ! validate_port "$2"; then
                print_error "$1 requires a TCP port between 1 and 65535"
                exit 1
            fi
            UI_LISTEN_PORT_INPUT="$2"
            _bw_explicit "$1" UI_LISTEN_PORT_INPUT
            shift 2
            ;;
        --api-listen-port)
            require_value "$1" "$2" "port"
            if ! validate_port "$2"; then
                print_error "$1 requires a TCP port between 1 and 65535"
                exit 1
            fi
            API_LISTEN_PORT_INPUT="$2"
            _bw_explicit "$1" API_LISTEN_PORT_INPUT
            shift 2
            ;;
        --instances)
            require_value "$1" "$2" "instances value"
            BUNKERWEB_INSTANCES_INPUT="$2"
            _bw_explicit "$1" BUNKERWEB_INSTANCES_INPUT
            shift 2
            ;;
        --manager-ip)
            require_value "$1" "$2" "IP value"
            MANAGER_IP_INPUT="$2"
            _bw_explicit "$1" MANAGER_IP_INPUT
            shift 2
            ;;
        --server-ip)
            require_value "$1" "$2" "IP value"
            SERVER_IP_INPUT="$2"
            _bw_explicit "$1" SERVER_IP_INPUT
            shift 2
            ;;
        --dns-resolvers)
            require_value "$1" "$2" "resolver list"
            DNS_RESOLVERS_INPUT="$2"
            _bw_explicit "$1" DNS_RESOLVERS_INPUT
            shift 2
            ;;
        --no-api-https)
            API_LISTEN_HTTPS_INPUT="no"
            _bw_explicit "$1" API_LISTEN_HTTPS_INPUT
            shift
            ;;
        --api-https)
            API_LISTEN_HTTPS_INPUT="yes"
            _bw_explicit "$1" API_LISTEN_HTTPS_INPUT
            shift
            ;;
        --api|--enable-api)
            SERVICE_API=yes
            _bw_explicit "$1" SERVICE_API
            shift
            ;;
        --no-api)
            SERVICE_API=no
            _bw_explicit "$1" SERVICE_API
            shift
            ;;
        --backup-dir)
            require_value "$1" "$2" "directory path"
            BACKUP_DIRECTORY="$2"; shift 2 ;;
        --no-auto-backup)
            AUTO_BACKUP="no"; shift ;;
        --epel)
            INSTALL_EPEL="yes"
            _bw_explicit "$1" INSTALL_EPEL
            shift
            ;;
        --no-epel)
            INSTALL_EPEL="no"
            _bw_explicit "$1" INSTALL_EPEL
            shift
            ;;
        -q|--quiet)
            # Save original stdout/stderr on fd 3/4 BEFORE redirect — needed to surface
            # auto-gen DB/UI/Redis passwords at end of install (otherwise unrecoverable).
            exec 3>&1 4>&2
            # CLOEXEC fd 3/4: dpkg-preconfigure uses fd 3 for the debconf protocol;
            # a leaked fd 3 confuses its parser and prints debconf chatter on the operator's term.
            if command -v python3 >/dev/null 2>&1; then
                python3 -c '
import fcntl, os
for fd in (3, 4):
    try:
        flags = fcntl.fcntl(fd, fcntl.F_GETFD)
        fcntl.fcntl(fd, fcntl.F_SETFD, flags | fcntl.FD_CLOEXEC)
    except OSError:
        pass
' 2>/dev/null || true
            fi
            # shellcheck disable=SC2034  # consumed by show_final_info via :+ check
            QUIET_MODE="yes"
            # --quiet implies non-interactive — TUI prompts would hang waiting on input
            # while their output goes to /dev/null. Default-wizard rule same as --yes.
            INTERACTIVE_MODE="no"
            if [ -z "$ENABLE_WIZARD" ]; then
                ENABLE_WIZARD="yes"
            fi
            # _BW_OUT_FD/_BW_ERR_FD = real terminal for the show_final_info credentials block.
            _BW_OUT_FD=3
            _BW_ERR_FD=4
            export _BW_OUT_FD _BW_ERR_FD QUIET_MODE
            exec >/dev/null 2>&1
            shift
            ;;
        --dry-run)
            # Deferred: render after argv parse + validation so later flags aren't dropped
            # and invalid combos still surface their parse-time errors.
            DRY_RUN="yes"
            shift
            ;;
        *)
            print_error "Unknown option: $1"
            usage
            exit 1
            ;;
    esac
done

# Secrets may also arrive via environment variables (BW_*) instead of CLI flags.
# Unlike argv, env vars are not exposed in `ps` / /proc/PID/cmdline or in a parent
# shell's `set -x` trace. A CLI flag, when given, takes precedence. xtrace is
# suppressed around the reads so values never leak into a trace log (mirrors tui_password).
_bw_xtrace_was_on=no
case $- in *x*) _bw_xtrace_was_on=yes; set +x ;; esac
if [ -z "$DB_PASSWORD_INPUT" ] && [ -n "${BW_DB_PASSWORD:-}" ]; then
    if ! validate_db_password "$BW_DB_PASSWORD"; then
        print_error "BW_DB_PASSWORD fails validation: 8+ chars, no quotes/backslashes, single line."
        exit 1
    fi
    DB_PASSWORD_INPUT="$BW_DB_PASSWORD"
    _bw_explicit BW_DB_PASSWORD DB_PASSWORD_INPUT
fi
if [ -z "$UI_ADMIN_PASSWORD_INPUT" ] && [ -n "${BW_UI_ADMIN_PASSWORD:-}" ]; then
    if ! validate_ui_admin_password "$BW_UI_ADMIN_PASSWORD"; then
        print_error "BW_UI_ADMIN_PASSWORD fails BunkerWeb rules: 8+ chars, one lowercase, one uppercase, one digit, one special, single line."
        exit 1
    fi
    UI_ADMIN_PASSWORD_INPUT="$BW_UI_ADMIN_PASSWORD"
    _bw_explicit BW_UI_ADMIN_PASSWORD UI_ADMIN_PASSWORD_INPUT
fi
if [ -z "$REDIS_PASSWORD_INPUT" ] && [ -n "${BW_REDIS_PASSWORD:-}" ]; then
    _bw_explicit BW_REDIS_PASSWORD REDIS_PASSWORD_INPUT
fi
REDIS_PASSWORD_INPUT="${REDIS_PASSWORD_INPUT:-${BW_REDIS_PASSWORD:-}}"
# Existing Redis passwords go into a single variables.env record.
if [[ "$REDIS_PASSWORD_INPUT" == *$'\n'* || "$REDIS_PASSWORD_INPUT" == *$'\r'* ]]; then
    print_error "Redis password must be a single line (--redis-password or BW_REDIS_PASSWORD)."
    exit 1
fi
DOCKER_API_TOKEN_GENERATED="${DOCKER_API_TOKEN_GENERATED:-${BW_API_TOKEN:-}}"
DOCKER_DATABASE_URI="${DOCKER_DATABASE_URI:-${BW_DATABASE_URI:-}}"
[ -z "$DOCKER_DATABASE_URI" ] || DOCKER_DATABASE_URI_EXPLICIT="yes"
if [ "$_bw_xtrace_was_on" = yes ]; then set -x; fi
unset _bw_xtrace_was_on

# ---------------------------------------------------------------------------
# Post-argv validation — Linux-package install guards. Docker mode runs its own
# per-type validation in ask_docker_preferences, so this whole block is skipped
# when DOCKER_MODE=yes. (Kept un-indented to keep the diff reviewable.)
# ---------------------------------------------------------------------------
if [ "$DOCKER_MODE" != "yes" ]; then

if [ "$API_LISTEN_HTTPS_INPUT" = no ]; then
    print_error "--no-api-https requires --docker."
    exit 1
fi

if [ "$DOCKER_SYSLOG_EXPLICIT" = "yes" ]; then
    print_error "--syslog/--no-syslog require --docker."
    exit 1
fi

# The floating dev/testing (and 1.7-dev) builds are no longer published to the package
# repository: only versioned packages are. Docker images keep their testing tag.
case "$BUNKERWEB_VERSION" in
    dev|testing|*-dev|*-testing)
        print_error "No '$BUNKERWEB_VERSION' package is published: floating dev/testing builds are no longer shipped to the package repository."
        print_error "Install a published version instead, e.g. --version $DEFAULT_BUNKERWEB_VERSION (release candidates are published too), or use --docker --image-tag testing."
        exit 1
        ;;
esac

# Force wizard off for manager installations
if [ "$INSTALL_TYPE" = "manager" ]; then
    if [ "$ENABLE_WIZARD" = "yes" ]; then
        print_warning "Setup wizard cannot run in manager mode; disabling it."
    fi
    ENABLE_WIZARD="no"
fi

# Validate instances option usage
if [ -n "$BUNKERWEB_INSTANCES_INPUT" ] && [[ "$INSTALL_TYPE" != "manager" && "$INSTALL_TYPE" != "scheduler" ]]; then
    print_error "The --instances option can only be used with --manager or --scheduler-only installation types"
    exit 1
fi

# --ui-direct (expose the UI outside BunkerWeb) only applies to a full install.
if [ "$UI_REVERSE_PROXY_INPUT" = "no" ] && [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "full" ]; then
    print_error "--ui-direct only applies to --full installations (it exposes the UI directly instead of behind BunkerWeb)."
    exit 1
fi

# Direct UI exposure is incompatible with the setup wizard (which puts the UI behind BunkerWeb):
# force the wizard off here so the existing no-wizard path auto-creates the admin user.
# (INSTALL_TYPE may still be empty here = the 'full' default applied later in ask_deployment_platform.)
if [ "${INSTALL_TYPE:-full}" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ]; then
    if [ "$ENABLE_WIZARD" = "yes" ]; then
        print_warning "--ui-direct is incompatible with the setup wizard; disabling the wizard."
    fi
    ENABLE_WIZARD="no"
fi

# --ui-listen-ip / --ui-listen-port only apply to a direct full UI.
if [ -n "$UI_LISTEN_ADDR_INPUT" ] || [ -n "$UI_LISTEN_PORT_INPUT" ]; then
    if { [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "full" ]; } || [ "$UI_REVERSE_PROXY_INPUT" = "yes" ]; then
        print_error "--ui-listen-ip / --ui-listen-port only apply to --full with --ui-direct."
        exit 1
    fi
fi

# --api-listen-ip / --api-listen-port apply only where the installer writes api.env (full or --api-only).
if [ -n "$API_LISTEN_ADDR_INPUT" ] || [ -n "$API_LISTEN_PORT_INPUT" ]; then
    case "${INSTALL_TYPE:-full}" in
        full|api) : ;;
        *) print_error "--api-listen-ip / --api-listen-port apply only to --full or --api installs."; exit 1 ;;
    esac
fi

# Self-signed HTTPS on the UI listener is valid for --manager (start_manager_ui generates the
# cert), or for --full together with --ui-direct (gunicorn-native TLS on the exposed UI port).
# For --full behind BunkerWeb, the WAF terminates TLS, so the flag is rejected.
if [ "$UI_SELFSIGNED_INPUT" = "yes" ] && [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "manager" ]; then
    if [ "$INSTALL_TYPE" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ]; then
        : # full + --ui-direct → self-signed HTTPS on the UI listener
    else
        print_error "--ui-https-selfsigned requires --manager, or --full together with --ui-direct."
        print_error "For --${INSTALL_TYPE} behind BunkerWeb, let BunkerWeb terminate TLS (Let's Encrypt / custom cert)."
        exit 1
    fi
fi

# Inform about missing instances for manager/scheduler in non-interactive mode
if [ "$INTERACTIVE_MODE" = "no" ] && [[ "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "scheduler" ]] && [ -z "$BUNKERWEB_INSTANCES_INPUT" ]; then
    print_warning "No BunkerWeb instances configured. You can add workers later."
    print_status "See: https://docs.bunkerweb.io/1.6/integrations/#linux"
fi

if [ "$INTERACTIVE_MODE" = "no" ] && [ "$INSTALL_TYPE" = "worker" ] && [ -z "$MANAGER_IP_INPUT" ]; then
    print_error "The --manager-ip option is required when using --worker in non-interactive mode"
    print_error "Example: --worker --manager-ip 10.20.30.40"
    exit 1
fi

# Validate CrowdSec options usage
if [[ "$CROWDSEC_INSTALL" = "yes" || "$CROWDSEC_APPSEC_INSTALL" = "yes" ]] && [[ "$INSTALL_TYPE" = "worker" || "$INSTALL_TYPE" = "scheduler" || "$INSTALL_TYPE" = "ui" || "$INSTALL_TYPE" = "api" ]]; then
    print_error "CrowdSec options (--crowdsec, --crowdsec-appsec) can only be used with --full or --manager installation types"
    exit 1
fi

if { [ "$REDIS_INSTALL" = "yes" ] || [ -n "$REDIS_HOST_INPUT" ] || [ -n "$REDIS_PORT_INPUT" ] || [ -n "$REDIS_DATABASE_INPUT" ] || [ -n "$REDIS_USERNAME_INPUT" ] || [ -n "$REDIS_PASSWORD_INPUT" ] || [ -n "$REDIS_SSL_INPUT" ] || [ -n "$REDIS_SSL_VERIFY_INPUT" ] || [ -n "$REDIS_FLAVOR" ] || [ -n "$REDIS_BIND_INPUT" ]; } \
    && [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && -n "$INSTALL_TYPE" ]]; then
    print_error "Redis options (--redis, --redis-*) can only be used with --full or --manager installation types"
    exit 1
fi

# --redis-bind is meaningful only for manager mode (full stack stays on loopback).
if [ -n "$REDIS_BIND_INPUT" ] && [ "$INSTALL_TYPE" != "manager" ] && [ -n "$INSTALL_TYPE" ]; then
    print_error "The --redis-bind option only applies to --manager installations"
    exit 1
fi

# A local MySQL server is a Docker-only choice; on Linux MySQL is reached as an external database.
if [ "$DB_INSTALL" = "mysql" ]; then
    print_error "--database mysql installs a MySQL container and only works with --docker."
    print_error "On Linux use --database external --db-engine mysql, or --database mariadb / postgresql for a local server."
    exit 1
fi

# --database family — only allowed for full/manager
if [ -n "$DB_INSTALL" ] && [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && -n "$INSTALL_TYPE" ]]; then
    print_error "The --database / --db-* options only apply to --full or --manager installations"
    exit 1
fi

# UI admin creation — allowed for any install type with a UI service (full, manager, ui).
# Self-signed HTTPS still only makes sense on the manager-mode private listener.
if { [ -n "$UI_ADMIN_CREATE" ] || [ -n "$UI_ADMIN_USERNAME_INPUT" ] || [ -n "$UI_ADMIN_PASSWORD_INPUT" ]; } \
    && [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && "$INSTALL_TYPE" != "ui" && -n "$INSTALL_TYPE" ]]; then
    print_error "UI admin options (--ui-admin-*) only apply to --full, --manager or --ui-only installations"
    exit 1
fi

# External-DB inputs only make sense alongside --database external on full/manager.
if [ -n "$DB_EXTERNAL_ENGINE" ] || [ -n "$DB_HOST_INPUT" ] || [ -n "$DB_PORT_INPUT" ] || [ -n "$DB_SSL_INPUT" ] || [ -n "$DB_SSL_VERIFY_INPUT" ]; then
    if [ -n "$DB_INSTALL" ] && [ "$DB_INSTALL" != "external" ]; then
        print_error "--db-engine/--db-host/--db-port/--db-ssl* require --database external"
        exit 1
    fi
fi

# python3 pre-flight — every DATABASE_URI path uses urlencode_dsn_part (urllib.parse.quote).
# Fail at parse time, not after install_mariadb/install_postgresql has bootstrapped the DB.
case "$DB_INSTALL" in
    external|mariadb|postgresql)
        if ! command -v python3 >/dev/null 2>&1; then
            print_error "--database $DB_INSTALL requires python3 to safely URL-encode database credentials."
            print_error "Install python3 (apt install python3 / dnf install python3) and retry."
            exit 1
        fi
        ;;
esac

# Non-interactive guardrails — silent installs must not end up unusable.
# 1. --yes --database external without min inputs → fail fast.
# 2. --yes --no-wizard + UI install + no --ui-admin-* → auto-create admin (password printed at end).
if [ "$INTERACTIVE_MODE" = "no" ]; then
    if [ "$DB_INSTALL" = "external" ]; then
        _bw_missing=()
        [ -z "$DB_EXTERNAL_ENGINE" ] && _bw_missing+=(--db-engine)
        [ -z "$DB_HOST_INPUT" ]       && _bw_missing+=(--db-host)
        [ -z "$DB_PASSWORD_INPUT" ]   && _bw_missing+=(--db-password)
        if [ "${#_bw_missing[@]}" -gt 0 ]; then
            print_error "--database external in non-interactive mode requires: ${_bw_missing[*]}"
            exit 1
        fi
        unset _bw_missing
    fi

    if [ "$ENABLE_WIZARD" = "no" ] \
        && [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "ui" || "$INSTALL_TYPE" = "manager" || -z "$INSTALL_TYPE" ]] \
        && [ "${UI_ADMIN_CREATE:-}" != "no" ] \
        && [ -z "$UI_ADMIN_USERNAME_INPUT" ] \
        && [ -z "$UI_ADMIN_PASSWORD_INPUT" ] \
        && [ "$UI_ADMIN_CREATE" != "yes" ]; then
        print_warning "Wizard disabled + non-interactive + no --ui-admin-* flags."
        print_warning "Auto-creating admin user with a generated password (printed at the end of install)."
        UI_ADMIN_CREATE="yes"
    fi

    # 3. --yes + local DB without --db-password → install_mariadb/install_postgresql will
    #    auto-gen (32 chars). Warn now; final credentials block surfaces it via _BW_OUT_FD under --quiet.
    if { [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ]; } \
        && [ -z "$DB_PASSWORD_INPUT" ]; then
        print_warning "Local ${DB_INSTALL} install + non-interactive + no --db-password."
        print_warning "Auto-generating database password (printed at the end of install)."
    fi
fi

fi  # end DOCKER_MODE != yes — Linux-package post-argv guards

if [ "$DOCKER_MODE" = "yes" ]; then
    _docker_refuse_sqlite
    if [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != full ]; then _docker_resolve_crowdsec; fi
fi

if [ "$DOCKER_MODE" = "yes" ] && [ "$DOCKER_SYSLOG" = "yes" ] \
    && [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "full" ]; then
    print_error "--syslog only applies to Full Docker installations (standard or autoconf)."
    exit 1
fi

# Deferred --dry-run summary — after argv parse + guards. Exits 0 on success.
if [ "$DRY_RUN" = "yes" ]; then
    # Restore operator's stdout via _BW_OUT_FD (was /dev/null under --quiet); branch exits after.
    [ -n "${_BW_OUT_FD:-}" ] && exec >&"${_BW_OUT_FD}"
    echo "Dry run mode - would install BunkerWeb $BUNKERWEB_VERSION"
    # Docker mode: report the compose plan and exit. Skip the host-OS gate —
    # docker mode runs on any Linux with Docker installed.
    if [ "$DOCKER_MODE" = "yes" ]; then
        # NOTE: top-level block — no 'local'; _dt is a throwaway global (we exit 0).
        _docker_resolve_project_dir
        if [ -f "$DOCKER_COMPOSE_FILE" ] && _recorded=$(_docker_marker_type) && [ -n "$_recorded" ]; then
            DOCKER_STACK_DETECTED=yes
            INSTALL_TYPE="${INSTALL_TYPE:-$_recorded}"
            if [ -z "$DOCKER_AUTOCONF" ] && grep -q '^  bw-autoconf:' "$DOCKER_COMPOSE_FILE"; then DOCKER_AUTOCONF=yes; fi
            _docker_load_existing_env
        fi
        INSTALL_TYPE="${INSTALL_TYPE:-full}"
        _dt="$INSTALL_TYPE"
        _docker_default_ports
        _docker_validate_db_options
        _docker_resolve_options
        _docker_check_instance_scheme
        _docker_resolve_crowdsec
        _dd="$(_docker_requested_db_engine)"; _dd="${_dd:-mariadb}"
        case "$_dd" in
            external) _dd_text="external (existing server, DATABASE_URI)" ;;
            *)        _dd_text="$(_docker_db_label "$_dd") (bundled bw-db container)" ;;
        esac
        echo "Deployment platform: docker (compose stack)"
        echo "Installation type: ${_dt}"
        [ "$_dt" = "full" ] && echo "Autoconf integration: ${DOCKER_AUTOCONF:-no}"
        if [ "$_dt" = "full" ]; then
            _ds="${DOCKER_SYSLOG:-$DOCKER_SYSLOG_SAVED}"
            if [ "$DOCKER_STACK_DETECTED" = yes ] && [ -z "$_ds" ]; then _ds=no; fi
            [ -n "$_ds" ] || { [ "$INTERACTIVE_MODE" = "yes" ] && _ds="prompt (default: yes)" || _ds="no"; }
            echo "Local Web UI log collection: $_ds"
            if [ "$DOCKER_STACK_DETECTED" != yes ] && [ -z "$DOCKER_CROWDSEC_FLAG" ] && [ "$INTERACTIVE_MODE" = yes ] && [ "$DOCKER_SYSLOG" != no ]; then
                echo "CrowdSec and AppSec: prompt (default: yes)"
            else
                echo "CrowdSec: $CROWDSEC_INSTALL (AppSec: $CROWDSEC_APPSEC_INSTALL)"
            fi
        fi
        if [ -n "$DOCKER_SETTINGS_CHANGE" ] && [ "$BUNKERWEB_VERSION_EXPLICIT" != yes ] && [ -z "$DOCKER_IMAGE_TAG" ]; then
            DOCKER_IMAGE_TAG="$DOCKER_INSTALLED_TAG"
        fi
        echo "Image tag: $(derive_docker_image_tag "${DOCKER_IMAGE_TAG:-$BUNKERWEB_VERSION}")"
        echo "Compose directory: ${DOCKER_PROJECT_DIR:-$(pwd -P)}"
        case "$_dt" in
            full)      echo "Services: bunkerweb, bw-scheduler, bw-ui$([ "$_dd" = external ] || echo ", bw-db")$(_docker_redis_service)$([ "$_ds" = "yes" ] && echo ", bw-syslog")$([ "$CROWDSEC_INSTALL" = yes ] && echo ", crowdsec")"
                       [ "${DOCKER_AUTOCONF:-no}" = "yes" ] && echo "         + bw-autoconf, bw-docker"
                       echo "Database: $_dd_text"
                       echo "Host ports: ${DOCKER_HTTP_PORT} (HTTP), ${DOCKER_HTTPS_PORT} (HTTPS/QUIC)" ;;
            manager)   echo "Services: bw-scheduler, bw-ui$([ "$_dd" = external ] || echo ", bw-db")$(_docker_redis_service)"
                       echo "Database: $_dd_text"
                       echo "Host ports: ${DOCKER_UI_PORT} (Web UI)"
                       echo "Requires: remote worker IPs, shared API token" ;;
            worker)    echo "Services: bunkerweb"
                       echo "Host ports: ${DOCKER_HTTP_PORT} (HTTP), ${DOCKER_HTTPS_PORT} (HTTPS/QUIC), ${DOCKER_API_PORT} (API)"
                       echo "Requires: manager IP(s), shared API token" ;;
            scheduler) echo "Services: bw-scheduler, redis"
                       echo "Database: external (DATABASE_URI required)"
                       echo "Requires: remote worker IPs, shared API token" ;;
            ui)        echo "Services: bw-ui"
                       echo "Host ports: ${DOCKER_UI_PORT} (Web UI)"
                       echo "Database: external (DATABASE_URI required)" ;;
            api)       echo "Services: bw-api"
                       echo "Host ports: ${DOCKER_FASTAPI_PORT} (FastAPI)"
                       echo "Database: external (DATABASE_URI required)" ;;
        esac
        case "$_dt" in full|manager) echo "Redis: $(_docker_redis_summary)" ;; esac
        if [ "$SERVICE_API" = yes ]; then echo "bw-api (HTTP): ${API_LISTEN_ADDR_INPUT:-all interfaces}:$DOCKER_FASTAPI_PORT"; fi
        if [[ "$_dt" = manager || "$_dt" = ui || "$UI_REVERSE_PROXY_INPUT" = no ]]; then
            echo "Web UI (HTTP): ${UI_LISTEN_ADDR_INPUT:-all interfaces}:$DOCKER_UI_PORT"
        elif [ "$_dt" = full ]; then
            echo "Web UI setup proxy: $ENABLE_WIZARD"
        fi
        [ -z "$DNS_RESOLVERS_INPUT" ] || echo "Docker DNS upstreams: $DNS_RESOLVERS_INPUT"
        [ "$API_LISTEN_HTTPS_INPUT" != yes ] || echo "Internal API: HTTPS (5443)"
        echo "Pull images: ${DOCKER_PULL}"
        echo "Wait timeout: ${DOCKER_WAIT_TIMEOUT}s"
        echo "(dry run — required flags such as --api-token / --database-uri / --manager-ip are not validated here)"
        exit 0
    fi
    detect_os
    check_supported_os
    echo "Installation type: ${INSTALL_TYPE:-full}"
    echo "NGINX version: $NGINX_VERSION"
    # Wizard label per mode (manager off, worker/scheduler/api n/a).
    case "${INSTALL_TYPE:-full}" in
        manager)               echo "Setup wizard: disabled (manager mode)" ;;
        worker|scheduler|api)  echo "Setup wizard: n/a (this mode)" ;;
        *)                     echo "Setup wizard: ${ENABLE_WIZARD:-auto}" ;;
    esac
    echo "CrowdSec: ${CROWDSEC_INSTALL:-no}"
    if [ "$REDIS_INSTALL" = "yes" ]; then
        echo "Redis: yes (local install, flavor=${REDIS_FLAVOR:-redis})"
        if [ -n "$REDIS_BIND_INPUT" ]; then
            echo "Redis bind: $REDIS_BIND_INPUT"
        fi
        echo "Redis password: ${REDIS_AUTOPASS}"
    elif [ -n "$REDIS_HOST_INPUT" ]; then
        echo "Redis: yes (existing server)"
    else
        echo "Redis: no"
    fi
    if [ -n "$REDIS_HOST_INPUT" ]; then
        echo "Redis host: $REDIS_HOST_INPUT"
    fi
    echo "Database: ${DB_INSTALL:-prompt}"
    if [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ]; then
        echo "  db name: $DB_NAME_INPUT"
        echo "  db user: $DB_USER_INPUT"
        if [ -n "$DB_PASSWORD_INPUT" ]; then
            echo "  db password: <provided>"
        else
            echo "  db password: <auto-generate>"
        fi
    elif [ "$DB_INSTALL" = "external" ]; then
        echo "  db engine: ${DB_EXTERNAL_ENGINE:-<prompt>}"
        echo "  db host:   ${DB_HOST_INPUT:-<prompt>}"
        echo "  db port:   ${DB_PORT_INPUT:-<default>}"
        echo "  db name:   $DB_NAME_INPUT"
        echo "  db user:   $DB_USER_INPUT"
        if [ -n "$DB_PASSWORD_INPUT" ]; then
            echo "  db password: <provided>"
        else
            echo "  db password: <prompt>"
        fi
        if [ "$DB_SSL_INPUT" = "yes" ]; then
            if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                echo "  db ssl:    yes (no verify)"
            else
                echo "  db ssl:    yes (verify)"
            fi
        else
            echo "  db ssl:    ${DB_SSL_INPUT:-no}"
        fi
    fi
    echo "UI admin user: ${UI_ADMIN_CREATE:-prompt}${UI_ADMIN_USERNAME_INPUT:+ ($UI_ADMIN_USERNAME_INPUT)}"
    if [ -n "$UI_SELFSIGNED_INPUT" ]; then
        echo "UI HTTPS self-signed: $UI_SELFSIGNED_INPUT"
    fi
    if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
        echo "BunkerWeb instances: $BUNKERWEB_INSTANCES_INPUT"
    fi
    if [ -n "$MANAGER_IP_INPUT" ]; then
        echo "Manager IP: $MANAGER_IP_INPUT"
    fi
    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        echo "DNS resolvers: $DNS_RESOLVERS_INPUT"
    fi
    if [ -n "$API_LISTEN_HTTPS_INPUT" ]; then
        echo "API HTTPS: $API_LISTEN_HTTPS_INPUT"
    fi
    exit 0
fi
