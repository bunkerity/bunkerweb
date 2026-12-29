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
export PYTHONPATH="${BW_PYTHONPATH}:/usr/share/bunkerweb/db"

NGINX_CONF_DIR=$(get_nginx_conf_dir)

# Display usage information
function display_help() {
    echo "Usage: $(basename "$0") [start|stop|reload|restart]"
    echo "Options:"
    echo "  start:   Create configurations and run necessary jobs for the bunkerweb service."
    echo "  stop:    Stop the bunkerweb scheduler service."
    echo "  reload:  Reload the bunkerweb scheduler service."
    echo "  restart: Stop and then start the bunkerweb scheduler service."
}

# Start the bunkerweb service
function start() {
    log "SYSTEMCTL" "ℹ️" "Starting BunkerWeb Scheduler service ..."

    if [ -d "$NGINX_CONF_DIR" ]; then
        bw_chown_tree nginx:nginx "$NGINX_CONF_DIR"
    fi

    # Check if the scheduler is already running
    stop

    # Create the scheduler.env file if it doesn't exist
    if [ ! -f /etc/bunkerweb/scheduler.env ]; then
        {
            echo "LOG_LEVEL=info"
            echo "LOG_TYPES=file"
            echo "# LOG_FILE_PATH=/var/log/bunkerweb/scheduler.log"
            echo "# in seconds"
            echo "HEALTHCHECK_INTERVAL=30"
            echo ""
            echo "# in seconds (how long a reload waits for an instance to answer: the greatest of 30, RELOAD_MIN_TIMEOUT and 3 * the number of services, at most 120)"
            echo "RELOAD_MIN_TIMEOUT=5"
        } | bw_create_file /etc/bunkerweb/scheduler.env 660 root:nginx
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
        } | bw_create_file /etc/bunkerweb/variables.env 660 root:nginx
        log "SYSTEMCTL" "ℹ️" "Created dummy variables.env file"
    fi

    # Create the PID, TMP and LOG folders a reboot wipes. Never re-owned through a link nginx may have planted.
    bw_ensure_dir /var/run/bunkerweb || exit 1
    bw_ensure_dir /var/tmp/bunkerweb 2770 || exit 1
    bw_ensure_dir /var/log/bunkerweb || exit 1

    # Export variables from env files (scheduler overrides variables.env)
    export_env_file /etc/bunkerweb/variables.env
    export_env_file /etc/bunkerweb/scheduler.env

    # The env files cannot change the interpreter or its search path: pin them again for the root calls below
    PYTHON_BIN=$(get_python_bin)
    export PYTHON_BIN
    BW_PYTHONPATH=$(get_bunkerweb_pythonpath)
    export PYTHONPATH="${BW_PYTHONPATH}:/usr/share/bunkerweb/db"

    : "${LOG_LEVEL:=INFO}"
    : "${CUSTOM_LOG_LEVEL:=$LOG_LEVEL}"

    if [ -n "${SCHEDULER_LOG_TYPES:-}" ]; then
        LOG_TYPES="$SCHEDULER_LOG_TYPES"
    else
        : "${LOG_TYPES:=file}"
    fi

    if [ -n "${SCHEDULER_LOG_FILE_PATH:-}" ]; then
        LOG_FILE_PATH="$SCHEDULER_LOG_FILE_PATH"
    else
        : "${LOG_FILE_PATH:=/var/log/bunkerweb/scheduler.log}"
    fi

    if [ -n "${SCHEDULER_LOG_SYSLOG_TAG:-}" ]; then
        LOG_SYSLOG_TAG="$SCHEDULER_LOG_SYSLOG_TAG"
    else
        : "${LOG_SYSLOG_TAG:=bw-scheduler}"
    fi

    : "${LOG_SYSLOG_ADDRESS:=}"
    : "${HEALTHCHECK_INTERVAL:=30}"
    : "${RELOAD_MIN_TIMEOUT:=5}"
    : "${IGNORE_REGEX_CHECK:=no}"
    : "${DATABASE_URI:=sqlite:////var/lib/bunkerweb/db.sqlite3}"
    : "${DATABASE_RETRY_TIMEOUT:=60}"
    : "${DATABASE_LOG_LEVEL:=WARNING}"

    export LOG_LEVEL CUSTOM_LOG_LEVEL LOG_TYPES LOG_FILE_PATH LOG_SYSLOG_TAG LOG_SYSLOG_ADDRESS
    # DISABLE_CONFIGURATION_TESTING and IGNORE_FAIL_SENDING_CONFIG get no default here: the scheduler forwards them to the worker with each
    # dispatch (`job_env`) when they are set, and a forced "no" would override a value the operator set in worker.env.
    export HEALTHCHECK_INTERVAL RELOAD_MIN_TIMEOUT IGNORE_REGEX_CHECK
    export DISABLE_CONFIGURATION_TESTING IGNORE_FAIL_SENDING_CONFIG
    export DATABASE_URI DATABASE_RETRY_TIMEOUT DATABASE_LOG_LEVEL

    # Database migration section
    log "SYSTEMCTL" "ℹ️" "Checking database configuration..."
    cd /usr/share/bunkerweb/db/alembic || {
        log "SYSTEMCTL" "❌" "Failed to access database migration directory"
        exit 1
    }

    # Extract and validate database type
    DATABASE=$(echo "$DATABASE_URI" | awk -F: '{print $1}' | awk -F+ '{print $1}')

    # Check current version and stamp
    log "SYSTEMCTL" "ℹ️" "Checking database version..."
    installed_version=$(cat /usr/share/bunkerweb/VERSION)
    # Stage the helper scripts in a directory only root can write to (nginx reads and runs them)
    bw_tmp_dir=$(create_private_tmpdir) || {
        log "SYSTEMCTL" "❌" "Failed to create a temporary directory"
        exit 1
    }
    trap 'rm -rf -- "$bw_tmp_dir"' EXIT

    # Create temporary Python script
    cat > "$bw_tmp_dir/version_check.py" << EOL
