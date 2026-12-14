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
export PYTHONPATH="${BW_PYTHONPATH}:/usr/share/bunkerweb/ui"

# Helper function to extract variables with fallback
function get_env_var() {
    local var_name=$1
    local default_value=$2
    local value

    # First try ui.env
    value=$(grep "^${var_name}=" /etc/bunkerweb/ui.env 2>/dev/null | cut -d '=' -f 2)

    # If not found, try variables.env
    if [ -z "$value" ] && [ -f /etc/bunkerweb/variables.env ]; then
        value=$(grep "^${var_name}=" /etc/bunkerweb/variables.env 2>/dev/null | cut -d '=' -f 2)
    fi

    # Return default if still not found
    if [ -z "$value" ]; then
        echo "$default_value"
    else
        echo "$value"
    fi
}

# Function to start the UI
start() {
    stop

    echo "Starting UI"

    # Create the ui.env file if it doesn't exist
    if [ ! -f /etc/bunkerweb/ui.env ]; then
        {
            echo "# OVERRIDE_ADMIN_CREDS=no"
            echo "ADMIN_USERNAME="
            echo "ADMIN_PASSWORD="
            echo "# FLASK_SECRET=changeme"
            echo "# TOTP_ENCRYPTION_KEYS=changeme"
            echo "LISTEN_ADDR=127.0.0.1"
            echo "# LISTEN_PORT=7000"
            echo "# MAX_CONTENT_LENGTH=50MB"
            echo "FORWARDED_ALLOW_IPS=127.0.0.1,::1"
            echo "PROXY_ALLOW_IPS=127.0.0.1,::1"
            echo "# ENABLE_HEALTHCHECK=no"
            echo "# UI_USE_REDIS=yes"
            echo "# API_URL=http://127.0.0.1:8888"
            echo "LOG_LEVEL=info"
            echo "LOG_TYPES=file"
            echo "# LOG_FILE_PATH=/var/log/bunkerweb/ui.log"
        } | bw_create_file /etc/bunkerweb/ui.env 660 root:nginx
    fi

    # Create the PID, TMP and LOG folders a reboot wipes. Never re-owned through a link nginx may have planted.
    bw_ensure_dir /var/run/bunkerweb || exit 1
    bw_ensure_dir /var/tmp/bunkerweb 2770 || exit 1
    bw_ensure_dir /var/log/bunkerweb || exit 1

    # Extract environment variables with fallback
    LISTEN_ADDR=$(get_env_var "UI_LISTEN_ADDR" "")
    if [ -z "$LISTEN_ADDR" ]; then
        LISTEN_ADDR=$(get_env_var "LISTEN_ADDR" "127.0.0.1")
    fi
    export LISTEN_ADDR

    LISTEN_PORT=$(get_env_var "UI_LISTEN_PORT" "")
    if [ -z "$LISTEN_PORT" ]; then
        LISTEN_PORT=$(get_env_var "LISTEN_PORT" "7000")
    fi
    export LISTEN_PORT

    FORWARDED_ALLOW_IPS=$(get_env_var "UI_FORWARDED_ALLOW_IPS" "")
    if [ -z "$FORWARDED_ALLOW_IPS" ]; then
        FORWARDED_ALLOW_IPS=$(get_env_var "FORWARDED_ALLOW_IPS" "127.0.0.1,::1")
    fi
    export FORWARDED_ALLOW_IPS

    PROXY_ALLOW_IPS=$(get_env_var "UI_PROXY_ALLOW_IPS" "")
    if [ -z "$PROXY_ALLOW_IPS" ]; then
        PROXY_ALLOW_IPS=$(get_env_var "PROXY_ALLOW_IPS" "$FORWARDED_ALLOW_IPS")
    fi
    export PROXY_ALLOW_IPS

    LOG_TYPES=$(get_env_var "UI_LOG_TYPES" "")
    if [ -z "$LOG_TYPES" ]; then
        LOG_TYPES=$(get_env_var "LOG_TYPES" "file")
    fi
    export LOG_TYPES

    LOG_FILE_PATH=$(get_env_var "UI_LOG_FILE_PATH" "")
    if [ -z "$LOG_FILE_PATH" ]; then
        LOG_FILE_PATH=$(get_env_var "LOG_FILE_PATH" "/var/log/bunkerweb/ui.log")
    fi
    export LOG_FILE_PATH

    LOG_SYSLOG_TAG=$(get_env_var "UI_LOG_SYSLOG_TAG" "")
    if [ -z "$LOG_SYSLOG_TAG" ]; then
        LOG_SYSLOG_TAG=$(get_env_var "LOG_SYSLOG_TAG" "bw-ui")
    fi
    export LOG_SYSLOG_TAG

    export CAPTURE_OUTPUT="yes"

    # But we keep the above explicit exports to ensure defaults are properly set
    export_env_file /etc/bunkerweb/variables.env
    export_env_file /etc/bunkerweb/ui.env

    # The env files cannot change the interpreter or its search path: pin them again
    PYTHON_BIN=$(get_python_bin)
    export PYTHON_BIN
    BW_PYTHONPATH=$(get_bunkerweb_pythonpath)
    export PYTHONPATH="${BW_PYTHONPATH}:/usr/share/bunkerweb/ui"

    # The UI reads everything through the API. On Linux the API binds 127.0.0.1:8888
    # (see bunkerweb-api.sh); the bw-api:5000 default baked into the UI is container-only.
    # A value from ui.env or variables.env (exported above) wins. API_TOKEN comes from
    # variables.env, where postinstall.sh provisions it.
    : "${API_URL:=http://127.0.0.1:8888}"
    export API_URL


    if [ -f "/var/run/bunkerweb/tmp-ui.pid" ]; then
        rm -f /var/run/bunkerweb/tmp-ui.pid
    fi
    if [ -f "/var/run/bunkerweb/ui.pid" ]; then
        rm -f /var/run/bunkerweb/ui.pid
    fi
    if [ -f "/var/tmp/bunkerweb/ui.error" ]; then
        rm -f /var/tmp/bunkerweb/ui.error
    fi

    if ! run_as_nginx env PYTHONPATH="$PYTHONPATH" "$PYTHON_BIN" -m gunicorn \
        --chdir /usr/share/bunkerweb/ui \
        --logger-class utils.logger.TmpUiLogger \
        --config /usr/share/bunkerweb/ui/utils/tmp-gunicorn.conf.py -D; then
        echo "Failed to start temporary UI service (nginx user execution error)"
        exit 1
    fi

    if ! run_as_nginx env PYTHONPATH="$PYTHONPATH" "$PYTHON_BIN" -m gunicorn \
        --chdir /usr/share/bunkerweb/ui \
        --logger-class utils.logger.UiLogger \
        --config /usr/share/bunkerweb/ui/utils/gunicorn.conf.py; then
        echo "Failed to start UI service (nginx user execution error)"
        exit 1
    fi
}

