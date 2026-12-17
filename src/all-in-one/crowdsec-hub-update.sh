#!/bin/bash
#
# Periodic CrowdSec hub updater for the BunkerWeb all-in-one image.
#
# Runs `cscli hub update` followed by `cscli hub upgrade` on a configurable
# interval (CROWDSEC_HUB_UPDATE_INTERVAL, default 86400s, minimum 3600s),
# reapplies CROWDSEC_DISABLE_PARSERS, validates the on-disk CrowdSec
# configuration with `crowdsec -t -no-api`, restarts only the supervised
# `crowdsec` process when hub items or hub data files changed, and probes LAPI
# (and local AppSec when enabled) before clearing the pending-restart marker.
# Persists the last successful run timestamp under /var/lib/crowdsec so reloads
# and container restarts do not starve updates. Designed to run as `nginx` under
# supervisord via service-log-wrapper.sh.

set -euo pipefail

DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL=86400
MIN_CROWDSEC_HUB_UPDATE_INTERVAL=3600
DEFAULT_CROWDSEC_HUB_PENDING_RESTART_FILE="/var/tmp/bunkerweb/crowdsec-hub-restart-pending"
DEFAULT_CROWDSEC_HUB_LAST_RUN_FILE="/var/lib/crowdsec/.hub-update-last-run"
DEFAULT_CROWDSEC_DATA_DIR="/var/lib/crowdsec/data"
DEFAULT_CROWDSEC_CONFIG_FILE="/etc/crowdsec/config.yaml"
DEFAULT_CROWDSEC_APPSEC_ACQUIS_FILE="/etc/crowdsec/acquis.d/appsec.yaml"
DEFAULT_CROWDSEC_LAPI_HEALTH_URL="http://127.0.0.1:8000/health"
DEFAULT_CROWDSEC_APPSEC_DEFAULT_ADDR="127.0.0.1:7422"
DEFAULT_CROWDSEC_HUB_READY_TIMEOUT=30

stop=0

is_updater_allowed() {
	[ "${_BW_CROWDSEC_HUB_AUTO_UPDATE_ACTIVE:-no}" = "yes" ]
}

resolve_hub_update_interval() {
	local raw="${1:-}"
	if [ -z "$raw" ]; then
		printf '%s\n' "$DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL"
		return 0
	fi
	if [[ ! "$raw" =~ ^[1-9][0-9]*$ ]]; then
		printf 'Invalid CROWDSEC_HUB_UPDATE_INTERVAL=%s, falling back to %s seconds\n' "$raw" "$DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL" >&2
		printf '%s\n' "$DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL"
		return 0
	fi
	if [ "${#raw}" -lt 4 ] || { [ "${#raw}" -eq 4 ] && [ "$raw" -lt "$MIN_CROWDSEC_HUB_UPDATE_INTERVAL" ]; }; then
		printf 'CROWDSEC_HUB_UPDATE_INTERVAL=%s is below minimum %s seconds, clamping to %s seconds\n' "$raw" "$MIN_CROWDSEC_HUB_UPDATE_INTERVAL" "$MIN_CROWDSEC_HUB_UPDATE_INTERVAL" >&2
		printf '%s\n' "$MIN_CROWDSEC_HUB_UPDATE_INTERVAL"
		return 0
	fi
	printf '%s\n' "$raw"
}

