# Record the current docker-compose.yml checksum in .env, so a later upgrade run
# can tell "still exactly what we generated" from "the operator edited it".
# MUST run after render_docker_env (which rewrites .env from scratch and would
# drop the line) and after the compose file is final.
_docker_record_compose_checksum() {
    local _sum
    _sum=$(sha256sum "$DOCKER_COMPOSE_FILE" 2>/dev/null | awk '{print $1}')
    [ -n "$_sum" ] || return 0
    printf '_BW_COMPOSE_SHA256=%s\n' "$_sum" >> "$DOCKER_ENV_FILE"
    chmod 600 "$DOCKER_ENV_FILE" 2>/dev/null || true
}

_docker_record_syslog_checksum() {
    [ "$DOCKER_SYSLOG" = "yes" ] || return 0
    [ "$DOCKER_SYSLOG_CONFIG_PRESERVE" != "yes" ] || return 0
    local _sum
    _sum=$(sha256sum "$DOCKER_SYSLOG_FILE" 2>/dev/null | awk '{print $1}')
    [ -n "$_sum" ] || return 0
    printf '_BW_SYSLOG_SHA256=%s\n' "$_sum" >> "$DOCKER_ENV_FILE"
    chmod 600 "$DOCKER_ENV_FILE" 2>/dev/null || true
}

# 0 when docker-compose.yml on disk is byte-identical to what this script would
# generate right now for the resolved INSTALL_TYPE/DOCKER_AUTOCONF — i.e. safe to
# re-render. 1 when it was hand-edited, or when we cannot tell.
#
# A recorded checksum answers it outright. Stacks generated before that line
# existed (1.6.14 and earlier) fall back to rendering today's template into a
# scratch file and comparing: if a release-to-release template tweak makes an
# untouched old file look edited, the fallback direction is the safe one — we
# preserve the operator's file and only patch the tag.
_docker_compose_is_pristine() {
    # A symlink names an operator-owned compose file, not our generated template.
    [ -L "$DOCKER_COMPOSE_FILE" ] && return 1

    local _actual
    _actual=$(sha256sum "$DOCKER_COMPOSE_FILE" 2>/dev/null | awk '{print $1}')
    [ -n "$_actual" ] || return 1

    if [ -n "$_BW_RECORDED_COMPOSE_SHA256" ]; then
        [ "$_BW_RECORDED_COMPOSE_SHA256" = "$_actual" ]
        return $?
    fi

    local _real="$DOCKER_COMPOSE_FILE" _scratch _rc _syslog="$DOCKER_SYSLOG"
    local CROWDSEC_INSTALL="$DOCKER_CROWDSEC_SAVED" CROWDSEC_APPSEC_INSTALL="$DOCKER_APPSEC_SAVED"
    local DOCKER_REDIS="${DOCKER_SAVED[BW_INSTALL_REDIS]:-}" DNS_RESOLVERS_INPUT="${DOCKER_SAVED[BW_INSTALL_DNS]:-}"
    local API_LISTEN_HTTPS_INPUT="${DOCKER_SAVED[BW_INSTALL_API_HTTPS]:-no}"
    local SERVICE_API="${DOCKER_SAVED[BW_INSTALL_FASTAPI]:-no}" API_LISTEN_ADDR_INPUT="${DOCKER_SAVED[_BW_FASTAPI_BIND]:-}"
    local UI_ADMIN_CREATE="${DOCKER_SAVED[BW_INSTALL_UI_ADMIN]:-yes}" UI_LISTEN_ADDR_INPUT="${DOCKER_SAVED[_BW_UI_BIND]:-}"
    local ENABLE_WIZARD="${DOCKER_SAVED[BW_INSTALL_WIZARD]:-yes}"
    if [ "${DOCKER_SAVED[BW_INSTALL_UI_DIRECT]:-}" = yes ]; then ENABLE_WIZARD=no; fi
    local REDIS_MAXMEMORY_MB="${DOCKER_SAVED[_BW_REDIS_MAXMEMORY]:-256}" REDIS_MAXMEMORY_POLICY="${DOCKER_SAVED[_BW_REDIS_POLICY]:-volatile-lru}"
    _scratch=$(mktemp) || return 1
    DOCKER_COMPOSE_FILE="$_scratch"
    if [ "$DOCKER_SYSLOG_PREVIOUS" = "yes" ] || [ "$DOCKER_SYSLOG_COMPOSE_MANAGED" = "yes" ]; then
        DOCKER_SYSLOG="yes"
    else
        DOCKER_SYSLOG="no"
    fi
    _docker_render_compose_variant
    DOCKER_SYSLOG="$_syslog"
    DOCKER_COMPOSE_FILE="$_real"
    cmp -s "$_scratch" "$DOCKER_COMPOSE_FILE"
    _rc=$?
    rm -f "$_scratch"
    return $_rc
}

