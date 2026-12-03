# ---------------------------------------------------------------------------
# TUI helper layer — all prompts dispatch gum → whiptail → plain-read.
# tui_init() picks the order once per run.
# ---------------------------------------------------------------------------

# ASCII fallback for non-UTF-8 terminals (e.g. default PuTTY).
_tui_pick_glyphs() {
    local _charmap
    _charmap=$(locale charmap 2>/dev/null || true)
    case "$_charmap" in
        UTF-8|utf-8|UTF8|utf8) ;;   # keep Unicode glyphs (already set above)
        *) TUI_CURSOR_GLYPH=">"; TUI_SECTION_GLYPH=">" ;;
    esac
}

# Map uname to Charm's release-artifact segment (e.g. `Linux_x86_64`).
_detect_gum_arch() {
    local _os _machine
    _os=$(uname -s 2>/dev/null)
    _machine=$(uname -m 2>/dev/null)
    case "$_os/$_machine" in
        Linux/x86_64|Linux/amd64)      echo "Linux_x86_64"   ;;
        Linux/aarch64|Linux/arm64)     echo "Linux_arm64"    ;;
        *) return 1 ;;
    esac
}

# Ephemeral gum tempdir — wiped at EXIT.
_GUM_EPHEMERAL_DIR=""

# Idempotent EXIT cleanup for ephemeral gum.
_gum_cleanup() {
    if [ -n "${_GUM_EPHEMERAL_DIR:-}" ] && [ -d "$_GUM_EPHEMERAL_DIR" ]; then
        rm -rf "$_GUM_EPHEMERAL_DIR"
        _GUM_EPHEMERAL_DIR=""
    fi
}

# Install gum ephemerally: download → SHA256 + optional cosign → extract → PATH.
# Tempdir wiped at EXIT — no system traces left. Returns 1 on failure (tui_init falls through to whiptail).
install_gum_silent() {
    local _arch _tarball _hash_pin
    if ! _arch=$(_detect_gum_arch); then
        print_warning "Unsupported architecture for gum tarball"
        return 1
    fi
    _tarball="gum_${GUM_VERSION}_${_arch}.tar.gz"
    case "$_arch" in
        Linux_x86_64)   _hash_pin="$GUM_SHA256_LINUX_X86_64"   ;;
        Linux_arm64)    _hash_pin="$GUM_SHA256_LINUX_ARM64"    ;;
        *) return 1 ;;
    esac

    # Find an exec-capable tempdir. `/tmp` is mounted `noexec` on some
    # hardened systems (Docker hardened images, CIS-aligned servers), in
    # which case the gum binary would chmod fine but `exec` would fail.
    # Try a few standard candidates and verify with a probe.
    local _tmp _cand _probe
    for _cand in /var/tmp /tmp "${XDG_RUNTIME_DIR:-}" "${HOME:-/root}/.cache"; do
        [ -d "$_cand" ] || continue
        _tmp=$(mktemp -d -p "$_cand" bw-gum.XXXXXX 2>/dev/null) || continue
        _probe="$_tmp/.exec-probe"
        printf '#!/bin/sh\nexit 0\n' > "$_probe" 2>/dev/null \
            && chmod +x "$_probe" 2>/dev/null \
            && "$_probe" 2>/dev/null \
            && { rm -f "$_probe"; break; }
        rm -rf "$_tmp"
        _tmp=""
    done
    if [ -z "$_tmp" ] || [ ! -d "$_tmp" ]; then
        print_warning "No exec-capable tempdir found for gum bootstrap"
        return 1
    fi
    # RETURN trap nukes tempdir on any early-return before hand-off to EXIT trap.
    # shellcheck disable=SC2064
    trap "rm -rf '$_tmp'; trap - RETURN" RETURN

    print_status "Fetching gum ${GUM_VERSION} (${_arch}) from GitHub releases..."
    if ! curl --proto '=https' --tlsv1.2 --fail --silent --show-error \
              --connect-timeout 10 --max-time 30 -L \
              -o "$_tmp/$_tarball" "$GUM_GH_RELEASE/$_tarball"; then
        print_warning "gum tarball download failed"
        return 1
    fi

    # Two independent verification layers, both MUST pass when present:
    #   1. Pinned SHA256 (local trust anchor — attacker must compromise both upstream artifact AND this script).
    #   2. cosign verify-blob of upstream `checksums.txt` (defense-in-depth; degrades to layer 1 only if cosign absent).
    local _got
    _got=$(sha256sum "$_tmp/$_tarball" | awk '{print $1}')
    if [ "$_got" != "$_hash_pin" ]; then
        print_error "SHA256 mismatch on $_tarball"
        print_error "  got:    $_got"
        print_error "  expect: $_hash_pin"
        return 1
    fi

    if command -v cosign >/dev/null 2>&1; then
        curl --proto '=https' --tlsv1.2 --fail --silent --show-error --connect-timeout 10 --max-time 30 -L \
             -o "$_tmp/checksums.txt"     "$GUM_GH_RELEASE/checksums.txt"     || return 1
        curl --proto '=https' --tlsv1.2 --fail --silent --show-error --connect-timeout 10 --max-time 30 -L \
             -o "$_tmp/checksums.txt.sigstore.json" "$GUM_GH_RELEASE/checksums.txt.sigstore.json" || return 1
        if ! ( cd "$_tmp" && cosign verify-blob \
                  --bundle checksums.txt.sigstore.json \
                  --certificate-identity 'https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main' \
                  --certificate-oidc-issuer 'https://token.actions.githubusercontent.com' \
                  --certificate-github-workflow-repository charmbracelet/gum \
                  checksums.txt >/dev/null 2>&1 ); then
            print_error "cosign verification of upstream checksums.txt failed"
            return 1
        fi
        # Cross-check: pinned hash must match Charm's cosign-signed checksums.txt (catches desynced pin).
        if ! grep -qE "^${_hash_pin}  ${_tarball}\$" "$_tmp/checksums.txt"; then
            print_error "Pinned SHA256 is not present in cosign-verified checksums.txt for $_tarball"
            print_error "  pinned: $_hash_pin"
            print_error "  upstream values (filtered):"
            grep " ${_tarball}\$" "$_tmp/checksums.txt" | sed 's/^/    /' >&2 || true
            return 1
        fi
    fi

    # Charm tarball nests `gum_${VER}_${arch}/gum` — strip leading dir, restrict to known path.
    if ! tar -xzf "$_tmp/$_tarball" -C "$_tmp" --strip-components=1 \
         "gum_${GUM_VERSION}_${_arch}/gum" 2>/dev/null; then
        # Fallback: full extract + locate, in case Charm changes layout.
        tar -xzf "$_tmp/$_tarball" -C "$_tmp" || return 1
        local _found
        _found=$(find "$_tmp" -maxdepth 3 -name gum -type f 2>/dev/null | head -1)
        if [ -n "$_found" ] && [ "$_found" != "$_tmp/gum" ]; then
            mv "$_found" "$_tmp/gum"
        fi
    fi
    [ -f "$_tmp/gum" ] || { print_warning "gum binary not found in tarball"; return 1; }
    chmod 0755 "$_tmp/gum"

    # Hand tempdir to script-wide EXIT trap; put gum on PATH.
    _GUM_EPHEMERAL_DIR="$_tmp"
    PATH="$_tmp:$PATH"
    export PATH
    trap - RETURN
    return 0
}

