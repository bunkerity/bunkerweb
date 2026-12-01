# ---------------------------------------------------------------------------
# Save-state / resume helpers — see the globals block above.
# ---------------------------------------------------------------------------

# stat(1) wrappers — GNU first, BSD fallback. Echo "" when the path is gone.
_bw_stat_owner() {
    stat -c '%u' "$1" 2>/dev/null || stat -f '%u' "$1" 2>/dev/null || echo ""
}
_bw_stat_mode() {
    stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1" 2>/dev/null || echo ""
}

# Ensure the state directory exists as a directory owned by the current (root)
# user with mode 0700. A 0700 dir an unprivileged attacker cannot enter removes
# the symlink/TOCTOU risk for every file inside it. `mkdir` without `-p` fails
# (EEXIST) if the path was pre-seeded — so an attacker-planted symlink or dir is
# rejected, never adopted. Returns 1 when the directory cannot be trusted.
_bw_state_dir_ensure() {
    local _me
    _me=$(id -u 2>/dev/null || echo "")
    if [ -e "$_BW_STATE_DIR" ] || [ -L "$_BW_STATE_DIR" ]; then
        # Must be a real directory (not a symlink), owned by us, mode 0700.
        if [ -L "$_BW_STATE_DIR" ] || [ ! -d "$_BW_STATE_DIR" ] \
            || [ "$(_bw_stat_owner "$_BW_STATE_DIR")" != "$_me" ] \
            || [ "$(_bw_stat_mode "$_BW_STATE_DIR")" != "700" ]; then
            return 1
        fi
        return 0
    fi
    mkdir -m 0700 "$_BW_STATE_DIR" 2>/dev/null || return 1
    # mkdir's mode can be weakened by a restrictive umask on some shells.
    chmod 0700 "$_BW_STATE_DIR" 2>/dev/null || true
    return 0
}

# Atomically (re)write the state file with the current phase + config snapshot.
# 0600, inside the 0700 state dir. Non-fatal on failure — a read-only /var/tmp
# must not abort an otherwise-fine install. No-op under --dry-run.
_bw_state_save() {
    [ "${DRY_RUN:-no}" = "yes" ] && return 0
    if ! _bw_state_dir_ensure; then
        print_warning "Could not create a secure state directory ($_BW_STATE_DIR); resume will be unavailable."
        return 0
    fi
    local _tmp _v
    # mktemp inside the 0700 dir → unpredictable name, O_EXCL create, no race.
    _tmp=$(mktemp "${_BW_STATE_DIR}/state.XXXXXX" 2>/dev/null) || {
        print_warning "Could not write install state file; resume will be unavailable."
        return 0
    }
    {
        printf '_BW_STATE_SCHEMA=%s\n' "$_BW_STATE_SCHEMA"
        printf 'LAST_COMPLETED_PHASE=%q\n' "${LAST_COMPLETED_PHASE:-}"
        for _v in "${_BW_STATE_VARS[@]}"; do
            printf '%s=%q\n' "$_v" "${!_v-}"
        done
    } >> "$_tmp" 2>/dev/null || {
        print_warning "Could not write install state file; resume will be unavailable."
        rm -f "$_tmp" 2>/dev/null || true
        return 0
    }
    chmod 0600 "$_tmp" 2>/dev/null || true
    mv -f "$_tmp" "$_BW_STATE_FILE" 2>/dev/null || {
        print_warning "Could not finalize install state file; resume will be unavailable."
        rm -f "$_tmp" 2>/dev/null || true
        return 0
    }
}

# Mark a phase complete and persist the snapshot.
_bw_phase_done() {
    LAST_COMPLETED_PHASE="$1"
    _bw_state_save
}

# 1-based index of a phase in _BW_PHASES; "preferences" -> 0; unknown -> -1.
_bw_phase_index() {
    local _p="$1" _i
    [ "$_p" = "preferences" ] && { echo 0; return 0; }
    for _i in "${!_BW_PHASES[@]}"; do
        if [ "${_BW_PHASES[$_i]}" = "$_p" ]; then
            echo $(( _i + 1 ))
            return 0
        fi
    done
    echo -1
}

# Return 0 (run the phase) on a fresh install, or when resuming and the phase
# sits AFTER the last completed phase. Return 1 (skip) otherwise.
_bw_phase_pending() {
    local _p="$1" _want _done
    if [ "$_BW_RESUMING" != "yes" ]; then
        return 0
    fi
    _want=$(_bw_phase_index "$_p")
    _done=$(_bw_phase_index "$_BW_RESUME_AFTER")
    if [ "$_want" -gt "$_done" ]; then
        return 0
    fi
    print_status "Skipping ${_p} phase (already completed in the interrupted run)."
    return 1
}

# Securely remove the state file and its directory. Idempotent. Called on
# success or discard — NOT from the EXIT trap (the file must survive a crash so
# resume can work).
_bw_state_clear() {
    if [ -e "$_BW_STATE_FILE" ]; then
        shred -u "$_BW_STATE_FILE" 2>/dev/null || rm -f "$_BW_STATE_FILE" 2>/dev/null || true
    fi
    # rmdir only succeeds when empty — leaves the dir if a concurrent tempfile exists.
    rmdir "$_BW_STATE_DIR" 2>/dev/null || true
}

