FROM nginx:1.30.9@sha256:b179244a74b5b647730df8d34d15de47fc5bcdc670b698b7a4f5599b0fcff5dc AS builder

# Export var for specific actions on linux/arm/v7
ARG TARGETPLATFORM

# glibc base (was Alpine): certbot-dns-multi's Go/CGO bridge cannot load on musl, so the AIO image
# — which bundles the worker that runs the certbot jobs — must be glibc. nginx:1.30.9 is the
# official Debian image: nginx + the nginx user are prebuilt (--with-compat, so the BunkerWeb
# dynamic modules compiled by install.sh load), no separate nginx build needed.

# Install build dependencies (mirrors src/linux/Dockerfile-debian-trixie + the AIO Go/CrowdSec extras)
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    ca-certificates bash curl libssl-dev git libpcre2-dev zlib1g-dev libyajl2 libyajl-dev yajl-tools \
    pkgconf libcurl4-openssl-dev libgeoip-dev apt-utils build-essential autoconf libtool automake g++ gcc \
    libxml2-dev make musl-dev patch libreadline-dev libbrotli-dev libgd-dev liblmdb-dev libfuzzy-dev \
    cargo coreutils python3 python3-dev python3-pip python3-venv jq gettext binutils wget

WORKDIR /tmp/bunkerweb/deps

# Copy dependencies sources folder
COPY src/deps/misc misc
COPY src/deps/src src
COPY src/deps/deps.json deps.json
COPY --chmod=644 src/deps/install.sh install.sh

# Compile and install dependencies (nginx modules, modsecurity, lua, etc.)
RUN bash install.sh

WORKDIR /tmp/crowdsec/deps

COPY src/all-in-one/deps/go.json go.json
COPY --chmod=644 src/all-in-one/scripts/install-go.sh install-go.sh
COPY --chmod=644 src/all-in-one/scripts/utils.sh utils.sh

# Compile and install Go
RUN export PLATFORM="$(case "$TARGETPLATFORM" in \
    linux/amd64) echo "amd64" ;; \
    linux/arm64) echo "arm64" ;; \
    linux/arm/v7) echo "armv6l" ;; \
    linux/386) echo "386" ;; \
    *) echo "amd64" ;; \
    esac)" && \
    export VERSION="$(jq -r .version go.json)" && \
    export URL="$(jq -r .url go.json | sed "s/{VERSION}/$VERSION/" | sed "s/{PLATFORM}/$PLATFORM/")" && \
    export SHA256="$(if [ "$PLATFORM" = "386" ]; then jq -r '.checksums."386"' go.json; else jq -r ".checksums.$PLATFORM" go.json; fi)" && \
    bash install-go.sh

COPY src/all-in-one/deps/re2.json re2.json
COPY --chmod=644 src/all-in-one/scripts/install-re2.sh install-re2.sh

# Compile and install re2
RUN export MAKEFLAGS="-j$(nproc)" && \
    export GOMAXPROCS="-j$(nproc)" && \
    export PATH="/usr/local/go/bin:$PATH" && \
    export VERSION="$(jq -r .version re2.json)" && \
    export URL="$(jq -r .url re2.json)" && \
    export COMMIT="$(jq -r .commit re2.json)" && \
    bash install-re2.sh && \
    go install github.com/mikefarah/yq/v4@v4.50.1

COPY src/all-in-one/deps/crowdsec.json crowdsec.json
COPY --chmod=644 src/all-in-one/scripts/install-crowdsec.sh install-crowdsec.sh

# Compile and install crowdsec
RUN export GOMAXPROCS="-j$(nproc)" && \
    export PATH="/usr/local/go/bin:$PATH" && \
    export VERSION="$(jq -r .version crowdsec.json)" && \
    export URL="$(jq -r .url crowdsec.json)" && \
    export COMMIT="$(jq -r .commit crowdsec.json)" && \
    bash install-crowdsec.sh

WORKDIR /usr/share/bunkerweb

RUN mv /tmp/crowdsec/deps/crowdsec/crowdsec-release.tgz .

