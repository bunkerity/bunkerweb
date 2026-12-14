#!/bin/bash

# shellcheck disable=SC1091
. /usr/share/bunkerweb/helpers/utils.sh

# setup and check /data folder
/usr/share/bunkerweb/helpers/data.sh "ENTRYPOINT"

# Ensure Redis data directory exists when running the AIO image
if [ "${USE_REDIS}" = "yes" ]; then
	redis_dir="/var/lib/redis"
	if [ -L "$redis_dir" ]; then
		redis_dir="$(readlink "$redis_dir")"
	fi
	if [ ! -d "$redis_dir" ]; then
		if mkdir -p "$redis_dir"; then
			# Align permissions with build-time defaults
			chmod 770 "$redis_dir"
			chown nginx:nginx "$redis_dir"
			log "ENTRYPOINT" "✅" "Created Redis data directory at $redis_dir"
		else
			log "ENTRYPOINT" "❌" "Failed to create Redis data directory at $redis_dir (check /data permissions)"
			exit 1
		fi
	fi
fi

# Ensure CrowdSec data directory exists when running the AIO image
if [ "${USE_CROWDSEC}" = "yes" ]; then
	crowdsec_dir="/var/lib/crowdsec"
	if [ -L "$crowdsec_dir" ]; then
		crowdsec_dir="$(readlink "$crowdsec_dir")"
	fi
	if [ ! -d "$crowdsec_dir" ]; then
		if mkdir -p "$crowdsec_dir"; then
			# Align permissions with build-time defaults
			chmod 770 "$crowdsec_dir"
			chown root:nginx "$crowdsec_dir"
			log "ENTRYPOINT" "✅" "Created CrowdSec data directory at $crowdsec_dir"
		else
			log "ENTRYPOINT" "❌" "Failed to create CrowdSec data directory at $crowdsec_dir (check /data permissions)"
			exit 1
		fi
	fi
fi

handle_docker_secrets

if [[ $(echo "$SWARM_MODE" | awk '{print tolower($0)}') == "yes" ]] ; then
	echo "Swarm" > /usr/share/bunkerweb/INTEGRATION
elif [[ $(echo "$KUBERNETES_MODE" | awk '{print tolower($0)}') == "yes" ]] ; then
	echo "Kubernetes" > /usr/share/bunkerweb/INTEGRATION
elif [[ $(echo "$AUTOCONF_MODE" | awk '{print tolower($0)}') == "yes" ]] ; then
	echo "Autoconf" > /usr/share/bunkerweb/INTEGRATION
fi

# A stop requested while a reload waits ends that reload, see trap_reload
stop_requested="no"

# trap SIGTERM and SIGINT
# shellcheck disable=SC2329
function trap_exit() {
	# shellcheck disable=SC2317
	stop_requested="yes"
	# shellcheck disable=SC2317
	log "ENTRYPOINT" "ℹ️" "Caught stop operation, stopping services..."
	# Use -s to send signal to all processes in supervisord
	# shellcheck disable=SC2317
	supervisorctl shutdown

	# Wait for services to stop gracefully
	# shellcheck disable=SC2317
	log "ENTRYPOINT" "ℹ️" "Waiting for services to stop..."

	# Wait for supervisord to exit (up to 30 seconds)
	# shellcheck disable=SC2317
	local timeout=30
	# shellcheck disable=SC2317
	local counter=0
	# shellcheck disable=SC2317
	while pgrep -f "supervisord" > /dev/null && [ "$counter" -lt "$timeout" ]; do
		# shellcheck disable=SC2317
		sleep 1
		# shellcheck disable=SC2317
		counter=$((counter+1))
	done

	# Check if we had to timeout
	# shellcheck disable=SC2317
	if pgrep -f "supervisord" > /dev/null; then
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "⚠️" "Services didn't stop within $timeout seconds, forcing shutdown..."
		# shellcheck disable=SC2317
		pkill -15 -f "supervisord"
	else
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "✅" "All services stopped successfully"
	fi
}
trap trap_exit TERM INT QUIT

# Marks a configuration install in progress: created before the first file is replaced and removed once
# the install is complete, so an interrupted one leaves it behind. Keep this name in step with
# pushswap.lua and gen/sync_tree.py.
install_sentinel="/etc/nginx/.bw-install-incomplete"

# Longest a reload waits for a configuration install to end, in seconds
reload_install_timeout=300

# Waits, within reload_install_timeout, while a configuration install is in progress.
# This is not a lock: an install can still begin right after the check and the services be restarted in
# the middle of it. That is safe because the install marks itself first: the restarted bunkerweb service
# finds the marker, never keeps the half-installed tree and renders the loading configuration, which the
# scheduler replaces with its next push.
# Returns 0 when no install is in progress, 1 on timeout, 2 when a stop was requested meanwhile.
# shellcheck disable=SC2329
function wait_for_install() {
	local waited=0
	# shellcheck disable=SC2317
	while [ -e "$install_sentinel" ]; do
		# shellcheck disable=SC2317
		[ "$stop_requested" == "yes" ] && return 2
		# shellcheck disable=SC2317
		[ "$waited" -ge "$reload_install_timeout" ] && return 1
		# shellcheck disable=SC2317
		[ "$waited" -eq 0 ] && log "ENTRYPOINT" "ℹ️" "A configuration install is in progress, waiting for it before reloading ..."
		# shellcheck disable=SC2317
		sleep 1
		# shellcheck disable=SC2317
		waited=$((waited+1))
	done
	return 0
}

