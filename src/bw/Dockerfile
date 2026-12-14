FROM nginx:1.30.9@sha256:b179244a74b5b647730df8d34d15de47fc5bcdc670b698b7a4f5599b0fcff5dc AS builder

# glibc base (was Alpine): certbot-dns-multi's Go/CGO bridge cannot load on musl, so the image set
# is standardizing on glibc. nginx:1.30.9 is the official Debian image: nginx + the nginx user are
# prebuilt (--with-compat, so the BunkerWeb dynamic modules compiled by install.sh load), no
# separate nginx build needed.

# Install temporary requirements for the dependencies
RUN apt-get update && \
  apt-get install -y --no-install-recommends bash autoconf libtool automake libgeoip-dev g++ gcc libcurl4-openssl-dev libxml2-dev libpcre2-dev make libgd-dev gnupg libbrotli-dev libssl-dev patch libreadline-dev libyajl2 libyajl-dev yajl-tools python3-pip python3-dev cargo liblmdb-dev libfuzzy-dev pkgconf ca-certificates coreutils && \
  rm -rf /var/lib/apt/lists/*

WORKDIR /tmp/bunkerweb/deps

# Copy dependencies sources folder
COPY src/deps/misc misc
COPY src/deps/src src
COPY src/deps/deps.json deps.json
COPY --chmod=644 src/deps/install.sh install.sh

# Compile and install dependencies
RUN bash install.sh

WORKDIR /usr/share/bunkerweb

# Copy python requirements
COPY src/deps/requirements.txt /tmp/requirements-deps.txt
COPY src/common/gen/requirements.txt deps/requirements-gen.txt

# Install python requirements
RUN export MAKEFLAGS="-j$(nproc)" && \
  pip install --break-system-packages --no-cache-dir --require-hashes --ignore-installed -r /tmp/requirements-deps.txt && \
  pip install --break-system-packages --no-cache-dir --require-hashes --target deps/python -r deps/requirements-gen.txt

# Copy files
# can't exclude deps from . so we are copying everything by hand
COPY src/bw/entrypoint.sh entrypoint.sh
COPY src/bw/loading loading
COPY src/bw/lua lua
COPY src/bw/misc misc
COPY src/common/api api
COPY src/common/cli cli
COPY src/common/confs confs
COPY src/common/core core
COPY src/common/gen gen
COPY src/common/helpers helpers
COPY src/common/settings.json settings.json
COPY src/common/utils utils
COPY src/VERSION VERSION
COPY misc/*.ascii misc/

WORKDIR /tmp

COPY src/deps/package.json package.json
COPY src/deps/package-lock.json package-lock.json

# Minify HTML files
ARG NODE_VERSION=24.11.1
ARG NODE_SHA256_X64=60e3b0a8500819514aca603487c254298cd776de0698d3cd08f11dba5b8289a8
ARG NODE_SHA256_ARM64=6b0863fb9f627bf4a6c5948dce1de4398174a2e05dbe717503d828e211ca01f0
ENV PATH="/opt/node/bin:${PATH}"

ARG SKIP_MINIFY=no
ARG SKIP_MINIFY_HTML=no
RUN if [ "$SKIP_MINIFY" != "yes" ] && [ "$SKIP_MINIFY_HTML" != "yes" ]; then \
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
  rm -rf /var/lib/apt/lists/*; \
  node --version; npm --version; \
  cd /tmp; \
  if [ -n "$node_arch" ]; then npm ci --ignore-scripts --engine-strict; else npm ci --ignore-scripts; fi; \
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

# Install runtime dependencies (nginx + the nginx user are already in the base)
RUN apt-get update && \
  apt-get install -y --no-install-recommends openssl libpcre2-8-0 bash python3 libyajl2 libgeoip1 libxml2 libgd3 curl ca-certificates tzdata libbrotli1 liblmdb0 libfuzzy2 && \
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
#   sqlite (libsqlite3-0) 3.46.1-7+deb13u1 -> +deb13u2: CVE-2026-11822 CVE-2026-11824
#   perl-base 5.40.1-6 -> 5.40.1-6+deb13u1: CVE-2026-13221 CVE-2026-42496 CVE-2026-8376
#     CVE-2026-42497 CVE-2026-12087 CVE-2026-48959 CVE-2026-48961 CVE-2026-48962 CVE-2026-57432
#     CVE-2026-57433 CVE-2025-15649 CVE-2026-7010 CVE-2026-7017
#   libpng (libpng16-16t64, pulled in by libgd3/libfreetype6) 1.6.48-1+deb13u5 -> +deb13u6: CVE-2026-46675
#   xz-utils (liblzma5) 5.8.1-1+deb13u1 -> +deb13u2: DSA-6549-1 TEMP-1147318-639065
#   pcre2 (libpcre2-8-0) 10.46-1~deb13u2 -> ~deb13u3: CVE-2026-103111
#   openssl, libssl3t64, openssl-provider-legacy 3.5.7-1~deb13u2 -> ~deb13u3 (all three named: openssl
#     only depends on libssl3t64 (>= 3.5.0), a floor, so a stale layer keeps the old library):
#     CVE-2026-35189 CVE-2026-35191 CVE-2026-42772 CVE-2026-54872 CVE-2026-54873 CVE-2026-54875
#     CVE-2026-72897 CVE-2026-75804 CVE-2026-75805 CVE-2026-75806 CVE-2026-77696 CVE-2026-84782 CVE-2026-84784
#   curl (libcurl4t64) 8.14.1-2+deb13u5 -> +deb13u7: CVE-2026-8286 CVE-2026-8924 CVE-2026-8927 CVE-2026-92392
# Changing APT_REFRESH rebuilds the pin layer to pick up Debian security fixes.
ARG APT_REFRESH=""
RUN apt-get update && apt-get install -y --no-install-recommends apt libapt-pkg7.0 bsdutils libblkid1 liblastlog2-2 libmount1 libsmartcols1 libuuid1 login mount util-linux libaom3 libde265-0 libexpat1 libheif1 libheif-plugin-dav1d libheif-plugin-libde265 gzip libc-bin libc6 libsqlite3-0 perl-base libpng16-16t64 liblzma5 libpcre2-8-0 openssl libssl3t64 openssl-provider-legacy curl libcurl4t64 zlib1g ca-certificates libbrotli1 libzstd1 login.defs passwd libfreetype6 libnghttp2-14 libgssapi-krb5-2 libk5crypto3 libkrb5-3 libkrb5support0 && rm -rf /var/lib/apt/lists/* # CVE-2026-33164 CVE-2026-33165 CVE-2026-85091 CVE-2026-76844 CVE-2026-27171 DSA-6572-1 CVE-2026-111497 CVE-2026-124851 CVE-2026-135901 CVE-2026-95512 CVE-2026-58055 CVE-2026-11850 CVE-2026-71199 CVE-2026-71200 CVE-2026-107364 CVE-2026-107884 CVE-2026-111423 CVE-2026-112314 CVE-2026... [full output: ~/.local/share/rtk/tee/1796200115_ssh_bunk_8361ea.log]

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
  find . \( -path './cli' -o -path './lua' -o -path './core' -o -path './gen' -o -path './helpers' -o -path './utils' -o -path './deps' \) -prune -o -type f -print0 | xargs -0 -P "$(nproc)" -n 1024 chmod 440 && \
  find cli lua gen helpers utils deps -type f ! -path 'deps/bin/*' ! -path 'deps/python/bin/*' ! -name '*.lua' ! -name '*.py' ! -name '*.pyc' ! -name '*.sh' ! -name '*.so' -print0 | xargs -0 -P "$(nproc)" -n 1024 chmod 440 && \
  find core -type f ! -name '*.lua' -print0 | xargs -0 -P "$(nproc)" -n 1024 chmod 440 && \
  chmod 550 entrypoint.sh && \
  chmod 660 INTEGRATION && \
  rm -f /var/log/bunkerweb/* && \
  ln -s /proc/1/fd/2 /var/log/bunkerweb/error.log && \
  ln -s /proc/1/fd/2 /var/log/bunkerweb/modsec_audit.log && \
  ln -s /proc/1/fd/1 /var/log/bunkerweb/access.log

LABEL maintainer="Bunkerity <contact@bunkerity.com>"
LABEL version="1.7.0~alpha"
LABEL url="https://www.bunkerweb.io"
LABEL bunkerweb.type="bunkerweb"
LABEL bunkerweb.INSTANCE="bunkerweb"

EXPOSE 8080/tcp 8443/tcp 8443/udp

USER nginx:nginx

HEALTHCHECK --interval=10s --timeout=10s --start-period=10s --retries=6 CMD /usr/share/bunkerweb/helpers/healthcheck.sh

ENTRYPOINT [ "./entrypoint.sh" ]
