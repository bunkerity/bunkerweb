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

# Record that this run gave the _BW_STATE_VARS member(s) $2... through $1, the
# flag or BW_* variable the operator used. Called by the argument parser, so
# "explicit" means "given", never "differs from the default".
_bw_explicit() {
    local _flag="$1" _v
    shift
    for _v in "$@"; do
        _BW_EXPLICIT_VARS+=("$_v")
        _BW_EXPLICIT_FLAGS+=("$_flag")
        _BW_EXPLICIT_MEANS+=("")
    done
}

# Record a setting the option $1 sets as a side effect: $2 is the _BW_STATE_VARS
# member, $3 what the option implies, in words (the operator never typed the
# variable, so a conflict names the meaning, not "yes"/"no").
_bw_implied() {
    _BW_EXPLICIT_VARS+=("$2")
    _BW_EXPLICIT_FLAGS+=("$1")
    _BW_EXPLICIT_MEANS+=("$3")
}

# One visible line for a value: bytes outside printable ASCII, "\" and "%" become
# %XX, so nothing reaches echo -e, whiptail or _tui_expand_newlines as an
# escape (the encoding holds no backslash).
_bw_visible() {
    local LC_ALL=C _s="$1" _o="" _c _i _h
    for (( _i = 0; _i < ${#_s}; _i++ )); do
        _c="${_s:_i:1}"
        case "$_c" in
            [![:print:]]|\\|%)
                printf -v _h '%%%02X' "'$_c"
                _o+="$_h"
                ;;
            *) _o+="$_c" ;;
        esac
    done
    printf '%s' "$_o"
}

# Print the value $1 had in the state file ("" when the file lacks it), then an
# "x" so the caller keeps trailing newlines (strip it with ${v%x}). The file is
# sourced in a subshell, so this shell stays untouched.
_bw_state_saved_value() {
    # shellcheck disable=SC1090
    ( unset -v "$1"; . "$_BW_STATE_FILE" >/dev/null 2>&1 || true; printf '%sx' "${!1-}" )
}

# Exit status 0 when the value $1 had in the state file is exactly $2. The
# comparison runs inside the subshell: $(...) would drop trailing newlines.
_bw_state_saved_equals() {
    # shellcheck disable=SC1090
    ( unset -v "$1"; . "$_BW_STATE_FILE" >/dev/null 2>&1 || true
      _s="${!1-}"
      # An empty install type means "full" everywhere it is read.
      if [ "$1" = "INSTALL_TYPE" ]; then _s="${_s:-full}"; fi
      [ "$_s" = "$2" ] )
}

# What a saved value of an implied setting stands for, for a conflict line.
_bw_state_describe() {
    case "$1:$2" in
        REDIS_INSTALL:yes)       printf 'a local Redis' ;;
        REDIS_INSTALL:no)        printf 'no local Redis' ;;
        CROWDSEC_INSTALL:yes)    printf 'CrowdSec' ;;
        CROWDSEC_INSTALL:no)     printf 'no CrowdSec' ;;
        DB_INSTALL:mariadb)      printf 'a local MariaDB' ;;
        DB_INSTALL:postgresql)   printf 'a local PostgreSQL' ;;
        DB_INSTALL:external)     printf 'an external database' ;;
        DB_INSTALL:none)         printf 'no database installed (SQLite)' ;;
        UI_ADMIN_CREATE:yes)     printf 'a web UI admin account' ;;
        UI_ADMIN_CREATE:no)      printf 'no web UI admin account' ;;
        *:)                      printf 'no recorded choice' ;;
        *)                       printf "'%s'" "$(_bw_visible "$2")" ;;
    esac
}

