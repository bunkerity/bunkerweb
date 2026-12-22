#!/bin/bash

# Function to run a command and check its return code
function do_and_check_cmd() {
    output=$("$@" 2>&1)
    ret=$?
    if [ $ret -ne 0 ]; then
        echo "❌ Error from command: $*"
        echo "$output"
        exit $ret
    else
        echo "✔️ Success: $*"
        echo "$output"
    fi
}

# Reload systemd configuration
function reload_systemd() {
    if command -v systemctl >/dev/null 2>&1; then
        do_and_check_cmd systemctl daemon-reload
        do_and_check_cmd systemctl reset-failed
    else
        echo "ℹ️ Systemd not found, skipping reload."
    fi
}

# Remove directories or files if they exist
function remove_path() {
    path=$1
    description=$2

    if [ -e "$path" ]; then
        echo "ℹ️ Removing $description ($path)"
        do_and_check_cmd rm -rf "$path"
    else
        echo "ℹ️ $description ($path) does not exist. Skipping."
    fi
}

function print_leftover_hint() {
    echo "ℹ️ Logs and upgrade backups are NEVER auto-removed."
    echo "ℹ️   Logs:    rm -rf /var/log/bunkerweb"
    echo "ℹ️   Backups: rm -rf /var/backups/bunkerweb; rm -f /var/tmp/bunkerweb_upgrade"
}

# Perform actions for package removal
function remove() {
    echo "ℹ️ Package is being uninstalled"

    # Tighten any backups left 0644 by pre-fix versions (legacy /var/tmp + current dir).
    if [ -d /var/backups/bunkerweb ]; then
        do_and_check_cmd find /var/backups/bunkerweb -maxdepth 1 -type f -exec chmod 0600 {} +
    fi
    # /var/tmp is world-writable and chmod follows links: a link left under one of these names would make root change
    # its target. Only a regular file root owns is touched; the sticky bit keeps anyone else from swapping it between
    # the test and the chmod. safe-fs.sh is not sourced here: the package manager has already removed it.
    for legacy_name in variables.env ui.env scheduler.env api.env api.yml db.sqlite3; do
        if [ ! -L "/var/tmp/$legacy_name" ] && [ -f "/var/tmp/$legacy_name" ] && [ -O "/var/tmp/$legacy_name" ]; then
            chmod 0600 "/var/tmp/$legacy_name" 2>/dev/null || true
        fi
    done

    # Units were stopped by prerm/%preun; vendor files belong to the package manager.
    reload_systemd

    # /etc, /var/lib, /var/log, /var/backups/bunkerweb preserved (Fedora Packaging Guidelines).
    remove_path "/usr/share/bunkerweb" "application files"
    remove_path "/var/tmp/bunkerweb" "temporary files"
    remove_path "/var/run/bunkerweb" "runtime files"
    remove_path "/var/cache/bunkerweb" "cache files"
    remove_path "/usr/bin/bwcli" "CLI binary"

    echo "ℹ️ BunkerWeb successfully uninstalled"
    echo "ℹ️ Preserved: /etc/bunkerweb, /var/lib/bunkerweb"
    echo "ℹ️ To purge configs + data run: rm -rf /etc/bunkerweb /var/lib/bunkerweb"
    print_leftover_hint
}

# Check for root privileges
if [ "$(id -u)" -ne 0 ]; then
    echo "❌ This script must be run as root"
    exit 1
fi

# Detect operating system
DISTRO_ID=""

# First try /etc/os-release as it's most commonly available
if [ -f /etc/os-release ]; then
    # Source the file to get variables directly
    # shellcheck disable=SC1091
    . /etc/os-release
    DISTRO_ID=$(echo "$ID" | tr '[:upper:]' '[:lower:]')
    echo "ℹ️ Detected OS from /etc/os-release: $DISTRO_ID"
# Check for Red Hat specific file
elif [ -f /etc/redhat-release ]; then
    DISTRO_ID="redhat"
    echo "ℹ️ Detected Red Hat-based system from /etc/redhat-release"
# Try lsb_release if other methods didn't work
elif command -v lsb_release >/dev/null 2>&1; then
    DISTRO_ID=$(lsb_release -is 2>/dev/null | tr '[:upper:]' '[:lower:]')
    echo "ℹ️ Detected OS from lsb_release: $DISTRO_ID"
else
    echo "❌ Unable to detect operating system"
    exit 1
fi

# Support only Red Hat-based systems
if [[ "$DISTRO_ID" == "redhat" ]] || [[ "$DISTRO_ID" == "centos" ]] ||
   [[ "$DISTRO_ID" == "fedora" ]] || [[ "$DISTRO_ID" == "rocky" ]] ||
   [[ "$DISTRO_ID" == "almalinux" ]] || [[ "$DISTRO_ID" == "rhel" ]]; then
    echo "ℹ️ Running on $DISTRO_ID"
else
    echo "❌ Unsupported operating system: $DISTRO_ID"
    exit 1
fi

# Handle script arguments
case "$1" in
    0)
        # Final uninstall. RPM scriptlets only ever pass 0 (uninstall) or 1 (upgrade);
        # purge is manual on RPM (see print_leftover_hint).
        remove
        ;;
    1)
        # The new pre-install hook owns the current transaction snapshot.
        ;;
    *)
        echo "❌ Invalid argument"
        exit 1
        ;;
esac
