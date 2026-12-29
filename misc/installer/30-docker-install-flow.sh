# Names (one per line) the .env defines that are also exported in this shell: by hand, Compose takes those exported
# values over the .env. Names only, never a value. COMPOSE_PROJECT_NAME has its own warning.
_docker_exported_env_names() {
    local _n
    [ -f "$DOCKER_ENV_FILE" ] || return 0
    while IFS= read -r _n; do
        [ "$_n" != "COMPOSE_PROJECT_NAME" ] || continue
        case "$(declare -p "$_n" 2>/dev/null)" in "declare -"*x*" $_n="*) printf '%s\n' "$_n" ;; esac
    done < <(_docker_env_names "$DOCKER_ENV_FILE")
}

# Post-install summary — per-type entry point, management hints. Secrets are
# NEVER printed; the operator is pointed at the 0600 .env file that holds them.
show_docker_final_info() {
    resolve_display_server_ip
    local ip="${RESOLVED_SERVER_IP:-your-server-ip}"
    local ui_ip="${UI_LISTEN_ADDR_INPUT:-$ip}" api_ip="${API_LISTEN_ADDR_INPUT:-$ip}"
    if [ "$ui_ip" = 0.0.0.0 ] || [ -n "$SERVER_IP_INPUT" ]; then ui_ip="$ip"; fi
    if [ "$api_ip" = 0.0.0.0 ] || [ -n "$SERVER_IP_INPUT" ]; then api_ip="$ip"; fi
    local env_file="$DOCKER_ENV_FILE" _shadowed
    # HTTPS URL port suffix — omitted when the port is the scheme default (443).
    local _https_sfx=""
    [ "$DOCKER_HTTPS_PORT" != "443" ] && _https_sfx=":${DOCKER_HTTPS_PORT}"
    {
        echo
        echo "========================================="
        if [ "$UPGRADE_SCENARIO" = "yes" ]; then
            echo "  🐳 BunkerWeb Docker stack upgraded!"
        elif [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
            echo "  🐳 BunkerWeb Docker stack reconfigured!"
        else
            echo "  🐳 BunkerWeb Docker stack is up!"
        fi
        echo "========================================="
        echo
        if [ "$UPGRADE_SCENARIO" = "yes" ]; then
            echo "  ⬆️  Upgraded            : ${DOCKER_INSTALLED_VERSION:-unknown} -> ${DOCKER_IMAGE_TAG}"
            [ -n "$BACKUP_DIRECTORY" ] && \
                echo "  💾 Pre-upgrade backup : $BACKUP_DIRECTORY"
            [ "$DOCKER_COMPOSE_RENDER_MODE" = "preserve" ] && \
                echo "  📄 docker-compose.yml : kept as you had it (only the image tag changed)"
        fi
        echo "  📂 Compose directory : $DOCKER_PROJECT_DIR"
        echo "  📦 Installation type : $INSTALL_TYPE"
        [ "$INSTALL_TYPE" = "full" ] && \
            echo "  🧩 Variant           : $([ "$DOCKER_AUTOCONF" = "yes" ] && echo "autoconf" || echo "standard")"
        echo "  🏷️  Image tag         : $DOCKER_IMAGE_TAG"
        if [ "$INSTALL_TYPE" = "full" ]; then
            echo "  📝 Local Web UI logs  : $([ "$DOCKER_SYSLOG" = "yes" ] && echo "enabled (bw-logs volume)" || echo "disabled")"
            echo "  🦙 CrowdSec           : $CROWDSEC_INSTALL (AppSec: $CROWDSEC_APPSEC_INSTALL)"
        fi
        echo
        echo "  🔑 Secrets (admin password, API token, DB password, ...) are stored in"
        echo "     the generated env file — readable by root only (mode 0600):"
        echo "       $env_file"
        echo
        if [[ "$INSTALL_TYPE" = manager || "$INSTALL_TYPE" = ui || "$UI_REVERSE_PROXY_INPUT" = no ]]; then
            echo "  🌐 Web UI:  http://${ui_ip}:${DOCKER_UI_PORT}"
        elif [ "$INSTALL_TYPE" = full ]; then
            if [ "$ENABLE_WIZARD" = no ]; then
                echo "  Web UI setup proxy disabled. Configure a UI service or use --ui-direct to reach it."
            else
                echo "  🧙 Finish setup in the web wizard:"
                echo "       https://${ip}${_https_sfx}/setup"
                echo "     (self-signed certificate on first boot — accept the browser warning)"
            fi
        fi
        if [[ "$INSTALL_TYPE" =~ ^(full|manager|ui)$ && "$UI_ADMIN_CREATE" != no ]]; then
            echo "  👤 Web UI admin username : ${UI_ADMIN_USERNAME_INPUT}"
            echo "  🔑 Web UI admin password : see ADMIN_PASSWORD in $env_file"
        fi
        if [ "$SERVICE_API" = yes ] || [ "$INSTALL_TYPE" = api ]; then
            echo "  🌐 FastAPI service:  http://${api_ip}:${DOCKER_FASTAPI_PORT}"
            echo "  👤 FastAPI admin username : ${API_USERNAME_INPUT}"
            echo "  🔑 FastAPI admin password : see API_PASSWORD in $env_file"
            echo "  🛡️  Put this API behind a BunkerWeb instance before exposing it publicly."
        fi
        case "$INSTALL_TYPE" in
            full)
                [ "$DOCKER_AUTOCONF" = "yes" ] && {
                    echo
                    echo "  🤖 Autoconf is active — label your service containers with"
                    echo "     'bunkerweb.*' labels and they are configured automatically."
                }
                ;;
            manager)
                echo
                echo "  🔗 Managed worker instances: ${BUNKERWEB_INSTANCES_INPUT:-<none yet>}"
                echo "  🔑 Shared API token: see API_TOKEN in $env_file"
                echo "     Set the SAME API_TOKEN value on every worker host."
                ;;
            worker)
                echo "  🛰️  This worker is managed by a remote Scheduler/Manager."
                echo "  🔗 Manager IP(s) allowed to push config: ${MANAGER_IP_INPUT}"
                echo
                echo "  ⚠️  Host TCP port ${DOCKER_API_PORT} (internal API) is published on 0.0.0.0."
                echo "     Firewall it so ONLY the manager IP(s) above can reach it."
                echo
                echo "  🔑 Shared API token: see API_TOKEN in $env_file"
                echo "     It must match the manager's API_TOKEN exactly."
                ;;
            scheduler)
                echo "  🧠 Headless Scheduler — no Web UI on this host."
                echo "  🔗 Managed worker instances: ${BUNKERWEB_INSTANCES_INPUT:-<none yet>}"
                echo "  🔑 Shared API token: see API_TOKEN in $env_file"
                echo "     Set the SAME API_TOKEN value on every worker host."
                echo "  🗄️  Database: see DATABASE_URI in $env_file"
                ;;
            ui)
                echo
                echo "  🗄️  This UI shares the database — see DATABASE_URI in $env_file"
                ;;
        esac
        case "$INSTALL_TYPE" in
            worker|scheduler) ;;
            *) print_server_ip_note ;;
        esac
        echo
        echo "  ⚙️  Manage the stack (run from $DOCKER_PROJECT_DIR):"
        if [ -n "${COMPOSE_PROJECT_NAME:-}" ] && [ "$COMPOSE_PROJECT_NAME" != "$(_docker_project_name)" ]; then
            echo "     COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported here and beats the .env: run"
            echo "     'unset COMPOSE_PROJECT_NAME' first, or the commands below act on another project."
        fi
        _shadowed=$(_docker_exported_env_names | tr '\n' ' ')
        if [ -n "$_shadowed" ]; then
            echo "     ${_shadowed% } exported here beat the values of the .env: run"
            echo "     'unset ${_shadowed% }' first, or the commands below use your exported values."
        fi
        echo "       docker compose ps           # status"
        if [ "$CROWDSEC_INSTALL" = yes ]; then
            echo "       docker compose exec crowdsec cscli decisions list"
        fi
        echo "       docker compose logs -f      # follow logs"
        echo "       docker compose down         # stop"
        case "$INSTALL_TYPE" in
            full|manager)
                echo
                case "$(_docker_db_engine)" in
                    postgresql)
                        echo "  🗄️  PostgreSQL runs in the bw-db container; the 'bunkerweb' user password is"
                        echo "     POSTGRES_PASSWORD in $env_file."
                        ;;
                    external)
                        echo "  🗄️  Database: an existing server, see DATABASE_URI in $env_file."
                        echo "     No database container was created; the stack's data lives on that server."
                        ;;
                    *)
                        echo "  🗄️  The $(_docker_db_label) root password is randomized at first boot; it is not"
                        echo "     needed for BunkerWeb. Retrieve it once with:"
                        echo "       docker compose logs bw-db | grep -i 'GENERATED ROOT PASSWORD'"
                        ;;
                esac
                ;;
        esac
        echo "========================================="
        echo
    } >&"${_BW_OUT_FD:-1}"
}

