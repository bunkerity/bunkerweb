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

# trap SIGTERM and SIGINT
# shellcheck disable=SC2329
function trap_exit() {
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

# Longest a reload waits for a generator that installs, in seconds
reload_lock_timeout=300

# Updates the supervisord configuration and stops every service while holding the lock a generator
# takes for its install (/var/tmp/bunkerweb/generating), so no generator is killed part way through
# an install and a generator that starts meanwhile waits instead. The lock sits on a descriptor of
# this subshell only and is dropped when it exits, before the services start again: nothing is left
# to kill by then, and a first generation of the restarted services waits for that lock for 30 s at
# most, so holding it through their start could only make it give up. The busybox flock has no wait
# option, hence the polling.
# Returns 0 when the services are stopped, 1 when the lock stayed held for the whole timeout, 2 when
# the lock file cannot be opened, 3 when the supervisord configuration update failed.
# shellcheck disable=SC2329
function stop_services_between_installs() {
	local lock_file="/var/tmp/bunkerweb/generating"
	# shellcheck disable=SC2317
	[ -e "$lock_file" ] || ( umask 022 ; : >> "$lock_file" ) 2>/dev/null
	# shellcheck disable=SC2317
	(
		exec 9< "$lock_file" || exit 2
		waited=0
		until flock -n -x 9 ; do
			# A missing flock or an unusable descriptor never succeeds either
			[ "$waited" -ge "$reload_lock_timeout" ] && exit 1
			sleep 1
			waited=$((waited+1))
		done
		supervisorctl update all || exit 3
		supervisorctl stop all || exit 4
		exit 0
	)
}

# Clear a CrowdSec hub pending-restart marker after a reload only when the
# reloaded local CrowdSec process is running and ready (or when the hub updater
# is inactive) and the marker has not been replaced by a newer updater run.
# shellcheck disable=SC2329
function clear_stale_crowdsec_hub_pending_marker() {
	local pending_file="$1"
	local pending_before="$2"
	local timeout="${CROWDSEC_HUB_READY_TIMEOUT:-15}"
	local lapi_url="${CROWDSEC_LAPI_HEALTH_URL:-http://127.0.0.1:8000/health}"
	local appsec_file="${CROWDSEC_APPSEC_ACQUIS_FILE:-/etc/crowdsec/acquis.d/appsec.yaml}"
	local appsec_addr=""
	local appsec_sock=""
	local appsec_path=""
	local appsec_url=""
	local status_out=""
	local now
	local deadline
	local remaining
	local curl_timeout
	local attempt=0
	local lapi_ok=0
	local appsec_ok=0
	local ready=0
	local pending_dir
	local pending_stat=""
	local pending_now=""

	[ -n "$pending_before" ] || return 0
	[ -f "$pending_file" ] || return 0

	if [ "${_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE:-no}" = "yes" ]; then
		if [[ ! "$timeout" =~ ^[1-9][0-9]*$ ]] || [ "${#timeout}" -gt 9 ]; then
			timeout=15
		fi
		if [ -f "$appsec_file" ]; then
			appsec_addr="$(awk -F: '/^[[:space:]]*listen_addr[[:space:]]*:/ { sub(/^[^:]*:[[:space:]]*/, ""); sub(/[[:space:]]*#.*/, ""); gsub(/["'\''[:space:]]/, ""); print; exit }' "$appsec_file" 2>/dev/null || true)"
			appsec_sock="$(awk -F: '/^[[:space:]]*listen_socket[[:space:]]*:/ { sub(/^[^:]*:[[:space:]]*/, ""); sub(/[[:space:]]*#.*/, ""); gsub(/["'\''[:space:]]/, ""); print; exit }' "$appsec_file" 2>/dev/null || true)"
			appsec_path="$(awk -F: '/^[[:space:]]*path[[:space:]]*:/ { sub(/^[^:]*:[[:space:]]*/, ""); sub(/[[:space:]]*#.*/, ""); gsub(/["'\''[:space:]]/, ""); print; exit }' "$appsec_file" 2>/dev/null || true)"
			if [ -n "$appsec_addr" ] || [ -z "$appsec_sock" ]; then
				if [ -z "$appsec_addr" ]; then
					appsec_addr="127.0.0.1:7422"
				elif [[ "$appsec_addr" == :* ]]; then
					appsec_addr="127.0.0.1${appsec_addr}"
				elif [[ "$appsec_addr" == 0.0.0.0:* ]]; then
					appsec_addr="127.0.0.1:${appsec_addr#0.0.0.0:}"
				fi
				if [ -z "$appsec_path" ]; then
					appsec_path="/"
				elif [[ "$appsec_path" != /* ]]; then
					appsec_path="/${appsec_path}"
				fi
				appsec_url="http://${appsec_addr}${appsec_path}"
			fi
		fi

		now="$(date +%s)"
		deadline=$(( 10#$now + 10#$timeout ))
		while :; do
			status_out="$(supervisorctl status crowdsec 2>/dev/null || true)"
			if grep -Eq '(^|[^[:alnum:]_])(FATAL|EXITED|STOPPED|BACKOFF)([^[:alnum:]_]|$)' <<< "$status_out"; then
				log "ENTRYPOINT" "⚠️" "[CROWDSEC] CrowdSec is not running after reload; retaining pending hub restart marker."
				return 1
			fi

			now="$(date +%s)"
			remaining=$(( deadline - 10#$now ))
			if [ "$attempt" -gt 0 ] && [ "$remaining" -le 0 ]; then
				break
			fi
			curl_timeout=2
			if [ "$remaining" -le 0 ]; then
				curl_timeout=1
			elif [ "$remaining" -lt "$curl_timeout" ]; then
				curl_timeout="$remaining"
			fi

			lapi_ok=0
			if grep -Eq '(^|[^[:alnum:]_])RUNNING([^[:alnum:]_]|$)' <<< "$status_out" && \
				curl -sf -o /dev/null --max-time "$curl_timeout" "$lapi_url" 2>/dev/null; then
				lapi_ok=1
			fi

			appsec_ok=1
			if [ -n "$appsec_url" ]; then
				appsec_ok=0
				if [ "$lapi_ok" -eq 1 ]; then
					now="$(date +%s)"
					remaining=$(( deadline - 10#$now ))
					if [ "$remaining" -gt 0 ] || [ "$attempt" -eq 0 ]; then
						curl_timeout=2
						if [ "$remaining" -le 0 ]; then
							curl_timeout=1
						elif [ "$remaining" -lt "$curl_timeout" ]; then
							curl_timeout="$remaining"
						fi
						if curl -sS -o /dev/null --max-time "$curl_timeout" "$appsec_url" 2>/dev/null; then
							appsec_ok=1
						fi
					fi
				fi
			fi

			if [ "$lapi_ok" -eq 1 ] && [ "$appsec_ok" -eq 1 ]; then
				ready=1
				break
			fi

			now="$(date +%s)"
			remaining=$(( deadline - 10#$now ))
			if [ "$remaining" -le 0 ]; then
				break
			fi
			sleep 1 || true
			attempt=$(( attempt + 1 ))
		done

		if [ "$ready" -ne 1 ]; then
			log "ENTRYPOINT" "⚠️" "[CROWDSEC] CrowdSec did not become ready after reload; retaining pending hub restart marker."
			return 1
		fi
	fi

	# Serialize compare-and-delete against crowdsec-hub-update.sh marker writes via
	# an exclusive flock on the parent directory FD (works across root and nginx).
	pending_dir="$(dirname -- "$pending_file")"
	[ -d "$pending_dir" ] || return 0
	(
		exec 9< "$pending_dir" || exit 1
		flock -x 9 || exit 1
		[ -f "$pending_file" ] || exit 0
		pending_stat="$(stat -c '%i:%y' "$pending_file" 2>/dev/null || true)"
		[ -n "$pending_stat" ] || exit 0
		pending_now="${pending_stat}|$(cat "$pending_file" 2>/dev/null || true)"
		if [ "$pending_now" = "$pending_before" ]; then
			rm -f -- "$pending_file"
		fi
	)
}

# trap SIGHUP
# shellcheck disable=SC2329
function trap_reload() {
	# shellcheck disable=SC2317
	local pending_file
	# shellcheck disable=SC2317
	local pending_stat=""
	# shellcheck disable=SC2317
	local pending_before=""
	# shellcheck disable=SC2317
	log "ENTRYPOINT" "ℹ️" "Caught reload operation"

	# Check if supervisord is running before attempting reload
	# shellcheck disable=SC2317
	if pgrep -f "supervisord" > /dev/null; then
		# Reload the supervisord configuration and stop the services once no generator installs
		# shellcheck disable=SC2317
		stop_services_between_installs
		# shellcheck disable=SC2317
		case $? in
			0)
				# Snapshot any pre-existing CrowdSec hub pending-restart marker while
				# services are stopped so we clear it only after start + readiness succeed
				# and never delete a fresh marker written by a subsequent updater run.
				# shellcheck disable=SC2317
				pending_file="${CROWDSEC_HUB_PENDING_RESTART_FILE:-/var/tmp/bunkerweb/crowdsec-hub-restart-pending}"
				# shellcheck disable=SC2317
				pending_stat=""
				# shellcheck disable=SC2317
				pending_before=""
				# shellcheck disable=SC2317
				if [ -f "$pending_file" ]; then
					# shellcheck disable=SC2317
					pending_stat="$(stat -c '%i:%y' "$pending_file" 2>/dev/null || true)"
					# shellcheck disable=SC2317
					if [ -n "$pending_stat" ]; then
						# shellcheck disable=SC2317
						pending_before="${pending_stat}|$(cat "$pending_file" 2>/dev/null || true)"
					fi
				fi
				# Start the services again to apply changes
				# shellcheck disable=SC2317
				if supervisorctl start all; then
					# shellcheck disable=SC2317
					clear_stale_crowdsec_hub_pending_marker "$pending_file" "$pending_before" || true
					# shellcheck disable=SC2317
					log "ENTRYPOINT" "✅" "Reload successful"
				else
					# shellcheck disable=SC2317
					log "ENTRYPOINT" "❌" "Failed to start services after reload"
				fi
				;;
			1)
				# shellcheck disable=SC2317
				log "ENTRYPOINT" "❌" "A configuration generation is still installing after ${reload_lock_timeout} seconds, keeping the running services"
				;;
			2)
				# shellcheck disable=SC2317
				log "ENTRYPOINT" "❌" "Couldn't open /var/tmp/bunkerweb/generating, keeping the running services"
				;;
			4)
				# Even if one service failed to stop cleanly, bring back any services
				# that already stopped, while retaining any pending CrowdSec marker.
				# shellcheck disable=SC2317
				log "ENTRYPOINT" "⚠️" "Failed to stop all services during reload; restarting stopped services and retaining any pending CrowdSec hub restart marker"
				# shellcheck disable=SC2317
				if ! supervisorctl start all; then
					# shellcheck disable=SC2317
					log "ENTRYPOINT" "❌" "Failed to start services after partial stop"
				fi
				;;
			*)
				# shellcheck disable=SC2317
				log "ENTRYPOINT" "❌" "Failed to update supervisord configuration"
				;;
		esac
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
			if ! { printf '%s\n' "appsec_config: crowdsecurity/appsec-default" "labels:" "  type: appsec" "listen_addr: 127.0.0.1:7422" "source: appsec" > "$appsec_file" && chmod 660 "$appsec_file"; }; then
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

# True when periodic CrowdSec hub updates are explicitly opted into.
function is_crowdsec_hub_auto_update_enabled() {
	local value="${1,,}"
	[[ "$value" == "yes" || "$value" == "true" ]]
}

# Install or remove the supervised periodic CrowdSec hub updater unit and export the
# effective flag derived inside the local-engine branch. Keeping the unit out of
# /etc/supervisor.d/*.ini when disabled prevents `supervisorctl start all` on reloads
# from starting it, while the exported flag guards direct invocations as a backstop.
function configure_crowdsec_hub_updater() {
	local enabled="$1"
	local ini_file="${2:-/etc/supervisor.d/crowdsec-hub-update.ini}"
	local interval="${3:-86400}"
	local tpl_file="${ini_file}.tpl"
	local pending_file="${CROWDSEC_HUB_PENDING_RESTART_FILE:-/var/tmp/bunkerweb/crowdsec-hub-restart-pending}"
	local min_interval=3600

	# CrowdSec starts fresh on container boot, so any pending-restart marker from a prior run is stale.
	rm -f -- "$pending_file"

	if is_crowdsec_hub_auto_update_enabled "$enabled"; then
		if [[ ! "$interval" =~ ^[1-9][0-9]*$ ]]; then
			log "ENTRYPOINT" "⚠️" "[CROWDSEC] Invalid CROWDSEC_HUB_UPDATE_INTERVAL='${interval}', falling back to 86400s."
			interval="86400"
		elif [ "${#interval}" -lt 4 ] || { [ "${#interval}" -eq 4 ] && [ "$interval" -lt "$min_interval" ]; }; then
			log "ENTRYPOINT" "⚠️" "[CROWDSEC] CROWDSEC_HUB_UPDATE_INTERVAL='${interval}' is below minimum ${min_interval}s, clamping to ${min_interval}s."
			interval="$min_interval"
		fi

		if [ ! -f "$tpl_file" ] || ! cp -- "$tpl_file" "$ini_file"; then
			rm -f -- "$ini_file"
			export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="no"
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to install periodic hub updater unit from ${tpl_file}; leaving updater disabled."
			return 0
		fi
		chmod 660 "$ini_file" 2>/dev/null || true
		export CROWDSEC_HUB_UPDATE_INTERVAL="$interval"
		export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="yes"
		log "ENTRYPOINT" "✅" "[CROWDSEC] Enabled periodic hub updates (interval: ${interval}s)"
	else
		if [ -e "$ini_file" ] && ! rm -f -- "$ini_file"; then
			log "ENTRYPOINT" "❌" "[CROWDSEC] Failed to remove periodic hub updater unit ${ini_file}."
		fi
		export _BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE="no"
		log "ENTRYPOINT" "ℹ️" "[CROWDSEC] Periodic hub updates are disabled"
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

	hub_auto_update="${CROWDSEC_HUB_AUTO_UPDATE:-no}"
	if ! [[ "${CROWDSEC_API:-http://127.0.0.1:8000}" =~ ^http://(127\.0\.0\.1|localhost)(:[0-9]+)?(/.*)?$ ]]; then
		hub_auto_update="no"
	fi

	export CROWDSEC_API="http://127.0.0.1:8000"
	export CROWDSEC_API_KEY="${BOUNCER_KEY}"
	configure_crowdsec_hub_updater "${hub_auto_update}" "/etc/supervisor.d/crowdsec-hub-update.ini" "${CROWDSEC_HUB_UPDATE_INTERVAL:-86400}"
	log "ENTRYPOINT" "✅" "[CROWDSEC] Configuration completed successfully."
else
	sed -i 's/autostart=true/autostart=false/' /etc/supervisor.d/crowdsec.ini
	configure_crowdsec_hub_updater "no" "/etc/supervisor.d/crowdsec-hub-update.ini"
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
