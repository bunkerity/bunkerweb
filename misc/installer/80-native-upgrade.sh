# Resolve the existing install type during an upgrade. Operator's --type CLI override always wins.
# Source of truth, in order:
#   1. The persistent marker /usr/share/bunkerweb/INSTALL_TYPE written by the package
#      postinstall of fixed builds — authoritative, invocation-agnostic.
#   2. Inference from systemd unit state, for legacy hosts that predate the marker.
# Inference rules (see _classify_install for the exact, liveness-aware matrix):
#   bunkerweb + scheduler [+ ui]   → full
#   scheduler + ui (no bunkerweb)  → manager
#   bunkerweb only                 → worker
#   scheduler only                 → scheduler
#   ui only                        → ui
#   api only                       → api
# Falls back to empty (treated as full) on ambiguous state.
_INSTALL_TYPE_MARKER="/usr/share/bunkerweb/INSTALL_TYPE"
detect_install_type_from_state() {
    # Authoritative marker (fixed builds). Legacy hosts won't have it → infer below.
    if [ -f "$_INSTALL_TYPE_MARKER" ]; then
        local _marker
        _marker=$(tr -d '[:space:]' < "$_INSTALL_TYPE_MARKER" 2>/dev/null || echo "")
        case "$_marker" in
            full|manager|worker|scheduler|ui|api)
                _DETECTED_INSTALL_TYPE="$_marker"; return 0 ;;
        esac
    fi

    local _bw _sch _ui _api
    _bw=$(_systemd_unit_state bunkerweb)
    _sch=$(_systemd_unit_state bunkerweb-scheduler)
    _ui=$(_systemd_unit_state bunkerweb-ui)
    _api=$(_systemd_unit_state bunkerweb-api)
    _DETECTED_INSTALL_TYPE=$(_classify_install "$_bw" "$_sch" "$_ui" "$_api")
}

# Three-valued unit liveness: "active" (running), "enabled" (enabled at boot but not
# running), or "absent". _classify_install weights these differently: a leftover
# scheduler/ui that is enabled-but-stopped (e.g. a prior --full host later run as a
# --worker) must NOT alone make a running worker look like a full stack.
_systemd_unit_state() {
    local unit="$1" _enabled _active
    _enabled=$(systemctl is-enabled "$unit" 2>/dev/null || echo "missing")
    _active=$(systemctl is-active "$unit" 2>/dev/null || echo "inactive")
    case "$_active" in
        active|activating|reloading)
            echo "active"; return ;;
    esac
    case "$_enabled" in
        enabled|enabled-runtime|static|alias)
            echo "enabled"; return ;;
    esac
    echo "absent"
}

# Classify install type from per-unit liveness ("active"/"enabled"/"absent"). Most-specific first.
# manager-without-UI vs scheduler-only disambiguated by /etc/bunkerweb/ui.env presence
# (manager-mode SERVICE_UI=no still provisions ui.env; scheduler-only never does).
_classify_install() {
    local bw="$1" sch="$2" ui="$3" api="$4"
    # present = running OR enabled-at-boot; used for the topology shape below.
    local _b _s _u _a
    [ "$bw"  != "absent" ] && _b=1 || _b=0
    [ "$sch" != "absent" ] && _s=1 || _s=0
    [ "$ui"  != "absent" ] && _u=1 || _u=0
    [ "$api" != "absent" ] && _a=1 || _a=0

    # When bunkerweb is actually RUNNING, the scheduler's liveness — not merely its
    # enablement — decides full vs worker. A worker never runs the scheduler; a
    # leftover scheduler that is enabled-but-stopped must not promote it to "full".
    if [ "$bw" = "active" ]; then
        if [ "$sch" = "active" ]; then
            echo "full"; return
        fi
        # bunkerweb running, scheduler NOT running. Unless a UI is actively serving
        # (an unusual degraded/mixed topology), treat this as a worker.
        if [ "$ui" != "active" ]; then
            echo "worker"; return
        fi
        # bunkerweb + ui running but scheduler down → ambiguous; fall through.
    fi

    if [ "$_b" = 1 ] && [ "$_s" = 1 ]; then
        echo "full"; return
    fi
    if [ "$_b" = 0 ] && [ "$_s" = 1 ] && [ "$_u" = 1 ]; then
        echo "manager"; return
    fi
    if [ "$_b" = 1 ] && [ "$_s" = 0 ] && [ "$_u" = 0 ]; then
        echo "worker"; return
    fi
    if [ "$_b" = 0 ] && [ "$_s" = 1 ] && [ "$_u" = 0 ]; then
        # ui.env exists → manager-with-SERVICE_UI=no; absent → true scheduler-only
        # (bunkerweb-ui postinst touches ui.env when SERVICE_UI≠no, so the file marks manager intent).
        if [ -f /etc/bunkerweb/ui.env ]; then
            echo "manager"; return
        fi
        echo "scheduler"; return
    fi
    # ui-only: UI enabled, NO scheduler, NO bunkerweb, NO api. If api is ALSO
    # enabled, fall through to "unknown" rather than silently disabling api
    # on the next upgrade run — the operator likely runs a custom mixed
    # topology not natively supported by --type.
    if [ "$_b" = 0 ] && [ "$_s" = 0 ] && [ "$_u" = 1 ] && [ "$_a" = 0 ]; then
        echo "ui"; return
    fi
    if [ "$_b" = 0 ] && [ "$_s" = 0 ] && [ "$_u" = 0 ] && [ "$_a" = 1 ]; then
        echo "api"; return
    fi
    echo ""
}