#!/usr/bin/env python3
from os import getenv
import sqlalchemy as sa
from traceback import format_exc

from Database import Database
from logger import getLogger

LOGGER = getLogger("SCHEDULER.SYSTEMD")

db = None
try:
    db = Database(LOGGER)
    with db.sql_engine.connect() as conn:
        row = None
        # Check if the table exists first
        if sa.inspect(conn).has_table("bw_metadata"):
            row = conn.execute(sa.text("SELECT version FROM bw_metadata WHERE id = 1")).first()
        # An empty database, or a first start stopped before it wrote the row: the init below creates or finishes it
        if row is None and not db.unfinished_first_setup(conn):
            raise RuntimeError("bw_metadata has no version and this is not an unfinished first setup: restore a database backup")
        print(row[0] if row else "${installed_version}")
except BaseException as e:
    with open("/var/tmp/bunkerweb/database_error", "w") as file:
        file.write(format_exc())
    print("none")

if db:
    with open("/var/tmp/bunkerweb/database_uri", "w") as file:
        file.write(db.database_uri)
EOL
    # Ensure the temporary script is readable by nginx under UMask=027, but not writable
    chmod 644 "$bw_tmp_dir/version_check.py"

    current_version=$(run_as_nginx env PYTHONPATH="$PYTHONPATH" "$PYTHON_BIN" "$bw_tmp_dir/version_check.py")
    # shellcheck disable=SC2181
    if [ $? -ne 0 ]; then
        log "SYSTEMCTL" "❌" "Failed to retrieve database version (nginx user execution error)"
        exit 1
    fi

    if [ -f /var/tmp/bunkerweb/database_error ]; then
        log "SYSTEMCTL" "❌" "Failed to retrieve database version: $(cat /var/tmp/bunkerweb/database_error)"
        rm -f /var/tmp/bunkerweb/database_error
        exit 1
    elif [ ! -f /var/tmp/bunkerweb/database_uri ]; then
        log "SYSTEMCTL" "❌" "Failed to retrieve database URI"
        exit 1
    fi

    DATABASE_URI=$(cat /var/tmp/bunkerweb/database_uri)
    export DATABASE_URI
    rm -f /var/tmp/bunkerweb/database_uri

    # Update configuration files
    if [ "$current_version" != "$installed_version" ]; then
        if [ "$current_version" != "dev" ] && [ "$current_version" != "testing" ]; then
            # Alembic loads revision locations before env.py: configure a private copy, never the packaged file.
            if sed "s|^version_locations =.*$|version_locations = ${DATABASE}_versions|" alembic.ini > "$bw_tmp_dir/alembic.ini"; then
                # Find the corresponding Alembic revision by scanning migration files
                MIGRATION_DIR="/usr/share/bunkerweb/db/alembic/${DATABASE}_versions"
                NORMALIZED_VERSION=$(echo "$current_version" | tr '.' '_' | tr '-' '_' | tr '~' '_')
                REVISION=$(find "$MIGRATION_DIR" -maxdepth 1 -type f -name "*_upgrade_to_version_${NORMALIZED_VERSION}.py" -exec basename {} \; | awk -F_ '{print $1}')

                if [ -z "$REVISION" ]; then
                    log "SYSTEMCTL" "❌" "Database version $current_version cannot be used by installed BunkerWeb $installed_version; restore a compatible database backup before starting this version"
                    exit 1
                fi

                # Stamp the database with the determined revision
                if ALEMBIC_CONFIG="$bw_tmp_dir/alembic.ini" "$PYTHON_BIN" -s -m alembic stamp --purge "$REVISION"; then
                    # Run database migration
                    log "SYSTEMCTL" "ℹ️" "Running database migration..."
                    if ! ALEMBIC_CONFIG="$bw_tmp_dir/alembic.ini" "$PYTHON_BIN" -s -m alembic upgrade head; then
                        log "SYSTEMCTL" "❌" "Database migration failed"
                        exit 1
                    fi
                    log "SYSTEMCTL" "✅" "Database migration completed successfully"
                else
                    log "SYSTEMCTL" "❌" "Failed to stamp database with revision: $REVISION, migration aborted"
                    exit 1
                fi
            else
                log "SYSTEMCTL" "❌" "Failed to update version locations in configuration, migration aborted"
                exit 1
            fi
        else
            # Create temporary Python script to update version
            # The version reaches Python through the environment and the SQL through a bound parameter, never through the source text.
            cat > "$bw_tmp_dir/version_update.py" << 'EOL'
