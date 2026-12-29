#!/bin/bash

# Function to run a command and check its return code
function do_and_check_cmd() {
    output=$("$@" 2>&1)
    ret="$?"
    if [ $ret -ne 0 ] ; then
        echo "❌ Error from command : $*"
        echo "$output"
        exit $ret
    else
        echo "✔️ Success: $*"
        echo "$output"
    fi
    return 0
}

# Detect the broker (Redis/Valkey) systemd unit shipped by this distro. Names differ:
# Debian/Ubuntu → redis-server, Fedora/RHEL-10 → valkey, RHEL-8/9 → redis. Echoes the
# first installed unit name, or nothing if none is present.
function detect_broker_unit() {
    local unit
    # bunkerweb-broker first: the installer provisions a dedicated broker instance, and the
    # distro unit it would otherwise pick may be the WAF datastore — password-protected and
    # evicting, i.e. wrong for a job queue.
    for unit in bunkerweb-broker redis-server valkey redis; do
        if systemctl list-unit-files "${unit}.service" 2>/dev/null | grep -q "^${unit}.service"; then
            echo "$unit"
            return 0
        fi
    done
    return 1
}

# Enable + start the broker once when the worker will run. Best-effort: the worker's
# Celery client retries the broker connection on startup, so a transient failure here
# is not fatal to the install.
function enable_broker_now() {
    local broker_unit
    broker_unit="$(detect_broker_unit)"
    if [ -z "$broker_unit" ]; then
        echo "ℹ️ No Redis/Valkey broker unit found; the worker will retry once a broker is available."
        return 0
    fi
    echo "🚀 Enabling and starting the message broker (${broker_unit})..."
    systemctl enable --now "$broker_unit" || echo "ℹ️ Could not enable/start ${broker_unit}; the worker will retry when it is available."
    return 0
}

# The snapshot the pre-install hook published for this package transaction. It stops every unit
# before the old files go, so a unit that is down now may have been up before the upgrade.
transaction=/var/backups/bunkerweb/transaction

# Upgrade/fresh discriminators, and where the resolved install type is recorded. Both flags
# live under /var/backups/bunkerweb, which only root can enter: in the world-writable /var/tmp
# any local user could plant them (or a link to a root-owned path). The scheduler flag is written
# by the pre-install hook into the transaction, for an upgrade from 1.5.12 or older. Overridable
# so the unit tests can drive this script against a scratch tree instead of the real locations.
BW_UPGRADE_FLAG="${BW_UPGRADE_FLAG:-/var/backups/bunkerweb/upgrade-flow}"
BW_ENABLE_SCHEDULER_FLAG="${BW_ENABLE_SCHEDULER_FLAG:-$transaction/enable_scheduler}"
INSTALL_TYPE_MARKER="${INSTALL_TYPE_MARKER:-/usr/share/bunkerweb/INSTALL_TYPE}"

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

# True when the unit is running now or the pre-install hook recorded it as running.
function was_active() {
    systemctl is-active --quiet "$1" || { [ -f "$transaction/active" ] && grep -qxF "$1" "$transaction/active"; }
}

# True when this host actually runs the scheduler — enabled at boot, or currently up.
# The Celery worker and its broker are peers of the scheduler: a host that runs no
# scheduler runs neither. Used on the upgrade leg, where the invocation declares nothing.
function host_runs_scheduler() {
    systemctl is-enabled --quiet bunkerweb-scheduler 2>/dev/null && return 0
    was_active bunkerweb-scheduler && return 0
    return 1
}

# A bare `apt`/`dnf` upgrade re-runs this script with none of the installer's
# WORKER_MODE/MANAGER_MODE/SERVICE_* in its environment: dpkg/rpm do not persist them.
# Without this, a BunkerWeb-instance-only node would look standalone and get a broker plus
# a Celery worker enabled on it. Recover the install type a declared run recorded — the
# same six values the installer reads back in detect_install_type_from_state. Recorded in
# a variable of its own and never folded into the MANAGER_MODE/WORKER_MODE/SERVICE_* view:
# the marker is stale by construction (only a declared run rewrites it), and rewriting that
# view would arm the `disable --now` legs of every service section against it — an upgrade
# could then stop a data plane the operator added by hand after the last installer run.
function read_recorded_install_type() {
    RECOVERED_INSTALL_TYPE=""
    [ -r "$INSTALL_TYPE_MARKER" ] || return 0
    local marker
    marker="$(tr -d '[:space:]' < "$INSTALL_TYPE_MARKER" 2>/dev/null)"
    case "$marker" in
        full|manager|worker|scheduler|ui|api)
            RECOVERED_INSTALL_TYPE="$marker"
            echo "ℹ️ No topology declared this run; recorded install type is ${marker}."
            ;;
    esac
    return 0
}

# Does the scheduler's Celery worker (and therefore its broker) belong on this host, on a
# leg that declared no topology? The recorded install type decides whenever there is one;
# a legacy host predating the marker has none, so fall back to whether it runs a scheduler.
function upgrade_leg_runs_worker() {
    case "$RECOVERED_INSTALL_TYPE" in
        full|manager|scheduler) return 0 ;;
        worker|ui|api) return 1 ;;
    esac
    host_runs_scheduler
}

