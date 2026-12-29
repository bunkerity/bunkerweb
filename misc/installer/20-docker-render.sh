# ---------------------------------------------------------------------------
# Docker install mode — compose/.env rendering, stack lifecycle, orchestration.
# Reached only when INSTALL_TYPE=docker; see docker_install_flow().
# ---------------------------------------------------------------------------

# Reject values that cannot live safely in the docker-compose .env file:
# a literal '$' would be taken as interpolation, a "'" breaks any quoting we
# might add later, a trailing '\' is a line continuation in some .env parsers,
# a newline or carriage return splits the KEY=VALUE line, whitespace followed by '#'
# starts a comment in an unquoted value (Compose cuts the value there), and leading or
# trailing whitespace is trimmed by Compose. Returns 0 if safe.
validate_docker_env_value() {
    local v="$1"
    case "$v" in
        *'$'*|*"'"*|*'"'*|*\\*) return 1 ;;
        *$'\n'*|*$'\r'*)          return 1 ;;
        *[[:space:]]'#'*)         return 1 ;;
        [[:space:]]*|*[[:space:]]) return 1 ;;
    esac
    return 0
}

# Thin wrapper so every compose call targets the same project. --project-directory
# pins where the .env file is read from, ignoring any stray .env / override file
# or COMPOSE_* env var in the operator's current working directory. -p pins the
# project name: an exported COMPOSE_PROJECT_NAME would otherwise win over the .env
# file, and Compose would act on another project than the one _docker_project_name
# gives to the volume check, the .env and the labels the installer looks up.
# Compose also takes a variable exported in the operator's shell over the same variable in the .env, so every
# name the .env defines is removed from Compose's environment: what the installer wrote is what the services get.
# COMPOSE_ENV_FILES would read another file instead of that .env and COMPOSE_DISABLE_ENV_FILE none at all,
# COMPOSE_REMOVE_ORPHANS would remove containers the installer never asked to remove, COMPOSE_COMPATIBILITY would
# rename them: none of them may steer these calls.
_docker_compose() {
    local _name _drop=()
    if [ -f "$DOCKER_ENV_FILE" ]; then
        while IFS= read -r _name; do _drop+=(-u "$_name"); done < <(_docker_env_names "$DOCKER_ENV_FILE")
    fi
    env -u COMPOSE_ENV_FILES -u COMPOSE_DISABLE_ENV_FILE -u COMPOSE_REMOVE_ORPHANS -u COMPOSE_COMPATIBILITY ${_drop[@]+"${_drop[@]}"} \
        docker compose -p "$(_docker_project_name)" --project-directory "$DOCKER_PROJECT_DIR" -f "$DOCKER_COMPOSE_FILE" "$@"
}

# The variable names a .env file defines, one per line: KEY=..., export KEY=..., blanks around the name. Names only,
# so a value Compose would reject can never keep a name out of the list. The Docker client connection settings are
# never listed, whatever the .env holds: the lookups of the installer (docker ps, volume ls) read them from the shell,
# so Compose must read the same ones or it talks to another daemon than the one that was checked.
_docker_env_names() {
    awk '
        {
            line = $0
            sub(/^[[:space:]]+/, "", line)
            sub(/^export[[:space:]]+/, "", line)
            if (match(line, /^[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=/)) {
                name = substr(line, 1, RLENGTH - 1)
                sub(/[[:space:]]+$/, "", name)
                if (name !~ /^DOCKER_(HOST|CONTEXT|CONFIG|TLS|TLS_VERIFY|CERT_PATH)$/) print name
            }
        }
    ' "$1"
}

# Derive a Compose project name from the compose directory's basename, so each
# folder is an isolated stack (its containers, networks and volumes are all
# prefixed with it). This is what lets a manager and several workers co-exist
# on one host — one folder each. Sanitized to the Compose project-name grammar.
_docker_project_name() {
    local b
    # An existing stack's project name is load-bearing: every volume and network
    # it owns is prefixed with it, so recomputing it from a directory that was
    # renamed (or from /root after the operator followed our own "--compose-dir
    # /opt/bunkerweb-docker" advice) would silently orphan bw-data / bw-storage.
    # _docker_load_existing_env pins the recorded value; honour it verbatim.
    if [ -n "$DOCKER_PROJECT_NAME" ]; then
        printf '%s' "$DOCKER_PROJECT_NAME"
        return 0
    fi
    b=$(basename "$DOCKER_PROJECT_DIR" 2>/dev/null | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9_-' '-')
    b=${b#-}; b=${b%-}
    [ -z "$b" ] && b="bunkerweb"
    case "$b" in [a-z0-9]*) : ;; *) b="bw-${b}" ;; esac
    printf '%s' "$b"
}

# Database engine of a full/manager stack: mariadb (the default and what every
# stack generated before the choice existed runs), mysql, postgresql, or
# external (no database container, DATABASE_URI points at an existing server).
_docker_db_engine() {
    printf '%s' "${DOCKER_DB_ENGINE:-mariadb}"
}

# Display name of an engine for prompts and result messages.
_docker_db_label() {
    case "${1:-$(_docker_db_engine)}" in
        mariadb)    printf 'MariaDB' ;;
        mysql)      printf 'MySQL' ;;
        postgresql) printf 'PostgreSQL' ;;
        external)   printf 'an external database' ;;
    esac
}

# One-line database description for the configuration recap (never a credential).
_docker_db_summary() {
    case "$(_docker_db_engine)" in
        external) printf 'external (DATABASE_URI)' ;;
        *)        printf '%s (bundled bw-db)' "$(_docker_db_label)" ;;
    esac
}

# The engine the operator asked for on this run, or nothing: --database wins,
# then an explicit --database-uri (which can only mean an external database).
_docker_requested_db_engine() {
    if [ -n "$DB_INSTALL" ]; then
        printf '%s' "$DB_INSTALL"
    elif [ "$DOCKER_DATABASE_URI_EXPLICIT" = "yes" ]; then
        printf 'external'
    fi
}

# True for a SQLAlchemy URI of the SQLite dialect: the scheme is case-insensitive and may carry
# a driver (sqlite+pysqlite://, SQLite+aiosqlite://). Leading blanks do not hide it.
_docker_uri_is_sqlite() {
    local _u="${1#"${1%%[![:space:]]*}"}"
    _u="${_u%%:*}"
    _u="${_u,,}"
    [ "${_u%%+*}" = "sqlite" ]
}