#!/usr/bin/env python3
import sqlalchemy as sa
from os import environ

from Database import Database
from logger import getLogger

LOGGER = getLogger('SCHEDULER.SYSTEMD')

db = Database(LOGGER)
with db.sql_engine.begin() as conn:
    conn.execute(sa.text("UPDATE bw_metadata SET version = :version WHERE id = 1"), {"version": environ["BW_INSTALLED_VERSION"]})
EOL
            # Ensure the temporary script is readable by nginx under UMask=027, but not writable
            chmod 644 "$bw_tmp_dir/version_update.py"

            if ! run_as_nginx env PYTHONPATH="$PYTHONPATH" BW_INSTALLED_VERSION="$installed_version" "$PYTHON_BIN" "$bw_tmp_dir/version_update.py"; then
                log "SYSTEMCTL" "❌" "Failed to update database version (nginx user execution error)"
                exit 1
            fi
            log "SYSTEMCTL" "⚠️" "WARNING: the database was created by a development or testing build and was marked as version $installed_version without running a migration; this path is not a supported upgrade"
        fi
    fi

    cd - > /dev/null || exit 1

    rm -rf -- "$bw_tmp_dir"
    trap - EXIT

    # API connection settings. On Linux the API binds 127.0.0.1:8888 (see
    # bunkerweb-api.sh: LISTEN_ADDR/LISTEN_PORT defaults) — the bw-api:8888 default
    # baked into main.py is container-only. The scheduler and API share API_TOKEN
    # (sourced from variables.env) so the scheduler's Bearer auth matches the API guard.
    : "${API_URL:=http://127.0.0.1:8888}"
    export API_URL
    export API_TOKEN

    # Pre-initialize the database (create tables + mark metadata.is_initialized=True)
    # BEFORE main.py starts. The API's gunicorn pre-fork hook blocks on is_initialized;
    # without this, the scheduler's API-wait and the API's DB-wait deadlock each other on
    # a fresh DB. Mirrors the container entrypoint (src/scheduler/entrypoint.sh).
    log "SYSTEMCTL" "ℹ️" "Pre-initializing database (breaks API/scheduler deadlock)..."
    if ! run_as_nginx env PYTHONPATH="$PYTHONPATH" DATABASE_URI="$DATABASE_URI" "$PYTHON_BIN" /usr/share/bunkerweb/gen/save_config.py --init --method scheduler; then
        log "SYSTEMCTL" "⚠️" "Pre-init exited non-zero (continuing)"
    fi

    # Execute scheduler
    log "SYSTEMCTL" "ℹ️ " "Executing scheduler ..."
    if ! run_as_nginx env PYTHONPATH="$PYTHONPATH" "$PYTHON_BIN" /usr/share/bunkerweb/scheduler/main.py \
        --variables /etc/bunkerweb/variables.env; then
        log "SYSTEMCTL" "❌" "Scheduler execution failed (nginx user execution error)"
        exit 1
    fi

    log "SYSTEMCTL" "ℹ️ " "Scheduler stopped"
}