# Longest the reload waits, in seconds, for the enabled services to settle after the restart, and the
# interval between two checks. The longest startsecs of the ini files is 10 (bunkerweb): a service still
# STARTING well past it is stuck.
reload_services_timeout=30
reload_services_poll=1

# Where supervisord listens (the serverurl of supervisord.conf) and the interpreter that runs supervisorctl:
# the Debian supervisor package ships its Python modules for /usr/bin/python3.
supervisor_socket="/var/run/bunkerweb/supervisor.sock"
supervisor_python="/usr/bin/python3"

# Prints "<name> <state> <exitstatus>" for every program, read from supervisord over XML-RPC on its unix
# socket. `supervisorctl status` prints no exit status. Fails when supervisord cannot be reached.
# shellcheck disable=SC2329
function supervisor_process_info() {
	# shellcheck disable=SC2317
	"$supervisor_python" -c '
import sys
import xmlrpc.client
from supervisor.xmlrpc import SupervisorTransport

proxy = xmlrpc.client.ServerProxy("http://127.0.0.1", transport=SupervisorTransport(None, None, "unix://" + sys.argv[1]))
for info in proxy.supervisor.getAllProcessInfo():
    print(info["name"], info["statename"], info["exitstatus"])
' "$supervisor_socket" 2>/dev/null
}

# Prints "<name> pending" or "<name> failed" for each enabled service (autostart=true in the ini files
# configured above) that is not RUNNING after the restart. Pending: STARTING, STOPPING or BACKOFF, supervisord
# is still at it. Failed: anything else (FATAL, STOPPED, EXITED, absent from the process info). A disabled
# service is never listed, whatever its state. When supervisord cannot be read, "supervisord failed" is listed.
# EXITED is accepted for a program whose own ini declares its exit intentional (autorestart=unexpected and
# exitcodes=) and only when its real exit status is one of those codes. Supervisord records every other exit
# of such a program as EXITED too, just before it restarts it: that one is pending. The exit status comes from
# supervisord, the declaration from the ini.
# shellcheck disable=SC2329
function enabled_service_problems() {
	local process_info name kind codes state exitstatus
	if ! process_info="$(supervisor_process_info)"; then
		echo "supervisord failed"
		return 0
	fi
	# shellcheck disable=SC2317
	awk '
		function flush() { if (name != "" && enabled == "true") print name, (restart == "unexpected" && codes != "" ? "intentional " codes : "required") }
		FNR == 1 { flush(); name = "" }
		/^\[program:/ { flush(); name = $0; sub(/^\[program:/, "", name); sub(/\]$/, "", name); enabled = restart = codes = "" }
		/^autostart=/ { enabled = substr($0, 11) }
		/^autorestart=/ { restart = substr($0, 13) }
		/^exitcodes=/ { codes = substr($0, 11); gsub(/ /, "", codes) }
		END { flush() }
	' /etc/supervisor.d/*.ini | while read -r name kind codes; do
		# shellcheck disable=SC2317
		read -r state exitstatus < <(awk -v n="$name" '$1 == n { print $2, $3 }' <<< "$process_info")
		# shellcheck disable=SC2317
		case "$state" in
			RUNNING) ;;
			STARTING|STOPPING|BACKOFF) echo "$name pending" ;;
			EXITED)
				# shellcheck disable=SC2317
				if [ "$kind" != "intentional" ]; then
					echo "$name failed"
				elif [[ ",$codes," != *",$exitstatus,"* ]]; then
					echo "$name pending"
				fi
				;;
			*) echo "$name failed" ;;
		esac
	done
}

# Prints the enabled services that are not RUNNING once they settled: it checks again every
# reload_services_poll seconds while one is pending, up to reload_services_timeout, and a service still
# pending then counts as failed.
# shellcheck disable=SC2329
function failed_enabled_services() {
	local deadline=$((SECONDS + reload_services_timeout)) problems
	while true; do
		problems="$(enabled_service_problems)"
		# shellcheck disable=SC2317
		case "$problems" in
			*" pending"*) ;;
			*) break ;;
		esac
		# shellcheck disable=SC2317
		[ "$SECONDS" -ge "$deadline" ] && break
		# shellcheck disable=SC2317
		sleep "$reload_services_poll"
	done
	awk 'NF { print $1 }' <<< "$problems"
}