# Human-readable label for an install-type tag — used in confirmation prompts
# so the operator sees "Manager" rather than the bare "manager" token.
_install_type_label() {
    case "$1" in
        full)      echo "Full Stack (bunkerweb + scheduler + ui)" ;;
        manager)   echo "Manager (scheduler + ui)" ;;
        worker)    echo "Worker (bunkerweb only)" ;;
        scheduler) echo "Scheduler only" ;;
        ui)        echo "Web UI only" ;;
        api)       echo "API only" ;;
        *)         echo "unknown / mixed" ;;
    esac
}

check_existing_installation() {
    if [ -f /usr/share/bunkerweb/VERSION ]; then
        INSTALLED_VERSION=$(cat /usr/share/bunkerweb/VERSION 2>/dev/null || echo "unknown")
        print_status "Detected existing BunkerWeb installation (version ${INSTALLED_VERSION})"

        # Log detected type on every run (incl. same-version no-op). Operator-flag reconciliation
        # only happens when we know it's an upgrade.
        detect_install_type_from_state
        if [ -n "$_DETECTED_INSTALL_TYPE" ]; then
            print_status "Detected install type: $(_install_type_label "$_DETECTED_INSTALL_TYPE")"
        else
            print_status "Could not deduce install type from systemd state — host topology is ambiguous."
        fi
        if [ "$INSTALLED_VERSION" = "$BUNKERWEB_VERSION" ]; then
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                if tui_yesno "BunkerWeb Already Installed" \
                    "BunkerWeb ${INSTALLED_VERSION} is already installed.\nShow status and exit?" "yes"; then
                    show_final_info; exit 0
                fi
                print_status "BunkerWeb ${INSTALLED_VERSION} already installed. Exiting."; exit 0
            else
                print_status "BunkerWeb ${INSTALLED_VERSION} already installed. Nothing to do."; exit 0
            fi
        else
            # Same refusal as the Docker path: the database schema is never rolled back, so the older
            # scheduler would crash-loop on it. Runs before any package, hold, lock, backup or service action.
            if _docker_is_downgrade "$INSTALLED_VERSION" "$BUNKERWEB_VERSION"; then
                print_error "Refusing to downgrade: BunkerWeb ${INSTALLED_VERSION} is installed, and ${BUNKERWEB_VERSION} is older."
                print_error "A downgrade is not supported because the database is not rolled back; the older scheduler would fail on the newer schema."
                print_error "To roll back, restore the backup taken before the upgrade: https://docs.bunkerweb.io/1.6/upgrading#rollback"
                exit 1
            fi
            print_warning "Requested version ${BUNKERWEB_VERSION} differs from installed version ${INSTALLED_VERSION}. Upgrade will be attempted."
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                if ! tui_yesno "Upgrade BunkerWeb" \
                    "Upgrade BunkerWeb from ${INSTALLED_VERSION} to ${BUNKERWEB_VERSION}?\nProceed with upgrade?" "yes"; then
                    print_status "Upgrade cancelled."; exit 0
                fi
            fi
            UPGRADE_SCENARIO="yes"

            # Reconcile flag vs detection:
            #   no flag + detection → adopt detection silently.
            #   flag = detection    → already aligned.
            #   flag ≠ detection    → fail loud (require --force-type-change). HA migrations only.
            #   both empty          → fall through; ask_user_preferences will prompt.
            if [ -n "$_DETECTED_INSTALL_TYPE" ]; then
                if [ -z "$INSTALL_TYPE" ]; then
                    INSTALL_TYPE="$_DETECTED_INSTALL_TYPE"
                    print_status "Applying detected install type: $(_install_type_label "$INSTALL_TYPE")"
                elif [ "$INSTALL_TYPE" != "$_DETECTED_INSTALL_TYPE" ]; then
                    if [ "$FORCE_TYPE_CHANGE" = "yes" ]; then
                        # Interactive confirm even with the flag — stale shell history must not silently destroy a working install.
                        # --yes path accepts flag at face value (operator authored the script).
                        if [ "$INTERACTIVE_MODE" = "yes" ]; then
                            if ! tui_yesno "Install Type Change" \
"You passed --force-type-change.
Existing install: $(_install_type_label "$_DETECTED_INSTALL_TYPE")
Requested:        $(_install_type_label "$INSTALL_TYPE")

Services from the previous topology will be stopped and NOT
restarted. This is destructive — config files may carry over
but service state will not.

Proceed with topology change?" "no"; then
                                print_status "Topology change cancelled."
                                exit 0
                            fi
                        fi
                        print_warning "Install type change on upgrade: $(_install_type_label "$_DETECTED_INSTALL_TYPE") -> $(_install_type_label "$INSTALL_TYPE") (--force-type-change)."
                        print_warning "Services from the previous topology will be stopped; restart them manually if you intend to keep them."
                    else
                        print_error "Install type mismatch: detected $(_install_type_label "$_DETECTED_INSTALL_TYPE"), but you passed --${INSTALL_TYPE}."
                        print_error "Changing install type during an upgrade is destructive. Pass --force-type-change to confirm, or drop the --${INSTALL_TYPE} flag to upgrade in place."
                        exit 1
                    fi
                fi
            elif [ -z "$INSTALL_TYPE" ]; then
                print_warning "No --type flag and detection inconclusive — operator will be re-prompted."
            fi
        fi
    fi
}