# install_newt_silent() removed in 1.6.10~rc6 — installer never installs whiptail.
# Uses pre-existing whiptail when present, otherwise plain-read. Zero-pkgmgr-trace.

# Pick a UTF-8 locale so whiptail/newt render multibyte glyphs (sudo strips LANG).
# Silent give-up on Alpine/busybox where none of the candidates are installed.
_tui_force_utf8_locale() {
    # If we already have a UTF-8 locale, nothing to do.
    case "${LC_ALL:-${LANG:-}}" in
        *.UTF-8|*.utf8|*.UTF8) return 0 ;;
    esac
    local cand have
    have=$(locale -a 2>/dev/null || true)
    for cand in C.UTF-8 C.utf8 en_US.UTF-8 en_US.utf8 en_GB.UTF-8 en_GB.utf8; do
        if printf '%s\n' "$have" | grep -qxiF "$cand"; then
            export LC_ALL="$cand" LANG="$cand"
            return 0
        fi
    done
    return 1
}

# Probe whether the controlling terminal answers control-sequence queries.
# gum (bubbletea) queries the terminal on every prompt — Primary Device
# Attributes / background color — and waits for the reply before drawing.
# Terminals that never answer (some VM consoles, serial links, ssh through
# certain proxies) make each of the installer's ~25 gum prompts stall for the
# query timeout, so the whole TUI feels seconds-slow per screen. whiptail
# issues no such query. Detect the unresponsive case ONCE here (cost: one
# ~1s timeout, only on a terminal that would otherwise stall every prompt)
# so tui_init can skip the gum tier and fall through to whiptail.
# Returns 0 = terminal answered, 1 = no answer / probe unavailable.
_tui_terminal_answers_queries() {
    [ -e /dev/tty ] || return 1
    local _saved _reply="" _da1_end="c"
    _saved=$(stty -g </dev/tty 2>/dev/null) || return 1
    # Raw, no echo — so the DA1 reply lands in `read`, not on screen.
    stty -echo -icanon min 0 time 0 </dev/tty 2>/dev/null || { stty "$_saved" </dev/tty 2>/dev/null; return 1; }
    # ESC[c = Primary Device Attributes request. Any VT100-class terminal
    # answers `ESC[?…c`; bubbletea uses this exact reply as its sync sentinel.
    printf '\033[c' >/dev/tty 2>/dev/null
    IFS= read -r -t 1 -d "$_da1_end" _reply </dev/tty 2>/dev/null
    stty "$_saved" </dev/tty 2>/dev/null
    [ -n "$_reply" ]
}