# Docker has no SQLite option: the scheduler, the Web UI and autoconf run in
# separate containers and need one database server they all reach. That holds for
# every Docker install type and for a SQLite DATABASE_URI as much as for --database
# none: each container (or each host, for a scheduler/ui/api install) would open its
# own local file. The URI itself is never printed, it may hold a password.
_docker_refuse_sqlite() {
    local _what=""
    if [ "$DB_INSTALL" = "none" ]; then
        _what="--database none (SQLite)"
    elif _docker_uri_is_sqlite "$DOCKER_DATABASE_URI"; then
        _what="A SQLite DATABASE_URI"
    else
        return 0
    fi
    print_error "${_what} is not available with --docker: the scheduler, the Web UI and autoconf run in separate containers and need a database server they all reach."
    print_error "Use --database mariadb (default), mysql, postgresql or external, or a --database-uri of a MariaDB, MySQL or PostgreSQL server."
    exit 1
}

# DATABASE_URI scheme and bundled-container wiring per engine. Image, tag and
# environment follow misc/integrations/docker.{mysql,postgres}.yml; MariaDB is
# the block inside each stack template below.
_docker_db_service_block() {
    case "$1" in
        mysql)
            cat <<'BLOCK'
  bw-db:
    image: mysql:9
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "${MYSQL_PASSWORD}"
    volumes:
      - bw-data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "mysqladmin", "ping", "-h", "127.0.0.1", "--silent"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db
BLOCK
            ;;
        postgresql)
            cat <<'BLOCK'
  bw-db:
    image: postgres:18-alpine
    environment:
      POSTGRES_USER: "bunkerweb"
      POSTGRES_PASSWORD: "${POSTGRES_PASSWORD}"
      POSTGRES_DB: "db"
    volumes:
      - bw-data:/var/lib/postgresql
    healthcheck:
      test: ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "bunkerweb", "-d", "db"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db
BLOCK
            ;;
    esac
}

# shellcheck disable=SC2016  # ${VAR} is literal text for Compose to interpolate from .env.
_docker_db_uri_line() {
    case "$1" in
        mysql)      printf '%s' 'mysql+pymysql://bunkerweb:${MYSQL_PASSWORD}@bw-db:3306/db' ;;
        postgresql) printf '%s' 'postgresql://bunkerweb:${POSTGRES_PASSWORD}@bw-db:5432/db' ;;
        external)   printf '%s' '${DATABASE_URI}' ;;
    esac
}

# Rewrite the database parts of a rendered full/manager compose file for a
# non-MariaDB engine. The three templates carry the MariaDB wiring, so the
# default output is untouched; this runs after the syslog patch, which anchors
# on the MariaDB service. External: no bw-db service, volume or network.
_docker_apply_database_engine() {
    local _engine _tmp
    _engine=$(_docker_db_engine)
    [ "$_engine" != "mariadb" ] || return 0
    _tmp=$(mktemp "${DOCKER_COMPOSE_FILE}.XXXXXX") || return 1
    BW_DB_BLOCK=$(_docker_db_service_block "$_engine") BW_DB_URI=$(_docker_db_uri_line "$_engine") BW_DB_EXTERNAL=$([ "$_engine" = external ] && echo yes || echo no) \
        awk '
        BEGIN { external = ENVIRON["BW_DB_EXTERNAL"] == "yes" }
        /^[^ #]/ { section = $0 }
        /^  DATABASE_URI: "mariadb\+pymysql:/ { print "  DATABASE_URI: \"" ENVIRON["BW_DB_URI"] "\""; next }
        section ~ /^services:/ && /^  bw-db:$/ {
            in_db = 1
            if (!external) print ENVIRON["BW_DB_BLOCK"]
            next
        }
        in_db {
            if ($0 != "") next
            in_db = 0
            if (!external) print
            next
        }
        external && /^      - bw-db$/ { next }
        external && section ~ /^volumes:/ && /^  bw-data:$/ { next }
        external && section ~ /^networks:/ && /^  bw-db:$/ { next }
        { print }
    ' "$DOCKER_COMPOSE_FILE" > "$_tmp" || { rm -f "$_tmp"; return 1; }
    mv -f "$_tmp" "$DOCKER_COMPOSE_FILE"
}

# The database lines of the full/manager .env. MariaDB keeps MARIADB_PASSWORD and
# no engine line, so a stack generated before the choice existed is unchanged.
_docker_env_db_block() {
    case "$(_docker_db_engine)" in
        mysql)
            printf 'BW_DB_ENGINE=mysql\n'
            printf 'MYSQL_PASSWORD=%s\n' "$DOCKER_DB_PASSWORD_GENERATED"
            ;;
        postgresql)
            printf 'BW_DB_ENGINE=postgresql\n'
            printf 'POSTGRES_PASSWORD=%s\n' "$DOCKER_DB_PASSWORD_GENERATED"
            ;;
        external)
            printf 'BW_DB_ENGINE=external\n'
            printf 'DATABASE_URI=%s\n' "$DOCKER_DATABASE_URI"
            ;;
        *) printf 'MARIADB_PASSWORD=%s\n' "$DOCKER_DB_PASSWORD_GENERATED" ;;
    esac
}