# Scheduler, its Celery worker and their broker, as one unit: the worker executes every
# job the scheduler dispatches, so the three are enabled, restarted and torn down
# together. Extracted so the unit tests can drive exactly this decision.
function manage_scheduler_and_worker() {
    # Enable scheduler if: (standalone mode OR manager-only mode) AND service not disabled
    if {
        # Standalone mode (no manager or worker specified)
        { [ -z "$MANAGER_MODE" ] && [ -z "$WORKER_MODE" ]; } ||
        # Manager-only mode (manager enabled, worker disabled)
        { [ "${MANAGER_MODE:-yes}" != "no" ] && [ "${WORKER_MODE:-no}" = "no" ]; }
    } && [ "$SERVICE_SCHEDULER" != "no" ]; then
        # The worker (Celery) executes every job the scheduler dispatches, so it is a peer of
        # the scheduler: enabled in the same topology, restarted/disabled on the same legs.
        # Fresh installation or explicit scheduler enablement
        if [[ -f "${BW_ENABLE_SCHEDULER_FLAG}" || ! -f "${BW_UPGRADE_FLAG}" ]]; then
            # The broker must be up before the worker; enable it first (best-effort).
            enable_broker_now

            echo "🚀 Enabling and starting the BunkerWeb Scheduler service..."
            do_and_check_cmd systemctl enable --now bunkerweb-scheduler

            echo "🚀 Enabling and starting the BunkerWeb Worker service..."
            do_and_check_cmd systemctl enable --now bunkerweb-worker
            do_and_check_cmd systemctl enable --now bunkerweb-worker-heavy

            # Clean up scheduler enablement flag if it exists
            if [ -f "${BW_ENABLE_SCHEDULER_FLAG}" ]; then
                echo "ℹ️ Removing scheduler enablement flag..."
                do_and_check_cmd rm -f "${BW_ENABLE_SCHEDULER_FLAG}"
            fi
        # Upgrade scenario
        else
            # Should this host gain the control plane's daemons? A bare `apt`/`dnf` upgrade
            # declares no topology and the mode view above defaults to standalone, so without
            # this a BunkerWeb-instance-only node (the 1.6 → 1.7 path, before the install-type
            # marker existed) gets a broker and the Celery worker enabled on it — including a
            # distro Redis the operator may have disabled on purpose, since detect_broker_unit
            # falls through to redis-server/valkey/redis. This gates *enabling* only; see below.
            local enable_new_units="yes"
            if [ "$TOPOLOGY_DECLARED" = "no" ] && ! upgrade_leg_runs_worker; then
                enable_new_units="no"
                echo "ℹ️ No topology declared and the recorded install type is ${RECOVERED_INSTALL_TYPE:-absent, with no scheduler on this host}; not enabling a broker or the BunkerWeb Worker service here."
            fi

            # Make sure the broker is available before (re)starting the worker.
            [ "$enable_new_units" = "yes" ] && enable_broker_now

            # Restart whatever is already running here — never gated. dpkg/rpm just replaced
            # the code under these units, and the scheduler runs its database migration at
            # startup; a unit that is up is a fact about this host, not a guess from a marker
            # that only a declared run ever rewrites.
            if was_active bunkerweb-scheduler; then
                echo "📋 Restarting the BunkerWeb Scheduler service after upgrade..."
                do_and_check_cmd systemctl restart bunkerweb-scheduler
            fi
            # The worker unit is new in this release: enable+start it where it belongs.
            # `enable --now` on a unit that is somehow already up only enables it — the start
            # is a no-op, not a restart — which is what this branch has always done; the elif
            # restarts an already-enabled, already-running one.
            local worker_unit
            for worker_unit in bunkerweb-worker bunkerweb-worker-heavy; do
                if [ "$worker_unit" = "bunkerweb-worker-heavy" ] && ! systemctl is-enabled --quiet "$worker_unit" 2>/dev/null && systemctl is-enabled --quiet bunkerweb-worker 2>/dev/null && was_active bunkerweb-worker; then
                    echo "🚀 Enabling and starting the BunkerWeb Heavy Worker service..."
                    do_and_check_cmd systemctl enable --now "$worker_unit"
                elif [ "$enable_new_units" = "yes" ] && ! systemctl is-enabled --quiet "$worker_unit" 2>/dev/null; then
                    echo "🚀 Enabling and starting the BunkerWeb Worker service..."
                    do_and_check_cmd systemctl enable --now "$worker_unit"
                elif was_active "$worker_unit"; then
                    echo "📋 Restarting the BunkerWeb Worker service after upgrade..."
                    do_and_check_cmd systemctl restart "$worker_unit"
                fi
            done
        fi
    # Disable scheduler if it shouldn't be running but is still active, or — only when the
    # topology was declared this run — enabled-but-stopped. An enabled-but-stopped scheduler
    # left over from a prior full install would otherwise make this worker look like a full
    # stack on the next upgrade; but on a bare upgrade we leave the operator's units alone.
    elif was_active bunkerweb-scheduler || { [ "$TOPOLOGY_DECLARED" = "yes" ] && systemctl is-enabled --quiet bunkerweb-scheduler 2>/dev/null; }; then
        echo "🛑 Disabling and stopping the BunkerWeb Scheduler service..."
        do_and_check_cmd systemctl disable --now bunkerweb-scheduler
        # Tear the worker down alongside the scheduler (same self-heal gating).
        for worker_unit in bunkerweb-worker bunkerweb-worker-heavy; do
            if was_active "$worker_unit" || { [ "$TOPOLOGY_DECLARED" = "yes" ] && systemctl is-enabled --quiet "$worker_unit" 2>/dev/null; }; then
                echo "🛑 Disabling and stopping the BunkerWeb Worker service..."
                do_and_check_cmd systemctl disable --now "$worker_unit"
            fi
        done
    else
        echo "ℹ️ BunkerWeb Scheduler service is not enabled in the current configuration."
        # Self-heal a leftover-enabled worker when the scheduler isn't running here either.
        for worker_unit in bunkerweb-worker bunkerweb-worker-heavy; do
            if was_active "$worker_unit" || { [ "$TOPOLOGY_DECLARED" = "yes" ] && systemctl is-enabled --quiet "$worker_unit" 2>/dev/null; }; then
                echo "🛑 Disabling and stopping the BunkerWeb Worker service..."
                do_and_check_cmd systemctl disable --now "$worker_unit"
            fi
        done
    fi
}