# Pick TUI mode (gum → whiptail → plain read) and export NEWT_COLORS.
# Must run after detect_os() sets $DISTRO_ID.
tui_init() {
    GUM_AVAILABLE="no"
    WHIPTAIL_AVAILABLE="no"

    # --no-tui or BW_INSTALL_TUI=no — never use any TUI
    if [ "$USE_TUI" = "no" ]; then
        return 0
    fi

    # Non-interactive mode — no prompts, no TUI either
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        return 0
    fi

    # Stdin must be a TTY — otherwise `curl … | bash` silently picks defaults.
    if [ ! -t 0 ]; then
        print_error "No TTY detected on stdin (likely piped install)."
        print_error "Interactive installation cannot proceed."
        print_error "Either re-run from a real terminal, or use:"
        print_error "    $0 --yes [other-flags]"
        print_error "to drive the installer non-interactively from CLI flags/env vars."
        exit 1
    fi

    # TERM=dumb (or unset) — neither gum nor whiptail render well; plain read
    if [ -z "${TERM:-}" ] || [ "$TERM" = "dumb" ]; then
        if [ "$USE_TUI" = "yes" ]; then
            print_error "TERM is '${TERM:-unset}'; no TUI can render. Re-run without --tui."
            exit 1
        fi
        return 0
    fi

    # Tier 1: gum (inline prompts) — PATH or ephemeral GH release fetch.
    # Only on terminals that answer control-sequence queries: gum stalls on
    # every prompt waiting for query replies a silent terminal never sends.
    # Probing first also skips a pointless gum download on such terminals.
    if _tui_terminal_answers_queries; then
        if command -v gum >/dev/null 2>&1; then
            GUM_AVAILABLE="yes"
        elif install_gum_silent; then
            GUM_AVAILABLE="yes"
        fi
    fi

    # Tier 2: whiptail — used only when pre-installed (we don't install it; zero-pkgmgr-trace).
    if command -v whiptail >/dev/null 2>&1; then
        WHIPTAIL_AVAILABLE="yes"
    fi

    if [ "$GUM_AVAILABLE" = "no" ] && [ "$WHIPTAIL_AVAILABLE" = "no" ]; then
        if [ "$USE_TUI" = "yes" ]; then
            print_error "Neither gum nor whiptail could be installed and --tui was requested."
            exit 1
        fi
        print_warning "No TUI available; falling back to plain text prompts."
        return 0
    fi

    # Force UTF-8 — whiptail needs it for multibyte glyphs (sudo strips LANG).
    if ! _tui_force_utf8_locale; then
        # Only warn for whiptail tier; gum degrades to ASCII silently.
        if [ "$GUM_AVAILABLE" = "no" ] && [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
            print_warning "No UTF-8 locale available; whiptail glyphs may render incorrectly."
        fi
    fi
    # Pick cursor / section glyphs after the locale has been (possibly)
    # upgraded so PuTTY-without-Unicode operators still get a legible TUI.
    _tui_pick_glyphs

    # BunkerWeb palette for the whiptail tier — only relevant when gum is
    # unavailable and we fall back to newt. newt only consumes 16 ANSI
    # colors, so brand hexes (#0b354a/#2eac68) map to their closest
    # ANSI equivalents. gum reads hex directly per-call via --foreground etc.
    if [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        export NEWT_COLORS='
root=white,blue
window=white,black
shadow=,black
border=brightblue,black
title=brightcyan,black
button=black,brightgreen
actbutton=white,brightgreen
checkbox=brightblue,black
actcheckbox=black,brightgreen
entry=white,black
disentry=gray,black
label=brightblue,black
listbox=white,black
actlistbox=black,brightgreen
sellistbox=black,brightgreen
actsellistbox=white,brightblue
textbox=white,black
acttextbox=black,brightgreen
helpline=white,blue
roottext=brightblue,white
emptyscale=,black
fullscale=,brightgreen
'
    fi
}

# Normalize a TUI tool's exit code to 0=ok, 1=cancel/no.
# gum exits 130 on Ctrl-C/ESC, whiptail exits 1 on No and 255 on ESC.
# Any other non-zero is treated as cancel + logged as unexpected.
_tui_normalize_rc() {
    case "$1" in
        0)        return 0 ;;
        1|130|255) return 1 ;;
        *) print_warning "TUI helper unexpected exit code: $1"; return 1 ;;
    esac
}