# Copy python requirements
COPY src/deps/requirements.txt /tmp/requirements-deps.txt
COPY src/autoconf/requirements.txt /tmp/req/requirements-autoconf.txt
COPY src/scheduler/requirements.txt /tmp/req/requirements-scheduler.txt
COPY src/ui/requirements.txt /tmp/req/requirements-ui.txt
COPY src/api/requirements.txt /tmp/req/requirements-api.txt
COPY src/worker/requirements.txt /tmp/req/requirements-worker.txt
COPY src/common/gen/requirements.txt /tmp/req/requirements-gen.txt
COPY src/common/db/requirements.txt /tmp/req/requirements-db.txt
COPY src/common/db/requirements.arm.txt /tmp/req/requirements-db.arm.txt

# Install python requirements. certbot-dns-multi has manylinux wheels for x86_64 + aarch64
# (used directly on this glibc image, no Go needed); on linux/arm/v7 and linux/386 there is no
# wheel, so pip builds the Go/CGO sdist using the Go toolchain installed above.
RUN export MAKEFLAGS="-j$(nproc)" && export CGO_ENABLED=1 && export PATH="/usr/local/go/bin:$PATH" && \
    mkdir -p deps/python && \
    if [ "$TARGETPLATFORM" = "linux/arm/v7" ] || [ "$TARGETPLATFORM" = "linux/386" ] ; then mv /tmp/req/requirements-db.arm.txt /tmp/req/requirements-db.txt ; else rm -f /tmp/req/requirements-db.arm.txt ; fi && \
    pip install --no-cache-dir --require-hashes --break-system-packages --ignore-installed -r /tmp/requirements-deps.txt && \
    pip install --no-cache-dir --require-hashes --break-system-packages --force-reinstall --target deps/python $(for file in $(ls /tmp/req/requirements*.txt) ; do echo "-r ${file}" ; done | xargs)

# Copy files
COPY src/bw/entrypoint.sh entrypoint.sh
COPY src/bw/loading loading
COPY src/bw/lua lua
COPY src/bw/misc misc
COPY src/common/api api
COPY src/common/cli cli
COPY src/common/confs confs
COPY src/common/db db
COPY src/common/core core
COPY src/common/gen gen
COPY src/common/helpers helpers
COPY src/common/settings.json settings.json
COPY src/common/utils utils
COPY src/autoconf autoconf
COPY src/scheduler scheduler
COPY src/ui ui
COPY misc/build/merge_css_imports.py /tmp/merge_css_imports.py
RUN python3 /tmp/merge_css_imports.py /usr/share/bunkerweb/ui/app/static/css/overrides.css && \
  rm -f /tmp/merge_css_imports.py