# The scheduler dispatches every job through the API → Celery broker → worker. A scheduler
# without a reachable API cannot run jobs (push-configs never generates NGINX config), so the
# API is enabled wherever the scheduler runs (standalone or manager-only). An operator can
# still opt out with SERVICE_API=no, and an explicit SERVICE_API=yes always wins (preserves the
# api-only topology where the scheduler is disabled). Mirrors the scheduler-enable mode gating.
# Extracted so the unit tests can drive exactly this decision.
function manage_api() {
    if [ "${SERVICE_API:-}" = "yes" ] || { {
        # Standalone mode (no manager or worker specified)
        { [ -z "$MANAGER_MODE" ] && [ -z "$WORKER_MODE" ]; } ||
        # Manager-only mode (manager enabled, worker disabled)
        { [ "${MANAGER_MODE:-yes}" != "no" ] && [ "${WORKER_MODE:-no}" = "no" ]; }
    } && [ "${SERVICE_SCHEDULER:-yes}" != "no" ] && [ "${SERVICE_API:-yes}" != "no" ]; }; then
        # Fresh installation or explicit API enablement
        if [ ! -f "${BW_UPGRADE_FLAG}" ]; then
            echo "🚀 Enabling and starting the BunkerWeb API service..."
            do_and_check_cmd systemctl enable --now bunkerweb-api
        # Upgrade: restart an API that is up, since dpkg/rpm just replaced the code under it
        elif was_active bunkerweb-api; then
            echo "📋 Restarting the BunkerWeb API service after upgrade..."
            do_and_check_cmd systemctl restart bunkerweb-api
        # The API was not part of 1.6.x installs: enable it where the scheduler runs, like the
        # worker units, or the new scheduler waits for GET /ping forever. A bare upgrade declares
        # nothing, so the host must really run a scheduler (upgrade_leg_runs_worker); an
        # enabled-but-stopped API is the operator's choice and stays as it is.
        elif ! systemctl is-enabled --quiet bunkerweb-api 2>/dev/null && { [ "${SERVICE_API:-}" = "yes" ] || upgrade_leg_runs_worker; }; then
            echo "🚀 Enabling and starting the BunkerWeb API service..."
            do_and_check_cmd systemctl enable --now bunkerweb-api
        fi
    elif was_active bunkerweb-api || { [ "$TOPOLOGY_DECLARED" = "yes" ] && systemctl is-enabled --quiet bunkerweb-api 2>/dev/null; }; then
        echo "🛑 Disabling and stopping the BunkerWeb API service..."
        do_and_check_cmd systemctl disable --now bunkerweb-api
    else
        echo "ℹ️ BunkerWeb API service is not enabled in the current configuration."
    fi
}

# Resolve this run's topology into the globals every service branch below reads.
function resolve_topology() {
    # Resolve whether the topology was DECLARED this run — either a fresh install or an
    # explicit mode/service signal from the installer. On a bare `apt upgrade` (no signal)
    # the operator's intent is unknown, so we mutate no persistent state: we neither
    # self-heal leftover-enabled units nor stamp an install-type marker, and let the
    # upgrade-time detector keep inferring. This is the single gate behind Part A (marker)
    # and the enabled-but-stopped leg of Part C (self-heal).
    FRESH_INSTALL="no"
    [ ! -f "${BW_UPGRADE_FLAG}" ] && FRESH_INSTALL="yes"
    RESOLVED_INSTALL_TYPE=""
    EXPLICIT_TOPOLOGY="no"
    if [ "${WORKER_MODE:-no}" = "yes" ] && [ "${MANAGER_MODE:-no}" != "yes" ]; then
        RESOLVED_INSTALL_TYPE="worker"; EXPLICIT_TOPOLOGY="yes"
    elif [ "${MANAGER_MODE:-no}" = "yes" ] && [ "${WORKER_MODE:-no}" != "yes" ]; then
        RESOLVED_INSTALL_TYPE="manager"; EXPLICIT_TOPOLOGY="yes"
    elif [ "${SERVICE_API:-no}" = "yes" ] && [ "${SERVICE_BUNKERWEB:-yes}" = "no" ] && [ "${SERVICE_SCHEDULER:-yes}" = "no" ] && [ "${SERVICE_UI:-yes}" = "no" ]; then
        RESOLVED_INSTALL_TYPE="api"; EXPLICIT_TOPOLOGY="yes"
    elif [ "${SERVICE_BUNKERWEB:-yes}" = "no" ] && [ "${SERVICE_SCHEDULER:-no}" = "yes" ] && [ "${SERVICE_UI:-yes}" = "no" ]; then
        RESOLVED_INSTALL_TYPE="scheduler"; EXPLICIT_TOPOLOGY="yes"
    elif [ "${SERVICE_BUNKERWEB:-yes}" = "no" ] && [ "${SERVICE_UI:-no}" = "yes" ] && [ "${SERVICE_SCHEDULER:-yes}" = "no" ]; then
        RESOLVED_INSTALL_TYPE="ui"; EXPLICIT_TOPOLOGY="yes"
    else
        RESOLVED_INSTALL_TYPE="full"
    fi
    TOPOLOGY_DECLARED="no"
    RECOVERED_INSTALL_TYPE=""
    { [ "$FRESH_INSTALL" = "yes" ] || [ "$EXPLICIT_TOPOLOGY" = "yes" ]; } && TOPOLOGY_DECLARED="yes"
    # Nothing declared → recover what the last declared run recorded. Runs after
    # TOPOLOGY_DECLARED so the marker is neither re-stamped nor re-read as a declaration.
    [ "$TOPOLOGY_DECLARED" = "no" ] && read_recorded_install_type
    return 0
}