_tui_expand_newlines() {
    local _value="$1"
    printf '%s' "${_value//\\n/$'\n'}"
}

# Echo a one-line scrollback trace for a TUI answer. Stays on stderr so $(...) captures stay clean.
# Args: $1 = label, $2 = answer (caller redacts secrets).
_tui_log_choice() {
    local label="$1" answer="$2"
    # %b expands the \033 escapes baked into BLUE/etc. Brackets+BOLD reinforce color for color-blind operators.
    printf '   %b▸%b %b%s%b %b%b[%s]%b\n' \
        "${BLUE}" "${NC}" \
        "${YELLOW}" "${label}:" "${NC}" \
        "${BOLD}" "${GREEN}" "${answer}" "${NC}" >&2
}

# Dialog box width clamped to the terminal: capped at 78, 6-col margin on narrow
# terms, floor of 40. Single source for the gum/whiptail box sizing.
_tui_box_width() {
    local _w
    _w=$(tput cols 2>/dev/null || echo 80)
    _w=$(( _w > 84 ? 78 : _w - 6 ))
    [ "$_w" -lt 40 ] && _w=40
    printf '%s' "$_w"
}

# Render multi-line explanatory text before a tui_yesno/tui_menu. gum confirm crops on narrow terms,
# so we wrap via `fold -s` (gum style doesn't word-wrap on its own).
_tui_explain() {
    local body
    body=$(_tui_expand_newlines "$1")
    # Skip empty body — would render an empty rounded box under gum.
    [ -n "$body" ] || return 0
    local _box_w _wrap_w
    _box_w=$(_tui_box_width)
    # Wrap = box - 4 (2 border + 2 pad).
    _wrap_w=$(( _box_w - 4 ))
    [ "$_wrap_w" -lt 36 ] && _wrap_w=36

    local _wrapped
    if command -v fold >/dev/null 2>&1; then
        _wrapped=$(printf '%s' "$body" | fold -s -w "$_wrap_w")
    else
        _wrapped="$body"
    fi

    if [ "$GUM_AVAILABLE" = "yes" ] && command -v gum >/dev/null 2>&1; then
        gum style --margin "0 0 1 0" --padding "0 1" \
            --border rounded --border-foreground "#2eac68" \
            --width "$_box_w" \
            "$_wrapped" >&2
    else
        printf '%s\n' "$_wrapped" >&2
    fi
}

# tui_yesno TITLE PROMPT DEFAULT(yes|no) — 0 Yes, 1 No/Cancel/ESC.
tui_yesno() {
    local title="$1" prompt="$2" default="${3:-yes}"
    prompt=$(_tui_expand_newlines "$prompt")
    local _rc=0 _final
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        local _gum_default
        [ "$default" = "no" ] && _gum_default=false || _gum_default=true
        gum confirm "$prompt" --default="$_gum_default" \
            --prompt.foreground "#2eac68" \
            --affirmative "Yes" --negative "No" || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then _rc=1; fi
    elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        local defarg=""
        [ "$default" = "no" ] && defarg="--defaultno"
        whiptail --backtitle "$TUI_BACKTITLE" --title "$title" \
                 $defarg --yesno "$prompt" 12 70 || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then _rc=1; fi
    else
        local hint reply
        if [ "$default" = "no" ]; then hint="[y/N]"; else hint="[Y/n]"; fi
        while true; do
            # Prompt on stderr so $(tui_yesno …) captures nothing.
            echo -e "${YELLOW}${prompt} ${hint}:${NC} " >&2
            IFS= read -r reply
            case "${reply:-}" in
                [Yy]*) _rc=0; break ;;
                [Nn]*) _rc=1; break ;;
                "")    [ "$default" = "no" ] && _rc=1 || _rc=0; break ;;
                *)     echo "Please answer yes (y) or no (n)." >&2 ;;
            esac
        done
    fi
    [ "$_rc" -eq 0 ] && _final="Yes" || _final="No"
    _tui_log_choice "$title" "$_final"
    return "$_rc"
}

