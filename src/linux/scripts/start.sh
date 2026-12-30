#!/bin/bash

# Source the utils helper script
# shellcheck disable=SC1091
source /usr/share/bunkerweb/helpers/utils.sh
# shellcheck disable=SC1091
source /usr/share/bunkerweb/scripts/safe-fs.sh

# Get the highest Python version available and export it
PYTHON_BIN=$(get_python_bin)
export PYTHON_BIN

# Set the PYTHONPATH
BW_PYTHONPATH=$(get_bunkerweb_pythonpath)
export PYTHONPATH="$BW_PYTHONPATH"

NGINX_BIN=$(get_nginx_bin)
NGINX_CONF_DIR=$(get_nginx_conf_dir)
# Display usage information
function display_help() {
    echo "Usage: $(basename "$0") [start|stop|reload|restart]"
    echo "Options:"
    echo "  start:   Create configurations and start the bunkerweb service."
    echo "  stop:    Stop the bunkerweb service."
    echo "  reload:  Reload the bunkerweb service."
    echo "  restart: Stop and then start the bunkerweb service."
}

function generate_tmp_env_content() {
    cat <<EOF
IS_LOADING=yes
USE_BUNKERNET=no
SEND_ANONYMOUS_REPORT=no
SERVER_NAME=
USE_IPV6=${USE_IPV6}
DNS_RESOLVERS=${DNS_RESOLVERS}
API_LISTEN_HTTP=${API_LISTEN_HTTP}
API_HTTP_PORT=${API_HTTP_PORT}
API_LISTEN_HTTPS=${API_LISTEN_HTTPS}
API_HTTPS_PORT=${API_HTTPS_PORT}
API_LISTEN_IP=${API_LISTEN_IP}
API_SERVER_NAME=${API_SERVER_NAME}
API_WHITELIST_IP=${API_WHITELIST_IP}
API_TOKEN=${API_TOKEN}
USE_REAL_IP=${USE_REAL_IP}
USE_PROXY_PROTOCOL=${USE_PROXY_PROTOCOL}
REAL_IP_FROM=${REAL_IP_FROM}
REAL_IP_HEADER=${REAL_IP_HEADER}
HTTP_PORT=${HTTP_PORT}
HTTPS_PORT=${HTTPS_PORT}
KEEP_CONFIG_ON_RESTART=${KEEP_CONFIG_ON_RESTART}
EOF
}

function write_tmp_env_file() {
    local tmp_env_path="$1"
    local tmp_env_content="$2"
    # /var/tmp/bunkerweb is nginx's and nginx can swap the directory itself: staged and renamed as nginx, so a swap
    # cannot make root write into another directory. Only nginx reads the file (gen/main.py runs as nginx).
    printf "%s\n" "$tmp_env_content" | bw_write_file_as_nginx "$tmp_env_path" 660
}


# A stop requested while nginx starts is no failed start, see start_nginx
stop_requested="no"

# Ends the start once a stop was requested: never a fallback, never another nginx
function exit_if_stop_requested() {
    if [ "$stop_requested" == "yes" ] ; then
        log "SYSTEMCTL" "ℹ️" "BunkerWeb start interrupted by a stop request"
        exit 0
    fi
}

# Renders the loading configuration, which the scheduler replaces with its push. Used on a regular start
# and when a preserved configuration fails to start. The generator publishes a complete render only and
# clears the install sentinel itself.
function render_temp_config() {
    rm -f /var/tmp/bunkerweb/needs_config
    if ! run_as_nginx env PYTHONPATH="$BW_PYTHONPATH" "$PYTHON_BIN" /usr/share/bunkerweb/gen/main.py \
        --variables "$tmp_env_path"; then
        # A render cut short by the stop that was requested meanwhile is a stop, not a failure
        exit_if_stop_requested
        log "SYSTEMCTL" "❌" "Error while generating config from $tmp_env_path"
        return 1
    fi
}