# True unless the last API_URL of the files names another host.
function api_url_is_local() {
    local url host
    url=$(grep -hs '^API_URL=' "$@" | tail -n1 | cut -d= -f2- | tr -d "\"' \r")
    # The host alone, compared exactly: a prefix match would take 127.0.0.10 or localhost.example.org for this host.
    host=${url#*://}
    host=${host%%[/?#]*}
    host=${host##*@}
    case "$host" in
        \[*) host=${host#\[} host=${host%%]*} ;;
        *) host=${host%:*} ;;
    esac
    case "${host,,}" in
        "" | 127.0.0.1 | localhost | ::1) return 0 ;;
        *) return 1 ;;
    esac
}

# True where this host's scheduler talks to this host's API, so a generated token matches on both sides. An instance
# (worker) keeps an empty token, or the manager's calls would be refused; a UI-only or API-only host and a remote
# API_URL take the token of the other host.
function api_token_belongs_here() {
    # A token set for the scheduler only is the operator's to manage.
    grep -qs '^API_TOKEN=.' /etc/bunkerweb/scheduler.env && return 1
    api_url_is_local /etc/bunkerweb/variables.env /etc/bunkerweb/scheduler.env || return 1
    # The web UI sends the token of variables.env too, unless ui.env has its own.
    grep -qs '^API_TOKEN=.' /etc/bunkerweb/ui.env || api_url_is_local /etc/bunkerweb/variables.env /etc/bunkerweb/ui.env || return 1
    # A bare upgrade declares nothing: only a host that really runs a scheduler is repaired.
    if [ "$TOPOLOGY_DECLARED" = "no" ]; then
        upgrade_leg_runs_worker && host_runs_scheduler
        return
    fi
    case "$RESOLVED_INSTALL_TYPE" in
        manager | scheduler) return 0 ;;
        # No scheduler but BunkerWeb kept is an instance driven from elsewhere. With both off, the installer is
        # deferring the start of a full stack.
        full) [ "${SERVICE_SCHEDULER:-}" != "no" ] || [ "${SERVICE_BUNKERWEB:-}" = "no" ] ;;
        # A UI that runs beside its own API shares the token with it.
        ui) [ "${SERVICE_API:-}" = "yes" ] ;;
        *) return 1 ;;
    esac
}

# api.env describes the API of this host's scheduler: not under --no-api (the API is elsewhere) nor on a UI host.
function api_env_applies_here() {
    [ "${SERVICE_API:-}" != "no" ] && [ "$RESOLVED_INSTALL_TYPE" != "ui" ] && api_token_belongs_here
}

# A listen setting as the API reads it: api.env is exported after variables.env, the last line wins.
function api_env_value() {
    bw_as_nginx grep -hs "^$1=" /etc/bunkerweb/variables.env /etc/bunkerweb/api.env | tail -n1 | cut -d= -f2-
}