# tui_input TITLE PROMPT [DEFAULT] — echoes value on stdout, 1 on Cancel.
tui_input() {
    local title="$1" prompt="$2" default="${3:-}"
    prompt=$(_tui_expand_newlines "$prompt")
    local _rc=0 _value=""
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        # --value pre-fills, --placeholder only when no default.
        local _gum_args=(--header "$prompt"
                         --prompt "${TUI_CURSOR_GLYPH} "
                         --prompt.foreground "#2eac68")
        if [ -n "$default" ]; then
            _gum_args+=(--value "$default")
        else
            _gum_args+=(--placeholder "Type here...")
        fi
        _value=$(gum input "${_gum_args[@]}") || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then
            return 1
        fi
    elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        _value=$(whiptail --backtitle "$TUI_BACKTITLE" --title "$title" \
                          --inputbox "$prompt" 12 70 "$default" \
                          3>&1 1>&2 2>&3) || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then
            return 1
        fi
    else
        local reply
        if [ -n "$default" ]; then
            echo -e "${YELLOW}${prompt} [${default}]:${NC} " >&2
        else
            echo -e "${YELLOW}${prompt}:${NC} " >&2
        fi
        IFS= read -r reply
        _value=${reply:-$default}
    fi
    _tui_log_choice "$title" "${_value:-<empty>}"
    printf '%s' "$_value"
    return 0
}

# tui_password TITLE PROMPT — echoes password on stdout, 1 on Cancel.
# Security:
#   - gum/whiptail args appear in `ps` — NEVER pass a default password positionally.
#   - Keystrokes fully hidden (bullets on gum 0.17, masked on whiptail). No insecure-display flag.
#   - xtrace disabled inline + restored on every return path. NO `trap … RETURN`:
#     bash 4's RETURN trap fires on every nested return (incl. _tui_normalize_rc),
#     re-enabling xtrace BEFORE `printf '%s' "$_result"` would leak the password.
#   - Caller hygiene: a parent shell with `set -x` still traces `var=$(tui_password …)`.
#     For full secrecy under xtrace, wrap the call site itself in `set +x`/`set -x`.
tui_password() {
    local title="$1" prompt="$2"
    prompt=$(_tui_expand_newlines "$prompt")
    local _had_xtrace=0
    case $- in *x*) _had_xtrace=1; set +x ;; esac
    local _result _rc=0
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        # gum --password: bullets only, never echoes, never argv.
        _result=$(gum input --password \
                            --header "$prompt" \
                            --prompt "${TUI_CURSOR_GLYPH} " \
                            --prompt.foreground "#2eac68") || _rc=$?
    elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        _result=$(whiptail --backtitle "$TUI_BACKTITLE" --title "$title" \
                           --passwordbox "$prompt" 12 70 3>&1 1>&2 2>&3) || _rc=$?
    else
        local reply
        echo -e "${YELLOW}${prompt}:${NC} " >&2
        IFS= read -r -s reply
        echo >&2
        _result=$reply
        _rc=0
    fi
    # Inline cancel check (no function call — keeps xtrace disabled across rc eval).
    case "$_rc" in
        0)        : ;;
        1|130|255)
            _result=""
            _tui_log_choice "$title" "<cancelled>"
            [ "$_had_xtrace" -eq 1 ] && set -x
            return 1
            ;;
        *) print_warning "TUI helper unexpected exit code: $_rc"
           _result=""
           [ "$_had_xtrace" -eq 1 ] && set -x
           return 1 ;;
    esac
    # NEVER echo the password — fixed-length mask only.
    if [ -z "$_result" ]; then
        _tui_log_choice "$title" "<empty — auto-generate>"
    else
        _tui_log_choice "$title" "******** (${#_result} chars)"
    fi
    printf '%s' "$_result"
    [ "$_had_xtrace" -eq 1 ] && set -x
    return 0
}