_docker_env_options() {
    if [ "$INSTALL_TYPE" = full ]; then
        if [ "$SERVICE_API" = yes ]; then
            printf 'BW_INSTALL_FASTAPI=yes\nAPI_USERNAME=%s\nAPI_PASSWORD=%s\nFASTAPI_PORT=%s\n' "$API_USERNAME_INPUT" "$API_PASSWORD_INPUT" "$DOCKER_FASTAPI_PORT"
        fi
        if [ "$UI_REVERSE_PROXY_INPUT" = no ]; then
            printf 'BW_INSTALL_UI_DIRECT=yes\nUI_PORT=%s\n' "$DOCKER_UI_PORT"
        fi
    fi
    if [[ "$ENABLE_WIZARD" = no && ( "$INSTALL_TYPE" = manager || ( "$INSTALL_TYPE" = full && "$UI_REVERSE_PROXY_INPUT" != no ) ) ]]; then
        printf 'BW_INSTALL_WIZARD=no\n'
    fi
    if [ -n "$API_LISTEN_ADDR_INPUT" ]; then printf '_BW_FASTAPI_BIND=%s\n' "$API_LISTEN_ADDR_INPUT"; fi
    if [ -n "$UI_LISTEN_ADDR_INPUT" ]; then printf '_BW_UI_BIND=%s\n' "$UI_LISTEN_ADDR_INPUT"; fi
    if [ -n "$DNS_RESOLVERS_INPUT" ]; then printf 'BW_INSTALL_DNS=%s\n' "$DNS_RESOLVERS_INPUT"; fi
    if [ "$API_LISTEN_HTTPS_INPUT" = yes ]; then printf 'BW_INSTALL_API_HTTPS=yes\n'; fi
    [ -n "$DOCKER_REDIS" ] || return 0
    printf 'BW_INSTALL_REDIS=%s\n' "$DOCKER_REDIS"
    case "$DOCKER_REDIS" in
        external)
            printf '_BW_REDIS_HOST=%s\n_BW_REDIS_PORT=%s\n_BW_REDIS_DATABASE=%s\n' "$REDIS_HOST_INPUT" "$REDIS_PORT_INPUT" "$REDIS_DATABASE_INPUT"
            printf '_BW_REDIS_USERNAME=%s\n_BW_REDIS_PASSWORD=%s\n' "$REDIS_USERNAME_INPUT" "$REDIS_PASSWORD_INPUT"
            printf '_BW_REDIS_SSL=%s\n_BW_REDIS_SSL_VERIFY=%s\n' "$REDIS_SSL_INPUT" "$REDIS_SSL_VERIFY_INPUT" ;;
        redis|valkey)
            printf '_BW_REDIS_MAXMEMORY=%s\n_BW_REDIS_POLICY=%s\n' "$REDIS_MAXMEMORY_MB" "$REDIS_MAXMEMORY_POLICY"
            if [ "$INSTALL_TYPE" = manager ]; then
                printf '_BW_REDIS_BIND=%s\n_BW_REDIS_HOST=%s\n_BW_REDIS_PASSWORD=%s\n' "$REDIS_BIND_INPUT" "$REDIS_HOST_INPUT" "$REDIS_PASSWORD_INPUT"
            fi ;;
    esac
}

# Apply after the database and log collector rewrites, which use the original service and volume anchors.
_docker_apply_options() {
    if [ -z "$DOCKER_REDIS$DNS_RESOLVERS_INPUT$UI_LISTEN_ADDR_INPUT$API_LISTEN_ADDR_INPUT" ] &&
        [ "$API_LISTEN_HTTPS_INPUT" != yes ] && [ "$UI_ADMIN_CREATE" != no ] && [ "$ENABLE_WIZARD" != no ]; then return 0; fi
    local tmp
    tmp=$(mktemp "${DOCKER_COMPOSE_FILE}.XXXXXX") || return 1
    # shellcheck disable=SC2016  # Compose resolves placeholders. The server reads its password on stdin.
    awk -v mode="$DOCKER_REDIS" -v kind="$INSTALL_TYPE" -v memory="$REDIS_MAXMEMORY_MB" -v policy="$REDIS_MAXMEMORY_POLICY" \
        -v dns="$DNS_RESOLVERS_INPUT" -v https="$API_LISTEN_HTTPS_INPUT" \
        -v api="$SERVICE_API" -v api_bind="$API_LISTEN_ADDR_INPUT" -v ui_bind="$UI_LISTEN_ADDR_INPUT" \
        -v wizard="$ENABLE_WIZARD" -v admin="$UI_ADMIN_CREATE" -v db="$(_docker_db_engine)" '
        BEGIN {
            remote = mode == "external"
            omit = remote || mode == "off"
            publish = kind == "manager" && !omit && mode != ""
            count = split(dns, ips, " ")
            add_api = kind == "full" && api == "yes"
            direct = kind == "full" && ui_bind != ""
        }
        /^  [^ ]/ { service = $1 }
        /^  DATABASE_URI:/ { database = $0 }
        /^  AUTOCONF_MODE: "yes"/ { autoconf = 1 }
        /^  bw-ui:$/ && add_api {
            print "  bw-api:"
            print "    image: bunkerity/bunkerweb-api:${BW_TAG}"
            print "    labels:"
            print "      com.bunkerweb.installer: \"install-bunkerweb.sh\""
            print "      io.bunkerweb.installer.component: \"api\""
            print "    ports:"
            print "      - \"${_BW_FASTAPI_BIND:?Missing FastAPI bind}:${FASTAPI_PORT}:8888/tcp\""
            print "    environment:"
            print "    " database
            if (autoconf) print "      AUTOCONF_MODE: \"yes\""
            print "      API_USERNAME: \"${API_USERNAME:?Missing API username}\""
            print "      API_PASSWORD: \"${API_PASSWORD:?Missing API password}\""
            print "    volumes:"
            print "      - bw-api-data:/data"
            print "    restart: \"unless-stopped\""
            print "    networks:"
            print "      - bw-universe"
            if (db != "external") print "      - bw-db"
            print ""
        }
        /^volumes:$/ && add_api { print; print "  bw-api-data:"; skip = 0; next }
        /^      UI_HOST:/ && wizard == "no" { print "      UI_HOST: \"\" # Setup proxy disabled"; next }
        service == "bw-ui:" && admin == "no" && /^      ADMIN_USERNAME:/ { print "      # Admin provisioning disabled"; next }
        service == "bw-ui:" && admin == "no" && /^      (ADMIN_USERNAME|ADMIN_PASSWORD|OVERRIDE_ADMIN_CREDS):/ { next }
        service == "bw-ui:" && direct && /^    environment:$/ {
            # Keep existing wizard-created proxies to bw-ui:7000 disconnected.
            print "    ports:"
            print "      - \"${_BW_UI_BIND:?Missing UI bind}:${UI_PORT}:7001/tcp\""
            print
            print "      UI_LISTEN_PORT: \"7001\""
            next
        }
        kind != "full" && ui_bind != "" { sub(/[$]\{UI_PORT\}/, "${_BW_UI_BIND:?Missing UI bind}:${UI_PORT}") }
        kind == "api" && api_bind != "" { sub(/[$]\{FASTAPI_PORT\}/, "${_BW_FASTAPI_BIND:?Missing FastAPI bind}:${FASTAPI_PORT}") }
        /^  redis:$/ && omit { skip = 1 }
        /^volumes:$/ { skip = 0 }
        skip { next }
        /^  redis-data:$/ && omit { next }
        /^      USE_REDIS:/ && mode == "off" { print "      USE_REDIS: \"no\""; next }
        /^      REDIS_HOST:/ && (omit || publish) {
            if (remote || publish) {
                print "      REDIS_HOST: \"${_BW_REDIS_HOST:?Missing Redis host}\""
                print "      REDIS_PASSWORD: \"${_BW_REDIS_PASSWORD" (publish ? ":?Missing Redis password" : "") "}\""
            }
            if (remote) {
                n = split("PORT DATABASE USERNAME SSL SSL_VERIFY", keys, " ")
                for (i = 1; i <= n; i++) print "      REDIS_" keys[i] ": \"${_BW_REDIS_" keys[i] "}\""
            }
            next
        }
        /^    image: redis:8-alpine$/ && mode != "" {
            print "    image: " (mode == "valkey" ? "valkey/valkey" : "redis") ":8-alpine"
            if (publish) {
                print "    ports:"
                print "      - \"${_BW_REDIS_BIND:?Missing Redis bind}:6379:6379/tcp\""
                print "    environment:"
                print "      REDIS_PASSWORD: \"${_BW_REDIS_PASSWORD:?Missing Redis password}\""
            }
            next
        }
        service == "redis:" && mode != "" && /^    command: >$/ && publish {
            print "    command:"
            print "      - sh"
            print "      - -ec"
            print "      - |"
            print "        exec docker-entrypoint.sh " mode "-server - --maxmemory " memory "mb --maxmemory-policy " policy " --save 60 1000 --appendonly yes <<EOF"
            print "        requirepass $${REDIS_PASSWORD:?Missing Redis password}"
            print "        EOF"
            command = 1
            next
        }
        /^    volumes:/ { command = 0 }
        command { next }
        mode == "valkey" { sub(/redis-data:/, "valkey-data:"); sub(/redis-server/, "valkey-server") }
        mode != "" && /^      --maxmemory / { $0 = "      --maxmemory " memory "mb" }
        mode != "" && /^      --maxmemory-policy / { $0 = "      --maxmemory-policy " policy }
        /^    image: bunkerity\/bunkerweb:/ && dns != "" {
            print
            print "    dns:"
            for (i = 1; i <= count; i++) print "      - \"" ips[i] "\""
            next
        }
        https == "yes" {
            sub(/5000\/tcp/, "5443/tcp")
            sub(/TCP port 5000/, "TCP port 5443")
            if (/^    environment:$/ && (service == "bunkerweb:" || service == "bw-scheduler:")) {
                print
                print "      API_LISTEN_HTTPS: \"yes\""
                print "      API_HTTPS_PORT: \"5443\""
                next
            }
        }
        { print }
    ' "$DOCKER_COMPOSE_FILE" > "$tmp" || { rm -f "$tmp"; return 1; }
    mv -f "$tmp" "$DOCKER_COMPOSE_FILE"
}

