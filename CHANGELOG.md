# Changelog

## v1.7.0~alpha - 2026/10/??

- [SECURITY] `nginx`: update NGINX to 1.30.9 (CVE-2026-137663, CVE-2026-141128, CVE-2026-141132, CVE-2026-141133, CVE-2026-141135, CVE-2026-141138) in images, Linux packages, the installer and vendored source. Fedora 44 packages require NGINX 1.30.9 (`2:1.30.9-2.fc44`) from Fedora's repositories, like every other distribution.
- [SECURITY] `antibot`: a solved challenge only counts for the service, provider and verifier settings (JavaScript difficulty, or the credentials and URLs of the provider) that issued it. Changing them, or presenting the session to another service, asks for a new solve. Clients that solved a challenge before the upgrade solve it once more.
- [SECURITY] `antibot`, `whitelist`, `blacklist`, `greylist`, `country`: the ignore and whitelist caches key on the service name, the kind of check and the value separately, so a verdict cached for one service no longer applies to another. The `blacklist`, `greylist` and `country` caches ran the service name and the checked value together, so a service `a` with the user agent `uaX` and a service `aua` with the user agent `X` shared one verdict; they are separated now too. Verdicts cached before the upgrade are not reused: each client is matched against the lists once more.
- [SECURITY] `limit`: the request counters key on the service, the client address and the URI separately, so a service `a` with the address `12.3.4.5` and a service `a1` with `2.3.4.5` no longer share one counter and limit each other's clients. The counters, in memory and in Redis, start at zero once after the upgrade.
- [SECURITY] `country`: with `WHITELIST_COUNTRY` set, a request whose country cannot be resolved (unreadable database, unknown address) is denied instead of passing the allowlist, and the answer is not cached. A blacklist-only service is unchanged.
- [SECURITY] `headers`: `COOKIE_AUTO_SECURE_FLAG` adds `Secure` to a cookie that only mentions "secure" in its name, value, `Path` or `Domain`, and no longer doubles an upper-case `SECURE` attribute.
- [SECURITY] `letsencrypt`: `LETS_ENCRYPT_PASSTHROUGH` exempts only an exact `/.well-known/acme-challenge/<token>` request without a query string.
- [SECURITY] `linux`: root no longer follows symbolic links planted in `/etc/bunkerweb`, `/var/tmp/bunkerweb`, `/var/run/bunkerweb` and `/var/log/bunkerweb` when the service scripts and the package scripts create, chown or chmod files there. An administrator link must be owned by root and point to a directory owned by `nginx`, otherwise the service script refuses to start and names the link. `tmp.env` is now `nginx:nginx` 660.
- [SECURITY] `linux`: an upgrade skips an env file or database that is a link when it snapshots and restores, and keeps its upgrade markers in the root-only `/var/backups/bunkerweb` instead of `/var/tmp`.
- [SECURITY] `linux`: the package removal scripts change the mode of `variables.env`, `ui.env`, `scheduler.env`, `api.env`, `api.yml` and `db.sqlite3` in `/var/tmp` only when it is a regular file owned by root, so a link a local user left under one of those names no longer changes the mode of its target. The service scripts no longer change the owner of a file with several hard links in the NGINX configuration directory.
- [SECURITY] `linux`: the postinstall script no longer changes the owner of a file with several hard links inside `/etc/bunkerweb`, `/var/cache/bunkerweb`, `/var/lib/bunkerweb`, `/var/tmp/bunkerweb`, `/var/run/bunkerweb` and `/var/log/bunkerweb`. It already skipped symbolic links.
- [SECURITY] `api`: a request carrying HTTP Basic credentials is charged against `API_RATE_LIMIT_AUTH` (default `10r/m`) on every route, in one budget per client, in addition to the route limit.
- [SECURITY] `api`: `POST /auth` answers with `Cache-Control: no-store` and `Pragma: no-cache`.
- [SECURITY] `ui`: a login without "Remember me" gets a session cookie that ends with the browser. Sessions stored before the upgrade and PRO SSO logins keep their cookie.
- [SECURITY] `ui`: the session ID is renewed once the TOTP code or the security key is accepted, and the old ID stops working.
- [SECURITY] `ui`: the service and template names in the filter panes of the Cache and Custom configs pages, the country code in the filter pane of the Reports page, and the plugin chips and history titles of the Jobs page, are shown as text instead of HTML. The Jobs history looks a job up by its exact ID.
- [SECURITY] `nginx2bw`: the backup directory and the NGINX configuration tarball are owner-only (`0700`, `umask 077`).
- [SECURITY] `modsecurity`: update libinjection to 4.0.3, fixing GHSA-r97g-xfh2-h3jj, where a tab or carriage return inside `javascript:` evaded the `@detectXSS` operator that the Core Rule Set XSS rules use.
- [SECURITY] `modsecurity`: update ModSecurity to v3.0.18 and ModSecurity-nginx to v1.0.5, fixing 30 advisories. Inspection now runs in the access phase, after the Lua plugins: a `return` in the rewrite phase that answers directly is not inspected, and an internal redirect (`try_files`, `index`, `X-Accel-Redirect`) is inspected again with the rules of its target location.
- [SECURITY] `modsecurity`: update ModSecurity to v3.0.19 and ModSecurity-nginx to v1.0.6, the upstream security releases of 21 December 2026 (53 and 2 security advisories). A request that ModSecurity denies no longer reaches a backend through an `error_page` to a named location or through `post_action`. Add `modsecurity off;` to a custom named error location only if it serves the page itself. See the upgrade notes.
- [SECURITY] `modsecurity`: requests that used to pass are refused with 400: XML with a DTD internal subset, a version other than 1.0 or an ASCII-incompatible encoding, ambiguous multipart bodies, and, with the new rule `9800205`, a `filename=` inside a quoted field name. Custom rules can see other values (`SERVER_NAME`, `REQUEST_URI`, `FILES_TMPNAMES`, `FULL_REQUEST`).
- [SECURITY] `modsecurity`: with several `modsecurity_rules` directives in one block, the later `SecRuleEngine`, `SecDefaultAction` or limit now wins. ModSecurity 3.0.17 and 3.0.18 kept the first `SecRuleEngine` and limit. A `SecRuleEngine Off` in a `server-http` custom configuration no longer turns inspection off, so requests that passed there can now be blocked. With the global CRS, one in an `http` custom configuration now turns inspection off on the default server, so requests blocked there pass.
- [SECURITY] `modsecurity`: with ModSecurity on, the static files and cached responses that BunkerWeb serves ignore `Range` and `If-Range` and lose `Accept-Ranges`, so a client cannot choose which bytes get inspected. An uncached proxied request still forwards `Range` to the backend. See the ModSecurity plugin page.
- [SECURITY] `modsecurity`: a multipart upload with a malformed or duplicated part header is rejected with 400.
- [SECURITY] `modsecurity`: in custom rules, a regex exclusion removes only targets of the collection it names (`!ARGS:/re/` no longer excludes `ARGS_NAMES`, `ARGS_GET` or `ARGS_POST` values), and phase 2 rules run even when `SecRequestBodyAccess` is `Off`, so a service that turned body access off sees CRS anomaly blocking (rule 949110) for the first time.
- [SECURITY] `crowdsec`: AppSec receives the body of an HTTP/2 or later request that carries no `Content-Length`, which went to AppSec without its body before. A body that cannot be read (gRPC, or lua-nginx-module 0.10.26) denies the request when `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` is `yes`.
- [SECURITY] `images`, `linux`: refresh the Ubuntu, RHEL and Python base image digests, move the RHEL builders to UBI 9.9 and 10.3, and the migration image to Python 3.12.
- [SECURITY] `api`: `POST /jobs/dispatch` needs the `job_run` permission, like `POST /jobs/run`.
- [BREAKING] `mtls`: the Worker now reads `MTLS_CA_CERTIFICATE` and `MTLS_CRL`. 1.6.14 to 1.6.20 read them in the Scheduler; 1.6.13 and older, and the 1.7 alpha images, on each BunkerWeb instance. The `client-cert` job validates the CA bundle and CRL, caches them and delivers them to every instance. Mount the files into the Worker before you upgrade, or use `MTLS_CA_CERTIFICATE_DATA` and `MTLS_CRL_DATA`. An invalid replacement keeps the last good material. With `MTLS_VERIFY_CLIENT=on`, every client is refused until a valid bundle has been delivered.
- [SECURITY] `mtls`: a CA bundle or CRL that holds a private key is refused.
- [SECURITY] `mtls`: plain HTTP requests that mTLS protects are redirected to HTTPS (`MTLS_HTTP_POLICY=allow` serves them again for a whole-server rule), `mtls` runs before `whitelist`, so whitelisted clients need a certificate too, a missing or invalid certificate no longer counts toward Bad Behavior bans (`MTLS_COUNT_BAD_BEHAVIOR=no`), a new CRL or CA bundle drops the cached TLS sessions, and an invalid `MTLS_URL` regex is logged at startup. The `MTLS_CA_CERTIFICATE_DATA`, `MTLS_CRL_DATA` and `_PRIORITY` settings, missing from the 1.7 alpha images, are back. 1.6.19 and 1.6.20 already behave this way. (Ported from 1.6.19.)
- [SECURITY] `logs`: the default `LOG_FORMAT` prints `$bw_log_user`, the name a login plugin accepted, or `-`, instead of the name the client sent. A custom `LOG_FORMAT` is unchanged. (Ported from 1.6.19.)
- [BUGFIX] `limit`: `USE_LIMIT_REQ=no` is honoured when `USE_LIMIT_REQ_GLOBAL=yes`: the global default URL rules no longer limit a service that turned them off.
- [BUGFIX] `securitytxt`: the access phase no longer ends for services that serve no `security.txt`, so the plugins after it run.
- [BUGFIX] `crowdsec`: an invalid AppSec URL disables only AppSec, with an error that names the configuration file, and an error while initializing the bouncer of one service skips only that service.
- [FEATURE] `crowdsec`: `CROWDSEC_API_TLS_AUTH` authenticates to the Local API with a TLS client certificate (`CROWDSEC_API_TLS_CERT` and `CROWDSEC_API_TLS_KEY`, or their `_DATA` variants, chosen by `CROWDSEC_API_TLS_CERT_PRIORITY`) instead of the API key. It never falls back to the key, and an unusable pair fails the Local API requests of that service only. `CROWDSEC_API_SSL_VERIFY` verifies the Local API certificate on its own; left empty, it follows `CROWDSEC_APPSEC_SSL_VERIFY`. Management requests (`CROWDSEC_MANAGEMENT_LOGIN` and the calls made with its token) verify the Local API certificate unless `CROWDSEC_API_SSL_VERIFY=no`. The cached client private key is readable by administrators only.
- [FEATURE] `crowdsec`: `CROWDSEC_SCENARIOS_CONTAINING` and `CROWDSEC_SCENARIOS_NOT_CONTAINING` keep or drop the decisions whose scenario contains one of the comma-separated substrings, and services with different filters keep separate decision caches. `CROWDSEC_STREAM_REQUEST_TIMEOUT` (default `15s`) sets the timeout of the stream pull, and `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` (default `no`) denies a request whose body AppSec cannot read.
- [FEATURE] `crowdsec`: `CROWDSEC_USAGE_METRICS` (default `yes`) sends usage metrics (requests checked and blocked, active decisions, bouncer version and operating system) to the CrowdSec API every 15 minutes, so the bouncer shows in `cscli metrics`. Set it to `no` to send nothing.
- [BUGFIX] `crowdsec`: a request body that NGINX buffered to a file is streamed to AppSec in 64 KiB chunks instead of loaded into memory, and a chunked body no longer keeps its `Transfer-Encoding` header (it travels as `x-crowdsec-appsec-transfer-encoding`).
- [BUGFIX] `crowdsec`: a trailing slash in `CROWDSEC_API` no longer breaks the Local API requests, and a decision with less than a second left (a duration in `ms`, `us` or `ns`) no longer makes the whole Local API response count as invalid.
- [BUGFIX] `crowdsec`: an `Ip` decision whose value is a CIDR range is enforced as that range, instead of making the whole stream reply invalid. (Fixes #4303)
- [BUGFIX] `crowdsec`: a stream start clears the inactive decision cache slot first, so decisions whose IDs rotated no longer fill the shared memory. (Fixes #4285)
- [BUGFIX] `crowdsec`: a service whose Local API pulls fail no longer keeps the other services of the same Local API from synchronizing.
- [BUGFIX] `bunkernet`: the queue of pending reports is capped at 100 entries of 32 KiB. Extra reports are dropped: nothing is kept to send them later, and the same IP and reason are reported again only by a later matching event.
- [FEATURE] `core`: ClientHello plugins receive `hello.peer_trusted`, true when the socket peer matches the trusted networks of the PROXY protocol real IP, even when the PROXY address equals the peer.
- [BUGFIX] `letsencrypt`: a forced renewal (changed DNS credentials, profile, staging flag, ACME server or removed names) orders into a scratch directory and replaces the current certificate only once the new one is installed. A failed order no longer leaves the service without a certificate.
- [BUGFIX] `letsencrypt`: the renewal job exits with an error status (`2`, or `3` when a certificate was renewed) when saving the renewed certificates to the database fails.
- [BUGFIX] `letsencrypt`: the BunkerWeb certbot hooks stored in existing renewal configurations are rewritten to the current Python interpreter when the Let's Encrypt jobs start. A hook that runs through your own wrapper, lines outside `[renewalparams]` and the line endings of the file are kept.
- [BUGFIX] `letsencrypt`: cancelling the deletion of one certificate no longer makes a later bulk deletion target the cancelled certificate.
- [BUGFIX] `reverseproxy`, `grpc`, `redirect`: the duplicate-location guard reads a rule's path the way the templates do, so a service that inherits the global host and sets only its own URL (`REVERSE_PROXY_URL`, `GRPC_URL`, `REDIRECT_FROM`) is refused when another rule uses that path, instead of failing the NGINX reload with `duplicate location` for every service. A blank path claims nothing, as the templates render no location for it, and a trigger made of spaces claims its location (reachable only with `IGNORE_REGEX_CHECK=yes` or a value stored by an older release).
- [BUGFIX] `autoconf`: a service whose first server name is invalid is skipped with a warning instead of breaking the NGINX configuration of every service. A database error during the check aborts the apply, which is retried.
- [BUGFIX] `autoconf`: one malformed Docker, Swarm, Kubernetes or Gateway object no longer blocks the other services, and a Swarm task that has no node yet is skipped.
- [BUGFIX] `autoconf`: a blank `bunkerweb.io/SERVER_NAME` annotation on a Gateway TLS, TCP or UDP route is ignored instead of crashing the controller.
- [BUGFIX] `autoconf`: a global `settings` ConfigMap without `bunkerweb.io/CONFIG_SITE` ignores `SERVER_NAME`, `MULTISITE` and `IS_DRAFT`, with a warning.
- [BUGFIX] `backup`: a failed restore leaves SQLite and PostgreSQL as they were: SQLite imports the dump into a private copy first, and PostgreSQL drops the tables inside the restore transaction. MariaDB and MySQL cannot roll a drop back, so the database is cleared and then the safety dump taken before the restore is replayed. That replay can fail too, and the database is then left incomplete; the log reports the failed recovery.
- [BUGFIX] `backup`: a restore refuses an SQL member that holds no statement the database engine would run (only comments, whatever their length; a version-gated `/*! … */` or `/*M! … */` comment counts as a comment, because a server skips one gated above its version) before it clears anything, and is reported as failed when it leaves the database without a table. The MariaDB and MySQL recovery after a failed import no longer stops on a half-built schema, where a table exists before the one its foreign key names.
- [BUGFIX] `backup`: when a controlled downgrade fails and its fallback restore fails too, MariaDB and MySQL are no longer left cleared: the half-downgraded state is dumped into a private temporary directory first and replayed. The SQLite restore passes the page size and the dump to `sqlite3` through standard input only, so it works with `sqlite3` builds that ignore standard input when `-bail` and `-cmd` are both given. When that temporary directory or the dump cannot be created, the fallback restore still runs, without the replay.
- [BUGFIX] `backup`: a run that only prunes old archives refreshes the backup list and keeps the last backup date.
- [BUGFIX] `db`: the scheduler's instance sync keeps the HTTPS listener and port of each instance when only the API HTTP port changes.
- [BUGFIX] `api`: after the database drops the API to read-only, the API retries the primary at most once a minute and restores write access when it accepts writes. Reads keep working meanwhile.
- [BUGFIX] `scheduler`, `ui`, `autoconf`: a read-only check that fails (the API restarting, a 5xx answer, a refused call) is no longer taken for a read-only database, and is no longer remembered. At startup the scheduler waits up to 60 seconds for an answer before the first-run configuration save, and stops with an error if none comes, instead of skipping the save. The once-run jobs (`push-configs` among them), the save of a reload signal and the rescan of manual configurations no longer disappear silently on the same failure. The web UI and Autoconf leave read-only mode as soon as the API answers again, instead of up to 5 seconds later, and Autoconf says that it cannot determine the state instead of reporting confirmed read-only mode. Writes stay refused while the answer is unknown.
- [BUGFIX] `scheduler`: an API restart under a running scheduler (a package upgrade, `systemctl restart bunkerweb-api`) no longer logs an error from the metadata and read-only polls, which are retried. The scheduler still logs an error after six consecutive failures.
- [BUGFIX] `scheduler`: a periodic plugin job that fell due while the scheduler could not read the database state (the API unreachable) or the database was read-only was marked as run without being dispatched, and waited a whole period, up to a day for a daily job and a week for a weekly one. Plugin jobs now sit on a scheduler of their own, apart from the healthcheck, so such a job stays due and is dispatched on a later pass.
- [BUGFIX] `api`, `ui`: a service or global save whose configuration changed after the token was read is refused with HTTP 409 and nothing is saved, instead of overwriting a newer save. `POST`, `PATCH`, `DELETE` and `convert` on `/services` read the token themselves and make up to three attempts (two retries) before they answer 409. `GET /global_settings/config_token` returns the token that `PUT /global_settings/config` accepts as `config_token`: without it that route does not check, so a client that sends none is not protected. The service form, bulk convert and bulk delete of the web UI read the token when the save request starts, so a page opened before another save is not refused for that reason.
- [BUGFIX] `api`, `ui`: a service ID that shares a settings prefix with another one (`app` and `app_api`) is refused when it is created, when a service is renamed (`PATCH /services/{id}` or the web UI, which explains the conflict in the selected language) and when a configuration save adds it (`PUT /global_settings/config`). Autoconf is not refused: the conflict is logged and the save goes through. A pair that already clashes keeps saving.
- [BUGFIX] `api`: `POST /plugins/upload` accepts tar archives whose members start with `./`, and only a member named exactly `plugin.json` is read as the manifest.
- [BUGFIX] `api`: each plugin upload unpacks into a private scratch directory that is removed on every exit path, so two simultaneous uploads of one plugin ID can no longer install a mix of both archives.
- [FEATURE] `api`, `sessions`: the API logs a warning at start when `API_TOKEN` is shorter than 16 characters, and BunkerWeb logs one when `SESSIONS_SECRET` is, unless it is left at `random`. Nothing is refused.
- [BUGFIX] `scheduler`: a valid plugin copied into the external plugins directory is no longer deleted by the next generation, and when the database refuses its save, the edited or new plugin stays on disk through every regeneration until a save succeeds, the plugin is removed or updated through the UI or API, or the scheduler restarts and its startup scan retries the save.
- [BUGFIX] `ui`: opening `/plugins` or a plugin page no longer empties the pending plugin uploads. Uploads are kept per administrator login, so archives left in the old shared folder must be uploaded again, and a plugin is packaged under the ID declared in its `plugin.json`. The next upload removes pending-upload folders of other logins that have been untouched for more than 24 hours.
- [BUGFIX] `ui`: the `BISCUIT_PUBLIC_KEY` and `BISCUIT_PRIVATE_KEY` pair from the environment replaces the stored key files in the web UI, as in the API. Set both or neither: one alone, or two keys that do not match, stops the UI with an error.
- [BUGFIX] `ui`: a rejected `TOTP_ENCRYPTION_KEYS` is reported in the log, and a two-factor secret that cannot be read no longer blocks the recovery codes. `/profile` starts the two-factor enrollment over when the stored candidate secret cannot be read, instead of answering 500.
- [BUGFIX] `ui`: the setup wizard keeps every server name typed and refuses any of them that is already in use or reserved.
- [BUGFIX] `ui`: the Reports table no longer fails to sort on a column that holds mixed types, the blacklist page no longer fails on a header-rule or composite-rule counter (it shows a HEADER card), and `/logs` skips a log directory the web UI user cannot list instead of answering 500.
- [BUGFIX] `ui`: an instance that refuses a reload shows its last reload error in a new column of the Instances page. The failover banner lists one block per instance and keeps NGINX's line breaks. Each refusal is capped at 8192 characters and the stored state at 65000 bytes, so one instance with a huge message cannot starve the others.
- [BUGFIX] `jobs`, `worker`, `scheduler`, `api`: an instance whose stored API port is unusable no longer fails or falsifies the configuration and cache pushes to the other instances. It is reported as not reached, and the API calls for that instance answer 409 and name it.
- [BUGFIX] `api`, `bwcli`: a broadcast to the instances (ping, reload, stop, ban, unban, ban list, web cache, metrics timings) names the instances it did not reach, in `unreachable` in API answers. The API answers an error when an instance is skipped or when the instance list is empty, where it answered success. `bwcli ban` and `bwcli unban` fail when none of the configured instances is reached. With an empty instance list they succeed only if the database records the change, and say that no instance applied it.
- [BUGFIX] `bwcli`: a plugin command no longer takes 50 to 56 seconds to prepare and clear 90,000 environment variables (200 services). It now takes 0.1 seconds. Measured on a workstation.
- [BUGFIX] `instances`: `POST` and `PATCH /instances` answer 422 to `tls_mode=pinned` without `listen_https=true`. An instance declared in the environment with that pair is stored with HTTPS, and the conflict is logged.
- [BUGFIX] `bunkerweb`: a configuration push refused because of a read-only folder no longer leaves a copy behind that blocks every later push, and no longer empties sub-folders of the live tree. When a failed push cannot be restored either, the instance keeps the pre-push backup and names its path in the error. An error raised during the swap restores that backup instead of deleting it. After an NGINX worker is killed in the middle of a push, the next push keeps the backup until a push succeeds, instead of replacing it with a copy of the half-applied tree.
- [BUGFIX] `bunkerweb`, `api`, `worker`: a reload requested while a configuration push is running no longer loads half of it: the instance refuses it and the API answers `409` with "a configuration push is running, try again". A reload that does not go through the instance API (`systemctl reload bunkerweb`, a container `HUP`) is not refused.
- [BUGFIX] `bunkerweb`: a reload whose configuration takes longer to parse than the instance waits (20 seconds, measured with 200 services) is confirmed once NGINX has applied it, so a push no longer fails and marks the instance for a configuration that is live. The worker then keeps asking for 45 to 120 seconds, and gives up if the new workers are still not ready.
- [BUGFIX] `worker`: a job no longer runs on empty settings when the configuration cannot be read from the database. The run is recorded as failed and nothing is sent to the instances.
- [BUGFIX] `worker`: the worker log holds the traceback of an exception raised while a plugin job is loaded or run. The job history still leaves exception messages out.
- [BUGFIX] `worker`: preparing and clearing the environment of a job no longer takes minutes with many services. At 90,000 variables (200 services), measured on a workstation, this took 84 to 128 seconds per job and now takes 0.2 seconds.
- [BUGFIX] `scheduler`: an instance that restarts again between two health checks gets its configuration without waiting for the slow retry.
- [BUGFIX] `scheduler`: removing the last manual custom configuration file takes effect after a reload that could scan the whole folder. A stored manual configuration is removed only when the folder is known to have held its file: on a new volume or behind a restored database it is kept and its file is written from the database.
- [BUGFIX] `scheduler`: a custom configuration edited, emptied or set to draft in the web UI or the API keeps that change when the scheduler restarts or reloads before it has written the files again: a file it has not seen change no longer overwrites it.
- [BUGFIX] `scheduler`: a custom configuration with a dot in its name (`my.rule`) is written to `my.rule.conf` instead of `my.conf`, so it no longer shares a file with `my` or comes back under another name at the next scan; `my.rule.conf` takes the place of the `my.conf` copy an earlier version wrote. A file with a dot that matches no stored configuration is not imported: it is left on disk with a warning, and NGINX still loads it on Linux and all-in-one.
- [BUGFIX] `scheduler`: a periodic job (hourly, daily, weekly) whose dispatch fails is retried after 1, 5 and 15 minutes.
- [BUGFIX] `ui`: bulk confirmations show names as written, the instance enrollment commands to copy quote their values, news cards show feed titles and excerpts as plain text, **Copy Raw Data** in the report details works, and the Spanish interface calls settings "ajustes".
- [BUGFIX] `ui`: the setup wizard checks the reverse proxy host and URL, Let's Encrypt profile and real IP list fields again, and the browser check of a setting follows the server's rules on accented characters, sizes, durations and unanchored plugin regexes.
- [BUGFIX] `db`: timestamps are stored as UTC whatever the `TZ` of the component that writes them, and API date strings carry their UTC offset. It is `+00:00`, except that an API running with another `TZ` returns instance, job history, cache file, service, user and enrollment dates in its own zone (`+01:00` in Paris), for the same instant. On SQLite, MariaDB and MySQL, a date recorded earlier by a component whose `TZ` was not UTC stays shifted by that offset. PostgreSQL already stored the right time and still reads it, including from the columns without a time zone that a database created before 1.6 keeps.
- [BUGFIX] `api`, `ui`: services, custom configurations and resource groups created in the web UI are recorded with the method `ui` instead of `api`.
- [FEATURE] `ui`: switching PROXY protocol on from Global Settings asks for confirmation first.
- [BUGFIX] `ui`: a confirm click while a confirmation dialog is still opening no longer leaves the action accepted after **Cancel**.
- [BUGFIX] `modsecurity`: a reload needs far less memory on the Debian-based images and the glibc Linux packages, about three times the configuration in our test: with 10 services, a reload peak near 1 GiB against 3.1 GiB before. The peak grows again with each reload until a restart: with 10 services, about 1200 MiB at the 20th reload and 1900 MiB at the 60th. With the CRS loaded per service, the instance could be killed for memory. Each exiting worker copied the whole rule set while freeing it, and each new worker copied the freed pages of the replaced one.
- [BUGFIX] `modsecurity`: after `MODSECURITY_CRS_PLUGINS` is emptied, or the last service that used plugins is gone, the next run of the CRS plugin job removes the plugins; they stayed enforced before (for a removed service, with `USE_MODSECURITY_GLOBAL_CRS=yes`). An unchanged plugin set no longer reloads the instances every day.
- [BUGFIX] `logs`: a numbered `ACCESS_LOG_N` without its own `LOG_FORMAT_N` no longer renders an empty log format.
- [BUGFIX] `jobs`: `push-configs` honours `IGNORE_FAIL_SENDING_CONFIG=yes` again: an instance that did not receive the configuration is named in the log and gets its last accepted files back, and the other instances are reloaded. The change is not marked as applied, so the next push reaches the missed instance once it is back, and only a run that reaches every instance clears it. An instance that received the push and refuses its reload still fails the run.
- [BUGFIX] `scheduler`, `worker`: `DISABLE_CONFIGURATION_TESTING` and `IGNORE_FAIL_SENDING_CONFIG` set on the scheduler container, where the documentation puts them, are forwarded to the worker with every job dispatch, so `push-configs` and the reload after a job read them on Docker, Swarm and Kubernetes, where the worker is a container of its own. A value set on the worker alone applies when the scheduler holds none. The Linux scheduler script no longer sets a default `no` for the two.
- [BUGFIX] `scheduler`, `worker`: `RELOAD_MIN_TIMEOUT` takes effect again. It is forwarded with the dispatch and sets how long the worker waits for an instance to answer a reload request: the largest of 30 seconds, the setting and 3 seconds per service, never more than 120 seconds. The documentation described it as a delay between reloads, which no version did; it now says what the setting does, and the comment in `scheduler.env` gives the same formula.
- [BUGFIX] `bunkerweb`, `worker`, `api`, `ui`: a reload of an instance with a large configuration is no longer refused after 15 seconds. From about 100 services with ModSecurity and the CRS on, the instance's `nginx -t` outlasted the 15 seconds that its 25-second reload budget leaves for it, and the instance answered `reload not attempted: nginx -t did not finish inside the 25s budget`. The worker (`push-configs` and the reload after a job), `POST /instances/reload`, `POST /instances/{hostname}/reload` and the web UI now declare the wait they give the instance (the largest of 30 seconds, `RELOAD_MIN_TIMEOUT` and 3 seconds per service, at most 120 seconds) with `?read_timeout=`, and the instance answers within that time minus 5 seconds. A direct call without the argument keeps the 25-second budget. Known limit: at 100 services the instance's 20-second confirmation wait still expired, and the reload was kept after the worker's later readiness check.
- [SECURITY] `worker`, `api`: the worker applied every `env` entry of a job message to the job's environment, whatever its name. It now applies only `DISABLE_CONFIGURATION_TESTING`, `IGNORE_FAIL_SENDING_CONFIG` and `RELOAD_MIN_TIMEOUT`, each with a valid value (`yes` or `no`, or a duration, capped at 120 seconds), and `POST /jobs/dispatch` takes an optional `env` per job under the same list, so neither a caller of the endpoint nor a writer on the broker can set another variable, such as `PYTHONPATH`, in a job.
- [BUGFIX] `robotstxt`: when one service fails and another one's list changed, the DarkVisitors job reports "changed and failed" (exit `3`), so the instances still reload.
- [BUGFIX] `all-in-one`: CrowdSec no longer exits at startup with "no appsec-config found" when `CROWDSEC_APPSEC_URL` is empty or points to a non-local AppSec. The AppSec acquisition is parked as `appsec.yaml.bw-disabled` and restored when a local URL is set again. A failure to change the acquisition stops the startup with an error.
- [DEPS] `geoip`: refresh the bundled DB-IP Lite country and ASN databases.
- [DEPS] `bunkerweb`: update lua-resty-session to 4.5.0, lua-resty-mlcache to 2.8.0 (the local cache starts cold once), headers-more to 0.42, Mbed TLS to 4.3.0, lua-resty-openssl to 1.10.0, LuaJIT to 2.1-20261117, resty-redis-cluster to 1.8.0, zlib to 1.4, lua-nginx-module to 0.10.29R2, lua-resty-core to 0.1.32R1 and stream-lua-nginx-module to 0.0.17R4.
- [DEPS] `deps`: update FastAPI to 0.163.2, Pydantic to 2.14.4, python-multipart to 0.0.34, email-validator to 2.4.0, Certbot and ACME to 5.10.0, certbot-dns-multi to 5.10.2, the Kubernetes Python client to 37.0.3, libpass to 1.9.5.post0, psycopg to 3.3.9, PyMySQL to 1.2.4, regex to 2026.11.9, packaging to 26.4 and pip-tools to 7.7.0.
- [BUGFIX] `sessions`: sessions over 1 kB, such as OpenID Connect logins, are restored again on the Linux packages instead of failing with `INFLATE: data error` and ending in a login redirect loop. The bundled zlib is now bound to its own symbols. (Fixes #4237)
- [BUGFIX] `sessions`: when the revocation write fails for a session destroyed because its IP address or User-Agent changed, the failure is logged as a warning and the request gets a new session instead of failing.
- [LINUX] Drop Fedora 43: its repositories do not ship NGINX 1.30.8 or later. Fedora 44 remains supported.
- [MISC] `linux`: the default `DNS_RESOLVERS` written by the package scripts for a new configuration is now DNS4EU and Cloudflare (`86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1`) instead of Quad9 and Google.
- [FEATURE] `installer`: the DNS prompt lets you pick DNS4EU, Quad9, Cloudflare, Google or a custom list. The default is DNS4EU and Cloudflare.
- [BUGFIX] `installer`: passwords given through `BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD` and `BW_REDIS_PASSWORD` are validated like their flags, and a password with a line break is refused.
- [BUGFIX] `installer`: upgrading a native Linux install installs the NGINX version the new BunkerWeb package requires, even when NGINX is held or versionlocked, and checks that both packages download before it stops any service. If the package install fails, it starts the stopped services again and restores the original holds or versionlocks when it can verify that the previous or the new packages are in place; otherwise it prints recovery commands. A request for a version older than the installed one is refused before any change.
- [BUGFIX] `installer`: no server IP question at the end of an install or upgrade. A first install notes which address the URLs use. `--server-ip` takes an IPv4 address or a host name (1 to 253 characters of `A-Za-z0-9.-`) and is not read from the environment.
- [BUGFIX] `installer`: a resumed install lists the options passed again with another value, and an unattended rerun stops instead of silently using the saved ones.
- [BUGFIX] `installer`: the Docker install writes a `TOTP_ENCRYPTION_KEYS` the web UI accepts (43 characters) and, on a same-version rerun, replaces an unusable one: users with two-factor authentication log in once with a recovery code and enroll again. Secret generation stops the run when no random source answers.
- [BUGFIX] `installer`: a local PostgreSQL on the RHEL family accepts the BunkerWeb login, and a failed local MariaDB or PostgreSQL bootstrap is no longer reported as installed.
- [BUGFIX] `installer`: a Docker `.env` value that Compose would cut or trim (` #`, edge spaces, a line break) is refused, the pre-upgrade backup goes into a private `mktemp` directory, and a warning says that `.env.bak` keeps the previous `DATABASE_URI` and passwords.
- [BUGFIX] `installer`: the Docker `bw-scheduler` starts once the bundled MariaDB is healthy. A stack generated earlier gets the healthcheck on its next re-render, which recreates `bw-db` on its data volume. A hand-edited compose file is left alone.
- [DEPS] `installer`: update gum to 2.0.2, with its checksums verified through the Sigstore bundle.
- [UI] `Web UI`: Global settings is a top-level entry of the sidebar, Plugins is a single link, and every breadcrumb starts at its sidebar group.
- [FEATURE] `ui`: creating a service opens a four-step page (service, templates, certificate, review) instead of a dialog. It attaches an existing upstream and redirects, stacks template layers, attaches or requests a certificate, and always creates the service as a draft. If a step after the creation fails, the page lists what was done and what is left, and the draft is kept.
- [FEATURE] `ui`: a service page has an Easy mode next to Compose and Raw, built from the steps of the service's templates. A value you change is an ordinary override, and "Reset to template" removes it.
- [FEATURE] `ui`: a service page switches between Block and Detect from its header, shows what each template layer sets and what overrides it, reorders layers and the execution order by drag and drop, lists every attachment (and the enabled plugins) in one view, detaches several redirects at once, and picks another service from a searchable list.
- [FEATURE] `ui`: the template editor has an ID and name header, a plugin sidebar, quick add of a setting, undo and search in the steps, a list of problems before saving, a read-only Easy preview in the Review tab, and an autosaved draft kept in the browser. The draft holds no configuration body and no secret value.
- [FEATURE] `ui`: a Plugins usage page (Configure) lists, plugin by plugin, which services override its settings, run it on their own, or have it disabled.
- [UI] `Web UI`: the Plugins page offers Upload (from a file) and Browse marketplace; installing from a URL is not available.
- [UI] `Web UI`: the plugin settings shelf of the global and service pages shows the number of settings at that scope, the winning template (service page) and the service counts (global page). The raw editor marks each refused line, lists the problems with jump links, refuses a repeated key, and counts search matches.
- [UI] `Web UI`: the profile page has a Preferences card (theme, editor and log theme, language, country as flag or ISO code), a Revoke button for one other session with the operating system and browser of each, masked recovery codes with Show and Download, and a setup key grouped by four characters. Delete account is shown greyed.
- [UI] `Web UI`: the Bans page offers Unban all and a scope menu, the Services list shows the Upstream and Certificate of each service, and the Certificates page separates Plugin from Issuer, groups the row actions in a menu and shows Schedule ACME greyed with a PRO tag on the Community edition.
- [UI] `Web UI`: an upstream takes its server address and port in two fields and its protocol from a picker (HTTP, HTTPS, gRPC, gRPCs, Stream), a resource group is edited kind by kind with chips for its values, the workflow editor edits a rule in a side panel on a wide page, and the Home map Details table shows the flag or the code.
- [UI] `Web UI`: the Logs page can show the newest line first, the Web cache instances table filters by type, the Timings page shows the time per request, and the dark theme uses lighter primary buttons and a darker page ground. Text below 12 px is raised to 12 px.
- [FEATURE] `worker`: the worker keeps, for each instance, a recovery copy of the last configuration that instance accepted (every service's settings, private keys included, under `/data/lib/accepted` on the worker volume). It puts the copy back when an instance refuses a reload or when a push fails part way (an exception during a push included), and keeps it in step with job-driven cache pushes: a job-driven reload that is refused or never confirmed has the last accepted cache sent back to the instance when the worker holds a recovery copy with a cache and the send succeeds (otherwise, and always on an instance on the worker's own host or one the worker cannot prove to be remote (a name that does not resolve in time, a denied bind), where the put-back would replace the worker's live cache, the refused cache stays on its disk until the next push, and the worker logs why), and a full push and the worker's cache pushes no longer interleave: one lock lets a single writer at a time send, reload and record, the other waits, and a cache push that waited too long is owed, not lost. A round that loses its reload lock, or cannot verify it, after sending the cache requests no reload, puts the last accepted cache back and names the instances where it could not: do not restart those before the next confirmed push. Keep the worker volume across recreations and treat it and its backups as secret.
- [BUGFIX] `worker`: a configuration push counts as delivered only when each instance it targets confirms its own reload (HTTP 200 alone no longer counts), and after an upload that may have reached an instance, an unconfirmed reload no longer makes its older recovery copy usable again. When instances are left without a usable recovery copy, the worker now asks for a full push itself, at most three times (after 1, 5 and 15 minutes). If that does not restore the copies, a refused reload has nothing to put back on those instances until a push succeeds.
- [DOCS] `worker`: limit of the alpha: when a worker holds no recovery copy of an instance (first install, lost worker volume, first run after an upgrade), it pushes anyway and logs `This worker holds no recovery copy of <instance>`. If that one reload is refused, nothing is put back: the refused files stay on disk until the instance's next confirmed reload, the run fails naming the instance, and the change is not acknowledged. The same holds after a push that failed part way or a put-back that failed, and when the worker is killed mid-push (it cannot put anything back; the next push run delivers or restores): do not restart that instance, whose default restart loads the files on disk, before a save ends with `Push and reload completed successfully`.
- [BUGFIX] `bunkerweb`: `GET /health` answers `unreadable` (HTTP 200, no re-push) when an instance cannot read its datastore, instead of `loading`; only `IS_LOADING=yes` answers `loading`.
- [DOCS] `quickstart`: the Compose examples no longer ship a shared `API_TOKEN`; export your own secret (`BW_API_TOKEN`) before starting the stack.
- [BUGFIX] `i18n`: translate the new global-settings confirmation, ban evidence, CrowdSec cache and BunkerNet filtering messages and documentation across supported languages.
- [BUGFIX] `i18n`: several hundred messages per language of the newest pages (service wizard, plugin usage, template editor, Easy mode, bans, reports, threat map, profile, certificates, upstreams) that were still English are translated in the 18 non-English languages. The confirmation phrase of Unban all is translated in Arabic, Bengali, Hindi, Indonesian, Filipino and Urdu: type it in the language of the interface.
- [BUGFIX] `ui`: the refusals built by the configuration model (a setting that is not editable, not valid or managed by another method, an empty server name, an unknown template, a value with a line break, an invalid regex, a greylist without entries, a duplicate service name or settings prefix, a missing original name) are translated in every supported language instead of showing English.
- [DOCS] `pro`: explain the 30-day trial checkout and retaining Free 30 Days Trial as the payment method, including web UI documentation and the documentation banner.
- [DOCS] `upgrading`: document the rc3 bridge and warn operators to restore CRS plugin values lost by older 1.6 upgrades.
- [DOCS] `ssl`: the plugin page documents the hybrid post-quantum key exchange. With `SSL_ECDH_CURVE=auto` (default), `X25519MLKEM768` is offered first when the OpenSSL of the host that renders the configuration (the scheduler) accepts it, and a pinned older `SSL_ECDH_CURVE` value drops it.
- [DOCS] `integrations`, `plugins`, `backup`: the German, Spanish, French and Chinese pages follow the English ones again (installer options and interactive steps, Traefik compression, all-in-one deployment, official plugins list, failed-restore behaviour of the backup plugin).
- [DOCS] `realip`: identify the rightmost untrusted address and select `proxy_protocol` in PROXY examples.
- [DOCS] `kubernetes`: query the `mybw-bunkerweb-external` Service in the quickstart.
- [DOCS] `errors`: explain preserving upstream API error bodies per service or location.
- [BUGFIX] `antibot`: the Cap.js frame loads `hashwx.wasm` from the Cap.js server, so a strict CSP no longer blocks it; self-hosted widgets need Cap.js 0.1.58 or later.
- [BUGFIX] `antibot`: the Cap.js frame is laid out at the full viewport size, transparent and not clickable, instead of 0 by 0 pixels, so the text and viewport checks of Cap.js see a real frame.
- [BUGFIX] `antibot`: a service can no longer be saved with a challenge provider (reCAPTCHA, hCaptcha, Turnstile, mCaptcha or Cap.js) selected and its keys missing: the API refuses the save and names the services and the missing settings, and the web UI shows that message. A request that still reaches an incomplete provider is denied with the deny status and the log names the missing settings, instead of showing a challenge nobody can solve. The same refusal applies when a save of the global settings (`PUT` or `PATCH`) removes or blanks a provider key that a service inherits, provided the configuration being saved selects a challenge provider or a template (for `PUT` the payload itself, for `PATCH` the payload merged over the stored configuration). It also applies when a full configuration save names no provider and removes a global key that the service of another component still needs. A service whose antibot settings do not change keeps saving, a rename included, and values aimed at RAW-editor setting drafts, which are never applied, are not judged. Autoconf is not refused: the conflict is logged and the save goes through.
- [FEATURE] `bunkernet`: add multisite `BUNKERNET_FILTER_HEADERS` (default `no`) to restrict report headers to six names and blank ModSecurity header/cookie matches, including pending reports.
- [BUGFIX] `bunkernet`: read `VERSION_ID` and `VERSION_CODENAME` from `/etc/os-release`.
- [FEATURE] `release`: add keyless GitHub build-provenance attestations for release images, Linux packages and GitHub release assets, with post-publication verification before documentation deployment.
- [MISC] `release`: stop publishing floating dev/testing Linux packages; retain floating Docker tags. Native installs and upgrades now require a published package version.
- [MISC] `docs`: a documentation deployment other than `testing` first removes the hidden pre-releases and, per minor line, all but the newest five patch releases (the version being deployed counts as one, and the one aliased `latest` is kept), and the site leaves out the unreferenced demo videos. The URLs of the removed versions stop working.
- [BUGFIX] `gen`: templator workers always use fork without changing the process-wide multiprocessing start method.
- [BUGFIX] `core`: unreadable or invalid plugin metadata and configuration bootstrap failures reject initialization instead of accepting an incomplete policy.
- [BUGFIX] `gen`: template and variables-file failures abort generation, so `push-configs` sends no incomplete configuration and records a job failure.
- [BUGFIX] `core`: confirm reloads only after the new workers publish matching readiness; rejected initialization and confirmation timeouts report failure while the previous policy keeps serving. Hold job publication during pending generation retries and preserve failure status after rollback.
- [BUGFIX] `core`: render configuration into staging before installation, and keep interrupted installs from being reused on restart; failed initial generation refuses NGINX startup. Linux and all-in-one generation no longer overwrites the live configuration while rendering; instance uploads use the coordinated swap and readiness-confirmed reload.
- [BUGFIX] `all-in-one`: a reload signal (`docker kill -s HUP`) waits for a configuration install in progress before it restarts the services, and keeps them running if the install does not end within 300 seconds.
- [BUGFIX] `core`: an IPv6-only stack now starts, as the startup config keeps `USE_IPV6`, `API_LISTEN_IP` and `DNS_RESOLVERS`.
- [FEATURE] `core`: a service can be named by an IPv4 or IPv6 address (`SERVER_NAME=2001:db8::1`, bare, lowercase, compressed). NGINX also matches the bracketed Host form, and a name written another way logs a warning with its canonical spelling. (#4120)
- [BUGFIX] `settings`: URL settings (`*_URLS`, Cap.js, auth request sign-in, external template URLs) accept bracketed IPv6 hosts such as `http://[2001:db8::1]:8080/`.
- [BUGFIX] `settings`: IP list settings accept expanded and IPv4-mapped IPv6 addresses and refuse zone identifiers (`fe80::1%eth0`).
- [BUGFIX] `modsecurity`: a service named by an IP address no longer scores CRS rule 920350 for requests whose Host is one of its own addresses; any other numeric Host is still scored.
- [BUGFIX] `modsecurity`: the CRS exclusions and rules that plugins render (`modsec-crs`, `modsec`, `crs-plugins-before`, `crs-plugins-after`) are loaded again on every integration. The rules file only included them if `/etc/nginx` on the rendering host already held them, which a worker never does, so none of the UI, antibot, HTTP/3 and IP-literal exclusions loaded; an include that followed an `{%- if %}` was also glued to the comment above it.
- [BUGFIX] `reverseproxy`: a stream service named by an IPv6 address now reaches its upstream instead of dropping the connection with `invalid port in upstream`.
- [BUGFIX] `letsencrypt`: an IPv6 server name is skipped with a message that says IPv6 certificates are not supported yet.
- [BUGFIX] `ui`: the setup wizard proposes the IPv6 address of the Host header as the server name, and the services page handles a service name with a colon.
- [DOCS] `core`: the IPv6 section drops the experimental label for what is tested, fixes the `USE_IPV6` example and Docker prerequisites, and adds IPv6-only settings and limits.
- [DEPS] `ui`: update Ace to 1.45.2 and refresh the vendored ipaddr.js 2.5.0 distribution.
- [FEATURE] `installer`: route downloads and package tools through `HTTP_PROXY`/`HTTPS_PROXY`, honoring lowercase overrides and `NO_PROXY`. (Fixes #4040)
- [BUGFIX] `installer`: warn Debian and Ubuntu users when their PostgreSQL client may be too old to back up an external server, with manual PGDG instructions.
- [BUGFIX] `redis`: IPv6 Redis and Sentinel endpoints now work in core storage, sessions, shared Python clients, and API rate limiting; Cluster primary connections accept discovered IPv6 hosts.
- [BUGFIX] `redis`: Redis-only bans remain enforced while a Redis Cluster slot migrates; transient `TRYAGAIN` replies retry within a fixed bound and exhausted lookups retain explicit Redis error reporting.
- [SECURITY] `core`: an IPv6 address is now one ban whatever its spelling (expanded, upper case or IPv4-mapped), in every ban, unban and lookup path, including bans stored under another spelling by an older version. An IPv4-mapped IPv6 client (`::ffff:a.b.c.d`) is judged as its IPv4 address by bans, the TLS ClientHello check and the request context.
- [SECURITY] `crowdsec`: a decision for an IPv4 address blocks a client that connects as its IPv4-mapped IPv6 address, and the reverse; every spelling of an IPv6 decision matches.
- [BUGFIX] `core`: the API bans and unbans an IP address under its canonical spelling and refuses non-object bodies or values that are not addresses (zone id, brackets, prefix) with HTTP 400.
- [BUGFIX] `reversescan`: an IPv6 client is scanned with a bracketed address, and a port that could not be tried is no longer cached as closed.
- [BUGFIX] `blacklist`/`dnsbl`/`greylist`/`realip`/`whitelist`: feed lines carrying an IPv6 zone id (`fe80::1%eth0`) are ignored instead of breaking the list.
- [BUGFIX] `backup`: reject wrong-engine, renamed, incomplete and damaged backup archives before clearing database tables.
- [BUGFIX] `backup`: exclude transient database write-probe tables from consistent backups and bound transient dump retries to five attempts.
- [BUGFIX] `backup`: support MySQL 8+ dump and restore clients against MySQL and MariaDB without legacy TLS flags, column statistics or GTID flush privileges.
- [BUGFIX] `linux`: refuse to stamp a newly installed version onto a database whose required migration has not run.
- [UI] `Web UI`: the global settings page says that "Apply to all services" applies only the settings changed in the save, and asks for confirmation, listing the services, before replacing their values.
- [BUGFIX] `core`/`api`/`ui`: IPv6 values of `API_LISTEN_IP`, `API_LISTEN_ADDR` and `UI_LISTEN_ADDR` now produce valid listeners.
- [BUGFIX] `logging`: a bracketed IPv6 syslog address such as `udp://[2001:db8::1]:514` is used instead of being ignored.
- [BUGFIX] `badbehavior`: service-scoped bans retain evidence only from the banned service. `BAD_BEHAVIOR_REPORT_MAX_EVENTS` (default `100`, at most the threshold) and `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` (default `512` bytes) bound report evidence. Store live HTTP-origin ban evidence once and load it on demand; stream-origin bans retain capped inline evidence. Persisted reports preserve bounded snapshots.
- [BUGFIX] `badbehavior`: offences are counted in the window they happened in, so a late timer tick no longer counts expired offences toward the threshold. A detect-mode or whitelisted service that crossed the threshold first no longer hides a block-mode service that crossed it too, and a ban that the local store refuses (no memory) is still published to Redis when `USE_REDIS=yes`. (Fixes #4306)
- [BUGFIX] `core`, `stream`: a worker timer tick that fails, returns early or is never dispatched no longer ends the recurring timer of that worker for good, so the plugin timers (bad behaviour counting and bans among them) keep running on HTTP and stream workers.
- [BUGFIX] `cache`: bound local-cache IPC events to five minutes and flush L1 after lost invalidations to prevent stale entries and request stalls.
- [DEPS] `bunkerweb`: update Brotli to 1.2.1, headers-more to 0.41, lua-resty-dns to 0.24 and lua-resty-redis to 0.34.
- [DEPS] `modsecurity`: update libinjection to 4.0.1 to fix signed-byte XSS scanning and LIKE expression tokenization.
- [BUGFIX] `core`: normalize IPv4-mapped IPv6 list matching and build valid reverse-DNS names for IPv6 addresses containing IPv4 tails.
- [DEPS] `redis`: update the Redis Cluster client to 1.7.0 and support IPv6 discovery and redirect endpoints while retaining node TLS verification.
- [DEPS] `all-in-one`: update Go to 1.26.10 for CrowdSec builds.
- [BUGFIX] `db`: Web UI login locks no longer report more than the configured lockout duration when MySQL rounds a failure timestamp to whole seconds.
- [BUGFIX] `ui`: DataTables sort controls use translated header text for accessible names.
- [BUGFIX] `ui`: table column preferences tolerate corrupt or outdated browser storage, and the Reports Date toggle is saved.
- [BUGFIX] `ui`: the Logs search box stays visible below the sticky toolbar. (Fixes #4027)
- [BUGFIX] `ui`: dashboard blocked-request counters include every non-detect report, regardless of response status.
- [BUGFIX] `ui`/`api`: Reports and Bans filters preserve commas, semicolons, ampersands, angle brackets, and quotes in selected values. API `search_panes` now percent-decodes individual values; callers must encode literal percent signs as `%25`.
- [BUGFIX] `autoconf`: bound Kubernetes API calls and mark stalled configuration lock holders unhealthy so liveness probes can recover them.
- [BUGFIX] `autoconf`: reconnect quiet Kubernetes watches while retaining resource versions and preserving health failures for broken connections. (Fixes #4064)
- [BUGFIX] `autoconf`: publish GatewayClass, Gateway, listener and route-parent status only for owned resources, without status-triggered configuration loops. Requires Gateway API status RBAC. (Fixes #4058)
- [BUGFIX] `autoconf`: retry Kubernetes configuration deferred while the scheduler was busy without requiring another event. (Fixes #4107)
- [BUGFIX] `autoconf`: fall back to port 80 with a warning when an Ingress names an absent Service port.
- [BUGFIX] `autoconf`: encode IPv6 pod addresses correctly in Kubernetes instance DNS names.
- [BUGFIX] `bwcli`: use the Linux package's Python interpreter so bundled dependencies load correctly.
- [SECURITY] `docker`: refresh Debian apt and libapt-pkg7.0 from 3.0.3 to 3.0.4, fixing CVE-2026-109518 in component images.
- [BUGFIX] `core`: unknown denial reports retain the service security mode.
- [BUGFIX] `modsecurity`: multipart denials report their rule IDs; matched request data is bounded. (Fixes #4012)
- [MISC] `templates`: the low security template sets `CROSS_ORIGIN_EMBEDDER_POLICY` to `unsafe-none`.
- [FEATURE] `headers`: the default Permissions-Policy denies `unbounded-element`.
- [BUGFIX] `limit`: HTTP and stream connection limits honor `SECURITY_MODE=detect`.
- [BUGFIX] `logger`: all SQLAlchemy loggers inherit `DATABASE_LOG_LEVEL`.
- [BUGFIX] `redis`: Sentinel nodes receive their own credentials and TLS options. (Fixes #4093)
- [BUGFIX] `scheduler`: unchanged plugins survive executable-permission normalization. (Fixes #4024)
- [BUGFIX] `core`: cached feed entries are revalidated before reuse, without wrapping user agents twice; removed feed URLs delete their cached rows using the relative cache name.
- [BUGFIX] `letsencrypt`: with `LETS_ENCRYPT_CONCURRENT_REQUESTS=yes`, failed up-front account registration falls back to sequential orders using canonical storage for that run.
- [BUGFIX] `letsencrypt`: keep ZeroSSL retry count and delay of 0 and reject names matching public suffix wildcard rules.
- [BUGFIX] `letsencrypt`: dashboard cleanup preserves other requests' temporary files and original API errors.
- [BUGFIX] `letsencrypt`: recover stale accounts reported by any RFC 8555 certificate authority.
- [BUGFIX] `customcert`: rejected replacements retain the served certificate and its managed inventory attachment.
- [BUGFIX] `crowdsec`: successful captcha validation no longer bypasses a later ban; expected exclusion logs use DEBUG.
- [BUGFIX] `crowdsec`: preserve stream decisions across reloads and same-container restarts, add `CROWDSEC_CACHE_SIZE` (default `100m`) and `CROWDSEC_METADATA_CACHE_SIZE` (default `24m`), query new clients before the first stream pull, and fence live lookups against unban refreshes.
- [SECURITY] `ui`: the Support page's configuration export redacts credentials inside header settings (`REVERSE_PROXY_HEADERS`, `CUSTOM_HEADER`, ...) and private key contents, and exported logs redact PEM private keys.
- [FEATURE] `cli`: `bwcli support` exports a support bundle (version, configuration, plugins, jobs, logs, NGINX configuration) with secrets redacted and IPs and domains anonymized, sharing its redaction with the Web UI export.
- [FEATURE] `db`: `DATABASE_CONNECT_TIMEOUT` (default `10s`) and `DATABASE_READ_TIMEOUT` (default `5m`) bound MySQL and MariaDB calls, and PostgreSQL gets the connect timeout and TCP keepalives but no query deadline, so a database that vanishes without a reset no longer blocks the scheduler, UI or API forever.
- [BUGFIX] `db`: plugin updates preserve same-numbered steps in other templates and remove deleted steps, custom configs and select options.
- [BUGFIX] `db`: read-only connection recovery no longer deadlocks, and removing a setting also removes its stored values on SQLite.
- [BUGFIX] `ui`: creating a user with multiple roles works on PostgreSQL and MariaDB, and an unknown role leaves no partial user.
- [BUGFIX] `db`: job-run pruning deletes by primary key to avoid MariaDB snapshot conflicts with concurrent inserts.
- [BUGFIX] `config`: preserve plugin order declarations for the `ssl_client_hello` phase and translate the setting and login throttle messages across supported languages.
- [BUGFIX] `ui`: a `before_request` plugin hook that raises, or whose plugin hooks fail to load, answers 500 on every page instead of serving the request without its check. Static files stay served.
- [BUGFIX] `ui`: bulk deletion and conversion of configs works for file-managed configs whose names contain a dot.
- [BUGFIX] `ui`: missing form fields on instance, job, plugin, PRO license, config, service, profile and TOTP routes redirect with their message instead of a bare 400.
- [BUGFIX] `ui`: deleting a plugin removes its stale routing state, so its former pages return 404 instead of 500.
- [BUGFIX] `ui`: oversized timestamps in the Basic Authentication and Bad Behavior dashboards fall back to the numeric and text display.
- [BUGFIX] `ui`: report dates carry their UTC offset in the table and CSV and Excel exports. (Fixes #4118)
- [BUGFIX] `ui`: the "More than 30 days" filter of the Bans page counts permanent bans, and sorting by time left follows the remaining time, permanent bans last.
- [BUGFIX] `ui`: the Biscuit authorizer accepts sessions that carry many grants with a raised fact ceiling.
- [FEATURE] `ui`: the NGINX failover banner links to the Logs page, with `error.log` selected when available. (Fixes #4028)
- [FEATURE] `core`: plugins can run code at the TLS ClientHello of every service and the default server through the new `ssl_client_hello` phase (a module-level `client_hello(hello)`, ordered by `PLUGINS_ORDER_SSL_CLIENT_HELLO`).
- [FEATURE] `core`: `utils.add_ban` accepts `opts.if_absent` for insert-only bans that never replace or extend an existing ban, locally or in Redis, and answers "added", "exists" or "error".
- [BUGFIX] `scheduler`/`worker`: reject job paths outside their plugin's jobs directory.
- [BUGFIX] `jobs`: infer the calling script when no explicit job path is supplied.
- [BUGFIX] `backup`/`db`: fail database dump errors and reject negative job-history limits.
- [BUGFIX] `api`/`ui`: refuse malformed stored bcrypt credentials with normal verification work instead of raising authentication errors.
- [BUGFIX] `api`: load YAML files with lowercase setting names while preserving alias precedence.
- [SECURITY] `cors`: `CORS_ALLOW_ORIGIN=self` matches the Origin exactly, so look-alike origins are denied when `CORS_DENY_REQUEST=yes`. Send `Access-Control-Allow-Credentials` only to an allowed origin, on preflight and real responses, and never with `CORS_ALLOW_ORIGIN=*`.
- [BUGFIX] `cors`: CORS preflight requests reach the plugin when `OPTIONS` is absent from `ALLOWED_METHODS`, and a regex `CORS_ALLOW_ORIGIN` no longer echoes an excluded origin in `Access-Control-Allow-Origin`.
- [BUGFIX] `core`: a URI `rewrite` in a custom config no longer skips access checks (bans, lists, rate limit, antibot, authentication, ModSecurity). With `ENABLE_INTERNAL=false`, CrowdSec still checks rewritten requests.
- [SECURITY] `ui`: failed logins (password, TOTP or recovery code) and wrong current-password prompts on the profile page are counted per client IP and username in the database; five failures in 15 minutes lock that IP or username for 15 minutes (`LOGIN_THROTTLE`, `LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_MINUTES`, `LOGIN_LOCKOUT_MINUTES`). If the throttle cannot be reached, login is refused with HTTP 503.
- [BUGFIX] `core`: compare each service against the requested setting value and preserve settings-read diagnostics; HTTP-only plugins no longer abort stream initialization and their settings remain available.
- [BUGFIX] `core`: resolver outages are retried instead of cached as empty DNS answers.
- [BUGFIX] `dnsbl`: count the first denial, cancel pending lookups, and avoid caching a clean verdict during a resolver outage, total or partial (some providers unreachable): the IP is checked again on the next request instead of being cached clean for 24 hours.
- [BUGFIX] `reversescan`: cancel pending port scans after a decision or thread error.
- [BUGFIX] `metrics`: reject invalid paging and sort direction in request queries.
- [BUGFIX] `redis`: return HTTP 500 when the key count is missing.
- [BUGFIX] `robotstxt`: log failed settings reads during initialization.
- [SECURITY] `antibot`/`country`: `ANTIBOT_IGNORE_URI` and `COUNTRY_IGNORE_URI` now match the normalized request path (alone, or joined with the query string) instead of the raw path, closing protection bypasses through paths NGINX still routes to the protected location (`//x`, `/%78`, `/./x`) with negative-lookahead patterns such as `^/(?!search)`. Existing raw-path patterns may need updating.
- [BUGFIX] `core`: whitelist, blacklist, greylist and antibot checks skip the reverse DNS lookup when no rDNS entry is configured. (Fixes #4057)
- [BUGFIX] `antibot`: a failed first challenge solve keeps the original destination and query string, and challenge URL aliases (`/./challenge`, `/%63hallenge`) can no longer be used as a post-solve target.
- [BUGFIX] `ui`: unchanged global settings saves no longer alter service redirect settings, including the default server; country flag URLs in the Reports Top Offenders table work again.
- [FEATURE] `ui`: setting drafts from the RAW editor are back (1.6.15 #3631): press `#` on a line to keep its value without applying it. Drafts made with 1.6.15 now stay drafts after the upgrade instead of going live; the API gains `draft_settings` on `PUT /global_settings/config` and `with_setting_drafts` on the settings reads.
- [SECURITY] `nginx`: update NGINX to 1.30.6 (CVE-2026-15176, CVE-2026-93479, CVE-2026-95101, CVE-2026-97629, CVE-2026-97205) in images, Linux packages and vendored source.
- [FEATURE] `bwcli`: publish the dedicated non-root CLI image as `bunkerity/bunkerweb-bwcli` with the same multi-architecture staging, alpha, beta, release-candidate and stable tags as the other component images.
- [FEATURE] `bunkerweb`: `HTTP_PORT` and `HTTPS_PORT` become **per-service** settings. Until now a service could only be reached on the ports of the whole fleet: the settings were `global`, and `www.example.com_HTTPS_PORT=9443` was refused at validation with "context of ... isn't multisite". Stream services have had per-service ports since 1.6.0 (`LISTEN_STREAM_PORT`), so this closes the gap. A service's list **replaces** the global one rather than adding to it — declaring any `HTTP_PORT*` for a service means that list is the whole list for it, which is what "this service listens on 9443" means to everyone who writes it; the two settings stay independent, and stream ports keep their existing merge behaviour. The default server follows automatically: it now listens on the **union** of the global ports and every port a service declares, so `DISABLE_DEFAULT_SERVER` and `DISABLE_DEFAULT_SERVER_STRICT_SNI` still apply on a port only one service uses — without that, the first block on such a port silently becomes the implicit default, an unknown SNI completes the handshake with that service's certificate, and an unknown `Host` reaches that service. Nothing changes for an existing installation: a global value keeps meaning "the default of every service", there is no schema change and no migration, and a configuration that overrides nothing renders byte for byte what it rendered before. Also documented for the first time: multiple **global** HTTP/HTTPS ports, which have worked since 1.6.0 and appeared in no documentation, the ports BunkerWeb reserves for itself (`API_HTTP_PORT`, `API_HTTPS_PORT`, `6000`, plus `7000`/`8888` in the all-in-one image), and the fact that container images cannot bind a port below 1024. Two consequences of a service moving off the fleet's ports are handled for you: absolute URLs built at request time (the HTTPS redirect, the CORS self origin, the setup-wizard check, the "access this service" link) carry the service's own port, and `POST`/`PATCH /services` refuse `LETS_ENCRYPT_CHALLENGE=http` for a service that declared HTTP ports of its own, because an ACME server only ever contacts public port 80 and follows no redirect — that refusal is on the per-service write paths only, so a fleet-wide `AUTO_LETS_ENCRYPT=yes` set through `PATCH /global_settings`, or a configuration pushed by autoconf, still reaches a moved service and fails in the certificate job instead.
- [BUGFIX] `bunkerweb`: two stream services on the same port stopped NGINX from starting, and no custom port was needed to hit it. `LISTEN_STREAM_PORT` defaults to `1337` and is a per-service setting, so two services of type `stream` that override nothing at all both rendered `listen 0.0.0.0:1337 reuseport;` — and NGINX binds listen *options* to the address:port rather than to the server block, so the second block setting one is fatal: `duplicate listen options for 0.0.0.0:1337`, then a refusal to start. `reuseport` is kept rather than dropped, because dropping it would change how accepted connections are spread across workers on every existing stream deployment; instead exactly one block per address:port emits it. A single-service deployment therefore renders exactly what it did before. TCP and UDP on the same number are two different sockets and both keep the option, and the SSL stream port never carried it in the first place.
- [BUGFIX] `bunkerweb`: `HTTP_PORT=""` — the documented way to disable HTTP listening — produced a configuration NGINX rejects. The three loops of the default server iterated the port settings without the emptiness guard the per-service templates have, so an empty value rendered `listen 0.0.0.0: default_server;` and NGINX refused it outright with `invalid port`. Same for `HTTPS_PORT=""` and for the HTTP/3 listener.
- [BUGFIX] `bunkerweb`: a mono-site instance rendering with `IS_LOADING=yes` claimed `default_server` twice on the same port — once in the service block and once in the default server, which is included precisely in that state — and NGINX refuses to start on `a duplicate default server`. The service block's guard now carries the same three conditions the HTTP/3 `reuseport` guard next to it already had. The boot path never reached this, because the instance renders its loading configuration with an empty `SERVER_NAME` and therefore no service block at all.
- [FEATURE] `backup`: old backups are now thinned by a **Tower of Hanoi ladder** instead of being deleted oldest-first, and that is the default. `BACKUP_ROTATION` is unchanged and still means "how many backup files to keep"; the new `BACKUP_ROTATION_STRATEGY` decides **which** of them are kept, and it defaults to `hanoi`. FIFO spends the whole budget on the most recent backups — `BACKUP_ROTATION` periods of restore depth and not one period more, so a daily schedule keeping 7 files cannot recover anything from eight days ago. The ladder spends the same budget on exponentially spaced restore points: full granularity near the present, coarser further back, reaching roughly 2099 daily periods with 24 files (issue #3271). The level a backup sits on is derived from the timestamp in its name, never stored, so nothing has to survive a restore for the ladder to keep working, and a backup that falls out of it can never be wanted again. **What this changes for an existing install:** the NUMBER of files deleted at each rotation is exactly the same — both strategies give up `count - BACKUP_ROTATION` files, so the new default can never delete more than the old one would — but they do not delete the same ones, and the difference is not confined to the old end of the list. The ladder buys its depth by thinning the recent window too: with a daily schedule at the default `BACKUP_ROTATION=7`, an established archive keeps one backup from each of roughly the last 1, 2, 4, 8, 16 and 32-day windows — ages of about 0, 1, 2–3, 4–7, 8–15, 16–31 and 32–63 days, the exact ages depending on where the current day falls on the ladder's fixed grid — where FIFO keeps the last 7 days, so three or four of the last seven days are given up in exchange for those older restore points. The most recent backup is always kept, and with one backup per day (and `BACKUP_ROTATION` of at least 2) so are the two most recent days; the trade is milder the larger `BACKUP_ROTATION` is — at 24 roughly the last three weeks stay contiguous, a span that shrinks slowly as the archive ages. Several backups in the same day count as one restore point and the extras are the first files a rotation gives up, ahead of anything older, so only the newest backup of each day survives once the budget is spent: a manual save before a risky change is safe only until the next backup of that same day, and it displaces that day's scheduled backup, which is then the one deleted. Nothing already on disk is deleted by the upgrade itself — the change takes effect at the next rotation, and every deletion is logged with the reason the file was picked. Set `BACKUP_ROTATION_STRATEGY=fifo` to keep the previous selection.
- [BUGFIX] `ui`: on a Linux package install the web UI looked for the API at the container-only default `http://bw-api:5000`, logged `API unreachable` and never left the temporary loading page until `API_URL` was written by hand. `bunkerweb-ui.sh` now defaults `API_URL` to the local API (`http://127.0.0.1:8888`), as the scheduler script already did; a value set in `ui.env` or `variables.env` still wins.
- [BUGFIX] `backup`: backing up a PostgreSQL 18 database failed outright. `pg_dump` refuses any server newer than itself, and every image installed Debian's unversioned `postgresql-client` meta-package, which resolves to 17 on the Debian 13 base — so on the `postgres:18-alpine` stacks the shipped manifests pin, both `bwcli plugin backup save` and the scheduled `backup-data` job aborted with `aborting because of server version mismatch / server version: 18.6; pg_dump version: 17.11` before writing a single byte. Restores kept working, because `psql` has no such gate — which is what made an installation able to restore a backup it could never take. The Scheduler, Worker, API, web UI, all-in-one and `bwcli` images now install `postgresql-client-18` from the PostgreSQL project's own apt repository — along with its `libpq5` and `postgresql-client-common` dependencies, which that repository also supplies on 64-bit — whose signing key is checked into this repository instead of being fetched during the build. That project publishes 64-bit packages only, so the `linux/386` and `linux/arm/v7` images keep Debian's 17 client and its existing ceiling — backing up a PostgreSQL 18 server needs a 64-bit deployment. A newer client dumps older servers, so the same binary covers 13 through 18 and nothing changes for an existing 16 or 17 deployment. On Linux the `.deb` packages now ask for `postgresql-client-18` and fall back to the distribution's `postgresql-client` when the PostgreSQL repository is not configured, so the package still installs everywhere it did before; a host that backs up a PostgreSQL 18 server needs that repository added. Fedora already ships an 18 client, and RHEL has always required installing one by hand.
- [FEATURE] `bwcli`: add a dedicated local-development Docker build target with all four database drivers and dump/restore clients, non-root/read-only-rootfs operation, standard core/external/PRO plugin paths, and `bwcli capabilities` to report API, database-client, and backup-volume readiness before use.
- [BUGFIX] `pro`: a forced PRO plugin update re-imports same-version plugins into the database instead of treating matching on-disk checksums as already up to date, which left plugin pages and hooks missing until a manual database edit. A version with no published preview bundle is now a no-change warning instead of a failed job that contaminates integration logs.
- [UI] PRO page: add a **Refresh UI plugins** button that makes the web UI re-extract its existing PRO plugins from the database and reload its workers, without downloading anything.
- [FEATURE] `bans`: bans are now stored in the database and survive a restart. Until now they only ever lived in each instance's `datastore` shared memory zone, mirrored to Redis when `USE_REDIS=yes`: restarting an instance without Redis lost every ban outright, and with Redis the enforcement came back only lazily, one IP at a time, as requests arrived — while `GET /bans` reported an empty list in the meantime. Every decision (web UI, API, `bwcli`, or an automatic bad-behavior ban) is now written to the new `bw_bans` table before it is sent to the instances, and a new `sync-bans` job reconciles the fleet with that table once a minute: it learns bans the database does not know about yet (including anything already in Redis, so upgrading needs no import step), restores the full set to an instance whose shared memory was emptied by a restart, and replays an unban to an instance that was unreachable when the operator issued it — previously such an instance came back still enforcing the ban and re-taught it to the whole cluster for up to `BAD_BEHAVIOR_BAN_TIME`. A revoke that cannot be persisted is refused for that reason, while a ban whose database write fails is still sent out, as before. Under Redis the job writes only to Redis and never pushes to the instances, which is what keeps their shared memory from filling up. **Breaking:** `GET /bans` (API) now answers from the database; the previous behaviour — what each instance is enforcing right now — moved verbatim to `GET /bans/instances`. The instances' own `GET /bans` gained optional `?start=&length=` pagination. Note that durability is not capacity: enforcement still reads the 64 MB `datastore` zone shared with every other plugin, so beyond roughly 100,000 bans you need to raise `DATASTORE_MEMORY_SIZE`.
- [FEATURE] `metrics`: the traffic baseline is now collected by default — `METRICS_BASELINE_SAMPLE_RATE` goes from `0` to `1`, i.e. one non-blocked request in a hundred is recorded as a sample of what normal looks like for each service. The anomaly detection that consumes it lands in a later release, and it can only learn from history that already exists, so the collection starts now; the client IP is never stored, the sampling costs nothing on the request path, and `METRICS_BASELINE_RETENTION_DAYS` (14) and `METRICS_BASELINE_RETENTION_MAX_ROWS` (2,000,000) bound the table. Set it back to `0` to opt out.
- [BUGFIX] `metrics`: no TCP/UDP report ever reached the reports view. A stream session is logged by the stream half of NGINX, which has its own shared memory, so those reports are handed to the HTTP half over the instance's own API before anything can query or persist them — and two independent faults stopped every single one. The endpoint rejected them as malformed, because it required `method`, `url` and `user_agent` on each record while the stream logger deliberately stops fabricating those for a session that never had them; and the sender compared the API's `200` against `ngx.HTTP_OK`, which does not exist in the stream subsystem, so even an accepted batch was read as a refusal and queued again. The result was silent and total: `/metrics/requests/query` and the web UI showed only HTTP reports, the `scrape-persist-reports` job stored none, and the instance logged `API refused stream reports with status …` every five seconds for as long as it ran. The endpoint now asks each record for what its own protocol carries, and the HTTP status constants have literal fallbacks so they mean the same thing in both subsystems.
- [BUGFIX] `bunkerweb`: a configuration push and a reload could overlap on an instance. `POST /confs` replaces the destination tree with `rm -rf` followed by `cp -R`, and nothing stopped a reload from landing inside that window — where it either failed its own `nginx -t` on a half-written configuration, or succeeded and ran `init_by_lua` against a truncated `variables.env`, leaving every plugin with the rules it could build from that partial read until something reloaded it again. The push now holds a lock for the duration of the swap and `POST /reload` takes the same lock, waiting for it up to 10 seconds, instead of racing it. A reload asked while a push is still sending its folders is refused as busy (`409` from the API).
- [BUGFIX] `ui`: the setup wizard never finished. Saving the form created the service correctly, then `/setup/loading` waited for a service with `USE_UI=yes` and redirected to itself forever, leaving a brand-new installation stuck on the loading screen. The wizard's service takes `USE_UI` from the `ui` template it is created with, and a value inherited from a template is deliberately not stored as a setting of its own — but the UI was reading the *stored* configuration, where it therefore never appeared. Both the wizard's landing page and its loading page now ask the API for the effective configuration. Same cause, same fix, for a completed setup that kept offering the wizard instead of the login page.
- [BUGFIX] `api`: an API user holding only write permissions could not log in at all, and was refused with `403 No permissions assigned to user` — a purge-only, ban-only or renew-only account was impossible to use, however correct its ACL. Two causes, both fixed: `POST /auth` derives the token's coarse read/write role from the permission name, and verbs such as `purge`, `assign`, `renew`, `revoke`, `clone` and `download` were in neither list it matches against; and even once a permission did resolve to write, the role could only be issued as `read` or as `read`+`write`, so write alone fell through to the same refusal. The coarse role only decides endpoints that have no fine-grained mapping, and the per-resource checks are unchanged, so a write-only account still gets strictly less than a mixed one.
- [BUGFIX] `api`: normalize IP addresses on ban and unban requests. `2001:0DB8::1` was stored exactly as typed, while the runtime keys its bans on nginx's `$remote_addr`, which is always the compressed form — so a ban entered in any other notation silently blocked nothing.
- [BUGFIX] `scheduler`: restarting a BunkerWeb container left several of its access controls inactive. The instance comes back and answers normally — healthchecks included — but it keeps its startup loading state until something pushes it a configuration, and nine core plugins gate `is_needed()` on that state: while it holds, the instance enforces no client certificates (`mtls`), no HTTP basic auth (`authbasic`), no blacklist, no rate limit, no DNSBL and no BunkerNet, the greylist and whitelist stop applying, and the timer-driven work (bad-behavior counting and the bans that follow, the metrics buffer flush, the sessions cleanup) stops too — silently, with nothing in the logs to say so. ModSecurity, the CRS, antibot and country filtering are unaffected: they do not read this flag. It takes a restart that preserves the instance's rendered configuration, which is what `docker restart` does. The scheduler only re-pushed to an instance it had caught as `down`, which a restart of ten or twenty seconds slips between two thirty-second healthchecks. The healthcheck now asks each instance for its own state through the new `GET /instances/{hostname}/health` and re-pushes when a reachable instance still reports itself as loading — on each of the first three passes, then once every ten minutes, since each attempt is a full configuration render and a reload of the whole fleet.
- [SECURITY] `bunkerweb`: restarting with a working kept configuration preserves its access controls and signals the Scheduler separately from the loading state. `KEEP_CONFIG_ON_RESTART` now defaults to `yes` on Docker. If the kept configuration fails to start, the instance falls back to the loading configuration once, as on a fresh boot, until the Scheduler re-pushes; nine core plugins gated by `IS_LOADING` are inactive during that fallback window, while ModSecurity, antibot and country checks still enforce. A stop request during startup never starts NGINX again. Set `KEEP_CONFIG_ON_RESTART=no` to start with the loading configuration deliberately.
- [FEATURE] `reverseproxy`: new `REVERSE_PROXY_STREAM_HALF_CLOSE` for stream (TCP/UDP) services. nginx closes a proxied stream connection as soon as the client closes its write side, so a client that half-closes and then waits for the reply reads nothing — protocols that work this way could only be served through a hand-written custom configuration. Off by default, matching nginx, so existing services are unchanged.
- [SECURITY] `headers`: the default `PERMISSIONS_POLICY` is resynced with Chromium's feature list — 54 features become 93, adding the whole `ch-*` client-hint family, `digital-credentials-*`, `publickey-credentials-remote-client-data-json`, `unload`, `webnn`, `device-attributes`, `keyboard-map` and others, all denied. `shared-storage` and `shared-storage-select-url`, which Chromium removed, are no longer listed (ported from 1.6.16). The non-existent `wildcards` entry is dropped, and the setting's own regex now accepts digits (`ch-ua-wow64` would otherwise have been rejected by the validator that guards the value you are allowed to set). The same list is applied to the default server, the error pages and the `high`/`medium` templates. **The web UI keeps `fullscreen`, `screen-wake-lock` and both `publickey-credentials-*` granted to `self`** — denying them, as the upstream value does, would silently disable passkey login and the threatmap's fullscreen and wall-display controls. Note that the new default also blocks client hints: a service relying on `Accept-CH` must re-allow the `ch-*` features it needs.
- [BUGFIX] `core`: appending to a list in a full shared dictionary evicts only what the append needs instead of overwriting the whole list, and reports a readable error when there is nothing to evict. A saturated `antiddos_metrics` zone was holding PRO anti-DDoS IPs over the threshold and aborting the logging phase for first-seen ones.
- [BUGFIX] `modsecurity`: `USE_MODSECURITY_GLOBAL_CRS` no longer breaks the configuration when no service is defined yet, where an empty allowed-methods list surfaced as a syntax error in the CRS setup file. (Fixes #3761)
- [BUGFIX] `modsecurity`: a request declaring an XML `Content-Type` with no body is no longer denied with a 400. Rule 200000 arms the XML processor from the header alone, so the empty body failed to parse and 200002/200005 blocked it, which broke WebDAV and SOAP clients. Genuine parse failures, including chunked bodies, are still blocked. (Refs #3682)
- [BUGFIX] `core`: a plugin reading a setting that does not exist no longer logs an error on every request. The message is throttled to once per setting, which is what it is worth: the condition is a configuration fact, not a per-request event, and at scale the log volume was the bigger problem.
- [SECURITY] `modsecurity`: update OWASP Core Rule Set to v4.30.0 (default), fixing charset and request-path inspection bypasses; retain v3.3.10.
- [DEPS] `geoip`: monthly refresh of the bundled DB-IP Lite country and ASN databases.
- [DEPS] `ui`: update DOMPurify to v3.4.17.
- [SECURITY] `all-in-one`: CrowdSec never started, however `USE_CROWDSEC` was set. supervisord parses `supervisor.d/*.ini` with a parser that strips everything from the first `;` preceded by whitespace, and the unit's `case ... esac` guard ends its branches with ` ;;` — so the 446-character `command=` was cut to 267, mid `sh -c '`, and supervisord could not shlex the unterminated quote. The program sat in FATAL while every other unit, the container healthcheck and the logs looked entirely normal, so an instance configured to run CrowdSec ran none of it. A regression test now parses all nine units the way supervisord does and fails if any `command=` loses a character.
- [SECURITY] `api`/`ui`: a name ending in a newline passed every name validator. Python's `$` matches at the end of the string *and* immediately before a trailing newline, so `"my_config\n"` satisfied `^[\w_-]{1,255}$` and became a filename — which breaks the line-based directory listing used when pushing configs to instances. Ten validators were affected, including the one guarding a path-supplied `plugin_id` on four API endpoints, i.e. attacker-influenced input reaching a filesystem path. All of them now anchor with `\Z`, and the error messages and OpenAPI descriptions quote the rule that is actually enforced. `LOG_RX`, which parses NGINX log lines and must tolerate a trailing newline, is deliberately unchanged.
- [BUGFIX] `ssl`: the HTTP-to-HTTPS redirect answered the ACME HTTP-01 challenge. `ssl` runs at position 0 of the access chain and `letsencrypt` at position 2, so the challenge was met with a 301 before letsencrypt's whitelist ever saw it. ACME servers follow that redirect, which is why it stayed hidden: validation still succeeded whenever port 443 happened to be reachable and the handshake happened to work, and failed precisely in the case the challenge exists for — a name issuing its first certificate, which by definition has none to present yet. `ssl` now declines to redirect that prefix without terminating the request, so the whitelist and every later plugin still run.
- [BUGFIX] `ui`: recreating the web UI container lost every 2FA enrolment. TOTP secrets are stored encrypted in the database, but the keys that decrypt them live on disk under `/var/lib/bunkerweb`, which the image symlinks to `/data/lib`. With no volume there, `docker compose down` then `up` — or any recreation after an image or environment change — generated a fresh key set, the stored secrets could no longer be decrypted, and the admin enrolment was dropped from the database. Every compose example now mounts a `bw-ui-data` volume on `/data`, which also persists the Flask session secret and the Biscuit signing key, and leaves `TOTP_ENCRYPTION_KEYS` optional. Restarting a container was never affected; losing its filesystem was.
- [BUGFIX] `ui`: the blocked-requests view scanned ten times the configured cap. `METRICS_MAX_BLOCKED_REQUESTS_REDIS` is a text setting whose shipped default is `10k`; `int("10k")` raises, and the bare `except` around it returned the `100000` fallback — so on the default configuration the UI scanned ten times what the Redis list is actually trimmed to, silently, with the log line that would have said so swallowed by the same `except`. The value is now parsed the way the Lua runtime parses it, and the `except` catches only an unreachable API.
- [BUGFIX] `ui`: the login page never said why you were sent back to it. Logging out for a reason — a revoked session, a password changed elsewhere, an expired absolute lifetime — redirects to `/login?reason=…`, and the route resolves and translates the matching message, but the template never read it. Every such notice was computed and dropped. The banner is now rendered.
- [BUGFIX] `ui`: a recycled web UI worker could log users out on every other request. Each gunicorn worker chose its session backend alone when it booted, from `USE_REDIS` in the database, so a worker booted before the scheduler stored `USE_REDIS=yes` kept file sessions while a worker recycled by `max_requests` a week later took Redis sessions, and a session written by one kind was invisible to the other, which gave a loop of logins and "CSRF session token is missing" errors. The gunicorn master now decides the backend once and publishes it to every worker, recycled ones included, so a `USE_REDIS` change takes effect at the next `bw-ui` restart
- [BUGFIX] `linux`: `API_TOKEN` set in `/etc/bunkerweb/variables.env` was ignored. The start script filters that file against a table of known settings by testing whether each key's *default* is non-empty, and `API_TOKEN` is the only setting declared with an empty default — so it was the only key the filter dropped, and the generated configuration carried no token at all. Every other setting worked, which is why it read as an API problem rather than a parsing one.
- [BUGFIX] `linux`: helpers running as the `nginx` user inherited `HOME=/root`. None of the four escalation helpers resets `HOME` and the services run as root, so anything resolving a dotfile from it failed on permissions — `libpq` looking up `$HOME/.postgresql/postgresql.crt` being the one that broke database connections. They now run with `HOME=/var/lib/bunkerweb`, which packaging already chowns to `nginx`.
- [BUGFIX] `db`: upgrading lost the saved value of a renamed setting. The upgrade deleted the old setting row before re-pointing the global and per-service values to the new name, and both value tables cascade on that delete, so on PostgreSQL and MariaDB the operator's `MODSECURITY_CRS_PLUGIN_URLS` value was destroyed instead of migrated to `MODSECURITY_CRS_PLUGINS`. Renames are now declared in one table and applied while both rows exist; the 1.6.15 upstream client certificate and key settings of both families (`REVERSE_PROXY_SSL_CERT*`/`REVERSE_PROXY_SSL_KEY*` and `GRPC_SSL_CERT*`/`GRPC_SSL_KEY*`) migrate to their `_SSL_CLIENT_*` names the same way. Values written with the old names anywhere else — Compose files, `variables.env`, container labels, Kubernetes annotations — are not migrated: BunkerWeb ignores them with a warning and the upstream stops receiving the client certificate, so rename them before upgrading (the upgrading guide has a `grep` that finds them).
- [BUGFIX] `scheduler`: a service or credential added after startup stayed invisible to part of the process. Publishing a new job environment rebound `os.environ` to a fresh dict, which a module that did `from os import environ` never sees — that name stays bound to the object that existed when it was imported. Three modules do exactly that and then read it at run time: the SIGHUP reload handler that builds the config-saver's environment, the database keyring source, and the certificate helpers. All three stayed frozen on the start-time snapshot until the scheduler was restarted. The environment is now mutated in place.
- [BUGFIX] `reverseproxy`: upstream TLS material took effect only once something else forced a re-render. The templates decide whether to emit `proxy_ssl_verify` and the client-certificate directives by testing for the files at *generation* time, so material cached after the last render emitted nothing at all — the configuration kept `proxy_ssl_verify off;` and upstream verification silently never turned on. Dropping the pair had the mirror problem: the directives stayed in the rendered configuration, so mutual TLS did not turn back off either. The job now asks for a regeneration in both directions.
- [BUGFIX] `backup`: restoring a MariaDB/MySQL backup failed on recent images. The restore path invoked `mysql`, a symlink MySQL 9 no longer ships. Both the dump and the restore now resolve the client the same way and adapt their TLS flags to the family they found: `ssl=false` in `DATABASE_URI` is honoured rather than ignored, a query parameter repeated in the URI no longer reaches the command line as a Python tuple, and a MariaDB client no longer fails verifying MySQL's self-signed generated certificate. The dump also passes `--no-tablespaces`, so it no longer requires the global `PROCESS` privilege.
- [BUGFIX] `reverseproxy`: a `REVERSE_PROXY_URL` written as a regular expression never matched anything. A value anchored with `^` or `$` — `^/api/v[0-9]+`, `/health$` — was rendered as `location ^/api/v[0-9]+ {`, a *prefix* location whose URI merely happens to start with `^`: NGINX accepts the configuration without complaint and the block simply never matches, so the request falls through to whatever else claims `/`. Anchored values now render as a regex location, and `X-Forwarded-Prefix` is no longer sent for them, since a regex is not a prefix. `GRPC_URL` and `REDIRECT_FROM` follow the same rule — all three plugins render a `location` into the same server block, so a value has to mean the same thing in each. A value that already carries an explicit modifier (`~`, `~*`, `=`, `^~`) is passed through untouched — it was already correct, and prefixing a second `~` onto it would produce a configuration NGINX refuses outright. The Kubernetes Gateway API controller anchors `RegularExpression` path matches so they take the same route. Because the `~` is now implicit, two different values can render the same `location`: the shared per-service path namespace therefore claims what NGINX will actually receive, so `^/api` and `~ ^/api` are recognised as one path instead of being waved through to fail the reload — at mutation time as well as at render time, since the two guards have to agree or one of them refuses a pair NGINX accepts.
- [BUGFIX] `certificates`: a renewed or replaced certificate could be recorded as deployed without ever reaching an instance. `deploy-certificates` writes the material and asks for a reload, but the push to the instances and the reload itself happen afterwards in the worker, so clearing the pending-change flag when the job finished meant "the job ran", not "the instances have it" — and a failure during that push was recorded as a success, with nothing to re-dispatch it. Instances then kept serving the previous certificate indefinitely. The acknowledgement now travels with the push and is applied only after the instances have the files and have reloaded; if that fails, the change stays pending and the scheduler redeploys.
- [BUGFIX] `pro`: asking for a Pro plugin update now (`force_pro_update`) was dropped whenever the download did not go through. The request was cleared the moment it was read, before anything was attempted, so a network failure, a refused licence or an unavailable API consumed it and nothing retried — the operator's explicit action silently did nothing. It is now released only once the remote has actually answered with plugin content, whether that installed something or confirmed everything was current; the paths that keep the current state on purpose (rate limiting, access denied) keep the request too, so the next run honours it.
- [BUGFIX] `jobs`: two jobs writing to the same plugin cache directory could destroy each other's work. Every job finishes by removing the files in that directory the database does not know about, and an atomic write stages its data there under a temporary name the database has never heard of — so one job's cleanup deleted another job's file mid-write, three times over, which is exactly the retry budget before the write is abandoned. The instance then silently lost the file (seen with the GeoIP databases, whose two jobs run together). Temporaries are now recognised and left alone, and only reaped once old enough to be leftovers of a killed process.
- [BUGFIX] `jobs`: on the all-in-one image and the Linux package, a job's fresh output could vanish the moment it was written. There, the instance and the jobs share `/var/cache/bunkerweb`, and a `/cache` push publishes by swapping that whole directory for the copy in the archive, so a file written between the archive being built and the swap was thrown away — the database kept the row, the disk lost the file, and the job had recorded a success (seen with the greylist lists). The worker's own push already held the cache publication lock against that; the three other publishers did not: the configuration push job, its failover rollback, and the two Let's Encrypt jobs pushing a certificate they had just obtained or renewed. All four now hold it across the push. The lock is a bounded wait: a job whose write cannot take it within ten minutes now fails visibly instead of recording a success for a file that was about to be deleted. Two more writers hold it as well: `push-configs` when it rewrites the job cache from the database (it could overwrite a job's fresh copy with a stale blob, so a regenerated or renewed certificate stayed on the old one after a reload), and the failover snapshot, which no longer fails with `No such file ... .bw-tmp` while a job writes to the cache.
- [FEATURE] `crowdsec`: investigation and decision management, ported from 1.6.16 (`80ff4d501`). Every CrowdSec remediation now records its evidence (source `lapi`, `appsec` or `failure_policy`, scenario, origin, expiry, per-instance connection id) into the report verdict, and a new **CrowdSec** page lists the configured connections, lets an administrator inspect the decisions, alerts and allowlists behind a banned IP (with an *investigate* link from the Reports and Bans rows) and remove a selected decision at the CrowdSec source. The API side is `GET /crowdsec`, `/crowdsec/{connection}/decisions|alerts|allowlists` and `DELETE /crowdsec/{connection}/decisions/{id}`, behind two new Biscuit permissions, `crowdsec_read` and `crowdsec_delete`: a token holding only `ban_delete` cannot remove a CrowdSec decision, and removal from the UI is behind the write gate and an explicit confirmation. `API_PERMISSION_ENUM` is a Python-side whitelist (the column is a plain string), so there is no schema change and no migration. The bouncer library follows 1.6.16: a decision cache with stream-mode generations and a per-worker lock in `/var/run/bunkerweb`, and `control.lua` at the plugin root so future upstream fixes port by diff. Two new operator settings, `CROWDSEC_MANAGEMENT_LOGIN` and `CROWDSEC_MANAGEMENT_PASSWORD`, feed the management operations; they are rendered only into the bouncer configuration and never logged. Known and deferred, inherited from 1.6.16: every reload starts a new decision-cache generation and old generations only expire with their own TTL, so a very large CAPI blocklist plus frequent reloads can fill `crowdsec_cache` and freeze delta application until the next successful snapshot.
- [BUGFIX] `jobs`: the self-signed certificate job could crash mid-run on the all-in-one image and the Linux package. It had openssl write `cert.pem` and `key.pem` straight into its live cache directory and only then cached them one by one, so a co-located `/cache` push landing between the two calls swapped the tree away and the second read failed with `No such file or directory` — the instance then kept serving the internal 10-year startup certificate. The publication lock added in this release covers the cache API, not a job writing into its own cache tree, and this was the first job to hit that gap in CI. Generation now happens in a private temporary directory and the bytes are handed to the cache API, which writes them under the lock; the regenerate path (algorithm, subject or expiry change, expired certificate, key mismatch) overwrites the on-disk copy again, which the first version of this fix had lost. The BunkerNet `data` and `send` jobs stop rewriting the instance id into the live tree on every run, and look the id up in the database under the `bunkernet-register` job that owns it, so a host without the file on disk no longer aborts them. Still exposed in the same way, and deferred: the CRS plugins download publishes its directory before snapshotting it.
- [BUGFIX] `scheduler`: a configuration change could be recorded as applied without ever reaching an instance. `push-configs` cleared the pending-change flags even on a run that had pushed to nobody, and nothing else re-raises them, so the fleet went on serving its previous configuration until an unrelated change happened along — the database held `USE_MODSECURITY=no` while the instance kept enforcing `yes`. The ordinary way to hit it is a restart: the instances are registered but the scheduler still has them marked `down`, so the run has nowhere to push *yet* and the change is pending, not inapplicable. It now leaves the flags set in that case, and the scheduler re-dispatches when an instance comes back up and again on its retry interval. A run that finds no instance registered at all still acknowledges, deliberately: autoconf will not register one while a change flag is set, and only a push clears those flags, so holding them there would deadlock the bootstrap instead of protecting anything.
- [BUGFIX] `web-cache`: purging a single URL reported an error whenever that URL was not in the cache — including every purge issued right after a "Purge all", which is the obvious thing to try. `ngx_cache_purge` answers "key not in cache" with `412 Precondition Failed` unless `cache_purge_legacy_status` is turned off, and only `404` was accepted as the no-op it is, so the instance failed the whole call with `500`, the API turned that into `503`, and the web UI flashed "Error purging web cache" for a purge that had nothing to do. Both codes are now read as "nothing to purge", and an instance that genuinely fails a purge now logs which URL and which status, instead of leaving that detail in a response body the caller discards.
- [FEATURE] `geoip`: the GeoIP databases moved into a core plugin of their own and are no longer locked to one provider. Country and ASN still come from the free DB-IP Lite editions with nothing to configure, but setting `MAXMIND_LICENSE_KEY` (plus `MAXMIND_ACCOUNT_ID`, optional but recommended) switches them to MaxMind — GeoLite2 or a paid GeoIP2 subscription, refreshed twice a week instead of once a month — and `GEOIP_COUNTRY_MMDB`/`GEOIP_ASN_MMDB`/`GEOIP_CITY_MMDB` accept an absolute path or an `http(s)` URL for a commercial or internal database. There is no source selector to keep in sync: whichever setting you fill in wins, in the order custom, then MaxMind, then DB-IP. A **city** database can now be fetched as well (`GEOIP_CITY=yes`), exposing `ctx.bw.city` to plugins and `$bw_city` to `LOG_FORMAT`; it is off by default and deliberately **not** bundled in the images, because DB-IP City Lite unpacks to 125 MB against 8 MB for country — above the default MariaDB/MySQL `max_allowed_packet`, so the job says exactly which value to raise rather than failing with a stack trace, and turning the setting back off reclaims the space. Every downloaded database is opened and its type checked before it is stored or sent to any instance, so a setting pointed at the wrong kind of database — or at something that is not a database at all — is refused instead of silently resolving nothing forever. The MaxMind license key is stripped from log output, including from download error messages, which embed the request URL. Existing installations need no action: the two `mmdb-*` jobs are replaced by `geoip-*` equivalents, the databases move from `/var/cache/bunkerweb/jobs/` to `/var/cache/bunkerweb/geoip/`, the stale copies are cleaned off instances automatically, and country and ASN are simply re-downloaded once.
- [FEATURE] `reverseproxy`/`grpc`: BunkerWeb can now present a client certificate **to** the upstream — mutual TLS on the backend leg, which had no equivalent before: the existing settings only verified the backend's own certificate. New `REVERSE_PROXY_SSL_CLIENT_CERT`/`_KEY` (file paths) and `_CERT_DATA`/`_KEY_DATA` (base64 or plaintext PEM) with a `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` selector, validated with OpenSSL and distributed to instances by the job that already handles the trusted CA, landing there with owner/group-only permissions. Both halves are required — a certificate without its key is refused rather than half-applied, since NGINX needs both directives or neither — and material of the wrong kind (a certificate pasted into the key field) is rejected before it can be cached. The reverse-proxy identity is per service and shared by `proxy_pass` and the stream context; gRPC carries its own identity in the matching `GRPC_SSL_CLIENT_*` settings, so one service can authenticate to its HTTP and gRPC backends with different certificates. In the stream context, a client pair, `REVERSE_PROXY_SSL_VERIFY=yes`, or an explicit protocol or cipher list is what turns on TLS to the backend (`proxy_ssl on`); a service that sets none of them keeps its current plaintext behaviour. Unrelated to the `mtls` plugin, which authenticates clients connecting to BunkerWeb.
- [FEATURE] `reverseproxy`/`grpc`: upstream TLS can now pin a certificate revocation list (`REVERSE_PROXY_SSL_CRL`/`_CRL_DATA`, `GRPC_SSL_CRL`/`_CRL_DATA` — the path wins over the data, and a configured path that is missing is an error rather than a silent fallback), restrict the protocol versions (`REVERSE_PROXY_SSL_PROTOCOLS`, `GRPC_SSL_PROTOCOLS`) and the cipher list (`REVERSE_PROXY_SSL_CIPHERS`, `GRPC_SSL_CIPHERS`) offered to the backend. A CRL is applied only while certificate verification is on. The material is validated and distributed by the same job as the trusted CA and the client pair.
- [FEATURE] `grpc`: gRPC services gain the knobs the reverse proxy already had — response headers to the client (`GRPC_HEADERS_CLIENT`), headers passed or ignored from the backend (`GRPC_PASS_HEADERS`, `GRPC_IGNORE_HEADERS`), buffer and request-body limits (`GRPC_BUFFER_SIZE`, `GRPC_MAX_CLIENT_SIZE`), an authentication subrequest (`GRPC_AUTH_REQUEST`, `_SIGNIN_URL`, `_SET`), and backend certificate verification (`GRPC_SSL_VERIFY`, `_VERIFY_DEPTH`, `GRPC_SSL_TRUSTED_CERTIFICATE`/`_DATA`/`_PRIORITY`). Several settings that used to accept any text are now validated (`GRPC_HOST`, `_CUSTOM_HOST`, `_HEADERS`, `_HIDE_HEADERS`, `_SSL_SNI_NAME`, `_NEXT_UPSTREAM`, `_INCLUDES`), as are their reverse-proxy twins; a value that was never valid NGINX syntax is refused on the next save instead of breaking the reload.
- [FEATURE] `reverseproxy`/`grpc`: a custom header whose name matches one BunkerWeb generates (`Host`, the `X-Forwarded-*` and `X-SSL-*` family, `TE`, the WebSocket `Upgrade`/`Connection` pair) now **replaces** the generated one instead of being sent alongside it, in both families and per location (dev issue #3936). Until now the two directives were both emitted and NGINX sent the generated value. This changes what the backend receives for anyone who relied on the duplicate.
- [FEATURE] `grpc`: new `GRPC_UNDERSCORES_IN_HEADERS`, the twin of the reverse-proxy setting. Because NGINX allows `underscores_in_headers` once per server, the directive is now emitted by the `misc` plugin when either family asks for it, and no longer by the reverse-proxy template — a service running both families used to be impossible to enable it on without a duplicate-directive error (dev issue #3950). Reverse-proxy services no longer force it `off` either, so an `underscores_in_headers on;` placed in an http-level custom configuration now applies to them.
- [FEATURE] `worker`: every shipped unit now runs a second worker process pinned to the `heavy` queue beside the one serving `default`. A single worker consuming both queues let two long plugin jobs occupy every slot and stall `push-configs` and the certificate renewals behind them; the split is structural, so the default lane can no longer starve. `WORKER_QUEUES` now defaults to `default`; the new `WORKER_HEAVY_QUEUES` (default `heavy`), `WORKER_HEAVY_CONCURRENCY` (default `1`), `WORKER_HEAVY_MAX_MEMORY_KB` and `WORKER_HEAVY_HOSTNAME` tune the second process, and an empty `WORKER_HEAVY_QUEUES` restores the single-process layout. Linux installs gain a `bunkerweb-worker-heavy` unit that is enabled, started, restarted and removed alongside `bunkerweb-worker`.
- [FEATURE] `reverseproxy`/`grpc`: backends can now be declared once as a named, reusable **upstream pool** — several servers, a load-balancing method (`round_robin`, `least_conn`, `ip_hash`), an optional `keepalive` count, and per-server `weight`/`max_fails`/`fail_timeout`/`backup`/`down` — and attached to several services, from a new Upstreams page in the web UI or the new `/upstreams` API endpoints. This brings shared pools, multiple backends, passive failover and upstream keepalive, none of which the per-service `REVERSE_PROXY_HOST` setting could express. A pool declares which consumer uses it: **HTTP** (`proxy_pass`) and **gRPC** (`grpc_pass`) pools attach to a service at a reverse proxy path, while a **stream** pool takes over a whole TCP/UDP service and replaces the single implicit backend the stream templates used to build; a `backend_ssl` switch selects `https://`/`grpcs://` over `http://`/`grpc://`. Attached pools are flattened into the next free `REVERSE_PROXY_*`/`GRPC_*` suffixes at generation time and only pools used by a service are declared, so inline settings keep their suffixes and their behaviour, an unused pool can never break a reload, and no migration is needed. **One path, one owner**: reverse proxy, gRPC and redirect all render a `location` into the same server, and NGINX rejects two `location` blocks with the same URI, so a path is now claimed across all three at once — an attached pool, an attached redirect, or an inline setting — and the conflicting change is refused with a message naming what already holds it and what to do about it, instead of shipping a configuration NGINX would reject. A pool's protocol must also match the service's `SERVER_TYPE` (an HTTP pool on a stream service used to emit a scheme into a stream `server` directive and break the whole configuration); the Upstreams page only offers the services that fit and hides the path field for a stream pool. A service can only carry one stream pool, and a pool attached to a service cannot be deleted before it is detached. This is the third consumer of the attachable-resource registry introduced by the certificates inventory.
- [FEATURE] `api`/`ui`: services now report their `server_type` (`http` or `stream`) alongside their template and security mode, so callers can tell the two kinds apart without a second query — used by the Upstreams page to only offer services a given pool can actually serve.
- [FEATURE] `redirect`: a redirect can now be stored once as a named, reusable rule and attached to several services, from a new Redirects page in the web UI or the new `/redirects` API endpoints — editing the rule updates every service it is attached to. Attached rules are flattened into the next free `REDIRECT_*` suffixes at generation time, so inline settings keep their suffixes, their NGINX precedence and their behaviour, and no migration or import is needed. Two rules claiming the same source path on one service — two attached rules, or an attached rule and an inline setting — are refused with an explicit message instead of letting `location` ordering pick a winner, and a rule attached to a service cannot be deleted before it is detached. This is the second consumer of the attachable-resource registry introduced by the certificates inventory.
- [FEATURE] `certificates`: a certificate attached to a service in the central inventory is now actually served. A new `certificates` core plugin materializes each service's primary attachment and hands it to NGINX in the `ssl_certificate` phase ahead of the settings-driven providers, which stay in place as the fallback, so nothing regresses for a service without an attachment. Attaching, detaching, renewing or revoking now signals the scheduler instead of waiting for the next scheduled run.
- [FEATURE] `certificates`: any plugin can register as a certificate source by declaring `extensions.certificate_source` in its `plugin.json` — a PRO or external provider no longer needs a core change or a schema migration to own inventory certificates, and the source filter in the API and the UI is built from that registry instead of a fixed list.
- [FEATURE] `certificates`: the custom and self-signed providers now mirror their material into the inventory, so the two sources that never had a UI of their own are visible and manageable from the certificates page; turning a provider off for a service detaches it again. Self-signed certificates past their renewal date are renewed automatically.
- [SECURITY] `certificates`/`instances`: the AES-256-GCM keyring protecting stored private keys and per-instance credentials is generated and persisted on first initialization when `CERTIFICATE_ENCRYPTION_KEYS`/`CERTIFICATE_ENCRYPTION_ACTIVE_KEY` are not set. Certificate writes previously failed outright and per-instance credentials silently fell back to the global API token. An environment-provided keyring still takes precedence and remains the recommended deployment: the database-stored fallback is envelope encryption only, since a database dump then contains both the key and the ciphertext it protects. `PATCH /metadata` can no longer overwrite the keyring.
- [SECURITY] `nginx`/`api`: create persistent per-instance internal self-signed certificates under `/var/lib/bunkerweb` before the first configuration render (the API certificate when `API_LISTEN_HTTPS=yes`), keeping private keys out of workers, the database and API transit. Startup now fails closed instead of falling back to plaintext; valid pairs survive restarts, while missing, corrupt or pairs expiring within 30 days rotate and require pinned clients to update their fingerprint manually.
- [FEATURE] `ui`: new Reports dashboard — a 4-tab view (Overview, Top offenders, Rules, Requests) over the persisted blocked-request metrics, with a shared range picker driving the timeseries, top-offenders, and top-rules queries.
- [FEATURE] `metrics`: attribute each blocked-request report to its origin network — new `asn_number` and `asn_org` columns on `bw_metrics_requests` surface the offending ASN in the Reports dashboard.
- [FEATURE] `stream`: TCP/UDP services now honor detect versus block mode, emit blocked-request reports through an authenticated local API handoff even when the public API is HTTPS-only, run the timer path required by bad-behavior bans, mirror global and service bans/unbans between the HTTP and Stream subsystems, and treat whitelist allows as terminal without creating false reports. HTTP and Stream report buffers stay isolated and retries are deduplicated before persistence.
- [FEATURE] `metrics`/`ui`: reports say which protocol they describe. Every stored report now carries a `protocol` (`http`, `tcp` or `udp`) and a TCP/UDP session records what it actually has — listen port, client port, bytes sent and received, session duration — instead of borrowing the HTTP columns. Stream sessions used to be written with `TCP` as their method, `tcp://host:port` as their URL, and a **403 invented for them**, because the report filter kept a row only when it was a 4xx or in detect mode; that filter now admits any non-HTTP row, so a session keeps its real NGINX status and the HTTP columns are left empty rather than filled with something that was never true. The Reports event log gains a Protocol column and filter (`protocol:stream` selects TCP and UDP together) plus the four L4 columns, hidden by default; CSV and Excel exports keep their existing columns and append the new ones. Rows stored before the upgrade, and any instance that predates it, are treated as HTTP — no action needed.
- [FEATURE] `ui`: the Templates page gained a card gallery — icon, real per-template usage count, plugin/config/feature badges, and View/Edit/Clone/Delete actions — replacing the flat DataTable; bulk delete is preserved via a card selection toggle feeding the existing confirmation flow.
- [FEATURE] `ui`: the Bans page gained a KPI header — active, expiring (≤1h), distinct countries and permanent-ban tiles, plus a "bans by reason" breakdown card — above the unchanged bans table.
- [FEATURE] `ui`: the Home dashboard gained a range-picker-driven trend chart and mini-tiles, a "top reasons for blocks" card, and a "Getting started" checklist (install BunkerWeb, register a service, activate MFA, activate PRO) that hides itself once every step is complete.
- [FEATURE] `ui`: `/logs` now opens on a live, multi-source tailing dashboard — level filter, grep, pause/resume, expand — aggregating every syslog-forwarded instance log file on the shared logs volume; the per-file ACE viewer, download and pagination are unchanged.
- [FEATURE] `plugins`: external, UI and PRO plugins can now be disabled without uninstalling them — a DB-backed `enabled` flag drops them from FS materialization (Configurator, Templator, JobScheduler, Lua plugin loader) while keeping their settings and jobs intact for re-enabling; core plugins remain bound to their `USE_*` master switch and cannot be disabled through the API. The Plugins page gained a marketplace-style card grid with tier chips, tabs (All/Enabled/Disabled/Community/PRO) and search.
- [FEATURE] `ui`: the Services, Instances, Configs, Cache and Jobs pages now share a neutral icon-button action row (`.icon-btn`/`.row-actions`) with colored hover states in place of colored outline buttons, and live health/job-status pills use a shared status-dot component.
- [UI] `plugins`: curated brand icon set (Tabler-derived, MIT) for plugin marketplace cards with light/dark variants.
- [FEATURE] `plugins`: plugins can now ship their own icon — an allowlisted `icon.svg`/`icon.png`/`logo.svg`/`logo.png` (core plugins in-dir, external/UI/PRO in their archive) is recorded on the `Plugins.icon` field and served via `GET /plugins/{id}/icon` (API, with `default-src 'none'; sandbox` CSP + `nosniff` + quoted inline filename, 512KB cap) through a login-gated UI proxy; marketplace cards resolve their icon field-first (shipped file → plugin.json icon string → boxicon fallback).
- [BUGFIX] `stream`: no TCP/UDP service could be configured at all. The comment block introduced above the new stream timer phase in `init-stream-lua.conf` was written in Lua syntax (`--`) but sits in NGINX context, where `--` starts a directive: `nginx -t` answered `unexpected "," in /etc/nginx/init-stream-lua.conf:270`, so every reload of a stack with a stream service was refused and the instance kept serving its previous configuration indefinitely. HTTP-only stacks never include the file and were unaffected.
- [BUGFIX] `scheduler`: every `once` job was dispatched twice on a cold boot. The scheduler's own initial configuration save raises every change flag, and since jobs moved to the workers those flags are cleared by the job that applies them rather than on dispatch — so the poll a second later still saw them set and, with no baseline recorded yet, read that as a brand new change and ran the whole batch again. The baseline is now taken right after the first dispatch. Visible consequence: `backup-data` produced a backup of the pristine database on first start, which is exactly what its "first start of the scheduler" guard exists to prevent — that job is now also held out of the first-start batch instead of racing its own guard.
- [BUGFIX] `api`/`ui`: the API rate-limited BunkerWeb's own control plane, and the web UI hung for a minute when it did. Every component talks to the API with the admin `API_TOKEN` from inside the same network, so the default `API_RATE_LIMIT` of 100 requests per minute per IP counted the UI, the Scheduler and the Worker as a single client — and a UI page render alone spends several calls, so a normal session crossed it within the minute. Worse, the shared HTTP client honoured the `Retry-After` the limiter sends back: `urllib3` retries `429` when that header is present and *sleeps* for its value, which is the remaining fixed window, so a single 429 parked a UI worker thread for up to 60 seconds inside a request — long enough for BunkerWeb's own 60 second proxy read timeout to close the browser's connection first, leaving the user on a dead page after a correct login. A request carrying the admin `API_TOKEN` is now exempt from rate limiting (it already grants full admin access, so limiting it protected nothing; a wrong token is still limited, and `API_RATE_LIMIT_EXEMPT_IPS` is unchanged), and the client no longer waits on `Retry-After` — a 429 surfaces immediately instead of blocking a thread.
- [BUGFIX] `api`: an `Authorization: Bearer` header carrying any non-ASCII character answered `500` instead of `401`. The token comparison passed the header value straight to `hmac.compare_digest`, which refuses `str` outside ASCII; both call sites now compare the encoded bytes through one helper.
- [BUGFIX] `api`: a Redis it could not reach took the whole API down. The rate limiter let the storage error propagate, so every endpoint answered 500 — including `/ping`, which is how the scheduler decides the API is reachable, so configuration pushes to the entire fleet stopped as well. The limiter now falls back to counting in process memory and re-checks the backend, as it always should have.
- [BUGFIX] `api`: `REDIS_SSL_VERIFY` was read and then ignored, so `rediss://` always verified the certificate — a Redis serving its own certificate was unreachable whatever the setting said, and every request paid a failed TLS handshake.
- [BUGFIX] `certificates`: `deploy-certificates` failed on every run of a stock installation, leaving the change flag set forever and the fleet on its previous material. Resolving the encryption keyring opens a database session when `CERTIFICATE_ENCRYPTION_KEYS` is not set, and it was resolved from inside another session, which closed the session the caller was still using. Eight further call sites had the same shape, including the one that reads the instance list.
- [BUGFIX] `certificates`: a self-signed certificate was considered due for renewal from the moment it was issued whenever its lifetime was 30 days or less (`SELF_SIGNED_SSL_EXPIRY=30`), so every job run re-issued it and pushed it to every instance. Renewal is now due after a third of the lifetime, still capped at 30 days before expiry.
- [BUGFIX] `certificates`: the Lua side aborted with "table index is nil" on every cold boot of a single-site instance, because `SERVER_NAME` is empty until the first configuration push.
- [BUGFIX] `backup`: restoring a SQLite backup could not work. The step meant to clear the database read an empty file, so clearing fell to the ORM's `drop_all`, which knows only the tables declared in the model — a table created by a plugin extension survived, and since a SQLite dump contains no `DROP` statements (unlike the MySQL and PostgreSQL ones) the restore died on "table already exists".
- [BUGFIX] `backup`: `bwcli plugin backup restore` restored the wrong archive, and rotation deleted the wrong ones, as soon as a directory held backups of more than one database engine — the file name puts the engine before the timestamp, so `backup-sqlite-…` sorted ahead of every `backup-mariadb-…` whatever the dates. Both now order by the timestamp, and a restore of an archive taken from another engine is refused before anything is dropped instead of emptying the database and failing halfway through the import.
- [BUGFIX] `backup`: `bwcli plugin backup save --directory` refused to create the directory it was given; it only ever worked because the scheduled job had created it at boot.
- [BUGFIX] `limit`/`antibot`: the request limiter blocked clients on the challenge that was supposed to let them through. Solving a challenge costs several requests inside the second the client needs — the redirect, the challenge page, cap.js's isolated widget iframe, then the POST carrying the token — against a default `LIMIT_REQ_RATE` of `2r/s`, so `USE_ANTIBOT=capjs` answered the token submission with 429 and a reload only made it worse. The antibot endpoint now has a fixed allowance of its own instead of the service's rule; it is deliberately an allowance and not an exemption, since a bot posting junk tokens still costs one call to the captcha provider per request.
- [BUGFIX] `autoconf`: every configuration change took the full 240 second timeout to apply. `push-configs` acknowledged the custom-config, plugin and instance changes but not the per-plugin configuration change, and nothing else clears it any more, so autoconf's readiness gate looped on "Scheduler is already applying a configuration" until it gave up and continued anyway.
- [BUGFIX] `worker`: job cache files never reached the instances. The worker sent them without the API token — it is resolved before the job's environment is overlaid — so each push was refused, and two debounce defects then swallowed the reload that should have followed.
- [BUGFIX] `linux`, `all-in-one`: log rotation runs on every pass instead of stopping after the first one of the day, and keeps fourteen generations. (Fixes #3838)
- [BUGFIX] `kubernetes`: the example manifests point `DNS_RESOLVERS` at the `kube-dns` Service, where the previous value named a Service most clusters do not have. (Refs #2524)
- [BUGFIX] `cli`: `bwcli` uses the configured `DATABASE_URI` instead of the loading render's SQLite default. (Fixes #3836)
- [BUGFIX] `linux`: the pre-upgrade backup no longer aborts the upgrade when the scheduler is stopped. (Refs #3836)
- [FEATURE] `instances`: an instance registered through the web UI, the API, or declared through the environment (`manual` — the Docker and Linux default) can now be enrolled with a single-use, time-limited enrollment code instead of sharing the global `API_TOKEN`. `POST /instances/{hostname}/enroll`, from the Instances page or the API, issues a code shown once; the instance redeems it at boot through the unauthenticated (but rate-limited like `/auth`) `POST /instances/enroll`, and persists its own credential at `/var/lib/bunkerweb/instance-credential.json` (mode 0600), after which it refuses the global `API_TOKEN` entirely and answers only to its own — `bwcli` running with no database access on such an instance now signs with that same stored credential instead of falling back to the global token. An enrolled credential can be rotated (two-phase; a 502 while the instance is unreachable rather than a silent partial rotation, and no force flag) or revoked from the Instances page or `POST /instances/{hostname}/rotate|revoke`; a revoked instance is refused at the single dial funnel every scheduler and worker call passes through. A config save no longer wipes an enrolled `manual` instance's credential — it used to delete and re-add every environment-declared row on every save, discarding whatever had just been minted. **Behaviour change**: `PUT /instances/bulk` no longer accepts `method="ui"` or `method="manual"`, since that call is a DELETE-by-method and would silently wipe every enrolled row of the given kind; `SaveConfigRequest` is unaffected.
- [SECURITY] `instances`: an instance that lost its own persisted credential after enrolling — the file deleted — now refuses to start instead of silently falling back to the global `API_TOKEN` it had already renounced. Both the container entrypoint and the Linux start script check the credential is usable right after redemption and exit rather than boot with no working credential at all. A container recreated with no data volume at all loses the marker together with the credential and boots as a fresh, unenrolled instance instead — that case is out of this guard's reach by construction.
- [FEATURE] `services`: the default server — the block that answers a request matching no configured service (unknown SNI, a raw IP, an unknown `Host`) — is now a reserved `default-server` pseudo-service instead of being rendered from the global configuration alone. It is a permanent, multisite-only row: configurable like an ordinary service (its own settings, its own page in the web UI, listed by `GET /services`) but refused everywhere deleting, renaming, cloning or billing it would make no sense. Three curated phase runners give it its own certificate, headers, access-control and error pages instead of borrowing whatever a service happened to declare, and stream gains a symmetrical opt-in default server of its own (`DEFAULT_SERVER_STREAM_PORTS`), listening only on TCP/UDP ports no service already claims. No schema change is involved; the row reuses the existing `wizard` method. See the multisite-only clarification below for when the row exists at all.
- [FEATURE] `services`: the reserved `default-server` service is **multisite only**, and now says so everywhere. With `MULTISITE=no` the reserved service is inert and invisible: `GET /services` does not list it, the web UI shows one sentence instead of the pinned entry, the reserved row's id never reaches `SERVER_NAME` (so it cannot leak into a rendered `server_name` directive or into a generated ModSecurity `Host` exclusion — a service of *yours* that happens to carry that name is a different matter, see the upgrade note below), and the three new phase runners are not rendered — the default server behaves exactly as it did in 1.6, the global `DEFAULT_SERVER_SSL_*` certificate override included. This matters because ten of the forty-two shipped `misc/integrations/*.yml` files, `docker.yml` and `all-in-one.yml` among them, never set `MULTISITE`. The row itself is not created on an existing single-site deployment; a brand-new install can create it before `MULTISITE` has ever been written, and it then sits in the database doing nothing. Set `MULTISITE=yes` and it is there at the next configuration save, without restarting the API. **Upgrade note**: if you already have a service named `default-server`, it is **not** adopted — an error naming it is logged at every boot, and the rename and delete refusals do not apply to it so you can move it out of the reserved name without editing the database. With `MULTISITE=no` it keeps being served exactly like any other service of yours — its name stays in `SERVER_NAME` and its `server{}` block is rendered — with a warning at each generation asking you to rename it before you switch `MULTISITE` on.
- [FEATURE] `customcert`: the default server can now present a certificate you configure instead of only the internal auto-generated self-signed one — new global `DEFAULT_SERVER_SSL_CERT`/`_KEY` (file paths) and their `_DATA` twins (base64 or plaintext PEM), applied through a dedicated `ssl_certificate_default` phase that only ever runs after every SNI-indexed provider has declined, so a certificate a service legitimately owns is never shadowed. A certificate whose SANs or Common Name also cover a configured service's `SERVER_NAME` is refused at the job, since NGINX would let a client complete the handshake on the unknown-SNI path and then reuse the same connection for that service's `Host` without redoing it.
- [FEATURE] `crowdsec` (all-in-one, opt-in): relay CrowdSec 1.8's AppSec bot-detection `challenge` verdict as CrowdSec's own interactive challenge page on the original URL instead of falling back to a ban — the bundled bouncer did not recognize `challenge` at all before this and treated it as `FALLBACK_REMEDIATION` (`ban` by default), so turning bot detection on banned real browsers outright. A `ban` verdict still ends on BunkerWeb's own 403, and the origin is never reached by a request under challenge. Ships with the all-in-one image's bundled CrowdSec bumped to 1.8.0.
- [BUGFIX] `crowdsec`: `CROWDSEC_EXCLUDE_LOCATION`'s documented prefix form matched nothing — the prefix arm logged that it was excluding the request and then fell through to the bouncer anyway, so only an exact match ever worked. It now actually excludes, which means an operator excluding an internal path used only to serve the challenge (e.g. `/crowdsec-internal`) now also disables bot detection for it, exactly as the setting has always claimed to do.
- [FEATURE] `metrics`/`ui`: a report or ban produced by CrowdSec now carries its actual verdict — the LAPI decision or AppSec verdict, its source, scenario, origin and duration where they exist — instead of the bare string `crowdsec`, and the Reports and Bans pages render it as a plain-language sentence. The "self-served" report filter (a remediation a plugin serves directly to the client without ending on a block status) widens from CrowdSec alone to also cover the security-workflow engine's redirects and antibot's challenge page. **Behaviour change**: a served CrowdSec AppSec challenge or captcha, a workflow redirect, and an antibot challenge page — all previously invisible to `/metrics/requests/query` and the Reports view because they answer with a 2xx/3xx, not a 4xx — now appear there, with a sentence naming what the visitor was actually shown.
- [SECURITY] `bunkernet`/`ui`: a client that was challenged rather than blocked is no longer treated as an attacker. Widening the report filter above meant every visitor antibot or CrowdSec's AppSec challenged now recorded a reason — and BunkerNet's reporting plugin publishes any request carrying a reason to the shared community threat feed, while the Reports page's "Ban all matching reports" bulk action counted and offered to ban every one of them. Both now key on the remediation that was actually recorded rather than on the mere presence of a reason: a `challenge`, `captcha` or workflow `redirect` is skipped by BunkerNet and excluded from the ban-all bulk action (which now reports how many rows it skipped), while a genuine `ban` or `block` is unaffected. **Behaviour change**: most unidentified visitors of an antibot-protected service are shown a challenge and are human — this stops every one of them from being published to BunkerNet's shared threat database and from being ban-all-eligible in the Reports page.
- [BUGFIX] `worker`: the all-in-one image's Celery worker never started, because the default `LOG_LEVEL=notice` — and any other value from BunkerWeb's own NGINX-derived vocabulary — was passed straight to `celery --loglevel`, which only accepts its own six values (`DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`/`FATAL`) and exits immediately on anything else, so no plugin job ever ran and the instance stayed on "Generating BunkerWeb config" indefinitely. `LOG_LEVEL` is now mapped to Celery's vocabulary before the flag is built, on every launch path (all-in-one, the standalone worker image, Linux).
- [BUGFIX] `reverseproxy`/`grpc`: the job that validates upstream TLS material only parsed the first certificate of a CA bundle, so a bundle with a corrupt later certificate was cached and NGINX then refused the reload; it validated the client certificate and its key independently, so a mismatched pair was cached with the same result; and it purged the cached CA, CRL or client pair on any failure, so a file that was briefly unreadable at job time silently turned upstream verification or mTLS off until the next successful run. Every certificate of a bundle is now checked, the pair's public keys must match, and a transient read failure keeps the last good material and reports the job as failed. An invalid replacement (a corrupt bundle, CRL or mismatched pair) no longer purges the last good copy either: the job logs the file it kept and exits with status 2. Services served only by an attached upstream pool, which the job used to skip, now get their CA, CRL and client pair cached as well.
- [BUGFIX] `worker`: a job that asked to be deferred was never re-dispatched, because the worker's Celery routing table mapped the task name to a function where Celery expects a route mapping and every publish through the worker app failed with `TypeError: 'function' object is not iterable`. The router is now declared in the form Celery evaluates; the scheduler-to-API dispatch path was not affected.
- [BUGFIX] `db`: a `bw_global_values` row left over from before the multi-layer `USE_TEMPLATE` merge fix — a saved value that exactly equals a currently-active template layer's own resolved default — is now cleaned up automatically the first time metadata is read, instead of staying in the database and continuing to shadow the value the template itself already provides.
- [BUGFIX] `modsecurity`: downloading the OWASP CRS plugin bundle no longer drops the previously-installed plugin set on a single network timeout — the download is retried, and a partial or failed run keeps whatever was already in place instead of leaving the instance with no CRS plugins active.
- [MISC] `db`: the Alembic revision generator now converges every column whose `server_default` is left undeclared in the model — previously two hard-coded columns, now the whole class (35 pairs) — instead of leaving each one to be rediscovered by hand in a future revision, and correctly creates the PostgreSQL enum type a model change reaches only by altering an existing column into one.
- [BUGFIX] `scheduler`: a configuration change pushed right after an upgrade could sit "pending" for up to 5 minutes even though every instance was already reachable — the scheduler refreshed each instance's reachability status only *after* dispatching the push, so the very first post-upgrade push saw a fleet it still believed was down from the previous process and deferred against it, leaving only the periodic 300-second retry to eventually recover. Status is now refreshed before dispatch, and the healthcheck pass now re-dispatches immediately when it finds every instance reachable and a change still pending, instead of waiting out the full retry interval.
- [BUGFIX] `autoconf`: on Kubernetes, an upgrade that replaced the instance's pod could leave the fleet deadlocked indefinitely instead of just slow to converge — the controller derives an instance's identity from its pod's FQDN, so the new pod is a *different* instance to the database than the one the pending configuration change was queued against; discovery, which would register the new pod and let the push retarget it, was itself gated on that same change finishing first. Instance discovery no longer waits on the scheduler's own apply flags.
- [FEATURE] `jobs`/`ui`: when `push-configs` deliberately defers because every registered instance is unreachable — waiting for one to come back, not a failure — the Jobs page now shows a distinct "Deferred" status (with the reason in its tooltip) instead of looking identical to an ordinary run that changed nothing, and the dashboard flashes a non-alarming warning banner linking to the Jobs page instead of staying silent while a change sits unapplied.
- [FEATURE] `plugins`: a job whose output a template reads declares `"regenerate": true` in `plugin.json` instead of asking for the re-render in code.
- [BUGFIX] `lua`: a service inherits the global value in `has_variable`, so a globally enabled setting is no longer invisible to hooks.
- [BUGFIX] `whitelist`: a service with whitelisting off no longer lifts a ban through its stored entries; the global list is gated too.
- [BUGFIX] `datastore`: warn once a minute, naming the sizing setting, when a write into a full shared dict evicts an unexpired entry.
- [BUGFIX] `reverseproxy`: `REVERSE_PROXY_URL` refuses spaces, `;`, `{`, `}` and accepts an explicit `~`, `~*`, `=` or `^~` modifier.
- [BUGFIX] `modsecurity`: `MODSECURITY_SEC_AUDIT_LOG` must end in `.log` under `/var/log/bunkerweb/`.
- [BUGFIX] `headers`: the three hardcoded `Permissions-Policy` copies now match the `PERMISSIONS_POLICY` default they had drifted from.
- [BUGFIX] `letsencrypt`: a wildcard group that cannot cover every configured hostname is refused instead of silently omitting names.
- [BUGFIX] `reverseproxy`, `grpc`, `redirect`: the rendered `location` operand is quoted, so a `"`, `#` or backslash cannot end the directive.
- [BUGFIX] `letsencrypt`: the ACME challenge location renders only where http-01 is used, and an empty token file no longer arms the bypass.
- [BUGFIX] `crowdsec`: the decision-cache prefix derives from a hash of the Local API URL, so adding an endpoint reshuffles no other namespace.
- [BUGFIX] `modsecurity`: a CRS plugin that fails to download or unpack keeps the previously installed plugin set instead of publishing a partial one.
- [BREAKING] stricter location/audit-log regexes: a refused value reverts to the default, `/` for locations, moving the rule to the site root.
- [BUGFIX] `crowdsec`: challenge state is namespaced per service, so a captcha solved on one service no longer validates on another.
- [BUGFIX] `linux`: `variables.env` values are assigned without eval, so a value can no longer run a command as root.
- [BUGFIX] `ui`: the temporary boot page no longer echoes the startup error file to unauthenticated clients.
- [BUGFIX] `api`: the Biscuit authorizer uses the `global_config` permission names, so non-admins are no longer refused on `/global_settings`.
- [BUGFIX] `api`: the HTTPS to HTTP retry keeps the whole instance hostname instead of stripping its leading characters.
- [BUGFIX] `config`: a wrapped base64 value and a bare declaration in a variables file no longer corrupt each other.
- [BUGFIX] `config`: a value with an embedded newline is refused: `SERVER_NAME` stops the scheduler, the others revert to their default.
- [BUGFIX] `cli`: `bwcli` reads `DATABASE_URI` from `scheduler.env` like the scheduler, so a Scheduler Only install uses the right database.
- [BUGFIX] `api`/`ui`: a plugin id in the push swap's reserved `.bw-` namespace is refused, so it can no longer survive its own deletion.
- [BUGFIX] `db`: `save_config` no longer empties the dict it was given, and more credential shapes are masked in the logs.
- [BUGFIX] `installer`: a same-core Docker downgrade (1.6.15 to 1.6.15-rc1) is refused, and the upgrade backup reads `DATABASE_URI` last-wins.
- [BUGFIX] `autoconf`: each Kubernetes watch has its own health marker, and a cluster path that is not a valid `REVERSE_PROXY_URL` is skipped.
- [BUGFIX] `ui`: the TOTP replay counter lives in the database, so a used code can no longer be replayed on another UI worker or replica.
- [BUGFIX] `ui`: a TOTP or recovery code is accepted unconsumed when the database is read-only, instead of locking every 2FA user out.
- [BUGFIX] `api`: `POST /services/{id}/convert` resolves to the `service_convert` permission instead of `service_create`.
- [FEATURE] `backup`: controlled downgrade — a per-release reversibility manifest and `bwcli plugin backup downgrade <version> --execute`.
- [BUGFIX] `db`: fix a session leak in `save_config`: the multisite global-settings pass parked a lock and a pooled connection in the API process.
- [BUGFIX] `worker`: a job's cache push and reload were dropped in silence when no instance was reachable; the next job that has one now carries it.
- [BUGFIX] Jobs page: a job's "Deferred" badge now clears once a later run delivers the cache push it was waiting on.
- [BUGFIX] `ui`: the reserved default server is no longer creatable from the wizard, counted as an online service, or offered as an attachment target.
- [BUGFIX] `api`: a Lua error while restoring a failed configuration push no longer leaks the swap lock, which answered 503 for the next 15 minutes.
- [BUGFIX] `api`: the swap lock is released only by the request that took it, so an expired holder can no longer drop its successor's fresh lock.
- [BUGFIX] `api`: a full `internalstore` zone is reported as such instead of as a configuration swap in progress, a swap an operator could never find.
- [BUGFIX] `api`: rescue directories left by a failed push are reaped after a week, instead of accumulating and being copied into every later backup.
- [BUGFIX] `ui`: a CSRF failure with no admin yet is sent to the setup wizard with the reason shown, instead of to a login page that only bounces back.
- [SECURITY] `ui`: the admin panel's Permissions-Policy is resynced with Chromium — 14 features added, the retired `battery` dropped.
- [BUGFIX] `api`: a custom-config write that landed with a warning is a 200 carrying that warning, not a 500 whose body was thrown away.
- [BUGFIX] `db`: an empty custom-config payload refused to prevent data loss now says so, instead of reporting the refused write as a success.
- [BUGFIX] `ui`: a custom config that names a service which does not exist is flashed as a warning instead of as a save error.
- [BUGFIX] `worker`: sizing a cache push no longer swallows the shutdown signal that stops the worker.
- [BUGFIX] `scheduler`: a refused custom-config write no longer triggers the regeneration that deleted the operator's on-disk custom configs.
- [BUGFIX] `db`: a custom-config commit that fails without an error message is reported as a failure instead of as a successful write.
- [BUGFIX] `db`: upgrading from 1.6.15-rc2 failed at startup with "No migration file found for database version"; that release is now in the chain.
- [MISC] `db`: upgrading to 1.7 now expires 2FA codes valid before the migration (a fresh code works, at most 33 s later) and forces a PRO re-check.
- [BUGFIX] `bunkerweb`: an instance that reloaded without its settings refused every configuration push forever; it now recovers on the next push.
- [BUGFIX] `worker`: a scheduled job could reload the instances while a configuration push was still rendering, leaving an instance unable to start.
- [BUGFIX] `worker`: the files of a job that ends while another reload is running for more than 5 minutes are now sent to the instances. The reload request expired before it was read, and the files stayed on the worker until a later push.
- [BUGFIX] `worker`: a cache archive that cannot be extracted no longer empties its folder on the worker: the previous files are kept. The CRS plugins and their list change together or not at all.
- [BUGFIX] `worker`: a plugin or cache file that the worker could not write is named on the job run and the change stays pending, instead of being reported as applied.
- [BUGFIX] `worker`: when the instances cannot be read from the database, or all of them are down, the worker no longer sends to the names in `BUNKERWEB_INSTANCES` without their port, credential and TLS pin. The push stays owed.
- [BUGFIX] `worker`: a full push waits for the upload of the cache as long as a job does (up to 120 seconds with many services), the rendering follows `LOG_LEVEL` when `CUSTOM_LOG_LEVEL` is empty, and a job that ends with `sys.exit("text")` is recorded as failed (`sys.exit()` alone: success without change).
- [BUGFIX] `worker`: a push no longer deletes a plugin folder that the scheduler kept (invalid, not saved or copied in by hand). A folder with changes that the worker replaces or removes is moved to `/var/lib/bunkerweb/replaced-plugins`, where the last five copies of each folder are kept. On Linux and all-in-one, the scheduler shares the folder and can replace it first, without a copy. An update leaves no file of the previous version. Two enabled plugins stored under one directory name are both refused, and the change stays pending. The folder of a plugin that was uninstalled before the upgrade can stay on a separate worker: the log names it, remove it by hand.
- [BUGFIX] `worker`: on Linux and all-in-one, before a push replaces or removes a custom configuration file that was added or edited in `/etc/bunkerweb/configs`, it keeps that file under `/var/lib/bunkerweb/replaced-configs/` (last five runs). An edit of a file that the scheduler had just failed to write is not recognised.
- [BUGFIX] `scheduler`: a configuration render no longer truncates `variables.env` mid-write, so an instance cannot read a half-written file.
- [BUGFIX] `api`: a failed plugin or export download carries the reason the API states, instead of the bare status with the body thrown away.
- [BUGFIX] `installer`: a Docker upgrade is verified by image identity, health and stability, and .env is read last-wins as Compose reads it.
- [BUGFIX] `services`: a single-site deployment named only `default-server` reached its instances with an empty `SERVER_NAME` and served nothing.
- [BUGFIX] `healthcheck`: `/healthz` answers `loading` while the instance is loading or reloading instead of always `ok`, and the container healthcheck matches the status exactly.
- [FEATURE] `reverseproxy`: `REVERSE_PROXY_MAX_CLIENT_SIZE` sets the body size, and the ModSecurity body limit, per URL.
- [FEATURE] `antibot`, `blacklist`, `whitelist`, `greylist`, `dnsbl`, `country`: match on a request header, name plus an optional PCRE regex on the value, as an ignore or list criterion. The value is a shared secret: it is stored as a password setting, never logged, and never cached.
- [BUGFIX] `linux`: a bare package upgrade no longer enables a broker and the Celery worker on a BunkerWeb-instance-only node.
- [BUGFIX] `ui`: a refused or partially-reverted service save no longer always flashes success; the flash type now follows the outcome.
- [BUGFIX] `ui`: a refused global-settings or PRO-key save no longer flashes success either; the flash follows the outcome like the service page.
- [BUGFIX] Security reports are refilled from the instances after Redis loses its list, instead of restarting the window from zero
- [PERF] Fewer Redis round trips per request and per Web UI call: one shared client, batched ban lookups and report scans
- [PERF] `REDIS_KEEPALIVE_POOL` now defaults to 64 and is documented as per NGINX worker; size Redis `maxclients` above workers x pool x instances
- [BUGFIX] `METRICS_MAX_BLOCKED_REQUESTS_REDIS=0` keeps reports out of Redis without blanking the reports page: the instances are read instead
- [BUGFIX] `ui`: a theme, language or DataTable column-visibility change is no longer dropped when a link is followed right after it.
- [BUGFIX] `ui`: a brief flash of the wrong ACE code-editor color scheme on the config/cache/logs/service editor pages is gone.
- [BUGFIX] `modsecurity`: a config save no longer trips the Web UI's CRS rules when the pasted content looks like an XSS pattern.
- [MISC] `bunkerweb`: the reserved `default-server` id strip now routes through one shared helper everywhere (internal refactor, no behaviour change).
- [MISC] `bunkerweb`: a startup warning is logged when `DISABLE_DEFAULT_SERVER_STRICT_SNI` is enabled but has no default server to apply it to.
- [BUGFIX] PostgreSQL databases from before 1.6.0 can upgrade straight to 1.7 again instead of hanging
- [BUGFIX] Upgrading from a database a 1.5.6 release created no longer fails on a missing foreign key
- [FEATURE] `api`/`ui`: services can now be declared `redirect_only` from their settings page, and the services list flags every service that could become one.
- [FEATURE] `api`/`ui`: a `redirect_only` service will stop consuming a PRO service slot once redirect-only billing goes live; it stays a full service everywhere else.
- [BUGFIX] `ui`: a service's declared mode was silently reset to `standard` by the next ordinary save of its settings page.
- [FEATURE] `scheduler`: `JOBS_DAILY_TIME`/`JOBS_WEEKLY_DAY` set when daily/weekly jobs run, instead of drifting at every scheduler restart.
- [FEATURE] `plugins`: plugins can declare phase order in `plugin.json`; PRO and external plugins run before core plugins that do not pin themselves first.
- [FEATURE] `plugins`: computed plugin order is final after startup, preventing plugins from silently overriding `PLUGINS_ORDER_<PHASE>`.
- [FEATURE] `plugins`: core plugins can pin themselves ahead of PRO/external plugins with `order.<phase>.before: ["*"]`.
- [FEATURE] `plugins`: core, external and PRO plugins can ship translation catalogs merged into the admin UI.
- [FEATURE] `ui`: plugin pages get the supported `PLUGIN_API` data surface; the retired 1.6 `DB` handle names the plugin in its error.
- [BUGFIX] `jobs`: plugin `async` jobs are now routed to the `heavy` job queue, which a dedicated worker process consumes by default.
- [BUGFIX] `plugins`: malformed `plugin.json` files are refused identically by the config generator and NGINX runtime, with a field and cap error.
- [BUGFIX] `plugins`: corrupt or non-object `plugin.json` files no longer crash NGINX startup.
- [BUGFIX] `ui`: a plugin page with `actions.py` but no `pre_render` no longer shows another plugin's data.
- [MISC] `db`: the 1.6.15-rc3 and final 1.6.15 migration revisions are part of every supported upgrade chain.

- [FEATURE] `config`: `CUSTOM_CONFIGS_DRIFT` controls whether changed projected `.conf` files are overwritten (`overwrite`) or left pending (`refuse`).
- [FEATURE] `resources`: add built-in `ai-search-crawlers`, `ai-training-crawlers`, `ai-user-fetchers`, `good-bots` and `private-ranges` groups.
- [FEATURE] `letsencrypt`: DNS-01 now uses `certbot-dns-multi` and the lego provider catalog, adding providers while retaining legacy names.
- [DEPS] `bunkerweb`: vendored LuaJIT 2.1-20260701 → 2.1-20261023, Mbed TLS 4.1.0 → 4.2.0, lua-cjson 2.1.0.18 → 2.1.0.20, lua-resty-http 0.17.2 → 0.18.0 and lua-resty-openssl 1.8.0 → 1.9.0.
- [FEATURE] `redis`: `REDIS_SSL_CA` lets Redis/Valkey TLS clients trust a private PEM CA bundle, including the NGINX Lua request path.
- [FEATURE] `misc`: `SERVICE_MODE` declares whether a service is `standard` or `redirect_only` for PRO quota classification.
- [FEATURE] `ui`: add a Timings page aggregating per-plugin phase costs from `METRICS_COLLECT_TIMINGS` across the fleet.
- [FEATURE] `ui`: serve `/robots.txt`, `/security.txt` and `/.well-known/security.txt` without authentication.

- [BUGFIX] `letsencrypt`: `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` now follows its help (`yes` blocks Public Suffix List domains, `no` allows them); 1.6 applied it inverted, so operators who set `no` to get the check must flip it to `yes`.
- [FEATURE] `misc`: the default server now enforces `ALLOWED_METHODS` too, so an unknown `Host` or a by-IP request using another method is answered 405.
- [SECURITY] `ui`: sessions without the `write` permission could still create, edit, import and delete custom configs, services and other resources; every write route now checks the permission, not only the database read-only flag. Pinging an instance is a health probe, not a write, so it stays available to such sessions.
- [SECURITY] `ui`: a plugin's translation catalog can only translate keys under its own id and can no longer shadow another plugin's strings; the catalog script escapes line separators.
- [BUGFIX] `ui`: the browser translation catalog cache is busted when an installed plugin catalog changes, so new plugin strings show up without waiting for the 24-hour cache.
- [BUGFIX] `plugins`: an invalid `order` block in a plugin manifest is now refused whole by the Lua runtime as well as by the scheduler, instead of being partly applied, and its warnings are capped.
- [BUGFIX] `api`: cache download filenames are quoted in the `Content-Disposition` header; plugin actions restore `sys.path` exactly; the plugin-name length message says 4 to 64 characters.
- [BUGFIX] `db`: a database last run by 1.6.16-rc1 now upgrades to 1.7 (its revision is part of the 1.7 chain).
- [FEATURE] `backup`: the controlled rollback now targets 1.6.16, 1.6.15 and 1.6.14, measured on the four engines. All three run in place on SQLite and PostgreSQL and require a restore on MariaDB and MySQL. 1.6.17 and newer releases have no measured pair.
- [BUGFIX] `ui`: row actions on `/redirects`, `/upstreams` and the workflow rule editor did nothing, and reopening a saved workflow could silently wipe its rules. `tojson` escapes `<`, `>` and `&` but not `"`, so the double-quoted `value="{{ x | tojson }}"` attribute these five templates used truncated at the first quote inside the JSON; the attributes are now single-quoted, and the workflow editor refuses to save over a definition it could not parse instead of falling back to an empty rule set.
- [BUGFIX] `ui`: creating a redirect or an upstream lost the typed values on a server refusal — the server's validation regexes were never mirrored client-side, and an error like "Invalid value for REDIRECT_TO" named the internal setting instead of the field the user filled. Both forms now validate against the server's own pattern as you type, show a translated refusal message, and reopen with the input restored after a server-side refusal too.
- [BUGFIX] `ui`: fix a spurious logout on the first request served by every recycled Gunicorn worker. A worker only switched its session-cookie name from the default `__Host-bw_ui_session` to `bw_ui_session` inside `before_request`, so its first request read the wrong cookie, came up anonymous, and overwrote the real session with a fresh one; the cookie name is now resolved per request instead of once per worker. Switching the session backend from files to Redis (or upgrading from a file-only install) no longer signs everyone out either — a session missing from the new backend now falls back to the old one until it is naturally rewritten there.
- [BUGFIX] `ui`: anonymous requests (health probes, unknown URLs) no longer create a session in Redis or run every plugin's login-only context hook, which used to log a `letsencrypt` orphan-check line on every such hit.
- [SECURITY] `ui`: the 403 "Access Denied" page and the new dedicated 404 page now carry the same CSP nonce as the response header instead of an empty one — every inline script on those pages, including the one wiring the page itself, was silently blocked by the Content-Security-Policy before this fix.
- [BUGFIX] `ui`: the Sessions list on the profile page shows the real last-activity time again; it was updated from a background thread with no request context, so the update silently did nothing.
- [SECURITY] `api`: `POST`/`PATCH /users` stored the supplied password verbatim instead of hashing it, so logging in as that user then failed outright (bcrypt cannot check a plaintext hash). Both routes now store a bcrypt hash like every other password path.
- [SECURITY] `ui`: the `/support` download buttons (logs, full configuration, per-service export) are now gated behind the write permission like every other write-only control, instead of being shown to read-only users who only found out from a 403 after clicking; the configuration export no longer includes secret setting values.
- [SECURITY] `ui`: secret settings (the PRO license key, `API_TOKEN`, stored passwords) are no longer written into any web UI page's HTML.
- [UI] `ui`: the PRO page now says when the stored license key was rejected or has not been checked yet, instead of leaving the state unexplained.
- [BUGFIX] `ui`: fix the login-page language switcher — the hidden CSRF input had no `id`, so the switcher's script silently found nothing to read and the language-change request never fired.
- [BUGFIX] `ui`: logging in reset the user's saved language back to the default instead of keeping their preference.
- [SECURITY] `ui`: fix a username-enumeration oracle on login — an unknown username returned a 500 instead of the same 401 a wrong password gets, and skipped the bcrypt check entirely, so it also answered faster. A dummy bcrypt hash now equalizes both the response and the timing.
- [BUGFIX] `ui`: breadcrumbs no longer show raw, untranslated catalog keys for dynamic segments (service, config and other resource names); the "UI is starting" boot page no longer crashes on an unhandled value; flash toast headers, delete-confirmation wording, the MFA reminder and the `/groups` counts no longer mix untranslated English into translated sentences or use unpluralized copy for plural counts.
- [BUGFIX] `ui`: fix WCAG AA contrast across the web UI — alerts, status pills, plugin metric cards, and muted/sidebar text — in both the light and dark themes.
- [BUGFIX] `ui`: fix several elements overflowing the viewport on narrow (390px-wide) screens: the navbar user menu and language button, the workflow editor's rule rows, the `/home` chart, the login/TOTP language pill, and the template settings list.
- [UI] `ui`: creating a service with an invalid server name now marks the field and keeps the form instead of losing it; cloning a service now keeps its template list exactly; refused create forms on `/instances`, `/certificates` and resource groups now reopen with their input and a readable error.
- [BUGFIX] `ui`: template ids are now validated (letters, digits, `.`, `-`, `_`); a request with an invalid one returns 400 instead of 500.
- [BUGFIX] `ui`: bans now show the correct date in every timezone, and a ban's custom "update duration" end date must now be in the future — picking one in the past used to be accepted silently and made the ban permanent.
- [UI] `ui`: the profile e-mail field can now be cleared.
- [SECURITY] `ui`: service pages no longer write stored password settings into the page.
- [BUGFIX] `ui`: CrowdSec now gets a proper sidebar entry instead of falling back to the generic "Extra Pages" mechanism, which used the wrong icon and section.
- [BUGFIX] `plugins`: a manifest declaring only `extensions.downgrade` (with none of `api`/`db`/`config`/`activation`/`certificate_source`) is now accepted instead of refused.
- [BUGFIX] `ui`: documentation and license links pointed at the exact running pre-release version and 404'd, since alpha/beta/rc docs are hidden by design; they now fall back to the `latest` docs when the running version has no published docs.
- [BUGFIX] `ui`: the What's-new recap no longer shows a release's placeholder `??` date; a release whose date is not yet set has its date hidden instead.
- [BUGFIX] `ui`: edit modals on `/redirects` and `/upstreams` now reopen with the typed input kept on a server refusal, matching the existing create behavior; readers (no write permission) no longer see live `/support` download buttons that 403 on click — the buttons are disabled with an explanatory tooltip like every other write-gated control.
- [BUGFIX] `ui`: fix low-contrast inline `<code>` on dark cards, missing tooltips on truncated long setting names, and unnamed multivalue add/remove buttons; an invalid plugin-setting value left a red border with no explanation after the field lost focus and now shows the real validation message, and a failed plugin upload now shows the server's actual error instead of a generic "Failed".
- [BUGFIX] `common`: certificate-parsing errors from the underlying `cryptography` library no longer leak raw library text to callers outside the upload path that already re-checked the file itself; every caller now gets the same plain "not a valid PEM" message.
- [BUGFIX] `ui`: fix a stray `href="#"` on the active breadcrumb crumb, a hidden per-page JSON blob that was still keyboard-focusable, stale i18n console warnings left by a removed lookup mechanism, an unset PRO expiry date rendered as undefined instead of empty, a built-in read-only template's heading that said "Edit" instead of "View", and "1 services selected"-style plural mismatches across every selection list (services, configs, plugins, templates, instances).
- [BUGFIX] `ui`: plugin setting patterns whose regex the browser could not compile under its required `v` flag (`REDIRECT_FROM`, reverse-proxy headers, and others using `{`/`}` or a bare `-` in a character class) were silently never checked client-side; they are validated again as you type.
- [BUGFIX] `ui`: UI plugins reloaded after only the first plugin change. The check that clears the reload latch was inverted — the API client returns the response body on success, not an error — so every later reload logged a false failure and the worker restart that actually reloads the plugins never ran.
- [BUGFIX] `db`: an external, PRO or uploaded plugin lost its templates' settings the first time the plugin was installed.
- [BUGFIX] `ui`: static asset URLs now carry a content fingerprint, so upgrading the web UI never leaves a browser running the previous release's cached page scripts or styles.
- [SECURITY] `ui`: fix a reflected/stored XSS in flash messages. Every flash renders as raw HTML, and several routes interpolated untrusted request data straight into the message text — for example a template-clone id or a cache/config file name taken from the URL. Every flash is now HTML-escaped at flash time, including the fifteen call sites that bypassed the shared wrapper by calling Flask's `flash()` directly.
- [SECURITY] `misc`/`templates`: cap plugin and template archive extraction at 1 GiB / 50,000 members, closing a decompression-bomb path the existing path-traversal guard did not cover.
- [BUGFIX] `jobs`: `download-plugins` now fails instead of silently continuing when a downloaded plugin archive cannot be extracted.
- [BUGFIX] `bunkerweb`: an unclean stop (a crash, a `SIGKILL`) could leave the internal API Unix socket behind, and NGINX then refused to start because it could not bind over the stale file; the socket is now removed before NGINX starts.
- [BUGFIX] `bunkerweb`, `worker`: a reload that was not confirmed in time is no longer given up after a fixed 45 seconds: the new workers are waited for as long as the reload read timeout declared to the instance (45 to 120 seconds) before the previous configuration is restored.
- [FEATURE] `ui`: a catalogue plugin release is no longer marked incompatible just because it lists no exact match for the running BunkerWeb version. A release with no compatibility entry for its line is now treated as compatible, and so is one whose newest listed version is older than what's actually running — the common case right after a new BunkerWeb release, before the catalogue has caught up.
- [FEATURE] `templates`: templates can now be exported to a file and imported back, from the web UI and the API.
- [FEATURE] `plugins`: catalogue plugins gained Update and Remove actions in the web UI; updating one used to mean removing and reinstalling it by hand.
- [FEATURE] `templates`: catalogue templates gained an Update action that shows what changed before applying it; an installed template used to stay frozen at its installed content with no way to pick up changes made upstream.
- [FEATURE] `templates`: new `EXTERNAL_TEMPLATE_URLS` setting installs a service template from a URL — a `bunkerweb-template/1` JSON package, or a `.zip`/`.tar.gz` holding `<id>/template.json` and its configs — mirroring how `EXTERNAL_PLUGIN_URLS` already works for plugins. `https://` and `file:///` only, capped at 1 MiB, with an optional `#sha256=<digest>` to pin the content; a template whose URL is later removed is deleted unless a service still uses it.
- [FEATURE] `misc`: `EXTERNAL_PLUGIN_URLS` downloads can now be pinned with `#sha256=<digest>` and are capped at 50 MiB per URL; plain `http://` is deprecated and will be refused starting with the final 1.7.0 release.
- [FEATURE] `plugins`: a plugin can translate its own name, description, setting labels and help text, and its templates, by shipping `locales/<lang>.json` — the same catalog that already translates the admin UI strings around it.
- [BUGFIX] `ui`: a plugin translation holding a `{{placeholder}}` or a `%` character no longer renders raw or breaks the page.
- [FEATURE] `plugins`: every core plugin now ships its own name, description and page-widget titles/subtitles translated into all 18 supported languages.
- [SECURITY] `bunkerweb`: several setting regexes were not anchored at the end, so a value was validated against only a prefix of the rule instead of the whole thing. `BROTLI_MIN_LENGTH` is rendered verbatim into `brotli.conf`, so a value like `100; include /etc/passwd` passed validation and injected an extra NGINX directive; `BAD_BEHAVIOR_THRESHOLD` and `BAD_BEHAVIOR_COUNT_TIME` could carry a non-numeric suffix that silently disabled bans instead of being refused. Every shipped regex is now anchored and checked against a timing budget: several list settings (IP, ASN, URL and header lists among others) could previously take seconds to validate a long near-miss value because the old pattern could backtrack catastrophically.
- [SECURITY] `bunkerweb`: a setting value refused by validation was still written to the logs in full, even though the accompanying warning already redacted it — a mistyped secret, such as a Let's Encrypt DNS API token, could reach syslog and the container's own logs. The refused value is no longer included in the error message.
- [FEATURE] `ui`: onboarding walkthrough spotlights now show a hint sentence under the step title, naming the concrete action to take on that page — before, the popover only repeated the step's own title as its body and could say nothing more.
- [BUGFIX] `templates`: a template locked by a plugin said only "This template was created by the ui process and cannot be edited from the UI" in its read-only banner, even though several different plugins can own a template under that same method. The banner now names the owning plugin when one is set.
- [BUGFIX] `ui`: the Filipino UI was entirely in English. Babel normalizes the `tl` language code to the `fil_PH` locale, but the generated gettext catalog lived under a `tl` directory, so Flask-Babel resolved to an empty translation set and silently fell back to English for every string — the two other language codes this UI names differently than CLDR (`br`, `tw`) were already mapped this way; `tl` now is too.
- [UI] `ui`/`plugins`: setting labels and help text — the 481 settings of every core plugin and the 69 global settings — are now translated into all 18 non-English languages (AI-translated, falling back to English per string), alongside the plugin name/description/widget translations already shipped.
- [BUGFIX] `api`: `POST /users` now creates a `reader` when no role is given.
- [BUGFIX] `pro`: a refused or rate-limited license key is remembered for the day instead of being re-checked on every job run, and `/pro` shows it as invalid; the scheduler no longer re-pushes an unchanged config that already failed to apply.
- [BUGFIX] `ui`: the NGINX failover message shows again while a refused config is retried. A refused reload's NGINX output is recorded on the push and cleared by the next clean apply; an unreachable instance is never reported as a failover. The banner is tracked per instance: a refused reload from the worker's cache push, the API or the UI raises it, an accepted reload of that instance clears it, and busy or unreachable instances leave it unchanged. The legacy banner text is kept until a fleet-wide successful reload.
- [BUGFIX] `ui`: RAW setting drafts are safer. The RAW page refuses to open when the drafts cannot be read instead of showing effective values, a secret placeholder posted for a drafted setting restores the draft's own value, and an untouched RAW save of the global settings no longer refuses default secrets or empty durations/sizes.
- [UI] `ui`: right-to-left languages (Arabic, Urdu) get mirrored stylesheets; date pickers follow the interface language and mirror in Arabic.
- [UI] `ui`: instance reload/stop and bulk-delete messages, menu labels and aria texts follow the interface language, bulk selection lists are fully translated, and `/services` keeps Name, Type, Method and Actions visible on narrow screens.
- [UI] `ui`: bulk-selection banners, plugin catalogue, instance, config, service and workflow messages are whole translated sentences, no longer built from interpolated English words.
- [UI] `ui`: the new RAW-draft, service-conversion and accessibility strings are translated into all 18 non-English languages (AI-translated, falling back to English per string).
- [SECURITY] `ui`: fix four review findings: an HTTPS plugin/template download can no longer redirect to HTTP when `http://` is allowed, `download-plugins` keeps a failed URL's exit status after a later success, a plugin upload precheck fails with a 500 when the plugin inventory cannot be read, and a login password above 72 bytes is refused as invalid credentials instead of raising.

- [FEATURE] `metrics`: keep blocked-request reports flowing when Redis is full — an OOM-aware circuit breaker stops the log storm, timer stall, and report destruction previously triggered at `maxmemory`; reports blocked during the OOM window stay buffered per worker and sync once memory frees; list/facet updates are now atomic server-side scripts with per-cycle self-healing of facet counters; new `METRICS_REDIS_TTL` setting (default 30 days, `0` to disable) gives metrics keys a TTL refreshed on every sync. Note for `volatile-lru` operators: metrics keys previously had no TTL and were immune to eviction; they are now evictable under sustained memory pressure so Redis can recover instead of rejecting writes forever.
- [FEATURE] `headers`: deny the Chrome built-in AI APIs by default — add `language-detector`, `language-model`, `proofreader`, `rewriter`, `translator` and `writer` to the default `PERMISSIONS_POLICY`, the high/medium service templates, and the Permissions-Policy header BunkerWeb sets on its own pages (web UI, error pages, default-server and loading pages).
- [FEATURE] `misc`: allow the `QUERY` HTTP method by default in `ALLOWED_METHODS` and bundled service templates.
- [BUGFIX] `scheduler`: the "changes still pending" warning no longer blames a job that "never completed".
- [FEATURE] `jobs`: the job exit-code protocol gains `3`, "changed, but the run failed": the run is recorded as failed while its cache is still pushed to the instances and the reload still requested. External and PRO jobs that already exit 3 now publish their output.
- [BUGFIX] `letsencrypt`: `certbot-renew` now publishes the certificates it renewed even when another certificate failed to renew (exit code 3).
- [BUGFIX] `pro`: only the PRO API's own 403 (the JSON `result: "ko"` envelope) is treated as an invalid-license verdict; a 403 from the edge WAF (an HTML page) records the attempt for the day without invalidating the license.
- [BUGFIX] `ui`: the `UI_ALLOWED_HOSTS` check now runs before the session, user and CSRF handling, so a disallowed `Host` no longer triggers a session lookup.
- [DEPS] `modsecurity`: update ModSecurity to v3.0.17 and libmaxminddb to v1.14.1 (security fixes in transformations, XML and multipart parsing; decoder resource limits). Behavior change: `MULTIPART_FILENAME` entries are now keyed by the form field name, so a custom rule that selects an uploaded file name by its own key must select by form field name (for example `MULTIPART_FILENAME:upload`).
- [BUGFIX] `db`: plugin archives, plugin pages and job caches larger than MySQL/MariaDB's `max_allowed_packet` are now stored in chunks (new `bw_blob_chunks` table, created by the 1.7.0-alpha upgrade), so no `max_allowed_packet` tuning is needed; PostgreSQL and SQLite chunk only the rare content that begins with the bytes BunkerWeb uses to flag a chunked value. (Fixes #3965)
- [UI] `ui`: split the large `overrides.css` stylesheet into topic parts behind an `@import` index (cascade order unchanged); every image merges them at build, before CSS minification.
- [BUGFIX] `ui`: the Arabic and Urdu stylesheet twin is generated from the merged overrides and its relative `url()`s now resolve; the breadcrumb chevron and the login background no longer 404 in those languages.
- [UI] `ui`: the loading page messages, the CrowdSec and workflow reason detail lines, the CrowdSec removal confirmation and the workflow editor's error announcements are whole translated sentences. A raw API or operator value only appears as quoted data.
- [UI] `ui`: the chart axes, tooltips and number formatting on Home, Bans and Reports follow the UI language instead of the browser's.
- [UI] `ui`: the range-picker calendar opens under the Custom button, the top navigation bar spans the full width below 1200 px, and the General plugin card is translated.
- [UI] `ui`: the new loading messages, CrowdSec and workflow detail lines, chart tooltips and General plugin card are translated into every supported language (machine translation, native review pending).
- [FEATURE] `misc`: plugins installed from `EXTERNAL_PLUGIN_URLS` are now labelled with a new `download` method, and removing a URL from the setting uninstalls the plugins it installed, together with their saved settings. Removal only happens when every remaining URL downloads, and plugins added by hand or uploaded in the web UI are never removed. Migration note: plugins installed before the upgrade are relabelled the first time their URL is processed; a plugin installed before the upgrade whose URL is no longer listed is not removed automatically.
- [BUGFIX] `plugins`: editing one hand-mounted plugin no longer deletes the plugins installed from URLs or the unchanged hand-mounted plugins (#3303).
- [BUGFIX] `plugins`: deleting a plugin installed from a URL now flags the plugin directory and the web UI for regeneration.
- [BUGFIX] `db`: a database at 1.6.16~rc2, 1.6.16~rc3, 1.6.16~rc4 or 1.6.16 can now upgrade to 1.7; all of those revisions are part of the migration chain, including the `METRICS_REDIS_TTL` count-shorthand normalisation.
- [BUGFIX] `db`: databases at 1.6.17~rc1, 1.6.17~rc2, 1.6.17 or 1.6.18~rc1 through 1.6.18~rc3 can now upgrade to 1.7; the migration chain includes every release revision and preserves Web UI login-failure records. Legacy `METRICS_REDIS_TTL` normalization stamps are resolved before migration, and startup stops if stamping fails.
- [BUGFIX] `ui`: the instances page now lets you reload an instance that reads Failover. An accepted reload is what clears the failover banner, and the Reload button was disabled exactly then.
- [BUGFIX] `ui`: the "last configuration change could not be applied" and failover notices are no longer queued by background requests, so they do not reappear on the next page after the state has cleared.
- [BUGFIX] `db`: a fresh install no longer logs a warning about seeding the reserved `default-server` service when several API workers start at once.
- [BUGFIX] `db`: plugin archives, plugin pages and job caches whose content starts with BunkerWeb's internal blob marker are now read back unchanged instead of as missing, and existing values keep loading.
- [FEATURE] `backup`: the downgrade preflight now answers "restore from a backup" while plugins installed from `EXTERNAL_PLUGIN_URLS` or chunked plugin archives, plugin pages or job caches exist, because no earlier release can read them.

- [SECURITY] `api`: moving a custom config with `PATCH /configs/{service}/{type}/{name}` (or `.../upload`) now needs `config_update` on the destination service as well as on the source. A token allowed on one service could move a config to any other service, or to global. A body without `service` also keeps the config where it is, where it used to move it to global. (Ported from 1.6.15.)
- [SECURITY] `api`: attaching a redirect, an upstream pool, a certificate or a workflow to a service, detaching it, and naming target services when creating one (`service_ids`, `services`, including `POST /selfsigned/certificates`, `POST /customcert/certificates/upload` and `POST /letsencrypt/certificates`) now needs `service_update` on every target service, not only the `*_assign` or `certificate_create` permission on the resource.
- [FEATURE] `settings`: the duration settings accept the 1.6.16 time suffixes `ms`, `s`, `m`, `h`, `d`, `w`, `M` (month) and `y`, and every reader understands them: the Lua plugins, the jobs, the database layer, the scheduler, the API, the CLI and the setup wizard. A bare number keeps the unit the setting always had, so no stored value changes. The defaults are written with their suffix (`BAD_BEHAVIOR_BAN_TIME=1d`, `SESSIONS_IDLING_TIMEOUT=30m`, `REDIS_TIMEOUT=1s`, `SELF_SIGNED_SSL_EXPIRY=1y`). Covers the `ANTIBOT_TIME_*`, `BAD_BEHAVIOR_*_TIME`, `CORS_MAX_AGE`, `CROWDSEC_*` timeouts, `DATABASE_*` timeouts, `LETS_ENCRYPT_*` timeouts, `METRICS_REDIS_TTL`, `REDIS_TIMEOUT`, `REDIS_KEEPALIVE_IDLE`, `REVERSE_SCAN_TIMEOUT`, `SELF_SIGNED_SSL_EXPIRY` and `SESSIONS_*_TIMEOUT` settings. As in 1.6.16, `METRICS_REDIS_TTL` no longer takes the `k`/`m` count shorthand (`m` is now a minute) and `DATABASE_POOL_RECYCLE` takes `-1` or a duration.
- [FEATURE] `redis`: `REDIS_CLUSTER_NODES` accepts a host without a port (6379 is used), `host:port`, `[ipv6]` and `[ipv6]:port`, like 1.6.16. The validation regex runs in linear time: the 1.6.16 one took minutes on a bracket full of colons.
- [BUGFIX] `api`: the rate limiter counted every request more than once, so a client limited to 3 requests a minute was refused at the third, and the list of limits kept per route grew with the traffic. It also logged the password of the Redis storage URI when it could not reach it; the URI is now redacted. (Ported from 1.6.16.)
- [BUGFIX] `scheduler`: a manual plugin whose `plugin.json` is invalid is kept on disk and reported in the log, instead of stopping the scheduler at every start or being deleted. (Ported from 1.6.15.)
- [BUGFIX] `plugins`: a plugin that declares a setting key or a setting `id` another plugin already holds is refused with a message naming both plugins, instead of failing the database initialization with a unique-constraint error. A plugin that is already registered keeps its settings; a core plugin always wins.
- [BUGFIX] `scheduler`: the configuration saver runs with the Python of the scheduler, not the one the shebang finds first. (Ported from 1.6.16.)
- [BUGFIX] `scheduler`: a custom configuration deleted in the web UI or the API stays deleted when the scheduler restarts or reloads before it has written the files again, instead of coming back as `manual`. After restoring an older database, newer web UI or API configurations are removed from the folder instead of being imported as `manual`: copy them first.
- [BUGFIX] `scheduler`: on Linux and all-in-one, custom configuration files added before a refused reload are no longer removed from the database by the next reload: putting the last accepted files back is not read as a deletion.
- [BUGFIX] `scheduler`: a read-only database that holds job cache files no longer stops the scheduler at every start.
- [BUGFIX] `scheduler`: a `SIGHUP` received while the scheduler starts no longer stops it.
- [BUGFIX] `scheduler`: an API that restarts while a change is being read no longer stops the scheduler: the change is taken again a few seconds later. An API that stays unavailable through several attempts still stops it.
- [BUGFIX] `scheduler`: a plugin installed at the same moment as a settings change now runs its start jobs at once.
- [BUGFIX] `scheduler`: a certificate that a job creates or renews while the scheduler starts is deployed at once instead of five minutes later.
- [BUGFIX] `scheduler`: a settings save that is refused to prevent a loss of data no longer goes on to rewrite the custom configurations and the instances from the same incomplete input.
- [BUGFIX] `db`: acknowledging the default list of pending changes no longer clears the Web UI plugin reload flag. (Ported from 1.6.16.)
- [BUGFIX] `ui`: an updated plugin replaces its page, its routes and its templates when it is reloaded, instead of leaving the previous ones served. (Ported from 1.6.16.)
- [BUGFIX] `pro`: plugin checksums ignore the group and other write bits, so a restore under a group-writable `umask` no longer reinstalls every PRO plugin at each check. Directory modes are ignored as well, so a plugin with `jobs/` or `bwcli/` subdirectories is no longer reinstalled at each check. The first check after the upgrade reinstalls the plugins that were installed with group write or with subdirectories, once. (Fixes #4024, ported from 1.6.16.)
- [BUGFIX] `ui`: a custom config whose name contains an underscore at its edges or a non-ASCII character opens, renames and saves under the name it is stored with. (Ported from 1.6.16.)
- [BUGFIX] `ui`: the Bans page shows the **Investigate** button only on CrowdSec bans. (Ported from 1.6.16.)
- [BUGFIX] `ui`: tooltips are wider and break long words, so long setting help stays inside the screen; the template deletion confirmation names what it deletes. (Ported from 1.6.16.)
- [SECURITY] `ui`: the configuration export of the Support page masks the password of the database URIs (`DATABASE_URI` and the like), including the ones holding an `@`. (Ported from 1.6.16.)
- [BUGFIX] `letsencrypt`: the certbot hooks log the HTTP status and the reply of the instance API instead of raising `KeyError: 'status'`. (Ported from 1.6.16.)
- [BUGFIX] `jobs`/`ui`: the update check looks only at the release line you run: a 1.7 install is told about a newer 1.7 release, never about a 1.6 or 1.8 one, and a prerelease install also sees newer prereleases of its own line. (Ported from 1.6.16.)
- [BUGFIX] `ui`: the global CoreRuleSet exclusions of the Web UI cover every server name of the UI service. (Ported from 1.6.16.)
- [BUGFIX] `examples`: the Joomla example restarts until its database accepts connections. (Ported from 1.6.16.)
- [BUGFIX] `kubernetes`: the Oracle manifests grant the `patch` verb on `ingresses/status`. (Ported from 1.6.16.)
- [MISC] `docs`: document skills.sh and Context7 for AI agents.
- [BUGFIX] `ui`: the Web UI keeps serving sessions when Redis stops answering or refuses writes after the start, instead of failing every request until the workers restart. The affected sessions fall back to a local store, per host, and return to Redis on recovery; with several UI replicas the others stop seeing a session that moved and ask for a login. A session updated or ended while Redis was unavailable, a logout included, is no longer undone by the older copy Redis still holds. (Ported from 1.6.15 and 1.6.16.)
- [BUGFIX] `ui`: a session revoked while Redis is unavailable (a "wipe other sessions" or a logout) stays revoked: the revocation is also recorded in the local session store, which the UI consults too, and it still applies once Redis answers again.
- [FEATURE] `ui`: `UI_USE_REDIS=no` keeps the Web UI sessions off Redis on that container only, for an operator whose shared Redis is broken. `USE_REDIS` is unchanged for the scheduler, the instances and the worker. (Ported from 1.6.15.)
- [FEATURE] `ui`: an admin-only Web UI diagnostics bundle on the Support page (a zip with a manifest, anonymized log tails, the plugin list and a filtered environment); `/support/logs` also anonymizes IPv6 addresses and credentials now. (Ported from 1.6.16.)
- [BUGFIX] `jobs`: `sync-bans` keeps projecting the bans when replaying a removal to Redis fails for one of them; the job ends with exit code 2 and the error is logged.
- [BUGFIX] `bans`: a ban renewed with a later end date, or created again after the previous one expired, is followed in the database. A ban whose `reason_data` is too large now loses its optional keys first instead of the whole payload.
- [FEATURE] `crowdsec`: `CROWDSEC_BAN_REFRESH` (`0`, off, by default; a duration) turns a block by a CrowdSec `ban` decision into a short BunkerWeb ban, a lease, renewed by the next request while the decision lasts. The next requests from the IP are stopped at the ban check, before the other plugins and the CrowdSec lookup. A lease is an ordinary ban with the reason `crowdsec` (`kind: "crowdsec_lease"` in `GET /bans`): no schema change, no separate keyspace. It is never created for AppSec, captcha or challenge verdicts, in `detect` mode, on a service with a `CROWDSEC_EXCLUDE_LOCATION`, or while the stream synchronization is stale; an explicit ban on the same IP always wins over a lease, and `sync-bans` learns leases without restoring them to the instances. The new `refresh_ip` control operation re-reads the Local API for one IP.
- [FEATURE] `bans`: `BANS_TLS_DROP_REASONS` lists the ban reasons (`crowdsec`, `bad_behavior`, `manual`, `ui`, `api`) for which BunkerWeb closes the connection at the start of the TLS handshake instead of serving the 403 page, which saves CPU when banned addresses keep reconnecting. Off by default; per service, with the default server following the global value. Skipped behind header-based real IP and behind PROXY protocol unless `REAL_IP_HEADER` is `proxy_protocol`, never applied to HTTP/3, and a warning replaces the drop in `detect` mode. The vendored NGINX Lua modules gain `ngx.ssl.proxy_protocol_addr()` for the PROXY case. (Ported from 1.6.16.)
- [FEATURE] `api`: unbanning a CrowdSec lease removes the CrowdSec decisions behind it, behind a preview. `POST /bans/unban` and `DELETE /bans` answer `409` with the list of decisions to delete until the request carries `remove_crowdsec_decisions`, `confirmed` and the `decision_keys` of the preview; the caller needs `crowdsec_delete` on every CrowdSec connection involved besides `ban_delete`, and the answer is `403`, without a preview, otherwise. The result is `success`, `partial` or `changed`, and only the lease is removed: an explicit ban on the same IP is left alone. `GET /bans` rows carry a `kind` (`ban` or `crowdsec_lease`).
- [BUGFIX] `crowdsec`: removing a decision that no longer exists answers `200` with `already_absent: true` instead of `409`, and the decisions listed carry their `remediation`.
- [FEATURE] `ui`: the Bans page marks CrowdSec leases with a **CrowdSec lease** badge (and a Kind column in the CSV and Excel exports), shows the leases the instances enforce before the one-minute ban sync has stored them, and unbans a CrowdSec ban through a review of the CrowdSec decisions that will be deleted.
- [FEATURE] `bwcli`: `bwcli bans` shows the kind of each ban; `bwcli unban` of a CrowdSec ban lists the CrowdSec decisions and changes nothing until `-confirm`, which deletes them and removes the ban. On an install without the database package, a CrowdSec ban is refused with a pointer to the Web UI or the API. When an instance cannot be checked for a CrowdSec ban, an unban that persisted still succeeds and prints a warning to run it again once the instance answers.

- [SECURITY] `jobs`: restored caches and Let's Encrypt imports are extracted member by member, every link is resolved on disk and the finished tree is verified, on every Python runtime. A hardlink target is resolved from the extraction root, and an archive that fails any check is refused whole, keeping the previous files.
- [BUGFIX] `backup`: the database lock is a real `flock`. A second backup or restore waits up to 30 s, then exits with status 2, instead of taking the lock from a live holder, and a lock left by a killed process no longer blocks. The scheduler reads the metadata under the same lock instead of unlinking the lock file.
- [SECURITY] `ui`: user data is escaped in the settings editors, the template editor and the profile session list.
- [BUGFIX] `ui`: template messages that carry a template id are escaped only where the browser renders HTML (the editor's create and update errors). Import and catalogue errors show the id as plain text instead of HTML entities.
- [BUGFIX] `letsencrypt`: with `LETS_ENCRYPT_PASSTHROUGH=yes`, a `GET` or `HEAD` of a single ACME token under `/.well-known/acme-challenge/` is whitelisted and reaches the backend without any other check, including ModSecurity (with `USE_WHITELIST=yes`, the default) and the ban check; deeper paths, other methods and non-token names keep the normal checks. The backend receives the requested `Host` even when `REVERSE_PROXY_CUSTOM_HOST` is a fixed name (a value using NGINX variables still applies).
- [BUGFIX] `letsencrypt`: an explicit wildcard scope in `SERVER_NAME` (`*.a.example.com`) is issued as its own certificate instead of being collapsed into the base domain, and no longer makes the other names of the service fail to issue.
- [BUGFIX] `letsencrypt`: a warning names the profile, its limit and the number of names when a service requests more names than its Let's Encrypt profile allows. The profile help and the READMEs state the limits.
- [BUGFIX] `services`: a service without its own `SERVER_NAME` is named by its id instead of inheriting the global value, which is empty on Linux and rendered `server_name ;`, failing every reload. An empty `SERVER_NAME` is refused for a service (web UI, setup wizard, API, generator) and stays valid globally.
- [BUGFIX] `services`: in single-site mode every `SERVER_NAME` entry is served and covered by one certificate, not only the first. A name added to an existing Let's Encrypt certificate expands it in place, so a failing new name keeps the serving certificate (removing or swapping a name reissues). The upstream TLS, anonymous-report, PRO service-count and CRS plugin jobs no longer treat each alias as a service of its own.
- [BUGFIX] `api`: creating or renaming a service onto a server name another service uses is refused with an error naming that service. The scheduler and autoconf log a warning when two services share a server name.
- [BUGFIX] `api`: `DELETE /services/{service}` and `POST /services/{service}/convert` answer 409 for a service that the scheduler, autoconf or the environment manages, instead of reporting a success that changed nothing.
- [BUGFIX] `api`, `ui`, `plugins`: a value outside the known ones (the `type`, `context`, `stream` or job `every` of an uploaded `plugin.json`, the `theme` or `method` of a web UI user, the `method` of a template, the `type` or `method` of a bulk save) is refused. On SQLite it was stored, and the plugin, user or config list could no longer be read.
- [BUGFIX] `api`: a configuration save that is refused to prevent a loss of data, or that fails for one service, answers an error and stores nothing. It answered success. A save from autoconf with an empty `SERVER_NAME`, skipped to protect the services of another method, still answers success.
- [BUGFIX] `api`: an invalid setting, a path already used by an attached resource or an unknown resource group on a service is answered 400 instead of 500, and a redirect, upstream or certificate that could not be stored is answered 500 instead of 400.
- [BUGFIX] `api`: saving the configuration refuses a change that breaks the `http-01` challenge also when another component owns the Let's Encrypt setting.
- [BUGFIX] `api`: the list of services shows the `stream` server type that a service inherits from the global value or from a template, so its stream pools can be attached.
- [BUGFIX] `api`: detaching a certificate from a service named `renew` or `revoke` asks for the permission to assign certificates.
- [BUGFIX] `api`: creating an instance no longer reports a stored credential or TLS pin when it could not be saved.
- [BUGFIX] `api`: `PUT /global_settings/config` answers 400 instead of 500 for an invalid setting value or a location conflict, and the service routes do for every location conflict.
- [BUGFIX] `api`: on PostgreSQL, the profile page of the Web UI and the session list of a user no longer answer an error 500.
- [BUGFIX] `api`: on PostgreSQL, filtering the reports and the threat map by status code, or searching them for a number of ten digits or more, no longer answers an error 500.
- [BUGFIX] `ui`: creating a service says "Creating".
- [SECURITY] `reverseproxy`/`grpc`: services served only by an attached upstream pool now get their upstream CA, CRL and client certificate cached, so upstream verification and mutual TLS are no longer silently off for them.
- [BUGFIX] `grpc`: gRPC sends `X-Forwarded-Protocol` like the reverse proxy.
- [BUGFIX] `modsecurity`: request-body parser denials (rules 200002 and 200005) show in Reports with the reason `modsecurity-body` and their rule ID, and keep the request method when the denial comes before it is saved, without changing enforcement or sharing them through BunkerNet. (Refs #3905)
- [BUGFIX] `modsecurity`: a file upload that sends the same name in `filename` and `filename*`, as .NET `HttpClient` does for an ASCII name, is no longer refused with 400. Rule `9800204` now refuses only two different names, and the CRS reads both. A non-ASCII .NET file name is still refused.
- [FEATURE] `modsecurity`: opt-in Concurrent audit logging (`MODSECURITY_SEC_AUDIT_LOG_TYPE`, `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR`). The storage directory is created for the NGINX worker on start and reload, and an invalid configuration is refused before it replaces the running one. (Refs #3891)
- [PERF] `metrics`: trimming and rebuilding the Redis request indexes reads payloads in 256-item slices, limiting temporary Lua heap usage.
- [BUGFIX] `pro`: PRO plugin pages remain in the database when a repeated update finds their UI archive unchanged.
- [BUGFIX] `db`: custom-config checksums are computed when a caller supplies a null or empty one, instead of failing the save and leaving an unusable checksum record.
- [BUGFIX] `errors`: custom error pages served through named locations keep the blocking plugin's reason (except for status 400), and blocked non-GET requests get the custom static error page, `HEAD` staying bodyless.
- [BUGFIX] `autoconf`: on Kubernetes, configuration reaches BunkerWeb containers that are running but not Ready yet, while unavailable or deleting ones are excluded. Gateway API `HTTPRoute` backends honor `KUBERNETES_SERVICE_PROTOCOL` independently of the frontend listener.
- [BUGFIX] `bunkernet`: failed registration retries back off exponentially up to 24 hours, keeping the previous exit status; HTTP 429 and 403 stay non-fatal.
- [BUGFIX] `ui`: the broken source-map references are removed from the ApexCharts stylesheet and from five bundled JavaScript libraries.
- [MISC] `docs`: document active/passive failover with keepalived and a floating IP in all five languages, including the 1.7 worker, broker, session and ban-synchronization behavior.
- [MISC] `docs`: the `KEEP_CONFIG_ON_RESTART` default and help are correct (`yes`) in the French, German, Spanish and Chinese settings tables, and their feature pages no longer carry a duplicated English "Security workflows" section.
- [BUGFIX] `ui`: the bans summary tiles and the bans-by-reason card count CrowdSec leases the instances hold but the database does not know yet, like the table.
- [BUGFIX] `ui`: PRO and external plugin pages no longer stay outdated when two plugin updates land a few seconds apart.
- [BUGFIX] `ui`: the CSRF token lifetime follows the session lifetime, so a form left open for more than an hour is no longer refused. (Refs #2359)
- [BUGFIX] `ui`: the page of a loaded plugin that has no page of its own, such as PRO Maintenance, says so instead of asking to restart the Web UI.
- [BUGFIX] `ui`: when a table toolbar wraps, as with longer translations, its search and filter controls move to their own left-aligned row. (Fixes #3969)
- [BUGFIX] `ui`: the bans table header and country tooltips now show.
- [BUGFIX] `ui`: the reports table shows the CrowdSec investigation button only on CrowdSec reports, as a CrowdSec-branded icon.
- [BUGFIX] `ui`: a resource group (`@group`) in a country list is kept when the settings page of the plugin is saved. The page listed countries only, and saving anything on it removed the group.
- [BUGFIX] `ui`, `api`: a web UI user whose name holds `#`, `?`, `%` or `/` can log in. The setup wizard accepts these names, and the login could not find the account.
- [BUGFIX] `ui`: importing a services export keeps certificates, keys and other values of several lines whole, and accepts service names with an underscore.
- [BUGFIX] `ui`: a save or a service operation that was refused or failed (service, global settings, custom configuration, PRO license key) is no longer followed by "The last changes have been applied successfully".
- [BUGFIX] `ui`: the setup wizard stores the PRO license key and enables `MULTISITE`. The API refused both saves and nothing said so; a refused key is now reported.
- [BUGFIX] `ui`: in the RAW editor, a draft that is removed or activated is saved even when another value of the same save is refused.
- [BUGFIX] `ui`: custom configurations created by the setup wizard stay editable on the template page and in the RAW editor, and the copy of a service managed by autoconf no longer shows its numbered settings as locked.
- [BUGFIX] `ui`: a configuration save that takes longer than 10 seconds is no longer sent a second time, which was answered "configuration changed" although the first one was saved.
- [PERF] `ui`: the reports and bans tables no longer rebuild every tooltip on each draw, which also stops the reports table's memory growth, and restoring saved hidden columns measures the table once instead of once per column.
- [PERF] `ui`: static assets and JSON replies are compressed with Brotli or gzip (never HTML pages), and the API gzips replies above 1 KiB.
- [BUGFIX] `antibot`: the hCaptcha, Turnstile, mCaptcha, reCAPTCHA and Cap.js challenge pages show an accessible error message and a reload control when the provider script fails to load, errors or expires, instead of reloading the page on expiry.
- [BUGFIX] `headers`: `COOKIE_FLAGS` refuses `Expires`, `Domain`, `Path` and entries without a flag, which used to fail the reload and keep the old configuration.
- [FEATURE] `templates`: the `api` template enables the whitelist and lists its settings in a step of its own; the `ui` template empties the whitelisted reverse DNS and ASN lists.
- [SECURITY] `deps`: refresh the Python and npm dependency locks, including FastAPI 0.162.0, SQLAlchemy 2.1.8, Celery 5.7.0 and Pillow 13.0.0, which fixes urllib3 (CVE-2026-97687, CVE-2026-97688, CVE-2026-97689), multidict (CVE-2026-104874), oauthlib (CVE-2026-49265), Werkzeug (CVE-2026-102598), pydantic-settings (CVE-2026-58203), cryptography (CVE-2026-69247) and python-dotenv (CVE-2026-28684). This refresh also fixes Brotli (CVE-2026-111497), certifi (GHSA-6q48-6c7w-9gw2), oauthlib (CVE-2026-49272), the Pillow advisories fixed in 13.0.0, and pyasn1 (CVE-2026-119194, CVE-2026-119195, CVE-2026-119196, CVE-2026-119197). setuptools moves to 84.2.1 in the scheduler and build-tool locks (cap lifted from `<81` to `<85`, as on dev), which fixes CVE-2026-59890 and GHSA-xmj3-9gf7-h52w.
- [BUGFIX] `bunkernet`: reports no longer forward a header value under the wrong ModSecurity variable name; empty matched values keep their position and the matched lists are capped together.
- [BUGFIX] `redis`: unbanning an IPv4 address from a service on Redis Cluster now removes the ban; the deletion is split per hash slot instead of failing with `CROSSSLOT`.
- [BUGFIX] `core`: the default server now applies bans and its access plugins to a request that a custom configuration only rewrote.
- [BUGFIX] `bans`: the ban check at the TLS ClientHello uses the same address as NGINX for IPv4-mapped IPv6 clients and for IPv6 addresses ending in an IPv4 tail.
- [BUGFIX] `reverseproxy`: a stream reverse-proxy backend whose DNS name does not resolve no longer fails the whole NGINX reload; only that service's connections are refused until the name resolves.
- [BUGFIX] `autoconf`: Gateway API TCPRoute, UDPRoute, TLSRoute and annotation-driven stream services on backend port 80 now keep the port in their upstream, so NGINX no longer refuses the whole configuration.
- [BUGFIX] `autoconf`: the derived reverse proxy host of Ingress and Gateway stream services is converted like a configured one; Gateway routes report `Accepted` and `ResolvedRefs` from the matched listener and the found Services, and `attachedRoutes` counts only attachments the listener supports.
- [BUGFIX] `autoconf`: `PUT /instances/bulk` no longer fails with "Incorrect datetime value" on MariaDB/MySQL (or with a type error on SQLite) when the roster carries the ISO 8601 timestamps returned by `GET /instances`.
- [BUGFIX] `autoconf`: configuration applied again after a settings change is now recorded as loaded, and no exception is logged.
- [BUGFIX] `autoconf`: on Docker and Swarm, a change that could not be read or saved because the API was restarting is applied at the next settings check (5 minutes by default) instead of being lost.
- [BUGFIX] `linux`: a package upgrade from 1.6.x no longer corrupts the database when the old scheduler is still running during the package swap; the config saver now refuses to touch a database whose migration has not run, even when its `bw_metadata` table is in the previous release's layout.
- [BUGFIX] `linux`: the BunkerWeb API service is enabled on upgrade from 1.6.x when the scheduler runs on the host.
- [BUGFIX] `all-in-one`: a reload is reported successful only when every enabled service is running again; a service that is stopped, failed or never started makes it fail (a declared one-shot worker that exits with an expected status is accepted).
- [BUGFIX] `mtls`: a request refused for a missing or invalid client certificate no longer makes NGINX log `using uninitialized variable` warnings (`ctx_ref`, `is_whitelisted`, `reason`, and any `$bw_*` variable used in `LOG_FORMAT`).
- [PERF] `bunkerweb`: NGINX starts and reloads faster with many services: sorting the settings by service takes about 0.07 s instead of 1 s at 200 services.


## v1.6.13 - 2026/07/16

- [SECURITY] `nginx`: update nginx to 1.30.4 (except for Fedora, which stays on 1.30.3 until it is available in its repositories) to fix CVE-2026-42533, a heap buffer overflow in the `map` directive's regex matching; CVE-2026-60005, uninitialized memory access in the `slice` directive/background cache update that can disclose worker-process memory or crash a worker; and CVE-2026-56434, a use-after-free in `ngx_http_ssi_filter_module`.
- [SECURITY] `instances`: validate registered destinations as IPv4/IPv6 literals or IDNA-normalized DNS hostnames at every input and outbound-client boundary; preserve trailing-dot FQDNs; reject URL userinfo, paths, queries, fragments, malformed ports, and non-HTTP(S) schemes with a validation error instead of an internal server error. (Refs GHSA-rwch-jhxx-cx5f) Thanks to @adilkhan7546 for the report.
- [SECURITY] `ui`: enforce TOTP validation using the exact verification endpoint instead of a `/totp` path substring, preventing password-only sessions from reaching `/profile/totp-refresh` and rotating recovery codes before completing the second factor. (Fixes GHSA-j63f-j59c-q626) Thanks to @de3erve-hunter for the report.
- [BUGFIX] `ui`, `api`: delete custom configurations by exact key so removing the last UI/API-managed config no longer requires a method-wide replacement that can race with concurrent updates.
- [BUGFIX] `authbasic`: fix `access()` erroring on every successful basic-auth login — it wrote to `$auth_user`, an nginx variable never declared anywhere (its `confs/` templates were removed in an earlier refactor), and to `$remote_user`, a core nginx variable with no set handler (`variable "remote_user" not changeable`) that always self-populates from the client's `Authorization` header. Both dead writes are removed; `$remote_user` still reflects the authenticated user with no write needed.
- [FEATURE] `limit`: add `USE_LIMIT_REQ_GLOBAL` / `LIMIT_REQ_GLOBAL_RATE` to cap the total aggregate request rate for a service — all clients and URLs combined — protecting origin/backend capacity independently of the existing per-IP/per-URL limit, which it is checked before. Off by default.
- [FEATURE] `country`: add `COUNTRY_IGNORE_URI` to skip whitelist/blacklist country checks for URIs matching a PCRE regex list, checked against the path and full request URI with query string (mirrors `ANTIBOT_IGNORE_URI`).

## v1.6.13~rc1 - 2026/07/11

- [SECURITY] `blacklist`, `greylist`, `antibot`: forward-confirm reverse DNS (FCrDNS) before honoring an `IGNORE_RDNS`/`GREYLIST_RDNS` suffix match, so an attacker who sets their own PTR to a trusted suffix (e.g. `.googlebot.com`) can no longer bypass the block, gain greylist access, or skip the challenge without controlling the domain. (Fixes GHSA-q54j-5484-pvjm) Thanks to @kule500 for the report.
- [SECURITY] `letsencrypt`: validate the ACME challenge `token` against the base64url charset so a `../` payload can no longer write, overwrite, or delete files outside the challenge directory as the `nginx` user through the internal API. (Fixes GHSA-79fm-4xj6-pp5g) Thanks to @xyptonize and @kule500 for the report.
- [SECURITY] `api`: document that the config, service, plugin, and global-settings write permissions granted through the fine-grained API ACL are admin-equivalent — their payload is rendered verbatim into raw NGINX/OpenResty Lua configuration, so a scoped non-admin token holding one can execute code as the BunkerWeb process user — and log a warning when such a permission is granted to a non-admin API user. (Refs GHSA-5xh4-hfr2-jm9m, GHSA-4xv6-4mw6-34m7, GHSA-cc8g-89qq-j9vm)
- [FEATURE] `antibot`: add `ANTIBOT_SUCCESS_URI` to redirect clients to a fixed URI after they solve the challenge instead of the page they originally requested (leave empty to keep returning to the original page). (Fixes #3704)
- [BUGFIX] `headers`: `KEEP_UPSTREAM_HEADERS` now honors `Content-Security-Policy-Report-Only`, which it silently ignored, and keeps it by default — an upstream report-only header is no longer overwritten when `CONTENT_SECURITY_POLICY_REPORT_ONLY=yes`.

## v1.6.12 - 2026/07/02

- [LINUX] Updated the NGINX version to v1.30.3 for Fedora 43 and 44 now that it is available in their repositories.
- [BUGFIX] `linux`: on Ubuntu Pro/ESM hosts the install script now installs the upstream CrowdSec engine instead of the outdated ESM build (1.4.6), whose hub index lacks the `bunkerity/bunkerweb` collection and made the install fail with `unable to find collections 'bunkerity/bunkerweb'`. (Fixes #3659)
- [DEPS] Updated headers-more-nginx-module version to v0.40
- [DEPS] Updated lua-cjson version to v2.1.0.18
- [DEPS] Updated lua-resty-signal version to v0.05
- [DEPS] Updated lua-resty-string version to v0.19
- [DEPS] Updated lua-upstream-nginx-module version to v0.08
- [DEPS] Updated LuaJIT version to v2.1-20260701
- [DEPS] Updated Modsecurity version to v3.0.16

## v1.6.12~rc3 - 2026/06/18

- [SECURITY] `nginx`: update nginx to 1.30.3 (except for Fedora, which stays on 1.30.2 until it is available in its repositories) to fix CVE-2026-42055 — a heap buffer overflow in `ngx_http_proxy_v2_module`/`ngx_http_grpc_module` — and CVE-2026-48142 — a heap buffer overread in `ngx_http_charset_module`.
- [FEATURE] `antibot`: `ANTIBOT_IGNORE_URI` can now match full request URIs including query strings. (Fixes #3374)
- [SECURITY] `antibot`: validate the post-challenge redirect target as a same-origin relative path (closes an open redirect via crafted `Referer`/request URI), keep the original query string out of the redirect URL, and reject malformed challenge submissions instead of erroring.
- [BUGFIX] `antibot`: solving the challenge now returns to the originally requested URL instead of `/` on Chrome. (Fixes #3650)
- [BUGFIX] `api`: a malformed `API_ALLOWED_HOSTS` wildcard (e.g. `foo.*.com`) no longer bricks the API on every request — the patterns are now validated at startup and a bad entry is logged and skipped, instead of tripping Starlette's `TrustedHostMiddleware` assertion lazily on the first request (which the `add_middleware` `try`/`except` could not catch) or being silently accepted under `python -O`.
- [BUGFIX] `letsencrypt`: stale-ACME-account recovery now works under `LETS_ENCRYPT_CONCURRENT_REQUESTS=yes` — the JWS-rejection purge targeted the per-service temporary scratch dir (discarded on the failed run, merged back only on success) instead of the canonical account store, so a server-pruned account was restored on every retry and issuance kept failing identically. It now purges `DATA_PATH/accounts`.
- [BUGFIX] `letsencrypt` (UI): deleting a certificate no longer fails with a 500 (leaving the cache row stale so the cert reappears on the next scheduler sync) when an *unrelated* orphaned certificate is present in the cache — the delete now bypasses the global consistency gate like the Heal flow, since removing one certificate cannot introduce a new orphan reference (the scheduler-side gate still guards against runtime poisoning).
- [BUGFIX] `datastore`: setting `DATASTORE_LRU_SIZE` to any value other than the default (`1k`) no longer bricks every BunkerWeb worker API with HTTP 444 (a full scheduler↔worker bootstrap deadlock). The lazy per-worker LRU resize replaced the cache with a fresh empty instance mid-`init_by_lua`, discarding the bootstrap variables (including `API_WHITELIST_IP`) and plugin metadata it had just stored, so the API rejected every IP. The resize now migrates existing entries into the new cache and only ever grows above the default. (Fixes #3618)
- [FEATURE] `reverseproxy`: verify the upstream HTTPS certificate with `REVERSE_PROXY_SSL_VERIFY`, `REVERSE_PROXY_SSL_VERIFY_DEPTH`, and a trusted CA as a path or base64/PEM data (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`, `_DATA`, `_PRIORITY`), for HTTP and stream. The scheduler caches the CA and distributes it to every instance; fails safe to `off` when no CA is available. (Fixes #574)
- [FEATURE] `ui`: overhaul the logs viewer — per-format syntax highlighting (BunkerWeb, certbot and NGINX access logs), severity filter chips with counts, in-page search and next/previous error navigation, live-tail with pause and a "new lines" cue, download/copy, an opt-in local-time toggle, and collapsible multi-line entries (tracebacks and config dumps fold to a labelled `⋯ N lines` / `Traceback (N lines)` pill). Hiding a severity hides the whole multi-line entry, and the toolbar reflows into a tidy, touch-friendly layout on mobile.
- [BUGFIX] `ui`: editing a service or global config in RAW mode no longer shatters multi-line "file" settings (PEM certificates and keys such as `CUSTOM_SSL_CERT_DATA`) into bogus variables. The RAW parser now reassembles multi-line values instead of splitting every line as `KEY=VALUE`, which previously produced a flood of "Variable not valid" errors and silently dropped the certificate, even when only an unrelated setting was edited. (Fixes #3651)
- [FEATURE] `ui`: the RAW config editor can now fold multi-line file settings (certificates and keys) under their `KEY=` header into a labelled `⋯ N lines` pill, with a collapse/expand-all toolbar toggle.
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

## v1.6.12~rc1 - 2026/06/03

- [SECURITY] `antibot`: Cap.js `script-src` now uses a strict per-request nonce (no more `'unsafe-inline'`); every challenge response also sends `Cache-Control: no-store`. Requires Cap.js widget `0.1.48`+.
- [SECURITY] `letsencrypt` (UI): harden delete + new heal flow — per-request scratch dir, `fcntl.flock`, `.`/`..` rejected in `cert_name`, DOMPurify + `markupsafe.escape` at every HTML sink, 500 on persistence failure; new `/letsencrypt/{orphans,accounts,cache-status,heal}` endpoints, per-row Heal button, sidebar orphan toast.
- [SECURITY] `linux`: `after-remove` hooks now preserve `/var/log/bunkerweb`, `/etc/bunkerweb`, `/var/lib/bunkerweb` and the upgrade backups on plain uninstall (only purge wipes configs + DB; logs and backups always kept, disposal commands printed). Upgrade backups moved from `/var/tmp` to `/var/backups/bunkerweb` because `systemd-tmpfiles` reaps `/var/tmp` after 30 days (silently losing the backup — including the SQLite DB — on a delayed reinstall); `postinstall` restores from the new path and falls back to the legacy `/var/tmp` location. Backups are still written via `install -m 0600 -o root -g root` (atomic) and pre-existing world-readable ones are retro-tightened. Also removed the unreachable RPM `purge)` scriptlet arm (rpm only ever passes `0`/`1`).
- [SECURITY] `api`: the `API_ACL_BOOTSTRAP_FILE` loader now validates a supplied `password_hash`/`password_bcrypt` — it must be a real bcrypt hash meeting the minimum cost (`10`); a weak or malformed hash is ignored and a secure random password is generated instead of being stored verbatim (which let a controlled ACL file install a near-plaintext admin credential).
- [SECURITY] `ui`: extend the CSV/XLSX formula-injection escaping (CWE-1236) to the `\t` (tab) and `\r` (carriage-return) leaders that `defusedcsv` omits — server-side `csv_safe`/`csv_writer` and the client-side `bwCsvSafe` hook now prefix those cells with `'` as well.
- [BUGFIX] `letsencrypt` (core): fix self-propagating cache poisoning that caused fleet-wide `certbot AccountNotFound`; add CA-agnostic consistency gate (LE + ZeroSSL paths), server-scoped `select_account_id`, auto-purge + re-register when the ACME server reports a pinned `--account` as deleted (stale-account JWS recovery), redacted-value `Configurator` WARN logs.
- [BUGFIX] `letsencrypt`: close the scheduler↔UI cache-row write race — `certbot-renew`/`certbot-new` and the UI heal/delete flow now serialize on one shared `fcntl.flock` (`/var/cache/bunkerweb/letsencrypt/.cache-write.lock`) instead of a UI-only lock, so a renew no longer silently overwrites a concurrent heal (or vice-versa).
- [BUGFIX] `letsencrypt`: route53 certificates issued with explicit AWS access keys now auto-renew — the renew job re-derives the credentials and sets `AWS_CONFIG_FILE` (which `certbot-dns-route53` requires but the blanket `certbot renew` never set). Other DNS providers unaffected.
- [FEATURE] `scheduler`: new `SCHEDULER_MAX_WORKERS` env var caps the job-executor thread pool to bound DB-pool pressure on shared MariaDB/MySQL/PostgreSQL; auto default tightened from `min(8, cpu*4)` to `min(8, max(2, cpu*2))` and a warning is emitted when the resolved value exceeds `DATABASE_POOL_SIZE` + `DATABASE_POOL_MAX_OVERFLOW`.
- [FEATURE] `ui`: `ADMIN_PASSWORD` now also accepts a pre-hashed bcrypt value (`$2a$`/`$2b$`/`$2y$`), stored as-is so the plaintext never lands in env files or secrets (env create + `OVERRIDE_ADMIN_CREDS` paths only; wizard and profile still take plaintext). The strength policy is skipped for a hash, but a cost factor below `10` is rejected and `10`–`11` logs a warning.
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
- [LINUX] Updated NGINX version to v1.30.2 for Fedora 43 and 44 integration now that it is available in the repositories.
- [LINUX] Support Ubuntu 26.04 (Resolute Raccoon): the default `ubuntu` package target now builds on Ubuntu 26.04 against Python 3.14 (`nginx = 1.30.2-1~resolute`); the previous default 24.04 Noble moves to the new `ubuntu-noble` identifier (packagecloud repo `ubuntu/noble`), and 22.04 Jammy (`ubuntu-jammy`) is unchanged.
- [BUGFIX] `ui`/`api`: fix a possible login lockout under bcrypt 5.0.0, which raises a `ValueError` instead of truncating a secret over its 72-byte limit. Password verification now truncates the candidate to 72 bytes (matching how hashes are created), so accounts whose password exceeds 72 bytes — easy with multi-byte characters like accents or emoji — keep working. Setting an over-72-byte password is now rejected up front with a clear message and log across the Setup Wizard, profile page and `ADMIN_PASSWORD`/`API_PASSWORD` env vars (pre-hashed values exempt), and the set-password fields cap input at 72.
- [BUGFIX] `ui`: fix dark/light theme flicker and wrong-theme-on-load. The client no longer re-applies a stale per-browser `localStorage` value after paint, so the server-rendered profile theme is authoritative — no flash, and consistent across devices/browsers (theme now follows the logged-in profile; last toggle wins everywhere). Anonymous pages (login/setup) resolve their theme before first paint via a nonce'd head script honoring the last choice, then the OS `prefers-color-scheme`.
- [BUGFIX] `ui`: fix plugin metrics pages (Bad Behavior, Blacklist) crashing with `can only concatenate str (not "int") to str` on Redis-backed setups — `get_metrics` aggregation now coerces a non-numeric Redis value instead of doing `str += int`. (Fixes #3610)
- [DEPS] Updated lua-resty-string version to v0.18
- [DEPS] Updated coreruleset-v4 version to v4.27.0

## v1.6.11 - 2026/05/23

- [SECURITY] `nginx`: update nginx to 1.30.2 (except for Fedora as it is not yet available) to fix CVE-2026-9256 — a heap buffer overflow in `ngx_http_rewrite_module` with overlapping captures that could lead to worker-process arbitrary code execution.

## v1.6.10 - 2026/05/19

- [SECURITY] `nginx` : update nginx to 1.30.1 to fix various CVEs
- [BUGFIX] `reverseproxy`: pin a `USE_UI=yes` service upstream to HTTP/1.1 so a global `REVERSE_PROXY_HTTP_VERSION=2` no longer locks out the web UI. (Fixes #3550)
- [BUGFIX] `autoconf`: fix Docker/Podman instance discovery looping on `No instance found`. Container conversion no longer assumes the inspect payload exposes `State.Health` (Podman/no-`HEALTHCHECK` may omit it): health falls back to run-state, env parsing is hardened, and the wait loop logs the exception instead of swallowing it.
- [ALL-IN-ONE] Update CrowdSec version to 1.7.8

## v1.6.10~rc7 - 2026/05/15

- [FEATURE] `installer`: `misc/install-bunkerweb.sh` interactive prompts now use a modern inline TUI via [gum](https://github.com/charmbracelet/gum) (`--tui` / `--no-tui` / `BW_INSTALL_TUI`). Three-tier dispatch — gum → whiptail (only if pre-installed) → plain `read` — keeps every host usable.
- [SECURITY] `ui`: neutralize CSV/XLSX formula injection (CWE-1236) in bans and reports exports. Server-side CSV now goes through `defusedcsv` (new pinned dep) and a shared `csv_safe()` helper escapes openpyxl XLSX cells; client-side DataTables `csv`/`excel`/`copy` buttons inherit the same rule via a global `bwCsvSafe` hook in `dataTableInit.js`. Cells whose first character is `= + - @ | %` are prefixed with `'`, and embedded `|` is backslash-escaped.
- [BUGFIX] `metrics`: bound per-worker LRU and per-key event-history arrays via new `MAX_LRU_HISTORY` setting (default `1k`) to close OSS RAM leak under high-cardinality block traffic.
- [BUGFIX] `metrics`: lower `METRICS_MAX_BLOCKED_REQUESTS_REDIS` default `100000` → `10k`.
- [BUGFIX] `datastore`: lower shared worker-LRU default `100000` → `1k`, configurable via new `DATASTORE_LRU_SIZE` global setting.
- [BUGFIX] `modsec` : fix memory leak in variables retrieval from modsecurity to lua
- [FEATURE] `metrics`/`misc`: `METRICS_MAX_BLOCKED_REQUESTS`, `METRICS_MAX_BLOCKED_REQUESTS_REDIS`, `MAX_LRU_HISTORY`, and `DATASTORE_LRU_SIZE` accept `k`/`m` shorthand.
- [UI] List pages: unrestricted `10/25/50/100` page-size dropdown, header checkbox selects current page only, with opt-in "Select all N matching" banner so bulk actions cover every page. (Fixes #3513)
- [FEATURE] `all-in-one`: embedded Redis now boots from a generated `/var/lib/bunkerweb/redis-runtime.conf` (copy of `/etc/redis.conf` + env-driven defaults for directives the conf is silent about). `.conf` always prevails; env vars `REDIS_MAXMEMORY`, `REDIS_MAXMEMORY_POLICY`, `REDIS_APPENDONLY`, `REDIS_SAVE`/`REDIS_SAVE_<N>` (BunkerWeb multi-value pattern; empty disables RDB) and `REDIS_PASSWORD` (wired to `requirepass`) only fill the gaps. Defaults follow the documented Redis Best Practices.
- [FEATURE] `all-in-one`/`misc`: default `maxmemory-policy` flipped from `allkeys-lru` to `volatile-lru` in the AIO entrypoint, the Linux installer, all bundled compose examples, and the Redis Best Practices docs. Transient counters (rate-limit, bad-behavior) now evict before keys with TTLs that matter for sessions and timed bans; permanent bans (no TTL) are immune.
- [FEATURE] `ui`: align Web UI session handling with the Lua `sessions` plugin three-tier model. `SESSION_LIFETIME_HOURS` (default `12`) now drives a sliding idling TTL refreshed on every request, new `SESSION_ABSOLUTE_HOURS` (default `168` = 7 days) enforces a hard cap regardless of activity, and new `SESSION_ROLLING_HOURS` (default `0` = disabled) optionally regenerates the session ID at a fixed interval. Combined with `volatile-lru`, recently active UI sessions are kept across Redis memory pressure.
- [FEATURE] `installer`: post-install "Next steps" prints the host's real IPv4 instead of the literal `your-server-ip` placeholder. Detection uses `ip route get` (kernel-authoritative outbound source) with RFC1918 → public → `hostname -I` → `ip addr` fallbacks, rejecting loopback and link-local. New `--server-ip <IP>` flag and `SERVER_IP_INPUT` env var override detection; on hosts with multiple global IPv4s, interactive installs show a numbered menu (kernel choice preselected). Placeholder is preserved only when no IPv4 is detectable. (Fixes #3527)
- [DEPS] Updated LuaJIT version to v2.1-20260415
- [DEPS] Updated lua-resty-string version to v0.17
- [DEPS] Updated lua-cjson version to v2.1.0.17

## v1.6.10~rc6 - 2026/05/07

- [BUGFIX] `misc`: fix per-service HTTPS handshakes aborting with `no ssl_client_hello_by_lua* defined in server <name>` under `DISABLE_DEFAULT_SERVER_STRICT_SNI=yes` after the rc5 NGINX 1.30.0 bump, by emitting a no-op `ssl_client_hello_by_lua_block` in per-service blocks. Unknown-SNI rejection on the default server is unchanged.
- [BUGFIX] `database`: add a `__del__` safety net on the SQLAlchemy `Database` wrapper so per-job engines dispose cleanly on GC. Without it, scheduler jobs reloaded via `importlib.reload` dropped their pool connections without sending `COM_QUIT` (MariaDB/MySQL) or the protocol `Terminate` (PostgreSQL), producing a burst of `Aborted connection ... (Got an error reading communication packets)` warnings every cycle.
- [FEATURE] `misc`: new `MAX_HEADERS` setting (default `100`) caps header lines per request, leveraging the `max_headers` directive shipped with the NGINX 1.30.0 bump.
- [FEATURE] `reverseproxy`: new per-backend `REVERSE_PROXY_HTTP_VERSION` setting (default `1.1`, accepts `1.0`/`1.1`/`2`) lets operators opt the upstream leg onto HTTP/2, leveraging the `proxy_http_version 2` support shipped with the NGINX 1.30.0 bump. The WebSocket branch stays pinned to 1.1 since WS Upgrade is incompatible with HTTP/2 upstream.
- [FEATURE] `templates`: the bundled `ui` and `api` templates now pin `REVERSE_PROXY_KEEPALIVE=yes`, reusing the upstream TCP/TLS connection across admin clicks and API calls for lower click-to-render latency.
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
- [BUGFIX] Throttle repeated Redis-failure logs in `metrics`, `sessions`, and `badbehavior` timer hooks: errors of the same kind now log once then recap with a count at 60s window boundaries instead of flooding the error log on every tick.
- [BUGFIX] Add multisite `SESSIONS_DOMAIN` setting (default empty) that emits a `Domain` attribute on the session cookie per server, allowing antibot/challenge state to be shared across sibling subdomains of the same registrable domain. (Fixes #3415)
- [BUGFIX] Web UI: launch `tmp-gunicorn` with `env -u LOG_FILE_PATH` so the bootstrap UI falls back to its own `tmp-ui.log` instead of colliding with the main UI's `ui.log`.
- [BUGFIX] Fix `securitytxt` RFC 9116 compliance: populate the default `Canonical:` URL (was `https:///.well-known/security.txt`), emit `Expires:` as UTC with a trailing `Z`, rename the field to `Acknowledgments:`, and cache the auto-generated expiry per server so the served file is byte-stable across requests.
- [BUGFIX] Fix `DATABASE_URI` driver injection corrupting hostnames when the host matches the scheme name (e.g. `postgresql://u:p@postgresql:5432/db`). Use SQLAlchemy's `make_url` + `URL.set(drivername=...)` instead of `str.replace` so only the scheme is rewritten. (Fixes #3438)
- [BUGFIX] `badbehavior`: don't increment the counter for already-banned IPs. Log phase fast-paths on `ctx.bw.is_banned`; timer phase re-checks `is_banned()` authoritatively (Redis reachable) before calling `increase()`. (Fixes #3448)
- [BUGFIX] Add `REVERSE_PROXY_MODSECURITY` multisite setting (default `yes`) that emits `modsecurity off;` in the per-URL reverse-proxy `location` block when set to `no`, working around the ModSecurity-nginx connector's full-body buffering that causes OOM on large uploads. (Fixes #3154)
- [FEATURE] Let's Encrypt: new `LETS_ENCRYPT_MAX_LOG_BACKUPS` global setting (default `50`) caps certbot's own log rotation via `--max-log-backups`, preventing the default 1000-file pile-up in every integration mode.
- [ALL-IN-ONE] Python services (UI, API, scheduler, autoconf) now log to the container's stdout/stderr only. `service-log-wrapper.sh` prefixes each line with `[SERVICE]`, strips control characters, and honors `HIDE_SERVICE_LOGS`; no on-disk files are written. Retention is managed by the container logging driver (`docker logs`, `journald`, ...).
- [UI] Fix "Blocked Requests by Country" map: an off-by-one in `getColor()` plus an HSL-ramp clip to `#000` collapsed every populated country to the same color.
- [UI] Add import/export for custom configurations, with an opt-in `.zip` bundle that lets a service export include its attached custom configurations and re-import them in one shot.
- [AUTOCONF] Fix Kubernetes ingress rules being silently dropped and never recovering when a backend Service isn't visible to a GET at apply time (apiserver watch-vs-GET race seen on AKS). A background worker retries missing backends with exponential backoff and re-triggers the apply once they appear.
- [AUTOCONF] Relax the empty `SERVER_NAME` guard in `Database.save_config` for `autoconf`: if every existing service is autoconf/scheduler-owned, treat the empty list as a legitimate full-teardown and clear the services instead of aborting. Mixed-ownership DBs still abort.
- [AUTOCONF] Add `AUTOCONF_DISABLE_CLEANUP` (default `no`): convert services removed from the orchestrator to draft instead of deleting them, and let the Web UI delete drafted autoconf services.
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
- [AUTOCONF] Fix multiple Kubernetes Ingress/Route resources for the same hostname overwriting each other instead of merging their paths into a single service configuration.
- [AUTOCONF] Fix Docker autoconf feedback loop where healthcheck exec events caused endless config regeneration and NGINX reloads by filtering events to container lifecycle actions only.
- [ALL-IN-ONE] Update CrowdSec version to 1.7.7
- [UI] Fix multiselect dropdown being clipped in template wizard steps. (Fixes #3401)
- [UI] Fix Reports page IP hit counts decreasing when clicking through to filter by IP: the precomputed Redis facet counts (unfiltered view) included all stored requests, but the streaming path dropped 5xx/3xx requests via an extra `400 <= status < 500 or security_mode == "detect"` filter. (Fixes #3407)
- [API] Fix `update_config_upload` resetting a custom config's service scope to global when the caller did not explicitly request a service move.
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
- [BUGFIX] Disable Gunicorn 25.1.0 control socket to prevent worker deadlock caused by fork in multi-threaded master process (UI, TMP-UI, API).
- [UI/SECURITY] Replace unbounded "All" option in DataTable page length menus with capped values (500, 1000) across all pages, and clamp server-side `length`/`start` parameters to prevent OOM from oversized requests.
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

- [BUGFIX] Fix issues with the new `multiselect` logic where a custom separator can be used, but the default one (space) was still used if the separator was empty, which caused issues with settings that had an empty string as a value.
- [BUGFIX] Fix issue with the failover not sending the failover configuration if the reload failed, which caused the failover configuration to not be applied until the next successful reload.
- [FEATURE] Add field value redaction in Let's Encrypt plugin and update ZeroSSL API key handling to avoid exposing sensitive information in logs and process arguments. (Except in TRACE level logs for debugging purposes) (Fixes #3235, #3237)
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

- [BUGFIX] Update reCAPTCHA handling to use ANTIBOT_RECAPTCHA_CLASSIC variable instead of session data to determine whether to use the classic reCAPTCHA response format or the new one, ensuring consistent behavior regardless of session state. (Fixes #2825)
- [BUGFIX] Rename command argument to plugin_command for clarity and to avoid conflicts with other command arguments with bwcli. (Fixes #3222)
- [FEATURE] Add new `file` setting type to allow users to upload files directly from the web UI and use their content as values for settings.
- [FEATURE] Add `Gandi` as a DNS provider in the `letsencrypt` plugin (Fixes #3184)
- [FEATURE] Add `Hetzner` as a DNS provider in the `letsencrypt` plugin (Fixes #3205)
- [FEATURE] Add certificate authority selection in the `Let's Encrypt` plugin to allow users to choose between `Let's Encrypt` and `ZeroSSL` as the certificate authority for their certificates (Also added ZeroSSL specific settings). (Fixes #2392)
- [FEATURE] Add the possibility to whitelist/blacklist group of countries in the `Country` plugin.
- [UI] Add override non-global services functionality in global settings
- [UI] Make data columns in the reports page non orderable to avoid issues (Fixes #3214)
- [UI] Add control socket configuration for gunicorn
- [UI] Enhance multiselect dropdown functionality and update the type of multiple settings to use it
- [ALL-IN-ONE] Update CrowdSec version to 1.7.6
- [AUTOCONF] Update gateway and ingress status patching to handle multiple IP addresses and Handle NodePort services if a load balancer IP is not available. (Fixes #3216)
- [API] Add control socket configuration for gunicorn
- [MISC] Change type of `CUSTOM_SSL_CERT_DATA` and `CUSTOM_SSL_KEY_DATA` settings to `file` to allow users to upload their certificate and key files directly from the web UI.
- [MISC] Update default value for Permissions-Policy header to include an additional feature (`gamepad`).
- [DEPS] Update ApexCharts.js version to v5.6.0
- [DEPS] Update i18next version to v25.8.10
- [DEPS] Updated zlib version to v1.3.2
- [DEPS] Updated libmaxminddb version to v1.13.1
- [CONTRIBUTION] Thank you [Kn-ut99](https://github.com/Kn-ut99) for your contribution regarding the fix of a typo in the `Let's Encrypt` plugin's documentation.

## v1.6.9~rc1 - 2026/02/13

- [BUGFIX] Ensure variables are only added if they are defined in the environment file and are valid key-value pairs to prevent issues with malformed lines in the variables file.
- [BUGFIX] Add API token back for certbot hooks in environment configuration (Fixes #3144)
- [FEATURE] Add `ClouDNS` as a DNS provider in the `letsencrypt` plugin (Fixes #3162)
- [FEATURE] Add new `CLIENT_BODY_TIMEOUT`, `CLIENT_HEADER_TIMEOUT`, `KEEPALIVE_TIMEOUT` and `SEND_TIMEOUT` settings to control the corresponding NGINX timeouts, allowing better handling of long-lived connections and preventing unintended timeouts.
- [FEATURE] Add a new `gRPC` plugin to allow proxying gRPC traffic to upstream gRPC services with support for TLS, SNI, custom headers and retry policies.
- [FEATURE] Make it possible to leave HTTP/HTTPS/STREAM/TLS ports empty to not listen on them.
- [AUTOCONF] Add experimental support for GRPCRoute in the Kubernetes integration to allow routing gRPC traffic based on Kubernetes Gateway API resources.
- [LINUX] Updated NGINX version to v1.28.2 for Fedora 42 and 43 integration
- [UI] Fix status for PHP plugin to not always be shown as activated (Fixes #3152)
- [UI] Fix dark theme background for datatables actions
- [UI] Make it possible to edit settings with the `wizard` method in the web UI
- [UI] Enhance reports functionality with improved filter handling and data fetching
- [UI] Enhance home dashboard with new IP blocking metrics and improved tooltips
- [API] Fix redis sentinel issue when a password is set on the master node
- [MISC] Remove warning for uninitialized variables in default server configuration (as we control the configuration and we know that some variables may be uninitialized in some cases, especially for 400 errors) (Fixes #1963)

## v1.6.8 - 2026/02/06

- [DOCS] Add forward proxy configuration for outgoing traffic (Fixes #2535)
- [DEPS] Update coreruleset-v4 version to v4.23.0
- [DEPS] Updated NGINX version to v1.28.2 (except for Fedora as it is not yet available)

## v1.6.8~rc3 - 2026/02/02

- [FEATURE] Add new `REVERSE_PROXY_REQUEST_BUFFERING` setting to the `Reverse Proxy` plugin to control request body buffering behavior when proxying requests (default: `on`) (Fixes #3108)
- [BUGFIX] Initialize is_whitelisted variable to 'no' in configuration files to avoid spam uninitialized messages in logs (Fixes #1963)
- [BUGFIX] Reorganize insertion logic to prevent foreign key errors and improve order of operations in database when creating/updating plugins (Fixes #3091)
- [AUTOCONF] Add experimental Gateway API controller support (Gateway/HTTPRoute) and documentation
- [UI] Change redirect status code from 302 to 303 in the web UI to follow best practices for redirection after form submissions
- [UI] Fix bug where updating a ban to a custom duration accidentally created a permanent ban (Fixes #3105)
- [UI] Enhance map legend and color ramp for blocked requests visualization (Fixes #3113)
- [UI] Enhance dark mode styles for news card elements
- [UI] Add CIDR annotations support for `FORWARDED_ALLOW_IPS` and `PROXY_ALLOW_IPS` settings and update the default values to common private network ranges
- [API] Add HTTP/2 support in Gunicorn configuration for improved performance and compatibility
- [API] Add CIDR annotations support for `FORWARDED_ALLOW_IPS` and `PROXY_ALLOW_IPS` settings and update the default values to common private network ranges
- [MISC] Update Laurent Minne's blacklist's label and add the new one from [DuggyTuxy Data-Shield IPv4 Blocklist](https://duggytuxy.github.io/)
- [MISC] Add publiccode metadata file for open source compliance

## v1.6.8~rc2 - 2026/01/23

- [FEATURE] Enhance `Let's Encrypt` plugin to support concurrent certificate generation for multiple services via the new `LETS_ENCRYPT_CONCURRENT_REQUESTS` setting (default: `no`), improving efficiency and reducing wait times during bulk operations
- [FEATURE] Add `GoDaddy` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `TransIP` as a DNS provider in the `letsencrypt` plugin (Fixes #3070)
- [FEATURE] Add `Domeneshop` as a DNS provider in the `letsencrypt` plugin (Fixes #3056)
- [FEATURE] Add new `KEEP_CONFIG_ON_RESTART` global setting to control whether a temporary configuration should be generated on each restart or preserve the existing one (default: `no`) (Fixes #3045)
- [BUGFIX] Fix robots.txt and list-based plugins (greylist/whitelist/blacklist/dnsbl) appending duplicate entries on subsequent requests by creating deep copies of internalstore data instead of using shared references (Fixes #3012)
- [LINUX] Enhance Easy Install script to detect if the epel-release should be installed or not for RHEL-family distros
- [UI] Add security mode in services table (Fixes #3058)
- [UI] Implement services import functionality with drag-and-drop support
- [UI] Ensure UI service URL is properly formatted in setup loading route (Fixes #3082)
- [UI] Enhance Redis report querying with filter parsing and chunked retrieval (Fixes #3057)
- [UI] Update ace editor to version 1.43.5
- [DEPS] Updated lua-cjson version to v2.1.0.16
- [CONTRIBUTION] Thank you [rayshoo](https://github.com/rayshoo) for your contribution regarding the `Korean` translation of the web UI.

## v1.6.8~rc1 - 2026/01/19

- [FEATURE] Refactor Templator engine to use Jinja2 for improved templating capabilities and maintainability
- [BUGFIX] Fix Redis database selection in web UI and bwcli by renaming `REDIS_DB` to `REDIS_DATABASE` when fetching the settings
- [BUGFIX] Fix timezone discrepancies when checking for daily PRO plugin updates by normalizing dates to UTC
- [BUGFIX] Fix plugin deletion logic to correctly identify manually installed plugins so they are only removed when explicitly uninstalled
- [LINUX] Check the installation type in the easy-install script to avoid issues when upgrading from an older version and the installation type is not `all-in-one` or `manager`
- [LINUX] Enhance Easy Install script by adding an option to install a Redis server for data persistence and caching
- [UI] Enhance page titles to dynamically reflect current context and navigation state for improved user experience
- [DEPS] Update coreruleset-v3 version to v3.3.8
- [DEPS] Update coreruleset-v4 version to v4.22.0
- [DEPS] Updated luajit2 version to v2.1-20260114
- [DEPS] Update lua-resty-openssl version to v1.7.1

## v1.6.7 - 2026/01/09

- [BUGFIX] Fix wrong modsecurity reason data under heavy load
- [FEATURE] Enhance SSL/TLS negotiation by implementing dynamic ECDH curve resolution, enabling more flexible and secure key exchange configurations in preparation for post-quantum cryptography (X25519MLKEM768) with OpenSSL 3.5+
- [UI] Restrict flash messages containing sensitive information to authenticated users only
- [UI] Enhance breadcrumb navigation and filtering on custom configuration pages for improved user experience
- [LINUX] Drop support of Fedora 41
- [DOCS] Add Easy Resolve PRO plugin video tutorial link to the documentation
- [DEPS] Updated Modsecurity nginx connector version to 1.0.4
- [DEPS] Updated NGINX version to v1.28.1 for all integrations

## v1.6.7~rc2 - 2026/01/07

- [BUGFIX] Fix wrong certificate name checks in Let's Encrypt
- [BUGFIX] Fix issues with Let's Encrypt's HTTP challenge on Linux HA integrations
- [FEATURE] Implement automatic LRU cache eviction in the metrics module to prevent memory exhaustion by purging least-recently-used elements when capacity is reached
- [FEATURE] Optimize Redis connection handling by reusing pooled connections in Lua timers for improved performance and reduced overhead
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
- [LINUX] Enhance Easy Install script with manager and worker mode configurations
- [UI] Enhance bad behavior logging and UI actions with additional fields and filtering capabilities
- [UI] Optimize the reports page export functionality for large datasets by implementing server-side processing to handle data exports in manageable chunks, reducing memory usage and improving performance.
- [CONTRIBUTION] Thank you @Marvo2011 for your contribution to the `Let's Encrypt` plugin by helping the implementation of the new `Powerdns` DNS provider

## v1.6.6-rc3 - 2025/11/18

- [BUGFIX] Fix `Let's Encrypt` wildcard certificate serving when using `wildcard` mode in multisite setups and the root domain is a part of the `SERVER_NAME` setting of the service.
- [BUGFIX] Fix duplicated id error with ModSecurity rules when two services have the `USE_UI` setting enabled and the `USE_MODSECURITY_GLOBAL_CRS` setting enabled as well.
- [BUGFIX] Ensure the `Limit` plugin ignores global rules when `USE_LIMIT_REQ` is disabled globally so service-specific configs do not get throttled unintentionally.
- [BUGFIX] Ensure HTTP/3 works with the HTTP3 plugin by adding conditional reuseport to QUIC listen directives on the default HTTPS server.
- [FEATURE] Start monitoring `405` and `400` http status codes in the requests to be able to see them in the reports page.
- [FEATURE] Refactored `Auth Basic` authentication implementation to enhance security and maintainability by switching password hashing to bcrypt.
- [UI] Update DataTable initialization to automatically enable state saving for improved user experience.
- [LINUX] Support RHEL 9.7 instead of 9.6
- [LINUX] Support RHEL 10.1 instead of 10.0
- [DOCS] Add live status updates link to README and documentation in multiple languages.
- [DOCS] Fix PDF generation to generate it in english.
- [DOCS] Add documentation about how to setup BunkerWeb as a sidecar in Kubernetes.

## v1.6.6-rc2 - 2025/11/05

- [BUGFIX] Update logrotate config to use the right chown when creating the folders/files.
- [FEATURE] Refactor `Let's Encrypt` mail handling: validate the configured email and warn if missing/invalid. Use normal registration when valid; otherwise add **--register-unsafely-without-email** to Certbot and log that choice.
- [FEATURE] Add `DuckDNS` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `AUTH_BASIC_ROUNDS` setting to the `authbasic` plugin to configure password hashing strength (default: 656000, range: 1000-999999999).
- [FEATURE] Add new `API` template to easily protect the API service using BunkerWeb.
- [FEATURE] Add new `ANTIBOT_IGNORE_COUNTRY` and `ANTIBOT_ONLY_COUNTRY` to the `Antibot` plugin for country-based challenge prompting/bypassing.
- [FEATURE] Add new `mtls` plugin for mutual TLS client certificate authentication, allowing services to require and verify client certificates against trusted CA bundles with configurable verification modes, chain depth control, and optional header forwarding for downstream authorization.
- [AUTOCONF] Implement event debouncing in Docker, Ingress, and Swarm controllers for improved configuration management
- [UI] Fix confirmation message not showing the right value when removing cache files on the file cache page.
- [UI] Fix filtering on the `Let's Encrypt` custom page
- [UI] Update CSS to fix truncated text in specific lang on the menu
- [MISC] Update regex for `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` setting to support human readable values.
- [MISC] Update default value for Permissions-Policy header to include additional features (`private-state-token-issuance` and `private-state-token-redemption`).
- [DEPS] Update coreruleset-v4 version to v4.20.0
- [DEPS] Updated luajit2 version to v2.1-20251030
- [DEPS] Updated lua-resty-core version to v0.1.32
- [DEPS] Updated lua-nginx-module version to v0.10.29
- [DEPS] Updated stream-lua-nginx-module version to v0.0.17
- [DEPS] Update lua-resty-openssl version to v1.7.0

## v1.6.6-rc1 - 2025/10/31

- [BUGFIX] Update BunkerWeb integration to use dedicated CrowdSec collection so that CrowdSec now works with the log format used by BunkerWeb.
- [FEATURE] Enhance plugin update process with per-plugin commit option and improved error handling
- [FEATURE] Add retry operation in case of memory failure for metrics linked to the `METRICS_MEMORY_MAX_RETRIES`.
- [FEATURE] Refactor wildcard certificate handling in certbot and letsencrypt plugin to improve reliability, performance and user experience
- [FEATURE] Allow edition of API settings in the web UI and of UI settings from the API
- [UI] Add [DB-IP](https://db-ip.com/) attribution in the web UI reports page footer
- [UI] Add `RAW` mode when editing/creating templates
- [UI] Enhanced the raw configuration editor with disabled settings highlighting and improved UI elements.
- [UI] Implemented **Ctrl+S** / **Command+S** shortcuts for saving RAW global config / services / custom configurations.
- [UI] Refactor threading to use a shared ThreadPoolExecutor for configuration tasks across routes, preventing gradual RAM growth over time
- [UI] Fix UX issue when a flash message was too big we couldn't remove it.
- [ALL-IN-ONE] Add Redis data directory creation in entrypoint script to fix redis not being able to start
- [ALL-IN-ONE] Update CrowdSec version to 1.7.3
- [API] fix API authorization to correctly handle root path prefixes in Biscuit guards
- [AUTOCONF] Allow ConfigMap of type "settings" to be applied to services easier.
- [AUTOCONF] Add the possibility to ignore services with a specific annotations when using the Kubernetes integration
- [DOCS] Add documentation for persistent data storage in the all-in-one image
- [DOCS] Add database compatibility matrix.
- [DEPS] Updated lua-cjson version to v2.1.0.15
- [DEPS] Update Mbed TLS version to v3.6.5

## v1.6.5 - 2025/10/03

- [BUGFIX] Fix wildcard certification handling when not using the MULTISITE mode in `Let's Encrypt` plugin
- [BUGFIX] Fix suffix handling in `Database` module when dealing with template settings to ensure proper management of settings without suffixes
- [FEATURE] Add the possibility use HTTPS with BunkerWeb's internal API
- [FEATURE] Add reason data for bad behavior bans/reports
- [FEATURE] Add session retention configuration via the `DATABASE_MAX_SESSION_AGE_DAYS` setting in the `Database` plugin and automatic cleanup job to purge old UI user sessions from the database
- [API] Introduce a dedicated control‑plane service exposing a REST API to programmatically manage BunkerWeb: list/register instances, trigger reload/stop, and manage bans, plugins, jobs, and configurations.
- [UI] Tweak the bad behavior details to look nice in the report page
- [UI] Prevent renaming of template-based custom configs in update and edit functions for consistency
- [UI] Fix template config not being editable in service easy mode
- [UI] Introduce a `Templates` management page to create, edit, clone and delete service templates.
- [UI] Add new `Template` column in the services page to display the template a service is based on (if any) and allow filtering by template.
- [MISC] Update default value for Permissions-Policy header to include additional features and remove the deprecated ones
- [DOCS] Add multi-language support to the documentation, including French, German, Spanish and Chinese (Mandarin) translations.
- [DOCS] Add documentation about the possibility to extend bwcli via plugins commands
- [DOCS] Add Docker logging best practices to advanced documentation
- [DEPS] Updated luajit2 version to v2.1-20250826
- [DEPS] Update coreruleset-v4 version to v4.19.0
- [CONTRIBUTION] Thank you [Arakmar](https://github.com/Arakmar) for your contribution regarding the `Let's Encrypt` plugin.
- [CONTRIBUTION] Thank you [tomkolp](https://github.com/tomkolp) for your contribution regarding the `Polish` translation of the web UI.

## v1.6.5-rc3 - 2025/09/16

- [BUGFIX] Fix lua session handling when using redis
- [BUGFIX] Fix ctx error at startup with `DNSBL` plugin
- [FEATURE] Introduce optional API token authentication to bolster security for BunkerWeb API calls, allowing users to enable token-based access control for enhanced protection against unauthorized requests
- [FEATURE] Add the possibility to ignore IPs in `DNSBL` plugin
- [LINUX] Improve nginx stop and reload handling in BunkerWeb service to use the pid file instead of the `pgrep` command
- [UI] Fix incorrect key used when viewing service details
- [UI] Fix 403 when changing IP address
- [UI] Add the possibility to quickly ban IP addresses from the reports page
- [UI] Fix date sorting in bans and reports pages
- [UI] Add ipaddr.js library for robust IP address validation
- [MISC] Update new `reloading` health status for BunkerWeb when NGINX is reloading and handle it in it's healthcheck file
- [MISC] Automatically minify UI CSS files in Images/Packages build process
- [MISC] Add LRU eviction fallback to avoid no memory errors
- [DEPS] Update lua-resty-openssl version to v1.6.4

## v1.6.5-rc2 - 2025/09/11

- [BUGFIX] Enhance database backup and restore functionality with improved compatibility and options
- [FEATURE] Add support for new reCAPTCHA version in `Antibot` plugin
- [ALL-IN-ONE] Update CrowdSec version to 1.7.0
- [ALL-IN-ONE] Add support for disabling specific CrowdSec parsers
- [UI] Fix occasional rate limiting when using the web UI by increasing the base limit in its template
- [UI] Fix status code filtering in reports page
- [UI] Fix IPs charts in home page to accurately reflect data
- [MISC] Automatically minify loading, errors and antibot HTML files in Images/Packages build process
- [DEPS] Update lua-resty-session version to v4.1.4
- [DEPS] Update lua-resty-openssl version to v1.6.3
- [DEPS] Update coreruleset-v4 version to v4.18.0
- [SECURITY] Enforce restrictive umask across scripts and configurations for improved security

## v1.6.5-rc1 - 2025/08/30

- [FEATURE] Enhance update-check job to utilize cached GitHub release data and improve error handling
- [BUGFIX] Update default algorithm for Let's Encrypt's `RFC2136` DNS provider from HMAC-SHA512 to HMAC-MD5
- [BUGFIX] Fix issue with loading environment variables in the `robotstxt` plugin
- [LINUX] Add upgrade capability to the easy-install script for seamless in-place updates
- [LINUX] Fix logrotation of certbot logs, they know gets automatically deleted after 7 days
- [UI] Always display all multiple settings to avoid confusion
- [UI] Update step navigation buttons to use visually-hidden class for better accessibility
- [UI] Fixed an issue where certain settings were reset when editing a service based on a template
- [UI] Fixed an issue where non-template custom configurations were removed when editing a service using a template
- [UI] Add Free Trial promotion card to pro.html for non-pro users
- [UI] Add Force update button on PRO page to force the download of PRO plugins without checking for updates.

## v1.6.4 - 2025/08/18

- [SECURITY] Fix open-redirection vulnerability in the Web UI regarding the `next` parameter in the loading process ([CVE-2025-8066](https://github.com/bunkerity/bunkerweb/security/advisories/GHSA-xxx9-3fh5-g585)).
- [FEATURE] Enhance `ModSecurity` plugin to support human-readable size values for request body limits (requests without files)
- [BUGFIX] Fix limit zones for HTTP/3 connections in `limitconn.conf` to ensure proper connection limiting for HTTP/3 requests.
- [LINUX] Support RHEL 10.0
- [LINUX] Support Debian 13 (Trixie)

## v1.6.3 - 2025/08/05

- [BUGFIX] Fix connection error shenanigans regarding the `Let's Encrypt` plugin when generating wildcard domains by adding the `--expand` flag to the certbot command.
- [BUGFIX] Fix errors with `PostgreSQL` database, ensuring that suffixes are stored as integers for consistency.
- [FEATURE] Enhance `Redirect` plugin to support multiple source/destination paths
- [FEATURE] Enhance `Antibot` CAPTCHA functionality with customizable character set via the `ANTIBOT_CAPTCHA_ALPHABET` setting, allowing users to define a custom alphabet for CAPTCHA generation.
- [UI] Always display the selected service and selected type when editing/creating a custom configuration
- [UI] Add global configuration fetching functionality to easy mode
- [UI] Fix metrics retrieval in the web UI to ensure that metrics are correctly displayed and updated
- [UI] Fix 500 error with TMP-UI fallback
- [LINUX] Add installation type to the post-install script to allow users to choose among `all-in-one` (Full installation), `manager` (Scheduler and UI), `worker` (BunkerWeb only), `scheduler` (Scheduler only), and `ui` (UI only) installation types.
- [ALL-IN-ONE] In entrypoint script, create redis directory if it does not exist to avoid issues with Redis not starting properly.
- [DEPS] Update coreruleset-v4 version to v4.17.1
- [CONTRIBUTION] Thank you [Arakmar](https://github.com/Arakmar) for your contribution regarding the web UI's `reports` page.

## v1.6.3-rc3 - 2025/07/30

- [BUGFIX] Fix HTTP/3 not working on default server as the `reuseport` directive was missing in the `default-server-http.conf` file.
- [UI] Fix missing settings when cloning a service in the web UI
- [FEATURE] Add the possibility to add headers and a footers to the `robots.txt` file using the `ROBOTSTXT_HEADER` and `ROBOTSTXT_FOOTER` settings. (Can be Base64 encoded)
- [FEATURE] Add `domainoffensive.de` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `Dynu` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add a reason when a request is rate-limited in the `Rate Limiting` plugin, allowing users to understand why their request was blocked.
- [UI] De-duplicate metrics about requests on the home page to avoid counting the same request multiple times
- [UI] Enhance plugin filtering to avoid two plugins being displayed at the same time when filtering by name
- [UI] Enhance keywords search in the settings UI to make it more intuitive and user-friendly
- [DEPS] Update lua-resty-session version to v4.1.3
- [DEPS] Update lua-resty-redis version to v0.33
- [CONTRIBUTION] Thank you [Michal-Koeckeis-Fresel](https://github.com/Michal-Koeckeis-Fresel) for your contribution to the `Let's Encrypt` plugin.
- [CONTRIBUTION] Thank you [killmasta93](https://github.com/killmasta93) for your contribution regarding the integrations examples.

## v1.6.3-rc2 - 2025/07/29

- [BUGFIX] Fix errors with the `Custom SSL certificate` job when a lot of environment variables are set in the scheduler.
- [BUGFIX] Fix shenanigans regarding external/PRO plugins in Linux integration.
- [FEATURE] Update Laurent Minne's blacklist URL to the new one: <https://github.com/duggytuxy/Data-Shield_IPv4_Blocklist>
- [UI] Add PRO activation step in the setup wizard to allow users to activate the PRO version during the initial setup.
- [UI] Simplify configuration step in setup wizard by adding a new `Advanced settings` section to allow users to configure advanced settings like `SERVER_NAME`, and the `Let's Encrypt` plugin.
- [UI] Add a new alias to the `TOTP_SECRETS` environment variable: `TOTP_ENCRYPTION_KEYS` to make more sense in the context of the TOTP feature.
- [UI] Add a force recheck PRO plugins button in the web UI to allow users to force a recheck of the PRO plugins status.
- [LINUX] Add CrowdSec automatic installation/configuration in the easy-install script for Linux distributions.
- [ALL-IN-ONE] Update CrowdSec to version v1.6.11.

## v1.6.3-rc1 - 2025/07/19

- [BUGFIX] Update scheduler environment variables handling to avoid issues when there are too many environment variables set.
- [BUGFIX] Fix `Let's Encrypt` credential files being removed upon reload of the scheduler creating issues with the certificate renewal.
- [BUGFIX] Change `BAD_BEHAVIOR_BAN_SCOPE` setting context from `multisite` to `global`.
- [BUGFIX] Update template data handling to use template_data instead of template when updating external plugins.
- [BUGFIX] Fix unban functionality to correctly handle global bans in the web UI.
- [FEATURE] Add `BunnyNet` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add new `robotstxt` plugin to manage the robots.txt file from settings and serve it
- [UI] Fix shenanigans when fetching the latest version in the web UI.
- [UI] Fix the fact that the "global" choice wasn't categorized as is in the web UI when editing a custom configuration.
- [UI] Fix multivalue toggle button functionality and transition effects
- [UI] Enhance ModSecurity Reporting: Add Anomaly Score Handling
- [UI] Improve multiple setting handling in plugin settings template for better UI interaction (always show the first group, hide others by default)
- [DOCS] Update error handling documentation to clarify custom error page placement and ROOT_FOLDER settings.
- [MISC] Enhance plugin command execution with error handling and available commands listing
- [MISC] Streamline ban management by utilizing utility functions for adding and removing bans
- [MISC] Reorder session data retrieval in antibot access method for improved clarity and flow
- [LINUX] Drop support of Fedora 40
- [DEPS] Updated NGINX version to 1.28.0 for Fedora integration now that it is available in the repositories.

## v1.6.2 - 2025/07/08

- [SECURITY] Introduce ModSecurity exclusion rules targeting the password input upon login, preventing false-positive blocks on valid complex passwords while preserving strict overall request inspection.
- [SECURITY] Add new ModSecurity exclusion rule to prevent false positives on the `/instances/new` endpoint, specifically for the `hostname` argument, ensuring that legitimate requests are not blocked while maintaining security.
- [FEATURE] Refactor download scripts to canonicalize and deduplicate URLs before fetching and implement smarter cache management for improved efficiency
- [FEATURE] Implement Redis-backed metrics storage and optimize retrieval workflows for faster, more reliable performance
- [FEATURE] Add support for custom Let's Encrypt profiles and log profile changes during renewal
- [ALL-IN-ONE] Update CrowdSec to version v1.6.9
- [UI] Add "Go Back" button functionality in unauthorized page
- [UI] Improve dynamic translation handling and update chart rendering on theme and language changes
- [UI] Add an optional /healthcheck endpoint to the web UI for health monitoring, which can be enabled via the `ENABLE_HEALTHCHECK` setting (default is `no`)
- [UI] Enhance log file handling and display Let's Encrypt logs
- [DOCS] Add documentation about [Valkey](https://valkey.io/) support alongside [Redis](https://redis.io/) for data persistence and caching in BunkerWeb
- [MISC] Enhance logging to differentiate between allowed and denied access based on whitelist status
- [DEPS] Update coreruleset-v4 version to v4.16.0
- [DEPS] Update Mbed TLS version to v3.6.4
- [DEPS] Update Ace editor version to 1.43.1
- [DEPS] Update i18next version to v25.3.0
- [DEPS] Update i18next browser languageDetector extension version to v8.2.0
- [DEPS] Update DOMPurify version to 3.2.6
- [DEPS] Update ApexCharts.js version to v4.7.0

## v1.6.2-rc7 - 2025/06/25

- [BUGFIX] Add a conditional `proxy_hide_header` rule for the `Upgrade` header to preserve WebSocket connections in the `Reverse Proxy` plugin, preventing issues with WebSocket connections when the `REVERSE_PROXY_HIDE_HEADERS` setting is used.
- [BUGFIX] Correct the Logs page copy-to-clipboard button so it reliably copies selected log entries.
- [BUGFIX] Fix issues with database backup when using MySQL and MariaDB if the database's size is larger than 1GB, ensuring that the backup process can handle larger databases without errors.
- [FEATURE] Introduce a new `number` setting type with built-in numeric validation and enhanced rendering in the web UI.
- [FEATURE] Introduce a new `multivalue` setting type with customizable separator and validation, enhancing user experience for multi-value inputs in the web UI.
- [MISC] Switch the `Bad Behavior` plugin to use the new numeric `BAD_BEHAVIOR_BAN_TIME` setting by updating the permanent ban value from `-1` to `0`.
- [CONTRIBUTION] Thank you @Michal-Koeckeis-Fresel for the optimizations regarding the web UI fonts and geoip data loading, which significantly improves the performance of the web UI and the new dhparam file to respect the latest security standards.

## v1.6.2-rc6 - 2025/06/20

- [BUGFIX] Ensure template defaults settings are correctly retrieved by jobs and templates.
- [BUGFIX] No longer completely delete all PRO plugins data upon PRO deactivation, allowing for easier reactivation without losing data.
- [BUGFIX] Enhance cache robustness by using dict.get() for lookups to avoid KeyError exceptions during cache operations.
- [SECURITY] Make sure the files/dirs in /usr/share/bunkerweb have the appropriate permissions to prevent unauthorized access to sensitive files on Linux integration

## v1.6.2-rc5 - 2025/06/17

- [BUGFIX] Ensure jobs correctly retrieve multisite settings when a service uses its default value while the global setting is overridden, preventing configuration mismatches.
- [FEATURE] Add new `LETS_ENCRYPT_PASSTHROUGH` setting to the `Let's Encrypt` plugin to allow passing through the Let's Encrypt challenge requests to the upstream server (default is `no`)
- [UI] Fix i18n shenanigans in services page and in dataTables
- [UI] Fix plugins delete button not working
- [LINUX] Make sure that the NGINX service is disabled every time in the post-install script to avoid issues with the NGINX service being started when it shouldn't be
- [SECURITY] Refactor permissions in BunkerWeb files to ensure that only the necessary files are readable/writable/executable by the user running the service, enhancing security and preventing unauthorized access to sensitive files.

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

- [BUGFIX] Refactor CLI command handling to support additional arguments
- [DOCS] Update the documentation about the `all-in-one` image to include the new features and improvements, also move it to its own section
- [FEATURE] Add request ID to error pages, logs and display it in UI reports for easier tracking of issues
- [FEATURE] Add support for Docker secrets in all services
- [FEATURE] Add more data to ModSecurity reports
- [FEATURE] Add new `LETS_ENCRYPT_MAX_RETRIES` setting to the `Let's Encrypt` plugin to configure how many times certificate generation should be retried with Let's Encrypt (default is 0, meaning no retries)
- [ALL-IN-ONE] Fully integrate CrowdSec in the all-in-one image
- [ALL-IN-ONE] Fully integrate Redis in the all-in-one image (activated by default)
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
- [MISC] Refactor template rendering for improved performance and efficiency
- [LINUX] Provide an interactive installer script for BunkerWeb that guides users through setup options
- [DEPS] Updated NGINX version to 1.28.0 (except for Fedora as it is not yet available)
- [CONTRIBUTION] Thank you @lenglet-k for your contribution to the Ingress controller
- [CONTRIBUTION] Thank you @kovacs-andras for your contribution to the PRO urls in the documentation
- [CONTRIBUTION] Thank you @mevenG for your contribution to the README file

## v1.6.2-rc2 - 2025/05/19

- [BUGFIX] Fix draft services deletion when editing the global config in the web UI
- [BUGFIX] Enhance the `Let's Encrypt` plugin's Cloudflare Provider with default values and validation for credentials to avoid having to set all of them all the time (`api_token` or `email` and `api_key`)
- [BUGFIX] Remove settings form input sanitization as it was creating issues when saving settings in the web UI
- [BUGFIX] Exclude the RFC2136 DNS provider from the base64 encoding validation for credential items in the `letsencrypt` plugin to prevent issues with the `secret` field being detected as base64 encoded
- [BUGFIX] Avoid redirecting clients when they match an ignore list item in `antibot` plugin
- [BUGFIX] Avoid always trying to regenerate a Let's Encrypt certificate that was using the staging production over and over at every restart
- [FEATURE] Add the possibility to choose a profile when generating certificates with Let's Encrypt using the `LETS_ENCRYPT_PROFILE` setting (`classic` (default), `tlsserver` for server-only validation, and `shortlived` for reduced 7-day validity) to provide flexibility in certificate configuration based on security requirements
- [FEATURE] Add the possibility to declare custom certificates and keys data as plaintext as well as base64-encoded data in the `customcert` plugin using the `CUSTOM_SSL_CERT_DATA` and `CUSTOM_SSL_KEY_DATA` settings
- [FEATURE] Add `IONOS` as a DNS provider in the `letsencrypt` plugin
- [FEATURE] Add `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` setting to control if underscores in headers should be allowed or not in the `Reverse Proxy` plugin (default is `no`)
- [FEATURE] Add `LETS_ENCRYPT_CUSTOM_PROFILE` setting to allow setting a custom profile for the `Let's Encrypt` plugin
- [FEATURE] Add `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` setting to allow disabling the public suffixes check in the `Let's Encrypt` plugin (default is `yes`)
- [FEATURE] Add permanent ban feature to `badbehavior` plugin, web UI and bwcli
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
- [MISC] Add algorithm normalization for self-signed certificate generation to avoid regenerating the certificate if the algorithm is already the right one but the setting is not set to the same value
- [MISC] Refactor the way we fetch the entire config from the database to avoid issues with default values and multiple settings in the lua code
- [MISC] Add new container security using docker scout in CI/CD pipeline
- [MISC] Add warning for RHEL users regarding external database client installation and remove dependency on `mysql` and `postgresql` packages in the RHEL fpm file (it was causing issues when `mariadb` was installed)
- [AUTOCONF] (Re) Remove possible infinite loop in Kubernetes integration
- [UI] Integrate Biscuit authentication and key management
- [DEPS] Update coreruleset-v4 version to v4.14.0
- [DEPS] Update lua-resty-openssl version to v1.6.1
- [DEPS] Update lua-resty-session version to v4.1.1
- [LINUX] Support Fedora 42
- [CONTRIBUTION] Thank you @nimro27 for your contribution to the Ingress controller (#2141 and #2143)
- [CONTRIBUTION] Thank you @TomVivant for your contribution to the `letsencrypt` plugin (#2149)
- [CONTRIBUTION] Thank you @wiseweb-works for your contribution to the `web UI` by adding the Turkish language (#2204)
- [CONTRIBUTION] Thank you @HongyiHank for your contribution to the `web UI` by adding the Traditional Chinese language and double checking the Simplified Chinese language (#2226)

## v1.6.2-rc1 - 2025/03/29

- [BUGFIX] Fix database migration issues when upgrading from older versions to v1.6.1-rc1 with a PostgreSQL database
- [BUGFIX] Fix shenanigans with templates in the web UI when editing/creating a service using the easy mode
- [BUGFIX] Improve database table existence checks and error handling in scripts to avoid errors when the LANG is not en_US.UTF-8
- [BUGFIX] Fix `Country` plugin regex to avoid false positives and deduplicate entries in the lua code
- [BUGFIX] Fix `Let's Encrypt` clear old certificates logic to avoid deleting the wrong certificates
- [DOCS] Enhance documentation about `all-in-one` image
- [DOCS] Refactor the settings documentation to make it more consistent and easier to read, it is now renamed to `Features`
- [FEATURE] Enhance `SSL` plugin configuration with customizable cipher levels `modern`, `intermediate`, and `old` for better control over SSL/TLS settings and the ability to set a custom cipher list
- [FEATURE] Add the possibility to ignore `URI`, `IP`, `reverse DNS`, `ASN`, and `User-Agent` in the `Antibot` plugin
- [FEATURE] Add the possibility to configure the algorithm used when generating the `self-signed` certificate in the `Self-signed certificate` plugin (default is `ec-prime256v1`)
- [FEATURE] Add `Infomaniak` as a DNS provider in the `letsencrypt` plugin
- [MISC] Add the possibility to use the less secure `dns_cloudflare_email` and `dns_cloudflare_api_key` credentials in the `letsencrypt` plugin for Cloudflare DNS provider
- [MISC] Update regex in the `Self-signed certificate` plugin for subject validation so we don't have to always start with `/CN=`
- [MISC] Update regex in the `Security.txt` plugin to support both HTTP and HTTPS URLs and add an helper function to convert HTTP URLs to HTTPS
- [MISC] Update regex in the `SSL` plugin to support older HTTPS protocols
- [MISC] Make the default certificate more secure by using the `secp384r1` curve and the `sha384` hash algorithm instead of the `secp256r1` curve and the `sha256` hash algorithm
- [AUTOCONF] Remove possible infinite loop in Kubernetes integration
- [UI] The temporary web UI will now accept X-Forwarded-For headers to allow the use of a reverse proxy in front of it
- [UI] Persist DataTable page length in localStorage for consistent user experience.
- [UI] Fix 2FA setup page QR code not being scannable when using the dark mode
- [UI] Update latest stable release only if available to avoid unnecessary updates prompting
- [UI] Fix correct key retrieval for `Redis` metrics
- [UI] Enhance report data formatting and error handling in reports module
- [UI] Templates are now listed in an appropriate order in the web UI when creating a new service in easy mode (`low` -> `medium` -> `high` -> `custom`)
- [UI] Refactor easy mode to improve the user experience and make it more intuitive
- [ALL-IN-ONE] Enhance supervisord configuration to ensure proper startup and shutdown of all services in the all-in-one image
- [ALL-IN-ONE] Improve logging mechanism in the all-in-one image to ensure that logs are properly captured and displayed
- [LINUX] Fix NGINX service not being disabled correctly in the post-install script
- [DEPS] Add lua-upstream-nginx-module
- [DEPS] Update lua-resty-redis version to v0.32
- [DEPS] Update ngx_devel_kit version to v0.3.4
- [DEPS] Update mbedtls version to v3.6.3

## v1.6.1 - 2025/03/15

- [BUGFIX] Enhance Alembic configuration to support database URIs args
- [BUGFIX] Made `SERVER_NAME` setting's regex more permissive (removed the duplication check)
- [BUGFIX] Add selective table support in `Backup` plugin to avoid issues when restoring the database
- [DOCS] Document how to use BunkerWeb with and existing Ingress controller in Kubernetes
- [DOCS] Add documentation about new `all-in-one` image for BunkerWeb in the Docker section of the Integrations page
- [DOCS] Edit documentation about thew `User Manager` PRO plugin
- [FEATURE] Add a new `all-in-one` image for BunkerWeb that includes all the services in one image (BunkerWeb, Scheduler, Autoconf, and UI)
- [FEATURE] Add `CrowdSec` as a core plugin
- [MISC] Improve update check output formatting for better readability
- [MISC] Enhance `Let's Encrypt` DNS credential handling to support base64-encoded values, while also refining credential item processing to handle escape sequences and improve data integrity.
- [UI] Enhance ban handling with improved validation and informative responses for ban scope and service
- [UI] Improve plugin page template handling logic
- [UI] Add a failover message reporting
- [UI] Prevent interference with newsletter form checkbox click handler

## v1.6.1-rc3 - 2025/03/05

- [BUGFIX] Fix issue where Redis Server returns a `NOPERM` error, ensuring proper handling and preventing 500 errors in the web UI
- [FEATURE] Enhance ban management with service-specific options and UI improvements
- [FEATURE] Add `BAD_BEHAVIOR_BAN_SCOPE` setting to control the scope of the ban when using the `Bad Behavior` plugin (default is `service`) - before the bans were global
- [FEATURE] Add verbose logging option for certbot commands based on log level (when set to `DEBUG`)
- [FEATURE] Enhance `bwcli` rendering and added support for new service-specific ban options
- [AUTOCONF] Add missing `redis` dependency
- [MISC] improve Redis data handling and error logging in CLI and routes
- [DEPS] Updated coreruleset-v4 version to v4.12.0

## v1.6.1-rc2 - 2025/02/27

- [BUGFIX] Fix shenanigans with settings' plugin_id when updating the config
- [BUGFIX] Fix rare error where "python3" is not found in docker images
- [BUGFIX] Fix jobs runs excess cleanup method in Database
- [FEATURE] Add `PROXY_BUFFER_SIZE` and `PROXY_BUFFERS` settings to control the proxy buffer size and the number of buffers in `multisite` mode
- [UI] Introduced a visual label in the UI to clearly mark service settings that were cloned from the original.
- [UI] Added support for custom plugins: developers can now create hooks and blueprints to override existing functionalities, not just a plugin page.
- [DEPS] Updated ModSecurity version to v3.0.14

## v1.6.1-rc1 - 2025/02/20

- [BUGFIX] Fix ModSecurity false positive on the web UI when the `UI_HOST` setting contains an IP address
- [BUGFIX] Fix ModSecurity false positive when the web UI `SERVER_NAME` is set to an IP address
- [BUGFIX] Fix PRO activation not working in the web UI
- [BUGFIX] Fix log extraction was not working in the web UI when specific conditions were met (invalid UTF-8 characters)
- [BUGFIX] Fix database migration logic to handle `dev` and `testing` versions
- [BUGFIX] Fix web UI waiting for temporary web UI to stop indefinitely in some cases
- [FEATURE] Add `deSEC` DNS provider support in `letsencrypt` plugin
- [UI] Enhance UX here and there
- [UI] Add an instance hostname validation in the `instances` page when adding a new instance
- [UI] It is now possible to edit services created with the `autoconf` method
- [UI] It is now possible to change the theme even if the database is in read-only mode
- [UI] Added an auto-hide functionality to informative messages in the UI
- [MISC] Update regex for `SERVER_NAME` to improve accuracy and avoid issues
- [MISC] Revamped DNS credential validation to minimize configuration errors and enhance overall reliability.

## v1.6.0 - 2025/02/13

- [BUGFIX] Fix CRS plugins not being included correctly in ModSecurity configuration
- [FEATURE] Add mCaptcha antibot mode
- [FEATURE] Add `USE_MODSECURITY_GLOBAL_CRS` setting to ModSecurity plugin to allow using the global CRS instead of the service CRS, which is useful to accelerate the configuration generation when you have a lot of services
- [AUTOCONF] Increase retry limit and improve stability of Kubernetes watch stream
- [UI] Add caching for GitHub buttons to improve performance
- [UI] Fix shenanigans with multiples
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
- [AUTOCONF] Add the possibility to add/override settings via ConfigMap in Kubernetes using the `bunkerweb.io/CONFIG_TYPE=settings` annotation
- [UI] Add support page for easy logs and configuration sharing while anonymizing sensitive data
- [LINUX] Support Fedora 41

## v1.6.0-rc2 - 2025/01/21

- [BUGFIX] Whitelisting a client no longer bypasses https redirect settings as the `ssl` plugin is now executed before the `whitelist` plugin
- [UI] Fixed condition when validating the setup wizard form when a custom certificate is used
- [FEATURE] Add extra validation of certificates in `customcert` plugin
- [FEATURE] Introduce new `SSL` plugin to manage SSL/TLS settings without tweaking the `misc` plugin
- [FEATURE] Add `stream` support in `Kubernetes` integration
- [FEATURE] Renamed the `MODSECURITY_CRS_PLUGIN_URLS` setting to `MODSECURITY_CRS_PLUGINS` to make it more consistent as the setting now accepts plugin names directly as well as URLs and automatically downloads them
[FEATURE] Add `plugin_list` command to `bwcli` for listing available plugins and their commands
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

- [BUGFIX] Increase string length for service_id and id columns in database models to avoid issues with long service names
- [BUGFIX] Fix shenanigans with setup wizard when a reverse proxy was already configured
- [LINUX] Support Fedora 40 back and temporarily put aside Fedora 41 (there are issues when building the images)
- [UI] Add `CHECK_PRIVATE_IP` configuration to manage session IP address changes for private networks
- [UI] Implement `ALWAYS_REMEMBER` functionality for session persistence in login
- [UI] Add temporary UI service to show errors that occurred if any while web UI was starting up
- [FEATURE] Update regex for cookie flags validation to allow additional attributes
- [FEATURE] Add health check endpoint and integrate it into the scheduler for instance status monitoring
- [FEATURE] Add country tracking to bans data
- [FEATURE] Refactored the way the database migrations are handled to make it more reliable and faster using alembic
- [FEATURE] Add configurable limit for SecRequestBodyNoFilesLimit in ModSecurity via the `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` setting
- [FEATURE] Add multi-user support in `Auth basic` plugin
- [FEATURE] Add support for TCP toggle listening in server-stream configuration (now UDP doesn't replace TCP when activated)
- [FEATURE] Made `LISTEN_STREAM_PORT` and `LISTEN_STREAM_PORT_SSL` settings multiples to allow listening on multiple ports
- [DEPRECATION] Remove `X-XSS-Protection` header from the `header` plugin as it is deprecated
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
- [SCHEDULER] Refactor the scheduler to use the `BUNKERWEB_INSTANCES` (previously known as `OVERRIDE_INSTANCES`) environment variable instead of an integration specific system
- [AUTOCONF] Add new `NAMESPACES` environment variable to allow setting the namespaces to watch for the autoconf feature which makes it possible to use multiple autoconf instances in the same cluster while keeping the configuration separated
- [AUTOCONF] Add new `USE_KUBERNETES_FQDN` environment variable to allow using the full qualified domain name of the services in Kubernetes instead of the ip address for the hostname of instances (default is yes)
- [LINUX] Support Fedora 41 and drop support of Fedora 40
- [UI] Start refactoring the UI to make it more modular and easier to maintain
- [UI] Add a `remember me` feature to the login page so that the user can stay logged in for a longer period of time (expires after 31 days)
- [UI] Add new `TOTP_SECRETS` setting to encrypt the TOTP secrets in the database (if not set, we generate a random amount of secrets via passlib.totp) - ⚠ We highly recommend setting this setting to a custom value to prevent the secrets from being erased when the volumes are deleted
- [UI] Start adding roles and permissions to the UI to allow different users to have different permissions in a multi-user environment for the near future
- [UI] Made 2FA feature more user-friendly and added recovery codes in case of lost access to the 2FA device
- [UI] Refactored the way we handle logs in the UI to make it so that it no longer relies on Integration specific logics and instead always reads the files present in the `/var/log/bunkerweb` folder
- [DOCS] Updated docs for all new features and changes
- [MISC] Review security headers in the `headers` plugin to improve security
- [MISC] Updated context of `realip`'s `USE_PROXY_PROTOCOL` setting to `global` as it was always applied globally even if set only on a service
- [DEPS] Updated lua-resty-core version to v0.1.30
- [DEPS] Updated lua-resty-lrucache version to v0.15
- [DEPS] Updated LuaJIT version to v2.1-20241113
- [DEPS] Updated Mbed TLS version to v3.6.2
- [DEPS] Updated coreruleset-v4 version to v4.9.0

## v1.5.12 - 2024/11/27

- [SECURITY] Fix CVE-2024-53254
- [UI] Fix issues in several pages because of a wrong key being used to fetch the data

## v1.5.11 - 2024/11/08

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

## v1.5.10 - 2024/08/17

- [UI] Fix setup wizard bug related to certificate
- [UI] Fix bug when adding more than 3 reverse proxies URLs
- [UI] Fix wrong type for REVERSE_PROXY_SSL_SNI_NAME setting
- [BUGFIX] Add HTTP3 specific modsec rule in web UI to avoid false positives
- [BUGFIX] Fix missing scheduler logs in Linux integration
- [BUGFIX] Add missing REPORT HTTP method to ALLOWED_METHODS setting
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

## v1.5.9 - 2024/07/22

- [BUGFIX] Fix compatibility issues with mysql 8.4+ version and the `backup` plugin by adding the `mariadb-connector-c` dependency to the scheduler Dockerfile (on alpine)
- [BUGFIX] Fix potential issues with multiple settings in helpers.load_variables when multiple settings have the same suffix (the issue is only present in future external plugins)
- [BUGFIX] Fix issues with kubernetes integration when were setting a global multisite setting it was not applied to the services
- [FEATURE] Add REVERSE_PROXY_SSL_SNI and REVERSE_PROXY_SSL_SNI_NAME to support SNI-based upstreams
- [UI] Update web UI setup wizard to handle when a reverse proxy already exists but no admin user is configured
- [UI] Fix issues with multiple settings on the global_config not being able to be deleted in specific cases
- [AUTOCONF] Fix issues with globally set settings overridden by default values not being saved correctly in database
- [LINUX] Update Linux repository to repo.bunkerweb.io
- [SECURITY] Update security headers in default pages and error pages for improved security
- [DEPS] Updated LuaJIT version to v2.1-20240626
- [DEPS] Updated coreruleset-v4 version to v4.5.0

## v1.5.8 - 2024/06/19

- [LINUX] Support Fedora 40 and drop support of Fedora 39
- [BUGFIX] Fix potential errors when upgrading from a previous version
- [BUGFIX] Fix rare bug on the web UI when editing the SERVER_NAME setting of a service
- [BUGFIX] Fix potential race conditions between the autoconf and the scheduler waiting for each other indefinitely
- [BUGFIX] Fix Let's Encrypt certificate renewal when a certificate date changes by forcing the renewal
- [BUGFIX] Fix issues with k8s integration and the save_config.py script
- [FEATURE] Add nightly build of the OWASP coreruleset that are automatically downloaded and updated
- [FEATURE] Enhance security on error pages, default server page and loading page by adding a custom `Content-Security-Policy` header with nonces and removing the `Server` header
- [FEATURE] Add new DATABASE_URI_READONLY setting to allow setting up a fallback read-only database URI in case the main database URI is not available
- [FEATURE] Add automatic fallback to either read-only on the primary database or to the read-only database URI when the main database URI is not available and automatically switch back to the main database URI when it becomes available again
- [FEATURE] Add experimental support of HTTP/3 (QUIC)
- [FEATURE] Optimize the way the scheduler handles jobs and the way the jobs are executed
- [FEATURE] Optimize the way the cache files are being refreshed from the database
- [FEATURE] Add failover logic in case the NGINX configuration is not valid to fallback to the previous configuration and log the error to prevent the service from being stopped
- [UI] Force HTTPS on setup wizard
- [UI] Fallback to self-signed certificate when UI is installed with setup wizard and let's encrypt is not used
- [UI] Force HTTPS even if UI is installed in advanced mode
- [UI] Add OVERRIDE_ADMIN_CREDS environment variable to allow overriding the default admin credentials even if an admin user already exists
- [UI] Optimize the way the UI handles the requests and the responses
- [AUTOCONF] Refactor Autoconf config parsing and saving logic so that it doesn't override the scheduler or UI config every time
- [MISC] Update logger format and datefmt for better readability
- [DEPS] Updated NGINX version to v1.26.1
- [DEPS] Updated stream-lua-nginx-module version to the latest commit to incorporate the latest changes and fixes for NGINX v1.26
- [DEPS] Updated coreruleset-v4 version to v4.3.0
- [DEPS] Updated lua-resty-openssl version to v1.4.0

## v1.5.7 - 2024/05/14

- [LINUX] Support Ubuntu 24.04 (Noble)
- [LINUX] Support RHEL 9.4 instead of 9.3
- [LINUX] Support hot reload with systemctl reload
- [BUGFIX] Fix rare error when the cache is not properly initialized and jobs are executed
- [BUGFIX] Fix bug when downloading new mmdb files
- [BUGFIX] Remove potential false positives with ModSecurity on the jobs page of the web UI
- [BUGFIX] Fix bwcli not working with Redis sentinel
- [BUGFIX] Fix potential issues when removing the bunkerweb Linux package
- [BUGFIX] Fix bug when antibot is enabled and User-Agent or IP address has changed
- [FEATURE] Add backup plugin to backup and restore easily the database
- [FEATURE] Add LETS_ENCRYPT_CLEAR_OLD_CERTS setting to control if old certificates should be removed when generating Let's Encrypt certificates (default is no)
- [FEATURE] Add DISABLE_DEFAULT_SERVER_STRICT_SNI setting to allow/block requests when SNI is unknown or unset (default is no)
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
- [DOCUMENTATION] Add upgrade procedure for 1.5.7+
- [DOCUMENTATION] Rename Migrating section to Upgrading
- [MISC] Drop support of ansible and vagrant integrations
- [MISC] Support custom bwcli commands using plugins
- [MISC] Add Docker labels in autoconf, bw, scheduler, and ui Dockerfiles
- [DEPS] Update Python base Docker image to version 3.12.3-alpine3.19
- [DEPS] Updated LuaJIT version to v2.1-20240314
- [DEPS] Updated lua-resty-openssl version to 1.3.1
- [DEPS] Updated coreruleset-v4 version to v4.2.0

## v1.5.6 - 2024/03/25

- [LINUX] Support RHEL 9.3
- [BUGFIX] Fix issues with the antibot feature ([#866](https://github.com/bunkerity/bunkerweb/issues/866), [#870](https://github.com/bunkerity/bunkerweb/issues/870))
- [BUGFIX] Fix Bad behavior whitelist check in access phase
- [BUGFIX] Fix ModSecurity FP on antibot page
- [BUGFIX] Fix Whitelist core plugin missing a check for empty server_name in multisite mode
- [BUGFIX] Fix Templator missing some common configs
- [BUGFIX] Database update with external plugins reupload
- [BUGFIX] UI delete or edit multiple setting
- [LINUX] Add logrotate support for the logs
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

- [BUGFIX] Fix issues with the database when upgrading from one version to a newer one
- [BUGFIX] Fix ModSecurity-nginx to make it work with brotli
- [BUGFIX] Remove certbot renew delay causing errors on k8s
- [BUGFIX] Fix missing custom modsec files when BW instances change
- [BUGFIX] Fix inconsistency on config changes when using Redis
- [BUGFIX] Fix web UI not working when using / URL
- [FEATURE] Add Anonymous reporting feature
- [FEATURE] Add support for fallback Referrer-Policies
- [FEATURE] Add 2FA support to web UI
- [FEATURE] Add username and password management to web UI
- [FEATURE] Add setting REVERSE_PROXY_INCLUDES to manually add "include" directives in the reverse proxies
- [FEATURE] Add support for Redis Sentinel
- [FEATURE] Add support for tls in Ingress definition
- [MISC] Fallback to default HTTPS certificate to prevent errors
- [MISC] Various internal improvements in LUA code
- [MISC] Check nginx configuration before reload
- [MISC] Updated Python Docker image to 3.12.1-alpine3.18 in Dockerfiles
- [DEPS] Updated ModSecurity to v3.0.11

## v1.5.4 - 2023/12/04

- [UI] Add an optional setup wizard for the web UI
- [BUGFIX] Fix issues with the Linux integration and external databases
- [BUGFIX] Fix scheduler trying to connect to Docker socket in k8s and swarm
- [LINUX] Support Debian 12, Fedora 39 and RHEL 8.9
- [DOCKER] Handle start and stop event of BunkerWeb with the scheduler
- [MISC] Refactor database session handling to make it more stable with SQLite
- [MISC] Add conditional block for open file cache in nginx config
- [MISC] Updated core dependencies
- [MISC] Updated python dependencies
- [MISC] Updated Python Docker image to 3.12.0-alpine3.18 in Dockerfiles

## v1.5.3 - 2023/10/31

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
- [SECURITY] Init work on OpenSSF best practices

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
- [FEATURE] Add Turnstile antibot mode
- [FEATURE] Add more CORS headers
- [FEATURE] Add KEEP_UPSTREAM_HEADERS to preserve headers when using reverse proxy
- [FEATURE] Add the possibility to download the different lists and plugins from a local file (like the blacklist)
- [FEATURE] External plugins can now be downloaded from a tar.gz and tar.xz file as well as zip
- [FEATURE] Add X-Forwarded-Prefix header when using reverse proxy
- [FEATURE] Add REDIRECT_TO_STATUS_CODE to choose status code 301 or 302 when redirecting
- [DOCUMENTATION] Add timezone information
- [DOCUMENTATION] Add timezone informat
- [MISC] Add LOG_LEVEL=warning for docker socket proxy in docs, examples and boilerplates
- [MISC] Temp remove VMWare provider for Vagrant integration
- [MISC] Remove X-Script-Name header and ABSOLUTE_URI variable when using UI
- [MISC] Move logs to /var/log/bunkerweb folder
- [MISC] Reduce "Got an error reading communication packets" warnings in mariadb/mysql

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

## v1.4.0 - 2022/06/06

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

## v1.2.7 - 2021/06/14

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

## v1.2.6 - 2021/06/06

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