# render_docker_env rebuilds .env from a fixed per-type key set, so anything the
# operator added by hand (USE_BACKUP=no, BACKUP_SCHEDULE=weekly, a plugin
# setting, ...) would silently disappear on an upgrade. Snapshot the old file
# first, then append back every key the regenerated file does not define.
#
# Deliberately keyed on "absent from the new file" rather than an allow-list of
# known keys: a list would need updating every time a renderer gains a variable,
# and forgetting to update it loses operator data silently.
_DOCKER_ENV_SNAPSHOT=""
_DOCKER_UPGRADE_SNAPSHOT=""
_DOCKER_UPGRADE_SYSLOG_TARGET=""
_DOCKER_UPGRADE_SYSLOG_PRESENT="no"
_DOCKER_RECREATION_STARTED="no"

_docker_stack_update_mode() {
    [ "$UPGRADE_SCENARIO" = "yes" ] || [ "$DOCKER_RECONFIGURATION" = "yes" ]
}

# Existing collector configuration is operator-owned once it exists. A fresh
# symlink or non-regular path is rejected so generation never follows or
# replaces an unexpected filesystem object.
_docker_prepare_syslog_config() {
    [ "$DOCKER_SYSLOG" = "yes" ] || return 0
    # This is deliberately recomputed on every render. The preference pass can
    # run well before application, and a deleted file must not leave a stale
    # preserve decision that suppresses fresh generation.
    DOCKER_SYSLOG_CONFIG_PRESERVE="no"
    if [ -L "$DOCKER_SYSLOG_FILE" ]; then
        if [ "$DOCKER_STACK_DETECTED" = "yes" ]; then
            if [ ! -e "$DOCKER_SYSLOG_FILE" ]; then
                print_error "Refusing to use broken symlinked syslog-ng.conf."
                return 1
            fi
            DOCKER_SYSLOG_CONFIG_PRESERVE="yes"
            print_status "Keeping the existing symlinked syslog-ng.conf."
            return 0
        fi
        print_error "Refusing to replace a symlinked syslog-ng.conf; update its target manually."
        return 1
    fi
    if [ -e "$DOCKER_SYSLOG_FILE" ] && [ ! -f "$DOCKER_SYSLOG_FILE" ]; then
        print_error "Refusing to replace non-regular syslog-ng.conf (directory, device, or FIFO)."
        return 1
    fi
    if [ -f "$DOCKER_SYSLOG_FILE" ]; then
        local _sum _legacy_tmp
        _sum=$(sha256sum "$DOCKER_SYSLOG_FILE" 2>/dev/null | awk '{print $1}')
        if [ -n "${_BW_RECORDED_SYSLOG_SHA256:-}" ]; then
            if [ "$_sum" = "$_BW_RECORDED_SYSLOG_SHA256" ]; then
                print_status "Regenerating the unchanged installer-owned syslog-ng.conf."
            else
                DOCKER_SYSLOG_CONFIG_PRESERVE="yes"
                print_status "Keeping the edited syslog-ng.conf; custom collector configuration is preserved."
            fi
            return 0
        fi

        # Older generated stacks have no checksum. A byte-for-byte match with
        # today's fixed template is safe to regenerate; every other file is
        # unknown/custom and remains untouched.
        _legacy_tmp=$(mktemp 2>/dev/null) || {
            DOCKER_SYSLOG_CONFIG_PRESERVE="yes"
            print_warning "Could not classify syslog-ng.conf; preserving the existing file."
            return 0
        }
        if ! _docker_syslog_config > "$_legacy_tmp" || ! cmp -s "$DOCKER_SYSLOG_FILE" "$_legacy_tmp"; then
            DOCKER_SYSLOG_CONFIG_PRESERVE="yes"
            print_status "Keeping the unknown syslog-ng.conf; custom collector configuration is preserved."
        else
            print_status "Regenerating the unchanged legacy syslog-ng.conf."
        fi
        rm -f "$_legacy_tmp"
    fi
}

