#!/bin/sh

set -eu

# PCRE2, zlib and OpenSSL: the CI scripts of ModSecurity-nginx pick the
# versions the Windows CI jobs build with (OpenSSL 4 or 3.5 LTS, by nginx
# version), download them from their GitHub releases and check their SHA-256.
# resolve-nginx-ref.sh writes the versions to $GITHUB_ENV.
SCRIPTS=objs/lib/ModSecurity-nginx/.github/scripts

NGINX_VERSION=release-$(sed -n 's/^#define NGINX_VERSION *"\([0-9.]*\)".*/\1/p' src/core/nginx.h)
GITHUB_OUTPUT=/dev/null
GITHUB_ENV=$(mktemp)
export NGINX_VERSION GITHUB_OUTPUT GITHUB_ENV

bash "$SCRIPTS/resolve-nginx-ref.sh"
set -a
# shellcheck source=/dev/null
. "$GITHUB_ENV"
set +a
rm -f "$GITHUB_ENV"

bash "$SCRIPTS/fetch-nginx-libs.sh" objs/lib

# remove /usr/bin/link conflicting with MSVC link.exe
rm -f /usr/bin/link

# nginx build on windows requires a native perl build
export PATH="/c/Strawberry/perl/bin:$PATH"
# avoid perl 'Setting locale failed.' warnings
export LC_ALL=C

export MODSECURITY_INC=objs/lib/ModSecurity/headers
export MODSECURITY_LIB=objs/lib/ModSecurity/build/win32/build/Release

auto/configure \
    --with-cc=cl \
    --with-debug \
    --prefix= \
    --conf-path=conf/nginx.conf \
    --pid-path=logs/nginx.pid \
    --http-log-path=logs/access.log \
    --error-log-path=logs/error.log \
    --sbin-path=nginx.exe \
    --http-client-body-temp-path=temp/client_body_temp \
    --http-proxy-temp-path=temp/proxy_temp \
    --http-fastcgi-temp-path=temp/fastcgi_temp \
    --http-scgi-temp-path=temp/scgi_temp \
    --http-uwsgi-temp-path=temp/uwsgi_temp \
    --with-cc-opt=-DFD_SETSIZE=1024 \
    "--with-pcre=objs/lib/pcre2-${PCRE2_VERSION}" \
    "--with-zlib=objs/lib/zlib-${ZLIB_VERSION}" \
    "--with-openssl=objs/lib/openssl-${OPENSSL_VERSION}" \
    --with-openssl-opt=no-asm \
    --with-http_ssl_module \
    --with-http_v2_module \
    --with-http_auth_request_module \
    --add-module=objs/lib/ModSecurity-nginx

nmake

# nginx.exe starts only with libModSecurity.dll next to it, which the
# Dockerfile copied to objs before
if ! objs/nginx.exe -V 2>&1 | grep -F "built with OpenSSL ${OPENSSL_VERSION} "; then
    echo "nginx was not built with OpenSSL ${OPENSSL_VERSION}" >&2
    exit 1
fi
