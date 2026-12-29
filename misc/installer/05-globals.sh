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
            stopping | installing | installed) _upgrade_restart_stopped ;;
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
DEFAULT_BUNKERWEB_VERSION="1.6.21~rc1"
# Mutable effective version (can be overridden by --version)
BUNKERWEB_VERSION="$DEFAULT_BUNKERWEB_VERSION"
BUNKERWEB_VERSION_EXPLICIT="no"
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
    # 1.6.13: Fedora 43/44 still lack 1.30.4, so they ship 1.30.3.
    [1.6.13]="1.30.3"
    # 1.6.17: Fedora 43/44 still lack 1.30.6, so they ship 1.30.5.
    [1.6.17]="1.30.5"
    # 1.6.18: Fedora 43/44/45 build against the vendored 1.30.6 tree.
    [1.6.18]="1.30.6"
    # 1.6.19: Fedora 43/44/45 lack 1.30.8, so 44/45 ship 1.30.7 (43 is overridden below).
    [1.6.19]="1.30.7"
    # 1.6.20: Fedora 44/45 lack 1.30.9, so they ship 1.30.8.
    [1.6.20]="1.30.8"
)
# Fedora 43 only, 1.6.19 and earlier: its stable updates repo shipped 1.30.6 while 44/45 had 1.30.7.
# Fedora 43 is no longer supported from 1.6.20 (its repositories stop at 1.30.6); the entry stays so
# that installing 1.6.19 on Fedora 43 keeps resolving the NGINX version its package was built against.
declare -A _NGINX_VERSION_BY_BW_FEDORA_43=(
    [1.6.19]="1.30.6"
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
DOCKER_IMAGE_TAG_EXPLICIT="no"
DOCKER_PROJECT_DIR=""              # dir that receives docker-compose.yml + .env
DOCKER_COMPOSE_FILE=""             # $DOCKER_PROJECT_DIR/docker-compose.yml
DOCKER_ENV_FILE=""                 # $DOCKER_PROJECT_DIR/.env
DOCKER_CROWDSEC_FLAG=""            # last explicit CrowdSec choice
DOCKER_CROWDSEC_SAVED="no"         # older stacks have neither marker
DOCKER_APPSEC_SAVED="no"
DOCKER_CROWDSEC_CUSTOM="no"        # operator-owned settings in .env
DOCKER_SYSLOG=""                   # "yes" | "no" — resolved local Web UI log collection
DOCKER_SYSLOG_EXPLICIT="no"        # "yes" when --syslog/--no-syslog was passed
DOCKER_SYSLOG_SAVED=""             # valid BW_INSTALL_SYSLOG value loaded from an existing .env
DOCKER_SYSLOG_PREVIOUS=""          # effective state of an existing stack
DOCKER_SYSLOG_CHANGED="no"         # desired state differs from the existing stack
DOCKER_SYSLOG_STALE="no"           # managed collector topology contradicts stored state
DOCKER_SYSLOG_COMPOSE_MANAGED="no" # generated collector topology found during legacy detection
DOCKER_SYSLOG_CONFIG_PRESERVE="no" # keep an existing collector config during an upgrade/reconfigure
DOCKER_SYSLOG_CONTAINER_ID=""      # targeted old collector container captured before a disable
DOCKER_SYSLOG_FILE=""              # $DOCKER_PROJECT_DIR/syslog-ng.conf
DOCKER_OVERWRITE_EXISTING="no"     # --overwrite-compose: back up + overwrite existing files
DOCKER_AUTO_INSTALL=""             # "yes" (--install-docker): install Docker if missing, no prompt
DOCKER_NEED_INSTALL="no"           # "yes" when check_docker_prereqs deferred a Docker install to after the confirm
DOCKER_PULL="yes"                  # --no-pull sets this to "no"
DOCKER_PULL_EXPLICIT="no"          # --no-pull was explicitly requested
DOCKER_WAIT_TIMEOUT=600            # seconds to wait for the stack to become healthy and stable
DOCKER_DB_PASSWORD_GENERATED=""    # bunkerweb-user password of the bundled database (operator-set or generated)
DOCKER_DB_ENGINE=""                # full/manager database: mariadb (default) | mysql | postgresql | external
DOCKER_DB_ENGINE_INSTALLED=""      # BW_DB_ENGINE of an existing stack; "" = none recorded = mariadb
DOCKER_TOTP_KEY_GENERATED=""       # TOTP_ENCRYPTION_KEYS value
DOCKER_API_TOKEN_GENERATED=""      # API_TOKEN value (generated for full/ui/api, prompted for manager/worker/scheduler)
DOCKER_FLASK_SECRET_GENERATED=""   # UI FLASK_SECRET value
DOCKER_DATABASE_URI=""             # external DATABASE_URI (scheduler/ui/api types; full/manager with --database external)
DOCKER_DATABASE_URI_EXPLICIT="no"  # "yes" when --database-uri / BW_DATABASE_URI was given on this run
DOCKER_DATABASE_URI_STORED=""      # DATABASE_URI of the existing .env, kept even when this run gives another one
DOCKER_DB_REPLACED="no"            # "yes" when a same-version re-run replaces the stored DATABASE_URI
API_USERNAME_INPUT=""              # FastAPI admin username (api docker type)
API_PASSWORD_INPUT=""              # FastAPI admin password (api docker type)
# Host ports published by the generated stack. Override (--http-port etc.) so
# several stacks can co-exist on one host (e.g. a manager plus several workers
# in one test VM, one folder each).
# These start EMPTY on purpose: _docker_load_existing_env reuses the ports of an
# existing stack, and it can only tell "operator passed --http-port" from "the
# default kicked in" while the unset value is empty. _docker_default_ports fills
# whatever is still empty afterwards with the standalone-deploy defaults.
DOCKER_FLAGS=()
declare -A DOCKER_SAVED=()
DOCKER_SETTINGS_CHANGE=""
DOCKER_FASTAPI_REQUESTED=""        # Explicit full-stack toggle, including retries after a timeout
DOCKER_LISTENER_CONFLICT=""
DOCKER_REDIS=""                    # redis | valkey | external | off | empty (original private service)
DOCKER_REDIS_REQUESTED=no
DOCKER_HTTP_PORT=""                # bunkerweb HTTP      (container 8080) — default 80
DOCKER_HTTPS_PORT=""               # bunkerweb HTTPS+QUIC (container 8443 tcp+udp) — default 443
DOCKER_API_PORT=""                 # worker API (5000, or 5443 with --api-https)
DOCKER_UI_PORT=""                  # manager/ui Web UI   (container 7000) — default 7000
DOCKER_FASTAPI_PORT=""             # api FastAPI service (container 8888) — default 8888

# ---------------------------------------------------------------------------
# Docker upgrade path — set when an existing stack generated by this script is
# found in DOCKER_PROJECT_DIR. The stack is then upgraded in place (new image
# tag, pull, recreate) instead of being generated from scratch.
# ---------------------------------------------------------------------------
DOCKER_STACK_DETECTED="no"         # "yes" when DOCKER_PROJECT_DIR holds a stack this script generated
DOCKER_RECONFIGURATION="no"        # same-version service, TOTP key or database connection changes
DOCKER_PROJECT_NAME=""             # COMPOSE_PROJECT_NAME pinned from an existing .env — NEVER recomputed
_DOCKER_LOOKUP_ERROR=""            # why the last ownership lookup (containers, volume) of the exported project name failed
DOCKER_INSTALLED_TAG=""            # BW_TAG currently recorded in the existing .env
DOCKER_INSTALLED_VERSION=""        # version actually reported by the running containers
DOCKER_COMPOSE_RENDER_MODE=""      # "rerender" | "preserve" — decided by _docker_check_existing
_BW_RECORDED_TYPE=""               # install type read back from the .env header marker
_BW_RECORDED_COMPOSE_SHA256=""     # checksum of docker-compose.yml as this script last wrote it
_BW_RECORDED_SYSLOG_SHA256=""      # checksum of syslog-ng.conf as this script last wrote it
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
    REDIS_MAXMEMORY_MB REDIS_MAXMEMORY_POLICY DB_INSTALL DB_NAME_INPUT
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