render_docker_syslog_config() {
    if [ "$DOCKER_SYSLOG" = "yes" ]; then
        _docker_prepare_syslog_config || exit 1
    elif [ "$DOCKER_SYSLOG_PREVIOUS" = "yes" ] || [ "$DOCKER_SYSLOG_STALE" = "yes" ]; then
        # Disabling does not render a replacement, but it still must refresh
        # ownership immediately before .env is written so a vanished file is
        # not carried as a preserved custom config.
        DOCKER_SYSLOG_CONFIG_PRESERVE="no"
        if [ -L "$DOCKER_SYSLOG_FILE" ] && [ ! -e "$DOCKER_SYSLOG_FILE" ]; then
            print_error "Refusing to use broken symlinked syslog-ng.conf."
            exit 1
        fi
        if [ -e "$DOCKER_SYSLOG_FILE" ] && [ ! -f "$DOCKER_SYSLOG_FILE" ] && [ ! -L "$DOCKER_SYSLOG_FILE" ]; then
            print_error "Refusing to use non-regular syslog-ng.conf (directory, device, or FIFO)."
            exit 1
        fi
        [ -f "$DOCKER_SYSLOG_FILE" ] || [ -L "$DOCKER_SYSLOG_FILE" ] && DOCKER_SYSLOG_CONFIG_PRESERVE="yes"
        return 0
    else
        return 0
    fi
    [ "$DOCKER_SYSLOG_CONFIG_PRESERVE" = "yes" ] && return 0
    local _tmp
    _tmp=$(mktemp "${DOCKER_SYSLOG_FILE}.XXXXXX") || {
        print_error "Cannot create a temporary syslog-ng.conf in $DOCKER_PROJECT_DIR."
        exit 1
    }
    _docker_syslog_config > "$_tmp" || { rm -f "$_tmp"; exit 1; }
    chmod 644 "$_tmp" 2>/dev/null || true
    mv -f "$_tmp" "$DOCKER_SYSLOG_FILE" || {
        rm -f "$_tmp"
        print_error "Cannot write $DOCKER_SYSLOG_FILE."
        exit 1
    }
    print_status "Wrote $DOCKER_SYSLOG_FILE."
}

# Keep originals until the first `up`: even a partial recreation may migrate the DB.
_docker_snapshot_upgrade_files() {
    _docker_stack_update_mode || return 0
    _DOCKER_UPGRADE_ENV_TARGET="$DOCKER_ENV_FILE"
    _DOCKER_UPGRADE_COMPOSE_TARGET="$DOCKER_COMPOSE_FILE"
    _DOCKER_UPGRADE_SYSLOG_TARGET="$DOCKER_SYSLOG_FILE"
    _DOCKER_UPGRADE_SNAPSHOT=$(mktemp -d /tmp/bw-upgrade.XXXXXX) || return 1
    if [ -L "$DOCKER_SYSLOG_FILE" ] || [ -f "$DOCKER_SYSLOG_FILE" ]; then
        _DOCKER_UPGRADE_SYSLOG_PRESENT="yes"
    elif [ -e "$DOCKER_SYSLOG_FILE" ]; then
        print_error "Cannot safely snapshot non-regular syslog-ng.conf."
        return 1
    else
        _DOCKER_UPGRADE_SYSLOG_PRESENT="no"
    fi
    cp -pP "$DOCKER_ENV_FILE" "$_DOCKER_UPGRADE_SNAPSHOT/.env" || return 1
    cp -pP "$DOCKER_COMPOSE_FILE" "$_DOCKER_UPGRADE_SNAPSHOT/docker-compose.yml" || return 1
    if [ "$_DOCKER_UPGRADE_SYSLOG_PRESENT" = "yes" ]; then
        cp -pP "$DOCKER_SYSLOG_FILE" "$_DOCKER_UPGRADE_SNAPSHOT/syslog-ng.conf" || return 1
    fi
    _DOCKER_RECREATION_STARTED=no
}