# The URL the scheduler and the web UI must dial for a custom API listener. Nothing for the default 127.0.0.1:8888,
# nor for a TLS listener: they would need its certificate too.
function api_env_url() {
    local tls host port url
    tls=$(api_env_value API_SSL_ENABLED)
    tls=${tls:-$(api_env_value SSL_ENABLED)}
    case "${tls,,}" in 1 | true | yes | on) return 0 ;; esac
    host=$(api_env_value API_LISTEN_ADDR)
    host=${host:-$(api_env_value LISTEN_ADDR)}
    port=$(api_env_value API_LISTEN_PORT)
    port=${port:-$(api_env_value LISTEN_PORT)}
    case "$host" in
        "" | 0.0.0.0) host=127.0.0.1 ;;
        ::) host="[::1]" ;;
        \[*) ;;
        *:*) host="[$host]" ;;
    esac
    url="http://$host:${port:-8888}"
    [[ "$url" != http://127.0.0.1:8888 && "$url" =~ ^http://(\[[0-9A-Fa-f:]+\]|[A-Za-z0-9.-]+):[0-9]+$ ]] || return 0
    echo "$url"
}

# Resolve the single API_TOKEN shared by the scheduler and the API. The scheduler sends
# `Authorization: Bearer $API_TOKEN`; the API guard rejects an empty or mismatched token. Both units read
# /etc/bunkerweb/variables.env. Precedence: a token already in that file, then the one of api.env (1.6 read it from
# there alone) where api.env applies, then the operator's env API_TOKEN, then a generated one. An empty or missing line
# is filled, and a missing file is created before start.sh writes its tokenless dummy. BW_API_TOKEN is reused in the
# wizard's default variables.env, which overwrites the file.
function provision_api_token() {
    local env_file=/etc/bunkerweb/variables.env current="" content api_token="" api_url=""
    if [ -f "$env_file" ]; then
        # The last line wins, as in export_env_file
        current=$(sed -n 's/^API_TOKEN=//p' "$env_file" | tail -n1) || { echo "❌ Could not read $env_file" >&2; exit 1; }
    fi
    BW_API_TOKEN="${current:-${API_TOKEN:-}}"
    export BW_API_TOKEN
    if [ -f /etc/bunkerweb/api.env ]; then
        # Quotes are part of the value, as in export_env_file. Read as nginx, like variables.env below: the value is
        # copied into a file nginx can read.
        api_token=$(bw_as_nginx sed -n 's/^API_TOKEN=//p' /etc/bunkerweb/api.env | tail -n1) || {
            bw_fs_warn "could not read /etc/bunkerweb/api.env: set the same API_TOKEN in it and in $env_file"
            return 0
        }
    fi
    if api_env_applies_here && ! grep -qs '^API_URL=.' "$env_file" /etc/bunkerweb/scheduler.env; then
        api_url=$(api_env_url)
    fi
    if [ -n "$current" ]; then
        if [ -n "$api_token" ] && [ "$api_token" != "$current" ] && api_env_applies_here; then
            bw_fs_warn "API_TOKEN differs between $env_file and /etc/bunkerweb/api.env: they must be equal, or the API refuses the scheduler and the web UI"
        fi
        if [ -n "$api_url" ]; then
            bw_fs_warn "the API of this host listens on a custom address: set API_URL=$api_url in $env_file, or the scheduler and the web UI do not reach it"
        fi
        return 0
    fi
    if [ -n "$api_token" ] && api_env_applies_here; then
        BW_API_TOKEN="$api_token"
    elif [ -z "$BW_API_TOKEN" ]; then
        # Never a generated token beside the one of api.env: the API reads that one.
        [ -z "$api_token" ] && api_token_belongs_here || return 0
        BW_API_TOKEN="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
    fi

    # /etc/bunkerweb is nginx's: a link left in place of the file would take the write (and the chown) to its target,
    # and an administrator's link is theirs to maintain. The regular file is rebuilt in a root-only directory and renamed.
    if [ -L "$env_file" ]; then
        bw_fs_warn "$env_file is a symbolic link: add API_TOKEN${api_token:+ (the one of /etc/bunkerweb/api.env)}${api_url:+ and API_URL=$api_url} to its target yourself"
        return 0
    fi
    echo "🔑 Provisioning a shared API_TOKEN for the scheduler and API..."
    if [ -f "$env_file" ]; then
        # Read as nginx: a link swapped in after the test above can then only show what nginx could read anyway.
        content=$(bw_as_nginx cat "$env_file") || { echo "❌ Could not read $env_file" >&2; exit 1; }
        content=$(sed '/^API_TOKEN=/d' <<< "$content")
    else
        # The dummy file of start.sh, which leaves an existing file alone
        content='# remove IS_LOADING=yes when your config is ready
IS_LOADING=yes
SERVER_NAME=
DNS_RESOLVERS=86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1
HTTP_PORT=80
HTTPS_PORT=443
API_LISTEN_IP=127.0.0.1
KEEP_CONFIG_ON_RESTART=yes'
    fi
    content+=$'\n'"API_TOKEN=$BW_API_TOKEN"
    if [ -n "$api_url" ]; then
        content+=$'\n'"API_URL=$api_url"
        [[ "$api_url" =~ //(127\.|\[::1\]|localhost) ]] || bw_fs_warn "the API must allow this host's own address: check WHITELIST_IPS in /etc/bunkerweb/api.env ($api_url)"
    fi
    # do_and_check_cmd's exit only leaves the pipeline's subshell: the status is checked here (pipefail is on).
    printf '%s\n' "$content" | do_and_check_cmd bw_write_file "$env_file" 660 root:nginx || exit 1
}

# The unit tests source this script to drive the functions above against a fake
# systemctl; nothing below it is safe to run outside a real package install.
[ -n "${BW_POSTINSTALL_LIB_ONLY:-}" ] && return 0

set -o pipefail

# Root-side helpers for the paths nginx owns (symlink-safe create, copy and directory handling)
# shellcheck disable=SC1091
source /usr/share/bunkerweb/scripts/safe-fs.sh || exit 1

# Decompress deps directory with pigz for fastest decompression
echo "Decompressing deps directory with pigz..."
cd /usr/share/bunkerweb || exit 1
if [ -f "deps.tar.gz" ]; then
    # Extract beside the live tree and swap only a complete result: a failed extraction keeps the
    # previous dependencies and the archive.
    deps_stage=$(mktemp -d /usr/share/bunkerweb/.deps.XXXXXX) || exit 1
    # Use pigz if available, fallback to gzip
    if command -v pigz >/dev/null 2>&1; then
        do_and_check_cmd tar --use-compress-program="pigz -d -p$(nproc)" -xf deps.tar.gz -C "$deps_stage"
    else
        do_and_check_cmd tar -xzf deps.tar.gz -C "$deps_stage"
    fi
    [ -d "$deps_stage/deps" ] || { echo "❌ Dependency archive has no deps directory" >&2; exit 1; }
    if [ -d deps ]; then
        do_and_check_cmd mv deps "$deps_stage/previous"
    fi
    if ! mv "$deps_stage/deps" deps; then
        [ ! -d "$deps_stage/previous" ] || mv "$deps_stage/previous" deps
        exit 1
    fi
    do_and_check_cmd rm -rf "$deps_stage"
    do_and_check_cmd rm -f deps.tar.gz
    echo "Decompression completed successfully"
else
    echo "No compressed deps directory found, skipping decompression"
fi

# Give all the permissions to the nginx user
echo "Setting ownership for all necessary directories to nginx user and group..."
do_and_check_cmd chown -R root:nginx /usr/share/bunkerweb
# A path that is a symbolic link is skipped: a recursive chown on a link changes the link itself, and the wrappers accept
# a link (an administrator moving the data elsewhere) only while it belongs to root. The target is the administrator's
# layout: it is not re-owned here (1.6.19 did not either), the wrappers only check that nginx owns it.
mapfile -t nginx_chown_paths < <(bw_not_links /var/cache/bunkerweb /var/lib/bunkerweb /etc/bunkerweb /var/tmp/bunkerweb /var/run/bunkerweb /var/log/bunkerweb)
# bw_chown_tree (not chown -R) also skips a file with several hard links: nginx can hard-link a file it can read into these
# directories, and chown -R would hand that file's inode to nginx.
for nginx_chown_path in "${nginx_chown_paths[@]}"; do
    do_and_check_cmd bw_chown_tree nginx:nginx "$nginx_chown_path"
done

# The modes below are set as nginx (bw_nginx_chmod): chown -R above made nginx the owner of everything it names, and
# nginx can swap any of these entries for a link between a check and a chmod. A chmod run with nginx's own credentials
# can only reach files nginx could already chmod, so the swap gains it nothing, with no check left to race.

bw_nginx_chmod 755 /var/log/bunkerweb
# Tighten active logs and archives in place, preserving narrower administrator modes.
bw_as_nginx find /var/log/bunkerweb -type f -exec chmod u-x,g-wx,o-rwx {} + || bw_fs_warn "could not tighten every log mode"
bw_nginx_chmod 770 /var/cache/bunkerweb /var/tmp/bunkerweb /var/run/bunkerweb
# Ensure temp dir enforces group inheritance and no access for others
bw_nginx_chmod 2770 /var/tmp/bunkerweb
# Packaged code, db/alembic included, stays read-only: the migrations run as root.
do_and_check_cmd chmod 550 -R /usr/share/bunkerweb/
find . \( -path './api' -o -path './scheduler' -o -path './worker' -o -path './ui' -o -path './cli' -o -path './lua' -o -path './core' -o -path './db' -o -path './gen' -o -path './utils' -o -path './helpers' -o -path './scripts' -o -path './deps' \) -prune -o -type f -print0 | xargs -0 -r -P "$(nproc)" -n 1024 chmod 440 || exit 1
find api/ scheduler/ worker/ ui/ cli/ lua/ core/ db/ gen/ utils/ helpers/ scripts/ deps/ -type f ! -path 'deps/python/bin/*' ! -name '*.lua' ! -name '*.py' ! -name '*.pyc' ! -name '*.sh' ! -name '*.so' -print0 | xargs -0 -r -P "$(nproc)" -n 1024 chmod 440 || exit 1

# The 0644 backups pre-fix versions left in the world-writable /var/tmp are not chmod'ed in place, which would follow a
# link planted under their name: the loop at the end moves them into the root-only backup directory first.

# Restore only the snapshot published by this transaction's pre-install hook.
UPGRADE=no
if [ -f "$transaction/upgrade" ]; then
    UPGRADE=$(cat "$transaction/upgrade") || exit 1
    case "$UPGRADE" in
        yes|no) ;;
        *) echo "❌ Invalid upgrade transaction state" >&2; exit 1 ;;
    esac
elif [ "${1:-}" = configure ] && [ -n "${2:-}" ]; then
    UPGRADE=yes
fi
# Older versions kept these two markers in the world-writable /var/tmp, where any local user could plant them (or a
# link to a root-owned path): a leftover is only removed (unlink never follows) and never consulted.
do_and_check_cmd rm -f /var/tmp/bunkerweb_upgrade /var/tmp/bunkerweb_enable_scheduler
if [ "$UPGRADE" = yes ]; then
    # The flag sits in a directory only root can enter (see BW_UPGRADE_FLAG).
    do_and_check_cmd mkdir -p "$(dirname "${BW_UPGRADE_FLAG}")"
    do_and_check_cmd touch "${BW_UPGRADE_FLAG}"
else
    do_and_check_cmd rm -f "${BW_UPGRADE_FLAG}"
fi

# Replace a live file with its snapshot; a failed step fails the install and leaves the snapshot alone.
function migrate_file() {
    local old_path="$1"
    local new_path="$2"

    if [ -f "$old_path" ]; then
        # Staged in a root-only directory next to the target's directory, then renamed over the target: nothing nginx
        # can plant in its own directory is opened or chowned by root.
        do_and_check_cmd bw_copy_file "$old_path" "$new_path" 660 root:nginx
        if [ "$new_path" = /var/lib/bunkerweb/db.sqlite3 ]; then
            do_and_check_cmd rm -f "${new_path}-wal" "${new_path}-shm" "${new_path}-journal"
        fi
    fi
}

if [ "$UPGRADE" = yes ] && [ -f "$transaction/upgrade" ] && [ ! -f "$transaction/restored" ]; then
    for service in bunkerweb bunkerweb-scheduler bunkerweb-worker bunkerweb-worker-heavy bunkerweb-ui bunkerweb-api; do
        unit_absent "$service" && continue
        do_and_check_cmd systemctl stop "$service"
    done
    if [ -f "$transaction/db.sqlite3" ]; then
        check=$(sqlite3 -batch -bail -readonly "$transaction/db.sqlite3" 'PRAGMA quick_check;') || exit 1
        [ "$check" = ok ] || { echo "❌ Invalid SQLite upgrade snapshot: $check" >&2; exit 1; }
    fi
    for name in variables.env scheduler.env worker.env ui.env api.env api.yml; do
        migrate_file "$transaction/$name" "/etc/bunkerweb/$name"
    done
    migrate_file "$transaction/db.sqlite3" /var/lib/bunkerweb/db.sqlite3
    # A failed service restart may be retried after services have already written new data.
    do_and_check_cmd touch "$transaction/restored"
fi

# Snapshot restoration and service enablement have different reinstall policies: a reinstall restores the
# data above, then starts the services like a fresh installation instead of leaving them stopped.
if [ -f "$transaction/reinstall" ]; then
    do_and_check_cmd rm -f "${BW_UPGRADE_FLAG}"
fi

# Create /var/www/html if needed
if [ ! -d /var/www/html ] ; then
    echo "Creating /var/www/html directory ..."
    do_and_check_cmd mkdir -p /var/www/html
    do_and_check_cmd chmod 750 /var/www/html
    do_and_check_cmd chown root:nginx /var/www/html
else
    echo "/var/www/html directory already exists, skipping copy..."
fi

# The token is provisioned before any unit is started or restarted: they read it when they start.
resolve_topology
provision_api_token

do_and_check_cmd systemctl daemon-reload

# Always stop and disable nginx service
echo "🛑 Stopping and disabling the nginx service..."
do_and_check_cmd systemctl disable --now nginx

# Manage the BunkerWeb service
echo "Configuring BunkerWeb service..."

# Determine if BunkerWeb should be enabled based on modes
# Logic: enable if (standalone mode) OR (worker mode only) AND service not disabled
if {
    # Standalone mode (no manager or worker specified)
    { [ -z "$MANAGER_MODE" ] && [ -z "$WORKER_MODE" ]; } ||
    # Worker mode only (manager disabled or unset, worker enabled)
    { [ -z "$MANAGER_MODE" ] || [ "${MANAGER_MODE:-yes}" = "no" ] && [ "${WORKER_MODE:-no}" != "no" ]; }
} && [ "$SERVICE_BUNKERWEB" != "no" ]; then
    # Upgrade scenario
    if [ -f "${BW_UPGRADE_FLAG}" ]; then
        if was_active bunkerweb; then
            echo "📋 Reloading the BunkerWeb service after upgrade..."
            do_and_check_cmd systemctl restart bunkerweb
        fi
    # Fresh installation scenario
    else
        echo "🚀 Enabling and starting the BunkerWeb service..."
        do_and_check_cmd systemctl enable --now bunkerweb
    fi
# Disable BunkerWeb if it shouldn't be running but is still active, or — only when the
# topology was declared this run — enabled-but-stopped. Clearing leftovers keeps the
# host's systemd state consistent with its real topology so upgrade-time detection
# stays correct; we never touch enabled-but-stopped units on a bare upgrade.
elif was_active bunkerweb || { [ "$TOPOLOGY_DECLARED" = "yes" ] && systemctl is-enabled --quiet bunkerweb 2>/dev/null; }; then
    echo "🛑 Disabling and stopping the BunkerWeb service..."
    do_and_check_cmd systemctl disable --now bunkerweb
else
    echo "ℹ️ BunkerWeb service is not enabled in the current configuration."
fi

# Manage the BunkerWeb Scheduler service
echo "Configuring BunkerWeb Scheduler service..."
manage_scheduler_and_worker

# Manage the BunkerWeb UI service
echo "Configuring BunkerWeb UI service..."

# Determine if BunkerWeb UI should be enabled based on modes
# Logic: Enable UI if (standalone mode OR manager-only mode) AND UI service not disabled
if {
    # Standalone mode (no manager or worker specified)
    { [ -z "$MANAGER_MODE" ] && [ -z "$WORKER_MODE" ]; } ||
    # Manager-only mode (manager enabled, worker disabled)
    { [ "${MANAGER_MODE:-yes}" != "no" ] && [ "${WORKER_MODE:-no}" = "no" ]; }
} && [ "$SERVICE_UI" != "no" ]; then
    # Fresh installation or explicit UI enablement
    if [ ! -f "${BW_UPGRADE_FLAG}" ]; then
        if [ "${UI_WIZARD:-yes}" != "no" ]; then
            echo "🧙 Setting up BunkerWeb UI with wizard..."

            # Create default configuration for new installations
            if [ ! -f /etc/bunkerweb/variables.env ] || grep -q "IS_LOADING=yes" /etc/bunkerweb/variables.env; then
                # /etc/bunkerweb is nginx's: the file is built in a root-only directory and renamed into place
                # (root:nginx 660), so a link planted there is replaced, never written through.
                do_and_check_cmd bw_write_file /etc/bunkerweb/variables.env 660 root:nginx << EOF
DNS_RESOLVERS=86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1
HTTP_PORT=80
HTTPS_PORT=443
API_LISTEN_IP=127.0.0.1
MULTISITE=yes
UI_HOST=http://127.0.0.1:7000
SERVER_NAME=
API_TOKEN=${BW_API_TOKEN}
EOF
            fi

            # The scheduler and worker were enabled before this default variables.env (which
            # carries the shared API_TOKEN) existed; restart them so they re-read it and stop
            # looping on 401 / "Database is not initialized".
            for _bw_svc in bunkerweb-scheduler bunkerweb-worker bunkerweb-worker-heavy; do
                if systemctl is-enabled --quiet "$_bw_svc" 2>/dev/null; then
                    do_and_check_cmd systemctl restart "$_bw_svc"
                fi
            done

            # Create empty UI environment file if it doesn't exist
            do_and_check_cmd bw_create_file /etc/bunkerweb/ui.env 660 root:nginx < /dev/null

            echo "🚀 Enabling and starting the BunkerWeb UI service..."
            do_and_check_cmd systemctl enable --now bunkerweb-ui

            echo "🧙 The setup wizard has been activated automatically."
            echo "📝 Please complete the initial configuration at: https://your-ip-address-or-fqdn/setup"
            echo ""
            echo "⚠️  Note: Make sure that your firewall settings allow access to this URL."
            echo ""
        elif [ "$SERVICE_UI" = "yes" ]; then
            echo "🚀 Enabling and starting the BunkerWeb UI service..."
            do_and_check_cmd systemctl enable --now bunkerweb-ui
        else
            echo "ℹ️ BunkerWeb UI service is not enabled in the current configuration."
        fi
    # Upgrade scenario
    else
        # Restart the UI service only if it's already running
        if was_active bunkerweb-ui; then
            echo "📋 Restarting the BunkerWeb UI service after upgrade..."
            do_and_check_cmd systemctl restart bunkerweb-ui
        fi
    fi
# Disable UI if it shouldn't be running but is still active, or — only when the topology
# was declared this run — enabled-but-stopped.
elif was_active bunkerweb-ui || { [ "$TOPOLOGY_DECLARED" = "yes" ] && systemctl is-enabled --quiet bunkerweb-ui 2>/dev/null; }; then
    echo "🛑 Disabling and stopping the BunkerWeb UI service..."
    do_and_check_cmd systemctl disable --now bunkerweb-ui
else
    echo "ℹ️ BunkerWeb UI service is not enabled in the current configuration."
fi

# Manage the BunkerWeb API service
echo "Configuring BunkerWeb API service..."
manage_api

# Record the resolved install type so future upgrades detect it deterministically
# instead of inferring from systemd unit state. Only written when the topology was
# declared this run (fresh install, or explicit mode/service signal) — a bare
# `apt upgrade` carries no intent, so we must NOT stamp the standalone "full" default
# onto a legacy worker/scheduler/ui/api host and have it override inference forever.
if [ "$TOPOLOGY_DECLARED" = "yes" ] && [ -n "$RESOLVED_INSTALL_TYPE" ]; then
    echo "$RESOLVED_INSTALL_TYPE" > "$INSTALL_TYPE_MARKER" 2>/dev/null \
        && chmod 0644 "$INSTALL_TYPE_MARKER" 2>/dev/null \
        || echo "ℹ️ Note: could not persist install-type marker at $INSTALL_TYPE_MARKER"
fi

# Old postrm/%postun may have written flat snapshots after pre-install. Keep them for
# recovery, but never let them become the next transaction's restore source.
backup_dir=/var/backups/bunkerweb
do_and_check_cmd mkdir -p "$backup_dir"
do_and_check_cmd chmod 0700 "$backup_dir"
completed=$(mktemp -d "$backup_dir/completed.XXXXXX") || exit 1
for name in variables.env scheduler.env worker.env ui.env api.env api.yml db.sqlite3; do
    for legacy in "$backup_dir/$name" "/var/tmp/$name"; do
        if [ -f "$legacy" ] || [ -L "$legacy" ]; then
            # Keep current and /var/tmp snapshots distinct when both exist.
            if [ "$legacy" = "$backup_dir/$name" ]; then
                kept="$completed/$name"
            else
                kept="$completed/legacy-$name"
            fi
            # Move first, change the mode after: rename acts on the entry itself, so whatever replaced a /var/tmp file
            # in the meantime is moved, never followed. The mode is then set inside the root-only directory.
            do_and_check_cmd mv -T -- "$legacy" "$kept"
            if [ -L "$kept" ] || [ ! -f "$kept" ]; then
                do_and_check_cmd rm -rf -- "$kept"
            else
                do_and_check_cmd chmod 0600 "$kept"
            fi
        fi
    done
done
if [ -d "$transaction" ]; then
    do_and_check_cmd mv "$transaction" "$completed/transaction"
fi

if [ "$UPGRADE" = yes ]; then
    do_and_check_cmd rm -f "${BW_UPGRADE_FLAG}"
    echo "BunkerWeb has been successfully upgraded! 🎉"
else
    echo "BunkerWeb has been successfully installed! 🎉"
fi

echo ""
echo "For more information on BunkerWeb, visit:"
echo "  * Official website: https://www.bunkerweb.io"
echo "  * Documentation: https://docs.bunkerweb.io"
echo "  * Community Support: https://discord.bunkerity.com"
echo "  * Commercial Support: https://panel.bunkerweb.io/store/support"
echo "🛡 Thank you for using BunkerWeb!"

# Detect if OS is RHEL-based for warning
RHEL_OS=""
if [ -f /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    DISTRO_ID=$(echo "$ID" | tr '[:upper:]' '[:lower:]')
    case "$DISTRO_ID" in
        rhel|centos|fedora|rocky|almalinux|redhat)
            RHEL_OS=1
            ;;
    esac
elif [ -f /etc/redhat-release ]; then
    RHEL_OS=1
fi

if [ "$RHEL_OS" = "1" ]; then
cat << EOF
⚠️  WARNING for RHEL users:
If you plan on using an external database (MariaDB, MySQL, or PostgreSQL), you must install the appropriate client package (e.g., mariadb, mysql, or postgresql client) on your system for the BunkerWeb Scheduler to connect properly.
EOF
fi
