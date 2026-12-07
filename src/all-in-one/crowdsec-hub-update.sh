#!/bin/bash
#
# Periodic CrowdSec hub updater for the BunkerWeb all-in-one image.
#
# Runs `cscli hub update` followed by `cscli hub upgrade` on a configurable
# interval (CROWDSEC_HUB_UPDATE_INTERVAL, default 86400 seconds), reapplies
# CROWDSEC_DISABLE_PARSERS, and restarts only the supervised `crowdsec` process
# when hub items or hub data files changed (retaining pending restarts across
# cycles until a restart succeeds). Designed to run as `nginx` under supervisord
# via service-log-wrapper.sh.

DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL=86400
DEFAULT_CROWDSEC_HUB_PENDING_RESTART_FILE="/var/tmp/bunkerweb/crowdsec-hub-restart-pending"
DEFAULT_CROWDSEC_DATA_DIR="/var/lib/crowdsec/data"

resolve_hub_update_interval() {
	local raw="${1:-}"
	if [ -z "$raw" ]; then
		printf '%s\n' "$DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL"
		return 0
	fi
	if [[ "$raw" =~ ^[1-9][0-9]*$ ]]; then
		printf '%s\n' "$raw"
		return 0
	fi
	printf 'Invalid CROWDSEC_HUB_UPDATE_INTERVAL=%s, falling back to %s seconds\n' "$raw" "$DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL" >&2
	printf '%s\n' "$DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL"
}

mark_restart_pending() {
	local pending_file="$1"
	mkdir -p -- "$(dirname "$pending_file")" 2>/dev/null || true
	: > "$pending_file"
}

clear_restart_pending() {
	local pending_file="$1"
	rm -f -- "$pending_file"
}

fingerprint_data_files() {
	local data_dir="${CROWDSEC_DATA_DIR:-$DEFAULT_CROWDSEC_DATA_DIR}"
	local -a files=()
	local file

	[ -d "$data_dir" ] || return 0
	[ -r "$data_dir" ] || return 1

	while IFS= read -r -d '' file; do
		files+=("$file")
	done < <(
		find "$data_dir" -maxdepth 1 -type f \
			! -name 'crowdsec.db' \
			! -name 'crowdsec.db-*' \
			! -name '*.sqlite*' \
			-print0 | LC_ALL=C sort -z
	)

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

	parsers_list="$(cscli parsers list -o raw 2>/dev/null || true)"
	IFS=' ' read -ra parsers <<< "$disabled"
	for parser in "${parsers[@]}"; do
		[ -n "$parser" ] || continue
		if [ -n "$parsers_list" ] && ! printf '%s\n' "$parsers_list" | awk -F, -v p="$parser" '$1 == p { found=1 } END { exit !found }'; then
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

run_hub_update() {
	local pending_file="${CROWDSEC_HUB_PENDING_RESTART_FILE:-$DEFAULT_CROWDSEC_HUB_PENDING_RESTART_FILE}"
	local before
	local after
	local before_data
	local after_data
	local upgrade_out=""
	local upgrade_rc=0
	local parsers_rc=0
	local needs_restart=0

	if [ -f "$pending_file" ]; then
		needs_restart=1
	fi

	if ! cscli hub update; then
		printf 'Failed to update CrowdSec hub index\n' >&2
		if [ "$needs_restart" -eq 1 ]; then
			printf 'Retrying pending crowdsec restart after hub update failure\n'
			if ! reapply_disabled_parsers; then
				printf 'Skipping pending crowdsec restart until excluded parsers can be removed\n' >&2
			elif supervisorctl restart crowdsec; then
				clear_restart_pending "$pending_file"
			else
				printf 'Failed to restart crowdsec service\n' >&2
			fi
		fi
		return 1
	fi

	if ! before="$(cscli hub list -o raw)"; then
		printf 'Failed to read CrowdSec hub state before upgrade\n' >&2
		return 1
	fi

	if ! before_data="$(fingerprint_data_files)"; then
		printf 'Failed to fingerprint CrowdSec data files before upgrade\n' >&2
		return 1
	fi

	upgrade_out="$(cscli hub upgrade 2>&1)" || upgrade_rc=$?
	if [ -n "$upgrade_out" ]; then
		printf '%s\n' "$upgrade_out"
	fi

	if ! reapply_disabled_parsers; then
		parsers_rc=1
	fi

	if ! after="$(cscli hub list -o raw)"; then
		printf 'Failed to read CrowdSec hub state after upgrade\n' >&2
		mark_restart_pending "$pending_file"
		return 1
	fi

	if ! after_data="$(fingerprint_data_files)"; then
		printf 'Failed to fingerprint CrowdSec data files after upgrade\n' >&2
		mark_restart_pending "$pending_file"
		return 1
	fi

	if [ "$before" != "$after" ] || [ "$before_data" != "$after_data" ]; then
		needs_restart=1
		mark_restart_pending "$pending_file"
	fi

	if [ "$upgrade_rc" -ne 0 ]; then
		printf 'Failed to upgrade CrowdSec hub items\n' >&2
		return 1
	fi

	if [ "$parsers_rc" -ne 0 ]; then
		return 1
	fi

	if [ "$needs_restart" -eq 1 ]; then
		mark_restart_pending "$pending_file"
		printf 'CrowdSec hub changes pending, restarting crowdsec service\n'
		if ! supervisorctl restart crowdsec; then
			printf 'Failed to restart crowdsec service after hub upgrade\n' >&2
			return 1
		fi
		clear_restart_pending "$pending_file"
	else
		printf 'CrowdSec hub is already up to date, no reload needed\n'
	fi

	return 0
}

main() {
	local interval
	local stop=0
	local sleep_pid=""

	interval="$(resolve_hub_update_interval "${CROWDSEC_HUB_UPDATE_INTERVAL:-}")"
	trap 'stop=1; if [ -n "$sleep_pid" ]; then kill -KILL "$sleep_pid" 2>/dev/null || true; fi' TERM INT

	printf 'Started periodic CrowdSec hub updater (interval: %ss)\n' "$interval"

	# entrypoint.sh already runs cscli hub update + collection upgrades on startup,
	# so wait one full interval before the first periodic check.
	while [ "$stop" -eq 0 ]; do
		sleep "$interval" >/dev/null 2>&1 &
		sleep_pid="$!"
		if [ "$stop" -ne 0 ]; then
			kill -KILL "$sleep_pid" 2>/dev/null || true
		fi
		wait "$sleep_pid" 2>/dev/null || true
		sleep_pid=""
		if [ "$stop" -ne 0 ]; then
			break
		fi
		run_hub_update || true
	done

	printf 'Stopped periodic CrowdSec hub updater\n'
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
	main "$@"
fi