# Back up a file that is about to be overwritten. Secrets stay 0600.
_docker_backup_file() {
    local f="$1" bak
    [ -f "$f" ] || return 0
    bak="${f}.bak.$(date +%s)"
    cp -p "$f" "$bak" 2>/dev/null || cp "$f" "$bak"
    chmod 600 "$bak" 2>/dev/null || true
    print_warning "Backed up existing $(basename "$f") to $(basename "$bak")"
    # The copy keeps what the file held before this run, passwords and DATABASE_URI included (mode 0600).
    case "$(basename "$f")" in
        .env) print_warning "$(basename "$bak") still holds the previous DATABASE_URI and passwords: remove it (shred -u) once the new configuration works." ;;
    esac
}

# Original Redis containers have no installer label. Match the directory, image, volume and network too.
_docker_owns_redis() {
    local project info
    project=$(_docker_project_name)
    info=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|{{index .Config.Labels "com.docker.compose.project.working_dir"}}|{{.Config.Image}}|{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Destination}}|{{.RW}};{{end}}{{range $name, $_ := .NetworkSettings.Networks}}{{$name}};{{end}}' "$1") || return 1
    case "$info" in
        "$project|redis|$DOCKER_PROJECT_DIR|redis:8-alpine|volume|${project}_redis-data|/data|true;${project}_bw-universe;"|\
        "$project|redis|$DOCKER_PROJECT_DIR|valkey/valkey:8-alpine|volume|${project}_valkey-data|/data|true;${project}_bw-universe;") return 0 ;;
        *) return 1 ;;
    esac
}

_docker_owns_api() {
    local project info
    project=$(_docker_project_name)
    info=$(docker inspect -f '{{index .Config.Labels "com.bunkerweb.installer"}}|{{index .Config.Labels "io.bunkerweb.installer.component"}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|{{index .Config.Labels "com.docker.compose.project.working_dir"}}|{{.Config.Image}}|{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Destination}}|{{.RW}};{{end}}{{range $name, $_ := .NetworkSettings.Networks}}{{$name}};{{end}}' "$1") || return 1
    case "$info" in
        "install-bunkerweb.sh|api|$project|bw-api|$DOCKER_PROJECT_DIR|bunkerity/bunkerweb-api:"*"|volume|${project}_bw-api-data|/data|true;${project}_bw-db;${project}_bw-universe;"|\
        "install-bunkerweb.sh|api|$project|bw-api|$DOCKER_PROJECT_DIR|bunkerity/bunkerweb-api:"*"|volume|${project}_bw-api-data|/data|true;${project}_bw-universe;") return 0 ;;
        *) return 1 ;;
    esac
}

