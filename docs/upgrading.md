# Upgrading

!!! warning "Recreating the Web UI container without a persistent `/data` loses 2FA"
    `docker compose down` followed by `up` replaces the `bw-ui` container's filesystem, and the keys that decrypt every stored TOTP secret live there. Without a volume mounted on `/data`, the admin enrollment is dropped and every user has to enroll again. Check that your `bw-ui` service has one **before** upgrading — see [2FA is gone after recreating the container](web-ui.md).

## Upgrade from 1.6.X

!!! info "Which 1.6 databases can upgrade"

    A database written by 1.6.16, any of its release candidates (1.6.16~rc1 to 1.6.16~rc4), 1.6.17~rc1, 1.6.17~rc2, 1.6.17, 1.6.18~rc1 to 1.6.18~rc5, 1.6.18, 1.6.19~rc1, 1.6.19~rc2, 1.6.19, 1.6.20 or 1.6.21~rc1 upgrades to 1.7 like any other 1.6 database: the migration chain contains every one of those revisions, and the migrations run at the first start. 1.6.20 is the latest stable release to upgrade from.

### Breaking changes

!!! warning "`REDIS_SSL_VERIFY` now defaults to `yes`"

    The Redis/Valkey client used to accept **any** certificate when `REDIS_SSL` was enabled: the
    documented default for `REDIS_SSL_VERIFY` was `yes`, but the shipped default was `no`, so TLS
    was negotiated without ever verifying the server. The code now matches the documentation.

    This only affects you if **all** of the following are true: `REDIS_SSL: "yes"`, the Redis or
    Valkey server presents a self-signed or otherwise untrusted certificate, and you never set
    `REDIS_SSL_VERIFY` explicitly. In that case the connection now fails after the upgrade.

    Either trust the server's CA, or restore the previous behaviour explicitly:

    ```yaml
    REDIS_SSL_VERIFY: "no"
    ```

!!! warning "`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` now works as documented"

    1.6 applied this setting inverted; operators who set `no` to get the Public Suffix List check must set `yes` (the default). On the default `yes` the check now really runs, so a certificate whose name is itself a public suffix is no longer requested.