compute_initial_sleep() {
	local interval="$1"
	local last_run_file="$2"
	local now="${3:-$(date +%s)}"
	local last_run=""
	local elapsed

	if [ ! -f "$last_run_file" ] || [ ! -r "$last_run_file" ]; then
		printf '%s\n' "$interval"
		return 0
	fi

	IFS= read -r last_run < "$last_run_file" || true
	if [[ ! "$last_run" =~ ^[0-9]+$ ]]; then
		printf '%s\n' "$interval"
		return 0
	fi

	# Strip leading zeros so Bash arithmetic never interprets timestamps as octal (e.g. 0008).
	last_run="${last_run#"${last_run%%[!0]*}"}"
	last_run="${last_run:-0}"
	now="${now#"${now%%[!0]*}"}"
	now="${now:-0}"
	if [[ ! "$now" =~ ^[0-9]+$ ]] || [[ ! "$interval" =~ ^[0-9]+$ ]] || [ "${#last_run}" -gt 18 ] || [ "${#now}" -gt 18 ] || [ "${#interval}" -gt 18 ]; then
		printf '%s\n' "$interval"
		return 0
	fi

	if (( 10#$last_run > 10#$now )); then
		printf '%s\n' "$interval"
		return 0
	fi

	elapsed=$(( 10#$now - 10#$last_run ))
	if (( elapsed >= 10#$interval )); then
		printf '0\n'
	else
		printf '%s\n' "$(( 10#$interval - elapsed ))"
	fi
}

record_last_run() {
	local last_run_file="$1"
	local dir
	local tmp_file
	local now="${2:-$(date +%s)}"

	if [ -d "$last_run_file" ]; then
		printf 'Failed to persist last-run timestamp %s (target is a directory)\n' "$last_run_file" >&2
		return 1
	fi

	dir="$(dirname -- "$last_run_file")"
	if ! mkdir -p -- "$dir" 2>/dev/null; then
		printf 'Failed to create directory for last-run timestamp %s\n' "$last_run_file" >&2
		return 1
	fi
	tmp_file="${last_run_file}.tmp.$$"
	if ! printf '%s\n' "$now" > "$tmp_file" || ! mv -Tf -- "$tmp_file" "$last_run_file" 2>/dev/null; then
		rm -f -- "$tmp_file" 2>/dev/null || true
		printf 'Failed to persist last-run timestamp %s\n' "$last_run_file" >&2
		return 1
	fi
}

mark_restart_pending() {
	local pending_file="$1"
	local pending_dir
	local tmp_file
	local token

	pending_dir="$(dirname -- "$pending_file")"
	if [ -d "$pending_file" ]; then
		printf 'Failed to write pending-restart marker %s\n' "$pending_file" >&2
		return 1
	fi
	if ! mkdir -p -- "$pending_dir"; then
		printf 'Failed to write pending-restart marker %s\n' "$pending_file" >&2
		return 1
	fi

	tmp_file="${pending_file}.tmp.$$"
	token="$(date +%s):$$:${RANDOM}"
	if ! (
		exec 9< "$pending_dir" || exit 1
		flock -x 9 || exit 1
		if [ -d "$pending_file" ]; then
			exit 1
		fi
		if ! printf '%s\n' "$token" > "$tmp_file" || ! mv -Tf -- "$tmp_file" "$pending_file" 2>/dev/null; then
			rm -f -- "$tmp_file" 2>/dev/null || true
			exit 1
		fi
	); then
		rm -f -- "$tmp_file" 2>/dev/null || true
		printf 'Failed to write pending-restart marker %s\n' "$pending_file" >&2
		return 1
	fi
}

clear_restart_pending() {
	local pending_file="$1"
	local pending_dir

	pending_dir="$(dirname -- "$pending_file")"
	if [ ! -e "$pending_file" ] && [ ! -L "$pending_file" ]; then
		return 0
	fi
	if ! (
		exec 9< "$pending_dir" || exit 1
		flock -x 9 || exit 1
		rm -f -- "$pending_file"
	); then
		printf 'Failed to clear pending-restart marker %s\n' "$pending_file" >&2
		return 1
	fi
}

fingerprint_data_files() {
	local data_dir="${CROWDSEC_DATA_DIR:-$DEFAULT_CROWDSEC_DATA_DIR}"
	local -a files=()
	local file
	local fd
	local find_pid

	if [ "$data_dir" != "/" ]; then
		data_dir="${data_dir%/}"
	fi

	if [ ! -d "$data_dir" ] || [ ! -r "$data_dir" ]; then
		printf 'CrowdSec data directory is missing or unreadable: %s\n' "$data_dir" >&2
		return 1
	fi

	exec {fd}< <(
		set -o pipefail
		find "$data_dir" \
			\( -path "${data_dir}/trace" -o -path "${data_dir}/fingerprint_dumps" \) -prune -o \
			-type f \
			! -name 'crowdsec.db' \
			! -name 'crowdsec.db-*' \
			! -name '*.sqlite*' \
			-print0 | LC_ALL=C sort -z
	)
	find_pid=$!

	while IFS= read -r -d '' -u "$fd" file; do
		files+=("$file")
	done
	exec {fd}<&-

	if ! wait "$find_pid"; then
		return 1
	fi

	if [ "${#files[@]}" -eq 0 ]; then
		return 0
	fi

	sha256sum -- "${files[@]}"
}

reapply_disabled_parsers() {
	local disabled="${CROWDSEC_DISABLE_PARSERS:-}"
	local parsers_list
	local parser
	local failed=0
	local -a parsers

	[ -n "$disabled" ] || return 0

	if ! parsers_list="$(cscli parsers list -o raw)"; then
		printf 'Failed to list installed CrowdSec parsers\n' >&2
		return 1
	fi

	IFS=' ' read -ra parsers <<< "$disabled"
	for parser in "${parsers[@]}"; do
		[ -n "$parser" ] || continue
		if ! TARGET_PARSER="$parser" awk -F, 'NR > 1 && $1 == ENVIRON["TARGET_PARSER"] { found=1 } END { exit !found }' <<< "$parsers_list"; then
			continue
		fi
		if cscli parsers remove "$parser" --force; then
			printf 'Re-disabled excluded parser: %s\n' "$parser"
		else
			printf 'Failed to re-disable excluded parser: %s\n' "$parser" >&2
			failed=1
		fi
	done

	return "$failed"
}

validate_crowdsec_config() {
	local config_file="${CROWDSEC_CONFIG_FILE:-$DEFAULT_CROWDSEC_CONFIG_FILE}"
	local out=""
	local rc=0

	out="$(crowdsec -t -no-api -c "$config_file" 2>&1)" || rc=$?
	if [ "$rc" -ne 0 ]; then
		printf 'CrowdSec configuration validation failed (exit %s)\n' "$rc" >&2
		if [ -n "$out" ]; then
			printf '%s\n' "$out" >&2
		fi
		return 1
	fi
	if grep -Eq 'level=(error|fatal)([^[:alnum:]_]|$)' <<< "$out"; then
		printf 'CrowdSec configuration validation reported errors\n' >&2
		printf '%s\n' "$out" >&2
		return 1
	fi
	return 0
}

resolve_appsec_probe_url() {
	local acquis_file="${CROWDSEC_APPSEC_ACQUIS_FILE:-$DEFAULT_CROWDSEC_APPSEC_ACQUIS_FILE}"
	local addr=""
	local sock=""
	local path=""

	[ -f "$acquis_file" ] || return 0

	addr="$(awk -F: '/^[[:space:]]*listen_addr[[:space:]]*:/ { sub(/^[^:]*:[[:space:]]*/, ""); sub(/[[:space:]]*#.*/, ""); gsub(/["'\''[:space:]]/, ""); print; exit }' "$acquis_file" 2>/dev/null || true)"
	sock="$(awk -F: '/^[[:space:]]*listen_socket[[:space:]]*:/ { sub(/^[^:]*:[[:space:]]*/, ""); sub(/[[:space:]]*#.*/, ""); gsub(/["'\''[:space:]]/, ""); print; exit }' "$acquis_file" 2>/dev/null || true)"
	path="$(awk -F: '/^[[:space:]]*path[[:space:]]*:/ { sub(/^[^:]*:[[:space:]]*/, ""); sub(/[[:space:]]*#.*/, ""); gsub(/["'\''[:space:]]/, ""); print; exit }' "$acquis_file" 2>/dev/null || true)"

	if [ -z "$addr" ] && [ -n "$sock" ]; then
		return 0
	fi

	if [ -z "$addr" ]; then
		addr="$DEFAULT_CROWDSEC_APPSEC_DEFAULT_ADDR"
	elif [[ "$addr" == :* ]]; then
		addr="127.0.0.1${addr}"
	elif [[ "$addr" == 0.0.0.0:* ]]; then
		addr="127.0.0.1:${addr#0.0.0.0:}"
	fi

	if [ -z "$path" ]; then
		path="/"
	elif [[ "$path" != /* ]]; then
		path="/${path}"
	fi

	printf 'http://%s%s\n' "$addr" "$path"
}

wait_for_crowdsec_ready() {
	local timeout="${CROWDSEC_HUB_READY_TIMEOUT:-$DEFAULT_CROWDSEC_HUB_READY_TIMEOUT}"
	local lapi_url="${CROWDSEC_LAPI_HEALTH_URL:-$DEFAULT_CROWDSEC_LAPI_HEALTH_URL}"
	local appsec_url
	local status_out=""
	local attempt=0
	local lapi_ok=0
	local appsec_ok=0
	local now
	local deadline
	local remaining
	local curl_timeout

	if [[ ! "$timeout" =~ ^[1-9][0-9]*$ ]] || [ "${#timeout}" -gt 9 ]; then
		timeout="$DEFAULT_CROWDSEC_HUB_READY_TIMEOUT"
	fi

	appsec_url="$(resolve_appsec_probe_url)"
	now="$(date +%s)"
	deadline=$(( 10#$now + 10#$timeout ))

	while :; do
		if [ "${stop:-0}" -ne 0 ]; then
			return 1
		fi

		status_out="$(supervisorctl status crowdsec 2>/dev/null || true)"
		if grep -Eq '(^|[^[:alnum:]_])(FATAL|EXITED|STOPPED|BACKOFF)([^[:alnum:]_]|$)' <<< "$status_out"; then
			printf 'CrowdSec is not running after restart: %s\n' "$status_out" >&2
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
		if curl -sf -o /dev/null --max-time "$curl_timeout" "$lapi_url" 2>/dev/null; then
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
			return 0
		fi

		now="$(date +%s)"
		remaining=$(( deadline - 10#$now ))
		if [ "$remaining" -le 0 ]; then
			break
		fi

		sleep 1 || true
		attempt=$(( attempt + 1 ))
	done

	printf 'Timed out after %ss waiting for CrowdSec readiness (lapi_ok=%s, appsec_ok=%s)\n' "$timeout" "$lapi_ok" "$appsec_ok" >&2
	return 1
}

run_hub_update() {
	local pending_file="${CROWDSEC_HUB_PENDING_RESTART_FILE:-$DEFAULT_CROWDSEC_HUB_PENDING_RESTART_FILE}"
	local before
	local after
	local before_data
	local after_data
	local upgrade_out=""
	local upgrade_rc=0
	local parsers_rc=0
	local prior_pending=0
	local needs_restart=0

	if [ "${stop:-0}" -ne 0 ]; then
		return 1
	fi

	if [ -f "$pending_file" ]; then
		prior_pending=1
		needs_restart=1
	fi

	# Never retry a pending restart when the hub index refresh fails: on-disk files
	# may come from an earlier partial upgrade and have not been reconciled.
	if ! cscli hub update; then
		printf 'Failed to update CrowdSec hub index\n' >&2
		return 1
	fi

	if [ "${stop:-0}" -ne 0 ]; then
		return 1
	fi

	if ! before="$(cscli hub list -o raw 2>/dev/null)"; then
		printf 'Failed to read CrowdSec hub state before upgrade\n' >&2
		return 1
	fi

	if ! before_data="$(fingerprint_data_files)"; then
		printf 'Failed to fingerprint CrowdSec data files before upgrade\n' >&2
		return 1
	fi

	# Establish writable recovery state before mutating the hub so a marker write
	# failure cannot strand upgraded files unapplied, and an abrupt kill mid-upgrade
	# still leaves a restart obligation for the next clean reconciliation.
	if ! mark_restart_pending "$pending_file"; then
		return 1
	fi

	upgrade_out="$(cscli hub upgrade 2>&1)" || upgrade_rc=$?
	if [ -n "$upgrade_out" ]; then
		printf '%s\n' "$upgrade_out"
	fi

	if [ "${stop:-0}" -ne 0 ]; then
		return 1
	fi

	if ! reapply_disabled_parsers; then
		parsers_rc=1
	fi

	if ! after="$(cscli hub list -o raw 2>/dev/null)"; then
		printf 'Failed to read CrowdSec hub state after upgrade\n' >&2
		return 1
	fi

	if ! after_data="$(fingerprint_data_files)"; then
		printf 'Failed to fingerprint CrowdSec data files after upgrade\n' >&2
		return 1
	fi

	if [ "$before" != "$after" ] || [ "$before_data" != "$after_data" ]; then
		needs_restart=1
	fi

	if [ "$upgrade_rc" -ne 0 ]; then
		printf 'Failed to upgrade CrowdSec hub items\n' >&2
		return 1
	fi

	if [ "$parsers_rc" -ne 0 ]; then
		return 1
	fi

	if [ "${stop:-0}" -ne 0 ]; then
		return 1
	fi

	if [ "$needs_restart" -eq 1 ]; then
		if ! validate_crowdsec_config; then
			printf 'Skipping crowdsec restart because on-disk configuration validation failed\n' >&2
			return 1
		fi
		if [ "${stop:-0}" -ne 0 ]; then
			return 1
		fi
		printf 'CrowdSec hub changes validated, restarting crowdsec service\n'
		if ! supervisorctl restart crowdsec; then
			printf 'Failed to restart crowdsec service after hub upgrade\n' >&2
			return 1
		fi
		if ! wait_for_crowdsec_ready; then
			printf 'CrowdSec did not become ready after restart; retaining pending restart marker\n' >&2
			return 1
		fi
		if ! clear_restart_pending "$pending_file"; then
			return 1
		fi
	else
		# Clean no-op with no prior restart obligation: clear the pre-mutation marker.
		if [ "$prior_pending" -eq 0 ]; then
			if ! clear_restart_pending "$pending_file"; then
				return 1
			fi
		fi
		printf 'CrowdSec hub is already up to date, no reload needed\n'
	fi

	return 0
}

main() {
	local interval
	local last_run_file="${CROWDSEC_HUB_LAST_RUN_FILE:-$DEFAULT_CROWDSEC_HUB_LAST_RUN_FILE}"
	local start_now
	local next_sleep
	local sleep_pid=""

	if ! is_updater_allowed; then
		printf 'Periodic CrowdSec hub updater is disabled, exiting\n'
		return 0
	fi

	stop=0
	interval="$(resolve_hub_update_interval "${CROWDSEC_HUB_UPDATE_INTERVAL:-}")"
	start_now="$(date +%s)"
	next_sleep="$(compute_initial_sleep "$interval" "$last_run_file" "$start_now")"
	if [ ! -e "$last_run_file" ]; then
		# Seed the baseline timestamp on first boot so repeated reloads do not
		# keep postponing the first periodic hub update.
		record_last_run "$last_run_file" "$start_now" || true
	fi
	trap 'stop=1; if [ -n "$sleep_pid" ]; then kill -KILL "$sleep_pid" 2>/dev/null || true; fi' TERM INT

	printf 'Started periodic CrowdSec hub updater (interval: %ss, next run in: %ss)\n' "$interval" "$next_sleep"

	while [ "$stop" -eq 0 ]; do
		if [ "$next_sleep" != "0" ]; then
			sleep "$next_sleep" >/dev/null 2>&1 &
			sleep_pid="$!"
			if [ "$stop" -ne 0 ]; then
				kill -KILL "$sleep_pid" 2>/dev/null || true
			fi
			wait "$sleep_pid" 2>/dev/null || true
			sleep_pid=""
			if [ "$stop" -ne 0 ]; then
				break
			fi
		fi

		next_sleep="$interval"
		if run_hub_update; then
			record_last_run "$last_run_file" || true
		fi
	done

	printf 'Stopped periodic CrowdSec hub updater\n' || true
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
	main "$@"
fi