# The Web UI credential + secret block, shared by the full/manager/ui .env.
# stdout — called inside render_docker_env's redirected { } block.
_docker_env_admin_block() {
    if [ "$UI_ADMIN_CREATE" = no ]; then
        printf 'BW_INSTALL_UI_ADMIN=no\n'
    else
        printf 'ADMIN_USERNAME=%s\n' "$UI_ADMIN_USERNAME_INPUT"
        printf 'ADMIN_PASSWORD=%s\n' "$UI_ADMIN_PASSWORD_INPUT"
    fi
    printf 'FLASK_SECRET=%s\n' "$DOCKER_FLASK_SECRET_GENERATED"
    printf '# TOTP_ENCRYPTION_KEYS encrypts 2FA secrets at rest.\n'
    printf 'TOTP_ENCRYPTION_KEYS=%s\n' "$DOCKER_TOTP_KEY_GENERATED"
    [ "$UI_ADMIN_CREATE" != no ] || return 0
    printf '# OVERRIDE_ADMIN_CREDS=yes makes the UI reset the admin password from\n'
    printf '# ADMIN_PASSWORD on every restart. Set it to "no" after first login if\n'
    printf '# you intend to change the admin password from inside the UI.\n'
    printf 'OVERRIDE_ADMIN_CREDS=%s\n' "${DOCKER_SAVED[OVERRIDE_ADMIN_CREDS]:-yes}"
}

