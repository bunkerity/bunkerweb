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

if [ -d /etc/nginx ]; then
    output_path="/etc/nginx_backup_$(date +%s)"
    echo "ℹ️ Copy /etc/nginx to $output_path"
    do_and_check_cmd cp -R /etc/nginx "$output_path"
fi

# fpm embeds this script in preinst/%pre, before old postrm/%postun can run.
case "${1:-}" in
    upgrade) upgrade=yes ;;
    install) upgrade=no; [ -n "${2:-}" ] && upgrade=yes ;;
    [0-9]*) upgrade=no; [ "$1" -gt 1 ] && upgrade=yes ;;
    *) exit 0 ;;
esac

# A reinstall keeps its data snapshot but starts the services like a fresh installation (see postinstall).
reinstall=no
if [ "${1:-}" = install ] && [ -n "${2:-}" ]; then
    reinstall=yes
fi

# Every unit that touches the database or the files restored below. The two workers are new in 1.7: an upgrade
# from 1.6 still has the old unit files here, so a unit systemd does not know is skipped, not a failure.
units=(bunkerweb bunkerweb-scheduler bunkerweb-worker bunkerweb-worker-heavy bunkerweb-ui bunkerweb-api)

umask 077
backup_dir=/var/backups/bunkerweb
do_and_check_cmd mkdir -p "$backup_dir"
do_and_check_cmd chown root:root "$backup_dir"
do_and_check_cmd chmod 0700 "$backup_dir"
stage=$(mktemp -d "$backup_dir/.transaction.XXXXXX") || exit 1
echo "$upgrade" > "$stage/upgrade" || exit 1
if [ "$reinstall" = yes ]; then
    do_and_check_cmd touch "$stage/reinstall"
fi

if [ "$upgrade" = yes ]; then
    # An upgrade from 1.5.12 or older must enable the scheduler. The flag lives in the root-only transaction, never in
    # /var/tmp where any local user could plant it.
    if [ -f /usr/share/bunkerweb/VERSION ]; then
        version=$(cat /usr/share/bunkerweb/VERSION)
        if command -v dpkg >/dev/null 2>&1 && dpkg --compare-versions "$version" le "1.5.12"; then
            do_and_check_cmd touch "$stage/enable_scheduler"
        fi
    fi
    # Record all states before stopping any unit; stop wrappers may stop sibling units.
    if command -v systemctl >/dev/null 2>&1; then
        for service in "${units[@]}"; do
            if systemctl is-active --quiet "$service"; then
                echo "$service" >> "$stage/active" || exit 1
            fi
        done
        for service in "${units[@]}"; do
            unit_absent "$service" && continue
            systemctl stop "$service"
            rc=$?
            if [ "$rc" -ne 0 ]; then
                echo "❌ Could not stop $service (exit $rc); aborting the upgrade." >&2
                exit "$rc"
            fi
        done
    fi
    # /etc/bunkerweb and /var/lib/bunkerweb belong to nginx: a symbolic link planted there would make root copy any file
    # it can read into the snapshot, and the restore would hand that copy back to nginx. A link is skipped, and cp -P
    # copies a link that appears after the test as a link, which is dropped below.
    for name in variables.env scheduler.env worker.env ui.env api.env api.yml; do
        if [ -L "/etc/bunkerweb/$name" ]; then
            echo "⚠️ /etc/bunkerweb/$name is a symbolic link: it is not part of the upgrade snapshot" >&2
        elif [ -f "/etc/bunkerweb/$name" ]; then
            do_and_check_cmd cp -P -- "/etc/bunkerweb/$name" "$stage/$name"
            if [ -L "$stage/$name" ] || [ ! -f "$stage/$name" ]; then
                rm -f -- "$stage/$name"
                echo "⚠️ /etc/bunkerweb/$name changed under the snapshot: it is not part of the upgrade snapshot" >&2
            else
                do_and_check_cmd chown root:root "$stage/$name"
                do_and_check_cmd chmod 0600 "$stage/$name"
            fi
        fi
    done
    if [ -L /var/lib/bunkerweb/db.sqlite3 ]; then
        echo "⚠️ /var/lib/bunkerweb/db.sqlite3 is a symbolic link: it is not part of the upgrade snapshot" >&2
    elif [ -f /var/lib/bunkerweb/db.sqlite3 ]; then
        # SQLite's online backup includes committed WAL pages; no application Python is needed.
        do_and_check_cmd sqlite3 -batch -bail -readonly /var/lib/bunkerweb/db.sqlite3 ".timeout 5000" ".backup '$stage/db.sqlite3'"
        check=$(sqlite3 -batch -bail -readonly "$stage/db.sqlite3" 'PRAGMA quick_check;') || exit 1
        if [ "$check" != ok ]; then
            echo "❌ Invalid SQLite upgrade snapshot: $check" >&2
            exit 1
        fi
        do_and_check_cmd chmod 0600 "$stage/db.sqlite3"
    fi
fi

# Publish only a complete, validated snapshot. Quarantine flat backups before the
# old package's immutable postrm/%postun can overwrite them on the first transition.
previous=$(mktemp -d "$backup_dir/previous.XXXXXX") || exit 1
if [ -d "$backup_dir/transaction" ]; then
    do_and_check_cmd mv "$backup_dir/transaction" "$previous/transaction"
fi
for name in variables.env scheduler.env worker.env ui.env api.env api.yml db.sqlite3; do
    if [ -f "$backup_dir/$name" ]; then
        do_and_check_cmd chmod 0600 "$backup_dir/$name"
        do_and_check_cmd mv "$backup_dir/$name" "$previous/$name"
    fi
    # /var/tmp is world-writable: move the file into the root-only directory first and only then change its mode,
    # so a link someone left there is never followed.
    if [ -f "/var/tmp/$name" ] && [ ! -L "/var/tmp/$name" ]; then
        do_and_check_cmd mv "/var/tmp/$name" "$previous/legacy-$name"
        if [ -L "$previous/legacy-$name" ]; then
            rm -f -- "$previous/legacy-$name"
        else
            do_and_check_cmd chmod 0600 "$previous/legacy-$name"
        fi
    fi
done
do_and_check_cmd mv "$stage" "$backup_dir/transaction"