# Resolve DATABASE_URI the same way the running scheduler would: variables.env
# is exported first and scheduler.env last (bunkerweb-scheduler.sh:89-91), so
# a value set in scheduler.env wins over one left in variables.env. Takes the
# two env file paths as arguments so it stays pure and testable; defaults to
# the real ones on the host.
_upgrade_backup_database_uri() {
    local _variables_env="${1:-/etc/bunkerweb/variables.env}" _scheduler_env="${2:-/etc/bunkerweb/scheduler.env}"
    local _db_uri="" _val _env_file
    for _env_file in "$_variables_env" "$_scheduler_env" ; do
        _val="$(sed -n 's/^DATABASE_URI=\(..*\)/\1/p' "$_env_file" 2>/dev/null | tail -n1 | tr -d '\r')"
        [ -n "$_val" ] && _db_uri="$_val"
    done
    printf '%s' "$_db_uri"
}

perform_upgrade_backup() {
    local TEMP_STARTED="no"
    [ "$UPGRADE_SCENARIO" != "yes" ] && return 0
    if should_skip_upgrade_backup; then
        return 0
    fi
    if [ "$AUTO_BACKUP" != "yes" ]; then
        print_warning "Automatic backup disabled. Ensure you already performed a manual backup (see https://docs.bunkerweb.io/1.6/upgrading)."
        return 0
    fi
    if ! command -v bwcli >/dev/null 2>&1; then
        print_warning "bwcli not found, cannot run automatic backup. Perform manual backup per documentation."
        return 0
    fi
    local scheduler_running="no"
    if systemctl is-active --quiet bunkerweb-scheduler 2>/dev/null; then
        scheduler_running="yes"
    fi
    if [ "$scheduler_running" = "no" ]; then
        print_warning "Scheduler service not active; starting temporarily for the backup, will stop again afterwards."
        systemctl start bunkerweb-scheduler || print_warning "Failed to start scheduler; backup may fail."
        TEMP_STARTED="yes"
    fi
    if [ -z "$BACKUP_DIRECTORY" ]; then
        BACKUP_DIRECTORY="/var/tmp/bunkerweb-backup-$(date +%Y%m%d-%H%M%S)"
    fi
    mkdir -p "$BACKUP_DIRECTORY" || {
        print_warning "Unable to create backup directory $BACKUP_DIRECTORY. Skipping automatic backup."; return 0; }
    print_step "Creating pre-upgrade backup in $BACKUP_DIRECTORY"
    # This runs before the package is replaced, so it uses the installed bwcli, which reads
    # /etc/nginx/variables.env first and finds DATABASE_URI's default there whenever the
    # scheduler has not rendered the real config yet. Every CLI version prefers the environment,
    # so passing it here fixes the backup on the version being upgraded away from, not only on
    # the one being installed. Full Stack and Manager keep the URI in variables.env, Scheduler
    # Only in scheduler.env; worker, ui and api never reach this line.
    local _db_uri
    _db_uri=$(_upgrade_backup_database_uri)
    # env is load-bearing: without it the expanded word is not recognised as an assignment
    # prefix and becomes the command name. An empty _db_uri expands to nothing.
    if BACKUP_DIRECTORY="$BACKUP_DIRECTORY" env ${_db_uri:+DATABASE_URI="$_db_uri"} bwcli plugin backup save; then
        print_status "Backup completed: $BACKUP_DIRECTORY"
    else
        # The upgrade stops the services and replaces /etc/bunkerweb and the database schema.
        # Carrying on after the backup the operator asked for has failed leaves nothing to
        # restore from, so this aborts unless they say otherwise.
        print_error "Pre-upgrade backup failed. Nothing was upgraded yet."
        if [ "$TEMP_STARTED" = "yes" ]; then
            systemctl stop bunkerweb-scheduler || print_warning "Failed to stop bunkerweb-scheduler after temporary start."
        fi
        if [ "$INTERACTIVE_MODE" = "yes" ] \
            && tui_yesno "Pre-upgrade Backup" \
                "⚠️  The pre-upgrade backup failed. Upgrade anyway, without a backup?" "no"; then
            print_warning "Continuing without a backup at your request."
            return 0
        fi
        print_error "Take a backup manually (see https://docs.bunkerweb.io/1.6/upgrading),"
        print_error "or re-run with --no-auto-backup to upgrade without one."
        exit 1
    fi
    if [ "$TEMP_STARTED" = "yes" ]; then
        systemctl stop bunkerweb-scheduler || print_warning "Failed to stop bunkerweb-scheduler after temporary start."
    fi
}

