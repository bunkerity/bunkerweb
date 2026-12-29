#!/bin/bash

# BunkerWeb Easy Install Script
# Automatically installs BunkerWeb on supported Linux distributions

set -e

# Skip debconf prompts; fatal under --quiet/CI. Ignored on dnf-based systems.
export DEBIAN_FRONTEND=noninteractive

# curl, wget and package tools need lowercase proxy variables; explicit lowercase values take precedence.
_bw_xtrace_was_on=no
case $- in *x*) _bw_xtrace_was_on=yes; set +x ;; esac
export http_proxy="${http_proxy-${HTTP_PROXY:-}}"
export https_proxy="${https_proxy-${HTTPS_PROXY:-}}"
export no_proxy="${no_proxy-${NO_PROXY:-}}"
if [ "$_bw_xtrace_was_on" = yes ]; then set -x; fi
unset _bw_xtrace_was_on

# Registry of 0600 secret tempfiles wiped on every exit path (DB option files, PGPASSFILE, etc.).
declare -a _BW_SECRET_TMPFILES=()
_bw_register_secret_tmpfile() {
    _BW_SECRET_TMPFILES+=("$1")
}
# Securely delete one path (shred, falling back to rm). Never fails the caller.
_bw_shred() {
    shred -u "$1" 2>/dev/null || rm -f "$1" 2>/dev/null || true
}
# Create a registered 0600 tempfile and echo its path; returns 1 if mktemp fails.
# Centralizes the 0600 guarantee for every credential-bearing tempfile.
_bw_mk_secret_tmpfile() {
    local _t
    _t=$(mktemp "${1:-/tmp/bw-secret.XXXXXX}") || return 1
    chmod 600 "$_t" 2>/dev/null || true
    _bw_register_secret_tmpfile "$_t"
    printf '%s' "$_t"
}
_bw_wipe_secret_tmpfiles() {
    local _f
    for _f in "${_BW_SECRET_TMPFILES[@]:-}"; do
        [ -n "$_f" ] || continue
        [ -e "$_f" ] && _bw_shred "$_f"
    done
    _BW_SECRET_TMPFILES=()
}

_BW_RPM_LOCK_BACKUP=""
declare -a _BW_APT_UPGRADE_HOLDS=()
# Native upgrade recovery state. PHASE: "" (idle) → stopping → installing → installed.
_BW_UPGRADE_PHASE=""
_BW_UPGRADE_RESTART=""
_BW_UPGRADE_FAMILY="" _BW_UPGRADE_OLD_STATE="" _BW_UPGRADE_NEW_BW="" _BW_UPGRADE_NEW_NGINX=""

# EXIT hook — runs on every exit path (normal, error, signal). Keep callees idempotent.
_bw_install_cleanup() {
    local _upgrade_state=""
    case "$_BW_UPGRADE_PHASE" in
        stopping | installing) _upgrade_state=$(_upgrade_package_state) ;;
        installed) _upgrade_state=new ;;
    esac
    if [ "$_upgrade_state" = unknown ]; then
        # Partial package transaction: guessing could make it worse. Leave units and pins as they are.
        _upgrade_print_recovery
    else
        if [ "${#_BW_APT_UPGRADE_HOLDS[@]}" -gt 0 ]; then
            apt-mark hold "${_BW_APT_UPGRADE_HOLDS[@]}" || print_error "Could not restore the original APT holds."
        fi
        if [ -n "$_BW_RPM_LOCK_BACKUP" ]; then
            if _restore_upgrade_rpm_locks && [ "$_upgrade_state" = new ]; then
                print_warning "The versionlocks for bunkerweb and nginx now name the previous versions while the new ones are installed. Run: dnf versionlock delete bunkerweb nginx && dnf versionlock add bunkerweb nginx"
            fi
        fi
        # Also after the install: an interrupt while re-pinning or restarting leaves units down. The restart
        # loop empties the list, so a normal run starts nothing here.
        case "$_BW_UPGRADE_PHASE" in
            stopping | installing | installed)
                case "$_upgrade_state $_BW_UPGRADE_RESTART" in new*bunkerweb-api*) _upgrade_drop_refused_api || true ;; esac
                _upgrade_restart_stopped
                ;;
        esac
    fi
    # Until recreation begins, restore the complete original upgrade configuration.
    if declare -F _docker_restore_upgrade_files >/dev/null 2>&1; then
        _docker_restore_upgrade_files || true
    fi
    # Wipe plaintext credential tempfiles first.
    _bw_wipe_secret_tmpfiles
    # _gum_cleanup defined later; guard against early-exit.
    if declare -F _gum_cleanup >/dev/null 2>&1; then
        _gum_cleanup
    fi
}
trap _bw_install_cleanup EXIT

# Graceful Ctrl+C / SIGTERM handler — prints one ack line, exits 128+sig so wrappers can detect cause.
# Clear handlers FIRST to prevent re-entry on a second Ctrl+C between warning and exit.
_bw_install_interrupt() {
    local signal="${1:-INT}"
    trap - INT TERM HUP QUIT
    # Move past any half-rendered TUI line.
    printf '\n' >&2
    if declare -F print_warning >/dev/null 2>&1; then
        if [ -f "${_BW_STATE_FILE:-}" ]; then
            print_warning "Installation aborted (SIG${signal}). Progress was saved — re-run the installer and it will offer to resume."
        else
            print_warning "Installation aborted (SIG${signal}). Partial state may remain — re-run the installer to start over."
        fi
    else
        printf 'Installation aborted (SIG%s).\n' "$signal" >&2
    fi
    # EXIT trap still runs after this exit and wipes secret tempfiles.
    case "$signal" in
        INT)  exit 130 ;;
        TERM) exit 143 ;;
        HUP)  exit 129 ;;
        QUIT) exit 131 ;;
        *)    exit 1   ;;
    esac
}
# Reset inherited "ignore" disposition (nohup/setsid/CI runners) so our handler installs.
trap - INT TERM HUP QUIT 2>/dev/null || true
trap '_bw_install_interrupt INT'  INT
trap '_bw_install_interrupt TERM' TERM
# SIGHUP: SSH disconnect — without handler some shells skip EXIT trap, leaking tempfiles.
trap '_bw_install_interrupt HUP'  HUP
trap '_bw_install_interrupt QUIT' QUIT
# Ignore SIGPIPE — benign when downstream closes stdin (e.g. `... | head`).
trap '' PIPE 2>/dev/null || true

# Colors — suppressed when neither stdout/stderr is a TTY, or NO_COLOR is set (https://no-color.org/).
# Single source of truth for all print_* / TUI plain-text helpers.
if { [ ! -t 1 ] && [ ! -t 2 ]; } || [ -n "${NO_COLOR:-}" ]; then
    RED=''
    GREEN=''
    YELLOW=''
    BLUE=''
    BOLD=''
    NC=''
else
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    BLUE='\033[0;34m'
    BOLD='\033[1m'
    NC='\033[0m'
fi

# Default values
# Hardcoded default version (immutable reference)
DEFAULT_BUNKERWEB_VERSION="1.7.0~alpha"
# Mutable effective version (can be overridden by --version)
BUNKERWEB_VERSION="$DEFAULT_BUNKERWEB_VERSION"
NGINX_VERSION=""

# NGINX bundled with the default BunkerWeb version; also the fallback for any
# BunkerWeb version absent from the dictionary below (pre-1.6, the current-default
# line, or newer-than-this-script). KEEP IN SYNC with src/linux/Dockerfile-*.
DEFAULT_NGINX_VERSION="1.30.9"

# BunkerWeb release (X.Y.Z) -> NGINX version its packages were compiled against.
# Each BunkerWeb Linux package ships NGINX dynamic modules built for one specific
# NGINX version; installing a mismatched NGINX makes the modules fail to load.
# resolve_nginx_version() strips pre-release suffixes (~rcN/-rcN) so a release
# candidate resolves to its X.Y.Z line. Only releases whose NGINX differs from
# DEFAULT_NGINX_VERSION are listed; releases on the current pin resolve via the
# fallback. When the default NGINX bumps, add the releases that were on the old
# default back here as explicit entries. KEEP IN SYNC with src/linux/Dockerfile-*.
declare -A _NGINX_VERSION_BY_BW=(
    [1.6.0]="1.26.3" [1.6.1]="1.26.3"
    [1.6.2]="1.28.0" [1.6.3]="1.28.0" [1.6.4]="1.28.0" [1.6.5]="1.28.0" [1.6.6]="1.28.0"
    [1.6.7]="1.28.1" [1.6.8]="1.28.2" [1.6.9]="1.28.2"
    [1.6.10]="1.30.1"
    [1.6.11]="1.30.2"
    [1.6.12]="1.30.3"
    [1.6.13]="1.30.4" [1.6.14]="1.30.4"
    [1.6.15]="1.30.5" [1.6.16]="1.30.5"
    [1.6.17]="1.30.6"
    [1.6.18]="1.30.7"
    [1.6.19]="1.30.8"
)
# Fedora lagged the common pin on these releases only (Fedora repo timing).
declare -A _NGINX_VERSION_BY_BW_FEDORA=(
    [1.6.2]="1.26.3" [1.6.8]="1.28.1" [1.6.11]="1.30.1"
    # 1.6.13: Fedora 43/44 lacked 1.30.4 at release time, so those packages shipped 1.30.3.
    [1.6.13]="1.30.3"
    # 1.6.17: Fedora 43/44 lacked 1.30.6 at release time, so those packages shipped 1.30.5.
    [1.6.17]="1.30.5"
    [1.6.18]="1.30.6"
    # 1.6.19: Fedora 44 lacked 1.30.8, so it shipped 1.30.7.
    [1.6.19]="1.30.7"
    # 1.6.20: Fedora 44 lacks 1.30.9, so it ships 1.30.8.
    [1.6.20]="1.30.8"
)

ENABLE_WIZARD=""
FORCE_INSTALL="no"
FORCE_TYPE_CHANGE="no"
DRY_RUN="no"
QUIET_MODE="no"
INTERACTIVE_MODE="yes"
CROWDSEC_INSTALL="no"
CROWDSEC_APPSEC_INSTALL="no"
CROWDSEC_API_KEY=""
REDIS_INSTALL="no"
REDIS_HOST_INPUT=""
REDIS_PORT_INPUT=""
REDIS_DATABASE_INPUT=""
REDIS_USERNAME_INPUT=""
REDIS_PASSWORD_INPUT=""
REDIS_SSL_INPUT=""
REDIS_SSL_VERIFY_INPUT=""
REDIS_BIND_INPUT=""
REDIS_AUTOPASS="yes"
REDIS_REQUIREPASS_LOCAL=""
REDIS_PASSWORD_GENERATED=""   # set to the value only when auto-generated (controls end-of-install print)
REDIS_FLAVOR=""               # "redis" | "valkey" — wire-compatible
REDIS_MAXMEMORY_MB=""         # 0 = unlimited; >0 = applied as <N>mb
REDIS_MAXMEMORY_POLICY="volatile-lru" # TTL-only eviction: protects permanent bans, evicts transient counters first
BROKER_INSTALL="yes"          # "no" skips the dedicated Celery broker (external broker managed elsewhere)
BROKER_URL_INPUT=""           # explicit CELERY_BROKER_URL; set → provision nothing locally
DB_INSTALL=""
DB_NAME_INPUT="bw_db"
DB_USER_INPUT="bunkerweb"
DB_PASSWORD_INPUT=""
DB_PASSWORD_GENERATED=""
DB_DSN_GENERATED=""
# External existing-DB inputs (DB_INSTALL=external). Engine: mariadb|mysql|postgresql.
DB_EXTERNAL_ENGINE=""
DB_HOST_INPUT=""
DB_PORT_INPUT=""
DB_SSL_INPUT=""
DB_SSL_VERIFY_INPUT=""
# yes = skip connectivity probe (DB only reachable from scheduler, not installer host).
DB_SKIP_PROBE="no"
UI_ADMIN_USERNAME_INPUT=""
UI_ADMIN_PASSWORD_INPUT=""
UI_ADMIN_PASSWORD_GENERATED=""
UI_ADMIN_CREATE=""
UI_SELFSIGNED_INPUT=""
# Web UI exposure (full only): "" -> ask/behind, "no" -> direct (own port), "yes" -> behind BunkerWeb.
UI_REVERSE_PROXY_INPUT=""
# Listen IPv4 for the UI (direct mode) and the bunkerweb-api service; "" -> sensible default at apply time.
UI_LISTEN_ADDR_INPUT=""
API_LISTEN_ADDR_INPUT=""
# Listen TCP port for the UI (direct) / API; "" -> service default (7000 / 8888).
UI_LISTEN_PORT_INPUT=""
API_LISTEN_PORT_INPUT=""
MANAGER_UI_DEFERRED=""
FULL_API_DEFERRED=""
# This run keeps postinstall from starting a full stack; configure_full_config starts it. Never saved.
FULL_START_DEFERRED=""
INSTALL_TYPE=""
BUNKERWEB_INSTANCES_INPUT=""
MANAGER_IP_INPUT=""
SERVER_IP_INPUT=""
RESOLVED_SERVER_IP=""
DNS_RESOLVERS_INPUT=""
# DNS providers offered by the install prompt. Google is offered but never part of a default.
DNS_DNS4EU_IPS="86.54.11.100 86.54.11.200"
DNS_QUAD9_IPS="9.9.9.9 149.112.112.112"
DNS_CLOUDFLARE_IPS="1.1.1.1 1.0.0.1"
DNS_GOOGLE_IPS="8.8.8.8 8.8.4.4"
DNS_DEFAULT_RESOLVERS="$DNS_DNS4EU_IPS $DNS_CLOUDFLARE_IPS"
API_LISTEN_HTTPS_INPUT=""
UPGRADE_SCENARIO="no"
# Canonical host-package install marker — written by the BunkerWeb package, never
# by Docker mode. Its presence means "a native Linux install already exists here".
_BW_VERSION_FILE="/usr/share/bunkerweb/VERSION"
BACKUP_DIRECTORY=""
AUTO_BACKUP="yes"
SYSTEM_ARCH=""
DISTRO_FAMILY=""             # set by detect_os: "debian" | "rhel" (apt vs dnf)
INSTALL_EPEL="auto"
# TUI mode: auto (gum→whiptail→read) | yes (hard error if none) | no (read only).
USE_TUI="${BW_INSTALL_TUI:-auto}"

# ---------------------------------------------------------------------------
# Docker deployment platform — when DOCKER_MODE=yes the installer generates a
# docker-compose stack (inspired by docs/quickstart-guide.md and docs/advanced.md)
# in the current working directory and brings it up, instead of installing host
# packages. INSTALL_TYPE keeps its six normal values (full/manager/worker/
# scheduler/ui/api) for BOTH platforms. Docker mode never touches the
# save-state/resume machinery (only the package phases checkpoint), so none of
# these need to be in _BW_STATE_VARS.
# ---------------------------------------------------------------------------
DOCKER_MODE="no"                   # "yes" when the docker-compose deployment path is selected
DOCKER_AUTOCONF=""                 # "yes" | "no" — autoconf integration variant (full only)
DOCKER_IMAGE_TAG=""                # explicit Docker Hub tag; empty = derive from BUNKERWEB_VERSION
DOCKER_PROJECT_DIR=""              # dir that receives docker-compose.yml + .env
DOCKER_COMPOSE_FILE=""             # $DOCKER_PROJECT_DIR/docker-compose.yml
DOCKER_ENV_FILE=""                 # $DOCKER_PROJECT_DIR/.env
DOCKER_OVERWRITE_EXISTING="no"     # --overwrite-compose: back up + overwrite existing files
DOCKER_AUTO_INSTALL=""             # "yes" (--install-docker): install Docker if missing, no prompt
DOCKER_NEED_INSTALL="no"           # "yes" when check_docker_prereqs deferred a Docker install to after the confirm
DOCKER_PULL="yes"                  # --no-pull sets this to "no"
DOCKER_WAIT_TIMEOUT=600            # seconds to wait for the stack to become healthy and stable
DOCKER_DB_PASSWORD_GENERATED=""    # MariaDB bunkerweb-user password (operator-set or generated)
DOCKER_TOTP_KEY_GENERATED=""       # TOTP_ENCRYPTION_KEYS value
DOCKER_API_TOKEN_GENERATED=""      # API_TOKEN value (generated for full/ui/api, prompted for manager/worker/scheduler)
DOCKER_FLASK_SECRET_GENERATED=""   # UI FLASK_SECRET value
DOCKER_DATABASE_URI=""             # external DATABASE_URI for scheduler/ui/api docker types
API_USERNAME_INPUT=""              # FastAPI admin username (api docker type)
API_PASSWORD_INPUT=""              # FastAPI admin password (api docker type)
# Host ports published by the generated stack. Override (--http-port etc.) so
# several stacks can co-exist on one host (e.g. a manager plus several workers
# in one test VM, one folder each).
# These start EMPTY on purpose: _docker_load_existing_env reuses the ports of an
# existing stack, and it can only tell "operator passed --http-port" from "the
# default kicked in" while the unset value is empty. _docker_default_ports fills
# whatever is still empty afterwards with the standalone-deploy defaults.
DOCKER_HTTP_PORT=""                # bunkerweb HTTP      (container 8080) — default 80
DOCKER_HTTPS_PORT=""               # bunkerweb HTTPS+QUIC (container 8443 tcp+udp) — default 443
DOCKER_API_PORT=""                 # worker internal API (container 5000) — default 5000
DOCKER_UI_PORT=""                  # manager/ui Web UI   (container 7000) — default 7000
DOCKER_FASTAPI_PORT=""             # api FastAPI service (container 8888) — default 8888
DOCKER_API_URL=""                  # external API base URL for the split ui docker type — default http://127.0.0.1:8888

# ---------------------------------------------------------------------------
# Docker upgrade path — set when an existing stack generated by this script is
# found in DOCKER_PROJECT_DIR. The stack is then upgraded in place (new image
# tag, pull, recreate) instead of being generated from scratch.
# ---------------------------------------------------------------------------
DOCKER_STACK_DETECTED="no"         # "yes" when DOCKER_PROJECT_DIR holds a stack this script generated
DOCKER_RECONFIGURATION="no"        # "yes" for a same-version TOTP key repair
DOCKER_PROJECT_NAME=""             # COMPOSE_PROJECT_NAME pinned from an existing .env — NEVER recomputed
DOCKER_INSTALLED_TAG=""            # BW_TAG currently recorded in the existing .env
DOCKER_INSTALLED_VERSION=""        # version actually reported by the running containers
DOCKER_COMPOSE_RENDER_MODE=""      # "rerender" | "preserve" — decided by _docker_check_existing
_BW_RECORDED_TYPE=""               # install type read back from the .env header marker
_BW_RECORDED_COMPOSE_SHA256=""     # checksum of docker-compose.yml as this script last wrote it
DOCKER_LOADED_WHITELIST=""         # API_WHITELIST_IP read back, used to recover MANAGER_IP_INPUT

# ---------------------------------------------------------------------------
# Save-state / resume — checkpoints the fresh-install flow so a crash or Ctrl+C
# can be resumed from the last completed phase instead of restarting from
# scratch. Fresh-install path only; upgrade_only() is short and not checkpointed.
# ---------------------------------------------------------------------------
# State lives in a 0700 root-owned directory, not a bare /var/tmp file: a
# directory an unprivileged user cannot enter closes the entire symlink/TOCTOU
# attack class for every file created inside it. /var/tmp is used (not /run) so
# the state survives a reboot mid-install.
_BW_STATE_DIR="/var/tmp/bunkerweb-install.d"
_BW_STATE_FILE="${_BW_STATE_DIR}/state"
# Not readonly: the state file carries an `_BW_STATE_SCHEMA=` line, so a resume
# `source` re-assigns it — a readonly here would abort the installer.
_BW_STATE_SCHEMA=1
# A state file older than this is treated as a dead install and discarded
# rather than offered for resume (its generated secrets would be stale).
_BW_STATE_MAX_AGE_DAYS=7
RESTART_INSTALL="no"        # --restart-install: discard any saved state, no prompt
_BW_RESUMING="no"
_BW_RESUME_AFTER=""         # last completed phase when resuming
_BW_START_OVER="no"         # explicit "start over": fresh install over an interrupted one
LAST_COMPLETED_PHASE=""     # persisted: "preferences" then each _BW_PHASES entry
# Ordered install phases (the gate phase "preferences" is handled separately).
_BW_PHASES=(nginx crowdsec redis database host_config package configure)
# Installer config globals persisted to the state file so a resumed run does
# not re-prompt. NOTE for maintainers: any new install-affecting global that
# ask_user_preferences/CLI flags can set MUST be added here, or resume will
# silently lose it.
_BW_STATE_VARS=(
    INSTALL_TYPE BUNKERWEB_VERSION NGINX_VERSION ENABLE_WIZARD
    FORCE_INSTALL FORCE_TYPE_CHANGE QUIET_MODE INTERACTIVE_MODE
    CROWDSEC_INSTALL CROWDSEC_APPSEC_INSTALL CROWDSEC_API_KEY
    REDIS_INSTALL REDIS_HOST_INPUT REDIS_PORT_INPUT REDIS_DATABASE_INPUT
    REDIS_USERNAME_INPUT REDIS_PASSWORD_INPUT REDIS_SSL_INPUT
    REDIS_SSL_VERIFY_INPUT REDIS_BIND_INPUT REDIS_AUTOPASS
    REDIS_REQUIREPASS_LOCAL REDIS_PASSWORD_GENERATED REDIS_FLAVOR
    REDIS_MAXMEMORY_MB REDIS_MAXMEMORY_POLICY BROKER_INSTALL BROKER_URL_INPUT
    DB_INSTALL DB_NAME_INPUT
    DB_USER_INPUT DB_PASSWORD_INPUT DB_PASSWORD_GENERATED DB_DSN_GENERATED
    DB_EXTERNAL_ENGINE DB_HOST_INPUT DB_PORT_INPUT DB_SSL_INPUT
    DB_SSL_VERIFY_INPUT DB_SKIP_PROBE UI_ADMIN_USERNAME_INPUT
    UI_ADMIN_PASSWORD_INPUT UI_ADMIN_PASSWORD_GENERATED UI_ADMIN_CREATE
    UI_SELFSIGNED_INPUT UI_REVERSE_PROXY_INPUT UI_LISTEN_ADDR_INPUT API_LISTEN_ADDR_INPUT
    UI_LISTEN_PORT_INPUT API_LISTEN_PORT_INPUT MANAGER_UI_DEFERRED FULL_API_DEFERRED
    BUNKERWEB_INSTANCES_INPUT MANAGER_IP_INPUT SERVER_IP_INPUT
    RESOLVED_SERVER_IP DNS_RESOLVERS_INPUT API_LISTEN_HTTPS_INPUT
    BACKUP_DIRECTORY AUTO_BACKUP INSTALL_EPEL SERVICE_API SERVICE_UI
)
# Members of _BW_STATE_VARS that describe how THIS run behaves, not what is
# installed: a resume keeps the current run's value, and they never conflict.
# No completed phase's result depends on them: they only pick prompt-or-not
# and OS-guard overrides (all evaluated before the state loads), the final
# output channel, or the pre-upgrade backup, which only upgrade_only() reads
# and a resumed fresh install never reaches.
_BW_STATE_RUNMODE_VARS=(INTERACTIVE_MODE QUIET_MODE FORCE_INSTALL FORCE_TYPE_CHANGE BACKUP_DIRECTORY AUTO_BACKUP)
# Secret-bearing members: a conflict on one prints the flag name and "(value hidden)".
_BW_STATE_SECRET_VARS=(
    CROWDSEC_API_KEY REDIS_PASSWORD_INPUT REDIS_PASSWORD_GENERATED REDIS_REQUIREPASS_LOCAL
    DB_PASSWORD_INPUT DB_PASSWORD_GENERATED DB_DSN_GENERATED UI_ADMIN_PASSWORD_INPUT UI_ADMIN_PASSWORD_GENERATED
    BROKER_URL_INPUT
)
# Settings the operator gave on this run, recorded by the argument parser as
# parallel arrays (see _bw_explicit, _bw_implied): the _BW_STATE_VARS member,
# the flag or BW_* variable the operator used for it, and, for a setting the
# option only implies (--redis-host implies REDIS_INSTALL=no), what it means.
_BW_EXPLICIT_VARS=()
_BW_EXPLICIT_FLAGS=()
_BW_EXPLICIT_MEANS=()

# Safe defaults so callers can reference glyphs before tui_init() runs.
TUI_CURSOR_GLYPH="❯"
TUI_SECTION_GLYPH="▸"
# Set by tui_init().
GUM_AVAILABLE="no"
WHIPTAIL_AVAILABLE="no"
TUI_BACKTITLE="BunkerWeb — Powerful Protection, Simplified."
# ---------------------------------------------------------------------------
# gum bootstrap — pinned for supply-chain safety. When bumping GUM_VERSION:
#   1. fetch https://github.com/charmbracelet/gum/releases/download/v$VER/checksums.txt
#   2. update each Linux_ SHA256 below
#   3. v2+ signs checksums.txt with a sigstore bundle (checksums.txt.sigstore.json, no .sig/.pem). Check the
#      signing identity in its certificate still equals the --certificate-identity in install_gum_silent():
#      https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main
#      That workflow is reusable, so --certificate-github-workflow-repository must stay charmbracelet/gum.
#   4. skip v2.0.0 (leaked raw ANSI escape sequences from non-interactive commands; fixed in 2.0.1)
# ---------------------------------------------------------------------------
readonly GUM_VERSION="2.0.2"
readonly GUM_GH_RELEASE="https://github.com/charmbracelet/gum/releases/download/v${GUM_VERSION}"
# Pinned against Charm's `checksums.txt`. cosign-verified at runtime when available; pins are the local trust anchor.
readonly GUM_SHA256_LINUX_X86_64="d842e06d93dbed90af48cb8dd10698db6f22e331fc40346bb37bbc753109edc2"
readonly GUM_SHA256_LINUX_ARM64="8ebf8b54ec1e8c81f2bb58b59ff9b70998186a4d11375f0cf357b80e0ccfa1d5"

# Colored output. Under --quiet, status/step go to /dev/null but warning/error
# still surface via saved stderr fd ($_BW_ERR_FD=4) — operator must see fatals.
print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

# Emit a colored tagged line to stderr — or to the saved stderr fd ($_BW_ERR_FD=4)
# under --quiet so fatals/warnings still reach the operator. $1=color $2=tag $3=message.
_bw_emit() {
    if [ "${QUIET_MODE:-no}" = "yes" ] && [ -n "${_BW_ERR_FD:-}" ]; then
        echo -e "${1}${2}${NC} $3" >&"$_BW_ERR_FD"
    else
        echo -e "${1}${2}${NC} $3" >&2
    fi
}

print_warning() {
    _bw_emit "$YELLOW" "[WARNING]" "$1"
}

print_error() {
    _bw_emit "$RED" "[ERROR]" "$1"
}

print_step() {
    echo -e "${BLUE}[STEP]${NC} $1"
}

run_cmd() {
    local _return_status=no _cmd_status=0
    if [ "${1:-}" = --return-status ]; then
        _return_status=yes
        shift
    fi
    echo -e "${BLUE}[CMD]${NC} $*"
    "$@" || _cmd_status=$?
    if [ "$_cmd_status" -ne 0 ]; then
        print_error "Command failed: $*"
        if [ "$_return_status" = yes ]; then return "$_cmd_status"; fi
        exit 1
    fi
}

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

# ---------------------------------------------------------------------------
# Docker install mode — compose/.env rendering, stack lifecycle, orchestration.
# Reached only when INSTALL_TYPE=docker; see docker_install_flow().
# ---------------------------------------------------------------------------

# Reject values that cannot live safely in the docker-compose .env file:
# a literal '$' would be taken as interpolation, a "'" breaks any quoting we
# might add later, a trailing '\' is a line continuation in some .env parsers,
# a newline or carriage return splits the KEY=VALUE line, whitespace followed by '#'
# starts a comment in an unquoted value (Compose cuts the value there), and leading or
# trailing whitespace is trimmed by Compose. Returns 0 if safe.
validate_docker_env_value() {
    local v="$1"
    case "$v" in
        *'$'*|*"'"*|*'"'*|*\\*) return 1 ;;
        *$'\n'*|*$'\r'*)          return 1 ;;
        *[[:space:]]'#'*)         return 1 ;;
        [[:space:]]*|*[[:space:]]) return 1 ;;
    esac
    return 0
}

# Thin wrapper so every compose call targets the same project. --project-directory
# pins where the .env file is read from, ignoring any stray .env / override file
# or COMPOSE_* env var in the operator's current working directory.
_docker_compose() {
    docker compose --project-directory "$DOCKER_PROJECT_DIR" -f "$DOCKER_COMPOSE_FILE" "$@"
}

# Derive a Compose project name from the compose directory's basename, so each
# folder is an isolated stack (its containers, networks and volumes are all
# prefixed with it). This is what lets a manager and several workers co-exist
# on one host — one folder each. Sanitized to the Compose project-name grammar.
_docker_project_name() {
    local b
    # An existing stack's project name is load-bearing: every volume and network
    # it owns is prefixed with it, so recomputing it from a directory that was
    # renamed (or from /root after the operator followed our own "--compose-dir
    # /opt/bunkerweb-docker" advice) would silently orphan bw-data / bw-storage.
    # _docker_load_existing_env pins the recorded value; honour it verbatim.
    if [ -n "$DOCKER_PROJECT_NAME" ]; then
        printf '%s' "$DOCKER_PROJECT_NAME"
        return 0
    fi
    b=$(basename "$DOCKER_PROJECT_DIR" 2>/dev/null | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9_-' '-')
    b=${b#-}; b=${b%-}
    [ -z "$b" ] && b="bunkerweb"
    case "$b" in [a-z0-9]*) : ;; *) b="bw-${b}" ;; esac
    printf '%s' "$b"
}

# The Web UI credential + secret block, shared by the full/manager/ui .env.
# stdout — called inside render_docker_env's redirected { } block.
_docker_env_admin_block() {
    printf 'ADMIN_USERNAME=%s\n' "$UI_ADMIN_USERNAME_INPUT"
    printf 'ADMIN_PASSWORD=%s\n' "$UI_ADMIN_PASSWORD_INPUT"
    printf 'FLASK_SECRET=%s\n' "$DOCKER_FLASK_SECRET_GENERATED"
    printf '# TOTP_ENCRYPTION_KEYS encrypts 2FA secrets at rest.\n'
    printf 'TOTP_ENCRYPTION_KEYS=%s\n' "$DOCKER_TOTP_KEY_GENERATED"
    printf '# OVERRIDE_ADMIN_CREDS=yes makes the UI reset the admin password from\n'
    printf '# ADMIN_PASSWORD on every restart. Set it to "no" after first login if\n'
    printf '# you intend to change the admin password from inside the UI.\n'
    printf 'OVERRIDE_ADMIN_CREDS=yes\n'
}

# Write the .env file consumed by docker-compose.yml interpolation. 0600 — it
# holds the DB password / API token / admin password / UI secrets. The key set
# is per-INSTALL_TYPE (worker has no DB; scheduler/ui/api use an external
# DATABASE_URI; etc). Every value is one Compose reads back unchanged: no '$', quote,
# backslash, " #" or edge whitespace (generated alnum, or operator input filtered
# through validate_docker_env_value).
render_docker_env() {
    local tmp
    # API_WHITELIST_IP for the distributed types — broad private ranges, per
    # docs/advanced.md; the API_TOKEN is the real cross-host authentication.
    local _docker_whitelist="127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
    # mktemp always creates with mode 0600 — no world-readable window.
    tmp=$(mktemp "${DOCKER_ENV_FILE}.XXXXXX") || {
        print_error "Cannot create a temporary file in $DOCKER_PROJECT_DIR."
        exit 1
    }
    _bw_register_secret_tmpfile "$tmp"
    {
        printf '# BunkerWeb Docker stack (%s) — generated by install-bunkerweb.sh\n' "$INSTALL_TYPE"
        # shellcheck disable=SC2016  # ${VAR} is literal text written into the .env comment.
        printf '# Docker Compose interpolates ${VAR} in docker-compose.yml from this file.\n'
        printf '# Contains secrets — keep it readable by root only (mode 0600).\n'
        printf '\n'
        printf 'COMPOSE_PROJECT_NAME=%s\n' "$(_docker_project_name)"
        printf 'BW_TAG=%s\n' "$DOCKER_IMAGE_TAG"
        case "$INSTALL_TYPE" in
            full)
                printf 'MARIADB_PASSWORD=%s\n' "$DOCKER_DB_PASSWORD_GENERATED"
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'API_WHITELIST_IP=%s\n' "$_docker_whitelist"
                printf 'HTTP_PORT=%s\n' "$DOCKER_HTTP_PORT"
                printf 'HTTPS_PORT=%s\n' "$DOCKER_HTTPS_PORT"
                _docker_env_admin_block
                ;;
            manager)
                printf 'MARIADB_PASSWORD=%s\n' "$DOCKER_DB_PASSWORD_GENERATED"
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'API_WHITELIST_IP=%s\n' "$_docker_whitelist"
                printf 'BUNKERWEB_INSTANCES=%s\n' "$BUNKERWEB_INSTANCES_INPUT"
                printf 'UI_PORT=%s\n' "$DOCKER_UI_PORT"
                _docker_env_admin_block
                ;;
            worker)
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                # Whitelist the manager IP(s) — only they may call the worker API.
                printf 'API_WHITELIST_IP=%s\n' "127.0.0.0/8 ${MANAGER_IP_INPUT}"
                printf 'HTTP_PORT=%s\n' "$DOCKER_HTTP_PORT"
                printf 'HTTPS_PORT=%s\n' "$DOCKER_HTTPS_PORT"
                printf 'API_PORT=%s\n' "$DOCKER_API_PORT"
                ;;
            scheduler)
                printf 'DATABASE_URI=%s\n' "$DOCKER_DATABASE_URI"
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'API_WHITELIST_IP=%s\n' "$_docker_whitelist"
                printf 'BUNKERWEB_INSTANCES=%s\n' "$BUNKERWEB_INSTANCES_INPUT"
                ;;
            ui)
                printf 'DATABASE_URI=%s\n' "$DOCKER_DATABASE_URI"
                printf 'API_URL=%s\n' "$DOCKER_API_URL"
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'UI_PORT=%s\n' "$DOCKER_UI_PORT"
                _docker_env_admin_block
                ;;
            api)
                printf 'DATABASE_URI=%s\n' "$DOCKER_DATABASE_URI"
                printf 'API_TOKEN=%s\n' "$DOCKER_API_TOKEN_GENERATED"
                printf 'API_USERNAME=%s\n' "$API_USERNAME_INPUT"
                printf 'API_PASSWORD=%s\n' "$API_PASSWORD_INPUT"
                printf 'FASTAPI_PORT=%s\n' "$DOCKER_FASTAPI_PORT"
                ;;
        esac
    } >> "$tmp"
    mv -f "$tmp" "$DOCKER_ENV_FILE"
    chmod 600 "$DOCKER_ENV_FILE" 2>/dev/null || true
    print_status "Wrote $DOCKER_ENV_FILE (mode 0600)."
}

# Standard stack — bunkerweb + scheduler + ui + mariadb + redis.
# Mirrors docs/quickstart-guide.md (Docker tab); image tags and secrets are
# '${VAR}' placeholders resolved by Compose from the sibling .env file.
render_docker_compose_standard() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (standard) — generated by install-bunkerweb.sh.
# Values like ${BW_TAG} are interpolated by Docker Compose from the .env file
# next to this file. Edit .env to rotate secrets, then: docker compose up -d
x-bw-env: &bw-env
  API_WHITELIST_IP: "${API_WHITELIST_IP}"
  API_TOKEN: "${API_TOKEN}"
  DATABASE_URI: "mariadb+pymysql://bunkerweb:${MARIADB_PASSWORD}@bw-db:3306/db"
  API_URL: "http://bw-api:8888"
  CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:${BW_TAG}
    ports:
      - "${HTTP_PORT}:8080/tcp"
      - "${HTTPS_PORT}:8443/tcp"
      - "${HTTPS_PORT}:8443/udp" # QUIC / HTTP3
    environment:
      <<: *bw-env
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    depends_on:
      bw-db:
        condition: service_healthy
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "bunkerweb"
      SERVER_NAME: ""
      MULTISITE: "yes"
      UI_HOST: "http://bw-ui:7000"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-api:
    image: bunkerity/bunkerweb-api:${BW_TAG}
    environment:
      <<: *bw-env
      API_TOKEN: "${API_TOKEN}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-worker:
    image: bunkerity/bunkerweb-worker:${BW_TAG}
    depends_on:
      - bw-api
      - redis
    environment:
      <<: *bw-env
      API_TOKEN: "${API_TOKEN}"
      BUNKERWEB_INSTANCES: "bunkerweb"
    volumes:
      # Its own volume: DATABASE_URI points at a real server here, so this /data holds
      # nothing but a scratch tree the worker rebuilds from the database -- no reason to
      # share the scheduler's. The SQLite stack (docker.yml) does share it, because there
      # the database IS a file under /data.
      - bw-worker-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    environment:
      <<: *bw-env
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "${MARIADB_PASSWORD}"
    volumes:
      - bw-data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "127.0.0.1", "--silent"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

  # Celery broker — deliberately a second instance, not another database on `redis`
  # above. The broker holds TTL'd correctness leases (bw:job_attempt:*,
  # bw:reload_pending, bw:push_configs_inflight) which volatile-lru is free to evict
  # mid-flight, and maxmemory-policy is per-server, never per-database.
  bw-jobs-broker:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy noeviction
      --save ""
      --appendonly yes
    volumes:
      - bw-jobs-broker-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-worker-storage:
  bw-data:
  bw-storage:
  redis-data:
  bw-jobs-broker-data:

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-services:
  bw-db:
COMPOSE
}

# Autoconf stack — adds bw-autoconf + bw-docker (socket proxy) so containers
# labelled bunkerweb.* are configured automatically. Mirrors the
# "Docker autoconf" tab of docs/quickstart-guide.md.
render_docker_compose_autoconf() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (autoconf) — generated by install-bunkerweb.sh.
# Values like ${BW_TAG} are interpolated by Docker Compose from the .env file
# next to this file. Edit .env to rotate secrets, then: docker compose up -d
x-ui-env: &bw-ui-env
  AUTOCONF_MODE: "yes"
  DATABASE_URI: "mariadb+pymysql://bunkerweb:${MARIADB_PASSWORD}@bw-db:3306/db"
  API_URL: "http://bw-api:8888"
  API_TOKEN: "${API_TOKEN}"
  CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:${BW_TAG}
    ports:
      - "${HTTP_PORT}:8080/tcp"
      - "${HTTPS_PORT}:8443/tcp"
      - "${HTTPS_PORT}:8443/udp" # QUIC / HTTP3
    labels:
      - "bunkerweb.INSTANCE=yes" # Lets bw-autoconf discover this instance.
    environment:
      AUTOCONF_MODE: "yes"
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    depends_on:
      bw-db:
        condition: service_healthy
    environment:
      <<: *bw-ui-env
      BUNKERWEB_INSTANCES: ""
      SERVER_NAME: ""
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
      MULTISITE: "yes"
      UI_HOST: "http://bw-ui:7000"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-api:
    image: bunkerity/bunkerweb-api:${BW_TAG}
    environment:
      <<: *bw-ui-env
      API_TOKEN: "${API_TOKEN}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-worker:
    image: bunkerity/bunkerweb-worker:${BW_TAG}
    depends_on:
      - bw-api
      - redis
    environment:
      <<: *bw-ui-env
      API_TOKEN: "${API_TOKEN}"
      BUNKERWEB_INSTANCES: ""
    volumes:
      # Its own volume: DATABASE_URI points at a real server here, so this /data holds
      # nothing but a scratch tree the worker rebuilds from the database -- no reason to
      # share the scheduler's. The SQLite stack (docker.yml) does share it, because there
      # the database IS a file under /data.
      - bw-worker-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:${BW_TAG}
    depends_on:
      - bw-docker
    environment:
      <<: *bw-ui-env
      DOCKER_HOST: "tcp://bw-docker:2375"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-docker
      - bw-db

  bw-docker:
    image: tecnativa/docker-socket-proxy:nightly
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    environment:
      CONTAINERS: "1"
      LOG_LEVEL: "warning"
    networks:
      - bw-docker

  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    environment:
      <<: *bw-ui-env
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "${MARIADB_PASSWORD}"
    volumes:
      - bw-data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "127.0.0.1", "--silent"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

  # Celery broker — deliberately a second instance, not another database on `redis`
  # above. The broker holds TTL'd correctness leases (bw:job_attempt:*,
  # bw:reload_pending, bw:push_configs_inflight) which volatile-lru is free to evict
  # mid-flight, and maxmemory-policy is per-server, never per-database.
  bw-jobs-broker:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy noeviction
      --save ""
      --appendonly yes
    volumes:
      - bw-jobs-broker-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-worker-storage:
  bw-data:
  bw-storage:
  redis-data:
  bw-jobs-broker-data:

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-services:
  bw-docker:
  bw-db:
COMPOSE
}

# Manager stack — bw-scheduler + bw-ui + bw-db + redis. Manages the remote
# BunkerWeb workers listed in BUNKERWEB_INSTANCES. Mirrors docs/advanced.md.
render_docker_compose_manager() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (manager) — generated by install-bunkerweb.sh.
# Runs the Scheduler + Web UI and manages the remote BunkerWeb workers listed
# in BUNKERWEB_INSTANCES (.env). ${VAR} placeholders are interpolated by Docker
# Compose from the .env file next to this file.
x-bw-env: &bw-env
  API_WHITELIST_IP: "${API_WHITELIST_IP}"
  API_TOKEN: "${API_TOKEN}"
  DATABASE_URI: "mariadb+pymysql://bunkerweb:${MARIADB_PASSWORD}@bw-db:3306/db"
  API_URL: "http://bw-api:8888"
  CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"

services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    depends_on:
      bw-db:
        condition: service_healthy
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "${BUNKERWEB_INSTANCES}"
      SERVER_NAME: ""
      MULTISITE: "yes"
      UI_HOST: "http://bw-ui:7000"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-api:
    image: bunkerity/bunkerweb-api:${BW_TAG}
    environment:
      <<: *bw-env
      API_TOKEN: "${API_TOKEN}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-worker:
    image: bunkerity/bunkerweb-worker:${BW_TAG}
    depends_on:
      - bw-api
      - redis
    environment:
      <<: *bw-env
      API_TOKEN: "${API_TOKEN}"
      BUNKERWEB_INSTANCES: "${BUNKERWEB_INSTANCES}"
    volumes:
      # Its own volume: DATABASE_URI points at a real server here, so this /data holds
      # nothing but a scratch tree the worker rebuilds from the database -- no reason to
      # share the scheduler's. The SQLite stack (docker.yml) does share it, because there
      # the database IS a file under /data.
      - bw-worker-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    ports:
      - "${UI_PORT}:7000/tcp"
    environment:
      <<: *bw-env
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "${MARIADB_PASSWORD}"
    volumes:
      - bw-data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "127.0.0.1", "--silent"]
      interval: "10s"
      timeout: "5s"
      retries: 12
      start_period: "30s"
    restart: "unless-stopped"
    networks:
      - bw-db

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

  # Celery broker — deliberately a second instance, not another database on `redis`
  # above. The broker holds TTL'd correctness leases (bw:job_attempt:*,
  # bw:reload_pending, bw:push_configs_inflight) which volatile-lru is free to evict
  # mid-flight, and maxmemory-policy is per-server, never per-database.
  bw-jobs-broker:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy noeviction
      --save ""
      --appendonly yes
    volumes:
      - bw-jobs-broker-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-worker-storage:
  bw-data:
  bw-storage:
  redis-data:
  bw-jobs-broker-data:

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-db:
COMPOSE
}

# Worker stack — a lone BunkerWeb instance managed by a remote Scheduler.
# The manager pushes configuration over the internal API on TCP port 5000.
render_docker_compose_worker() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (worker) — generated by install-bunkerweb.sh.
# A lone BunkerWeb instance managed by a remote Scheduler/Manager, which pushes
# configuration over the internal API on TCP port 5000.
services:
  bunkerweb:
    image: bunkerity/bunkerweb:${BW_TAG}
    ports:
      - "${HTTP_PORT}:8080/tcp"
      - "${HTTPS_PORT}:8443/tcp"
      - "${HTTPS_PORT}:8443/udp" # QUIC / HTTP3
      - "${API_PORT}:5000/tcp" # Internal API — firewall this to the manager IP(s) only.
    environment:
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

# Networks are project-scoped (Compose prefixes them with COMPOSE_PROJECT_NAME)
# and use Docker-assigned subnets, so several stacks co-exist on one host.
networks:
  bw-universe:
  bw-services:
COMPOSE
}

# Scheduler stack — bw-scheduler + redis, connecting to a shared external
# database via DATABASE_URI and managing the remote workers.
render_docker_compose_scheduler() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (scheduler) — generated by install-bunkerweb.sh.
# Runs only the Scheduler; it connects to the shared database via DATABASE_URI
# and manages the remote BunkerWeb workers listed in BUNKERWEB_INSTANCES.
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:${BW_TAG}
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      BUNKERWEB_INSTANCES: "${BUNKERWEB_INSTANCES}"
      API_WHITELIST_IP: "${API_WHITELIST_IP}"
      API_TOKEN: "${API_TOKEN}"
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      SERVER_NAME: ""
      MULTISITE: "yes"
      USE_REDIS: "yes"
      REDIS_HOST: "redis"
    volumes:
      - bw-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

  bw-api:
    image: bunkerity/bunkerweb-api:${BW_TAG}
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      API_TOKEN: "${API_TOKEN}"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
    restart: "unless-stopped"
    networks:
      - bw-universe

  bw-worker:
    image: bunkerity/bunkerweb-worker:${BW_TAG}
    depends_on:
      - bw-api
      - redis
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      API_TOKEN: "${API_TOKEN}"
      BUNKERWEB_INSTANCES: "${BUNKERWEB_INSTANCES}"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
    volumes:
      # Its own volume: DATABASE_URI points at a real server here, so this /data holds
      # nothing but a scratch tree the worker rebuilds from the database -- no reason to
      # share the scheduler's. The SQLite stack (docker.yml) does share it, because there
      # the database IS a file under /data.
      - bw-worker-storage:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

  redis:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy volatile-lru
      --save 60 1000
      --appendonly yes
    volumes:
      - redis-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

  # Celery broker — deliberately a second instance, not another database on `redis`
  # above. The broker holds TTL'd correctness leases (bw:job_attempt:*,
  # bw:reload_pending, bw:push_configs_inflight) which volatile-lru is free to evict
  # mid-flight, and maxmemory-policy is per-server, never per-database.
  bw-jobs-broker:
    image: redis:8-alpine
    command: >
      redis-server
      --maxmemory 256mb
      --maxmemory-policy noeviction
      --save ""
      --appendonly yes
    volumes:
      - bw-jobs-broker-data:/data
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-storage:
  bw-worker-storage:
  redis-data:
  bw-jobs-broker-data:

# Network is project-scoped (Compose prefixes it with COMPOSE_PROJECT_NAME) and
# uses a Docker-assigned subnet, so several stacks co-exist on one host.
networks:
  bw-universe:
COMPOSE
}

# Web UI stack — bw-ui only, connecting to a shared external database.
render_docker_compose_ui() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (ui) — generated by install-bunkerweb.sh.
# Runs only the Web UI; it connects to the shared database via DATABASE_URI.
services:
  bw-ui:
    image: bunkerity/bunkerweb-ui:${BW_TAG}
    ports:
      - "${UI_PORT}:7000/tcp"
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      # Point this at the host running the api stack, then set the same API_TOKEN there.
      API_URL: "${API_URL}"
      API_TOKEN: "${API_TOKEN}"
      ADMIN_USERNAME: "${ADMIN_USERNAME}"
      ADMIN_PASSWORD: "${ADMIN_PASSWORD}"
      OVERRIDE_ADMIN_CREDS: "${OVERRIDE_ADMIN_CREDS}"
      FLASK_SECRET: "${FLASK_SECRET}"
      TOTP_ENCRYPTION_KEYS: "${TOTP_ENCRYPTION_KEYS}"
    restart: "unless-stopped"
    networks:
      - bw-universe

# Network is project-scoped (Compose prefixes it with COMPOSE_PROJECT_NAME) and
# uses a Docker-assigned subnet, so several stacks co-exist on one host.
networks:
  bw-universe:
COMPOSE
}

# FastAPI stack — bw-api only, connecting to a shared external database.
render_docker_compose_api() {
    cat > "$DOCKER_COMPOSE_FILE" <<'COMPOSE'
# BunkerWeb Docker stack (api) — generated by install-bunkerweb.sh.
# Runs only the FastAPI control service; it connects to the shared database via
# DATABASE_URI. Put it behind a BunkerWeb instance before exposing it publicly.
#
# No CELERY_BROKER_URL below, on purpose: in a split deployment the broker belongs to
# the stack that runs the scheduler and worker, and this installer cannot know its
# address. Until you set it, POST /jobs/dispatch answers 503 and NO background job runs
# (no certificate renewal, no blocklist refresh, no backup). Point it at that stack's
# broker to enable dispatching, e.g.:
#     CELERY_BROKER_URL: "redis://:<password>@<broker-host>:6379/0"
services:
  bw-api:
    image: bunkerity/bunkerweb-api:${BW_TAG}
    ports:
      - "${FASTAPI_PORT}:8888/tcp"
    environment:
      DATABASE_URI: "${DATABASE_URI}"
      API_TOKEN: "${API_TOKEN}"
      API_USERNAME: "${API_USERNAME}"
      API_PASSWORD: "${API_PASSWORD}"
    restart: "unless-stopped"
    networks:
      - bw-universe

# Network is project-scoped (Compose prefixes it with COMPOSE_PROJECT_NAME) and
# uses a Docker-assigned subnet, so several stacks co-exist on one host.
networks:
  bw-universe:
COMPOSE
}

# Render the compose file for the chosen install type, then ask Compose to
# validate it (catches a malformed .env or YAML before we ever call 'up').
# Renderer dispatch only — writes $DOCKER_COMPOSE_FILE and nothing else. Split
# out of render_docker_compose so _docker_compose_is_pristine can render today's
# template into a scratch file (by pointing DOCKER_COMPOSE_FILE at it) without
# the chmod / status line / validation that belong to a real deploy.
_docker_render_compose_variant() {
    case "$INSTALL_TYPE" in
        full)
            if [ "$DOCKER_AUTOCONF" = "yes" ]; then
                render_docker_compose_autoconf
            else
                render_docker_compose_standard
            fi
            ;;
        manager)   render_docker_compose_manager   ;;
        worker)    render_docker_compose_worker    ;;
        scheduler) render_docker_compose_scheduler ;;
        ui)        render_docker_compose_ui        ;;
        api)       render_docker_compose_api       ;;
        *)
            print_error "Internal error: no Docker compose renderer for install type '$INSTALL_TYPE'."
            exit 1
            ;;
    esac
}

render_docker_compose() {
    if [ -L "$DOCKER_COMPOSE_FILE" ]; then
        print_error "Refusing to replace a symlinked docker-compose.yml; update its target manually."
        return 1
    fi
    local _original="$DOCKER_COMPOSE_FILE" _tmp
    _tmp=$(mktemp "${DOCKER_COMPOSE_FILE}.XXXXXX") || return 1
    _bw_register_secret_tmpfile "$_tmp"
    DOCKER_COMPOSE_FILE="$_tmp"
    _docker_render_compose_variant
    DOCKER_COMPOSE_FILE="$_original"
    mv -f "$_tmp" "$DOCKER_COMPOSE_FILE"
    chmod 644 "$DOCKER_COMPOSE_FILE" 2>/dev/null || true
    print_status "Wrote $DOCKER_COMPOSE_FILE."
    if ! _docker_compose config -q >/dev/null 2>&1; then
        print_error "Generated docker-compose.yml failed validation ('docker compose config'):"
        # Re-run WITHOUT -q so the parse error reaches the operator (stdout to
        # /dev/null — only the diagnostic on stderr matters here).
        _docker_compose config >/dev/null || true
        exit 1
    fi
}

# Record the current docker-compose.yml checksum in .env, so a later upgrade run
# can tell "still exactly what we generated" from "the operator edited it".
# MUST run after render_docker_env (which rewrites .env from scratch and would
# drop the line) and after the compose file is final.
_docker_record_compose_checksum() {
    local _sum
    _sum=$(sha256sum "$DOCKER_COMPOSE_FILE" 2>/dev/null | awk '{print $1}')
    [ -n "$_sum" ] || return 0
    printf '_BW_COMPOSE_SHA256=%s\n' "$_sum" >> "$DOCKER_ENV_FILE"
    chmod 600 "$DOCKER_ENV_FILE" 2>/dev/null || true
}

# 0 when docker-compose.yml on disk is byte-identical to what this script would
# generate right now for the resolved INSTALL_TYPE/DOCKER_AUTOCONF — i.e. safe to
# re-render. 1 when it was hand-edited, or when we cannot tell.
#
# A recorded checksum answers it outright. Stacks generated before that line
# existed (1.6.14 and earlier) fall back to rendering today's template into a
# scratch file and comparing: if a release-to-release template tweak makes an
# untouched old file look edited, the fallback direction is the safe one — we
# preserve the operator's file and only patch the tag.
_docker_compose_is_pristine() {
    # A symlink names an operator-owned compose file, not our generated template.
    [ -L "$DOCKER_COMPOSE_FILE" ] && return 1

    local _actual
    _actual=$(sha256sum "$DOCKER_COMPOSE_FILE" 2>/dev/null | awk '{print $1}')
    [ -n "$_actual" ] || return 1

    if [ -n "$_BW_RECORDED_COMPOSE_SHA256" ]; then
        [ "$_BW_RECORDED_COMPOSE_SHA256" = "$_actual" ]
        return $?
    fi

    local _real="$DOCKER_COMPOSE_FILE" _scratch _rc
    _scratch=$(mktemp) || return 1
    DOCKER_COMPOSE_FILE="$_scratch"
    _docker_render_compose_variant
    DOCKER_COMPOSE_FILE="$_real"
    cmp -s "$_scratch" "$DOCKER_COMPOSE_FILE"
    _rc=$?
    rm -f "$_scratch"
    return $_rc
}

# render_docker_env rebuilds .env from a fixed per-type key set, so anything the
# operator added by hand (USE_BACKUP=no, BACKUP_SCHEDULE=weekly, a plugin
# setting, ...) would silently disappear on an upgrade. Snapshot the old file
# first, then append back every key the regenerated file does not define.
#
# Deliberately keyed on "absent from the new file" rather than an allow-list of
# known keys: a list would need updating every time a renderer gains a variable,
# and forgetting to update it loses operator data silently.
_DOCKER_ENV_SNAPSHOT=""
_DOCKER_UPGRADE_SNAPSHOT=""
_DOCKER_RECREATION_STARTED="no"

# An upgrade or a same-version reconfiguration of a stack this script generated.
_docker_stack_update_mode() {
    [ "$UPGRADE_SCENARIO" = "yes" ] || [ "$DOCKER_RECONFIGURATION" = "yes" ]
}

# Removes a snapshot directory and what it may hold. Paths are fixed members of our private mktemp
# directory; never shred a link's target.
_docker_discard_upgrade_snapshot() {
    local _file
    for _file in "$1/.env" "$1/docker-compose.yml" "$1/.env.partial" "$1/docker-compose.yml.partial"; do
        if [ -L "$_file" ]; then rm -f "$_file"; elif [ -f "$_file" ]; then _bw_shred "$_file"; fi
    done
    rm -f "$1/.published"
    rmdir "$1"
}

# Keep originals until the first `up`: even a partial recreation may migrate the DB.
# Both copies are staged under temporary names and published (renamed, then marked) only once both
# succeeded: a full disk leaves a truncated copy, and a restore of it would replace an intact file.
_docker_snapshot_upgrade_files() {
    _docker_stack_update_mode || return 0
    local _snap
    _DOCKER_UPGRADE_ENV_TARGET="$DOCKER_ENV_FILE"
    _DOCKER_UPGRADE_COMPOSE_TARGET="$DOCKER_COMPOSE_FILE"
    _snap=$(mktemp -d /tmp/bw-upgrade.XXXXXX) || return 1
    if cp -pP "$DOCKER_ENV_FILE" "$_snap/.env.partial" \
        && cp -pP "$DOCKER_COMPOSE_FILE" "$_snap/docker-compose.yml.partial" \
        && mv "$_snap/.env.partial" "$_snap/.env" \
        && mv "$_snap/docker-compose.yml.partial" "$_snap/docker-compose.yml" \
        && : > "$_snap/.published"; then
        _DOCKER_UPGRADE_SNAPSHOT="$_snap"
        _DOCKER_RECREATION_STARTED=no
        return 0
    fi
    _docker_discard_upgrade_snapshot "$_snap"
    return 1
}

_docker_restore_upgrade_files() {
    [ -n "${_DOCKER_UPGRADE_SNAPSHOT:-}" ] || return 0
    if [ ! -e "$_DOCKER_UPGRADE_SNAPSHOT/.published" ]; then
        print_warning "Ignoring an incomplete upgrade snapshot in $_DOCKER_UPGRADE_SNAPSHOT; the current files were left as they are."
        _DOCKER_UPGRADE_SNAPSHOT=""
        return 0
    fi
    if [ "${_DOCKER_RECREATION_STARTED:-no}" != "yes" ]; then
        local _name _target
        for _name in .env docker-compose.yml; do
            case "$_name" in .env) _target="$_DOCKER_UPGRADE_ENV_TARGET" ;; *) _target="$_DOCKER_UPGRADE_COMPOSE_TARGET" ;; esac
            if [ -e "$_DOCKER_UPGRADE_SNAPSHOT/$_name" ] || [ -L "$_DOCKER_UPGRADE_SNAPSHOT/$_name" ]; then
                if ! mv -f "$_DOCKER_UPGRADE_SNAPSHOT/$_name" "$_target"; then
                    print_error "Could not restore $_name; original retained in $_DOCKER_UPGRADE_SNAPSHOT."
                    return 1
                fi
            fi
        done
        print_status "Restored the original .env and docker-compose.yml; no containers were recreated."
    fi
    _docker_discard_upgrade_snapshot "$_DOCKER_UPGRADE_SNAPSHOT"
    _DOCKER_UPGRADE_SNAPSHOT=""
}

# Accept literal assignments, including Compose's optional export and whitespace.
# Reject syntax we cannot preserve rather than changing its effective value on rewrite.
_docker_env_last_assignments() {
    awk '
        /^[[:space:]]*(#|$)/ { next }
        {
            assignment = $0
            sub(/^[[:space:]]+/, "", assignment)
            sub(/^export[[:space:]]+/, "", assignment)
            if (assignment !~ /^[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=/) { invalid = NR; exit }
            equal = index(assignment, "=")
            name = substr(assignment, 1, equal - 1)
            sub(/[[:space:]]+$/, "", name)
            value = substr(assignment, equal + 1)
            sub(/^[[:space:]]+/, "", value)
            # Compose requires a literal space before an inline comment, not a tab.
            sub(/ +#.*$/, "", value)
            sub(/[[:space:]]+$/, "", value)
            if (value ~ /[$\\\047"]/) { invalid = NR; exit }
            last[name] = NR; line[NR] = name "=" value; key[NR] = name
        }
        END {
            if (invalid) {
                print "Unsupported Docker .env syntax at line " invalid "; automatic rewrite requires literal assignments without quotes, interpolation, or escapes." > "/dev/stderr"
                exit 1
            }
            for (i = 1; i <= NR; i++) if (i == last[key[i]]) print line[i]
        }
    ' "$1"
}

_docker_capture_env_extras() {
    # Upgrades only. Overwriting an unrelated stack's .env must not inherit its
    # variables — those belong to somebody else's project, not to this one.
    _docker_stack_update_mode || return 0
    [ -f "$DOCKER_ENV_FILE" ] || return 0
    _docker_env_last_assignments "$DOCKER_ENV_FILE" >/dev/null || return 1
    _DOCKER_ENV_SNAPSHOT=$(_bw_mk_secret_tmpfile) || return 1
    _bw_register_secret_tmpfile "$_DOCKER_ENV_SNAPSHOT"
    cat "$DOCKER_ENV_FILE" > "$_DOCKER_ENV_SNAPSHOT"
}

_docker_restore_env_extras() {
    [ -n "$_DOCKER_ENV_SNAPSHOT" ] && [ -f "$_DOCKER_ENV_SNAPSHOT" ] || return 0
    local _line _k _carried=0 _assignments
    _assignments=$(_docker_env_last_assignments "$_DOCKER_ENV_SNAPSHOT") || return 1
    while IFS= read -r _line || [ -n "$_line" ]; do
        case "$_line" in ''|'#'*) continue ;; esac
        case "$_line" in *=*) : ;; *) continue ;; esac
        _k=${_line%%=*}
        # Internal bookkeeping is re-derived on every run, never carried over.
        case "$_k" in _BW_COMPOSE_SHA256) continue ;; esac
        if ! grep -q "^${_k}=" "$DOCKER_ENV_FILE" 2>/dev/null; then
            printf '%s\n' "$_line" >> "$DOCKER_ENV_FILE"
            _carried=$((_carried + 1))
        fi
    done <<< "$_assignments"
    chmod 600 "$DOCKER_ENV_FILE" 2>/dev/null || true
    [ "$_carried" -gt 0 ] && \
        print_status "Carried over $_carried custom entr$([ "$_carried" = 1 ] && echo y || echo ies) from the previous .env."
    _bw_shred "$_DOCKER_ENV_SNAPSHOT"
    _DOCKER_ENV_SNAPSHOT=""
    return 0
}

# Resolve expected images after pulling, and record restart counts before recreation.
declare -A _DOCKER_EXPECTED_IMAGES=() _DOCKER_RESTART_COUNTS=() _DOCKER_HEALTH_REQUIRED=()

_docker_service_image() {
    local _config
    # --images SERVICE also lists its dependencies. Read this service's image
    # from Compose's normalized YAML, without emitting its environment values.
    _config=$(_docker_compose config "$1") || return 1
    awk -v service="$1" '
        /^services:$/ { services = 1; next }
        services && /^[^ ]/ { exit }
        services && /^  [^ ]/ {
            name = substr($0, 3, length($0) - 3)
            gsub(/^[\047"]|[\047"]$/, "", name)
            selected = name == service
        }
        selected && /^    image: / {
            image = substr($0, 12)
            gsub(/^[\047"]|[\047"]$/, "", image)
            print image
            exit
        }
    ' <<< "$_config"
}

_docker_prepare_upgrade_verification() {
    local _services _svc _image _expected _requested _repo _ids _cid _restarts
    _DOCKER_EXPECTED_IMAGES=()
    _DOCKER_RESTART_COUNTS=()
    _DOCKER_HEALTH_REQUIRED=()
    _services=$(_docker_compose config --services) || return 1
    [ -n "$_services" ] || return 1
    for _svc in $_services; do
        _image=$(_docker_service_image "$_svc") || return 1
        [ -n "$_image" ] || return 1
        # A fresh install may legitimately have no local image yet (--no-pull):
        # Compose pulls it implicitly on `up -d`. Only an upgrade needs the
        # pre-recreation identity, to tell "recreated" from "never restarted".
        if ! _expected=$(docker image inspect --format '{{.Id}}' "$_image" 2>/dev/null) || [ -z "$_expected" ]; then
            [ "$UPGRADE_SCENARIO" != "yes" ] || return 1
            _expected=""
        fi
        _repo=${_image%%@*}
        # Strip the tag only when the last path segment carries one, so a registry
        # port (localhost:5000/bunkerity/bunkerweb) survives an untagged reference.
        case "${_repo##*/}" in *:*) _repo=${_repo%:*} ;; esac
        _repo=${_repo#docker.io/}
        _repo=${_repo#index.docker.io/}
        # Match the repository by suffix so a registry mirror or pull-through
        # cache (mirror.corp/bunkerity/bunkerweb, ghcr.io/bunkerity/bunkerweb)
        # is guarded too, and resolve the requested tag from that same repo.
        case "$_repo" in
            bunkerity/bunkerweb|bunkerity/bunkerweb-scheduler|bunkerity/bunkerweb-ui|bunkerity/bunkerweb-api|bunkerity/bunkerweb-worker|bunkerity/bunkerweb-autoconf|\
            */bunkerity/bunkerweb|*/bunkerity/bunkerweb-scheduler|*/bunkerity/bunkerweb-ui|*/bunkerity/bunkerweb-api|*/bunkerity/bunkerweb-worker|*/bunkerity/bunkerweb-autoconf)
                _DOCKER_HEALTH_REQUIRED[$_svc]=yes
                if [ "$_image" != "${_image%%@*}" ]; then
                    print_error "The image configured for $_svc is pinned by digest ($_image), so rewriting the image tag cannot upgrade it. Point docker-compose.yml at a tag, then re-run."
                    return 1
                fi
                if [ -n "$_expected" ]; then
                    _requested=$(docker image inspect --format '{{.Id}}' "${_repo}:${DOCKER_IMAGE_TAG}") || return 1
                    if [ "$_expected" != "$_requested" ]; then
                        print_error "The image configured for $_svc ($_image, $_expected) does not match the requested BunkerWeb image (${_repo}:${DOCKER_IMAGE_TAG}, $_requested). Check hard-coded image tags in docker-compose.yml."
                        return 1
                    fi
                fi
                ;;
        esac
        case "$_svc" in bunkerweb|bw-scheduler|bw-ui|bw-api|bw-worker|bw-autoconf) _DOCKER_HEALTH_REQUIRED[$_svc]=yes ;; esac
        _DOCKER_EXPECTED_IMAGES[$_svc]="$_expected"
        _ids=$(_docker_compose ps -a -q "$_svc") || return 1
        for _cid in $_ids; do
            _restarts=$(docker inspect --format '{{.RestartCount}}' "$_cid") || return 1
            case "$_restarts" in ''|*[!0-9]*) return 1 ;; esac
            _DOCKER_RESTART_COUNTS[$_cid]="$_restarts"
        done
    done
}

# Require the expected image and two healthy samples at least ten seconds apart,
# under one deadline. Infrastructure without a healthcheck must remain running.
# 0 = ready, 1 = hard evidence the deployment is wrong, 2 = deadline expired
# without a verdict (the stack is left running; the caller must not treat that
# as a failed upgrade).
wait_for_docker_stack_ready() {
    local deadline=$(( $(date +%s) + DOCKER_WAIT_TIMEOUT ))
    local _svc _ids _cid _state _image _restarts _status _health _now _ready _sample _previous="" _healthy_since="" _delay _want
    [ "${#_DOCKER_EXPECTED_IMAGES[@]}" -gt 0 ] || return 1
    print_status "Waiting for healthy, stable services (timeout ${DOCKER_WAIT_TIMEOUT}s)..."
    while [ "$(date +%s)" -le "$deadline" ]; do
        _ready=yes
        _sample=""
        for _svc in "${!_DOCKER_EXPECTED_IMAGES[@]}"; do
            _ids=$(_docker_compose ps -a -q "$_svc") || return 1
            [ -n "$_ids" ] || { _ready=no; continue; }
            for _cid in $_ids; do
                _state=$(docker inspect --format '{{.Image}} {{.RestartCount}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$_cid") || return 1
                read -r _image _restarts _status _health <<< "$_state"
                case "$_restarts" in ''|*[!0-9]*) return 1 ;; esac
                # An empty expected ID means the image was absent on a fresh
                # install and Compose pulled it during `up -d`; nothing to compare.
                _want=${_DOCKER_EXPECTED_IMAGES[$_svc]}
                if { [ -n "$_want" ] && [ "$_image" != "$_want" ]; } || [ "$_restarts" != "${_DOCKER_RESTART_COUNTS[$_cid]:-0}" ]; then
                    print_warning "$_svc has an unexpected image or restarted during deployment."
                    return 1
                fi
                [ "$_status" = running ] || _ready=no
                case "$_health" in
                    healthy) : ;;
                    none)
                        [ "${_DOCKER_HEALTH_REQUIRED[$_svc]:-no}" = no ] || _ready=no
                        ;;
                    *) _ready=no ;;
                esac
                _sample="${_sample} ${_cid}"
            done
        done
        _now=$(date +%s)
        [ "$_now" -le "$deadline" ] || break
        if [ "$_ready" = yes ]; then
            if [ -z "$_healthy_since" ] || [ "$_sample" != "$_previous" ]; then
                _healthy_since=$_now
            elif [ "$((_now - _healthy_since))" -ge 10 ]; then
                print_status "All services have the expected images and remained healthy for 10 seconds."
                return 0
            fi
        else
            _healthy_since=""
        fi
        _previous=$_sample
        _delay=$((deadline - _now))
        [ "$_delay" -gt 0 ] || break
        [ "$_delay" -le 2 ] || _delay=2
        sleep "$_delay"
    done
    print_warning "Services were not confirmed healthy after ${DOCKER_WAIT_TIMEOUT}s. The stack is left running and nothing was rolled back."
    return 2
}

# Post-install summary — per-type entry point, management hints. Secrets are
# NEVER printed; the operator is pointed at the 0600 .env file that holds them.
show_docker_final_info() {
    resolve_display_server_ip
    local ip="${RESOLVED_SERVER_IP:-your-server-ip}"
    local env_file="$DOCKER_ENV_FILE"
    # HTTPS URL port suffix — omitted when the port is the scheme default (443).
    local _https_sfx=""
    [ "$DOCKER_HTTPS_PORT" != "443" ] && _https_sfx=":${DOCKER_HTTPS_PORT}"
    {
        echo
        echo "========================================="
        if [ "$UPGRADE_SCENARIO" = "yes" ]; then
            echo "  🐳 BunkerWeb Docker stack upgraded!"
        elif [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
            echo "  🐳 BunkerWeb Docker stack reconfigured!"
        else
            echo "  🐳 BunkerWeb Docker stack is up!"
        fi
        echo "========================================="
        echo
        if [ "$UPGRADE_SCENARIO" = "yes" ]; then
            echo "  ⬆️  Upgraded            : ${DOCKER_INSTALLED_VERSION:-unknown} -> ${DOCKER_IMAGE_TAG}"
            [ -n "$BACKUP_DIRECTORY" ] && \
                echo "  💾 Pre-upgrade backup : $BACKUP_DIRECTORY"
            [ "$DOCKER_COMPOSE_RENDER_MODE" = "preserve" ] && \
                echo "  📄 docker-compose.yml : kept as you had it (only the image tag changed)"
        fi
        echo "  📂 Compose directory : $DOCKER_PROJECT_DIR"
        echo "  📦 Installation type : $INSTALL_TYPE"
        [ "$INSTALL_TYPE" = "full" ] && \
            echo "  🧩 Variant           : $([ "$DOCKER_AUTOCONF" = "yes" ] && echo "autoconf" || echo "standard")"
        echo "  🏷️  Image tag         : $DOCKER_IMAGE_TAG"
        echo
        echo "  🔑 Secrets (admin password, API token, DB password, ...) are stored in"
        echo "     the generated env file — readable by root only (mode 0600):"
        echo "       $env_file"
        echo "     Inspect a single value with, e.g.:"
        echo "       grep '^ADMIN_PASSWORD=' \"$env_file\""
        echo
        case "$INSTALL_TYPE" in
            full)
                echo "  🧙 Finish setup in the web wizard:"
                echo "       https://${ip}${_https_sfx}/setup"
                echo "     (self-signed certificate on first boot — accept the browser warning)"
                echo
                echo "  👤 Web UI admin username : ${UI_ADMIN_USERNAME_INPUT}"
                echo "  🔑 Web UI admin password : see ADMIN_PASSWORD in $env_file"
                [ "$DOCKER_AUTOCONF" = "yes" ] && {
                    echo
                    echo "  🤖 Autoconf is active — label your service containers with"
                    echo "     'bunkerweb.*' labels and they are configured automatically."
                }
                ;;
            manager)
                echo "  🌐 Web UI:  http://${ip}:${DOCKER_UI_PORT}"
                echo
                echo "  👤 Web UI admin username : ${UI_ADMIN_USERNAME_INPUT}"
                echo "  🔑 Web UI admin password : see ADMIN_PASSWORD in $env_file"
                echo
                echo "  🔗 Managed worker instances: ${BUNKERWEB_INSTANCES_INPUT:-<none yet>}"
                echo "  🔑 Shared API token: see API_TOKEN in $env_file"
                echo "     Set the SAME API_TOKEN value on every worker host."
                ;;
            worker)
                echo "  🛰️  This worker is managed by a remote Scheduler/Manager."
                echo "  🔗 Manager IP(s) allowed to push config: ${MANAGER_IP_INPUT}"
                echo
                echo "  ⚠️  Host TCP port ${DOCKER_API_PORT} (internal API) is published on 0.0.0.0."
                echo "     Firewall it so ONLY the manager IP(s) above can reach it."
                echo
                echo "  🔑 Shared API token: see API_TOKEN in $env_file"
                echo "     It must match the manager's API_TOKEN exactly."
                ;;
            scheduler)
                echo "  🧠 Headless Scheduler — no Web UI on this host."
                echo "  🔗 Managed worker instances: ${BUNKERWEB_INSTANCES_INPUT:-<none yet>}"
                echo "  🔑 Shared API token: see API_TOKEN in $env_file"
                echo "     Set the SAME API_TOKEN value on every worker host."
                echo "  🗄️  Database: see DATABASE_URI in $env_file"
                ;;
            ui)
                echo "  🌐 Web UI:  http://${ip}:${DOCKER_UI_PORT}"
                echo
                echo "  👤 Web UI admin username : ${UI_ADMIN_USERNAME_INPUT}"
                echo "  🔑 Web UI admin password : see ADMIN_PASSWORD in $env_file"
                echo
                echo "  🗄️  This UI shares the database — see DATABASE_URI in $env_file"
                ;;
            api)
                echo "  🌐 FastAPI service:  http://${ip}:${DOCKER_FASTAPI_PORT}"
                echo
                echo "  👤 FastAPI admin username : ${API_USERNAME_INPUT}"
                echo "  🔑 FastAPI admin password : see API_PASSWORD in $env_file"
                echo
                echo "  🛡️  Put this API behind a BunkerWeb instance before exposing it publicly."
                ;;
        esac
        case "$INSTALL_TYPE" in
            worker|scheduler) ;;
            *) print_server_ip_note ;;
        esac
        echo
        echo "  ⚙️  Manage the stack (run from $DOCKER_PROJECT_DIR):"
        echo "       docker compose ps           # status"
        echo "       docker compose logs -f      # follow logs"
        echo "       docker compose down         # stop"
        case "$INSTALL_TYPE" in
            full|manager)
                echo
                echo "  🗄️  The MariaDB root password is randomized at first boot; it is not"
                echo "     needed for BunkerWeb. Retrieve it once with:"
                echo "       docker compose logs bw-db | grep -i 'GENERATED ROOT PASSWORD'"
                ;;
        esac
        echo "========================================="
        echo
    } >&"${_BW_OUT_FD:-1}"
}

# Back up a file that is about to be overwritten. Secrets stay 0600.
_docker_backup_file() {
    local f="$1" bak
    [ -f "$f" ] || return 0
    bak="${f}.bak.$(date +%s)"
    cp -p "$f" "$bak" 2>/dev/null || cp "$f" "$bak"
    chmod 600 "$bak" 2>/dev/null || true
    print_warning "Backed up existing $(basename "$f") to $(basename "$bak")"
    # The copy keeps what the file held before this run, passwords and DATABASE_URI included (mode 0600).
    case "$(basename "$f")" in
        .env) print_warning "$(basename "$bak") still holds the previous DATABASE_URI and passwords: remove it (shred -u) once the new configuration works." ;;
    esac
}

# Guard against clobbering an existing stack in the target directory.
# Aborts unless the operator opts in (interactive prompt, or --overwrite-compose).
_docker_check_existing() {
    local existing=""
    [ -f "$DOCKER_COMPOSE_FILE" ] && existing="docker-compose.yml"
    [ -f "$DOCKER_ENV_FILE" ] && existing="${existing:+$existing, }.env"
    [ -n "$existing" ] || return 0

    # An upgrade of a stack this script generated is not a clobber. Both files
    # are backed up either way; what is decided here is whether the compose file
    # gets regenerated from the current template or preserved as the operator
    # left it. .env is always rebuilt, with hand-added keys carried over.
    if _docker_stack_update_mode; then
        _docker_backup_file "$DOCKER_ENV_FILE"
        if [ -L "$DOCKER_COMPOSE_FILE" ]; then
            DOCKER_COMPOSE_RENDER_MODE="preserve"
            print_status "Keeping the symlinked docker-compose.yml and its target; --overwrite-compose does not replace symlinks."
        elif [ "$DOCKER_OVERWRITE_EXISTING" = "yes" ]; then
            DOCKER_COMPOSE_RENDER_MODE="rerender"
            print_status "Regenerating docker-compose.yml from the current template (--overwrite-compose)."
        elif _docker_compose_is_pristine; then
            DOCKER_COMPOSE_RENDER_MODE="rerender"
            print_status "docker-compose.yml matches this script's template — regenerating it so new services and settings land."
        else
            DOCKER_COMPOSE_RENDER_MODE="preserve"
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                if ! tui_yesno "Compose File Modified" \
"docker-compose.yml in $DOCKER_PROJECT_DIR does not match what this
script generates — it looks hand-edited, is a symlink, or predates the
checksum the installer now records.

Keep your file and change only the image tag? (recommended)

Answering No regenerates it from the current template; a .bak copy of
your version is kept either way." "yes"; then
                    DOCKER_COMPOSE_RENDER_MODE="rerender"
                fi
            else
                print_warning "docker-compose.yml looks hand-edited — keeping it; only the image tag changes."
                print_warning "Pass --overwrite-compose to regenerate it from the current template instead."
            fi
        fi
        [ "$DOCKER_COMPOSE_RENDER_MODE" = "rerender" ] && _docker_backup_file "$DOCKER_COMPOSE_FILE"
        return 0
    fi

    if [ -L "$DOCKER_COMPOSE_FILE" ]; then
        print_error "Refusing to replace a symlinked docker-compose.yml; update its target manually."
        exit 1
    fi
    print_warning "Found existing files in $DOCKER_PROJECT_DIR: $existing"
    if [ "$DOCKER_OVERWRITE_EXISTING" = "yes" ]; then
        print_status "Proceeding with overwrite (--overwrite-compose)."
    elif [ "$INTERACTIVE_MODE" = "yes" ]; then
        if ! tui_yesno "Existing Stack Files" \
            "Existing files in $DOCKER_PROJECT_DIR: ${existing}.\nThey will be backed up (.bak.<timestamp>) and overwritten.\n\nContinue?" "no"; then
            print_error "Aborted — existing files left untouched."
            exit 0
        fi
    else
        print_error "Existing compose files present. Re-run with --overwrite-compose to replace them."
        print_error "If this is a BunkerWeb stack generated by this script, it would have been upgraded in place;"
        print_error "the .env file carries no 'generated by install-bunkerweb.sh' header, so it is not recognised as one."
        exit 1
    fi
    _docker_backup_file "$DOCKER_COMPOSE_FILE"
    _docker_backup_file "$DOCKER_ENV_FILE"
    DOCKER_COMPOSE_RENDER_MODE="rerender"
}

# Install types that own no database, so there is nothing to back up before an
# upgrade. Shared by the Linux and Docker pre-upgrade backups.
_skip_backup_for_type() {
    case "$INSTALL_TYPE" in
        worker|ui|api) return 0 ;;
        *)             return 1 ;;
    esac
}

# The pre-upgrade backup directory: private (0700) and owned by this user, never one somebody else prepared.
# Default: a fresh mktemp -d under /var/tmp, whose name cannot be guessed or pre-created. An operator-chosen path is
# created if missing and must then be a real directory (no link: chmod would follow it) owned by this user.
_docker_prepare_backup_dir() {
    if [ -z "$BACKUP_DIRECTORY" ]; then
        BACKUP_DIRECTORY=$(mktemp -d "/var/tmp/bunkerweb-backup-$(date +%Y%m%d-%H%M%S).XXXXXX" 2>/dev/null) || return 1
        return 0
    fi
    mkdir -p -- "$BACKUP_DIRECTORY" 2>/dev/null || return 1
    [ -d "$BACKUP_DIRECTORY" ] && [ ! -L "$BACKUP_DIRECTORY" ] || return 1
    [ "$(stat -c %u -- "$BACKUP_DIRECTORY" 2>/dev/null)" = "$(id -u)" ] || return 1
    chmod 700 -- "$BACKUP_DIRECTORY"
}

# Pre-upgrade database backup for a Docker stack — the counterpart of
# perform_upgrade_backup() on the Linux side. Runs bwcli inside the scheduler
# container and copies the archive out onto the host.
_docker_upgrade_backup() {
    [ "$UPGRADE_SCENARIO" = "yes" ] || return 0

    if _skip_backup_for_type; then
        print_status "Skipping pre-upgrade backup (a ${INSTALL_TYPE} stack owns no database)."
        return 0
    fi
    if [ "$AUTO_BACKUP" != "yes" ]; then
        print_warning "Automatic backup disabled. Ensure you already performed a manual backup (see https://docs.bunkerweb.io/latest/upgrading)."
        return 0
    fi

    # bwcli runs *inside* the container, so the scheduler has to be up. docker cp
    # would work against a stopped container, but `exec` would not.
    if ! _docker_compose ps --services --status running 2>/dev/null | grep -qx bw-scheduler; then
        print_warning "The bw-scheduler container is not running, so no automatic backup can be taken."
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            if tui_yesno "Pre-upgrade Backup" \
                "⚠️  bw-scheduler is not running, so no automatic backup can be taken.\n\nUpgrade anyway, without a backup?" "no"; then
                print_warning "Continuing without a backup at your request."
                return 0
            fi
            print_status "Upgrade cancelled."
            exit 0
        fi
        print_error "bw-scheduler is not running — cannot take the pre-upgrade backup."
        print_error "Start the stack first (docker compose up -d), or re-run with --no-auto-backup to upgrade without one."
        exit 1
    fi

    _docker_prepare_backup_dir || {
        print_error "Unable to create backup directory ${BACKUP_DIRECTORY:-under /var/tmp}: it must be a real directory owned by the user running the installer, not a link."
        exit 1
    }
    print_step "💾 Creating pre-upgrade backup in $BACKUP_DIRECTORY"

    # -d is mandatory and BACKUP_DIRECTORY must NOT be exported into the
    # container: bwcli only auto-creates the directory when it differs from the
    # plugin default, and setting the env var makes the custom path *become*
    # that default, so the command would exit 1 on a stack whose backup
    # directory does not exist yet (a fresh install, or USE_BACKUP=no).
    local _in_container="/var/tmp/bunkerweb-upgrade-backup" _cid _ok="yes"
    _docker_compose exec -T bw-scheduler bwcli plugin backup save -d "$_in_container" || _ok="no"
    if [ "$_ok" = "yes" ]; then
        _cid=$(_docker_compose ps -q bw-scheduler 2>/dev/null)
        if [ -z "$_cid" ] || ! docker cp "${_cid}:${_in_container}/." "$BACKUP_DIRECTORY/"; then
            _ok="no"
        fi
    fi
    # Exit code 0 is not evidence on its own — confirm an archive actually landed.
    if [ "$_ok" = "yes" ] && [ -z "$(find "$BACKUP_DIRECTORY" -maxdepth 1 -name '*.zip' -size +0 -print -quit 2>/dev/null)" ]; then
        print_error "The backup command reported success but produced no archive in $BACKUP_DIRECTORY."
        _ok="no"
    fi

    if [ "$_ok" = "yes" ]; then
        # The scheduler container runs as a non-root user, so docker cp writes
        # the archive with that UID. Normalise it to root, like every other
        # sensitive file this script produces.
        chown -R root: "$BACKUP_DIRECTORY" 2>/dev/null || true
        print_status "Backup completed: $BACKUP_DIRECTORY"
        return 0
    fi

    print_error "Pre-upgrade backup failed. Nothing was upgraded yet."
    if [ "$INTERACTIVE_MODE" = "yes" ] \
        && tui_yesno "Pre-upgrade Backup" \
            "⚠️  The pre-upgrade backup failed. Upgrade anyway, without a backup?" "no"; then
        print_warning "Continuing without a backup at your request."
        return 0
    fi
    print_error "Take a backup manually (see https://docs.bunkerweb.io/latest/upgrading),"
    print_error "or re-run with --no-auto-backup to upgrade without one."
    exit 1
}

# Confirm the containers really came up on the new version. For a floating tag
# there is nothing to compare against, so this only reports what is running.
_docker_verify_running_version() {
    local _svc _running
    _svc=$(_docker_probe_service)
    [ -n "$_svc" ] || return 0
    _running=$(_docker_compose exec -T "$_svc" cat /usr/share/bunkerweb/VERSION 2>/dev/null | tr -d '[:space:]')
    if [ -z "$_running" ]; then
        print_warning "Could not read /usr/share/bunkerweb/VERSION from '$_svc' to confirm the upgrade."
        return 1
    fi
    print_status "Running version (${_svc}): ${_running}"
    # Compare as tags, so 1.6.15~rc1 in the container matches the 1.6.15-rc1 tag.
    if ! _docker_tag_is_floating "$DOCKER_IMAGE_TAG" \
        && [ "$(derive_docker_image_tag "$_running")" != "$DOCKER_IMAGE_TAG" ]; then
        print_warning "Running version (${_running}) does not match the requested tag (${DOCKER_IMAGE_TAG})."
        return 1
    fi
    return 0
}

# Orchestrator for INSTALL_TYPE=docker. Renders files, brings the stack up,
# waits for readiness, prints the summary. Called from main(); exits the script.
docker_install_flow() {
    # Runs only after the operator confirmed the configuration. _docker_ensure_runtime
    # performs any Docker install that check_docker_prereqs deferred — so the first
    # system mutation of the Docker path happens here, post-confirm, exactly like
    # the Linux phases run only after the same confirm screen.
    _docker_ensure_runtime

    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        print_step "🐳 Upgrading the BunkerWeb Docker stack in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
        print_step "🐳 Applying the new TOTP_ENCRYPTION_KEYS in $DOCKER_PROJECT_DIR"
    else
        print_step "🐳 Generating the BunkerWeb Docker stack in $DOCKER_PROJECT_DIR"
    fi

    # Back up BEFORE anything on disk changes, so a failure here leaves the
    # running stack and its files exactly as they were.
    _docker_upgrade_backup

    _docker_snapshot_upgrade_files || { print_error "Cannot save the original upgrade files."; exit 1; }
    _docker_check_existing
    _docker_capture_env_extras || { print_error "Cannot safely preserve the existing Docker .env."; exit 1; }
    render_docker_env
    _docker_restore_env_extras
    if [ "$DOCKER_COMPOSE_RENDER_MODE" = "preserve" ]; then
        print_status "Keeping the existing docker-compose.yml; only the image tag changed."
        # A hand-edited compose may reference a variable the regenerated .env no
        # longer defines — catch that here rather than halfway through `up -d`.
        if ! _docker_compose config -q >/dev/null 2>&1; then
            print_error "The existing docker-compose.yml failed validation against the updated .env:"
            _docker_compose config >/dev/null || true
            print_error "Fix docker-compose.yml, or re-run with --overwrite-compose to regenerate it."
            exit 1
        fi
    else
        render_docker_compose || exit 1
        _docker_record_compose_checksum
    fi

    if [ "$DOCKER_PULL" = "yes" ]; then
        print_step "📥 Pulling container images"
        if ! _docker_compose pull; then
            print_error "Failed to pull the container images."
            if [ "$UPGRADE_SCENARIO" = "yes" ]; then
                print_error "The stack was NOT recreated — the previous version is still running."
            fi
            exit 1
        fi
    fi

    if ! _docker_prepare_upgrade_verification; then
        print_error "Could not resolve deployment images and restart baselines; no containers were recreated."
        exit 1
    fi

    print_step "🚀 Starting the stack"
    # Deliberately `up -d` rather than the `down` + `up -d` of the manual
    # procedure in docs/upgrading.md: Compose recreates only the containers
    # whose image actually changed, so downtime is shorter and no volume is
    # ever in play. Do not "fix" this to match the docs.
    # No --remove-orphans: a topology change is already gated behind
    # --force-type-change, and running it with a mismatched project name would
    # remove containers this stack does not own.
    local _verified=yes _timed_out=no _rc=0 _up_args=(up -d)
    # A reconfiguration changes no image: never pull, recreate only what the new environment touches.
    [ "$DOCKER_RECONFIGURATION" != "yes" ] || _up_args+=(--pull never)
    _DOCKER_RECREATION_STARTED=yes
    if ! _docker_compose "${_up_args[@]}"; then
        _verified=no
    else
        wait_for_docker_stack_ready || _rc=$?
        # A slow first start (DB connect, migration, first job run, first push)
        # is not a failed deployment: warn, keep the stack, exit 2.
        if [ "$_rc" = 2 ]; then
            _timed_out=yes
        elif [ "$_rc" != 0 ]; then
            _verified=no
        fi
        [ "$_rc" = 0 ] || print_warning "Check progress with: cd $DOCKER_PROJECT_DIR && docker compose ps"
        [ "$_timed_out" = no ] || print_warning "Wait longer with --docker-wait-timeout N."
    fi

    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        _docker_verify_running_version   || _verified="no"
        if [ "$_verified" != "yes" ]; then
            print_error "Upgrade verification failed — see the warnings above."
            # No automatic rollback: 'alembic upgrade head' may already have
            # migrated the schema, and putting the old tag back would leave an
            # old binary running against a new schema. Restore first, redeploy
            # second — the order the documented rollback uses.
            print_error "Do NOT simply redeploy the old tag: the database schema may already be migrated."
            if [ -n "$BACKUP_DIRECTORY" ]; then
                print_error "Restore the pre-upgrade backup in ${BACKUP_DIRECTORY} first, then redeploy tag '${DOCKER_INSTALLED_TAG}':"
            else
                print_error "Restore a backup first, then redeploy tag '${DOCKER_INSTALLED_TAG}':"
            fi
            print_error "  https://docs.bunkerweb.io/latest/upgrading#rollback"
            exit 1
        fi
    fi
    [ "$_verified" = yes ] || { print_error "The stack did not become ready."; exit 1; }

    show_docker_final_info
    if [ "$_timed_out" = yes ]; then
        print_warning "The services were not confirmed healthy within ${DOCKER_WAIT_TIMEOUT}s; nothing was rolled back."
        exit 2
    fi
}

# Generate a URL-safe random secret of N characters (default 32), all in [A-Za-z0-9].
# tr drops the "+", "/" and "=" of openssl's base64, so that output can fall short of N; a short
# result goes on to the next source instead of being returned (the web UI drops a
# TOTP_ENCRYPTION_KEYS entry that is not exactly 43 characters long). When neither openssl nor
# /dev/urandom supplies N characters it fails with nothing on stdout: never derive a secret from
# the clock. Callers: VAR=$(generate_secret N) || secret_generation_failed
generate_secret() {
    local length="${1:-32}"
    local out=""

    if command -v openssl >/dev/null 2>&1; then
        out=$(openssl rand -base64 $((length * 2)) 2>/dev/null | tr -dc 'A-Za-z0-9' | head -c "$length")
    fi

    if [ "${#out}" -lt "$length" ] && [ -r /dev/urandom ]; then
        out=$(LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$length")
    fi

    [ "${#out}" -ge "$length" ] || return 1

    printf '%s' "$out"
}

# Stop the run when generate_secret failed. An exit inside $(...) would only leave the subshell,
# so each caller checks the status and calls this.
secret_generation_failed() {
    print_error "Cannot generate a random secret: neither openssl nor /dev/urandom returned enough data."
    print_error "Install openssl or make /dev/urandom readable, then re-run."
    exit 1
}

# Generates a UI admin password matching the UI regex (≥8, lower/upper/digit/special): 18 + Aa1!.
generate_ui_admin_password() {
    local base
    base=$(generate_secret 18) || return 1
    printf '%sAa1!' "$base"
}

# Validate a UI admin password against the same character classes the UI requires.
# Returns 0 if valid, 1 otherwise.
validate_ui_admin_password() {
    local pw="$1"

    if [ -z "$pw" ] || [ "${#pw}" -lt 8 ]; then
        return 1
    fi
    [[ "$pw" =~ [a-z] ]] || return 1
    [[ "$pw" =~ [A-Z] ]] || return 1
    [[ "$pw" =~ [0-9] ]] || return 1
    [[ "$pw" =~ [^A-Za-z0-9] ]] || return 1
    # CR/LF would split the line-oriented files the password is written to.
    [[ "$pw" == *$'\n'* || "$pw" == *$'\r'* ]] && return 1
    return 0
}

# DB password — looser than UI rule (MariaDB/Postgres accept short/digit-only).
# Rejects chars that break unquoted shell + SQL pipelines (CREATE USER, GRANT, DSN).
validate_db_password() {
    local pw="$1"

    if [ -z "$pw" ] || [ "${#pw}" -lt 8 ]; then
        return 1
    fi
    # Reject ' " \ ` — break heredoc CREATE USER, DSN assembly, shell history.
    if [[ "$pw" == *\'* ]] || [[ "$pw" == *\"* ]] || [[ "$pw" == *\\* ]] || [[ "$pw" == *\`* ]]; then
        return 1
    fi
    # CR/LF would split the line-oriented files the password is written to.
    [[ "$pw" == *$'\n'* || "$pw" == *$'\r'* ]] && return 1
    return 0
}

# Redis requirepass — written into redis.conf via _redis_conf_set.
# Reject whitespace and chars that break the config line or shell/DSN assembly.
validate_redis_password() {
    local pw="$1"

    if [ -z "$pw" ] || [ "${#pw}" -lt 8 ]; then
        return 1
    fi
    # Reject ' " \ ` # and whitespace — break redis.conf requirepass line, DSN, shell history.
    if [[ "$pw" == *\'* ]] || [[ "$pw" == *\"* ]] || [[ "$pw" == *\\* ]] || [[ "$pw" == *\`* ]] \
        || [[ "$pw" == *"#"* ]] || [[ "$pw" =~ [[:space:]] ]]; then
        return 1
    fi
    return 0
}

# DB identifier — SQL-safe ASCII that survives a URL path component intact.
# Matches MariaDB/Postgres unquoted-identifier rules.
validate_db_identifier() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 63 ] || return 1
    [[ "$s" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]
}

# Hostname / IPv4 / IPv6 — rejects whitespace, shell metas, @:/ DSN separators.
# Two valid shapes: bracketed IPv6 `[2001:db8::1]`, or alnum-leading host (RFC 1123 §2.1).
# Leading dash explicitly rejected — `mariadb -h -Smalicious` would otherwise inject `-S`.
validate_db_host() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 253 ] || return 1
    [[ "$s" =~ ^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9][A-Za-z0-9._-]*)$ ]]
}

# UI admin username — mirrors UI's server-side rule (alnum + . _ -, 1–64 chars).
# Catches malformed values before they land in ui.env and gunicorn rejects on first boot.
validate_ui_admin_username() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 64 ] || return 1
    [[ "$s" =~ ^[A-Za-z0-9._-]+$ ]]
}

# Docker image tag — Docker Hub tag grammar: first char alnum or '_', then
# alnum/'.'/'_'/'-', 1–128 chars. A leading '.' or '-' is invalid.
# Rejects ':' and '/' so callers always form "${image}:${tag}" themselves.
validate_docker_image_tag() {
    local s="$1"
    [ -n "$s" ] || return 1
    [ "${#s}" -le 128 ] || return 1
    [[ "$s" =~ ^[A-Za-z0-9_][A-Za-z0-9._-]*$ ]]
}

# Turn a BunkerWeb version into a Docker-Hub-safe image tag.
# Debian-style versions use '~' (e.g. 1.6.10~rc7) which Docker tags forbid → '-'.
# Empty input falls back to "latest".
derive_docker_image_tag() {
    local v="${1:-}"
    if [ -z "$v" ]; then
        printf 'latest'
        return 0
    fi
    printf '%s' "${v//\~/-}"
}

# A tag that does not start with a digit is a floating alias (latest, testing,
# dev, ...) rather than a pinned version: the image behind it moves without the
# tag string changing, so tag equality proves nothing about what is running.
_docker_tag_is_floating() {
    case "${1:-}" in
        [0-9]*) return 1 ;;
        *)      return 0 ;;
    esac
}

# Numeric X.Y.Z core of a version or tag, with any pre-release suffix dropped:
# 1.6.15-rc1 -> 1.6.15, 1.6.15~rc1 -> 1.6.15, 1.6.15 -> 1.6.15. Empty when the
# argument is not a dotted numeric version at all (latest/testing/dev).
_docker_version_core() {
    local v="${1:-}"
    v="${v%%[-~]*}"
    case "$v" in
        [0-9]*[!0-9.]*) printf '' ;;
        [0-9]*)         printf '%s' "$v" ;;
        *)              printf '' ;;
    esac
}

# Pre-release rank for a version/tag whose numeric core already matches
# another one: stable (no `-`/`~` suffix) always outranks every pre-release,
# and within a family a higher N outranks a lower one. Maps to a fixed-width
# token so a plain lexicographic sort orders the whole ladder correctly:
# "al" < "be" < "rc" < "zzz", i.e. alphaN < betaN < rcN < stable. An
# unrecognised suffix ranks as stable, never as older than a known
# pre-release. BunkerWeb ships `1.7.0~beta` before `1.7.0~rc1`, so ranking
# beta as stable made that upgrade look like a downgrade and refuse to run.
_docker_prerelease_rank() {
    local v="${1:-}" suffix n
    suffix="${v#*[-~]}"
    [ "$suffix" = "$v" ] && { printf 'zzz'; return 0; }
    case "$suffix" in
        alpha*) n="${suffix#alpha}" ;;
        beta*)  n="${suffix#beta}" ;;
        rc*)    n="${suffix#rc}" ;;
        *)      printf 'zzz'; return 0 ;;
    esac
    # A bare `beta` (no number) is the first of its family.
    n="${n%%[!0-9]*}"
    [ -n "$n" ] || n=0
    case "$suffix" in
        alpha*) printf 'al%05d' "$((10#$n))" ;;
        beta*)  printf 'be%05d' "$((10#$n))" ;;
        rc*)    printf 'rc%05d' "$((10#$n))" ;;
    esac
}

# 0 when $2 (target) is an OLDER release than $1 (installed): either a lower
# numeric core, or the same core with an older pre-release rank (stable beats
# any rcN, a higher rcN beats a lower one, rcN -> stable is always forward).
# Comparing the full strings would break the core check, because `sort -V`
# orders 1.6.15 BEFORE 1.6.15-rc1.
# Returns 1 (not a downgrade) whenever either side has no comparable core,
# which also leaves floating tags (latest, testing) unordered.
_docker_is_downgrade() {
    local _from_core _to_core _from_rank _to_rank _older
    _from_core=$(_docker_version_core "${1:-}")
    _to_core=$(_docker_version_core "${2:-}")
    [ -n "$_from_core" ] && [ -n "$_to_core" ] || return 1
    if [ "$_from_core" = "$_to_core" ]; then
        _from_rank=$(_docker_prerelease_rank "${1:-}")
        _to_rank=$(_docker_prerelease_rank "${2:-}")
        [ "$_from_rank" = "$_to_rank" ] && return 1
        _older=$(printf '%s\n%s\n' "$_from_rank" "$_to_rank" | sort | head -n1)
        [ "$_older" = "$_to_rank" ]
        return $?
    fi
    _older=$(printf '%s\n%s\n' "$_from_core" "$_to_core" | sort -V | head -n1)
    [ "$_older" = "$_to_core" ]
}

# URL-encode for SQLAlchemy DSN user:password — escapes @ : / % ? # & cleanly.
# Requires python3 (refuse pass-through; reserved chars would corrupt the DSN).
urlencode_dsn_part() {
    local raw="$1"
    if ! command -v python3 >/dev/null 2>&1; then
        print_error "python3 is required to safely URL-encode database credentials."
        print_error "Install python3 (apt install python3 / dnf install python3) and retry."
        return 1
    fi
    python3 -c 'import sys, urllib.parse; sys.stdout.write(urllib.parse.quote(sys.argv[1], safe=""))' "$raw"
}

# Default TCP port per external-DB engine.
default_db_port() {
    case "$1" in
        mariadb|mysql) echo "3306" ;;
        postgresql)    echo "5432" ;;
        *)             echo "" ;;
    esac
}

# ---------------------------------------------------------------------------
# Default env-file templates — mirror what BunkerWeb start scripts write
# (src/linux/scripts/{start,bunkerweb-ui,bunkerweb-scheduler,bunkerweb-api}.sh).
# Each helper only writes when the file is empty/missing; caller's set_config_kv
# patches the resulting template in place.
# ---------------------------------------------------------------------------

# Write a default env template to $1 only when it is empty/absent; the template
# body is read from stdin. Applies the canonical root:nginx 0660 config perms.
_write_env_template_if_empty() {
    local config_file="$1"
    [ -s "$config_file" ] && return 0
    ensure_config_file "$config_file"
    cat > "$config_file"
    chown root:nginx "$config_file" 2>/dev/null || true
    chmod 660 "$config_file" 2>/dev/null || true
}

write_default_variables_env_template() {
    _write_env_template_if_empty "$1" <<'EOF'
# BunkerWeb runtime configuration (shared across scheduler, UI and API).
# The IS_LOADING flag is managed automatically by the deb/rpm postinstall
# and the wizard; do not pre-seed it here.
SERVER_NAME=
DNS_RESOLVERS=86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1
HTTP_PORT=80
HTTPS_PORT=443
API_LISTEN_IP=127.0.0.1
API_TOKEN=
KEEP_CONFIG_ON_RESTART=no
# Shared database connection (read by scheduler, UI and API).
# Defaults to SQLite when unset. Examples:
#   sqlite:////var/lib/bunkerweb/db.sqlite3
#   mariadb+pymysql://bunkerweb:password@127.0.0.1:3306/bw_db
#   postgresql+psycopg://bunkerweb:password@127.0.0.1:5432/bw_db
# DATABASE_URI=
# DATABASE_LOG_LEVEL=warning
# DATABASE_RETRY_TIMEOUT=60
EOF
}

write_default_ui_env_template() {
    _write_env_template_if_empty "$1" <<'EOF'
# OVERRIDE_ADMIN_CREDS=no
ADMIN_USERNAME=
ADMIN_PASSWORD=
# FLASK_SECRET=changeme
# TOTP_ENCRYPTION_KEYS=changeme
LISTEN_ADDR=127.0.0.1
# LISTEN_PORT=7000
# MAX_CONTENT_LENGTH=50MB
FORWARDED_ALLOW_IPS=127.0.0.1,::1
PROXY_ALLOW_IPS=127.0.0.1,::1
# ENABLE_HEALTHCHECK=no
LOG_LEVEL=info
LOG_TYPES=file
# LOG_FILE_PATH=/var/log/bunkerweb/ui.log
EOF
}

write_default_scheduler_env_template() {
    _write_env_template_if_empty "$1" <<'EOF'
LOG_LEVEL=info
LOG_TYPES=file
# LOG_FILE_PATH=/var/log/bunkerweb/scheduler.log
# in seconds
HEALTHCHECK_INTERVAL=30

# in seconds (how long a reload waits for an instance to answer: the greatest of 30, RELOAD_MIN_TIMEOUT and 3 * the number of services, at most 120)
RELOAD_MIN_TIMEOUT=5
EOF
}

write_default_api_env_template() {
    _write_env_template_if_empty "$1" <<'EOF'
# ==============================
# BunkerWeb API Configuration
# This file lists all supported API environment variables with their defaults.
# Uncomment and adjust as needed. Lines starting with # are ignored.
# ==============================

# --- Network & Proxy ---
# Listen address/port for the API
LISTEN_ADDR=127.0.0.1
LISTEN_PORT=8888
# Trusted proxy IPs for X-Forwarded-* headers (comma-separated).
# Default is restricted to loopback for security.
FORWARDED_ALLOW_IPS=127.0.0.1,::1
# Trusted proxy IPs for PROXY protocol (comma-separated).
# Defaults to FORWARDED_ALLOW_IPS when unset.
PROXY_ALLOW_IPS=127.0.0.1,::1

# --- Logging & Runtime ---
# LOG_LEVEL affects most components; CUSTOM_LOG_LEVEL overrides when provided.
# LOG_LEVEL=info
LOG_TYPES=file
# LOG_FILE_PATH=/var/log/bunkerweb/api.log
# Number of workers/threads (auto if unset).
# MAX_WORKERS=<auto>
# MAX_THREADS=<auto>

# --- Authentication & Authorization ---
# Optional admin Bearer token (grants full access when provided).
# API_TOKEN=changeme
# Bootstrap admin user (created/validated on startup if provided).
# API_USERNAME=
# API_PASSWORD=
# Force re-applying bootstrap admin credentials on startup (use with care).
# OVERRIDE_API_CREDS=no
# Fine-grained ACLs can be enabled/disabled here.
# API_ACL_BOOTSTRAP_FILE=

# --- IP allowlist ---
# Enable and shape inbound IP allowlist for the API.
# API_WHITELIST_ENABLED=yes
WHITELIST_IPS=127.0.0.1

# --- FastAPI surface ---
# Customize or disable documentation endpoints. Use 'disabled' to turn off.
# API_TITLE=BunkerWeb API
# API_DOCS_URL=/docs
# API_REDOC_URL=/redoc
# API_OPENAPI_URL=/openapi.json
# Mount the API under a subpath (useful behind reverse proxies).
# API_ROOT_PATH=

# --- TLS/SSL ---
# Enable TLS for the API listener (requires cert and key).
# API_SSL_ENABLED=no
# Path to PEM-encoded certificate and private key.
# API_SSL_CERTFILE=/etc/ssl/certs/bunkerweb-api.crt
# API_SSL_KEYFILE=/etc/ssl/private/bunkerweb-api.key
# Optional chain/CA bundle and cipher suite.
# API_SSL_CA_CERTS=
# API_SSL_CIPHERS_CUSTOM=
# API_SSL_CIPHERS_LEVEL=modern   # choices: modern|intermediate

# --- Biscuit keys & policy ---
# Bind token to client IP (except private ranges).
# CHECK_PRIVATE_IP=yes
# Biscuit token lifetime in seconds (0 disables expiry).
# API_BISCUIT_TTL_SECONDS=3600
# Provide Biscuit keys via env (hex) instead of files.
# BISCUIT_PUBLIC_KEY=
# BISCUIT_PRIVATE_KEY=

# --- Rate limiting ---
# Enable/disable and shape rate limiting.
# API_RATE_LIMIT_ENABLED=yes
# API_RATE_LIMIT_HEADERS_ENABLED=yes
# Global default limit (times per seconds).
# API_RATE_LIMIT_TIMES=100
# API_RATE_LIMIT_SECONDS=60
# Authentication endpoint limit.
# API_RATE_LIMIT_AUTH_TIMES=10
# API_RATE_LIMIT_AUTH_SECONDS=60
# Advanced limits and rules (CSV/JSON/YAML).
# API_RATE_LIMIT_DEFAULTS="200/minute"
# API_RATE_LIMIT_APPLICATION_LIMITS=
# API_RATE_LIMIT_RULES=
# Strategy: fixed-window | moving-window | sliding-window-counter
# API_RATE_LIMIT_STRATEGY=fixed-window
# Key selector: ip | user | path | method | header:<Name>
# API_RATE_LIMIT_KEY=ip
# Exempt IPs (space or comma-separated CIDRs).
# API_RATE_LIMIT_EXEMPT_IPS=
# Storage options in JSON (merged with Redis settings if USE_REDIS=yes).
# API_RATE_LIMIT_STORAGE_OPTIONS=

# --- Shared settings (defined in /etc/bunkerweb/variables.env) ---
# The following are read from variables.env and apply to every BunkerWeb
# service (scheduler, UI, API). Set them there rather than duplicating here:
#   DATABASE_URI, USE_REDIS, REDIS_HOST, REDIS_PORT, REDIS_DATABASE,
#   REDIS_USERNAME, REDIS_PASSWORD, REDIS_SSL, REDIS_SSL_VERIFY,
#   REDIS_TIMEOUT, REDIS_KEEPALIVE_POOL, REDIS_SENTINEL_HOSTS,
#   REDIS_SENTINEL_MASTER, REDIS_SENTINEL_USERNAME, REDIS_SENTINEL_PASSWORD
EOF
}

# Function to check if running as root
check_root() {
    if [ "$(id -u)" -ne 0 ]; then
        print_error "This script must be run as root. Please use sudo or run as root."
        exit 1
    fi
}

# Function to detect operating system
# Map a lowercase distro ID to its canonical display name. Used only by
# detect_os() so the "Detected OS:" line is consistent across distros
# (otherwise /etc/os-release gives lowercase IDs like "debian" / "ubuntu").
distro_display_name() {
    case "$1" in
        debian)      echo "Debian" ;;
        ubuntu)      echo "Ubuntu" ;;
        fedora)      echo "Fedora" ;;
        rhel|redhat) echo "RHEL" ;;
        rocky)       echo "Rocky Linux" ;;
        almalinux)   echo "AlmaLinux" ;;
        centos)      echo "CentOS" ;;
        opensuse|opensuse-leap|opensuse-tumbleweed) echo "openSUSE" ;;
        "")          echo "unknown" ;;
        *)
            # Fallback: capitalize first letter only.
            printf '%s%s\n' "$(printf '%s' "$1" | cut -c1 | tr '[:lower:]' '[:upper:]')" "$(printf '%s' "$1" | cut -c2-)"
            ;;
    esac
}

detect_os() {
    DISTRO_ID=""
    DISTRO_VERSION=""
    DISTRO_CODENAME=""

    if [ -f /etc/os-release ]; then
        # shellcheck disable=SC1091
        . /etc/os-release
        DISTRO_ID=$(echo "$ID" | tr '[:upper:]' '[:lower:]')
        DISTRO_VERSION="$VERSION_ID"
        DISTRO_CODENAME="$VERSION_CODENAME"
    elif [ -f /etc/redhat-release ]; then
        DISTRO_ID="redhat"
        DISTRO_VERSION=$(grep -oE '[0-9]+\.[0-9]+' /etc/redhat-release | head -1)
    elif command -v lsb_release >/dev/null 2>&1; then
        DISTRO_ID=$(lsb_release -is 2>/dev/null | tr '[:upper:]' '[:lower:]')
        DISTRO_VERSION=$(lsb_release -rs 2>/dev/null)
        DISTRO_CODENAME=$(lsb_release -cs 2>/dev/null)
    else
        print_error "Unable to detect operating system."
        print_error "Checked: /etc/os-release, /etc/redhat-release, lsb_release."
        print_error "On minimal images set ID and VERSION_ID in /etc/os-release and re-run."
        exit 1
    fi

    # Normalize legacy distro ID aliases: some AlmaLinux derivatives report "alma",
    # and the /etc/redhat-release fallback above sets "redhat" on os-release-less boxes.
    case "$DISTRO_ID" in
        alma) DISTRO_ID="almalinux" ;;
        redhat) DISTRO_ID="rhel" ;;
    esac

    # Package-manager family (single source for apt-vs-dnf decisions). Set once
    # here so the rest of the script never re-derives it from DISTRO_ID.
    case "$DISTRO_ID" in
        debian|ubuntu)                      DISTRO_FAMILY="debian" ;;
        fedora|rhel|rocky|almalinux|centos) DISTRO_FAMILY="rhel" ;;
        *)                                  DISTRO_FAMILY="" ;;
    esac

    print_status "Detected OS: $(distro_display_name "$DISTRO_ID") $DISTRO_VERSION"
}

# RHEL-family clone (excludes Fedora) — EPEL / RHEL-specific repo decisions.
is_rhel_family() {
    case "$DISTRO_ID" in
        rhel|rocky|almalinux|centos) return 0 ;;
        *) return 1 ;;
    esac
}

# Function to detect system architecture and warn for unsupported combinations
detect_architecture() {
    SYSTEM_ARCH=$(uname -m 2>/dev/null || echo "unknown")
    NORMALIZED_ARCH="$SYSTEM_ARCH"
    case "$SYSTEM_ARCH" in
        x86_64|amd64)
            NORMALIZED_ARCH="amd64"
            ;;
        aarch64|arm64)
            NORMALIZED_ARCH="arm64"
            ;;
        armv7l|armhf)
            NORMALIZED_ARCH="armhf"
            ;;
        unknown)
            print_warning "Unable to detect system architecture."
            ;;
        *)
            print_warning "Architecture $SYSTEM_ARCH is not officially tested. Supported: x86_64 (amd64), aarch64 (arm64), armv7l (armhf)."
            if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                if ! tui_yesno "Unsupported Architecture" \
                    "Architecture '$SYSTEM_ARCH' has not been validated. Continue anyway?" "no"; then
                    exit 1
                fi
            fi
            ;;
    esac
    # Exported for downstream consumers (e.g. arch-specific package/tag selection).
    # Intentionally kept even though nothing reads it yet — do not remove blindly.
    export NORMALIZED_ARCH
}

# --- ask_docker_preferences helpers --------------------------------------
# Each helper is a no-op when its target value is already set (by a CLI flag);
# under --yes it fills a safe default or aborts when a value cannot be defaulted.

# Image tag — all types. derive_docker_image_tag always maps '~' → '-' so a
# Debian-style version (1.6.10~rc7) becomes a valid Docker Hub tag (1.6.10-rc7),
# whether it came from --image-tag, the interactive prompt, or BUNKERWEB_VERSION.
_docker_ask_image_tag() {
    local _default_tag
    _default_tag=$(derive_docker_image_tag "$BUNKERWEB_VERSION")
    if [ -n "$DOCKER_IMAGE_TAG" ]; then
        # Flag-provided — still normalize '~' → '-'.
        DOCKER_IMAGE_TAG=$(derive_docker_image_tag "$DOCKER_IMAGE_TAG")
    elif [ "$INTERACTIVE_MODE" != "yes" ]; then
        DOCKER_IMAGE_TAG="$_default_tag"
    else
        tui_section "🏷️  BunkerWeb Image Tag"
        while true; do
            DOCKER_IMAGE_TAG=$(tui_input "Image Tag" \
                "Docker Hub tag for the BunkerWeb images:" "$_default_tag") \
                || DOCKER_IMAGE_TAG="$_default_tag"
            [ -z "$DOCKER_IMAGE_TAG" ] && DOCKER_IMAGE_TAG="$_default_tag"
            # Normalize '~' → '-' before validating so a typed Debian-style version works.
            DOCKER_IMAGE_TAG=$(derive_docker_image_tag "$DOCKER_IMAGE_TAG")
            validate_docker_image_tag "$DOCKER_IMAGE_TAG" && break
            tui_msgbox "Invalid Tag" "Image tags allow letters, digits, '.', '_' and '-' only."
            DOCKER_IMAGE_TAG=""
        done
    fi
    # The 'dev' channel has no public Docker Hub image (dev CI builds are not pushed),
    # so a derived 'dev' tag yields a compose stack that fails to pull. Warn the user.
    if [ "$DOCKER_IMAGE_TAG" = "dev" ]; then
        print_warning "No public 'bunkerity/bunkerweb:dev' image is published; 'docker compose' will fail to pull it."
        print_warning "Pass --image-tag <published-tag> (e.g. latest, testing or a version), or build the dev image locally first."
    fi
}

# Web UI admin username + password — full/manager/ui.
_docker_ask_admin() {
    if [ -z "$UI_ADMIN_USERNAME_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_section "👤 Web UI Admin Account"
            while true; do
                UI_ADMIN_USERNAME_INPUT=$(tui_input "Admin Username" \
                    "Username for the first Web UI admin:" "admin") \
                    || UI_ADMIN_USERNAME_INPUT="admin"
                [ -z "$UI_ADMIN_USERNAME_INPUT" ] && UI_ADMIN_USERNAME_INPUT="admin"
                validate_ui_admin_username "$UI_ADMIN_USERNAME_INPUT" && break
                tui_msgbox "Invalid Username" "Use letters, digits, '.', '_' and '-' (1–64 chars)."
                UI_ADMIN_USERNAME_INPUT=""
            done
        else
            UI_ADMIN_USERNAME_INPUT="admin"
        fi
    fi
    if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            while true; do
                UI_ADMIN_PASSWORD_INPUT=$(tui_password "Admin Password" \
                    "Web UI admin password (leave empty to auto-generate):") \
                    || UI_ADMIN_PASSWORD_INPUT=""
                if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
                    UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
                    break
                fi
                if validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT" \
                    && validate_docker_env_value "$UI_ADMIN_PASSWORD_INPUT"; then
                    break
                fi
                tui_msgbox "Invalid Password" "Need 8+ chars with a lowercase, uppercase, digit and special character — and no '\$', quote, backslash, ' #' (a space then #) or leading/trailing space."
                UI_ADMIN_PASSWORD_INPUT=""
            done
        else
            UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        fi
    fi
}

# MariaDB 'bunkerweb' user password — full/manager (bundled bw-db).
_docker_ask_db_password() {
    [ -n "$DOCKER_DB_PASSWORD_GENERATED" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        DOCKER_DB_PASSWORD_GENERATED=$(generate_secret 32) || secret_generation_failed
        return 0
    fi
    while true; do
        DOCKER_DB_PASSWORD_GENERATED=$(tui_password "Database Password" \
            "MariaDB password for the 'bunkerweb' user (leave empty to auto-generate):") \
            || DOCKER_DB_PASSWORD_GENERATED=""
        if [ -z "$DOCKER_DB_PASSWORD_GENERATED" ]; then
            DOCKER_DB_PASSWORD_GENERATED=$(generate_secret 32) || secret_generation_failed
            break
        fi
        if validate_db_password "$DOCKER_DB_PASSWORD_GENERATED" \
            && validate_docker_env_value "$DOCKER_DB_PASSWORD_GENERATED"; then
            break
        fi
        tui_msgbox "Invalid Password" "Need 8+ chars and no quotes, backslash, backtick or '\$'."
        DOCKER_DB_PASSWORD_GENERATED=""
    done
}

# Shared API token — manager/worker/scheduler. MUST be identical on every host,
# so it is operator-provided (never auto-generated for these types).
_docker_ask_shared_token() {
    [ -n "$DOCKER_API_TOKEN_GENERATED" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_error "--api-token is required for a non-interactive --docker ${INSTALL_TYPE} install."
        print_error "The token must be IDENTICAL on the manager and every worker/scheduler host."
        exit 1
    fi
    tui_section "🔑 Shared API Token" \
        "Authenticates the manager↔worker API. Use the SAME value on every host of this cluster."
    while true; do
        DOCKER_API_TOKEN_GENERATED=$(tui_password "Shared API Token" \
            "API token shared across the manager and all workers:") \
            || DOCKER_API_TOKEN_GENERATED=""
        if [ -z "$DOCKER_API_TOKEN_GENERATED" ]; then
            tui_msgbox "Token Required" "A shared API token is mandatory for manager/worker/scheduler installs."
            continue
        fi
        validate_docker_env_value "$DOCKER_API_TOKEN_GENERATED" && break
        tui_msgbox "Invalid Token" "The token must not contain '\$', a single quote or a backslash."
        DOCKER_API_TOKEN_GENERATED=""
    done
}

# Remote worker IPs (BUNKERWEB_INSTANCES) — manager/scheduler. May be empty.
_docker_ask_instances() {
    [ -n "$BUNKERWEB_INSTANCES_INPUT" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_warning "No worker instances configured (--instances); add them later via the scheduler."
        return 0
    fi
    tui_section "🔗 Remote Worker Instances" \
        "Space-separated IPs/hostnames of the BunkerWeb worker hosts this ${INSTALL_TYPE} controls."
    BUNKERWEB_INSTANCES_INPUT=$(tui_input "Worker Instances" \
        "Worker IPs/hostnames (space-separated, leave empty to add later):" "") \
        || BUNKERWEB_INSTANCES_INPUT=""
}

# Manager IP(s) for a worker — required (the worker whitelists them).
_docker_ask_manager_ip() {
    [ -n "$MANAGER_IP_INPUT" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_error "--manager-ip is required for a non-interactive --docker worker install."
        exit 1
    fi
    tui_section "🛡️  Manager API Access" \
        "IP(s) of the manager/scheduler allowed to push configuration to this worker."
    while true; do
        MANAGER_IP_INPUT=$(tui_input "Manager IP" \
            "Manager IP address(es) (space-separated):" "") \
            || MANAGER_IP_INPUT=""
        [ -n "$MANAGER_IP_INPUT" ] && break
        tui_msgbox "Manager IP Required" "A worker must know the IP of its manager."
    done
}

# External DATABASE_URI — scheduler/ui/api (they share one database).
_docker_ask_database_uri() {
    [ -n "$DOCKER_DATABASE_URI" ] && return 0
    if [ "$INTERACTIVE_MODE" != "yes" ]; then
        print_error "--database-uri is required for a non-interactive --docker ${INSTALL_TYPE} install."
        exit 1
    fi
    tui_section "🗄️  Shared Database" \
        "This ${INSTALL_TYPE} container connects to the database shared by the rest of the deployment."
    while true; do
        DOCKER_DATABASE_URI=$(tui_input "Database URI" \
            "DATABASE_URI of the shared database (e.g. mariadb+pymysql://bunkerweb:pass@10.0.0.5:3306/db):" "") \
            || DOCKER_DATABASE_URI=""
        if [ -z "$DOCKER_DATABASE_URI" ]; then
            tui_msgbox "URI Required" "A DATABASE_URI is mandatory for this type."
            continue
        fi
        validate_docker_env_value "$DOCKER_DATABASE_URI" && break
        tui_msgbox "Invalid URI" "The URI must not contain '\$', a single quote or a backslash (avoid those in the DB password)."
        DOCKER_DATABASE_URI=""
    done
}

# FastAPI admin credentials — api type.
_docker_ask_api_creds() {
    if [ -z "$API_USERNAME_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_section "👤 FastAPI Admin Account"
            while true; do
                API_USERNAME_INPUT=$(tui_input "API Username" \
                    "Username for the FastAPI admin:" "admin") || API_USERNAME_INPUT="admin"
                [ -z "$API_USERNAME_INPUT" ] && API_USERNAME_INPUT="admin"
                validate_ui_admin_username "$API_USERNAME_INPUT" \
                    && validate_docker_env_value "$API_USERNAME_INPUT" && break
                tui_msgbox "Invalid Username" "Use letters, digits, '.', '_' and '-' (1–64 chars)."
                API_USERNAME_INPUT=""
            done
        else
            API_USERNAME_INPUT="admin"
        fi
    fi
    if [ -z "$API_PASSWORD_INPUT" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            while true; do
                API_PASSWORD_INPUT=$(tui_password "API Password" \
                    "FastAPI admin password (leave empty to auto-generate):") \
                    || API_PASSWORD_INPUT=""
                if [ -z "$API_PASSWORD_INPUT" ]; then
                    API_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
                    break
                fi
                if validate_ui_admin_password "$API_PASSWORD_INPUT" \
                    && validate_docker_env_value "$API_PASSWORD_INPUT"; then
                    break
                fi
                tui_msgbox "Invalid Password" "Need 8+ chars with a lowercase, uppercase, digit and special character — and no '\$', quote, backslash, ' #' (a space then #) or leading/trailing space."
                API_PASSWORD_INPUT=""
            done
        else
            API_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        fi
    fi
}

# Returns 1 only when the web UI certainly drops every key of $1 (src/ui/utils/gunicorn.conf.py, TOTP
# steps 2 and 3); in any doubt it returns 0 and the value is kept, because replacing a working key breaks
# existing two-factor enrolments. The UI strips the value, then parses it as JSON: a dict or list yields
# keys only from string values, anything else that parses (number, true, false, null, NaN, Infinity) yields
# none; a value that is not valid JSON is split with str.split() (Unicode whitespace). Keys of any other
# length than 43 are dropped. Decision, in order:
#   - exactly a JSON number                          -> certain reject (a 43-digit key is an int)
#   - a byte outside printable ASCII and whitespace  -> uncertain, keep (Python splits on U+00A0, U+0085,
#                                                       \x1c-\x1f ... and bash does not)
#   - starts with [ or { after trimming              -> uncertain, keep (JSON or not, we do not parse it)
#   - else split on ASCII whitespace: no token of exactly 43 characters -> certain reject, else keep
# _docker_env_last_assignments refuses a quote in a .env value, so a loaded value is never a JSON string.
# A value that parses as JSON and is not a number or a dict/list is shorter than 43 characters, so the
# length rule rejects it as the UI does. No python3 or jq: a shell test is enough.
_docker_totp_keys_usable() {
    local LC_ALL=C _v="$1" _k
    local -a _keys
    _v="${_v#"${_v%%[![:space:]]*}"}"
    _v="${_v%"${_v##*[![:space:]]}"}"
    [[ "$_v" =~ ^-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$ ]] && return 1
    [[ "$_v" =~ [^[:print:][:space:]] ]] && return 0
    case "$_v" in
        '['*|'{'*) return 0 ;;
    esac
    IFS=$' \t\n\v\f\r' read -r -d '' -a _keys <<< "$_v" || true
    for _k in "${_keys[@]}"; do
        [ "${#_k}" -eq 43 ] && return 0
    done
    return 1
}

# 0 when this install type writes TOTP_ENCRYPTION_KEYS and the value loaded from an existing .env is
# one the web UI would drop (an empty value is not repaired: the UI keeps its own keys then).
_docker_totp_key_needs_repair() {
    case "$INSTALL_TYPE" in full|manager|ui) ;; *) return 1 ;; esac
    [ -n "$DOCKER_TOTP_KEY_GENERATED" ] && ! _docker_totp_keys_usable "$DOCKER_TOTP_KEY_GENERATED"
}

# Fill DOCKER_TOTP_KEY_GENERATED (full/manager/ui) with a 43-character key. A value loaded from
# an existing .env that the web UI would drop is replaced: the UI would generate random keys
# at every start and two-factor would break whenever bw-ui is recreated. A drawn key must be 43
# characters of [A-Za-z0-9] and must not read as a JSON number (digits, or digits with an exponent):
# otherwise it is drawn again.
_docker_ensure_totp_key() {
    local _i
    if [ -n "$DOCKER_TOTP_KEY_GENERATED" ] && ! _docker_totp_keys_usable "$DOCKER_TOTP_KEY_GENERATED"; then
        print_warning "The TOTP_ENCRYPTION_KEYS of the existing .env was not usable by the web UI (it needs keys of exactly 43 characters), so a new one was written. Users with two-factor enabled log in once with a recovery code and enrol again."
        DOCKER_TOTP_KEY_GENERATED=""
    fi
    for _i in 1 2 3 4 5; do
        [ -z "$DOCKER_TOTP_KEY_GENERATED" ] || break
        DOCKER_TOTP_KEY_GENERATED=$(generate_secret 43) || secret_generation_failed
        [[ "$DOCKER_TOTP_KEY_GENERATED" =~ ^[A-Za-z0-9]{43}$ && ! "$DOCKER_TOTP_KEY_GENERATED" =~ ^[0-9]+([eE][0-9]+)?$ ]] || DOCKER_TOTP_KEY_GENERATED=""
    done
    [ -n "$DOCKER_TOTP_KEY_GENERATED" ] || secret_generation_failed
    return 0
}

# Pre-load secrets from an existing .env so a re-run keeps the values tied to
# persistent state (the MariaDB password baked into the bw-data volume, the
# TOTP key that decrypts stored 2FA secrets, the Flask session secret, ...)
# instead of rotating them. Only fills globals that are still empty — an
# explicit CLI flag always wins.
_DOCKER_ENV_LOADED="no"
_docker_load_existing_env() {
    [ -f "$DOCKER_ENV_FILE" ] || return 0
    # Idempotent: _docker_check_existing_stack calls this early (so the install
    # type is known before the menu) and ask_docker_preferences calls it again.
    [ "$_DOCKER_ENV_LOADED" = "yes" ] && return 0
    _DOCKER_ENV_LOADED="yes"
    local _loaded="no" _pair _k _v _assignments
    _assignments=$(_docker_env_last_assignments "$DOCKER_ENV_FILE") || exit 1
    while IFS= read -r _pair || [ -n "$_pair" ]; do
        case "$_pair" in ''|'#'*) continue ;; esac
        _k=${_pair%%=*}
        _v=${_pair#*=}
        case "$_k" in
            MARIADB_PASSWORD)     [ -z "$DOCKER_DB_PASSWORD_GENERATED" ]  && { DOCKER_DB_PASSWORD_GENERATED="$_v";  _loaded="yes"; } ;;
            TOTP_ENCRYPTION_KEYS) [ -z "$DOCKER_TOTP_KEY_GENERATED" ]     && { DOCKER_TOTP_KEY_GENERATED="$_v";     _loaded="yes"; } ;;
            FLASK_SECRET)         [ -z "$DOCKER_FLASK_SECRET_GENERATED" ] && { DOCKER_FLASK_SECRET_GENERATED="$_v"; _loaded="yes"; } ;;
            API_TOKEN)            [ -z "$DOCKER_API_TOKEN_GENERATED" ]    && { DOCKER_API_TOKEN_GENERATED="$_v";    _loaded="yes"; } ;;
            ADMIN_USERNAME)       [ -z "$UI_ADMIN_USERNAME_INPUT" ]       && { UI_ADMIN_USERNAME_INPUT="$_v";       _loaded="yes"; } ;;
            ADMIN_PASSWORD)       [ -z "$UI_ADMIN_PASSWORD_INPUT" ]       && { UI_ADMIN_PASSWORD_INPUT="$_v";       _loaded="yes"; } ;;
            API_USERNAME)         [ -z "$API_USERNAME_INPUT" ]           && { API_USERNAME_INPUT="$_v";            _loaded="yes"; } ;;
            API_PASSWORD)         [ -z "$API_PASSWORD_INPUT" ]           && { API_PASSWORD_INPUT="$_v";            _loaded="yes"; } ;;
            DATABASE_URI)         [ -z "$DOCKER_DATABASE_URI" ]          && { DOCKER_DATABASE_URI="$_v";           _loaded="yes"; } ;;
            API_URL)              [ -z "$DOCKER_API_URL" ]              && DOCKER_API_URL="$_v" ;;
            # Host ports — reused so an upgrade never silently moves a stack
            # back to the default ports. Only possible because these globals now
            # start empty; see the declaration block.
            HTTP_PORT)            [ -z "$DOCKER_HTTP_PORT" ]             && DOCKER_HTTP_PORT="$_v" ;;
            HTTPS_PORT)           [ -z "$DOCKER_HTTPS_PORT" ]            && DOCKER_HTTPS_PORT="$_v" ;;
            UI_PORT)              [ -z "$DOCKER_UI_PORT" ]               && DOCKER_UI_PORT="$_v" ;;
            API_PORT)             [ -z "$DOCKER_API_PORT" ]              && DOCKER_API_PORT="$_v" ;;
            FASTAPI_PORT)         [ -z "$DOCKER_FASTAPI_PORT" ]          && DOCKER_FASTAPI_PORT="$_v" ;;
            BUNKERWEB_INSTANCES)  [ -z "$BUNKERWEB_INSTANCES_INPUT" ]    && BUNKERWEB_INSTANCES_INPUT="$_v" ;;
            API_WHITELIST_IP)     DOCKER_LOADED_WHITELIST="$_v" ;;
            # The project name owns every volume and network of the stack. Pin
            # it verbatim; _docker_project_name must never recompute it.
            COMPOSE_PROJECT_NAME) [ -z "$DOCKER_PROJECT_NAME" ]          && DOCKER_PROJECT_NAME="$_v" ;;
            # Bookkeeping written by previous runs of this script.
            BW_TAG)               DOCKER_INSTALLED_TAG="$_v" ;;
            _BW_COMPOSE_SHA256)   _BW_RECORDED_COMPOSE_SHA256="$_v" ;;
        esac
    done <<< "$_assignments"

    # MANAGER_IP_INPUT is never stored verbatim — only the composed worker
    # whitelist is (render_docker_env writes "127.0.0.0/8 ${MANAGER_IP_INPUT}").
    # Recover it by stripping that known literal prefix, otherwise a
    # non-interactive worker re-run dies in _docker_ask_manager_ip on
    # "--manager-ip is required", which makes worker upgrades impossible.
    # A hand-edited whitelist simply leaves it empty, so the existing prompt or
    # hard error still fires — a loud failure, never silent corruption.
    if [ "$INSTALL_TYPE" = "worker" ] && [ -z "$MANAGER_IP_INPUT" ] && [ -n "$DOCKER_LOADED_WHITELIST" ]; then
        case "$DOCKER_LOADED_WHITELIST" in
            "127.0.0.0/8 "*) MANAGER_IP_INPUT="${DOCKER_LOADED_WHITELIST#127.0.0.0/8 }" ;;
        esac
    fi

    if [ "$_loaded" = "yes" ]; then
        print_warning "Reusing existing secrets from $DOCKER_ENV_FILE so a re-run keeps the DB/UI/2FA values that persisted data depends on."
        print_warning "Delete that file first if you intend to rotate them."
    fi
    return 0
}

# Fill the standalone-deploy port defaults for whatever _docker_load_existing_env
# did not reuse and no --*-port flag set. Must run after that reload.
_docker_default_ports() {
    [ -z "$DOCKER_HTTP_PORT" ]    && DOCKER_HTTP_PORT="80"
    [ -z "$DOCKER_HTTPS_PORT" ]   && DOCKER_HTTPS_PORT="443"
    [ -z "$DOCKER_API_PORT" ]     && DOCKER_API_PORT="5000"
    [ -z "$DOCKER_UI_PORT" ]      && DOCKER_UI_PORT="7000"
    [ -z "$DOCKER_FASTAPI_PORT" ] && DOCKER_FASTAPI_PORT="8888"
    # Same reuse-then-default rule for the split ui type's API base URL.
    [ -z "$DOCKER_API_URL" ]      && DOCKER_API_URL="http://127.0.0.1:8888"
    return 0
}

# Resolve DOCKER_PROJECT_DIR and the two file paths derived from it. Idempotent:
# main() calls it before the install-type menu so _docker_check_existing_stack
# can see an existing stack, and ask_docker_preferences calls it again.
_docker_resolve_project_dir() {
    [ -n "$DOCKER_COMPOSE_FILE" ] && return 0
    # Compose directory — current working directory unless --compose-dir set it.
    if [ -z "$DOCKER_PROJECT_DIR" ]; then
        DOCKER_PROJECT_DIR=$(pwd -P)
    else
        # --compose-dir: create if missing, then resolve to an absolute path.
        mkdir -p "$DOCKER_PROJECT_DIR" 2>/dev/null || {
            print_error "Cannot create compose directory: $DOCKER_PROJECT_DIR"
            exit 1
        }
        DOCKER_PROJECT_DIR=$(cd "$DOCKER_PROJECT_DIR" 2>/dev/null && pwd -P) || {
            print_error "Compose directory is not accessible: $DOCKER_PROJECT_DIR"
            exit 1
        }
    fi
    DOCKER_COMPOSE_FILE="$DOCKER_PROJECT_DIR/docker-compose.yml"
    DOCKER_ENV_FILE="$DOCKER_PROJECT_DIR/.env"
    if [ "$DOCKER_PROJECT_DIR" = "/root" ]; then
        print_warning "Compose files will be written to /root — consider re-running from a dedicated directory (e.g. --compose-dir /opt/bunkerweb-docker)."
    fi
    return 0
}

# Read the install type back out of the .env header that render_docker_env
# writes ("# BunkerWeb Docker stack (<type>) — generated by install-bunkerweb.sh").
# Echoes the type, or nothing when the marker is absent. That marker is the
# "this script generated this stack" gate: without it the directory belongs to
# somebody else and _docker_check_existing keeps its clobber protection.
_docker_marker_type() {
    [ -f "$DOCKER_ENV_FILE" ] || return 1
    head -n1 "$DOCKER_ENV_FILE" 2>/dev/null | sed -n \
        's/^# BunkerWeb Docker stack (\(full\|manager\|worker\|scheduler\|ui\|api\)).*generated by install-bunkerweb\.sh.*$/\1/p'
}

# Service that always exists for a given install type, used to read the version
# actually running rather than trusting the tag recorded in .env.
_docker_probe_service() {
    case "$INSTALL_TYPE" in
        full|manager|scheduler) printf 'bw-scheduler' ;;
        worker)                 printf 'bunkerweb' ;;
        ui)                     printf 'bw-ui' ;;
        api)                    printf 'bw-api' ;;
    esac
}

# Version reported by the running stack. BW_TAG cannot answer this: latest /
# testing / dev float, and an interrupted `up -d` leaves a new BW_TAG over a
# half-recreated stack. Falls back to the recorded tag when nothing is running.
_docker_installed_version() {
    local _svc _v
    _svc=$(_docker_probe_service)
    [ -n "$_svc" ] || return 1
    if _docker_compose ps --services --status running 2>/dev/null | grep -qx "$_svc"; then
        _v=$(_docker_compose exec -T "$_svc" cat /usr/share/bunkerweb/VERSION 2>/dev/null | tr -d '[:space:]')
        if [ -n "$_v" ]; then
            DOCKER_INSTALLED_VERSION="$_v"
            print_status "Detected running BunkerWeb version: ${_v} (read from the ${_svc} container)"
            return 0
        fi
    fi
    DOCKER_INSTALLED_VERSION="$DOCKER_INSTALLED_TAG"
    print_status "Stack is not running — using the image tag recorded in .env: ${DOCKER_INSTALLED_TAG:-unknown}"
    return 0
}

# Detect a stack this script generated in DOCKER_PROJECT_DIR and adopt its
# topology. Runs from main() BEFORE the interactive install-type menu, so the
# operator is never asked to re-state a topology we can read off disk.
# The version comparison happens later, in _docker_resolve_upgrade_scenario,
# once the target tag is known.
_docker_check_existing_stack() {
    _docker_resolve_project_dir
    [ -f "$DOCKER_COMPOSE_FILE" ] && [ -f "$DOCKER_ENV_FILE" ] || return 0

    _BW_RECORDED_TYPE=$(_docker_marker_type)
    if [ -z "$_BW_RECORDED_TYPE" ]; then
        # Compose files that are not ours — leave them to _docker_check_existing.
        return 0
    fi

    DOCKER_STACK_DETECTED="yes"
    print_status "Detected an existing BunkerWeb Docker stack in $DOCKER_PROJECT_DIR"
    print_status "Detected install type: $(_install_type_label "$_BW_RECORDED_TYPE")"

    # Reconcile the operator's --type flag against what is on disk, mirroring
    # the Linux guard in check_existing_installation.
    if [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "$_BW_RECORDED_TYPE" ]; then
        if [ "$FORCE_TYPE_CHANGE" != "yes" ]; then
            print_error "Install type mismatch: the stack in $DOCKER_PROJECT_DIR is $(_install_type_label "$_BW_RECORDED_TYPE"), but you passed --${INSTALL_TYPE}."
            print_error "Changing install type on upgrade is destructive. Pass --force-type-change to confirm, or drop the --${INSTALL_TYPE} flag to upgrade in place."
            exit 1
        fi
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            if ! tui_yesno "Install Type Change" \
"You passed --force-type-change.
Existing stack: $(_install_type_label "$_BW_RECORDED_TYPE")
Requested:      $(_install_type_label "$INSTALL_TYPE")

The running containers are replaced with a different topology. Named
volumes the new topology does not use are left behind, not migrated.

Proceed with topology change?" "no"; then
                print_status "Topology change cancelled."
                exit 0
            fi
        fi
        print_warning "Install type change on upgrade: $(_install_type_label "$_BW_RECORDED_TYPE") -> $(_install_type_label "$INSTALL_TYPE") (--force-type-change)."
    else
        INSTALL_TYPE="$_BW_RECORDED_TYPE"
    fi

    # Autoconf variant is not recorded in .env — read it off the compose file,
    # which is the thing that actually defines the stack.
    if [ -z "$DOCKER_AUTOCONF" ]; then
        if grep -q '^  bw-autoconf:' "$DOCKER_COMPOSE_FILE" 2>/dev/null; then
            DOCKER_AUTOCONF="yes"
        else
            DOCKER_AUTOCONF="no"
        fi
    fi

    _docker_load_existing_env
    _docker_default_ports
    return 0
}

# Decide whether this run is an upgrade, a no-op, or a refusal. Called once the
# target tag is resolved. Sets UPGRADE_SCENARIO=yes for the upgrade case.
_docker_resolve_upgrade_scenario() {
    [ "$DOCKER_STACK_DETECTED" = "yes" ] || return 0

    _docker_installed_version
    # Compare against the resolved TAG, not BUNKERWEB_VERSION: --image-tag can
    # be given on its own, in which case BUNKERWEB_VERSION still holds the
    # script's default and would name the wrong target. Both sides go through
    # derive_docker_image_tag so a Debian-style 1.6.15~rc1 and the Docker Hub
    # 1.6.15-rc1 compare equal.
    local _from="$DOCKER_INSTALLED_VERSION" _to="$DOCKER_IMAGE_TAG"
    local _from_tag
    _from_tag=$(derive_docker_image_tag "$_from")

    # A downgrade is terminal, not merely risky: the scheduler entrypoint looks
    # the Alembic revision up from the version stored in the DB and exits 1 when
    # no matching migration exists, which restart:unless-stopped turns into a
    # crash loop. There is no downgrade migration to undo it, so the script
    # refuses outright — rollback goes through the documented restore path.
    if _docker_is_downgrade "$_from" "$_to"; then
        print_error "Refusing to downgrade: the stack runs ${_from}, and ${_to} is older."
        print_error "BunkerWeb has no downgrade migration — the scheduler would fail to start and restart in a loop."
        print_error "To roll back, restore a backup FIRST and redeploy the older tag afterwards:"
        print_error "  https://docs.bunkerweb.io/latest/upgrading#rollback"
        exit 1
    fi

    # dev / testing store their version verbatim and skip Alembic entirely, so
    # leaving that channel does not migrate the schema. Say so plainly.
    case "$_from" in
        dev|testing)
            print_warning "The stack currently runs the '${_from}' channel, which does not run schema migrations."
            print_warning "Moving to ${_to} will NOT migrate the database schema; verify the result before relying on it."
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                tui_yesno "Pre-release Channel" \
                    "The running stack is on the '${_from}' channel.\n\nUpgrading from it does not run a schema migration.\n\nContinue anyway?" "no" \
                    || { print_status "Upgrade cancelled."; exit 0; }
            fi
            ;;
    esac

    if [ "$_from_tag" = "$_to" ] && ! _docker_tag_is_floating "$DOCKER_IMAGE_TAG"; then
        if _docker_totp_key_needs_repair; then
            # Same version, but the key of the .env is one the web UI drops. Write the new key and
            # recreate through the reconfiguration path: `up -d --pull never` recreates the
            # services whose environment changed (bw-ui) and no image is pulled.
            _docker_ensure_totp_key
            DOCKER_PULL="no"
            DOCKER_RECONFIGURATION="yes"
            print_status "BunkerWeb ${_from} is already running in $DOCKER_PROJECT_DIR; applying the new TOTP_ENCRYPTION_KEYS."
            return 0
        fi
        print_status "BunkerWeb ${_from} is already running in $DOCKER_PROJECT_DIR."
        _docker_compose ps
        exit 0
    fi

    if _docker_tag_is_floating "$DOCKER_IMAGE_TAG"; then
        # The tag string cannot tell us whether the published image moved, so
        # never claim "up to date" — offer to pull and let the digest decide.
        print_status "Image tag '${DOCKER_IMAGE_TAG}' is a floating alias; re-pulling to pick up any newer build."
    fi

    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        if ! tui_yesno "Upgrade BunkerWeb" \
            "Upgrade the stack in ${DOCKER_PROJECT_DIR}?\n\nFrom: ${_from}\nTo:   ${_to}\n\nProceed?" "yes"; then
            print_status "Upgrade cancelled."
            exit 0
        fi
    fi
    UPGRADE_SCENARIO="yes"
    print_status "Upgrade mode: ${_from} -> ${_to}"
    return 0
}

# Collect every Docker-mode setting: install type, image tag, autoconf variant,
# per-type credentials / remote IPs / shared secrets. Called by
# docker_install_flow() for both interactive and non-interactive (--yes) runs.
ask_docker_preferences() {
    # Idempotent — main() already ran this so the upgrade check could see the
    # stack before the interactive install-type menu.
    _docker_resolve_project_dir

    # Re-run idempotency — adopt secrets, ports and the project name from an
    # existing .env before prompting.
    _docker_load_existing_env
    _docker_default_ports

    # Install type — picked by the shared install-type menu in
    # ask_user_preferences (interactive) or a --full/--manager/... flag;
    # defaults to full for a non-interactive run with no type flag.
    [ -z "$INSTALL_TYPE" ] && INSTALL_TYPE="full"
    case "$INSTALL_TYPE" in
        full|manager|worker|scheduler|ui|api) : ;;
        *) print_error "Unsupported install type for Docker mode: '$INSTALL_TYPE'."; exit 1 ;;
    esac

    _docker_ask_image_tag

    # Now the target tag is known, decide upgrade vs no-op vs refusal. Exits on
    # a same-version run, a downgrade, or a declined confirmation.
    _docker_resolve_upgrade_scenario

    # Autoconf integration — only meaningful for the full stack.
    if [ "$INSTALL_TYPE" = "full" ]; then
        if [ -z "$DOCKER_AUTOCONF" ]; then
            if [ "$INTERACTIVE_MODE" = "yes" ]; then
                tui_section "🐳 Docker Autoconf Integration" \
                    "Autoconf configures BunkerWeb automatically from labels on your other containers."
                if tui_yesno "Autoconf Integration" \
                    "Enable the autoconf integration? (adds bw-autoconf + a Docker socket proxy)" "no"; then
                    DOCKER_AUTOCONF="yes"
                else
                    DOCKER_AUTOCONF="no"
                fi
            else
                DOCKER_AUTOCONF="no"
            fi
        fi
    else
        if [ "$DOCKER_AUTOCONF" = "yes" ]; then
            print_warning "--autoconf only applies to the full stack; ignoring it for the '$INSTALL_TYPE' type."
        fi
        DOCKER_AUTOCONF="no"
    fi

    # Per-type input collection.
    case "$INSTALL_TYPE" in
        full)
            _docker_ask_admin
            _docker_ask_db_password
            ;;
        manager)
            _docker_ask_instances
            _docker_ask_admin
            _docker_ask_db_password
            _docker_ask_shared_token
            ;;
        worker)
            _docker_ask_manager_ip
            _docker_ask_shared_token
            ;;
        scheduler)
            _docker_ask_instances
            _docker_ask_database_uri
            _docker_ask_shared_token
            ;;
        ui)
            _docker_ask_admin
            _docker_ask_database_uri
            ;;
        api)
            _docker_ask_api_creds
            _docker_ask_database_uri
            ;;
    esac

    # Validate flag-provided values that may have skipped the interactive guards.
    if ! validate_docker_image_tag "$DOCKER_IMAGE_TAG"; then
        print_error "Invalid image tag '$DOCKER_IMAGE_TAG' (letters/digits/'.'/'_'/'-', first char alphanumeric or '_')."
        exit 1
    fi
    if [ -n "$UI_ADMIN_USERNAME_INPUT" ] && ! validate_ui_admin_username "$UI_ADMIN_USERNAME_INPUT"; then
        print_error "Invalid admin username '$UI_ADMIN_USERNAME_INPUT'."
        exit 1
    fi
    # Compose trims an unquoted value anyway: do it here for the two host lists, where edge blanks are harmless,
    # so that only the secrets and URIs are refused for them.
    BUNKERWEB_INSTANCES_INPUT=$(printf '%s' "$BUNKERWEB_INSTANCES_INPUT" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')
    MANAGER_IP_INPUT=$(printf '%s' "$MANAGER_IP_INPUT" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')
    # Every operator-supplied string that lands in the .env file must be safe.
    local _v
    for _v in "$UI_ADMIN_PASSWORD_INPUT" "$DOCKER_DB_PASSWORD_GENERATED" \
              "$DOCKER_API_TOKEN_GENERATED" "$DOCKER_DATABASE_URI" \
              "$API_USERNAME_INPUT" "$API_PASSWORD_INPUT" \
              "$BUNKERWEB_INSTANCES_INPUT" "$MANAGER_IP_INPUT" \
              "$DOCKER_API_URL"; do
        if [ -n "$_v" ] && ! validate_docker_env_value "$_v"; then
            print_error "A supplied value contains a '\$', a quote, a backslash, a carriage return or ' #' (a space then #), or starts or ends with a space, which the Docker .env file cannot carry safely."
            exit 1
        fi
    done

    # Infrastructure secrets — generated only for the types that need them, and
    # only when still empty (a value reused from an existing .env via
    # _docker_load_existing_env is kept, so a re-run does not rotate it).
    case "$INSTALL_TYPE" in
        full|manager|ui)
            _docker_ensure_totp_key
            [ -z "$DOCKER_FLASK_SECRET_GENERATED" ] && { DOCKER_FLASK_SECRET_GENERATED=$(generate_secret 48) || secret_generation_failed; }
            ;;
    esac
    # API_TOKEN: full generates its own (single host); manager/worker/scheduler
    # already have the operator-provided shared token; ui/api do not use one.
    if [ "$INSTALL_TYPE" = "full" ] && [ -z "$DOCKER_API_TOKEN_GENERATED" ]; then
        DOCKER_API_TOKEN_GENERATED=$(generate_secret 48) || secret_generation_failed
    fi
}

# Step 0 of the install — choose the deployment platform (Linux host packages
# vs Docker compose stack) BEFORE any host-capability gate, so a distro that is
# unsupported for host packages can still be used for a Docker deployment.
ask_deployment_platform() {
    [ "$DOCKER_MODE" = "yes" ] && return 0          # --docker already chose it
    # A host-package install is unambiguously Linux (Docker mode never writes host
    # packages). On a reinstall/upgrade, don't re-ask Linux-vs-Docker — keep the
    # Linux deployment already present; check_existing_installation() then drives
    # the upgrade / already-installed path.
    if [ -f "$_BW_VERSION_FILE" ]; then
        [ "$INTERACTIVE_MODE" = "yes" ] && \
            print_status "Existing Linux installation detected — keeping the Linux deployment."
        return 0
    fi
    [ "$INTERACTIVE_MODE" != "yes" ] && return 0    # non-interactive: --docker, else Linux
    local _platform=""
    echo
    print_step "Deployment Platform"
    echo
    tui_section "🚀 Deployment Platform" "Choose how BunkerWeb will run on this host."
    _platform=$(tui_menu "Deployment Platform" \
        "How do you want to deploy BunkerWeb?" \
        "linux" \
        "linux"  "Linux — install BunkerWeb as host packages (systemd services)" \
        "docker" "Docker — generate a docker-compose stack and run containers") \
        || { print_error "Installation cancelled."; exit 1; }
    if [ "$_platform" = "docker" ]; then DOCKER_MODE="yes"; fi
}

# Prompt for the install type unless already set via a CLI flag. Shared by the
# Docker and Linux questionnaire paths (kept identical — a drift here would offer
# different topologies per platform).
_ask_install_type() {
    [ -n "$INSTALL_TYPE" ] && return 0
    tui_section "📦 Installation Type" "Choose the type of installation based on your needs."
    INSTALL_TYPE=$(tui_menu "Installation Type" \
        "Choose the type of installation based on your needs:" \
        "full" \
        "full"      "Full Stack (default) — BunkerWeb + Scheduler + UI" \
        "manager"   "Manager — Scheduler and UI to manage remote workers" \
        "worker"    "Worker — only the BunkerWeb instance, managed remotely" \
        "scheduler" "Scheduler only" \
        "ui"        "Web UI only" \
        "api"       "API service only") || { print_error "Installation cancelled."; exit 1; }
}

# Ask which DNS providers to use (several allowed, plus a custom list) and set DNS_RESOLVERS_INPUT to their IPs
# in list order, then the custom IPs, without duplicates. Nothing ticked re-asks; cancel keeps the default selection;
# cancelling the custom input drops Custom.
_ask_dns_resolvers() {
    local _sel _tag _custom _ips _words
    while true; do
        if ! _sel=$(tui_checklist "DNS Resolvers" \
            "Select the DNS providers BunkerWeb resolves names with:" \
            "dns4eu cloudflare" \
            dns4eu "DNS4EU (European public resolver)" \
            quad9 "Quad9 (does not serve users in France)" \
            cloudflare "Cloudflare" \
            google "Google" \
            custom "Custom (enter your own resolver IPs)"); then
            DNS_RESOLVERS_INPUT="$DNS_DEFAULT_RESOLVERS"
            return 0
        fi
        if [ -z "$_sel" ]; then
            tui_msgbox "DNS Resolvers" "Select at least one DNS provider."
            continue
        fi
        _ips=""
        # No `read` loop here: the plain-read tui_input below must keep the real stdin.
        for _tag in $_sel; do
            case "$_tag" in
                dns4eu)     _ips="${_ips:+$_ips }$DNS_DNS4EU_IPS" ;;
                quad9)      _ips="${_ips:+$_ips }$DNS_QUAD9_IPS" ;;
                cloudflare) _ips="${_ips:+$_ips }$DNS_CLOUDFLARE_IPS" ;;
                google)     _ips="${_ips:+$_ips }$DNS_GOOGLE_IPS" ;;
                custom)
                    while true; do
                        # Cancel drops Custom; an empty or blank answer asks again.
                        _custom=$(tui_input "DNS Resolvers" \
                            "Space-separated DNS resolver IPs:" "") || { _custom=""; break; }
                        [ -n "${_custom//[[:space:]]/}" ] && break
                        tui_msgbox "DNS Resolvers" \
                            "DNS resolvers cannot be empty. Please enter at least one resolver."
                    done
                    _ips="${_ips:+$_ips }$_custom"
                    ;;
            esac
        done
        # Custom cancelled and nothing else ticked: ask again.
        [ -n "${_ips//[[:space:]]/}" ] || continue
        # settings.json rejects a leading space and repeated entries: split on blanks, keep the first occurrence.
        read -ra _words <<< "$_ips"
        _ips=""
        for _tag in "${_words[@]}"; do
            case " $_ips " in *" $_tag "*) ;; *) _ips="${_ips:+$_ips }$_tag" ;; esac
        done
        DNS_RESOLVERS_INPUT="$_ips"
        return 0
    done
}

ask_user_preferences() {
    # Docker mode — same step sequence as the Linux path: installation type,
    # per-type configuration, then the shared configuration recap. The stack is
    # generated/started later by docker_install_flow(), after the confirm
    # screen, mirroring how the Linux phases run after the same confirm.
    if [ "$DOCKER_MODE" = "yes" ]; then
        # An existing stack already told us its topology (_docker_check_existing_stack,
        # run from main before this point) — never make the operator restate it.
        if [ "$INTERACTIVE_MODE" = "yes" ] && [ "$DOCKER_STACK_DETECTED" != "yes" ]; then
            echo
            print_step "Configuration Options"
            echo
            _ask_install_type
        fi
        ask_docker_preferences
        [ "$INTERACTIVE_MODE" = "yes" ] && present_configuration_summary
        return 0
    fi

    if [ "$INTERACTIVE_MODE" = "yes" ]; then
        echo
        print_step "Configuration Options"
        echo

        # Ask about installation type (Linux platform).
        _ask_install_type

        if [[ "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "scheduler" ]]; then
            if [ -z "$BUNKERWEB_INSTANCES_INPUT" ]; then
                tui_section "🔗 BunkerWeb Instances Configuration"
                BUNKERWEB_INSTANCES_INPUT=$(tui_input "BunkerWeb Instances" \
                    "Space-separated list of BunkerWeb workers (IPs or hostnames).\nExample: 192.168.1.10 192.168.1.11\nLeave empty to add workers later." \
                    "") || BUNKERWEB_INSTANCES_INPUT=""
                if [ -z "$BUNKERWEB_INSTANCES_INPUT" ]; then
                    print_warning "No instances configured. You can add workers later."
                    print_status "See: https://docs.bunkerweb.io/latest/advanced/#3-manage-workers"
                fi
            fi
        fi

        if [ "$INSTALL_TYPE" = "manager" ] && [ -z "$MANAGER_IP_INPUT" ]; then
            local detected_ip=""
            tui_section "🌐 Manager API Binding" \
                "The manager listens on 0.0.0.0 but only whitelists explicit local IPs."
            detected_ip=$(get_primary_ipv4)
            if [ -n "$detected_ip" ]; then
                if tui_yesno "Manager API Binding" \
                    "Whitelist detected IP $detected_ip for API access?" "yes"; then
                    MANAGER_IP_INPUT="$detected_ip"
                else
                    tui_section "✍️  Manual Manager IP Entry"
                    prompt_for_local_ipv4 MANAGER_IP_INPUT || {
                        print_error "Manager IP is required."; exit 1; }
                fi
            else
                print_warning "Unable to detect a local IPv4 automatically."
                tui_section "✍️  Manual Manager IP Entry"
                prompt_for_local_ipv4 MANAGER_IP_INPUT || {
                    print_error "Manager IP is required."; exit 1; }
            fi
        fi

        if [ "$INSTALL_TYPE" = "worker" ] && [ -z "$MANAGER_IP_INPUT" ]; then
            tui_section "🛡️  Manager API Access" \
                "Provide the IP(s) of the manager/scheduler that controls this worker."
            while true; do
                MANAGER_IP_INPUT=$(tui_input "Manager API Access" \
                    "Enter manager IP address(es) (space-separated):" "") || {
                    print_error "Manager IP is required for worker installs."; exit 1; }
                if [ -n "$MANAGER_IP_INPUT" ]; then
                    break
                fi
                tui_msgbox "Manager API Access" \
                    "This field cannot be empty for Worker installations."
            done
        fi

        # Ask about custom DNS resolvers for full, manager, or worker installations
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "worker" ]] && [ -z "$DNS_RESOLVERS_INPUT" ]; then
            tui_section "🔍 DNS Resolvers Configuration" \
                "Default: $DNS_DEFAULT_RESOLVERS (DNS4EU and Cloudflare)"
            _ask_dns_resolvers
        fi

        # Ask about internal API HTTPS communication for full, manager, or worker installations
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "worker" ]] && [ -z "$API_LISTEN_HTTPS_INPUT" ]; then
            tui_section "🔒 Internal API HTTPS Communication" \
                "Scheduler/manager can talk to workers over HTTPS instead of HTTP. Default: HTTP."
            if tui_yesno "Internal API HTTPS" \
                "Enable HTTPS for internal API communication?" "no"; then
                API_LISTEN_HTTPS_INPUT="yes"
            else
                API_LISTEN_HTTPS_INPUT="no"
            fi
        fi

        # Full-mode UI exposure: behind BunkerWeb (default) or direct. Asked BEFORE the wizard
        # prompt — the wizard configures the UI as a USE_UI reverse-proxy behind BunkerWeb and
        # needs UI_HOST, so direct mode is incompatible with it and forces it off below.
        if [ "$INSTALL_TYPE" = "full" ] && [ "${SERVICE_UI:-yes}" != "no" ] && [ -z "$UI_REVERSE_PROXY_INPUT" ]; then
            tui_section "🌐 Web UI Exposure"
            _tui_explain "Behind BunkerWeb (recommended): the UI is reverse-proxied through the
WAF on ports 80/443, inherits its protections + TLS, and the setup wizard
runs at https://<your-domain>/setup.
Direct: the UI listens on its own port 7000, bypassing BunkerWeb — the
wizard is disabled, an admin user is created now, and you reach the UI on
its own IP:7000. Use only on a trusted/firewalled network, with HTTPS."
            if tui_yesno "Web UI Exposure" \
                "🌐 Place the Web UI behind BunkerWeb (reverse-proxied)?" "yes"; then
                UI_REVERSE_PROXY_INPUT="yes"
            else
                UI_REVERSE_PROXY_INPUT="no"
            fi
        fi

        # Direct UI is incompatible with the wizard (which puts the UI behind BunkerWeb): force off.
        if [ "$INSTALL_TYPE" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ]; then
            if [ "$ENABLE_WIZARD" = "yes" ]; then
                tui_msgbox "Setup Wizard Disabled" \
                    "Direct Web UI exposure is incompatible with the setup wizard (the wizard configures the UI behind BunkerWeb). The wizard will be disabled and an admin user created now."
            fi
            ENABLE_WIZARD="no"
        fi

        # Direct full-mode UI → choose the listen IP and self-signed HTTPS.
        if [ "$INSTALL_TYPE" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ] && [ "${SERVICE_UI:-yes}" != "no" ]; then
            if [ -z "$UI_LISTEN_ADDR_INPUT" ]; then
                local _ui_default_ip
                _ui_default_ip=$(get_primary_ipv4)
                if [ -z "$_ui_default_ip" ]; then _ui_default_ip="0.0.0.0"; fi
                tui_section "🌐 Web UI Listen Address"
                _tui_explain "IPv4 the Web UI binds to for direct access.
  • <primary IP>  — reachable on your main interface (recommended; firewall it)
  • 0.0.0.0       — every interface (only if firewalled)
  • 127.0.0.1     — local only (reach via SSH tunnel)"
                local _ui_ip_in
                while true; do
                    _ui_ip_in=$(tui_input "Web UI Listen Address" \
                        "IPv4 to bind the Web UI to:" "$_ui_default_ip") || _ui_ip_in="$_ui_default_ip"
                    _ui_ip_in=${_ui_ip_in:-$_ui_default_ip}
                    if validate_ipv4 "$_ui_ip_in"; then
                        UI_LISTEN_ADDR_INPUT="$_ui_ip_in"
                        break
                    fi
                    tui_msgbox "Web UI Listen Address" "Invalid IPv4 address. Try again."
                done
            fi
            if [ -z "$UI_LISTEN_PORT_INPUT" ]; then
                tui_section "🌐 Web UI Listen Port"
                local _ui_port_in
                while true; do
                    _ui_port_in=$(tui_input "Web UI Listen Port" \
                        "TCP port for the Web UI:" "7000") || _ui_port_in="7000"
                    _ui_port_in=${_ui_port_in:-7000}
                    if validate_port "$_ui_port_in"; then
                        UI_LISTEN_PORT_INPUT="$_ui_port_in"
                        break
                    fi
                    tui_msgbox "Web UI Listen Port" "Invalid port (1-65535). Try again."
                done
            fi
            if [ -z "$UI_SELFSIGNED_INPUT" ]; then
                tui_section "🔒 Web UI HTTPS (self-signed)"
                _tui_explain "The UI is exposed directly (not behind BunkerWeb), so protect it with
HTTPS on its own listener using a self-signed certificate (gunicorn-native TLS).

  Cert: /var/lib/bunkerweb/ui-tls/cert.pem
  Key:  /var/lib/bunkerweb/ui-tls/key.pem"
                if tui_yesno "Web UI Self-signed HTTPS" \
                    "🔒 Enable self-signed HTTPS on the Web UI listener?" "yes"; then
                    UI_SELFSIGNED_INPUT="yes"
                else
                    UI_SELFSIGNED_INPUT="no"
                fi
            fi
        fi

        # Ask about setup wizard
        if [ "$INSTALL_TYPE" = "manager" ]; then
            if [ "$ENABLE_WIZARD" = "yes" ]; then
                tui_msgbox "Setup Wizard Not Available" \
                    "Manager installations are not compatible with the setup wizard; it will be disabled. The UI can still be started normally."
            fi
            ENABLE_WIZARD="no"
        elif [ -z "$ENABLE_WIZARD" ]; then
            if [ "$INSTALL_TYPE" = "worker" ] || [ "$INSTALL_TYPE" = "scheduler" ] || [ "$INSTALL_TYPE" = "api" ]; then
                ENABLE_WIZARD="no"
            else
                tui_section "🧙 BunkerWeb Setup Wizard" \
                    "Web-based interface to complete initial configuration and access management."
                _tui_explain "The BunkerWeb setup wizard provides a web-based interface to:
  • Complete initial configuration easily
  • Set up your first protected service
  • Configure SSL/TLS certificates
  • Access the management interface"
                if tui_yesno "BunkerWeb Setup Wizard" \
                    "🧙 Enable the setup wizard?" "yes"; then
                    ENABLE_WIZARD="yes"
                else
                    ENABLE_WIZARD="no"
                fi
            fi
        fi

        if [ "$INSTALL_TYPE" = "manager" ] && [ -z "$SERVICE_UI" ]; then
            tui_section "🖥  Manager Web UI" \
                "Wizard is disabled in manager mode, but the Web UI service can still run."
            if tui_yesno "Manager Web UI" \
                "Start the Web UI service after installation?" "yes"; then
                export SERVICE_UI="yes"
            else
                export SERVICE_UI="no"
            fi
        fi

        # UI admin prompt: wizard ON → default No (wizard collects); wizard OFF → default Yes (otherwise no login).
        # Manager forces wizard OFF earlier → defaults Yes.
        local _ui_admin_eligible="no"
        if [ "$INSTALL_TYPE" = "manager" ] && [ "${SERVICE_UI:-yes}" != "no" ]; then
            _ui_admin_eligible="yes"
        elif [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "ui" || -z "$INSTALL_TYPE" ]]; then
            _ui_admin_eligible="yes"
        fi

        if [ "$_ui_admin_eligible" = "yes" ] && [ -z "$UI_ADMIN_CREATE" ]; then
            tui_section "👤 Web UI Admin User"
            # Long explanation in its own box (gum confirm crops at one term width); keep tui_yesno short.
            local _admin_q _admin_default _admin_body
            if [ "$INSTALL_TYPE" = "manager" ]; then
                _admin_body="The setup wizard is disabled in manager mode.
The installer can create the first admin user now and write
the credentials into /etc/bunkerweb/ui.env.

Note: the Web UI listens on 127.0.0.1:7000 by default —
keep it behind a reverse proxy or SSH tunnel for remote access."
                _admin_q="👤 Create the Web UI admin user now?"
                _admin_default="yes"
            elif [ "$ENABLE_WIZARD" = "yes" ]; then
                _admin_body="The setup wizard is enabled and will collect an admin user
on first boot of the Web UI.

You can also pre-create the admin user here — doing so
SKIPS the wizard's admin step and lands the credentials
directly in /etc/bunkerweb/ui.env."
                _admin_q="👤 Pre-create the Web UI admin user now (skip the wizard's admin step)?"
                _admin_default="no"
            else
                _admin_body="You disabled the setup wizard.
The installer can create the first admin user now and
write the credentials into /etc/bunkerweb/ui.env so the
UI is usable on first boot."
                _admin_q="👤 Create the Web UI admin user now?"
                _admin_default="yes"
            fi
            _tui_explain "$_admin_body"
            if tui_yesno "Web UI Admin User" "$_admin_q" "$_admin_default"; then
                UI_ADMIN_CREATE="yes"
            else
                UI_ADMIN_CREATE="no"
            fi

            if [ "$UI_ADMIN_CREATE" = "yes" ]; then
                if [ -z "$UI_ADMIN_USERNAME_INPUT" ]; then
                    local _admin_user_in
                    while true; do
                        _admin_user_in=$(tui_input "Web UI Admin User" \
                            "Username (letters, digits, '.', '_', '-'; max 64 chars):" "admin") \
                            || _admin_user_in="admin"
                        _admin_user_in=${_admin_user_in:-admin}
                        if validate_ui_admin_username "$_admin_user_in"; then
                            UI_ADMIN_USERNAME_INPUT="$_admin_user_in"
                            break
                        fi
                        tui_msgbox "Web UI Admin User" \
                            "Invalid username. Allowed: letters, digits, '.', '_', '-' (1..64 chars)."
                    done
                fi

                if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
                    local _pw_rc _pw_confirm
                    _tui_explain "Password rules:
  • 8+ characters
  • at least one lowercase, one uppercase, one digit, one special
Leave empty to auto-generate a strong random password."
                    while true; do
                        UI_ADMIN_PASSWORD_INPUT=$(tui_password "Web UI Admin Password" \
                            "🔑 Enter password (or leave empty to auto-generate):")
                        _pw_rc=$?
                        if [ "$_pw_rc" -ne 0 ]; then
                            # ESC/Cancel: don't silently coerce to auto-generate; ask explicitly.
                            UI_ADMIN_PASSWORD_INPUT=""
                            if tui_yesno "Web UI Admin Password" \
                                "Cancel password entry and auto-generate a random one instead?" "yes"; then
                                break
                            fi
                            continue
                        fi
                        if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
                            # Empty → auto-generate.
                            break
                        fi
                        if ! validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT"; then
                            tui_msgbox "Web UI Admin Password" \
                                "Password does not meet the rules. Try again, or leave empty to auto-generate."
                            UI_ADMIN_PASSWORD_INPUT=""
                            continue
                        fi
                        _pw_confirm=$(tui_password "Web UI Admin Password (confirm)" \
                            "Re-type the password:") || _pw_confirm=""
                        if [ "$UI_ADMIN_PASSWORD_INPUT" != "$_pw_confirm" ]; then
                            tui_msgbox "Web UI Admin Password" \
                                "Passwords don't match. Try again."
                            UI_ADMIN_PASSWORD_INPUT=""
                            continue
                        fi
                        break
                    done
                fi
            fi
        fi

        # Manager-mode UI hardening: opt-in self-signed HTTPS.
        if [ "$INSTALL_TYPE" = "manager" ] && [ "${SERVICE_UI:-yes}" != "no" ] && [ -z "$UI_SELFSIGNED_INPUT" ]; then
            tui_section "🔒 Manager Web UI HTTPS (self-signed)"
            _tui_explain "Enable HTTPS on the local Web UI listener with a self-signed certificate.
This is gunicorn-native TLS — no BunkerWeb in front needed.

  Cert: /var/lib/bunkerweb/ui-tls/cert.pem
  Key:  /var/lib/bunkerweb/ui-tls/key.pem
  CN:   \$(hostname -f)
  Validity: 365 days   RSA 2048"
            if tui_yesno "Web UI Self-signed HTTPS" \
                "🔒 Enable self-signed HTTPS on the Web UI listener?" "yes"; then
                UI_SELFSIGNED_INPUT="yes"
            else
                UI_SELFSIGNED_INPUT="no"
            fi
        fi

        # Ask about CrowdSec installation
        if [[ "$INSTALL_TYPE" != "worker" && "$INSTALL_TYPE" != "scheduler" && "$INSTALL_TYPE" != "ui" && "$INSTALL_TYPE" != "manager" && "$INSTALL_TYPE" != "api" ]]; then
            if [ -z "$CROWDSEC_INSTALL" ] || [ "$CROWDSEC_INSTALL" = "no" ]; then
                tui_section "🦙 CrowdSec Intrusion Prevention"
                _tui_explain "CrowdSec is a community-powered, open-source intrusion prevention
engine that analyses logs in real time to detect, block, and share
intelligence on malicious IPs. It integrates with BunkerWeb for
automated threat remediation."
                if tui_yesno "CrowdSec" \
                    "🦙 Install and configure CrowdSec?" "yes"; then
                    CROWDSEC_INSTALL="yes"
                else
                    CROWDSEC_INSTALL="no"
                fi
            fi
        else
            # N/A for manager/worker/scheduler/ui-only/api-only.
            CROWDSEC_INSTALL="no"
        fi

        # No API question: a host that runs the scheduler cannot work without one (see main).
        if [[ "$INSTALL_TYPE" = "worker" || "$INSTALL_TYPE" = "ui" || "$INSTALL_TYPE" = "api" ]]; then
            SERVICE_API=no
        fi

        # API listen address/port — on a full install that passed --api, or on --api-only,
        # let the operator bind it. Defaults 127.0.0.1:8888 (local; behind BunkerWeb / SSH tunnel).
        if { [ "$INSTALL_TYPE" = "full" ] && [ "${SERVICE_API:-no}" = "yes" ]; } || [ "$INSTALL_TYPE" = "api" ]; then
            if [ -z "$API_LISTEN_ADDR_INPUT" ]; then
                tui_section "🔌 API Listen Address"
                _tui_explain "IPv4 the bunkerweb-api (FastAPI) service binds to.
  • 127.0.0.1            — local only (default; reach via SSH tunnel or a BunkerWeb reverse_proxy)
  • <primary IP> / 0.0.0.0 — expose directly (firewall the port if you do)"
                local _api_ip_in
                while true; do
                    _api_ip_in=$(tui_input "API Listen Address" \
                        "IPv4 to bind the API to:" "127.0.0.1") || _api_ip_in="127.0.0.1"
                    _api_ip_in=${_api_ip_in:-127.0.0.1}
                    if validate_ipv4 "$_api_ip_in"; then
                        API_LISTEN_ADDR_INPUT="$_api_ip_in"
                        break
                    fi
                    tui_msgbox "API Listen Address" "Invalid IPv4 address. Try again."
                done
            fi
            if [ -z "$API_LISTEN_PORT_INPUT" ]; then
                tui_section "🔌 API Listen Port"
                local _api_port_in
                while true; do
                    _api_port_in=$(tui_input "API Listen Port" \
                        "TCP port for the API:" "8888") || _api_port_in="8888"
                    _api_port_in=${_api_port_in:-8888}
                    if validate_port "$_api_port_in"; then
                        API_LISTEN_PORT_INPUT="$_api_port_in"
                        break
                    fi
                    tui_msgbox "API Listen Port" "Invalid port (1-65535). Try again."
                done
            fi
        fi

        # AppSec — only if CrowdSec is chosen.
        if [ "$CROWDSEC_INSTALL" = "yes" ]; then
            tui_section "🛡️ CrowdSec Application Security (AppSec)"
            _tui_explain "The CrowdSec Application Security Component (AppSec) adds advanced
application security, turning CrowdSec into a full WAF. Optional,
installs alongside CrowdSec, and integrates seamlessly with the engine."
            if tui_yesno "CrowdSec AppSec" \
                "🛡️  Install and configure the AppSec Component?" "yes"; then
                CROWDSEC_APPSEC_INSTALL="yes"
            else
                CROWDSEC_APPSEC_INSTALL="no"
            fi
        fi

        # Ask about Redis configuration
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || -z "$INSTALL_TYPE" ]]; then
            if [ -z "$REDIS_INSTALL" ] || [ "$REDIS_INSTALL" = "no" ]; then
                tui_section "🧠 Redis (HA persistence + worker sync)"
                _tui_explain "Redis/Valkey makes BunkerWeb production-ready:
  • Persists metrics and bans across restarts
  • Synchronises bans/reports between workers in HA setups
  • Stores UI session data so users survive a UI restart

Without Redis this state is lost on restart and not shared between
instances. For HA, Redis Sentinel can also be used for automatic
failover. You can install Redis locally or point to an existing server."
                if tui_yesno "Redis Integration" \
                    "🧠 Enable Redis integration?" "no"; then
                    REDIS_INSTALL="yes"
                else
                    REDIS_INSTALL="no"
                fi
            fi

            if [ "$REDIS_INSTALL" = "yes" ]; then
                tui_section "🗄️  Redis Instance"
                if tui_yesno "Redis Instance" \
                    "Install Redis locally on this host?\n(Choose No to connect to an existing Redis server.)" "yes"; then
                    REDIS_INSTALL="yes"
                else
                    REDIS_INSTALL="no"
                fi

                # Local install: pick redis or valkey (wire-compatible).
                if [ "$REDIS_INSTALL" = "yes" ] && [ -z "$REDIS_FLAVOR" ]; then
                    tui_section "🔀 Server: Redis or Valkey"
                    REDIS_FLAVOR=$(tui_menu "Redis or Valkey" \
"Both speak the same wire protocol — BunkerWeb works with either.
If the chosen package is missing from your distro repos, the installer \
will warn and fall back to the other one." \
                        "redis" \
                        "redis"  "redis  (widest distro coverage; default)" \
                        "valkey" "valkey (open-source fork under the Linux Foundation)") || REDIS_FLAVOR="redis"
                fi

                # Manager: pick Redis bind interface for workers; full stack stays on 127.0.0.1.
                if [ "$REDIS_INSTALL" = "yes" ] && [ "$INSTALL_TYPE" = "manager" ] && [ -z "$REDIS_BIND_INPUT" ]; then
                    tui_section "🌐 Redis Bind Address"
                    REDIS_BIND_INPUT=$(tui_input "Redis Bind Address" \
"Workers connect to this Redis from the network.
  • 0.0.0.0     — accept on every interface (HA default; needs firewall + password)
  • 10.x.y.z    — pin to a specific private interface (recommended for VPC/LAN)
  • 127.0.0.1   — local only; workers will NOT reach it" \
                        "0.0.0.0") || REDIS_BIND_INPUT="0.0.0.0"
                    REDIS_BIND_INPUT=${REDIS_BIND_INPUT:-0.0.0.0}

                    if [ "$REDIS_BIND_INPUT" = "0.0.0.0" ]; then
                        print_warning "Redis will accept connections from every network interface."
                        print_warning "Strongly recommended: firewall port 6379 to your worker subnet, and set a Redis password."
                    fi

                fi

                # Local Redis password (REQUIREPASS): opt-in gate, then a
                # DB/UI-style prompt — type a password or leave empty to
                # auto-generate. Runs for every local install (full + manager).
                if [ "$REDIS_INSTALL" = "yes" ] && [ "$REDIS_AUTOPASS" != "no" ] && [ -z "$REDIS_REQUIREPASS_LOCAL" ]; then
                    tui_section "🔑 Redis Password"
                    local _redis_flavor_label="${REDIS_FLAVOR:-redis}"
                    local _redis_pw_default="yes"
                    # Loopback-only Redis is unreachable from the network → password optional.
                    [ "${REDIS_BIND_INPUT:-127.0.0.1}" = "127.0.0.1" ] && _redis_pw_default="no"
                    _tui_explain "Protecting ${_redis_flavor_label} with a password (REQUIREPASS) is
strongly recommended whenever it is reachable from the network.
Leave the password empty to auto-generate a strong random one
(printed at the end of install)."
                    if tui_yesno "Redis Password" \
                        "🔑 Protect the local ${_redis_flavor_label} server with a password?" "$_redis_pw_default"; then
                        REDIS_AUTOPASS="yes"
                        local _redis_pw_rc _redis_pw_confirm
                        while true; do
                            REDIS_REQUIREPASS_LOCAL=$(tui_password "Redis Password" \
                                "🔑 Enter password (or leave empty to auto-generate):")
                            _redis_pw_rc=$?
                            if [ "$_redis_pw_rc" -ne 0 ]; then
                                # ESC/Cancel: don't silently coerce; ask explicitly.
                                REDIS_REQUIREPASS_LOCAL=""
                                if tui_yesno "Redis Password" \
                                    "Cancel password entry and auto-generate a random one instead?" "yes"; then
                                    break
                                fi
                                continue
                            fi
                            if [ -z "$REDIS_REQUIREPASS_LOCAL" ]; then
                                # Empty → auto-generate after the loop.
                                break
                            fi
                            if ! validate_redis_password "$REDIS_REQUIREPASS_LOCAL"; then
                                tui_msgbox "Redis Password" \
                                    "Password must be 8+ characters with no whitespace, quotes, backslash, backtick or '#'. Try again, or leave empty to auto-generate."
                                REDIS_REQUIREPASS_LOCAL=""
                                continue
                            fi
                            _redis_pw_confirm=$(tui_password "Redis Password (confirm)" \
                                "Re-type the password:") || _redis_pw_confirm=""
                            if [ "$REDIS_REQUIREPASS_LOCAL" != "$_redis_pw_confirm" ]; then
                                tui_msgbox "Redis Password" "Passwords don't match. Try again."
                                REDIS_REQUIREPASS_LOCAL=""
                                continue
                            fi
                            break
                        done
                        # Empty after the loop → auto-generate now (works for loopback too).
                        if [ -z "$REDIS_REQUIREPASS_LOCAL" ]; then
                            REDIS_REQUIREPASS_LOCAL=$(generate_secret 32) || secret_generation_failed
                            REDIS_PASSWORD_GENERATED="$REDIS_REQUIREPASS_LOCAL"
                        fi
                    else
                        REDIS_AUTOPASS="no"
                    fi
                fi

                # Memory cap (manager + full-stack). Default noeviction rejects writes when full;
                # bounded + volatile-lru evicts transient WAF counters, preserves bans/sessions.
                if [ "$REDIS_INSTALL" = "yes" ] && [ -z "$REDIS_MAXMEMORY_MB" ]; then
                    # Human-readable flavor label.
                    local _flavor_label
                    case "${REDIS_FLAVOR:-redis}" in
                        valkey) _flavor_label="Valkey" ;;
                        redis|*) _flavor_label="Redis" ;;
                    esac
                    tui_section "🧠 ${_flavor_label} Memory Cap"
                    local _mem_choice
                    _mem_choice=$(tui_menu "${_flavor_label} Memory Cap" \
"Without a cap, ${_flavor_label} grows until the kernel OOM-kills it.
The installer will apply maxmemory-policy=volatile-lru — evicts the least-recently-used \
keys with TTL first, preserving permanent bans and active sessions." \
                        "256" \
                        "128"        "128 MB    — small/dev VMs (≤ 2 GB RAM)" \
                        "256"        "256 MB    — recommended for most installs (4–8 GB)" \
                        "512"        "512 MB    — high-traffic / dedicated nodes (8 GB+)" \
                        "custom"     "Custom    — enter your own value in MB" \
                        "unlimited"  "Unlimited — keep distro defaults (NOT recommended)") \
                        || _mem_choice="256"
                    case "$_mem_choice" in
                        128|256|512) REDIS_MAXMEMORY_MB="$_mem_choice" ;;
                        custom)
                            while true; do
                                local _custom_mb
                                _custom_mb=$(tui_input "${_flavor_label} Memory Cap" \
                                    "Memory cap in MB (e.g. 1024):" "1024") || _custom_mb=""
                                if [[ "$_custom_mb" =~ ^[1-9][0-9]*$ ]]; then
                                    REDIS_MAXMEMORY_MB="$_custom_mb"
                                    break
                                fi
                                tui_msgbox "${_flavor_label} Memory Cap" \
                                    "Please enter a positive integer (MB)."
                            done
                            ;;
                        unlimited)
                            REDIS_MAXMEMORY_MB="0"
                            print_warning "Skipping memory cap — ${_flavor_label} may consume all system RAM under load."
                            ;;
                    esac
                fi

                if [ "$REDIS_INSTALL" = "no" ]; then
                    tui_section "✍️  Existing Redis Configuration" \
                        "Provide connection details for your existing Redis server."
                    REDIS_HOST_INPUT=$(tui_input "Existing Redis — Host" "Redis host:" "127.0.0.1") || REDIS_HOST_INPUT=""
                    REDIS_HOST_INPUT=${REDIS_HOST_INPUT:-127.0.0.1}
                    REDIS_PORT_INPUT=$(tui_input "Existing Redis — Port" "Redis port:" "6379") || REDIS_PORT_INPUT=""
                    REDIS_PORT_INPUT=${REDIS_PORT_INPUT:-6379}
                    REDIS_DATABASE_INPUT=$(tui_input "Existing Redis — Database" "Redis database number:" "0") || REDIS_DATABASE_INPUT=""
                    REDIS_DATABASE_INPUT=${REDIS_DATABASE_INPUT:-0}
                    REDIS_USERNAME_INPUT=$(tui_input "Existing Redis — Username" "Redis username (optional):" "") || REDIS_USERNAME_INPUT=""
                    # Distinguish ESC/Cancel from "no password" — accidental cancel must not silently empty REQUIREPASS.
                    while true; do
                        local _redis_pw_rc
                        REDIS_PASSWORD_INPUT=$(tui_password "Existing Redis — Password" \
                            "Redis password (leave empty if the server requires none):")
                        _redis_pw_rc=$?
                        if [ "$_redis_pw_rc" -ne 0 ]; then
                            REDIS_PASSWORD_INPUT=""
                            if tui_yesno "Existing Redis — Password" \
                                "Connect to the Redis server WITHOUT a password?" "no"; then
                                break
                            fi
                            continue
                        fi
                        break
                    done
                    if tui_yesno "Existing Redis — SSL" "Use SSL/TLS for Redis connection?" "no"; then
                        REDIS_SSL_INPUT="yes"
                    else
                        REDIS_SSL_INPUT="no"
                    fi
                    if [ "$REDIS_SSL_INPUT" = "yes" ]; then
                        if tui_yesno "Existing Redis — SSL Verify" \
                            "Verify Redis SSL certificate?" "yes"; then
                            REDIS_SSL_VERIFY_INPUT="yes"
                        else
                            REDIS_SSL_VERIFY_INPUT="no"
                        fi
                    fi
                fi
            fi
        else
            # Redis: full/manager only.
            REDIS_INSTALL="no"
        fi

        # Database auto-install (full + manager).
        if [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "manager" || -z "$INSTALL_TYPE" ]]; then
            if [ -z "$DB_INSTALL" ]; then
                tui_section "🗄️  Database"
                DB_INSTALL=$(tui_menu "Database" \
"BunkerWeb stores configuration, services and jobs in a database.
SQLite is safe for single-node trials but not recommended for HA \
or any setup with more than one BunkerWeb instance.
Pick \"external\" to plug BunkerWeb into a remote database you already operate." \
                    "mariadb" \
                    "mariadb"    "MariaDB (local, recommended)" \
                    "postgresql" "PostgreSQL (local)" \
                    "external"   "Connect to an existing external database" \
                    "none"       "Skip (keep SQLite or set DATABASE_URI manually later)") \
                    || DB_INSTALL="mariadb"
            fi

            if [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ]; then
                local _db_answer
                tui_section "✍️  Database Configuration"
                while true; do
                    _db_answer=$(tui_input "Database — Name" \
                        "Database name (letters, digits, underscore; starts with letter or _):" \
                        "$DB_NAME_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_NAME_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_NAME_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "Database — Name" "Invalid identifier. Use letters/digits/underscore only (max 63 chars)."
                done
                while true; do
                    _db_answer=$(tui_input "Database — User" \
                        "Database user (letters, digits, underscore; starts with letter or _):" \
                        "$DB_USER_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_USER_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_USER_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "Database — User" "Invalid identifier. Use letters/digits/underscore only (max 63 chars)."
                done
                if [ -z "$DB_PASSWORD_INPUT" ]; then
                    # Same UX as UI admin: empty → auto-gen, else validate + confirm.
                    local _db_pw_rc _db_pw_confirm
                    _tui_explain "Database password rules:
  • 8+ characters
  • no quotes (' or \")
  • no backslash (\\)
  • no backtick (\`)
Leave empty to auto-generate a strong random password (printed at
the end of install)."
                    while true; do
                        DB_PASSWORD_INPUT=$(tui_password "Database — Password" \
                            "🔑 Enter password (or leave empty to auto-generate):")
                        _db_pw_rc=$?
                        if [ "$_db_pw_rc" -ne 0 ]; then
                            # ESC/Cancel: ask explicitly (same as admin prompt).
                            DB_PASSWORD_INPUT=""
                            if tui_yesno "Database — Password" \
                                "Cancel password entry and auto-generate a random one instead?" "yes"; then
                                break
                            fi
                            continue
                        fi
                        if [ -z "$DB_PASSWORD_INPUT" ]; then
                            # Empty → auto-gen in install_mariadb/install_postgresql.
                            break
                        fi
                        if ! validate_db_password "$DB_PASSWORD_INPUT"; then
                            tui_msgbox "Database — Password" \
                                "Password does not meet the rules. Try again, or leave empty to auto-generate."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        _db_pw_confirm=$(tui_password "Database — Password (confirm)" \
                            "Re-type the password:") || _db_pw_confirm=""
                        if [ "$DB_PASSWORD_INPUT" != "$_db_pw_confirm" ]; then
                            tui_msgbox "Database — Password" "Passwords don't match. Try again."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        break
                    done
                fi
            elif [ "$DB_INSTALL" = "external" ]; then
                tui_section "🌐 External Database"
                if [ -z "$DB_EXTERNAL_ENGINE" ]; then
                    DB_EXTERNAL_ENGINE=$(tui_menu "External Database — Engine" \
"Pick the engine that matches your existing server.
BunkerWeb supports MariaDB, MySQL and PostgreSQL." \
                        "mariadb" \
                        "mariadb"    "MariaDB (mariadb+pymysql)" \
                        "mysql"      "MySQL (mysql+pymysql)" \
                        "postgresql" "PostgreSQL (postgresql+psycopg)") \
                        || DB_EXTERNAL_ENGINE="mariadb"
                fi

                local _db_answer
                while true; do
                    _db_answer=$(tui_input "External Database — Host" \
                        "Database host (FQDN or IP):" "${DB_HOST_INPUT:-127.0.0.1}") || _db_answer=""
                    _db_answer=${_db_answer:-${DB_HOST_INPUT:-127.0.0.1}}
                    if validate_db_host "$_db_answer"; then
                        DB_HOST_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "External Database — Host" \
                        "Invalid hostname. Allowed: letters, digits, dot, hyphen, colon (IPv6), square brackets."
                done

                local _default_port
                _default_port=$(default_db_port "$DB_EXTERNAL_ENGINE")
                _db_answer=$(tui_input "External Database — Port" \
                    "Database port:" "${DB_PORT_INPUT:-$_default_port}") || _db_answer=""
                DB_PORT_INPUT=${_db_answer:-${DB_PORT_INPUT:-$_default_port}}
                if ! [[ "$DB_PORT_INPUT" =~ ^[1-9][0-9]{0,4}$ ]] || [ "$DB_PORT_INPUT" -gt 65535 ]; then
                    print_warning "Invalid port '${DB_PORT_INPUT}', falling back to default ${_default_port}."
                    DB_PORT_INPUT="$_default_port"
                fi

                while true; do
                    _db_answer=$(tui_input "External Database — Name" \
                        "Database name (must already exist):" "$DB_NAME_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_NAME_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_NAME_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "External Database — Name" \
                        "Invalid identifier. Letters/digits/underscore only (starts with letter or _, max 63 chars)."
                done

                while true; do
                    _db_answer=$(tui_input "External Database — User" \
                        "Database user (must have privileges on the database above):" "$DB_USER_INPUT") || _db_answer=""
                    _db_answer=${_db_answer:-$DB_USER_INPUT}
                    if validate_db_identifier "$_db_answer"; then
                        DB_USER_INPUT="$_db_answer"
                        break
                    fi
                    tui_msgbox "External Database — User" \
                        "Invalid identifier. Letters/digits/underscore only (starts with letter or _, max 63 chars)."
                done

                if [ -z "$DB_PASSWORD_INPUT" ]; then
                    local _db_pw_confirm _db_pw_rc
                    _tui_explain "Password for the database user above.

Rules:
  • 8+ characters
  • no quotes (' or \")
  • no backslash (\\)
  • no backtick (\`)"
                    while true; do
                        DB_PASSWORD_INPUT=$(tui_password "External Database — Password" \
                            "🔑 Enter the database password:")
                        _db_pw_rc=$?
                        if [ "$_db_pw_rc" -ne 0 ]; then
                            DB_PASSWORD_INPUT=""
                            tui_msgbox "External Database — Password" \
                                "A password is required for an external database."
                            continue
                        fi
                        if ! validate_db_password "$DB_PASSWORD_INPUT"; then
                            tui_msgbox "External Database — Password" \
                                "Password does not meet the rules. Try again."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        _db_pw_confirm=$(tui_password "External Database — Password (confirm)" \
                            "Re-type the password:") || _db_pw_confirm=""
                        if [ "$DB_PASSWORD_INPUT" != "$_db_pw_confirm" ]; then
                            tui_msgbox "External Database — Password" \
                                "Passwords don't match. Try again."
                            DB_PASSWORD_INPUT=""
                            continue
                        fi
                        break
                    done
                fi

                if [ -z "$DB_SSL_INPUT" ]; then
                    if tui_yesno "External Database — SSL" \
                        "Use SSL/TLS for the database connection?" "no"; then
                        DB_SSL_INPUT="yes"
                    else
                        DB_SSL_INPUT="no"
                    fi
                fi
                if [ "$DB_SSL_INPUT" = "yes" ] && [ -z "$DB_SSL_VERIFY_INPUT" ]; then
                    if tui_yesno "External Database — SSL Verify" \
                        "Verify the database server certificate?" "yes"; then
                        DB_SSL_VERIFY_INPUT="yes"
                    else
                        DB_SSL_VERIFY_INPUT="no"
                    fi
                fi
            fi
        else
            DB_INSTALL="none"
        fi

        present_configuration_summary
    fi
}

# Build the config recap once and route it via the active TUI tier: gum
# panel/pager, whiptail msgbox, or plain stdout. Shared by the Linux and Docker
# preference flows so both show the same recap step before the confirm screen.
present_configuration_summary() {
    local _summary
    _summary=$(_build_configuration_summary)
    if [ "$GUM_AVAILABLE" = "yes" ]; then
        _present_summary_gum "$_summary"
    elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
        tui_msgbox "Configuration Summary" "$_summary"
    else
        echo
        print_status "Configuration summary:"
        echo "$_summary"
        echo
    fi
}

# Render summary via gum. Body text inherits terminal default for cross-theme contrast.
# Print inline (no pager): the recap is informational and scrolls in the normal
# buffer; the `gum confirm` that follows is the single interaction gate. A pager
# here would grab the alt screen and only exit on q/esc — on consoles where input
# never reaches bubbletea it hangs, and it reads as "stuck" even when it works.
_present_summary_gum() {
    local _summary="$1"
    local _box_w
    _box_w=$(_tui_box_width)

    local _title
    _title=$(gum style --bold --foreground "#2eac68" "Configuration Summary")
    local _styled
    _styled=$(gum style \
        --border rounded --padding "0 1" \
        --border-foreground "#2eac68" \
        --width "$_box_w" \
        --margin "1 0" \
        "$(printf '%s\n%s' "$_title" "$_summary")")

    printf '%s\n' "$_styled"
}

# Build config recap string with dot-padded fields. No I/O. UTF-8 glyphs safe — tui_init forces UTF-8.
_build_configuration_summary() {
    local out=""
    # Render a section divider: "── Section ──────────────────────"
    _section() {
        local title="$1" pad_len pad
        pad_len=$(( 70 - ${#title} - 4 ))
        [ "$pad_len" -lt 4 ] && pad_len=4
        pad=$(printf '%*s' "$pad_len" "")
        pad="${pad// /─}"
        out+=$'\n'"── ${title} ${pad}"$'\n'
    }
    # Aligned field: "  Label .......... Value"
    _field() {
        local label="$1" value="$2" pad_len pad
        pad_len=$(( 26 - ${#label} ))
        [ "$pad_len" -lt 2 ] && pad_len=2
        pad=$(printf '%*s' "$pad_len" "")
        pad="${pad// /.}"
        out+="  ${label} ${pad} ${value}"$'\n'
    }

    # Docker mode — its own recap (no host-package fields, never any secrets).
    if [ "$DOCKER_MODE" = "yes" ]; then
        _section "Core"
        _field "Deployment platform" "Docker (compose stack)"
        _field "Installation type"   "$INSTALL_TYPE"
        _field "Image tag"           "${DOCKER_IMAGE_TAG:-$(derive_docker_image_tag "$BUNKERWEB_VERSION")}"
        [ "$INSTALL_TYPE" = "full" ] && \
            _field "Autoconf integration" "$([ "$DOCKER_AUTOCONF" = "yes" ] && echo "Enabled" || echo "Disabled")"
        _field "Compose directory"   "${DOCKER_PROJECT_DIR:-$(pwd -P)}"

        _section "Topology"
        case "$INSTALL_TYPE" in
            full)      _field "Services" "bunkerweb, bw-scheduler, bw-ui, bw-db, redis"
                       [ "$DOCKER_AUTOCONF" = "yes" ] && _field "" "+ bw-autoconf, bw-docker"
                       _field "Database" "MariaDB (bundled bw-db)" ;;
            manager)   _field "Services" "bw-scheduler, bw-ui, bw-db, redis"
                       _field "Database" "MariaDB (bundled bw-db)"
                       _field "Worker instances" "${BUNKERWEB_INSTANCES_INPUT:-<none yet>}" ;;
            worker)    _field "Services" "bunkerweb (ports 80/443/5000)"
                       _field "Manager IP(s)" "${MANAGER_IP_INPUT}" ;;
            scheduler) _field "Services" "bw-scheduler, redis"
                       _field "Database" "external (DATABASE_URI)"
                       _field "Worker instances" "${BUNKERWEB_INSTANCES_INPUT:-<none yet>}" ;;
            ui)        _field "Services" "bw-ui (port 7000)"
                       _field "Database" "external (DATABASE_URI)" ;;
            api)       _field "Services" "bw-api (port 8888)"
                       _field "Database" "external (DATABASE_URI)" ;;
        esac

        _section "Credentials"
        case "$INSTALL_TYPE" in
            full|manager|ui) _field "Web UI admin user" "${UI_ADMIN_USERNAME_INPUT:-admin}" ;;
            api)             _field "FastAPI admin user" "${API_USERNAME_INPUT:-admin}" ;;
        esac
        _field "Secrets" "generated/collected — written only to the 0600 .env file"

        printf '%s' "$out"
        return 0
    fi

    # ── Core ──
    _section "Core"
    _field "BunkerWeb version" "$BUNKERWEB_VERSION"
    local _type_label
    case "$INSTALL_TYPE" in
        "full"|"") _type_label="Full Stack" ;;
        "manager")   _type_label="Manager" ;;
        "worker")    _type_label="Worker" ;;
        "scheduler") _type_label="Scheduler Only" ;;
        "ui")        _type_label="Web UI Only" ;;
        "api")       _type_label="API Only" ;;
    esac
    _field "Installation type" "$_type_label"
    _field "Operating system"  "$DISTRO_ID $DISTRO_VERSION"
    _field "Architecture"      "${SYSTEM_ARCH:-unknown}"
    _field "NGINX version"     "$NGINX_VERSION"

    # ── Networking ──
    if [ -n "$BUNKERWEB_INSTANCES_INPUT" ] \
        || [ -n "$MANAGER_IP_INPUT" ] \
        || [ -n "$DNS_RESOLVERS_INPUT" ] \
        || [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        _section "Networking"
        if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
            _field "BunkerWeb instances" "$BUNKERWEB_INSTANCES_INPUT"
        fi
        if [ -n "$MANAGER_IP_INPUT" ]; then
            _field "Internal Lua API whitelist" "$MANAGER_IP_INPUT"
        fi
        if [ -n "$DNS_RESOLVERS_INPUT" ]; then
            _field "DNS resolvers" "$DNS_RESOLVERS_INPUT"
        fi
        if [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
            _field "Internal Lua API HTTPS" "Enabled"
        fi
    fi

    # ── Services ──
    _section "Services"
    # Wizard applies only to full/ui (mode running NGINX). Manager forces wizard off; worker/scheduler/api have no UI surface.
    case "${INSTALL_TYPE:-full}" in
        manager)
            _field "Web UI service" "$([ "${SERVICE_UI:-yes}" = "no" ] && echo "Disabled" || echo "Enabled")"
            _field "Setup wizard"   "Disabled (manager mode)"
            ;;
        full|ui|"")
            _field "Setup wizard" "$([ "$ENABLE_WIZARD" = "yes" ] && echo "Enabled" || echo "Disabled")"
            ;;
        worker|scheduler|api)
            _field "Setup wizard" "n/a (this mode)"
            ;;
    esac
    if [[ "$INSTALL_TYPE" = "worker" || "$INSTALL_TYPE" = "ui" ]]; then
        _field "FastAPI service" "n/a (this mode)"
    elif [ "${SERVICE_API:-yes}" != "no" ] || [ "$INSTALL_TYPE" = "api" ]; then
        _field "FastAPI service" "Enabled (port ${API_LISTEN_PORT_INPUT:-8888})"
    else
        _field "FastAPI service" "Disabled (--no-api: an API elsewhere)"
    fi

    # ── Security ──
    _section "Security"
    if [ "$INSTALL_TYPE" = "manager" ] || [ "$INSTALL_TYPE" = "worker" ] || [ "$INSTALL_TYPE" = "api" ]; then
        _field "CrowdSec" "n/a (this mode)"
    elif [ "$CROWDSEC_INSTALL" = "yes" ]; then
        if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
            _field "CrowdSec" "Will install (with AppSec)"
        else
            _field "CrowdSec" "Will install (no AppSec)"
        fi
    else
        _field "CrowdSec" "Not installed"
    fi

    # ── Storage ──
    _section "Storage"
    if [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && -n "$INSTALL_TYPE" ]]; then
        _field "Database" "n/a (this mode)"
        _field "Redis"    "n/a (this mode)"
    else
        case "$DB_INSTALL" in
            "mariadb")    _field "Database" "MariaDB (local, db=${DB_NAME_INPUT}, user=${DB_USER_INPUT})" ;;
            "postgresql") _field "Database" "PostgreSQL (local, db=${DB_NAME_INPUT}, user=${DB_USER_INPUT})" ;;
            "external")
                local _engine_label="${DB_EXTERNAL_ENGINE:-mariadb}"
                local _ssl_label=""
                if [ "$DB_SSL_INPUT" = "yes" ]; then
                    if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                        _ssl_label=", SSL (no verify)"
                    else
                        _ssl_label=", SSL"
                    fi
                fi
                _field "Database" "${_engine_label} (external, ${DB_HOST_INPUT:-?}:${DB_PORT_INPUT:-?}/${DB_NAME_INPUT}${_ssl_label})"
                ;;
            ""|"none")    _field "Database" "SQLite (set DATABASE_URI later for production)" ;;
        esac
        if [ "$REDIS_INSTALL" = "yes" ]; then
            local _flavor_label
            case "${REDIS_FLAVOR:-redis}" in
                valkey) _flavor_label="Valkey" ;;
                redis|*) _flavor_label="Redis" ;;
            esac
            if [ "$INSTALL_TYPE" = "manager" ]; then
                _field "$_flavor_label" "Local, bind ${REDIS_BIND_INPUT:-0.0.0.0}"
            else
                _field "$_flavor_label" "Local, default config"
            fi
            # States: opted out / interactive auto-gen / interactive typed /
            # non-interactive auto-gen (bind ≠ loopback, settled at apply time).
            if [ "$REDIS_AUTOPASS" = "no" ]; then
                _field "Redis password" "None (REQUIREPASS not set)"
            elif [ -n "$REDIS_PASSWORD_GENERATED" ]; then
                _field "Redis password" "Auto-generated (REQUIREPASS)"
            elif [ -n "$REDIS_REQUIREPASS_LOCAL" ]; then
                _field "Redis password" "Set (provided)"
            elif [ "${REDIS_BIND_INPUT:-127.0.0.1}" != "127.0.0.1" ]; then
                _field "Redis password" "Auto-generated (REQUIREPASS)"
            fi
            if [ -n "$REDIS_MAXMEMORY_MB" ]; then
                if [ "$REDIS_MAXMEMORY_MB" = "0" ]; then
                    _field "Memory cap" "Unlimited (NOT recommended)"
                else
                    _field "Memory cap" "${REDIS_MAXMEMORY_MB} MB (${REDIS_MAXMEMORY_POLICY:-volatile-lru})"
                fi
            fi
        elif [ -n "$REDIS_HOST_INPUT" ]; then
            _field "Redis" "Existing — $REDIS_HOST_INPUT:${REDIS_PORT_INPUT:-6379}"
        else
            _field "Redis" "Not installed (in-memory only)"
        fi
    fi

    # ── Web UI ── always render when UI is in scope so "no" answers stay visible in the recap.
    local _ui_in_scope="no"
    case "$INSTALL_TYPE" in
        manager) [ "${SERVICE_UI:-yes}" != "no" ] && _ui_in_scope="yes" ;;
        full|ui|"") _ui_in_scope="yes" ;;
    esac
    if [ "$_ui_in_scope" = "yes" ]; then
        _section "Web UI"
        case "$UI_ADMIN_CREATE" in
            yes) _field "Admin user" "Will be created (${UI_ADMIN_USERNAME_INPUT:-admin})" ;;
            no)
                if [ "$ENABLE_WIZARD" = "yes" ]; then
                    _field "Admin user" "Wizard will collect on first boot"
                else
                    _field "Admin user" "Not pre-created — UI will be unloggable until you set ADMIN_USERNAME/PASSWORD in /etc/bunkerweb/ui.env"
                fi
                ;;
            *) _field "Admin user" "Not configured" ;;
        esac
        if [ "$INSTALL_TYPE" = "full" ]; then
            if [ "${UI_REVERSE_PROXY_INPUT:-yes}" = "no" ]; then
                _field "Exposure" "Direct (not behind BunkerWeb)"
                _field "UI listen" "${UI_LISTEN_ADDR_INPUT:-auto (primary IP)}:${UI_LISTEN_PORT_INPUT:-7000}"
                case "$UI_SELFSIGNED_INPUT" in
                    no) _field "HTTPS" "Plain HTTP listener" ;;
                    *)  _field "HTTPS" "Self-signed cert (gunicorn TLS)" ;;
                esac
            else
                _field "Exposure" "Behind BunkerWeb (reverse-proxied)"
            fi
            if [ -n "$API_LISTEN_ADDR_INPUT" ] || [ -n "$API_LISTEN_PORT_INPUT" ]; then
                _field "API listen" "${API_LISTEN_ADDR_INPUT:-127.0.0.1}:${API_LISTEN_PORT_INPUT:-8888}"
            fi
        fi
        if [ "$INSTALL_TYPE" = "manager" ]; then
            case "$UI_SELFSIGNED_INPUT" in
                yes) _field "HTTPS" "Self-signed cert (gunicorn TLS)" ;;
                no)  _field "HTTPS" "Plain HTTP listener (127.0.0.1:7000)" ;;
                *)   _field "HTTPS" "Default (plain HTTP listener)" ;;
            esac
        fi
    fi

    # Strip leading/trailing newline (dialogs render empty lines otherwise).
    out="${out#$'\n'}"
    printf '%s' "${out%$'\n'}"
}

# RHEL database-client warning. Gated on INTERACTIVE_MODE — previously blocked unattended installs via `read`.
show_rhel_database_warning() {
    if [ "$DISTRO_FAMILY" = "rhel" ]; then
        local msg="If you plan to use an external database (recommended for production), \
install the appropriate database client first:

  • MariaDB:    dnf install mariadb
  • MySQL:      dnf install mysql
  • PostgreSQL: dnf install postgresql

This is required for the BunkerWeb Scheduler to connect to your database."
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_msgbox "RHEL-based systems — Database client" "$msg"
        else
            print_warning "Important information for RHEL-based systems:"
            echo
            echo "$msg"
            echo
            print_status "Continuing installation..."
        fi
    fi
}

# Debian/Ubuntu ship a fixed PostgreSQL client major; newer servers need PGDG for backups.
show_debian_database_warning() {
    if [ "$DISTRO_FAMILY" = "debian" ]; then
        local client_major
        local pgdg_url="https://www.postgresql.org/download/linux/ubuntu/"
        if [ "$DISTRO_ID" = "debian" ]; then
            pgdg_url="https://www.postgresql.org/download/linux/debian/"
        fi
        case "$DISTRO_ID:$DISTRO_VERSION" in
            debian:12) client_major=15 ;;
            debian:13) client_major=17 ;;
            ubuntu:22.04) client_major=14 ;;
            ubuntu:24.04) client_major=16 ;;
            ubuntu:26.04) client_major=18 ;;
            *) client_major="(distribution default)" ;;
        esac
        local msg="Your distribution's postgresql-client package ships PostgreSQL ${client_major}.
If your external PostgreSQL server has a newer major version, scheduled backups and
bwcli plugin backup save fail with a server version mismatch from pg_dump.
Install a matching postgresql-client-<N> from the official PGDG repository manually.
Set PG_MAJOR below to your server's major version (18 is an example):

sudo apt install curl ca-certificates
sudo install -d /usr/share/postgresql-common/pgdg
sudo curl -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc --fail https://www.postgresql.org/media/keys/ACCC4CF8.asc
. /etc/os-release
sudo tee /etc/apt/sources.list.d/pgdg.sources > /dev/null <<EOF
Types: deb
URIs: https://apt.postgresql.org/pub/repos/apt
Suites: \${VERSION_CODENAME}-pgdg
Architectures: \$(dpkg --print-architecture)
Components: main
Signed-By: /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
EOF
sudo apt update
PG_MAJOR=18
sudo apt install \"postgresql-client-\${PG_MAJOR}\"
pg_dump --version

Check that pg_dump --version reports the matching client before running backups.
Repository instructions: ${pgdg_url}"
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            tui_msgbox "Debian/Ubuntu PostgreSQL Backup Client" "$msg"
        else
            print_warning "Important information for Debian/Ubuntu PostgreSQL backups:"
            echo
            echo "$msg"
            echo
            print_status "Continuing installation..."
        fi
    fi
}

# Echo the base NGINX version (no distro suffix) that BunkerWeb $BUNKERWEB_VERSION
# was built against, applying the Fedora exceptions. Versions not in the dictionary
# (current-default line, pre-1.6, or newer-than-this-script) fall back to
# $DEFAULT_NGINX_VERSION. Safe under `set -e` (ends in printf).
resolve_nginx_version() {
    local _bw="${BUNKERWEB_VERSION#v}"   # tolerate a leading 'v'
    _bw="${_bw%%[~-]*}"                  # 1.6.12~rc2 -> 1.6.12 ; 1.6.10-rc5 -> 1.6.10
    local _base="${_NGINX_VERSION_BY_BW[$_bw]:-$DEFAULT_NGINX_VERSION}"
    if [ "$DISTRO_ID" = "fedora" ] && [ -n "${_NGINX_VERSION_BY_BW_FEDORA[$_bw]:-}" ]; then
        _base="${_NGINX_VERSION_BY_BW_FEDORA[$_bw]}"
    fi
    printf '%s' "$_base"
}

check_supported_os() {
    local major_version
    local _nginx_base
    _nginx_base="$(resolve_nginx_version)"
    case "$DISTRO_ID" in
        "debian")
            if [[ "$DISTRO_VERSION" != "12" && "$DISTRO_VERSION" != "13" ]]; then
                print_warning "Only Debian 12 (Bookworm) and 13 (Trixie) are officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only Debian 12 (Bookworm) and 13 (Trixie) are officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="${_nginx_base}-1~$DISTRO_CODENAME"
            ;;
        "ubuntu")
            if [[ "$DISTRO_VERSION" != "22.04" && "$DISTRO_VERSION" != "24.04" && "$DISTRO_VERSION" != "26.04" ]]; then
                print_warning "Only Ubuntu 22.04 (Jammy), 24.04 (Noble) and 26.04 (Resolute Raccoon) are officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only Ubuntu 22.04 (Jammy), 24.04 (Noble) and 26.04 (Resolute Raccoon) are officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="${_nginx_base}-1~$DISTRO_CODENAME"
            ;;
        "fedora")
            if [[ "$DISTRO_VERSION" != "44" ]]; then
                print_warning "Only Fedora 44 is officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only Fedora 44 is officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="$_nginx_base"
            ;;
        "rhel"|"rocky"|"almalinux"|"centos")
            major_version=$(echo "$DISTRO_VERSION" | cut -d. -f1)
            if [[ "$major_version" != "8" && "$major_version" != "9" && "$major_version" != "10" ]]; then
                print_warning "Only RHEL, CentOS, Rocky Linux, and AlmaLinux 8, 9, and 10 are officially supported"
                if [ "$FORCE_INSTALL" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Unsupported OS" \
                        "Only RHEL, CentOS, Rocky Linux, and AlmaLinux 8, 9, and 10 are officially supported (detected: $DISTRO_VERSION).\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
            NGINX_VERSION="$_nginx_base"
            ;;
        *)
            print_error "Unsupported operating system: $DISTRO_ID"
            print_error "Supported distributions: Debian 12/13, Ubuntu 22.04/24.04/26.04, Fedora 44, RHEL/CentOS/Rocky/AlmaLinux 8/9/10"
            exit 1
            ;;
    esac
}

check_ports() {
    # On an upgrade the ports are bound by the stack being upgraded, so the
    # "conflict" is our own listener. Warning about it — and, interactively,
    # offering to abort with a default of "no" — would be pure noise.
    if [ "$UPGRADE_SCENARIO" = "yes" ] || [ "$DOCKER_RECONFIGURATION" = "yes" ]; then
        return 0
    fi
    if [[ "$INSTALL_TYPE" == "full" || "$INSTALL_TYPE" == "worker" || "$DOCKER_MODE" == "yes" || -z "$INSTALL_TYPE" ]]; then
        if command -v ss >/dev/null 2>&1; then
            local _pc_rows
            _pc_rows=$(ss -tulpn 2>/dev/null | awk '/:(80|443) /{print}' | head -3)
            if [ -n "$_pc_rows" ]; then
                print_warning "Port 80 or 443 already bound. Common conflict: Apache (httpd) or another reverse proxy."
                printf '%s\n' "$_pc_rows" | sed 's/^/  /'
                print_warning "Identify it with: ss -tulpn 'sport = :80 or sport = :443'  (or: lsof -i :80 -i :443)"
                print_warning "Stop the conflicting service before proceeding."
                if [ "$INTERACTIVE_MODE" = "yes" ]; then
                    if ! tui_yesno "Port Conflict Detected" \
                        "Port 80 or 443 is already in use (commonly Apache (httpd) or another reverse proxy).\nStop the conflicting service first, then re-run.\n\nContinue anyway?" "no"; then
                        exit 1
                    fi
                fi
            fi
        fi
    fi
}

# Install Docker Engine + the Compose plugin via Docker's official convenience
# script (https://get.docker.com). Per Docker's documented good practice the
# script is downloaded to a file first so it can be inspected, then run.
_install_docker_convenience() {
    print_step "🐳 Installing Docker via the official convenience script (https://get.docker.com)"
    local script
    script=$(mktemp /tmp/get-docker.XXXXXX.sh) || {
        print_error "Cannot create a temporary file for the Docker install script."
        exit 1
    }
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL https://get.docker.com -o "$script" || {
            rm -f "$script"
            print_error "Failed to download the Docker convenience script from https://get.docker.com"
            exit 1
        }
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$script" https://get.docker.com || {
            rm -f "$script"
            print_error "Failed to download the Docker convenience script from https://get.docker.com"
            exit 1
        }
    else
        rm -f "$script"
        print_error "Neither curl nor wget is available to download the Docker convenience script."
        print_error "Install Docker manually: https://docs.docker.com/engine/install/"
        exit 1
    fi
    print_status "Downloaded the Docker convenience script to $script (inspect it if you wish)."
    if ! sh "$script"; then
        rm -f "$script"
        print_error "The Docker convenience script failed."
        exit 1
    fi
    rm -f "$script"
    # The script enables the daemon on systemd hosts; make sure it is running.
    if command -v systemctl >/dev/null 2>&1; then
        systemctl enable --now docker >/dev/null 2>&1 || true
    fi
    print_status "Docker installed."
}

# Verify an already-present Docker can run a compose stack. Hard-fails with
# actionable hints on a v1-only compose or an unreachable daemon. Read-only —
# safe to call before the confirm screen.
_docker_verify_runtime() {
    # Compose v2 is the Go plugin invoked as 'docker compose'. The standalone
    # Python 'docker-compose' (v1) is end-of-life and unsupported here.
    if ! docker compose version >/dev/null 2>&1; then
        print_error "The Docker Compose v2 plugin is not available ('docker compose')."
        if command -v docker-compose >/dev/null 2>&1; then
            print_error "Found the legacy v1 'docker-compose' — it is end-of-life and not supported."
        fi
        print_error "Install the Compose v2 plugin: https://docs.docker.com/compose/install/"
        exit 1
    fi

    # Daemon reachability — catches a stopped daemon or a permission problem.
    if ! docker info >/dev/null 2>&1; then
        print_error "Cannot talk to the Docker daemon."
        print_error "Start it ('systemctl start docker') and ensure this user may reach the socket."
        exit 1
    fi

    print_status "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null || echo '?') / $(docker compose version --short 2>/dev/null || echo 'compose v2') detected."

    # The installer runs as root, but the operator usually drives 'docker compose'
    # later as their normal user — warn if that user lacks docker-group access.
    if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ]; then
        if ! id -nG "$SUDO_USER" 2>/dev/null | tr ' ' '\n' | grep -qx docker; then
            print_warning "User '$SUDO_USER' is not in the 'docker' group; they will need sudo to manage this stack."
            print_warning "Grant access with: usermod -aG docker $SUDO_USER  (then re-login)."
        fi
    fi

    # A host-package BunkerWeb install would fight this stack over ports 80/443.
    if [ -f /usr/share/bunkerweb/VERSION ]; then
        print_warning "An existing host-package BunkerWeb install was detected (/usr/share/bunkerweb/VERSION)."
        print_warning "Stop it before starting the Docker stack: systemctl stop bunkerweb bunkerweb-scheduler bunkerweb-ui"
    fi
}

# Early host-capability gate (runs BEFORE the confirm screen, like
# check_supported_os). It only CHECKS and, if Docker is missing, records the
# operator's consent to install it later — it never mutates the system here.
# The deferred install happens in _docker_ensure_runtime() after the confirm.
check_docker_prereqs() {
    print_step "🐳 Checking Docker prerequisites"

    if command -v docker >/dev/null 2>&1; then
        _docker_verify_runtime
        return 0
    fi

    # Docker missing — decide WHETHER to install it; defer the install itself.
    if [ "$DOCKER_AUTO_INSTALL" = "yes" ]; then
        DOCKER_NEED_INSTALL="yes"
        print_status "Docker is not installed — it will be installed after you confirm the configuration."
    elif [ "$INTERACTIVE_MODE" = "yes" ]; then
        if tui_yesno "Install Docker?" \
            "Docker is not installed.\nInstall it via Docker's official convenience script (https://get.docker.com) once you confirm the configuration?" "yes"; then
            DOCKER_NEED_INSTALL="yes"
        else
            print_error "Docker is required for the Docker deployment path."
            print_error "Install Docker Engine: https://docs.docker.com/engine/install/"
            exit 1
        fi
    else
        print_error "Docker is not installed."
        print_error "Re-run with --install-docker to install it automatically,"
        print_error "or install Docker Engine first: https://docs.docker.com/engine/install/"
        exit 1
    fi
    # Compose/daemon checks cannot run until Docker exists — _docker_ensure_runtime().
}

# Perform any deferred Docker install, then verify the runtime. This is the
# FIRST step of docker_install_flow(), i.e. the first thing that runs AFTER the
# operator confirmed the configuration — no system mutation happens before it.
_docker_ensure_runtime() {
    if [ "$DOCKER_NEED_INSTALL" = "yes" ]; then
        _install_docker_convenience
        if ! command -v docker >/dev/null 2>&1; then
            print_error "Docker is still not available after the install attempt."
            exit 1
        fi
        _docker_verify_runtime
    fi
}

# Loose 4-octet IPv4 shape check (does NOT range-check 0-255 — matches the prior
# inline `=~` guards exactly). Used to filter parsed `ip`/`hostname` output.
_looks_like_ipv4() {
    [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]
}

# Private (RFC1918) IPv4 check.
is_private_ipv4() {
    local ip="$1"
    local o1 o2 _o3 _o4

    if [[ ! $ip =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
        return 1
    fi

    IFS='.' read -r o1 o2 _o3 _o4 <<< "$ip"

    if [ "$o1" -eq 10 ]; then
        return 0
    elif [ "$o1" -eq 172 ] && [ "$o2" -ge 16 ] && [ "$o2" -le 31 ]; then
        return 0
    elif [ "$o1" -eq 192 ] && [ "$o2" -eq 168 ]; then
        return 0
    fi

    return 1
}

# Reject 127.0.0.0/8 + 169.254.0.0/16 — last-resort filter for cloud public-IPv4 pickup.
is_loopback_or_link_local_ipv4() {
    local ip="$1"
    local o1 o2 _o3 _o4

    if [[ ! $ip =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
        return 1
    fi

    IFS='.' read -r o1 o2 _o3 _o4 <<< "$ip"

    if [ "$o1" -eq 127 ]; then
        return 0
    elif [ "$o1" -eq 169 ] && [ "$o2" -eq 254 ]; then
        return 0
    fi

    return 1
}

# Split "$1" on whitespace into the array named "$2". Unlike `for w in $x`, never glob-expands.
_split_words() {
    local -n __words="$2"
    local IFS=$' \t\n'
    read -rd '' -a __words <<< "$1" || true
}

# First IPv4 from a whitespace-separated list.
extract_first_ipv4() {
    local token
    local -a tokens

    _split_words "$1" tokens
    for token in "${tokens[@]}"; do
        if [[ $token =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
            echo "$token"
            return 0
        fi
    done

    # Always return 0 — caller detects empty stdout. Non-zero would kill the script under `set -e`.
    echo ""
    return 0
}

# Valid IPv4 dotted-quad with octets 0-255 (accepts 0.0.0.0 and 127.0.0.1). 0 = ok, 1 = invalid.
validate_ipv4() {
    local ip="$1" p
    [[ "$ip" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || return 1
    local IFS=.
    for p in $ip; do
        if [ "$((10#$p))" -gt 255 ]; then
            return 1
        fi
    done
    return 0
}

# Valid TCP port 1-65535 (base-10, tolerates leading zeros). 0 = ok, 1 = invalid.
validate_port() {
    local p="$1"
    [[ "$p" =~ ^[0-9]+$ ]] || return 1
    local n=$((10#$p))
    [ "$n" -ge 1 ] && [ "$n" -le 65535 ]
}

# Prompt for a local IPv4. 0 = set, 1 = cancel (caller decides if fatal).
prompt_for_local_ipv4() {
    local -n __target_var="$1"
    local answer=""
    local ip=""

    while true; do
        if ! answer=$(tui_input "Local IPv4 Address" \
            "Enter the local IPv4 address to use:" ""); then
            return 1
        fi
        ip=$(extract_first_ipv4 "$answer")
        if [ -n "$ip" ]; then
            __target_var="$ip"
            return 0
        fi
        tui_msgbox "Local IPv4 Address" "Invalid IPv4 address. Please try again."
    done
}

# Primary IPv4 from local routing/interface info — no external queries.
get_primary_ipv4() {
    local primary_ip=""
    local route_output=""
    local host_output=""
    local addr_output=""
    local prev=""
    local token=""
    local -a tokens
    local line=""
    local candidate=""
    local iface=""
    local have_ip=no
    command -v ip >/dev/null 2>&1 && have_ip=yes

    # Ask the kernel for the source addr it'd use to reach TEST-NET-1 (RFC 5737, 192.0.2.0/24, reserved).
    # Pure routing lookup — no packet sent. Honours policy routing/VRFs.
    if [ "$have_ip" = yes ]; then
        route_output=$(ip -4 route get 192.0.2.1 2>/dev/null || true)
        if [ -n "$route_output" ]; then
            prev=""
            _split_words "$route_output" tokens
            for token in "${tokens[@]}"; do
                if [ "$prev" = "src" ]; then
                    candidate="$token"
                    if _looks_like_ipv4 "$candidate" && ! is_loopback_or_link_local_ipv4 "$candidate"; then
                        echo "$candidate"
                        return 0
                    fi
                fi
                prev="$token"
            done
        fi
    fi

    if [ "$have_ip" = yes ]; then
        route_output=$(ip -4 route show default 2>/dev/null || true)
        if [ -z "$route_output" ]; then
            route_output=$(ip route show default 2>/dev/null || true)
        fi
        if [ -n "$route_output" ]; then
            prev=""
            _split_words "$route_output" tokens
            for token in "${tokens[@]}"; do
                if [ "$prev" = "src" ]; then
                    candidate="$token"
                    if is_private_ipv4 "$candidate"; then
                        primary_ip="$candidate"
                        break
                    fi
                fi
                prev="$token"
            done
        fi
    fi

    # `hostname -I` carries no interface names, so it cannot skip bridges: only without `ip`.
    if [ -z "$primary_ip" ] && [ "$have_ip" = no ] && command -v hostname >/dev/null 2>&1; then
        host_output=$(hostname -I 2>/dev/null || true)
        if [ -n "$host_output" ]; then
            _split_words "$host_output" tokens
            for token in "${tokens[@]}"; do
                if _looks_like_ipv4 "$token" && is_private_ipv4 "$token"; then
                    primary_ip="$token"
                    break
                fi
            done
        fi
    fi

    if [ -z "$primary_ip" ] && [ "$have_ip" = yes ]; then
        addr_output=$(ip -4 addr show scope global 2>/dev/null || true)
        if [ -n "$addr_output" ]; then
            while IFS= read -r line; do
                case "$line" in
                    *inet\ *)
                        iface=${line##* }
                        line=${line#*inet }
                        candidate=${line%%/*}
                        if _looks_like_ipv4 "$candidate" && is_private_ipv4 "$candidate" && ! is_virtual_interface "$iface"; then
                            primary_ip="$candidate"
                            break
                        fi
                        ;;
                esac
            done <<< "$addr_output"
        fi
    fi

    # Fallback: no RFC1918 — accept any non-loopback/non-link-local (cloud public-only VMs).
    if [ -z "$primary_ip" ] && [ "$have_ip" = yes ]; then
        prev=""
        route_output=$(ip -4 route show default 2>/dev/null || true)
        if [ -z "$route_output" ]; then
            route_output=$(ip route show default 2>/dev/null || true)
        fi
        if [ -n "$route_output" ]; then
            _split_words "$route_output" tokens
            for token in "${tokens[@]}"; do
                if [ "$prev" = "src" ]; then
                    candidate="$token"
                    if _looks_like_ipv4 "$candidate" && ! is_loopback_or_link_local_ipv4 "$candidate"; then
                        primary_ip="$candidate"
                        break
                    fi
                fi
                prev="$token"
            done
        fi

        if [ -z "$primary_ip" ]; then
            addr_output=$(ip -4 addr show scope global 2>/dev/null || true)
            if [ -n "$addr_output" ]; then
                while IFS= read -r line; do
                    case "$line" in
                        *inet\ *)
                            iface=${line##* }
                            line=${line#*inet }
                            candidate=${line%%/*}
                            if _looks_like_ipv4 "$candidate" && ! is_loopback_or_link_local_ipv4 "$candidate" && ! is_virtual_interface "$iface"; then
                                primary_ip="$candidate"
                                break
                            fi
                            ;;
                    esac
                done <<< "$addr_output"
            fi
        fi
    fi

    if [ -z "$primary_ip" ] && [ "$have_ip" = no ] && command -v hostname >/dev/null 2>&1; then
        host_output=$(hostname -I 2>/dev/null || true)
        if [ -n "$host_output" ]; then
            _split_words "$host_output" tokens
            for token in "${tokens[@]}"; do
                if _looks_like_ipv4 "$token" && ! is_loopback_or_link_local_ipv4 "$token"; then
                    primary_ip="$token"
                    break
                fi
            done
        fi
    fi

    echo "$primary_ip"
}

# Container and virtual bridge interfaces: no client reaches the host through them, so get_primary_ipv4's
# fallbacks skip them.
is_virtual_interface() {
    case "$1" in
        docker*|br-*|veth*|virbr*|cni*|flannel*|cali*|vxlan*|podman*|lxdbr*|incusbr*|lxc*|kube-ipvs*|kube-bridge*|cilium_*|tunl*|weave*|nodelocaldns*|vmnet*|vboxnet*) return 0 ;;
    esac
    return 1
}

# Static note under the summary URLs: which address they use and what to do when it is the wrong one.
# Fresh first install only. Silent with --server-ip, after an upgrade, on a Docker reconfiguration and on the
# native "already installed, show status" screen (INSTALLED_VERSION is set only by check_existing_installation,
# which neither a fresh nor a resumed install reaches with a VERSION file). Call after resolve_display_server_ip.
print_server_ip_note() {
    [ -z "${SERVER_IP_INPUT:-}" ] || return 0
    [ "${UPGRADE_SCENARIO:-no}" != "yes" ] || return 0
    [ "${DOCKER_RECONFIGURATION:-no}" != "yes" ] || return 0
    [ -z "${INSTALLED_VERSION:-}" ] || return 0
    echo
    if [ -n "${RESOLVED_SERVER_IP:-}" ]; then
        echo "  ℹ️  These URLs use ${RESOLVED_SERVER_IP}. If clients reach this server through another address (NAT, several interfaces),"
        echo "     use that one, or rerun the installer with --server-ip <address>."
    else
        echo "  ℹ️  Replace your-server-ip with the address clients use to reach this server,"
        echo "     or rerun the installer with --server-ip <address>."
    fi
}

# Decide IP for post-install "Next steps" URLs. Never prompts. Precedence:
#   1. --server-ip (IPv4 address or host name)
#   2. Kernel primary IPv4 (empty → callers print a placeholder)
# Output in $RESOLVED_SERVER_IP.
resolve_display_server_ip() {
    RESOLVED_SERVER_IP=""

    local provided raw_input="${SERVER_IP_INPUT:-}"
    provided=$(extract_first_ipv4 "$raw_input")
    if [ -n "$provided" ]; then
        RESOLVED_SERVER_IP="$provided"
        return 0
    fi
    # Non-IPv4 input (e.g. FQDN) — accept after trim when it looks like a host name.
    if [ -n "$raw_input" ]; then
        local _trimmed="${raw_input#"${raw_input%%[![:space:]]*}"}"
        _trimmed="${_trimmed%"${_trimmed##*[![:space:]]}"}"
        if [[ $_trimmed =~ ^[A-Za-z0-9.-]{1,253}$ ]]; then
            RESOLVED_SERVER_IP="$_trimmed"
            return 0
        fi
        # The value stays out of the message: print_warning runs `echo -e`, which would act on escapes in it.
        print_warning "--server-ip is not a valid IPv4 address or host name (1-253 characters of A-Z a-z 0-9 . -); using auto-detection."
    fi

    RESOLVED_SERVER_IP=$(get_primary_ipv4)
    return 0
}

should_apply_redis_config() {
    if [ "$REDIS_INSTALL" = "yes" ] || [ -n "$REDIS_HOST_INPUT" ] || [ -n "$REDIS_PORT_INPUT" ] || [ -n "$REDIS_DATABASE_INPUT" ] || [ -n "$REDIS_USERNAME_INPUT" ] || [ -n "$REDIS_PASSWORD_INPUT" ] || [ -n "$REDIS_SSL_INPUT" ] || [ -n "$REDIS_SSL_VERIFY_INPUT" ]; then
        return 0
    fi
    return 1
}

apply_redis_config() {
    local config_file="$1"
    local redis_host="${REDIS_HOST_INPUT:-}"
    local redis_port="${REDIS_PORT_INPUT:-6379}"
    local redis_db="${REDIS_DATABASE_INPUT:-0}"

    if [ -z "$redis_host" ]; then
        redis_host="127.0.0.1"
    fi

    set_config_kv "$config_file" "USE_REDIS" "yes"
    set_config_kv "$config_file" "REDIS_HOST" "$redis_host"
    set_config_kv "$config_file" "REDIS_PORT" "$redis_port"
    set_config_kv "$config_file" "REDIS_DATABASE" "$redis_db"
    if [ -n "$REDIS_USERNAME_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_USERNAME" "$REDIS_USERNAME_INPUT"
    fi
    if [ -n "$REDIS_PASSWORD_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_PASSWORD" "$REDIS_PASSWORD_INPUT"
    fi
    if [ -n "$REDIS_SSL_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_SSL" "$REDIS_SSL_INPUT"
    fi
    if [ -n "$REDIS_SSL_VERIFY_INPUT" ]; then
        set_config_kv "$config_file" "REDIS_SSL_VERIFY" "$REDIS_SSL_VERIFY_INPUT"
    fi
}

should_apply_crowdsec_config() {
    if [ "$CROWDSEC_INSTALL" = "yes" ]; then
        return 0
    fi
    return 1
}

apply_crowdsec_config() {
    local config_file="$1"

    set_config_kv "$config_file" "USE_CROWDSEC" "yes"
    set_config_kv "$config_file" "CROWDSEC_API" "http://127.0.0.1:8080"
    if [ -n "$CROWDSEC_API_KEY" ]; then
        set_config_kv "$config_file" "CROWDSEC_API_KEY" "$CROWDSEC_API_KEY"
    fi
    if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
        set_config_kv "$config_file" "CROWDSEC_APPSEC_URL" "http://127.0.0.1:7422"
    fi
}

apply_optional_integrations() {
    local config_file="$1"
    local needs_reload_var="$2"
    # `_changes` must not collide with caller var: bash `local -n` resolves in current scope first,
    # so a `local needs_reload` here would shadow the caller's `needs_reload` (used by configure_full_config).
    local _changes=false

    if should_apply_redis_config; then
        print_status "Applying Redis configuration"
        apply_redis_config "$config_file"
        _changes=true
    fi

    if should_apply_crowdsec_config; then
        print_status "Applying CrowdSec configuration"
        apply_crowdsec_config "$config_file"
        _changes=true
    fi

    # Propagate change flag via nameref (`__aoi_target` unique to avoid local-scope collision).
    if [ -n "$needs_reload_var" ] && [ "$_changes" = true ]; then
        local -n __aoi_target="$needs_reload_var"
        __aoi_target=true
    fi
}

# Ensure manager installations expose the API and only whitelist the local host IP
configure_manager_api_defaults() {
    local config_file="/etc/bunkerweb/variables.env"
    local whitelist_ip
    local provided_ip

    provided_ip=$(extract_first_ipv4 "$MANAGER_IP_INPUT")

    if [ -n "$provided_ip" ]; then
        whitelist_ip="$provided_ip"
    else
        whitelist_ip=$(get_primary_ipv4)
    fi

    if [ -z "$whitelist_ip" ]; then
        if [ "$INTERACTIVE_MODE" = "yes" ]; then
            print_warning "Unable to detect a local network IP automatically."
            prompt_for_local_ipv4 whitelist_ip || {
                print_error "A local network IP is required for the manager API whitelist."
                exit 1
            }
            MANAGER_IP_INPUT="$whitelist_ip"
        else
            print_error "Unable to detect a local network IP. Provide it with --manager-ip <IP>."
            exit 1
        fi
    fi

    whitelist_ip="127.0.0.0/8 $whitelist_ip"
    whitelist_ip=$(printf '%s\n' "$whitelist_ip" | xargs)

    if [ -z "$provided_ip" ]; then
        MANAGER_IP_INPUT="$whitelist_ip"
    fi

    print_status "Applying manager API defaults (listen on 0.0.0.0, whitelist local IP $whitelist_ip)"

    # Template (no-op if file exists) + manager overrides via set_config_kv.
    write_default_variables_env_template "$config_file"

    set_config_kv "$config_file" "SERVER_NAME" ""
    if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
        set_config_kv "$config_file" "BUNKERWEB_INSTANCES" "$BUNKERWEB_INSTANCES_INPUT"
    else
        set_config_kv "$config_file" "BUNKERWEB_INSTANCES" ""
    fi
    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        set_config_kv "$config_file" "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
    fi
    set_config_kv "$config_file" "HTTP_PORT" "80"
    set_config_kv "$config_file" "HTTPS_PORT" "443"
    set_config_kv "$config_file" "API_LISTEN_IP" "0.0.0.0"
    set_config_kv "$config_file" "API_WHITELIST_IP" "$whitelist_ip"
    if [ -n "$API_LISTEN_HTTPS_INPUT" ] && [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        set_config_kv "$config_file" "API_LISTEN_HTTPS" "yes"
    fi
    # MULTISITE=yes whenever UI runs. Manager UI hardening: SERVICE_UI=no defers start
    # until admin/TLS provisioning; start_manager_ui re-enables. UI still runs → write yes here.
    if [ "${SERVICE_UI:-yes}" != "no" ] || [ "${MANAGER_UI_DEFERRED:-no}" = "yes" ]; then
        set_config_kv "$config_file" "MULTISITE" "yes"
    fi
    apply_optional_integrations "$config_file"

    # Deferred in main like the scheduler: started now that variables.env holds its settings, and before the
    # scheduler that calls it.
    if [ "$FULL_API_DEFERRED" = "yes" ]; then
        svc_restart_or_start bunkerweb-api
    fi

    print_status "Enabling and starting BunkerWeb Scheduler and Worker with configured settings..."
    run_cmd systemctl enable --now bunkerweb-scheduler
    # Peer of the scheduler: it executes every job the scheduler dispatches. Manager installs
    # always export SERVICE_SCHEDULER=no, so postinstall's enable leg is skipped and this is the
    # only place the worker gets enabled.
    run_cmd systemctl enable --now bunkerweb-worker bunkerweb-worker-heavy
    sleep 2
    systemctl status bunkerweb-scheduler --no-pager -l || print_warning "BunkerWeb Scheduler may not be running"
    systemctl status bunkerweb-worker --no-pager -l || print_warning "BunkerWeb Worker may not be running"
}

# Worker installations: whitelist manager/scheduler IPs.
configure_worker_api_whitelist() {
    local config_file="/etc/bunkerweb/variables.env"
    local whitelist_value

    if [ -z "$MANAGER_IP_INPUT" ]; then
        print_warning "Manager IP not provided; please whitelist it manually in $config_file."
        return
    fi

    whitelist_value="127.0.0.0/8 $MANAGER_IP_INPUT"
    whitelist_value=$(printf '%s\n' "$whitelist_value" | xargs)

    print_status "Applying worker API whitelist: $whitelist_value"

    ensure_config_file "$config_file"

    set_config_kv "$config_file" "API_LISTEN_IP" "0.0.0.0"
    set_config_kv "$config_file" "API_WHITELIST_IP" "$whitelist_value"

    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        print_status "Configuring custom DNS resolvers: $DNS_RESOLVERS_INPUT"
        set_config_kv "$config_file" "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
    fi

    if [ -n "$API_LISTEN_HTTPS_INPUT" ] && [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        print_status "Configuring internal API HTTPS communication"
        set_config_kv "$config_file" "API_LISTEN_HTTPS" "yes"
    fi

    print_status "Enabling and starting BunkerWeb with configured settings..."
    run_cmd systemctl enable --now bunkerweb
    sleep 2
    systemctl status bunkerweb --no-pager -l || print_warning "BunkerWeb may not be running"
}

# Full install: DNS resolvers, API HTTPS, multisite.
configure_full_config() {
    local config_file="/etc/bunkerweb/variables.env"
    local needs_reload=false

    # Idempotent template (preserves user edits on re-run).
    write_default_variables_env_template "$config_file"
    ensure_config_file "$config_file"

    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        print_status "Configuring custom DNS resolvers: $DNS_RESOLVERS_INPUT"
        set_config_kv "$config_file" "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
        needs_reload=true
    fi

    if [ -n "$API_LISTEN_HTTPS_INPUT" ] && [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
        print_status "Configuring internal API HTTPS communication"
        set_config_kv "$config_file" "API_LISTEN_HTTPS" "yes"
        needs_reload=true
    fi

    if [ "$ENABLE_WIZARD" = "yes" ] || [ "${SERVICE_UI:-yes}" != "no" ]; then
        set_config_kv "$config_file" "MULTISITE" "yes"
        needs_reload=true
    fi

    apply_optional_integrations "$config_file" "needs_reload"

    local has_api="no"
    if [ "$FULL_API_DEFERRED" = "yes" ] || [ "${SERVICE_API:-}" = "yes" ]; then has_api="yes"; fi

    # The scheduler and the UI dial 127.0.0.1:8888 unless API_URL says otherwise (--api-listen-ip/-port).
    local api_host="${API_LISTEN_ADDR_INPUT:-127.0.0.1}" api_port="${API_LISTEN_PORT_INPUT:-8888}"
    if [ "$api_host" = "0.0.0.0" ]; then api_host="127.0.0.1"; fi
    if [ "$has_api" = "yes" ] && [ "${api_host}:${api_port}" != "127.0.0.1:8888" ]; then
        set_config_kv "$config_file" "API_URL" "http://${api_host}:${api_port}"
        # A call to one of this host's addresses comes from that address.
        if [ "$api_host" != "127.0.0.1" ]; then
            set_config_kv /etc/bunkerweb/api.env "WHITELIST_IPS" "127.0.0.1 ${api_host}"
        fi
        needs_reload=true
    fi

    # main() deferred the start (database, Redis, DNS, ...): whatever was asked for, the stack starts here.
    if [ "$FULL_START_DEFERRED" = "yes" ]; then
        needs_reload=true
    fi

    # Restart-or-start: `enable --now` is a no-op when active, so post-postinst changes
    # (MULTISITE, DNS_RESOLVERS) wouldn't apply otherwise.
    # Order: scheduler before bunkerweb (scheduler renders templates first).
    if [ "$needs_reload" = true ]; then
        print_status "Enabling and (re)starting services with configured settings..."
        # The API first: the scheduler waits for it.
        if [ "$has_api" = "yes" ]; then
            svc_restart_or_start bunkerweb-api
        fi
        # Order: scheduler before bunkerweb (scheduler renders templates first).
        svc_restart_or_start bunkerweb-scheduler
        # Peer of the scheduler: it executes every job the scheduler dispatches. postinstall
        # enables it only when SERVICE_SCHEDULER != no, and every leg that lands here exported
        # SERVICE_SCHEDULER=no to defer the start — so without this call the worker stays
        # disabled and no background job (certbot, blocklists, backups) ever runs.
        svc_restart_or_start bunkerweb-worker
        svc_restart_or_start bunkerweb-worker-heavy
        svc_restart_or_start bunkerweb
        # postinstall starts the UI only for the wizard or SERVICE_UI=yes, and it reads its settings at start.
        if [ "${SERVICE_UI:-yes}" != "no" ]; then
            svc_restart_or_start bunkerweb-ui
        fi
    fi
}

# Hard-fail when the resolved NGINX version is not installable from the configured
# repositories. Installing a mismatched NGINX would silently break BunkerWeb's
# bundled dynamic modules, so refuse rather than degrade.
_nginx_version_unavailable() {
    print_error "NGINX $NGINX_VERSION (required by BunkerWeb $BUNKERWEB_VERSION) is not available in this distribution's package repositories."
    print_error "BunkerWeb $BUNKERWEB_VERSION is likely too old for $DISTRO_ID $DISTRO_VERSION, whose repo only ships a newer NGINX. Its bundled NGINX modules will not load against a mismatched NGINX."
    print_error "Fix: install a recent BunkerWeb version (omit --version for the bundled default $DEFAULT_BUNKERWEB_VERSION), or use the Docker deployment, which bundles the matching NGINX."
    exit 1
}

install_nginx_debian() {
    print_step "Installing NGINX on Debian/Ubuntu"

    run_cmd apt update
    run_cmd apt install -y curl gnupg2 ca-certificates lsb-release

    if [ "$DISTRO_ID" = "debian" ]; then
        run_cmd apt install -y debian-archive-keyring
    elif [ "$DISTRO_ID" = "ubuntu" ]; then
        run_cmd apt install -y ubuntu-keyring
    fi

    # NGINX repo: stage key to tempfile (no `pipefail`; `curl | gpg | tee` would silently produce
    # an empty keyring on failure → cryptic NO_PUBKEY error later).
    local _nkey_tmp
    _nkey_tmp=$(mktemp /tmp/bw-nginx-key.XXXXXX) || {
        print_error "Could not create tempfile for the NGINX signing key."
        exit 1
    }
    if ! curl --proto '=https' --tlsv1.2 --fail --silent --show-error \
              --connect-timeout 10 --max-time 30 -L \
              -o "$_nkey_tmp" https://nginx.org/keys/nginx_signing.key; then
        print_error "Failed to download NGINX signing key from https://nginx.org/keys/nginx_signing.key"
        rm -f "$_nkey_tmp"
        exit 1
    fi
    if ! gpg --dearmor < "$_nkey_tmp" > /usr/share/keyrings/nginx-archive-keyring.gpg; then
        print_error "Failed to dearmor the NGINX signing key (key may be malformed)."
        rm -f "$_nkey_tmp" /usr/share/keyrings/nginx-archive-keyring.gpg
        exit 1
    fi
    rm -f "$_nkey_tmp"
    chmod 644 /usr/share/keyrings/nginx-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] http://nginx.org/packages/$DISTRO_ID $DISTRO_CODENAME nginx" > /etc/apt/sources.list.d/nginx.list

    run_cmd apt update
    # Refuse to proceed if the exact pinned version isn't in the nginx.org pool
    # (very old versions get pruned) rather than letting apt error out cryptically.
    # madison columns are ' | '-separated, so anchor with surrounding spaces to
    # match the version field exactly (no substring collision, e.g. 1.28.0 vs 1.28.01).
    apt-cache madison nginx 2>/dev/null | grep -qF " $NGINX_VERSION " || _nginx_version_unavailable
    run_cmd apt install -y "nginx=$NGINX_VERSION"

    # Hold to prevent upgrades.
    run_cmd apt-mark hold nginx

    print_status "NGINX $NGINX_VERSION installed successfully"
}

install_nginx_fedora() {
    print_step "Installing NGINX on Fedora"

    run_cmd dnf install -y 'dnf-command(versionlock)'

    if ! dnf info "nginx-$NGINX_VERSION" >/dev/null 2>&1; then
        print_status "Enabling updates-testing repository"
        run_cmd dnf config-manager setopt updates-testing.enabled=1
        # Fedora repos carry only the current NGINX, so an older pin can be
        # genuinely absent even with updates-testing — refuse rather than guess.
        dnf info "nginx-$NGINX_VERSION" >/dev/null 2>&1 || _nginx_version_unavailable
    fi

    run_cmd dnf install -y "nginx-$NGINX_VERSION"
    run_cmd dnf versionlock add nginx

    print_status "NGINX $NGINX_VERSION installed successfully"
}

install_nginx_rhel() {
    print_step "Installing NGINX on RHEL"

    run_cmd dnf install -y 'dnf-command(versionlock)'

    cat > /etc/yum.repos.d/nginx.repo << EOF
[nginx-stable]
name=nginx stable repo
baseurl=https://nginx.org/packages/rhel/\$releasever/\$basearch/
gpgcheck=1
enabled=1
gpgkey=https://nginx.org/keys/nginx_signing.key
module_hotfixes=true

[nginx-mainline]
name=nginx mainline repo
baseurl=https://nginx.org/packages/mainline/rhel/\$releasever/\$basearch/
gpgcheck=1
enabled=0
gpgkey=https://nginx.org/keys/nginx_signing.key
module_hotfixes=true
EOF

    # Remove any distro/AppStream nginx and conflicting modules first: their RPMs are
    # pinned to the distro nginx version and block the nginx.org package install.
    # Also disable the modular stream so AppStream filtering can't re-block the install
    # (belt-and-suspenders alongside module_hotfixes=true in the repo above).
    dnf -y module disable nginx >/dev/null 2>&1 || true
    dnf remove -y nginx nginx-mod-stream nginx-mod-http-image-filter nginx-mod-http-perl nginx-mod-http-xslt-filter nginx-mod-mail 2>/dev/null || true

    # Refuse if the pinned version isn't resolvable from the nginx.org repo metadata.
    dnf info "nginx-$NGINX_VERSION" >/dev/null 2>&1 || _nginx_version_unavailable
    run_cmd dnf install -y "nginx-$NGINX_VERSION"
    run_cmd dnf versionlock add nginx

    print_status "NGINX $NGINX_VERSION installed successfully"
}

# Rolling channels are Docker tags; the package repository only carries versions.
_require_versioned_package() {
    case "${BUNKERWEB_VERSION#v}" in
        dev|testing|*-dev|*-testing|*_dev|*_testing)
            print_error "Floating package versions are no longer published. Choose a published version or use the Docker testing tag (--docker --image-tag testing)."
            exit 1
            ;;
    esac
}

# Download and run the package repository setup script ($1 = deb|rpm) as root.
# A fixed /tmp path lets a local user pre-create or swap it, so the script lives in a
# private mktemp -d (0700) directory. A subshell keeps its traps from replacing the
# installer's own EXIT/signal handlers; the directory is removed on success, failure
# and interrupt.
install_bunkerweb_repository() (
    local repo_tmp
    repo_tmp=$(mktemp -d /tmp/bunkerweb-repo.XXXXXX) || {
        print_error "Could not create a private directory for the BunkerWeb repository setup."
        exit 1
    }
    trap 'rm -rf -- "$repo_tmp"' EXIT
    trap 'exit 1' HUP INT TERM

    # TLS-pin + bounded timeouts (no hang on stalled CDN).
    run_cmd curl --proto '=https' --tlsv1.2 --fail --silent --show-error \
                 --connect-timeout 10 --max-time 60 -L \
                 "https://repo.bunkerweb.io/install/script.$1.sh" -o "$repo_tmp/install.sh"
    run_cmd bash "$repo_tmp/install.sh"
)

install_bunkerweb_debian() {
    _require_versioned_package
    print_step "Installing BunkerWeb on Debian/Ubuntu"

    if [ "$ENABLE_WIZARD" = "no" ]; then
        export UI_WIZARD=no
    fi

    install_bunkerweb_repository deb

    run_cmd apt update
    run_cmd apt install -y --allow-downgrades "bunkerweb=$BUNKERWEB_VERSION"

    run_cmd apt-mark hold bunkerweb

    print_status "BunkerWeb $BUNKERWEB_VERSION installed successfully"
}

install_bunkerweb_rpm() {
    _require_versioned_package
    print_step "Installing BunkerWeb on $DISTRO_ID"

    # Offer EPEL on RHEL-family distros before installing BunkerWeb.
    if is_rhel_family && ! rpm -q epel-release >/dev/null 2>&1; then
        if [ "$INSTALL_EPEL" = "yes" ]; then
            print_step "Installing EPEL repository (epel-release)"
            run_cmd dnf install -y epel-release
        elif [ "$INSTALL_EPEL" = "no" ]; then
            print_warning "EPEL repository not installed; continuing without epel-release."
        elif [ "$INTERACTIVE_MODE" = "yes" ]; then
            print_warning "EPEL repository is not installed."
            if tui_yesno "EPEL Repository" \
                "The EPEL repository is not installed. Install epel-release now?" "no"; then
                INSTALL_EPEL="yes"
                print_step "Installing EPEL repository (epel-release)"
                run_cmd dnf install -y epel-release
            else
                INSTALL_EPEL="no"
            fi
        else
            INSTALL_EPEL="no"
            print_warning "EPEL repository not installed; skipping epel-release in non-interactive mode."
        fi
    fi

    if [ "$ENABLE_WIZARD" = "no" ]; then
        export UI_WIZARD=no
    fi

    install_bunkerweb_repository rpm

    run_cmd dnf makecache
    run_cmd dnf install -y "bunkerweb-$BUNKERWEB_VERSION"
    run_cmd dnf versionlock add bunkerweb

    print_status "BunkerWeb $BUNKERWEB_VERSION installed successfully"
}

install_crowdsec() {
    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}CrowdSec Security Engine Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing CrowdSec security engine"

    # Check for the gpg binary (provided by the gnupg/gnupg2 package depending on distro);
    # `command -v gnupg2` never resolves since gnupg2 is a package name, not an executable.
    for dep in curl gpg; do
        if ! command -v "$dep" >/dev/null 2>&1; then
            print_status "Installing missing dependency: $dep"
            case "$DISTRO_ID" in
                "debian"|"ubuntu")
                    dep_pkg="$dep"; [ "$dep" = "gpg" ] && dep_pkg="gnupg"
                    run_cmd apt update
                    run_cmd apt install -y "$dep_pkg"
                    ;;
                "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
                    dep_pkg="$dep"; [ "$dep" = "gpg" ] && dep_pkg="gnupg2"
                    run_cmd dnf install -y "$dep_pkg"
                    ;;
                *)
                    print_warning "Automatic install not supported on $DISTRO_ID"
                    ;;
            esac
        fi
    done

    # ca-certificates has no binary, so probe the package, not `command -v`.
    case "$DISTRO_ID" in
        "debian"|"ubuntu") dpkg -s ca-certificates >/dev/null 2>&1 || { run_cmd apt update; run_cmd apt install -y ca-certificates; } ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos") rpm -q ca-certificates >/dev/null 2>&1 || run_cmd dnf install -y ca-certificates ;;
    esac

    echo -e "${YELLOW}--- Step 1: Add CrowdSec repository and install engine ---${NC}"
    print_step "Adding CrowdSec repository and installing engine"
    # Tempfile + exec (not `curl … | sh`): pipefail isn't set so --fail errors wouldn't propagate,
    # and an HTML 4xx/5xx body would otherwise execute as shell.
    local _csc_install
    _csc_install=$(mktemp /tmp/bw-crowdsec-install.XXXXXX) || {
        print_error "Could not create tempfile for CrowdSec install script."
        return 1
    }
    if ! curl --proto '=https' --tlsv1.2 --fail --silent --show-error \
              --connect-timeout 10 --max-time 60 -L \
              -o "$_csc_install" https://install.crowdsec.net; then
        print_error "Failed to download CrowdSec install script from https://install.crowdsec.net"
        rm -f "$_csc_install"
        return 1
    fi
    run_cmd sh "$_csc_install"
    rm -f "$_csc_install"
    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            # Stop Ubuntu Pro/ESM from shadowing the upstream CrowdSec engine: the ESM
            # build is outdated and its hub index lacks the bunkerity/bunkerweb collection.
            cat > /etc/apt/preferences.d/99-bunkerweb-crowdsec.pref <<'EOF'
# Exclude the outdated Ubuntu Pro/ESM crowdsec build (esm.ubuntu.com) so apt
# resolves the upstream CrowdSec repository instead. The ESM engine ships an
# outdated hub index that does not know the bunkerity/bunkerweb collection.
# Kept in place so future 'apt upgrade crowdsec'/unattended-upgrades stay upstream.
Package: crowdsec*
Pin: origin "esm.ubuntu.com"
Pin-Priority: -1
EOF
            chmod 644 /etc/apt/preferences.d/99-bunkerweb-crowdsec.pref
            run_cmd apt install -y crowdsec
            # Record which engine/origin apt selected (helps diagnose repo-priority issues).
            print_status "Resolved CrowdSec package candidate:"
            apt-cache policy crowdsec 2>/dev/null | sed 's/^/  /' || true
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            run_cmd dnf install -y crowdsec
            ;;
        *)
            print_error "Unsupported distribution: $DISTRO_ID"
            return
            ;;
    esac
    print_status "CrowdSec engine installed"

    echo -e "${YELLOW}--- Step 2: Configure log acquisition for BunkerWeb ---${NC}"
    print_step "Configuring CrowdSec to parse BunkerWeb logs"
    # Use acquis.d/bunkerweb.yaml (idempotent overwrite) rather than appending to acquis.yaml.
    # CrowdSec auto-loads every *.yaml under acquis.d.
    ACQ_DIR="/etc/crowdsec/acquis.d"
    ACQ_FILE="${ACQ_DIR}/bunkerweb.yaml"
    ACQ_CONTENT="filenames:
  - /var/log/bunkerweb/access.log
  - /var/log/bunkerweb/error.log
  - /var/log/bunkerweb/modsec_audit.log
labels:
  type: bunkerweb
"
    mkdir -p "$ACQ_DIR"
    echo "$ACQ_CONTENT" > "$ACQ_FILE"
    print_status "Wrote BunkerWeb acquisition config to: $ACQ_FILE"
    # Comment out legacy stanzas in shared acquis.yaml (kept, not deleted — recoverable from backup).
    local _legacy="/etc/crowdsec/acquis.yaml"
    if [ -f "$_legacy" ] && grep -q '/var/log/bunkerweb/' "$_legacy"; then
        cp "$_legacy" "${_legacy}.bw-install.bak"
        print_status "Legacy bunkerweb stanza detected in $_legacy; a backup was saved to ${_legacy}.bw-install.bak"
        print_warning "Edit $_legacy and remove the bunkerweb block — it is now superseded by $ACQ_FILE."
    fi

    echo -e "${YELLOW}--- Step 3: Update hub and install core collections/parsers ---${NC}"
    print_step "Updating hub and installing detection collections/parsers"
    cscli hub update
    if ! cscli collections install bunkerity/bunkerweb; then
        print_error "Failed to install the 'bunkerity/bunkerweb' CrowdSec collection."
        print_error "The installed CrowdSec engine is too old to know this collection."
        if [ "$DISTRO_FAMILY" = "debian" ] && apt-cache policy crowdsec 2>/dev/null | grep -q 'esm\.ubuntu\.com'; then
            print_error "The engine was installed from Ubuntu Pro/ESM (esm.ubuntu.com), which ships an outdated build."
        fi
        print_warning "To fix it:"
        print_warning "  1. Remove the current engine:  sudo apt remove --purge crowdsec"
        print_warning "  2. Make the upstream CrowdSec repo win over ESM (disable Ubuntu Pro/ESM"
        print_warning "     during install, or keep the apt pin this installer wrote)."
        print_warning "  3. Reinstall:                  sudo apt update && sudo apt install crowdsec"
        print_warning "  4. Re-sync and install:        sudo cscli hub update \\"
        print_warning "                                 && sudo cscli collections install bunkerity/bunkerweb"
        return 1
    fi
    cscli parsers install crowdsecurity/geoip-enrich

    # AppSec installation if chosen
    if [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ]; then
        echo -e "${YELLOW}--- Step 4: Install and configure CrowdSec AppSec Component ---${NC}"
        print_step "Installing and configuring CrowdSec AppSec Component"
        APPSEC_ACQ_FILE="/etc/crowdsec/acquis.d/appsec.yaml"
        APPSEC_ACQ_CONTENT="appsec_config: crowdsecurity/appsec-default
labels:
  type: appsec
listen_addr: 127.0.0.1:7422
source: appsec
"
        mkdir -p /etc/crowdsec/acquis.d
        echo "$APPSEC_ACQ_CONTENT" > "$APPSEC_ACQ_FILE"
        print_status "Created AppSec acquisition file: $APPSEC_ACQ_FILE"
        cscli collections install crowdsecurity/appsec-virtual-patching
        cscli collections install crowdsecurity/appsec-generic-rules
        print_status "Installed AppSec collections"
    fi

    echo -e "${YELLOW}--- Step 5: Register BunkerWeb bouncer(s) and retrieve API key ---${NC}"
    print_step "Registering BunkerWeb bouncer with CrowdSec"
    local _csc_err
    # Explicit template for portability.
    _csc_err=$(mktemp /tmp/bw-cscli-err.XXXXXX) || {
        print_warning "Could not create tempfile for cscli stderr capture; continuing without it."
        _csc_err=""
    }
    if [ -n "$_csc_err" ]; then
        BOUNCER_KEY=$(cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6 --output raw 2>"$_csc_err") || true
    else
        BOUNCER_KEY=$(cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6 --output raw 2>/dev/null) || true
    fi
    if [ -z "$BOUNCER_KEY" ]; then
        print_warning "Failed to register bouncer with CrowdSec."
        [ -s "$_csc_err" ] && sed 's/^/  cscli: /' "$_csc_err"
        print_warning "Register it manually after install: cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6"
    else
        print_status "Bouncer registered successfully"
    fi
    rm -f "$_csc_err"

    if [ -n "$BOUNCER_KEY" ]; then
        CROWDSEC_API_KEY="$BOUNCER_KEY"
    fi

    echo
    echo -e "${GREEN}CrowdSec installed successfully${NC}"
    echo "See BunkerWeb docs for more: https://docs.bunkerweb.io/latest/features/#crowdsec"
    echo -e "${BLUE}========================================${NC}"
}

# Try installing the chosen Redis-compatible package; fall back to redis if valkey is missing.
# Sets REDIS_FLAVOR (resolved to "redis" or "valkey") on the way out.
_install_redis_package() {
    local desired="${REDIS_FLAVOR:-redis}"
    local installed=""

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            run_cmd apt update
            if [ "$desired" = "valkey" ]; then
                if apt-cache show valkey-server >/dev/null 2>&1; then
                    if apt install -y valkey-server; then
                        installed="valkey-server"
                    fi
                fi
                if [ -z "$installed" ]; then
                    print_warning "Valkey not available in your apt repos — falling back to redis-server."
                    REDIS_FLAVOR="redis"
                    run_cmd apt install -y redis-server
                fi
            else
                run_cmd apt install -y redis-server
            fi
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            if [ "$desired" = "valkey" ]; then
                if dnf info valkey >/dev/null 2>&1; then
                    if dnf install -y valkey; then
                        installed="valkey"
                    fi
                fi
                if [ -z "$installed" ]; then
                    print_warning "Valkey not available in your dnf repos — falling back to redis."
                    REDIS_FLAVOR="redis"
                    run_cmd dnf install -y redis
                fi
            else
                run_cmd dnf install -y redis
            fi
            ;;
        *)
            print_error "Unsupported distribution: $DISTRO_ID"
            return 1
            ;;
    esac

    return 0
}

# Path to redis/valkey config file (empty if not found).
_locate_redis_conf() {
    local flavor="${REDIS_FLAVOR:-redis}"
    local candidates=()

    if [ "$flavor" = "valkey" ]; then
        candidates=(
            /etc/valkey/valkey.conf
            /usr/local/etc/valkey/valkey.conf
            /etc/redis/redis.conf
            /etc/redis.conf
            /usr/local/etc/redis.conf
        )
    else
        candidates=(
            /etc/redis/redis.conf
            /etc/redis.conf
            /usr/local/etc/redis.conf
            /etc/valkey/valkey.conf
        )
    fi

    for path in "${candidates[@]}"; do
        if [ -f "$path" ]; then
            echo "$path"
            return 0
        fi
    done

    echo ""
    return 1
}

# systemd unit name for the installed flavor.
_locate_redis_service() {
    local flavor="${REDIS_FLAVOR:-redis}"
    local order=()

    if [ "$flavor" = "valkey" ]; then
        order=(valkey-server valkey redis-server redis)
    else
        order=(redis-server redis valkey-server valkey)
    fi

    for candidate in "${order[@]}"; do
        if systemctl list-unit-files --type=service --all 2>/dev/null | grep -q "^${candidate}\.service"; then
            echo "$candidate"
            return 0
        fi
    done

    echo ""
    return 1
}

# Idempotent directive rewrite (replace all matches case-insensitive, else append).
_redis_conf_set() {
    local conf="$1"
    local directive="$2"
    local value="$3"
    local tmp

    if [ ! -f "$conf" ]; then
        return 1
    fi

    # Register-on-create (0600); explicit template for portability.
    tmp=$(_bw_mk_secret_tmpfile /tmp/bw-redis-conf.XXXXXX) || return 1
    # Strip every existing matching line (commented or not).
    awk -v d="$directive" 'BEGIN{IGNORECASE=1} {
        line=$0
        sub(/^[ \t]+/, "", line)
        sub(/^#+[ \t]*/, "", line)
        n=length(d)
        if (tolower(substr(line,1,n)) == tolower(d) && substr(line,n+1,1) ~ /[ \t]/) next
        print
    }' "$conf" > "$tmp"
    printf '%s %s\n' "$directive" "$value" >> "$tmp"
    cat "$tmp" > "$conf"
    _bw_shred "$tmp"
}

install_redis() {
    local label conf service redis_started="no"
    label="${REDIS_FLAVOR:-redis}"

    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}${label^} Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing ${label}"

    if ! _install_redis_package; then
        return
    fi

    label="${REDIS_FLAVOR:-redis}"

    # Refresh systemd's unit view BEFORE locating the unit — the dpkg
    # postinst may have failed to reach systemd (deb-systemd-invoke
    # "Could not execute systemctl"), leaving the just-installed unit
    # unregistered. Must run before _locate_redis_service, not inside
    # start_optional_service (which is skipped when the locator fails).
    systemctl daemon-reload 2>/dev/null || true
    service=$(_locate_redis_service || true)
    if [ -n "$service" ]; then
        # Optional daemon — a start failure must not abort the install.
        if start_optional_service "$service" "${label^}"; then
            redis_started="yes"
            print_status "${label^} service enabled and started ($service)"
        fi
    else
        print_warning "${label^} service name not found; start it manually if needed."
    fi

    # Apply bind / requirepass / protected-mode from user choices.
    conf=$(_locate_redis_conf || true)
    if [ -z "$conf" ]; then
        print_warning "Could not locate the ${label} config file; bind/password configuration skipped."
    else
        local bind_addr password_set=""
        bind_addr="${REDIS_BIND_INPUT:-127.0.0.1}"

        # Auto-gen password if user opted in and bind ≠ loopback.
        # Non-interactive fallback only — the interactive prompt sets
        # REDIS_REQUIREPASS_LOCAL itself (and its own REDIS_PASSWORD_GENERATED).
        if [ "$bind_addr" != "127.0.0.1" ] && [ -z "$REDIS_REQUIREPASS_LOCAL" ] && [ "$REDIS_AUTOPASS" = "yes" ]; then
            REDIS_REQUIREPASS_LOCAL=$(generate_secret 32) || secret_generation_failed
            REDIS_PASSWORD_GENERATED="$REDIS_REQUIREPASS_LOCAL"
        fi

        _redis_conf_set "$conf" "bind" "$bind_addr"

        if [ -n "$REDIS_REQUIREPASS_LOCAL" ]; then
            _redis_conf_set "$conf" "requirepass" "$REDIS_REQUIREPASS_LOCAL"
            _redis_conf_set "$conf" "protected-mode" "no"
            password_set="yes"
        fi

        # Memory cap + eviction. "0" = keep distro defaults, skip writes.
        local memory_summary=""
        if [ -n "$REDIS_MAXMEMORY_MB" ] && [ "$REDIS_MAXMEMORY_MB" != "0" ]; then
            _redis_conf_set "$conf" "maxmemory" "${REDIS_MAXMEMORY_MB}mb"
            _redis_conf_set "$conf" "maxmemory-policy" "${REDIS_MAXMEMORY_POLICY:-volatile-lru}"
            memory_summary=" maxmemory=${REDIS_MAXMEMORY_MB}mb policy=${REDIS_MAXMEMORY_POLICY:-volatile-lru}"
        fi

        chmod 640 "$conf" 2>/dev/null || true
        print_status "Configured ${label} bind=${bind_addr}${password_set:+ (REQUIREPASS set)}${memory_summary} in ${conf}"

        # Restart to pick up new bind/password.
        if [ -n "$service" ]; then
            echo -e "${BLUE}[CMD]${NC} systemctl restart $service"
            if systemctl restart "$service"; then
                redis_started="yes"
            else
                redis_started="no"
                print_warning "${label^} service ($service) failed to restart after configuration."
                _dump_service_diagnostics "$service"
            fi
        fi
    fi

    # BunkerWeb client target: 0.0.0.0 bind → manager's primary IPv4; else bind addr.
    if [ -z "$REDIS_HOST_INPUT" ]; then
        if [ "${REDIS_BIND_INPUT:-127.0.0.1}" = "0.0.0.0" ]; then
            local primary_ip
            primary_ip=$(get_primary_ipv4)
            REDIS_HOST_INPUT="${primary_ip:-127.0.0.1}"
        else
            REDIS_HOST_INPUT="${REDIS_BIND_INPUT:-127.0.0.1}"
        fi
    fi

    # Push auto-gen password into BunkerWeb client config.
    if [ -n "$REDIS_REQUIREPASS_LOCAL" ] && [ -z "$REDIS_PASSWORD_INPUT" ]; then
        REDIS_PASSWORD_INPUT="$REDIS_REQUIREPASS_LOCAL"
    fi

    echo
    if [ "$redis_started" = "yes" ]; then
        echo -e "${GREEN}${label^} installed and configured successfully${NC}"
        echo "Used by BunkerWeb to persist metrics and bans across restarts and to sync state between workers."
        echo "See BunkerWeb docs for more: https://docs.bunkerweb.io/latest/features/#redis"
    else
        # Optional daemon down — install continues. BunkerWeb still runs without
        # Redis (in-memory only); USE_REDIS=yes points at a server not yet up.
        print_warning "${label^} is installed and configured but the local server is NOT running."
        print_warning "BunkerWeb is set to use it (USE_REDIS=yes), but until it is started:"
        print_warning "  - bans and rate-limit counters are NOT shared between workers/instances"
        print_warning "  - that state is lost on every reload/restart (no HA persistence)"
        print_warning "Start it manually to close this gap:"
        if [ -n "$service" ]; then
            print_warning "  systemctl status $service    # see why it failed"
            print_warning "  journalctl -xeu $service     # full error log"
            print_warning "  systemctl start $service     # start once fixed"
        else
            print_warning "  check the local ${label} service status and start it manually"
        fi
    fi
    echo -e "${BLUE}========================================${NC}"
}

# ---------------------------------------------------------------------------
# Celery job broker — a dedicated Redis/Valkey instance, kept apart from the WAF
# datastore that install_redis() configures.
#
# The two roles need contradictory settings and `maxmemory-policy` is per-server,
# never per-database:
#   • broker    — holds the correctness leases (bw:job_attempt:*, bw:reload_pending,
#                 bw:push_configs_inflight). Those are TTL'd keys, so `volatile-lru`
#                 is free to evict them mid-flight → the broker must be `noeviction`.
#   • datastore — capped and evicting on purpose, so transient WAF counters make room
#                 instead of writes being refused → `volatile-lru`.
# Sharing one server also meant the datastore's `requirepass` silently broke Celery:
# bunkerweb-worker.sh and bunkerweb-api.sh fall back to an unauthenticated
# redis://127.0.0.1:6379/0, so a password-protected shared Redis answered NOAUTH and
# every background job (certbot, blocklists, backups) stopped running.
#
# Same split every shipped compose stack already uses — a separate `bw-jobs-broker`
# on database 0; see misc/integrations/docker.mariadb.yml.
# ---------------------------------------------------------------------------
BROKER_CONF="/etc/bunkerweb/broker.conf"
BROKER_UNIT="/etc/systemd/system/bunkerweb-broker.service"
BROKER_DEFAULT_PORT=6380

# --no-api on a host that runs a scheduler: nothing here works until it is pointed at an API elsewhere.
_warn_no_local_api() {
    case "${INSTALL_TYPE:-full}" in
        full|manager|scheduler) ;;
        *) return 0 ;;
    esac
    if [ "${SERVICE_API:-}" != "no" ] || [ "$FULL_API_DEFERRED" = "yes" ]; then return 0; fi
    print_warning "--no-api: the scheduler and the web UI of this host need the API of another host. Set API_URL and API_TOKEN in /etc/bunkerweb/variables.env to that API and its token, then restart bunkerweb-scheduler and bunkerweb-ui."
}

# Topologies that run a local Celery worker. NOTE: INSTALL_TYPE=worker is a BunkerWeb
# data-plane node (nginx only, no scheduler) — it is NOT a Celery worker.
_broker_is_wanted() {
    case "${INSTALL_TYPE:-full}" in
        full|manager|scheduler) return 0 ;;
        *) return 1 ;;
    esac
}

# First free TCP port at or after $1. Without `ss` we keep the default and let a bind
# clash surface loudly through _dump_service_diagnostics — a *silent* broker failure is
# the exact mode this function exists to remove.
_broker_free_port() {
    local port="${1:-$BROKER_DEFAULT_PORT}"
    local limit=$((port + 20))

    command -v ss >/dev/null 2>&1 || { echo "$port"; return 0; }

    while [ "$port" -lt "$limit" ]; do
        if ! ss -lnt 2>/dev/null | grep -qE ":${port}([[:space:]]|\$)"; then
            echo "$port"
            return 0
        fi
        port=$((port + 1))
    done

    echo "$BROKER_DEFAULT_PORT"
}

ensure_job_broker() {
    local port="" pw="" target=/etc/bunkerweb/variables.env

    _broker_is_wanted || return 0
    [ "$BROKER_INSTALL" = "no" ] && return 0

    write_default_variables_env_template "$target"
    ensure_config_file "$target"

    # --broker-url: point the components at an existing broker, provision nothing.
    if [ -n "$BROKER_URL_INPUT" ]; then
        set_config_kv "$target" "CELERY_BROKER_URL" "$BROKER_URL_INPUT"
        print_status "Job broker: using the supplied URL (no local broker provisioned)"
        return 0
    fi

    # Idempotent: reuse the existing credential/port instead of rotating them, so a
    # re-run or a resumed install never orphans an already-running broker.
    if [ -f "$BROKER_CONF" ]; then
        pw=$(awk '/^requirepass /{print $2; exit}' "$BROKER_CONF" 2>/dev/null || true)
        port=$(awk '/^port /{print $2; exit}' "$BROKER_CONF" 2>/dev/null || true)
    fi
    # generate_secret is alnum-only, hence URL-safe by construction — that is why the
    # URL below needs no encoder. An operator-supplied password would: validate_redis_password()
    # rejects quotes/backslash/'#' but NOT the URL delimiters @ : / % ?
    [ -n "$pw" ] || { pw=$(generate_secret 32) || secret_generation_failed; }
    [ -n "$port" ] || port=$(_broker_free_port "$BROKER_DEFAULT_PORT")

    ensure_config_file "$BROKER_CONF"
    _redis_conf_set "$BROKER_CONF" "bind" "127.0.0.1"
    _redis_conf_set "$BROKER_CONF" "port" "$port"
    _redis_conf_set "$BROKER_CONF" "requirepass" "$pw"
    # Queues live in memory only: no RDB, no AOF, nothing on disk to protect or restore.
    _redis_conf_set "$BROKER_CONF" "save" '""'
    _redis_conf_set "$BROKER_CONF" "appendonly" "no"
    _redis_conf_set "$BROKER_CONF" "maxmemory" "256mb"
    _redis_conf_set "$BROKER_CONF" "maxmemory-policy" "noeviction"
    _redis_conf_set "$BROKER_CONF" "daemonize" "no"
    _redis_conf_set "$BROKER_CONF" "dir" "/var/lib/bunkerweb"
    _redis_conf_set "$BROKER_CONF" "logfile" '""'
    chown root:nginx "$BROKER_CONF" 2>/dev/null || true
    chmod 640 "$BROKER_CONF" 2>/dev/null || true

    # The unit is world-readable (0644), so the password must live only in the conf —
    # `--requirepass` on ExecStart would expose it via `ps` to every local user.
    # The binary is resolved at start time, not now: on a REDIS_INSTALL=no install the
    # redis-server/valkey package only arrives with the BunkerWeb package, one phase later.
    cat > "$BROKER_UNIT" <<'EOF'
[Unit]
Description=BunkerWeb job broker (Celery)
Documentation=https://docs.bunkerweb.io
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=nginx
Group=nginx
ExecStart=/bin/sh -c 'exec "$(command -v redis-server || command -v valkey-server)" /etc/bunkerweb/broker.conf'
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    chmod 644 "$BROKER_UNIT" 2>/dev/null || true
    systemctl daemon-reload 2>/dev/null || true

    # SELinux: redis execs into redis_t, which may bind only redis_port_t (6379).
    if [ "$port" != "6379" ] && command -v semanage >/dev/null 2>&1; then
        semanage port -a -t redis_port_t -p tcp "$port" >/dev/null 2>&1 || \
            semanage port -m -t redis_port_t -p tcp "$port" >/dev/null 2>&1 || \
            print_warning "Could not label TCP $port as redis_port_t; if SELinux is enforcing, run: semanage port -a -t redis_port_t -p tcp $port"
    fi

    # Never through run_cmd: it echoes the command, and this one carries the password.
    set_config_kv "$target" "CELERY_BROKER_URL" "redis://:${pw}@127.0.0.1:${port}/0"

    if command -v redis-server >/dev/null 2>&1 || command -v valkey-server >/dev/null 2>&1; then
        start_optional_service bunkerweb-broker "Job broker" || true
    else
        print_status "Job broker unit written; it starts with the BunkerWeb package."
    fi

    print_status "Job broker: 127.0.0.1:${port} (dedicated, noeviction, password set)"
}

# Write DATABASE_URI once to variables.env — scheduler/UI/API all source it before their own env files.
apply_db_config() {
    local dsn="$1"
    local target

    if [ -z "$dsn" ]; then
        return
    fi

    target=/etc/bunkerweb/variables.env
    write_default_variables_env_template "$target"
    set_config_kv "$target" "DATABASE_URI" "$dsn"
}

# Write UI_HOST + MULTISITE to variables.env — required by default-server-http/ui.conf
# (`{%- if UI_HOST != "" %}` gate); without UI_HOST the wizard/login pages are unreachable.
# MULTISITE=yes must accompany it: postinstall.sh:189 only writes wizard defaults
# when variables.env is missing/IS_LOADING=yes, and we pre-create the file.
# Scheme: http (gunicorn default); https when UI_SELFSIGNED_INPUT=yes.
apply_ui_host_config() {
    local target=/etc/bunkerweb/variables.env
    write_default_variables_env_template "$target"
    set_config_kv "$target" "MULTISITE" "yes"

    if [ "${UI_REVERSE_PROXY_INPUT:-yes}" = "no" ]; then
        # Direct exposure: the UI listens on its own port and is NOT reverse-proxied by
        # BunkerWeb. Leave UI_HOST empty so default-server-http/ui.conf does not proxy it.
        local ui_env=/etc/bunkerweb/ui.env
        write_default_ui_env_template "$ui_env"
        # Direct listener bind: explicit --ui-listen-ip, else the detected primary IPv4,
        # else 0.0.0.0 as a last resort. (Behind mode leaves it on loopback for proxying.)
        local _ui_bind="$UI_LISTEN_ADDR_INPUT"
        if [ -z "$_ui_bind" ]; then _ui_bind=$(get_primary_ipv4); fi
        if [ -z "$_ui_bind" ]; then _ui_bind="0.0.0.0"; fi
        set_config_kv "$ui_env" "LISTEN_ADDR" "$_ui_bind"
        UI_LISTEN_ADDR_INPUT="$_ui_bind"
        if [ -n "$UI_LISTEN_PORT_INPUT" ]; then set_config_kv "$ui_env" "LISTEN_PORT" "$UI_LISTEN_PORT_INPUT"; fi
        # Exposed outside the WAF → default to HTTPS on the listener unless opted out.
        if [ -z "$UI_SELFSIGNED_INPUT" ]; then UI_SELFSIGNED_INPUT="yes"; fi
        if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
            setup_ui_selfsigned_tls
        fi
        print_warning "Web UI is exposed directly on port 7000 (not behind BunkerWeb)."
        print_warning "Restrict that port with a firewall to trusted networks."
    else
        # Behind BunkerWeb (default): reverse-proxied via the WAF listener.
        local scheme="http"
        if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then scheme="https"; fi
        set_config_kv "$target" "UI_HOST" "${scheme}://127.0.0.1:7000"
    fi
}

# SQLAlchemy DSN for the external engine. Output matches DB_STRING_RX at src/common/db/Database.py:111.
build_external_db_dsn() {
    local engine="${DB_EXTERNAL_ENGINE:-mariadb}"
    local host="${DB_HOST_INPUT:-127.0.0.1}"
    local port="${DB_PORT_INPUT:-$(default_db_port "$engine")}"

    # Validate required fields up front so the operator sees the real reason
    # before we attempt to URL-encode anything.
    if [ -z "$DB_USER_INPUT" ]; then
        print_error "External DB user is empty (set --db-user or DB_USER_INPUT)."
        return 1
    fi
    if [ -z "$DB_PASSWORD_INPUT" ]; then
        print_error "External DB password is empty (set --db-password or DB_PASSWORD_INPUT)."
        return 1
    fi
    if [ -z "$DB_NAME_INPUT" ]; then
        print_error "External DB name is empty (set --db-name or DB_NAME_INPUT)."
        return 1
    fi
    if [ -z "$host" ]; then
        print_error "External DB host is empty (set --db-host or DB_HOST_INPUT)."
        return 1
    fi
    if [ -z "$port" ]; then
        print_error "External DB port is empty and no default known for engine '${engine}'."
        return 1
    fi

    local user_enc pass_enc db_enc
    # Propagate urlencode_dsn_part failures — half-built DSN with empty user/pass is worse than aborting.
    user_enc=$(urlencode_dsn_part "${DB_USER_INPUT}") || return 1
    pass_enc=$(urlencode_dsn_part "${DB_PASSWORD_INPUT}") || return 1
    db_enc=$(urlencode_dsn_part "${DB_NAME_INPUT}") || return 1

    local scheme query=""
    case "$engine" in
        mariadb)    scheme="mariadb+pymysql" ;;
        mysql)      scheme="mysql+pymysql" ;;
        postgresql) scheme="postgresql+psycopg" ;;
        *)
            print_error "build_external_db_dsn: unsupported engine '${engine}' (expected mariadb / mysql / postgresql)."
            return 1
            ;;
    esac

    if [ "$DB_SSL_INPUT" = "yes" ]; then
        case "$engine" in
            mariadb|mysql)
                if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                    query="?ssl=true&ssl_verify_cert=false"
                else
                    query="?ssl=true&ssl_verify_cert=true"
                fi
                ;;
            postgresql)
                if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                    query="?sslmode=require"
                else
                    query="?sslmode=verify-full"
                fi
                ;;
        esac
    fi

    printf '%s://%s:%s@%s:%s/%s%s' \
        "$scheme" "$user_enc" "$pass_enc" "$host" "$port" "$db_enc" "$query"
}

# Connectivity probe via native CLI. 0 = success or client missing, 1 = probe failed.
# Secret handling: password via 0600 option file (--defaults-extra-file / PGPASSFILE);
# never in argv or env. Files shredded after use.
check_external_db() {
    local engine="${DB_EXTERNAL_ENGINE:-mariadb}"
    local host="${DB_HOST_INPUT:-127.0.0.1}"
    local port="${DB_PORT_INPUT:-$(default_db_port "$engine")}"
    local _bin _rc=0 _tmp

    case "$engine" in
        mariadb|mysql)
            if command -v mariadb >/dev/null 2>&1; then
                _bin=mariadb
            elif command -v mysql >/dev/null 2>&1; then
                _bin=mysql
            else
                print_warning "${engine} client not installed locally — skipping connectivity probe."
                return 0
            fi
            # Register-on-create (0600) so SIGINT cleanup via EXIT trap still wipes it.
            _tmp=$(_bw_mk_secret_tmpfile /tmp/bw-db-probe.XXXXXX) || return 1
            # Unquoted value in [client] — pymysql/mysql parse fine; validate_db_password rejected ' " \ `.
            {
                printf '[client]\n'
                printf 'user=%s\n' "$DB_USER_INPUT"
                printf 'password=%s\n' "$DB_PASSWORD_INPUT"
            } > "$_tmp"
            "$_bin" --defaults-extra-file="$_tmp" \
                -h "$host" -P "$port" \
                --connect-timeout=5 \
                -e "SELECT 1" "$DB_NAME_INPUT" >/dev/null 2>&1 || _rc=1
            _bw_shred "$_tmp"
            ;;
        postgresql)
            if ! command -v psql >/dev/null 2>&1; then
                print_warning "psql client not installed locally — skipping connectivity probe."
                return 0
            fi
            local _enc_user _enc_db _probe_uri
            _enc_user=$(urlencode_dsn_part "$DB_USER_INPUT") || return 1
            _enc_db=$(urlencode_dsn_part "$DB_NAME_INPUT") || return 1
            _probe_uri="postgresql://${_enc_user}@${host}:${port}/${_enc_db}"
            if [ "$DB_SSL_INPUT" = "yes" ]; then
                if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                    _probe_uri+="?sslmode=require"
                else
                    _probe_uri+="?sslmode=verify-full"
                fi
            fi
            # PGPASSFILE = host:port:database:user:password.
            # libpq strips brackets from IPv6 URIs BEFORE PGPASSFILE match — write unbracketed
            # else psql falls through to an interactive prompt and hangs under --yes.
            _tmp=$(_bw_mk_secret_tmpfile /tmp/bw-pgpass.XXXXXX) || return 1
            local _pgpass_host="$host"
            if [[ "$_pgpass_host" == \[*\] ]]; then
                _pgpass_host="${_pgpass_host#[}"
                _pgpass_host="${_pgpass_host%]}"
            fi
            printf '%s:%s:%s:%s:%s\n' "$_pgpass_host" "$port" "$DB_NAME_INPUT" "$DB_USER_INPUT" "$DB_PASSWORD_INPUT" > "$_tmp"
            PGPASSFILE="$_tmp" PGCONNECT_TIMEOUT=5 \
                psql "$_probe_uri" -tAc "SELECT 1" >/dev/null 2>&1 || _rc=1
            _bw_shred "$_tmp"
            ;;
        *)
            return 0
            ;;
    esac

    return "$_rc"
}

# A real login over TCP with the credentials the bootstrap just created, the way the scheduler will connect.
# check_external_db reads DB_EXTERNAL_ENGINE, DB_HOST_INPUT, DB_PORT_INPUT and DB_SSL_INPUT: scoped to this call.
# Retries for a few seconds, a server that was just restarted or reloaded answers late. 0 also when the client is missing.
_local_db_login_ok() {
    local DB_EXTERNAL_ENGINE="$1" DB_HOST_INPUT="127.0.0.1" DB_PORT_INPUT="$2" DB_SSL_INPUT="no" _try
    for _try in 1 2 3 4 5; do
        check_external_db && return 0
        sleep 1
    done
    return 1
}

# Local MariaDB + BunkerWeb-ready database/user.
install_mariadb() {
    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}MariaDB Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing MariaDB"

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            run_cmd apt update
            run_cmd apt install -y mariadb-server
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            run_cmd dnf install -y mariadb-server
            ;;
        *)
            print_warning "MariaDB auto-install not supported on $DISTRO_ID. Skipping."
            return 1
            ;;
    esac

    # BunkerWeb tuning: max_allowed_packet=64M, bind loopback.
    local conf_dir conf_file
    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            conf_dir=/etc/mysql/mariadb.conf.d
            ;;
        *)
            conf_dir=/etc/my.cnf.d
            ;;
    esac
    if [ ! -d "$conf_dir" ]; then
        mkdir -p "$conf_dir"
    fi
    conf_file="$conf_dir/99-bunkerweb.cnf"
    cat > "$conf_file" <<'EOF'
[mysqld]
bind-address = 127.0.0.1
max_allowed_packet = 64M
EOF
    chmod 644 "$conf_file"

    run_cmd systemctl enable --now mariadb

    # Wait briefly for the socket to come up.
    local _wait
    for _wait in 1 2 3 4 5; do
        if mariadb -u root -e 'SELECT 1' >/dev/null 2>&1 \
           || mysql -u root -e 'SELECT 1' >/dev/null 2>&1; then
            break
        fi
        sleep 1
    done

    if [ -z "$DB_PASSWORD_INPUT" ]; then
        DB_PASSWORD_INPUT=$(generate_secret 32) || secret_generation_failed
        DB_PASSWORD_GENERATED="$DB_PASSWORD_INPUT"
    fi

    local mariadb_bin
    if command -v mariadb >/dev/null 2>&1; then
        mariadb_bin=mariadb
    else
        mariadb_bin=mysql
    fi

    print_status "Bootstrapping MariaDB database and user"
    "$mariadb_bin" -u root <<SQL || { print_error "The MariaDB bootstrap (database, user, grants) failed."; return 1; }
CREATE DATABASE IF NOT EXISTS \`${DB_NAME_INPUT}\` CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS '${DB_USER_INPUT}'@'127.0.0.1' IDENTIFIED BY '${DB_PASSWORD_INPUT}';
ALTER USER '${DB_USER_INPUT}'@'127.0.0.1' IDENTIFIED BY '${DB_PASSWORD_INPUT}';
GRANT ALL PRIVILEGES ON \`${DB_NAME_INPUT}\`.* TO '${DB_USER_INPUT}'@'127.0.0.1';
FLUSH PRIVILEGES;
SQL

    # URL-encode every credential / identifier component so passwords containing
    # @, /, :, % … don't break the SQLAlchemy DSN parser. validate_db_password
    # already blocks ' " \ ` but the DSN reserved set is broader.
    local _du _dp _dn
    _du=$(urlencode_dsn_part "$DB_USER_INPUT") || return 1
    _dp=$(urlencode_dsn_part "$DB_PASSWORD_INPUT") || return 1
    _dn=$(urlencode_dsn_part "$DB_NAME_INPUT") || return 1
    DB_DSN_GENERATED="mariadb+pymysql://${_du}:${_dp}@127.0.0.1:3306/${_dn}"

    # Pick up our snippet.
    run_cmd systemctl restart mariadb

    # The SQL above exiting 0 is not the proof: log in with the new credentials, as the scheduler will.
    if ! _local_db_login_ok mariadb 3306; then
        print_error "MariaDB is installed, but the user ${DB_USER_INPUT} cannot log in to ${DB_NAME_INPUT} on 127.0.0.1:3306."
        return 1
    fi

    echo
    echo -e "${GREEN}MariaDB installed and bootstrapped${NC}"
    echo -e "${BLUE}========================================${NC}"
    return 0
}

# Replace $2 with the content of $1 without ever exposing a truncated $2: the copy is written to a temp file in the same
# directory (same filesystem, so the rename is atomic), given $2's owner, group, mode and, when SELinux is on, its exact
# context, then renamed over it. Any failure, a context that cannot be copied included, leaves $2 untouched and removes the temp file.
_atomic_replace_file() {
    local src="$1" dest="$2" _new _selinux=0
    if command -v selinuxenabled >/dev/null 2>&1; then
        selinuxenabled && _selinux=1
    elif command -v getenforce >/dev/null 2>&1 && [ "$(getenforce 2>/dev/null)" != "Disabled" ]; then
        _selinux=1
    fi
    _new=$(mktemp "${dest}.bw-new.XXXXXX") || return 1
    if cat "$src" > "$_new" \
        && chown --reference="$dest" "$_new" \
        && chmod --reference="$dest" "$_new"; then
        if [ "$_selinux" = 1 ]; then
            # No restorecon afterwards: it would swap a custom label for the policy default.
            local _ctx_dest="" _ctx_new=""
            if chcon --reference="$dest" "$_new" 2>/dev/null; then
                _ctx_dest=$(stat -c %C "$dest" 2>/dev/null) || _ctx_dest=""
                _ctx_new=$(stat -c %C "$_new" 2>/dev/null) || _ctx_new=""
            fi
            # Both reads must succeed and give a user:role:type[:level] label, else two failed reads would compare equal.
            case "$_ctx_dest" in ?*:?*:?*) ;; *) _ctx_dest="" ;; esac
            if [ -z "$_ctx_dest" ] || [ "$_ctx_dest" != "$_ctx_new" ]; then
                rm -f "$_new"
                print_error "SELinux is enabled and the context of $dest could not be read and copied to its replacement."
                return 1
            fi
        fi
        if mv -f "$_new" "$dest"; then
            return 0
        fi
    fi
    rm -f "$_new"
    return 1
}

# Local PostgreSQL + BunkerWeb-ready database/user.
install_postgresql() {
    echo
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}PostgreSQL Installation${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo
    print_step "Installing PostgreSQL"

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            run_cmd apt update
            run_cmd apt install -y postgresql
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            run_cmd dnf install -y postgresql-server postgresql-contrib
            if [ ! -d /var/lib/pgsql/data/base ]; then
                run_cmd postgresql-setup --initdb
            fi
            ;;
        *)
            print_warning "PostgreSQL auto-install not supported on $DISTRO_ID. Skipping."
            return 1
            ;;
    esac

    run_cmd systemctl enable --now postgresql

    # Wait for the socket.
    local _wait
    for _wait in 1 2 3 4 5; do
        if sudo -u postgres psql -tAc 'SELECT 1' >/dev/null 2>&1; then
            break
        fi
        sleep 1
    done

    if [ -z "$DB_PASSWORD_INPUT" ]; then
        DB_PASSWORD_INPUT=$(generate_secret 32) || secret_generation_failed
        DB_PASSWORD_GENERATED="$DB_PASSWORD_INPUT"
    fi

    print_status "Bootstrapping PostgreSQL database and role"

    # Idempotent role. Password-bearing statements via stdin (not `psql -c`) — plaintext stays out of argv.
    # USER/NAME validated to [A-Za-z_][A-Za-z0-9_]*; pw rejects ' " \ ` → safe to single-quote.
    local user_exists db_exists
    user_exists=$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='${DB_USER_INPUT}'" 2>/dev/null || true)
    if [ "$user_exists" != "1" ]; then
        sudo -u postgres psql <<SQL || { print_error "Creating the PostgreSQL role ${DB_USER_INPUT} failed."; return 1; }
CREATE ROLE "${DB_USER_INPUT}" LOGIN PASSWORD '${DB_PASSWORD_INPUT}';
SQL
    else
        sudo -u postgres psql <<SQL || { print_error "Updating the PostgreSQL role ${DB_USER_INPUT} failed."; return 1; }
ALTER ROLE "${DB_USER_INPUT}" WITH LOGIN PASSWORD '${DB_PASSWORD_INPUT}';
SQL
    fi

    db_exists=$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME_INPUT}'" 2>/dev/null || true)
    if [ "$db_exists" != "1" ]; then
        sudo -u postgres psql -c "CREATE DATABASE \"${DB_NAME_INPUT}\" OWNER \"${DB_USER_INPUT}\";" \
            || { print_error "Creating the PostgreSQL database ${DB_NAME_INPUT} failed."; return 1; }
    fi

    # PostgreSQL applies the FIRST pg_hba.conf line that matches. The RHEL family ships
    # `host all all 127.0.0.1/32 ident`, so a rule appended at the end never applies and the scheduler, the UI and the
    # API cannot log in. When the real login fails, put our rule before the first host line instead.
    if ! _local_db_login_ok postgresql 5432; then
        local pg_hba _method _hba_tmp
        pg_hba=$(sudo -u postgres psql -tAc 'SHOW hba_file' 2>/dev/null || true)
        if [ -z "$pg_hba" ] || [ ! -f "$pg_hba" ]; then
            print_error "PostgreSQL refuses ${DB_USER_INPUT} on 127.0.0.1 and its pg_hba.conf could not be located."
            return 1
        fi
        # The role password was hashed with the current password_encryption: the rule must use the matching method.
        _method=md5
        [ "$(sudo -u postgres psql -tAc 'SHOW password_encryption' 2>/dev/null || true)" = "scram-sha-256" ] && _method=scram-sha-256
        _hba_tmp=$(mktemp) || return 1
        awk -v rule="$(printf 'host    %s    %s    127.0.0.1/32    %s' "$DB_NAME_INPUT" "$DB_USER_INPUT" "$_method")" '
            !done && /^host/ { print rule; done = 1 }
            { print }
            END { if (!done) print rule }
        ' "$pg_hba" > "$_hba_tmp" || { rm -f "$_hba_tmp"; return 1; }
        if ! _atomic_replace_file "$_hba_tmp" "$pg_hba"; then
            rm -f "$_hba_tmp"
            print_error "Could not update ${pg_hba}; the file is unchanged."
            return 1
        fi
        rm -f "$_hba_tmp"
        run_cmd systemctl reload postgresql
        if ! _local_db_login_ok postgresql 5432; then
            print_error "PostgreSQL is installed, but the user ${DB_USER_INPUT} still cannot log in to ${DB_NAME_INPUT} on 127.0.0.1:5432 (see ${pg_hba})."
            return 1
        fi
    fi

    local _du _dp _dn
    _du=$(urlencode_dsn_part "$DB_USER_INPUT") || return 1
    _dp=$(urlencode_dsn_part "$DB_PASSWORD_INPUT") || return 1
    _dn=$(urlencode_dsn_part "$DB_NAME_INPUT") || return 1
    DB_DSN_GENERATED="postgresql+psycopg://${_du}:${_dp}@127.0.0.1:5432/${_dn}"

    echo
    echo -e "${GREEN}PostgreSQL installed and bootstrapped${NC}"
    echo -e "${BLUE}========================================${NC}"
    return 0
}

# Dispatch to MariaDB/Postgres/external installer and write DSN.
install_database() {
    case "$DB_INSTALL" in
        "mariadb"|"postgresql")
            # install_mariadb / install_postgresql — dispatched by the value itself.
            if "install_${DB_INSTALL}"; then
                apply_db_config "$DB_DSN_GENERATED"
            else
                print_warning "Falling back to SQLite — set DATABASE_URI manually if you need a different DB."
                DB_INSTALL="none"
            fi
            ;;
        "external")
            echo
            echo -e "${BLUE}========================================${NC}"
            echo -e "${BLUE}External Database${NC}"
            echo -e "${BLUE}========================================${NC}"
            echo

            DB_DSN_GENERATED=$(build_external_db_dsn) || {
                print_error "Could not build external database DSN — aborting."
                exit 1
            }

            if [ "$DB_SKIP_PROBE" = "yes" ]; then
                print_status "Skipping external DB connectivity probe (--db-skip-probe)."
            else
                print_step "Probing connectivity to ${DB_EXTERNAL_ENGINE} at ${DB_HOST_INPUT}:${DB_PORT_INPUT}"
                if check_external_db; then
                    print_status "External database reachable."
                else
                    print_warning "Could not reach the database with the provided credentials."
                    if [ "$INTERACTIVE_MODE" = "yes" ]; then
                        _tui_explain "Connectivity probe failed. The credentials may still be correct:
  • the engine client (mariadb / psql) might be missing on this host
  • a firewall may block the probe but not the scheduler
  • the DB may not yet be reachable from this network segment

The DSN will be written either way; the scheduler will surface the
real connection error on first boot if the credentials are wrong."
                        if ! tui_yesno "External Database — Continue?" \
                            "🌐 Write the DSN to /etc/bunkerweb/variables.env anyway?" "no"; then
                            print_error "Aborting at user request."
                            exit 1
                        fi
                    else
                        print_error "Non-interactive mode: external DB probe failed and --db-skip-probe was not set."
                        print_error "Either fix the credentials, install the engine client on this host,"
                        print_error "or re-run with --db-skip-probe to assert the DSN is correct."
                        exit 1
                    fi
                fi
            fi

            apply_db_config "$DB_DSN_GENERATED"
            echo -e "${GREEN}External database wired into /etc/bunkerweb/variables.env${NC}"
            echo -e "${BLUE}========================================${NC}"
            ;;
        *)
            : # nothing to do
            ;;
    esac
}

# UI admin via ui.env. gunicorn pre-fork reads ADMIN_USERNAME/PASSWORD on first start;
# OVERRIDE_ADMIN_CREDS=yes → idempotent across re-runs.
create_ui_admin_user() {
    local ui_env=/etc/bunkerweb/ui.env

    if [ -z "$UI_ADMIN_USERNAME_INPUT" ]; then
        UI_ADMIN_USERNAME_INPUT="admin"
    fi

    if [ -z "$UI_ADMIN_PASSWORD_INPUT" ]; then
        UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        UI_ADMIN_PASSWORD_GENERATED="$UI_ADMIN_PASSWORD_INPUT"
    fi

    if ! validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT"; then
        print_warning "Provided admin password does not meet the BunkerWeb rules; auto-generating one instead."
        UI_ADMIN_PASSWORD_INPUT=$(generate_ui_admin_password) || secret_generation_failed
        UI_ADMIN_PASSWORD_GENERATED="$UI_ADMIN_PASSWORD_INPUT"
    fi

    write_default_ui_env_template "$ui_env"
    set_config_kv "$ui_env" "OVERRIDE_ADMIN_CREDS" "yes"
    set_config_kv "$ui_env" "ADMIN_USERNAME" "$UI_ADMIN_USERNAME_INPUT"
    set_config_kv "$ui_env" "ADMIN_PASSWORD" "$UI_ADMIN_PASSWORD_INPUT"

    print_status "Web UI admin user provisioned (${UI_ADMIN_USERNAME_INPUT})"
}

# Self-signed cert + gunicorn-native TLS on the manager UI listener.
setup_ui_selfsigned_tls() {
    local tls_dir=/var/lib/bunkerweb/ui-tls
    local cert="$tls_dir/cert.pem"
    local key="$tls_dir/key.pem"
    local ui_env=/etc/bunkerweb/ui.env
    local fqdn short cn primary_ip san

    # CN DN-safe; DNS SANs match RFC 1035 (alnum/dot/dash).
    fqdn=$(hostname -f 2>/dev/null || true)
    short=$(hostname 2>/dev/null || true)
    fqdn=${fqdn//[^A-Za-z0-9.-]/}
    short=${short//[^A-Za-z0-9.-]/}
    cn="${fqdn:-${short:-bunkerweb-manager}}"

    primary_ip=$(get_primary_ipv4)

    # SAN covers all plausible operator-facing addrs.
    san="DNS:${cn},DNS:localhost,IP:127.0.0.1,IP:::1"
    if [ -n "$short" ] && [ "$short" != "$cn" ]; then
        san="${san},DNS:${short}"
    fi
    if [ -n "$primary_ip" ] && [ "$primary_ip" != "127.0.0.1" ]; then
        san="${san},IP:${primary_ip}"
    fi

    if ! command -v openssl >/dev/null 2>&1; then
        case "$DISTRO_ID" in
            "debian"|"ubuntu") run_cmd apt install -y openssl ;;
            "fedora"|"rhel"|"rocky"|"almalinux"|"centos") run_cmd dnf install -y openssl ;;
        esac
    fi

    mkdir -p "$tls_dir"
    chmod 750 "$tls_dir"
    chown root:nginx "$tls_dir" 2>/dev/null || true

    print_step "Generating self-signed TLS certificate (CN=${cn}, SAN=${san})"
    # RSA 3072 per NIST SP 800-57 (2048 sunsets 2030; 3072 = 128-bit security, OpenSSL ≥ 1.0.2).
    run_cmd openssl req -x509 -nodes -newkey rsa:3072 -days 365 \
        -subj "/CN=${cn}" \
        -addext "subjectAltName=${san}" \
        -addext "basicConstraints=critical,CA:FALSE" \
        -addext "keyUsage=critical,digitalSignature,keyEncipherment" \
        -addext "extendedKeyUsage=serverAuth" \
        -keyout "$key" \
        -out "$cert"

    chown root:nginx "$cert" "$key" 2>/dev/null || true
    chmod 640 "$cert" "$key" 2>/dev/null || true

    write_default_ui_env_template "$ui_env"
    set_config_kv "$ui_env" "UI_SSL_ENABLED" "yes"
    set_config_kv "$ui_env" "UI_SSL_CERTFILE" "$cert"
    set_config_kv "$ui_env" "UI_SSL_KEYFILE" "$key"

    print_status "Self-signed HTTPS enabled for the manager Web UI"
}

# Manager UI hardening + explicit start. Called after configure_manager_api_defaults.
start_manager_ui() {
    if [ "${SERVICE_UI:-yes}" = "no" ]; then
        return
    fi

    if [ "$UI_ADMIN_CREATE" = "yes" ]; then
        create_ui_admin_user
    fi

    if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        setup_ui_selfsigned_tls
    fi

    run_cmd systemctl enable --now bunkerweb-ui
    # Restart if hardening landed after a previous start.
    if [ "$UI_ADMIN_CREATE" = "yes" ] || [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        run_cmd systemctl restart bunkerweb-ui
    fi
}

get_current_bunkerweb_version() {
    local _version=""
    if [ -f /usr/share/bunkerweb/VERSION ]; then
        _version=$(cat /usr/share/bunkerweb/VERSION 2>/dev/null || true)
    fi
    printf '%s' "${_version:-${BUNKERWEB_VERSION:-unknown}}"
}

get_installed_nginx_version() {
    local _raw="" _version=""
    if command -v nginx >/dev/null 2>&1; then
        _raw=$(nginx -v 2>&1 || true)
        _version="${_raw#nginx version: nginx/}"
        if [ -n "$_version" ] && [ "$_version" != "$_raw" ]; then
            printf '%s' "$_version"
            return 0
        fi
    fi

    case "$DISTRO_ID" in
        "debian"|"ubuntu")
            if command -v dpkg-query >/dev/null 2>&1; then
                _version=$(dpkg-query -W -f='${Version}' nginx 2>/dev/null || true)
            fi
            ;;
        "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
            if command -v rpm >/dev/null 2>&1; then
                if rpm -q nginx >/dev/null 2>&1; then
                    _version=$(rpm -q --qf '%{VERSION}-%{RELEASE}' nginx 2>/dev/null || true)
                fi
            fi
            ;;
    esac

    printf '%s' "${_version:-unknown}"
}

show_final_info() {
    local _current_bw_version="" _nginx_version=""

    echo
    echo "========================================="
    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        _current_bw_version=$(get_current_bunkerweb_version)
        _nginx_version=$(get_installed_nginx_version)

        echo -e "${GREEN}BunkerWeb Upgrade Complete!${NC}"
    else
        echo -e "${GREEN}BunkerWeb Installation Complete!${NC}"
    fi
    echo "========================================="
    if [ "$UPGRADE_SCENARIO" = "yes" ]; then
        echo
        echo "Upgrade summary:"
        echo "  - Previous BunkerWeb version: ${INSTALLED_VERSION:-unknown}"
        echo "  - New BunkerWeb version: ${_current_bw_version:-unknown}"
        echo "  - Current NGINX version: ${_nginx_version:-unknown}"
    fi
    echo
    echo "Services status:"

    systemctl status bunkerweb --no-pager -l || true
    systemctl status bunkerweb-scheduler --no-pager -l || true
    if systemctl cat bunkerweb-api.service >/dev/null 2>&1; then
        systemctl status bunkerweb-api --no-pager -l || true
    fi
    if [ "$ENABLE_WIZARD" = "yes" ]; then
        systemctl status bunkerweb-ui --no-pager -l || true
    fi

    echo
    echo "Configuration:"
    echo "  - Main config: /etc/bunkerweb/variables.env"

    if [ "$ENABLE_WIZARD" = "yes" ]; then
        echo "  - UI config: /etc/bunkerweb/ui.env"
    fi

    echo "  - Scheduler config: /etc/bunkerweb/scheduler.env"

    if [ "${SERVICE_API:-no}" = "yes" ] || systemctl cat bunkerweb-api.service >/dev/null 2>&1; then
        echo "  - API config: /etc/bunkerweb/api.env"
    fi
    echo "  - Logs: /var/log/bunkerweb/"
    echo

    # Honour --server-ip; otherwise auto-detect (never prompts).
    resolve_display_server_ip
    local _server_ip="${RESOLVED_SERVER_IP:-your-server-ip}"
    local _ui_scheme="http" _ui_host="$_server_ip"
    if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        _ui_scheme="https"
        # Manager keeps the UI on loopback; a direct full UI is reachable on the server IP.
        if [ "$INSTALL_TYPE" = "manager" ]; then _ui_host="127.0.0.1"; fi
    fi
    case "$INSTALL_TYPE" in
        "manager")
            echo "Next steps:"
            if [ -n "$DB_DSN_GENERATED" ]; then
                echo "  1. Database is already configured (see credentials block below)."
            else
                echo "  1. Configure database connection in /etc/bunkerweb/variables.env"
                echo "     Set DATABASE_URI (e.g., sqlite:///var/lib/bunkerweb/db.sqlite3)"
            fi
            echo "  2. Verify BUNKERWEB_INSTANCES is set to: $BUNKERWEB_INSTANCES_INPUT"
            if [ "${SERVICE_UI:-yes}" != "no" ]; then
                echo "  3. Access the Web UI at: ${_ui_scheme}://${_ui_host}:7000"
                if [ "$UI_SELFSIGNED_INPUT" = "yes" ] || [ "${REDIS_INSTALL}" = "yes" ]; then
                    echo "     (UI is local-only by default; tunnel SSH or place a reverse proxy in front for remote access.)"
                fi
                echo "  4. Use the UI to manage your BunkerWeb workers"
            else
                echo "     (UI service start was deferred via --no-ui-service / SERVICE_UI=no.)"
                echo "  3. Start the Web UI: systemctl start bunkerweb-ui"
                echo "  4. Access the UI at: ${_ui_scheme}://${_ui_host}:7000"
            fi
            echo
            echo "📝 Manager mode information:"
            echo "  • The scheduler orchestrates configuration across all workers"
            echo "  • Workers must have their API accessible on port 5000 (default)"
            echo "  • Ensure workers whitelist this manager's IP: $MANAGER_IP_INPUT"
            echo "  • Use multisite mode: MULTISITE=yes for multiple services"
            if [ "$REDIS_INSTALL" = "yes" ]; then
                echo "  • ${REDIS_FLAVOR:-redis} is configured: metrics and bans persist across restarts and are shared between workers"
            fi
            ;;
        "worker")
            echo "Next steps:"
            echo "  1. Verify this worker's API is accessible from the manager"
            echo "     Default API port: 5000 (configured via API_HTTP_PORT)"
            echo "  2. Ensure firewall allows connections from: $MANAGER_IP_INPUT"
            echo "  3. Configuration will be pushed automatically from the manager"
            echo
            echo "📝 Worker mode information:"
            echo "  • This instance is managed remotely by the scheduler"
            echo "  • API_WHITELIST_IP is configured to allow: $MANAGER_IP_INPUT"
            echo "  • API listens on: 0.0.0.0:5000 (whitelisting enforces access control)"
            echo "  • Local config changes in /etc/bunkerweb/variables.env may be overwritten"
            echo "  • Check logs: journalctl -u bunkerweb -f"
            ;;
        "scheduler")
            echo "Next steps:"
            echo "  1. Configure database connection in /etc/bunkerweb/variables.env"
            echo "     Set DATABASE_URI (canonical location; sourced by every component)"
            echo "  2. Verify BUNKERWEB_INSTANCES is set to: $BUNKERWEB_INSTANCES_INPUT"
            echo "  3. Restart scheduler: systemctl restart bunkerweb-scheduler"
            echo "  4. Use 'bwcli' commands to manage the cluster"
            echo
            echo "📝 Scheduler-only mode information:"
            echo "  • Workers' internal Lua API listens on port 5000 (set via API_HTTP_PORT)"
            echo "  • Install the Web UI separately for graphical management (it needs this host's API: API_URL and API_TOKEN)"
            echo "  • All instances must share the same database backend"
            ;;
        "ui")
            echo "Next steps:"
            echo "  1. Set API_URL and API_TOKEN in /etc/bunkerweb/ui.env to your API host's address and token"
            echo "     (API_URL defaults to http://127.0.0.1:8888, an API on this host)"
            echo "  2. Restart the UI: systemctl restart bunkerweb-ui"
            echo "  3. Access the Web UI at: http://${_server_ip}:7000"
            echo
            echo "📝 UI-only mode information:"
            echo "  • The UI reads and writes everything through that API, never the database"
            echo "  • The API must listen on an address this host reaches and allow it (WHITELIST_IPS in api.env)"
            echo "  • Default UI port: 7000"
            ;;
        "api")
            echo "Next steps:"
            echo "  1. Configure API listener in /etc/bunkerweb/api.env"
            echo "     LISTEN_ADDR (default 127.0.0.1) and LISTEN_PORT (default 8888)"
            echo "  2. Configure database connection in /etc/bunkerweb/variables.env"
            echo "     Set DATABASE_URI to the same database as your scheduler"
            echo "  3. Restart the API: systemctl restart bunkerweb-api"
            echo "  4. The API will be available at: http://${_server_ip}:8888"
            echo "     (Default LISTEN_ADDR is 127.0.0.1 — change to 0.0.0.0 in api.env"
            echo "      to expose externally; configure firewall accordingly.)"
            echo
            echo "📝 API-only mode information:"
            echo "  • The API service provides programmatic access to BunkerWeb"
            echo "  • Must connect to the same database as scheduler/UI"
            echo "  • Default API port: 8888 (FastAPI service, not internal Lua API)"
            echo "  • Configure API_TOKEN in api.env for bearer-token authentication"
            ;;
        "full"|*)
            if [ "$ENABLE_WIZARD" = "yes" ]; then
                echo "Next steps:"
                echo "  1. Access the setup wizard at: https://${_server_ip}/setup"
                echo "  2. Follow the configuration wizard to complete setup"
                echo
                echo "📝 Setup wizard information:"
                echo "  • The wizard guides you through initial configuration"
                echo "  • Configure your first protected service"
                echo "  • Set up SSL/TLS certificates automatically"
                echo "  • Access the management UI after completion"
            else
                echo "Next steps:"
                echo "  1. Edit /etc/bunkerweb/variables.env to configure BunkerWeb"
                echo "  2. Add your server settings and protected services"
                echo "  3. Restart services: systemctl restart bunkerweb bunkerweb-scheduler"
                echo
                echo "📝 Manual configuration:"
                if [ -n "$DB_DSN_GENERATED" ]; then
                    case "$DB_INSTALL" in
                        "mariadb")    echo "  • Database: MariaDB (auto-installed; credentials below)" ;;
                        "postgresql") echo "  • Database: PostgreSQL (auto-installed; credentials below)" ;;
                    esac
                else
                    echo "  • Default database: SQLite (upgrade to MariaDB/PostgreSQL for production)"
                fi
                echo "  • Use 'bwcli' for command-line management"
                echo "  • Check logs: journalctl -u bunkerweb -f"
                if [ "${UI_REVERSE_PROXY_INPUT:-yes}" = "no" ]; then
                    local _ui_disp="${UI_LISTEN_ADDR_INPUT:-$_server_ip}"
                    if [ "$_ui_disp" = "0.0.0.0" ] || [ -z "$_ui_disp" ]; then _ui_disp="$_server_ip"; fi
                    echo "  • Web UI exposed directly (not behind BunkerWeb): ${_ui_scheme}://${_ui_disp}:${UI_LISTEN_PORT_INPUT:-7000}"
                    echo "    ⚠ Restrict port ${UI_LISTEN_PORT_INPUT:-7000} with a firewall to trusted networks."
                else
                    echo "  • Access the Web UI through BunkerWeb (recommended): once a server name/domain"
                    echo "    is configured, browse to https://<your-BunkerWeb-FQDN>/ — the UI is reverse-"
                    echo "    proxied by BunkerWeb, so there is no need to expose port 7000 directly."
                fi
                if [ "$REDIS_INSTALL" = "yes" ]; then
                    echo "  • ${REDIS_FLAVOR:-redis} is configured: metrics and bans persist across restarts and are shared between workers"
                fi
            fi
            ;;
    esac
    case "$INSTALL_TYPE" in
        "worker"|"scheduler") ;;
        *) print_server_ip_note ;;
    esac
    _warn_no_local_api
    echo

    # RHEL DB-client hints — only when no DB auto-installed.
    if [ "$DISTRO_FAMILY" = "rhel" ] && [ -z "$DB_DSN_GENERATED" ]; then
        echo "💾 Database clients for external databases:"
        echo "  • MariaDB: dnf install mariadb"
        echo "  • MySQL: dnf install mysql"
        echo "  • PostgreSQL: dnf install postgresql"
        echo
    fi

    # Auto-installed credentials (printed once — save now if needed)
    if [ -n "$DB_DSN_GENERATED" ]; then
        local _db_engine _db_port
        case "$DB_INSTALL" in
            "mariadb")    _db_engine="MariaDB";    _db_port="3306" ;;
            "postgresql") _db_engine="PostgreSQL"; _db_port="5432" ;;
            *)            _db_engine="?";          _db_port="?" ;;
        esac
        # Restore saved stdout fd under --quiet so auto-gen passwords reach the operator.
        {
        echo "💾 Database (auto-installed):"
        echo "  Engine:   ${_db_engine}"
        echo "  Host:     127.0.0.1:${_db_port}"
        echo "  Database: ${DB_NAME_INPUT}"
        echo "  User:     ${DB_USER_INPUT}"
        if [ -n "$DB_PASSWORD_GENERATED" ]; then
            echo "  Password: ${DB_PASSWORD_GENERATED}"
            echo "  ⚠️  This password is stored in /etc/bunkerweb/variables.env. Save it now if you need it elsewhere."
            echo "       Retrieve later with: sudo grep ^DATABASE_URI /etc/bunkerweb/variables.env"
        else
            echo "  Password: (the value you provided)"
        fi
        echo "  DSN:      written to /etc/bunkerweb/variables.env"
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    if [ -n "$UI_ADMIN_PASSWORD_GENERATED" ] || [ "$UI_ADMIN_CREATE" = "yes" ]; then
        {
        echo "👤 Web UI admin user:"
        echo "  Username: ${UI_ADMIN_USERNAME_INPUT:-admin}"
        if [ -n "$UI_ADMIN_PASSWORD_GENERATED" ]; then
            echo "  Password: ${UI_ADMIN_PASSWORD_GENERATED}"
            echo "  ⚠️  Save this password now."
        else
            echo "  Password: (the value you provided)"
        fi
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    if [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
        {
        echo "🔒 Web UI HTTPS (self-signed):"
        echo "  URL:  https://127.0.0.1:7000/   (accept the self-signed warning in your browser)"
        echo "  Cert: /var/lib/bunkerweb/ui-tls/cert.pem"
        echo "  Key:  /var/lib/bunkerweb/ui-tls/key.pem"
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    if [ -n "$REDIS_REQUIREPASS_LOCAL" ]; then
        {
        echo "🔑 ${REDIS_FLAVOR:-redis} REQUIREPASS:"
        if [ -n "$REDIS_PASSWORD_GENERATED" ]; then
            echo "  Password: ${REDIS_PASSWORD_GENERATED}   (auto-generated)"
            echo "  Stored in the ${REDIS_FLAVOR:-redis} config and in /etc/bunkerweb/variables.env."
            echo "  ⚠️  Save it now and restrict port 6379 to your worker subnet."
        else
            echo "  Password: (the value you provided)"
            echo "  Stored in the ${REDIS_FLAVOR:-redis} config and in /etc/bunkerweb/variables.env."
            echo "  ⚠️  Restrict port 6379 to your worker subnet."
        fi
        echo "       Example (ufw): sudo ufw allow from 10.0.0.0/24 to any port 6379"
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    # Deliberately no password here: unlike the datastore above, nothing external ever
    # connects to the broker, so printing the secret would be pure exposure.
    if _broker_is_wanted && [ "$BROKER_INSTALL" != "no" ] && [ -z "$BROKER_URL_INPUT" ]; then
        {
        echo "⚙️  Job broker (Celery):"
        echo "  A dedicated loopback-only instance, separate from the datastore above: a job queue"
        echo "  must never evict (noeviction) while the WAF datastore must (volatile-lru), and"
        echo "  maxmemory-policy is per-server."
        echo "  Config: ${BROKER_CONF}    Unit: bunkerweb-broker.service"
        echo "  URL:    /etc/bunkerweb/variables.env → CELERY_BROKER_URL (password not printed)"
        echo "  No firewall rule needed — it listens on 127.0.0.1 only."
        echo
        } >&"${_BW_OUT_FD:-1}"
    fi

    echo "📚 Resources:"
    echo "  • Documentation: https://docs.bunkerweb.io"
    echo "  • Community support: https://discord.bunkerity.com"
    echo "  • Commercial support: https://panel.bunkerweb.io/store/support"
    echo "========================================="
}

usage() {
    echo "BunkerWeb Easy Install Script"
    echo
    echo "Usage: $0 [OPTIONS]"
    echo
    echo "Options:"
    echo "  -v, --version VERSION    BunkerWeb version to install (default: ${DEFAULT_BUNKERWEB_VERSION})"
    echo "  -w, --enable-wizard      Enable the setup wizard (default in interactive mode)"
    echo "  -n, --no-wizard          Disable the setup wizard"
    echo "  -y, --yes                Non-interactive mode, use defaults"
    echo "      --tui                Force a TUI (gum or whiptail). Hard fail if neither can be installed."
    echo "      --no-tui             Disable all TUI layers and use the legacy plain-read prompts."
    echo "      --api, --enable-api  Run the FastAPI service (bunkerweb-api.service, port 8888), which the"
    echo "                           scheduler and the web UI work through. Always on for --full, --manager"
    echo "                           and --scheduler-only. Distinct from the internal Lua API (see --api-https)."
    echo "      --no-api             Run no API on this host: its scheduler and web UI then need API_URL and"
    echo "                           API_TOKEN of an API on another host"
    echo "  -f, --force              Force installation on unsupported OS versions"
    echo "      --force-type-change  Allow --type X to differ from the detected install type"
    echo "                           on upgrade (use for intentional HA migrations only)"
    echo "  -q, --quiet              Silent installation (suppress output; implies --yes)"
    echo "  -h, --help               Show this help message"
    echo "      --dry-run            Show what would be installed without doing it"
    echo "      --restart-install    Discard any saved state from an interrupted run and start fresh"
    echo
    echo "Installation types (apply to both Linux and Docker):"
    echo "  --full                   Full stack installation (default)"
    echo "  --manager                Manager installation (Scheduler + UI)"
    echo "  --worker                 Worker installation (BunkerWeb only)"
    echo "  --scheduler-only         Scheduler only installation"
    echo "  --ui-only                Web UI only installation"
    echo "  --api-only               FastAPI service only installation (port 8888)"
    echo
    echo "Deployment platform:"
    echo "  --docker                 Deploy as a docker-compose stack instead of host packages"
    echo "                           (combine with an install type, e.g. --docker --manager)"
    echo
    echo "Docker mode options (with --docker):"
    echo "  Re-running against a directory that already holds a stack this script"
    echo "  generated upgrades it in place: the install type, ports, secrets and"
    echo "  project name are recovered from .env, the database is backed up first"
    echo "  (--backup-dir / --no-auto-backup), and only the image tag moves."
    echo "  --autoconf               Add the autoconf integration (full type only)"
    echo "  --no-autoconf            Do not add the autoconf integration (default)"
    echo "  --image-tag TAG          Docker Hub image tag (default: derived from --version)"
    echo "  --compose-dir PATH       Directory for docker-compose.yml + .env (default: current dir)"
    echo "  --overwrite-compose      Back up and overwrite existing compose files without prompting;"
    echo "                           on an upgrade, regenerate docker-compose.yml even if it was edited"
    echo "  --install-docker         Install Docker via the official convenience script if missing"
    echo "  --no-pull                Skip 'docker compose pull' before starting the stack"
    echo "  --docker-wait-timeout N  Seconds to wait for the stack to become ready (default: 600)"
    echo "  --http-port N            Host HTTP port      (default: 80;   bunkerweb)"
    echo "  --https-port N           Host HTTPS/QUIC port (default: 443; bunkerweb)"
    echo "  --api-port N             Host worker-API port (default: 5000; worker)"
    echo "  --ui-port N              Host Web UI port    (default: 7000; manager/ui)"
    echo "  --fastapi-port N         Host FastAPI port   (default: 8888; api)"
    echo "  --api-url URL            API base URL        (default: http://127.0.0.1:8888; ui)"
    echo "                           (remap these to run several stacks on one host)"
    echo "  --api-token TOKEN        Shared API token (required for non-interactive"
    echo "                           --docker manager/worker/scheduler — same on every host)"
    echo "  --database-uri URI       External DATABASE_URI (required for non-interactive"
    echo "                           --docker scheduler/ui/api types)"
    echo
    echo "Security integrations:"
    echo "  --crowdsec               Install and configure CrowdSec"
    echo "  --no-crowdsec            Skip CrowdSec installation"
    echo "  --crowdsec-appsec        Install CrowdSec with AppSec component"
    echo "  --redis                  Install and configure Redis (or Valkey, see --redis-flavor)"
    echo "  --no-redis               Skip Redis installation"
    echo "  --redis-flavor FLAVOR    Local install flavor: redis (default) or valkey"
    echo
    echo "Database (full + manager):"
    echo "  --database ENGINE        DB strategy: mariadb, postgresql (local install),"
    echo "                           external (connect to an existing remote DB), or none (SQLite)"
    echo "  --db-engine ENGINE       External-DB engine: mariadb, mysql, or postgresql"
    echo "  --db-host HOST           External DB host (FQDN or IP)"
    echo "  --db-port PORT           External DB TCP port (default per engine: 3306 / 5432)"
    echo "  --db-name NAME           Database name (default: ${DB_NAME_INPUT})"
    echo "  --db-user USER           Database user (default: ${DB_USER_INPUT})"
    echo "  --db-password PASS       Database password (default: auto-generated for local install,"
    echo "                           required for --database external; rules: 8+ chars, no quotes/backslash/backtick)"
    echo "  --db-ssl                 Use SSL/TLS for the external DB connection"
    echo "  --db-no-ssl              Do not use SSL/TLS for the external DB connection"
    echo "  --db-ssl-verify          Verify the external DB server certificate"
    echo "  --db-no-ssl-verify       Skip server certificate verification (ssl=true but verify=false)"
    echo "  --db-skip-probe          Do not probe external DB connectivity from this host"
    echo "                           (operator asserts DSN is correct — useful when the engine"
    echo "                           client is not installed locally or the DB is only reachable"
    echo "                           from the scheduler's network)"
    echo
    echo "Web UI admin user (full + manager + ui-only):"
    echo "  --ui-admin-user NAME     Create the first Web UI admin user with this name"
    echo "  --ui-admin-password PASS Password for --ui-admin-user (default: auto-generated;"
    echo "                           rules: 8+ chars, one lowercase, one uppercase, one digit, one special)"
    echo "  --no-ui-admin            Skip the admin-user creation prompt"
    echo
    echo "Secrets via environment (safer than the flags above — not visible in ps/argv or"
    echo "set -x traces; the matching CLI flag still wins when both are provided):"
    echo "  BW_DB_PASSWORD           same as --db-password"
    echo "  BW_UI_ADMIN_PASSWORD     same as --ui-admin-password"
    echo "  BW_REDIS_PASSWORD        same as --redis-password"
    echo "  BW_API_TOKEN             same as --api-token"
    echo "  BW_DATABASE_URI          same as --database-uri"
    echo
    echo "Web UI exposure & HTTPS:"
    echo "  --ui-direct              (full) Expose the Web UI directly on port 7000 instead of"
    echo "                           reverse-proxying it behind BunkerWeb (default: behind)"
    echo "  --ui-reverse-proxy       (full) Force the UI behind BunkerWeb (the default)"
    echo "  --ui-listen-ip IP        (full + --ui-direct) IPv4 the UI binds to (default: primary IP)"
    echo "  --ui-listen-port N       (full + --ui-direct) TCP port for the UI (default: 7000)"
    echo "  --ui-https-selfsigned    Self-signed HTTPS on the UI listener: --manager, or --full"
    echo "                           with --ui-direct (default ON for --full --ui-direct)"
    echo "  --no-ui-https-selfsigned Disable self-signed HTTPS on the UI listener"
    echo "  --api-listen-ip IP       IPv4 the bunkerweb-api (FastAPI) binds to (default: 127.0.0.1;"
    echo "                           set a reachable IP to expose the API outside BunkerWeb)"
    echo "  --api-listen-port N      TCP port for the bunkerweb-api (FastAPI) (default: 8888)"
    echo
    echo "Advanced options:"
    echo "  --instances \"IP1 IP2\"    Space-separated list of BunkerWeb instances"
    echo "                           (optional for --manager and --scheduler-only)"
    echo "  --manager-ip IPs         Manager/Scheduler IPs to whitelist (required for --worker in non-interactive mode, overrides auto-detect for --manager)"
    echo "  --server-ip IP|FQDN      Override the detected host in post-install URLs with an IPv4 address or host name (1-253 chars of A-Z a-z 0-9 . -)"
    echo "  --dns-resolvers \"IP1 IP2\"  Custom DNS resolver IPs (for --full, --manager, --worker)"
    echo "  --api-https              Enable HTTPS for the internal Lua API (port 5000, scheduler↔worker;"
    echo "                           default: HTTP only). Unrelated to the FastAPI service (--api)."
    echo "  --backup-dir PATH        Directory to store automatic backup before upgrade"
    echo "  --no-auto-backup         Skip automatic backup (you MUST have done it manually)"
    echo "  --redis-host HOST        Redis host for existing server"
    echo "  --redis-port PORT        Redis port for existing server"
    echo "  --redis-database DB      Redis database number"
    echo "  --redis-username USER    Redis username"
    echo "  --redis-password PASS    Redis password"
    echo "  --redis-bind IP          Redis bind address for local install (manager mode; default 0.0.0.0)"
    echo "  --redis-no-password      Skip the auto-generated REQUIREPASS when binding ≠ loopback"
    echo "  --redis-maxmemory MB     Memory cap in MB (e.g. 128, 256, 512, 1024); 0/unlimited keeps distro default"
    echo "  --redis-maxmemory-policy POLICY  Eviction policy (default volatile-lru). Other valid: allkeys-lru, volatile-ttl, noeviction, ..."
    echo "  --redis-ssl              Enable SSL/TLS for Redis connection"
    echo "  --redis-no-ssl           Disable SSL/TLS for Redis connection"
    echo "  --redis-ssl-verify       Verify Redis SSL certificate"
    echo "  --redis-no-ssl-verify    Do not verify Redis SSL certificate"
    echo "  --broker-url URL         Use an existing Celery broker (e.g. redis://:pass@host:6379/0) instead of provisioning one"
    echo "  --no-broker              Do not provision the dedicated job broker (jobs need a broker reachable another way)"
    echo "  --epel                   Install epel-release on RHEL-family distros if missing"
    echo "  --no-epel                Do not install epel-release on RHEL-family distros"
    echo
    echo "Examples:"
    echo "  $0                       # Interactive installation"
    echo "  $0 --no-wizard           # Install without setup wizard"
    echo "  $0 --version 1.6.0       # Install specific version"
    echo "  $0 --yes                 # Non-interactive with defaults"
    echo "  $0 --force               # Force install on unsupported OS"
    echo "  $0 --manager --instances \"192.168.1.10 192.168.1.11\""
    echo "                           # Manager setup with worker instances"
    echo "  $0 --worker --manager-ip 10.20.30.40"
    echo "                           # Worker installation with manager IP"
    echo "  $0 --dns-resolvers \"1.1.1.1 1.0.0.1\""
    echo "                           # Use Cloudflare DNS resolvers"
    echo "  $0 --manager --instances \"192.168.1.10 192.168.1.11\" --api-https"
    echo "                           # Manager with workers over HTTPS"
    echo "  $0 --crowdsec-appsec     # Full installation with CrowdSec AppSec"
    echo "  $0 --quiet --yes         # Silent non-interactive installation"
    echo "  $0 --dry-run             # Preview installation without executing"
    echo "  $0 --docker              # Generate and run a full Docker compose stack"
    echo "  $0 --docker --full --autoconf --yes"
    echo "                           # Non-interactive Docker full stack with autoconf"
    echo "  $0 --docker --manager --yes --api-token T --instances \"10.0.0.11 10.0.0.12\""
    echo "                           # Docker manager managing two remote workers"
    echo "  $0 --docker --worker --yes --api-token T --manager-ip 10.0.0.5"
    echo "                           # Docker worker managed by the manager at 10.0.0.5"
    echo
}

# Parse command line arguments
# Guard a value-taking flag: $1=flag, $2=its value, $3=noun for the error message.
# Rejects an empty value or a following option (so `--db-password --quiet` cannot
# silently swallow the next flag as its value).
require_value() {
    if [ -z "$2" ] || [[ "$2" == -* ]]; then
        print_error "Missing ${3:-value} after $1"
        exit 1
    fi
}

while [[ $# -gt 0 ]]; do
    case $1 in
        -v|--version)
            require_value "$1" "$2" "version"
            BUNKERWEB_VERSION="$2"
            _bw_explicit "$1" BUNKERWEB_VERSION
            shift 2
            ;;
        -w|--enable-wizard)
            ENABLE_WIZARD="yes"
            _bw_explicit "$1" ENABLE_WIZARD
            shift
            ;;
        -n|--no-wizard)
            ENABLE_WIZARD="no"
            _bw_explicit "$1" ENABLE_WIZARD
            shift
            ;;
        -y|--yes)
            INTERACTIVE_MODE="no"
            # Default wizard ON unless --no-wizard appeared earlier (unconditional set would overwrite it).
            if [ -z "$ENABLE_WIZARD" ]; then
                ENABLE_WIZARD="yes"
            fi
            shift
            ;;
        --tui)
            USE_TUI="yes"
            shift
            ;;
        --no-tui)
            USE_TUI="no"
            shift
            ;;
        -f|--force)
            FORCE_INSTALL="yes"
            shift
            ;;
        --force-type-change)
            FORCE_TYPE_CHANGE="yes"
            shift
            ;;
        --restart-install)
            RESTART_INSTALL="yes"
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --full|--manager|--worker|--scheduler-only|--ui-only|--api-only)
            # All six set INSTALL_TYPE; reject duplicates like `--manager --worker`
            # (silent last-wins would let a typo install the wrong topology).
            # These apply to BOTH platforms — pair with --docker for a container deploy.
            if [ -n "${_INSTALL_TYPE_FLAG:-}" ] && [ "$_INSTALL_TYPE_FLAG" != "$1" ]; then
                print_error "Conflicting install-type flags: $_INSTALL_TYPE_FLAG and $1 (only one allowed)."
                exit 1
            fi
            case "$1" in
                --full)           INSTALL_TYPE="full"      ;;
                --manager)        INSTALL_TYPE="manager"   ;;
                --worker)         INSTALL_TYPE="worker"    ;;
                --scheduler-only) INSTALL_TYPE="scheduler" ;;
                --ui-only)        INSTALL_TYPE="ui"        ;;
                --api-only)       INSTALL_TYPE="api"       ;;
            esac
            _INSTALL_TYPE_FLAG="$1"
            _bw_explicit "$1" INSTALL_TYPE
            shift
            ;;
        --docker)
            # Deployment platform, orthogonal to the install type — does NOT
            # touch INSTALL_TYPE, so `--docker --manager` is valid.
            DOCKER_MODE="yes"
            shift
            ;;
        --autoconf)
            DOCKER_AUTOCONF="yes"
            shift
            ;;
        --no-autoconf)
            DOCKER_AUTOCONF="no"
            shift
            ;;
        --image-tag)
            require_value "$1" "$2" "tag"
            DOCKER_IMAGE_TAG="$2"
            shift 2
            ;;
        --compose-dir)
            require_value "$1" "$2" "path"
            DOCKER_PROJECT_DIR="$2"
            shift 2
            ;;
        --overwrite-compose)
            DOCKER_OVERWRITE_EXISTING="yes"
            shift
            ;;
        --install-docker)
            DOCKER_AUTO_INSTALL="yes"
            shift
            ;;
        --no-pull)
            DOCKER_PULL="no"
            shift
            ;;
        --docker-wait-timeout)
            if [ -z "$2" ] || [[ ! "$2" =~ ^[0-9]+$ ]]; then
                print_error "$1 requires a positive integer (seconds)"
                exit 1
            fi
            DOCKER_WAIT_TIMEOUT="$2"
            shift 2
            ;;
        --api-token)
            # Shared API token for distributed docker installs (manager/worker/
            # scheduler) — must be identical on every host of the cluster.
            require_value "$1" "$2" "token"
            DOCKER_API_TOKEN_GENERATED="$2"
            shift 2
            ;;
        --database-uri)
            # External DATABASE_URI for docker scheduler/ui/api types.
            require_value "$1" "$2" "URI"
            DOCKER_DATABASE_URI="$2"
            shift 2
            ;;
        --api-url)
            # Base URL of the API the split "ui" stack talks to.
            require_value "$1" "$2" "URL"
            DOCKER_API_URL="$2"
            shift 2
            ;;
        --http-port|--https-port|--api-port|--ui-port|--fastapi-port)
            # Host ports for the generated docker stack — let several stacks
            # (e.g. a manager + workers) co-exist on one host.
            if [ -z "$2" ] || [[ ! "$2" =~ ^[0-9]+$ ]] || [ "$2" -lt 1 ] || [ "$2" -gt 65535 ]; then
                print_error "$1 requires a port number between 1 and 65535"
                exit 1
            fi
            case "$1" in
                --http-port)    DOCKER_HTTP_PORT="$2"    ;;
                --https-port)   DOCKER_HTTPS_PORT="$2"   ;;
                --api-port)     DOCKER_API_PORT="$2"     ;;
                --ui-port)      DOCKER_UI_PORT="$2"      ;;
                --fastapi-port) DOCKER_FASTAPI_PORT="$2" ;;
            esac
            shift 2
            ;;
        --crowdsec)
            CROWDSEC_INSTALL="yes"
            _bw_explicit "$1" CROWDSEC_INSTALL
            shift
            ;;
        --no-crowdsec)
            CROWDSEC_INSTALL="no"
            _bw_explicit "$1" CROWDSEC_INSTALL
            shift
            ;;
        --crowdsec-appsec)
            CROWDSEC_INSTALL="yes"
            CROWDSEC_APPSEC_INSTALL="yes"
            _bw_implied "$1" CROWDSEC_INSTALL "CrowdSec"
            _bw_explicit "$1" CROWDSEC_APPSEC_INSTALL
            shift
            ;;
        --redis)
            REDIS_INSTALL="yes"
            _bw_explicit "$1" REDIS_INSTALL
            shift
            ;;
        --no-redis)
            REDIS_INSTALL="no"
            _bw_explicit "$1" REDIS_INSTALL
            shift
            ;;
        --redis-host)
            require_value "$1" "$2" "host value"
            REDIS_HOST_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_HOST_INPUT
            shift 2
            ;;
        --redis-port)
            require_value "$1" "$2" "port value"
            if ! validate_port "$2"; then
                print_error "--redis-port must be a TCP port (1-65535)"
                exit 1
            fi
            REDIS_PORT_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_PORT_INPUT
            shift 2
            ;;
        --redis-database)
            require_value "$1" "$2" "database number"
            REDIS_DATABASE_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_DATABASE_INPUT
            shift 2
            ;;
        --redis-username)
            require_value "$1" "$2" "username value"
            REDIS_USERNAME_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_USERNAME_INPUT
            shift 2
            ;;
        --redis-password)
            require_value "$1" "$2" "password value"
            REDIS_PASSWORD_INPUT="$2"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_PASSWORD_INPUT
            shift 2
            ;;
        --redis-ssl)
            REDIS_SSL_INPUT="yes"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_INPUT
            shift
            ;;
        --redis-no-ssl)
            REDIS_SSL_INPUT="no"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_INPUT
            shift
            ;;
        --redis-ssl-verify)
            REDIS_SSL_VERIFY_INPUT="yes"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_VERIFY_INPUT
            shift
            ;;
        --redis-no-ssl-verify)
            REDIS_SSL_VERIFY_INPUT="no"
            REDIS_INSTALL="no"
            _bw_implied "$1" REDIS_INSTALL "an external Redis"
            _bw_explicit "$1" REDIS_SSL_VERIFY_INPUT
            shift
            ;;
        --redis-flavor)
            case "$2" in
                redis|valkey) REDIS_FLAVOR="$2" ;;
                *) print_error "--redis-flavor must be 'redis' or 'valkey'"; exit 1 ;;
            esac
            _bw_explicit "$1" REDIS_FLAVOR
            shift 2
            ;;
        --redis-bind)
            require_value "$1" "$2" "bind address"
            REDIS_BIND_INPUT="$2"
            _bw_explicit "$1" REDIS_BIND_INPUT
            shift 2
            ;;
        --redis-no-password)
            REDIS_AUTOPASS="no"
            _bw_explicit "$1" REDIS_AUTOPASS
            shift
            ;;
        --redis-maxmemory)
            # Accept "0", "unlimited", "256", or "256mb" (case-insensitive); store as MB integer.
            case "$2" in
                0|none|unlimited|skip)
                    REDIS_MAXMEMORY_MB="0"
                    ;;
                *)
                    _mm_value="${2%[mM][bB]}"
                    if [[ "$_mm_value" =~ ^[1-9][0-9]*$ ]]; then
                        REDIS_MAXMEMORY_MB="$_mm_value"
                    else
                        print_error "--redis-maxmemory must be a positive integer in MB (e.g. 256, 1024) or 0/unlimited"
                        exit 1
                    fi
                    ;;
            esac
            _bw_explicit "$1" REDIS_MAXMEMORY_MB
            shift 2
            ;;
        --redis-maxmemory-policy)
            case "$2" in
                noeviction|allkeys-lru|allkeys-lfu|allkeys-random|volatile-lru|volatile-lfu|volatile-random|volatile-ttl)
                    REDIS_MAXMEMORY_POLICY="$2"
                    ;;
                *)
                    print_error "--redis-maxmemory-policy must be a valid Redis/Valkey eviction policy"
                    exit 1
                    ;;
            esac
            _bw_explicit "$1" REDIS_MAXMEMORY_POLICY
            shift 2
            ;;
        --broker-url)
            case "$2" in
                redis://*|rediss://*) BROKER_URL_INPUT="$2" ;;
                *) print_error "--broker-url must be a redis:// or rediss:// URL"; exit 1 ;;
            esac
            _bw_explicit "$1" BROKER_URL_INPUT
            shift 2
            ;;
        --no-broker)
            BROKER_INSTALL="no"
            _bw_explicit "$1" BROKER_INSTALL
            shift
            ;;
        --database)
            case "$2" in
                mariadb|MariaDB)       DB_INSTALL="mariadb" ;;
                postgresql|postgres|PostgreSQL) DB_INSTALL="postgresql" ;;
                external|existing|remote) DB_INSTALL="external" ;;
                none|skip|sqlite|SQLite) DB_INSTALL="none" ;;
                *) print_error "--database must be one of: mariadb, postgresql, external, none"; exit 1 ;;
            esac
            _bw_explicit "$1" DB_INSTALL
            shift 2
            ;;
        --db-engine)
            require_value "$1" "$2" "engine value"
            case "$2" in
                mariadb|MariaDB)               DB_EXTERNAL_ENGINE="mariadb" ;;
                mysql|MySQL)                   DB_EXTERNAL_ENGINE="mysql" ;;
                postgresql|postgres|PostgreSQL) DB_EXTERNAL_ENGINE="postgresql" ;;
                *) print_error "--db-engine must be one of: mariadb, mysql, postgresql"; exit 1 ;;
            esac
            # Implies external mode unless the user explicitly picked something else.
            if [ -z "$DB_INSTALL" ]; then
                DB_INSTALL="external"
                _bw_implied "$1" DB_INSTALL "an external database"
            fi
            _bw_explicit "$1" DB_EXTERNAL_ENGINE
            shift 2
            ;;
        --db-host)
            require_value "$1" "$2" "host value"
            if ! validate_db_host "$2"; then
                print_error "--db-host '$2' contains characters that would break the DSN. Allowed: letters, digits, dot, hyphen, colon (IPv6), square brackets (IPv6 literal)."
                exit 1
            fi
            DB_HOST_INPUT="$2"
            if [ -z "$DB_INSTALL" ]; then
                DB_INSTALL="external"
                _bw_implied "$1" DB_INSTALL "an external database"
            fi
            _bw_explicit "$1" DB_HOST_INPUT
            shift 2
            ;;
        --db-port)
            require_value "$1" "$2" "port value"
            if ! validate_port "$2"; then
                print_error "--db-port must be a TCP port (1-65535)"
                exit 1
            fi
            DB_PORT_INPUT="$2"
            if [ -z "$DB_INSTALL" ]; then
                DB_INSTALL="external"
                _bw_implied "$1" DB_INSTALL "an external database"
            fi
            _bw_explicit "$1" DB_PORT_INPUT
            shift 2
            ;;
        --db-ssl)
            DB_SSL_INPUT="yes"
            _bw_explicit "$1" DB_SSL_INPUT
            shift
            ;;
        --db-no-ssl)
            DB_SSL_INPUT="no"
            _bw_explicit "$1" DB_SSL_INPUT
            shift
            ;;
        --db-ssl-verify)
            DB_SSL_VERIFY_INPUT="yes"
            _bw_explicit "$1" DB_SSL_VERIFY_INPUT
            shift
            ;;
        --db-no-ssl-verify)
            DB_SSL_VERIFY_INPUT="no"
            print_warning "TLS server certificate verification DISABLED for the database connection."
            print_warning "Use --db-ssl-verify in production — the channel is vulnerable to MitM without it."
            _bw_explicit "$1" DB_SSL_VERIFY_INPUT
            shift
            ;;
        --db-skip-probe)
            DB_SKIP_PROBE="yes"
            _bw_explicit "$1" DB_SKIP_PROBE
            shift
            ;;
        --db-name)
            require_value "$1" "$2" "database name"
            if ! validate_db_identifier "$2"; then
                print_error "--db-name '$2' must match ^[A-Za-z_][A-Za-z0-9_]*$ (max 63 chars). SQL identifiers cannot contain spaces, quotes or shell metacharacters."
                exit 1
            fi
            DB_NAME_INPUT="$2"
            _bw_explicit "$1" DB_NAME_INPUT
            shift 2
            ;;
        --db-user)
            require_value "$1" "$2" "database user"
            if ! validate_db_identifier "$2"; then
                print_error "--db-user '$2' must match ^[A-Za-z_][A-Za-z0-9_]*$ (max 63 chars)."
                exit 1
            fi
            DB_USER_INPUT="$2"
            _bw_explicit "$1" DB_USER_INPUT
            shift 2
            ;;
        --db-password)
            require_value "$1" "$2" "password value"
            DB_PASSWORD_INPUT="$2"
            if ! validate_db_password "$DB_PASSWORD_INPUT"; then
                print_error "--db-password fails validation: 8+ chars, no quotes/backslashes, single line."
                exit 1
            fi
            _bw_explicit "$1" DB_PASSWORD_INPUT
            shift 2
            ;;
        --ui-admin-user)
            require_value "$1" "$2" "username value"
            if ! validate_ui_admin_username "$2"; then
                print_error "--ui-admin-user '$2' must match ^[A-Za-z0-9._-]+$ (max 64 chars)."
                exit 1
            fi
            UI_ADMIN_USERNAME_INPUT="$2"
            UI_ADMIN_CREATE="yes"
            _bw_implied "$1" UI_ADMIN_CREATE "a web UI admin account"
            _bw_explicit "$1" UI_ADMIN_USERNAME_INPUT
            shift 2
            ;;
        --ui-admin-password)
            require_value "$1" "$2" "password value"
            UI_ADMIN_PASSWORD_INPUT="$2"
            UI_ADMIN_CREATE="yes"
            if ! validate_ui_admin_password "$UI_ADMIN_PASSWORD_INPUT"; then
                print_error "--ui-admin-password fails BunkerWeb rules: 8+ chars, one lowercase, one uppercase, one digit, one special, single line."
                exit 1
            fi
            _bw_implied "$1" UI_ADMIN_CREATE "a web UI admin account"
            _bw_explicit "$1" UI_ADMIN_PASSWORD_INPUT
            shift 2
            ;;
        --no-ui-admin)
            UI_ADMIN_CREATE="no"
            _bw_explicit "$1" UI_ADMIN_CREATE
            shift
            ;;
        --ui-https-selfsigned)
            UI_SELFSIGNED_INPUT="yes"
            _bw_explicit "$1" UI_SELFSIGNED_INPUT
            shift
            ;;
        --no-ui-https-selfsigned)
            UI_SELFSIGNED_INPUT="no"
            _bw_explicit "$1" UI_SELFSIGNED_INPUT
            shift
            ;;
        --ui-direct|--no-ui-reverse-proxy)
            # full only: expose the UI on its own port instead of behind BunkerWeb.
            UI_REVERSE_PROXY_INPUT="no"
            _bw_explicit "$1" UI_REVERSE_PROXY_INPUT
            shift
            ;;
        --ui-reverse-proxy)
            UI_REVERSE_PROXY_INPUT="yes"
            _bw_explicit "$1" UI_REVERSE_PROXY_INPUT
            shift
            ;;
        --ui-listen-ip)
            # full + --ui-direct: IPv4 the UI gunicorn listener binds to.
            require_value "$1" "$2" "IPv4"
            if ! validate_ipv4 "$2"; then
                print_error "$1 requires a valid IPv4 address (e.g. 10.0.0.5, 0.0.0.0)"
                exit 1
            fi
            UI_LISTEN_ADDR_INPUT="$2"
            _bw_explicit "$1" UI_LISTEN_ADDR_INPUT
            shift 2
            ;;
        --api-listen-ip)
            # IPv4 the bunkerweb-api (FastAPI) listener binds to.
            require_value "$1" "$2" "IPv4"
            if ! validate_ipv4 "$2"; then
                print_error "$1 requires a valid IPv4 address (e.g. 10.0.0.5, 0.0.0.0)"
                exit 1
            fi
            API_LISTEN_ADDR_INPUT="$2"
            _bw_explicit "$1" API_LISTEN_ADDR_INPUT
            shift 2
            ;;
        --ui-listen-port)
            require_value "$1" "$2" "port"
            if ! validate_port "$2"; then
                print_error "$1 requires a TCP port between 1 and 65535"
                exit 1
            fi
            UI_LISTEN_PORT_INPUT="$2"
            _bw_explicit "$1" UI_LISTEN_PORT_INPUT
            shift 2
            ;;
        --api-listen-port)
            require_value "$1" "$2" "port"
            if ! validate_port "$2"; then
                print_error "$1 requires a TCP port between 1 and 65535"
                exit 1
            fi
            API_LISTEN_PORT_INPUT="$2"
            _bw_explicit "$1" API_LISTEN_PORT_INPUT
            shift 2
            ;;
        --instances)
            require_value "$1" "$2" "instances value"
            BUNKERWEB_INSTANCES_INPUT="$2"
            _bw_explicit "$1" BUNKERWEB_INSTANCES_INPUT
            shift 2
            ;;
        --manager-ip)
            require_value "$1" "$2" "IP value"
            MANAGER_IP_INPUT="$2"
            _bw_explicit "$1" MANAGER_IP_INPUT
            shift 2
            ;;
        --server-ip)
            require_value "$1" "$2" "IP value"
            SERVER_IP_INPUT="$2"
            _bw_explicit "$1" SERVER_IP_INPUT
            shift 2
            ;;
        --dns-resolvers)
            require_value "$1" "$2" "resolver list"
            DNS_RESOLVERS_INPUT="$2"
            _bw_explicit "$1" DNS_RESOLVERS_INPUT
            shift 2
            ;;
        --api-https)
            API_LISTEN_HTTPS_INPUT="yes"
            _bw_explicit "$1" API_LISTEN_HTTPS_INPUT
            shift
            ;;
        --api|--enable-api)
            SERVICE_API=yes
            _bw_explicit "$1" SERVICE_API
            shift
            ;;
        --no-api)
            SERVICE_API=no
            _bw_explicit "$1" SERVICE_API
            shift
            ;;
        --backup-dir)
            require_value "$1" "$2" "directory path"
            BACKUP_DIRECTORY="$2"; shift 2 ;;
        --no-auto-backup)
            AUTO_BACKUP="no"; shift ;;
        --epel)
            INSTALL_EPEL="yes"
            _bw_explicit "$1" INSTALL_EPEL
            shift
            ;;
        --no-epel)
            INSTALL_EPEL="no"
            _bw_explicit "$1" INSTALL_EPEL
            shift
            ;;
        -q|--quiet)
            # Save original stdout/stderr on fd 3/4 BEFORE redirect — needed to surface
            # auto-gen DB/UI/Redis passwords at end of install (otherwise unrecoverable).
            exec 3>&1 4>&2
            # CLOEXEC fd 3/4: dpkg-preconfigure uses fd 3 for the debconf protocol;
            # a leaked fd 3 confuses its parser and prints debconf chatter on the operator's term.
            if command -v python3 >/dev/null 2>&1; then
                python3 -c '
import fcntl, os
for fd in (3, 4):
    try:
        flags = fcntl.fcntl(fd, fcntl.F_GETFD)
        fcntl.fcntl(fd, fcntl.F_SETFD, flags | fcntl.FD_CLOEXEC)
    except OSError:
        pass
' 2>/dev/null || true
            fi
            # shellcheck disable=SC2034  # consumed by show_final_info via :+ check
            QUIET_MODE="yes"
            # --quiet implies non-interactive — TUI prompts would hang waiting on input
            # while their output goes to /dev/null. Default-wizard rule same as --yes.
            INTERACTIVE_MODE="no"
            if [ -z "$ENABLE_WIZARD" ]; then
                ENABLE_WIZARD="yes"
            fi
            # _BW_OUT_FD/_BW_ERR_FD = real terminal for the show_final_info credentials block.
            _BW_OUT_FD=3
            _BW_ERR_FD=4
            export _BW_OUT_FD _BW_ERR_FD QUIET_MODE
            exec >/dev/null 2>&1
            shift
            ;;
        --dry-run)
            # Deferred: render after argv parse + validation so later flags aren't dropped
            # and invalid combos still surface their parse-time errors.
            DRY_RUN="yes"
            shift
            ;;
        *)
            print_error "Unknown option: $1"
            usage
            exit 1
            ;;
    esac
done

# Secrets may also arrive via environment variables (BW_*) instead of CLI flags.
# Unlike argv, env vars are not exposed in `ps` / /proc/PID/cmdline or in a parent
# shell's `set -x` trace. A CLI flag, when given, takes precedence. xtrace is
# suppressed around the reads so values never leak into a trace log (mirrors tui_password).
_bw_xtrace_was_on=no
case $- in *x*) _bw_xtrace_was_on=yes; set +x ;; esac
if [ -z "$DB_PASSWORD_INPUT" ] && [ -n "${BW_DB_PASSWORD:-}" ]; then
    if ! validate_db_password "$BW_DB_PASSWORD"; then
        print_error "BW_DB_PASSWORD fails validation: 8+ chars, no quotes/backslashes, single line."
        exit 1
    fi
    DB_PASSWORD_INPUT="$BW_DB_PASSWORD"
    _bw_explicit BW_DB_PASSWORD DB_PASSWORD_INPUT
fi
if [ -z "$UI_ADMIN_PASSWORD_INPUT" ] && [ -n "${BW_UI_ADMIN_PASSWORD:-}" ]; then
    if ! validate_ui_admin_password "$BW_UI_ADMIN_PASSWORD"; then
        print_error "BW_UI_ADMIN_PASSWORD fails BunkerWeb rules: 8+ chars, one lowercase, one uppercase, one digit, one special, single line."
        exit 1
    fi
    UI_ADMIN_PASSWORD_INPUT="$BW_UI_ADMIN_PASSWORD"
    _bw_explicit BW_UI_ADMIN_PASSWORD UI_ADMIN_PASSWORD_INPUT
fi
if [ -z "$REDIS_PASSWORD_INPUT" ] && [ -n "${BW_REDIS_PASSWORD:-}" ]; then
    _bw_explicit BW_REDIS_PASSWORD REDIS_PASSWORD_INPUT
fi
REDIS_PASSWORD_INPUT="${REDIS_PASSWORD_INPUT:-${BW_REDIS_PASSWORD:-}}"
# Existing Redis passwords go into a single variables.env record.
if [[ "$REDIS_PASSWORD_INPUT" == *$'\n'* || "$REDIS_PASSWORD_INPUT" == *$'\r'* ]]; then
    print_error "Redis password must be a single line (--redis-password or BW_REDIS_PASSWORD)."
    exit 1
fi
DOCKER_API_TOKEN_GENERATED="${DOCKER_API_TOKEN_GENERATED:-${BW_API_TOKEN:-}}"
DOCKER_DATABASE_URI="${DOCKER_DATABASE_URI:-${BW_DATABASE_URI:-}}"
if [ "$_bw_xtrace_was_on" = yes ]; then set -x; fi
unset _bw_xtrace_was_on

# ---------------------------------------------------------------------------
# Post-argv validation — Linux-package install guards. Docker mode runs its own
# per-type validation in ask_docker_preferences, so this whole block is skipped
# when DOCKER_MODE=yes. (Kept un-indented to keep the diff reviewable.)
# ---------------------------------------------------------------------------
if [ "$DOCKER_MODE" != "yes" ]; then

_require_versioned_package

# Force wizard off for manager installations
if [ "$INSTALL_TYPE" = "manager" ]; then
    if [ "$ENABLE_WIZARD" = "yes" ]; then
        print_warning "Setup wizard cannot run in manager mode; disabling it."
    fi
    ENABLE_WIZARD="no"
fi

# Validate instances option usage
if [ -n "$BUNKERWEB_INSTANCES_INPUT" ] && [[ "$INSTALL_TYPE" != "manager" && "$INSTALL_TYPE" != "scheduler" ]]; then
    print_error "The --instances option can only be used with --manager or --scheduler-only installation types"
    exit 1
fi

# --ui-direct (expose the UI outside BunkerWeb) only applies to a full install.
if [ "$UI_REVERSE_PROXY_INPUT" = "no" ] && [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "full" ]; then
    print_error "--ui-direct only applies to --full installations (it exposes the UI directly instead of behind BunkerWeb)."
    exit 1
fi

# Direct UI exposure is incompatible with the setup wizard (which puts the UI behind BunkerWeb):
# force the wizard off here so the existing no-wizard path auto-creates the admin user.
# (INSTALL_TYPE may still be empty here = the 'full' default applied later in ask_deployment_platform.)
if [ "${INSTALL_TYPE:-full}" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ]; then
    if [ "$ENABLE_WIZARD" = "yes" ]; then
        print_warning "--ui-direct is incompatible with the setup wizard; disabling the wizard."
    fi
    ENABLE_WIZARD="no"
fi

# --ui-listen-ip / --ui-listen-port only apply to a direct full UI.
if [ -n "$UI_LISTEN_ADDR_INPUT" ] || [ -n "$UI_LISTEN_PORT_INPUT" ]; then
    if { [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "full" ]; } || [ "$UI_REVERSE_PROXY_INPUT" = "yes" ]; then
        print_error "--ui-listen-ip / --ui-listen-port only apply to --full with --ui-direct."
        exit 1
    fi
fi

# --api-listen-ip / --api-listen-port apply only where the installer writes api.env (full or --api-only).
if [ -n "$API_LISTEN_ADDR_INPUT" ] || [ -n "$API_LISTEN_PORT_INPUT" ]; then
    case "${INSTALL_TYPE:-full}" in
        full|api) : ;;
        *) print_error "--api-listen-ip / --api-listen-port apply only to --full or --api installs."; exit 1 ;;
    esac
fi

# Self-signed HTTPS on the UI listener is valid for --manager (start_manager_ui generates the
# cert), or for --full together with --ui-direct (gunicorn-native TLS on the exposed UI port).
# For --full behind BunkerWeb, the WAF terminates TLS, so the flag is rejected.
if [ "$UI_SELFSIGNED_INPUT" = "yes" ] && [ -n "$INSTALL_TYPE" ] && [ "$INSTALL_TYPE" != "manager" ]; then
    if [ "$INSTALL_TYPE" = "full" ] && [ "$UI_REVERSE_PROXY_INPUT" = "no" ]; then
        : # full + --ui-direct → self-signed HTTPS on the UI listener
    else
        print_error "--ui-https-selfsigned requires --manager, or --full together with --ui-direct."
        print_error "For --${INSTALL_TYPE} behind BunkerWeb, let BunkerWeb terminate TLS (Let's Encrypt / custom cert)."
        exit 1
    fi
fi

# Inform about missing instances for manager/scheduler in non-interactive mode
if [ "$INTERACTIVE_MODE" = "no" ] && [[ "$INSTALL_TYPE" = "manager" || "$INSTALL_TYPE" = "scheduler" ]] && [ -z "$BUNKERWEB_INSTANCES_INPUT" ]; then
    print_warning "No BunkerWeb instances configured. You can add workers later."
    print_status "See: https://docs.bunkerweb.io/latest/integrations/#linux"
fi

if [ "$INTERACTIVE_MODE" = "no" ] && [ "$INSTALL_TYPE" = "worker" ] && [ -z "$MANAGER_IP_INPUT" ]; then
    print_error "The --manager-ip option is required when using --worker in non-interactive mode"
    print_error "Example: --worker --manager-ip 10.20.30.40"
    exit 1
fi

# Validate CrowdSec options usage
if [[ "$CROWDSEC_INSTALL" = "yes" || "$CROWDSEC_APPSEC_INSTALL" = "yes" ]] && [[ "$INSTALL_TYPE" = "worker" || "$INSTALL_TYPE" = "scheduler" || "$INSTALL_TYPE" = "ui" || "$INSTALL_TYPE" = "api" ]]; then
    print_error "CrowdSec options (--crowdsec, --crowdsec-appsec) can only be used with --full or --manager installation types"
    exit 1
fi

if { [ "$REDIS_INSTALL" = "yes" ] || [ -n "$REDIS_HOST_INPUT" ] || [ -n "$REDIS_PORT_INPUT" ] || [ -n "$REDIS_DATABASE_INPUT" ] || [ -n "$REDIS_USERNAME_INPUT" ] || [ -n "$REDIS_PASSWORD_INPUT" ] || [ -n "$REDIS_SSL_INPUT" ] || [ -n "$REDIS_SSL_VERIFY_INPUT" ] || [ -n "$REDIS_FLAVOR" ] || [ -n "$REDIS_BIND_INPUT" ]; } \
    && [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && -n "$INSTALL_TYPE" ]]; then
    print_error "Redis options (--redis, --redis-*) can only be used with --full or --manager installation types"
    exit 1
fi

# --redis-bind is meaningful only for manager mode (full stack stays on loopback).
if [ -n "$REDIS_BIND_INPUT" ] && [ "$INSTALL_TYPE" != "manager" ] && [ -n "$INSTALL_TYPE" ]; then
    print_error "The --redis-bind option only applies to --manager installations"
    exit 1
fi

# --database family — only allowed for full/manager
if [ -n "$DB_INSTALL" ] && [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && -n "$INSTALL_TYPE" ]]; then
    print_error "The --database / --db-* options only apply to --full or --manager installations"
    exit 1
fi

# UI admin creation — allowed for any install type with a UI service (full, manager, ui).
# Self-signed HTTPS still only makes sense on the manager-mode private listener.
if { [ -n "$UI_ADMIN_CREATE" ] || [ -n "$UI_ADMIN_USERNAME_INPUT" ] || [ -n "$UI_ADMIN_PASSWORD_INPUT" ]; } \
    && [[ "$INSTALL_TYPE" != "full" && "$INSTALL_TYPE" != "manager" && "$INSTALL_TYPE" != "ui" && -n "$INSTALL_TYPE" ]]; then
    print_error "UI admin options (--ui-admin-*) only apply to --full, --manager or --ui-only installations"
    exit 1
fi

# External-DB inputs only make sense alongside --database external on full/manager.
if [ -n "$DB_EXTERNAL_ENGINE" ] || [ -n "$DB_HOST_INPUT" ] || [ -n "$DB_PORT_INPUT" ] || [ -n "$DB_SSL_INPUT" ] || [ -n "$DB_SSL_VERIFY_INPUT" ]; then
    if [ -n "$DB_INSTALL" ] && [ "$DB_INSTALL" != "external" ]; then
        print_error "--db-engine/--db-host/--db-port/--db-ssl* require --database external"
        exit 1
    fi
fi

# python3 pre-flight — every DATABASE_URI path uses urlencode_dsn_part (urllib.parse.quote).
# Fail at parse time, not after install_mariadb/install_postgresql has bootstrapped the DB.
case "$DB_INSTALL" in
    external|mariadb|postgresql)
        if ! command -v python3 >/dev/null 2>&1; then
            print_error "--database $DB_INSTALL requires python3 to safely URL-encode database credentials."
            print_error "Install python3 (apt install python3 / dnf install python3) and retry."
            exit 1
        fi
        ;;
esac

# Non-interactive guardrails — silent installs must not end up unusable.
# 1. --yes --database external without min inputs → fail fast.
# 2. --yes --no-wizard + UI install + no --ui-admin-* → auto-create admin (password printed at end).
if [ "$INTERACTIVE_MODE" = "no" ]; then
    if [ "$DB_INSTALL" = "external" ]; then
        _bw_missing=()
        [ -z "$DB_EXTERNAL_ENGINE" ] && _bw_missing+=(--db-engine)
        [ -z "$DB_HOST_INPUT" ]       && _bw_missing+=(--db-host)
        [ -z "$DB_PASSWORD_INPUT" ]   && _bw_missing+=(--db-password)
        if [ "${#_bw_missing[@]}" -gt 0 ]; then
            print_error "--database external in non-interactive mode requires: ${_bw_missing[*]}"
            exit 1
        fi
        unset _bw_missing
    fi

    if [ "$ENABLE_WIZARD" = "no" ] \
        && [[ "$INSTALL_TYPE" = "full" || "$INSTALL_TYPE" = "ui" || "$INSTALL_TYPE" = "manager" || -z "$INSTALL_TYPE" ]] \
        && [ "${UI_ADMIN_CREATE:-}" != "no" ] \
        && [ -z "$UI_ADMIN_USERNAME_INPUT" ] \
        && [ -z "$UI_ADMIN_PASSWORD_INPUT" ] \
        && [ "$UI_ADMIN_CREATE" != "yes" ]; then
        print_warning "Wizard disabled + non-interactive + no --ui-admin-* flags."
        print_warning "Auto-creating admin user with a generated password (printed at the end of install)."
        UI_ADMIN_CREATE="yes"
    fi

    # 3. --yes + local DB without --db-password → install_mariadb/install_postgresql will
    #    auto-gen (32 chars). Warn now; final credentials block surfaces it via _BW_OUT_FD under --quiet.
    if { [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ]; } \
        && [ -z "$DB_PASSWORD_INPUT" ]; then
        print_warning "Local ${DB_INSTALL} install + non-interactive + no --db-password."
        print_warning "Auto-generating database password (printed at the end of install)."
    fi
fi

fi  # end DOCKER_MODE != yes — Linux-package post-argv guards

# Deferred --dry-run summary — after argv parse + guards. Exits 0 on success.
if [ "$DRY_RUN" = "yes" ]; then
    # Restore operator's stdout via _BW_OUT_FD (was /dev/null under --quiet); branch exits after.
    [ -n "${_BW_OUT_FD:-}" ] && exec >&"${_BW_OUT_FD}"
    echo "Dry run mode - would install BunkerWeb $BUNKERWEB_VERSION"
    # Docker mode: report the compose plan and exit. Skip the host-OS gate —
    # docker mode runs on any Linux with Docker installed.
    if [ "$DOCKER_MODE" = "yes" ]; then
        # NOTE: top-level block — no 'local'; _dt is a throwaway global (we exit 0).
        _dt="${INSTALL_TYPE:-full}"
        # The port globals now start empty so an upgrade can tell "operator
        # passed --http-port" from "the default kicked in"; this summary runs
        # before ask_docker_preferences, so fill them here or it reports blanks.
        _docker_default_ports
        echo "Deployment platform: docker (compose stack)"
        echo "Installation type: ${_dt}"
        [ "$_dt" = "full" ] && echo "Autoconf integration: ${DOCKER_AUTOCONF:-no}"
        echo "Image tag: $(derive_docker_image_tag "${DOCKER_IMAGE_TAG:-$BUNKERWEB_VERSION}")"
        echo "Compose directory: ${DOCKER_PROJECT_DIR:-$(pwd -P)}"
        case "$_dt" in
            full)      echo "Services: bunkerweb, bw-scheduler, bw-ui, bw-db, redis"
                       [ "${DOCKER_AUTOCONF:-no}" = "yes" ] && echo "         + bw-autoconf, bw-docker"
                       echo "Database: MariaDB (bundled bw-db container)"
                       echo "Host ports: ${DOCKER_HTTP_PORT} (HTTP), ${DOCKER_HTTPS_PORT} (HTTPS/QUIC)" ;;
            manager)   echo "Services: bw-scheduler, bw-ui, bw-db, redis"
                       echo "Database: MariaDB (bundled bw-db container)"
                       echo "Host ports: ${DOCKER_UI_PORT} (Web UI)"
                       echo "Requires: remote worker IPs, shared API token" ;;
            worker)    echo "Services: bunkerweb"
                       echo "Host ports: ${DOCKER_HTTP_PORT} (HTTP), ${DOCKER_HTTPS_PORT} (HTTPS/QUIC), ${DOCKER_API_PORT} (API)"
                       echo "Requires: manager IP(s), shared API token" ;;
            scheduler) echo "Services: bw-scheduler, redis"
                       echo "Database: external (DATABASE_URI required)"
                       echo "Requires: remote worker IPs, shared API token" ;;
            ui)        echo "Services: bw-ui"
                       echo "Host ports: ${DOCKER_UI_PORT} (Web UI)"
                       echo "Database: external (DATABASE_URI required)" ;;
            api)       echo "Services: bw-api"
                       echo "Host ports: ${DOCKER_FASTAPI_PORT} (FastAPI)"
                       echo "Database: external (DATABASE_URI required)" ;;
        esac
        echo "Pull images: ${DOCKER_PULL}"
        echo "Wait timeout: ${DOCKER_WAIT_TIMEOUT}s"
        echo "(dry run — required flags such as --api-token / --database-uri / --manager-ip are not validated here)"
        exit 0
    fi
    detect_os
    check_supported_os
    echo "Installation type: ${INSTALL_TYPE:-full}"
    echo "NGINX version: $NGINX_VERSION"
    # Wizard label per mode (manager off, worker/scheduler/api n/a).
    case "${INSTALL_TYPE:-full}" in
        manager)               echo "Setup wizard: disabled (manager mode)" ;;
        worker|scheduler|api)  echo "Setup wizard: n/a (this mode)" ;;
        *)                     echo "Setup wizard: ${ENABLE_WIZARD:-auto}" ;;
    esac
    echo "CrowdSec: ${CROWDSEC_INSTALL:-no}"
    if [ "$REDIS_INSTALL" = "yes" ]; then
        echo "Redis: yes (local install, flavor=${REDIS_FLAVOR:-redis})"
        if [ -n "$REDIS_BIND_INPUT" ]; then
            echo "Redis bind: $REDIS_BIND_INPUT"
        fi
        echo "Redis password: ${REDIS_AUTOPASS}"
    elif [ -n "$REDIS_HOST_INPUT" ]; then
        echo "Redis: yes (existing server)"
    else
        echo "Redis: no"
    fi
    if [ -n "$REDIS_HOST_INPUT" ]; then
        echo "Redis host: $REDIS_HOST_INPUT"
    fi
    # Job broker: always separate from the Redis above — one server cannot hold both the
    # broker's `noeviction` and the datastore's `volatile-lru`.
    if ! _broker_is_wanted; then
        echo "Job broker: n/a (this mode runs no Celery worker)"
    elif [ "$BROKER_INSTALL" = "no" ]; then
        echo "Job broker: none (--no-broker; jobs need a broker reachable another way)"
    elif [ -n "$BROKER_URL_INPUT" ]; then
        echo "Job broker: supplied URL (no local broker provisioned)"
    else
        echo "Job broker: 127.0.0.1:${BROKER_DEFAULT_PORT} (dedicated, noeviction)"
    fi
    echo "Database: ${DB_INSTALL:-prompt}"
    if [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ]; then
        echo "  db name: $DB_NAME_INPUT"
        echo "  db user: $DB_USER_INPUT"
        if [ -n "$DB_PASSWORD_INPUT" ]; then
            echo "  db password: <provided>"
        else
            echo "  db password: <auto-generate>"
        fi
    elif [ "$DB_INSTALL" = "external" ]; then
        echo "  db engine: ${DB_EXTERNAL_ENGINE:-<prompt>}"
        echo "  db host:   ${DB_HOST_INPUT:-<prompt>}"
        echo "  db port:   ${DB_PORT_INPUT:-<default>}"
        echo "  db name:   $DB_NAME_INPUT"
        echo "  db user:   $DB_USER_INPUT"
        if [ -n "$DB_PASSWORD_INPUT" ]; then
            echo "  db password: <provided>"
        else
            echo "  db password: <prompt>"
        fi
        if [ "$DB_SSL_INPUT" = "yes" ]; then
            if [ "$DB_SSL_VERIFY_INPUT" = "no" ]; then
                echo "  db ssl:    yes (no verify)"
            else
                echo "  db ssl:    yes (verify)"
            fi
        else
            echo "  db ssl:    ${DB_SSL_INPUT:-no}"
        fi
    fi
    echo "UI admin user: ${UI_ADMIN_CREATE:-prompt}${UI_ADMIN_USERNAME_INPUT:+ ($UI_ADMIN_USERNAME_INPUT)}"
    if [ -n "$UI_SELFSIGNED_INPUT" ]; then
        echo "UI HTTPS self-signed: $UI_SELFSIGNED_INPUT"
    fi
    if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
        echo "BunkerWeb instances: $BUNKERWEB_INSTANCES_INPUT"
    fi
    if [ -n "$MANAGER_IP_INPUT" ]; then
        echo "Manager IP: $MANAGER_IP_INPUT"
    fi
    if [ -n "$DNS_RESOLVERS_INPUT" ]; then
        echo "DNS resolvers: $DNS_RESOLVERS_INPUT"
    fi
    if [ -n "$API_LISTEN_HTTPS_INPUT" ]; then
        echo "API HTTPS: $API_LISTEN_HTTPS_INPUT"
    fi
    exit 0
fi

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
                print_error "To roll back, restore the backup taken before the upgrade: https://docs.bunkerweb.io/latest/upgrading#rollback"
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
# is exported first and scheduler.env last (bunkerweb-scheduler.sh:90-91), so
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

# Every way the pre-upgrade backup can fail ends here: the upgrade stops the services and replaces
# /etc/bunkerweb and the database schema, so carrying on without the backup the operator asked
# for leaves nothing to restore from. Stops the scheduler started for the backup, then returns 0
# only when an interactive operator accepts going on; otherwise exits 1.
# <reason> <temp_started>
_upgrade_backup_failed() {
    local _reason="$1" _temp_started="$2"
    print_error "$_reason"
    print_error "Pre-upgrade backup failed. Nothing was upgraded yet."
    if [ "$_temp_started" = "yes" ]; then
        systemctl stop bunkerweb-scheduler || print_warning "Failed to stop bunkerweb-scheduler after temporary start."
    fi
    if [ "$INTERACTIVE_MODE" = "yes" ] \
        && tui_yesno "Pre-upgrade Backup" \
            "⚠️  The pre-upgrade backup failed. Upgrade anyway, without a backup?" "no"; then
        print_warning "Continuing without a backup at your request."
        return 0
    fi
    print_error "Take a backup manually (see https://docs.bunkerweb.io/latest/upgrading),"
    print_error "or re-run with --no-auto-backup to upgrade without one."
    exit 1
}

perform_upgrade_backup() {
    local TEMP_STARTED="no"
    [ "$UPGRADE_SCENARIO" != "yes" ] && return 0
    if should_skip_upgrade_backup; then
        return 0
    fi
    if [ "$AUTO_BACKUP" != "yes" ]; then
        print_warning "Automatic backup disabled. Ensure you already performed a manual backup (see https://docs.bunkerweb.io/latest/upgrading)."
        return 0
    fi
    if ! command -v bwcli >/dev/null 2>&1; then
        _upgrade_backup_failed "bwcli not found, cannot run the automatic backup." "no"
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
    if ! mkdir -p "$BACKUP_DIRECTORY"; then
        _upgrade_backup_failed "Unable to create backup directory $BACKUP_DIRECTORY." "$TEMP_STARTED"
        return 0
    fi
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
        _upgrade_backup_failed "bwcli plugin backup save failed." "$TEMP_STARTED"
        return 0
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
    # "return 0": this runs in the EXIT trap, where bash up to 5.2 gives a bare return the status of the failed exit,
    # so "set -e" would stop the cleanup before it prints the recovery steps.
    _now=$(_upgrade_installed_state) || { echo unknown; return 0; }
    if [ "$_now" = "$_BW_UPGRADE_OLD_STATE" ]; then
        echo old
    elif [ -n "$_BW_UPGRADE_NEW_BW" ] && [ "$_now" = "$_BW_UPGRADE_NEW_BW $_BW_UPGRADE_NEW_NGINX" ]; then
        echo new
    else
        echo unknown
    fi
}

# --no-api, once the new package is in place: postinstall does not start the API but leaves an enabled one enabled.
_upgrade_drop_refused_api() {
    [ "${SERVICE_API:-}" = "no" ] || return 0
    _BW_UPGRADE_RESTART=${_BW_UPGRADE_RESTART//bunkerweb-api /}
    run_cmd --return-status systemctl disable --now bunkerweb-api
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
    _require_versioned_package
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
    # postinstall runs inside the package transaction: it must know the API of this host is not wanted.
    if [ "${SERVICE_API:-}" = "no" ]; then export SERVICE_API; fi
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
    # Stop bunkerweb (drain) → api/ui → worker → scheduler LAST. Snapshot active units into
    # _BW_UPGRADE_RESTART in REVERSE order (scheduler restarts first to render templates,
    # then the worker that executes what it dispatches).
    # Skipping the snapshot would leave services down — package postinst only restarts if-active.
    print_step "Stopping services prior to upgrade"
    _BW_UPGRADE_PHASE=stopping
    for svc in bunkerweb bunkerweb-api bunkerweb-ui bunkerweb-worker bunkerweb-worker-heavy bunkerweb-scheduler; do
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
    _upgrade_drop_refused_api || _upgrade_status=$?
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
    # Self-heal a broker that an earlier installer version broke: it reconfigured the
    # shared Redis with a password and/or an evicting policy while the worker and API
    # kept defaulting to an unauthenticated redis://127.0.0.1:6379/0. Deliberately
    # narrow — an untouched distro Redis on 6379 (no requirepass, no maxmemory, so
    # nothing ever evicts) is a perfectly good broker and is left exactly as it is.
    if _broker_is_wanted && [ "$BROKER_INSTALL" != "no" ] && \
       ! grep -q '^CELERY_BROKER_URL=' /etc/bunkerweb/variables.env 2>/dev/null; then
        local _waf_conf _needs_broker="no"
        _waf_conf=$(_locate_redis_conf 2>/dev/null || true)
        if [ -n "$_waf_conf" ] && [ -f "$_waf_conf" ]; then
            if grep -qiE '^[[:space:]]*requirepass[[:space:]]' "$_waf_conf"; then
                _needs_broker="yes"
            elif grep -qiE '^[[:space:]]*maxmemory[[:space:]]' "$_waf_conf" && \
                 ! grep -qiE '^[[:space:]]*maxmemory-policy[[:space:]]+noeviction' "$_waf_conf"; then
                _needs_broker="yes"
            fi
        fi
        if [ "$_needs_broker" = "yes" ]; then
            print_step "Provisioning the dedicated job broker (the shared Redis cannot serve both roles)"
            ensure_job_broker
            # postinstall has already started the new API and workers: the broker just written needs a restart.
            run_cmd --return-status systemctl try-restart bunkerweb-api bunkerweb-worker bunkerweb-worker-heavy || _upgrade_status=$?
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

# Main installation function
main() {
    echo "========================================="
    echo "       BunkerWeb Easy Install Script"
    echo "========================================="
    echo

    check_root
    detect_os
    # tui_init right after $DISTRO_ID so every prompt (incl. continue-anyway guards) uses it.
    tui_init
    detect_architecture

    # Step 0 — deployment platform. Chosen BEFORE the host-capability gates so a
    # distro unsupported for host packages can still pick Docker.
    ask_deployment_platform

    # Host-capability gate. Docker mode checks Docker (and can install it);
    # Linux mode checks the host OS and the save-state/resume machinery (docker
    # mode never checkpoints, so it skips that entirely).
    if [ "$DOCKER_MODE" = "yes" ]; then
        check_docker_prereqs
        # Same slot check_existing_installation occupies on the Linux side:
        # adopt an existing stack's topology BEFORE ask_user_preferences would
        # prompt for an install type we can read off disk.
        _docker_check_existing_stack
    else
        check_supported_os
        # Resume detection — before check_existing_installation, which would
        # otherwise early-exit "already installed" once the package phase ran.
        _bw_state_load_and_prompt
    fi

    if [ "$_BW_START_OVER" = "yes" ]; then
        # Explicit start-over: an interrupted install left partial packages on
        # disk. Skip the "already installed" guard (check_existing_installation)
        # — the operator asked to redo the install — but still collect fresh
        # configuration and run every phase. A state file is only ever written
        # by this fresh-install path (upgrade_only never checkpoints), so a
        # discarded state file always implies an interrupted fresh install, not
        # an upgrade; running this as a non-upgrade fresh install is correct.
        print_status "Starting a fresh installation over the interrupted one."
        show_rhel_database_warning
        show_debian_database_warning
        ask_user_preferences
        check_ports
    elif [ "$_BW_RESUMING" = "yes" ]; then
        print_status "Resuming interrupted installation (completed through: ${_BW_RESUME_AFTER})."
    else
        # Docker mode never checkpoints, so _BW_START_OVER / _BW_RESUMING are
        # always "no" and docker always lands in this branch.
        [ "$DOCKER_MODE" != "yes" ] && check_existing_installation

        # upgrade_only() is the LINUX package upgrade. Docker mode sets
        # UPGRADE_SCENARIO too (later, from _docker_resolve_upgrade_scenario),
        # and must never be routed through it.
        if [ "$DOCKER_MODE" != "yes" ] && [ "$UPGRADE_SCENARIO" = "yes" ]; then
            upgrade_only
        fi

        [ "$DOCKER_MODE" != "yes" ] && show_rhel_database_warning
        [ "$DOCKER_MODE" != "yes" ] && show_debian_database_warning
        ask_user_preferences
        check_ports
    fi

    # Env vars per install type — ALWAYS runs (fresh + resume); pure variable work.
    case "$INSTALL_TYPE" in
        "manager")
            export MANAGER_MODE=yes
            export ENABLE_WIZARD=no
            ;;
        "worker")
            export WORKER_MODE=yes
            export ENABLE_WIZARD=no
            ;;
        "scheduler")
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=yes
            export SERVICE_UI=no
            ;;
        "ui")
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=no
            export SERVICE_UI=yes
            ;;
        "api")
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=no
            export SERVICE_UI=no
            export SERVICE_API=yes
            ;;
        "full"|"")
            ;;
    esac

    if [ "$ENABLE_WIZARD" = "no" ]; then
        export UI_WIZARD=no
    fi

    # Wording for the confirm screen — an in-place Docker upgrade is not an
    # install, and saying so avoids the operator thinking they are about to
    # replace a running stack from scratch.
    local _confirm_title _confirm_q _confirm_yes _confirm_cancelled
    if [ "$DOCKER_RECONFIGURATION" = "yes" ] && [ "$DOCKER_MODE" = "yes" ]; then
        _confirm_title="Replace TOTP Key"
        _confirm_q="Replace the unusable TOTP_ENCRYPTION_KEYS and recreate the Web UI in ${DOCKER_PROJECT_DIR}?"
        _confirm_yes="Replace"
        _confirm_cancelled="Reconfiguration cancelled"
        print_status "Replacing the TOTP_ENCRYPTION_KEYS in $DOCKER_PROJECT_DIR"
    elif [ "$UPGRADE_SCENARIO" = "yes" ] && [ "$DOCKER_MODE" = "yes" ]; then
        _confirm_title="Confirm Upgrade"
        _confirm_q="Upgrade the ${INSTALL_TYPE:-full} stack in ${DOCKER_PROJECT_DIR} to ${DOCKER_IMAGE_TAG}?"
        _confirm_yes="Upgrade"
        _confirm_cancelled="Upgrade cancelled"
        print_status "Upgrading BunkerWeb in $DOCKER_PROJECT_DIR to $DOCKER_IMAGE_TAG"
    else
        _confirm_title="Confirm Installation"
        _confirm_q="Install BunkerWeb $BUNKERWEB_VERSION (type: ${INSTALL_TYPE:-full}) with the chosen configuration?"
        _confirm_yes="Install"
        _confirm_cancelled="Installation cancelled"
        print_status "Installing BunkerWeb $BUNKERWEB_VERSION"
    fi
    echo

    # Interactive confirm — embed recap in dialog body (single confirm screen).
    # Skipped on resume: the configuration was already confirmed in the original run.
    if [ "$_BW_RESUMING" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ] && [ "$FORCE_INSTALL" != "yes" ]; then
        if [ "$GUM_AVAILABLE" = "yes" ]; then
            # Recap already rendered after ask_user_preferences; show only install/cancel.
            local _rc=0
            gum confirm \
                "$_confirm_q" \
                --default=true \
                --affirmative "$_confirm_yes" --negative "Cancel" \
                --prompt.foreground "#2eac68" \
                || _rc=$?
            if ! _tui_normalize_rc "$_rc"; then
                print_status "$_confirm_cancelled"
                exit 0
            fi
        elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
            # Whiptail: recap embedded in confirm body (one screen).
            local _confirm_body _summary
            _summary=$(_build_configuration_summary)
            _confirm_body="${_summary}

${_confirm_q}"
            local _lines _h _term_h _max_h
            _lines=$(printf '%s' "$_confirm_body" | awk 'END {print NR}')
            _term_h=$(tput lines 2>/dev/null || echo 24)
            _max_h=$(( _term_h - 2 ))
            [ "$_max_h" -lt 14 ] && _max_h=14
            _h=$(( _lines + 8 ))
            [ "$_h" -gt "$_max_h" ] && _h="$_max_h"
            [ "$_h" -lt 14 ] && _h=14
            if ! whiptail --backtitle "$TUI_BACKTITLE" \
                          --title "$_confirm_title" \
                          --yes-button "$_confirm_yes" --no-button "Cancel" \
                          --scrolltext \
                          --yesno "$_confirm_body" "$_h" 78; then
                print_status "$_confirm_cancelled"
                exit 0
            fi
        else
            if ! tui_yesno "$_confirm_title" "$_confirm_q" "yes"; then
                print_status "$_confirm_cancelled"
                exit 0
            fi
        fi
    fi

    # Docker mode: the operator has now confirmed the configuration (above) —
    # generate the compose stack and bring it up, then exit. The Linux-package
    # phases below are skipped entirely.
    if [ "$DOCKER_MODE" = "yes" ]; then
        docker_install_flow
        exit 0
    fi

    # Gate phase complete — persists the full config snapshot used for resume.
    [ "$_BW_RESUMING" = "yes" ] || _bw_phase_done preferences

    # The scheduler and the web UI work through the API, so a host that runs a scheduler has one unless --no-api
    # says it uses the API of another host. FULL_API_DEFERRED (saved for a resume) means that SERVICE_API=no
    # only keeps postinstall from starting it too early.
    case "${INSTALL_TYPE:-full}" in
        full|manager|scheduler)
            [ "$FULL_API_DEFERRED" = "yes" ] || SERVICE_API="${SERVICE_API:-yes}"
            export SERVICE_API
            _warn_no_local_api
            ;;
    esac

    # upgrade_only() exits earlier — everything below runs only on a FRESH install.
    # Each install phase below is checkpointed: on resume the completed phases
    # are skipped and the interrupted one re-runs from scratch (the install
    # functions are idempotent).

    if _bw_phase_pending nginx; then
        case "$DISTRO_ID" in
            "debian"|"ubuntu")
                install_nginx_debian
                ;;
            "fedora")
                install_nginx_fedora
                ;;
            "rhel"|"rocky"|"almalinux"|"centos")
                install_nginx_rhel
                ;;
        esac
        _bw_phase_done nginx
    fi

    if _bw_phase_pending crowdsec; then
        if [ "$CROWDSEC_INSTALL" = "yes" ]; then
            # CrowdSec is optional; a failure here must not abort the BunkerWeb install.
            # install_crowdsec prints actionable remediation on its failure paths.
            if ! install_crowdsec; then
                print_warning "CrowdSec setup did not complete (see messages above). Continuing with the BunkerWeb install."
            fi
        fi
        _bw_phase_done crowdsec
    fi

    if _bw_phase_pending redis; then
        if [ "$REDIS_INSTALL" = "yes" ]; then
            install_redis
        fi
        # Independent of the WAF datastore above: the Celery broker is provisioned on every
        # topology that runs a local worker, so there is one broker layout to document and
        # test rather than two. Must land before the package phase — postinstall starts the
        # worker, which reads CELERY_BROKER_URL from variables.env.
        ensure_job_broker
        _bw_phase_done redis
    fi

    if _bw_phase_pending database; then
        # Wire DATABASE_URI into variables.env BEFORE postinstall runs the scheduler.
        if [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ] || [ "$DB_INSTALL" = "external" ]; then
            install_database
        fi
        _bw_phase_done database
    fi

    if _bw_phase_pending host_config; then
        # Wire UI_HOST for every UI-bearing install. Without it the default-server-http/ui.conf
        # template is empty → /setup, /login, /logout unreachable via the BunkerWeb listener.
        case "${INSTALL_TYPE:-full}" in
            full|ui|"")
                apply_ui_host_config
                # Custom API listener bind (full + --api): pre-seed api.env so postinstall keeps it.
                if [ "${SERVICE_API:-no}" = "yes" ] && { [ -n "$API_LISTEN_ADDR_INPUT" ] || [ -n "$API_LISTEN_PORT_INPUT" ]; }; then
                    write_default_api_env_template /etc/bunkerweb/api.env
                    if [ -n "$API_LISTEN_ADDR_INPUT" ]; then set_config_kv /etc/bunkerweb/api.env "LISTEN_ADDR" "$API_LISTEN_ADDR_INPUT"; fi
                    if [ -n "$API_LISTEN_PORT_INPUT" ]; then set_config_kv /etc/bunkerweb/api.env "LISTEN_PORT" "$API_LISTEN_PORT_INPUT"; fi
                fi
                ;;
            manager)
                if [ "${SERVICE_UI:-yes}" != "no" ] || [ "${MANAGER_UI_DEFERRED:-no}" = "yes" ]; then
                    apply_ui_host_config
                fi
                ;;
            scheduler)
                # Pre-create templates so postinst's minimal versions don't win (writers are idempotent).
                write_default_variables_env_template /etc/bunkerweb/variables.env
                write_default_scheduler_env_template /etc/bunkerweb/scheduler.env
                # Persist --instances / --dns-resolvers / --api-https (no configure_* runs for scheduler-only).
                set_config_kv /etc/bunkerweb/variables.env "SERVER_NAME" ""
                if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/variables.env "BUNKERWEB_INSTANCES" "$BUNKERWEB_INSTANCES_INPUT"
                fi
                if [ -n "$DNS_RESOLVERS_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/variables.env "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
                fi
                if [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
                    set_config_kv /etc/bunkerweb/variables.env "API_LISTEN_HTTPS" "yes"
                fi
                # Redis/CrowdSec → variables.env (else `--scheduler-only --redis` would silently drop USE_REDIS).
                apply_optional_integrations /etc/bunkerweb/variables.env
                ;;
            api)
                # api.env template carries the FastAPI/biscuit/TLS commented docs the postinst's minimal file lacks.
                write_default_variables_env_template /etc/bunkerweb/variables.env
                write_default_api_env_template /etc/bunkerweb/api.env
                if [ -n "$API_LISTEN_ADDR_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/api.env "LISTEN_ADDR" "$API_LISTEN_ADDR_INPUT"
                fi
                if [ -n "$API_LISTEN_PORT_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/api.env "LISTEN_PORT" "$API_LISTEN_PORT_INPUT"
                fi
                # FastAPI rate limiter reads USE_REDIS/REDIS_HOST from variables.env.
                apply_optional_integrations /etc/bunkerweb/variables.env
                ;;
        esac

        # Pre-create UI admin in ui.env BEFORE bunkerweb-ui starts (gunicorn pre-fork picks it up).
        # Manager's deferred-start path goes through start_manager_ui below. Idempotent.
        if [ "$UI_ADMIN_CREATE" = "yes" ] \
            && { [ "$INSTALL_TYPE" = "full" ] || [ "$INSTALL_TYPE" = "ui" ] || [ -z "$INSTALL_TYPE" ]; }; then
            create_ui_admin_user
        fi
        _bw_phase_done host_config
    fi

    # Prevent postinstall from starting services we still need to configure.
    # ALWAYS runs (fresh + resume): SERVICE_SCHEDULER/SERVICE_BUNKERWEB are
    # unconditionally re-derived here every run, so their state-file values are
    # never read. SERVICE_API/SERVICE_UI/FULL_API_DEFERRED ARE persisted (in
    # _BW_STATE_VARS) and honoured on resume, which preserves --no-api and a
    # deferred API start across an interrupt — so they must stay in _BW_STATE_VARS.
    local _defer_api="no"
    if [ "$INSTALL_TYPE" = "manager" ]; then
        export SERVICE_SCHEDULER=no
        _defer_api="yes"
        # Defer UI start when admin creds / self-signed TLS still to provision.
        if [ "$UI_ADMIN_CREATE" = "yes" ] || [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
            export SERVICE_UI=no
            MANAGER_UI_DEFERRED="yes"
        fi
    elif [ "$INSTALL_TYPE" = "worker" ]; then
        export SERVICE_BUNKERWEB=no
    elif [ "$INSTALL_TYPE" = "full" ] || [ -z "$INSTALL_TYPE" ]; then
        # Only defer start if we have config to apply.
        if [ -n "$DNS_RESOLVERS_INPUT" ] || [ -n "$API_LISTEN_HTTPS_INPUT" ] || [ -n "$REDIS_HOST_INPUT" ] || [ "$REDIS_INSTALL" = "yes" ] || [ -n "$REDIS_PORT_INPUT" ] || [ -n "$REDIS_DATABASE_INPUT" ] || [ -n "$REDIS_USERNAME_INPUT" ] || [ -n "$REDIS_PASSWORD_INPUT" ] || [ -n "$REDIS_SSL_INPUT" ] || [ -n "$REDIS_SSL_VERIFY_INPUT" ] || [ "$CROWDSEC_INSTALL" = "yes" ] || [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ] || [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ] || [ "$DB_INSTALL" = "external" ]; then
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=no
            FULL_START_DEFERRED="yes"
            _defer_api="yes"
        fi
    fi

    # Defer the API too — it boots after DSN/Redis settings land in variables.env.
    if [ "$_defer_api" = "yes" ] && [ "${SERVICE_API:-}" = "yes" ]; then
        FULL_API_DEFERRED="yes"
        export SERVICE_API=no
    fi

    if _bw_phase_pending package; then
        case "$DISTRO_ID" in
            "debian"|"ubuntu")
                install_bunkerweb_debian
                ;;
            "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
                install_bunkerweb_rpm
                ;;
        esac
        _bw_phase_done package
    fi

    # UI_HOST + MULTISITE already written pre-install via apply_ui_host_config;
    # postinstall.sh:189 skips its own template on populated variables.env.

    if _bw_phase_pending configure; then
        if [ "$INSTALL_TYPE" = "manager" ]; then
            configure_manager_api_defaults
            if [ "$MANAGER_UI_DEFERRED" = "yes" ]; then
                unset SERVICE_UI
                start_manager_ui
            elif [ "$UI_ADMIN_CREATE" = "yes" ] || [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
                # Hardening opted in via flags after UI started — apply + restart.
                start_manager_ui
            fi
        elif [ "$INSTALL_TYPE" = "worker" ]; then
            configure_worker_api_whitelist
        elif [ "$INSTALL_TYPE" = "full" ] || [ -z "$INSTALL_TYPE" ]; then
            configure_full_config
        fi

        if [ "$CROWDSEC_INSTALL" = "yes" ]; then
            run_cmd systemctl restart crowdsec
            sleep 2
            systemctl status crowdsec --no-pager -l || print_warning "CrowdSec may not be running"
        fi
        _bw_phase_done configure
    fi

    show_final_info
    # Install finished — wipe the (secret-bearing) state file.
    _bw_state_clear
}

main "$@"