# Write the .env file consumed by docker-compose.yml interpolation. 0600 — it
# holds the DB password / API token / admin password / UI secrets. The key set
# is per-INSTALL_TYPE (worker has no DB; scheduler/ui/api use an external
# DATABASE_URI; etc). Every value is one Compose reads back unchanged: no '$', quote,
# backslash, " #" or edge whitespace (generated alnum, or operator input filtered
# through validate_docker_env_value).
render_docker_env() {
    local tmp
    # API_WHITELIST_IP for the distributed types — broad private ranges, per
    # docs/advanced.md; the API_TOKEN is the real cross-host authentication.
    local _docker_whitelist="127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
    # mktemp always creates with mode 0600 — no world-readable window.
    tmp=$(mktemp "${DOCKER_ENV_FILE}.XXXXXX") || {
        print_error "Cannot create a temporary file in $DOCKER_PROJECT_DIR."
        exit 1
    }
    _bw_register_secret_tmpfile "$tmp"
    {
        printf '# BunkerWeb Docker stack (%s) — generated by install-bunkerweb.sh\n' "$INSTALL_TYPE"
        # shellcheck disable=SC2016  # ${VAR} is literal text written into the .env comment.
        printf '# Docker Compose interpolates ${VAR} in docker-compose.yml from this file.\n'
        printf '# Contains secrets — keep it readable by root only (mode 0600).\n'
        printf '\n'
        printf 'COMPOSE_PROJECT_NAME=%s\n' "$(_docker_project_name)"
        printf 'BW_TAG=%s\n' "$DOCKER_IMAGE_TAG"
        case "$INSTALL_TYPE" in
            full)
                _docker_env_db_block
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'API_WHITELIST_IP=%s\n' "$_docker_whitelist"
                printf 'HTTP_PORT=%s\n' "$DOCKER_HTTP_PORT"
                printf 'HTTPS_PORT=%s\n' "$DOCKER_HTTPS_PORT"
                printf 'BW_INSTALL_SYSLOG=%s\n' "$DOCKER_SYSLOG"
                if [ -n "${_BW_RECORDED_SYSLOG_SHA256:-}" ] && {
                    [ "${DOCKER_SYSLOG_CONFIG_PRESERVE:-no}" = "yes" ] ||
                    { [ "$DOCKER_SYSLOG" = "no" ] && [ "$DOCKER_STACK_DETECTED" = "yes" ] && [ -e "$DOCKER_SYSLOG_FILE" ]; };
                }; then
                    printf '_BW_SYSLOG_SHA256=%s\n' "$_BW_RECORDED_SYSLOG_SHA256"
                fi
                printf 'BW_INSTALL_CROWDSEC=%s\n' "$CROWDSEC_INSTALL"
                printf 'BW_INSTALL_CROWDSEC_APPSEC=%s\n' "$CROWDSEC_APPSEC_INSTALL"
                if [ "$CROWDSEC_INSTALL" = "yes" ]; then
                    printf 'CROWDSEC_API_KEY=%s\n' "$CROWDSEC_API_KEY"
                elif [ -n "$CROWDSEC_API_KEY" ]; then
                    # The retained CrowdSec database will not re-register an existing bouncer.
                    printf '_BW_CROWDSEC_API_KEY=%s\n' "$CROWDSEC_API_KEY"
                fi
                _docker_env_admin_block
                ;;
            manager)
                _docker_env_db_block
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'API_WHITELIST_IP=%s\n' "$_docker_whitelist"
                printf 'BUNKERWEB_INSTANCES=%s\n' "$BUNKERWEB_INSTANCES_INPUT"
                printf 'UI_PORT=%s\n' "$DOCKER_UI_PORT"
                _docker_env_admin_block
                ;;
            worker)
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                # Whitelist the manager IP(s) — only they may call the worker API.
                printf 'API_WHITELIST_IP=%s\n' "127.0.0.0/8 ${MANAGER_IP_INPUT}"
                printf 'HTTP_PORT=%s\n' "$DOCKER_HTTP_PORT"
                printf 'HTTPS_PORT=%s\n' "$DOCKER_HTTPS_PORT"
                printf 'API_PORT=%s\n' "$DOCKER_API_PORT"
                ;;
            scheduler)
                printf 'DATABASE_URI=%s\n' "$DOCKER_DATABASE_URI"
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'API_WHITELIST_IP=%s\n' "$_docker_whitelist"
                printf 'BUNKERWEB_INSTANCES=%s\n' "$BUNKERWEB_INSTANCES_INPUT"
                ;;
            ui)
                printf 'DATABASE_URI=%s\n' "$DOCKER_DATABASE_URI"
                printf 'UI_PORT=%s\n' "$DOCKER_UI_PORT"
                _docker_env_admin_block
                ;;
            api)
                printf 'DATABASE_URI=%s\n' "$DOCKER_DATABASE_URI"
                printf 'API_USERNAME=%s\n' "$API_USERNAME_INPUT"
                printf 'API_PASSWORD=%s\n' "$API_PASSWORD_INPUT"
                printf 'FASTAPI_PORT=%s\n' "$DOCKER_FASTAPI_PORT"
                ;;
        esac
        _docker_env_options
    } >> "$tmp"
    mv -f "$tmp" "$DOCKER_ENV_FILE"
    chmod 600 "$DOCKER_ENV_FILE" 2>/dev/null || true
    print_status "Wrote $DOCKER_ENV_FILE (mode 0600)."
}

# When CrowdSec stops, Docker forwards an undotted name to the host's DNS and each request waits for the reply.
_docker_crowdsec_service() {
    local _collections="bunkerity/bunkerweb"
    if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
        _collections+=" crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
    fi
    cat <<COMPOSE
  crowdsec:
    image: crowdsecurity/crowdsec:v1.8.0
    labels:
      com.bunkerweb.installer: "install-bunkerweb.sh"
      io.bunkerweb.installer.component: "crowdsec"
    environment:
      COLLECTIONS: "$_collections"
      PARSERS: "crowdsecurity/geoip-enrich"
      BOUNCER_KEY_bunkerweb: "\${CROWDSEC_API_KEY}"
    configs:
      - source: crowdsec-acquis
        target: /etc/crowdsec/acquis.yaml
    volumes:
      - bw-logs:/var/log/bunkerweb:ro
      - crowdsec-data:/var/lib/crowdsec/data
      - crowdsec-config:/etc/crowdsec
    healthcheck:
      test: ["CMD", "cscli", "lapi", "status"]
      interval: "30s"
      timeout: "10s"
      retries: 3
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      bw-universe:
        aliases: [crowdsec.bunkerweb.internal]
COMPOSE
}

# Keep both sources in a single mounted file so dropping AppSec leaves no stale listener in /etc/crowdsec.
_docker_crowdsec_configs() {
    cat <<'COMPOSE'

configs:
  crowdsec-acquis:
    content: |
      filenames:
        - /var/log/bunkerweb/bunkerweb_access.log
        - /var/log/bunkerweb/bunkerweb.log
      labels:
        type: bunkerweb
COMPOSE
    if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
        cat <<'COMPOSE'
      ---
      source: appsec
      listen_addr: 0.0.0.0:7422
      appsec_configs:
        - crowdsecurity/appsec-default
      labels:
        type: appsec
COMPOSE
    fi
}