should_skip_upgrade_backup() {
    # Shared with the Docker upgrade path — these types own no database.
    if _skip_backup_for_type; then
        return 0
    fi
    if ! systemctl list-unit-files --type=service 2>/dev/null | grep -q "^bunkerweb-scheduler.service"; then
        return 0
    fi
    if ! systemctl is-enabled --quiet bunkerweb-scheduler 2>/dev/null && ! systemctl is-active --quiet bunkerweb-scheduler 2>/dev/null; then
        return 0
    fi
    return 1
}

_save_upgrade_rpm_locks() {
    local _lockfile="" _plugin_dirs="" _dir _path _backup _python=python3
    if [ "$1" = yes ]; then
        _lockfile=/etc/dnf/versionlock.toml
        if ! "$_python" -I -c 'import tomllib' 2>/dev/null; then
            _python=python3.12
            "$_python" -I -c 'import tomllib' || return 1
        fi
    else
        if [ -x /usr/libexec/platform-python ]; then _python=/usr/libexec/platform-python; fi
        command -v "$_python" >/dev/null || return 1
        # DNF4 reads versionlock.conf from its configured plugin directories.
        if [ -f /etc/dnf/dnf.conf ]; then
            _plugin_dirs=$(sed -nE 's/^[[:blank:]]*pluginconfpath[[:blank:]]*=[[:blank:]]*(.*)/\1/p' /etc/dnf/dnf.conf) || return 1
        fi
        _plugin_dirs=${_plugin_dirs:-/etc/dnf/plugins}
        # shellcheck disable=SC2086
        for _dir in ${_plugin_dirs//,/ }; do
            [ -f "$_dir/versionlock.conf" ] || continue
            _path=$(sed -nE 's/^[[:blank:]]*locklist[[:blank:]]*[:=][[:blank:]]*(.*[^[:space:]])[[:space:]]*$/\1/p' "$_dir/versionlock.conf") || return 1
            _lockfile=${_path:-$_lockfile}
        done
    fi
    [ -n "$_lockfile" ] && [ ! -L "$_lockfile" ] || return 1
    [ ! -e "$_lockfile" ] || [ -f "$_lockfile" ] || return 1
    _backup=$(mktemp -d "${_lockfile}.bunkerweb.XXXXXX") || return 1
    if [ -e "$_lockfile" ] && ! cp -a -- "$_lockfile" "$_backup/original"; then
        rmdir "$_backup"
        return 1
    fi
    _BW_RPM_LOCKFILE=$_lockfile
    _BW_RPM_LOCK_BACKUP=$_backup
    _BW_RPM_LOCK_DNF5=$1
    _BW_RPM_LOCK_PYTHON=$_python
}

_merge_upgrade_rpm_locks() {
    "$_BW_RPM_LOCK_PYTHON" -I - "$_BW_RPM_LOCK_DNF5" "$_BW_RPM_LOCKFILE" "$_BW_RPM_LOCK_BACKUP" <<'PY'
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path


def read_lockfile(path):
    try:
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return b"", None
    with os.fdopen(fd, "rb") as file:
        metadata = os.fstat(file.fileno())
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError("Expected a regular versionlock file: {}".format(path))
        return file.read(), metadata


def is_dnf4_target(line):
    spec = line.strip().lstrip(b"!")
    # DNF4's delete matches exact names and name-[epoch:]version-release.arch.
    return spec in (b"bunkerweb", b"nginx") or re.fullmatch(rb"(?:bunkerweb|nginx)-(?:[0-9]+:)?[^:-]+-[^-]+\.[^-]+", spec) is not None


def toml_value(value):
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(value, list):
        return "[" + ", ".join(map(toml_value, value)) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(toml_value(key) + " = " + toml_value(item) for key, item in value.items()) + " }"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    return value.isoformat()


def merge_dnf5(current, original):
    from tomllib import loads

    live = loads(current.decode())
    saved = loads(original.decode())
    if any(config.get("version", "1.0") != "1.0" for config in (live, saved)):
        raise ValueError("Unsupported DNF5 versionlock file format")
    targets = ("bunkerweb", "nginx")
    packages = live.get("packages", [])
    merged = [rule for rule in packages if rule.get("name") not in targets]
    merged += [rule for rule in saved.get("packages", []) if rule.get("name") in targets]
    if merged == packages:
        return current
    live["version"] = "1.0"
    live["packages"] = merged
    return "".join(toml_value(key) + " = " + toml_value(value) + "\n" for key, value in live.items()).encode()


def merge_dnf4(current, original):
    live = current.splitlines(keepends=True)
    saved_targets = [line for line in original.splitlines(keepends=True) if is_dnf4_target(line)]
    if saved_targets == [line for line in live if is_dnf4_target(line)]:
        return current
    retained = b"".join(line for line in live if not is_dnf4_target(line))
    if retained and not retained.endswith(b"\n") and saved_targets:
        retained += b"\n"
    return retained + b"".join(saved_targets)


dnf5, lockfile, backup = sys.argv[1:]
path = Path(lockfile)
original = Path(backup) / "original"
candidate = Path(backup) / "merged"
merge = merge_dnf5 if dnf5 == "yes" else merge_dnf4
saved, saved_stat = read_lockfile(original)
for _ in range(3):
    current, current_stat = read_lockfile(path)
    restored = merge(current, saved)
    if restored == current:
        break
    candidate.write_bytes(restored)
    metadata = current_stat or saved_stat
    os.chown(str(candidate), metadata.st_uid, metadata.st_gid)
    try:
        shutil.copystat(str(path if current_stat else original), str(candidate))
    except FileNotFoundError:
        continue
    # Re-read before replacing so an intervening package-manager edit can be merged too.
    if read_lockfile(path) == (current, current_stat):
        candidate.replace(path)
        break
else:
    raise RuntimeError("Versionlocks kept changing during recovery")
PY
}

_restore_upgrade_rpm_locks() {
    if ! _merge_upgrade_rpm_locks; then
        print_error "Could not restore NGINX and BunkerWeb versionlocks. Snapshot: $_BW_RPM_LOCK_BACKUP"
        return 1
    fi
    rm -f -- "$_BW_RPM_LOCK_BACKUP/original" "$_BW_RPM_LOCK_BACKUP/merged"
    rmdir "$_BW_RPM_LOCK_BACKUP"
    _BW_RPM_LOCK_BACKUP=""
}

# Installed "bunkerweb nginx" full identities, one line: apt epoch:version-revision as dpkg prints it, RPM epoch:version-release.
# Fails when unreadable.
_upgrade_installed_state() {
    local _out _name _version _flag _bw="" _nginx=""
    if [ "$_BW_UPGRADE_FAMILY" = apt ]; then
        _out=$(dpkg-query -W -f='${Package} ${Version} ${db:Status-Abbrev}\n' bunkerweb nginx 2>/dev/null) || return 1
    else
        _out=$(rpm -q --qf '%{NAME} %{EPOCHNUM}:%{VERSION}-%{RELEASE}\n' bunkerweb nginx 2>/dev/null) || return 1
    fi
    while read -r _name _version _flag; do
        if [ "$_BW_UPGRADE_FAMILY" = apt ]; then
            [ "$_flag" = ii ] || return 1
        fi
        case "$_name" in
            bunkerweb) if [ -n "$_bw" ]; then return 1; fi; _bw=$_version ;;
            nginx) if [ -n "$_nginx" ]; then return 1; fi; _nginx=$_version ;;
            *) return 1 ;;
        esac
    done <<< "$_out"
    [ -n "$_bw" ] && [ -n "$_nginx" ] || return 1
    echo "$_bw $_nginx"
}