_docker_restore_upgrade_files() {
    [ -n "${_DOCKER_UPGRADE_SNAPSHOT:-}" ] || return 0
    if [ "${_DOCKER_RECREATION_STARTED:-no}" != "yes" ]; then
        local _name _target
        for _name in .env docker-compose.yml syslog-ng.conf; do
            case "$_name" in
                .env)                 _target="$_DOCKER_UPGRADE_ENV_TARGET" ;;
                docker-compose.yml)   _target="$_DOCKER_UPGRADE_COMPOSE_TARGET" ;;
                *)                    _target="$_DOCKER_UPGRADE_SYSLOG_TARGET" ;;
            esac
            if [ -e "$_DOCKER_UPGRADE_SNAPSHOT/$_name" ] || [ -L "$_DOCKER_UPGRADE_SNAPSHOT/$_name" ]; then
                if ! mv -f "$_DOCKER_UPGRADE_SNAPSHOT/$_name" "$_target"; then
                    print_error "Could not restore $_name; original retained in $_DOCKER_UPGRADE_SNAPSHOT."
                    return 1
                fi
            elif [ "$_name" = "syslog-ng.conf" ] && [ "$_DOCKER_UPGRADE_SYSLOG_PRESENT" = "no" ]; then
                if [ -L "$_target" ] || [ -f "$_target" ]; then
                    rm -f "$_target" || {
                        print_error "Could not remove the newly generated syslog-ng.conf; original retained in $_DOCKER_UPGRADE_SNAPSHOT."
                        return 1
                    }
                elif [ -e "$_target" ]; then
                    print_error "Could not safely remove the newly generated non-regular syslog-ng.conf."
                    return 1
                fi
            fi
        done
        print_status "Restored the original .env, docker-compose.yml, and syslog-ng.conf; no containers were recreated."
    fi
    # Paths are fixed members of our private mktemp directory; never shred a link's target.
    local _file
    for _file in "$_DOCKER_UPGRADE_SNAPSHOT/.env" "$_DOCKER_UPGRADE_SNAPSHOT/docker-compose.yml" "$_DOCKER_UPGRADE_SNAPSHOT/syslog-ng.conf"; do
        if [ -L "$_file" ]; then rm -f "$_file"; elif [ -f "$_file" ]; then _bw_shred "$_file"; fi
    done
    rmdir "$_DOCKER_UPGRADE_SNAPSHOT"
    _DOCKER_UPGRADE_SNAPSHOT=""
}

