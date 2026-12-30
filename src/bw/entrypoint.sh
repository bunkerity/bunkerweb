#!/bin/bash

# shellcheck disable=SC1091
. /usr/share/bunkerweb/helpers/utils.sh

if [[ $(echo "${SKIP_ASCII_BANNER:-no}" | awk '{print tolower($0)}') != "yes" ]] ; then
	shopt -s nullglob
	ascii_array=(/usr/share/bunkerweb/misc/*.ascii)
	shopt -u nullglob
	if [ ${#ascii_array[@]} -gt 0 ] ; then
		cat "${ascii_array[$((RANDOM % ${#ascii_array[@]}))]}"
	fi
fi

log "ENTRYPOINT" "ℹ️" "Starting BunkerWeb v$(cat /usr/share/bunkerweb/VERSION) ..."

# setup and check /data folder
/usr/share/bunkerweb/helpers/data.sh "ENTRYPOINT"

handle_docker_secrets

if [[ $(echo "$SWARM_MODE" | awk '{print tolower($0)}') == "yes" ]] ; then
	echo "Swarm" > /usr/share/bunkerweb/INTEGRATION
elif [[ $(echo "$KUBERNETES_MODE" | awk '{print tolower($0)}') == "yes" ]] ; then
	echo "Kubernetes" > /usr/share/bunkerweb/INTEGRATION
elif [[ $(echo "$AUTOCONF_MODE" | awk '{print tolower($0)}') == "yes" ]] ; then
	echo "Autoconf" > /usr/share/bunkerweb/INTEGRATION
fi

export LOG_SYSLOG_TAG="${LOG_SYSLOG_TAG:-bunkerweb-entrypoint}"

# A stop requested while nginx starts is no failed start, see start_nginx
stop_requested="no"

# trap SIGTERM and SIGINT
# shellcheck disable=SC2329
function trap_exit() {
	# shellcheck disable=SC2317
	stop_requested="yes"
	# shellcheck disable=SC2317
	log "ENTRYPOINT" "ℹ️" "Caught stop operation, stopping nginx ..."
	# shellcheck disable=SC2317
	nginx -s stop
}
trap "trap_exit" TERM INT QUIT

# trap SIGHUP
# shellcheck disable=SC2329
function trap_reload() {
	# shellcheck disable=SC2317
	log "ENTRYPOINT" "ℹ️" "Caught reload operation"
	# shellcheck disable=SC2317
	if [ -f /var/run/bunkerweb/nginx.pid ] ; then
		# Validates (and creates, as this user) the ModSecurity Concurrent audit storage the new configuration names.
		# shellcheck disable=SC2317
		if ! python3 /usr/share/bunkerweb/utils/modsecurity_audit.py /etc/nginx/variables.env ; then
			# shellcheck disable=SC2317
			log "ENTRYPOINT" "❌" "Invalid ModSecurity audit storage, keeping running configuration"
			# shellcheck disable=SC2317
			return 1
		fi
		# shellcheck disable=SC2317
		log "ENTRYPOINT" "ℹ️" "Reloading nginx ..."
		nginx -s reload
		# shellcheck disable=SC2181,SC2317
		if [ $? -eq 0 ] ; then
			log "ENTRYPOINT" "ℹ️" "Reload successful"
		else
			log "ENTRYPOINT" "❌" "Reload failed"
		fi
	else
		log "ENTRYPOINT" "⚠️" "Ignored reload operation because nginx is not running"
	fi
}
trap "trap_reload" HUP

function generate_tmp_env_content() {
	cat <<EOF
IS_LOADING=yes
USE_BUNKERNET=no
SEND_ANONYMOUS_REPORT=no
SERVER_NAME=
USE_IPV6=${USE_IPV6:-no}
API_LISTEN_IP=${API_LISTEN_IP:-0.0.0.0}
DNS_RESOLVERS=${DNS_RESOLVERS:-127.0.0.11}
MODSECURITY_CRS_VERSION=${MODSECURITY_CRS_VERSION:-4}
API_LISTEN_HTTP=${API_LISTEN_HTTP:-yes}
API_HTTP_PORT=${API_HTTP_PORT:-5000}
API_LISTEN_HTTPS=${API_LISTEN_HTTPS:-no}
API_HTTPS_PORT=${API_HTTPS_PORT:-5443}
API_SERVER_NAME=${API_SERVER_NAME:-bwapi}
API_WHITELIST_IP=${API_WHITELIST_IP:-127.0.0.0/8}
API_TOKEN=${API_TOKEN:-}
USE_REAL_IP=${USE_REAL_IP:-no}
USE_PROXY_PROTOCOL=${USE_PROXY_PROTOCOL:-no}
REAL_IP_FROM=${REAL_IP_FROM:-192.168.0.0/16 172.16.0.0/12 10.0.0.0/8}
REAL_IP_HEADER=${REAL_IP_HEADER:-X-Forwarded-For}
HTTP_PORT=${HTTP_PORT:-8080}
HTTPS_PORT=${HTTPS_PORT:-8443}
KEEP_CONFIG_ON_RESTART=${KEEP_CONFIG_ON_RESTART:-yes}
EOF
}


# Redeem a one-time enrollment code, if one was handed to this boot, before the first render:
# api.lua reads the stored credential at init and an instance that starts unenrolled refuses every
# push until it has one. Never fatal -- the instance boots loudly unenrolled instead of crash-looping.
redeem_enrollment_code "ENTRYPOINT"

# An instance that WAS enrolled and no longer holds its credential is deaf to the control plane in
# a way nothing reports: it answers only to a credential it lost, so every push is refused. Refuse
# to start instead, with the one message that says how to recover (PO ruling 2026-09-02). A fresh
# instance, or one that just redeemed a code above, is untouched by this.
if ! check_instance_credential "ENTRYPOINT"; then
	exit 1
fi

# ensure the internal default-server certificate exists before any render/start
if ! generate_default_server_cert; then
	log "ENTRYPOINT" "❌" "Failed to provision the internal default-server certificate"
	exit 1
fi

# ensure the internal API-server certificate exists (only when API_LISTEN_HTTPS=yes)
# before the first render so api.conf serves HTTPS from boot without the worker
if ! generate_api_server_cert; then
	log "ENTRYPOINT" "❌" "Failed to provision the internal API-server certificate"
	exit 1
fi

# The assignment inside generate_tmp_env_content() is part of its heredoc: it lands in the generated
# env file and never in this shell, so the test below used to compare against an empty value and
# every restart took the "keep the config" branch regardless of the setting. Apply it here for real.
KEEP_CONFIG_ON_RESTART=${KEEP_CONFIG_ON_RESTART:-yes}

# generate "temp" config
tmp_env_path="/tmp/variables.env"
# Keep this name in step with pushswap.lua and gen/sync_tree.py.
install_sentinel="/etc/nginx/.bw-install-incomplete"
tmp_env_content="$(generate_tmp_env_content)"
regenerate_temp_config=false

if [[ "$KEEP_CONFIG_ON_RESTART" == "no" ]] || [[ ! -f "$tmp_env_path" ]] ; then
	regenerate_temp_config=true
elif [ -e "$install_sentinel" ] ; then
	log "ENTRYPOINT" "⚠️" "Interrupted configuration install, regenerating the loading configuration"
	regenerate_temp_config=true
else
	log "ENTRYPOINT" "ℹ️" "Preserving current config on restart, asking the scheduler for the latest one ..."
	# Deliberately NOT set_loading_state: `IS_LOADING=yes` is what gates nine core plugins'
	# is_needed(), so forcing it here left a restarted instance serving traffic with no client
	# certificate check, no basic auth, no blacklist and no rate limit until a push arrived. The
	# configuration is right there and valid -- keep enforcing it. This marker asks the scheduler
	# for a fresh one without disabling anything; /health reports it and POST /confs clears it.
	touch "/var/tmp/bunkerweb/needs_config"
fi

printf "%s\n" "$tmp_env_content" > "$tmp_env_path"

# Renders the loading configuration, which the scheduler replaces with its push. Used on a regular start
# and when a preserved configuration fails to start. The generator publishes a complete render only and
# clears the install sentinel itself.
function render_temp_config() {
	rm -f "/var/tmp/bunkerweb/needs_config"
	if ! python3 /usr/share/bunkerweb/gen/main.py --variables "$tmp_env_path" ; then
		# A render cut short by the stop that was requested meanwhile is a stop, not a failure
		if [ "$stop_requested" == "yes" ] ; then
			log "ENTRYPOINT" "ℹ️" "BunkerWeb stopped"
			exit 0
		fi
		log "ENTRYPOINT" "❌" "Error while generating config from $tmp_env_path, refusing to start nginx"
		return 1
	fi
}

# Starts nginx once. Succeeds when the master is running: it writes its pid file only after it parsed the
# configuration and ran init_by_lua, which nginx -t never does. Also succeeds when a stop was requested
# meanwhile. Otherwise it fails with nginx stopped and its exit status in nginx_rc.
function start_nginx() {
	nginx_rc=""
	python3 /usr/share/bunkerweb/utils/modsecurity_audit.py /etc/nginx/variables.env
	audit_rc=$?
	# The trap runs once the render or the audit is over: a stop requested by then ends the start, whatever
	# they said, and is neither a failed start nor a reason to fall back
	if [ "$stop_requested" == "yes" ] ; then
		log "ENTRYPOINT" "ℹ️" "BunkerWeb stopped"
		exit 0
	fi
	if [ "$audit_rc" -ne 0 ] ; then
		log "ENTRYPOINT" "❌" "Invalid ModSecurity audit storage, refusing to start nginx"
		return 1
	fi
	# An unclean stop (SIGKILL, host crash) or a start that failed half way leaves the internal API socket
	# behind, and nginx refuses to bind over it. A pid file left by a killed run could carry the pid the new
	# master gets
	rm -f /var/run/bunkerweb/api-internal.sock /var/run/bunkerweb/nginx.pid
	log "ENTRYPOINT" "ℹ️" "Starting nginx ..."
	nginx -g "daemon off;" &
	pid="$!"
	while kill -0 "$pid" 2>/dev/null ; do
		if [ "$stop_requested" == "yes" ] ; then
			# nginx -s stop cannot find the master before its pid file exists
			kill -TERM "$pid" 2>/dev/null
			return 0
		fi
		[ "$(cat /var/run/bunkerweb/nginx.pid 2>/dev/null)" == "$pid" ] && return 0
		sleep 0.2
	done
	wait "$pid"
	nginx_rc=$?
	[ "$stop_requested" == "yes" ]
}

if [[ "$regenerate_temp_config" == "true" ]] ; then
	render_temp_config || exit 1
fi

if [ -f /var/tmp/bunkerweb/reloading ] ; then
	rm -f /var/tmp/bunkerweb/reloading
fi

# What an earlier run applied without a reload (hotapply.lua): a new master reads the files itself, and a damaged file
# would leave every worker refusing what ModSecurity inspects.
rm -f /var/tmp/bunkerweb/hot.applied /var/tmp/bunkerweb/hot.target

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

# start nginx
start_nginx
started=$?
if [ "$started" -ne 0 ] && [[ "$regenerate_temp_config" != "true" ]] ; then
	# At most once: the loading configuration that follows is the one every other start runs
	log "ENTRYPOINT" "⚠️" "The preserved configuration failed to start nginx${nginx_rc:+ (exit status $nginx_rc)}, falling back to the loading configuration until the scheduler pushes the latest one ..."
	regenerate_temp_config=true
	render_temp_config || exit 1
	start_nginx
	started=$?
fi
if [ "$started" -ne 0 ] ; then
	log "ENTRYPOINT" "❌" "Failed to start nginx${nginx_rc:+ (exit status $nginx_rc)}"
	exit 1
fi

# wait while nginx is running
wait "$pid"
while [ -f "/var/run/bunkerweb/nginx.pid" ] ; do
	# Break if the process is no longer alive (e.g. killed by OOM without cleaning up the PID file)
	kill -0 "$pid" 2>/dev/null || { rm -f "/var/run/bunkerweb/nginx.pid" ; break ; }
	sleep 1
done

log "ENTRYPOINT" "ℹ️" "BunkerWeb stopped"
exit 0