# Function to stop the UI
stop() {
    echo "Stopping UI service..."

    if [ -f "/var/run/bunkerweb/tmp-ui.pid" ]; then
        pid="$(cat /var/run/bunkerweb/tmp-ui.pid)"
        if kill -0 "$pid" 2>/dev/null; then
            kill -s TERM "$pid"
        else
            rm -f /var/run/bunkerweb/tmp-ui.pid
        fi
    else
        echo "Temporary UI service is not running or the pid file doesn't exist."
    fi

    if [ -f "/var/run/bunkerweb/ui.pid" ]; then
        pid="$(cat /var/run/bunkerweb/ui.pid)"
        if kill -0 "$pid" 2>/dev/null; then
            kill -s TERM "$pid"
        else
            rm -f /var/run/bunkerweb/ui.pid
        fi
    else
        echo "UI service is not running or the pid file doesn't exist."
    fi
}

# Function to reload the UI
# The master keeps its environment, so a changed env file needs `restart`.
reload() {
    echo "Reloading UI service..."
    if [ ! -f /var/run/bunkerweb/ui.pid ]; then
        echo "UI service is not running or the pid file doesn't exist." >&2
        return 1
    fi
    pid=$(cat /var/run/bunkerweb/ui.pid) || return 1
    if ! [[ "$pid" =~ ^[1-9][0-9]*$ ]] || ! kill -s HUP "$pid"; then
        echo "Failed to signal the UI service for reload." >&2
        return 1
    fi
}

# Function to restart the UI
restart() {
    echo "Restarting UI service..."
    stop
    sleep 2
    start
}

# Check the command line argument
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
        echo "Usage: $0 {start|stop|reload|restart}"
        exit 1
        ;;
esac