# Accept literal assignments, including Compose's optional export and whitespace.
# Reject syntax we cannot preserve rather than changing its effective value on rewrite.
_docker_env_last_assignments() {
    awk '
        /^[[:space:]]*(#|$)/ { next }
        {
            assignment = $0
            sub(/^[[:space:]]+/, "", assignment)
            sub(/^export[[:space:]]+/, "", assignment)
            if (assignment !~ /^[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=/) { invalid = NR; exit }
            equal = index(assignment, "=")
            name = substr(assignment, 1, equal - 1)
            sub(/[[:space:]]+$/, "", name)
            value = substr(assignment, equal + 1)
            sub(/^[[:space:]]+/, "", value)
            # Compose requires a literal space before an inline comment, not a tab.
            sub(/ +#.*$/, "", value)
            sub(/[[:space:]]+$/, "", value)
            if (value ~ /[$\\\047"]/) { invalid = NR; exit }
            last[name] = NR; line[NR] = name "=" value; key[NR] = name
        }
        END {
            if (invalid) {
                print "Unsupported Docker .env syntax at line " invalid "; automatic rewrite requires literal assignments without quotes, interpolation, or escapes." > "/dev/stderr"
                exit 1
            }
            for (i = 1; i <= NR; i++) if (i == last[key[i]]) print line[i]
        }
    ' "$1"
}

_docker_capture_env_extras() {
    # Upgrades only. Overwriting an unrelated stack's .env must not inherit its
    # variables — those belong to somebody else's project, not to this one.
    _docker_stack_update_mode || return 0
    [ -f "$DOCKER_ENV_FILE" ] || return 0
    _docker_env_last_assignments "$DOCKER_ENV_FILE" >/dev/null || return 1
    _DOCKER_ENV_SNAPSHOT=$(_bw_mk_secret_tmpfile) || return 1
    _bw_register_secret_tmpfile "$_DOCKER_ENV_SNAPSHOT"
    cat "$DOCKER_ENV_FILE" > "$_DOCKER_ENV_SNAPSHOT"
}

_docker_restore_env_extras() {
    [ -n "$_DOCKER_ENV_SNAPSHOT" ] && [ -f "$_DOCKER_ENV_SNAPSHOT" ] || return 0
    local _line _k _carried=0 _assignments
    _assignments=$(_docker_env_last_assignments "$_DOCKER_ENV_SNAPSHOT") || return 1
    while IFS= read -r _line || [ -n "$_line" ]; do
        case "$_line" in ''|'#'*) continue ;; esac
        case "$_line" in *=*) : ;; *) continue ;; esac
        _k=${_line%%=*}
        # Internal bookkeeping is re-derived on every run, never carried over.
        case "$_k" in
            BW_INSTALL_FASTAPI|_BW_FASTAPI_BIND|BW_INSTALL_UI_DIRECT|_BW_UI_BIND|BW_INSTALL_UI_ADMIN|BW_INSTALL_WIZARD) continue ;;
            ADMIN_USERNAME|ADMIN_PASSWORD|OVERRIDE_ADMIN_CREDS) [[ "$UI_ADMIN_CREATE" = no && "$INSTALL_TYPE" =~ ^(full|manager|ui)$ ]] && continue ;;
            UI_PORT) [ "${DOCKER_SAVED[BW_INSTALL_UI_DIRECT]:-}" = yes ] && continue ;;
            _BW_COMPOSE_SHA256|_BW_SYSLOG_SHA256|_BW_CROWDSEC_API_KEY|BW_INSTALL_DNS|BW_INSTALL_API_HTTPS|BW_INSTALL_REDIS) continue ;;
            _BW_REDIS_HOST|_BW_REDIS_PORT|_BW_REDIS_DATABASE|_BW_REDIS_USERNAME|_BW_REDIS_PASSWORD|_BW_REDIS_SSL|_BW_REDIS_SSL_VERIFY|\
            _BW_REDIS_MAXMEMORY|_BW_REDIS_POLICY|_BW_REDIS_BIND) [ -n "${DOCKER_SAVED[BW_INSTALL_REDIS]:-}" ] && continue ;;
            CROWDSEC_API_KEY) [ "$DOCKER_CROWDSEC_SAVED" = yes ] && continue ;;
        esac
        if ! grep -q "^${_k}=" "$DOCKER_ENV_FILE" 2>/dev/null; then
            printf '%s\n' "$_line" >> "$DOCKER_ENV_FILE"
            _carried=$((_carried + 1))
        fi
    done <<< "$_assignments"
    chmod 600 "$DOCKER_ENV_FILE" 2>/dev/null || true
    [ "$_carried" -gt 0 ] && \
        print_status "Carried over $_carried custom entr$([ "$_carried" = 1 ] && echo y || echo ies) from the previous .env."
    _bw_shred "$_DOCKER_ENV_SNAPSHOT"
    _DOCKER_ENV_SNAPSHOT=""
    return 0
}

# Resolve expected images after pulling, and record restart counts before recreation.
declare -A _DOCKER_EXPECTED_IMAGES=() _DOCKER_RESTART_COUNTS=() _DOCKER_HEALTH_REQUIRED=()

_docker_service_image() {
    local _config
    # --images SERVICE also lists its dependencies. Read this service's image
    # from Compose's normalized YAML, without emitting its environment values.
    _config=$(_docker_compose config "$1") || return 1
    awk -v service="$1" '
        /^services:$/ { services = 1; next }
        services && /^[^ ]/ { exit }
        services && /^  [^ ]/ {
            name = substr($0, 3, length($0) - 3)
            gsub(/^[\047"]|[\047"]$/, "", name)
            selected = name == service
        }
        selected && /^    image: / {
            image = substr($0, 12)
            gsub(/^[\047"]|[\047"]$/, "", image)
            print image
            exit
        }
    ' <<< "$_config"
}

