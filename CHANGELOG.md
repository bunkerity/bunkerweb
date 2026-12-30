# Changelog

## v1.6.21~rc2 - ????/??/??

## v1.6.21~rc1 - 2026/12/30

- [SECURITY] `antibot`: a solved challenge only counts for the service, mode and settings that issued it. Existing antibot sessions solve once more.
- [SECURITY] `antibot`, `whitelist`: cached verdicts of one service no longer apply to another. Each client is matched again once after the upgrade.
- [SECURITY] `api`: HTTP Basic requests on every route count against `API_RATE_LIMIT_AUTH` (10r/m). Scripts should call `POST /auth` once and send the token.
- [SECURITY] `api`: `POST /auth` answers with `Cache-Control: no-store`.
- [SECURITY] `api`: `POST /auth` compares `API_TOKEN` in constant time, and a Bearer token with non-ASCII characters no longer causes a 500.
- [SECURITY] `core`: a setting value that fails its regex is no longer written to the logs.
- [SECURITY] `core`: a request whose target and `Host` header name different hosts gets a 400. A front proxy that rewrites one must rewrite both.
- [SECURITY] `core`: with BunkerWeb's error pages, rewrites in custom server configs no longer run for a refused request.
- [SECURITY] `core`: path rules match both readings of an encoded slash (`%2F`). Exemptions such as `WHITELIST_URI` must cover both.
- [SECURITY] `country`: with `WHITELIST_COUNTRY` set, a request whose country lookup fails is denied instead of allowed.
- [SECURITY] `crowdsec`: AppSec inspects the body of HTTP/2 and HTTP/3 requests sent without `Content-Length`.
- [SECURITY] `docker`: update Alpine `busybox` to 1.37.0-r35 and `sqlite` to 3.54.1-r1, fixing CVE-2026-119586, CVE-2026-124747, CVE-2026-38754 and three lower-severity busybox CVEs.
- [SECURITY] `examples`: the Authelia and authentik examples send `$host` to the login service. If you started from one, copy the new `REVERSE_PROXY_HEADERS_999`.
- [SECURITY] `headers`: `COOKIE_AUTO_SECURE_FLAG` adds `Secure` to cookies that only mention "secure" in their name, value, Path or Domain.
- [SECURITY] `installer`: a Docker upgrade backs up into a private `mktemp` directory, and `--backup-dir` must be a real directory you own.
- [SECURITY] `letsencrypt`: ACME passthrough accepts only exact, query-free HTTP-01 token requests.
- [SECURITY] `linux`: root no longer follows links in the runtime directories. `tmp.env` is now `nginx:nginx` 660, and an admin link there must be root-owned.
- [SECURITY] `linux`: an upgrade skips linked env and database files, and keeps its markers in the root-only backup directory instead of `/var/tmp`.
- [SECURITY] `modsecurity`: update ModSecurity to v3.0.19 and ModSecurity-nginx to v1.0.6 (85 advisories). Inspection now runs after the Lua plugins.
- [SECURITY] `modsecurity`: with ModSecurity on, static and cached files ignore `Range` and lose `Accept-Ranges`. See the ModSecurity docs.
- [SECURITY] `modsecurity`: XML with a DTD subset and ambiguous multipart bodies (`.mht` upload, unquoted boundary with `=:/`) now get a 400.
- [SECURITY] `modsecurity`: a denied request no longer reaches a backend via a named `error_page` or `post_action`. Check custom named error pages.
- [SECURITY] `modsecurity`: the later `modsecurity_rules` now wins, so `SecRuleEngine Off` in a `server-http` config is ignored. Use type `modsec`.
- [SECURITY] `modsecurity`: with global CRS, `SecRuleEngine Off` in an `http` custom config now turns inspection off on the default server.
- [SECURITY] `modsecurity`: in custom rules, regex exclusions only cover their own collection, and phase 2 runs even with `SecRequestBodyAccess Off`.
- [SECURITY] `modsecurity`: update OWASP CRS v4 to 4.32.0, fixing 10 advisories. `.lock` URLs and a `useragent` User-Agent are now blocked.
- [SECURITY] `modsecurity`: `ALLOWED_METHODS` now wins over `tx.allowed_methods` in custom configs; lists separated by spaces are still read.
- [SECURITY] `nginx2bw`: the backup directory and tarball are owner-only.
- [SECURITY] `securitytxt`: later access plugins run on services that serve no `security.txt`.
- [SECURITY] `ui`: a login for an unknown user costs the same bcrypt work as a wrong password.
- [SECURITY] `ui`: the session ID is renewed once the TOTP step succeeds.
- [SECURITY] `ui`: template IDs and service names are escaped in the Custom configs and Cache filters.
- [FEATURE] `all-in-one`: opt-in periodic CrowdSec hub updates (`CROWDSEC_HUB_AUTO_UPDATE=yes`, `CROWDSEC_HUB_UPDATE_INTERVAL`, default `86400`s, minimum `3600`s) validate the on-disk configuration before restarting only the embedded `crowdsec` process when hub items or data files change. (Fixes #4283)
- [FEATURE] `api`, `sessions`: a warning is logged at start when `API_TOKEN` or `SESSIONS_SECRET` is shorter than 16 characters. Nothing is refused.
- [FEATURE] `core`: ClientHello plugins get `hello.peer_trusted`, true when the PROXY protocol peer is a trusted network.
- [FEATURE] `crowdsec`: authenticate to the Local API with a TLS client certificate (`CROWDSEC_API_TLS_AUTH`), verify it with its own `CROWDSEC_API_SSL_VERIFY`, and filter decisions by scenario (`CROWDSEC_SCENARIOS_*`).
- [FEATURE] `crowdsec`: new `CROWDSEC_STREAM_REQUEST_TIMEOUT` and `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` settings.
- [FEATURE] `crowdsec`: `CROWDSEC_USAGE_METRICS` (`yes`) sends usage metrics to the Local API every 15 minutes, visible in `cscli metrics`.
- [FEATURE] `installer`: Full Docker installs can enable CrowdSec with `--crowdsec` or include AppSec with `--crowdsec-appsec`. Both enable local logs.
- [FEATURE] `installer`: Docker installs accept an external Redis, `--no-redis`, Valkey, Redis memory limits, `--dns-resolvers` and `--api-https`.
- [FEATURE] `installer`: Docker installs accept `--api`, `--ui-direct`, `--no-ui-admin` and the wizard options, and refuse `--ui-https-selfsigned`.
- [FEATURE] `ui`: the instances page shows the last reload error of each instance, and the failover banner lists one block per instance.
- [FEATURE] `ui`: choose a service's template in Easy, Advanced and Raw modes. A new service opened in Advanced or Raw starts with no template, not `low`.
- [FEATURE] `ui`: the global settings ask for confirmation before enabling `USE_PROXY_PROTOCOL`. Thanks to @gaurav0107 for the fix. (Fixes #3596)
- [BUGFIX] `antibot`: the UI rejects incomplete settings, logs name invalid fields and ALTCHA uses the configured denial status. (Fixes #4291)
- [BUGFIX] `antibot`: Cap.js can block automated browsers again. Thanks to @kanabeat for the fix. (Fixes #4301)
- [BUGFIX] `api`: a user who only holds write permissions can sign in.
- [BUGFIX] `api`: `GET /plugins?with_data=true` returns the plugin data as base64, and plugin archives whose members start with `./` are accepted.
- [BUGFIX] `api`: after a transient read-only failure the API retries the primary database, instead of staying read-only.
- [BUGFIX] `api`: a service change that loses a race with another save is retried, and `PATCH /global_settings` answers 409.
- [BUGFIX] `autoconf`: a blank `bunkerweb.io/SERVER_NAME` on a Gateway stream route no longer crashes the Kubernetes controller in a loop.
- [BUGFIX] `autoconf`: an object that cannot become a service is skipped with a log instead of failing every apply.
- [BUGFIX] `autoconf`: a service whose first server name is invalid is skipped, instead of breaking the configuration of every service.
- [BUGFIX] `autoconf`: Swarm ignores custom configs of other namespaces when `NAMESPACES` is set, and skips tasks that have no node yet.
- [BUGFIX] `autoconf`: a global settings ConfigMap without a site now ignores `SERVER_NAME`, `MULTISITE` and `IS_DRAFT`, with a warning.
- [BUGFIX] `backup`: `BACKUP_ROTATION` keeps the newest archives after a database engine change.
- [BUGFIX] `backup`: a failed restore keeps the live database instead of dropping it first.
- [BUGFIX] `badbehavior`: count offences in their real window after a missed timer tick, and stop detect-mode services, expired bans or a full local store from blocking a due ban. (Fixes #4306)
- [BUGFIX] `bans`: an unban reports a Redis failure instead of a false success, and a retry removes the remaining keys.
- [BUGFIX] `blacklist`: the plugin page no longer fails on the header counter.
- [BUGFIX] `bunkernet`: the queue of pending reports is capped at 100 entries of 32 KiB, and extra reports are dropped.
- [BUGFIX] `core`: a service ID that shares a settings prefix with another, such as `app` and `app_api`, is refused.
- [BUGFIX] `core`: a global value set by environment, API or web UI now wins over the global `USE_TEMPLATE`. After the upgrade, affected services switch to your value.
- [BUGFIX] `core`: with a global `USE_TEMPLATE`, values set on a service are no longer overridden or dropped.
- [BUGFIX] `core`: `<service>_USE_TEMPLATE` naming the global template is now kept, so on that service the template beats global values.
- [BUGFIX] `core`: a template no longer adds a second reverse proxy or gRPC location for a URL you already serve.
- [BUGFIX] `core`: a value or template declared on a templated service now survives later template or global changes, even if equal to the inherited one.
- [BUGFIX] `core`: declaring a numbered setting both with and without the `_0` suffix no longer fails the save. The `_0` value wins, and it also survives a plugin restore.
- [BUGFIX] `core`: NGINX now gets the same values as `variables.env` with a template. A service's template beats a global value there too.
- [BUGFIX] `crowdsec`: an invalid AppSec endpoint disables only AppSec, and a failing bouncer skips only its service.
- [BUGFIX] `crowdsec`: large request bodies are streamed to AppSec instead of loaded in memory, and a chunked body no longer keeps its `Transfer-Encoding` header.
- [BUGFIX] `crowdsec`: a trailing slash in `CROWDSEC_API` no longer breaks the Local API requests.
- [BUGFIX] `crowdsec`: a decision with less than a second left no longer makes the whole Local API response count as invalid.
- [BUGFIX] `crowdsec`: CIDR values in `Ip` decisions now apply to the whole range. Thanks to @fabriziosalmi for the fix. (Fixes #4303)
- [BUGFIX] `crowdsec`: old decisions no longer fill shared memory on stream startup. Thanks to @m4r1k for the fix. (Fixes #4285)
- [BUGFIX] `crowdsec`: visitors with no decision are no longer blocked while the Local API is stopped or hangs.
- [BUGFIX] `greylist`, `whitelist`: a list that changed still reloads when another URL or service fails to download.
- [BUGFIX] `installer`: Docker upgrades no longer stop at the backup step, which passed `bwcli` an option it reads as `--debug`.
- [BUGFIX] `installer`: new Docker managers publish Redis (password, no TLS) on a private primary IPv4 so workers reach it. A public one needs `--redis-bind`.
- [BUGFIX] `installer`: a Docker `.env` value that Compose would cut or trim, such as `Abc #def1!`, is refused.
- [BUGFIX] `installer`: `bw-scheduler` waits for a healthy `bw-db`. Older Docker stacks get this on the next run, which recreates `bw-db`.
- [BUGFIX] `installer`: the installer warns that `.env.bak` keeps the previous `DATABASE_URI` and passwords.
- [BUGFIX] `installer`: a failed local MariaDB bootstrap is no longer reported as installed.
- [BUGFIX] `installer`: a local PostgreSQL on the RHEL family accepts the BunkerWeb login.
- [BUGFIX] `installer`: a Linux upgrade that stops with half-installed packages prints its recovery steps on bash 5.2 and older too.
- [BUGFIX] `letsencrypt`: a forced renewal keeps the current certificate until the new one is installed.
- [BUGFIX] `letsencrypt`: the renewal job exits with an error status when saving the renewed certificates to the database fails.
- [BUGFIX] `letsencrypt`: renewals of certificates issued with an older Python path use the scheduler's Python again.
- [BUGFIX] `limit`: `USE_LIMIT_REQ=no` is honoured when `USE_LIMIT_REQ_GLOBAL` is on.
- [BUGFIX] `metrics`: the stored User-Agent is cut at 512 bytes, like the URL.
- [BUGFIX] `modsecurity`: a reload uses less memory.
- [BUGFIX] `modsecurity`: configuration checks and reloads run faster on Alpine with per-service CRS. (Fixes #4086)
- [BUGFIX] `modsecurity`: your anomaly thresholds and detection paranoia level now win over the `low`, `medium` and `high` templates, including existing custom configs.
- [BUGFIX] `modsecurity`: template rule IDs 900110 and 900001 became 9803000 to 9803003 (`medium` has none left). Update any `SecRuleRemoveById`.
- [BUGFIX] `modsecurity`: with global CRS, the `high` template and a blocking paranoia level of 3 or 4 no longer answer 500 to every request.
- [BUGFIX] `scheduler`: a manually installed plugin is kept until the startup scan has saved it.
- [BUGFIX] `scheduler`: a custom config without a final newline no longer breaks the ModSecurity file loaded after it. Thanks to @RF1705 for the fix.
- [BUGFIX] `scheduler`: an instance keeps its HTTPS settings when the API HTTP port changes.
- [BUGFIX] `scheduler`: from this version, restarts no longer save unused template files as `manual` configs (the upgrade from 1.6.20 still can). Delete any by hand.
- [BUGFIX] `scheduler`: a reload no longer undoes files just changed in `/etc/bunkerweb/configs` when it can read the folder and save them.
- [BUGFIX] `templates`: a template's custom configurations are applied when `MULTISITE` is `no`.
- [BUGFIX] `ui`: the delete preview shows health badges for instances with dotted hostnames. (Fixes #4265)
- [BUGFIX] `ui`: delete and conversion previews handle punctuation in config and service names. (Fixes #4265)
- [BUGFIX] `ui`: the web UI and the API accept 32 KiB header fields, so large SSO cookies no longer get a 431. (Fixes #4268)
- [BUGFIX] `ui`: a login without Remember me gets a session cookie that ends with the browser. Existing sessions and PRO SSO logins keep theirs.
- [BUGFIX] `ui`: the `BISCUIT_PUBLIC_KEY` and `BISCUIT_PRIVATE_KEY` pair replaces the stored key files, as in the API. Setting only one stops the UI.
- [BUGFIX] `ui`: a reader-role user with 2FA can finish logging in.
- [BUGFIX] `ui`: the config editor is editable for configs created by the API or the setup wizard.
- [BUGFIX] `ui`: the setup wizard keeps every server name typed, and refuses the setup when one is already in use.
- [BUGFIX] `ui`: sorting the Reports page by a mixed-type column no longer leaves the table empty.
- [BUGFIX] `ui`: an unreadable TOTP enrolment secret no longer fails `/profile` with a 500, and an unreadable log directory no longer fails `/logs`.
- [BUGFIX] `ui`: changing the template of a service no longer saves the old template values as the service's own settings.
- [BUGFIX] `ui`: service edits and bulk actions refuse to overwrite a change made at the same time.
- [BUGFIX] `ui`: uploaded plugins are stored under their `plugin.json` ID, and `/plugins` no longer wipes pending uploads. Re-upload any left over.
- [BUGFIX] `ui`: deleting a plugin always flags the change, and a cancelled Let's Encrypt delete no longer leaks into the next bulk delete.
- [BUGFIX] `ui`: saving the global settings no longer deletes a global template stored through the API, which the page does not show.
- [PERF] `core`: faster configuration generation, IP list checks, rate limiting and service editing on large deployments.
- [DOCS] `authbasic`: the `AUTH_BASIC_LOCATION` example uses `/admin`, so the path itself is protected.
- [DOCS] `antibot`, `country`: `ANTIBOT_IGNORE_URI` and `COUNTRY_IGNORE_URI` patterns also match the query string.
- [DOCS] `installer`: names the Docker client settings the shell still controls.
- [DOCS] `advanced`: when reverse DNS lookups happen, what they cost and how to choose resolvers.
- [DOCS] `advanced`: the `dnsmasq` examples keep container names resolving and no longer publish port 53.
- [DOCS] `web-ui`: `/setup` stays open until an administrator exists; the quickstart guide explains how to protect it.
- [LINUX] Fedora 44 and 45 packages require NGINX 1.30.9, which replaced 1.30.8 in Fedora's repositories.
- [LINUX] The Fedora and RHEL packages depend on `util-linux`, whose `setpriv` the services use to run steps as `nginx`.
- [MISC] `headers`: the default `Permissions-Policy` denies `cross-origin-storage`, `monetization` and `tool-composition`, and drops `tools`, which Chromium removed.
- [DEPS] Updated lua-resty-session to v4.5.1
- [DEPS] Updated lua-resty-openssl to v1.10.1 and lualogging to v1.8.3
- [DEPS] Updated lua-resty-mlcache to v2.8.0 (the cache starts cold once) and headers-more-nginx-module to v0.42
- [DEPS] Updated Zstandard to v1.6.0 and Mbed TLS to v4.3.0
- [DEPS] `crowdsec`: the Lua bouncer is revendored from lua-cs-bouncer at commit 26314ef0 (2026-12-02), with its changes listed in `lib/UPSTREAM.md`.
- [DEPS] Updated the migration image to Python 3.12 and the RHEL images to UBI 9.9 and 10.3

## v1.6.20 - 2026/12/10

- [SECURITY] `deps`: update NGINX to 1.30.9, fixing CVE-2026-137663, CVE-2026-141128, CVE-2026-141132, CVE-2026-141133, CVE-2026-141135 and CVE-2026-141138. Fedora 44 and 45 packages require NGINX 1.30.8.
- [LINUX] Drop Fedora 43 packages: its repositories do not ship NGINX 1.30.8 or later
- [SECURITY] `docker`: update the Alpine `sqlite-libs` package to 3.54.1-r0, fixing CVE-2026-119373, CVE-2026-119374, CVE-2026-119379 and seven lower-severity SQLite CVEs.

## v1.6.19 - 2026/12/03

- [SECURITY] `core`: Let's Encrypt DNS credentials, the PRO ACME archive and the PRO exporter key pair in the job cache are admin-only in the UI and the API.
- [SECURITY] `api`: `GET /global_settings` and `GET /services/{service}` mask secret settings for callers who cannot update them, and writes refuse `********`.
- [SECURITY] `api`: an ACL bootstrap entry set to `false` now revokes the permission, and `"admin": false` removes the admin flag.
- [SECURITY] `api`: ACL bootstrap values that are not JSON booleans are ignored with a warning. 1.6.18 read `"admin": "false"` as true: check your file and the stored rights.
- [SECURITY] `api`: `BISCUIT_PRIVATE_KEY` and `BISCUIT_PUBLIC_KEY` now replace the stored key files. If yours differ from the files, issued tokens stop working after the upgrade.
- [SECURITY] `docker`: update the Alpine `openssl` packages to 3.5.10-r0, fixing CVE-2026-124709 and CVE-2026-107493.
- [SECURITY] `docker`: update Alpine `busybox` to 1.37.0-r32 and `libxml2` to 2.13.9-r5, fixing CVE-2026-140044 and thirteen libxml2 CVEs.
- [FEATURE] `ui`: a plugin page can set `menu_entry` on its blueprint to show its own name and its plugin's icon in the sidebar.
- [FEATURE] `installer`: pick the DNS resolvers from a checklist. New Linux installs default to DNS4EU and Cloudflare; existing installs keep their `DNS_RESOLVERS`.
- [FEATURE] `installer`: a Docker install can use MariaDB (default), MySQL, PostgreSQL or an external database. Existing stacks keep MariaDB.
- [FEATURE] `core`: the default access log format prints the authenticated user (set by a plugin, else the Basic Auth name). A name outside `[A-Za-z0-9.@+_%-]` prints `-`.
- [BUGFIX] `api`: setting values that fail their setting's check and API ports outside 1 to 65535 are refused; an unchanged stored value is not rechecked.
- [BUGFIX] `api`: an instance name or server name over 256 characters is refused (422) instead of failing in the database or being stored on SQLite.
- [BUGFIX] `scheduler`: an instance with an unusable API port is marked down and skipped instead of stopping the scheduler, the web UI and the jobs.
- [BUGFIX] `scheduler`: the version of a development or testing database is now committed, and the container scheduler stops when the update fails.
- [BUGFIX] `core`: `DATASTORE_LRU_SIZE` now defaults to `10k` (was `1k`); installs with thousands of host names should still raise it.
- [BUGFIX] `core`: `DNS_RESOLVERS` accepts a resolver that contains an earlier one, such as `10.0.0.1 10.0.0.10`, and refuses every real repeat.
- [BUGFIX] `core`: `API_WHITELIST_IP` no longer refuses IPv6 lists such as `::1 abc::1` as duplicates.
- [BUGFIX] `installer`: no more server IP question at the end of an install or upgrade; a first install notes which address the URLs use.
- [BUGFIX] `installer`: a resumed install lists options passed again with another value; an unattended rerun stops instead of silently using the saved ones.
- [BUGFIX] `installer`: a Docker install writes a `TOTP_ENCRYPTION_KEYS` value the web UI accepts, and a re-run repairs an unusable one.
- [BUGFIX] `ui`: recovery codes still log in after the TOTP keys changed, and an invalid `TOTP_ENCRYPTION_KEYS` is reported at startup.
- [BUGFIX] `all-in-one`: CrowdSec starts again when `CROWDSEC_APPSEC_URL` is empty or external; the packaged AppSec acquisition loads only for the local one.
- [BUGFIX] `ui`: the service export tooltips show the service name in every language, and service import is translated into Brazilian Portuguese. Thanks to @jepharaujo for the fixes.

## v1.6.19~rc2 - 2026/11/30

- [SECURITY] `ui`: users without the `write` permission see `[REDACTED]` instead of secret setting values on the settings pages and in the service export. Only super-admins can view, stream, or download logs, including the Support Logs ZIP.
- [SECURITY] `mtls`: plain HTTP requests that mTLS should protect are redirected to HTTPS, not served. `MTLS_HTTP_POLICY=allow` restores the old behavior.
- [SECURITY] `mtls`: a whitelisted client now needs a client certificate where mTLS requires one. `PLUGINS_ORDER_ACCESS=ssl whitelist mtls` restores the old order.
- [SECURITY] `mtls`: the placeholder CA used while no client CA is configured is regenerated, and its private key is never stored.
- [SECURITY] `mtls`: a new CRL or client CA bundle drops the cached TLS sessions, so a revoked client cannot resume an earlier session.
- [SECURITY] `docker`: update the base image to NGINX 1.30.8 and Alpine `libexpat` to 2.11.0-r0, fixing CVE-2026-132779, CVE-2026-124317, CVE-2026-128241 and CVE-2026-134703.
- [SECURITY] `deps`: update libinjection to v4.0.3, fixing GHSA-r97g-xfh2-h3jj, where a tab or carriage return inside `javascript:` evaded the `@detectXSS` operator that the Core Rule Set XSS rules use.
- [BREAKING] `mtls`: a missing or invalid client certificate no longer counts toward Bad Behavior bans and gets BunkerWeb's 400 page. `MTLS_COUNT_BAD_BEHAVIOR=yes` counts it again.
- [BREAKING] `ui`: the web UI now honours the `REDIS_SSL_VERIFY` default (`no`) for all its Redis TLS connections, like the WAF, which fixes Redis and Sentinel behind a private CA, where it always verified the certificate before. To keep verification, set `REDIS_SSL_VERIFY=yes` before upgrading and make sure the UI trusts the issuing CA.
- [FEATURE] `antibot`: add opt-in, self-hosted ALTCHA proof-of-work challenges. Thanks to @Marvo2011 for the original PR #2922. (Fixes #2675)
- [FEATURE] `mtls`: the `client-cert` job runs hourly and reports expired, expiring or missing CRLs and expired or non-CA bundle certificates.
- [FEATURE] `mtls`: an invalid `MTLS_URL` regex is logged at startup with the service and the pattern.
- [BUGFIX] `scheduler`: a scheduler that starts without its plugin files (a stateless pod on Kubernetes) no longer deletes the jobs, job cache and environment-set values of external and PRO plugins at its first save. It preserves the PRO ACME certificate cache across stateless scheduler restarts.
- [BUGFIX] `ui`: ModSecurity no longer blocks valid values of the settings fields that carry free text (HTML to inject, Permissions-Policy, allowed methods, secrets and passwords), the profile password change, the template editor and the custom configs of the built-in templates. Every other field, the query string, the CSRF token and every other route stay inspected.
- [BUGFIX] `installer`: upgrading a native Linux install installs the NGINX version the new BunkerWeb package requires, even when NGINX is held or versionlocked, and checks that both packages download before stopping any service. If the package install fails and the script can verify that the previous or the new packages are in place, it starts the stopped services again and puts your original holds or versionlocks back; otherwise it leaves them as they are and prints the commands to recover. A request for a version older than the installed one is now refused before any change, because the database is not rolled back. (Fixes #4244)
- [BUGFIX] `core`: a DNS resolver failure is remembered for `DNS_FAILURE_CACHE_TIME` seconds (60 by default), so an outage no longer sends reverse DNS and DNSBL queries on every request. It is still never treated as a missing record.
- [BUGFIX] `core`: a failed forward lookup during reverse DNS confirmation no longer caches a negative whitelist, greylist or antibot result for a day.
- [BUGFIX] `modsecurity`: a whitelisted client no longer triggers the phase 1 CRS rules that follow the whitelist rule 9800000, in block and detect mode. Per-service custom `modsec` phase 1 rules placed after the CRS are skipped too. (Fixes #4248)
- [BUGFIX] `letsencrypt`: Let's Encrypt HTTP-01 works again on RHEL 9 family installs: the certbot hooks run with the scheduler's Python interpreter. (Fixes #4249)
- [BUGFIX] `autoconf`: the Kubernetes controller no longer loops on an expired watch, reconciling every Service each time. Thanks to @Mohit20057 for PR #4241. (Fixes #4215)
- [BUGFIX] `ui`: the Reports page shows ModSecurity reports whose matched data is not valid UTF-8 instead of silently dropping them. (Fixes #4261)
- [DOCS] `linux`: add tested Ansible and Puppet examples (restart only the scheduler to apply changes, resume an interrupted run, exact `nginx` and `bunkerweb` version locks on RHEL), say how to get EPEL on RHEL, install the `versionlock` plugin first, use `dnf makecache` in the RedHat install, and reload the scheduler after editing `variables.env`.

## v1.6.19~rc1 - 2026/11/23

- [SECURITY] `docker`: update the Alpine `mariadb-client` and `mariadb-common` (11.8.10-r0), `libxml2` (2.13.9-r3) and `py3-pip` (26.1.2-r1) packages, fixing 15 CVEs.
- [SECURITY] `deps`: update NGINX to 1.30.8, fixing CVE-2026-132779 (excessive CPU usage in TLS 1.3), which only matters with `ssl_early_data on` in a custom configuration. The Docker images and Fedora stay on 1.30.7 (Fedora 43 on 1.30.6) until they ship 1.30.8. (Refs #4239)
- [DEPS] `linux`: Fedora 44 and 45 packages require NGINX 1.30.7; Fedora 43 stays on 1.30.6 until Fedora ships 1.30.7.
- [BUGFIX] `ui`, `antibot`, `modsecurity`: with global CRS, long server name lists no longer exceed the libModSecurity regex size limit and fail every reload.
- [BUGFIX] `core`: on Linux and all-in-one, the scheduler's push of unchanged custom configs to its local instance no longer fails on a folder the instance cannot write, when unpacking keeps their permissions (for example `root:nginx` 750/640).
- [BUGFIX] `autoconf`: a scheduler restart on Kubernetes no longer erases the PRO setting values that Ingress annotations set. (Refs #4107)
- [BUGFIX] `deps`: sessions over 1 kB, such as OpenID Connect logins, are restored again on the Linux packages, ending a login redirect loop since 1.6.18. (Fixes #4237)

## v1.6.18 - 2026/11/20

- [BUGFIX] `ui`: when a template save fails, the template editor says whether the WAF or an expired session stopped it.
- [BUGFIX] `ui`: easy mode keeps a value set back to the global default when a template sets another one on a new service.
- [BUGFIX] `ui`: emptying an easy mode field that cannot be empty saves the setting default instead of rejecting the whole save.
- [BUGFIX] `scheduler`: with `IGNORE_FAIL_SENDING_CONFIG=yes`, a failed config or plugin push no longer blocks the reload. (Refs #4086)
- [MISC] `blacklist`: the Data-Shield Critical list is now the paid Data-Shield Pro feed; the old preset now downloads the free Community Standard list.

## v1.6.18~rc5 - 2026/11/19

- [SECURITY] `ui`: service names, instance hostnames and ban services are inserted as text in the bulk-action modals, fixing a stored XSS.
- [SECURITY] `api`: the internal HTTPS client falls back to HTTP only when the peer does not speak TLS, never after a reset, timeout or certificate error.
- [SECURITY] `support`: `bwcli support` and the UI redact JSON ModSecurity audit logs and URL credentials in the masked configuration export.
- [SECURITY] `database`: SQL bound parameters no longer appear in logged persistence errors.
- [SECURITY] `core`: multi-line file settings are encoded in variables.env, so their content can no longer add other settings.
- [SECURITY] `api`: only the docs path itself skips authentication, so `API_DOCS_URL` can no longer expose other routes; `/` is refused.
- [SECURITY] `deps`: update NGINX to 1.30.7, fixing nine CVEs including HTTP/2 and HTTP/3. Fedora stays on 1.30.6 until 1.30.7 ships there.
- [SECURITY] `api`: Basic and login authentication check passwords off the event loop and leak less timing about which usernames exist.
- [SECURITY] `api`: deleting sensitive job cache files is restricted to API administrators, like reading them.
- [SECURITY] `ui`: deleting sensitive job cache files from the cache page is restricted to administrators, like viewing them.
- [SECURITY] `docker`: update the Alpine `openssl` packages to 3.5.9-r1, fixing five CVEs (CVE-2026-107496, -88822, -88823, -95691, -95692).
- [FEATURE] `dnsbl`: `DNSBL_LIST` can be set per service; services without an override keep the global list. (Fixes #4018)
- [BUGFIX] `linux`: reinstalling a package keeps the data and starts the services; absent units are tolerated, stop failures still abort.
- [BUGFIX] `ui`: a long login username can no longer stall UI workers; the logged username is bounded and the diagnostics redactor runs in linear time.
- [BUGFIX] `jobs`: the API server certificate job keeps the previous certificate, so a restarted scheduler or UI still reaches instances that have not reloaded.
- [BUGFIX] `scheduler`: the deletion of the last manual custom config is honored only after a complete scan of the managed folders.
- [BUGFIX] `scheduler`: inactive service CRS custom configs and manual source files are kept when generation fails or global CRS is enabled.
- [BUGFIX] `scheduler`: down instances are no longer publication recipients and receive the current configuration when they return.
- [BUGFIX] `scheduler`: busy or failed custom config and plugin uploads are retried until each instance has received them.
- [BUGFIX] `scheduler`: an accepted reload is confirmed before any retry, and instances that already confirmed it are not reloaded again.
- [BUGFIX] `scheduler`: jobs close their own database connections when they end, so MariaDB and MySQL no longer log them as `Aborted connection`.
- [BUGFIX] `scheduler`: each scheduled job runs once per due slot, plugins in parallel, ending the `Failed to reload cached module` warnings.
- [BUGFIX] `scheduler`: scheduled jobs wait out a read-only database, its recovery keeps retrying, and every failed job of a batch is recorded.
- [BUGFIX] `scheduler`: a job's own error and exit code are kept when the scheduler closes the database connections the job opened.
- [BUGFIX] `autoconf`: Gateway routing and class isolation survive Kubernetes API list failures; transient discovery errors fail startup.
- [BUGFIX] `autoconf`: Kubernetes retries a failed configuration save or apply after 10 s, and Docker, Swarm and Kubernetes keep the last saved configuration as the baseline, so a failed save is written again. (Refs #4107)
- [BUGFIX] `autoconf`: Kubernetes pods without an IP yet are no longer registered under a name that never resolves, sparing a second pass on scale-up.
- [BUGFIX] `integrations`: fix the Web UI database URIs in the PostgreSQL and MariaDB Kubernetes manifests.
- [BUGFIX] `modsecurity`: separate active CRS after-plugin includes are kept in per-service and global CRS modes.
- [BUGFIX] `core`: generated ModSecurity fragments are included on the first configuration render.
- [BUGFIX] `core`: IPv6 service settings and custom configurations given through environment files and variables are kept.
- [BUGFIX] `reverseproxy`, `grpc`, `redirect`: quoted location operands and regex braces work again after upgrades.
- [BUGFIX] `core`: bare IPv4-mapped host entries in IP lists match both mapped and plain IPv4 clients.
- [BUGFIX] `realip`: downloaded trusted proxy lists now regenerate the configuration, so new ranges take effect.
- [BUGFIX] `api`: patching global settings no longer deletes the ones saved from the Web UI or the setup wizard.
- [BUGFIX] `misc`: the release version check requires exact version pins and rejects stale RC tokens that share the current version prefix.
- [BUGFIX] `ui`: Web UI workers restart after 200 requests by default instead of 1000, to release memory sooner; `UI_MAX_REQUESTS` is now documented. (Fixes #4163)
- [BUGFIX] `metrics`, `ui`: the Reports page keeps stored requests of any status, counts each request once in the panes and reads Redis in smaller batches. (Refs #4084)
- [BUGFIX] `autoconf`: Swarm no longer keeps the IDs of removed services, so their events stop triggering needless reconfigurations.
- [BUGFIX] `ui`: disabling 2FA or overriding the admin from the environment keeps the email, and a TOTP key change no longer locks the admin out.
- [BUGFIX] `ui`: uploading several plugins when some already exist no longer overwrites them or drops the new ones.
- [BUGFIX] `ui`: unsupported instance actions are refused with a 404 instead of being sent to the instance.
- [BUGFIX] `ui`: a request without a Host header no longer fails with an internal server error.
- [BUGFIX] `ui`: bulk unban, duration change and config or cache delete no longer act on the wrong row after hiding a table column.
- [BUGFIX] `ui`: "Reset to global value" now restores the global value in every language instead of the default.
- [BUGFIX] `ui`: the setup wizard no longer skips invalid fields on step 2, and shows an error when saving is refused.
- [BUGFIX] `core`: a reverse DNS resolver outage is no longer cached as "no PTR", so RDNS lists and ignores apply again once it is back.
- [BUGFIX] `stream`: denials from security plugins are only logged in detect mode, as on HTTP services.
- [BUGFIX] `crowdsec`: the CAPTCHA remediation reads the request body only when a solution is pending.
- [BUGFIX] `antibot`: a wrong captcha answer no longer writes the expected answer to the error log.
- [BUGFIX] `core`: blacklist, greylist and whitelist no longer fail on every request when one of their list settings is missing.
- [BUGFIX] `scheduler`: waiting for a recovering instance's reload no longer stalls scheduled jobs; confirmation resumes on the next healthcheck.
- [BUGFIX] `scheduler`: isolated database errors spread over its uptime no longer stop the scheduler; only consecutive failures do.
- [BUGFIX] `scheduler`: a manual custom config is no longer dropped when its service's template has a config of another type with the same name.
- [BUGFIX] `errors`: several status codes can share one custom error page instead of breaking the configuration.
- [BUGFIX] `docker`: the scheduler, Web UI, API and autoconf containers finish their graceful shutdown before they stop.
- [BUGFIX] `core`: an unusable log file no longer stops the shared Python logger from starting; it keeps logging to its other outputs.
- [BUGFIX] `installer`: database, Web UI admin and Redis passwords set through environment variables are validated like the flag values.
- [BUGFIX] `jobs`: removed DNSBL, RealIP and robots.txt feed entries are dropped on reload and stay removed after restart.
- [BUGFIX] `jobs`: DNSBL, RealIP and robots.txt keep the last valid entries for failed feeds and drop entries from removed feeds.
- [BUGFIX] `letsencrypt`: newly issued certificates take effect when another service fails or the database cache write is refused.
- [BUGFIX] `ssl`: custom and self-signed certificates keep their previous key pairs on write failure and reload after a successful retry.
- [BUGFIX] `plugins`: external plugin installation reports a failure when the database update fails.
- [BUGFIX] `database`: failed cleanup of expired UI sessions no longer triggers a reload.
- [BUGFIX] `modsecurity`: BunkerWeb rules move to IDs 9,800,000-9,809,999; update custom exclusions that name an old ID (map in the docs).
- [BUGFIX] `modsecurity`: single-site global CRS mode no longer loads the antibot and HTTP/3 rules twice.
- [DOCS] `splunk`: container integrations send the three logs to a Universal Forwarder as parsable `bunkerweb:*` sourcetypes, with rotation guidance.
- [DOCS] `scheduler`: the custom configuration section explains the `.bw-managed` marker, manual deletion and restore, and retained inactive service CRS files.
- [DOCS] `linux`: recommend `madvise` for transparent huge pages, since `always` can add hundreds of MB per reload. (Refs #4164)
- [DOCS] `pro`: the PRO plugin pages have current settings tables and corrected Migration, S3 restore, UI SSO, ACME and OpenAPI Validator guidance.
- [DEPS] Updated lua-resty-openssl version to v1.10.0
- [DEPS] Updated PyMySQL version to v1.2.4
- [DEPS] Updated pydantic-settings version to v2.16.3
- [DEPS] Updated FastAPI version to v0.162.7
- [DEPS] Updated psycopg version to v3.3.9
- [DEPS] Updated importlib-metadata version to v10.2.0
- [DEPS] Updated LuaJIT to v2.1-20261117
- [DOCUMENTATION] `modsecurity`: document the rule ID ledger and where runtime exclusions go; examples use IDs from the local range.

## v1.6.18~rc4 - 2026/11/17

- [SECURITY] `api`, `ui`: restrict sensitive job-cache content (core private keys, credentials) to API admin credentials and UI super administrators.
- [SECURITY] `autoconf`: secret setting values (keys, credentials, tokens, passwords) are no longer written to the logs, whatever the log level.
- [SECURITY] `linux`: the service wrappers ignore `PATH`, `HOME`, `PYTHON*`, `LD_*` and similar variables set in `variables.env` and the service env files.
- [SECURITY] `backup`: the pre-restore dump goes to a private temporary directory, and backup archives are created with mode 0600 from the start.
- [SECURITY] `core`: settings written through autoconf, the API or the database now refuse a value with an embedded newline, as the scheduler already did.
- [SECURITY] `dnsbl`, `country`, `reversescan`: a client denied by these plugins is still denied when the verdict cannot be written to the cache.
- [SECURITY] `antibot`: when the session store is unavailable, the request gets an HTTP 500 instead of passing without the challenge.
- [SECURITY] `authbasic`: the default `changeme` / `changeme` pair is ignored once another pair is configured, and `AUTH_BASIC_USER` refuses line breaks.
- [SECURITY] `ui`: form values and the setup configuration are no longer logged at DEBUG level, and the username of a failed login is escaped in the log.
- [SECURITY] `ui`: escape template ids in the templates deletion modal and the Services template filter.
- [SECURITY] `api`: an instance API certificate that does not match the pinned one now fails the call instead of falling back to HTTP.
- [SECURITY] `bunkernet`: reports never carry `Cookie`, `Authorization` or `Proxy-Authorization` headers or the values matched in them, with or without header filtering.
- [SECURITY] `api`: deny every request when `API_WHITELIST_IPS` is enabled but holds no valid IP or network.
- [SECURITY] `linux`: database migrations use a private copy of their configuration instead of editing the packaged `alembic.ini`.
- [SECURITY] `installer`: repository setup scripts run from a private temporary directory, removed on success or failure.
- [SECURITY] `linux`: packaged Python code, migrations included, is no longer group-writable after install or upgrade.
- [SECURITY] `linux`: packaged logs are created with mode 0640, and upgrades tighten existing logs and rotated archives to 0640.
- [SECURITY] `docker`: update the Alpine `zlib` package to 1.4-r0, fixing CVE-2026-4738 (its Deflate64 code is not built, so BunkerWeb was not exposed).
- [SECURITY] `docker`: update the Alpine `libpq` and `postgresql18-client` packages to 18.7-r0 in the API, autoconf, scheduler, UI and all-in-one images, fixing CVE-2026-6467 and 51 other PostgreSQL CVEs.
- [FEATURE] `bwcli`: `bwcli bans --json` prints the bans as JSON for scripts and monitoring.
- [FEATURE] `docker`: new floating image tags `1.6-edge` (newest release candidate or release), `1.6-rc`, `1.6-beta` and `1.6-alpha`, listed in the Docker docs.
- [FEATURE] `blacklist`, `greylist`, `whitelist`: new `*_URLS_REFRESH_INTERVAL` settings set how often URL lists are refreshed (default `1h`) (Refs #3994).
- [FEATURE] `linux`: support Fedora 45 (x86_64 and aarch64).
- [FEATURE] `letsencrypt`: add Hosttech as a DNS-01 provider, through the new `certbot-dns-hosttech` plugin.
- [FEATURE] `antibot`: new `ANTIBOT_INCLUDE_URI` setting challenges only the URIs that match it; `ANTIBOT_IGNORE_URI` still takes precedence (Refs #3647).
- [FEATURE] `zstd`: new optional Zstandard response compression (`USE_ZSTD`, off by default), preferred over Brotli and gzip when the client accepts it. Enabling it can add `Vary: Accept-Encoding` to eligible uncompressed, gzip and Brotli responses too.
- [FEATURE] `core`: `CLIENT_HEADER_TIMEOUT` and `CLIENT_BODY_TIMEOUT` now support per-service overrides.
- [FEATURE] `modsecurity`: new `MODSECURITY_SEC_AUDIT_LOG_FORMAT` setting (`Native` or `JSON`) writes the audit log as one JSON object per entry.
- [BUGFIX] `inject`: quotes and backslashes in `INJECT_HEAD` and `INJECT_BODY` no longer break the generated config; remove hand-added `\'` workaround escapes.
- [BUGFIX] `antibot`, `errors`, `inject`: `INJECT_HEAD` and `INJECT_BODY` are no longer applied to the antibot challenge page and BunkerWeb's error pages. (Refs #3234)
- [BUGFIX] `modsecurity`: response body rules now inspect Brotli-compressed responses too; ModSecurity used to see the compressed bytes when `USE_BROTLI=yes`. A response-body deny after headers were sent can leave the client with an incomplete response, as with gzip.
- [BUGFIX] `linux`: RHEL 9 and 10 packages now build ModSecurity with yajl, so JSON request bodies are parsed for CRS and `SecAuditLogFormat JSON` works.
- [BUGFIX] `limit`: `LIMIT_CONN_MAX_*` settings now accept only values NGINX supports (1 to 65535).
- [BUGFIX] `limit`: in local mode, simultaneous requests from one client across workers no longer exceed `LIMIT_REQ_RATE` (rates up to 100 per window).
- [BUGFIX] `reverseproxy`: warn when proxy caching is enabled on a location whose response buffering is off, since NGINX stores nothing there.
- [BUGFIX] `scheduler`: a configuration rejected by only some instances now keeps its failover warning, and a healthcheck no longer clears it.
- [BUGFIX] `scheduler`, `api`, `ui`: a reload that an instance has not confirmed is no longer reported as applied. (Refs #4086)
- [BUGFIX] `autoconf`: a health change of a BunkerWeb instance no longer triggers a full configuration regeneration and reload.
- [BUGFIX] `metrics`: blocked requests logged just before a reload are no longer missing from the reports.
- [BUGFIX] `scheduler`: after a scheduler restart, nginx no longer serves the default certificate before the custom or self-signed one is ready.
- [BUGFIX] `letsencrypt`: Route53 certificates are no longer reissued at every scheduler restart. (Fixes #4144)
- [BUGFIX] `dnsbl`: a clean verdict is cached for 60 seconds instead of a day when a DNSBL provider failed to answer.
- [BUGFIX] `reversescan`: a cache write failure for one port no longer prevents caching the results of the other ports.
- [BUGFIX] `ui`: remove ANSI escape sequences from the update-check alert box. (Fixes #4121, PR #4134) Thanks to @Mohit20057 for the fix.
- [BUGFIX] `ui`: renaming the admin user through `ADMIN_USERNAME` now applies at startup instead of failing with "User ... doesn't exist".
- [BUGFIX] `ui`: a client resuming the log stream from a far-behind offset gets the tail instead of the whole file.
- [BUGFIX] `ui`: users with the reader role can now load the Let's Encrypt certificate list.
- [BUGFIX] `letsencrypt`: the web UI refuses to delete or heal certificates while the database is read-only.
- [BUGFIX] `ui`: opening a plugin page no longer tries to remove the directory of a plugin installed on disk.
- [BUGFIX] `api`: an administrator username or password set through `API_USERNAME` and `API_PASSWORD` is now applied at startup.
- [BUGFIX] `api`: the rate limiter now honors `REDIS_SSL_VERIFY` for standalone Redis and Sentinel connections.
- [BUGFIX] `api`: a reload that NGINX rejects now fails at once and no longer blocks later reloads for five minutes (Refs #4086).
- [BUGFIX] `reverseproxy`: a location with `REVERSE_PROXY_PASS_REQUEST_BODY` set to `no` no longer forwards the client's `Content-Length`.
- [BUGFIX] `blacklist`, `greylist`, `whitelist`: keep a feed's last valid entries when its download fails or returns no valid entry.
- [BUGFIX] `linux`: Debian package rollback no longer overwrites or deletes the existing upgrade backups.
- [BUGFIX] `securitytxt`: sort the fields alphabetically and keep repeatable values in their configured order (Fixes #3705).
- [BUGFIX] `misc`: an external plugin download that fails (HTTP, connection or archive error) now fails the job instead of reporting success.
- [BUGFIX] `linux`: `systemctl reload` of the API and UI signals the running Gunicorn master; restart the service after editing its env file.
- [BUGFIX] `scheduler`: rebuild missing failover snapshots from the database before rolling back a rejected configuration.
- [BUGFIX] `linux`: upgrades back up SQLite with a validated snapshot that keeps committed WAL data, and RPM upgrades restore only their own.
- [BUGFIX] `linux`: a failed dependency extraction or backup restore now fails package setup and keeps the recovery material.
- [BUGFIX] `linux`: a plain package upgrade keeps an enabled, running API; uninstall stops the services first and keeps administrator unit files.
- [BUGFIX] `linux`: RHEL packages now require logrotate.
- [BUGFIX] `crowdsec`: start stream-mode decision synchronisation during worker initialisation, so an NGINX reload no longer leaves the poller dormant on quiet or whitelisted instances. (Fixes #4151)
- [BUGFIX] `badbehavior`: match status codes exactly, so aborted requests (status 0) no longer count toward bans. (Refs #4162)
- [BUGFIX] `errors`: the default error page no longer overflows narrow screens, and its text and links have readable contrast.
- [BUGFIX] `whitelist`: IP, network, ASN, URI and User-Agent matches now bypass ModSecurity on the first request after a reload; rDNS applies from the second.
- [PERF] `core`: in a 2-worker lab test, request-path CPU drops 14.2% for HTTP proxying and 33.3% for TLS proxying with the community blacklists.
- [PERF] `blacklist`: reuse downloaded lists between requests instead of copying and deduplicating them each time.
- [PERF] `core`: build the reserved-address matcher once per worker and cache successful plugin module lookups.
- [PERF] `core`: avoid temporary result-check tables and build informational log messages only when their level is enabled.
- [PERF] `sessions`: stop reading the random cookie name and secret from shared memory on every request.
- [PERF] `errors`: the default error page is 44% lighter (a 403 drops from about 69 KB to 39 KB), with no visible change (Refs #3892).
- [PERF] `antibot`: the challenge pages are about 30% lighter once minified (about 20% with gzip or Brotli), with no visible change.
- [UI] The web UI is more accessible (zoomable viewport, named icon buttons and fields), and news images load at 768 px instead of full size.
- [DOCS] `linux`: the custom configuration section says where NGINX includes each type and how to check a file is live.
- [DOCS] `reverseproxy`: `REVERSE_PROXY_KEEPALIVE` does not pool backend connections by itself; the docs show how to pool with a named upstream.
- [DOCS] `modsecurity`: document response-body inspection limits for upstream-compressed content and how to request uncompressed content for one reverse-proxy location.
- [DOCS] `core`: a new section shows how to send the access, error and ModSecurity audit logs to Splunk, with a `key=value` access log and a JSON audit log. The Splunk side uses the official BunkerWeb Add-on for Splunk from Splunkbase.
- [DOCS] The docs site is more accessible (link contrast, focus rings, a pause button for the banner) and no longer shifts while loading.
- [DOCS] The docs pages declare absolute `hreflang` alternates, so search engines serve each visitor the right language.
- [MISC] `headers`: the default `PERMISSIONS_POLICY` also denies `semantic-embedder` and drops `browsing-topics`, which Chromium removed.
- [MISC] `antibot`: the JavaScript challenge status line reads "computing proof" instead of "searching nonce". (Refs #4172)
- [MISC] `antibot`: the challenge pages gain a named footer link, a visible captcha field border and no autocapitalisation of the captcha code.
- [DEPS] Updated lua-resty-session to v4.3.0
- [DEPS] Updated zlib to v1.4
- [DEPS] Updated LuaJIT to v2.1-20261107
- [DEPS] Updated resty-redis-cluster to v1.8.0
- [CONTRIBUTION] Thank you [gaurav0107](https://github.com/gaurav0107) for keeping `INJECT_HEAD` and `INJECT_BODY` off the antibot challenge page. (#4153)
- [CONTRIBUTION] Thank you [rakku5555](https://github.com/rakku5555) for your contribution regarding the `Japanese` translation of the web UI. (#4154)

## v1.6.18~rc3 - 2026/11/05

- [BUGFIX] `crowdsec`: `CROWDSEC_METADATA_CACHE_SIZE` now defaults to `24m`, so report metadata for the whole Community Blocklist fits in stream mode. (Refs #4135)
- [SECURITY] `api`: when `API_LISTEN_HTTPS=yes`, the scheduler, UI, API service and `bwcli` check that an instance presents the generated API certificate (SHA-256 pin) instead of trusting any. A mismatch is logged and the call still falls back to HTTP.
- [SECURITY] `ui`: failed logins (password, TOTP or recovery code) are counted per client IP and per username in the database, and five in 15 minutes lock that IP or username for 15 minutes (`LOGIN_THROTTLE`, `LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_MINUTES`, `LOGIN_LOCKOUT_MINUTES`).
- [SECURITY] `core`: an IPv6 address is now one ban whatever its spelling (expanded, upper case or IPv4-mapped), in every ban, unban and lookup path.
- [SECURITY] `core`: an IPv4-mapped IPv6 client (`::ffff:a.b.c.d`) now matches the IPv4 rules of IP lists, trusted proxies, bans and rate limits.
- [SECURITY] `core`: an invalid or zone-id entry in an IP list is now skipped instead of disabling the whole list.
- [SECURITY] `docker`: update the Alpine `libexpat` package to 2.10.0-r0 in the BunkerWeb and all-in-one images, fixing CVE-2026-117610, CVE-2026-118370 and two lower-severity libexpat CVEs.
- [FEATURE] `core`: plugins can run code at the TLS ClientHello of every service through the new `ssl_client_hello` phase (`PLUGINS_ORDER_SSL_CLIENT_HELLO`).
- [FEATURE] `core`: `utils.add_ban` accepts `opts.if_absent` for insert-only bans that never replace an existing ban, locally or in Redis.
- [FEATURE] `bunkernet`: `BUNKERNET_FILTER_HEADERS` (`no`, per service) limits a report to the User-Agent, Accept, Accept-Encoding, Accept-Language, Content-Type and Content-Length request headers and blanks the values matched in request headers and cookies, also for reports queued before the upgrade. By default a report carries every request header, as before; the plugin documentation lists what each value sends.
- [FEATURE] `core`: a service can be named by an IPv4 or an IPv6 address (`SERVER_NAME=2001:db8::1`, bare, lowercase, compressed). NGINX also matches the bracketed `Host` form, and a name written another way logs a warning with its canonical spelling. (Refs #4120)
- [BUGFIX] `backup`: MySQL 8+ clients, including on Fedora, can now back up and restore MySQL and MariaDB databases without the RELOAD privilege.
- [BUGFIX] `bwcli`: use the Linux package's Python interpreter, fixing startup crashes on RHEL 9.
- [BUGFIX] `core`: stream services no longer abort NGINX init when an HTTP-only plugin (PRO included) is installed, a regression in 1.6.17.
- [BUGFIX] `core`: local ban writes and unbans are now serialized per IP, and a writer that cannot take the lock fails with `ban lock unavailable`.
- [BUGFIX] `installer`: on Debian and Ubuntu, the installer warns that the distribution PostgreSQL client cannot back up a newer server and shows the PGDG commands to install a matching one.
- [BUGFIX] `ui`: report and ban dates carry their UTC offset, so the browser no longer shifts them by the viewer's time zone. (Fixes #4118)
- [BUGFIX] `redis`: Redis Cluster commands now follow ASK and MOVED redirections during slot migrations.
- [BUGFIX] `reversescan`: scanning an IPv6 client now works, and a port that could not be tried is no longer cached as closed.
- [BUGFIX] `settings`: URL settings (`*_URLS`, Cap.js, auth request sign-in) accept bracketed IPv6 hosts such as `http://[2001:db8::1]:8080/`.
- [BUGFIX] `settings`: IP list settings accept expanded and IPv4-mapped IPv6 addresses and refuse zone identifiers (`fe80::1%eth0`).
- [BUGFIX] `core`: the reverse DNS name of an IPv6 address with an embedded IPv4 part is now valid and no longer corrupts the next lookups.
- [BUGFIX] `core`, `api`, `ui`: IPv6 values of `API_LISTEN_IP`, `API_LISTEN_ADDR` and `UI_LISTEN_ADDR` now produce valid listeners.
- [BUGFIX] `logging`: a bracketed IPv6 syslog address such as `udp://[2001:db8::1]:514` is now used instead of being ignored.
- [BUGFIX] `ui`: the setup wizard proposes the IPv6 address of the `Host` header as the server name when opened through an IPv6 address (it was truncated), and the services page handles a service name with a colon.
- [BUGFIX] `redis`: IPv6 Redis, Sentinel and Cluster hosts, bare or bracketed, now work in the core, sessions, jobs and the API rate limiter.
- [BUGFIX] `redis`: Redis Cluster now handles IPv6 nodes in slot discovery and in ASK and MOVED redirections.
- [BUGFIX] `autoconf`: Kubernetes pods with an IPv6 address now get a valid instance DNS name.
- [BUGFIX] `core`: an IPv6-only stack now starts, as the startup config keeps `USE_IPV6`, `API_LISTEN_IP` and `DNS_RESOLVERS`.
- [BUGFIX] `api`: updating an instance with `PATCH /instances/{hostname}` now returns the instance instead of an error.
- [BUGFIX] `reversescan`: once a decision is made, the remaining port scans are cancelled instead of left running until they time out.
- [BUGFIX] `customcert`: a rejected certificate no longer removes the one being served.
- [BUGFIX] `blacklist`, `greylist`, `whitelist`: removing a feed URL now also removes its cached rows, which could bring the old entries back.
- [BUGFIX] `jobs`: a renewed API certificate is now written to the local cache too, not only to the database.
- [BUGFIX] `backup`, `bunkernet`, `db`: a failed database dump, report cache write or job history cleanup now fails the job instead of counting as a success, and a negative `DATABASE_MAX_JOBS_RUNS` is refused instead of deleting the whole history.
- [BUGFIX] `core`: the internal API answers 400 instead of an error when a ban request body is not a JSON object.
- [BUGFIX] `core`: in multisite mode, `utils.has_not_variable` (used by external plugins) now compares each service with the value asked for.
- [BUGFIX] `metrics`: the requests query refuses a negative or fractional page start, an invalid page length and an unknown sort direction.
- [BUGFIX] `bunkernet`: the OS version id and codename are now read from `/etc/os-release`, and the README lists the instance details sent with each request.
- [BUGFIX] `crowdsec`: a path below a `CROWDSEC_EXCLUDE_LOCATION` location is now excluded too, not only the exact location.
- [BUGFIX] `crowdsec`: a captcha asked by AppSec alone can now be solved instead of being shown again.
- [BUGFIX] `crowdsec`: a CrowdSec decision on an IPv6 address written with an IPv4 tail is no longer applied to that IPv4 address.
- [BUGFIX] `ui`: the "More than 30 days" filter of the bans page now counts the permanent bans it shows.
- [BUGFIX] `ui`: sorting bans by time left now follows their remaining time, with permanent bans last.
- [BUGFIX] `redis`: with Redis Cluster, a ban held only in Redis stays enforced while a slot is resharded instead of failing open on `TRYAGAIN`, and other multi-key calls retry briefly.
- [BUGFIX] `letsencrypt`: the stale account recovery also recognizes the standard `accountDoesNotExist` rejection, so it works with any RFC 8555 certificate authority, not only Let's Encrypt.
- [BUGFIX] `cors`: with a regex `CORS_ALLOW_ORIGIN`, no longer send `Access-Control-Allow-Origin` for an origin the pattern does not match (it was echoed on served responses when `CORS_DENY_REQUEST=no`).
- [BUGFIX] `ui`: a refused two-factor enrolment code or password now shows the same secret and QR code again, so the code you already scanned can be retried instead of ending in "The totp token is invalid."
- [BUGFIX] `modsecurity`: a service named by an IP address no longer scores CRS rule 920350 for requests whose `Host` is one of its own addresses; any other numeric `Host` is still scored.
- [BUGFIX] `reverseproxy`: a stream service named by an IPv6 address now reaches its upstream instead of dropping the connection with `invalid port in upstream`.
- [BUGFIX] `letsencrypt`: an IPv6 server name is skipped with a message that says IPv6 certificates are not supported yet.
- [BUGFIX] `ui`: when the table toolbar wraps, the search box, auto refresh and filter buttons now fill the second row and end on the table's right edge. (Refs #3969)
- [BUGFIX] `ui`: the Web UI diagnostics card on the support page keeps its help text inside the card, and the configuration card's controls wrap on narrow screens.
- [BUGFIX] `db`: deleting a PRO plugin now flags the PRO plugins change, so the UI and scheduler reload it.
- [BUGFIX] `db`: a read-only database error or the read-only fallback no longer hangs the caller forever.
- [BUGFIX] `db`: removing a setting from a plugin also removes its stored values on SQLite.
- [BUGFIX] `ui`: creating a user with two or more roles no longer fails on PostgreSQL, MariaDB and MySQL, and an unknown role leaves no half-created user.
- [BUGFIX] `db`: the `MODSECURITY_CRS_PLUGIN_URLS` to `MODSECURITY_CRS_PLUGINS` rename keeps the stored values on PostgreSQL, MariaDB and MySQL.
- [BUGFIX] `scheduler`: a reload the instance has not confirmed (busy, unreachable or rejected after the config test) stays pending and is retried instead of being logged as applied (Refs #4086)
- [BUGFIX] `limit`: a fast Cap.js antibot solve is no longer answered 429 by the default request limit (the widget frame now has its own counter).
- [BUGFIX] `letsencrypt`: with `LETS_ENCRYPT_CONCURRENT_REQUESTS=yes`, a failed up-front account registration now runs that run's orders one by one instead of letting each parallel order register its own account.
- [MISC] `release`: the floating `dev` and `testing` Linux packages and the `testing` GitHub release are no longer published, so package repositories stop offering a phantom upgrade; the installer refuses `--version dev` and `--version testing`.
- [DOCS] `antibot`, `country`: the help and docs of `ANTIBOT_IGNORE_URI` and `COUNTRY_IGNORE_URI` now say patterns match the normalized path, alone or followed by `?` and the query string.
- [DOCS] `core`: the IPv6 section drops the experimental label for what is tested, fixes the `USE_IPV6` example and the Docker prerequisites, and adds IPv6-only settings and limits.
- [DOCS] The README has a cleaner layout: grouped badges and links, a logo that suits dark mode, uniform headings, and long reference sections folded.
- [DOCS] The README, docs and web UI explain how to start the PRO free trial: keep the "Free 30 Days Trial" payment method at checkout.
- [DEPS] Updated resty-redis-cluster version to v1.7.0
- [DEPS] Updated the web UI libraries: i18next to v26.5.11, i18next-http-backend to v4.0.6, i18next-browser-languagedetector to v8.2.3, ipaddr.js to v2.5.0 and Ace to v1.45.2

## v1.6.18~rc2 - 2026/10/30

- [FEATURE] `tests`: a pytest unit test suite in `tests/unit/`, run in CI by `.github/workflows/unit-tests.yml`, with per-component coverage floors.
- [FEATURE] `release`: images and Linux packages now come with signed build provenance, and the upgrading guide shows how to verify a release.
- [BREAKING] `reverseproxy`: stream upstream TLS settings (`REVERSE_PROXY_SSL_VERIFY=yes`, protocols, ciphers, cached client certificate) now turn on TLS to the backend instead of being ignored. Clear them for a plaintext backend.
- [BREAKING] `core`: setting regexes are stricter: list values glued without a separator (`404500`) and all-space values are refused. `AUTH_BASIC_USER` is wider and takes any value without `:`.
- [BREAKING] `core`: the Lua API disk fallback needs an explicit `API_TOKEN` line in `variables.env`; a file without one is refused.
- [SECURITY] `antibot`, `country`: `ANTIBOT_IGNORE_URI` and `COUNTRY_IGNORE_URI` now match the normalized request path (alone, or joined with the query string) and no longer the raw path, so a client can no longer skip the check on a protected location with a path NGINX still routes there (`//x`, `/%78`, `/./x`) when the pattern is a negative lookahead such as `^/(?!search)`.
- [SECURITY] `core`: archives over the extraction size or member limits are refused, so a hostile download source can no longer fill the scheduler disk.
- [SECURITY] `jobs`: an empty JSON selector term in a list download is rejected instead of widening the IP trust lists.
- [BUGFIX] `all-in-one`: NGINX and service log lines reach the container logs promptly.
- [BUGFIX] `antibot`: the Cap.js frame loads `hashwx.wasm` from the Cap.js server, so a strict CSP no longer blocks it (needs Cap.js widget 0.1.58 or later). (Fixes #4119)
- [BUGFIX] `api`: cache files of a folder (Let's Encrypt `etc.tgz`) download again, and YAML files with lowercase setting names load.
- [BUGFIX] `api`: a malformed stored bcrypt credential is refused instead of raising an authentication error.
- [BUGFIX] `api`: rate limiting falls back to in-memory counters when Redis is unreachable or rejects the credentials, instead of answering 500
- [BUGFIX] `autoconf`: the Kubernetes controller retries a configuration deferred while the scheduler was busy, so a new Ingress deploys without waiting for the next event. (Fixes #4107)
- [BUGFIX] `autoconf`: the same services, instances or configs in another order, or an apply that changes nothing, no longer re-run the scheduler jobs on every poll.
- [BUGFIX] `autoconf`: an Ingress naming a port on a Service without ports no longer blocks every apply, and the fallback to port 80 is logged.
- [BUGFIX] `autoconf`: the Swarm controller keeps each instance id once instead of growing its list on every poll.
- [BUGFIX] `backup`: the database lock is taken even when the scheduler cannot write the lock file.
- [BUGFIX] `badbehavior`: banning or unbanning an IP now clears its counter, so a single new offence no longer re-bans it (Fixes #3818)
- [BUGFIX] `bunkernet`: served challenges, captchas and redirects are no longer reported as attacks.
- [BUGFIX] `core`: setting regexes are anchored and no longer backtrack exponentially on a short malformed value, and duration settings refuse non-ASCII digits.
- [BUGFIX] `core`: stream listeners shared by several services emit `reuseport` once, and empty ports and directive arguments are omitted.
- [BUGFIX] `core`: `variables.env` is replaced atomically, so a concurrent reader never sees a truncated file.
- [BUGFIX] `core`: the Lua API recovers its credentials from disk when the internal store is unavailable, and refuses requests when the token state is unknown.
- [BUGFIX] `core`: a DNS resolver outage is no longer cached as an empty answer for an hour, so lookups retry once the resolver is back.
- [BUGFIX] `core`: a reload waiting for the new workers no longer risks spinning on a zero-millisecond sleep near its deadline while it holds the swap lock.
- [BUGFIX] `cors`: `Access-Control-Allow-Credentials` is sent on real responses as well as preflights, and removed even when sent by an upstream for disallowed origins or wildcard `Access-Control-Allow-Origin`.
- [BUGFIX] `cors`: with `USE_CORS=yes`, a preflight request is no longer refused with a 405 when `ALLOWED_METHODS` does not list `OPTIONS`.
- [BUGFIX] `db`: pruning job runs no longer fails with a conflict on MariaDB when a run is inserted meanwhile.
- [BUGFIX] `db`: saving multisite global settings no longer leaves a database session idle in a transaction.
- [BUGFIX] `db`: refused or failed custom config saves are reported, incompatible-method edits are warned about, and templates resolve only from `USE_TEMPLATE`.
- [BUGFIX] `db`: a removed job no longer leaves its cache and run history behind.
- [BUGFIX] `db`: plugin updates no longer rewrite same-numbered steps of other templates, and drop removed steps, settings, custom configs and select options.
- [BUGFIX] `deps`: repeated post-install hooks for lua-nginx-module and lua-resty-core no longer fail on removed test directories or reapply patches.
- [BUGFIX] `dnsbl`: the first blocked request from an IP is counted in the dashboard, and pending lookups stop once a server reports the IP.
- [BUGFIX] `dnsbl`: a resolver outage no longer caches a clean verdict for 24 hours, so later requests retry the lookup.
- [BUGFIX] `jobs`: an unreachable GitHub API skips the optional update check instead of failing the job, and malformed release entries are ignored.
- [BUGFIX] `jobs`: a job run without an explicit path infers its calling script correctly.
- [BUGFIX] `letsencrypt`: a ZeroSSL retry count or delay of `0` is kept, and domains matching a public suffix wildcard rule are rejected.
- [BUGFIX] `letsencrypt`: the UI keeps concurrent requests' temporary files, reports the original database error and sorts certificates with missing dates.
- [BUGFIX] `linux`: package upgrades make an existing database lock file readable by nginx without replacing it.
- [BUGFIX] `linux`: the config saver refuses to stamp the installed version on a database whose migration has not run, so the migration is no longer skipped.
- [BUGFIX] `metrics`: blocked-request history survives the shared memory restore after a reload, and the configured memory retry limit applies to every write.
- [BUGFIX] `modsecurity`: the global CRS mode loads the downloaded CRS plugins configured across services.
- [BUGFIX] `plugins`: group and other write bits and directory modes no longer change plugin checksums, so a restored tree is not reinstalled again and again. (Refs #4024)
- [BUGFIX] `redis`: the statistics endpoint returns an error when the key count is missing.
- [BUGFIX] `robotstxt`: a failed settings read while building the robots.txt rules is logged instead of silently ignored.
- [BUGFIX] `scheduler`: the configuration is no longer rendered, pushed and reloaded a second time after the once-jobs when none of them changed anything. (Fixes #4106)
- [BUGFIX] `scheduler`: job paths that escape the plugin jobs directory are rejected, and imported job modules are cleaned up after `sys.exit()`.
- [BUGFIX] `scheduler`: unchanged plugins are no longer reinstalled after their executable file permissions are normalized.
- [BUGFIX] `scheduler`: on first start, custom configurations (a template's included) now reach an instance discovered after they were generated before its first reload, which no longer fails on a missing ModSecurity include and blocks reloads for five minutes.
- [BUGFIX] `ssl`: certificate providers initialize without crashing when there is no service.
- [BUGFIX] `stream`: banned clients are let through in detect mode.
- [BUGFIX] `ui`: plugin action modules are loaded in isolation, so a plugin without a method can no longer run another plugin's code.
- [BUGFIX] `ui`: running jobs without a plugin no longer errors after scheduling, and missing form fields on instance, job, plugin and PRO license routes redirect with their message.
- [BUGFIX] `ui`: deleting a plugin removes its stale routing state, so its former pages return 404 instead of 500.
- [BUGFIX] `ui`: the template editor shows server messages as text, so a template id or name can no longer inject markup into the feedback banner.
- [BUGFIX] `ui`: setting inputs enforce their regex in the browser again, docs links work on pre-release builds, and 16 missing translation keys were added.
- [BUGFIX] `ui`: oversized timestamps in the Basic Authentication and Bad Behavior dashboards fall back to the numeric and text display.
- [BUGFIX] `ui`: reading user permissions releases the role-query connection even when the user has no roles.
- [BUGFIX] `ui`: the temporary "BunkerWeb UI is starting" page no longer returns a 500 while the web UI starts.
- [BUGFIX] `ui`: a raw mode save no longer posts unchanged defaults, which ModSecurity blocked with a 403 on a UI behind BunkerWeb
- [BUGFIX] `whitelist`: cached URL lists are ignored once their URL setting is removed.
- [MISC] `db`: UI, API and wizard saves now clear settings written by another of the three, which used to survive because only the saving method's own rows were cleaned.
- [MISC] `plugins`: plugins with group or other write bits, or directories that are not `0755`, get a new checksum and may be refreshed once on upgrade.
- [MISC] `tests`: add the end-to-end integration test framework (Docker, Autoconf, All-in-one, Linux, Kubernetes) and run it in CI
- [MISC] `ui`: plugin `ui/actions.py` modules no longer share one namespace, so a third-party plugin must import what it needs instead of using another plugin's functions.

## v1.6.18~rc1 - 2026/10/26

- [SECURITY] `cors`: `CORS_ALLOW_ORIGIN=self` matches the `Origin` exactly, so look-alike origins are denied when `CORS_DENY_REQUEST=yes`.
- [SECURITY] `docker`: update the Alpine `musl` and `musl-utils` packages to 1.2.6-r3, fixing CVE-2026-107891.
- [SECURITY] `docker`: update the Alpine `curl` and `libcurl` packages to 8.23.0-r0, fixing CVE-2026-92392 and 23 lower-severity curl CVEs.
- [SECURITY] `linux`: the Fedora 43 and 44 packages require NGINX 1.30.6, fixing CVE-2026-15176, CVE-2026-93479, CVE-2026-95101, CVE-2026-97629 and CVE-2026-97205.
- [SECURITY] `modsecurity`: update OWASP CRS v4 to 4.30.0, fixing GHSA-89h9-2j8h-9gp2, GHSA-qmx4-jfcv-fgww and GHSA-575j-qr6p-9763.
- [SECURITY] `ui`: the Support page export redacts `API_TOKEN`, private keys and header credentials instead of exporting them in clear.
- [FEATURE] `cli`: `bwcli support` exports a support bundle with secrets redacted and IPs and domains anonymized.
- [FEATURE] `crowdsec`: `CROWDSEC_CACHE_SIZE` (`100m`) and `CROWDSEC_METADATA_CACHE_SIZE` (`5m`) size the decision and metadata caches.
- [FEATURE] `installer`: the easy install script sends its downloads through `HTTP_PROXY`/`HTTPS_PROXY` and honours `NO_PROXY`. (Fixes #4040)
- [FEATURE] `ui`: the NGINX failover banner links to the Logs page, with `error.log` selected when it is available. (Fixes #4028)
- [BUGFIX] `antibot`: a failed challenge keeps its destination, and its query when the session survives. Thanks to @Explotacionweb for the fix.
- [BUGFIX] `antibot`: a destination that is an alias of the challenge URL is rejected, so it can no longer loop back to the challenge.
- [BUGFIX] `api`: the OpenAPI schema (`/openapi.json`) loads again instead of returning 500, and a config upload without `type` is rejected.
- [BUGFIX] `backup`: a restore refuses a backup from another database engine, or a damaged one, before dropping tables.
- [BUGFIX] `badbehavior`: a ban stores its evidence once, so reports stay small; the Reports page loads the events on demand.
- [BUGFIX] `core`: a reload whose initialization is rejected is reported as failed and retried, instead of as applied.
- [BUGFIX] `core`: a kept configuration (`KEEP_CONFIG_ON_RESTART=yes`) that fails to start falls back to the loading page instead of exiting.
- [BUGFIX] `crowdsec`: a reload in stream mode no longer leaves an orphaned decision set that fills the cache and stops new bans.
- [BUGFIX] `crowdsec`: in stream mode, known bans stay enforced through Local API outages, reloads and restarts (see the plugin README).
- [BUGFIX] `db`: upgrades on MariaDB or MySQL no longer crash when the `method` columns are `VARCHAR` instead of `ENUM`. (Fixes #4095)
- [BUGFIX] `limit`: connection limits honour `SECURITY_MODE=detect`.
- [BUGFIX] `metrics`: URLs stored in new reports are cut at 512 bytes.
- [BUGFIX] `redis`: the Web UI and CLI send the Sentinel credentials and TLS settings to the Sentinel nodes. (Fixes #4093)
- [BUGFIX] `scheduler`: startup stops when the database cannot be stamped for its migration, instead of running on an unmigrated database.
- [BUGFIX] `scheduler`: new plugins and custom configs no longer load against the previous configuration while a generation is retried.
- [BUGFIX] `ui`: the dashboard's blocking chart, map and top IPs count blocks of any status and skip detect-mode events. Thanks to @MageInt for the fix.
- [BUGFIX] `ui`: saving global or service settings with a rejected value no longer resets the stored value to its default or reports success.
- [BUGFIX] `ui`: the Logs page search box stays visible below the toolbar when the log is scrolled. (Fixes #4027)
- [BUGFIX] `ui`: table column preferences survive column changes between releases, and the Reports Date toggle is saved.
- [DOCS] `errors`: how to keep upstream API error bodies for one service or location.
- [DOCS] `greylist`: the criteria combine with OR, with an example.
- [DEPS] Updated Brotli to v1.2.1
- [DEPS] Updated lua-resty-dns to v0.24
- [DEPS] Updated headers-more-nginx-module to v0.41
- [DEPS] Updated lua-cjson to v2.1.0.20
- [DEPS] Updated lua-resty-redis to v0.34
- [DEPS] Updated LuaJIT to v2.1-20261023
- [DEPS] Updated DOMPurify to v3.4.17
- [DEPS] Updated Go to v1.26.10 for the all-in-one CrowdSec build
- [DEPS] Updated libinjection to v4.0.1

## v1.6.17 - 2026/10/21

- [FEATURE] `headers`: the default `PERMISSIONS_POLICY` also denies `unbounded-element`.
- [BUGFIX] `autoconf`: quiet Kubernetes watches reconnect without restarting the controller, while repeated short closures still fail health checks. (Fixes #4064)
- [BUGFIX] `badbehavior`: a ban keeps only its newest events as evidence, at most `BAD_BEHAVIOR_REPORT_MAX_EVENTS` (default `100`, never more than the threshold), with URLs and methods cut at `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` (default `512` bytes), so the report written for every request rejected during the ban no longer fills Redis. The Reports page shows the real request count.
- [BUGFIX] `core`: the local cache's IPC events expire after 5 minutes, and a worker that falls behind skips the events evicted from a full `CACHESTORE_IPC_MEMORY_SIZE` zone instead of waiting 0.3 s on each one (`could not poll ipc events: timeout`), then clears its local cache so it never serves a value whose invalidation it missed.
- [BUGFIX] `db`: SQLAlchemy loggers follow `DATABASE_LOG_LEVEL` again, so the scheduler, API and UI no longer flood their logs with lazy-loading clauses at INFO.
- [UI] `Web UI`: clarify applying changed global settings to all services and confirm service overrides before saving.
- [DOCS] Pin llms.txt and llms-full.txt links to their docs version, publish per-plugin settings JSON and register read-only WebMCP tools on docs pages.
- [DEPS] Updated LuaJIT version to v2.1-20261021

## v1.6.17~rc2 - 2026/10/16

- [FEATURE] `db`: `DATABASE_CONNECT_TIMEOUT` (default `10s`) and `DATABASE_READ_TIMEOUT` (default `5m`) bound MySQL and MariaDB calls, and PostgreSQL gets the connect timeout and TCP keepalives but no query deadline, so a database that vanishes without a reset no longer blocks the scheduler, UI or API forever.
- [BUGFIX] `all-in-one`: a reload signal (`docker kill -s HUP`) waits for a configuration install in progress before it restarts the services, instead of starting them on a half-written configuration.
- [BUGFIX] `autoconf`: Kubernetes API calls time out and use TCP keepalives, and a controller stalled on its internal lock marks itself unhealthy, so a configured liveness probe restarts it instead of leaving it frozen on a dead API connection.
- [BUGFIX] `autoconf`: in Gateway API mode, the status of the GatewayClass, Gateways and routes that BunkerWeb owns is written (`Accepted`, `Programmed`, listeners, route parents), so `kubectl wait` and Argo CD health checks complete. This needs `get`, `list` and `watch` on `gatewayclasses` and `patch` on the `status` of the Gateway API kinds; resources of other controllers are left alone. (Fixes #4058)
- [BUGFIX] `backup`: the pre-upgrade backup no longer fails on leftover `test_*` write-check tables, and a slow but successful dump is no longer reported as a timeout.
- [BUGFIX] `bans`: the ban check at the TLS ClientHello uses the same address as nginx for IPv4-mapped IPv6 clients and for IPv6 addresses ending in an IPv4 tail.
- [BUGFIX] `core`: a URI `rewrite` in a custom config no longer skips the access checks (bans, lists, rate limit, antibot, authentication, ModSecurity). With `ENABLE_INTERNAL=false`, CrowdSec still checks rewritten requests.
- [BUGFIX] `core`: on the all-in-one image and on Linux, the generator renders aside and installs under a lock, and a reload or a configuration push waits for it and for any reload in flight, so a reload no longer loads a half-written `/etc/nginx` and leaves BunkerWeb without its settings until a restart. An orphaned reload marker is cleared once its monotonic stamp shows it is more than five minutes old; a marker whose age cannot be established keeps blocking until a restart.
- [BUGFIX] `core`: a configuration generation in which any template fails to render is refused and the running configuration is kept, in every integration; fix or remove the failing template to apply changes again.
- [BUGFIX] `core`: a reload whose initialization fails (settings that cannot be loaded, a plugin that fails to load) is rejected and the running configuration is kept, and later reloads are not blocked.
- [BUGFIX] `core`: a reload with an unreadable or invalid `plugin.json` is rejected before anything changes, so the running configuration keeps its protections, and the error names the file instead of `attempt to concatenate a nil value`. Directories without a `plugin.json` are still skipped.
- [BUGFIX] `core`: an interrupted configuration install (container kill, out of memory) is no longer kept on restart with `KEEP_CONFIG_ON_RESTART=yes`: the next start renders the temporary configuration instead of serving a mix of two generations. This covers the generator and the configuration push to an instance.
- [BUGFIX] `core`: the `bunkerweb` container exits with an error when its first configuration cannot be generated, instead of starting nginx without one.
- [BUGFIX] `core`: the whitelist, blacklist, greylist and antibot checks skip the reverse DNS lookup when no rDNS entry is configured. (Fixes #4057)
- [BUGFIX] `metrics`: a retried report push scans only the newest reports, so a large Redis list no longer pins Redis at 100% CPU.
- [BUGFIX] `misc`: the default server certificate and key are saved to the database together, and an instance starting with a missing or mismatched pair replaces it with a temporary one until the scheduler pushes the real pair, instead of crash-looping. (Refs #4031)
- [BUGFIX] `modsecurity`: multipart strict-validation and `filename*` denials (HTTP 400) are reported, and the matched request data stored per report is bounded. (Fixes #4012)
- [BUGFIX] `scheduler`: a configuration that fails to generate is no longer reported as applied: the previous configuration keeps serving, the failure is shown, and the generation is retried after 30 s, 1 m, 2 m, then every 5 minutes.
- [BUGFIX] `ui`: a `before_request` plugin hook that raises, or whose plugin hooks fail to load, answers 500 on every page instead of serving the request without its check. Static files stay served.
- [BUGFIX] `ui`: the bulk delete and convert of configs works for file-managed configs whose names contain a dot.
- [BUGFIX] `ui`: the Reports and Bans filters match values containing `&`, `<`, `>`, quotes, `,` or `;`. (Refs #4013)
- [BUGFIX] `ui`: DataTables sort buttons are named after the header text, not its HTML.
- [BUGFIX] `ui`: the jobs page finishes loading again, its filter panes broke when the reload and async columns became sortable by value.
- [MISC] `templates`: the `low` template sets `CROSS_ORIGIN_EMBEDDER_POLICY` to `unsafe-none`.
- [DOCS] `kubernetes`: the quickstart reads the LoadBalancer address from the `mybw-bunkerweb-external` Service.
- [DOCS] `realip`: with `REAL_IP_RECURSIVE`, the rightmost address not in the trusted list is the client, and the PROXY protocol example sets `REAL_IP_HEADER=proxy_protocol`.

## v1.6.17~rc1 - 2026/10/15

- [DEPS] `bunkerweb`: update NGINX to 1.30.6 (CVE-2026-15176, CVE-2026-93479, CVE-2026-95101, CVE-2026-97629, CVE-2026-97205). Fedora 43 and 44 have no 1.30.6 package yet, so their BunkerWeb packages keep building their modules against 1.30.5 and stay exposed until Fedora ships 1.30.6.
- [DEPS] Updated LuaJIT version to v2.1-20261015

## v1.6.16 - 2026/10/13

- [FEATURE] `BANS_TLS_DROP_REASONS` also drops banned clients at the TLS ClientHello behind PROXY protocol when real IP uses `proxy_protocol`, trusting the PROXY address only from proxies listed in `REAL_IP_FROM`.
- [BUGFIX] `misc`: the default server certificate and key are regenerated together when they no longer match, instead of failing every reload. (Fixes #4031)
- [BUGFIX] `pro`: plugin files drop group and other write before their checksum is stored, so a restore under a group-writable umask no longer reinstalls every PRO plugin on each check. (Fixes #4024)
- [BUGFIX] `ui`: the Jobs page sorts the RELOAD and ASYNC columns by value. (Fixes #4023)
- [BUGFIX] `ui`: setting help tooltips are wider and wrap long words, so long help text is no longer cut off. (Fixes #4026)
- [BUGFIX] `ui`: with `USE_MODSECURITY_GLOBAL_CRS=yes`, the Web UI ModSecurity exclusions cover every name in the UI service's `SERVER_NAME`, not only the first.
- [MISC] `headers`: the default `PERMISSIONS_POLICY` drops `shared-storage` and `shared-storage-select-url`, which Chromium removed.
- [DEPS] Patch lua-nginx-module and lua-resty-core to expose the PROXY protocol client address during the TLS handshake (`ngx.ssl.proxy_protocol_addr()`).

## v1.6.16~rc4 - 2026/10/06

- [FEATURE] `BANS_TLS_DROP_REASONS` closes the TLS handshake of banned IPs for the listed ban reasons instead of serving the 403 page.
- [FEATURE] `crowdsec`: `CROWDSEC_BAN_REFRESH` turns CrowdSec blocks into short, renewed bans listed on the Bans page and removed with their decisions on Unban.
- [FEATURE] `ui`: an admin-only Web UI Diagnostics bundle on the Support page; `/support/logs` also anonymizes IPv6 addresses and credentials.
- [SECURITY] `ui`: the Support page configuration export masks password settings and the database password by default; only an admin can export clear values.
- [BUGFIX] `antibot`: the JavaScript challenge no longer fails on every attempt and loops until the client is rate limited.
- [BUGFIX] `api`: each request counts once against the rate limit; the cost grew with every request, so every client got 429 after about `API_RATE_LIMIT` requests since the API started. The rate-limit Redis password is no longer logged.
- [BUGFIX] `api`: `POST /instances/{hostname}/reload` retries a busy instance instead of answering 502.
- [BUGFIX] `crowdsec`: serving a captcha no longer fails with `attempt to concatenate a nil value`.
- [BUGFIX] `jobs`: the update check stays on the installed release line; a newer line such as 1.7 only logs a link to the upgrade guide.
- [BUGFIX] `letsencrypt`: the certbot hooks log the instance API's HTTP status and reply instead of `KeyError: 'status'`.
- [BUGFIX] `letsencrypt`: the certbot deploy hook retries a busy instance instead of failing the reload after a renewal.
- [BUGFIX] `scheduler`: the config saver and generator run with the scheduler's own Python, so RHEL 9 installs no longer run them under Python 3.9 and fail.
- [BUGFIX] `scheduler`: a read-only database with pending plugin changes no longer crash-loops the scheduler.
- [BUGFIX] `ui`: an updated plugin replaces its page, routes and templates instead of leaving the old ones served.
- [BUGFIX] `ui`: the language selector flag changes with the language. (Fixes #4002)
- [BUGFIX] `ui`: the Unban button tooltip shows the IP address instead of `{{ip}}`. (Fixes #4001)
- [BUGFIX] `ui`: the Bans page offers Investigate only for CrowdSec bans. (Refs #4000)
- [BUGFIX] `ui`: server-rendered labels match the English translation, so text no longer changes case while the page loads. (Refs #3963)
- [BUGFIX] `ui`: updated external plugin pages load after a scheduler restart instead of the old ones.
- [BUGFIX] `ui`: a logout sent while Redis is unreachable revokes the session, so the old cookie stays refused once Redis is back.
- [BUGFIX] `ui`: the Templates delete confirmation names templates instead of instances.
- [BUGFIX] `ui`: the setup wizard's Public Suffix switch says what it does: enabled skips the check.
- [BUGFIX] `ui`: custom configs named with a leading or trailing `_` or with non-ASCII letters open and rename again instead of failing with "does not exist".
- [DOCKER] Final releases also publish a floating `1.6` image tag that follows the newest 1.6.x.
- [MISC] `install-bunkerweb.sh` pulls the `1.6` Docker tag by default, so an install stays on 1.6.x once a newer line ships.
- [DOCS] Links in the documentation, installer, service files and examples point to the 1.6 docs instead of `latest`.
- [DOCS] `letsencrypt`: `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` is documented: `yes` skips the public suffix check, `no` refuses matching domains.

## v1.6.16~rc3 - 2026/10/02

- [SECURITY] A restart with `KEEP_CONFIG_ON_RESTART=yes` keeps every access control enforced instead of disabling most of them until the next config push.
- [FEATURE] `headers`: the default `PERMISSIONS_POLICY` also denies `publickey-credentials-remote-client-data-json`.
- [FEATURE] `letsencrypt`: certificates for public IPv4 addresses in `SERVER_NAME`, with the `shortlived` profile and the `http` challenge. (Fixes #3628)
- [FEATURE] `realip`, `blacklist`, `whitelist`, `greylist`: IP list URLs also read JSON, JSON lines, CSV and tab-separated lists, with a `#key=value` filter.
- [FEATURE] `redis`: Redis Cluster support via the new `REDIS_CLUSTER_NODES` setting.
- [FEATURE] `scheduler`: a job can exit with code 3 to request a reload while still being reported as failed.
- [BUGFIX] `/healthz` answers `ok` during a graceful reload instead of `loading`, so readiness probes no longer fail on every reload. (Refs bunkerity/bunkerweb-helm#97)
- [BUGFIX] The loading page answers 503 with `Retry-After` instead of 200. (Fixes #3988)
- [BUGFIX] Jobs no longer load every plugin's cached files at startup, which could get the scheduler OOM-killed.
- [BUGFIX] A PRO force update no longer deletes unchanged PRO plugin pages.
- [BUGFIX] The scheduler and autoconf log a warning when two services share a server name.
- [BUGFIX] In single-site mode every `SERVER_NAME` entry is served and covered by the certificate, not only the first one.
- [BUGFIX] `autoconf`: Gateway API backends use `KUBERNETES_SERVICE_PROTOCOL` instead of the listener protocol, so an HTTPS listener no longer breaks HTTP backends. (Fixes bunkerity/bunkerweb-helm#121)
- [BUGFIX] `backup`: the built-in backup no longer fails on MySQL 26.x.
- [BUGFIX] `blacklist`: `BLACKLIST_IGNORE_USER_AGENT_URLS` entries are no longer cut at their first space, which exempted most browsers.
- [BUGFIX] `bunkernet`: the queue of unsent reports keeps the newest 10,000 instead of growing without limit.
- [BUGFIX] `db`: large blobs are stored in chunks, so PRO plugin updates no longer need a raised `max_allowed_packet` on MariaDB/MySQL. (Fixes #3965)
- [BUGFIX] `errors`: a custom error page is served to blocked POST and PUT requests instead of a 405.
- [BUGFIX] `grpc`, `reverseproxy`: new or rotated upstream CA, CRL or client certificate files are applied even when another service's files fail.
- [BUGFIX] `headers`: cookie flags such as `SameSite=Lax` are no longer randomly missing from `Set-Cookie`.
- [BUGFIX] `headers`: `COOKIE_FLAGS` refuses `Expires`, `Domain`, `Path` and entries without a flag, which used to fail the reload and keep the old configuration.
- [BUGFIX] `letsencrypt`: renewed certificates reach the instances right after the renewal instead of at the next reload.
- [BUGFIX] `letsencrypt`: adding names to a certificate expands it instead of deleting it first, so a failing new name keeps the current one.
- [BUGFIX] `metrics`: instances sharing one Redis no longer overwrite each other's metrics; give each instance a distinct hostname.
- [BUGFIX] `misc`: the default server serves its placeholder page only on `/` and answers 404 elsewhere instead of 200. (Fixes #3992)
- [BUGFIX] `ui`, `api`: editing a service no longer deletes another one sharing a server name; shared server names are refused.
- [BUGFIX] `ui`: creating or deleting a service no longer rewrites the other services' settings. (Fixes #3986)
- [BUGFIX] `ui`: renaming a service no longer drops the settings of services whose name starts with the old one.
- [BUGFIX] `ui`: after saving a setting, the page shows the new value instead of the old one until a refresh. (Fixes #3991)
- [BUGFIX] `ui`: logins no longer fail with "The CSRF session token is missing" on a fresh worker or with mixed proxied and direct access.
- [BUGFIX] `ui`: for signed-in users, a form field over 500 kB, such as a large Easy Resolve request, no longer fails with 413.
- [BUGFIX] `ui`: the Web UI of the all-in-one image starts again instead of failing with `No module named '_zstd'`.
- [BUGFIX] `ui`: the "More info" link of core and PRO plugins opens their section of the Features page. (Fixes #3990)
- [BUGFIX] `ui`: country flags load again on the reports, bans and plugin pages.
- [BUGFIX] `ui`: raw translation keys no longer flash on page load. (Fixes #3963)
- [BUGFIX] `ui`: wrapped table toolbars keep their controls aligned. (Fixes #3969)
- [BUGFIX] `ui`: plugins without a page (e.g. PRO Maintenance) no longer ask to restart the Web UI.
- [BUGFIX] `ui`: the Global config breadcrumb and the service conversion and cache deletion modals are translated.
- [BUGFIX] `ui`: the active PRO plugin entry in the dark-mode menu is readable again.
- [BUGFIX] `ui`: the bans table header and country tooltips now show.
- [BUGFIX] `ui`: the RAW editor's draft help is translated in every language.
- [BUGFIX] `ui`: PRO and external plugin pages no longer stay outdated when two plugin updates land a few seconds apart.
- [PERF] `ui`: the reports table no longer rebuilds every tooltip on each draw, which also stops its memory growth.
- [PERF] `ui`: restoring saved hidden columns measures the table once instead of once per column.
- [DEPS] `modsecurity`: libmodsecurity v3.0.17 (security fixes); custom rules selecting `MULTIPART_FILENAME` by file name must use the field name.
- [DEPS] Update libmaxminddb to v1.14.1.
- [DEPS] Added resty-redis-cluster v1.6.1 (Kong) for Redis Cluster support.
- [CONTRIBUTION] Thank you [MageInt](https://github.com/MageInt) for syncing metrics to Redis incrementally. (#3972)
- [CONTRIBUTION] Thank you [rayshoo](https://github.com/rayshoo) for adding `SameSite=None` to `COOKIE_FLAGS`. (#3066)

## v1.6.16~rc2 - 2026/09/25

- [BREAKING] `METRICS_REDIS_TTL` now takes time units: `m` means minutes, not millions. Values stored in the database are migrated; values set through the environment are not.
- [FEATURE] `antibot`: `ANTIBOT_JAVASCRIPT_DIFFICULTY` (16 to 28 bits) raises the JavaScript challenge cost. Regenerate custom JavaScript pages first.
- [FEATURE] `antibot`: redesigned challenge pages that follow browser preferences (theme, reduced motion, contrast, text size), with a discreet reload link.
- [BUGFIX] `db`: on SQLite, settings written in the same save as a service rename or removal are no longer deleted by reused row ids, which could leave a renamed service without any settings and make the reload fall back to failover.
- [BUGFIX] `ui`: renaming a service moves its settings, custom configs and job cache in one transaction, in every editor mode, instead of deleting and recreating the service, which dropped its per-service certificates and job cache.
- [BUGFIX] `metrics`: a counter whose Redis value cannot be parsed is now discarded and rewritten with the live count instead of being retried forever, ending the `Invalid Redis metric counter` error logged every 5s on instances upgraded from 1.6.13 or older, where that counter also stopped reaching Redis entirely.
- [BUGFIX] `metrics`: rebuilding the request filters and trimming the stored reports now read the list in slices, instead of decoding it whole inside Redis, where the script memory counts against `maxmemory` and made an `allkeys-lru` Redis evict the reports themselves, typically on the first start after upgrading from 1.6.14.
- [BUGFIX] `antibot`: no more `can't get session data` error when an earlier plugin already handled the challenge request.
- [BUGFIX] `ui`: no startup crash while the database is still migrating (`no such column: bw_global_values.is_draft`).
- [BUGFIX] A service without its own `SERVER_NAME` is named by its id instead of inheriting the global value, empty on Linux, which rendered `server_name ;`, failed every reload and got the service deleted or renamed by the next Web UI save. An empty `SERVER_NAME` is now refused for a service, still allowed globally.
- [BUGFIX] `letsencrypt`: a passed-through ACME challenge keeps the client `Host` instead of a fixed `REVERSE_PROXY_CUSTOM_HOST`. (Fixes #3957)
- [BUGFIX] `whitelist`, `greylist`, `antibot`, `blacklist`: rDNS rules now confirm IPv6 clients instead of treating them as spoofing their reverse DNS. (Fixes #3966)
- [BUGFIX] `ui`: deleting a custom config with a digit-only name no longer deletes other configs of that service and type on MariaDB.
- [BUGFIX] `ui`: row actions on the jobs, plugins, templates, services and bans pages keep digit-only ids as text.
- [BUGFIX] `autoconf`: with `KUBERNETES_SKIP_FOREIGN_CLASSES=yes`, the Kubernetes controller ignores Ingresses and Gateways whose class belongs to another controller.
- [UI] Responses are compressed (brotli/gzip) and static assets carry a versioned, long-lived cache header, so the Web UI stays fast when reached directly; the API gains gzip.
- [MISC] Duration settings accept nginx-style time suffixes (ms, s, m, h, d, w, M, y): antibot, badbehavior, sessions, cors, reversescan, redis, metrics, crowdsec, db, letsencrypt, selfsigned and the scheduler timeouts. A bare number keeps its previous unit.
- [CONTRIBUTION] Thank you [Ayushsinha322](https://github.com/Ayushsinha322) for anchoring the `BROTLI_MIN_LENGTH` regex so trailing garbage is rejected. (#3959)

## v1.6.16~rc1 - 2026/09/21

- [BUGFIX] `grpc`, `reverseproxy`: gRPC and the reverse proxy on the same service no longer fail the NGINX configuration check. (Fixes #3950)

## v1.6.15 - 2026/09/21

- [SECURITY] `jobs`: a folder cache or Let's Encrypt import is now verified link by link on disk, so a chain of relative links can no longer point outside the cache directory; an archive that fails the check is refused and the previous files are kept. (Fixes #3930)
- [SECURITY] `api`: moving a custom config with `PATCH /configs` needs `config_update` on the destination service; a body without `service` keeps the current one, not global.
- [SECURITY] `api`, `ui`: a cache delete marks a plugin changed only when one of its rows was really deleted; `cache_delete` can no longer run another plugin's jobs.
- [SECURITY] `kubernetes`: the example manifests now wire `API_TOKEN` from a Secret and ship a `NetworkPolicy` admitting port 5000 only from the scheduler and the Web UI.
- [SECURITY] `reverseproxy`, `grpc`: setting values rendered into an NGINX directive now reject the characters that terminate or escape it, so an upstream, header or include value can no longer inject configuration. Shipped defaults are unaffected; a value containing a semicolon, a hash, braces, quotes or a backslash is refused on save.
- [FEATURE] `grpc`: the plugin now matches the reverse proxy's configurability, adding client response headers, pass and ignore headers, underscores in headers, buffer and body size limits, `auth_request` and upstream TLS verification. See the plugin README for the full list.
- [FEATURE] `reverseproxy`, `grpc`: present a client certificate to the upstream for mutual TLS, and set the upstream CRL, TLS protocols and ciphers. The scheduler validates the material and distributes it to the instances.
- [BUGFIX] `reverseproxy`: custom upstream request headers replace same-name generated defaults instead of being sent alongside them. Header names are matched case-insensitively. (Fixes #3936)
- [BUGFIX] `api`: `PATCH /services/{service}` renames a service and saves its settings in one transaction; a failed request leaves the old service untouched. Unknown or global-only variables are refused with a 422.
- [BUGFIX] `ui`: the reports table shows the CrowdSec investigation button only on CrowdSec reports, as a CrowdSec-branded icon next to the ban button it used to override in the Actions column.
- [BUGFIX] `grpc`: custom upstream request headers replace same-name generated defaults instead of being sent alongside them, and `X-Forwarded-Protocol` is sent like the reverse proxy already does.
- [BUGFIX] `reverseproxy`, `grpc`: the trusted-cert job validates every certificate in a CA bundle instead of only the first, keeps the cached material when a run fails transiently instead of purging it and silently disabling upstream verification, and asks for a reload when it removes one.
- [LINUX] `fedora`: Fedora 43 packages now build against NGINX 1.30.5, dropping the 1.30.4 exception.

## v1.6.15~rc3 - 2026/09/17

- [SECURITY] `ui`: escape and sanitise user data in flash messages, settings editors and session details, closing a script injection through service and config names.
- [SECURITY] `jobs`: verify the ASN and country MMDB downloads against the checksum DB-IP publishes, over a host and size bounded transfer, and keep the database already in place when verification fails instead of caching an unchecked file.
- [FEATURE] `installer`: Docker Full installs can optionally configure a local syslog-ng collector with persistent log storage, making BunkerWeb and component logs available in the Web UI while keeping normal Docker logs.
- [FEATURE] `ui`: add `UI_USE_REDIS=no` to take the web UI off Redis on its own, where the global `USE_REDIS` also stops sharing bans and reports between instances.
- [FEATURE] `ui`: retain individual settings as drafts in the RAW editor, with explicit activation and inherited or default effective values. (Refs #3631)
- [FEATURE] `modsecurity`: add opt-in Concurrent audit logging with instance storage validation. (Fixes #3891)
- [BUGFIX] `scheduler`: acknowledge configuration changes before rendering them, so a write that lands while the previous write's once-jobs are still running gets its own job cycle instead of being rendered without its jobs (a removed mTLS CA stayed trusted, a new CrowdSec service ran unchecked, a ModSecurity audit change could be skipped).
- [BUGFIX] `scheduler`, `ui`: validate manual plugins before database updates and preserve rejected plugin folders and stored configuration during scanning and restoration. Keep unchanged sibling plugins and log config-saver exit codes. (Refs #3303)
- [BUGFIX] `jobs`: folder caches that contain symlinks (the Let's Encrypt `live/` links) restore from the database again, while absolute or escaping links are still rejected.
- [BUGFIX] `backup`: the database lock is a real `flock` now; a second backup, restore or scheduler tick waits up to 30 s then reports busy instead of taking the lock away from a live holder.
- [BUGFIX] `database`: compute missing custom-config checksums to prevent save failures and config loss when renaming a service. (Refs #3893)
- [BUGFIX] `api`: renaming a service through `PATCH /services/{service}` moves its custom configs, per-service settings and job cache to the new name instead of dropping them as a deleted service; a service owned by the environment, autoconf or the wizard is refused there since its owner would recreate the old name.
- [BUGFIX] `autoconf`: on Kubernetes, a BunkerWeb pod that is running but not yet Ready receives its configuration, since the readiness probe waits for it; a pod being deleted is skipped.
- [BUGFIX] `letsencrypt`: with `LETS_ENCRYPT_PASSTHROUGH=yes`, a GET or HEAD of a single ACME token under `/.well-known/acme-challenge/` reaches the backend without any other check, ModSecurity, bans and antibot included. (Fixes #3927)
- [BUGFIX] `letsencrypt`: preserve the full base of explicit wildcard names and keep separate wildcard scopes aligned between certificate issuance and loading. Affected services request a new certificate after upgrading; old certificates remain on disk unless `LETS_ENCRYPT_CLEAR_OLD_CERTS=yes`. (Refs #3326)
- [BUGFIX] `letsencrypt`: correct certificate-profile validity periods and name limits in setting help and all translations, and warn before issuance when a known Let's Encrypt profile exceeds its name limit. Requests continue unchanged. (Refs #3251)
- [BUGFIX] `letsencrypt`: prevent `preferred_profile` errors in the legacy certificate-list helper. (Refs #3839)
- [BUGFIX] `modsecurity`: show request-body parser denials in Reports with their rule ID and original HTTP method, without changing enforcement or sharing them through BunkerNet. (Fixes #3905)
- [BUGFIX] `antibot`: add accessible error messages and reload controls for all external CAPTCHA providers. (Fixes #3867)
- [BUGFIX] `errors`: keep the blocking plugin reason on reports when a custom error page is configured, instead of `unknown`. (Fixes #3916)
- [BUGFIX] `bunkernet`: back off failed registration retries with an exponential delay capped at 24 hours, retaining the previous exit status while waiting. Registration still depends on the BunkerNet API; HTTP 429 and 403 remain non-fatal. (Refs #3636)
- [BUGFIX] `ui`: keep serving sessions when Redis stops answering or refuses writes after startup, instead of failing every request until the workers restart. The affected sessions fall back to a local store, per host, and return to Redis on recovery; with several UI replicas the others stop seeing a session that moved and ask for a login. A silent eviction is not covered, since Redis reports success and simply no longer holds the key.
- [BUGFIX] `ui`: a session updated or ended while Redis was unavailable is no longer replaced by the older copy Redis still held once it answers again; the local copy is read first and written back on recovery.
- [BUGFIX] `ui`: store flash messages as plain strings so the Redis session backend can serialise them; with `USE_REDIS=yes` every login answered 500.
- [BUGFIX] `ui`: a setting that was never set before can be drafted from the RAW editor.
- [BUGFIX] `ui`: the PRO page showed a raw `{{pro_services}}` placeholder in the licence limit alert.
- [BUGFIX] `ui`: stop showing HTML entities in validation errors and tooltips.
- [BUGFIX] `ui`: remove broken source-map references that could trigger bans when opening browser developer tools. (Fixes #3896)
- [BUGFIX] `ui`: avoid false success notifications after failed service saves, report background errors, and prevent a crash when adding a custom config. (Refs #3893)
- [BUGFIX] `ui`: align the CSRF token lifetime with the session lifetime, so a form left open for more than an hour no longer logs the user out with a session expired message. (Refs #2359)
- [PERFORMANCE] `errors`: reduce inline SVG whitespace without changing error-page artwork. (Refs #3892)
- [DEPS] `bunkerweb`: update NGINX to 1.30.5 (CVE-2026-90439, HTTP/3 buffer overflow). Fedora 43 has no 1.30.5 package yet, so its BunkerWeb package keeps building its modules against 1.30.4.
- [CONTRIBUTION] Thank you [Ayushsinha322](https://github.com/Ayushsinha322) for fixing Concurrent audit validation on inactive scopes. (#3907)

## v1.6.15~rc2 - 2026/09/10

- [SECURITY] `mtls`: no unverified clients before the CA bundle arrives; an invalid CA or CRL replacement keeps the last good material, a removal takes effect on reload.
- [SECURITY] `crowdsec`: SHA-256 cache namespaces, `/crowdsec/ping` asks the Local API directly, per-service captcha settings that fail closed on provider errors.
- [SECURITY] `whitelist`: `USE_WHITELIST=no` no longer lifts an active ban, and the global `WHITELIST_IP` fallback needs whitelisting on globally.
- [FEATURE] `crowdsec`: investigate IPs, inspect allowlists, and remove decisions through the Web UI and API, with richer report details and on-page allowlist guidance.
- [FEATURE] `antibot`, `blacklist`, `whitelist`, `greylist`, `dnsbl`, `country`: match on a request header, name plus an optional PCRE regex on the value, as an ignore or list criterion. The value is a shared secret: it is stored as a password setting, never logged, and never cached.
- [FEATURE] `reverseproxy`: `REVERSE_PROXY_MAX_CLIENT_SIZE` sets the body size, and the ModSecurity body limit, per URL.
- [BUGFIX] `healthcheck`: `/healthz` answers `loading` while the instance is loading or reloading instead of always `ok`, and the container healthcheck matches the status exactly.
- [BUGFIX] `api`, `ui`: settings are reported as rendered, and a service keeps its own settings under a globally selected template. (Fixes #3866)
- [BUGFIX] `linux`, `all-in-one`: log rotation runs on every pass instead of once a day, and keeps fourteen generations. (Fixes #3838)
- [BUGFIX] `kubernetes`: the example manifests point `DNS_RESOLVERS` at the `kube-dns` Service instead of one most clusters do not have. (Refs #2524)
- [BUGFIX] `cli`, `linux`: `bwcli` and the pre-upgrade backup also read `DATABASE_URI` from `scheduler.env`. (Fixes #3836)
- [BUGFIX] `installer`: a same-core Docker retag to an older pre-release is refused as a downgrade.
- [BUGFIX] `installer`: Docker upgrades verify image, health and restart stability and roll back both files on failure; `.env` is last-wins, a slow stack exits 2.
- [BUGFIX] `modsecurity`: the CRS plugin download keeps the last complete set on failure and no longer reloads an unchanged set.
- [BUGFIX] `modsecurity`: `MODSECURITY_SEC_AUDIT_LOG` must end in `.log`.
- [BUGFIX] `core`: a variables file no longer folds the next variable into the setting above it, and keeps urlsafe base64 and PEM chains whole.
- [BUGFIX] `ui`: TOTP replay counters live in the database across workers and replicas; expect one fresh code after upgrading, and a read-only database no longer locks 2FA out.
- [BUGFIX] `ui`: the "session expired" notice survives the redirect to /setup, `<html lang>` follows the language, and every locale has the full key set.
- [BUGFIX] `ui`: a theme, language or table-column change is no longer dropped when a link is followed right after it.
- [BUGFIX] `ui`: saving a custom config no longer trips the Web UI's own CRS rules when the config contains an XSS rule pattern.
- [BUGFIX] `headers`: every hardcoded Permissions-Policy copy (loading, default server, error pages, Web UI) matches the plugin default again.
- [BUGFIX] `letsencrypt`: a wildcard group mixing hostname depths is reported as misconfigured; only enabled HTTP challenges get the ACME path exception.
- [BUGFIX] `core`: Lua `has_variable` falls back to the global value, and evicting an unexpired shared dict entry is logged with the setting to raise.
- [BUGFIX] `core`: a cache event lost to a full shared dict no longer makes every following request wait for it, which cost 0.3 s per request until the instance restarted.
- [BUGFIX] `metrics`: request facets are rebuilt once across workers and instances, and the reports page keeps its precomputed filter counts.
- [BUGFIX] `metrics`: dashboard IP counts respect the selected window, and cold counters keep their stored baseline when the worker cache is full.
- [BUGFIX] `metrics`: an instance refills the Redis reports list after it is evicted or deleted, `METRICS_REDIS_TTL=0` strips the expiry already set on those keys, and a failed TTL refresh is logged.
- [BUGFIX] `ui`: `METRICS_MAX_BLOCKED_REQUESTS_REDIS=0` keeps the reports out of Redis instead of hiding them; the reports page, the dashboard and the metrics endpoint read them from the instances.
- [BUGFIX] `redis`: a pooled connection no longer re-authenticates and re-selects the database on every use, and the ban check asks Redis for both keys at once, so a request on default settings costs two round trips instead of seven; a ban already cached on the instance is now enforced while Redis is unreachable.
- [BUGFIX] `redis`: `REDIS_KEEPALIVE_POOL` defaults to 64 per NGINX worker; size `maxclients` from `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x instances`.
- [BUGFIX] `ui`, `cli`: `REDIS_SSL_VERIFY` is honored by the Web UI and `bwcli`, so a TLS Redis with a private CA works from both.
- [BUGFIX] `ui`: one Redis client per worker instead of one per request, and an unmodified session is written back once per quarter of its lifetime instead of on every request, so a session idle since its last write can expire up to a quarter early.
- [BUGFIX] `ui`: the reports page reads the list length once per scan and the writer certificate in one round trip, and a failed config read no longer authorises a scan ten times the configured window.
- [BUGFIX] `ui`, `cli`: ban listings scan Redis in batches of 1000 and fetch values in one pipeline, and the bans page merges instance bans in linear time.
- [BUGFIX] `crowdsec`: cache prefixes no longer shift with another service's Local API, and the health endpoint reports every failure at once.
- [BUGFIX] `autoconf`: a stuck Kubernetes watch is detected on its own, and an invalid Ingress or HTTPRoute path is skipped with a warning.
- [BUGFIX] `reverseproxy`, `redirect`, `grpc`: location operands are quoted, and the location settings reject whitespace, `;`, `{`, `}` and a bare modifier.
- [BUGFIX] `scheduler`: the folder push body gets its own timeout, and an explicit `SEND_FILES_MIN_TIMEOUT` is no longer capped at 120 s. (Fixes #2924)
- [BUGFIX] `scheduler`: a busy instance's `503` is retried, an instance back in loading is pushed to again, and a failed push no longer evicts the others.
- [BUGFIX] `scheduler`: once-jobs wait for an instance to get the configuration, a custom config edit survives a failed write, a skipped healthcheck unsticks.
- [BUGFIX] `scheduler`: cache restoration keeps a recoverable backup, cleanup stays inside the cache directory, permission repair skips child symlinks.
- [BUGFIX] `scheduler`: a failed configuration publication is retried with a backoff instead of on every tick, and each applied change is published once.
- [BUGFIX] `scheduler`: `CUSTOM_LOG_LEVEL` reaches the generator and a bare IPv6 instance is no longer pushed to twice.
- [BUGFIX] `core`: a push swap no longer runs during a reload, keeps its digest outside the pushed tree, and never restores its own bookkeeping.
- [BUGFIX] `core`: a failed push-swap rollback parks unrestored entries under `.bw-rescue.<timestamp>` instead of deleting them; remove it by hand.
- [BUGFIX] `api`: a plugin id starting with `.bw-` is refused, a failed instance call answers 502, and a folder push gets its own body-write deadline.
- [BUGFIX] `api`: service conversion uses its `service_convert` permission, and an explicit empty template is reported as empty, not as the global one.
- [BUGFIX] `db`: `save_config` no longer empties the configuration it is handed (autoconf reloaded on every reconcile); query-string credentials are masked.
- [BUGFIX] `db`: upgrading a MariaDB or MySQL database created by `1.5.6` no longer aborts on the `bw_jobs_cache` foreign key, whose name differs from an upgraded one's.
- [BUGFIX] `backup`: the database lock is waited on for at most 30 s and then taken over, so a lock left behind by a killed process no longer wedges the scheduler and every job it runs.
- [ALL-IN-ONE] Update the bundled CrowdSec to `v1.8.0`, fixing two datasource denial of service issues.
- [BUILD] `release`: candidates are built once, tested as the exact artifacts and promoted by digest with a manifest; publication requires the `release` environment's reviewers to be the release owners.
- [DOCS] `templates`: document that a template's value beats one set in the global settings, and that setting it on the service overrides the template.
- [DOCS] `integrations`, `metrics`: document `KEEP_CONFIG_ON_RESTART`, correct `SEND_FILES_MIN_TIMEOUT` and `DISABLE_ONLINE_API`.
- [DOCS] `crowdsec`: the all-in-one agent starts only with the unprefixed `USE_CROWDSEC=yes`.
- [DOCS] Add documentation about the `Maintenance` PRO plugin.
- [CONTRIBUTION] Thank you [teguh02](https://github.com/teguh02) for your contribution regarding the `Indonesian` translation of the web UI. (#3859)
- [CONTRIBUTION] Thank you [Ayushsinha322](https://github.com/Ayushsinha322) for correcting the ModSecurity audit log documentation. (#3890)

## v1.6.15~rc1 - 2026/08/31

- [SECURITY] `core`: `KEEP_CONFIG_ON_RESTART=yes` no longer leaves a restarted instance stuck in its loading state with every Lua plugin skipped. `1.6.14` only.
- [SECURITY] `modsecurity`: reject the RFC 2231 `filename*` parameter in multipart parts, which could hide a malicious filename from the WAF.
- [SECURITY] `api`: `instances_create` and `instances_update` are now admin-equivalent: a registered instance receives the configuration and TLS keys. See the API documentation.
- [SECURITY] `ui`: update DOMPurify to 3.4.14, fixing DOM clobbering and sanitizer bypasses.
- [FEATURE] `sessions`: a destroyed cookie session is rejected on its next use, per instance or cluster-wide with Redis. See the Sessions documentation.
- [FEATURE] `all-in-one`: log files are rotated with logrotate; mount your own `/etc/logrotate.d/bunkerweb` to change the policy. See the All-In-One documentation.
- [FEATURE] `modsecurity`: `MODSECURITY_SEC_AUDIT_LOG` sets the audit log path, which must be a regular file under `/var/log/bunkerweb`.
- [FEATURE] `installer`: `install-bunkerweb.sh --docker` now upgrades a stack it previously generated in place: it backs the database up first, keeps your secrets, ports and `docker-compose.yml` edits, and refuses downgrades. See the Upgrading documentation.
- [BUGFIX] `installer`: a Docker re-run keeps the stack's Compose project name and published ports, which were recomputed from the directory name and reset to the defaults, orphaning the stack's volumes.
- [BUGFIX] `letsencrypt`: quarantine an incomplete renewal lineage, where every renewal for that service failed forever with no repair path.
- [BUGFIX] `letsencrypt`: a wildcard certificate no longer shadows the certificate of every other service under the same base. (Refs #3841)
- [BUGFIX] `customcert`: the wildcard SNI fallback is skipped for services with `USE_CUSTOM_SSL=no`, which were served another service's certificate. (Fixes #3841)
- [BUGFIX] `letsencrypt`: certificate lookups ignore the case and a trailing dot in the requested name.
- [BUGFIX] `ui`: the Reports view reads past discarded Redis entries instead of dropping the valid rows behind them. (Refs #3685)
- [BUGFIX] `scheduler`: configuration and cache pushes scale their timeout with the number of services. Raise the floor with `SEND_FILES_MIN_TIMEOUT`.
- [BUGFIX] `reverseproxy`, `grpc`: semicolon-separated header and authentication lists accept repeated whitespace, silently rejected before. (Refs #2577)
- [BUGFIX] `database`: initialization reflects only BunkerWeb's own tables, where one unreadable leftover table aborted it (MariaDB error 1932).
- [BUGFIX] `scheduler`: the config saver and generator log wherever the Scheduler logs; on Linux their output went to the journal.
- [BUGFIX] `scheduler`: `systemctl reload bunkerweb-scheduler` re-reads `/etc/bunkerweb/configs`, where manual edits were overwritten until a restart.
- [BUGFIX] `scheduler`: a custom configuration file nested too deep in the configs tree is skipped, instead of being imported under the wrong type.
- [BUGFIX] `jobs`: a folder cache produces identical bytes when nothing changed, instead of rewriting the whole blob on every reload.
- [BUGFIX] `pro`: a forced PRO plugin update re-imports the plugins, where their pages and hooks stayed missing.
- [BUGFIX] `scheduler`: a multi-line setting value survives `variables.env`, where the truncated first line was saved back over a working certificate. (Fixes #3835)
- [BUGFIX] `cli`: `bwcli` falls back to `/etc/bunkerweb/variables.env` for `DATABASE_URI` and refuses a schemaless database. (Refs #3836)
- [BUGFIX] `linux`: the installer stops when the pre-upgrade backup fails. Pass `--no-auto-backup` to skip it. (Refs #3836)
- [BUGFIX] `letsencrypt`: the UI reads certificate dates from the timezone-aware properties, where they were shown shifted outside UTC. (Fixes #3839)
- [UI] PRO page: add a **Refresh UI plugins** button that re-extracts the PRO plugins from the database and reloads the workers.
- [MISC] Add `haptics` to the default Permissions-Policy header; override `PERMISSIONS_POLICY` to allow it.
- [DEPS] Updated lua-resty-session version to v4.2.0
- [DEPS] Updated LuaJIT version to v2.1-20260914
- [DEPS] Updated libmaxminddb version to v1.14.0
- [DEPS] Updated the web UI vendored libraries: ApexCharts to 6.10.0 and i18next to 26.4.0
- [DEPS] Updated build tooling: cssnano to 8.0.8 and postcss to 8.5.26
- [CONTRIBUTION] Thank you [robotter112](https://github.com/robotter112) for your contribution regarding the wildcard SNI fallback ignoring `USE_CUSTOM_SSL=no`. (#3842)

## v1.6.14 - 2026/08/21

- [SECURITY] `api`, `ui`: reject a configuration or plugin name ending in a newline, which passed validation and became a filename that aborted every configuration push.
- [SECURITY] `crowdsec`: remove the rendered configurations, which hold the Local API bouncer key, when CrowdSec is disabled on the last service.
- [BUGFIX] `core`: an instance no longer stays on its loading configuration after a restart, where a surviving `.bw-applied` marker made the Scheduler skip the next push.
- [BUGFIX] `docker`: `KEEP_CONFIG_ON_RESTART` defaults to `no` as documented, where unset was read as empty and preserved the configuration on every restart. A container that never set it now restarts through the loading configuration, as on Linux; set it to `yes` for the old behaviour.
- [BUGFIX] `cli`: read `API_TOKEN` from the configuration, not the environment only, where every `bwcli` command on Linux was refused by the API. (Fixes #3810)
- [BUGFIX] `ui`: treat `/favicon.ico` as a static asset, instead of attaching a cookie deletion to a response cached for a day.
- [BUGFIX] `letsencrypt`: close certbot's stderr once its reader finishes, which leaked a descriptor per invocation.
- [BUGFIX] `core`: an expiry of `0` in the datastore worker cache means no expiry, as in the shared dictionary, instead of expiring at once.
- [BUGFIX] `metrics`: restore the per-worker counters from Redis on a cold start, where a restart zeroed them and the next sync overwrote the stored values. Needs `METRICS_SAVE_TO_REDIS`. (Fixes #3775)
- [BUGFIX] `ui`: Total Requests, Blocked Requests and the Request status chart say which window they show, instead of being read as *Last 7 days* while holding cumulative counters. (Refs #3775)
- [MISC] Remove the four ad auction features Chromium dropped (`join-ad-interest-group`, `private-aggregation`, `record-ad-auction-events` and `run-ad-auction`) from the default value for the Permissions-Policy header, now sorted alphabetically.
- [DEPS] Updated Coreruleset version to v4.29.0 (v4)
- [DEPS] Updated lua-resty-openssl version to v1.9.0

## v1.6.14~rc3 - 2026/08/14

- [SECURITY] `db`: the database password is no longer written to the logs, where a malformed `DATABASE_URI` was logged in full before exiting. Connection failures now name the masked target and the reason. (Refs #3361)
- [SECURITY] `api`: a configuration or plugin push no longer empties the target directory on a live instance while it copies the new content in, which made every request to every service fail for the duration of the copy. Entries are now swapped one at a time with a rename, and a push whose content is unchanged is skipped instead of rewriting an identical tree on every Scheduler start.
- [SECURITY] `core`: client-supplied `X-SSL-*` request headers are stripped before reaching an upstream. With mTLS header forwarding off, or on any PHP-FPM service, a client could spoof `X-SSL-Client-Verify: SUCCESS`. See the mTLS documentation to re-publish them when another proxy terminates mTLS.
- [SECURITY] `linux`: the `API_TOKEN` set in `/etc/bunkerweb/variables.env` is applied to the configuration BunkerWeb starts with, instead of being dropped so that the API accepted untokenized requests until the scheduler pushed the real configuration.
- [SECURITY] `ui`: a TOTP code can no longer be used more than once. The replay guard never persisted the last accepted time step, leaving a captured code valid for the rest of its 30 second window.
- [SECURITY] `ui`: removed the year-long "remember me" token, which survived logout, password changes and *Wipe other sessions* and bypassed IP/User-Agent pinning and the absolute session cap. "Remember me" now marks the session cookie permanent, so it still survives a browser restart but is a normal revocable session; raise both `SESSION_LIFETIME_HOURS` and `SESSION_ABSOLUTE_HOURS` to stay logged in longer. Existing tokens are rejected and deleted on the next request.
- [SECURITY] `ui`: revoked sessions are recorded in the session store (Redis when enabled) instead of a file outside the persistent volume, where recreating the container forgot every revocation and revocations never reached other replicas. *Wipe other sessions* and the password-change cleanup now keep the session you are using instead of the newest one.
- [SECURITY] `docker`: update the Alpine `python3` and `pyc` packages to 3.14.7-r0, fixing CVE-2026-7210.
- [FEATURE] `crowdsec`: every `CROWDSEC_*` setting is now `multisite`, so services on one instance can use different Local API and AppSec endpoints, or only one of the two. Set `CROWDSEC_API` to an empty string for a service to keep AppSec inspection without the decision lookup. Cached decisions are keyed by Local API, so services pointing at different CrowdSec instances no longer read each other's. See the CrowdSec documentation for per-service examples.
- [FEATURE] `ui`: a *Validate certificate* button on the custom certificate settings checks the pasted or uploaded pair before the service is saved, reporting a mismatched or encrypted key, expiry, and a server name the certificate does not cover. A certificate given as a path is still only checked by the scheduler, which is the only component that can read it. (Refs #3630)
- [BUGFIX] `letsencrypt`: an ACME account the certificate authority no longer accepts, or that was removed locally, is replaced instead of leaving every renewal failing forever with `AccountNotFound`. A deactivated account was not even recognized as the cause, because only one of the two rejections the authority can send was matched. The account is now retired, a new one registered, and every renewal configuration moved onto it in the same run, on renewal as well as on issuance. The retired account is kept aside for 30 days rather than deleted, so its key stays available. No certificate is re-issued and the repair itself costs no request. (Fixes #3783)
- [BUGFIX] `letsencrypt`: DNS credential items are split on any whitespace and the key is no longer taken verbatim, so a leading space or a quoted key stops silently discarding the credential; an invalid one now names the missing setting instead of logging `[('', 'value_error')]`. (Refs #3783)
- [BUGFIX] `letsencrypt`: one service no longer ends the job for all the others, whether its renewal configuration is missing, unreadable, or it fails unexpectedly in the default non-concurrent mode, which also skipped the cache save. Certbot output is logged in full instead of being cut short whenever certbot writes faster than the job reads, which hid the failure reason, and a renewal that stops responding is killed after 15 minutes; the timeout existed but could never fire. (Refs #3783)
- [BUGFIX] `letsencrypt`: skip services whose only names are IP addresses or single-label hosts, which no public CA can issue for, instead of asking for a certificate on every run and keeping the job red for every other service. (Refs #3772)
- [BUGFIX] `letsencrypt`: when listing the existing certificates fails, keep the ones already on disk instead of deleting and re-issuing every certificate, which burned the ACME rate limits on each restart. (Refs #3773)
- [BUGFIX] `scheduler`: push the configuration before running the jobs on every change, not only on the first start, so a new service already has its `server{}` when `certbot-new` asks Let's Encrypt to validate it. (Fixes #3772)
- [BUGFIX] `scheduler`: wait for an instance to answer before pushing the initial configuration, instead of leaving it on its loading configuration (no service, no certificate) until the once-jobs finish. (Refs #3773)
- [BUGFIX] `ssl`: `AUTO_REDIRECT_HTTP_TO_HTTPS` and `REDIRECT_HTTP_TO_HTTPS` no longer redirect the ACME challenge, which made an HTTP-01 validation depend on port 443 being reachable. (Refs #3772)
- [BUGFIX] `core`: deleting a plugin's cache entry no longer empties that plugin's cache directory on disk. For Let's Encrypt this destroyed the ACME accounts, archives and live certificate links, which is what the *Cache* page was being recommended for. (Refs #3635)
- [BUGFIX] `core`: a setting left empty no longer renders a directive with no argument, such as `gzip_proxied ;`, `real_ip_header ;`, `proxy_no_cache ;` or `proxy_cache_bypass ;`, which nginx refuses to start on. An empty `SERVER_NAME` in single-site mode now renders no server at all, as multisite already did.
- [BUGFIX] `core`: `KEEP_CONFIG_ON_RESTART` is no longer listed as a setting. It is read by the entrypoint before the database is reachable, so setting it from the web UI never had any effect; set it in the environment, or in `/etc/bunkerweb/variables.env` on Linux, as before.
- [BUGFIX] `core`: application-generated upstream 403 responses remain in access logs without appearing as unknown Security Reports or being reported to BunkerNet.
- [BUGFIX] `core`: appending to a list in a full shared dictionary evicts only what the append needs instead of overwriting the whole list, and reports a readable error when there is nothing to evict. A saturated `antiddos_metrics` zone was holding PRO anti-DDoS IPs over the threshold and aborting the logging phase for first-seen ones.
- [BUGFIX] `metrics`: `MAX_LRU_HISTORY` really caps the per-worker metrics cache: it is applied in every worker instead of a single one, the Redis sync no longer reverses the cache ordering on every pass (which evicted the busiest counters first), and an evicted counter is deleted from Redis instead of being left there with its last value forever. (Refs #3758)
- [BUGFIX] `metrics`: `badbehavior`, `authbasic` and `limit` no longer build metric keys from request data, where one cache slot per client IP, username or URI let a scan flood evict every other plugin's metrics. Blocked requests are counted per path instead of per full URI, and the `limit` top URLs chart shows the matched rule instead of the raw URI. (Refs #3475, #3758)
- [BUGFIX] `limit`: the local copy of the rate-limit counters written when Redis is enabled now expires with its window instead of never, where one permanent entry per client and URL filled the shared memory zone and evicted other plugins' data.
- [BUGFIX] `modsecurity`: a request declaring an XML `Content-Type` with no body is no longer denied with a 400. Rule 200000 arms the XML processor from the header alone, so the empty body failed to parse and 200002/200005 blocked it, which broke WebDAV and SOAP clients. Genuine parse failures, including chunked bodies, are still blocked. (Refs #3682)
- [BUGFIX] `modsecurity`: `USE_MODSECURITY_GLOBAL_CRS` no longer breaks the configuration when no service is defined yet, where an empty allowed-methods list surfaced as a syntax error in the CRS setup file. (Fixes #3761)
- [BUGFIX] `customcert`: validate the private key and its pairing with the certificate. Only the certificate was parsed, so a malformed, encrypted or mismatched key was shipped and the service silently served the default certificate instead. Expiry only warns. (Refs #3630)
- [BUGFIX] `reverseproxy`: a `REVERSE_PROXY_URL` starting with `^` or ending with `$` renders as a regex location instead of a prefix that broke the configuration or matched nothing. (Fixes #3768)
- [BUGFIX] `ui`: settings on a service created by the setup wizard can be edited again. Every change was silently discarded, with no error and the old value redrawn, because the wizard's own method was not recognized as compatible with the UI's. (Fixes #3751)
- [BUGFIX] `ui`: CSV, Excel and clipboard exports no longer contain raw HTML; the formula-injection guard had replaced the formatters that strip it. (Fixes #3770)
- [BUGFIX] `ui`: serve `/favicon.ico`; the 404 counted toward the badbehavior threshold and could ban an administrator out of the web UI on default settings. (Refs #3759)
- [BUGFIX] `ui`: stopping the temporary setup web UI no longer raises a `TypeError` in the signal handler. (Fixes #3345)
- [BUGFIX] `autoconf`: write IPv6 load balancer addresses to the Ingress and Gateway status as addresses, not hostnames, which Kubernetes rejected with a 422 on dual-stack clusters. (Fixes #3771)
- [BUGFIX] `cli`: `bwcli ban` and `bwcli unban` reported success even when every instance refused the request, so a ban that was never lifted looked lifted. (Fixes #3759)
- [BUGFIX] `db`: a configuration save that loses a race with another writer is recomputed and retried instead of being dropped, which left every setting it carried at its default. The config saver now exits non-zero when a save is dropped.
- [BUGFIX] `db`: stop writing `Jobs.last_run`, dropped from the model in 1.6.0, during a plugin synchronization: a plugin whose job metadata changed aborted the sync with an `AttributeError` and never updated. (Fixes #3795)
- [BUGFIX] `linux`: commands dropped to the nginx user get a writable `HOME` instead of root's, which made SSL PostgreSQL connections fail on an unreadable `/root/.postgresql/postgresql.crt`. (Fixes #3354)

## v1.6.14~rc2 - 2026/07/29

- [SECURITY] `api`: reject Biscuit tokens carrying more than the single block the product issues. Biscuit blocks can be appended offline without any private key, and the Datalog run limits are only checked between iterations, so a single crafted join inside an appended block could hold an API worker's event loop for tens of seconds whatever the execution budget was set to.
- [SECURITY] `modsecurity`: update the OWASP Core Rule Set to v4.28.0 and v3.3.10, fixing GHSA-6jp8-c2w2-x7wr, where XML attribute values were not inspected by the attack-detection rules and could be used to bypass them, and GHSA-f5qm-3h4p-8qhg, catastrophic backtracking in the unix-shell-evasion prefix. v4.28.0 also removes excessive backtracking from rules 933160, 933161, 933180, 941140 and 942522.
- [SECURITY] `modsecurity`: update Mbed TLS to v4.2.0, which fixes a use-after-free in `mbedtls_pkcs7_free()`, X.509 CA-bit forgery via an invalid `basicConstraints` extension, acceptance of weak hash algorithms in PKCS7 signature verification, and unenforced signature-algorithm restrictions on certificate chains. BunkerWeb builds Mbed TLS as ModSecurity's crypto backend only, so the TLS-handshake advisories in that release do not apply.
- [FEATURE] `all-in-one`: add `DISABLE_ONLINE_API`, same name as the official CrowdSec images, to run CrowdSec without registering to the Central API. (Refs #3754)
- [BUGFIX] `metrics`: when the metrics memory zone fills up, shed the oldest blocked-request reports instead of silently discarding a worker's whole history, and warn that `METRICS_MEMORY_SIZE` needs raising.
- [BUGFIX] `metrics`: stop storing the literal string `nil` in Redis for a counter evicted from a worker's LRU mid-sync, which made the `misc`, `blacklist` and `greylist` plugin pages return a 500.
- [BUGFIX] `ui`: an unreadable counter no longer breaks a whole plugin page, and no longer hides the workers that reported real counts.
- [BUGFIX] `scheduler`: refresh the job environment in place instead of replacing it on every reload, so jobs stop reading a snapshot of the configuration taken at startup. A DNS-01 service created or edited in the web UI got no certificate until the container was restarted. (Fixes #3755)
- [BUGFIX] `letsencrypt`: fail the `certbot-new` job when a service cannot get the certificate it asked for instead of reporting success, and write each job's output to `certbot-new.log` and `certbot-renew.log` so the Jobs and Logs pages show why.
- [BUGFIX] `whitelist`: whitelisting a banned IP now lifts the block on HTTP and stream services, and manually configured `WHITELIST_*` values are honored by the default server and badbehavior checks instead of only the entries downloaded from `WHITELIST_*_URLS`. (Refs #3708)
- [BUGFIX] `core`: a setting missing from a service's configuration falls back to its global value, and a setting declared by a plugin but absent from the configuration is logged once per minute at warning level instead of at error level on every request. (Refs #3746)
- [BUGFIX] `autoconf`: a Kubernetes watch that exhausts its retries now backs off and marks the container unhealthy instead of silently restarting forever while reporting healthy, and the Kubernetes manifests give the controller a liveness probe so it gets restarted. (Refs #3750)
- [BUGFIX] `api`, `ui`: raise the Biscuit Datalog authorizer's wall-clock budget from biscuit's 1 ms default to 100 ms, so a CPU-saturated host stops rejecting valid tokens with `401`/`403` in the API and stops logging the session out in the web UI. The fact and iteration limits keep their defaults, so a token whose own Datalog is hostile is still denied immediately, and a genuine policy denial keeps its original status.
- [BUGFIX] `crowdsec`: enabling CrowdSec on individual services while it stays off globally now works. The bouncer was never initialized in that configuration, so every request logged `attempt to index field 'conf' (a nil value)` and was let through unchecked.
- [BUGFIX] `ui`: a form submitted after the session ended now reports that the change was not saved, instead of redirecting to the login page and redrawing the old values as if nothing had happened. (Refs #3751, #3752)
- [PERF] `ui`: make the Reports, Logs, and Home pages fast when many blocked-request reports are stored in Redis: fetch a single report by id from the newest end instead of scanning the whole list, share the Home page aggregation across workers through Redis instead of recomputing it in every worker, cache the Logs line count until the file changes or is rotated, and pause the Reports auto-refresh while the browser tab is in the background. Also honor the `k`/`m` suffix on `METRICS_MAX_BLOCKED_REQUESTS_REDIS` when bounding report reads.
- [PERF] `ui`: memoize the plugin catalog and rebuild it only when plugins change instead of on every request, cutting the fixed overhead paid on every page load.
- [UI] Reports page: document the retention model, a rolling buffer capped per worker that is cleared on restart unless Redis is enabled.
- [UI] Removed vendored front-end assets that were never loaded: 28 unused ACE extensions, keybindings and themes, the ACE stylesheet directory, the 45 ApexCharts locale files, and the unminified topojson-client build.
- [MODSECURITY] CRS v4.28.0 enables `crs_validate_utf8_encoding` by default. Requests carrying non-UTF8 data that previously passed may now be flagged; raise the anomaly threshold or disable rule 920250 if this causes false positives.
- [DOCS] `all-in-one`: document what CrowdSec Central API registration transmits, and correct the parser opt-out variable to `CROWDSEC_DISABLE_PARSERS`.
- [DEPS] Updated Coreruleset version to v4.28.0 (v4) and v3.3.10 (v3)
- [DEPS] Updated Mbed TLS version to v4.2.0
- [DEPS] Updated lua-nginx-module version to v0.10.29R2, lua-resty-core to v0.1.32R1 and stream-lua-nginx-module to v0.0.17R4 (these three share a compile-time version handshake and are bumped together)
- [DEPS] Updated lua-resty-http version to v0.18.0
- [DEPS] Updated lua-cjson version to v2.1.0.19
- [DEPS] Updated LuaJIT version to v2.1-20260724
- [DEPS] Updated postcss version to 8.5.24
- [DEPS] Updated the web UI vendored libraries: DOMPurify to 3.4.12, ApexCharts to 6.6.1, i18next to 26.3.6 and i18next-http-backend to 4.0.1
- [DEPS] Removed the unused nginx 1.28.0 source tree, which nothing built since the FreeBSD packaging was dropped, and the obsolete stream-lua-nginx-module patch, which upstream applied in v0.0.17R4
- [CONTRIBUTION] Thank you [xabru](https://github.com/xabru) for your contribution regarding wildcard SNI fallback for custom certificates. (#3745)

## v1.6.14~rc1 - 2026/07/28

- [FEATURE] `metrics`: buffer reports during Redis OOM events, make list and facet updates atomic, and add the `METRICS_REDIS_TTL` setting.
- [FEATURE] `headers`: deny Chrome built-in AI APIs in the default `PERMISSIONS_POLICY`.
- [FEATURE] `misc`: allow the `QUERY` HTTP method by default in `ALLOWED_METHODS` and bundled service templates.
- [BUGFIX] `mtls`: the Scheduler now validates the client CA bundle and CRL, caches them, and distributes them to every instance instead of shipping the raw configured path straight into the NGINX configuration, so a Scheduler-only mount works as documented instead of causing "cannot load certificate" errors on instances that cannot read that path. Adds `MTLS_CA_CERTIFICATE_DATA` and `MTLS_CRL_DATA` to supply either file inline as base64 or plaintext PEM.
- [BUGFIX] `backup`: support MySQL 9 and MariaDB 12 backup/restore with current authentication, TLS, and privilege defaults while preserving compatibility with older servers; refresh the documented database compatibility matrix, including PostgreSQL 18.
- [BUGFIX] `ui`: fix plugin hook loading and chaining, and purge unavailable PRO plugin pages after license loss.
- [BUGFIX] `letsencrypt`: quarantine broken renewal lineages and persist the cleaned cache before Certbot runs. (Fixes #3733)
- [UI] Reports and Bans pages: show unknown countries as not applicable, and make exports and bulk actions honor active filters. (Fixes #3683)
- [LINUX] Updated the NGINX version to v1.30.4 for Fedora 43 and 44 now that it is available in their repositories.

## v1.6.13 - 2026/07/16

- [SECURITY] `nginx`: update nginx to 1.30.4 (except for Fedora, which stays on 1.30.3 until it is available in its repositories) to fix CVE-2026-42533, a heap buffer overflow in the `map` directive's regex matching; CVE-2026-60005, uninitialized memory access in the `slice` directive/background cache update that can disclose worker-process memory or crash a worker; and CVE-2026-56434, a use-after-free in `ngx_http_ssi_filter_module`.
- [SECURITY] `instances`: validate registered destinations as IPv4/IPv6 literals or IDNA-normalized DNS hostnames at every input and outbound-client boundary; preserve trailing-dot FQDNs; reject URL userinfo, paths, queries, fragments, malformed ports, and non-HTTP(S) schemes with a validation error instead of an internal server error. (Refs GHSA-rwch-jhxx-cx5f) Thanks to @adilkhan7546 for the report.
- [SECURITY] `ui`: enforce TOTP validation using the exact verification endpoint instead of a `/totp` path substring, preventing password-only sessions from reaching `/profile/totp-refresh` and rotating recovery codes before completing the second factor. (Fixes GHSA-j63f-j59c-q626) Thanks to @de3erve-hunter for the report.
- [FEATURE] `limit`: add `USE_LIMIT_REQ_GLOBAL` / `LIMIT_REQ_GLOBAL_RATE` to cap the total aggregate request rate for a service — all clients and URLs combined — protecting origin/backend capacity independently of the existing per-IP/per-URL limit, which it is checked before. Off by default.
- [FEATURE] `country`: add `COUNTRY_IGNORE_URI` to skip whitelist/blacklist country checks for URIs matching a PCRE regex list, checked against the path and full request URI with query string (mirrors `ANTIBOT_IGNORE_URI`).
- [BUGFIX] `ui`, `api`: delete custom configurations by exact key so removing the last UI/API-managed config no longer requires a method-wide replacement that can race with concurrent updates.
- [BUGFIX] `authbasic`: fix `access()` erroring on every successful basic-auth login — it wrote to `$auth_user`, an nginx variable never declared anywhere (its `confs/` templates were removed in an earlier refactor), and to `$remote_user`, a core nginx variable with no set handler (`variable "remote_user" not changeable`) that always self-populates from the client's `Authorization` header. Both dead writes are removed; `$remote_user` still reflects the authenticated user with no write needed.

## v1.6.13~rc1 - 2026/07/11

- [SECURITY] `blacklist`, `greylist`, `antibot`: forward-confirm reverse DNS (FCrDNS) before honoring an `IGNORE_RDNS`/`GREYLIST_RDNS` suffix match, so an attacker who sets their own PTR to a trusted suffix (e.g. `.googlebot.com`) can no longer bypass the block, gain greylist access, or skip the challenge without controlling the domain. (Fixes GHSA-q54j-5484-pvjm) Thanks to @kule500 for the report.
- [SECURITY] `letsencrypt`: validate the ACME challenge `token` against the base64url charset so a `../` payload can no longer write, overwrite, or delete files outside the challenge directory as the `nginx` user through the internal API. (Fixes GHSA-79fm-4xj6-pp5g) Thanks to @xyptonize and @kule500 for the report.
- [SECURITY] `api`: document that the config, service, plugin, and global-settings write permissions granted through the fine-grained API ACL are admin-equivalent — their payload is rendered verbatim into raw NGINX/OpenResty Lua configuration, so a scoped non-admin token holding one can execute code as the BunkerWeb process user — and log a warning when such a permission is granted to a non-admin API user. (Refs GHSA-5xh4-hfr2-jm9m, GHSA-4xv6-4mw6-34m7, GHSA-cc8g-89qq-j9vm)
- [FEATURE] `antibot`: add `ANTIBOT_SUCCESS_URI` to redirect clients to a fixed URI after they solve the challenge instead of the page they originally requested (leave empty to keep returning to the original page). (Fixes #3704)
- [BUGFIX] `headers`: `KEEP_UPSTREAM_HEADERS` now honors `Content-Security-Policy-Report-Only`, which it silently ignored, and keeps it by default — an upstream report-only header is no longer overwritten when `CONTENT_SECURITY_POLICY_REPORT_ONLY=yes`.

## v1.6.12 - 2026/07/02

- [BUGFIX] `linux`: on Ubuntu Pro/ESM hosts the install script now installs the upstream CrowdSec engine instead of the outdated ESM build (1.4.6), whose hub index lacks the `bunkerity/bunkerweb` collection and made the install fail with `unable to find collections 'bunkerity/bunkerweb'`. (Fixes #3659)
- [LINUX] Updated the NGINX version to v1.30.3 for Fedora 43 and 44 now that it is available in their repositories.
- [DEPS] Updated headers-more-nginx-module version to v0.40
- [DEPS] Updated lua-cjson version to v2.1.0.18
- [DEPS] Updated lua-resty-signal version to v0.05
- [DEPS] Updated lua-resty-string version to v0.19
- [DEPS] Updated lua-upstream-nginx-module version to v0.08
- [DEPS] Updated LuaJIT version to v2.1-20260701
- [DEPS] Updated Modsecurity version to v3.0.16

## v1.6.12~rc3 - 2026/06/19

- [SECURITY] `nginx`: update nginx to 1.30.3 (except for Fedora, which stays on 1.30.2 until it is available in its repositories) to fix CVE-2026-42055 — a heap buffer overflow in `ngx_http_proxy_v2_module`/`ngx_http_grpc_module` — and CVE-2026-48142 — a heap buffer overread in `ngx_http_charset_module`.
- [SECURITY] `antibot`: validate the post-challenge redirect target as a same-origin relative path (closes an open redirect via crafted `Referer`/request URI), keep the original query string out of the redirect URL, and reject malformed challenge submissions instead of erroring.
- [FEATURE] `antibot`: `ANTIBOT_IGNORE_URI` can now match full request URIs including query strings. (Fixes #3374)
- [FEATURE] `reverseproxy`: verify the upstream HTTPS certificate with `REVERSE_PROXY_SSL_VERIFY`, `REVERSE_PROXY_SSL_VERIFY_DEPTH`, and a trusted CA as a path or base64/PEM data (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`, `_DATA`, `_PRIORITY`), for HTTP and stream. The scheduler caches the CA and distributes it to every instance; fails safe to `off` when no CA is available. (Fixes #574)
- [FEATURE] `ui`: overhaul the logs viewer — per-format syntax highlighting (BunkerWeb, certbot and NGINX access logs), severity filter chips with counts, in-page search and next/previous error navigation, live-tail with pause and a "new lines" cue, download/copy, an opt-in local-time toggle, and collapsible multi-line entries (tracebacks and config dumps fold to a labelled `⋯ N lines` / `Traceback (N lines)` pill). Hiding a severity hides the whole multi-line entry, and the toolbar reflows into a tidy, touch-friendly layout on mobile.
- [FEATURE] `ui`: the RAW config editor can now fold multi-line file settings (certificates and keys) under their `KEY=` header into a labelled `⋯ N lines` pill, with a collapse/expand-all toolbar toggle.
- [BUGFIX] `antibot`: solving the challenge now returns to the originally requested URL instead of `/` on Chrome. (Fixes #3650)
- [BUGFIX] `api`: a malformed `API_ALLOWED_HOSTS` wildcard (e.g. `foo.*.com`) no longer bricks the API on every request — the patterns are now validated at startup and a bad entry is logged and skipped, instead of tripping Starlette's `TrustedHostMiddleware` assertion lazily on the first request (which the `add_middleware` `try`/`except` could not catch) or being silently accepted under `python -O`.
- [BUGFIX] `letsencrypt`: stale-ACME-account recovery now works under `LETS_ENCRYPT_CONCURRENT_REQUESTS=yes` — the JWS-rejection purge targeted the per-service temporary scratch dir (discarded on the failed run, merged back only on success) instead of the canonical account store, so a server-pruned account was restored on every retry and issuance kept failing identically. It now purges `DATA_PATH/accounts`.
- [BUGFIX] `letsencrypt` (UI): deleting a certificate no longer fails with a 500 (leaving the cache row stale so the cert reappears on the next scheduler sync) when an *unrelated* orphaned certificate is present in the cache — the delete now bypasses the global consistency gate like the Heal flow, since removing one certificate cannot introduce a new orphan reference (the scheduler-side gate still guards against runtime poisoning).
- [BUGFIX] `datastore`: setting `DATASTORE_LRU_SIZE` to any value other than the default (`1k`) no longer bricks every BunkerWeb worker API with HTTP 444 (a full scheduler↔worker bootstrap deadlock). The lazy per-worker LRU resize replaced the cache with a fresh empty instance mid-`init_by_lua`, discarding the bootstrap variables (including `API_WHITELIST_IP`) and plugin metadata it had just stored, so the API rejected every IP. The resize now migrates existing entries into the new cache and only ever grows above the default. (Fixes #3618)
- [BUGFIX] `ui`: editing a service or global config in RAW mode no longer shatters multi-line "file" settings (PEM certificates and keys such as `CUSTOM_SSL_CERT_DATA`) into bogus variables. The RAW parser now reassembles multi-line values instead of splitting every line as `KEY=VALUE`, which previously produced a flood of "Variable not valid" errors and silently dropped the certificate, even when only an unrelated setting was edited. (Fixes #3651)
- [DEPS] `ui`: update jQuery to v4.0.0.
- [DEPS] `ui`: update Bootstrap to v5.3.8 and drop the redundant standalone Popper.js (it is already bundled in `bootstrap.bundle.min.js`).
- [DEPS] `ui`: update DataTables (and bundled extensions) to v2.3.8.
- [DEPS] `ui`: update Ace editor to v1.44.0.
- [DEPS] `ui`: update ApexCharts.js to v5.15.0.
- [DEPS] `ui`: update DOMPurify to v3.4.11.
- [DEPS] `ui`: update i18next to v26.3.1 and i18next-http-backend to v4.0.0.
- [DEPS] `ui`: update Perfect Scrollbar to v1.5.6.
- [DEPS] `ui`: update lottie-player to v2.0.12, canvas-confetti to v1.9.4, and ipaddr.js to v2.4.0.
- [DEPS] update build tooling — cssnano to v8.0.2 and domino to v2.1.7; remove the unused root `jquery` dependency.

## v1.6.12~rc2 - 2026/06/16

- [SECURITY] `api`: build the Biscuit auth token through the parameter API so the Host header, client IP and username are bound as typed terms and cannot inject signed Datalog facts (token issuance and verification); a malicious `Host` header is now an inert `domain` string rather than escapable Datalog. Adds an opt-in `API_ALLOWED_HOSTS` TrustedHost allowlist.
- [SECURITY] `ui`: fix session fixation on login (CWE-384) — `session.clear()` ran before the session-id regeneration, and `flask-session` only rotates a non-empty session, so the id never changed across the authentication boundary and a pre-planted session id could be reused post-login. The id is now rotated on every login (the new state is seeded before regeneration).
- [SECURITY] `ui`: fix an open redirect via the post-login `next` parameter (CWE-601) — `/..//host` (and `/.//host`, `/\host`, and percent-encoded variants) normalized to a protocol-relative URL in the browser and navigated cross-origin. `_sanitize_internal_next` now rejects protocol-relative, backslash, scheme and `.`/`..` path-segment values on both the raw and once-decoded forms, and `loading.js`/`unauthorized.js` collapse leading slashes and enforce same-origin before navigating.
- [SECURITY] `ui`: a password change now revokes the user's other active sessions (previously only the current session was ended), so a parallel or stolen session cannot outlive the credential it was authenticated with.
- [SECURITY] `ui`: cache routes no longer bypass Biscuit authorization — `POST /cache/delete` is now evaluated as a write operation, so a non-admin (`reader`) role can no longer purge the job cache (read access to cache views is unchanged).
- [SECURITY] `ui`: validate the instance hostname as a real IPv4/IPv6 literal (stdlib `ipaddress`) or DNS hostname instead of a permissive character blocklist that accepted `;`, `@`, `%` and other metacharacters; ban scope is clamped to `global`/`service`.
- [BUGFIX] `ui`: bound `REVOKED_SESSIONS` growth — the revoked-session set is now a TTL-pruned map (retained only for the maximum session lifetime) and is persisted across workers from the password-change/wipe paths, instead of an ever-growing list.
- [BUGFIX] `database`: fix 1.6.12~rc1 regression that reset UI/API-saved settings to defaults on scheduler restart — the scheduler now overrides `method=ui`/`api` rows only for settings explicitly declared in `variables.env` / the container environment (per-service via the service-prefixed key). Affected installs can restore lost settings with `bwcli plugin backup restore`.
- [BUGFIX] `ssl`: `SSL_ECDH_CURVE=auto` no longer emits `X25519` on FIPS OpenSSL (NGINX failed to start with `group 'X25519' cannot be set`, blocking the Setup Wizard). Auto-detection now probes the same `SSL_CTX_set1_groups_list` call NGINX makes, falls back to FIPS-approved `prime256v1:secp384r1`, and the internal API listener honors `SSL_ECDH_CURVE` instead of a hardcoded curve.
- [BUGFIX] `autoconf`: re-check service labels when the set of valid settings changes (e.g. a valid PRO license installs PRO plugins, or an external plugin is added) — labels referencing a not-yet-valid setting were dropped and never re-applied until an unrelated label change or restart. A background worker now re-applies on settings change (interval via `AUTOCONF_SETTINGS_RECHECK_INTERVAL`, default `300`s, `0` disables).
- [BUGFIX] `logger`: an unreachable `LOG_SYSLOG_ADDRESS` no longer crash-loops the scheduler and UI — building the `SysLogHandler` is now guarded, so a syslog host that does not resolve or refuses the connection (Python 3.14 resolves DNS eagerly in the handler constructor) logs a warning and falls back to stderr instead of raising out of module import and killing every BunkerWeb Python process.
- [DEPS] Updated LuaJIT version to v2.1-20260606
- [DEPS] Updated lua-resty-openssl version to v1.8.0
- [CONTRIBUTION] Thank you [Cleverguns](https://github.com/Cleverguns) for your contribution regarding the `Filipino (Tagalog)` translation of the web UI. (#3607)
- [CONTRIBUTION] Thank you [ray910408](https://github.com/ray910408) for your contribution regarding the refresh of the `src/deps` npm build-tool dependencies. (#3623)
- [CONTRIBUTION] Thank you [immanuwell](https://github.com/immanuwell) for your contribution regarding parsing the `DEBUG` environment variable as a boolean in the `Gunicorn` configuration (UI and API), so a string value no longer always enables debug logging. (#3589)

## v1.6.12~rc1 - 2026/06/08

- [SECURITY] `antibot`: Cap.js `script-src` now uses a strict per-request nonce (no more `'unsafe-inline'`); every challenge response also sends `Cache-Control: no-store`. Requires Cap.js widget `0.1.48`+.
- [SECURITY] `letsencrypt` (UI): harden delete + new heal flow — per-request scratch dir, `fcntl.flock`, `.`/`..` rejected in `cert_name`, DOMPurify + `markupsafe.escape` at every HTML sink, 500 on persistence failure; new `/letsencrypt/{orphans,accounts,cache-status,heal}` endpoints, per-row Heal button, sidebar orphan toast.
- [SECURITY] `linux`: `after-remove` hooks now preserve `/var/log/bunkerweb`, `/etc/bunkerweb`, `/var/lib/bunkerweb` and the upgrade backups on plain uninstall (only purge wipes configs + DB; logs and backups always kept, disposal commands printed). Upgrade backups moved from `/var/tmp` to `/var/backups/bunkerweb` because `systemd-tmpfiles` reaps `/var/tmp` after 30 days (silently losing the backup — including the SQLite DB — on a delayed reinstall); `postinstall` restores from the new path and falls back to the legacy `/var/tmp` location. Backups are still written via `install -m 0600 -o root -g root` (atomic) and pre-existing world-readable ones are retro-tightened. Also removed the unreachable RPM `purge)` scriptlet arm (rpm only ever passes `0`/`1`).
- [SECURITY] `api`: the `API_ACL_BOOTSTRAP_FILE` loader now validates a supplied `password_hash`/`password_bcrypt` — it must be a real bcrypt hash meeting the minimum cost (`10`); a weak or malformed hash is ignored and a secure random password is generated instead of being stored verbatim (which let a controlled ACL file install a near-plaintext admin credential).
- [SECURITY] `ui`: extend the CSV/XLSX formula-injection escaping (CWE-1236) to the `\t` (tab) and `\r` (carriage-return) leaders that `defusedcsv` omits — server-side `csv_safe`/`csv_writer` and the client-side `bwCsvSafe` hook now prefix those cells with `'` as well.
- [FEATURE] `scheduler`: new `SCHEDULER_MAX_WORKERS` env var caps the job-executor thread pool to bound DB-pool pressure on shared MariaDB/MySQL/PostgreSQL; auto default tightened from `min(8, cpu*4)` to `min(8, max(2, cpu*2))` and a warning is emitted when the resolved value exceeds `DATABASE_POOL_SIZE` + `DATABASE_POOL_MAX_OVERFLOW`.
- [FEATURE] `ui`: `ADMIN_PASSWORD` now also accepts a pre-hashed bcrypt value (`$2a$`/`$2b$`/`$2y$`), stored as-is so the plaintext never lands in env files or secrets (env create + `OVERRIDE_ADMIN_CREDS` paths only; wizard and profile still take plaintext). The strength policy is skipped for a hash, but a cost factor below `10` is rejected and `10`–`11` logs a warning.
- [BUGFIX] `letsencrypt` (core): fix self-propagating cache poisoning that caused fleet-wide `certbot AccountNotFound`; add CA-agnostic consistency gate (LE + ZeroSSL paths), server-scoped `select_account_id`, auto-purge + re-register when the ACME server reports a pinned `--account` as deleted (stale-account JWS recovery), redacted-value `Configurator` WARN logs.
- [BUGFIX] `letsencrypt`: close the scheduler↔UI cache-row write race — `certbot-renew`/`certbot-new` and the UI heal/delete flow now serialize on one shared `fcntl.flock` (`/var/cache/bunkerweb/letsencrypt/.cache-write.lock`) instead of a UI-only lock, so a renew no longer silently overwrites a concurrent heal (or vice-versa).
- [BUGFIX] `letsencrypt`: route53 certificates issued with explicit AWS access keys now auto-renew — the renew job re-derives the credentials and sets `AWS_CONFIG_FILE` (which `certbot-dns-route53` requires but the blanket `certbot renew` never set). Other DNS providers unaffected.
- [BUGFIX] `installer`: `misc/install-bunkerweb.sh` is now idempotent on re-runs of a testing/dev install — the `force-bad-version` directive is appended to `/etc/dpkg/dpkg.cfg` only when the exact line is absent, so repeated runs no longer duplicate it. The Docker deployment path also warns when the resolved image tag is `dev`, which has no published Docker Hub image and would otherwise yield a compose stack that fails to pull.
- [BUGFIX] `ci`: the install script published to the Testing GitHub release now has its `DEFAULT_BUNKERWEB_VERSION` pinned to `testing` (rewritten before checksum generation, gated on an exactly-one-declaration check), so downloading it from the Testing release defaults to the testing channel instead of the hardcoded stable version.
- [BUGFIX] `ui`: the Setup Wizard now shows a Log Out button when reached while already authenticated (admin created via `ADMIN_PASSWORD` but no UI service configured yet), so the user is no longer stranded on the wizard with no way to end their session.
- [BUGFIX] `limit`: fix spurious `429` over HTTP/3 — HTTP/3 streams were counted in the low `LIMIT_CONN_MAX_HTTP1` zone because its key was keyed on `$http2` alone (empty for HTTP/3 too). Now keyed on `"$http2$http3"`, so each protocol counts against its own limit.
- [BUGFIX] `ui`: cut `/home`, `/reports` and `/bans` load time from seconds to sub-second on Redis-backed setups by pipelining the Python Redis layer — batched `LRANGE`, `SCAN`+`MGET` instead of blocking `KEYS`, pipelined facet/metric reads, and per-request `flask.g` client caching — plus a 30s single-flight cache on home aggregates. The single-flight lock is bypassed when Redis is down, so the degraded instance-API fallback no longer serializes `/home` per worker during an outage.
- [BUGFIX] `ui`: static assets (~70% of UI requests) no longer run the full per-request lifecycle — `before_request` now early-exits for `/css/ /img/ /js/ /json/ /fonts/ /libs/ /locales/` before the cross-process `UIData` file lock, the CSP nonce, and the `get_metadata`/`get_config` DB fan-out. Cuts ~14 DB `SELECT`s per static request to zero and static latency ~7× (56→8 ms p50); CSP headers (after-request nonce fallback), auth, and dynamic pages are unchanged.
- [BUGFIX] `customcert`: drop the 24-hour expiry check — expired or soon-to-expire custom certificates are now accepted and served (operator owns cert lifecycle); the cert is still validated as a parseable X.509.
- [BUGFIX] `database`: scheduler now overrides existing `method=ui`/`method=api` rows so env vars stop being shadowed once a setting was touched in the UI. Stuck rows self-heal on next scheduler reload. Autoconf precedence unchanged; UI→scheduler direction still blocked.
- [BUGFIX] `database`: `save_config` now supplements its prefix-match set with non-draft DB services, so multisite env settings for services created out-of-band (UI/API/autoconf) are no longer dropped as unknown globals.
- [BUGFIX] `ui`: form-builder no longer resubmits default-method values left untouched, so a no-op Save stops creating phantom `method=ui` rows.
- [BUGFIX] `bunkernet` (UI): replace binary "Inactive" with Connected / API unreachable / Not registered + live reason; instance ID masked with reveal toggle and redacted from messages; 5 s ping timeout, disk self-heal so a fresh registration goes Active without a reload.
- [BUGFIX] `mtls`: new `MTLS_URL_n` regex setting enforces mTLS per path instead of site-wide; set `MTLS_VERIFY_CLIENT=optional` and the client certificate is checked in Lua only on matching URIs (invalid regex fails closed).
- [BUGFIX] `ui`/`api`: fix a possible login lockout under bcrypt 5.0.0, which raises a `ValueError` instead of truncating a secret over its 72-byte limit. Password verification now truncates the candidate to 72 bytes (matching how hashes are created), so accounts whose password exceeds 72 bytes — easy with multi-byte characters like accents or emoji — keep working. Setting an over-72-byte password is now rejected up front with a clear message and log across the Setup Wizard, profile page and `ADMIN_PASSWORD`/`API_PASSWORD` env vars (pre-hashed values exempt), and the set-password fields cap input at 72.
- [BUGFIX] `ui`: fix dark/light theme flicker and wrong-theme-on-load. The client no longer re-applies a stale per-browser `localStorage` value after paint, so the server-rendered profile theme is authoritative — no flash, and consistent across devices/browsers (theme now follows the logged-in profile; last toggle wins everywhere). Anonymous pages (login/setup) resolve their theme before first paint via a nonce'd head script honoring the last choice, then the OS `prefers-color-scheme`.
- [BUGFIX] `ui`: fix plugin metrics pages (Bad Behavior, Blacklist) crashing with `can only concatenate str (not "int") to str` on Redis-backed setups — `get_metrics` aggregation now coerces a non-numeric Redis value instead of doing `str += int`. (Fixes #3610)
- [LINUX] Updated NGINX version to v1.30.2 for Fedora 43 and 44 integration now that it is available in the repositories.
- [LINUX] Support Ubuntu 26.04 (Resolute Raccoon): the default `ubuntu` package target now builds on Ubuntu 26.04 against Python 3.14 (`nginx = 1.30.2-1~resolute`); the previous default 24.04 Noble moves to the new `ubuntu-noble` identifier (packagecloud repo `ubuntu/noble`), and 22.04 Jammy (`ubuntu-jammy`) is unchanged.
- [DEPS] Updated lua-resty-string version to v0.18
- [DEPS] Updated coreruleset-v4 version to v4.27.0

## v1.6.11 - 2026/05/25

- [SECURITY] `nginx`: update nginx to 1.30.2 (except for Fedora as it is not yet available) to fix CVE-2026-9256 — a heap buffer overflow in `ngx_http_rewrite_module` with overlapping captures that could lead to worker-process arbitrary code execution.

## v1.6.10 - 2026/05/19

- [SECURITY] `nginx` : update nginx to 1.30.1 to fix various CVEs
- [BUGFIX] `reverseproxy`: pin a `USE_UI=yes` service upstream to HTTP/1.1 so a global `REVERSE_PROXY_HTTP_VERSION=2` no longer locks out the web UI. (Fixes #3550)
- [BUGFIX] `autoconf`: fix Docker/Podman instance discovery looping on `No instance found`. Container conversion no longer assumes the inspect payload exposes `State.Health` (Podman/no-`HEALTHCHECK` may omit it): health falls back to run-state, env parsing is hardened, and the wait loop logs the exception instead of swallowing it.
- [ALL-IN-ONE] Update CrowdSec version to 1.7.8

## v1.6.10~rc7 - 2026/05/15

- [SECURITY] `ui`: neutralize CSV/XLSX formula injection (CWE-1236) in bans and reports exports. Server-side CSV now goes through `defusedcsv` (new pinned dep) and a shared `csv_safe()` helper escapes openpyxl XLSX cells; client-side DataTables `csv`/`excel`/`copy` buttons inherit the same rule via a global `bwCsvSafe` hook in `dataTableInit.js`. Cells whose first character is `= + - @ | %` are prefixed with `'`, and embedded `|` is backslash-escaped.
- [FEATURE] `installer`: `misc/install-bunkerweb.sh` interactive prompts now use a modern inline TUI via [gum](https://github.com/charmbracelet/gum) (`--tui` / `--no-tui` / `BW_INSTALL_TUI`). Three-tier dispatch — gum → whiptail (only if pre-installed) → plain `read` — keeps every host usable.
- [FEATURE] `metrics`/`misc`: `METRICS_MAX_BLOCKED_REQUESTS`, `METRICS_MAX_BLOCKED_REQUESTS_REDIS`, `MAX_LRU_HISTORY`, and `DATASTORE_LRU_SIZE` accept `k`/`m` shorthand.
- [FEATURE] `all-in-one`: embedded Redis now boots from a generated `/var/lib/bunkerweb/redis-runtime.conf` (copy of `/etc/redis.conf` + env-driven defaults for directives the conf is silent about). `.conf` always prevails; env vars `REDIS_MAXMEMORY`, `REDIS_MAXMEMORY_POLICY`, `REDIS_APPENDONLY`, `REDIS_SAVE`/`REDIS_SAVE_<N>` (BunkerWeb multi-value pattern; empty disables RDB) and `REDIS_PASSWORD` (wired to `requirepass`) only fill the gaps. Defaults follow the documented Redis Best Practices.
- [FEATURE] `all-in-one`/`misc`: default `maxmemory-policy` flipped from `allkeys-lru` to `volatile-lru` in the AIO entrypoint, the Linux installer, all bundled compose examples, and the Redis Best Practices docs. Transient counters (rate-limit, bad-behavior) now evict before keys with TTLs that matter for sessions and timed bans; permanent bans (no TTL) are immune.
- [FEATURE] `ui`: align Web UI session handling with the Lua `sessions` plugin three-tier model. `SESSION_LIFETIME_HOURS` (default `12`) now drives a sliding idling TTL refreshed on every request, new `SESSION_ABSOLUTE_HOURS` (default `168` = 7 days) enforces a hard cap regardless of activity, and new `SESSION_ROLLING_HOURS` (default `0` = disabled) optionally regenerates the session ID at a fixed interval. Combined with `volatile-lru`, recently active UI sessions are kept across Redis memory pressure.
- [FEATURE] `installer`: post-install "Next steps" prints the host's real IPv4 instead of the literal `your-server-ip` placeholder. Detection uses `ip route get` (kernel-authoritative outbound source) with RFC1918 → public → `hostname -I` → `ip addr` fallbacks, rejecting loopback and link-local. New `--server-ip <IP>` flag and `SERVER_IP_INPUT` env var override detection; on hosts with multiple global IPv4s, interactive installs show a numbered menu (kernel choice preselected). Placeholder is preserved only when no IPv4 is detectable. (Fixes #3527)
- [BUGFIX] `metrics`: bound per-worker LRU and per-key event-history arrays via new `MAX_LRU_HISTORY` setting (default `1k`) to close OSS RAM leak under high-cardinality block traffic.
- [BUGFIX] `metrics`: lower `METRICS_MAX_BLOCKED_REQUESTS_REDIS` default `100000` → `10k`.
- [BUGFIX] `datastore`: lower shared worker-LRU default `100000` → `1k`, configurable via new `DATASTORE_LRU_SIZE` global setting.
- [BUGFIX] `modsec` : fix memory leak in variables retrieval from modsecurity to lua
- [UI] List pages: unrestricted `10/25/50/100` page-size dropdown, header checkbox selects current page only, with opt-in "Select all N matching" banner so bulk actions cover every page. (Fixes #3513)
- [DEPS] Updated LuaJIT version to v2.1-20260415
- [DEPS] Updated lua-resty-string version to v0.17
- [DEPS] Updated lua-cjson version to v2.1.0.17

## v1.6.10~rc6 - 2026/05/07

- [FEATURE] `misc`: new `MAX_HEADERS` setting (default `100`) caps header lines per request, leveraging the `max_headers` directive shipped with the NGINX 1.30.0 bump.
- [FEATURE] `reverseproxy`: new per-backend `REVERSE_PROXY_HTTP_VERSION` setting (default `1.1`, accepts `1.0`/`1.1`/`2`) lets operators opt the upstream leg onto HTTP/2, leveraging the `proxy_http_version 2` support shipped with the NGINX 1.30.0 bump. The WebSocket branch stays pinned to 1.1 since WS Upgrade is incompatible with HTTP/2 upstream.
- [FEATURE] `templates`: the bundled `ui` and `api` templates now pin `REVERSE_PROXY_KEEPALIVE=yes`, reusing the upstream TCP/TLS connection across admin clicks and API calls for lower click-to-render latency.
- [BUGFIX] `misc`: fix per-service HTTPS handshakes aborting with `no ssl_client_hello_by_lua* defined in server <name>` under `DISABLE_DEFAULT_SERVER_STRICT_SNI=yes` after the rc5 NGINX 1.30.0 bump, by emitting a no-op `ssl_client_hello_by_lua_block` in per-service blocks. Unknown-SNI rejection on the default server is unchanged.
- [BUGFIX] `database`: add a `__del__` safety net on the SQLAlchemy `Database` wrapper so per-job engines dispose cleanly on GC. Without it, scheduler jobs reloaded via `importlib.reload` dropped their pool connections without sending `COM_QUIT` (MariaDB/MySQL) or the protocol `Terminate` (PostgreSQL), producing a burst of `Aborted connection ... (Got an error reading communication packets)` warnings every cycle.
- [PERF] `database`: add 18 missing single-column indexes. (Fixes #3368, addresses #3367)

## v1.6.10~rc5 - 2026/05/06

- [BUGFIX] `modsecurity`/`ui`/`antibot`: stop `USE_MODSECURITY_GLOBAL_CRS=yes` from 403'ing UI POSTs and antibot challenges. Move UI exclusions to phase 1 (so phase-1 CRS rules like `920440` can be disabled), tolerate uppercase hostnames and `:port` in the `Host` chain regex, `re.escape()` hostnames in `antibot.modsec-crs`, and emit `modsecurity off;` on default-server UI proxy locations. Other defenses (limit, badbehavior, crowdsec, allowlists) still run. (Fixes #3118)
- [BUGFIX] `database`: back-fill `bw_settings` defaults from `settings.json` at read time when the catalogue row is missing or has a NULL/empty `default`, so directives like `client_body_timeout` no longer render empty after a desynced upgrade. Logs one WARNING per affected setting. (Fixes #3450)
- [BUGFIX] `errors`: revert the rc4 `return 444;` short-circuit on `@bwerror*` handlers. The deny path already exits via `ngx.exit(get_deny_status())`, so the gate only broke real 4xx/5xx rendering. Use `INTERCEPTED_ERROR_CODES=""` or `ERRORS=` for stealth. (Fixes #3490, reverts #3448)
- [UI] Reports and Bans pages: CSV/Excel exports now include every column and honor the active search and SearchPanes filters. (Fixes #3489)
- [UI] Service edit page: restore non-UI-method settings and template defaults on advanced/raw save so omitted keys can't roll a service back to defaults; raw-mode draft toggle and the `IS_DRAFT=` line stay in sync both ways.
- [LINUX] Support Fedora 44.
- [DEPS] Updated NGINX version to v1.30.0 for all integrations.
- [DEPS] Updated Modsecurity version to v3.0.15.
- [DEPS] Updated Mbed TLS version to v4.1.0.
- [DEPS] Updated libinjection version to v4.0.0.
- [DEPS] Update coreruleset-v4 version to v4.26.0.

## v1.6.10~rc4 - 2026/04/29

- [SECURITY] Harden AIO log wrapper: strip C0/C1 control chars from service output to prevent terminal injection in `docker logs`, disable pathname expansion around `HIDE_SERVICE_LOGS` word splitting, and reject `..` path-traversal segments in `LOG_FILE_PATH` validation.
- [SECURITY] Harden the AIO `logstream.sh` nginx/ModSecurity log forwarder with the same C0/DEL control-character strip as `service-log-wrapper.sh`, so attacker-controlled `access.log`/`error.log`/`modsec_audit.log` content cannot inject ANSI/CSI/OSC escape sequences into `docker logs` output.
- [SECURITY] `errors`: honor `DENY_HTTP_STATUS=444` on `/bwerror*` handlers — close the connection instead of serving the branded BunkerWeb error page. (Fixes #3448)
- [FEATURE] Let's Encrypt: new `LETS_ENCRYPT_MAX_LOG_BACKUPS` global setting (default `50`) caps certbot's own log rotation via `--max-log-backups`, preventing the default 1000-file pile-up in every integration mode.
- [BUGFIX] Throttle repeated Redis-failure logs in `metrics`, `sessions`, and `badbehavior` timer hooks: errors of the same kind now log once then recap with a count at 60s window boundaries instead of flooding the error log on every tick.
- [BUGFIX] Add multisite `SESSIONS_DOMAIN` setting (default empty) that emits a `Domain` attribute on the session cookie per server, allowing antibot/challenge state to be shared across sibling subdomains of the same registrable domain. (Fixes #3415)
- [BUGFIX] Web UI: launch `tmp-gunicorn` with `env -u LOG_FILE_PATH` so the bootstrap UI falls back to its own `tmp-ui.log` instead of colliding with the main UI's `ui.log`.
- [BUGFIX] Fix `securitytxt` RFC 9116 compliance: populate the default `Canonical:` URL (was `https:///.well-known/security.txt`), emit `Expires:` as UTC with a trailing `Z`, rename the field to `Acknowledgments:`, and cache the auto-generated expiry per server so the served file is byte-stable across requests.
- [BUGFIX] Fix `DATABASE_URI` driver injection corrupting hostnames when the host matches the scheme name (e.g. `postgresql://u:p@postgresql:5432/db`). Use SQLAlchemy's `make_url` + `URL.set(drivername=...)` instead of `str.replace` so only the scheme is rewritten. (Fixes #3438)
- [BUGFIX] `badbehavior`: don't increment the counter for already-banned IPs. Log phase fast-paths on `ctx.bw.is_banned`; timer phase re-checks `is_banned()` authoritatively (Redis reachable) before calling `increase()`. (Fixes #3448)
- [BUGFIX] Add `REVERSE_PROXY_MODSECURITY` multisite setting (default `yes`) that emits `modsecurity off;` in the per-URL reverse-proxy `location` block when set to `no`, working around the ModSecurity-nginx connector's full-body buffering that causes OOM on large uploads. (Fixes #3154)
- [UI] Fix "Blocked Requests by Country" map: an off-by-one in `getColor()` plus an HSL-ramp clip to `#000` collapsed every populated country to the same color.
- [UI] Add import/export for custom configurations, with an opt-in `.zip` bundle that lets a service export include its attached custom configurations and re-import them in one shot.
- [AUTOCONF] Fix Kubernetes ingress rules being silently dropped and never recovering when a backend Service isn't visible to a GET at apply time (apiserver watch-vs-GET race seen on AKS). A background worker retries missing backends with exponential backoff and re-triggers the apply once they appear.
- [AUTOCONF] Relax the empty `SERVER_NAME` guard in `Database.save_config` for `autoconf`: if every existing service is autoconf/scheduler-owned, treat the empty list as a legitimate full-teardown and clear the services instead of aborting. Mixed-ownership DBs still abort.
- [AUTOCONF] Add `AUTOCONF_DISABLE_CLEANUP` (default `no`): convert services removed from the orchestrator to draft instead of deleting them, and let the Web UI delete drafted autoconf services.
- [ALL-IN-ONE] Python services (UI, API, scheduler, autoconf) now log to the container's stdout/stderr only. `service-log-wrapper.sh` prefixes each line with `[SERVICE]`, strips control characters, and honors `HIDE_SERVICE_LOGS`; no on-disk files are written. Retention is managed by the container logging driver (`docker logs`, `journald`, ...).
- [CONTRIBUTION] Thank you [harshadkhetpal](https://github.com/harshadkhetpal) for your contribution regarding exception handling in the `autoconf` entrypoint. (#3421)
- [CONTRIBUTION] Thank you [Simonmiz](https://github.com/Simonmiz) for your contribution regarding the `German` translation of the web UI. (#3422)
- [CONTRIBUTION] Thank you [daemon-byte](https://github.com/daemon-byte) for your contribution adding the [Cap.js](https://capjs.js.org/) self-hosted proof-of-work antibot mode. (#3454)

## v1.6.10~rc3 - 2026/04/11

- [API/SECURITY] Fix `PATCH /global_config` accidentally deleting all services, custom configs, and jobs cache.
- [API/SECURITY] Add data-loss guards in `Database.save_config` and `Database.update_external_plugins`: refuse to delete every global setting for a method when the incoming config would wipe every existing row, refuse to cascade-delete plugins when the incoming plugins list is empty, and skip setting/selects/multiselects pruning on same-content plugin reinstalls (detected via checksum comparison) to prevent user-set values from being wiped.
- [SECURITY] Updated coreruleset-v3 version to v3.3.9 (fixes CVE-2026-33691) (Fixes #3402)
- [SECURITY] Updated coreruleset-v4 version to v4.25.0 (fixes CVE-2026-33691) (Fixes #3402)
- [SECURITY] Harden all tar/zip extraction with centralized `safe_tar_extractall`/`safe_zip_extractall` helpers, pre-extraction member validation, and `Path.is_relative_to()` containment checks (mitigates CVE-2025-4517 on Python < 3.13.4).
- [BUGFIX] `Configurator` now supplements its internal server list from the database `Services` table in multisite mode so that autoconf-managed services are recognized even when `SERVER_NAME` hasn't been updated in the variables yet at startup.
- [BUGFIX] Fix `bw_plugin_pages` and `bw_jobs_cache` PostgreSQL table bloat caused by non-deterministic tar archives and unconditional UPDATEs triggering massive TOAST dead tuple accumulation on every scheduler restart.
- [BUGFIX] Fix scheduler memory leak from unbounded job module cache, broken `sys.modules` cleanup, bulk cache loading, and infrequent garbage collection.
- [BUGFIX] Fix `cachestore:set()` silently dropping cache writes in non-cosocket phases due to an incorrect guard.
- [BUGFIX] Fix `cachestore:del_redis()` calling non-existent `clusterstore:del()` method.
- [BUGFIX] Fix metrics Redis sync cascading failures after a mid-cycle connection drop by adding auto-reconnect with circuit-breaker.
- [BUGFIX] Fix dead Redis connections being returned to the keepalive pool by tracking connection health in `clusterstore`.
- [BUGFIX] Move `cachestore:update()` IPC poll from `set_by_lua*` (where `ngx.sleep()` is unavailable) to `access_by_lua*`/`preread_by_lua*` phases, eliminating the `ipc.lua` "could not sleep before retry" warning on every request.
- [UI] Fix multiselect dropdown being clipped in template wizard steps. (Fixes #3401)
- [UI] Fix Reports page IP hit counts decreasing when clicking through to filter by IP: the precomputed Redis facet counts (unfiltered view) included all stored requests, but the streaming path dropped 5xx/3xx requests via an extra `400 <= status < 500 or security_mode == "detect"` filter. (Fixes #3407)
- [API] Fix `update_config_upload` resetting a custom config's service scope to global when the caller did not explicitly request a service move.
- [AUTOCONF] Fix multiple Kubernetes Ingress/Route resources for the same hostname overwriting each other instead of merging their paths into a single service configuration.
- [AUTOCONF] Fix Docker autoconf feedback loop where healthcheck exec events caused endless config regeneration and NGINX reloads by filtering events to container lifecycle actions only.
- [ALL-IN-ONE] Update CrowdSec version to 1.7.7
- [MISC] Update default value for Permissions-Policy header to include additional features (`local-network`, `local-network-access` and `loopback-network`).
- [MISC] Accept `g`/`G` suffix on memory size settings (`WORKERLOCK_MEMORY_SIZE`, `DATASTORE_MEMORY_SIZE`, `CACHESTORE_MEMORY_SIZE`, `CACHESTORE_IPC_MEMORY_SIZE`, `CACHESTORE_MISS_MEMORY_SIZE`, `CACHESTORE_LOCKS_MEMORY_SIZE`, `INTERNALSTORE_MEMORY_SIZE`): values are automatically normalized to megabytes at template rendering time since NGINX's `ngx_parse_size()` only supports `k`/`m` for `lua_shared_dict`.
- [MISC] Allow custom uppercase HTTP methods containing underscores and dashes in `ALLOWED_METHODS` (e.g. `CCM_POST`, `M-SEARCH`) for compatibility with non-standard protocols. (Fixes #3411)
- [MISC] `JobScheduler` tracks per-job failures better

## v1.6.10~rc2 - 2026/03/28

- [BUGFIX] Add `WORKER_SHUTDOWN_TIMEOUT` setting (default `30s`) to force old NGINX workers to terminate after a config reload, preventing unbounded memory growth when workers linger in "shutting down" state. (Fixes #3153)
- [BUGFIX] Fix ModSecurity `REQUEST_HEADERS:Host` and `SERVER_NAME` being empty for HTTP/3 requests, causing custom rules with header matching (including chained rules) to silently fail. Patch the ModSecurity-nginx connector to synthesize the `Host` header from the `:authority` pseudo-header on HTTP/3 connections. (Fixes #3298)
- [BUGFIX] Add `MODSECURITY_SEC_REQUEST_BODY_LIMIT` and `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` settings to decouple ModSecurity body inspection from `MAX_CLIENT_SIZE`, preventing OOM kills on large uploads. Also fix missing `SecRequestBodyLimitAction` and broken unit conversion in global CRS templates. (Fixes #3154)
- [BUGFIX] Add explicit ModSecurity request-body parsing error rules so truncated or malformed bodies are logged consistently and rejected with the correct status when inspection fails.
- [BUGFIX] Clean orphaned NGINX temp files on startup to prevent unbounded disk usage after OOM kills or ungraceful shutdowns.
- [BUGFIX] Fix Post-Quantum Cryptography (PQC) auto-detection failing on OpenSSL 3.5+ because Python's `SSLContext.set_ecdh_curve()` does not recognize hybrid KEM groups like `X25519MLKEM768`. Add subprocess fallback probing `openssl list -kem-algorithms` so that `SSL_ECDH_CURVE=auto` (the default) correctly enables PQC key exchange when the system OpenSSL supports it, with graceful fallback to classical curves when it does not.
- [BUGFIX] Fix BunkerNet `log_stream()` crashing with `attempt to call field 'get_headers' (a nil value)` when reporting blocked IPs in stream (TCP proxy) context, where `ngx.req.get_headers()` is unavailable.
- [BUGFIX] Fix unbanning IPs not working for stream (TCP/UDP) services due to stale local ban cache not being refreshed from Redis after unban. (Fixes #2516)
- [BUGFIX] Fix `ngx.exit(nil)` crash when `DENY_HTTP_STATUS` variable is missing from the internal store. (Fixes #2516)
- [BUGFIX] Fix `robots.txt` and `security.txt` plugins running expensive initialization on every request instead of only on their target URIs, causing severe slowdowns on pages with many parallel assets. (Fixes #3155)
- [BUGFIX] Fix entrypoint spinning at 100% CPU when nginx/supervisord is OOM-killed, by adding process liveness check and stale PID cleanup in the wait loop.
- [BUGFIX] Fix `badbehavior:log()` crash caused by `resty.lock` calling `ngx.sleep()` in `log_by_lua*` context, by skipping the mlcache lock path in non-cosocket phases.
- [BUGFIX] Fix whitelist default-server crash caused by `resty.lock` calling `ngx.sleep()` in `set_by_lua*` context. Use lock-free L1/L2 cache reads in non-cosocket phases instead of silently dropping cached whitelist data. (Fixes #2583)
- [BUGFIX] Fix `is_cosocket_available()` never matching the SSL certificate phase (`"ssl_certificate"` vs actual `"ssl_cert"`), and add missing yieldable phases `server_rewrite`, `ssl_client_hello` and `ssl_session_fetch`.
- [UI] Fix service template switching so the newly selected template applies its defaults immediately while preserving fields already customized by the user. (Fixes #3241)
- [UI] Fix Reports page search not matching on Request ID. The global search field only checked IP, country, method, URL, status, user-agent, reason, and server name, causing searches by Request ID to always return "No matching Reports found" when using the Redis code path.
- [UI] Prevent reload and worker-restart infinite loops in the Web UI when the database is read-only or when configuration flag reset fails.
- [DEPS] Updated NGINX version to v1.28.3 for all integrations.
- [DEPS] Updated LuaJIT version to v2.1-20260311
- [DEPS] Updated Brotli version to v1.2.0
- [DEPS] Updated headers-more-nginx-module version to v0.39

## v1.6.10~rc1 - 2026/03/23

- [SECURITY] Replace Trivy with Docker Scout for container image vulnerability scanning in CI/CD pipeline.
- [UI/SECURITY] Replace unbounded "All" option in DataTable page length menus with capped values (500, 1000) across all pages, and clamp server-side `length`/`start` parameters to prevent OOM from oversized requests.
- [BUGFIX] Disable Gunicorn 25.1.0 control socket to prevent worker deadlock caused by fork in multi-threaded master process (UI, TMP-UI, API).
- [UI] Fix multiselect settings not correctly displaying or applying their values in the template editor and the service creation wizard.
- [UI] Fix multiselect and multivalue settings resetting to default values when all options are unchecked, by preserving empty string as a valid value across Jinja2 rendering, jQuery initialization, and the template editor module.
- [UI] Check database for `USE_REDIS` setting before showing the filesystem session backend warning, so Redis configured via the Web UI is correctly detected.
- [AUTOCONF] Fix Docker socket proxy restarts triggering catastrophic deletion of all instances and services by adding guards in `update_instances()` and `save_config()` to refuse empty-list updates when the database has existing data.
- [AUTOCONF] Fix `_get_controller_containers` and `_get_controller_swarm_services` silently swallowing Docker API errors as empty lists, causing downstream code to treat failures as zero containers.
- [DOCS] Add llms.txt and llms-full.txt generation via MkDocs post-build hook for AI agent documentation consumption, following the llms.txt standard (llmstxt.org).

## v1.6.9 - 2026/03/13

- [SECURITY] Implement `SafeFileSystemCache` for Web UI session storage with token regeneration on privilege changes, preventing session fixation attacks.
- [SECURITY] Sanitize uploaded filenames in the Web UI to strip path separators, null bytes, and control characters, preventing path traversal attacks.
- [SECURITY] Add tar extraction path filtering in `Let's Encrypt` certificate handling to only allow expected directories, preventing path traversal. Add 300s timeout to certificate account registration. Use explicit whitelist for API environment variables. (Fixes #3252)
- [SECURITY] Validate IP addresses and service names across all ban management endpoints (API, Lua, UI, CLI) to prevent invalid data injection. Fix Redis key parsing for service names containing underscores.
- [BUGFIX] Close local database connections before forking worker processes to prevent file descriptor leaks and connection pool corruption.
- [BUGFIX] Fix race condition in instance update logic by using direct SQL `UPDATE` statements instead of ORM session operations.
- [BUGFIX] Ensure thread safety when managing the session factory by moving instance update operations outside the synchronization lock.
- [BUGFIX] Handle empty or unreadable certificates gracefully in Let's Encrypt `retrieve_certificates` and `retrieve_certificates_info` functions to prevent crashes during certificate enumeration.
- [BUGFIX] Enhance error handling for missing server name in SSL certificate functions to avoid crashes when the server name is not yet configured.
- [BUGFIX] Improve backup cleanup logic when replacing destination files to correctly remove leftover backups after a successful replacement.
- [BUGFIX] Mark the Flask session as modified when adding flash messages to ensure session data is correctly persisted across redirects.
- [BUGFIX] Fix Domeneshop DNS provider in the `Let's Encrypt` plugin to use the correct credential keys and ensure proper certificate generation. (Fixes #3056)
- [BUGFIX] Handle file-not-found and OS errors gracefully when archiving plugin UI pages in the database, and skip storing content when tar archiving fails to prevent corrupt data. (Fixes #3297)
- [BUGFIX] Return false instead of a potentially incorrect result when version comparison encounters invalid version strings, preventing spurious update notifications. (Fixes #3259)
- [BUGFIX] Validate gRPC host setting to only accept empty values or properly prefixed `grpc://` / `grpcs://` URIs.
- [BUGFIX] Properly close the database connection when the scheduler stops, and fix configuration generation flag to only reset after a successful reload.
- [BUGFIX] Add backup and rollback mechanism when deploying new configurations to BunkerWeb instances, preventing data loss if the file copy operation fails.
- [BUGFIX] Generate and deploy initial configuration on first start before running plugin jobs, ensuring API endpoints are available when jobs execute.
- [BUGFIX] Skip Content-Security-Policy header override in the antibot plugin when nonces are not available (e.g., HEAD requests), preventing malformed CSP headers.
- [UI] Add confetti animation and visual unlock effect when activating a PRO License Key in the Web UI.
- [UI] Fix service cloning to correctly strip the source service prefix from configuration keys, preventing settings from being ignored during import.
- [UI] Rate-limit worker restarts to prevent excessive restarts when multiple plugin reload triggers fire in quick succession.
- [UI] Fix crashes when CSRF validation or request teardown occurs outside a valid user context, improving stability during edge-case scenarios.
- [API] Add lifespan handler to properly close database connections on shutdown, preventing connection leaks.
- [DOCS] Update documentation and default configurations to remove the deprecated nightly CRS version and ensure full compatibility with CRS v4.
- [DOCS] Update Domeneshop DNS provider credential key names in documentation to match the corrected `client_token`/`client_secret` keys.
- [DOCS] Add documentation for the Cache PRO plugin covering response caching configuration and settings.
- [DEPS] Update coreruleset-v4 version to v4.24.1

## v1.6.9~rc4 - 2026/03/10

- [BUGFIX] Ensure script_nonce is available for security headers to prevent XSS attacks

## v1.6.9~rc3 - 2026/03/06

- [FEATURE] Add field value redaction in Let's Encrypt plugin and update ZeroSSL API key handling to avoid exposing sensitive information in logs and process arguments. (Except in TRACE level logs for debugging purposes) (Fixes #3235, #3237)
- [BUGFIX] Fix issues with the new `multiselect` logic where a custom separator can be used, but the default one (space) was still used if the separator was empty, which caused issues with settings that had an empty string as a value.
- [BUGFIX] Fix issue with the failover not sending the failover configuration if the reload failed, which caused the failover configuration to not be applied until the next successful reload.
- [UI] Set `reuse_port` setting to `False` with gunicorn to avoid issues with workers not starting.
- [UI] Tweak plugins headers style to avoid the text moving the buttons out of the page when the header is too long.
- [UI] Add `MAX_CONTENT_LENGTH` setting to configure the maximum upload size (defaults to 50 MB).
- [UI/API] Add `MAX_REQUESTS` setting to configure Gunicorn max requests before worker restart (defaults to 1000), with `UI_MAX_REQUESTS` / `API_MAX_REQUESTS` as optional overrides.
- [API] Set `reuse_port` setting to `False` with gunicorn to avoid issues with workers not starting.
- [MISC] Enhance version comparison logic in update check
- [MISC] Enhance database connection management with configurable pool reset and session handling
- [MISC] Enhance database configuration options with `DATABASE_POOL_SIZE`, `DATABASE_POOL_MAX_OVERFLOW`, `DATABASE_POOL_TIMEOUT`, `DATABASE_POOL_RECYCLE`, `DATABASE_POOL_PRE_PING`, `DATABASE_POOL_RESET_ON_RETURN`, `DATABASE_RETRY_TIMEOUT`, `DATABASE_REQUEST_RETRY_ATTEMPTS` and `DATABASE_REQUEST_RETRY_DELAY` settings for improved performance, reliability and resilience of database interactions.
- [DEPS] Updated libmaxminddb version to v1.13.3
- [DEPS] Updated luajit2 version to v2.1-20260227
- [DEPS] Update coreruleset-v4 version to v4.24.0

## v1.6.9~rc2 - 2026/02/26

- [FEATURE] Add new `file` setting type to allow users to upload files directly from the web UI and use their content as values for settings.
- [FEATURE] Add `Gandi` as a DNS provider in the `letsencrypt` plugin (Fixes #3184)
- [FEATURE] Add `Hetzner` as a DNS provider in the `letsencrypt` plugin (Fixes #3205)
- [FEATURE] Add certificate authority selection in the `Let's Encrypt` plugin to allow users to choose between `Let's Encrypt` and `ZeroSSL` as the certificate authority for their certificates (Also added ZeroSSL specific settings). (Fixes #2392)
- [FEATURE] Add the possibility to whitelist/blacklist group of countries in the `Country` plugin.
- [BUGFIX] Update reCAPTCHA handling to use ANTIBOT_RECAPTCHA_CLASSIC variable instead of session data to determine whether to use the classic reCAPTCHA response format or the new one, ensuring consistent behavior regardless of session state. (Fixes #2825)
- [BUGFIX] Rename command argument to plugin_command for clarity and to avoid conflicts with other command arguments with bwcli. (Fixes #3222)
- [UI] Add override non-global services functionality in global settings
- [UI] Make data columns in the reports page non orderable to avoid issues (Fixes #3214)
- [UI] Add control socket configuration for gunicorn
- [UI] Enhance multiselect dropdown functionality and update the type of multiple settings to use it
- [API] Add control socket configuration for gunicorn
- [AUTOCONF] Update gateway and ingress status patching to handle multiple IP addresses and Handle NodePort services if a load balancer IP is not available. (Fixes #3216)
- [ALL-IN-ONE] Update CrowdSec version to 1.7.6
- [MISC] Change type of `CUSTOM_SSL_CERT_DATA` and `CUSTOM_SSL_KEY_DATA` settings to `file` to allow users to upload their certificate and key files directly from the web UI.
- [MISC] Update default value for Permissions-Policy header to include an additional feature (`gamepad`).
- [DEPS] Update ApexCharts.js version to v5.6.0
- [DEPS] Update i18next version to v25.8.10
- [DEPS] Updated zlib version to v1.3.2
- [DEPS] Updated libmaxminddb version to v1.13.1
- [CONTRIBUTION] Thank you [Kn-ut99](https://github.com/Kn-ut99) for your contribution regarding the fix of a typo in the `Let's Encrypt` plugin's documentation.

## v1.6.9~rc1 - 2026/02/13

- [FEATURE] Add `ClouDNS` as a DNS provider in the `letsencrypt` plugin (Fixes #3162)
- [FEATURE] Add new `CLIENT_BODY_TIMEOUT`, `CLIENT_HEADER_TIMEOUT`, `KEEPALIVE_TIMEOUT` and `SEND_TIMEOUT` settings to control the corresponding NGINX timeouts, allowing better handling of long-lived connections and preventing unintended timeouts.
- [FEATURE] Add a new `gRPC` plugin to allow proxying gRPC traffic to upstream gRPC services with support for TLS, SNI, custom headers and retry policies.
- [FEATURE] Make it possible to leave HTTP/HTTPS/STREAM/TLS ports empty to not listen on them.
- [BUGFIX] Ensure variables are only added if they are defined in the environment file and are valid key-value pairs to prevent issues with malformed lines in the variables file.
- [BUGFIX] Add API token back for certbot hooks in environment configuration (Fixes #3144)
- [UI] Fix status for PHP plugin to not always be shown as activated (Fixes #3152)
- [UI] Fix dark theme background for datatables actions
- [UI] Make it possible to edit settings with the `wizard` method in the web UI
- [UI] Enhance reports functionality with improved filter handling and data fetching
- [UI] Enhance home dashboard with new IP blocking metrics and improved tooltips
- [API] Fix redis sentinel issue when a password is set on the master node
- [AUTOCONF] Add experimental support for GRPCRoute in the Kubernetes integration to allow routing gRPC traffic based on Kubernetes Gateway API resources.
- [LINUX] Updated NGINX version to v1.28.2 for Fedora 42 and 43 integration
- [MISC] Remove warning for uninitialized variables in default server configuration (as we control the configuration and we know that some variables may be uninitialized in some cases, especially for 400 errors) (Fixes #1963)

## v1.6.8 - 2026/02/13

- [DOCS] Add forward proxy configuration for outgoing traffic (Fixes #2535)
- [DEPS] Update coreruleset-v4 version to v4.23.0
- [DEPS] Updated NGINX version to v1.28.2 (except for Fedora as it is not yet available)

## v1.6.8~rc3 - 2026/02/02

- [FEATURE] Add new `REVERSE_PROXY_REQUEST_BUFFERING` setting to the `Reverse Proxy` plugin to control request body buffering behavior when proxying requests (default: `on`) (Fixes #3108)
- [BUGFIX] Initialize is_whitelisted variable to 'no' in configuration files to avoid spam uninitialized messages in logs (Fixes #1963)
- [BUGFIX] Reorganize insertion logic to prevent foreign key errors and improve order of operations in database when creating/updating plugins (Fixes #3091)
- [UI] Change redirect status code from 302 to 303 in the web UI to follow best practices for redirection after form submissions
- [UI] Fix bug where updating a ban to a custom duration accidentally created a permanent ban (Fixes #3105)
- [UI] Enhance map legend and color ramp for blocked requests visualization (Fixes #3113)
- [UI] Enhance dark mode styles for news card elements
- [UI] Add CIDR annotations support for `FORWARDED_ALLOW_IPS` and `PROXY_ALLOW_IPS` settings and update the default values to common private network ranges
- [API] Add HTTP/2 support in Gunicorn configuration for improved performance and compatibility
- [API] Add CIDR annotations support for `FORWARDED_ALLOW_IPS` and `PROXY_ALLOW_IPS` settings and update the default values to common private network ranges
- [AUTOCONF] Add experimental Gateway API controller support (Gateway/HTTPRoute) and documentation
- [MISC] Update Laurent Minne's blacklist's label and add the new one from [DuggyTuxy Data-Shield IPv4 Blocklist](https://duggytuxy.github.io/)
- [MISC] Add publiccode metadata file for open source compliance

## v1.6.8~rc2 - 2026/01/23

- [FEATURE] Enhance `Let's Encrypt` plugin to support concurrent certificate generation for multiple services via the new `LETS_ENCRYPT_CONCURRENT_REQUESTS` setting (default: `no`), improving efficiency and reducing wait times during bulk operations
- [FEATURE] Add `GoDaddy` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `TransIP` as a DNS provider in the `letsencrypt` plugin (Fixes #3070)
- [FEATURE] Add `Domeneshop` as a DNS provider in the `letsencrypt` plugin (Fixes #3056)
- [FEATURE] Add new `KEEP_CONFIG_ON_RESTART` global setting to control whether a temporary configuration should be generated on each restart or preserve the existing one (default: `no`) (Fixes #3045)
- [BUGFIX] Fix robots.txt and list-based plugins (greylist/whitelist/blacklist/dnsbl) appending duplicate entries on subsequent requests by creating deep copies of internalstore data instead of using shared references (Fixes #3012)
- [UI] Add security mode in services table (Fixes #3058)
- [UI] Implement services import functionality with drag-and-drop support
- [UI] Ensure UI service URL is properly formatted in setup loading route (Fixes #3082)
- [UI] Enhance Redis report querying with filter parsing and chunked retrieval (Fixes #3057)
- [UI] Update ace editor to version 1.43.5
- [LINUX] Enhance Easy Install script to detect if the epel-release should be installed or not for RHEL-family distros
- [DEPS] Updated lua-cjson version to v2.1.0.16
- [CONTRIBUTION] Thank you [rayshoo](https://github.com/rayshoo) for your contribution regarding the `Korean` translation of the web UI.

## v1.6.8~rc1 - 2026/01/19

- [FEATURE] Refactor Templator engine to use Jinja2 for improved templating capabilities and maintainability
- [BUGFIX] Fix Redis database selection in web UI and bwcli by renaming `REDIS_DB` to `REDIS_DATABASE` when fetching the settings
- [BUGFIX] Fix timezone discrepancies when checking for daily PRO plugin updates by normalizing dates to UTC
- [BUGFIX] Fix plugin deletion logic to correctly identify manually installed plugins so they are only removed when explicitly uninstalled
- [UI] Enhance page titles to dynamically reflect current context and navigation state for improved user experience
- [LINUX] Check the installation type in the easy-install script to avoid issues when upgrading from an older version and the installation type is not `all-in-one` or `manager`
- [LINUX] Enhance Easy Install script by adding an option to install a Redis server for data persistence and caching
- [DEPS] Update coreruleset-v3 version to v3.3.8
- [DEPS] Update coreruleset-v4 version to v4.22.0
- [DEPS] Updated luajit2 version to v2.1-20260114
- [DEPS] Update lua-resty-openssl version to v1.7.1

## v1.6.7 - 2026/01/09

- [FEATURE] Enhance SSL/TLS negotiation by implementing dynamic ECDH curve resolution, enabling more flexible and secure key exchange configurations in preparation for post-quantum cryptography (X25519MLKEM768) with OpenSSL 3.5+
- [BUGFIX] Fix wrong modsecurity reason data under heavy load
- [UI] Restrict flash messages containing sensitive information to authenticated users only
- [UI] Enhance breadcrumb navigation and filtering on custom configuration pages for improved user experience
- [LINUX] Drop support of Fedora 41
- [DOCS] Add Easy Resolve PRO plugin video tutorial link to the documentation
- [DEPS] Updated Modsecurity nginx connector version to 1.0.4
- [DEPS] Updated NGINX version to v1.28.1 for all integrations

## v1.6.7~rc2 - 2026/01/07

- [FEATURE] Implement automatic LRU cache eviction in the metrics module to prevent memory exhaustion by purging least-recently-used elements when capacity is reached
- [FEATURE] Optimize Redis connection handling by reusing pooled connections in Lua timers for improved performance and reduced overhead
- [BUGFIX] Fix wrong certificate name checks in Let's Encrypt
- [BUGFIX] Fix issues with Let's Encrypt's HTTP challenge on Linux HA integrations
- [LINUX] Updated NGINX version to v1.28.1 for Fedora 42 and 43 integration
- [ALL-IN-ONE] Update CrowdSec version to 1.7.4
- [DEPS] Updated luajit2 version to v2.1-20251229

## v1.6.7~rc1 - 2025/12/17

- [FEATURE] Refactor logging setup across multiple modules to be able to send logs to a syslog server and have multiple handlers at the same time
- [FEATURE] Allow configuration of whether Base64 decoding should be applied to DNS credentials via the new `LETS_ENCRYPT_DNS_CREDENTIAL_DECODE_BASE64` setting in the `Let's Encrypt` plugin (default is `yes`)
- [FEATURE] Add new `ACCESS_LOG` and `ERROR_LOG` settings to configure access and error log destinations for BunkerWeb's instance
- [FEATURE] Refactor `Auth Basic` plugin so Lua now hashes credentials with salted scrypt (CSPRNG-only) and verifies them in constant time.
- [FEATURE] Updated `Bad Behavior` plugin to automatically apply bans made by the default server globally across all services, enhancing security by ensuring that IPs exhibiting bad behavior are consistently blocked.
- [FEATURE] Add the possibility to have **draft** custom configurations that are not applied to the service until they are explicitly published. Draft custom configurations are indicated in the web UI and can be toggled between draft and online status.
- [FEATURE] Add new `SSL_SESSION_CACHE_SIZE` setting to the SSL plugin to allow configuration of the size of the SSL session cache (e.g., `10m`, `512k`). Setting it to `off` or `none` disables session caching (default is `10m`).
- [FEATURE] Enhance the Antibot plugin to better handle redirection back to the original request path after a successful challenge by checking the `Referer` header, ensuring users are redirected to meaningful content rather than static files or other unintended destinations
- [FEATURE] Add the possibility to tweak custom configurations created from the web UI or API manually
- [FEATURE] Allow customizing plugin execution order via new `PLUGINS_ORDER_*` settings (space-separated plugin IDs; multisite-aware per phase)
- [BUGFIX] Fix issues with the Ingress controller regarding reverse proxy settings when using multiple paths per rule and a template by adjusting the indexing logic to be configurable via the new `KUBERNETES_REVERSE_PROXY_SUFFIX_START` setting (default is `1` to keep backward compatibility)
- [BUGFIX] Escape percentage signs in `DATABASE_URI` for Alembic when using the SQLAlchemy URL configuration to prevent formatting errors during migrations
- [BUGFIX] Fix issues with `Autoconf` controllers persisting old instances after they have been deleted from the orchestrator.
- [UI] Enhance service configuration handling during edits and renames to ensure consistency and prevent data loss
- [UI] Enhance session management with Redis support and configurable session lifetime
- [UI] Renamed "Global Configuration" to "Global Settings" in the web UI for clarity
- [UI] Address CSRF token issues in the web UI when not connecting through BunkerWeb
- [UI] Add the possibility to provide a certificate and a key so that the web UI can be served over HTTPS (without requiring a reverse proxy)
- [UI] Fix occasional flash of the light mode on the loading page when using dark mode
- [API] Refactor rate limiting to be more user-friendly and configurable via settings
- [LINUX] Support Fedora 43
- [LINUX] Update version retrieval for RPM packaging to ensure correct sorting for release candidates
- [DOCS] Add documentation about the new logging settings and how to configure them
- [DOCS] Update database compatibility matrix
- [DOCS] Refactor API documentation to include new API features and improve clarity
- [DOCS] Add documentation about the new "Custom Pages" PRO plugin
- [DOCS] Refactor web UI documentation to improve clarity
- [DEPS] Update lua-resty-session version to v4.1.5
- [DEPS] Update coreruleset-v4 version to v4.21.0
- [DEPS] Updated zlib version to v1.3.1.2

## v1.6.6 - 2025/11/24

- [FEATURE] Implement IP whitelisting checks in badbehavior module to avoid banning whitelisted IPs
- [FEATURE] Enhance default server configuration: when IP is whitelisted, serve the "nothing to see here" page even if the default server is deactivated.
- [BUGFIX] Fix default rate limit for POST /auth endpoint with API service
- [BUGFIX] Fix instant ban when using bad behavior with redis if the ban time is set to 0 (permanent ban)
- [BUGFIX] Fix "no memory" errors on metrics
- [UI] Enhance bad behavior logging and UI actions with additional fields and filtering capabilities
- [UI] Optimize the reports page export functionality for large datasets by implementing server-side processing to handle data exports in manageable chunks, reducing memory usage and improving performance.
- [LINUX] Enhance Easy Install script with manager and worker mode configurations
- [CONTRIBUTION] Thank you @Marvo2011 for your contribution to the `Let's Encrypt` plugin by helping the implementation of the new `Powerdns` DNS provider

## v1.6.6-rc3 - 2025/11/18

- [FEATURE] Start monitoring `405` and `400` http status codes in the requests to be able to see them in the reports page.
- [FEATURE] Refactored `Auth Basic` authentication implementation to enhance security and maintainability by switching password hashing to bcrypt.
- [BUGFIX] Fix `Let's Encrypt` wildcard certificate serving when using `wildcard` mode in multisite setups and the root domain is a part of the `SERVER_NAME` setting of the service.
- [BUGFIX] Fix duplicated id error with ModSecurity rules when two services have the `USE_UI` setting enabled and the `USE_MODSECURITY_GLOBAL_CRS` setting enabled as well.
- [BUGFIX] Ensure the `Limit` plugin ignores global rules when `USE_LIMIT_REQ` is disabled globally so service-specific configs do not get throttled unintentionally.
- [BUGFIX] Ensure HTTP/3 works with the HTTP3 plugin by adding conditional reuseport to QUIC listen directives on the default HTTPS server.
- [UI] Update DataTable initialization to automatically enable state saving for improved user experience.
- [LINUX] Support RHEL 9.7 instead of 9.6
- [LINUX] Support RHEL 10.1 instead of 10.0
- [DOCS] Add live status updates link to README and documentation in multiple languages.
- [DOCS] Fix PDF generation to generate it in english.
- [DOCS] Add documentation about how to setup BunkerWeb as a sidecar in Kubernetes.

## v1.6.6-rc2 - 2025/11/05

- [FEATURE] Refactor `Let's Encrypt` mail handling: validate the configured email and warn if missing/invalid. Use normal registration when valid; otherwise add **--register-unsafely-without-email** to Certbot and log that choice.
- [FEATURE] Add `DuckDNS` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `AUTH_BASIC_ROUNDS` setting to the `authbasic` plugin to configure password hashing strength (default: 656000, range: 1000-999999999).
- [FEATURE] Add new `API` template to easily protect the API service using BunkerWeb.
- [FEATURE] Add new `ANTIBOT_IGNORE_COUNTRY` and `ANTIBOT_ONLY_COUNTRY` to the `Antibot` plugin for country-based challenge prompting/bypassing.
- [FEATURE] Add new `mtls` plugin for mutual TLS client certificate authentication, allowing services to require and verify client certificates against trusted CA bundles with configurable verification modes, chain depth control, and optional header forwarding for downstream authorization.
- [BUGFIX] Update logrotate config to use the right chown when creating the folders/files.
- [UI] Fix confirmation message not showing the right value when removing cache files on the file cache page.
- [UI] Fix filtering on the `Let's Encrypt` custom page
- [UI] Update CSS to fix truncated text in specific lang on the menu
- [AUTOCONF] Implement event debouncing in Docker, Ingress, and Swarm controllers for improved configuration management
- [MISC] Update regex for `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` setting to support human readable values.
- [MISC] Update default value for Permissions-Policy header to include additional features (`private-state-token-issuance` and `private-state-token-redemption`).
- [DEPS] Update coreruleset-v4 version to v4.20.0
- [DEPS] Updated luajit2 version to v2.1-20251030
- [DEPS] Updated lua-resty-core version to v0.1.32
- [DEPS] Updated lua-nginx-module version to v0.10.29
- [DEPS] Updated stream-lua-nginx-module version to v0.0.17
- [DEPS] Update lua-resty-openssl version to v1.7.0

## v1.6.6-rc1 - 2025/10/31

- [FEATURE] Enhance plugin update process with per-plugin commit option and improved error handling
- [FEATURE] Add retry operation in case of memory failure for metrics linked to the `METRICS_MEMORY_MAX_RETRIES`.
- [FEATURE] Refactor wildcard certificate handling in certbot and letsencrypt plugin to improve reliability, performance and user experience
- [FEATURE] Allow edition of API settings in the web UI and of UI settings from the API
- [BUGFIX] Update BunkerWeb integration to use dedicated CrowdSec collection so that CrowdSec now works with the log format used by BunkerWeb.
- [UI] Add [DB-IP](https://db-ip.com/) attribution in the web UI reports page footer
- [UI] Add `RAW` mode when editing/creating templates
- [UI] Enhanced the raw configuration editor with disabled settings highlighting and improved UI elements.
- [UI] Implemented **Ctrl+S** / **Command+S** shortcuts for saving RAW global config / services / custom configurations.
- [UI] Refactor threading to use a shared ThreadPoolExecutor for configuration tasks across routes, preventing gradual RAM growth over time
- [UI] Fix UX issue when a flash message was too big we couldn't remove it.
- [API] fix API authorization to correctly handle root path prefixes in Biscuit guards
- [AUTOCONF] Allow ConfigMap of type "settings" to be applied to services easier.
- [AUTOCONF] Add the possibility to ignore services with a specific annotations when using the Kubernetes integration
- [ALL-IN-ONE] Add Redis data directory creation in entrypoint script to fix redis not being able to start
- [ALL-IN-ONE] Update CrowdSec version to 1.7.3
- [DOCS] Add documentation for persistent data storage in the all-in-one image
- [DOCS] Add database compatibility matrix.
- [DEPS] Updated lua-cjson version to v2.1.0.15
- [DEPS] Update Mbed TLS version to v3.6.5

## v1.6.5 - 2025/10/06

- [FEATURE] Add the possibility use HTTPS with BunkerWeb's internal API
- [FEATURE] Add reason data for bad behavior bans/reports
- [FEATURE] Add session retention configuration via the `DATABASE_MAX_SESSION_AGE_DAYS` setting in the `Database` plugin and automatic cleanup job to purge old UI user sessions from the database
- [BUGFIX] Fix wildcard certification handling when not using the MULTISITE mode in `Let's Encrypt` plugin
- [BUGFIX] Fix suffix handling in `Database` module when dealing with template settings to ensure proper management of settings without suffixes
- [UI] Tweak the bad behavior details to look nice in the report page
- [UI] Prevent renaming of template-based custom configs in update and edit functions for consistency
- [UI] Fix template config not being editable in service easy mode
- [UI] Introduce a `Templates` management page to create, edit, clone and delete service templates.
- [UI] Add new `Template` column in the services page to display the template a service is based on (if any) and allow filtering by template.
- [API] Introduce a dedicated control‑plane service exposing a REST API to programmatically manage BunkerWeb: list/register instances, trigger reload/stop, and manage bans, plugins, jobs, and configurations.
- [MISC] Update default value for Permissions-Policy header to include additional features and remove the deprecated ones
- [DOCS] Add multi-language support to the documentation, including French, German, Spanish and Chinese (Mandarin) translations.
- [DOCS] Add documentation about the possibility to extend bwcli via plugins commands
- [DOCS] Add Docker logging best practices to advanced documentation
- [DEPS] Updated luajit2 version to v2.1-20250826
- [DEPS] Update coreruleset-v4 version to v4.19.0
- [CONTRIBUTION] Thank you [Arakmar](https://github.com/Arakmar) for your contribution regarding the `Let's Encrypt` plugin.
- [CONTRIBUTION] Thank you [tomkolp](https://github.com/tomkolp) for your contribution regarding the `Polish` translation of the web UI.

## v1.6.5-rc3 - 2025/09/16

- [FEATURE] Introduce optional API token authentication to bolster security for BunkerWeb API calls, allowing users to enable token-based access control for enhanced protection against unauthorized requests
- [FEATURE] Add the possibility to ignore IPs in `DNSBL` plugin
- [BUGFIX] Fix lua session handling when using redis
- [BUGFIX] Fix ctx error at startup with `DNSBL` plugin
- [UI] Fix incorrect key used when viewing service details
- [UI] Fix 403 when changing IP address
- [UI] Add the possibility to quickly ban IP addresses from the reports page
- [UI] Fix date sorting in bans and reports pages
- [UI] Add ipaddr.js library for robust IP address validation
- [LINUX] Improve nginx stop and reload handling in BunkerWeb service to use the pid file instead of the `pgrep` command
- [MISC] Update new `reloading` health status for BunkerWeb when NGINX is reloading and handle it in it's healthcheck file
- [MISC] Automatically minify UI CSS files in Images/Packages build process
- [MISC] Add LRU eviction fallback to avoid no memory errors
- [DEPS] Update lua-resty-openssl version to v1.6.4

## v1.6.5-rc2 - 2025/09/11

- [SECURITY] Enforce restrictive umask across scripts and configurations for improved security
- [FEATURE] Add support for new reCAPTCHA version in `Antibot` plugin
- [BUGFIX] Enhance database backup and restore functionality with improved compatibility and options
- [UI] Fix occasional rate limiting when using the web UI by increasing the base limit in its template
- [UI] Fix status code filtering in reports page
- [UI] Fix IPs charts in home page to accurately reflect data
- [ALL-IN-ONE] Update CrowdSec version to 1.7.0
- [ALL-IN-ONE] Add support for disabling specific CrowdSec parsers
- [MISC] Automatically minify loading, errors and antibot HTML files in Images/Packages build process
- [DEPS] Update lua-resty-session version to v4.1.4
- [DEPS] Update lua-resty-openssl version to v1.6.3
- [DEPS] Update coreruleset-v4 version to v4.18.0

## v1.6.5-rc1 - 2025/08/30

- [FEATURE] Enhance update-check job to utilize cached GitHub release data and improve error handling
- [BUGFIX] Update default algorithm for Let's Encrypt's `RFC2136` DNS provider from HMAC-SHA512 to HMAC-MD5
- [BUGFIX] Fix issue with loading environment variables in the `robotstxt` plugin
- [UI] Always display all multiple settings to avoid confusion
- [UI] Update step navigation buttons to use visually-hidden class for better accessibility
- [UI] Fixed an issue where certain settings were reset when editing a service based on a template
- [UI] Fixed an issue where non-template custom configurations were removed when editing a service using a template
- [UI] Add Free Trial promotion card to pro.html for non-pro users
- [UI] Add Force update button on PRO page to force the download of PRO plugins without checking for updates.
- [LINUX] Add upgrade capability to the easy-install script for seamless in-place updates
- [LINUX] Fix logrotation of certbot logs, they know gets automatically deleted after 7 days

## v1.6.4 - 2025/08/18

- [SECURITY] Fix open-redirection vulnerability in the Web UI regarding the `next` parameter in the loading process ([CVE-2025-8066](https://github.com/bunkerity/bunkerweb/security/advisories/GHSA-xxx9-3fh5-g585)).
- [FEATURE] Enhance `ModSecurity` plugin to support human-readable size values for request body limits (requests without files)
- [BUGFIX] Fix limit zones for HTTP/3 connections in `limitconn.conf` to ensure proper connection limiting for HTTP/3 requests.
- [LINUX] Support RHEL 10.0
- [LINUX] Support Debian 13 (Trixie)

## v1.6.3 - 2025/08/08

- [FEATURE] Enhance `Redirect` plugin to support multiple source/destination paths
- [FEATURE] Enhance `Antibot` CAPTCHA functionality with customizable character set via the `ANTIBOT_CAPTCHA_ALPHABET` setting, allowing users to define a custom alphabet for CAPTCHA generation.
- [BUGFIX] Fix connection error shenanigans regarding the `Let's Encrypt` plugin when generating wildcard domains by adding the `--expand` flag to the certbot command.
- [BUGFIX] Fix errors with `PostgreSQL` database, ensuring that suffixes are stored as integers for consistency.
- [UI] Always display the selected service and selected type when editing/creating a custom configuration
- [UI] Add global configuration fetching functionality to easy mode
- [UI] Fix metrics retrieval in the web UI to ensure that metrics are correctly displayed and updated
- [UI] Fix 500 error with TMP-UI fallback
- [LINUX] Add installation type to the post-install script to allow users to choose among `all-in-one` (Full installation), `manager` (Scheduler and UI), `worker` (BunkerWeb only), `scheduler` (Scheduler only), and `ui` (UI only) installation types.
- [ALL-IN-ONE] In entrypoint script, create redis directory if it does not exist to avoid issues with Redis not starting properly.
- [DEPS] Update coreruleset-v4 version to v4.17.1
- [CONTRIBUTION] Thank you [Arakmar](https://github.com/Arakmar) for your contribution regarding the web UI's `reports` page.

## v1.6.3-rc3 - 2025/07/30

- [FEATURE] Add the possibility to add headers and a footers to the `robots.txt` file using the `ROBOTSTXT_HEADER` and `ROBOTSTXT_FOOTER` settings. (Can be Base64 encoded)
- [FEATURE] Add `domainoffensive.de` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `Dynu` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add a reason when a request is rate-limited in the `Rate Limiting` plugin, allowing users to understand why their request was blocked.
- [BUGFIX] Fix HTTP/3 not working on default server as the `reuseport` directive was missing in the `default-server-http.conf` file.
- [UI] Fix missing settings when cloning a service in the web UI
- [UI] De-duplicate metrics about requests on the home page to avoid counting the same request multiple times
- [UI] Enhance plugin filtering to avoid two plugins being displayed at the same time when filtering by name
- [UI] Enhance keywords search in the settings UI to make it more intuitive and user-friendly
- [DEPS] Update lua-resty-session version to v4.1.3
- [DEPS] Update lua-resty-redis version to v0.33
- [CONTRIBUTION] Thank you [Michal-Koeckeis-Fresel](https://github.com/Michal-Koeckeis-Fresel) for your contribution to the `Let's Encrypt` plugin.
- [CONTRIBUTION] Thank you [killmasta93](https://github.com/killmasta93) for your contribution regarding the integrations examples.

## v1.6.3-rc2 - 2025/07/29

- [FEATURE] Update Laurent Minne's blacklist URL to the new one: <https://github.com/duggytuxy/Data-Shield_IPv4_Blocklist>
- [BUGFIX] Fix errors with the `Custom SSL certificate` job when a lot of environment variables are set in the scheduler.
- [BUGFIX] Fix shenanigans regarding external/PRO plugins in Linux integration.
- [UI] Add PRO activation step in the setup wizard to allow users to activate the PRO version during the initial setup.
- [UI] Simplify configuration step in setup wizard by adding a new `Advanced settings` section to allow users to configure advanced settings like `SERVER_NAME`, and the `Let's Encrypt` plugin.
- [UI] Add a new alias to the `TOTP_SECRETS` environment variable: `TOTP_ENCRYPTION_KEYS` to make more sense in the context of the TOTP feature.
- [UI] Add a force recheck PRO plugins button in the web UI to allow users to force a recheck of the PRO plugins status.
- [LINUX] Add CrowdSec automatic installation/configuration in the easy-install script for Linux distributions.
- [ALL-IN-ONE] Update CrowdSec to version v1.6.11.

## v1.6.3-rc1 - 2025/07/19

- [FEATURE] Add `BunnyNet` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add new `robotstxt` plugin to manage the robots.txt file from settings and serve it
- [BUGFIX] Update scheduler environment variables handling to avoid issues when there are too many environment variables set.
- [BUGFIX] Fix `Let's Encrypt` credential files being removed upon reload of the scheduler creating issues with the certificate renewal.
- [BUGFIX] Change `BAD_BEHAVIOR_BAN_SCOPE` setting context from `multisite` to `global`.
- [BUGFIX] Update template data handling to use template_data instead of template when updating external plugins.
- [BUGFIX] Fix unban functionality to correctly handle global bans in the web UI.
- [UI] Fix shenanigans when fetching the latest version in the web UI.
- [UI] Fix the fact that the "global" choice wasn't categorized as is in the web UI when editing a custom configuration.
- [UI] Fix multivalue toggle button functionality and transition effects
- [UI] Enhance ModSecurity Reporting: Add Anomaly Score Handling
- [UI] Improve multiple setting handling in plugin settings template for better UI interaction (always show the first group, hide others by default)
- [LINUX] Drop support of Fedora 40
- [MISC] Enhance plugin command execution with error handling and available commands listing
- [MISC] Streamline ban management by utilizing utility functions for adding and removing bans
- [MISC] Reorder session data retrieval in antibot access method for improved clarity and flow
- [DOCS] Update error handling documentation to clarify custom error page placement and ROOT_FOLDER settings.
- [DEPS] Updated NGINX version to 1.28.0 for Fedora integration now that it is available in the repositories.

## v1.6.2 - 2025/07/08

- [SECURITY] Introduce ModSecurity exclusion rules targeting the password input upon login, preventing false-positive blocks on valid complex passwords while preserving strict overall request inspection.
- [SECURITY] Add new ModSecurity exclusion rule to prevent false positives on the `/instances/new` endpoint, specifically for the `hostname` argument, ensuring that legitimate requests are not blocked while maintaining security.
- [FEATURE] Refactor download scripts to canonicalize and deduplicate URLs before fetching and implement smarter cache management for improved efficiency
- [FEATURE] Implement Redis-backed metrics storage and optimize retrieval workflows for faster, more reliable performance
- [FEATURE] Add support for custom Let's Encrypt profiles and log profile changes during renewal
- [UI] Add "Go Back" button functionality in unauthorized page
- [UI] Improve dynamic translation handling and update chart rendering on theme and language changes
- [UI] Add an optional /healthcheck endpoint to the web UI for health monitoring, which can be enabled via the `ENABLE_HEALTHCHECK` setting (default is `no`)
- [UI] Enhance log file handling and display Let's Encrypt logs
- [ALL-IN-ONE] Update CrowdSec to version v1.6.9
- [MISC] Enhance logging to differentiate between allowed and denied access based on whitelist status
- [DOCS] Add documentation about [Valkey](https://valkey.io/) support alongside [Redis](https://redis.io/) for data persistence and caching in BunkerWeb
- [DEPS] Update coreruleset-v4 version to v4.16.0
- [DEPS] Update Mbed TLS version to v3.6.4
- [DEPS] Update Ace editor version to 1.43.1
- [DEPS] Update i18next version to v25.3.0
- [DEPS] Update i18next browser languageDetector extension version to v8.2.0
- [DEPS] Update DOMPurify version to 3.2.6
- [DEPS] Update ApexCharts.js version to v4.7.0

## v1.6.2-rc7 - 2025/06/25

- [FEATURE] Introduce a new `number` setting type with built-in numeric validation and enhanced rendering in the web UI.
- [FEATURE] Introduce a new `multivalue` setting type with customizable separator and validation, enhancing user experience for multi-value inputs in the web UI.
- [BUGFIX] Add a conditional `proxy_hide_header` rule for the `Upgrade` header to preserve WebSocket connections in the `Reverse Proxy` plugin, preventing issues with WebSocket connections when the `REVERSE_PROXY_HIDE_HEADERS` setting is used.
- [BUGFIX] Correct the Logs page copy-to-clipboard button so it reliably copies selected log entries.
- [BUGFIX] Fix issues with database backup when using MySQL and MariaDB if the database's size is larger than 1GB, ensuring that the backup process can handle larger databases without errors.
- [MISC] Switch the `Bad Behavior` plugin to use the new numeric `BAD_BEHAVIOR_BAN_TIME` setting by updating the permanent ban value from `-1` to `0`.
- [CONTRIBUTION] Thank you @Michal-Koeckeis-Fresel for the optimizations regarding the web UI fonts and geoip data loading, which significantly improves the performance of the web UI and the new dhparam file to respect the latest security standards.

## v1.6.2-rc6 - 2025/06/20

- [SECURITY] Make sure the files/dirs in /usr/share/bunkerweb have the appropriate permissions to prevent unauthorized access to sensitive files on Linux integration
- [BUGFIX] Ensure template defaults settings are correctly retrieved by jobs and templates.
- [BUGFIX] No longer completely delete all PRO plugins data upon PRO deactivation, allowing for easier reactivation without losing data.
- [BUGFIX] Enhance cache robustness by using dict.get() for lookups to avoid KeyError exceptions during cache operations.

## v1.6.2-rc5 - 2025/06/16

- [SECURITY] Refactor permissions in BunkerWeb files to ensure that only the necessary files are readable/writable/executable by the user running the service, enhancing security and preventing unauthorized access to sensitive files.
- [FEATURE] Add new `LETS_ENCRYPT_PASSTHROUGH` setting to the `Let's Encrypt` plugin to allow passing through the Let's Encrypt challenge requests to the upstream server (default is `no`)
- [BUGFIX] Ensure jobs correctly retrieve multisite settings when a service uses its default value while the global setting is overridden, preventing configuration mismatches.
- [UI] Fix i18n shenanigans in services page and in dataTables
- [UI] Fix plugins delete button not working
- [LINUX] Make sure that the NGINX service is disabled every time in the post-install script to avoid issues with the NGINX service being started when it shouldn't be

## v1.6.2-rc4 - 2025/06/12

- [FEATURE] Introduce `multiselect` setting type, enabling users to choose multiple options from a configurable list
- [FEATURE] Add new `BLACKLIST_COMMUNITY_LISTS` setting to the `blacklist` plugin, allowing users to choose which community blocklists to use for blacklisting
- [FEATURE] Add new `REVERSE_PROXY_HIDE_HEADERS` setting to the `Reverse Proxy` plugin, allowing users to specify a list of HTTP headers to hide from clients when received from the proxied resource (values for proxy_hide_header directive).
- [MISC] Greatly improve scheduler's performance by optimizing the way it handles environment variables and settings, reducing the number of database queries and improving overall efficiency
- [MISC] Optimize variable loading during the init phase to improve startup performance
- [DEPS] Update coreruleset-v4 version to v4.15.0
- [DEPS] Update lua-resty-session version to 4.1.2
- [DEPS] Update LuaJIT version to v2.1-20250529
- [CONTRIBUTION] Thank you @Ablablab for your contribution to the `Headers` plugin
- [CONTRIBUTION] Thank you @sachin-vcs for your contribution to the `Let's Encrypt` plugin by helping the implementation of the new `Njalla` DNS provider

## v1.6.2-rc3 - 2025/06/06

- [FEATURE] Add request ID to error pages, logs and display it in UI reports for easier tracking of issues
- [FEATURE] Add support for Docker secrets in all services
- [FEATURE] Add more data to ModSecurity reports
- [FEATURE] Add new `LETS_ENCRYPT_MAX_RETRIES` setting to the `Let's Encrypt` plugin to configure how many times certificate generation should be retried with Let's Encrypt (default is 0, meaning no retries)
- [BUGFIX] Refactor CLI command handling to support additional arguments
- [UI] Add clear notifications feature to both UI and backend for improved notification management
- [UI] Improve plugin navigation by displaying plugins as a vertical list on the left side of the card, replacing the dropdown combobox
- [UI] Display a small "enabled/disabled" icon next to each plugin name in the plugin sidebar and menu to indicate whether the plugin is active (e.g., show if Reverse Proxy is enabled)
- [UI] Update QR code generation to use PilImage and output JPEG format for improved compatibility
- [UI] Add a modal to update ban durations, with support for localization
- [UI] Add system memory usage monitoring to the home page dashboard for real-time insights
- [UI] Add a more robust system when showing reports and bans data to avoid potential XSS vulnerabilities
- [UI] Refactor the data display on the report page for a more user-friendly experience
- [UI] Add quick actions for bans back
- [UI] Enhance reset button visibility and tooltip handling across various settings templates
- [UI] Add the possibility to delete cache files
- [LINUX] Provide an interactive installer script for BunkerWeb that guides users through setup options
- [ALL-IN-ONE] Fully integrate CrowdSec in the all-in-one image
- [ALL-IN-ONE] Fully integrate Redis in the all-in-one image (activated by default)
- [MISC] Refactor template rendering for improved performance and efficiency
- [DOCS] Update the documentation about the `all-in-one` image to include the new features and improvements, also move it to its own section
- [DEPS] Updated NGINX version to 1.28.0 (except for Fedora as it is not yet available)
- [CONTRIBUTION] Thank you @lenglet-k for your contribution to the Ingress controller
- [CONTRIBUTION] Thank you @kovacs-andras for your contribution to the PRO urls in the documentation
- [CONTRIBUTION] Thank you @mevenG for your contribution to the README file

## v1.6.2-rc2 - 2025/05/19

- [FEATURE] Add the possibility to choose a profile when generating certificates with Let's Encrypt using the `LETS_ENCRYPT_PROFILE` setting (`classic` (default), `tlsserver` for server-only validation, and `shortlived` for reduced 7-day validity) to provide flexibility in certificate configuration based on security requirements
- [FEATURE] Add the possibility to declare custom certificates and keys data as plaintext as well as base64-encoded data in the `customcert` plugin using the `CUSTOM_SSL_CERT_DATA` and `CUSTOM_SSL_KEY_DATA` settings
- [FEATURE] Add `IONOS` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` setting to control if underscores in headers should be allowed or not in the `Reverse Proxy` plugin (default is `no`)
- [FEATURE] Add `LETS_ENCRYPT_CUSTOM_PROFILE` setting to allow setting a custom profile for the `Let's Encrypt` plugin
- [FEATURE] Add `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` setting to allow disabling the public suffixes check in the `Let's Encrypt` plugin (default is `yes`)
- [FEATURE] Add permanent ban feature to `badbehavior` plugin, web UI and bwcli
- [BUGFIX] Fix draft services deletion when editing the global config in the web UI
- [BUGFIX] Enhance the `Let's Encrypt` plugin's Cloudflare Provider with default values and validation for credentials to avoid having to set all of them all the time (`api_token` or `email` and `api_key`)
- [BUGFIX] Remove settings form input sanitization as it was creating issues when saving settings in the web UI
- [BUGFIX] Exclude the RFC2136 DNS provider from the base64 encoding validation for credential items in the `letsencrypt` plugin to prevent issues with the `secret` field being detected as base64 encoded
- [BUGFIX] Avoid redirecting clients when they match an ignore list item in `antibot` plugin
- [BUGFIX] Avoid always trying to regenerate a Let's Encrypt certificate that was using the staging production over and over at every restart
- [UI] Fix shenanigans when editing a service in easy mode
- [UI] Fix false positive with the newer CRS version (v4.13.0) on the web UI when fetching fonts
- [UI] Add reset functionality to settings with UI updates for input, checkbox, and select elements
- [UI] Fix LEDNS credential handling in setup wizard and reset button visibility in settings templates
- [UI] Update time formatting in requests chart to use 12-hour format in home page
- [UI] Introduce multi‑language support in the web UI: `ar`, `bn`, `en`, `es`, `fr`, `hi`, `pt`, `ru`, `ur`, `zh`, `de`, `it` — covering the world’s top 10 and Europe’s top 5 languages.
- [UI] Refactor TOTP Pretty key generation to avoid separating the parts with a `-` character (this was causing issues with some QR code readers)
- [UI] Add the possibility to manually delete Let's Encrypt certificates in the web UI
- [UI] Refactor bans management to process the data on the serverSide like done with the reports
- [UI] Update apexcharts.js to version 4.6.0
- [UI] Update ace editor to version 1.40.1
- [UI] Update DOMPurify to version 3.2.5
- [UI] Integrate Biscuit authentication and key management
- [AUTOCONF] (Re) Remove possible infinite loop in Kubernetes integration
- [LINUX] Support Fedora 42
- [MISC] Add algorithm normalization for self-signed certificate generation to avoid regenerating the certificate if the algorithm is already the right one but the setting is not set to the same value
- [MISC] Refactor the way we fetch the entire config from the database to avoid issues with default values and multiple settings in the lua code
- [MISC] Add new container security using docker scout in CI/CD pipeline
- [MISC] Add warning for RHEL users regarding external database client installation and remove dependency on `mysql` and `postgresql` packages in the RHEL fpm file (it was causing issues when `mariadb` was installed)
- [DEPS] Update coreruleset-v4 version to v4.14.0
- [DEPS] Update lua-resty-openssl version to v1.6.1
- [DEPS] Update lua-resty-session version to v4.1.1
- [CONTRIBUTION] Thank you @nimro27 for your contribution to the Ingress controller (#2141 and #2143)
- [CONTRIBUTION] Thank you @TomVivant for your contribution to the `letsencrypt` plugin (#2149)
- [CONTRIBUTION] Thank you @wiseweb-works for your contribution to the `web UI` by adding the Turkish language (#2204)
- [CONTRIBUTION] Thank you @HongyiHank for your contribution to the `web UI` by adding the Traditional Chinese language and double checking the Simplified Chinese language (#2226)

## v1.6.2-rc1 - 2025/03/29

- [FEATURE] Enhance `SSL` plugin configuration with customizable cipher levels `modern`, `intermediate`, and `old` for better control over SSL/TLS settings and the ability to set a custom cipher list
- [FEATURE] Add the possibility to ignore `URI`, `IP`, `reverse DNS`, `ASN`, and `User-Agent` in the `Antibot` plugin
- [FEATURE] Add the possibility to configure the algorithm used when generating the `self-signed` certificate in the `Self-signed certificate` plugin (default is `ec-prime256v1`)
- [FEATURE] Add `Infomaniak` as a DNS provider in the `letsencrypt` plugin
- [BUGFIX] Fix database migration issues when upgrading from older versions to v1.6.1-rc1 with a PostgreSQL database
- [BUGFIX] Fix shenanigans with templates in the web UI when editing/creating a service using the easy mode
- [BUGFIX] Improve database table existence checks and error handling in scripts to avoid errors when the LANG is not en_US.UTF-8
- [BUGFIX] Fix `Country` plugin regex to avoid false positives and deduplicate entries in the lua code
- [BUGFIX] Fix `Let's Encrypt` clear old certificates logic to avoid deleting the wrong certificates
- [UI] The temporary web UI will now accept X-Forwarded-For headers to allow the use of a reverse proxy in front of it
- [UI] Persist DataTable page length in localStorage for consistent user experience.
- [UI] Fix 2FA setup page QR code not being scannable when using the dark mode
- [UI] Update latest stable release only if available to avoid unnecessary updates prompting
- [UI] Fix correct key retrieval for `Redis` metrics
- [UI] Enhance report data formatting and error handling in reports module
- [UI] Templates are now listed in an appropriate order in the web UI when creating a new service in easy mode (`low` -> `medium` -> `high` -> `custom`)
- [UI] Refactor easy mode to improve the user experience and make it more intuitive
- [AUTOCONF] Remove possible infinite loop in Kubernetes integration
- [LINUX] Fix NGINX service not being disabled correctly in the post-install script
- [ALL-IN-ONE] Enhance supervisord configuration to ensure proper startup and shutdown of all services in the all-in-one image
- [ALL-IN-ONE] Improve logging mechanism in the all-in-one image to ensure that logs are properly captured and displayed
- [MISC] Add the possibility to use the less secure `dns_cloudflare_email` and `dns_cloudflare_api_key` credentials in the `letsencrypt` plugin for Cloudflare DNS provider
- [MISC] Update regex in the `Self-signed certificate` plugin for subject validation so we don't have to always start with `/CN=`
- [MISC] Update regex in the `Security.txt` plugin to support both HTTP and HTTPS URLs and add an helper function to convert HTTP URLs to HTTPS
- [MISC] Update regex in the `SSL` plugin to support older HTTPS protocols
- [MISC] Make the default certificate more secure by using the `secp384r1` curve and the `sha384` hash algorithm instead of the `secp256r1` curve and the `sha256` hash algorithm
- [DOCS] Enhance documentation about `all-in-one` image
- [DOCS] Refactor the settings documentation to make it more consistent and easier to read, it is now renamed to `Features`
- [DEPS] Add lua-upstream-nginx-module
- [DEPS] Update lua-resty-redis version to v0.32
- [DEPS] Update ngx_devel_kit version to v0.3.4
- [DEPS] Update mbedtls version to v3.6.3

## v1.6.1 - 2025/03/15

- [FEATURE] Add a new `all-in-one` image for BunkerWeb that includes all the services in one image (BunkerWeb, Scheduler, Autoconf, and UI)
- [FEATURE] Add `CrowdSec` as a core plugin
- [BUGFIX] Enhance Alembic configuration to support database URIs args
- [BUGFIX] Made `SERVER_NAME` setting's regex more permissive (removed the duplication check)
- [BUGFIX] Add selective table support in `Backup` plugin to avoid issues when restoring the database
- [UI] Enhance ban handling with improved validation and informative responses for ban scope and service
- [UI] Improve plugin page template handling logic
- [UI] Add a failover message reporting
- [UI] Prevent interference with newsletter form checkbox click handler
- [MISC] Improve update check output formatting for better readability
- [MISC] Enhance `Let's Encrypt` DNS credential handling to support base64-encoded values, while also refining credential item processing to handle escape sequences and improve data integrity.
- [DOCS] Document how to use BunkerWeb with and existing Ingress controller in Kubernetes
- [DOCS] Add documentation about new `all-in-one` image for BunkerWeb in the Docker section of the Integrations page
- [DOCS] Edit documentation about thew `User Manager` PRO plugin

## v1.6.1-rc3 - 2025/03/05

- [FEATURE] Enhance ban management with service-specific options and UI improvements
- [FEATURE] Add `BAD_BEHAVIOR_BAN_SCOPE` setting to control the scope of the ban when using the `Bad Behavior` plugin (default is `service`) - before the bans were global
- [FEATURE] Add verbose logging option for certbot commands based on log level (when set to `DEBUG`)
- [FEATURE] Enhance `bwcli` rendering and added support for new service-specific ban options
- [BUGFIX] Fix issue where Redis Server returns a `NOPERM` error, ensuring proper handling and preventing 500 errors in the web UI
- [AUTOCONF] Add missing `redis` dependency
- [MISC] improve Redis data handling and error logging in CLI and routes
- [DEPS] Updated coreruleset-v4 version to v4.12.0

## v1.6.1-rc2 - 2025/02/27

- [FEATURE] Add `PROXY_BUFFER_SIZE` and `PROXY_BUFFERS` settings to control the proxy buffer size and the number of buffers in `multisite` mode
- [BUGFIX] Fix shenanigans with settings' plugin_id when updating the config
- [BUGFIX] Fix rare error where "python3" is not found in docker images
- [BUGFIX] Fix jobs runs excess cleanup method in Database
- [UI] Introduced a visual label in the UI to clearly mark service settings that were cloned from the original.
- [UI] Added support for custom plugins: developers can now create hooks and blueprints to override existing functionalities, not just a plugin page.
- [DEPS] Updated ModSecurity version to v3.0.14

## v1.6.1-rc1 - 2025/02/20

- [FEATURE] Add `deSEC` DNS provider support in `letsencrypt` plugin
- [BUGFIX] Fix ModSecurity false positive on the web UI when the `UI_HOST` setting contains an IP address
- [BUGFIX] Fix ModSecurity false positive when the web UI `SERVER_NAME` is set to an IP address
- [BUGFIX] Fix PRO activation not working in the web UI
- [BUGFIX] Fix log extraction was not working in the web UI when specific conditions were met (invalid UTF-8 characters)
- [BUGFIX] Fix database migration logic to handle `dev` and `testing` versions
- [BUGFIX] Fix web UI waiting for temporary web UI to stop indefinitely in some cases
- [UI] Enhance UX here and there
- [UI] Add an instance hostname validation in the `instances` page when adding a new instance
- [UI] It is now possible to edit services created with the `autoconf` method
- [UI] It is now possible to change the theme even if the database is in read-only mode
- [UI] Added an auto-hide functionality to informative messages in the UI
- [MISC] Update regex for `SERVER_NAME` to improve accuracy and avoid issues
- [MISC] Revamped DNS credential validation to minimize configuration errors and enhance overall reliability.

## v1.6.0 - 2025/02/14

- [FEATURE] Add mCaptcha antibot mode
- [FEATURE] Add `USE_MODSECURITY_GLOBAL_CRS` setting to ModSecurity plugin to allow using the global CRS instead of the service CRS, which is useful to accelerate the configuration generation when you have a lot of services
- [BUGFIX] Fix CRS plugins not being included correctly in ModSecurity configuration
- [UI] Add caching for GitHub buttons to improve performance
- [UI] Fix shenanigans with multiples
- [AUTOCONF] Increase retry limit and improve stability of Kubernetes watch stream
- [DEPS] Updated NGINX version to 1.26.3
- [DEPS] Updated lua-resty-openssl version to 1.5.2

## v1.6.0-rc4 - 2025/01/29

- [BUGFIX] Fix shenanigans with the configuration being wiped after a restart
- [BUGFIX] Fix shenanigans with cache files being deleted for no reason
- [BUGFIX] Refactor condition checks in Database class to avoid default value check when a multiple has a suffix so that it still saves important values
- [DOCKER] Update Dockerfiles to change user home directories and set shell to nologin for autoconf, scheduler, and ui users
- [DEPS] Updated coreruleset-v4 version to v4.11.0

## v1.6.0-rc3 - 2025/01/26

- [FEATURE] Update BunkerNet's logic to send reports in bulk instead of one by one
- [UI] Add support page for easy logs and configuration sharing while anonymizing sensitive data
- [AUTOCONF] Add the possibility to add/override settings via ConfigMap in Kubernetes using the `bunkerweb.io/CONFIG_TYPE=settings` annotation
- [LINUX] Support Fedora 41

## v1.6.0-rc2 - 2025/01/21

- [FEATURE] Add extra validation of certificates in `customcert` plugin
- [FEATURE] Introduce new `SSL` plugin to manage SSL/TLS settings without tweaking the `misc` plugin
- [FEATURE] Add `stream` support in `Kubernetes` integration
- [FEATURE] Renamed the `MODSECURITY_CRS_PLUGIN_URLS` setting to `MODSECURITY_CRS_PLUGINS` to make it more consistent as the setting now accepts plugin names directly as well as URLs and automatically downloads them
- [FEATURE] Add `plugin_list` command to `bwcli` for listing available plugins and their commands
- [BUGFIX] Whitelisting a client no longer bypasses https redirect settings as the `ssl` plugin is now executed before the `whitelist` plugin
- [UI] Fixed condition when validating the setup wizard form when a custom certificate is used
- [DOCS] Added Swarm deprecated notice in the documentation
- [DEPS] Added Brotli v1.1.0 dependency for ngx_brotli
- [DEPS] Updated headers-more-nginx-module version to v0.37
- [DEPS] Updated libinjection to latest commit on main branch
- [DEPS] Updated libmaxminddb version to v1.12.2
- [DEPS] Updated luajit2 version to v2.1-20250117
- [DEPS] Updated lua-nginx-module version to v0.10.28
- [DEPS] Updated lua-resty-core version to v0.1.31
- [DEPS] Updated lua-resty-dns version to v0.23
- [DEPS] Updated lua-resty-redis version to v0.31
- [DEPS] Updated ngx_brotli to latest commit on master branch
- [DEPS] Updated stream-lua-nginx-module version to v0.0.16

## v1.6.0-rc1 - 2025/01/10

- [DEPRECATION] Remove `X-XSS-Protection` header from the `header` plugin as it is deprecated
- [FEATURE] Update regex for cookie flags validation to allow additional attributes
- [FEATURE] Add health check endpoint and integrate it into the scheduler for instance status monitoring
- [FEATURE] Add country tracking to bans data
- [FEATURE] Refactored the way the database migrations are handled to make it more reliable and faster using alembic
- [FEATURE] Add configurable limit for SecRequestBodyNoFilesLimit in ModSecurity via the `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` setting
- [FEATURE] Add multi-user support in `Auth basic` plugin
- [FEATURE] Add support for TCP toggle listening in server-stream configuration (now UDP doesn't replace TCP when activated)
- [FEATURE] Made `LISTEN_STREAM_PORT` and `LISTEN_STREAM_PORT_SSL` settings multiples to allow listening on multiple ports
- [BUGFIX] Increase string length for service_id and id columns in database models to avoid issues with long service names
- [BUGFIX] Fix shenanigans with setup wizard when a reverse proxy was already configured
- [UI] Add `CHECK_PRIVATE_IP` configuration to manage session IP address changes for private networks
- [UI] Implement `ALWAYS_REMEMBER` functionality for session persistence in login
- [UI] Add temporary UI service to show errors that occurred if any while web UI was starting up
- [LINUX] Support Fedora 40 back and temporarily put aside Fedora 41 (there are issues when building the images)
- [DEPS] Updated coreruleset-v4 version to v4.10.0
- [DEPS] Updated libmaxminddb version to v1.12.1

## v1.6.0-beta - 2024/12/10

- [FEATURE] Add support for the Coreruleset plugins via the USE_MODSECURITY_CRS_PLUGINS and the MODSECURITY_CRS_PLUGIN_URLS settings (it automatically downloads and installs the plugins like with BunkerWeb's external plugins). plugins can also be added manually via custom configuration files
- [FEATURE] Add X_DNS_PREFETCH_CONTROL setting to control the DNS prefetching behavior via the X-DNS-Prefetch-Control header (default is off)
- [FEATURE] Add new `securitytxt` plugin to manage the security.txt file from settings and serve it
- [FEATURE] Add new `REVERSE_PROXY_PASS_REQUEST_BODY` setting to control if the request body should be passed to the upstream server (default is yes)
- [FEATURE] Jobs now have an history which the size can be controlled via the `DATABASE_MAX_JOBS_RUNS` setting (default is 10000) and it will be possible to see it in the web UI in a future release
- [FEATURE] Add support for HTTP/3 connections limiting via the `HTTP3_CONNECTIONS_LIMIT` setting (default is 100) in the `limit` plugin
- [FEATURE] Add new templating feature to allow to quickly override the default values of settings and custom configurations. You can also precise steps to follow in the UI to help the user configure services.
- [FEATURE] Optimized the way the scheduler sends the configuration to the instances to make it faster and more reliable using a ThreadPoolExecutor
- [FEATURE] Add the possibility to set a custom timezone for every service via the `TZ` environment variable (will apply to the logs and all date fields stored in the database). If not set, it will use the local timezone of the server.
- [FEATURE] Add the possibility to run plugins job in async mode to avoid running them in order in the scheduler by setting the `async` key to `true` in the plugin job configuration (default is `false`)
- [FEATURE] Add Let's Encrypt DNS challenges support !
- [FEATURE] Add new `REMOTE_PHP_PORT` setting to control the port used by the remote PHP feature (default is 9000)
- [UI] Start refactoring the UI to make it more modular and easier to maintain
- [UI] Add a `remember me` feature to the login page so that the user can stay logged in for a longer period of time (expires after 31 days)
- [UI] Add new `TOTP_SECRETS` setting to encrypt the TOTP secrets in the database (if not set, we generate a random amount of secrets via passlib.totp) - ⚠ We highly recommend setting this setting to a custom value to prevent the secrets from being erased when the volumes are deleted
- [UI] Start adding roles and permissions to the UI to allow different users to have different permissions in a multi-user environment for the near future
- [UI] Made 2FA feature more user-friendly and added recovery codes in case of lost access to the 2FA device
- [UI] Refactored the way we handle logs in the UI to make it so that it no longer relies on Integration specific logics and instead always reads the files present in the `/var/log/bunkerweb` folder
- [AUTOCONF] Add new `NAMESPACES` environment variable to allow setting the namespaces to watch for the autoconf feature which makes it possible to use multiple autoconf instances in the same cluster while keeping the configuration separated
- [AUTOCONF] Add new `USE_KUBERNETES_FQDN` environment variable to allow using the full qualified domain name of the services in Kubernetes instead of the ip address for the hostname of instances (default is yes)
- [SCHEDULER] Refactor the scheduler to use the `BUNKERWEB_INSTANCES` (previously known as `OVERRIDE_INSTANCES`) environment variable instead of an integration specific system
- [LINUX] Support Fedora 41 and drop support of Fedora 40
- [MISC] Review security headers in the `headers` plugin to improve security
- [MISC] Updated context of `realip`'s `USE_PROXY_PROTOCOL` setting to `global` as it was always applied globally even if set only on a service
- [DOCS] Updated docs for all new features and changes
- [DEPS] Updated lua-resty-core version to v0.1.30
- [DEPS] Updated lua-resty-lrucache version to v0.15
- [DEPS] Updated LuaJIT version to v2.1-20241113
- [DEPS] Updated Mbed TLS version to v3.6.2
- [DEPS] Updated coreruleset-v4 version to v4.9.0

## v1.5.12 - 2024/11/27

- [SECURITY] Fix CVE-2024-53264
- [UI] Fix issues in several pages because of a wrong key being used to fetch the data

## v1.5.11 - 2024/11/10

- [BUGFIX] Fix INTERCEPTED_ERROR_CODES to allow empty value
- [UI] Fix missing settings when a service is published online
- [UI] Fix instances always down in instances page
- [AUTOCONF] Fix BW env vars not retrieved
- [AUTOCONF] Fix deadlock on k8s events when there is no ingress
- [LINUX] Increase default worker dict size to avoid crash on RPI
- [MISC] Add WORKERLOCK_MEMORY_SIZE setting for worker dict size
- [MISC] Add API_TIMEOUT and API_READ_TIMEOUT settings to control API timeouts
- [DEPS] Updated coreruleset-v4 version to v4.8.0
- [DEPS] Updated coreruleset-v3 version to v3.3.7

## v1.5.10 - 2024/09/17

- [BUGFIX] Add HTTP3 specific modsec rule in web UI to avoid false positives
- [BUGFIX] Fix missing scheduler logs in Linux integration
- [BUGFIX] Add missing REPORT HTTP method to ALLOWED_METHODS setting
- [UI] Fix setup wizard bug related to certificate
- [UI] Fix bug when adding more than 3 reverse proxies URLs
- [UI] Fix wrong type for REVERSE_PROXY_SSL_SNI_NAME setting
- [DEPS] Updated NGINX version to v1.26.2
- [DEPS] Updated LuaJIT version to v2.1-20240815
- [DEPS] Updated libmaxminddb version to v1.11.0
- [DEPS] Updated lua-cjson to latest commit for the version v2.1.0.14
- [DEPS] Updated lua-nginx-module version to v0.10.27
- [DEPS] Updated lua-resty-core version to v0.1.29
- [DEPS] Updated lua-resty-lrucache version to v0.14
- [DEPS] Updated lua-resty-openssl version to v1.5.1
- [DEPS] Updated lua-resty-signal version to v0.04
- [DEPS] Updated lua-resty-string version to v0.16
- [DEPS] Updated stream-lua-nginx-module version to v0.0.15
- [DEPS] Updated coreruleset-v4 version to v4.6.0
- [DEPS] Updated coreruleset-v3 version to v3.3.6
- [DEPS] Updated ModSecurity version to v3.0.13
- [DEPS] Start managing Mbed TLS as a dependency for ModSecurity (v3.6.1)

## v1.5.9 - 2024/07/24

- [SECURITY] Update security headers in default pages and error pages for improved security
- [FEATURE] Add REVERSE_PROXY_SSL_SNI and REVERSE_PROXY_SSL_SNI_NAME to support SNI-based upstreams
- [BUGFIX] Fix compatibility issues with mysql 8.4+ version and the `backup` plugin by adding the `mariadb-connector-c` dependency to the scheduler Dockerfile (on alpine)
- [BUGFIX] Fix potential issues with multiple settings in helpers.load_variables when multiple settings have the same suffix (the issue is only present in future external plugins)
- [BUGFIX] Fix issues with kubernetes integration when were setting a global multisite setting it was not applied to the services
- [UI] Update web UI setup wizard to handle when a reverse proxy already exists but no admin user is configured
- [UI] Fix issues with multiple settings on the global_config not being able to be deleted in specific cases
- [AUTOCONF] Fix issues with globally set settings overridden by default values not being saved correctly in database
- [LINUX] Update Linux repository to repo.bunkerweb.io
- [DEPS] Updated LuaJIT version to v2.1-20240626
- [DEPS] Updated coreruleset-v4 version to v4.5.0

## v1.5.8 - 2024/06/19

- [FEATURE] Add nightly build of the OWASP coreruleset that are automatically downloaded and updated
- [FEATURE] Enhance security on error pages, default server page and loading page by adding a custom `Content-Security-Policy` header with nonces and removing the `Server` header
- [FEATURE] Add new DATABASE_URI_READONLY setting to allow setting up a fallback read-only database URI in case the main database URI is not available
- [FEATURE] Add automatic fallback to either read-only on the primary database or to the read-only database URI when the main database URI is not available and automatically switch back to the main database URI when it becomes available again
- [FEATURE] Add experimental support of HTTP/3 (QUIC)
- [FEATURE] Optimize the way the scheduler handles jobs and the way the jobs are executed
- [FEATURE] Optimize the way the cache files are being refreshed from the database
- [FEATURE] Add failover logic in case the NGINX configuration is not valid to fallback to the previous configuration and log the error to prevent the service from being stopped
- [BUGFIX] Fix potential errors when upgrading from a previous version
- [BUGFIX] Fix rare bug on the web UI when editing the SERVER_NAME setting of a service
- [BUGFIX] Fix potential race conditions between the autoconf and the scheduler waiting for each other indefinitely
- [BUGFIX] Fix Let's Encrypt certificate renewal when a certificate date changes by forcing the renewal
- [BUGFIX] Fix issues with k8s integration and the save_config.py script
- [UI] Force HTTPS on setup wizard
- [UI] Fallback to self-signed certificate when UI is installed with setup wizard and let's encrypt is not used
- [UI] Force HTTPS even if UI is installed in advanced mode
- [UI] Add OVERRIDE_ADMIN_CREDS environment variable to allow overriding the default admin credentials even if an admin user already exists
- [UI] Optimize the way the UI handles the requests and the responses
- [AUTOCONF] Refactor Autoconf config parsing and saving logic so that it doesn't override the scheduler or UI config every time
- [LINUX] Support Fedora 40 and drop support of Fedora 39
- [MISC] Update logger format and datefmt for better readability
- [DEPS] Updated NGINX version to v1.26.1
- [DEPS] Updated stream-lua-nginx-module version to the latest commit to incorporate the latest changes and fixes for NGINX v1.26
- [DEPS] Updated coreruleset-v4 version to v4.3.0
- [DEPS] Updated lua-resty-openssl version to v1.4.0

## v1.5.7 - 2024/05/14

- [FEATURE] Add backup plugin to backup and restore easily the database
- [FEATURE] Add LETS_ENCRYPT_CLEAR_OLD_CERTS setting to control if old certificates should be removed when generating Let's Encrypt certificates (default is no)
- [FEATURE] Add DISABLE_DEFAULT_SERVER_STRICT_SNI setting to allow/block requests when SNI is unknown or unset (default is no)
- [BUGFIX] Fix rare error when the cache is not properly initialized and jobs are executed
- [BUGFIX] Fix bug when downloading new mmdb files
- [BUGFIX] Remove potential false positives with ModSecurity on the jobs page of the web UI
- [BUGFIX] Fix bwcli not working with Redis sentinel
- [BUGFIX] Fix potential issues when removing the bunkerweb Linux package
- [BUGFIX] Fix bug when antibot is enabled and User-Agent or IP address has changed
- [UI] General : fix tooltip crop because of overflow
- [UI] General : fix select setting crop because of overflow and check if select is out of viewport to determine visible position
- [UI] General : show logs on UI when pre rendering issue
- [UI] General : Improve UI performance by using multiple workers for the web server and reducing the number of times we prompt a loading page
- [UI] General : handle word breaks on dynamic text content
- [UI] General : fix overflow issue with tables on Safari
- [UI] General : fix static resources issue with firefox leading to loop requests
- [UI] Global config : fix script error while fragment relate to a missing plugin
- [UI] Global config / services page : filtering settings now open plugin select to highlight remaining plugin
- [UI] Global config / services page : add combobox on plugin select open to search a plugin quick
- [UI] Global config / services page : add order for settings to always respect the order defined in the plugin
- [UI] Services page : show any invalid setting value on setting modal and disabled save if case
- [UI] Reporting page : fix missing data and add new ones
- [UI] Account page : keep license key form even if pro register to easy update
- [UI] Wizard : Add the possibility to still configure reverse proxy even if an admin user already exists
- [AUTOCONF] Speedup autoconf process when we have multiple events in short period of time
- [LINUX] Support Ubuntu 24.04 (Noble)
- [LINUX] Support RHEL 9.4 instead of 9.3
- [LINUX] Support hot reload with systemctl reload
- [MISC] Drop support of ansible and vagrant integrations
- [MISC] Support custom bwcli commands using plugins
- [MISC] Add Docker labels in autoconf, bw, scheduler, and ui Dockerfiles
- [DOCUMENTATION] Add upgrade procedure for 1.5.7+
- [DOCUMENTATION] Rename Migrating section to Upgrading
- [DEPS] Update Python base Docker image to version 3.12.3-alpine3.19
- [DEPS] Updated LuaJIT version to v2.1-20240314
- [DEPS] Updated lua-resty-openssl version to 1.3.1
- [DEPS] Updated coreruleset-v4 version to v4.2.0

## v1.5.6 - 2024/03/25

- [FEATURE] Add setting REDIS_SSL_VERIFY to activate/disable the SSL certificate verification when using Redis
- [FEATURE] Add Redis Sentinel fallback to master automatically if no slaves are available
- [FEATURE] Add Redis Sentinel support for bwcli
- [FEATURE] Add new Metrics core plugin that will allow metrics collection and retrieval of internal metrics
- [FEATURE] Add setting DATABASE_LOG_LEVEL to control SQLAlchemy loggers separately from the main one
- [FEATURE] Add whitelist check for the default-server as well
- [FEATURE] Add the possibility to choose between the coreruleset v3 and v4 that will be used by ModSecurity (default is v3)
- [FEATURE] Add the TIMERS_LOG_LEVEL setting to control the log level of the lua timers
- [FEATURE] Add pro version management to core plugins, the scheduler and the web UI
- [FEATURE] Add REVERSE_PROXY_CUSTOM_HOST setting to set a custom Host header when using reverse proxy
- [BUGFIX] Fix issues with the antibot feature ([#866](https://github.com/bunkerity/bunkerweb/issues/866), [#870](https://github.com/bunkerity/bunkerweb/issues/870))
- [BUGFIX] Fix Bad behavior whitelist check in access phase
- [BUGFIX] Fix ModSecurity FP on antibot page
- [BUGFIX] Fix Whitelist core plugin missing a check for empty server_name in multisite mode
- [BUGFIX] Fix Templator missing some common configs
- [BUGFIX] Database update with external plugins reupload
- [BUGFIX] UI delete or edit multiple setting
- [UI] New : add bans management page in the web UI
- [UI] New : add blocked requests page in the web UI
- [UI] New : some core plugins pages in the web UI
- [UI] General : enhance the Content-Security-Policy header in the web UI
- [UI] General : dark mode enhancement
- [UI] General : add visual feedback when filtering is matching nothing
- [UI] General : blog news working and add dynamic banner news
- [UI] Global config page : Add multisite edit, add context filter
- [UI] Global config / Service page : remove tabs for select and enhance filtering (plugin name, multiple settings and context now includes)
- [UI] Service page : add the possibility to clone a service in the web UI
- [UI] Service page : add the possibility to set a service as draft in the web UI
- [UI] Service page : add services filter when at least 4 services
- [UI] Configs page : add path filtering related to config presence, remove service when config is root only
- [UI] Pro license : add home card, show pro plugins on menu and plugins page, resume in account page, alert in case issue with license usage
- [UI] Log page : enhance UX
- [LINUX] Support RHEL 9.3
- [LINUX] Add logrotate support for the logs
- [MISC] Add a better custom certificate cache handling
- [MISC] Updated Linux base images in Dockerfiles
- [MISC] Add recommended dialects to databases string
- [MISC] Refine the data sent in the anonymous reporting feature and move the setting and the job to the "jobs" plugin
- [MISC] BunkerWeb will now load the default loading page even on 404 errors when generating the configuration
- [MISC] Update database schema to support the new pro version and optimize it
- [MISC] Refactor SSL/TLS logics to make it more consistent
- [MISC] Use ECDSA key instead of RSA for selfsigned/default/fallback certificates
- [MISC] Refactor certbot-new job to optimize the certbot requests
- [MISC] Refactor jobs utils to make it more consistent
- [MISC] Review jobs and utils to make it more consistent and better in general
- [MISC] Change BunkerWeb base Docker image to nginx:1.24.0-alpine-slim
- [DOCUMENTATION] Update web UI's setup wizard instructions in the documentation
- [DOCUMENTATION] Update plugins documentation to reflect the new plugin system
- [DOCUMENTATION] Update ModSecurity documentation to reflect the new changes in the Security Tuning section
- [DOCUMENTATION] Add pro version documentation
- [DEPS] Updated stream-lua-nginx-module to v0.0.14
- [DEPS] Updated lua-nginx-module version to v0.10.26
- [DEPS] Updated libmaxminddb version to v1.9.1
- [DEPS] Updated lua-resty-core to v0.1.28
- [DEPS] Updated zlib version to v1.3.1
- [DEPS] Updated ModSecurity version to v3.0.12
- [DEPS] Updated coreruleset version to v3.3.5
- [DEPS] Added coreruleset version v4.1.0
- [DEPS] Updated lua-resty-mlcache version to v2.7.0
- [DEPS] Updated lua-resty-openssl version to v1.2.1
- [DEPS] Updated lua-resty-http version to v0.17.2

## v1.5.5 - 2024/01/12

- [FEATURE] Add Anonymous reporting feature
- [FEATURE] Add support for fallback Referrer-Policies
- [FEATURE] Add 2FA support to web UI
- [FEATURE] Add username and password management to web UI
- [FEATURE] Add setting REVERSE_PROXY_INCLUDES to manually add "include" directives in the reverse proxies
- [FEATURE] Add support for Redis Sentinel
- [FEATURE] Add support for tls in Ingress definition
- [BUGFIX] Fix issues with the database when upgrading from one version to a newer one
- [BUGFIX] Fix ModSecurity-nginx to make it work with brotli
- [BUGFIX] Remove certbot renew delay causing errors on k8s
- [BUGFIX] Fix missing custom modsec files when BW instances change
- [BUGFIX] Fix inconsistency on config changes when using Redis
- [BUGFIX] Fix web UI not working when using / URL
- [MISC] Fallback to default HTTPS certificate to prevent errors
- [MISC] Various internal improvements in LUA code
- [MISC] Check nginx configuration before reload
- [MISC] Updated Python Docker image to 3.12.1-alpine3.18 in Dockerfiles
- [DEPS] Updated ModSecurity to v3.0.11

## v1.5.4 - 2023/12/05

- [BUGFIX] Fix issues with the Linux integration and external databases
- [BUGFIX] Fix scheduler trying to connect to Docker socket in k8s and swarm
- [UI] Add an optional setup wizard for the web UI
- [LINUX] Support Debian 12, Fedora 39 and RHEL 8.9
- [DOCKER] Handle start and stop event of BunkerWeb with the scheduler
- [MISC] Refactor database session handling to make it more stable with SQLite
- [MISC] Add conditional block for open file cache in nginx config
- [MISC] Updated core dependencies
- [MISC] Updated python dependencies
- [MISC] Updated Python Docker image to 3.12.0-alpine3.18 in Dockerfiles

## v1.5.3 - 2023/10/30

- [SECURITY] Init work on OpenSSF best practices
- [BUGFIX] Fix BunkerWeb not loading his own settings after a docker restart
- [BUGFIX] Fix Custom configs not following the service name after an update on the UI
- [BUGFIX] Fix UI clearing configs folder at startup
- [BUGFIX] Fix Database not clearing old services when not using multisite
- [BUGFIX] Fix UI using the wrong database when generating the new config when using an external database
- [BUGFIX] Small fixes on linux paths creating unnecessary folders
- [BUGFIX] Fix ACME renewal fails on redirection enabled Service
- [BUGFIX] Fix errors when using a server name with multiple values in web UI
- [BUGFIX] Fix error when deleting a service that have custom configs on web UI
- [BUGFIX] Fix rare bug where database is locked
- [MISC] Updated core dependencies
- [MISC] Updated self-signed job to regenerate the cert if the subject or the expiration date has changed
- [MISC] Jobs that download files from urls will now remove old cached files if urls are empty
- [MISC] Replaced gevent with gthread in UI for security reasons
- [MISC] Add HTML sanitization when injecting code in pages in the UI
- [MISC] Optimize the way the UI handles services creation and edition
- [MISC] Optimize certbot renew script to renew all domains in one command
- [MISC] Use capability instead of sudo in Linux

## v1.5.2 - 2023/09/10

- [BUGFIX] Fix UI fetching only default values from the database (fixes no trash button too)
- [BUGFIX] Fix infinite loop when using autoconf
- [BUGFIX] Fix BunkerWeb fails to start after reboot on Fedora and Rhel
- [BUGFIX] Fix logs page not working in UI on Linux integrations
- [BUGFIX] Fix settings regex that had issues in general and with the UI
- [BUGFIX] Fix scheduler error with external plugins when reloading
- [BUGFIX] Fix permissions with folders in linux integrations
- [MISC] Push Docker images to GitHub packages (ghcr.io repository)
- [MISC] Improved CI/CD
- [MISC] Updated python dependencies
- [MISC] Updated Python Docker image to 3.11.5-alpine in Dockerfiles
- [MISC] Add support for ModSecurity JSON LogFormat
- [MISC] Updated OWASP coreruleset to 3.3.5

## v1.5.1 - 2023/08/08

- [FEATURE] Add Turnstile antibot mode
- [FEATURE] Add more CORS headers
- [FEATURE] Add KEEP_UPSTREAM_HEADERS to preserve headers when using reverse proxy
- [FEATURE] Add the possibility to download the different lists and plugins from a local file (like the blacklist)
- [FEATURE] External plugins can now be downloaded from a tar.gz and tar.xz file as well as zip
- [FEATURE] Add X-Forwarded-Prefix header when using reverse proxy
- [FEATURE] Add REDIRECT_TO_STATUS_CODE to choose status code 301 or 302 when redirecting
- [BUGFIX] New version checker in logs displays "404 not found"
- [BUGFIX] New version checker in UI
- [BUGFIX] Only get the right keys from plugin.json files when importing plugins
- [BUGFIX] Remove external resources for Google fonts in UI
- [BUGFIX] Support multiple plugin uploads in one zip when using the UI
- [BUGFIX] Variable being ignored instead of saved in the database when value is empty
- [BUGFIX] ALLOWED_METHODS regex working with LOCK/UNLOCK methods
- [BUGFIX] Custom certificate bug after the refactoring
- [BUGFIX] Wrong variables in header phase (fix CORS feature too)
- [BUGFIX] UI not working in Ubuntu (python zope module)
- [BUGFIX] Patch ModSecurity to run it after LUA code (should fix whitelist problems)
- [BUGFIX] Custom configurations from env were not being deleted properly
- [BUGFIX] Missing concepts image not displayed in the documentation
- [BUGFIX] Scheduler not picking up new instances IPs in autoconf modes
- [BUGFIX] Autoconf deadlock in k8s
- [BUGFIX] Missing HTTP and HTTPS ports for temp nginx
- [BUGFIX] Infinite loop when sessions is not valid
- [BUGFIX] Missing valid LE certificates in edge cases
- [BUGFIX] Wrong service namespace in k8s
- [BUGFIX] DNS_RESOLVERS regex not accepting hostnames
- [PERFORMANCE] Reduce CPU and RAM usage of scheduler
- [PERFORMANCE] Cache ngx.ctx instead of loading it each time
- [PERFORMANCE] Use per-worker LRU cache for common RO LUA values
- [MISC] Add LOG_LEVEL=warning for docker socket proxy in docs, examples and boilerplates
- [MISC] Temp remove VMWare provider for Vagrant integration
- [MISC] Remove X-Script-Name header and ABSOLUTE_URI variable when using UI
- [MISC] Move logs to /var/log/bunkerweb folder
- [MISC] Reduce "Got an error reading communication packets" warnings in mariadb/mysql
- [DOCUMENTATION] Add timezone information
- [DOCUMENTATION] Add timezone informat

## v1.5.0 - 2023/05/23

- Refactoring of almost all the components of the project
- Dedicated scheduler service to manage jobs and configuration
- Store configuration in a database backend
- Improved web UI and make it working with all integrations
- Improved internal LUA code
- Improved internal cache of BW
- Add Redis support when using clustered integrations
- Add RHEL integration
- Add Vagrant integration
- Init support of generic TCP/UDP (stream)
- Init support of IPv6
- Improved CI/CD : UI tests, core tests and release automation
- Reduce Docker images size
- Fix and improved core plugins : antibot, cors, dnsbl, ...
- Use PCRE regex instead of LUA patterns
- Connectivity tests at startup/reload with logging

## v1.5.0-beta - 2023/05/02

- Refactoring of almost all the components of the project
- Dedicated scheduler service to manage jobs and configuration
- Store configuration in a database backend
- Improved web UI and make it working with all integrations
- Improved internal LUA code
- Improved internal cache of BW
- Add Redis support when using clustered integrations
- Add RHEL integration
- Add Vagrant integration
- Init support of generic TCP/UDP (stream)
- Init support of IPv6
- Improved CI/CD : UI tests, core tests and release automation
- Reduce Docker images size
- Fix and improved core plugins : antibot, cors, dnsbl, ...
- Use PCRE regex instead of LUA patterns
- Connectivity tests at startup/reload with logging

## v1.4.8 - 2023/04/05

- Fix UI bug related to multiple settings
- Increase check reload interval in UI to avoid rate limit
- Fix Let's Encrypt error when using auth basic
- Fix wrong setting name in realip job (again)
- Fix blog posts retrieval in the UI
- Fix missing logs for UI
- Fix error log if BunkerNet ip list is empty
- Updated python dependencies
- Gunicorn will now show the logs in the console for the UI
- BunkerNet job will now create the ip list file at the beginning of the job to avoid errors

## v1.4.7 - 2023/02/27

- Fix DISABLE_DEFAULT_SERVER=yes not working with HTTPS (again)
- Fix wrong setting name in realip job
- Fix whitelisting not working with modsecurity

## v1.4.6 - 2023/02/14

- Fix error in the UI when a service have multiple domains
- Fix bwcli bans command
- Fix documentation about Linux Fedora install
- Fix DISABLE_DEFAULT_SERVER=yes not working with HTTPS
- Add INTERCEPTED_ERROR_CODES setting

## v1.4.5 - 2022/11/26

- Fix bwcli syntax error
- Fix UI not working using Linux integration
- Fix missing openssl dep in autoconf
- Fix typo in selfsigned job

## v1.4.4 - 2022/11/10

- Fix k8s controller not watching the events when there is an exception
- Fix python dependencies bug in CentOS and Fedora
- Fix incorrect log when reloading nginx using Linux integration
- Fix UI dev mode, production mode is now the default
- Fix wrong exposed port in the UI container
- Fix endless loading in the UI
- Fix \*_CUSTOM_CONF_\* dissapear when jobs are executed
- Fix various typos in documentation
- Fix warning about StartLimitIntervalSec directive when using Linux
- Fix incorrect log when issuing certbot renew
- Fix certbot renew error when using Linux or Docker integration
- Add greylist core feature
- Add BLACKLIST_IGNORE_\* settings
- Add automatic change of SecRequestBodyLimit modsec directive based on MAX_CLIENT_SIZE setting
- Add MODSECURITY_SEC_RULE_ENGINE and MODSECURITY_SEC_AUDIT_LOG_PARTS settings
- Add manual ban and get bans to the API/CLI
- Add Brawdunoir community example
- Improve core plugins order and add documentation about it
- Improve overall documentation
- Improve CI/CD

## v1.4.3 - 2022/08/26

- Fix various documentation errors/typos and add various enhancements
- Fix ui.env not read when using Linux integration
- Fix wrong variables.env path when using Linux integration
- Fix missing default server when TEMP_NGINX=yes
- Fix check if BunkerNet is activated on default server
- Fix request crash when mmdb lookup fails
- Fix bad behavior trigger when request is whitelisted
- Fix bad behavior not triggered when request is on default server
- Fix BW overriding config when config is already present
- Add Ansible integration in beta
- Add \*_CUSTOM_CONF_\* setting to automatically add custom config files from setting value
- Add DENY_HTTP_STATUS setting to choose standard 403 error page (default) or 444 to close connection when access is denied
- Add CORS (Cross-Origin Resource Sharing) core plugin
- Add documentation about Docker in rootless mode and podman
- Improve automatic tests setup
- Migrate CI/CD infrastructure to another provider

## v1.4.2 - 2022/06/28

- Fix "too old resource version" exceptions when using k8s integration
- Fix missing bwcli command with Linux integration
- Fix various bugs with jobs scheduler when using autoconf/swarm/k8s
- Fix bwcli unban command when using Linux integration
- Fix permissions check when filename has a space
- Fix static config (SERVER_NAME not empty) support when using autoconf/swarm/k8s
- Fix config files overwrite when using Docker autoconf
- Add EXTERNAL_PLUGIN_URLS setting to automatically download and install external plugins
- Add log_default() plugin hook
- Add various certbot-dns examples
- Add mattermost example
- Add radarr example
- Add Discord and Slack to list of official plugins
- Force NGINX version dependencies in Linux packages DEB/RPM

## v1.4.1 - 2022/06/16

- Fix sending local IPs to BunkerNet when DISABLE_DEFAULT_SERVER=yes
- Fix certbot bug when AUTOCONF_MODE=yes
- Fix certbot bug when MULTISITE=no
- Add reverse proxy timeouts settings
- Add auth_request settings
- Add authentik and authelia examples
- Prebuilt Docker images for arm64 and armv7
- Improve documentation for Linux integration
- Various fixes in the documentation

## v1.4.0 - 2022/06/05

- Project renamed to BunkerWeb
- Internal architecture fully revised with a modular approach
- Improved CI/CD with automatic tests for multiple integrations
- Plugin improvement
- Volume improvement for container-based integrations
- Web UI improvement with various new features
- Web tool to generate settings from a user-friendly UI
- Linux packages
- Various bug fixes

## v1.3.2 - 2021/10/24

- Use API instead of a shared folder for Swarm and Kubernetes integrations
- Beta integration of distributed bad IPs database through a remote API
- Improvement of the request limiting feature : hour/day rate and multiple URL support
- Various bug fixes related to antibot feature
- Init support of Arch Linux
- Fix Moodle example
- Fix ROOT_FOLDER bug in serve-files.conf when using the UI
- Update default values for PERMISSIONS_POLICY and FEATURE_POLICY
- Disable COUNTRY ban if IP is local

## v1.3.1 - 2021/09/02

- Use ModSecurity v3.0.4 instead of v3.0.5 to fix memory leak
- Fix ignored variables to control jobs
- Fix bug when LISTEN_HTTP=no and MULTISITE=yes
- Add CUSTOM_HEADER variable
- Add REVERSE_PROXY_BUFFERING variable
- Add REVERSE_PROXY_KEEPALIVE variable
- Fix documentation for modsec and modsec-crs special folders

## v1.3.0 - 2021/08/23

- Kubernetes integration in beta
- Linux integration in beta
- autoconf refactoring
- jobs refactoring
- UI refactoring
- UI security : login/password authentication and CRSF protection
- various dependencies updates
- move CrowdSec as an external plugin
- Authelia support
- improve various regexes
- add INJECT_BODY variable
- add WORKER_PROCESSES variable
- add USE_LETS_ENCRYPT_STAGING variable
- add LOCAL_PHP and LOCAL_PHP_PATH variables
- add REDIRECT_TO variable

## v1.2.8 - 2021/07/22

- Fix broken links in README
- Fix regex for EMAIL_LETS_ENCRYPT
- Fix regex for REMOTE_PHP and REMOTE_PHP_PATH
- Fix regex for SELF_SIGNED_*
- Fix various bugs related to web UI
- Fix bug in autoconf (missing instances parameter to reload function)
- Remove old .env files when generating a new configuration

## v1.2.7 - 2021/06/15

- Add custom robots.txt and sitemap to RTD
- Fix missing GeoIP DB bug when using BLACKLIST/WHITELIST_COUNTRY
- Add underscore "_" to allowed chars for CUSTOM_HTTPS_CERT/KEY
- Fix bug when using automatic self-signed certificate
- Build and push images from GitHub actions instead of Docker Hub autobuild
- Display the reason when generator is ignoring a variable
- Various bug fixes related to certbot and jobs
- Split jobs into pre and post jobs
- Add HEALTHCHECK to image
- Fix race condition when using autoconf without Swarm by checking healthy state
- Bump modsecurity-nginx to v1.0.2
- Community chat with bridged platforms

## v1.2.6 - 2021/06/07

- Move from "ghetto-style" shell scripts to generic jinja2 templating
- Init work on a basic plugins system
- Move ClamAV to external plugin
- Reduce image size by removing unnecessary dependencies
- Fix CrowdSec example
- Change some global variables to multisite
- Add LOG_LEVEL environment variable
- Read-only container support
- Improved antibot javascript with a basic proof of work
- Update nginx to 1.20.1
- Support of docker-socket-proxy with web UI
- Add certbot-cloudflare example
- Disable DNSBL checks when IP is local

## v1.2.5 - 2021/05/14

- Performance improvement : move some nginx security checks to LUA and external blacklist parsing enhancement
- Init work on official documentation on readthedocs
- Fix default value for CONTENT_SECURITY_POLICY to allow file downloads
- Add ROOT_SITE_SUBFOLDER environment variable

## TODO - retrospective changelog
