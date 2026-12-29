FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS builder

# Export var for specific actions on linux/arm/v7
ARG TARGETPLATFORM

# Install python dependencies
# TODO(Phase 3): Drop libpq-dev (and the gen/db requirements) once config gen moves to workers
RUN apt-get update && \
  apt-get install -y --no-install-recommends build-essential libffi-dev libpq-dev cargo patch && \
  rm -rf /var/lib/apt/lists/*

# Copy python requirements
COPY src/deps/requirements.txt /tmp/requirements-deps.txt
COPY src/scheduler/requirements.txt /tmp/req/requirements-scheduler.txt
# TODO(Phase 3): Remove gen and db requirements once config gen moves to workers
COPY src/common/gen/requirements.txt /tmp/req/requirements-gen.txt
COPY src/common/db/requirements.txt /tmp/req/requirements-db.txt
COPY src/common/db/requirements.arm.txt /tmp/req/requirements-db.arm.txt

WORKDIR /usr/share/bunkerweb

# Install python requirements
RUN export MAKEFLAGS="-j$(nproc)" && \
  if [ "$TARGETPLATFORM" = "linux/arm/v7" ] || [ "$TARGETPLATFORM" = "linux/386" ] ; then mv /tmp/req/requirements-db.arm.txt /tmp/req/requirements-db.txt ; else rm -f /tmp/req/requirements-db.arm.txt ; fi && \
  pip install --no-cache-dir --require-hashes --break-system-packages -r /tmp/requirements-deps.txt && \
  pip install --no-cache-dir --require-hashes --target deps/python $(for file in $(ls /tmp/req/requirements*.txt) ; do echo "-r ${file}" ; done | xargs)

# Copy files
# can't exclude specific files/dir from . so we are copying everything by hand
COPY src/common/confs confs
COPY src/common/core core
COPY src/common/helpers helpers
COPY src/common/settings.json settings.json
COPY src/common/utils utils
COPY src/scheduler scheduler
COPY src/VERSION VERSION
# TODO(Phase 3): Remove gen, db, api, cli once config gen moves to workers
COPY src/common/api api
COPY src/common/cli cli
COPY src/common/db db
COPY src/common/gen gen

FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS bwcli

# Reuse the Scheduler dependency build; only the direct CLI runtime is added here.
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
  apt-get install -y --no-install-recommends bash ca-certificates libpq5 openssl libmariadb3 sqlite3 mariadb-client "$PGCLIENT" tzdata && \
  rm -rf /var/lib/apt/lists/* && \
  groupadd -g 101 bwcli && \
  useradd -u 101 -g bwcli -d /usr/share/bunkerweb/cli -s /usr/sbin/nologin -M bwcli

# Fix CVEs. This target has no other runtime deps re-installing these, so each maps to a finding
# of this image's own pre-fix Trivy scan:
#   gzip 1.13-1 -> 1.13-1+deb13u1: CVE-2026-41992 CVE-2026-41991
#   glibc (libc6/libc-bin) 2.41-12+deb13u3 -> +deb13u4: CVE-2026-5450 CVE-2026-5928
#   xz-utils (liblzma5) 5.8.1-1+deb13u1 -> +deb13u2: DSA-6549-1 TEMP-1147318-639065
#   pcre2 (libpcre2-8-0 libpcre2-posix3) 10.46-1~deb13u2 -> ~deb13u3: CVE-2026-103111
#   openssl, libssl3t64, openssl-provider-legacy 3.5.7-1~deb13u2 -> ~deb13u3 (all three named: openssl
#     only depends on libssl3t64 (>= 3.5.0), a floor, so a stale layer keeps the old library):
#     CVE-2026-35189 CVE-2026-35191 CVE-2026-42772 CVE-2026-54872 CVE-2026-54873 CVE-2026-54875
#     CVE-2026-72897 CVE-2026-75804 CVE-2026-75805 CVE-2026-75806 CVE-2026-77696 CVE-2026-84782 CVE-2026-84784
#   zlib1g, ca-certificates: CVE-2026-85091 CVE-2026-76844 CVE-2026-27171 DSA-6572-1
#   zstd (libzstd1) 1.5.7+dfsg-1 -> +deb13u1: CVE-2026-124851
#   shadow (login.defs passwd) 1:4.17.4-2 -> +deb13u1: CVE-2026-135901
# Changing APT_REFRESH rebuilds the pin layer to pick up Debian security fixes.
ARG APT_REFRESH=""
RUN apt-get update && apt-get install -y --no-install-recommends apt libapt-pkg7.0 gzip libc-bin libc6 liblzma5 libpcre2-8-0 libpcre2-posix3 openssl libssl3t64 openssl-provider-legacy zlib1g ca-certificates libzstd1 login.defs passwd libmariadb3 mariadb-client mariadb-client-core mariadb-common && rm -rf /var/lib/apt/lists/*

COPY --from=builder --chown=0:101 --chmod=550 /usr/share/bunkerweb /usr/share/bunkerweb

WORKDIR /usr/share/bunkerweb

RUN cp helpers/bwcli /usr/bin/ && \
  echo "Docker" > INTEGRATION && \
  mkdir -p /etc/bunkerweb/plugins /etc/bunkerweb/pro/plugins /var/lib/bunkerweb/backups /var/tmp/bunkerweb && \
  chown -R root:bwcli INTEGRATION /etc/bunkerweb /var/lib/bunkerweb /var/tmp/bunkerweb /usr/bin/bwcli && \
  chmod 550 /usr/bin/bwcli && \
  chmod 770 /var/lib/bunkerweb /var/lib/bunkerweb/backups /var/tmp/bunkerweb

LABEL maintainer="Bunkerity <contact@bunkerity.com>"
LABEL version="1.7.0~alpha"
LABEL url="https://www.bunkerweb.io"
LABEL bunkerweb.type="bwcli"

VOLUME ["/var/lib/bunkerweb", "/var/tmp/bunkerweb", "/tmp"]

USER bwcli:bwcli

ENV PYTHONPATH=/usr/share/bunkerweb/deps/python:/usr/share/bunkerweb/utils:/usr/share/bunkerweb/api:/usr/share/bunkerweb/db
ENV BWCLI_REQUIRE_BACKUP_MOUNT=yes
ENV BWCLI_RESTORE_SAFETY_DIRECTORY=/var/lib/bunkerweb/backups/restore-safety

ENTRYPOINT ["bwcli"]

FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e

# Set default umask to prevent huge recursive chmod increasing the final image size
RUN umask 027

# Install runtime dependencies and add scheduler user
# TODO(Phase 3): Remove libpq5 and libmariadb3 once gen/db subprocess calls move to workers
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
  apt-get install -y --no-install-recommends bash curl ca-certificates libpq5 openssl libmagic1 libmariadb3 sqlite3 mariadb-client "$PGCLIENT" tzdata && \
  rm -rf /var/lib/apt/lists/* && \
  groupadd -g 101 scheduler && \
  useradd -u 101 -g scheduler -d /usr/share/bunkerweb/scheduler -s /usr/sbin/nologin -M scheduler

# Fix CVEs
RUN apt-get update && apt-get install -y --no-install-recommends libssh2-1t64 && rm -rf /var/lib/apt/lists/* # CVE-2026-55200 CVE-2026-55199 CVE-2026-7598 CVE-2025-15661
# util-linux family 2.41-5 -> 2.41.5-0+deb13u1, still shipped vulnerable by python:3.14-slim.
# gzip 1.13-1 -> 1.13-1+deb13u1 and glibc (libc6/libc-bin) 2.41-12+deb13u3 -> +deb13u4, still
# shipped vulnerable by the refreshed base too. Every package maps to a finding of this image's
# own pre-fix Trivy scan:
#   CVE-2025-14104 CVE-2026-13595 CVE-2026-27456 CVE-2026-53612 CVE-2026-53613 CVE-2026-53614 CVE-2026-53615
#   CVE-2026-41992 CVE-2026-41991 (gzip) CVE-2026-5450 CVE-2026-5928 (glibc)
#   xz-utils (liblzma5) 5.8.1-1+deb13u1 -> +deb13u2: DSA-6549-1 TEMP-1147318-639065
#   pcre2 (libpcre2-8-0 libpcre2-posix3) 10.46-1~deb13u2 -> ~deb13u3: CVE-2026-103111
#   openssl, libssl3t64, openssl-provider-legacy 3.5.7-1~deb13u2 -> ~deb13u3 (all three named: openssl
#     only depends on libssl3t64 (>= 3.5.0), a floor, so a stale layer keeps the old library):
#     CVE-2026-35189 CVE-2026-35191 CVE-2026-42772 CVE-2026-54872 CVE-2026-54873 CVE-2026-54875
#     CVE-2026-72897 CVE-2026-75804 CVE-2026-75805 CVE-2026-75806 CVE-2026-77696 CVE-2026-84782 CVE-2026-84784
#   curl (libcurl4t64) 8.14.1-2+deb13u5 -> +deb13u7: CVE-2026-8286 CVE-2026-8924 CVE-2026-8927 CVE-2026-92392
#   zlib1g, ca-certificates, libbrotli1: CVE-2026-85091 CVE-2026-76844 CVE-2026-27171 DSA-6572-1 CVE-2026-111497
#   zstd (libzstd1) 1.5.7+dfsg-1 -> +deb13u1: CVE-2026-124851
#   shadow (login.defs passwd) 1:4.17.4-2 -> +deb13u1: CVE-2026-135901
# Changing APT_REFRESH rebuilds the pin layer to pick up Debian security fixes.
ARG APT_REFRESH=""
RUN apt-get update && apt-get install -y --no-install-recommends apt libapt-pkg7.0 bsdutils libblkid1 liblastlog2-2 libmount1 libsmartcols1 libuuid1 login mount util-linux gzip libc-bin libc6 liblzma5 libpcre2-8-0 libpcre2-posix3 openssl libssl3t64 openssl-provider-legacy curl libcurl4t64 zlib1g ca-certificates libbrotli1 libzstd1 login.defs passwd libmariadb3 mariadb-client mariadb-client-core mariadb-common && rm -rf /var/lib/apt/lists/*

# Copy dependencies
COPY --from=builder --chown=0:101 --chmod=550 /usr/share/bunkerweb /usr/share/bunkerweb

WORKDIR /usr/share/bunkerweb

# Drop bwcli, install runtime dependencies, create data folders and set permissions
RUN cp helpers/bwcli /usr/bin/ && \
  echo "Docker" > INTEGRATION && \
  mkdir -p /etc/nginx /etc/bunkerweb /var/tmp/bunkerweb /var/run/bunkerweb /var/log/bunkerweb /var/www && \
  mkdir -p /data/cache && ln -s /data/cache /var/cache/bunkerweb && \
  mkdir -p /data/lib && ln -s /data/lib /var/lib/bunkerweb && \
  mkdir -p /data/www && ln -s /data/www /var/www/html && \
  for dir in $(echo "pro configs plugins") ; do mkdir -p "/data/${dir}" && ln -s "/data/${dir}" "/etc/bunkerweb/${dir}" ; done && \
  for dir in $(echo "pro/plugins configs/http configs/stream configs/server-http configs/server-stream configs/default-server-http configs/modsec configs/modsec-crs configs/crs-plugins-before configs/crs-plugins-after") ; do mkdir "/data/${dir}" ; done && \
  chown -R root:scheduler INTEGRATION /data /etc/nginx /var/cache/bunkerweb /var/lib/bunkerweb /var/www/html /etc/bunkerweb /var/tmp/bunkerweb /var/run/bunkerweb /var/log/bunkerweb /usr/bin/bwcli && \
  chmod -R 770 /data /etc/nginx /var/cache/bunkerweb /var/lib/bunkerweb /var/www/html /etc/bunkerweb /var/tmp/bunkerweb /var/run/bunkerweb /var/log/bunkerweb && \
  chmod 2770 /var/tmp/bunkerweb && \
  find . \( -path './scheduler' -o -path './cli' -o -path './core' -o -path './db' -o -path './gen' -o -path './utils' -o -path './helpers' -o -path './deps' \) -prune -o -type f -print0 | xargs -0 -P "$(nproc)" -n 1024 chmod 440 && \
  find scheduler cli core db gen utils helpers deps -type f ! -path 'deps/python/bin/*' ! -name '*.py' ! -name '*.pyc' ! -name '*.sh' ! -name '*.so' -print0 | xargs -0 -P "$(nproc)" -n 1024 chmod 440 && \
  chmod 770 -R db/alembic && \
  chmod 660 INTEGRATION


COPY --chown=root:scheduler --chmod=770 src/bw/misc/asn.mmdb /var/tmp/bunkerweb/asn.mmdb
COPY --chown=root:scheduler --chmod=770 src/bw/misc/country.mmdb /var/tmp/bunkerweb/country.mmdb

LABEL maintainer="Bunkerity <contact@bunkerity.com>"
LABEL version="1.7.0~alpha"
LABEL url="https://www.bunkerweb.io"
LABEL bunkerweb.type="scheduler"

VOLUME /data

WORKDIR /usr/share/bunkerweb/scheduler

USER scheduler:scheduler

HEALTHCHECK --interval=10s --timeout=10s --start-period=30s --retries=6 CMD /usr/share/bunkerweb/helpers/healthcheck-scheduler.sh

ENV PYTHONPATH=/usr/share/bunkerweb/deps/python:/usr/share/bunkerweb/utils:/usr/share/bunkerweb/db

ENTRYPOINT [ "./entrypoint.sh" ]
