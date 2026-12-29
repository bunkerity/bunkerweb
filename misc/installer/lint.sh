#!/bin/sh
# Run shellcheck v0.11.0 on the joined installer.
#
# Usage: sh misc/installer/lint.sh
#
# Builds the parts into a temporary file and checks that file, because a single part is not
# a complete script. shellcheck runs from the koalaman/shellcheck image over stdin, so no host
# install and no bind mount is needed. On findings, the line range of each part in the joined
# file is printed to stderr so a finding's line number can be traced to its part.
set -eu
export LC_ALL=C

dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
tmpdir=$(mktemp -d)
trap 'rm -rf -- "$tmpdir"' EXIT HUP INT TERM
joined=$tmpdir/install-bunkerweb.sh

sh "$dir/build.sh" "$joined"

status=0
docker run --rm -i koalaman/shellcheck:v0.11.0 - <"$joined" || status=$?

if [ "$status" -ne 0 ]; then
    {
        echo
        echo "lint.sh: shellcheck exited $status. Line ranges of the joined file, by part:"
        start=1
        for part in "$dir"/[0-9][0-9]-*.sh; do
            lines=$(wc -l <"$part")
            echo "  $(basename -- "$part"): $start-$((start + lines - 1))"
            start=$((start + lines + 1))
        done
    } >&2
fi
exit "$status"