COPY src/api api
COPY src/worker worker
COPY src/all-in-one all-in-one
COPY src/VERSION VERSION
COPY CHANGELOG.md CHANGELOG.md
COPY misc/*.ascii misc/

WORKDIR /tmp

COPY src/deps/package.json package.json
COPY src/deps/package-lock.json package-lock.json

ARG NODE_VERSION=24.11.1
ARG NODE_SHA256_X64=60e3b0a8500819514aca603487c254298cd776de0698d3cd08f11dba5b8289a8
ARG NODE_SHA256_ARM64=6b0863fb9f627bf4a6c5948dce1de4398174a2e05dbe717503d828e211ca01f0
ENV PATH="/opt/node/bin:${PATH}"

ARG SKIP_MINIFY=no
ARG SKIP_MINIFY_JS=no
ARG SKIP_MINIFY_CSS=no
ARG SKIP_MINIFY_HTML=no
RUN if [ "$SKIP_MINIFY" != "yes" ] && { [ "$SKIP_MINIFY_JS" != "yes" ] || [ "$SKIP_MINIFY_CSS" != "yes" ] || [ "$SKIP_MINIFY_HTML" != "yes" ]; }; then \
    set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends curl ca-certificates xz-utils parallel; \
    case "$(uname -m)" in \
    x86_64) node_arch="x64"; node_sha="$NODE_SHA256_X64" ;; \
    aarch64) node_arch="arm64"; node_sha="$NODE_SHA256_ARM64" ;; \
    *) apt-get install -y --no-install-recommends nodejs npm; node_arch="" ;; \
    esac; \
    if [ -n "$node_arch" ]; then \
    curl -fsSLo node.tar.xz "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${node_arch}.tar.xz"; \
    echo "${node_sha}  node.tar.xz" | sha256sum -c -; \
    mkdir -p /opt/node; \
    tar -xJf node.tar.xz -C /opt/node --strip-components=1; \
    rm -f node.tar.xz; \
    fi; \
    node --version; npm --version; \
    cd /tmp; \
    if [ -n "$node_arch" ]; then npm ci --ignore-scripts --engine-strict; else npm ci --ignore-scripts; fi; \
    fi

# Minify JS files
RUN if [ "$SKIP_MINIFY" != "yes" ] && [ "$SKIP_MINIFY_JS" != "yes" ]; then \
    find /usr/share/bunkerweb/ui/app/static -type f -name "*.js" ! -name "*.min.js" -print0 \
    | parallel -0 --no-run-if-empty 'npx uglify-js {} --compress --mangle --output {}'; \
    else \
    echo "Skipping JS minification"; \
    fi

# Minify CSS files
RUN if [ "$SKIP_MINIFY" != "yes" ] && [ "$SKIP_MINIFY_CSS" != "yes" ]; then \
    find /usr/share/bunkerweb/ui/app/static -type f -name "*.css" ! -name "*.min.css" -print0 \
    | parallel -0 --no-run-if-empty 'npx postcss {} --use cssnano --no-map -o {}'; \
    else \
    echo "Skipping CSS minification"; \
    fi

# Minify HTML files
RUN if [ "$SKIP_MINIFY" != "yes" ] && [ "$SKIP_MINIFY_HTML" != "yes" ]; then \
    find /usr/share/bunkerweb/loading /usr/share/bunkerweb/core/antibot/files /usr/share/bunkerweb/core/errors/files /usr/share/bunkerweb/core/misc/files -type f -name "*.html" | \
    parallel 'npx html-minifier-terser \
    --collapse-whitespace \
    --remove-comments \
    --remove-optional-tags \
    --remove-redundant-attributes \
    --remove-script-type-attributes \
    --remove-style-link-type-attributes \
    --minify-css true \
    --minify-js true \
    --output {} {}'; \
    else \
    echo "Skipping HTML minification"; \
    fi

FROM nginx:1.30.9@sha256:b179244a74b5b647730df8d34d15de47fc5bcdc670b698b7a4f5599b0fcff5dc

# Set default umask to prevent huge recursive chmod increasing the final image size
RUN umask 027

# Runtime dependencies incl. supervisord & redis (nginx + the nginx user are already in the base)
# PostgreSQL client 18 (PGDG). Debian trixie only ships 17 and pg_dump refuses any server newer
# than itself, so the bundled client must be >= the newest PostgreSQL the product supports.
# The signing key is checked in (fingerprint B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8,
# "PostgreSQL Debian Repository") so no key is fetched over the network at build time.
# PGDG publishes amd64 and arm64 only -- binary-i386 and binary-armhf 404 -- while the release
# workflow builds linux/386 and linux/arm/v7 as well, so those two keep the distribution's client
# and its 17-server ceiling. Adding the repository unconditionally fails their build outright.
COPY --chmod=644 src/deps/pgdg-archive-keyring.asc /etc/apt/keyrings/pgdg.asc

RUN . /etc/os-release && \
    case "$(dpkg --print-architecture)" in \
    amd64|arm64) echo "deb [signed-by=/etc/apt/keyrings/pgdg.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" > /etc/apt/sources.list.d/pgdg.list; PGCLIENT=postgresql-client-18 ;; \
    *) PGCLIENT=postgresql-client ;; \
    esac && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
    bash curl ca-certificates grep sed tzdata unzip openssl supervisor gettext-base procps logrotate \
    python3 python3-pip libpcre2-8-0 libmagic1 libpq5 libxml2 libgd3 libbrotli1 liblmdb0 libfuzzy2 libyajl2 libgeoip1 \
    libmariadb3 mariadb-client "$PGCLIENT" sqlite3 redis-server && \
    rm -rf /var/lib/apt/lists/*

# Fix CVEs
RUN apt-get update && apt-get install -y --no-install-recommends libssh2-1t64 && rm -rf /var/lib/apt/lists/* # CVE-2026-55200 CVE-2026-55199 CVE-2026-7598 CVE-2025-15661
# Every package below maps to a finding of this image's own pre-fix Trivy scan (gate flags:
# --ignore-unfixed, UNKNOWN..CRITICAL). Nothing is a blanket upgrade.
#   util-linux family 2.41-5 -> 2.41.5-0+deb13u1, still shipped vulnerable by the previous nginx base image:
#     CVE-2025-14104 CVE-2026-13595 CVE-2026-27456 CVE-2026-53612 CVE-2026-53613 CVE-2026-53614 CVE-2026-53615
#   image codecs inherited from the same base: CVE-2026-56208 (libaom3),
#     CVE-2024-38949, CVE-2026-33164, CVE-2026-33165 (libde265-0) 1.0.15-1+deb13u1 -> 1.0.15-1+deb13u2,
#     CVE-2025-68431 (libheif1 + its dav1d/libde265 plugins),
#     libexpat1 CVE-2026-72522 2.8.2-1~deb13u1 -> 2.8.3-1~deb13u1 (the pre-refresh digest
#     carried 2.7.1-2 / CVE-2025-59375; refreshing the base moved it to the newer pair)
#   gzip 1.13-1 -> 1.13-1+deb13u1: CVE-2026-41992 CVE-2026-41991
#   glibc (libc6/libc-bin) 2.41-12+deb13u3 -> +deb13u4: CVE-2026-5450 CVE-2026-5928
#   libpng (libpng16-16t64, pulled in by libgd3/libfreetype6) 1.6.48-1+deb13u5 -> +deb13u6: CVE-2026-46675
#   xz-utils (liblzma5) 5.8.1-1+deb13u1 -> +deb13u2: DSA-6549-1 TEMP-1147318-639065
#   pcre2 (libpcre2-8-0 libpcre2-posix3) 10.46-1~deb13u2 -> ~deb13u3: CVE-2026-103111
#   openssl, libssl3t64, openssl-provider-legacy 3.5.7-1~deb13u2 -> ~deb13u3 (all three named: openssl
#     only depends on libssl3t64 (>= 3.5.0), a floor, so a stale layer keeps the old library):
#     CVE-2026-35189 CVE-2026-35191 CVE-2026-42772 CVE-2026-54872 CVE-2026-54873 CVE-2026-54875
#     CVE-2026-72897 CVE-2026-75804 CVE-2026-75805 CVE-2026-75806 CVE-2026-77696 CVE-2026-84782 CVE-2026-84784
#   curl (libcurl4t64) 8.14.1-2+deb13u5 -> +deb13u7: CVE-2026-8286 CVE-2026-8924 CVE-2026-8927 CVE-2026-92392
#   redis (redis-server redis-tools) 5:8.0.2-3+deb13u2 -> +deb13u3: CVE-2026-23479 CVE-2026-23631 CVE-2026-25243
#     CVE-2026-81934
# Changing APT_REFRESH rebuilds the pin layer to pick up Debian security fixes.
ARG APT_REFRESH=""
RUN apt-get update && apt-get install -y --no-install-recommends apt libapt-pkg7.0 bsdutils libblkid1 liblastlog2-2 libmount1 libsmartcols1 libuuid1 login mount util-linux libaom3 libde265-0 libexpat1 libheif1 libheif-plugin-dav1d libheif-plugin-libde265 gzip libc-bin libc6 libpng16-16t64 liblzma5 libpcre2-8-0 libpcre2-posix3 openssl libssl3t64 openssl-provider-legacy curl libcurl4t64 redis-server redis-tools zlib1g ca-certificates libbrotli1 libzstd1 login.defs passwd libmariadb3 mariadb-client mariadb-client-core mariadb-common libfreetype6 libnghttp2-14 libgssapi-krb5-2 libk5crypto3 libkrb5-3 libkrb5support0 && rm -rf /var/lib/apt/lists/* # CVE-2026-33164 CVE-2026-33165 CVE-2026-85091 CVE-2026-76844 CVE-2026-27171 DSA-6572-1 CVE-2026-111497 CVE-2026-124851 CVE-2026-135901 CVE-2026-95512 CVE-2026-58055 CVE-2026-11850 CVE-2026-71199 CVE-2026-71200 CVE-2026-107364 CVE-2026-107884 CVE-2026-111423 CVE-2026-112314 CVE-2026... [full output: ~/.local/share/rtk/tee/1796200115_ssh_bunk_8361ea.log]

COPY src/deps/requirements.txt /tmp/requirements-deps.txt

# Install updated python requirements to fix CVEs (--ignore-installed: don't try to uninstall the
# dpkg-managed setuptools/pip, which have no pip RECORD file on Debian)
RUN export MAKEFLAGS="-j$(nproc)" && \
    pip install --no-cache-dir --require-hashes --break-system-packages --ignore-installed -r /tmp/requirements-deps.txt && \
    rm -f /tmp/requirements-deps.txt

# Copy dependencies
COPY --from=builder --chown=0:101 --chmod=550 /usr/share/bunkerweb /usr/share/bunkerweb

WORKDIR /usr/share/bunkerweb

# Move bwcli, create data folders and set permissions
RUN cp helpers/bwcli /usr/bin/ && \
    echo "Docker" > INTEGRATION && \
    mkdir -p /etc/bunkerweb /var/tmp/bunkerweb /var/run/bunkerweb /var/log/bunkerweb /var/www && \
    mkdir -p /data/cache && ln -s /data/cache /var/cache/bunkerweb && \
    mkdir -p /data/lib && ln -s /data/lib /var/lib/bunkerweb && \
    mkdir -p /data/www && ln -s /data/www /var/www/html && \
    for dir in $(echo "pro configs plugins") ; do mkdir -p "/data/${dir}" && ln -s "/data/${dir}" "/etc/bunkerweb/${dir}" ; done && \
    for dir in $(echo "pro/plugins configs/http configs/stream configs/server-http configs/server-stream configs/default-server-http configs/modsec configs/modsec-crs configs/crs-plugins-before configs/crs-plugins-after") ; do mkdir "/data/${dir}" ; done && \
    chown -R root:nginx INTEGRATION /data /etc/nginx /var/cache/bunkerweb /var/lib/bunkerweb /var/www/html /etc/bunkerweb /var/tmp/bunkerweb /var/run/bunkerweb /var/log/bunkerweb /usr/bin/bwcli && \
    chmod -R 770 /data /etc/nginx /var/cache/bunkerweb /var/lib/bunkerweb /var/www/html /etc/bunkerweb /var/tmp/bunkerweb /var/log/bunkerweb /var/run/bunkerweb && \
    chmod 2770 /var/tmp/bunkerweb && \
    find . \( -path './all-in-one' -o -path './api' -o -path './scheduler' -o -path './ui' -o -path './autoconf' -o -path './worker' -o -path './cli' -o -path './lua' -o -path './core' -o -path './db' -o -path './gen' -o -path './utils' -o -path './helpers' -o -path './deps' \) -prune -o -type f -print0 | xargs -0 -P "$(nproc)" -n 1024 chmod 440 && \
    find all-in-one api scheduler ui autoconf worker cli lua core db gen utils helpers deps -type f ! -path 'deps/bin/*' ! -path 'deps/python/bin/*' ! -name '*.lua' ! -name '*.py' ! -name '*.pyc' ! -name '*.sh' ! -name '*.so' -print0 | xargs -0 -P "$(nproc)" -n 1024 chmod 440 && \
    chmod 770 -R db/alembic && \
    chmod 550 entrypoint.sh && \
    chmod 660 INTEGRATION && \
    mkdir -p /var/log/nginx && \
    chown -R nginx:nginx /var/log/nginx && \
    chmod -R 755 /var/log/nginx && \
    rm -rf /var/log/bunkerweb/* && \
    # Setup CrowdSec
    tar -xzf crowdsec-release.tgz && \
    mkdir /data/crowdsec && ln -s /data/crowdsec /var/lib/crowdsec && \
    cd crowdsec-v* && \
    ./wizard.sh --docker-mode && \
    cd .. && \
    mv all-in-one/conf/config.yaml /etc/crowdsec/config.yaml && \
    mv all-in-one/conf/acquis.yaml /etc/crowdsec/acquis.yaml && \
    mv all-in-one/conf/appsec.yaml /etc/crowdsec/acquis.d/appsec.yaml && \
    rm -rf crowdsec* all-in-one/deps all-in-one/scripts && \
    chown -R root:nginx /data /var/lib/crowdsec /etc/crowdsec /usr/local/lib/crowdsec && \
    chmod -R 770 /data /var/lib/bunkerweb /etc/crowdsec /usr/local/lib/crowdsec && \
    find /etc/crowdsec/ -type f -name "*.yaml" -print0 | xargs -0 chmod 660 && \
    mv /etc/crowdsec/online_api_credentials.yaml /var/lib/crowdsec/online_api_credentials.yaml && \
    mv /etc/crowdsec/local_api_credentials.yaml /var/lib/crowdsec/local_api_credentials.yaml && \
    # Setup Redis && \
    mkdir /data/redis && ln -s /data/redis /var/lib/redis && \
    mv all-in-one/conf/redis.conf /etc/redis.conf && \
    mv all-in-one/conf/broker.conf /etc/broker.conf && \
    mkdir /data/broker && \
    rm -rf all-in-one/conf && \
    chown -R root:nginx /data /var/lib/redis /etc/redis.conf && \
    chmod -R 770 /data /var/lib/redis && \
    chmod 660 /etc/redis.conf && \
    chown nginx:nginx /data/broker && \
    chmod 644 /etc/broker.conf && \
    # Set up supervisor configuration && \
    mv /usr/share/bunkerweb/all-in-one/supervisord.conf /etc/supervisord.conf && \
    mv /usr/share/bunkerweb/all-in-one/supervisor.d /etc/supervisor.d && \
    chmod 770 -R /etc/supervisor.d

COPY --chown=root:nginx --chmod=644 src/linux/bunkerweb.logrotate /etc/logrotate.d/bunkerweb
COPY --chown=root:nginx --chmod=770 src/bw/misc/asn.mmdb /var/tmp/bunkerweb/asn.mmdb
COPY --chown=root:nginx --chmod=770 src/bw/misc/country.mmdb /var/tmp/bunkerweb/country.mmdb

LABEL maintainer="Bunkerity <contact@bunkerity.com>"
LABEL version="1.7.0~alpha"
LABEL url="https://www.bunkerweb.io"
LABEL bunkerweb.type="all-in-one"

VOLUME /data

EXPOSE 8080/tcp 8443/tcp 8443/udp 7000/tcp 8888/tcp

HEALTHCHECK --interval=10s --timeout=10s --start-period=30s --retries=6 CMD /usr/share/bunkerweb/helpers/healthcheck-all-in-one.sh

ENV PYTHONPATH="/usr/share/bunkerweb/deps/python:/usr/share/bunkerweb/db"
ENV SERVICE_UI="yes"
ENV SERVICE_SCHEDULER="yes"
ENV SERVICE_API="no"
ENV CELERY_BROKER_URL="redis://127.0.0.1:6380/0"
ENV DATABASE_URI="sqlite:////var/lib/bunkerweb/db.sqlite3"
ENV AUTOCONF_MODE="no"
ENV USE_CROWDSEC="no"
ENV USE_REDIS="yes"

USER nginx:nginx

ENTRYPOINT ["/usr/share/bunkerweb/all-in-one/entrypoint.sh"]