# Resolved "bunkerweb nginx" identities (epoch:version-release) of the RPM pair about to be installed; fails when not unique.
_upgrade_resolve_rpm_target() {
    local _out _bw _nginx
    _out=$(dnf -q repoquery --latest-limit=1 --queryformat '%{name} %{epoch}:%{version}-%{release}\n' "$@" 2>/dev/null) || return 1
    _bw=$(sed -n 's/^bunkerweb //p' <<< "$_out")
    _nginx=$(sed -n 's/^nginx //p' <<< "$_out")
    [ -n "$_bw" ] && [ -n "$_nginx" ] || return 1
    [[ "$_bw$_nginx" != *$'\n'* ]] || return 1
    echo "$_bw $_nginx"
}

# old: both packages as before the run. new: both fully at the target. unknown: anything else.
# Epoch, version and release all count: the same version with another epoch or release is not the target.
_upgrade_package_state() {
    local _now
    _now=$(_upgrade_installed_state) || { echo unknown; return 0; }
    if [ "$_now" = "$_BW_UPGRADE_OLD_STATE" ]; then
        echo old
    elif [ -n "$_BW_UPGRADE_NEW_BW" ] && [ "$_now" = "$_BW_UPGRADE_NEW_BW $_BW_UPGRADE_NEW_NGINX" ]; then
        echo new
    else
        echo unknown
    fi
}