!!! warning "The job broker is now a separate instance from the WAF datastore"

    BunkerWeb uses Redis/Valkey for two unrelated jobs, and they need contradictory settings:

    | Role | Setting | Why |
    |------|---------|-----|
    | **Job broker** (`CELERY_BROKER_URL`) | `maxmemory-policy noeviction` | It holds the correctness leases that stop two workers pushing configs at once. They are keys *with* a TTL, so any `volatile-*` policy is free to drop them mid-flight. |
    | **WAF datastore** (`USE_REDIS` / `REDIS_*`) | `maxmemory-policy volatile-lru` *(recommended)* | Cap it and let it evict: transient counters are cheaper to lose than writes are to refuse. Nothing forces this — an uncapped Redis never evicts and is fine — but it is the shape a datastore is usually given, and it is the one the broker must not have. |

    `maxmemory-policy` is a per-server setting, never per-database, so one instance cannot do
    both — pointing the two roles at different database numbers on the same server does not
    separate them. The multi-container stacks run a dedicated `bw-jobs-broker`; the AIO image
    supervises a separate loopback broker on port `6380`, and the Linux installer can provision
    a `bunkerweb-broker` service starting at port `6380`.

    **If you upgrade with the installer, this is handled for you.** It provisions the broker,
    writes `CELERY_BROKER_URL` into `/etc/bunkerweb/variables.env`, and leaves an untouched
    distro Redis alone (with no `maxmemory` set, nothing ever evicts, so it was never broken).

    **If you upgrade with plain `apt`/`dnf` and you set a Redis password by hand**, you are
    affected and background jobs are already failing — silently. The worker and the API default
    to an unauthenticated `redis://127.0.0.1:6379/0`, so a password-protected server answers
    `NOAUTH`: `POST /jobs/dispatch` returns 502 and the worker stays `active` while consuming
    nothing. There is no certificate renewal, no blocklist refresh and no backup in that state.
    Check for it with:

    ```bash
    journalctl -u bunkerweb-worker -u bunkerweb-worker-heavy | grep -i 'NOAUTH\|AuthenticationError'
    ```

    The same diagnostic, for containers as well, is in
    [Background jobs never run](troubleshooting.md#background-jobs).

    **Check that this is a dedicated, non-evicting job broker before fixing authentication.**
    If port `6379` serves an evicting WAF datastore, provision a separate broker with the
    [Linux installer](integrations.md#easy-installation-script) or configure one yourself with
    `maxmemory-policy noeviction`. Use that broker's actual address and port. The `6379` example
    below applies only to a dedicated distro Redis configured for jobs; adding a password to an
    evicting datastore does not make it a safe broker.

    Then give the broker its own credentials in `/etc/bunkerweb/variables.env` — one
    write covers both components, because the worker and the API both read that file before
    their own:

    ```bash
    CELERY_BROKER_URL=redis://:<password>@127.0.0.1:6379/0
    ```

    ```bash
    systemctl restart bunkerweb-worker bunkerweb-worker-heavy bunkerweb-api
    ```

    TLS is supported with the `rediss://` scheme. **Set `ssl_cert_reqs` explicitly** — a bare
    `rediss://` URL negotiates TLS without verifying the server's certificate:

    ```bash
    CELERY_BROKER_URL=rediss://:<password>@broker.example.com:6379/0?ssl_cert_reqs=required
    ```

!!! warning "The Celery worker was not enabled on some installs"

    `bunkerweb-worker` and `bunkerweb-worker-heavy` execute every job the scheduler dispatches, on
    the `default` and `heavy` queues respectively — see
    [Worker queue isolation](concepts.md#worker-queue-isolation). On installs where the
    installer deferred service startup — `--redis`, an external database, CrowdSec, custom DNS
    resolvers, and every `--manager` install — they were never enabled, so the stack came up
    healthy and ran no background jobs at all. The installer now enables both units alongside the
    scheduler on those paths, and both need restarting after an upgrade that touches their
    configuration. Verify after upgrading:

    ```bash
    systemctl is-enabled bunkerweb-worker bunkerweb-worker-heavy
    systemctl is-active bunkerweb-worker bunkerweb-worker-heavy
    ```

    If either is missing or idle, see
    [Background jobs never run](troubleshooting.md#background-jobs).

!!! warning "The Docker, autoconf and Kubernetes stacks need three new components"

    A 1.6 stack carries `bunkerweb` and `bw-scheduler`. 1.7 also needs an **API**, a **Worker** and
    a **job broker**: `bw-api`, `bw-worker` and `bw-jobs-broker` in the Compose stacks,
    `bunkerweb-api`, `bunkerweb-worker` and `bunkerweb-jobs-broker` in the Kubernetes ones. The
    Worker executes every job the Scheduler used to run in-process, and the broker carries the
    dispatch between them. Every BunkerWeb component is given `API_URL`, `API_TOKEN` and
    `CELERY_BROKER_URL`, and the `bunkerweb` instance gains a `bw-instance-data` volume on `/data`.

    Bumping the image tags alone leaves a stack that reports healthy and runs **no background job at
    all** — no certificate renewal, no blocklist refresh, no backup
    ([how to spot it](troubleshooting.md#background-jobs)). Redeploy from the 1.7 reference
    stack for your integration rather than editing the old one:
    [Docker](integrations.md#docker), [Docker autoconf](integrations.md#docker-autoconf),
    [Kubernetes](integrations.md#kubernetes) or [Swarm](integrations.md#swarm). Every stack is kept
    in the repository under
    [`misc/integrations`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations),
    one file per database engine.

    **The All-In-One image is not affected**: it supervises the API and the Worker inside the single
    container and brokers their jobs through a dedicated embedded Redis, so replacing the container —
    keeping `/data` — is the whole upgrade, with nothing to add to it.

!!! danger "A location value carrying whitespace, `;`, `{` or `}` is now refused — and falls back to `/`"

    `REVERSE_PROXY_URL`, `GRPC_URL` and `REDIRECT_FROM` accepted any value up to 1.6.14; 1.6.15 and later already refuse the same values. They reject
    the characters that would let a value break out of the `location` block it is rendered into. One
    leading `~ `, `~* `, `^~ ` or `= ` is still accepted — that is the NGINX location modifier — but
    that one space is the only whitespace allowed anywhere in the value, trailing included, and
    `;`, `{` and `}` never are.

    A refused value does not fail the render. BunkerWeb logs a warning
    (`Ignoring variable REVERSE_PROXY_URL_1 : ...`) and the setting keeps its default, which is `/`
    for all three — so the rule moves to the site root instead of the path you configured. The
    common case is a regex location using a quantifier, `^/v[0-9]{1,3}/`.

    Find yours before upgrading, in whichever files you set them — Compose files, `variables.env`,
    container labels, Kubernetes annotations:

    ```bash
    grep -rInE '(REVERSE_PROXY_URL|GRPC_URL|REDIRECT_FROM)[A-Z_0-9]*[:=].*[;{}]' .
    ```

    That finds the `;`, `{` and `}` values, which is where a 1.6 configuration realistically trips.
    A value carrying a space is refused as well, unless that space is the one separating a leading
    `~`, `~*`, `^~` or `=` from the path — read those few by eye.

    The grep is file-scoped on purpose, and that leaves a blind spot worth knowing about. A value
    set through the web UI or the API lives in the database, and a stored value is re-validated
    neither when the configuration is rendered nor when an unrelated setting is saved — so it keeps
    working across the upgrade and **nothing will tell you**. Three things behave differently once
    you do touch that service:

    - **A JSON settings payload is validated whole.** `POST`/`PATCH /services` and
      `PATCH /global_settings` check **every** key you send, changed or not — so a
      read-modify-write that merely resubmits the stored value is refused with `400` naming the
      key. Keys are unprefixed on those routes: `REVERSE_PROXY_URL_1`, not
      `www.example.com_REVERSE_PROXY_URL_1`. (On `MULTISITE=no` these three settings are global,
      so `PATCH /global_settings` is the one that bites.)
    - **Everything that saves the whole configuration compares against what is stored in the
      database and skips unchanged keys** — the web UI's service and global-settings pages,
      autoconf, the scheduler's environment reconcile, `PUT /global_settings/config`. A stored
      value you leave alone is never looked at, on the UI page included: opening the service
      page and saving it will **not** surface the problem. (A value that comes from a *label*
      or from `variables.env` is a different case: autoconf and the Configurator re-read their
      own source in full every run, so an illegal one there is dropped with a log line and the
      setting falls back to its default — which is why the grep above matters.)
    - **When the UI does look at it** — because you edited that field — it does not refuse the
      save. It reverts that one field to its stored value, flashes `Variable <key> is not
      valid.`, saves the rest, and now reports the save itself with a matching orange flash naming
      how many values were refused, instead of an unconditional success flash.

    None of this finds a stored value for you. Audit `REVERSE_PROXY_URL`, `GRPC_URL` and
    `REDIRECT_FROM` on your UI-managed services by eye.

!!! warning "`GET /bans` answers from the database now"

    Bans are stored in the database in 1.7 and survive a restart, so `GET /bans` on the control
    plane returns that durable list. What it returned before — what each instance is enforcing
    in its own shared memory right now — moved verbatim to `GET /bans/instances`. Nothing errors
    if you leave a 1.6 automation pointed at `GET /bans`; its answer just means something else.
    Repoint it deliberately.

!!! info "`HTTP_PORT` and `HTTPS_PORT` are per-service settings now"

    They moved from the `global` context to `multisite`, so `www.example.com_HTTPS_PORT=9443` is
    accepted where 1.6 refused it with "context of ... isn't multisite". An existing configuration
    renders unchanged: a global value still means "the default of every service". What is new is
    that a service may declare its own list — and that list **replaces** the global one for that
    service rather than adding to it.

!!! warning "Swarm: `NAMESPACES` now filters custom configs too"

    Before 1.7, `NAMESPACES` filtered the Swarm controller's event path and its service discovery
    but **not** its config discovery: a global `docker config` object was collected by every
    autoconf on the daemon, whatever namespace it belonged to. 1.7 applies the filter to configs as
    well, which is what the Docker integration has always done. If you set `NAMESPACES` and your
    config objects carry no `bunkerweb.NAMESPACE` label, those configs **stop being applied after
    the upgrade, with no error** — a custom snippet that carried an allow/deny block simply
    disappears from the generated configuration.

    Label every config object you expect to be applied. Swarm configs are immutable — `docker
    config` has no `update` verb — so each one must be recreated under a new name and re-pointed
    with `docker service update --config-rm/--config-add`. Find the objects this affects before you
    upgrade with:

    ```bash
    docker config ls -q | xargs -r docker config inspect --format '{{.Spec.Name}} {{.Spec.Labels}}'
    ```

!!! info "Docker Swarm is supported again in 1.7"

    The Swarm integration was marked deprecated in 1.6 and is supported again in 1.7. The stack
    published for 1.6 does **not** boot on 1.7: it carries no `bw-api` and no `bw-worker`, so
    `bw-autoconf` waits forever for an API that is never started and no background job ever runs.
    Redeploy from the [1.7 reference stack](integrations.md#swarm) rather than editing the old one,
    and note the three new requirements it carries: a `bw-state=true` node label for the services
    that own volumes, `mode: global` on the `bunkerweb` service, and `mode: host` port publishing.

!!! warning "HTTP Basic credentials on every API call now count against `API_RATE_LIMIT_AUTH`"

    A request that carries HTTP Basic credentials is now charged against `API_RATE_LIMIT_AUTH` (default `10r/m`) on every route, in one budget per client, in addition to the route limit. A script that sends Basic credentials on every call is limited to `10r/m` instead of `100r/m` and starts to receive `429`.

    Either raise `API_RATE_LIMIT_AUTH`, or call `POST /auth` once and send the returned Biscuit token as a `Bearer` token on the next calls. Requests that use the admin `API_TOKEN` are exempt, so the web UI, the Scheduler and the Worker are not affected. See [Rate limiting](api.md#rate-limiting).

!!! warning "A login without \"Remember me\" ends with the browser"

    The web UI session cookie of a login where "Remember me" is unticked (and `ALWAYS_REMEMBER` is `no`) no longer carries an expiry date: the browser drops it when it closes, and the user logs in again. The server-side lifetime (`SESSION_LIFETIME_HOURS`, `SESSION_ABSOLUTE_HOURS`) is unchanged. Sessions stored before the upgrade and PRO SSO logins keep their cookie. The session ID is also renewed once the TOTP code or the security key is accepted.

!!! warning "Solved antibot challenges are asked once more, and whitelist verdicts are rebuilt"

    A solved antibot challenge is now bound to the service, the provider and the verifier settings (JavaScript difficulty, or the credentials and URLs of the provider) that issued it. A session solved before the upgrade carries none of them, so every visitor solves the challenge once more. The same happens after you change one of those settings, or when a visitor presents the session to another service.

    The whitelist and antibot ignore caches now key on the service name, the kind of check and the value separately. Verdicts cached before the upgrade are not reused: each client is matched against the lists once more.

!!! warning "`WHITELIST_COUNTRY` denies when the country lookup fails"

    With `WHITELIST_COUNTRY` set, a request whose country cannot be resolved (unreadable GeoIP database, unknown address) is now denied instead of passing the allowlist, and the answer is not cached. A service that only uses `BLACKLIST_COUNTRY` is unchanged. Check that the GeoIP databases load (see the [GeoIP](features.md#geoip) plugin) before you rely on an allowlist.

!!! warning "ModSecurity moves to v3.0.19 and inspects in the access phase"

    BunkerWeb ships ModSecurity v3.0.19 with the ModSecurity-nginx connector v1.0.6, both upstream security releases. The connector inspects a request in the access phase, after the Lua plugins, instead of the rewrite phase. Check these changes before you rely on custom rules or locations:

    - A `return` in the rewrite phase that answers directly is not inspected. A request that NGINX rejects before the access phase is inspected when NGINX serves an `error_page` for it.
    - An internal redirect (`try_files`, `index`, `X-Accel-Redirect`) is inspected again, in a new transaction, with the rules of its target location. Rules that both locations inherit run twice, so counters in persistent collections are updated twice and the audit log gets two records.
    - The static files and cached responses that BunkerWeb serves ignore `Range` and `If-Range` and lose `Accept-Ranges`: the client gets the whole response (200 instead of 206). An uncached proxied request still forwards `Range` to the backend. For a path that needs byte ranges, see [Range requests](features.md#modsecurity).
    - A multipart upload with a malformed or duplicated part header is rejected with 400 (`REQBODY_ERROR`, rule 200002), and no part of such a body reaches `ARGS`, `ARGS_POST` or `FILES`.
    - In custom rules, a regex exclusion (`!ARGS:/re/`) removes only targets of the collection it names, and phase 2 rules run even when `SecRequestBodyAccess` is `Off`: a service that turned body access off sees CRS anomaly blocking (rule 949110) for the first time.

    These two releases also change what passes and what a client gets:

    - Refused with 400 (reason `modsecurity-body` in the reports; logged and let through in detect mode):
        - XML with a `DOCTYPE` internal subset, a version other than `1.0`, or an encoding that is not ASCII-compatible (Shift_JIS, Big5, GBK, UTF-7).
        - A `multipart/form-data` body with an unquoted boundary that holds characters such as `=`, `:` or `/` (the JavaMail form `----=_Part_...`, already refused when quoted), a part that is itself multipart (an `.mht` file), the boundary inside a line of a part, a `;` after the file name, a backslash in a field name, or `filename=` inside a quoted field name (rule `9800205`).
        - JSON whose argument names take more than 64 KiB and more than 8 times the body, and multipart forms with many long field names: the names now count against `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`.
    - A custom `error_page` that points to a named location (`@name`) without `modsecurity off;` is replaced by NGINX's own page for a ModSecurity denial. If that location serves the page itself, add `modsecurity off;` to it. Do not add it to a location that sends the request to a backend (`proxy_pass`): denied requests would reach that backend. A `post_action` location without `modsecurity off;` no longer receives denied requests. The pages set with `ERRORS` are not affected.
    - Some requests score higher than before (HTML entities without `;`, `multiMatch` rules).
    - Custom rules: `SERVER_NAME` is lower case without a trailing dot, `REQUEST_URI` and `REQUEST_FILENAME` drop the scheme and host of an absolute target, `FULL_REQUEST` starts with the request line, and `FILES_TMPNAMES` is keyed by the form field name. Some operator, `SecArgumentSeparator` and collection selector forms now load differently or fail to load.
    - An external `@inspectFile` approver that gives no verdict (it cannot start, its output cannot be read, or it prints nothing) now counts as a match, so a `deny` rule blocks the request.
    - With `SecParseXmlIntoArgs`, XML attributes now become arguments, and a body that uses a named entity from an external DTD (such as `&nbsp;` in XHTML) is refused with 400.
    - Among the `modsecurity_rules` and `modsecurity_rules_file` directives of one block, the later `SecRuleEngine`, `SecDefaultAction` or limit now wins. ModSecurity 3.0.17 and 3.0.18 kept the first `SecRuleEngine` and limit. Check your own directives:
        - In a `server-http` custom configuration, your directive is read before BunkerWeb's rules. A `SecRuleEngine` or `SecRequestBodyLimit` written there no longer takes precedence over the value BunkerWeb sets: `modsecurity_rules 'SecRuleEngine Off';` no longer turns inspection off, so requests that passed there can now be blocked. For the body limit, use the setting `MODSECURITY_SEC_REQUEST_BODY_LIMIT`. You can also put either directive in a custom configuration of type `modsec`.
        - In an `http` custom configuration with the global CRS, your directive is read after BunkerWeb's rules. A `modsecurity_rules 'SecRuleEngine Off';` there was ignored. It now turns inspection off on the default server, so requests that were blocked there pass.

!!! warning "OWASP CRS 4.32.0 changes the method and HTTP version lists"

    OWASP CRS 4.32.0 expects every entry of `tx.allowed_methods` and `tx.allowed_http_versions` between pipes (`|GET| |POST|`). BunkerWeb writes the method list from `ALLOWED_METHODS`, so only your own `modsec-crs` and `crs-plugins-before` custom configurations are concerned. A list separated by spaces is still read, so you do not have to rewrite yours. While the components run different versions, requests are still inspected with the configuration BunkerWeb generated before the upgrade. If you have custom ModSecurity configurations, upgrade the scheduler and the instances together. CRS version 3 keeps the old format.

    - `ALLOWED_METHODS` now wins over a `tx.allowed_methods` of your own, with `USE_MODSECURITY_GLOBAL_CRS=yes` too, as it already did per service. This includes a rule that changes the list for one path. Delete your setting and use `ALLOWED_METHODS`. BunkerWeb's rule is now `9800400`, so an existing `SecRuleRemoveById 900200` has no effect on it.
    - If you excluded rule `942190` to fix a false positive, exclude `942570` too: part of its checks moved there.
    - Newly blocked: URLs ending in `.lock` (rule `920440`), a User-Agent that is exactly `useragent` (`913100`), a response carrying PHP's `Session object destruction failed` (`953100`), a path with a Unicode line terminator (`921290`) and the output page of `phpinfo()` (`953130`). To serve a `.lock` file, add this `modsec-crs` custom configuration (`yarn.lock` and `composer.lock` were already refused by rule `930130`, which this does not remove):

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

!!! info "PRO SAML with Redis sessions"

    A login in progress during the upgrade fails once and has to be started again.

!!! warning "Mutual TLS: the Worker reads the client CA bundle and CRL"

    The Worker now reads `MTLS_CA_CERTIFICATE` and `MTLS_CRL`. It validates the files and delivers them to every instance. What changes depends on the release that you upgrade from:

    | You upgrade from        | The files were read by   | What is new for you                         |
    | ----------------------- | ------------------------ | ------------------------------------------- |
    | 1.6.19 or 1.6.20        | the Scheduler            | A file that holds a private key is refused. |
    | 1.6.14 to 1.6.18        | the Scheduler            | The same, and the new defaults below.       |
    | 1.6.13 or older         | each BunkerWeb instance  | The same, and the new defaults below.       |

    Before you upgrade, mount the files into the Worker, or pass their content with `MTLS_CA_CERTIFICATE_DATA` and `MTLS_CRL_DATA`. When both a path and data are set, `MTLS_CA_CERTIFICATE_PRIORITY` and `MTLS_CRL_PRIORITY` decide (`file` by default). With the all-in-one image and the Linux packages, check that the `nginx` user can read the files.

    Until a valid bundle has been delivered, a service with `MTLS_VERIFY_CLIENT=on` refuses every client. The log of the `client-cert` job names a file that it could not read. A bundle or CRL that holds a private key is refused: keep only certificates and CRLs in those files.

    New defaults:

    - A plain HTTP request to a service or path that mTLS protects is redirected to HTTPS (`MTLS_HTTP_POLICY=redirect`). Behind a proxy that terminates TLS and forwards plain HTTP, this redirect loops: set `MTLS_HTTP_POLICY=allow` on that service. BunkerWeb then serves those requests without a client certificate, so the proxy must check the certificates. The `MTLS_URL` paths stay denied over plain HTTP.
    - `mtls` runs before `whitelist`: a whitelisted client needs a certificate where mTLS requires one. If you set `PLUGINS_ORDER_ACCESS` yourself, put `mtls` right after `ssl`.
    - A missing or invalid client certificate no longer counts toward Bad Behavior bans (`MTLS_COUNT_BAD_BEHAVIOR=no`).

!!! warning "The default access log prints the accepted login name, not the name a client sends"

    The default `LOG_FORMAT` prints `$bw_log_user` where it printed `$remote_user`. The line keeps the same fields. The value is the name accepted by a BunkerWeb login plugin (authentication basic, PRO login plugins), or `-`. A failed login, a service without authentication, and authentication done by your application, by a custom `auth_basic` or by an external `auth_request` now show `-`. The names of PRO logins now reach your access logs, syslog destinations and SIEM pipelines. A custom `LOG_FORMAT` is unchanged: keep `$remote_user` there if you want the text that the client sent. Upgrades from 1.6.19 and 1.6.20 see no change.

!!! info "Other behaviour changes of the 1.7 line"

    - `USE_LIMIT_REQ=no` is honoured when `USE_LIMIT_REQ_GLOBAL=yes`: the global default URL rules no longer limit a service that turned them off. Only the aggregate cap of `USE_LIMIT_REQ_GLOBAL` still applies.
    - `COOKIE_AUTO_SECURE_FLAG` adds `Secure` to a cookie that only mentions "secure" in its name, value, `Path` or `Domain`, and no longer doubles an upper-case `SECURE` attribute.
    - `LETS_ENCRYPT_PASSTHROUGH` exempts only an exact `/.well-known/acme-challenge/<token>` request without a query string. A request with a query string reaches the usual access checks.
    - A save whose configuration changed after its token was read answers `409` and saves nothing. The services routes of the API (`POST`, `PATCH`, `DELETE`, `convert`) read the token themselves and make up to three attempts (two retries) first; `PUT /global_settings/config` checks only when the client sends `config_token`, so a client that sends none is not protected. The web UI service form, bulk convert and bulk delete read the token when the save request starts, so a page opened before another save is not refused for that reason. Repeat the call or the save. See [API](api.md#api-surface-capability-map).
    - A service ID that shares a settings prefix with another one (`app` and `app_api`) is refused when it is created, when a service is renamed (`PATCH /services/{id}` or the web UI) and when a configuration save adds it (`PUT /global_settings/config`). Autoconf only logs the conflict. A pair that already clashes keeps saving.
    - Plugins uploaded in the web UI are now kept per administrator login. An archive left in the old shared upload folder is not picked up: upload it again. Opening `/plugins` no longer empties the pending uploads.
    - A forced Let's Encrypt renewal keeps serving the current certificate until the new one is installed.
    - In the all-in-one image, CrowdSec starts without AppSec when `CROWDSEC_APPSEC_URL` is empty or is not `http://127.0.0.1…` or `http://localhost…`. The packaged acquisition is parked as `/etc/crowdsec/acquis.d/appsec.yaml.bw-disabled` and restored when a local URL is set again.
    - The local cache starts cold once after the upgrade: lua-resty-mlcache 2.8.0 names its shared memory keys differently, so the entries stored by the previous version are not found and are rebuilt on demand.
    - A service cannot be saved with a challenge provider (reCAPTCHA, hCaptcha, Turnstile, mCaptcha or Cap.js) selected and its keys missing: the API refuses the save, and the web UI shows its message. A service whose antibot settings do not change keeps saving, and a request that reaches an incomplete provider is denied.
    - `IGNORE_FAIL_SENDING_CONFIG=yes` works again in `push-configs`, but a run that left an instance out no longer marks the change as applied: the next push reaches the missed instance once it is back, and only a run that reaches every instance clears the change. An instance that received the push and refuses its reload still fails the run.
    - `CROWDSEC_USAGE_METRICS` defaults to `yes`: each service with a Local API sends usage metrics to the CrowdSec API every 15 minutes. Set it to `no` to send nothing.
    - The `limit` counters and the `blacklist`, `greylist` and `country` verdict caches use new keys: the counters restart at zero and each client is matched against the lists once more after the upgrade.
    - At startup the scheduler waits up to 60 seconds for the API to say whether the database is read-only before it saves the configuration. If no answer comes, it stops with an error, so a restart policy starts it again, instead of skipping the save.
    - `POST /jobs/dispatch` needs the `job_run` permission on `*`. An API user without the admin role and without that grant gets `403`.
    - On SQLite, MariaDB and MySQL, dates are now stored as UTC. On all four engines, API date strings carry their UTC offset: `+00:00`, except that an API running with another `TZ` returns instance, job history, cache file, service, user and enrollment dates in its own zone (`+01:00` in Paris), for the same instant. A date recorded before the upgrade by a component whose `TZ` was not UTC stays shifted by that offset: creation dates, job history, sessions and pending enrollment codes keep it, while fields that are written again (last seen, last update) are right after the next write. Where every component ran in UTC, no date moves. PostgreSQL already stored the right time and still reads it, whatever the database server's time zone. A PostgreSQL database first created before 1.6 keeps a few timestamps without a time zone (PRO expiry and last check, and internal change markers). They are in the database server's time zone, so do not change its `timezone` setting for such a database; there, a time written during the hour repeated at the end of summer time can read one hour late.
    - An API call that is sent to every instance (ping, reload, stop, ban, unban) now answers an error when the instance list is empty or an instance is skipped, where it answered success. Check the scripts that call these routes before any instance is registered. See [API](api.md#broadcasts-to-the-instances).

!!! info "`BISCUIT_PUBLIC_KEY` and `BISCUIT_PRIVATE_KEY` are authoritative in the web UI too"

    As in the API, a `BISCUIT_PUBLIC_KEY` and `BISCUIT_PRIVATE_KEY` pair in the environment replaces the key files stored by the web UI. Set both or neither: one alone, or two keys that do not match, stops the web UI with an error in its log. With neither set, the existing key files keep being used. To rotate the keys, set the new pair on the API and on the web UI and restart both. Every token signed with the previous key is then refused.

    A `TOTP_ENCRYPTION_KEYS` value that is rejected (no key of 43 characters) is now reported in the web UI log. A two-factor secret that the current keys cannot read no longer blocks the recovery codes.

!!! warning "Fedora 43 is no longer supported, and NGINX moves to 1.30.9"

    BunkerWeb 1.7 ships no package for Fedora 43: its repositories do not provide NGINX 1.30.8 or later. Move to Fedora 44 before you upgrade. NGINX is 1.30.9 in the images and in every Linux package. On Fedora 44 the package requires the NGINX of Fedora's repositories. An upgrade from an earlier release therefore replaces NGINX and restarts it.

    | BunkerWeb release | NGINX | NGINX on Fedora |
    | ----------------- | ----- | --------------- |
    | 1.6.17            | 1.30.6 | 1.30.5         |
    | 1.6.18            | 1.30.7 | 1.30.6         |
    | 1.6.19            | 1.30.8 | 1.30.7         |
    | 1.6.20            | 1.30.9 | 1.30.8         |
    | 1.7.0             | 1.30.9 | 1.30.9         |

!!! warning "Linux packages: link checks and moved upgrade markers"

    The service scripts and the package scripts no longer follow symbolic links in `/etc/bunkerweb`, `/var/tmp/bunkerweb`, `/var/run/bunkerweb` and `/var/log/bunkerweb`. A runtime directory can still be a link, but the link must be owned by root and point to a directory owned by `nginx`: any other link makes the service script refuse to start and name the link. `/var/tmp/bunkerweb/tmp.env` is now `nginx:nginx` with mode `660`.

    During an upgrade, an env file or `db.sqlite3` that is a link is skipped in the snapshot, with a warning. The upgrade markers moved out of `/var/tmp` (`/var/tmp/bunkerweb_upgrade`, `/var/tmp/bunkerweb_enable_scheduler`) into the root-only `/var/backups/bunkerweb`, and leftovers in `/var/tmp` are removed and never read.

!!! info "New default `DNS_RESOLVERS` for new Linux configurations"

    When the package scripts and the installer write a configuration for the first time, `DNS_RESOLVERS` is now `86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1` (DNS4EU and Cloudflare) instead of `9.9.9.9 149.112.112.112 8.8.8.8 8.8.4.4` (Quad9 and Google). An existing `variables.env` keeps its value. The installer prompt lets you pick DNS4EU, Quad9, Cloudflare, Google or a custom list. The `127.0.0.11` default of the container images is unchanged.

!!! info "Installer behaviour changes"

    - A native upgrade installs the NGINX version the new package requires even when NGINX is held or versionlocked, checks that both packages download before it stops a service, and refuses a version older than the installed one.
    - The installer no longer asks for a server IP. Pass `--server-ip` (an IPv4 address or a host name) to choose the address printed in the URLs; it is not read from the environment.
    - A Docker install replaces a `TOTP_ENCRYPTION_KEYS` the web UI cannot use when it reruns on the same version. Users with two-factor authentication log in once with a recovery code and enroll again.
    - The bundled `bw-db` of a Docker stack gets a healthcheck and `bw-scheduler` waits for it. The first rerun on a stack generated earlier recreates `bw-db` on its data volume.
    - `.env.bak` keeps the previous `DATABASE_URI` and passwords: protect it or delete it after the upgrade.

### After the upgrade

None of the following blocks the upgrade or needs action to complete it, but each one changes what
you see once 1.7 is running.

!!! warning "Behaviour changes to check"

    - **`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES`**: See the warning above for the 1.7 behavior and required setting.
    - **`ALLOWED_METHODS`**: the default has been `GET|POST|HEAD|QUERY` since 1.6.14, and in 1.7 the default server enforces it too: an unknown `Host` or a by-IP request using any other method is answered 405. Set it explicitly if you are coming from 1.6.13 or earlier and need the old method list.
    - **`KEEP_CONFIG_ON_RESTART`**: the default changed from `no` to `yes`, so the existing configuration is preserved on restart instead of generating a temporary configuration each time. Set it to `no` to keep the 1.6 reset behavior.
    - **`ANTIBOT_IGNORE_URI` and `COUNTRY_IGNORE_URI`**: 1.6 matched a pattern against the normalized path and against the request URI as the client sent it. 1.7 matches the normalized path only, alone or joined with the query string. Review patterns written for the raw form.
    - **Uploaded file names in custom ModSecurity rules** (from 1.6.15 or older): `MULTIPART_FILENAME` entries are keyed by the form field name, so a rule that selects a file by another key must select it by field name (for example `MULTIPART_FILENAME:upload`).
    - **Stream upstream TLS**: a stream service with `REVERSE_PROXY_SSL_VERIFY: "yes"`, or a nonempty `REVERSE_PROXY_SSL_PROTOCOLS`/`REVERSE_PROXY_SSL_CIPHERS`, now enables TLS to the backend (`proxy_ssl on`) even without a client certificate pair. Previously those settings could be accepted while the connection stayed plaintext. Confirm the upstream port speaks TLS, or remove the setting to keep a plaintext backend.
    - **gRPC gets its own upstream identity**: gRPC no longer reads `REVERSE_PROXY_SSL_CLIENT_*` for mutual TLS; it has its own `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` (or their `_DATA` variants), selected by `GRPC_SSL_CLIENT_CERT_PRIORITY`. Saved 1.6.15 values of `GRPC_SSL_CERT[_DATA/_PRIORITY]` and `GRPC_SSL_KEY[_DATA]` migrate to those names automatically (see the rename note below).
    - **Custom headers now replace generated defaults (#3936)**: a `REVERSE_PROXY_HEADERS` or `GRPC_HEADERS` entry with the same name as a generated header (Host, forwarded client information, forwarded mTLS headers, gRPC `TE`, reverse-proxy `Upgrade`/`Connection`) replaces it case-insensitively instead of duplicating it; an explicit empty value suppresses that header. Review overrides that were meant to supplement, rather than replace, the generated value.
    - **`underscores_in_headers` is emitted once**: `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` and `GRPC_UNDERSCORES_IN_HEADERS` now share one server-wide `underscores_in_headers` directive, rendered by the misc plugin. Either family requesting it enables it for the whole service; custom configs emitting the same directive should be reviewed. Reverse-proxy services also no longer force the directive off, so an `http`-level custom config setting `underscores_in_headers on;` now applies to them too.
    - **Upstream client-certificate settings were renamed in both families**: `REVERSE_PROXY_SSL_CERT[_DATA/_PRIORITY]` / `REVERSE_PROXY_SSL_KEY[_DATA]` are now `REVERSE_PROXY_SSL_CLIENT_CERT*` / `REVERSE_PROXY_SSL_CLIENT_KEY*`, and `GRPC_SSL_CERT[_DATA/_PRIORITY]` / `GRPC_SSL_KEY[_DATA]` are now `GRPC_SSL_CLIENT_CERT*` / `GRPC_SSL_CLIENT_KEY*`. Saved global and service values migrate automatically; the rename is **one-way** — a controlled downgrade has no reverse mapping, so the `CLIENT_*` values are cascade-deleted.

      Values set anywhere else — Compose files, `variables.env`, container labels, Kubernetes annotations — are **not** migrated: BunkerWeb ignores them with a warning, and the upstream then stops receiving the client certificate. Rename them before upgrading; this finds the old names:

      ```bash
      grep -rInE '(REVERSE_PROXY|GRPC)_SSL_(CERT|KEY)(_DATA|_PRIORITY)?[:=]' .
      ```
    - **A dedicated heavy worker process**: `WORKER_QUEUES` now defaults to `default`; long jobs run in a second process controlled by the new `WORKER_HEAVY_*` settings. An explicit `WORKER_QUEUES=default,heavy` override keeps the previous single-process layout — change it to `default` to gain isolation, or set `WORKER_HEAVY_QUEUES=` to retain one process deliberately. Restart the worker container, the All-In-One container, or both `bunkerweb-worker` and `bunkerweb-worker-heavy` Linux units after changing these settings.
    - **`EXTERNAL_PLUGIN_URLS` now removes what it installed**: plugins downloaded from the setting carry a new `download` method, and removing a URL uninstalls the plugins it provided together with their saved settings, once every remaining URL downloads. Plugins added by hand or uploaded in the web UI are never removed. Plugins installed before the upgrade are relabelled the first time their URL is processed; a plugin whose URL you removed before upgrading is not removed automatically.
    - **Templates keep your ModSecurity values**: the `low`, `medium` and `high` templates no longer replace a CRS threshold or paranoia level that you set. A value in a `modsec` configuration that a template hid until now takes effect, so check it. A template that you created from a copy of `low`, `medium` or `high` keeps the rule that it copied and still overrides. To copy the new rules of a template into another configuration, change their rule ids. The template rules `900110` and `900001` are gone, and the new ids are `9803000` to `9803003` (`medium` has no rule left): update any `SecRuleRemoveById` that names the old ones.
    - **Templates with `MULTISITE=no`**: the custom configurations of `USE_TEMPLATE` now apply. `low` raises the CRS anomaly thresholds to 6 and 5, `high` raises the detection paranoia level to 2, and `api` adds its CRS exclusions.
    - **A template named on a service**: a service with its own `USE_TEMPLATE` now runs with the template's values in NGINX too, where a global setting differs (for example `MAX_CLIENT_SIZE` or `ALLOWED_METHODS`). Its `variables.env` already holds these values before the upgrade. To keep the global value, set it on the service. With a global `USE_TEMPLATE`, a value that you set globally now wins over the template on every service without a template of its own, wherever you set it: check these values before you upgrade.
    - **Unused template files**: 1.6 can save the files of a template that a service no longer uses as `manual` custom configurations, and 1.7 still imports such a file at the upgrade when it is left in `/etc/bunkerweb/configs`. Delete these files and configurations by hand.
    - **`SECURITY_MODE=detect` and basic authentication**: detect mode no longer lifts basic authentication. A request without valid credentials still gets a 401.
    - **`SEND_FILES_MIN_TIMEOUT` is no longer read**: remove it. The worker sends the files, with fixed read timeouts: 60 seconds for the configuration, custom configurations and plugins, and for the cache 3 seconds per service, at least 30 seconds (60 for a full push) and at most 120.
    - **`IGNORE_REGEX_CHECK` on the scheduler now works**: values that the regex of a setting refused until now are accepted. A bad one can then fail the configuration check, and the last working configuration stays.
    - **CrowdSec**: in stream mode, a ban is now lifted as soon as every decision of its IP or range is deleted. Services that use different scenario filters (`CROWDSEC_SCENARIOS_CONTAINING`, `CROWDSEC_SCENARIOS_NOT_CONTAINING`) should each use their own `CROWDSEC_API_KEY`: with a shared key, every synchronization downloads all decisions.
    - **Kubernetes with `NAMESPACES`**: the controller now lists and watches only those namespaces. A listed namespace that its service account cannot read makes the controller unhealthy. Nothing outside `NAMESPACES` is read. If a Gateway certificate, or the BunkerWeb Service (in `BUNKERWEB_NAMESPACE`), is in a namespace that is not listed, the certificate is no longer served (its listener shows `RefNotPermitted`) and no address is published. Before you upgrade, add these namespaces to `NAMESPACES` and give the service account its Role there.

!!! info "A reserved `default-server` service appears in multisite installs"

    With `MULTISITE=yes`, the block that answers requests matching no configured service — an
    unknown hostname, a raw IP address, a `Host` nobody serves — is now a permanent reserved service
    row. It shows up in the web UI's service list and in `GET /services` flagged `reserved: true`,
    it cannot be deleted, renamed or drafted, and it is never counted against the PRO service quota.
    Configuring it is the point: it now has a certificate, TLS settings, response headers and error
    pages of its own. See [the API reference](api.md#api-surface-capability-map) and
    [the web UI page](web-ui.md#the-default-server-entry).

    With `MULTISITE=no` nothing is seeded, the row does not exist, and the default server renders
    exactly as it did in 1.6.

!!! info "Instance enrollment is available, and optional"

    An instance can now mint its own control-plane credential by redeeming a single-use,
    time-limited code, instead of sharing the global `API_TOKEN`. Nothing changes until you enrol
    one: an instance that is not enrolled keeps using `API_TOKEN` exactly as it did in 1.6. Once
    enrolled it answers only to its own credential and never falls back — and an in-place downgrade
    destroys stored credentials. Return the instance to the shared `API_TOKEN` before rolling
    back, or re-register it afterward. See
    [Instance enrollment](web-ui.md#instance-enrollment), and
    [An enrolled instance refuses to start](troubleshooting.md#lost-instance-credential) for the one
    way it bites: an enrolled instance whose credential file has been lost while the rest of its
    state survived refuses to boot until you re-enrol it.

!!! info "`REDIS_KEEPALIVE_POOL` now defaults to 64 (was 10 up to 1.6.14)"

    `REDIS_KEEPALIVE_POOL` is per NGINX worker, so steady-state connections are roughly
    `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x instances`; it also caps the API rate limiter's own
    Redis pool. An explicit value you already set is unaffected — check that your Redis/Valkey
    `maxclients` sits above that count before upgrading a large fleet.

!!! info "New in 1.7 and worth a look once you are running"

    - **Composite AND rules** on the three access lists: `BLACKLIST_RULE_1`, `GREYLIST_RULE_1`,
      `WHITELIST_RULE_1` and their siblings match only when every term matches
      (`country:FR AND NOT ua:GoodBot`).
    - **A dedicated GeoIP plugin.** Nothing to configure: the country and ASN databases still come
      from the free DB-IP Lite editions. A MaxMind subscription (`MAXMIND_LICENSE_KEY`,
      `MAXMIND_ACCOUNT_ID`), a city database (`GEOIP_CITY`) and your own `.mmdb` files are the
      new options. See [GeoIP](features.md#geoip).
    - **`BACKUP_ROTATION_STRATEGY`**, which decides *which* backups a rotation keeps rather than how
      many. It defaults to `hanoi`, which buys older restore points by thinning the recent window;
      set it to `fifo` to keep the 1.6 selection. `BACKUP_ROTATION` is unchanged.
    - **Several templates per service**: `USE_TEMPLATE` is an ordered, space-separated list, applied
      in order, a later template overriding an earlier one.
    - **A server-translated web UI** with a language selector. See
      [Translations](web-ui.md#translations-i18n).

<!-- The anchor is frozen at #rolling-back-to-1614: it is linked from this page, from the
     four locale copies and from published docs. The heading no longer names a version so
     that it survives the next N-1 bump. -->
### Rolling back to a 1.6 release {#rolling-back-to-1614}

A rollback is not the reverse of an upgrade. Two paths exist, and BunkerWeb tells you which one applies to your installation rather than letting you guess.

**Restore from backup** works everywhere and is the supported path. It replays a backup taken *before* the upgrade over an emptied database, so everything written since the upgrade is lost. See [Rollback](#rollback) below for the manual procedure per database engine.

Before an in-place downgrade migrates, it prints the name of its safety backup and the `bwcli plugin backup restore` command for it. If the command stops before it reports an outcome, run that restore before you start anything.

When a MariaDB or MySQL restore fails, the command says whether the database was put back. If it was not, run the `bwcli plugin backup restore` command that it prints before you start BunkerWeb.

**In-place downgrade** is offered only for version/engine pairs that have been measured lossless, and only on **SQLite and PostgreSQL**. On MariaDB and MySQL the 1.7 migration cannot be replayed backwards — it aborts partway and leaves a schema that is neither version — so those installations must restore from a backup, whichever target they pick.

Three targets are measured and offered:

| Target | When to use it |
| ------ | -------------- |
| **1.6.16** | The newest measured target, and the shortest path. |
| **1.6.15** | Measured and offered, for an installation that has to land on it. |
| **1.6.14** | Still measured and still offered, for an installation that has to land on it. Four more migration steps than to 1.6.15, and one of them **refuses outright** if you created individual setting drafts under 1.6.15~rc3 or later: those rows cannot be represented in 1.6.14. The downgrade command detects that and refuses before it changes anything. Activate or delete the drafts in the RAW editor and run it again, or roll back to 1.6.16 or 1.6.15, which keep them. |

Releases older than 1.6.14, and 1.6.17 and newer, have no measured pair, so the command can only tell you to restore from a backup.

Three commands, in this order:

```bash
# 1. Can this installation go back? Read-only: it creates no database and writes nothing.
bwcli plugin backup preflight 1.6.15

# 2. Hold the writers still. Stays in the foreground until you press Ctrl-C.
bwcli plugin backup quiesce 1.6.15

# 3. In a second shell, while step 2 is still holding:
bwcli plugin backup downgrade 1.6.15            # reports; changes nothing
bwcli plugin backup downgrade 1.6.15 --execute  # asks for confirmation, then migrates
```

Replace `1.6.15` with `1.6.16` or `1.6.14` in all three commands to target another release; the version must be the same in every step, because the hold in step 2 is taken for that exact target.

Step 3 refuses unless the hold from step 2 is in place for that same version, the preflight it re-runs itself comes back clean, and the compatibility manifest marks the pair as tested. It then takes its own backup immediately before migrating and restores it if anything goes wrong.

Before starting, stop or firewall anything that writes to the API directly. The hold makes the API *report* the fleet read-only, which is what the scheduler, autoconf and the UI act on; it does not block a write made straight to the API by a token holder.

!!! danger "What an in-place downgrade destroys"
    Every centrally stored certificate, every attachable resource (redirects, upstream pools, workflows, resource groups), all request metrics and the threat map, every registered passkey, and every stored instance credential — enrolled instances must be re-registered against the global `API_TOKEN` afterwards. Per-user UI preferences survive but lose their meaning: 1.6.x reads them all as per-table column layouts. Bans are the one soft loss: the `sync-bans` job relearns them from the instances, losing only their remaining durations.

    The preflight counts what your installation actually holds and refuses an in-place downgrade while anything irreplaceable is still there, so the answer you get is about your data rather than about the release in the abstract.

**Outside the database.** Job caches and PRO plugins are rebuilt on the next run. Custom configs, `www` content, Let's Encrypt state and backup archives are unchanged between the two versions. External plugins that need a 1.7 API are unusable on 1.6.x and must be removed or downgraded too.

!!! warning "When going back is always a restore from a backup"

    Whatever the database engine, the preflight answers *restore from a backup* instead of offering an in-place downgrade while either of these exists, because no earlier release can read them:

    - plugins installed from `EXTERNAL_PLUGIN_URLS`, which carry the new `download` method;
    - plugin archives, plugin pages or job caches stored in chunks: on MySQL and MariaDB when they are larger than `max_allowed_packet`, and on every engine in the rare case where their content begins with the bytes BunkerWeb uses to flag a chunked value.

    No conversion is attempted in either case.

### Procedure

=== "Docker"

    === "Easy upgrade using the install script"

        The same script used for fresh Docker installs also upgrades a stack it
        generated. Run it from the directory holding your `docker-compose.yml`
        and `.env` (or point it there with `--compose-dir`):

        ```bash
        LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

        # Download the script and its checksum
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

        # Verify the checksum
        sha256sum -c install-bunkerweb.sh.sha256

        # If the check is successful, run the script
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh --docker --compose-dir /path/to/your/stack
        ```

        !!! danger "Security Notice"
            **Always verify the integrity of the installation script before running it.**

            Download the checksum file and use a tool like `sha256sum` to confirm the script has not been altered or tampered with.

            If the checksum verification fails, **do not execute the script**—it may be unsafe.

        !!! warning "Only for stacks created by this script"
            The upgrade path recognises a stack by the `generated by install-bunkerweb.sh`
            header in its `.env` file. A hand-written `docker-compose.yml`, an
            All-In-One container, or a Swarm/Kubernetes deployment is not upgraded
            by the script — use the **Manual** tab for those.

        * **How it works**:

            1. Detection
                * Reads the install type (full, manager, worker, scheduler, ui, api) back from `.env`, so you never have to restate your topology.
                * Recovers the secrets, host ports, worker list and Compose project name from `.env`, so an upgrade cannot rotate the database password, invalidate stored 2FA secrets, or move your published ports.
                * Reads the version actually running from the container rather than trusting the image tag, so a floating tag (`latest`, `testing`) and an interrupted previous upgrade are both detected correctly.
            2. Upgrade decision
                * Same version already running: prints the stack status and exits.
                * Older target version: **refuses**. The installer has no downgrade automation of its own, and starting the scheduler against an older package with an already-migrated database fails and restarts in a loop. See [Rolling back to a 1.6 release](#rolling-back-to-1614) to bring the database back first, then re-run the installer at the older version.
                * Otherwise: asks for confirmation (or proceeds directly with `-y`).
            3. Pre-upgrade backup
                * Runs `bwcli plugin backup save` inside the scheduler container and copies the archive to the host.
                * Destination: `--backup-dir`, or a generated path like `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Aborts the upgrade if the backup fails, unless you pass `--no-auto-backup`.
                * Skipped for `worker`, `ui` and `api` stacks, which own no database.
            4. File updates
                * `.env` is rewritten with the new image tag; any entry you added by hand is carried over.
                * `docker-compose.yml` is regenerated only when it still matches what the script produced, so local edits survive. Pass `--overwrite-compose` to regenerate it anyway. A `.bak.<timestamp>` copy is kept either way.
            5. Apply and verify
                * `docker compose pull`, then `docker compose up -d` — only the containers whose image changed are recreated, so downtime is shorter than a full `down`/`up` cycle.
                * If the pull fails nothing is recreated, the previous tag is restored in `.env`, and the running stack is left untouched.
                * Afterwards the script re-reads the version from the container and checks that the scheduler did not enter a restart loop, which is how a failed database migration shows up.

        * **Useful flags**:

            | Flag                    | Effect                                                                |
            | ----------------------- | --------------------------------------------------------------------- |
            | `--compose-dir PATH`    | Directory holding the stack (default: current directory)              |
            | `-v, --version VERSION` | Target version; the image tag is derived from it                      |
            | `--image-tag TAG`       | Target image tag directly, instead of deriving it                     |
            | `--backup-dir PATH`     | Where to store the pre-upgrade backup                                 |
            | `--no-auto-backup`      | Skip the automatic backup (manual backup becomes your responsibility) |
            | `--overwrite-compose`   | Regenerate `docker-compose.yml` even if it was edited locally         |
            | `--force-type-change`   | Allow the stack to change topology (destructive)                      |
            | `--no-pull`             | Do not pull images before recreating the stack                        |
            | `-y, --yes`             | Unattended run; piped invocations without it exit with an error       |

    === "Manual"

        1. **Backup the database**:

            - Before proceeding with the database upgrade, ensure that you perform a complete backup of the current state of the database.
            - Use appropriate tools to backup the entire database, including data, schemas, and configurations.

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        2. **Upgrade BunkerWeb**:
            - Upgrade BunkerWeb to the latest version.
                1. **Update the Docker Compose file**: a tag bump is not enough coming from 1.6. The
                   stack also needs the `bw-api`, `bw-worker` and `bw-jobs-broker` services, the
                   `API_URL`, `API_TOKEN` and `CELERY_BROKER_URL` variables on every component, and
                   a `bw-instance-data` volume on the `bunkerweb` service — see
                   [The Docker, autoconf and Kubernetes stacks need three new components](#breaking-changes)
                   above. Rebuild your `docker-compose.yml` from the 1.7 reference stack for your
                   integration ([Docker](integrations.md#docker),
                   [Docker autoconf](integrations.md#docker-autoconf)), carrying over your own
                   settings, volumes and published ports rather than editing the 1.6 file service by
                   service.

                2. **Restart the containers**: Restart the containers to apply the changes.
                    ```bash
                    docker compose down
                    docker compose up -d
                    ```

        3. **Check the logs**: Check the logs of the scheduler service to ensure that the migration was successful.

            ```bash
            docker compose logs <scheduler_container>
            ```

        4. **Verify the database**: Verify that the database upgrade was successful by checking the data and configurations in the new database container.

=== "All-In-One (AIO)"

    The [All-In-One image](integrations.md#all-in-one-aio-image) bundles BunkerWeb, the Scheduler, the Web UI and (optionally) the API, Redis and CrowdSec in a **single container** named `bunkerweb-aio` by default. All persistent state — the SQLite database, cache, custom configs, plugins, backups, and the Redis/CrowdSec data — lives in the `/data` volume, so upgrading is a matter of replacing the container while keeping that volume.

    1. **Prerequisites**:

        - Note the image tag you are currently running and the name of the `/data` volume (or bind mount) so you reuse the exact same one after the upgrade.

        !!! warning "Preserve the `/data` volume"
            **Never remove the `/data` volume during an upgrade.** It holds the database, the embedded Redis and CrowdSec state, your custom configs and your backups. Replacing the container is safe; deleting the volume is not.

        !!! tip "External database backends"
            If you run the AIO with an external database (`DATABASE_URI` pointing at MySQL/MariaDB/PostgreSQL), the SQLite file under `/data` is not used — make sure you back up that external database with your usual tooling as well.

    2. **Backup the database**:

        - Before proceeding with the database upgrade, ensure that you perform a complete backup of the current state of the database. The Scheduler runs inside the `bunkerweb-aio` container, so the backup command is executed there directly.

        ```bash
        docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory bunkerweb-aio bwcli plugin backup save
        ```

        ```bash
        docker cp bunkerweb-aio:/path/to/backup/directory /path/to/backup/directory
        ```

    3. **Upgrade BunkerWeb**:

        === "docker run"

            3. **Stop and remove the current container** (the `/data` volume is kept):
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Pull the new image**:
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

            5. **Re-create the container** with the same options, reusing the same `/data` volume, ports and environment variables as before:
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

        === "Docker Compose"

            6. **Update the Docker Compose file**: Update the Docker Compose file to use the new version of the All-In-One image.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                        ...
                ```

            7. **Restart the container**: Restart the container to apply the changes. The `/data` volume is reattached automatically.
                ```bash
                docker compose down
                docker compose up -d
                ```

    4. **Check the logs**: Check the container logs to ensure that the migration performed by the embedded Scheduler was successful.

        ```bash
        docker logs bunkerweb-aio
        ```

    5. **Verify the upgrade**:
        - Confirm the container is running and healthy:
            ```bash
            docker ps --filter name=bunkerweb-aio
            ```
            The `STATUS` column should report `(healthy)` once the start-up checks pass.
        - Confirm the running version:
            ```bash
            docker exec bunkerweb-aio cat /usr/share/bunkerweb/VERSION
            ```
            The version can also be checked from the Web UI under *Support*.
        - Verify that your services, settings and custom configurations are intact in the Web UI, and that your sites are still served over HTTP/HTTPS.

=== "Linux"

    === "Easy upgrade using the install script"

        * **Quick start**:

            To get started, download the installation script and its checksum, then verify the script's integrity before running it.

            ```bash
            LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

            # Verify the checksum
            sha256sum -c install-bunkerweb.sh.sha256

            # If the check is successful, run the script
            chmod +x install-bunkerweb.sh
            sudo ./install-bunkerweb.sh
            ```

            !!! danger "Security Notice"
                **Always verify the integrity of the installation script before running it.**

                Download the checksum file and use a tool like `sha256sum` to confirm the script has not been altered or tampered with.

                If the checksum verification fails, **do not execute the script**—it may be unsafe.

        !!! tip "Interactive upgrade UI"
            The upgrade flow uses the same TUI as fresh installs: arrow-key inline prompts via [gum](https://github.com/charmbracelet/gum), with `whiptail` boxed-dialog and plain-text fallbacks if gum cannot be obtained. The `gum` binary is fetched from the official [GitHub release](https://github.com/charmbracelet/gum/releases) (SHA256-pinned, cosign-verified when cosign is installed) and runs from a tempdir that is removed on exit — no system package is installed and no apt/dnf source is added. Pass `--no-tui` (or set `BW_INSTALL_TUI=no`) to skip every TUI tier, or `--tui` to require a working TUI. For fully unattended upgrades pass `-y` / `--yes` with the relevant flags — piped invocations (`curl … | bash`) exit with a clear error instead of silently accepting every default. **Air-gapped upgrades**: combine `--no-tui --yes` so no network call is made for the TUI layer.

        * **How it works**:

            The same multi‑purpose install script used for fresh installs can also perform an in‑place upgrade. When it detects an existing installation and a different target version, it switches to upgrade mode and applies the following workflow:

            1. Detection & validation
                * Detects OS / version and confirms support matrix.
                * Reads currently installed BunkerWeb version from `/usr/share/bunkerweb/VERSION`.
            2. Upgrade scenario decision
                * If the requested version equals the installed one it aborts (unless you explicitly re-run for status).
                * If versions differ it flags an upgrade.
            3. (Optional) Automatic pre‑upgrade backup
                * If `bwcli` and the scheduler are available and auto‑backup is enabled, it creates a backup via the built‑in backup plugin.
                * Destination: either the directory you supplied with `--backup-dir` or a generated path like `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * You can disable this with `--no-auto-backup` (manual backup then becomes your responsibility).
            4. Service quiescing
                * Stops `bunkerweb`, `bunkerweb-ui`, and `bunkerweb-scheduler` to ensure a consistent upgrade (matches the manual procedure recommendations).
            5. Package locks removal
                * Temporarily removes `apt-mark hold` / `dnf versionlock` on `bunkerweb` and `nginx` so the targeted version can be installed.
            6. Upgrade execution
                * Installs the new BunkerWeb package version. NGINX is reinstalled only when the target BunkerWeb pins a different version: 1.6.13 and 1.6.14 pin NGINX 1.30.4, 1.6.15 and 1.6.16 pin 1.30.5, 1.6.17 pins 1.30.6, 1.6.18 pins 1.30.7 and 1.6.19 pins 1.30.8, while 1.7.0 requires 1.30.9. Upgrading from any of those releases therefore bumps NGINX and restarts it.
                * Re‑applies holds/versionlocks to freeze the upgraded versions.
            7. Finalization & status
                * Displays systemd status for core services and next steps.
                * Leaves your configuration and database intact—only the application code and managed files are updated.

            Key behaviors / notes:

            * The upgrade can add `API_TOKEN`, `API_URL` and the job broker address (`CELERY_BROKER_URL`) to `/etc/bunkerweb/variables.env`. On a host that runs the Scheduler and its API, a token set only in `api.env` is copied there, with `API_URL` if `api.env` sets its own listen address or port without TLS. The script does not modify your database content.
            * If automatic backup failed (or was disabled) you can still do a manual restore using the Rollback section below.
            * Upgrade mode never downgrades NGINX, and never installs a version other than the one the target BunkerWeb pins — the modules fail to load against a mismatched NGINX.
            * Logs for troubleshooting remain in `/var/log/bunkerweb/`.

        * **Mode-aware behavior**:

            - The installer reuses the same installation-type logic during upgrades: manager mode keeps the setup wizard disabled, binds the internal API listener to `0.0.0.0`, and requires a whitelist IP (pass `--manager-ip` for unattended runs), while worker mode still enforces the manager IP list.
            - Manager upgrades can opt to start or skip the Web UI service. The API service always runs where the Scheduler runs, which works through it, unless you pass `--no-api` to use an API on another host.
            - CrowdSec is prompted interactively for Full Stack upgrades. The CLI flags remain valid for Full Stack and Manager upgrades, and the script continues to reject CrowdSec for Worker, Scheduler-only, UI-only, and API-only modes.

            Rollback summary:

            * Use the generated backup directory (or your manual backup) + the steps in the Rollback section to restore DB, then reinstall the previous image / package version and re‑lock packages.

        *  **Command-Line Options**:

            You can drive unattended upgrades with the same flags used for installation. The most relevant for upgrades:

            | Option                  | Purpose                                                                                           |
            | ----------------------- | ------------------------------------------------------------------------------------------------- |
            | `-v, --version <X.Y.Z>` | Target BunkerWeb version to upgrade to.                                                           |
            | `-y, --yes`             | Non‑interactive (assumes upgrade confirmation and enables auto backup unless `--no-auto-backup`). |
            | `--tui`                 | Force a TUI (downloaded gum or existing whiptail). Aborts if no TUI tier can render.              |
            | `--no-tui`              | Skip every TUI tier and use plain text prompts. Equivalent to `BW_INSTALL_TUI=no`.                |
            | `--backup-dir <PATH>`   | Destination for the automatic pre‑upgrade backup. Created if missing.                             |
            | `--no-auto-backup`      | Skip automatic backup (NOT recommended). You must have a manual backup.                           |
            | `-q, --quiet`           | Suppress output (combine with logging / monitoring).                                              |
            | `-f, --force`           | Proceed on an otherwise unsupported OS version.                                                   |
            | `--dry-run`             | Show detected environment, intended actions, then exit without changing anything.                 |

            Examples:

            ```bash
            # Upgrade to 1.7.0~alpha interactively (will prompt for backup)
            sudo ./install-bunkerweb.sh --version 1.7.0~alpha

            # Non-interactive upgrade with automatic backup to custom directory
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --backup-dir /var/backups/bw-2025-01 -y

            # Silent unattended upgrade (logs suppressed) – relies on default auto-backup
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha -y -q

            # Perform a dry run (plan) without applying changes
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --dry-run

            # Upgrade skipping automatic backup (NOT recommended)
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --no-auto-backup -y
            ```

            !!! warning "Skipping backups"
                Using `--no-auto-backup` without having a verified manual backup may result in irreversible data loss if the upgrade encounters issues. Always keep at least one recent, tested backup.

    === "Manual"

        1. **Backup the database**:

            - Before proceeding with the database upgrade, ensure that you perform a complete backup of the current state of the database.
            - Use appropriate tools to backup the entire database, including data, schemas, and configurations.

            ??? warning "Information for Red Hat Enterprise Linux (RHEL) 8.10 users"
                If you are using **RHEL 8.10** and plan on using an **external database**, you will need to install the `mysql-community-client` package to ensure the `mysqldump` command is available. You can install the package by executing the following commands:

                === "MySQL/MariaDB"

                    1. **Install the MySQL repository configuration package**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2. **Enable the MySQL repository**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3. **Install the MySQL client**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    4. **Install the PostgreSQL repository configuration package**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5. **Install the PostgreSQL client**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

        1. **Upgrade BunkerWeb**:
            - Upgrade BunkerWeb to the latest version.

                1. **Stop the services**:
                    ```bash
                    sudo systemctl stop bunkerweb
                    sudo systemctl stop bunkerweb-ui
                    sudo systemctl stop bunkerweb-scheduler
                    sudo systemctl stop bunkerweb-api
                    sudo systemctl stop bunkerweb-worker
                    ```

                2. **Update BunkerWeb**:

                    === "Debian/Ubuntu"

                        First, if you have previously held the BunkerWeb package, unhold it :

                        You can print a list of packages on hold with `apt-mark showhold`

                        ```shell
                        sudo apt-mark unhold bunkerweb nginx
                        ```

                        Then, you can update the BunkerWeb package :

                        ```shell
                        sudo apt update && \
                        sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
                        ```

                        To prevent the BunkerWeb package from upgrading when executing `apt upgrade`, you can use the following command :

                        ```shell
                        sudo apt-mark hold bunkerweb nginx
                        ```

                        More details in the [integration Linux page](integrations.md#__tabbed_1_1).

                    === "Fedora/RedHat"

                        First, if you have previously held the BunkerWeb package, unhold it :

                        You can print a list of packages on hold with `dnf versionlock list`

                        ```shell
                        sudo dnf versionlock delete package bunkerweb && \
                        sudo dnf versionlock delete package nginx
                        ```

                        Then, you can update the BunkerWeb package :

                        ```shell
                        sudo dnf makecache && \
                        sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
                        ```

                        To prevent the BunkerWeb package from upgrading when executing `dnf upgrade`, you can use the following command :

                        ```shell
                        sudo dnf versionlock add bunkerweb && \
                        sudo dnf versionlock add nginx
                        ```

                        More details in the [integration Linux page](integrations.md#__tabbed_1_3).

                3. **Start the services**:
                        ```bash
                        sudo systemctl start bunkerweb
                        sudo systemctl start bunkerweb-api
                        sudo systemctl start bunkerweb-worker
                        sudo systemctl start bunkerweb-scheduler
                        sudo systemctl start bunkerweb-ui
                        ```
                        Or reboot the system:
                        ```bash
                        sudo reboot
                        ```


        3. **Check the logs**: Check the logs of the scheduler service to ensure that the migration was successful.

            ```bash
            journalctl -u bunkerweb --no-pager
            ```

        4. **Verify the database**: Verify that the database upgrade was successful by checking the data and configurations in the new database container.

### Rollback

!!! failure "In case of issues"

    If you encounter any issues during the upgrade, you can rollback to the previous version of the database by restoring the backup taken in [step 1](#__tabbed_1_1).

    Get support and more information :

    - [Order professional support](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    - [Create an issue on GitHub](https://github.com/bunkerity/bunkerweb/issues)
    - [Join the BunkerWeb Discord server](https://discord.bunkerity.com)

=== "Docker"

    1. **Extract the backup if zipped**.

        Extract the backup zip file first:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restore the backup**.

        === "SQLite"

            1. **Remove the existing database file.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Restore the backup.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3. **Fix permissions.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Stop the stack.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1. **Restore the backup.**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            2. **Stop the stack.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1. **Remove the existing database.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2. **Recreate the database.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3. **Restore the backup.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            4. **Stop the stack.**

                ```bash
                docker compose down
                ```

    3. **Downgrade BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4. **Start the containers**.

        ```bash
        docker compose up -d
        ```

=== "All-In-One (AIO)"

    The Scheduler runs inside the `bunkerweb-aio` container, so the restore commands are executed there directly. The `/data` volume (database, configs, plugins, backups) is preserved throughout — only the container image is rolled back.

    !!! tip "External database backends"
        If you run the AIO with an external database (`DATABASE_URI` pointing at MySQL/MariaDB/PostgreSQL), the SQLite file under `/data` is not used. Restore that external database with your usual tooling — or the MySQL/MariaDB/PostgreSQL commands shown in the **Docker** tab, targeting your database host — and skip the SQLite steps below.

    1. **Extract the backup if zipped**.

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restore the backup** (embedded SQLite):

        1. **Remove the existing database file.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio rm -f /var/lib/bunkerweb/db.sqlite3
            ```

        2. **Restore the backup.**

            ```bash
            docker exec -i bunkerweb-aio sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            ```

        3. **Fix permissions.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio chown root:nginx /var/lib/bunkerweb/db.sqlite3
            docker exec -u 0 -i bunkerweb-aio chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

    3. **Roll back the image**, reusing the same `/data` volume:

        === "docker run"

            3. **Stop and remove the current container** (the `/data` volume is kept):
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Pull the previous image**:
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:<old_version>
                ```

            5. **Re-create the container** with the same options, ports and the same `/data` volume as before:
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:<old_version>
                ```

        === "Docker Compose"

            6. **Update the Docker Compose file** to use the previous All-In-One image:
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:<old_version>
                        ...
                ```

            7. **Restart the container**. The `/data` volume is reattached automatically:
                ```bash
                docker compose down
                docker compose up -d
                ```

=== "Linux"

    4. **Extract the backup if zipped**.

        Extract the backup zip file first:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5. **Stop the services**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
        ```

    6. **Restore the backup**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1. **Remove the existing database.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Recreate the database.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Restore the backup.**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7. **Start the services**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
        ```

    8. **Downgrade BunkerWeb**.
        - Downgrade BunkerWeb to the previous version by following the same steps as when upgrading BunkerWeb in the [integration Linux page](integrations.md#linux)

## Upgrade from 1.5.X

### What changed?

#### Scheduler

Unlike the 1.5.X releases, the Scheduler service **no longer uses the *docker socket proxy* to fetch BunkerWeb's instances**. Instead, it uses the new `BUNKERWEB_INSTANCES` environment variable.

!!! info "About the `BUNKERWEB_INSTANCES` environment variable"

    This new variable is a list of BunkerWeb instances separated by spaces in this format: `http://bunkerweb:5000 bunkerweb1:5000 bunkerweb2:5000 ...`. The scheduler will then use this list to fetch the instances' configuration and to send the configuration to them.

    * The `http://` prefix is optional.
    * The port is optional and defaults to the value of the `API_HTTP_PORT` environment variable.
    * The default value of the `BUNKERWEB_INSTANCES` environment variable is `127.0.0.1`.

In other words, the new system is fully agnostic and generic: the scheduler is in charge of managing a list of BunkerWeb instances and doesn't need to care about the environment.

!!! tip "Autoconf/Kubernetes/Swarm integrations"

    If you are using the `Autoconf`, `Kubernetes`, or `Swarm` integrations, you can set the `BUNKERWEB_INSTANCES` environment variable to an empty string (so that it doesn't try to send the configuration to the default one which is `127.0.0.1`).

    **The instances will be automatically fetched by the controller**. You can also add custom instances to the list that may not be picked up by the controller.

Since the `1.6`, the Scheduler also have a new [built-in healthcheck system](concepts.md), that will check the health of the instances. If an instance becomes unhealthy, the scheduler will stop sending the configuration to it. If the instance becomes healthy again, the scheduler will start sending the configuration to it again.

#### BunkerWeb container

Another important change is that the **settings** that were previously declared on the BunkerWeb container **are now declared on the scheduler**. This means that you'll have to move your settings from the BunkerWeb container to the Scheduler container.

While the settings are now declared on the Scheduler container, **you'll still need to declare API-related mandatory settings on the BunkerWeb container** like the `API_WHITELIST_IP` setting which is used to whitelist the Scheduler's IP address, so that it can send the configuration to the instance. If you use `API_TOKEN`, you must also set it on the BunkerWeb container (and mirror it on the Scheduler) to allow authenticated API calls.

!!! warning "BunkerWeb's container settings"

    Every API related setting that you declare on the BunkerWeb container **have to be mirrored on the Scheduler container** so that it keeps working, as the configuration will be overwritten by the Scheduler's generated configuration.

#### Default values and new settings

We tried our best not to change default value but we have added many other settings. It's highly recommended to read the [security tuning](advanced.md#security-tuning) and [settings](features.md) sections of the documentation.

!!! warning "`MODSECURITY_CRS_PLUGIN_URLS` was renamed to `MODSECURITY_CRS_PLUGINS`"

    If you set `MODSECURITY_CRS_PLUGIN_URLS` and upgraded to 1.6 on PostgreSQL, MariaDB or MySQL before 1.6.18, the stored value was lost. Check `MODSECURITY_CRS_PLUGINS` and set it again if it is empty. From 1.6.18, the values are kept on upgrade.

#### Templates

We added a new feature called **templates**. Templates provide a structured and standardized approach to defining settings and custom configurations, check the [concepts/templates](concepts.md#templates) section for more information.

#### Autoconf namespaces

We added a **namespace** feature to the autoconf integrations. Namespaces allow you to group your instances and apply settings only to them. Check the following sections according to your Integration for more information:

- [Autoconf/namespaces](integrations.md#namespaces)
- [Kubernetes/namespaces](integrations.md#namespaces_1)
- [Swarm/namespaces](integrations.md#namespaces_2)

### Procedure

1. **Backup the database**:
      - Before proceeding with the database upgrade, ensure that you perform a complete backup of the current state of the database.
      - Use appropriate tools to backup the entire database, including data, schemas, and configurations.

    === "1\.5\.7 and later"

        === "Docker"

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        === "Linux"

            ??? warning "Information for Red Hat Enterprise Linux (RHEL) 8.10 users"
                If you are using **RHEL 8.10** and plan on using an **external database**, you will need to install the `mysql-community-client` package to ensure the `mysqldump` command is available. You can install the package by executing the following commands:

                === "MySQL/MariaDB"

                    1. **Install the MySQL repository configuration package**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2. **Enable the MySQL repository**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3. **Install the MySQL client**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    4. **Install the PostgreSQL repository configuration package**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5. **Install the PostgreSQL client**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

    === "1\.5\.6 and earlier"

        === "SQLite"

            === "Docker"

                We first need to install the `sqlite` package in the container.

                ```bash
                docker exec -u 0 -it <scheduler_container> apk add sqlite
                ```

                Then, backup the database.

                ```bash
                docker exec -it <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

        === "MariaDB"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "MySQL"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "PostgreSQL"

            === "Docker"

                ```bash
                docker exec -it -e PGPASSWORD=<database_password> <database_container> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                PGPASSWORD=<database_password> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

2. **Upgrade BunkerWeb**:
      - Upgrade BunkerWeb to the latest version.

        === "Docker"

            1. **Update the Docker Compose file**: Update the Docker Compose file to use the new version of the BunkerWeb image.
                ```yaml
                services:
                    bunkerweb:
                        image: bunkerity/bunkerweb:1.7.0-alpha
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.7.0-alpha
                        ...
                ```

            2. **Restart the containers**: Restart the containers to apply the changes.
                ```bash
                docker compose down
                docker compose up -d
                ```

        === "Linux"

            3. **Stop the services**:
                ```bash
                sudo systemctl stop bunkerweb
                sudo systemctl stop bunkerweb-ui
                sudo systemctl stop bunkerweb-scheduler
                sudo systemctl stop bunkerweb-api
                sudo systemctl stop bunkerweb-worker
                ```

            4. **Update BunkerWeb**:

                === "Debian/Ubuntu"

                    First, if you have previously held the BunkerWeb package, unhold it :

                    You can print a list of packages on hold with `apt-mark showhold`

                    ```shell
                    sudo apt-mark unhold bunkerweb nginx
                    ```

                    Then, you can update the BunkerWeb package :

                    ```shell
                    sudo apt update && \
                    sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
                    ```

                    To prevent the BunkerWeb package from upgrading when executing `apt upgrade`, you can use the following command :

                    ```shell
                    sudo apt-mark hold bunkerweb nginx
                    ```

                    More details in the [integration Linux page](integrations.md#__tabbed_1_1).

                === "Fedora/RedHat"

                    First, if you have previously held the BunkerWeb package, unhold it :

                    You can print a list of packages on hold with `dnf versionlock list`

                    ```shell
                    sudo dnf versionlock delete package bunkerweb && \
                    sudo dnf versionlock delete package nginx
                    ```

                    Then, you can update the BunkerWeb package :

                    ```shell
                    sudo dnf makecache && \
                    sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
                    ```

                    To prevent the BunkerWeb package from upgrading when executing `dnf upgrade`, you can use the following command :

                    ```shell
                    sudo dnf versionlock add bunkerweb && \
                    sudo dnf versionlock add nginx
                    ```

                    More details in the [integration Linux page](integrations.md#__tabbed_1_3).

            5. **Start the services**:
                    ```bash
                    sudo systemctl start bunkerweb
                    sudo systemctl start bunkerweb-api
                    sudo systemctl start bunkerweb-worker
                    sudo systemctl start bunkerweb-scheduler
                    sudo systemctl start bunkerweb-ui
                    ```
                    Or reboot the system:
                    ```bash
                    sudo reboot
                    ```


3. **Check the logs**: Check the logs of the scheduler service to ensure that the migration was successful.

    === "Docker"

        ```bash
        docker compose logs <scheduler_container>
        ```

    === "Linux"

        ```bash
        journalctl -u bunkerweb --no-pager
        ```

4. **Verify the database**: Verify that the database upgrade was successful by checking the data and configurations in the new database container.

### Rollback

!!! failure "In case of issues"

    If you encounter any issues during the upgrade, you can rollback to the previous version of the database by restoring the backup taken in [step 1](#__tabbed_1_1).

    Get support and more information :

    - [Order professional support](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    - [Create an issue on GitHub](https://github.com/bunkerity/bunkerweb/issues)
    - [Join the BunkerWeb Discord server](https://discord.bunkerity.com)

=== "Docker"

    1. **Extract the backup if zipped**.

        Extract the backup zip file first:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restore the backup**.

        === "SQLite"

            1. **Remove the existing database file.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Restore the backup.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3. **Fix permissions.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Stop the stack.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1. **Restore the backup.**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            2. **Stop the stack.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1. **Remove the existing database.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2. **Recreate the database.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3. **Restore the backup.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            4. **Stop the stack.**

                ```bash
                docker compose down
                ```

    3. **Downgrade BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4. **Start the containers**.

        ```bash
        docker compose up -d
        ```

=== "Linux"

    4. **Extract the backup if zipped**.

        Extract the backup zip file first:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5. **Stop the services**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
        ```

    6. **Restore the backup**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1. **Remove the existing database.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Recreate the database.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Restore the backup.**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7. **Start the services**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
        ```

    8. **Downgrade BunkerWeb**.
        - Downgrade BunkerWeb to the previous version by following the same steps as when upgrading BunkerWeb in the [integration Linux page](integrations.md#linux)

## Verify a release

Versioned 1.7 releases provide keyless GitHub build-provenance attestations for image indexes on Docker Hub and GHCR, Linux packages on packagecloud, and the documentation PDF, installer and installer checksum attached to the GitHub release. Floating Docker tags have no release-attestation guarantee. Authenticate to the image registry before verification.

Use GitHub CLI to verify the downloaded artifact or image index digest against the expected source tag and commit. The signer is push-docker.yml for images, push-packagecloud.yml for packages, and release.yml for GitHub release assets. Verify the digest you will deploy; package filename and checksum alone do not prove origin.

The commands below are examples: replace the version, digest, filename and source commit before use.

```bash
gh attestation verify 'oci://docker.io/bunkerity/bunkerweb@sha256:<index-digest>' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-docker.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './bunkerweb_1.7.1_amd64.deb' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-packagecloud.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './install-bunkerweb.sh' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'
```

For GHCR, change only the OCI registry to `ghcr.io`; retain `push-docker.yml`. Use the same package signer for RPM files. Use the asset signer for the PDF and installer checksum.
