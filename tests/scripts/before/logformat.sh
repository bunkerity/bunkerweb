#!/bin/bash

# The `logformat` spec serves static files for `static.example.com` (index, a `try_files` fallback, a real file).
# `provision_www_root` leaves the web root owned by 33:101 with mode 0755, so the runner cannot create that host's
# directory itself. Same three-way escalation `before/errors.sh` uses: root, passwordless sudo, or a throwaway
# container. Additive: it never touches another host's directory.

www="$BW_TESTS_WWW"
fixtures="tests/core/logformat/www/static.example.com"

# Fixed script body: the fixtures' source ($1) and the host's directory ($2) arrive as positional parameters, never
# inside the script text, so a path with a quote or a space cannot change what runs.
# shellcheck disable=SC2016 # the body is meant to be expanded by the inner bash, from its positional parameters
provision_body='set -e
mkdir -p "$2"
cp -r "$1"/. "$2"/
chown -R 33:101 "$2"
find "$2" -type d -exec chmod 755 {} +
find "$2" -type f -exec chmod 644 {} +'
dst="$www/static.example.com"

if [ "$(id -u)" -eq 0 ] ; then
    bash -c "$provision_body" _ "$(pwd)/$fixtures" "$dst"
elif sudo -n true 2>/dev/null ; then
    sudo bash -c "$provision_body" _ "$(pwd)/$fixtures" "$dst"
else
    # $1 is read from the read-only /fixtures mount, $2 is the same path inside and outside the container.
    docker run --rm -v "$(pwd)/tests/core/logformat":/fixtures:ro -v "$www":"$www" bash:5 bash -c "$provision_body" _ /fixtures/www/static.example.com "$dst"
fi
ret=$?

if [ $ret -ne 0 ] ; then
    echo "⭕ Failed to provision the static fixtures of the logformat spec ❌"
    return 1
    # shellcheck disable=SC2317
    exit 1
fi