_upgrade_restart_stopped() {
    local _svc
    [ -n "$_BW_UPGRADE_RESTART" ] || return 0
    print_step "Starting the services that the failed upgrade stopped"
    for _svc in $_BW_UPGRADE_RESTART; do
        if systemctl is-active --quiet "$_svc"; then continue; fi
        run_cmd --return-status systemctl start "$_svc" || true
    done
    _BW_UPGRADE_RESTART=""
}

_upgrade_print_recovery() {
    print_error "The installer could not verify which BunkerWeb and NGINX packages are installed (the previous pair, the new pair, or a mix)."
    print_error "It left the services and the holds or versionlocks as they are: no service was restarted and the original holds or versionlocks were not put back. Recover as root:"
    if [ "$_BW_UPGRADE_FAMILY" = apt ]; then
        echo "  dpkg --configure -a"
        echo "  apt-get install -f"
        echo "  apt-get install -y --allow-downgrades bunkerweb=${_BW_UPGRADE_NEW_BW:-$BUNKERWEB_VERSION} nginx=$_BW_UPGRADE_NEW_NGINX"
        echo "  apt-mark hold bunkerweb nginx"
        [ "${#_BW_APT_UPGRADE_HOLDS[@]}" -eq 0 ] || echo "  (before the run these were held: ${_BW_APT_UPGRADE_HOLDS[*]})"
    else
        echo "  dnf check"
        echo "  dnf install -y --allowerasing bunkerweb-${_BW_UPGRADE_NEW_BW:-$BUNKERWEB_VERSION} nginx-$_BW_UPGRADE_NEW_NGINX"
        echo "  dnf versionlock add bunkerweb nginx"
        echo "  (your original versionlocks are saved in $_BW_RPM_LOCK_BACKUP/original)"
    fi
    [ -z "$_BW_UPGRADE_RESTART" ] || echo "  systemctl start $_BW_UPGRADE_RESTART"
    _BW_UPGRADE_PHASE=""
    _BW_APT_UPGRADE_HOLDS=()
}