# Guard against clobbering an existing stack in the target directory.
# Aborts unless the operator opts in (interactive prompt, or --overwrite-compose).
_docker_check_existing() {
    local existing=""
    [ -f "$DOCKER_COMPOSE_FILE" ] && existing="docker-compose.yml"
    [ -f "$DOCKER_ENV_FILE" ] && existing="${existing:+$existing, }.env"
    [ "$DOCKER_SYSLOG" = "yes" ] && [ "$DOCKER_STACK_DETECTED" != "yes" ] \
        && [ -f "$DOCKER_SYSLOG_FILE" ] && existing="${existing:+$existing, }syslog-ng.conf"
    [ -n "$existing" ] || return 0

    # An upgrade of a stack this script generated is not a clobber. Both files
    # are backed up either way; what is decided here is whether the compose file
    # gets regenerated from the current template or preserved as the operator
    # left it. .env is always rebuilt, with hand-added keys carried over.
    if _docker_stack_update_mode; then
        _docker_backup_file "$DOCKER_ENV_FILE"
        if [ -L "$DOCKER_COMPOSE_FILE" ]; then
            DOCKER_COMPOSE_RENDER_MODE="preserve"
            print_status "Keeping the symlinked docker-compose.yml and its target; --overwrite-compose does not replace symlinks."
        elif [ "$DOCKER_OVERWRITE_EXISTING" = "yes" ]; then
            DOCKER_COMPOSE_RENDER_MODE="rerender"
            print_status "Regenerating docker-compose.yml from the current template (--overwrite-compose)."
        elif _docker_compose_is_pristine; then
            DOCKER_COMPOSE_RENDER_MODE="rerender"
            print_status "docker-compose.yml matches this script's template — regenerating it so new services and settings land."
        else
            DOCKER_COMPOSE_RENDER_MODE="preserve"
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                if ! tui_yesno "Compose File Modified" \
"docker-compose.yml in $DOCKER_PROJECT_DIR does not match what this
script generates — it looks hand-edited, is a symlink, or predates the
checksum the installer now records.

Keep your file and change only the image tag? (recommended)

Answering No regenerates it from the current template; a .bak copy of
your version is kept either way." "yes"; then
                    DOCKER_COMPOSE_RENDER_MODE="rerender"
                fi
            else
                print_warning "docker-compose.yml looks hand-edited — keeping it; only the image tag changes."
                print_warning "Pass --overwrite-compose to regenerate it from the current template instead."
            fi
        fi
        if [ "$DOCKER_COMPOSE_RENDER_MODE" = preserve ] && [ -n "${DOCKER_SETTINGS_CHANGE:-}" ]; then
            print_error "Cannot apply Docker settings while preserving an edited docker-compose.yml. Check your changes before using --overwrite-compose."
            exit 1
        fi
        if [ "$DOCKER_COMPOSE_RENDER_MODE" = preserve ] && { [ "$CROWDSEC_INSTALL" = yes ] || [ -n "$DOCKER_CROWDSEC_FLAG" ]; }; then
            print_error "Cannot manage CrowdSec while preserving an edited docker-compose.yml. Check your custom configuration first."
            exit 1
        fi
        if [ "$DOCKER_SYSLOG_CHANGED" = "yes" ] && [ "$DOCKER_COMPOSE_RENDER_MODE" = "preserve" ]; then
            print_error "Cannot change local log collection while preserving an edited docker-compose.yml."
            print_error "Re-run with --overwrite-compose, or update the compose file manually and retry."
            exit 1
        fi
        [ "$DOCKER_COMPOSE_RENDER_MODE" = "rerender" ] && _docker_backup_file "$DOCKER_COMPOSE_FILE"
        return 0
    fi

    if [ -L "$DOCKER_COMPOSE_FILE" ]; then
        print_error "Refusing to replace a symlinked docker-compose.yml; update its target manually."
        exit 1
    fi
    print_warning "Found existing files in $DOCKER_PROJECT_DIR: $existing"
    if [ "$DOCKER_OVERWRITE_EXISTING" = "yes" ]; then
        print_status "Proceeding with overwrite (--overwrite-compose)."
    elif [ "$INTERACTIVE_MODE" = "yes" ]; then
        if ! tui_yesno "Existing Stack Files" \
            "Existing files in $DOCKER_PROJECT_DIR: ${existing}.\nThey will be backed up (.bak.<timestamp>) and overwritten.\n\nContinue?" "no"; then
            print_error "Aborted — existing files left untouched."
            exit 0
        fi
    else
        print_error "Existing compose files present. Re-run with --overwrite-compose to replace them."
        print_error "If this is a BunkerWeb stack generated by this script, it would have been upgraded in place;"
        print_error "the .env file carries no 'generated by install-bunkerweb.sh' header, so it is not recognised as one."
        exit 1
    fi
    _docker_backup_file "$DOCKER_COMPOSE_FILE"
    _docker_backup_file "$DOCKER_ENV_FILE"
    DOCKER_COMPOSE_RENDER_MODE="rerender"
}

# Install types that own no database, so there is nothing to back up before an
# upgrade. Shared by the Linux and Docker pre-upgrade backups.
_skip_backup_for_type() {
    case "$INSTALL_TYPE" in
        worker|ui|api) return 0 ;;
        *)             return 1 ;;
    esac
}

# The pre-upgrade backup directory: private (0700) and owned by this user, never one somebody else prepared.
# Default: a fresh mktemp -d under /var/tmp, whose name cannot be guessed or pre-created. An operator-chosen path is
# created if missing and must then be a real directory (no link: chmod would follow it) owned by this user.
_docker_prepare_backup_dir() {
    if [ -z "$BACKUP_DIRECTORY" ]; then
        BACKUP_DIRECTORY=$(mktemp -d "/var/tmp/bunkerweb-backup-$(date +%Y%m%d-%H%M%S).XXXXXX" 2>/dev/null) || return 1
        return 0
    fi
    mkdir -p -- "$BACKUP_DIRECTORY" 2>/dev/null || return 1
    [ -d "$BACKUP_DIRECTORY" ] && [ ! -L "$BACKUP_DIRECTORY" ] || return 1
    [ "$(stat -c %u -- "$BACKUP_DIRECTORY" 2>/dev/null)" = "$(id -u)" ] || return 1
    chmod 700 -- "$BACKUP_DIRECTORY"
}

# Pre-upgrade database backup for a Docker stack — the counterpart of
# perform_upgrade_backup() on the Linux side. Runs bwcli inside the scheduler
# container and copies the archive out onto the host.
_docker_upgrade_backup() {
    [ "$UPGRADE_SCENARIO" = "yes" ] || return 0

    if _skip_backup_for_type; then
        print_status "Skipping pre-upgrade backup (a ${INSTALL_TYPE} stack owns no database)."
        return 0
    fi
    if [ "$AUTO_BACKUP" != "yes" ]; then
        print_warning "Automatic backup disabled. Ensure you already performed a manual backup (see https://docs.bunkerweb.io/1.6/upgrading)."
        return 0
    fi

    # bwcli runs *inside* the container, so the scheduler has to be up. docker cp
    # would work against a stopped container, but `exec` would not.
    if ! _docker_compose ps --services --status running 2>/dev/null | grep -qx bw-scheduler; then
        print_warning "The bw-scheduler container is not running, so no automatic backup can be taken."
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            if tui_yesno "Pre-upgrade Backup" \
                "⚠️  bw-scheduler is not running, so no automatic backup can be taken.\n\nUpgrade anyway, without a backup?" "no"; then
                print_warning "Continuing without a backup at your request."
                return 0
            fi
            print_status "Upgrade cancelled."
            exit 0
        fi
        print_error "bw-scheduler is not running — cannot take the pre-upgrade backup."
        print_error "Start the stack first (docker compose up -d), or re-run with --no-auto-backup to upgrade without one."
        exit 1
    fi

    _docker_prepare_backup_dir || {
        print_error "Unable to create backup directory ${BACKUP_DIRECTORY:-under /var/tmp}: it must be a real directory owned by the user running the installer, not a link."
        exit 1
    }
    print_step "💾 Creating pre-upgrade backup in $BACKUP_DIRECTORY"

    # Pass an explicit directory (--directory, since bwcli takes -d for debug).
    # BACKUP_DIRECTORY must NOT be exported into the
    # container: bwcli only auto-creates the directory when it differs from the
    # plugin default, and setting the env var makes the custom path *become*
    # that default, so the command would exit 1 on a stack whose backup
    # directory does not exist yet (a fresh install, or USE_BACKUP=no).
    local _in_container="/var/tmp/bunkerweb-upgrade-backup" _cid _ok="yes"
    _docker_compose exec -T bw-scheduler bwcli plugin backup save --directory "$_in_container" || _ok="no"
    if [ "$_ok" = "yes" ]; then
        _cid=$(_docker_compose ps -q bw-scheduler 2>/dev/null)
        if [ -z "$_cid" ] || ! docker cp "${_cid}:${_in_container}/." "$BACKUP_DIRECTORY/"; then
            _ok="no"
        fi
    fi
    # Exit code 0 is not evidence on its own — confirm an archive actually landed.
    if [ "$_ok" = "yes" ] && [ -z "$(find "$BACKUP_DIRECTORY" -maxdepth 1 -name '*.zip' -size +0 -print -quit 2>/dev/null)" ]; then
        print_error "The backup command reported success but produced no archive in $BACKUP_DIRECTORY."
        _ok="no"
    fi

    if [ "$_ok" = "yes" ]; then
        # The scheduler container runs as a non-root user, so docker cp writes
        # the archive with that UID. Normalise it to root, like every other
        # sensitive file this script produces.
        chown -R root: "$BACKUP_DIRECTORY" 2>/dev/null || true
        print_status "Backup completed: $BACKUP_DIRECTORY"
        return 0
    fi

    print_error "Pre-upgrade backup failed. Nothing was upgraded yet."
    if [ "$INTERACTIVE_MODE" = "yes" ] \
        && tui_yesno "Pre-upgrade Backup" \
            "⚠️  The pre-upgrade backup failed. Upgrade anyway, without a backup?" "no"; then
        print_warning "Continuing without a backup at your request."
        return 0
    fi
    print_error "Take a backup manually (see https://docs.bunkerweb.io/1.6/upgrading),"
    print_error "or re-run with --no-auto-backup to upgrade without one."
    exit 1
}