# Starts nginx once. nginx forks only after it parsed the configuration and ran init_by_lua (which
# nginx -t never does), so a failure of either surfaces as its exit status.
function start_nginx() {
    nginx_rc=""
    # The trap runs once the render before is over: a stop requested by then ends the start
    exit_if_stop_requested
    # An unclean stop (SIGKILL, crash) or a start that failed half way leaves the internal API socket behind,
    # and nginx refuses to bind over it. Only when no nginx is alive: removing the path under a running nginx
    # would cut its internal API off.
    if ! { [ -f /var/run/bunkerweb/nginx.pid ] && kill -0 "$(cat /var/run/bunkerweb/nginx.pid 2>/dev/null)" 2>/dev/null; }; then
        rm -f /var/run/bunkerweb/api-internal.sock
    fi
    # The ModSecurity Concurrent audit storage is validated, and created when missing, by the user that runs
    # the nginx worker: a directory root made would be one the worker cannot write.
    if ! run_as_nginx env PYTHONPATH="$BW_PYTHONPATH" "$PYTHON_BIN" /usr/share/bunkerweb/utils/modsecurity_audit.py "$NGINX_CONF_DIR/variables.env"; then
        exit_if_stop_requested
        log "SYSTEMCTL" "❌" "Invalid ModSecurity audit storage, refusing to start nginx"
        return 1
    fi
    log "SYSTEMCTL" "ℹ️" "Starting nginx ..."
    if [ "$(uname)" = "FreeBSD" ]; then
        "$NGINX_BIN" -e /var/log/bunkerweb/error.log
        nginx_rc=$?
    else
        run_as_nginx "$NGINX_BIN" -e /var/log/bunkerweb/error.log
        nginx_rc=$?
    fi
    # A failure caused by the stop itself must not read as a failed start
    [ "$nginx_rc" -ne 0 ] && exit_if_stop_requested
    [ "$nginx_rc" -eq 0 ]
}

