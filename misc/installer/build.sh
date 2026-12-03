#!/bin/sh
# Join the installer parts into the single release script.
#
# Usage: sh misc/installer/build.sh [OUT]
#
# Contract:
#   - The parts are the files matching [0-9][0-9]-*.sh next to this script, taken in LC_ALL=C order.
#     The build fails if there are none.
#   - The output is the parts in that order with exactly one empty line between consecutive
#     parts and none after the last. Each part therefore carries no trailing blank line.
#   - The build fails, and writes nothing, if a part is empty or does not end with a newline.
#   - OUT defaults to dist/install-bunkerweb.sh next to this script. Parent directories are created.
#   - OUT is taken verbatim, by parameter expansion only (no command substitution, which would strip a trailing
#     newline): its name is the text after the last "/", its directory the text before it, "." if there is no "/".
#     The build fails before it creates anything if the name is empty (OUT ends in "/" or is empty), "." or "..".
#   - OUT must not be a directory, before or after its parent directories are created (OUT=new-dir/..
#     only resolves to one once new-dir exists). The build fails before it writes the output.
#   - OUT may start with a dash: every command that receives it or its directory takes "--".
#   - The output is written to <OUT's directory>/<private mktemp -d>/<name of OUT>, made mode 0644, then
#     moved into place with "mv -f -- <file> <OUT's directory>/". The destination is a directory, so mv renames
#     the file to <OUT's directory>/<name of OUT>: it replaces a regular file and fails if that path became
#     a directory since the checks above (a concurrent build of OUT=dir/x), instead of nesting the file inside it.
#     The private directory is removed on exit, so nothing is left behind on success or failure.
#   - The output is deterministic: no date, git, host or path data goes into it.
#   - Nothing is printed on success.
set -eu
export LC_ALL=C

dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
out=${1-$dir/dist/install-bunkerweb.sh}

set -- "$dir"/[0-9][0-9]-*.sh
if [ ! -f "$1" ]; then
    echo "build.sh: no parts matching [0-9][0-9]-*.sh in $dir" >&2
    exit 1
fi

for part in "$@"; do
    if [ ! -s "$part" ]; then
        echo "build.sh: $part is missing or empty" >&2
        exit 1
    fi
    if [ $(($(tail -c 1 -- "$part" | wc -l))) -ne 1 ]; then
        echo "build.sh: $part does not end with a newline" >&2
        exit 1
    fi
done

base=${out##*/}
case $base in
'' | . | ..)
    echo "build.sh: OUT must name a file, not end in '/', '.' or '..' or be empty" >&2
    exit 1
    ;;
esac
case $out in
*/*) outdir=${out%/*} ;;
*) outdir=. ;;
esac
if [ -z "$outdir" ]; then
    outdir=/
fi

if [ -d "$out" ]; then
    echo "build.sh: $out is a directory" >&2
    exit 1
fi

mkdir -p -- "$outdir"
if [ -d "$out" ]; then
    echo "build.sh: $out is a directory" >&2
    exit 1
fi
tmpd=
trap 'if [ -n "$tmpd" ]; then rm -rf -- "$tmpd"; fi' EXIT HUP INT TERM
tmpd=$(mktemp -d -- "$outdir/.install-bunkerweb.build.XXXXXX")
tmp=$tmpd/$base

first=1
for part in "$@"; do
    if [ "$first" -eq 0 ]; then
        printf '\n'
    fi
    cat -- "$part"
    first=0
done >"$tmp"

chmod 0644 -- "$tmp"
mv -f -- "$tmp" "$outdir/"