# Confirm the containers really came up on the new version. For a floating tag
# there is nothing to compare against, so this only reports what is running.
_docker_verify_running_version() {
    local _svc _running
    _svc=$(_docker_probe_service)
    [ -n "$_svc" ] || return 0
    _running=$(_docker_compose exec -T "$_svc" cat /usr/share/bunkerweb/VERSION 2>/dev/null | tr -d '[:space:]')
    if [ -z "$_running" ]; then
        print_warning "Could not read /usr/share/bunkerweb/VERSION from '$_svc' to confirm the upgrade."
        return 1
    fi
    print_status "Running version (${_svc}): ${_running}"
    # Compare as tags, so 1.6.15~rc1 in the container matches the 1.6.15-rc1 tag.
    if ! _docker_tag_is_floating "$DOCKER_IMAGE_TAG" \
        && [ "$(derive_docker_image_tag "$_running")" != "$DOCKER_IMAGE_TAG" ]; then
        print_warning "Running version (${_running}) does not match the requested tag (${DOCKER_IMAGE_TAG})."
        return 1
    fi
    return 0
}

# Compose names a project the way the installer's own name is spelled: lower case, and only [a-z0-9_-] kept.
_docker_normalize_project_name() {
    printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-'
}

# 0 when Compose project $1 has a container (running or not) started from this stack's directory, 1 when it has none,
# 2 when the lookup failed (the reason is left in _DOCKER_LOOKUP_ERROR). The directory label keeps a same-named
# project of another directory from counting. Container ids are the only lines a successful answer holds.
_docker_project_has_containers() {
    local _ids _rc=0
    _ids=$(docker ps -a -q --filter "label=com.docker.compose.project=$1" --filter "label=com.docker.compose.project.working_dir=$DOCKER_PROJECT_DIR" 2>&1) || _rc=$?
    if [ "$_rc" -ne 0 ]; then
        _DOCKER_LOOKUP_ERROR="docker ps exited ${_rc}${_ids:+ ($(_bw_visible "$_ids"))}"
        return 2
    fi
    grep -Eq '^[0-9a-f]+$' <<< "$_ids"
}

# Same contract for the volume <project>_bw-data: the name filter matches substrings, so lines are compared whole.
_docker_project_has_data_volume() {
    local _found _rc=0
    _found=$(docker volume ls -q --filter "name=${1}_bw-data" 2>&1) || _rc=$?
    if [ "$_rc" -ne 0 ]; then
        _DOCKER_LOOKUP_ERROR="docker volume ls exited ${_rc}${_found:+ ($(_bw_visible "$_found"))}"
        return 2
    fi
    grep -Fxq -- "${1}_bw-data" <<< "$_found"
}

# An exported COMPOSE_PROJECT_NAME beat the .env for every Compose call of the older installer, so a stack started
# under it belongs to that project. This installer names the project from the .env (else the directory) and passes it
# with -p: left alone, a re-run would start a second stack on an empty database volume next to the real one. Before
# any Compose call, when such a variable differs from the installer's name and a stack of the installer is there,
# settle who owns it, and stop without changing anything unless it is the installer's name or nobody.
# Ownership is read off Docker: containers of a project started from this very directory (a stopped one counts).
# Neither project has one (a stack taken down with `docker compose down`): a bundled database volume of the exported
# project without one of the installer's name decides. A failed lookup stops the run: it is never "no conflict".
#   exported has containers | installer name has containers | outcome
#   yes                     | no                             | stop: the exported name owns the stack
#   yes                     | yes                            | stop: both do, the operator decides
#   no                      | yes                            | go on (the installer's name owns it), notice later
#   no                      | no                             | bundled database and only the exported volume: stop; else go on
_docker_refuse_stack_of_another_project() {
    [ "$DOCKER_STACK_DETECTED" = "yes" ] && [ -n "${COMPOSE_PROJECT_NAME:-}" ] || return 0
    local _mine _theirs _t=1 _m=1 _tv=1 _mv=1 _env="$DOCKER_ENV_FILE" _evidence
    _mine=$(_docker_project_name)
    _theirs=$(_docker_normalize_project_name "$COMPOSE_PROJECT_NAME")
    [ -n "$_theirs" ] && [ "$_theirs" != "$_mine" ] || return 0
    # No docker binary: the lookups below cannot run, and the flow may install Docker and go on against existing volumes.
    if ! command -v docker >/dev/null 2>&1; then
        print_error "COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported and differs from the installer's project ${_mine}, and the stack in $DOCKER_PROJECT_DIR is already installed: which of the two projects owns it cannot be checked without Docker, so the run stops. Nothing was changed."
        print_error "Install Docker and run the installer again with COMPOSE_PROJECT_NAME still exported, so the ownership can be checked."
        exit 1
    fi
    _t=0; _docker_project_has_containers "$_theirs" || _t=$?
    _m=0; _docker_project_has_containers "$_mine" || _m=$?
    if [ "$_t" -eq 1 ] && [ "$_m" -eq 1 ]; then
        case "$_BW_RECORDED_TYPE" in
            full|manager)
                if [ "${DOCKER_DB_ENGINE_INSTALLED:-mariadb}" != "external" ]; then
                    _tv=0; _docker_project_has_data_volume "$_theirs" || _tv=$?
                    _mv=0; _docker_project_has_data_volume "$_mine" || _mv=$?
                fi
                ;;
        esac
    fi
    if [ "$_t" -eq 2 ] || [ "$_m" -eq 2 ] || [ "$_tv" -eq 2 ] || [ "$_mv" -eq 2 ]; then
        print_error "COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported and differs from the installer's project ${_mine}, but the stack in $DOCKER_PROJECT_DIR could not be checked: ${_DOCKER_LOOKUP_ERROR}."
        print_error "Which of the two projects runs the stack is unknown, so the run stops instead of guessing. Nothing was changed."
        print_error "Fix the Docker access problem and run the installer again."
        exit 1
    fi
    if [ "$_t" -eq 0 ] && [ "$_m" -eq 0 ]; then
        print_error "COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported in your environment, and both Compose projects ${_theirs} and ${_mine} have containers started from $DOCKER_PROJECT_DIR."
        print_error "The installer cannot tell which one is the stack, so the run stops. Nothing was changed."
        print_error "Stop the one you do not want ('docker compose -p <name> down' keeps its volumes), then: if ${_mine} is the stack, run 'unset COMPOSE_PROJECT_NAME'; if ${_theirs} is, set the line COMPOSE_PROJECT_NAME=${_theirs} in ${_env}. Run the installer again."
        exit 1
    fi
    if [ "$_t" -eq 0 ]; then
        _evidence="it has containers started from this directory"
    elif [ "$_m" -ne 0 ] && [ "$_tv" -eq 0 ] && [ "$_mv" -ne 0 ]; then
        # A volume name does not prove the project belongs to this directory: say what exists, and why the run stops.
        print_error "COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported in your environment, no container runs in $DOCKER_PROJECT_DIR, ${_theirs}_bw-data exists and ${_mine}_bw-data does not."
        print_error "The installer uses ${_mine} (the COMPOSE_PROJECT_NAME of ${_env}, else the directory name): the run stops because a second stack on an empty database volume is the likely result. Nothing was changed."
        print_error "If ${_theirs}_bw-data holds this stack's data, set the line COMPOSE_PROJECT_NAME=${_theirs} in ${_env} (edit the existing line, or add it), then run the installer again."
        print_error "If it does not, run 'unset COMPOSE_PROJECT_NAME' and run the installer again."
        exit 1
    elif [ "$_m" -ne 0 ] && [ "$_tv" -eq 0 ] && [ "$_mv" -eq 0 ]; then
        print_error "COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported in your environment, no container runs in $DOCKER_PROJECT_DIR, and both volumes ${_theirs}_bw-data and ${_mine}_bw-data exist."
        print_error "Which one holds this stack's data is unknown, so the run stops. Nothing was changed. First check which volume holds the data (for example with 'docker volume inspect' and by looking at what is in each)."
        print_error "If ${_mine} is the stack, run 'unset COMPOSE_PROJECT_NAME'. If ${_theirs} is, set the line COMPOSE_PROJECT_NAME=${_theirs} in ${_env} (edit the existing line, or add it). Then run the installer again."
        exit 1
    else
        return 0
    fi
    print_error "COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported in your environment, and the stack in $DOCKER_PROJECT_DIR belongs to that Compose project (${_evidence})."
    print_error "The installer uses ${_mine} (the COMPOSE_PROJECT_NAME of ${_env}, else the directory name): a re-run would start a second stack on an empty database volume. Nothing was changed."
    print_error "To keep the stack under its own project, set the line COMPOSE_PROJECT_NAME=${_theirs} in ${_env} (edit the existing line, or add it), then run the installer again."
    print_error "Do not just unset the variable: the installer would then act on ${_mine}, which does not own this stack."
    exit 1
}

