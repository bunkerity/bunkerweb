#!/bin/bash

# Sourced as root by the Linux wrappers and by postinstall.sh.
#
# /etc/bunkerweb, /var/tmp/bunkerweb, /var/run/bunkerweb, /var/log/bunkerweb, /var/cache/bunkerweb and
# /var/lib/bunkerweb belong to the nginx account, and nginx can plant a symbolic link in every one of them (and swap
# /var/tmp/bunkerweb itself, since /var/tmp is sticky and nginx owns the entry). A root `> file`, `touch`, `chown` or
# `chmod` aimed at such a path follows the link and acts on whatever it points at. Everything root creates there goes
# through these helpers instead: a file is built in a directory only root can enter, then renamed over the target
# (rename never follows a link at the destination), and a directory is only handed to nginx while root still owns it.

function bw_fs_warn() {
    if declare -F log >/dev/null 2>&1; then
        log "SYSTEMCTL" "⚠️" "$*" >&2
    else
        echo "⚠️ $*" >&2
    fi
}

# bw_not_links <path>...: prints the paths that are not symbolic links, one per line. A link is reported and left out:
# a recursive chown on a link re-owns the link itself, and the wrappers trust a link only while root owns it.
function bw_not_links() {
    local path
    for path in "$@"; do
        if [ -L "$path" ]; then
            bw_fs_warn "$path is a symbolic link, leaving it and its target as they are"
        else
            echo "$path"
        fi
    done
}