# trap SIGHUP
# shellcheck disable=SC2329
function trap_reload() {
	# shellcheck disable=SC2317
	log "ENTRYPOINT" "ℹ️" "Caught reload operation"

	# Check if supervisord is running before attempting reload
	# shellcheck disable=SC2317
	if pgrep -f "supervisord" > /dev/null; then
		# Never restart the services in the middle of a configuration install
		# shellcheck disable=SC2317
		wait_for_install
		# shellcheck disable=SC2317
		case $? in
			1)
				# shellcheck disable=SC2317
				log "ENTRYPOINT" "❌" "A configuration install is still in progress after ${reload_install_timeout} seconds (or was interrupted and left $install_sentinel behind), keeping the running services"
				# shellcheck disable=SC2317
				return 1
				;;
			2)
				# shellcheck disable=SC2317
				log "ENTRYPOINT" "ℹ️" "Reload cancelled by a stop request"
				# shellcheck disable=SC2317
				return 0
				;;
		esac
		# Reload supervisord configuration
		# shellcheck disable=SC2317
		if ! supervisorctl update all; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "Failed to update supervisord configuration, keeping the running services"
			# shellcheck disable=SC2317
			return 1
		fi
		# Restart all services to apply changes. Its status is not a verdict: supervisorctl exits nonzero as soon
		# as one listed program is not running, and every disabled service (autostart=false) is one.
		# The verdict is the state of each enabled service (autostart=true) once they settled: all RUNNING.
		# shellcheck disable=SC2317
		supervisorctl restart all
		# shellcheck disable=SC2317
		failed_services="$(failed_enabled_services | tr '\n' ' ')"
		# shellcheck disable=SC2317
		if [ -n "$failed_services" ]; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "Reload failed, the enabled service(s) did not come back after the restart: ${failed_services% }"
			# shellcheck disable=SC2317
			return 1
		fi
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "✅" "Reload successful"
	else
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "❌" "Supervisord is not running"
	fi
}
trap trap_reload HUP

# Function to install or upgrade a CrowdSec collection
function install_or_upgrade_collection() {
	local collection_name="$1"
	# shellcheck disable=SC2317
	if cscli collections list -o raw | grep -qw "$collection_name"; then
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Upgrading collection: $collection_name"
		# shellcheck disable=SC2317
		if cscli collections upgrade "$collection_name"; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "✅" "[CROWDSEC] Upgraded collection: $collection_name"
		else
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to upgrade collection: $collection_name"
		fi
	else
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Installing collection: $collection_name"
		# shellcheck disable=SC2317
		if cscli collections install "$collection_name"; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "✅" "[CROWDSEC] Installed collection: $collection_name"
		else
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to install collection: $collection_name"
		fi
	fi
}

# Function to uninstall a CrowdSec collection
function uninstall_collection() {
	local collection_name="$1"
	# shellcheck disable=SC2317
	if cscli collections list -o raw | grep -qw "$collection_name"; then
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Uninstalling collection: $collection_name"
		# shellcheck disable=SC2317
		if cscli collections remove "$collection_name"; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "✅" "[CROWDSEC] Uninstalled collection: $collection_name"
		else
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to uninstall collection: $collection_name"
		fi
	else
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Collection $collection_name is not installed, skipping uninstall."
	fi
}