# Start the bunkerweb service
function start() {

    # Set the PYTHONPATH
    export PYTHONPATH="$BW_PYTHONPATH"

    log "SYSTEMCTL" "ℹ️" "Starting BunkerWeb service ..."

    if command -v setcap >/dev/null 2>&1 && [ -x "$NGINX_BIN" ]; then
        setcap 'CAP_NET_BIND_SERVICE=+eip' "$NGINX_BIN" || true
    fi
    if [ -d "$NGINX_CONF_DIR" ]; then
        bw_chown_tree nginx:nginx "$NGINX_CONF_DIR"
    fi

    # Create dummy variables.env
    if [ ! -f /etc/bunkerweb/variables.env ]; then
        {
            echo "# remove IS_LOADING=yes when your config is ready"
            echo "IS_LOADING=yes"
            echo "SERVER_NAME="
            echo "DNS_RESOLVERS=86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1" # DNS4EU, Cloudflare
            echo "HTTP_PORT=80"
            echo "HTTPS_PORT=443"
            echo "API_LISTEN_IP=127.0.0.1"
            echo "API_TOKEN="
            echo "KEEP_CONFIG_ON_RESTART=yes"
        } | bw_create_file /etc/bunkerweb/variables.env 660 root:nginx
        log "SYSTEMCTL" "ℹ️" "Created dummy variables.env file"
    fi

    # Create the PID, TMP and LOG folders a reboot wipes. Never re-owned through a link nginx may have planted.
    bw_ensure_dir /var/run/bunkerweb || exit 1
    bw_ensure_dir /var/tmp/bunkerweb 2770 || exit 1
    bw_ensure_dir /var/log/bunkerweb || exit 1

    # Stop nginx if it's running
    stop

    # Generate temp conf for nginx
    # Default values
    declare -A defaults=(
        [USE_IPV6]="no"
        [DNS_RESOLVERS]="86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1" # DNS4EU, Cloudflare
        [API_LISTEN_HTTP]="yes"
        [API_LISTEN_HTTPS]="no"
        [API_HTTP_PORT]="5000"
        [API_HTTPS_PORT]="5443"
        [API_LISTEN_IP]="127.0.0.1"
        [API_SERVER_NAME]="bwapi"
        [API_WHITELIST_IP]="127.0.0.0/8"
        [API_TOKEN]=""
        [USE_REAL_IP]="no"
        [USE_PROXY_PROTOCOL]="no"
        [REAL_IP_FROM]="192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
        [REAL_IP_HEADER]="X-Forwarded-For"
        [HTTP_PORT]="80"
        [HTTPS_PORT]="443"
        [KEEP_CONFIG_ON_RESTART]="yes"
        # Secure enrollment. Declared here because the loader below only honours keys that exist in
        # this map -- an unlisted key in variables.env is silently dropped, which is how a code set
        # by the operator would have looked like "enrollment just does nothing".
        [API_URL]=""
        [INSTANCE_ENROLLMENT_CODE]=""
        [INSTANCE_ENROLLMENT_HOSTNAME]=""
    )

    # File containing the environment variables
    env_file="/etc/bunkerweb/variables.env"

    # Load variables safely
    if [ -f "$env_file" ]; then
        while IFS='=' read -r key value; do
            # Skip empty lines and comments
            [[ -z "$key" || "$key" =~ ^# ]] && continue
            # Trim whitespace from key
            key=$(echo "$key" | xargs)
            # Only process recognized keys. Test that the key EXISTS, not that its default is
            # non-empty : API_TOKEN is declared with an empty default, so testing the value
            # skipped it entirely and the temp config was generated with no token at all.
            if [[ -v "defaults[$key]" ]]; then
                # Set variable if defined and non-empty in the file. printf -v assigns without
                # evaluating: /etc/bunkerweb is owned by nginx:nginx and every unit runs as root,
                # so eval here ran a value's command substitution as root.
                [[ -n "$value" ]] && printf -v "$key" '%s' "$value"
            fi
        done < "$env_file"
    fi

    # Assign default values for unset variables
    for key in "${!defaults[@]}"; do
        value="${!key:-}"
        if [ -z "$value" ]; then
            printf -v "$key" '%s' "${defaults[$key]}"
        fi
    done

    tmp_env_path="/var/tmp/bunkerweb/tmp.env"
    # Keep this name in step with pushswap.lua and gen/sync_tree.py.
    install_sentinel="/etc/nginx/.bw-install-incomplete"
    tmp_env_content="$(generate_tmp_env_content)"
    regenerate_temp_config=false

    tmp_env_path="/var/tmp/bunkerweb/tmp.env"

    if [[ "$KEEP_CONFIG_ON_RESTART" == "no" ]] || [[ ! -f "$tmp_env_path" ]] ; then
        regenerate_temp_config=true
    elif [ -e "$install_sentinel" ] ; then
        log "SYSTEMCTL" "⚠️" "Interrupted configuration install, regenerating the loading configuration"
        regenerate_temp_config=true
    else
        log "SYSTEMCTL" "ℹ️" "Preserving current config on restart, asking the scheduler for the latest one ..."
        # Deliberately NOT set_loading_state -- see the same branch in src/bw/entrypoint.sh:
        # IS_LOADING=yes gates nine core plugins' is_needed(), so it left a restarted instance
        # serving traffic with its access controls off. Keep enforcing the configuration that is
        # already there and ask for a fresh one instead.
        # Created AS NGINX on purpose: the folder is nginx's, so root must not write in it (a
        # link planted there would be followed), and nginx is what deletes the marker (POST /confs
        # in api.lua).
        run_as_nginx touch /var/tmp/bunkerweb/needs_config
    fi

    write_tmp_env_file "$tmp_env_path" "$tmp_env_content" || {
        log "SYSTEMCTL" "❌" "Error while writing $tmp_env_path"
        exit 1
    }

    # Generate instance-local certificates as the same user that reads them.
    if ! run_as_nginx env API_LISTEN_HTTPS="$API_LISTEN_HTTPS" bash -c \
        'source /usr/share/bunkerweb/helpers/utils.sh; generate_default_server_cert && generate_api_server_cert'; then
        log "SYSTEMCTL" "❌" "Failed to provision internal certificates"
        exit 1
    fi

    # Redeem a one-time enrollment code, if one was configured, before the first render. Run as
    # nginx like the certificates above, so the credential file is owned by the user api.lua reads
    # it as. Never fatal: an instance that cannot enroll still boots, loudly unenrolled.
    if [ -n "$INSTANCE_ENROLLMENT_CODE" ] ; then
        # Exported, NOT passed as `env VAR=value` arguments: an argv element is world-readable in
        # /proc/<pid>/cmdline for the life of the call, and any local user could `ps auxww` the
        # join code and race the instance to redeem it. run_as_nginx uses setpriv/runuser/sudo -E/
        # su -m, all of which carry the environment through.
        export API_URL INSTANCE_ENROLLMENT_CODE INSTANCE_ENROLLMENT_HOSTNAME
        run_as_nginx bash -c 'source /usr/share/bunkerweb/helpers/utils.sh; redeem_enrollment_code "SYSTEMCTL"' || true
        unset INSTANCE_ENROLLMENT_CODE
    fi

    # An instance that WAS enrolled and no longer holds its credential answers only to a credential
    # it lost, so every control-plane push to it is refused with nothing to read. Refuse to start
    # instead, with the one message that says how to recover (PO ruling 2026-09-02). Unconditional:
    # the loss is exactly the case where no enrollment code was configured. Run as nginx like the
    # redemption above, so the marker it may write is owned by the user api.lua reads as.
    if ! run_as_nginx bash -c 'source /usr/share/bunkerweb/helpers/utils.sh; check_instance_credential "SYSTEMCTL"' ; then
        exit 1
    fi

    # From here a stop request is recorded, not obeyed on the spot: it is acted on between the steps, so it
    # can never be mistaken for a failed start. The default action is back once the start is over.
    trap 'stop_requested=yes' TERM INT

    if [[ "$regenerate_temp_config" == "true" ]] ; then
        render_temp_config || exit 1
    fi

    # Ensure health endpoint can report "loading" (not stale "reloading")
    if [ -f /var/tmp/bunkerweb/reloading ] ; then
        rm -f /var/tmp/bunkerweb/reloading
    fi

    # What an earlier run applied without a reload (hotapply.lua): a new master reads the files itself, and a damaged
    # file would leave every worker refusing what ModSecurity inspects.
    rm -f /var/tmp/bunkerweb/hot.applied /var/tmp/bunkerweb/hot.target

    # Clean orphaned NGINX temp files from previous runs
    for dir in client_temp proxy_temp fastcgi_temp uwsgi_temp scgi_temp; do
        target="/var/tmp/bunkerweb/$dir"
        if [ -d "$target" ] && [ ! -L "$target" ]; then
            if [ -n "$(find "$target" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]; then
                log "SYSTEMCTL" "ℹ️" "Cleaning orphaned temp files from $dir"
            fi
            find "$target" -mindepth 1 -delete 2>/dev/null || true
        fi
    done

    # Start nginx
    start_nginx
    started=$?
    if [ "$started" -ne 0 ] && [[ "$regenerate_temp_config" != "true" ]] ; then
        # At most once: the loading configuration that follows is the one every other start runs
        log "SYSTEMCTL" "⚠️" "The preserved configuration failed to start nginx${nginx_rc:+ (exit status $nginx_rc)}, falling back to the loading configuration until the scheduler pushes the latest one ..."
        regenerate_temp_config=true
        render_temp_config || exit 1
        start_nginx
        started=$?
    fi
    if [ "$started" -ne 0 ] ; then
        log "SYSTEMCTL" "❌" "Error while executing temp nginx"
        exit 1
    fi
    count=0
    while [ $count -lt 10 ] ; do
        check="$(curl -s -H "Host: healthcheck.bunkerweb.io" http://127.0.0.1:6000/healthz 2>&1)"
        # shellcheck disable=SC2181
        # The temp config carries IS_LOADING=yes, so the endpoint answers "loading" here :
        # either state means nginx is up and answering.
        if [ $? -eq 0 ] && [[ "$check" =~ ^(ok|loading)$ ]] ; then
            break
        fi
        count=$((count + 1))
        sleep 1
        exit_if_stop_requested
        log "SYSTEMCTL" "ℹ️" "Waiting for nginx to start ..."
    done
    if [ $count -ge 10 ] ; then
        log "SYSTEMCTL" "❌" "nginx is not started"
        exit 1
    fi
    log "SYSTEMCTL" "ℹ️" "nginx started ..."

    # Started: a stop is the default action again, systemd ends the unit with it
    trap - TERM INT
    exit_if_stop_requested

    log "SYSTEMCTL" "ℹ️" "BunkerWeb service started ..."

    while [ -f /var/run/bunkerweb/nginx.pid ] ; do
        # Break if the process is no longer alive (e.g. killed by OOM without cleaning up the PID file)
        nginx_pid=$(cat /var/run/bunkerweb/nginx.pid 2>/dev/null)
        if [ -n "$nginx_pid" ] && ! kill -0 "$nginx_pid" 2>/dev/null ; then
            rm -f /var/run/bunkerweb/nginx.pid
            break
        fi
        sleep 1
    done
}

function stop() {
    log "SYSTEMCTL" "ℹ️" "Stopping BunkerWeb service ..."

    pid_file="/var/run/bunkerweb/nginx.pid"

    if [ -f "$pid_file" ] ; then
        pid="$(cat "$pid_file" 2>/dev/null)"
        if [ -n "$pid" ] && kill -0 "$pid" >/dev/null 2>&1 ; then
            log "SYSTEMCTL" "ℹ️ " "Stopping nginx (PID $pid)..."
            # Try graceful quit first
            kill -QUIT "$pid" >/dev/null 2>&1
            # Fallback to TERM if needed later
        else
            # PID file exists but process not running
            log "SYSTEMCTL" "⚠️ " "PID file exists but nginx not running; cleaning up"
            rm -f "$pid_file"
        fi
    else
        log "SYSTEMCTL" "ℹ️ " "nginx is not running"
    fi

    # Wait for nginx to stop based on our own PID
    count=0
    if [ -n "$pid" ] ; then
        while kill -0 "$pid" >/dev/null 2>&1 ; do
            log "SYSTEMCTL" "ℹ️ " "Waiting for nginx to stop..."
            sleep 1
            count=$((count + 1))
            if [ $count -ge 20 ] ; then
                break
            fi
        done

        if kill -0 "$pid" >/dev/null 2>&1 ; then
            # Graceful stop timed out, try TERM
            log "SYSTEMCTL" "ℹ️ " "Stopping nginx (TERM)..."
            kill -TERM "$pid" >/dev/null 2>&1 || true
            # Wait a bit more
            extra=0
            while kill -0 "$pid" >/dev/null 2>&1 ; do
                sleep 1
                extra=$((extra + 1))
                if [ $extra -ge 5 ] ; then
                    break
                fi
            done
        fi

        if kill -0 "$pid" >/dev/null 2>&1 ; then
            log "SYSTEMCTL" "❌" "Timeout while waiting nginx to stop"
            exit 1
        fi
    fi

    # Ensure PID file is removed
    [ -f "$pid_file" ] && rm -f "$pid_file"

    log "SYSTEMCTL" "ℹ️ " "nginx is stopped"

    log "SYSTEMCTL" "ℹ️" "BunkerWeb service stopped"
}

function reload()
{
    log "SYSTEMCTL" "ℹ️" "Reloading BunkerWeb service ..."

    pid_file="/var/run/bunkerweb/nginx.pid"
    if [ -f "$pid_file" ] ; then
        pid="$(cat "$pid_file" 2>/dev/null)"
        if [ -n "$pid" ] && kill -0 "$pid" >/dev/null 2>&1 ; then
            if ! run_as_nginx env PYTHONPATH="$BW_PYTHONPATH" "$PYTHON_BIN" /usr/share/bunkerweb/utils/modsecurity_audit.py "$NGINX_CONF_DIR/variables.env"; then
                log "SYSTEMCTL" "❌" "Invalid ModSecurity audit storage, keeping running configuration"
                return 1
            fi
            log "SYSTEMCTL" "ℹ️" "Reloading nginx ..."
            "$NGINX_BIN" -s reload
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "SYSTEMCTL" "❌" "Error while sending reload signal to nginx"
                log "SYSTEMCTL" "ℹ️" "Reloading nginx (force) ..."
                kill -HUP "$pid" >/dev/null 2>&1
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "SYSTEMCTL" "❌" "Error while sending hup signal to nginx"
                fi
            fi
        else
            log "SYSTEMCTL" "❌" "nginx is not running"
            exit 1
        fi
    else
        log "SYSTEMCTL" "❌" "nginx is not running"
        exit 1
    fi

    log "SYSTEMCTL" "ℹ️" "BunkerWeb service reloaded ..."
}

function restart() {
    log "SYSTEMCTL" "ℹ️" "Restarting BunkerWeb service ..."
    stop
    sleep 2
    start
}

# List of different args
case $1 in
    "start")
    start
    ;;
    "stop")
    stop
    ;;
    "reload")
    reload
    ;;
    "restart")
    restart
    ;;
    *)
    echo "Invalid option!"
    echo "List of options availables:"
    display_help
esac