_docker_prepare_upgrade_verification() {
    local _services _svc _image _expected _requested _repo _ids _cid _restarts _state _running _running_image
    _DOCKER_EXPECTED_IMAGES=()
    _DOCKER_RESTART_COUNTS=()
    _DOCKER_HEALTH_REQUIRED=()
    _services=$(_docker_compose config --services) || return 1
    [ -n "$_services" ] || return 1
    for _svc in $_services; do
        # Optional CrowdSec gets a single health probe after the required services are ready.
        if [ "$_svc" = crowdsec ] && [ "$CROWDSEC_INSTALL" = yes ]; then continue; fi
        _image=$(_docker_service_image "$_svc") || return 1
        [ -n "$_image" ] || return 1
        # A fresh install may legitimately have no local image yet (--no-pull):
        # Compose pulls it implicitly on `up -d`. Only an upgrade needs the
        # pre-recreation identity, to tell "recreated" from "never restarted".
        if ! _expected=$(docker image inspect --format '{{.Id}}' "$_image" 2>/dev/null) || [ -z "$_expected" ]; then
            [ "$UPGRADE_SCENARIO" != "yes" ] || return 1
            _expected=""
        fi
        _repo=${_image%%@*}
        # Strip the tag only when the last path segment carries one, so a registry
        # port (localhost:5000/bunkerity/bunkerweb) survives an untagged reference.
        case "${_repo##*/}" in *:*) _repo=${_repo%:*} ;; esac
        _repo=${_repo#docker.io/}
        _repo=${_repo#index.docker.io/}
        # Match the repository by suffix so a registry mirror or pull-through
        # cache (mirror.corp/bunkerity/bunkerweb, ghcr.io/bunkerity/bunkerweb)
        # is guarded too, and resolve the requested tag from that same repo.
        case "$_repo" in
            bunkerity/bunkerweb|bunkerity/bunkerweb-scheduler|bunkerity/bunkerweb-ui|bunkerity/bunkerweb-api|bunkerity/bunkerweb-autoconf|\
            */bunkerity/bunkerweb|*/bunkerity/bunkerweb-scheduler|*/bunkerity/bunkerweb-ui|*/bunkerity/bunkerweb-api|*/bunkerity/bunkerweb-autoconf)
                _DOCKER_HEALTH_REQUIRED[$_svc]=yes
                if [ "$_image" != "${_image%%@*}" ]; then
                    print_error "The image configured for $_svc is pinned by digest ($_image), so rewriting the image tag cannot upgrade it. Point docker-compose.yml at a tag, then re-run."
                    return 1
                fi
                if [ -n "$_expected" ]; then
                    _requested=$(docker image inspect --format '{{.Id}}' "${_repo}:${DOCKER_IMAGE_TAG}") || return 1
                    if [ "$_expected" != "$_requested" ]; then
                        print_error "The image configured for $_svc ($_image, $_expected) does not match the requested BunkerWeb image (${_repo}:${DOCKER_IMAGE_TAG}, $_requested). Check hard-coded image tags in docker-compose.yml."
                        return 1
                    fi
                fi
                ;;
        esac
        case "$_svc" in bunkerweb|bw-scheduler|bw-ui|bw-api|bw-autoconf|bw-syslog) _DOCKER_HEALTH_REQUIRED[$_svc]=yes ;; esac
        _DOCKER_EXPECTED_IMAGES[$_svc]="$_expected"
        _ids=$(_docker_compose ps -a -q "$_svc") || return 1
        if [ "$_svc" = "bw-syslog" ] && [ "$DOCKER_RECONFIGURATION" = "yes" ] && [ "$DOCKER_SYSLOG" = "yes" ] && [ -z "$_expected" ]; then
            print_error "Cannot reconfigure syslog because the collector image is not available locally after the targeted pull."
            return 1
        fi
        case "$_svc" in
            bunkerweb|bw-scheduler|bw-ui|bw-api|bw-autoconf)
                if [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
                    [ -n "$_expected" ] || {
                        print_error "Cannot reconfigure syslog without a locally available image for $_svc; refusing to let Compose pull BunkerWeb implicitly."
                        return 1
                    }
                    if [[ "$_svc" = bw-api && "$INSTALL_TYPE" = full && "$DOCKER_FASTAPI_REQUESTED" = yes && -z "$_ids" ]]; then
                        # The requested new service has no running image to preserve.
                        continue
                    fi
                    [ -n "$_ids" ] || {
                        print_error "Cannot reconfigure syslog because no existing $_svc container is available to preserve."
                        return 1
                    }
                    for _cid in $_ids; do
                        _state=$(docker inspect --format '{{.State.Running}} {{.Image}}' "$_cid") || return 1
                        read -r _running _running_image <<< "$_state"
                        if [ "$_running" != "true" ] || [ "$_running_image" != "$_expected" ]; then
                            print_error "Refusing syslog-only reconfiguration: $_svc is running $_running_image, but Compose resolves $_image to $_expected."
                            print_error "Resolve the image drift explicitly before reconfiguring; BunkerWeb images will not be pulled or changed implicitly."
                            return 1
                        fi
                    done
                fi
                ;;
        esac
        for _cid in $_ids; do
            _restarts=$(docker inspect --format '{{.RestartCount}}' "$_cid") || return 1
            case "$_restarts" in ''|*[!0-9]*) return 1 ;; esac
            _DOCKER_RESTART_COUNTS[$_cid]="$_restarts"
        done
    done
}