# Compose lets an exported COMPOSE_PROJECT_NAME win over the .env file. _docker_compose passes -p, so the installer
# names one project for every Compose call and for the volume check: the stack's own, from its .env or its directory.
_docker_note_ignored_project_variable() {
    [ -n "${COMPOSE_PROJECT_NAME:-}" ] || return 0
    [ "$COMPOSE_PROJECT_NAME" != "$(_docker_project_name)" ] || return 0
    print_warning "COMPOSE_PROJECT_NAME=$(_bw_visible "$COMPOSE_PROJECT_NAME") is exported in your environment and is ignored by this installer: the Compose project is $(_docker_project_name) (the COMPOSE_PROJECT_NAME of the .env, else the directory name)."
    print_warning "Unset the variable before running docker compose by hand in $DOCKER_PROJECT_DIR, or Compose acts on another project."
}

# A fresh full/manager install with a bundled engine mounts <project>_bw-data. When an earlier stack of the same
# Compose project name left that volume behind, the new database would start on its data: the generated password
# does not match it on the same engine, and another engine meets a foreign data directory. Refuse, and never remove
# the volume: the operator decides. Only a stack of this installer that owns a bundled database (DOCKER_STACK_DETECTED
# with a recorded full or manager type) may reuse its own volume; any other .env, a foreign one included, does not.
# The lookup is an exact-name listing: exit 0 and no match is the only "absent". A failed lookup stops the install,
# since the volume cannot be ruled out. _docker_ensure_runtime ran before this: it exits unless a verified docker
# exists and its daemon answered, so a missing binary cannot reach the lookup (and would fail it the same way).
_docker_refuse_leftover_data_volume() {
    case "$INSTALL_TYPE" in full|manager) ;; *) return 0 ;; esac
    [ "$(_docker_db_engine)" = "external" ] && return 0
    if [ "$DOCKER_STACK_DETECTED" = "yes" ]; then
        case "$_BW_RECORDED_TYPE" in full|manager) return 0 ;; esac
    fi
    local _project _volume _found _rc=0
    _project=$(_docker_project_name)
    _volume="${_project}_bw-data"
    # The name filter matches substrings, so the answer is compared line by line with the exact name.
    _found=$(docker volume ls -q --filter "name=${_volume}" 2>&1) || _rc=$?
    if [ "$_rc" -ne 0 ]; then
        print_error "The database volume ${_volume} could not be checked: docker volume ls exited ${_rc}${_found:+ ($(_bw_visible "$_found"))}."
        print_error "A volume left by an earlier stack of the same Compose project would be mounted by the new database and break it, so the install stops instead of guessing."
        print_error "Fix the Docker access problem and run the installer again. Nothing was changed."
        exit 1
    fi
    grep -Fxq -- "$_volume" <<< "$_found" || return 0
    print_error "A database volume of an earlier stack with the same Compose project name exists: ${_volume} (project ${_project}, from the directory name of $DOCKER_PROJECT_DIR)."
    print_error "The new stack would mount it: on the same engine the new database password does not match the stored data, on another engine the server meets a foreign data directory."
    print_error "Either install from a directory whose name gives another Compose project name (--compose-dir), or, if the old data is no longer needed, remove the volume yourself and run the installer again:"
    print_error "  docker volume rm ${_volume}"
    print_error "Nothing was changed."
    exit 1
}