# tui_menu TITLE PROMPT DEFAULT_TAG TAG1 DESC1 [TAG2 DESC2 ...] — echoes tag, 1 on Cancel.
# Fallback: numbered list on stderr (kept out of $(...) captures).
tui_menu() {
    local title="$1" prompt="$2" default_tag="$3"
    prompt=$(_tui_expand_newlines "$prompt")
    shift 3
    # Items come in (tag, desc) pairs — odd count = dropped description (whiptail would silently mis-render).
    if [ $(( $# % 2 )) -ne 0 ]; then
        print_error "tui_menu: odd argument count ($#) — every tag needs a description."
        return 2
    fi
    local i=1 tag desc default_idx=1 default_label="" tags=() descs=()
    while [ $# -ge 2 ]; do
        tag="$1"; desc="$2"; shift 2
        tags+=("$tag"); descs+=("$desc")
        if [ "$tag" = "$default_tag" ]; then
            default_idx=$i
            default_label="$desc"
        fi
        i=$((i + 1))
    done

    if [ "$GUM_AVAILABLE" = "yes" ]; then
        # gum choose returns the label — map back to tag.
        # --selected only when default_label matches an item (gum 0.17 warns on empty match).
        local _gum_args=(
            --header        "$prompt"
            --cursor        "${TUI_CURSOR_GLYPH} "
            --cursor.foreground "#2eac68"
        )
        if [ -n "$default_label" ]; then
            _gum_args+=(--selected "$default_label")
        fi
        local _gum_out _rc=0
        _gum_out=$(gum choose "${_gum_args[@]}" "${descs[@]}") || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then
            return 1
        fi
        local _idx
        for ((_idx=0; _idx<${#descs[@]}; _idx++)); do
            if [ "${descs[$_idx]}" = "$_gum_out" ]; then
                _tui_log_choice "$title" "$_gum_out"
                printf '%s' "${tags[$_idx]}"
                return 0
            fi
        done
        # Hard error on lookup miss — callers must distinguish "picked default" from "gum returned garbage".
        print_warning "tui_menu: gum returned an unrecognised label: $_gum_out"
        return 1
    fi

    if [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        local item_count=${#tags[@]}
        # Rebuild flat (tag desc tag desc ...) array for whiptail
        local _wt_args=() _i
        for ((_i=0; _i<item_count; _i++)); do
            _wt_args+=("${tags[$_i]}" "${descs[$_i]}")
        done
        local _wt_out _rc=0
        _wt_out=$(whiptail --backtitle "$TUI_BACKTITLE" --title "$title" \
                           --default-item "$default_tag" \
                           --menu "$prompt" $((10 + item_count)) 78 "$item_count" \
                           "${_wt_args[@]}" 3>&1 1>&2 2>&3) || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then
            return 1
        fi
        # Tag → desc lookup for scrollback log.
        local _wt_idx _wt_label="$_wt_out"
        for ((_wt_idx=0; _wt_idx<${#tags[@]}; _wt_idx++)); do
            if [ "${tags[$_wt_idx]}" = "$_wt_out" ]; then
                _wt_label="${descs[$_wt_idx]}"
                break
            fi
        done
        _tui_log_choice "$title" "$_wt_label"
        printf '%s' "$_wt_out"
        return 0
    fi
    {
        echo -e "${YELLOW}${prompt}${NC}"
        for ((i=0; i<${#tags[@]}; i++)); do
            printf "  %d) %s\n" "$((i + 1))" "${descs[$i]}"
        done
    } >&2
    local reply
    while true; do
        echo -e "${YELLOW}Select option [${default_idx}]:${NC} " >&2
        IFS= read -r reply
        reply="${reply:-$default_idx}"
        if [[ "$reply" =~ ^[0-9]+$ ]] && [ "$reply" -ge 1 ] && [ "$reply" -le "${#tags[@]}" ]; then
            _tui_log_choice "$title" "${descs[$((reply - 1))]}"
            printf '%s' "${tags[$((reply - 1))]}"
            return 0
        fi
        echo "Invalid option. Please choose a number between 1 and ${#tags[@]}." >&2
    done
}

# tui_checklist TITLE PROMPT DEFAULT_TAGS TAG1 DESC1 [TAG2 DESC2 ...] — multi-select.
# DEFAULT_TAGS is a space-separated list of preselected tags. Echoes the chosen tags, one per line,
# in list order (nothing when none is chosen); 1 on Cancel. Descriptions must not contain commas (gum --selected).
# Fallback: numbered list on stderr; answer = numbers split by spaces or commas, empty keeps the defaults.
tui_checklist() {
    local title="$1" prompt="$2" default_tags=" $3 "
    prompt=$(_tui_expand_newlines "$prompt")
    shift 3
    if [ $(( $# % 2 )) -ne 0 ]; then
        print_error "tui_checklist: odd argument count ($#) — every tag needs a description."
        return 2
    fi
    local i tag desc tags=() descs=() on=()
    while [ $# -ge 2 ]; do
        tag="$1"; desc="$2"; shift 2
        tags+=("$tag"); descs+=("$desc")
        case "$default_tags" in *" $tag "*) on+=(1) ;; *) on+=(0) ;; esac
    done

    local _picked=() _labels=""

    if [ "$GUM_AVAILABLE" = "yes" ]; then
        # gum choose prints the chosen labels, one per line, in list order — map back to tags.
        # gum 2.0.2 toggles with x (space does nothing); the caller's prompt carries no key hint.
        local _gum_args=(
            --no-limit
            --header        "$prompt (x toggles, enter confirms)"
            --cursor        "${TUI_CURSOR_GLYPH} "
            --cursor.foreground "#2eac68"
        )
        local _sel=""
        for ((i=0; i<${#tags[@]}; i++)); do
            [ "${on[$i]}" = 1 ] && _sel+="${_sel:+,}${descs[$i]}"
        done
        [ -n "$_sel" ] && _gum_args+=(--selected "$_sel")
        local _gum_out _rc=0 _line
        _gum_out=$(gum choose "${_gum_args[@]}" "${descs[@]}") || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then
            return 1
        fi
        while IFS= read -r _line; do
            [ -n "$_line" ] || continue
            for ((i=0; i<${#descs[@]}; i++)); do
                if [ "${descs[$i]}" = "$_line" ]; then _picked+=("$i"); break; fi
            done
        done <<< "$_gum_out"
    elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        local _wt_args=() _wt_out _rc=0 _line
        for ((i=0; i<${#tags[@]}; i++)); do
            _wt_args+=("${tags[$i]}" "${descs[$i]}" "$([ "${on[$i]}" = 1 ] && echo ON || echo OFF)")
        done
        _wt_out=$(whiptail --backtitle "$TUI_BACKTITLE" --title "$title" --separate-output \
                           --checklist "$prompt (space toggles, enter confirms)" $((10 + ${#tags[@]})) 78 "${#tags[@]}" \
                           "${_wt_args[@]}" 3>&1 1>&2 2>&3) || _rc=$?
        if ! _tui_normalize_rc "$_rc"; then
            return 1
        fi
        while IFS= read -r _line; do
            [ -n "$_line" ] || continue
            for ((i=0; i<${#tags[@]}; i++)); do
                if [ "${tags[$i]}" = "$_line" ]; then _picked+=("$i"); break; fi
            done
        done <<< "$_wt_out"
    else
        local _defaults=""
        {
            echo -e "${YELLOW}${prompt}${NC}"
            for ((i=0; i<${#tags[@]}; i++)); do
                if [ "${on[$i]}" = 1 ]; then
                    printf "  %d) [x] %s\n" "$((i + 1))" "${descs[$i]}"
                    _defaults+="${_defaults:+ }$((i + 1))"
                else
                    printf "  %d) [ ] %s\n" "$((i + 1))" "${descs[$i]}"
                fi
            done
        } >&2
        local reply _tok _ok _seen
        while true; do
            echo -e "${YELLOW}Select options, numbers separated by spaces or commas [${_defaults:-none}]:${NC} " >&2
            IFS= read -r reply
            reply="${reply//,/ }"
            [ -n "${reply//[[:space:]]/}" ] || reply="$_defaults"
            _ok=1; _seen=" "
            for _tok in $reply; do
                if [[ "$_tok" =~ ^[0-9]+$ ]] && [ "$_tok" -ge 1 ] && [ "$_tok" -le "${#tags[@]}" ]; then
                    _seen+="$_tok "
                else
                    _ok=0; break
                fi
            done
            if [ "$_ok" = 1 ]; then
                for ((i=0; i<${#tags[@]}; i++)); do
                    case "$_seen" in *" $((i + 1)) "*) _picked+=("$i") ;; esac
                done
                break
            fi
            echo "Invalid answer. Use numbers between 1 and ${#tags[@]}, separated by spaces or commas." >&2
        done
    fi

    # Whatever the tier, emit in list order (gum and whiptail already do; the loop keeps one rule).
    local _idx _out=""
    for ((i=0; i<${#tags[@]}; i++)); do
        for _idx in "${_picked[@]}"; do
            if [ "$_idx" = "$i" ]; then
                _out+="${tags[$i]}"$'\n'
                _labels+="${_labels:+, }${descs[$i]}"
                break
            fi
        done
    done
    _tui_log_choice "$title" "${_labels:-<none>}"
    printf '%s' "$_out"
    return 0
}

# tui_msgbox TITLE TEXT [HEIGHT] — blocking ack dialog. Auto-sized height (clamped to term), --scrolltext.
# Fallback: prints + waits for Enter, all output on stderr ($(...) safe).
tui_msgbox() {
    local title="$1" text="$2" height="${3:-}"
    text=$(_tui_expand_newlines "$text")
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        # Rounded box + 1-keystroke wait. Body inherits terminal default — navy collapses on dark themes.
        local _box_w
        _box_w=$(_tui_box_width)
        local _bordered_title
        _bordered_title=$(gum style --bold --foreground "#2eac68" "$title")
        gum style \
            --border rounded --padding "0 1" \
            --border-foreground "#2eac68" \
            --width "$_box_w" \
            "$(printf '%s\n\n%s' "$_bordered_title" "$text")"
        gum input --placeholder "Press Enter to continue" \
                  --prompt "" >/dev/null 2>&1 || true
        return 0
    fi
    if [ -z "$height" ]; then
        local _lines _term_h _max_h
        _lines=$(printf '%s' "$text" | awk 'END {print NR}')
        _term_h=$(tput lines 2>/dev/null || echo 24)
        _max_h=$(( _term_h - 2 ))
        [ "$_max_h" -lt 10 ] && _max_h=10
        height=$(( _lines + 7 ))
        [ "$height" -lt 8 ]         && height=8
        [ "$height" -gt "$_max_h" ] && height="$_max_h"
    fi
    if [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        whiptail --backtitle "$TUI_BACKTITLE" --title "$title" \
                 --scrolltext --msgbox "$text" "$height" 78
        return 0
    fi
    print_warning "$title" >&2
    echo "$text" >&2
    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        echo -e "${YELLOW}Press Enter to continue...${NC}" >&2
        IFS= read -r _
    fi
}

# tui_section TITLE [SUBTITLE] — gum: bold green marker; whiptail: no-op; fallback: "===" banner.
# Subtitle pre-wrapped (gum style doesn't word-wrap).
tui_section() {
    local title="$1" subtitle="${2:-}"
    subtitle=$(_tui_expand_newlines "$subtitle")
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        printf '\n' >&2
        gum style --bold --foreground "#2eac68" "${TUI_SECTION_GLYPH} $title" >&2
        if [ -n "$subtitle" ]; then
            local _term_w _sub_w _sub
            _term_w=$(tput cols 2>/dev/null || echo 80)
            _sub_w=$(( _term_w - 4 ))
            [ "$_sub_w" -lt 36 ] && _sub_w=36
            if command -v fold >/dev/null 2>&1; then
                _sub=$(printf '%s' "$subtitle" | fold -s -w "$_sub_w")
            else
                _sub="$subtitle"
            fi
            # Body inherits terminal default (avoid navy collapse on dark themes); 2-sp indent for nesting.
            printf '%s\n' "$_sub" | sed 's/^/  /' | gum style --faint >&2
        fi
        return 0
    fi
    [ "$WHIPTAIL_AVAILABLE" = "yes" ] && return 0
    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}$title${NC}"
    echo -e "${BLUE}========================================${NC}"
    if [ -n "$subtitle" ]; then
        if command -v fold >/dev/null 2>&1; then
            printf '%s\n' "$subtitle" | fold -s -w "$(($(tput cols 2>/dev/null || echo 80) - 4))"
        else
            echo "$subtitle"
        fi
    fi
}

# tui_infobox TITLE TEXT — non-blocking status line.
tui_infobox() {
    local title="$1" text="$2"
    text=$(_tui_expand_newlines "$text")
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        gum style --foreground "#2eac68" "${TUI_SECTION_GLYPH} $title — $text" >&2
        return 0
    fi
    if [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        whiptail --backtitle "$TUI_BACKTITLE" --title "$title" --infobox "$text" 8 70
        return 0
    fi
    print_status "$title — $text"
}
# ---------------------------------------------------------------------------

set_config_kv() {
    local config_file="$1"
    local key="$2"
    local value="$3"

    # Use ENVIRON[] not `awk -v` — `-v` interprets backslash escapes (`\n`, `\\`) and corrupts
    # values with literal backslashes (e.g. Redis password `my\npass`). ENVIRON passes raw bytes.
    if grep -q "^${key}=" "$config_file"; then
        local tmp
        tmp=$(mktemp "${config_file}.XXXXXX") || return 1
        BW_SCKV_VALUE="$value" awk -v key="$key" '
            BEGIN { pat = "^" key "="; value = ENVIRON["BW_SCKV_VALUE"] }
            $0 ~ pat { print key "=" value; replaced=1; next }
            { print }
        ' "$config_file" > "$tmp" || { rm -f "$tmp"; return 1; }
        # Preserve original mode/owner.
        chmod --reference="$config_file" "$tmp" 2>/dev/null || chmod 660 "$tmp" 2>/dev/null || true
        chown --reference="$config_file" "$tmp" 2>/dev/null || chown root:nginx "$tmp" 2>/dev/null || true
        mv -f "$tmp" "$config_file"
    else
        printf '%s=%s\n' "$key" "$value" >> "$config_file"
    fi
}

ensure_config_file() {
    local config_file="$1"

    if [ ! -d /etc/bunkerweb ]; then
        # 755 dir — world-traversable so nginx group can reach the files.
        mkdir -p /etc/bunkerweb
    fi

    # Atomic restrictive creation: `touch` + `chmod 660` leaves a world-readable window under umask 022.
    # umask 027 subshell creates at 0640 from the first syscall; final mode 0660 root:nginx via chmod below.
    if [ ! -f "$config_file" ]; then
        ( umask 027 && : > "$config_file" )
    fi

    chown root:nginx "$config_file" 2>/dev/null || true
    chmod 660 "$config_file" 2>/dev/null || true
}