# Fill _BW_CONFLICTS with one display line per setting this run gave explicitly
# whose value differs from the saved one (an empty saved value included).
# Secrets are compared but never printed; other values go through _bw_visible.
# xtrace is off while values are held.
_bw_state_conflicts() {
    _BW_CONFLICTS=()
    local _xtrace=no _i _j _n _v _flag _means _saved _now _later _secret _s
    case $- in *x*) _xtrace=yes; set +x ;; esac
    _n=${#_BW_EXPLICIT_VARS[@]}
    for (( _i = 0; _i < _n; _i++ )); do
        _v="${_BW_EXPLICIT_VARS[$_i]}"
        _flag="${_BW_EXPLICIT_FLAGS[$_i]}"
        _means="${_BW_EXPLICIT_MEANS[$_i]}"
        # The last record for a variable wins (--db-ssl then --db-no-ssl).
        _later=no
        for (( _j = _i + 1; _j < _n; _j++ )); do
            if [ "${_BW_EXPLICIT_VARS[$_j]}" = "$_v" ]; then _later=yes; break; fi
        done
        [ "$_later" = yes ] && continue
        _now="${!_v-}"
        if [ "$_v" = "INSTALL_TYPE" ]; then _now="${_now:-full}"; fi
        _bw_state_saved_equals "$_v" "$_now" && continue
        _saved=$(_bw_state_saved_value "$_v")
        _saved="${_saved%x}"
        if [ "$_v" = "INSTALL_TYPE" ]; then _saved="${_saved:-full}"; fi
        _secret=no
        for _s in "${_BW_STATE_SECRET_VARS[@]}"; do
            if [ "$_s" = "$_v" ]; then _secret=yes; break; fi
        done
        if [ "$_secret" = yes ]; then
            _BW_CONFLICTS+=("${_flag} (value hidden)")
        elif [ -n "$_means" ]; then
            _BW_CONFLICTS+=("${_flag}: implies ${_means}, saved install has $(_bw_state_describe "$_v" "$_saved")")
        else
            _saved=$(_bw_visible "$_saved"); _now=$(_bw_visible "$_now")
            _BW_CONFLICTS+=("${_flag}: saved '${_saved:-(empty)}', given now '${_now:-(empty)}'")
        fi
    done
    if [ "$_xtrace" = yes ]; then set -x; fi
    return 0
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

    # Saved install settings win on resume (completed phases already used them),
    # so a setting this run gave explicitly with another value is surfaced, not
    # dropped silently. An unattended run stops before any phase.
    local _choice="resume" _line _conflict
    _bw_state_conflicts
    if [ "${#_BW_CONFLICTS[@]}" -gt 0 ] && [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_error "These options differ from the interrupted installation's saved settings:"
        for _conflict in "${_BW_CONFLICTS[@]}"; do
            print_error "  ${_conflict}"
        done
        print_error "Rerun without them to resume with the saved values, or add --restart-install to start over with the new ones."
        print_error "Nothing was changed. Saved state kept at $_BW_STATE_FILE."
        exit 1
    fi
    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        tui_section "🔄 Resume Previous Installation" \
            "A previous BunkerWeb installation was interrupted and can be resumed."
        if [ "${#_BW_CONFLICTS[@]}" -gt 0 ]; then
            # tui_msgbox, not print_warning: under whiptail tui_section prints
            # nothing and the menu dialog would cover plain lines.
            _line="These options differ from the interrupted installation's saved settings:"$'\n'
            for _conflict in "${_BW_CONFLICTS[@]}"; do
                _line+=$'\n'"  ${_conflict}"
            done
            _line+=$'\n\n'"Resume keeps the saved values. Start over uses the values given now."
            tui_msgbox "Saved settings differ" "$_line"
        fi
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
            # Run-mode variables describe this run, not the install: keep the
            # current values across the source. xtrace stays off from the
            # source to the end of the restore: the file holds the passwords.
            local _rm_vals=() _rm_v _rm_i _rm_xtrace=no
            case $- in *x*) _rm_xtrace=yes; set +x ;; esac
            for _rm_v in "${_BW_STATE_RUNMODE_VARS[@]}"; do
                _rm_vals+=("${!_rm_v-}")
            done
            # shellcheck disable=SC1090
            . "$_BW_STATE_FILE"
            for _rm_i in "${!_BW_STATE_RUNMODE_VARS[@]}"; do
                printf -v "${_BW_STATE_RUNMODE_VARS[$_rm_i]}" '%s' "${_rm_vals[$_rm_i]}"
            done
            if [ "$_rm_xtrace" = yes ]; then set -x; fi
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