# Detect a state file left by an interrupted run and decide what to do with it.
# Sets _BW_RESUMING / _BW_RESUME_AFTER / _BW_START_OVER. Must run before
# check_existing_installation (which would otherwise early-exit "already
# installed" once the package phase had landed).
_bw_state_load_and_prompt() {
    [ -f "$_BW_STATE_FILE" ] || return 0

    # The state dir must itself be a trusted 0700 root-owned directory before we
    # trust anything inside it.
    if ! _bw_state_dir_ensure; then
        print_warning "Ignoring saved install state — $_BW_STATE_DIR is not a secure root-owned 0700 directory."
        return 0
    fi

    # --restart-install: discard the saved state and re-install over the
    # interrupted leftovers (a state file only ever exists mid fresh-install).
    if [ "$RESTART_INSTALL" = "yes" ]; then
        print_status "Discarding saved install state (--restart-install)."
        _bw_state_clear
        _BW_START_OVER="yes"
        return 0
    fi

    # Safety gate before sourcing: a regular file (not a symlink), owned by the
    # current root user, mode 0600.
    if [ -L "$_BW_STATE_FILE" ]; then
        print_warning "Ignoring saved install state at $_BW_STATE_FILE (unexpected symlink)."
        _bw_state_clear
        return 0
    fi
    local _me
    _me=$(id -u 2>/dev/null || echo "")
    if [ "$(_bw_stat_owner "$_BW_STATE_FILE")" != "$_me" ] \
        || [ "$(_bw_stat_mode "$_BW_STATE_FILE")" != "600" ]; then
        print_warning "Ignoring saved install state at $_BW_STATE_FILE (unexpected owner/permissions)."
        _bw_state_clear
        return 0
    fi

    # Staleness: a state file older than _BW_STATE_MAX_AGE_DAYS describes a dead
    # install — do not offer to resume it (its generated secrets are stale).
    if [ -n "$(find "$_BW_STATE_FILE" -maxdepth 0 -mtime "+${_BW_STATE_MAX_AGE_DAYS}" 2>/dev/null)" ]; then
        print_warning "Saved install state is older than ${_BW_STATE_MAX_AGE_DAYS} days — discarding as stale."
        _bw_state_clear
        return 0
    fi

    # Schema check before sourcing — refuse a file from an incompatible script.
    local _schema
    _schema=$(grep -E '^_BW_STATE_SCHEMA=' "$_BW_STATE_FILE" 2>/dev/null | head -1 | cut -d= -f2)
    if [ "$_schema" != "$_BW_STATE_SCHEMA" ]; then
        print_warning "Saved install state has an incompatible schema — discarding."
        _bw_state_clear
        return 0
    fi

    local _choice="resume"
    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        tui_section "🔄 Resume Previous Installation" \
            "A previous BunkerWeb installation was interrupted and can be resumed."
        _choice=$(tui_menu "Resume Installation" \
            "An interrupted BunkerWeb installation was found. What would you like to do?" \
            "resume" \
            "resume" "Resume — continue from where it stopped" \
            "fresh"  "Start over — discard saved state and install from the beginning" \
            "cancel" "Cancel — exit without changing anything") || _choice="cancel"
    else
        print_status "Interrupted installation detected — resuming (pass --restart-install to start over)."
    fi

    case "$_choice" in
        cancel)
            print_status "Installation cancelled. Saved state kept at $_BW_STATE_FILE."
            exit 0
            ;;
        fresh)
            print_status "Discarding saved install state — starting from the beginning."
            _bw_state_clear
            _BW_START_OVER="yes"
            ;;
        resume|*)
            # Root-owned 0600 file written by this script; symlink/owner/mode/schema
            # already validated above.
            # shellcheck disable=SC1090
            . "$_BW_STATE_FILE"
            _BW_RESUMING="yes"
            _BW_RESUME_AFTER="${LAST_COMPLETED_PHASE:-preferences}"
            ;;
    esac
}

# Dump systemd status + recent journal for a failed unit so the real cause
# is visible instead of a bare "[ERROR] Command failed".
# NOTE: only call on units whose secrets live in a config file, not on argv —
# `systemctl status` echoes ExecStart, so a `--requirepass <value>` style unit
# would leak the password to the terminal.
_dump_service_diagnostics() {
    local unit="$1"
    echo
    echo -e "${YELLOW}--- systemctl status ${unit} ---${NC}"
    systemctl status "$unit" --no-pager -l 2>&1 | tail -n 20 || true
    echo -e "${YELLOW}--- journalctl -xeu ${unit} (last 30 lines) ---${NC}"
    journalctl -xeu "$unit" --no-pager -n 30 2>&1 || true
    echo
}

# Enable + start an OPTIONAL systemd unit. Unlike run_cmd this never exits the
# installer: a failed optional daemon (e.g. local Valkey/Redis) must not abort
# the whole BunkerWeb install. Returns non-zero on failure; caller decides.
# Caller is responsible for any prior `systemctl daemon-reload`.
start_optional_service() {
    local unit="$1"
    local label="${2:-$unit}"
    echo -e "${BLUE}[CMD]${NC} systemctl enable --now $unit"
    if systemctl enable --now "$unit"; then
        return 0
    fi
    print_warning "${label} service (${unit}) failed to start."
    _dump_service_diagnostics "$unit"
    return 1
}

# Enable a unit, then restart it if already active else start it (hard-fail via
# run_cmd). `enable --now` is a no-op on an already-active unit, so this is the
# only way post-postinst config changes (MULTISITE, DNS_RESOLVERS) actually apply.
svc_restart_or_start() {
    local unit="$1"
    run_cmd systemctl enable "$unit"
    if systemctl is-active --quiet "$unit"; then
        run_cmd systemctl restart "$unit"
    else
        run_cmd systemctl start "$unit"
    fi
}