# Add the optional collector and CrowdSec to an already-rendered Full-stack compose file.
# Keeping this as a post-render patch lets the disabled output stay unchanged
# and keeps scratch rendering free of side effects outside its target file.
_docker_add_syslog_compose_fragments() {
    [ "$DOCKER_SYSLOG" = "yes" ] || return 0
    local _tmp _crowdsec=""
    if [ "$CROWDSEC_INSTALL" = "yes" ]; then
        _crowdsec=$(_docker_crowdsec_service) || return 1
    fi
    _tmp=$(mktemp "${DOCKER_COMPOSE_FILE}.XXXXXX") || return 1
    # shellcheck disable=SC2016  # Compose resolves the literal API key reference from .env.
    awk -v crowdsec="$_crowdsec" -v appsec="$CROWDSEC_APPSEC_INSTALL" '
        /^      MULTISITE: "yes"$/ {
            print
            print "      LOG_TYPES: \"stderr syslog\""
            print "      LOG_SYSLOG_ADDRESS: \"udp://bw-syslog:514\""
            print "      LOG_SYSLOG_TAG: \"bw-scheduler\""
            print "      ACCESS_LOG_1: \"syslog:server=bw-syslog:514,tag=bunkerweb_access\""
            print "      ERROR_LOG_1: \"syslog:server=bw-syslog:514,tag=bunkerweb\""
            if (crowdsec != "") {
                print "      USE_CROWDSEC: \"yes\""
                print "      CROWDSEC_API: \"http://crowdsec.bunkerweb.internal:8080\""
                print "      CROWDSEC_API_KEY: \"${CROWDSEC_API_KEY}\""
                if (appsec == "yes") print "      CROWDSEC_APPSEC_URL: \"http://crowdsec.bunkerweb.internal:7422\""
            }
            next
        }
        /^    image: bunkerity\/bunkerweb-ui:/ {
            print
            print "    depends_on:"
            print "      - bw-syslog"
            next
        }
        /^      TOTP_ENCRYPTION_KEYS:/ {
            print
            print "      LOG_TYPES: \"stderr syslog\""
            print "      LOG_SYSLOG_ADDRESS: \"udp://bw-syslog:514\""
            print "      LOG_SYSLOG_TAG: \"bw-ui\""
            print "    volumes:"
            print "      - bw-logs:/var/log/bunkerweb"
            next
        }
        /^      - bw-docker$/ {
            print
            if (!autoconf_dependency_seen++) print "      - bw-syslog"
            next
        }
        /^      DOCKER_HOST:/ {
            print
            print "      LOG_TYPES: \"stderr syslog\""
            print "      LOG_SYSLOG_ADDRESS: \"udp://bw-syslog:514\""
            print "      LOG_SYSLOG_TAG: \"bw-autoconf\""
            next
        }
        /^  bw-db:$/ {
            if (bw_db_seen++) {
                print
                next
            }
            if (crowdsec != "") print crowdsec "\n"
            print "  bw-syslog:"
            print "    image: balabit/syslog-ng:4.10.2"
            print "    healthcheck:"
            print "      test: [\"CMD\", \"/usr/sbin/syslog-ng-ctl\", \"healthcheck\", \"--timeout\", \"5\"]"
            print "      interval: \"30s\""
            print "      timeout: \"10s\""
            print "      retries: 3"
            print "      start_period: \"30s\""
            print "    labels:"
            print "      com.bunkerweb.installer: \"install-bunkerweb.sh\""
            print "      io.bunkerweb.installer.component: \"syslog\""
            print "    volumes:"
            print "      - bw-logs:/var/log/bunkerweb"
            print "      - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf:ro"
            print "    restart: \"unless-stopped\""
            print "    networks:"
            print "      - bw-universe"
            print ""
            print
            next
        }
        /^  redis-data:$/ {
            print
            print "  bw-logs:"
            if (crowdsec != "") print "  crowdsec-data:\n  crowdsec-config:"
            next
        }
        { print }
    ' "$DOCKER_COMPOSE_FILE" > "$_tmp" || { rm -f "$_tmp"; return 1; }
    if [ -n "$_crowdsec" ]; then
        _docker_crowdsec_configs >> "$_tmp" || { rm -f "$_tmp"; return 1; }
    fi
    mv -f "$_tmp" "$DOCKER_COMPOSE_FILE"
}

# bw-scheduler starts once the bundled database answers (and once the syslog collector runs, when the stack has one):
# without it the scheduler logs "Can't connect to database ..., retrying in 5 seconds" warnings on every first boot.
# An external database has nothing to wait for. $1 = syslog when this stack may carry the collector.
_docker_wire_scheduler_dependencies() {
    local _lines="" _tmp
    [ "$(_docker_db_engine)" = "external" ] || _lines+=$'      bw-db:\n        condition: service_healthy\n'
    [ "${1:-}" = "syslog" ] && [ "$DOCKER_SYSLOG" = "yes" ] && _lines+=$'      bw-syslog:\n        condition: service_started\n'
    [ -n "$_lines" ] || return 0
    _tmp=$(mktemp "${DOCKER_COMPOSE_FILE}.XXXXXX") || return 1
    BW_DEPENDS="$_lines" awk '
        { print }
        /^    image: bunkerity\/bunkerweb-scheduler:/ { printf "    depends_on:\n%s", ENVIRON["BW_DEPENDS"] }
    ' "$DOCKER_COMPOSE_FILE" > "$_tmp" || { rm -f "$_tmp"; return 1; }
    mv -f "$_tmp" "$DOCKER_COMPOSE_FILE"
}

# Standard stack — bunkerweb + scheduler + ui + database (MariaDB; see
# _docker_apply_database_engine for the others) + redis.
# Mirrors docs/quickstart-guide.md (Docker tab); image tags and secrets are
# '${VAR}' placeholders resolved by Compose from the sibling .env file.
render_docker_compose_standard() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (standard) — generated by install-bunkerweb.sh.
# Values like ${BW_TAG} are interpolated by Docker Compose from the .env file
# next to this file. Edit .env to rotate secrets, then: docker compose up -d
x-bw-env: &bw-env
  API_WHITELIST_IP: "${API_WHITELIST_IP}"
  API_TOKEN: "${API_TOKEN}"
  DATABASE_URI: "mariadb+pymysql://bunkerweb:${MARIADB_PASSWORD}@bw-db:3306/db"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:${BW_TAG}
    ports:
      - "${HTTP_PORT}:8080/tcp"
      - "${HTTPS_PORT}:8443/tcp"
      - "${HTTPS_PORT}:8443/udp" # QUIC / HTTP3
    environment:
      <<: *bw-env
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "bunkerweb"
      SERVER_NAME: ""
      MULTISITE: "yes"
      UI_HOST: "http://bw-ui:7000"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    environment:
      <<: *bw-env
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "${MARIADB_PASSWORD}"
    volumes:
      - bw-data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "127.0.0.1", "--silent"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-data:
  bw-storage:
  redis-data:

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-services:
  bw-db:
COMPOSE
    _docker_add_syslog_compose_fragments
    _docker_apply_database_engine
    _docker_wire_scheduler_dependencies syslog
}

# Autoconf stack — adds bw-autoconf + bw-docker (socket proxy) so containers
# labelled bunkerweb.* are configured automatically. Mirrors the
# "Docker autoconf" tab of docs/quickstart-guide.md.
render_docker_compose_autoconf() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (autoconf) — generated by install-bunkerweb.sh.
# Values like ${BW_TAG} are interpolated by Docker Compose from the .env file
# next to this file. Edit .env to rotate secrets, then: docker compose up -d
x-ui-env: &bw-ui-env
  AUTOCONF_MODE: "yes"
  DATABASE_URI: "mariadb+pymysql://bunkerweb:${MARIADB_PASSWORD}@bw-db:3306/db"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:${BW_TAG}
    ports:
      - "${HTTP_PORT}:8080/tcp"
      - "${HTTPS_PORT}:8443/tcp"
      - "${HTTPS_PORT}:8443/udp" # QUIC / HTTP3
    labels:
      - "bunkerweb.INSTANCE=yes" # Lets bw-autoconf discover this instance.
    environment:
      AUTOCONF_MODE: "yes"
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    environment:
      <<: *bw-ui-env
      BUNKERWEB_INSTANCES: ""
      SERVER_NAME: ""
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
      MULTISITE: "yes"
      UI_HOST: "http://bw-ui:7000"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:${BW_TAG}
    depends_on:
      - bw-docker
    environment:
      <<: *bw-ui-env
      DOCKER_HOST: "tcp://bw-docker:2375"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-docker
      - bw-db

  bw-docker:
    image: tecnativa/docker-socket-proxy:nightly
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    environment:
      CONTAINERS: "1"
      LOG_LEVEL: "warning"
    networks:
      - bw-docker

  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    environment:
      <<: *bw-ui-env
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "${MARIADB_PASSWORD}"
    volumes:
      - bw-data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "127.0.0.1", "--silent"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-data:
  bw-storage:
  redis-data:

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-services:
  bw-docker:
  bw-db:
COMPOSE
    _docker_add_syslog_compose_fragments
    _docker_apply_database_engine
    _docker_wire_scheduler_dependencies syslog
}

# Fixed destinations keep an incoming PROGRAM/tag from becoming a filesystem
# path. The UI process runs with group 101, so collector files are group-read.
_docker_syslog_config() {
    cat <<'SYSLOG_NG'
@version: 4.10

source s_net {
  udp(ip("0.0.0.0") port(514));
};

template t_bunkerweb {
  template("$ISODATE $HOST $PROGRAM $MSG\n");
  template_escape(no);
};

destination d_access {
  file("/var/log/bunkerweb/bunkerweb_access.log" template(t_bunkerweb)
    owner("101") group("101") dir_owner("root") dir_group("101")
    perm(0440) dir_perm(0770) create_dirs(yes)
    logrotate(enable(yes), size(100MB), rotations(7)));
};
destination d_error {
  file("/var/log/bunkerweb/bunkerweb.log" template(t_bunkerweb)
    owner("101") group("101") dir_owner("root") dir_group("101")
    perm(0440) dir_perm(0770) create_dirs(yes)
    logrotate(enable(yes), size(100MB), rotations(7)));
};
destination d_scheduler {
  file("/var/log/bunkerweb/bw-scheduler.log" template(t_bunkerweb)
    owner("101") group("101") dir_owner("root") dir_group("101")
    perm(0440) dir_perm(0770) create_dirs(yes)
    logrotate(enable(yes), size(100MB), rotations(7)));
};
destination d_ui {
  file("/var/log/bunkerweb/bw-ui.log" template(t_bunkerweb)
    owner("101") group("101") dir_owner("root") dir_group("101")
    perm(0440) dir_perm(0770) create_dirs(yes)
    logrotate(enable(yes), size(100MB), rotations(7)));
};
destination d_autoconf {
  file("/var/log/bunkerweb/bw-autoconf.log" template(t_bunkerweb)
    owner("101") group("101") dir_owner("root") dir_group("101")
    perm(0440) dir_perm(0770) create_dirs(yes)
    logrotate(enable(yes), size(100MB), rotations(7)));
};
destination d_other {
  file("/var/log/bunkerweb/other.log" template(t_bunkerweb)
    owner("101") group("101") dir_owner("root") dir_group("101")
    perm(0440) dir_perm(0770) create_dirs(yes)
    logrotate(enable(yes), size(100MB), rotations(7)));
};

filter f_access { program("bunkerweb_access"); };
filter f_error { program("bunkerweb"); };
filter f_scheduler { program("bw-scheduler") or program("bw-scheduler-access"); };
filter f_ui { program("bw-ui") or program("bw-ui-access"); };
filter f_autoconf { program("bw-autoconf") or program("bw-autoconf-access"); };

log { source(s_net); filter(f_access); destination(d_access); flags(final); };
log { source(s_net); filter(f_error); destination(d_error); flags(final); };
log { source(s_net); filter(f_scheduler); destination(d_scheduler); flags(final); };
log { source(s_net); filter(f_ui); destination(d_ui); flags(final); };
log { source(s_net); filter(f_autoconf); destination(d_autoconf); flags(final); };
log { source(s_net); destination(d_other); };
SYSLOG_NG
}

# Manager stack — bw-scheduler + bw-ui + bw-db + redis. Manages the remote
# BunkerWeb workers listed in BUNKERWEB_INSTANCES. Mirrors docs/advanced.md.
render_docker_compose_manager() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (manager) — generated by install-bunkerweb.sh.
# Runs the Scheduler + Web UI and manages the remote BunkerWeb workers listed
# in BUNKERWEB_INSTANCES (.env). ${VAR} placeholders are interpolated by Docker
# Compose from the .env file next to this file.
x-bw-env: &bw-env
  API_WHITELIST_IP: "${API_WHITELIST_IP}"
  API_TOKEN: "${API_TOKEN}"
  DATABASE_URI: "mariadb+pymysql://bunkerweb:${MARIADB_PASSWORD}@bw-db:3306/db"