function stop() {
    log "SYSTEMCTL" "ℹ️" "Stopping BunkerWeb Scheduler service ..."

    if [ -f "/var/run/bunkerweb/scheduler.pid" ] ; then
        scheduler_pid=$(cat "/var/run/bunkerweb/scheduler.pid")
        if ! kill -0 "$scheduler_pid" >/dev/null 2>&1; then
            log "SYSTEMCTL" "ℹ️ " "Scheduler PID file is stale, cleaning up"
            rm -f /var/run/bunkerweb/scheduler.pid
            return 0
        fi
        log "SYSTEMCTL" "ℹ️ " "Stopping scheduler..."
        kill -SIGINT "$scheduler_pid"
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            if ! kill -0 "$scheduler_pid" >/dev/null 2>&1; then
                rm -f /var/run/bunkerweb/scheduler.pid
                return 0
            fi
            log "SYSTEMCTL" "❌" "Error while sending stop signal to scheduler"
            exit 1
        fi
    else
        log "SYSTEMCTL" "ℹ️ " "Scheduler already stopped"
        return 0
    fi
    count=0
    while [ -f "/var/run/bunkerweb/scheduler.pid" ] ; do
        if ! kill -0 "$scheduler_pid" >/dev/null 2>&1; then
            rm -f /var/run/bunkerweb/scheduler.pid
            break
        fi
        sleep 1
        count=$((count + 1))
        if [ $count -ge 10 ] ; then
            break
        fi
    done
    if [ $count -ge 10 ] ; then
        log "SYSTEMCTL" "❌" "Timeout while waiting scheduler to stop"
        exit 1
    fi

    log "SYSTEMCTL" "ℹ️ " "BunkerWeb Scheduler service is stopped"
}

function reload()
{

    log "SYSTEMCTL" "ℹ️" "Reloading BunkerWeb Scheduler service ..."

    PID_FILE_PATH="/var/run/bunkerweb/scheduler.pid"
    if [ -f "$PID_FILE_PATH" ];
    then
        result=$(cat "$PID_FILE_PATH")
        # Send signal to scheduler to reload
        log "SYSTEMCTL" "ℹ️" "Sending reload signal to scheduler ..."
        kill -SIGHUP "$result"
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "SYSTEMCTL" "❌" "Your command exited with non-zero status $result"
            exit 1
        fi
    else
        log "SYSTEMCTL" "❌" "Scheduler is not running"
        exit 1
    fi

    log "SYSTEMCTL" "ℹ️" "BunkerWeb Scheduler service reloaded ..."
}

function restart() {
    log "SYSTEMCTL" "ℹ️" "Restarting BunkerWeb Scheduler service ..."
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