# Require the expected image and two healthy samples at least ten seconds apart,
# under one deadline. Infrastructure without a healthcheck must remain running.
# 0 = ready, 1 = hard evidence the deployment is wrong, 2 = deadline expired
# without a verdict (the stack is left running; the caller must not treat that
# as a failed upgrade).
wait_for_docker_stack_ready() {
    local deadline=$(( $(date +%s) + DOCKER_WAIT_TIMEOUT ))
    local _svc _ids _cid _state _image _restarts _status _health _now _ready _sample _previous="" _healthy_since="" _delay _want
    [ "${#_DOCKER_EXPECTED_IMAGES[@]}" -gt 0 ] || return 1
    print_status "Waiting for healthy, stable services (timeout ${DOCKER_WAIT_TIMEOUT}s)..."
    while [ "$(date +%s)" -le "$deadline" ]; do
        _ready=yes
        _sample=""
        for _svc in "${!_DOCKER_EXPECTED_IMAGES[@]}"; do
            _ids=$(_docker_compose ps -a -q "$_svc") || return 1
            [ -n "$_ids" ] || { _ready=no; continue; }
            for _cid in $_ids; do
                _state=$(docker inspect --format '{{.Image}} {{.RestartCount}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$_cid") || return 1
                read -r _image _restarts _status _health <<< "$_state"
                case "$_restarts" in ''|*[!0-9]*) return 1 ;; esac
                # An empty expected ID means the image was absent on a fresh
                # install and Compose pulled it during `up -d`; nothing to compare.
                _want=${_DOCKER_EXPECTED_IMAGES[$_svc]}
                if { [ -n "$_want" ] && [ "$_image" != "$_want" ]; } || [ "$_restarts" != "${_DOCKER_RESTART_COUNTS[$_cid]:-0}" ]; then
                    print_warning "$_svc has an unexpected image or restarted during deployment."
                    return 1
                fi
                [ "$_status" = running ] || _ready=no
                case "$_health" in
                    healthy) : ;;
                    none)
                        [ "${_DOCKER_HEALTH_REQUIRED[$_svc]:-no}" = no ] || _ready=no
                        ;;
                    *) _ready=no ;;
                esac
                _sample="${_sample} ${_cid}"
            done
        done
        _now=$(date +%s)
        [ "$_now" -le "$deadline" ] || break
        if [ "$_ready" = yes ]; then
            if [ -z "$_healthy_since" ] || [ "$_sample" != "$_previous" ]; then
                _healthy_since=$_now
            elif [ "$((_now - _healthy_since))" -ge 10 ]; then
                if [ "${CROWDSEC_INSTALL:-no}" = yes ]; then
                    print_status "Required services have the expected images and remained healthy for 10 seconds."
                else
                    print_status "All services have the expected images and remained healthy for 10 seconds."
                fi
                return 0
            fi
        else
            _healthy_since=""
        fi
        _previous=$_sample
        _delay=$((deadline - _now))
        [ "$_delay" -gt 0 ] || break
        [ "$_delay" -le 2 ] || _delay=2
        sleep "$_delay"
    done
    print_warning "Services were not confirmed healthy after ${DOCKER_WAIT_TIMEOUT}s. The stack is left running and nothing was rolled back."
    return 2
}

# Pull only missing optional services. Reconfiguration must never move a floating BunkerWeb tag.
_docker_pull_missing_service() {
    local _image
    _image=$(_docker_service_image "$1") || return 1
    [ -n "$_image" ] || return 1
    docker image inspect --format '{{.Id}}' "$_image" >/dev/null 2>&1 && return 0
    if [ "$DOCKER_PULL_EXPLICIT" = "yes" ]; then
        print_error "The $1 image ($_image) is not available locally and --no-pull was requested."
        return 1
    fi
    print_step "📥 Pulling the $1 image"
    _docker_compose pull "$1"
}