services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "${BUNKERWEB_INSTANCES}"
      SERVER_NAME: ""
      MULTISITE: "yes"
      UI_HOST: "http://bw-ui:7000"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    ports:
      - "${UI_PORT}:7000/tcp"
    environment:
      <<: *bw-env
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "${MARIADB_PASSWORD}"
    volumes:
      - bw-data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "127.0.0.1", "--silent"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-data:
  bw-storage:
  redis-data:

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-db:
COMPOSE
    _docker_apply_database_engine
    _docker_wire_scheduler_dependencies
}

# Worker stack — a lone BunkerWeb instance managed by a remote Scheduler.
# The manager pushes configuration over the internal API on TCP port 5000.
render_docker_compose_worker() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (worker) — generated by install-bunkerweb.sh.
# A lone BunkerWeb instance managed by a remote Scheduler/Manager, which pushes
# configuration over the internal API on TCP port 5000.
services:
  bunkerweb:
    image: bunkerity/bunkerweb:${BW_TAG}
    ports:
      - "${HTTP_PORT}:8080/tcp"
      - "${HTTPS_PORT}:8443/tcp"
      - "${HTTPS_PORT}:8443/udp" # QUIC / HTTP3
      - "${API_PORT}:5000/tcp" # Internal API — firewall this to the manager IP(s) only.
    environment:
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-services:
COMPOSE
}

# Scheduler stack — bw-scheduler + redis, connecting to a shared external
# database via DATABASE_URI and managing the remote workers.
render_docker_compose_scheduler() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (scheduler) — generated by install-bunkerweb.sh.
# Runs only the Scheduler; it connects to the shared database via DATABASE_URI
# and manages the remote BunkerWeb workers listed in BUNKERWEB_INSTANCES.
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      BUNKERWEB_INSTANCES: "${BUNKERWEB_INSTANCES}"
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
      SERVER_NAME: ""
      MULTISITE: "yes"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-storage:
  redis-data:

# Network is project-scoped (Compose prefixes it with COMPOSE_PROJECT_NAME) and
# uses a Docker-assigned subnet, so several stacks co-exist on one host.
networks:
  bw-universe:
COMPOSE
}

# Web UI stack — bw-ui only, connecting to a shared external database.
render_docker_compose_ui() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (ui) — generated by install-bunkerweb.sh.
# Runs only the Web UI; it connects to the shared database via DATABASE_URI.
services:
  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    ports:
      - "${UI_PORT}:7000/tcp"
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe

# Network is project-scoped (Compose prefixes it with COMPOSE_PROJECT_NAME) and
# uses a Docker-assigned subnet, so several stacks co-exist on one host.
networks:
  bw-universe:
COMPOSE
}

# FastAPI stack — bw-api only, connecting to a shared external database.
render_docker_compose_api() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (api) — generated by install-bunkerweb.sh.
# Runs only the FastAPI control service; it connects to the shared database via
# DATABASE_URI. Put it behind a BunkerWeb instance before exposing it publicly.
services:
  bw-api:
    image: bunkerity/bunkerweb-api:${BW_TAG}
    ports:
      - "${FASTAPI_PORT}:8888/tcp"
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      API_USERNAME: "${API_USERNAME}"
      API_PASSWORD: "${API_PASSWORD}"
    restart: "unless-stopped"
    networks:
      - bw-universe

# Network is project-scoped (Compose prefixes it with COMPOSE_PROJECT_NAME) and
# uses a Docker-assigned subnet, so several stacks co-exist on one host.
networks:
  bw-universe:
COMPOSE
}

# Render the compose file for the chosen install type, then ask Compose to
# validate it (catches a malformed .env or YAML before we ever call 'up').
# Renderer dispatch only — writes $DOCKER_COMPOSE_FILE and nothing else. Split
# out of render_docker_compose so _docker_compose_is_pristine can render today's
# template into a scratch file (by pointing DOCKER_COMPOSE_FILE at it) without
# the chmod / status line / validation that belong to a real deploy.
_docker_render_compose_variant() {
    case "$INSTALL_TYPE" in
        full)
            if [ "$DOCKER_AUTOCONF" = "yes" ]; then
                render_docker_compose_autoconf
            else
                render_docker_compose_standard
            fi
            ;;
        manager)   render_docker_compose_manager   ;;
        worker)    render_docker_compose_worker    ;;
        scheduler) render_docker_compose_scheduler ;;
        ui)        render_docker_compose_ui        ;;
        api)       render_docker_compose_api       ;;
        *)
            print_error "Internal error: no Docker compose renderer for install type '$INSTALL_TYPE'."
            exit 1
            ;;
    esac
    _docker_apply_options
}

render_docker_compose() {
    if [ -L "$DOCKER_COMPOSE_FILE" ]; then
        print_error "Refusing to replace a symlinked docker-compose.yml; update its target manually."
        return 1
    fi
    local _original="$DOCKER_COMPOSE_FILE" _tmp
    _tmp=$(mktemp "${DOCKER_COMPOSE_FILE}.XXXXXX") || return 1
    _bw_register_secret_tmpfile "$_tmp"
    DOCKER_COMPOSE_FILE="$_tmp"
    _docker_render_compose_variant
    DOCKER_COMPOSE_FILE="$_original"
    mv -f "$_tmp" "$DOCKER_COMPOSE_FILE"
    chmod 644 "$DOCKER_COMPOSE_FILE" 2>/dev/null || true
    print_status "Wrote $DOCKER_COMPOSE_FILE."
    if ! _docker_compose config -q >/dev/null 2>&1; then
        print_error "Generated docker-compose.yml failed validation ('docker compose config'):"
        # Re-run WITHOUT -q so the parse error reaches the operator (stdout to
        # /dev/null — only the diagnostic on stderr matters here).
        _docker_compose config >/dev/null || true
        exit 1
    fi
}