upgrade_only() {
    local _upgrade_fd
    if ! { exec {_upgrade_fd}>>/run/bunkerweb-easy-install-upgrade.lock && flock -n "$_upgrade_fd"; }; then
        print_error "Could not acquire the Easy Install upgrade lock. Check for another running upgrade."
        exit 1
    fi
    if [ "$(cat /usr/share/bunkerweb/VERSION)" != "$INSTALLED_VERSION" ]; then
        print_error "The installed BunkerWeb version changed. Run Easy Install again."
        exit 1
    fi

    if should_skip_upgrade_backup; then
        print_status "Skipping pre-upgrade backup (scheduler not enabled; worker/ui/api install)."
    else
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            if [ "$AUTO_BACKUP" = "yes" ]; then
                DEFAULT_BACKUP_DIR="/var/tmp/bunkerweb-backup-$(date +%Y%m%d-%H%M%S)"
                tui_section "💾 Pre-upgrade Backup"
                _tui_explain "A pre-upgrade backup is recommended to preserve
configuration and database state. The backup runs before any
package upgrade and is stored under the path you choose below."
                if tui_yesno "Pre-upgrade Backup" \
                    "💾 Create an automatic backup before upgrade?" "yes"; then
                    # Validate path: absolute, no `..`, restricted charset (no stray $VAR / shell metas).
                    while true; do
                        BACKUP_DIRECTORY_INPUT=$(tui_input "Pre-upgrade Backup" \
                            "Backup directory (absolute path; allowed chars: A-Z a-z 0-9 . _ - / ):" \
                            "$DEFAULT_BACKUP_DIR") || BACKUP_DIRECTORY_INPUT=""
                        BACKUP_DIRECTORY_INPUT="${BACKUP_DIRECTORY_INPUT:-$DEFAULT_BACKUP_DIR}"
                        if [[ "$BACKUP_DIRECTORY_INPUT" == /* ]] \
                            && [[ "$BACKUP_DIRECTORY_INPUT" != *..* ]] \
                            && [[ "$BACKUP_DIRECTORY_INPUT" =~ ^[A-Za-z0-9._/-]+$ ]]; then
                            BACKUP_DIRECTORY="$BACKUP_DIRECTORY_INPUT"
                            break
                        fi
                        tui_msgbox "Pre-upgrade Backup" \
                            "Invalid backup path. Requirements:\n  • absolute (must start with /)\n  • no '..' traversal segments\n  • only [A-Za-z0-9._/-]"
                    done
                else
                    AUTO_BACKUP="no"
                fi
            else
                tui_section "⚠️  Backup Confirmation"
                _tui_explain "Automatic backup is disabled.
Make sure you already performed a manual backup as described in
the documentation before continuing — the upgrade is destructive
to /etc/bunkerweb and the database schema."
                if ! tui_yesno "Backup Confirmation" \
                    "⚠️  Confirm a manual backup was performed?" "no"; then
                    print_error "Upgrade aborted until backup is confirmed."; exit 1
                fi
            fi
        fi
    fi

    print_status "Upgrade mode: $INSTALLED_VERSION -> $BUNKERWEB_VERSION"
    print_step "Checking the BunkerWeb and NGINX upgrade transaction"
    local _bunkerweb_pkg _nginx_pkg _metadata _target _pin _lock_backup _holds _pkg _dnf_version _dnf5=no
    local -a _install _preflight
    # Published RC dependencies can differ from the release-line fallback.
    case "$DISTRO_ID" in
        debian|ubuntu)
            _bunkerweb_pkg="bunkerweb=$BUNKERWEB_VERSION"
            run_cmd apt-get update
            if ! _metadata=$(apt-cache show "$_bunkerweb_pkg"); then
                print_error "Could not read package metadata for $_bunkerweb_pkg."
                exit 1
            fi
            _pin=$(sed -nE '/^Depends: /s/.*[ ,]nginx \(= ([^ )]+)\).*/\1/p' <<< "$_metadata" | sort -u)
            _nginx_pkg="nginx=${_pin:-$NGINX_VERSION}"
            _install=(apt-get install -y --allow-downgrades)
            _preflight=(--download-only)
            _BW_UPGRADE_FAMILY=apt
            _BW_UPGRADE_NEW_BW=$BUNKERWEB_VERSION
            _BW_UPGRADE_NEW_NGINX=${_nginx_pkg#nginx=}
            ;;
        fedora|rhel|rocky|almalinux|centos)
            _bunkerweb_pkg="bunkerweb-$BUNKERWEB_VERSION"
            if ! _metadata=$(dnf -q --refresh repoquery --requires --latest-limit=1 "$_bunkerweb_pkg"); then
                print_error "Could not read package metadata for $_bunkerweb_pkg."
                exit 1
            fi
            _pin=$(sed -nE 's/^nginx = ([^[:space:]]+)$/\1/p' <<< "$_metadata" | sort -u)
            _nginx_pkg="nginx-${_pin:-$NGINX_VERSION}"
            _dnf_version=$(dnf --version)
            _install=(dnf install -y --allowerasing)
            if [[ "$_dnf_version" == *'dnf5 version '* ]]; then
                _dnf5=yes
                _install+=(--setopt=skip_unavailable=False --setopt=skip_broken=False)
            else
                _install+=(--setopt=strict=True)
            fi
            _preflight=(--downloadonly)
            _BW_UPGRADE_FAMILY=rpm
            # Unresolvable: no "new" state is ever matched, a failed install is left to manual recovery.
            _BW_UPGRADE_NEW_NGINX=${_nginx_pkg#nginx-}
            if _target=$(_upgrade_resolve_rpm_target "$_bunkerweb_pkg" "$_nginx_pkg"); then
                _BW_UPGRADE_NEW_BW=${_target% *}
                _BW_UPGRADE_NEW_NGINX=${_target#* }
            fi
            ;;
        *)
            print_error "Upgrade not implemented for $DISTRO_ID — aborting."
            exit 1
            ;;
    esac
    if [[ "$_pin" == *$'\n'* ]]; then
        print_error "Conflicting NGINX requirements in package metadata for $_bunkerweb_pkg."
        exit 1
    fi
    if [ "${_install[0]}" = dnf ]; then
        if ! _save_upgrade_rpm_locks "$_dnf5"; then
            print_error "Could not save the original DNF versionlocks."
            exit 1
        fi
        run_cmd dnf versionlock delete bunkerweb nginx
    else
        if ! _holds=$(apt-mark showhold); then
            print_error "Could not read the original APT holds."
            exit 1
        fi
        while IFS= read -r _pkg; do
            case "$_pkg" in
                bunkerweb|bunkerweb:*|nginx|nginx:*) _BW_APT_UPGRADE_HOLDS+=("$_pkg") ;;
            esac
        done <<< "$_holds"
        if [ "${#_BW_APT_UPGRADE_HOLDS[@]}" -gt 0 ]; then
            run_cmd apt-mark unhold "${_BW_APT_UPGRADE_HOLDS[@]}"
        fi
    fi
    run_cmd "${_install[@]}" "${_preflight[@]}" "$_bunkerweb_pkg" "$_nginx_pkg"

    if ! _BW_UPGRADE_OLD_STATE=$(_upgrade_installed_state); then
        print_error "Could not read the installed BunkerWeb and NGINX versions. Nothing was changed."
        exit 1
    fi

    perform_upgrade_backup
    # Stop bunkerweb (drain) → api/ui → scheduler LAST. Snapshot active units into
    # _BW_UPGRADE_RESTART in REVERSE order (scheduler restarts first to render templates).
    # Skipping the snapshot would leave services down — package postinst only restarts if-active.
    print_step "Stopping services prior to upgrade"
    _BW_UPGRADE_PHASE=stopping
    for svc in bunkerweb bunkerweb-api bunkerweb-ui bunkerweb-scheduler; do
        # is-active is safe for absent units; the old `list-units | grep "^name"` guard
        # never matched (list-units indents every line with spaces or a ● bullet), so the
        # whole drain/restart sequence was dead code.
        if systemctl is-active --quiet "$svc" 2>/dev/null; then
            _BW_UPGRADE_RESTART="${svc} ${_BW_UPGRADE_RESTART}"
            run_cmd systemctl stop "$svc"
        fi
    done
    print_step "Upgrading BunkerWeb and NGINX packages"
    _BW_UPGRADE_PHASE=installing
    run_cmd "${_install[@]}" "$_bunkerweb_pkg" "$_nginx_pkg"
    _BW_UPGRADE_PHASE=installed
    local _upgrade_status=0 _start_status
    if [ "${_install[0]}" = dnf ]; then
        if run_cmd --return-status dnf versionlock add bunkerweb nginx; then
            _lock_backup=$_BW_RPM_LOCK_BACKUP
            _BW_RPM_LOCK_BACKUP=""
            rm -f -- "$_lock_backup/original" || _upgrade_status=$?
            rmdir "$_lock_backup" || _upgrade_status=$?
        else
            _upgrade_status=$?
        fi
    else
        if run_cmd --return-status apt-mark hold bunkerweb nginx; then
            _BW_APT_UPGRADE_HOLDS=()
        else
            _upgrade_status=$?
        fi
    fi
    # Restart every unit that was active before the upgrade. The package
    # postinst only auto-restarts CURRENTLY active services, and we stopped
    # them above — so without this loop the operator's services stay down
    # after a successful upgrade.
    if [ -n "$_BW_UPGRADE_RESTART" ]; then
        print_step "Restarting services that were active before the upgrade"
        for svc in $_BW_UPGRADE_RESTART; do
            if systemctl is-active --quiet "$svc"; then
                print_status "Service $svc already restarted by postinst, skipping."
                continue
            fi
            run_cmd --return-status systemctl start "$svc" || {
                _start_status=$?
                if [ "$_upgrade_status" -eq 0 ]; then _upgrade_status=$_start_status; fi
            }
        done
        _BW_UPGRADE_RESTART=""
    fi
    if [ "$_upgrade_status" -ne 0 ]; then exit "$_upgrade_status"; fi
    show_final_info
    exit 0
}