# True for the endpoint the packaged AppSec acquisition serves: plain http, host 127.0.0.1 or
# localhost (exact, not a prefix), an optional port and an optional path. Not [::1] (the listener
# binds 127.0.0.1 only) and not https (the listener speaks plain http). One definition for the
# acquisition and the collections below, so the two cannot disagree.
function is_local_appsec_url() {
	[[ "$1" =~ ^http://(127\.0\.0\.1|localhost)(:[0-9]+)?(/.*)?$ ]]
}

# The packaged AppSec acquisition only loads while the AppSec collections are installed, which is
# the case for a local endpoint only. For any other CROWDSEC_APPSEC_URL the file is parked next to
# itself (CrowdSec exits with "no appsec-config found" otherwise) and moved back for a local one, so
# an acquisition the operator customised is kept. CrowdSec only reads *.yaml and *.yml from
# acquis.d, so the parked name must end in neither. Keep the default content in step with
# conf/appsec.yaml. Returns non-zero, with a failure logged, when the filesystem refuses.
function set_appsec_acquisition() {
	local appsec_url="$1"
	local appsec_file="${2:-/etc/crowdsec/acquis.d/appsec.yaml}"
	local parked_file="${appsec_file}.bw-disabled"
	if is_local_appsec_url "$appsec_url"; then
		[ -f "$appsec_file" ] && return 0
		if [ -f "$parked_file" ]; then
			if ! mv -- "$parked_file" "$appsec_file"; then
				log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to restore the AppSec acquisition from $parked_file."
				return 1
			fi
			log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Restored the AppSec acquisition."
		else
			if ! { printf '%s\n' "appsec_configs:" "  - crowdsecurity/appsec-default" "labels:" "  type: appsec" "listen_addr: 127.0.0.1:7422" "source: appsec" > "$appsec_file" && chmod 660 "$appsec_file"; }; then
				rm -f -- "$appsec_file" 2> /dev/null
				log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to write the AppSec acquisition $appsec_file."
				return 1
			fi
			log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Wrote the packaged AppSec acquisition."
		fi
	elif [ -e "$appsec_file" ]; then
		if [ -e "$parked_file" ]; then
			# A parked copy is older than a live one only when the container was recreated, then the live one is the packaged file.
			if cmp -s -- "$appsec_file" "$parked_file" && rm -f -- "$appsec_file"; then
				log "ENTRYPOINT" "ℹ️" "[CROWDSEC] AppSec is not local, the AppSec acquisition stays parked."
				return 0
			fi
			log "ENTRYPOINT" "❌" "[CROWDSEC] $appsec_file and $parked_file differ, cannot park the AppSec acquisition: remove one of them."
			return 1
		fi
		if ! mv -- "$appsec_file" "$parked_file"; then
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to park the AppSec acquisition $appsec_file (bind mount or read-only?)."
			return 1
		fi
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] AppSec is not local, parked the AppSec acquisition as $parked_file."
	fi
}

# Function to install or upgrade a CrowdSec parser
function install_or_upgrade_parser() {
	local parser_name="$1"
	# shellcheck disable=SC2317
	if cscli parsers list -o raw | grep -qw "$parser_name"; then
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Upgrading parser: $parser_name"
		# shellcheck disable=SC2317
		if cscli parsers upgrade "$parser_name"; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "✅" "[CROWDSEC] Upgraded parser: $parser_name"
		else
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to upgrade parser: $parser_name"
		fi
	else
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Installing parser: $parser_name"
		# shellcheck disable=SC2317
		if cscli parsers install "$parser_name"; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "✅" "[CROWDSEC] Installed parser: $parser_name"
		else
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to install parser: $parser_name"
		fi
	fi
}

export MULTISITE="${MULTISITE:-yes}"

# Configure autorestart for enabled services
log "ENTRYPOINT" "ℹ️" "Configuring autostart/autorestart for enabled services..."

# Enable autorestart for UI service if enabled
if [ "${SERVICE_UI}" = "yes" ]; then
	export SERVER_NAME="${SERVER_NAME:-}"
	export UI_HOST="${UI_HOST:-http://127.0.0.1:7000}"
	sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/ui.ini
	log "ENTRYPOINT" "✅" "Enabled autorestart for UI service"
else
	sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/ui.ini
	log "ENTRYPOINT" "ℹ️" "UI service is disabled, autostart not enabled"
fi

# Enable autorestart for API service if enabled
if [ "${SERVICE_API}" = "yes" ]; then
    export API_LISTEN_ADDR="${API_LISTEN_ADDR:-${LISTEN_ADDR:-0.0.0.0}}"
    export API_LISTEN_PORT="${API_LISTEN_PORT:-${LISTEN_PORT:-8888}}"
    sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/api.ini
    log "ENTRYPOINT" "✅" "Enabled autorestart for API service"
else
    sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/api.ini
    log "ENTRYPOINT" "ℹ️" "API service is disabled, autostart not enabled"
fi

# Enable autorestart for scheduler service if enabled
if [ "${SERVICE_SCHEDULER}" = "yes" ]; then
	sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/scheduler.ini
	log "ENTRYPOINT" "✅" "Enabled autorestart for scheduler service"
else
	sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/scheduler.ini
	log "ENTRYPOINT" "ℹ️" "Scheduler service is disabled, autostart not enabled"
fi

# Worker service defaults to "yes" whenever the scheduler is enabled.
# Its dedicated broker is independent of the WAF's USE_REDIS and REDIS_* settings.
if [ "${SERVICE_SCHEDULER}" = "yes" ] && [ -z "${SERVICE_WORKER+x}" ]; then
	export SERVICE_WORKER="yes"
fi

if [ "${SERVICE_WORKER}" = "yes" ]; then
	# The image ENV also supplies this URL to fresh healthcheck and bwcli processes.
	if [ -z "${CELERY_BROKER_URL:-}" ]; then
		log "ENTRYPOINT" "❌" "CELERY_BROKER_URL must not be empty when SERVICE_WORKER=yes"
		exit 1
	fi
	if [ "${CELERY_BROKER_URL}" = "redis://127.0.0.1:6380/0" ]; then
		# Mounted /data volumes from older images do not contain this directory.
		# The entrypoint runs as nginx, so newly created data is owned by nginx too.
		broker_dir="/data/broker"
		# /data already exists; only the new broker directory needs this mode.
		# shellcheck disable=SC2174
		if ! mkdir -p -m 770 "$broker_dir" || [ ! -w "$broker_dir" ] || [ ! -x "$broker_dir" ]; then
			log "ENTRYPOINT" "❌" "Failed to prepare writable broker data directory at $broker_dir (check /data permissions)"
			exit 1
		fi
		sed -i 's/autostart=false/autostart=true/;s/autorestart=false/autorestart=true/' /etc/supervisor.d/broker.ini
		log "ENTRYPOINT" "✅" "Enabled dedicated job broker on 127.0.0.1:6380"
	else
		sed -i 's/autostart=true/autostart=false/;s/autorestart=true/autorestart=false/' /etc/supervisor.d/broker.ini
		log "ENTRYPOINT" "ℹ️" "Dedicated job broker is disabled (external CELERY_BROKER_URL)"
	fi
	sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/worker.ini
	# Operator-supplied URLs may contain credentials.
	_broker_display="$(printf '%s' "${CELERY_BROKER_URL}" | sed -E 's#://[^@/]*@#://***@#')"
	log "ENTRYPOINT" "✅" "Enabled autorestart for worker service (CELERY_BROKER_URL=${_broker_display})"
	unset _broker_display
else
	sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/worker.ini
	sed -i 's/autostart=true/autostart=false/;s/autorestart=true/autorestart=false/' /etc/supervisor.d/broker.ini
	log "ENTRYPOINT" "ℹ️" "Worker and dedicated job broker are disabled, autostart not enabled"
fi

# The scheduler and autoconf both hard-require the bundled API. Whenever either runs
# in the AIO, enable the API service (if not already) and point API_URL/API_TOKEN at
# the local instance so the scheduler does not fall back to the multi-container
# default (http://bw-api:5000) and loop forever on "API not ready".
if [ "${SERVICE_SCHEDULER}" = "yes" ] || [ "${AUTOCONF_MODE}" = "yes" ]; then
	# Enable the API service if not already enabled
	if [ "${SERVICE_API}" != "yes" ]; then
		export SERVICE_API="yes"
		export API_LISTEN_ADDR="${API_LISTEN_ADDR:-${LISTEN_ADDR:-0.0.0.0}}"
		export API_LISTEN_PORT="${API_LISTEN_PORT:-${LISTEN_PORT:-8888}}"
		sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/api.ini
		sed -i 's/autostart=false/autostart=true/' /etc/supervisor.d/api.ini
		log "ENTRYPOINT" "ℹ️" "Auto-enabled API service (required by scheduler/autoconf)"
	fi
	# Set API connection defaults for the local components. Generate a shared API_TOKEN when the
	# operator did not provide one: the scheduler/UI authenticate to the bundled API with
	# `Authorization: Bearer $API_TOKEN`, and an empty token is rejected (401) — so the scheduler
	# would loop forever on "Database is not initialized". All supervisord-managed components
	# inherit this exported value, so a single generated token is shared in-container.
	export API_URL="${API_URL:-http://127.0.0.1:${API_LISTEN_PORT:-8888}}"
	if [ -z "${API_TOKEN:-}" ]; then
		API_TOKEN="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
		log "ENTRYPOINT" "ℹ️" "Generated a shared API_TOKEN for the local components"
	fi
	export API_TOKEN
fi

# Enable autorestart for autoconf service if enabled
if [ "${AUTOCONF_MODE}" = "yes" ]; then
	sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/autoconf.ini
	log "ENTRYPOINT" "✅" "Enabled autorestart for autoconf service"
else
	sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/autoconf.ini
	log "ENTRYPOINT" "ℹ️" "Autoconf service is disabled, autostart not enabled"
fi

if [ "${USE_CROWDSEC}" = "yes" ] && [[ "${CROWDSEC_API:-http://127.0.0.1:8000}" == http://127.0.0.1* || "${CROWDSEC_API:-http://127.0.0.1:8000}" == http://localhost* ]]; then
	if [ -z "${CROWDSEC_APPSEC_URL+x}" ]; then
		export CROWDSEC_APPSEC_URL="http://127.0.0.1:7422"
	fi
	log "ENTRYPOINT" "ℹ️" "[CROWDSEC] The CrowdSec service is enabled. Starting configuration..."

	# Ensure the symlink is properly set up
	if [ ! -L "/var/lib/crowdsec" ]; then
		if [ -d "/var/lib/crowdsec" ]; then
			# It's a directory, not a symlink - remove it if it's empty or convert via /data/crowdsec
			if [ -d "/data/crowdsec" ]; then
				rm -rf /var/lib/crowdsec
				ln -s /data/crowdsec /var/lib/crowdsec
				log "ENTRYPOINT" "✅" "Fixed CrowdSec symlink"
			fi
		elif [ ! -e "/var/lib/crowdsec" ]; then
			# Doesn't exist at all - create the symlink
			ln -s /data/crowdsec /var/lib/crowdsec
			log "ENTRYPOINT" "✅" "Created CrowdSec symlink"
		fi
	fi

	# Enable autorestart for CrowdSec service
	sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/crowdsec.ini
	log "ENTRYPOINT" "✅" "Enabled autorestart for CrowdSec service"

	cscli hub update
	log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Updated CrowdSec hub."

	# Same name as the official CrowdSec images, which drop the online_client block rather
	# than emptying the credentials file.
	if [[ "${DISABLE_ONLINE_API,,}" == "true" || "${DISABLE_ONLINE_API,,}" == "yes" ]]; then
		if [ ! -f /etc/crowdsec/config.yaml.capi ]; then
			cp /etc/crowdsec/config.yaml /etc/crowdsec/config.yaml.capi
			sed -i '/^    online_client:$/,+1d' /etc/crowdsec/config.yaml
		fi
		rm -f /var/lib/crowdsec/online_api_credentials.yaml
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Central API disabled, skipping registration. No signal will be sent to CrowdSec and no community blocklist will be pulled."
	else
		# /etc/crowdsec survives a restart, so put the block back if a previous run removed it.
		if [ -f /etc/crowdsec/config.yaml.capi ]; then
			mv /etc/crowdsec/config.yaml.capi /etc/crowdsec/config.yaml
			log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Central API re-enabled, restored the previous configuration."
		fi
		if [ ! -s /var/lib/crowdsec/online_api_credentials.yaml ]; then
			log "ENTRYPOINT" "ℹ️" "[CROWDSEC] No Central API credentials found. Registering machine..."
			cscli capi register
			log "ENTRYPOINT" "✅" "[CROWDSEC] Machine registered successfully."
		fi
	fi

	if [ ! -f /var/lib/crowdsec/local_api_credentials.yaml ] || ! grep -q "login" /var/lib/crowdsec/local_api_credentials.yaml; then
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] No local API credentials found. Generating new ones..."
		cscli machines add -a --force
		log "ENTRYPOINT" "✅" "[CROWDSEC] Local API credentials generated."
	fi

	log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Processing required collections and parsers..."
	install_or_upgrade_collection "bunkerity/bunkerweb"
	install_or_upgrade_collection "crowdsecurity/linux"

	# A failed acquisition change stops the startup: going on would leave the AppSec acquisition and
	# the collections out of step with CROWDSEC_APPSEC_URL, and a requested local AppSec may be off.
	# Both collections stay untouched, so a fixed configuration starts cleanly on the next run.
	if ! set_appsec_acquisition "${CROWDSEC_APPSEC_URL}"; then
		log "ENTRYPOINT" "❌" "[CROWDSEC] The AppSec acquisition could not be changed, stopping the startup (AppSec collections left as they are)."
		exit 1
	elif is_local_appsec_url "${CROWDSEC_APPSEC_URL}"; then
		install_or_upgrade_collection "crowdsecurity/appsec-virtual-patching"
		install_or_upgrade_collection "crowdsecurity/appsec-generic-rules"
	else
		uninstall_collection "crowdsecurity/appsec-virtual-patching"
		uninstall_collection "crowdsecurity/appsec-generic-rules"
	fi

	install_or_upgrade_parser "crowdsecurity/geoip-enrich"
	install_or_upgrade_parser "crowdsecurity/docker-logs"
	install_or_upgrade_parser "crowdsecurity/cri-logs"
	log "ENTRYPOINT" "✅" "[CROWDSEC] Required parsers and collections processed."

	# Optionally disable specific parsers provided by user
	if [ -n "${CROWDSEC_DISABLE_PARSERS}" ]; then
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Disabling parsers: ${CROWDSEC_DISABLE_PARSERS}"
		IFS=' ' read -ra PARSERS <<< "${CROWDSEC_DISABLE_PARSERS}"
		for parser in "${PARSERS[@]}"; do
			if cscli parsers remove "$parser" --force; then
				log "ENTRYPOINT" "✅" "[CROWDSEC] Disabled parser: $parser"
			else
				log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to disable parser: $parser"
			fi
		done
	fi

	if [ -n "${CROWDSEC_EXTRA_COLLECTIONS}" ]; then
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Processing extra collections: ${CROWDSEC_EXTRA_COLLECTIONS}"
		IFS=' ' read -ra COLLECTIONS <<< "${CROWDSEC_EXTRA_COLLECTIONS}"
		for collection in "${COLLECTIONS[@]}"; do
			install_or_upgrade_collection "$collection"
		done
		log "ENTRYPOINT" "✅" "[CROWDSEC] Extra collections processed."

		# CrowdSec 1.8 bot detection: installing crowdsecurity/appsec-bot-challenge is not enough,
		# the appsec-configs it ships (scoring engine, threshold, good-bot and path exclusions) also
		# have to be listed in appsec_configs. The image cannot ship that entry unconditionally:
		# crowdsec refuses to start the AppSec datasource when an appsec_configs entry -- glob or
		# literal -- resolves to no installed config, which would break AppSec for everyone who did
		# not opt in. So the entry is added here, only once an opted-in collection actually provided
		# one. The glob is the form CrowdSec's own documentation uses and picks up every
		# appsec-bot-* config the chosen bundle installed.
		APPSEC_ACQUIS="/etc/crowdsec/acquis.d/appsec.yaml"
		if [ -f "${APPSEC_ACQUIS}" ] && ! grep -qF "crowdsecurity/appsec-bot-*" "${APPSEC_ACQUIS}" &&
			cscli appsec-configs list -o raw 2>/dev/null | grep -q "^crowdsecurity/appsec-bot-"; then
			sed -i '/^  - crowdsecurity\/appsec-default$/a\  - crowdsecurity/appsec-bot-*' "${APPSEC_ACQUIS}"
			# `sed -i` exits 0 whether or not the address matched, and /etc/crowdsec survives a
			# restart, so an operator who hand-edited or bind-mounted this file would otherwise get
			# a green "enabled" line with no bot detection and nothing to grep for.
			if grep -qF "crowdsecurity/appsec-bot-*" "${APPSEC_ACQUIS}"; then
				log "ENTRYPOINT" "✅" "[CROWDSEC] Bot detection enabled: added crowdsecurity/appsec-bot-* to appsec_configs."

				# Without a configured master_secret, the challenge runtime generates an
				# ephemeral one on every start and invalidates every outstanding challenge
				# cookie on a restart (CrowdSec's own startup warning: "no master secret
				# configured for the WAF challenge runtime"). Derive a stable one, the same
				# idea as the bouncer key above, but persisted under /var/lib/bunkerweb (this
				# secret belongs to a locally-authored appsec-config, not to CrowdSec's own
				# state under /var/lib/crowdsec) so it survives a container recreation, not
				# just a restart. /etc/crowdsec does not: it resets to the image's baked-in
				# copy on a fresh container, which is why the config file below is rewritten
				# unconditionally here instead of being guarded like the acquisition line.
				MASTER_SECRET_FILE="/var/lib/bunkerweb/crowdsec-appsec-master-secret"
				if [ ! -s "${MASTER_SECRET_FILE}" ]; then
					openssl rand -hex 32 >"${MASTER_SECRET_FILE}"
					chmod 600 "${MASTER_SECRET_FILE}"
				fi

				# A local (non-hub) appsec-config carrying only the challenge secret.
				# appsec_configs entries merge -- non-null fields of the last one win -- so
				# this never touches crowdsecurity/appsec-default or any hub-managed file
				# that `cscli hub update` would overwrite.
				cat >/etc/crowdsec/appsec-configs/appsec-challenge-secret.yaml <<EOF
name: bunkerweb/appsec-challenge-secret
challenge:
  master_secret: "$(cat "${MASTER_SECRET_FILE}")"
EOF

				if ! grep -qF "bunkerweb/appsec-challenge-secret" "${APPSEC_ACQUIS}"; then
					sed -i '/^  - crowdsecurity\/appsec-bot-\*$/a\  - bunkerweb/appsec-challenge-secret' "${APPSEC_ACQUIS}"
				fi
				log "ENTRYPOINT" "✅" "[CROWDSEC] Configured a stable master_secret for the challenge runtime."
			else
				log "ENTRYPOINT" "⚠️" "[CROWDSEC] Bot detection collection installed but ${APPSEC_ACQUIS} has no '  - crowdsecurity/appsec-default' line to anchor to; add '  - crowdsecurity/appsec-bot-*' to its appsec_configs list yourself or bot detection stays off."
			fi
		fi
	fi

	log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Configuring bouncer..."

	BOUNCER_KEY=""
	[ -f /var/lib/crowdsec/bunkerweb.key ] && BOUNCER_KEY=$(cat /var/lib/crowdsec/bunkerweb.key)

	if cscli bouncers inspect crowdsec-bunkerweb-bouncer/v1.6 >/dev/null 2>&1; then
		BOUNCER_EXISTS=true
	else
		BOUNCER_EXISTS=false
	fi

	if [ -n "${CROWDSEC_API_KEY}" ]; then
		if $BOUNCER_EXISTS && [ "$BOUNCER_KEY" != "${CROWDSEC_API_KEY}" ]; then
			log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Provided Bouncer key differs from registered one. Registering new key..."
			cscli bouncers delete crowdsec-bunkerweb-bouncer/v1.6
			BOUNCER_EXISTS=false
		fi
		if ! $BOUNCER_EXISTS; then
			cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6 --key "${CROWDSEC_API_KEY}"
			log "ENTRYPOINT" "✅" "[CROWDSEC] Bouncer registered with provided API key."
		fi
		BOUNCER_KEY="${CROWDSEC_API_KEY}"
	elif ! $BOUNCER_EXISTS; then
		BOUNCER_KEY=$(cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6 --output raw)
		log "ENTRYPOINT" "✅" "[CROWDSEC] Bouncer registered with generated API key."
	else
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Bouncer already registered. No changes made."
	fi

	echo "$BOUNCER_KEY" > /var/lib/crowdsec/bunkerweb.key
	chmod 600 /var/lib/crowdsec/bunkerweb.key

	export CROWDSEC_API="http://127.0.0.1:8000"
	export CROWDSEC_API_KEY="${BOUNCER_KEY}"
	log "ENTRYPOINT" "✅" "[CROWDSEC] Configuration completed successfully."
else
	sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/crowdsec.ini
	log "ENTRYPOINT" "ℹ️" "CrowdSec service is disabled, autostart not enabled"
fi

if [ "${USE_REDIS}" = "yes" ] && { [ "${REDIS_HOST:-127.0.0.1}" = "127.0.0.1" ] || [ "${REDIS_HOST:-127.0.0.1}" = "localhost" ]; }; then
	# Ensure the symlink is properly set up
	if [ ! -L "/var/lib/redis" ]; then
		if [ -d "/var/lib/redis" ]; then
			# It's a directory, not a symlink - remove it if it's empty or convert via /data/redis
			if [ -d "/data/redis" ]; then
				rm -rf /var/lib/redis
				ln -s /data/redis /var/lib/redis
				log "ENTRYPOINT" "✅" "Fixed Redis symlink"
			fi
		elif [ ! -e "/var/lib/redis" ]; then
			# Doesn't exist at all - create the symlink
			ln -s /data/redis /var/lib/redis
			log "ENTRYPOINT" "✅" "Created Redis symlink"
		fi
	fi
	export REDIS_HOST="${REDIS_HOST:-127.0.0.1}"

	# Build the runtime Redis config: /etc/redis.conf (bundled or mounted) wins;
	# env-driven directives only fill the gaps for tunables the operator did not
	# specify themselves. This keeps a mounted custom redis.conf authoritative.
	# Target lives under /var/lib/bunkerweb (nginx-writable, persisted per container).
	RUNTIME_REDIS_CONF="/var/lib/bunkerweb/redis-runtime.conf"
	cp /etc/redis.conf "${RUNTIME_REDIS_CONF}"

	_redis_conf_has() {
		grep -Eq "^[[:space:]]*${1}([[:space:]]|$)" /etc/redis.conf
	}

	_redis_conf_has maxmemory || printf 'maxmemory %s\n' "${REDIS_MAXMEMORY:-256mb}" >> "${RUNTIME_REDIS_CONF}"
	_redis_conf_has maxmemory-policy || printf 'maxmemory-policy %s\n' "${REDIS_MAXMEMORY_POLICY:-volatile-lru}" >> "${RUNTIME_REDIS_CONF}"
	_redis_conf_has appendonly || printf 'appendonly %s\n' "${REDIS_APPENDONLY:-yes}" >> "${RUNTIME_REDIS_CONF}"

	if ! _redis_conf_has save; then
		_save_emitted=0
		# Base REDIS_SAVE (no suffix). Treat empty as explicit "disable RDB".
		if [ -n "${REDIS_SAVE+x}" ]; then
			if [ -z "${REDIS_SAVE}" ]; then
				printf 'save ""\n' >> "${RUNTIME_REDIS_CONF}"
			else
				printf 'save %s\n' "${REDIS_SAVE}" >> "${RUNTIME_REDIS_CONF}"
			fi
			_save_emitted=1
		fi
		# Numeric-suffixed siblings REDIS_SAVE_0, REDIS_SAVE_1, ... applied in order.
		while IFS= read -r _save_var; do
			_save_val="${!_save_var}"
			if [ -z "${_save_val}" ]; then
				printf 'save ""\n' >> "${RUNTIME_REDIS_CONF}"
			else
				printf 'save %s\n' "${_save_val}" >> "${RUNTIME_REDIS_CONF}"
			fi
			_save_emitted=1
		done < <(compgen -v | grep -E '^REDIS_SAVE_[0-9]+$' | sort -t_ -k3 -n)
		if [ "${_save_emitted}" -eq 0 ]; then
			printf 'save 900 1\nsave 300 10\nsave 60 10000\n' >> "${RUNTIME_REDIS_CONF}"
		fi
		unset _save_emitted _save_var _save_val
	fi

	if [ -n "${REDIS_PASSWORD}" ] && ! _redis_conf_has requirepass; then
		printf 'requirepass %s\n' "${REDIS_PASSWORD}" >> "${RUNTIME_REDIS_CONF}"
		log "ENTRYPOINT" "🔒" "Embedded Redis: requirepass enabled via REDIS_PASSWORD"
	fi

	chmod 600 "${RUNTIME_REDIS_CONF}"
	log "ENTRYPOINT" "ℹ️" "Built ${RUNTIME_REDIS_CONF} (env overrides applied only where /etc/redis.conf was silent)"
	unset RUNTIME_REDIS_CONF
	unset -f _redis_conf_has

	# Enable autorestart for Redis service
	sed -i 's/autorestart=false/autorestart=true/' /etc/supervisor.d/redis.ini
	log "ENTRYPOINT" "✅" "Enabled autorestart for Redis service"
else
	sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/redis.ini
	log "ENTRYPOINT" "ℹ️" "Redis service is disabled, autostart not enabled"
fi

# Clean orphaned NGINX temp files from previous runs
for dir in client_temp proxy_temp fastcgi_temp uwsgi_temp scgi_temp; do
	target="/var/tmp/bunkerweb/$dir"
	if [ -d "$target" ] && [ ! -L "$target" ]; then
		if [ -n "$(find "$target" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]; then
			log "ENTRYPOINT" "ℹ️" "Cleaning orphaned temp files from $dir"
		fi
		find "$target" -mindepth 1 -delete 2>/dev/null || true
	fi
done

# start supervisord in foreground
log "ENTRYPOINT" "ℹ️" "Starting services ..."
/usr/bin/supervisord -c /etc/supervisord.conf &
pid="$!"

# wait while supervisor is running
wait "$pid"
while [ -f "/var/run/bunkerweb/supervisord.pid" ] ; do
	# Break if the process is no longer alive (e.g. killed by OOM without cleaning up the PID file)
	kill -0 "$pid" 2>/dev/null || { rm -f "/var/run/bunkerweb/supervisord.pid" ; break ; }
	sleep 1
done

log "ENTRYPOINT" "ℹ️" "BunkerWeb AIO stopped"
exit 0
