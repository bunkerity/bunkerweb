#!/bin/bash
#
# Periodic CrowdSec hub updater for the BunkerWeb all-in-one image.
#
# Runs `cscli hub update` followed by `cscli hub upgrade` on a configurable
# interval (CROWDSEC_HUB_UPDATE_INTERVAL, default 86400 seconds) and restarts
# only the supervised `crowdsec` process when installed hub items actually
# changed. Designed to run as `nginx` under supervisord via service-log-wrapper.sh.

DEFAULT_CROWDSEC_HUB_UPDATE_INTERVAL=86400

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

run_hub_update() {
	local before
	local after

	if ! cscli hub update; then
		printf 'Failed to update CrowdSec hub index\n' >&2
		return 1
	fi

	if ! before="$(cscli hub list -o raw)"; then
		printf 'Failed to read CrowdSec hub state before upgrade\n' >&2
		return 1
	fi

	if ! cscli hub upgrade; then
		printf 'Failed to upgrade CrowdSec hub items\n' >&2
		return 1
	fi

	if ! after="$(cscli hub list -o raw)"; then
		printf 'Failed to read CrowdSec hub state after upgrade\n' >&2
		return 1
	fi

	if [ "$before" != "$after" ]; then
		printf 'CrowdSec hub items upgraded, restarting crowdsec service\n'
		if ! supervisorctl restart crowdsec; then
			printf 'Failed to restart crowdsec service after hub upgrade\n' >&2
			return 1
		fi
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
	trap 'stop=1; if [ -n "$sleep_pid" ]; then kill "$sleep_pid" 2>/dev/null || true; fi' TERM INT

	printf 'Started periodic CrowdSec hub updater (interval: %ss)\n' "$interval"

	# entrypoint.sh already runs cscli hub update + collection upgrades on startup,
	# so wait one full interval before the first periodic check.
	while [ "$stop" -eq 0 ]; do
		sleep "$interval" &
		sleep_pid="$!"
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