# Orchestrator for INSTALL_TYPE=docker. Renders files, brings the stack up,
# waits for readiness, prints the summary. Called from main(); exits the script.
docker_install_flow() {
    # Runs only after the operator confirmed the configuration. _docker_ensure_runtime
    # performs any Docker install that check_docker_prereqs deferred — so the first
    # system mutation of the Docker path happens here, post-confirm, exactly like
    # the Linux phases run only after the same confirm screen.
    _docker_ensure_runtime
    if [ "$DOCKER_NEED_INSTALL" = yes ]; then
        _docker_check_crowdsec_version
        _docker_create_project_dir
    fi
    # Docker is installed and verified from here on; nothing is rendered, pulled or started yet.
    _docker_note_ignored_project_variable
    _docker_refuse_leftover_data_volume
    local _crowdsec_ids="" _redis_ids="" _api_ids="" _cid
    if [ "$INSTALL_TYPE" = full ] && { [ "$SERVICE_API" = yes ] || [ "$DOCKER_FASTAPI_REQUESTED" = no ]; }; then
        _api_ids=$(docker ps -aq --filter "label=com.docker.compose.project=$(_docker_project_name)" --filter "label=com.docker.compose.service=bw-api") ||
            _docker_option_error "Could not check existing FastAPI containers."
        for _cid in $_api_ids; do
            if [ "$DOCKER_STACK_DETECTED" != yes ] || ! _docker_owns_api "$_cid"; then
                _docker_option_error "Refusing to replace a bw-api container whose ownership could not be verified."
            fi
        done
    fi
    if [ "$DOCKER_REDIS_REQUESTED" = yes ]; then
        _redis_ids=$(docker ps -aq --filter "label=com.docker.compose.project=$(_docker_project_name)" --filter "label=com.docker.compose.service=redis") ||
            _docker_option_error "Could not check existing Redis containers."
        for _cid in $_redis_ids; do
            if [ "$DOCKER_STACK_DETECTED" != yes ] || ! _docker_owns_redis "$_cid"; then
                _docker_option_error "Refusing to replace a Redis container whose ownership could not be verified."
            fi
        done
    fi
    if [ "$CROWDSEC_INSTALL" = yes ] || { [ "$DOCKER_CROWDSEC_FLAG" = --no-crowdsec ] && [ -n "$CROWDSEC_API_KEY" ]; }; then
        _crowdsec_ids=$(_docker_crowdsec_containers) || { print_error "Could not check existing CrowdSec containers."; exit 1; }
        for _cid in $_crowdsec_ids; do
            if [ "$CROWDSEC_INSTALL" = yes ] && ! _docker_container_is_managed "$_cid" crowdsec; then
                print_error "Refusing to replace a CrowdSec container this installer does not own."
                exit 1
            fi
        done
    fi

    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        print_step "🐳 Upgrading the BunkerWeb Docker stack in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = yes ] && [ -n "$DOCKER_SETTINGS_CHANGE" ]; then
        print_step "🐳 Reconfiguring the Docker stack in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = yes ] && [ -n "$DOCKER_CROWDSEC_FLAG" ]; then
        print_step "🐳 Reconfiguring CrowdSec in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = "yes" ] && [ "$DOCKER_DB_REPLACED" = "yes" ] && [ "$DOCKER_SYSLOG_CHANGED" != "yes" ]; then
        print_step "🐳 Applying the new database connection in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = "yes" ] && [ "$DOCKER_SYSLOG_CHANGED" != "yes" ]; then
        print_step "🐳 Applying the new TOTP_ENCRYPTION_KEYS in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
        print_step "🐳 Reconfiguring local Web UI log collection in $DOCKER_PROJECT_DIR"
    else
        print_step "🐳 Generating the BunkerWeb Docker stack in $DOCKER_PROJECT_DIR"
    fi

    # Back up BEFORE anything on disk changes, so a failure here leaves the
    # running stack and its files exactly as they were.
    _docker_upgrade_backup

    _docker_snapshot_upgrade_files || { print_error "Cannot save the original upgrade files."; exit 1; }
    _docker_check_existing
    _docker_capture_env_extras || { print_error "Cannot safely preserve the existing Docker .env."; exit 1; }
    # Re-evaluate ownership before .env is rendered; this prevents a file that
    # disappeared after preference collection from carrying a stale checksum.
    render_docker_syslog_config
    render_docker_env
    _docker_restore_env_extras
    if [ "$DOCKER_COMPOSE_RENDER_MODE" = "preserve" ]; then
        print_status "Keeping the existing docker-compose.yml; only the image tag changed."
        # A hand-edited compose may reference a variable the regenerated .env no
        # longer defines — catch that here rather than halfway through `up -d`.
        if ! _docker_compose config -q >/dev/null 2>&1; then
            print_error "The existing docker-compose.yml failed validation against the updated .env:"
            _docker_compose config >/dev/null || true
            print_error "Fix docker-compose.yml, or re-run with --overwrite-compose to regenerate it."
            exit 1
        fi
    else
        render_docker_compose
        _docker_record_compose_checksum
    fi
    _docker_record_syslog_checksum

    if [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
        if [ "$DOCKER_FASTAPI_REQUESTED" = yes ] && [ -z "$_api_ids" ] && ! _docker_pull_missing_service bw-api; then
            _docker_option_error "Failed to prepare the FastAPI image. No containers were recreated."
        fi
        if [[ "$DOCKER_REDIS" = redis || "$DOCKER_REDIS" = valkey ]] && ! _docker_pull_missing_service redis; then
            print_error "Failed to prepare the Redis service image. No containers were recreated."
            exit 1
        fi
        if [ "$DOCKER_SYSLOG" = yes ] && ! _docker_pull_missing_service bw-syslog; then
            print_error "Failed to prepare the bw-syslog image; no containers were recreated."
            exit 1
        fi
        if [ "$CROWDSEC_INSTALL" = yes ] && ! _docker_pull_missing_service crowdsec; then
            print_error "Failed to prepare the CrowdSec image. No containers were recreated."
            exit 1
        fi
    elif [ "$DOCKER_PULL" = "yes" ]; then
        print_step "📥 Pulling container images"
        if ! _docker_compose pull; then
            print_error "Failed to pull the container images."
            if [ "$UPGRADE_SCENARIO" = "yes" ]; then
                print_error "The stack was NOT recreated — the previous version is still running."
            fi
            exit 1
        fi
    fi

    if ! _docker_prepare_upgrade_verification; then
        print_error "Could not resolve deployment images and restart baselines; no containers were recreated."
        exit 1
    fi

    print_step "🚀 Starting the stack"
    # Deliberately `up -d` rather than the `down` + `up -d` of the manual
    # procedure in docs/upgrading.md: Compose recreates only the containers
    # whose image actually changed, so downtime is shorter and no volume is
    # ever in play. Do not "fix" this to match the docs.
    # No --remove-orphans: a topology change is already gated behind
    # --force-type-change, and running it with a mismatched project name would
    # remove containers this stack does not own.
    local _verified=yes _timed_out=no _rc=0
    _DOCKER_RECREATION_STARTED=yes
    if [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
        _docker_compose up -d --pull never || _verified=no
    else
        _docker_compose up -d || _verified=no
    fi
    if [ "$_verified" = "yes" ]; then
        wait_for_docker_stack_ready || _rc=$?
        # A slow first start (DB connect, migration, first job run, first push)
        # is not a failed deployment: warn, keep the stack, exit 2.
        if [ "$_rc" = 2 ]; then
            _timed_out=yes
        elif [ "$_rc" != 0 ]; then
            _verified=no
        fi
        [ "$_rc" = 0 ] || print_warning "Check progress with: cd $DOCKER_PROJECT_DIR && docker compose ps"
        [ "$_timed_out" = no ] || print_warning "Wait longer with --docker-wait-timeout N."
    fi

    if [ "$_verified" = "yes" ] && [ "$_timed_out" = "no" ]; then
        if [ "$DOCKER_FASTAPI_REQUESTED" = no ]; then
            for _cid in $_api_ids; do
                if ! _docker_owns_api "$_cid" || ! docker rm -f "$_cid" >/dev/null; then
                    _docker_option_error "Could not remove the previous FastAPI container. Check its published port and retry --no-api."
                fi
                print_status "Removed the previous FastAPI container and kept its data volume."
            done
        fi
        if [ "$CROWDSEC_INSTALL" = yes ]; then
            _cid=$(_docker_compose ps -q crowdsec) || _cid=""
            if [ -z "$_cid" ] || [ "$(docker inspect -f '{{.State.Health.Status}}' "$_cid" 2>/dev/null)" != healthy ]; then
                print_warning "CrowdSec is not healthy yet. Check it in $DOCKER_PROJECT_DIR with: docker compose logs crowdsec"
            fi
        elif [ "$DOCKER_CROWDSEC_FLAG" = --no-crowdsec ]; then
            for _cid in $_crowdsec_ids; do
                if _docker_container_is_managed "$_cid" crowdsec && docker rm -f "$_cid" >/dev/null; then
                    print_status "Removed the installer-owned CrowdSec container and kept its volumes."
                else
                    print_warning "Could not verify ownership of the previous CrowdSec container or remove it. Check it manually."
                fi
            done
        fi
        if [[ "$DOCKER_REDIS" = off || "$DOCKER_REDIS" = external ]]; then
            for _cid in $_redis_ids; do
                if ! _docker_owns_redis "$_cid" || ! docker rm -f "$_cid" >/dev/null; then
                    _docker_option_error "Could not remove the previous Redis container. Check its published port and retry."
                fi
                print_status "Removed the previous Redis container and kept its data volume."
            done
        fi
        _docker_remove_managed_syslog || print_warning "The stack is ready, but the previous collector was not removed automatically."
    elif [ "$DOCKER_FASTAPI_REQUESTED" = no ] && [ -n "$_api_ids" ]; then
        print_warning "FastAPI may still be published. Check access and retry --no-api once the stack is healthy."
    fi

    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        _docker_verify_running_version   || _verified="no"
        if [ "$_verified" != "yes" ]; then
            print_error "Upgrade verification failed — see the warnings above."
            # No automatic rollback: 'alembic upgrade head' may already have
            # migrated the schema, and putting the old tag back would leave an
            # old binary running against a new schema. Restore first, redeploy
            # second — the order the documented rollback uses.
            print_error "Do NOT simply redeploy the old tag: the database schema may already be migrated."
            if [ -n "$BACKUP_DIRECTORY" ]; then
                print_error "Restore the pre-upgrade backup in ${BACKUP_DIRECTORY} first, then redeploy tag '${DOCKER_INSTALLED_TAG}':"
            else
                print_error "Restore a backup first, then redeploy tag '${DOCKER_INSTALLED_TAG}':"
            fi
            print_error "  https://docs.bunkerweb.io/1.6/upgrading#rollback"
            exit 1
        fi
    fi
    [ "$_verified" = yes ] || { print_error "The stack did not become ready."; exit 1; }

    show_docker_final_info
    if [ "$_timed_out" = yes ]; then
        print_warning "The services were not confirmed healthy within ${DOCKER_WAIT_TIMEOUT}s; nothing was rolled back."
        exit 2
    fi
}

# Generate a URL-safe random secret of N characters (default 32), all in [A-Za-z0-9].
# tr drops the "+", "/" and "=" of openssl's base64, so that output can fall short of N; a short
# result goes on to the next source instead of being returned (the web UI drops a
# TOTP_ENCRYPTION_KEYS entry that is not exactly 43 characters long). When neither openssl nor
# /dev/urandom supplies N characters it fails with nothing on stdout: never derive a secret from
# the clock. Callers: VAR=$(generate_secret N) || secret_generation_failed
generate_secret() {
    local length="${1:-32}"
    local out=""

    if command -v openssl >/dev/null 2>&1; then
        out=$(openssl rand -base64 $((length * 2)) 2>/dev/null | tr -dc 'A-Za-z0-9' | head -c "$length")
    fi

    if [ "${#out}" -lt "$length" ] && [ -r /dev/urandom ]; then
        out=$(LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$length")
    fi

    [ "${#out}" -ge "$length" ] || return 1

    printf '%s' "$out"
}

# Stop the run when generate_secret failed. An exit inside $(...) would only leave the subshell,
# so each caller checks the status and calls this.
secret_generation_failed() {
    print_error "Cannot generate a random secret: neither openssl nor /dev/urandom returned enough data."
    print_error "Install openssl or make /dev/urandom readable, then re-run."
    exit 1
}

# Generates a UI admin password matching the UI regex (≥8, lower/upper/digit/special): 18 + Aa1!.
generate_ui_admin_password() {
    local base
    base=$(generate_secret 18) || return 1
    printf '%sAa1!' "$base"
}

# Validate a UI admin password against the same character classes the UI requires.
# Returns 0 if valid, 1 otherwise.
validate_ui_admin_password() {
    local pw="$1"

    if [ -z "$pw" ] || [ "${#pw}" -lt 8 ]; then
        return 1
    fi
    [[ "$pw" =~ [a-z] ]] || return 1
    [[ "$pw" =~ [A-Z] ]] || return 1
    [[ "$pw" =~ [0-9] ]] || return 1
    [[ "$pw" =~ [^A-Za-z0-9] ]] || return 1
    # CR/LF would split the line-oriented files the password is written to.
    [[ "$pw" == *$'\n'* || "$pw" == *$'\r'* ]] && return 1
    return 0
}

# DB password — looser than UI rule (MariaDB/Postgres accept short/digit-only).
# Rejects chars that break unquoted shell + SQL pipelines (CREATE USER, GRANT, DSN).
validate_db_password() {
    local pw="$1"

    if [ -z "$pw" ] || [ "${#pw}" -lt 8 ]; then
        return 1
    fi
    # Reject ' " \ ` — break heredoc CREATE USER, DSN assembly, shell history.
    if [[ "$pw" == *\'* ]] || [[ "$pw" == *\"* ]] || [[ "$pw" == *\\* ]] || [[ "$pw" == *\`* ]]; then
        return 1
    fi
    # CR/LF would split the line-oriented files the password is written to.
    [[ "$pw" == *$'\n'* || "$pw" == *$'\r'* ]] && return 1
    return 0
}

# Redis requirepass — written into redis.conf via _redis_conf_set.
# Reject whitespace and chars that break the config line or shell/DSN assembly.
validate_redis_password() {
    local pw="$1"

    if [ -z "$pw" ] || [ "${#pw}" -lt 8 ]; then
        return 1
    fi
    # Reject ' " \ ` # and whitespace — break redis.conf requirepass line, DSN, shell history.
    if [[ "$pw" == *\'* ]] || [[ "$pw" == *\"* ]] || [[ "$pw" == *\\* ]] || [[ "$pw" == *\`* ]] \
        || [[ "$pw" == *"#"* ]] || [[ "$pw" =~ [[:space:]] ]]; then
        return 1
    fi
    return 0
}

# DB identifier — SQL-safe ASCII that survives a URL path component intact.
# Matches MariaDB/Postgres unquoted-identifier rules.
validate_db_identifier() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 63 ] || return 1
    [[ "$s" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]
}

# Hostname / IPv4 / IPv6 — rejects whitespace, shell metas, @:/ DSN separators.
# Two valid shapes: bracketed IPv6 `[2001:db8::1]`, or alnum-leading host (RFC 1123 §2.1).
# Leading dash explicitly rejected — `mariadb -h -Smalicious` would otherwise inject `-S`.
validate_db_host() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 253 ] || return 1
    [[ "$s" =~ ^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9][A-Za-z0-9._-]*)$ ]]
}

# UI admin username — mirrors UI's server-side rule (alnum + . _ -, 1–64 chars).
# Catches malformed values before they land in ui.env and gunicorn rejects on first boot.
validate_ui_admin_username() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 64 ] || return 1
    [[ "$s" =~ ^[A-Za-z0-9._-]+$ ]]
}