# bw_chown_tree <owner:group> <dir>: the recursive chown for a tree nginx can write in. Every entry that is not a link is
# re-owned without following anything; a symbolic link is left alone (re-owning one would make it nginx's, and a link
# is trusted only while root owns it), and so is a file with more than one hard link: nginx can hard-link any file it
# may read and write into its own tree, and chown -R would hand that file's inode to nginx. -execdir runs chown from
# the directory find is traversing, so a directory swapped for a link during the walk is not entered by name. find refuses
# -execdir while PATH holds an empty or relative entry, so this one command only gets the absolute ones.
function bw_chown_tree() {
    local owner="$1" dir="$2"
    [ -d "$dir" ] || return 0
    local entries entry path=""
    IFS=: read -ra entries <<< "$PATH"
    for entry in "${entries[@]}"; do
        [[ $entry == /* ]] && path+="${path:+:}$entry"
    done
    PATH="$path" find "$dir" \( -type d -o \( ! -type l -links 1 \) \) -execdir chown -h "$owner" -- {} +
}

# bw_write_file <dest> <mode> <owner:group>: content on stdin. Replaces <dest> whatever it is, symlink included.
function bw_write_file() {
    local dest="$1" mode="$2" owner="$3" parent stage rc=1
    # The staging directory sits next to the directory that holds <dest>, on the same filesystem, so the final step is
    # a rename. Its parent (/etc, /var/tmp, /var/lib) is not writable by nginx, or sticky in the case of /var/tmp.
    parent=$(dirname -- "$(dirname -- "$dest")")
    stage=$(mktemp -d "$parent/.bw-stage.XXXXXX") || return 1
    if (umask 077 && cat > "$stage/file") \
        && chown "$owner" "$stage/file" \
        && chmod "$mode" "$stage/file" \
        && mv -fT -- "$stage/file" "$dest"; then
        rc=0
    fi
    rm -rf -- "$stage"
    return $rc
}

# bw_write_file_as_nginx <dest> <mode>: content on stdin, for a file inside a directory whose own entry nginx can swap
# (/var/tmp/bunkerweb: /var/tmp is sticky and nginx owns that entry). bw_write_file renames as root, and a root rename
# resolves the directory again at that moment: a link put there after bw_ensure_dir has checked would carry the file
# into a root-owned directory. The staging file and the rename run with nginx's credentials instead, so a swap can only
# redirect the write to places nginx could already write. The result is owned by nginx:nginx, the account that reads it.
# Fails (and writes nothing) when neither setpriv nor runuser exists: there is no root fallback.
function bw_write_file_as_nginx() {
    local dest="$1" mode="$2"
    # The script is for the inner sh: its variables expand there, from the arguments that follow it.
    # shellcheck disable=SC2016
    bw_as_nginx sh -c '
        dest=$1 mode=$2
        stage=$(mktemp "$(dirname -- "$dest")/.bw-stage.XXXXXX") || exit 1
        if (umask 077 && cat > "$stage") && chmod "$mode" "$stage" && mv -fT -- "$stage" "$dest"; then
            exit 0
        fi
        rm -f -- "$stage"
        exit 1
    ' sh "$dest" "$mode"
}

# bw_copy_file <src> <dest> <mode> <owner:group>: <src> must be a file root controls (a snapshot, not an nginx path).
function bw_copy_file() {
    local src="$1" dest="$2" mode="$3" owner="$4" parent stage rc=1
    parent=$(dirname -- "$(dirname -- "$dest")")
    stage=$(mktemp -d "$parent/.bw-stage.XXXXXX") || return 1
    if cp -- "$src" "$stage/file" \
        && chown "$owner" "$stage/file" \
        && chmod "$mode" "$stage/file" \
        && mv -fT -- "$stage/file" "$dest"; then
        rc=0
    fi
    rm -rf -- "$stage"
    return $rc
}

# bw_create_file <dest> <mode> <owner:group>: content on stdin. Keeps a regular file that is already there; a missing
# path, a dangling symlink or anything that is not a file is replaced.
function bw_create_file() {
    local dest="$1"
    if [ -f "$dest" ]; then
        cat > /dev/null
        return 0
    fi
    if [ -L "$dest" ]; then
        bw_fs_warn "$dest is a symbolic link to nothing usable, replacing it"
    fi
    bw_write_file "$@"
}

# The account the runtime directories belong to, and the uid a link must have to be trusted. Plain variables, set after
# sourcing, so a test can name accounts that exist on its host.
bw_nginx_user=nginx
bw_link_owner_uid=0

# bw_as_nginx <command...>: runs the command with nginx's credentials. A mode change made this way can only reach files
# nginx could already chmod itself, so a path nginx swaps for a link between the check and the chmod gains it nothing.
# Never falls back to running the command as root.
function bw_as_nginx() {
    if command -v setpriv >/dev/null 2>&1; then
        setpriv "--reuid=$bw_nginx_user" "--regid=$bw_nginx_user" --init-groups --inh-caps=-all -- "$@"
    elif command -v runuser >/dev/null 2>&1; then
        runuser -u "$bw_nginx_user" -- "$@"
    else
        bw_fs_warn "neither setpriv nor runuser is available, cannot run $1 as $bw_nginx_user"
        return 1
    fi
}

# bw_nginx_chmod <mode> <path>...: chmod on paths inside nginx's own directories, run as nginx (see bw_as_nginx).
# A failure (a path nginx does not own, a path that vanished) is reported and never stops the caller.
function bw_nginx_chmod() {
    bw_as_nginx chmod "$@" || bw_fs_warn "could not set mode $1 on ${*:2}"
    return 0
}

# bw_ensure_dir <dir> [mode]: a runtime directory owned by nginx. Never re-owns one that exists: if nginx owns it, it is
# already right (postinstall.sh sets the modes), and root must not chown or chmod it through a link nginx may have put
# there. A directory root still owns (left by an interrupted creation) is repaired, since nginx cannot swap it.
# A link is accepted only when it points at a directory nginx owns (an administrator moving the data elsewhere): root
# would otherwise keep writing into whatever directory the link names. The target is judged with `stat -L` (a plain
# stat reports the link's own owner), and the link itself must belong to root: nginx owns its entry in the sticky
# /var/tmp and could re-point a link of its own between this check and the write that follows. Returns 1 for any
# other link.
function bw_ensure_dir() {
    local dir="$1" mode="${2:-}"
    if [ -L "$dir" ]; then
        if [ -d "$dir" ] \
            && [ "$(stat -c %u -- "$dir")" = "$bw_link_owner_uid" ] \
            && [ "$(stat -L -c %U -- "$dir")" = "$bw_nginx_user" ]; then
            return 0
        fi
        bw_fs_warn "$dir is a symbolic link that is not root's, or does not point at a directory nginx owns: refusing to use it, remove the link"
        return 1
    fi
    if [ -d "$dir" ]; then
        if [ -O "$dir" ]; then
            [ -z "$mode" ] || chmod "$mode" "$dir"
            chown -h nginx:nginx "$dir"
        fi
        return 0
    fi
    if [ -e "$dir" ]; then
        bw_fs_warn "$dir exists and is not a directory"
        return 1
    fi
    mkdir -p -- "$(dirname -- "$dir")" || return 1
    # mkdir fails when something appeared in the meantime, a symlink included. The mode comes first and the owner
    # last: until the chown, the directory is root's and nobody can swap it.
    mkdir -- "$dir" || return 1
    [ -z "$mode" ] || chmod "$mode" "$dir" || return 1
    chown -h nginx:nginx "$dir"
}
