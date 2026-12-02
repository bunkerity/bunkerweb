#!/bin/bash

# prerm and %preun run while the unit files and ExecStop wrappers still exist.
case "${1:-}" in
    remove|0) ;;
    *) exit 0 ;;
esac

# True when systemd has no unit to stop or disable: the unit file is absent (the two Celery workers on an
# upgrade from 1.6, a partial install), or it is masked and idle. A masked unit that still runs is stopped.
# Any other failure of `systemctl stop` is a real one and aborts the caller.
function unit_absent() {
    local state
    state=$(systemctl show --property=LoadState --value "$1" 2>/dev/null)
    case "$state" in
        not-found) return 0 ;;
        masked) systemctl is-active --quiet "$1" && return 1; return 0 ;;
    esac
    return 1
}

if command -v systemctl >/dev/null 2>&1; then
    # Data plane first, then the scheduler and its Celery workers, then the UI and the API they talk to.
    for service in bunkerweb bunkerweb-scheduler bunkerweb-worker bunkerweb-worker-heavy bunkerweb-ui bunkerweb-api; do
        unit_absent "$service" && continue
        if ! systemctl stop "$service"; then
            echo "❌ Could not stop $service; aborting removal." >&2
            exit 1
        fi
        if ! systemctl disable "$service"; then
            echo "❌ Could not disable $service; aborting removal." >&2
            exit 1
        fi
    done
fi