# Docker image tag — Docker Hub tag grammar: first char alnum or '_', then
# alnum/'.'/'_'/'-', 1–128 chars. A leading '.' or '-' is invalid.
# Rejects ':' and '/' so callers always form "${image}:${tag}" themselves.
validate_docker_image_tag() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 128 ] || return 1
    [[ "$s" =~ ^[A-Za-z0-9_][A-Za-z0-9._-]*$ ]]
}

# Turn a BunkerWeb version into a Docker-Hub-safe image tag.
# Debian-style versions use '~' (e.g. 1.6.10~rc7) which Docker tags forbid → '-'.
# Empty input falls back to "1.6": the 1.6 installer never pulls another line.
derive_docker_image_tag() {
    local v="${1:-}"
    if [ -z "$v" ]; then
        printf '1.6'
        return 0
    fi
    printf '%s' "${v//\~/-}"
}

# A tag that is not a full X.Y.Z version is a floating alias (latest, testing,
# dev, or a line alias such as 1.6) rather than a pinned version: the image behind
# it moves without the tag string changing, so tag equality proves nothing about
# what is running.
_docker_tag_is_floating() {
    case "${1:-}" in
        [0-9]*.*.*) return 1 ;;
        *)          return 0 ;;
    esac
}

# Numeric X.Y.Z core of a version or tag, with any pre-release suffix dropped:
# 1.6.15-rc1 -> 1.6.15, 1.6.15~rc1 -> 1.6.15, 1.6.15 -> 1.6.15. Empty when the
# argument is not a full dotted numeric version (latest/testing/dev, or a line
# alias such as 1.6, which is floating and must not enter downgrade comparisons).
_docker_version_core() {
    local v="${1:-}"
    v="${v%%[-~]*}"
    case "$v" in
        [0-9]*[!0-9.]*) printf '' ;;
        [0-9]*.*.*)     printf '%s' "$v" ;;
        *)              printf '' ;;
    esac
}

# Pre-release rank for a version/tag whose numeric core already matches
# another one: stable (no `-`/`~` suffix) always outranks any rcN, and a
# higher N outranks a lower one. Maps to a fixed-width "rcNNNNN" token so a
# plain lexicographic sort orders it correctly against another rc token and
# against "zzz" (stable, or any suffix this does not recognise — never
# mistaken for older than a known rc).
_docker_prerelease_rank() {
    local v="${1:-}" suffix n
    suffix="${v#*[-~]}"
    [ "$suffix" = "$v" ] && { printf 'zzz'; return 0; }
    case "$suffix" in
        rc[0-9]*)
            n="${suffix#rc}"
            n="${n%%[!0-9]*}"
            printf 'rc%05d' "$((10#$n))"
            ;;
        *) printf 'zzz' ;;
    esac
}

# 0 when $2 (target) is an OLDER release than $1 (installed): either a lower
# numeric core, or the same core with an older pre-release rank (stable beats
# any rcN, a higher rcN beats a lower one, rcN -> stable is always forward).
# Comparing the full strings would break the core check, because `sort -V`
# orders 1.6.15 BEFORE 1.6.15-rc1.
# Returns 1 (not a downgrade) whenever either side has no comparable core,
# which also leaves floating tags (latest, testing) unordered. A line alias
# (1.6) is still compared by line: 1.7.x -> 1.6 is a downgrade.
_docker_is_downgrade() {
    local _from_core _to_core _from_rank _to_rank _older _from_line
    _from_core=$(_docker_version_core "${1:-}")
    _to_core=$(_docker_version_core "${2:-}")
    if [ -n "$_from_core" ] && [[ "${2:-}" =~ ^[0-9]+\.[0-9]+$ ]]; then
        _from_line="${_from_core%.*}"
        [ "$_from_line" != "$2" ] || return 1
        _older=$(printf '%s\n%s\n' "$_from_line" "$2" | sort -V | head -n1)
        [ "$_older" = "$2" ]
        return $?
    fi
    [ -n "$_from_core" ] && [ -n "$_to_core" ] || return 1
    if [ "$_from_core" = "$_to_core" ]; then
        _from_rank=$(_docker_prerelease_rank "${1:-}")
        _to_rank=$(_docker_prerelease_rank "${2:-}")
        [ "$_from_rank" = "$_to_rank" ] && return 1
        _older=$(printf '%s\n%s\n' "$_from_rank" "$_to_rank" | sort | head -n1)
        [ "$_older" = "$_to_rank" ]
        return $?
    fi
    _older=$(printf '%s\n%s\n' "$_from_core" "$_to_core" | sort -V | head -n1)
    [ "$_older" = "$_to_core" ]
}

# URL-encode for SQLAlchemy DSN user:password — escapes @ : / % ? # & cleanly.
# Requires python3 (refuse pass-through; reserved chars would corrupt the DSN).
urlencode_dsn_part() {
    local raw="$1"
    if ! command -v python3 >/dev/null 2>&1; then
        print_error "python3 is required to safely URL-encode database credentials."
        print_error "Install python3 (apt install python3 / dnf install python3) and retry."
        return 1
    fi
    python3 -c 'import sys, urllib.parse; sys.stdout.write(urllib.parse.quote(sys.argv[1], safe=""))' "$raw"
}

# Default TCP port per external-DB engine.
default_db_port() {
    case "$1" in
        mariadb|mysql) echo "3306" ;;
        postgresql)    echo "5432" ;;
        *)             echo "" ;;
    esac
}
